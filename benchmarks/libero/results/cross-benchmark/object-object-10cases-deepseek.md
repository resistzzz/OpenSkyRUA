# RUA Lite × LIBERO evaluation

- Generated: 2026-12-15T20:16:03+00:00
- Suite(s): libero_object_object
- Provider: deepseek:deepseek-flash
- Cases: 10 (10 tasks × 1 initial states: [0])
- Initial states: [0]
- Runner wall time: 111.36 s
- Engine budgets: max_turns=8, max_commands=30, max_seconds=120.0, max_tokens=2048

## Headline

- **LIBERO task success: 9/10 (90.0%)**, 95% Wilson CI [59.6%, 98.2%].
- Engine ended with `done`: 9/10 (90.0%).
- Infrastructure-error cases: 0; budget-exhausted cases: 1; task failures after `done`: 0.
- Safety gate denied commands: 0; adapter failed actions: 4.
- Wall split: provider-only wait 35.2%, provider/harness overlap 64.5%, harness-only 0.0%, unaccounted 0.3%.

## Per-task success

| Task | Instruction | Success | Statuses | Mean turns | Mean commands | Mean tokens | Mean engine s |
|---:|---|---:|---|---:|---:|---:|---:|
| 0 | Pick the alphabet soup and place it in the basket | 0/1 | max_turns 1 | 8.00 | 15.00 | 31,428 | 49.92 |
| 1 | Pick the cream cheese and place it in the basket | 1/1 | done 1 | 3.00 | 4.00 | 8,814 | 2.60 |
| 2 | Pick the salad dressing and place it in the basket | 1/1 | done 1 | 5.00 | 4.00 | 17,817 | 3.96 |
| 3 | Pick the bbq sauce and place it in the basket | 1/1 | done 1 | 5.00 | 4.00 | 18,020 | 4.00 |
| 4 | Pick the ketchup and place it in the basket | 1/1 | done 1 | 5.00 | 4.00 | 17,998 | 4.53 |
| 5 | Pick the tomato sauce and place it in the basket | 1/1 | done 1 | 5.00 | 4.00 | 17,848 | 3.56 |
| 6 | Pick the butter and place it in the basket | 1/1 | done 1 | 6.00 | 7.00 | 23,929 | 4.45 |
| 7 | Pick the milk and place it in the basket | 1/1 | done 1 | 5.00 | 5.00 | 17,998 | 4.68 |
| 8 | Pick the chocolate pudding and place it in the basket | 1/1 | done 1 | 5.00 | 5.00 | 18,084 | 3.81 |
| 9 | Pick the orange juice and place it in the basket | 1/1 | done 1 | 5.00 | 4.00 | 17,717 | 3.86 |

## Success by initial state

| Init state | Success | Cases | Statuses |
|---:|---:|---:|---|
| 0 | 9/10 | 10 | done 9, max_turns 1 |

## Efficiency

- Input tokens: 186,393; output tokens: 3,260; total tokens: 189,653.
- Tokens per successful case: 21,072; mean tokens per case: 18,965.
- **Turns per case**: n=10, mean=5.200, median=5.000, p90=6.200, p95=7.100, max=8.000
- **Engine commands per case**: n=10, mean=5.600, median=4.000, p90=7.800, p95=11.400, max=15.000
- **Simulator env steps per case**: n=10, mean=681.700, median=189.500, p90=708.900, p95=3021.450, max=5334.000
- **Total tokens per case**: n=10, mean=18965.300, median=17998.000, p90=24678.900, p95=28053.450, max=31428.000

## Timing and concurrency

Engine time excludes simulator setup. RUA Lite executes each complete command line while the model is still streaming, so a provider request window can contain adapter, observation, and gate work. The four wall buckets below are exclusive and sum to engine time; provider-window coverage and harness-activity coverage can overlap.

- Engine time total: 85.369 s (mean 8.537 s/case).
- Simulator setup time total: 25.395 s (mean 2.539 s/case).
- Provider request windows (union): 85.130 s (99.7% of engine time). Sum of per-request durations: 85.196 s.
- Wall buckets: provider-only wait 30.043 s (35.2%); provider/harness overlap 55.087 s (64.5%); harness-only 0.006 s (0.0%); unaccounted 0.233 s (0.3%).
- Harness activity (union of adapter action, observation, and safety-gate intervals): 55.093 s (64.5% of engine time).
- Adapter action work: 55.081 s; action-active union: 55.081 s; action time overlapping provider windows: 55.081 s (100.0% of action-active time).
- Observation/render work: 0.014 s; active union: 0.012 s; overlap with provider windows: 0.006 s (46.7% of observation-active time).
- Safety gate work: 0.001 s over 56 checks.

- **Provider request duration (ms)**: n=52, mean=1638.384, median=763.575, p90=4517.410, p95=8971.631, max=10226.440
- **First-token latency (ms)**: n=52, mean=540.559, median=473.655, p90=745.422, p95=845.867, max=1784.790
- **Adapter action latency (ms)**: n=56, mean=983.593, median=165.830, p90=2333.350, p95=8098.177, max=9208.170
- **Observation capture latency (ms)**: n=104, mean=0.135, median=0.120, p90=0.190, p95=0.200, max=0.440
- **Safety-gate latency (ms)**: n=56, mean=0.012, median=0.013, p90=0.017, p95=0.021, max=0.040

## Reliability and safety

- Engine status counts: {'done': 9, 'max_turns': 1}.
- Model requests/responses: 52/52; observations: 104 (explicit observe commands: 41).
- Gate checks: 56; verdicts: {'allow': 56}; denied: 0.
- Adapter failed actions: 4; engine action errors: 4; model response errors: 0.
- Output-token-limit responses: 0 across 0 case(s); finish reasons: {'stop': 50}.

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
