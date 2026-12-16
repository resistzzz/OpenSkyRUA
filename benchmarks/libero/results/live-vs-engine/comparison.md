# LIBERO runtime comparison

- Provider: `demo:auto`
- Runtime A: `engine`
- Runtime B: `live`
- Cases: 30 (matched)
- Background observation interval (Live): 0.50s
- Budgets: max_turns=8, max_commands=30, max_seconds=120.0, max_tokens=2048

No operator directives were injected in either run. This compares task success, execution time, and runtime overhead without mid-run steering.

`demo:auto` is the offline scripted control, not an LLM. These results measure runtime behavior and overhead, not model-quality differences.

## Success and reliability

| Metric | Engine | Live | Live - Engine |
|---|---:|---:|---:|
| LIBERO task success | 27/30 (90.0%; 95% CI 74.4%-96.5%) | 27/30 (90.0%; 95% CI 74.4%-96.5%) | +0 cases |
| Engine ended done | 30/30 | 30/30 | - |
| Infrastructure errors | 0 | 0 | - |
| Safety-gate checks | 120 | 120 | - |
| Safety-gate denials | 0 | 0 | - |

Paired outcomes: **27 both success**, 0 engine-only, 0 live-only, 3 both failure.

## Timing

Engine time is the `RunResult.elapsed_s` of each case. Setup time is the runner's environment/adapter construction before the engine starts. Per-case total = setup + engine time. Runner wall time covers the complete invocation, including LIBERO setup and reporting.

| Metric | Engine | Live | Difference |
|---|---:|---:|---:|
| Mean engine time / case (s) | 1.551 | 1.547 | -0.004 |
| Median engine time / case (s) | 1.677 | 1.610 | -0.067 |
| P90 engine time / case (s) | 1.867 | 1.913 | +0.046 |
| Total engine time (s) | 46.519 | 46.403 | -0.116 |
| Mean setup time / case (s) | 3.197 | 3.232 | +0.035 |
| Mean setup + engine / case (s) | 4.748 | 4.779 | +0.031 |
| Runner wall time (s) | 144.54 | 145.56 | +1.02 |

## Efficiency

| Metric | Engine | Live |
|---|---:|---:|
| Mean turns / case | 2.00 | 2.00 |
| Mean commands / case | 4.00 | 4.00 |
| Mean environment steps / case | 164.30 | 164.30 |
| Mean observations / case | 3.00 | 4.27 |
| Total tokens | 0 | 0 |

## Paired engine-time delta (Live - Engine)

- Cases with usable timing pairs: **30**
- Mean delta: **-0.004 s** (engine mean 1.551 s, live mean 1.547 s)
- Median delta: **0.001 s**; min -0.146 s; max 0.180 s
- Live faster: **14/30** cases; Live slower: **15/30** cases

## Per-case results

| Task | State | Engine success | Live success | Engine s | Live s | Live - Engine s |
|---:|---:|:---:|:---:|---:|---:|---:|
| 0 | 0 | true | true | 1.258 | 1.274 | 0.016 |
| 0 | 1 | true | true | 1.290 | 1.441 | 0.151 |
| 0 | 2 | true | true | 1.297 | 1.322 | 0.025 |
| 1 | 0 | true | true | 1.256 | 1.239 | -0.017 |
| 1 | 1 | true | true | 1.853 | 1.742 | -0.111 |
| 1 | 2 | true | true | 1.398 | 1.259 | -0.139 |
| 2 | 0 | true | true | 1.796 | 1.823 | 0.027 |
| 2 | 1 | true | true | 1.790 | 1.909 | 0.119 |
| 2 | 2 | false | false | 1.993 | 1.948 | -0.045 |
| 3 | 0 | true | true | 1.675 | 1.766 | 0.091 |
| 3 | 1 | true | true | 1.779 | 1.802 | 0.023 |
| 3 | 2 | true | true | 1.749 | 1.684 | -0.065 |
| 4 | 0 | true | true | 1.828 | 1.853 | 0.025 |
| 4 | 1 | false | false | 2.094 | 2.064 | -0.030 |
| 4 | 2 | false | false | 2.000 | 2.095 | 0.095 |
| 5 | 0 | true | true | 1.244 | 1.258 | 0.014 |
| 5 | 1 | true | true | 1.231 | 1.245 | 0.014 |
| 5 | 2 | true | true | 1.369 | 1.242 | -0.127 |
| 6 | 0 | true | true | 1.251 | 1.239 | -0.012 |
| 6 | 1 | true | true | 1.270 | 1.277 | 0.007 |
| 6 | 2 | true | true | 1.214 | 1.223 | 0.009 |
| 7 | 0 | true | true | 1.718 | 1.898 | 0.180 |
| 7 | 1 | true | true | 1.701 | 1.704 | 0.003 |
| 7 | 2 | true | true | 1.737 | 1.730 | -0.007 |
| 8 | 0 | true | true | 1.174 | 1.130 | -0.044 |
| 8 | 1 | true | true | 1.212 | 1.193 | -0.019 |
| 8 | 2 | true | true | 1.192 | 1.192 | 0.000 |
| 9 | 0 | true | true | 1.766 | 1.620 | -0.146 |
| 9 | 1 | true | true | 1.704 | 1.631 | -0.073 |
| 9 | 2 | true | true | 1.680 | 1.600 | -0.080 |
