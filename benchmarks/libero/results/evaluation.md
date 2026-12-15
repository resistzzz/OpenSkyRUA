# RUA Lite × LIBERO: 30-case evaluation

This report measures RUA Lite on the LIBERO-Object manipulation suite with
DeepSeek-V4.1-Flash and compares it with RUA Lite's offline scripted planner
(`demo:auto`) as a control. The scripted planner uses the same task sentences,
observations, command grammar, safety gate, and high-level pick/place skills,
but no language model and no network.

> **Later expansion:** [the cross-benchmark summary](cross-benchmark/benchmark-summary.md)
> re-runs this Object suite with BDDL-native instructions and the updated skill
> layer, alongside LIBERO-Spatial, a supported LIBERO-Goal subset, and four
> LIBERO-PRO Object perturbation suites. This file remains the detailed
> timing/wall-accounting and demo analysis of the earlier Object run.

## Protocol

- **Suite:** `libero_object`, all 10 tasks.
- **Cases:** 10 tasks × fixed initial states `[0, 1, 2]` = **30 cases**.
- **Providers:** 30 cases each for `deepseek:deepseek-flash` and `demo:auto`;
  **60 simulated episodes** total.
- **Model:** DeepSeek-V4.1-Flash (DeepSeek API model id `deepseek-flash`).
- **Environment:** LIBERO master, `robosuite==1.4.0`, `mujoco==2.3.7`, Python 3.10.22,
  headless OSMesa rendering, WSL2 Ubuntu.
- **Limits per case:** `max_turns=8`, `max_commands=30`, `max_seconds=120`,
  `max_tokens=2048`, `temperature=0.0`, `env_seed=0`; `--vision` was off.
- **Success:** LIBERO's official `env.check_success()` after the episode.
- **Environment reset:** each case starts from the task's fixed initial state.

Task sentences and initial states are LIBERO's. The adapter's high-level skills
control the simulator; object and zone coordinates come from LIBERO observation
keys. No LIBERO demonstration dataset is downloaded or replayed. The timing/
metric definitions are in the auto-generated report and in
[the benchmark README](../README.md#metrics).

## Headline results

| Metric | DeepSeek-V4.1-Flash | Scripted control |
|---|---:|---:|
| Task success | **27/30 (90.0%)** | **27/30 (90.0%)** |
| 95% Wilson CI | 74.4%–96.5% | 74.4%–96.5% |
| Engine ended with `done` | 27/30 | 30/30 |
| Infrastructure/provider/robot errors | 0 | 0 |
| Safety-gate denied commands | 0 | 0 |
| Safety-gate checks | 150 (all allowed) | 120 (all allowed) |
| Adapter failed actions | 4 | 0 |
| Tokens (input / output / total) | 563,299 / 10,791 / 574,090 | 0 |
| Mean tokens per case | 19,136 | 0 |
| Mean tokens per successful case | 21,263 | 0 |
| Mean turns per case | 5.27 | 2.00 |
| Mean engine commands per case | 5.00 | 4.00 |
| Mean simulator environment steps per case | 224.3 | 164.3 |
| Mean engine time per case | 6.515 s | 1.542 s |
| Mean simulator setup time per case | 3.253 s | 3.203 s |
| Total runner wall time | 295.2 s | 144.6 s |

Case-by-case outcomes agree between the providers on **30/30 cases**: the model
and the scripted control succeed and fail on the same cases. Within the reach
of this skill layer, DeepSeek's planning loses no case relative to the control.
The three failures are shared by both providers and are discussed below.

![Evaluation overview: task success, wall-clock split, case outcomes, and cost scatter](evaluation-overview.png)

### Success by task

| Task | Instruction | State 0 | State 1 | State 2 | Total |
|---:|---|:---:|:---:|:---:|---:|
| 0 | alphabet soup | ✓ | ✓ | ✓ | 3/3 |
| 1 | cream cheese | ✓ | ✓ | ✓ | 3/3 |
| 2 | salad dressing | ✓ | ✓ | ✗ | 2/3 |
| 3 | BBQ sauce | ✓ | ✓ | ✓ | 3/3 |
| 4 | ketchup | ✓ | ✗ | ✗ | 1/3 |
| 5 | tomato sauce | ✓ | ✓ | ✓ | 3/3 |
| 6 | butter | ✓ | ✓ | ✓ | 3/3 |
| 7 | milk | ✓ | ✓ | ✓ | 3/3 |
| 8 | chocolate pudding | ✓ | ✓ | ✓ | 3/3 |
| 9 | orange juice | ✓ | ✓ | ✓ | 3/3 |

By initial state, success is 10/10 (state 0), 9/10 (state 1), and 8/10
(state 2). This is one run per case, so the initial-state ordering is not a
controlled difficulty ranking.

## What went wrong in the three failures

- **Task 2, state 2** (salad dressing): released at the basket center;
  `check_success()` stayed false; recovery attempts and a failed re-grasp led to
  `max_turns`.
- **Task 4, state 1** (ketchup): released at the basket center;
  `check_success()` stayed false; recovery attempts reached `no_action`, with
  one provider response hitting the 2,048-token output limit.
- **Task 4, state 2** (ketchup): released at the basket center;
  `check_success()` stayed false; repeated re-grasp attempts failed and the
  episode reached `max_turns`.

The scripted control performs the minimal correct pick/place sequence, releases
at the basket center, and also obtains `task_success=false` on each of these
three state pairs. In these three cases, DeepSeek's extra turns were recovery
attempts after the shared failures, not cases it could have solved with better
initial planning. The 4 adapter "failed actions" are those re-grasp attempts.
No provider, network, or engine infrastructure failure occurred.

This points to the **skill/physics layer** (release height and landing behavior
for these object/basket placements) rather than to the harness's safety gate or
the model's high-level plan. A stronger release/placement skill is the next
improvement target.

## Harness reliability and timing

- The harness processed all 60 episodes with 0 infrastructure errors: 0
  provider errors, 0 robot/engine errors, and 0 safety-gate denials. The
  scripted control ended `done` on 30/30; DeepSeek ended `done` on 27/30 and
  spent the remaining budget on the three shared skill failures.
- Safety gate: 270/270 command checks allowed (150 for DeepSeek, 120 for the
  control); mean check latency was about 0.01 ms. The gate's deterministic
  checks added negligible wall time.
- Observations: 326 for DeepSeek (136 explicit `observe` commands) and 90 for
  the scripted control. DeepSeek's extra observations are part of its
  information-gathering behavior.
- Engine-wall timing, using run-event intervals (see the metric definitions):
  - DeepSeek: engine 195.461 s. **Provider request windows cover 94.9%** of
    engine time; the exclusive wall buckets are **provider-only wait 63.6%**,
    **provider/harness overlap 31.4%**, **harness-only 4.4%**, and
    **unaccounted 0.7%**.
  - Control: engine 46.260 s. Provider-only wait 1.0%, overlap 87.4%,
    harness-only 8.8%, unaccounted 2.8%.
- Provider request windows include inline command execution because RUA Lite
  executes complete lines while the response is still streaming. They are not
  pure network-generation times; the control's provider windows are mostly
  inline harness work. Adapter action work (55.026 s for DeepSeek, 40.573 s for
  the control) occurred inside those windows in this run, so it is reported
  with an overlap/union breakdown instead of as a simple share.
- Mean provider request window duration: 1,174 ms (median 916 ms, p90 1,695 ms,
  p95 2,117 ms; 158 requests). Mean first-token latency: 710 ms.
- Mean adapter action latency: 367 ms (p90 1,031 ms; 150 actions). Mean
  observation capture latency: 46 ms. Mean safety-gate latency: 0.012 ms.
- Simulator setup cost is separate from harness time: about 3.2 s per case in
  both runs, totaling ~97 s over 30 cases.

### Interpretation

The harness ran reliably and the model matched the scripted control's task
success exactly. The model's cost is dominated by generation/waiting: engine
time rose from 1.542 s to 6.515 s per case, and 574k tokens were consumed,
while the control used no model calls. All three task failures are shared with
the control and belong to the skill-release limitation, not to engine errors or
safety-gate refusals.

## Demo

Task 0, initial state 0: DeepSeek plans and executes the pick-and-place below.
The GIF shows the six distinct observation frames in order.

![Animated LIBERO demo: alphabet soup is moved into the basket](demo.gif)

Storyboard with commands:

![Storyboard of the LIBERO demo](demo-storyboard.png)

Actuator commands for the selected case (the model also emitted `observe` lines
between some actions):

```text
move_to -0.1197 -0.2399
gripper close
move_to -0.05 0
move_to 0.0148 0.2521
gripper open
done
```

The GIF and storyboard are generated from the actual run frames by
[showcase.py](../showcase.py); they are not re-rendered separately.

## Artifacts

- [DeepSeek report JSON](libero_object-10tasks-3states-deepseek-v4.1-flash.json)
  and [auto-generated metrics Markdown](libero_object-10tasks-3states-deepseek-v4.1-flash.md).
- [Scripted control report JSON](libero_object-10tasks-3states-demo-planner.json)
  and [auto-generated metrics Markdown](libero_object-10tasks-3states-demo-planner.md).
- [Metrics overview image](evaluation-overview.png), [demo animation](demo.gif),
  and [storyboard](demo-storyboard.png).
- Earlier 6-case smoke validation:
  [report](libero_object-0-1-5-6-8-9-deepseek-v4.1-flash.json).

## Reproduce

Use the environment described in [the benchmark README](../README.md). From the
repository root with the LIBERO virtualenv active:

```bash
export LIBERO_ROOT="$HOME/rua-bench/LIBERO"
export DEEPSEEK_API_KEY=...        # never commit this value

# 30-case model evaluation
python benchmarks/libero/run.py \
  --suite libero_object --tasks all --init-state 0-2 \
  --provider deepseek:deepseek-flash \
  --report benchmarks/libero/results/libero_object-10tasks-3states-deepseek-v4.1-flash.json

# Matching scripted control
python benchmarks/libero/run.py \
  --suite libero_object --tasks all --init-state 0-2 \
  --provider demo:auto \
  --report benchmarks/libero/results/libero_object-10tasks-3states-demo-planner.json

# Charts and demo assets
python benchmarks/libero/showcase.py \
  --report benchmarks/libero/results/libero_object-10tasks-3states-deepseek-v4.1-flash.json \
  --baseline-report benchmarks/libero/results/libero_object-10tasks-3states-demo-planner.json \
  --task-id 0 --init-state 0 --output-dir benchmarks/libero/results
```

`--provider` accepts every RUA Lite provider (`openai:MODEL`,
`anthropic:MODEL`, `gemini:MODEL`, OpenAI-compatible endpoints, etc.). The
runner's `--init-state` accepts one index, a comma list, or a range; `--report`
also writes a Markdown metrics sidecar. `benchmarks/libero/analyze.py` can
refresh timings and the Markdown sidecar from existing run logs.

## Limits of this evidence

- Only LIBERO-Object, three of each task's 50 fixed initial states, and one run
  per case were evaluated. This is a 30-case validation sample, not a
  leaderboard submission or a statistically exhaustive benchmark.
- The model planning uses privileged simulator coordinates and the adapter
  hides vertical grasp/release motion in the `gripper` skills. The scripted
  control also reveals a 27/30 skill-layer ceiling for these cases.
- Three cases remain unsolved by the current top-down release skill. The model
  had no vision enabled; a one-frame image-input spot check was done separately.
- Provider request duration includes inline command execution by design. Use
  the exclusive wall buckets for timing interpretation; do not add request
  duration directly to action time.
- DeepSeek is a hosted service and can change. Results are for the model id
  `deepseek-flash` at the evaluation time, budget, and prompt shown in the
  reports.
