"""Robot adapter that talks to an external process over newline-delimited JSON.

The bridge protocol is intentionally tiny::

    -> {"id": 1, "method": "describe", "params": {}}
    <- {"id": 1, "result": {"name": "my-robot", "capabilities": [...], ...}}

    -> {"id": 2, "method": "observe", "params": {}}
    <- {"id": 2, "result": {"pose": {...}, "state": {...}, ...}}

    -> {"id": 3, "method": "act", "params": {"command": "move_to", "args": {"x": 0.1, "y": 0.0}}}
    <- {"id": 3, "result": {"ok": true, "message": "...", "pose": {...}}}

A failed request is answered with ``{"id": N, "error": "..."}``.  The child
process owns the hardware (or a simulator) and must do its own limit checks.
It should write protocol lines to stdout and logs to stderr.
"""

from __future__ import annotations

import json
import os
import queue
import shlex
import subprocess
import threading
import time
from collections.abc import Mapping, Sequence
from typing import Any

from ..types import ActionResult, Observation, ProtocolError, RobotError, RobotSpec
from .base import BaseAdapter


def split_command(command: str | Sequence[str]) -> list[str]:
    """Split a user-supplied robot command string the way a shell would.

    On Windows, backslashes in paths must survive, so the POSIX splitter is
    not used there; surrounding double quotes are removed from tokens instead.
    """
    if isinstance(command, (list, tuple)):
        parts = [str(part) for part in command]
    elif isinstance(command, str):
        text = command.strip()
        if not text:
            raise RobotError("robot command is empty")
        if os.name == "nt":
            parts = shlex.split(text, posix=False)
            parts = [part[1:-1] if len(part) >= 2 and part[0] == part[-1] == '"' else part for part in parts]
        else:
            parts = shlex.split(text)
    else:
        raise RobotError("robot command must be a string or a list of strings")
    if not parts:
        raise RobotError("robot command is empty")
    return parts


class BridgeAdapter(BaseAdapter):
    """Launch ``command`` and speak the OpenSkyRUA bridge protocol to it."""

    def __init__(
        self,
        command: str | Sequence[str],
        *,
        describe_timeout_s: float = 15.0,
        observe_timeout_s: float = 30.0,
        act_timeout_s: float = 180.0,
        close_timeout_s: float = 2.0,
        cwd: str | None = None,
    ) -> None:
        args = split_command(command)
        env = os.environ.copy()
        # The bridge wire format is UTF-8; make Python child processes follow
        # it even if the parent shell has a legacy locale encoding.
        env["PYTHONUNBUFFERED"] = "1"
        env["PYTHONIOENCODING"] = "utf-8"
        try:
            self._proc = subprocess.Popen(
                args,
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=None,
                text=True,
                encoding="utf-8",
                errors="replace",
                bufsize=1,
                cwd=cwd,
                env=env,
            )
        except OSError as exc:
            raise RobotError(f"could not start robot bridge {args[0]!r}: {exc}") from exc
        self._args = args
        self._describe_timeout_s = float(describe_timeout_s)
        self._observe_timeout_s = float(observe_timeout_s)
        self._act_timeout_s = float(act_timeout_s)
        self._close_timeout_s = float(close_timeout_s)
        self._lock = threading.RLock()
        self._queue: queue.Queue[str | None] = queue.Queue()
        self._next_id = 0
        self._closed = False
        self._spec: RobotSpec | None = None
        self._reader = threading.Thread(target=self._read_stdout, name="rua-lite-bridge-reader", daemon=True)
        self._reader.start()

    # -- protocol --------------------------------------------------------
    def _read_stdout(self) -> None:
        stream = self._proc.stdout
        try:
            if stream is not None:
                for line in stream:
                    self._queue.put(line)
        except Exception:
            pass
        finally:
            self._queue.put(None)

    def _request_locked(self, method: str, params: Mapping[str, Any], timeout_s: float) -> Any:
        if self._closed:
            raise RobotError("robot bridge is closed")
        returncode = self._proc.poll()
        if returncode is not None:
            raise RobotError(f"robot bridge exited with code {returncode}")
        self._next_id += 1
        request_id = self._next_id
        request = {"id": request_id, "method": method, "params": dict(params)}
        try:
            assert self._proc.stdin is not None
            self._proc.stdin.write(json.dumps(request, ensure_ascii=True, separators=(",", ":")) + "\n")
            self._proc.stdin.flush()
        except (BrokenPipeError, OSError, ValueError) as exc:
            raise RobotError(f"could not write to robot bridge: {exc}") from exc
        deadline = time.monotonic() + timeout_s
        while True:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise RobotError(f"robot bridge did not answer {method!r} within {timeout_s:g}s")
            try:
                line = self._queue.get(timeout=remaining)
            except queue.Empty:
                raise RobotError(f"robot bridge did not answer {method!r} within {timeout_s:g}s") from None
            if line is None:
                code = self._proc.poll()
                suffix = f" (exit code {code})" if code is not None else ""
                raise RobotError(f"robot bridge closed its output during {method!r}{suffix}")
            text = line.strip()
            if not text:
                continue
            try:
                response = json.loads(text)
            except json.JSONDecodeError as exc:
                raise ProtocolError(
                    f"robot bridge wrote non-JSON to stdout during {method!r}: {text[:160]!r}"
                ) from exc
            if not isinstance(response, dict):
                raise ProtocolError("robot bridge response must be a JSON object")
            if response.get("id") != request_id:
                raise ProtocolError(
                    f"robot bridge answered id {response.get('id')!r} while waiting for {request_id}"
                )
            if "error" in response:
                raise RobotError(str(response["error"])[:1200] or "robot bridge reported an error")
            if "result" not in response:
                raise ProtocolError("robot bridge response is missing 'result'")
            return response["result"]

    def _request(self, method: str, params: Mapping[str, Any], timeout_s: float) -> Any:
        with self._lock:
            return self._request_locked(method, params, timeout_s)

    # -- adapter API -----------------------------------------------------
    def describe(self) -> RobotSpec:
        if self._spec is not None:
            return self._spec
        result = self._request("describe", {}, self._describe_timeout_s)
        try:
            spec = RobotSpec.from_dict(result)
        except ProtocolError as exc:
            raise RobotError(f"invalid robot spec from bridge: {exc}") from exc
        self._spec = spec
        return spec

    def observe(self) -> Observation:
        result = self._request("observe", {}, self._observe_timeout_s)
        try:
            return Observation.from_dict(result)
        except ProtocolError as exc:
            raise RobotError(f"invalid observation from bridge: {exc}") from exc

    def act(self, verb: str, args: dict) -> ActionResult:
        result = self._request("act", {"command": verb, "args": args}, self._act_timeout_s)
        try:
            return ActionResult.from_dict(result)
        except ProtocolError as exc:
            raise RobotError(f"invalid action result from bridge: {exc}") from exc

    def close(self) -> None:
        with self._lock:
            if self._closed:
                return
            proc = self._proc
            try:
                if proc.poll() is None:
                    try:
                        self._request_locked("close", {}, self._close_timeout_s)
                    except Exception:
                        pass
                self._closed = True
                try:
                    if proc.stdin is not None:
                        proc.stdin.close()
                except Exception:
                    pass
                if proc.poll() is None:
                    try:
                        proc.wait(timeout=1.0)
                    except subprocess.TimeoutExpired:
                        proc.terminate()
                        try:
                            proc.wait(timeout=1.0)
                        except subprocess.TimeoutExpired:
                            proc.kill()
            finally:
                self._closed = True
                for stream in (proc.stdin, proc.stdout):
                    try:
                        if stream is not None:
                            stream.close()
                    except Exception:
                        pass


__all__ = ["BridgeAdapter", "split_command"]
