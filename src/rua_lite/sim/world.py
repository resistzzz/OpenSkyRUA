"""A deterministic planar robot world for offline demos and tests."""

from __future__ import annotations

import math
import re
from typing import Any

from ..types import ActionResult, Observation, Pose, ProtocolError, RuaError, wrap_degrees
from .render import render_scene

_CELL_ASPECT = 2.0


def _finite(value: Any, name: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(float(value)):
        raise RuaError(f"scene field {name} must be a finite number")
    return float(value)


def _positive(value: Any, name: str) -> float:
    number = _finite(value, name)
    if number <= 0:
        raise RuaError(f"scene field {name} must be > 0")
    return number


def _nonnegative(value: Any, name: str) -> float:
    number = _finite(value, name)
    if number < 0:
        raise RuaError(f"scene field {name} must be >= 0")
    return number


def _pose(value: Any, name: str) -> Pose:
    if not isinstance(value, dict):
        raise RuaError(f"scene field {name} must be an object with x, y and yaw_deg")
    try:
        return Pose(value.get("x"), value.get("y"), value.get("yaw_deg", 0.0))
    except ProtocolError as exc:
        raise RuaError(f"scene field {name} is invalid: {exc}") from exc


def _workspace(value: Any) -> dict[str, list[float]]:
    if not isinstance(value, dict):
        raise RuaError("scene field workspace must be an object with x and y ranges")
    out: dict[str, list[float]] = {}
    for axis in ("x", "y"):
        pair = value.get(axis)
        if not isinstance(pair, (list, tuple)) or len(pair) != 2:
            raise RuaError(f"scene workspace.{axis} must be [min, max]")
        lo = _finite(pair[0], f"workspace.{axis}[0]")
        hi = _finite(pair[1], f"workspace.{axis}[1]")
        if lo >= hi:
            raise RuaError(f"scene workspace.{axis} must have min < max")
        out[axis] = [lo, hi]
    return out


def _inside(workspace: dict[str, list[float]], x: float, y: float) -> bool:
    return workspace["x"][0] <= x <= workspace["x"][1] and workspace["y"][0] <= y <= workspace["y"][1]


class SimWorld:
    """A small, holonomic 2D world.

    Coordinates are metres in the robot's working plane.  The gripper is
    modelled as a suction/parallel-jaw abstraction: closing it while a movable
    object is within ``robot_radius + object_radius + grab_margin_m`` attaches
    that object, and opening it releases the object at the robot's current
    position.  There are no dynamics or collisions: actions move directly to
    the commanded pose and consume simulated time.
    """

    def __init__(self, scene: dict[str, Any]):
        if not isinstance(scene, dict):
            raise RuaError("a scene must be a JSON object")
        self.scene_id = str(scene.get("id") or "custom")
        self.title = str(scene.get("title") or self.scene_id)
        self.description = str(scene.get("description") or "")

        robot = scene.get("robot") or {}
        if not isinstance(robot, dict):
            raise RuaError("scene robot must be an object")
        self.robot_name = str(robot.get("name") or f"sim://{self.scene_id}")
        self.robot_radius = _positive(robot.get("radius_m", 0.14), "robot.radius_m")

        self.workspace = _workspace(scene.get("workspace") or {"x": [-1.0, 1.0], "y": [-1.0, 1.0]})
        self.start_pose = _pose(robot.get("start") or {"x": 0.0, "y": 0.0, "yaw_deg": 0.0}, "robot.start")
        self.home = _pose(robot.get("home") or self.start_pose.to_dict(), "robot.home")
        for name, pose in (("robot.start", self.start_pose), ("robot.home", self.home)):
            if not _inside(self.workspace, pose.x, pose.y):
                raise RuaError(f"scene {name} is outside the workspace")

        limits = scene.get("limits") or {}
        if not isinstance(limits, dict):
            raise RuaError("scene limits must be an object")
        self.limits = {
            "max_step_m": _positive(limits.get("max_step_m", 0.5), "limits.max_step_m"),
            "max_rotate_deg": _positive(limits.get("max_rotate_deg", 180.0), "limits.max_rotate_deg"),
            "max_wait_ms": _nonnegative(limits.get("max_wait_ms", 5000), "limits.max_wait_ms"),
        }
        self.speed_mps = _positive(scene.get("speed_mps", 0.6), "speed_mps")
        self.rotate_dps = _positive(scene.get("rotate_dps", 90.0), "rotate_dps")
        self.grab_margin_m = _nonnegative(scene.get("grab_margin_m", 0.05), "grab_margin_m")

        self.objects: list[dict[str, Any]] = []
        seen_objects: set[str] = set()
        for index, raw in enumerate(scene.get("objects") or []):
            if not isinstance(raw, dict):
                raise RuaError(f"object #{index} must be an object")
            ident = raw.get("id")
            if not isinstance(ident, str) or not ident.strip():
                raise RuaError(f"object #{index} needs a non-empty string id")
            if ident in seen_objects:
                raise RuaError(f"duplicate object id {ident!r}")
            seen_objects.add(ident)
            x = _finite(raw.get("x"), f"objects.{ident}.x")
            y = _finite(raw.get("y"), f"objects.{ident}.y")
            if not _inside(self.workspace, x, y):
                raise RuaError(f"object {ident!r} is outside the workspace")
            radius = _positive(raw.get("radius", 0.08), f"objects.{ident}.radius")
            obj = {
                "id": ident,
                "label": str(raw.get("label") or ident),
                "x": x,
                "y": y,
                "radius": radius,
                "color": str(raw.get("color") or "#64748b"),
                "movable": bool(raw.get("movable", True)),
            }
            self.objects.append(obj)

        self.zones: list[dict[str, Any]] = []
        seen_zones: set[str] = set()
        for index, raw in enumerate(scene.get("zones") or []):
            if not isinstance(raw, dict):
                raise RuaError(f"zone #{index} must be an object")
            ident = raw.get("id")
            if not isinstance(ident, str) or not ident.strip():
                raise RuaError(f"zone #{index} needs a non-empty string id")
            if ident in seen_zones:
                raise RuaError(f"duplicate zone id {ident!r}")
            seen_zones.add(ident)
            x = _finite(raw.get("x"), f"zones.{ident}.x")
            y = _finite(raw.get("y"), f"zones.{ident}.y")
            if not _inside(self.workspace, x, y):
                raise RuaError(f"zone {ident!r} is outside the workspace")
            self.zones.append(
                {
                    "id": ident,
                    "label": str(raw.get("label") or ident),
                    "x": x,
                    "y": y,
                    "radius": _positive(raw.get("radius", 0.2), f"zones.{ident}.radius"),
                    "color": str(raw.get("color") or "#2563eb"),
                }
            )

        self._initial_objects = [dict(obj) for obj in self.objects]
        self.reset()

    # -- state -----------------------------------------------------------
    def reset(self) -> None:
        self.x = self.start_pose.x
        self.y = self.start_pose.y
        self.yaw_deg = self.start_pose.yaw_deg
        self.gripper = "open"
        self.holding: str | None = None
        self.time_s = 0.0
        # object positions are mutated when objects are carried
        for obj, initial in zip(self.objects, self._initial_objects, strict=True):
            obj.clear()
            obj.update(initial)

    @property
    def pose(self) -> Pose:
        return Pose(self.x, self.y, self.yaw_deg)

    def _find_object(self, ident: str) -> dict[str, Any] | None:
        return next((obj for obj in self.objects if obj["id"] == ident), None)

    def _sync_held_to_robot(self) -> None:
        if self.holding:
            obj = self._find_object(self.holding)
            if obj is not None:
                obj["x"] = self.x
                obj["y"] = self.y

    def _result(self, ok: bool, message: str) -> ActionResult:
        return ActionResult(ok, message, pose=self.pose, gripper=self.gripper, holding=self.holding)

    # -- actions ---------------------------------------------------------
    def act(self, verb: str, args: dict[str, Any]) -> ActionResult:
        """Execute one actuator command with simulator-side limit checks."""
        if verb == "move_to":
            x = _finite(args.get("x"), "move_to.x")
            y = _finite(args.get("y"), "move_to.y")
            if not _inside(self.workspace, x, y):
                return self._result(False, "target is outside the simulator workspace")
            distance = math.hypot(x - self.x, y - self.y)
            if distance > self.limits["max_step_m"] + 1e-6:
                return self._result(
                    False,
                    f"move is {distance:.3f} m, above max_step_m {self.limits['max_step_m']:g}",
                )
            self.x, self.y = x, y
            self.time_s += distance / self.speed_mps
            self._sync_held_to_robot()
            return self._result(True, f"moved to ({x:.3f}, {y:.3f})")

        if verb == "rotate":
            deg = _finite(args.get("deg"), "rotate.deg")
            if abs(deg) > self.limits["max_rotate_deg"] + 1e-6:
                return self._result(
                    False,
                    f"rotation of {deg:g}° is above max_rotate_deg {self.limits['max_rotate_deg']:g}",
                )
            self.yaw_deg = wrap_degrees(self.yaw_deg + deg)
            self.time_s += abs(deg) / self.rotate_dps
            return self._result(True, f"rotated to yaw {self.yaw_deg:.1f}°")

        if verb == "gripper":
            state = args.get("state")
            if state == "open":
                if self.holding:
                    released = self.holding
                    self.holding = None
                    self.gripper = "open"
                    self.time_s += 0.1
                    return self._result(True, f"released {released}")
                self.gripper = "open"
                return self._result(True, "gripper open")
            if state == "closed":
                if self.holding:
                    return self._result(True, f"already holding {self.holding}")
                if self.gripper == "closed":
                    return self._result(False, "gripper is already closed and not holding anything")
                self.gripper = "closed"
                self.time_s += 0.1
                nearest: tuple[float, dict[str, Any]] | None = None
                for obj in self.objects:
                    if not obj["movable"]:
                        continue
                    gap = math.hypot(obj["x"] - self.x, obj["y"] - self.y)
                    reach = self.robot_radius + float(obj["radius"]) + self.grab_margin_m
                    if gap <= reach and (nearest is None or gap < nearest[0]):
                        nearest = (gap, obj)
                if nearest is None:
                    return self._result(False, "gripper closed but no object is within grab range")
                obj = nearest[1]
                self.holding = str(obj["id"])
                obj["x"], obj["y"] = self.x, self.y
                return self._result(True, f"grasped {self.holding}")
            return self._result(False, "gripper state must be open or close")

        if verb == "wait":
            ms = args.get("ms")
            if isinstance(ms, bool) or not isinstance(ms, (int, float)):
                return self._result(False, "wait ms must be a number")
            ms = int(ms)
            if ms < 0 or ms > self.limits["max_wait_ms"] + 1e-6:
                return self._result(False, f"wait {ms} ms is outside the simulator limit")
            self.time_s += ms / 1000.0
            return self._result(True, f"waited {ms} ms")

        if verb == "home":
            distance = math.hypot(self.home.x - self.x, self.home.y - self.y)
            self.x, self.y, self.yaw_deg = self.home.x, self.home.y, self.home.yaw_deg
            self.time_s += distance / self.speed_mps
            self._sync_held_to_robot()
            return self._result(True, "moved to home")

        if verb == "stop":
            return self._result(True, "stop acknowledged")

        return self._result(False, f"simulator does not support command {verb!r}")

    # -- observations ----------------------------------------------------
    def _object_view(self, obj: dict[str, Any]) -> dict[str, Any]:
        return {
            "id": obj["id"],
            "label": obj["label"],
            "x": round(float(obj["x"]), 4),
            "y": round(float(obj["y"]), 4),
            "radius": round(float(obj["radius"]), 4),
            "color": obj["color"],
            "movable": bool(obj["movable"]),
            "held": obj["id"] == self.holding,
        }

    def _zone_view(self, zone: dict[str, Any]) -> dict[str, Any]:
        return {
            "id": zone["id"],
            "label": zone["label"],
            "x": round(float(zone["x"]), 4),
            "y": round(float(zone["y"]), 4),
            "radius": round(float(zone["radius"]), 4),
            "color": zone["color"],
        }

    def _in_zones(self, objects: list[dict[str, Any]]) -> dict[str, list[str]]:
        out: dict[str, list[str]] = {}
        for obj in objects:
            names = [
                zone["id"]
                for zone in self.zones
                if math.hypot(obj["x"] - zone["x"], obj["y"] - zone["y"]) <= zone["radius"]
            ]
            out[obj["id"]] = names
        return out

    def render_snapshot(self) -> dict[str, Any]:
        return {
            "id": self.scene_id,
            "title": self.title,
            "workspace": {axis: list(bounds) for axis, bounds in self.workspace.items()},
            "robot": {
                "x": self.x,
                "y": self.y,
                "yaw_deg": self.yaw_deg,
                "radius_m": self.robot_radius,
            },
            "objects": [self._object_view(obj) for obj in self.objects],
            "zones": [self._zone_view(zone) for zone in self.zones],
            "held": [self.holding] if self.holding else [],
        }

    def render_png(self) -> bytes:
        return render_scene(self.render_snapshot())

    def observe(self) -> Observation:
        objects = [self._object_view(obj) for obj in self.objects]
        zones = [self._zone_view(zone) for zone in self.zones]
        state = {
            "objects": objects,
            "zones": zones,
            "objects_in_zones": self._in_zones(objects),
            "time_s": round(self.time_s, 3),
        }
        holding_text = f", holding {self.holding}" if self.holding else ""
        summary = (
            f"robot at ({self.x:.2f}, {self.y:.2f}), yaw {self.yaw_deg:.1f}°, "
            f"gripper {self.gripper}{holding_text}"
        )
        return Observation(
            pose=self.pose,
            gripper=self.gripper,
            holding=self.holding,
            state=state,
            text=self._ascii_map(),
            summary=summary,
        )

    def _markers(self) -> tuple[dict[str, str], dict[str, str]]:
        used = {"R", "."}  # robot and empty-cell marker
        zone_markers: dict[str, str] = {}
        for zone in self.zones:
            label = f"{zone['id']} {zone.get('label', '')}".lower()
            preferred = "Z"
            if any(word in label for word in ("drop", "place", "投放", "放置", "目标")):
                preferred = "D"
            elif any(word in label for word in ("dock", "charg", "充电", "停靠")):
                preferred = "C"
            marker = preferred if preferred not in used else None
            if marker is None:
                marker = next((ch for ch in "ABCDEFGHIJKLMNOPQRSTUVWXYZ" if ch not in used), "?")
            used.add(marker)
            zone_markers[zone["id"]] = marker

        color_marks = {
            "red": "r",
            "orange": "o",
            "yellow": "y",
            "green": "g",
            "cyan": "c",
            "blue": "b",
            "purple": "p",
            "black": "k",
            "white": "w",
            "gray": "e",
            "grey": "e",
        }
        object_markers: dict[str, str] = {}
        for obj in self.objects:
            words = re.findall(r"[a-z]+", f"{obj.get('label', '')} {obj['id']}".lower())
            preferred = next((color_marks[word] for word in words if word in color_marks), None)
            if preferred is None:
                letters = re.findall(r"[a-z]", obj["id"].lower())
                preferred = letters[0] if letters else "*"
            if preferred in used:
                preferred = next((ch for ch in "abcdefghijklmnopqrstuvwxyz" if ch not in used), "*")
            used.add(preferred)
            object_markers[obj["id"]] = preferred
        return zone_markers, object_markers

    def _ascii_map(self) -> str:
        cols = 40
        width_m = self.workspace["x"][1] - self.workspace["x"][0]
        height_m = self.workspace["y"][1] - self.workspace["y"][0]
        rows = max(1, int(round(cols * (height_m / width_m) / _CELL_ASPECT)))
        grid = [["." for _ in range(cols)] for _ in range(rows)]
        zone_markers, object_markers = self._markers()

        def cell(x: float, y: float) -> tuple[int, int]:
            col = int((x - self.workspace["x"][0]) / width_m * cols)
            row = int((self.workspace["y"][1] - y) / height_m * rows)
            return max(0, min(cols - 1, col)), max(0, min(rows - 1, row))

        # Zones are areas.
        for zone in self.zones:
            marker = zone_markers[zone["id"]]
            for row in range(rows):
                for col in range(cols):
                    cx = self.workspace["x"][0] + (col + 0.5) / cols * width_m
                    cy = self.workspace["y"][1] - (row + 0.5) / rows * height_m
                    if math.hypot(cx - zone["x"], cy - zone["y"]) <= zone["radius"]:
                        grid[row][col] = marker

        for obj in self.objects:
            col, row = cell(obj["x"], obj["y"])
            grid[row][col] = object_markers[obj["id"]]

        col, row = cell(self.x, self.y)
        grid[row][col] = "R"

        legend_parts = ["R robot"]
        if self.holding:
            legend_parts[0] = f"R robot (holding {self.holding})"
        for obj in self.objects:
            legend_parts.append(f"{object_markers[obj['id']]} {obj.get('label') or obj['id']}")
        for zone in self.zones:
            legend_parts.append(f"{zone_markers[zone['id']]} {zone.get('label') or zone['id']}")
        lines = ["top-down map (+x right, +y up; '.' empty):"]
        lines.extend("".join(row) for row in grid)
        lines.append("legend: " + " | ".join(legend_parts))
        return "\n".join(lines)


__all__ = ["SimWorld"]
