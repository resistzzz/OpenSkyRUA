# Architecture

RUA Lite is a small harness, not a framework. It turns one task, one robot
adapter, and one streaming chat model into a closed loop:

```
observe -> plan (streamed command lines) -> safety gate -> act -> observe
```

The model never calls code and never gets a shell. Its only output is a short
line grammar; the harness parses each line, checks it against the robot's
declared safe envelope, executes it, and feeds the result back with a fresh
observation.

## Component map

```mermaid
flowchart LR
    T[Task / CLI / MCP] --> E[Engine]
    E --> P[Chat provider]
    P -->|text stream| E
    E -->|one line at a time| C[Line parser]
    C --> G[SafetyGate]
    G -->|allow or confirmed| A[RobotAdapter]
    A --> R[Robot or simulator]
    R --> O[Observation]
    O --> E
    E --> L[RunRecorder<br/>events.jsonl + frames + summary]
    L --> P2[rualite replay]
    subgraph Providers
      P --- OC[OpenAI-compatible]
      P --- DS[DeepSeek]
      P --- AN[Anthropic]
      P --- GM[Gemini]
      P --- DM[Offline demo]
    end
    subgraph Adapters
      A --- SIM[SimAdapter]
      A --- BR[BridgeAdapter<br/>JSONL process]
      A --- EX[Your adapter]
    end
```

| Module | Responsibility |
|---|---|
| `engine.py` | Turn loop, streaming line dispatch, budgets, history, result statuses |
| `commands.py` | Line grammar and parser (`Command`, `RejectedLine`, prose) |
| `safety.py` | Deterministic allow/confirm/deny gate over `RobotSpec` |
| `prompt.py`, `wire.py` | System prompt, execution reports, observation blocks |
| `providers/` | Thin streaming chat adapters + offline demo planner |
| `adapters/` | `RobotSpec` / observation / action contract; simulator and process bridge |
| `sim/` | Planar world, built-in scenes, pure-stdlib PNG camera renderer |
| `telemetry.py` | Run directories, append-only JSONL, summaries, redaction |
| `replay.py` | Human-readable run timeline and timing summary |
| `doctor.py` | Setup and safety-envelope checks |
| `mcp/server.py` | Stdio MCP server over the same gate and engine |
| `cli.py` | Subcommands and terminal experience |

## One turn

1. The engine builds a `ChatRequest` from a stable system prompt and the
   conversation history. The newest user message contains the latest
   observation and optional camera frame.
2. It consumes `provider.stream()` event by event. A line is parsed and
   processed **only when a newline for it has arrived**, so a model can plan
   several lines and the first accepted action runs while the model is still
   writing.
3. For each actuator command the gate checks capability, hard limits,
   workspace, and the current pose. In live mode, actions that the adapter
   explicitly marks as requiring confirmation are put to the human.
4. An allowed live command calls `robot.act()`. A successful action result may
   carry the new pose; if it does not, the pose becomes unknown and further
   `move_to` commands in the same reply are refused until a fresh observation.
5. The first refused line, confirmation decline, or failed action halts the
   rest of that reply. Complete lines that already ran stay run; the next turn
   receives an execution report and a fresh observation.
6. In live mode, turns repeat until the model calls `done`, says something with
   no other commands (`answered`), or a budget is reached.

Dry-run validates the same parser, gate, and limits, but never calls
`robot.act()`. The run ends after the first turn that contains actuator
commands unless that reply ends with `done`, so a preview does not pretend the
robot state changed. A dry-run reply that only observes or talks can continue
for another turn.

## Streaming and truncation

- Lines are dispatched on newlines. The trailing buffer is executed after a
  normal stream end even without a final newline.
- If the provider reports a `length` finish reason, the trailing unterminated
  buffer is **not** executed. The engine records truncation and tells the model
  on the next turn. This avoids running a command that was cut in half.
- Provider errors end the run with `provider_error`; the run directory still
  contains every event up to that point.
- Providers do not retry. A retried model request could duplicate an actuation;
  restarting a task is a human decision.

## History and images

The history uses plain `user` / `assistant` chat messages. It contains:

- the task, then
- each raw assistant reply, and
- an `EXECUTION_REPORT` user message with per-line results and a fresh
  observation.

Only the newest user message carries camera frames. Older frames stay in the
run's `frames/` directory and are not resent to the model. An observation that
arrives without frames does not leave old images attached. All of this keeps
vision context bounded without throwing away the audit trail.

## Safety boundary

The code checks every actuator line in `SafetyGate`; the model is never asked
"is this safe?". The adapter repeats the checks before driving hardware. This
is deliberate defence in depth:

```
model plan -> parser -> SafetyGate -> adapter re-check -> robot controller -> hardware e-stop
```

The harness cannot guarantee physical safety, collision avoidance, or emergency
stopping. See [safety.md](safety.md) for the complete model and its limits.

## Robot adapter boundary

A `RobotSpec` must declare enough envelope for every capability it advertises:
`move_to` needs `limits.max_step_m`, a rectangular `workspace`, and a pose in
observations; `rotate` and `wait` need their per-command limits; `home` needs a
declared home pose. Missing data fails closed at the gate. Adapters may declare
`confirm_actions` to keep the harness from sending selected commands without a
human approval. Observations can include compressed images; the engine writes
them under `frames/`.

The external bridge is a line-oriented JSON request/response protocol. The
bridge process owns the hardware and its own safety limits. See
[robot-adapters.md](robot-adapters.md).

## Concurrency

The core engine is synchronous and single-threaded. The important concurrency
edges are explicit:

- `BridgeAdapter` starts a reader thread for the child's stdout, but the
  protocol itself is request/response. A blocking `act` cannot be interrupted
  by another request through this adapter.
- The e-stop file watcher is a daemon thread that only latches a stop signal.
- The MCP server allows one background task at a time and holds a robot lock for
  its whole duration. `rua_act` / `rua_observe` refuse while the robot is busy.
  `rua_stop` signals the task without needing the robot lock.
- In-flight hardware actions are interrupted only as far as the adapter allows.
  Hardware e-stops remain the primary safety mechanism.

## Why these pieces

The line grammar, streamed dispatch, model-agnostic thin HTTP adapters, dry-run
default, local telemetry, and MCP surface are design ideas borrowed from
[Freefall](https://github.com/walidboulanouar/freefall)'s CUA harness. The
robot-use-agent framing and the focus on native robot interfaces are informed
by [OpenRUA](https://github.com/terminalworld/OpenRUA). RUA Lite is an
independent MIT project; it does not reuse those projects' code.

Compared with those projects, this harness deliberately gives up some things:
there is no workspace for generated code, no container orchestration, no
benchmark suite, and no voice UI. Those choices keep the moving parts small and
make the gate auditable.

## Finite state of a run

The final status is one of the following. Status and mode are separate: a
dry-run whose plan calls `done` has status `done` and mode `dry-run`; check the
mode and the CLI note, not the status alone.

| Status | Meaning |
|---|---|
| `done` | The model called `done` |
| `answered` | The model only talked and did not call `done` |
| `dry_run` | A dry-run plan was validated and nothing was actuated |
| `no_action` | Empty reply or repeated replies with no command lines |
| `stopped` | External stop, Ctrl+C, e-stop file, or a live `stop` command |
| `max_turns` | Turn budget exhausted |
| `max_commands` | Robot-command budget exhausted |
| `timeout` | Wall-clock budget exhausted |
| `stuck` | Repeated refusals, failures, or empty-format replies |
| `provider_error` | Model transport/API error |
| `robot_error` | Adapter describe/observe/act error |
| `error` | Unexpected harness error |

The run's `summary.json`, final `session_end` event, and `rualite replay` all
report the same status and counters.
