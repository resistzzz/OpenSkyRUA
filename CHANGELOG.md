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
- Optional LIBERO benchmark demo integration under `benchmarks/libero/`: a
  high-level pick/place adapter, BDDL goal reader, provider-agnostic runner,
  setup requirements, report, and tests. A DeepSeek-V4.1-Flash run completed
  6/6 selected LIBERO-Object tasks with the same RUA Lite engine and safety
  gate.
- A before/after LIBERO frame montage and a machine-readable benchmark report.

### Known limitations

- The LIBERO demo uses privileged simulator object positions and a top-down
  grasp skill; it is not a leaderboard result and does not cover every LIBERO
  suite or goal type.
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
