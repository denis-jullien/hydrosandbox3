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
- `diagnostics.py`: the pace of `/diagnostics` that the plant node and the scene node use (ruling
  P20).
- `plant_node.py`: the plant node, entry point `plant`.
- `entry.py`: the entry point of each node process (one SIGINT or SIGTERM stops the node).
- `launch/loop.launch.py`: the plant node. It starts no controller.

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
- `sea.py`: the parameters of the sea node and the sea that they make (no ROS package).
- `sea_node.py`: the sea node `hs_sea`, entry point `sea`.
- `launch/desk.launch.py`: the scene node, the sea node and `foxglove_bridge`.

## Build and test

A new machine needs, apart from this repository, a checkout of the repository `fcs-sandbox2` (FS2;
its remote is `CaponnettoHueber/fcs-sandbox` on GitHub) on the branch `hs3-contract` (it is on `origin`). The build takes the ROS package `fcs_interfaces`
from it (the message `ControllerStep` for the desk bridge and the vessel gate), and the controller
nodes of "The closed loop" run from it. It needs no firmware checkout. Two variables give the place:

| Variable | Meaning | Default (`pixi.toml`) |
| --- | --- | --- |
| `FCS_SANDBOX2` | the FS2 checkout | `/home/denis/chGit/fcs-sandbox2` (a path of one machine) |
| `FCS_APPS_INTERFACES_SRC` | the folder of `fcs_interfaces` | `$FCS_SANDBOX2/packages/fcs-apps/ros/src/fcs_interfaces` |

`build-ros` stops with a message and the exit code 1 when that folder has no `package.xml`
(`ros/scripts/check_interfaces.py`). A build from another checkout than the last build needs the
folder `.cache/ros/build/fcs_interfaces` removed first: its CMake cache keeps the source folder.

```sh
export FCS_SANDBOX2=<FS2 checkout>   # when it is not the default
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
`realtime_factor` (1.0), `command_timeout_s` (0.2), `sea_fade_s` (5.0), `ventilation` and
`cavitation` (`""`, `on` or `off`; "The ventilation" and "The cavitation warning" below) and
`cavitation_loss` (`""`, `off`, `64A309` or `16-309`; "The cavitation warning"). A run file that is not valid stops the node at start with
the reason. The docstring of `hs_plant/plant_node.py` gives the topics, the services and the pacing
rules. The run file of the MiniPOC needs `HS_STORE`
(`vessels/minipoc/plant.py`). The controller period of a run file is 20 ms when the file gives
none (`Run.controller_period_s`, the MPC period of the firmware). The MiniPOC run file gives
0.05 s (10 steps of 0.005 s), the period of the FS2 controller (`SAMPLE` of FS2 `control.py`).
The run file of the POC (`vessels/poc/plant.py`, POC craft design 6.10) also needs `HS_STORE`:
the folder of a store with the kept section tables of the POC. It gives 0.05 s (4 steps of
0.0125 s), the period of the FS2 POC controller (FS2 `fcs_vessels/poc/control.py:45`). It has flown
in the plant node with the FS2 node `fcs_poc_controller` (strategy `lqi`, 25 kt, base line 1.0 m;
lockstep and real time, 2026-12-22, `docs/validation/poc_loop.md`).

`vessels/poc/plant_hydraulic.py` is the same run with the Hopsan model of the hydraulics in place
of the lags of the flaps, the rakes and the yaw joints (POC hydraulics design 5). It needs the same
`HS_STORE`. Its plant node publishes the topic `/fcs/plant/drive` (pressures, flows, shaft power
and torque, hinge loads); a run with no drive has no such topic. Two things differ for a reader of
the topics:

- The mechanism id is another one. So a scene node that has the craft file `vessels/poc/poc.py`
  gives an ERROR on `/diagnostics` ("mechanism id differs"; the shape and the mesh ids agree).
- The control names of `/fcs/plant/run` have another order (the propellers first). So read a
  command by its names.

At a stop the angle of the hydraulics can be a little outside the travel of the craft. The plant then
limits it and gives the line "the command ... is ... outside its limits", also when the command of
the controller was inside.

The record of its flights is `docs/validation/poc_actuator_loop.md`. Read its summary first: with the
actuator loop of 2026-12-23 and the FS2 strategy `lqi`, the commands do not oscillate in the flights
flown (calm water, 25 kt, a height step, a speed step, turns up to 6 deg/s). Real time was flown at
the trim only. `docs/validation/poc_hydraulics.md` is the record of the loop before it, with which the
commands oscillated during the whole flight and the supply pressure was low.

The topics and their QoS, for a node that subscribes (`hs_plant/plant_node.py`):

| Topic | Direction of the plant | QoS of the plant |
| --- | --- | --- |
| `/clock` | out | best effort, depth 1 |
| `/fcs/sensors/<sensor name>` | out | best effort, depth 1, for a period below 10 ms (1) |
| `/fcs/sensors/<sensor name>` | out | reliable, depth 10, for a period of 10 ms or more |
| `/fcs/plant/truth`, `/fcs/actuators/state` | out | reliable, depth 10 |
| `/fcs/plant/drive` | out | reliable, depth 10; only for a run with a drive (4) |
| `/fcs/plant/run` | out | reliable, depth 1, transient local (3) |
| `/fcs/plant/sea` | out | reliable, depth 1, transient local (4) |
| `/fcs/view/loads` | out | reliable, depth 1, only with a reader (5) |
| `/fcs/view/hinges` | out | reliable, depth 1, only with a reader (6) |
| `/fcs/view/parts` | out | reliable, depth 1, only with a reader (6) |
| `/fcs/view/flow` | out | reliable, depth 1, only with a reader (7) |
| `/fcs/plant/ventilation` | out | reliable, depth 1, transient local ("The ventilation") |
| `/diagnostics`, `/tf`, `/joint_states` | out | reliable, depth 10 |
| `/fcs/actuators/command` | in | reliable, depth 1 (only the newest command counts) |
| `/fcs/sea` | in | reliable, depth 1, transient local (2) |

(1) The A121 at 380 Hz and the VN-300 at 400 Hz of the MiniPOC run file. (2) Publish the sea
with a transient-local publisher. (3) `hs_interfaces/PlantRun`: the identity of the run (the run
file, the craft name, its shape and mechanism ids, the mode, the step, the controller period, the
sensors with their periods, the control names), the epoch and the pause state. The live desk added
three fields (2026-12-18): `mesh_id` (the `mesh_id` of the solve of the run; the scene node checks
it), `radar_names` (each A121 of the sensor suite, in the order of the suite; not an A212, which sends `SurfaceSample`) and
`radar_half_angle_rad` (one for each radar name: the half angle of the cone of the core,
`Footprint.half_angle_deg` in rad; the desk draws the range cones with it). The plant
publishes it at the end of its start, after each reset and after each change of the pause; not
for each step. A reader that starts later gets the last message (subscribe transient local).
`density_kgm3` (2026-12-23) is the water density of the run. (4) `hs_interfaces/PlantSea`: the sea in
which the plant flies: the table before, the table after, the start and the length of the fade. It
goes out at the end of the start, after each accepted `/fcs/sea` and after each reset. The desk
draws its water from this topic. (5) `hs_interfaces/ViewLoads`: the lattice force of each strip, in
body axes, each 50 ms of sim time. The desk makes the waves of the foils with it. It also has the load
(lattice and section drag) of each part and of each strip in the axes of the frame of the part, with the
pose of that frame: the desk draws the force arrows and the panel "elevator loads" with these. With a hull in the
water it comes each 20 ms, with the part of the hull load that is not static, for the hull waves.

(6) `hs_interfaces/HingeLoads`: the load of each joint, flap and moving panel about its axis in N m, at
most each 50 ms of sim time, by the names of `/joint_states`. It is positive toward a positive angle, and
the actuator applies minus this load. A moving panel (SiFly elevator) has the lattice value only.
`hs_interfaces/PartLoads` (`/fcs/view/parts`): the force of each foil and strut in body axes (N, lattice and
section drag), by the same rule. Lift is a negative z. The plot "Fz by part" of the desk reads it.

(7) `hs_interfaces/ViewFlow`: the circulation and the corners of the vortex rings of the lattice and of the wake,
in body axes, at most each 50 ms of sim time. The device copies them after the step of the stamp, and the message
goes out one step later, so no step waits for the copy (`Plant.start_flow`). At low speed the plant has a straight
wake: then the arrays are empty. The vortex layer (key B) and the paint of the circulation (key G) of the desk read
it. The size is approximately 160 kB (MiniPOC), 60 kB (SiFly) and 210 kB (POC).

(4) `hs_interfaces/DriveState`: the signals of the drive of the plant. They are the outputs of the
FMU without `out_`, then `load.<thing>`. The stamp and the epoch are those of the `PlantTruth` of
the same step. The units are SI (Pa, m3/s, m3, m, W, N m). Each value is a sample at the end of
the plant step. So a pressure that moves faster than half of the step rate is aliased. FS2 does
not read this topic.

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

## The ventilation

Air on the struts and the foils (near-surface and tip ventilation design 5.2).

- **On or off at the start.** The parameter and the launch argument `ventilation`: `on` or `off`.
  With no value the run file decides. Another text stops the node at start with the reason. On a
  command line (`-p ventilation:=yes`) ROS reads the YAML words of a bool, so `yes` and `true` give
  `on`, `no` and `false` give `off`. `on` needs a simulator that can have the rule (section tables
  and a free surface); a run file that cannot stops the node with the reason. When the value changes
  the setting of the run file, the node builds the simulator and solves the trim again. The mesh is
  the same.
- **`/fcs/plant/ventilation`** (`hs_interfaces/PlantVentilation`; the comments of the message give
  each field and its unit): for each strut and foil part the air, the number for the tip vortex,
  the two ratios, the path, if the user started it and the time with air; and the unit of each
  strip. It goes out at the end of the start, after each reset, when the set of units with air
  changes, after a fault, when a pause starts, after each `/fcs/plant/step` and each 1 s of wall
  time while the plant is paused, waits or is faulted. With a reader it goes out also each 50 ms of sim time.
  With ventilation off, `on` is false and the arrays are empty.
- **`/fcs/plant/start_air`** (`hs_interfaces/StartAir`): `unit` is a name of `units`; `side` is
  `upper`, `lower` or empty (the low-pressure side). The air starts at the next step, also in a
  pause (`/fcs/plant/step`). It is not a prediction of a start: a unit that cannot keep the air
  loses it in the same step. Then `/diagnostics` has the note "air did not stay: <unit>: the
  ventilation ends: <cause>", one time. A refusal has the reason in `message`. A start that becomes
  impossible before its step gives the note "start of air refused: <reason>" on `/diagnostics`,
  one time.
- **Limit of `/diagnostics`.** The health lines of a start of air, of an end of air and of air near a
  tip are in the record of one step only. `/diagnostics` sends at most 10 messages per second, so
  such a line can be lost. Read `/fcs/plant/ventilation` for the state: `air` for the air, `reach`
  for a near tip.

```sh
pixi run -e ros ros2 launch hs_plant loop.launch.py run:=vessels/minipoc/plant.py ventilation:=on
```

### Failures

A failure stays until the reset. It acts in the plant, between the command and the craft and between
the sensors and the reader: the controller does not know of it (failure events design,
`docs/superpowers/specs/2026-12-31-failure-events-design.md`).

- **`/fcs/plant/failures`** (`hs_interfaces/PlantFailures`): each thing and each sensor with its modes,
  and the failures of now. It goes out at the end of the start, after each reset and at each change.
- **`/fcs/plant/fail`** (`hs_interfaces/Fail`): `name` and `mode`. The failure starts at the next step. A
  refusal has the reason in `message`.
- The modes of a flap, a joint and a moving panel: `hold` (it stays where it is), `low` and `high` (it
  goes to the end of its travel at the speed of its actuator). A propeller: `hold`, `off` (not driven),
  `high`. A sensor: `silent` (no samples), `frozen` (the last value again, with new times).
  The hydraulics of the POC (`vessels/poc/plant_hydraulic.py`) add `safety_valve` (`open`), `pump` (`off`),
  and `valve_low` and `valve_high` of each flap, rake and yaw. To fly a loss of the electrical power, call
  `safety_valve` `open` and then `off` for each propeller.
- A run file can plan failures: `Run(..., failures=((10.0, hs.plant.Failure("flap_port", "hold")),))`. One that
  cannot start at its time gives the note "failure refused: <name> <mode>: <reason>" on
  `/diagnostics`, one time.
- `/diagnostics` has the status `hs_plant: failure` (WARN) while a failure acts.

```sh
pixi run -e ros ros2 service call /fcs/plant/fail hs_interfaces/srv/Fail "{name: prop_port, mode: 'off'}"
```

## The cavitation warning

The parameter and the launch argument `cavitation`: `on` or `off`, with the same rules as
`ventilation`. With `on`, `/diagnostics` has a line for each strut and foil part where cavitation
starts, and one where the lift may fall by cavitation. The second one is an estimate. The warning
changes no force, and the trim stays the same. It needs section tables, a free surface and the
cavitation tables in the store (`HS_STORE`). When a table is missing, the node stops at start and
the reason gives the command that makes the tables.

```sh
pixi run -e ros ros2 launch hs_plant loop.launch.py run:=vessels/minipoc/plant.py cavitation:=on
```

The parameter and the launch argument `cavitation_loss`: `64A309` or `16-309` takes lift away where
the lift may fall, by the curve of a test of that section. **It is a "what if", not a prediction.** It
turns the warning on. Each step with a loss has a line on `/diagnostics` with the lift that is lost.

## The closed loop

```sh
pixi run -e ros ros2 launch hs_plant loop.launch.py run:=vessels/minipoc/plant.py
pixi run -e ros ros2 launch hs_plant loop.launch.py run:=vessels/sifly/plant.py
```

The run files need `HS_STORE`: the folder of a store with the kept tables of the craft. The run
file of the SiFly (`vessels/sifly/plant.py`, SiFly design 5.11) gives the controller period 50 ms
(10 steps of 5 ms).

The launch file starts the plant node only, in its own process. The arguments are `run`, `mode`
(`realtime` or `lockstep`), `realtime_factor`, `ventilation`, `cavitation` and
`cavitation_loss` (above). The launch file starts no zenoh router: start one before it (above).

The controller is a node of its own process. It reads `/fcs/plant/truth` and `/fcs/actuators/state`
(the two messages of a step have the same `epoch` and `stamp`) and writes one `hs_interfaces/ActuatorCommand` to `/fcs/actuators/command` for each controller instant:
the `stamp`, the `epoch` and the `step` (as `answers_step`) of the true state that it answers, and
one value for each control of the craft. `ros/tests/direct_controller.py` is a small example. The
controller node of fcs-sandbox2 (FS2) does this. Use the same router as above (terminal 1):

```sh
# Terminal 2, HS root: the plant node
pixi run -e ros ros2 launch hs_plant loop.launch.py run:=vessels/sifly/plant.py [mode:=lockstep]
# Terminal 3, FS2 root (branch hs3-contract): the controller node
RMW_IMPLEMENTATION=rmw_zenoh_cpp JAX_PLATFORMS=cpu pixi run --locked -e ros ros2 run fcs_controller_node sifly --ros-args -p strategy:=tracking
```

The MiniPOC: the same, with its run file and its node:

```sh
# Terminal 2, HS root: the plant node
HS_STORE=<store with the MiniPOC tables> pixi run -e ros ros2 launch hs_plant loop.launch.py run:=vessels/minipoc/plant.py [mode:=lockstep]
# Terminal 3, FS2 root (branch hs3-contract): the controller node
RMW_IMPLEMENTATION=rmw_zenoh_cpp JAX_PLATFORMS=cpu pixi run --locked -e ros ros2 run fcs_controller_node minipoc --ros-args -p strategy:=tracking
```

The POC: the same, with its run file and its node. The node flies `lqi` and `mpc`; the
default of the FS2 POC is `mpc`, so give `strategy:=lqi` for the LQI. With the hydraulics:
`run:=vessels/poc/plant_hydraulic.py` and the same node:

```sh
# Terminal 2, HS root: the plant node
HS_STORE=<store with the POC tables> pixi run -e ros ros2 launch hs_plant loop.launch.py run:=vessels/poc/plant.py [mode:=lockstep]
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
- The restart rules (flown 2026-12-20, `runs/restart_*` of the command order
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
- The node runs from the FS2 branch `hs3-contract` (on `origin`). The build of HS takes
  `fcs_interfaces` from the checkout of `FCS_SANDBOX2` ("Build and test"): use the same branch for
  the two, so that their messages agree.

Limit: no fallback. With no controller the plant waits at step 0 in the two modes. When the
controller stops, a plant in real time flies its last command (the note "command stale"), and a
plant in lockstep waits. A command that does not change has no feedback and does not hold the
craft: with the command of the trim the MiniPOC left its trim height (by more than 0.05 m) after
6.0 s in calm water (trim of the run file of 2026-12-20, `docs/validation/minipoc_loop.md`
section 8).

The plant process makes its own simulator and its own trim, and holds 776 MiB of GPU memory
(MiniPOC run file, measured 2026-12-15, `docs/validation/plant_node.md`). The first start is longer
when the store (`HS_STORE`) has no kept trim for this code and this Warp version: the key of a kept
trim holds the code id (all `.py` files of `src/hydrosandbox`) and the Warp version, so this occurs
at the first start in the environment `ros` and after each change of the source of the package. The
plant then solves the trim (1.5 s for one process alone). With no kernel in the Warp kernel cache of
that Warp version, it also compiles the kernels.

## The sea node

The sea node `hs_sea` (live desk design 7.4) starts with the desk (`desk.launch.py`). Its parameters are
the sea that the desk asks for; the side bar of the desk shows them as the card `hs_sea`.

| Parameter | Default | Meaning |
| --- | --- | --- |
| `sea` | `unchanged` | `unchanged`: the plant keeps the sea of its run file. `calm`. `regular`: one wave (group `waves`). `spectrum`: a wind sea (`waves`) and a swell (`swell`) |
| `seed` | 1 | the same number gives the same sea |
| `waves.height`, `swell.height` | 0.3 m, 0 m | the significant height (`regular`: the height); 0: none |
| `waves.period`, `swell.period` | 2.5 s, 6 s | the peak period (`regular`: the period) |
| `waves.from`, `swell.from` | 0, 40 deg | the compass direction that the waves come from |
| `waves.s_max`, `swell.s_max` | 10, 25 | the spread of the directions (Goda); 0: one direction |

- A change goes out on `/fcs/sea` 0.5 s after the last change of a parameter. The plant then fades to the
  new sea in 5 s (`sea_fade_s`).
- The plant takes at most 1024 waves in a fade. One system has 225 waves, two have 450. When a new sea
  does not fit, the node waits for the end of the fade in progress and then sends the newest one.
- The new sea has the water depth of the sea in use.
- The status `hs_sea` on `/diagnostics` says if the sea is in use. It is WARN when the sea is
  steeper than the limit of `dnv2010`, or not in deep water.
- `unchanged` after another choice does not bring the sea of the run file back. Start the plant and the
  desk again for that sea.
- A test or a gate can still publish `/fcs/sea`. The node does not send its own sea again after that.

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
The docstring gives the commands; the results of 2026-12-15 are in `docs/validation/plant_node.md`.

`ros/scripts/vessel_loop_gate.py` flies the plant of a named vessel
(`--vessel sifly`, `sifly_take_off`, `minipoc`, `poc`, `poc_hydraulic` or `poc_sensors`, necessary;
`--run` defaults to the run file of the vessel; `poc_hydraulic` is the POC with its hydraulics and
the FS2 node of the POC; `poc_sensors` has six A212 radars and a VN-300 too, for the FS2 strategy
`mpc_waves`, which flies from `/fcs/sensors/<name>`: `docs/validation/poc_a212.md`) with a controller node of fcs-sandbox2 (branch `hs3-contract`; ROS
controller design 6.3, 8.3 and 9; MiniPOC loop design 5.5). The height setpoint and the height
band are at the controller point of the run file (`Run.controller_point_m`; the MiniPOC: the FS2
model origin,
0.20 m above the water at the trim; the POC: the FS2 model origin,
2.72875 m above the water at the trim); the results also give the height of the body origin (the
HS body origin of the MiniPOC: transom, base line; not the lowest point of the hull when the
pitch is not 0). The touch of the water stays on the body origin: with the bow down, the bow
touches the water first and the gate does not see it. For the SiFly the
point is the body origin.

`sifly_take_off` starts the SiFly at rest on the water (`vessels/sifly/plant_take_off.py`) and flies
the strategy `takeoff` of the same FS2 node. Nothing moves until the parameter
`tuning.takeoff.arm` of the node is 1, also after each reset:

    ... vessel_loop_gate.py first-loop --vessel sifly_take_off --folder <folder> \
        --settle 10 --seconds 10 --set tuning.takeoff.arm=1@1

Use lockstep: this plant is slower than real time below about 4 m/s.

The gate starts everything itself: a zenoh router, the FS2 node of the vessel
(`fcs_sifly_controller`, `fcs_minipoc_controller` or `fcs_poc_controller`) as a subprocess of the
FS2 environment `ros` (an environment with no HS pixi activation; the log gives the removed names),
the wait for its document, then `loop.launch.py`, the reset, and the measured epoch. The node gets
`--strategy` (each vessel names its strategies and the first is the default: SiFly and MiniPOC
`tracking`, then `lqi`; `poc` and `poc_hydraulic` `lqi`, then `mpc`;
`poc_sensors` `mpc_waves`, then `lqi` and `mpc`) and the setpoint of the trim of the
run file as its parameters (`height` at the controller point). The gate reads `PlantTruth`,
`ActuatorCommand` and `ControllerStep` (the module docstring has the rules).

- `first-loop`: lockstep. It gives the height and the pitch against their bands, and says if each
  step, command and tick is there (`holds`). `--raise-at-step N` (the SiFly only) starts the FS2
  test entry point `packages/fcs-apps/tests/ros/raise_once.py` in place of the node: its strategy
  raises at the first tick of step N.
- `compare`: says if two results of `first-loop` are bit equal.
- `realtime`: `--seconds` of sim time in real time (factor 1) after the reset, in calm water or in a
  sea of `scripts/plant_gate.py` (`--sea gate450`), with a fade to the sea `other450` at
  `--change-at T`. It gives the late steps of the plant, the intervals of the commands against the
  controller period and against the command timeout of the plant (0.2 s, the stale limit), the
  height and the pitch, the health lines of the plant and the CPU of each process. "In flight" is
  true only for a whole epoch (the end by sim time, no state missing, no plant fault), false on a
  touch of the water, else "unknown". It writes the raw messages first.
- `realtime-again`: makes the analysis of `realtime` again from the raw messages.

`--cache-dir <folder>` gives the node its `cache_dir` (an empty folder makes it build its solver and
terminal set).

`--set NAME=VALUE@T` (repeatable) sets the double parameter NAME of the node to VALUE at sim time T
of epoch 1, through its service `/<node>/set_parameters`. The result keeps each set with its answer,
and `sets_done` is true only if each set was sent, answered and successful (else the gate prints one
line for each such set and its exit code is 1; `holds` keeps its meaning). The tick that first uses
the new value is not fixed, so in lockstep two flights with a set can differ after T.

The gate needs the FS2 checkout in `FCS_SANDBOX2` (default `/home/denis/chGit/fcs-sandbox2`) and
`HS_STORE` (the store of the vessel), so it is not in `test-ros`. The folder of the results must be
outside the repository:

```sh
FCS_SANDBOX2=<FS2 checkout> HS_STORE=<store of the vessel> \
  systemd-run --user --scope -q -p MemoryMax=16G -p MemorySwapMax=0 \
  pixi run -e ros python ros/scripts/vessel_loop_gate.py first-loop --vessel sifly \
  --folder <folder> --label <label> [--strategy lqi]
# the same prefix, then:
  ... vessel_loop_gate.py realtime --vessel sifly --folder <folder> --label <label> \
      [--sea gate450] [--change-at 20]
pixi run -e ros python ros/scripts/vessel_loop_gate.py compare <a.json> <b.json> \
  --vessel <vessel> --folder <folder>
pixi run -e ros python ros/scripts/vessel_loop_gate.py realtime-again <raw.json> \
  --vessel <vessel> --folder <folder>
```

The results of the SiFly of 2026-12-19 are in `docs/validation/live_desk.md` section 7, those of the
MiniPOC in `docs/validation/minipoc_loop.md` and those of the POC in `docs/validation/poc_loop.md`.

`ros/scripts/desk_gate.py` measures the plant with the desk page open, and `ros/scripts/burst_probe.py`
measures the machine during a flight. The two fly the MiniPOC plant with no controller: the script
sends the command of the trim one time after each reset, and the plant holds it
(`fly_trim` of `ros/scripts/gate_parts.py`, the parts that the gates share). `desk_gate.py --loop sifly`
flies the loop of the SiFly with its FS2 node.
