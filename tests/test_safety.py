"""Safety gate tests."""

from __future__ import annotations

import unittest

from rua_lite.commands import Command, parse_line
from rua_lite.safety import ALLOW, CONFIRM, DENY, SafetyGate
from rua_lite.types import Pose
from tests.helpers import make_spec


def cmd(line: str) -> Command:
    parsed = parse_line(line)
    assert isinstance(parsed, Command), f"not a command: {line!r}"
    return parsed


class GateBasicsTests(unittest.TestCase):
    def setUp(self):
        self.spec = make_spec()
        self.gate = SafetyGate(self.spec)

    def test_harmless_commands_are_allowed(self):
        for line in ["observe", 'say "hello"', 'done "summary"', "stop"]:
            with self.subTest(line=line):
                self.assertEqual(self.gate.check(cmd(line), Pose(0, 0)).outcome, ALLOW)

    def test_move_to_within_limits(self):
        verdict = self.gate.check(cmd("move_to 0.2 0.2"), Pose(0.0, 0.0))
        self.assertEqual(verdict.outcome, ALLOW)
        self.assertEqual(self.gate.check(cmd("move_to 0.5 0.0"), Pose(0.0, 0.0)).outcome, ALLOW)

    def test_move_to_outside_workspace_is_denied_even_at_edge(self):
        verdict = self.gate.check(cmd("move_to 1.0001 0.0"), Pose(0.0, 0.0))
        self.assertEqual(verdict.outcome, DENY)
        self.assertIn("workspace X range", verdict.reason)
        verdict = self.gate.check(cmd("move_to 0.0 1.1"), Pose(0.0, 0.0))
        self.assertEqual(verdict.outcome, DENY)
        self.assertIn("workspace Y range", verdict.reason)
        self.assertEqual(self.gate.check(cmd("move_to 1.0 0.0"), Pose(0.8, 0.0)).outcome, ALLOW)
        self.assertEqual(self.gate.check(cmd("move_to 1.0001 0.0"), Pose(0.9, 0.0)).outcome, DENY)

    def test_move_to_beyond_step_limit_is_denied(self):
        verdict = self.gate.check(cmd("move_to 0.6 0.0"), Pose(0.0, 0.0))
        self.assertEqual(verdict.outcome, DENY)
        self.assertIn("per-command limit", verdict.reason)
        self.assertIn("Split", verdict.reason)
        # The threshold has a small float tolerance.
        self.assertEqual(self.gate.check(cmd("move_to 0.5000001 0.0"), Pose(0.0, 0.0)).outcome, ALLOW)

    def test_move_to_requires_a_current_pose(self):
        verdict = self.gate.check(cmd("move_to 0.1 0.0"), None)
        self.assertEqual(verdict.outcome, DENY)
        self.assertIn("no current pose", verdict.reason)

    def test_missing_limits_and_workspace_fail_closed(self):
        spec = make_spec(limits={})
        gate = SafetyGate(spec)
        verdict = gate.check(cmd("move_to 0.1 0.0"), Pose(0, 0))
        self.assertEqual(verdict.outcome, DENY)
        self.assertIn("max_step_m", verdict.reason)
        spec = make_spec(workspace=None)
        gate = SafetyGate(spec)
        verdict = gate.check(cmd("move_to 0.1 0.0"), Pose(0, 0))
        self.assertEqual(verdict.outcome, DENY)
        self.assertIn("workspace", verdict.reason)

    def test_rotate_limit(self):
        self.assertEqual(self.gate.check(cmd("rotate 90"), Pose(0, 0)).outcome, ALLOW)
        self.assertEqual(self.gate.check(cmd("rotate -90"), Pose(0, 0)).outcome, ALLOW)
        verdict = self.gate.check(cmd("rotate 90.001"), Pose(0, 0))
        self.assertEqual(verdict.outcome, DENY)
        self.assertIn("rotate", verdict.reason)
        gate = SafetyGate(make_spec(limits={"max_step_m": 0.5}))
        self.assertEqual(gate.check(cmd("rotate 10"), Pose(0, 0)).outcome, DENY)

    def test_wait_limit(self):
        self.assertEqual(self.gate.check(cmd("wait 1000"), Pose(0, 0)).outcome, ALLOW)
        verdict = self.gate.check(cmd("wait 1001"), Pose(0, 0))
        self.assertEqual(verdict.outcome, DENY)
        self.assertIn("wait", verdict.reason)
        gate = SafetyGate(make_spec(limits={"max_step_m": 0.5}))
        self.assertEqual(gate.check(cmd("wait 10"), Pose(0, 0)).outcome, DENY)

    def test_home_requires_capability_and_declared_pose(self):
        self.assertEqual(self.gate.check(cmd("home"), Pose(0, 0)).outcome, ALLOW)
        gate = SafetyGate(make_spec(home=None))
        verdict = gate.check(cmd("home"), Pose(0, 0))
        self.assertEqual(verdict.outcome, DENY)
        self.assertIn("home", verdict.reason)
        capabilities = ("observe", "stop", "move_to", "rotate", "wait")
        gate = SafetyGate(
            make_spec(
                capabilities=capabilities,
                limits={"max_step_m": 0.5, "max_rotate_deg": 90.0, "max_wait_ms": 1000},
            )
        )
        self.assertEqual(gate.check(cmd("home"), Pose(0, 0)).outcome, DENY)

    def test_unsupported_action_is_denied(self):
        gate = SafetyGate(
            make_spec(
                capabilities=("observe", "stop"),
                limits={},
            )
        )
        verdict = gate.check(cmd("move_to 0.1 0.0"), Pose(0, 0))
        self.assertEqual(verdict.outcome, DENY)
        self.assertIn("does not support", verdict.reason)


class GateConfirmationTests(unittest.TestCase):
    def test_confirmation_only_for_declared_action(self):
        gate = SafetyGate(make_spec(confirm_actions=("gripper",)))
        verdict = gate.check(cmd("gripper close"), Pose(0, 0))
        self.assertEqual(verdict.outcome, CONFIRM)
        self.assertIn("confirmation", verdict.reason)
        self.assertEqual(gate.check(cmd("move_to 0.1 0.0"), Pose(0, 0)).outcome, ALLOW)
        self.assertEqual(gate.check(cmd("stop"), Pose(0, 0)).outcome, ALLOW)

    def test_confirmation_never_relaxes_hard_limits(self):
        gate = SafetyGate(make_spec(confirm_actions=("move_to",)))
        verdict = gate.check(cmd("move_to 0.6 0.0"), Pose(0, 0))
        self.assertEqual(verdict.outcome, DENY)
        verdict = gate.check(cmd("move_to 2.0 0.0"), Pose(0, 0))
        self.assertEqual(verdict.outcome, DENY)
        self.assertEqual(gate.check(cmd("move_to 0.1 0.0"), Pose(0, 0)).outcome, CONFIRM)

    def test_stop_is_never_blocked_by_a_confirmation_setting(self):
        gate = SafetyGate(make_spec(confirm_actions=("stop",)))
        self.assertEqual(gate.check(cmd("stop"), Pose(0, 0)).outcome, ALLOW)

    def test_zero_or_negative_limits_are_rejected(self):
        gate = SafetyGate(make_spec(limits={"max_step_m": 0, "max_rotate_deg": 90, "max_wait_ms": 1000}))
        self.assertEqual(gate.check(cmd("move_to 0.1 0.0"), Pose(0, 0)).outcome, DENY)
        gate = SafetyGate(make_spec(limits={"max_step_m": 0.5, "max_rotate_deg": -1, "max_wait_ms": 1000}))
        self.assertEqual(gate.check(cmd("rotate 10"), Pose(0, 0)).outcome, DENY)
        gate = SafetyGate(make_spec(limits={"max_step_m": 0.5, "max_rotate_deg": 90, "max_wait_ms": -1}))
        self.assertEqual(gate.check(cmd("wait 10"), Pose(0, 0)).outcome, DENY)


if __name__ == "__main__":
    unittest.main()
