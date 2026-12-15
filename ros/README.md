# ROS plant node

The ROS 2 side of hydrosandbox3 (design `docs/superpowers/specs/2026-12-15-ros-node-design.md`,
section 5). The pixi environment `ros` holds ROS 2 Lyrical from robostack, the middleware
`rmw_zenoh_cpp`, hydrosandbox and its dependencies.

| Folder | Contents |
| --- | --- |
| `src/hs_interfaces` | The messages and the services of the plant (`ament_cmake`) |
| `src/hs_plant` | The plant node (`ament_python`): `convert.py` (records to messages, messages to inputs of the core) and `plant_node.py` (the node and its entry point `plant`) |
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

The node tests (`ros/tests/test_plant_node.py`) start their own router for the test session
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
