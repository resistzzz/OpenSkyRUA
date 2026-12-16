# Contributing to OpenSkyRUA

Thanks for considering a contribution. OpenSkyRUA is intentionally small and
safety-oriented. Contributions that keep it small, testable, and auditable are
very welcome.

## Setup

You need Python 3.10 or newer. The core has no runtime dependencies; the dev
extra installs pytest and ruff (the test suite itself uses `unittest` and runs
offline).

```bash
python -m pip install -e ".[dev]"
python -m unittest discover -s tests -t . -v
python -m ruff check src tests examples benchmarks/libero
```

If you are on Windows, use the same commands in PowerShell or Git Bash. Child
process tests use `sys.executable` and a temporary environment, so they work
from a clean checkout after the editable install.

## Project principles

1. **Standard library first.** New runtime dependencies need a strong reason.
   Core, simulator, provider HTTP, MCP, telemetry, and tests should stay
   dependency-free.
2. **The safety gate is deterministic and fails closed.** Do not let a model
   decide whether an action is safe, and never let confirmation or `--yes`
   relax a hard limit. Missing robot-spec data must refuse the command.
3. **Dry-run must not actuate.** A dry-run only parses, gates, and records.
   Tests must protect this.
4. **Commands are the attack surface.** The model's only outputs are line
   commands; do not add shell access, code execution, or free-form tool calls
   to the planner protocol.
5. **No silent retries of actuation-capable model requests.** A retry can
   duplicate commands. Retry policy changes belong in a carefully reviewed
   design.
6. **Small, composable modules.** Keep the engine synchronous and explicit.
   Adapters own hardware; the harness owns the gate, telemetry, and loop.
7. **Offline, fast tests.** Tests must not require a network, API keys, or real
   hardware. Use the simulator, local HTTP fixtures, and fake providers.
8. **Python 3.10 compatibility.** Keep `from __future__ import annotations` and
   avoid newer syntax or stdlib additions.

## Where things live

| Path | What belongs there |
|---|---|
| `src/rua_lite/engine.py` | Turn loop, streaming dispatch, budgets, results |
| `src/rua_lite/commands.py` | Line grammar, parser, aliases |
| `src/rua_lite/safety.py` | Deterministic gate |
| `src/rua_lite/prompt.py`, `wire.py` | Prompts, execution reports, markers |
| `src/rua_lite/providers/` | Thin streaming model clients and factory |
| `src/rua_lite/adapters/` | Robot adapter contract, simulator adapter, bridge |
| `src/rua_lite/sim/` | World model, scenes, pure-stdlib renderer |
| `src/rua_lite/mcp/server.py` | Stdio MCP server |
| `src/rua_lite/cli.py` | Subcommands and terminal UX |
| `tests/` | Offline unit and integration tests |
| `examples/` | Reference adapters and worlds (not packaged into the wheel) |
| `docs/` | User and design documentation |

## Changing the command grammar

A command change touches more than the parser. For a new actuator command:

1. Add the verb and argument validation in `commands.py`.
2. Add the capability and envelope check in `types.py` (if new capability) and
   `safety.py`.
3. Update `prompt.py` so the model knows the command and its limits.
4. Handle it in the simulator and in any example adapters that advertise it.
5. Document it in `docs/command-grammar.md`, `docs/safety.md`, and the READMEs.
6. Add tests for: parsing, rejected arguments, gate allow/deny/confirm, adapter
   behavior, and engine feedback.

New commands must be in the fixed vocabulary. Unknown verbs stay prose.

## Adding a provider

1. Implement a class with `name`, `supports_images`, `stream(request)`, and
   `close()` in `src/rua_lite/providers/`.
2. Use `post_sse` from `_http.py` so HTTP errors and secret redaction behave
   consistently. Do not add an SDK dependency.
3. Register the vendor in `INFOS` and `PROVIDER_NAMES` in
   `providers/__init__.py`, plus aliases if needed. Key environment variable
   names go in `INFOS` and `redact.py`.
4. Support system messages, images when possible, usage when reported, and
   normalized finish reasons (`length` for truncation).
5. Add a local `LocalModelServer` test that checks the request shape, stream
   decoding, usage, finish reason, error handling, and redaction.
6. Update `docs/providers.md` and both README tables.

## Adding a robot adapter

- Prefer implementing the bridge protocol if the driver is isolated; it keeps
  the harness dependency-free and works across languages.
- Use `examples/sim_bridge.py` as a protocol reference.
- Declare honest capabilities and a conservative envelope. Do not invent a
  pose. Repeat limit checks in the adapter.
- Support `stop`; it is required by `RobotSpec`.
- Test with `rualite doctor --robot-cmd ...`, a dry run, and a live simulation
  before hardware.
- Document hardware limitations in your example. The ROS 2 example in
  `docs/ros2.md` is a useful model for stating blocking behavior, feedback
  limits, and e-stop requirements.

## Tests

- The suite is standard-library `unittest` and runs with:
  ```bash
  python -m unittest discover -s tests -t . -v
  ```
- Tests use the built-in simulator with rendering off by default for speed.
- HTTP provider tests bind a local ephemeral port via `LocalModelServer` in
  `tests/helpers.py`; no external network is used.
- Subprocess tests (CLI, bridge, MCP) use `child_env()`; child processes need
  the editable install or a preserved `PYTHONPATH`.
- Keep tests deterministic and fast. Avoid sleeps except where a timing
  behavior is explicitly tested (for example the e-stop file watcher).
- When fixing a bug, add a test that fails before the fix. A good place for
  engine behavior is `tests/test_engine.py`; parser tests are in
  `tests/test_commands.py`.

## Style

- Ruff config lives in `pyproject.toml`. Run `python -m ruff check src tests examples benchmarks/libero`.
- Keep functions focused and comments explaining *why*, not restating code.
- Keep public error messages plain, actionable, and free of secrets.
- Prefer ASCII in terminal tables; the simulator and observation text may use
  Unicode labels.
- Do not include API keys, hardware addresses, or run directories in commits.
- Update `CHANGELOG.md` for user-visible changes.

## Pull requests

Please include:

- a short description of the problem and the change;
- tests (or an explanation of why a behavior is not testable offline);
- doc updates for user-visible behavior;
- any new limitations or safety implications.

By contributing you agree that your contribution is licensed under the
project's MIT license (see `LICENSE`).

For security issues, do **not** open a public issue; follow
[SECURITY.md](SECURITY.md). Participation is covered by
[CODE_OF_CONDUCT.md](CODE_OF_CONDUCT.md).
