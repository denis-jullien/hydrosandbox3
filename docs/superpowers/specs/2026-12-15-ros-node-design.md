# The ROS plant node (stage 7): design

Date: 2026-12-15. State: draft after the builder check, waits for the approval of Denis.

Words: "plant" is the simulated craft with its sensors. "Proposal" marks a call of the writer that
Denis did not state himself. "Firmware" is `fcs-poc-software`
(`/home/denis/chGit/fcs-poc-software-workspace/fcs-poc-software/`, branch `sifly-ros-sim`).

## 1. Intent

Denis wants to study manoeuvres and to continue the controller work on the SiFly and the POC.
The MiniPOC is a past project and is not a target. The controller must be a ROS node, so that
implementations can be swapped: pycontrol in Python, the generated C code of the firmware, and
later the real board (hardware in the loop). hydrosandbox3 is the plant.

The firmware is in its design phase. This design may propose solutions for its missing parts.
Each such item is marked "proposal for the firmware" and is listed in section 9.

## 2. What exists (facts read on 2026-12-15)

- hydrosandbox3: `sim.advance(state, command, outside=None, sea=sea) -> Outputs`; a run starts
  from `sim.state(trim)` and `sim.command(trim)`; `Outputs.samples` holds
  `Sample(sensor, t_sample_s, t_available_s, value, status, reason)`; `Outputs.health_lines`;
  step 5 ms (`project/solve.json`). Body axes forward, starboard, down; world NED; attitude
  quaternion scalar first, body to NED (`fossen2011`). Crafts: `minipoc` (complete, it flies,
  two `HeightRadar` parts, no `Vn300` part), `kitefoil`, and `poc` (a placeholder: the front
  foil only, a 1 kg body; its file says "Do not read a flight result from this craft"). There
  is no SiFly craft. A craft file says where a sensor is; the sensor models go to
  `hs.build(..., sensors=SensorSuite(...))`. `A121Model` has 10 required settings and no preset.
  A trim needs a recipe for each craft (`trim_problem` with ties, `solve` with pins; see
  `tests/trim_craft.py`). `hs.Sea` has `scaled(f)` and no sum; the Warp engine refuses more
  than `SEA_ROWS = 1024` components.
- Firmware: the M7 (1000 Hz) owns CAN-FD, safety and a fallback; the MPC runs in a Jailhouse
  cell (period 20 ms; the solver export is 20 Hz, a stated disagreement in that repo). The M7
  sends `MpcState` (`n_x`, `t_ns`, `float32 x[32]`) and receives `MpcSetpoint` (`status`,
  `state_seq`, `solve_time_us`, `n_u`, `t_ns`, `float32 u[8]`). The M7 uses the fallback after
  50 ms with no fresh setpoint and needs 5 fresh setpoints to leave it. It has no sensor input,
  no estimator (`N_X 0`) and no real actuator protocol. States are named `x0..x15`. The only
  vessel is `sifly` (controls `elevator_p_cmd`, `elevator_s_cmd`, `shaft_speed`). ROS on Linux
  (`fcs_link_bridge`, Lyrical, `rmw_zenoh`) carries status, telemetry and mode only; a design
  rule says the control loop never goes through Linux.
- Old loop (fcs-sandbox2, branch `ros-sim`): `fcs_simulator_node` with `fcs/sample`,
  `fcs/vn300`, `/clock`, `fcs/actuator_commands`, `/fcs/waves`, `fcs/reset`; a wall timer with a
  real-time factor; a command gate (epoch, sequence, names, finite, age). It is the model for
  the behaviour, not for the names.
- The ROS of the old MiniPOC (`fcs-ros-packages`) is telemetry at 25 Hz with no status and no
  IMU. It is not mirrored.

## 3. Goals, non-goals, anti-goals

Goals:
1. One plant node for any craft. Its topics come from the controls and joints of the craft
   and from the sensor suite of the run file (5.1).
2. A fixed controller contract, the ROS image of `MpcState` and `MpcSetpoint`, so that a
   controller implementation can be swapped with no change in the plant.
3. Each sensor on its own topic, at its own rate, with its status, its sample time and its
   modelled delay.
4. Real time with a sea (the goal Denis stated on 2026-12-12) and a lockstep mode that makes a
   run repeatable.
5. A core without ROS that a CAN layer can use later (software and hardware in the loop).

The test craft: the node is built and tested on the MiniPOC, as a test craft only (Denis,
2026-12-15: "as recommend"). It is the only craft that flies today. Nothing in the node is
shaped for it. The SiFly is the first real target, when its craft file exists.

Non-goals (other projects, in this order after this one):
- The SiFly craft file, from the latest fcs-sandbox2 definition
  (`packages/fcs-vessels/src/fcs_vessels/sifly/`, branch `ros-sim`; Denis: "latest geometry is
  good"). It can run in parallel.
- The adaptation of the controller node in fcs-apps.
- fcs-webgui in the studio, and the rich view topics (panels, vortices, loads).
- The estimator. The CAN layer. The hydraulics. Takeoff from the hull.

Anti-goals:
- A translation layer to the old MiniPOC names, signs or origin.
- ROS imports in `src/hydrosandbox`.
- A second copy of a message that the firmware defines.
- Wave fronts that arrive from far (rejected by Denis on 2026-12-11).
- A step that is skipped to keep real time.

## 4. Approaches

1. **A ROS loop for controller development (chosen).** Plant node, M7 stand-in node, controller
   node. It flies soonest; it tests the control law and later the estimator. It does not test
   the firmware.
2. **Software in the loop with the firmware.** The M7 and cell code built for the PC, the plant
   behind a virtual CAN-FD bus. It tests the real firmware and its timing. It needs the sensor
   and actuator CAN protocol, which is not designed.
3. **Hardware in the loop.** As 2 with the real board.

Denis chose 1, with the controller as a swappable ROS node and hardware in the loop later. The
core of section 5.1 is the part that 2 and 3 use again. A path to the board through
`fcs_link_bridge` is possible for a test mode; it adds a latency that the boat does not have,
and that latency must be stated when it is built.

## 5. The design

```
plant node (hydrosandbox3)
  publishes:  /clock, one topic per sensor, the true state, the actuator state
  subscribes: actuator commands, the sea
      |
M7 stand-in node
  makes the state x (true state passed through, an estimator later)
  applies the fallback rule when the setpoint is stale
      |  MpcState
      v
controller node (swappable)
      |  MpcSetpoint
      v
M7 stand-in -> actuator commands -> plant node
```

### 5.1 The core (no ROS)

A module in `src/hydrosandbox` (proposal: `hydrosandbox.plant`, layer above `sim`). It holds the
logic that does not depend on the transport:

- **Run state**: the simulator, the state, the epoch, the step count, the active sea, the last
  accepted command.
- **Run file** (call of the writer): a small Python file, in the style of a craft file, gives
  the craft, the mesh and solve settings, the sensor suite and the trim recipe (motion, ties,
  pins, speed, height). The run file of the MiniPOC states each A121 and VN-300 setting with
  its origin (datasheet, firmware, or "no source"); the real-boat values stay an open point of
  the sensors design. It adds a `Vn300` part at a stated place, if the craft has none.
- **Start**: the trim of the run file. Takeoff is not modelled. The
  plant waits at t = 0 until the first valid command; it publishes its outputs of t = 0 while it
  waits.
- **Command gate**: a command is accepted when its epoch is the current epoch, its sequence is
  larger than the last one, it names each control of the craft one time, each value is
  finite, and its stamp is not older than `command_timeout` of sim time (the age check of the
  old node). A value outside the limits of a control is clipped by the simulator as today, and the
  gate reports it. When no valid command arrives for `command_timeout` of sim time, the
  controls hold their last value and the core reports "command stale" (the fallback is the job
  of the M7 stand-in, as on the boat).
- **Step**: `sim.advance` one time per plant step (5 ms). Samples leave the core at their
  `t_available_s`, with their `t_sample_s`.
- **Sea change**: a new table replaces the old one with a linear fade of the amplitudes over
  `sea_fade_s`, old down and new up, at each point (the sea design, 2026-12-11, asks for this
  fade). The physics of two faded seas is a sum of linear components; no source says more.
  During the fade the sea of a step is one `Sea.from_table` of the two scaled tables. A change
  is refused, with its reason on `/diagnostics`, when the two tables together have more than
  `SEA_ROWS` (1024) components. The cost of a step during a fade (about two seas) is measured
  and stated (call of the writer).
- **Reset**: back to the trim, epoch + 1, the sea kept, wait for a command.
- **Pause, step**: stop the pacing; advance N steps.
- **Health**: the health lines of each step, the stale command, and "late" when a step takes
  longer than its period.

The core has no clock of its own: the caller asks it to step. So the same core serves real
time, lockstep and tests.

### 5.2 The plant node

Proposal: a `ros/` folder in hydrosandbox3 with an `ament_python` package `hs_plant` and its own
pixi environment (ROS 2 Lyrical from robostack, as the old node; checked: the `ros-sim` lock
of fcs-sandbox2 has Python 3.14.7, `rclpy` 10.0.11 and numpy 2.5.3, inside the numba cap of
numpy below 2.6). That environment must also hold hydrosandbox and its dependencies. The
middleware is `rmw_zenoh` (`ros-lyrical-rmw-zenoh-cpp` is on robostack), as the firmware
bridge, so that the plant can reach the board later (call of the writer). Topic names are
proposals.

| Topic | Type | Direction | Rate, QoS |
| --- | --- | --- | --- |
| `/clock` | `rosgraph_msgs/Clock` | out | each step |
| `/fcs/sensors/<name>` | `RadarSample` or `Vn300Sample` | out | the rate of the sensor; best effort, depth 1 for 400 Hz, reliable else |
| `/fcs/plant/truth` | `PlantTruth` | out | each step |
| `/fcs/actuators/state` | `ActuatorState` | out | each step |
| `/fcs/actuators/command` | `ActuatorCommand` | in | depth 1 |
| `/fcs/sea` | `SeaTable` | in | latched |
| `/diagnostics` | `diagnostic_msgs/DiagnosticArray` | out | on change, and 1 Hz |
| `/tf`, `/joint_states` | standard | out | each step (`map` ENU to `base_link` FLU, REP 103) |

- Services: `/fcs/plant/reset`, `/fcs/plant/pause`, `/fcs/plant/step`.
- Parameters: `craft` (a craft file), `speed_ms`, `height_m` (the trim), `realtime_factor`
  (1.0), `mode` (`realtime` or `lockstep`), `command_timeout_s`, `sea_fade_s`, `seed`.
- **Time**: the plant owns sim time. In `realtime` a steady wall timer with period
  `dt / realtime_factor` steps the core. In `lockstep` the plant runs to the next controller
  instant, publishes, and waits for the `ActuatorCommand` whose field `answers_step` is that
  plant step, then goes on. So lockstep runs per controller step, through the stand-in. A late step in `realtime` makes
  sim time fall behind wall time and is reported; no step is skipped.
- **Axes on the wire**: loop topics use body forward, starboard, down and world NED, as the
  simulator and the old `Vn300.msg`. Only `/tf` uses the ROS axes.

### 5.3 Messages

- `MpcState`, `MpcSetpoint`: used as the firmware defines them
  (`interfaces/product_interfaces/msg/`). The ROS `MpcState` has no sequence number (on the
  board it is in the seqlock wrapper of `links.yaml`), and `MpcSetpoint.state_seq` refers to
  it. Proposal for the firmware: a `seq` field in `MpcState`. Until then the stand-in keeps the
  sequence itself, by the order of the messages.
- Proposal for the firmware (section 9): add there `RadarSample` (stamp of the sample, distance
  m, amplitude, status, saturated), `Vn300Sample` (the fields of `Vn300Value`), `ActuatorCommand`
  (stamp, epoch, sequence, `answers_step`, names, values; units rad and rev/s) and `ActuatorState` (names, positions rad, shaft speeds
  rev/s). The CAN frames and the ROS messages then come from one definition.
- Plant-only messages live in hydrosandbox3 (`hs_interfaces`): `PlantTruth` (epoch, step,
  position NED m, quaternion, body velocity m/s, body rate rad/s) and `SeaTable` (height,
  period, direction, phase per component; the conventions of `hs.Sea.from_table`).
- A status that the sensor model has and the message lacks is never dropped without a word: the
  message carries the status code of the model.

### 5.4 The M7 stand-in node

Proposal: package `hs_m7_standin` in the same `ros/` folder. It stands for the M7 in the loop:

- It makes `MpcState` at the controller rate from `PlantTruth` and `ActuatorState` (the true
  state, until an estimator exists). The map from named values to `x[i]` and from `u[i]` to
  named controls comes from a table of the vessel. Proposal for the firmware: named states in
  `interfaces/vessel/<vessel>.yaml`.
- It turns each `MpcSetpoint` into an `ActuatorCommand`.
- It applies the stale rule of the M7 (50 ms, 5 fresh setpoints to return; the values of
  `fw/m7-rt/Kconfig`) with a stated fallback command (proposal: hold the trim command, because
  the firmware fallback gives zeros today and zeros do not fly a foilborne craft).

### 5.5 The controller node

Not built in this project. For the tests, a trivial controller node answers each `MpcState` with
the trim controls. The contract a real controller must keep: subscribe `MpcState`, publish one
`MpcSetpoint` per state with its `state_seq`.

## 6. Constraints

- `src/hydrosandbox` stays free of ROS (the import boundary test gets the new layer).
- No global state in a module (the station rule).
- Sensors only read: a flight with the node equals a flight with the same commands and no node.
- Commits one line; text in ASD-STE100 style; each number has an origin or "no source".
- Real time: the step of the gate case is about 3 ms of a 5 ms period; the node overhead per
  step must be measured and stated.

## 7. Tests

- The core without ROS: gate (each refusal), stale command, start wait, reset and epoch, sea
  fade, pause and step, release of samples at `t_available_s`.
- Lockstep with the trivial controller: two runs give the same samples and states, bit for bit.
- Real time: a run of 60 s reports its late steps and the overhead of the node per step.
- A flight digest with the node equals the digest of the same commands with no node.

## 8. Left to the builder

The layout of the `ros/` workspace, the pixi environment, the exact message fields beyond the
lists above, the QoS depth values, the launch files, the names of parameters.

## 9. Decisions of Denis on the open points (2026-12-15, "yes") and proposals for the firmware

Decisions for the simulator:
1. **Where the new messages live.** `RadarSample`, `Vn300Sample`, `ActuatorCommand` and
   `ActuatorState` go in `hs_interfaces` of hydrosandbox3 for now. They move to the firmware
   `interfaces/` when the firmware has its sensor design; the move is a package rename in the
   nodes. Nothing is written in the firmware repo without the word of Denis.
2. **Named states.** The run file carries the table from named values to `x[i]` and from `u[i]`
   to named controls, with a scale for each (the units of `u` in the solver export are not
   stated). On the wire a command is in rad and rev/s.
3. **Fallback command.** The stand-in holds the trim command.
4. **Controller rate.** The stand-in takes `controller_period_s` from the run file. Its default
   is the sample time of the solver export (50 ms; the MPC task of the Jailhouse cell is set to
   20 ms in `fw/a55-mpc/Kconfig`, and the M7 stale limit is 50 ms: the three numbers do not fit
   together yet). The stand-in warns when the stale limit is less than two periods.
   `tracking_step` has an `interval` argument; how it is used was not read, so a 20 ms run with
   the 50 ms model is a thing to try, not a stated mode.

Proposals for the firmware (not built here):
- The period of the MPC task read from the manifest of the export. The stale limit as a number
  of periods (no source for the number; a decision of Denis).
- Named states in `interfaces/vessel/<vessel>.yaml`. A `seq` field in `MpcState` (5.3).
- The sensor and actuator messages defined one time in `interfaces/`, for CAN and ROS.
- A real fallback controller (today it gives zeros).

Still open:
- No target craft flies today: the SiFly needs its craft file, and the `poc` file is a
  placeholder. The MiniPOC is the test craft of this project.
- The real-boat A121 and VN-300 values (the sensors design, section 9).

## 10. Calls of the writer after the builder check

The run file (5.1); the age check of a command (5.1); the fade as one joined table with the
1024-component limit (5.1); `rmw_zenoh` (5.2); lockstep per controller step with
`answers_step` (5.2); the sequence kept by the stand-in until the firmware has `seq` (5.3).
