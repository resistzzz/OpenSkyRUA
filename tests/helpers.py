"""Shared test helpers (standard library only)."""

from __future__ import annotations

import json
import os
import sys
import tempfile
import threading
from collections.abc import Callable, Iterable
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

from rua_lite.adapters import SimAdapter
from rua_lite.adapters.sim import SIM_CAPABILITIES
from rua_lite.engine import Engine, RunConfig
from rua_lite.providers.base import BaseProvider, StreamEvent
from rua_lite.sim import DEFAULT_TASKS, get_scene
from rua_lite.telemetry import RunRecorder
from rua_lite.types import RobotSpec

DEFAULT_TASK = DEFAULT_TASKS["tabletop"]
REPO_ROOT = Path(__file__).resolve().parents[1]
SRC_DIR = REPO_ROOT / "src"
SIM_BRIDGE = REPO_ROOT / "examples" / "sim_bridge.py"


def make_spec(**overrides: Any) -> RobotSpec:
    data: dict[str, Any] = {
        "name": "test-robot",
        "kind": "test",
        "capabilities": list(SIM_CAPABILITIES),
        "limits": {"max_step_m": 0.5, "max_rotate_deg": 90.0, "max_wait_ms": 1000},
        "workspace": {"x": [-1.0, 1.0], "y": [-1.0, 1.0]},
        "home": {"x": 0.0, "y": 0.0, "yaw_deg": 0.0},
        "confirm_actions": [],
    }
    data.update(overrides)
    return RobotSpec.from_dict(data)


class ScriptedProvider(BaseProvider):
    """A provider whose responses are fixed lists of text chunks/events."""

    supports_images = True

    def __init__(self, responses: Iterable[Any], *, name: str = "fake:scripted"):
        self.name = name
        self.responses = list(responses)
        self.requests: list[Any] = []

    def stream(self, request):
        self.requests.append(request)
        index = len(self.requests) - 1
        if index >= len(self.responses):
            raise AssertionError(f"unexpected model request #{index + 1}")
        response = self.responses[index]
        if isinstance(response, (str, StreamEvent)):
            items = [response]
        else:
            items = list(response)
        for item in items:
            if isinstance(item, StreamEvent):
                yield item
            elif isinstance(item, str):
                yield StreamEvent(text=item)
            else:
                raise TypeError(f"unsupported scripted response item: {item!r}")


class DelegatingRobot:
    """A SimAdapter with an overridable spec (for confirmation tests)."""

    def __init__(self, inner: SimAdapter, spec: RobotSpec):
        self.inner = inner
        self.spec = spec
        self.actions: list[tuple[str, dict]] = []

    def describe(self) -> RobotSpec:
        return self.spec

    def observe(self):
        return self.inner.observe()

    def act(self, verb: str, args: dict):
        self.actions.append((verb, args))
        return self.inner.act(verb, args)

    def close(self) -> None:
        return None


class Harness:
    """A temporary simulator + recorder + engine prepared for one run."""

    def __init__(
        self,
        provider: Any,
        *,
        robot: Any = None,
        scene: str = "tabletop",
        dry_run: bool = False,
        task: str = DEFAULT_TASK,
        confirmer: Callable | None = None,
        recorder: bool = True,
        config_overrides: dict[str, Any] | None = None,
    ) -> None:
        self.tmp = tempfile.TemporaryDirectory(prefix="rua-lite-test-")
        self.root = Path(self.tmp.name)
        self.provider = provider
        self.robot = robot if robot is not None else SimAdapter(get_scene(scene), render=False)
        self.messages: list[str] = []
        self.recorder = RunRecorder(task=task, runs_dir=self.root / "runs") if recorder else None
        self.config = RunConfig(task=task, dry_run=dry_run, **(config_overrides or {}))
        self.engine = Engine(
            provider=provider,
            robot=self.robot,
            config=self.config,
            recorder=self.recorder,
            printer=self.messages.append,
            confirmer=confirmer,
        )
        self.result = None

    def run(self):
        self.result = self.engine.run()
        return self.result

    @property
    def run_dir(self) -> Path:
        assert self.recorder is not None
        return self.recorder.run_dir

    def close(self) -> None:
        if self.recorder is not None:
            self.recorder.close()
        try:
            self.robot.close()
        except Exception:
            pass
        self.tmp.cleanup()

    def __enter__(self) -> Harness:
        return self

    def __exit__(self, *exc_info: object) -> None:
        self.close()


def sse(obj: Any) -> str:
    """Encode one SSE event."""
    return "data: " + json.dumps(obj, ensure_ascii=False) + "\n\n"


SSE_DONE = "data: [DONE]\n\n"


class _Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.0"

    def log_message(self, fmt: str, *args: Any) -> None:
        return None

    def do_POST(self) -> None:  # noqa: N802 (http.server API)
        length = int(self.headers.get("Content-Length", "0"))
        raw = self.rfile.read(length).decode("utf-8", "replace")
        try:
            body = json.loads(raw) if raw else None
        except json.JSONDecodeError:
            body = raw
        record = {
            "path": self.path,
            "headers": {key.lower(): value for key, value in self.headers.items()},
            "body": body,
        }
        server = self.server
        server.requests.append(record)  # type: ignore[attr-defined]
        responder = server.responder  # type: ignore[attr-defined]
        status, content_type, chunks = responder(record)
        self.send_response(int(status))
        self.send_header("Content-Type", content_type)
        self.end_headers()
        if isinstance(chunks, (str, bytes)):
            chunks = [chunks]
        for chunk in chunks:
            data = chunk.encode("utf-8") if isinstance(chunk, str) else chunk
            try:
                self.wfile.write(data)
                self.wfile.flush()
            except (BrokenPipeError, ConnectionResetError):
                break


class LocalModelServer:
    """A tiny local HTTP server that plays a scripted model endpoint."""

    def __init__(self, responder: Callable[[dict[str, Any]], tuple[int, str, Any]]):
        self.responder = responder
        self.requests: list[dict[str, Any]] = []
        self.httpd: ThreadingHTTPServer | None = None
        self.thread: threading.Thread | None = None

    @property
    def url(self) -> str:
        assert self.httpd is not None
        host, port = self.httpd.server_address
        return f"http://{host}:{port}"

    def __enter__(self) -> LocalModelServer:
        httpd = ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
        httpd.daemon_threads = True  # type: ignore[attr-defined]
        httpd.requests = self.requests  # type: ignore[attr-defined]
        httpd.responder = self.responder  # type: ignore[attr-defined]
        self.httpd = httpd
        self.thread = threading.Thread(target=httpd.serve_forever, name="rua-lite-test-http", daemon=True)
        self.thread.start()
        return self

    def __exit__(self, *exc_info: object) -> None:
        if self.httpd is not None:
            self.httpd.shutdown()
            self.httpd.server_close()
        if self.thread is not None:
            self.thread.join(timeout=5)
        self.httpd = None

    def __call__(self, responder):
        # not used; kept for type checkers / convenience
        raise NotImplementedError


def child_env(extra: dict[str, str] | None = None) -> dict[str, str]:
    env = os.environ.copy()
    env["PYTHONIOENCODING"] = "utf-8"
    env["PYTHONUNBUFFERED"] = "1"
    src = str(SRC_DIR)
    existing = env.get("PYTHONPATH", "")
    env["PYTHONPATH"] = src + (os.pathsep + existing if existing else "")
    if extra:
        env.update(extra)
    return env


def bridge_command(*args: str) -> list[str]:
    return [sys.executable, str(SIM_BRIDGE), *args]


__all__ = [
    "DEFAULT_TASK",
    "REPO_ROOT",
    "SRC_DIR",
    "SIM_BRIDGE",
    "DelegatingRobot",
    "Harness",
    "LocalModelServer",
    "SSE_DONE",
    "ScriptedProvider",
    "bridge_command",
    "child_env",
    "make_spec",
    "sse",
]
