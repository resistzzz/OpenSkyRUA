# RUA Lite × LIBERO evaluation

- Generated: 2026-12-15T20:12:42+00:00
- Suite(s): libero_object_object
- Provider: demo:auto
- Cases: 10 (10 tasks × 1 initial states: [0])
- Initial states: [0]
- Runner wall time: 52.68 s
- Engine budgets: max_turns=8, max_commands=30, max_seconds=120.0, max_tokens=2048

## Headline

- **LIBERO task success: 9/10 (90.0%)**, 95% Wilson CI [59.6%, 98.2%].
- Engine ended with `done`: 10/10 (100.0%).
- Infrastructure-error cases: 0; budget-exhausted cases: 0; task failures after `done`: 1.
- Safety gate denied commands: 0; adapter failed actions: 1.
- Wall split: provider-only wait 0.4%, provider/harness overlap 98.8%, harness-only 0.0%, unaccounted 0.8%.

## Per-task success

| Task | Instruction | Success | Statuses | Mean turns | Mean commands | Mean tokens | Mean engine s |
|---:|---|---:|---|---:|---:|---:|---:|
| 0 | Pick the alphabet soup and place it in the basket | 0/1 | done 1 | 3.00 | 5.00 | - | 13.45 |
| 1 | Pick the cream cheese and place it in the basket | 1/1 | done 1 | 2.00 | 4.00 | - | 1.04 |
| 2 | Pick the salad dressing and place it in the basket | 1/1 | done 1 | 2.00 | 4.00 | - | 1.65 |
| 3 | Pick the bbq sauce and place it in the basket | 1/1 | done 1 | 2.00 | 4.00 | - | 1.70 |
| 4 | Pick the ketchup and place it in the basket | 1/1 | done 1 | 2.00 | 4.00 | - | 1.98 |
| 5 | Pick the tomato sauce and place it in the basket | 1/1 | done 1 | 2.00 | 4.00 | - | 1.07 |
| 6 | Pick the butter and place it in the basket | 1/1 | done 1 | 2.00 | 4.00 | - | 1.15 |
| 7 | Pick the milk and place it in the basket | 1/1 | done 1 | 2.00 | 4.00 | - | 1.63 |
| 8 | Pick the chocolate pudding and place it in the basket | 1/1 | done 1 | 2.00 | 4.00 | - | 1.09 |
| 9 | Pick the orange juice and place it in the basket | 1/1 | done 1 | 2.00 | 4.00 | - | 1.48 |

## Success by initial state

| Init state | Success | Cases | Statuses |
|---:|---:|---:|---|
| 0 | 9/10 | 10 | done 10 |

## Efficiency

- Input tokens: 0; output tokens: 0; total tokens: 0.
- Tokens per successful case: 0; mean tokens per case: -.
- **Turns per case**: n=10, mean=2.100, median=2.000, p90=2.100, p95=2.550, max=3.000
- **Engine commands per case**: n=10, mean=4.100, median=4.000, p90=4.100, p95=4.550, max=5.000
- **Simulator env steps per case**: n=10, mean=312.600, median=189.500, p90=340.500, p95=995.250, max=1650.000
- **Total tokens per case**: no data

## Timing and concurrency

Engine time excludes simulator setup. RUA Lite executes each complete command line while the model is still streaming, so a provider request window can contain adapter, observation, and gate work. The four wall buckets below are exclusive and sum to engine time; provider-window coverage and harness-activity coverage can overlap.

- Engine time total: 26.247 s (mean 2.625 s/case).
- Simulator setup time total: 25.923 s (mean 2.592 s/case).
- Provider request windows (union): 26.035 s (99.2% of engine time). Sum of per-request durations: 26.158 s.
- Wall buckets: provider-only wait 0.109 s (0.4%); provider/harness overlap 25.925 s (98.8%); harness-only 0.003 s (0.0%); unaccounted 0.209 s (0.8%).
- Harness activity (union of adapter action, observation, and safety-gate intervals): 25.929 s (98.8% of engine time).
- Adapter action work: 26.020 s; action-active union: 25.925 s; action time overlapping provider windows: 25.925 s (100.0% of action-active time).
- Observation/render work: 0.005 s; active union: 0.003 s; overlap with provider windows: 0.000 s (0.0% of observation-active time).
- Safety gate work: 0.000 s over 41 checks.

- **Provider request duration (ms)**: n=21, mean=1245.628, median=672.570, p90=1416.050, p95=4339.850, max=8816.990
- **First-token latency (ms)**: n=21, mean=0.368, median=0.230, p90=0.670, p95=0.720, max=1.290
- **Adapter action latency (ms)**: n=41, mean=634.639, median=248.560, p90=1134.210, p95=1262.270, max=8675.340
- **Observation capture latency (ms)**: n=31, mean=0.151, median=0.140, p90=0.200, p95=0.215, max=0.260
- **Safety-gate latency (ms)**: n=41, mean=0.010, median=0.009, p90=0.013, p95=0.014, max=0.032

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
