"""Shared data types for the OpenSkyRUA robot and model protocols.

The important boundary in this file is :class:`RobotSpec` and
:class:`Observation`.  A robot adapter describes what it can do, and what its
safe operating envelope is, through a ``RobotSpec``.  Everything the agent is
allowed to plan is checked against that declaration in :mod:`rua_lite.safety`.
"""

from __future__ import annotations

import base64
import math
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from typing import Any

ROBOT_COMMANDS: tuple[str, ...] = (
    "observe",
    "move_to",
    "rotate",
    "gripper",
    "wait",
    "home",
    "stop",
)
HARNESS_COMMANDS: tuple[str, ...] = ("say", "done")
ALL_COMMANDS: tuple[str, ...] = ROBOT_COMMANDS + HARNESS_COMMANDS
MOTION_COMMANDS: frozenset[str] = frozenset({"move_to", "rotate", "home"})
ACTUATING_COMMANDS: frozenset[str] = frozenset({"move_to", "rotate", "gripper", "wait", "home", "stop"})
SAFE_STOP = "stop"
MAX_IMAGE_BYTES = 16 * 1024 * 1024
DEFAULT_FRAME = (
    "x and y are metres in the robot's working plane; yaw is degrees, "
    "counter-clockwise positive from +x."
)


class RuaError(Exception):
    """Base class for expected, user-facing OpenSkyRUA errors."""


class ProtocolError(RuaError):
    """An adapter or provider sent something that does not match the protocol."""


class ProviderError(RuaError):
    """A model provider request failed."""


class RobotError(RuaError):
    """A robot adapter request failed."""


def _is_number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(float(value))


def _number(value: Any, name: str) -> float:
    if not _is_number(value):
        raise ProtocolError(f"{name} must be a finite number, got {value!r}")
    return float(value)


def wrap_degrees(angle: float) -> float:
    """Normalise an angle to [-180, 180)."""
    value = (float(angle) + 180.0) % 360.0 - 180.0
    if value == -180.0 and angle >= 0:
        return 180.0
    return value


@dataclass(frozen=True)
class Pose:
    """A planar pose: x/y in metres, yaw in degrees (counter-clockwise positive)."""

    x: float
    y: float
    yaw_deg: float = 0.0

    def __post_init__(self) -> None:
        object.__setattr__(self, "x", _number(self.x, "pose.x"))
        object.__setattr__(self, "y", _number(self.y, "pose.y"))
        object.__setattr__(self, "yaw_deg", _number(self.yaw_deg, "pose.yaw_deg"))

    def distance_to(self, x: float, y: float) -> float:
        return math.hypot(self.x - float(x), self.y - float(y))

    def to_dict(self) -> dict[str, float]:
        return {"x": self.x, "y": self.y, "yaw_deg": self.yaw_deg}

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> Pose:
        if not isinstance(data, Mapping):
            raise ProtocolError("pose must be an object with x, y and yaw_deg")
        unknown = set(data) - {"x", "y", "yaw_deg"}
        if unknown:
            raise ProtocolError(f"pose has unknown fields: {', '.join(sorted(unknown))}")
        if "x" not in data or "y" not in data:
            raise ProtocolError("pose must contain x and y")
        return cls(data["x"], data["y"], data.get("yaw_deg", 0.0))


@dataclass(frozen=True)
class Image:
    """An image from a robot camera."""

    data: bytes
    mime: str = "image/png"
    label: str = ""

    def __post_init__(self) -> None:
        if not isinstance(self.data, (bytes, bytearray)) or not self.data:
            raise ProtocolError("image data must be non-empty bytes")
        if len(self.data) > MAX_IMAGE_BYTES:
            raise ProtocolError(f"image is larger than {MAX_IMAGE_BYTES} bytes")
        if not isinstance(self.mime, str) or not self.mime.startswith("image/"):
            raise ProtocolError("image mime must start with 'image/'")
        object.__setattr__(self, "data", bytes(self.data))

    @property
    def base64(self) -> str:
        return base64.b64encode(self.data).decode("ascii")

    @property
    def data_url(self) -> str:
        return f"data:{self.mime};base64,{self.base64}"

    def to_dict(self) -> dict[str, str]:
        return {"mime": self.mime, "data_base64": self.base64, "label": self.label}

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> Image:
        if not isinstance(data, Mapping):
            raise ProtocolError("image must be an object")
        mime = data.get("mime", "image/png")
        label = data.get("label", "")
        raw = data.get("data_base64")
        if not isinstance(raw, str):
            raise ProtocolError("image.data_base64 must be a base64 string")
        try:
            decoded = base64.b64decode(raw, validate=True)
        except Exception as exc:  # binascii.Error is platform-specific
            raise ProtocolError(f"invalid base64 image: {exc}") from exc
        if not isinstance(label, str):
            raise ProtocolError("image.label must be a string")
        return cls(decoded, mime, label)


@dataclass
class RobotSpec:
    """What a robot adapter supports, and the envelope the harness may enforce.

    Limits are deliberately mandatory per capability.  For example, a robot
    that advertises ``move_to`` must declare ``limits.max_step_m`` and a
    rectangular ``workspace``.  A robot that does not advertise an action can
    simply leave the corresponding limits out.  This makes a missing safety
    field fail closed instead of silently allowing an unbounded command.
    """

    name: str
    kind: str = "custom"
    capabilities: tuple[str, ...] = ("observe", "stop")
    limits: dict[str, float] = field(default_factory=dict)
    workspace: dict[str, list[float]] | None = None
    home: Pose | None = None
    confirm_actions: tuple[str, ...] = ()
    notes: str = ""
    frame: str = DEFAULT_FRAME
    version: str = "0.1"

    def __post_init__(self) -> None:
        if not isinstance(self.name, str) or not self.name.strip():
            raise ProtocolError("robot name must be a non-empty string")
        self.name = self.name.strip()
        if not isinstance(self.kind, str) or not self.kind.strip():
            raise ProtocolError("robot kind must be a non-empty string")
        self.kind = self.kind.strip()
        caps: list[str] = []
        for cap in self.capabilities:
            if not isinstance(cap, str) or cap not in ROBOT_COMMANDS:
                raise ProtocolError(f"unknown robot capability: {cap!r}")
            if cap not in caps:
                caps.append(cap)
        if "stop" not in caps:
            # A stop request is the one command the harness must always be
            # able to try.  Adapters that omit it get told clearly here.
            raise ProtocolError("robot capabilities must include 'stop'")
        self.capabilities = tuple(caps)
        clean_limits: dict[str, float] = {}
        if not isinstance(self.limits, Mapping):
            raise ProtocolError("robot limits must be an object")
        for key, value in self.limits.items():
            if not isinstance(key, str):
                raise ProtocolError("limit names must be strings")
            clean_limits[key] = _number(value, f"limits.{key}")
        self.limits = clean_limits
        if self.workspace is not None:
            self.workspace = _validate_workspace(self.workspace)
        if self.home is not None and not isinstance(self.home, Pose):
            self.home = Pose.from_dict(self.home)
        confirm: list[str] = []
        for action in self.confirm_actions:
            if action not in self.capabilities or action not in ACTUATING_COMMANDS:
                raise ProtocolError(f"confirm_actions contains unsupported action: {action!r}")
            if action not in confirm:
                confirm.append(action)
        self.confirm_actions = tuple(confirm)
        if not isinstance(self.notes, str):
            raise ProtocolError("robot notes must be a string")
        if not isinstance(self.frame, str) or not self.frame.strip():
            raise ProtocolError("robot frame must be a non-empty string")
        if not isinstance(self.version, str):
            raise ProtocolError("robot version must be a string")

    @property
    def can_vision(self) -> bool:
        """Adapters may return images; this is not a declared capability."""
        return True

    def supports(self, command: str) -> bool:
        return command in self.capabilities

    def require_limit(self, name: str) -> float:
        if name not in self.limits:
            raise ProtocolError(f"robot spec is missing limits.{name}")
        return self.limits[name]

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "kind": self.kind,
            "capabilities": list(self.capabilities),
            "limits": dict(self.limits),
            "workspace": {k: list(v) for k, v in self.workspace.items()} if self.workspace else None,
            "home": self.home.to_dict() if self.home else None,
            "confirm_actions": list(self.confirm_actions),
            "notes": self.notes,
            "frame": self.frame,
            "version": self.version,
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> RobotSpec:
        if not isinstance(data, Mapping):
            raise ProtocolError("robot spec must be an object")
        allowed = {
            "name",
            "kind",
            "capabilities",
            "limits",
            "workspace",
            "home",
            "confirm_actions",
            "notes",
            "frame",
            "version",
        }
        unknown = set(data) - allowed
        if unknown:
            raise ProtocolError(f"robot spec has unknown fields: {', '.join(sorted(unknown))}")
        if "name" not in data:
            raise ProtocolError("robot spec must contain name")
        capabilities = data.get("capabilities", ["observe", "stop"])
        if not isinstance(capabilities, (list, tuple)):
            raise ProtocolError("capabilities must be a list")
        confirm_actions = data.get("confirm_actions", [])
        if not isinstance(confirm_actions, (list, tuple)):
            raise ProtocolError("confirm_actions must be a list")
        home = data.get("home")
        return cls(
            name=data["name"],
            kind=data.get("kind", "custom"),
            capabilities=tuple(capabilities),
            limits=data.get("limits") or {},
            workspace=data.get("workspace"),
            home=Pose.from_dict(home) if home else None,
            confirm_actions=tuple(confirm_actions),
            notes=data.get("notes", ""),
            frame=data.get("frame", DEFAULT_FRAME),
            version=data.get("version", "0.1"),
        )


def _validate_workspace(workspace: Any) -> dict[str, list[float]]:
    if not isinstance(workspace, Mapping):
        raise ProtocolError("workspace must be an object with x and y ranges")
    unknown = set(workspace) - {"x", "y"}
    if unknown:
        raise ProtocolError(f"workspace has unknown fields: {', '.join(sorted(unknown))}")
    out: dict[str, list[float]] = {}
    for axis in ("x", "y"):
        pair = workspace.get(axis)
        if not isinstance(pair, (list, tuple)) or len(pair) != 2:
            raise ProtocolError(f"workspace.{axis} must be [min, max]")
        lo = _number(pair[0], f"workspace.{axis}[0]")
        hi = _number(pair[1], f"workspace.{axis}[1]")
        if lo >= hi:
            raise ProtocolError(f"workspace.{axis} must have min < max")
        out[axis] = [lo, hi]
    return out


@dataclass
class Observation:
    """What the robot reports at one instant."""

    pose: Pose | None = None
    gripper: str | None = None
    holding: str | None = None
    state: dict[str, Any] = field(default_factory=dict)
    text: str = ""
    summary: str = ""
    images: list[Image] = field(default_factory=list)
    step: int = 0

    def payload(self) -> dict[str, Any]:
        """The compact, JSON-safe form shown to the model."""
        return {
            "step": self.step,
            "pose": self.pose.to_dict() if self.pose else None,
            "gripper": self.gripper,
            "holding": self.holding,
            "state": self.state,
        }

    def short(self) -> str:
        if self.summary:
            return self.summary
        parts: list[str] = []
        if self.pose:
            parts.append(f"pose=({self.pose.x:.2f}, {self.pose.y:.2f}), yaw={self.pose.yaw_deg:.1f}°")
        if self.gripper:
            parts.append(f"gripper={self.gripper}")
        if self.holding:
            parts.append(f"holding={self.holding}")
        if not parts:
            return "observation " + str(self.step)
        return " · ".join(parts)

    def to_dict(self) -> dict[str, Any]:
        data = self.payload()
        data.update(
            {
                "text": self.text,
                "summary": self.summary,
                "images": [image.to_dict() for image in self.images],
            }
        )
        return data

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> Observation:
        if not isinstance(data, Mapping):
            raise ProtocolError("observation must be an object")
        if "state" in data and not isinstance(data["state"], Mapping):
            raise ProtocolError("observation.state must be an object")
        pose = data.get("pose")
        gripper = data.get("gripper")
        holding = data.get("holding")
        text = data.get("text", "")
        summary = data.get("summary", "")
        if gripper is not None and gripper not in {"open", "closed"}:
            raise ProtocolError("observation.gripper must be 'open', 'closed' or null")
        if holding is not None and not isinstance(holding, str):
            raise ProtocolError("observation.holding must be a string or null")
        if not isinstance(text, str) or not isinstance(summary, str):
            raise ProtocolError("observation text and summary must be strings")
        raw_images = data.get("images", [])
        if not isinstance(raw_images, list):
            raise ProtocolError("observation.images must be a list")
        step = data.get("step", 0)
        if isinstance(step, bool) or not isinstance(step, int) or step < 0:
            raise ProtocolError("observation.step must be a non-negative integer")
        return cls(
            pose=Pose.from_dict(pose) if pose else None,
            gripper=gripper,
            holding=holding,
            state=dict(data.get("state", {})),
            text=text,
            summary=summary,
            images=[Image.from_dict(item) for item in raw_images],
            step=step,
        )


@dataclass
class ActionResult:
    """The adapter's answer to one actuator command."""

    ok: bool
    message: str = ""
    pose: Pose | None = None
    gripper: str | None = None
    holding: str | None = None
    dry_run: bool = False

    def to_dict(self) -> dict[str, Any]:
        return {
            "ok": self.ok,
            "message": self.message,
            "pose": self.pose.to_dict() if self.pose else None,
            "gripper": self.gripper,
            "holding": self.holding,
            "dry_run": self.dry_run,
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> ActionResult:
        if not isinstance(data, Mapping):
            raise ProtocolError("action result must be an object")
        if not isinstance(data.get("ok"), bool):
            raise ProtocolError("action result ok must be a boolean")
        pose = data.get("pose")
        gripper = data.get("gripper")
        holding = data.get("holding")
        message = data.get("message", "")
        if gripper is not None and gripper not in {"open", "closed"}:
            raise ProtocolError("action result gripper must be 'open', 'closed' or null")
        if holding is not None and not isinstance(holding, str):
            raise ProtocolError("action result holding must be a string or null")
        if not isinstance(message, str):
            raise ProtocolError("action result message must be a string")
        return cls(
            ok=data["ok"],
            message=message,
            pose=Pose.from_dict(pose) if pose else None,
            gripper=gripper,
            holding=holding,
            dry_run=bool(data.get("dry_run", False)),
        )


def as_capability_list(items: Iterable[str]) -> tuple[str, ...]:
    return tuple(dict.fromkeys(items))


__all__ = [
    "ACTUATING_COMMANDS",
    "ActionResult",
    "ALL_COMMANDS",
    "DEFAULT_FRAME",
    "HARNESS_COMMANDS",
    "Image",
    "MOTION_COMMANDS",
    "MAX_IMAGE_BYTES",
    "Observation",
    "Pose",
    "ProtocolError",
    "ProviderError",
    "ROBOT_COMMANDS",
    "RobotError",
    "RobotSpec",
    "RuaError",
    "SAFE_STOP",
    "wrap_degrees",
]
