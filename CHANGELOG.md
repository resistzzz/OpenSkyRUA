# Changelog

All notable changes are recorded here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and the project aims
to follow [Semantic Versioning](https://semver.org/).

## [Unreleased]

### Added

- Full-duplex Live runtime (`rua_lite.duplex`), inspired by Freefall's Live
  mode: a background sensor thread, one serialized actuator/observe worker that
  runs the safety gate at execution time, streaming model requests, and
  operator steering that interrupts the active generation and discards queued
  commands. In-flight actuator calls still finish.
- `rualite live` (alias `rualite duplex`) CLI session: dry-run by default,
  configurable `--observe-interval`, stdin operator directives, `/stop`,
  `--no-stdin`, per-session metadata, and duplex telemetry. The Live prompt
  adds `LIVE OPERATOR SESSION` rules and `LIVE USER DIRECTIVE` steering
  messages; the offline demo planner follows the newest directive.
- Live-mode tests for streamed action overlap, background sensing during a
  model request and an action, steering that abandons the old generation and
  drops queued commands, gate-denial replanning, and steering while a
  confirmation is pending.
- An offline full-duplex showcase (`examples/duplex_demo.py`) with an
  end-to-end test: it keeps the first model generation open while a slow move
  runs, has a scripted operator switch from the red cube to the blue cube,
  and displays the queued-command count, sensor samples during the action, and
  final result.
- Architecture and Live-runtime flow diagrams under `docs/diagrams/`, with
  editable Mermaid sources and a short regeneration guide. They show the two
  runtimes sharing the core components and the Live plan/steer/drain lifecycle.
- Runtime A/B support in the LIBERO benchmark runner: `--runtime engine|live`,
  `--observe-interval`, and `benchmarks/libero/compare_runtimes.py` for paired
  success and timing comparisons. On the same 30 LIBERO-Object cases with the
  offline `demo:auto` control and no operator directives, both runtimes scored
  27/30; mean engine time was 1.551 s vs 1.547 s, 30-case wall time was
  144.54 s vs 145.56 s, and Live added 38 background observations. The report
  is under `benchmarks/libero/results/live-vs-engine/`.
- A LIBERO simulator Live demo (`benchmarks/libero/live_demo.py`) using the real
  LIBERO-Object simulator and high-level pick/place adapter. It demonstrates a
  scripted operator completing an initial incomplete request while a paced
  LIBERO action is in progress, verifies `env.check_success()`, and can write a
  recorded GIF. The asset is under `benchmarks/libero/results/live-demo/`.
- Continuous step-level capture for the LIBERO Live demo: `--gif` and `--mp4`
  record one camera frame after every environment step through a per-thread
  `mujoco.Renderer`, producing a 64-frame inline GIF and a 127-frame,
  20 fps MP4. `--storyboard-gif` preserves the previous turn-boundary
  storyboard. The README Live demo asset is now continuous.
- First-class DeepSeek provider (`deepseek:MODEL`, default base URL
  `https://api.deepseek.com`, `DEEPSEEK_API_KEY`), using the OpenAI-compatible
  streaming path. Display names such as `deepseek:DeepSeek-V4.1-Flash` normalise
  to the API model id `deepseek-flash`. DeepSeek keys are scrubbed from logs and
  errors.
- Optional LIBERO benchmark integration under `benchmarks/libero/`: a
  high-level pick/place adapter, BDDL goal reader, provider-agnostic runner
  with multiple fixed initial states, setup requirements, and tests.
- An expanded 30-case LIBERO-Object evaluation (all 10 tasks × initial states
  0/1/2) comparing DeepSeek-V4.1-Flash with an offline scripted control. Both
  reached 27/30 (90.0%, 95% Wilson CI 74.4%–96.5%) with identical case-level
  outcomes; 60 episodes ran without infrastructure errors or safety-gate
  denials.
- A cross-benchmark expansion under `benchmarks/libero/`: LIBERO-Spatial, a
  supported LIBERO-Goal subset, and the four LIBERO-PRO Object perturbation
  suites (`libero_object_lan`, `_object`, `_swap`, `_task`), alongside the
  Object suite. Seven rows cover 106 executed cases per provider; DeepSeek
  scored 94/106 (88.7%) and the scripted control 96/106 (90.6%), with 102/106
  case-level agreement. Results, coverage notes, and raw reports are in
  `benchmarks/libero/results/cross-benchmark/`.
- Installed-package benchmark mode for LIBERO and LIBERO-PRO
  (`--libero-mode package`), plus `--instruction-source bddl` so perturbed
  `(:language ...)` instructions are used where benchmark metadata retains the
  unperturbed sentence. Added `benchmarks/libero/requirements-libero-pro.txt`.
- LIBERO adapter improvements: lateral rim grasps for bowls/wide objects,
  recentering a laterally held object over the goal zone before release, and
  zone footprint radii in observations.
- Benchmark metrics and tooling: timing/usage/status aggregation, Markdown
  sidecars, `analyze.py` to refresh metrics from run logs, and `showcase.py` to
  render charts, a demo GIF, and a storyboard. Results, charts, and demo assets
  are under `benchmarks/libero/results/`.
- A before/after LIBERO frame montage from the initial smoke run, retained as
  historical evidence.

### Changed

- Project brand renamed from RUA Lite to OpenSkyRUA. Documentation, logos,
  user-facing strings, MCP descriptions, and current demo assets now use the
  new name. For compatibility, the distribution `rua-lite`, Python package
  `rua_lite`, CLI `rualite`/`rua-lite`, `RUA_LITE_*` environment variables,
  MCP identifiers, benchmark schema IDs, and archived benchmark results are
  unchanged. Historical benchmark archives retain the original brand name.
- English is now the primary documentation language: the main overview is
  `README.md`, the Chinese version is `README_cn.md`, and the old
  `README.en.md` path was removed. Both README files are included in the
  source distribution manifest.

### Fixed

- LIBERO timing reports now align event timestamps with `engine_start` before
  clipping intervals to the engine duration. Re-run `benchmarks/libero/analyze.py`
  on existing reports with their run logs to refresh the wall-time breakdown.
- The continuous LIBERO Live demo media was vertically flipped. The standalone
  `mujoco.Renderer` used by `StepFrameRecorder` returns an upright buffer in
  the tested OSMesa stack, while `env.sim.render` needs the adapter's vertical
  flip. The recorder now uses the standalone buffer as-is and the GIF/MP4
  assets were regenerated.
- `LiberoAdapter` now renders offscreen frames only on the thread that owns the
  MuJoCo context. Live-mode background observations still read state, but no
  longer produce blank frames from the sensor thread; turn-boundary frames and
  the benchmark-to-GIF path remain intact.
- The offline demo planner now prefers the most specific label match, matches
  attribute-prefixed labels such as `bigger_alphabet_soup_1` / `red_basket_1`
  by their noun suffixes, and recognises `put` as a pick-and-place task word.
  This avoids selecting a generic earlier object (for example the wrong cube)
  and lets the scripted control run perturbed benchmark tasks.

### Known limitations

- Live mode's full-duplex behavior is in the agent runtime. The built-in chat
  providers are request/response APIs, so a model does not receive new
  observations/action results during a single generation; steering interrupts
  and re-calls the provider, and the previous request may stay open briefly.
  No native realtime provider, audio/voice pipeline, or MCP Live integration is
  included. An in-flight action remains non-preemptible, and background sensing
  adds observation and optional frame overhead.
- The LIBERO integration uses privileged simulator object/zone positions and a
  scripted grasp/release skill; it is not a leaderboard result and does not
  cover every LIBERO suite or goal type. The cross-benchmark run covers
  LIBERO-Goal only as a 2/10 supported subset, does not run LIBERO-10 (Long) or
  LIBERO-90, and covers LIBERO-PRO only for Object perturbations at one initial
  state. Five DeepSeek failures hit the 2,048-token output limit.
- Standard LIBERO rows use the source checkout; LIBERO-PRO rows use the
  independent `libero-pro-benchmark` package in a separate environment. The
  DeepSeek and scripted-control cross-benchmark batches ran concurrently, so
  their timing figures are diagnostic rather than controlled latency results.
- Provider request windows include inline command execution because commands
  stream during generation; timing metrics therefore report overlap and
  exclusive wall buckets rather than a pure model/network latency split.
- The optional LIBERO runtime needs Linux/WSL, Python 3.10, and large optional
  dependencies; it is not part of the zero-dependency core or CI.

## [0.1.0] - 2026-12-15

First public-ready implementation.

### Added

- Model-agnostic streaming agent loop with line commands executed as soon as
  each complete line arrives.
- Deterministic `SafetyGate` with capability, step, rotation, wait, workspace,
  and pose checks; adapter-declared action confirmation; fail-closed behavior
  for incomplete robot specs.
- Dry-run by default for `rualite run` and `rualite mcp`; explicit `--live`.
- Built-in deterministic planar simulator with `tabletop` and `corridor` scenes,
  custom JSON worlds, ASCII maps, and pure-stdlib PNG camera rendering.
- External robot bridge adapter using newline-delimited JSON, with a simulator
  bridge reference and a ROS 2 / Nav2 integration example.
- Streaming providers for OpenAI-compatible Chat Completions (OpenAI,
  OpenRouter, Ollama, LM Studio, vLLM, custom servers), Anthropic Messages, and
  Gemini; plus an offline demo planner.
- Local run recorder: task and system prompt, JSONL events, `summary.json`,
  frames, timing data, and credential redaction.
- `rualite replay`, `rualite doctor`, `rualite demo`, `rualite run`, and
  `rualite mcp` commands.
- Stdio MCP server with `rua_observe`, `rua_act`, `rua_run_task`,
  `rua_task_status`, `rua_tasks`, and `rua_stop`; background tasks and a
  single-robot lock; checked against the official Python MCP SDK 2.3.0.
- Stop paths: Ctrl+C, `--estop-file`, MCP stop, model `stop`, and best-effort
  stop on abnormal endings.
- Bilingual README and documentation, CI across Linux/Windows/macOS, and an
  offline unittest suite.

### Known limitations

- Synchronous adapter calls are not preemptible; stop cannot cancel an
  in-flight bridge action.
- The ROS 2 example needs a live ROS 2 / Nav2 graph and is not tested in CI.
- Planar action vocabulary, no collision/dynamics fidelity in the simulator,
  and no code-generation workspace.
