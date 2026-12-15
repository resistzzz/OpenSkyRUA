# RUA Lite × LIBERO evaluation

- Generated: 2026-12-15T20:15:11+00:00
- Suite(s): libero_object_task
- Provider: demo:auto
- Cases: 10 (10 tasks × 1 initial states: [0])
- Initial states: [0]
- Runner wall time: 88.40 s
- Engine budgets: max_turns=8, max_commands=30, max_seconds=120.0, max_tokens=2048

## Headline

- **LIBERO task success: 9/10 (90.0%)**, 95% Wilson CI [59.6%, 98.2%].
- Engine ended with `done`: 9/10 (90.0%).
- Infrastructure-error cases: 1; budget-exhausted cases: 0; task failures after `done`: 0.
- Safety gate denied commands: 0; adapter failed actions: 2.
- Wall split: provider-only wait 0.2%, provider/harness overlap 99.3%, harness-only 0.0%, unaccounted 0.4%.

## Per-task success

| Task | Instruction | Success | Statuses | Mean turns | Mean commands | Mean tokens | Mean engine s |
|---:|---|---:|---|---:|---:|---:|---:|
| 0 | Pick the cream cheese and place it in the basket | 1/1 | done 1 | 2.00 | 4.00 | - | 0.92 |
| 1 | Pick the alphabet soup and place it in the basket | 1/1 | done 1 | 2.00 | 4.00 | - | 1.37 |
| 2 | Pick the tomato sauce and place it in the basket | 1/1 | done 1 | 2.00 | 4.00 | - | 1.16 |
| 3 | Pick the ketchup and place it in the basket | 1/1 | done 1 | 2.00 | 4.00 | - | 1.45 |
| 4 | Pick the milk and place it in the basket | 1/1 | done 1 | 2.00 | 4.00 | - | 1.43 |
| 5 | Pick the bbq sauce and place it in the basket | 1/1 | done 1 | 2.00 | 4.00 | - | 0.94 |
| 6 | Pick the orange juice and place it in the basket | 1/1 | done 1 | 2.00 | 4.00 | - | 1.50 |
| 7 | Pick the butter and place it in the basket | 1/1 | done 1 | 2.00 | 4.00 | - | 1.18 |
| 8 | Pick the salad dressing and place it in the basket | 0/1 | robot_error 1 | 2.00 | 2.00 | - | 44.86 |
| 9 | Pick the chocolate pudding and place it in the basket | 1/1 | done 1 | 2.00 | 4.00 | - | 0.91 |

## Success by initial state

| Init state | Success | Cases | Statuses |
|---:|---:|---:|---|
| 0 | 9/10 | 10 | done 9, robot_error 1 |

## Efficiency

- Input tokens: 0; output tokens: 0; total tokens: 0.
- Tokens per successful case: 0; mean tokens per case: -.
- **Turns per case**: n=10, mean=2.000, median=2.000, p90=2.000, p95=2.000, max=2.000
- **Engine commands per case**: n=10, mean=3.800, median=4.000, p90=4.000, p95=4.000, max=4.000
- **Simulator env steps per case**: n=10, mean=720.600, median=140.500, p90=756.500, p95=3377.750, max=5999.000
- **Total tokens per case**: no data

## Timing and concurrency

Engine time excludes simulator setup. RUA Lite executes each complete command line while the model is still streaming, so a provider request window can contain adapter, observation, and gate work. The four wall buckets below are exclusive and sum to engine time; provider-window coverage and harness-activity coverage can overlap.

- Engine time total: 55.703 s (mean 5.570 s/case).
- Simulator setup time total: 32.163 s (mean 3.216 s/case).
- Provider request windows (union): 55.462 s (99.6% of engine time). Sum of per-request durations: 55.530 s.
- Wall buckets: provider-only wait 0.134 s (0.2%); provider/harness overlap 55.328 s (99.3%); harness-only 0.003 s (0.0%); unaccounted 0.239 s (0.4%).
- Harness activity (union of adapter action, observation, and safety-gate intervals): 55.330 s (99.3% of engine time).
- Adapter action work: 55.373 s; action-active union: 55.327 s; action time overlapping provider windows: 55.327 s (100.0% of action-active time).
- Observation/render work: 0.004 s; active union: 0.003 s; overlap with provider windows: 0.000 s (0.0% of observation-active time).
- Safety gate work: 0.000 s over 39 checks.

- **Provider request duration (ms)**: n=20, mean=2776.508, median=537.965, p90=3355.524, p95=22108.013, max=22779.340
- **First-token latency (ms)**: n=20, mean=0.280, median=0.190, p90=0.433, p95=0.585, max=1.240
- **Adapter action latency (ms)**: n=39, mean=1419.830, median=167.990, p90=1037.334, p95=3306.294, max=22527.510
- **Observation capture latency (ms)**: n=29, mean=0.143, median=0.130, p90=0.184, p95=0.206, max=0.220
- **Safety-gate latency (ms)**: n=39, mean=0.010, median=0.010, p90=0.014, p95=0.017, max=0.021

## Reliability and safety

- Engine status counts: {'done': 9, 'robot_error': 1}.
- Model requests/responses: 20/20; observations: 29 (explicit observe commands: 0).
- Gate checks: 39; verdicts: {'allow': 39}; denied: 0.
- Adapter failed actions: 2; engine action errors: 2; model response errors: 0.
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
