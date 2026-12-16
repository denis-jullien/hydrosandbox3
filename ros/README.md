# ROS plant node

The ROS 2 side of hydrosandbox3 (design `docs/superpowers/specs/2026-12-15-ros-node-design.md`,
section 5). The pixi environment `ros` holds ROS 2 Lyrical from robostack, the middleware
`rmw_zenoh_cpp`, hydrosandbox and its dependencies.

| Folder | Contents |
| --- | --- |
| `src/hs_interfaces` | The messages and the services of the plant (`ament_cmake`) |
| `src/hs_plant` | The nodes (`ament_python`); the list is below the table |
| `tests` | The ROS tests. Only `pixi run -e ros test-ros` runs them |

The files of `src/hs_plant`:

- `convert.py`: records to messages, and messages to inputs of the core.
- `diagnostics.py`: the pace of `/diagnostics` that the two nodes use (ruling P20).
- `plant_node.py`: the plant node, entry point `plant`.
- `standin_node.py`: the M7 stand-in node, entry point `standin`.
- `trim_controller.py`: the trim controller, entry point `trim_controller`.
- `launch/loop.launch.py`: the three nodes.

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
none (`Run.controller_period_s`, the MPC period of the firmware; the MiniPOC run file uses it).

The topics and their QoS, for a node that subscribes (`hs_plant/plant_node.py`):

| Topic | Direction of the plant | QoS of the plant |
| --- | --- | --- |
| `/clock` | out | best effort, depth 1 |
| `/fcs/sensors/<sensor name>` | out | best effort, depth 1, for a period below 10 ms (1) |
| `/fcs/sensors/<sensor name>` | out | reliable, depth 10, for a period of 10 ms or more |
| `/fcs/plant/truth`, `/fcs/actuators/state` | out | reliable, depth 10 |
| `/diagnostics`, `/tf`, `/joint_states` | out | reliable, depth 10 |
| `/fcs/actuators/command` | in | reliable, depth 1 (only the newest command counts) |
| `/fcs/sea` | in | reliable, depth 1, transient local (2) |

(1) The A121 at 380 Hz and the VN-300 at 400 Hz of the MiniPOC run file. (2) Publish the sea
with a transient-local publisher.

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
50 ms (10 steps of 5 ms), so the stand-in gives the warning `hs_m7_standin: periods` (below) until
the controller plan brings `Run.stale_periods`. `ros/scripts/loop_gate.py loop --run
vessels/sifly/plant.py --seconds 10` is the lockstep run of the record `docs/validation/sifly.md`.

The launch file starts three nodes, each in its own process: the plant node, the M7 stand-in
node `hs_m7_standin` and the trim controller `hs_trim_controller`. All three load the run file of
the argument `run`. The arguments `mode` (`realtime` or `lockstep`) and `realtime_factor` go to
the plant node. The launch file starts no zenoh router: start one before it (above).

- The stand-in node (design 5.4) makes the `MpcState` of each controller instant from
  `/fcs/plant/truth` and `/fcs/actuators/state`, takes the `MpcSetpoint` of the controller, and
  publishes an `ActuatorCommand` after each plant step and after each setpoint. The rules are
  those of `hydrosandbox.plant.StandIn`: the stale limit 50 ms, 5 fresh setpoints to leave the
  fallback, the command of the trim as the fallback. With no controller it sends the fallback
  command after each record, so a plant in real time steps on the command of the trim. That
  command does not hold the craft: the trim controller and the fallback have no feedback, and
  the MiniPOC leaves its trim height (by more than 0.05 m) after about 7 s in calm water and
  at once in the gate sea, then dives (measured 2026-12-15,
  `docs/validation/plant_node.md`). While the plant waits at
  step 0 with no answer, the stand-in sends the same state again for each repeat of step 0, so a
  controller that starts later still gets the first state.
- The trim controller (design 5.5) answers each `MpcState` with one `MpcSetpoint`: the command
  of the trim in the order and the scale of `run.controls`, `status` 0. It is the example of the
  contract. A real controller replaces it: subscribe `/fcs/mpc/state` and publish one
  `/fcs/mpc/setpoint` for each state, with its `state_seq`.
- The `MpcState` has no sequence (design 5.3): the stand-in and the controller count the states,
  from 0 in each epoch. The controller starts its count again at a state whose `t_ns` is smaller
  than that of the state before it (a reset: the time of the plant starts again at 0). The same
  `t_ns` is the same state sent again: the controller answers it with the same `state_seq`.
- The restart rules (one process stops and starts again while the others run):
  - A new plant process: it starts at epoch 0 and time 0, so the key (epoch, stamp) of its
    messages goes back. The stand-in starts again by itself (a new state of its rule, the
    fallback, the command sequence from 0) and writes a warning in its log (ruling P15). The
    trim controller sees `t_ns` go back and starts its count again. No call is necessary.
    A limit: a message of the old plant process that arrives after the first message of the new
    one makes the stand-in drop or hold back the truths of the new process (in lockstep a wait
    with no end; design 11.5). Then restart the stand-in, or call `/fcs/plant/reset`.
  - A new stand-in process: its command sequence starts at 0, but the plant holds the larger
    sequence of the old stand-in, so the plant refuses each command (`OLD_SEQUENCE`; a warning
    in the log of the plant). In lockstep the plant waits with no end; in real time it holds the
    last accepted command ("command stale" after 0.2 s). Call `/fcs/plant/reset`.
  - A new controller process, or a controller that starts after step 0 of an epoch: it counts
    the states from 0 while the stand-in is at a later sequence, so its answers name old states.
    In real time the stand-in stays in the fallback. In lockstep the plant sends again only the
    record of step 0, so the new controller gets no state and the plant waits with no end. Call
    `/fcs/plant/reset` after the controller is up. A controller that is up before the first
    answer of an epoch counts right (the stand-in sends the state of step 0 again while the
    plant waits).
  - The stand-in drops a truth whose actuator state did not come, with a warning in its log (at
    most one each second).
- The diagnostics of the stand-in are on `/diagnostics`: `hs_m7_standin: mode` (fallback or
  setpoints used) and `hs_m7_standin: periods` (the warning when the stale limit is less than two
  controller periods: for example at 50 ms, not at the default 20 ms). They go out when the mode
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
