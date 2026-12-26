# OpenSkyRUA × LIBERO benchmark validation

This directory is an **optional** benchmark integration for OpenSkyRUA. It runs
real [LIBERO](https://github.com/Lifelong-Robot-Learning/LIBERO) manipulation
episodes with OpenSkyRUA's normal observe → plan → safety-gate → act loop. LIBERO
is a widely used robot-learning benchmark and is also among the benchmarks
referenced by [OpenRUA](https://github.com/terminalworld/OpenRUA) in the RUA
context.

It is a **demo validation**, not a leaderboard submission:

- The model plans with OpenSkyRUA's line command grammar.
- A high-level LIBERO adapter turns `move_to`, `gripper close` and
  `gripper open` into grasp and release skills. It uses the simulator's object
  and zone positions from the observation as planning state.
- The task instruction, environment, fixed initial states, and success
  predicate are LIBERO's. No LIBERO demonstration dataset is downloaded or
  replayed.

The integration is kept outside the zero-dependency core and is not included
in the `rua-lite` wheel. An installed-package mode additionally runs the
LIBERO-PRO Object perturbation suites through the same runner.

> Project naming: the brand is **OpenSkyRUA**. The package/CLI identifiers
> (`rua-lite`, `rua_lite`, `rualite`) remain unchanged, and archived benchmark
> reports and charts under `results/` retain their original `RUA Lite` labels
> for provenance.

## Evaluation

### Cross-benchmark expansion

The latest cross-benchmark results are in
[results/cross-benchmark/benchmark-summary.md](results/cross-benchmark/benchmark-summary.md),
with machine-readable data in
[benchmark-summary.json](results/cross-benchmark/benchmark-summary.json) and
raw reports next to it. The new rows use BDDL instructions:

- **Rows:** LIBERO-Object (30 cases), LIBERO-Spatial (30), a LIBERO-Goal
  supported subset (tasks 6 and 8; 6 cases), and LIBERO-PRO Object-LAN,
  Object-Object, Object-Swap, and Object-Task (10 cases each at initial state
  0). 106 executed cases per provider.
- **Success:** DeepSeek-V4.1-Flash 94/106 (88.7%); scripted control 96/106
  (90.6%); case-level agreement 102/106. DeepSeek matches the control on six of
  seven rows and is two cases lower on LIBERO-Spatial (23/30 vs 25/30).
- **Reliability:** zero provider errors; zero DeepSeek infrastructure-error
  cases; 974 safety-gate checks allowed and zero denials. The scripted control
  has two simulator `robot_error` cases. Five DeepSeek failures stopped at the
  2,048-token output limit and ended `no_action`.
- **Coverage:** Goal is a 2/10-task supported subset; LIBERO-10 (Long) and
  LIBERO-90 are not included in this pass; LIBERO-PRO covers only the four
  Object perturbation variants. New rows used `--no-render`.

### Engine vs full-duplex Live (30 cases, offline control)

The same 30 LIBERO-Object cases (10 tasks × fixed initial states 0, 1, 2) were
run with both `--runtime engine` and `--runtime live` using the offline
`demo:auto` planner, `--observe-interval 0.5`, the same `max_turns`,
`max_commands`, `max_seconds`, `max_tokens`, temperature, seed, and rendering
settings. The Live run injected no operator directives.

| Runtime | LIBERO success | Mean engine s/case | 30-case runner wall s |
|---|---:|---:|---:|
| `engine` | 27/30 (90.0%) | 1.551 | 144.54 |
| `live` | 27/30 (90.0%) | 1.547 | 145.56 |

- **Outcomes:** 30/30 paired case outcomes agree (27 both success, 3 both
  failure). The three shared failures are the same as in the original Object
  evaluation: task 2 state 2 and task 4 states 1 and 2.
- **Time:** mean engine time differs by -0.004 s/case; median 1.677 vs
  1.610 s; p90 1.867 vs 1.913 s. Runner wall time is 1.02 s higher for Live.
  Live was faster in 14/30 cases, slower in 15/30, with one tie.
- **Runtime behavior:** turns (2.00/case), commands (4.00/case), environment
  steps (164.3/case), the 120 safety-gate checks, and zero denials/infrastructure
  errors are identical. Live produced 128 observation samples versus 90 for the
  regular engine (4.27 vs 3.00 per case) because of background sensing.
- **Scope:** the provider is the offline scripted planner, not an LLM, and no
  operator steering was exercised. This isolates runtime overhead; it is not a
  model-quality comparison. Full tables and paired per-case timings are in
  [results/live-vs-engine/comparison.md](results/live-vs-engine/comparison.md).

### Original LIBERO-Object evaluation (30 cases)

This earlier, deeper analysis used the benchmark metadata instruction and
rendered frames. Its full report is
[results/evaluation.md](results/evaluation.md). In short:

- **Matrix:** all 10 `libero_object` tasks × fixed initial states 0, 1, 2 =
  30 cases per provider, 60 simulated episodes including the control.
- **Providers:** DeepSeek-V4.1-Flash (`deepseek:deepseek-flash`; API model id
  `deepseek-flash`) and the offline scripted control (`demo:auto`, not an LLM).
  Both use the same adapter, safety gate, and command grammar.
- **Task success:** 27/30 (90.0%, 95% Wilson CI 74.4%–96.5%) for both; case-level
  outcome agreement is 30/30.
- **Failures:** the same three cases fail for both providers (task 2 state 2,
  task 4 state 1, task 4 state 2). Since the scripted control fails them as
  well, they point at the current top-down release skill, not at model planning
  or infrastructure.
- **Reliability:** 0 provider/robot/engine infrastructure errors;
  270/270 safety-gate checks allowed; 0 provider response errors. The 4 failed
  adapter actions are recovery attempts in those three shared failures.
- **Cost:** 574,090 tokens for DeepSeek (mean 19,136 per case); engine time
  6.515 s/case vs 1.542 s/case for the scripted control. Simulator setup is
  about 3.2 s/case and is reported separately.
- **Budget per case:** `max_turns=8`, `max_commands=30`, `max_seconds=120`,
  `max_tokens=2048`, temperature 0.0, `env_seed=0`, no vision.

Artifacts:

- [DeepSeek report JSON](results/libero_object-10tasks-3states-deepseek-v4.1-flash.json)
  ([metrics Markdown](results/libero_object-10tasks-3states-deepseek-v4.1-flash.md))
  and [scripted control JSON](results/libero_object-10tasks-3states-demo-planner.json)
  ([metrics Markdown](results/libero_object-10tasks-3states-demo-planner.md)).
- [Evaluation analysis](results/evaluation.md),
  [metrics overview](results/evaluation-overview.png),
  [demo animation](results/demo.gif), and [storyboard](results/demo-storyboard.png).

![Evaluation overview: task success, wall-clock split, case outcomes, and cost scatter](results/evaluation-overview.png)

An earlier 6-case smoke run (state 0 only, 6/6 success) is retained at
[results/libero_object-0-1-5-6-8-9-deepseek-v4.1-flash.json](results/libero_object-0-1-5-6-8-9-deepseek-v4.1-flash.json).

A direct provider spot check with one rendered LIBERO frame and
DeepSeek-V4.1-Flash accepted image input and answered a visible-text question
correctly (`"Milk"` on the red carton; see
[the check artifact](results/deepseek-v4.1-flash-image-spot-check.json)). The
30-case run above did not enable `--vision`; the model planned from the text
observation. Image frames were still rendered and recorded locally.

## Environment setup

The reported runs used WSL2 Ubuntu 26.04, Python 3.10.22, and CPU MuJoCo
rendering through OSMesa. A GPU is not needed for this runner.

### 1. System libraries and LIBERO checkout

```bash
# Headless offscreen rendering. Other GL libraries are normally already
# present; install libgl1/libglib2.0-0/libegl1 too if their absence is reported.
sudo apt-get update
sudo apt-get install -y libosmesa6

git clone --depth 1 https://github.com/Lifelong-Robot-Learning/LIBERO.git \
  "$HOME/rua-bench/LIBERO"
```

### 2. Python 3.10 environment

The commands below use [`uv`](https://docs.astral.sh/uv/), but a conda/pyenv
Python 3.10 environment with the same packages works as well.

```bash
uv python install 3.10
uv venv --python 3.10 "$HOME/rua-bench/.venv-libero"
uv pip install --python "$HOME/rua-bench/.venv-libero/bin/python" \
  -r benchmarks/libero/requirements-libero.txt
uv pip install --python "$HOME/rua-bench/.venv-libero/bin/python" \
  'torch==2.5.1' --index-url https://download.pytorch.org/whl/cpu
```

`requirements-libero.txt` contains only the simulation/benchmark runtime, not
LIBERO's training dependencies. Important pins:

- **MuJoCo 2.3.7** — robosuite 1.4.0 fails on MuJoCo 3.x during reset. Do not
  upgrade it.
- **Robosuite 1.4.0, bddl 1.0.1, numpy 1.26.4, gym 0.25.2** — the tested
  LIBERO simulation stack.
- **PyTorch 2.5.1 (CPU)** — LIBERO's benchmark loader reads fixed initial
  states with `torch.load`; this version works without the newer
  `weights_only` default.

Do **not** `pip install -e .` inside the LIBERO checkout. The checkout's
namespace-style layout (`LIBERO/libero/libero`) does not install cleanly with
its current `setup.py`; `run.py` puts the checkout on `sys.path` and writes a
LIBERO config file for its own process instead. Also avoid installing LIBERO's
full `requirements.txt` unless you need its training stack: it pins an older
torch and unrelated training dependencies.

### 3. Optional installed-package environment (LIBERO and LIBERO-PRO)

[`libero-pro-benchmark`](https://pypi.org/project/libero-pro-benchmark/0.1.1/)
is an independent modernized extraction that bundles the LIBERO task
definitions and the covered LIBERO-PRO variants. Install it in a **separate**
Python 3.10 environment; it provides the same `libero` import package as the
source checkout, so both cannot coexist in one virtualenv:

```bash
uv venv --python 3.10 "$HOME/rua-bench/.venv-libero-pro"
uv pip install --python "$HOME/rua-bench/.venv-libero-pro/bin/python" \
  -r benchmarks/libero/requirements-libero-pro.txt
```

Use `--libero-mode package` with that interpreter. The source checkout is not
needed in this mode, and no `LIBERO_ROOT` is read:

```bash
env MUJOCO_GL=osmesa "$HOME/rua-bench/.venv-libero-pro/bin/python" \
  benchmarks/libero/run.py \
  --libero-mode package \
  --suite libero_object_lan \
  --tasks all \
  --init-state 0 \
  --instruction-source bddl \
  --provider deepseek:deepseek-flash \
  --report benchmarks/libero/results/pro-language.json
```

Use `--instruction-source bddl` for LIBERO-PRO language and task perturbation
suites: their benchmark metadata `task.language` can retain the unperturbed
sentence while the scene's BDDL `(:language ...)` contains the perturbed
instruction. The installed package is also useful for the standard LIBERO
suites; both modes share the same runner, adapter, and metrics. The tested
package pins MuJoCo 2.3.7 and robosuite 1.4.0.

### 4. Run

```bash
export LIBERO_ROOT="$HOME/rua-bench/LIBERO"
export DEEPSEEK_API_KEY=...          # or use --api-key-env for another variable

"$HOME/rua-bench/.venv-libero/bin/python" benchmarks/libero/run.py \
  --suite libero_object \
  --tasks all \
  --init-state 0-2 \
  --provider deepseek:deepseek-flash \
  --report benchmarks/libero/results/my-run.json
```

`--vision` is opt-in (the reported runs left it off). `--report` writes both the
JSON report and a human-readable `.md` metrics sidecar.

`run.py` adds `src/` to `sys.path` itself, so installing OpenSkyRUA into the
LIBERO environment is optional. It creates its own LIBERO config under
`~/.rua-lite/libero-config/` and does not depend on `~/.libero/config.yaml`.
Rendering defaults to OSMesa; use `--mujoco-gl egl` on a Linux host where EGL
works. Run logs are written under `benchmarks/libero/runs/` unless
`--no-run-log` is passed.

Useful flags:

- `--list-tasks --suite libero_object` prints task ids and languages.
- `--tasks` accepts comma-separated ids, ranges, or `all`.
- `--init-state` (alias `--init-states`) accepts one fixed initial-state index,
  a comma list, or a range (for example `0`, `0,1,2`, or `0-2`). Each task's
  `.pruned_init` file is used.
- `--libero-mode source|package` selects the checkout or installed package.
- `--instruction-source task|bddl` selects benchmark metadata or BDDL language.
- `--runtime engine|live` selects the synchronous `Engine` (default) or the
  full-duplex `DuplexEngine`; `--observe-interval` sets the background
  observation interval for Live (default: 0.5 s).
- `--max-turns`, `--max-commands`, `--max-seconds`, `--max-tokens`,
  `--temperature`, `--vision`, and `--no-render` mirror the harness limits.
- `--no-run-log` disables OpenSkyRUA run logs; timing metrics then have less
  detail. The reported runs used run logs.
- `--no-markdown-report` suppresses the Markdown sidecar.

The runner sets `dry_run=False` only because its robot is the LIBERO simulator;
the core `rualite run`/`rualite mcp` dry-run defaults are unchanged.

#### Runtime A/B

The same runner can evaluate the full-duplex runtime on the same case set:

```bash
"$HOME/rua-bench/.venv-libero/bin/python" benchmarks/libero/run.py \
  --suite libero_object --tasks all --init-state 0-2 \
  --provider demo:auto \
  --runtime live --observe-interval 0.5 \
  --max-seconds 120 \
  --report benchmarks/libero/results/live-vs-engine/object-30cases-demo-live.json
```

Unlike `live_demo.py`, this benchmark path does not inject operator directives;
it measures task success, runtime time, and overhead on the same tasks. For an
A/B comparison, run once with `--runtime engine` and once with `--runtime live`,
then compare the two JSON reports:

```bash
python benchmarks/libero/compare_runtimes.py \
  --engine benchmarks/libero/results/live-vs-engine/object-30cases-demo-engine.json \
  --live benchmarks/libero/results/live-vs-engine/object-30cases-demo-live.json \
  --out benchmarks/libero/results/live-vs-engine/comparison.md
```

The comparison requires matching providers and matching `(suite, task, initial
state)` cases. Both runs should use the same `--max-*`, `--vision`, and
`--no-render` flags.

### 5. Full-duplex Live demo

A short Live session in the real LIBERO simulator is available separately. It
uses the same environment setup, adapter, and provider factory but switches to
`DuplexEngine`:

```bash
export LIBERO_ROOT="$HOME/rua-bench/LIBERO"
export MUJOCO_GL=osmesa
"$HOME/rua-bench/.venv-libero/bin/python" benchmarks/libero/live_demo.py \
  --suite libero_object --task-id 0 --init-state 0 \
  --gif benchmarks/libero/results/live-demo/demo.gif \
  --mp4 benchmarks/libero/results/live-demo/demo.mp4
```

The demo starts with the incomplete request "Pick up the alphabet soup."
Operator steering and actuator execution run concurrently; while the first
(paced) LIBERO move is in progress, a scripted operator submits the official
task, "pick up the alphabet soup and place it in the basket". The first plan's
queued `gripper close` is dropped, the in-flight move completes, and the next
generation finishes the official goal. The script checks LIBERO's
`env.check_success()` and prints engine/timeline metrics similar to:

```text
LIBERO Live demo summary
  engine status: done
  engine summary: Placed alphabet soup in basket.
  LIBERO task_success: True
  operator directives: 1  queued commands dropped on steering: 1
  background observation samples: 3
  turns: 3  commands: 4  denied: 0  errors: 0
```

![OpenSkyRUA Live operator steering in LIBERO](results/live-demo/demo.gif)

The default provider is the offline demo planner, so the command needs no API
key. Pass `--provider` (and the usual provider options) to use a real model.
The demo is intentionally paced: its first actuator call sleeps for 1.5 s to
provide a reliable steering window; it is not a performance measurement.

`--gif` and `--mp4` use a step-level recorder. After every environment step
(plus initial and final frames), `StepFrameRecorder` renders the agent-view
camera with a separate per-thread `mujoco.Renderer`. The inline GIF samples
every second capture (64 frames at 12 fps, 384 px, 64-color palette); the MP4
keeps all 127 frames at 20 fps. The standalone renderer already returns an
upright buffer in the tested OSMesa stack, unlike `env.sim.render`, which
needs the adapter's vertical flip. The legacy turn-boundary storyboard remains
available with `--storyboard-gif`.
Playback follows simulation frames rather than wall-clock time, so the 1.5 s
pacing sleep and model waits do not appear as frozen frames. The recorder adds
rendering overhead to the demo run.

In Live mode, `LiberoAdapter` remains synchronous (`supports_concurrent_io` is
false): the sensor thread waits while a high-level skill is blocking. Its
offscreen renderer still runs only on the environment-owning thread, so live
background observations carry state but no images. The step-level video comes
from the demo-only recorder and is not fed back to the model; it does not
change the adapter's concurrency.

The continuous assets are [demo.gif](results/live-demo/demo.gif) and
[demo.mp4](results/live-demo/demo.mp4).

The Live demo is optional and is not part of the zero-dependency core test
suite. Its source is [live_demo.py](live_demo.py).

## Using another model

The benchmark runner only uses the public provider interface; no benchmark
code is DeepSeek-specific. Examples:

```bash
# OpenAI (or any OpenAI-compatible endpoint)
python benchmarks/libero/run.py --suite libero_object --tasks 0 --init-state 0-2 \
  --provider openai:YOUR_MODEL

# Anthropic
python benchmarks/libero/run.py --suite libero_object --tasks 0 --init-state 0-2 \
  --provider anthropic:YOUR_MODEL

# A local OpenAI-compatible server
python benchmarks/libero/run.py --suite libero_object --tasks 0 --init-state 0-2 \
  --provider openai-compatible:my-model \
  --base-url http://127.0.0.1:8000/v1
```

Use `--api-key-env NAME` to read a key from another environment variable and
`--base-url` to override the endpoint. The same CLI flags and provider factory
are documented in [docs/providers.md](../../docs/providers.md). The API key is
read at request time and is never written to the report or run logs.
`deepseek:DeepSeek-V4.1-Flash` and `deepseek:deepseek-flash` both normalise to
the tested API id.

## How the adapter maps OpenSkyRUA commands

| OpenSkyRUA command | LIBERO skill |
|---|---|
| `observe` | Read current observation, render the agentview frame, report object/zone XY positions and success. |
| `move_to X Y` | Move the end effector on a fixed hover plane above `(X, Y)` with a closed-loop OSC position command. |
| `gripper close` | If the gripper is above an object, try top-down grasp heights and, for bowls/wide objects, lateral rim grasps; close, lift, verify that the object rose, and report failure otherwise. |
| `gripper open` | Open the gripper, let the environment settle, and report the LIBERO success predicate. For a lateral grasp, first recenter the held object over the goal zone when the gripper is already at that zone. |
| `home` | Return to the initial hover pose. |
| `wait MS` | Step the simulator with zero actions. |
| `stop` | Send a zero action and return; the simulator is synchronous. |

The adapter declares only the capabilities it implements and uses OpenSkyRUA's
deterministic safety gate (`max_step_m = 0.8 m`, workspace ±0.4 m in x/y,
`max_wait_ms = 2000`). It deliberately hides vertical grasp motion inside the
gripper skills, keeping the model's action vocabulary the same planar grammar
as the rest of OpenSkyRUA. Coordinates in the observation are privileged
simulator state, not vision estimates; the agentview image is rendered and
attached only when `--vision` is enabled.

## Metrics

Each result in the JSON report contains its actuator `trace`, timing counters,
usage, engine status, and final observation. The runner aggregates all cases
into `report["metrics"]` and writes the Markdown sidecar automatically.

- **Task success:** `env.check_success()` at the end of a model-driven episode,
  one run per case (pass@1), with a Wilson 95% confidence interval over cases.
- **Reliability:** engine status counts (`done`, `max_turns`, `no_action`, ...),
  infrastructure-error cases, cases whose engine budget ran out, failed adapter
  actions, provider response errors, safety-gate checks/verdicts/denials, and
  output-token-limit (`finish_reason=length`) counts.
- **Effort:** turns, engine commands, simulator env steps, and tokens per case
  (mean, median, p90, p95, max); tokens per successful case.
- **Per-call latency:** provider request duration, first-token latency, adapter
  action duration, observation capture, and safety-gate check duration.
- **Wall accounting:** provider/harness overlap and wall buckets are computed
  from event timestamps with interval unions. Engine wall time is partitioned
  into provider-only wait, provider/harness overlap, harness-only work, and
  unaccounted time. The engine window starts at the logged `engine_start`
  timestamp, or at zero for logs without this marker. This keeps recorder
  setup from cutting off work at the end of a run.
  A provider request window is measured from request start to
  response end and can include inline command execution because OpenSkyRUA runs
  complete lines while the response streams; it is not pure network-generation
  time. The raw work totals should not be added to the wall buckets. See
  [results/evaluation.md](results/evaluation.md#harness-reliability-and-timing)
  and the auto-generated reports for the measured values.

The timing counters are read from the per-run `events.jsonl` logs. After a
metrics-definition change, or for reports moved from another machine,
`analyze.py` can refresh the timings and Markdown sidecar from the run logs:

```bash
python benchmarks/libero/analyze.py benchmarks/libero/results/my-run.json
```

`showcase.py` renders the charts and demo assets from a report plus its run
logs:

```bash
python benchmarks/libero/showcase.py \
  --report benchmarks/libero/results/my-run.json \
  --baseline-report benchmarks/libero/results/my-control.json \
  --task-id 0 --init-state 0 \
  --output-dir benchmarks/libero/results
```

## Limitations

- **Sample scope.** The cross-benchmark expansion covers 106 executed cases per
  provider and is not a full benchmark submission: Spatial uses 3 of 50 initial
  states per task, Goal is a 2/10 supported subset, and LIBERO-PRO rows use only
  the four Object perturbations at initial state 0. LIBERO-10 (Long) and
  LIBERO-90 were not run.
- **Skill-layer and model-budget limits.** On LIBERO-Object the control and
  DeepSeek share task 2 state 2 and task 4 states 1 and 2 failures; on
  LIBERO-Spatial both fail task 9 (bowl on the wooden cabinet) in all three
  states. DeepSeek is lower on Spatial overall (23/30 vs 25/30), and five of
  its failures stopped at the 2,048-token output limit. These are skill,
  planning-verbosity, or budget constraints, not safety-gate refusals or
  provider transport errors.
- **Package provenance.** Standard rows use the official LIBERO source checkout;
  LIBERO-PRO rows use the independent
  [`libero-pro-benchmark`](https://pypi.org/project/libero-pro-benchmark/0.1.1/)
  packaged extraction (0.1.1). The packaged task definitions and success
  predicates are LIBERO's, but it is not the official upstream repository, and
  only the covered Object variants were exercised here.
- **Cross-run timing.** The DeepSeek and scripted-control batches for the new
  rows ran concurrently on the same host. Success counts and tokens are the
  intended comparisons; the latency figures in those raw reports are diagnostic
  only. The earlier Object-only timing analysis remains the controlled timing
  reference.
- **Privileged state.** Object and zone positions come from LIBERO
  observations. This is not a vision-only agent, and the camera observation is
  not required to solve the tasks.
- **Simple goals only.** The task reader accepts a single `In`/`On`
  pick-and-place goal. Other LIBERO goal predicates (open drawer, turn on
  stove, multi-object goals, fixtures, etc.) are skipped as unsupported.
- **No dynamics or force control.** The skill layer is a scripted, closed-loop
  end-effector controller. It now includes lateral rim-grasp and recentering
  heuristics for wide/hollow objects, but the model still cannot select or
  parameterize them, and general 3D planning is not exposed.
- **Stochastic model results.** DeepSeek's hosted model can change; budgets,
  prompt, and provider routing matter. One run per case is not enough to claim
  tight population-level estimates.
- **No demonstration data.** "Demo" here means selected LIBERO task scenarios,
  not the human demonstration trajectories. The runner does not download
  LIBERO datasets.
- **Live-mode concurrency.** LIBERO skills are synchronous and the agent's
  MuJoCo offscreen context belongs to its creating thread. In Live mode,
  observation calls are serialized with skills and the agent's background
  sensor observations carry no camera frames; only turn-boundary observations
  feed images to the agent. The Live demo's continuous video uses a separate
  step-level recorder and is not an agent observation path.
- **Not a leaderboard.** The result validates the harness, provider path, and
  model planning/feedback loop; it should not be compared to visuomotor policy
  leaderboard scores.

## Files and tests

- [adapter.py](adapter.py) — LIBERO adapter and deterministic top-down skills.
- [bddl_goal.py](bddl_goal.py) — minimal reader for single `In`/`On` goals and BDDL language.
- [run.py](run.py) — task/initial-state runner, provider wiring, reports, and setup; supports `--runtime engine|live`.
- [compare_runtimes.py](compare_runtimes.py) — paired Engine-vs-Live report comparison and timing tables.
- [live_demo.py](live_demo.py) — full-duplex Live session with operator steering in LIBERO; can record continuous step-level GIF/MP4.
- [results/live-demo/demo.gif](results/live-demo/demo.gif) — continuous step-level LIBERO Live steering demo (inline preview).
- [results/live-demo/demo.mp4](results/live-demo/demo.mp4) — full-rate continuous LIBERO Live steering demo.
- [requirements-libero-pro.txt](requirements-libero-pro.txt) — installed LIBERO/LIBERO-PRO package environment.
- [metrics.py](metrics.py) — timing/aggregate metrics and Markdown rendering.
- [analyze.py](analyze.py) — refresh timings/metrics from existing run logs.
- [showcase.py](showcase.py) — metrics chart, demo GIF, storyboard rendering, and continuous step-level frame capture/encoding.
- [requirements-libero.txt](requirements-libero.txt) — tested simulation stack.
- [results/evaluation.md](results/evaluation.md) — 30-case LIBERO-Object evaluation and demo.
- [results/cross-benchmark/benchmark-summary.md](results/cross-benchmark/benchmark-summary.md)
  — cross-suite/LIBERO-PRO results table, coverage notes, and raw-report links.
- [results/live-vs-engine/comparison.md](results/live-vs-engine/comparison.md)
  — 30-case offline Engine-vs-Live success/timing comparison with raw reports.
- [results](results/) — reports, charts, continuous GIF/MP4, storyboard, cross-benchmark data, and earlier smoke artifact.
- `tests/test_bddl_goal.py` — offline unit tests for the goal reader.
- `tests/test_libero_metrics.py` — offline tests for timing/aggregate metrics.
- `tests/test_libero_compare.py` — offline tests for the runtime comparison helper.
- `tests/test_libero_analyze.py` — offline test for refreshing report timings.
- `tests/test_providers.py` — includes the DeepSeek provider tests and demo-planner matching tests.

To run the same smoke test without a model or API key, use the offline demo
planner against the simulator:

```bash
"$HOME/rua-bench/.venv-libero/bin/python" benchmarks/libero/run.py \
  --suite libero_object --tasks 0 --provider demo:auto \
  --no-run-log
```

## Citation

LIBERO: Bo Liu, Yifeng Zhu, Chongkai Gao, Yihao Feng, Qiang Liu, Yuke Zhu,
Peter Stone. *LIBERO: Benchmarking Knowledge Transfer for Lifelong Robot
Learning*, 2023. [GitHub](https://github.com/Lifelong-Robot-Learning/LIBERO) ·
[paper](https://arxiv.org/abs/2306.03310).

The benchmark integration in this directory was written for OpenSkyRUA; the
LIBERO codebase and assets remain under their own licenses and are not vendored
here.
