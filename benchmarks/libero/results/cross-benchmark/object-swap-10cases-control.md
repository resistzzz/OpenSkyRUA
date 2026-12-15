# RUA Lite × LIBERO evaluation

- Generated: 2026-12-15T20:13:42+00:00
- Suite(s): libero_object_swap
- Provider: demo:auto
- Cases: 10 (10 tasks × 1 initial states: [0])
- Initial states: [0]
- Runner wall time: 59.25 s
- Engine budgets: max_turns=8, max_commands=30, max_seconds=120.0, max_tokens=2048

## Headline

- **LIBERO task success: 10/10 (100.0%)**, 95% Wilson CI [72.2%, 100.0%].
- Engine ended with `done`: 10/10 (100.0%).
- Infrastructure-error cases: 0; budget-exhausted cases: 0; task failures after `done`: 0.
- Safety gate denied commands: 0; adapter failed actions: 1.
- Wall split: provider-only wait 0.4%, provider/harness overlap 99.0%, harness-only 0.0%, unaccounted 0.6%.

## Per-task success

| Task | Instruction | Success | Statuses | Mean turns | Mean commands | Mean tokens | Mean engine s |
|---:|---|---:|---|---:|---:|---:|---:|
| 0 | Pick the alphabet soup and place it in the basket | 1/1 | done 1 | 2.00 | 4.00 | - | 1.37 |
| 1 | Pick the cream cheese and place it in the basket | 1/1 | done 1 | 2.00 | 4.00 | - | 1.05 |
| 2 | Pick the salad dressing and place it in the basket | 1/1 | done 1 | 2.00 | 4.00 | - | 1.60 |
| 3 | Pick the bbq sauce and place it in the basket | 1/1 | done 1 | 2.00 | 4.00 | - | 1.66 |
| 4 | Pick the ketchup and place it in the basket | 1/1 | done 1 | 3.00 | 5.00 | - | 13.87 |
| 5 | Pick the tomato sauce and place it in the basket | 1/1 | done 1 | 2.00 | 4.00 | - | 1.11 |
| 6 | Pick the butter and place it in the basket | 1/1 | done 1 | 2.00 | 4.00 | - | 0.99 |
| 7 | Pick the milk and place it in the basket | 1/1 | done 1 | 2.00 | 4.00 | - | 1.64 |
| 8 | Pick the chocolate pudding and place it in the basket | 1/1 | done 1 | 2.00 | 4.00 | - | 1.38 |
| 9 | Pick the orange juice and place it in the basket | 1/1 | done 1 | 2.00 | 4.00 | - | 1.25 |

## Success by initial state

| Init state | Success | Cases | Statuses |
|---:|---:|---:|---|
| 0 | 10/10 | 10 | done 10 |

## Efficiency

- Input tokens: 0; output tokens: 0; total tokens: 0.
- Tokens per successful case: 0; mean tokens per case: -.
- **Turns per case**: n=10, mean=2.100, median=2.000, p90=2.100, p95=2.550, max=3.000
- **Engine commands per case**: n=10, mean=4.100, median=4.000, p90=4.100, p95=4.550, max=5.000
- **Simulator env steps per case**: n=10, mean=318.900, median=170.000, p90=355.000, p95=1066.000, max=1777.000
- **Total tokens per case**: no data

## Timing and concurrency

Engine time excludes simulator setup. RUA Lite executes each complete command line while the model is still streaming, so a provider request window can contain adapter, observation, and gate work. The four wall buckets below are exclusive and sum to engine time; provider-window coverage and harness-activity coverage can overlap.

- Engine time total: 25.932 s (mean 2.593 s/case).
- Simulator setup time total: 32.798 s (mean 3.280 s/case).
- Provider request windows (union): 25.771 s (99.4% of engine time). Sum of per-request durations: 25.831 s.
- Wall buckets: provider-only wait 0.092 s (0.4%); provider/harness overlap 25.679 s (99.0%); harness-only 0.003 s (0.0%); unaccounted 0.158 s (0.6%).
- Harness activity (union of adapter action, observation, and safety-gate intervals): 25.682 s (99.0% of engine time).
- Adapter action work: 25.726 s; action-active union: 25.679 s; action time overlapping provider windows: 25.679 s (100.0% of action-active time).
- Observation/render work: 0.004 s; active union: 0.003 s; overlap with provider windows: 0.000 s (0.0% of observation-active time).
- Safety gate work: 0.000 s over 41 checks.

- **Provider request duration (ms)**: n=21, mean=1230.043, median=632.780, p90=1175.890, p95=1227.630, max=12521.490
- **First-token latency (ms)**: n=21, mean=0.290, median=0.190, p90=0.490, p95=0.720, max=1.190
- **Adapter action latency (ms)**: n=41, mean=627.463, median=197.140, p90=989.570, p95=1090.340, max=12321.400
- **Observation capture latency (ms)**: n=31, mean=0.141, median=0.130, p90=0.170, p95=0.220, max=0.250
- **Safety-gate latency (ms)**: n=41, mean=0.011, median=0.010, p90=0.015, p95=0.018, max=0.078

## Reliability and safety

- Engine status counts: {'done': 10}.
- Model requests/responses: 21/21; observations: 31 (explicit observe commands: 0).
- Gate checks: 41; verdicts: {'allow': 41}; denied: 0.
- Adapter failed actions: 1; engine action errors: 1; model response errors: 0.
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
