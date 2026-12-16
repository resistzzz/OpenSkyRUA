"""Command-line interface for OpenSkyRUA."""

from __future__ import annotations

import argparse
import contextlib
import math
import signal
import sys
import threading
import time
from collections.abc import Iterator
from pathlib import Path
from typing import Any

from . import __version__
from .adapters import BridgeAdapter, SimAdapter
from .commands import Command, describe_command
from .doctor import (
    FAIL,
    INFO,
    Check,
    environment_checks,
    format_checks,
    provider_checks,
    robot_checks,
)
from .duplex import DuplexConfig, DuplexEngine
from .engine import Engine, RunConfig, RunResult
from .providers import build_provider
from .providers.demo import DemoProvider
from .redact import env_secrets, redact
from .replay import format_replay, resolve_run_dir
from .safety import Verdict
from .sim import default_task, get_scene
from .telemetry import RunRecorder, find_runs_root
from .types import RuaError

_OK_STATUSES = {"done", "answered", "dry_run"}
_EPILOG = """examples:
  rualite demo
  rualite demo "Pick up the blue cube and place it in the drop zone."
  rualite run "Pick up the red cube and place it in the drop zone." --provider demo --live
  rualite live "Pick up the red cube." --provider demo --live
  rualite run "Go to the charging dock." --provider openai:YOUR-MODEL --scene corridor
  rualite doctor --provider openai:YOUR-MODEL --probe
  rualite replay runs/<run-directory>
"""


class Console:
    """Timestamped terminal printer and interactive confirmation helper."""

    def __init__(self) -> None:
        self.started = time.monotonic()

    def elapsed(self) -> float:
        return time.monotonic() - self.started

    def __call__(self, message: str) -> None:
        sys.stdout.write(f"[{self.elapsed():6.2f}s] {message}\n")
        sys.stdout.flush()

    def confirm(self, command: Command, verdict: Verdict) -> bool:
        sys.stdout.write(
            f"[{self.elapsed():6.2f}s] CONFIRMATION REQUIRED: {describe_command(command)} — {verdict.reason}\n"
        )
        sys.stdout.write("This will be sent to the robot. Type 'yes' to allow: ")
        sys.stdout.flush()
        try:
            answer = input().strip().lower()
        except EOFError:
            return False
        return answer in {"y", "yes"}


@contextlib.contextmanager
def _sigint_stop(engine: Engine) -> Iterator[None]:
    """First Ctrl+C requests a graceful stop; a second exits immediately."""
    if threading.current_thread() is not threading.main_thread() or not hasattr(signal, "SIGINT"):
        yield
        return
    count = {"n": 0}

    def handler(signum: int, frame: Any) -> None:
        count["n"] += 1
        if count["n"] == 1:
            engine.request_stop("Ctrl+C")
            try:
                sys.stderr.write("\nstop requested; press Ctrl+C again to exit immediately\n")
                sys.stderr.flush()
            except Exception:
                pass
        else:
            raise KeyboardInterrupt

    try:
        previous = signal.getsignal(signal.SIGINT)
        signal.signal(signal.SIGINT, handler)
    except (ValueError, OSError):
        yield
        return
    try:
        yield
    finally:
        try:
            signal.signal(signal.SIGINT, previous)
        except Exception:
            pass


def _positive_int(text: str) -> int:
    try:
        value = int(text)
    except ValueError as exc:
        raise argparse.ArgumentTypeError(f"expected an integer, got {text!r}") from exc
    if value < 1:
        raise argparse.ArgumentTypeError("expected a positive integer")
    return value


def _positive_float(text: str) -> float:
    try:
        value = float(text)
    except ValueError as exc:
        raise argparse.ArgumentTypeError(f"expected a number, got {text!r}") from exc
    if not math.isfinite(value) or value <= 0:
        raise argparse.ArgumentTypeError("expected a finite number greater than zero")
    return value


def _add_common_engine_options(parser: argparse.ArgumentParser, *, demo: bool = False) -> None:
    parser.add_argument("--max-turns", type=_positive_int, default=10 if demo else 20, help="maximum model turns")
    if not demo:
        parser.add_argument(
            "--max-commands", type=_positive_int, default=100, help="maximum robot commands processed in one run"
        )
        parser.add_argument("--max-tokens", type=_positive_int, default=512, help="max output tokens per model turn")
        parser.add_argument("--temperature", type=float, default=None, help="sampling temperature (provider default if omitted)")
        parser.add_argument("--vision", action="store_true", help="attach the newest camera image to the model")
    parser.add_argument("--max-seconds", type=_positive_float, default=120.0 if demo else 300.0, help="wall-clock limit for the run")
    parser.add_argument("--runs-dir", default=None, help="directory that holds run directories (default: runs/)")
    parser.add_argument("--run-dir", default=None, help="explicit run directory (must be empty)")


def _add_robot_options(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--scene",
        default="tabletop",
        help="built-in simulator scene (tabletop|corridor) or a path to a world JSON file",
    )
    parser.add_argument("--robot-cmd", default=None, help="external robot bridge command (JSONL protocol); overrides --scene")
    parser.add_argument("--no-render", action="store_true", help="do not render simulator camera frames")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="rualite",
        description="OpenSkyRUA: a small, safe, model-agnostic robot-use agent harness.",
        epilog=_EPILOG,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument(
        "--version",
        action="version",
        version=f"OpenSkyRUA {__version__} (CLI: rualite)",
    )
    sub = parser.add_subparsers(dest="command", required=True, metavar="{demo,run,live,doctor,replay,mcp}")

    # demo -----------------------------------------------------------------
    demo = sub.add_parser(
        "demo",
        help="run the offline simulated pick-and-place demo (no key, no network)",
        description="Run a scripted planner against the built-in simulator. No model key or network is needed.",
    )
    demo.add_argument("task", nargs="?", default=None, help="task text (defaults to the scene's example task)")
    demo.add_argument("--scene", default="tabletop", help="built-in simulator scene or path to a world JSON file")
    demo.add_argument("--no-render", action="store_true", help="do not render simulator camera frames")
    _add_common_engine_options(demo, demo=True)
    demo.set_defaults(func=_cmd_demo)

    # run ------------------------------------------------------------------
    run = sub.add_parser(
        "run",
        help="run one task with a model and a robot (dry-run unless --live)",
        description=(
            "Run one task. By default the built-in simulator is used and the run is a dry-run preview. "
            "Pass --live to execute commands, and --robot-cmd to use an external robot bridge."
        ),
    )
    run.add_argument("task", help="the task for the agent")
    run.add_argument("--provider", required=True, help="model provider as vendor:model (or 'demo')")
    _add_robot_options(run)
    run.add_argument("--live", action="store_true", help="actually send accepted commands to the robot")
    run.add_argument("--yes", action="store_true", help="auto-approve actions the robot marks as needing confirmation")
    _add_common_engine_options(run)
    run.add_argument("--base-url", default=None, help="override the provider base URL (include the version path)")
    run.add_argument("--api-key-env", default=None, help="read the provider API key from this environment variable")
    run.add_argument("--http-timeout", type=_positive_float, default=120.0, help="provider HTTP read timeout in seconds")
    run.add_argument("--estop-file", default=None, help="poll this path; when it exists, request a graceful stop")
    run.set_defaults(func=_cmd_run)

    # live / duplex ---------------------------------------------------------
    live = sub.add_parser(
        "live",
        aliases=["duplex"],
        help="run a full-duplex Live session (dry-run unless --live)",
        description=(
            "Run a full-duplex Live session: the robot is sampled while the model streams, commands "
            "execute through one serialized actuator worker, and new operator directives from stdin "
            "interrupt the active plan. Like 'run', nothing is actuated unless --live is passed."
        ),
    )
    live.add_argument("task", help="the initial task for the agent")
    live.add_argument("--provider", required=True, help="model provider as vendor:model (or 'demo')")
    _add_robot_options(live)
    live.add_argument("--live", action="store_true", help="actually send accepted commands to the robot")
    live.add_argument("--yes", action="store_true", help="auto-approve actions the robot marks as needing confirmation")
    _add_common_engine_options(live)
    live.add_argument(
        "--observe-interval",
        type=_positive_float,
        default=0.5,
        help="seconds between background sensor samples in the Live session (default: 0.5)",
    )
    live.add_argument(
        "--no-stdin",
        action="store_true",
        help="do not read live operator directives from stdin; if stdin is a terminal, confirmation prompts can use it instead",
    )
    live.add_argument("--base-url", default=None, help="override the provider base URL (include the version path)")
    live.add_argument("--api-key-env", default=None, help="read the provider API key from this environment variable")
    live.add_argument("--http-timeout", type=_positive_float, default=120.0, help="provider HTTP read timeout in seconds")
    live.add_argument("--estop-file", default=None, help="poll this path; when it exists, request a graceful stop")
    live.set_defaults(func=_cmd_live)

    # doctor ---------------------------------------------------------------
    doctor = sub.add_parser(
        "doctor",
        help="check Python, robot adapter and provider configuration",
        description="Check the local setup. By default it describes and observes the built-in simulator once.",
    )
    doctor.add_argument("--provider", default=None, help="provider to check as vendor:model")
    doctor.add_argument("--base-url", default=None, help="override the provider base URL")
    doctor.add_argument("--api-key-env", default=None, help="read the provider API key from this environment variable")
    doctor.add_argument("--http-timeout", type=_positive_float, default=120.0, help="provider HTTP read timeout in seconds")
    doctor.add_argument("--probe", action="store_true", help="send one tiny model request to verify connectivity")
    doctor.add_argument("--scene", default="tabletop", help="simulator scene to check")
    doctor.add_argument("--robot-cmd", default=None, help="external robot bridge command to check")
    doctor.add_argument("--no-robot", action="store_true", help="skip the robot adapter checks")
    doctor.add_argument("--no-render", action="store_true", help="do not render simulator camera frames while checking")
    doctor.set_defaults(func=_cmd_doctor)

    # replay ---------------------------------------------------------------
    replay = sub.add_parser("replay", help="print a readable replay of a run directory")
    replay.add_argument("run", nargs="?", default=None, help="run directory (default: latest run)")
    replay.add_argument("--runs-dir", default=None, help="directory that holds run directories (default: runs/)")
    replay.set_defaults(func=_cmd_replay)

    # mcp ------------------------------------------------------------------
    mcp = sub.add_parser(
        "mcp",
        help="serve robot tools to other agents over MCP stdio",
        description="Run a stdio MCP server that exposes observe/act/run-task/status/stop tools.",
    )
    mcp.add_argument("--provider", default=None, help="model provider for rua_run_task (required for that tool)")
    _add_robot_options(mcp)
    mcp.add_argument("--live", action="store_true", help="allow MCP tools to actuate the robot")
    mcp.add_argument("--yes", action="store_true", help="auto-approve actions that require confirmation")
    mcp.add_argument("--vision", action="store_true", help="attach the newest camera image to rua_run_task requests")
    mcp.add_argument("--max-turns", type=_positive_int, default=20)
    mcp.add_argument("--max-commands", type=_positive_int, default=100)
    mcp.add_argument("--max-seconds", type=_positive_float, default=300.0)
    mcp.add_argument("--max-tokens", type=_positive_int, default=512)
    mcp.add_argument("--temperature", type=float, default=None)
    mcp.add_argument("--base-url", default=None)
    mcp.add_argument("--api-key-env", default=None)
    mcp.add_argument("--http-timeout", type=_positive_float, default=120.0)
    mcp.add_argument("--runs-dir", default=None, help="directory for task runs (default: runs/)")
    mcp.set_defaults(func=_cmd_mcp)

    return parser


# -- shared execution -----------------------------------------------------
def _make_config(task: str, args: argparse.Namespace, *, dry_run: bool, demo: bool = False) -> RunConfig:
    return RunConfig(
        task=task,
        dry_run=dry_run,
        max_turns=getattr(args, "max_turns", 20),
        max_commands=getattr(args, "max_commands", 100),
        max_seconds=getattr(args, "max_seconds", 300.0),
        max_tokens=getattr(args, "max_tokens", 512),
        temperature=getattr(args, "temperature", None),
        vision=bool(getattr(args, "vision", False)),
        auto_confirm=bool(getattr(args, "yes", False)),
        estop_file=getattr(args, "estop_file", None),
    )


def _make_duplex_config(task: str, args: argparse.Namespace, *, dry_run: bool) -> DuplexConfig:
    config = _make_config(task, args, dry_run=dry_run)
    return DuplexConfig(
        task=config.task,
        dry_run=config.dry_run,
        max_turns=config.max_turns,
        max_commands=config.max_commands,
        max_seconds=config.max_seconds,
        max_problems=config.max_problems,
        max_tokens=config.max_tokens,
        temperature=config.temperature,
        vision=config.vision,
        auto_confirm=config.auto_confirm,
        estop_file=config.estop_file,
        observation_interval_s=float(getattr(args, "observe_interval", 0.5)),
    )


def _operator_input_loop(engine: DuplexEngine, finished: threading.Event) -> None:
    """Forward stdin lines to a Live session until the session ends."""
    try:
        for line in sys.stdin:
            text = line.strip()
            if not text:
                continue
            while not engine.accepts_user_input:
                if finished.is_set():
                    return
                time.sleep(0.02)
            if text.lower() in {"/stop", ":stop"}:
                engine.request_stop("/stop")
            else:
                engine.submit_user_text(text)
    except (OSError, ValueError):
        return


def _execute(
    args: argparse.Namespace,
    *,
    task: str,
    provider: Any,
    robot: Any,
    dry_run: bool,
    command_name: str,
    robot_label: str,
    console: Console,
) -> RunResult:
    config = _make_config(task, args, dry_run=dry_run)
    recorder: RunRecorder | None = None
    result: RunResult | None = None
    try:
        meta = {
            "command": command_name,
            "mode": "dry-run" if dry_run else "live",
            "provider": provider.name,
            "robot": robot_label,
            "vision": config.vision,
        }
        try:
            recorder = RunRecorder(
                task=task,
                meta=meta,
                runs_dir=getattr(args, "runs_dir", None),
                run_dir=getattr(args, "run_dir", None),
            )
        except FileExistsError as exc:
            raise RuaError(str(exc)) from exc
        confirmer = None
        if not dry_run and not config.auto_confirm and sys.stdin.isatty():
            confirmer = console.confirm
        if not dry_run and not config.auto_confirm and confirmer is None:
            sys.stderr.write(
                "note: stdin is not interactive; actions that require confirmation will be refused "
                "(pass --yes to approve them in advance)\n"
            )
            sys.stderr.flush()
        engine = Engine(
            provider=provider,
            robot=robot,
            config=config,
            recorder=recorder,
            printer=console,
            confirmer=confirmer,
        )
        with _sigint_stop(engine):
            result = engine.run()
    finally:
        if recorder is not None:
            recorder.close()
    frames_count = len(list(Path(result.run_dir, "frames").glob("*"))) if result and result.run_dir else 0
    if result is not None:
        _print_result(result, frames=frames_count, console=console)
    return result


def _execute_duplex(
    args: argparse.Namespace,
    *,
    task: str,
    provider: Any,
    robot: Any,
    dry_run: bool,
    command_name: str,
    robot_label: str,
    console: Console,
) -> RunResult:
    config = _make_duplex_config(task, args, dry_run=dry_run)
    recorder: RunRecorder | None = None
    result: RunResult | None = None
    finished = threading.Event()
    try:
        meta = {
            "command": command_name,
            "mode": "dry-run" if dry_run else "live",
            "provider": provider.name,
            "robot": robot_label,
            "vision": config.vision,
            "runtime": "full-duplex",
            "observation_interval_s": config.observation_interval_s,
        }
        try:
            recorder = RunRecorder(
                task=task,
                meta=meta,
                runs_dir=getattr(args, "runs_dir", None),
                run_dir=getattr(args, "run_dir", None),
            )
        except FileExistsError as exc:
            raise RuaError(str(exc)) from exc

        steering_from_stdin = not bool(getattr(args, "no_stdin", False))
        confirmer = None
        if not dry_run and not config.auto_confirm:
            if not steering_from_stdin and sys.stdin.isatty():
                confirmer = console.confirm
            else:
                sys.stderr.write(
                    "note: Live mode reserves stdin for operator directives; actions that require "
                    "confirmation will be refused (pass --yes to approve them in advance)\n"
                )
                sys.stderr.flush()
        engine = DuplexEngine(
            provider=provider,
            robot=robot,
            config=config,
            recorder=recorder,
            printer=console,
            confirmer=confirmer,
        )
        if steering_from_stdin:
            if sys.stdin.isatty():
                print("live input: type a new directive and press Enter; /stop or Ctrl+C stops the run")
            thread = threading.Thread(
                target=_operator_input_loop,
                args=(engine, finished),
                name="rua-lite-stdin",
                daemon=True,
            )
            thread.start()
        with _sigint_stop(engine):
            result = engine.run()
    finally:
        finished.set()
        if recorder is not None:
            recorder.close()
    frames_count = len(list(Path(result.run_dir, "frames").glob("*"))) if result and result.run_dir else 0
    if result is not None:
        _print_result(result, frames=frames_count, console=console)
    return result


def _print_result(result: RunResult, *, frames: int, console: Console) -> None:
    del console
    print()
    print(f"result: {result.status}")
    if result.summary:
        print(f"summary: {result.summary}")
    if result.error and result.error not in result.summary:
        print(f"error: {result.error}")
    print(f"turns: {result.turns}  commands: {result.commands}  refused: {result.denied}  errors: {result.errors}")
    if result.usage:
        tokens = result.usage
        if tokens.get("input_tokens") is not None or tokens.get("output_tokens") is not None:
            print(
                f"tokens: input {tokens.get('input_tokens', '-')}  output {tokens.get('output_tokens', '-')}"
            )
    print(f"mode: {result.mode}  elapsed: {result.elapsed_s:.2f}s")
    if result.run_dir:
        print(f"run: {result.run_dir}")
    if frames:
        print(f"frames: {frames} saved in {Path(result.run_dir, 'frames')}")
    if result.mode == "dry-run":
        print("note: dry run; nothing was actuated. Pass --live to send accepted commands to the robot.")
    if result.status == "max_turns":
        print("note: pass --max-turns N to allow more planning turns.")


def _exit_code(result: RunResult) -> int:
    return 0 if result.status in _OK_STATUSES else 1


def _print_banner(task: str, *, demo: bool = False) -> None:
    print(f"OpenSkyRUA {__version__}")
    if demo:
        print("offline demo: scripted planner + built-in simulator; no network, no API key")
    print(f"task: {task}")


# -- subcommands ----------------------------------------------------------
def _cmd_demo(args: argparse.Namespace) -> int:
    scene = get_scene(args.scene)
    task = args.task or default_task(args.scene, scene)
    console = Console()
    _print_banner(task, demo=True)
    provider = DemoProvider()
    robot = SimAdapter(scene, render=not args.no_render)
    try:
        result = _execute(
            args,
            task=task,
            provider=provider,
            robot=robot,
            dry_run=False,
            command_name="demo",
            robot_label=f"sim:{args.scene}",
            console=console,
        )
    finally:
        robot.close()
        provider.close()
    return _exit_code(result)


def _cmd_run(args: argparse.Namespace) -> int:
    dry_run = not args.live
    console = Console()
    provider = build_provider(
        args.provider,
        base_url=args.base_url,
        api_key_env=args.api_key_env,
        timeout_s=args.http_timeout,
    )
    robot = None
    try:
        if args.robot_cmd:
            robot = BridgeAdapter(args.robot_cmd)
            robot_label = "bridge"
        else:
            scene = get_scene(args.scene)
            robot = SimAdapter(scene, render=not args.no_render)
            robot_label = f"sim:{args.scene}"
        if not dry_run and args.robot_cmd:
            print("warning: --live sends accepted commands to the external robot bridge.")
        _print_banner(args.task)
        result = _execute(
            args,
            task=args.task,
            provider=provider,
            robot=robot,
            dry_run=dry_run,
            command_name="run",
            robot_label=robot_label,
            console=console,
        )
    finally:
        if robot is not None:
            robot.close()
        close = getattr(provider, "close", None)
        if callable(close):
            close()
    return _exit_code(result)


def _cmd_live(args: argparse.Namespace) -> int:
    dry_run = not args.live
    console = Console()
    provider = build_provider(
        args.provider,
        base_url=args.base_url,
        api_key_env=args.api_key_env,
        timeout_s=args.http_timeout,
    )
    robot = None
    try:
        if args.robot_cmd:
            robot = BridgeAdapter(args.robot_cmd)
            robot_label = "bridge"
        else:
            scene = get_scene(args.scene)
            robot = SimAdapter(scene, render=not args.no_render)
            robot_label = f"sim:{args.scene}"
        if not dry_run and args.robot_cmd:
            print("warning: --live sends accepted commands to the external robot bridge.")
        _print_banner(args.task)
        result = _execute_duplex(
            args,
            task=args.task,
            provider=provider,
            robot=robot,
            dry_run=dry_run,
            command_name="live",
            robot_label=robot_label,
            console=console,
        )
    finally:
        if robot is not None:
            robot.close()
        close = getattr(provider, "close", None)
        if callable(close):
            close()
    return _exit_code(result)


def _cmd_doctor(args: argparse.Namespace) -> int:
    checks: list[Check] = environment_checks()
    if not args.no_robot:
        robot = None
        try:
            if args.robot_cmd:
                robot = BridgeAdapter(args.robot_cmd)
            else:
                robot = SimAdapter(get_scene(args.scene), render=not args.no_render)
        except Exception as exc:
            checks.append(
                Check(
                    "Robot",
                    "start",
                    FAIL,
                    redact(str(exc) or type(exc).__name__),
                    "Check that the bridge command exists and starts; for the simulator check --scene.",
                )
            )
        if robot is not None:
            try:
                robot_checks_list, _spec = robot_checks(robot)
                checks.extend(robot_checks_list)
            finally:
                try:
                    robot.close()
                except Exception:
                    pass
    if args.provider:
        checks.extend(
            provider_checks(
                args.provider,
                base_url=args.base_url,
                api_key_env=args.api_key_env,
                probe=args.probe,
                timeout_s=args.http_timeout,
            )
        )
    else:
        checks.append(
            Check("Provider", "config", INFO, "not checked; pass --provider vendor:model to check a model setup")
        )
    print(f"OpenSkyRUA {__version__} doctor")
    print("")
    print(format_checks(checks))
    failures = sum(1 for check in checks if check.status == FAIL)
    print("")
    if failures:
        print(f"result: {failures} check(s) failed")
        return 1
    print("result: all required checks passed")
    return 0


def _cmd_replay(args: argparse.Namespace) -> int:
    root = Path(args.runs_dir).expanduser() if args.runs_dir else find_runs_root()
    run_dir = resolve_run_dir(args.run, root)
    print(format_replay(run_dir))
    return 0


def _cmd_mcp(args: argparse.Namespace) -> int:
    from .mcp.server import serve

    return serve(args)


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if callable(reconfigure):
            try:
                reconfigure(errors="replace")
            except Exception:
                pass
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return int(args.func(args))
    except KeyboardInterrupt:
        sys.stderr.write("\nInterrupted.\n")
        return 130
    except RuaError as exc:
        sys.stderr.write(f"error: {redact(str(exc), env_secrets())}\n")
        return 1
    except OSError as exc:
        sys.stderr.write(f"error: {redact(str(exc), env_secrets())}\n")
        return 1


__all__ = ["Console", "build_parser", "main"]


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
