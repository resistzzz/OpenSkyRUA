# RUA Lite × LIBERO evaluation

- Generated: 2026-12-15T20:04:14+00:00
- Suite(s): libero_object
- Provider: deepseek:deepseek-flash
- Cases: 30 (10 tasks × 3 initial states: [0, 1, 2])
- Initial states: [0, 1, 2]
- Runner wall time: 300.84 s
- Engine budgets: max_turns=8, max_commands=30, max_seconds=120.0, max_tokens=2048

## Headline

- **LIBERO task success: 27/30 (90.0%)**, 95% Wilson CI [74.4%, 96.5%].
- Engine ended with `done`: 27/30 (90.0%).
- Infrastructure-error cases: 0; budget-exhausted cases: 1; task failures after `done`: 0.
- Safety gate denied commands: 0; adapter failed actions: 4.
- Wall split: provider-only wait 58.4%, provider/harness overlap 41.2%, harness-only 0.0%, unaccounted 0.4%.

## Per-task success

| Task | Instruction | Success | Statuses | Mean turns | Mean commands | Mean tokens | Mean engine s |
|---:|---|---:|---|---:|---:|---:|---:|
| 0 | Pick the alphabet soup and place it in the basket | 3/3 | done 3 | 5.67 | 5.00 | 21,690 | 3.87 |
| 1 | Pick the cream cheese and place it in the basket | 3/3 | done 3 | 4.67 | 4.33 | 16,025 | 3.59 |
| 2 | Pick the salad dressing and place it in the basket | 2/3 | done 2, no_action 1 | 5.33 | 4.67 | 20,276 | 7.16 |
| 3 | Pick the bbq sauce and place it in the basket | 3/3 | done 3 | 4.33 | 4.33 | 14,849 | 4.20 |
| 4 | Pick the ketchup and place it in the basket | 1/3 | done 1, max_turns 1, no_action 1 | 7.33 | 8.67 | 28,353 | 23.94 |
| 5 | Pick the tomato sauce and place it in the basket | 3/3 | done 3 | 5.67 | 5.33 | 21,784 | 4.36 |
| 6 | Pick the butter and place it in the basket | 3/3 | done 3 | 5.33 | 5.67 | 20,084 | 4.25 |
| 7 | Pick the milk and place it in the basket | 3/3 | done 3 | 5.33 | 4.67 | 19,527 | 4.67 |
| 8 | Pick the chocolate pudding and place it in the basket | 3/3 | done 3 | 6.33 | 5.33 | 26,003 | 4.56 |
| 9 | Pick the orange juice and place it in the basket | 3/3 | done 3 | 4.33 | 4.00 | 14,697 | 3.89 |

## Success by initial state

| Init state | Success | Cases | Statuses |
|---:|---:|---:|---|
| 0 | 10/10 | 10 | done 10 |
| 1 | 9/10 | 10 | done 9, no_action 1 |
| 2 | 8/10 | 10 | done 8, max_turns 1, no_action 1 |

## Efficiency

- Input tokens: 595,770; output tokens: 14,102; total tokens: 609,872.
- Tokens per successful case: 22,587; mean tokens per case: 20,329.
- **Turns per case**: n=30, mean=5.433, median=5.000, p90=7.000, p95=7.550, max=8.000
- **Engine commands per case**: n=30, mean=5.200, median=5.000, p90=6.100, p95=7.000, max=14.000
- **Simulator env steps per case**: n=30, mean=293.633, median=180.500, p90=199.000, p95=747.350, max=3106.000
- **Total tokens per case**: n=30, mean=20329.067, median=17832.500, p90=30078.900, p95=30323.000, max=30948.000

## Timing and concurrency

Engine time excludes simulator setup. RUA Lite executes each complete command line while the model is still streaming, so a provider request window can contain adapter, observation, and gate work. The four wall buckets below are exclusive and sum to engine time; provider-window coverage and harness-activity coverage can overlap.

- Engine time total: 193.483 s (mean 6.449 s/case).
- Simulator setup time total: 105.115 s (mean 3.504 s/case).
- Provider request windows (union): 192.644 s (99.6% of engine time). Sum of per-request durations: 192.973 s.
- Wall buckets: provider-only wait 112.981 s (58.4%); provider/harness overlap 79.663 s (41.2%); harness-only 0.019 s (0.0%); unaccounted 0.820 s (0.4%).
- Harness activity (union of adapter action, observation, and safety-gate intervals): 79.682 s (41.2% of engine time).
- Adapter action work: 79.642 s; action-active union: 79.642 s; action time overlapping provider windows: 79.642 s (100.0% of action-active time).
- Observation/render work: 0.044 s; active union: 0.039 s; overlap with provider windows: 0.020 s (50.6% of observation-active time).
- Safety gate work: 0.003 s over 156 checks.

- **Provider request duration (ms)**: n=163, mean=1183.883, median=715.310, p90=1671.238, p95=2159.742, max=11339.030
- **First-token latency (ms)**: n=161, mean=563.264, median=483.450, p90=810.750, p95=958.700, max=2566.610
- **Adapter action latency (ms)**: n=156, mean=510.524, median=171.770, p90=1079.535, p95=1212.497, max=8841.870
- **Observation capture latency (ms)**: n=337, mean=0.130, median=0.120, p90=0.180, p95=0.200, max=0.270
- **Safety-gate latency (ms)**: n=156, mean=0.013, median=0.015, p90=0.019, p95=0.020, max=0.036

## Reliability and safety

- Engine status counts: {'done': 27, 'max_turns': 1, 'no_action': 2}.
- Model requests/responses: 163/163; observations: 337 (explicit observe commands: 143).
- Gate checks: 156; verdicts: {'allow': 156}; denied: 0.
- Adapter failed actions: 4; engine action errors: 4; model response errors: 0.
- Output-token-limit responses: 2 across 2 case(s); finish reasons: {'length': 2, 'stop': 158}.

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
