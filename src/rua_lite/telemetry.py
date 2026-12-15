"""Run directories, append-only JSONL event logs and replay helpers.

Every run gets its own directory::

    runs/20261215-231500-pick-up-the-red-cube/
        task.txt
        events.jsonl   # every model chunk, gate verdict, action and observation
        summary.json   # written when the run ends
        frames/        # camera frames saved by the robot adapter, if any

The log is local and opt-in by location only: nothing is sent anywhere.
"""

from __future__ import annotations

import json
import os
import platform
import re
import sys
import threading
import time
import unicodedata
from collections.abc import Iterable
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .redact import env_secrets, scrub
from .version import __version__


def slugify(text: str, max_len: int = 36) -> str:
    normalized = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode("ascii")
    words = re.findall(r"[a-z0-9]+", normalized.lower())
    slug = "-".join(words)[:max_len].strip("-")
    return slug or "task"


def find_runs_root() -> Path:
    return Path(os.environ.get("RUA_LITE_RUNS", "runs"))


def latest_run(runs_root: Path) -> Path | None:
    if not runs_root.is_dir():
        return None
    candidates = [p for p in runs_root.iterdir() if p.is_dir() and (p / "events.jsonl").is_file()]
    if not candidates:
        return None
    return max(candidates, key=lambda p: p.stat().st_mtime)


def read_events(run_dir: Path) -> list[dict[str, Any]]:
    path = run_dir / "events.jsonl"
    events: list[dict[str, Any]] = []
    if not path.is_file():
        return events
    with path.open("r", encoding="utf-8", errors="replace") as handle:
        for line in handle:
            line = line.strip()
            if not line:
                continue
            try:
                event = json.loads(line)
            except json.JSONDecodeError:
                # A crash may leave a partial final line; the rest is still useful.
                continue
            if isinstance(event, dict):
                events.append(event)
    return events


def read_summary(run_dir: Path) -> dict[str, Any] | None:
    path = run_dir / "summary.json"
    if not path.is_file():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    return data if isinstance(data, dict) else None


class RunRecorder:
    """Create a run directory and append redacted events to ``events.jsonl``."""

    def __init__(
        self,
        *,
        task: str,
        meta: dict[str, Any] | None = None,
        runs_dir: str | Path | None = None,
        run_dir: str | Path | None = None,
        secrets: Iterable[str] = (),
    ) -> None:
        self.task = task
        self.meta = dict(meta or {})
        self._extra_secrets = [s for s in secrets if isinstance(s, str) and len(s) >= 4]
        self._lock = threading.Lock()
        self._closed = False
        self._t0 = time.monotonic()
        self._seq = 0
        self._started = datetime.now(timezone.utc)
        self.run_dir = self._make_run_dir(runs_dir, run_dir)
        self.frames_dir = self.run_dir / "frames"
        self.frames_dir.mkdir(parents=True, exist_ok=True)
        (self.run_dir / "task.txt").write_text(task + "\n", encoding="utf-8")
        self.events_path = self.run_dir / "events.jsonl"
        self._file = self.events_path.open("a", encoding="utf-8", newline="\n")
        self.emit(
            "session_start",
            task=task,
            meta=self.meta,
            python=sys.version.split()[0],
            platform=platform.platform(),
            rua_lite=__version__,
        )

    def _make_run_dir(self, runs_dir: str | Path | None, run_dir: str | Path | None) -> Path:
        if run_dir is not None:
            path = Path(run_dir).expanduser()
            if (path / "events.jsonl").exists():
                raise FileExistsError(f"run directory already contains a run: {path}")
            path.mkdir(parents=True, exist_ok=True)
            return path
        root = Path(runs_dir) if runs_dir is not None else find_runs_root()
        root = root.expanduser()
        root.mkdir(parents=True, exist_ok=True)
        stamp = self._started.astimezone().strftime("%Y%m%d-%H%M%S")
        base = f"{stamp}-{slugify(self.task)}"
        for attempt in range(1000):
            name = base if attempt == 0 else f"{base}-{attempt + 1}"
            candidate = root / name
            try:
                candidate.mkdir()
                return candidate
            except FileExistsError:
                continue
        raise RuntimeError("could not allocate a unique run directory")

    # -- event log -------------------------------------------------------
    def _secrets(self) -> list[str]:
        return self._extra_secrets + env_secrets()

    def emit(self, name: str, **fields: Any) -> dict[str, Any]:
        with self._lock:
            if self._closed:
                return {}
            self._seq += 1
            event: dict[str, Any] = {
                "seq": self._seq,
                "t": round(time.monotonic() - self._t0, 6),
                "time": datetime.now(timezone.utc).isoformat(timespec="milliseconds"),
                "event": name,
            }
            event.update(scrub(fields, self._secrets()))
            try:
                line = json.dumps(event, ensure_ascii=False, separators=(",", ":"), default=str)
            except (TypeError, ValueError):
                line = json.dumps({"seq": self._seq, "event": name, "error": "unserializable fields"})
            self._file.write(line + "\n")
            self._file.flush()
            return event

    def write_summary(self, result: dict[str, Any]) -> Path:
        payload = {
            "version": 1,
            "task": self.task,
            "meta": self.meta,
            "result": result,
            "finished_at": datetime.now(timezone.utc).isoformat(timespec="milliseconds"),
        }
        payload = scrub(payload, self._secrets())
        path = self.run_dir / "summary.json"
        text = json.dumps(payload, ensure_ascii=False, indent=2, default=str) + "\n"
        tmp = path.with_suffix(".json.tmp")
        tmp.write_text(text, encoding="utf-8")
        tmp.replace(path)
        return path

    def close(self) -> None:
        with self._lock:
            if not self._closed:
                self._closed = True
                try:
                    self._file.flush()
                finally:
                    self._file.close()

    def __enter__(self) -> RunRecorder:
        return self

    def __exit__(self, *exc_info: object) -> None:
        self.close()


__all__ = [
    "RunRecorder",
    "find_runs_root",
    "latest_run",
    "read_events",
    "read_summary",
    "slugify",
]
