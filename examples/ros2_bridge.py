#!/usr/bin/env python3
"""Example bridge for a ROS 2 / Nav2 mobile robot.

This file is an integration example, not a turnkey safety system.  It speaks
the same newline-delimited JSON protocol as ``examples/sim_bridge.py`` to
OpenSkyRUA and translates the harness's planar actions to standard ROS 2:
``move_to`` and ``home`` use a Nav2 ``NavigateToPose`` action, ``stop``
publishes a zero ``geometry_msgs/Twist``, and observations read odometry,
battery state and an optional compressed camera image.

Before using it on hardware:

* Set ``--x-min --x-max --y-min --y-max --max-step`` to your real operating
  envelope and ``--home-x --home-y`` to a verified safe home pose.
* Make sure a hardware emergency stop exists and is reachable.  This bridge
  handles one request at a time and blocks while Nav2 runs, so a harness
  stop request cannot cancel an in-flight navigation action.  For production
  use, run navigation with cancellation support and a concurrent stop path.
* Limit ``--nav-timeout`` and configure Nav2 limits/keepouts on the robot.
* Confirm the topic and action names (``--odom-topic``, ``--battery-topic``,
  ``--camera-topic``, ``--cmd-vel-topic``, ``--nav-action``).

Run it in a sourced ROS 2 environment::

    python examples/ros2_bridge.py --name ros2://amr --max-step 1.0

CI does not run this file, because it needs a live ROS 2 / Nav2 graph.
"""

from __future__ import annotations

import argparse
import base64
import json
import math
import sys
import time
from typing import Any

try:
    import rclpy
    from action_msgs.msg import GoalStatus
    from geometry_msgs.msg import PoseStamped, Twist
    from nav2_msgs.action import NavigateToPose
    from nav_msgs.msg import Odometry
    from rclpy.action import ActionClient
    from rclpy.node import Node
    from sensor_msgs.msg import BatteryState, CompressedImage
    from std_msgs.msg import Bool
except ImportError as exc:  # pragma: no cover - depends on a ROS 2 environment
    sys.stderr.write(
        "This example needs a sourced ROS 2 environment with Nav2 installed "
        f"(import error: {exc}).\n"
    )
    raise SystemExit(2) from exc


def yaw_from_quaternion(x: float, y: float, z: float, w: float) -> float:
    siny_cosp = 2.0 * (w * z + x * y)
    cosy_cosp = 1.0 - 2.0 * (y * y + z * z)
    return math.degrees(math.atan2(siny_cosp, cosy_cosp))


def yaw_to_quaternion(yaw_deg: float) -> tuple[float, float, float, float]:
    half = math.radians(yaw_deg) / 2.0
    return 0.0, 0.0, math.sin(half), math.cos(half)


class Ros2RobotBridge(Node):
    def __init__(self, args: argparse.Namespace):
        super().__init__("rua_lite_bridge")
        self.args = args
        self._latest_odom: Odometry | None = None
        self._odom_wall_time: float | None = None
        self._latest_battery: BatteryState | None = None
        self._latest_image: CompressedImage | None = None
        self._gripper_state: str | None = "open" if args.gripper_topic else None
        self._active_goal: Any = None

        self.create_subscription(Odometry, args.odom_topic, self._on_odom, 10)
        if args.battery_topic:
            self.create_subscription(BatteryState, args.battery_topic, self._on_battery, 10)
        if args.camera_topic:
            self.create_subscription(CompressedImage, args.camera_topic, self._on_image, 5)
        self.cmd_vel_pub = self.create_publisher(Twist, args.cmd_vel_topic, 10)
        self.gripper_pub = (
            self.create_publisher(Bool, args.gripper_topic, 10) if args.gripper_topic else None
        )
        self.nav_client = ActionClient(self, NavigateToPose, args.nav_action)
        if args.gripper_topic:
            self.get_logger().info(
                "gripper commands are confirmed by the harness; the topic carries Bool(open=true/false)"
            )

    # -- callbacks -------------------------------------------------------
    def _on_odom(self, msg: Odometry) -> None:
        self._latest_odom = msg
        self._odom_wall_time = time.monotonic()

    def _on_battery(self, msg: BatteryState) -> None:
        self._latest_battery = msg

    def _on_image(self, msg: CompressedImage) -> None:
        self._latest_image = msg

    # -- geometry --------------------------------------------------------
    def _current_pose(self) -> dict[str, float] | None:
        if self._latest_odom is None:
            return None
        pose = self._latest_odom.pose.pose
        orientation = pose.orientation
        return {
            "x": float(pose.position.x),
            "y": float(pose.position.y),
            "yaw_deg": yaw_from_quaternion(orientation.x, orientation.y, orientation.z, orientation.w),
        }

    def _pose_now(self) -> dict[str, float] | None:
        return self._current_pose()

    def _inside_workspace(self, x: float, y: float) -> bool:
        return self.args.x_min <= x <= self.args.x_max and self.args.y_min <= y <= self.args.y_max

    def _check_goal(self, x: float, y: float, *, check_step: bool = True) -> tuple[bool, str]:
        current = self._current_pose()
        if current is None:
            return False, "no odometry received yet"
        if not self._inside_workspace(x, y):
            return False, "target is outside the bridge's configured workspace"
        if check_step:
            distance = math.hypot(x - current["x"], y - current["y"])
            if distance > self.args.max_step + 1e-6:
                return False, f"goal is {distance:.2f} m away, above max_step {self.args.max_step:g} m"
        return True, ""

    # -- protocol methods ------------------------------------------------
    def describe(self) -> dict[str, Any]:
        capabilities = ["observe", "move_to", "wait", "home", "stop"]
        if self.gripper_pub is not None:
            capabilities.append("gripper")
        confirm = ["home"] + (["gripper"] if self.gripper_pub is not None else [])
        return {
            "name": self.args.name,
            "kind": "real",
            "capabilities": capabilities,
            "limits": {"max_step_m": self.args.max_step, "max_wait_ms": self.args.max_wait_ms},
            "workspace": {
                "x": [self.args.x_min, self.args.x_max],
                "y": [self.args.y_min, self.args.y_max],
            },
            "home": {"x": self.args.home_x, "y": self.args.home_y, "yaw_deg": self.args.home_yaw},
            "confirm_actions": confirm,
            "frame": "ROS map frame; x/y in metres; yaw in degrees counter-clockwise from +x.",
            "notes": (
                "Example Nav2 bridge. Navigation blocks this process while a goal runs; "
                "hardware e-stop and a production bridge with cancellation are still required."
            ),
        }

    def _wait_for_odom(self, timeout_s: float) -> bool:
        deadline = time.monotonic() + timeout_s
        while self._latest_odom is None and time.monotonic() < deadline:
            rclpy.spin_once(self, timeout_sec=0.1)
        return self._latest_odom is not None

    def _spin_briefly(self) -> None:
        for _ in range(4):
            rclpy.spin_once(self, timeout_sec=0.02)

    def observe(self) -> dict[str, Any]:
        if not self._wait_for_odom(self.args.observe_wait):
            raise RuntimeError(f"no odometry on {self.args.odom_topic} after {self.args.observe_wait:g}s")
        self._spin_briefly()
        pose = self._current_pose()
        assert pose is not None
        state: dict[str, Any] = {
            "frame_id": self._latest_odom.header.frame_id if self._latest_odom is not None else "",
            "odom_topic": self.args.odom_topic,
            "navigation": self.args.nav_action,
            "source": "ros2",
        }
        if self._odom_wall_time is not None:
            state["odom_age_s"] = round(time.monotonic() - self._odom_wall_time, 3)
        if self._latest_battery is not None:
            battery = self._latest_battery
            # BatteryState.percentage is 0..1; -1 means unknown.
            if battery.percentage >= 0:
                state["battery_percent"] = round(float(battery.percentage) * 100.0, 1)
            if battery.voltage > 0:
                state["battery_voltage"] = round(float(battery.voltage), 2)
        if self.gripper_pub is not None:
            state["commanded_gripper"] = self._gripper_state
        images: list[dict[str, str]] = []
        if self._latest_image is not None:
            data = bytes(self._latest_image.data)
            if data:
                images.append(
                    {
                        "mime": "image/jpeg",
                        "data_base64": base64.b64encode(data).decode("ascii"),
                        "label": "compressed camera",
                    }
                )
        summary = (
            f"robot at ({pose['x']:.2f}, {pose['y']:.2f}), yaw {pose['yaw_deg']:.1f}°"
            + (f", commanded gripper {self._gripper_state}" if self._gripper_state else "")
        )
        return {
            "pose": pose,
            "gripper": self._gripper_state,
            "holding": None,
            "state": state,
            "summary": summary,
            "text": (
                f"ROS 2 odometry: x={pose['x']:.3f}, y={pose['y']:.3f}, yaw={pose['yaw_deg']:.1f} deg. "
                "Objects are not detected by this example bridge; use coordinates from a map or additional adapters."
            ),
            "images": images,
        }

    def _zero_twist(self) -> None:
        self.cmd_vel_pub.publish(Twist())

    def _cancel_active_goal(self) -> None:
        handle = self._active_goal
        if handle is None:
            return
        try:
            future = handle.cancel_goal_async()
            deadline = time.monotonic() + 1.0
            while not future.done() and time.monotonic() < deadline:
                rclpy.spin_once(self, timeout_sec=0.05)
        except Exception:
            pass
        finally:
            self._active_goal = None

    def _navigate(self, x: float, y: float) -> dict[str, Any]:
        current = self._current_pose()
        if current is None:
            return {"ok": False, "message": "no odometry received yet"}
        if not self.nav_client.wait_for_server(timeout_sec=2.0):
            return {"ok": False, "message": f"Nav2 action server {self.args.nav_action!r} is not available"}
        goal = NavigateToPose.Goal()
        pose = PoseStamped()
        pose.header.frame_id = self.args.map_frame
        pose.header.stamp = self.get_clock().now().to_msg()
        pose.pose.position.x = float(x)
        pose.pose.position.y = float(y)
        qx, qy, qz, qw = yaw_to_quaternion(current["yaw_deg"])
        pose.pose.orientation.x = qx
        pose.pose.orientation.y = qy
        pose.pose.orientation.z = qz
        pose.pose.orientation.w = qw
        goal.pose = pose
        send_future = self.nav_client.send_goal_async(goal)
        deadline = time.monotonic() + self.args.nav_timeout
        while not send_future.done() and time.monotonic() < deadline:
            rclpy.spin_once(self, timeout_sec=0.05)
        if not send_future.done():
            return {"ok": False, "message": "navigation goal was not accepted before the timeout"}
        handle = send_future.result()
        if handle is None or not handle.accepted:
            return {"ok": False, "message": "navigation goal was rejected"}
        self._active_goal = handle
        result_future = handle.get_result_async()
        while not result_future.done() and time.monotonic() < deadline:
            rclpy.spin_once(self, timeout_sec=0.05)
        if not result_future.done():
            self._cancel_active_goal()
            return {"ok": False, "message": f"navigation timed out after {self.args.nav_timeout:g}s; goal cancelled"}
        self._active_goal = None
        wrapped = result_future.result()
        pose_now = self._pose_now() or current
        if wrapped is not None and wrapped.status == GoalStatus.STATUS_SUCCEEDED:
            return {
                "ok": True,
                "message": f"arrived at ({x:.2f}, {y:.2f})",
                "pose": pose_now,
                "gripper": self._gripper_state,
                "holding": None,
            }
        return {
            "ok": False,
            "message": f"navigation did not succeed (status {getattr(wrapped, 'status', 'unknown')})",
            "pose": pose_now,
            "gripper": self._gripper_state,
            "holding": None,
        }

    def act(self, command: str, args: dict[str, Any]) -> dict[str, Any]:
        if command == "move_to":
            x, y = float(args["x"]), float(args["y"])
            allowed, reason = self._check_goal(x, y)
            if not allowed:
                return {"ok": False, "message": reason, "pose": self._current_pose()}
            return self._navigate(x, y)
        if command == "home":
            allowed, reason = self._check_goal(self.args.home_x, self.args.home_y, check_step=False)
            if not allowed:
                return {"ok": False, "message": reason, "pose": self._current_pose()}
            return self._navigate(self.args.home_x, self.args.home_y)
        if command == "stop":
            self._cancel_active_goal()
            self._zero_twist()
            return {"ok": True, "message": "zero velocity sent; active navigation goal cancelled if present",
                    "pose": self._current_pose()}
        if command == "wait":
            ms = int(args.get("ms", 0))
            if ms < 0 or ms > self.args.max_wait_ms:
                return {"ok": False, "message": "wait is outside the bridge limit"}
            time.sleep(ms / 1000.0)
            return {"ok": True, "message": f"waited {ms} ms", "pose": self._current_pose()}
        if command == "gripper":
            if self.gripper_pub is None:
                return {"ok": False, "message": "no gripper topic configured"}
            state = str(args.get("state", "open"))
            if state not in {"open", "closed"}:
                return {"ok": False, "message": "gripper state must be open or close"}
            self.gripper_pub.publish(Bool(data=(state == "closed")))
            self._gripper_state = state
            return {"ok": True, "message": f"gripper {state} command published", "pose": self._current_pose(),
                    "gripper": state, "holding": None}
        return {"ok": False, "message": f"ROS 2 example bridge does not support {command!r}"}

    def shutdown(self) -> None:
        try:
            self._zero_twist()
        except Exception:
            pass
        self._cancel_active_goal()
        self.destroy_node()


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Example ROS 2 / Nav2 bridge for OpenSkyRUA")
    parser.add_argument("--name", default="ros2://amr")
    parser.add_argument("--odom-topic", default="odom")
    parser.add_argument("--battery-topic", default="battery_state")
    parser.add_argument("--camera-topic", default="", help="sensor_msgs/CompressedImage topic (optional)")
    parser.add_argument("--cmd-vel-topic", default="cmd_vel")
    parser.add_argument("--gripper-topic", default="", help="std_msgs/Bool gripper command topic (optional)")
    parser.add_argument("--nav-action", default="navigate_to_pose")
    parser.add_argument("--map-frame", default="map")
    parser.add_argument("--x-min", type=float, default=-5.0)
    parser.add_argument("--x-max", type=float, default=5.0)
    parser.add_argument("--y-min", type=float, default=-5.0)
    parser.add_argument("--y-max", type=float, default=5.0)
    parser.add_argument("--max-step", type=float, default=2.0, help="maximum goal distance per move_to command")
    parser.add_argument("--max-wait-ms", type=int, default=5000)
    parser.add_argument("--home-x", type=float, default=0.0)
    parser.add_argument("--home-y", type=float, default=0.0)
    parser.add_argument("--home-yaw", type=float, default=0.0, help="degrees")
    parser.add_argument("--nav-timeout", type=float, default=60.0)
    parser.add_argument("--observe-wait", type=float, default=5.0)
    return parser


def main() -> int:
    args = build_parser().parse_args()
    if args.max_step <= 0 or args.nav_timeout <= 0 or args.observe_wait < 0:
        sys.stderr.write("max-step, nav-timeout must be positive and observe-wait non-negative\n")
        return 2
    if args.x_min >= args.x_max or args.y_min >= args.y_max:
        sys.stderr.write("workspace bounds must have min < max\n")
        return 2
    if not (args.x_min <= args.home_x <= args.x_max and args.y_min <= args.home_y <= args.y_max):
        sys.stderr.write("home is outside the configured workspace\n")
        return 2
    rclpy.init()
    node: Ros2RobotBridge | None = None
    try:
        node = Ros2RobotBridge(args)
        for line in sys.stdin:
            if not line.strip():
                continue
            request_id = None
            try:
                request = json.loads(line)
                if not isinstance(request, dict):
                    raise ValueError("request must be a JSON object")
                request_id = request.get("id")
                method = request.get("method")
                params = request.get("params") or {}
                if method == "describe":
                    result = node.describe()
                elif method == "observe":
                    result = node.observe()
                elif method == "act":
                    result = node.act(str(params.get("command")), params.get("args") or {})
                elif method == "close":
                    print(json.dumps({"id": request_id, "result": {"closed": True}}), flush=True)
                    break
                else:
                    raise ValueError(f"unknown method: {method!r}")
                response = {"id": request_id, "result": result}
            except Exception as exc:
                response = {"id": request_id, "error": f"{type(exc).__name__}: {exc}"}
            print(json.dumps(response, ensure_ascii=False), flush=True)
    except KeyboardInterrupt:
        return 130
    finally:
        if node is not None:
            node.shutdown()
        try:
            rclpy.shutdown()
        except Exception:
            pass
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
