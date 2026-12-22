# ROS plant node

The ROS 2 side of hydrosandbox3 (design `docs/superpowers/specs/2026-12-15-ros-node-design.md`,
section 5). The pixi environment `ros` holds ROS 2 Lyrical from robostack, the middleware
`rmw_zenoh_cpp`, hydrosandbox and its dependencies.

| Folder | Contents |
| --- | --- |
| `src/hs_interfaces` | The messages and the services of the plant (`ament_cmake`) |
| `src/hs_plant` | The nodes (`ament_python`); the list is below the table |
| `src/hs_scene` | The scene of a craft for the web desk (`ament_python`); the list is below the table |
| `tests` | The ROS tests. Only `pixi run -e ros test-ros` runs them |

The files of `src/hs_plant`:

- `convert.py`: records to messages, and messages to inputs of the core.
- `diagnostics.py`: the pace of `/diagnostics` that the two nodes use (ruling P20).
- `plant_node.py`: the plant node, entry point `plant`.
- `standin_node.py`: the M7 stand-in node, entry point `standin`.
- `trim_controller.py`: the trim controller, entry point `trim_controller`.
- `launch/loop.launch.py`: the three nodes (or two, with `controller:=none`).

The files of `src/hs_scene` (live desk design 6.1):

- `build.py`: the scene of a craft file, made by the core with no ROS package and no Warp
  (frames, moving surfaces, meshes with the strip and the ring of each triangle, lattice,
  controls, radars, propellers, display meshes), and the poses of the frames and the surfaces
  for the angles of `/joint_states`.
- `convert.py`: the scene as `hs_interfaces/CraftScene`, and the poses as transforms from
  `base_link_fsd` to `hs/<name>`.
- `thin.py`: the pose gate by sim time and wall time, the batches of the plot channels and the
  count of lost steps.
- `scene_node.py`: the scene node `hs_scene`, entry point `scene`.
- `launch/desk.launch.py`: the scene node and `foxglove_bridge`.

The firmware messages `MpcState` and `MpcSetpoint` come from the package `product_interfaces`
of the firmware checkout. colcon builds it from that folder; it writes its build and install
files in `.cache/ros/`, not in the firmware folder. The variable `FCS_INTERFACES_SRC` gives the
folder (default: the checkout of this machine, `pixi.toml`). To use a different checkout, set it
in the shell:

```sh
FCS_INTERFACES_SRC=/path/to/fcs-poc-software/interfaces/product_interfaces pixi run -e ros build-ros
```

## Build and test

```sh
pixi install -e ros
pixi run -e ros build-ros   # the colcon build into .cache/ros/{build,install,log}
pixi run -e ros test-ros    # build-ros, then pytest -q ros/tests
pixi run -e ros typecheck-ros   # basedpyright on ros/ (ros/pyrightconfig.json), after build-ros
```

The activation of the environment sources `.cache/ros/install/setup.bash`. Before the first
build that file does not exist: pixi gives the warning `Could not find activation scripts` and
goes on (the `ros-sim` branch of fcs-sandbox2 does the same). pixi activates the environment one
time, before the first task, so the overlay of a build is not sourced in the same `pixi run`.
Thus, on a clean tree:

1. Run `pixi run -e ros build-ros` first.
2. Then run `pixi run -e ros test-ros`. If you run `test-ros` first, its build goes well but its
   tests fail with `No module named 'hs_interfaces'`. The second run passes.

Do the same after you add a new package to `ros/src`.

## The zenoh router

The environment sets `RMW_IMPLEMENTATION=rmw_zenoh_cpp` and
`ROS_AUTOMATIC_DISCOVERY_RANGE=LOCALHOST`. With `rmw_zenoh_cpp`, nodes in different processes
find each other only through a router. Start one router before the nodes, in its own terminal:

```sh
pixi run -e ros ros2 run rmw_zenoh_cpp rmw_zenohd
```

The router listens on TCP port 7447 of each network interface (its default configuration).
Stop it with Ctrl+C after the nodes.

The node tests (`ros/tests/test_plant_node.py`, `ros/tests/test_loop.py`) start their own router
for the test session (`ros/tests/conftest.py`): on a free TCP port of 127.0.0.1 that the system
gives, not on 7447, so a router of another session stays apart. The tests connect only to that port
(`ZENOH_CONFIG_OVERRIDE`), and the router stops at the end of the session. The message and the
conversion tests need no router. The node tests fly the run of `ros/tests/ros_minipoc.py` (the
typed MiniPOC of the tests, one radar, no store), not the run file of `vessels/minipoc/`.

## The plant node

```sh
pixi run -e ros ros2 run hs_plant plant --ros-args -p run:=vessels/minipoc/plant.py
```

The parameters are `run` (the path of a run file; necessary), `mode` (`realtime` or `lockstep`),
`realtime_factor` (1.0), `command_timeout_s` (0.2) and `sea_fade_s` (5.0). A run file that is not
valid stops the node at start with the reason. The docstring of `hs_plant/plant_node.py` gives the
topics, the services and the pacing rules. The run file of the MiniPOC needs `HS_STORE`
(`vessels/minipoc/plant.py`). The controller period of a run file is 20 ms when the file gives
none (`Run.controller_period_s`, the MPC period of the firmware). The MiniPOC run file gives
0.05 s (10 steps of 0.005 s), the period of the FS2 controller (`SAMPLE` of FS2 `control.py`).
The run file of the POC (`vessels/poc/plant.py`, POC craft design 6.10) also needs `HS_STORE`:
the folder of a store with the kept section tables of the POC. It gives 0.05 s (5 steps of
0.01 s), the period of the FS2 POC controller (FS2 `fcs_vessels/poc/control.py:45`). It has flown
in the plant node with the FS2 node `fcs_poc_controller` (strategy `lqi`, 25 kt, base line 1.0 m;
lockstep and real time, 2026-12-22, `docs/validation/poc_loop.md`).

The topics and their QoS, for a node that subscribes (`hs_plant/plant_node.py`):

| Topic | Direction of the plant | QoS of the plant |
| --- | --- | --- |
| `/clock` | out | best effort, depth 1 |
| `/fcs/sensors/<sensor name>` | out | best effort, depth 1, for a period below 10 ms (1) |
| `/fcs/sensors/<sensor name>` | out | reliable, depth 10, for a period of 10 ms or more |
| `/fcs/plant/truth`, `/fcs/actuators/state` | out | reliable, depth 10 |
| `/fcs/plant/run` | out | reliable, depth 1, transient local (3) |
| `/diagnostics`, `/tf`, `/joint_states` | out | reliable, depth 10 |
| `/fcs/actuators/command` | in | reliable, depth 1 (only the newest command counts) |
| `/fcs/sea` | in | reliable, depth 1, transient local (2) |

(1) The A121 at 380 Hz and the VN-300 at 400 Hz of the MiniPOC run file. (2) Publish the sea
with a transient-local publisher. (3) `hs_interfaces/PlantRun`: the identity of the run (the run
file, the craft name, its shape and mechanism ids, the mode, the step, the controller period, the
sensors with their periods, the control names), the epoch and the pause state. The live desk added
three fields (2026-12-18): `mesh_id` (the `mesh_id` of the solve of the run; the scene node checks
it), `radar_names` (each A121 of the sensor suite, in the order of the suite) and
`radar_half_angle_rad` (one for each radar name: the half angle of the cone of the core,
`Footprint.half_angle_deg` in rad; the desk draws the range cones with it). The plant
publishes it at the end of its start, after each reset and after each change of the pause; not
for each step. A reader that starts later gets the last message (subscribe transient local).

A step gives up to two VN-300 samples, and in lockstep the plant sends the steps of one
controller period at once (8 VN-300 samples at 20 ms, 20 at 50 ms). So a subscriber of a fast
sensor needs a deep queue: the loop test uses best effort with depth 10000
(`ros/tests/test_loop.py`).

- The first step of a process costs about 150 to 165 ms. The node makes it as a warm step at the
  end of its start (`Plant.warm`: one step on a copy of the state, the run does not change), so
  the start is that much longer and the first real step takes about 4 ms (measured on
  2026-12-16: 4.06 to 4.29 ms in 5 of 6 runs, 8.31 ms in 1; `docs/validation/plant_node.md`).
  The log of the node gives the time of the warm step. A reset costs about 78 ms and its first
  step about 4 ms.
- While the plant is paused, it sends its newest `map` to `base_link` on `/tf` again each 1 s of
  wall time (`POSE_REPEAT_S`, no source), so a page that connects in a pause draws the boat;
  after a reset it is the new pose.
- `/diagnostics` of the plant: at most 10 messages per second. A change inside 0.1 s of the last
  message goes out when the 0.1 s are done, with the newest record (a change that lasts less
  can thus not be seen); a fault (ERROR) goes out at once; with no change, one message per
  second.
- `/fcs/plant/step` (only while paused) refuses a count above 2000 steps (10 s of sim time at
  5 ms; no source) with the reason in the response: the steps of one call run in one callback,
  so the node reads no pause, reset or command until the call ends. In real time all the steps
  of one call use the command that the plant held at the call (after 0.2 s, "command stale").
- A sea change starts at the sim time of its arrival. In lockstep that time depends on the wall
  time, so a lockstep run with a sea change in flight is not repeatable; a latched sea fades in
  from time 0 only when it arrives before the first step. A reset keeps the sea. When a sea makes
  the step fault, publish a new sea, then call `/fcs/plant/reset`.
- In lockstep each controller instant gives the note "waits for the answer of step N" (WARN on
  `/diagnostics`) and then clears it: two changes of `/diagnostics` for each controller period
  (at most 10 messages per second go out), and `command_active` is false on the `PlantTruth` of
  each controller instant.

## The closed loop

```sh
pixi run -e ros ros2 launch hs_plant loop.launch.py run:=vessels/minipoc/plant.py
pixi run -e ros ros2 launch hs_plant loop.launch.py run:=vessels/sifly/plant.py
```

The run file of the SiFly (`vessels/sifly/plant.py`, SiFly design 5.11) also needs `HS_STORE`:
the folder of a store with the kept drag tables of the SiFly. It gives the controller period
50 ms (10 steps of 5 ms) and the default `stale_periods` 2, so its stale limit is 100 ms.
`ros/scripts/loop_gate.py loop --run
vessels/sifly/plant.py --seconds 10` is the lockstep run of the record `docs/validation/sifly.md`.

The launch file starts three nodes, each in its own process: the plant node, the M7 stand-in
node `hs_m7_standin` and the trim controller `hs_trim_controller`. All three load the run file of
the argument `run`. The arguments `mode` (`realtime` or `lockstep`) and `realtime_factor` go to
the plant node. The argument `controller` (ROS controller design 5.6) is `trim` (default: the
trim controller) or `none` (the plant and the stand-in only: a controller of its own process
takes the place of the trim controller) or `direct` (the plant node only: no stand-in and no trim
controller; see "The direct loop" below). Any other value of `controller` stops the launch with
the reason, before a node starts. The launch file starts no zenoh router: start one before it
(above).

The direct loop: the controller node of fcs-sandbox2 (FS2) writes `/fcs/actuators/command`
itself, so the launch starts the plant node only. Use the same router as above (terminal 1):

```sh
# Terminal 2, HS root: the plant node only
pixi run -e ros ros2 launch hs_plant loop.launch.py run:=vessels/sifly/plant.py controller:=direct [mode:=lockstep]
# Terminal 3, FS2 root (branch hs3-contract): the controller node
RMW_IMPLEMENTATION=rmw_zenoh_cpp JAX_PLATFORMS=cpu pixi run --locked -e ros ros2 run fcs_controller_node sifly --ros-args -p strategy:=tracking
```

The POC in the direct loop: the same, with its run file and its node. `strategy:=lqi` is
necessary (the default of the FS2 POC, `mpc`, is refused on the HS plant):

```sh
# Terminal 2, HS root: the plant node only
HS_STORE=<store with the POC tables> pixi run -e ros ros2 launch hs_plant loop.launch.py run:=vessels/poc/plant.py controller:=direct [mode:=lockstep]
# Terminal 3, FS2 root (branch hs3-contract): the controller node
RMW_IMPLEMENTATION=rmw_zenoh_cpp JAX_PLATFORMS=cpu pixi run --locked -e ros ros2 run fcs_controller_node poc --ros-args -p strategy:=lqi
```

- Start in any order, in lockstep and in real time: the plant waits at step 0 for the first
  command and sends the record of step 0 again while it waits. When the node is ready, it
  answers that record and the loop goes on.
- The prefix is necessary. The FS2 environment does not set `RMW_IMPLEMENTATION`
  (`pixi run -e ros printenv RMW_IMPLEMENTATION` in FS2 prints nothing, 2026-12-20), so with no
  prefix ROS uses its default transport, not zenoh, and the node does not join the router.
  `JAX_PLATFORMS=cpu` keeps the node off the shared GPU.
- The restart rules of the direct loop (flown 2026-12-20, `runs/restart_*` of the command order
  work; record 7.5 of `docs/validation/live_desk.md`):
  - A new controller node while the plant runs (for example a stop, an edit and a start, or
    another `strategy`): no call is necessary. A command has no sequence number (command order
    design, 2026-12-20), so the plant accepts the first command of the new node.
    - Real time: the plant holds the last command of the old node (`command_active` false; the
      note "command stale" after 0.2 s, from the code) until the first command of the new node.
      It accepted that command at once (0.00 s after it, 2 runs, 0 lines "command refused").
    - Lockstep: the plant waits at the step after the last answer and sends the record of that
      step again each second (the first time 1 to 2 s after the wait starts, from the code).
      The new node answers that record and the run goes on from that step: first command 0.87
      and 0.89 s after the node was ready, accepted 0.01 s later (2 runs, 0 lines "command
      refused").
    - The strategy of the new node starts new (its observer and its first solve) from the state
      of the flight at that instant. In these runs the height was 0.1807 to 0.2045 m with the
      new node, last 0.2000 m (the first node from the trim: 0.1804 to 0.2001 m). No source for
      a bound.
    - To start the craft again from the trim, call `/fcs/plant/reset` (the reset chip of the
      desk page, or from the FS2 root `RMW_IMPLEMENTATION=rmw_zenoh_cpp pixi run --locked -e
      ros ros2 service call /fcs/plant/reset std_srvs/srv/Trigger`; the HS environment has no
      `ros2 service`).
  - Two nodes at one time are not refused: the plant takes each command that arrives.
  - A plant with another run file (another step, controller period or control names) than the
    first run of the node: the node keeps its first link and writes the error "The plant run
    changed ... start the controller again"; its commands do not agree with the new plant. Start
    a new node (read from the code, `fcs_apps/ros/controller.py`; not flown).
  - A new plant process with the same run file: its (epoch, stamp) goes back, so the node
    starts its link again by itself (the test `test_a_new_plant_process_is_flown` of
    `PlantLink`; not flown in a loop).
- The node runs from the FS2 branch `hs3-contract`, which is local and not pushed (2026-12-20).
  The same is true for `ros/scripts/vessel_loop_gate.py --loop direct` and record 7 of
  `docs/validation/live_desk.md`.

Limit: no fallback. When the controller stops, the plant flies its last command. The build of
the HS overlay (`pixi run -e ros build-ros`) also builds the FS2 package `fcs_interfaces` from
`FCS_APPS_INTERFACES_SRC` (the message `ControllerStep` of the desk bridge). Its default is the
FS2 checkout `${FCS_SANDBOX2:-/home/denis/chGit/fcs-sandbox2}`, so HS builds the messages from
the branch that this checkout has, and the node runs from `hs3-contract`. They agree only while
`fcs_interfaces` is the same on the two branches (it is on 2026-12-20). A `build-ros` from
another checkout than the last build needs the folder `.cache/ros/build/fcs_interfaces` removed
first: its CMake cache keeps the source folder. The gate scripts set `FCS_SANDBOX2` to the FS2
worktree to start the node; do not run `build-ros` with that value unless you want that source.

The loop with an outside controller: three terminals (ROS controller design 5.6):

```sh
# Terminal 1, HS root: the router
pixi run -e ros ros2 run rmw_zenoh_cpp rmw_zenohd
# Terminal 2, HS root: the plant and the stand-in, no trim controller
pixi run -e ros ros2 launch hs_plant loop.launch.py run:=vessels/sifly/plant.py controller:=none [mode:=lockstep]
# Terminal 3, fcs-sandbox2 root: the adapter (built by the controller plan, Task 6)
RMW_IMPLEMENTATION=rmw_zenoh_cpp JAX_PLATFORMS=cpu pixi run --locked -e ros ros2 run fcs_controller_node sifly_contract
```

- Lockstep: start in any order. The plant waits at step 0 for an answer, and the stand-in sends
  the state of step 0 again for each repeat of step 0 (ruling P14). When the controller is ready
  it answers that state, and the loop goes on. No reset is necessary.
- Real time: start the controller first and wait for "ready" on `/diagnostics`; then launch the
  plant and the stand-in. If the controller was not ready before the plant, call
  `/fcs/plant/reset` after "ready" (the restart rules below).
- The setpoints: no HS node publishes `/fcs/controller/setpoint` (only the gate
  `ros/scripts/vessel_loop_gate.py` does). So these three terminals fly the default setpoint of
  the FS2 node: height 0.20 m, turn rate 0 and the surge 6.0 m/s, which is 1.67e-3 m/s above the
  trim surge of the run file (5.99833 m/s; ROS controller design 17.3 items 1 and 9). To fly the
  trim's own surge, publish the setpoint from a fourth terminal (HS root; the message
  `hs_interfaces/msg/TrackingSetpoint`, QoS reliable, transient local, depth 1, as the gate; it
  publishes at 1 Hz until you stop it; this command was not run; its surge is the trim surge of
  record `docs/validation/sifly_loop.md` section 3, and the gate publishes the value of its own
  trim, which differs in the 7th digit):

```sh
pixi run -e ros ros2 topic pub --qos-reliability reliable --qos-durability transient_local \
  --qos-depth 1 /fcs/controller/setpoint hs_interfaces/msg/TrackingSetpoint \
  "{height_m: 0.2, turn_rate_rads: 0.0, surge_ms: 5.998328570959138}"
```

- The stand-in node (design 5.4) makes the `MpcState` of each controller instant from
  `/fcs/plant/truth` and `/fcs/actuators/state`, takes the `MpcSetpoint` of the controller, and
  publishes an `ActuatorCommand` after each plant step and after each setpoint. The rules are
  those of `hydrosandbox.plant.StandIn`: the stale limit `Run.stale_periods` (2)
  controller periods, 5 fresh setpoints to leave the fallback, the command of the trim as the
  fallback. With no controller it sends the fallback command after each record, so a plant in
  real time steps on the command of the trim. That command does not hold the craft: the trim
  controller and the fallback have no feedback. With the trim of 2026-12-15 (body origin at
  0.15 m, pitch -0.05 rad) the MiniPOC left its trim height (by more than 0.05 m) after about 7 s
  in calm water and at once in the gate sea, then dived (measured 2026-12-15,
  `docs/validation/plant_node.md`). With the trim of the run file of 2026-12-20 (body origin at
  0.065 m, pitch 0, controller period 0.05 s) it leaves the band of its body origin at 6.0 s in
  calm water (one `loop_gate.py realtime` flight, 2026-12-20, `docs/validation/minipoc_loop.md`
  section 8). While the plant waits at
  step 0 with no answer, the stand-in sends the same state again for each repeat of step 0, so a
  controller that starts later still gets the first state. A state entry `"<control>.applied"`
  is the command of the step that made the record (`StepRecord.command`; the command of the
  trim at step 0). It comes to the stand-in on `PlantTruth` (`command_names`,
  `command_values`). In lockstep the state of instant n + 1 has the command that answers state
  n, and the command of the trim while the stand-in is in the fallback; in real time, the
  command of the last step of the interval (ROS controller design 6.1 item 3).
- The trim controller (design 5.5) answers each `MpcState` with one `MpcSetpoint`: the command
  of the trim in the order and the scale of `run.controls`, `status` 0. It is the example of the
  contract. A real controller replaces it: subscribe `/fcs/mpc/state` and publish one
  `/fcs/mpc/setpoint` for each state, with its `state_seq`.
- The sequence of a state (ROS controller design 6.1 item 2): the `MpcState` has no sequence
  (design 5.3). The stand-in gives each state the index of its controller instant in the epoch
  (`step // period_steps`), and a controller computes the same number from the `t_ns` of the
  state and the controller period of the run file: `state_seq = round(t_ns / period_ns)`. Do
  not count the states: a state that the stand-in drops or the transport loses makes a gap in
  the sequence, and a counting controller is then one behind for the rest of the epoch, with
  no error (the stand-in takes each of its answers as the answer to an older state). The same
  `t_ns` is the same state sent again: it gets the same `state_seq`. After a reset the time of
  the plant starts again at 0, and so does the sequence.
- The restart rules (one process stops and starts again while the others run):
  - A new plant process: it starts at epoch 0 and time 0, so the key (epoch, stamp) of its
    messages goes back. The stand-in starts again by itself (a new state of its rule, the
    fallback) and writes a warning in its log (ruling P15). The
    time of the plant starts at 0 again, so the controller gives the sequence from 0 again. No
    call is necessary.
    A limit: a message of the old plant process that arrives after the first message of the new
    one makes the stand-in drop or hold back the truths of the new process (in lockstep a wait
    with no end; design 11.5). Then restart the stand-in, or call `/fcs/plant/reset`.
  - A new stand-in process (from the code, not flown): a command has no sequence number
    (2026-12-20), so the plant does not refuse its commands. In real time the plant takes its
    commands at once. They are the fallback (the command of the trim) until the controller gave
    5 answers.
    In lockstep the plant sends the record that it waits on again each second, the new stand-in
    sends the state of that record, and the plant goes on when the controller answered it. The
    fallback has no feedback and does not hold the craft (above): call `/fcs/plant/reset` to
    start again from the trim.
  - A new controller process, or a controller that starts after step 0 of an epoch: it gives
    the sequence from `t_ns`, so its answers name the right states. In real time the stand-in
    leaves the fallback after 5 answers with no reset. But until then the plant flew the command
    of the trim with no feedback, which does not hold the craft (above), so the craft can be far
    from the trim: call `/fcs/plant/reset` after the controller is up (or "ready"). In lockstep
    the plant sends the record that it waits on again each second (step 0, and from 2026-12-20
    a later step also), and the stand-in sends the state of that record again while it has no
    answer. So a controller that starts while the plant waits gets that state (at step 0:
    flown; at a later step: from the code, not flown).
  - The stand-in drops a truth whose actuator state did not come, with a warning in its log (at
    most one each second).
- The diagnostics of the stand-in are on `/diagnostics`: `hs_m7_standin: mode` (fallback or
  setpoints used). It goes out when the mode
  or the epoch changes, with the same limit as those of the plant: at most 10 messages per
  second, the newest state when the limit allows, one message per second with no change.

Each process makes its own simulator and its own trim, and holds its own GPU memory. Measured
on 2026-12-15 with the MiniPOC run file (`docs/validation/plant_node.md`): 776 MiB of GPU memory
for each process (2.3 GB for the three); from `ros2 launch` to the first step 5 to 6 s. The
first start is longer when the store (`HS_STORE`) has no kept trim for this code and this Warp
version: the key of a kept trim holds the code id (all `.py` files of `src/hydrosandbox`) and
the Warp version, so this occurs at the first start in the environment `ros` and after each
change of the source of the package. Then each of the three processes solves the same trim at
the same time on the GPU: 38 s to the first step (1.5 s for one process alone). With no kernel
in the Warp kernel cache of that Warp version, the three processes also compile the kernels:
11 s; the two together 44 s. The 103 s of the first start of 2026-12-15 had the two causes; the
rest of that time was not found.

## The scene node

The scene node `hs_scene` (live desk design 6.1) holds the core and one craft file. It makes no
simulator and uses no GPU (the scene needs a mesh, and a mesh needs only the solve of the file).

```sh
pixi run -e ros ros2 run hs_scene scene --ros-args -p craft:=vessels/minipoc/minipoc.py
pixi run -e ros ros2 launch hs_scene desk.launch.py craft:=vessels/minipoc/minipoc.py
```

Parameters: `craft` (necessary) and `params` (a set of the params file beside the craft file;
empty: the set in use, or the written values). The run files of the plant load their craft file
with the written values (`params={}`). A craft file that the core refuses stops the node at start
with the reason and the exit code 1.

| Topic | Way | QoS | Contents |
| --- | --- | --- | --- |
| `/fcs/scene` | out | reliable, transient local, depth 1 | `CraftScene`, one time at the start |
| `/tf_static` | out | `StaticTransformBroadcaster` | `base_link` (FLU) to `base_link_fsd` (FSD): 180 deg about x |
| `/tf` | out | reliable, depth 10 | `base_link_fsd` to `hs/<name>` for each frame and moving surface: the whole pose from `base_link_fsd`, stamp of the joint state |
| `/diagnostics` | out | reliable, depth 10 | the status `hs_scene` |
| `/joint_states` | in | reliable, depth 50 | the angles of the plant (or of a real boat) |
| `/fcs/plant/run` | in | reliable, transient local, depth 1 | the ids of the plant run |

- `/tf`: at most one set each 20 ms of sim time (the stamps of `/joint_states`; `thin.py`, no
  source). There is no limit by wall time. A stamp that goes back (a reset, a new plant process)
  and a new epoch on `/fcs/plant/run` start the thinning again: the next joint state is sent.
  When no set went out for 1 s of wall time (no source; ruling R-T8), the newest set goes out
  again with its stamp unchanged: a page that connects while the plant waits at step 0 or is
  paused gets each `hs/<name>` frame in 1 s.
- A name of `/joint_states` that the craft does not have, a value that is not finite and a value
  that the core refuses are left out; a thing with no value is at 0. A joint state whose count of
  names and of positions differ is not used. The node does not stop: the status is WARN and
  names them.
- The id check: the shape id, the mechanism id and the mesh id of each `PlantRun` against those
  of the scene. When one differs the status is ERROR and its message names the id of the scene
  and the id of the plant. The mesh id is of the solve only: a set of values that changes the
  geometry moves the shape id (measured on the small test craft with `twist_deg`). The VN-300
  that the MiniPOC run file adds (`craft.with_parts`) moves no id. With no `PlantRun` the status
  is OK and says that the ids are not checked (a real boat has no plant run).
- `/diagnostics` has the pace of the plant (ruling P20): an ERROR at once, another change at most
  10 times per second, one message per second with no change.

The launch file `desk.launch.py` starts the scene node and `foxglove_bridge` 3.6, each in its own
process, and no zenoh router. Arguments: `craft`, `params`, `bridge_port` (default 8865, the
default URL of the page), `bridge_address` (default 127.0.0.1, this machine only; no source) and
`assets`. `assets` is the list of file URIs that the bridge serves to the page (the display
meshes), separated by commas; empty (default) takes the display meshes of the craft file. The
bridge takes them as `asset_uri_allowlist` (regular expressions; each URI matches only itself).
Checked 2026-12-18 with the MiniPOC: the bridge serves `hull.glb` (8 954 348 bytes) and refuses
`minipoc.py`; with a craft with no display mesh it refuses all files. When the scene node or the
bridge ends, the launch ends (ruling R-T12a).

`hs desk <craft file>` (environment `studio`; `README.md`, "The live desk") starts this launch
file with `craft` and `bridge_port` only, in a new process group, and serves the page
`desk/web`. With its default layout and the MiniPOC loop the page subscribed through the bridge
to `/fcs/scene`, `/tf`, `/fcs/plant/run`, `/diagnostics`, `/joint_states`, the three sensor
topics, `/fcs/actuators/command` and `/fcs/actuators/state` (measured 2026-12-18,
`docs/validation/live_desk.md` section 4); the reset chip calls `/fcs/plant/reset`. The page
subscribes to a topic only while a part of the page uses it. For a bridge address other than
127.0.0.1, give `hs desk <craft file> --bridge-address 0.0.0.0` (the only other value). The page
of `hs desk` stays at 127.0.0.1: for a page on another machine, serve `desk/web/build` from this
machine with a file server and open it with `?port=<bridge port>` (the page connects to the
bridge at the host of its own URL, `url.ts`; not tried).

## The environment `ros` and the default environment

pixi solves the environment `ros` apart from the default environment, so some versions differ
(ruling P10 of the build, a stated limit; 2026-12-15):

| Package | default | `ros` |
| --- | --- | --- |
| python | 3.14.10 | 3.14.11 |
| warp-lang | 1.19.0 | 1.20.1 |
| rhino3dm | 8.35.0 | 9.2.0 |
| numpy, numba, llvmlite, scipy, libigl, cadquery-ocp-novtk | equal | equal |

So a flight in the environment `ros` is not bit equal to the same flight in the default
environment. Measured on the closed loop of the core with no ROS (MiniPOC run file, 2 s): the
true state differs from the first step, by up to 3.1e-7 m in position and 2.2e-7 m/s in velocity
at 2 s; the sample counts and statuses are equal (`docs/validation/plant_node.md`). A kept trim
of one environment does not serve the other (the Warp version is in its key).

## The gates

`scripts/plant_gate.py` measures the core with no ROS (the digest against `sim.advance`, the time
of a step, the cost of a sea fade, a reset, the flight of the two environments, one `load_run`).
`ros/scripts/loop_gate.py` measures the three processes of `loop.launch.py` (real time, lockstep,
the start). The docstrings give the commands; the results of 2026-12-15 are in
`docs/validation/plant_node.md`.

`ros/scripts/vessel_loop_gate.py` flies the plant of a named vessel
(`--vessel sifly`, `--vessel minipoc` or `--vessel poc`, necessary; `--run` defaults to the run
file of the vessel) with a controller node of fcs-sandbox2 (branch `hs3-contract`; ROS controller design
6.3, 8.3 and 9; MiniPOC loop design 5.5). The height setpoint and the height band are at the
controller point of the run file (`Run.controller_point_m`; the MiniPOC: the FS2 model origin,
0.20 m above the water at the trim; the POC: the FS2 model origin,
2.72875 m above the water at the trim); the results also give the height of the body origin (the
HS body origin of the MiniPOC: transom, base line; not the lowest point of the hull when the
pitch is not 0). The touch of the water stays on the body origin: with the bow down, the bow
touches the water first and the gate does not see it. For the SiFly the
point is the body origin, and the numbers are the same as before. The contract loop (the
default `--loop contract`) is for the SiFly only (`fcs_sifly_contract`). It starts
everything itself: a zenoh router, the setpoint (the trim of the run file) on
`/fcs/controller/setpoint`, the node as a subprocess of the FS2 environment `ros` (an
environment with no HS pixi activation; the log gives the removed names), the wait for "ready"
and for the log line of the setpoint of the node, then `loop.launch.py controller:=none` in
lockstep, the reset, and the measured epoch. The gate `first-loop` gives each of the five items
of the success rule of design 8.3 with its numbers and the verdict; the gate `compare` says if
two results are bit equal. The gate `realtime` (design 9, gates a and b) flies `--seconds` of
sim time in real time (factor 1) after the reset, in calm water or in a sea of
`scripts/plant_gate.py` (`--sea gate450`), with a fade to the sea `other450` at `--change-at T`;
it gives the late steps of the plant, the answer times of the controller against the stale
limit, the stand-in modes, the height and pitch, the health lines of the plant and the CPU of
each process. The answer of state 0 (the start of the strategy) is given apart from the
answers after it, at the gate and by `solve_time_us` of the node. "In flight" is true only for a
whole epoch (the end by sim time, no state missing, no plant fault), false on a touch of the
water, else "unknown". It writes the raw messages first; `realtime-again` makes the analysis
again from them (a raw file with no `ended_by`, from 9d743c33, ends by "sim time" when the kept
plant time reaches `--seconds`). The gate `start` (design 9, gate e) gives the start times: the node to "ready", the launch
to the first step, and to the first "setpoints used" of the stand-in; `--cache-dir <empty
folder>` makes the node build its solver and terminal set. The gate needs the FS2 checkout in
`FCS_SANDBOX2` (default `/home/denis/chGit/fcs-sandbox2`) and `HS_STORE` (the SiFly store), so it
is not in `test-ros`:

```sh
FCS_SANDBOX2=<FS2 checkout> HS_STORE=<SiFly store> \
  systemd-run --user --scope -q -p MemoryMax=16G -p MemorySwapMax=0 \
  pixi run -e ros python ros/scripts/vessel_loop_gate.py first-loop --vessel sifly \
  --folder <folder> --agreement "<commit>: <count> passed"
# the same prefix, then one of:
  ... vessel_loop_gate.py realtime --vessel sifly --folder <folder> --label <label> \
      [--sea gate450] [--change-at 20]
  ... vessel_loop_gate.py start --vessel sifly --folder <folder> --label <label> \
      [--cache-dir <empty folder>]
pixi run -e ros python ros/scripts/vessel_loop_gate.py compare <a.json> <b.json> \
  --vessel <vessel> --folder <folder>
pixi run -e ros python ros/scripts/vessel_loop_gate.py realtime-again <raw.json> \
  --vessel <vessel> --folder <folder>
```

With `--loop direct` the gates `first-loop` and `realtime` fly the direct loop: no stand-in,
`loop.launch.py controller:=direct`, and the FS2 full node of the vessel (`fcs_sifly_controller`,
`fcs_minipoc_controller` or `fcs_poc_controller`) with `--strategy`: each vessel names its
strategies and the first is the default (SiFly and MiniPOC: `tracking`, then `lqi`; POC: `lqi`
only, with the direct loop only), and the setpoint of
the trim as its parameters (`height` at the controller point). `--set NAME=VALUE@T`
(repeatable) sets the double parameter NAME of the node to VALUE at sim time T of epoch 1,
through its service `/<node>/set_parameters`; the result keeps each set with its answer, and
`sets_done` is true only if each set was sent, answered and successful (else the gate prints one
line for each such set and its exit code is 1; `holds` keeps its meaning). The
tick that first uses the new value is not fixed, so in lockstep two flights with a set can
differ after T. The node
has no status on `/diagnostics`: the gate reads `PlantTruth`, `ActuatorCommand` and
`ControllerStep` (the module docstring has the rules). `first-loop --loop direct --raise-at-step N`
(the SiFly only) starts the FS2 test entry point `packages/fcs-apps/tests/ros/raise_once.py` in place of the node:
its strategy raises at the first tick of step N. The results of 2026-12-19 are in
`docs/validation/live_desk.md` section 7, those of the MiniPOC in `docs/validation/minipoc_loop.md`
and those of the POC in `docs/validation/poc_loop.md`.

The folder must be outside the repository: the result holds the observer estimates of the
controller, which are values of the reduced model. The results of 2026-12-17 are in
`docs/validation/sifly_loop.md`, sections 5 (first loop) and 6 (real time and start).
