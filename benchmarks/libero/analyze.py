#!/usr/bin/env python3
"""Refresh timing metrics and regenerate the Markdown sidecar for LIBERO reports.

This is useful after changing the metrics definitions, or for reports produced
on another machine where the ``run_dir`` paths are not directly resolvable.
It does not call a model. Run it with any Python 3.10+ interpreter; LIBERO
itself is not needed.

Example:
    python benchmarks/libero/analyze.py benchmarks/libero/results/report.json
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

BENCH_DIR = Path(__file__).resolve().parent
REPO_ROOT = BENCH_DIR.parents[1]
if str(BENCH_DIR) not in sys.path:
    sys.path.insert(0, str(BENCH_DIR))

from metrics import aggregate_results, collect_timings, collect_trace, render_markdown  # noqa: E402


def _find_run_dir(raw: str | None) -> Path | None:
    if not raw:
        return None
    path = Path(raw).expanduser()
    candidates = [path] if path.is_absolute() else [REPO_ROOT / path]
    name = path.name
    candidates.append(REPO_ROOT / "benchmarks" / "libero" / "runs" / name)
    for candidate in candidates:
        if (candidate / "events.jsonl").is_file():
            return candidate
    return None


def refresh_report(report: dict[str, Any]) -> int:
    refreshed = 0
    for result in report.get("results") or []:
        run_dir = _find_run_dir(result.get("run_dir"))
        if run_dir is None:
            continue
        result["timings"] = collect_timings(run_dir, result.get("elapsed_s"))
        result["trace"] = collect_trace(run_dir)
        refreshed += 1
    metrics = aggregate_results(report.get("results") or [])
    report["metrics"] = metrics
    summary = report.get("summary")
    if not isinstance(summary, dict):
        summary = {}
    summary.update(
        {
            "cases": metrics["cases"],
            "tasks": metrics["tasks"],
            "successes": metrics["successes"],
            "success_rate": metrics["success_rate"],
            "success_rate_ci95": metrics["success_rate_ci95"],
        }
    )
    report["summary"] = summary
    return refreshed


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("reports", nargs="+", help="runner report JSON path(s) to refresh in place")
    parser.add_argument("--no-markdown", action="store_true", help="do not regenerate the .md sidecar")
    args = parser.parse_args(argv)

    for raw_path in args.reports:
        report_path = Path(raw_path).expanduser()
        report = json.loads(report_path.read_text(encoding="utf-8"))
        refreshed = refresh_report(report)
        metrics = report["metrics"]
        report_path.write_text(
            json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n"
        )
        print(
            f"{report_path}: refreshed {refreshed} run log(s); "
            f"{metrics['successes']}/{metrics['cases']} successful "
            f"({metrics['success_rate'] * 100:.1f}%)",
            flush=True,
        )
        if not args.no_markdown:
            markdown_path = report_path.with_suffix(".md")
            markdown_path.write_text(render_markdown(report), encoding="utf-8", newline="\n")
            print(f"  markdown: {markdown_path}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
