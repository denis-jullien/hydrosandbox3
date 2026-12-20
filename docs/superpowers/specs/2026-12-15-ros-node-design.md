# The ROS plant node (stage 7): design

Date: 2026-12-15. State: approved (the decisions of Denis are in section 9); built on the branch
`ros-node` (plan `docs/superpowers/plans/2026-12-15-ros-node.md`). Section 11 ("Built") gives
what was built, the gates, the corrections of this text, the calls of the build, the limits and
the open points for Denis, also after the fix wave of the final review and the second fix wave
of 2026-12-16 (the decisions of Denis on the open points 2, 3, 5 and 8 of 11.7).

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
   run repeatable. (Built: the lockstep is met; real time during a sea change is NOT met, and
   the steady gate sea in flight was not measured: gate b of 11.2. Denis accepted "goal 4 not
   met, stated" on 2026-12-16; 11.7 item 2.)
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
  waits. (Built, ruling P19: `Plant.warm()` makes one throwaway step on a copy of the state, and
  the plant node calls it at the end of its start, so the first real step of the process is in
  time; the run does not change.)
- Note 2026-12-20: the command gate has no sequence rule and `ActuatorCommand` has no
  `sequence` (`2026-12-20-command-order-design.md`). Where this document names the command
  sequence, `OLD_SEQUENCE` or a reset after a restart of the stand-in (5.2, 5.3, 11.5), it is
  the state before that change. The sequence of a state (`state_seq`) did not change.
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
  longer than its period. (Built: the core gives the health lines and the note "command stale";
  the plant node counts the late steps, because only the node has a clock.)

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
| `/fcs/sensors/<name>` | `RadarSample` or `Vn300Sample` | out | the rate of the sensor; best effort, depth 1 for a period below 10 ms (built: also the A121 at 380 Hz), reliable else |
| `/fcs/plant/truth` | `PlantTruth` | out | each step |
| `/fcs/actuators/state` | `ActuatorState` | out | each step |
| `/fcs/actuators/command` | `ActuatorCommand` | in | reliable, depth 1 |
| `/fcs/sea` | `SeaTable` | in | latched |
| `/diagnostics` | `diagnostic_msgs/DiagnosticArray` | out | on change, and 1 Hz (built: at most 10 messages per second, a fault at once; ruling P20) |
| `/tf`, `/joint_states` | standard | out | each step (`map` ENU to `base_link` FLU, REP 103) |

- Services: `/fcs/plant/reset`, `/fcs/plant/pause`, `/fcs/plant/step`.
- Parameters: `craft` (a craft file), `speed_ms`, `height_m` (the trim), `realtime_factor`
  (1.0), `mode` (`realtime` or `lockstep`), `command_timeout_s`, `sea_fade_s`, `seed`.
  (Built: `run`, the path of a run file, in place of `craft`, `speed_ms`, `height_m` and
  `seed`: the run file gives the craft, the trim and the seed of the sensor suite. The others
  as written.)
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
  position NED m, quaternion scalar first, body velocity m/s, body rate rad/s) and `SeaTable`
  (built: the four arrays of `hs.Sea.from_table`, `amplitude_m`, `omega_rads`, `toward_rad`,
  `phase_rad`, with its names and conventions, and `depth_m`, NaN for deep water; ruling P11).
  `Vn300Sample` keeps the names and the order of `Vn300Value`, so its quaternion is
  `quaternion_xyzw`, scalar last (ruling P9).
- A status that the sensor model has and the message lacks is never dropped without a word: the
  message carries the status code of the model.

### 5.4 The M7 stand-in node

Proposal: package `hs_m7_standin` in the same `ros/` folder (built: the node `hs_m7_standin` in
the package `hs_plant`, with the plant node and the trim controller). It stands for the M7 in
the loop:

- It makes `MpcState` at the controller rate from `PlantTruth` and `ActuatorState` (the true
  state, until an estimator exists). The map from named values to `x[i]` and from `u[i]` to
  named controls comes from a table of the vessel. Proposal for the firmware: named states in
  `interfaces/vessel/<vessel>.yaml`.
- It turns each `MpcSetpoint` into an `ActuatorCommand`. Built: it sends a command after each
  plant step and after each setpoint. The field `answers_step` is the step of the newest state
  that a setpoint answered, fresh or not, also in fallback (ruling P1), so in lockstep the plant
  goes on only when the controller answered. In fallback the stamp of the command is the time
  of the record (ruling P8), so "command stale" on the plant means that the stand-in itself is
  silent. While no setpoint answered the last state, the stand-in sends that state again for
  each repeat of its step (ruling P14), so a lost first state does not stop a lockstep run.
- A setpoint with `status` not 0 (or another `n_u`) resets the stale timer and counts in the
  row of 5, but it is not used: the stand-in gives the fallback command, as the firmware does
  (`fw/m7-rt/src/main.c` lines 99-113, `fw/common/src/setpoint_monitor.c` lines 15-38 at
  86d15a9; ruling P7).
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
  fade, pause and step, release of samples at `t_available_s`. (Built: pause and step is a test
  of the node, `ros/tests/test_plant_node.py`, because the core has no pause; the release of
  samples at `t_available_s` is a rule of the sensors layer, `Outputs.samples`, and has no test
  in `tests/plant`.)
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
   is 20 ms, the period of the MPC task of the Jailhouse cell (`FCS_MPC_PERIOD_MS`, default 20,
   `fw/a55-mpc/Kconfig` lines 10-13 at 86d15a9). The stand-in warns when the stale limit is less
   than two periods. `tracking_step` has an `interval` argument; how it is used was not read, so
   a 20 ms run with the 50 ms model is a thing to try, not a stated mode.
   (Changed by Denis on 2026-12-16, ruling P18. Before, the default was the sample time of the
   solver export, 50 ms. Why: 50 ms is equal to the M7 stale limit 50 ms, so one late answer
   makes the stand-in go to the fallback; measured in 3 real-time runs of 60 s (11.2, gate a):
   at 50 ms one fall back in 3 runs, at 20 ms none. The solver export (50 ms) and the M7 stale
   limit (50 ms) still do not fit the 20 ms period: the firmware proposal below stays.)
   Note 2026-12-17: the stale limit is now `Run.stale_periods * controller_period_s` (default 2
   periods: 40 ms at 20 ms; 100 ms for the SiFly at 50 ms), a value below 2 is refused, and the
   warning of the stand-in is deleted (controller design `2026-12-16-controller-node-design.md`
   6.1 item 1, decisions Q4 and D5). The SiFly in real time at 50 ms with the real controller:
   no return to the fallback in 9 runs of 60 s, largest interval between fresh setpoints 81.6 to
   98.6 ms (`docs/validation/sifly_loop.md` section 6).

Proposals for the firmware (not built here):
- The period of the MPC task read from the manifest of the export. The stale limit as a number
  of periods (no source for the number; a decision of Denis).
  Note 2026-12-17: built in the stand-in of HS as `Run.stale_periods` (default 2; controller
  design 6.1 item 1); the firmware is not changed.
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

## 11. Built (2026-12-15)

The build of the plan `docs/superpowers/plans/2026-12-15-ros-node.md` (10 tasks) on the branch
`ros-node`, from `main` 7c3f5e9b, then one fix wave after the final review of the branch (the
review findings I1 and I3 to I5, its list "fix before the merge", the Important finding and the
Minors of the task 10 review; rulings P15 to P17), then a second fix wave on 2026-12-16 with the
decisions of Denis on open points 2, 3, 5 and 8 of 11.7 and the two Minors of the re-review of
the fix wave (rulings P18 to P20). The task reports, the reviews and the ledger
(`progress.md`, rulings P1 to P17) are in `~/claude-scratch/2026-12-15/ros-node/sdd-records/`
(not in the repository); the report of the second fix wave is
`.superpowers/sdd/2026-12-15-ros-node/fix2-report.md`. The gate results (JSON and logs) are in
`~/claude-scratch/2026-12-15/ros-node/gate/` (the fix wave: its folder `fix/`; the second fix
wave: `fix2/`). The record of the gates is `docs/validation/plant_node.md`. The gates of task 10
ran on 7420b547 (the digest again on 05c88dff); the gates of the fix wave on 434ccc01 (before)
and 28c42ab2 (after); those of the second fix wave on 93c74f63 (before) and d47fe7be (after).

### 11.1 What is built

- `src/hydrosandbox/plant/` (layer 5 of the import table, no ROS import): `run.py` (`Run`,
  `StateEntry`, `ControlEntry`, `load_run`, `TRUTH_NAMES`), `gate.py` (`CommandMessage`,
  `checked`, `Refusal`), `fade.py` (`joined`, `Fade`), `core.py` (`Plant`, `StepRecord`,
  `Truth`), `standin.py` (`StandIn`, `StateOut`, `STALE_S`, `RECOVER_COUNT`). Also
  `Craft.with_parts` and the public function `rebound_actuators(craft, parts)` that it shares
  with a test helper (`definition/craft.py`; `with_parts` keeps the record of the given axes of
  the source craft, so `hs.load` still refuses a craft with the default axes, ruling W9), and
  the layer-0 module `hydrosandbox._python_file` (the loader of a Python file, shared by
  `project/load.py` and `load_run`).
  Note 2026-12-17: `STALE_S` is deleted; the limit is `Run.stale_periods` x the controller
  period; see the controller design 17.
- The fix wave: `State.__getitem__` (`sim/advance.py`) reads a signal or a body velocity with no
  table (the same floats; 11.2); `Run` refuses a `scale` that is not a finite real number or is
  0; `Plant` refuses a `sea_fade_s` that is not finite or is below 0 with the name of the
  parameter.
- `vessels/minipoc/plant.py`: the run file of the MiniPOC (the test craft; it needs
  `HS_STORE`). It uses the two radars of the craft file and adds a VN-300 part.
- `ros/`: the pixi environment `ros` (ROS 2 Lyrical from robostack, `rmw_zenoh_cpp`); the
  package `hs_interfaces` (`RadarSample`, `Vn300Sample`, `ActuatorCommand`, `ActuatorState`,
  `PlantTruth`, `SeaTable`, the service `Step`); the package `hs_plant` with the plant node
  `hs_plant`, the M7 stand-in node `hs_m7_standin`, the trim controller `hs_trim_controller` and
  `launch/loop.launch.py` (the three nodes in three processes). `MpcState` and `MpcSetpoint` come
  from `product_interfaces` of the firmware checkout, built by colcon into `.cache/ros/` (no file
  written in the firmware folder). `ros/README.md` tells how to build, test and run.
- The gate scripts: `scripts/plant_gate.py` (the core, no ROS; it runs in the two environments)
  and `ros/scripts/loop_gate.py` (the three processes). The ROS half is in `ros/`, because the
  type check of the default environment has no `rclpy`.
- The status "timing" of the plant on `/diagnostics` has also the sums of the wall times (9
  decimals) and the largest step and publication since the message before (task 10: the gates
  need the worst step, and the mean of an interval). Its WARN text is "a step was late since
  the last report" (fix wave).
- The fix wave in the nodes: the stand-in node starts again for a new plant process (ruling
  P15) and writes a warning for a dropped truth; `/fcs/plant/step` refuses a count above
  `MAX_STEPS_PER_CALL` (2000; ruling P16); `ros/README.md` states the restart rules and the QoS
  of each topic.
- The second fix wave (2026-12-16): `Plant.warm()` and its call at the end of the start of the
  plant node (ruling P19); the default `Run.controller_period_s` 0.02 s and the MiniPOC run file
  on that default (ruling P18); the rate limit of `/diagnostics` of the plant node and of the
  stand-in node, `hs_plant/diagnostics.py` (`DiagnosticsPace`, `DIAGNOSTICS_MIN_INTERVAL_NS`,
  `DIAGNOSTICS_PERIOD_NS`; ruling P20); the gates `first-step` of
  `scripts/plant_gate.py` and of `ros/scripts/loop_gate.py`, and `flight --warm --sea` of
  `scripts/plant_gate.py`.
- The wire: an empty `float64[<=3]` is "no value" for the two raw IMU vectors of
  `Vn300Sample`, and NaN for `RadarSample.temperature_c` and for the distance and the amplitude
  of an INVALID radar sample (task 7). A command stamp that is not finite counts as `TOO_OLD`
  (task 3).
- Tests: 65 test functions in `tests/plant` (the mark `plant_run` for the run file of the
  MiniPOC; it skips with no `HS_STORE`), 40 in `ros/tests` (only `pixi run -e ros test-ros` runs
  them). The unit and ROS tests of the stand-in and the loop use the period 50 ms
  (`TEST_PERIOD_S`, a test value) and not the default 20 ms.

### 11.2 The gates

The numbers in short; the record with each run is `docs/validation/plant_node.md`. The MiniPOC
run file (two A121 and a VN-300), step 5 ms; seas: `jonswap225` (the sea of the sensors time
gate, 225 components) and `gate450` (the gate sea of the sea design, 450 components); the fade is
from `gate450` to the same systems with seed 2 (900 components). The brief named a sea of 225
components for the realtime gate; the caller of task 10 asked for the gate sea of the sea design:
the realtime gate uses `gate450`, the core gates report both.

| Gate | Result | Verdict |
| --- | --- | --- |
| Digest (design 7, brief step 1): 480 steps of `Plant` against `sim.advance`, calm, `jonswap225`, `gate450` | 0 of 480 differ in each; control (command + 1e-12): 480 of 480 differ; again after the read fix of the fix wave (28c42ab2): 0 of 480, control 480. The plant gets one command at time 0, so from step 41 the steps are in the "command stale" path (the same command is used). The control changes the truth half of the digest only (no sample on either side) | pass |
| The core (brief step 2): `Plant.step` minus `sim.advance`, medians of 3 rounds of 480 steps (in the "command stale" path, as the digest) | task 10 (7420b547), default environment: +235 us calm (3467 against 3232 us), +231 us `jonswap225`, +234 us `gate450`; `ros`: +232, +254, +239 us; 4.6 to 5.1 % of the 5 ms period; cause: 14 reads through `State.__getitem__` per record, each of which built the whole value table. Fix wave, the same day, before (434ccc01) and after (28c42ab2) the direct read: default +241, +270, +241 us before, +25, +44, +37 us after; `ros` +243, +248, +236 us before, +28, +1, +21 us after (0.0 to 0.9 % of the period). The flights of gate d are bit equal before and after in each environment | no target |
| A step during a sea fade (5.1) | task 10 (7420b547): free `Plant.step` 5120 us against 4301 us with `gate450` alone (+819 us, +19 %; `ros` +835 us), above the 5 ms period; held: +632 us for the 450 more components, +222 us for a new table at each step (103 us of it to make the table). Fix wave, after the read fix (28c42ab2): free `Plant.step` 4895 us during the fade against 4087 us (`ros`: 4917 against 4101 us), 0.08 to 0.10 ms below the 5 ms period; the node adds 0.19 ms of publication and the command callbacks to it (section 4 of the record), so a fade step in the node still does not fit in 5 ms (not run again in the node) | no target; the core step is just below the period, the node step above it |
| a. Real time, calm, 3 x 60 s, period 50 ms (task 10, 7420b547, before the read fix) | 2, 8, 21 late steps of about 12,100; step 3.31 ms + publication 0.19 ms; in flight `Plant.step` 3.55 ms against 3.50 ms in the core (`ros`), so the node adds about 0.48 ms per step to `sim.advance`; the stand-in left the fallback at step 40 in each run and went back to it 1 time in 1 run (44.0 s, out again after 0.195 s). The craft was in flight only for the first 7.1 s of the 60 s. Fix wave, 3 x 20 s (28c42ab2): 2, 5, 6 late of 4065, 0 of 1400 in flight; step 3.27 to 3.28 ms + publication 0.19 ms, in flight 3.33 to 3.34 ms | no pass rule |
| a. Same at the MPC period of the firmware, 20 ms | 6, 12, 13 late steps; left the fallback at step 16, never went back | no pass rule |
| a. The slow first step in the node | 161 to 170 ms in 7 of 9 runs of task 10. It is the first step of the plant process, not of the reset (final review I1): in the core alone the first `Plant.step` of a new process is 156 ms (default) and 163 ms (`ros`), and after `Plant.reset` (78 to 80 ms) the first step is 3.9 to 4.0 ms. The gate called the reset as soon as the node names existed, before the plant had made a step, so the first step of the process fell in the measured epoch. Fix wave: the gate waits for a `PlantTruth` with `step > 0` before the reset; 3 runs of 20 s (calm, 50 ms, 28c42ab2): the largest step 4.87 to 5.01 ms, no slow step. Second fix wave: the warm step (ruling P19, d47fe7be), next row | no pass rule; cause found; removed by the warm step |
| a. The first real step with the warm step (P19; 93c74f63 before, d47fe7be after; run file at 50 ms) | core alone, new process: 151.8 to 152.3 ms (default) and 159.5 to 165.1 ms (`ros`) with no warm step; 3.83 to 3.84 ms and 3.85 to 3.89 ms after `warm` (152 to 163 ms). Node, three processes, factor 1, no reset (`loop_gate.py first-step`): 166.4, 167.8, 180.6 ms with no warm step (3 runs); 4.06, 8.31, 4.14, 4.16, 4.29, 4.29 ms with it (6 runs; the warm step 164 to 357 ms of the start). Flights of the core with and with no warm step, fresh processes, calm and `gate450`, each environment: truth and samples bit equal | no pass rule; the step time is below the 5 ms period in 5 of 6 node runs (the late flag of step 1 was not read) |
| b. Real time, `gate450`, fade at about 20 s, 3 x 60 s (one run with the steady sea and the fade; the brief asked for two cases, 11.4 call 18; task 10, 7420b547, before the read fix, not run again) | 1065, 1078, 1171 late steps of about 12,180. Of these, the fade window (20 to 25 s) has 745, 725, 733 of about 990 (step 4.37 to 4.39 ms against 3.89 ms before) and the window after it (25 to 30 s) 235, 251, 234 of about 1000. Outside these two windows: 85, 102, 204 of about 10,190; before the fade (15 to 20 s): 0, 6, 2 of 1004. The craft leaves the band at 0.3 s and is about 70 m under water from about 12 s (open loop; the core flight with no ROS: +0.3 m at 3 s, +50 m at 10 s, +73 m at 15 s), where a step costs less than in flight (calm: 3.27 against 3.55 ms). So the counts are lower bounds, and no realtime number exists for a craft in flight in the gate sea | FAILED: real time (goal 4) is not kept during a fade; the steady gate sea in flight was not measured. Accepted by Denis on 2026-12-16 ("goal 4 not met, stated"; 11.7 item 2) |
| c. Lockstep, three processes, 2 x (10 s, reset, 10 s) | truth (2000 steps) and samples (3798, 3798, 3999 per run) bit equal; 1.30 to 1.31 sim s per wall s | pass |
| d. The two environments (P10), the core loop with no ROS, 2 s | not bit equal from step 1: position 3.1e-7 m, velocity 2.2e-7 m/s, rate 2.1e-7 rad/s; sample counts, statuses and times equal; radar distance 1.3e-6 m | no pass rule |
| e. Start of the three processes | warm 5.4 and 6.2 s; no kept trim 38.3 s; no Warp kernel 11.2 s; both 44.4 s. Cause: the key of a kept trim holds the code id and the Warp version, and three processes solve the same trim at the same time (+32 s; one alone +1.5 s); the Warp kernel cache is per version (+5 s) | no pass rule; cause found, 59 s of the 103 s not found |
| Open loop (all realtime runs) | the craft leaves its trim height after 7.1 s in calm water and at once in the gate sea, then dives with no fault: the numbers after that are of a craft under water | a limit (open point 1) |

The whole tier on the final tree (2026-12-15): `pixi run test-all` 4372 passed, 1 skipped, 24
xfailed, 0 failed (13 min 6 s; 82 stored results computed again, `pixi.lock` changed);
`pixi run -e ros test-ros` 43 passed; `pixi run lint` clean; `pixi run typecheck` 0 errors after
a fix of two errors in `scripts/plant_gate.py`; `pixi run -e ros typecheck-ros` 0 errors.

The whole tier after the fix wave, one time on 159d6021 (2026-12-15): `pixi run test-all` 4381
passed, 1 skipped, 24 xfailed, 0 failed (12 min 48 s; 82 stored results computed again, because
the code id changed); `pixi run -e ros build-ros` 3 packages; `pixi run -e ros test-ros` 45
passed; `pixi run lint` clean; `pixi run typecheck` and `pixi run -e ros typecheck-ros` 0
errors.

The whole tier after the second fix wave, one time on e434ffc5 (2026-12-16): `pixi run test-all`
4383 passed, 1 skipped, 24 xfailed, 0 failed (12 min 44 s; 82 stored results computed again);
`pixi run -e ros build-ros` 3 packages; `pixi run -e ros test-ros` 48 passed; `pixi run lint`
clean; `pixi run typecheck` and `pixi run -e ros typecheck-ros` 0 errors. No node or router
process stayed alive.

### 11.3 Corrections of this text and of the plan

The build found these faults. The sentences are corrected where they stand (sections 5.2 to
5.4, and the plan).

1. The radars of the MiniPOC craft file are NOT under water. The plan (task 2) and the message
   to Denis said that they are under water at the flight height 0.15 m. The facts file read the
   file z (up) as body z (down). The radars are at body z = -0.2019 m: at the trim they are
   0.262 m above calm water and give MEASURED samples (151 per radar in 100 steps after 0.5 s).
   The run file uses the radars of the craft file (ruling P3). The margin to the start of the
   A121 range window (`start_m` 0.2 m) is only 6 cm (open point 9 of 11.7).
2. A setpoint with `status` not 0 is NOT used. The plan said "used and counted (the firmware does
   the same)". The firmware counts it (`fw/common/src/setpoint_monitor.c` lines 15-38 at 86d15a9
   see only the sequence) but uses it only when `fresh && sp.status == 0 && sp.n_u == N_U`, else
   `fallback_compute` (`fw/m7-rt/src/main.c` lines 99-113). The stand-in does the same (ruling
   P7). The plan text of task 10 that lists "`status != 0` setpoints are used" as a limit is
   wrong for the same reason (corrected in the plan in the fix wave, with the plan text of task 6
   that made `n_u == len(run.controls)` a condition of a fresh setpoint: it is not, 5.4).
3. `answers_step` (ruling P1): the plan said "the fallback answers the newest state", and the
   stand-in node sent a command only after each truth message. Then a fallback command freed
   the plant in lockstep before the controller answered, and a lockstep run depended on wall
   time. Built: `answers_step` is the step of the newest state that a setpoint answered (fresh or
   not), and a command goes out also after each setpoint (5.4).
4. The stamp of a fallback command (ruling P8): the time of the record, not the time of the
   last answered state. Else the gate of the plant refused the fallback 0.2 s after a
   controller stopped (5.4).
5. The quaternion of `Vn300Sample` (ruling P9): the plan asked for "the names of `Vn300Value`"
   and for "scalar first". A field name must tell the truth: `quaternion_xyzw`, scalar last, as
   `Vn300Value`; `PlantTruth` is scalar first (5.3).
6. `SeaTable` (ruling P11): the text listed "height, period, direction, phase". Built: the four
   arrays of `hs.Sea.from_table` and `depth_m` (NaN: deep water); with no depth a sea of finite
   depth could not go on the wire (5.3).
7. The repeat of the state (ruling P14): the first stand-in node published states only after a
   controller subscribed (a gate of the node). That gate could hang a lockstep run and held
   back the fallback with no controller. Built: no gate; the stand-in sends the last state again
   for each repeat of its step until a setpoint for it arrives (5.4).
8. The parameters of the plant node and the package of the stand-in (5.2, 5.4): `run` in place of
   `craft`, `speed_ms`, `height_m`, `seed`; the stand-in is a node of the package `hs_plant`.
9. `ros/README.md` said that with no controller "a plant in real time flies on the trim". It
   steps on the command of the trim, which does not hold the craft (11.2): corrected.
10. The fix wave corrected these sentences of this block: the slow first step "after the reset"
    is the first step of the plant process (11.2, 11.5, 11.7 item 5); the record of gate b gave
    the late counts of the fade windows to the steady gate sea (11.2, 11.7 item 2); "In lockstep
    this does not occur" (`ros/README.md`, `trim_controller.py`) was true only at the start (the
    restart rules, 11.5); section 7 named two core tests that do not exist (corrected there);
    5.1 "Health" did not say that the node counts the late steps.
11. The second fix wave (2026-12-16) changed decision 4 of section 9 on the word of Denis (the
    default period 20 ms in place of 50 ms; the old text is kept there with the date and the
    reason), and the sentences of this block on the slow first step, the rate of
    `/diagnostics`, goal 4 and the open points 2, 3, 5, 8, 17 and 19 (closed in 11.7, with their
    numbers kept).

### 11.4 Calls of the build

Each call: what was chosen, why, and what it costs if it is wrong. "Ruling" means that the
controller of the build decided it; the others are calls of the task that built them, accepted
by the review.

1. P1 `answers_step` is the step of the newest state that a setpoint answered (fresh or not), -1
   before the first; the stand-in node sends a command after each truth message and after each
   setpoint. Why: a lockstep run must be repeatable; the plan text for the fallback broke it.
   Cost if wrong: one rule in `StandIn.command` and one test.
2. P2 the pytest mark `plant_run` is registered in `pyproject.toml` and is in `test-all` (it
   skips with no `HS_STORE`). Cost: one line.
3. P3 the run file uses the radars of the craft file (11.3, item 1). Cost: one edit of the run
   file.
4. P4 the run-file test keeps MEASURED, a mean within 0.01 m and each sample within 5 range
   noises (the words "OK" and "each within 0.05 m" of P3 were wrong for a tracker sensor).
   Cost: none.
5. P5 tasks 3 (gate) and 4 (fade) had one implementer and one review. Cost: a review that mixes
   two briefs.
6. P6 the plant node publishes the return value of `Plant.step()` only when `Plant.ready()` was
   True before the call (a fault record keeps the step number of the record before it); the
   repeat of step 0 while the plant waits carries no samples. Task 8 also added to the docstring
   of `step()` that a call with no step gives back the samples and the health lines of the last
   real step. Cost: lost fault lines on `/diagnostics`.
7. P7 a setpoint with `status` not 0 or another `n_u` counts but is not used (11.3, item 2).
   Cost: one condition.
8. P8 the stamp of a fallback command is the time of the record (11.3, item 4). Cost: one field.
9. P9 `Vn300Sample.quaternion_xyzw` is scalar last (11.3, item 5). Cost: none.
10. P10 the environment `ros` has other versions than the default environment (Warp 1.20.1
    against 1.19.0, Python 3.14.11 against 3.14.10, rhino3dm 9.2.0 against 8.35.0; numpy,
    numba, llvmlite, scipy equal), accepted as a stated limit (`ros/README.md`). A pin
    (solve-group) could move the default lock. Cost if wrong: a flight in ROS differs from the
    default environment in the last digits (measured in 11.2: up to 3.1e-7 m in 2 s); open
    point 6.
11. P11 `SeaTable.depth_m` (11.3, item 6). Cost: one field.
12. P12 `ros/` is out of the type check of the default environment (no `rclpy` there); the task
    `typecheck-ros` checks it in the environment `ros`. Cost: one task line.
13. P13 (accepted notes of task 8): `diagnostics_of(record, late, timing)`; `/joint_states` has
    the joint and flap angles only (the propeller speed is on `/fcs/actuators/state`); the
    message type and the period of a sensor come from an `isinstance` check, and another sensor
    model stops the node at start; a refused command is a log warning (at most one per second),
    not on `/diagnostics`; a refused sea table is a node note on `/diagnostics`; in lockstep the
    wall timer makes no steps. Cost: small edits of the node each.
14. P14 the stand-in sends the last state again for each repeat of its step until a setpoint
    for it arrives; the trim controller answers an equal `t_ns` with the same `state_seq` and
    starts its count again at a lower `t_ns` (11.3, item 7). Cost: one node rule.
15. Task 4: `Fade` refuses at construction a pair of seas above `SEA_ROWS` (1024 components, with
    the weight 1 for both: the worst case) or with different depths (None against a number is
    different), also when the weight of one sea is 0. Not in the text of 5.1. Cost: a fade from
    deep water to a finite depth is refused.
16. Task 5: the first epoch is 0; the age of a command uses the time of the record after the
    step; a call of `step()` with no step gives back the present record with the samples and
    health lines of the last real step. Cost: none found.
17. Task 9: the trim controller starts its count again when `t_ns` does not grow (a lower
    `t_ns`: a reset). With P14 an equal `t_ns` is the same state. Cost: a controller that starts
    in the middle of an epoch counts wrong until a reset (11.5).
18. Task 10: the gates use the gate sea of the sea design (450 components) in place of the
    225-component sea of the brief for the realtime gate, and report both seas for the core
    gates; the fade is between the gate sea and the same systems with seed 2 (900 components,
    below 1024). The brief asked for a realtime case "with the sea" and a case "during a sea
    fade"; the build made one run with the steady gate sea and a fade at about 20 s, and read
    the windows from it. Cost: the steady gate sea has no run of its own (11.2, gate b: only the
    counts outside the fade windows, of a craft under water).
19. Task 10: each realtime gate calls `/fcs/plant/reset` when the three nodes are up and measures
    that epoch (else the start race: the plant steps on the fallback before the controller is
    up, and the controller counts from 0 against a later sequence of the stand-in). Cost: the
    first start of a realtime run is not measured. (Fix wave: the gate also waits for a
    `PlantTruth` with `step > 0` before the reset, so the first step of the plant process is not
    in the measured epoch; 11.2.)
20. Task 10: the status "timing" of the plant gets four more values (11.1). Cost: a reader of
    the old four keys sees four more.
21. P15 (fix wave; final review I4): the stand-in node starts again (a new `StandIn`: no state,
    no setpoint, fallback, command sequence from 0; it forgets the kept messages and the last
    state) when the key (epoch, stamp) of a truth or of an actuator state is below the key of
    the last record used: one plant publisher keeps its order, a reset makes the epoch larger
    and a repeat of step 0 has the same key, so a lower key comes only from a new plant process.
    It writes a warning in the log, and one warning (at most one each second) for a dropped
    truth. Test: `ros/tests/test_loop.py`, a new plant node in a lockstep loop goes on to step
    30 with the command sequence from 0. Cost if wrong: about 10 lines of the node.
22. P16 (fix wave; final review I5): `/fcs/plant/step` refuses a count above
    `MAX_STEPS_PER_CALL` = 2000 (10 s of sim time at 5 ms; no source) with the reason in the
    response, and makes no step. Test: `ros/tests/test_plant_node.py`. Cost if wrong: one
    constant.
23. P17 (fix wave): NOT built, for Denis, because each changes the contract: a refusal of a
    command stamp later than the time of the plant (a rule of the gate); a warm step at the
    start of the plant node (the first step of a process costs about 160 ms); a smaller set of
    public names of `hs.plant` (`checked`, `joined`, `Fade`, `STALE_S`, `RECOVER_COUNT`,
    `Plant.control_names`). Cost: open points 16 to 18 of 11.7. (The warm step was built in
    the second fix wave on the word of Denis: P19. The other two still wait.)
    Note 2026-12-17: `STALE_S` is deleted; the limit is `Run.stale_periods` x the controller
    period; see the controller design 17.
24. Fix wave: `Run` refuses a `scale` that is not a finite real number or is 0 (a control
    scale 0 divided by 0 in the trim controller, a NaN scale gave a fallback with no end and no
    message); `Plant` refuses a bad `sea_fade_s` with the name of the parameter (before: the
    text of `Fade`, field `sea`); the dead guard of `StandIn.setpoint` is deleted (it
    could not be reached). Cost: none found; the two refusals have tests
    (`tests/plant/test_run.py`, `test_core.py`).
25. P18 (second fix wave; decision of Denis, 2026-12-16, as the brief of the wave gives it: the
    default `controller_period_s` of a run file becomes 0.02 s, the MPC period of the firmware):
    the default of `Run.controller_period_s`
    is 0.02 s (`FCS_MPC_PERIOD_MS` of `fw/a55-mpc/Kconfig` at 86d15a9); the MiniPOC run file
    takes the default. The unit tests of the stand-in and the ROS tests keep 50 ms as a stated
    test value (`TEST_PERIOD_S`: their step counts and the test of the warning need it). Why:
    50 ms is equal to the stale limit (one fall back in 3 runs of 60 s; none at 20 ms; 11.2,
    gate a). Cost if wrong: one default and one line of the run file; a run at 20 ms sends 2.5
    times more states, setpoints and commands than at 50 ms (the stand-in map `_sent` grows
    2.5 times faster with a stopped controller, 11.5).
26. P19 (second fix wave; decision of Denis, 2026-12-16, as the brief of the wave gives it: a warm
    step at the start of the plant node that does not change what a run gives): `Plant.warm()` makes one `sim.advance` on `State.copy()` of
    the present state (its own flow state and its own sensor state), with the last accepted
    command (the command of the trim when there is none) and the sea of the next step, and keeps
    nothing; the plant node calls it at the end of `_start`, before its timer, and writes its
    wall time in the log. Not a step on the state and then `reset`: a reset costs 78 ms and
    makes a new state. The engine keeps which state and which preconditioner the device holds
    (`DeviceEngine._load`, `_precondition`): a step of the copy and then of the state gives the
    same bits (measured: flights bit equal, 11.2). Cost if wrong: about 160 ms more at the start
    of the node; a run that changes with the warm step (the tests of `tests/plant/test_core.py`
    and the flight gate would show it).
27. P20 (second fix wave; decision of Denis, 2026-12-16, as the brief of the wave gives it: at
    most 10 messages per second; a change inside the limit is not lost; an ERROR goes out at once;
    the 1 Hz repeat stays; the limit is for the topic, so for each node that publishes on it):
    one class, `DiagnosticsPace` of `hs_plant/diagnostics.py`, with
    `DIAGNOSTICS_MIN_INTERVAL_NS` = 100 ms ("no source, a number of Denis's session of
    2026-12-16"), used by the plant node and by the stand-in node. A change inside 0.1 s of the
    last message of the node is held and goes out with the newest content when the 0.1 s are
    done (the plant: at the next step or timer tick, 5 ms; the stand-in: at the next command or
    at its timer, 10 ms, no source); a record with a fault-kind line goes out at once (the
    stand-in has no ERROR status); a node note of the plant ("sea refused" for a table that is
    not a sea) is kept until a message carries it. Tests: `ros/tests/test_plant_node.py` (the
    class, and the plant in a fast lockstep loop) and `ros/tests/test_loop.py` (the stand-in
    with a test controller whose `status` changes at each state: 296 messages in 1.19 s before,
    the bound of 10 per second after). Cost if wrong: a change that lasts less than 0.1 s is not
    seen on `/diagnostics` (11.5); one module.

### 11.5 Stated limits

- The fallback holds the command of the trim (decision 3 of section 9). No estimator: the stand-in
  passes the true state. The trim controller and the fallback have no feedback: the MiniPOC
  leaves its trim height after about 7 s in calm water and at once in the gate sea, then
  dives with no fault (11.2). A flight with the loop is a test of the loop, not of a control law.
- The place of the VN-300 part of the MiniPOC run file has no source (the place of the sensors
  gate). The A121 and VN-300 values of the real boat are open (the sensors design, section 9).
- The environment `ros` has other versions than the default environment (ruling P10; the table
  of `ros/README.md`; 11.2, gate d).
- The stale test of the stand-in is "more than 50 ms" in whole ns; the firmware is
  `ticks_since_advance >= STALE_TICKS` in ticks of 1 ms (`setpoint_monitor.c` line 33). With no
  new setpoint the stand-in goes to the fallback one plant step (5 ms) later than the firmware.
- Not modelled: the `requested_mode` of the firmware and its contract checks of the peer.
- `MpcSetpoint` has no epoch and `MpcState` has no sequence. A late setpoint of the old epoch
  whose `state_seq` names a state of the new epoch is taken as an answer to that state. In real
  time a controller that starts after the plant counts states from 0 while the stand-in is at a
  later sequence, so its answers name old states until `/fcs/plant/reset`. The firmware
  proposals of section 9 (`seq` in `MpcState`) would remove this.
  Note 2026-12-17: the stand-in now takes the sequence from the step (`record.step //
  period_steps`), and a controller takes it from `t_ns` (controller design 6.1 item 2): in real
  time a controller that starts after the plant names the right states and the stand-in leaves
  the fallback with no reset (`ros/tests/test_loop.py`,
  `test_a_realtime_controller_that_starts_after_step_0_leaves_the_fallback_with_no_reset`). The
  gates of `docs/validation/sifly_loop.md` section 6 start the controller first and reset
  (controller design 5.6), so they do not measure a late start. The epoch of a late setpoint
  (`MpcSetpoint` has no epoch) stays a limit.
- Each of the three processes holds a full simulator and solves the trim (776 MiB of GPU memory
  each with the MiniPOC run file; at a cold start the three trims run at the same time, 11.2,
  gate e).
- `/diagnostics` of the plant: at most 10 messages per second (ruling P20). A change inside
  0.1 s of the last message goes out when the 0.1 s are done, with the newest record: a health
  kind or a note that lasts less than that time (for example one step of "command limited", or
  the note "waits for the answer of step N" of a fast lockstep loop) can be lost; the "timing"
  status still says when a step was late. A fault goes out at once. The `/diagnostics` of the
  stand-in node have the same limit: a mode that lasts less than 0.1 s (for example one
  setpoint with `status` not 0) can be lost.
- The map `_sent` of the stand-in (the states that a setpoint can still answer) has no bound:
  with a stopped controller about 50 entries per second at the default 20 ms (180,000 per
  hour; 20 per second at 50 ms).
- `/joint_states` has no propeller (its speed is on `/fcs/actuators/state`).
- The stand-in node drops a truth message whose actuator state was lost, with a warning in its
  log (at most one each second) and no count; in lockstep the result is a wait.
- Ctrl+C during `load_run` at the start of a node gives a traceback.
- The gate of the plant accepts a command stamp in the future (`now_s < stamp_s`; ruling P17):
  the held command is then never "stale". One command with a large `sequence` makes the gate
  refuse each later command of the epoch (in lockstep the plant waits with no end; in real
  time it holds that command). A reset ends both.
- The first step of each plant process costs about 150 to 165 ms (core alone; 11.2). The plant
  node does it as a warm step at the end of its start (ruling P19), so the start takes that
  time more (164 to 357 ms measured in the node) and the first real step is about 4 ms (8.3 ms
  in 1 of 6 node runs; the step time, with no publication). The warm step is made in the sea of
  the run (or calm water): the first step in a sea that arrives later (a first sea step) was not
  measured. A direct user of `Plant` who does not call `warm` gets the slow first step. A reset costs 78 to 80 ms and its first step about 4 ms; no warm step is made after a
  reset (none is needed).
- The restart rules (`ros/README.md`): a new plant process is found by the stand-in, which
  starts again by itself (ruling P15); the trim controller starts its count again at a lower
  `t_ns`. A new stand-in process starts its command sequence at 0 while the plant holds a
  larger sequence: the plant refuses its commands until `/fcs/plant/reset`. A controller that
  starts, or starts again, after step 0 of an epoch names old states: in real time the
  stand-in stays in the fallback, and in lockstep the plant waits with no end (the plant sends
  again only the record of step 0). After a restart of the stand-in or of the controller, call
  `/fcs/plant/reset`.
  Note 2026-12-17: in real time a controller that starts after step 0 no longer needs the reset
  (the sequence from the step, controller design 6.1 item 2; the note on `MpcSetpoint` above).
  In lockstep, and after a restart of the stand-in, the rule stays.
- A limit of the rule of ruling P15 (the stand-in starts again when the key of a record goes
  back; re-review of the fix wave): a message of the old plant process that is on the way when
  that process stops, and that arrives after the first message of the new process, has a
  larger key than the messages of the new process, so it does not start the stand-in again.
  From the code (not tested, not seen): an old actuator state is kept, and the stand-in drops
  each truth of the new process that arrives before its own actuator state, until the old
  state leaves the store (after 50 newer actuator states, `_KEPT_ACTUATORS`) or the key of the
  new plant passes it; an old truth with no actuator state holds back the truths after it until
  an actuator state with a larger key arrives (never when the old epoch is larger). In that time
  the stand-in sends no state and no command: in lockstep the plant can wait with no end, in
  real time it holds its last command ("command stale"). It needs an old message to arrive
  after a new one, and a new plant process needs some seconds to start (`load_run`). Remedy: a
  restart of the stand-in, or `/fcs/plant/reset` (it helps when the new epoch is then larger
  than the epoch of the old message).
- `/fcs/plant/step` makes at most 2000 steps in one call (ruling P16); in real time all the
  steps of one call use the command that the plant held at the call ("command stale" after
  0.2 s).
- In lockstep each controller instant gives the note "waits for the answer of step N" and then
  clears it: two changes of `/diagnostics` for each controller period (100 per sim second at
  20 ms; the rate limit of P20 sends at most 10 messages per wall second), and
  `command_active` false on the `PlantTruth` of each controller instant.
- A sea change starts at the sim time of its arrival. In lockstep that time depends on the wall
  time, so a lockstep run with a sea change in flight is not repeatable; a latched sea fades in
  from time 0 only when it arrives before the first step. A reset keeps the sea: when a sea
  makes the step fault, publish a new sea, then reset.
- Lockstep after step 0 needs each record, state, setpoint and command to arrive (no repeat;
  reliable publishers with KEEP_LAST). Whether `rmw_zenoh` drops a message of a KEEP_LAST
  publisher under congestion was not checked: a lost message would be a wait with no end.
- An `ActuatorState` with unequal counts of names and values, or a plant of another run file,
  stops the stand-in node with a traceback (`ValueError`, `KeyError`). An exception of
  `sim.advance` in the timer of the plant node stops the node (no reachable case found).

### 11.6 Parked Minors of the reviews

None changes a flight value. The final review of the branch sorted them; the fix wave fixed the
items marked "(fixed)". The other items wait (after the merge, or for the word of Denis). The
re-review of the fix wave found two Minors; the second fix wave fixed both: the in-flight case of
P15 is in 11.5, and `ros/tests/test_loop.py` asserts with a clear text that a command of sequence
0 came after the restart (before: a bare `StopIteration`).

- Task 1: `tests/flight_craft.py:196` tests `body` and `name` by truthiness; the refusal test of
  `with_parts` does not assert `field == "parts"`; the docstring `definition/craft.py:57-60` is
  not clear.
- Task 2: `StateEntry.scale` and `ControlEntry.scale` are not checked (fixed: 11.4, call 24);
  `tests/plant/test_run.py` computes the golden echo width a third time; the words
  "H / cos(pitch)" (0.3 mm); the mark `gpu` on tests that need no device; the docstring of
  `run.py` names the module `hydrosandbox._python_file` where the name of the module of a run
  file is `hs_run_file_<stem>` (fixed). (The docstring of `_python_file.py` names
  `hs.plant.load_run`: that name is right, `hydrosandbox` exports `plant`.)
- Task 3: a stamp in the future is accepted (11.5; ruling P17); no test says that `checked` does
  not read `answers_step` (a test of an absence: no action).
- Task 4: the refusal site of `Fade` points into `fade.py`; the depth rule was not in the text
  (it is in 11.4, call 15: closed); no test of a `length_s` that is not finite (a negative
  `length_s` has a test through `Plant`, `tests/plant/test_core.py`); a test uses
  `A.__class__.regular`; the docstring of `fade.py` names design 5.5 for the fade (fixed: 5.1).
- Task 5 (8 items of `task-5-review.md`): a bad `sea_fade_s` gives the text of `Fade` (fixed);
  the equality test does not compare `velocity_body_ms` and has no sea (the digest gate of 11.2
  covers the sea, but it is a script); `Truth.named()` values not tested; the notes "sea
  refused" pile up while the plant waits; `StepRecord` is not hashable (no caller hashes it: no
  action); numbers of the tests with no origin words; the publish rule (closed: ruling P6);
  "the last accepted command" of the brief (closed: the docstring of `core.py`).
- Task 6: a dead guard (`standin.py:174`; fixed: deleted); `_sent` has no bound (11.5); the
  stale `>` against `>=` (11.5) is not in the docstring; a negative `n_u` from a direct caller
  slices from the end.
- Task 7: `test-ros` on a clean tree fails the first time (run `build-ros` first; the README
  says so); `RadarSample.status` has no named constants; the warning filter of the conftest must
  stay narrow (a note).
- Task 8 (7 items of `task-8-review.md`): no rate limit "on change" (fixed in the second fix
  wave: ruling P20); the node note "sea refused" lives one message; the timing text "the last step was late" (fixed: "a step was late
  since the last report"); no node test of the late count, of `/tf`, `/joint_states`,
  `/fcs/actuators/state` or of the reliable sensor QoS; the depths 10 and 1 of the QoS have no
  origin comment; the 200 Hz wall timer in lockstep (needed: no action); two WARN lines of the
  default zenoh configuration.
- Task 9 (10 items of `task-9-review.md` and one of the re-review): `_MPC_X` and `_MPC_U` copy
  `MAX_STATES` and `MAX_CONTROLS` (fixed: imported); a dropped truth has no log (fixed: a
  warning, ruling P15); the 1 Hz repeat of the stand-in can come at about 2 s; numbers of the
  tests with no origin; `pgrep` over the whole machine in the launch test; the stand-in and the
  controller import `plant_node` for the QoS profiles; a README line of about 170 characters
  (fixed); the floor in the comment at `test_loop.py:213` is 757/797, not 758/798 (the check
  itself is `a == b`: no action); the launch argument `realtime_factor` is more than the brief
  asked (useful, in the README); a commit message with a wrong cause (a note).
- Task 10 (14 items of `task-10-review.md`; all fixed in the fix wave): the cross reference of
  P10, "4.6 to 5.1 %", the largest step 4.955 ms of a calm run, 3.54 to 3.55 ms in flight, the
  source of the free disk value, P6 in full, two plan sentences, the item lists of this section,
  the ledger notes of 11.1, the "command stale" path of the core gates, the half of the digest
  that the control proves, the origins of the numbers of `loop_gate.py`, the measured commits,
  and a clear error in `loop_gate.py` when the state of step 0 did not arrive.
- The final review (14 Minors): fixed: 1 (`with_parts` keeps the record of the given axes), 2
  and 3 (stated, 11.5), 5 (the text drift), 9 (the QoS table of `ros/README.md`), 11 (the
  docstring of `_nodes_up`), 12 (the README says that the node tests fly
  `ros/tests/ros_minipoc.py`), and of 4 the copies of `MAX_STATES` and `MAX_CONTROLS`. Stated,
  not fixed: 7 and 8 (11.5), 10 (11.5 and 11.7 item 21). Waits: the rest of 4 (the rule
  `round(controller_period_s / dt_s)` in two places, "speed for a propeller, else angle" in
  four, `_last_state_answered` next to `StandIn._answered`), 6 (public names: ruling P17, 11.7
  item 18), 13 (no test of the late count of the node or of a command with a stamp in the
  future; a restart of one node has a test now), 14 (open point 7).

### 11.7 Open points for Denis

Items 2, 3, 5, 8, 17 and 19 are CLOSED by the decisions of Denis of 2026-12-16 (each says how).
The numbers of the items do not change.

1. No controller holds the craft. The trim controller and the fallback send the command of the
   trim with no feedback: the MiniPOC leaves its trim height after about 7 s in calm water and
   dives (to about 70 m in 20 s) with no fault, and in the gate sea it leaves the band at once.
   So the realtime numbers after about 7 s are of a craft under water (calm step 3.27 ms against
   3.54 to 3.55 ms in flight, the runs with no slow first step of task 10; 11.2). A test of the loop in flight needs a controller with feedback (for
   example a simple height and pitch controller as the test controller, or the controller node
   of fcs-apps, a non-goal of this design). Your choice.
2. Real time in a sea and during a sea change (goal 4) is NOT met, and the branch says so: a
   merge needs your word that "goal 4 not met, stated" is accepted. What the data says (11.2,
   gate b, task 10 on 7420b547, before the read fix; not run again): during a fade to a second
   sea of 450 components 725 to 745 of about 990 steps are late (the core step during the fade
   was 5.12 ms near the surface; after the read fix 4.90 ms, just below the 5 ms period, but the
   node adds about 0.19 ms of publication and the command callbacks), and
   the 5 s after the fade window have 234 to 251 late of about 1000. Outside these two windows
   85 to 204 of about 10,190 steps are late, and 0 to 6 of 1004 before the fade; but these are
   steps of a craft about 70 m under water (open loop), so they are lower bounds, and the steady
   gate sea in flight was not measured. A run with the steady gate sea alone needs a controller
   that holds the craft (open point 1) to give a number in flight. Ways for the fade (none
   built): one joined table on the device with weights that change (no new table at each step:
   -222 us), a fade with fewer components. The core overhead is now 0.0 to 0.9 % of the period
   (open point 4). Your choice.
   CLOSED 2026-12-16: Denis accepts "goal 4 not met, stated" (section 3, goal 4; 11.2, gate b).
   Note 2026-12-17: the steady gate sea and the fade in flight are measured with the SiFly and
   the real controller (`docs/validation/sifly_loop.md` section 6: late steps 12 to 21 of about
   1000 in the fade window, 0 to 3 in the 5 s after it, 8 to 17 of about 12,000 in the steady
   gate sea). Another craft; no verdict on goal 4 is given there.
3. The controller period 50 ms is equal to the stale limit 50 ms (9.4). Measured in 3 runs of
   60 s at 50 ms: the stand-in went back to the fallback 1 time in 1 run (at 44.0 s, for
   0.195 s). At 20 ms (the MPC period of the firmware): no fall back in 3
   runs. The firmware numbers do not fit together yet; your decision (and the firmware proposal
   of section 9: the stale limit as a count of periods).
   CLOSED 2026-12-16: the default period is 20 ms (ruling P18; section 9, decision 4). The
   firmware proposal "the stale limit as a count of periods" stays (section 9).
4. The core added about 235 us per step to `sim.advance` (232 to 254 us; 4.6 to 5.1 % of the
   5 ms period; 11.2): 14 reads through `State.__getitem__`, each of which built the whole value
   table of the state. Fixed in the fix wave on the word of the final review: a direct read of a
   signal or a body velocity (the same floats; digests 0 of 480; the flights of gate d bit equal
   before and after). Now +1 to +44 us per step. Closed, unless you want the change back.
5. The slow first step (161 to 170 ms in 7 of 9 realtime runs) is the first step of each plant
   process (core alone: 156 ms, 163 ms in `ros`), not a cost of a reset (78 to 80 ms, then a
   first step of about 4 ms). The gate measured it because it called the reset before the plant
   had made a step; with the gate fixed, 3 runs show no slow step (11.2). In real time each plant
   process is late by about 160 ms one time. A warm step at the end of the start of the node
   (one step on a copy of the state, so the first real step is in time) is not built and not
   tested (ruling P17): your choice.
   CLOSED 2026-12-16: the warm step is built (ruling P19): the first real step of the node is
   4.06 to 4.29 ms in 5 of 6 runs and 8.31 ms in 1 (166 to 181 ms with no warm step), and a run
   with the warm step is bit equal to one with none (11.2).
6. The environment `ros` is not bit equal to the default environment (ruling P10; 11.2, gate d:
   up to 3.1e-7 m in 2 s). To keep it: a stated limit. To remove it: pin Warp 1.19.0 (and
   Python) in the environment `ros`, or move the default environment to Warp 1.20.1 (that moves
   the stored results of the tests). Your choice.
7. Each of the three processes holds a full simulator and solves the trim: 776 MiB of GPU memory
   each (2.3 GB), and at a first start with no kept trim the three trims run at the same time
   (38 s to the first step, against 1.5 s for one trim; 11.2, gate e). A light read of a run file
   for the stand-in and the controller (the tables and the command of the trim only) would remove
   both. Your decision.
8. `/diagnostics` "on change" has no rate limit (11.5). A minimum interval between two change
   messages is a decision for you; the code was not changed.
   CLOSED 2026-12-16: at most 10 messages per second, a fault at once, the 1 Hz repeat kept
   (ruling P20, for the plant node and the stand-in node; a change shorter than 0.1 s: 11.5).
9. The radars of the MiniPOC are 0.262 m above calm water at the trim: only 6 cm above the start
   of the A121 range window (`start_m` 0.2 m, a test value with no source). A small loss of
   height puts the water in front of the window.
10. `MpcState` has no sequence and `MpcSetpoint` no epoch (11.5): the firmware proposals of
    section 9 (`seq` in `MpcState`; an epoch or the sequence in `MpcSetpoint`).
11. The map `_sent` of the stand-in has no bound (11.5): a cap (for example the states older than
    `RECOVER_COUNT` periods) needs no physics source; your OK.
12. The rest of the 103 s of the first start of 2026-12-15 was not found (44 s reproduced with
    the two found causes; 11.2, gate e).
13. A consumer must not use the value of an ACQUIRING sample (sensors design 10.5, item 4): the
    messages carry the status code of the model with each value, so a controller can keep the
    rule; confirm it.
14. The disk of this machine had 52 GB free (98 % full) at the start of task 7 (the ledger,
    2026-12-15).
15. The parked Minors of 11.6 that wait: after the merge, or your word.
16. A command stamp in the future (ruling P17): the gate accepts it, and the held command is
    then never "stale"; a controller side that stamps with wall time gives exactly this. A
    refusal of a stamp later than the time of the plant is a rule of the gate (the stand-in
    never sends one). Your decision.
17. A warm step at the start of the plant node (ruling P17; item 5). Your decision.
    CLOSED 2026-12-16: built (ruling P19; item 5).
18. The public names of `hs.plant` (ruling P17): `checked`, `joined`, `Fade`, `STALE_S`,
    `RECOVER_COUNT` (now in `docs/interface.md`) and `Plant.control_names` have no caller outside
    the package and its tests; `StandInNode.standin` has no caller; `FAST_PERIOD_S` of the plant
    node is public and not in `__all__`. A name is hard to take back after the merge: which are
    the interface? Your decision.
    Note 2026-12-17: `STALE_S` is deleted; the limit is `Run.stale_periods` x the controller
    period; see the controller design 17.
    The second fix wave added `Plant.warm` (the plant node calls it) and the module
    `hs_plant.diagnostics` (`DiagnosticsPace`, `DIAGNOSTICS_MIN_INTERVAL_NS`,
    `DIAGNOSTICS_PERIOD_NS`, which moved there from `plant_node`; the two nodes and the tests use
    them).
19. Goal 4 is not met (item 2): a merge with "goal 4 not met, stated" needs your word.
    CLOSED 2026-12-16: accepted (item 2).
20. The restart rules (11.5): a new plant process is handled (ruling P15), but after a restart
    of the stand-in or of the controller the loop needs `/fcs/plant/reset`. Ways (none built):
    the plant sends again the record of each controller instant while it waits in lockstep (not
    only step 0); a `seq` in `MpcState` and an epoch in `MpcSetpoint` (the firmware proposals of
    section 9). Your decision.
    Note 2026-12-17: for real time the late controller is handled by the sequence from the step
    (controller design 6.1 item 2; `ros/tests/test_loop.py`): no reset after a late start of the
    controller. Lockstep and a restart of the stand-in are unchanged. The realtime gates of the
    SiFly with the real controller: `docs/validation/sifly_loop.md` section 6.
21. `rmw_zenoh` under congestion in lockstep (11.5): whether a KEEP_LAST reliable publisher can
    drop a message was not checked; a lost message is a wait with no end. A read of the
    congestion rule of `rmw_zenoh` is the next step; your OK.
