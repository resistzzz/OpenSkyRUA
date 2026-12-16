#!/usr/bin/env python3
"""Offline showcase for the full-duplex Live runtime.

The first model generation uses the normal offline demo planner, but the script
holds its stream open after the first two command lines.  While an actuator call
is in progress, a background "operator" interrupts the plan with a new task.
The pre-generated second command is discarded and the next generation completes
the new task.

Run it from an installed checkout::

    python examples/duplex_demo.py

It uses only the built-in simulator and the offline scripted planner: no API
key, network, or hardware is needed.
"""

from __future__ import annotations

import argparse
import sys
import threading
import time
from collections.abc import Callable, Iterator

from rua_lite.adapters import SimAdapter
from rua_lite.duplex import DuplexConfig, DuplexEngine
from rua_lite.providers.base import BaseProvider, ChatRequest, StreamEvent
from rua_lite.providers.demo import DemoProvider
from rua_lite.sim import get_scene
from rua_lite.telemetry import RunRecorder, read_events
from rua_lite.types import ActionResult, Observation

INITIAL_TASK = "Pick up the red cube and place it in the drop zone."
STEERING = "Pick up the blue cube and place it in the drop zone."


class TimelinePrinter:
    """Thread-safe timestamped printer shared by the engine and the script."""

    def __init__(self) -> None:
        self._start = time.monotonic()
        self._lock = threading.Lock()

    def __call__(self, message: str) -> None:
        stamp = time.monotonic() - self._start
        with self._lock:
            sys.stdout.write(f"[{stamp:6.2f}s] {message}\n")
            sys.stdout.flush()


class ShowcaseRobot(SimAdapter):
    """Simulator with a deliberately slow, externally visible move_to."""

    def __init__(
        self,
        *,
        action_delay_s: float,
        printer: Callable[[str], None],
    ) -> None:
        super().__init__(get_scene("tabletop"), render=False)
        self.action_delay_s = action_delay_s
        self.action_started = threading.Event()
        self.action_running = threading.Event()
        self._printer = printer
        self._count_lock = threading.Lock()
        self.samples_during_action = 0
        self._slow_first_move = True

    def observe(self) -> Observation:
        observation = super().observe()
        with self._count_lock:
            if self.action_running.is_set():
                self.samples_during_action += 1
                sample = self.samples_during_action
            else:
                sample = None
        if sample is not None:
            self._printer(f"[sensor] background sample {sample} while an actuator call is in flight")
        return observation

    def act(self, verb: str, args: dict) -> ActionResult:
        if verb == "move_to" and self._slow_first_move:
            self._slow_first_move = False
            self.action_started.set()
            self.action_running.set()
            self._printer(
                f"[robot] first move_to in progress (simulated {self.action_delay_s:g}s); "
                "sensor thread continues"
            )
            time.sleep(self.action_delay_s)
            self.action_running.clear()
        return super().act(verb, args)


class ShowcaseProvider(BaseProvider):
    """First generation pauses; later generations use the offline demo planner."""

    def __init__(self, *, robot: ShowcaseRobot, printer: Callable[[str], None]) -> None:
        self.name = "demo:live-showcase"
        self.supports_images = False
        self._robot = robot
        self._printer = printer
        self._demo = DemoProvider()
        self._request_lock = threading.Lock()
        self.request_count = 0
        self.paused_first = threading.Event()
        self.release_first = threading.Event()

    def stream(self, request: ChatRequest) -> Iterator[StreamEvent]:
        with self._request_lock:
            index = self.request_count
            self.request_count += 1
        if index > 0:
            yield from self._demo.stream(request)
            return

        # The tabletop pick-and-place plan starts with two moves and then a
        # gripper action. Yield the two moves, but keep the generation open so
        # the operator can interrupt before the gripper action is streamed.
        for count, event in enumerate(self._demo.stream(request)):
            yield event
            if count == 1:
                if not self._robot.action_started.wait(timeout=3.0):
                    self._printer("[model] warning: the first actuator call did not start")
                self._printer(
                    "[model] first actuator call is running; this generation is still open"
                )
                self.paused_first.set()
                self.release_first.wait(timeout=5.0)
                return


def _operator(engine: DuplexEngine, provider: ShowcaseProvider, printer: Callable[[str], None]) -> None:
    if not provider.paused_first.wait(timeout=5.0):
        printer("[operator] no pause point reached; nothing to steer")
        return
    # Let the main loop consume the second queued command before steering.
    time.sleep(0.4)
    printer(f"[operator] {STEERING}")
    if not engine.submit_user_text(STEERING):
        printer("[operator] the session is no longer accepting input")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="OpenSkyRUA full-duplex Live showcase (offline)")
    parser.add_argument("--runs-dir", default=None, help="directory for the run log (default: runs/)")
    args = parser.parse_args(argv)

    printer = TimelinePrinter()
    printer("OpenSkyRUA Live showcase")
    printer("offline demo: background sensing + streaming actuation + operator steering")
    printer(
        "watch the first move run while the generation is open; the operator switches to blue, "
        "and the queued second command is dropped"
    )
    printer("")

    robot = ShowcaseRobot(action_delay_s=2.0, printer=printer)
    provider = ShowcaseProvider(robot=robot, printer=printer)
    recorder = RunRecorder(
        task=INITIAL_TASK,
        meta={
            "command": "demo",
            "runtime": "full-duplex",
            "provider": provider.name,
            "robot": "sim:tabletop",
            "observation_interval_s": 0.2,
            "showcase": "examples/duplex_demo.py",
        },
        runs_dir=args.runs_dir,
    )
    engine = DuplexEngine(
        provider=provider,
        robot=robot,
        config=DuplexConfig(
            task=INITIAL_TASK,
            dry_run=False,
            max_turns=8,
            max_seconds=30.0,
            observation_interval_s=0.2,
        ),
        recorder=recorder,
        printer=printer,
    )
    operator_thread = threading.Thread(
        target=_operator,
        args=(engine, provider, printer),
        name="rua-lite-showcase-operator",
        daemon=True,
    )
    try:
        operator_thread.start()
        result = engine.run()
    finally:
        provider.release_first.set()
        operator_thread.join(timeout=2.0)
        recorder.close()
        robot.close()

    events = read_events(recorder.run_dir)
    live_samples = sum(
        1 for event in events if event.get("event") == "observation" and event.get("reason") == "live"
    )
    directives = [event for event in events if event.get("event") == "user_input"]
    steers = [event for event in events if event.get("event") == "steer_applied"]
    dropped = steers[-1].get("dropped_commands", 0) if steers else 0
    result_blue_in_zone = False
    if isinstance(result.final_observation, dict):
        payload = result.final_observation.get("payload")
        if isinstance(payload, dict):
            state = payload.get("state")
            if isinstance(state, dict):
                zones = state.get("objects_in_zones")
                if isinstance(zones, dict):
                    result_blue_in_zone = zones.get("blue_cube") == ["drop_zone"]

    print("")
    print("Showcase summary")
    print(f"  final status: {result.status}")
    print(f"  final summary: {result.summary}")
    print(f"  operator directives accepted: {len(directives)}")
    print(f"  queued commands dropped when steering arrived: {dropped}")
    print(f"  background sensor samples: {live_samples}")
    print(f"  sensor samples while an actuator call was in flight: {robot.samples_during_action}")
    print(f"  blue cube in drop zone: {result_blue_in_zone}")
    print(f"  run directory: {recorder.run_dir}")
    print(f"  inspect it with: python -m rua_lite replay \"{recorder.run_dir}\"")
    return 0 if result_blue_in_zone else 1


if __name__ == "__main__":
    raise SystemExit(main())
