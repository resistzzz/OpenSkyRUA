"""A small Model Context Protocol (MCP) stdio server, built on the standard library.

It exposes the same harness to external agents:

* ``rua_observe``     — fresh robot spec and observation (plus camera images)
* ``rua_act``         — run newline-separated command lines through the safety gate
* ``rua_run_task``    — start a background agent task with the configured model
* ``rua_task_status`` — poll one background task
* ``rua_tasks``       — list recent tasks
* ``rua_stop``        — stop the running task, or send stop to the robot

Only newline-delimited JSON-RPC on stdin/stdout is used.  Logs go to stderr.
The server is dry-run unless started with ``--live``; a real-hardware action
that requires confirmation is refused unless the server was started with
``--yes``.
"""

from __future__ import annotations

import json
import re
import sys
import threading
import time
import uuid
from dataclasses import dataclass, field
from typing import Any

from ..adapters import BridgeAdapter, SimAdapter
from ..commands import Command, RejectedLine, parse_line
from ..engine import Engine, RunConfig, RunResult, StopSignal
from ..providers import build_provider
from ..safety import CONFIRM, DENY, SafetyGate
from ..sim import get_scene
from ..telemetry import RunRecorder
from ..types import ActionResult, Observation, Pose, RobotSpec, RuaError, wrap_degrees
from ..version import __version__

DEFAULT_PROTOCOL_VERSION = "2025-06-18"
_DATE_VERSION = re.compile(r"^\d{4}-\d{2}-\d{2}$")
MAX_ACT_LINES = 50
MAX_TASK_CHARS = 8000
MAX_TOOL_IMAGES = 4

PARSE_ERROR = -32700
INVALID_REQUEST = -32600
METHOD_NOT_FOUND = -32601
INVALID_PARAMS = -32602
INTERNAL_ERROR = -32603


class McpError(Exception):
    def __init__(self, code: int, message: str):
        super().__init__(message)
        self.code = code
        self.message = message


def _log(message: str) -> None:
    try:
        sys.stderr.write(f"[rua-lite mcp] {message}\n")
        sys.stderr.flush()
    except Exception:
        pass


def _error(message: str) -> dict[str, Any]:
    return {"code": INTERNAL_ERROR, "message": message}


def _tool_error(message: str) -> dict[str, Any]:
    return {"content": [{"type": "text", "text": message}], "isError": True}


def _text_tool_result(payload: Any, *, images: list[dict[str, str]] | None = None, is_error: bool = False) -> dict[str, Any]:
    if isinstance(payload, str):
        text = payload
    else:
        text = json.dumps(payload, ensure_ascii=False, indent=2)
    content: list[dict[str, Any]] = [{"type": "text", "text": text}]
    for image in (images or [])[:MAX_TOOL_IMAGES]:
        content.append(image)
    return {"content": content, "isError": bool(is_error)}


def _image_blocks(observation: Observation | None) -> list[dict[str, str]]:
    if observation is None:
        return []
    return [
        {"type": "image", "data": image.base64, "mimeType": image.mime}
        for image in observation.images[:MAX_TOOL_IMAGES]
    ]


TOOLS: list[dict[str, Any]] = [
    {
        "name": "rua_observe",
        "title": "Observe robot",
        "description": (
            "Read the robot spec and take a fresh observation. Returns the structured observation, "
            "an optional text view, and camera images. This is read-only and always allowed. "
            "The server mode is shown: dry-run never actuates; live can actuate."
        ),
        "inputSchema": {"type": "object", "properties": {}, "additionalProperties": False},
        "annotations": {
            "readOnlyHint": True,
            "destructiveHint": False,
            "idempotentHint": True,
            "openWorldHint": False,
        },
    },
    {
        "name": "rua_act",
        "title": "Send robot commands",
        "description": (
            "Execute newline-separated OpenSkyRUA command lines through the same deterministic safety "
            "gate as the planner. Commands: move_to X Y, rotate DEG, gripper open|close, wait MS, "
            "home, stop, observe, say \"TEXT\". The first refused or failed line halts the rest. "
            "In dry-run mode commands are validated only; in live mode accepted commands reach the "
            "robot. Actions that need confirmation are refused unless this server was started with "
            "--yes. Returns per-line results and a fresh observation."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "commands": {
                    "type": "string",
                    "description": "Newline-separated command lines, e.g. 'move_to 0.2 0.0\\ngripper close'.",
                }
            },
            "required": ["commands"],
            "additionalProperties": False,
        },
        "annotations": {
            "readOnlyHint": False,
            "destructiveHint": True,
            "idempotentHint": False,
            "openWorldHint": False,
        },
    },
    {
        "name": "rua_run_task",
        "title": "Run an agent task",
        "description": (
            "Start a background robot-use task with the model provider this server was started with. "
            "Returns a task id immediately; poll rua_task_status. Only one task can run at a time. "
            "The task runs in the server's mode (dry-run or live) and the same safety gate and "
            "confirmation policy. Use rua_stop to interrupt it."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "task": {"type": "string", "description": "Natural-language task for the robot."},
                "max_turns": {
                    "type": "integer",
                    "minimum": 1,
                    "maximum": 200,
                    "description": (
                        "Optional upper bound on planning turns for this task, capped at the server's "
                        "configured maximum."
                    ),
                },
            },
            "required": ["task"],
            "additionalProperties": False,
        },
        "annotations": {
            "readOnlyHint": False,
            "destructiveHint": True,
            "idempotentHint": False,
            "openWorldHint": True,
        },
    },
    {
        "name": "rua_task_status",
        "title": "Get task status",
        "description": "Return the state, summary, counters and run directory of one rua_run_task task.",
        "inputSchema": {
            "type": "object",
            "properties": {"id": {"type": "string", "description": "Task id returned by rua_run_task."}},
            "required": ["id"],
            "additionalProperties": False,
        },
        "annotations": {
            "readOnlyHint": True,
            "destructiveHint": False,
            "idempotentHint": True,
            "openWorldHint": False,
        },
    },
    {
        "name": "rua_tasks",
        "title": "List tasks",
        "description": "List recent rua_run_task tasks, newest first.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "limit": {
                    "type": "integer",
                    "minimum": 1,
                    "maximum": 50,
                    "description": "Maximum number of tasks to return (default 10).",
                }
            },
            "additionalProperties": False,
        },
        "annotations": {
            "readOnlyHint": True,
            "destructiveHint": False,
            "idempotentHint": True,
            "openWorldHint": False,
        },
    },
    {
        "name": "rua_stop",
        "title": "Stop the robot or task",
        "description": (
            "If a task is running, ask its planner to stop and refuse further commands. Otherwise, "
            "in live mode, send the robot a stop command. Dry-run mode sends nothing."
        ),
        "inputSchema": {"type": "object", "properties": {}, "additionalProperties": False},
        "annotations": {
            "readOnlyHint": False,
            "destructiveHint": False,
            "idempotentHint": True,
            "openWorldHint": False,
        },
    },
]


@dataclass
class _TaskRecord:
    id: str
    task: str
    state: str = "running"
    summary: str = ""
    error: str | None = None
    run_dir: str | None = None
    stop_signal: StopSignal = field(default_factory=StopSignal)
    engine: Engine | None = None
    result: RunResult | None = None
    thread: threading.Thread | None = None
    started_at: float = field(default_factory=time.time)
    finished_at: float | None = None

    def to_dict(self) -> dict[str, Any]:
        data: dict[str, Any] = {
            "id": self.id,
            "task": self.task,
            "state": self.state,
            "running": self.state == "running",
            "summary": self.summary,
            "error": self.error,
            "run_dir": self.run_dir,
            "started_at": self.started_at,
        }
        if self.finished_at is not None:
            data["finished_at"] = self.finished_at
            data["elapsed_s"] = round(self.finished_at - self.started_at, 3)
        else:
            data["elapsed_s"] = round(time.time() - self.started_at, 3)
        if self.result is not None:
            data.update(
                {
                    "status": self.result.status,
                    "turns": self.result.turns,
                    "commands": self.result.commands,
                    "denied": self.result.denied,
                    "errors": self.result.errors,
                    "mode": self.result.mode,
                    "provider": self.result.provider,
                    "final_observation": self.result.final_observation,
                }
            )
        return data


class McpServer:
    def __init__(
        self,
        *,
        robot: Any,
        spec: RobotSpec,
        dry_run: bool,
        auto_confirm: bool,
        vision: bool,
        provider_spec: str | None,
        provider_base_url: str | None = None,
        provider_api_key_env: str | None = None,
        provider_timeout_s: float = 120.0,
        engine_max_turns: int = 20,
        engine_max_commands: int = 100,
        engine_max_seconds: float = 300.0,
        engine_max_tokens: int = 512,
        engine_temperature: float | None = None,
        runs_dir: str | None = None,
        robot_label: str = "",
    ) -> None:
        self.robot = robot
        self.spec = spec
        self.gate = SafetyGate(spec)
        self.dry_run = bool(dry_run)
        self.auto_confirm = bool(auto_confirm)
        self.vision = bool(vision)
        self.provider_spec = provider_spec
        self.provider_base_url = provider_base_url
        self.provider_api_key_env = provider_api_key_env
        self.provider_timeout_s = provider_timeout_s
        self.engine_max_turns = engine_max_turns
        self.engine_max_commands = engine_max_commands
        self.engine_max_seconds = engine_max_seconds
        self.engine_max_tokens = engine_max_tokens
        self.engine_temperature = engine_temperature
        self.runs_dir = runs_dir
        self.robot_label = robot_label or spec.name
        self._robot_lock = threading.Lock()
        self._state_lock = threading.Lock()
        self._tasks: dict[str, _TaskRecord] = {}
        self._active_id: str | None = None
        self._closed = False

    @property
    def mode(self) -> str:
        return "dry-run" if self.dry_run else "live"

    # -- lifecycle -------------------------------------------------------
    def shutdown(self) -> None:
        with self._state_lock:
            active = self._tasks.get(self._active_id) if self._active_id else None
        if active is not None:
            active.stop_signal.set("MCP server shutting down")
            engine = active.engine
            if engine is not None:
                try:
                    engine.request_stop("MCP server shutting down")
                except Exception:
                    pass
            thread = active.thread
            if thread is not None:
                thread.join(timeout=10.0)
                if thread.is_alive():
                    _log(f"task {active.id} is still running while the server shuts down")
        with self._state_lock:
            self._closed = True
        try:
            self.robot.close()
        except Exception as exc:
            _log(f"robot close failed: {exc}")

    # -- JSON-RPC --------------------------------------------------------
    def handle_payload(self, payload: Any) -> list[dict[str, Any]]:
        if isinstance(payload, list):
            if not payload:
                return [_rpc_error(None, INVALID_REQUEST, "Invalid Request")]
            responses: list[dict[str, Any]] = []
            for item in payload:
                if not isinstance(item, dict):
                    responses.append(_rpc_error(None, INVALID_REQUEST, "Invalid Request"))
                    continue
                response = self.handle_message(item)
                if response is not None:
                    responses.append(response)
            return responses
        if not isinstance(payload, dict):
            return [_rpc_error(None, INVALID_REQUEST, "Invalid Request")]
        response = self.handle_message(payload)
        return [response] if response is not None else []

    def handle_message(self, message: dict[str, Any]) -> dict[str, Any] | None:
        has_id = "id" in message
        request_id = message.get("id")
        try:
            if message.get("jsonrpc") != "2.0":
                if has_id:
                    return _rpc_error(request_id, INVALID_REQUEST, "Invalid Request: jsonrpc must be 2.0")
                return None
            method = message.get("method")
            if not isinstance(method, str):
                if has_id:
                    return _rpc_error(request_id, INVALID_REQUEST, "Invalid Request: missing method")
                return None
            params = message.get("params")
            if params is None:
                params = {}
            if not isinstance(params, dict):
                if method.startswith("notifications/"):
                    return None
                return _rpc_error(request_id, INVALID_PARAMS, "params must be an object") if has_id else None
            if method.startswith("notifications/"):
                if method == "notifications/initialized":
                    _log("client initialized")
                return None if not has_id else {"jsonrpc": "2.0", "id": request_id, "result": {}}
            if method == "initialize":
                result = self._initialize(params)
            elif method == "ping":
                result = {}
            elif method == "tools/list":
                result = {"tools": TOOLS}
            elif method == "tools/call":
                result = self._tools_call(params)
            else:
                if not has_id:
                    return None
                return _rpc_error(request_id, METHOD_NOT_FOUND, f"Method not found: {method}")
            if not has_id:
                return None
            return {"jsonrpc": "2.0", "id": request_id, "result": result}
        except McpError as exc:
            if not has_id:
                return None
            return _rpc_error(request_id, exc.code, exc.message)
        except Exception as exc:
            _log(f"internal error handling {message.get('method')!r}: {type(exc).__name__}: {exc}")
            if not has_id:
                return None
            return _rpc_error(request_id, INTERNAL_ERROR, "Internal error")

    def _initialize(self, params: dict[str, Any]) -> dict[str, Any]:
        requested = params.get("protocolVersion")
        version = DEFAULT_PROTOCOL_VERSION
        if isinstance(requested, str) and _DATE_VERSION.match(requested):
            # The tools and JSON-RPC surface used here are stable across the
            # recent MCP stdio revisions; echoing a date-shaped version keeps
            # newer clients interoperable.
            version = requested
        instructions = (
            "OpenSkyRUA exposes robot-use tools. Call rua_observe before acting. rua_act runs the "
            "same line grammar as the planner through a deterministic safety gate. rua_run_task "
            "starts a background agent task; poll rua_task_status and use rua_stop to interrupt. "
            f"This server is in {self.mode} mode."
        )
        return {
            "protocolVersion": version,
            "capabilities": {"tools": {"listChanged": False}},
            "serverInfo": {"name": "rua-lite", "version": __version__},
            "instructions": instructions,
        }

    def _tools_call(self, params: dict[str, Any]) -> dict[str, Any]:
        name = params.get("name")
        if not isinstance(name, str):
            raise McpError(INVALID_PARAMS, "tools/call needs a tool name")
        arguments = params.get("arguments")
        if arguments is None:
            arguments = {}
        if not isinstance(arguments, dict):
            raise McpError(INVALID_PARAMS, "arguments must be an object")
        try:
            if name == "rua_observe":
                return self._tool_observe()
            if name == "rua_act":
                return self._tool_act(arguments)
            if name == "rua_run_task":
                return self._tool_run_task(arguments)
            if name == "rua_task_status":
                return self._tool_task_status(arguments)
            if name == "rua_tasks":
                return self._tool_tasks(arguments)
            if name == "rua_stop":
                return self._tool_stop()
        except McpError:
            raise
        except Exception as exc:
            _log(f"tool {name} raised {type(exc).__name__}: {exc}")
            return _tool_error(f"Tool failed: {type(exc).__name__}: {exc}")
        raise McpError(INVALID_PARAMS, f"Unknown tool: {name}")

    # -- observation / command tools --------------------------------------
    def _fresh_observe(self) -> Observation:
        observation = self.robot.observe()
        if not isinstance(observation, Observation):
            raise RuntimeError("robot.observe() did not return an Observation")
        return observation

    def _tool_observe(self) -> dict[str, Any]:
        if not self._robot_lock.acquire(blocking=False):
            return _tool_error("The robot is busy with a running task; use rua_task_status or rua_stop.")
        try:
            try:
                observation = self._fresh_observe()
            except Exception as exc:
                return _tool_error(f"Observation failed: {type(exc).__name__}: {exc}")
        finally:
            self._robot_lock.release()
        payload = {
            "mode": self.mode,
            "robot": self.spec.to_dict(),
            "observation": observation.payload(),
            "summary": observation.short(),
            "view": observation.text,
        }
        return _text_tool_result(payload, images=_image_blocks(observation))

    def _tool_act(self, arguments: dict[str, Any]) -> dict[str, Any]:
        commands = arguments.get("commands")
        if not isinstance(commands, str) or not commands.strip():
            return _tool_error("rua_act needs non-empty 'commands' text with one command per line.")
        if len(commands) > 16000:
            return _tool_error("'commands' is too long; send at most 16000 characters per call.")
        lines = commands.splitlines()
        if sum(1 for line in lines if line.strip()) > MAX_ACT_LINES:
            return _tool_error(f"Too many command lines; limit is {MAX_ACT_LINES} per rua_act call.")
        if not self._robot_lock.acquire(blocking=False):
            return _tool_error("The robot is busy with a running task; use rua_task_status or rua_stop.")
        try:
            try:
                observation = self._fresh_observe()
            except Exception as exc:
                return _tool_error(f"Observation before commands failed: {type(exc).__name__}: {exc}")
            current_pose: Pose | None = observation.pose
            results: list[dict[str, Any]] = []
            halted = False
            ignored = 0
            for raw in lines:
                if halted:
                    break
                if not raw.strip():
                    continue
                parsed = parse_line(raw)
                if parsed is None:
                    ignored += 1
                    continue
                if isinstance(parsed, RejectedLine):
                    results.append({"line": raw, "outcome": "refused", "detail": parsed.reason})
                    halted = True
                    break
                command: Command = parsed
                if command.verb == "say":
                    results.append({"line": raw, "outcome": "said", "detail": command.args["text"]})
                    continue
                if command.verb == "done":
                    results.append(
                        {
                            "line": raw,
                            "outcome": "note",
                            "detail": "done has no effect in rua_act; it is used by rua_run_task.",
                        }
                    )
                    continue
                if command.verb == "observe":
                    try:
                        observation = self._fresh_observe()
                        current_pose = observation.pose
                    except Exception as exc:
                        results.append(
                            {
                                "line": raw,
                                "outcome": "failed",
                                "detail": f"observation failed: {type(exc).__name__}: {exc}",
                            }
                        )
                        halted = True
                        break
                    results.append({"line": raw, "outcome": "observed", "detail": observation.short()})
                    continue
                verdict = self.gate.check(command, current_pose)
                if verdict.outcome == DENY:
                    results.append({"line": raw, "outcome": "refused", "detail": verdict.reason})
                    halted = True
                    break
                requires_confirmation = verdict.outcome == CONFIRM
                if requires_confirmation and not self.dry_run and not self.auto_confirm:
                    results.append(
                        {
                            "line": raw,
                            "outcome": "refused",
                            "detail": "this action requires confirmation; restart the server with --yes to allow it",
                        }
                    )
                    halted = True
                    break
                if self.dry_run:
                    detail = "validated; would run in live mode"
                    if requires_confirmation:
                        detail += " after confirmation"
                    results.append({"line": raw, "outcome": "dry-run", "detail": detail})
                    current_pose = self._preview_pose(command, current_pose)
                    continue
                try:
                    action = self.robot.act(command.verb, command.args)
                except Exception as exc:
                    results.append(
                        {
                            "line": raw,
                            "outcome": "failed",
                            "detail": f"robot action raised {type(exc).__name__}: {exc}",
                        }
                    )
                    current_pose = None
                    halted = True
                    break
                if not isinstance(action, ActionResult):
                    results.append(
                        {"line": raw, "outcome": "failed", "detail": "adapter returned a non-ActionResult value"}
                    )
                    current_pose = None
                    halted = True
                    break
                if action.ok:
                    results.append({"line": raw, "outcome": "ok", "detail": action.message})
                    current_pose = action.pose
                    if command.verb == "stop":
                        halted = True
                        break
                else:
                    results.append({"line": raw, "outcome": "failed", "detail": action.message})
                    current_pose = None
                    halted = True
                    break
            try:
                observation = self._fresh_observe()
            except Exception as exc:
                payload = {
                    "mode": self.mode,
                    "results": results,
                    "halted": halted,
                    "ignored_prose_lines": ignored,
                    "observation_error": f"{type(exc).__name__}: {exc}",
                }
                return _text_tool_result(payload, images=_image_blocks(None))
            payload = {
                "mode": self.mode,
                "results": results,
                "halted": halted,
                "ignored_prose_lines": ignored,
                "observation": observation.payload(),
                "summary": observation.short(),
                "view": observation.text,
            }
            return _text_tool_result(payload, images=_image_blocks(observation))
        finally:
            self._robot_lock.release()

    def _preview_pose(self, command: Command, pose: Pose | None) -> Pose | None:
        if command.verb == "move_to":
            if pose is None:
                return None
            return Pose(command.args["x"], command.args["y"], pose.yaw_deg)
        if command.verb == "rotate":
            if pose is None:
                return None
            return Pose(pose.x, pose.y, wrap_degrees(pose.yaw_deg + float(command.args["deg"])))
        if command.verb == "home":
            return self.spec.home
        return pose

    # -- task tools -------------------------------------------------------
    def _tool_run_task(self, arguments: dict[str, Any]) -> dict[str, Any]:
        task = arguments.get("task")
        if not isinstance(task, str) or not task.strip():
            return _tool_error("rua_run_task needs a non-empty 'task' string.")
        if len(task) > MAX_TASK_CHARS:
            return _tool_error(f"Task is too long; limit is {MAX_TASK_CHARS} characters.")
        if self.provider_spec is None:
            return _tool_error("No model provider configured. Restart rua-lite mcp with --provider vendor:model.")
        max_turns = self.engine_max_turns
        if "max_turns" in arguments and arguments["max_turns"] is not None:
            requested = arguments["max_turns"]
            if isinstance(requested, bool) or not isinstance(requested, int) or not (1 <= requested <= 200):
                return _tool_error("max_turns must be an integer from 1 to 200.")
            max_turns = min(requested, self.engine_max_turns)
        if not self._robot_lock.acquire(blocking=False):
            return _tool_error("The robot is busy; wait for the current task/command sequence to finish.")
        thread_started = False
        record: _TaskRecord | None = None
        try:
            with self._state_lock:
                if self._active_id is not None:
                    return _tool_error(f"A task is already running: {self._active_id}")
                task_id = uuid.uuid4().hex[:8]
                record = _TaskRecord(id=task_id, task=task.strip())
                self._tasks[task_id] = record
                self._active_id = task_id
            thread = threading.Thread(
                target=self._task_main,
                args=(record, max_turns),
                name=f"rua-lite-task-{task_id}",
                daemon=True,
            )
            record.thread = thread
            try:
                thread.start()
            except Exception as exc:
                with self._state_lock:
                    if self._active_id == task_id:
                        self._active_id = None
                    record.state = "error"
                    record.error = f"could not start task thread: {exc}"
                    record.finished_at = time.time()
                return _tool_error(f"Could not start task: {exc}")
            # From this point the task thread owns the robot lock and releases
            # it in its own finally block, even if it finishes immediately.
            thread_started = True
            _log(f"task {task_id} started (mode {self.mode}, max_turns {max_turns})")
            with self._state_lock:
                state = record.state
            return _text_tool_result(
                {
                    "task_id": record.id,
                    "state": state,
                    "mode": self.mode,
                    "max_turns": max_turns,
                    "note": "Poll rua_task_status with this id. rua_stop interrupts it.",
                }
            )
        finally:
            if not thread_started:
                try:
                    self._robot_lock.release()
                except RuntimeError:
                    pass

    def _task_main(self, record: _TaskRecord, max_turns: int) -> None:
        provider = None
        recorder = None
        final_result: RunResult | None = None
        final_state = "error"
        final_summary = ""
        final_error: str | None = None
        try:
            provider = build_provider(
                self.provider_spec or "",
                base_url=self.provider_base_url,
                api_key_env=self.provider_api_key_env,
                timeout_s=self.provider_timeout_s,
            )
            config = RunConfig(
                task=record.task,
                dry_run=self.dry_run,
                max_turns=max_turns,
                max_commands=self.engine_max_commands,
                max_seconds=self.engine_max_seconds,
                max_tokens=self.engine_max_tokens,
                temperature=self.engine_temperature,
                vision=self.vision,
                auto_confirm=self.auto_confirm,
            )
            meta = {
                "command": "mcp",
                "mode": self.mode,
                "provider": provider.name,
                "robot": self.robot_label,
                "vision": self.vision,
            }
            recorder = RunRecorder(task=record.task, meta=meta, runs_dir=self.runs_dir)
            record.run_dir = str(recorder.run_dir)
            engine = Engine(
                provider=provider,
                robot=self.robot,
                config=config,
                recorder=recorder,
                printer=None,
                confirmer=None,
                stop_signal=record.stop_signal,
            )
            record.engine = engine
            result = engine.run()
            final_result = result
            final_state = result.status
            final_summary = result.summary
            final_error = result.error
            _log(f"task {record.id} finished: {result.status}")
        except BaseException as exc:
            final_state = "error"
            final_error = f"{type(exc).__name__}: {exc}"
            final_summary = final_error
            _log(f"task {record.id} failed: {type(exc).__name__}: {exc}")
        finally:
            close = getattr(provider, "close", None)
            if callable(close):
                try:
                    close()
                except Exception:
                    pass
            if recorder is not None:
                try:
                    recorder.close()
                except Exception:
                    pass
            # Release the robot before publishing the terminal task state, so a
            # client that observes "not running" can immediately use the robot.
            try:
                self._robot_lock.release()
            except RuntimeError:
                pass
            with self._state_lock:
                record.result = final_result
                record.state = final_state
                record.summary = final_summary
                record.error = final_error
                record.finished_at = time.time()
                record.engine = None
                if self._active_id == record.id:
                    self._active_id = None

    def _task_status(self, task_id: str) -> _TaskRecord | None:
        with self._state_lock:
            return self._tasks.get(task_id)

    def _tool_task_status(self, arguments: dict[str, Any]) -> dict[str, Any]:
        task_id = arguments.get("id")
        if not isinstance(task_id, str) or not task_id:
            return _tool_error("rua_task_status needs a task 'id' string.")
        record = self._task_status(task_id)
        if record is None:
            return _tool_error(f"Unknown task id: {task_id}")
        with self._state_lock:
            return _text_tool_result(record.to_dict())

    def _tool_tasks(self, arguments: dict[str, Any]) -> dict[str, Any]:
        limit = arguments.get("limit", 10)
        if isinstance(limit, bool) or not isinstance(limit, int) or not (1 <= limit <= 50):
            return _tool_error("limit must be an integer from 1 to 50.")
        with self._state_lock:
            records = list(self._tasks.values())
            # dict insertion order is chronological; newest first
            records = list(reversed(records))[:limit]
        tasks = [record.to_dict() for record in records]
        return _text_tool_result({"tasks": tasks})

    def _tool_stop(self) -> dict[str, Any]:
        with self._state_lock:
            active = self._tasks.get(self._active_id) if self._active_id else None
        if active is not None:
            active.stop_signal.set("stop requested via MCP")
            engine = active.engine
            if engine is not None:
                try:
                    engine.request_stop("stop requested via MCP")
                except Exception:
                    pass
            return _text_tool_result({"stopped": False, "task_id": active.id, "detail": "stop requested for the running task"})
        if self.dry_run:
            return _text_tool_result({"stopped": False, "detail": "no task is running; dry-run mode sends nothing"})
        if not self._robot_lock.acquire(blocking=False):
            return _tool_error("The robot is busy; try again after the current command sequence finishes.")
        try:
            try:
                result = self.robot.act("stop", {})
            except Exception as exc:
                return _tool_error(f"Robot stop failed: {type(exc).__name__}: {exc}")
            if not isinstance(result, ActionResult):
                return _tool_error("Robot stop returned an invalid result.")
            payload = {"stopped": bool(result.ok), "message": result.message}
            if not result.ok:
                payload["error"] = result.message
            return _text_tool_result(payload, is_error=not bool(result.ok))
        finally:
            self._robot_lock.release()

    # -- shutdown helpers ------------------------------------------------
    def active_task(self) -> _TaskRecord | None:
        with self._state_lock:
            return self._tasks.get(self._active_id) if self._active_id else None


def _rpc_error(request_id: Any, code: int, message: str) -> dict[str, Any]:
    return {"jsonrpc": "2.0", "id": request_id, "error": {"code": code, "message": message}}


# -- entry point ------------------------------------------------------------
def build_server_from_args(args: Any) -> tuple[McpServer, Any]:
    robot = None
    if getattr(args, "robot_cmd", None):
        robot = BridgeAdapter(args.robot_cmd)
    else:
        robot = SimAdapter(get_scene(getattr(args, "scene", "tabletop")), render=not getattr(args, "no_render", False))
    try:
        spec = robot.describe()
        if not isinstance(spec, RobotSpec):
            raise RuaError("robot.describe() did not return a RobotSpec")
        if getattr(args, "provider", None):
            probe = build_provider(
                args.provider,
                base_url=getattr(args, "base_url", None),
                api_key_env=getattr(args, "api_key_env", None),
                timeout_s=getattr(args, "http_timeout", 120.0),
            )
            close = getattr(probe, "close", None)
            if callable(close):
                close()
    except Exception:
        try:
            robot.close()
        except Exception:
            pass
        raise
    server = McpServer(
        robot=robot,
        spec=spec,
        dry_run=not bool(getattr(args, "live", False)),
        auto_confirm=bool(getattr(args, "yes", False)),
        vision=bool(getattr(args, "vision", False)),
        provider_spec=getattr(args, "provider", None),
        provider_base_url=getattr(args, "base_url", None),
        provider_api_key_env=getattr(args, "api_key_env", None),
        provider_timeout_s=float(getattr(args, "http_timeout", 120.0)),
        engine_max_turns=int(getattr(args, "max_turns", 20)),
        engine_max_commands=int(getattr(args, "max_commands", 100)),
        engine_max_seconds=float(getattr(args, "max_seconds", 300.0)),
        engine_max_tokens=int(getattr(args, "max_tokens", 512)),
        engine_temperature=getattr(args, "temperature", None),
        runs_dir=getattr(args, "runs_dir", None),
        robot_label=spec.name,
    )
    return server, robot


def serve(args: Any) -> int:
    server, robot = build_server_from_args(args)
    _log(
        f"ready: robot={robot.describe().name if hasattr(robot, 'describe') else server.spec.name}, "
        f"mode={server.mode}, provider={getattr(args, 'provider', None) or 'not configured'}"
    )
    if not server.dry_run and not server.auto_confirm:
        _log("live mode: actions that require confirmation will be refused unless the server was started with --yes")
    try:
        for line in sys.stdin:
            if not line.strip():
                continue
            try:
                payload = json.loads(line)
            except json.JSONDecodeError:
                responses = [_rpc_error(None, PARSE_ERROR, "Parse error")]
            else:
                responses = server.handle_payload(payload)
            for response in responses:
                sys.stdout.write(json.dumps(response, ensure_ascii=False, separators=(",", ":")) + "\n")
                sys.stdout.flush()
    except BrokenPipeError:
        pass
    finally:
        server.shutdown()
    return 0


__all__ = [
    "DEFAULT_PROTOCOL_VERSION",
    "McpServer",
    "TOOLS",
    "build_server_from_args",
    "serve",
]
