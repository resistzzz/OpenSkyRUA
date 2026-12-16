"""Stable text markers shared by the prompt builder and scripted providers.

The model sees the task, robot spec and observations in a small, predictable
format.  Keeping the markers in one place lets the offline demo provider parse
the exact same blocks a real model reads, without importing engine internals.
"""

from __future__ import annotations

import json
import re
from collections.abc import Mapping
from typing import Any

SPEC_HEADER = "ROBOT_SPEC_JSON:"
OBS_HEADER = "CURRENT_OBSERVATION:"
TASK_PREFIX = "TASK: "
DIRECTIVE_PREFIX = "LIVE USER DIRECTIVE: "
REPORT_HEADER = "EXECUTION_REPORT"

_JSON_BLOCK = re.compile(r"```(?:json)?\s*(\{.*?\})\s*```", re.S | re.I)


def fenced_json(value: Any) -> str:
    return "```json\n" + json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False) + "\n```"


def json_blocks(text: str) -> list[dict[str, Any]]:
    """Return every fenced JSON object in *text*, in order."""
    blocks: list[dict[str, Any]] = []
    for match in _JSON_BLOCK.finditer(text or ""):
        try:
            value = json.loads(match.group(1))
        except json.JSONDecodeError:
            continue
        if isinstance(value, dict):
            blocks.append(value)
    return blocks


def last_json_block_after(text: str, marker: str = OBS_HEADER) -> dict[str, Any] | None:
    """Return the last fenced JSON block appearing after *marker*."""
    index = (text or "").rfind(marker)
    if index < 0:
        return None
    blocks = json_blocks(text[index + len(marker) :])
    return blocks[-1] if blocks else None


def spec_from_system(system: str) -> dict[str, Any] | None:
    """Return the first fenced JSON block after the spec marker."""
    index = (system or "").find(SPEC_HEADER)
    if index < 0:
        return None
    blocks = json_blocks(system[index + len(SPEC_HEADER) :])
    return blocks[0] if blocks else None


def observation_from_user(text: str) -> dict[str, Any] | None:
    """Return the newest observation block in a user/report message."""
    return last_json_block_after(text, OBS_HEADER)


def spec_mapping(value: Mapping[str, Any]) -> dict[str, Any]:
    """A shallow copy with JSON-friendly values (helper for prompt code)."""
    return json.loads(json.dumps(value, ensure_ascii=False, allow_nan=False))


__all__ = [
    "DIRECTIVE_PREFIX",
    "OBS_HEADER",
    "REPORT_HEADER",
    "SPEC_HEADER",
    "TASK_PREFIX",
    "fenced_json",
    "json_blocks",
    "last_json_block_after",
    "observation_from_user",
    "spec_from_system",
    "spec_mapping",
]
