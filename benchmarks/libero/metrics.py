"""Pure-standard-library metrics for the optional LIBERO evaluation runner.

The measurement boundary is the OpenSkyRUA engine (``result.elapsed_s``). Run
events provide provider request windows, adapter action time, observation
capture, and safety-gate intervals. Commands execute inline while responses
stream, so these intervals can overlap; wall accounting is reported as
exclusive buckets rather than additive work sums. LIBERO environment setup is
tracked separately because it is simulator cost, not harness cost.
"""

from __future__ import annotations

import json
import math
from collections import Counter, defaultdict
from collections.abc import Iterable
from pathlib import Path
from typing import Any

INFRASTRUCTURE_STATUSES = {"provider_error", "robot_error", "error", "setup_error"}
BUDGET_STATUSES = {"max_turns", "max_commands", "timeout", "stuck"}


def _safe_float(value: Any) -> float | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        if math.isfinite(float(value)):
            return float(value)
    return None


def percentile(values: Iterable[float], p: float) -> float | None:
    """Linear-interpolated percentile; returns None for an empty input."""
    ordered = sorted(float(v) for v in values if v is not None)
    if not ordered:
        return None
    if p <= 0:
        return ordered[0]
    if p >= 100:
        return ordered[-1]
    position = (len(ordered) - 1) * (p / 100.0)
    lower = math.floor(position)
    upper = math.ceil(position)
    if lower == upper:
        return ordered[lower]
    fraction = position - lower
    return ordered[lower] + (ordered[upper] - ordered[lower]) * fraction


def summarize_numbers(values: Iterable[Any]) -> dict[str, Any]:
    numbers = [number for value in values if (number := _safe_float(value)) is not None]
    if not numbers:
        return {
            "n": 0,
            "sum": None,
            "mean": None,
            "median": None,
            "p90": None,
            "p95": None,
            "max": None,
        }
    return {
        "n": len(numbers),
        "sum": round(sum(numbers), 4),
        "mean": round(sum(numbers) / len(numbers), 4),
        "median": round(percentile(numbers, 50) or 0.0, 4),
        "p90": round(percentile(numbers, 90) or 0.0, 4),
        "p95": round(percentile(numbers, 95) or 0.0, 4),
        "max": round(max(numbers), 4),
    }


def wilson_interval(successes: int, n: int, z: float = 1.96) -> list[float | None]:
    """95% Wilson score interval for a binomial success rate."""
    if n <= 0:
        return [None, None]
    p = successes / n
    denominator = 1.0 + z * z / n
    centre = (p + z * z / (2.0 * n)) / denominator
    margin = z * math.sqrt((p * (1.0 - p) + z * z / (4.0 * n)) / n) / denominator
    return [round(max(0.0, centre - margin), 4), round(min(1.0, centre + margin), 4)]


def iter_events(run_dir: str | Path | None) -> Iterable[dict[str, Any]]:
    if not run_dir:
        return
    path = Path(run_dir) / "events.jsonl"
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except OSError:
        return
    for line in lines:
        if not line.strip():
            continue
        try:
            event = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(event, dict):
            yield event


def collect_trace(run_dir: str | Path | None) -> list[dict[str, Any]]:
    """Collect actuator commands and their results, plus done, from run events.

    ``observe`` lines are omitted; they remain in the raw ``events.jsonl``.
    """
    trace: list[dict[str, Any]] = []
    for event in iter_events(run_dir):
        kind = event.get("event")
        if kind == "turn_end":
            for item in event.get("commands") or []:
                if not isinstance(item, (list, tuple)) or len(item) < 3:
                    continue
                status, command, message = (str(item[0]), str(item[1]), str(item[2]))
                if command.strip().lower().startswith("observe"):
                    continue
                trace.append(
                    {
                        "turn": event.get("turn"),
                        "status": status,
                        "command": command,
                        "result": message,
                    }
                )
        elif kind == "done":
            trace.append(
                {
                    "turn": event.get("turn"),
                    "status": "DONE",
                    "command": "done",
                    "result": event.get("summary", ""),
                }
            )
    return trace


def _merge_intervals(intervals: Iterable[tuple[float, float]]) -> list[tuple[float, float]]:
    cleaned = []
    for start, end in intervals:
        start_value = _safe_float(start)
        end_value = _safe_float(end)
        if start_value is None or end_value is None:
            continue
        start_value = max(0.0, start_value)
        if end_value > start_value:
            cleaned.append((start_value, end_value))
    cleaned.sort()
    merged: list[list[float]] = []
    for start, end in cleaned:
        if not merged or start > merged[-1][1]:
            merged.append([start, end])
        else:
            merged[-1][1] = max(merged[-1][1], end)
    return [(start, end) for start, end in merged]


def _interval_total(intervals: Iterable[tuple[float, float]]) -> float:
    return sum(end - start for start, end in _merge_intervals(intervals))


def _intersection_total(
    first: Iterable[tuple[float, float]], second: Iterable[tuple[float, float]]
) -> float:
    first_segments = _merge_intervals(first)
    second_segments = _merge_intervals(second)
    total = 0.0
    first_index = 0
    second_index = 0
    while first_index < len(first_segments) and second_index < len(second_segments):
        start = max(first_segments[first_index][0], second_segments[second_index][0])
        end = min(first_segments[first_index][1], second_segments[second_index][1])
        if end > start:
            total += end - start
        if first_segments[first_index][1] < second_segments[second_index][1]:
            first_index += 1
        else:
            second_index += 1
    return total


def _clip_intervals(
    intervals: Iterable[tuple[float, float]], limit: float | None
) -> list[tuple[float, float]]:
    clipped = []
    for start, end in intervals:
        if limit is not None:
            start = max(0.0, start)
            end = min(end, limit)
        if end > start:
            clipped.append((start, end))
    return clipped


def collect_timings(run_dir: str | Path | None, engine_s: float | None = None) -> dict[str, Any]:
    """Aggregate per-run timing and I/O counters from events.

    Commands are executed as they stream in, so model latency and adapter
    action time can overlap.  This function therefore reports both total work
    and wall-clock interval unions; the additive work totals must not be used
    as a pie chart.  Returns an empty dict when no event log is available.
    """
    events = list(iter_events(run_dir))
    if not events:
        return {}

    # Recorder timestamps include setup before Engine.run(), but elapsed_s does not.
    # Older traces without an engine_start event use the original zero origin.
    engine_start_s = 0.0
    for event in events:
        if event.get("event") == "engine_start":
            engine_start_s = max(0.0, _safe_float(event.get("t")) or 0.0)
            break

    model_latency_ms: list[float] = []
    first_token_ms: list[float] = []
    action_latency_ms: list[float] = []
    observation_capture_ms: list[float] = []
    gate_latency_ms: list[float] = []
    model_intervals: list[tuple[float, float]] = []
    action_intervals: list[tuple[float, float]] = []
    observation_intervals: list[tuple[float, float]] = []
    gate_intervals: list[tuple[float, float]] = []
    pending_requests: dict[Any, float] = {}
    model_requests = 0
    model_responses = 0
    model_errors = 0
    actions = 0
    failed_actions = 0
    observations = 0
    gate_checks = 0
    observe_requests = 0
    output_limit_hits = 0
    verdicts: Counter[str] = Counter()
    finish_reasons: Counter[str] = Counter()
    session_elapsed: float | None = None

    for event in events:
        kind = event.get("event")
        event_time = _safe_float(event.get("t"))
        if engine_start_s and event_time is not None:
            # Match RunRecorder.emit precision before merging overlapping intervals.
            event_time = round(event_time - engine_start_s, 6)
        if kind == "model_request":
            model_requests += 1
            if event_time is not None:
                pending_requests[event.get("turn")] = event_time
        elif kind == "model_response":
            model_responses += 1
            latency = _safe_float(event.get("latency_ms"))
            if latency is not None:
                model_latency_ms.append(latency)
            first_token = _safe_float(event.get("first_token_ms"))
            if first_token is not None:
                first_token_ms.append(first_token)
            if event.get("error"):
                model_errors += 1
            finish_reason = event.get("finish_reason")
            if finish_reason:
                finish_reasons[str(finish_reason)] += 1
                if str(finish_reason) == "length":
                    output_limit_hits += 1
            request_start = pending_requests.pop(event.get("turn"), None)
            if latency is not None and event_time is not None:
                request_start = event_time - latency / 1000.0
            if request_start is not None and event_time is not None:
                model_intervals.append((request_start, event_time))
        elif kind == "action":
            actions += 1
            duration = _safe_float(event.get("ms"))
            if duration is not None:
                action_latency_ms.append(duration)
                if event_time is not None:
                    action_intervals.append((event_time - duration / 1000.0, event_time))
            if event.get("ok") is False:
                failed_actions += 1
        elif kind == "observation":
            observations += 1
            capture = _safe_float(event.get("capture_ms"))
            if capture is not None:
                observation_capture_ms.append(capture)
                if event_time is not None:
                    observation_intervals.append((event_time - capture / 1000.0, event_time))
        elif kind == "verdict":
            gate_checks += 1
            verdicts[str(event.get("verdict", "unknown"))] += 1
            duration = _safe_float(event.get("gate_ms"))
            if duration is not None:
                gate_latency_ms.append(duration)
                if event_time is not None:
                    gate_intervals.append((event_time - duration / 1000.0, event_time))
        elif kind == "turn_end":
            for item in event.get("commands") or []:
                if isinstance(item, (list, tuple)) and len(item) >= 2:
                    if str(item[0]) == "OBSERVED" or str(item[1]).strip().lower().startswith("observe"):
                        observe_requests += 1
        elif kind == "session_end":
            session_elapsed = _safe_float(event.get("elapsed_s"))

    engine_seconds = _safe_float(engine_s)
    if engine_seconds is None:
        engine_seconds = session_elapsed
    limit = engine_seconds
    provider_clipped = _clip_intervals(model_intervals, limit)
    action_clipped = _clip_intervals(action_intervals, limit)
    observation_clipped = _clip_intervals(observation_intervals, limit)
    gate_clipped = _clip_intervals(gate_intervals, limit)
    harness_clipped = _merge_intervals(action_clipped + observation_clipped + gate_clipped)
    all_clipped = _merge_intervals(provider_clipped + harness_clipped)
    provider_window_s = _interval_total(provider_clipped)
    harness_union_s = sum(end - start for start, end in harness_clipped)
    provider_harness_overlap_s = _intersection_total(provider_clipped, harness_clipped)
    provider_only_s = max(0.0, provider_window_s - provider_harness_overlap_s)
    harness_only_s = max(0.0, harness_union_s - provider_harness_overlap_s)
    action_active_s = _interval_total(action_clipped)
    observation_active_s = _interval_total(observation_clipped)
    gate_active_s = _interval_total(gate_clipped)
    all_activity_s = sum(end - start for start, end in all_clipped)
    provider_request_s = sum(model_latency_ms) / 1000.0
    action_s = sum(action_latency_ms) / 1000.0
    observation_s = sum(observation_capture_ms) / 1000.0
    gate_s = sum(gate_latency_ms) / 1000.0
    unaccounted_s = max(0.0, engine_seconds - all_activity_s) if engine_seconds is not None else None
    return {
        "model_requests": model_requests,
        "model_responses": model_responses,
        "model_errors": model_errors,
        "finish_reason_counts": dict(sorted(finish_reasons.items())),
        "output_limit_hits": output_limit_hits,
        "provider_latency_ms": [round(value, 3) for value in model_latency_ms],
        "first_token_ms": [round(value, 3) for value in first_token_ms],
        "action_latency_ms": [round(value, 3) for value in action_latency_ms],
        "observation_capture_ms": [round(value, 3) for value in observation_capture_ms],
        "gate_latency_ms": [round(value, 3) for value in gate_latency_ms],
        "provider_request_s": round(provider_request_s, 4),
        "provider_window_s": round(provider_window_s, 4),
        "provider_only_s": round(provider_only_s, 4),
        "provider_harness_overlap_s": round(provider_harness_overlap_s, 4),
        "harness_union_s": round(harness_union_s, 4),
        "harness_only_s": round(harness_only_s, 4),
        "unaccounted_s": round(unaccounted_s, 4) if unaccounted_s is not None else None,
        "engine_s": round(engine_seconds, 4) if engine_seconds is not None else None,
        "action_s": round(action_s, 4),
        "action_active_s": round(action_active_s, 4),
        "provider_action_overlap_s": round(
            _intersection_total(provider_clipped, action_clipped), 4
        ),
        "observation_s": round(observation_s, 4),
        "observation_active_s": round(observation_active_s, 4),
        "provider_observation_overlap_s": round(
            _intersection_total(provider_clipped, observation_clipped), 4
        ),
        "gate_s": round(gate_s, 4),
        "gate_active_s": round(gate_active_s, 4),
        "actions": actions,
        "failed_actions": failed_actions,
        "observations": observations,
        "observe_requests": observe_requests,
        "gate_checks": gate_checks,
        "gate_verdicts": dict(sorted(verdicts.items())),
    }


def _mean(values: Iterable[Any]) -> float | None:
    numbers = [number for value in values if (number := _safe_float(value)) is not None]
    if not numbers:
        return None
    return round(sum(numbers) / len(numbers), 4)


def _status_counts(results: list[dict[str, Any]]) -> dict[str, int]:
    counts = Counter(str(item.get("status") or "unknown") for item in results)
    return dict(sorted(counts.items()))


def _total_tokens(item: dict[str, Any]) -> int | None:
    usage = item.get("usage") or {}
    value = usage.get("total_tokens")
    if value is None:
        input_tokens = _safe_float(usage.get("input_tokens"))
        output_tokens = _safe_float(usage.get("output_tokens"))
        if input_tokens is not None and output_tokens is not None:
            value = input_tokens + output_tokens
    number = _safe_float(value)
    return int(number) if number is not None else None


def aggregate_results(results: list[dict[str, Any]]) -> dict[str, Any]:
    """Aggregate per-case records into evaluation metrics."""
    cases = len(results)
    successes = sum(1 for item in results if item.get("success") is True)
    statuses = _status_counts(results)
    usage_totals = {
        "input_tokens": sum(int(_safe_float((item.get("usage") or {}).get("input_tokens")) or 0) for item in results),
        "output_tokens": sum(int(_safe_float((item.get("usage") or {}).get("output_tokens")) or 0) for item in results),
        "total_tokens": sum(_total_tokens(item) or 0 for item in results),
    }

    timings = [item.get("timings") or {} for item in results]
    provider_latencies = [
        latency
        for timing in timings
        for latency in (timing.get("provider_latency_ms") or [])
    ]
    first_tokens = [
        latency
        for timing in timings
        for latency in (timing.get("first_token_ms") or [])
    ]
    action_latencies = [
        latency
        for timing in timings
        for latency in (timing.get("action_latency_ms") or [])
    ]
    observation_captures = [
        capture
        for timing in timings
        for capture in (timing.get("observation_capture_ms") or [])
    ]
    gate_latencies = [
        latency
        for timing in timings
        for latency in (timing.get("gate_latency_ms") or [])
    ]
    engine_s = sum(_safe_float(item.get("elapsed_s")) or 0.0 for item in results)
    setup_s = sum(_safe_float(item.get("setup_s")) or 0.0 for item in results)
    provider_request_s = sum(
        _safe_float(timing.get("provider_request_s")) or 0.0 for timing in timings
    )
    provider_window_s = sum(
        _safe_float(timing.get("provider_window_s")) or 0.0 for timing in timings
    )
    provider_only_s = sum(
        _safe_float(timing.get("provider_only_s")) or 0.0 for timing in timings
    )
    provider_harness_overlap_s = sum(
        _safe_float(timing.get("provider_harness_overlap_s")) or 0.0 for timing in timings
    )
    harness_union_s = sum(
        _safe_float(timing.get("harness_union_s")) or 0.0 for timing in timings
    )
    harness_only_s = sum(
        _safe_float(timing.get("harness_only_s")) or 0.0 for timing in timings
    )
    action_s = sum(_safe_float(timing.get("action_s")) or 0.0 for timing in timings)
    action_active_s = sum(_safe_float(timing.get("action_active_s")) or 0.0 for timing in timings)
    provider_action_overlap_s = sum(
        _safe_float(timing.get("provider_action_overlap_s")) or 0.0 for timing in timings
    )
    observation_s = sum(_safe_float(timing.get("observation_s")) or 0.0 for timing in timings)
    observation_active_s = sum(
        _safe_float(timing.get("observation_active_s")) or 0.0 for timing in timings
    )
    provider_observation_overlap_s = sum(
        _safe_float(timing.get("provider_observation_overlap_s")) or 0.0 for timing in timings
    )
    gate_s = sum(_safe_float(timing.get("gate_s")) or 0.0 for timing in timings)
    unaccounted_s = sum(_safe_float(timing.get("unaccounted_s")) or 0.0 for timing in timings)
    finish_reasons: Counter[str] = Counter()
    for timing in timings:
        finish_reasons.update(timing.get("finish_reason_counts") or {})
    output_limit_cases = sum(1 for timing in timings if timing.get("output_limit_hits"))

    task_groups: dict[tuple[Any, Any], list[dict[str, Any]]] = defaultdict(list)
    state_groups: dict[Any, list[dict[str, Any]]] = defaultdict(list)
    for item in results:
        task_groups[(item.get("suite"), item.get("task_id"))].append(item)
        state_groups[item.get("init_state")].append(item)

    per_task = []
    for (suite, task_id), items in sorted(task_groups.items(), key=lambda pair: (str(pair[0][0]), pair[0][1] or 0)):
        task_successes = sum(1 for item in items if item.get("success") is True)
        per_task.append(
            {
                "suite": suite,
                "task_id": task_id,
                "instruction": items[0].get("language", ""),
                "cases": len(items),
                "successes": task_successes,
                "success_rate": round(task_successes / len(items), 4) if items else 0.0,
                "statuses": _status_counts(items),
                "mean_turns": _mean(item.get("turns") for item in items),
                "mean_commands": _mean(item.get("commands") for item in items),
                "mean_env_steps": _mean(item.get("env_steps") for item in items),
                "mean_total_tokens": _mean(_total_tokens(item) for item in items),
                "mean_engine_s": _mean(item.get("elapsed_s") for item in items),
            }
        )

    per_init_state = []
    for state, items in sorted(state_groups.items(), key=lambda pair: (pair[0] is None, pair[0] or 0)):
        state_successes = sum(1 for item in items if item.get("success") is True)
        per_init_state.append(
            {
                "init_state": state,
                "cases": len(items),
                "successes": state_successes,
                "success_rate": round(state_successes / len(items), 4) if items else 0.0,
                "statuses": _status_counts(items),
            }
        )

    return {
        "cases": cases,
        "tasks": len(task_groups),
        "init_states": sorted({item.get("init_state") for item in results if item.get("init_state") is not None}),
        "suites": sorted({str(item.get("suite")) for item in results if item.get("suite") is not None}),
        "providers": sorted(
            {
                str(item.get("provider_name") or item.get("provider"))
                for item in results
                if (item.get("provider_name") or item.get("provider"))
            }
        ),
        "successes": successes,
        "success_rate": round(successes / cases, 4) if cases else 0.0,
        "success_rate_ci95": wilson_interval(successes, cases),
        "engine_status_counts": statuses,
        "engine_done_rate": round(statuses.get("done", 0) / cases, 4) if cases else 0.0,
        "infrastructure_error_cases": sum(statuses.get(status, 0) for status in INFRASTRUCTURE_STATUSES),
        "budget_exhausted_cases": sum(statuses.get(status, 0) for status in BUDGET_STATUSES),
        "task_failures_after_done": sum(
            1 for item in results if item.get("status") == "done" and item.get("success") is not True
        ),
        "usage": {
            "input_tokens_total": usage_totals["input_tokens"],
            "output_tokens_total": usage_totals["output_tokens"],
            "total_tokens_total": usage_totals["total_tokens"],
            "total_tokens_per_case": _mean(_total_tokens(item) for item in results),
            "total_tokens_per_success": (
                round(usage_totals["total_tokens"] / successes, 2) if successes else None
            ),
        },
        "efficiency": {
            "turns": summarize_numbers(item.get("turns") for item in results),
            "commands": summarize_numbers(item.get("commands") for item in results),
            "env_steps": summarize_numbers(item.get("env_steps") for item in results),
            "total_tokens": summarize_numbers(_total_tokens(item) for item in results),
        },
        "timings": {
            "engine_s_total": round(engine_s, 4),
            "engine_s_mean": _mean(item.get("elapsed_s") for item in results),
            "setup_s_total": round(setup_s, 4),
            "setup_s_mean": _mean(item.get("setup_s") for item in results),
            "provider_request_s_total": round(provider_request_s, 4),
            "provider_window_s_total": round(provider_window_s, 4),
            "provider_window_share": round(provider_window_s / engine_s, 4) if engine_s else None,
            "provider_only_s_total": round(provider_only_s, 4),
            "provider_only_share": round(provider_only_s / engine_s, 4) if engine_s else None,
            "provider_harness_overlap_s_total": round(provider_harness_overlap_s, 4),
            "provider_harness_overlap_share": (
                round(provider_harness_overlap_s / engine_s, 4) if engine_s else None
            ),
            "harness_union_s_total": round(harness_union_s, 4),
            "harness_union_share": round(harness_union_s / engine_s, 4) if engine_s else None,
            "harness_only_s_total": round(harness_only_s, 4),
            "harness_only_share": round(harness_only_s / engine_s, 4) if engine_s else None,
            "unaccounted_s_total": round(unaccounted_s, 4),
            "unaccounted_share": round(unaccounted_s / engine_s, 4) if engine_s else None,
            "action_s_total": round(action_s, 4),
            "action_active_s_total": round(action_active_s, 4),
            "provider_action_overlap_s_total": round(provider_action_overlap_s, 4),
            "action_overlap_ratio": (
                round(provider_action_overlap_s / action_active_s, 4) if action_active_s else None
            ),
            "observation_s_total": round(observation_s, 4),
            "observation_active_s_total": round(observation_active_s, 4),
            "provider_observation_overlap_s_total": round(provider_observation_overlap_s, 4),
            "observation_overlap_ratio": (
                round(provider_observation_overlap_s / observation_active_s, 4)
                if observation_active_s
                else None
            ),
            "gate_s_total": round(gate_s, 4),
            "provider_request_latency_ms": summarize_numbers(provider_latencies),
            "first_token_latency_ms": summarize_numbers(first_tokens),
            "action_latency_ms": summarize_numbers(action_latencies),
            "observation_capture_ms": summarize_numbers(observation_captures),
            "gate_latency_ms": summarize_numbers(gate_latencies),
            "finish_reason_counts": dict(sorted(finish_reasons.items())),
            "output_limit_hits": sum(
                int(_safe_float(timing.get("output_limit_hits")) or 0) for timing in timings
            ),
            "output_limit_cases": output_limit_cases,
            "model_requests": sum(int(_safe_float(timing.get("model_requests")) or 0) for timing in timings),
            "model_responses": sum(
                int(_safe_float(timing.get("model_responses")) or 0) for timing in timings
            ),
            "observations": sum(int(_safe_float(timing.get("observations")) or 0) for timing in timings),
            "observe_requests": sum(int(_safe_float(timing.get("observe_requests")) or 0) for timing in timings),
            "actions": sum(int(_safe_float(timing.get("actions")) or 0) for timing in timings),
            "gate_checks": sum(int(_safe_float(timing.get("gate_checks")) or 0) for timing in timings),
        },
        "reliability": {
            "denied_commands": sum(int(_safe_float(item.get("denied")) or 0) for item in results),
            "engine_action_errors": sum(int(_safe_float(item.get("errors")) or 0) for item in results),
            "failed_actions": sum(
                int(_safe_float(timing.get("failed_actions")) or 0) for timing in timings
            ),
            "model_errors": sum(int(_safe_float(timing.get("model_errors")) or 0) for timing in timings),
            "gate_checks": sum(int(_safe_float(timing.get("gate_checks")) or 0) for timing in timings),
            "gate_verdicts": dict(
                sorted(
                    sum((Counter(timing.get("gate_verdicts") or {}) for timing in timings), Counter()).items()
                )
            ),
        },
        "per_task": per_task,
        "per_init_state": per_init_state,
    }


def _percent(value: Any) -> str:
    number = _safe_float(value)
    return f"{number * 100:.1f}%" if number is not None else "-"


def _number(value: Any, digits: int = 3) -> str:
    number = _safe_float(value)
    return f"{number:.{digits}f}" if number is not None else "-"


def _int(value: Any) -> str:
    number = _safe_float(value)
    return f"{int(number):,}" if number is not None else "-"


def _stats_line(label: str, stats: dict[str, Any]) -> str:
    if not stats or not stats.get("n"):
        return f"- **{label}**: no data"
    return (
        f"- **{label}**: n={stats['n']}, mean={_number(stats['mean'])}, "
        f"median={_number(stats['median'])}, p90={_number(stats['p90'])}, "
        f"p95={_number(stats['p95'])}, max={_number(stats['max'])}"
    )


def render_markdown(report: dict[str, Any]) -> str:
    """Render a human-readable summary from one runner report."""
    metrics = report.get("metrics") or aggregate_results(report.get("results") or [])
    timing = metrics.get("timings") or {}
    efficiency = metrics.get("efficiency") or {}
    usage = metrics.get("usage") or {}
    reliability = metrics.get("reliability") or {}
    statuses = metrics.get("engine_status_counts") or {}

    lines: list[str] = [
        "# OpenSkyRUA × LIBERO evaluation",
        "",
        f"- Generated: {report.get('generated_at', '-')}",
        f"- Suite(s): {', '.join(metrics.get('suites') or []) or '-'}",
        f"- Provider: {report.get('provider', '-')}",
        f"- Runtime: {report.get('runtime', 'engine')}"
        + (
            f" (background observation every {report.get('observe_interval_s'):g}s)"
            if report.get("runtime") == "live"
            else ""
        ),
        f"- Cases: {metrics.get('cases', 0)} "
        f"({metrics.get('tasks', 0)} tasks × {len(metrics.get('init_states') or [])} initial states: "
        f"{metrics.get('init_states', [])})",
        f"- Initial states: {metrics.get('init_states', [])}",
        f"- Runner wall time: {_number(report.get('wall_clock_s'), 2)} s",
        f"- Engine budgets: max_turns={report.get('max_turns', '-')}, "
        f"max_commands={report.get('max_commands', '-')}, max_seconds={report.get('max_seconds', '-')}, "
        f"max_tokens={report.get('max_tokens', '-')}",
        "",
        "## Headline",
        "",
        f"- **LIBERO task success: {metrics.get('successes', 0)}/{metrics.get('cases', 0)} "
        f"({_percent(metrics.get('success_rate'))})**, 95% Wilson CI "
        f"[{_percent((metrics.get('success_rate_ci95') or [None, None])[0])}, "
        f"{_percent((metrics.get('success_rate_ci95') or [None, None])[1])}].",
        f"- Engine ended with `done`: {statuses.get('done', 0)}/{metrics.get('cases', 0)} "
        f"({_percent(metrics.get('engine_done_rate'))}).",
        f"- Infrastructure-error cases: {metrics.get('infrastructure_error_cases', 0)}; "
        f"budget-exhausted cases: {metrics.get('budget_exhausted_cases', 0)}; "
        f"task failures after `done`: {metrics.get('task_failures_after_done', 0)}.",
        f"- Safety gate denied commands: {reliability.get('denied_commands', 0)}; "
        f"adapter failed actions: {reliability.get('failed_actions', 0)}.",
        f"- Wall split: provider-only wait {_percent(timing.get('provider_only_share'))}, "
        f"provider/harness overlap {_percent(timing.get('provider_harness_overlap_share'))}, "
        f"harness-only {_percent(timing.get('harness_only_share'))}, "
        f"unaccounted {_percent(timing.get('unaccounted_share'))}.",
        "",
        "## Per-task success",
        "",
        "| Task | Instruction | Success | Statuses | Mean turns | Mean commands | Mean tokens | Mean engine s |",
        "|---:|---|---:|---|---:|---:|---:|---:|",
    ]
    for task in metrics.get("per_task") or []:
        status_text = ", ".join(f"{key} {value}" for key, value in (task.get("statuses") or {}).items())
        lines.append(
            f"| {task.get('task_id')} | {task.get('instruction', '')} | "
            f"{task.get('successes', 0)}/{task.get('cases', 0)} | {status_text} | "
            f"{_number(task.get('mean_turns'), 2)} | {_number(task.get('mean_commands'), 2)} | "
            f"{_int(task.get('mean_total_tokens'))} | {_number(task.get('mean_engine_s'), 2)} |"
        )
    lines.extend(["", "## Success by initial state", "", "| Init state | Success | Cases | Statuses |", "|---:|---:|---:|---|"])
    for state in metrics.get("per_init_state") or []:
        status_text = ", ".join(f"{key} {value}" for key, value in (state.get("statuses") or {}).items())
        lines.append(
            f"| {state.get('init_state')} | {state.get('successes', 0)}/{state.get('cases', 0)} | "
            f"{state.get('cases', 0)} | {status_text} |"
        )
    lines.extend(
        [
            "",
            "## Efficiency",
            "",
            f"- Input tokens: {_int(usage.get('input_tokens_total'))}; output tokens: "
            f"{_int(usage.get('output_tokens_total'))}; total tokens: {_int(usage.get('total_tokens_total'))}.",
            f"- Tokens per successful case: {_int(usage.get('total_tokens_per_success'))}; "
            f"mean tokens per case: {_int(usage.get('total_tokens_per_case'))}.",
            _stats_line("Turns per case", efficiency.get("turns") or {}),
            _stats_line("Engine commands per case", efficiency.get("commands") or {}),
            _stats_line("Simulator env steps per case", efficiency.get("env_steps") or {}),
            _stats_line("Total tokens per case", efficiency.get("total_tokens") or {}),
            "",
            "## Timing and concurrency",
            "",
            "Engine time excludes simulator setup. OpenSkyRUA executes each complete command line while the model is still streaming, so a provider request window can contain adapter, observation, and gate work. The four wall buckets below are exclusive and sum to engine time; provider-window coverage and harness-activity coverage can overlap.",
            "",
            f"- Engine time total: {_number(timing.get('engine_s_total'))} s "
            f"(mean {_number(timing.get('engine_s_mean'))} s/case).",
            f"- Simulator setup time total: {_number(timing.get('setup_s_total'))} s "
            f"(mean {_number(timing.get('setup_s_mean'))} s/case).",
            f"- Provider request windows (union): {_number(timing.get('provider_window_s_total'))} s "
            f"({_percent(timing.get('provider_window_share'))} of engine time). "
            f"Sum of per-request durations: {_number(timing.get('provider_request_s_total'))} s.",
            f"- Wall buckets: provider-only wait {_number(timing.get('provider_only_s_total'))} s "
            f"({_percent(timing.get('provider_only_share'))}); provider/harness overlap "
            f"{_number(timing.get('provider_harness_overlap_s_total'))} s "
            f"({_percent(timing.get('provider_harness_overlap_share'))}); harness-only "
            f"{_number(timing.get('harness_only_s_total'))} s "
            f"({_percent(timing.get('harness_only_share'))}); unaccounted "
            f"{_number(timing.get('unaccounted_s_total'))} s "
            f"({_percent(timing.get('unaccounted_share'))}).",
            f"- Harness activity (union of adapter action, observation, and safety-gate intervals): "
            f"{_number(timing.get('harness_union_s_total'))} s "
            f"({_percent(timing.get('harness_union_share'))} of engine time).",
            f"- Adapter action work: {_number(timing.get('action_s_total'))} s; "
            f"action-active union: {_number(timing.get('action_active_s_total'))} s; "
            f"action time overlapping provider windows: "
            f"{_number(timing.get('provider_action_overlap_s_total'))} s "
            f"({_percent(timing.get('action_overlap_ratio'))} of action-active time).",
            f"- Observation/render work: {_number(timing.get('observation_s_total'))} s; "
            f"active union: {_number(timing.get('observation_active_s_total'))} s; "
            f"overlap with provider windows: {_number(timing.get('provider_observation_overlap_s_total'))} s "
            f"({_percent(timing.get('observation_overlap_ratio'))} of observation-active time).",
            f"- Safety gate work: {_number(timing.get('gate_s_total'))} s "
            f"over {_int(timing.get('gate_checks'))} checks.",
            "",
            _stats_line("Provider request duration (ms)", timing.get("provider_request_latency_ms") or {}),
            _stats_line("First-token latency (ms)", timing.get("first_token_latency_ms") or {}),
            _stats_line("Adapter action latency (ms)", timing.get("action_latency_ms") or {}),
            _stats_line("Observation capture latency (ms)", timing.get("observation_capture_ms") or {}),
            _stats_line("Safety-gate latency (ms)", timing.get("gate_latency_ms") or {}),
            "",
            "## Reliability and safety",
            "",
            f"- Engine status counts: {metrics.get('engine_status_counts', {})}.",
            f"- Model requests/responses: {_int(timing.get('model_requests'))}/"
            f"{_int(timing.get('model_responses'))}; "
            f"observations: {_int(timing.get('observations'))} "
            f"(explicit observe commands: {_int(timing.get('observe_requests'))}).",
            f"- Gate checks: {_int(reliability.get('gate_checks'))}; verdicts: "
            f"{reliability.get('gate_verdicts', {})}; denied: {reliability.get('denied_commands', 0)}.",
            f"- Adapter failed actions: {reliability.get('failed_actions', 0)}; "
            f"engine action errors: {reliability.get('engine_action_errors', 0)}; "
            f"model response errors: {reliability.get('model_errors', 0)}.",
            f"- Output-token-limit responses: {_int(timing.get('output_limit_hits'))} "
            f"across {_int(timing.get('output_limit_cases'))} case(s); finish reasons: "
            f"{timing.get('finish_reason_counts', {})}.",
            "",
            "## Metric definitions",
            "",
            "- **Task success**: LIBERO's official `env.check_success()` after the model-driven episode; one run per case (pass@1).",
            "- **Engine `done`**: the model called `done` and the engine ended normally; a task failure can still end with `done`.",
            "- **Engine time**: wall time reported by the OpenSkyRUA engine for the case, excluding LIBERO setup.",
            "- **Provider request window**: wall interval from model request start to response end. Because complete command lines execute inline while the response streams, this window can include adapter, observation, and gate work; its duration is not a pure network-generation measurement.",
            "- **Provider-only wait**: engine-wall time covered by a provider request window and by no harness activity.",
            "- **Provider/harness overlap**: engine-wall time covered by both a provider request window and harness activity.",
            "- **Harness-only**: action, observation, or gate work outside provider request windows.",
            "- **Harness activity union**: wall-clock union of adapter action, observation, and safety-gate intervals; it can overlap provider windows.",
            "- **Wall buckets**: provider-only, overlap, harness-only, and unaccounted time are exclusive and partition engine time.",
            "- **Adapter action work**: sum of action-call durations (grasp/place skills and simulator steps); not additive with provider-window time.",
            "- **Observation/render work**: sum of observation capture times, including agentview rendering.",
            "- **Safety gate**: deterministic command checks recorded as verdict events.",
            "- **Unaccounted**: engine time outside the union of provider request windows and harness activity; includes event logging and loop overhead.",
            "- **Output-token-limit**: count of provider responses whose finish reason is `length`; distinct from a task failure.",
            "- **95% CI**: Wilson score interval over the case-level success count.",
            "- **Wall-clock union**: intervals are merged before summing, so overlapping provider/tool work is not double-counted.",
            "",
        ]
    )
    return "\n".join(lines)


__all__ = [
    "BUDGET_STATUSES",
    "INFRASTRUCTURE_STATUSES",
    "aggregate_results",
    "collect_timings",
    "collect_trace",
    "iter_events",
    "percentile",
    "render_markdown",
    "summarize_numbers",
    "wilson_interval",
]
