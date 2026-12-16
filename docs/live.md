# Full-duplex Live mode

`rualite live` runs one task as a continuous, two-way Live session. The idea is
inspired by [Freefall](https://github.com/walidboulanouar/freefall)'s Live mode:
keep sensing the world, execute commands while the model is still generating,
and accept a new operator instruction when the plan changes.

This document describes what the mode does, how to use it, its safety
properties, and its limits.

## What "full duplex" means here

The **agent session** is full duplex:

- a background sensor thread keeps sampling the robot;
- completed command lines stream into a serialized actuator queue while the
  model is still writing;
- an operator can send a new directive at any time, including during an active
  model generation or a running action;
- steering abandons the active generation, discards commands that have not
  started, and starts a new model request from the newest report and
  observation.

The **model provider boundary remains request/response** for the chat
providers shipped in this repository. OpenAI-compatible, DeepSeek, Anthropic,
Gemini, and the offline demo planner are not called as persistent realtime
sessions. In particular:

- The chat model does not receive observations or action results while a single
  HTTP response is being generated.
- Steering is implemented by interrupting the current generation and asking the
  model again with the completed-action report and new observation.
- The previous provider stream may still be open for a while after it is
  abandoned. Its later tokens are ignored. This is why a barge-in can start a
  new request before the old request has physically closed.

If you need token-level realtime input (for example, an audio/vision realtime
API), that provider still has to be built. The Live runtime and its event log
are the harness side of that design; the chat providers exercise it
reactively.

This distinction matters when reading results: the harness is concurrent, but
a single chat completion is not a bidirectional stream.

## Quick start

The Live command is dry-run by default, just like `rualite run`. Pass `--live`
only when you want accepted commands to reach the robot. The word "Live" in the
command name is the session architecture; `--live` still means "actuate".

```bash
# Preview and dry-run the first plan.
rualite live "Pick up the red cube." --provider demo --no-render

# Run against the simulator with real simulated actuation.
rualite live "Pick up the red cube." --provider demo --live --no-render
```

With a real provider, start dry-run and review the first plan:

```bash
export OPENAI_API_KEY=...
rualite live "Pick up the red cube and place it in the drop zone." \
  --provider openai:YOUR_MODEL
```

If stdin is a terminal, the CLI prints a short input hint. While the session is
running, type a new directive and press Enter. Empty lines are ignored.
`/stop` (or `:stop`) and Ctrl+C request a graceful stop.

```text
live input: type a new directive and press Enter; /stop or Ctrl+C stops the run
...
> move_to 0.4427 0.2214
  ok: moved to (0.443, 0.221)
operator steering: Wait, use the blue cube instead.
```

`rualite duplex` is an alias for `rualite live`.

### Reproducible showcase

For a deterministic, offline demonstration that does not require timing a
terminal keystroke, run:

```bash
python examples/duplex_demo.py
```

The example uses the offline planner and a simulator whose first actuator call
is deliberately slow. A scripted operator submits a new task while that first
generation is still open. The output shows the model stream waiting, a
background sensor sampling during the slow move, the operator switch to the
blue cube, and the queued second command being dropped. It finishes with the
blue cube in the drop zone and prints a summary like:

```text
[  0.06s] [model] first actuator call is running; this generation is still open
[  0.27s] [sensor] background sample 1 while an actuator call is in flight
[  0.45s] [operator] Pick up the blue cube and place it in the drop zone.
[  0.47s] operator steering: Pick up the blue cube and place it in the drop zone.

Showcase summary
  final status: done
  final summary: Placed blue cube in drop zone.
  operator directives accepted: 1
  queued commands dropped when steering arrived: 1
  background sensor samples: 10
  sensor samples while an actuator call was in flight: 9
  blue cube in drop zone: True
```

The exact sample counts depend on the configured `observation_interval_s`.
The script is covered by an offline end-to-end test. Its source is
[examples/duplex_demo.py](../examples/duplex_demo.py).

### LIBERO simulator demo

For the same Live mode in a real robot-simulation environment, the optional
[LIBERO integration](../benchmarks/libero/README.md) includes a demo using the
actual LIBERO-Object simulator and its high-level pick/place skill adapter:

```bash
# In the Python 3.10 LIBERO environment described in benchmarks/libero/README.md
export LIBERO_ROOT="$HOME/rua-bench/LIBERO"
export MUJOCO_GL=osmesa
"$HOME/rua-bench/.venv-libero/bin/python" benchmarks/libero/live_demo.py \
  --suite libero_object --task-id 0 --init-state 0 \
  --gif benchmarks/libero/results/live-demo/demo.gif \
  --mp4 benchmarks/libero/results/live-demo/demo.mp4
```

The script starts with the incomplete request "Pick up the alphabet soup." The
first LIBERO move is deliberately paced for 1.5 s, and a scripted operator submits
the official task while that action is running: "pick up the alphabet soup and
place it in the basket". The queued `gripper close` from the first plan is
discarded; the in-flight move completes; the next generation carries the soup
to the basket. The final result is checked with LIBERO's own
`env.check_success()`:

```text
[   7.68s] > move_to -0.1197 -0.2399
[   7.68s] [robot] first LIBERO action 'move_to' is in progress; the operator can steer now
[   7.98s] [operator] pick up the alphabet soup and place it in the basket
[   7.98s] operator steering: pick up the alphabet soup and place it in the basket
...
LIBERO task_success: True
operator directives: 1  queued commands dropped on steering: 1
background observation samples: 3
```

The default provider is the offline scripted planner; `--provider` accepts the
same provider specifications as the benchmark runner. The demo is an optional
LIBERO integration, not part of the zero-dependency core or its CI test suite.

Two LIBERO-specific details are intentional. First, the MuJoCo offscreen
context is owned by the thread that created the environment, so
`LiberoAdapter`'s own renderer only runs on that thread; background sensor
samples read state but carry no images. Second, the adapter is not declared as
concurrent: when a high-level skill is blocking, the Live sensor thread waits
for it.

The continuous demo video is separate from that observation path.
`live_demo.py` installs a step-level recorder for `--gif`/`--mp4`; it captures a
frame after each environment step (plus initial and final frames) using a
per-thread `mujoco.Renderer`. Those frames are for the visual asset only: they
are not fed to the model and do not change adapter concurrency. The inline GIF
samples every second captured frame (64 frames at 12 fps), and the full-rate
MP4 keeps all 127 frames at 20 fps. The continuous GIF is at
[benchmarks/libero/results/live-demo/demo.gif](../benchmarks/libero/results/live-demo/demo.gif)
and the full-rate file is
[demo.mp4](../benchmarks/libero/results/live-demo/demo.mp4). Playback follows
simulator frames rather than wall-clock time, so the 1.5 s pacing delay and
model waits are not shown as frozen frames.

![OpenSkyRUA Live operator steering in LIBERO](../benchmarks/libero/results/live-demo/demo.gif)

The LIBERO runner also supports an Engine-vs-Live A/B on the same case set
(`--runtime engine|live`). In a 30-case offline-control comparison without
operator directives, both runtimes scored 27/30; mean engine time was
1.551 s vs 1.547 s, and Live added background observation samples (4.27 vs
3.00 per case). See the
[comparison report](../benchmarks/libero/results/live-vs-engine/comparison.md).

Useful options:

| Option | Effect |
|---|---|
| `--live` | Allow accepted commands to reach the robot. Without it the session is a dry-run preview. |
| `--observe-interval SECONDS` | Background sensor sampling period (default `0.5`). |
| `--max-seconds SECONDS` | Wall-clock limit for the whole session. |
| `--max-turns N` | Limit generation attempts, including interrupted attempts. |
| `--no-stdin` | Do not read operator directives from stdin. If stdin is a terminal, interactive confirmation can use it instead. |
| `--yes` | Pre-approve actions the adapter marks for confirmation. |
| `--estop-file PATH` | Latch a stop request when the file exists. |

## Interaction model

```mermaid
flowchart LR
    S[Sensor thread<br/>every observe-interval] --> O[Latest observation]
    O --> M[Model reader<br/>streamed chat completion]
    M -->|complete lines| L[Line parser]
    L -->|actuator / observe jobs| Q[(Serialized action queue)]
    Q --> G[SafetyGate at execution time]
    G --> A[Actuator worker]
    A --> R[Robot or simulator]
    A -->|action results| H[History and reports]
    I[Operator stdin] -->|new directive| X[Interrupt current plan]
    X -->|abandon| M
    H -->|next report + observation| M
    O --> H
```

The rendered end-to-end plan/event lifecycle, including steering, the
serialized worker, and finalization, is in the
[implementation diagrams](architecture.md#implementation-diagrams).

The concurrency is deliberately narrow:

1. **Sensor thread.** Calls `robot.observe()` every
   `--observe-interval` seconds and updates the latest observation. Samples are
   logged as observation events with reason `live`.
2. **One model reader.** A request runs in its own thread and streams complete
   lines into the parser. Starting a new generation after steering does not
   require the previous reader to have finished.
3. **One serialized actuator worker.** All actuator commands and `observe` jobs
   go through this single queue. There are never two `robot.act()` calls at the
   same time. The safety gate runs inside the worker, at execution time, with
   the newest known pose.
4. **Operator input.** `submit_user_text(text)` queues a directive. The main
   loop polls this queue frequently. A directive marks the current plan as
   interrupted, sets a cancellation flag for its reader, and makes the worker
   discard jobs from that plan that have not started.
5. **Action reports and fresh observation.** After all queued work for the
   interrupted plan has finished, the harness sends a `LIVE USER DIRECTIVE`
   message containing the directive, the commands that actually completed, the
   number of discarded jobs, and a fresh observation. A new generation starts.

A blocking actuator call cannot be preempted. If a barge-in arrives while
`robot.act()` is running, that call finishes and its result is included in the
report. Later jobs from the interrupted plan are dropped. This is the same
in-flight-action limit as the regular engine.

## Operator steering semantics

When a directive arrives during a Live session:

- The current plan is marked as interrupted. Output from its old generation is
  ignored after that point.
- Commands from that plan that have not started are discarded. The action
  worker counts them and the next report notes how many were dropped.
- An already-running action is allowed to finish. Its result is reported to
  the next generation.
- The current plan is not resumed. The next generation gets the newest
  operator directive, a report of the completed commands, and a fresh
  observation.
- A directive that arrives after the model's `done` but before that plan is
  finalized can override it. A terminal robot/provider error is not overridden.
- A job that passed the gate but was waiting for a confirmation prompt when
  steering arrived is re-checked before actuation, reported as `CANCELLED`, and
  not sent to the robot.
- Directives received while no plan is active are carried into the next model
  request.

Operator messages appear in prompt history as:

```text
LIVE USER DIRECTIVE: <directive>
...
CURRENT_OBSERVATION:
...
```

The Live system prompt calls these urgent steering instructions and tells the
model that a newer directive supersedes conflicting earlier instructions. It
also explains that a reply can be interrupted and that queued commands can be
discarded.

## What is continuous and what is not

Chat providers still see observations at generation boundaries. The sensor
thread runs continuously and reports events; the newest observation is included
in the next user message after an action plan, a failure, or a steering
interrupt. Action results are likewise delivered in the next report. A refused
or failed action marks the active plan as halted and causes the harness to stop
reading that generation and request a new one; an adapter exception or invalid
action result ends the session with `robot_error`.

The Live mode therefore gives you continuous **sensing and steering** at the
agent level without pretending that an HTTP chat completion is a realtime
multimodal session. A native realtime provider would be able to consume sensor
and operator events during generation; that provider connector is not included
yet.

## Safety behavior

The deterministic gate and dry-run contract are unchanged:

- Every actuator job is checked by `SafetyGate` immediately before it runs, not
  when it was parsed. This matters because an observation or an earlier action
  can change the pose in between.
- The gate uses the latest known pose and the same `RobotSpec` limits as the
  regular engine. `--yes` still never relaxes a hard limit.
- Commands execute one at a time.
- If a command is refused, confirmation is declined, or an action fails, the
  rest of that reply is skipped. A new generation receives the report and a
  fresh observation.
- Dry-run still sends nothing to the actuator. A dry-run Live session ends with
  `dry_run` after the first plan that contains actuator commands, unless the
  model calls `done`.
- Failed observations can end the session with `robot_error`.

Confirmations and steering share stdin. Therefore Live mode reserves stdin for
operator directives by default. Actions that require confirmation are refused
unless `--yes` is passed. With `--no-stdin`, stdin is not used for steering and
an interactive terminal can be used for confirmations instead. When stdin is
not a terminal, no interactive confirmer is available either.

Stopping still has the regular limitations. A stop request signals the engine
and prevents new jobs from starting, but an actuator call that is already
blocking must return before the session can finish. A `stop` line does not
cancel an in-flight call. Use a hardware e-stop as the final safety layer; see
[safety.md](safety.md).

## Robot adapter contract

A Live session calls `observe()` from the sensor thread while another thread may
be inside `act()`. Adapters must be safe under that usage.

- `BaseAdapter.supports_concurrent_io` defaults to `False`. With that default,
  the Live runtime serializes every observe and act call with an internal lock.
  This is safe, but the sensor thread can only sample between actuator calls.
- If an adapter sets `supports_concurrent_io = True`, it is declaring that
  concurrent `observe()` and `act()` calls are allowed. The adapter should use
  its own locks or a concurrent robot API. Setting the flag does not by itself
  make the calls overlap; for example, `SimAdapter` sets it but protects its
  simulator with a lock.
- `BridgeAdapter` does not set the flag, so the Live runtime serializes its
  calls. A bridge protocol that supports asynchronous observation would need
  its own concurrency design.
- The Live gate uses the newest pose currently known. An adapter that reports
  concurrent observations must keep those reports coherent with its own
  actuation state; otherwise leave `supports_concurrent_io` at `False` so
  observations cannot overlap an action.

See [robot-adapters.md](robot-adapters.md) for the full interface.

## Operator input API

If you drive the engine from Python instead of the CLI:

```python
from rua_lite.duplex import DuplexConfig, DuplexEngine

engine = DuplexEngine(
    provider=provider,
    robot=robot,
    config=DuplexConfig(task="...", dry_run=False),
)

# From any thread while engine.run() is active:
if engine.accepts_user_input:
    engine.submit_user_text("Wait, use the blue cube instead.")
```

`submit_user_text` returns `False` after the session stops accepting input.
`engine.request_stop("reason")` remains the programmatic stop path.

The input queue is polled by the engine loop; it is not a direct call into the
provider. This keeps provider implementations independent of the steering
mechanism.

## Events and observability

Live sessions use the regular run directory and event stream. Additional
events are:

| Event | Meaning |
|---|---|
| `duplex_start` | Sensor interval, adapter concurrency flag, and session identity. |
| `user_input` | A directive was accepted. `interrupted` says whether a plan was active. |
| `steer_applied` | A directive was incorporated into history and a new generation is starting. |
| `observation` with `reason: "live"` | A background sensor sample. `turn`, `inline`, `initial`, `final`, and `steer` samples are also used. |
| `model_request` / `model_response` with `runtime: "full-duplex"` | A generation attempt, including interrupted ones. |

The final result uses the same statuses and counters as the regular engine.
The Live CLI sets `meta.runtime` to `"full-duplex"` and records the observation
interval in `summary.json`; direct `DuplexEngine` callers can pass the same
fields to `RunRecorder(meta=...)`. `rualite replay` can read the run like any
other run; note that action-result events may be ordered differently from line
events because actions execute concurrently with generation.

## Sample and test coverage

The core test suite covers:

- a basic offline Live pick-and-place run and its recorder events;
- a command executing while the model is still generating;
- background observations arriving during a long model request;
- background observations arriving while a blocking action is in flight (with a
  declared concurrent adapter);
- operator steering that abandons the old generation and drops queued
  commands;
- steering that arrives while a command is waiting for confirmation, so the
  action is cancelled before actuation;
- gate denial in a Live session causing a replan.

The tests are offline and deterministic except for short bounded sleeps in the
concurrency probes.

## Limits

- One task per Live session. The session ends on `done`, `answered`, a budget,
  or a stop; it is not an always-on background desktop/voice service.
- No voice capture, audio playback, screen capture, or realtime model transport
  is included.
- Current chat providers are request/response. A barge-in starts a new request
  and ignores the old stream; the old request may still be billed.
- In-flight actuator calls remain non-preemptible.
- Background observations can be expensive or produce many frames; tune
  `--observe-interval` and use `--no-render` when camera frames are not needed.
- Only the newest observation is sent to a chat model. Historical observations
  remain in the event log and frame directory.
- `rualite live` is not exposed through the MCP tools yet. Run regular tasks
  through MCP, or drive `DuplexEngine` directly.
