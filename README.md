<p align="center">
  <img src="assets/logo.svg" alt="OpenSkyRUA" width="640">
</p>

<p align="center">
  <b>Any model. Any robot. One safety gate.</b><br/>
  A lightweight, offline-capable, auditable open-source harness for Robot-Use Agents (RUAs).
</p>

<p align="center">
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-MIT-blue.svg" alt="License: MIT"></a>
  <a href="https://www.python.org/"><img src="https://img.shields.io/badge/python-3.10%2B-3776AB.svg" alt="Python 3.10+"></a>
  <img src="https://img.shields.io/badge/runtime%20dependencies-0-2ea44f.svg" alt="Zero runtime dependencies">
</p>

<p align="center">
  English · <a href="README_cn.md">中文</a> ·
  <a href="#demo-showcase">Demo</a> ·
  <a href="#results">Results</a> ·
  <a href="docs/architecture.md">Architecture</a> ·
  <a href="docs/live.md">Live mode</a> ·
  <a href="docs/safety.md">Safety</a> ·
  <a href="docs/mcp.md">MCP</a>
</p>

A Robot-Use Agent uses a robot the way a Computer-Use Agent uses a computer.
**OpenSkyRUA** is a deliberately small harness: give it one task, one robot
adapter, and any streaming chat model, and it runs a complete
`observe → plan → safety check → act → observe` loop.

It is inspired by [Freefall](https://github.com/walidboulanouar/freefall)'s
model-agnostic CUA harness and borrows the robot-use-agent framing from
[OpenRUA](https://github.com/terminalworld/OpenRUA). The deliberate trade-off
is: **no code workspace, no container orchestration, no model tool-calling
API** — just one auditable action path. The core uses only the Python standard
library (Python 3.10+) and has no runtime dependencies.

Alongside the synchronous turn engine, `rualite live` provides a **full-duplex
Live session** inspired by Freefall's Live mode: the robot is sampled
continuously, commands execute while the model is still writing, and an
operator can inject a new directive that interrupts the current plan. Chat
providers remain request/response text streams, so the full-duplex behavior
lives in the agent runtime; see [Live mode](docs/live.md) for the exact
boundary.

> **Current status:** v0.1.0 preview. The core test suite passes offline, and
> the built-in simulator, full-duplex Live mode, and LIBERO validation all have
> reproducible entry points. This is not a safety-certified system; connect a
> hardware e-stop before running on real hardware.

> **Branding and compatibility:** The project has been renamed from **RUA Lite**
> to **OpenSkyRUA**. Existing scripts keep working: the Python import remains
> `rua_lite`, the distribution remains `rua-lite`, the CLI remains `rualite`
> (alias `rua-lite`), the environment prefix remains `RUA_LITE_*`, and MCP
> identifiers plus benchmark schema IDs remain unchanged. Historical benchmark
> archives, charts, and schema retain the original brand name.

## Table of contents

- [Overview](#overview)
  - [Two runtimes](#two-runtimes)
  - [How it works](#how-it-works)
- [Core features](#core-features)
- [Quick start](#quick-start)
  - [Try a real model](#try-a-real-model)
- [Demo showcase](#demo-showcase)
  - [1. Built-in planar simulator](#1-built-in-planar-simulator)
  - [2. Full-duplex offline showcase](#2-full-duplex-offline-showcase)
  - [3. LIBERO Live in the real simulator](#3-libero-live-in-the-real-simulator)
- [Full-duplex Live mode](#full-duplex-live-mode)
- [Results](#results)
  - [LIBERO-Object, 30 cases](#libero-object-30-cases)
  - [Cross-benchmark, 106 cases](#cross-benchmark-106-cases)
  - [Engine vs full-duplex Live: 30-case A/B](#engine-vs-full-duplex-live-30-case-ab)
- [Usage guide](#usage-guide)
  - [Command line](#command-line)
  - [Models](#models)
  - [Command grammar](#command-grammar)
  - [Robot adapters and the external bridge](#robot-adapters-and-the-external-bridge)
  - [Python API](#python-api)
  - [MCP](#mcp)
  - [Telemetry, replay, and privacy](#telemetry-replay-and-privacy)
- [Safety model](#safety-model)
- [Project layout](#project-layout)
- [Development and tests](#development-and-tests)
- [Limitations and roadmap](#limitations-and-roadmap)
- [Documentation](#documentation)
- [Relationship to Freefall and OpenRUA](#relationship-to-freefall-and-openrua)
- [License and acknowledgements](#license-and-acknowledgements)

## Overview

The goal of OpenSkyRUA is not to replace robot middleware, but to make the path
from a model to a robot simple, safe, and auditable:

- the model emits one-line text commands; it does not call tools, execute code,
  or get a shell;
- a fixed parser turns commands into typed actions, and a deterministic safety
  gate checks each action;
- a robot or simulator connects through one `RobotAdapter` interface;
- every model turn, command, gate verdict, action result, and observation is
  written to local logs;
- the same core serves the synchronous turn engine (`Engine`), full-duplex Live
  (`DuplexEngine`), the CLI, and MCP.

It is intended for research prototypes, teaching, supervised robot tasks, and
simulator validation. Do not treat it as an unattended industrial control
system.

### Two runtimes

| Runtime | Entry point | Behavior |
|---|---|---|
| Synchronous `Engine` | `rualite run`, `rualite mcp`, `benchmarks/libero/run.py --runtime engine` | observe → streamed planning → line parsing → safety gate → execution → observe again |
| Full-duplex `DuplexEngine` | `rualite live`, `benchmarks/libero/run.py --runtime live` | continuous observation; model generation and action execution run in parallel; an operator can interrupt and re-direct at any time |

Both runtimes share the same command grammar, safety gate, model-provider
interface, robot adapters, and telemetry format. Live mode adds concurrency
and interactive-control semantics.

### How it works

```mermaid
flowchart LR
    T["Task / operator / MCP"] --> E["Engine or DuplexEngine"]
    E --> P["ChatProvider<br/>streaming text"]
    P --> L["Line parser"]
    L --> G["Deterministic SafetyGate"]
    G --> A["RobotAdapter"]
    A --> R["Robot / simulator"]
    R -->|"Observation / ActionResult"| E
    E --> O["RunRecorder<br/>JSONL / frames / summary"]
    O --> Y["rualite replay"]
```

The core loop:

1. **Observe.** `robot.observe()` returns pose, gripper state, held object,
   adapter-defined state, optional camera images, and a text view.
2. **Plan.** The system prompt describes the robot specification, available
   commands, limits, and output format. The model emits one command per line.
3. **Check and execute while streaming.** Each complete newline is parsed as it
   arrives. An allowed command goes through `SafetyGate` and then to
   `robot.act()`; there is no need to wait for the whole reply.
4. **Feedback.** Results, failures or rejections, and a fresh observation are
   appended to history for the next model turn.
5. **Audit.** The complete run is written to a local run directory;
   `rualite replay` shows the timeline and timing breakdown.

Live mode adds a background Sensor thread, an operator-input queue, a Model
reader, and one serialized execution worker. See the
[implementation diagrams](docs/diagrams/README.md) and
[architecture](docs/architecture.md) for the full design.

## Core features

- **Zero runtime dependencies.** Parsing, streaming HTTP, MCP stdio, the
  simulator, PNG camera rendering, and event logging use only the Python
  standard library. Only optional developer tools and the LIBERO integration
  need extra packages.
- **Model-agnostic.** Any provider that streams text works. Built-in support
  covers OpenAI-compatible endpoints (OpenAI, OpenRouter, DeepSeek, Ollama, LM
  Studio, vLLM, and compatible servers), Anthropic, Gemini, and an offline
  `demo` planner that needs no network or API key. Tool calling is not
  required.
- **Synchronous and full-duplex.** The synchronous `Engine` is the stable
  turn-based path. `DuplexEngine` adds background sensing, concurrent execution,
  operator steering, dropping stale queued commands, and re-planning.
- **Streaming command execution.** A complete command line can be parsed,
  checked, and executed while the model is still writing.
- **A deterministic safety gate.** Capability, step/rotation/wait limits,
  workspace, and current pose are checked in code, and the model cannot relax
  them. Human confirmation is only for adapter-declared actions and never
  bypasses hard limits.
- **An offline simulator.** A planar kinematic world, gripper, drop zone, PNG
  camera frames, and JSON scenes work offline. A process bridge can also attach
  an external robot driver.
- **Local and auditable.** Every run stores model input/output, commands, gate
  verdicts, actions, observations, and timing. API keys and common credential
  shapes are scrubbed from logs and errors.
- **MCP for other agents.** `rualite mcp` exposes observe, act, background
  task, status, and stop tools over stdio for clients such as Claude Code, Codex,
  and Cursor.
- **Optional LIBERO validation.** A high-level pick/place adapter, benchmark
  runner, DeepSeek/scripted-control results, and a full-duplex Live demo run in
  real LIBERO environments without adding dependencies to the core.

## Quick start

Requirements: **Python 3.10+**. The core has no third-party runtime
dependencies; install developer and optional LIBERO tooling only when needed.

From the repository root:

```bash
python -m pip install -e .

# No API key, network, or third-party dependency required.
rualite demo
rualite demo "Pick up the blue cube and place it in the drop zone."
rualite demo --scene examples/worlds/warehouse.json
```

`rualite demo` uses the built-in offline scripted planner (not a language
model) and the planar simulator to exercise streamed commands, the safety gate,
the gripper, the drop zone, and local logging. Expected output looks like:

```text
[  0.11s] > move_to 0.4427 0.2214
[  0.11s]   ok: moved to (0.443, 0.221)
[  0.11s] > move_to 0.8 0.4
[  0.11s]   ok: moved to (0.800, 0.400)
[  0.11s] > gripper close
[  0.11s]   ok: grasped red_cube
[  0.14s] observation 1: robot at (0.80, 0.40), yaw 0.0°, gripper closed, holding red_cube
[  0.14s] turn 2: planning
...
result: done
summary: Placed red cube in drop zone.
turns: 2  commands: 7  refused: 0  errors: 0
```

A run directory contains the full event log, camera frames, system prompt, and
summary:

```text
runs/20261215-234337-pick-up-the-red-cube-and-place-it-in/
├── task.txt
├── system_prompt.txt
├── events.jsonl
├── summary.json
└── frames/
    ├── frame-0000.png
    ├── frame-0001.png
    └── frame-0002.png
```

Use the following to inspect the timeline, per-turn model latency, command
results, and safety-gate timings:

```bash
rualite replay
```

### Try a real model

`rualite run` is **dry-run by default**: the model receives the robot
description, safety rules, and current observation and emits commands, but the
commands are not sent to execution until you add `--live`.

```bash
# Preview the plan.
export OPENAI_API_KEY=...
rualite run "Pick up the red cube and place it in the drop zone." \
  --provider openai:YOUR_MODEL

# After reviewing the preview, let the simulator execute it.
rualite run "Pick up the red cube and place it in the drop zone." \
  --provider openai:YOUR_MODEL --live
```

In PowerShell, set the environment variable with
`$env:OPENAI_API_KEY = "..."`. See [Models](docs/providers.md) for the full
provider list, configuration, and troubleshooting.

## Demo showcase

| Demo | Simulator | Model / planner | What it shows |
|---|---|---|---|
| Built-in planar simulator | Built-in `SimAdapter` | Offline `demo` planner | A complete pick-and-place loop with no network or API key |
| Full-duplex offline showcase | Built-in simulator | Offline `demo` + scripted operator | Generation/execution overlap, background sampling, steering, and a dropped queued command |
| LIBERO Live | Real LIBERO-Object task 0 | Offline `demo:auto` (switchable to a real model) | An operator changing the objective during an action, with LIBERO's own success check and continuous step-level capture |

### 1. Built-in planar simulator

![OpenSkyRUA offline demo: the simulator scene at the start and after the red cube is placed in the drop zone](assets/demo-before-after.png)

```bash
python -m pip install -e .
rualite demo
```

This path is fully offline: no API key, no network, and no third-party imaging
library are needed. Pixels, camera frames, and logs are produced with the
standard library.

### 2. Full-duplex offline showcase

The script intentionally slows the first `move_to` so that several events
overlap:

- the model is still generating;
- the robot has already started the first action;
- the Sensor thread continues sampling;
- the operator sends a new task while the action is in flight;
- the current plan is interrupted and queued commands that have not started
  are dropped;
- a new plan completes the goal.

```bash
python -m pip install -e .
python examples/duplex_demo.py
```

Actual run summary:

```text
final status: done
final summary: Placed blue cube in drop zone.
operator directives accepted: 1
queued commands dropped when steering arrived: 1
background sensor samples: 10
sensor samples while an actuator call was in flight: 9
blue cube in drop zone: True
```

The full source and reproducible events are in
[examples/duplex_demo.py](examples/duplex_demo.py).

### 3. LIBERO Live in the real simulator

![OpenSkyRUA full-duplex Live demo in LIBERO (continuous step-level capture)](benchmarks/libero/results/live-demo/demo.gif)

The run uses LIBERO-Object task 0, initial state 0:

1. The initial task is the incomplete `Pick up the alphabet soup.`
2. While the first `move_to` is executing, the scripted operator calls
   `submit_user_text()` and switches to the official task:
   `pick up the alphabet soup and place it in the basket`.
3. The old plan's not-yet-started `gripper close` is dropped; the in-flight
   `move_to` finishes.
4. The new plan places the alphabet soup, and `env.check_success()` returns
   `True`.

Actual run summary:

```text
engine status: done
engine summary: Placed alphabet soup in basket.
LIBERO task_success: True
operator directives: 1  queued commands dropped on steering: 1
background observation samples: 3
turns: 3  commands: 4  denied: 0  errors: 0
```

Run it on WSL/Linux after setting up the environment described in the
[LIBERO README](benchmarks/libero/README.md):

```bash
export LIBERO_ROOT="$HOME/rua-bench/LIBERO"
export MUJOCO_GL=osmesa
"$HOME/rua-bench/.venv-libero/bin/python" benchmarks/libero/live_demo.py \
  --suite libero_object --task-id 0 --init-state 0 \
  --gif benchmarks/libero/results/live-demo/demo.gif \
  --mp4 benchmarks/libero/results/live-demo/demo.mp4
```

The default provider is the offline `demo:auto` planner and the operator is
scripted, so no API key is needed; `--provider` switches to a real model. The
first action is deliberately delayed 1.5 seconds to provide a reliable
steering window. This demo shows functional semantics, not a performance
measurement.

The GIF and MP4 are continuous step-level recordings: after every simulator
step (plus initial and final frames), a per-thread MuJoCo renderer captures the
camera frame. The inline GIF keeps every second captured frame (64 frames, 12
fps, 384 px, 64 colors); the
[full-rate MP4](benchmarks/libero/results/live-demo/demo.mp4) keeps all 127
frames at 20 fps. Playback follows simulator frames rather than wall-clock
time, so the 1.5-second pacing delay and model waits do not appear as frozen
frames. The recorder adds rendering overhead to this demo run, and the agent's
background observations still carry state without camera frames.

Full example source: [benchmarks/libero/live_demo.py](benchmarks/libero/live_demo.py);
setup, options, and limits: [LIBERO README](benchmarks/libero/README.md).

## Full-duplex Live mode

`rualite live` (alias `rualite duplex`) turns one task into a continuous,
two-way session:

- the background Sensor thread calls `observe()` at `--observe-interval` and
  records observation events;
- complete command lines enter **one serialized execution queue** while the
  model is still generating; the execution worker re-checks the safety gate
  immediately before each `robot.act()` using the newest known pose;
- a new directive typed at the terminal (or submitted from Python through
  `engine.submit_user_text()`) abandons the current generation, drops queued
  commands that have not started, waits for an in-flight action, and asks the
  model again with the execution report, the directive, and the latest
  observation;
- dry-run remains the default; only `--live` actuates the robot;
- an action that has started is not pre-empted; the system waits for it to
  finish before entering the next plan.

```bash
# Start a full-duplex session against the simulator; type new directives while it runs.
rualite live "Pick up the red cube." --provider demo --live --no-render
```

`/stop` (or `:stop`) and Ctrl+C request a stop; `--no-stdin` disables terminal
steering. Live mode reserves stdin by default, so actions requiring adapter
confirmation may be refused unless `--yes` is passed. For interactive
confirmation, use `--no-stdin` or use regular `rualite run` instead.

**Python API.** Given an existing `provider` and `robot`, construct the Live
engine as follows. While `engine.run()` is active, a new directive can be
submitted from another thread (the complete synchronous Engine construction
example is in [Python API](#python-api)):

```python
from rua_lite.duplex import DuplexConfig, DuplexEngine

engine = DuplexEngine(
    provider=provider,
    robot=robot,
    config=DuplexConfig(task="Pick up the red cube.", dry_run=False),
)
# From another thread while engine.run() is active:
engine.submit_user_text("Wait, use the blue cube instead.")
```

See [Live mode](docs/live.md) for the complete concurrency model, events,
adapter contract, and operator-input semantics; the flow is in the
[Live runtime flowchart](docs/diagrams/rua-lite-live-flow.png).

**Model-layer boundary.** The built-in OpenAI-compatible, DeepSeek, Anthropic,
Gemini, and offline `demo` providers are request/response chat APIs. A model
does not receive new observations or action results while one HTTP response is
being generated; operator steering interrupts and re-calls the provider.
"Full duplex" therefore means that the agent runtime senses, executes, and
accepts directives concurrently, not that a model receives token-level
realtime input. Native realtime connectors (such as OpenAI Realtime or Gemini
Live) and a voice stack are not included yet.

**Adapter concurrency contract.** An adapter can declare
`supports_concurrent_io = True` to allow observation and action overlap;
adapters without it are serialized. The LIBERO adapter is still synchronous:
the sensor thread waits while a high-level skill is blocking, and offscreen
camera frames render only on the environment-owning thread. MCP does not
currently expose Live sessions.

## Results

All experiments use LIBERO's official `env.check_success()`; these are not
leaderboard scores. Unless noted otherwise:

- the tasks and fixed initial states come from LIBERO-Object / Spatial, with
  one run per case;
- the models are DeepSeek-V4.1-Flash (`deepseek:deepseek-flash`) and the
  offline scripted planner `demo:auto`; both use the same adapter, command
  grammar, and safety gate;
- the budgets are `max_turns=8`, `max_commands=30`, `max_seconds=120`,
  `max_tokens=2048`, temperature 0, `env_seed=0`, with vision off;
- measurements used WSL2 Ubuntu, Python 3.10.22, MuJoCo 2.3.7, robosuite 1.4.0,
  and OSMesa.

### LIBERO-Object, 30 cases

Ten tasks × initial states 0, 1, and 2; 30 cases each for DeepSeek and the
scripted control (60 episodes in total).

| Metric | DeepSeek-V4.1-Flash | Scripted control |
|---|---:|---:|
| Task success | **27/30 (90.0%)** | **27/30 (90.0%)** |
| 95% Wilson CI | 74.4%–96.5% | 74.4%–96.5% |
| Mean turns / case | 5.27 | 2.00 |
| Mean commands / case | 5.00 | 4.00 |
| Mean engine time / case | 6.515 s | 1.542 s |
| Mean tokens / case | 19,136 | 0 |
| Total tokens | 574,090 | 0 |
| Infrastructure / provider / robot errors | 0 | 0 |
| SafetyGate denials / checks | 0 / 150 | 0 / 120 |
| Adapter failed actions | 4 | 0 |

- Both providers have identical case-level outcomes on **30/30** cases. The
  three failures are the same for both: task 2 state 2 and task 4 states 1 and
  2. The scripted control fails them too, so the bottleneck is the
  release/placement skill layer, not model planning or the safety gate.
- Mean observation capture was 46 ms and safety-gate checks took about
  0.012 ms. LIBERO environment setup was about 3.2 s/case and is reported
  separately from engine time.
- The four adapter failed actions are DeepSeek retry grasps in the shared
  failure cases, not safety-gate denials.

![LIBERO-Object 30-case evaluation overview: task success, timing split, case outcomes, and cost](benchmarks/libero/results/evaluation-overview.png)

Full report: [30-case evaluation](benchmarks/libero/results/evaluation.md).
Related artifacts include the
[DeepSeek 30-case demo GIF](benchmarks/libero/results/demo.gif) and the
[storyboard](benchmarks/libero/results/demo-storyboard.png).

### Cross-benchmark, 106 cases

Seven suite/variant rows, with 106 cases per provider:

| Benchmark | Cases | DeepSeek-V4.1-Flash | Scripted control | Case agreement |
|---|---:|---:|---:|---:|
| LIBERO-Object | 30 | 27/30 (90.0%) | 27/30 (90.0%) | 30/30 |
| LIBERO-Spatial | 30 | 23/30 (76.7%) | 25/30 (83.3%) | 26/30 |
| LIBERO-Goal (supported subset) | 6 | 6/6 (100.0%) | 6/6 (100.0%) | 6/6 |
| LIBERO-PRO Object-LAN | 10 | 10/10 (100.0%) | 10/10 (100.0%) | 10/10 |
| LIBERO-PRO Object-Object | 10 | 9/10 (90.0%) | 9/10 (90.0%) | 10/10 |
| LIBERO-PRO Object-Swap | 10 | 10/10 (100.0%) | 10/10 (100.0%) | 10/10 |
| LIBERO-PRO Object-Task | 10 | 9/10 (90.0%) | 9/10 (90.0%) | 10/10 |
| **Executed total** | **106** | **94/106 (88.7%)** | **96/106 (90.6%)** | **102/106** |

- 95% Wilson CI: DeepSeek total success 81.3–93.4%; scripted control
  83.5–94.8%.
- Six of the seven rows have the same success count. The only difference is
  LIBERO-Spatial, where DeepSeek is two cases lower. All four case-level
  disagreements occur in Spatial.
- DeepSeek used **1,827,808 tokens**, an average of 17,243 per case and 5.00
  turns per case versus 2.24 for the control. Five DeepSeek failure cases hit
  the 2,048-token output limit.
- There were **974 SafetyGate checks and 0 denials**. DeepSeek had no
  infrastructure errors; the scripted control had two simulator `robot_error`
  cases.
- The total is a descriptive sum across seven heterogeneous rows. LIBERO-Object
  and its PRO variants overlap, so this is **not an official leaderboard
  aggregate**. The Goal row covers only 2/10 tasks supported by the
  single-goal `In`/`On` adapter, and LIBERO-PRO covers only the Object
  perturbation variants.

Full table, coverage notes, and raw reports:
[cross-benchmark summary](benchmarks/libero/results/cross-benchmark/benchmark-summary.md).

### Engine vs full-duplex Live: 30-case A/B

The same 30 LIBERO-Object cases were run once with the synchronous `Engine`
and once with the full-duplex `Live` runtime, using the **offline `demo:auto`
control** and **no operator directives**, to isolate runtime overhead:

| Metric | Synchronous Engine | Full-duplex Live | Live − Engine |
|---|---:|---:|---:|
| Task success | 27/30 (90.0%) | 27/30 (90.0%) | 0 |
| Mean engine time / case | 1.551 s | 1.547 s | -0.004 s |
| Mean setup time / case | 3.197 s | 3.232 s | +0.035 s |
| Total 30-case runner time | 144.54 s | 145.56 s | +1.02 s |
| Mean turns / commands | 2.00 / 4.00 | 2.00 / 4.00 | 0 |
| Mean observations / case | 3.00 | 4.27 | +1.27 |
| SafetyGate checks / denials | 120 / 0 | 120 / 0 | same |

- All 30 case outcomes match, and Live produces 38 additional background
  observations.
- The per-case `Live − Engine` time delta has a median of +0.001 s and ranges
  from -0.146 s to +0.180 s; Live is faster in 14/30 cases, slower in 15/30,
  with one tie.
- Conclusion: **for static tasks without steering, Live adds little runtime
  overhead but does not improve global throughput or success rate**. Its value
  is interactive capability, not raw benchmark speed.
- This A/B uses the offline scripted control and `demo:auto`; the repository
  does not yet include a real-LLM Live-DeepSeek A/B.

Full per-case timings, protocol, and raw reports:
[Engine vs Live comparison](benchmarks/libero/results/live-vs-engine/comparison.md).

## Usage guide

### Command line

| Command | Purpose |
|---|---|
| `rualite demo` | Offline demo on the built-in simulator; no API key needed |
| `rualite run "TASK" --provider PROVIDER` | Run one task with a model; dry-run by default |
| `rualite run "TASK" --provider PROVIDER --live` | Execute after reviewing the preview |
| `rualite live "TASK" --provider PROVIDER` | Start a full-duplex Live session; also dry-run unless `--live` is passed |
| `rualite duplex` | Alias for `live` |
| `rualite doctor` | Check Python, robot adapter, and model configuration |
| `rualite replay [RUN_DIR]` | Print the timeline for a run directory (or the latest run) |
| `rualite mcp` | Start the stdio MCP server |

Common options:

- `--provider openai:MODEL`, `--provider deepseek:deepseek-flash`, and similar
  select the model;
- `--scene tabletop|corridor|PATH` selects a built-in scene or a custom JSON
  file;
- `--robot-cmd "..."` uses an external JSONL robot process;
- `--live` allows the executor to be driven; `--yes` only auto-approves actions
  that require confirmation;
- `--vision` attaches the newest camera frame to the model;
- `--max-turns`, `--max-commands`, `--max-seconds`, and `--max-tokens` control
  budgets;
- `--runs-dir` and `--run-dir` control local log location;
- `--observe-interval SECONDS` and `--no-stdin` are Live-mode options.

The optional LIBERO runner supports `--runtime engine|live` and `--provider`.
Environment setup, run instructions, report format, and result limitations are
in the [LIBERO README](benchmarks/libero/README.md). Generate A/B tables for the
same case set with [compare_runtimes.py](benchmarks/libero/compare_runtimes.py).

### Models

OpenSkyRUA needs only the ChatProvider **streaming text** interface. Built-in
providers:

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
| `demo` (`demo:auto`) | offline scripted planner | none |

```bash
# Any OpenAI-compatible server.
rualite run "..." --provider openai-compatible:my-model \
  --base-url http://127.0.0.1:8000/v1

# DeepSeek-V4.1-Flash (the API model id is deepseek-flash).
export DEEPSEEK_API_KEY=...
rualite run "..." --provider deepseek:deepseek-flash
```

- `--api-key-env NAME` reads a key from another environment variable;
  `--http-timeout` sets the HTTP read timeout; `--base-url` must include the
  version path (for example `/v1`).
- **There is no automatic retry** for model requests: a retry could repeat
  commands that have already been produced.
- API keys are read from the environment only, never written to disk; common
  credential shapes are scrubbed from logs and errors.
- Display names such as `deepseek:DeepSeek-V4.1-Flash` are normalized to the API
  model id `deepseek-flash`.

Details and troubleshooting: [Models](docs/providers.md).

### Command grammar

| Command | Meaning |
|---|---|
| `move_to X Y` | Move to absolute coordinates in the working plane (metres); at most `limits.max_step_m` per command |
| `rotate DEG` | Rotate in place by degrees, counter-clockwise positive |
| `gripper open\|close` | Open or close the gripper |
| `wait MS` | Wait in milliseconds |
| `home` | Return to the adapter's declared home pose |
| `stop` | Request an immediate stop; a successful live stop ends the current run |
| `observe` | Request a fresh observation (read-only) |
| `say "TEXT"` | Show a short message to the human without moving the robot |
| `done "SUMMARY"` | Finish the task with a summary |

```text
move_to 0.4419 0.2209
move_to 0.8 0.4
gripper close
```

The parser accepts bullet markers, code fences, inline code, function-call
syntax (`move_to(0.5, 0.2)`), smart quotes, and command aliases such as `move`,
`turn`, `sleep`, and `finish`. An unknown first word is treated as narration and
ignored; a known command with invalid arguments becomes a `RejectedLine` and
stops the rest of the current reply. See
[command grammar](docs/command-grammar.md) for the complete syntax and error
semantics.

### Robot adapters and the external bridge

An adapter implements `describe`, `observe`, `act`, and `close`. `describe`
returns a `RobotSpec` declaring capabilities and safety limits. If it declares
`move_to`, it must provide `max_step_m` and `workspace`, and observations must
include `pose`; otherwise the safety gate fails closed. See
[robot adapters](docs/robot-adapters.md) for fields.

An external robot process speaks a one-JSON-object-per-line protocol:

```json
{"id": 1, "method": "describe", "params": {}}
{"id": 2, "method": "observe", "params": {}}
{"id": 3, "method": "act", "params": {"command": "move_to", "args": {"x": 0.2, "y": 0.0}}}
```

Successful responses are `{"id": N, "result": ...}`; errors are
`{"id": N, "error": "..."}`. Only protocol data goes to stdout; logs go to
stderr. `examples/sim_bridge.py` is a complete reference implementation.

```bash
rualite doctor --robot-cmd "python examples/sim_bridge.py --no-render"
rualite run "Pick up the red cube and place it in the drop zone." \
  --provider demo --robot-cmd "python examples/sim_bridge.py --no-render" --live
```

The ROS 2 / Nav2 example bridge is [examples/ros2_bridge.py](examples/ros2_bridge.py);
its usage and known limits are in [ROS 2 example](docs/ros2.md). The example
bridge is **not verified in CI against a live ROS 2 graph**.

### Python API

You can construct the synchronous `Engine` directly from Python:

```python
from rua_lite.adapters import SimAdapter
from rua_lite.engine import Engine, RunConfig
from rua_lite.providers import build_provider
from rua_lite.sim import get_scene
from rua_lite.telemetry import RunRecorder

task = "Pick up the red cube and place it in the drop zone."
provider = build_provider("demo")
robot = SimAdapter(get_scene("tabletop"), render=False)
recorder = RunRecorder(task=task)
engine = Engine(
    provider=provider,
    robot=robot,
    config=RunConfig(task=task, dry_run=False),  # simulator demo; dry-run real hardware first
    recorder=recorder,
    printer=print,
)
try:
    result = engine.run()
    print(result.status, "|", result.summary)
finally:
    robot.close()
    provider.close()
    recorder.close()
```

Example output:

```text
done | Placed red cube in drop zone.
```

The Live runtime uses `DuplexEngine` and `DuplexConfig` with a similar
interface; the operator-input API is in [Live mode](docs/live.md). `RunConfig`
keeps the same dry-run default as the CLI: only explicit `dry_run=False` or
`--live` drives the executor.

### MCP

`rualite mcp` serves MCP tools over stdio and reuses the same safety gate and
engine:

```bash
claude mcp add rua-lite -- rualite mcp --scene tabletop
```

| Tool | Purpose |
|---|---|
| `rua_observe` | Return the robot spec, latest observation, and camera images |
| `rua_act` | Execute newline-separated commands, returning per-line results and a fresh observation; dry-run by default |
| `rua_run_task` | Run a background task with the server's configured model and return a task id immediately |
| `rua_task_status` / `rua_tasks` | Query task status or list tasks |
| `rua_stop` | Request a stop for a running task; send a robot `stop` when live and idle |

The MCP server always communicates over stdio and logs only to stderr. It is
dry-run by default; only `--live` allows actuator execution, and it does not
provide Live sessions. This repository has been validated with handwritten
protocol tests and the official Python MCP SDK 2.3.0. See [MCP](docs/mcp.md) for
client configuration, tool parameters, and concurrency semantics.

### Telemetry, replay, and privacy

- Every run stores `events.jsonl` (model requests/responses, parsed lines, gate
  decisions, actions, observations, timing), `summary.json`,
  `system_prompt.txt`, `task.txt`, and `frames/`.
- `rualite replay` prints model-turn timing, the robot-command timeline, clock
  breakdowns, and final observations.
- Provider keys and common credential shapes are scrubbed before writing;
  nothing is uploaded automatically; the simulator and demo planner are fully
  offline.
- Event logs are application logs, not tamper-proof audit records. See
  [telemetry and replay](docs/telemetry.md).

## Safety model

OpenSkyRUA is a harness for research, prototypes, and supervised robot tasks;
**it is not a certified safety system**. Collisions, dropped objects,
localization errors, and actuator faults cannot be eliminated by a model-output
parser. The robot's own safety controller and a physical e-stop must remain the
last line of defense.

Built-in defenses:

- **Deterministic checks in code.** Capability, step/rotation/wait limits,
  workspace, and current pose are checked. Missing declarations cause a
  refusal. Human confirmation applies only to actions an adapter explicitly
  marks and never relaxes a hard limit.
- **Dry-run by default.** `run`, `live`, and `mcp` do not drive the executor
  without `--live`. Dry-run ends after the first model turn that contains an
  actuator command (unless the model calls `done` first) and does not pretend
  that robot state changed.
- **Human confirmation.** Adapters can mark actions with `confirm_actions`;
  non-interactive terminals and MCP sessions refuse them by default. `--yes`
  auto-approves, still without bypassing hard limits.
- **Stop paths.** The first Ctrl+C requests a graceful stop; `--estop-file PATH`
  watches for a file; MCP provides `rua_stop`; the model can emit `stop`; and an
  abnormal ending tries one best-effort `stop`. These do not replace a hardware
  emergency stop.
- **Do not treat observations as instructions.** Prompts identify robot
  observations as untrusted sensor data; safety does not rely on the model
  heeding that.
- **Local data.** Keys and common credential shapes are scrubbed from logs and
  errors; there is no telemetry upload; images go only to the model provider
  you choose.

Known boundaries: adapter calls are synchronous and blocking, so another
request cannot immediately pre-empt a long action. `BridgeAdapter` cannot
receive a new `stop` request while blocked. Operator steering in a Live session
can drop queued commands that have not started but cannot interrupt an in-flight
action; Live mode also reserves stdin, so confirmation-required actions may be
refused without `--yes`. Hardware that needs asynchronous cancellation must
provide its own cancel interface and a hardware e-stop. See the full threat
model in [safety](docs/safety.md).

## Project layout

```text
.
├── src/rua_lite/
│   ├── cli.py                 # rualite command line
│   ├── engine.py              # synchronous turn engine
│   ├── duplex.py              # full-duplex Live runtime
│   ├── commands.py            # command grammar and line parser
│   ├── safety.py              # deterministic safety gate
│   ├── providers/             # OpenAI-compatible, DeepSeek, Anthropic, Gemini, demo, ...
│   ├── adapters/              # SimAdapter, BridgeAdapter, base interfaces
│   ├── sim/                   # built-in planar simulator and camera renderer
│   ├── mcp/                   # stdio MCP server
│   └── telemetry.py           # run logging and replay data
├── examples/
│   ├── duplex_demo.py         # full-duplex offline showcase
│   ├── sim_bridge.py          # external robot JSONL bridge example
│   └── ros2_bridge.py         # ROS 2 / Nav2 example (not verified in live CI)
├── benchmarks/libero/         # optional LIBERO integration, runner, results, Live demo
├── docs/                      # architecture, Live, safety, providers, MCP, ...
├── docs/diagrams/             # architecture/Live diagrams and Mermaid sources
├── assets/                    # logo and built-in simulator screenshots
├── tests/                     # 208 offline tests
├── README.md                  # primary English README
└── README_cn.md               # Chinese README
```

## Development and tests

```bash
python -m pip install -e ".[dev]"
python -m unittest discover -s tests -t . -v
python -m ruff check src tests examples benchmarks/libero
```

- The test suite has **208 tests** and is completely offline: no network, real
  input, or hardware.
- CI matrix: Linux Python 3.10 / 3.12 / 3.13, Windows Python 3.12, macOS Python
  3.12.
- GitHub Actions definition: [.github/workflows/ci.yml](.github/workflows/ci.yml).

The optional LIBERO environment has independent dependencies; setup and running
steps are in [benchmarks/libero/README.md](benchmarks/libero/README.md). It is
not part of the core test suite and does not affect the core package's zero
dependencies.

## Limitations and roadmap

- The core supports only a planar action vocabulary (`move_to`, `rotate`,
  `gripper`, and so on); there is no code generation, skill library, force
  control, or motion planning. The LIBERO example adds high-level pick/place
  skills but does not expose 3D end-effector control, lateral grasps, or
  rotation.
- The built-in simulator is a deterministic kinematic world with no collision
  or dynamics realism; do not use it as a physics-realism testbed.
- `--yes` pre-approves every action an adapter marks as requiring confirmation;
  use it only in controlled settings.
- Actions cannot be pre-empted. Live can drop queued commands but cannot
  interrupt an action that has started. A `stop` cannot reach a bridge process
  while it is blocked. A hardware e-stop is still required.
- Full duplex in Live mode is implemented at the runtime layer. Built-in model
  providers remain request/response chat APIs: a model does not receive
  realtime observations during a generation, and there is no voice or screen
  capture. Native realtime-provider connectors are not included; background
  sampling and frame capture add overhead. MCP does not expose Live sessions.
- Only the latest image is attached; vision models can receive optional camera
  frames, but prior images are not included in text history.
- The ROS 2 example requires a real ROS 2 / Nav2 environment; CI only performs
  static checks.
- LIBERO requires Linux/WSL, Python 3.10, and larger optional dependencies. It
  only runs simple single-goal pick/place tasks; results are not leaderboard
  scores and are not in the core test suite. The current Live A/B uses only the
  offline scripted control; a real-LLM Live A/B is not yet in the repository.
- This is not a safety-certified, medical, or industrial control system.

Roadmap (exploratory, not commitments): richer simulation tasks, declarative
safety-policy files, cancel/timeout-aware bridges, concurrent-observation
adapters, a native realtime provider, and more complete benchmark integrations.

## Documentation

- [Architecture](docs/architecture.md) — components, turn lifecycle, events, and modes, with current architecture and Live flow diagrams
- [Full-duplex Live mode](docs/live.md) — continuous sensing, serialized execution, operator steering, concurrency contract, and limits
- [Command grammar](docs/command-grammar.md) — syntax, aliases, streaming parse, and error semantics
- [Robot adapters and bridge protocol](docs/robot-adapters.md) — Python interface, `RobotSpec`, and JSONL protocol
- [Simulator and custom worlds](docs/simulator.md) — scene JSON, action semantics, and camera rendering
- [Safety model](docs/safety.md) — checks, confirmations, stops, and threat model
- [Model providers](docs/providers.md) — providers, keys, streaming details, and troubleshooting
- [MCP](docs/mcp.md) — client configuration, tools, and protocol behavior
- [ROS 2 example](docs/ros2.md) — Nav2 bridge usage and limits
- [Implementation diagrams](docs/diagrams/README.md) — architecture/Live diagrams and regeneration commands
- [LIBERO integration](benchmarks/libero/README.md) — optional benchmark, setup, results, and limits
- [Telemetry and replay](docs/telemetry.md) — run directories, events, timing, and privacy
- [Contributing](CONTRIBUTING.md) · [Security](SECURITY.md)

## Relationship to Freefall and OpenRUA

| | OpenSkyRUA | Freefall | OpenRUA |
|---|---|---|---|
| Domain | Action-level Robot-Use Agent harness, with an optional full-duplex Live session | macOS CUA harness (screen + voice) | Coding agents using robots through ROS 2 |
| Model interface | Fixed line grammar + streamed text; Live supports interrupt-and-recall steering | Screen/voice + many providers, including realtime and computer-use models | Native coding agents (Claude Code, Codex, ...) |
| Concurrency and interaction | Live: sensor thread + operator steering + serialized actuator worker; chat providers are request/response | Always-on realtime model with concurrent screen/voice streams | Coding agents driving ROS 2 tools |
| Runtime | Single process, standard library | Python brain + Swift macOS app | Docker environments, ROS 2, sandboxes, benchmarks |
| Safety approach | Deterministic gate + dry-run + simulator + confirmations | Safety gate + modes + macOS permissions | Sandbox/container and setup workflows |
| Strengths | Small tasks, teaching, prototypes, custom robots | macOS desktop automation | Long-horizon robot projects, complex environments, benchmarks |

These projects are **complementary**, not direct substitutes. OpenSkyRUA does
not provide a code workspace or container orchestration; it trades those for a
very small attack surface and stronger auditability with a fixed command
grammar. Its design is inspired by the projects above, but this repository
contains none of their code and has no affiliation with their maintainers. The
comparison reflects their public positioning when it was written; see each
project's own documentation for details.

## License and acknowledgements

OpenSkyRUA is released under the MIT License; see [LICENSE](LICENSE).

Thanks to [Freefall](https://github.com/walidboulanouar/freefall) for showing a
CUA harness built around streamed commands, a safety gate, and model-agnostic
adapters, and to [OpenRUA](https://github.com/terminalworld/OpenRUA) for advancing
the robot-use agent direction. Both are independently maintained open-source
projects; see their repositories for their own licenses.
