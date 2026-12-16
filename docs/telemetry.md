# Runs, frames, and replay

Every engine run writes a local directory. Nothing is uploaded by OpenSkyRUA.

```
runs/
└── 20261215-231500-pick-up-the-red-cube-and-place-it-in/
    ├── task.txt          # the task text
    ├── system_prompt.txt # the exact system prompt (robot spec + rules)
    ├── events.jsonl      # append-only event stream, one JSON object per line
    ├── summary.json      # result written when the run ends
    └── frames/
        ├── frame-0000.png
        ├── frame-0001.png
        └── frame-0002.png
```

- A run directory comes from `--runs-dir` (default `runs/`, or the
  `RUA_LITE_RUNS` environment variable) and is named from the local timestamp
  plus a slugified task. Collisions get a numeric suffix.
- `--run-dir PATH` uses an explicit empty directory and refuses one that already
  contains an `events.jsonl`.
- `rualite replay` picks the newest run under the runs directory when no path is
  given.
- MCP tasks create the same structure under the server's `--runs-dir`.

## event stream

Each line has:

```json
{
  "seq": 12,
  "t": 0.421,
  "time": "2026-12-15T15:15:00.421+00:00",
  "event": "action",
  "...": "event-specific fields"
}
```

`t` is seconds since the recorder started; `time` is UTC wall time. Events are
flushed as they happen, so a crash can leave a partial final line; `rualite
replay` tolerates and ignores that line.

### Event types

| Event | Important fields |
|---|---|
| `session_start` | `task`, `meta`, Python/platform/version |
| `engine_start` | `mode`, budgets, `vision`, `auto_confirm` |
| `robot_spec` | full robot spec |
| `observation` | `step`, `reason` (`initial`, `turn`, `inline`, `final`, `live`, `steer`), `summary`, `payload`, `text`, `image_count`, `images` metadata, `frames` (saved filenames), `capture_ms` |
| `model_request` | `turn`, `message_count`, `chars`, `image_count`, `max_tokens`, `temperature`; Live requests add `runtime: "full-duplex"` |
| `model_response` | `turn`, raw `text`, `latency_ms`, `first_token_ms`, `usage`, `finish_reason`, optional `error`; Live responses add `runtime: "full-duplex"` |
| `duplex_start` | Live session marker: `observation_interval_s`, adapter concurrency flag, `runtime` |
| `user_input` | A Live operator directive was accepted: `text`, `interrupted`, optional `turn` |
| `steer_applied` | A directive was folded into history before a new generation |
| `provider_error` | `turn`, sanitized error |
| `response_truncated` | `turn` (output-token limit reached) |
| `line` | `turn`, `kind` (`command`/`rejected`), `verb`, `command`, `raw`, or `reason` |
| `verdict` | `turn`, `command`, `verdict` (`allow`/`confirm`/`deny`), `reason`, `gate_ms`, `pose` |
| `confirmation` | `command`, `required`, `approved`, `source`, `reason` |
| `action` | `command`, `ok`, `dispatched`, `dry_run`, `message`/`reason`/`error`, `ms`, result `pose`/`gripper`/`holding` |
| `say` | text |
| `done` | summary |
| `command_limit` | limit reached (before the limit-triggering line is checked) |
| `emergency_stop` | outcome of the engine's best-effort stop on an abnormal ending |
| `external_stop` | stop requested through `request_stop` or the e-stop watcher |
| `frame_save_error`, `final_observation_error` | local I/O or final-capture problems; the run outcome is preserved |
| `turn_end` | turn status (`continue`, `done`, `dry_run`, `steered`, etc.) and reports/notes |
| `session_end` | final result, counters, usage, sanitized error, final observation |

Execution-report user messages are reproducible from `line`, `verdict`, and
`action` events; they are not stored as a separate event. Raw model responses
are stored, including prose the parser ignored. Operator directives are logged
as `user_input` and `steer_applied` events.

In a Live session, action events can be interleaved with later `line` events
from the same turn because commands execute concurrently with generation. Event
`seq` is the ordering authority; timestamps are recorded at emission time.

### Timing data

- `observation.capture_ms` — time inside `robot.observe()`.
- `model_response.latency_ms` — the whole stream; `first_token_ms` — until the
  first text delta.
- `verdict.gate_ms` — safety-gate check time for one command.
- `action.ms` — time inside `robot.act()`.
- `session_end.elapsed_s` — wall time of the engine run.
- `frame-*.png` counts and names show which observations produced camera
  frames. Frames are saved by the engine even when `--vision` is off; they are
  simply not attached to the model.

The records are enough to compare capture, provider latency, gating, and
actuation without guesswork. They are application logs, not tamper-evident
audit records.

## summary.json

```json
{
  "version": 1,
  "task": "Pick up the red cube and place it in the drop zone.",
  "meta": {
    "command": "run",
    "mode": "live",
    "provider": "openai:YOUR_MODEL",
    "robot": "sim:tabletop",
    "vision": false
  },
  "result": {
    "status": "done",
    "summary": "Placed red cube in drop zone.",
    "turns": 2,
    "commands": 7,
    "denied": 0,
    "errors": 0,
    "elapsed_s": 1.234,
    "usage": {"input_tokens": 812, "output_tokens": 96, "total_tokens": 908},
    "error": null,
    "mode": "live",
    "provider": "openai:YOUR_MODEL",
    "robot": "sim://tabletop",
    "run_dir": "...",
    "final_observation": {
      "step": 2,
      "summary": "robot at (0.00, -0.45), yaw 0.0°, gripper open",
      "payload": {"...": "..."}
    }
  },
  "finished_at": "2026-12-15T15:15:01.234+00:00"
}
```

- `commands` counts accepted actuator commands that were executed (live) or
  validated (dry-run), including actions that returned `ok: false`.
- `denied` counts parser refusals, gate denials, and declined confirmations.
- `errors` counts action failures (exceptions and `ActionResult.ok == false`).
- Usage fields are `null` when the provider did not report usage.

## Frames

- Frames are saved as `frame-<observation-step>.png` (or `.jpg`/`.webp`/`.gif`
  based on the MIME type; multiple images from one observation get `-01`, `-02`,
  …). The step is the same number shown in the model's observation payload.
- The newest user message's frames may be attached to a vision model; old
  frames stay local and are not re-sent.
- The simulator's camera is rendered with the standard library; no image
  package is needed.

## Replay

```bash
rualite replay
rualite replay runs/20261215-231500-pick-up-the-red-cube-and-place-it-in
```

The replay shows:

- status, task, mode, robot, provider, counters, elapsed time, and token totals;
- one row per model turn with latency, first-token time, token counts, finish
  reason, and reply character count;
- a command timeline with outcome (`OK`, `DRY-RUN`, `REFUSED`, `FAILED`,
  `INVALID`), time, and detail;
- timing clocks for wall time, model calls, observations, safety gate, and robot
  commands;
- saved frame names and the final observation summary.

## Redaction and privacy

- Known provider-key values from the environment and common credential shapes
  are scrubbed from every JSONL event and from provider error messages.
- Keys are never intentionally written to `task.txt`, summaries, prompts, or
  frames. The raw task text in `task.txt` is user-provided and
  is not otherwise sanitised; do not put secrets in tasks.
- Provider requests go only to the endpoint you configured. The built-in
  simulator and demo provider never use the network.
- Run directories contain robot state and camera frames. Treat them with the
  same care as any other local data from your robot environment.
