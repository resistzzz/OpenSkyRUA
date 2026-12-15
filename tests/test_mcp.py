"""MCP stdio server tests."""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from rua_lite.adapters import SimAdapter
from rua_lite.mcp.server import DEFAULT_PROTOCOL_VERSION, TOOLS, McpServer
from rua_lite.providers.base import BaseProvider, StreamEvent
from rua_lite.sim import get_scene
from tests.helpers import DEFAULT_TASK, DelegatingRobot, child_env, make_spec


class SlowProvider(BaseProvider):
    name = "fake:slow"

    def __init__(self):
        self.started = threading.Event()

    def stream(self, request):
        self.started.set()
        for _ in range(200):
            time.sleep(0.05)
            yield StreamEvent(text=" ")
        yield StreamEvent(text='done "too late"\n')


def result_json(response):
    assert "result" in response, response
    content = response["result"]["content"]
    return json.loads(content[0]["text"])


class ProtocolTests(unittest.TestCase):
    def make_server(self, **kwargs):
        if "robot" not in kwargs:
            kwargs["robot"] = SimAdapter(get_scene("tabletop"), render=False)
        if "spec" not in kwargs:
            kwargs["spec"] = kwargs["robot"].describe()
        kwargs.setdefault("dry_run", True)
        kwargs.setdefault("auto_confirm", False)
        kwargs.setdefault("vision", False)
        server = McpServer(provider_spec=kwargs.pop("provider_spec", None), **kwargs)
        self.addCleanup(server.shutdown)
        return server

    def test_initialize_and_ping(self):
        server = self.make_server()
        response = server.handle_payload(
            {
                "jsonrpc": "2.0",
                "id": 1,
                "method": "initialize",
                "params": {
                    "protocolVersion": "2025-06-18",
                    "capabilities": {},
                    "clientInfo": {"name": "test", "version": "1"},
                },
            }
        )[0]
        result = response["result"]
        self.assertEqual(result["protocolVersion"], "2025-06-18")
        self.assertEqual(result["serverInfo"]["name"], "rua-lite")
        self.assertIn("tools", result["capabilities"])
        self.assertTrue(result["instructions"])
        # A date-shaped newer protocol version is echoed for forward interop.
        newer = server.handle_payload(
            {"jsonrpc": "2.0", "id": 2, "method": "initialize", "params": {"protocolVersion": "2099-01-01"}}
        )[0]
        self.assertEqual(newer["result"]["protocolVersion"], "2099-01-01")
        fallback = server.handle_payload(
            {"jsonrpc": "2.0", "id": 3, "method": "initialize", "params": {"protocolVersion": "garbage"}}
        )[0]
        self.assertEqual(fallback["result"]["protocolVersion"], DEFAULT_PROTOCOL_VERSION)
        ping = server.handle_payload({"jsonrpc": "2.0", "id": 4, "method": "ping"})[0]
        self.assertEqual(ping["result"], {})

    def test_notifications_have_no_response(self):
        server = self.make_server()
        responses = server.handle_payload(
            [
                {"jsonrpc": "2.0", "method": "notifications/initialized"},
                {"jsonrpc": "2.0", "id": 5, "method": "tools/list"},
            ]
        )
        self.assertEqual(len(responses), 1)
        self.assertEqual(responses[0]["id"], 5)
        self.assertEqual(
            server.handle_payload(
                [
                    {"jsonrpc": "2.0", "method": "notifications/cancelled", "params": {"requestId": 5}},
                    {"jsonrpc": "2.0", "id": 6, "method": "ping"},
                ]
            )[0]["id"],
            6,
        )

    def test_protocol_errors(self):
        server = self.make_server()
        invalid = server.handle_payload({"jsonrpc": "1.0", "id": 1, "method": "ping"})[0]
        self.assertEqual(invalid["error"]["code"], -32600)
        missing = server.handle_payload({"jsonrpc": "2.0", "id": 2})[0]
        self.assertEqual(missing["error"]["code"], -32600)
        bad_params = server.handle_payload({"jsonrpc": "2.0", "id": 3, "method": "tools/call", "params": []})[0]
        self.assertEqual(bad_params["error"]["code"], -32602)
        unknown_method = server.handle_payload({"jsonrpc": "2.0", "id": 4, "method": "resources/list"})[0]
        self.assertEqual(unknown_method["error"]["code"], -32601)
        unknown_tool = server.handle_payload(
            {
                "jsonrpc": "2.0",
                "id": 5,
                "method": "tools/call",
                "params": {"name": "nope", "arguments": {}},
            }
        )[0]
        self.assertEqual(unknown_tool["error"]["code"], -32602)
        bad_batch = server.handle_payload([])
        self.assertEqual(bad_batch[0]["error"]["code"], -32600)
        primitive = server.handle_payload(5)
        self.assertEqual(primitive[0]["error"]["code"], -32600)

    def test_tool_listing_schemas(self):
        server = self.make_server()
        tools = server.handle_payload({"jsonrpc": "2.0", "id": 1, "method": "tools/list"})[0]["result"]["tools"]
        names = [tool["name"] for tool in tools]
        self.assertEqual(
            names,
            ["rua_observe", "rua_act", "rua_run_task", "rua_task_status", "rua_tasks", "rua_stop"],
        )
        self.assertEqual([tool["name"] for tool in tools], [tool["name"] for tool in TOOLS])
        for tool in tools:
            self.assertEqual(tool["inputSchema"]["type"], "object")
            self.assertIn("description", tool)
            self.assertIn("annotations", tool)
        schemas = {tool["name"]: tool["inputSchema"] for tool in tools}
        self.assertEqual(schemas["rua_act"]["required"], ["commands"])
        self.assertEqual(schemas["rua_task_status"]["required"], ["id"])
        self.assertEqual({}, schemas["rua_observe"]["properties"])


class ObserveAndActTests(unittest.TestCase):
    def make_server(self, **kwargs):
        robot = kwargs.pop("robot", None) or SimAdapter(get_scene("tabletop"), render=kwargs.pop("render", False))
        spec = kwargs.pop("spec", None) or robot.describe()
        server = McpServer(
            robot=robot,
            spec=spec,
            dry_run=kwargs.pop("dry_run", True),
            auto_confirm=kwargs.pop("auto_confirm", False),
            vision=kwargs.pop("vision", False),
            provider_spec=kwargs.pop("provider_spec", None),
            **kwargs,
        )
        self.addCleanup(server.shutdown)
        return server

    def call_tool(self, server, name, arguments=None):
        response = server.handle_payload(
            {
                "jsonrpc": "2.0",
                "id": 1,
                "method": "tools/call",
                "params": {"name": name, "arguments": arguments or {}},
            }
        )[0]
        return response["result"]

    def test_observe_returns_spec_and_images(self):
        server = self.make_server(render=True)
        result = self.call_tool(server, "rua_observe")
        self.assertFalse(result["isError"])
        payload = result_json({"result": result})
        self.assertEqual(payload["mode"], "dry-run")
        self.assertEqual(payload["robot"]["name"], "sim://tabletop")
        self.assertEqual(payload["observation"]["pose"]["x"], 0.0)
        self.assertIn("view", payload)
        image_blocks = [block for block in result["content"] if block["type"] == "image"]
        self.assertEqual(len(image_blocks), 1)
        self.assertEqual(image_blocks[0]["mimeType"], "image/png")
        self.assertTrue(image_blocks[0]["data"])

    def test_act_dry_run_validates_without_moving(self):
        server = self.make_server(dry_run=True)
        result = self.call_tool(server, "rua_act", {"commands": "move_to 0.2 0.1\ngripper close"})
        self.assertFalse(result["isError"])
        payload = result_json({"result": result})
        self.assertEqual(payload["mode"], "dry-run")
        self.assertFalse(payload["halted"])
        self.assertEqual([row["outcome"] for row in payload["results"]], ["dry-run", "dry-run"])
        observation = self.call_tool(server, "rua_observe")
        self.assertEqual(result_json({"result": observation})["observation"]["pose"]["x"], 0.0)

    def test_act_refusal_halts_the_rest(self):
        server = self.make_server(dry_run=False)
        result = self.call_tool(server, "rua_act", {"commands": "move_to 9.0 0.0\nmove_to 0.1 0.0"})
        payload = result_json({"result": result})
        self.assertTrue(payload["halted"])
        self.assertEqual(payload["results"][0]["outcome"], "refused")
        self.assertIn("outside the workspace", payload["results"][0]["detail"])
        self.assertEqual(len(payload["results"]), 1)
        observation = self.call_tool(server, "rua_observe")
        self.assertEqual(result_json({"result": observation})["observation"]["pose"]["x"], 0.0)

    def test_act_live_moves_the_robot(self):
        server = self.make_server(dry_run=False)
        result = self.call_tool(server, "rua_act", {"commands": "move_to 0.2 0.0"})
        payload = result_json({"result": result})
        self.assertEqual(payload["results"][0]["outcome"], "ok")
        self.assertAlmostEqual(payload["observation"]["pose"]["x"], 0.2)
        self.assertEqual(payload["mode"], "live")

    def test_act_requires_commands_and_limits_lines(self):
        server = self.make_server()
        missing = self.call_tool(server, "rua_act", {})
        self.assertTrue(missing["isError"])
        too_many = "\n".join("observe" for _ in range(60))
        result = self.call_tool(server, "rua_act", {"commands": too_many})
        self.assertTrue(result["isError"])
        self.assertIn("Too many", result["content"][0]["text"])

    def test_act_prose_is_ignored_and_done_is_a_note(self):
        server = self.make_server()
        result = self.call_tool(server, "rua_act", {"commands": "This is prose.\ndone \"x\"\n"})
        payload = result_json({"result": result})
        self.assertEqual(payload["ignored_prose_lines"], 1)
        self.assertEqual(payload["results"][0]["outcome"], "note")

    def test_act_confirmation_policy(self):
        robot = DelegatingRobot(SimAdapter(get_scene("tabletop"), render=False), make_spec(confirm_actions=("move_to",)))
        server = self.make_server(robot=robot, dry_run=False, auto_confirm=False)
        result = self.call_tool(server, "rua_act", {"commands": "move_to 0.2 0.0"})
        payload = result_json({"result": result})
        self.assertEqual(payload["results"][0]["outcome"], "refused")
        self.assertIn("requires confirmation", payload["results"][0]["detail"])
        self.assertEqual(robot.actions, [])
        server = self.make_server(robot=robot, dry_run=False, auto_confirm=True)
        result = self.call_tool(server, "rua_act", {"commands": "move_to 0.2 0.0"})
        payload = result_json({"result": result})
        self.assertEqual(payload["results"][0]["outcome"], "ok")
        self.assertEqual(len(robot.actions), 1)

    def test_stop_without_task(self):
        server = self.make_server(dry_run=True)
        result = self.call_tool(server, "rua_stop")
        payload = result_json({"result": result})
        self.assertFalse(payload["stopped"])
        self.assertIn("dry-run", payload["detail"])


class TaskTests(unittest.TestCase):
    def make_server(self, **kwargs):
        robot = kwargs.pop("robot", None) or SimAdapter(get_scene("tabletop"), render=False)
        spec = kwargs.pop("spec", None) or robot.describe()
        server = McpServer(
            robot=robot,
            spec=spec,
            dry_run=kwargs.pop("dry_run", False),
            auto_confirm=kwargs.pop("auto_confirm", False),
            vision=kwargs.pop("vision", False),
            provider_spec=kwargs.pop("provider_spec", "demo:auto"),
            **kwargs,
        )
        self.addCleanup(server.shutdown)
        return server

    def call_tool(self, server, name, arguments=None):
        response = server.handle_payload(
            {
                "jsonrpc": "2.0",
                "id": 1,
                "method": "tools/call",
                "params": {"name": name, "arguments": arguments or {}},
            }
        )[0]
        return response.get("result", response)

    def wait_for_task(self, server, task_id, timeout=10.0):
        deadline = time.time() + timeout
        while time.time() < deadline:
            result = self.call_tool(server, "rua_task_status", {"id": task_id})
            payload = result_json({"result": result})
            if not payload["running"]:
                return payload
            time.sleep(0.02)
        raise AssertionError("task did not finish in time")

    def test_run_task_to_completion_and_list(self):
        with tempfile.TemporaryDirectory(prefix="rua-lite-mcp-") as tmp:
            server = self.make_server(dry_run=False, runs_dir=tmp)
            started = self.call_tool(server, "rua_run_task", {"task": DEFAULT_TASK})
            payload = result_json({"result": started})
            task_id = payload["task_id"]
            self.assertEqual(payload["mode"], "live")
            final = self.wait_for_task(server, task_id)
            self.assertEqual(final["state"], "done")
            self.assertIn("Placed", final["summary"])
            self.assertEqual(final["commands"], 7)
            self.assertTrue(Path(final["run_dir"]).is_dir())
            self.assertTrue((Path(final["run_dir"]) / "summary.json").is_file())
            listing = result_json({"result": self.call_tool(server, "rua_tasks")})
            self.assertEqual(listing["tasks"][0]["id"], task_id)
            # The robot lock is released after the task; observing works again.
            observed = self.call_tool(server, "rua_observe")
            self.assertEqual(result_json({"result": observed})["observation"]["pose"]["y"], -0.45)
            # Unknown task ids are tool errors, not crashes.
            missing = self.call_tool(server, "rua_task_status", {"id": "nope"})
            self.assertTrue(missing["isError"])

    def test_run_task_requires_a_provider(self):
        server = self.make_server(provider_spec=None)
        result = self.call_tool(server, "rua_run_task", {"task": DEFAULT_TASK})
        self.assertTrue(result["isError"])
        self.assertIn("--provider", result["content"][0]["text"])

    def test_run_task_validates_arguments(self):
        server = self.make_server()
        for arguments in [{}, {"task": "x", "max_turns": 0}, {"task": "x", "max_turns": True}]:
            with self.subTest(arguments=arguments):
                result = self.call_tool(server, "rua_run_task", arguments)
                self.assertTrue(result["isError"])
        result = self.call_tool(server, "rua_tasks", {"limit": 0})
        self.assertTrue(result["isError"])

    def test_long_task_is_busy_and_stoppable(self):
        with tempfile.TemporaryDirectory(prefix="rua-lite-mcp-") as tmp:
            slow = SlowProvider()
            server = self.make_server(dry_run=False, runs_dir=tmp)
            with patch("rua_lite.mcp.server.build_provider", lambda *a, **k: slow):
                started = self.call_tool(server, "rua_run_task", {"task": "take your time"})
                payload = result_json({"result": started})
                task_id = payload["task_id"]
                self.assertTrue(slow.started.wait(timeout=5))
                busy = self.call_tool(server, "rua_observe")
                self.assertTrue(busy["isError"])
                stopped = self.call_tool(server, "rua_stop")
                stop_payload = result_json({"result": stopped})
                self.assertEqual(stop_payload["task_id"], task_id)
                final = self.wait_for_task(server, task_id, timeout=10)
                self.assertEqual(final["state"], "stopped")
            after = self.call_tool(server, "rua_observe")
            self.assertEqual(result_json({"result": after})["mode"], "live")


class StdioProtocolTests(unittest.TestCase):
    def test_process_handshake_and_tools_over_stdio(self):
        messages = [
            {
                "jsonrpc": "2.0",
                "id": 1,
                "method": "initialize",
                "params": {
                    "protocolVersion": "2025-06-18",
                    "capabilities": {},
                    "clientInfo": {"name": "test", "version": "1"},
                },
            },
            {"jsonrpc": "2.0", "method": "notifications/initialized"},
            {"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
            {"jsonrpc": "2.0", "id": 3, "method": "tools/call", "params": {"name": "rua_observe", "arguments": {}}},
            {
                "jsonrpc": "2.0",
                "id": 4,
                "method": "tools/call",
                "params": {"name": "rua_act", "arguments": {"commands": "move_to 0.1 0.0"}},
            },
        ]
        completed = subprocess.run(
            [sys.executable, "-m", "rua_lite", "mcp", "--scene", "tabletop", "--no-render"],
            input="\n".join(json.dumps(message) for message in messages) + "\n",
            text=True,
            encoding="utf-8",
            errors="replace",
            capture_output=True,
            timeout=60,
            env=child_env(),
        )
        self.assertEqual(completed.returncode, 0, completed.stderr)
        responses = [json.loads(line) for line in completed.stdout.splitlines() if line.strip()]
        by_id = {response["id"]: response for response in responses}
        self.assertEqual(set(by_id), {1, 2, 3, 4})
        self.assertEqual(by_id[1]["result"]["protocolVersion"], "2025-06-18")
        self.assertEqual(len(by_id[2]["result"]["tools"]), 6)
        observe = by_id[3]["result"]
        self.assertFalse(observe["isError"])
        act_payload = json.loads(by_id[4]["result"]["content"][0]["text"])
        self.assertEqual(act_payload["results"][0]["outcome"], "dry-run")
        self.assertNotIn("Traceback", completed.stderr)

    def test_bad_json_gets_parse_error(self):
        completed = subprocess.run(
            [sys.executable, "-m", "rua_lite", "mcp", "--scene", "tabletop", "--no-render"],
            input="{not json}\n",
            text=True,
            encoding="utf-8",
            errors="replace",
            capture_output=True,
            timeout=30,
            env=child_env(),
        )
        self.assertEqual(completed.returncode, 0, completed.stderr)
        response = json.loads(completed.stdout.splitlines()[0])
        self.assertEqual(response["error"]["code"], -32700)


if __name__ == "__main__":
    unittest.main()
