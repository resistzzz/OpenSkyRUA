# Simulator and custom worlds

The built-in simulator is a deterministic, kinematic 2D world used by
`rualite demo`, the test suite, and `rualite run --scene ...`. It has no
collisions, dynamics, or physics engine. It is for exercising the harness and
the observation/action loop, not for validating real-world dynamics.

## Built-in scenes

| Name | What it contains | Example task |
|---|---|---|
| `tabletop` | Two cubes and a drop zone | Pick up the red cube and place it in the drop zone. |
| `corridor` | A parcel and a charging dock | Navigate to the charging dock. |

```bash
rualite demo
rualite demo "Pick up the blue cube and place it in the drop zone."
rualite demo --scene corridor
rualite demo "Pick up the parcel and bring it to the charging dock." --scene corridor
```

The scene argument can also be a path to a JSON file, such as
[examples/worlds/warehouse.json](../examples/worlds/warehouse.json):

```bash
rualite demo --scene examples/worlds/warehouse.json
```

## World fields

```json
{
  "id": "my_world",
  "title": "My world",
  "description": "Optional text passed to the planner prompt.",
  "default_task": "Optional default task used by `rualite demo`.",
  "robot": {
    "name": "sim://my_world",
    "start": {"x": 0.0, "y": 0.0, "yaw_deg": 0.0},
    "home": {"x": 0.0, "y": 0.0, "yaw_deg": 0.0},
    "radius_m": 0.14
  },
  "workspace": {"x": [-1.2, 1.2], "y": [-0.9, 0.9]},
  "limits": {"max_step_m": 0.55, "max_rotate_deg": 180.0, "max_wait_ms": 5000},
  "speed_mps": 0.6,
  "rotate_dps": 90.0,
  "grab_margin_m": 0.05,
  "objects": [
    {
      "id": "red_cube",
      "label": "red cube",
      "x": 0.8,
      "y": 0.4,
      "radius": 0.09,
      "color": "#d64545",
      "movable": true
    }
  ],
  "zones": [
    {
      "id": "drop_zone",
      "label": "drop zone",
      "x": 0.0,
      "y": -0.45,
      "radius": 0.22,
      "color": "#0f766e"
    }
  ]
}
```

| Field | Required | Notes |
|---|---|---|
| `id`, `title` | no | Default to `custom` / the file stem when using a custom file |
| `robot.start`, `robot.home` | no | Must be inside the workspace; default `(0, 0, 0)` |
| `robot.radius_m` | no | Must be positive |
| `workspace` | no | Default `x: [-1, 1]`, `y: [-1, 1]`; `min < max` |
| `limits` | no | Defaults: step 0.5 m, rotate 180°, wait 5000 ms; all must be positive (wait may be 0) |
| `speed_mps`, `rotate_dps` | no | Used only to advance simulated time |
| `grab_margin_m` | no | Extra reach for the gripper abstraction |
| `objects` / `zones` | no | `id` must be unique within each list; positions inside the workspace |
| `objects[].radius` / `zones[].radius` | no | Positive; object default 0.08, zone default 0.2 |
| `objects[].movable` | no | Defaults to true |
| `color` | no | Any hex color understood by the renderer; used for display |

Unknown top-level fields are ignored by the simulator; invalid values raise a
clear error before a run starts.

## Action semantics

- `move_to X Y` moves directly to the point if it is inside the workspace and
  within `limits.max_step_m` of the current pose. Yaw is unchanged. Simulated
  time advances by distance / `speed_mps`.
- `rotate DEG` changes yaw by DEG (wrapped to [-180, 180)), within the limit.
- `gripper close` closes the gripper and attaches the nearest movable object
  whose center is within `robot_radius + object_radius + grab_margin_m`. If
  there is no such object it returns a failed action and leaves the gripper
  closed. Closing an already-closed empty gripper also fails until it is
  opened. A held object moves with the robot.
- `gripper open` releases the held object at the robot's current position.
  Opening an open gripper is a no-op success.
- `wait MS` advances simulated time. `home` moves to the declared home pose and
  carries a held object. `stop` acknowledges without moving.
- There are no collisions. The robot and objects may overlap.
- Objects count as "in a zone" when their center is within the zone radius;
  observations include `objects_in_zones`.

The simulator repeats the same workspace/step/rotate/wait limit checks as the
safety gate. A refusal from the simulator is an action failure; the engine
halts the rest of that plan and reports the reason.

## Observations and rendering

Each observation includes:

- `pose`, `gripper` (`open`/`closed`), `holding` (object id or null);
- state `objects` (including `held`), `zones`, `objects_in_zones`, `time_s`;
- a one-line summary such as
  `robot at (0.80, 0.40), yaw 0.0°, gripper closed, holding red_cube`;
- an ASCII top-down map with a legend;
- one camera image when rendering is enabled (`--no-render` disables it).

The camera renderer is pure standard-library code. It draws zones, objects,
labels, a heading arrow, grid lines, a workspace border, a legend, and a scale
bar, and saves frames as PNG. Labels use a built-in 5×7 ASCII font; characters
outside that font appear as `?` in the image, while the observation JSON and
text still contain the original label. Keep simulator labels ASCII if the image
labels matter to your visual workflow.

## Demo planner support

The offline `demo` planner reads the same observation state and emits paths for
tasks it can match:

- an object and a zone: move to the object, close, carry to the zone, open;
- a zone only: navigate to it;
- `home`: return to the declared home pose (or just finish if already there).

It matches object/zone ids and labels, simple color words, and some Chinese
words (`红/红色`, `蓝/蓝色`, `投放区`, `目标区`, `充电`, etc.). It is scripted and
limited; if it cannot identify the object or zone it replies with a `say` line
rather than pretending to complete the task. Use a real model for arbitrary
tasks.
