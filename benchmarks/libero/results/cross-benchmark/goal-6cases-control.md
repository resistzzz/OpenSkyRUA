# RUA Lite × LIBERO evaluation

- Generated: 2026-12-15T20:11:00+00:00
- Suite(s): libero_goal
- Provider: demo:auto
- Cases: 6 (2 tasks × 3 initial states: [0, 1, 2])
- Initial states: [0, 1, 2]
- Runner wall time: 28.50 s
- Engine budgets: max_turns=8, max_commands=30, max_seconds=120.0, max_tokens=2048

## Headline

- **LIBERO task success: 6/6 (100.0%)**, 95% Wilson CI [61.0%, 100.0%].
- Engine ended with `done`: 6/6 (100.0%).
- Infrastructure-error cases: 0; budget-exhausted cases: 0; task failures after `done`: 0.
- Safety gate denied commands: 0; adapter failed actions: 0.
- Wall split: provider-only wait 0.5%, provider/harness overlap 98.5%, harness-only 0.0%, unaccounted 0.9%.

## Per-task success

| Task | Instruction | Success | Statuses | Mean turns | Mean commands | Mean tokens | Mean engine s |
|---:|---|---:|---|---:|---:|---:|---:|
| 6 | Put the cream cheese on the bowl | 3/3 | done 3 | 2.00 | 4.00 | - | 0.95 |
| 8 | Put the bowl on the plate | 3/3 | done 3 | 2.00 | 4.00 | - | 1.89 |

## Success by initial state

| Init state | Success | Cases | Statuses |
|---:|---:|---:|---|
| 0 | 2/2 | 2 | done 2 |
| 1 | 2/2 | 2 | done 2 |
| 2 | 2/2 | 2 | done 2 |

## Efficiency

- Input tokens: 0; output tokens: 0; total tokens: 0.
- Tokens per successful case: 0; mean tokens per case: -.
- **Turns per case**: n=6, mean=2.000, median=2.000, p90=2.000, p95=2.000, max=2.000
- **Engine commands per case**: n=6, mean=4.000, median=4.000, p90=4.000, p95=4.000, max=4.000
- **Simulator env steps per case**: n=6, mean=153.500, median=155.000, p90=195.500, p95=195.750, max=196.000
- **Total tokens per case**: no data

## Timing and concurrency

Engine time excludes simulator setup. RUA Lite executes each complete command line while the model is still streaming, so a provider request window can contain adapter, observation, and gate work. The four wall buckets below are exclusive and sum to engine time; provider-window coverage and harness-activity coverage can overlap.

- Engine time total: 8.521 s (mean 1.420 s/case).
- Simulator setup time total: 19.535 s (mean 3.256 s/case).
- Provider request windows (union): 8.438 s (99.0% of engine time). Sum of per-request durations: 8.480 s.
- Wall buckets: provider-only wait 0.046 s (0.5%); provider/harness overlap 8.392 s (98.5%); harness-only 0.002 s (0.0%); unaccounted 0.081 s (0.9%).
- Harness activity (union of adapter action, observation, and safety-gate intervals): 8.394 s (98.5% of engine time).
- Adapter action work: 8.423 s; action-active union: 8.392 s; action time overlapping provider windows: 8.392 s (100.0% of action-active time).
- Observation/render work: 0.003 s; active union: 0.002 s; overlap with provider windows: 0.000 s (0.0% of observation-active time).
- Safety gate work: 0.000 s over 24 checks.

- **Provider request duration (ms)**: n=12, mean=706.709, median=587.190, p90=1478.960, p95=1513.183, max=1548.680
- **First-token latency (ms)**: n=12, mean=0.218, median=0.145, p90=0.199, p95=0.533, max=0.940
- **Adapter action latency (ms)**: n=24, mean=350.953, median=142.020, p90=1136.069, p95=1386.121, max=1466.740
- **Observation capture latency (ms)**: n=18, mean=0.181, median=0.170, p90=0.252, p95=0.280, max=0.280
- **Safety-gate latency (ms)**: n=24, mean=0.009, median=0.009, p90=0.013, p95=0.013, max=0.018

## Reliability and safety

- Engine status counts: {'done': 6}.
- Model requests/responses: 12/12; observations: 18 (explicit observe commands: 0).
- Gate checks: 24; verdicts: {'allow': 24}; denied: 0.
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
