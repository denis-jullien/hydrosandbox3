# The water of a step at the engine seam: implementation plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development to
> implement this plan task by task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Status.** APPROVED by Denis 2026-12-13 ("ok") and BUILT the same day on the branch
`engine-seam` (2207854, 5284168, 73aac54), MERGED to `main` on his word ("merge",
fast-forward to cd44d9b). Results, rulings and three corrections:
the block "Built" of design 19.45. One sentence of this plan is false (Task 2, step 4): the
branch in `fp32_test` calls the seam, not the solver; the build removed it (ruling F5).

**Goal:** A flow step gets its water as one required value (`Water`) at the engine seam of
`sim/engines.py`, and the seam has a written type (`Engine`), with no change of a result.

**Architecture:** A new module `sim/water.py` holds the three cases of the water of a step
(`Calm`, `GustStep`, and the `SeaStep` of today) and the one function that gives a solver its
arguments. The two wrappers (`ReferenceEngine`, `WarpEngine`) take the value in `start` and
`step`; `captive` and `prescribed` keep their arguments, each required. The two solvers below do
not change.

**Tech stack:** Python 3.14, NumPy, Warp (GPU engine), pytest, basedpyright, ruff, pixi.

**Spec:** section 19.45 of `docs/superpowers/specs/2026-11-19-simulator-design.md` (the 18
decisions of Denis, form 1 of the value, the gate). The depth decision:
`docs/adr/0001-the-water-of-a-step-stops-at-the-engine-wrappers.md`. Terms: `GLOSSARY.md`.

## For the review of Denis: the exact words of the gate

The design said "no asserted value and no band of a twin test is edited; a call gets the water
argument". The facts make this more exact (design 19.45, gate item 4):

- A call of the seam changes form: the water for `start` and `step`; `pose`, `poses`, `seas` for
  `captive` and `prescribed`.
- An assertion on **what the seam was given** changes form. Example:
  `tests/sim/test_sea_flight.py:392-393` asserts `pose is None` on each call that a spy kept as
  `(pose, sea)`; the spy will keep the water, and the test will assert that each is a sea step.
- No asserted **result** and no band changes.

Two rulings of the plan on the form (cost if wrong: one edit of a signature and its calls):

- **L1.** `captive(nu, angles, *, pose)` and `prescribed(nu, angles, gust, shift, *, poses,
  seas)`: the required arguments are keyword-only. The design wrote them in a row. With keywords
  a call reads `captive(nu, angles, pose=None)`, and the calls that give `pose=`, `poses=`,
  `seas=` today do not change.
- **L2.** `tests/sim/test_sea_flight.py:394` reads the device engine inside the wrapper
  (`engine._engine`). With the `Protocol` on the context this is a type error. It gets
  `cast(WarpEngine, engine)._engine`. The private reach stays (candidate 2).

## Global constraints

- Body FSD axes. No new physics: this plan changes no equation.
- The two solvers do not change: no edit under `src/hydrosandbox/solver/`.
- No shim: the old signatures are deleted in the same commit as the new ones (Task 2).
- `Simulator._engine` keeps its type `ReferenceEngine | WarpEngine` (the 26 files that reach the
  engine through private fields get no new error; candidate 2).
- No asserted result and no band of a test is edited. A test that fails on a result is reported,
  not changed.
- Commands: `pixi run python`, `pixi run pytest`. zsh: quote globs, use `command grep`. No
  scipy. No `sudo`, `pkill`, `killall`. No `-p no:cacheprovider`. Never run `trail` or `zed`.
- Commits: one line, facts and numbers, no co-author line. Stage by path (never `-a`, `-A`). No
  stash, amend, push, rebase. Never commit `.trail/` or `.superpowers/`.
- Tests: focused tests in each task. The whole tiers run one time, at the end, by the
  controller. No new test above about 10 s in the default tier: report its time, do not hide it.
- One GPU, shared: read `nvidia-smi --query-gpu=memory.free --format=csv,noheader`, leave 1 GB.
  A heavy job runs under `systemd-run --user --scope -q -p MemoryMax=16G -p MemorySwapMax=0`, one
  at a time.
- Large or lasting files go in `~/claude-scratch/2026-12-13/engine-seam-sdd/`, not `/tmp`.
- Text and comments: at least 80 % Simplified Technical English. Lines of 100 characters.
- A subagent does not start a subagent.

## Review focus

Each line has its test in the task that owns the code.

1. **A caller with the old form in a place that the focused tests do not run** (a script, a test
   of the slow tiers, a call on a receiver of type `Any`). Expected: none is left. Task 2, step 7
   (the hand list and the listing script).
2. **A value that is not a water** (`engine.step(state, nu, angles, pose)` with a bare pose, or
   `None`): `TypeError` that names `Calm`, and the engine is not left pending. Tasks 1 and 2.
3. **`Calm(None)` with a free surface**: the `ValueError` of the solver ("needs the pose of the
   step") comes through the wrapper (decision 3: this rule stays in the engine). Task 2.
4. **A `GustStep` with a `shift_m` that is not (3,)**: `ValueError` when it is made. Task 1.
5. **A sea step with `free_surface="none"`**: the wrapper gives the plane of the sea step as the
   pose; the step is bit-equal to the march with no pose, on each engine. Task 2.

---

### Task 1: The water of a step

**Files:**
- Create: `src/hydrosandbox/sim/water.py`
- Test: `tests/sim/test_water.py`

**Interfaces:**
- Consumes: `hydrosandbox.case.cases.SineGust`, `hydrosandbox.solver.surface.Pose`,
  `hydrosandbox.solver.sea_step.SeaStep`.
- Produces:

```python
@dataclass(frozen=True, eq=False)
class Calm:
    """Calm water. `plane`: the pose of the calm plane, or None for no plane."""
    plane: Pose | None

@dataclass(frozen=True, eq=False)
class GustStep:
    """A gust at one step. `shift_m` (3,): the body origin in the water axes at the step."""
    gust: SineGust
    shift_m: NDArray[np.float64]
    plane: Pose | None

type Water = Calm | GustStep | SeaStep

def solver_arguments(water: Water) -> tuple[
    SineGust | None, NDArray[np.float64] | None, Pose | None, SeaStep | None]:
    """`(gust, shift_m, pose, sea)` for a solver step."""
```

- [ ] **Step 1: Write the failing tests** in `tests/sim/test_water.py`:

```python
def test_calm_water_gives_its_plane_and_nothing_else():
    assert solver_arguments(Calm(None)) == (None, None, None, None)
    gust, shift, pose, sea = solver_arguments(Calm(POSE))
    assert (gust, shift, sea) == (None, None, None) and pose is POSE

def test_a_gust_step_gives_the_gust_its_origin_and_its_plane():
    gust, shift, pose, sea = solver_arguments(GustStep(GUST, SHIFT, POSE))
    assert gust is GUST and np.array_equal(shift, SHIFT) and pose is POSE and sea is None
    assert solver_arguments(GustStep(GUST, SHIFT, None))[2] is None

def test_a_sea_step_gives_its_own_plane_as_the_pose():
    gust, shift, pose, sea = solver_arguments(SEA_STEP)
    assert (gust, shift) == (None, None) and pose is SEA_STEP.plane and sea is SEA_STEP

def test_a_gust_step_refuses_an_origin_that_is_not_three_values():
    with pytest.raises(ValueError, match=r"shift_m"):
        GustStep(GUST, np.zeros((2, 3)), None)

@pytest.mark.parametrize("given", [None, POSE])
def test_a_value_that_is_not_a_water_is_a_fault_of_the_code(given):
    with pytest.raises(TypeError, match="Calm"):
        solver_arguments(given)
```

`POSE = pose_of(0.4, 0.0, 0.0)`; `GUST = hs.SineGust(amplitude_ms=(0.0, 0.0, 0.1),
wavelength_m=2.0, along=(2.0, 0.0, 0.0), phase_rad=0.5)`; `SHIFT = np.array([0.03, 0.0, 0.0])`;
`SEA_STEP`: one `SeaStep` made as the tests of `tests/solver/test_sea_step.py` make theirs
(`_sea_step`).

- [ ] **Step 2: Run** `pixi run pytest -q tests/sim/test_water.py`. Expected: FAIL (no module
  `hydrosandbox.sim.water`).
- [ ] **Step 3: Write `src/hydrosandbox/sim/water.py`.** `solver_arguments` is one `match` on the
  three cases; the last case raises `TypeError` ("... is not a water of a step: give
  `Calm(pose)`, a `GustStep` or a `SeaStep`"). `GustStep.__post_init__` raises `ValueError` when
  `np.shape(shift_m) != (3,)` (a fault of the code, not of the input). The module docstring says
  what the water of a step is (the words of `GLOSSARY.md`) and that the rules "a gust and a sea
  in one step" and "a pose that is not the plane of the sea step" cannot be written with these
  cases.
- [ ] **Step 4: Run** `pixi run pytest -q tests/sim/test_water.py tests/test_import_boundary.py`
  and `pixi run basedpyright src/hydrosandbox/sim/water.py tests/sim/test_water.py`. Expected:
  PASS, 0 errors.
- [ ] **Step 5: Commit** `src/hydrosandbox/sim/water.py` and `tests/sim/test_water.py`.

---

### Task 2: The seam takes the water

One commit: the signatures, the type of the seam, each caller, each fake, each call in `tests/`
and `scripts/`. No old form is left.

**Files:**
- Modify: `src/hydrosandbox/sim/engines.py` (module docstring, `ReferenceEngine` and
  `WarpEngine`: `captive`, `prescribed`, `start`, `step`; new `Engine`)
- Modify: `src/hydrosandbox/sim/trim.py:576` (`engine: Any`), `:1479-1480`
- Modify: `src/hydrosandbox/sim/simulator.py:1100-1101`, `:1380-1381`, `:1514-1518`
- Modify: `src/hydrosandbox/sim/advance.py:1021-1022`, `:1244-1262`
- Modify (fakes): `tests/trim_craft.py:200, 206, 215, 238, 240`;
  `tests/sim/test_engine_split.py:174, 177, 249`; `tests/sim/test_advance_force_balance.py:428,
  429`; `tests/sim/test_free_surface_cases.py:180, 182`; `tests/sim/test_sea_flight.py:98-106`;
  `tests/sim/test_prescribed_pose.py:49`
- Modify (calls): the files of step 7
- Test: `tests/sim/test_engine_water.py` (new)

**Interfaces:**
- Consumes: `Calm`, `GustStep`, `Water`, `solver_arguments` of Task 1.
- Produces, on `ReferenceEngine` and on `WarpEngine` (the state type of each engine as today):

```python
def captive(self, nu, angles, *, pose: Pose | None) -> EngineRun
def prescribed(self, nu, angles, gust: SineGust | None, shift: NDArray[np.float64] | None, *,
               poses: Sequence[Pose] | None, seas: Sequence[SeaStep] | None) -> EngineRun
def start(self, state, nu, angles, water: Water) -> PendingStep
def step(self, state, nu, angles, water: Water) -> EngineStep
```

  and in `sim/engines.py`:

```python
class Engine(Protocol):
    """The engine seam: what `sim` needs of a flow engine."""
    # the nine methods: captive, prescribed, new_state, start, finish, step, copy_state,
    # host_state, state_from_host; the flow state is `Any` (an opaque value of its engine)
```

- [ ] **Step 1: Write the failing tests** in `tests/sim/test_engine_water.py`. The craft: the
  reference boat as `_boat` of `tests/sim/test_engine_split.py` builds it, with `free_surface` as
  a parameter. `ENGINES` and the `gpu` fixture as in that file. `N = 4` steps,
  `nu = [6.0, 0.2, 0.0, 0.0, 0.0, 0.0]` at each step, `shift` (N, 3): the trapezoid sum of
  `nu[:, :3]` as `simulator.py:1503-1505`, the gust of Task 1, one pose for all steps with
  `"image"` (`pose_of(0.4, 0.0, 0.0)`; the craft has no heave).

```python
@pytest.mark.parametrize("free_surface", ["none", "image"])
@pytest.mark.parametrize("name", ENGINES)
def test_a_gust_at_each_step_gives_the_march_with_that_gust(name, free_surface, request):
    # steps through the seam from new_state() against prescribed(nu, angles, GUST, shift,
    # poses=poses, seas=None)
    assert np.array_equal(np.array(stepped), np.asarray(march.part_wrench))
    assert not np.array_equal(np.array(stepped), np.array(calm))   # the gust acts

@pytest.mark.parametrize("name", ENGINES)
def test_with_no_free_surface_a_sea_step_gives_the_march_with_no_pose(name, request):
    # free_surface="none": engine.step(state, nu, angles, seas[n]) for each n against
    # prescribed(nu, angles, None, None, poses=None, seas=seas)
    assert np.array_equal(np.array(stepped), np.asarray(march.part_wrench))

@pytest.mark.parametrize("name", ENGINES)
def test_calm_water_with_no_plane_is_refused_with_a_free_surface(name, request):
    with pytest.raises(ValueError, match="needs the pose"):
        engine.step(engine.new_state(), NU, {}, Calm(None))      # free_surface="image"

@pytest.mark.parametrize("name", ENGINES)
def test_a_value_that_is_not_a_water_leaves_no_pending_step(name, request):
    with pytest.raises(TypeError, match="Calm"):
        engine.start(state, NU, {}, POSE)        # a bare pose
    assert engine.finish(engine.start(state, NU, {}, Calm(None))).part_wrench is not None

def test_the_two_wrappers_satisfy_the_type_of_the_seam():
    seam: Engine = sim._engine        # checked by basedpyright; one line for each engine
```

  The sea steps of the second test: N steps of the sea `SEA` of `tests/sim/test_sea_flight.py`,
  made with `sea_steps(sea, frames, fit.points, fit.weights, fit.surface)`, `fit =
  sim._sea_fit`, one `SeaFrame` for each step (as `advance.py:1256-1257` makes the frame of a
  step). Reuse the helpers of that test file; do not copy a table of numbers.
- [ ] **Step 2: Run** `pixi run pytest -q tests/sim/test_engine_water.py`. Expected: FAIL
  (`TypeError`: `start` takes no fourth argument; no `Engine`).
- [ ] **Step 3: Change the two wrappers.** `start` reads `solver_arguments(water)` after the
  check of a pending step and before a write.
  - Reference: `StepInput(nu, angles, flow, pose, sea)` with `flow = None` or the function
    `(points, time_s) -> gust.velocity_ms(points + shift_m)`.
  - Warp: `self._engine.start(state, nu, angles, gust, shift_m, pose=pose, sea=sea)`.
  - `step` is `finish(start(state, nu, angles, water))`.
  - `captive` and `prescribed`: the defaults go; the bodies do not change.
  - Add `Engine`. Write the docstrings and the module docstring for the new form (the gust on a
    step; with a sea the pose is the plane of the sea step for each `free_surface` value).
- [ ] **Step 4: Change the callers in `src`.**
  - `trim.py:1479`: `context.engine.step(state, nu, wired, Calm(pose))`.
  - `simulator.py:1100`, `1380`: `self._engine.captive(nu, angles, pose=pose)`.
  - `simulator.py:1514`: `prescribed(nu, angles, None, None, poses=poses, seas=seas)`; `1517`:
    `prescribed(nu, angles, case.gust, shift, poses=poses, seas=None)`.
  - `advance.py:1021`: `engine.step(flow, nu, angles, Calm(pose))`.
  - `advance.py:1247`: `engine.start(state._flow, state._nu, wired, Calm(pose))`; `1262`:
    `engine.start(state._flow, state._nu, wired, sea_step)`. The line
    `pose = sea_step.plane if table.surface else None` stays: the buoyancy and the host loads
    read it.
  - `trim.py:576`: `engine: Engine`, imported in the `TYPE_CHECKING` block of `trim.py`.
  - Each branch on a missing pose at these six places is deleted. The branch in `fp32_test`
    (`engines.py:670`) calls the solver and stays.
- [ ] **Step 5: Change the fakes** (the lines of **Files**): each `start` and `step` of a fake is
  `(self, state, nu, angles, water)` and gives `water` to the engine it wraps. A spy keeps the
  water. Assertions on what the seam was given change form and no other:
  - `tests/sim/test_sea_flight.py`: the spy `_Seas` kept `(pose, sea)` (`:90`, `:100`); it keeps
    the water. The assertions that read its calls are at `:173`, `:209`, `:215`, `:238`, `:251`,
    `:332`, `:370`, `:392`, `:393`. Write each again on the water with the same meaning: "the
    flight gave the pose X and no sea" is "the water is `Calm` and its plane is X"; "the flight
    gave the sea step Y" is "the water is Y" (its plane is `Y.plane` by construction, so an
    assertion on the pose that came with a sea step is an assertion on `Y.plane`, or goes when it
    only said "no pose with no free surface").
  - `:392-393`: `assert all(isinstance(w, SeaStep) for w in spy.calls)`, and the march gets
    `seas=list(spy.calls)`; its `poses=None` stays. Correct the comment at `:381-384`: the
    flight gives the sea step; the wrapper gives its plane as the pose and the march gets none;
    the equal bits are the proof of this on the device (design 19.45, change 7). `:394`: ruling
    L2.
  - `tests/sim/test_free_surface_cases.py:200-201`: the spy reads the pose as `water.plane`.
  - `tests/sim/test_prescribed_pose.py:103`, `:134`: the spy keeps the keywords of
    `prescribed`; they now hold `poses` and `seas` at each call. Change an assertion only if it
    said that a keyword was missing.
  - Put each changed assertion in the report, the old line and the new line.
- [ ] **Step 6: Run the first two nets.**
  - `pixi run typecheck`. Expected at the start: about 48 errors of a call in 13 files (the
    probe: `~/claude-scratch/2026-12-13/architecture-review/seam-probe-typecheck2.log`). Give
    each call its argument: `Calm(None)` where the call gave no pose, `Calm(pose)` where it gave
    one, `pose=None`, `poses=None`, `seas=None` for `captive` and `prescribed`. End: 0 errors.
  - The focused tests, with the flags of `test-all` in `pixi.toml` (`-n $HS_TEST_WORKERS --dist
    loadgroup --no-loadscope-reorder --oracle stored -m "not tables and not reference_slow"`,
    under `systemd-run`, Global constraints), on these files, which the listing of step 7 names:
    `tests/sim/` `test_engine_water.py`, `test_water.py`, `test_engine_split.py`,
    `test_engine_seam.py`, `test_engine.py`, `test_simulator.py`, `test_advance.py`,
    `test_advance_flap_load.py`, `test_advance_force_balance.py`, `test_state.py`,
    `test_trim.py`, `test_trim_problem.py`, `test_trim_force_x.py`, `test_kept_trim.py`,
    `test_linearize.py`, `test_free_surface_cases.py`, `test_prescribed_pose.py`,
    `test_sea_flight.py`; `tests/solver/test_section_drag.py`;
    `tests/solver/reference/test_image.py`, `test_cut.py`, `test_lift_b.py`;
    `tests/solver/device/test_cut_twin.py`, `test_drag.py`. A `TypeError` on a call of the seam:
    give the call its argument. A failure on a result: stop and report.
- [ ] **Step 7: The third net, by hand.** These calls are on a receiver of type `Any`, in a
  script or in a slow tier; read each and change it:
  - `scripts/validate_stage2a.py:1735` (`sim._engine.captive`), `:2382`
    (`context.engine.step`).
  - `tests/validation/test_trim_engines.py:90` (tier `reference_slow`).
  - `tests/flight_craft.py:162, 171`; `tests/sim/test_engine_seam.py:81, 187`;
    `tests/sim/test_engine_split.py` (each `engine.start`, `engine.step`);
    `tests/sim/test_advance.py:95, 372`; `tests/sim/test_state.py:57, 172`;
    `tests/sim/test_trim_problem.py:374`; `tests/solver/test_section_drag.py:271, 272`.
  - Not the seam, do not change: the device engine (`tests/validation/free_wake_craft.py:160`,
    `scripts/measure_sea_step.py:208, 210`, `scripts/validate_stage2a.py:1894, 1910, 2171,
    2259`, each helper of `tests/solver/device/` that returns a `DeviceEngine`); a simulator
    (`sim.captive(case)`, `sim.prescribed(case)`: one argument); the adapter of
    `tests/baseline/record.py`.
  - Then run `pixi run python ~/claude-scratch/2026-12-13/architecture-review/seam_calls.py`. It
    lists each call of `.start`, `.step`, `.captive`, `.prescribed` by receiver, with file, line,
    the count of positional arguments and the keywords (the listing of `main` at eee1c50:
    `seam_calls.txt` in that folder). For each receiver that is a wrapper (read how it is
    built), the call has the new form: `start` and `step` with 4 arguments; `captive` with
    `pose`; `prescribed` with `poses` and `seas`. Put the list of the wrapper calls in the
    report. Then `pixi run python -m py_compile scripts/validate_stage2a.py`.
- [ ] **Step 8: The gate of the task.**
  - `pixi run pytest -q tests/sim/test_engine_water.py tests/sim/test_water.py`: PASS. Report the
    time of each new test.
  - `pixi run pytest -q tests/baseline -m "not cad_slow and not reference_slow"`: PASS, 0
    changed keys.
  - `pixi run pytest -q tests/test_readme.py tests/test_import_boundary.py`. If the readme test
    fails on the interface text, run `pixi run python scripts/interface_summary.py` and stage
    its output.
  - `pixi run lint` and `pixi run typecheck`: clean.
  - `command grep -rn "if pose is None" src/hydrosandbox/sim/trim.py
    src/hydrosandbox/sim/advance.py src/hydrosandbox/sim/simulator.py`: no line that calls the
    engine in two forms.
- [ ] **Step 9: Commit** each changed file by path, one commit.

---

### Task 3: The proofs that no result changed

No source file changes in this task. Its results go in the report file; the controller writes
the design text.

**Files:**
- Create (scratch, not in the repository): `~/claude-scratch/2026-12-13/engine-seam-sdd/gate/`

**Interfaces:**
- Consumes: the head of Task 2; the base `eee1c50` (`main` before the build).

- [ ] **Step 1: A flight gives the same bits on the base and on the head.** One scratch script,
  the same file run in each tree (the base worktree of step 2; print `hydrosandbox.__file__` to
  prove the tree). It writes a JSON of sha256 digests of the wrench of each step for:
  - the Warp engine, the MiniPOC held at its trim (the model: basis `sim.advance` of
    `scripts/measure_sea_step.py`): 200 steps of `sim.advance(state, command, sea=sea)` in the
    gate sea (450 components), and 200 steps of `sim.advance(state, command)` in calm water;
  - the reference engine, 20 steps in the sea and 20 in calm water, with the craft, the trim and
    the sea of `tests/validation/test_sea_flight_engines.py` (read how that file makes its
    flight; a cost above 10 minutes for this part: stop and report, do not cut the check).
  The script calls only `sim.advance`, so it needs no change between the trees. Expected: each
  digest of the head is that of the base. A digest that differs: stop and report it.
- [ ] **Step 1b: `prescribed` with a sea.** Run part `f1` of `scripts/validate_sea.py` with
  `--parts f1 --record ~/claude-scratch/2026-12-13/engine-seam-sdd/gate/sea.json` (67 s at the
  end of plan C; under `systemd-run`). Compare with `docs/validation/sea.json`: each value of
  part `f1` bit-equal; only the time and version fields differ (the method of
  `~/claude-scratch/2026-12-13/sea-flight-sdd/scratch/final-f1/`). F1 is a prescribed march: it
  checks `prescribed`, not a flight.
- [ ] **Step 2: The calm step, A/B in one session.** The method of
  `~/claude-scratch/2026-12-13/sea-flight-sdd/ab-dispatch.md` with the script
  `scratch/ab/ab_calm.py` of that folder as the model: base worktree at `eee1c50`, head = the
  branch, order ABBA ABBA (8 processes, one at a time, nothing else on the GPU), basis
  `sim.advance` and basis `engine.step`, 1000 timed steps after 100 warm steps, the device
  memory. One script for the two trees: it picks the form of the call of the wrapper by
  `importlib.util.find_spec("hydrosandbox.sim.water")`. Report the mean of the 4 medians of each
  tree, the difference in microseconds and the spread. Say "inside the spread" or "outside"; do
  not explain a difference that was not measured.
- [ ] **Step 3: Clean up.** Remove the base worktree. Keep the JSON files, the logs and the
  report.

---

## The end of the build (the controller)

1. The whole-branch review (most capable model), one fix wave if it finds something.
2. The whole tiers one time on the final tree, each under `systemd-run`: `pixi run test-all`,
   `pixi run test-reference` (with F2, about 770 s), `pixi run lint`, `pixi run typecheck`.
3. Design 19.45 gets a block "Built": the commits, the results of the gate, each ruling with its
   cost if wrong, what was not done.
4. The kept results on disk go cold one time (the code id changes): stated in the block, no
   action.
5. The merge to `main` waits for the word of Denis.

## Not in this plan

- One march above the per-step seam (part (b)): decided after the merge, with the time of a
  solver march against a loop of steps through the seam measured first (decision 13).
- The host loads take the water (candidate 4). The private reach of tests and scripts into the
  engine (candidate 2). A health line as data (candidate 3).
- A gust in a free flight: `Simulator.advance` does not change.
- A gust on one step with `free_surface="wave"`: not tested (its march starts from a seeded
  state that `new_state()` does not make).
