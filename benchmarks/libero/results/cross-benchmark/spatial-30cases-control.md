# RUA Lite × LIBERO evaluation

- Generated: 2026-12-15T20:10:30+00:00
- Suite(s): libero_spatial
- Provider: demo:auto
- Cases: 30 (10 tasks × 3 initial states: [0, 1, 2])
- Initial states: [0, 1, 2]
- Runner wall time: 527.68 s
- Engine budgets: max_turns=8, max_commands=30, max_seconds=120.0, max_tokens=2048

## Headline

- **LIBERO task success: 25/30 (83.3%)**, 95% Wilson CI [66.4%, 92.7%].
- Engine ended with `done`: 27/30 (90.0%).
- Infrastructure-error cases: 1; budget-exhausted cases: 2; task failures after `done`: 2.
- Safety gate denied commands: 0; adapter failed actions: 19.
- Wall split: provider-only wait 0.1%, provider/harness overlap 99.7%, harness-only 0.0%, unaccounted 0.2%.

## Per-task success

| Task | Instruction | Success | Statuses | Mean turns | Mean commands | Mean tokens | Mean engine s |
|---:|---|---:|---|---:|---:|---:|---:|
| 0 | Pick the akita black bowl between the plate and the ramekin and place it on the plate | 2/3 | done 3 | 2.00 | 4.00 | - | 2.51 |
| 1 | Pick the akita black bowl next to the ramekin and place it on the plate | 3/3 | done 3 | 2.00 | 4.00 | - | 2.62 |
| 2 | Pick the akita black bowl from table center and place it on the plate | 3/3 | done 3 | 2.00 | 4.00 | - | 2.45 |
| 3 | Pick the akita black bowl on the cookies box and place it on the plate | 3/3 | done 3 | 4.00 | 7.00 | - | 17.82 |
| 4 | Pick the akita black bowl in the top layer of the wooden cabinet and place it on the plate | 3/3 | done 3 | 3.33 | 5.00 | - | 20.19 |
| 5 | Pick the akita black bowl on the ramekin and place it on the plate | 3/3 | done 3 | 4.00 | 6.33 | - | 18.69 |
| 6 | Pick the akita black bowl next to the cookies box and place it on the plate | 3/3 | done 3 | 2.67 | 4.00 | - | 4.80 |
| 7 | Pick the akita black bowl on the stove and place it on the plate | 2/3 | done 3 | 2.00 | 4.00 | - | 2.91 |
| 8 | Pick the akita black bowl next to the plate and place it on the plate | 3/3 | done 3 | 2.33 | 4.00 | - | 3.09 |
| 9 | Pick the akita black bowl on the wooden cabinet and place it on the plate | 0/3 | robot_error 1, stuck 2 | 3.33 | 4.00 | - | 59.44 |

## Success by initial state

| Init state | Success | Cases | Statuses |
|---:|---:|---:|---|
| 0 | 9/10 | 10 | done 9, robot_error 1 |
| 1 | 7/10 | 10 | done 9, stuck 1 |
| 2 | 9/10 | 10 | done 9, stuck 1 |

## Efficiency

- Input tokens: 0; output tokens: 0; total tokens: 0.
- Tokens per successful case: 0; mean tokens per case: -.
- **Turns per case**: n=30, mean=2.767, median=2.000, p90=4.000, p95=4.000, max=5.000
- **Engine commands per case**: n=30, mean=4.633, median=4.000, p90=7.000, p95=7.000, max=7.000
- **Simulator env steps per case**: n=30, mean=1028.667, median=277.500, p90=2972.800, p95=3836.100, max=5999.000
- **Total tokens per case**: no data

## Timing and concurrency

Engine time excludes simulator setup. RUA Lite executes each complete command line while the model is still streaming, so a provider request window can contain adapter, observation, and gate work. The four wall buckets below are exclusive and sum to engine time; provider-window coverage and harness-activity coverage can overlap.

- Engine time total: 403.552 s (mean 13.452 s/case).
- Simulator setup time total: 121.778 s (mean 4.059 s/case).
- Provider request windows (union): 402.872 s (99.8% of engine time). Sum of per-request durations: 403.161 s.
- Wall buckets: provider-only wait 0.383 s (0.1%); provider/harness overlap 402.490 s (99.7%); harness-only 0.021 s (0.0%); unaccounted 0.659 s (0.2%).
- Harness activity (union of adapter action, observation, and safety-gate intervals): 402.510 s (99.7% of engine time).
- Adapter action work: 402.717 s; action-active union: 402.488 s; action time overlapping provider windows: 402.488 s (100.0% of action-active time).
- Observation/render work: 0.027 s; active union: 0.021 s; overlap with provider windows: 0.000 s (0.0% of observation-active time).
- Safety gate work: 0.001 s over 140 checks.

- **Provider request duration (ms)**: n=83, mean=4857.372, median=1861.340, p90=15336.632, p95=16821.502, max=47818.890
- **First-token latency (ms)**: n=83, mean=0.193, median=0.180, p90=0.210, p95=0.210, max=1.130
- **Adapter action latency (ms)**: n=140, mean=2876.547, median=326.735, p90=4118.726, p95=15719.818, max=47817.310
- **Observation capture latency (ms)**: n=112, mean=0.246, median=0.240, p90=0.359, p95=0.395, max=0.500
- **Safety-gate latency (ms)**: n=140, mean=0.010, median=0.009, p90=0.014, p95=0.015, max=0.037

## Reliability and safety

- Engine status counts: {'done': 27, 'robot_error': 1, 'stuck': 2}.
- Model requests/responses: 83/83; observations: 112 (explicit observe commands: 0).
- Gate checks: 140; verdicts: {'allow': 140}; denied: 0.
- Adapter failed actions: 19; engine action errors: 19; model response errors: 0.
- Output-token-limit responses: 0 across 0 case(s); finish reasons: {}.

## Metric definitions

- **Task success**: LIBERO's official `env.check_success()` after the model-driven episode; one run per case (pass@1).
- **Engine `done`**: the model called `done` and the engine ended normally; a task failure can still end with `done`.
- **Engine time**: wall time reported by the RUA Lite engine for the case, excluding LIBERO setup.
- **Provider request window**: wall interval from model request start to response end. Because complete command lines execute inline while the response streams, this window can include adapter, observation, and gate work; its duration is not a pure network-generation measurement.
- **Provider-only wait**: engine-wall time covered by a provider request window and by no harness activity.
- **Provider/harness overlap**: engine-wall time covered by both a provider request window and harness activity.
- **Harness-only**: action, observation, or gate work outside provider request windows.
- **Harness activity union**: wall-clock union of adapter action, observation, and safety-gate intervals; it can overlap provider windows.
- **Wall buckets**: provider-only, overlap, harness-only, and unaccounted time are exclusive and partition engine time.
- **Adapter action work**: sum of action-call durations (grasp/place skills and simulator steps); not additive with provider-window time.
- **Observation/render work**: sum of observation capture times, including agentview rendering.
- **Safety gate**: deterministic command checks recorded as verdict events.
- **Unaccounted**: engine time outside the union of provider request windows and harness activity; includes event logging and loop overhead.
- **Output-token-limit**: count of provider responses whose finish reason is `length`; distinct from a task failure.
- **95% CI**: Wilson score interval over the case-level success count.
- **Wall-clock union**: intervals are merged before summing, so overlapping provider/tool work is not double-counted.
