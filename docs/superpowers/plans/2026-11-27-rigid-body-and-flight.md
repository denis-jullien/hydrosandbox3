# Rigid Body, `advance` and Free Flight Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Make the craft fly: `sim.state(trim)`, `sim.advance(state, command, outside=...)` with the rigid body coupled to the flow by scheme C, the servo dynamics, the reaction of a point mass on a turning joint, the joint load, the wake start of a turning joint, `sim.linear_model(trim)`, and the two proofs of design 19.34.

**Architecture:** The body is plain fp64 NumPy on the host (`sim/body.py`): mass matrix, momentum, attitude, one body update. `sim/advance.py` holds the state, the measurement of the one-step inertia with the engine seam, and the step: commands to servo angles, one flow step through the seam, the body update. The flow engines change in two places only: the lean poses of the device inputs and the wake start of a turning joint. The linear model is made from `linearize` and the mass matrices.

**Tech Stack:** Python 3.14, NumPy (no SciPy), Warp 1.19 through `DeviceEngine`, pytest, pixi.

**Spec:** `docs/superpowers/specs/2026-11-19-simulator-design.md`, section "19.34 The rigid body, `advance` and the free flight" (`grep -n "^### 19.34"`; the last section of the file). It builds on 19.32 (trim and `linearize`) with its block "Results of 19.32". Section 6 (rules 2, 3, 7, 8, 9, 13) and section 10 bind the interface. Prototypes (read-only, not in the repository): `~/claude-scratch/2026-11-27/body-design/` (`inertia_probe.py`, `coupling_proto.py`, `flight_proto.py`, `flight_proto3.py`, `host_cost.py`, with their logs): each number "measured" of 19.34 comes from them.

## Global Constraints

- Body axes: +x forward, +y starboard, +z down. `nu = (u, v, w, p, q, r)` about the body origin. A wrench is about the body origin, in body axes. The attitude is a unit quaternion, scalar first, body to NED.
- No new physics. Sources: the equation `fossen2011` Eq. 3.1; the mass matrix Eq. 3.44; `C(nu) nu` from the momentum, Eq. 3.46; the rotation from the quaternion Eq. 2.58; its rate Eq. 2.62; the normalisation Algorithm 2.1; the two-sided form `akcabay2014` Eq. 18 and `knudsen2024` §2.3; the momentum of a system with a moving mass `uicker2017` §12.14; the wake start `katz1991` §13.12; the weight and buoyancy of 19.32 (`sim/statics.py`). The corpus is at `/home/denis/myGit/marine-alexandria/corpus/` (read-only; search it with `grep -a`). Its markdown of `fossen2011` has known transcription faults (Eq. 4.6 row 4, Eq. 2.18): derive a matrix by hand and test it against an independent form before you trust the markdown. If the code needs a rule that 19.34 does not give, stop and report it.
- Scheme C, exactly (19.34, "One step"). The state at step n has `nu_n`, the joint angles reached by the step before, and the momentum `p_n = M_before nu_n + b_before` (`M_before`: the mass matrix at those angles; `b_before`: the relative momentum of the step before; zero before the first step). The step moves the joints to the angles of this step, which give `M` and `b`. Then `f_n = tau_flow + tau_weight + tau_buoyancy + tau_outside - c_n`, with `c_n = (w x P, w x H + v x P)` for `(P, H) = p_n`; `(M + K) a_n = f_n + K a_{n-1} - (M nu_n + b - p_n) / dt` (the last term is `((M - M_before) nu_n + b - b_before) / dt`); `nu_{n+1} = nu_n + dt a_n`; then the attitude turns by `dt` times the NEW rotation rate about its axis (the exact map for a constant rate) and is made of unit length; the position moves by `dt` times the new velocity in NED. `a` is zero before the first step; `b` is zero before the first step. `M` and `b` are those of the joint angles of this step.
- The numbers of 19.34: the step of the inertia measurement is that of `linearize` (`U tan(0.1 deg)`; over the largest span for a rate); two flow steps for each sign and each of the six body velocities (24 steps). They have no source: each text that gives one says "no source" or points to 19.34.
- Keys are handles (section 6, rule 2): a body velocity, an attitude angle, a servo angle or rate, a shaft speed are read by their handle; a wrench is a mapping by the six handles of `hs.rows`; a 6 x 6 matrix has `rows`, `columns` and `of(row, column)`. No public method returns a type that is not exported; no code of `src/` reads a private attribute of another module (`tests/test_import_boundary.py`). Each new public name goes in `src/hydrosandbox/__init__.py` and `docs/interface.md` is made again (`tests/test_readme.py::test_interface_summary_is_current` shows how).
- The flight works on the two engines (`"warp"`, `"reference"`) through the engine seam of `sim/engines.py` only. A state is made from a trim of its own simulator.
- A fault (section 6, rule 13; 19.34 "A fault"): the simulator does not raise in a run for a value that is not finite; it gives a health line and the state keeps its last valid values, as 19.34 says. An error of the user (an unknown handle, a command that looks like degrees) raises at once with the handle named.
- Bands are hard. A band that fails is not tuned: the test becomes a strict expected failure (`raises=AssertionError`, the measured value in the reason, "waits for Denis") with a passing guard twin at 3 times the measured value, and the task report lists it.
- A test must fail when its rule is broken. Write each test first and see it fail; where the code exists already, break the rule one time to see the test fail, and say in the report which tests you checked this way.
- No shim, no dead code. Comments, docstrings and documents: Simplified Technical English.
- Commits: one line, a short subject and then the load-bearing facts and numbers. No co-author line. Stage by path, never `git add -A` or `-a`. Never stage `.trail/`. Do not run `trail`. Do not run a formatter on the whole tree.
- Scratch and logs: `~/claude-scratch/2026-11-27/flight/` (not `/tmp`, not the repository). One GPU (RTX 5060 Ti 16 GB), shared: read `memory.free` from `nvidia-smi` before a GPU run, leave 1 GB, one GPU run at a time. Do not start a background job and then end your turn.
- There is no bare `python`: use `pixi run python`. Test commands: `pixi run test` (up to 10 minutes), `pixi run test-validation` (about 45 minutes; do not run it whole unless a step says so), `pixi run test-oracle`, `pixi run typecheck`, `pixi run lint` (read the LAST line of typecheck and lint).

## Review Focus

1. A command that is not complete, a handle that is not a control of the vessel, a value that is not finite, an angle that looks like degrees, a key of `outside` that is not a row of `hs.rows`, a held quantity that is not one of the six body velocities: each is an error at once that names the handle; none makes a flow step. Tests: Task 4 test 3, Task 6 test 5.
2. A servo command that jumps (the rate of a first-order servo jumps): the reaction on the body is an impulse of the right size, and the flight stays finite. Tests: Task 3 test 5, Task 6 test 7.
3. A state after a fault, a state given to another simulator, a copy of a state: `advance` on a faulted state gives the same line and makes no step; another simulator refuses the state; a copy flies alone and does not change its source. Tests: Task 5 test 4, Task 6 test 6.
4. All six body velocities held: `advance` gives the part wrenches of a seam march at the same motion (equal bytes), and the held wrench is minus the sum of the other wrenches. Tests: Task 6 test 3.
5. A long flight: 2,000 steps with a speed that changes: the quaternion keeps the length 1, no health line of a full wake, no growth with no cause. Tests: Task 8 test 1.

## File Structure

| File | Job |
|---|---|
| `src/hydrosandbox/definition/frames.py`, `src/hydrosandbox/solver/device/geometry.py` | The lean poses (`FrameTree.motion_arrays`), used by the device inputs. |
| `src/hydrosandbox/solver/reference/step.py`, `src/hydrosandbox/solver/device/_geometry_kernels.py`, `geometry.py` | The wake start of a turning joint. |
| `src/hydrosandbox/sim/body.py` (new) | Mass matrix, momentum, the terms of the rotating axes, the attitude, one body update. No engine, no solver import. |
| `src/hydrosandbox/sim/actuators.py` (new) | The servo and the shaft over one step; the `Command` record. |
| `src/hydrosandbox/sim/advance.py` (new) | `State`, `Outputs`, `JointLoad`, `WrenchMatrix`; the inertia of one step; `advance`. |
| `src/hydrosandbox/sim/linear.py` (new) | `LinearModel`, `linear_model`. |
| `src/hydrosandbox/sim/engines.py`, `simulator.py`, `trim.py` | `EngineStep.strip_force_n`; thin methods `state`, `command`, `thrust_of`, `advance`, `measure_inertia`, `linear_model`; what the flight needs of a trim through module functions. |
| `tests/flight_craft.py` (new) | Shared helpers of the flight tests: the light boat, a craft with a point mass on a joint, scheme D, the controller of proof 2. |
| `tests/sim/test_body.py`, `test_actuators.py`, `test_state.py`, `test_advance.py`, `test_linear_model.py`, `test_flight.py`, `tests/solver/...`, `tests/validation/test_flight_engines.py` | The tests. |
| `README.md`, the design section | The user text; the block "Results of 19.34". |

---

### Task 1: The lean host path

**Files:**
- Modify: `src/hydrosandbox/definition/frames.py` (`FrameTree.motion_arrays`), `src/hydrosandbox/solver/device/geometry.py` (`_poses`)
- Test: `tests/definition/` (the file that tests `FrameTree.motion`), `tests/solver/device/test_geometry.py`

**Interfaces:**
- Produces: `FrameTree.motion_arrays(self, frame: Frame, angles: Mapping[Signal, float]) -> tuple[NDArray[np.float64], NDArray[np.float64]]`: the rotation (3, 3) and the position (3,) of `motion(frame, angles)`, with plain arrays: no `Pose` record, no check of a rotation matrix, no check of an angle for degrees (the caller has checked the angles). `angles` gives each joint angle of the chain. For `BODY` and for a chain of fixed joints: the identity and zeros.
- `_poses` of the device inputs uses it. Nothing else changes in this task.

- [ ] **Step 0: Before any edit**, measure and save in the scratch directory: the p50 of 300 calls of the seam step (`sim.trim_problem(...)`'s engine or the engine of the simulator: read `~/claude-scratch/2026-11-27/engine-overhead/split.py` for a way to time the host part and the graph apart) for the boat and the MiniPOC, with the default; and inside `write_inputs`: the time of the poses and the time of the nine `assign` calls, each apart. Save the device wrenches of each run of `tests/solver/device/runs.py` (`.npy`).
- [ ] **Step 1: Write the failing tests.** (1) `motion_arrays` against `motion` for each frame of the reference boat and of the MiniPOC at 20 random joint angle sets inside the servo limits: rotation and position within 1e-15. (2) `motion_arrays` of `BODY` is exactly the identity and zeros. (3) The device poses with `motion_arrays` against the poses of before: within 1e-15 in fp64.
- [ ] **Step 2: Run them; they must fail.**
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** `pixi run pytest tests/definition tests/solver/device -q`, then `pixi run test` and `pixi run test-oracle`. The device against the reference stays in its bands. Compare the device wrenches with the files of Step 0: equal bytes, or report the largest change (the fp32 inputs can change in the last bit).
- [ ] **Step 5: Measure again** as in Step 0 and report the two step times, the time of the poses and the time of the nine `assign` calls, before and after. Decision rule for the packed copy of 19.34 ("one packed copy to the device in place of nine"): do NOT build it in this task; report the measured time of the nine `assign` calls; the coordinator decides with that number.
- [ ] **Step 6: Commit** (typecheck and lint clean).

---

### Task 2: The wake start of a turning joint

**Files:**
- Modify: `src/hydrosandbox/solver/reference/step.py` (`aft_corners` near line 469 and its call in `march_wake`), `src/hydrosandbox/solver/device/_geometry_kernels.py` (`aft_corner`, `strip_geometry`), `src/hydrosandbox/solver/device/geometry.py` (the launch)
- Test: `tests/solver/test_march_aft_corners.py`, `tests/solver/device/test_geometry.py`

**Interfaces:**
- The rule (19.34): the path of a trailing-edge node over the step is `dt` times the velocity of the water against the node: the body onset at the node (`onset_of_body(nu, node)`) MINUS the velocity of the node from the motion of its joint. The velocity of the node from its joint is the change of the node over the step divided by `dt` (reference: `(moved.te_nodes - last.te_nodes) / dt_s`, as `point_velocity` for the collocation points; device: `rotation_rate x0 + position_rate` of the group of the node, as the kernel has it for the points). The rest of the rule of `aft_corners` does not change (the part along the node line, `te_fraction`, no backward corner). Zero at the first step.
- The start corners of the wake and the junction wake follow from the aft corners as before.

- [ ] **Step 1: Write the failing tests.** (1) Reference: a wing on a revolute joint about +y at its leading edge, at 6 m/s, the joint angle rising by 0.002 rad for each step: the aft corners against the rule written by hand in the test (1e-12); they differ from the aft corners of the body velocity alone. (2) Device: the same case against the reference within `KERNEL_BAND`. (3) With joint angles that do not change (also not zero), the aft corners have the bytes of before on the two engines.
- [ ] **Step 2: Run them; (1) and (2) must fail.**
- [ ] **Step 3: Implement** on the two engines, with the docstrings (the source `katz1991` §13.12: the wake start is at 0.2 to 0.3 of the distance that the trailing edge covers in the step).
- [ ] **Step 4: Run** `pixi run pytest tests/solver -q`, `pixi run test`, `pixi run test-oracle`. Each stored reference run with constant joint angles must keep its bits: report the stored runs that change, with their names and the largest change of a part force (a run with a joint that moves changes; say which runs have one).
- [ ] **Step 5: The device wrenches** of the runs of `tests/solver/device/runs.py` against the files of Task 1 Step 0 (after Task 1): equal bytes for a run with constant angles.
- [ ] **Step 6: Commit** (typecheck and lint clean).

---

### Task 3: The body algebra

**Files:**
- Create: `src/hydrosandbox/sim/body.py`
- Create: `tests/flight_craft.py` (the craft with a point mass on a joint; more helpers come in later tasks)
- Test: `tests/sim/test_body.py`

**Interfaces:**
- Consumes: `statics.masses(vessel, angles)` (the rigid body first, then each point mass at its place).
- Produces (all fp64, plain functions, no engine):
  - `mass_matrix(vessel, angles) -> NDArray` (6, 6): `fossen2011` Eq. 3.44 for the rigid body with its `inertia_cg_kgm2` moved to the body origin, plus each point mass.
  - `relative_momentum(vessel, angles, angles_before, dt_s) -> NDArray` (6,): `b = (sum m_i u_i, sum m_i r_i x u_i)` over the point masses, `r_i` at `angles`, `u_i = (r_i - r_i_before) / dt_s`. Zeros when `angles_before` is None.
  - `rotating_axes_term(momentum, nu) -> NDArray` (6,): `(w x P, w x H + v x P)` for the momentum `(P, H)`.
  - `rotation(q) -> NDArray` (3, 3) body to NED (`fossen2011` Eq. 2.58); `roll_pitch(q) -> tuple[float, float]`; `quaternion(roll, pitch, yaw=0.0) -> NDArray` (4,).
  - `attitude_step(q, omega, dt_s) -> NDArray` (4,): `q` times the quaternion of the rotation by the angle `|omega| dt_s` about `omega`, then of unit length.
  - `body_update(*, mass, inertia, momentum_before, relative_now, nu, accel_before, wrench, held, dt_s) -> BodyStep`: `mass` and `inertia` (6, 6): `M` of this step and `K`; `momentum_before` (6,): `M_before nu_n + b_before`; `relative_now` (6,): `b` of this step; `wrench` (6,): the sum of the flow, the weight, the buoyancy and the outside wrench; `held`: a tuple of indices 0 to 5. It gives `BodyStep(accel, nu, held_wrench)`: scheme C of the Global Constraints, with `c_n = rotating_axes_term(momentum_before, nu)` and the term `(M nu + relative_now - momentum_before) / dt_s`; a held index has the acceleration 0 and its row is not solved; `held_wrench` (6,) holds, in the held rows, `((M + K) a - rhs)` with the solved accelerations, and zeros elsewhere.
- `tests/flight_craft.py`: `mass_on_joint() -> tuple[hs.Vessel, hs.Servo]`: the reference boat with one `hs.PointMass` of 1.5 kg on the rake frame, 0.3 m aft of the rake joint, and 1.5 kg less in the rigid body.

- [ ] **Step 1: Write the failing tests**

1. `test_the_mass_matrix_against_fossen_by_hand` (design test 1): a rigid body of 70 kg with the centre of gravity at (0.1, 0.02, -0.3) and a full inertia matrix, plus one point mass: `mass_matrix` against Eq. 3.44 written entry by entry; and `M nu` with `rotating_axes_term(M nu, nu)` against the six component equations of `perez2005` Eq. 4.40 written by hand, for a `nu` with six values that are not zero and an acceleration: 1e-12 relative.
2. `test_a_constant_rate_turns_about_a_fixed_axis` (design test 2): `omega` = (0.3, -0.2, 0.5) rad/s, 1,000 steps of 5 ms: the rotation against the closed form (Rodrigues about the fixed axis by the angle `|omega| t`): 1e-12; the length of the quaternion within 1e-15 of 1 at each step.
3. `test_the_quaternion_and_the_euler_angles_agree`: `rotation(quaternion(roll, pitch))` equals `statics.attitude(roll, pitch)` within 1e-15 at five angle pairs; `roll_pitch` gives them back.
4. `test_a_free_body_keeps_its_momentum_to_first_order` (design test 3): no wrench, no held row, `K` zero, a rotation rate with a linear velocity: the linear velocity in NED and the angular momentum in NED at 2 s have an error that is halved, within 1.8 to 2.2, when the step is halved (steps 10, 5 and 2.5 ms).
5. `test_a_mass_that_moves_gives_its_reaction` (design test 16): the craft of `mass_on_joint`, at rest, no wrench, `K` zero; the rake angle follows a first-order answer to a step of 0.2 rad (time constant 0.05 s) for 0.5 s, then stays. At each step the whole momentum `M nu + b` is zero within 1e-12 times `m_i` times the largest speed of the mass; at the end each body velocity is below that value. A second case starts with a rotation rate of (0.1, 0.2, 0.05) rad/s: the error of the whole momentum in NED at 1 s is halved, within 1.8 to 2.2, when the step is halved.
6. `test_a_held_row_has_no_acceleration_and_gives_its_wrench`: a wrench with six values, rows 1, 3, 5 held: their acceleration is exactly 0; the other three equal the solve of the reduced system; `held_wrench` in a steady case (`accel_before` zero, `K` zero) is minus the wrench in the held rows.

- [ ] **Step 2: Run them; they must fail.**
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** `pixi run pytest tests/sim/test_body.py -q`, then `pixi run test`.
- [ ] **Step 5: Commit** (typecheck and lint clean).

---

### Task 4: The servo, the shaft and the command

**Files:**
- Create: `src/hydrosandbox/sim/actuators.py`
- Modify: `src/hydrosandbox/sim/simulator.py` (`Simulator.command`), `src/hydrosandbox/__init__.py` (`Command`)
- Test: `tests/sim/test_actuators.py`

**Interfaces:**
- Produces: `first_order(value, command, time_constant_s, limits, dt_s) -> tuple[float, float, bool]`: the command limited to `limits`, the new value `c + (value - c) exp(-dt_s / time_constant_s)` with `c` the limited command, the rate `(new - value) / dt_s`, and True when the command was outside the limits.
- Produces: `Command` (frozen, exported): a complete mapping from each control of the vessel (each servo command in rad, each shaft command in rev/s) to a value; `command[handle]`; `command.with_(handle, value) -> Command`; made by `Simulator.command(trim) -> Command` (each servo command at its trim value, each shaft command at its pinned value or 0). A handle that is not a control of the vessel: `UnknownKeys` with the handle; a value that is not finite or an angle that looks like degrees: the error of the simulator for it, with the handle.
- Produces: `actuator_step(vessel, command, angles, speeds, dt_s) -> ActuatorStep` (`angles`: the new servo angles by `servo.angle`; `rates`: by `servo.rate`; `speeds`: the new shaft speeds by `shaft.speed`; `health`: one line for each command outside its limits, with the value and the limits).

- [ ] **Step 1: Write the failing tests.** (1) Design test 4: a held command from 0: the angle after n steps against `c (1 - exp(-n dt / tau))`, 1e-12, for the servo of the boat's rake. (2) A command outside the limits stops at the limit and gives the health line with the value and the limits; inside the limits no line. (3) Review Focus 1 for the command: each wrong key or value is an error that names the handle; `with_` returns a new record and does not change the old one. (4) A shaft follows the same law with `limits_revps`. (5) `Simulator.command(trim)` is complete: each control of the boat and of the MiniPOC has a value; a tied command has the value of its target.
- [ ] **Step 2: Run them; they must fail.**
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** `pixi run pytest tests/sim/test_actuators.py -q`, then `pixi run test`.
- [ ] **Step 5: Commit** (typecheck and lint clean).

---

### Task 5: The state and the inertia of one step

**Files:**
- Create: `src/hydrosandbox/sim/advance.py` (the records and the measurement; `advance` itself is Task 6)
- Modify: `src/hydrosandbox/sim/engines.py` (`EngineStep.strip_force_n`: (S, 3) or None), `src/hydrosandbox/sim/simulator.py` (`state`, `measure_inertia`, `thrust_of`), `src/hydrosandbox/sim/trim.py` (only what a module function must give to `advance.py`), `src/hydrosandbox/__init__.py`
- Test: `tests/sim/test_state.py`, `tests/sim/test_engine_seam.py` (the strip forces)

**Interfaces:**
- Consumes: Task 3 (`mass_matrix`, `quaternion`), Task 4 (`Command`), the seam, `Trim` (its settled flow state, `nu`, `angles`, the pitch).
- Produces: `WrenchMatrix` (frozen, exported): `rows` (the six handles of `hs.rows`), `columns` (the six body velocity quantities of `hs.flight`: surge, sway, heave, roll_rate, pitch_rate, yaw_rate), `matrix` (6, 6) read-only, `of(row, column) -> float`.
- Produces: `State` (exported; `advance` writes it): `time_s`, `steps`, `position_m` (3,) NED, `attitude` (4,), `state[handle]` for the six body velocities, `flight.roll`, `flight.pitch`, `flight.speed`, each `servo.angle`, `servo.rate`, `shaft.speed`; `state[quantity] = value` for one of the six body velocities only (a kick; each other handle is refused with its name); `held` (the quantities); `step_inertia` and `mass_added` (`WrenchMatrix`: `K` and `Ma`); `faulted: bool`; `copy() -> State` (a copy with its own flow state; the two fly alone). Its flow state, its last acceleration and its momentum of the step before are private fields; module functions of `sim/advance.py` give them to the code of `src/` that needs them.
- Produces: `Simulator.state(self, trim: Trim, *, held: Sequence[Quantity] = ()) -> State`: the body at the origin of NED with the attitude of the trim (roll 0, the pitch of the trim, yaw 0), `nu` of the trim, the servo angles of the trim with rates 0, the shaft speeds 0, a COPY of the settled flow state of the trim, and `K` and `Ma` measured. A trim of another simulator is refused (both identities in the error); a held quantity that is not one of the six body velocities is an error that names it.
- Produces: `Simulator.measure_inertia(self, state: State) -> None`: `K` and `Ma` again from the present flow state, at the present `nu` and angles (19.34, "The inertia of one step": for each body velocity, plus and minus the step from two copies of the flow state, two flow steps each; `K[:, j] = -(first step, plus minus minus) dt / (2 d)`; `Ma[:, j]` the same with the first step minus the second). The state does not change but for the two matrices.
- Produces: `Simulator.thrust_of(self, trim: Trim) -> dict[Quantity, float]`: `{hs.rows.force_x: trim.thrust_needed_n}`.

- [ ] **Step 1: Write the failing tests** (GPU, marked as the GPU tests of `tests/sim`)

1. `test_the_inertia_of_one_step` (design test 5): the boat and the MiniPOC: `K` heave within 2 % of 16.23 and 18.31 kg, `Ma` heave within 2 % of 8.95 and 9.71 kg (the values of the prototype, `flight_proto3.log`), the largest eigenvalue size of `M^-1 K` within 0.01 of 0.274 and 0.439; a second `measure_inertia` from the same state gives the same bytes; the flow state of the state has the bytes of before the measurement.
2. `test_a_state_starts_at_the_trim`: each value by handle equals that of the trim; the attitude gives the pitch of the trim; the flow state is a copy (a step on the state's flow does not change the trim: `linearize` on the trim after 10 steps of the state gives the bytes of `linearize` before).
3. `test_wrong_trims_and_wrong_held_keys_are_refused`.
4. `test_a_copy_flies_alone` (Review Focus 3): written against the seam for now (two copies, steps on one): the other keeps its values and its flow; Task 6 adds the same with `advance`.
5. `test_the_seam_gives_the_strip_forces`: `EngineStep.strip_force_n` of each engine equals `strip_force_n` of `Simulator.prescribed` for the same motion (equal bytes), 10 steps.

- [ ] **Step 2: Run them; they must fail.**
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** `pixi run pytest tests/sim -q`, then `pixi run test`. Report `K`, `Ma` (full matrices) and the growth of the boat and the MiniPOC, the wall time of `sim.state(trim)`.
- [ ] **Step 5: Commit** (typecheck and lint clean).

---

### Task 6: `advance`

**Files:**
- Modify: `src/hydrosandbox/sim/advance.py` (`advance`, `Outputs`, `JointLoad`), `src/hydrosandbox/sim/simulator.py` (`Simulator.advance`), `src/hydrosandbox/__init__.py`, `tests/flight_craft.py` (`light_boat`, `scheme_d`)
- Test: `tests/sim/test_advance.py`

**Interfaces:**
- Consumes: Tasks 3, 4, 5; `statics` (weight and buoyancy at the angles and the attitude of the step); the seam.
- Produces: `Simulator.advance(self, state: State, command: Command, *, outside: Mapping[Quantity, float] | None = None) -> Outputs`: one step of 19.34 "One step". Order: the checks of the command and of `outside` (Review Focus 1; nothing written on an error or on a value that is not finite); `actuator_step` (the angles of this step); `M`, `b`, the weight and the buoyancy at these angles and at the attitude of the state; the seam step at `nu_n` and these angles; `body_update`; the attitude and the position with the new `nu`; the state is written. The two halves of 19.34 addition 4 are two functions of `advance.py` (the loads of the flow at a motion; the body update with its sub-step length), called one time each.
- Produces: `Outputs` (frozen, exported; one fixed type, rule 8): `time_s` (the end of the step), `out[handle]` as `State` after the step, `acceleration_of(quantity) -> float`, `loads` (`LoadsView`: `out.loads.of(part).wrench_body`, `.strip_force_n`), `joint_load_of(servo) -> JointLoad`, `held_wrench` (a read-only mapping by `hs.rows`), `mass_rigid`, `mass_added` (`WrenchMatrix`), `health` (the lines of the actuators, of the engine, of a fault), `flow_step_s` (the wall time of the flow step).
- Produces: `JointLoad` (frozen, exported): `flow_nm`, `buoyancy_nm`, `weight_nm`, `inertia_nm`, `total_nm`: 19.34 "The joint load", for the revolute joint that the servo turns (a servo that turns a flap: `UnknownKeys` that says a flap has no joint load).
- A fault as 19.34 "A fault". `advance` on a faulted state gives the same line and makes no step.
- `tests/flight_craft.py`: `light_boat(factor=10.0)` (the mass and the inertia of the boat divided by `factor`); `scheme_d(sim, state, command, outside, passes=6)`: one step of the iterated scheme of 19.34 approach D on the seam (6 passes with the relaxation `1 / (1 + growth)`, then the step), for the tests only.

- [ ] **Step 1: Write the failing tests** (GPU)

1. `test_the_release_holds_the_trim` (design test 7): the boat and the MiniPOC, 400 steps from `sim.state(trim)` with `sim.command(trim)` and `sim.thrust_of(trim)`: each body velocity within 0.001 m/s or rad/s of its trim value at each step; the pitch and the roll within 0.01 deg (measured 0.0003 m/s, 0.002 deg, 0.0001 deg).
2. `test_scheme_c_against_the_iterated_scheme` (design test 6): a kick of +0.05 m/s in heave (`state[hs.flight.heave] = value` before the first step), 200 steps: heave velocity within 0.005 m/s and pitch rate within 0.004 rad/s of `scheme_d`, on the boat and the MiniPOC (measured 0.0019 and 0.0011; 0.0023 and 0.0018). `light_boat()`: 200 steps finite and within 0.03 m/s (measured 0.011). Print the values. One more case, a record: an explicit loop (`K` set to zero in a copy of the state) on the light boat is not finite or above 1e3 inside 50 steps.
3. `test_all_six_held_is_a_prescribed_march` (Review Focus 4): the six body velocities held, 30 steps with a rake command that changes: the part wrenches have the bytes of the seam march at the same `nu` and the same servo angles; `held_wrench` is minus the sum of the flow, weight, buoyancy and outside wrenches within 1e-9 of the weight when the angles do not change.
4. `test_the_joint_load` (design test 13): (a) the body held, the servo at rest, the boat: `flow_nm` against the moment about the rake axis, at its place, of the wrenches of the elevator and the rudder written by hand from `out.loads` (1e-12 relative to the largest term); `buoyancy_nm` against `statics.volumes` by hand; (b) the craft `mass_on_joint`: `weight_nm` against `r x (R^T (0, 0, m g))` about the axis by hand; (c) the same craft, all six held, the rake command stepping by 0.1 rad: `inertia_nm` against minus the mass times its acceleration (the second difference of its place over the steps, in the body axes that do not move here) about the axis, 1e-10 relative to the largest value; the sign: a mass aft of the joint that accelerates down gives a moment of the sign written by hand in the test.
5. `test_wrong_inputs_make_no_step` (Review Focus 1): each case raises with the handle or gives the health line as the Global Constraints say; `state.steps` and the bytes of the flow state do not change.
6. `test_a_fault_holds_the_state_and_a_copy_flies_alone` (Review Focus 3): a seam whose step gives no wrench at step 5 (`tests/trim_craft.py::Fault`): the health line, `state.faulted`, the values of step 4 kept; the next `advance` gives the same line and `state.steps` stays; a state of another simulator is refused; a copy made at step 3 flies 10 steps alone and the source keeps its bytes.
7. `test_a_command_step_gives_a_finite_reaction` (Review Focus 2): the craft `mass_on_joint`, free, a rake command that steps by 0.1 rad at step 20: 200 steps finite; the pitch rate just after the step differs from the flight of the same craft with the mass put in the rigid body by the reaction: print the two pitch rates at steps 21, 25, 40 and the size of the difference (a record), and assert that the difference at step 21 has the sign of the reaction (the body turns against the leg).

- [ ] **Step 2: Run them; they must fail.**
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** `pixi run pytest tests/sim -q`, then `pixi run test`. Report: the values of tests 1, 2, 7; the p50 of a whole `advance` and of its flow step for the boat and the MiniPOC (300 steps), with the host parts apart (actuators, statics and mass matrix, body update, the rest).
- [ ] **Step 5: Commit** (typecheck and lint clean).

---

### Task 7: The linear model

**Files:**
- Create: `src/hydrosandbox/sim/linear.py`
- Modify: `src/hydrosandbox/sim/simulator.py` (`Simulator.linear_model`), `src/hydrosandbox/__init__.py`
- Test: `tests/sim/test_linear_model.py`

**Interfaces:**
- Consumes: `Simulator.linearize(trim)`, `mass_matrix`, `rotating_axes_term`, the `Ma` of `measure_inertia` (the model measures it from the settled state of the trim through the functions of Task 5; it does not need a `State` of the user).
- Produces: `LinearModel` (frozen, exported): `states` (the six body velocities, `flight.roll`, `flight.pitch`), `inputs` (each servo `angle` of the vessel, in the order of `vessel.controls`), `a` (8, 8) and `b` (8, n) read-only, `a_of(state_row, state_column)`, `b_of(state_row, input)`, `eigenvalues` (8,) complex, `made_by`.
- Produces: `Simulator.linear_model(self, trim: Trim) -> LinearModel`: 19.34 "The linear model": `(M + Ma) d(nu)/dt = J_nu d(nu) + J_att d(roll, pitch) - D d(nu) + J_cmd d(angles)` with `D` the derivative of `rotating_axes_term(M nu, nu)` over `nu` at the trim (central differences of step 1e-6); `d(roll)/dt = p + tan(pitch) r`; `d(pitch)/dt = q`. A trim of another simulator is refused.

- [ ] **Step 1: Write the failing tests** (GPU)

1. `test_the_kick_against_the_linear_model` (design test 8): the boat and the MiniPOC; the kick of Task 6 test 2, 400 steps of `advance`; the linear answer by the matrix exponential of `a` over one step (its series, 30 terms: no SciPy). From 0.5 to 2 s: heave velocity within 0.001 m/s, pitch rate within 0.002 rad/s, pitch within 0.0006 rad (measured 0.00029, 0.00075, 0.0002 on the boat). Before 0.5 s: print the largest difference of the pitch rate and its time (a record: 0.0059 rad/s at 0.125 s on the boat, 0.0102 at 0.035 s on the MiniPOC).
2. `test_the_roll_growth_against_the_linear_model` (design test 9): the boat, commands held, no controller, a kick of 0.0001 rad/s in roll rate, 1,200 steps: the slope of a line through the logarithm of the size of the roll while it is between 0.0001 and 0.01 rad is within 10 % of the largest real part of the eigenvalues (measured 1.408 against 1.460 1/s).
3. `test_the_two_planes_do_not_couple`: for the boat, the entries of `a` between the vertical plane (surge, heave, pitch rate, pitch) and the lateral plane are below 1e-3 of the largest entry (measured 1e-4); the eigenvalues of the vertical block and of the lateral block are those of `a` within 1e-6.
4. `test_the_kinematic_rows_and_the_command_columns`: the rows of roll and pitch of `a` are exactly `p + tan(pitch) r` and `q`; `b` in the velocity rows is `(M + Ma)^-1` times the command columns of the Jacobian (1e-12), zeros in the attitude rows.
5. `test_a_trim_of_another_simulator_is_refused`.

- [ ] **Step 2: Run them; they must fail.**
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** `pixi run pytest tests/sim/test_linear_model.py -q`, then `pixi run test`. Report the eigenvalues of the boat and the MiniPOC (the design table: boat -20.83, -19.47, -8.42, -8.18, -3.61, -0.0032 +- 1.089i, +1.460; MiniPOC the slowest -0.030 +- 0.543i, +0.666) and the values of tests 1 and 2.
- [ ] **Step 5: Commit** (typecheck and lint clean).

---

### Task 8: Proof 2 and the two engines

**Files:**
- Modify: `tests/flight_craft.py` (`controller_gains`, `pitch_and_roll_loops`)
- Test: `tests/sim/test_flight.py`, `tests/validation/test_flight_engines.py` (the validation tier)

**Interfaces:**
- Consumes: Tasks 5, 6, 7.
- `tests/flight_craft.py`: `controller_gains(model, vessel) -> Gains`: 19.34 test 10: `kp = I w^2 / |G|`, `kd = 2 z w I / |G|`, `I` the diagonal entry of `M + Ma` (pitch rate row; roll rate row), `G` the moment for each radian of the command (the rake on `moment_y`; the difference of the two flaps on `moment_x`), `s` the sign that makes the loop stable, `z` = 0.7, `w` = 5 rad/s (pitch) and 6 rad/s (roll). `pitch_and_roll_loops(gains, trim, reference_of_time) -> Callable[[State], Command]`: `rake = trim + s (kp (pitch - reference) + kd q)`; the two flaps in opposite senses by `s (kp roll + kd p)`. The prototype gains: 0.389 and 0.109 (pitch), 0.936 and 0.218 (roll).

- [ ] **Step 1: Write the failing tests** (GPU)

1. `test_the_flight_with_a_simple_controller` (design test 10; Review Focus 5): the boat, six degrees free, 2,000 steps, `sim.thrust_of(trim)` held, a step of +0.5 deg of the pitch reference at 0.5 s, a kick of 0.02 rad/s in roll rate at the start. Pass: no fault, each `out.health` empty; the roll below 0.3 deg at each step and below 0.001 deg after 4 s; the pitch rate below 0.001 rad/s after 8 s; the length of the attitude within 1e-12 of 1 at each step (measured: 0.084 deg, 0.000007 deg, 0.00002 rad/s). Print the pitch and the surge at 10 s (a record: 1.230 deg, 5.886 m/s) and the largest rake and flap angles.
2. `test_the_lateral_plane_held_gives_the_same_pitch`: with no kick, the flight of test 1 against the same flight with sway, roll rate and yaw rate held: the pitch within 0.001 deg at each step (measured 0.000001 deg).
3. `test_the_gains_follow_the_rule`: `controller_gains` of the boat within 2 % of the prototype values.
4. Validation tier (`tests/validation/test_flight_engines.py`, the marks of the slow reference tests): `test_the_two_engines_fly_the_same` (design test 11): the boat; each engine makes its own trim and its own state; the kick of +0.05 m/s in heave, 100 steps: each body velocity of the reference within 1e-4 of the speed (0.0006 m/s) of that of the GPU engine. Not measured before: run it one time first and report the values; if it fails the band, make it the strict form of the Global Constraints with the measured values and report it.

- [ ] **Step 2: Run them; they must fail** (the helpers do not exist).
- [ ] **Step 3: Implement** the helpers.
- [ ] **Step 4: Run** `pixi run pytest tests/sim/test_flight.py -q`, the validation test with its marks (log in the scratch directory; a reference step of the boat takes about 0.5 s or more), then `pixi run test`. Report each value, and the p50 and p99 of a whole `advance` over the flight of test 1.
- [ ] **Step 5: Commit** (typecheck and lint clean).

---

### Task 9: The records and the texts

**Files:**
- Modify: `README.md` (a section "Free flight": the interface as built, the scheme, the proofs, the limits of 19.34)
- Modify: `docs/superpowers/specs/2026-11-19-simulator-design.md` (a block "**Results of 19.34 (2026-11-27).**" at the end of section 19.34; no other edit of the design)

**Interfaces:**
- Consumes: Tasks 1 to 8 and their reports; the ledger of the run.

- [ ] **Step 1: The records** (design test 15; no band), with a script in the scratch directory, GPU: the step time of the boat and the MiniPOC (the seam step before Task 1, after Task 1, and a whole `advance` with its parts); `K`, `Ma` and the growth of the two craft; the eigenvalues of the linear model; the flight of proof 2 (the values at 0.4, 1, 2, 4, 6, 8, 10 s); the kick against the linear model (the values at 0.05, 0.25, 0.5, 1, 2 s). Compare each with the table of 19.34 and report each value that differs by more than its last printed digit.
- [ ] **Step 2: The texts.** The README section, with a short example that the README test runs (a release of 50 steps and one `advance` with a changed command). The block "Results of 19.34": a table of the tests 1 to 16 with the measured values and "holds" or "strict expected failure"; the records of Step 1 beside the values of the prototypes; each ruling of the ledger that changed a thing of 19.34; what the tasks found that 19.34 did not say. Each number has a source: a task report, the ledger, or the script of Step 1 (name it). No cause that nobody examined; an open item "waits for Denis".
- [ ] **Step 3: Run** `pixi run test`, `pixi run test-oracle`, typecheck, lint. Report each summary line. Commit.

---

## After the last task

The whole-branch review (with a short GPU probe of its own, as the review of the trim plan did), then `superpowers:finishing-a-development-branch`. The merge is the decision of Denis.
