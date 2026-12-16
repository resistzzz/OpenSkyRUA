"""Offline tests for the LIBERO Engine-vs-Live comparison helper."""

from __future__ import annotations

import importlib.util
import sys
import unittest
from pathlib import Path

_PATH = Path(__file__).resolve().parents[1] / "benchmarks" / "libero" / "compare_runtimes.py"
_SPEC = importlib.util.spec_from_file_location("rua_lite_libero_compare_test", _PATH)
assert _SPEC is not None and _SPEC.loader is not None
_MODULE = importlib.util.module_from_spec(_SPEC)
sys.modules[_SPEC.name] = _MODULE
_SPEC.loader.exec_module(_MODULE)

compare_reports = _MODULE.compare_reports


def _report(runtime: str, *, provider: str = "demo:auto") -> dict:
    return {
        "suite": "libero_object",
        "task_ids": [0],
        "init_states": [0, 1],
        "env_seed": 0,
        "provider": provider,
        "runtime": runtime,
        "observe_interval_s": 0.5 if runtime == "live" else None,
        "max_turns": 8,
        "max_commands": 30,
        "max_seconds": 120.0,
        "max_tokens": 2048,
        "temperature": 0.0,
        "vision": False,
        "libero_mode": "source",
        "instruction_source": "task",
        "wall_clock_s": 10.0,
        "results": [
            {
                "suite": "libero_object",
                "task_id": 0,
                "init_state": 0,
                "success": True,
                "status": "done",
                "elapsed_s": 2.0,
                "setup_s": 3.0,
                "turns": 2,
                "commands": 4,
                "env_steps": 100,
                "denied": 0,
                "errors": 0,
                "provider_name": provider,
                "usage": {"total_tokens": 0},
                "timings": {"observations": 2, "gate_checks": 2},
            },
            {
                "suite": "libero_object",
                "task_id": 0,
                "init_state": 1,
                "success": False,
                "status": "done",
                "elapsed_s": 4.0,
                "setup_s": 3.0,
                "turns": 3,
                "commands": 6,
                "env_steps": 160,
                "denied": 0,
                "errors": 0,
                "provider_name": provider,
                "usage": {"total_tokens": 0},
                "timings": {"observations": 3, "gate_checks": 3},
            },
        ],
    }


class CompareRuntimesTests(unittest.TestCase):
    def test_compare_reports(self):
        markdown = compare_reports(_report("engine"), _report("live"))
        self.assertIn("# LIBERO runtime comparison", markdown)
        self.assertIn("No operator directives were injected", markdown)
        self.assertIn("1/2 (50.0%;", markdown)
        self.assertIn("Paired outcomes", markdown)
        self.assertIn("Live - Engine", markdown)
        self.assertIn("| 0 | 0 | true | true | 2.000 | 2.000 | 0.000 |", markdown)

    def test_compare_rejects_different_providers(self):
        with self.assertRaisesRegex(ValueError, "different protocols"):
            compare_reports(_report("engine"), _report("live", provider="deepseek:deepseek-flash"))


if __name__ == "__main__":
    unittest.main()
