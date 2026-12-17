# The real controller as the swappable ROS node: design (APPROVED 2026-12-16)

Date: 2026-12-16. State: APPROVED by Denis 2026-12-16 ("yes"). BUILT on the branch `controller-node` (HS) and `hs3-contract` (fcs-sandbox2, local, not pushed) 2026-12-17; HS MERGED to `main` 2026-12-17 (3f19be5a); `hs3-contract` not merged (block "Built", section 17). Plan: `docs/superpowers/plans/2026-12-17-controller-node.md` (accepted by Denis 2026-12-17, "ok subagent"). Revised on 2026-12-16 with his decisions D4, D5 and D6
("yes" to all), the ruling on the sequence (13.2) and the facts of the sister SiFly design.
At the approval nothing was built; section 17 tells what is built now.

This design builds on the ROS node design (`docs/superpowers/specs/2026-12-15-ros-node-design.md`
of hydrosandbox3, `main` fd782a02; below "ROS design"): its sections 5.3, 5.4, 9 and its block 11
(rulings P1 to P20, open points 11.7). The facts come from the recon report
`~/claude-scratch/2026-12-16/next-recon/controller-node.md` (below "recon"; confidential, local
only) and from the sister design `~/claude-scratch/2026-12-16/designs/2026-12-16-sifly-craft-design.md`
(below "SiFly design"). Each fact gives its file and line, or the section that gives it.

Words:
- "HS" is hydrosandbox3 (`/home/denis/myGit/hydrosandbox3`).
- "FS2" is fcs-sandbox2 (`/home/denis/chGit/fcs-sandbox2`, branch `ros-sim`, e19fdcbf).
- "PYC" is fcs-poc-pycontrol (`/home/denis/chGit/fcs-poc-python-workspace/fcs-poc-pycontrol`,
  branch `ros-sim`, b3dbdf1).
- "Firmware" is fcs-poc-software (`/home/denis/chGit/fcs-poc-software-workspace/fcs-poc-software`,
  branch `sifly-ros-sim`, 86d15a9). We never write there.
- "Adapter" is the new controller node of this design.
- "Reduced model" is the SiFly reduced-order model inside the controller (the "throttle ROM" of
  FS2, `fcs_vessels/sifly/rom.py`).
- "Proposal for the firmware" marks an item for the firmware. Section 12 lists them all.
- "My call" marks a decision of the writer that Denis did not state. Each one has its reason.
- "Decision of Denis" marks a decision of 2026-12-16 (Q4, Q5, Q6, D4, D5, D6, and the status rule
  P7 of the ROS design). Section 13.1 lists them.

## 1. Intent

Denis wants to continue the controller work on the SiFly. The controller is a ROS node that we
can swap (ROS design 1). The plant node, the M7 stand-in and the contract
`MpcState`/`MpcSetpoint` exist and run (ROS design 11). The only controller today is the trim
controller. It has no feedback, so no craft stays in flight (ROS design 11.7 item 1).

This design connects the real SiFly controller to the HS plant. The controller is the tracking
MPC of FS2 (PYC `TrackingMpc` through the `tracking` strategy of
`packages/fcs-apps/src/fcs_apps/compositions/sifly.py`). This gives:

1. The first closed loop on a target craft, with a real control law.
2. A first measurement of the gap between the reduced model (identified on the FS2 plant) and the
   HS plant.
3. A craft in flight for the realtime gates of the ROS design that failed or that could not
   run (ROS design 11.2, gate b; 11.7 item 2).

## 2. What exists (facts)

HS (`main` fd782a02):
- The plant node, the stand-in node and the trim controller are in the package `hs_plant`
  (`ros/src/hs_plant/hs_plant/`). The stand-in rule is `hydrosandbox.plant.StandIn`
  (`src/hydrosandbox/plant/standin.py`). The stale limit is the fixed `STALE_S = 0.050`
  (`standin.py:72`). The recover count is `RECOVER_COUNT = 5` (`standin.py:75`). The default
  `Run.controller_period_s` is 0.02 s (`run.py:112`; ruling P18). `StandIn` gives a warning when
  the stale limit is less than two periods (`standin.py:115-118`). The stand-in node puts this
  warning in the status `hs_m7_standin: periods` (`standin_node.py:246-249`).
- The stand-in counts the states from 0 in each epoch, by the order of the states
  (`standin.py:158-161`). The trim controller counts by `t_ns`: + 1 for a larger `t_ns`, the
  same count for an equal `t_ns`, 0 for a smaller `t_ns` (`trim_controller.py:87-96`).
- The plant core: `Plant.step` gives `sim.advance(state, command, ...)` the last accepted command
  (`core.py`, `step`); before the first command the plant waits; `_base` is the command of the
  trim (`core.py`, `__init__`). `StepRecord` (`core.py:85-108`) has no command field.
- `PlantTruth` (`ros/src/hs_interfaces/msg/PlantTruth.msg`): stamp, epoch, step, `command_active`,
  position, quaternion (scalar first), body velocity, body rate. `truth_msg` and `record_of`
  (`ros/src/hs_plant/hs_plant/convert.py:103-136`) convert between it, `ActuatorState` and
  `StepRecord`.
- QoS: `/fcs/mpc/state` is published RELIABLE, depth 10, volatile; `/fcs/mpc/setpoint` is read
  RELIABLE, depth 10, volatile (`RELIABLE_QOS`, `plant_node.py:98`; `standin_node.py:122,
  129-130`).
- `loop.launch.py` always starts three nodes, the trim controller included.
- `hydrosandbox.sim.body.quaternion(roll, pitch, yaw)` and `roll_pitch(q)` (`sim/body.py:266, 290`);
  `hydrosandbox.export.scene.scene(craft, mesh)` gives `FlapScene` (`hinge_a`, `hinge_b`),
  `RadarScene`, `PropellerScene`, and `mass_totals(scene)` gives `MassTotals` (`docs/interface.md:
  483-495`); `Simulator.linearize(trim)` gives a `Jacobian` with the rows `force_x` ...
  `moment_z` about the body origin in body axes (`sim/trim.py:205-227`).

SiFly design (the sister design, facts given to this design on 2026-12-16):
- Files: `vessels/sifly/sifly.py` (craft file), `vessels/sifly/plant.py` (run file).
- Names: things `elevator_p`, `elevator_s`, `shaft`; controls `elevator_p_cmd`, `elevator_s_cmd`,
  `shaft_cmd`. HS always adds `_cmd` to a thing name, so the firmware name `shaft_speed` cannot be
  made. The map to the firmware controls is by index (SiFly design 5.3).
- The run file writes the state and control tuples in the order of the MPC, not in the order of
  `craft.controls()` (`hs describe` gives `shaft_cmd` first; SiFly design 5.3). The states are
  the 13 `TRUTH_NAMES`, `elevator_p.angle`, `elevator_s.angle`, `shaft.speed`; the controls
  `elevator_p_cmd`, `elevator_s_cmd`, `shaft_cmd`; each scale 1; `controller_period_s=0.05`.
- Time step: 5 ms by default, valid 4.0 to 11.2 m/s; a 2.5 ms setting as a craft parameter for
  higher speeds (SiFly design T1, T2). 0.05 s is 10 steps at 5 ms and 20 steps at 2.5 ms.
- The elevator is one welded part. Each panel turns the surface normals of its rings (a
  small-angle model: the geometry does not move; `walree1999` §5.3, SiFly design 7.6 way C).
- Elevator sign: a positive angle is right hand about body +y: the panel leading edge goes up and
  its trailing edge goes down (+z) (SiFly design 5.2, "positive = nose up" of the panel).
- The shaft is first order 0.1 s with no ramp and no power limit (SiFly design F4, its decision 7).
- The first version is foilborne only.

FS2 and PYC:
- The old controller node `ControllerNode` (`packages/fcs-apps/src/fcs_apps/ros/controller.py`)
  reads `fcs/sample` (sensor values) and makes its state with `RadarAdapter`
  (`compositions/radar.py:25-87`). It builds its strategy with `load(vessel).controller()`,
  `plan.subject(Path(cache_dir), weights, True)` and `plan.build(subject, Path(cache_dir))`
  (`controller.py:38, 69-72`). It steps on the first sample at or after each 50 ms tick
  (`controller.py:202-203, 238`).
- `TrackingStrategy.step(x, u, setpoint)` calls `mpc.step(x, refs, applied=u)` with no interval
  (`compositions/strategies.py:529-539`). It returns a dict by plant name (`elevator_P`,
  `elevator_S`, `shaft`: `rom_to_plant(model_t)`). Its `setpoint` is a dict with the keys
  `height`, `speed`, `turn_rate` (`composition.default_setpoint`, `sifly.py`).
- PYC `TrackingMpc.step` takes `applied` and `interval` (`control/mpc/tracking/controller.py:
  123-124`); `applied` is used only by the observer (line 140). The observer predicts the next
  state from the last state under `applied`, "the command held since" (`control/mpc/observer.py:
  140-142`), and skips a transition when the interval is more than 20 % from the design sample
  (`observer.py:167-175`). With no interval it takes the design sample.
- The `tracking` strategy flies `OnRom(tracking_mpc, throttle_rom)`. `throttle_rom` appends the
  measured shaft speed to `u` as the applied shaft command (`sifly.py`, function `throttle_rom`).
- `SAMPLE, STAGES = 0.05, 20` (`fcs_vessels/sifly/control.py:52`). Observer: axes (0, 2, 3, 4, 5),
  time constant 1.0 s, limits (30, 0, 90 N, 12, 80, 12 N m) (`control.py`, `OBSERVER_AXES`,
  `OBSERVER_TIME_CONSTANT`, `OBSERVER_LIMIT`). The FS2 test
  `test_the_observer_limits_cover_the_rom_gap_at_every_level_speed`
  (`packages/fcs-vessels/tests/test_sifly_plant.py:598`) checks that the residual wrench of the
  reduced model at the FS2 plant trims (axes X, Z, M) is at or below these limits.
- Default setpoints: height 0.20 m, speed 6.0 m/s, turn rate 0
  (`packages/fcs-apps/ros/README.md:57-62`). "Speed" is the surge `u` of the body (`sifly.py`,
  "The MPCs track the surge for the operator's speed"). (Corrected 2026-12-17: see 17.3 item 9.)
- The first start builds the terminal set, about 4 min; the cache is `.cache/fcs/mpc/sifly`
  (75 MB) (`packages/fcs-apps/ros/README.md:50-52`; recon 1.5).
  (Corrected 2026-12-17: see 17.3 item 6.)
- Step time of the tracking MPC on the host: median 3.8 to 4.4 ms; the largest step 70 ms in one
  reference flight (recon 1.5).

Firmware:
- `MpcState` is `uint32 n_x`, `uint32 reserved`, `uint64 t_ns`, `float32[32] x`. `MpcSetpoint` is
  `uint32 status` ("0 = converged"), `uint32 state_seq`, `uint32 solve_time_us`, `uint32 n_u`,
  `uint64 t_ns`, `float32[8] u` (`interfaces/product_interfaces/msg/`). The controls are
  `[elevator_p_cmd, elevator_s_cmd, shaft_speed]`; the states are `x0..x15`
  (`interfaces/vessel/sifly.yaml`).
- The M7 uses a setpoint only when `fresh && status == 0 && n_u == N_U`
  (`fw/m7-rt/src/main.c:104-105`). The M7 freshness monitor counts each new publish of the cell
  (the seqlock counter), not a newer `state_seq` (`fw/m7-rt/src/mpc_link.c:51-58`;
  `fw/common/src/setpoint_monitor.c:12-42`; recon 2.2).

## 3. Goals, non-goals, anti-goals

Goals:
1. The FS2 tracking MPC flies the HS SiFly through the M7 contract. The plant node and the
   contract messages `MpcState`, `MpcSetpoint` do not change. The stand-in fills 19 states
   (D4, 6.1 item 3).
2. The craft file of HS and the model inside the controller agree on each item of section 7.
   Each item has a test. No item is checked by eye.
3. A first closed loop with a stated success rule (section 8), first in lockstep, then in
   real time.
4. The realtime gates of the ROS design run again with a craft in flight (section 9).
5. The gap between the reduced model and the HS plant becomes visible as numbers (the observer
   estimate against its limits).

Non-goals:
- An estimator. The adapter gets the true state from the stand-in (ROS design 5.4). Section 5.5
  says what the truth hides.
- A change in the firmware repository. Section 12 gives proposals only.
- A new identification of the reduced model on HS. This is a later design (section 8.4).
- The SiFly craft file and run file. They come from the SiFly design. This design adds three
  state entries to the run file (6.1 item 3).
- Takeoff, the hull, the `float` and `contact` launches of FS2 (the SiFly is foilborne only).
- The other FS2 strategies (`mpc`, `lqi`, `tracking_lqi`, `takeoff`) and the other vessels.
- Live tuning (`tuning.*`), the controller document and the foxglove view of the old node.

Anti-goals:
- A translation layer of names, signs or origin between the HS craft and the controller model
  (ROS design 3). A difference is a fault, found by a test of section 7. The one name
  difference (`shaft_cmd` against `shaft_speed`) is a map by index, as the contract is.
- A second copy of a firmware message.
- A shim in HS. A changed surface (the stale limit, the sequence of the stand-in, `StepRecord`)
  deletes the old one and moves its callers in the same commit.
- A change in PYC. `TrackingMpc.step` already takes `interval` and `applied`.

## 4. Constraints

- HS rules (`CLAUDE.md`): body axes forward, starboard, down; world NED; no invented physics or
  numbers (each number has an origin or "no source"); refactors with no shim; text in ASD-STE100
  Simplified Technical English; commits one line.
- `src/hydrosandbox` stays free of ROS (`tests/test_import_boundary.py`).
- FS2: work only on a new branch `hs3-contract` from `ros-sim` at e19fdcbf (decision of Denis, Q5:
  a branch is allowed; the name is my call). Nothing is pushed without the word of Denis.
- PYC and the firmware: read only.
- Machine: one GPU of 16 GB for all. The controller process needs no GPU. It runs with
  `JAX_PLATFORMS=cpu` (my call: the cvxpy solver probe can import JAX, recon 1.2; FS2 sets only
  `XLA_PYTHON_CLIENT_PREALLOCATE=false`). One heavy job at a time; memory caps on the gate jobs
  (memory notes of Denis).
- Tests: focused tests per task, the whole tier one time at the end (memory note "full test
  tier once").

## 5. The approaches and the adapter

### 5.1 The three ways (recon 4)

| Way | What | Cost | Gain | Risk |
| --- | --- | --- | --- | --- |
| (a) | The adapter in the HS `ros` environment | A second copy of the FS2 controller stack in the HS lock: PYC and acados-template as path packages from two other checkouts, casadi, beartype, cvxpy and cvxopt (GPL-3.0, design time), fcs-vessels, fcs-apps, trimesh, the acados activation (recon 4 a) | One environment, one zenoh version | The HS lock moves; proprietary path packages enter the HS environment |
| (b) | The adapter in the FS2 `ros` environment, on the HS zenoh router | The node change in FS2 (a branch), the router test, a launch line | No new HS dependency; the solver stack and the SiFly cache exist (recon 4 b) | rmw_zenoh 0.10.5/zenoh 1.9.0 (FS2) against 0.10.6/1.10.2 (HS): not known if they talk; two Python stacks |
| (c) | Wrap the generated C solver in a small node | A new export, acados for x86 at the fork commit, `tracking.c` off Zephyr, a C++ or ctypes node | Runs the code of the board | The C port is older than `TrackingMpc` (no `steady_step`; shaft limit 70 rev/s against 90): the firmware port must be updated first (recon 2.4, 4 c) |

Chosen: (b) (decision of Denis, Q5). Why: the node change is the same as for (a); (b) adds no
dependency to HS and uses the built solver stack and cache. Its one unknown is the zenoh
interoperation. Task 1 of the plan settles it first (5.2). (c) is the first step to software in
the loop, but it waits for a port update in the firmware.

### 5.2 Task 1: the two zenoh versions

The first task of the plan, before any other work. It also makes the FS2 branch `hs3-contract`,
adds `ros-lyrical-rmw-zenoh-cpp` (below) and the firmware base path of `build-ros` (5.3 item 9;
the HS base path comes in plan step 4).

1. Start one router from HS (`pixi run -e ros ros2 run rmw_zenoh_cpp rmw_zenohd`) on a free port
   of 127.0.0.1, not on 7447. Use the router start and the `ZENOH_CONFIG_OVERRIDE` text of
   `ros/tests/conftest.py`.
2. In each environment set `RMW_IMPLEMENTATION=rmw_zenoh_cpp`,
   `ROS_AUTOMATIC_DISCOVERY_RANGE=LOCALHOST` and `ZENOH_CONFIG_OVERRIDE` to that port.
3. FS2 to HS: `ros2 topic pub` of 100 messages of `std_msgs/String` at 10 Hz in FS2
   (`pixi run --locked -e ros`), `ros2 topic echo` in HS. Then the other direction.
4. The real types: 100 `MpcState` messages at 20 Hz by `ros2 topic pub` from HS, `ros2 topic
   echo /fcs/mpc/state` in FS2; and 100 `MpcSetpoint` from FS2 to HS. Compare the type hash of
   the two sides (`ros2 topic info -v`). (A stand-in with no plant publishes no `MpcState`, so
   the test uses `ros2 topic pub`.)

Pass: 100 of 100 messages in each direction, the same type hash, no error line of the router.
Use the installed FS2 lock (`--locked`): a new solve of that lock can move casadi and numpy, and
the solver exports used casadi 3.8.1 and numpy 2.5.3 (recon 2.1). Record the result in the local
record and in `docs/validation/sifly_loop.md` (6.3).

A fact for way (b): the FS2 `pixi.toml` does not name `ros-lyrical-rmw-zenoh-cpp`; it is in the
installed FS2 environment only as a dependency of another package (recon 4 b). Way (b) depends on
it. The branch adds it to `[dependencies]` of the FS2 `pixi.toml` with the installed version
(`==0.10.5`), so that a later solve keeps it, and only when the lock diff moves no other package
(else stop and ask Denis).

Fallback when they do not talk (in this order):
1. Set `ros-lyrical-rmw-zenoh-cpp` in the FS2 `pixi.toml` on the branch to the HS version
   (`==0.10.6`). Do it only when the new lock keeps casadi, numpy, acados-template and PYC equal
   (compare `pixi.lock` before and after). My call: the FS2 side, on the branch. A pin in HS
   would move the HS lock and the ROS tests.
2. Else way (a): build the adapter in the HS `ros` environment with the dependencies of recon
   4 (a). This needs a new word of Denis, because it puts proprietary path packages in the HS
   lock.

### 5.3 The adapter

1. **Where it lives.** In FS2, on the branch `hs3-contract`:
   - `packages/fcs-apps/src/fcs_apps/compositions/contract.py`: `ContractAdapter`, the rule
     with no ROS (testable in pytest).
   - `packages/fcs-apps/src/fcs_apps/ros/contract.py`: the node `ContractControllerNode`, node
     name `fcs_sifly_contract`.
   - `packages/fcs-apps/ros/src/fcs_controller_node/setup.py` and
     `fcs_controller_node/node.py`: a new entry point `sifly_contract` that calls
     `fcs_apps.ros.contract.main("sifly", args)`.
   The node does not import `fcs_apps.ros.controller` or `fcs_apps.ros.visual` (they pull
   `trimesh` and the `fcs_interfaces` types; recon 1.5). It uses `fcs_apps.ros.lifecycle`
   (`answering`, `run_node`) as the old node does.

2. **Topics and QoS** (they must match `hs_plant`, section 2):

   | Topic | Type | Direction (adapter) | QoS |
   | --- | --- | --- | --- |
   | `/fcs/mpc/state` | `product_interfaces/MpcState` | in | RELIABLE, depth 10, volatile |
   | `/fcs/mpc/setpoint` | `product_interfaces/MpcSetpoint` | out | RELIABLE, depth 10, volatile |
   | `/fcs/controller/setpoint` | `hs_interfaces/TrackingSetpoint` (5.4) | in | RELIABLE, depth 1, transient local |
   | `/diagnostics` | `diagnostic_msgs/DiagnosticArray` | out | RELIABLE, depth 10 |

   The node does not use sim time and has no clock topic. Its only time is `t_ns` of the state.

3. **The strategy.** The adapter flies the SiFly tracking MPC on the throttle reduced model
   (`level_t`, `model_t` in `sifly.py`). The branch adds:
   - in `compositions/strategies.py`: `TrackingStrategy.step(x, u, setpoint, interval=None)`,
     which gives `interval` to `mpc.step`. The default `None` keeps the present behaviour of
     the FS2 tests.
   - in `compositions/sifly.py`, in the dict `strategies` of the controller composition: the key
     `"tracking_contract": Plan(tracking, tracking_mpc)`. It has the same subject function as
     `tracking` (so the same cache `<cache_dir>/tracking` and terminal set), and its build is
     `tracking_mpc(subject, directory)` with no `OnRom(throttle_rom)`. Why: `throttle_rom` puts
     the measured shaft speed in `u` as the applied shaft command. The adapter knows the real
     applied command (item 5), so it gives `u` with three values in the order of `model_t`.
   The node builds it as the old node does: `composition = load("sifly").controller()`,
   `plan = composition.strategies["tracking_contract"]`,
   `subject = plan.subject(Path(cache_dir), None, True)`,
   `strategy = plan.build(subject, Path(cache_dir))`, inside `answering(self)`. Then
   `model_t = strategy.mpc.spec.model`.

4. **From `MpcState.x` to the state of the model.** `RadarAdapter` made the state from the
   sensors (recon 1.3). `ContractAdapter` replaces it. It makes the state from the true state of
   the stand-in:
   - It refuses a state with `n_x != 19` (D4: 16 states and 3 applied commands, 6.1 item 3): the
     "no command" setpoint of item 8 and an ERROR line on `/diagnostics`.
   - `x_model = float64(x[0:16])`. At start the adapter checks the layout of `model_t`:
     `model_t.index` of `flight.position`, `flight.q`, `flight.nu` and of the states
     `elevator_P.angle`, `elevator_S.angle`, `shaft.speed` (the FS2 names) must give 0-2, 3-6,
     7-12, 13, 14, 15. A different layout stops the node at start with the reason.
   - North and east (`x_model[0:2]`) are set to 0. This is what `RadarAdapter` does
     (`radar.py:71-72`). Whether the reduced model reads them is not determined (recon 4). My
     call: keep the behaviour on which the model was identified.
   - The quaternion `x_model[3:7]` is made unit again after float32, as `radar.py:57`.
   - A value that is not finite: the MPC is not stepped (as the old node, `radar.py:80-81`: "a
     NaN-seeded solve poisons acados"); the "no command" setpoint of item 8.

5. **The applied command** (D4, decision of Denis 2026-12-16). `x[16:19]` are the commands that
   the plant flew in its last step before the state, in contract order (index 0, 1, 2:
   elevator P, elevator S, shaft; rad, rad, rev/s). The adapter puts them in the control order of
   `model_t`: contract index `i` is the plant name `CONTRACT_CONTROLS[i]`
   (`("elevator_P", "elevator_S", "shaft")`), and `rom_to_plant(model_t)` gives the model control
   of each plant name. This is `u_applied`. The adapter does not use its own last answer. Why
   x13 to x15 are not enough (the reason of D4):
   - The plan of the MPC starts from the measured actuator states x13 to x15. For the plan they
     are enough.
   - The observer needs the command held over the interval (`observer.py:140-142`). The servo is
     first order with 0.02 s, the shaft first order with 0.1 s (`fcs_vessels/sifly/definition.py:
     67, 113-121`; recon 3.2). A state at the end of the interval does not give the command that
     drove the path in the interval. For the shaft the gap is large: after 50 ms a first order of
     0.1 s has made 1 - e^(-0.05/0.1) = 39 % of a step, so `throttle_rom` (measured shaft speed as
     the applied command) tells the observer "no change" while the shaft accelerates.
   - At the start of an epoch the actuators sit at the trim command, which is the fallback
     command. So for the first answer the measured states and the applied command agree. But the
     stand-in stays in the fallback until the 5th fresh setpoint (`standin.py:30-41`): for
     answers 2 to 5 the adapter's own answer is NOT what the plant flew. The same is true in each
     stale period in flight, and for each answer with a status not 0.
   - The plant knows the applied command exactly. On the board the M7 knows it too (firmware
     proposal 12, item 3).

6. **The interval.** `interval_s = (t_ns - t_ns_previous) / 1e9`, from two states of the same
   flight. The adapter gives it to `TrackingStrategy.step`. With no lost state it is exactly
   0.05 s (the stand-in makes a state at each whole controller period of sim time). After a lost
   state it is 0.10 s, and the observer skips that transition (`observer.py:167-175`). This is
   the right result: the observer must not learn from a 100 ms transition with a 50 ms model.

7. **`state_seq` and `t_ns`.** The adapter gives `state_seq = round(t_ns / period_ns)` with
   `period_ns` = `SAMPLE` (0.05 s) in ns, 50,000,000. The stand-in gives the same number (6.1
   item 2; a ruling of this design, 13.2). Rules, in this order:
   - A state whose `t_ns` is more than 1 us from a whole count of `period_ns` is refused: the
     "no command" setpoint of item 8 and an ERROR line on `/diagnostics` "the period of the run
     file is not the period of the controller (50 ms)". 1 us: no source; the stand-in gives
     `t_ns` = `round(time_s * 1e9)` of a whole count of plant steps. With such a run file the
     `state_seq` of the adapter does not name the states of the stand-in, so the stand-in takes no
     answer: in lockstep the plant waits with no end, in real time the stand-in stays in the
     fallback. This is a fault of the configuration; the period test of section 7 finds it before
     a flight.
   - The first state of the node, or a state with `t_ns` smaller than that of the last state (a
     reset: the epoch is not in the contract, and the time of the plant starts again at 0 at a
     reset, ROS design 5.1): a new flight. In the same arrival the adapter calls
     `strategy.start(x_model, u_applied)`, then `strategy.step(x_model, u_applied, setpoint,
     None)`, and publishes the answer. (A start with no answer would hang a lockstep plant at
     that state.) `TrackingMpc.start` makes the observer forget; its first transition is "first
     measurement" and teaches nothing (`observer.py:167-175`).
   - `t_ns` equal to that of the last state: the same state sent again (ruling P14; while the
     plant waits at step 0, and after a build of 4 min the queue can hold many copies).
     (Corrected 2026-12-17: see 17.3 item 6.) The adapter publishes its kept setpoint again. It
     does NOT step the MPC again.
   - `t_ns` larger: a new state. `strategy.step(x_model, u_applied, setpoint, interval_s)`. When
     `interval_s` is more than one period (a lost state): a WARN line; not a refusal.
   - `MpcSetpoint.t_ns` = the `t_ns` of the state (as the trim controller; the adapter has no
     clock of its own). `solve_time_us` = the wall time of `start` plus `step` in us. `n_u` = 3.
     `u[0:3]` = the answer for `CONTRACT_CONTROLS` in that order (rad, rad, rev/s), then zeros to
     8 values, float32.

8. **`status`** (D6, decision of Denis 2026-12-16). The firmware M7 drops a setpoint with
   `status` not 0, and the stand-in mirrors it (ruling P7). `TrackingMpc` flies a certified
   fallback (the last verified plan, then the terminal controller) when a plan does not verify
   (PYC `control/mpc/tracking/controller.py:126-133`). Rules:
   - `status = 0` for each command that the MPC flies: a verified plan, the last plan, or the
     terminal controller. Why: the certified fallback is the safe command of the MPC (gruene2017
     Thm 7.26, as PYC cites it). If the M7 dropped it, the M7 would fly its own fallback: the
     trim in the stand-in, zeros on the board (`fw/m7-rt/src/fallback.c:8-16`). Neither has
     feedback.
   - `status = 4294967295` (`UINT32_MAX`) when the adapter has no command: the strategy raised,
     the answer is not finite, or the state was refused. This is the value of the firmware cell
     when it has no consistent state (`fw/a55-mpc/src/cell.c:260-265`). This "no command"
     setpoint has `state_seq = round(t_ns / period_ns)`, `t_ns` of the state, `n_u = 3` and `u`
     = 8 zeros (finite, so the stand-in counts it: `standin.py:18-29`). The stand-in takes it as
     an answer and does not use it (ruling P7): in lockstep the plant goes on, on the fallback
     command (the trim); in real time the stand-in gives the fallback. So a fault of the adapter
     does not hang a lockstep run; it shows as the fallback on the `/diagnostics` of the stand-in
     and as ERROR on those of the adapter.
   - The source of the command (plan, last plan, terminal controller), the reason, and acados'
     status go to `/diagnostics` (item 10), not into `status`. (`strategy.result` gives
     `accepted`, `source`, `reason`, `status`: `controller.py:224-232` of FS2.)
   - Firmware proposal 12, item 4 gives codes for the M7.

9. **Two message packages from the same definitions.** The FS2 branch builds `product_interfaces`
   from the firmware folder and `hs_interfaces` from the HS folder, as HS builds
   `product_interfaces` (HS `pixi.toml`, task `build-ros`). The FS2 `build-ros` task on the
   branch:
   `colcon --log-base .cache/ros/log build --base-paths packages/fcs-apps/ros/src $FCS_INTERFACES_SRC $HS_INTERFACES_SRC --build-base .cache/ros/build --install-base .cache/ros/install --symlink-install`,
   with the defaults
   `FCS_INTERFACES_SRC = /home/denis/chGit/fcs-poc-software-workspace/fcs-poc-software/interfaces/product_interfaces`
   and `HS_INTERFACES_SRC = /home/denis/myGit/hydrosandbox3/ros/src/hs_interfaces` in a new
   table `[feature.ros.activation.env]` of the FS2 `pixi.toml`. No file is written in the two
   source folders (the build and install folders are under FS2 `.cache/ros/`).

10. **Diagnostics of the adapter.** On `/diagnostics`, one status with the name
    `fcs_sifly_contract: mpc` and `hardware_id` `fcs_sifly_contract`. One message each second of
    wall time, and one on a change of level, at most 10 per second (the rule of ruling P20; the
    adapter has its own copy of the rule, because `hs_plant.diagnostics` is not in FS2):
    - before the first state: level OK, message "ready" (after the build);
    - then: the counts of the steps since the last message by source (`plan`, `last_plan`,
      `terminal`), the largest `solve_time_us`, the count of observer skips and the last skip
      reason, and for each observer axis (X, Z, L, M, N) the estimate and its ratio to its
      limit, as `KeyValue` pairs;
    - level WARN when a source was not "plan", or an estimate is at 0.99 of its limit or more
      (0.99: no source); level ERROR for a refused state or a strategy error.
    The gates of section 9 read these values. The type is standard, so HS reads it with no FS2
    message.

11. **Parameters.** `cache_dir` (default `<FS2 root>/.cache/fcs/mpc/sifly`, the default of the old
    node, so the terminal set of the old node serves when it is current). Nothing else. The
    setpoints come from the topic (5.4). The period is `SAMPLE`.

Signatures (no code here):

```python
# packages/fcs-apps/src/fcs_apps/compositions/contract.py
CONTRACT_CONTROLS: Final = ("elevator_P", "elevator_S", "shaft")  # plant names, contract index 0, 1, 2
APPLIED: Final = slice(16, 19)
N_X: Final = 19

@dataclass(frozen=True)
class Arrival:
    kind: Literal["new", "again", "start", "refused"]
    seq: int
    x: np.ndarray | None          # the 16 states of model_t, float64
    applied: np.ndarray | None    # 3 values, float64, the control order of model_t
    interval_s: float | None      # None for "start"
    reason: str                   # "" or the reason of a refusal or a WARN

class ContractAdapter:
    def __init__(self, model: Model, period_s: float) -> None: ...   # checks the layout
    def arrive(self, t_ns: int, n_x: int, x: Sequence[float]) -> Arrival: ...

# packages/fcs-apps/src/fcs_apps/ros/contract.py
class ContractControllerNode(Node):
    def __init__(self, vessel: str) -> None: ...
def main(vessel: str, args: list[str] | None = None) -> None: ...

# packages/fcs-apps/src/fcs_apps/compositions/strategies.py (changed)
class TrackingStrategy:
    def step(self, x, u, setpoint, interval: float | None = None): ...
```

### 5.4 The setpoints (decision of Denis, Q6)

A topic on the controller side only, outside the M7 contract. The plant and the stand-in do not
read it. The message lives in `hs_interfaces` for now, as the sensor messages (ROS design 9,
decision 1). It moves to the firmware `interfaces/` when the firmware has a path for setpoints
(firmware proposal 12, item 2).

`ros/src/hs_interfaces/msg/TrackingSetpoint.msg`:

```
# The setpoints of a tracking controller. Controller side only: the M7 contract (MpcState,
# MpcSetpoint) does not carry them. The order is the order of the offsets of the solver export
# (height, turn rate, speed; layout of v16-rossim, lines 41-43).
float64 height_m        # height of the body origin above calm water, m (= -down of the body origin)
float64 turn_rate_rads  # yaw rate r of the body, rad/s; positive: the bow turns to starboard
float64 surge_ms        # body forward velocity u of the body origin, m/s
```

- The adapter gives the strategy the dict `{"height": height_m, "speed": surge_ms, "turn_rate":
  turn_rate_rads}` (the keys of `composition.default_setpoint`).
- Name of the field `surge_ms`, not `speed_ms` (my call): the MPC tracks the surge for the
  "speed" of the operator (`sifly.py`). A field name tells the truth (ruling P9).
- Before the first message the adapter uses `composition.default_setpoint` (height 0.20 m, speed
  6.0 m/s, turn rate 0). Section 7 checks that they are the trim of the run file.
  (Corrected 2026-12-17: see 17.3 item 9.)
- A value outside `SETPOINT_RANGES` of `sifly.py` (height 0.05 to 0.50 m, speed 4 to 15 m/s,
  turn rate -1.571 to 1.571 rad/s) or not finite is refused: the adapter keeps the last setpoint
  and writes a WARN line (my call: the old node refused it through the parameter range).
- The HS SiFly at its default step of 5 ms is valid from 4.0 to 11.2 m/s only (SiFly design T1).
  The adapter does not know the step of the plant. So a speed setpoint above 11.2 m/s needs the
  run file at the 2.5 ms setting; the person or the gate script must keep to it (a stated limit,
  14).
- The turn rate goes through the slew of `TrackingStrategy` (1 rad/s², `TURN_SLEW`), as in
  the old node.
- QoS transient local, depth 1: a controller that starts later gets the last setpoint.

### 5.5 What the truth hides (no estimator in this design)

The adapter gets the true state. Compared with the old `RadarAdapter` on sensor values, the
truth hides:
- the radar height: the truth is the height of the body origin above calm water (the mean
  level). In waves the radar pair sees the local surface (`radar.py:59-67`). So in a sea the
  MPC holds the height above the mean level, not above the water under the craft. A sea gate
  (section 9) measures the plant and the loop, not the behaviour of the real boat;
- the noise, the delay, the rate and the status of each sensor (A121 at about 380 Hz with its
  delay; VN-300), the drop-outs and the ACQUIRING samples (ROS design 11.7 item 13);
- the lever arm of the VN-300 (`radar.py:68-69`);
- the velocity: the truth gives the body velocity of the origin directly;
- north and east: the truth gives the run position; the adapter sets them to 0 (5.3 item 4).
The old FS2 SiFly simulation had no sensor noise either (`sifly.py:116-123`; recon 1.3). An
estimator is a later design (ROS design 3, non-goals).

### 5.6 The start of the loop and the launch

Two environments, so two commands and the router for a person (my call: one pixi environment
cannot run the Python stack of the other; the script that starts both is a gate script only,
6.3).

```sh
# Terminal 1, HS root: the router
pixi run -e ros ros2 run rmw_zenoh_cpp rmw_zenohd
# Terminal 2, HS root: the plant and the stand-in, no trim controller
pixi run -e ros ros2 launch hs_plant loop.launch.py run:=vessels/sifly/plant.py controller:=none [mode:=lockstep]
# Terminal 3, FS2 root: the adapter
RMW_IMPLEMENTATION=rmw_zenoh_cpp JAX_PLATFORMS=cpu pixi run --locked -e ros ros2 run fcs_controller_node sifly_contract
```

- `loop.launch.py` gets the argument `controller`: `trim` (default, the trim controller as
  today) or `none` (no controller node). Any other value stops the launch with the reason.
- FS2 sets `ROS_AUTOMATIC_DISCOVERY_RANGE=LOCALHOST` already (FS2 `pixi.toml`). The branch does
  not set `RMW_IMPLEMENTATION` in the FS2 activation, because the FS2 simulator uses fastrtps.
  The command line sets it.

The build of the controller: the node builds the solver and, the first time, the terminal set
(about 4 min) in its constructor, before it subscribes to `/fcs/mpc/state`.
(Corrected 2026-12-17: see 17.3 item 6.) Then it publishes "ready" (5.3 item 10).

Lockstep: start in any order. The plant waits at step 0 for an answer; the stand-in sends the
state of step 0 again for each repeat of step 0 (ruling P14). When the adapter is ready it
answers that state (`t_ns` 0, `state_seq` 0), and the loop goes on. No reset is needed.

Real time: start the adapter first and wait for "ready" on `/diagnostics`; then launch the plant
and the stand-in. The stand-in sends the fallback command (the trim command of the run file) from
step 0, and leaves the fallback at the 5th fresh setpoint (0.20 to 0.25 s at 50 ms). With
`state_seq` from `t_ns` (6.1 item 2) an adapter that starts after the plant names the right
states, so the stand-in leaves the fallback after 5 answers with no reset (this closes the
limit "a late realtime controller needs a reset" of ROS design 11.5 and 11.7 item 20, for real
time). But until then the plant flies the trim command with no feedback, which does not hold a
craft (ROS design 11.5), so the craft can be far from the trim. The rule for a person: if the
adapter was not ready before the plant, call `/fcs/plant/reset` after "ready". The gate script
does: adapter ready, then launch, then wait for a `PlantTruth` with `step > 0`, then the reset,
then it measures that epoch (as the gates of ROS design 11.4 call 19).

GPU: two HS processes (plant, stand-in) with a full simulator each (776 MiB each with the MiniPOC,
ROS design 11.5; not measured with the SiFly). (Corrected 2026-12-17: see 17.3 item 8.) The
adapter takes none.

## 6. Changes in HS

### 6.1 `hydrosandbox.plant`

1. **The stale limit in periods** (decisions of Denis Q4 and D5, 2026-12-16). `Run` gets the
   field `stale_periods: int = 2`. The stale limit of the stand-in is
   `stale_periods * controller_period_s`, for each run.
   - Delete `STALE_S` (`standin.py:72`; the export in `plant/__init__.py:18, 24`;
     `docs/interface.md:545`). No shim (D5). `RECOVER_COUNT = 5` stays.
   - `Run` refuses (`InvalidDefinition`, field `stale_periods`): a value that is not an `int`
     (a `bool` also) and a value below 2. Why below 2 (my call): at a stale limit equal to one
     period the stand-in went to the fallback one time in 3 runs of 60 s (ROS design 11.2 gate a,
     11.7 item 3). So a value below 2 is refused, not warned.
   - Delete `StandIn.warning`, the log line of the stand-in node (`standin_node.py:110-111`), the
     status `hs_m7_standin: periods` (`standin_node.py:246-249`) and their README text
     (`ros/README.md:181-183`). With the refusal they can never fire.
   - The stale test stays "more than the limit, in whole ns" (`standin.py:219`). At 50 ms and
     2 periods (100 ms), one late or lost answer does not start the fallback; the second does.
   - What moves on purpose (D5; frozen values are a guard, not a limit):
     - each run at the default 20 ms: the stale limit goes from 50 ms to 40 ms. The MiniPOC run
       file is such a run. This departs from the firmware (`FCS_MPC_STALE_MS` 50 at a period of
       20 ms, 2.5 periods): firmware proposal 12, item 1.
     - the ROS tests at `TEST_PERIOD_S` 0.05 s (`ros/tests/ros_minipoc.py:60`,
       `tests/plant/test_standin.py:49`): from 50 ms (one period) to 100 ms.
     - `tests/plant/test_standin.py` (the import of `STALE_S`, the assert at line 149, the stale
       cases; the warning test at line 341 is deleted), `tests/plant/test_run.py` (the new
       field), `ros/tests/test_loop.py` (step counts of the stale cases), `ros/README.md:143`
       ("the stale limit 50 ms").
   - The SiFly run file keeps the default `stale_periods`: a stale limit of 100 ms at 50 ms.
     This closes the open point O4 of the SiFly design ("`controller_period_s = 0.05` equals
     `STALE_S`").

2. **The sequence of the stand-in from the step** (my call; accepted as a ruling of this design
   on 2026-12-16, 13.2). Today the stand-in counts the states by their order
   (`standin.py:158-161`) and the trim controller counts them by `t_ns`. If the stand-in drops a
   truth (`standin_node.py:153-172`) or the transport loses a state, a counting controller is one
   behind for the rest of the epoch, and each answer names the state before (a silent error: the
   stand-in takes it as fresh). New rule: `StateOut.seq = record.step // period_steps`, the index
   of the controller instant in the epoch (`period_steps = round(controller_period_s / dt_s)`, as
   today). A controller computes the same number from `t_ns` and the period:
   `round(t_ns / period_ns)`. So:
   - a lost state makes a gap in the sequence, not an offset;
   - a controller that starts after step 0 names the right states. In real time this removes the
     need for `/fcs/plant/reset` after a late controller (ROS design 11.5; `ros/README.md:172-178`;
     11.7 item 20). In lockstep the plant sends again only the record of step 0, so a controller
     that starts after step 0 still gets no state (unchanged);
   - the trim controller moves to the same rule (`state_seq = round(t_ns / period_ns)`, the
     period from its run file). Its counting rule (`trim_controller.py:87-96`, `_seq`,
     `_last_t_ns`) is deleted, and its module docstring and `ros/README.md:156-159` follow.
   The map `_sent` keeps its key (the sequence). Tests: 10.

3. **The applied command as a state source** (D4, decision of Denis 2026-12-16; the SiFly design
   points to this item).
   - **The name.** A new kind of `StateEntry.source`: `"<control>.applied"`, where `<control>`
     is the name of a control of the craft (`Control.name`). For the SiFly:
     `"elevator_p_cmd.applied"`, `"elevator_s_cmd.applied"`, `"shaft_cmd.applied"`. The value is
     in the unit of the control (rad for an angle, rev/s for a speed), times the scale of the
     entry. `Run._check_states` accepts these names, in addition to `TRUTH_NAMES` and the thing
     signals; its refusal text lists them. A name like `"<thing>.applied"` or
     `"<unknown>.applied"` is refused.
   - **Where the core gets the value.** `StepRecord` gets the field
     `command: Mapping[str, float]` (read-only, by control name, in the order of the craft): the
     values of the `Command` that `sim.advance` used for the step that made this record, as the
     plant gave them to `advance`. At step 0 (no step yet, also after a reset) it is the command
     of the trim (`Plant._base`), which is also the fallback command of the stand-in. `Plant._made`
     fills it from the `command` of `step`; `_remade` keeps it (a command accepted while the plant
     waits has not flown yet). `Plant.warm` does not change it.
   - **The way to the stand-in.** The stand-in node makes its records from `PlantTruth` and
     `ActuatorState` (`record_of`). `PlantTruth` gets two fields:
     `string[] command_names` and `float64[] command_values` (rad or rev/s), filled by
     `truth_msg` and read by `record_of` (unequal counts: `ValueError`, as for `ActuatorState`).
     My call: `PlantTruth`, not `ActuatorState`. Why: `PlantTruth` is the plant-only message
     (ROS design 5.3); `ActuatorState` is a candidate to move to the firmware (ROS design 9,
     decision 1), and a real actuator does not report its command.
   - **The stand-in.** `StandIn.state_due` gives `x[i] = scale * record.command[<control>]` for
     an entry `"<control>.applied"`.
   - **What the value is.** In lockstep the plant waits at each controller instant for the
     answer, then flies all the steps of the period with it (the stand-in sends the same values
     after each record of the period). So at instant n+1 the value is the answer to state n, held
     for the whole interval: exact. (Corrected 2026-12-17: see 17.3 item 3.) In fallback it is
     the trim command: exact. In real time the answer arrives inside the interval (about 4 ms of
     solve, recon 1.5, plus the transport), so the first step or steps of the interval flew the
     command before; the value is the command of the last step of the interval. A stated limit
     (14).
   - **Before the limit of the actuator.** The value is the command given to `advance`. The step
     limits a command outside the limits of its actuator and writes a health line (`Command`,
     `sim/actuators.py:78-100`). The MPC bounds (±0.349 rad, 0 to 90 rev/s; recon 2.2 and the
     SiFly limits ±20 deg = ±0.3491 rad, 0 to 90 rev/s) and the trim are inside the limits, so
     this does not occur in the loop of this design. A stated limit (14).
   - **The SiFly run file** adds three entries after its 16 states: `StateEntry("elevator_p_cmd.applied", 1.0)`,
     `StateEntry("elevator_s_cmd.applied", 1.0)`, `StateEntry("shaft_cmd.applied", 1.0)`. So
     `n_x` = 19 (D4). This changes the run file of the SiFly design (its T-7 "16 states" becomes
     19).
   - **Cost:** each place that makes a `StepRecord` gets the field: `core.py` (`_made`),
     `convert.py` (`record_of`), the tests that make records (`tests/plant/test_standin.py`
     `_record` uses `dataclasses.replace` of a real record; `ros/tests/test_convert.py`).
     `docs/interface.md` gets the field. A flight does not change (the digest gate of
     `scripts/plant_gate.py` keeps 0 of 480).
   - Tests: 10.

Signatures (changed):

```python
@dataclass(frozen=True)
class Run:
    simulator: Simulator
    trim: Trim
    sea: Sea | None = None
    controller_period_s: float = 0.02
    stale_periods: int = 2
    states: tuple[StateEntry, ...] = ()
    controls: tuple[ControlEntry, ...] = ()

@dataclass(frozen=True)
class StepRecord:
    epoch: int
    step: int
    time_s: float
    truth: Truth
    actuators: Mapping[str, float]
    command: Mapping[str, float]      # new: the command of the step that made the record
    samples: tuple[Sample, ...]
    health_lines: tuple[HealthLine, ...]
    command_active: bool
    notes: tuple[str, ...]

class StandIn:
    def __init__(self, run: Run) -> None: ...
    @property
    def stale_s(self) -> float: ...        # stale_periods * controller_period_s
    # `warning` is deleted
```

`PlantTruth.msg` (two new lines at the end):

```
string[] command_names          # the controls of the craft, in the order of the craft
float64[] command_values        # the command of the step that made this record: rad or rev/s
```

### 6.2 `hs_interfaces`

- `msg/TrackingSetpoint.msg` (5.4).
- `msg/PlantTruth.msg`: `command_names`, `command_values` (6.1 item 3).
- No change to `ActuatorCommand`, `ActuatorState`.

### 6.3 `hs_plant`, the gates, the documents

- `launch/loop.launch.py`: the argument `controller` (`trim` or `none`; 5.6).
- `hs_plant/convert.py`: `truth_msg` and `record_of` with the command (6.1 item 3).
- `hs_plant/standin_node.py`: the warning and the `periods` status deleted (6.1 item 1).
- `hs_plant/trim_controller.py`: the sequence from `t_ns` (6.1 item 2).
- `ros/scripts/sifly_trim_export.py` (new): loads the SiFly run file and writes a JSON with the
  state of step 0 (the 19 values of `StandIn.state_due` of `Plant(run).record`), the trim command
  in contract order, the trim pitch, speed and height. Input of the check 8.1.
- `ros/scripts/sifly_loop_gate.py` (new): the gates of section 9. It starts the FS2 adapter as a
  subprocess: `pixi run --manifest-path $FCS_SANDBOX2/pixi.toml --locked -e ros ros2 run
  fcs_controller_node sifly_contract`, with `FCS_SANDBOX2` (default `/home/denis/chGit/fcs-sandbox2`),
  `RMW_IMPLEMENTATION=rmw_zenoh_cpp`, the `ZENOH_CONFIG_OVERRIDE` of its router,
  `JAX_PLATFORMS=cpu`, and an environment from which the variables that the HS pixi activation
  sets are removed. The script finds them as the difference between `os.environ` and the
  environment of a shell with no pixi activation, and writes the list in its log. It waits for
  the status `fcs_sifly_contract: mpc` with the message "ready" before it launches the plant. It
  needs the FS2 checkout and is not in `test-ros`. It runs one heavy job at a time.
- `ros/README.md`: the stale rule, the three commands of 5.6, the start rules, the restart rule
  of a late controller (6.1 item 2), the `controller` argument.
- `docs/interface.md`: `STALE_S` out; `Run` with `stale_periods`; `StandIn.stale_s`;
  `StepRecord.command`.
- `docs/validation/sifly_loop.md` (new): the record of sections 7 to 9, with the HS values and
  the verdicts only; the values of the reduced model go to a local record (section 7).
- A note in section 9 of the ROS design that points here for decision 4 and the stale limit,
  and in 11.5 and 11.7 item 20 for the late controller.

## 7. What must agree, and the test of each item

The reduced model and the HS craft must agree on each item of recon 3.2. Two environments cannot
import each other. So the FS2 branch writes the facts of its model to a file, and HS tests read
it:

- FS2: `packages/fcs-apps/ros/export_contract_model.py <out>` (branch `hs3-contract`) writes
  `controller_model.json`: the FS2 commit, the PYC commit, and the values of the table below,
  each with its FS2 source name, from `fcs_vessels.sifly.definition`, `fcs_vessels.sifly.control`,
  `fcs_vessels.sifly.rom` and the throttle model (`level_t`); the reference attitude (row "Axes
  and quaternion"); and the six control derivatives of the reduced model at its level trim (the
  sign test below).
- HS: the file stays OUTSIDE the repository until Denis says else (open point 12: it holds data
  of a confidential model). Its path is the environment variable `FCS_SIFLY_CONTROLLER_MODEL`
  (default `~/claude-scratch/sifly-controller-model/controller_model.json`, my call). The test is
  `tests/plant/test_sifly_agreement.py`, mark `plant_run` (it needs the SiFly run file; it skips
  with no `HS_STORE` or no model file, as the MiniPOC run-file test, ruling P2). A skip is not a
  pass: the gate of the first loop (8.3) needs a run of this test with the file, and the record
  says so. (Corrected 2026-12-17: see 17.3 item 5.)
- The firmware file `interfaces/vessel/sifly.yaml` is read from
  `$FCS_INTERFACES_SRC/../vessel/sifly.yaml` (the HS variable of the firmware checkout, HS
  `pixi.toml`), read only.
- The record in the repository (`docs/validation/sifly_loop.md`) gives the HS values and the
  verdicts only. The values of the reduced model (derivatives, observer estimates, the trim of
  the model) go to a local record beside the JSON, until Denis says else (open point 12).

The HS side uses `run = hs.plant.load_run("vessels/sifly/plant.py")`, `sc =
hydrosandbox.export.scene.scene(run.simulator.craft, run.simulator.mesh)` and the craft parts.

| Item (recon 3.2) | Test in `test_sifly_agreement.py` | Tolerance |
| --- | --- | --- |
| Controls by index | `run.controls` = `elevator_p_cmd`, `elevator_s_cmd`, `shaft_cmd`, each scale 1; their count = the count of `controls` of `sifly.yaml` (3); the name pairs by index are the table `(elevator_p_cmd, elevator_p_cmd)`, `(elevator_s_cmd, elevator_s_cmd)`, `(shaft_cmd, shaft_speed)` in the test, so a new or moved firmware control fails the test. The JSON gives the plant names of the model controls (`elevator_P`, `elevator_S`, `shaft`) in contract order | exact |
| States by index | `run.states` sources = the 13 `TRUTH_NAMES`, `elevator_p.angle`, `elevator_s.angle`, `shaft.speed`, `elevator_p_cmd.applied`, `elevator_s_cmd.applied`, `shaft_cmd.applied`; each scale 1; the JSON layout of `model_t` gives 0-2, 3-6, 7-12, 13, 14, 15 | exact |
| Period | `run.controller_period_s` = JSON `sample` (0.05 s) and a whole count of `dt_s`; `run.stale_periods` = 2 | 1e-12 s |
| Units of u | `elevator_p_cmd`, `elevator_s_cmd` command flap angles (rad); `shaft_cmd` commands the propeller speed (rev/s) | exact |
| Axes and quaternion (across the two sides) | the JSON holds a reference attitude made by PYC: roll 0.1, pitch 0.2, yaw 0.3 rad (test values, no source), its quaternion (scalar first, body to NED), and the NED images of the body vectors (1, 0, 0), (0, 1, 0), (0, 0, 1). HS makes the quaternion with `hydrosandbox.sim.body.quaternion(0.1, 0.2, 0.3)` and the images from it, and compares. The JSON also gives `down = -height` and the `nu` order (u v w p q r) of the PYC layout | 1e-12 |
| Axes and quaternion (inside HS) | the state of step 0 (`StandIn.state_due` of `Plant(run).record`): `roll_pitch(x[3:7])[1]` = the trim pitch of the run file; `x[2]` = -(trim height); `x[7]` = the surge of the trim = trim speed x cos(trim pitch) (the run file pins the speed U = abs(nu)). Corrected 2026-12-17 (decision of Denis): the first wording named the speed U | 1e-6 rad, 1e-6 m, 1e-6 m/s (float32 of x) |
| Body origin | the radar parts `a121_left`, `a121_right` at (0, -0.15, 0) and (0, +0.15, 0) with boresight +z body (`RadarScene`); the part `vn300` at (-0.1515, 0, -0.0636) (JSON from `definition.py:50-58`) | 1e-9 m |
| Mass | `mass_totals(sc)`: mass 37 kg (30 + 7 ballast), CG, inertia about the CG with Ixz = JSON (`definition.py:22-48`) | 1e-6 relative (no source) |
| Elevator hinge (across the two sides) | for `elevator_p` and `elevator_s` (flaps of the one welded elevator, SiFly design 7.6 way C): the unit vector from `hinge_a` to `hinge_b` of the `FlapScene` of the flap, in body axes, signed so that a positive angle is right hand about it = the hinge axis of the PYC panel in the JSON (`rom.py:164-167`: (0, cos roll, sin roll), +y with no anhedral; right hand, PYC `geometry/mount.py:37-56`) | 1e-9 |
| Elevator travel | the angle limits of `elevator_p`, `elevator_s` = ±20 deg (`definition.py:65`) | 1e-9 rad |
| Servo | `FirstOrder` `servo_p`, `servo_s`: time constant 0.02 s (`definition.py:67`) | exact |
| Shaft | `FirstOrder` `esc`: time constant 0.1 s; `shaft` limits 0 to 90 rev/s (`definition.py:113-121`) | exact |
| Shaft ramp 100 rev/s² and 5 kW | not in HS (SiFly design F4): a stated gap, no test; the record names it | - |
| Propeller | `shaft` diameter 0.140 m (`PropellerScene`), 3 blades, B-series B3-50, P/D 1.4 (`definition.py:93-111`), as the SiFly design gives them in its `OpenWater` record origin | 1e-9 m; names exact |
| Trim against setpoints | run-file trim speed = JSON default `speed` (6.0 m/s); trim height = JSON default `height` (0.20 m). The run file pins U and the default `speed` of the controller is the surge u; they are equal as numbers; the first-loop gate publishes the surge of the trim as the speed setpoint (8.3). Corrected 2026-12-17 (decision of Denis) | 1e-9 |
| Signs of each control | below | sign |

**The sign test** (in place of a check by eye). HS: `J = run.simulator.linearize(run.trim)`
(design 19.32; rows `force_x` ... `moment_z` of `hydrosandbox.sim.trim.rows`, about the body
origin, body axes; columns: each angle command and the speed command). FS2: the same six
derivatives of the reduced model at its level trim, about the same point (the body origin of the
model, which the "body origin" row makes the HS origin) and in body axes, over the states
`elevator_P.angle`, `elevator_S.angle` and `shaft.speed` (in a steady state a command equals its
angle or speed). The export script computes them by the linearization of the model or by a central
difference of its wrench; the builder chooses and states the step. The test asserts that each
sign below is the same on the two sides, and equal to the expected sign:

| Derivative | Expected sign | Origin of the expectation |
| --- | --- | --- |
| `moment_y` / `elevator_p_cmd`, `moment_y` / `elevator_s_cmd` | < 0 (craft nose down) | a positive panel angle turns the panel leading edge up and its trailing edge down (SiFly design 5.2; `rom.py:164-167`): more tail lift aft of the origin, so the craft pitches nose down (FS2 `packages/fcs-apps/ros/README.md:128-130`, "+0.10 rad nose down"). The "nose up" of SiFly design 5.2 is the nose of the panel, not of the craft |
| `force_z` / each elevator | < 0 (more lift; z down) | the same |
| `moment_x` / `elevator_p_cmd` | > 0 | more lift on the port side (y < 0): `moment_x = y F_z - z F_y` |
| `moment_x` / `elevator_s_cmd` | < 0 | the same on the starboard side |
| `force_x` / `shaft_cmd` | > 0 | more thrust forward |

The test also writes the HS values (to the repository record) and the reduced-model values (to
the local record) side by side; no pass rule on the size: a first measure of the gap (8.1).

**The check of the adapter.** FS2, `packages/fcs-apps/tests/test_contract_adapter.py` on the
branch (no ROS): `ContractAdapter.arrive` with a state of `n_x` 16 and 20 (refused); `t_ns` off
the 50 ms grid (refused); the first state ("start"); the same `t_ns` again ("again"); a `t_ns`
that goes back ("start"); a gap of 100 ms ("new", interval 0.10 s, the WARN reason); north and
east set to 0; a float32 quaternion made unit; a value that is not finite (refused); the applied
values put in the control order of `model_t`. A node test (with `rclpy`, a fake stand-in in the
test) checks: a "start" arrival gives one `start`, one `step` and one setpoint; an "again"
arrival gives the kept setpoint again and no MPC step (a count of the calls of the strategy); a
refused state gives the "no command" setpoint (`status` 4294967295, 8 zeros). And the control
order against `sifly.yaml`.

## 8. The model gap and the first closed loop

### 8.1 Before the first loop: the trim gap (a check, no flight)

The reduced model was identified on the FS2 lifting-line plant (`coefficients.py:1-40`;
`identify.py`), not on HS. Its observer limits "sit above the largest gap measured over 4-15 m/s"
to that plant (`control.py`). Whether they cover the gap to HS is not known (recon 3.1).

Known differences between the reduced model and the HS SiFly (no number yet for any of them):
- the plant methods: a lifting line with a Green free-surface table (FS2) against the HS
  lattice with its free-surface method;
- the elevator: the reduced model turns each elevator piece as a whole lifting surface (a mount
  rotation, PYC `geometry/mount.py:37-56`); HS turns only the surface normals of the panel rings
  (one welded part, a small-angle model: the trailing edge does not move, about 30 mm at 20 deg,
  and the wake leaves the undeflected edge; SiFly design 7.6, way C, `walree1999` §3.2, §5.3);
  the gap grows with the panel angle;
- the shaft: a ramp of 100 rev/s² in the reduced model; the 5 kW power limit in the FS2 plant
  only, not in the reduced model; HS has neither (SiFly design F4). Corrected 2026-12-17
  (decision of Denis), found by Task 7: the first wording put the 5 kW limit in the reduced
  model;
- the propeller and the identified coefficients (`coefficients.py`) of the FS2 plant.

The check (a task of the plan, before the first loop): `ros/scripts/sifly_trim_export.py` (HS,
6.3) writes the HS trim to a JSON. The FS2 script `packages/fcs-apps/ros/check_hs_trim.py <json>`
(branch) uses the method of the FS2 test
`test_the_observer_limits_cover_the_rom_gap_at_every_level_speed`
(`packages/fcs-vessels/tests/test_sifly_plant.py:598`): there the gap is the residual wrench of
the reduced model at the level trim of the plant (state and command of the plant trim), from the
stored `rom_residual` of `fcs_vessels/sifly/identify.py`, and each of its axes X, Z, M must be at
or below `OBSERVER_LIMIT`. The script computes the same residual wrench with the function of
`identify.py` that makes `rom_residual` (the builder reads it), at the HS trim state (the 16
states) and the HS trim command (the 3 applied values), and writes each of the five observer axes
(X, Z, L, M, N) against its limit (L and N are near 0 in level flight). It also writes the HS trim
(pitch, elevator, shaft) against the trim of the reduced model (+1.128 deg, -2.908 deg,
36.17 rev/s at 6 m/s, FS2 README), and checks that the HS trim elevator is inside the trim box of
±13 deg (`fcs_vessels/sifly/tracking.py:41`). The result goes to the records (6.3, section 7). If
an axis is at or above its limit, the first loop is expected to fail on that axis: report to
Denis before the flight (open point 6).

### 8.2 What the first loop is expected to show

- The first 5 answers: the stand-in flies the fallback (the HS trim command). The adapter knows
  it from x16 to x18 (6.1 item 3).
- The first seconds: the observer learns the gap with a time constant of 1 s. The height and the
  pitch move while it learns.
- After about 5 s (5 time constants of 1 s: e^-5, less than 1 % of the first error is left;
  `OBSERVER_TIME_CONSTANT`): a steady flight near the setpoints, if each estimate stays below its
  limit.
- Possible faults: a steady offset in height on an axis at its limit; an oscillation from the gap
  in the control derivatives (the sign-test values; the elevator model of 8.1); MPC fallback
  steps ("last plan", "terminal controller") when the plans do not verify on the HS dynamics; a
  shaft that is faster than the model (no ramp in HS).

### 8.3 Success

The run: lockstep, calm water, the SiFly run file at the 5 ms step, setpoints = the trim of the
run file (surge = U cos(trim pitch) = 5.99833 m/s at U 6 m/s, height 0.20 m, turn rate 0),
measured from the reset of the gate. Corrected 2026-12-17 (decision of Denis): the first wording
gave the speed 6 m/s, which is U, not the surge that the controller holds.

Success when all are true:
1. For 60 s after a settle time of 5 s: the height (`-x[2]` of `MpcState`) within ±0.05 m of the
   setpoint, and the pitch (`roll_pitch(x[3:7])[1]`) within ±1 deg of its mean over the 60 s.
   - 60 s: the length of the realtime gates of the ROS design (3 x 60 s, 11.2 gate a).
   - 5 s: 5 observer time constants (8.2).
   - 0.05 m: `BAND_M` of `ros/scripts/loop_gate.py:66` ("in flight", no source).
   - ±1 deg: no source.
2. The stand-in leaves the fallback at the 5th answer and does not go back (status
   `hs_m7_standin: mode` is "setpoints used" in each message after the first recovery).
3. Each setpoint has `status` 0; no refused state; no ERROR of the adapter.
4. No observer estimate at 0.99 of its limit or more in the 60 s (the adapter's `/diagnostics`).
5. The agreement test of section 7 ran with the model file and passed.
Recorded, no pass rule: the counts of MPC sources (plan, last plan, terminal controller), the
observer estimates (local record), the largest `solve_time_us`, the wall time per sim second.

Then the same run 2 times: truth and setpoints bit equal (the lockstep gate c of the ROS design
with the real controller; FS2 sets `OPENBLAS_NUM_THREADS=1` and `OMP_NUM_THREADS=1`). If they are
not bit equal, the record says by how much; no pass rule.

### 8.4 If it does not hold

In this order:
1. The sign test (section 7): a gate before the flight.
2. The trim check of 8.1: an axis at its limit gives the axis of the gap.
3. The record of 8.3: which axis saturated, which MPC source flew.
4. Then a later design: identify the reduced model again on HS. FS2 identifies on its own plant
   (`fcs_vessels/sifly/identify.py`, results in `results/*.json`). A design to identify against HS
   needs HS results (captive cases, `linearize`) as input to the FS2 identification. That is a new
   design, not a part of this one. A wider observer limit is NOT a remedy of this design: the
   limits come from a measured gap, and a new value needs a new measurement (no invented number).

## 9. The gates to run again when the craft flies

From ROS design 11.2. The gate script is `ros/scripts/sifly_loop_gate.py` (6.3). Each gate gives
its record in `docs/validation/sifly_loop.md`. These gates have no pass rule in the ROS design,
except c. The craft is the SiFly at the 5 ms step, not the MiniPOC: its plant step time is not
measured yet. (Corrected 2026-12-17: see 17.3 item 7.)

| Gate | Case | What it measures |
| --- | --- | --- |
| first loop (8.3) | lockstep, calm, 60 s, 2 runs | success rule 8.3; bit equal runs |
| a | real time, calm, 3 x 60 s, period 50 ms | late steps, step time in flight, stand-in fallbacks, the largest controller answer against the stale limit 100 ms |
| b steady (11.4 call 18 asked for this case apart) | real time, `gate450` with no fade, 3 x 60 s | late steps in flight in the gate sea: the number that 11.2 gate b could not give (the craft was under water) |
| b fade | real time, fade `gate450` to seed 2 (900 components) at 20 s, 3 x 60 s | late steps in the fade window and after it; goal 4 stays "not met" unless the numbers say else (11.7 item 2) |
| e | start of the processes (adapter ready, plant, stand-in) | start time with a kept terminal set and with none |

Notes:
- In the gate sea the craft holds the height above the mean level (5.5). If it touches the water
  or faults, the record says so, and the time numbers after that point are not "in flight".
- The controller process shares the CPU with the plant: the record gives the CPU of each
  process.
- ~~With a stale limit of 100 ms, an answer of 70 ms (the largest step of the reference flight,
  recon 1.5) does not start the fallback; two late answers in a row do.~~ Wrong (found
  2026-12-17, plan Task 10; from the code, not run): see 17.3 item 4.

## 10. Tests

HS (focused, per task; the whole tier one time at the end):
- `tests/plant/test_run.py`: `stale_periods` default 2; refusal of 1, 0, -1, 2.0, True; the source
  `"<control>.applied"` accepted for each control of the craft; `"<thing>.applied"` and
  `"nope.applied"` refused, with the field `states`.
- `tests/plant/test_core.py`:
  - `record.command` at step 0 = the command of the trim; after a reset = the command of the trim;
  - realtime: offer command A, step: the record has A; offer B, step: B; no new command for more
    than `command_timeout_s`: the record still has B (the held command flew; "command stale");
  - lockstep with a period of 2 steps: answer A at instant 0, steps 1 and 2 have A; while the
    plant waits at instant 2, offer B: `record.command` is still A (`_remade`); after the next
    step it is B;
  - `warm()` does not change `record.command`.
- `tests/plant/test_standin.py`: stale at more than 2 periods and not at exactly 2 (at 50 ms and
  at 20 ms); the 5-answer recovery unchanged; the sequence from the step with a dropped record
  (the next state has a sequence 2 above the last); the applied entries = `scale *
  record.command[...]`; `STALE_S` and `warning` gone.
- `ros/tests/test_convert.py`: `truth_msg` then `record_of` keeps `command` (names, values,
  order); unequal counts of `command_names` and `command_values`: `ValueError`.
- `ros/tests/test_loop.py`: the stale cases at the new limit; the trim controller with the
  sequence from `t_ns`; a controller that starts after step 0 in real time leaves the fallback
  with no reset; `controller:=none` starts two nodes; in lockstep with a test controller that
  answers state n with `u = (0.01 n, -0.01 n, 30 + n)` (test values): the state of instant 0 has
  the trim command in its applied entries, and the state of instant n+1 has the answer to state n
  (float32). (Corrected 2026-12-17: see 17.3 item 3.)
- `tests/plant/test_sifly_agreement.py`: section 7 (mark `plant_run`).

FS2 branch:
- `packages/fcs-apps/tests/test_contract_adapter.py` and the node test (section 7, "The check of
  the adapter").
- `TrackingStrategy.step` with `interval=None` gives the same commands as before (the present
  FS2 tests of the tracking strategy pass unchanged).

Cross: task 1 (5.2); the trim check (8.1); the gates (9).

## 11. Order of the work (for the plan)

1. The zenoh check (5.2). It makes the FS2 branch, adds `ros-lyrical-rmw-zenoh-cpp` and the
   firmware base path of `build-ros` there. Stop if it fails and ask Denis (the fallback of 5.2).
2. HS: 6.1 items 1 and 2, the `controller` launch argument; tests; `docs/interface.md`; README.
3. HS: 6.1 item 3 (`StepRecord.command`, `PlantTruth`, the source kind), 6.2, and the three
   entries of the SiFly run file; tests.
4. FS2 branch `hs3-contract`: the HS base path of `build-ros` (5.3 item 9),
   `TrackingStrategy.step` interval, the strategy key `tracking_contract`, `ContractAdapter`, the
   node, the entry point; tests.
5. FS2 export script and the JSON; HS agreement test and sign test (section 7).
6. The trim check (8.1). Report to Denis before the flight if an axis is at its limit.
7. The first loop in lockstep (8.3).
8. The gates of section 9. One heavy job at a time.
9. The records (`docs/validation/sifly_loop.md` and the local record); the whole HS tier one time.

## 12. Proposals for the firmware (not built here)

1. The stale limit as a count of periods (`FCS_MPC_STALE_PERIODS`, 2) in place of
   `FCS_MPC_STALE_MS` (50); and the period of the MPC task from the manifest of the export
   (`rate_hz` 20, so 50 ms) in place of `FCS_MPC_PERIOD_MS` (20). The cell then runs the model at
   its design sample, and the observer of the C port sees 50 ms transitions (recon finding 2).
   Departs from the present fixed 50 ms (decisions of Denis Q4 and D5).
2. A path for the setpoints (height, turn rate, surge) into the MPC cell, for example a block of
   `links.yaml` and a message `TrackingSetpoint` in `interfaces/product_interfaces` (decision of
   Denis, Q6). `fw/a55-mpc/src/tracking.h:107-111` takes them; the cell loop does not give them.
3. The applied command in `MpcState` (D4): the M7 writes the command that it applied (setpoint or
   fallback) after the states, `x[16..18]` for the SiFly (`n_x` 19), with names in
   `interfaces/vessel/sifly.yaml` (or a field `applied[8]`). The C port takes it
   (`tracking.h:107-111`). Without it the cell's observer learns a wrong wrench during each
   fallback of the M7.
4. Codes of `MpcSetpoint.status`: 0 plan, 1 last plan, 2 terminal controller (the certified
   fallback), `UINT32_MAX` no command; the M7 uses 0, 1 and 2. Until then the adapter sends 0
   for the three (D6).
5. The freshness of the M7 monitor: an advance is a newer `state_seq`, not a new publish. The
   M7 counts each publish (`mpc_link.c:51-58`); the stand-in counts a newer `state_seq`
   (`standin.py:18-29`, ROS design 5.4). With the firmware rule a cell that publishes the answer
   to an old state again and again stays "fresh". This needs the `seq` field of `MpcState` (ROS
   design 9).
6. `seq` in `MpcState` and an epoch in `MpcSetpoint` (ROS design 9, again). With them the adapter
   needs no `t_ns` rule for a reset and no period for `state_seq`.
7. The names of `interfaces/vessel/sifly.yaml`: the state names of section 2 in place of
   `x0..x15`, plus the three applied commands (ROS design 9, again); and the control
   `shaft_speed`: HS cannot make this name (it adds `_cmd` to a thing name, so it has
   `shaft_cmd`). Proposal: `shaft_cmd` in the yaml, as PYC names it. Until then the map is by
   index (SiFly design O5).
8. The C port brought up to `TrackingMpc` of PYC `ros-sim` (`steady_step`, the shaft limit
   90 rev/s, the new propeller; recon 2.4), before way (c) or software in the loop.

## 13. Decisions, rulings and calls

### 13.1 Decisions of Denis (2026-12-16)

- Q4: the SiFly run file sets 50 ms; the stale limit is a value of the run file in controller
  periods (two); 20 ms stays the default period. A firmware proposal (12.1).
- Q5: way (b); a branch in FS2 is allowed; task 1 is the zenoh check (5.2).
- Q6: setpoints on a topic on the controller side only; a firmware proposal (5.4, 12.2).
- P7 (ROS design): a setpoint with `status` not 0 is not used.
- D4: the simulator contract has 19 states: the 16 states of the MPC, then x16 to x18 = the
  three applied commands; a firmware proposal (5.3 item 5, 6.1 item 3, 12.3). Closes open point 2
  and call 7.
- D5: `Run.stale_periods = 2` for each run (20 ms runs: 40 ms); `STALE_S` deleted, no shim (6.1
  item 1). Closes open point 5 and the 40 ms half of call 15.
- D6: the adapter sends `status` 0 for each command that the MPC flies, its certified fallback
  included (5.3 item 8). Closes open point 1 and call 10.

### 13.2 Rulings of this design

- R1 (2026-12-16, accepted by the coordinator of the session as a ruling of the design; Denis can
  take it back): the sequence from the time on the two sides (6.1 item 2, 5.3 item 7). It stays a
  "my call" with its reason: a lost or dropped state must make a gap, not a silent offset of one
  state. It closes the limit "a controller that starts after step 0 in real time needs
  `/fcs/plant/reset`" of ROS design 11.5 and 11.7 item 20 (for real time; lockstep is
  unchanged).

### 13.3 Calls of the writer ("my call")

Items 7, 8 and 10 are CLOSED (13.1, 13.2). The numbers do not change.

1. The FS2 branch name `hs3-contract`, from `ros-sim` at e19fdcbf (4).
2. `JAX_PLATFORMS=cpu` for the adapter (4).
3. `ros-lyrical-rmw-zenoh-cpp==0.10.5` added to the FS2 `pixi.toml` on the branch; on a zenoh
   mismatch, the FS2 side set to 0.10.6 first, on the branch (5.2).
4. The adapter files and the entry point `sifly_contract` (5.3 item 1).
5. A new strategy key `tracking_contract` with no `OnRom(throttle_rom)` (5.3 item 3).
6. North and east set to 0 in the adapter (5.3 item 4).
7. CLOSED by D4: the applied command in the contract.
8. CLOSED as ruling R1: `state_seq` from `t_ns`; the stand-in sequence from the step; the trim
   controller moves to it.
9. The 1 us tolerance of the grid of `t_ns` (no source) (5.3 item 7).
10. CLOSED by D6: `status` 0 for each flown command. Still a call: `UINT32_MAX` with 8 zeros for
    "no command", so a lockstep run does not hang (5.3 item 8).
11. The adapter diagnostics on the standard `/diagnostics`, with the 0.99 limit ratio (no source)
    (5.3 item 10).
12. The field name `surge_ms` and the field order of `TrackingSetpoint`; the message in
    `hs_interfaces` (5.4).
13. Refusal of a setpoint outside `SETPOINT_RANGES` (5.4).
14. Two commands and the router for a person; one gate script for the gates (5.6).
15. `stale_periods` refuses values below 2; `StandIn.warning` and the `periods` status deleted
    (6.1 item 1). (The 40 ms of the 20 ms runs is D5.)
16. The agreement data through a JSON written by FS2, kept outside the HS repository by default
    (path `FCS_SIFLY_CONTROLLER_MODEL`), and the reduced-model values in a local record (7).
17. The tolerances of section 7 (1e-6 relative for the mass: no source).
18. The success rule: 60 s, settle 5 s, ±0.05 m, ±1 deg (no source for the pitch band) (8.3).
19. The trim check before the first loop (8.1).
20. A new record file `docs/validation/sifly_loop.md` (6.3).
21. The applied command goes from the plant core to the stand-in in `PlantTruth`, not in
    `ActuatorState` (6.1 item 3).
22. The value of an applied entry is the command given to `advance`, before the limit of the
    actuator (6.1 item 3).

## 14. Stated limits

- Truth in place of sensors (5.5).
- In real time the applied value is the command of the last step of the interval; the answer
  changes the command inside the interval (6.1 item 3).
- The applied value is the command before the limit of the actuator; in this loop no command is
  outside the limits (6.1 item 3).
- `MpcSetpoint` has no epoch: a reset right at step 0, before any answer, gives an equal `t_ns`
  0; the adapter sends its kept answer of the old epoch again and does not start a new flight.
  The state of step 0 is the trim in both epochs, so the effect is one answer (from the code;
  not tested).
- The adapter refuses `n_x` 16, so it cannot run against the present firmware M7 (16 states)
  until firmware proposal 12.3 (D4).
- The HS shaft has no ramp and no power limit; the HS elevator is a small-angle model (8.1).
- The reduced model and the HS plant are different models; the first loop measures the gap, it
  does not remove it (8.4).
- The adapter does not know the plant step: a speed setpoint above 11.2 m/s needs the run file at
  2.5 ms (5.4).
- The adapter flies one strategy (`tracking_contract`) and one vessel (SiFly), foilborne only.
- The terminal set of the old node serves only while the SiFly definition of FS2 does not change;
  a change costs about 4 min at the next start (recon 1.5). (Corrected 2026-12-17: see 17.3 item 6.)

## 15. Open points for Denis

Items 1, 2, 4 and 5 are CLOSED (13.1, 13.2). Item 10 is closed by the SiFly design. The numbers
do not change.

1. CLOSED 2026-12-16 by D6: `status` 0 for the certified fallback.
2. CLOSED 2026-12-16 by D4: 19 states.
3. The freshness rule: the stand-in keeps "a newer `state_seq`" (stricter than the M7, which
   counts each publish), with firmware proposal 12.5; or the stand-in mirrors the M7. With this
   adapter the two rules give the same result for each new state (one answer per state). They
   differ for the repeats of the same state (ruling P14, while the plant waits at step 0): the M7
   would count each repeated answer as an advance, the stand-in counts it one time.
4. CLOSED 2026-12-16 as ruling R1 (13.2), by the coordinator of the session; your word can take it
   back.
5. CLOSED 2026-12-16 by D5: two periods for each run.
6. If the trim check (8.1) shows an axis at its limit: fly anyway to see the fault, or go to the
   new identification design first.
7. The success numbers: 60 s, ±0.05 m, ±1 deg of pitch (no source for the pitch band).
8. A sea gate with the truth height holds the height above the mean level, not above the local
   water (5.5): accept for the time gates, or wait for an estimator.
9. The FS2 branch `hs3-contract`: the name, and that nothing is pushed.
10. Closed by the SiFly design (its F4, decision 7): the shaft ramp and the 5 kW limit are not
    modelled; a stated gap here (8.1).
11. The real-time start rule: the adapter must be ready before the plant; else a reset (5.6).
12. Confidential values: `controller_model.json` (mass, mounts, propeller, control derivatives of
    the reduced model) and the values of the reduced model in the record (derivatives, observer
    estimates, trim of the model). Default of this draft: both outside the HS repository (the
    path `FCS_SIFLY_CONTROLLER_MODEL`, a local record), the repository record with HS values and
    verdicts only. The HS craft file holds most of the craft values already. Move them into the
    repository, or keep them out.
13. `JAX_PLATFORMS=cpu` for the controller. JAX is imported only by the solver probe of cvxpy
    (recon 1.2; `sifly.py` docstring); the terminal set is designed by cvxpy and cvxopt. The
    effect on the build time is not measured.
14. On a zenoh mismatch: the pin on the FS2 branch, or way (a) (5.2).
15. `stale_periods` below 2 is refused (call 15). A run that wants one period (for example a test
    of the old 50 ms at 50 ms) cannot have it. Your OK.
16. The applied command in `PlantTruth` (call 21) changes a message that the studio or other
    tools may read (two new fields at the end). Your OK.

## 16. Left to the builder

- The names of private functions, of test functions and of the JSON keys; the exact text of the
  adapter's `/diagnostics` beyond 5.3 item 10.
- How the FS2 export computes the control derivatives (linearization or central difference), with
  its step stated.
- The read of the observer estimate and of the skip reason from `TrackingMpc` (PYC `LiveParameters`
  and the observer `skipped`), and the function of `identify.py` that makes `rom_residual`
  (8.1).
- The QoS depth of the subscription of the gate script to `/diagnostics`.
- The layout of `docs/validation/sifly_loop.md` and of the local record.
- Where the FS2 node test lives in the FS2 test layout (`scripts/test.py` groups).

## 17. Built (2026-12-17; not merged)

The plan `docs/superpowers/plans/2026-12-17-controller-node.md` (11 tasks, rulings CR1 to CR7)
is built on two branches. Denis accepted the plan and its rulings on 2026-12-17 ("ok
subagent"). Nothing is merged. Nothing is pushed.

- The record of the measurements is `docs/validation/sifly_loop.md` (below "record"). Each table
  there gives its commit and its command. Each number of this block gives its record section.
- The values of the reduced model (derivatives, observer estimates and ratios, the trim of the
  model) are in the local record `~/claude-scratch/sifly-controller-model/record.md`, beside
  `controller_model.json` and the gate results. They are outside each repository (open point
  12). This block gives verdicts only for them.
- The ledger (`progress.md`), the task reports and the reviews are in
  `~/claude-scratch/2026-12-17/controller/sdd-records/` (moved there at the merge).
  This folder is inside the HS worktree and is not committed: it goes with the worktree unless
  it is moved first.

### 17.1 What is built

| Branch | Repository | Base | Head before this block | Commits | Folder |
| --- | --- | --- | --- | --- | --- |
| `controller-node` | HS | `main` c1be2406 | e73f528e | 33 (c1be2406..e73f528e) | `~/claude-scratch/2026-12-17/controller/worktree` |
| `hs3-contract` | FS2 | `ros-sim` e19fdcbf | 5145f944 | 11 (e19fdcbf..5145f944) | `~/claude-scratch/2026-12-17/controller/fcs-sandbox2` (CR1); local only; head 5ffccafe (12 commits) after the fix wave of the final review |

The node runs from the FS2 worktree: its own `ros` environment, its colcon overlay in
`.cache/ros/` and its terminal set in `.cache/fcs/mpc/sifly`. The overlay was built with
`--symlink-install` from `hs_interfaces` of the HS worktree (shell value of
`HS_INTERFACES_SRC`). The default of that variable is the HS main checkout, which has no
`TrackingSetpoint.msg` before the merge (Task 5 report C4; plan Task 11 step 3 builds the
overlay again after the merge). Beside the FS2 worktree, `fcs-poc-python-workspace` is a real
folder of links into the real PYC (T1-a). The FS2 checkout `/home/denis/chGit/fcs-sandbox2` was
not used (record 5.6, 6.4). The sizes of the FS2 worktree, its environment and its build folder:
not recorded (plan Task 11 step 4).

HS side:

| Place | What |
| --- | --- |
| `src/hydrosandbox/plant/run.py` | `Run.stale_periods` (default 2; refuses below 2, a non-integer, a bool); the state source `"<control>.applied"` |
| `src/hydrosandbox/plant/standin.py` | stale limit = `stale_periods` x `controller_period_s`; `STALE_S`, `StandIn.warning` and the status `hs_m7_standin: periods` deleted; the state sequence from the step (`step // period_steps`); the applied entries |
| `src/hydrosandbox/plant/core.py` | `StepRecord.command`: the command given to `advance` (the trim command at step 0 and after a reset) |
| `ros/src/hs_interfaces/` | `PlantTruth.command_names` and `command_values` (two fields at the end); `TrackingSetpoint.msg` (5.4) |
| `ros/src/hs_plant/` | `convert.py` (the two fields); `standin_node.py`; `trim_controller.py` (`state_seq` from `t_ns`, its count deleted); `launch/loop.launch.py` (argument `controller`: `trim` or `none`) |
| `vessels/sifly/plant.py` | 19 states: x16 to x18 are the applied commands |
| `ros/scripts/sifly_trim_export.py` | writes the HS trim to a JSON for the trim check (8.1) |
| `ros/scripts/sifly_loop_gate.py` | the gates `first-loop`, `compare`, `reevaluate`, `realtime`, `realtime-again`, `start`; it starts the FS2 node as a subprocess |
| `ros/scripts/loop_gate.py` | follows each change of the contract (CR3); the empty window (T10-a) |
| Tests | `tests/plant/test_run.py`, `test_core.py`, `test_standin.py`, `test_sifly_agreement.py` (mark `plant_run`); `tests/bseries.py`; `tests/vessels/test_sifly_file.py`; `ros/tests/test_loop.py`, `test_convert.py`, `test_messages.py`, `test_sifly_loop_gate.py`, `ros_minipoc.py` |
| Documents | `docs/validation/sifly_loop.md` (new); `docs/validation/sifly.md`; `ros/README.md`; `docs/interface.md`; `README.md`; dated notes in the ROS design (section 9, 11.5, 11.7 items 2 and 20) and in the SiFly design; the corrections of 17.3 items 1, 2 and 4 in this text |

FS2 side (below `packages/fcs-apps/`, except the two pixi files):

| Place | What |
| --- | --- |
| `pixi.toml`, `pixi.lock` (root) | `ros-lyrical-rmw-zenoh-cpp ==0.10.5` (0af76908, T1-b); `ros-lyrical-diagnostic-msgs` (724eacd0, T6-a); `build-ros` builds `product_interfaces` from `FCS_INTERFACES_SRC` and `hs_interfaces` from `HS_INTERFACES_SRC` (5.3 item 9) |
| `src/fcs_apps/compositions/contract.py` | `ContractAdapter` and `sequence` (no ROS) |
| `src/fcs_apps/compositions/strategies.py` | `TrackingStrategy.step(x, u, setpoint, interval=None)` |
| `src/fcs_apps/compositions/sifly.py` | the strategy key `tracking_contract` (no `OnRom(throttle_rom)`) |
| `src/fcs_apps/ros/contract.py`, `src/fcs_apps/ros/diagnostics.py` | the node `fcs_sifly_contract`: one `MpcSetpoint` per state; "ready" and the status on `/diagnostics` |
| `ros/src/fcs_controller_node/` | the entry point `sifly_contract` |
| `ros/export_contract_model.py` | writes `controller_model.json`: 39 facts, each with its FS2 source; the six control derivatives by `casadi.jacobian` (exact; no step; section 16) |
| `ros/check_hs_trim.py` | the trim check of 8.1; it prints the verdict of each axis only |
| `ros/README.md` | the commands of 5.6 and a table of each status key |
| Tests | `tests/test_contract_adapter.py`, `tests/ros/test_contract_node.py`, `tests/ros/test_diagnostics.py`, `tests/test_contract_export.py`, `tests/compositions/test_inspection.py` |

Each task had a review. Tasks 2, 6, 8, 9 and 10 had one fix round each, then a re-review or a
check of the fix by the controller of the run (ledger; `task-10-rereview-1.md`: all findings
addressed). Plan Task 8 stopped at a hard stop (a failed row of the agreement test). Denis
decided on 2026-12-17, and the work went on (17.3 item 1).

### 17.2 Results

| Check | Result | Record |
| --- | --- | --- |
| zenoh check (5.2) | HS router 0.10.6 with FS2 0.10.5: 100 of 100 in each of 4 cases (`String` in the two directions, `MpcState`, `MpcSetpoint`), two runs; the same type hash on the two sides; no error line of the router. Fallback 1 not used | 1.3 |
| R-5 on the 19-state run file (CR3) | equal in each digit to the 16-state run: 2212 commands, 45 fallback commands (the last at step 40), height 0.200233 m and pitch 1.353266 deg at 10 s | 2 |
| agreement test (7) | 15 of 15 tested rows pass on 5ebd971a. The row "Axes and quaternion (inside HS)" passes on the wording of 17.3 item 1. The 16th row (shaft ramp and 5 kW) is a stated gap with no test. Sign row: 7 derivatives in the 5 lines of the sign table; each HS sign and each model sign is the expected sign | 3 |
| trim check (8.1) | each axis X, Z, L, M, N is below its limit; the HS trim elevator is inside the trim box. Verdicts only | 4 |
| first loop (8.3): lockstep, calm water | runs A and B (65 s each) and a wiring run: each of the five items passes. Height 0.199226 to 0.200000 m (band ±0.05 m); pitch within 0.0039 deg of its mean (band ±1 deg); the stand-in leaves the fallback with the answer to the 5th state (step 40) and does not go back; 1311 setpoints, each `status` 0; each observer ratio below 0.99. MPC sources: 0 "last plan", 0 "terminal". Runs A and B are bit equal on each field (13001 true states, 1301 setpoints; `solve_time_us` is wall time and is left out) | 5.2 to 5.5 |
| gate a: real time, calm water, 3 x 60 s | in flight in each run; 0 returns to the fallback; late steps 0, 0, 1 of about 12,064. In real time the status of the stand-in gives "setpoints used" at step 41 in each run (the step of the record when the status goes out; in lockstep the first command out of the fallback answers the state of step 40) | 6.1, 6.2, 5.3 |
| gate b steady: `gate450`, 3 x 60 s | in flight in each run; late steps 8, 16, 17 of about 12,000 | 6.1, 6.2 |
| gate b fade: `gate450` to seed 2 at 20 s, 3 x 60 s | in flight in each run; late steps in the fade window (20 to 25 s) 21, 16, 12 of 997 to 1011; from 25 to 30 s 3, 0, 3; whole epoch 32, 36, 20 of about 12,000 | 6.1, 6.2 |
| the stale limit, 9 real-time runs | largest interval between two fresh setpoints 81.6 to 98.6 ms, each at state 287; 0 above the stale limit 100 ms; smallest margin 1.4 ms (a_calm_3), on the clock of the gate | 6.2, 6.3 |
| the answer of the controller, 9 real-time runs | with state 0, by `solve_time_us` of the node: the largest is state 0, 56.8 to 67.0 ms, above one period (50 ms) in 9 of 9. After state 0, at the gate: largest 38.8 to 55.5 ms (a), 42.7 to 44.6 ms (b steady), 42.0 to 46.3 ms (b fade), each at state 287; by `solve_time_us`: 38.1 to 54.9, 42.1 to 44.0, 41.5 to 45.8 ms. Median after state 0 at the gate: 5.74 to 7.42 ms | 6.1, 6.2 |
| gate e: the start | kept terminal set: "ready" 17.75 s, loop closed 21.5 s after the start of the node. Empty cache: "ready" 104.2 s, loop closed 108.1 s | 6.1, 6.3 |
| step time of the SiFly plant node | 1.91 to 1.94 ms in calm water; 2.75 to 2.87 ms in the gate sea; 3.44 to 3.59 ms in the fade window | 6.3 |

Goal 4 of the ROS design (real time with a sea). The SiFly numbers are the rows "gate b" above,
with a craft in flight. The ROS design measured 725 to 745 of about 990 late steps in the fade
window with the MiniPOC under water (7420b547). A MiniPOC guard run on cef28536 gave 788 of 1231
late steps in 6 s with a fade at 2 s. The craft and the code both differ from the runs of
7420b547. The ROS design gives no number that decides goal 4. Goal 4 stays "not met" (decision
of 2026-12-16; design 9, row b fade). A new verdict is the owner's (17.6 item 4). Record 6.3.

### 17.3 Corrections of this design text

Each item is marked at its place in the text. Items 1 and 2 are corrected in place. Item 4 has
its dated note in 9 (note 3). At each place of items 3 and 5 to 9 the old sentence stays and a
dated pointer follows it: "(Corrected 2026-12-17: see 17.3 item N.)".

| # | Place | The design said | The truth is | Source |
| --- | --- | --- | --- | --- |
| 1 | 7, rows "Axes and quaternion (inside HS)" and "Trim against setpoints"; 8.3 | `x[7]` = the trim speed; the speed setpoint 6 m/s | `x[7]` is the surge of the trim, U cos(trim pitch) = 5.99833 m/s. The run file pins the speed U = abs(nu) = 6.0 m/s. The first-loop gate publishes the trim surge as the speed setpoint. No craft value changed. Decision of Denis 2026-12-17 ("1"). Corrected in place (bf18aa65) | record 3.1; ledger |
| 2 | 8.1 | the reduced model has the ramp of 100 rev/s² and the 5 kW limit | the ramp is in the reduced model; the 5 kW limit is in the FS2 plant only; HS has neither. Corrected in place (bf18aa65) | Task 7 report, concern 2; Task 7 review; record 3.3 |
| 3 | 10, `ros/tests/test_loop.py` | "the state of instant n+1 has the answer to state n", with no exception | true only from n = `RECOVER_COUNT` - 1 = 4. The states of instants 0 to 4 have the trim command (instant 0: no step yet; 1 to 4: the fallback). From instant 5, the state of instant n + 1 has the answer to state n. The test asserts the two regimes, on the MiniPOC run with 8 controls (the 3 test values go to 4 of them). Marked in place 2026-12-17 (6.1 item 3, 10) | Task 4 report (test list, concern 2); Task 4 review, Minor 1 |
| 4 | 9, note 3 | "an answer of 70 ms does not start the fallback; two late answers in a row do" | Wrong. The stale test is the time between fresh setpoints (`StandIn._age`; firmware `ticks_since_advance`). That interval is one period plus the increase of the answer time. At 50 ms with a 100 ms limit, the fallback starts when one answer is more than 50 ms above the answer before it: about 56 to 61 ms after a 6 ms answer, by the phase in the 5 ms steps. So a 70 ms answer after a usual one starts it. A second late answer adds nothing. From the code; not run. Marked in place 2026-12-17 | Task 10 review; record 6.2, 6.3 |
| 5 | 7, the paragraph of the test | the test "skips with no `HS_STORE`" | the SiFly tests read `HS_STORE_SIFLY`; the run file reads `HS_STORE`. Marked in place 2026-12-17 | constraints of the plan |
| 6 | 5.6, 14 | the first build of the terminal set takes about 4 min | "ready" after a build: 95.9 s (plan Task 6) and 104.2 s (gate e), on this machine. Marked in place 2026-12-17 (2, 5.3, 5.6, 14) | Task 6 report; record 6.1, 6.3 |
| 7 | 9, first paragraph | the plant step time of the SiFly is not measured yet | measured: 17.2, last row. Marked in place 2026-12-17 | record 6.3 |
| 8 | 5.6, last paragraph | 776 MiB for each HS process, not measured with the SiFly | measured with the SiFly: 776 MiB for the plant and 776 MiB for the stand-in. Marked in place 2026-12-17 | record 5.4 |
| 9 | 2 (default setpoints) and 5.4 (the adapter before the first message) | the default speed setpoint 6.0 m/s | these lines do not say that the run file pins U and not the surge u: the default setpoint is 1.67e-3 m/s above the trim surge (item 1). Marked in place 2026-12-17 (2, 5.4) | ledger, Task 8 minors |

### 17.4 Rulings of the run

The rulings of the plan. Denis accepted all of them with the plan ("ok subagent", 2026-12-17).

| # | Ruling | Why | Cost if wrong | State |
| --- | --- | --- | --- | --- |
| CR1 | FS2 work in a scratch worktree with its own environment and a copy of the terminal-set cache; the default of `FCS_SANDBOX2` stays the path of the design | a branch in his checkout moves it off `ros-sim` and changes its environment | disk space of a second environment; the node runs from scratch until he rules on `hs3-contract` | built, with T1-a. The copied terminal set did not match the model: the node built a new set at its first start (95.9 s; cause inferred, Task 6 report) |
| CR2 | the stale limit and the sequence in two tasks | a reviewer can refuse one and accept the other | none on the result | built (Tasks 2, 3) |
| CR3 | `loop_gate.py` follows each change of the contract; the R-5 numbers stay "of commit 2ab7d3f4"; one R-5 run on 19 states | the gate must stay true at each commit | a gate that tells a wrong count | built: equal in each digit (record 2) |
| CR4 | after the trim check, a report point, not a wait | design 8.1, open point 6 | a flight with an axis at its limit | not used: no axis at its limit. Task 8 waited for Denis because of a different hard stop (the speed row) |
| CR5 | `TrackingSetpoint.msg` in Task 4 | the FS2 build of Task 5 sees the final `hs_interfaces` | a second FS2 build | built |
| CR6 | the whole HS tier one time after the final review; the FS2 `apps` group one time at the end of Task 7; the full FS2 suites and the battery report are for the merge of `hs3-contract` | the SiFly ruling T8-a; the merge of FS2 is his | a fault found late | HS tier: 17.7. FS2 `apps` group: CPU 465 passed, 11 skipped; GPU 9 passed; 0 failed, on a tree that matches no commit (Task 7 review) |
| CR7 | the MiniPOC stale limit moves from 50 ms to 40 ms (D5) | two periods for each run | a MiniPOC run that goes to the fallback where it did not before | built (Task 2); the tests state the new limit |

The rulings made in the run, without Denis. T1-a to T6-a are the labels of the ledger. The other
labels are of this block.

| # | Ruling | Why | Cost if wrong |
| --- | --- | --- | --- |
| T1-a | the folder `fcs-poc-python-workspace` beside the FS2 worktree is a real folder of links into the real PYC, not one link (as CR1 said) | pixi 0.81.0 fails `--locked` through one link | a PYC file with no link is missing in the worktree environment (an import error) |
| T1-b | the FS2 lock diff of 0af76908 (+1 metapackage, 2 purl lines written again, no version moved) is not "another package moved" | the hard stop guards the versions of the solver stack (casadi, numpy, acados-template, PYC), which are equal | drop the local commit 0af76908; add the dependency by hand |
| T5-a | a refused state is not kept as "the last state": the next state that is not refused is judged against the last accepted state | the design does not decide; a test pins it | one rule in `compositions/contract.py` |
| T5-b | the adapter also refuses a value that is not finite in the 3 applied values and in north and east; its constructor also checks 16 states and the 3 contract controls | a NaN applied value would go to the observer; the map of 5.3 item 5 needs the count | a state refused that the design accepts |
| T6-a | `ros-lyrical-diagnostic-msgs` added to the FS2 `ros` environment (lock: 2 new entries, no other package moved) | the design needs `/diagnostics`; the package was not installed; the same reading of the hard stop as T1-b | drop commit 724eacd0 and publish the status in a different way |
| T6-b | "again" gives the kept answer only when its `t_ns` is the `t_ns` of the state; else "no command". A step with a NaN answer counts as a step by source | after a node fault a copy must get an answer to its own state, else a lockstep plant waits | a copy gets "no command" where the design gives the kept setpoint |
| T8-a | the B-series tie of the propeller row: bar 1e-12 of SiFly test T-4, an extra check, not a bar of design 7 | it ties the record of the built craft to the literals of the craft file | a test that fails for a cause outside design 7: remove the check |
| T8-b | the trim surge against U cos(trim pitch) within 1e-12 (the bar of the team lead), an extra check in the row of 17.3 item 1 | it proves the corrected wording | the same as T8-a |
| T8-c | the agreement test writes `hs_agreement_derivatives.json` beside the model file at each run | design 7 asks the test to write the model values to the local record | a file of model values written by a test, outside the repository |
| T8-d | "1e-6 relative" of the mass row is read item by item; an item that is 0 in the model has the bar 1e-6 x the largest item | the design gives no rule for a zero item | a mass row that passes or fails on another reading |
| T9-a | bit equality is compared on the fields of each message, each float by its bits; not on the serialized bytes | the CDR bytes of `PlantTruth` hold padding with no fixed value (measured: SHA-256 different at each of 2001 steps, each field equal) | a difference outside the fields is not seen |
| T9-b | the node starts with the environment of a login shell with no pixi activation (`env -i HOME USER bash -l`): 127 variables removed, session variables also | design 6.3: the difference to a shell with no pixi activation | the node misses a session variable (a start fault); a narrower set is his call |
| T9-c | the first-loop gate resets in lockstep after step 11 of epoch 0 and measures epoch 1 (5.6 says that lockstep needs no reset) | 8.3: "measured from the reset of the gate"; both runs take the same path in the node | the measured flight is not the first flight after the launch |
| T9-d | item 3 also fails on an ERROR line in the node log (the whole run); item 4 is "undecided" unless the windows of the node hold each step of the span and the log has no ERROR line | the review: a lost window or a raise in `_stepped` could hide a step | a stricter rule than 8.3: a run can fail on a log line outside the span |
| T10-a | `window()` of `loop_gate.py` gives 0 steps (NaN means) for a window with no timing message, in place of an `IndexError`; a test covers it | the fade windows of the SiFly | none on the MiniPOC records (with a message the result is the same); a dead plant still raises |
| T10-b | after the fix rounds of Tasks 9 and 10, items 3 and 4 (`reevaluate`) and the realtime results (`realtime-again`) were computed again from the kept files; no new flight | the kept data holds each message | a fault of the live path that the kept files do not show (one wiring run of 10 s ran the changed live path of Task 9) |
| T10-c | "in flight" is true only for a whole epoch (the end by sim time, no state missing, no plant fault); false on a touch (`-x[2] <= 0`); else "unknown". In a sea, the health lines are the second test | design 9 names a touch and a fault, with no rule | a run marked in flight that touched the local surface |
| T10-d | the record gives state 0 apart: its answer by `solve_time_us` of the node; the other states at the gate | the gate runs one callback at a time and has a backlog after the reset | a largest answer read on the wrong measure |
| T10-e | a dated note in the ROS design at 11.7 item 2 (goal 4), one place more than the brief named | the SiFly numbers are the measure that 11.7 item 2 asked for | a note in his ROS design that he did not ask for |

### 17.5 Stated limits

1. The row "Shaft ramp 100 rev/s² and 5 kW" has no test. HS has no shaft ramp and no power
   limit (8.1, 17.3 item 2).
2. The observer verdict (8.3 item 4) rests on the status windows of the node and on about 30
   sampled ratios per run. The status of the node has no message counter: a lost message of a
   window with no step is not seen (record 5.3).
3. No radar and no estimator: the controller gets the true state (5.5). In the gate sea it holds
   the height above the mean level, not above the local surface (record 6.3). "In flight" in a
   sea uses the body origin against the mean level and the health lines; a health kind that
   lasts less than 0.1 s can be lost (ROS design ruling P20; record 6.2).
4. State 287 (14.35 s) has the slowest solve after state 0 in each run, lockstep and real time.
   Its cause was not measured (record 5.4, 6.3).
5. The margin of the fresh interval to the stale limit: 98.6 ms against 100 ms in run a_calm_3,
   on the clock of the gate (record 6.3). The stand-in tests on the sim time of its records.
6. The first answer (state 0) takes more than one period: 56.8 to 67.0 ms in real time (record
   6.2); 61.5 ms and 55.1 ms in lockstep runs A and B (record 5.4). The stand-in is in the
   fallback then.
7. The realtime numbers depend on the load of the machine. The record gives the load average
   before each run (record 6.2; before a_calm_1 it was 20.55).
8. The correction of note 3 (17.3 item 4) is from the code. No run had an answer more than
   50 ms above the answer before it.
9. The FS2 slow test `test_controller_boundary` and the full FS2 suites did not run. The `apps`
   group ran on a tree that matches no commit. They are for the merge tier of `hs3-contract`
   (CR6; Task 5 review C2; Task 7 review).
10. The terminal-set cache of the owner's checkout `/home/denis/chGit/fcs-sandbox2` can be old
    for the current model: the copy of it in the worktree was (Task 6 report, concern 3). Not
    verified in his checkout.
11. A late start of the adapter in real time was not run: the gates start the node first, wait
    for "ready", then reset (record 5.1, 6). The test of a late start uses the trim controller
    (`ros/tests/test_loop.py`).
12. `loop_gate.py lockstep` still compares serialized messages: a false "not equal" is possible
    there (CDR padding), a false "equal" is not (record 5.5).
13. The first loop flies the true state in calm water with no noise. It is a result of the loop,
    not a check against the real boat (Task 9 report, concern 8).
14. The HS control derivatives differ in the 4th to 5th digit between the pytest process (coarse
    wave table) and a plain process (record 3.2).
15. A SIGKILL to the gate leaves the node and the plant until they stop (docstring of
    `sifly_loop_gate.py`; Task 9 report, fix round, Minor 5).

### 17.6 Open points for Denis

Most important first.

1. Closed 2026-12-17 (decision of Denis: "all work is mine"): no value of the controller is
   confidential. The final review had removed the observer limits, the observer time constant,
   the trim of the reduced model and the trim box from sections 2 and 8; they are back. The
   tests and the gate still keep the model values out of their printed output and their JSON
   out of the repository (built before the decision; a simplification that can wait).
2. The merge of `controller-node` to `main` (33 commits before this block). After the merge,
   plan Task 11 step 3 builds the FS2 overlay again from the HS main checkout.
3. `hs3-contract` (design 15 item 9): the name, and what to do with it. It is local only (12
   commits, head 5ffccafe after the fix wave of the final review). A push or a merge needs your word. The FS2 merge tier (17.5 item 9) did not run.
   The FS2 worktree stays: the node runs from there.
4. Goal 4 of the ROS design: the numbers are in 17.2. It stays "not met" until you give a new
   verdict.
5. The stale limit of 2 periods against the measured intervals: largest 98.6 ms at state 287
   (17.2); one answer more than about 56 ms after a usual 6 ms answer starts the fallback (17.3
   item 4); the cause of the slow state 287 is not measured.
6. Design 15 item 12 (confidential values). Run: the model file, the local record, the
   side-by-side derivatives (T8-c) and the gate results with the observer values are outside
   the repository. The HS record holds HS values and verdicts only. Still your choice.
7. Design 15 item 3 (the freshness rule). Run: the stand-in and the gate count a newer
   `state_seq`; each state got one answer in each run; the lockstep copies (10 setpoints per
   run) counted one time (record 5.5). An FS2 node test: a burst of 10 copies gives 10 kept
   answers with 1 start and 1 step (Task 6 report). The rule of the M7 was not run.
8. Design 15 item 6 (an axis at its limit). Did not occur: each axis is below its limit (record
   4).
9. Design 15 item 7 (the success numbers). The first loop passed with a largest height offset of
   0.00077 m and a pitch offset of 0.0039 deg (record 5.3). The bands keep their sources:
   `BAND_M` (no source) and ±1 deg (no source).
10. Design 15 item 8 (a sea gate with the true height). The sea gates ran: in flight, height
   0.122 to 0.304 m, mean 0.2000 to 0.2002 m; no touch and no line `points_above_sea` (record
   6.3). Accept for the time gates, or wait for an estimator.
11. Design 15 item 11 (the real-time start rule). The gates start the node first, wait for
    "ready", then launch and reset (record 5.1, 6). With the sequence from the step, a late
    controller leaves the fallback with no reset (trim controller, `ros/tests/test_loop.py`). A
    late adapter was not run (17.5 item 11).
12. Design 15 item 13 (`JAX_PLATFORMS=cpu`). The node ran with it in each run. The effect on the
    build time: not recorded (no run without it).
13. Design 15 item 14 (a zenoh mismatch). No mismatch: 100 of 100 in each case (record 1.3). The
    pin `==0.10.5` on the FS2 branch keeps the installed version.
14. Design 15 item 15 (`stale_periods` below 2 refused). Built (99e04e8b). Your OK.
15. Design 15 item 16 (two fields at the end of `PlantTruth`). Built (1c5b3885). The Task 4
    review lists the readers in `ros/`: they read by field name or through `truth_msg` and
    `record_of`. Closed 2026-12-17: no reader of `PlantTruth` or of the topic `/fcs/plant/truth`
    in `studio/`, `src/` or `scripts/` (`git grep`, final review fix wave). Your OK.
16. The default of `FCS_SANDBOX2` is your checkout (design 6.3), and the gate does not refuse
    it. A run with no variable starts the node in `/home/denis/chGit/fcs-sandbox2` and builds
    in its `.cache` (Task 9 report, concern 3).
17. A fault record of the plant core has the command of the call of `advance` that did not step
    (`core.py`, `StepRecord`). If the failed `advance` leaves the truth of the step before, the
    truth and the command of that record come from different steps. The design has no rule
    (Task 4 review, Minor 4).
18. The rulings of 17.4 that change a rule or a test: T5-a, T5-b, T6-b, T8-a, T8-b, T9-b, T9-c,
    T9-d, T10-c. Keep or take back.
19. The deferred minors of the reviews (test guards, text, tolerance tags, untested paths): the
    lines "minor (deferred)" of the ledger `progress.md` (17 first paragraph). They wait for the
    final review triage.

### 17.7 Whole tier

Merged to `main` 2026-12-17 (decision of Denis; fast-forward c1be2406 to 3f19be5a, 36 commits; the HS worktree and the branch `controller-node` are deleted). After the merge the FS2 overlay was built again from the main checkout (the package `hs_interfaces` from scratch: a plain `build-ros` kept the old links), and one `first-loop` run of 10 s from the main checkout gave 5 items pass, "ready" after 16.2 s. `hs3-contract` stays local, 12 commits, not merged.

Whole tier on 4d7f643c (2026-12-17, one run, after the fix wave of the final review): `lint` clean; `typecheck` and `typecheck-ros` 0 errors; `test-all` 4545 passed, 1 skipped, 24 xfailed, 0 failed (832 s); the `plant_run` tests with `HS_STORE`, `HS_STORE_SIFLY` and the model file 22 passed, 0 skipped (the 15 agreement tests are in them); `test-studio` 257 passed; `test-ros` 66 passed; `test-reference` 19 passed (1027 s). Logs: `~/claude-scratch/2026-12-17/controller/tier/`. The page tiers did not run (no page code changed). The commit after 4d7f643c changes text and one comment only. FS2: `test_contract_node.py` 24 passed on 5ffccafe; the `apps` group and the merge tier did not run on that head. Size of the FS2 worktree with its environment and build folder: 9.2 GB.
