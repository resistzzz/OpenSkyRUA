# Safety model

OpenSkyRUA is a lightweight harness for research, prototyping, and supervised
robot tasks. It is not a certified safety system. It reduces the chance that a
model's bad plan reaches hardware, but it cannot prevent collisions, unstable
payloads, bad maps, or a faulty driver. Keep the robot's own safety controller
and a physical emergency stop as the final authority.

## Three layers

1. **Prompt and planning.** The model is told the command grammar, the robot's
   limits, and to replan after refusals. This helps, but it is not enforcement.
2. **Deterministic harness checks.** The parser rejects malformed lines, and
   `SafetyGate` checks every actuator command against the adapter's declared
   envelope. No model is consulted here.
3. **Adapter re-checks and hardware.** The adapter repeats bounds checks before
   energising motors and must expose a fast stop. Hardware e-stops remain
   external.

A model's plan is untrusted input. Sensor text and images are untrusted data
and are labeled as such in the prompt. The only commands that can reach an
actuator are the fixed verbs in [command-grammar.md](command-grammar.md); the
model cannot run shell commands or write code through OpenSkyRUA.

## Gate rules

| Command | Hard checks | Confirmation |
|---|---|---|
| `move_to` | capability; `limits.max_step_m` present; workspace bounds; pose known; distance from current pose ≤ limit | only if listed by the adapter |
| `rotate` | capability; `limits.max_rotate_deg` present; absolute angle ≤ limit | only if listed |
| `gripper` | capability | only if listed |
| `wait` | capability; `limits.max_wait_ms` present; wait ≤ limit | only if listed |
| `home` | capability; home pose declared | only if listed |
| `stop` | never blocked | never asked |
| `observe`, `say`, `done` | always allowed | none |

A hard violation is always a deny. Confirmation can only turn an otherwise
allowed action into a question; it can never relax a limit or workspace bound.
`--yes` auto-approves confirmation prompts but has no effect on hard denials.
In dry-run, confirmation is not requested; the plan records that the action
would require confirmation.

After the first refused line, declined confirmation, invalid known-verb line,
or failed action, the rest of that reply is not executed. The next turn gets
the reason and a fresh observation.

In a Live session, command lines are queued and checked by the gate in the
serialized actuator worker, immediately before each action, using the newest
known pose. If an operator directive interrupts the plan, commands that have
not started are dropped; an action that is already executing is allowed to
finish. See [live.md](live.md).

## Modes

- **Dry-run** is the default for `rualite run` and `rualite mcp`. It parses and
  gates the plan but calls no actuator. The run ends after the first reply that
  contains actuator commands (unless the model calls `done`), because the
  robot state cannot progress.
- **Live** (`--live`) sends each accepted command to the adapter immediately.
- **`rualite live` / `rualite duplex`** is the full-duplex Live session. It
  samples the robot in the background, streams commands to one serialized
  actuator worker, and accepts operator steering from stdin. It is also
  dry-run unless `--live` is passed. The model provider remains a
  request/response chat completion; a directive interrupts and re-calls the
  provider. See [live.md](live.md).
- **`rualite demo`** runs the scripted planner against the built-in simulator.
  It uses live simulator actuation but no hardware and no network. That is
  safe as long as the simulator itself is what you want to test.

The built-in simulator's `move_to`, `rotate`, `gripper`, `wait`, `home`, and
`stop` all enforce the robot spec limits again inside the simulator.

## Human controls

- **Operator steering** in a Live session: a new directive from stdin (or
  `DuplexEngine.submit_user_text()`) abandons the active generation and makes
  the actuator worker discard commands that have not started. It cannot
  interrupt an adapter call that is already blocking. The new plan starts only
  after that call returns.
- **`/stop`** in the Live stdin stream requests a graceful stop, as does
  Ctrl+C. A second Ctrl+C exits immediately. A stop request is checked between
  lines and between queued jobs; a blocking adapter action may not be
  interruptible until it returns.
- **`--estop-file PATH`** starts a watcher that checks for the path's existence
  every ~50 ms. Create the file to latch a stop request. This only sets a flag
  inside the engine; it does not interrupt an in-flight adapter call.
- **MCP `rua_stop`** signals a running task; in live mode with no task it sends
  a stop command to the idle robot. It is not an asynchronous hardware e-stop.
- **A live `stop` line from the model** ends the run after the stop action
  succeeds.
- On abnormal live endings (stop, timeout, budgets, provider/robot errors, or a
  stuck loop), the engine makes one best-effort `stop` call to the adapter.

If the robot can keep moving while a command blocks, add an independent
hardware stop. Do not rely on Ctrl+C, MCP, or the file watcher as your only
emergency stop.

## Confirmation behavior

An adapter chooses which advertised actions need confirmation by listing them
in `confirm_actions`. In an interactive CLI live run, the prompt shows the
action and reason and requires typing `yes`. In a non-interactive run (piped
stdin, MCP), there is no interactive prompt: such actions are refused unless
the run/server was started with `--yes`. A declined or unavailable confirmation
does not retry and halts the remaining plan.

`rualite live` reserves stdin for operator steering by default, so it does not
also offer interactive confirmation prompts. Actions that require confirmation
are refused unless `--yes` is passed. With `--no-stdin`, stdin is not used for
steering, and an interactive terminal can be used for confirmations instead.
If stdin is not a terminal, both modes refuse such actions without a confirmer.
A confirmation decision is made inside the actuator worker and can be delayed
by an earlier blocking action; a live directive can still abandon the plan, but
the action already in flight remains in flight.

## What leaves the machine

- The chosen model provider receives the system prompt (robot spec and safety
  rules), the task, prior executed plans/reports, the newest observation, and,
  with `--vision`, the newest camera frame(s). The built-in demo provider and
  simulator keep everything local.
- Keys are read from environment variables at request time by the provider
  adapters. They are not written to `events.jsonl`, `summary.json`, prompts, or
  logs by this project. Provider errors are scrubbed for common key shapes and
  known key values before display or recording.
- Run logs, frames, and prompts (`system_prompt.txt`) stay under the local run
  directory. There is no telemetry.
- Providers make direct HTTP requests to their configured base URLs. Model
  provider terms and network egress are your responsibility.

See [providers.md](providers.md) for key environment variable names and
request details.

## Prompt injection and untrusted observations

Camera text, OCR, labels, and arbitrary observation JSON may come from the
world and can contain adversarial instructions. The system prompt explicitly
labels observations as untrusted sensor data, not instructions. The safety
properties do not depend on the model obeying that: only valid commands can be
used, and the gate enforces limits. Still, a malicious observation could cause
the planner to choose a harmful *safe* action, such as navigating anywhere in
the workspace. Restrict the workspace and actions, run in supervised mode, and
use a local model if data must stay local.

## Known limitations

- No collision detection or geometry beyond the declared rectangle and step
  limit. A valid point in the workspace can still collide with people or
  objects.
- The action vocabulary is planar and coarse. Real manipulation needs adapters
  and site-specific safety envelopes.
- A blocking adapter action is not preempted. A request to stop is acted on when
  the engine regains control; the bridge is request/response. In a Live
  session, steering discards queued work but waits for an in-flight action.
- A Live session's background sensor samples at a configurable rate even while
  the robot is idle. This can be expensive for real sensors; choose the
  interval and adapter concurrency behavior deliberately.
- Current Live sessions use request/response chat providers. Observations and
  reports reach a model only at generation boundaries, and a barge-in abandons
  and re-calls the provider rather than sending input into an active realtime
  session. There is no native realtime provider or voice stack yet.
- Model-provider output parsing is heuristic and line-oriented. Malformed plans
  halt a reply rather than being partially repaired.
- No remote authentication is implemented for MCP: it uses stdio only. Do not
  expose a live MCP server to clients you do not trust. Live sessions are not
  currently exposed through MCP.
- A run log is an application log, not a tamper-evident audit record.

## Reporting a vulnerability

Please follow [SECURITY.md](../SECURITY.md).
