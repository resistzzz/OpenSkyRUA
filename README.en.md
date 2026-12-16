<p align="center">
  <img src="assets/logo.svg" alt="OpenSkyRUA" width="640">
</p>

<p align="center">
  <b>Any model. Any robot. One safety gate.</b><br/>
  A small, offline-friendly, auditable open-source harness for Robot-Use Agents (RUAs).
</p>

<p align="center">
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-MIT-blue.svg" alt="License: MIT"></a>
  <a href="https://www.python.org/"><img src="https://img.shields.io/badge/python-3.10%2B-3776AB.svg" alt="Python 3.10+"></a>
  <img src="https://img.shields.io/badge/runtime%20dependencies-0-2ea44f.svg" alt="Zero runtime dependencies">
</p>

<p align="center">
  <a href="README.md">中文</a> · English ·
  <a href="docs/architecture.md">Architecture</a> ·
  <a href="docs/live.md">Live mode</a> ·
  <a href="docs/safety.md">Safety</a> ·
  <a href="docs/mcp.md">MCP</a>
</p>

A Robot-Use Agent uses a robot the way a Computer-Use Agent uses a computer.
**OpenSkyRUA** is a deliberately small harness: give it one task, one robot
adapter, and any streaming chat model, and it runs a closed
`observe -> plan -> safety gate -> act -> observe` loop.

It borrows the model-agnostic CUA harness ideas of
[Freefall](https://github.com/walidboulanouar/freefall) and the robot-use-agent
framing of [OpenRUA](https://github.com/terminalworld/OpenRUA), then makes a
specific trade-off: **no code workspace, no container orchestration, no model
tool-calling API**. What remains is a small, auditable action path. The core
uses only the Python standard library (Python 3.10+) and has zero runtime
dependencies.

Alongside the synchronous turn engine, `rualite live` provides a **full-duplex
Live session** inspired by Freefall's Live mode: continuous sensing, commands
executing while the model is still writing, and operator directives that can
interrupt the current plan. The chat providers remain request/response
streams, so this full-duplex behavior lives in the agent runtime; see
[Live mode](docs/live.md) for the exact boundary.

> **Branding and compatibility:** The project has been renamed from **RUA Lite**
> to **OpenSkyRUA**. Existing scripts keep working: the Python import remains
> `rua_lite`, the distribution remains `rua-lite`, the CLI remains `rualite`
> (alias `rua-lite`), the environment prefix remains `RUA_LITE_*`, and MCP
> identifiers plus benchmark schema IDs are unchanged. Historical benchmark
> archives, charts, and schema retain their original brand name.

![OpenSkyRUA offline demo: the simulator scene at the start and after the red cube is placed in the drop zone](assets/demo-before-after.png)

## 60-second start

No API key, no network, and no third-party runtime dependency:

```bash
python -m pip install -e .
rualite demo
rualite demo "Pick up the blue cube and place it in the drop zone."
rualite demo --scene examples/worlds/warehouse.json
```

`rualite demo` runs a scripted planner (not a language model) against the
built-in planar simulator. It exercises streaming command lines, the safety
gate, the gripper, the drop zone, and local logging:

```text
[  0.11s] > move_to 0.4427 0.2214
[  0.11s]   ok: moved to (0.443, 0.221)
[  0.11s] > move_to 0.8 0.4
[  0.11s]   ok: moved to (0.800, 0.400)
[  0.11s] > gripper close
[  0.11s]   ok: grasped red_cube
[  0.14s] observation 1: robot at (0.80, 0.40), yaw 0.0°, gripper closed, holding red_cube
...
[  0.14s] done: Placed red cube in drop zone.
...
result: done
summary: Placed red cube in drop zone.
turns: 2  commands: 7  refused: 0  errors: 0
```

Every run creates a local directory with a per-event JSONL log, camera frames,
the exact system prompt, and a `summary.json`:

```text
runs/20261215-234337-pick-up-the-red-cube-and-place-it-in/
├── task.txt
├── system_prompt.txt
├── events.jsonl
├── summary.json
└── frames/
```

Use `rualite replay` to print a readable timeline, per-turn model latency,
each command's result, and safety-gate timings.

## Use a real model

`rualite run` and `rualite mcp` are **dry-run** by default. The model receives
the robot spec, safety rules, and current observation and emits command lines;
the harness parses and checks them but does not send them to the robot. Add
`--live` only after reviewing the preview.

```bash
# Preview the first plan.
export OPENAI_API_KEY=...
rualite run "Pick up the red cube and place it in the drop zone." \
  --provider openai:YOUR_MODEL

# Let the simulator actually execute it.
rualite run "Pick up the red cube and place it in the drop zone." \
  --provider openai:YOUR_MODEL --live
```

Use an external process as the robot bridge (the simulator can be bridged too):

```bash
rualite doctor --robot-cmd "python examples/sim_bridge.py --no-render"
rualite run "Pick up the red cube and place it in the drop zone." \
  --provider demo --robot-cmd "python examples/sim_bridge.py --no-render" --live
```

For a ROS 2 / Nav2 robot, see [docs/ros2.md](docs/ros2.md). Its example bridge
is **not verified in CI against a live ROS 2 graph**. Wire a hardware e-stop
and start with small motions before running it on hardware.

## Full-duplex Live mode (preview)

`rualite live` (alias `rualite duplex`) runs one task as a continuous two-way
session:

- a background sensor thread keeps sampling via `observe()` at
  `--observe-interval`;
- complete command lines enter one **serialized actuator queue** while the
  model is still generating; the worker runs the safety gate again immediately
  before each `robot.act()`, using the newest known pose;
- a new directive typed into the terminal (or submitted from Python with
  `engine.submit_user_text()`) abandons the current generation, discards queued
  commands that have not started, lets an in-flight action finish, and asks the
  model again with the completed-action report, the directive, and a fresh
  observation;
- it is dry-run by default; only `--live` actuates. Stdin is reserved for
  operator directives by default.

```bash
# Start a full-duplex session against the simulator; type new directives while it runs.
rualite live "Pick up the red cube." --provider demo --live --no-render
```

Live sessions use the same command grammar, gate, and budgets as `rualite run`.
`/stop` (or `:stop`) and Ctrl+C request a stop; `--no-stdin` disables terminal
steering. Because stdin is reserved for steering, actions that require adapter
confirmation are refused unless `--yes` is passed. Use `--no-stdin` (or regular
`rualite run`) if you need interactive confirmation instead.

**Reproducible offline showcase:**

```bash
python examples/duplex_demo.py
```

The example deliberately slows the first actuator call so you can watch the full
sequence: an open model generation, an already-running move, background sensor
samples, an operator switch to the blue cube, the dropped queued command, and a
completed new plan. It prints the actual result, sample counts, and dropped
command count. Source:
[examples/duplex_demo.py](examples/duplex_demo.py).

**In the real LIBERO simulator:** [benchmarks/libero/live_demo.py](benchmarks/libero/live_demo.py)
runs the same `DuplexEngine` against the official LIBERO-Object task 0 and the
existing high-level pick/place adapter. It starts with the incomplete request
"Pick up the alphabet soup."; while the first LIBERO move is in progress, the
scripted operator supplies the official task. The first plan's not-yet-started
`gripper close` is dropped, the in-flight action completes, and the final check
reports `LIBERO task_success: True`. See
[benchmarks/libero/README.md](benchmarks/libero/README.md) for the command.

![OpenSkyRUA full-duplex Live demo in LIBERO](benchmarks/libero/results/live-demo/demo.gif)

**Model-layer boundary:** the built-in OpenAI-compatible, DeepSeek, Anthropic,
Gemini, and offline demo providers are request/response chat APIs. A model does
not receive new observations or action results while one HTTP response is being
generated; operator steering interrupts and re-calls the provider. "Full
duplex" here means the agent runtime senses, executes, and accepts directives
concurrently, not token-level realtime input inside a single generation. Native
realtime connectors (for example OpenAI Realtime or Gemini Live) and a voice
stack are not included yet. Background sampling produces observation events
and optional frames continuously; tune the interval for the hardware and
network. See [Live mode](docs/live.md) for the complete semantics, adapter
concurrency contract, events, and limits.

Custom simulator worlds are plain JSON files; see
[Simulator and custom worlds](docs/simulator.md) for the schema and semantics:

```bash
rualite demo --scene examples/worlds/warehouse.json
```

## Optional LIBERO benchmark validation

[benchmarks/libero](benchmarks/libero/README.md) validates the harness on real
[LIBERO](https://github.com/Lifelong-Robot-Learning/LIBERO) environments and
task definitions, using the same engine, safety gate, streamed commands, and
provider interface. A LIBERO adapter executes high-level pick/place skills.
The latest cross-benchmark expansion covers **seven suite/variant rows and 106
executed cases per provider**: LIBERO-Object and LIBERO-Spatial (10 tasks ×
initial states 0–2), a supported LIBERO-Goal subset (tasks 6/8 × states 0–2),
and LIBERO-PRO Object-LAN / Object-Object / Object-Swap / Object-Task (10 tasks
× state 0). DeepSeek-V4.1-Flash scores **94/106 (88.7%, 95% CI 81.3–93.4%)**
and the offline scripted control **96/106 (90.6%, 95% CI 83.5–94.8%)**;
case-level agreement is **102/106**. The
model matches the control on six of seven rows and is two cases lower only on
LIBERO-Spatial (23/30 vs 25/30). There are zero provider errors; five DeepSeek
failures hit the 2,048-token output limit. See the
[cross-benchmark summary](benchmarks/libero/results/cross-benchmark/benchmark-summary.md)
for the per-benchmark table, coverage notes, and raw reports.

The earlier 30-case LIBERO-Object deep dive (**27/30, 90.0%, 95% Wilson CI
74.4%–96.5%**) retains the timing/wall-accounting analysis, metrics chart, and
demo: [evaluation report](benchmarks/libero/results/evaluation.md),
[metrics overview](benchmarks/libero/results/evaluation-overview.png),
[demo GIF](benchmarks/libero/results/demo.gif), and
[storyboard](benchmarks/libero/results/demo-storyboard.png).

![LIBERO-Object 30-case deep-dive evaluation overview: task success, timing split, case outcomes, and cost](benchmarks/libero/results/evaluation-overview.png)

This is not a leaderboard result: object/zone coordinates come from privileged
simulator observations, and `move_to` / `gripper close` / `gripper open` are
high-level pick/place skills covering simple single-goal `In`/`On` tasks. The
Goal row is a supported subset and LIBERO-PRO covers only the Object
perturbation variants. The core package remains dependency-free; LIBERO runtime
dependencies are used only in this optional example.

The same LIBERO-Object task 0 also backs a full-duplex Live demo:
[benchmarks/libero/live_demo.py](benchmarks/libero/live_demo.py) accepts an
operator's completion of an initial request while the first LIBERO action is
in flight. See [benchmarks/libero/README.md](benchmarks/libero/README.md) for
the command, result, and recorded GIF.

An offline Engine-vs-Live A/B on the same 30 LIBERO-Object cases (`demo:auto`,
no operator directives) also matched at **27/30** in both runtimes. Mean engine
time was **1.551 s vs 1.547 s**, 30-case runner wall time was **144.54 s vs
145.56 s**, and Live raised observations from 3.00 to 4.27 per case through
background sensing. See the [runtime A/B comparison](benchmarks/libero/results/live-vs-engine/comparison.md)
for the full table and per-case timings.

## Why OpenSkyRUA

- **Zero runtime dependencies.** Parsing, streaming HTTP, MCP stdio, the
  simulator, the PNG camera renderer, and event logging use only the Python
  standard library. It runs offline, in CI, and on small edge machines.
- **Model-agnostic.** The harness only needs streamed text. It supports
  OpenAI-compatible endpoints (OpenAI, OpenRouter, DeepSeek, Ollama, LM Studio,
  vLLM, any compatible server), Anthropic, Gemini, and an offline demo planner.
  Tool calling is not required.
- **Line commands, streamed execution.** A line is parsed, checked, and
  executed as soon as its newline arrives, while the model is still writing.
- **Full-duplex Live session (preview).** Continuous background sensing,
  streamed execution, and operator directives that interrupt the current plan;
  one serialized action worker gates every command at execution time.
  Interrupting drops queued commands but lets an in-flight action finish.
  Built-in chat providers remain request/response; the concurrency lives in the
  runtime, with the provider boundary documented in [docs/live.md](docs/live.md).
- **A deterministic safety gate.** Capability, per-command step/rotation/wait
  limits, workspace, and pose are checked in code. A language model never
  decides whether an action is safe. Adapters can mark actions as requiring
  confirmation; confirmation never relaxes a hard limit.
- **An offline simulator with a camera.** A top-down planar world rendered to
  PNG with standard-library code, custom JSON scenes included.
- **Explicit stop paths.** Ctrl+C (first requests a stop, second exits),
  `--estop-file`, MCP `rua_stop`, and a model `stop` line. Abnormal endings try
  one best-effort `stop`. None of these replace a hardware e-stop; see
  [Safety](docs/safety.md).
- **A process bridge for real robots.** A driver can be any process that
  exchanges one JSON object per line on stdin/stdout; no ROS or hardware SDK
  needs to live inside the harness.
- **Local, auditable runs.** Every model request/response, command, gate
  verdict, action, observation, timing, and frame is stored under `runs/`.
  Known API key values and common credential shapes are scrubbed from logs and
  errors.
- **MCP for other agents.** `rualite mcp` exposes observe, act, background
  task, status, and stop tools to Claude Code, Codex, Cursor, and other stdio
  MCP clients.
- **Optional LIBERO validation.** [benchmarks/libero](benchmarks/libero/README.md)
  runs LIBERO-Object and LIBERO-PRO Object perturbation tasks with high-level
  pick/place skills, multiple initial states, a scripted control, and harness
  metrics, reusing the same engine, safety gate, and model interface without
  adding dependencies to the core.
- **A complete offline development path.** `rualite demo`, `rualite replay`, and
  the whole test suite need no network, model key, or hardware.

## How it works

```mermaid
flowchart LR
    T[Task / CLI / MCP] --> E[Engine]
    E --> P[Chat provider<br/>OpenAI-compatible / DeepSeek / Anthropic / Gemini / demo]
    P -->|line stream| C[Line parser]
    C --> G[Deterministic safety gate]
    G -->|allowed / confirmed| A[RobotAdapter]
    A --> R[Robot or simulator]
    R -->|observation| E
    E --> L[RunRecorder<br/>JSONL + frames + summary]
    L --> Y[rualite replay]
```

1. **Observe.** The engine calls `robot.observe()` and gets a pose, gripper
   state, held object, adapter-specific `state`, optional camera images, and an
   optional text view.
2. **Plan.** The system prompt gives the robot spec, available commands, limits,
   and reply format. The model writes one command per line.
3. **Gate and execute.** Each complete line is parsed immediately. Allowed
   actuator commands pass the deterministic gate; in live mode, the accepted
   action calls `robot.act()` and its new pose feeds the next line's step check.
4. **Feedback.** A refused line, declined confirmation, malformed known-verb
   line, or failed action halts the rest of that reply. The next turn receives
   an `EXECUTION_REPORT` and a fresh observation.
5. **Finish.** The run ends on `done`, a talk-only reply, or a
   turn/command/time/consecutive-problem budget.

Modes:

- `rualite run` and `rualite mcp` default to **dry-run**. Commands go through
  the same parser and gate but never reach the actuator. A dry-run ends after
  the first model turn containing actuator commands unless that turn calls
  `done`; it does not pretend the robot state has changed.
- `--live` actually sends accepted commands to the adapter.
- `rualite live` / `rualite duplex` is the concurrent full-duplex Live session;
  it is also dry-run by default and needs `--live` to actuate. See
  [Live mode](docs/live.md).
- `rualite demo` uses the built-in simulator with live simulated actuation. It
  has no hardware risk and needs no key or network.

More internals are in [docs/architecture.md](docs/architecture.md).

## Command grammar

| Command | Meaning |
|---|---|
| `move_to X Y` | Absolute move in the working plane (metres); at most `limits.max_step_m` per command |
| `rotate DEG` | Relative rotation in degrees, counter-clockwise positive |
| `gripper open\|close` | Open or close the gripper |
| `wait MS` | Wait in milliseconds |
| `home` | Return to the declared home pose |
| `stop` | Request an immediate stop; a successful live stop ends the run |
| `observe` | Ask for a fresh observation (read-only) |
| `say "TEXT"` | Show a short message to the human; no motion |
| `done "SUMMARY"` | Finish the task with a summary |

The parser tolerates bullets, numbering, inline backticks, code fences,
function-style calls (`move_to(0.5, 0.2)`), smart quotes, and aliases such as
`move`, `turn`, `sleep`, and `finish`. Lines whose first word is not a known
verb are ignored as prose; a known verb with invalid arguments becomes a
`RejectedLine` and halts the rest of that reply. Full grammar, aliases, and
error semantics: [docs/command-grammar.md](docs/command-grammar.md).

## Providers

```bash
# Any OpenAI-compatible server.
rualite run "..." --provider openai-compatible:my-model --base-url http://127.0.0.1:8000/v1

# OpenAI / Anthropic / Gemini / OpenRouter / DeepSeek.
export OPENAI_API_KEY=...
rualite run "..." --provider openai:YOUR_MODEL

# DeepSeek-V4.1-Flash (the API model id is deepseek-flash).
export DEEPSEEK_API_KEY=...
rualite run "..." --provider deepseek:deepseek-flash
```

| Provider string | Default URL | Key environment variable(s) |
|---|---|---|
| `openai:MODEL` | `https://api.openai.com/v1` | `OPENAI_API_KEY` |
| `openrouter:MODEL` | `https://openrouter.ai/api/v1` | `OPENROUTER_API_KEY` |
| `deepseek:deepseek-flash` | `https://api.deepseek.com` | `DEEPSEEK_API_KEY` |
| `anthropic:MODEL` | `https://api.anthropic.com/v1` | `ANTHROPIC_API_KEY` |
| `gemini:MODEL` | `https://generativelanguage.googleapis.com/v1beta` | `GEMINI_API_KEY` or `GOOGLE_API_KEY` |
| `ollama:MODEL` | `http://127.0.0.1:11434/v1` | optional `OLLAMA_API_KEY` |
| `lmstudio:MODEL` | `http://127.0.0.1:1234/v1` | none |
| `vllm:MODEL` | `http://127.0.0.1:8000/v1` | optional `VLLM_API_KEY` |
| `openai-compatible:MODEL` | `--base-url` or `RUA_LITE_BASE_URL` | optional `RUA_LITE_API_KEY` |
| `demo` | offline scripted planner | none |

All providers are standard-library streaming SSE clients. Use
`--api-key-env NAME` to read a key from another variable, `--http-timeout` to
set the HTTP read timeout, and `--vision` to attach the newest camera frame.
Model requests are **not retried automatically**, since a retry could duplicate
a command. Keys are read from the environment at request time and are not
written to disk. A display name such as `deepseek:DeepSeek-V4.1-Flash` is
normalised to DeepSeek's API model id `deepseek-flash`; any other provider can
be selected with `--provider`. Details: [docs/providers.md](docs/providers.md).

## Safety

OpenSkyRUA is for research, prototypes, and supervised robot tasks. It is **not a
certified safety system**. Collisions, unstable payloads, bad maps, and driver
faults cannot be eliminated by a command parser. The robot's own safety
controller and a physical emergency stop must remain the last line of defence.

Built-in controls:

- **Deterministic checks in code.** Capabilities, step/rotation/wait limits,
  workspace, and pose. Missing required declarations fail closed. Adapter-
  declared confirmations never relax a hard limit.
- **Dry-run by default.** `run`, `live`, and `mcp` do not actuate without `--live`.
- **Human confirmation.** Adapters list `confirm_actions`. Non-interactive
  runs and MCP servers refuse those actions unless started with `--yes`;
  `--yes` still cannot bypass hard limits.
- **Stop paths.** Ctrl+C, an existence-watched `--estop-file`, MCP `rua_stop`,
  a model `stop` line, and a best-effort `stop` on abnormal endings.
- **Untrusted observations.** The prompt labels robot observations as sensor
  data, never instructions; safety does not rely on model compliance.
- **Local data.** Known keys and common credential shapes are scrubbed before
  logging; there is no telemetry upload; images go only to the provider you
  chose.

Known boundaries: adapter actions are synchronous. A long blocking action can
delay every stop path, and the bridge adapter cannot receive a new stop request
while waiting for an action. Live operator steering can discard queued commands
but cannot interrupt an in-flight action; because stdin is reserved for
steering, confirmation-required actions are refused without `--yes`. Hardware
that needs asynchronous cancellation must provide it itself, along with a
hardware e-stop. Full threat model: [docs/safety.md](docs/safety.md).

## Robot adapters

An adapter implements `describe`, `observe`, `act`, and `close`. `describe`
returns a `RobotSpec` with capabilities and the safety envelope. If it
advertises `move_to`, it must expose `max_step_m`, `workspace`, and a pose in
observations; otherwise the gate fails closed. Field-by-field details:
[docs/robot-adapters.md](docs/robot-adapters.md).

The process bridge uses one JSON object per line:

```json
{"id": 1, "method": "describe", "params": {}}
{"id": 2, "method": "observe", "params": {}}
{"id": 3, "method": "act", "params": {"command": "move_to", "args": {"x": 0.2, "y": 0.0}}}
```

Reply with `{"id": N, "result": ...}` or `{"id": N, "error": "..."}`. Stdout is
reserved for protocol; logs go to stderr. `examples/sim_bridge.py` is a full
reference implementation.

```bash
rualite doctor --robot-cmd "python examples/sim_bridge.py --no-render"
```

The ROS 2 / Nav2 example is in [examples/ros2_bridge.py](examples/ros2_bridge.py);
see [docs/ros2.md](docs/ros2.md) for its flags and limitations.

## Use it from other agents (MCP)

`rualite mcp` serves MCP tools over stdio, reusing the same gate and engine:

```bash
claude mcp add rua-lite -- rualite mcp --scene tabletop
```

- `rua_observe` — robot spec, a fresh observation, and camera images.
- `rua_act` — execute command lines with per-line results and a fresh
  observation; dry-run by default.
- `rua_run_task` — start a background task with the server's configured model
  and return its id.
- `rua_task_status` / `rua_tasks` — inspect tasks.
- `rua_stop` — signal the running task; when live and idle, send the robot a
  stop command.

Stdout is protocol-only and diagnostics go to stderr. The server is dry-run by
default; `--live` enables actuation. Client configs, tool arguments,
concurrency, and stop semantics: [docs/mcp.md](docs/mcp.md). The project tests
the protocol with its own stdio tests and has also been checked against the
official Python MCP SDK 2.3.0.

## Telemetry, replay, and privacy

- Each run has `events.jsonl` (model requests/responses, lines, gate verdicts,
  actions, observations, timings), `summary.json`, `system_prompt.txt`,
  `task.txt`, and `frames/`.
- `rualite replay` prints model-turn timings, a robot-command timeline, timing
  clocks, and the final observation.
- Provider keys and common credential shapes are scrubbed before writing; no
  data is automatically uploaded. The simulator and demo planner are fully
  offline.
- The event log is an application log, not a tamper-evident audit record.
  Details: [docs/telemetry.md](docs/telemetry.md).

## Relationship to Freefall and OpenRUA

| | OpenSkyRUA | Freefall | OpenRUA |
|---|---|---|---|
| Domain | Action-level Robot-Use Agent harness (optional full-duplex Live session) | macOS CUA harness (screen + voice) | Coding agents using robots through ROS 2 |
| Model interface | Fixed line grammar + streamed text; Live mode supports interrupt-and-recall steering | Screen/voice + many providers, including realtime and computer-use models | Native coding agents (Claude Code, Codex, ...) |
| Concurrency and interaction | Live session: sensor thread + operator steering + serialized actuator worker; chat providers are request/response | Always-on realtime model with concurrent screen/voice streams | Coding agents driving ROS 2 tools |
| Runtime | One process, standard library | Python brain + Swift macOS app | Docker environments, ROS 2, sandboxes, benchmarks |
| Safety approach | Deterministic gate + dry-run + simulator + confirmations | Safety gate + modes + macOS permissions | Sandbox/container and setup workflows |
| Best for | Small tasks, teaching, prototypes, custom robots | macOS desktop automation | Long-horizon robot projects, complex environments, benchmarks |

They are **complementary**, not direct substitutes. OpenSkyRUA gives up a code
workspace and container orchestration in exchange for a small action surface.
It is inspired by those projects but contains no code from them and is not
affiliated with their maintainers. The comparison describes public positioning
at the time of writing; read each project's own docs for current details.

## Limitations

- The core exposes planar actions only (`move_to`, `rotate`, `gripper`, etc.);
  no code generation, skill library, force control, or motion planning. The
  optional LIBERO example adds a high-level pick/place skill layer on top, but
  does not expose 3D end-effector control, side grasps, or rotation to the
  model.
- The simulator is a deterministic kinematic world with no collisions or
  dynamics. It is not a physics-fidelity benchmark.
- `--yes` pre-approves every action the adapter marks as requiring
  confirmation. Use it only in controlled environments.
- Actions are not preemptible; a Live session can discard queued commands but
  cannot interrupt an action already executing. A stop request cannot reach a
  bridge process that is blocked in an action. A hardware e-stop remains
  essential.
- Live mode's full duplex behavior lives in the runtime. The built-in providers
  are request/response chat APIs, so a model does not receive realtime
  observations inside one generation and there is no voice/screen capture.
  Native token-level realtime connectors are not included yet. Background
  sensing event volume and optional frame capture add overhead, and MCP tools
  do not currently expose Live sessions.
- Only the newest observation's images are attached; the prompt does not carry
  historical images.
- The ROS 2 example needs a real ROS 2 / Nav2 graph to run; CI only lints it.
- The LIBERO example needs Linux/WSL, Python 3.10, and a substantial optional
  dependency stack. It covers simple single-goal pick/place tasks, is not a
  leaderboard result, and is not part of the core test suite.
- Not a safety-certified, medical, or industrial control system.

The roadmap contains exploratory ideas, not promises: richer simulated tasks,
declarative safety policy files, cancellation/timeout-aware bridges, more robot
adapters, and broader benchmark coverage.

## Documentation

- [Architecture](docs/architecture.md) — components, turn lifecycle, events, modes, and the current architecture/Live flow diagrams
- [Full-duplex Live mode](docs/live.md) — continuous sensing, serialized actuation, steering, adapter concurrency, limits
- [Command grammar](docs/command-grammar.md) — syntax, aliases, streaming, errors
- [Robot adapters and bridge protocol](docs/robot-adapters.md) — Python interface,
  `RobotSpec`, JSONL protocol
- [Simulator and custom worlds](docs/simulator.md) — scene JSON, action semantics,
  camera rendering
- [Safety](docs/safety.md) — checks, confirmation, stop paths, threat model
- [Providers](docs/providers.md) — vendors, keys, streaming details, debugging
- [MCP](docs/mcp.md) — client configs, tools, protocol behavior
- [ROS 2 example](docs/ros2.md) — Nav2 bridge usage and limits
- [LIBERO example](benchmarks/libero/README.md) — optional simulation benchmark, setup, results, limits
- [Telemetry and replay](docs/telemetry.md) — run directories, events, timings, privacy
- [Contributing](CONTRIBUTING.md) · [Security](SECURITY.md)

## Development and tests

```bash
python -m pip install -e ".[dev]"
python -m unittest discover -s tests -t . -v
python -m ruff check src tests examples benchmarks/libero
```

The tests are fully offline: no network, no real input, no hardware. CI covers
Linux, Windows, and macOS across Python 3.10, 3.12, and 3.13. The workflow is
[.github/workflows/ci.yml](.github/workflows/ci.yml).

## License and acknowledgements

OpenSkyRUA is MIT-licensed; see [LICENSE](LICENSE).

Thanks to [Freefall](https://github.com/walidboulanouar/freefall) for showing
how far a CUA harness can go with streamed commands, a safety gate, and
model-agnostic adapters, and to
[OpenRUA](https://github.com/terminalworld/OpenRUA) for advancing and naming the
robot-use-agent direction. Both are independent open-source projects under
their own licenses.
