"""Doctor checks tests."""

from __future__ import annotations

import os
import unittest
from unittest.mock import patch

from rua_lite.adapters import SimAdapter
from rua_lite.doctor import (
    FAIL,
    INFO,
    PASS,
    Check,
    environment_checks,
    format_checks,
    has_failures,
    provider_checks,
    robot_checks,
    spec_checks,
)
from rua_lite.sim import get_scene
from rua_lite.types import Observation, Pose, RobotSpec
from tests.helpers import make_spec


class FakeRobot:
    def __init__(self, spec=None, observation=None, *, fail_describe=False, fail_observe=False):
        self.spec = spec
        self.observation = observation
        self.fail_describe = fail_describe
        self.fail_observe = fail_observe

    def describe(self):
        if self.fail_describe:
            raise RuntimeError("no link")
        assert self.spec is not None
        return self.spec

    def observe(self):
        if self.fail_observe:
            raise RuntimeError("camera offline")
        assert self.observation is not None
        return self.observation

    def close(self):
        return None


class EnvironmentTests(unittest.TestCase):
    def test_environment_checks_pass_on_supported_python(self):
        checks = environment_checks()
        self.assertTrue(checks)
        self.assertTrue(all(check.status != FAIL for check in checks))
        self.assertTrue(any(check.name == "Python" for check in checks))


class SpecChecksTests(unittest.TestCase):
    def test_complete_sim_spec_has_no_failures(self):
        adapter = SimAdapter(get_scene("tabletop"), render=False)
        checks = spec_checks(adapter.describe(), adapter.observe())
        self.assertFalse(has_failures(checks), [check for check in checks if check.status == FAIL])

    def test_missing_envelope_fields_fail(self):
        spec = RobotSpec(
            name="partial",
            capabilities=("observe", "move_to", "rotate", "wait", "home", "stop"),
            limits={},
            workspace=None,
            home=None,
        )
        checks = spec_checks(spec, Observation(pose=Pose(0, 0)))
        failing = {check.name for check in checks if check.status == FAIL}
        self.assertIn("move_to envelope", failing)
        self.assertIn("rotate envelope", failing)
        self.assertIn("wait envelope", failing)
        self.assertIn("home envelope", failing)
        self.assertTrue(has_failures(checks))

    def test_move_to_needs_a_pose_in_the_observation(self):
        spec = make_spec()
        checks = spec_checks(spec, Observation(pose=None))
        self.assertTrue(any(check.name == "move_to envelope" and check.status == FAIL for check in checks))

    def test_camera_image_is_reported(self):
        spec = make_spec()
        observation = Observation(pose=Pose(0, 0))
        checks = spec_checks(spec, observation)
        self.assertTrue(any(check.name == "camera" and "no images" in check.detail for check in checks))


class RobotChecksTests(unittest.TestCase):
    def test_sim_robot_passes(self):
        adapter = SimAdapter(get_scene("tabletop"), render=False)
        checks, spec = robot_checks(adapter)
        self.assertIsNotNone(spec)
        self.assertFalse(has_failures(checks), [check for check in checks if check.status == FAIL])
        self.assertTrue(any(c.name == "describe" and c.status == PASS for c in checks))
        self.assertTrue(any(c.name == "observe" and c.status == PASS for c in checks))

    def test_describe_failure_is_reported(self):
        checks, spec = robot_checks(FakeRobot(fail_describe=True))
        self.assertIsNone(spec)
        self.assertTrue(any(check.name == "describe" and check.status == FAIL for check in checks))
        self.assertTrue(has_failures(checks))

    def test_observe_failure_is_reported(self):
        spec = make_spec()
        checks, returned = robot_checks(
            FakeRobot(spec, fail_observe=True)
        )
        self.assertEqual(returned, spec)
        self.assertTrue(any(check.name == "observe" and check.status == FAIL for check in checks))


class ProviderChecksTests(unittest.TestCase):
    def test_missing_key_is_a_failure(self):
        with patch.dict(os.environ, {}, clear=True):
            checks = provider_checks("openai:gpt-test")
        self.assertTrue(any(check.name == "config" and check.status == FAIL for check in checks))
        self.assertTrue(has_failures(checks))
        self.assertTrue(any("OPENAI_API_KEY" in check.detail for check in checks if check.status == FAIL))

    def test_configured_provider_without_probe_is_not_contacted(self):
        with patch.dict(
            os.environ,
            {"OPENAI_API_KEY": "sk-test123456789", "NO_PROXY": "127.0.0.1", "no_proxy": "127.0.0.1"},
            clear=True,
        ):
            checks = provider_checks("openai:gpt-test", base_url="http://127.0.0.1:9/v1")
        self.assertTrue(any(check.name == "config" and check.status == PASS for check in checks))
        self.assertTrue(any(check.name == "network" and check.status == INFO for check in checks))
        self.assertFalse(has_failures(checks))

    def test_demo_probe_is_offline(self):
        with patch.dict(os.environ, {}, clear=True):
            checks = provider_checks("demo", probe=True)
        self.assertFalse(has_failures(checks))
        self.assertTrue(any(check.name == "probe" and check.status == INFO for check in checks))

    def test_bad_provider_spec_is_a_failure(self):
        with patch.dict(os.environ, {}, clear=True):
            checks = provider_checks("no-such-provider:model")
        self.assertTrue(has_failures(checks))

    def test_unknown_base_url_scheme_fails_configuration(self):
        with patch.dict(os.environ, {"OPENAI_API_KEY": "k"}, clear=True):
            checks = provider_checks("openai:m", base_url="localhost:8080")
        self.assertTrue(has_failures(checks))


class FormattingTests(unittest.TestCase):
    def test_format_groups_checks_and_hints(self):
        checks = [
            Check("Environment", "Python", PASS, "3.12"),
            Check("Robot", "move_to envelope", FAIL, "missing: workspace", "Add workspace."),
            Check("Provider", "config", INFO, "not checked"),
        ]
        text = format_checks(checks)
        self.assertIn("Environment", text)
        self.assertIn("[PASS] Python:", text)
        self.assertIn("hint: Add workspace.", text)
        self.assertTrue(has_failures(checks))
        self.assertFalse(has_failures(checks[:1]))


if __name__ == "__main__":
    unittest.main()
