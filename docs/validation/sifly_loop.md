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

The values of cases 3 and 4 are fill values of the test, not values of a model. `n_u: 4` of
case 4 is a fill value of this check only: the contract has 3 controls (`n_u` = 3).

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

Date: 2026-12-17. HS commit 5ebd971a (branch `controller-node`): the test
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

Result on 5ebd971a: 15 passed (6.6 s). With the guard set
(`tests/vessels/test_sifly_file.py tests/baseline/test_frozen_keys.py
tests/baseline/test_typed_crafts.py tests/test_import_boundary.py`, `HS_TEST_WORKERS=2`): 95
passed (67.3 s). The pytest process uses the coarse wave table (`tests/conftest.py`, plan ruling
P3), so its trim differs from the trim of a plain process in the last digits (section 4 gives
the trim of a plain process).

**Result: 15 of 15 tested rows pass** (the row "Axes and quaternion (inside HS)" on the wording
that Denis corrected on 2026-12-17, section 3.1). The row "Shaft ramp 100 rev/s^2 and 5 kW" is a
stated gap with no test (16 rows in the table).

| Row of design 7 | HS value | Tolerance | Verdict |
| --- | --- | --- | --- |
| Controls by index | `run.controls` `elevator_p_cmd`, `elevator_s_cmd`, `shaft_cmd`, scale 1; `sifly.yaml` (firmware 86d15a9, read only) has 3 controls, pairs `(elevator_p_cmd, elevator_p_cmd)`, `(elevator_s_cmd, elevator_s_cmd)`, `(shaft_cmd, shaft_speed)`; model plant names `elevator_P`, `elevator_S`, `shaft` by index | exact | pass |
| States by index | the 13 `TRUTH_NAMES`, `elevator_p.angle`, `elevator_s.angle`, `shaft.speed`, the 3 `.applied`, scale 1; the blocks of the model layout 0-2, 3-6, 7-12, 13, 14, 15 hold these sources; `n_x` 19 on both sides; the applied block 16-19 | exact | pass |
| Period | `controller_period_s` 0.05 s = model `sample`; 10 steps of `dt_s` 0.005 s; `stale_periods` 2 | 1e-12 s | pass |
| Units of u | `elevator_p_cmd`, `elevator_s_cmd` (rad) are the commands of the panels `elevator_p`, `elevator_s`; `shaft_cmd` (rev/s) of the propeller `shaft`; model units rad, rad, rev/s | exact | pass |
| Axes and quaternion (across the two sides) | `hydrosandbox.sim.body.quaternion(0.1, 0.2, 0.3)` and the three NED images of `rotation(q)` equal the PYC values; x2 is `down_m` and the model height is `-x[down]`; `nu` order u v w p q r on both sides | 1e-12 | pass |
| Axes and quaternion (inside HS), corrected 2026-12-17 | pitch of x[3:7] = trim pitch; x[2] = -(trim height) = -0.2 m; x[7] = 5.998328570959138 m/s = the trim surge (`trim[flight.surge]`), which equals U cos(trim pitch) within 1e-12 (bar of the team lead, plan Task 8) | 1e-6 rad, 1e-6 m, 1e-6 m/s | pass |
| Body origin | `a121_left` (0, -0.15, 0) m, `a121_right` (0, 0.15, 0) m, boresight (0, 0, 1); `vn300` (-0.1515, 0, -0.06355) m | 1e-9 m | pass |
| Mass | `mass_totals`: 37.0 kg; CG (0.0095946, 0, 0.0775757) m; inertia about the CG (2.896803, 11.881965, 10.279161) kg m^2 on the diagonal, item [0][2] +1.339179 kg m^2 (I_xz = -1.339179 kg m^2: both sides give minus the products, fossen2011 Eq. 3.44 / 3.19) | 1e-6 relative (no source) | pass |
| Elevator hinge (across the two sides) | `elevator_p` and `elevator_s`: unit vector `hinge_a` to `hinge_b` (0, 1, 0), signed by `Layout.hinge_axis` (0, 1, 0) (the axis of a right-hand positive angle, `MovingPanel`, `conventions.flap_sign`): (0, 1, 0) | 1e-9 | pass |
| Elevator travel | `limits_rad` (-0.3490658503988659, 0.3490658503988659) of each panel (±20 deg) | 1e-9 rad | pass |
| Servo | `servo_p` drives `elevator_p`, `servo_s` drives `elevator_s`; time constant 0.02 s | exact | pass |
| Shaft | `esc` drives `shaft`, time constant 0.1 s; `shaft` limits (0, 90) rev/s | exact | pass |
| Shaft ramp 100 rev/s^2 and 5 kW | not in HS (SiFly design F4) | - | stated gap, no test |
| Propeller | `PropellerScene` diameter 0.14 m; craft file `BLADES` 3, `PITCH_RATIO` 1.4, `AREA_RATIO` 0.5, name B3-50; the KT and KQ cubics of the `OpenWater` record of the built craft are the B-series of lewandowski2004 at the blades, P/D and AE/A0 of the model file (an extra check: bar 1e-12 of SiFly test T-4, not a bar of design 7) | 1e-9 m; names exact | pass |
| Trim against setpoints | trim speed 6.0 m/s (`flight.speed`, U = abs(nu)) and trim height 0.2 m = the model default setpoint (the default `speed` is the surge u: equal as numbers; the first-loop gate publishes the trim surge, section 3.1) | 1e-9 | pass |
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

### 3.1 The speed of the trim (row corrected 2026-12-17)

The first wording of the row ("x[7] = trim speed") failed by 1.67e-3 m/s: the run file pins the
speed U = abs(nu[0:3]) = 6.0 m/s (`SPEED_MS`, `flight.speed`), and x7 is the surge u = U
cos(pitch) = 5.9983283 m/s at the trim pitch 0.023606039182042474 rad (plain process; 5.9983286
m/s in the pytest process). Denis decided on 2026-12-17 to correct the row (x[7] = the surge of
the trim) and to fly at the trim's own surge: the first-loop gate publishes the trim surge as
the speed setpoint (design 7 and 8.3, corrected); no craft value changes.

Which quantity each side pins:

| Side | Quantity |
| --- | --- |
| HS run file (the trim of `vessels/sifly/plant.py`) | the speed U = abs(nu[0:3]) = 6.0 m/s |
| reduced model, its own level trim (`rom.trim`) | the speed abs(nu) (the model file note of `rom_level_trim`) |
| controller default setpoint `speed` | the surge u (the model file note of `default_setpoint`) |
| first-loop gate (design 8.3, corrected) | the speed setpoint = the trim surge, 5.99833 m/s |
| `check_hs_trim.py`, the trim of the reduced model beside the HS trim | abs(nu) of the HS state x[7:10] (section 4) |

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
neither is in HS. Note 2026-12-30: HS has the two limits and a torque limit now (`sifly.md`, "The motor
limits").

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
agreement of section 3 passes (15 of 15 tested rows, the speed row on its corrected wording).

`git status --porcelain` before and after the check: FS2 worktree empty and empty; PYC
(`fcs-poc-pycontrol`, b3dbdf19) empty and empty; firmware (86d15a9) `?? .superpowers/` and
`?? .superpowers/`.

## 5. The first closed loop (design 8.3, plan Task 9)

Date: 2026-12-17. HS commit cc47b783 (branch `controller-node`): the gate script
`ros/scripts/sifly_loop_gate.py`, gate `first-loop`. FS2 worktree at 5145f944 (branch
`hs3-contract`; the node `fcs_sifly_contract` of 915a2cbe), its colcon overlay built with the
`hs_interfaces` of the HS worktree. PYC b3dbdf19, firmware 86d15a9 (read only). The run file
`vessels/sifly/plant.py` (5 ms step, controller period 50 ms, 19 states, stale limit 2 periods),
store `~/claude-scratch/2026-12-16/sifly/store`. Lockstep, calm water. Command, from the HS
worktree (one run at a time):

```
FCS_SANDBOX2=~/claude-scratch/2026-12-17/controller/fcs-sandbox2 \
HS_STORE=~/claude-scratch/2026-12-16/sifly/store \
  systemd-run --user --scope -q -p MemoryMax=16G -p MemorySwapMax=0 \
  pixi run -e ros python ros/scripts/sifly_loop_gate.py first-loop \
  --folder ~/claude-scratch/sifly-controller-model/gates/cc47b783/<label> --label <label> \
  --settle 5 --seconds <60 or 5> --agreement "5ebd971a: 15 passed"
```

The result JSON, the log of the launch and the log of the node are in that folder, outside the
repository (the JSON holds the observer estimates: values of the reduced model, design 7). The
JSON keeps each state, each setpoint and each true state of epoch 1.

### 5.1 The start and the setpoint

- The setpoint on `/fcs/controller/setpoint`, from the trim of the run file at run time
  (decision of the owner 2026-12-17, design 8.3 corrected): `height_m` 0.2, `turn_rate_rads` 0
  (straight flight), `surge_ms` 5.9983283423714875 (the trim surge, U cos(trim pitch), U 6.0 m/s,
  trim pitch 1.35253 deg). The gate published it before the node started. The node wrote the log
  line `setpoint {'height': 0.2, 'speed': 5.9983283423714875, 'turn_rate': 0.0}` after "ready",
  before the launch of the plant: the setpoint was taken. (`/diagnostics` of the node has no key
  of the setpoint; a refused setpoint is a WARN, and there was none.) The flight shows it too:
  the surge x[7] of the state at 65 s is 5.9983287 m/s (float32) in runs A and B, the trim surge,
  not the 6.0 m/s of the default setpoint of the node.
- "ready" of the node after 17.3 s, 17.3 s and 17.1 s (wiring, run A, run B; the terminal set of
  the FS2 worktree is kept).
- The environment of the node: the environment of a login shell with no pixi activation (`env -i
  HOME USER bash -l`), with `RMW_IMPLEMENTATION`, `ZENOH_CONFIG_OVERRIDE`, `JAX_PLATFORMS=cpu`,
  `OPENBLAS_NUM_THREADS=1`, `OMP_NUM_THREADS=1` added. 127 variables of the gate process were
  removed, among them each variable of the HS pixi activation (`AMENT_PREFIX_PATH`,
  `CMAKE_PREFIX_PATH`, `COLCON_PREFIX_PATH`, `CONDA_*`, `FCS_INTERFACES_SRC`, `HS_STORE`,
  `HS_TEST_WORKERS`, `INIT_CWD`, `LD_LIBRARY_PATH`, `PIXI_*`, `PYTHONPATH`, `RMW_IMPLEMENTATION`,
  `ROS_*`); 2 got the value of the login shell (`PATH`, `XDG_DATA_DIRS`). The full list is at the
  top of the log of the node.
- The gate called `/fcs/plant/reset` after the truth of step 11 of epoch 0 (the node answered the
  state at 50 ms, so the state at `t_ns` 0 of epoch 1 is a new start of the strategy in each
  run). The measured epoch is epoch 1: 65 s, 13000 steps, states 0 to 1300; the measured span is
  the states 100 to 1300 (5 s to 65 s).
- The scope of `systemd-run` (cap 16 GB) holds each process of the loop: the gate, the router,
  the `pixi run` of FS2, `ros2 run` and the node, `ros2 launch`, the plant and the stand-in (each
  in the cgroup `run-p<pid>.scope` of the run; read from `/proc/<pid>/cgroup` during the run).

### 5.2 The runs

| Run | Sim time | Gate wall time | Wall s per sim s | Result |
| --- | --- | --- | --- | --- |
| wiring | 10 s (5 + 5) | 29.2 s | 0.554 | each item pass |
| A | 65 s (5 + 60) | 60.0 s | 0.549 | each item pass: the loop holds |
| B | 65 s (5 + 60) | 59.0 s | 0.540 | each item pass: the loop holds |

The wall time per sim second is from the arrival of step 1 of epoch 1 at the gate to that of
step 13000 (lockstep: the plant waits at each controller instant for the answer). The gate wall
time is from the start of the node to the end of the run (with the 17 s to "ready").

After the runs, commit 0c76495f changed item 4 of the script only: a window of the node at
ERROR, or a sampled ratio that is NaN or missing, makes the verdict "undecided". Runs A and B
have neither (0 and 0, read from their JSON), so their verdicts do not change. A wiring run of
10 s on 0c76495f: each item pass, 0.544 wall s per sim s.

Fix round 1 of the review, commit 45422b3f, made items 3 and 4 stricter (no new flight: the
gate `reevaluate` computes items 3 and 4 from the kept result JSON and the kept log of the node
of each run). Item 3 also fails on an ERROR line in the log of the node (all of the run) or with
no message of the node. Item 4 is "undecided" unless the windows of the node hold each step of
the span and the log of the node has no ERROR line. The node logs an ERROR and does not set its
window to ERROR when its diagnostics of one step fail (that step gets no ratio test). Runs A and
B and the wiring run of 0c76495f, reevaluated: items 3 and 4 pass (section 5.3).

### 5.3 The five items of the success rule (runs A and B, the same numbers)

| Item (design 8.3) | Number | Verdict |
| --- | --- | --- |
| 1. Height within 0.05 m of 0.2 m (`BAND_M`, no source), 5 s to 65 s | 1201 states, none missing; height 0.199226 to 0.200000 m, largest offset 0.00077 m | pass |
| 1. Pitch within 1 deg of its mean (no source), 5 s to 65 s | mean 1.35262 deg; 1.35253 to 1.35648 deg, largest offset 0.0039 deg | pass |
| 2. The stand-in leaves the fallback at the 5th answer, no return | the first command out of the fallback answers the state of step 40 (the 5th state); 0 fallback commands after it; the status `mode` of epoch 1: fallback at step 0, "setpoints used" from step 40, and in each of the 37 (A: 38) messages after it | pass |
| 3. Each setpoint `status` 0, no refused state, no ERROR | 1311 setpoints of epoch 1 (copies included), 0 with `status` not 0; `states.refused` 0; 34 (B: 33) messages of the node in epoch 1, 0 at level ERROR; 0 ERROR lines (and 0 WARN lines) in the log of the node | pass |
| 4. No observer estimate at 0.99 of its limit or more | each ratio below 0.99 (axes X, Z, L, M, N): each message of the node in the span at level OK, each sampled ratio below 0.99 (30 and 29 samples), the windows hold each step of the span, 0 ERROR lines in the log of the node | pass |
| 5. The agreement test ran with the model file and passed | `5ebd971a: 15 passed` (section 3; given to the gate with `--agreement`, the gate does not run the test) | pass |

Item 4: the node sets the level WARN for a window when one step of it has an estimate at 0.99 of
its limit or more (`Window.stepped` of the node), and sends the ratios once each second of wall
time (sampled). Each message of the node after the reset (35 in run A, 34 in run B) had the
level OK. The windows hold each step of the span (`_coverage` of the script, commit 45422b3f):

| Check | Run A | Run B |
| --- | --- | --- |
| windows that overlap the span | 31 | 30 |
| the window before them ends before state 100; the last reaches state 1300 | yes | yes |
| pairs of messages where the steps of the window are not the change of `steps.total` | 0 | 0 |
| steps in these windows; answers with `status` 0 of the span; difference (steps at the two ends out of the span) | 1230; 1201; 29 | 1215; 1201; 14 |

So no step of the span had a ratio at 0.99 or more. A stated limit: the status of the node has
no message counter. A lost message is seen only as a break of `steps.total` (its steps are in no
window); a lost message of a window with no step is not seen, and it holds no step. The
estimates and the ratios are in the local record only.

### 5.4 Recorded values (no pass rule)

| Value | Run A | Run B |
| --- | --- | --- |
| MPC sources in the windows of the node that overlap the span (plan, last plan, terminal) | 1230, 0, 0 | 1215, 0, 0 |
| MPC sources in the windows of epoch 1 | 1305, 0, 0 | 1309, 0, 0 |
| answers with `status` 0 of epoch 1 (one per state 0 to 1300) | 1301 | 1301 |
| largest `solve_time_us`, epoch 1 | 61465, state 0 | 55078, state 0 |
| largest `solve_time_us`, span | 37063, state 287 | 42172, state 287 |
| median `solve_time_us`, epoch 1 | 4938 | 4986 |
| wall time per sim second | 0.549 | 0.540 |
| GPU memory, plant process; stand-in process | 776 MiB; 776 MiB | 776 MiB; 776 MiB |

- The node gives the steps by source as counts of a window (since its message before), not for
  each step. A window that overlaps the start or the end of the span also holds steps out of it,
  so the counts of the first row are more than the 1201 states of the span and change with the
  wall time of the windows. Each window of each run holds 0 steps of "last plan" and 0 of
  "terminal", and the windows hold each step of the span (5.3): the MPC flew a verified plan at
  each step of the span. The windows of epoch 1 hold 4 (A) and 8 (B) steps more than the 1301
  answers: the first window after the reset also holds steps of epoch 0, the last window steps
  after 65 s.
- The largest `solve_time_us` is that of the first state after the start (state 0). State 287
  (14.35 s) has the largest of the span in the two runs.
- The height and the pitch in each 5 s of epoch 1 (states, min, max, mean; run B equal):

| Time | Height min, max, mean (m) | Pitch min, max, mean (deg) |
| --- | --- | --- |
| 0 to 5 s | 0.18330, 0.20007, 0.19491 | 0.9338, 1.4817, 1.3438 |
| 5 to 10 s | 0.19923, 0.19997, 0.19978 | 1.3526, 1.3565, 1.3536 |
| 10 to 15 s | 0.19998, 0.20000, 0.19999 | 1.3525, 1.3526, 1.3526 |
| 15 to 65 s (each 5 s) | 0.20000, 0.20000, 0.20000 | 1.3525, 1.3525, 1.3525 |

  The lowest height of the epoch is 0.18330 m at 0.85 s, before the span. Design 8.2 expects
  the observer to learn the gap in the first seconds; the HS numbers show only the dip and the
  return, not its cause. From 15 s the height and the pitch are equal to the
  trim (0.2 m, 1.3525 deg) at 5 digits.

### 5.5 The same run two times (design 8.3)

Runs A and B: the true states of epoch 1 (13001 steps, 0 to 13000) and the setpoints of epoch 1
(1301, states 0 to 1300) are bit equal: each field of each message (`PlantTruth`: stamp, epoch,
step, `command_active`, position, quaternion, velocities, rates, command names and values;
`MpcSetpoint`: `state_seq`, `status`, `t_ns`, `n_u`, `u`). `solve_time_us` is wall time and is
not in the comparison. The gate `compare` of the script compares the fields (each float by its
bits); its result is
`~/claude-scratch/sifly-controller-model/gates/cc47b783/compare_runA_runB.json`.

- The first message of each step or state counts. The plant sends the record of a step again
  while it waits, so the copies change with the wall time (run A: 12 true states, 13 states, 10
  setpoints; run B: 11, 12, 10); they are not in the comparison.
- The comparison is of the fields, not of the serialized messages: the CDR serialization of
  `PlantTruth` holds padding bytes with no fixed value. Measured in two runs on the tree before
  cc47b783: the SHA-256 of the serialized `PlantTruth` was different at each of the 2001 steps,
  and each field of each step was bit equal. (`loop_gate.py lockstep` compares serialized
  messages in one process: a false "not equal" is possible there, a false "equal" is not.)

### 5.6 After each run

No process left (`pgrep -af "rmw_zenohd|ros2|hs_plant|fcs_controller|sifly_contract"`: none);
GPU free memory before and after each run 11.5 GB of 16 GB. `git status --porcelain` before
and after the runs: FS2 worktree empty and empty; PYC empty and empty; firmware
`?? .superpowers/` and `?? .superpowers/`. The FS2 checkout `/home/denis/chGit/fcs-sandbox2` was
not used (branch `ros-sim`).

## 6. The realtime gates and the start (design 9, plan Task 10)

Date: 2026-12-17. HS commit 9d743c33 (branch `controller-node`): the gates `realtime` and `start`
of `ros/scripts/sifly_loop_gate.py`. FS2 worktree at 5145f944 (branch `hs3-contract`, the node
of 915a2cbe), as section 5. The run file `vessels/sifly/plant.py` (5 ms step, controller period
50 ms, stale limit 2 periods = 100 ms, 6 m/s, trim height 0.20 m), store
`~/claude-scratch/2026-12-16/sifly/store`. The sea runs use a run file in the gate folder that
loads the run file and changes only the sea (`loop_gate.run_file`): `gate450` of
`scripts/plant_gate.py` (450 components); the fade goes to `other450` (the same systems, seed 2;
900 components in the fade), as the MiniPOC gates of `docs/validation/plant_node.md`. One run at
a time, each from the HS worktree:

```
FCS_SANDBOX2=~/claude-scratch/2026-12-17/controller/fcs-sandbox2 \
HS_STORE=~/claude-scratch/2026-12-16/sifly/store \
  systemd-run --user --scope -q -p MemoryMax=16G -p MemorySwapMax=0 \
  pixi run -e ros python ros/scripts/sifly_loop_gate.py <gate> \
  --folder ~/claude-scratch/sifly-controller-model/gates/9d743c33/<label> --label <label> <args>
```

| Gate | Labels | `<gate>` and `<args>` |
| --- | --- | --- |
| a | `a_calm_1` to `a_calm_3` | `realtime --seconds 60` |
| b steady | `b_steady_1` to `b_steady_3` | `realtime --seconds 60 --sea gate450` |
| b fade | `b_fade_1` to `b_fade_3` | `realtime --seconds 60 --sea gate450 --change-at 20` |
| e | `e_kept` | `start` (the kept terminal set of the FS2 worktree) |
| e | `e_cold` | `start --cache-dir ~/claude-scratch/2026-12-17/controller/gate-e-cache` (an empty folder) |

The result JSON, the raw messages, the log of the launch and the log of the node are in each
folder, outside the repository (the JSON holds the windows of the node with the observer ratios:
values of the reduced model). Before the runs on 9d743c33: four wiring runs on the tree before it
(calm 12 s; `gate450` with a fade at 5 s, 15 s; `start` with the kept set; `first-loop` 10 s:
each item pass, so the change of the start of the node in the script keeps the first loop).

How the gate measures (the module docstring has each rule):

- The start (design 5.6): the node first, "ready", the log line of the setpoint (the trim:
  height 0.2 m, turn rate 0, surge 5.9983283 m/s), then `loop.launch.py mode:=realtime
  realtime_factor:=1.0 controller:=none`, the wait for a truth of epoch 0 after step 20, the
  reset, then 60 s of sim time of epoch 1.
- The steps of the plant: the status "timing" of the plant on `/diagnostics`, with the measures
  of `loop_gate.gate_realtime` (the MiniPOC gates a and b): the count of steps from the first
  message after the reset to the end, the late steps (a step that ends after the end of its
  timer period), the mean step time (`Plant.step`) and publication time, the largest of each.
  The windows of the fade are 5 s of sim time before, during and after the fade start, as in
  `plant_node.md`; the gate sees the sim time through `/diagnostics` (about 1 Hz), so the fade
  starts between 20 s and about 21 s.
- "In flight": the craft touches the water when the body origin is at or below the calm water
  level (`-x[2] <= 0` of a state, each 50 ms). The SiFly has no hull force (foilborne only), so
  this is the test of the truth. In a sea the local surface can be above the mean level: the
  health lines of the plant are the second test (a foil fit point above the local sea gives the
  line `points_above_sea`; a fault stops the plant). "In flight" is true only for a whole
  epoch: the wait ended on sim time, no state is missing and the plant had no fault (fix round
  1, cef28536); a touch gives false, and a truth that stopped early gives "unknown". The raw
  files of 9d743c33 have no field `ended_by`: `realtime-again` takes the end as "sim time" when
  the kept timing statuses of the plant reach 60 s. Each of the 9 runs does (1201 states, none
  missing, no fault), so each is in flight by this rule too.
- The answer of the controller: for each state, the arrival at the gate of the first setpoint of
  that state minus the arrival of the state. The gate runs one callback at a time, so a backlog
  of the gate changes this time (it shows at state 0, after the reset: below). So the record
  gives state 0 apart: its answer by `solve_time_us` of the node, and the answers of the later
  states at the gate. The stand-in
  decides what is stale (by its sim time): its status "mode" is the result. `solve_time_us` is
  the time of the node on its own clock. The largest interval between two fresh setpoints at the
  gate is the number to compare with the stale limit.
- The CPU of each process: the user and system time of `/proc/<pid>/stat` from the reset to the
  end of the 60 s, over the wall time (1.00 = one CPU all the time; the machine has 24 CPUs).
- The load average: the machine is shared with other sessions, so the realtime numbers depend on
  its load. The 1, 5 and 15 min load averages before each run are in the tables.

### 6.1 The table of design 9

| Gate | Case | Result (3 runs of 60 s each, unless the row says otherwise) |
| --- | --- | --- |
| first loop (8.3) | lockstep, calm, 60 s, 2 runs | section 5: each item pass, the two runs bit equal |
| a | real time, calm, period 50 ms | in flight in each run (no touch; height 0.1828 to 0.2001 m); late steps 0, 0, 1 of 12,064, 12,063, 12,064; step 1.914 to 1.942 ms + publication 0.240 to 0.247 ms, largest step 3.16 to 5.53 ms; stand-in: out of the fallback at step 41 in each run, 0 returns to the fallback; state 0 (the start of the strategy; the stand-in is in the fallback): `solve_time_us` 56.8 to 57.6 ms, above one period in each run; after state 0 the largest answer at the gate 38.8 to 55.5 ms (state 287; 1 answer above 50 ms, in run 3), `solve_time_us` 38.1 to 54.9 ms; largest interval between fresh setpoints 81.6 to 98.6 ms against the stale limit 100 ms (0 intervals above it) |
| b steady (11.4 call 18) | real time, `gate450`, no fade | in flight in each run (no touch, no line `points_above_sea`, no fault; height 0.1250 to 0.2763 m, out of the 0.05 m band from 1.15 to 1.2 s); late steps 8, 16, 17 of 11,995, 12,008, 12,005; step 2.751 to 2.801 ms + 0.242 to 0.251 ms, largest step 6.22 to 6.65 ms; 0 returns to the fallback; state 0: `solve_time_us` 58.5 to 67.0 ms; after state 0 the largest answer at the gate 42.7 to 44.6 ms (state 287; 0 above 50 ms), `solve_time_us` 42.1 to 44.0 ms; largest interval between fresh setpoints 85.5 to 87.4 ms (0 above 100 ms) |
| b fade | real time, fade `gate450` to seed 2 at 20 s | in flight in each run (no touch, no line `points_above_sea`, no fault; height 0.1222 to 0.3036 m); late steps of the fade window (20 to 25 s) 21, 16, 12 of 997, 998, 1011 (step 3.435 to 3.590 ms); of the 5 s after it (25 to 30 s) 3, 0, 3 of 992, 992, 994; from 25 s to the end 5, 14, 4 of about 7015; whole epoch 32, 36, 20 of about 12,000; 0 returns to the fallback; state 0: `solve_time_us` 58.8 to 65.0 ms; after state 0 the largest answer at the gate 42.0 to 46.3 ms (state 287; 0 above 50 ms), `solve_time_us` 41.5 to 45.8 ms; largest interval between fresh setpoints 85.2 to 88.6 ms (0 above 100 ms) |
| e | start of the processes (node ready, plant, stand-in), 1 run each | kept terminal set: "ready" 17.75 s after the start of the node, the launch to the first step 3.65 s, to the first "setpoints used" 3.77 s (21.5 s from the start of the node). Empty `cache_dir`: "ready" 104.2 s (the node made and built the solver and built the terminal set), launch to the first step 3.82 s, to "setpoints used" 3.93 s (108.1 s from the start of the node). Load average (1, 5, 15 min): kept 2.04, 3.49, 3.92 before and 3.07, 3.62, 3.96 after; empty 2.91, 3.58, 3.94 before and 8.69, 5.04, 4.39 after (the build of the node uses the CPUs) |

No pass rule applies to gates a, b and e (design 9; ROS design 11.2). The observer (item 4 of
design 8.3, from 5 s to 60 s of each realtime run): each ratio below 0.99 in each of the 9 runs,
and the windows of the node hold each step of that span. Item 3 of design 8.3 in each run: each
setpoint `status` 0, no refused state, no message of the node at ERROR, no ERROR line in its log.
The MPC sources in the windows of the node of each epoch: 1204 to 1225 steps "plan", 0 "last
plan", 0 "terminal".

### 6.2 Each run

Real time, calm water, gate a:

| Run | Load average before | Late steps of steps | Step + publication, ms (mean) | Largest step / publication, ms | Wall s for the sim s | Height min, max, mean, m (5 to 60 s) | Pitch min, max, mean, deg (5 to 60 s) |
| --- | --- | --- | --- | --- | --- | --- | --- |
| a_calm_1 | 20.55, 9.50, 4.92 | 0 of 12,064 | 1.914 + 0.240 | 3.734 / 1.617 | 60.33 / 60.37 | 0.19923, 0.20000, 0.19998 | 1.3525, 1.3565, 1.3526 |
| a_calm_2 | 6.89, 7.86, 4.77 | 0 of 12,063 | 1.937 + 0.247 | 3.157 / 0.871 | 60.32 / 60.36 | 0.19923, 0.20000, 0.19998 | 1.3525, 1.3565, 1.3526 |
| a_calm_3 | 3.48, 6.48, 4.54 | 1 of 12,064 | 1.942 + 0.243 | 5.527 / 1.261 | 60.32 / 60.37 | 0.19923, 0.20000, 0.19998 | 1.3525, 1.3565, 1.3526 |

Over the whole epoch (0 to 60 s) the height is 0.18279 to 0.20007 m and the pitch 0.913 to
1.505 deg: the dip of the first second after the reset, as in lockstep (section 5.4). Another
job ran on the machine before run 1 (load average 20.55 over 1 min); run 1 has 0 late steps.

Real time, the gate sea `gate450`, no fade (gate b steady):

| Run | Load average before | Late steps of steps | Step + publication, ms | Largest step / publication, ms | Wall s for the sim s | Height min, max, mean, m (0 to 60 s) | Pitch min, max, mean, deg (0 to 60 s) | In the 0.05 m band until |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| b_steady_1 | 3.20, 5.51, 4.39 | 8 of 11,995 | 2.759 + 0.242 | 6.220 / 1.343 | 59.98 / 60.02 | 0.12749, 0.27528, 0.20015 | -1.516, 4.117, 1.354 | 1.2 s |
| b_steady_2 | 3.64, 5.21, 4.40 | 16 of 12,008 | 2.751 + 0.246 | 6.526 / 1.090 | 60.05 / 60.09 | 0.12808, 0.27625, 0.20018 | -1.472, 4.119, 1.351 | 1.2 s |
| b_steady_3 | 2.89, 4.52, 4.22 | 17 of 12,005 | 2.801 + 0.251 | 6.653 / 1.461 | 60.01 / 60.07 | 0.12497, 0.27027, 0.20001 | -1.268, 4.119, 1.355 | 1.15 s |

Real time, the fade from `gate450` to `other450` at 20 s (gate b fade):

| Run | Load average before | Whole epoch: late of steps | Before (15 to 20 s): late of steps, step ms | During (20 to 25 s) | After (25 to 30 s) | 25 s to the end | Height min, max, mean, m | Pitch min, max, mean, deg |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| b_fade_1 | 3.21, 4.25, 4.16 | 32 of 12,002 | 1 of 998, 2.764 | 21 of 997, 3.590 | 3 of 992, 2.825 | 5 of 7016, 2.784 | 0.12219, 0.30361, 0.20020 | -2.420, 4.379, 1.351 |
| b_fade_2 | 4.52, 4.59, 4.29 | 36 of 12,000 | 4 of 1000, 2.832 | 16 of 998, 3.520 | 0 of 992, 2.664 | 14 of 7013, 2.765 | 0.12237, 0.30317, 0.20023 | -2.414, 4.384, 1.349 |
| b_fade_3 | 3.11, 4.13, 4.16 | 20 of 12,001 | 0 of 982, 2.690 | 12 of 1011, 3.435 | 3 of 994, 2.734 | 4 of 7017, 2.731 | 0.12237, 0.30361, 0.20020 | -2.418, 4.375, 1.352 |

Whole epoch of the fade runs: step 2.793 to 2.866 ms + publication 0.232 to 0.256 ms; largest
step 6.44 to 7.35 ms, largest publication 0.72 to 1.89 ms; 60.00 to 60.01 wall s for 60.04 to
60.05 sim s; the height leaves the 0.05 m band at 1.2 s in each run.

The controller and the stand-in, each realtime run:

| Run | State 0: answer at the gate, ms | After state 0: largest answer at the gate, ms (state) | After state 0: median answer, ms | After state 0: answers above 50 ms; above 100 ms (gate) | Largest interval between fresh setpoints, ms (state) | `solve_time_us`: state 0; state 287; median | Stand-in |
| --- | --- | --- | --- | --- | --- | --- | --- |
| a_calm_1 | 17.3 | 40.6 (287) | 5.74 | 0; 0 | 84.0 (287) | 57550; 40004; 5269 | out of the fallback at step 41, 0 returns |
| a_calm_2 | 19.1 | 38.8 (287) | 5.82 | 0; 0 | 81.6 (287) | 57137; 38137; 5345 | the same |
| a_calm_3 | 17.0 | 55.5 (287) | 5.88 | 1; 0 | 98.6 (287) | 56769; 54885; 5361 | the same |
| b_steady_1 | 23.0 | 43.9 (287) | 7.33 | 0; 0 | 87.4 (287) | 61186; 43393; 6834 | the same |
| b_steady_2 | 20.2 | 42.7 (287) | 7.33 | 0; 0 | 85.5 (287) | 58499; 42076; 6828 | the same |
| b_steady_3 | 16.5 | 44.6 (287) | 7.39 | 0; 0 | 87.0 (287) | 67046; 44001; 6883 | the same |
| b_fade_1 | 59.3 | 46.3 (287) | 7.42 | 0; 0 | 88.6 (287) | 58821; 45787; 6917 | out of the fallback at step 41, 0 returns (the status "fallback" of epoch 1 arrived at the gate before the answer of the reset, so before the mark of the analysis: read from the raw file) |
| b_fade_2 | 21.6 | 42.0 (287) | 7.31 | 0; 0 | 85.2 (287) | 64163; 41503; 6822 | out of the fallback at step 41, 0 returns |
| b_fade_3 | 28.4 | 43.2 (287) | 7.40 | 0; 0 | 86.0 (287) | 65021; 42559; 6907 | the same |

- Each state of each run got an answer (1201 states, 0 with no answer; 1202 setpoints with the
  copy of state 0), each with `status` 0.
- The largest `solve_time_us` of each run is that of state 0 (56.8 to 67.0 ms: the start of the
  strategy; the stand-in is in the fallback then): above one period (50 ms) in each of the 9
  runs, below the stale limit (100 ms). With state 0 by the measure of the node, the largest
  answer of each run is that of state 0: 56.8 to 57.6 ms (gate a), 58.5 to 67.0 ms (b steady),
  58.8 to 65.0 ms (b fade). The largest after state 0 is state 287
  (14.35 s) in each of the 9 runs (38.1 to 54.9 ms), as in the lockstep runs (section 5.4). Its
  cause was not measured.
- The answer of state 0 at the gate (17.0 to 59.3 ms) is less than its `solve_time_us` in 8 of
  9 runs: the gate ran the callback of state 0 late (a backlog after the reset), so the
  answer of state 0 at the gate is not used. The answers of
  the other states agree with the node: the median answer is 0.47 to 0.50 ms above the median
  `solve_time_us`, the answer of state 287 0.5 to 0.7 ms above its `solve_time_us`.
- The largest interval between fresh setpoints is 81.6 to 98.6 ms in each run, at state 287 (the
  interval from the answer of state 286 to that of state 287). The stale test of the stand-in
  (`StandIn._age`, `hydrosandbox/plant/standin.py`) is "the time from the last fresh setpoint is
  more than 100 ms", by the sim time of its last record (5 ms steps) when a setpoint or a record
  arrives. The stand-in did not go to the fallback in any run. The interval of state k is about
  one period plus the answer time of state k minus that of state k - 1: with the usual answer of
  about 6 ms, one answer later than about 56 ms starts the fallback (from the rule and the
  numbers; not run).
- The stand-in left the fallback at step 41 in each run (the status "mode" gives the step of the
  record at that time; design 8.3 item 2 expects the answer of the state of step 40, the 5th).

The CPU of each process, from the reset to the end of the 60 s (1.00 = one CPU all the time):

| Case | Plant | Stand-in | Controller (FS2 node) | Gate | Router |
| --- | --- | --- | --- | --- | --- |
| a (calm), runs 1, 2, 3 | 0.585, 0.601, 0.596 | 0.157, 0.162, 0.165 | 0.126, 0.129, 0.130 | 0.029, 0.031, 0.031 | 0.000 each |
| b steady | 0.753, 0.752, 0.766 | 0.164, 0.169, 0.171 | 0.157, 0.157, 0.158 | 0.034, 0.034, 0.035 | 0.000 each |
| b fade | 0.782, 0.767, 0.753 | 0.174, 0.166, 0.162 | 0.159, 0.157, 0.158 | 0.036, 0.035, 0.034 | 0.000 each |

(The router: less than one clock tick, 0.01 s, in 60 s. The `ros2 launch`, `ros2 run` and
`pixi run` processes: 0.000.) The controller runs with `JAX_PLATFORMS=cpu`,
`OPENBLAS_NUM_THREADS=1` and `OMP_NUM_THREADS=1`.

The health lines of the plant (none at ERROR, so no fault in any run): in calm water the stated
lines of the run (`viscous_setting`, `drag_table_open_sweep`, `wave_part_unsteady`) and one
`radar_acquiring` at the start. In the sea runs also `radar_out_of_range`, `radar_coasting`
(the radars see the local surface) and `wake_on_plane` (1 to 15 free wake nodes put on the plane,
the rule of free-surface design 5.7). `radar_out_of_range` is a frame whose nearest direct echo
is out of the range window of the A121 model (0.10 m to 1.29 m, `sensors/a121.py`): with the
radars at the board underside 0.12 to 0.30 m above the mean level, this is the local surface
nearer than 0.10 m to a radar (from the window; the gate does not give which end). It is not a
touch: no line `radar_housing_under_water` (the radar housing in the water) and no line
`points_above_sea` (a foil fit point above the local sea) in any run. A health kind that lasts
less than 0.1 s can be lost in `/diagnostics` (ROS design 11.5, ruling P20).

The speed of the body (`|nu|` of the states, m/s), against the valid band of the T1 solve, 4.0
to 11.2 m/s (SiFly craft design, D2): calm 5.9981 to 6.0190; `gate450` 5.8802 to 6.1633; fade
5.8862 to 6.1689. Each run stays in the band.

### 6.3 What the numbers show

- The craft holds its flight in real time in each of the 9 runs: no touch of the water, no
  fault, no return of the stand-in to the fallback. In calm water the height and pitch from 5 s
  are those of the lockstep runs (section 5.4) at 5 digits.
- In the gate sea the controller holds the height above the mean level (design 5.5: it gets the
  true state, not the radar): the mean height is 0.2000 to 0.2002 m, the height 0.122 to 0.304
  m, the pitch -2.4 to 4.4 deg. The truth does not give the height above the local surface. This
  is the behaviour of the loop with the true state, not of the real boat (design 5.5).
- The step of the SiFly plant node is 1.91 to 1.94 ms in calm water and 2.75 to 2.87 ms in the
  sea (the MiniPOC in flight: 3.33 to 3.34 ms in calm water after the read fix, `plant_node.md`
  section 4). In the fade window it is 3.44 to 3.59 ms.
- Goal 4 of the ROS design (real time with a sea): the ROS design measured it as the late steps
  in the fade window and in the 5 s after it, and found the steady gate sea in flight not
  measured (11.2 gate b, 11.7 item 2: 725 to 745 of about 990 and 234 to 251 of about 1000 late,
  MiniPOC, 7420b547, a craft under water). The SiFly numbers: 12 to 21 of 997 to 1011 late in the
  fade window, 0 to 3 of 992 to 994 in the 5 s after it, 8 to 17 of about 12,000 in the steady
  gate sea, a craft in flight. Each sea run has late steps (8 to 36 of about 12,000). The ROS
  design gives no number that decides goal 4: goal 4 stays "not met" (design 9, row b fade; the
  decision of the owner of 2026-12-16); a new verdict is the owner's. The craft and the code both differ
  from the MiniPOC runs of 7420b547 (the read fix of the core came after them). A guard run of
  the MiniPOC gate on cef28536 (a check of the helpers of `loop_gate.py`; the MiniPOC run file,
  period 20 ms, the trim controller; load average 2.09, 2.30, 4.22 before): `HS_STORE=
  ~/claude-scratch/2026-12-15/ros-node/store systemd-run --user --scope -q -p MemoryMax=16G -p
  MemorySwapMax=0 pixi run -e ros python ros/scripts/loop_gate.py realtime --folder
  ~/claude-scratch/2026-12-17/controller/t10-minipoc-guard --label guard --seconds 6 --sea
  gate450 --change-at 2`: 788 of 1231 steps late (100 of 377 before the fade, 688 of 854 from
  2 s), step 4.44 ms, the craft out of the band at 0.3 s (file `realtime_guard.json` there).
- The start: with the kept terminal set the loop is closed 21.5 s after the start of the node
  (17.75 s of it to "ready"); with no terminal set 108.1 s (104.2 s to "ready"; plan Task 6
  measured 95.9 s to "ready" with a build). The HS side is warm in both (the trim facts of the
  gate load the run file first, so the kept trim and the Warp kernels exist): the launch to the
  first step is 3.65 and 3.82 s (the MiniPOC "warm" row of `plant_node.md` section 7, three
  processes with the trim controller: 5.4 and 6.2 s).
- The answer margin: the largest interval between fresh setpoints, 81.6 to 98.6 ms at state 287,
  is below the stale limit of 100 ms in each run; the smallest margin is 1.4 ms (a_calm_3), on
  the clock of the gate (the stand-in tests on the sim time of its records, at 5 ms steps).
- A finding for design 9, note 3 ("an answer of 70 ms does not start the fallback; two late
  answers in a row do"; the correction row is for the close-out of the plan): the stale test
  measures the time between fresh setpoints, not the answer time. That interval is one period
  plus the increase of the answer time. At 50 ms with a 100 ms limit, the fallback starts when
  one answer is more than 50 ms above the answer before it: about 56 to 61 ms after a 6 ms
  answer, by the phase in the 5 ms steps. So one answer of 70 ms after a normal one starts it
  (from the code of `StandIn._age` and the intervals above; not run). The firmware test
  `ticks_since_advance >= STALE_TICKS` is also a time from the last fresh setpoint (ROS design
  11.5).
- State 287 (14.35 s) has the slowest solve after state 0 in calm water, in the sea and in
  lockstep (section 5.4): the same state in each case; its cause was not measured.

### 6.4 After each run

No process left after each run (`pgrep -af "rmw_zenohd|ros2|hs_plant|fcs_controller|sifly_contract"`:
none). Free GPU memory before each run 11330 to 11594 MiB, after 11340 to 11594 MiB (16 GB
total; the plant and the stand-in take 776 MiB each, section 5.4). The cache of the cold start
(21 MB) was deleted after the run. The scope of `systemd-run` (cap 16 GB) holds each process of
the loop, as in section 5.1. The FS2 checkout `/home/denis/chGit/fcs-sandbox2` was not used.

## 7. Whole tier

Whole tier on 4d7f643c (2026-12-17, one run, after the fix wave of the final review): `lint` clean; `typecheck` and `typecheck-ros` 0 errors; `test-all` 4545 passed, 1 skipped, 24 xfailed, 0 failed (832 s); the `plant_run` tests with `HS_STORE`, `HS_STORE_SIFLY` and the model file 22 passed, 0 skipped (the 15 agreement tests are in them); `test-studio` 257 passed; `test-ros` 66 passed; `test-reference` 19 passed (1027 s). Logs: `~/claude-scratch/2026-12-17/controller/tier/`. The page tiers did not run (no page code changed). The commit after 4d7f643c changes text and one comment only. FS2: `test_contract_node.py` 24 passed on 5ffccafe; the `apps` group and the merge tier did not run on that head. Size of the FS2 worktree with its environment and build folder: 9.2 GB.
