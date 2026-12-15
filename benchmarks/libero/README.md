# RUA Lite × LIBERO demo validation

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

## Reported run

**Provider:** DeepSeek-V4.1-Flash (DeepSeek API model id `deepseek-flash`)
**Provider string:** `deepseek:deepseek-flash` (the display name
`deepseek:DeepSeek-V4.1-Flash` is normalised to the same API id)
**Suite:** `libero_object` · **Initial state:** index 0 of each task ·
**Env seed:** 0 · **Vision:** off · **Temperature:** 0.0

A direct provider spot check with one rendered LIBERO frame and
DeepSeek-V4.1-Flash accepted image input and answered a visible-text question
correctly (`"Milk"` on the red carton; see
[the check artifact](results/deepseek-v4.1-flash-image-spot-check.json)). The
benchmark run above did not enable `--vision`; the model planned from the text
observation. The image frames were still rendered and recorded locally.

| Task | Instruction | Success | Turns | Engine commands | Env steps | Total tokens |
|---:|---|:---:|---:|---:|---:|---:|
| 0 | pick up the alphabet soup and place it in the basket | yes | 5 | 4 | 125 | 17,466 |
| 1 | pick up the cream cheese and place it in the basket | yes | 5 | 5 | 129 | 17,629 |
| 5 | pick up the tomato sauce and place it in the basket | yes | 5 | 4 | 124 | 17,493 |
| 6 | pick up the butter and place it in the basket | yes | 5 | 4 | 132 | 17,455 |
| 8 | pick up the chocolate pudding and place it in the basket | yes | 5 | 4 | 128 | 17,657 |
| 9 | pick up the orange juice and place it in the basket | yes | 4 | 4 | 191 | 12,754 |

**Result:** 6/6 tasks achieved LIBERO's `env.check_success()`. The complete
report, including per-task provider usage, engine status, run metadata, compact
actuator-command traces, and final observations, is at
[results/libero_object-0-1-5-6-8-9-deepseek-v4.1-flash.json](results/libero_object-0-1-5-6-8-9-deepseek-v4.1-flash.json).
Total model usage across the six tasks was 100,454 tokens; total wall time for
the run invocation was 45.48 s including simulator setup.

![LIBERO-Object task 0 before and after: the alphabet soup is in the basket](results/alphabet_soup_before_after.png)

These six tasks were selected for this demo because they are within the reach
of the current top-down grasp skill. LIBERO-Object tasks 2, 3, 4 and 7 (salad
dressing, BBQ sauce, ketchup and milk) did not succeed in the authoring sweep
with the same skill layer; they are not included in the reported run. See
[Limitations](#limitations).

## Environment setup

The reported run used WSL2 Ubuntu 26.04, Python 3.10.22, and CPU MuJoCo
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
  --tasks 0,1,5,6,8,9 \
  --provider deepseek:deepseek-flash \
  --report benchmarks/libero/results/my-run.json
```

`--vision` is opt-in (the reported run left it off).

`run.py` adds `src/` to `sys.path` itself, so installing RUA Lite into the
LIBERO environment is optional. It creates its own LIBERO config under
`~/.rua-lite/libero-config/` and does not depend on `~/.libero/config.yaml`.
Rendering defaults to OSMesa; use `--mujoco-gl egl` on a Linux host where EGL
works. Run logs are written under `benchmarks/libero/runs/` unless
`--no-run-log` is passed.

Useful flags:

- `--list-tasks --suite libero_object` prints task ids and languages.
- `--tasks all` selects the whole suite.
- `--init-state N` picks a different fixed initial state from the task's
  `.pruned_init` file.
- `--max-turns`, `--max-commands`, `--max-seconds`, `--max-tokens`,
  `--temperature`, `--vision`, and `--no-render` mirror the harness limits.
- `--no-run-log` disables RUA Lite run logs. This report run did not use it.

The runner sets `dry_run=False` only because its robot is the LIBERO simulator;
the core `rualite run`/`rualite mcp` dry-run defaults are unchanged.

## Using another model

The benchmark runner only uses the public provider interface; no benchmark
code is DeepSeek-specific. Examples:

```bash
# OpenAI (or any OpenAI-compatible endpoint)
python benchmarks/libero/run.py --suite libero_object --tasks 0 \
  --provider openai:YOUR_MODEL

# Anthropic
python benchmarks/libero/run.py --suite libero_object --tasks 0 \
  --provider anthropic:YOUR_MODEL

# A local OpenAI-compatible server
python benchmarks/libero/run.py --suite libero_object --tasks 0 \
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

## Limitations

- **Selected demos only.** The reported six tasks were chosen for a demo that
  the current top-down skill can complete. This is not a result for the full
  LIBERO-Object suite or for LIBERO-Spatial/Goal/100. The four tasks named
  above require a different grasp strategy (or a stronger low-level policy)
  and failed in authoring tests.
- **Privileged state.** Object and zone positions come from LIBERO
  observations. This is not a vision-only agent, and the camera observation is
  not required to solve the tasks.
- **Simple goals only.** The task reader accepts a single `In`/`On`
  pick-and-place goal. Other LIBERO goal predicates (open drawer, turn on
  stove, multi-object goals, fixtures, etc.) are skipped as unsupported.
- **No dynamics or force control.** The top-down skill is a scripted,
  closed-loop end-effector controller; it does not expose rotation, side
  grasps, or general 3D planning to the model.
- **Stochastic model results.** One initial state, one environment seed, and
  one run per task were used. DeepSeek's hosted model can change; repeat runs
  are not guaranteed to reproduce the exact table.
- **No demonstration data.** "Demo" here means selected LIBERO task scenarios,
  not the human demonstration trajectories. The runner does not download
  LIBERO datasets.
- **Not a leaderboard.** The result validates the harness, provider path, and
  model planning/feedback loop; it should not be compared to visuomotor policy
  leaderboard scores.

## Files and tests

- [adapter.py](adapter.py) — LIBERO adapter and deterministic top-down skills.
- [bddl_goal.py](bddl_goal.py) — minimal reader for single `In`/`On` goals.
- [run.py](run.py) — suite/task runner, provider wiring, reports, and setup.
- [requirements-libero.txt](requirements-libero.txt) — tested simulation stack.
- [results](results/) — the DeepSeek report and before/after montage.
- `tests/test_bddl_goal.py` — offline unit tests for the goal reader.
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
