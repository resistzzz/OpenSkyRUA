# RUA Lite × LIBERO evaluation

- Generated: 2026-12-15T20:19:03+00:00
- Suite(s): libero_object_task
- Provider: deepseek:deepseek-flash
- Cases: 10 (10 tasks × 1 initial states: [0])
- Initial states: [0]
- Runner wall time: 97.48 s
- Engine budgets: max_turns=8, max_commands=30, max_seconds=120.0, max_tokens=2048

## Headline

- **LIBERO task success: 9/10 (90.0%)**, 95% Wilson CI [59.6%, 98.2%].
- Engine ended with `done`: 9/10 (90.0%).
- Infrastructure-error cases: 0; budget-exhausted cases: 1; task failures after `done`: 0.
- Safety gate denied commands: 0; adapter failed actions: 4.
- Wall split: provider-only wait 45.7%, provider/harness overlap 54.0%, harness-only 0.0%, unaccounted 0.4%.

## Per-task success

| Task | Instruction | Success | Statuses | Mean turns | Mean commands | Mean tokens | Mean engine s |
|---:|---|---:|---|---:|---:|---:|---:|
| 0 | Pick the cream cheese and place it in the basket | 1/1 | done 1 | 4.00 | 4.00 | 12,870 | 2.89 |
| 1 | Pick the alphabet soup and place it in the basket | 1/1 | done 1 | 3.00 | 4.00 | 8,646 | 4.79 |
| 2 | Pick the tomato sauce and place it in the basket | 1/1 | done 1 | 6.00 | 5.00 | 23,585 | 4.49 |
| 3 | Pick the ketchup and place it in the basket | 1/1 | done 1 | 6.00 | 5.00 | 23,996 | 5.63 |
| 4 | Pick the milk and place it in the basket | 1/1 | done 1 | 6.00 | 6.00 | 23,645 | 5.46 |
| 5 | Pick the bbq sauce and place it in the basket | 1/1 | done 1 | 5.00 | 4.00 | 17,697 | 3.65 |
| 6 | Pick the orange juice and place it in the basket | 1/1 | done 1 | 3.00 | 4.00 | 8,730 | 2.79 |
| 7 | Pick the butter and place it in the basket | 1/1 | done 1 | 4.00 | 4.00 | 12,824 | 3.55 |
| 8 | Pick the salad dressing and place it in the basket | 0/1 | stuck 1 | 5.00 | 5.00 | 2,116 | 29.52 |
| 9 | Pick the chocolate pudding and place it in the basket | 1/1 | done 1 | 5.00 | 4.00 | 17,725 | 3.20 |

## Success by initial state

| Init state | Success | Cases | Statuses |
|---:|---:|---:|---|
| 0 | 9/10 | 10 | done 9, stuck 1 |

## Efficiency

- Input tokens: 148,864; output tokens: 2,970; total tokens: 151,834.
- Tokens per successful case: 16,870; mean tokens per case: 15,183.
- **Turns per case**: n=10, mean=4.700, median=5.000, p90=6.000, p95=6.000, max=6.000
- **Engine commands per case**: n=10, mean=4.500, median=4.000, p90=5.100, p95=5.550, max=6.000
- **Simulator env steps per case**: n=10, mean=468.100, median=140.500, p90=510.800, p95=1985.900, max=3461.000
- **Total tokens per case**: n=10, mean=15183.400, median=15283.500, p90=23680.100, p95=23838.050, max=23996.000

## Timing and concurrency

Engine time excludes simulator setup. RUA Lite executes each complete command line while the model is still streaming, so a provider request window can contain adapter, observation, and gate work. The four wall buckets below are exclusive and sum to engine time; provider-window coverage and harness-activity coverage can overlap.

- Engine time total: 65.978 s (mean 6.598 s/case).
- Simulator setup time total: 30.941 s (mean 3.094 s/case).
- Provider request windows (union): 65.742 s (99.6% of engine time). Sum of per-request durations: 65.815 s.
- Wall buckets: provider-only wait 30.131 s (45.7%); provider/harness overlap 35.611 s (54.0%); harness-only 0.005 s (0.0%); unaccounted 0.231 s (0.4%).
- Harness activity (union of adapter action, observation, and safety-gate intervals): 35.616 s (54.0% of engine time).
- Adapter action work: 35.605 s; action-active union: 35.605 s; action time overlapping provider windows: 35.605 s (100.0% of action-active time).
- Observation/render work: 0.013 s; active union: 0.010 s; overlap with provider windows: 0.005 s (47.6% of observation-active time).
- Safety gate work: 0.001 s over 45 checks.

- **Provider request duration (ms)**: n=47, mean=1400.327, median=741.610, p90=1840.118, p95=2225.185, max=22851.300
- **First-token latency (ms)**: n=47, mean=604.694, median=460.610, p90=965.474, p95=1069.333, max=2777.570
- **Adapter action latency (ms)**: n=45, mean=791.225, median=149.250, p90=1006.840, p95=1035.094, max=22358.350
- **Observation capture latency (ms)**: n=93, mean=0.134, median=0.120, p90=0.210, p95=0.220, max=0.290
- **Safety-gate latency (ms)**: n=45, mean=0.013, median=0.014, p90=0.019, p95=0.020, max=0.026

## Reliability and safety

- Engine status counts: {'done': 9, 'stuck': 1}.
- Model requests/responses: 47/47; observations: 93 (explicit observe commands: 36).
- Gate checks: 45; verdicts: {'allow': 45}; denied: 0.
- Adapter failed actions: 4; engine action errors: 4; model response errors: 0.
- Output-token-limit responses: 0 across 0 case(s); finish reasons: {'stop': 43}.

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
