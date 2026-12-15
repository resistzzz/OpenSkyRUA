# RUA Lite × LIBERO evaluation

- Generated: 2026-12-15T20:12:10+00:00
- Suite(s): libero_spatial
- Provider: deepseek:deepseek-flash
- Cases: 30 (10 tasks × 3 initial states: [0, 1, 2])
- Initial states: [0, 1, 2]
- Runner wall time: 475.08 s
- Engine budgets: max_turns=8, max_commands=30, max_seconds=120.0, max_tokens=2048

## Headline

- **LIBERO task success: 23/30 (76.7%)**, 95% Wilson CI [59.1%, 88.2%].
- Engine ended with `done`: 23/30 (76.7%).
- Infrastructure-error cases: 0; budget-exhausted cases: 4; task failures after `done`: 0.
- Safety gate denied commands: 0; adapter failed actions: 22.
- Wall split: provider-only wait 44.5%, provider/harness overlap 55.2%, harness-only 0.0%, unaccounted 0.2%.

## Per-task success

| Task | Instruction | Success | Statuses | Mean turns | Mean commands | Mean tokens | Mean engine s |
|---:|---|---:|---|---:|---:|---:|---:|
| 0 | Pick the akita black bowl between the plate and the ramekin and place it on the plate | 2/3 | done 2, max_turns 1 | 5.67 | 5.33 | 19,928 | 7.98 |
| 1 | Pick the akita black bowl next to the ramekin and place it on the plate | 3/3 | done 3 | 3.67 | 5.00 | 11,567 | 5.12 |
| 2 | Pick the akita black bowl from table center and place it on the plate | 3/3 | done 3 | 5.33 | 5.33 | 14,687 | 9.27 |
| 3 | Pick the akita black bowl on the cookies box and place it on the plate | 3/3 | done 3 | 6.33 | 7.33 | 24,789 | 21.80 |
| 4 | Pick the akita black bowl in the top layer of the wooden cabinet and place it on the plate | 1/3 | done 1, max_turns 1, no_action 1 | 4.67 | 4.67 | 11,191 | 21.60 |
| 5 | Pick the akita black bowl on the ramekin and place it on the plate | 3/3 | done 3 | 5.67 | 7.33 | 20,311 | 12.71 |
| 6 | Pick the akita black bowl next to the cookies box and place it on the plate | 2/3 | done 2, max_turns 1 | 6.33 | 6.33 | 18,446 | 11.98 |
| 7 | Pick the akita black bowl on the stove and place it on the plate | 3/3 | done 3 | 5.00 | 4.33 | 17,842 | 8.72 |
| 8 | Pick the akita black bowl next to the plate and place it on the plate | 3/3 | done 3 | 6.00 | 5.33 | 20,024 | 8.38 |
| 9 | Pick the akita black bowl on the wooden cabinet and place it on the plate | 0/3 | no_action 2, stuck 1 | 2.00 | 1.67 | 5,315 | 9.93 |

## Success by initial state

| Init state | Success | Cases | Statuses |
|---:|---:|---:|---|
| 0 | 9/10 | 10 | done 9, no_action 1 |
| 1 | 6/10 | 10 | done 6, max_turns 2, no_action 2 |
| 2 | 8/10 | 10 | done 8, max_turns 1, stuck 1 |

## Efficiency

- Input tokens: 467,054; output tokens: 25,255; total tokens: 492,309.
- Tokens per successful case: 21,404; mean tokens per case: 16,410.
- **Turns per case**: n=30, mean=5.067, median=5.000, p90=8.000, p95=8.000, max=8.000
- **Engine commands per case**: n=30, mean=5.267, median=5.000, p90=8.100, p95=9.550, max=10.000
- **Simulator env steps per case**: n=30, mean=518.867, median=204.500, p90=1402.200, p95=1574.600, max=3150.000
- **Total tokens per case**: n=30, mean=16410.300, median=17165.000, p90=22727.900, p95=26131.900, max=34797.000

## Timing and concurrency

Engine time excludes simulator setup. RUA Lite executes each complete command line while the model is still streaming, so a provider request window can contain adapter, observation, and gate work. The four wall buckets below are exclusive and sum to engine time; provider-window coverage and harness-activity coverage can overlap.

- Engine time total: 352.444 s (mean 11.748 s/case).
- Simulator setup time total: 120.268 s (mean 4.009 s/case).
- Provider request windows (union): 351.608 s (99.8% of engine time). Sum of per-request durations: 351.853 s.
- Wall buckets: provider-only wait 157.011 s (44.5%); provider/harness overlap 194.597 s (55.2%); harness-only 0.035 s (0.0%); unaccounted 0.801 s (0.2%).
- Harness activity (union of adapter action, observation, and safety-gate intervals): 194.632 s (55.2% of engine time).
- Adapter action work: 194.567 s; action-active union: 194.567 s; action time overlapping provider windows: 194.567 s (100.0% of action-active time).
- Observation/render work: 0.071 s; active union: 0.063 s; overlap with provider windows: 0.028 s (44.5% of observation-active time).
- Safety gate work: 0.002 s over 158 checks.

- **Provider request duration (ms)**: n=152, mean=2314.822, median=1230.170, p90=4433.042, p95=7737.738, max=16972.270
- **First-token latency (ms)**: n=149, mean=860.826, median=679.280, p90=1396.846, p95=2239.468, max=4250.900
- **Adapter action latency (ms)**: n=158, mean=1231.438, median=274.320, p90=1988.697, p95=3244.608, max=15850.420
- **Observation capture latency (ms)**: n=301, mean=0.238, median=0.250, p90=0.340, p95=0.360, max=0.590
- **Safety-gate latency (ms)**: n=158, mean=0.013, median=0.014, p90=0.020, p95=0.025, max=0.059

## Reliability and safety

- Engine status counts: {'done': 23, 'max_turns': 3, 'no_action': 3, 'stuck': 1}.
- Model requests/responses: 152/152; observations: 301 (explicit observe commands: 116).
- Gate checks: 158; verdicts: {'allow': 158}; denied: 0.
- Adapter failed actions: 22; engine action errors: 22; model response errors: 0.
- Output-token-limit responses: 3 across 3 case(s); finish reasons: {'length': 3, 'stop': 131}.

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
