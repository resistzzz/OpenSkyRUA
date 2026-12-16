#!/usr/bin/env python3
"""Run selected LIBERO tasks through OpenSkyRUA.

This is an optional benchmark integration, not part of the core package.  It
needs a Linux (or WSL) environment with LIBERO's MuJoCo/robosuite dependencies
and a LIBERO source checkout; see ``benchmarks/libero/README.md``.

The runner is deliberately provider-agnostic.  DeepSeek-V4.1-Flash is the
default example (``--provider deepseek:deepseek-flash``); any provider in
``rua_lite.providers`` can be selected with ``--provider``, ``--base-url`` and
``--api-key-env``.  API keys are read from environment variables only.  A
LIBERO source checkout is used by default; ``--libero-mode package`` selects
an installed ``libero-pro-benchmark`` distribution instead, and
``--instruction-source bddl`` reads the task sentence from the BDDL scene.

The demo skill layer exposes a planar hover/grasp/release abstraction; these
runs validate the harness and model planning on real LIBERO simulator episodes,
not low-level visuomotor control or a benchmark leaderboard.
"""

from __future__ import annotations

import argparse
import json
import math
import os
import platform
import sys
import time
import warnings
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

BENCH_DIR = Path(__file__).resolve().parent
REPO_ROOT = BENCH_DIR.parents[1]
SRC_DIR = REPO_ROOT / "src"
for _path in (str(SRC_DIR), str(BENCH_DIR)):
    if _path not in sys.path:
        sys.path.insert(0, _path)

from rua_lite.duplex import DuplexConfig, DuplexEngine  # noqa: E402
from rua_lite.engine import Engine, RunConfig  # noqa: E402
from rua_lite.providers import build_provider  # noqa: E402
from rua_lite.telemetry import RunRecorder  # noqa: E402
from rua_lite.types import ProviderError, RuaError  # noqa: E402

DEFAULT_PROVIDER = "deepseek:deepseek-flash"
DEFAULT_TASKS = "0"
DEFAULT_RUNS_DIR = BENCH_DIR / "runs"


# -- LIBERO environment setup ------------------------------------------------
def prepare_libero(libero_root: Path, mujoco_gl: str | None, mode: str = "source") -> None:
    """Prepare either a LIBERO source checkout or an installed LIBERO package.

    Source mode supports the original LIBERO checkout (and its namespace-style
    layout). Package mode is for ``libero-pro-benchmark`` or another installed
    distribution that provides ``libero.libero`` and its bundled resources.
    """
    if mode == "package":
        # Installed packages manage their own resource paths. Do not point
        # LIBERO at the source checkout or overwrite a caller-provided config.
        if mujoco_gl:
            os.environ["MUJOCO_GL"] = mujoco_gl
        else:
            os.environ.setdefault("MUJOCO_GL", "osmesa")
        return

    repo = libero_root.expanduser().resolve()
    package_root = repo / "libero" / "libero"
    if not package_root.is_dir():
        raise SystemExit(
            f"LIBERO checkout not found at {repo}. Clone "
            "https://github.com/Lifelong-Robot-Learning/LIBERO and pass --libero-root "
            "or set LIBERO_ROOT; alternatively use --libero-mode package with an installed "
            "libero-pro-benchmark distribution."
        )
    if str(repo) not in sys.path:
        sys.path.insert(0, str(repo))
    config_dir = Path(os.environ.get("LIBERO_CONFIG_PATH", str(Path.home() / ".rua-lite" / "libero-config")))
    config_dir.mkdir(parents=True, exist_ok=True)
    datasets_dir = config_dir / "datasets"
    datasets_dir.mkdir(exist_ok=True)
    try:
        import yaml
    except ImportError as exc:  # pragma: no cover - environment setup error
        raise SystemExit("PyYAML is required by LIBERO but is not installed in this Python environment") from exc
    config = {
        "benchmark_root": str(package_root),
        "bddl_files": str(package_root / "bddl_files"),
        "init_states": str(package_root / "init_files"),
        "datasets": str(datasets_dir),
        "assets": str(package_root / "assets"),
    }
    (config_dir / "config.yaml").write_text(yaml.safe_dump(config), encoding="utf-8")
    os.environ["LIBERO_CONFIG_PATH"] = str(config_dir)
    if mujoco_gl:
        os.environ["MUJOCO_GL"] = mujoco_gl
    else:
        os.environ.setdefault("MUJOCO_GL", "osmesa")


def _parse_selection(value: str, count: int | None, label: str) -> list[int]:
    """Parse ``0,1,2-4`` (and ``all`` when a count is known) into unique ids."""
    if value.strip().lower() == "all":
        if count is None:
            raise SystemExit(f"{label} 'all' is not supported for this option; use explicit ids")
        return list(range(count))
    ids: list[int] = []
    for part in value.split(","):
        part = part.strip()
        if not part:
            continue
        try:
            if "-" in part:
                start_text, end_text = part.split("-", 1)
                start, end = int(start_text), int(end_text)
                if start > end:
                    raise ValueError("range start is greater than end")
                numbers = range(start, end + 1)
            else:
                numbers = range(int(part), int(part) + 1)
        except ValueError as exc:
            raise SystemExit(f"{label} {part!r} is not an integer or integer range") from exc
        for number in numbers:
            if number < 0:
                raise SystemExit(f"{label} {number} must be non-negative")
            if count is not None and not 0 <= number < count:
                raise SystemExit(f"{label} {number} is out of range 0..{count - 1}")
            if number not in ids:
                ids.append(number)
    if not ids:
        raise SystemExit(f"no {label}s were selected")
    return ids


def parse_task_ids(value: str, count: int) -> list[int]:
    return _parse_selection(value, count, "task id")


def _positive_float(value: str) -> float:
    try:
        number = float(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError(f"expected a number, got {value!r}") from exc
    if not math.isfinite(number) or number <= 0:
        raise argparse.ArgumentTypeError("expected a finite number greater than zero")
    return number


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Run selected LIBERO tasks through OpenSkyRUA (optional benchmark integration).",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=(
            "examples:\n"
            "  python benchmarks/libero/run.py --suite libero_object --tasks all --init-state 0-2 \\\n"
            "      --provider deepseek:deepseek-flash --report benchmarks/libero/results/deepseek.json\n"
            "  python benchmarks/libero/run.py --list-tasks --suite libero_object\n"
            "  python benchmarks/libero/run.py --suite libero_object --tasks 0 --provider openai:YOUR_MODEL\n"
        ),
    )
    parser.add_argument("--suite", default="libero_object", help="LIBERO suite key (e.g. libero_object, libero_spatial)")
    parser.add_argument("--tasks", default=DEFAULT_TASKS, help="comma-separated task ids, ranges, or 'all' (default: 0)")
    parser.add_argument(
        "--init-state",
        "--init-states",
        dest="init_state",
        default="0",
        help="fixed initial-state index/indices from the task's init file, e.g. 0 or 0,1,2 or 0-2 (default: 0)",
    )
    parser.add_argument("--env-seed", type=int, default=0, help="seed passed to env.seed before applying the init state")
    parser.add_argument("--list-tasks", action="store_true", help="print the suite's task ids/languages and exit")
    parser.add_argument("--libero-root", default=os.environ.get("LIBERO_ROOT", str(Path.home() / "rua-bench" / "LIBERO")))
    parser.add_argument(
        "--libero-mode",
        choices=["source", "package"],
        default="source",
        help="use a LIBERO source checkout (default) or an installed libero-pro-benchmark package",
    )
    parser.add_argument(
        "--instruction-source",
        choices=["task", "bddl"],
        default="task",
        help=(
            "use the benchmark metadata task.language (default) or the BDDL (:language ...) "
            "text; select bddl for LIBERO-PRO language/task perturbation suites"
        ),
    )
    parser.add_argument("--mujoco-gl", default=None, choices=["osmesa", "egl"], help="rendering backend (default: osmesa)")
    parser.add_argument("--provider", default=DEFAULT_PROVIDER, help="model provider as vendor:model")
    parser.add_argument("--base-url", default=None, help="override provider base URL")
    parser.add_argument("--api-key-env", default=None, help="read the provider API key from this environment variable")
    parser.add_argument("--http-timeout", type=float, default=120.0, help="provider HTTP read timeout in seconds")
    parser.add_argument(
        "--runtime",
        choices=["engine", "live"],
        default="engine",
        help="use the synchronous turn-based Engine (default) or the full-duplex Live runtime",
    )
    parser.add_argument(
        "--observe-interval",
        type=_positive_float,
        default=0.5,
        help="background observation interval in seconds for --runtime live (default: 0.5)",
    )
    parser.add_argument("--max-turns", type=int, default=8, help="maximum planning turns per task")
    parser.add_argument("--max-commands", type=int, default=30, help="maximum high-level robot commands per task")
    parser.add_argument("--max-seconds", type=float, default=300.0, help="wall-clock limit per task")
    parser.add_argument("--max-tokens", type=int, default=2048, help="maximum output tokens per model turn")
    parser.add_argument("--temperature", type=float, default=0.0, help="sampling temperature sent to the provider")
    parser.add_argument("--vision", action="store_true", help="attach the agentview image to the model")
    parser.add_argument("--no-render", action="store_true", help="do not render agentview frames")
    parser.add_argument("--runs-dir", default=str(DEFAULT_RUNS_DIR), help="directory for OpenSkyRUA run logs")
    parser.add_argument("--no-run-log", action="store_true", help="do not create run logs")
    parser.add_argument("--report", default=None, help="write a JSON report with per-case results here")
    parser.add_argument(
        "--no-markdown-report",
        action="store_true",
        help="do not write the human-readable sidecar next to --report",
    )
    return parser


# -- per-task execution ------------------------------------------------------
def _printer(task_id: int, init_state_id: int, started: float):
    def printer(message: str) -> None:
        print(
            f"    [task {task_id} state {init_state_id} {time.monotonic() - started:6.2f}s] {message}",
            flush=True,
        )

    return printer


def _display_run_dir(value: str | None) -> str | None:
    """Keep committed reports free of machine-specific absolute paths."""
    if not value:
        return None
    path = Path(value)
    try:
        return path.resolve().relative_to(REPO_ROOT.resolve()).as_posix()
    except ValueError:
        return path.name


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    warnings.filterwarnings("ignore", category=FutureWarning)
    warnings.filterwarnings("ignore", category=UserWarning)

    # Imported only after the checkout path/config has been prepared.
    prepare_libero(Path(args.libero_root), args.mujoco_gl, args.libero_mode)
    try:
        import numpy as np
        from libero.libero import benchmark, get_libero_path
        from libero.libero.envs import OffScreenRenderEnv
    except ImportError as exc:
        sys.stderr.write(
            "Could not import LIBERO. Use a Python 3.10 environment with LIBERO's simulator dependencies "
            "installed (see benchmarks/libero/README.md); for installed-package mode pass "
            f"--libero-mode package. Original import error: {exc}\n"
        )
        return 2

    suite_class = benchmark.get_benchmark_dict().get(args.suite.lower())
    if suite_class is None:
        sys.stderr.write(
            f"Unknown LIBERO suite {args.suite!r}; available: "
            + ", ".join(sorted(benchmark.get_benchmark_dict()))
            + "\n"
        )
        return 2
    suite = suite_class()
    if args.list_tasks:
        for index in range(suite.get_num_tasks()):
            task = suite.get_task(index)
            print(f"{index:3d}  {task.language}")
        return 0

    task_ids = parse_task_ids(args.tasks, suite.get_num_tasks())
    init_state_ids = _parse_selection(args.init_state, None, "init state")
    try:
        provider_probe = build_provider(
            args.provider,
            base_url=args.base_url,
            api_key_env=args.api_key_env,
            timeout_s=args.http_timeout,
        )
        provider_probe.close()
    except Exception as exc:
        sys.stderr.write(f"provider configuration error: {exc}\n")
        return 2

    from adapter import LiberoAdapter
    from bddl_goal import UnsupportedGoal, bddl_language, parse_simple_goal
    from metrics import aggregate_results, collect_timings, collect_trace, render_markdown

    header = [
        "OpenSkyRUA x LIBERO demo runner",
        f"suite: {args.suite}  task ids: {task_ids}  init states: {init_state_ids}  "
        f"cases: {len(task_ids) * len(init_state_ids)}",
        f"provider: {args.provider}  vision: {args.vision}  render: {not args.no_render}",
        f"runtime: {args.runtime}"
        + (
            f" (background observation every {args.observe_interval:g}s)"
            if args.runtime == "live"
            else ""
        ),
        f"libero mode: {args.libero_mode}  instruction source: {args.instruction_source}  "
        f"source root: {Path(args.libero_root).expanduser().resolve()}",
    ]
    print("\n".join(header))
    print("")

    def run_case(task_id: int, task: Any, init_state_id: int) -> dict[str, Any]:
        started = time.monotonic()
        bddl_path = Path(
            os.path.join(get_libero_path("bddl_files"), task.problem_folder, task.bddl_file)
        )
        bddl_text = ""
        try:
            bddl_text = bddl_path.read_text(encoding="utf-8")
        except OSError:
            pass
        instruction = task.language
        if args.instruction_source == "bddl":
            instruction = bddl_language(bddl_text) or task.language
        print(f"=== LIBERO task {task_id} state {init_state_id}: {instruction} ===", flush=True)
        record: dict[str, Any] = {
            "suite": args.suite,
            "task_id": task_id,
            "task_name": task.name,
            "language": instruction,
            "instruction_source": args.instruction_source,
            "init_state": init_state_id,
            "env_seed": args.env_seed,
            "success": False,
            "status": "setup_error",
            "provider": args.provider,
            "runtime": args.runtime,
            "observe_interval_s": args.observe_interval if args.runtime == "live" else None,
            "error": None,
            "setup_s": None,
        }
        env = None
        logger: RunRecorder | None = None
        robot: LiberoAdapter | None = None
        provider = None
        try:
            init_states = suite.get_task_init_states(task_id)
            if not (0 <= init_state_id < len(init_states)):
                raise RuaError(f"init state {init_state_id} is outside 0..{len(init_states) - 1}")
            env = OffScreenRenderEnv(
                bddl_file_name=str(bddl_path),
                use_camera_obs=False,
                camera_names=[],
                camera_heights=256,
                camera_widths=256,
                horizon=6000,
            )
            env.seed(args.env_seed)
            env.reset()
            env.set_init_state(init_states[init_state_id])
            initial_obs, _reward, _done, _info = env.step(np.zeros(7))
            raw_env = getattr(env, "env", env)
            goal = parse_simple_goal(bddl_text, raw_env.objects_dict.keys())
            if f"{goal.zone_object}_pos" not in initial_obs:
                raise RuaError(f"zone object {goal.zone_object!r} has no position in LIBERO observations")
            if goal.target_object not in raw_env.objects_dict:
                raise RuaError(f"goal target {goal.target_object!r} is not in this LIBERO environment")
            record["goal"] = goal.description
            record["target_object"] = goal.target_object
            record["zone_object"] = goal.zone_object
            robot = LiberoAdapter(
                env,
                initial_obs,
                suite_name=args.suite,
                task_id=task_id,
                task_name=task.name,
                language=instruction,
                zone_object=goal.zone_object,
                target_object=goal.target_object,
                init_state_id=init_state_id,
                render=not args.no_render,
            )
            meta = {
                "llm_provider": args.provider,
                "task_type": "libero_demo",
                "runtime": args.runtime,
                "libero_suite": args.suite,
                "libero_task_id": task_id,
                "libero_task_name": task.name,
                "libero_init_state": init_state_id,
                "vision": args.vision,
            }
            if args.runtime == "live":
                meta["observation_interval_s"] = args.observe_interval
            if not args.no_run_log:
                logger = RunRecorder(
                    task=instruction,
                    meta=meta,
                    runs_dir=args.runs_dir,
                )
            provider = build_provider(
                args.provider,
                base_url=args.base_url,
                api_key_env=args.api_key_env,
                timeout_s=args.http_timeout,
            )
            if args.runtime == "live":
                config = DuplexConfig(
                    task=instruction,
                    dry_run=False,
                    max_turns=args.max_turns,
                    max_commands=args.max_commands,
                    max_seconds=args.max_seconds,
                    max_tokens=args.max_tokens,
                    temperature=args.temperature,
                    vision=args.vision,
                    auto_confirm=False,
                    observation_interval_s=args.observe_interval,
                )
                engine = DuplexEngine(
                    provider=provider,
                    robot=robot,
                    config=config,
                    recorder=logger,
                    printer=_printer(task_id, init_state_id, started),
                )
            else:
                config = RunConfig(
                    task=instruction,
                    dry_run=False,
                    max_turns=args.max_turns,
                    max_commands=args.max_commands,
                    max_seconds=args.max_seconds,
                    max_tokens=args.max_tokens,
                    temperature=args.temperature,
                    vision=args.vision,
                    auto_confirm=False,
                )
                engine = Engine(
                    provider=provider,
                    robot=robot,
                    config=config,
                    recorder=logger,
                    printer=_printer(task_id, init_state_id, started),
                )
            record["setup_s"] = round(time.monotonic() - started, 3)
            result = engine.run()
            try:
                success = bool(env.check_success())
            except Exception:
                success = bool(robot._check_success())  # type: ignore[attr-defined]
            record.update(
                {
                    "success": success,
                    "status": result.status,
                    "summary": result.summary,
                    "error": result.error,
                    "turns": result.turns,
                    "commands": result.commands,
                    "denied": result.denied,
                    "errors": result.errors,
                    "elapsed_s": result.elapsed_s,
                    "usage": result.usage,
                    "provider_name": result.provider,
                    "run_dir": _display_run_dir(result.run_dir),
                    "env_steps": robot.env_steps,
                    "holding": robot.holding,
                    "trace": collect_trace(result.run_dir),
                    "timings": collect_timings(result.run_dir, result.elapsed_s),
                    "final_observation": result.final_observation,
                }
            )
        except UnsupportedGoal as exc:
            record.update({"status": "unsupported_goal", "error": str(exc)})
            print(f"    skipped: unsupported goal profile: {exc}")
        except (RuaError, ProviderError) as exc:
            record.update({"error": str(exc)})
            print(f"    setup/transport error: {exc}")
        except Exception as exc:  # keep going to the next case after an unexpected failure
            record.update({"error": f"{type(exc).__name__}: {exc}"})
            print(f"    unexpected error: {type(exc).__name__}: {exc}")
        finally:
            if logger is not None:
                try:
                    logger.close()
                except Exception:
                    pass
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
            if record.get("setup_s") is None:
                record["setup_s"] = round(time.monotonic() - started, 3)
            record["elapsed_s"] = record.get("elapsed_s") or round(time.monotonic() - started, 3)
        return record

    results: list[dict[str, Any]] = []
    started_all = time.monotonic()
    for task_id in task_ids:
        task = suite.get_task(task_id)
        for init_state_id in init_state_ids:
            record = run_case(task_id, task, init_state_id)
            results.append(record)
            print(
                f"    result: success={str(bool(record.get('success'))).lower()} "
                f"status={record.get('status')} turns={record.get('turns', '-')} "
                f"commands={record.get('commands', '-')} env_steps={record.get('env_steps', '-')}",
                flush=True,
            )
            print("", flush=True)

    metrics = aggregate_results(results)
    successes = metrics["successes"]
    report = {
        "schema": "rua-lite.libero-demo-report.v2",
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "suite": args.suite,
        "task_ids": task_ids,
        "init_states": init_state_ids,
        "env_seed": args.env_seed,
        "provider": args.provider,
        "runtime": args.runtime,
        "observe_interval_s": args.observe_interval if args.runtime == "live" else None,
        "model_override": args.base_url,
        "libero_mode": args.libero_mode,
        "instruction_source": args.instruction_source,
        "vision": args.vision,
        "max_turns": args.max_turns,
        "max_commands": args.max_commands,
        "max_seconds": args.max_seconds,
        "max_tokens": args.max_tokens,
        "temperature": args.temperature,
        "platform": platform.platform(),
        "python": platform.python_version(),
        "results": results,
        "metrics": metrics,
        "summary": {
            "cases": len(results),
            "tasks": metrics["tasks"],
            "successes": successes,
            "success_rate": metrics["success_rate"],
            "success_rate_ci95": metrics["success_rate_ci95"],
        },
        "wall_clock_s": round(time.monotonic() - started_all, 2),
    }
    print(
        f"Summary: {successes}/{len(results)} cases achieved LIBERO task_success; "
        f"engine statuses: {metrics['engine_status_counts']}",
        flush=True,
    )
    if args.report:
        report_path = Path(args.report).expanduser()
        report_path.parent.mkdir(parents=True, exist_ok=True)
        report_path.write_text(
            json.dumps(report, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
            newline="\n",
        )
        print(f"report: {report_path}", flush=True)
        if not args.no_markdown_report:
            markdown_path = report_path.with_suffix(".md")
            markdown_path.write_text(render_markdown(report), encoding="utf-8", newline="\n")
            print(f"report (markdown): {markdown_path}", flush=True)
    return 0 if results and successes == len(results) else 1


if __name__ == "__main__":
    raise SystemExit(main())
