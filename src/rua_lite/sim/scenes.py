"""Built-in simulator scenes and custom world loading."""

from __future__ import annotations

import copy
import json
from pathlib import Path
from typing import Any

from ..types import RuaError

DEFAULT_SCENES = ("tabletop", "corridor")

DEFAULT_TASKS = {
    "tabletop": "Pick up the red cube and place it in the drop zone.",
    "corridor": "Navigate to the charging dock.",
}

SCENES: dict[str, dict[str, Any]] = {
    "tabletop": {
        "id": "tabletop",
        "title": "Tabletop pick-and-place",
        "description": (
            "A small planar tabletop. The robot can drive to any point, close its gripper "
            "on a nearby cube, carry it, and release it in the drop zone."
        ),
        "robot": {
            "name": "sim://tabletop",
            "start": {"x": 0.0, "y": 0.0, "yaw_deg": 0.0},
            "home": {"x": 0.0, "y": 0.0, "yaw_deg": 0.0},
            "radius_m": 0.14,
        },
        "workspace": {"x": [-1.2, 1.2], "y": [-0.9, 0.9]},
        "limits": {"max_step_m": 0.55, "max_rotate_deg": 180.0, "max_wait_ms": 5000},
        "speed_mps": 0.6,
        "rotate_dps": 90.0,
        "grab_margin_m": 0.05,
        "objects": [
            {
                "id": "red_cube",
                "label": "red cube",
                "x": 0.8,
                "y": 0.4,
                "radius": 0.09,
                "color": "#d64545",
                "movable": True,
            },
            {
                "id": "blue_cube",
                "label": "blue cube",
                "x": -0.7,
                "y": 0.35,
                "radius": 0.09,
                "color": "#3b82f6",
                "movable": True,
            },
        ],
        "zones": [
            {
                "id": "drop_zone",
                "label": "drop zone",
                "x": 0.0,
                "y": -0.45,
                "radius": 0.22,
                "color": "#0f766e",
            }
        ],
    },
    "corridor": {
        "id": "corridor",
        "title": "Corridor delivery",
        "description": (
            "A long corridor with one parcel and a charging dock. Useful for navigation "
            "and for carrying a parcel to the dock."
        ),
        "robot": {
            "name": "sim://corridor",
            "start": {"x": 0.0, "y": 0.0, "yaw_deg": 0.0},
            "home": {"x": 0.0, "y": 0.0, "yaw_deg": 0.0},
            "radius_m": 0.14,
        },
        "workspace": {"x": [-2.4, 2.4], "y": [-0.8, 0.8]},
        "limits": {"max_step_m": 0.5, "max_rotate_deg": 90.0, "max_wait_ms": 5000},
        "speed_mps": 0.8,
        "rotate_dps": 120.0,
        "grab_margin_m": 0.05,
        "objects": [
            {
                "id": "parcel",
                "label": "parcel",
                "x": -1.2,
                "y": -0.2,
                "radius": 0.1,
                "color": "#b45309",
                "movable": True,
            }
        ],
        "zones": [
            {
                "id": "charging_dock",
                "label": "charging dock",
                "x": 1.8,
                "y": 0.2,
                "radius": 0.3,
                "color": "#2563eb",
            }
        ],
    },
}


def scene_names() -> tuple[str, ...]:
    return tuple(SCENES)


def get_scene(name_or_path: str) -> dict[str, Any]:
    """Return a built-in scene by name or load one from a JSON file."""
    if name_or_path in SCENES:
        return copy.deepcopy(SCENES[name_or_path])
    path = Path(name_or_path).expanduser()
    if path.is_file():
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise RuaError(f"could not read world file {path}: {exc}") from exc
        if not isinstance(data, dict):
            raise RuaError(f"world file {path} must contain a JSON object")
        data.setdefault("id", path.stem)
        data.setdefault("title", data["id"])
        return data
    names = ", ".join(SCENES)
    raise RuaError(f"unknown scene {name_or_path!r}; built-in scenes: {names}, or pass a path to a world JSON file")


def default_task(scene_name: str, scene: dict[str, Any] | None = None) -> str:
    if scene_name in DEFAULT_TASKS:
        return DEFAULT_TASKS[scene_name]
    if scene and scene.get("default_task"):
        return str(scene["default_task"])
    return "Explore the scene and describe what you can do."


__all__ = ["DEFAULT_SCENES", "DEFAULT_TASKS", "SCENES", "default_task", "get_scene", "scene_names"]
