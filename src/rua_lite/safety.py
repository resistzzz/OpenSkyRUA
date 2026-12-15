"""The deterministic safety gate.

The gate is intentionally boring: it checks every actuator command against
the robot adapter's declared capabilities, limits, workspace, and required
confirmations.  It never asks a language model whether something is safe.
A hard violation (outside the workspace, a move longer than the per-command
step limit, an unsupported action, a missing declared limit, an unavailable
pose) is always a deny.  Confirmation only ever applies to actions the robot
adapter explicitly marks as requiring it; it never relaxes a hard limit.

Defense in depth: the adapter must repeat these checks before driving
hardware.  The gate is the harness-side contract, not a replacement for a
robot's own safety controller or a physical emergency stop.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

from .commands import Command, describe_command
from .types import RobotSpec

ALLOW = "allow"
CONFIRM = "confirm"
DENY = "deny"

_EPS = 1e-6


@dataclass(frozen=True)
class Verdict:
    """The result of checking one command."""

    outcome: str
    reason: str = ""

    @property
    def allowed(self) -> bool:
        return self.outcome == ALLOW

    @property
    def denied(self) -> bool:
        return self.outcome == DENY

    @property
    def needs_confirmation(self) -> bool:
        return self.outcome == CONFIRM


class SafetyGate:
    """Validate commands against one immutable :class:`RobotSpec`."""

    def __init__(self, spec: RobotSpec):
        self.spec = spec

    # -- helpers ---------------------------------------------------------
    def _unsupported(self, command: Command) -> Verdict:
        return Verdict(
            DENY,
            f"robot {self.spec.name!r} does not support {command.verb!r}; "
            f"supported robot actions: {', '.join(self.spec.capabilities)}",
        )

    def _confirm(self, command: Command) -> Verdict:
        if command.verb in self.spec.confirm_actions:
            return Verdict(
                CONFIRM,
                f"the robot spec requires confirmation for {command.verb!r}",
            )
        return Verdict(ALLOW)

    # -- public API ------------------------------------------------------
    def check(self, command: Command, pose: object | None = None) -> Verdict:
        """Check a command and return a :class:`Verdict`.

        ``pose`` is the most recent known pose before this command, when the
        caller has one.  It is required to verify the ``move_to`` step limit.
        """
        verb = command.verb
        if verb in {"observe", "say", "done"}:
            return Verdict(ALLOW)
        if verb == "stop":
            # The stop path must never be blocked by a configuration mistake.
            return Verdict(ALLOW, "emergency stop is always allowed")
        if verb not in self.spec.capabilities:
            return self._unsupported(command)

        if verb == "move_to":
            return self._check_move(command, pose)
        if verb == "rotate":
            return self._check_rotate(command)
        if verb == "gripper":
            return self._confirm(command)
        if verb == "wait":
            return self._check_wait(command)
        if verb == "home":
            return self._check_home(command)
        # Unknown commands cannot be produced by the parser, but fail closed if
        # another caller constructs one directly.
        return Verdict(DENY, f"unknown robot command: {verb!r}")

    # -- per-command checks ---------------------------------------------
    def _check_move(self, command: Command, pose: object | None) -> Verdict:
        try:
            max_step = self.spec.require_limit("max_step_m")
        except Exception:
            return Verdict(
                DENY,
                f"robot spec is missing limits.max_step_m; refusing {describe_command(command)}. "
                "The adapter must declare a per-command step limit.",
            )
        if not isinstance(max_step, (int, float)) or not math.isfinite(float(max_step)) or max_step <= 0:
            return Verdict(DENY, "limits.max_step_m must be a positive finite number")
        if self.spec.workspace is None:
            return Verdict(
                DENY,
                f"robot spec is missing workspace bounds; refusing {describe_command(command)}. "
                "The adapter must declare workspace.x and workspace.y.",
            )
        x_range = self.spec.workspace["x"]
        y_range = self.spec.workspace["y"]
        target_x = float(command.args["x"])
        target_y = float(command.args["y"])
        if not (x_range[0] - _EPS <= target_x <= x_range[1] + _EPS):
            return Verdict(
                DENY,
                f"target X={target_x:g} is outside the workspace X range [{x_range[0]:g}, {x_range[1]:g}]",
            )
        if not (y_range[0] - _EPS <= target_y <= y_range[1] + _EPS):
            return Verdict(
                DENY,
                f"target Y={target_y:g} is outside the workspace Y range [{y_range[0]:g}, {y_range[1]:g}]",
            )
        if pose is None or not hasattr(pose, "distance_to"):
            return Verdict(
                DENY,
                "no current pose is known, so the per-command step limit cannot be verified; "
                "call observe first",
            )
        distance = pose.distance_to(target_x, target_y)  # type: ignore[attr-defined]
        if distance > float(max_step) + _EPS:
            return Verdict(
                DENY,
                f"move_to ({target_x:g}, {target_y:g}) is {distance:.3f} m away from the current pose; "
                f"the per-command limit is {float(max_step):g} m. "
                "Split the move into shorter move_to commands within the limit.",
            )
        return self._confirm(command)

    def _check_rotate(self, command: Command) -> Verdict:
        try:
            max_rotate = self.spec.require_limit("max_rotate_deg")
        except Exception:
            return Verdict(
                DENY,
                "robot spec is missing limits.max_rotate_deg; refusing rotate. "
                "The adapter must declare a per-command rotation limit.",
            )
        if not isinstance(max_rotate, (int, float)) or not math.isfinite(float(max_rotate)) or max_rotate <= 0:
            return Verdict(DENY, "limits.max_rotate_deg must be a positive finite number")
        deg = float(command.args["deg"])
        if abs(deg) > float(max_rotate) + _EPS:
            return Verdict(
                DENY,
                f"rotate {deg:g}° exceeds the per-command limit of {float(max_rotate):g}°",
            )
        return self._confirm(command)

    def _check_wait(self, command: Command) -> Verdict:
        try:
            max_wait = self.spec.require_limit("max_wait_ms")
        except Exception:
            return Verdict(
                DENY,
                "robot spec is missing limits.max_wait_ms; refusing wait. "
                "The adapter must declare a per-command wait limit.",
            )
        if not isinstance(max_wait, (int, float)) or not math.isfinite(float(max_wait)) or max_wait < 0:
            return Verdict(DENY, "limits.max_wait_ms must be a non-negative finite number")
        ms = int(command.args["ms"])
        if ms > float(max_wait) + _EPS:
            return Verdict(
                DENY,
                f"wait {ms} ms exceeds the per-command limit of {float(max_wait):g} ms",
            )
        return self._confirm(command)

    def _check_home(self, command: Command) -> Verdict:
        if self.spec.home is None:
            return Verdict(
                DENY,
                f"robot {self.spec.name!r} does not declare a home pose; remove the 'home' capability "
                "or add home to the robot spec",
            )
        return self._confirm(command)


__all__ = ["ALLOW", "CONFIRM", "DENY", "SafetyGate", "Verdict"]
