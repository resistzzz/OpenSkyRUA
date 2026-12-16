"""The robot adapter contract.

An adapter does four things: describe its safe envelope, produce observations,
execute one validated actuator command, and clean up.  It is responsible for
converting the harness's planar action vocabulary into the robot's native
interfaces, and for repeating every safety check before its hardware moves.

The regular engine calls an adapter from one thread.  A full-duplex Live
session calls ``observe`` from its sensor thread while another thread may be
inside ``act``.  An adapter that is safe under those concurrent calls should
set ``supports_concurrent_io = True``.  Otherwise the Live runtime serializes
observe and act with an external lock; that is safe, but the sensor thread can
only sample between actuator commands.  Setting the flag does not by itself
create parallelism: an adapter with an internal lock (like the built-in
simulator) remains safe while still serializing its own calls.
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
    #: True when observe() and act() may be entered from different threads.
    #: The Live runtime adds its own serialization lock when this is False.
    supports_concurrent_io = False

    def close(self) -> None:  # pragma: no cover - default no-op
        return None


__all__ = ["BaseAdapter", "RobotAdapter"]
