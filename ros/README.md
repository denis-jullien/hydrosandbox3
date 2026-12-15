# ROS plant node

The ROS 2 side of hydrosandbox3 (design `docs/superpowers/specs/2026-12-15-ros-node-design.md`,
section 5). The pixi environment `ros` holds ROS 2 Lyrical from robostack, the middleware
`rmw_zenoh_cpp`, hydrosandbox and its dependencies.

| Folder | Contents |
| --- | --- |
| `src/hs_interfaces` | The messages and the services of the plant (`ament_cmake`) |
| `src/hs_plant` | The nodes (`ament_python`): `convert.py` (records to messages, messages to inputs of the core), `plant_node.py` (the plant node, entry point `plant`), `standin_node.py` (the M7 stand-in node, entry point `standin`), `trim_controller.py` (the trim controller, entry point `trim_controller`) and `launch/loop.launch.py` (the three nodes) |
| `tests` | The ROS tests. Only `pixi run -e ros test-ros` runs them |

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

The node tests (`ros/tests/test_plant_node.py`, `ros/tests/test_loop.py`) start their own router for the test session
(`ros/tests/conftest.py`): on a free TCP port of 127.0.0.1 that the system gives, not on 7447, so
a router of another session stays apart. The tests connect only to that port
(`ZENOH_CONFIG_OVERRIDE`), and the router stops at the end of the session. The message and the
conversion tests need no router.

## The plant node

```sh
pixi run -e ros ros2 run hs_plant plant --ros-args -p run:=vessels/minipoc/plant.py
```

The parameters are `run` (the path of a run file; necessary), `mode` (`realtime` or `lockstep`),
`realtime_factor` (1.0), `command_timeout_s` (0.2) and `sea_fade_s` (5.0). A run file that is not
valid stops the node at start with the reason. The docstring of `hs_plant/plant_node.py` gives the
topics, the services and the pacing rules. The run file of the MiniPOC needs `HS_STORE`
(`vessels/minipoc/plant.py`).

## The closed loop

```sh
pixi run -e ros ros2 launch hs_plant loop.launch.py run:=vessels/minipoc/plant.py
```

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
  `t_ns` is the same state sent again: the controller answers it with the same `state_seq`. A controller that starts in the middle of an epoch counts wrong until the next
  reset. In lockstep this does not occur (the plant waits at step 0 for the first answer). In real
  time, when the controller starts after the plant, call `/fcs/plant/reset` after it is up.
- The diagnostics of the stand-in are on `/diagnostics`: `hs_m7_standin: mode` (fallback or
  setpoints used) and `hs_m7_standin: periods` (the warning when the stale limit is less than two
  controller periods; so with the 50 ms period of the MiniPOC run file).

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
