# ROS plant node

The ROS 2 side of hydrosandbox3 (design `docs/superpowers/specs/2026-12-15-ros-node-design.md`,
section 5). The pixi environment `ros` holds ROS 2 Lyrical from robostack, the middleware
`rmw_zenoh_cpp`, hydrosandbox and its dependencies.

| Folder | Contents |
| --- | --- |
| `src/hs_interfaces` | The messages and the services of the plant (`ament_cmake`) |
| `src/hs_plant` | The nodes (`ament_python`); the list is below the table |
| `src/hs_studio` | The tap of the studio live desk (`ament_python`; see "The tap of the studio") |
| `tests` | The ROS tests. Only `pixi run -e ros test-ros` runs them |

The files of `src/hs_plant`:

- `convert.py`: records to messages, and messages to inputs of the core.
- `diagnostics.py`: the pace of `/diagnostics` that the two nodes use (ruling P20).
- `plant_node.py`: the plant node, entry point `plant`.
- `standin_node.py`: the M7 stand-in node, entry point `standin`.
- `trim_controller.py`: the trim controller, entry point `trim_controller`.
- `launch/loop.launch.py`: the three nodes (or two, with `controller:=none`).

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
| `/fcs/plant/run` | out | reliable, depth 1, transient local (3) |
| `/diagnostics`, `/tf`, `/joint_states` | out | reliable, depth 10 |
| `/fcs/actuators/command` | in | reliable, depth 1 (only the newest command counts) |
| `/fcs/sea` | in | reliable, depth 1, transient local (2) |

(1) The A121 at 380 Hz and the VN-300 at 400 Hz of the MiniPOC run file. (2) Publish the sea
with a transient-local publisher. (3) `hs_interfaces/PlantRun`: the identity of the run (the run
file, the craft name, its shape and mechanism ids, the mode, the step, the controller period, the
sensors with their periods, the control names), the epoch and the pause state. The plant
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
takes the place of the trim controller). Any other value of `controller` stops the launch with
the reason, before a node starts. The launch file starts no zenoh router: start one before it
(above).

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
  `ros/scripts/sifly_loop_gate.py` does). So these three terminals fly the default setpoint of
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
  controller and the fallback have no feedback, and the MiniPOC leaves its trim height (by more than 0.05 m) after about 7 s in calm
  water and at once in the gate sea, then dives (measured 2026-12-15,
  `docs/validation/plant_node.md`). While the plant waits at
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
    fallback, the command sequence from 0) and writes a warning in its log (ruling P15). The
    time of the plant starts at 0 again, so the controller gives the sequence from 0 again. No
    call is necessary.
    A limit: a message of the old plant process that arrives after the first message of the new
    one makes the stand-in drop or hold back the truths of the new process (in lockstep a wait
    with no end; design 11.5). Then restart the stand-in, or call `/fcs/plant/reset`.
  - A new stand-in process: its command sequence starts at 0, but the plant holds the larger
    sequence of the old stand-in, so the plant refuses each command (`OLD_SEQUENCE`; a warning
    in the log of the plant). In lockstep the plant waits with no end; in real time it holds the
    last accepted command ("command stale" after 0.2 s). Call `/fcs/plant/reset`.
  - A new controller process, or a controller that starts after step 0 of an epoch: it gives
    the sequence from `t_ns`, so its answers name the right states. In real time the stand-in
    leaves the fallback after 5 answers with no reset. But until then the plant flew the command
    of the trim with no feedback, which does not hold the craft (above), so the craft can be far
    from the trim: call `/fcs/plant/reset` after the controller is up (or "ready"). In lockstep
    the plant sends again only the record of step 0, so a controller that starts after step 0
    gets no state and the plant waits with no end: call `/fcs/plant/reset` after the controller
    is up. A controller that is up before the first answer of an epoch gets the state of step 0
    (the stand-in sends it again while the plant waits).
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

## The tap of the studio

The tap node `hs_studio_tap` (`src/hs_studio/hs_studio/tap_node.py`; studio live design
`docs/superpowers/specs/2026-12-16-studio-live-design.md`, 6.2) shows a running plant in the
studio. It reads the topics of the plant, and it sends thinned and posed messages to the studio
server of one craft file on the websocket of the server (`/ws`, the role `tap`). It also calls
the services of the plant for the commands of a page (pause, resume, step, reset). The logic is
in the studio package (`studio/server/hydrosandbox_studio/tap/`, no ROS); the node has the
subscriptions, the service clients and the conversion of each message to a record.

The section "The live desk" of the root [`README.md`](../README.md#the-live-desk) gives the three
things to start, what the page shows, what to do for each line of the checks below, and who can
send a command (the security words of design 11). This section gives the tap itself.

```sh
pixi run -e ros ros2 run hs_studio tap --ros-args -p craft:=vessels/minipoc/minipoc.py
```

Start the zenoh router, the plant and the studio server (`hs studio <craft file>`) in any order.
The tap waits for the server and for the plant.

### Start the tap with `hs studio --live`

`pixi run -e studio hs studio --live <craft file>` starts the studio server and then the tap
(studio live design 6.4, `studio/server/hydrosandbox_studio/tap_start.py`). The server starts
the tap after it listens and after it writes its entry in the registry, with this command (no
solve and no install of pixi; the environment of the server less the variables of the
environment `studio`; a new process group):

```
<pixi> run --manifest-path <manifest> --frozen --no-install -e ros ros2 run hs_studio tap \
    --ros-args -p craft:=<absolute craft file> -p port:=<port of the server> -p follow:=true
```

The absolute craft file goes in single quotes, because ROS reads the value of a parameter as
YAML (a path with " #" or ": " would change).

The terminal shows `hs studio: the tap starts (log: <path>)`. The log is the file
`tap-<process id of the server>.log` in the run folder of the studio servers
(`$HYDROSANDBOX_STUDIO_RUN`, else `$XDG_RUNTIME_DIR/hydrosandbox`). When a server of the craft
file runs already, the short process of `hs studio` starts the tap and ends: the log is then
`tap-<process id of that short process>.log`. Until the tap links, the
panel of LIVE says "The tap starts (log: <path>)". At its end the server sends SIGTERM to the
process group of the tap, then SIGKILL after 5 s. When the tap ends before the server, the panel
says "the tap ended (exit code N): <the last line of its log>", and the server does not start
it again. When a server of the craft file runs already, `hs studio --live` starts a tap with
the port of that server and ends: that tap ends 5 s after its server (`follow`).

Four checks come first, in this order. When one fails, the terminal and the panel of LIVE show
its line, and the studio works with no live desk (the exit code of `hs studio` does not
change):

| Check | The line |
| --- | --- |
| pixi is found (`PIXI_EXE`, else `pixi` on the `PATH`) | hs studio --live: pixi is not found. Start the tap by hand: pixi run -e ros ros2 run hs_studio tap --ros-args -p craft:=<craft file> |
| the manifest (`PIXI_PROJECT_MANIFEST`, else `pixi.toml` of the repository) is a file | hs studio --live: the pixi manifest is not found at <path> |
| the folder `.pixi/envs/ros` of the project of the manifest exists | hs studio --live: the environment ros is not installed. Run: pixi install -e ros, then pixi run -e ros build-ros, then start the studio again. |
| the folder `.cache/ros/install/hs_studio` of that project exists | hs studio --live: the ROS packages are not built. Run: pixi run -e ros build-ros, then start the studio again. |

The parameters:

| Parameter | Default | Meaning |
| --- | --- | --- |
| `craft` | (necessary) | The craft file. It names the studio server: the tap links to the server of this file. The tap loads it with the core for the frames of the craft (no simulator, no run file). |
| `port` | 0 | The port of the studio server. 0: find the server of `craft` in the registry of the studio servers. |
| `follow` | false | End the tap when its server is gone for 5 s. |
| `record` | empty | A folder. The tap writes each message that it sends there (`session.json` and `frame-<k>.bin`, the form of `studio/web/src/lib/testing/record.ts`). The tap writes `session.json` when it ends. |

What it reads (QoS of the reader; each one is compatible with the QoS of the plant above):

| Topic or service | QoS of the reader, or use |
| --- | --- |
| `/fcs/plant/truth`, `/fcs/actuators/state` | best effort, depth 100: a slow tap does not make the plant wait. A lost record is counted from the step numbers. |
| `/fcs/plant/run` | reliable, depth 1, transient local |
| `/diagnostics` | reliable, depth 10 |
| `/fcs/plant/reset`, `/fcs/plant/pause`, `/fcs/plant/step` | service clients for the commands of a page |

Each 1 s the tap reads the graph: the publishers of `/fcs/plant/truth` (none: the state "no
plant") and the service names (a button of the page shows only when its service is there).

The exit codes:

- 0: a normal end (Ctrl+C, SIGTERM), or the end by `follow`, or a second tap for the same server
  (the server refuses it, with one log line).
- 1: a parameter that is not valid (for example no `craft`, or no file there), or a refusal of
  the server that is not the second tap (for example an old protocol).
- 2: the Python of the tap is not the pixi environment `ros` (`sys.prefix` is not
  `<root>/.pixi/envs/ros`). The tap writes one line and does not start. This finds a leak of
  the environment of the studio into the tap. A limit: the tap does not know `<root>`, so the
  check accepts each folder whose path ends with `.pixi/envs/ros`, also the environment `ros`
  of another checkout.

At SIGINT or SIGTERM the tap closes its link at once (this also ends a send to a server that
does not read) and writes the record. The test
`test_a_stop_ends_a_send_that_waits_for_a_server_that_does_not_read` checks that this takes
less than 3 s, inside the 5 s after which `hs studio` kills the tap. The record holds only the messages that the link sent. A command
whose service call has no answer in 10 s (the time limit of the server for a reply) is
dropped: a late answer is not sent.

The log of the tap (stderr) gives `sys.prefix`, the link to the server, the waits for a server,
an error of the load of the craft file, and at the end the count of the messages that it sent
and that its link dropped. A fault of the tap on one record (or in one tick) does not stop it:
the first fault of each source goes to the log with its traceback, and the end line gives the
count. The test `ros/tests/test_studio_tap.py` flies the plant of `ros_minipoc.py` in lockstep
with the tap and a real studio server of a small craft.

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

`ros/scripts/tap_gate.py` measures the cost of the tap of the studio on the plant (studio live
design 15, open point 8): the gate `realtime` of `loop_gate.py` with no change, with or without
(`--tap`) a studio server of the MiniPOC craft file, one page that reads, and the tap. The
docstring gives the command; the results are in `docs/validation/studio_live.md`, section 2.

`ros/scripts/sifly_loop_gate.py` flies the SiFly plant with the controller node of fcs-sandbox2
(`fcs_sifly_contract`, branch `hs3-contract`; ROS controller design 6.3, 8.3 and 9). It starts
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
  pixi run -e ros python ros/scripts/sifly_loop_gate.py first-loop --folder <folder> \
  --agreement "<commit>: <count> passed"
# the same prefix, then one of:
  ... sifly_loop_gate.py realtime --folder <folder> --label <label> [--sea gate450] \
      [--change-at 20]
  ... sifly_loop_gate.py start --folder <folder> --label <label> [--cache-dir <empty folder>]
pixi run -e ros python ros/scripts/sifly_loop_gate.py compare <a.json> <b.json> --folder <folder>
pixi run -e ros python ros/scripts/sifly_loop_gate.py realtime-again <raw.json> --folder <folder>
```

The folder must be outside the repository: the result holds the observer estimates of the
controller, which are values of the reduced model. The results of 2026-12-17 are in
`docs/validation/sifly_loop.md`, sections 5 (first loop) and 6 (real time and start).
