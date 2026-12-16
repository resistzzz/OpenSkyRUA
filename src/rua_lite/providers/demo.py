"""An offline, scripted "model" for demos and tests.

It is deliberately not a language model.  It reads the same task, robot spec
and observation blocks that a real model sees, and writes a valid command plan
for a few simple planar tasks: pick-and-place, navigating to a zone, and going
home.  It is good enough to exercise the whole harness without a network or
an API key, and to make the robot simulator useful out of the box.
"""

from __future__ import annotations

import math
import re
from collections.abc import Iterable, Iterator
from typing import Any

from ..wire import DIRECTIVE_PREFIX, TASK_PREFIX, observation_from_user, spec_from_system
from .base import BaseProvider, ChatRequest, StreamEvent

_COLOR_ALIASES = {
    "red": ("red", "红", "红色"),
    "orange": ("orange", "橙", "橙色"),
    "yellow": ("yellow", "黄", "黄色"),
    "green": ("green", "绿", "绿色"),
    "cyan": ("cyan", "青", "青色"),
    "blue": ("blue", "蓝", "蓝色"),
    "purple": ("purple", "紫", "紫色"),
    "black": ("black", "黑", "黑色"),
    "white": ("white", "白", "白色"),
    "grey": ("grey", "gray", "灰", "灰色"),
}
_DROP_ALIASES = ("投放区", "放置区", "目标区", "投放", "放置", "落点")
_DOCK_ALIASES = ("充电区", "停靠区", "充电桩", "充电", "停靠", "码头")
_PICK_WORDS = ("pick", "grab", "grasp", "put", "抓", "拿", "拿起", "捡")
_NAV_WORDS = ("navigate", "go to", "drive to", "move to", "前往", "导航", "去", "开到")
_HOME_WORDS = ("go home", "return home", "home", "原点", "回家", "返回初始")


def _quote(text: str) -> str:
    return '"' + text.replace("\\", "\\\\").replace('"', '\\"').replace("\n", " ") + '"'


def _has_word(text: str, term: str) -> bool:
    if not term:
        return False
    if term.isascii():
        return re.search(rf"(?<![a-z0-9]){re.escape(term)}(?![a-z0-9])", text) is not None
    return term in text


def _entity_terms(kind: str, entity: dict[str, Any]) -> set[str]:
    ident = str(entity.get("id", ""))
    label = str(entity.get("label", ""))
    terms: set[str] = {ident, ident.replace("_", " "), ident.replace("-", " "), label}
    joined = f"{ident} {label}".lower()
    tokens = set(re.findall(r"[a-z]+", joined))
    for color, aliases in _COLOR_ALIASES.items():
        if color in tokens:
            terms.update(aliases)
    # Labels in real scenes often carry extra attributes or identifiers
    # ("bigger_alphabet_soup_1", "red_basket_1", "akita_black_bowl_1") while
    # the task names the object by a shorter noun phrase ("alphabet soup",
    # "basket", "bowl"). Add trailing word suffixes so such references match
    # without discarding the existing full-name and color matches.
    suffix_source = label or ident
    words = re.findall(r"[a-z]+", suffix_source.lower())
    if len(words) > 1:
        for start in range(1, len(words)):
            suffix = " ".join(words[start:])
            if len(suffix) >= 3:
                terms.add(suffix)
    if kind == "zone":
        if any(word in joined for word in ("drop", "place", "bin", "goal", "target")):
            terms.update(_DROP_ALIASES)
        if any(word in joined for word in ("dock", "charge")):
            terms.update(_DOCK_ALIASES)
    return {term.strip().lower() for term in terms if term and term.strip()}


def _match_entity(task: str, kind: str, entities: Iterable[dict[str, Any]]) -> dict[str, Any] | None:
    # Prefer the most specific label that occurs in the task. Without scoring,
    # a generic suffix such as "cube" could select the first cube before the
    # task's "blue cube" label is considered.
    best_entity: dict[str, Any] | None = None
    best_score: tuple[int, int] = (0, 0)
    for entity in entities:
        entity_score = (0, 0)
        for term in _entity_terms(kind, entity):
            if not _has_word(task, term):
                continue
            score = (len(term.split()), len(term))
            if score > entity_score:
                entity_score = score
        if entity_score > best_score:
            best_score = entity_score
            best_entity = entity
    return best_entity


def _float(value: Any) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    out = float(value)
    return out if math.isfinite(out) else None


def _normalize_objects(payload: dict[str, Any]) -> list[dict[str, Any]]:
    state = payload.get("state") or {}
    raw = state.get("objects") if isinstance(state, dict) else None
    objects: list[dict[str, Any]] = []
    if not isinstance(raw, list):
        return objects
    for item in raw:
        if not isinstance(item, dict):
            continue
        ident = item.get("id")
        x, y = _float(item.get("x")), _float(item.get("y"))
        if not isinstance(ident, str) or x is None or y is None:
            continue
        if not bool(item.get("movable", True)):
            continue
        objects.append({**item, "x": x, "y": y})
    return objects


def _normalize_zones(payload: dict[str, Any]) -> list[dict[str, Any]]:
    state = payload.get("state") or {}
    raw = state.get("zones") if isinstance(state, dict) else None
    zones: list[dict[str, Any]] = []
    if not isinstance(raw, list):
        return zones
    for item in raw:
        if not isinstance(item, dict):
            continue
        ident = item.get("id")
        x, y = _float(item.get("x")), _float(item.get("y"))
        radius = _float(item.get("radius", 0.2)) or 0.2
        if not isinstance(ident, str) or x is None or y is None:
            continue
        zones.append({**item, "x": x, "y": y, "radius": max(0.02, radius)})
    return zones


class DemoProvider(BaseProvider):
    """A deterministic planner over the simple built-in simulator schema."""

    supports_images = False

    def __init__(self, model: str = "auto"):
        self.model = model
        self.name = "demo:" + model

    # -- request parsing -------------------------------------------------
    def _task(self, request: ChatRequest) -> str:
        # Use the newest task or live steering directive. Reports and
        # observations in later messages must not hide it, and an operator
        # directive supersedes the original task for this offline planner.
        latest = ""
        for message in request.messages:
            if message.role != "user" or not message.text:
                continue
            first = message.text.splitlines()[0]
            if first.startswith(TASK_PREFIX):
                latest = first[len(TASK_PREFIX) :].strip()
            elif first.startswith(DIRECTIVE_PREFIX):
                latest = first[len(DIRECTIVE_PREFIX) :].strip()
        return latest

    def _observation(self, request: ChatRequest) -> dict[str, Any] | None:
        for message in reversed(request.messages):
            if message.role == "user":
                payload = observation_from_user(message.text)
                if payload is not None:
                    return payload
        return None

    # -- planning --------------------------------------------------------
    def _plan(self, request: ChatRequest) -> list[str]:
        task = self._task(request).lower()
        spec = spec_from_system(request.system)
        payload = self._observation(request)
        if spec is None or payload is None:
            return ['say "The demo planner needs a robot spec and an observation."']
        capabilities = set(spec.get("capabilities") or [])
        limits = spec.get("limits") or {}
        max_step = _float(limits.get("max_step_m")) if isinstance(limits, dict) else None
        pose = payload.get("pose")
        if not isinstance(pose, dict):
            return ['say "The demo planner needs a pose with x and y."']
        px, py = _float(pose.get("x")), _float(pose.get("y"))
        if px is None or py is None:
            return ['say "The demo planner could not read the current pose."']

        objects = _normalize_objects(payload)
        zones = _normalize_zones(payload)
        holding = payload.get("holding") if isinstance(payload.get("holding"), str) else None
        gripper = payload.get("gripper") if isinstance(payload.get("gripper"), str) else None
        target_object = _match_entity(task, "object", objects)
        target_zone = _match_entity(task, "zone", zones)
        wants_pick = any(word in task for word in _PICK_WORDS)
        wants_nav = any(word in task for word in _NAV_WORDS)

        if not task:
            return ['say "No task was given."']

        if target_object is not None:
            if _float(target_object.get("x")) is None:
                return ['say "The target object has no usable position."']
            return self._plan_pick_place(
                capabilities=capabilities,
                pose=(px, py),
                max_step=max_step,
                target_object=target_object,
                zone=target_zone,
                holding=holding,
                gripper=gripper,
            )

        if target_zone is not None:
            if wants_pick and target_object is None:
                return ['say "I found the zone, but not the object named in this task."']
            if wants_nav or not wants_pick:
                return self._plan_navigate(capabilities, (px, py), max_step, target_zone)

        if target_object is None and target_zone is None and any(word in task for word in _HOME_WORDS):
            return self._plan_home(capabilities, spec, (px, py))

        if target_object is None and target_zone is None and not objects and not zones:
            return ['say "This scene has no objects or zones the demo planner can use."']

        seen_objects = ", ".join(str(obj.get("id")) for obj in objects) or "none"
        seen_zones = ", ".join(str(zone.get("id")) for zone in zones) or "none"
        return [
            "say "
            + _quote(
                "The demo planner can handle pick-and-place, zone navigation and home tasks. "
                f"Objects I can see: {seen_objects}. Zones I can see: {seen_zones}."
            )
        ]

    def _plan_home(
        self, capabilities: set[str], spec: dict[str, Any], pose: tuple[float, float]
    ) -> list[str]:
        if "home" not in capabilities:
            return ['say "This robot does not support home."']
        home = spec.get("home")
        if not isinstance(home, dict):
            return ['say "This robot has no declared home pose."']
        hx, hy = _float(home.get("x")), _float(home.get("y"))
        if hx is None or hy is None:
            return ['say "The robot home pose is not valid."']
        if math.hypot(pose[0] - hx, pose[1] - hy) <= 0.05:
            return ['done "The robot is already at home."']
        return ["home", 'done "Returned home."']

    def _plan_navigate(
        self,
        capabilities: set[str],
        pose: tuple[float, float],
        max_step: float | None,
        zone: dict[str, Any],
    ) -> list[str]:
        if "move_to" not in capabilities:
            return ['say "This robot does not support move_to."']
        if max_step is None or max_step <= 0:
            return ['say "The robot spec does not declare a usable limits.max_step_m."']
        if math.hypot(pose[0] - zone["x"], pose[1] - zone["y"]) <= max(0.05, zone["radius"] * 0.8):
            return [f'done "Already at {zone.get("label") or zone["id"]}."']
        lines, reached = _path(pose, (zone["x"], zone["y"]), max_step, max_moves=10)
        if reached:
            lines.append(f'done "Arrived at {zone.get("label") or zone["id"]}."')
        return lines

    def _plan_pick_place(
        self,
        *,
        capabilities: set[str],
        pose: tuple[float, float],
        max_step: float | None,
        target_object: dict[str, Any],
        zone: dict[str, Any] | None,
        holding: str | None,
        gripper: str | None,
    ) -> list[str]:
        oid = str(target_object["id"])
        label = str(target_object.get("label") or oid)
        obj_xy = (float(target_object["x"]), float(target_object["y"]))

        if holding and holding != oid:
            if "gripper" not in capabilities:
                return ['say "This robot has no gripper to release the held object."']
            return ["gripper open"]

        if holding == oid:
            if zone is None:
                return [f'done "Picked up {label}."']
            if "move_to" not in capabilities:
                return ['say "This robot does not support move_to."']
            if max_step is None or max_step <= 0:
                return ['say "The robot spec does not declare a usable limits.max_step_m."']
            if "gripper" not in capabilities:
                return ['say "This robot does not support a gripper."']
            zx, zy = float(zone["x"]), float(zone["y"])
            zone_label = str(zone.get("label") or zone["id"])
            if math.hypot(pose[0] - zx, pose[1] - zy) <= max(0.05, zone["radius"] * 0.8):
                return ["gripper open", f'done "Placed {label} in {zone_label}."']
            lines, reached = _path(pose, (zx, zy), max_step, max_moves=10)
            if reached:
                lines.extend(["gripper open", f'done "Placed {label} in {zone_label}."'])
            return lines

        # Target is not held yet.
        if "gripper" not in capabilities:
            return ['say "This robot has no gripper, so the demo planner cannot pick anything up."']
        if "move_to" not in capabilities:
            return ['say "This robot does not support move_to."']
        if max_step is None or max_step <= 0:
            return ['say "The robot spec does not declare a usable limits.max_step_m."']
        if gripper != "open":
            return ["gripper open"]
        distance = math.hypot(pose[0] - obj_xy[0], pose[1] - obj_xy[1])
        if distance <= 0.05:
            return ["gripper close"]
        lines, reached = _path(pose, obj_xy, max_step, max_moves=10)
        if reached:
            lines.append("gripper close")
        return lines

    # -- provider API ----------------------------------------------------
    def stream(self, request: ChatRequest) -> Iterator[StreamEvent]:
        lines = self._plan(request)
        for line in lines:
            yield StreamEvent(text=line + "\n")


def _path(
    start: tuple[float, float],
    goal: tuple[float, float],
    max_step: float,
    *,
    max_moves: int,
) -> tuple[list[str], bool]:
    """Generate ``move_to`` lines covering start -> goal in safe step sizes."""
    x, y = start
    gx, gy = goal
    lines: list[str] = []
    distance = math.hypot(gx - x, gy - y)
    if distance <= 1e-6:
        return lines, True
    step = max(0.001, max_step * 0.9)
    for _ in range(max_moves):
        distance = math.hypot(gx - x, gy - y)
        if distance <= max_step:
            lines.append(f"move_to {gx:.4f} {gy:.4f}")
            return lines, True
        nx = x + (gx - x) / distance * step
        ny = y + (gy - y) / distance * step
        x, y = round(nx, 4), round(ny, 4)
        lines.append(f"move_to {x:.4f} {y:.4f}")
    distance = math.hypot(gx - x, gy - y)
    return lines, distance <= max_step


__all__ = ["DemoProvider"]
