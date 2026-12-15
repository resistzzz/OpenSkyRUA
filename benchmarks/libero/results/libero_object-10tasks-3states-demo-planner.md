# RUA Lite × LIBERO evaluation

- Generated: 2026-12-15T18:04:06+00:00
- Suite(s): libero_object
- Provider: demo:auto
- Cases: 30 (10 tasks × 3 initial states: [0, 1, 2])
- Initial states: [0, 1, 2]
- Runner wall time: 144.55 s
- Engine budgets: max_turns=8, max_commands=30, max_seconds=120.0, max_tokens=2048

## Headline

- **LIBERO task success: 27/30 (90.0%)**, 95% Wilson CI [74.4%, 96.5%].
- Engine ended with `done`: 30/30 (100.0%).
- Infrastructure-error cases: 0; budget-exhausted cases: 0; task failures after `done`: 3.
- Safety gate denied commands: 0; adapter failed actions: 0.
- Wall split: provider-only wait 1.0%, provider/harness overlap 87.4%, harness-only 8.8%, unaccounted 2.8%.

## Per-task success

| Task | Instruction | Success | Statuses | Mean turns | Mean commands | Mean tokens | Mean engine s |
|---:|---|---:|---|---:|---:|---:|---:|
| 0 | pick up the alphabet soup and place it in the basket | 3/3 | done 3 | 2.00 | 4.00 | - | 1.25 |
| 1 | pick up the cream cheese and place it in the basket | 3/3 | done 3 | 2.00 | 4.00 | - | 1.43 |
| 2 | pick up the salad dressing and place it in the basket | 2/3 | done 3 | 2.00 | 4.00 | - | 1.94 |
| 3 | pick up the bbq sauce and place it in the basket | 3/3 | done 3 | 2.00 | 4.00 | - | 1.70 |
| 4 | pick up the ketchup and place it in the basket | 1/3 | done 3 | 2.00 | 4.00 | - | 1.97 |
| 5 | pick up the tomato sauce and place it in the basket | 3/3 | done 3 | 2.00 | 4.00 | - | 1.23 |
| 6 | pick up the butter and place it in the basket | 3/3 | done 3 | 2.00 | 4.00 | - | 1.23 |
| 7 | pick up the milk and place it in the basket | 3/3 | done 3 | 2.00 | 4.00 | - | 1.81 |
| 8 | pick up the chocolate pudding and place it in the basket | 3/3 | done 3 | 2.00 | 4.00 | - | 1.19 |
| 9 | pick up the orange juice and place it in the basket | 3/3 | done 3 | 2.00 | 4.00 | - | 1.66 |

## Success by initial state

| Init state | Success | Cases | Statuses |
|---:|---:|---:|---|
| 0 | 10/10 | 10 | done 10 |
| 1 | 9/10 | 10 | done 10 |
| 2 | 8/10 | 10 | done 10 |

## Efficiency

- Input tokens: 0; output tokens: 0; total tokens: 0.
- Tokens per successful case: 0; mean tokens per case: -.
- **Turns per case**: n=30, mean=2.000, median=2.000, p90=2.000, p95=2.000, max=2.000
- **Engine commands per case**: n=30, mean=4.000, median=4.000, p90=4.000, p95=4.000, max=4.000
- **Simulator env steps per case**: n=30, mean=164.300, median=180.000, p90=199.900, p95=211.850, max=215.000
- **Total tokens per case**: no data

## Timing and concurrency

Engine time excludes simulator setup. RUA Lite executes each complete command line while the model is still streaming, so a provider request window can contain adapter, observation, and gate work. The four wall buckets below are exclusive and sum to engine time; provider-window coverage and harness-activity coverage can overlap.

- Engine time total: 46.260 s (mean 1.542 s/case).
- Simulator setup time total: 96.082 s (mean 3.203 s/case).
- Provider request windows (union): 40.879 s (88.4% of engine time). Sum of per-request durations: 41.025 s.
- Wall buckets: provider-only wait 0.447 s (1.0%); provider/harness overlap 40.432 s (87.4%); harness-only 4.096 s (8.8%); unaccounted 1.285 s (2.8%).
- Harness activity (union of adapter action, observation, and safety-gate intervals): 44.528 s (96.2% of engine time).
- Adapter action work: 40.573 s; action-active union: 40.431 s; action time overlapping provider windows: 40.431 s (100.0% of action-active time).
- Observation/render work: 4.531 s; active union: 4.096 s; overlap with provider windows: 0.000 s (0.0% of observation-active time).
- Safety gate work: 0.000 s over 120 checks.

- **Provider request duration (ms)**: n=60, mean=683.739, median=619.410, p90=1223.947, p95=1276.170, max=1437.200
- **First-token latency (ms)**: n=60, mean=0.175, median=0.150, p90=0.213, p95=0.329, max=0.620
- **Adapter action latency (ms)**: n=120, mean=338.109, median=235.400, p90=1026.371, p95=1067.516, max=1279.540
- **Observation capture latency (ms)**: n=90, mean=50.341, median=47.250, p90=60.851, p95=62.687, max=65.400
- **Safety-gate latency (ms)**: n=120, mean=0.009, median=0.009, p90=0.013, p95=0.014, max=0.035

## Reliability and safety

- Engine status counts: {'done': 30}.
- Model requests/responses: 60/60; observations: 90 (explicit observe commands: 0).
- Gate checks: 120; verdicts: {'allow': 120}; denied: 0.
- Adapter failed actions: 0; engine action errors: 0; model response errors: 0.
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
