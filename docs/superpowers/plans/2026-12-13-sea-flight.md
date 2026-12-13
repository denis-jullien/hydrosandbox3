# A Free Flight in a Sea (plan C of stage 6) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Status:** written 2026-12-13. APPROVED by Denis on 2026-12-13 ("ok do c as recommended"): each
decision of the last section as recommended, the build subagent-driven, this plan before the
architecture work. BUILT and MERGED to `main` on 2026-12-13 on his word ("merge"): the results are
in the sea design, section 15.

**Goal:** `sim.advance(state, command, sea=sea)` flies a craft in a sea on the two engines. The
loads of the host (the buoyancy, the strut drag at the waterline, the pods, the junctions, the
propellers) read the sea, in a flight and in a prescribed march. The checks F1, F2, S1 and S2 of
the spec run, and S1 gives the verdict of record of the real-time band D1.

**Architecture:** Each call of `advance` makes one sea step on the host (a frame from the pose of
the state, the fitted plane, the rows) before the engine starts. The engine gets the plane as its
pose and the sea step; the two engines take both already. The same plane cuts the buoyancy
volume and gives the strut waterline; the force of the buoyancy stays along gravity. The host
load functions get the sea step and add the water velocity of the sea at their points; the flight
and the march call the same functions. With no sea no value changes.

**Tech Stack:** Python 3.14, NumPy 2.5 (no SciPy), Warp 1.19 (only in `solver/device/`), pytest
through `pixi run`.

**Spec:** `docs/superpowers/specs/2026-12-11-sea-design.md` (sections 5.2, 5.3, 5.6, 6.3, 7, 8,
10; section 14 for the results of plan B and what it left for this plan). Decisions D1 (band),
D2 and the answers "real time with waves is the goal; gate case 450 components; one
`POINT_ABOVE_SEA` line" are those of Denis (2026-12-12, 2026-12-13). Studies for this plan, in
`~/claude-scratch/2026-12-13/sea-flight-plan/`: `recon-host.md`, `recon-device.md` (the code,
with file and line) and `spike-report.md` (a measured prototype; its code is
`spike/prototype.patch`, its scripts are `spike/m1_step_time.py`, `m2_frame.py`, `m2_extra.py`,
`m3_twin.py`, `m4_depth.py`). The prototype is a MODEL to read, not code to copy.

## What the spike measured (the numbers this plan stands on)

All on the basis `sim.advance`, MiniPOC at 6 m/s, lift "factors", `free_surface="wave"`, height
0.15 m, the body held, 1000 steps, 3 runs (`spike-report.md`, M1). A reading of a prototype, not
a record.

| Case | Median ms | Largest step ms | Largest lag ms | Steps that ran again |
|---|---|---|---|---|
| no sea | 3.03 to 3.04 | 3.09 to 3.45 | 0 | 0 |
| 450 components (the gate case) | 3.70 to 3.72 | 7.96 to 8.06 | 2.96 to 3.06 | 9 |
| 675 components (reported) | 3.92 to 3.94 | 9.25 to 9.44 | 10.8 to 11.4 | 18 |

- The gate case meets D1 (median under 4 ms, no step above 10 ms, lag at most 10 ms). The 675
  case does NOT meet the lag part of D1 (10.8 to 11.4 ms). It is reported, not gated.
- The plane fit is in series before the engine: 0.37 ms (450), 0.50 ms (675). The host loads in
  the sea add 0.4 to 0.5 ms of host work, all of it while the device runs: the step is not longer.
- A held flight and a march make the same frames and planes (bit equal), and the engine gives
  the same loads from the same flow state (bit equal). `sim.prescribed` starts from its own seed
  state, so its loads differ from a flight at the first steps (0.21 of the largest force at step
  0, 0.01 at step 49): a test must not compare the flow loads of the two.
- The twin of the two engines for the test boat with the controller, 400 steps in a regular sea:
  8.8e-7 against the band 1e-5. The sea moves the heave by 0.094 m/s.
- A reference trim of the boat is 139 s; a reference step is 0.52 s.

## Rulings of the plan (each with its reason and its cost if it is wrong)

- **C1. The plane of the host loads is the plane of the sea step.** The buoyancy clip
  (`StepTable.wet_lofts`) and the strut waterline (`strut_loads`) read `SeaStep.plane`, the same
  object that the engine gets. The buoyancy force stays along gravity (from the roll and pitch of
  the attitude, as today). Reason: spec 5.3 and 5.6 ("the volume below the wave plane (the same
  pose), along gravity"). With `free_surface="none"` no plane is used: the whole loft volume, as
  today. Cost if wrong: one argument at two calls.
- **C2. The flight and the march call the same host load functions with the same inputs.** The
  prescribed march (`Simulator._viscous_loads`) gives the sea step and its plane too. Then the
  text `SEA_HOST_LOADS` is false and is deleted. Reason: one pose and one sea must give one
  load. Cost: the runs of P2 and P3 of the sea record hold that text and their loads can move, so
  the two parts run again (18 s and about 700 s) in Task 6. Their bands are not changed.
- **C3. The propeller: the advance speed is `(1 - w) (v_body - v_water) . axis`** at the hub,
  with the wake fraction `w` of calm water. What the source gives (`spyrou2006` section 4, the
  text at equations (6) to (9), read in the corpus): in a wave the inflow velocity of the
  propeller holds the local velocity of the water particles; the corrected velocity replaces `U`
  in the thrust equation, whose coefficients hold `(1 - w_p)`; the wake fraction is "customarily
  taken at [its] still-water value". What the source does NOT give for this plan: the sign and
  the form here. They are the definition of a relative velocity (spec 5.2) with the particle
  velocity of spec 5.1. Equation (8) of the source has its own axes and a factor `(omega - k U)`
  that this plan does not use, and it takes the mean of the horizontal part over the propeller
  disc; this plan takes the velocity at the hub point, along the propeller axis. The test of
  Task 1 fixes the sign. The spec (5.2) says "no source for a propeller in a sea": Task 7 puts
  this text in the spec. Cost if wrong: the thrust ripple of a propeller in a sea.
- **C4. Pods, junctions, strut waterline: the onset is `onset_of_body(nu, point) +
  water_velocity(step, point)`.** Source: spec 5.2 (the definition of a relative velocity; the
  spec says no paper gives a pod in a sea). No new drag model.
- **C5. A flight has no start heading and no start height keyword in this plan.** A state starts
  at yaw 0 and at the place that `make_state` gives (the trim height with a free surface; the
  body origin at calm water with `"none"`). The user turns the sea (`from_deg`). Reason: a new
  keyword of `sim.state` is an interface choice for Denis (decision 2 below). Cost: a flight in a
  quartering sea needs a sea made for it; with `"none"` the tops of the struts of the test boat
  are 14 to 29 mm under calm water (spike M4).
- **C6. The lines of a sea in a flight.** `Outputs.health` of a step in a sea gets one line when
  fit points of a foil are above the local sea and below the plane (`POINT_ABOVE_SEA_STEP`, only
  with a free surface). It does NOT get the lines of `sea.describe()`: the user has them from the
  sea. A `State` keeps no memory of a sea. Cost: a caller that wants the lines of the sea in its
  log asks the sea for them.
- **C7. `out.sea` is a small record of one step** (`SeaStepRecord(height_m, plane_miss_m)`, two
  floats), made by the function that makes `Result.sea`, so that the two cannot differ. None
  with no sea and for a call that makes no step.
- **C8. The inertia of a step (K and Ma) stays the one measured in calm water at the start.**
  The flow state of a new state is the settled state of a calm trim. Stated in the docstring and
  in the guide. Cost: the first steps in a sea hold a start transient (not measured here).
- **C9. The sea graph of the Warp engine is captured at the build.** Each Warp build pays it
  (13 ms with the kernel cache, 0.5 s one time with an empty cache; spec section 14). Reason:
  real time is the goal, and no new public call is needed. Cost if wrong: 13 ms on each build.
- **C10. The verdict of D1 comes from S1: the MiniPOC HELD at its trim, through
  `sim.advance(..., sea=sea)`.** The MiniPOC has no controller before stage 7 (D5), so no real
  free flight of it exists. The record page of the step time said "check S2 of plan C": the
  spec table names the time S1 and the count of steps that run again S2; Task 6 puts the page
  right.
- **C11. F2 uses the same gains for the two engines: the prototype gains of the Warp linear
  model**, as the literals `PROTOTYPE` of `tests/sim/test_flight_control.py` (the reference
  linear model takes 2351 s). Band: `ENGINE_BAND = 1e-5`, the present twin band of the free
  flight. The reference side is a stored result (`tests/oracle.py`, `@stored`).
- **C12. No `blocks_made` in the engine seam.** S2 counts from the health lines.
- **C13. Not in this plan:** the text of `WAKE_ON_PLANE` ("calm-water plane", also given in a
  sea; a change of that constant can move stored keys: open point for Denis); a lever on the fit
  time for 675 components; a trim in a sea; a MiniPOC flight in a sea (stage 7).

## Global Constraints

- New code says **sea**, not "wave" or "waves", for the incident waves.
- Layers (`tests/test_import_boundary.py`): `solver` does not import `case`; only
  `solver/device/` imports `warp`. `sim` may import `sea` and `solver`.
- Axes: NED for the world, body FSD for the craft. `water_velocity(step, points_body)` is the
  velocity of the water over the ground, in body axes. An onset is minus the body velocity.
- **With no sea nothing changes.** `sea=None` runs the code path of today: each baseline key,
  each stored result and each digest stays. No constant of a guard test changes. The guards,
  after each change of `sim/` or `solver/`:
  `pixi run pytest tests/sim/test_advance.py tests/sim/test_engine_split.py
  tests/sim/test_free_surface_cases.py tests/sim/test_appendages.py tests/sim/test_propulsion.py
  tests/sim/test_sea_march.py -q` (104 tests, 35 s on a cold store, MEASURED with the prototype) and
  `pixi run pytest tests/baseline/test_typed_crafts.py -q -k warp_flight` (6 tests, 40 s). After
  a change of `solver/device/`: also
  `pixi run pytest tests/solver/device/test_image_twin.py -q -k none_graph` (3 s). If a guard
  fails: STOP and report to the controller.
- The engine seam passes `sea=` only when a sea is given (test spies define `start` with the old
  signature). No new field in `EngineStep` (ruling C12). `State` gets no new field (ruling C6).
- Each equation and each rule has its source in a comment (the cite key and the section). A rule
  with no source says "designer" and why. Do not add physics that the spec does not have.
- A refusal is `InvalidDefinition` made with `_checks.refused(owner, problem, site, **data)`.
  A fault of the code (not of the input) is `ValueError`.
- A band is written in the test before the run. A band that fails is reported to the
  controller; it is not changed and the code is not tuned to it.
- Tests: the focused tests of the task plus the guards. Do NOT run `pixi run test`,
  `pixi run test-all`, `pixi run test-reference` or the whole `tests/` folder: the controller
  runs each whole tier one time at the end. Never use `-p no:cacheprovider` (it turns the
  reference store off). Each edit of `src/hydrosandbox/` makes the stored reference results and
  the kept trims cold again (the code is in their keys): the guard set then computes 3 reference
  results (in its 35 s); a `reference_slow` test computes its whole march again.
- No new test above 10 s in the default tier. A longer one gets the mark `validation_slow` (and
  `reference_slow` when it marches the reference engine for minutes).
- GPU: one GPU job at a time; read `nvidia-smi` first and leave 1 GB. A heavy job runs under
  `systemd-run --user --scope -q -p MemoryMax=16G -p MemorySwapMax=0`.
- A test of this plan gives the names, the values and the assertions. The implementer adds the
  imports and the helpers of the test folder that the task names, and may wrap lines. No value
  and no assertion changes.
- Refactors delete the old surface and move the callers in the same commit. No shim.
- Commits: one line, facts and numbers, no co-author line. Stage by path. No amend, no push.
- Text and comments: ASD-STE100 Simplified Technical English where possible.
- Data of Puertos del Estado is never put in the repository. Never read `~/chGit/fcs-sandbox2`.

## Review Focus

1. **A state with a fault, or with a value that is not finite, and a sea.** Expected: no step, no
   sea step is made, `out.sea is None`, the health of today. Test in Task 2.
2. **An error on the host between the start and the end of the step, with a sea** (for example
   a host load that raises). Expected: the pending step of the engine is ended, the error goes
   up, the next call works. Test in Task 2.
3. **A sea on one call and not on the next, or two seas in turn.** Expected: each call uses the
   sea of the call; no error; no memory. Test in Task 2.
4. **A sea with more components than the Warp table holds (1024), given to `advance`.**
   Expected: the refusal of `prescribed` (count, limit, engine), before a step. Test in Task 2.
5. **A march in a sea that an earlier version kept in a store.** Expected: not read back after
   the host loads change (the code id is in the key; spike M5). No test: stated in Task 3.

## File Structure

| File | Task | Responsibility |
|---|---|---|
| `src/hydrosandbox/sim/appendages.py` | 1 | pods, junctions, strut waterline: `sea=` |
| `src/hydrosandbox/sim/propulsion.py` | 1 | propellers: `sea=` |
| `src/hydrosandbox/sim/trim.py` | 1 | `terms_of(..., sea=)` |
| `src/hydrosandbox/solver/sea_step.py` | 2 | `SeaFit` (the fit data of a simulator) |
| `src/hydrosandbox/sim/sea_report.py` (new) | 2, 3 | the sea record and the lines of the points above the sea, for the march and for a step |
| `src/hydrosandbox/sim/engines.py` | 2 | `start(..., sea=)` of the two engines |
| `src/hydrosandbox/sim/advance.py` | 2 | one sea step in `advance`, `Outputs.sea`, the line of a step |
| `src/hydrosandbox/sim/simulator.py` | 2, 3 | `Simulator.advance(sea=)`, the shared row check; the march host loads, `SEA_HOST_LOADS` deleted |
| `src/hydrosandbox/case/result.py` | 2 | `SeaStepRecord` |
| `src/hydrosandbox/solver/device/step.py` | 4 | the sea graph at the build |
| `tests/sim/test_sea_flight.py` (new) | 2 | the flight in a sea |
| `tests/validation/test_sea_flight_engines.py` (new) | 5 | F2 |
| `scripts/validate_sea.py`, `scripts/measure_sea_step.py` | 6 | F1 with S2; S1 |
| `docs/validation/sea.json`, `sea.md`, `sea_step_time.md` | 6 | the records |
| `docs/make-a-sea.md`, the two design files | 7 | the guide, the design text |

---

### Task 1: The host loads read a sea step

**Files:**
- Modify: `src/hydrosandbox/sim/appendages.py` (`appendage_loads`, `strut_loads`),
  `src/hydrosandbox/sim/propulsion.py` (`propeller_loads`), `src/hydrosandbox/sim/trim.py`
  (`terms_of`)
- Test: `tests/sim/test_appendages.py`, `tests/sim/test_propulsion.py`

**Interfaces:**
- Consumes: `SeaStep`, `water_velocity(step, points_body) -> (P, 3)` of
  `hydrosandbox.solver.sea_step`.
- Produces (keyword only, default None, last):
  - `appendage_loads(items, frames, nu, angles, solve, density_kgm3, poses=None, *, sea: SeaStep | None = None) -> AppendageLoads`
  - `strut_loads(items, frames, nu, angles, density_kgm3, pose, poses=None, *, sea: SeaStep | None = None) -> StrutLoads`
  - `propeller_loads(items, frames, nu, angles, speeds, density_kgm3, poses=None, *, sea: SeaStep | None = None)`
  - `terms_of(context, nu, angles, speeds, poses=None, *, pose=None, sea: SeaStep | None = None) -> Terms`
    (forwards `sea` to the three; `pose` stays the plane of the strut waterline, the caller
    chooses it).

- [ ] **Step 1: Write the failing tests.** In each of the two test files, with the craft and the
  items of the nearest present test of the file (one junction, one pod, one strut waterline in
  `test_appendages.py`; one propeller with an open-water record in `test_propulsion.py`):

```python
LONG = hs.Sea.regular(height_m=6.0, period_s=60.0, from_deg=0.0)   # wave length 5.6 km
FRAME = SeaFrame(np.array([0.0, 0.0, -0.2]),
                 body.rotation(body.quaternion(0.0, np.radians(3.0), np.radians(30.0))), 22.5)
FIT = (np.array([[0.0, 0.0, 0.5], [-2.0, 0.3, 0.6]]), np.array([0.5, 0.5]))
STEP = sea_steps(LONG, (FRAME,), *FIT, "plane")[0]
WATER = water_velocity(STEP, np.zeros((1, 3)))[0]   # about (0.18, -0.11, 0.23) m/s, body axes
NU = np.array([6.0, 0.2, 0.1, 0.0, 0.05, 0.1])


def relative(nu):
    out = nu.copy()
    out[:3] -= WATER
    return out


def test_the_long_sea_has_a_water_velocity_on_each_body_axis():
    assert np.all(np.abs(WATER) > 0.1)
```

  Then one test for each load (the junction wrench, the pod wrench, the strut waterline wrench,
  the propeller wrench; `load(nu, sea)` is the wrench that the function gives, the strut with
  the SAME calm `pose` in the three calls):

```python
    in_sea, calm, moved = load(NU, STEP), load(NU, None), load(relative(NU), None)
    scale = np.abs(calm).max()
    assert np.abs(in_sea - moved).max() <= 2e-3 * scale   # the sea is a relative velocity
    assert np.abs(in_sea - calm).max() >= 2e-2 * scale    # and the test sees the sea
```

  The band 2e-3 is an estimate (the water velocity changes by about 1e-4 of the speed over the
  craft in this sea), not a measured value. A wrong sign gives about 1e-1.

- [ ] **Step 2: Run them; expect FAIL** (`TypeError: ... unexpected keyword argument 'sea'`).
- [ ] **Step 3: Implement.** In each function: the points first, ONE `water_velocity` call for
  all the points of the function, then `onset = onset_of_body(nu, point) + water` (junction,
  pod, the section point of the strut at the waterline; ruling C4) and, in the propeller,
  `(1 - w) * ((v_body - water) @ axis)` (ruling C3, with the comment of the source and of the
  two differences). With `sea is None` the present statements run, with no added term (not
  `+ 0.0`: the bits of today stay).
- [ ] **Step 4: Run the tests of the two files and the guards; expect PASS.**
- [ ] **Step 5: Commit** (`host loads take a sea step: ...`).

### Task 2: One sea step in `advance`

**Files:**
- Create: `src/hydrosandbox/sim/sea_report.py`
- Modify: `src/hydrosandbox/solver/sea_step.py`, `src/hydrosandbox/sim/engines.py`,
  `src/hydrosandbox/sim/advance.py`, `src/hydrosandbox/sim/simulator.py`,
  `src/hydrosandbox/case/result.py`, `tests/sim/test_sea_march.py` (imports only)
- Test: `tests/sim/test_sea_flight.py` (new)

**Interfaces:**
- Consumes: Task 1 (`terms_of(..., sea=)`).
- Produces:
  - `solver/sea_step.py`: `@dataclass(frozen=True) class SeaFit: points: NDArray (P, 3);
    weights: NDArray (P,); foil: NDArray[np.bool_] (P,); surface: str` (the fit points of
    `fit_points(layout)`, the mask of `foil_fit_points`, `Solve.sea_surface`). The simulator
    makes it one time: `self._sea_fit`. The fields `self._fit_points` and `self._foil_fit` are
    deleted and `prescribed` reads `self._sea_fit`.
  - `ReferenceEngine.start(self, state, nu, angles, *, pose=None, sea: SeaStep | None = None)`
    and the same for `WarpEngine.start`. `step` of the two is NOT changed.
  - `case/result.py`: `@dataclass(frozen=True) class SeaStepRecord: height_m: float;
    plane_miss_m: float` (the values of `SeaRecord` for one step).
  - `Outputs.sea: SeaStepRecord | None` (None with no sea and for a call that makes no step).
  - `sim/sea_report.py` (new; `simulator.py` imports `advance.py`, so `advance.py` cannot
    import these from `simulator.py`). MOVED from `simulator.py`, with the callers and the test
    imports in the same commit: `sea_record`, `points_above_sea`, `foil_fit_points`, `_fit_of`,
    `POINT_ABOVE_SEA`. NEW there: `above_counts(seas, points_body, foil) -> list[int]` (the
    count of each step: the loop of `points_above_sea` of today, which now calls it) and
    `POINT_ABOVE_SEA_STEP = "{count} fit points are above the local sea height and below the
    plane of the free surface: the plane keeps them in the water (ventilation is not modelled,
    stage 8)"`. `POINT_ABOVE_SEA` keeps its text in this task and shares the tail.
    `simulator.py` and `advance.py` import from `sea_report`. Other users (read by grep): only
    `tests/sim/test_sea_march.py:25` (`foil_fit_points`) and two docstrings of
    `solver/reference/march.py:256, 269` that name `simulator.points_above_sea`; no script.
  - `Simulator._check_sea_rows(self, owner: str, sea: Sea, site) -> None`: the refusal that is
    inline in `prescribed` today, with the same text and data; `prescribed` and `advance` call it.
  - `Simulator.advance(self, state, command, *, outside=None, sea: Sea | None = None) -> Outputs`
    calls `advance(state, command, outside, self._step_lines, sea, self._sea_fit)`.
  - `sim/advance.py`: `advance(state, command, outside, lines, sea: Sea | None = None,
    fit: SeaFit | None = None) -> Outputs`.

**The rule of one step with a sea** (after the checks that give `_no_step`, before
`engine.start`; nothing is written to the state before):

```python
frame = SeaFrame(state._position.copy(), body.rotation(state._attitude), state._time_s)
step = sea_steps(sea, (frame,), fit.points, fit.weights, fit.surface)[0]
plane = step.plane if table.surface else None     # ruling C1
pending = engine.start(state._flow, state._nu, wired, pose=plane, sea=step)
...
loft_volumes, loft_places = table.wet_lofts(poses, plane)
terms = terms_of(state._context, state._nu, angles, act.speeds, poses, pose=plane, sea=step)
```

The frame is the pose at the START of the step and the time `n dt`, as `march_frames` gives it
for a march. The record `Outputs.sea` (from `sea_record((step,))`) and the count
`above_counts((step,), fit.points, fit.foil)[0]` are made in the host window between `start` and
`finish`. The line `POINT_ABOVE_SEA_STEP` goes in the health of the step with the prefix that the
other lines of a step have, only with `table.surface` and a count above 0. With `sea is None`
the statements of today run.

- [ ] **Step 1: Write the failing tests** in `tests/sim/test_sea_flight.py`. The crafts are
  those of `tests/sim/test_free_surface_cases.py`: `image` =
  `boat_craft(engine="reference", settings=coarse_boat_solve("image"))` with the trim at
  `HIGH_M = 0.35` (5 s), and `unbounded` = the same with `"none"`. Its spy `_Poses` is the model
  of the spy; here `start` also takes `sea=None` and `spy.calls` keeps `(pose, sea)`. The seas:
  `SEA` of `tests/sim/test_sea_march.py` and
  `SHORT = hs.Sea.regular(height_m=0.4, period_s=0.7, from_deg=135.0)` (a short, steep sea for
  the plumbing of the line only; no band is checked on its values). `K = 6` steps, the six
  velocities held at the trim. The step of the coarse solve is `dt_s` 0.015 s: read it from the
  solve, do not use `DT` of the march tests. In the case of the march the pose has the height of
  the state: 0.35 with `"image"`, and 0.0 with `"none"` (a state with `"none"` starts at the
  origin).

```python
@pytest.mark.parametrize("surface", ["none", "image"])
def test_a_flight_in_a_sea_makes_the_frames_and_planes_of_the_march(surface):
    # the held flight of K steps with the spy; `case` is the hs.Prescribed with the same
    # velocities, start height, pitch, sea, heading_deg=0.0
    want = sea_steps(SEA, march_frames(case, nu, DT)[:K], fit.points, fit.weights, "plane")
    for (pose, seen), step in zip(spy.calls, want, strict=True):
        assert np.array_equal(seen.frame.position_ned, step.frame.position_ned)
        assert np.array_equal(seen.frame.rotation, step.frame.rotation)
        assert seen.frame.time_s == step.frame.time_s
        assert seen.plane.z0_m == step.plane.z0_m
        assert np.array_equal(seen.plane.down, step.plane.down)
        assert pose is (seen.plane if surface != "none" else None)


def test_the_sea_record_of_a_step_is_the_record_of_the_march():
    record = sea_record(want)                       # `want` as above
    for k, out in enumerate(outs):
        assert out.sea == SeaStepRecord(float(record.height_m[k]), float(record.plane_miss_m[k]))
    assert sim.advance(calm_state, command).sea is None


def test_the_buoyancy_of_a_flight_gets_the_plane_of_the_step(monkeypatch):
    # a spy on `StepTable.wet_lofts`; one step of `image` in SEA, one of `unbounded` in SEA
    assert lofts.pose is engine.pose is engine.sea.plane          # image
    assert lofts.pose is None and engine.pose is None and engine.sea is not None   # unbounded


@pytest.mark.gpu
def test_the_terms_of_a_flight_get_the_plane_and_the_sea_of_the_step(monkeypatch):
    # the terms run only on a craft that has them: the propelled boat with tables and a free
    # surface on the Warp engine,
    # boat_craft(propelled_boat(), "warp", boat_solve("tripped", free_surface="image")),
    # trim with hs.flight.height pinned at 0.35; a spy on `advance.terms_of`; one step in SEA.
    # BUILT with the prototype (probe/real_steps.py): build and trim 1.4 s, the state has terms.
    assert terms.pose is engine.sea.plane and terms.sea is engine.sea


def test_a_step_names_the_fit_points_above_the_sea():
    # `image`, the sea SHORT; `counts` = above_counts of the sea steps of the spy.
    # MEASURED with the prototype through `sim.advance` (probe/real_steps.py): each of the six
    # steps is made, and the counts are [0, 1, 1, 1, 0, 2].
    assert max(counts) > 0 and min(counts) == 0
    assert all(out.stepped for out in outs)
    for out, count in zip(outs, counts, strict=True):
        lines = [line for line in out.health if ABOVE_WORD in line]
        assert len(lines) == (1 if count else 0)
        assert not lines or f" {count} fit points" in lines[0]
    # and `unbounded` in SHORT: no line with ABOVE_WORD in any step
```

  Refusals and the Review Focus (same file):

```python
def test_advance_refuses_what_is_not_a_sea():
    with pytest.raises(InvalidDefinition, match="sea is str, give Sea"):   # `_checks.check_type`
        sim.advance(state, command, sea="head sea")


def test_advance_refuses_a_sea_with_too_many_components(monkeypatch):
    monkeypatch.setattr(sim._engine, "SEA_ROW_LIMIT", 15)       # as test_sea_march.py:142
    with pytest.raises(InvalidDefinition, match="the sea has 16 components") as error:
        sim.advance(state, command, sea=SEA)
    assert state.steps == 0


def test_a_state_with_a_fault_makes_no_sea_step():                # Review Focus 1
    # a state with a fault (the way of the present fault test of test_advance.py)
    out = sim.advance(state, command, sea=SEA)
    assert out.stepped is False and out.sea is None and spy.calls == []


def test_an_error_of_the_host_in_a_sea_step_ends_the_pending_step(monkeypatch):   # Focus 2
    monkeypatch.setattr(advance_module, "sea_record", raising)   # raises RuntimeError("probe")
    with pytest.raises(RuntimeError, match="probe"):
        sim.advance(state, command, sea=SEA)
    monkeypatch.undo()
    assert sim.advance(state, command, sea=SEA).stepped


def test_each_call_uses_the_sea_of_the_call():                    # Review Focus 3
    a = sim.advance(state, command, sea=SEA)
    b = sim.advance(state, command)
    c = sim.advance(state, command, sea=STEEP)
    assert a.sea is not None and b.sea is None and c.sea is not None
    assert [spy.calls[i][1] is None for i in range(3)] == [False, True, False]
```

  One test on the Warp engine (`@pytest.mark.gpu`; the boat and its trim as the fixture `boat`
  of `tests/sim/conftest.py`; the model is part (b) of `spike/m2_frame.py`):

```python
def test_the_warp_engine_in_a_flight_is_the_engine_of_the_march():
    # 20 held steps of `sim.advance(state, command, sea=SEA)` against the march of the device
    # engine from a copy of the same flow state, with the frames and planes of the flight
    assert np.array_equal(flight_part_wrenches, march_part_wrenches)
```

- [ ] **Step 2: Run them; expect FAIL** (`TypeError` on `sea=`, `ImportError` of
  `SeaStepRecord`, `SeaFit`, `above_counts`).
- [ ] **Step 3: Implement** the interfaces above. `Simulator.advance`: `check_type("advance",
  "sea", sea, Sea, site)` when a sea is given, then `self._check_sea_rows("advance", sea, site)`.
  The docstring of `Simulator.advance` gets the rule of a step with a sea, rulings C1, C5, C6
  and C8 in plain words, and the limit "a trim takes no sea".
- [ ] **Step 4: Run `tests/sim/test_sea_flight.py`, `tests/sim/test_sea_march.py` and the guards;
  expect PASS.** Lint and typecheck on the changed files.
- [ ] **Step 5: Commit** (`sim.advance takes a sea: ...`).

### Task 3: The march uses the same host loads; one line for the points above the sea

**Files:**
- Modify: `src/hydrosandbox/sim/simulator.py` (`_viscous_loads`, `prescribed`,
  `points_above_sea`, `POINT_ABOVE_SEA`, `SEA_HOST_LOADS` deleted)
- Modify (the deleted text): `tests/sim/test_sea_march.py`, `tests/sea/test_guide_sea.py`,
  `tests/validation/test_sea_bands.py`, `tests/validation/test_sea_record.py`,
  `docs/make-a-sea.md` (only the sentences that name the calm host loads and the line; the rest
  of the guide is Task 7)

**Interfaces:**
- Consumes: Task 1 (`sea=` of `appendage_loads`, `strut_loads`), Task 2 (`above_counts`).
- Produces:
  - `Simulator._viscous_loads` gets the sea steps of the march. At step k with a sea:
    `appendage_loads(..., sea=seas[k])` and `strut_loads(..., pose=seas[k].plane, ...,
    sea=seas[k])` (ruling C2). With no sea: the calls of today.
  - `POINT_ABOVE_SEA = "steps {first} to {last} ({runs} runs of steps): up to {count} fit
    points are above the local sea height and below the plane of the free surface: the plane
    keeps them in the water (ventilation is not modelled, stage 8)"`. `points_above_sea` gives
    ONE line for a march (or none): `first` = the first step of the first run, `last` = the last
    step of the last run, `runs` = the count of runs, `count` = the largest count of one step
    (decision of Denis, 2026-12-12).
  - `SEA_HOST_LOADS` does not exist. No line takes its place.

- [ ] **Step 1: Write the failing tests** in `tests/sim/test_sea_march.py`:

```python
def test_a_march_gives_one_line_for_the_points_above_the_sea():
    # the march of the present tests at :254-297 that gives several runs
    lines = [line for line in result.health if ABOVE_WORD in line]
    counts = above_counts(seas, fit.points, fit.foil)
    runs = step_runs([count > 0 for count in counts])
    assert len(runs) > 1 and len(lines) == 1
    assert lines[0] == POINT_ABOVE_SEA.format(
        first=runs[0][0], last=runs[-1][1], runs=len(runs), count=max(counts))


def test_the_pods_of_a_march_in_a_sea_are_the_pods_of_a_flight():
    # a craft with section tables and a pod, the reference engine, coarse:
    # boat_craft(pod_on_joint(), "reference", dataclasses.replace(coarse_boat_solve("image"),
    #     tables=hs.read_section_tables(TABLES / "boat"), transition="tripped")), trim at 0.35
    # (BUILT with the prototype, probe/real_steps.py: 4.4 s; the pod force in SEA differs from
    # calm water by 1.7e-3 N in x and 3.5e-2 N in z at the first step).
    # A held flight of K = 4 steps and the march with the same velocities, pose and sea (the
    # pod drag does not read the flow state)
    for k, out in enumerate(outs):
        assert np.allclose(out.loads.of(pod).wrench_body,
                           result.loads.of(pod).wrench_body[k], rtol=0.0, atol=1e-12)
    assert np.abs(result.loads.of(pod).wrench_body[0]
                  - calm_result.loads.of(pod).wrench_body[0]).max() > 1e-6
```

  Change the tests that count the lines of `POINT_ABOVE_SEA` (`:254-297`) to the one line. Delete
  each assertion on `SEA_HOST_LOADS` (`test_sea_march.py`, `test_guide_sea.py:46`,
  `test_sea_bands.py:140`, `test_sea_record.py:143-153`) and its import.
- [ ] **Step 2: Run; expect FAIL** (`KeyError` or `IndexError` of the new format, the pod values
  differ).
- [ ] **Step 3: Implement.** A kept march of an earlier version is not read back: the code id is
  in the key of a kept case (spike M5); say this in the commit line.
- [ ] **Step 4: Run `tests/sim/test_sea_march.py`, `tests/sim/test_sea_flight.py`,
  `tests/sea/test_guide_sea.py`, `tests/validation/test_sea_record.py` and the guards; expect
  PASS.** (`test_sea_bands.py` is `validation_slow`: run only its file, with
  `-m validation_slow`, 30 s.)
- [ ] **Step 5: Commit** (`march in a sea: host loads read the sea, ...`).

### Task 4: The sea graph at the build

**Files:**
- Modify: `src/hydrosandbox/solver/device/step.py` (`DeviceEngine.__init__`, `_run_graph`)
- Test: `tests/solver/device/test_sea_twin.py`

**Interfaces:**
- Produces: with `graph=True` the engine captures the graph of a step with a sea in `__init__`,
  after the graph of a step with no sea (`with wp.ScopedCapture(device=device) as capture:
  self._launch(sea=True)`). `_run_graph(sea=True)` makes no capture. With `graph=False`
  nothing changes.

- [ ] **Step 1: Write the failing test:**

```python
def test_the_sea_graph_is_made_at_the_build(monkeypatch):
    engine = ...                      # a new DeviceEngine as the nearest test of the file
    assert engine._sea_graph is not None
    monkeypatch.setattr(wp, "ScopedCapture", forbidden)   # raises AssertionError("capture")
    engine.step(state, nu, angles, sea=sea_step)          # the first step with a sea
```

- [ ] **Step 2: Run; expect FAIL** (`_sea_graph` is None).
- [ ] **Step 3: Implement.** Delete the capture branch of `_run_graph` and put its docstring right.
  Read before the plan: no test asserts that the sea graph is made late; the guard
  `test_none_graph_unchanged` counts the launches of an engine made with `graph=False`, so a
  capture at the build is not in its counts. If a guard fails all the same: STOP and report.
- [ ] **Step 4: Run `tests/solver/device/test_sea_twin.py` and the three guards (with
  `none_graph`); expect PASS.** Then measure one time, with the kernel cache, the build of the
  MiniPOC engine before and after the change (5 builds each, the median) and give the two
  numbers in the report. Expected by the spec: about 13 ms more.
- [ ] **Step 5: Commit** (`sea graph captured at the build: ...`).

### Task 5: F2, the twin of the two engines in a flight in a sea

**Files:**
- Create: `tests/validation/test_sea_flight_engines.py`

**Interfaces:**
- Consumes: Task 2. Helpers: `tests/flight_craft.py` (`controller_gains`,
  `pitch_and_roll_loops`, `pitch_step`), `tests/trim_craft.py` (`boat_craft`, `solve`),
  `tests/oracle.py` (`@stored`). The model of the run is `spike/m3_twin.py`.

- [ ] **Step 1: Write the test** (marks `validation_slow`, `reference_slow`, `gpu`):

```python
SEA = hs.Sea.regular(height_m=0.1, period_s=2.5, from_deg=0.0)
STEPS = 400                    # 2 s at dt 5 ms (spec section 8, F2)
ENGINE_BAND = 1e-5             # the present twin band of the free flight
SEA_MOVES = 0.05               # m/s of heave; measured in the spike: 0.094


def test_f2_the_two_engines_fly_the_same_in_a_sea():
    # each engine: its own trim; the SAME gains for the two (ruling C11): the literals
    # `PROTOTYPE` of tests/sim/test_flight_control.py (pitch 0.3889, 0.1089, +1; roll 0.9363,
    # 0.2185, -1), so that the key of the stored reference flight does not hold a GPU value.
    # (The spike used the Warp gains 0.38889, 0.10889, 0.93623, 0.21845: 0.01 % away.)
    # the controller `pitch_and_roll_loops` with `pitch_step(trim)`; the stand-in thrust
    # `sim.thrust_of(trim)` as `outside`; 400 steps of sim.advance(..., sea=SEA).
    # `warp`, `reference`, `warp_calm`: the six body velocities of each step, (400, 6).
    # The reference flight is a stored result (@stored).
    assert np.abs(warp - reference).max() <= ENGINE_BAND
    assert np.abs(warp[:, 2] - warp_calm[:, 2]).max() >= SEA_MOVES
    assert health_of_each_flight == []       # no new line and no fault in a flight
```

- [ ] **Step 2: Run it one time** (about 6 minutes: the reference trim 139 s and 400 reference
  steps at 0.52 s): `pixi run pytest tests/validation/test_sea_flight_engines.py -q -m
  "validation_slow and reference_slow"`. Expect PASS (spike: 8.8e-7). Give the measured
  difference and the time in the report. If it fails: report, change nothing.
- [ ] **Step 3: Add the test to the ranks of `tests/conftest.py`** (the list near line 112 that
  orders the `reference_slow` tests), with its measured time.
- [ ] **Step 4: Commit** (`F2: twin of the two engines in a flight in a sea, ...`).

### Task 6: The records: F1 with S2, S1, and P2 and P3 again

**Files:**
- Modify: `scripts/validate_sea.py` (part `f1`), `scripts/measure_sea_step.py` (the basis
  `sim.advance`), `tests/validation/test_sea_record.py`
- Write by the scripts: `docs/validation/sea.json`, `docs/validation/sea.md`,
  `docs/validation/sea_step_time.md`

**Interfaces:**
- Consumes: Tasks 1 to 4.
- Produces:
  - `validate_sea.py`: `PARTS = ("p2", "p3", "f1")`; `f1_minipoc() -> dict`. The MiniPOC of
    `scripts/validate_free_surface.py` (`_minipoc` with `"wave"` and lift `"factors"`,
    `_minipoc_trim`, `_trim_motion`, `MINIPOC_HEIGHT_M` = 0.15 m, 6 m/s), its calm trim, then
    four marches: `hs.Prescribed(_trim_motion(trim), dict(trim.angles), duration_s=20.0,
    sea=F1_SEA, heading_deg=h, pose={height: 0.15, pitch: trim pitch, roll: 0.0})` for `h` in
    `F1_HEADINGS = (0.0, 45.0, 90.0, 180.0)`, with
    `F1_SEA = hs.Sea.of(hs.WindSea(0.2, 2.5, from_deg=0.0), seed=1)`.
  - For each heading the record holds: `steps`, `fault` (the march ended before its last step),
    `health` (the new lines, `_new_lines`), `ran_again` (lines, steps; `_preconditioner`),
    `wake_on_plane` (lines, steps, the largest count), `above_sea` (runs, the largest count),
    `residual_lines` (count), `mean` and `rms` (6 each) of `total_wrench_body` for `time_s >=
    F1_FROM_S = 2.0` (the first 2 s hold the start state of the march: designer, stated on the
    page), `plane_miss_m` (the largest), `step_time_s`.
  - The page: a section "F1 and S2" with one row for each heading. F1 passes when no march has
    a fault. S2 is the columns `ran_again` and `wake_on_plane`: reported, no band. The page says
    that the total of a prescribed march is the flow loads and the host drag terms only: it has
    no weight, no buoyancy and no thrust, so it is not a balance.
  - `measure_sea_step.py`: a second set of cases on the basis `sim.advance`: the state of the
    trim with the six velocities held, 100 warm steps, 1000 steps timed around
    `sim.advance(state, command, sea=sea)`, 3 runs; cases `no sea`, `225` (the wind sea alone),
    `450` (the gate case), `675`; for each: median, 99th percentile, largest step, largest lag
    (the running sum of step time minus 5 ms, never below 0), steps that ran again, residual
    lines, faults. The record gets the key `advance`; the page gets the table "The basis
    `sim.advance` (S1, the verdict of record of D1)" and the verdict: the gate case 450 against
    "median under 4 ms, no step above 10 ms, lag at most 10 ms". The sentence "The verdict of
    record is the check S2 of plan C" goes (ruling C10). The table of `engine.step` stays and
    is measured again by the same run. No test pins `sea_step_time.md` (read).

- [ ] **Step 1: Write the failing tests** in `tests/validation/test_sea_record.py`:

```python
def test_f1_the_minipoc_marches_in_a_sea_at_four_headings():
    runs = _record()["f1"]["runs"]
    assert [run["heading_deg"] for run in runs] == [0.0, 45.0, 90.0, 180.0]
    for run in runs:
        assert run["steps"] == 4001 and run["fault"] is False
        assert len(run["mean"]) == len(run["rms"]) == 6
        assert run["ran_again"]["steps"] >= 0 and run["wake_on_plane"]["steps"] >= 0
```

- [ ] **Step 2: Run; expect FAIL** (`KeyError: 'f1'`).
- [ ] **Step 3: Implement the part `f1` and the page section; implement the basis
  `sim.advance` of `measure_sea_step.py`.**
- [ ] **Step 4: Run the records, one job at a time, nothing else on the GPU:**
  `systemd-run --user --scope -q -p MemoryMax=16G -p MemorySwapMax=0 pixi run python
  scripts/validate_sea.py` (P2 18 s, P3 about 700 s, F1 about 2 minutes), then
  `systemd-run ... pixi run python scripts/measure_sea_step.py`. Read each verdict. A band of
  P2 or P3 that fails, or a verdict of S1 that is not the one of the spike: report it as it is;
  change no band and no code.
- [ ] **Step 5: Run `tests/validation/test_sea_record.py`; expect PASS.** Lint on the scripts.
- [ ] **Step 6: Commit the scripts, the test, the records and the pages** (the numbers of S1 and
  the P2 verdict in the line).

### Task 7: The guide and the design text

**Files:**
- Modify: `docs/make-a-sea.md`, `tests/sea/test_guide_sea.py`,
  `docs/superpowers/specs/2026-12-11-sea-design.md`,
  `docs/superpowers/specs/2026-11-19-simulator-design.md`,
  `docs/superpowers/specs/2026-12-12-preconditioner-on-device-design.md` (section 8.8, point 4)

- [ ] **Step 1: The guide.** Section 8 gets a block "A flight in a sea" (`out =
  sim.advance(state, command, sea=sea)`, `out.sea.height_m`, `out.sea.plane_miss_m`; it runs on
  the reference boat of the guide with no GPU, in the scope of the blocks before it). Put right
  each sentence that `recon-device.md` section 6 lists (the march only, "takes no sea", the calm
  host loads, the pause of the first step with a sea, the checks P1 to P3 only). Section 9
  gets the limits of rulings C5, C6, C8 and the lag of the 675 case as Task 6 measured it. The
  word list of `tests/sea/test_guide_sea.py:70-95` follows the page.
- [ ] **Step 2: The sea design.** Section 5.2: the propeller rule and its source (ruling C3).
  A new section 15 "Results of plan C": the checks F1, F2, S1, S2 with their numbers and
  commits, the rulings C1 to C13 and those of the build, what was not done, the open points for
  Denis. Section 14: a pointer at each item that plan C closed.
- [ ] **Step 3: The main design** (spec section 10): section 9.5, the bullet "Waves (stage 6)"
  (the sources and limits of sea design 5.3; "kept for pods" goes, decision D3); the sketch of
  section 6 (`hs.Sea.of(hs.WindSea(...), seed=...)`, `sim.advance(state, command, sea=sea)`);
  section 14, row 6 (the exit check of D2); section 19.28, item 7 (the sea is a table of rows,
  not one gust component); a new block 19.44 "A free flight in a sea: built" (a short record
  that points at sea design section 15).
- [ ] **Step 4: The preconditioner design**, section 8.8 point 4: the verdict of D1 as S1 gave it.
- [ ] **Step 5: Run `tests/sea/test_guide_sea.py`; expect PASS.**
- [ ] **Step 6: Commit** (one line for the guide, one for the design text).

### After the tasks (the controller)

The whole-branch review, one fix wave, then one time on the final tree: `pixi run test-all`,
`pixi run test-reference`, lint and typecheck. Nothing merges to `main` without the word of
Denis.

## Self-review of the plan

- **Spec coverage.** 6.3 `advance(sea=)` and `out.sea`: Task 2. 5.2 host loads: Tasks 1 and 3.
  5.6 buoyancy below the wave plane: Task 2 (C1). Section 8: F1 and S2 in Task 6, F2 in Task 5,
  S1 in Task 6. Section 10: Task 7. Section 14 items for this plan: the sea graph (Task 4), the
  text `SEA_HOST_LOADS` (Task 3), the one line (Task 3), the guide sections 8 and 9 (Task 7).
- **Gaps that stay, each stated:** no start heading or height of a flight (C5); the buoyancy
  plane has a wiring test and no value test; the strut waterline in a sea has a function test (Task 1) and no test through a
  flight; F2 does not exercise the host loads (the test boat has none), so the host loads in a
  flight in a sea are seen only by S1 and by the pod test of Task 3; the bands 2e-3 and 2e-2 of
  Task 1 are estimates; the first steps of a flight in a sea hold a start transient (C8).
- **Types.** `SeaFit` (Task 2) is read in Tasks 2 and 3; `above_counts` (Task 2) in Tasks 2
  and 3; `SeaStepRecord` only in Task 2; `sea=` of the host loads (Task 1) in Tasks 2 and 3.

## Decisions that wait for Denis

1. **The verdict of the real-time band (D1) comes from the MiniPOC held at its trim, not from a
   real free flight** (ruling C10), and its check is named **S1**, not S2. You approved "the
   verdict from check S2 of plan C": that was my naming fault (the spec names the step time S1
   and the count of steps that run again S2). The spike reads: the gate case of 450 components passes
   (median 3.70 to 3.72 ms, largest step 8.1 ms, lag 3.1 ms). The 675 case does not pass the lag
   part (10.8 to 11.4 ms against 10 ms). It is "reported, not gated" by your answer 2a. A lever
   exists (the plane fit is 0.50 ms in series) and is not in this plan.
2. **A flight has no start heading and no start height keyword** (ruling C5): the user turns the
   sea. The other choice: a keyword on `sim.state` now. Recommended: no keyword now; stage 7
   (the ROS node) needs a start pose and decides the interface.
3. **The prescribed march reads the sea in its host loads too** (ruling C2), so P2 and P3 run
   again and their numbers can move. Recommended: yes.
4. **F2 goes in `test-reference`** (about 6 minutes the first time, then the reference side is
   read from the store until `src` changes).
   *Note of the fix wave (2026-12-13): the words "the first time" are wrong for that tier:
   `test-reference` runs with `--oracle live`, so F2 costs about 358 s in each run. See the sea
   design, section 15 (R54, open point 11).*
5. **The sea graph is captured at each Warp build** (13 ms; 0.5 s one time with an empty kernel
   cache) (ruling C9). The other choice: a public call to prepare a sea.
6. **The execution method.** Recommended: subagent-driven (seven tasks, each with a review; a
   fault in the host loads changes every result in a sea).
7. **This plan or the architecture work first.** Tasks 1 to 3 add one more `sea=` keyword along
   the engine seam, the host loads and `advance`: the same places that the architecture review
   of 2026-12-13 examines (`~/claude-scratch/2026-12-13/architecture-review/`). Recommended:
   this plan first, as written. Its cost: two wrapper methods get a keyword (6 lines in the
   prototype) that candidate 1 of the review (one value for the inputs of a step) removes
   later. The cost of the other order: a change of the engine seam, of seven call sites and of
   six test fakes on the hot path before the real-time verdict exists. Then candidates 1 and 3
   (a health line as data) before the ROS node of stage 7.
