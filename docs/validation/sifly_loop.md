# The SiFly loop: the measurements (controller design, plan `2026-12-17-controller-node.md`)

Design: `docs/superpowers/specs/2026-12-16-controller-node-design.md`. Plan:
`docs/superpowers/plans/2026-12-17-controller-node.md`. HS branch `controller-node`, base `main`
c1be2406. FS2 (fcs-sandbox2) branch `hs3-contract`, base `ros-sim` e19fdcbf, in the worktree
`~/claude-scratch/2026-12-17/controller/fcs-sandbox2` (ruling CR1 of the plan). Nothing is pushed.

## 1. The zenoh check (design 5.2, plan Task 1)

Date: 2026-12-17. One zenoh router of HS. The FS2 environment `ros` and the HS environment `ros`
send messages to each other through that router.

### 1.1 The versions of each side

Commands: `pixi list --locked -e ros zenoh` in the FS2 worktree and `pixi list -e ros zenoh` in
the HS worktree.

| Package | HS (lock of c1be2406) | FS2 (lock of 0af76908) |
|---|---|---|
| `ros2-rmw-zenoh-cpp` | 0.10.6 (np2py314h1179416_35) | 0.10.5 (np2py314h19ba983_25) |
| `ros2-zenoh-cpp-vendor` | 0.10.6 | 0.10.5 |
| `ros-lyrical-rmw-zenoh-cpp` | 0.10.6 (hb0f4dca_35) | 0.10.5 (hb0f4dca_25) |
| `libzenohc` | 1.10.2 | 1.9.0 |
| `zenoh-rust-abi` | 1.10.2.1.97.1 | 1.9.0.1.93.1 |

Before FS2 0af76908, the FS2 `pixi.toml` did not name `ros-lyrical-rmw-zenoh-cpp`. The lock of
e19fdcbf has `ros2-rmw-zenoh-cpp` 0.10.5 only as a dependency of `ros2-rmw-implementation`
3.1.6. FS2 0af76908 adds `ros-lyrical-rmw-zenoh-cpp = "==0.10.5"` to `[dependencies]` (design
5.2). `pixi lock` (pixi 0.81.0) then adds one package to the lock, the metapackage
`ros-lyrical-rmw-zenoh-cpp` 0.10.5 hb0f4dca_25 (2 KiB, it depends on
`ros2-rmw-zenoh-cpp ==0.10.5`), in the environments `default` and `ros`. The lock diff also has
two lines that pixi wrote again, with no change of version, build or sha256:

- `cppcheck`: purl `pkg:pypi/cppcheck?source=compressed-mapping` to
  `pkg:pypi/cppcheck-htmlreport?source=hash-mapping`;
- `pytest-rerunfailures`: purl `?source=compressed-mapping` to `?source=hash-mapping`.

casadi (3.8.1), numpy (2.5.3), `acados_template` and `fcs_poc_pycontrol` are not in the diff
(`pixi list --locked -e ros` after the install of the new lock).

### 1.2 The method

Script: `~/claude-scratch/2026-12-17/controller/zenoh/zenoh_check.py` (not in the repository).
Command, from `~/claude-scratch/2026-12-17/controller/zenoh/`:
`systemd-run --user --scope -q -p MemoryMax=16G -p MemorySwapMax=0 python3 zenoh_check.py run2`.
The logs of each process and `result.json` are in `run1/` and `run2/` of that folder.

1. The router: `pixi run -e ros ros2 run rmw_zenoh_cpp rmw_zenohd` in the HS worktree, with
   `ZENOH_CONFIG_OVERRIDE='listen/endpoints=["tcp/127.0.0.1:<port>"]'` (the form of the fixture
   `zenoh_router` of `ros/tests/conftest.py`). The port is a free port that the system gives
   (run 1: 43933; run 2: 59869), not 7447.
2. Each other process: `RMW_IMPLEMENTATION=rmw_zenoh_cpp`, `ROS_AUTOMATIC_DISCOVERY_RANGE=LOCALHOST`,
   `ZENOH_CONFIG_OVERRIDE='connect/endpoints=["tcp/127.0.0.1:<port>"]'`. HS processes start with
   `pixi run -e ros`, FS2 processes with `pixi run --locked -e ros`.
3. Each case: first `ros2 topic echo --no-daemon --csv --field <field> <QoS> <topic> <type>` on
   the side that receives. Then `ros2 topic pub -r <rate> -t 100 -w 1 --max-wait-time-secs 60
   --keep-alive 2 <QoS> <topic> <type> <values>` on the side that sends. QoS of the two:
   reliable, volatile, keep last, depth 10. `-w 1`: the pub waits for one matching subscription
   before its first message, so the time of discovery drops no message.
4. After the first message, `ros2 topic info -v --no-daemon <topic>` runs one time in each
   environment and gives the type hash of each endpoint.
5. When the pub stops, the script waits 2 s and stops the echo (SIGINT). The count is the number
   of echo lines equal to the value that was sent.

| Case | Topic | Type | From, to | Rate | Values |
|---|---|---|---|---|---|
| 1 | `/zenoh_check/fs2_to_hs` | `std_msgs/msg/String` | FS2 to HS | 10 Hz | `{data: 'from fs2'}` |
| 2 | `/zenoh_check/hs_to_fs2` | `std_msgs/msg/String` | HS to FS2 | 10 Hz | `{data: 'from hs'}` |
| 3 | `/fcs/mpc/state` | `product_interfaces/msg/MpcState` | HS to FS2 | 20 Hz | `{n_x: 19, t_ns: 1}` |
| 4 | `/fcs/mpc/setpoint` | `product_interfaces/msg/MpcSetpoint` | FS2 to HS | 20 Hz | `{state_seq: 7, status: 0, n_u: 4, t_ns: 2}` |

The values of cases 3 and 4 are fill values of the test, not values of a model.

`product_interfaces` comes from the firmware folder
`/home/denis/chGit/fcs-poc-software-workspace/fcs-poc-software/interfaces/product_interfaces` on
both sides: HS `pixi run -e ros build-ros`, FS2 `pixi run --locked -e ros build-ros` (FS2
0af76908: the base path `$FCS_INTERFACES_SRC`, design 5.3 item 9).

### 1.3 The results

Pass rule of design 5.2: 100 of 100 messages in each direction, the same type hash, no error line
of the router.

| Case | Run 1: sent, received | Run 2: sent, received | First message after the start of the pub (run 1, run 2) |
|---|---|---|---|
| 1 String FS2 to HS | 100, 100 | 100, 100 | 1.3 s, 1.3 s |
| 2 String HS to FS2 | 100, 100 | 100, 100 | 1.4 s, 1.3 s |
| 3 MpcState HS to FS2 | 100, 100 | 100, 100 | 1.3 s, 1.4 s |
| 4 MpcSetpoint FS2 to HS | 100, 100 | 100, 100 | 1.3 s, 1.3 s |

Run 1 used the FS2 lock of e19fdcbf; run 2 used the lock of 0af76908 (after `pixi install
--locked -e ros`). Each `ros2 topic pub` stopped with exit code 0.

The type hashes. In each case and each run, `ros2 topic info -v` in HS and in FS2 shows the same
hash for the PUBLISHER endpoint (the environment that sends) and the SUBSCRIPTION endpoint (the
environment that receives):

| Type | Type hash (both sides) |
|---|---|
| `std_msgs/msg/String` | `RIHS01_df668c740482bbd48fb39d76a70dfd4bd59db1288021743503259e948f6b1a18` |
| `product_interfaces/msg/MpcState` | `RIHS01_5758d1a9611d7ea888da4fbc150dfca5e60d65c567283946274c3880fbbb8bd1` |
| `product_interfaces/msg/MpcSetpoint` | `RIHS01_bffd8dc73bf9294ba55019e102ffbddff4ffa9529e2b551163f6b2cefbfcf74d` |

The router log (each run) has no line with `ERROR`, `error` or `panick`. It has these lines:

- two `WARN` lines of `zenoh_config`: `routing.router.peers_failover_brokering` is deprecated,
  and `routing.peer.mode` and `routing.peer.linkstate` are deprecated (the default configuration
  of rmw_zenoh). Each client process of HS and of FS2 writes the same two lines;
- the `INFO` lines of the start and of the close of the session, and `[ros2run]: Received
  signal:  Terminated` at the stop;
- run 1 only, after the stop: `reentrant call inside <_io.BufferedWriter name='<stdout>'>`. It
  comes from the Python wrapper `ros2 run` when it receives SIGTERM, after the four cases.

Result: 100 of 100 in each of the four cases in each run, the same type hash on the two sides,
no error line of the router. This is the pass rule of design 5.2. Fallback 1 of design 5.2 was
not used.

What the count does not show: the 100 messages of a case are all equal, so the count shows 100
arrivals. It does not show the order or a duplicate.

## 2. R-5 with the 19-state run file (plan Task 4, ruling CR3)

Date: 2026-12-17. HS commit a7671f46 (branch `controller-node`): the run file
`vessels/sifly/plant.py` with 19 states, x16 to x18 the applied commands (design 6.1 item 3).
The gate `loop` of `ros/scripts/loop_gate.py`: lockstep, one epoch of 10 s (2000 steps of 5 ms),
the stand-in and the trim controller. Command, from the HS worktree:

```
HS_STORE=~/claude-scratch/2026-12-16/sifly/store systemd-run --user --scope -q \
  -p MemoryMax=16G -p MemorySwapMax=0 pixi run -e ros python ros/scripts/loop_gate.py loop \
  --folder ~/claude-scratch/2026-12-17/controller/task4/gate --run vessels/sifly/plant.py \
  --seconds 10
```

Exit 0. The JSON and the launch log are in that folder (not in the repository). The column
"16 states" is the run of plan Task 3 on c811fe84 (the same gate, JSON
`~/claude-scratch/2026-12-17/controller/task3/gate/loop_run.json`).

| Value | 19 states (a7671f46) | 16 states (c811fe84) |
| --- | --- | --- |
| `n_x` of the run file; each `n_x` on `/fcs/mpc/state` | 19; 19 | - (the gate did not give it) |
| commands with a stamp to step 2000 | 2212 | 2212 |
| commands with the stamp of step 0 | 2 | 2 |
| commands with `answers_step` -1 | 1 | 1 |
| fallback commands | 45, the last with the stamp of step 40 | 45, the last at step 40 |
| `commands_per_step` (commands at one step: steps) | 2: 4, 1: 36, 12: 1, 11: 196 | the same |
| the status `mode` of the stand-in (step: message) | 45: "setpoints used" | 0: "fallback", 50: "setpoints used" |
| height at 10 s | 0.20023307232353757 m | 0.20023307232353757 m |
| pitch at 10 s | 1.35326613070038 deg | 1.35326613070038 deg |
| largest panel rate (start rule), each panel | 3.4549e-8 rad/s, step 41 | the same |
| largest shaft acceleration (start rule) | 1.7810e-5 rev/s2, step 41 | the same |
| largest `2 pi n Q` | 575.1197906 W, step 602 | the same |
| wall time of the 10 s; first step after the launch | 4.11 s; 4.39 s | 3.97 s; 6.12 s |

- The height and the pitch of the truth series (51 points) are equal in the two runs.
- The status `mode` goes to `/diagnostics` at most 10 times per second of wall time, at the
  step of the stand-in when it goes out (ruling P20). In this run the probe got no message of
  the fallback, and the message "setpoints used" has the step 45. The two runs have the same
  commands, so the fallback ended at the same setpoint (step 40).

## 3. The agreement of the HS craft and the reduced model (design 7, plan Task 8)

Date: 2026-12-17. HS commit 1a69d433 (branch `controller-node`): the test
`tests/plant/test_sifly_agreement.py`, one test for each row of the table of design 7. The model
file is `~/claude-scratch/sifly-controller-model/controller_model.json` (variable
`FCS_SIFLY_CONTROLLER_MODEL`), written by the FS2 script
`packages/fcs-apps/ros/export_contract_model.py` at FS2 5145f944 (not dirty), PYC b3dbdf19 (not
dirty). The file stays outside the repository (design open point 12). This record gives the HS
values and the verdicts only. The values of the model and the derivatives side by side are in
the local record `~/claude-scratch/sifly-controller-model/record.md`; the sign test writes the
side-by-side file `hs_agreement_derivatives.json` beside the model file.

A skip of the test is not a pass: the gate of the first loop (design 8.3) needs a run with the
store and the model file. This is that run. Command, from the HS worktree:

```
HS_STORE_SIFLY=~/claude-scratch/2026-12-16/sifly/store HS_TEST_WORKERS=1 pixi run test \
  -p no:randomly -rxX tests/plant/test_sifly_agreement.py
```

Result on 1a69d433: 15 passed, 1 xfailed (7.6 s). The expected failure is the speed part of the
row "Axes and quaternion (inside HS)", and the row is a FAIL (expected failure, waits for the
owner), not a pass. The test `test_axes_and_quaternion_inside_hs_speed` has the mark
`xfail(strict=True, raises=AssertionError)` with the reason "design row wording: x[7] is the
surge u = U cos(pitch); the run file pins U = |nu|; waits for the owner" (section 3.1). The mark
is strict, so the test fails if the row starts to pass, and only an assert failure counts as the
expected failure. The pitch and height parts of that row are in
`test_axes_and_quaternion_inside_hs`, which must pass and passes. Before the mark (commit
59e3a477) the run of the test file with the guard set gave 1 failed, 94 passed; with the mark
(6e51d0d1), 95 passed, 1 xfailed. The pytest process uses the coarse wave table (`tests/conftest.py`, plan ruling P3), so its
trim differs from the trim of a plain process in the last digits (section 4 gives the trim of a
plain process).

**Result: 14 of 15 tested rows pass. One row fails (a hard stop of the plan: Task 9 does not
start); the file shows its speed part as a strict expected failure, not as a pass.** The row "Shaft ramp 100 rev/s^2 and 5 kW" is a stated gap with no test (16 rows in
the table).

| Row of design 7 | HS value | Tolerance | Verdict |
| --- | --- | --- | --- |
| Controls by index | `run.controls` `elevator_p_cmd`, `elevator_s_cmd`, `shaft_cmd`, scale 1; `sifly.yaml` (firmware 86d15a9, read only) has 3 controls, pairs `(elevator_p_cmd, elevator_p_cmd)`, `(elevator_s_cmd, elevator_s_cmd)`, `(shaft_cmd, shaft_speed)`; model plant names `elevator_P`, `elevator_S`, `shaft` by index | exact | pass |
| States by index | the 13 `TRUTH_NAMES`, `elevator_p.angle`, `elevator_s.angle`, `shaft.speed`, the 3 `.applied`, scale 1; the blocks of the model layout 0-2, 3-6, 7-12, 13, 14, 15 hold these sources; `n_x` 19 on both sides; the applied block 16-19 | exact | pass |
| Period | `controller_period_s` 0.05 s = model `sample`; 10 steps of `dt_s` 0.005 s; `stale_periods` 2 | 1e-12 s | pass |
| Units of u | `elevator_p_cmd`, `elevator_s_cmd` (rad) are the commands of the panels `elevator_p`, `elevator_s`; `shaft_cmd` (rev/s) of the propeller `shaft`; model units rad, rad, rev/s | exact | pass |
| Axes and quaternion (across the two sides) | `hydrosandbox.sim.body.quaternion(0.1, 0.2, 0.3)` and the three NED images of `rotation(q)` equal the PYC values; x2 is `down_m` and the model height is `-x[down]`; `nu` order u v w p q r on both sides | 1e-12 | pass |
| Axes and quaternion (inside HS) | pitch of x[3:7] = trim pitch: pass; x[2] = -(trim height) -0.2 m: pass; **x[7] = 5.998328570959138 m/s against the trim speed 6.0 m/s: FAIL** (difference 1.67e-3 m/s) | 1e-6 rad, 1e-6 m, 1e-6 m/s | **FAIL** (expected failure, strict xfail; waits for the owner) |
| Body origin | `a121_left` (0, -0.15, 0) m, `a121_right` (0, 0.15, 0) m, boresight (0, 0, 1); `vn300` (-0.1515, 0, -0.06355) m | 1e-9 m | pass |
| Mass | `mass_totals`: 37.0 kg; CG (0.0095946, 0, 0.0775757) m; inertia about the CG (2.896803, 11.881965, 10.279161) kg m^2 on the diagonal, item [0][2] +1.339179 kg m^2 (I_xz = -1.339179 kg m^2: both sides give minus the products, fossen2011 Eq. 3.44 / 3.19) | 1e-6 relative (no source) | pass |
| Elevator hinge (across the two sides) | `elevator_p` and `elevator_s`: unit vector `hinge_a` to `hinge_b` (0, 1, 0), signed by `Layout.hinge_axis` (0, 1, 0) (the axis of a right-hand positive angle, `MovingPanel`, `conventions.flap_sign`): (0, 1, 0) | 1e-9 | pass |
| Elevator travel | `limits_rad` (-0.3490658503988659, 0.3490658503988659) of each panel (±20 deg) | 1e-9 rad | pass |
| Servo | `servo_p` drives `elevator_p`, `servo_s` drives `elevator_s`; time constant 0.02 s | exact | pass |
| Shaft | `esc` drives `shaft`, time constant 0.1 s; `shaft` limits (0, 90) rev/s | exact | pass |
| Shaft ramp 100 rev/s^2 and 5 kW | not in HS (SiFly design F4) | - | stated gap, no test |
| Propeller | `PropellerScene` diameter 0.14 m; craft file `BLADES` 3, `PITCH_RATIO` 1.4, `AREA_RATIO` 0.5, name B3-50; the KT and KQ cubics of the `OpenWater` record of the built craft are the B-series of lewandowski2004 at the blades, P/D and AE/A0 of the model file (an extra check: bar 1e-12 of SiFly test T-4, not a bar of design 7) | 1e-9 m; names exact | pass |
| Trim against setpoints | trim speed 6.0 m/s (`flight.speed`, U = abs(nu)) and trim height 0.2 m = the model default setpoint | 1e-9 | pass (see the note on the speed) |
| Signs of each control | the seven HS signs and the seven model signs are the expected signs of design 7 | sign | pass |

How the rows read the HS craft (the choices of the test):

- Propeller: the HS `Propeller` holds the diameter and the KT and KQ cubics only. The blade
  count, P/D and AE/A0 are literals of `vessels/sifly/sifly.py` (the origin of the record, SiFly
  design 9.2). So the test compares those literals with the model file, and ties the record of
  the built craft to them through the B-series table
  `tests/vessels/data/bseries_lewandowski2004_appB.csv` (the helper `tests/bseries.py`, which
  `tests/vessels/test_sifly_file.py` also uses now). This tie is an extra check, for the owner
  to rule on (keep it or remove it): its bar 1e-12 is the bar of SiFly test T-4, not a bar of
  design 7. The row tolerance of design 7 (1e-9 m, names exact) applies to the diameter and the
  names.
- Mass: "1e-6 relative" is read item by item: each item within 1e-6 of its model value times
  that value. An item that is 0 in the model has no relative difference; its bar is 1e-6 times
  the largest item of the model value.
- Elevator hinge: the HS sign of a positive panel angle is right hand about the lateral
  direction m of the foil (`MovingPanel` docstring); `Layout.hinge_axis` holds that axis for each
  panel. The test signs the unit vector from `hinge_a` to `hinge_b` by its scalar product with
  that axis (here +1). The sign row confirms that sign on its own: a positive panel command
  gives `force_z` < 0 (more lift, the trailing edge down).

### 3.1 The failed row: the speed of the trim

The run file pins the speed U = abs(nu[0:3]) = 6.0 m/s (`SPEED_MS`, `flight.speed`;
`hydrosandbox/flight.py`: "speed: U = |nu[0:3]|"). The state x7 is the surge u. At the trim
pitch 0.023606039182042474 rad (1.3525 deg, plain process) the surge is u = U cos(pitch) =
5.9983283 m/s (`trim[flight.surge]`; 5.9983286 m/s in the pytest process). So "x[7] = trim
speed" misses by 1.67e-3 m/s, above 1e-6 m/s. The test is as design 7 words it, with a strict
expected-failure mark (above): the row stays a FAIL until the owner rules. No craft value, tolerance or JSON value is changed.

Which quantity each side pins:

| Side | Quantity |
| --- | --- |
| HS run file (the trim of `vessels/sifly/plant.py`) | the speed U = abs(nu[0:3]) = 6.0 m/s |
| reduced model, its own level trim (`rom.trim`) | the speed abs(nu) (the model file note of `rom_level_trim`) |
| controller default setpoint `speed` | the surge u = 6.0 m/s (the model file note of `default_setpoint`) |
| `check_hs_trim.py`, the trim of the reduced model beside the HS trim | abs(nu) of the HS state x[7:10] (section 4) |

The row "Trim against setpoints" passes as numbers (6.0 = 6.0), but the two values are two
quantities. The consequence: the controller's default setpoint is the surge 6.0 m/s, the HS
trim has the surge 5.9983 m/s, so the first loop starts 1.67e-3 m/s below its speed setpoint.
Both rows need the word of Denis: which speed the run file pins (U or u), and the words of the
two rows of design 7.

### 3.2 The HS control derivatives

`run.simulator.linearize(run.trim)` (design 19.32): the six rows about the body origin, body
axes, over the three commands. Units: N or N m per rad for the panel commands, per rev/s for the
shaft command. Column "test": the pytest process of the run above (coarse wave table). Column
"plain": a plain process of the default environment on the base of this branch (65b93d42; the
code of the simulator and the run file did not change in Task 8), `HS_STORE=<SiFly store>`,
`load_run("vessels/sifly/plant.py")` then `linearize` (5.3 s).

| Row | d/d `elevator_p_cmd` test | plain | d/d `elevator_s_cmd` test | plain | d/d `shaft_cmd` test | plain |
| --- | --- | --- | --- | --- | --- | --- |
| `force_x` (N) | 34.89495 | 34.91128 | 34.89882 | 34.91461 | 11.0875 | 11.08761 |
| `force_y` (N) | -14.68469 | -14.68546 | 14.68178 | 14.68508 | 0 | 0 |
| `force_z` (N) | -1037.458 | -1037.433 | -1037.456 | -1037.453 | 0 | 0 |
| `moment_x` (N m) | 164.7588 | 164.7618 | -164.7573 | -164.7615 | 0 | 0 |
| `moment_y` (N m) | -737.8157 | -737.7770 | -737.808 | -737.8040 | 8.517421 | 8.517499 |
| `moment_z` (N m) | 16.84637 | 16.84954 | -16.84509 | -16.84909 | 0 | 0 |

### 3.3 The stated gap, and a correction to design 8.1

The shaft ramp and the motor power limit are not in HS (SiFly design F4): a stated gap, no test.
Correction to design 8.1 (found in plan Task 7): design 8.1 says that the reduced model has "a
ramp of 100 rev/s^2 and a 5 kW limit". The reduced model has the ramp (`Shaft.ramp`) but no
power limit: the 5 kW limit `MOTOR_POWER_W` is in the FS2 plant only (`sifly.cad.definition`,
`power_limit_w`). So: the ramp is in the reduced model, the power limit in the FS2 plant, and
neither is in HS.

## 4. The trim check (design 8.1, plan Task 8)

Date: 2026-12-17. The HS trim of the run file in a plain process (full wave table), written by
`ros/scripts/sifly_trim_export.py` at HS commit 82dcd797:

```
HS_STORE=~/claude-scratch/2026-12-16/sifly/store XLA_PYTHON_CLIENT_PREALLOCATE=false \
  systemd-run --user --scope -q -p MemoryMax=16G -p MemorySwapMax=0 \
  pixi run python ros/scripts/sifly_trim_export.py ~/claude-scratch/2026-12-17/controller/task8/hs_trim.json
```

The file: `x` the 19 values of the state of step 0, `command` the trim command in the contract
order, `pitch_rad`, `height_m`, and `speed_ms` = the speed U = abs(nu) (not the surge u; the key
`surge_ms` gives u). `check_hs_trim.py` does not read `speed_ms` for the trim of the reduced
model (it copies it to its output only): it takes the speed `norm(nu[0:3])` and the height
`-down` of the HS state x (code of `check_hs_trim.py` at FS2 5145f944) and calls
`rom.trim(speed=..., height=..., throttle=True)`, which pins abs(nu). So the trim comparison is
like for like: abs(nu) on both sides.

The residual of the check takes the actuator STATES x[13:16] (the panel angles and the shaft
speed) as the command of the reduced model (the FS2 function `identify.rom_function` does that,
the servos settled on the angles), not the applied commands x[16:19] or `command` of the file.
At the trim the two are equal: in `hs_trim.json` the largest difference of x[13:16] and x[16:19]
is 0.0, and of x[16:19] and `command` is 0.0 (exactly equal).

| HS trim value | Value |
| --- | --- |
| pitch | 0.023606039182042474 rad (1.3525 deg) |
| `elevator_p_cmd` = `elevator_s_cmd` (= the panel angles at step 0) | -0.06662949850603378 rad (-3.8176 deg) |
| `shaft_cmd` (= the shaft speed at step 0) | 36.60145365477778 rev/s |
| speed U = abs(nu); surge u; heave w | 6.0 m/s; 5.9983283423714875 m/s; 0.1416230811094289 m/s |
| height | 0.2 m |

The check, in the FS2 worktree (FS2 5145f944, branch `hs3-contract`), from a shell with no HS
pixi activation (`env -i` keeps only `HOME`, `PATH` and `JAX_PLATFORMS`; the memory cap is
outside it):

```
cd ~/claude-scratch/2026-12-17/controller/fcs-sandbox2
systemd-run --user --scope -q -p MemoryMax=16G -p MemorySwapMax=0 \
  env -i HOME=$HOME PATH=/usr/bin:/bin:$HOME/.local/bin JAX_PLATFORMS=cpu \
  pixi run --locked -e ros python packages/fcs-apps/ros/check_hs_trim.py \
  ~/claude-scratch/2026-12-17/controller/task8/hs_trim.json \
  ~/claude-scratch/sifly-controller-model/hs_trim_check.json
```

The output file is local (it holds values of the model). The script printed the verdicts:

| Observer axis | Verdict |
| --- | --- |
| X | below its limit |
| Z | below its limit |
| L | below its limit |
| M | below its limit |
| N | below its limit |

Coefficients: the committed coefficients (the default of the script, the coefficients that the
controller flies). The HS trim elevator command of each panel is inside the trim box of the
tracking MPC (`tracking.ELEVATOR_TRIM_LIMIT`). Result: each of the five axes is below its limit;
by design 8.1 the trim gap gives no cause to expect a failure of the first loop on one axis. The
first loop waits for the failed row of section 3.

`git status --porcelain` before and after the check: FS2 worktree empty and empty; PYC
(`fcs-poc-pycontrol`, b3dbdf19) empty and empty; firmware (86d15a9) `?? .superpowers/` and
`?? .superpowers/`.
