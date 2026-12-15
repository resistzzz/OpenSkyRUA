"""Engine loop tests (offline, deterministic)."""

from __future__ import annotations

import tempfile
import time
import unittest
from pathlib import Path

from rua_lite.adapters import SimAdapter
from rua_lite.providers.base import BaseProvider, StreamEvent
from rua_lite.providers.demo import DemoProvider
from rua_lite.sim import get_scene
from rua_lite.telemetry import read_events, read_summary
from rua_lite.types import ProviderError
from tests.helpers import (
    DelegatingRobot,
    Harness,
    ScriptedProvider,
    make_spec,
)


class PoseProbeProvider(BaseProvider):
    """Checks that the first streamed line has already been executed."""

    name = "fake:pose-probe"

    def __init__(self, robot):
        self.robot = robot
        self.requests = []
        self.pose_before_second_chunk = None

    def stream(self, request):
        self.requests.append(request)
        yield StreamEvent(text="move_to 0.2 0.0\n")
        self.pose_before_second_chunk = self.robot.observe().pose
        yield StreamEvent(text='move_to 0.4 0.0\ndone "arrived"\n')


class StopAfterFirstChunkProvider(BaseProvider):
    name = "fake:stop-after-first"

    def __init__(self, holder):
        self.holder = holder
        self.requests = []

    def stream(self, request):
        self.requests.append(request)
        yield StreamEvent(text="move_to 0.1 0.0\n")
        self.holder["engine"].request_stop("test stop")
        yield StreamEvent(text='move_to 0.2 0.0\ndone "must not run"\n')


class FileStopProvider(BaseProvider):
    name = "fake:file-stop"

    def __init__(self, path: Path):
        self.path = path
        self.requests = []

    def stream(self, request):
        self.requests.append(request)
        yield StreamEvent(text="move_to 0.1 0.0\n")
        self.path.write_text("stop", encoding="utf-8")
        time.sleep(0.35)
        yield StreamEvent(text='move_to 0.2 0.0\ndone "must not run"\n')


class FailingProvider(BaseProvider):
    name = "fake:failing"

    def stream(self, request):
        raise ProviderError("provider rejected key sk-abcdefghijklmnopqrstuvwxyz")
        yield  # pragma: no cover


class ExplodingActRobot:
    """Delegates observation to the simulator, but raises on move_to."""

    def __init__(self):
        self.inner = SimAdapter(get_scene("tabletop"), render=False)
        self.stop_calls = 0

    def describe(self):
        return self.inner.describe()

    def observe(self):
        return self.inner.observe()

    def act(self, verb, args):
        if verb == "move_to":
            raise RuntimeError("motor driver exploded")
        if verb == "stop":
            self.stop_calls += 1
        return self.inner.act(verb, args)

    def close(self):
        self.inner.close()


class EngineSuccessTests(unittest.TestCase):
    def test_demo_provider_completes_pick_and_place(self):
        provider = DemoProvider()
        with Harness(provider) as h:
            result = h.run()
            self.assertEqual(result.status, "done")
            self.assertIn("Placed", result.summary)
            self.assertEqual(result.turns, 2)
            self.assertEqual(result.commands, 7)
            self.assertEqual(result.denied, 0)
            self.assertEqual(result.errors, 0)
            self.assertEqual(result.mode, "live")
            self.assertEqual(
                result.final_observation["payload"]["state"]["objects_in_zones"]["red_cube"],
                ["drop_zone"],
            )
            events = read_events(h.run_dir)
            self.assertEqual(events[0]["event"], "session_start")
            self.assertEqual(events[-1]["event"], "session_end")
            summary = read_summary(h.run_dir)
            self.assertIsNotNone(summary)
            assert summary is not None
            self.assertEqual(summary["result"]["status"], "done")
            self.assertTrue((h.run_dir / "system_prompt.txt").is_file())
            self.assertTrue((h.run_dir / "events.jsonl").is_file())
            self.assertTrue((h.run_dir / "task.txt").is_file())

    def test_streamed_lines_execute_before_the_model_finishes(self):
        robot = SimAdapter(get_scene("tabletop"), render=False)
        provider = PoseProbeProvider(robot)
        with Harness(provider, robot=robot) as h:
            result = h.run()
            self.assertEqual(result.status, "done")
            self.assertIsNotNone(provider.pose_before_second_chunk)
            assert provider.pose_before_second_chunk is not None
            self.assertAlmostEqual(provider.pose_before_second_chunk.x, 0.2)
            self.assertEqual(len(provider.requests), 1)
            self.assertEqual(result.commands, 2)
            self.assertAlmostEqual(robot.observe().pose.x, 0.4)

    def test_done_in_the_same_plan_halts_later_lines(self):
        provider = ScriptedProvider(['say "working"\nmove_to 0.1 0.0\ndone "complete"\nmove_to 0.4 0.0\n'])
        with Harness(provider) as h:
            result = h.run()
            self.assertEqual(result.status, "done")
            self.assertEqual(result.summary, "complete")
            self.assertEqual(result.turns, 1)
            self.assertAlmostEqual(h.robot.observe().pose.x, 0.1)

    def test_prose_before_commands_is_ignored(self):
        provider = ScriptedProvider(
            ["Here is my plan:\n- move_to 0.1 0.0\nI will now confirm.\ndone \"finished\"\n"]
        )
        with Harness(provider) as h:
            result = h.run()
            self.assertEqual(result.status, "done")
            self.assertAlmostEqual(h.robot.observe().pose.x, 0.1)
            self.assertEqual(result.denied, 0)

    def test_only_say_is_a_final_answer(self):
        message = "I cannot complete this because the object is missing."
        provider = ScriptedProvider([f'say "{message}"\n'])
        with Harness(provider) as h:
            result = h.run()
            self.assertEqual(result.status, "answered")
            self.assertEqual(result.summary, message)
            self.assertEqual(len(provider.requests), 1)
            self.assertEqual(result.commands, 0)
            self.assertAlmostEqual(h.robot.observe().pose.x, 0.0)

    def test_final_observation_and_frames_are_recorded_after_done(self):
        provider = ScriptedProvider(["move_to 0.2 0.0\n", 'done "ok"\n'])
        robot = SimAdapter(get_scene("tabletop"), render=True)
        with Harness(provider, robot=robot) as h:
            result = h.run()
            self.assertEqual(result.status, "done")
            self.assertGreaterEqual(len(result.final_observation["payload"]["state"]["objects"]), 2)
            frames = sorted(path.name for path in (h.run_dir / "frames").glob("*"))
            self.assertGreaterEqual(len(frames), 2)
            self.assertEqual(frames[0], "frame-0000.png")
            events = read_events(h.run_dir)
            self.assertTrue(any(event["event"] == "observation" and event["reason"] == "final" for event in events))


class EngineSafetyTests(unittest.TestCase):
    def test_refusal_feedback_and_turn_halt(self):
        provider = ScriptedProvider(
            [
                "move_to 5.0 0.0\nmove_to 0.2 0.0\n",
                'done "recovered"\n',
            ]
        )
        with Harness(provider) as h:
            result = h.run()
            self.assertEqual(result.status, "done")
            self.assertEqual(result.denied, 1)
            self.assertEqual(result.commands, 0)
            self.assertEqual(len(provider.requests), 2)
            self.assertAlmostEqual(h.robot.observe().pose.x, 0.0)
            last_user = provider.requests[1].messages[-1]
            self.assertIn("outside the workspace", last_user.text)
            self.assertIn("The plan was halted", last_user.text)

    def test_invalid_command_halts_plan_and_is_reported(self):
        provider = ScriptedProvider(["gripper sideways\nmove_to 0.2 0.0\n", 'done "ok"\n'])
        with Harness(provider) as h:
            result = h.run()
            self.assertEqual(result.status, "done")
            self.assertEqual(result.denied, 1)
            self.assertEqual(result.commands, 0)
            self.assertAlmostEqual(h.robot.observe().pose.x, 0.0)
            self.assertIn("gripper state must be open or close", provider.requests[1].messages[-1].text)
            self.assertIn("REFUSED", provider.requests[1].messages[-1].text)

    def test_failed_action_is_reported_and_stops_rest_of_plan(self):
        provider = ScriptedProvider(["gripper close\nmove_to 0.1 0.0\n", 'done "ok"\n'])
        with Harness(provider) as h:
            result = h.run()
            self.assertEqual(result.status, "done")
            self.assertEqual(result.errors, 1)
            self.assertEqual(result.commands, 1)
            self.assertAlmostEqual(h.robot.observe().pose.x, 0.0)
            self.assertIn("FAILED", provider.requests[1].messages[-1].text)
            self.assertIn("no object", provider.requests[1].messages[-1].text)

    def test_confirmation_denied_by_callback(self):
        robot = DelegatingRobot(SimAdapter(get_scene("tabletop"), render=False), make_spec(confirm_actions=("move_to",)))
        calls = []

        def confirmer(command, verdict):
            calls.append((command.raw, verdict.reason))
            return False

        provider = ScriptedProvider(["move_to 0.2 0.0\n", 'done "ok"\n'])
        with Harness(provider, robot=robot, confirmer=confirmer) as h:
            result = h.run()
            self.assertEqual(result.status, "done")
            self.assertEqual(len(calls), 1)
            self.assertEqual(result.denied, 1)
            self.assertEqual(robot.actions, [])
            self.assertAlmostEqual(robot.observe().pose.x, 0.0)
            self.assertIn("confirmation declined", provider.requests[1].messages[-1].text)

    def test_confirmation_approved_by_callback(self):
        robot = DelegatingRobot(SimAdapter(get_scene("tabletop"), render=False), make_spec(confirm_actions=("move_to",)))
        calls = []

        def confirmer(command, verdict):
            calls.append(command.raw)
            return True

        provider = ScriptedProvider(["move_to 0.2 0.0\n", 'done "ok"\n'])
        with Harness(provider, robot=robot, confirmer=confirmer) as h:
            result = h.run()
            self.assertEqual(result.status, "done")
            self.assertEqual(len(calls), 1)
            self.assertEqual(result.commands, 1)
            self.assertEqual(robot.actions[0][0], "move_to")
            self.assertAlmostEqual(robot.observe().pose.x, 0.2)

    def test_auto_confirm_does_not_need_a_callback(self):
        robot = DelegatingRobot(SimAdapter(get_scene("tabletop"), render=False), make_spec(confirm_actions=("move_to",)))
        provider = ScriptedProvider(["move_to 0.2 0.0\n", 'done "ok"\n'])
        with Harness(provider, robot=robot, config_overrides={"auto_confirm": True}) as h:
            result = h.run()
            self.assertEqual(result.status, "done")
            self.assertEqual(result.commands, 1)
            self.assertAlmostEqual(robot.observe().pose.x, 0.2)

    def test_missing_confirmer_refuses_confirmation_action(self):
        robot = DelegatingRobot(SimAdapter(get_scene("tabletop"), render=False), make_spec(confirm_actions=("move_to",)))
        provider = ScriptedProvider(["move_to 0.2 0.0\n", 'done "ok"\n'])
        with Harness(provider, robot=robot) as h:
            result = h.run()
            self.assertEqual(result.status, "done")
            self.assertEqual(result.commands, 0)
            self.assertEqual(result.denied, 1)
            self.assertIn("confirmation declined", provider.requests[1].messages[-1].text)
            self.assertAlmostEqual(robot.observe().pose.x, 0.0)

    def test_auto_confirm_cannot_override_a_hard_limit(self):
        robot = DelegatingRobot(SimAdapter(get_scene("tabletop"), render=False), make_spec(confirm_actions=("move_to",)))
        provider = ScriptedProvider(["move_to 9.0 0.0\n", 'done "ok"\n'])
        with Harness(provider, robot=robot, config_overrides={"auto_confirm": True}) as h:
            result = h.run()
            self.assertEqual(result.denied, 1)
            self.assertEqual(result.commands, 0)
            self.assertEqual(robot.actions, [])
            self.assertAlmostEqual(robot.observe().pose.x, 0.0)

    def test_external_stop_halts_remote_plan_safely(self):
        holder = {}
        provider = StopAfterFirstChunkProvider(holder)
        with Harness(provider) as h:
            holder["engine"] = h.engine
            result = h.run()
            self.assertEqual(result.status, "stopped")
            self.assertEqual(result.commands, 1)
            self.assertIn("test stop", result.summary)
            self.assertAlmostEqual(h.robot.observe().pose.x, 0.1)
            self.assertEqual(len(provider.requests), 1)

    def test_estop_file_halts_a_running_run(self):
        with tempfile.TemporaryDirectory(prefix="rua-lite-estop-") as tmp:
            estop = Path(tmp) / "STOP"
            provider = FileStopProvider(estop)
            with Harness(provider, config_overrides={"estop_file": str(estop)}) as h:
                result = h.run()
                self.assertEqual(result.status, "stopped")
                self.assertIn("e-stop file", result.summary)
                self.assertEqual(result.commands, 1)
                self.assertAlmostEqual(h.robot.observe().pose.x, 0.1)
                self.assertEqual(len(provider.requests), 1)

    def test_robot_action_exception_triggers_robot_error_and_stop(self):
        robot = ExplodingActRobot()
        provider = ScriptedProvider(["move_to 0.1 0.0\n"])
        with Harness(provider, robot=robot) as h:
            result = h.run()
            self.assertEqual(result.status, "robot_error")
            self.assertIn("motor driver exploded", result.summary)
            self.assertEqual(robot.stop_calls, 1)
            self.assertEqual(len(provider.requests), 1)


class EngineTerminationTests(unittest.TestCase):
    def test_empty_response_ends_with_no_action(self):
        provider = ScriptedProvider([""])
        with Harness(provider) as h:
            result = h.run()
            self.assertEqual(result.status, "no_action")
            self.assertEqual(result.turns, 1)
            self.assertEqual(len(provider.requests), 1)

    def test_prose_only_response_is_retried_once(self):
        provider = ScriptedProvider(["I will think about this.", 'done "fixed"\n'])
        with Harness(provider) as h:
            result = h.run()
            self.assertEqual(result.status, "done")
            self.assertEqual(len(provider.requests), 2)
            self.assertIn("No command lines were found", provider.requests[1].messages[-1].text)

    def test_prose_only_twice_ends_with_no_action(self):
        provider = ScriptedProvider(["I will think about this.", "Still thinking."])
        with Harness(provider) as h:
            result = h.run()
            self.assertEqual(result.status, "no_action")
            self.assertEqual(result.turns, 2)
            self.assertEqual(len(provider.requests), 2)

    def test_max_turns_is_enforced(self):
        provider = ScriptedProvider(["observe\n", "observe\n", "observe\n"])
        with Harness(provider, config_overrides={"max_turns": 3}) as h:
            result = h.run()
            self.assertEqual(result.status, "max_turns")
            self.assertEqual(result.turns, 3)
            self.assertEqual(len(provider.requests), 3)

    def test_max_commands_is_enforced(self):
        provider = ScriptedProvider(["move_to 0.1 0.0\nmove_to 0.2 0.0\nmove_to 0.3 0.0\n"])
        with Harness(provider, config_overrides={"max_commands": 2}) as h:
            result = h.run()
            self.assertEqual(result.status, "max_commands")
            self.assertEqual(result.commands, 2)
            self.assertAlmostEqual(h.robot.observe().pose.x, 0.2)

    def test_repeated_refusals_end_as_stuck(self):
        provider = ScriptedProvider(["move_to 5.0 0.0\n", "move_to 5.0 0.0\n", "move_to 0.1 0.0\n"])
        with Harness(provider, config_overrides={"max_problems": 2}) as h:
            result = h.run()
            self.assertEqual(result.status, "stuck")
            self.assertEqual(result.turns, 2)
            self.assertEqual(len(provider.requests), 2)
            self.assertIn("outside the workspace", result.summary)

    def test_truncated_response_does_not_execute_partial_line(self):
        provider = ScriptedProvider(
            [
                [
                    StreamEvent(text="move_to 0.2 0.0\nmove_to 0.4"),
                    StreamEvent(finish_reason="length"),
                ],
                'done "after truncation"\n',
            ]
        )
        with Harness(provider) as h:
            result = h.run()
            self.assertEqual(result.status, "done")
            self.assertEqual(result.commands, 1)
            self.assertAlmostEqual(h.robot.observe().pose.x, 0.2)
            self.assertIn("output-token limit", provider.requests[1].messages[-1].text)

    def test_normal_trailing_line_without_newline_is_processed(self):
        provider = ScriptedProvider(
            [
                [StreamEvent(text="move_to 0.2 0.0", finish_reason="stop")],
                'done "ok"\n',
            ]
        )
        with Harness(provider) as h:
            result = h.run()
            self.assertEqual(result.status, "done")
            self.assertEqual(result.commands, 1)
            self.assertAlmostEqual(h.robot.observe().pose.x, 0.2)

    def test_provider_error_is_reported_and_redacted(self):
        provider = FailingProvider()
        with Harness(provider) as h:
            result = h.run()
            self.assertEqual(result.status, "provider_error")
            self.assertIn("Model request failed", result.summary)
            self.assertNotIn("sk-abcdefghijklmnopqrstuvwxyz", result.summary)
            self.assertNotIn("sk-abcdefghijklmnopqrstuvwxyz", result.error or "")
            events_text = (h.run_dir / "events.jsonl").read_text(encoding="utf-8")
            summary_text = (h.run_dir / "summary.json").read_text(encoding="utf-8")
            self.assertNotIn("sk-abcdefghijklmnopqrstuvwxyz", events_text)
            self.assertNotIn("sk-abcdefghijklmnopqrstuvwxyz", summary_text)
            self.assertIn("[REDACTED]", events_text)


class EngineDryRunAndVisionTests(unittest.TestCase):
    def test_dry_run_validates_but_never_actuates(self):
        provider = ScriptedProvider(["move_to 0.2 0.0\ngripper close\n"])
        with Harness(provider, dry_run=True) as h:
            result = h.run()
            self.assertEqual(result.status, "dry_run")
            self.assertEqual(result.mode, "dry-run")
            self.assertEqual(result.commands, 2)
            self.assertAlmostEqual(h.robot.observe().pose.x, 0.0)
            self.assertEqual(len(provider.requests), 1)
            actions = [event for event in read_events(h.run_dir) if event["event"] == "action"]
            self.assertEqual(len(actions), 2)
            self.assertTrue(all(event.get("dry_run") for event in actions))
            self.assertTrue(all(not event.get("dispatched") for event in actions))

    def test_dry_run_done_does_not_actuate(self):
        provider = ScriptedProvider(['move_to 0.2 0.0\ndone "planned"\n'])
        with Harness(provider, dry_run=True) as h:
            result = h.run()
            self.assertEqual(result.status, "done")
            self.assertEqual(result.commands, 1)
            self.assertAlmostEqual(h.robot.observe().pose.x, 0.0)

    def test_dry_run_does_not_ask_for_confirmation(self):
        robot = DelegatingRobot(SimAdapter(get_scene("tabletop"), render=False), make_spec(confirm_actions=("move_to",)))
        calls = []
        provider = ScriptedProvider(["move_to 0.2 0.0\n"])
        with Harness(provider, robot=robot, dry_run=True, confirmer=lambda c, v: calls.append(c) or True) as h:
            result = h.run()
            self.assertEqual(result.status, "dry_run")
            self.assertEqual(calls, [])
            self.assertEqual(robot.actions, [])

    def test_vision_attaches_only_the_newest_frame(self):
        robot = SimAdapter(get_scene("tabletop"), render=True)
        provider = ScriptedProvider(["move_to 0.1 0.0\n", 'done "ok"\n'])
        with Harness(
            provider, robot=robot, config_overrides={"vision": True}
        ) as h:
            result = h.run()
            self.assertEqual(result.status, "done")
            first = provider.requests[0].messages
            self.assertEqual(len(first), 1)
            self.assertEqual(len(first[0].images), 1)
            second = provider.requests[1].messages
            self.assertEqual([message.role for message in second], ["user", "assistant", "user"])
            self.assertEqual(second[0].images, ())
            self.assertEqual(second[1].images, ())
            self.assertEqual(len(second[2].images), 1)
            self.assertTrue(second[2].text.rstrip().endswith("An image of the current scene is attached."))

    def test_no_vision_means_no_attached_images_but_frames_are_saved(self):
        robot = SimAdapter(get_scene("tabletop"), render=True)
        provider = ScriptedProvider(["move_to 0.1 0.0\n", 'done "ok"\n'])
        with Harness(provider, robot=robot) as h:
            result = h.run()
            self.assertEqual(result.status, "done")
            for request in provider.requests:
                for message in request.messages:
                    self.assertEqual(message.images, ())
            self.assertGreaterEqual(len(list((h.run_dir / "frames").glob("*"))), 2)

    def test_history_alternates_roles_across_turns(self):
        provider = ScriptedProvider(
            [
                "move_to 0.1 0.0\n",
                "move_to 0.2 0.0\n",
                'done "ok"\n',
            ]
        )
        with Harness(provider) as h:
            result = h.run()
            self.assertEqual(result.status, "done")
            third = provider.requests[2].messages
            self.assertEqual([message.role for message in third], ["user", "assistant", "user", "assistant", "user"])
            self.assertIn("EXECUTION_REPORT", third[-1].text)

    def test_result_usage_totals_are_reported(self):
        from rua_lite.providers.base import Usage

        provider = ScriptedProvider(
            [
                [
                    StreamEvent(text="move_to 0.1 0.0\n"),
                    StreamEvent(usage=Usage(10, 5, 15), finish_reason="stop"),
                ],
                [
                    StreamEvent(text='done "ok"\n', usage=Usage(20, 5, 25), finish_reason="stop"),
                ],
            ]
        )
        with Harness(provider) as h:
            result = h.run()
            self.assertEqual(result.status, "done")
            self.assertEqual(result.usage["input_tokens"], 30)
            self.assertEqual(result.usage["output_tokens"], 10)
            self.assertEqual(result.usage["total_tokens"], 40)


if __name__ == "__main__":
    unittest.main()
