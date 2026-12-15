"""High-level RUA Lite adapter and skill layer for LIBERO tabletop tasks.

This module lives outside the ``rua_lite`` wheel and is optional.  It exposes
LIBERO's Panda/OSC environment through RUA Lite's planar action grammar:

* ``move_to X Y`` moves the gripper to a hover plane above ``(X, Y)``.
* ``gripper close`` performs a top-down grasp attempt and lift when the gripper
  is above a movable object.
* ``gripper open`` releases a held object at the current hover pose.

The vertical motion required for grasping/releasing is part of these skills;
the model plans with planar coordinates and the same fixed command grammar as
every other RUA Lite adapter.  Object and zone XY positions come from the
simulator's observation keys (privileged state), not from vision.
"""

from __future__ import annotations

import io
import math
from collections.abc import Iterable, Sequence
from typing import Any

import numpy as np
from PIL import Image as PILImage

from rua_lite.adapters.base import BaseAdapter
from rua_lite.types import ActionResult, Image, Observation, Pose, RobotSpec

try:  # running as a script in benchmarks/libero or as part of a package
    from .bddl_goal import label_from_name
except ImportError:  # pragma: no cover - exercised by the benchmark runner
    from bddl_goal import label_from_name

# Skill/tuning constants.  These were calibrated on LIBERO-Object tasks with
# the Panda OSC controller (20 Hz control, 0.05 m positional output range).
DEFAULT_ACTION_GAIN = 20.0
DEFAULT_MOVE_TOL = 0.008
DEFAULT_MOVE_STEPS = 140
DEFAULT_CLOSE_STEPS = 10
DEFAULT_OPEN_STEPS = 10
DEFAULT_SETTLE_STEPS = 18
DEFAULT_GRASP_OFFSETS = (0.0, 0.02, 0.04, -0.01)
DEFAULT_GRASP_TOL = 0.075
DEFAULT_PICK_Z = 0.12

# The LIBERO-Object scenes place objects and the basket inside roughly this
# area.  The adapter still re-checks goals and step distances for its skills.
DEFAULT_WORKSPACE = {"x": [-0.40, 0.40], "y": [-0.40, 0.40]}
DEFAULT_MAX_STEP_M = 0.80
DEFAULT_MAX_WAIT_MS = 2000.0


class LiberoAdapter(BaseAdapter):
    """Translate RUA Lite commands into LIBERO end-effector skills."""

    def __init__(
        self,
        env: Any,
        initial_obs: dict[str, Any],
        *,
        suite_name: str,
        task_id: int,
        task_name: str,
        language: str,
        zone_object: str,
        target_object: str | None = None,
        init_state_id: int = 0,
        action_gain: float = DEFAULT_ACTION_GAIN,
        grasp_offsets: Sequence[float] = DEFAULT_GRASP_OFFSETS,
        render: bool = True,
        image_width: int = 256,
        image_height: int = 256,
        workspace: dict[str, list[float]] | None = None,
        max_step_m: float = DEFAULT_MAX_STEP_M,
        max_wait_ms: float = DEFAULT_MAX_WAIT_MS,
        horizon: int = 6000,
    ) -> None:
        self.env = env
        self.suite_name = suite_name
        self.task_id = int(task_id)
        self.task_name = task_name
        self.language = language
        self.zone_object = zone_object
        self.target_object = target_object  # kept for reporting, not shown to the model
        self.init_state_id = int(init_state_id)
        self.action_gain = float(action_gain)
        self.grasp_offsets = tuple(float(value) for value in grasp_offsets)
        self.render = bool(render)
        self.image_width = int(image_width)
        self.image_height = int(image_height)
        self.horizon = int(horizon)
        self.obs = initial_obs
        self.env_steps = 0
        self._episode_done = False

        objects_dict = getattr(getattr(env, "env", env), "objects_dict", {}) or {}
        observed = set(initial_obs.keys()) if isinstance(initial_obs, dict) else set()
        self._object_names = [
            name
            for name in sorted(objects_dict.keys())
            if f"{name}_pos" in observed and name != zone_object
        ]
        self._zone_names = {zone_object}

        eef = self._eef()
        self._initial_eef = eef.copy()
        self._hover_z = float(eef[2])
        self._gripper = "open"
        self._holding: str | None = None
        self._success = False
        self.workspace = (
            {axis: [float(bounds[0]), float(bounds[1])] for axis, bounds in workspace.items()}
            if workspace
            else {axis: list(bounds) for axis, bounds in DEFAULT_WORKSPACE.items()}
        )
        self._spec = RobotSpec(
            name=f"libero://{suite_name}/{self.task_id}",
            kind="simulated",
            capabilities=("observe", "move_to", "gripper", "wait", "home", "stop"),
            limits={"max_step_m": float(max_step_m), "max_wait_ms": float(max_wait_ms)},
            workspace=self.workspace,
            home=Pose(float(self._initial_eef[0]), float(self._initial_eef[1]), 0.0),
            confirm_actions=(),
            frame=(
                "LIBERO world frame: x/y in metres on the table plane; yaw degrees CCW from +x. "
                "move_to drives the gripper on a fixed hover plane; gripper close/open handle vertical "
                "grasp and release."
            ),
            notes=(
                "LIBERO benchmark adapter. move_to X Y moves the gripper above (X,Y). "
                "gripper close while above an object grasps and lifts it; gripper open releases it at "
                "the current position. Use the object and zone coordinates from state; state also "
                "reports task_success. Positions are simulator observations, not vision estimates."
            ),
        )

    # -- adapter contract -------------------------------------------------
    @property
    def holding(self) -> str | None:
        return self._holding

    @property
    def gripper(self) -> str:
        return self._gripper

    def describe(self) -> RobotSpec:
        return self._spec

    def close(self) -> None:
        try:
            self.env.close()
        except Exception:
            pass

    def observe(self) -> Observation:
        success = self._check_success()
        eef = self._eef()
        objects = [self._object_view(name) for name in self._object_names]
        zones = [self._zone_view(self.zone_object)] if self.zone_object else []
        state: dict[str, Any] = {
            "task": self.language,
            "objects": objects,
            "zones": zones,
            "task_success": bool(success),
            "env_steps": int(self.env_steps),
        }
        holding_text = f", holding {self._holding}" if self._holding else ""
        summary = (
            f"LIBERO gripper at ({eef[0]:.2f}, {eef[1]:.2f}), {self._gripper}{holding_text}; "
            f"task_success={str(bool(success)).lower()}"
        )
        lines = [
            f"LIBERO task: {self.language}",
            f"task_success: {str(bool(success)).lower()}",
            f"gripper: {self._gripper}",
            "objects:",
        ]
        for item in objects:
            lines.append(f"- {item['label']} ({item['id']}) at ({item['x']:.3f}, {item['y']:.3f})")
        lines.append("zones:")
        for item in zones:
            lines.append(f"- {item['label']} ({item['id']}) at ({item['x']:.3f}, {item['y']:.3f})")
        images: list[Image] = []
        if self.render:
            png = self._render_png()
            if png:
                images.append(Image(png, "image/png", "agentview"))
        return Observation(
            pose=Pose(float(eef[0]), float(eef[1]), 0.0),
            gripper=self._gripper,
            holding=self._holding,
            state=state,
            text="\n".join(lines),
            summary=summary,
            images=images,
        )

    def act(self, verb: str, args: dict) -> ActionResult:
        if verb == "move_to":
            return self._skill_move_to(args)
        if verb == "gripper":
            state = args.get("state")
            if state == "closed":
                return self._skill_grasp()
            if state == "open":
                return self._skill_release()
            return self._result(False, "gripper state must be open or close")
        if verb == "home":
            return self._skill_home()
        if verb == "wait":
            return self._skill_wait(args)
        if verb == "stop":
            self._step(self._zero_action())
            return self._result(True, "stop acknowledged")
        return self._result(False, f"LIBERO adapter does not support {verb!r}")

    # -- skill implementations -------------------------------------------
    def _skill_move_to(self, args: dict) -> ActionResult:
        x = float(args["x"])
        y = float(args["y"])
        target = np.array([x, y, self._hover_z], dtype=float)
        gripper_action = 1.0 if self._holding else -1.0
        reached = self._move_eef(target, gripper_action=gripper_action, max_steps=DEFAULT_MOVE_STEPS)
        self._refresh_holding()
        if self._episode_done:
            return self._result(False, "LIBERO episode horizon reached")
        if not reached:
            eef = self._eef()
            return self._result(
                False,
                f"could not converge above ({x:.3f}, {y:.3f}); gripper at ({eef[0]:.3f}, {eef[1]:.3f})",
            )
        return self._result(True, f"moved above ({x:.3f}, {y:.3f})")

    def _skill_grasp(self) -> ActionResult:
        if self._holding is not None:
            return self._result(True, f"already holding {self._holding}")
        if self._episode_done:
            return self._result(False, "LIBERO episode horizon reached")
        candidate = self._object_under_eef()
        if candidate is None:
            return self._result(
                False,
                "no pickable object is close to the gripper; move_to that object's x,y first",
            )
        self._skill_open_gripper()
        attempts: list[str] = []
        for offset in self.grasp_offsets:
            if self._episode_done:
                break
            obj = self._object_xyz(candidate)
            target_xy = obj[:2]
            z_before = float(obj[2])
            grasp_z = float(max(0.006, z_before + offset))
            self._move_eef(np.array([target_xy[0], target_xy[1], self._hover_z]), -1.0)
            self._move_eef(np.array([target_xy[0], target_xy[1], grasp_z]), -1.0, max_steps=90)
            self._command_gripper(1.0, DEFAULT_CLOSE_STEPS)
            self._move_eef(np.array([target_xy[0], target_xy[1], self._hover_z]), 1.0, max_steps=110)
            current = self._object_xyz(candidate)
            eef = self._eef()
            lifted = (
                float(current[2]) > 0.12
                and float(current[2]) > z_before + 0.04
                and math.hypot(float(current[0] - eef[0]), float(current[1] - eef[1])) < 0.12
            )
            if lifted:
                self._holding = candidate
                self._gripper = "closed"
                self._refresh_holding()
                return self._result(
                    True,
                    f"grasped {label_from_name(candidate)} ({candidate}) at offset {offset:+.2f} m and lifted it",
                    gripper="closed",
                    holding=candidate,
                )
            attempts.append(f"{offset:+.2f}")
            self._skill_open_gripper()
            # Follow the object if the failed attempt nudged it.
            if f"{candidate}_pos" in self.obs:
                current = self._object_xyz(candidate)
                self._move_eef(
                    np.array([float(current[0]), float(current[1]), self._hover_z]), -1.0, max_steps=80
                )
        return self._result(
            False,
            f"grasp failed for {candidate} after offsets {', '.join(attempts) or 'none'}; "
            "reposition over the object and retry",
        )

    def _skill_release(self) -> ActionResult:
        if self._holding is None:
            return self._result(True, "gripper is already open and not holding anything")
        held = self._holding
        self._command_gripper(-1.0, DEFAULT_OPEN_STEPS)
        self._gripper = "open"
        self._holding = None
        # Let the object settle and the task predicate update.
        for _ in range(DEFAULT_SETTLE_STEPS):
            if self._episode_done:
                break
            self._step(self._zero_action())
        success = self._check_success()
        message = f"released {label_from_name(held)}"
        if success:
            message += "; task_success=true"
        return self._result(True, message, gripper="open", holding=None)

    def _skill_home(self) -> ActionResult:
        target = np.array(
            [float(self._initial_eef[0]), float(self._initial_eef[1]), float(self._initial_eef[2])],
            dtype=float,
        )
        gripper_action = 1.0 if self._holding else -1.0
        reached = self._move_eef(target, gripper_action=gripper_action, max_steps=DEFAULT_MOVE_STEPS)
        if reached:
            return self._result(True, "returned to the initial gripper hover pose")
        return self._result(False, "could not reach the initial gripper pose")

    def _skill_wait(self, args: dict) -> ActionResult:
        ms = int(args["ms"])
        steps = max(1, int(math.ceil(ms / 50.0)))
        for _ in range(steps):
            if self._episode_done:
                break
            self._step(self._zero_action())
        return self._result(True, f"waited {ms} ms ({steps} LIBERO steps)")

    def _skill_open_gripper(self) -> None:
        if self._holding is not None:
            return
        self._command_gripper(-1.0, DEFAULT_OPEN_STEPS)
        self._gripper = "open"

    # -- low-level control -------------------------------------------------
    def _eef(self) -> np.ndarray:
        return np.asarray(self.obs["robot0_eef_pos"], dtype=float)

    def _object_xyz(self, name: str) -> np.ndarray:
        return np.asarray(self.obs[f"{name}_pos"], dtype=float)

    def _object_under_eef(self) -> str | None:
        eef = self._eef()
        nearest: tuple[float, str] | None = None
        for name in self._object_names:
            if f"{name}_pos" not in self.obs:
                continue
            obj = self._object_xyz(name)
            distance = math.hypot(float(obj[0] - eef[0]), float(obj[1] - eef[1]))
            if distance <= DEFAULT_GRASP_TOL and (nearest is None or distance < nearest[0]):
                nearest = (distance, name)
        return nearest[1] if nearest else None

    def _zero_action(self) -> np.ndarray:
        return np.zeros(7, dtype=float)

    def _step(self, action: Iterable[float]) -> None:
        if self._episode_done:
            return
        obs, _reward, done, _info = self.env.step(np.asarray(tuple(action), dtype=float))
        self.obs = obs
        self.env_steps += 1
        self._episode_done = bool(done)

    def _command_gripper(self, value: float, steps: int) -> None:
        for _ in range(int(steps)):
            if self._episode_done:
                return
            self._step([0.0, 0.0, 0.0, 0.0, 0.0, 0.0, float(value)])

    def _move_eef(
        self,
        target: np.ndarray,
        gripper_action: float,
        *,
        max_steps: int = DEFAULT_MOVE_STEPS,
        tol: float = DEFAULT_MOVE_TOL,
    ) -> bool:
        target = np.asarray(target, dtype=float)
        for _ in range(int(max_steps)):
            if self._episode_done:
                return False
            eef = self._eef()
            error = target - eef
            if float(np.linalg.norm(error)) <= tol:
                return True
            position = np.clip(error * self.action_gain, -1.0, 1.0)
            action = np.array(
                [position[0], position[1], position[2], 0.0, 0.0, 0.0, float(gripper_action)],
                dtype=float,
            )
            self._step(action)
        return False

    def _object_below_ok(self, name: str) -> bool:
        obj = self._object_xyz(name)
        return float(obj[2]) > DEFAULT_PICK_Z

    def _refresh_holding(self) -> None:
        if self._holding is None:
            return
        try:
            obj = self._object_xyz(self._holding)
            eef = self._eef()
        except KeyError:
            self._holding = None
            return
        horizontal = math.hypot(float(obj[0] - eef[0]), float(obj[1] - eef[1]))
        if float(obj[2]) <= 0.12 or horizontal > 0.12:
            self._holding = None
            self._gripper = "open"

    def _check_success(self) -> bool:
        try:
            self._success = bool(self.env.check_success())
        except Exception:
            self._success = False
        return self._success

    # -- observation helpers ----------------------------------------------
    def _object_view(self, name: str) -> dict[str, Any]:
        obj = self._object_xyz(name)
        return {
            "id": name,
            "label": label_from_name(name),
            "x": round(float(obj[0]), 4),
            "y": round(float(obj[1]), 4),
        }

    def _zone_view(self, name: str) -> dict[str, Any]:
        obj = self._object_xyz(name)
        return {
            "id": name,
            "label": label_from_name(name),
            "x": round(float(obj[0]), 4),
            "y": round(float(obj[1]), 4),
        }

    def _render_png(self) -> bytes | None:
        try:
            raw = self.env.sim.render(
                width=self.image_width,
                height=self.image_height,
                camera_name="agentview",
            )
            array = np.asarray(raw)
            if array.ndim != 3 or array.shape[2] < 3:
                return None
            # MuJoCo's offscreen image is vertically flipped in this stack.
            array = array[::-1, :, :3].astype(np.uint8)
            buffer = io.BytesIO()
            PILImage.fromarray(array).save(buffer, format="PNG")
            return buffer.getvalue()
        except Exception:
            return None

    def _result(
        self,
        ok: bool,
        message: str,
        *,
        gripper: str | None = None,
        holding: str | None = None,
    ) -> ActionResult:
        eef = self._eef()
        return ActionResult(
            ok=ok,
            message=message,
            pose=Pose(float(eef[0]), float(eef[1]), 0.0),
            gripper=self._gripper if gripper is None else gripper,
            holding=self._holding if holding is None else holding,
        )


__all__ = ["DEFAULT_WORKSPACE", "LiberoAdapter"]
