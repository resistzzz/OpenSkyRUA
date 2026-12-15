"""The robot adapter contract.

An adapter does four things: describe its safe envelope, produce observations,
execute one validated actuator command, and clean up.  It is responsible for
converting the harness's planar action vocabulary into the robot's native
interfaces, and for repeating every safety check before its hardware moves.
"""

from __future__ import annotations

from typing import Protocol

from ..types import ActionResult, Observation, RobotSpec


class RobotAdapter(Protocol):
    def describe(self) -> RobotSpec:
        ...  # pragma: no cover

    def observe(self) -> Observation:
        ...  # pragma: no cover

    def act(self, verb: str, args: dict) -> ActionResult:
        ...  # pragma: no cover

    def close(self) -> None:
        ...  # pragma: no cover


class BaseAdapter:
    def close(self) -> None:  # pragma: no cover - default no-op
        return None


__all__ = ["BaseAdapter", "RobotAdapter"]
