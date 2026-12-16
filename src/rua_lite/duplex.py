"""Full-duplex Live mode for OpenSkyRUA.

The regular engine runs a strict observe -> stream one model reply -> execute
-> observe loop.  This module adds an operator-facing Live session inspired by
Freefall's Live mode:

* a background sensor thread keeps sampling the robot;
* one serialized actuator worker executes streamed commands while the model is
  still writing;
* the operator can inject a new directive at any time, which interrupts the
  active generation and discards commands that have not started yet;
* the model is called again with the completed-action report and the newest
  observation.

Chat-completion providers are request/response APIs, so the provider itself is
not called as a persistent audio/realtime session.  The agent runtime is
full duplex (continuous input, steering, action execution), while the provider
boundary remains turn based.  The system prompt and event log make that
boundary explicit.
"""

from __future__ import annotations

import math
import queue
import threading
import time
from collections.abc import Callable
from contextlib import nullcontext
from dataclasses import dataclass, field
from typing import Any

from .commands import Command, RejectedLine, describe_command, parse_line
from .engine import Engine, RunConfig
from .prompt import build_live_system_prompt, live_user_message, report_user_message
from .providers.base import ChatProvider, ChatRequest, StreamEvent, Usage
from .safety import CONFIRM, DENY, Verdict
from .telemetry import RunRecorder
from .types import ActionResult, Observation, RobotSpec


@dataclass
class DuplexConfig(RunConfig):
    """Configuration for a full-duplex Live session."""

    observation_interval_s: float = 0.5

    def __post_init__(self) -> None:
        super().__post_init__()
        interval = self.observation_interval_s
        if isinstance(interval, bool) or not isinstance(interval, (int, float)):
            raise ValueError("observation_interval_s must be a positive number")
        if not math.isfinite(float(interval)) or float(interval) <= 0:
            raise ValueError("observation_interval_s must be a positive finite number")
        self.observation_interval_s = float(interval)


@dataclass
class _DuplexPlan:
    """Mutable state for one model generation in a Live session."""

    plan_id: int
    turn: int
    started_at: float = field(default_factory=time.perf_counter)
    raw_parts: list[str] = field(default_factory=list)
    buffer: str = ""
    reports: list[tuple[str, str, str]] = field(default_factory=list)
    pending: int = 0
    stream_done: bool = False
    stream_error: str | None = None
    finish_reason: str | None = None
    usage: Usage = field(default_factory=Usage)
    done_summary: str | None = None
    halted: bool = False
    halt_kind: str | None = None
    halt_reason: str = ""
    canceled_by_user: bool = False
    user_directives: list[str] = field(default_factory=list)
    parsed_any: bool = False
    actuator_seen: bool = False
    observe_requested: bool = False
    said: list[str] = field(default_factory=list)
    rejected_count: int = 0
    truncated: bool = False
    first_token_ms: float | None = None
    dropped_commands: int = 0
    terminal_status: str | None = None
    terminal_summary: str = ""
    terminal_error: str | None = None
    reader_stop_requested: bool = False
    reader: _ModelReader | None = None
    response_emitted: bool = False
    cancel_event: threading.Event = field(default_factory=threading.Event)


@dataclass(frozen=True)
class _ModelChunk:
    plan_id: int
    event: StreamEvent


@dataclass(frozen=True)
class _ModelEnd:
    plan_id: int
    error: str | None
    finish_reason: str | None
    usage: Usage


class _ModelReader:
    """Own one provider request and pump its chunks into the engine queue."""

    def __init__(
        self,
        engine: DuplexEngine,
        plan: _DuplexPlan,
        request: ChatRequest,
        events: queue.Queue[Any],
    ) -> None:
        self._engine = engine
        self._plan_id = plan.plan_id
        self._request = request
        self._events = events
        self._cancel = plan.cancel_event
        self.thread = threading.Thread(
            target=self._run,
            name=f"rua-lite-model-{plan.plan_id}",
            daemon=True,
        )

    def start(self) -> None:
        self.thread.start()

    def cancel(self) -> None:
        self._cancel.set()

    def _run(self) -> None:
        usage = Usage()
        finish_reason: str | None = None
        error: str | None = None
        iterator: Any = None
        try:
            try:
                iterator = self._engine.provider.stream(self._request)
            except Exception as exc:
                error = self._engine._safe_error(exc)
            if iterator is not None:
                while not self._cancel.is_set():
                    try:
                        event = next(iterator)
                    except StopIteration:
                        break
                    except Exception as exc:
                        error = self._engine._safe_error(exc)
                        break
                    if event.usage is not None:
                        usage.merge(event.usage)
                    if event.finish_reason:
                        finish_reason = event.finish_reason
                    if self._cancel.is_set():
                        break
                    if event.text:
                        self._events.put(_ModelChunk(self._plan_id, event))
        finally:
            if iterator is not None:
                close = getattr(iterator, "close", None)
                if callable(close):
                    try:
                        close()
                    except Exception:
                        pass
            if not self._cancel.is_set():
                self._events.put(
                    _ModelEnd(
                        self._plan_id,
                        error=error,
                        finish_reason=finish_reason,
                        usage=usage,
                    )
                )


@dataclass
class _ActionJob:
    kind: str
    plan: _DuplexPlan
    command: Command | None = None
    described: str = ""


class DuplexEngine(Engine):
    """An interactive, continuously observing RUA session."""

    def __init__(
        self,
        *,
        provider: ChatProvider,
        robot: Any,
        config: DuplexConfig,
        recorder: RunRecorder | None = None,
        printer: Callable[[str], None] | None = None,
        confirmer: Callable[[Command, Verdict], bool] | None = None,
        stop_signal: Any = None,
    ) -> None:
        if not isinstance(config, DuplexConfig):
            raise TypeError("DuplexEngine requires a DuplexConfig")
        super().__init__(
            provider=provider,
            robot=robot,
            config=config,
            recorder=recorder,
            printer=printer,
            confirmer=confirmer,
            stop_signal=stop_signal,
        )

    # -- lifecycle --------------------------------------------------------
    def _reset_runtime(self) -> None:
        super()._reset_runtime()
        self._events: queue.Queue[Any] = queue.Queue()
        self._user_queue: queue.Queue[str] = queue.Queue()
        self._action_queue: queue.Queue[Any] = queue.Queue()
        self._plan: _DuplexPlan | None = None
        self._plan_seq = 0
        self._pending_directives: list[str] = []
        self._fatal: tuple[str, str, str | None] | None = None
        self._readers: list[_ModelReader] = []
        self._obs_thread: threading.Thread | None = None
        self._action_thread: threading.Thread | None = None
        self._obs_stop = threading.Event()
        self._shutdown = threading.Event()
        self._accepting_input = False
        self._io_lock: threading.RLock | None = (
            None if getattr(self.robot, "supports_concurrent_io", False) else threading.RLock()
        )
        self._observe_lock = threading.RLock()
        self._print_lock = threading.RLock()

    @property
    def accepts_user_input(self) -> bool:
        return self._accepting_input and not self._shutdown.is_set()

    def submit_user_text(self, text: str) -> bool:
        """Queue an operator directive for the active live session."""
        if not self.accepts_user_input:
            return False
        cleaned = str(text).strip()
        if not cleaned:
            return False
        self._user_queue.put(cleaned)
        return True

    def _print(self, message: str) -> None:
        with self._print_lock:
            super()._print(message)

    def _build_system_prompt(self, spec: RobotSpec) -> str:
        return build_live_system_prompt(spec, dry_run=self.config.dry_run, vision=self.config.vision)

    def _setup(self) -> None:
        super()._setup()
        self._emit(
            "duplex_start",
            observation_interval_s=self.config.observation_interval_s,
            adapter_concurrent_io=getattr(self.robot, "supports_concurrent_io", False),
            runtime="full-duplex",
        )
        self._print(
            "session: full-duplex Live — sensor sampling every "
            f"{self.config.observation_interval_s:g}s; commands use one serialized actuator queue"
        )

    def _io_guard(self) -> Any:
        lock = self._io_lock
        return lock if lock is not None else nullcontext()

    def _observe(self, *, reason: str, announce: bool = True) -> Observation:
        with self._observe_lock, self._io_guard():
            return super()._observe(reason=reason, announce=announce)

    # -- threads ----------------------------------------------------------
    def _start_background_threads(self) -> None:
        self._obs_thread = threading.Thread(
            target=self._observation_loop,
            name="rua-lite-live-sensor",
            daemon=True,
        )
        self._action_thread = threading.Thread(
            target=self._action_loop,
            name="rua-lite-live-actuator",
            daemon=True,
        )
        self._obs_thread.start()
        self._action_thread.start()

    def _shutdown_live(self) -> None:
        self._accepting_input = False
        self._shutdown.set()
        with self._state_lock:
            plan = self._plan
            if plan is not None:
                plan.halted = True
                plan.reader_stop_requested = True
                plan.cancel_event.set()
        for reader in list(self._readers):
            reader.cancel()
        self._obs_stop.set()
        if self._action_thread is not None and self._action_thread.is_alive():
            self._action_queue.put(None)
            self._action_thread.join()
        if self._obs_thread is not None and self._obs_thread.is_alive():
            self._obs_thread.join()
        for reader in list(self._readers):
            if reader.thread.is_alive():
                reader.thread.join(timeout=0.05)
        self._plan = None

    def _observation_loop(self) -> None:
        interval = float(self.config.observation_interval_s)
        while not self._obs_stop.wait(interval):
            with self._state_lock:
                has_fatal = self._fatal is not None
            if self._stop.is_set() or has_fatal:
                return
            try:
                self._observe(reason="live", announce=False)
            except Exception as exc:
                message = self._safe_error(exc)
                self._record_fatal("robot_error", f"Robot error: {message}", message)
                return

    def _record_fatal(self, status: str, summary: str, error: str | None) -> None:
        with self._state_lock:
            if self._fatal is None:
                self._fatal = (status, summary, error)

    # -- planning loop ----------------------------------------------------
    def _global_terminal(self) -> tuple[str, str, str | None] | None:
        with self._state_lock:
            fatal = self._fatal
        if fatal is not None:
            return fatal
        if self._stop.is_set():
            return "stopped", f"Stopped: {self._stop.reason}", None
        if self._elapsed() > self.config.max_seconds:
            return "timeout", self._timeout_summary(), None
        return None

    def _drive(self) -> tuple[str, str, str | None]:
        self._accepting_input = True
        self._start_background_threads()
        try:
            while True:
                terminal = self._global_terminal()
                if terminal is not None:
                    return terminal
                if self._turns >= self.config.max_turns:
                    return (
                        "max_turns",
                        f"Stopped after {self.config.max_turns} turns without done.",
                        None,
                    )
                self._absorb_user_input(None)
                started = self._start_plan()
                if started is not None:
                    return started
                plan = self._plan
                if plan is None:  # defensive: _start_plan must set one
                    return "error", "Internal error: live plan was not created.", None
                terminal = self._wait_for_plan(plan)
                if terminal is not None:
                    return terminal
                terminal = self._finalize_plan(plan)
                if terminal is not None:
                    return terminal
                self._plan = None
        finally:
            self._shutdown_live()

    def _start_plan(self) -> tuple[str, str, str | None] | None:
        if self._turns >= self.config.max_turns:
            return "max_turns", f"Stopped after {self.config.max_turns} turns without done.", None
        with self._state_lock:
            pending = list(self._pending_directives)
            self._pending_directives.clear()
        if pending:
            try:
                observation = self._observe(reason="steer", announce=True)
            except Exception as exc:
                message = self._safe_error(exc)
                return "robot_error", f"Robot error: {message}", message
            directive = " ; ".join(pending)
            self._append_user(
                live_user_message(directive, observation, vision=self.config.vision),
                observation,
            )
            self._emit("steer_applied", text=directive, interrupted_turn=None)

        request = ChatRequest(
            system=self._system_prompt,
            messages=tuple(self._history),
            max_tokens=self.config.max_tokens,
            temperature=self.config.temperature,
        )
        self._turns += 1
        self._turn = self._turns
        self._plan_seq += 1
        plan = _DuplexPlan(plan_id=self._plan_seq, turn=self._turn)
        reader = _ModelReader(self, plan, request, self._events)
        plan.reader = reader
        self._plan = plan
        self._readers.append(reader)
        self._emit(
            "model_request",
            turn=plan.turn,
            message_count=len(request.messages),
            chars=sum(len(message.text) for message in request.messages),
            image_count=sum(len(message.images) for message in request.messages),
            max_tokens=request.max_tokens,
            temperature=request.temperature,
            runtime="full-duplex",
        )
        self._print(f"turn {plan.turn}: planning")
        reader.start()
        return None

    def _wait_for_plan(self, plan: _DuplexPlan) -> tuple[str, str, str | None] | None:
        while True:
            self._absorb_user_input(plan)
            terminal = self._global_terminal()
            if terminal is not None:
                return terminal
            with self._state_lock:
                ready = (
                    plan.stream_done
                    or plan.halted
                    or plan.canceled_by_user
                    or plan.done_summary is not None
                ) and plan.pending == 0
            if ready:
                return None
            try:
                event = self._events.get(timeout=0.02)
            except queue.Empty:
                continue
            if isinstance(event, _ModelChunk):
                if event.plan_id != plan.plan_id:
                    continue
                if plan.canceled_by_user or plan.halted or plan.done_summary is not None:
                    continue
                self._handle_model_chunk(plan, event)
            elif isinstance(event, _ModelEnd):
                if event.plan_id != plan.plan_id:
                    continue
                if plan.reader_stop_requested or plan.canceled_by_user or plan.halted:
                    continue
                self._handle_model_end(plan, event)

    def _absorb_user_input(self, plan: _DuplexPlan | None) -> None:
        while True:
            try:
                raw = self._user_queue.get_nowait()
            except queue.Empty:
                break
            text = str(raw).strip()
            if not text:
                continue
            if plan is None:
                with self._state_lock:
                    self._pending_directives.append(text)
                self._emit("user_input", text=text, interrupted=False, runtime="full-duplex")
                continue
            with self._state_lock:
                plan.user_directives.append(text)
                plan.canceled_by_user = True
                plan.reader_stop_requested = True
                plan.cancel_event.set()
            self._emit(
                "user_input",
                turn=plan.turn,
                text=text,
                interrupted=True,
                runtime="full-duplex",
            )
            self._print(f"operator steering: {text}")

    # -- model stream -----------------------------------------------------
    def _handle_model_chunk(self, plan: _DuplexPlan, event: _ModelChunk) -> None:
        text = event.event.text
        if not text:
            return
        if plan.first_token_ms is None:
            plan.first_token_ms = (time.perf_counter() - plan.started_at) * 1000.0
        plan.raw_parts.append(text)
        plan.buffer += text
        while True:
            newline = plan.buffer.find("\n")
            if newline < 0:
                break
            line = plan.buffer[:newline].rstrip("\r")
            plan.buffer = plan.buffer[newline + 1 :]
            should_stop = self._handle_model_line(plan, line)
            if plan.halted or plan.canceled_by_user:
                plan.buffer = ""
                break
            if should_stop:
                plan.buffer = ""
                break

    def _handle_model_end(self, plan: _DuplexPlan, event: _ModelEnd) -> None:
        plan.stream_done = True
        plan.stream_error = event.error
        plan.finish_reason = event.finish_reason
        plan.usage = event.usage
        if event.finish_reason == "length":
            plan.truncated = True
        if (
            event.error is None
            and not plan.halted
            and plan.done_summary is None
            and plan.buffer.strip()
            and event.finish_reason != "length"
        ):
            leftover = plan.buffer.strip()
            plan.buffer = ""
            self._handle_model_line(plan, leftover)

    def _handle_model_line(self, plan: _DuplexPlan, line: str) -> bool:
        if self._stop.is_set():
            plan.terminal_status = "stopped"
            plan.terminal_summary = f"Stopped: {self._stop.reason}"
            plan.halted = True
            plan.cancel_event.set()
            plan.reader_stop_requested = True
            return True
        if self._elapsed() > self.config.max_seconds:
            plan.terminal_status = "timeout"
            plan.terminal_summary = self._timeout_summary()
            plan.halted = True
            plan.cancel_event.set()
            plan.reader_stop_requested = True
            return True

        parsed = parse_line(line)
        if parsed is None:
            return False
        if isinstance(parsed, RejectedLine):
            plan.parsed_any = True
            plan.rejected_count += 1
            with self._state_lock:
                plan.reports.append(("REFUSED", parsed.raw, parsed.reason))
                self._denied += 1
                self._problems += 1
                self._last_problem = f"invalid line: {parsed.reason}"
            plan.halted = True
            plan.halt_kind = "rejected"
            plan.halt_reason = parsed.reason
            plan.cancel_event.set()
            plan.reader_stop_requested = True
            self._emit("line", turn=plan.turn, kind="rejected", raw=parsed.raw, reason=parsed.reason)
            self._print(f"! invalid line: {parsed.reason} ({parsed.raw})")
            return True

        command = parsed
        plan.parsed_any = True
        described = describe_command(command)
        self._emit(
            "line",
            turn=plan.turn,
            kind="command",
            verb=command.verb,
            command=described,
            raw=command.raw,
        )

        if command.verb == "say":
            text = str(command.args["text"])
            plan.said.append(text)
            with self._state_lock:
                plan.reports.append(("SAID", command.raw, text))
            self._emit("say", turn=plan.turn, text=text)
            self._print(f'say: "{text}"')
            return False

        if command.verb == "done":
            summary = str(command.args["summary"])
            plan.done_summary = summary
            plan.cancel_event.set()
            plan.reader_stop_requested = True
            self._emit("done", turn=plan.turn, summary=summary)
            self._print(f"done requested: {summary}")
            return True

        if command.verb == "observe":
            plan.observe_requested = True
            self._enqueue_action(plan, _ActionJob(kind="observe", plan=plan, described=described))
            return False

        plan.actuator_seen = True
        with self._state_lock:
            self._actuator_lines += 1
            over_limit = self._actuator_lines > self.config.max_commands
        if over_limit:
            plan.terminal_status = "max_commands"
            plan.terminal_summary = f"Stopped after reaching the command limit ({self.config.max_commands})."
            plan.halted = True
            plan.cancel_event.set()
            plan.reader_stop_requested = True
            self._emit("command_limit", turn=plan.turn, limit=self.config.max_commands)
            self._print(f"! command limit reached ({self.config.max_commands})")
            return True
        self._enqueue_action(plan, _ActionJob(kind="command", plan=plan, command=command, described=described))
        return False

    def _enqueue_action(self, plan: _DuplexPlan, job: _ActionJob) -> None:
        with self._state_lock:
            plan.pending += 1
        self._action_queue.put(job)

    # -- actuator / sensor worker ----------------------------------------
    def _action_loop(self) -> None:
        while True:
            job = self._action_queue.get()
            if job is None:
                return
            try:
                self._execute_job(job)
            except Exception as exc:
                self._handle_worker_exception(job, exc)
            finally:
                with self._state_lock:
                    job.plan.pending = max(0, job.plan.pending - 1)

    def _job_is_stale(self, plan: _DuplexPlan) -> bool:
        with self._state_lock:
            return bool(
                self._shutdown.is_set()
                or self._stop.is_set()
                or self._fatal is not None
                or plan.canceled_by_user
                or plan.halted
                or plan.terminal_status is not None
            )

    def _execute_job(self, job: _ActionJob) -> None:
        plan = job.plan
        if self._job_is_stale(plan):
            with self._state_lock:
                plan.dropped_commands += 1
            return
        if job.kind == "observe":
            self._execute_observe(plan, job)
            return
        assert job.command is not None
        self._execute_command(plan, job, job.command)

    def _execute_observe(self, plan: _DuplexPlan, job: _ActionJob) -> None:
        try:
            observation = self._observe(reason="inline", announce=True)
        except Exception as exc:
            message = self._safe_error(exc)
            with self._state_lock:
                plan.terminal_status = "robot_error"
                plan.terminal_summary = f"Robot error: {message}"
                plan.terminal_error = message
                plan.halted = True
                plan.halt_kind = "robot_error"
                plan.halt_reason = message
                plan.cancel_event.set()
                plan.reader_stop_requested = True
            self._emit("action", turn=plan.turn, command=job.described, ok=False, error=message)
            self._print(f"  failed: {message}")
            return
        with self._state_lock:
            plan.reports.append(("OBSERVED", job.described, observation.short()))

    def _execute_command(self, plan: _DuplexPlan, job: _ActionJob, command: Command) -> None:
        described = job.described
        self._print(f"> {described}")
        with self._state_lock:
            pose = self._current_pose
        assert self._gate is not None
        gate_t0 = time.perf_counter()
        verdict = self._gate.check(command, pose)
        gate_ms = (time.perf_counter() - gate_t0) * 1000.0
        self._emit(
            "verdict",
            turn=plan.turn,
            command=described,
            verdict=verdict.outcome,
            reason=verdict.reason,
            gate_ms=round(gate_ms, 3),
            pose=pose.to_dict() if pose else None,
        )

        if verdict.outcome == DENY:
            with self._state_lock:
                self._denied += 1
                self._problems += 1
                self._last_problem = f"{described} refused: {verdict.reason}"
                plan.reports.append(("REFUSED", described, verdict.reason))
            plan.halted = True
            plan.halt_kind = "denied"
            plan.halt_reason = verdict.reason
            plan.cancel_event.set()
            plan.reader_stop_requested = True
            self._emit("action", turn=plan.turn, command=described, ok=False, dispatched=False, reason=verdict.reason)
            self._print(f"  refused: {verdict.reason}")
            return

        requires_confirmation = verdict.outcome == CONFIRM
        if requires_confirmation and not self.config.dry_run:
            approved, source = self._ask_confirmation(command, verdict)
            self._emit(
                "confirmation",
                turn=plan.turn,
                command=described,
                required=True,
                approved=approved,
                source=source,
                reason=verdict.reason,
            )
            if not approved:
                with self._state_lock:
                    self._denied += 1
                    self._problems += 1
                    self._last_problem = f"confirmation declined for {described}"
                    plan.reports.append(("REFUSED", described, "confirmation declined"))
                plan.halted = True
                plan.halt_kind = "confirmation_declined"
                plan.halt_reason = "confirmation declined"
                plan.cancel_event.set()
                plan.reader_stop_requested = True
                self._emit(
                    "action",
                    turn=plan.turn,
                    command=described,
                    ok=False,
                    dispatched=False,
                    reason="confirmation declined",
                )
                self._print("  refused: confirmation declined")
                return
        elif requires_confirmation:
            self._emit(
                "confirmation",
                turn=plan.turn,
                command=described,
                required=True,
                approved=None,
                source="dry-run",
                reason=verdict.reason,
            )

        if self.config.dry_run:
            self._emit(
                "action",
                turn=plan.turn,
                command=described,
                ok=True,
                dispatched=False,
                dry_run=True,
                message="validated (not executed)",
                would_confirm=requires_confirmation,
            )
            with self._state_lock:
                self._commands += 1
                plan.reports.append(
                    ("DRY-RUN", described, "validated; would run in live mode" if not requires_confirmation else "validated; would require confirmation")
                )
                self._current_pose = self._preview_pose(command)
            self._print("  dry-run: validated (not executed)")
            return

        # A steering message or stop request may have arrived while this job
        # was waiting for confirmation or reading the pose. Re-check before
        # the adapter is allowed to move.
        if self._job_is_stale(plan):
            with self._state_lock:
                plan.reports.append(("CANCELLED", described, "plan interrupted before execution"))
                plan.dropped_commands += 1
            self._print("  cancelled: plan interrupted before execution")
            return

        action_t0 = time.perf_counter()
        try:
            with self._io_guard():
                result = self.robot.act(command.verb, command.args)
        except Exception as exc:
            action_ms = (time.perf_counter() - action_t0) * 1000.0
            message = self._safe_error(exc)
            occurrence = f"{described} failed: {message}"
            with self._state_lock:
                self._errors += 1
                self._problems += 1
                self._last_problem = occurrence
                self._current_pose = None
                plan.reports.append(("FAILED", described, message))
                plan.terminal_status = "robot_error"
                plan.terminal_summary = f"Robot error: {message}"
                plan.terminal_error = message
            plan.halted = True
            plan.halt_kind = "failed"
            plan.halt_reason = message
            plan.cancel_event.set()
            plan.reader_stop_requested = True
            self._emit(
                "action",
                turn=plan.turn,
                command=described,
                ok=False,
                dispatched=True,
                error=message,
                ms=round(action_ms, 2),
            )
            self._print(f"  failed: {message}")
            return

        action_ms = (time.perf_counter() - action_t0) * 1000.0
        if not isinstance(result, ActionResult):
            message = "adapter returned a value that is not an ActionResult"
            with self._state_lock:
                self._errors += 1
                self._problems += 1
                self._last_problem = f"{described} failed: {message}"
                self._current_pose = None
                plan.reports.append(("FAILED", described, message))
                plan.terminal_status = "robot_error"
                plan.terminal_summary = f"Robot error: {message}"
                plan.terminal_error = message
            plan.halted = True
            plan.halt_kind = "failed"
            plan.halt_reason = message
            plan.cancel_event.set()
            plan.reader_stop_requested = True
            self._emit(
                "action",
                turn=plan.turn,
                command=described,
                ok=False,
                dispatched=True,
                error=message,
                ms=round(action_ms, 2),
            )
            self._print(f"  failed: {message}")
            return

        self._emit(
            "action",
            turn=plan.turn,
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
            with self._state_lock:
                self._commands += 1
                self._problems = 0
                self._current_pose = result.pose
                plan.reports.append(("OK", described, result.message))
            self._print(f"  ok: {result.message}" if result.message else "  ok")
            if command.verb == "stop":
                with self._state_lock:
                    plan.terminal_status = "stopped"
                    plan.terminal_summary = "A live stop was requested by the model."
                plan.halted = True
                plan.halt_kind = "stop"
                plan.halt_reason = plan.terminal_summary
                plan.cancel_event.set()
                plan.reader_stop_requested = True
            return

        with self._state_lock:
            self._commands += 1
            self._errors += 1
            self._problems += 1
            self._last_problem = f"{described} failed: {result.message}"
            self._current_pose = None
            plan.reports.append(("FAILED", described, result.message))
        plan.halted = True
        plan.halt_kind = "failed"
        plan.halt_reason = result.message or "action failed"
        plan.cancel_event.set()
        plan.reader_stop_requested = True
        self._print(f"  failed: {result.message}" if result.message else "  failed")
        if command.verb == "stop":
            with self._state_lock:
                plan.terminal_status = "robot_error"
                plan.terminal_summary = f"Stop command failed: {result.message or 'unknown robot error'}"
                plan.terminal_error = plan.terminal_summary

    def _handle_worker_exception(self, job: _ActionJob, exc: Exception) -> None:
        plan = job.plan
        message = self._safe_error(exc, with_type=True)
        with self._state_lock:
            self._errors += 1
            self._problems += 1
            self._last_problem = f"internal action worker error: {message}"
            plan.terminal_status = "error"
            plan.terminal_summary = f"Internal action worker error: {message}"
            plan.terminal_error = message
            plan.reports.append(("FAILED", job.described or job.kind, message))
        plan.halted = True
        plan.halt_kind = "error"
        plan.halt_reason = message
        plan.cancel_event.set()
        plan.reader_stop_requested = True
        self._emit("action", turn=plan.turn, command=job.described or job.kind, ok=False, error=message)
        self._print(f"internal action worker error: {message}")

    # -- finalisation -----------------------------------------------------
    def _finalize_plan(self, plan: _DuplexPlan) -> tuple[str, str, str | None] | None:
        self._absorb_user_input(plan)
        raw_text = "".join(plan.raw_parts)
        self._emit_model_response(plan)

        if plan.terminal_status is not None:
            self._emit(
                "turn_end",
                turn=plan.turn,
                status=plan.terminal_status,
                reason=plan.terminal_summary,
                commands=plan.reports,
            )
            return (
                plan.terminal_status,
                plan.terminal_summary or plan.terminal_status,
                plan.terminal_error,
            )

        if plan.canceled_by_user:
            return self._finish_steered_plan(plan)

        if plan.halted:
            return self._finish_halted_plan(plan)

        if plan.done_summary is not None:
            self._emit("turn_end", turn=plan.turn, status="done", summary=plan.done_summary)
            return "done", plan.done_summary, None

        if plan.stream_error is not None:
            message = plan.stream_error
            self._emit("provider_error", turn=plan.turn, error=message)
            self._print(f"model error: {message}")
            self._emit("turn_end", turn=plan.turn, status="provider_error", reason=message)
            return "provider_error", f"Model request failed: {message}", message

        with self._state_lock:
            problems = self._problems
            commands = self._commands
        if problems >= self.config.max_problems:
            summary = self._stuck_summary()
            self._emit("turn_end", turn=plan.turn, status="stuck", reason=summary)
            return "stuck", summary, None

        if self.config.dry_run and plan.actuator_seen:
            summary = f"Dry run: validated {commands} robot command(s); nothing was sent to the robot."
            self._emit("turn_end", turn=plan.turn, status="dry_run", summary=summary)
            return "dry_run", summary, None

        if not plan.parsed_any:
            if not raw_text.strip():
                self._emit("turn_end", turn=plan.turn, status="no_action", reason="empty response")
                return "no_action", "The model returned an empty response.", None
            if self._empty_retries >= 1:
                self._emit("turn_end", turn=plan.turn, status="no_action", reason="no commands after retry")
                return "no_action", "The model did not produce any usable commands.", None
            observation, terminal = self._fresh_observation()
            if terminal is not None:
                return terminal
            assert observation is not None
            notes = [
                "No command lines were found in your reply. Reply with command lines only, using the "
                "AVAILABLE COMMANDS from the system message."
            ]
            if plan.truncated:
                notes.append("Your response also hit the output-token limit.")
            self._append_assistant(raw_text)
            self._append_user(
                report_user_message(
                    plan.turn,
                    plan.reports,
                    observation,
                    vision=self.config.vision,
                    notes=notes,
                ),
                observation,
            )
            with self._state_lock:
                self._empty_retries += 1
                self._problems += 1
                self._last_problem = "model returned no command lines"
            self._emit("turn_end", turn=plan.turn, status="empty_response", turn_retry=True)
            return None

        if plan.said and not plan.actuator_seen and not plan.observe_requested and not plan.rejected_count:
            answer = "\n".join(plan.said)
            self._emit("turn_end", turn=plan.turn, status="answered", summary=answer)
            return "answered", answer, None

        observation, terminal = self._fresh_observation()
        if terminal is not None:
            return terminal
        assert observation is not None
        notes: list[str] = []
        if plan.truncated:
            notes.append(
                "The response hit the output-token limit. The final unfinished line was not executed; "
                "end every command with a newline and keep plans short."
            )
        self._append_assistant(raw_text)
        self._append_user(
            report_user_message(
                plan.turn,
                list(plan.reports),
                observation,
                vision=self.config.vision,
                notes=notes,
            ),
            observation,
        )
        self._empty_retries = 0
        self._emit(
            "turn_end",
            turn=plan.turn,
            status="continue",
            commands=list(plan.reports),
            reports_count=len(plan.reports),
        )
        return None

    def _finish_halted_plan(self, plan: _DuplexPlan) -> tuple[str, str, str | None] | None:
        with self._state_lock:
            problems = self._problems
        if problems >= self.config.max_problems:
            summary = self._stuck_summary()
            self._emit("turn_end", turn=plan.turn, status="stuck", reason=summary, commands=plan.reports)
            return "stuck", summary, None
        raw_text = "".join(plan.raw_parts)
        observation, terminal = self._fresh_observation()
        if terminal is not None:
            return terminal
        assert observation is not None
        notes = []
        if plan.halt_kind in {"denied", "confirmation_declined", "failed", "rejected"}:
            notes.append("The plan was halted at this line; any later lines in the same reply were not run.")
        if plan.truncated:
            notes.append(
                "The response hit the output-token limit. The final unfinished line was not executed; "
                "end every command with a newline and keep plans short."
            )
        self._append_assistant(raw_text)
        self._append_user(
            report_user_message(
                plan.turn,
                list(plan.reports),
                observation,
                vision=self.config.vision,
                notes=notes,
            ),
            observation,
        )
        self._empty_retries = 0
        self._emit(
            "turn_end",
            turn=plan.turn,
            status="continue",
            commands=list(plan.reports),
            reports_count=len(plan.reports),
            halt_kind=plan.halt_kind,
        )
        return None

    def _finish_steered_plan(self, plan: _DuplexPlan) -> tuple[str, str, str | None] | None:
        raw_text = "".join(plan.raw_parts)
        observation, terminal = self._fresh_observation()
        if terminal is not None:
            return terminal
        assert observation is not None
        self._absorb_user_input(plan)
        directives = list(plan.user_directives)
        if not directives:
            directives = ["Continue from the latest observation and report."]
        directive = " ; ".join(directives)
        notes: list[str] = []
        if plan.dropped_commands:
            notes.append(
                f"{plan.dropped_commands} queued command(s) were discarded when this plan was interrupted."
            )
        self._append_assistant(raw_text)
        self._append_user(
            live_user_message(
                directive,
                observation,
                reports=list(plan.reports),
                notes=notes,
                vision=self.config.vision,
            ),
            observation,
        )
        self._empty_retries = 0
        self._emit(
            "steer_applied",
            turn=plan.turn,
            text=directive,
            command_reports=len(plan.reports),
            dropped_commands=plan.dropped_commands,
        )
        self._emit(
            "turn_end",
            turn=plan.turn,
            status="steered",
            summary=directive,
            commands=list(plan.reports),
            reports_count=len(plan.reports),
        )
        return None

    def _fresh_observation(self) -> tuple[Observation | None, tuple[str, str, str | None] | None]:
        try:
            return self._observe(reason="turn", announce=True), None
        except Exception as exc:
            message = self._safe_error(exc)
            return None, ("robot_error", f"Robot error: {message}", message)

    def _emit_model_response(self, plan: _DuplexPlan) -> None:
        if plan.response_emitted:
            return
        plan.response_emitted = True
        finish_reason = plan.finish_reason
        if finish_reason is None:
            if plan.canceled_by_user:
                finish_reason = "canceled"
            elif plan.done_summary is not None:
                finish_reason = "done"
            elif plan.halted:
                finish_reason = "halted"
            elif plan.stream_done:
                finish_reason = "stop"
            else:
                finish_reason = "interrupted"
        with self._state_lock:
            self._usage.add(plan.usage)
        self._emit(
            "model_response",
            turn=plan.turn,
            text="".join(plan.raw_parts),
            latency_ms=round((time.perf_counter() - plan.started_at) * 1000.0, 2),
            first_token_ms=(
                round(plan.first_token_ms, 2) if plan.first_token_ms is not None else None
            ),
            usage=plan.usage.to_dict(),
            finish_reason=finish_reason,
            error=plan.stream_error,
            runtime="full-duplex",
        )


__all__ = ["DuplexConfig", "DuplexEngine"]
