"""Offline test for refreshing LIBERO reports from run events."""

from __future__ import annotations

import importlib.util
import json
import sys
import tempfile
import unittest
from pathlib import Path

_PATH = Path(__file__).resolve().parents[1] / "benchmarks" / "libero" / "analyze.py"
_SPEC = importlib.util.spec_from_file_location("rua_lite_libero_analyze_test", _PATH)
assert _SPEC is not None and _SPEC.loader is not None
_MODULE = importlib.util.module_from_spec(_SPEC)
sys.modules[_SPEC.name] = _MODULE
_SPEC.loader.exec_module(_MODULE)

refresh_report = _MODULE.refresh_report


class AnalyzeTests(unittest.TestCase):
    def test_refresh_report_reads_absolute_run_log(self):
        events = [
            {"event": "model_request", "turn": 1, "t": 0.1},
            {"event": "verdict", "turn": 1, "verdict": "allow", "gate_ms": 0.01, "t": 0.11},
            {"event": "action", "turn": 1, "ms": 100.0, "ok": True, "command": "move_to 0 0", "t": 0.21},
            {"event": "observation", "capture_ms": 10.0, "frames": ["frame-0000.png"], "t": 0.23},
            {"event": "model_response", "turn": 1, "latency_ms": 200.0, "finish_reason": "stop", "t": 0.31},
            {
                "event": "turn_end",
                "turn": 1,
                "commands": [["OK", "move_to 0 0", "ok"]],
            },
            {"event": "session_end", "elapsed_s": 0.35, "t": 0.36},
        ]
        with tempfile.TemporaryDirectory() as temp:
            run_dir = Path(temp)
            (run_dir / "events.jsonl").write_text(
                "\n".join(json.dumps(event) for event in events) + "\n", encoding="utf-8"
            )
            result = {
                "suite": "libero_object",
                "task_id": 0,
                "language": "test",
                "init_state": 0,
                "success": True,
                "status": "done",
                "turns": 1,
                "commands": 1,
                "denied": 0,
                "errors": 0,
                "elapsed_s": 0.35,
                "setup_s": 0.1,
                "usage": {"input_tokens": 10, "output_tokens": 5, "total_tokens": 15},
                "provider_name": "demo:auto",
                "run_dir": str(run_dir),
            }
            report = {"results": [result]}
            refreshed = refresh_report(report)
        self.assertEqual(refreshed, 1)
        self.assertEqual(report["metrics"]["cases"], 1)
        self.assertEqual(report["metrics"]["successes"], 1)
        self.assertEqual(report["results"][0]["timings"]["model_requests"], 1)
        self.assertEqual(report["results"][0]["timings"]["finish_reason_counts"], {"stop": 1})
        self.assertEqual(report["results"][0]["trace"][0]["command"], "move_to 0 0")
        self.assertEqual(report["summary"]["cases"], 1)


if __name__ == "__main__":
    unittest.main()
