"""External-process bridge protocol tests."""

from __future__ import annotations

import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from rua_lite.adapters import BridgeAdapter, split_command
from rua_lite.providers.demo import DemoProvider
from rua_lite.types import RuaError
from tests.helpers import bridge_command, child_env


class BridgeTestCase(unittest.TestCase):
    def setUp(self):
        # Make child Python processes able to import rua_lite when the suite is
        # run from a source checkout without an editable install.
        env_patch = patch.dict(os.environ, child_env())
        env_patch.start()
        self.addCleanup(env_patch.stop)

    def test_describe_observe_act_and_close(self):
        adapter = BridgeAdapter(bridge_command("--scene", "tabletop", "--no-render"))
        try:
            spec = adapter.describe()
            self.assertEqual(spec.name, "sim://tabletop")
            self.assertIn("move_to", spec.capabilities)
            self.assertEqual(spec.limits["max_step_m"], 0.55)
            self.assertEqual(adapter.describe(), spec)  # cached
            observation = adapter.observe()
            self.assertAlmostEqual(observation.pose.x, 0.0)
            result = adapter.act("move_to", {"x": 0.2, "y": 0.0})
            self.assertTrue(result.ok)
            self.assertAlmostEqual(result.pose.x, 0.2)
            self.assertAlmostEqual(adapter.observe().pose.x, 0.2)
            self.assertEqual(adapter.act("gripper", {"state": "open"}).gripper, "open")
        finally:
            adapter.close()
        self.assertTrue(adapter._closed)

    def test_rendered_images_survive_the_protocol(self):
        adapter = BridgeAdapter(bridge_command("--scene", "tabletop"))
        try:
            adapter.describe()
            observation = adapter.observe()
            self.assertEqual(len(observation.images), 1)
            self.assertTrue(observation.images[0].data.startswith(b"\x89PNG"))
        finally:
            adapter.close()

    def test_non_json_stdout_is_a_clear_error(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "bad.py"
            path.write_text(
                "import sys, time\n"
                "for line in sys.stdin:\n"
                "    print('this is not protocol json', flush=True)\n"
                "    time.sleep(10)\n",
                encoding="utf-8",
            )
            adapter = BridgeAdapter([sys.executable, str(path)], close_timeout_s=0.2)
            try:
                with self.assertRaises(RuaError) as ctx:
                    adapter.describe()
                self.assertIn("non-JSON", str(ctx.exception))
            finally:
                adapter.close()

    def test_error_envelope_is_surfaced(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "bad.py"
            path.write_text(
                "import json, sys\n"
                "for line in sys.stdin:\n"
                "    request = json.loads(line)\n"
                "    print(json.dumps({'id': request.get('id'), 'error': 'boom from bridge'}), flush=True)\n",
                encoding="utf-8",
            )
            adapter = BridgeAdapter([sys.executable, str(path)], close_timeout_s=0.2)
            try:
                with self.assertRaises(RuaError) as ctx:
                    adapter.describe()
                self.assertIn("boom from bridge", str(ctx.exception))
            finally:
                adapter.close()

    def test_invalid_spec_is_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "bad.py"
            path.write_text(
                "import json, sys\n"
                "for line in sys.stdin:\n"
                "    request = json.loads(line)\n"
                "    if request.get('method') == 'describe':\n"
                "        result = {'name': 'no-stop', 'capabilities': ['observe']}\n"
                "    else:\n"
                "        result = {}\n"
                "    print(json.dumps({'id': request.get('id'), 'result': result}), flush=True)\n",
                encoding="utf-8",
            )
            adapter = BridgeAdapter([sys.executable, str(path)], close_timeout_s=0.2)
            try:
                with self.assertRaises(RuaError) as ctx:
                    adapter.describe()
                self.assertIn("stop", str(ctx.exception))
            finally:
                adapter.close()

    def test_request_timeout_is_a_clear_error(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "slow.py"
            path.write_text(
                "import json, sys, time\n"
                "for line in sys.stdin:\n"
                "    request = json.loads(line)\n"
                "    method = request.get('method')\n"
                "    if method == 'describe':\n"
                "        result = {'name': 'slow', 'capabilities': ['observe', 'stop']}\n"
                "        print(json.dumps({'id': request.get('id'), 'result': result}), flush=True)\n"
                "    elif method == 'observe':\n"
                "        time.sleep(10)\n",
                encoding="utf-8",
            )
            adapter = BridgeAdapter([sys.executable, str(path)], observe_timeout_s=0.2, close_timeout_s=0.2)
            try:
                self.assertEqual(adapter.describe().name, "slow")
                with self.assertRaises(RuaError) as ctx:
                    adapter.observe()
                self.assertIn("did not answer", str(ctx.exception))
            finally:
                adapter.close()

    def test_engine_runs_through_a_bridge(self):
        from tests.helpers import Harness

        robot = BridgeAdapter(bridge_command("--scene", "tabletop", "--no-render"))
        with Harness(DemoProvider(), robot=robot) as h:
            result = h.run()
            self.assertEqual(result.status, "done")
            self.assertEqual(
                result.final_observation["payload"]["state"]["objects_in_zones"]["red_cube"],
                ["drop_zone"],
            )

    def test_split_command_keeps_quoted_paths_with_spaces(self):
        tokens = split_command('python "C:/Program Files/robot.py" --scene tabletop')
        self.assertEqual(tokens, ["python", "C:/Program Files/robot.py", "--scene", "tabletop"])
        with self.assertRaises(RuaError):
            split_command("   ")


if __name__ == "__main__":
    unittest.main()
