"""Built-in simulator and renderer tests."""

from __future__ import annotations

import copy
import json
import tempfile
import unittest
from pathlib import Path

from rua_lite.adapters import SimAdapter
from rua_lite.sim import SimWorld, default_task, get_scene, scene_names
from rua_lite.types import RuaError


class SceneTests(unittest.TestCase):
    def test_built_in_scenes(self):
        self.assertEqual(set(scene_names()), {"tabletop", "corridor"})
        scene = get_scene("tabletop")
        self.assertEqual(scene["id"], "tabletop")
        self.assertIn("red cube", default_task("tabletop"))
        self.assertIn("charging dock", default_task("corridor"))

    def test_custom_scene_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "world.json"
            scene = copy.deepcopy(get_scene("tabletop"))
            scene["id"] = "custom"
            scene["default_task"] = "Do the custom thing."
            path.write_text(json.dumps(scene), encoding="utf-8")
            loaded = get_scene(str(path))
            self.assertEqual(loaded["id"], "custom")
            self.assertEqual(default_task(str(path), loaded), "Do the custom thing.")

    def test_example_warehouse_world(self):
        path = Path(__file__).resolve().parents[1] / "examples" / "worlds" / "warehouse.json"
        scene = get_scene(str(path))
        self.assertEqual(scene["id"], "warehouse")
        self.assertEqual(default_task(str(path), scene), scene["default_task"])
        world = SimWorld(scene)
        self.assertEqual(len(world.objects), 2)
        self.assertEqual(world.observe().pose.x, -1.8)

    def test_unknown_scene_reports_names(self):
        with self.assertRaises(RuaError) as ctx:
            get_scene("no-such-scene")
        self.assertIn("tabletop", str(ctx.exception))

    def test_scene_validation(self):
        base = get_scene("tabletop")
        bad = copy.deepcopy(base)
        bad["objects"].append(dict(bad["objects"][0]))
        with self.assertRaises(RuaError):
            SimWorld(bad)
        bad = copy.deepcopy(base)
        bad["objects"][0]["x"] = 99.0
        with self.assertRaises(RuaError):
            SimWorld(bad)
        bad = copy.deepcopy(base)
        bad["workspace"]["x"] = [1, 1]
        with self.assertRaises(RuaError):
            SimWorld(bad)
        bad = copy.deepcopy(base)
        bad["limits"]["max_step_m"] = 0
        with self.assertRaises(RuaError):
            SimWorld(bad)
        bad = copy.deepcopy(base)
        bad["robot"]["start"]["x"] = 77.0
        with self.assertRaises(RuaError):
            SimWorld(bad)


class SimWorldTests(unittest.TestCase):
    def setUp(self):
        self.world = SimWorld(get_scene("tabletop"))

    def test_initial_observation(self):
        observation = self.world.observe()
        self.assertEqual(observation.pose.x, 0.0)
        self.assertEqual(observation.gripper, "open")
        self.assertIsNone(observation.holding)
        self.assertEqual(len(observation.state["objects"]), 2)
        self.assertIn("red_cube", observation.state["objects_in_zones"])
        self.assertIn("R", observation.text)
        self.assertIn("legend", observation.text)
        self.assertIn("gripper open", observation.short())
        self.assertEqual(SimWorld(get_scene("tabletop")).observe().payload(), self.world.observe().payload())

    def test_move_to_success_and_step_limit(self):
        result = self.world.act("move_to", {"x": 0.4, "y": 0.0})
        self.assertTrue(result.ok)
        self.assertAlmostEqual(result.pose.x, 0.4)
        self.assertGreater(self.world.time_s, 0)
        result = self.world.act("move_to", {"x": 1.0, "y": 0.0})
        self.assertFalse(result.ok)
        self.assertIn("max_step_m", result.message)
        self.assertEqual(self.world.pose.x, 0.4)
        result = self.world.act("move_to", {"x": 1.5, "y": 0.0})
        self.assertFalse(result.ok)
        self.assertEqual(self.world.pose.x, 0.4)

    def test_rotate_wraps_and_honours_limit(self):
        result = self.world.act("rotate", {"deg": 90})
        self.assertTrue(result.ok)
        self.assertEqual(result.pose.yaw_deg, 90.0)
        result = self.world.act("rotate", {"deg": 100})
        self.assertTrue(result.ok)
        self.assertEqual(result.pose.yaw_deg, -170.0)  # 190 wraps around
        result = self.world.act("rotate", {"deg": 190})
        self.assertFalse(result.ok)
        self.assertEqual(result.pose.yaw_deg, -170.0)
        result = self.world.act("rotate", {"deg": -10})
        self.assertTrue(result.ok)
        self.assertEqual(result.pose.yaw_deg, -180.0)
        self.world.reset()
        self.assertEqual(self.world.act("rotate", {"deg": 180}).pose.yaw_deg, 180.0)

    def test_gripper_grasp_carry_and_release(self):
        # Approach the red cube in two steps.
        self.assertTrue(self.world.act("move_to", {"x": 0.45, "y": 0.22}).ok)
        self.assertTrue(self.world.act("move_to", {"x": 0.8, "y": 0.4}).ok)
        close = self.world.act("gripper", {"state": "closed"})
        self.assertTrue(close.ok, close.message)
        self.assertEqual(close.holding, "red_cube")
        self.assertEqual(self.world.gripper, "closed")
        observation = self.world.observe()
        red = next(item for item in observation.state["objects"] if item["id"] == "red_cube")
        self.assertTrue(red["held"])
        # already holding is idempotent
        again = self.world.act("gripper", {"state": "closed"})
        self.assertTrue(again.ok)
        self.assertEqual(again.message, "already holding red_cube")
        # carry the object
        self.assertTrue(self.world.act("move_to", {"x": 0.6, "y": 0.2}).ok)
        red = next(item for item in self.world.observe().state["objects"] if item["id"] == "red_cube")
        self.assertAlmostEqual(red["x"], 0.6, places=4)
        self.assertAlmostEqual(red["y"], 0.2, places=4)
        # release
        release = self.world.act("gripper", {"state": "open"})
        self.assertTrue(release.ok)
        self.assertIsNone(release.holding)
        self.assertEqual(self.world.gripper, "open")
        red = next(item for item in self.world.observe().state["objects"] if item["id"] == "red_cube")
        self.assertFalse(red["held"])
        self.assertEqual((red["x"], red["y"]), (0.6, 0.2))
        # Move away from the released object before trying an empty close.
        self.assertTrue(self.world.act("move_to", {"x": 0.2, "y": 0.2}).ok)
        fail = self.world.act("gripper", {"state": "closed"})
        self.assertFalse(fail.ok)
        self.assertIn("no object", fail.message)
        # already closed and empty cannot grasp until reopened
        fail = self.world.act("gripper", {"state": "closed"})
        self.assertFalse(fail.ok)
        self.assertIn("already closed", fail.message)
        self.assertTrue(self.world.act("gripper", {"state": "open"}).ok)

    def test_grasp_failure_leaves_gripper_closed(self):
        result = self.world.act("gripper", {"state": "closed"})
        self.assertFalse(result.ok)
        self.assertEqual(self.world.gripper, "closed")
        self.assertIsNone(self.world.holding)
        self.assertTrue(self.world.act("gripper", {"state": "open"}).ok)

    def test_wait_home_stop_and_reset(self):
        before = self.world.time_s
        self.assertTrue(self.world.act("wait", {"ms": 500}).ok)
        self.assertAlmostEqual(self.world.time_s - before, 0.5)
        self.assertFalse(self.world.act("wait", {"ms": 6000}).ok)
        self.assertTrue(self.world.act("move_to", {"x": 0.4, "y": 0.0}).ok)
        self.assertTrue(self.world.act("rotate", {"deg": 45}).ok)
        home = self.world.act("home", {})
        self.assertTrue(home.ok)
        self.assertEqual((home.pose.x, home.pose.y, home.pose.yaw_deg), (0.0, 0.0, 0.0))
        stop = self.world.act("stop", {})
        self.assertTrue(stop.ok)
        self.world.reset()
        self.assertEqual(self.world.pose, self.world.start_pose)
        self.assertEqual(self.world.observe().payload(), SimWorld(get_scene("tabletop")).observe().payload())

    def test_unknown_action_fails(self):
        result = self.world.act("fly", {})
        self.assertFalse(result.ok)
        self.assertIn("does not support", result.message)

    def test_objects_in_zones_after_place(self):
        # Teleport through legal steps to the red cube, grab it, then carry it
        # to the drop zone in multiple legal moves.
        for x, y in [(0.45, 0.22), (0.8, 0.4)]:
            self.assertTrue(self.world.act("move_to", {"x": x, "y": y}).ok)
        self.assertTrue(self.world.act("gripper", {"state": "closed"}).ok)
        for x, y in [(0.46, 0.04), (0.12, -0.32), (0.0, -0.45)]:
            self.assertTrue(self.world.act("move_to", {"x": x, "y": y}).ok)
        self.assertTrue(self.world.act("gripper", {"state": "open"}).ok)
        observation = self.world.observe()
        self.assertEqual(observation.state["objects_in_zones"]["red_cube"], ["drop_zone"])
        self.assertEqual(observation.state["objects_in_zones"]["blue_cube"], [])


class SimAdapterTests(unittest.TestCase):
    def test_adapter_spec_and_observation(self):
        adapter = SimAdapter(get_scene("tabletop"), render=True)
        spec = adapter.describe()
        self.assertEqual(spec.name, "sim://tabletop")
        self.assertEqual(spec.kind, "simulated")
        self.assertIn("move_to", spec.capabilities)
        self.assertEqual(spec.limits["max_step_m"], 0.55)
        observation = adapter.observe()
        self.assertEqual(len(observation.images), 1)
        self.assertTrue(observation.images[0].data.startswith(b"\x89PNG"))
        self.assertEqual(observation.images[0].mime, "image/png")
        moved = adapter.act("move_to", {"x": 0.2, "y": 0.0})
        self.assertTrue(moved.ok)
        adapter.close()

    def test_adapter_without_render_has_no_images(self):
        adapter = SimAdapter(get_scene("tabletop"), render=False)
        self.assertEqual(adapter.observe().images, [])

    def test_scene_dict_is_not_mutated_by_actions(self):
        scene = get_scene("tabletop")
        original = copy.deepcopy(scene)
        adapter = SimAdapter(scene, render=False)
        adapter.act("move_to", {"x": 0.2, "y": 0.0})
        adapter.observe()
        self.assertEqual(scene, original)


class RenderTests(unittest.TestCase):
    def test_render_png_signature_and_dimensions(self):
        world = SimWorld(get_scene("tabletop"))
        png = world.render_png()
        self.assertEqual(png[:8], b"\x89PNG\r\n\x1a\n")
        self.assertEqual(png[12:16], b"IHDR")
        width = int.from_bytes(png[16:20], "big")
        height = int.from_bytes(png[20:24], "big")
        self.assertEqual((width, height), (640, 500))
        self.assertEqual(png, world.render_png())
        self.assertIn(b"IDAT", png)
        self.assertTrue(png.endswith(b"IEND\xaeB`\x82"))

    def test_frames_change_when_robot_moves(self):
        world = SimWorld(get_scene("tabletop"))
        before = world.render_png()
        world.act("move_to", {"x": 0.2, "y": 0.2})
        after = world.render_png()
        self.assertNotEqual(before, after)

    def test_corridor_scene_renders(self):
        world = SimWorld(get_scene("corridor"))
        png = world.render_png()
        self.assertTrue(png.startswith(b"\x89PNG"))
        self.assertGreater(len(png), 1000)


if __name__ == "__main__":
    unittest.main()
