#!/usr/bin/env python3
"""Compare two OpenSkyRUA LIBERO runner reports on the same cases.

The primary use is an A/B comparison between ``--runtime engine`` and
``--runtime live``.  It reads the JSON reports produced by ``run.py``, checks
that both sides cover the same provider and (suite, task, initial-state) cases,
and writes a Markdown table plus a paired timing analysis.

This utility does not run LIBERO and has no third-party dependencies.

Example:
    python benchmarks/libero/compare_runtimes.py \
      --engine benchmarks/libero/results/live-vs-engine/object-30cases-demo-engine.json \
      --live benchmarks/libero/results/live-vs-engine/object-30cases-demo-live.json \
      --out benchmarks/libero/results/live-vs-engine/comparison.md
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

BENCH_DIR = Path(__file__).resolve().parent
if str(BENCH_DIR) not in sys.path:
    sys.path.insert(0, str(BENCH_DIR))

from metrics import aggregate_results, percentile, wilson_interval  # noqa: E402


def _number(value: Any, digits: int = 3) -> str:
    if value is None:
        return "-"
    return f"{float(value):.{digits}f}"


def _percent(value: Any) -> str:
    if value is None:
        return "-"
    return f"{float(value) * 100:.1f}%"


def _signed(value: Any, digits: int = 3) -> str:
    if value is None:
        return "-"
    return f"{float(value):+.{digits}f}"


def _difference(live: Any, engine: Any) -> float | None:
    if live is None or engine is None:
        return None
    return float(live) - float(engine)


def _mean(values: list[float]) -> float | None:
    return sum(values) / len(values) if values else None


def _case_key(record: dict[str, Any]) -> tuple[Any, Any, Any]:
    return (record.get("suite"), record.get("task_id"), record.get("init_state"))


def _case_numbers(
    results: list[dict[str, Any]], key: str
) -> list[float]:
    values: list[float] = []
    for record in results:
        value = record.get(key)
        if isinstance(value, (int, float)):
            values.append(float(value))
    return values


def _time_summary(results: list[dict[str, Any]]) -> dict[str, float | None]:
    elapsed = _case_numbers(results, "elapsed_s")
    setup = _case_numbers(results, "setup_s")
    total = [
        float(record["elapsed_s"]) + float(record.get("setup_s") or 0.0)
        for record in results
        if isinstance(record.get("elapsed_s"), (int, float))
    ]
    return {
        "mean": _mean(elapsed),
        "median": percentile(elapsed, 50),
        "p90": percentile(elapsed, 90),
        "total": sum(elapsed) if elapsed else None,
        "setup_mean": _mean(setup),
        "total_per_case_mean": _mean(total),
    }


def _paired_time(
    engine_results: dict[tuple[Any, Any, Any], dict[str, Any]],
    live_results: dict[tuple[Any, Any, Any], dict[str, Any]],
    keys: list[tuple[Any, Any, Any]],
) -> dict[str, Any]:
    deltas: list[float] = []
    engine_times: list[float] = []
    live_times: list[float] = []
    for key in keys:
        engine_value = engine_results[key].get("elapsed_s")
        live_value = live_results[key].get("elapsed_s")
        if not isinstance(engine_value, (int, float)) or not isinstance(live_value, (int, float)):
            continue
        engine_times.append(float(engine_value))
        live_times.append(float(live_value))
        deltas.append(float(live_value) - float(engine_value))
    return {
        "n": len(deltas),
        "mean": _mean(deltas),
        "median": percentile(deltas, 50),
        "min": min(deltas) if deltas else None,
        "max": max(deltas) if deltas else None,
        "live_faster": sum(1 for value in deltas if value < 0),
        "live_slower": sum(1 for value in deltas if value > 0),
        "engine_mean": _mean(engine_times),
        "live_mean": _mean(live_times),
    }


def _protocol_mismatch(engine_report: dict[str, Any], live_report: dict[str, Any]) -> list[str]:
    checks = [
        "suite",
        "task_ids",
        "init_states",
        "env_seed",
        "provider",
        "max_turns",
        "max_commands",
        "max_seconds",
        "max_tokens",
        "temperature",
        "vision",
        "libero_mode",
        "instruction_source",
    ]
    mismatch: list[str] = []
    for key in checks:
        if engine_report.get(key) != live_report.get(key):
            mismatch.append(
                f"{key}: engine={engine_report.get(key)!r}, live={live_report.get(key)!r}"
            )
    return mismatch


def compare_reports(engine_report: dict[str, Any], live_report: dict[str, Any]) -> str:
    """Return a Markdown comparison of two report dicts."""
    engine_results = engine_report.get("results") or []
    live_results = live_report.get("results") or []
    if not engine_results or not live_results:
        raise ValueError("both reports must contain at least one result")

    engine_by_case = {_case_key(record): record for record in engine_results}
    live_by_case = {_case_key(record): record for record in live_results}
    if len(engine_by_case) != len(engine_results) or len(live_by_case) != len(live_results):
        raise ValueError("a report contains duplicate (suite, task, init state) cases")
    if set(engine_by_case) != set(live_by_case):
        only_engine = sorted(set(engine_by_case) - set(live_by_case))
        only_live = sorted(set(live_by_case) - set(engine_by_case))
        raise ValueError(
            f"case sets differ: only in engine={only_engine!r}, only in live={only_live!r}"
        )
    mismatches = _protocol_mismatch(engine_report, live_report)
    if mismatches:
        raise ValueError("reports use different protocols: " + "; ".join(mismatches))

    case_keys = sorted(engine_by_case, key=lambda key: (str(key[0]), key[1] or 0, key[2] or 0))
    engine = [engine_by_case[key] for key in case_keys]
    live = [live_by_case[key] for key in case_keys]
    engine_metrics = aggregate_results(engine)
    live_metrics = aggregate_results(live)

    outcome_counts = {
        "both_success": 0,
        "engine_only": 0,
        "live_only": 0,
        "both_failure": 0,
    }
    for engine_case, live_case in zip(engine, live, strict=True):
        engine_ok = engine_case.get("success") is True
        live_ok = live_case.get("success") is True
        if engine_ok and live_ok:
            outcome_counts["both_success"] += 1
        elif engine_ok:
            outcome_counts["engine_only"] += 1
        elif live_ok:
            outcome_counts["live_only"] += 1
        else:
            outcome_counts["both_failure"] += 1

    engine_time = _time_summary(engine)
    live_time = _time_summary(live)
    paired = _paired_time(engine_by_case, live_by_case, case_keys)

    engine_success = int(engine_metrics.get("successes", 0))
    live_success = int(live_metrics.get("successes", 0))
    cases = len(case_keys)
    engine_ci = wilson_interval(engine_success, cases)
    live_ci = wilson_interval(live_success, cases)
    provider = engine_report.get("provider", "-")
    engine_runtime = engine_report.get("runtime") or "engine"
    live_runtime = live_report.get("runtime") or "live"
    interval = live_report.get("observe_interval_s")
    interval_text = f"{_number(interval, 2)}s" if interval is not None else "-"

    lines: list[str] = [
        "# LIBERO runtime comparison",
        "",
        f"- Provider: `{provider}`",
        f"- Runtime A: `{engine_runtime}`",
        f"- Runtime B: `{live_runtime}`",
        f"- Cases: {cases} (matched)",
        f"- Background observation interval (Live): {interval_text}",
        f"- Budgets: max_turns={engine_report.get('max_turns', '-')}, "
        f"max_commands={engine_report.get('max_commands', '-')}, "
        f"max_seconds={engine_report.get('max_seconds', '-')}, "
        f"max_tokens={engine_report.get('max_tokens', '-')}",
        "",
        "No operator directives were injected in either run. This compares task "
        "success, execution time, and runtime overhead without mid-run steering.",
    ]
    if str(provider) == "demo:auto":
        lines.extend(
            [
                "",
                "`demo:auto` is the offline scripted control, not an LLM. These results "
                "measure runtime behavior and overhead, not model-quality differences.",
            ]
        )

    lines.extend(
        [
            "",
            "## Success and reliability",
            "",
            "| Metric | Engine | Live | Live - Engine |",
            "|---|---:|---:|---:|",
            f"| LIBERO task success | {engine_success}/{cases} ({_percent(engine_metrics.get('success_rate'))}; "
            f"95% CI {_percent(engine_ci[0])}-{_percent(engine_ci[1])}) "
            f"| {live_success}/{cases} ({_percent(live_metrics.get('success_rate'))}; "
            f"95% CI {_percent(live_ci[0])}-{_percent(live_ci[1])}) "
            f"| {live_success - engine_success:+d} cases |",
            f"| Engine ended done | {engine_metrics.get('engine_status_counts', {}).get('done', 0)}/{cases} "
            f"| {live_metrics.get('engine_status_counts', {}).get('done', 0)}/{cases} | - |",
            f"| Infrastructure errors | {engine_metrics.get('infrastructure_error_cases', 0)} "
            f"| {live_metrics.get('infrastructure_error_cases', 0)} | - |",
            f"| Safety-gate checks | {engine_metrics.get('reliability', {}).get('gate_checks', 0)} "
            f"| {live_metrics.get('reliability', {}).get('gate_checks', 0)} | - |",
            f"| Safety-gate denials | {engine_metrics.get('reliability', {}).get('denied_commands', 0)} "
            f"| {live_metrics.get('reliability', {}).get('denied_commands', 0)} | - |",
            "",
            f"Paired outcomes: **{outcome_counts['both_success']} both success**, "
            f"{outcome_counts['engine_only']} engine-only, "
            f"{outcome_counts['live_only']} live-only, "
            f"{outcome_counts['both_failure']} both failure.",
            "",
            "## Timing",
            "",
            "Engine time is the `RunResult.elapsed_s` of each case. Setup time is "
            "the runner's environment/adapter construction before the engine starts. "
            "Per-case total = setup + engine time. Runner wall time covers the "
            "complete invocation, including LIBERO setup and reporting.",
            "",
            "| Metric | Engine | Live | Difference |",
            "|---|---:|---:|---:|",
            f"| Mean engine time / case (s) | {_number(engine_time['mean'])} | {_number(live_time['mean'])} "
            f"| {_signed(_difference(live_time['mean'], engine_time['mean']))} |",
            f"| Median engine time / case (s) | {_number(engine_time['median'])} | {_number(live_time['median'])} "
            f"| {_signed(_difference(live_time['median'], engine_time['median']))} |",
            f"| P90 engine time / case (s) | {_number(engine_time['p90'])} | {_number(live_time['p90'])} "
            f"| {_signed(_difference(live_time['p90'], engine_time['p90']))} |",
            f"| Total engine time (s) | {_number(engine_time['total'])} | {_number(live_time['total'])} "
            f"| {_signed(_difference(live_time['total'], engine_time['total']))} |",
            f"| Mean setup time / case (s) | {_number(engine_time['setup_mean'])} | {_number(live_time['setup_mean'])} "
            f"| {_signed(_difference(live_time['setup_mean'], engine_time['setup_mean']))} |",
            f"| Mean setup + engine / case (s) | {_number(engine_time['total_per_case_mean'])} "
            f"| {_number(live_time['total_per_case_mean'])} "
            f"| {_signed(_difference(live_time['total_per_case_mean'], engine_time['total_per_case_mean']))} |",
            f"| Runner wall time (s) | {_number(engine_report.get('wall_clock_s'), 2)} "
            f"| {_number(live_report.get('wall_clock_s'), 2)} "
            f"| {_signed(_difference(live_report.get('wall_clock_s'), engine_report.get('wall_clock_s')), 2)} |",
            "",
            "## Efficiency",
            "",
            "| Metric | Engine | Live |",
            "|---|---:|---:|",
            f"| Mean turns / case | {_number(engine_metrics.get('efficiency', {}).get('turns', {}).get('mean'), 2)} "
            f"| {_number(live_metrics.get('efficiency', {}).get('turns', {}).get('mean'), 2)} |",
            f"| Mean commands / case | {_number(engine_metrics.get('efficiency', {}).get('commands', {}).get('mean'), 2)} "
            f"| {_number(live_metrics.get('efficiency', {}).get('commands', {}).get('mean'), 2)} |",
            f"| Mean environment steps / case | {_number(engine_metrics.get('efficiency', {}).get('env_steps', {}).get('mean'), 2)} "
            f"| {_number(live_metrics.get('efficiency', {}).get('env_steps', {}).get('mean'), 2)} |",
            f"| Mean observations / case | {_number(engine_metrics.get('timings', {}).get('observations', 0) / cases if cases else None, 2)} "
            f"| {_number(live_metrics.get('timings', {}).get('observations', 0) / cases if cases else None, 2)} |",
            f"| Total tokens | {int(engine_metrics.get('usage', {}).get('total_tokens_total') or 0):,} "
            f"| {int(live_metrics.get('usage', {}).get('total_tokens_total') or 0):,} |",
            "",
            "## Paired engine-time delta (Live - Engine)",
            "",
            f"- Cases with usable timing pairs: **{paired['n']}**",
            f"- Mean delta: **{_number(paired['mean'])} s** "
            f"(engine mean {_number(paired['engine_mean'])} s, live mean {_number(paired['live_mean'])} s)",
            f"- Median delta: **{_number(paired['median'])} s**; "
            f"min {_number(paired['min'])} s; max {_number(paired['max'])} s",
            f"- Live faster: **{paired['live_faster']}/{paired['n']}** cases; "
            f"Live slower: **{paired['live_slower']}/{paired['n']}** cases",
            "",
            "## Per-case results",
            "",
            "| Task | State | Engine success | Live success | Engine s | Live s | Live - Engine s |",
            "|---:|---:|:---:|:---:|---:|---:|---:|",
        ]
    )
    for key in case_keys:
        engine_case = engine_by_case[key]
        live_case = live_by_case[key]
        engine_value = engine_case.get("elapsed_s")
        live_value = live_case.get("elapsed_s")
        delta = (
            float(live_value) - float(engine_value)
            if isinstance(engine_value, (int, float)) and isinstance(live_value, (int, float))
            else None
        )
        lines.append(
            f"| {key[1]} | {key[2]} | {str(bool(engine_case.get('success'))).lower()} "
            f"| {str(bool(live_case.get('success'))).lower()} | {_number(engine_value)} "
            f"| {_number(live_value)} | {_number(delta, 3)} |"
        )
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--engine", required=True, help="report JSON from --runtime engine")
    parser.add_argument("--live", required=True, help="report JSON from --runtime live")
    parser.add_argument("--out", default=None, help="write Markdown here (default: stdout)")
    args = parser.parse_args(argv)

    engine_report = json.loads(Path(args.engine).read_text(encoding="utf-8"))
    live_report = json.loads(Path(args.live).read_text(encoding="utf-8"))
    try:
        markdown = compare_reports(engine_report, live_report)
    except ValueError as exc:
        sys.stderr.write(f"comparison error: {exc}\n")
        return 2
    if args.out:
        output_path = Path(args.out)
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(markdown, encoding="utf-8", newline="\n")
        print(f"comparison: {output_path}")
    else:
        sys.stdout.write(markdown)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
