"""Protocol type tests."""

from __future__ import annotations

import unittest

from rua_lite.types import (
    ActionResult,
    Image,
    Observation,
    Pose,
    ProtocolError,
    RobotSpec,
    wrap_degrees,
)


class PoseTests(unittest.TestCase):
    def test_pose_rejects_non_finite_and_unknown_fields(self):
        with self.assertRaises(ProtocolError):
            Pose(float("nan"), 0.0)
        with self.assertRaises(ProtocolError):
            Pose(True, 0.0)  # type: ignore[arg-type]
        with self.assertRaises(ProtocolError):
            Pose.from_dict({"x": 1.0, "y": 2.0, "z": 3.0})
        with self.assertRaises(ProtocolError):
            Pose.from_dict({"x": 1.0})

    def test_distance_and_roundtrip(self):
        pose = Pose(0.3, 0.4, 30.0)
        self.assertAlmostEqual(pose.distance_to(0.0, 0.0), 0.5)
        self.assertEqual(Pose.from_dict(pose.to_dict()), pose)


class RobotSpecTests(unittest.TestCase):
    def test_minimal_spec(self):
        spec = RobotSpec(name="arm")
        self.assertEqual(spec.capabilities, ("observe", "stop"))
        self.assertEqual(spec.kind, "custom")
        self.assertIsNone(spec.workspace)

    def test_stop_capability_is_required(self):
        with self.assertRaises(ProtocolError) as ctx:
            RobotSpec(name="arm", capabilities=("observe", "move_to"))
        self.assertIn("stop", str(ctx.exception))

    def test_capabilities_are_deduplicated_and_unknown_rejected(self):
        spec = RobotSpec(name="arm", capabilities=("observe", "stop", "observe"))
        self.assertEqual(spec.capabilities, ("observe", "stop"))
        with self.assertRaises(ProtocolError):
            RobotSpec(name="arm", capabilities=("observe", "stop", "fly"))

    def test_limits_must_be_finite_numbers(self):
        with self.assertRaises(ProtocolError):
            RobotSpec(name="arm", capabilities=("observe", "stop"), limits={"max_step_m": "0.5"})
        with self.assertRaises(ProtocolError):
            RobotSpec(name="arm", capabilities=("observe", "stop"), limits={"max_step_m": float("inf")})
        with self.assertRaises(ProtocolError):
            RobotSpec(name="arm", capabilities=("observe", "stop"), limits={"max_step_m": True})

    def test_workspace_validation(self):
        spec = RobotSpec(
            name="arm",
            capabilities=("observe", "stop"),
            workspace={"x": [-1, 1], "y": [-2, 2]},
        )
        self.assertEqual(spec.workspace, {"x": [-1.0, 1.0], "y": [-2.0, 2.0]})
        with self.assertRaises(ProtocolError):
            RobotSpec(name="arm", capabilities=("observe", "stop"), workspace={"x": [1, 1], "y": [-1, 1]})
        with self.assertRaises(ProtocolError):
            RobotSpec(name="arm", capabilities=("observe", "stop"), workspace={"x": [-1, 1]})

    def test_confirm_actions_must_be_supported_actuators(self):
        spec = RobotSpec(
            name="arm",
            capabilities=("observe", "stop", "gripper"),
            confirm_actions=("gripper",),
        )
        self.assertEqual(spec.confirm_actions, ("gripper",))
        with self.assertRaises(ProtocolError):
            RobotSpec(name="arm", capabilities=("observe", "stop"), confirm_actions=("gripper",))
        with self.assertRaises(ProtocolError):
            RobotSpec(name="arm", capabilities=("observe", "stop"), confirm_actions=("observe",))

    def test_from_dict_roundtrip_and_strictness(self):
        data = {
            "name": "bot",
            "kind": "real",
            "capabilities": ["observe", "move_to", "rotate", "wait", "home", "stop"],
            "limits": {"max_step_m": 0.2, "max_rotate_deg": 45, "max_wait_ms": 1000},
            "workspace": {"x": [-1, 1], "y": [-1, 1]},
            "home": {"x": 0, "y": 0, "yaw_deg": 0},
            "confirm_actions": ["home"],
            "notes": "hello",
        }
        spec = RobotSpec.from_dict(data)
        self.assertEqual(spec.limits["max_step_m"], 0.2)
        self.assertEqual(spec.confirm_actions, ("home",))
        self.assertIsNotNone(spec.home)
        roundtrip = RobotSpec.from_dict(spec.to_dict())
        self.assertEqual(roundtrip, spec)
        with self.assertRaises(ProtocolError):
            RobotSpec.from_dict({**data, "name": "bot", "extra": 1})
        with self.assertRaises(ProtocolError):
            RobotSpec.from_dict({"kind": "real"})


class ImageAndObservationTests(unittest.TestCase):
    def test_image_validation_and_roundtrip(self):
        image = Image(b"\x89PNG fake", "image/png", "front")
        self.assertTrue(image.data_url.startswith("data:image/png;base64,"))
        self.assertEqual(Image.from_dict(image.to_dict()), image)
        with self.assertRaises(ProtocolError):
            Image(b"", "image/png")
        with self.assertRaises(ProtocolError):
            Image(b"x", "text/plain")
        with self.assertRaises(ProtocolError):
            Image.from_dict({"mime": "image/png", "data_base64": "***"})

    def test_observation_roundtrip(self):
        image = Image(b"abc", "image/jpeg", "cam")
        observation = Observation(
            pose=Pose(1.0, 2.0, -45.0),
            gripper="open",
            holding=None,
            state={"objects": []},
            text="view",
            summary="summary",
            images=[image],
            step=4,
        )
        payload = observation.payload()
        self.assertEqual(payload["step"], 4)
        self.assertEqual(payload["pose"]["x"], 1.0)
        self.assertNotIn("images", payload)
        roundtrip = Observation.from_dict(observation.to_dict())
        self.assertEqual(roundtrip.images, [image])
        self.assertEqual(roundtrip.pose, observation.pose)
        self.assertEqual(roundtrip.state, observation.state)
        self.assertEqual(roundtrip.step, 4)
        with self.assertRaises(ProtocolError):
            Observation.from_dict({"gripper": "half"})
        with self.assertRaises(ProtocolError):
            Observation.from_dict({"state": []})

    def test_observation_short_summary(self):
        observation = Observation(pose=Pose(0.5, 0.25, 0.0), gripper="closed", holding="cube")
        self.assertIn("pose=", observation.short())
        self.assertIn("holding=cube", observation.short())

    def test_action_result_requires_ok(self):
        with self.assertRaises(ProtocolError):
            ActionResult.from_dict({"message": "nope"})
        result = ActionResult(True, "done", pose=Pose(0, 0), gripper="open")
        self.assertEqual(ActionResult.from_dict(result.to_dict()), result)


class AngleTests(unittest.TestCase):
    def test_wrap_degrees(self):
        self.assertEqual(wrap_degrees(0), 0.0)
        self.assertEqual(wrap_degrees(370), 10.0)
        self.assertEqual(wrap_degrees(-190), 170.0)
        self.assertEqual(wrap_degrees(540), 180.0)
        self.assertEqual(wrap_degrees(-180), -180.0)


if __name__ == "__main__":
    unittest.main()
