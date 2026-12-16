#!/usr/bin/env python3
"""Run a short full-duplex Live demo inside the LIBERO simulator.

The demo uses a real LIBERO task (default: LIBERO-Object task 0) and the
high-level OpenSkyRUA skill adapter. An initial, incomplete operator request is
interrupted by a scripted operator while the first actuator call is running;
the completed request is the official LIBERO instruction, and the script
reports the simulator's final ``check_success()`` result.

It is an optional benchmark integration, like ``run.py``. Use the same Python
3.10 LIBERO environment described in benchmarks/libero/README.md:

    LIBERO_ROOT="$HOME/rua-bench/LIBERO" MUJOCO_GL=osmesa \
      "$HOME/rua-bench/.venv-libero/bin/python" benchmarks/libero/live_demo.py

The default provider is the offline scripted planner, so no API key is needed.
Pass ``--provider`` to use any provider configured in OpenSkyRUA.  The demo runs
in the simulator (LIBERO's ``task_success`` is checked); it does not actuate
real hardware.

With ``--gif`` or ``--mp4`` the simulator is rendered after every environment
step, giving a continuous motion clip. The legacy turn-boundary storyboard is
still available through ``--storyboard-gif``.
"""

from __future__ import annotations

import argparse
import math
import os
import sys
import threading
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

BENCH_DIR = Path(__file__).resolve().parent
REPO_ROOT = BENCH_DIR.parents[1]
for _path in (str(REPO_ROOT / "src"), str(BENCH_DIR)):
    if _path not in sys.path:
        sys.path.insert(0, _path)

from run import prepare_libero  # noqa: E402

from rua_lite.duplex import DuplexConfig, DuplexEngine  # noqa: E402
from rua_lite.providers import build_provider  # noqa: E402
from rua_lite.telemetry import RunRecorder, read_events  # noqa: E402


class TimelinePrinter:
    """Thread-safe timestamped printer shared by the demo and the engine."""

    def __init__(self) -> None:
        self._start = time.monotonic()
        self._lock = threading.Lock()

    def __call__(self, message: str) -> None:
        stamp = time.monotonic() - self._start
        with self._lock:
            sys.stdout.write(f"[{stamp:7.2f}s] {message}\n")
            sys.stdout.flush()


class PacedRobot:
    """Pace the first LIBERO action so the scripted operator can steer in flight."""

    # The wrapped LiberoAdapter is synchronous and not safe for concurrent
    # observe/act; let the Live runtime serialize calls with its IO lock.
    supports_concurrent_io = False

    def __init__(
        self,
        inner: Any,
        *,
        action_delay_s: float,
        printer: Callable[[str], None],
    ) -> None:
        self.inner = inner
        self.action_delay_s = action_delay_s
        self.action_started = threading.Event()
        self._first_action = True
        self._printer = printer

    def describe(self) -> Any:
        return self.inner.describe()

    def observe(self) -> Any:
        return self.inner.observe()

    def act(self, verb: str, args: dict) -> Any:
        if self._first_action:
            self._first_action = False
            self.action_started.set()
            self._printer(
                f"[robot] first LIBERO action '{verb}' is in progress; the operator can steer now"
            )
            time.sleep(self.action_delay_s)
        return self.inner.act(verb, args)

    def close(self) -> None:
        self.inner.close()


def _operator(
    engine: DuplexEngine,
    robot: PacedRobot,
    directive: str,
    printer: Callable[[str], None],
    finished: threading.Event,
) -> None:
    while not robot.action_started.wait(timeout=0.2):
        if finished.is_set():
            return
    # The first action is deliberately paced for 1.5s.  Let the main loop
    # consume the rest of the first plan, then issue the operator correction.
    time.sleep(0.3)
    printer(f"[operator] {directive}")
    if not engine.submit_user_text(directive):
        printer("[operator] the session is no longer accepting input")


def _positive_float(text: str) -> float:
    try:
        value = float(text)
    except ValueError as exc:
        raise argparse.ArgumentTypeError(f"expected a number, got {text!r}") from exc
    if not math.isfinite(value) or value <= 0:
        raise argparse.ArgumentTypeError("expected a finite number greater than zero")
    return value


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Run a full-duplex Live demo in the LIBERO simulator.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=(
            "examples:\n"
            "  LIBERO_ROOT=$HOME/rua-bench/LIBERO MUJOCO_GL=osmesa \\\n"
            "    $HOME/rua-bench/.venv-libero/bin/python benchmarks/libero/live_demo.py \\\n"
            "    --suite libero_object --task-id 0 --init-state 0\n"
        ),
    )
    parser.add_argument("--suite", default="libero_object", help="LIBERO suite key (default: libero_object)")
    parser.add_argument("--task-id", type=int, default=0, help="LIBERO task id (default: 0)")
    parser.add_argument("--init-state", type=int, default=0, help="fixed initial-state index (default: 0)")
    parser.add_argument("--provider", default="demo:auto", help="model provider as vendor:model (default: demo:auto)")
    parser.add_argument("--base-url", default=None, help="override the provider base URL")
    parser.add_argument("--api-key-env", default=None, help="read the provider API key from this environment variable")
    parser.add_argument("--http-timeout", type=_positive_float, default=120.0, help="provider HTTP read timeout")
    parser.add_argument("--libero-mode", choices=("source", "package"), default="source", help="LIBERO installation mode")
    parser.add_argument(
        "--libero-root",
        default=os.environ.get("LIBERO_ROOT", str(Path.home() / "rua-bench" / "LIBERO")),
        help="LIBERO source checkout (default: $LIBERO_ROOT or ~/rua-bench/LIBERO)",
    )
    parser.add_argument("--mujoco-gl", default=None, help="MuJoCo GL backend (default: prepare_libero chooses osmesa)")
    parser.add_argument("--seed", type=int, default=0, help="environment seed")
    parser.add_argument(
        "--observe-interval",
        type=_positive_float,
        default=0.5,
        help="background observation interval in seconds (default: 0.5)",
    )
    parser.add_argument("--runs-dir", default=str(BENCH_DIR / "runs"), help="directory for the run log")
    parser.add_argument("--no-render", action="store_true", help="do not render LIBERO frames")
    parser.add_argument("--gif", default=None, help="optional continuous step-captured GIF path")
    parser.add_argument("--mp4", default=None, help="optional continuous step-captured MP4 path")
    parser.add_argument(
        "--storyboard-gif",
        default=None,
        help="optional legacy turn-boundary storyboard GIF path",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    printer = TimelinePrinter()
    if args.no_render and (args.gif or args.mp4 or args.storyboard_gif):
        sys.stderr.write(
            "--gif/--mp4/--storyboard-gif need rendered frames; remove --no-render\n"
        )
        return 2

    provider = None
    env = None
    robot: PacedRobot | None = None
    recorder: RunRecorder | None = None
    frame_recorder: Any = None
    result = None
    run_dir: Path | None = None
    official_task = ""
    initial_task = ""
    task_success = False
    operator_thread: threading.Thread | None = None
    finished = threading.Event()
    started = time.monotonic()

    try:
        try:
            provider = build_provider(
                args.provider,
                base_url=args.base_url,
                api_key_env=args.api_key_env,
                timeout_s=args.http_timeout,
            )
        except Exception as exc:
            sys.stderr.write(f"provider configuration error: {exc}\n")
            return 2

        try:
            prepare_libero(Path(args.libero_root), args.mujoco_gl, args.libero_mode)
            import numpy as np
            from libero.libero import benchmark, get_libero_path
            from libero.libero.envs import OffScreenRenderEnv
        except ImportError as exc:
            sys.stderr.write(
                "Could not import LIBERO. Use the Python 3.10 environment described in "
                "benchmarks/libero/README.md (or --libero-mode package with the installed "
                f"libero-pro-benchmark environment). Original import error: {exc}\n"
            )
            return 2
        except SystemExit as exc:
            sys.stderr.write(f"{exc}\n")
            return 2

        suite_class = benchmark.get_benchmark_dict().get(args.suite.lower())
        if suite_class is None:
            available = ", ".join(sorted(benchmark.get_benchmark_dict()))
            sys.stderr.write(f"Unknown LIBERO suite {args.suite!r}; available: {available}\n")
            return 2
        suite = suite_class()
        if not 0 <= args.task_id < suite.get_num_tasks():
            sys.stderr.write(f"task id {args.task_id} is outside 0..{suite.get_num_tasks() - 1}\n")
            return 2
        task = suite.get_task(args.task_id)
        init_states = suite.get_task_init_states(args.task_id)
        if not 0 <= args.init_state < len(init_states):
            sys.stderr.write(f"init state {args.init_state} is outside 0..{len(init_states) - 1}\n")
            return 2

        from adapter import LiberoAdapter
        from bddl_goal import UnsupportedGoal, label_from_name, parse_simple_goal

        bddl_path = Path(
            os.path.join(get_libero_path("bddl_files"), task.problem_folder, task.bddl_file)
        )
        bddl_text = bddl_path.read_text(encoding="utf-8")
        official_task = str(task.language or "").strip() or bddl_path.stem

        printer("OpenSkyRUA x LIBERO - full-duplex Live demo")
        printer(f"suite: {args.suite}  task: {args.task_id}  init state: {args.init_state}  provider: {provider.name}")
        printer(f"official LIBERO task: {official_task}")

        env = OffScreenRenderEnv(
            bddl_file_name=str(bddl_path),
            use_camera_obs=False,
            camera_names=[],
            camera_heights=256,
            camera_widths=256,
            horizon=6000,
        )
        env.seed(args.seed)
        env.reset()
        env.set_init_state(init_states[args.init_state])
        initial_obs, _reward, _done, _info = env.step(np.zeros(7))

        raw_env = getattr(env, "env", env)
        try:
            goal = parse_simple_goal(bddl_text, raw_env.objects_dict.keys())
        except UnsupportedGoal as exc:
            sys.stderr.write(f"unsupported LIBERO goal profile: {exc}\n")
            return 2
        if f"{goal.zone_object}_pos" not in initial_obs:
            sys.stderr.write(f"zone object {goal.zone_object!r} has no position in LIBERO observations\n")
            return 2
        if goal.target_object not in raw_env.objects_dict:
            sys.stderr.write(f"goal target {goal.target_object!r} is not in this LIBERO environment\n")
            return 2

        # Start with an incomplete request that is safe and useful: the
        # operator will turn it into the official LIBERO instruction mid-run.
        initial_task = f"Pick up the {label_from_name(goal.target_object)}."
        printer(f"initial Live task: {initial_task}")

        if args.gif or args.mp4:
            from showcase import StepFrameRecorder

            frame_recorder = StepFrameRecorder(env)

        adapter = LiberoAdapter(
            env,
            initial_obs,
            suite_name=args.suite,
            task_id=args.task_id,
            task_name=task.name,
            language=official_task,
            zone_object=goal.zone_object,
            target_object=goal.target_object,
            init_state_id=args.init_state,
            render=not args.no_render,
            step_callback=frame_recorder.capture if frame_recorder is not None else None,
        )
        robot = PacedRobot(adapter, action_delay_s=1.5, printer=printer)
        if frame_recorder is not None:
            frame_recorder.capture()

        recorder = RunRecorder(
            task=initial_task,
            meta={
                "command": "libero-live-demo",
                "runtime": "full-duplex",
                "provider": provider.name,
                "robot": f"libero://{args.suite}/{args.task_id}",
                "libero_suite": args.suite,
                "libero_task_id": args.task_id,
                "libero_task_name": task.name,
                "libero_task_language": official_task,
                "libero_init_state": args.init_state,
                "initial_task": initial_task,
                "operator_directive": official_task,
                "observation_interval_s": args.observe_interval,
                "render": not args.no_render,
            },
            runs_dir=args.runs_dir,
        )
        run_dir = recorder.run_dir

        engine = DuplexEngine(
            provider=provider,
            robot=robot,
            config=DuplexConfig(
                task=initial_task,
                dry_run=False,
                max_turns=8,
                max_commands=60,
                max_seconds=180.0,
                observation_interval_s=args.observe_interval,
            ),
            recorder=recorder,
            printer=printer,
        )
        operator_thread = threading.Thread(
            target=_operator,
            args=(engine, robot, official_task, printer, finished),
            name="rua-lite-libero-operator",
            daemon=True,
        )
        operator_thread.start()
        result = engine.run()
        if frame_recorder is not None:
            frame_recorder.capture()
        try:
            task_success = bool(env.check_success())
        except Exception:
            task_success = bool(adapter._check_success())  # type: ignore[attr-defined]

        events = read_events(run_dir) if run_dir is not None else []
        steers = [event for event in events if event.get("event") == "steer_applied"]
        dropped = sum(int(event.get("dropped_commands") or 0) for event in steers)
        directives = sum(1 for event in events if event.get("event") == "user_input")
        live_observations = sum(
            1
            for event in events
            if event.get("event") == "observation" and event.get("reason") == "live"
        )
        print("")
        print("LIBERO Live demo summary")
        print(f"  engine status: {result.status}")
        print(f"  engine summary: {result.summary}")
        print(f"  LIBERO task_success: {task_success}")
        print(f"  operator task: {official_task}")
        print(f"  operator directives: {directives}  queued commands dropped on steering: {dropped}")
        print(f"  background observation samples: {live_observations}")
        print(f"  turns: {result.turns}  commands: {result.commands}  denied: {result.denied}  errors: {result.errors}")
        print(f"  run directory: {run_dir}")
        print(f"  elapsed: {time.monotonic() - started:.2f}s")
    finally:
        finished.set()
        if operator_thread is not None and operator_thread.is_alive():
            operator_thread.join(timeout=2.0)
        if recorder is not None:
            recorder.close()
        if provider is not None:
            close_provider = getattr(provider, "close", None)
            if callable(close_provider):
                try:
                    close_provider()
                except Exception:
                    pass
        if robot is not None:
            try:
                robot.close()
            except Exception:
                pass
        elif env is not None:
            try:
                env.close()
            except Exception:
                pass

    title = "OpenSkyRUA x LIBERO - Live steering"
    subtitle = official_task

    if args.gif or args.mp4:
        if frame_recorder is None or not frame_recorder.frames:
            sys.stderr.write("smooth capture produced no frames\n")
            return 2
        if frame_recorder.error:
            sys.stderr.write(f"warning: step frame capture stopped: {frame_recorder.error}\n")
        if args.gif:
            try:
                from showcase import _make_continuous_gif

                gif_path = Path(args.gif).expanduser()
                gif_path.parent.mkdir(parents=True, exist_ok=True)
                _make_continuous_gif(
                    frame_recorder.frames,
                    title,
                    subtitle,
                    gif_path,
                    fps=12.0,
                    width=384,
                    stride=2,
                    colors=64,
                )
                print(f"gif: {gif_path} ({len(frame_recorder.frames)} frames captured)")
            except Exception as exc:
                sys.stderr.write(f"could not write smooth GIF: {exc}\n")
                return 2
        if args.mp4:
            try:
                from showcase import _make_continuous_mp4

                mp4_path = Path(args.mp4).expanduser()
                mp4_path.parent.mkdir(parents=True, exist_ok=True)
                _make_continuous_mp4(
                    frame_recorder.frames,
                    title,
                    subtitle,
                    mp4_path,
                )
                print(f"mp4: {mp4_path} ({len(frame_recorder.frames)} frames captured)")
            except Exception as exc:
                sys.stderr.write(f"could not write smooth MP4: {exc}\n")
                return 2

    if args.storyboard_gif:
        if run_dir is None or result is None:
            sys.stderr.write("--storyboard-gif requested but the demo did not produce a run\n")
            return 2
        try:
            from showcase import _frame_plan, _make_gif

            frames = _frame_plan(run_dir)
            if not frames:
                sys.stderr.write(f"no frames were found under {run_dir}\n")
                return 2
            gif_path = Path(args.storyboard_gif).expanduser()
            gif_path.parent.mkdir(parents=True, exist_ok=True)
            _make_gif(
                frames,
                title,
                subtitle,
                gif_path,
            )
            print(f"storyboard gif: {gif_path}")
        except Exception as exc:
            sys.stderr.write(f"could not write storyboard GIF: {exc}\n")
            return 2

    return 0 if task_success else 1


if __name__ == "__main__":
    raise SystemExit(main())
