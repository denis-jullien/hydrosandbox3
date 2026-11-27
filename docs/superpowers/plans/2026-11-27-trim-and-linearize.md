# Trim and `linearize` on the Settled March Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Give the steady straight flight of a craft (`sim.trim_problem(...).solve(...)`) and the derivatives of its loads there (`sim.linearize(trim)`), both from the settled march of the simulator.

**Architecture:** Three engine methods below the simulator (new state, one step, copy of a state) give one form to the two engines. A statics module gives the weight and the buoyancy wrench. The trim solves the rows on the straight wake first (captive solves), then corrects on one running march with the straight-wake Jacobian; a fall back makes the Jacobian on running marches. `linearize` makes central differences on marches that go on from copies of the settled state of the trim. No body integration.

**Tech Stack:** Python 3.14, NumPy, Warp 1.19 (through `DeviceEngine`), pytest, pixi.

**Spec:** `docs/superpowers/specs/2026-11-19-simulator-design.md`, section "19.32 Trim and `linearize` on the settled march" (`grep -n "^### 19.32"`; it ends at the heading `### 19.33`). Section 6 of the same file (rules 2, 3 and 6) binds the interface. The probes of the design (read-only, not in the repository): `~/claude-scratch/2026-11-26/trim-probe/trim_probe.py`, `trim_probe_minipoc.py`, `derivative_reference.py` and their logs. The form of the problem is that of pycontrol (read-only): `/home/denis/chGit/fcs-poc-python-workspace/fcs-poc-pycontrol/src/fcs_poc_pycontrol/analysis/trim.py` (`TrimProblem`, `Trimmed`, `_require_rank`).

## Global Constraints

- Body axes: +x forward, +y starboard, +z down. `nu = (u, v, w, p, q, r)`. A wrench is about the body origin, in body axes.
- No new physics. The steady rows are `fossen2011` Eq. 3.1 with §4.1 Eq. 4.3 to 4.6 and the rotation of §2.2.1, as 19.32 writes them. If the code needs a rule that 19.32 does not give, stop and report it.
- The numbers of the solve are those of 19.32, exactly: `g` = 9.80665 m/s2; the window of 20 steps; settled when each solved row's mean over the last 20 steps is within 0.1 of its tolerance of its mean over the 20 steps before, and not before the steps in which the craft moves by its length plus the largest chord; a march not settled after the steps of 2 wake lengths fails; tolerance: a force row within `1e-5 * W`, a moment row within `1e-5 * W * span` (`W` the weight, `span` = `largest_span_m(layout)`); 8 corrections at most; the fall back when a correction does not make the largest row (in units of its tolerance) smaller by a factor of 2; steps of the differences: 0.1 deg for an angle, `U tan(0.1 deg)` for a velocity, `U tan(0.1 deg) / span` for a rate; `linearize` at `h` and `2 h`; the health flag at a spread above 0.1 % of the largest entry of the row. These numbers have no source: each text that gives one says "no source" or points to 19.32.
- Calls of this plan that 19.32 leaves open (each is named in the task that makes it, and is listed for Denis at the end): the error class of the count rule (`IllPosedTrim`); the row handles `hs.rows`; 8 Newton iterations at most in stage 1; the rank tolerance 1e-9 of pycontrol; a free surge needs a guess.
- Keys are handles (section 6, rule 2): no string and no array position is a key of the public interface. A handle of another vessel is refused (rule 3).
- The trim and `linearize` work on the two engines (`"warp"`, `"reference"`) through the engine seam of Task 1 only. They do not reach into `DeviceEngine` or `reference.step`.
- Bands are hard. A band that fails is not tuned: the test becomes a strict expected failure (`raises=AssertionError`, the measured value in the reason, "waits for Denis") with a passing guard twin at 3 times the measured value, and the task report lists it.
- The loads of a march are used as the engine gives them. Known limits of the flow (19.31, 19.33): with the default, a ripple of about 0.003 N in the speed; a free far end of the wake (`free_wake_m=inf`, or a wake shorter than the distance to the aftmost trailing edge) is not steady at some speeds. The tests of this plan use the default `hs.Lattice()`.
- No shim, no dead code. Comments, docstrings and documents: Simplified Technical English.
- Commits: one line, a short subject and then the load-bearing facts and numbers. No co-author line. Stage by path, never `git add -A` or `-a`. Never stage `.trail/`. Do not run `trail`.
- Scratch and logs: `~/claude-scratch/2026-11-27/trim/` (not `/tmp`, not the repository). One GPU (RTX 5060 Ti 16 GB), shared: read `memory.free` from `nvidia-smi` before a GPU run, leave 1 GB, one GPU run at a time. Do not start a background job and then end your turn.
- There is no bare `python`: use `pixi run python`. Test commands: `pixi run test`, `pixi run test-validation` (about 40 minutes; do not run it whole unless a step says so), `pixi run test-oracle`, `pixi run typecheck`, `pixi run lint` (read the LAST line of typecheck and lint).

## Review Focus

1. A pin, a tie or a guess on a handle that the motion does not know (`hs.flight.roll`, a servo `angle` signal, a handle of another vessel), a tie of a command to itself, a chain of ties, a pin on a tied command, pins on both `speed` and `surge`: each is an error that names the handle. Tests: Task 3 test 4.
2. A craft that cannot trim (a speed at which the lift cannot carry the weight; a guess far away): `TrimFailed` with its data after a bounded count of steps; no loop without end. Tests: Task 3 test 5, Task 4 test 5.
3. A fault of the engine in a march of a trim or of `linearize` (a load that is not finite): `TrimFailed` (or the error of `linearize`) with the health lines of the engine; no result with a `nan`. Tests: Task 4 test 6, Task 5 test 5.
4. `sim.linearize(trim)` with a trim of another simulator (another vessel, mesh or config): refused, the error names the two identities. Tests: Task 5 test 4.
5. A craft with a part that has no loft (no buoyancy of that part) and a craft with no free command (the unknowns are the pitch and the surge): the trim works; the result says which parts have buoyancy. Tests: Task 2 test 4, Task 4 test 4.

## File Structure

| File | Job |
|---|---|
| `src/hydrosandbox/sim/engines.py` | The engine seam: `EngineStep`, `new_state`, `step`, `copy_state` on `ReferenceEngine` and `WarpEngine`. |
| `src/hydrosandbox/mesh/loft.py` | `Loft.centroid_m()`. |
| `src/hydrosandbox/sim/statics.py` (new) | The attitude rotation, the masses and volumes of a craft at joint angles, the weight and the buoyancy wrench. |
| `src/hydrosandbox/sim/trim.py` (new) | `Motion`, `STRAIGHT`, `rows`, `TrimProblem`, `Trim`, the two stages, the rank check. |
| `src/hydrosandbox/sim/linearize.py` (new) | `Jacobian`, `linearize`. |
| `src/hydrosandbox/sim/simulator.py` | `Simulator.trim_problem`, `Simulator.linearize` (thin calls). |
| `src/hydrosandbox/errors.py`, `src/hydrosandbox/__init__.py` | `IllPosedTrim`, `RankDeficient`, `TrimFailed`; the exports. |
| `tests/sim/test_engine_seam.py`, `test_statics.py`, `test_trim_problem.py`, `test_trim.py`, `test_linearize.py`, `tests/validation/test_trim_engines.py` | The tests. |
| `README.md`, the design section | The user text; the block "Results of 19.32". |

---

### Task 1: The engine seam

**Files:**
- Modify: `src/hydrosandbox/sim/engines.py`
- Test: `tests/sim/test_engine_seam.py` (new)

**Interfaces:**
- Produces: `EngineStep(NamedTuple)`: `part_wrench: NDArray[np.float64] | None` ((parts, 6), N and N m about the body origin; None on a fault), `health: tuple[str, ...]` (the lines of the step, with no step number).
- Produces, on `ReferenceEngine` and on `WarpEngine`: `new_state() -> Any` (a flow state at rest, no step done); `step(state: Any, nu: NDArray[np.float64], angles: Mapping[Signal, float]) -> EngineStep` (one march step; it writes `state`; on a fault the state keeps its values); `copy_state(state: Any) -> Any` (a state that later steps of `state` do not change, and the reverse). They wrap `FlowState.start`, `reference.step` with `StepInput(nu, angles, None)` and a copy of the `FlowState` (read `solver/reference/step.py`), and `DeviceEngine.new_state`, `.step`, `.copy_state` (read `solver/device/step.py`). No gust in a seam step.

- [ ] **Step 1: Write the failing tests**

1. `test_seam_steps_equal_the_prescribed_march` (each engine; the reference with a short march): 30 seam steps of the reference boat at 6 m/s and a rake angle of 0.01 rad give, at each step, the bytes of `part_wrench` of `Simulator.prescribed` for the same motion (the same engine).
2. `test_a_copy_goes_on_alone` (each engine): 10 steps; a copy; 5 steps of the copy at another `nu`; the first state then gives, on its step 11, the bytes of a second run of 11 steps with no copy.
3. `test_a_step_that_is_not_finite_gives_no_wrench` (each engine): `nu` with a `nan`: `part_wrench` is None, `health` has the fault line of the engine, and the next valid step of the state gives the bytes of a run without the bad step.

- [ ] **Step 2: Run them; they must fail** (the methods do not exist).
- [ ] **Step 3: Implement** the three methods and `EngineStep`.
- [ ] **Step 4: Run** `pixi run pytest tests/sim -q`, then `pixi run test`. Expected: pass.
- [ ] **Step 5: Commit** (typecheck and lint clean).

---

### Task 2: The weight and the buoyancy

**Files:**
- Modify: `src/hydrosandbox/mesh/loft.py` (`Loft.centroid_m`)
- Create: `src/hydrosandbox/sim/statics.py`
- Test: `tests/sim/test_statics.py` (new), `tests/mesh/` (the file that tests `Loft.volume_m3`: one test more)

**Interfaces:**
- Produces: `Loft.centroid_m() -> NDArray[np.float64]` ((3,), body axes at zero joint angles): the centroid of the volume by the divergence theorem with the triangles of `volume_m3`.
- Produces in `statics.py`: `G_MS2 = 9.80665`; `attitude(roll_rad: float, pitch_rad: float) -> NDArray[np.float64]` ((3, 3), body to NED, yaw 0, `fossen2011` §2.2.1); `PointLoad(NamedTuple)`: `name: str`, `value: float` (a mass in kg or a volume in m3), `at_m: NDArray[np.float64]` (body axes at the joint angles); `masses(vessel, angles: Mapping[Signal, float]) -> tuple[PointLoad, ...]` (the rigid body at its `cg_m`, then each `hs.PointMass` moved by `vessel.frames.motion(part.frame, angles)`); `volumes(vessel, mesh, angles) -> tuple[PointLoad, ...]` (each part that has a loft in `mesh.lofts`: `volume_m3()` and `centroid_m()` moved by the motion of the frame of the part); `weight_wrench(loads, roll_rad, pitch_rad) -> NDArray[np.float64]` ((6,): for each load the force `R^T (0, 0, m g)` at its place, `fossen2011` Eq. 4.3 and 4.5); `buoyancy_wrench(loads, roll_rad, pitch_rad, density_kgm3) -> NDArray[np.float64]` (the force `R^T (0, 0, -rho g V)`, Eq. 4.4 and 4.5).
- The rigid body and the point masses add (19.32, the writer's call). Each part with a loft is wet in full (19.32, a limit until stage 5).

- [ ] **Step 1: Write the failing tests**

1. `test_weight_and_buoyancy_against_fossen_4_6_by_hand`: one mass of 70 kg at (0.1, 0.02, -0.3) and one volume of 0.004 m3 at (-0.2, 0.0, 0.4), roll 0.05 rad, pitch -0.03 rad, density 1025: the sum of the two wrenches against `fossen2011` Eq. 4.6 written out in the test component by component: 1e-12 relative.
2. `test_the_centroid_of_a_box_and_of_a_moved_box`: a `Loft` of a box of 1 x 2 x 3 m with a corner at (5, 6, 7): volume 6, centroid (5.5, 7, 8.5), 1e-12; the centroid of a tetrahedron against the mean of its corners.
3. `test_a_point_mass_and_a_part_follow_their_frame`: the reference boat with a rake angle of 0.1 rad: the place of a load on the rake frame is `frames.motion(frame, angles)` of its place at zero angles; a load on `BODY` does not move.
4. `test_a_part_with_no_loft_has_no_buoyancy`: `volumes` lists only the parts of `mesh.lofts`; the names are those of the parts.

- [ ] **Step 2: Run them; they must fail.**
- [ ] **Step 3: Implement.** No loop over triangles in `centroid_m`.
- [ ] **Step 4: Run** `pixi run pytest tests/sim/test_statics.py tests/mesh -q`, then `pixi run test`.
- [ ] **Step 5: Commit** (typecheck and lint clean).

---

### Task 3: The trim problem and stage 1 (the straight wake)

**Files:**
- Create: `src/hydrosandbox/sim/trim.py`
- Modify: `src/hydrosandbox/errors.py` (`IllPosedTrim`, `RankDeficient`, `TrimFailed`, each an `HsError` with `data`), `src/hydrosandbox/__init__.py` (the exports `STRAIGHT`, `rows`, the three errors)
- Test: `tests/sim/test_trim_problem.py` (new)

**Interfaces:**
- Consumes: Task 2 (`masses`, `volumes`, `weight_wrench`, `buoyancy_wrench`); the engine method `captive(nu, angles) -> EngineRun` that exists.
- Produces: `Motion` (a frozen record with a `name`) and `STRAIGHT`; `rows`: a read-only namespace of six `Quantity` handles in this order: `force_x`, `force_y`, `force_z` (N), `moment_x`, `moment_y`, `moment_z` (N m) (a call of this plan: 19.32 names the rows "by handle" and gives no names).
- Produces: `TrimProblem(sim, motion: Motion, ties: Mapping[Control, Control] | None)`. For `STRAIGHT`: the solved rows are `rows.force_z` and `rows.moment_y`; the candidates are `flight.pitch`, `flight.surge`, then each servo command of the vessel that is not tied, in the order of `vessel.controls`. A tie `{a: b}` gives the command `a` the value of `b`.
- Produces: `TrimProblem.point(values: Mapping[Handle, float]) -> tuple[NDArray, dict[Signal, float]]`: `nu` (6,) and the servo angles of a full set of values. The level path: with `flight.speed` pinned to `U`: `u = U cos(pitch)`, `w = U sin(pitch)`; else with the surge `u`: `w = u tan(pitch)`. The angle of each servo is its command (19.32: a command is the angle of its servo at a steady state).
- Produces: `TrimProblem.residual(wrench_flow: NDArray, values) -> NDArray` ((6,): `tau_flow + tau_weight + tau_buoyancy` at the pitch of `values`, roll 0) and `TrimProblem.tolerance -> NDArray` ((6,)).
- Produces (not public): `straight_jacobian(problem, values, free) -> NDArray` ((6, n): central differences of captive solves with the steps of the Global Constraints) and `stage_1(problem, pins, guess) -> Stage1` (`values`, `jacobian`, `free`, `iterations`, `conditioning`, `weakest`). A module function, so that a test can replace `straight_jacobian`.
- The rules of pins (19.32): a pin fixes a candidate; `flight.speed` can be pinned in place of the surge; a pin on `flight.height` and a pin on a shaft command are taken and get the role "no effect"; the free unknowns are the candidates that are not pinned (the surge is not a candidate when `speed` is pinned); their count must be the count of solved rows, else `IllPosedTrim` names the free unknowns and the rows. A free surge needs a guess (a call of this plan); each other free unknown starts at its guess or at 0.
- The rank check is that of pycontrol `_require_rank` (singular values; rank tolerance 1e-9 times the largest; `RankDeficient` names the unknowns that no row sees and the rows that depend on the others), on the solved rows of the Jacobian with each row divided by its tolerance and each column times its step; at the guess and at the solution. `conditioning` is the smallest over the largest singular value; `weakest` is the free unknown with the largest part in the direction of the smallest.
- Stage 1: Newton on the two solved rows with captive solves, the Jacobian made again at each iteration, 8 iterations at most (a call of this plan), until each solved row is in its tolerance; else `TrimFailed` with the values, the rows and the history.

- [ ] **Step 1: Write the failing tests** (the reference boat at 6 m/s; the engine `"reference"` for the captive solves where the test needs no GPU)

1. `test_stage_1_rows_are_in_the_tolerance` (design test 2): pins `{flight.speed: 6.0}` and each servo command but the rake at 0 (read `hs.reference_boat()` for its servos), free: the pitch and the rake command: the solved rows of a captive solve at the result are in the tolerance; the values are within 0.01 deg of 1.158 deg and -0.579 deg (19.32, the straight-wake trim).
2. `test_the_level_path`: `point` gives `u = U cos`, `w = U sin` with a pinned speed, and `w = u tan(pitch)` with a pinned surge; the servo angles are the commands; a tied command has the value of its target.
3. `test_the_count_rule_and_the_rank_check` (design test 6): `flight.height` in the guess as a free unknown is refused; the two flap commands free with no tie, with the speed, the pitch and each other command pinned: `RankDeficient` names the two commands (they act the same on the two rows); one unknown too many: `IllPosedTrim` names the free unknowns and the two rows.
4. `test_each_wrong_key_is_named` (Review Focus 1): each case of the list gives an error whose text has the handle.
5. `test_a_speed_too_low_fails_with_its_data` (Review Focus 2): a pinned speed of 0.5 m/s: `TrimFailed`; `error.data` has the values, the rows and the history; the count of captive solves is at most `8 * (1 + 2 * 2)`.
6. `test_height_and_shaft_pins_have_no_effect`: the two pins change no value and get the role "no effect".

- [ ] **Step 2: Run them; they must fail.**
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** `pixi run pytest tests/sim/test_trim_problem.py -q`, then `pixi run test`.
- [ ] **Step 5: Commit** (typecheck and lint clean).

---

### Task 4: Stage 2 (the settled march), the fall back and the result

**Files:**
- Modify: `src/hydrosandbox/sim/trim.py` (`TrimProblem.solve`, `Trim`, `settle`), `src/hydrosandbox/sim/simulator.py` (`Simulator.trim_problem(self, *, motion: Motion, ties=None) -> TrimProblem`; the motion has no default: section 6, rule 6), `src/hydrosandbox/__init__.py` (`Trim`, `TrimProblem`)
- Test: `tests/sim/test_trim.py` (new)

**Interfaces:**
- Consumes: Task 1 (the seam), Task 3 (`stage_1`, `straight_jacobian`, `residual`, `tolerance`, `point`).
- Produces (not public): `settle(engine, state, nu, angles, problem, values) -> Settled` (`wrench`: the mean of the last 20 steps of the sum of the part wrenches; `steps`; `health`): it steps until the settled rule of the Global Constraints holds; the count of steps before the first check is `ceil((length + chord) / (U dt))` with `length` the range of x of the lattice of the craft at zero angles and `chord` the largest strip chord (read `solver/layout.py`), `U = |nu[0:3]|`; after `ceil(2 * wake_length_m / (U dt))` steps with no settled state: `TrimFailed` with the range of each solved row over the last 40 steps. A step with no wrench (a fault): `TrimFailed` with the health lines.
- Produces: `TrimProblem.solve(pins: Mapping[Handle, float], guess: Mapping[Handle, float] | None = None) -> Trim`: stage 1; one new state; `settle` at the point of stage 1; while a solved row is out of its tolerance: `x = x - J^-1 r` on the free unknowns with the Jacobian of stage 1 (not made again), then `settle` on the same state. The fall back and the 8 corrections as the Global Constraints say; the fall back Jacobian is by central differences of `settle` on copies of the running state.
- Produces: `Trim` (frozen): `trim[handle] -> float` and `trim.role(handle) -> Literal["pinned", "solved", "derived", "no effect"]` for each candidate, each tied command, `flight.speed`, `flight.surge`, `flight.heave`, `flight.height` and each shaft command that was pinned; `rows_left: NDArray` (6,); `thrust_needed_n` (minus the row `force_x`); `weight_n`, `weight_at_m`, `buoyancy_n`, `buoyancy_at_m`, `buoyancy_of: Mapping[str, float]` (N of each part with a loft); `conditioning`, `weakest`; `steps`, `corrections`, `fall_back: bool`; `straight_wake: Mapping[Handle, float]` (the values of stage 1); `health: tuple[str, ...]`; `made_by` (the form of `Result.made_by`, with the simulator identity); `nu` and `angles` of the trim; the settled flow state (not public, for `linearize` and for `sim.state(trim)` of the second design). `str(trim)`: one line for each unknown with its role, the six rows with their tolerances, the conditioning with the weakest unknown.
- The health lines (19.32): a command outside the `limits_rad` of its servo (the value and the limits; the solve does not clip); each of the rows `force_y`, `moment_x`, `moment_z` above its tolerance ("the craft or its commands are not symmetric; this motion cannot trim it"); a pin on the height ("no effect in unbounded water"); the lines of the engine.

- [ ] **Step 1: Write the failing tests** (GPU engine, marked as the GPU tests of `tests/sim` are)

1. `test_the_settled_trim_holds_in_a_new_march` (design test 3; the boat and the MiniPOC of `vessels/minipoc`): after `solve`, a NEW state marched by the seam at `trim.nu` and `trim.angles` until `settle` says settled has its two solved rows in the tolerance. The boat values are within 0.01 deg of 1.167 deg and -0.597 deg (19.32); `trim.thrust_needed_n` is within 0.5 N of 13.7 N.
2. `test_the_fall_back_gives_the_same_trim` (design test 5): with `straight_jacobian` replaced by one whose rake column is times 3, the trim has `fall_back` True and its values are within 1e-4 deg of the trim of test 1.
3. `test_the_health_lines` (design test 7): a servo with limits of plus and minus 0.005 rad gives the line with the value and the limits; one flap pinned at 0.02 rad and the other at 0 gives the three lines of the rows that are not solved.
4. `test_a_craft_with_no_free_command` (Review Focus 5): the pitch pinned at the value of test 1 and each command pinned at its value; free: the surge (guess 5.5) and the rake command: the trim finds 6.0 m/s within 0.01 m/s.
5. `test_a_trim_that_cannot_settle_fails_with_the_ranges` (Review Focus 2): `settle` with a tolerance made 1e-6 times smaller (a problem with `tolerance` replaced): `TrimFailed`, `data` has the range of each solved row, and the count of steps is at most the steps of 2 wake lengths.
6. `test_a_fault_in_the_march_fails_the_trim` (Review Focus 3): a seam whose step gives no wrench at its step 30 (a wrapper of the engine in the test): `TrimFailed` with the health line of the fault; no `Trim` is made.
7. `test_the_result_names_each_role_and_prints`: roles of the pinned, solved and derived handles (`flight.heave` and `flight.surge` are derived with a pinned speed); `str(trim)` has one line for each unknown and the six rows.

- [ ] **Step 2: Run them; they must fail.**
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** `pixi run pytest tests/sim -q`, then `pixi run test`. Report for the boat and the MiniPOC: the values, the steps, the corrections, the wall time of `solve`, the rows of test 1.
- [ ] **Step 5: Commit** (typecheck and lint clean).

---

### Task 5: `linearize`

**Files:**
- Create: `src/hydrosandbox/sim/linearize.py`
- Modify: `src/hydrosandbox/sim/simulator.py` (`Simulator.linearize(self, trim: Trim) -> Jacobian`), `src/hydrosandbox/__init__.py` (`Jacobian`)
- Test: `tests/sim/test_linearize.py` (new), `tests/validation/test_trim_engines.py` (new, the validation tier)

**Interfaces:**
- Consumes: Task 1 (the seam), Task 4 (`Trim`, `settle`), Task 2 (the statics).
- Produces: `Jacobian` (frozen): `rows` (the six handles of `hs.rows`), `columns: tuple[Handle, ...]` in this order: `flight.surge`, `sway`, `heave`, `roll_rate`, `pitch_rate`, `yaw_rate`, `flight.roll`, `flight.pitch`, then each servo command of the vessel in the order of `vessel.controls` (a tied command has its own column; a shaft command has no column in this stage); `matrix` (6, n) at the step `h`; `spread` (6, n): the matrix at `h` minus the matrix at `2 h`; `of(row, column) -> float`; `spread_of(row, column) -> float`; `health`; `steps`; `made_by`.
- A flow column (a body velocity, a rate, a command): central differences of the wrench of `settle` on two copies of the settled state of the trim, at plus and minus the step, with the other values at the trim; the attitude stays at the trim (the weight and the buoyancy do not change in a flow column). The roll and the pitch column: the derivative of `weight_wrench + buoyancy_wrench` in closed form (the derivative of `R^T`); their spread is 0.
- The health: each entry whose spread is above 0.1 % of the largest entry of its row (the row, the column, the two values); the lines of the engine.
- A trim of another simulator is refused (`made_by` against the identity of the simulator).

- [ ] **Step 1: Write the failing tests**

1. `test_the_weight_columns_in_closed_form`: the roll and pitch columns against central differences of `weight_wrench + buoyancy_wrench` with a step of 1e-6 rad: 1e-8 relative to the weight.
2. `test_each_spread_is_small` (design test 8; the boat and the MiniPOC, GPU): each entry has a spread at or below 0.1 % of the largest entry of its row, or it is in `health`; the test prints the largest spread ratio of each row and asserts that `health` is empty. An entry above the flag is not tuned: the strict form of the Global Constraints, reported.
3. `test_a_column_agrees_with_a_difference_by_hand`: the heave column of the boat against a central difference made in the test with the seam (two copies of the state, `settle`): 1e-9 relative.
4. `test_a_trim_of_another_simulator_is_refused` (Review Focus 4).
5. `test_a_fault_in_a_march_of_linearize` (Review Focus 3): the wrapper of Task 4 test 6: the error has the health line; no `Jacobian` is made.
6. Validation tier, `tests/validation/test_trim_engines.py` (the marks of the slow reference tests):
   - `test_the_gpu_trim_holds_on_the_reference` (design test 4): the boat; the trim of the GPU simulator; a march of the reference simulator's seam at `trim.nu` and `trim.angles` until `settle`: the two solved rows are in the tolerance (measured in the probe: 0.0004 N and 0.0001 N m for 0.007 N).
   - `test_the_heave_and_rake_columns_against_the_reference` (design test 9): the heave and the rake column of `linearize` on the GPU simulator against central differences on the reference seam with a step of 0.001 deg (heave: `U tan(0.001 deg)`), 150 steps of each copy after the settled state: each of the four entries of the rows `force_z` and `moment_y` within 0.1 % of the largest entry of its row (the probe: 0.012 %).

- [ ] **Step 2: Run them; they must fail.**
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** `pixi run pytest tests/sim -q`, the two validation tests with the marks of the tier (about 15 minutes; log in the scratch directory), then `pixi run test`. Report: the matrix and the spread of the boat and of the MiniPOC, the steps and the wall time of `linearize`, the values of the two validation tests.
- [ ] **Step 5: Commit** (typecheck and lint clean).

---

### Task 6: The records and the texts

**Files:**
- Modify: `README.md` (a section "Trim and linearize": the interface of 19.32 as built, the rows and the tolerance, the roles, the health lines, the limits of 19.32, the numbers "no source")
- Modify: `docs/superpowers/specs/2026-11-19-simulator-design.md` (a block "**Results of 19.32 (2026-11-27).**" at the end of section 19.32, before the heading `### 19.33`; no other edit of the design)
- Test: `tests/sim/test_trim.py` (one test of the README example, if the README has a code block that runs)

**Interfaces:**
- Consumes: Tasks 1 to 5 and their reports.

- [ ] **Step 1: The records** (design test 10; no band). With a script in the scratch directory, on the GPU engine, for the boat and the MiniPOC: the trim values; the thrust needed; the difference from the straight-wake trim; the pitch stiffness of the two wakes (the row `moment_y` over the pitch on the level path: the heave column times `U cos(pitch)` less the surge column times `U sin(pitch)`, plus the pitch column; and the same from `straight_jacobian`); the steps and the wall time of a trim and of a `linearize`; the step time is not measured here. Compare each with the table of 19.32 and report each value that differs by more than its last printed digit.
- [ ] **Step 2: The texts.** The README section. The block "Results of 19.32": a table of the tests 1 to 9 with the measured values and "holds" or "strict expected failure"; the records of Step 1 beside the values of the probe; the calls of this plan that 19.32 left open (the Global Constraints list); what the tasks found that 19.32 did not say. Each number has a source: a task report or the script of Step 1 (name it).
- [ ] **Step 3: Run** `pixi run test`, `pixi run test-oracle`, typecheck, lint. Report each summary line. Commit.

---

## After the last task

The whole-branch review, then `superpowers:finishing-a-development-branch`. The merge is the decision of Denis. The second design of stage 2c (the rigid body, `advance`, the actuators, the flight) comes after.
