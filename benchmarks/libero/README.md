# RUA Lite × LIBERO benchmark validation

This directory is an **optional** benchmark integration for RUA Lite. It runs
real [LIBERO](https://github.com/Lifelong-Robot-Learning/LIBERO) manipulation
episodes with RUA Lite's normal observe → plan → safety-gate → act loop. LIBERO
is a widely used robot-learning benchmark and is also among the benchmarks
referenced by [OpenRUA](https://github.com/terminalworld/OpenRUA) in the RUA
context.

It is a **demo validation**, not a leaderboard submission:

- The model plans with RUA Lite's line command grammar.
- A high-level LIBERO adapter turns `move_to`, `gripper close` and
  `gripper open` into top-down gripper skills. It uses the simulator's object
  and zone positions from the observation as planning state.
- The task instruction, environment, fixed initial states, and success
  predicate are LIBERO's. No LIBERO demonstration dataset is downloaded or
  replayed.

The integration is kept outside the zero-dependency core and is not included
in the `rua-lite` wheel.

## Evaluation

The expanded 30-case validation and full analysis are in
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

### 3. Run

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

`run.py` adds `src/` to `sys.path` itself, so installing RUA Lite into the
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
- `--max-turns`, `--max-commands`, `--max-seconds`, `--max-tokens`,
  `--temperature`, `--vision`, and `--no-render` mirror the harness limits.
- `--no-run-log` disables RUA Lite run logs; timing metrics then have less
  detail. The reported runs used run logs.
- `--no-markdown-report` suppresses the Markdown sidecar.

The runner sets `dry_run=False` only because its robot is the LIBERO simulator;
the core `rualite run`/`rualite mcp` dry-run defaults are unchanged.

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

## How the adapter maps RUA Lite commands

| RUA Lite command | LIBERO skill |
|---|---|
| `observe` | Read current observation, render the agentview frame, report object/zone XY positions and success. |
| `move_to X Y` | Move the end effector on a fixed hover plane above `(X, Y)` with a closed-loop OSC position command. |
| `gripper close` | If the gripper is above an object, try up to four top-down grasp heights; close, lift, verify that the object rose, and report failure otherwise. |
| `gripper open` | Open the gripper, let the environment settle, and report the LIBERO success predicate. |
| `home` | Return to the initial hover pose. |
| `wait MS` | Step the simulator with zero actions. |
| `stop` | Send a zero action and return; the simulator is synchronous. |

The adapter declares only the capabilities it implements and uses RUA Lite's
deterministic safety gate (`max_step_m = 0.8 m`, workspace ±0.4 m in x/y,
`max_wait_ms = 2000`). It deliberately hides vertical grasp motion inside the
gripper skills, keeping the model's action vocabulary the same planar grammar
as the rest of RUA Lite. Coordinates in the observation are privileged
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
  unaccounted time. A provider request window is measured from request start to
  response end and can include inline command execution because RUA Lite runs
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

- **Sample scope.** The expanded result covers LIBERO-Object only, 3 of each
  task's 50 fixed initial states, and one run per case. This is a 30-case
  validation sample, not the full suite or a leaderboard submission.
- **Shared skill-layer failures.** The scripted control and DeepSeek both fail
  task 2 state 2 and task 4 states 1 and 2 (release at the basket center still
  leaves `check_success()` false). DeepSeek spends its remaining budget trying
  to recover, but the failures are shared with the control and point at the
  current top-down release skill rather than model planning or infrastructure.
- **Privileged state.** Object and zone positions come from LIBERO
  observations. This is not a vision-only agent, and the camera observation is
  not required to solve the tasks.
- **Simple goals only.** The task reader accepts a single `In`/`On`
  pick-and-place goal. Other LIBERO goal predicates (open drawer, turn on
  stove, multi-object goals, fixtures, etc.) are skipped as unsupported.
- **No dynamics or force control.** The top-down skill is a scripted,
  closed-loop end-effector controller; it does not expose rotation, side
  grasps, or general 3D planning to the model.
- **Stochastic model results.** DeepSeek's hosted model can change; budgets,
  prompt, and provider routing matter. One run per case is not enough to claim
  tight population-level estimates.
- **No demonstration data.** "Demo" here means selected LIBERO task scenarios,
  not the human demonstration trajectories. The runner does not download
  LIBERO datasets.
- **Not a leaderboard.** The result validates the harness, provider path, and
  model planning/feedback loop; it should not be compared to visuomotor policy
  leaderboard scores.

## Files and tests

- [adapter.py](adapter.py) — LIBERO adapter and deterministic top-down skills.
- [bddl_goal.py](bddl_goal.py) — minimal reader for single `In`/`On` goals.
- [run.py](run.py) — task/initial-state runner, provider wiring, reports, and setup.
- [metrics.py](metrics.py) — timing/aggregate metrics and Markdown rendering.
- [analyze.py](analyze.py) — refresh timings/metrics from existing run logs.
- [showcase.py](showcase.py) — metrics chart, demo GIF, and storyboard rendering.
- [requirements-libero.txt](requirements-libero.txt) — tested simulation stack.
- [results/evaluation.md](results/evaluation.md) — expanded evaluation and demo.
- [results](results/) — reports, charts, GIF, storyboard, and earlier smoke artifact.
- `tests/test_bddl_goal.py` — offline unit tests for the goal reader.
- `tests/test_libero_metrics.py` — offline tests for timing/aggregate metrics.
- `tests/test_libero_analyze.py` — offline test for refreshing report timings.
- `tests/test_providers.py` — includes the DeepSeek provider tests.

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

The benchmark integration in this directory was written for RUA Lite; the
LIBERO codebase and assets remain under their own licenses and are not vendored
here.
