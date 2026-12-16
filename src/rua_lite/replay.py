"""Human-readable replay of a run directory's local JSONL log."""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from pathlib import Path
from typing import Any

from .telemetry import read_events, read_summary
from .types import RuaError


def _fmt_number(value: Any, digits: int = 1, suffix: str = "") -> str:
    if value is None:
        return "-"
    if isinstance(value, bool):
        return str(value)
    if isinstance(value, (int, float)):
        if digits == 0:
            return f"{int(value)}{suffix}"
        return f"{float(value):.{digits}f}{suffix}"
    return str(value)


def _table(
    headers: Sequence[str],
    rows: Iterable[Sequence[Any]],
    widths: Sequence[int] | None = None,
) -> list[str]:
    from textwrap import wrap

    raw_rows = [["" if cell is None else str(cell) for cell in row] for row in rows]
    col_count = len(headers)
    desired: list[int] = []
    for index in range(col_count):
        longest = len(str(headers[index]))
        for row in raw_rows:
            if index < len(row):
                longest = max(longest, len(row[index]))
        if widths is not None and index < len(widths):
            longest = min(longest, max(len(str(headers[index])), widths[index]))
        desired.append(max(1, longest))
    all_rows: list[list[list[str]]] = []
    for row in raw_rows:
        cells: list[list[str]] = []
        for index in range(col_count):
            value = row[index] if index < len(row) else ""
            width = desired[index]
            pieces = wrap(value, width=width, break_long_words=True, break_on_hyphens=False) or [""]
            cells.append(pieces)
        all_rows.append(cells)
    lines = ["  ".join(str(headers[i]).ljust(desired[i]) for i in range(col_count)).rstrip()]
    lines.append("-+-".join("-" * desired[i] for i in range(col_count)))
    for cells in all_rows:
        height = max(len(cell) for cell in cells)
        for line_index in range(height):
            parts = []
            for col_index in range(col_count):
                piece = cells[col_index][line_index] if line_index < len(cells[col_index]) else ""
                parts.append(piece.ljust(desired[col_index]))
            lines.append("  ".join(parts).rstrip())
    return lines


def resolve_run_dir(run: str | None, runs_root: Path) -> Path:
    if run:
        path = Path(run).expanduser()
        if path.is_file() and path.name == "events.jsonl":
            path = path.parent
        return path
    if not runs_root.is_dir():
        raise RuaError(f"no runs directory found at {runs_root}")
    candidates = [p for p in runs_root.iterdir() if p.is_dir() and (p / "events.jsonl").is_file()]
    if not candidates:
        raise RuaError(f"no runs found under {runs_root}")
    return max(candidates, key=lambda p: p.stat().st_mtime)


def format_replay(run_dir: Path) -> str:
    run_dir = Path(run_dir)
    events = read_events(run_dir)
    summary = read_summary(run_dir) or {}
    if not events and not summary:
        raise RuaError(f"{run_dir} does not look like a OpenSkyRUA run (no events.jsonl or summary.json)")
    session_start = next((event for event in events if event.get("event") == "session_start"), {})
    session_end = next((event for event in reversed(events) if event.get("event") == "session_end"), {})
    result = summary.get("result") if isinstance(summary.get("result"), dict) else {}
    meta = summary.get("meta") if isinstance(summary.get("meta"), dict) else session_start.get("meta") or {}

    task = session_start.get("task") or summary.get("task") or ""
    if not task:
        task_file = run_dir / "task.txt"
        if task_file.is_file():
            task = task_file.read_text(encoding="utf-8", errors="replace").strip()

    status = result.get("status") or session_end.get("status") or "unknown"
    summary_text = result.get("summary") or session_end.get("summary") or ""
    mode = result.get("mode") or session_end.get("mode") or meta.get("mode") or "unknown"
    provider = result.get("provider") or meta.get("provider") or "unknown"
    robot = result.get("robot") or meta.get("robot") or "unknown"
    turns = result.get("turns", session_end.get("turns"))
    if turns is None:
        turns = sum(1 for event in events if event.get("event") == "model_response")
    commands = result.get("commands", session_end.get("commands", 0))
    denied = result.get("denied", session_end.get("denied", 0))
    errors = result.get("errors", session_end.get("errors", 0))
    elapsed = result.get("elapsed_s", session_end.get("elapsed_s"))
    usage = result.get("usage") if isinstance(result.get("usage"), dict) else session_end.get("usage") or {}
    final_obs = result.get("final_observation") if isinstance(result.get("final_observation"), dict) else {}
    final_summary = final_obs.get("summary") if isinstance(final_obs, dict) else None
    if not final_summary:
        for event in reversed(events):
            if event.get("event") == "observation" and event.get("summary"):
                final_summary = event["summary"]
                break
    done_events = [event for event in events if event.get("event") == "done" and event.get("summary")]
    if status == "unknown" and done_events:
        status = "done"
        summary_text = summary_text or done_events[-1].get("summary") or ""

    lines: list[str] = ["OpenSkyRUA replay", "================", f"run:      {run_dir}", f"task:     {task}"]
    lines.append(f"status:   {status}")
    if summary_text:
        lines.append(f"summary:  {summary_text}")
    lines.append(f"mode:     {mode}    robot: {robot}    model: {provider}")
    runtime = meta.get("runtime")
    if runtime:
        lines.append(f"session:  {runtime}")
    lines.append(
        f"turns:    {turns}    robot commands: {commands}    refused: {denied}    errors: {errors}"
    )
    lines.append(f"elapsed:  {_fmt_number(elapsed, 2, ' s')}")
    if usage:
        lines.append(
            "tokens:   input "
            + _fmt_number(usage.get("input_tokens"), 0)
            + " / output "
            + _fmt_number(usage.get("output_tokens"), 0)
        )

    directive_events = [
        event
        for event in events
        if event.get("event") == "user_input" and event.get("text")
    ]
    if directive_events:
        lines.extend(["", "Operator directives"])
        for event in directive_events:
            marker = "interrupted plan" if event.get("interrupted") else "queued"
            stamp = _fmt_number(event.get("t"), 2, " s")
            lines.append(f"- {stamp} ({marker}): {event['text']}")

    response_events = [event for event in events if event.get("event") == "model_response"]
    if response_events:
        lines.extend(["", "Model turns"])
        rows = []
        for event in response_events:
            usage_event = event.get("usage") if isinstance(event.get("usage"), dict) else {}
            rows.append(
                [
                    event.get("turn", ""),
                    _fmt_number(event.get("latency_ms")),
                    _fmt_number(event.get("first_token_ms")),
                    _fmt_number(usage_event.get("input_tokens"), 0),
                    _fmt_number(usage_event.get("output_tokens"), 0),
                    event.get("finish_reason") or "-",
                    len(str(event.get("text", ""))),
                ]
            )
        lines.extend(
            _table(
                ["Turn", "Latency ms", "First token ms", "Input tok", "Output tok", "Finish", "Chars"],
                rows,
                widths=[5, 10, 14, 11, 11, 10, 8],
            )
        )

    action_events = [event for event in events if event.get("event") == "action"]
    rejected_events = [
        event
        for event in events
        if event.get("event") == "line" and event.get("kind") == "rejected"
    ]
    if action_events or rejected_events:
        lines.extend(["", "Robot commands"])
        rows = []
        combined = sorted(action_events + rejected_events, key=lambda event: event.get("seq", 0))
        for index, event in enumerate(combined, start=1):
            if event.get("event") == "line":
                rows.append(
                    [
                        index,
                        event.get("turn", ""),
                        "INVALID",
                        event.get("raw", ""),
                        "-",
                        event.get("reason", ""),
                    ]
                )
                continue
            if event.get("dry_run"):
                outcome = "DRY-RUN"
            elif event.get("ok"):
                outcome = "OK"
            elif event.get("dispatched"):
                outcome = "FAILED"
            else:
                outcome = "REFUSED"
            detail = event.get("message") or event.get("reason") or event.get("error") or ""
            rows.append(
                [
                    index,
                    event.get("turn", ""),
                    outcome,
                    event.get("command", ""),
                    _fmt_number(event.get("ms")),
                    detail,
                ]
            )
        lines.extend(
            _table(
                ["#", "Turn", "Outcome", "Command", "ms", "Detail"],
                rows,
                widths=[4, 5, 9, 36, 8, 52],
            )
        )

    observation_events = [event for event in events if event.get("event") == "observation"]
    verdict_events = [event for event in events if event.get("event") == "verdict"]
    model_ms = sum(float(event.get("latency_ms") or 0) for event in response_events)
    observation_ms = sum(float(event.get("capture_ms") or 0) for event in observation_events)
    gate_ms = sum(float(event.get("gate_ms") or 0) for event in verdict_events)
    action_ms = sum(float(event.get("ms") or 0) for event in action_events)
    lines.extend(["", "Clocks"])
    lines.append(f"  wall clock   {_fmt_number(elapsed, 2, ' s')}")
    lines.append(f"  model        {model_ms / 1000:.2f} s across {len(response_events)} turn(s)")
    lines.append(f"  observation  {observation_ms / 1000:.2f} s across {len(observation_events)} observation(s)")
    lines.append(f"  safety gate  {gate_ms / 1000:.3f} s across {len(verdict_events)} verdict(s)")
    lines.append(f"  robot        {action_ms / 1000:.2f} s across {len(action_events)} command(s)")

    frames = [name for event in observation_events for name in (event.get("frames") or [])]
    if frames:
        lines.extend(["", f"Frames ({len(frames)}): " + ", ".join(frames[:8]) + (" ..." if len(frames) > 8 else "")])
    if final_summary:
        lines.extend(["", "Final observation", f"  {final_summary}"])
    if status == "unknown" and not events:
        lines.extend(["", "This run has no events; it may have been interrupted before the engine started."])
    return "\n".join(lines)


__all__ = ["format_replay", "resolve_run_dir"]
