# RUA Lite × LIBERO evaluation

- Generated: 2026-12-15T20:12:59+00:00
- Suite(s): libero_goal
- Provider: deepseek:deepseek-flash
- Cases: 6 (2 tasks × 3 initial states: [0, 1, 2])
- Initial states: [0, 1, 2]
- Runner wall time: 46.58 s
- Engine budgets: max_turns=8, max_commands=30, max_seconds=120.0, max_tokens=2048

## Headline

- **LIBERO task success: 6/6 (100.0%)**, 95% Wilson CI [61.0%, 100.0%].
- Engine ended with `done`: 6/6 (100.0%).
- Infrastructure-error cases: 0; budget-exhausted cases: 0; task failures after `done`: 0.
- Safety gate denied commands: 0; adapter failed actions: 0.
- Wall split: provider-only wait 66.7%, provider/harness overlap 32.7%, harness-only 0.0%, unaccounted 0.6%.

## Per-task success

| Task | Instruction | Success | Statuses | Mean turns | Mean commands | Mean tokens | Mean engine s |
|---:|---|---:|---|---:|---:|---:|---:|
| 6 | Put the cream cheese on the bowl | 3/3 | done 3 | 4.33 | 4.00 | 12,229 | 3.44 |
| 8 | Put the bowl on the plate | 3/3 | done 3 | 4.67 | 4.00 | 13,758 | 4.92 |

## Success by initial state

| Init state | Success | Cases | Statuses |
|---:|---:|---:|---|
| 0 | 2/2 | 2 | done 2 |
| 1 | 2/2 | 2 | done 2 |
| 2 | 2/2 | 2 | done 2 |

## Efficiency

- Input tokens: 76,172; output tokens: 1,789; total tokens: 77,961.
- Tokens per successful case: 12,993; mean tokens per case: 12,993.
- **Turns per case**: n=6, mean=4.500, median=5.000, p90=5.000, p95=5.000, max=5.000
- **Engine commands per case**: n=6, mean=4.000, median=4.000, p90=4.000, p95=4.000, max=4.000
- **Simulator env steps per case**: n=6, mean=142.500, median=145.000, p90=172.500, p95=172.750, max=173.000
- **Total tokens per case**: n=6, mean=12993.500, median=14647.500, p90=15042.000, p95=15044.000, max=15046.000

## Timing and concurrency

Engine time excludes simulator setup. RUA Lite executes each complete command line while the model is still streaming, so a provider request window can contain adapter, observation, and gate work. The four wall buckets below are exclusive and sum to engine time; provider-window coverage and harness-activity coverage can overlap.

- Engine time total: 25.076 s (mean 4.179 s/case).
- Simulator setup time total: 20.971 s (mean 3.495 s/case).
- Provider request windows (union): 24.923 s (99.4% of engine time). Sum of per-request durations: 24.974 s.
- Wall buckets: provider-only wait 16.727 s (66.7%); provider/harness overlap 8.196 s (32.7%); harness-only 0.005 s (0.0%); unaccounted 0.148 s (0.6%).
- Harness activity (union of adapter action, observation, and safety-gate intervals): 8.201 s (32.7% of engine time).
- Adapter action work: 8.192 s; action-active union: 8.192 s; action time overlapping provider windows: 8.192 s (100.0% of action-active time).
- Observation/render work: 0.010 s; active union: 0.008 s; overlap with provider windows: 0.004 s (44.0% of observation-active time).
- Safety gate work: 0.000 s over 24 checks.

- **Provider request duration (ms)**: n=27, mean=924.959, median=609.700, p90=1945.276, p95=2549.234, max=2799.540
- **First-token latency (ms)**: n=27, mean=587.442, median=423.000, p90=1324.102, p95=1391.593, max=2094.470
- **Adapter action latency (ms)**: n=24, mean=341.347, median=126.200, p90=1202.942, p95=1442.277, max=1555.750
- **Observation capture latency (ms)**: n=52, mean=0.184, median=0.190, p90=0.240, p95=0.255, max=0.270
- **Safety-gate latency (ms)**: n=24, mean=0.012, median=0.011, p90=0.019, p95=0.019, max=0.026

## Reliability and safety

- Engine status counts: {'done': 6}.
- Model requests/responses: 27/27; observations: 52 (explicit observe commands: 19).
- Gate checks: 24; verdicts: {'allow': 24}; denied: 0.
- Adapter failed actions: 0; engine action errors: 0; model response errors: 0.
- Output-token-limit responses: 0 across 0 case(s); finish reasons: {'stop': 27}.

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
