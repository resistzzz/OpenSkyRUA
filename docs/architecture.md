# Architecture

OpenSkyRUA is a small harness, not a framework. It turns one task, one robot
adapter, and one streaming chat model into a closed loop:

```
observe -> plan (streamed command lines) -> safety gate -> act -> observe
```

The model never calls code and never gets a shell. Its only output is a short
line grammar; the harness parses each line, checks it against the robot's
declared safe envelope, executes it, and feeds the result back with a fresh
observation.

## Implementation diagrams

The current implementation has two runtimes that share the same provider, line
parser, safety gate, robot adapter, prompt history, and recorder:

![OpenSkyRUA architecture: Engine and DuplexEngine sharing the core components](diagrams/rua-lite-architecture.png)

The Live runtime adds background sensing, operator steering, streamed command
enqueueing, and one serialized actuator worker. Its plan lifecycle (including
the steering, drain, and finalization branches) is:

![OpenSkyRUA Live runtime plan lifecycle, including operator steering and drain](diagrams/rua-lite-live-flow.png)

Editable Mermaid sources and regeneration commands are in
[diagrams/README.md](diagrams/README.md). The rest of this page describes the
components and rules behind these diagrams.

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
| `engine.py` | Synchronous turn loop, streaming line dispatch, budgets, history, result statuses |
| `duplex.py` | Full-duplex Live runtime: sensor thread, serialized actuator worker, operator steering |
| `commands.py` | Line grammar and parser (`Command`, `RejectedLine`, prose) |
| `safety.py` | Deterministic allow/confirm/deny gate over `RobotSpec` |
| `prompt.py`, `wire.py` | System prompts (regular and Live), execution reports, steering messages, observation blocks |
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

`rualite live` runs the same grammar, gate, and safety default in the
concurrent Live runtime described below. It is also dry-run unless `--live` is
passed.

## Full-duplex Live session

`DuplexEngine` keeps a continuous session instead of the one-turn-at-a-time
loop:

```mermaid
flowchart LR
    S[Sensor thread] --> O[(Latest observation)]
    U[Operator stdin / API] --> Q[(Directive queue)]
    M[Model reader] --> C[Line parser]
    C --> A[(Serialized actuator queue)]
    A --> G[SafetyGate at execution]
    G --> W[Actuator worker]
    W --> R[Robot]
    W -->|reports| M
    O --> M
    Q --> M
```

- A daemon sensor thread samples `robot.observe()` at
  `observation_interval_s` (default 0.5 s) and logs observations while the model
  generates and commands execute.
- One persistent actuator worker owns all `robot.act()` and queued `observe`
  calls. Commands are gated inside the worker, against the pose known at
  execution time, and are never run concurrently with each other.
- The model reader stays request/response. Complete lines are parsed as they
  arrive. At the end of a generation, the harness waits for its queued work,
  sends a report and fresh observation, and starts the next request.
- An operator directive marks the active plan interrupted, abandons its current
  generation, discards jobs that have not started, and starts a new request
  after the in-flight action finishes. The report includes completed actions,
  dropped jobs, the directive, and a fresh observation.
- A refused or failed action also stops the active generation so the model can
  replan. An adapter exception or invalid action result ends the session with
  `robot_error`. A blocking action that is already executing still finishes.

The harness is full duplex in its sensing, steering, and execution paths. The
chat provider boundary is not: an OpenAI-compatible request cannot receive
observations during the same HTTP response. Steering therefore interrupts and
re-calls the model rather than feeding the active token stream. See
[live.md](live.md) for the complete behavior, controls, and limits.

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
- each raw assistant reply,
- an `EXECUTION_REPORT` user message with per-line results and a fresh
  observation, and
- in a Live session, `LIVE USER DIRECTIVE` messages when the operator steers.

The Live prompt labels steering messages as urgent operator input. A chat
provider receives the newest observation and action report at the next request;
the sensor thread continues sampling in between.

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

In a Live session the parser and operator may run concurrently, but the
`SafetyGate` call and `robot.act()` still happen in the same serialized worker.
Queued commands are therefore not approved against a stale pose.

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

The regular `Engine` is synchronous and single-threaded. `DuplexEngine` is the
explicit concurrent runtime, with these edges:

- A sensor thread samples observations at a configurable interval.
- A single actuator worker serializes commands and queued inline observations.
  The safety gate runs inside that worker at execution time.
- A model reader thread can be abandoned when a directive arrives. A new reader
  starts even if the old provider stream has not physically closed; output from
  the abandoned stream is ignored.
- The main Live loop polls directives, action counters, model events, and
  budgets. Operator steering never calls the model directly.
- When an adapter does not declare `supports_concurrent_io`, the Live runtime
  wraps `observe()` and `act()` in one internal lock, so the sensor thread can
  only sample between commands. Built-in simulator/process adapters remain
  safe; hardware adapters that can observe during a command can opt in. See
  [robot-adapters.md](robot-adapters.md).
- The e-stop file watcher is a daemon thread that only latches a stop signal.
- The MCP server still runs regular `Engine` tasks. It allows one background
  task at a time and holds a robot lock for its whole duration. `rua_act` /
  `rua_observe` refuse while the robot is busy. `rua_stop` signals the task
  without needing the robot lock. Live sessions are currently CLI/programmatic
  only.
- In-flight hardware actions are interrupted only as far as the adapter allows.
  Hardware e-stops remain the primary safety mechanism.

## Why these pieces

The line grammar, streamed dispatch, model-agnostic thin HTTP adapters, dry-run
default, local telemetry, and MCP surface are design ideas borrowed from
[Freefall](https://github.com/walidboulanouar/freefall)'s CUA harness. The
robot-use-agent framing and the focus on native robot interfaces are informed
by [OpenRUA](https://github.com/terminalworld/OpenRUA). OpenSkyRUA is an
independent MIT project; it does not reuse those projects' code.

Compared with those projects, this harness deliberately gives up some things:
there is no workspace for generated code, no container orchestration, no voice
UI, and no native realtime model connector. The Live runtime adds concurrent
sensing and steering, while the chat provider boundary remains
request/response. Those choices keep the moving parts small and make the gate
auditable.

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
