"""Full-duplex Live runtime tests (offline, deterministic)."""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path

from rua_lite.adapters import SimAdapter
from rua_lite.duplex import DuplexConfig, DuplexEngine
from rua_lite.providers.base import BaseProvider, StreamEvent
from rua_lite.providers.demo import DemoProvider
from rua_lite.replay import format_replay
from rua_lite.sim import get_scene
from rua_lite.telemetry import RunRecorder, read_events
from tests.helpers import DEFAULT_TASK, REPO_ROOT, ScriptedProvider, child_env


class InstrumentedRobot:
    """A thread-safe simulator wrapper that exposes concurrency probes."""

    supports_concurrent_io = True

    def __init__(self, *, action_sleep_s: float = 0.0):
        self.inner = SimAdapter(get_scene("tabletop"), render=False)
        self.action_sleep_s = action_sleep_s
        self.action_started = threading.Event()
        self.action_finished = threading.Event()
        self.action_running = threading.Event()
        self.actions: list[tuple[str, dict]] = []
        self.observe_count = 0
        self.observations_during_action = 0
        self._count_lock = threading.Lock()
        self._action_lock = threading.Lock()

    def describe(self):
        return self.inner.describe()

    def observe(self):
        with self._count_lock:
            self.observe_count += 1
            if self.action_running.is_set():
                self.observations_during_action += 1
        return self.inner.observe()

    def act(self, verb, args):
        with self._action_lock:
            self.actions.append((verb, args))
        if verb == "move_to":
            self.action_started.set()
            self.action_running.set()
            time.sleep(self.action_sleep_s)
            self.action_running.clear()
            self.action_finished.set()
        return self.inner.act(verb, args)

    def close(self) -> None:
        self.inner.close()


class ConfirmingRobot(InstrumentedRobot):
    """The simulator plus an adapter-declared confirmation requirement."""

    def __init__(self):
        super().__init__()
        spec = self.inner.describe()
        spec.confirm_actions = ("move_to",)
        self._spec = spec

    def describe(self):
        return self._spec


class ActionOverlapProvider(BaseProvider):
    """Proves model streaming continues while an actuator call is busy."""

    supports_images = False

    def __init__(self, robot: InstrumentedRobot):
        self.name = "fake:action-overlap"
        self.robot = robot
        self.requests = []
        self.action_finished_when_second_chunk_arrived: bool | None = None

    def stream(self, request):
        self.requests.append(request)
        yield StreamEvent(text="move_to 0.2 0.0\n")
        if not self.robot.action_started.wait(timeout=3.0):
            raise AssertionError("the actuator worker did not start the move")
        self.action_finished_when_second_chunk_arrived = self.robot.action_finished.is_set()
        yield StreamEvent(text='done "model stayed ahead of the action"\n')


class ObservationDuringGenerationProvider(BaseProvider):
    """Waits for the sensor thread while the model request is still open."""

    supports_images = False

    def __init__(self, robot: InstrumentedRobot, *, wanted: int = 2):
        self.name = "fake:observation-during-generation"
        self.robot = robot
        self.wanted = wanted
        self.observed_during_stream = 0
        self.requests = []

    def stream(self, request):
        self.requests.append(request)
        start = self.robot.observe_count
        deadline = time.monotonic() + 3.0
        while self.robot.observe_count - start < self.wanted and time.monotonic() < deadline:
            time.sleep(0.005)
        self.observed_during_stream = self.robot.observe_count - start
        yield StreamEvent(text='done "sensor kept sampling"\n')


class BargeInProvider(BaseProvider):
    """A scripted provider that can serve concurrent interrupted requests."""

    supports_images = False

    def __init__(self):
        self.name = "fake:barge-in"
        self.requests = []
        self.release_first = threading.Event()
        self._lock = threading.Lock()

    def stream(self, request):
        with self._lock:
            index = len(self.requests)
            self.requests.append(request)
        if index == 0:
            yield StreamEvent(text="move_to 0.1 0.0\nmove_to 0.2 0.0\n")
            # Simulate a long generation that would otherwise keep the request
            # open. A live runtime must interrupt it and start a new request.
            self.release_first.wait(timeout=2.0)
            yield StreamEvent(text='done "stale plan"\n')
        else:
            yield StreamEvent(text='done "steered to a new request"\n')


class DuplexBasicTests(unittest.TestCase):
    def test_demo_provider_and_recorder(self):
        with tempfile.TemporaryDirectory(prefix="rua-lite-duplex-") as tmp:
            robot = SimAdapter(get_scene("tabletop"), render=False)
            provider = DemoProvider()
            recorder = RunRecorder(
                task=DEFAULT_TASK,
                meta={"runtime": "full-duplex", "command": "live"},
                runs_dir=Path(tmp),
            )
            config = DuplexConfig(
                task=DEFAULT_TASK,
                dry_run=False,
                max_turns=5,
                max_seconds=20.0,
                observation_interval_s=0.05,
            )
            engine = DuplexEngine(provider=provider, robot=robot, config=config, recorder=recorder)
            try:
                result = engine.run()
            finally:
                recorder.close()
                robot.close()
            self.assertEqual(result.status, "done")
            self.assertEqual(result.commands, 7)
            self.assertEqual(result.turns, 2)
            self.assertEqual(result.mode, "live")
            events = read_events(recorder.run_dir)
            names = [event.get("event") for event in events]
            self.assertIn("duplex_start", names)
            self.assertIn("model_request", names)
            self.assertIn("model_response", names)
            self.assertIn("observation", names)
            prompt = (recorder.run_dir / "system_prompt.txt").read_text(encoding="utf-8")
            self.assertIn("LIVE OPERATOR SESSION", prompt)
            self.assertIn("LIVE USER DIRECTIVE", prompt)
            self.assertEqual(events[0]["event"], "session_start")
            replay_text = format_replay(recorder.run_dir)
            self.assertIn("session:  full-duplex", replay_text)
            self.assertIn("Model turns", replay_text)


class DuplexConcurrencyTests(unittest.TestCase):
    def test_action_executes_while_model_is_still_streaming(self):
        robot = InstrumentedRobot(action_sleep_s=0.25)
        provider = ActionOverlapProvider(robot)
        config = DuplexConfig(
            task="Move right.",
            dry_run=False,
            max_turns=3,
            max_seconds=10.0,
            observation_interval_s=0.02,
        )
        engine = DuplexEngine(provider=provider, robot=robot, config=config)
        try:
            result = engine.run()
        finally:
            robot.close()
        self.assertEqual(result.status, "done")
        self.assertIsNotNone(provider.action_finished_when_second_chunk_arrived)
        self.assertFalse(provider.action_finished_when_second_chunk_arrived)
        self.assertEqual(result.commands, 1)

    def test_sensor_samples_during_a_long_model_request(self):
        robot = InstrumentedRobot()
        provider = ObservationDuringGenerationProvider(robot)
        config = DuplexConfig(
            task="Wait for observations.",
            dry_run=False,
            max_turns=3,
            max_seconds=10.0,
            observation_interval_s=0.02,
        )
        engine = DuplexEngine(provider=provider, robot=robot, config=config)
        try:
            result = engine.run()
        finally:
            robot.close()
        self.assertEqual(result.status, "done")
        self.assertGreaterEqual(provider.observed_during_stream, 2)

    def test_sensor_samples_while_an_action_is_in_flight(self):
        robot = InstrumentedRobot(action_sleep_s=0.25)
        provider = ActionOverlapProvider(robot)
        config = DuplexConfig(
            task="Move right.",
            dry_run=False,
            max_turns=3,
            max_seconds=10.0,
            observation_interval_s=0.02,
        )
        engine = DuplexEngine(provider=provider, robot=robot, config=config)
        try:
            result = engine.run()
        finally:
            robot.close()
        self.assertEqual(result.status, "done")
        self.assertGreaterEqual(robot.observations_during_action, 1)


class DuplexSteeringTests(unittest.TestCase):
    def test_operator_steering_interrupts_model_and_drops_queued_commands(self):
        robot = InstrumentedRobot(action_sleep_s=0.3)
        provider = BargeInProvider()
        config = DuplexConfig(
            task="Move right twice.",
            dry_run=False,
            max_turns=4,
            max_seconds=10.0,
            observation_interval_s=0.02,
        )
        engine = DuplexEngine(provider=provider, robot=robot, config=config)
        results = []
        errors = []

        def run() -> None:
            try:
                results.append(engine.run())
            except BaseException as exc:  # pragma: no cover - test failure diagnostics
                errors.append(exc)

        thread = threading.Thread(target=run, name="duplex-test-runner", daemon=True)
        try:
            thread.start()
            self.assertTrue(robot.action_started.wait(timeout=3.0), "first command never started")
            self.assertTrue(engine.submit_user_text("Actually, stop and wait."))
            thread.join(timeout=5.0)
            self.assertFalse(thread.is_alive(), "the old model stream was allowed to block barge-in")
            self.assertFalse(errors, f"engine raised: {errors!r}")
            self.assertEqual(len(results), 1)
            result = results[0]
            self.assertEqual(result.status, "done")
            self.assertEqual(result.summary, "steered to a new request")
            self.assertEqual(result.commands, 1)
            self.assertEqual(len(robot.actions), 1)
            self.assertEqual(robot.actions[0][0], "move_to")
            self.assertLess(result.elapsed_s, 1.5)
            self.assertEqual(len(provider.requests), 2)
            self.assertTrue(
                any(
                    message.role == "user"
                    and message.text.startswith("LIVE USER DIRECTIVE: ")
                    and "Actually, stop and wait." in message.text
                    for message in provider.requests[1].messages
                )
            )
        finally:
            provider.release_first.set()
            thread.join(timeout=2.0)
            robot.close()


class ConfirmationProvider(BaseProvider):
    supports_images = False

    def __init__(self):
        self.name = "fake:confirmation"
        self.requests = []
        self.release_first = threading.Event()
        self._lock = threading.Lock()

    def stream(self, request):
        with self._lock:
            index = len(self.requests)
            self.requests.append(request)
        if index == 0:
            yield StreamEvent(text="move_to 0.1 0.0\n")
            self.release_first.wait(timeout=2.0)
            yield StreamEvent(text='done "stale after confirmation"\n')
        else:
            yield StreamEvent(text='done "steered while waiting for confirmation"\n')


class DuplexSafetyTests(unittest.TestCase):
    def test_steering_while_confirmation_is_pending_cancels_the_action(self):
        robot = ConfirmingRobot()
        provider = ConfirmationProvider()
        confirmation_started = threading.Event()
        confirmation_release = threading.Event()
        steering_seen = threading.Event()

        def confirmer(command, verdict):
            confirmation_started.set()
            return confirmation_release.wait(timeout=3.0)

        def printer(message: str) -> None:
            if "operator steering:" in message:
                steering_seen.set()

        config = DuplexConfig(
            task="Wait for approval.",
            dry_run=False,
            max_turns=3,
            max_seconds=10.0,
            observation_interval_s=0.02,
        )
        engine = DuplexEngine(
            provider=provider,
            robot=robot,
            config=config,
            printer=printer,
            confirmer=confirmer,
        )
        results = []
        errors = []

        def run() -> None:
            try:
                results.append(engine.run())
            except BaseException as exc:  # pragma: no cover - test failure diagnostics
                errors.append(exc)

        thread = threading.Thread(target=run, name="duplex-confirm-test", daemon=True)
        try:
            thread.start()
            self.assertTrue(confirmation_started.wait(timeout=3.0), "confirmation was never requested")
            self.assertTrue(engine.submit_user_text("Do not move yet."))
            self.assertTrue(steering_seen.wait(timeout=3.0), "steering was not processed")
            confirmation_release.set()
            thread.join(timeout=5.0)
            self.assertFalse(thread.is_alive())
            self.assertFalse(errors, f"engine raised: {errors!r}")
            result = results[0]
            self.assertEqual(result.status, "done")
            self.assertEqual(result.summary, "steered while waiting for confirmation")
            self.assertEqual(robot.actions, [])
            self.assertEqual(len(provider.requests), 2)
            self.assertIn("CANCELLED", provider.requests[1].messages[-1].text)
        finally:
            provider.release_first.set()
            confirmation_release.set()
            thread.join(timeout=2.0)
            robot.close()

    def test_gate_denial_skips_later_commands_and_replans(self):
        robot = InstrumentedRobot()
        provider = ScriptedProvider(
            [
                "move_to 9 9\nmove_to 0.2 0.0\n",
                'done "recovered after refusal"\n',
            ]
        )
        config = DuplexConfig(
            task="Do something unsafe.",
            dry_run=False,
            max_turns=3,
            max_seconds=10.0,
            observation_interval_s=0.02,
            max_problems=4,
        )
        engine = DuplexEngine(provider=provider, robot=robot, config=config)
        try:
            result = engine.run()
        finally:
            robot.close()
        self.assertEqual(result.status, "done")
        self.assertEqual(result.summary, "recovered after refusal")
        self.assertEqual(result.denied, 1)
        self.assertEqual(result.commands, 0)
        self.assertEqual(robot.actions, [])
        self.assertEqual(len(provider.requests), 2)
        self.assertIn("REFUSED", provider.requests[1].messages[-1].text)


class DuplexShowcaseTests(unittest.TestCase):
    def test_offline_showcase_steers_and_completes(self):
        with tempfile.TemporaryDirectory(prefix="rua-lite-duplex-showcase-") as tmp:
            completed = subprocess.run(
                [
                    sys.executable,
                    str(REPO_ROOT / "examples" / "duplex_demo.py"),
                    "--runs-dir",
                    tmp,
                ],
                input="",
                text=True,
                encoding="utf-8",
                errors="replace",
                capture_output=True,
                timeout=60,
                cwd=str(REPO_ROOT),
                env=child_env(),
            )
            self.assertEqual(completed.returncode, 0, completed.stdout + completed.stderr)
            self.assertIn("final summary: Placed blue cube in drop zone.", completed.stdout)
            self.assertIn("queued commands dropped when steering arrived: 1", completed.stdout)
            self.assertIn("sensor samples while an actuator call was in flight:", completed.stdout)
            run_dirs = [path for path in Path(tmp).iterdir() if path.is_dir()]
            self.assertEqual(len(run_dirs), 1)
            summary = json.loads((run_dirs[0] / "summary.json").read_text(encoding="utf-8"))
            self.assertEqual(summary["result"]["status"], "done")
            self.assertEqual(
                summary["result"]["final_observation"]["payload"]["state"]["objects_in_zones"]["blue_cube"],
                ["drop_zone"],
            )
            self.assertEqual(summary["meta"]["runtime"], "full-duplex")


if __name__ == "__main__":
    unittest.main()
