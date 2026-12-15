# RUA Lite × LIBERO evaluation

- Generated: 2026-12-15T20:17:24+00:00
- Suite(s): libero_object_swap
- Provider: deepseek:deepseek-flash
- Cases: 10 (10 tasks × 1 initial states: [0])
- Initial states: [0]
- Runner wall time: 80.15 s
- Engine budgets: max_turns=8, max_commands=30, max_seconds=120.0, max_tokens=2048

## Headline

- **LIBERO task success: 10/10 (100.0%)**, 95% Wilson CI [72.2%, 100.0%].
- Engine ended with `done`: 10/10 (100.0%).
- Infrastructure-error cases: 0; budget-exhausted cases: 0; task failures after `done`: 0.
- Safety gate denied commands: 0; adapter failed actions: 1.
- Wall split: provider-only wait 48.7%, provider/harness overlap 50.9%, harness-only 0.0%, unaccounted 0.4%.

## Per-task success

| Task | Instruction | Success | Statuses | Mean turns | Mean commands | Mean tokens | Mean engine s |
|---:|---|---:|---|---:|---:|---:|---:|
| 0 | Pick the alphabet soup and place it in the basket | 1/1 | done 1 | 3.00 | 4.00 | 8,739 | 3.10 |
| 1 | Pick the cream cheese and place it in the basket | 1/1 | done 1 | 5.00 | 4.00 | 17,252 | 3.88 |
| 2 | Pick the salad dressing and place it in the basket | 1/1 | done 1 | 3.00 | 4.00 | 8,677 | 3.08 |
| 3 | Pick the bbq sauce and place it in the basket | 1/1 | done 1 | 5.00 | 5.00 | 18,091 | 4.43 |
| 4 | Pick the ketchup and place it in the basket | 1/1 | done 1 | 7.00 | 8.00 | 27,775 | 17.79 |
| 5 | Pick the tomato sauce and place it in the basket | 1/1 | done 1 | 5.00 | 4.00 | 17,677 | 3.63 |
| 6 | Pick the butter and place it in the basket | 1/1 | done 1 | 3.00 | 4.00 | 8,680 | 2.47 |
| 7 | Pick the milk and place it in the basket | 1/1 | done 1 | 3.00 | 4.00 | 8,676 | 2.81 |
| 8 | Pick the chocolate pudding and place it in the basket | 1/1 | done 1 | 3.00 | 4.00 | 8,805 | 2.98 |
| 9 | Pick the orange juice and place it in the basket | 1/1 | done 1 | 6.00 | 5.00 | 23,580 | 4.97 |

## Success by initial state

| Init state | Success | Cases | Statuses |
|---:|---:|---:|---|
| 0 | 10/10 | 10 | done 10 |

## Efficiency

- Input tokens: 145,284; output tokens: 2,668; total tokens: 147,952.
- Tokens per successful case: 14,795; mean tokens per case: 14,795.
- **Turns per case**: n=10, mean=4.300, median=4.000, p90=6.100, p95=6.550, max=7.000
- **Engine commands per case**: n=10, mean=4.600, median=4.000, p90=5.300, p95=6.650, max=8.000
- **Simulator env steps per case**: n=10, mean=319.100, median=170.000, p90=356.800, p95=1066.900, max=1777.000
- **Total tokens per case**: n=10, mean=14795.200, median=13028.500, p90=23999.500, p95=25887.250, max=27775.000

## Timing and concurrency

Engine time excludes simulator setup. RUA Lite executes each complete command line while the model is still streaming, so a provider request window can contain adapter, observation, and gate work. The four wall buckets below are exclusive and sum to engine time; provider-window coverage and harness-activity coverage can overlap.

- Engine time total: 49.153 s (mean 4.915 s/case).
- Simulator setup time total: 30.422 s (mean 3.042 s/case).
- Provider request windows (union): 48.929 s (99.5% of engine time). Sum of per-request durations: 49.026 s.
- Wall buckets: provider-only wait 23.916 s (48.7%); provider/harness overlap 25.013 s (50.9%); harness-only 0.005 s (0.0%); unaccounted 0.219 s (0.4%).
- Harness activity (union of adapter action, observation, and safety-gate intervals): 25.018 s (50.9% of engine time).
- Adapter action work: 25.007 s; action-active union: 25.007 s; action time overlapping provider windows: 25.007 s (100.0% of action-active time).
- Observation/render work: 0.012 s; active union: 0.010 s; overlap with provider windows: 0.005 s (49.0% of observation-active time).
- Safety gate work: 0.001 s over 46 checks.

- **Provider request duration (ms)**: n=43, mean=1140.131, median=792.540, p90=1541.988, p95=1743.264, max=12665.460
- **First-token latency (ms)**: n=43, mean=526.001, median=441.340, p90=839.036, p95=962.495, max=1085.950
- **Adapter action latency (ms)**: n=46, mean=543.637, median=151.195, p90=977.840, p95=1031.775, max=12154.290
- **Observation capture latency (ms)**: n=89, mean=0.131, median=0.120, p90=0.190, p95=0.200, max=0.250
- **Safety-gate latency (ms)**: n=46, mean=0.013, median=0.015, p90=0.019, p95=0.020, max=0.041

## Reliability and safety

- Engine status counts: {'done': 10}.
- Model requests/responses: 43/43; observations: 89 (explicit observe commands: 36).
- Gate checks: 46; verdicts: {'allow': 46}; denied: 0.
- Adapter failed actions: 1; engine action errors: 1; model response errors: 0.
- Output-token-limit responses: 0 across 0 case(s); finish reasons: {'stop': 42}.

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
