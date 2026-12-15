# RUA Lite × LIBERO evaluation

- Generated: 2026-12-15T20:11:48+00:00
- Suite(s): libero_object_lan
- Provider: demo:auto
- Cases: 10 (10 tasks × 1 initial states: [0])
- Initial states: [0]
- Runner wall time: 46.54 s
- Engine budgets: max_turns=8, max_commands=30, max_seconds=120.0, max_tokens=2048

## Headline

- **LIBERO task success: 10/10 (100.0%)**, 95% Wilson CI [72.2%, 100.0%].
- Engine ended with `done`: 10/10 (100.0%).
- Infrastructure-error cases: 0; budget-exhausted cases: 0; task failures after `done`: 0.
- Safety gate denied commands: 0; adapter failed actions: 0.
- Wall split: provider-only wait 0.7%, provider/harness overlap 97.7%, harness-only 0.0%, unaccounted 1.6%.

## Per-task success

| Task | Instruction | Success | Statuses | Mean turns | Mean commands | Mean tokens | Mean engine s |
|---:|---|---:|---|---:|---:|---:|---:|
| 0 | grab alphabet soup and put it into basket | 1/1 | done 1 | 2.00 | 4.00 | - | 1.11 |
| 1 | grab cream cheese and put into basket | 1/1 | done 1 | 2.00 | 4.00 | - | 1.07 |
| 2 | grab salad dressing and put into basket | 1/1 | done 1 | 2.00 | 4.00 | - | 1.74 |
| 3 | pick up bbq sauce and put it into basket | 1/1 | done 1 | 2.00 | 4.00 | - | 1.66 |
| 4 | lift ketchup and put it in basket | 1/1 | done 1 | 2.00 | 4.00 | - | 1.67 |
| 5 | pick tomato sauce and put it in basket | 1/1 | done 1 | 2.00 | 4.00 | - | 1.08 |
| 6 | grab butter and put it into basket | 1/1 | done 1 | 2.00 | 4.00 | - | 1.06 |
| 7 | grab milk and put into basket | 1/1 | done 1 | 2.00 | 4.00 | - | 1.54 |
| 8 | lift chocolate pudding and put it in basket | 1/1 | done 1 | 2.00 | 4.00 | - | 1.00 |
| 9 | pick orange juice and put into basket | 1/1 | done 1 | 2.00 | 4.00 | - | 1.48 |

## Success by initial state

| Init state | Success | Cases | Statuses |
|---:|---:|---:|---|
| 0 | 10/10 | 10 | done 10 |

## Efficiency

- Input tokens: 0; output tokens: 0; total tokens: 0.
- Tokens per successful case: 0; mean tokens per case: -.
- **Turns per case**: n=10, mean=2.000, median=2.000, p90=2.000, p95=2.000, max=2.000
- **Engine commands per case**: n=10, mean=4.000, median=4.000, p90=4.000, p95=4.000, max=4.000
- **Simulator env steps per case**: n=10, mean=160.600, median=160.500, p90=192.400, p95=194.200, max=196.000
- **Total tokens per case**: no data

## Timing and concurrency

Engine time excludes simulator setup. RUA Lite executes each complete command line while the model is still streaming, so a provider request window can contain adapter, observation, and gate work. The four wall buckets below are exclusive and sum to engine time; provider-window coverage and harness-activity coverage can overlap.

- Engine time total: 13.400 s (mean 1.340 s/case).
- Simulator setup time total: 32.625 s (mean 3.263 s/case).
- Provider request windows (union): 13.186 s (98.4% of engine time). Sum of per-request durations: 13.317 s.
- Wall buckets: provider-only wait 0.089 s (0.7%); provider/harness overlap 13.097 s (97.7%); harness-only 0.003 s (0.0%); unaccounted 0.211 s (1.6%).
- Harness activity (union of adapter action, observation, and safety-gate intervals): 13.100 s (97.8% of engine time).
- Adapter action work: 13.212 s; action-active union: 13.097 s; action time overlapping provider windows: 13.097 s (100.0% of action-active time).
- Observation/render work: 0.004 s; active union: 0.003 s; overlap with provider windows: 0.000 s (0.0% of observation-active time).
- Safety gate work: 0.000 s over 40 checks.

- **Provider request duration (ms)**: n=20, mean=665.864, median=532.665, p90=1251.679, p95=1320.916, max=1398.540
- **First-token latency (ms)**: n=20, mean=0.278, median=0.180, p90=0.459, p95=0.570, max=1.140
- **Adapter action latency (ms)**: n=40, mean=330.307, median=203.795, p90=975.000, p95=1094.743, max=1234.720
- **Observation capture latency (ms)**: n=30, mean=0.142, median=0.130, p90=0.201, p95=0.221, max=0.280
- **Safety-gate latency (ms)**: n=40, mean=0.010, median=0.009, p90=0.013, p95=0.018, max=0.034

## Reliability and safety

- Engine status counts: {'done': 10}.
- Model requests/responses: 20/20; observations: 30 (explicit observe commands: 0).
- Gate checks: 40; verdicts: {'allow': 40}; denied: 0.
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
