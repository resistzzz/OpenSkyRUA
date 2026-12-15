# RUA Lite × LIBERO / LIBERO-PRO cross-benchmark results

This is the second benchmark expansion for RUA Lite: beyond the original
30-case LIBERO-Object evaluation, it covers the standard LIBERO-Spatial suite,
the LIBERO-Goal tasks the current single-place adapter can serve, and four
LIBERO-PRO Object perturbation suites. Everything was driven through the same
RUA Lite engine, line command grammar, safety gate, metrics, and provider
interface.

## Results

| Benchmark | Coverage | Cases | DeepSeek-V4.1-Flash | Scripted control | Case agreement |
|---|---|---:|---:|---:|---:|
| LIBERO-Object | 10/10 tasks; init states 0–2 | 30 | 27/30 (90.0%) | 27/30 (90.0%) | 30/30 |
| LIBERO-Spatial | 10/10 tasks; init states 0–2 | 30 | 23/30 (76.7%) | 25/30 (83.3%) | 26/30 |
| LIBERO-Goal (supported subset) | 2/10 tasks (6, 8); init states 0–2 | 6 | 6/6 (100.0%) | 6/6 (100.0%) | 6/6 |
| LIBERO-PRO Object-LAN | 10/10 tasks; init state 0 | 10 | 10/10 (100.0%) | 10/10 (100.0%) | 10/10 |
| LIBERO-PRO Object-Object | 10/10 tasks; init state 0 | 10 | 9/10 (90.0%) | 9/10 (90.0%) | 10/10 |
| LIBERO-PRO Object-Swap | 10/10 tasks; init state 0 | 10 | 10/10 (100.0%) | 10/10 (100.0%) | 10/10 |
| LIBERO-PRO Object-Task | 10/10 tasks; init state 0 | 10 | 9/10 (90.0%) | 9/10 (90.0%) | 10/10 |
| **Executed total\*** | 7 suite/variant rows | **106** | **94/106 (88.7%)** | **96/106 (90.6%)** | **102/106** |

\* The total is a descriptive sum over heterogeneous suites and perturbation
variants; tasks overlap between the base Object suite and its PRO variants. It
is not an official leaderboard aggregate.

"Case agreement" means both providers reached the same success/fail outcome for
the same `(task, initial state)` pair. Wilson 95% confidence intervals:

- DeepSeek / control: Object 74.4–96.5 / 74.4–96.5; Spatial 59.1–88.2 /
  66.4–92.7; Goal 61.0–100 / 61.0–100; Object-LAN 72.3–100 / 72.3–100;
  Object-Object 59.6–98.2 / 59.6–98.2; Object-Swap 72.3–100 / 72.3–100;
  Object-Task 59.6–98.2 / 59.6–98.2; executed total 81.3–93.4 / 83.5–94.8.

### Headline findings

- DeepSeek and the scripted control have the same success count on six of the
  seven rows. The exception is **LIBERO-Spatial: 23/30 (76.7%) vs 25/30
  (83.3%)**.
- All four disagreements in case outcome are in Spatial. DeepSeek solved task 7
  state 1 that the control missed; the control solved Spatial task 4 states 1
  and 2 and task 6 state 1 that DeepSeek missed. Both failed Spatial task 0
  state 1 and task 9 in all three initial states.
- The model matched the control on all four LIBERO-PRO Object perturbation rows
  and on LIBERO-Object. The PRO variants were mostly successful: language and
  position-swap perturbations were 10/10 for both providers; object-replacement
  and task-replacement each had one shared failure.
- DeepSeek used **1,827,808 tokens** across the 106 cases (mean 17,243 per
  case; about 19,445 per successful case). Its mean turns per case was 5.00,
  versus 2.24 for the control.
- **Five DeepSeek cases stopped at the 2,048-token output limit** and ended
  `no_action`: Object `(task 2, state 2)`, Object `(task 4, state 1)`, and
  Spatial `(task 4, state 1)`, `(task 9, state 0)`, `(task 9, state 1)`. All
  five were failures. The 2,048-token limit is therefore a practical constraint
  in this evaluation.
- Provider/network errors were zero for both providers. DeepSeek had **no
  infrastructure-error cases**; the control had two simulator `robot_error`
  cases (Spatial task 9 state 0 and Object-Task task 8). The control also
  declared `done` on six cases whose LIBERO predicate was false.
- End states: DeepSeek `done` 94, `max_turns` 5, `no_action` 5, `stuck` 2;
  control `done` 102, `robot_error` 2, `stuck` 2. DeepSeek's 94 successes were
  all `done`; every DeepSeek `no_action` was one of the five output-limit cases.
- Safety gate: **974 checks allowed (529 DeepSeek, 445 control), 0 denials**.
  The model's and control's `failed_actions` are adapter-skill failures (for
  example, a missed grasp), not safety-gate refusals.

## Protocol

- **Standard rows:** official LIBERO source checkout under WSL2 Ubuntu, Python
  3.10.22, MuJoCo 2.3.7, robosuite 1.4.0, headless OSMesa rendering. Initial
  states 0–2 for Object and Spatial; tasks 6 and 8 with initial states 0–2 for
  Goal.
- **LIBERO-PRO rows:** separate Python 3.10 environment with the installed
  [`libero-pro-benchmark`](https://pypi.org/project/libero-pro-benchmark/0.1.1/)
  package, version 0.1.1 (MuJoCo 2.3.7, robosuite 1.4.0, gymnasium 1.4.0).
  All ten tasks per suite, initial state 0.
- **Instructions:** BDDL `(:language ...)` text for every new row. This matters
  for the LIBERO-PRO language and task suites, whose benchmark metadata can
  retain the unperturbed sentence while the scene BDDL contains the perturbed
  one. The earlier 30-case Object report used the metadata instruction; the
  LIBERO-Object row here is a re-run with BDDL instructions and still scores
  27/30.
- **Model:** DeepSeek-V4.1-Flash via `deepseek:deepseek-flash`.
- **Control:** the offline `demo:auto` scripted planner, not an LLM, using the
  same adapter, observation, command grammar, and safety gate.
- **Limits per case:** `max_turns=8`, `max_commands=30`, `max_seconds=120`,
  `max_tokens=2048`, temperature 0.0, `env_seed=0`. Vision off. New rows used
  `--no-render` so image frames were not recorded.
- **Success:** LIBERO's official `env.check_success()` after the episode; one
  run per `(task, initial state)` pair.
- **Run conditions:** the DeepSeek batch and the scripted-control batch ran
  concurrently with separate run-log directories. Success/token counts are the
  comparison of interest; latency values in the raw reports are diagnostic and
  not a controlled wall-clock comparison.

### Coverage notes

- **LIBERO-Goal** is a supported subset, not a full Goal-suite score. Tasks 6
  (`put the cream cheese on the bowl`) and 8 (`put the bowl on the plate`) reduce
  to a single object-to-object place goal. The other Goal tasks require
  `Open`/`Turnon`, fixture/region targets, push actions, or other skills outside
  the current reader and adapter.
- **LIBERO-10 (Long)** is not included: its tasks are multi-goal or require
  fixture/region targets; the runner's single-goal reader accepts none of them.
- **LIBERO-90** was not evaluated in this pass.
- **LIBERO-PRO coverage** is the four Object perturbation variants only. The
  package also provides PRO variants for Spatial, Goal, and Long; those and
  additional initial states were not run here. PRO rows therefore have 10 cases
  each and relatively wide confidence intervals.

## Failure detail

- **LIBERO-Object:** the same three shared failures as the earlier report:
  task 2 state 2, task 4 state 1, and task 4 state 2. Both providers failed all
  three; DeepSeek tried recovery and ended with two `no_action` and one
  `max_turns` budget status.
- **LIBERO-Spatial:** DeepSeek failed task 0 state 1, tasks 4 state 1 and 2,
  task 6 state 1, and task 9 states 0–2. Task 9 — picking a bowl from the wooden
  cabinet — failed for both providers in all three states. The model's 2,048
  token limit accounted for three of its Spatial failures.
- **LIBERO-Goal subset:** 6/6 success for both providers on the two supported
  tasks.
- **LIBERO-PRO Object-Object:** task 0 (larger alphabet soup / red basket)
  failed for both providers; all other tasks succeeded.
- **LIBERO-PRO Object-Task:** task 8 (salad-dressing task after the task swap)
  failed for both providers; all other tasks succeeded.
- The remaining failures are attributed to the current high-level skill layer
  (grasp/release and reach for some placements), not to provider transport or
  the safety gate.

## Raw reports

- LIBERO-Object: [DeepSeek](object-30cases-deepseek.json) ·
  [control](object-30cases-control.json)
- LIBERO-Spatial: [DeepSeek](spatial-30cases-deepseek.json) ·
  [control](spatial-30cases-control.json)
- LIBERO-Goal subset: [DeepSeek](goal-6cases-deepseek.json) ·
  [control](goal-6cases-control.json)
- LIBERO-PRO Object-LAN: [DeepSeek](object-lan-10cases-deepseek.json) ·
  [control](object-lan-10cases-control.json)
- LIBERO-PRO Object-Object: [DeepSeek](object-object-10cases-deepseek.json) ·
  [control](object-object-10cases-control.json)
- LIBERO-PRO Object-Swap: [DeepSeek](object-swap-10cases-deepseek.json) ·
  [control](object-swap-10cases-control.json)
- LIBERO-PRO Object-Task: [DeepSeek](object-task-10cases-deepseek.json) ·
  [control](object-task-10cases-control.json)

Machine-readable summary:
[benchmark-summary.json](benchmark-summary.json). Each raw JSON report has a
matching `.md` sidecar. The earlier Object-only timing/demo analysis is in
[evaluation.md](../evaluation.md); its metrics were collected with the earlier
metadata-instruction/no-render-off protocol, so its token and timing figures are
not directly interchangeable with this run.

## Reproduce

Use the setup in [the benchmark README](../../README.md). Representative
commands:

```bash
# Standard suite, source checkout
python benchmarks/libero/run.py \
  --suite libero_spatial --tasks all --init-state 0-2 \
  --instruction-source bddl \
  --provider deepseek:deepseek-flash \
  --report benchmarks/libero/results/cross-benchmark/spatial-30cases-deepseek.json

# LIBERO-PRO variant, installed-package mode
env MUJOCO_GL=osmesa "$HOME/rua-bench/.venv-libero-pro/bin/python" benchmarks/libero/run.py \
  --libero-mode package \
  --suite libero_object_lan --tasks all --init-state 0 \
  --instruction-source bddl \
  --provider deepseek:deepseek-flash \
  --report benchmarks/libero/results/cross-benchmark/object-lan-10cases-deepseek.json

# Scripted control: replace the provider and output name
#   --provider demo:auto
```

The full matrix also used `--max-turns 8 --max-commands 30 --max-seconds 120
--max-tokens 2048 --temperature 0.0 --env-seed 0 --no-render`. The per-row
commands differ only in suite, task IDs/initial states, report path, and (for
standard rows) `--libero-mode source` / the LIBERO source environment.

## Limits

- This is an extended validation sample, not a complete benchmark submission:
  LIBERO-Spatial uses three of 50 initial states, LIBERO-Goal is a 2/10 subset,
  and LIBERO-PRO uses only the four Object perturbations at state 0.
- Object, zone, and fixture positions are privileged simulator state; this is
  not a vision-only agent. Camera input was off.
- The scripted control is a useful same-skill reference, but it is not an
  independent state-of-the-art planner and it has its own mapping/parsing
  limits.
- One run per case; DeepSeek is a hosted model and can change. The 95% intervals
  reflect case sampling, not variation in the hosted model.
- The high-level adapter cannot open drawers, turn on stoves, push plates, or
  manipulate fixture target zones. The Goal and Long coverage numbers should be
  read with that constraint in mind.
- The new runs executed DeepSeek and control concurrently. Timing reports from
  those runs should not be used for comparative latency claims.
