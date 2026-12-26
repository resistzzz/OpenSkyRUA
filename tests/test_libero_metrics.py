"""Tests for the optional LIBERO metrics module (pure stdlib, no LIBERO)."""

from __future__ import annotations

import importlib.util
import json
import sys
import tempfile
import unittest
from pathlib import Path

_PATH = Path(__file__).resolve().parents[1] / "benchmarks" / "libero" / "metrics.py"
_SPEC = importlib.util.spec_from_file_location("rua_lite_libero_metrics_test", _PATH)
assert _SPEC is not None and _SPEC.loader is not None
_MODULE = importlib.util.module_from_spec(_SPEC)
sys.modules[_SPEC.name] = _MODULE
_SPEC.loader.exec_module(_MODULE)

aggregate_results = _MODULE.aggregate_results
collect_timings = _MODULE.collect_timings
percentile = _MODULE.percentile
render_markdown = _MODULE.render_markdown
wilson_interval = _MODULE.wilson_interval


class MetricsTests(unittest.TestCase):
    def _case(self, *, success: bool, status: str = "done", task_id: int = 0, init_state: int = 0) -> dict:
        return {
            "suite": "libero_object",
            "task_id": task_id,
            "language": "pick up the test object",
            "init_state": init_state,
            "success": success,
            "status": status,
            "turns": 3,
            "commands": 4,
            "env_steps": 100,
            "denied": 0,
            "errors": 0,
            "elapsed_s": 5.0,
            "setup_s": 2.0,
            "provider_name": "deepseek:deepseek-flash",
            "usage": {"input_tokens": 1000, "output_tokens": 100, "total_tokens": 1100},
            "timings": {
                "provider_latency_ms": [1000.0, 500.0],
                "first_token_ms": [300.0, 200.0],
                "action_latency_ms": [250.0],
                "observation_capture_ms": [50.0],
                "gate_latency_ms": [1.0],
                "finish_reason_counts": {"stop": 2},
                "output_limit_hits": 0,
                "provider_request_s": 1.5,
                "provider_window_s": 1.5,
                "provider_only_s": 1.3,
                "provider_harness_overlap_s": 0.2,
                "harness_union_s": 0.301,
                "harness_only_s": 0.101,
                "unaccounted_s": 3.399,
                "engine_s": 5.0,
                "action_s": 0.25,
                "action_active_s": 0.25,
                "provider_action_overlap_s": 0.15,
                "observation_s": 0.05,
                "observation_active_s": 0.05,
                "provider_observation_overlap_s": 0.05,
                "gate_s": 0.001,
                "gate_active_s": 0.001,
                "model_requests": 2,
                "model_responses": 2,
                "model_errors": 0,
                "actions": 4,
                "failed_actions": 0,
                "observations": 3,
                "observe_requests": 1,
                "gate_checks": 4,
                "gate_verdicts": {"allow": 4},
            },
        }

    def test_percentile_and_wilson_interval(self):
        self.assertEqual(percentile([1, 2, 3, 4], 50), 2.5)
        self.assertEqual(percentile([], 50), None)
        low, high = wilson_interval(6, 6)
        self.assertGreater(low, 0.5)
        self.assertLessEqual(high, 1.0)
        self.assertEqual(wilson_interval(0, 0), [None, None])

    def test_collect_timings_from_events(self):
        events = [
            {"event": "model_request", "turn": 1, "t": 0.1},
            {"event": "verdict", "turn": 1, "gate_ms": 2.0, "verdict": "allow", "t": 0.1},
            {"event": "action", "turn": 1, "ms": 300.0, "ok": True, "t": 0.4},
            {"event": "observation", "capture_ms": 20.0, "t": 0.45},
            {"event": "model_response", "latency_ms": 500.0, "first_token_ms": 200.0, "t": 0.6, "finish_reason": "stop"},
            {"event": "turn_end", "turn": 1, "t": 0.45, "commands": [["OK", "move_to 0 0", "ok"], ["OBSERVED", "observe", "ok"]]},
            {"event": "session_end", "elapsed_s": 0.8, "t": 0.8},
        ]
        with tempfile.TemporaryDirectory() as temp:
            run_dir = Path(temp)
            (run_dir / "events.jsonl").write_text(
                "\n".join(json.dumps(event) for event in events) + "\n", encoding="utf-8"
            )
            timing = collect_timings(run_dir)
        self.assertEqual(timing["model_requests"], 1)
        self.assertEqual(timing["model_responses"], 1)
        self.assertEqual(timing["observations"], 1)
        self.assertEqual(timing["observe_requests"], 1)
        self.assertEqual(timing["gate_checks"], 1)
        self.assertEqual(timing["gate_verdicts"], {"allow": 1})
        self.assertEqual(timing["finish_reason_counts"], {"stop": 1})
        self.assertEqual(timing["output_limit_hits"], 0)
        self.assertAlmostEqual(timing["provider_request_s"], 0.5)
        self.assertAlmostEqual(timing["provider_window_s"], 0.5)
        self.assertAlmostEqual(timing["provider_only_s"], 0.18)
        self.assertAlmostEqual(timing["provider_harness_overlap_s"], 0.32)
        self.assertAlmostEqual(timing["harness_union_s"], 0.322)
        self.assertAlmostEqual(timing["harness_only_s"], 0.002)
        self.assertAlmostEqual(timing["action_s"], 0.3)
        self.assertAlmostEqual(timing["provider_action_overlap_s"], 0.3)
        self.assertAlmostEqual(timing["observation_s"], 0.02)
        self.assertAlmostEqual(timing["gate_s"], 0.002)
        self.assertAlmostEqual(timing["unaccounted_s"], 0.298)
        self.assertGreaterEqual(timing["unaccounted_s"], 0.0)

    def test_wall_buckets_start_at_engine_start(self):
        # The recorder is created before the provider and engine.
        events = [
            {"event": "session_start", "t": 0.125},
            {"event": "engine_start", "t": 2.0},
            {"event": "model_request", "turn": 1, "t": 2.125},
            {"event": "action", "ms": 250.0, "ok": True, "t": 2.5},
            {"event": "model_response", "turn": 1, "latency_ms": 500.0, "t": 2.625},
            {"event": "observation", "capture_ms": 250.0, "t": 2.75},
            {"event": "session_end", "elapsed_s": 0.875, "t": 2.875},
        ]
        with tempfile.TemporaryDirectory() as temp:
            run_dir = Path(temp)
            (run_dir / "events.jsonl").write_text(
                "\n".join(json.dumps(event) for event in events) + "\n", encoding="utf-8"
            )
            timing = collect_timings(run_dir)
            clipped = collect_timings(run_dir, engine_s=0.625)
        self.assertEqual(timing["provider_window_s"], 0.5)
        self.assertEqual(timing["provider_only_s"], 0.125)
        self.assertEqual(timing["provider_harness_overlap_s"], 0.375)
        self.assertEqual(timing["harness_only_s"], 0.125)
        self.assertEqual(timing["unaccounted_s"], 0.25)
        self.assertEqual(clipped["observation_active_s"], 0.125)
        self.assertEqual(clipped["observation_s"], 0.25)

    def test_output_limit_counting(self):
        events = [
            {"event": "model_request", "turn": 1, "t": 0.1},
            {"event": "model_response", "latency_ms": 100.0, "t": 0.2, "finish_reason": "length"},
            {"event": "session_end", "elapsed_s": 0.25, "t": 0.25},
        ]
        with tempfile.TemporaryDirectory() as temp:
            run_dir = Path(temp)
            (run_dir / "events.jsonl").write_text(
                "\n".join(json.dumps(event) for event in events) + "\n", encoding="utf-8"
            )
            timing = collect_timings(run_dir)
        self.assertEqual(timing["finish_reason_counts"], {"length": 1})
        self.assertEqual(timing["output_limit_hits"], 1)
        case = self._case(success=True)
        case["timings"]["finish_reason_counts"] = {"length": 1}
        case["timings"]["output_limit_hits"] = 1
        metrics = aggregate_results([case])
        self.assertEqual(metrics["timings"]["output_limit_cases"], 1)
        self.assertEqual(metrics["timings"]["output_limit_hits"], 1)

    def test_aggregate_results(self):
        results = [self._case(success=True), self._case(success=True, init_state=1), self._case(success=False, status="done")]
        metrics = aggregate_results(results)
        self.assertEqual(metrics["cases"], 3)
        self.assertEqual(metrics["tasks"], 1)
        self.assertEqual(metrics["successes"], 2)
        self.assertAlmostEqual(metrics["success_rate"], 2 / 3, places=3)
        self.assertEqual(metrics["engine_status_counts"], {"done": 3})
        self.assertEqual(metrics["task_failures_after_done"], 1)
        self.assertEqual(metrics["timings"]["model_requests"], 6)
        self.assertEqual(metrics["timings"]["model_responses"], 6)
        self.assertEqual(metrics["reliability"]["gate_verdicts"], {"allow": 12})
        self.assertEqual(metrics["usage"]["total_tokens_total"], 3300)
        self.assertAlmostEqual(metrics["timings"]["provider_window_s_total"], 4.5)
        self.assertAlmostEqual(metrics["timings"]["provider_only_s_total"], 3.9)
        self.assertAlmostEqual(metrics["timings"]["provider_harness_overlap_s_total"], 0.6)
        self.assertAlmostEqual(metrics["timings"]["harness_only_s_total"], 0.303)
        self.assertAlmostEqual(metrics["timings"]["harness_union_s_total"], 0.903)
        self.assertAlmostEqual(metrics["timings"]["provider_only_share"], 0.26)
        self.assertAlmostEqual(metrics["timings"]["provider_harness_overlap_share"], 0.04)
        self.assertAlmostEqual(metrics["timings"]["action_overlap_ratio"], 0.6)
        self.assertAlmostEqual(metrics["timings"]["observation_overlap_ratio"], 1.0)
        self.assertEqual(metrics["timings"]["finish_reason_counts"], {"stop": 6})
        self.assertEqual(metrics["timings"]["output_limit_cases"], 0)
        self.assertEqual(len(metrics["per_task"]), 1)
        self.assertEqual(metrics["per_task"][0]["successes"], 2)
        self.assertEqual(len(metrics["per_init_state"]), 2)

    def test_markdown_report(self):
        report = {
            "generated_at": "2026-12-16T00:00:00+00:00",
            "provider": "deepseek:deepseek-flash",
            "max_turns": 8,
            "max_commands": 30,
            "max_seconds": 300,
            "max_tokens": 2048,
            "results": [self._case(success=True)],
        }
        report["metrics"] = aggregate_results(report["results"])
        markdown = render_markdown(report)
        self.assertIn("# OpenSkyRUA × LIBERO evaluation", markdown)
        self.assertIn("LIBERO task success: 1/1", markdown)
        self.assertIn("## Timing and concurrency", markdown)


if __name__ == "__main__":
    unittest.main()
