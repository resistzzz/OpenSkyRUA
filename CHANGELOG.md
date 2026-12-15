# Changelog

All notable changes are recorded here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and the project aims
to follow [Semantic Versioning](https://semver.org/).

## [Unreleased]

### Added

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
- Benchmark metrics and tooling: timing/usage/status aggregation, Markdown
  sidecars, `analyze.py` to refresh metrics from run logs, and `showcase.py` to
  render charts, a demo GIF, and a storyboard. Results, charts, and demo assets
  are under `benchmarks/libero/results/`.
- A before/after LIBERO frame montage from the initial smoke run, retained as
  historical evidence.

### Known limitations

- The LIBERO demo uses privileged simulator object positions and a top-down
  grasp/release skill; it is not a leaderboard result and does not cover every
  LIBERO suite or goal type. The three failures in the 30-case sample are
  shared with the scripted control and point to the release skill.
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
