# Command grammar

A model replies with command lines, one per line. There is no JSON action
format and no tool-calling API to configure, so the same prompt works with
local models, chat-completion endpoints (including DeepSeek), Anthropic,
Gemini, and the offline demo planner.

## Commands

| Command | Meaning | Gate requirements |
|---|---|---|
| `move_to X Y` | Move to an absolute planar target in metres | capability `move_to`; `limits.max_step_m`; workspace; current pose |
| `rotate DEG` | Rotate by DEG degrees, counter-clockwise positive | capability `rotate`; `limits.max_rotate_deg` |
| `gripper open` / `gripper close` | Open or close the gripper | capability `gripper`; confirmation if listed |
| `wait MS` | Wait MS milliseconds | capability `wait`; `limits.max_wait_ms` |
| `home` | Go to the declared home pose | capability `home`; declared `home` pose |
| `stop` | Request an immediate stop; a successful live stop ends the run | never blocked |
| `observe` | Ask for a fresh observation (read-only) | always allowed |
| `say "TEXT"` | Show a short message to the human; no motion | none |
| `done "SUMMARY"` | Finish the task | none |

Notes:

- Coordinates and degrees are always the numbers in the robot's declared frame.
  Do not add units to the line.
- `move_to` is absolute, not relative. Long moves must be split into waypoints
  no farther apart than `limits.max_step_m`.
- `rotate` is relative to the current yaw. A complete turn must be split if it
  exceeds the per-command rotation limit.
- `wait` takes whole milliseconds.
- `gripper close` is written with the word `close`, while observations and
  action results report the state as `closed`. Internally the parser normalises
  both.
- A successful `stop` in a live run ends the current run with status `stopped`.
  In a dry run it is only validated.
- `done` does not run more lines in that reply.

## Aliases and formatting tolerance

The parser accepts common formatting noise so that a weak model does not lose a
turn over punctuation:

- `move`, `goto`, `go`, `drive` → `move_to`
- `turn`, `rotate_by` → `rotate`
- `grip`, `claw` → `gripper`; `release`/`grab` are accepted gripper states
- `sleep`, `pause` → `wait`
- `finish`, `complete`, `completed` → `done`
- `speak`, `note` → `say`
- Verb case is ignored and `-` in verbs is treated as `_`.
- Bullets (`- `, `* `, `> `), numbered lines (`1. `), inline backticks around
  the whole line, trailing semicolons, smart quotes, commas between numeric
  arguments, and function-like forms (`move_to(0.5, 0.2)`) are accepted.
- Fenced code blocks are tolerated: lines such as ```` ``` ```` and
  ```` ```text ```` are skipped and the commands inside are still parsed.
- Empty lines and `#` comment lines are ignored.

Text arguments to `say` and `done` may be double-quoted, single-quoted or
unquoted to the end of the line. A bare `done` is accepted as
`done "Task completed."`. `say` with no text is rejected.

## Prose vs. rejected lines

A line whose first word is not a known verb (or alias) is **prose** and is
ignored. This means narration like "I will move to the cube now" around a real
plan does not break it.

A line that starts with a known verb but has wrong arguments, an unparseable
number, a missing value, an overlong string, or an unsupported syntax becomes a
`RejectedLine`. That refuses the line and **halts the rest of that reply**.
Unknown verbs are not commands at all; if a model tries an invented verb such
as `pick`, nothing is actuated. If an entire reply has no command-like lines,
the engine retries once with a pointed feedback message, then ends as
`no_action`.

## What the harness sends back

After each turn the model receives a user message with a block like:

~~~~
EXECUTION_REPORT (turn 1):
- [OK] move_to 0.4427 0.2214 — moved to (0.443, 0.221)
- [REFUSED] move_to 5.0 0.0 — target X=5 is outside the workspace X range [-1.2, 1.2]
- NOTE: The plan was halted at this line; any later lines in the same reply were not run.

CURRENT_OBSERVATION:
```json
{ ... }
```
VIEW:
...optional ASCII map...
~~~~

At the end of a reply, every valid line has one of these report outcomes:
`OK`, `DRY-RUN`, `REFUSED`, `FAILED`, `SAID`, `OBSERVED`; a Live job cancelled
before actuation by steering or stop can be reported as `CANCELLED`. Dry-run
previews are marked `DRY-RUN`; nothing is sent to the robot.

## Live-mode differences

`rualite live` uses the same lines and report format, but the execution model
is concurrent:

- A complete command line is queued for the shared serialized actuator worker
  rather than executed by the parser thread.
- A queued line whose plan is interrupted before it starts is discarded. A job
  that passed the gate but was waiting for confirmation when steering arrived
  reports `CANCELLED` instead of actuating.
- `observe` is queued like an observation job, behind earlier actuator jobs; the
  background sensor thread also samples independently.
- `done` stops further lines in that reply, but the final result waits for
  commands queued before it. A `done` line can therefore be logged before an
  earlier command's `action` event.
- New operator directives appear as `LIVE USER DIRECTIVE` user messages and
  interrupt the current generation. See [live.md](live.md).

## Parsing vs. safety

Syntactic checks happen in the parser: argument count, numeric shape, string
lengths, known verbs. Safe-operation checks happen in the gate: capabilities,
limits, workspace, pose availability, and confirmation. A command can be
well-formed and still refused.

Limits are not advisory. For example, if a plan asks for a move that is 2 m away
when `max_step_m` is 0.55 m, the gate refuses it, tells the model to split the
move, and halts the rest of that plan. It never silently splits or clips the
command for the model.

## Length limits

| Item | Limit |
|---|---|
| A command line | 4096 characters |
| Numeric argument magnitude | 1,000,000 |
| `say` text | 500 characters |
| `done` summary | 1000 characters |
| `wait` argument | whole milliseconds up to 3,600,000 (the robot spec's limit is usually lower) |

## Example reply

```
move_to 0.4419 0.2209
move_to 0.8 0.4
gripper close
```

If the first line is valid and the second is farther than the adapter's step
limit, the first is attempted, the second is refused, and no third line is run.
The next turn sees the execution report and a fresh observation.
