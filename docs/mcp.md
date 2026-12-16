# MCP server

`rualite mcp` exposes the same robot spec, command grammar, safety gate, and
agent engine to MCP-capable clients such as Claude Code, Codex, and Cursor.
It uses **stdio only** and newline-delimited JSON-RPC 2.0, so stdout is reserved
for protocol messages; diagnostics go to stderr.

```bash
# Dry-run simulator, no model provider (observe + act/validate only)
rualite mcp --scene tabletop

# Give the server a planner for rua_run_task, and allow live actuation.
# Use --yes only when you really want confirmation-required actions auto-approved.
rualite mcp --scene tabletop --provider openai:YOUR_MODEL --live
```

The MCP server is implemented with the standard library. No MCP SDK is
required to run it. It was checked manually against the official Python MCP SDK
2.3.0 (which negotiated protocol version `2025-11-25`), in addition to the
project's own stdio protocol tests.

## Client configuration

These are common examples; check your client's documentation for its current
syntax. Use an absolute path to the `rualite` executable if the client's
environment does not share your shell PATH.

Claude Code:

```bash
claude mcp add rua-lite -- rualite mcp --scene tabletop
```

Codex (`~/.codex/config.toml`):

```toml
[mcp_servers.rua-lite]
command = "rualite"
args = ["mcp", "--scene", "tabletop"]
```

Cursor (`.cursor/mcp.json`):

```json
{
  "mcpServers": {
    "rua-lite": {
      "command": "rualite",
      "args": ["mcp", "--scene", "tabletop"]
    }
  }
}
```

For an external robot bridge, make the command and arguments match your setup:

```json
{
  "mcpServers": {
    "rua-lite": {
      "command": "rualite",
      "args": [
        "mcp",
        "--robot-cmd", "python examples/sim_bridge.py --no-render",
        "--provider", "openai:YOUR_MODEL",
        "--live"
      ]
    }
  }
}
```

The server runs in **dry-run** unless launched with `--live`. `rua_observe` and
`rua_stop` work without a model provider; `rua_run_task` reports an error until
`--provider` is supplied.

## Tools

| Tool | Purpose |
|---|---|
| `rua_observe` | Return the robot spec, a fresh observation, an optional text view, and camera images (up to 4) |
| `rua_act` | Run newline-separated command lines through the safety gate and return per-line results plus a fresh observation/images |
| `rua_run_task` | Start a background planner task; returns a task id immediately |
| `rua_task_status` | Return one task's state, summary, counters, and run directory |
| `rua_tasks` | List recent tasks, newest first |
| `rua_stop` | Ask the active task to stop; otherwise, in live mode, send the idle robot a stop command |

### `rua_act`

Input `{"commands": "move_to 0.2 0.0\ngripper close"}`.

- The same parser and safety gate as the planner are used. The first refused,
  invalid, confirmation-blocked, or failed line halts the rest.
- **Dry-run** returns outcomes of `dry-run` and does not move the robot.
- **Live** sends accepted commands to the adapter one at a time. A successful
  `stop` line halts the remaining lines.
- Actions that need confirmation are refused with an explanation unless the
  server was started with `--yes`.
- A fresh observation is taken before the commands and again after them, so the
  result reflects the current robot state.
- Input limits: 50 non-empty lines and 16,000 characters per call.
- `done` has no effect here; it is meaningful inside `rua_run_task`.
- Unknown-verb prose lines are ignored and counted in `ignored_prose_lines`.

Example result (abridged):

```json
{
  "mode": "live",
  "results": [
    {"line": "move_to 0.2 0.0", "outcome": "ok", "detail": "moved to (0.200, 0.000)"},
    {"line": "gripper close", "outcome": "failed", "detail": "gripper closed but no object is within grab range"}
  ],
  "halted": true,
  "ignored_prose_lines": 0,
  "observation": {"step": 0, "pose": {"x": 0.2, "y": 0.0, "yaw_deg": 0.0}, "...": "..."},
  "summary": "robot at (0.20, 0.00), yaw 0.0°, gripper closed"
}
```

### `rua_run_task`

Input `{"task": "...", "max_turns": 12}` (`max_turns` is optional). It starts a
background thread and returns immediately.

- The task uses the server's provider, mode, safety gate, confirmation policy,
  budgets, and a normal `runs/` record.
- Only one task may run at a time. While it runs, `rua_observe` and `rua_act`
  refuse because the robot is busy. `rua_task_status`, `rua_tasks`, and
  `rua_stop` still work.
- `max_turns` is capped at the server's `--max-turns`.
- The returned state can already be terminal if the task was very fast. Poll
  `rua_task_status` until `running` is false.
- Terminal `state` values are the engine statuses described in
  [architecture.md](architecture.md), for example `done`, `dry_run`, `stopped`,
  `provider_error`, or `max_turns`.

Typical flow:

1. Call `rua_run_task` and keep the returned `task_id`.
2. Poll `rua_task_status {"id": ...}`.
3. If needed, call `rua_stop` to request cancellation.
4. Read the final summary and `run_dir`, then use `rualite replay` locally.

### `rua_stop`

- If a task is active: latches a stop signal on it. A stop request does not
  preempt an adapter action that is already blocked; it takes effect at the
  next engine check (for example after the current stream chunk or action).
- If no task is active and the server is live: tries to send the robot `stop`
  while the robot is idle.
- In dry-run with no task it does nothing.

## Protocol behavior

- Transports: `initialize`, `notifications/initialized`, `ping`, `tools/list`,
  `tools/call`, and JSON-RPC notifications. Protocol errors use standard
  JSON-RPC error codes.
- `initialize` returns server name `rua-lite`, version, tool capability, and
  short instructions. A date-shaped `protocolVersion` requested by the client is
  echoed for forward compatibility; otherwise `2025-06-18` is returned.
- JSON-RPC batch arrays are accepted. Notifications receive no response.
- Tool calls with malformed arguments generally return a tool result with
  `isError: true`. Unknown tool names and structurally invalid params return
  JSON-RPC errors.
- Unknown methods return `-32601`. Non-JSON input returns a parse error.
- Tool results contain readable JSON text plus image content blocks when the
  observation includes frames. Paths and raw base64 are not written to the
  text JSON.

## Safety and operations

- In this document, "live" means actuation enabled by `--live`. The MCP server
  does not currently expose the `rualite live` full-duplex session.
- Actuation is opt-in. When live without `--yes`, any confirmation-required
  action is refused; other actions that pass the limits can still run.
- Keep MCP clients local and trusted. The stdio server has no network listener
  or authentication; anyone who can control its stdin can observe the robot and,
  in live mode, actuate it.
- There is one robot lock per server. Do not run two servers against the same
  hardware unless the adapter/driver serialises access.
- On stdin EOF or shutdown, the server asks an active task to stop, waits up to
  10 seconds, and then closes the robot. As with every stop path, an adapter
  call already in flight may delay this.
- Server logs go to stderr only. The `rualite` CLI should never print protocol
  data to stdout.
- The server does not expose a mode-switch tool. Restart it to change between
  dry-run and live.

## Manual protocol check

```bash
printf '%s\n' '{"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":"2025-06-18"}}' \
  '{"jsonrpc":"2.0","method":"notifications/initialized"}' \
  '{"jsonrpc":"2.0","id":2,"method":"tools/list"}' \
  '{"jsonrpc":"2.0","id":3,"method":"tools/call","params":{"name":"rua_observe","arguments":{}}}' \
  | rualite mcp --scene tabletop --no-render
```

Each response is a single JSON line on stdout.
