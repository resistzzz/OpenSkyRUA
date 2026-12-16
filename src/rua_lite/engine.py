"""The agent loop: observe -> stream a plan -> gate each line -> act -> repeat.

The loop is intentionally synchronous and small.  Model providers stream text
chunks; complete newline-terminated lines are parsed, checked by the
deterministic safety gate, and (in live mode) dispatched while the model is
still writing.  A refusal or failed action halts the rest of that plan and the
next turn starts from a fresh observation.

Two modes:

* ``live``: commands that pass the gate are sent to the robot adapter.
* ``dry-run``: commands are validated against the same gate but never sent.
  The run ends after the first planning turn that contains actuator commands
  unless the model explicitly calls ``done``.  This avoids pretending the robot
  state changed and keeps a preview cheap.
"""

from __future__ import annotations

import threading
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .commands import (
    Command,
    ParsedLine,
    RejectedLine,
    describe_command,
    parse_line,
)
from .prompt import (
    build_system_prompt,
    initial_user_message,
    report_user_message,
)
from .providers.base import ChatMessage, ChatProvider, ChatRequest, StreamEvent, Usage
from .redact import redact
from .safety import CONFIRM, DENY, SafetyGate, Verdict
from .telemetry import RunRecorder
from .types import (
    ActionResult,
    Observation,
    Pose,
    ProtocolError,
    ProviderError,
    RobotError,
    RobotSpec,
    RuaError,
    wrap_degrees,
)

LIVE = "live"
DRY_RUN = "dry-run"


@dataclass
class RunConfig:
    task: str
    dry_run: bool = True
    max_turns: int = 20
    max_commands: int = 100
    max_seconds: float = 300.0
    max_problems: int = 4
    max_tokens: int = 512
    temperature: float | None = None
    vision: bool = False
    auto_confirm: bool = False
    estop_file: str | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.task, str) or not self.task.strip():
            raise ValueError("task must be a non-empty string")
        self.task = self.task.strip()
        for name in ("max_turns", "max_commands", "max_problems", "max_tokens"):
            value = getattr(self, name)
            if not isinstance(value, int) or isinstance(value, bool) or value < 1:
                raise ValueError(f"{name} must be a positive integer")
        if not isinstance(self.max_seconds, (int, float)) or self.max_seconds <= 0:
            raise ValueError("max_seconds must be > 0")
        if self.temperature is not None and not isinstance(self.temperature, (int, float)):
            raise ValueError("temperature must be a number or None")
        if self.estop_file is not None and not isinstance(self.estop_file, str):
            raise ValueError("estop_file must be a path string or None")


@dataclass
class RunResult:
    status: str
    summary: str = ""
    turns: int = 0
    commands: int = 0
    denied: int = 0
    errors: int = 0
    elapsed_s: float = 0.0
    usage: dict[str, int | None] = field(default_factory=dict)
    error: str | None = None
    mode: str = DRY_RUN
    provider: str = ""
    robot: str = ""
    run_dir: str | None = None
    final_observation: dict[str, Any] | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "status": self.status,
            "summary": self.summary,
            "turns": self.turns,
            "commands": self.commands,
            "denied": self.denied,
            "errors": self.errors,
            "elapsed_s": self.elapsed_s,
            "usage": dict(self.usage),
            "error": self.error,
            "mode": self.mode,
            "provider": self.provider,
            "robot": self.robot,
            "run_dir": self.run_dir,
            "final_observation": self.final_observation,
        }


class StopSignal:
    """A latch shared by the engine, the e-stop watcher and MCP clients."""

    def __init__(self) -> None:
        self._event = threading.Event()
        self._reason = ""
        self._lock = threading.Lock()

    def set(self, reason: str = "stop requested") -> None:
        with self._lock:
            if not self._event.is_set():
                self._reason = str(reason or "stop requested")
            self._event.set()

    def is_set(self) -> bool:
        return self._event.is_set()

    @property
    def reason(self) -> str:
        with self._lock:
            return self._reason or "stop requested"


@dataclass
class _TurnContext:
    number: int
    reports: list[tuple[str, str, str]] = field(default_factory=list)
    parsed_any: bool = False
    actuator_seen: bool = False
    observe_requested: bool = False
    said: list[str] = field(default_factory=list)
    done_summary: str | None = None
    rejected_count: int = 0
    halt_kind: str | None = None
    halt_reason: str = ""
    terminal_status: str | None = None
    terminal_summary: str = ""
    terminal_error: str | None = None
    truncated: bool = False


_ABNORMAL_STATUSES = {
    "stopped",
    "timeout",
    "max_turns",
    "max_commands",
    "stuck",
    "provider_error",
    "robot_error",
    "error",
}
_NORMAL_ENDINGS = {"done", "answered", "dry_run", "no_action", "max_turns", "stuck", "timeout", "max_commands"}


class Engine:
    """Run one task against one robot adapter with one model provider."""

    def __init__(
        self,
        *,
        provider: ChatProvider,
        robot: Any,
        config: RunConfig,
        recorder: RunRecorder | None = None,
        printer: Callable[[str], None] | None = None,
        confirmer: Callable[[Command, Verdict], bool] | None = None,
        stop_signal: StopSignal | None = None,
    ) -> None:
        self.provider = provider
        self.robot = robot
        self.config = config
        self.recorder = recorder
        self.printer = printer
        self.confirmer = confirmer
        self._stop = stop_signal or StopSignal()
        self._run_done = threading.Event()
        self._estop_thread: threading.Thread | None = None
        self._reset_runtime()

    # -- public controls -------------------------------------------------
    @property
    def stop_signal(self) -> StopSignal:
        return self._stop

    def request_stop(self, reason: str = "user requested stop") -> None:
        self._stop.set(reason)
        self._emit("external_stop", reason=reason)

    def run(self) -> RunResult:
        """Run the task and return a :class:`RunResult`.

        The engine does not close the provider or the robot adapter; callers
        own their lifetimes (the CLI closes both in a ``finally`` block, and
        the MCP server keeps one adapter for many requests).
        """
        self._reset_runtime()
        self._t0 = time.perf_counter()
        self._run_done = threading.Event()
        self._start_estop_watcher()

        status = "error"
        summary = ""
        error: str | None = None
        try:
            self._setup()
            status, summary, error = self._drive()
        except RobotError as exc:
            status = "robot_error"
            error = self._safe_error(exc)
            summary = f"Robot error: {error}"
        except ProviderError as exc:
            status = "provider_error"
            error = self._safe_error(exc)
            summary = f"Model request failed: {error}"
        except RuaError as exc:
            status = "error"
            error = self._safe_error(exc)
            summary = f"Error: {error}"
        except Exception as exc:  # keep a run record even if a bug or adapter surprises us
            status = "error"
            error = self._safe_error(exc, with_type=True)
            summary = f"Unexpected error: {error}"

        # Safety follow-through and final-state capture happen after the loop
        # has decided how it ended.  Failures here are logged, never allowed
        # to hide the original outcome.
        if not self.config.dry_run and (status in _ABNORMAL_STATUSES or self._stop.is_set()):
            self._send_stop_once(status)
        if self._should_capture_final(status):
            try:
                self._observe(reason="final")
            except Exception as exc:
                self._emit("final_observation_error", error=self._safe_error(exc))

        result = self._build_result(status, summary, error)
        self._emit_session_end(result)
        if self.recorder is not None:
            try:
                self.recorder.write_summary(result.to_dict())
            except Exception as exc:
                self._print(f"warning: could not write summary: {self._safe_error(exc)}")
        self._finish_estop_watcher()
        return result

    # -- setup / lifecycle ----------------------------------------------
    def _reset_runtime(self) -> None:
        self._spec: RobotSpec | None = None
        self._gate: SafetyGate | None = None
        self._system_prompt = ""
        self._state_lock = threading.RLock()
        self._history: list[ChatMessage] = []
        self._last_obs: Observation | None = None
        self._obs_step = -1
        self._current_pose: Pose | None = None
        self._turn = 0
        self._turns = 0
        self._commands = 0
        self._denied = 0
        self._errors = 0
        self._problems = 0
        self._empty_retries = 0
        self._actuator_lines = 0
        self._usage = Usage()
        self._last_problem = ""
        self._t0 = time.perf_counter()
        self._stop_handled = False
        self._stop = getattr(self, "_stop", StopSignal())
        self._estop_thread = None

    def _setup(self) -> None:
        self._emit(
            "engine_start",
            mode=self._mode,
            task=self.config.task,
            provider=self.provider.name,
            max_turns=self.config.max_turns,
            max_commands=self.config.max_commands,
            max_seconds=self.config.max_seconds,
            vision=self.config.vision,
            auto_confirm=self.config.auto_confirm,
        )
        try:
            spec = self.robot.describe()
        except Exception as exc:
            raise RobotError(f"describe failed: {self._short_error(exc)}") from exc
        if not isinstance(spec, RobotSpec):
            raise RobotError("robot.describe() must return a RobotSpec")
        self._spec = spec
        self._gate = SafetyGate(spec)
        self._system_prompt = self._build_system_prompt(spec)
        self._emit("robot_spec", robot=spec.to_dict())
        if self.recorder is not None:
            try:
                (self.recorder.run_dir / "system_prompt.txt").write_text(self._system_prompt, encoding="utf-8")
            except OSError:
                pass
        self._print(f"robot: {spec.name} ({spec.kind})")
        self._print(f"mode: {self._mode}")
        self._print(f"model: {self.provider.name}")
        observation = self._observe(reason="initial")
        self._history = []
        self._append_user(initial_user_message(self.config.task, observation, vision=self.config.vision), observation)

    def _build_system_prompt(self, spec: RobotSpec) -> str:
        return build_system_prompt(spec, dry_run=self.config.dry_run, vision=self.config.vision)

    def _start_estop_watcher(self) -> None:
        path = self.config.estop_file
        if not path:
            return

        def watch() -> None:
            while not self._run_done.is_set():
                try:
                    if Path(path).expanduser().exists():
                        self.request_stop(f"e-stop file present: {path}")
                        return
                except OSError:
                    pass
                self._run_done.wait(0.05)

        thread = threading.Thread(target=watch, name="rua-lite-estop", daemon=True)
        thread.start()
        self._estop_thread = thread

    def _finish_estop_watcher(self) -> None:
        self._run_done.set()
        thread = self._estop_thread
        if thread is not None and thread.is_alive():
            thread.join(timeout=0.3)

    # -- mode / logging ---------------------------------------------------
    @property
    def _mode(self) -> str:
        return DRY_RUN if self.config.dry_run else LIVE

    def _emit(self, name: str, **fields: Any) -> None:
        if self.recorder is not None:
            try:
                self.recorder.emit(name, **fields)
            except Exception:
                pass

    def _print(self, message: str) -> None:
        if self.printer is not None:
            try:
                self.printer(message)
            except Exception:
                pass

    def _elapsed(self) -> float:
        return time.perf_counter() - self._t0

    def _short_error(self, exc: BaseException) -> str:
        text = str(exc).strip() or type(exc).__name__
        return text[:1200]

    def _safe_error(self, exc: BaseException, *, with_type: bool = False) -> str:
        message = redact(self._short_error(exc))
        return f"{type(exc).__name__}: {message}" if with_type else message

    # -- observations / history ------------------------------------------
    def _observe(self, *, reason: str, announce: bool = True) -> Observation:
        t0 = time.perf_counter()
        try:
            observation = self.robot.observe()
        except Exception as exc:
            raise RobotError(f"observation failed: {self._short_error(exc)}") from exc
        if not isinstance(observation, Observation):
            raise RobotError("robot.observe() must return an Observation")
        capture_ms = (time.perf_counter() - t0) * 1000.0
        with self._state_lock:
            self._obs_step += 1
            observation.step = self._obs_step
            self._last_obs = observation
            self._current_pose = observation.pose
        frames = self._persist_images(observation)
        self._emit(
            "observation",
            step=observation.step,
            reason=reason,
            summary=observation.short(),
            payload=observation.payload(),
            text=observation.text,
            image_count=len(observation.images),
            images=[
                {"label": image.label, "mime": image.mime, "bytes": len(image.data)}
                for image in observation.images
            ],
            frames=frames,
            capture_ms=round(capture_ms, 2),
        )
        prefix = "observation" if reason in {"initial", "turn", "inline"} else f"{reason} observation"
        if announce:
            self._print(f"{prefix} {observation.step}: {observation.short()}")
        return observation

    def _persist_images(self, observation: Observation) -> list[str]:
        """Save this observation's frames under the run's frames/ directory."""
        if self.recorder is None or not observation.images:
            return []
        frames: list[str] = []
        extensions = {
            "image/png": ".png",
            "image/jpeg": ".jpg",
            "image/jpg": ".jpg",
            "image/webp": ".webp",
            "image/gif": ".gif",
        }
        multiple = len(observation.images) > 1
        for index, image in enumerate(observation.images, start=1):
            extension = extensions.get(image.mime.lower(), ".bin")
            suffix = f"-{index:02d}" if multiple else ""
            name = f"frame-{observation.step:04d}{suffix}{extension}"
            try:
                (self.recorder.frames_dir / name).write_bytes(image.data)
            except OSError as exc:
                self._emit("frame_save_error", frame=name, error=self._short_error(exc))
                continue
            frames.append(name)
        return frames

    def _append_user(self, text: str, observation: Observation | None = None) -> None:
        images = ()
        if self.config.vision and observation is not None and observation.images:
            images = tuple(observation.images)
        # Keep model requests bounded: only the newest user message carries
        # camera frames.  Older frames remain in the run's frames/ directory.
        self._history = [ChatMessage(message.role, message.text, ()) for message in self._history]
        self._history.append(ChatMessage("user", text, images))

    def _append_assistant(self, text: str) -> None:
        if text.strip():
            self._history.append(ChatMessage("assistant", text))

    # -- the main loop ----------------------------------------------------
    def _drive(self) -> tuple[str, str, str | None]:
        max_turns = self.config.max_turns
        for turn in range(1, max_turns + 1):
            self._turn = turn
            if self._stop.is_set():
                return "stopped", f"Stopped: {self._stop.reason}", None
            if self._elapsed() > self.config.max_seconds:
                return "timeout", self._timeout_summary(), None

            request = ChatRequest(
                system=self._system_prompt,
                messages=tuple(self._history),
                max_tokens=self.config.max_tokens,
                temperature=self.config.temperature,
            )
            self._emit(
                "model_request",
                turn=turn,
                message_count=len(request.messages),
                chars=sum(len(message.text) for message in request.messages),
                image_count=sum(len(message.images) for message in request.messages),
                max_tokens=request.max_tokens,
                temperature=request.temperature,
            )
            self._print(f"turn {turn}: planning")

            ctx = _TurnContext(turn)
            raw_parts: list[str] = []
            buffer = ""
            turn_usage = Usage()
            first_token_ms: float | None = None
            finish_reason: str | None = None
            stream_error: BaseException | None = None
            t_start = time.perf_counter()
            iterator = None
            try:
                try:
                    iterator = self.provider.stream(request)
                except Exception as exc:
                    stream_error = exc
                if iterator is not None:
                    while stream_error is None:
                        try:
                            event = next(iterator)
                        except StopIteration:
                            break
                        except Exception as exc:
                            stream_error = exc
                            break
                        if not isinstance(event, StreamEvent):
                            stream_error = ProtocolError(
                                f"provider returned {type(event).__name__}, expected StreamEvent"
                            )
                            break
                        if event.usage is not None:
                            turn_usage.merge(event.usage)
                        if event.finish_reason:
                            finish_reason = event.finish_reason
                        if not event.text:
                            continue
                        if first_token_ms is None:
                            first_token_ms = (time.perf_counter() - t_start) * 1000.0
                        raw_parts.append(event.text)
                        buffer += event.text
                        halted = False
                        while "\n" in buffer:
                            line, buffer = buffer.split("\n", 1)
                            if self._stop.is_set():
                                ctx.terminal_status = "stopped"
                                ctx.terminal_summary = f"Stopped: {self._stop.reason}"
                                ctx.halt_reason = self._stop.reason
                                halted = True
                                break
                            if self._elapsed() > self.config.max_seconds:
                                ctx.terminal_status = "timeout"
                                ctx.terminal_summary = self._timeout_summary()
                                halted = True
                                break
                            if self._handle_line(ctx, line):
                                halted = True
                                break
                        if halted:
                            break
                        if self._stop.is_set():
                            ctx.terminal_status = "stopped"
                            ctx.terminal_summary = f"Stopped: {self._stop.reason}"
                            break
                        if self._elapsed() > self.config.max_seconds:
                            ctx.terminal_status = "timeout"
                            ctx.terminal_summary = self._timeout_summary()
                            break
                    if (
                        stream_error is None
                        and ctx.terminal_status is None
                        and ctx.done_summary is None
                        and ctx.halt_kind is None
                        and buffer.strip()
                        and not self._stop.is_set()
                    ):
                        if finish_reason == "length":
                            ctx.truncated = True
                        else:
                            if self._handle_line(ctx, buffer):
                                pass
                        buffer = ""
                    elif finish_reason == "length":
                        ctx.truncated = True
            finally:
                if iterator is not None and hasattr(iterator, "close"):
                    try:
                        iterator.close()  # type: ignore[attr-defined]
                    except Exception:
                        pass
            latency_ms = (time.perf_counter() - t_start) * 1000.0
            raw_text = "".join(raw_parts)
            self._turns = turn
            self._usage.add(turn_usage)
            self._emit(
                "model_response",
                turn=turn,
                text=raw_text,
                latency_ms=round(latency_ms, 2),
                first_token_ms=round(first_token_ms, 2) if first_token_ms is not None else None,
                usage=turn_usage.to_dict(),
                finish_reason=finish_reason,
                error=self._safe_error(stream_error) if stream_error is not None else None,
            )
            if stream_error is not None:
                message = self._safe_error(stream_error)
                self._emit("provider_error", turn=turn, error=message)
                self._print(f"model error: {message}")
                return "provider_error", f"Model request failed: {message}", message

            if ctx.truncated:
                self._emit("response_truncated", turn=turn)
                self._print("warning: the model response was cut off at the output-token limit")

            # Terminal outcomes from inside the turn.
            if ctx.terminal_status is not None:
                self._emit(
                    "turn_end",
                    turn=turn,
                    status=ctx.terminal_status,
                    reason=ctx.halt_reason,
                    commands=ctx.reports,
                )
                return ctx.terminal_status, ctx.terminal_summary or ctx.terminal_status, ctx.terminal_error
            if ctx.done_summary is not None:
                self._emit("turn_end", turn=turn, status="done", summary=ctx.done_summary)
                return "done", ctx.done_summary, None
            if self._stop.is_set():
                ctx.terminal_summary = f"Stopped: {self._stop.reason}"
                self._emit("turn_end", turn=turn, status="stopped", reason=self._stop.reason)
                return "stopped", ctx.terminal_summary, None
            if self._problems >= self.config.max_problems:
                summary = self._stuck_summary()
                self._emit("turn_end", turn=turn, status="stuck", reason=summary)
                return "stuck", summary, None
            if self.config.dry_run and ctx.actuator_seen:
                summary = (
                    f"Dry run: validated {self._commands} robot command(s); "
                    "nothing was sent to the robot."
                )
                self._emit("turn_end", turn=turn, status="dry_run", summary=summary)
                return "dry_run", summary, None

            # A turn with no command-like lines at all is retried once with a
            # pointed reminder, then ends cleanly rather than spending tokens
            # on a model that is not following the format.
            if not ctx.parsed_any:
                if not raw_text.strip():
                    self._emit("turn_end", turn=turn, status="no_action", reason="empty response")
                    return "no_action", "The model returned an empty response.", None
                if self._empty_retries >= 1:
                    self._emit("turn_end", turn=turn, status="no_action", reason="no commands after retry")
                    return "no_action", "The model did not produce any usable commands.", None
                try:
                    observation = self._observe(reason="turn")
                except RobotError as exc:
                    return "robot_error", f"Robot error: {exc}", self._safe_error(exc)
                notes = [
                    "No command lines were found in your reply. Reply with command lines only, using the "
                    "AVAILABLE COMMANDS from the system message.",
                ]
                if ctx.truncated:
                    notes.append("Your response also hit the output-token limit.")
                notes.append(self._halt_note(ctx))
                self._append_assistant(raw_text)
                self._append_user(
                    report_user_message(
                        turn, ctx.reports, observation, vision=self.config.vision, notes=[n for n in notes if n]
                    ),
                    observation,
                )
                self._empty_retries += 1
                self._problems += 1
                self._last_problem = "model returned no command lines"
                self._emit("turn_end", turn=turn, status="empty_response", turn_retry=True)
                continue

            # A reply that only says something (with no observation request or
            # other command) is a final answer, not an instruction to keep going.
            if ctx.said and not ctx.actuator_seen and not ctx.observe_requested and not ctx.rejected_count:
                answer = "\n".join(ctx.said)
                self._emit("turn_end", turn=turn, status="answered", summary=answer)
                return "answered", answer, None

            try:
                observation = self._observe(reason="turn")
            except RobotError as exc:
                return "robot_error", f"Robot error: {exc}", self._safe_error(exc)

            notes = [self._halt_note(ctx)]
            if ctx.truncated:
                notes.append(
                    "The response hit the output-token limit. The final unfinished line was not executed; "
                    "end every command with a newline and keep plans short."
                )
            self._append_assistant(raw_text)
            self._append_user(
                report_user_message(
                    turn, ctx.reports, observation, vision=self.config.vision, notes=[n for n in notes if n]
                ),
                observation,
            )
            self._empty_retries = 0
            self._emit(
                "turn_end",
                turn=turn,
                status="continue",
                commands=ctx.reports,
                reports_count=len(ctx.reports),
                halt_kind=ctx.halt_kind,
            )

        return "max_turns", f"Stopped after {max_turns} turns without done.", None

    # -- one command line ------------------------------------------------
    def _handle_line(self, ctx: _TurnContext, line: str) -> bool:
        """Process one complete line.

        Returns True when the rest of this reply must not be executed.  The
        caller has already checked stop/time budgets before calling this.
        """
        parsed: ParsedLine = parse_line(line)
        if parsed is None:
            return False
        if isinstance(parsed, RejectedLine):
            ctx.parsed_any = True
            ctx.rejected_count += 1
            ctx.reports.append(("REFUSED", parsed.raw, parsed.reason))
            self._denied += 1
            self._problems += 1
            self._last_problem = f"invalid line: {parsed.reason}"
            ctx.halt_kind = "rejected"
            ctx.halt_reason = parsed.reason
            self._emit("line", turn=ctx.number, kind="rejected", raw=parsed.raw, reason=parsed.reason)
            self._print(f"! invalid line: {parsed.reason} ({parsed.raw})")
            return True

        command = parsed
        ctx.parsed_any = True
        self._emit(
            "line",
            turn=ctx.number,
            kind="command",
            verb=command.verb,
            command=describe_command(command),
            raw=command.raw,
        )

        if command.verb == "say":
            text = str(command.args["text"])
            ctx.said.append(text)
            ctx.reports.append(("SAID", command.raw, text))
            self._emit("say", turn=ctx.number, text=text)
            self._print(f'say: "{text}"')
            return False

        if command.verb == "done":
            summary = str(command.args["summary"])
            ctx.done_summary = summary
            self._emit("done", turn=ctx.number, summary=summary)
            self._print(f"done: {summary}")
            return True

        if command.verb == "observe":
            ctx.observe_requested = True
            try:
                observation = self._observe(reason="inline")
            except Exception as exc:
                ctx.terminal_status = "robot_error"
                ctx.terminal_summary = f"Robot error: {self._safe_error(exc)}"
                ctx.terminal_error = self._safe_error(exc)
                ctx.halt_kind = "robot_error"
                ctx.halt_reason = ctx.terminal_error
                return True
            ctx.reports.append(("OBSERVED", command.raw, observation.short()))
            return False

        # From here on the command is an actuator command.  Its count is
        # bounded even when the gate refuses it, so a looping model cannot
        # spend the whole budget on invalid moves.
        ctx.actuator_seen = True
        self._actuator_lines += 1
        if self._actuator_lines > self.config.max_commands:
            ctx.terminal_status = "max_commands"
            ctx.terminal_summary = f"Stopped after reaching the command limit ({self.config.max_commands})."
            self._emit("command_limit", turn=ctx.number, limit=self.config.max_commands)
            return True
        if self._elapsed() > self.config.max_seconds:
            ctx.terminal_status = "timeout"
            ctx.terminal_summary = self._timeout_summary()
            return True
        if self._stop.is_set():
            ctx.terminal_status = "stopped"
            ctx.terminal_summary = f"Stopped: {self._stop.reason}"
            return True

        described = describe_command(command)
        self._print(f"> {described}")
        assert self._gate is not None
        gate_t0 = time.perf_counter()
        verdict = self._gate.check(command, self._current_pose)
        gate_ms = (time.perf_counter() - gate_t0) * 1000.0
        self._emit(
            "verdict",
            turn=ctx.number,
            command=described,
            verdict=verdict.outcome,
            reason=verdict.reason,
            gate_ms=round(gate_ms, 3),
            pose=self._current_pose.to_dict() if self._current_pose else None,
        )

        if verdict.outcome == DENY:
            self._denied += 1
            self._problems += 1
            self._last_problem = f"{described} refused: {verdict.reason}"
            ctx.reports.append(("REFUSED", described, verdict.reason))
            ctx.halt_kind = "denied"
            ctx.halt_reason = verdict.reason
            self._emit("action", turn=ctx.number, command=described, ok=False, dispatched=False, reason=verdict.reason)
            self._print(f"  refused: {verdict.reason}")
            return True

        requires_confirmation = verdict.outcome == CONFIRM
        if requires_confirmation and not self.config.dry_run:
            approved, source = self._ask_confirmation(command, verdict)
            self._emit(
                "confirmation",
                turn=ctx.number,
                command=described,
                required=True,
                approved=approved,
                source=source,
                reason=verdict.reason,
            )
            if not approved:
                self._denied += 1
                self._problems += 1
                self._last_problem = f"confirmation declined for {described}"
                ctx.reports.append(("REFUSED", described, "confirmation declined"))
                ctx.halt_kind = "confirmation_declined"
                ctx.halt_reason = "confirmation declined"
                self._emit("action", turn=ctx.number, command=described, ok=False, dispatched=False,
                           reason="confirmation declined")
                self._print("  refused: confirmation declined")
                return True
        elif requires_confirmation:
            self._emit(
                "confirmation",
                turn=ctx.number,
                command=described,
                required=True,
                approved=None,
                source="dry-run",
                reason=verdict.reason,
            )

        if self.config.dry_run:
            self._emit(
                "action",
                turn=ctx.number,
                command=described,
                ok=True,
                dispatched=False,
                dry_run=True,
                message="validated (not executed)",
                would_confirm=requires_confirmation,
            )
            self._commands += 1
            detail = "validated; would run in live mode"
            if requires_confirmation:
                detail += " after confirmation"
            ctx.reports.append(("DRY-RUN", described, detail))
            self._print("  dry-run: validated (not executed)")
            self._current_pose = self._preview_pose(command)
            return False

        action_t0 = time.perf_counter()
        try:
            result = self.robot.act(command.verb, command.args)
        except Exception as exc:
            action_ms = (time.perf_counter() - action_t0) * 1000.0
            message = f"action raised {self._short_error(exc)}"
            self._errors += 1
            self._problems += 1
            self._last_problem = f"{described} failed: {message}"
            self._current_pose = None
            ctx.reports.append(("FAILED", described, message))
            ctx.halt_kind = "failed"
            ctx.halt_reason = message
            ctx.terminal_status = "robot_error"
            ctx.terminal_summary = f"Robot error: {self._safe_error(exc)}"
            ctx.terminal_error = self._safe_error(exc)
            self._emit("action", turn=ctx.number, command=described, ok=False, dispatched=True,
                       error=message, ms=round(action_ms, 2))
            self._print(f"  failed: {self._safe_error(exc)}")
            return True
        action_ms = (time.perf_counter() - action_t0) * 1000.0
        if not isinstance(result, ActionResult):
            message = "adapter returned a value that is not an ActionResult"
            self._errors += 1
            self._problems += 1
            self._last_problem = f"{described} failed: {message}"
            self._current_pose = None
            ctx.terminal_status = "robot_error"
            ctx.terminal_summary = f"Robot error: {message}"
            ctx.terminal_error = message
            self._emit("action", turn=ctx.number, command=described, ok=False, dispatched=True, error=message,
                       ms=round(action_ms, 2))
            self._print(f"  failed: {message}")
            return True

        self._commands += 1
        self._emit(
            "action",
            turn=ctx.number,
            command=described,
            ok=result.ok,
            dispatched=True,
            message=result.message,
            ms=round(action_ms, 2),
            pose=result.pose.to_dict() if result.pose else None,
            gripper=result.gripper,
            holding=result.holding,
        )
        if result.ok:
            self._current_pose = result.pose
            self._problems = 0
            ctx.reports.append(("OK", described, result.message))
            self._print(f"  ok: {result.message}" if result.message else "  ok")
            if command.verb == "stop":
                ctx.terminal_status = "stopped"
                ctx.terminal_summary = "A live stop was requested by the model."
                ctx.halt_kind = "stop"
                ctx.halt_reason = ctx.terminal_summary
                return True
            return False

        self._errors += 1
        self._problems += 1
        self._last_problem = f"{described} failed: {result.message}"
        ctx.reports.append(("FAILED", described, result.message))
        ctx.halt_kind = "failed"
        ctx.halt_reason = result.message or "action failed"
        self._current_pose = None
        self._print(f"  failed: {result.message}" if result.message else "  failed")
        if command.verb == "stop":
            ctx.terminal_status = "robot_error"
            ctx.terminal_summary = f"Stop command failed: {result.message or 'unknown robot error'}"
            ctx.terminal_error = ctx.terminal_summary
            return True
        return True

    # -- confirmation / stop ----------------------------------------------
    def _ask_confirmation(self, command: Command, verdict: Verdict) -> tuple[bool, str]:
        if self.config.auto_confirm:
            return True, "auto-confirmed"
        if self.confirmer is None:
            return False, "no interactive confirmer"
        try:
            return bool(self.confirmer(command, verdict)), "user"
        except Exception as exc:
            self._emit("confirmation_error", error=self._safe_error(exc))
            return False, "confirmer error"

    def _preview_pose(self, command: Command) -> Pose | None:
        pose = self._current_pose
        if command.verb == "move_to":
            if pose is None:
                return None
            return Pose(command.args["x"], command.args["y"], pose.yaw_deg)
        if command.verb == "rotate":
            if pose is None:
                return None
            return Pose(pose.x, pose.y, wrap_degrees(pose.yaw_deg + float(command.args["deg"])))
        if command.verb == "home":
            return self._spec.home if self._spec is not None else None
        return pose

    def _send_stop_once(self, status: str) -> None:
        if self._stop_handled:
            return
        self._stop_handled = True
        try:
            result = self.robot.act("stop", {})
            ok = bool(isinstance(result, ActionResult) and result.ok)
            message = result.message if isinstance(result, ActionResult) else "invalid result"
            self._emit("emergency_stop", status=status, ok=ok, message=message)
            if not ok:
                self._print(f"warning: safety stop was not acknowledged: {message}")
        except Exception as exc:
            self._emit("emergency_stop", status=status, ok=False, error=self._safe_error(exc))
            self._print(f"warning: safety stop failed: {self._safe_error(exc)}")

    # -- finalisation -----------------------------------------------------
    def _should_capture_final(self, status: str) -> bool:
        if status not in _NORMAL_ENDINGS:
            return False
        return True

    def _build_result(self, status: str, summary: str, error: str | None) -> RunResult:
        final_record = None
        if self._last_obs is not None:
            final_record = {
                "step": self._last_obs.step,
                "summary": self._last_obs.short(),
                "payload": self._last_obs.payload(),
            }
        usage = self._usage.to_dict()
        if usage.get("total_tokens") is None and usage.get("input_tokens") is not None and usage.get("output_tokens") is not None:
            usage["total_tokens"] = int(usage["input_tokens"]) + int(usage["output_tokens"])
        spec = self._spec
        return RunResult(
            status=status,
            summary=summary,
            turns=self._turns,
            commands=self._commands,
            denied=self._denied,
            errors=self._errors,
            elapsed_s=round(self._elapsed(), 3),
            usage=usage,
            error=error,
            mode=self._mode,
            provider=self.provider.name,
            robot=spec.name if spec is not None else "",
            run_dir=str(self.recorder.run_dir) if self.recorder is not None else None,
            final_observation=final_record,
        )

    def _emit_session_end(self, result: RunResult) -> None:
        self._emit(
            "session_end",
            status=result.status,
            summary=result.summary,
            turns=result.turns,
            commands=result.commands,
            denied=result.denied,
            errors=result.errors,
            elapsed_s=result.elapsed_s,
            usage=result.usage,
            error=result.error,
            mode=result.mode,
            final_observation=result.final_observation,
        )

    # -- small formatting helpers -----------------------------------------
    def _timeout_summary(self) -> str:
        return f"Stopped after the time limit ({self.config.max_seconds:g}s)."

    def _stuck_summary(self) -> str:
        reason = f" Last problem: {self._last_problem}." if self._last_problem else ""
        return f"Stopped after {self.config.max_problems} consecutive problems.{reason}"

    def _halt_note(self, ctx: _TurnContext) -> str:
        if ctx.halt_kind in {"denied", "confirmation_declined", "failed", "rejected"}:
            return "The plan was halted at this line; any later lines in the same reply were not run."
        return ""


__all__ = ["DRY_RUN", "LIVE", "Engine", "RunConfig", "RunResult", "StopSignal"]
