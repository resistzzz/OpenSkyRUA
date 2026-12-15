# RUA Lite × LIBERO evaluation

- Generated: 2026-12-15T20:14:11+00:00
- Suite(s): libero_object_lan
- Provider: deepseek:deepseek-flash
- Cases: 10 (10 tasks × 1 initial states: [0])
- Initial states: [0]
- Runner wall time: 70.88 s
- Engine budgets: max_turns=8, max_commands=30, max_seconds=120.0, max_tokens=2048

## Headline

- **LIBERO task success: 10/10 (100.0%)**, 95% Wilson CI [72.2%, 100.0%].
- Engine ended with `done`: 10/10 (100.0%).
- Infrastructure-error cases: 0; budget-exhausted cases: 0; task failures after `done`: 0.
- Safety gate denied commands: 0; adapter failed actions: 0.
- Wall split: provider-only wait 64.4%, provider/harness overlap 35.0%, harness-only 0.0%, unaccounted 0.7%.

## Per-task success

| Task | Instruction | Success | Statuses | Mean turns | Mean commands | Mean tokens | Mean engine s |
|---:|---|---:|---|---:|---:|---:|---:|
| 0 | grab alphabet soup and put it into basket | 1/1 | done 1 | 5.00 | 5.00 | 17,617 | 3.60 |
| 1 | grab cream cheese and put into basket | 1/1 | done 1 | 5.00 | 4.00 | 17,540 | 3.35 |
| 2 | grab salad dressing and put into basket | 1/1 | done 1 | 5.00 | 4.00 | 17,633 | 5.40 |
| 3 | pick up bbq sauce and put it into basket | 1/1 | done 1 | 4.00 | 4.00 | 12,997 | 3.46 |
| 4 | lift ketchup and put it in basket | 1/1 | done 1 | 5.00 | 4.00 | 17,735 | 3.83 |
| 5 | pick tomato sauce and put it in basket | 1/1 | done 1 | 3.00 | 4.00 | 8,695 | 2.68 |
| 6 | grab butter and put it into basket | 1/1 | done 1 | 4.00 | 4.00 | 12,860 | 3.47 |
| 7 | grab milk and put into basket | 1/1 | done 1 | 5.00 | 6.00 | 17,751 | 3.99 |
| 8 | lift chocolate pudding and put it in basket | 1/1 | done 1 | 5.00 | 5.00 | 17,856 | 3.64 |
| 9 | pick orange juice and put into basket | 1/1 | done 1 | 5.00 | 4.00 | 17,543 | 4.09 |

## Success by initial state

| Init state | Success | Cases | Statuses |
|---:|---:|---:|---|
| 0 | 10/10 | 10 | done 10 |

## Efficiency

- Input tokens: 156,082; output tokens: 2,145; total tokens: 158,227.
- Tokens per successful case: 15,822; mean tokens per case: 15,822.
- **Turns per case**: n=10, mean=4.600, median=5.000, p90=5.000, p95=5.000, max=5.000
- **Engine commands per case**: n=10, mean=4.400, median=4.000, p90=5.100, p95=5.550, max=6.000
- **Simulator env steps per case**: n=10, mean=160.600, median=160.500, p90=192.400, p95=194.200, max=196.000
- **Total tokens per case**: n=10, mean=15822.700, median=17580.000, p90=17761.500, p95=17808.750, max=17856.000

## Timing and concurrency

Engine time excludes simulator setup. RUA Lite executes each complete command line while the model is still streaming, so a provider request window can contain adapter, observation, and gate work. The four wall buckets below are exclusive and sum to engine time; provider-window coverage and harness-activity coverage can overlap.

- Engine time total: 37.509 s (mean 3.751 s/case).
- Simulator setup time total: 32.842 s (mean 3.284 s/case).
- Provider request windows (union): 37.261 s (99.3% of engine time). Sum of per-request durations: 37.342 s.
- Wall buckets: provider-only wait 24.145 s (64.4%); provider/harness overlap 13.116 s (35.0%); harness-only 0.005 s (0.0%); unaccounted 0.243 s (0.7%).
- Harness activity (union of adapter action, observation, and safety-gate intervals): 13.121 s (35.0% of engine time).
- Adapter action work: 13.110 s; action-active union: 13.110 s; action time overlapping provider windows: 13.110 s (100.0% of action-active time).
- Observation/render work: 0.013 s; active union: 0.011 s; overlap with provider windows: 0.005 s (50.0% of observation-active time).
- Safety gate work: 0.000 s over 44 checks.

- **Provider request duration (ms)**: n=46, mean=811.772, median=687.660, p90=1382.840, p95=1474.520, max=2134.770
- **First-token latency (ms)**: n=46, mean=491.623, median=442.450, p90=613.370, p95=721.170, max=2060.510
- **Adapter action latency (ms)**: n=44, mean=297.950, median=167.435, p90=848.633, p95=1052.328, max=1109.360
- **Observation capture latency (ms)**: n=94, mean=0.137, median=0.120, p90=0.180, p95=0.200, max=0.560
- **Safety-gate latency (ms)**: n=44, mean=0.012, median=0.013, p90=0.018, p95=0.018, max=0.041

## Reliability and safety

- Engine status counts: {'done': 10}.
- Model requests/responses: 46/46; observations: 94 (explicit observe commands: 38).
- Gate checks: 44; verdicts: {'allow': 44}; denied: 0.
- Adapter failed actions: 0; engine action errors: 0; model response errors: 0.
- Output-token-limit responses: 0 across 0 case(s); finish reasons: {'stop': 46}.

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
