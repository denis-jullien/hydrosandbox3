# Step Function and State Record of the Reference: Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development
> (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use
> checkbox (`- [ ]`) syntax for tracking.

**Goal:** The reference solver gets one function for one flow step and one record for the state
between two steps; `march` becomes a loop over that step and can go on from a state. No result
changes.

**Architecture:** A record `StepWake` holds the wake of one step with its core radii and its
junction patch; the matrix, the right side and the loads take it. A new module `step.py` holds
`FlowSettings`, `FlowState`, `StepInput`, the phase functions and `step`. `march.py` keeps the
loop, the checks of the run arrays and the health ranges. `captive_solve` uses the same records.

**Tech Stack:** Python 3.14, NumPy fp64, pixi (`pixi run test`, `test-validation`, `test-cad`,
`lint`, `typecheck`). CPU only.

**Spec:** `docs/superpowers/specs/2026-11-19-simulator-design.md`, section 19.25 (and section 6
rules 7, 8, 13; sections 19.10, 19.15, 19.23, 19.24 for what the code does today).

## Global Constraints

- **No result changes.** The proof probe must report `0 different` after each task that changes
  `src/hydrosandbox/solver/` or `src/hydrosandbox/sim/`:
  `OMP_NUM_THREADS=8 pixi run python ~/claude-scratch/2026-11-24/stage2b-step-sdd/proof/proof.py save . <out.pkl>`
  then `pixi run python <same file> compare ~/claude-scratch/2026-11-24/stage2b-step-sdd/proof/base.pkl <out.pkl>`.
  `base.pkl` is of commit `83a598e` with 8 threads (24 cases, 334 fields; another thread count
  gives other bits). A difference is reported with its size. It is never accepted by a change of
  the probe or of the base file.
- `docs/validation/stage2a.json` and `tests/validation/data/stage2a_reference.json` are not made
  again and do not change. `pixi run test-validation` passes against them.
- Keep the order and the form of each arithmetic expression that moves (a sum in another order
  gives other bits).
- No new physics: no new equation, constant or threshold. A value with no source is not added.
- A refactor deletes the old surface and moves each caller in the same commit. No shim, no
  default that keeps an old call form alive.
- Nothing public changes except the export of `Junction` and the field `Junction.lean_rad`
  (Task 3): `Simulator.captive`, `Simulator.prescribed`, `hs.Config`, `hs.Lattice`, `Result`.
  `docs/interface.md` is made by `pixi run python scripts/interface_summary.py`, never by hand.
- Body axes: +x forward, +y starboard, +z down.
- Comments, docstrings and documents: at least 80 % ASD-STE100 Simplified Technical English.
  Lines of 100 characters at most.
- Commits: one line, a short subject and the load-bearing facts and numbers, no co-author line.
  Stage by path. Never stage `.trail/`. Never run `trail note`. No push, no merge.
- The design sections up to 19.25 stay byte-equal; Task 4 adds 19.26 only.
- Scratch files go to `~/claude-scratch/2026-11-24/stage2b-step-sdd/`, not to `/tmp` and not
  to the repository.

## Review Focus

1. A fault in a step (a value that is not finite in `nu`, in an angle, in `gamma`, in the loads;
   a singular matrix): the state must be as before the step, and the next valid step must give
   the values of a run that never had the faulted step. Test in Task 2.
2. A march that goes on from a state where the wake was cut by `wake_length_m`, where a joint
   angle changes at the cut, and where the first part ended on steps with no forward motion: the
   arrays equal those of the one-part march. Test in Task 2.
3. A `copy()` of a state, then steps on the original: the copy keeps its values and a march from
   the copy gives the same arrays as the original gave. Test in Task 2.
4. A wake with a junction patch and a wake core but no patch core, or core radii with no parts,
   or arrays of the wrong shape: refused where the record is made, with the name of the field.
   Test in Task 1.
5. A march of zero steps (an empty `nu`), with and without a given state: no step is done, the
   state is returned as it was, the arrays have the length 0. Test in Task 2.

---

### Task 1: `StepWake`, and `loads` with arrays

**Files:**
- Create: `src/hydrosandbox/solver/reference/wake.py`
- Create: `tests/solver/test_step_wake.py`
- Modify: `src/hydrosandbox/solver/reference/kernels.py` (`add_patch`, `solve_steady`)
- Modify: `src/hydrosandbox/solver/reference/loads.py` (`loads`, `_wake_core`, `_induced`,
  `_from_patch`; add `segment_middles`)
- Modify: `src/hydrosandbox/solver/reference/march.py` (`right_side`, the body of `march`)
- Modify: `src/hydrosandbox/solver/reference/__init__.py` (exports, phase table)
- Modify: `src/hydrosandbox/sim/simulator.py` (`CaptiveSolve`, `captive_solve`, `captive`)
- Modify (callers): `scripts/validate_stage2a.py`, `tests/helpers.py`,
  `tests/solver/test_loads.py`, `tests/solver/test_kernels.py`,
  `tests/solver/test_junction_loads.py`, `tests/solver/test_march.py`,
  `tests/sim/test_simulator.py`, `tests/validation/test_junction.py`,
  `tests/validation/test_reference_script.py`

**Interfaces:**
- Consumes: `JunctionWake` (`reference/junction.py`), `Geometry`, `Layout`, `read_only`
  (`solver/layout.py`), `InvalidGeometry` (`hydrosandbox.errors`).
- Produces:

```python
# src/hydrosandbox/solver/reference/wake.py
@dataclass(frozen=True, eq=False)
class StepWake:
    corners: NDArray[np.float64]                     # (W, 4, 3), the wake rings
    core_m: NDArray[np.float64] | None = None        # (W, 4), the core radii
    part: NDArray[np.int64] | None = None            # (W,), the part of each wake ring
    junction: JunctionWake | None = None
    patch_core_m: NDArray[np.float64] | None = None  # (P, 4), the core radii of the patch
    patch_part: NDArray[np.int64] | None = None      # (P,), the part of each patch triangle

    @property
    def patched(self) -> bool: ...   # a junction with one patch triangle or more

# kernels.py
def add_patch(matrix, geometry, te_ring, wake: StepWake, *, point_part: ArrayLike | None = None) -> None
def solve_steady(geometry, te_ring, onset, wake: StepWake, *, point_part: ArrayLike | None = None) -> NDArray[np.float64]
# march.py (moves to step.py in Task 2)
def right_side(geometry, onset, wake: StepWake, wake_gamma, *, point_part: NDArray[np.int64] | None = None) -> NDArray[np.float64]
# loads.py
def segment_middles(geometry: Geometry) -> NDArray[np.float64]   # (M, 3): 0.5 * (seg_start + seg_end)
def loads(layout, geometry, gamma, gamma_rate, middle_onset: ArrayLike, wake: StepWake,
          wake_gamma, density_kgm3, middle_velocity: ArrayLike | None = None, *,
          junction_core: float = 0.0) -> Loads
# simulator.py
class CaptiveSolve(NamedTuple):
    geometry: Geometry; gamma: NDArray[np.float64]; wake: StepWake; loads: Loads; junction: JunctionWake
```

Rules of `StepWake` (design 19.25, decision 4), each refusal an `InvalidGeometry` whose `data`
has `field` (the name of the argument) and `value`:
- `corners` is (W, 4, 3). The arrays are stored as read-only copies (`read_only`).
- `core_m` and `part` come together: (W, 4) and (W,).
- `patch_core_m` and `patch_part` come together: (P, 4) and (P,), P the count of triangles of
  `junction`; they need a `junction`.
- A patch (`patched`) with `core_m` and no `patch_core_m` is refused: the text of the guard of
  `kernels.add_patch` today, with the owner `StepWake`.
- An empty patch, and a patch with no core at all, are legal.

Rules of the consumers:
- `point_part` (R,) or (M,): the part of each point. A wake with `core_m` or `patch_core_m` and
  no `point_part` is refused by the consumer (`InvalidGeometry`, field `point_part`).
- The guards of `kernels.add_patch` (`wake_has_core`, `strip_part`) and of `loads.loads`
  (`loads.py:236-241`) are deleted: the record holds them. `loads._wake_core` is deleted:
  `wake.part` replaces the tile of `layout.strip_part`.
- `loads` uses `middle_onset` where it called `onset_at(middle)`. Each caller makes it with
  `onset_at(segment_middles(geometry))`, the same function as before.
- `captive_solve` and `march` make one `StepWake` for a step and give it to the matrix, the right
  side and the loads. In `march` the part of wake ring w is `layout.strip_part[w % S]` (the
  tile of today) and the patch part is `layout.strip_part[junction.patch_strip]`.

- [ ] **Step 1: Write the failing tests** in `tests/solver/test_step_wake.py`

```python
import numpy as np
import pytest

from hydrosandbox.errors import InvalidGeometry
from hydrosandbox.solver.reference.junction import JunctionWake
from hydrosandbox.solver.reference.wake import StepWake

RINGS = np.zeros((6, 4, 3))


def _junction(triangles):
    ints = np.zeros(triangles, dtype=np.int64)
    return JunctionWake(lead=np.zeros((3, 2, 3)), patch_corners=np.zeros((triangles, 4, 3)),
                        patch_strip=ints, patch_edge=ints + 1, seg_index=ints[:0],
                        seg_strip=ints[:0], seg_weight=np.zeros(0))


def test_a_plain_wake_has_no_core_and_no_patch():
    wake = StepWake(RINGS)
    assert wake.core_m is None and wake.part is None and wake.junction is None
    assert not wake.patched
    assert not wake.corners.flags.writeable


def test_the_arrays_are_copies():
    rings = RINGS.copy()
    wake = StepWake(rings)
    rings[0, 0, 0] = 1.0
    assert wake.corners[0, 0, 0] == 0.0


@pytest.mark.parametrize(("kwargs", "field"), [
    ({"corners": np.zeros((6, 3, 3))}, "corners"),
    ({"corners": RINGS, "core_m": np.zeros((6, 4))}, "part"),
    ({"corners": RINGS, "part": np.zeros(6, dtype=np.int64)}, "core_m"),
    ({"corners": RINGS, "core_m": np.zeros((5, 4)), "part": np.zeros(6, dtype=np.int64)}, "core_m"),
    ({"corners": RINGS, "core_m": np.zeros((6, 4)), "part": np.zeros(5, dtype=np.int64)}, "part"),
    ({"corners": RINGS, "patch_core_m": np.zeros((2, 4)),
      "patch_part": np.zeros(2, dtype=np.int64)}, "junction"),
])
def test_a_wake_of_wrong_arrays_is_refused(kwargs, field):
    with pytest.raises(InvalidGeometry) as error:
        StepWake(**kwargs)
    assert error.value.data["field"] == field


def test_a_patch_with_a_wake_core_and_no_patch_core_is_refused():
    with pytest.raises(InvalidGeometry, match="patch_core_m") as error:
        StepWake(RINGS, core_m=np.zeros((6, 4)), part=np.zeros(6, dtype=np.int64),
                 junction=_junction(2))
    assert error.value.data["field"] == "patch_core_m"


def test_patch_radii_need_their_parts_and_the_count_of_triangles():
    core = {"core_m": np.zeros((6, 4)), "part": np.zeros(6, dtype=np.int64)}
    with pytest.raises(InvalidGeometry) as error:
        StepWake(RINGS, **core, junction=_junction(2), patch_core_m=np.zeros((2, 4)))
    assert error.value.data["field"] == "patch_part"
    with pytest.raises(InvalidGeometry) as error:
        StepWake(RINGS, **core, junction=_junction(2), patch_core_m=np.zeros((3, 4)),
                 patch_part=np.zeros(3, dtype=np.int64))
    assert error.value.data["field"] == "patch_core_m"


def test_the_legal_cases():
    core = {"core_m": np.zeros((6, 4)), "part": np.zeros(6, dtype=np.int64)}
    assert not StepWake(RINGS, **core, junction=_junction(0)).patched
    assert StepWake(RINGS, junction=_junction(2)).patched
    assert StepWake(RINGS, **core, junction=_junction(2), patch_core_m=np.zeros((2, 4)),
                    patch_part=np.zeros(2, dtype=np.int64)).patched
```

Add to `tests/solver/test_loads.py` (the helpers of that file make `lay`, `geo`, `gamma`,
`wake`):

```python
def test_segment_middles_are_the_middles_of_the_bound_segments():
    lay, geo = ...  # the plate of the first test of this file
    assert np.array_equal(segment_middles(geo), 0.5 * (geo.seg_start + geo.seg_end))


def test_a_wake_with_a_core_and_no_point_part_is_refused_by_each_consumer():
    # solve_steady, right_side: InvalidGeometry with data["field"] == "point_part".
```

- [ ] **Step 2: Run them to make sure they fail**

Run: `pixi run pytest tests/solver/test_step_wake.py -q`
Expected: FAIL, `ModuleNotFoundError: hydrosandbox.solver.reference.wake`.

- [ ] **Step 3: Implement `StepWake` in `wake.py`**, then change `add_patch`, `solve_steady`,
  `right_side`, `loads` (with `segment_middles`), `CaptiveSolve`, `captive_solve` and the body of
  `march` to the signatures above. Export `StepWake` and `segment_middles` from
  `hydrosandbox.solver.reference`.

- [ ] **Step 4: Move each caller** (the list under Files). The tests of the deleted guards
  (`add_patch` and `loads` that refuse a patch with no core; `loads` that refuses wake radii of
  a wrong shape) are replaced by the tests of `StepWake` above: delete them, do not keep two
  copies. A caller that read `captive_solve(...).wake` as ring corners reads `.wake.corners`.

- [ ] **Step 5: Run the tests and the proof**

Run: `pixi run test`, `pixi run lint`, `pixi run typecheck`. Expected: all pass, output clean.
Run the proof probe of Global Constraints with the output `proof/task1.pkl`.
Expected: `24 cases, 334 fields, 0 different`.

- [ ] **Step 6: Commit**

```bash
git add src/hydrosandbox/solver/reference src/hydrosandbox/sim/simulator.py scripts/validate_stage2a.py tests
git commit -m "StepWake: one record for the wake of a step (rings, core, junction patch, patch core) for the matrix, the right side and the loads; loads takes the onset at the segment middles as an array; guards of add_patch and loads move into the record; proof 24 cases 334 fields 0 different"
```

---

### Task 2: `FlowSettings`, `FlowState`, `step`, and `march` as a loop

**Files:**
- Create: `src/hydrosandbox/solver/reference/step.py`
- Create: `tests/solver/test_step.py`
- Modify: `src/hydrosandbox/solver/reference/march.py` (keeps `MarchInput`, `MarchOutput`,
  `march`, `_stopped_ranges`, the checks of the run arrays)
- Modify: `src/hydrosandbox/solver/reference/__init__.py` (exports, phase table, docstring)
- Modify: `src/hydrosandbox/sim/simulator.py` (`prescribed`, `captive_solve`),
  `src/hydrosandbox/sim/config.py` (imports)
- Modify (callers): `scripts/validate_stage2a.py`, `tests/helpers.py`,
  `tests/solver/test_march.py`, `tests/solver/test_march_aft_corners.py`,
  `tests/solver/test_march_junction.py`, `tests/solver/test_junction_loads.py`,
  `tests/solver/test_loads.py`

**Interfaces:**
- Consumes: `StepWake`, `segment_middles`, `loads`, `add_patch`, `right_side` of Task 1.
- Produces:

```python
# src/hydrosandbox/solver/reference/step.py
TE_FRACTION_RANGE = (0.2, 0.3)          # moved from march.py, with its docstring
NO_FORWARD_MOTION = "no forward motion, no wake shed"   # moved from march.py
def check_wake_core(owner: str, value: object, site: str) -> float      # moved
def onset_of_body(nu, points) -> NDArray[np.float64]                    # moved
def collocation_onset(geometry, onset, point_velocity, flap_rate)       # moved
def wake_advance(wake_corners, nu, dt_s)                                # moved
def right_side(geometry, onset, wake: StepWake, wake_gamma, *, point_part=None)   # moved
def aft_corners(geometry, te_ring, nu, dt_s, te_fraction)               # moved

@dataclass(frozen=True)
class FlowSettings:
    dt_s: float
    te_fraction: float
    wake_length_m: float
    density_kgm3: float
    wake_core: float
    declared_at: str = field(default_factory=caller_site, compare=False, repr=False)

@dataclass(frozen=True, eq=False)
class StepInput:
    nu: NDArray[np.float64]                 # (6,)
    angles: Mapping[Signal, float]          # a missing angle is 0
    gust: Callable[[NDArray[np.float64], float], NDArray[np.float64]] | None = None

@dataclass(eq=False)
class FlowState:
    steps_done: int
    wake_rows: NDArray[np.float64]          # (K, S, 4, 3), the newest row first
    wake_row_gamma: NDArray[np.float64]     # (K, S)
    gamma: NDArray[np.float64]              # (R,), of the last step done; zeros at the start
    lead: NDArray[np.float64] | None        # (S, 2, 3), the start corners of the last step done
    moved: Geometry | None                  # the geometry of the last step done, before the aft corners
    flap: NDArray[np.float64]               # (F,), the flap angles of the last step done
    inverse: NDArray[np.float64] | None     # the stored inverse
    inverse_key: tuple[NDArray[np.float64], NDArray[np.float64]] | None   # joint angles, aft offsets
    no_wake_said: bool

    @classmethod
    def start(cls, layout: Layout) -> FlowState: ...
    def copy(self) -> FlowState: ...

class WakePhase(NamedTuple):
    geometry: Geometry                      # `moved` with the aft corners of the step
    junction: JunctionWake
    wake: StepWake
    rows: NDArray[np.float64]               # (K, S, 4, 3), the rows of the step
    row_gamma: NDArray[np.float64]          # (K, S)
    offset: NDArray[np.float64]             # (S, 2, 3), aft corners minus trailing-edge nodes
    health: tuple[str, ...]
    no_wake_said: bool

def march_wake(layout, settings: FlowSettings, state: FlowState, moved: Geometry, nu) -> WakePhase
def straight_step_wake(layout, geometry, junction: JunctionWake, nu, length_m: float,
                       wake_core: float) -> StepWake

@dataclass(frozen=True, eq=False)
class StepOutput:
    time_s: float
    gamma: NDArray[np.float64]
    loads: Loads
    geometry: Geometry
    wake: StepWake
    wake_gamma: NDArray[np.float64]         # (W,)
    patch_gamma: NDArray[np.float64]        # (P,)
    health: tuple[str, ...]

@dataclass(frozen=True)
class StepFault:
    time_s: float
    health: tuple[str, ...]                 # the texts of this step in order, the fault text last

def step(layout: Layout, settings: FlowSettings, state: FlowState, inputs: StepInput) -> StepOutput | StepFault

# march.py
def march(layout: Layout, inputs: MarchInput, settings: FlowSettings, *, state: FlowState | None = None) -> MarchOutput
# MarchOutput gets the field `state: FlowState` (after `health`).
```

Rules (design 19.25, decisions 1 to 3 and 6 to 8):
- `FlowSettings.__post_init__` makes the checks that `march._checked` makes today on `dt_s`,
  `te_fraction`, `wake_length_m`, `density_kgm3` and `wake_core`, with the owner `FlowSettings`
  and the site `declared_at`. `march` keeps the checks of `inputs` (`nu` is (N, 6), one mapping
  of angles for each step), owner `march`.
- `step` runs the six phases of the loop body of `march` at `83a598e` in the same order, with
  the same expressions. The time is `state.steps_done * settings.dt_s`. `gamma_rate` is zero
  when `state.steps_done == 0`. No row is shed while `state.lead` is None.
- `step` writes `state` only after the loads are found finite: `steps_done + 1`, the rows of the
  step, `gamma`, `lead`, `moved`, `flap`, the inverse and its key when they were made again,
  `no_wake_said`. On a fault it writes nothing and returns `StepFault`.
- The health texts of a step have no step number: `NO_FORWARD_MOTION`, `"no wake,
  wake_length_m=<value> m is shorter than one wake row (said once for a run)"`, `"fault, not a
  number in nu"` (also `angles`, `gamma`, `the loads`), `"fault, singular matrix"`. `march` adds
  the step numbers with `_stopped_ranges` (the absolute step number, `steps_done` before the
  step) and stops at a `StepFault`.
- `FlowState.copy()`: new arrays for each array field (`np.copy`); `moved` is shared (a
  `Geometry` is frozen and its arrays are read-only).
- `march` with `state=None` makes `FlowState.start(layout)`. `march` writes the state that it is
  given and returns it in `MarchOutput.state`. `MarchOutput.time_s` is the time of each step
  done in this call; `wake_corners`, `wake_gamma` are of the state; `geometry`, `patch_corners`,
  `patch_gamma` are of the last step done in this call (no step: `layout.geometry()` and empty
  arrays, as today).
- `captive_solve` calls `junction_wake` and then `straight_step_wake` (the straight wake, its
  core radii of `kernels.straight_wake_core` and the patch core of `kernels.patch_core`, in one
  `StepWake`).
- `march_wake` is the phase `wake_advance` of a march step; `straight_step_wake` is that phase
  of the captive solve. The phase table of `reference/__init__.py` names them, and the module
  docstring of the phases moves from `march.py` to `step.py`.

- [ ] **Step 1: Write the failing tests** in `tests/solver/test_step.py`

Use the T of `tests/helpers.py::tee` with the strut 30 mm ahead (`strut_x_m=-0.03`: a junction
with a patch) for `LAY`, and these settings:

```python
SETTINGS = FlowSettings(dt_s=0.005, te_fraction=0.2, wake_length_m=0.4, density_kgm3=1025.0,
                        wake_core=1.0)   # 0.4 m: the wake is cut after about 13 rows at 6 m/s
STEPS = 40


def _nu(steps):
    nu = np.tile([6.0, 0.5, 0.2, 0.0, 0.0, 0.0], (steps, 1))
    nu[10:13, 0] = 0.0          # three steps with no forward motion
    nu[:, 1] += 0.2 * np.sin(np.arange(steps))
    return nu


def _same(a, b):
    for name in ("time_s", "gamma", "part_wrench", "strip_force_n"):
        assert np.array_equal(getattr(a, name), getattr(b, name)), name


def test_a_march_in_two_parts_equals_one_march():
    nu = _nu(STEPS)
    whole = march(LAY, MarchInput(nu, ({},) * STEPS, None), SETTINGS)
    for cut in (1, 11, 12, 25):         # 11 and 12: inside the steps with no forward motion
        first = march(LAY, MarchInput(nu[:cut], ({},) * cut, None), SETTINGS)
        second = march(LAY, MarchInput(nu[cut:], ({},) * (STEPS - cut), None), SETTINGS,
                       state=first.state)
        assert second.state is first.state
        for name in ("gamma", "part_wrench", "strip_force_n", "time_s"):
            joined = np.concatenate((getattr(first, name), getattr(second, name)))
            assert np.array_equal(joined, getattr(whole, name)), (cut, name)
        for name in ("wake_corners", "wake_gamma", "patch_corners", "patch_gamma"):
            assert np.array_equal(getattr(second, name), getattr(whole, name)), (cut, name)
        assert np.array_equal(second.geometry.corners, whole.geometry.corners)


def test_steps_one_by_one_equal_the_march():
    nu = _nu(STEPS)
    whole = march(LAY, MarchInput(nu, ({},) * STEPS, None), SETTINGS)
    state = FlowState.start(LAY)
    for n in range(STEPS):
        out = step(LAY, SETTINGS, state, StepInput(nu[n], {}))
        assert isinstance(out, StepOutput)
        assert out.time_s == n * SETTINGS.dt_s
        assert np.array_equal(out.gamma, whole.gamma[n])
        assert np.array_equal(out.loads.part_wrench, whole.part_wrench[n])
    assert state.steps_done == STEPS
    assert np.array_equal(state.wake_rows.reshape(-1, 4, 3), whole.wake_corners)


def test_a_fault_leaves_the_state_as_it_was():
    nu = _nu(8)
    state = FlowState.start(LAY)
    for n in range(5):
        step(LAY, SETTINGS, state, StepInput(nu[n], {}))
    before = state.copy()
    bad = nu[5].copy()
    bad[2] = np.nan
    fault = step(LAY, SETTINGS, state, StepInput(bad, {}))
    assert isinstance(fault, StepFault)
    assert fault.health == ("fault, not a number in nu",)
    assert state.steps_done == before.steps_done == 5
    for name in ("wake_rows", "wake_row_gamma", "gamma", "lead", "flap", "inverse"):
        assert np.array_equal(getattr(state, name), getattr(before, name)), name
    assert state.moved is before.moved and state.no_wake_said == before.no_wake_said
    good = step(LAY, SETTINGS, state, StepInput(nu[5], {}))
    whole = march(LAY, MarchInput(nu[:6], ({},) * 6, None), SETTINGS)
    assert np.array_equal(good.gamma, whole.gamma[5])


def test_a_fault_in_the_loads_leaves_the_state_as_it_was():
    # A surge of 1e200 m/s: the loads overflow ("fault, not a number in the loads"); the wake
    # rows, gamma and the stored inverse of the state are those of the copy made before.


def test_a_copy_shares_no_array_and_keeps_its_values():
    nu = _nu(12)
    state = FlowState.start(LAY)
    for n in range(6):
        step(LAY, SETTINGS, state, StepInput(nu[n], {}))
    kept = state.copy()
    for name in ("wake_rows", "wake_row_gamma", "gamma", "lead", "flap", "inverse"):
        assert not np.shares_memory(getattr(state, name), getattr(kept, name)), name
    rest = MarchInput(nu[6:], ({},) * 6, None)
    a = march(LAY, rest, SETTINGS, state=state)
    assert kept.steps_done == 6
    b = march(LAY, rest, SETTINGS, state=kept)
    _same(a, b)


def test_a_march_of_no_step_returns_the_state_as_it_was():
    empty = MarchInput(np.zeros((0, 6)), (), None)
    out = march(LAY, empty, SETTINGS)
    assert out.state.steps_done == 0 and out.time_s.shape == (0,)
    first = march(LAY, MarchInput(_nu(4), ({},) * 4, None), SETTINGS)
    rows = first.state.wake_rows.copy()
    again = march(LAY, empty, SETTINGS, state=first.state)
    assert again.state.steps_done == 4 and again.time_s.shape == (0,)
    assert np.array_equal(again.state.wake_rows, rows)
    assert np.array_equal(again.wake_corners, first.wake_corners)


def test_the_health_of_a_step_has_no_step_number():
    nu = _nu(13)
    state = FlowState.start(LAY)
    outs = [step(LAY, SETTINGS, state, StepInput(nu[n], {})) for n in range(13)]
    assert outs[10].health == (NO_FORWARD_MOTION,)
    whole = march(LAY, MarchInput(nu, ({},) * 13, None), SETTINGS)
    assert whole.health == ("steps 10 to 12: no forward motion, no wake shed",)
    first = march(LAY, MarchInput(nu[:11], ({},) * 11, None), SETTINGS)
    second = march(LAY, MarchInput(nu[11:], ({},) * 2, None), SETTINGS, state=first.state)
    assert first.health == ("step 10: no forward motion, no wake shed",)
    assert second.health == ("steps 11 to 12: no forward motion, no wake shed",)


def test_no_wake_is_said_once_for_a_state():
    short = dataclasses.replace(SETTINGS, wake_length_m=0.001)
    nu = np.tile([6.0, 0.0, 0.0, 0.0, 0.0, 0.0], (6, 1))
    first = march(LAY, MarchInput(nu[:3], ({},) * 3, None), short)
    second = march(LAY, MarchInput(nu[3:], ({},) * 3, None), short, state=first.state)
    assert len(first.health) == 1 and "no wake" in first.health[0]
    assert second.health == ()


@pytest.mark.parametrize(("name", "value"), [("dt_s", 0.0), ("wake_length_m", -1.0),
                                             ("density_kgm3", 0.0), ("te_fraction", 0.31),
                                             ("te_fraction", 0.19), ("wake_core", -0.1)])
def test_flow_settings_refuse_a_value_outside_its_range(name, value):
    with pytest.raises(InvalidDefinition, match=name):
        dataclasses.replace(SETTINGS, **{name: value})
```

Also a test with a joint angle that changes at the cut (the reference boat, `rake.angle` 0 for
the first part and 0.03 after it: the inverse is made again) with the assertions of the first
test, and a test that `straight_step_wake` gives the arrays that `captive_solve` used at Task 1
(`kernels.straight_wake`, `kernels.straight_wake_core`, `kernels.patch_core` called directly).

- [ ] **Step 2: Run them to make sure they fail**

Run: `pixi run pytest tests/solver/test_step.py -q`
Expected: FAIL, `ModuleNotFoundError: hydrosandbox.solver.reference.step`.

- [ ] **Step 3: Implement `step.py`** (the records, the moved phase functions, `march_wake`,
  `straight_step_wake`, `step`) and make `march` the loop over `step`. Delete from `march.py`
  what moved; `_checked` keeps the checks of `inputs` only.

- [ ] **Step 4: Move each caller**: `march(lay, inputs, **SETTINGS)` becomes
  `march(lay, inputs, FlowSettings(**SETTINGS))`; the tests of refused settings of
  `tests/solver/test_march.py` move to `tests/solver/test_step.py` (owner `FlowSettings`);
  `sim/config.py` and the tests import the moved names from `step.py`;
  `Simulator.prescribed` makes one `FlowSettings`; `captive_solve` uses `straight_step_wake`.

- [ ] **Step 5: Run the tests and the proof**

Run: `pixi run test`, `pixi run lint`, `pixi run typecheck`. Expected: all pass, output clean.
Run the proof probe with the output `proof/task2.pkl`.
Expected: `24 cases, 334 fields, 0 different`.

- [ ] **Step 6: Commit**

```bash
git add src/hydrosandbox/solver/reference src/hydrosandbox/sim scripts/validate_stage2a.py tests
git commit -m "Reference step function and state record: step(layout, settings, state, inputs) with FlowSettings, FlowState (copy, written only when the step is done), StepInput; march is a loop over step and goes on from a state (two-part march bit-equal); phases move to step.py; proof 24 cases 334 fields 0 different"
```

---

### Task 3: The lean of a welded end, the export of `Junction`, small corrections

**Files:**
- Modify: `src/hydrosandbox/mesh/junctions.py` (`Junction`, `snap_junction_ends`)
- Modify: `src/hydrosandbox/mesh/mesh.py:172` (the junction text of the gate report)
- Modify: `src/hydrosandbox/__init__.py` (export `Junction`), then
  `pixi run python scripts/interface_summary.py` for `docs/interface.md`
- Modify: `scripts/validate_stage2a.py` (help text of `--page` in the module docstring and in
  the argument parser; docstring of `_ratio_text`)
- Modify: `tests/solver/test_junction_loads.py` (about lines 139 and 157), `README.md`
- Test: `tests/mesh/test_junction_snap.py`, `tests/mesh/test_gates.py`

**Interfaces:**
- Produces: `Junction(part, end, other, line, moved_m, lean_rad)`; `hs.Junction`.

Rules (design 19.25, decisions 9 and 10):
- `lean_rad`: the largest angle, over the nodes `j` of the end row, between
  `built[end, j] - built[hard, j]` and `built[end, j] + step[j] - built[hard, j]`. `hard` is the
  row of the nearest hard point of the strip layout: the first row from the end whose share of
  `_share` is 0. `built` is the lattice before the snap, `step` the move of the end nodes. No
  limit, no gate, no health line.
- The junction text: `"<part> end <e> on <other> line <l>, moved <m> mm, lean <d> deg"` with
  `<d>` as `f"{math.degrees(lean_rad):.2f}"`.
- `--page`: the help must say that the page is made from the record file and that item 13f
  reads the step ratios of 20 T meshes that the code makes. `_ratio_text`: the docstring names
  the speed range that the code reads.
- `tests/solver/test_junction_loads.py`: two blank lines between functions; the assertion with
  `not np.allclose(..., atol=0.0)` states the least difference that it needs (use
  `np.max(np.abs(a - b)) > <value>` with the value that the code gives today, rounded down to
  one digit).
- `README.md`: the junction text example gets the lean; the paragraph near line 520 has one
  line that ends early (reflow it); no non-table line over 100 characters.

- [ ] **Step 1: Write the failing tests** in `tests/mesh/test_junction_snap.py`

```python
def test_a_strut_that_gets_longer_has_no_lean():
    # The flat T with the strut 2 mm short of the foil (strut_end_z_m=0.448): the foot moves
    # 2 mm along the span of the strut.
    _, mesh = tee(0.002)
    (record,) = mesh.junctions
    assert record.moved_m == pytest.approx(0.002)
    assert record.lean_rad == pytest.approx(0.0, abs=1e-12)


def test_a_strut_beside_the_node_line_leans_by_its_side_move_over_its_last_segment():
    # The strut at y = 1 mm: the weld moves the foot 1 mm to the node line of the foil at y = 0.
    # The strut has one segment of 0.45 m (hard points at its two ends only).
    _, mesh = tee(0.0, strut_y_m=0.001)
    (record,) = mesh.junctions
    assert record.moved_m == pytest.approx(0.001)
    assert record.lean_rad == pytest.approx(math.atan2(0.001, 0.45), rel=1e-6)


def test_the_lean_is_in_the_text_of_the_gate_report():
    _, mesh = reference()
    lines = mesh.report.table().splitlines()
    assert lines[-1] == "junction: rudder end 1 on elevator line 8, moved 0.000 mm, lean 0.00 deg"
    assert lines[-2].startswith("junction: front_strut end 1 on front_foil line 8, moved 4.340 mm, lean ")


def test_junction_is_a_public_name():
    _, mesh = reference()
    assert hs.Junction is type(mesh.junctions[0])
```

(`tee` and `reference` are of `tests/helpers.py`; the file imports them.) Update the two tests
that hold the old text (`tests/mesh/test_junction_snap.py:269`, `tests/mesh/test_gates.py:170`).

- [ ] **Step 2: Run them to make sure they fail**

Run: `pixi run pytest tests/mesh/test_junction_snap.py -q`
Expected: FAIL, `Junction` has no attribute `lean_rad`.

- [ ] **Step 3: Implement** `lean_rad`, the text, the export, the interface summary, and the
  small corrections.

- [ ] **Step 4: Run the tests**

Run: `pixi run test`, `pixi run lint`, `pixi run typecheck`. Expected: all pass, output clean.
Run: `pixi run validate-2a --page`, then `git diff --stat docs/validation`.
Expected: no change of `stage2a.json`; `stage2a.md` changes only if the page holds a junction
text (report what changed).

- [ ] **Step 5: Commit**

```bash
git add src/hydrosandbox/mesh src/hydrosandbox/__init__.py docs/interface.md scripts/validate_stage2a.py tests README.md
git commit -m "Junction.lean_rad (a value in the gate report, no limit: reference boat front strut <d> deg), Junction exported; --page help and _ratio_text docstring say what the page reads; test style"
```

---

### Task 4: Results, documents and the final proof

**Files:**
- Modify: `docs/superpowers/specs/2026-11-19-simulator-design.md` (add section 19.26 after
  19.25; nothing before it changes)
- Modify: `README.md` (the part on the reference solver: the step, the state, the march that
  goes on)
- Modify: `src/hydrosandbox/solver/reference/__init__.py` if the phase table or the docstring
  still names something that moved

**Interfaces:**
- Consumes: everything of Tasks 1 to 3.

- [ ] **Step 1: Run the final proof and the suites, one time each**

Run the proof probe with the output `proof/final.pkl`.
Expected: `24 cases, 334 fields, 0 different`.
Run: `pixi run test`, `pixi run lint`, `pixi run typecheck`, `pixi run test-validation` (about 6
minutes, wait in the foreground), `pixi run test-cad` (about 2 minutes).
Expected: all pass. `git diff 83a598e -- docs/validation/stage2a.json tests/validation/data` is
empty.

- [ ] **Step 2: Measure the cost of the step function**

Run a march of 200 steps of the reference boat (default plan, surge 6 m/s, sway 0.5 m/s) on
`83a598e` (a `git worktree` in the scratch folder, removed after the run) and on the last
commit, three times each: the mean wall time of one step from `Result.step_time_s`. Report the
six values. No limit: the value goes into 19.26.

- [ ] **Step 3: Write section 19.26** "Results of 19.25 (2026-11-24)": what was built (the
  records and functions with their modules), the proof line, the test counts, the step time of
  Step 2, each difference from 19.25 (with its reason), what is not done. Update the README.

- [ ] **Step 4: Check the documents**

Run: `git diff 83a598e -- docs/superpowers/specs/2026-11-19-simulator-design.md | grep '^@@'`
Expected: hunks only after the heading of 19.25 as committed before Task 1.
Run: `pixi run test` (the README code runs as a test). Expected: pass.

- [ ] **Step 5: Commit**

```bash
git add docs/superpowers/specs/2026-11-19-simulator-design.md README.md src/hydrosandbox/solver/reference/__init__.py
git commit -m "Design 19.26 and README: results of the step function (proof 24 cases 334 fields 0 different, record unchanged, step time <a> ms against <b> ms at 83a598e)"
```
