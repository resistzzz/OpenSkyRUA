# Robot adapters and the bridge protocol

An adapter is the only code that touches a robot. It has four jobs:

1. **describe** what it can do and the safe envelope the harness may enforce;
2. **observe** the current state (and optionally images);
3. **act** on one validated command;
4. **close** cleanly.

Adapters should repeat every limit check themselves. The harness gate is a
second pair of eyes, not a replacement for a robot's own safety controller.

## The Python interface

```python
from rua_lite.types import ActionResult, Observation, Pose, RobotSpec


class MyRobot:
    def describe(self) -> RobotSpec:
        return RobotSpec(
            name="my://arm",
            kind="real",
            capabilities=("observe", "move_to", "gripper", "stop"),
            limits={"max_step_m": 0.10},
            workspace={"x": [-0.8, 0.8], "y": [-0.8, 0.8]},
            confirm_actions=("gripper",),   # ask before operating the gripper
            notes="Pneumatic gripper; keep hands clear.",
        )

    def observe(self) -> Observation:
        state = read_my_robot()
        return Observation(
            pose=Pose(state["x"], state["y"], state["yaw_deg"]),
            gripper=state["gripper"],          # "open" | "closed" | None
            holding=state["holding"],          # object id or None
            state={"objects": state["objects"]},
            summary=f"at ({state['x']:.2f}, {state['y']:.2f})",
            images=[],                         # optional Image objects
        )

    def act(self, verb: str, args: dict) -> ActionResult:
        if verb == "move_to":
            ok, message, new_pose = driver.move_to(args["x"], args["y"])
            return ActionResult(ok, message, pose=new_pose, gripper="open", holding=None)
        if verb == "gripper":
            ok, message = driver.set_gripper(args["state"])
            return ActionResult(ok, message, pose=read_my_pose())
        if verb == "stop":
            driver.stop()
            return ActionResult(True, "stopped", pose=read_my_pose())
        return ActionResult(False, f"unsupported: {verb}")

    def close(self) -> None:
        driver.disconnect()
```

A custom Python adapter can be passed to `Engine` directly or wrapped by your
own program. The CLI supports the process bridge below, so external hardware
drivers can be written in any language.

## Concurrency in Live mode

The regular `Engine` calls an adapter from one thread. `rualite live` uses a
background sensor thread, so `observe()` can be called while another thread is
inside `act()`. An adapter declares whether that is safe:

```python
class MyRobot:
    # True only if observe() and act() may be entered concurrently.
    supports_concurrent_io = False
```

- `False` is the default (also the default on `BaseAdapter`). The Live runtime
  wraps every observe and act call in one internal lock. That is safe, but the
  sensor thread can sample only between actuator calls. Use this for a simple
  synchronous driver.
- `True` declares that concurrent calls are allowed. The adapter must protect
  its own state or use a robot API that supports it. The Live runtime then does
  not add an outer lock. Setting the flag does not force calls to overlap;
  `SimAdapter` sets it and still guards its simulator with its own lock, while
  a genuinely asynchronous driver can sample during a long action.
- `BridgeAdapter` leaves the flag `False`. A request/response bridge process is
  serialized by the Live runtime, just as it is by the regular engine. An
  asynchronous bridge would need its own concurrency design.

The safety gate is still called by the single actuator worker at execution
time. Adapter implementations must repeat their own limit and stop checks,
especially if `supports_concurrent_io` is enabled.

## RobotSpec

`RobotSpec` is validated on construction. Unknown fields and missing required
data raise `ProtocolError`.

| Field | Meaning |
|---|---|
| `name` | Stable id shown to the model and in logs |
| `kind` | `"simulated"`, `"real"`, or your own label |
| `capabilities` | Subset of `observe, move_to, rotate, gripper, wait, home, stop`; `stop` is mandatory |
| `limits` | Per-command limits: `max_step_m`, `max_rotate_deg`, `max_wait_ms` as applicable |
| `workspace` | `{"x": [min, max], "y": [min, max]}` in the robot frame |
| `home` | Declared home pose, required if `home` is advertised |
| `confirm_actions` | Advertised actuation commands that require human confirmation |
| `notes` | Free text appended to the planner prompt |
| `frame` | Coordinate-frame description shown to the model |

Capability requirements enforced by the gate:

| Capability | Required declaration |
|---|---|
| `move_to` | `limits.max_step_m`, `workspace`, current pose in observation |
| `rotate` | `limits.max_rotate_deg` |
| `wait` | `limits.max_wait_ms` |
| `home` | `home` pose |
| `gripper` | none (confirmation optional) |
| `stop` | always present; never blocked by a confirmation setting |

If an adapter advertises `move_to` but does not declare its envelope, the gate
fails closed and `rualite doctor` reports the missing fields.

## Observations

The engine-facing observation fields are:

```json
{
  "pose": {"x": 0.0, "y": 0.0, "yaw_deg": 0.0},
  "gripper": "open",
  "holding": null,
  "state": {"objects": [], "zones": []},
  "summary": "robot at (0.00, 0.00), yaw 0.0°, gripper open",
  "text": "optional human-readable view",
  "images": [
    {"mime": "image/jpeg", "data_base64": "...", "label": "wrist camera"}
  ]
}
```

- `pose` can be `null` for robots without planar pose, but then `move_to` is
  refused until a pose exists. Do not invent a pose.
- `gripper` is `"open"`, `"closed"`, or `null`.
- `holding` is an object id string or `null`.
- `state` is free-form adapter data. The built-in simulator and demo planner
  use `objects` and `zones`; other adapters can use anything JSON-serializable.
- `images` may contain up to 16 MB per image. Images are saved under the run's
  `frames/` directory. Only the newest user message's frames are attached to a
  vision-capable model.
- `text` is an optional extra view, such as an ASCII map.

The model sees the pose, gripper, holding, state, and text view. It never sees
the raw image bytes; providers receive image content separately.

## Action results

```python
ActionResult(
    ok=True,
    message="moved to (0.2, 0.0)",
    pose=Pose(0.2, 0.0, 0.0),
    gripper="open",
    holding=None,
)
```

- `ok=False` is an action failure, not a transport error. The harness reports
  it, counts an error, and stops the rest of that plan.
- Return a new `pose` whenever the action moved the robot. The engine uses it
  to check the next streamed command's step limit without another observation.
  If you cannot report a pose, return `None`; the engine then treats the pose as
  unknown and refuses further `move_to` until the next observation.
- Raise an exception only for a transport or driver failure. The engine reports
  that as `robot_error`, tries one safety `stop`, and ends the run.

## The external bridge protocol

`BridgeAdapter` launches a process. The process owns the robot and must write
one JSON object per line to **stdout**, flushing each line. Logs must go to
**stderr**.

Requests (harness → bridge):

```json
{"id": 1, "method": "describe", "params": {}}
{"id": 2, "method": "observe", "params": {}}
{"id": 3, "method": "act", "params": {"command": "move_to", "args": {"x": 0.2, "y": 0.0}}}
{"id": 4, "method": "close", "params": {}}
```

Success (bridge → harness):

```json
{"id": 1, "result": {"name": "my://robot", "capabilities": ["observe", "move_to", "stop"], ...}}
{"id": 2, "result": {"pose": {"x": 0.0, "y": 0.0, "yaw_deg": 0.0}, "gripper": "open", ...}}
{"id": 3, "result": {"ok": true, "message": "moved", "pose": {"x": 0.2, "y": 0.0, "yaw_deg": 0.0}}}
```

Failure (bridge → harness):

```json
{"id": 5, "error": "driver not connected"}
```

Rules:

- `describe` returns a RobotSpec object; `observe` returns an Observation
  object; `act` returns an ActionResult object (which may have `"ok": false`).
  `close` may return any object.
- A request with an unknown method or a bad argument should answer with an
  `"error"` field. The harness reports this as a robot error.
- Writes must be a single line of valid UTF-8 JSON. Any non-JSON text on stdout
  is rejected as a protocol error. The harness sends ASCII-escaped JSON; inputs
  can contain non-ASCII data after decoding.
- Responses are matched by `id`. Requests are processed one at a time.
- Protocol error messages and action failures are shown to the user; the
  `ActionResult.message` also goes back to the model in the execution report.

Default request timeouts: describe 15 s, observe 30 s, act 180 s, close 2 s.
These are configurable on `BridgeAdapter`. The child environment is given
`PYTHONUNBUFFERED=1` and `PYTHONIOENCODING=utf-8` so Python examples flush
reliably and protocol output is UTF-8. On Windows, use forward slashes or quote
paths; `--robot-cmd` preserves backslashes and strips surrounding double
quotes.

### Example

```bash
rualite doctor --robot-cmd "python examples/sim_bridge.py --no-render"
rualite run "Pick up the red cube and place it in the drop zone." \
    --provider demo --robot-cmd "python examples/sim_bridge.py --no-render" --live
```

`examples/sim_bridge.py` is a reference implementation of the protocol around
the built-in simulator. Use it to check your client before switching to
hardware.

## Limits, confirmations, and stop responsibilities

- The harness refuses commands outside the declared envelope. Your adapter
  should still check limits itself before energising anything.
- Confirmation is applied only to actions listed in `confirm_actions`, and only
  in live mode. A missing interactive confirmer refuses the action rather than
  approving it. `--yes` auto-approves those prompts; it never bypasses hard
  limits.
- A live `stop` command from the model ends the run. Adapter-side stop should be
  fast and should not itself require confirmation.
- Hardware emergency stop wiring is outside this software. A bridge process
  that blocks while navigating cannot receive a new harness request during that
  action; bounded limits and an independent hardware stop are still required.
  If you need cancellation of long actions, implement it in the adapter and
  keep durations inside the declared limits.
- The bridge is trusted local code. Do not run an adapter from an untrusted
  source any more than you would run any other hardware driver.

## Testing checklist

1. `rualite doctor --robot-cmd "..."` — describe, observe, spec completeness.
2. Dry run:
   `rualite run "task" --provider demo --robot-cmd "..."`.
3. Live simulation with a camera and a trivial command.
4. Live hardware with `--live`, starting with the smallest safe motion.
5. Confirm the emergency stop, the e-stop file, and disconnecting the process.

The external process is not a security sandbox. Use OS permissions and normal
driver safety practices.
