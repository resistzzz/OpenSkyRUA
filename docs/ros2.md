# ROS 2 example bridge

`examples/ros2_bridge.py` is an integration example for a ROS 2 / Nav2 mobile
robot. It speaks the same JSONL bridge protocol as the simulator example and is
not tested by CI because it requires a live ROS 2 graph. Treat it as a starting
point and review it against your robot.

## What it maps

| OpenSkyRUA action | ROS 2 behavior |
|---|---|
| `move_to X Y` | Sends a Nav2 `NavigateToPose` goal in the map frame; keeps current yaw |
| `home` | Navigates to the configured home pose (not limited by `max_step`, still workspace-checked) |
| `stop` | Cancels the active goal if present and publishes a zero `Twist` to `cmd_vel` |
| `wait MS` | Sleeps for the requested bounded duration |
| `gripper open|close` | Publishes `Bool` on `--gripper-topic` (only if configured) |
| `observe` | Reads the newest odometry, battery state, and optional `CompressedImage` |

The advertised capabilities are `observe, move_to, wait, home, stop` plus
`gripper` when `--gripper-topic` is given. `home` (and `gripper` when present)
are listed in `confirm_actions`, so a live plan that uses them asks for
confirmation unless `--yes` auto-approves.

No `rotate` command is advertised. If your robot needs it, add an action that
uses the base controller; do not advertise `rotate` until it is implemented.

## Start it

Source ROS 2 and Nav2 first:

```bash
source /opt/ros/$ROS_DISTRO/setup.bash
rualite doctor \
  --robot-cmd "python examples/ros2_bridge.py --odom-topic odom --nav-action navigate_to_pose"
```

Then start with a dry-run plan:

```bash
export OPENAI_API_KEY=...
rualite run "Go to (1.0, 0.5)." \
  --provider openai:YOUR_MODEL \
  --robot-cmd "python examples/ros2_bridge.py --odom-topic odom --nav-action navigate_to_pose"
```

When the plan and the robot's safety setup are verified, use `--live`. Add
`--vision` if a camera topic is configured and your model accepts images.

Important flags:

| Flag | Default | Meaning |
|---|---|---|
| `--name` | `ros2://amr` | Robot name shown in the agent prompt and logs |
| `--odom-topic` | `odom` | `nav_msgs/Odometry` subscription |
| `--battery-topic` | `battery_state` | `sensor_msgs/BatteryState` subscription; empty disables |
| `--camera-topic` | empty | `sensor_msgs/CompressedImage` topic; empty disables |
| `--cmd-vel-topic` | `cmd_vel` | Zero-velocity stop publisher |
| `--gripper-topic` | empty | `std_msgs/Bool`; empty means no gripper capability |
| `--nav-action` | `navigate_to_pose` | Nav2 action server name |
| `--map-frame` | `map` | Goal header frame |
| `--x-min --x-max --y-min --y-max` | -5..5 | Workspace bounds |
| `--max-step` | 2.0 | Maximum Nav2 goal distance per `move_to` command |
| `--max-wait-ms` | 5000 | Wait limit |
| `--home-x --home-y --home-yaw` | 0, 0, 0 | Home pose |
| `--nav-timeout` | 60 s | Navigation timeout; the goal is cancelled on timeout |
| `--observe-wait` | 5 s | How long an observation waits for first odometry |

Set the workspace, step, home, and timeout to values verified for your site;
the defaults are examples, not safety analysis.

## Limits and limitations

- **Blocking actions:** The bridge processes one request at a time and waits
  inside Nav2 while a goal runs. A stop request from OpenSkyRUA cannot arrive
  during that wait. The built-in `--nav-timeout` bounds a stuck goal, and Nav2
  and the robot must provide their own safeguards. A production bridge should
  handle cancellation concurrently and expose a hardware e-stop.
- **No perception:** Objects are not detected. The model is told the robot's
  pose and given a camera image (if configured), but the example only reports
  odometry/battery state. Use map coordinates in tasks or add perception.
- **Open-loop gripper:** The gripper publishes a command; there is no held-object
  or gripper-state feedback from the robot, so `holding` is always `null`.
- **Odometry quality:** Pose and yaw come from `Odometry`, not TF or SLAM. A
  stale/missing odometry topic produces a clear error rather than a guessed
  pose.
- **Nav2 goals:** Nav2 plans its own path inside the configured navigable area.
  The bridge checks the goal's straight-line distance from current pose, but your
  Nav2 keepout zones/costmaps remain the authority for obstacles.
- **No velocity clamp beyond Nav2's own configuration.**

## Protocol behavior

The example follows the protocol in [robot-adapters.md](robot-adapters.md):
stdout carries single-line JSON responses, stderr carries logs. Exceptions are
reported as `{"id": N, "error": "..."}`. Action failures use
`{"ok": false, "message": "..."}` inside a successful response so the planner
receives feedback and can replan. The `describe` result declares all envelope
fields the harness needs, including `stop` and a home pose.

## Before hardware

1. Verify the odom frame and `map` frame relationship; convert coordinates if
   your map frame differs.
2. Set conservative workspace and step limits and leave room for localization
   error.
3. Confirm the e-stop, bumper, and Nav2 safety layers.
4. Run `rualite doctor --robot-cmd ...`, then dry-run, then live with small
   motions.
5. Watch the bridge's stderr during the first live runs.
