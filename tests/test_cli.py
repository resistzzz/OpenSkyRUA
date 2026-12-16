"""End-to-end command-line tests (subprocess based)."""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from rua_lite import __version__
from tests.helpers import DEFAULT_TASK, REPO_ROOT, SIM_BRIDGE, child_env


def run_cli(*args: str, timeout: float = 90.0, env: dict[str, str] | None = None) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, "-m", "rua_lite", *args],
        input="",
        text=True,
        encoding="utf-8",
        errors="replace",
        capture_output=True,
        timeout=timeout,
        env=env or child_env(),
    )


def first_run_dir(runs_dir: str) -> Path:
    candidates = [p for p in Path(runs_dir).iterdir() if p.is_dir() and (p / "summary.json").is_file()]
    if not candidates:
        raise AssertionError(f"no completed run under {runs_dir}")
    return candidates[0]


class CliBasicsTests(unittest.TestCase):
    def test_version(self):
        completed = run_cli("--version")
        self.assertEqual(completed.returncode, 0, completed.stderr)
        self.assertIn(f"OpenSkyRUA {__version__} (CLI: rualite)", completed.stdout)

    def test_run_help_has_examples(self):
        completed = run_cli("run", "--help")
        self.assertEqual(completed.returncode, 0, completed.stderr)
        self.assertIn("--provider", completed.stdout)
        self.assertIn("--robot-cmd", completed.stdout)
        self.assertIn("--live", completed.stdout)

    def test_unknown_provider_fails_cleanly(self):
        completed = run_cli("run", "task", "--provider", "no-such-provider:model")
        self.assertEqual(completed.returncode, 1)
        self.assertIn("unknown provider", completed.stderr)
        self.assertNotIn("Traceback", completed.stderr)

    def test_missing_api_key_fails_cleanly(self):
        env = child_env()
        env.pop("OPENAI_API_KEY", None)
        completed = run_cli("run", "task", "--provider", "openai:gpt-x", "--no-render", env=env)
        self.assertEqual(completed.returncode, 1)
        self.assertIn("OPENAI_API_KEY", completed.stderr)
        self.assertNotIn("Traceback", completed.stderr)


class CliDemoTests(unittest.TestCase):
    def test_demo_then_replay(self):
        with tempfile.TemporaryDirectory(prefix="rua-lite-cli-") as tmp:
            completed = run_cli("demo", "--runs-dir", tmp, "--no-render")
            self.assertEqual(completed.returncode, 0, completed.stdout + completed.stderr)
            self.assertIn("offline demo", completed.stdout)
            self.assertIn("result: done", completed.stdout)
            self.assertIn("Placed red cube in drop zone", completed.stdout)
            self.assertNotIn("Traceback", completed.stderr)
            run_dir = first_run_dir(tmp)
            summary = json.loads((run_dir / "summary.json").read_text(encoding="utf-8"))
            self.assertEqual(summary["result"]["status"], "done")
            self.assertEqual(summary["result"]["mode"], "live")
            self.assertEqual(summary["result"]["commands"], 7)
            self.assertTrue((run_dir / "events.jsonl").is_file())
            self.assertTrue((run_dir / "system_prompt.txt").is_file())

            replayed = run_cli("replay", "--runs-dir", tmp)
            self.assertEqual(replayed.returncode, 0, replayed.stderr)
            self.assertIn("OpenSkyRUA replay", replayed.stdout)
            self.assertIn("status:   done", replayed.stdout)
            self.assertIn("Robot commands", replayed.stdout)
            self.assertIn("Clocks", replayed.stdout)

    def test_demo_task_override(self):
        with tempfile.TemporaryDirectory(prefix="rua-lite-cli-") as tmp:
            completed = run_cli(
                "demo",
                "Pick up the blue cube and place it in the drop zone.",
                "--runs-dir",
                tmp,
                "--no-render",
            )
            self.assertEqual(completed.returncode, 0, completed.stdout + completed.stderr)
            self.assertIn("Placed blue cube in drop zone", completed.stdout)

    def test_demo_with_example_world(self):
        with tempfile.TemporaryDirectory(prefix="rua-lite-cli-") as tmp:
            world = REPO_ROOT / "examples" / "worlds" / "warehouse.json"
            completed = run_cli("demo", "--scene", str(world), "--runs-dir", tmp, "--no-render")
            self.assertEqual(completed.returncode, 0, completed.stdout + completed.stderr)
            self.assertIn("result: done", completed.stdout)
            self.assertIn("red crate", completed.stdout)
            self.assertIn("shipping zone", completed.stdout)

    def test_demo_unsupported_task_is_an_answer_not_a_crash(self):
        with tempfile.TemporaryDirectory(prefix="rua-lite-cli-") as tmp:
            completed = run_cli("demo", "Do a backflip.", "--runs-dir", tmp, "--no-render")
            self.assertEqual(completed.returncode, 0, completed.stdout + completed.stderr)
            self.assertIn("result: answered", completed.stdout)
            self.assertIn("demo planner can handle", completed.stdout)


class CliRunTests(unittest.TestCase):
    def test_run_defaults_to_dry_run(self):
        with tempfile.TemporaryDirectory(prefix="rua-lite-cli-") as tmp:
            completed = run_cli(
                "run",
                DEFAULT_TASK,
                "--provider",
                "demo",
                "--runs-dir",
                tmp,
                "--no-render",
            )
            self.assertEqual(completed.returncode, 0, completed.stdout + completed.stderr)
            self.assertIn("result: dry_run", completed.stdout)
            self.assertIn("nothing was actuated", completed.stdout)
            run_dir = first_run_dir(tmp)
            summary = json.loads((run_dir / "summary.json").read_text(encoding="utf-8"))
            self.assertEqual(summary["result"]["mode"], "dry-run")
            # The scripted planner's first reply is two moves + gripper close;
            # the dry-run ends after that plan without a second planning turn.
            self.assertEqual(summary["result"]["commands"], 3)
            self.assertEqual(summary["result"]["status"], "dry_run")

    def test_run_live_through_bridge(self):
        with tempfile.TemporaryDirectory(prefix="rua-lite-cli-") as tmp:
            command = f'"{sys.executable}" "{SIM_BRIDGE}" --no-render'
            completed = run_cli(
                "run",
                DEFAULT_TASK,
                "--provider",
                "demo",
                "--robot-cmd",
                command,
                "--live",
                "--runs-dir",
                tmp,
            )
            self.assertEqual(completed.returncode, 0, completed.stdout + completed.stderr)
            self.assertIn("external robot bridge", completed.stdout + completed.stderr)
            self.assertIn("result: done", completed.stdout)
            run_dir = first_run_dir(tmp)
            summary = json.loads((run_dir / "summary.json").read_text(encoding="utf-8"))
            self.assertEqual(summary["result"]["status"], "done")
            self.assertEqual(
                summary["result"]["final_observation"]["payload"]["state"]["objects_in_zones"]["red_cube"],
                ["drop_zone"],
            )


class CliLiveTests(unittest.TestCase):
    def test_live_help_documents_session_controls(self):
        completed = run_cli("live", "--help")
        self.assertEqual(completed.returncode, 0, completed.stderr)
        self.assertIn("full-duplex Live session", completed.stdout)
        self.assertIn("--observe-interval", completed.stdout)
        self.assertIn("--no-stdin", completed.stdout)
        self.assertIn("--live", completed.stdout)

    def test_live_defaults_to_dry_run(self):
        with tempfile.TemporaryDirectory(prefix="rua-lite-cli-") as tmp:
            completed = run_cli(
                "live",
                DEFAULT_TASK,
                "--provider",
                "demo",
                "--runs-dir",
                tmp,
                "--no-render",
            )
            self.assertEqual(completed.returncode, 0, completed.stdout + completed.stderr)
            self.assertIn("result: dry_run", completed.stdout)
            run_dir = first_run_dir(tmp)
            summary = json.loads((run_dir / "summary.json").read_text(encoding="utf-8"))
            self.assertEqual(summary["meta"]["runtime"], "full-duplex")
            self.assertEqual(summary["result"]["status"], "dry_run")

    def test_live_demo_executes_and_records_the_session(self):
        with tempfile.TemporaryDirectory(prefix="rua-lite-cli-") as tmp:
            completed = run_cli(
                "live",
                DEFAULT_TASK,
                "--provider",
                "demo",
                "--live",
                "--runs-dir",
                tmp,
                "--no-render",
                "--max-seconds",
                "20",
            )
            self.assertEqual(completed.returncode, 0, completed.stdout + completed.stderr)
            self.assertIn("result: done", completed.stdout)
            self.assertIn("Placed red cube in drop zone", completed.stdout)
            self.assertIn("session: full-duplex Live", completed.stdout)
            run_dir = first_run_dir(tmp)
            summary = json.loads((run_dir / "summary.json").read_text(encoding="utf-8"))
            self.assertEqual(summary["result"]["status"], "done")
            self.assertEqual(summary["result"]["mode"], "live")
            self.assertEqual(summary["result"]["commands"], 7)
            self.assertEqual(summary["meta"]["runtime"], "full-duplex")
            events_text = (run_dir / "events.jsonl").read_text(encoding="utf-8")
            self.assertIn('"event":"duplex_start"', events_text)
            self.assertIn('"event":"model_request"', events_text)


class CliDoctorTests(unittest.TestCase):
    def test_doctor_default_and_demo(self):
        completed = run_cli("doctor")
        self.assertEqual(completed.returncode, 0, completed.stdout + completed.stderr)
        self.assertIn("describe: sim://tabletop", completed.stdout)
        self.assertIn("all required checks passed", completed.stdout)
        completed = run_cli("doctor", "--provider", "demo")
        self.assertEqual(completed.returncode, 0, completed.stdout + completed.stderr)
        self.assertIn("demo:auto", completed.stdout)
        self.assertIn("vendor demo", completed.stdout)

    def test_doctor_missing_key_fails(self):
        env = child_env()
        env.pop("OPENAI_API_KEY", None)
        completed = run_cli("doctor", "--provider", "openai:gpt-x", "--no-robot", env=env)
        self.assertEqual(completed.returncode, 1)
        self.assertIn("OPENAI_API_KEY", completed.stdout)
        self.assertIn("check(s) failed", completed.stdout)


if __name__ == "__main__":
    unittest.main()
