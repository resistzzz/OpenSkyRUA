"""Replay formatting tests."""

from __future__ import annotations

import os
import time
import unittest
from pathlib import Path

from rua_lite.providers.demo import DemoProvider
from rua_lite.replay import format_replay, resolve_run_dir
from rua_lite.types import RuaError
from tests.helpers import Harness, ScriptedProvider


class ReplayTests(unittest.TestCase):
    def test_format_contains_core_sections(self):
        provider = ScriptedProvider(["move_to 0.1 0.0\n", 'done "ok"\n'])
        with Harness(provider) as h:
            result = h.run()
            self.assertEqual(result.status, "done")
            text = format_replay(h.run_dir)
            self.assertIn("OpenSkyRUA replay", text)
            self.assertIn("status:   done", text)
            self.assertIn("Model turns", text)
            self.assertIn("Robot commands", text)
            self.assertIn("OK", text)
            self.assertIn("move_to 0.1 0", text)
            self.assertIn("moved to (0.100, 0.000)", text)
            self.assertIn("Clocks", text)
            self.assertIn("Final observation", text)
            self.assertIn("robot at", text)
            self.assertIn("output -", text)  # no usage data was reported

    def test_format_uses_summary_even_without_final_session_event(self):
        provider = ScriptedProvider(['done "finished"\n'])
        with Harness(provider) as h:
            h.run()
            summary_path = h.run_dir / "summary.json"
            events_path = h.run_dir / "events.jsonl"
            events = [event for event in events_path.read_text(encoding="utf-8").splitlines() if '"session_end"' not in event]
            events_path.write_text("\n".join(events) + "\n", encoding="utf-8")
            summary_path.unlink()
            text = format_replay(h.run_dir)
            self.assertIn("status:   done", text)
            self.assertIn("finished", text)

    def test_truncated_jsonl_line_is_ignored(self):
        provider = ScriptedProvider(['done "finished"\n'])
        with Harness(provider) as h:
            h.run()
            h.recorder.close()  # type: ignore[union-attr]
            with (h.run_dir / "events.jsonl").open("a", encoding="utf-8") as handle:
                handle.write('{"seq": 999, "event": "partial"\n')
            text = format_replay(h.run_dir)
            self.assertIn("status:   done", text)

    def test_missing_run_data_is_an_error(self):
        with self.assertRaises(RuaError):
            format_replay(Path("does-not-exist-anywhere"))


class ResolveRunTests(unittest.TestCase):
    def test_latest_run_is_selected(self):
        with Harness(ScriptedProvider(['done "one"\n'])) as h:
            h.run()
            runs = h.root / "runs"
            first = h.run_dir
            time.sleep(0.02)
            other = runs / "manual-newer"
            other.mkdir()
            (other / "events.jsonl").write_text("", encoding="utf-8")
            newer = other.stat().st_mtime + 5
            os.utime(other, (newer, newer))
            self.assertEqual(resolve_run_dir(None, runs), other)
            self.assertEqual(resolve_run_dir(str(first), runs), first)
            self.assertEqual(resolve_run_dir(str(first / "events.jsonl"), runs), first)

    def test_no_runs_and_missing_root(self):
        with Harness(ScriptedProvider(['done "one"\n'])) as h:
            h.run()
            empty = h.root / "empty"
            empty.mkdir()
            with self.assertRaises(RuaError):
                resolve_run_dir(None, empty)
            with self.assertRaises(RuaError):
                resolve_run_dir(None, h.root / "missing")

    def test_demo_run_replay_shows_frames(self):
        with Harness(DemoProvider()) as h:
            result = h.run()
            self.assertEqual(result.status, "done")
            # Harness uses the simulator without rendering by default, so there
            # are no frames; the replay should still work.
            text = format_replay(h.run_dir)
            self.assertNotIn("Frames", text)
            self.assertIn("robot commands: 7", text)


if __name__ == "__main__":
    unittest.main()
