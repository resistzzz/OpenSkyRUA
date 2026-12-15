# RUA Lite × LIBERO evaluation

- Generated: 2026-12-15T18:01:08+00:00
- Suite(s): libero_object
- Provider: deepseek:deepseek-flash
- Cases: 30 (10 tasks × 3 initial states: [0, 1, 2])
- Initial states: [0, 1, 2]
- Runner wall time: 295.21 s
- Engine budgets: max_turns=8, max_commands=30, max_seconds=120.0, max_tokens=2048

## Headline

- **LIBERO task success: 27/30 (90.0%)**, 95% Wilson CI [74.4%, 96.5%].
- Engine ended with `done`: 27/30 (90.0%).
- Infrastructure-error cases: 0; budget-exhausted cases: 2; task failures after `done`: 0.
- Safety gate denied commands: 0; adapter failed actions: 4.
- Wall split: provider-only wait 63.6%, provider/harness overlap 31.4%, harness-only 4.4%, unaccounted 0.7%.

## Per-task success

| Task | Instruction | Success | Statuses | Mean turns | Mean commands | Mean tokens | Mean engine s |
|---:|---|---:|---|---:|---:|---:|---:|
| 0 | pick up the alphabet soup and place it in the basket | 3/3 | done 3 | 6.67 | 5.67 | 27,619 | 6.76 |
| 1 | pick up the cream cheese and place it in the basket | 3/3 | done 3 | 4.33 | 4.33 | 14,592 | 4.69 |
| 2 | pick up the salad dressing and place it in the basket | 2/3 | done 2, max_turns 1 | 6.00 | 5.67 | 21,914 | 10.65 |
| 3 | pick up the bbq sauce and place it in the basket | 3/3 | done 3 | 5.33 | 4.33 | 19,603 | 5.29 |
| 4 | pick up the ketchup and place it in the basket | 1/3 | done 1, max_turns 1, no_action 1 | 7.00 | 8.00 | 26,250 | 13.93 |
| 5 | pick up the tomato sauce and place it in the basket | 3/3 | done 3 | 4.33 | 4.33 | 14,544 | 4.00 |
| 6 | pick up the butter and place it in the basket | 3/3 | done 3 | 4.67 | 4.67 | 16,023 | 4.65 |
| 7 | pick up the milk and place it in the basket | 3/3 | done 3 | 4.33 | 4.00 | 14,435 | 5.13 |
| 8 | pick up the chocolate pudding and place it in the basket | 3/3 | done 3 | 5.67 | 5.00 | 21,814 | 5.55 |
| 9 | pick up the orange juice and place it in the basket | 3/3 | done 3 | 4.33 | 4.00 | 14,566 | 4.50 |

## Success by initial state

| Init state | Success | Cases | Statuses |
|---:|---:|---:|---|
| 0 | 10/10 | 10 | done 10 |
| 1 | 9/10 | 10 | done 9, no_action 1 |
| 2 | 8/10 | 10 | done 8, max_turns 2 |

## Efficiency

- Input tokens: 563,299; output tokens: 10,791; total tokens: 574,090.
- Tokens per successful case: 21,262; mean tokens per case: 19,136.
- **Turns per case**: n=30, mean=5.267, median=5.000, p90=8.000, p95=8.000, max=8.000
- **Engine commands per case**: n=30, mean=5.000, median=4.000, p90=7.000, p95=8.100, max=12.000
- **Simulator env steps per case**: n=30, mean=224.300, median=180.000, p90=203.500, p95=493.700, max=1477.000
- **Total tokens per case**: n=30, mean=19136.333, median=17591.500, p90=30217.900, p95=33952.950, max=39379.000

## Timing and concurrency

Engine time excludes simulator setup. RUA Lite executes each complete command line while the model is still streaming, so a provider request window can contain adapter, observation, and gate work. The four wall buckets below are exclusive and sum to engine time; provider-window coverage and harness-activity coverage can overlap.

- Engine time total: 195.461 s (mean 6.515 s/case).
- Simulator setup time total: 97.597 s (mean 3.253 s/case).
- Provider request windows (union): 185.539 s (94.9% of engine time). Sum of per-request durations: 185.538 s.
- Wall buckets: provider-only wait 124.260 s (63.6%); provider/harness overlap 61.279 s (31.4%); harness-only 8.521 s (4.4%); unaccounted 1.401 s (0.7%).
- Harness activity (union of adapter action, observation, and safety-gate intervals): 69.800 s (35.7% of engine time).
- Adapter action work: 55.026 s; action-active union: 55.026 s; action time overlapping provider windows: 55.026 s (100.0% of action-active time).
- Observation/render work: 15.124 s; active union: 14.772 s; overlap with provider windows: 6.250 s (42.3% of observation-active time).
- Safety gate work: 0.001 s over 150 checks.

- **Provider request duration (ms)**: n=158, mean=1174.295, median=915.920, p90=1694.564, p95=2117.297, max=8432.680
- **First-token latency (ms)**: n=157, mean=710.096, median=612.140, p90=1071.900, p95=1261.376, max=4764.520
- **Adapter action latency (ms)**: n=150, mean=366.844, median=154.120, p90=1030.972, p95=1087.139, max=3622.390
- **Observation capture latency (ms)**: n=326, mean=46.394, median=44.930, p90=53.195, p95=58.625, max=72.530
- **Safety-gate latency (ms)**: n=150, mean=0.012, median=0.014, p90=0.017, p95=0.018, max=0.031

## Reliability and safety

- Engine status counts: {'done': 27, 'max_turns': 2, 'no_action': 1}.
- Model requests/responses: 158/158; observations: 326 (explicit observe commands: 136).
- Gate checks: 150; verdicts: {'allow': 150}; denied: 0.
- Adapter failed actions: 4; engine action errors: 4; model response errors: 0.
- Output-token-limit responses: 1 across 1 case(s); finish reasons: {'length': 1, 'stop': 153}.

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
