# A March in a Sea (plan B of stage 6) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** `hs.Prescribed(..., sea=, heading_deg=)` runs on the two engines: the water velocity of
the sea is in the flow at the lattice and at the wake, and the free surface is the wave plane
(or the calm plane, a setting). The checks K1 (device), K6, B0, E1, P1, P2 and P3 run.

**Architecture:** The host makes, for each step, a frame (place, attitude, time), a plane fitted
to the sea, and a table of harmonic rows in body axes. The reference engine reads the sea with
the formula of `hs.Sea` (fp64, the oracle). The Warp engine reads the rows in a second captured
graph that is made at the first step with a sea; the graph of a step with no sea, and the bits of
its kernels, do not change. The plane goes in as the pose that the engines have today.

**Tech Stack:** Python 3.14, NumPy 2.5 (no SciPy), Warp 1.19 (only in `solver/device/`), pytest
through `pixi run`.

**Spec:** `docs/superpowers/specs/2026-12-11-sea-design.md` (sections 5.1 to 5.3, 5.5, 6.3, 6.4,
7, 8; decisions D1, D2, D3, D5 approved by Denis on 2026-12-12). Plan A (the sea on the host) is
built and merged (section 13 of the spec). **Plan C** (the free flight in a sea, the host loads
in the sea, the outputs of `advance`, checks F1, F2, S1, S2, the changes of the main design) is
written when this plan is built. Studies of the code for this plan, with file and line:
`~/claude-scratch/2026-12-12/sea-engines-plan/recon-host.md` and `recon-device.md`. Two measured
studies: `spike/plane_holds_results.txt` and `spike/kernel_bits_results.txt` (same folder).

## Global Constraints

- New code says **sea**, not "wave" or "waves", for the incident waves. "Wave part" and "wave
  plane" are terms of the spec and stay.
- Layers (`tests/test_import_boundary.py`): `sea` (1) imports layer 0 and NumPy only. `case` (2),
  `mesh` (2), `solver` (3), `sim` (4) may import `sea`. `solver` does not import `case`. Only the
  modules of `solver/device/` import `warp`.
- Axes: NED for the world, body FSD for the craft. The height of the sea `eta` is positive up.
  `toward_rad` is where a component goes, from north, positive to the east. A heading is the
  compass direction of the body x axis: the yaw from north, positive to the east.
- **With no sea nothing changes.** The identity of a case with no sea, each baseline key, the
  launch counts and the digests of `tests/solver/device/test_image_twin.py`
  (`NONE_LAUNCHES`, `NONE_DIGESTS`) stay as they are. No constant of a guard test and no stored
  key is changed in this plan. If one of them fails: STOP and report to the controller.
- **A kernel that is in the graph of a step with no sea keeps its bits.** MEASURED
  (`spike/kernel_bits_results.txt`): a run-time `if` around a sea term in `strip_drag` and
  `strip_factors` changed the stored keys `sim/warp/viscous/...` of `saved_minipoc`. Two kernels
  from one source keep them: the kernel is defined inside `def _make_<name>(SEA: bool)` with
  `@wp.kernel(module="unique")` and the sea term under `if wp.static(SEA):`; then
  `<name> = _make_<name>(False)` and `<name>_sea = _make_<name>(True)`. MEASURED for the four
  kernels of Task 5 (`wake_shift`, `strip_factors`, `ring_lift`, `strip_drag`) with `SEA` False:
  the two guards below pass (patch `spike/static_factory_four.diff`, a model, not the code to
  copy). NOT measured: a launch of a kernel with `SEA` True. The guards, after each change of
  a kernel: `pixi run pytest tests/solver/device/test_image_twin.py -q -k none_graph` (3 s) and
  `pixi run pytest tests/baseline/test_typed_crafts.py -q -k warp_flight` (6 tests, 40 s).
- Only `_velocity_kernels.py` has the Warp option `fast_math`. The sea kernels are in modules
  with the default options (IEEE `cos`, `sin`, `exp`): the twin bands need them.
- The rules of the device graph stay (`solver/device/step.py:128-146`): no allocation in a
  graph, a fixed order in each sum (no atomic add of a float), no launch size and no launch
  argument that reads a device value, array sizes fixed at the build.
- Each equation and each rule has its source in a comment (the cite key and the section, as the
  spec gives it). A rule with no source says "designer" and why. Do not add physics that the
  spec does not have.
- A refusal is `InvalidDefinition` made with `_checks.refused(owner, problem, site, **data)`;
  the site is `caller_site()`. A fault of the code (not of the input) is `ValueError`.
- Units are in the names (`_m`, `_s`, `_rad`, `_deg`, `_rads`, `_ms`).
- A band is written in the test before the run. A band that fails is reported to the
  controller; it is not changed and the code is not tuned to it.
- Tests: the focused tests of the task, plus the guard set of each task. Do NOT run
  `pixi run test`, `pixi run test-all` or the whole `tests/` folder: the controller runs the whole
  tier one time at the end. No new test above 10 s in the default tier; a longer one gets the
  mark `validation_slow`.
- GPU: one GPU job at a time. A heavy job runs under
  `systemd-run --user --scope -q -p MemoryMax=16G -p MemorySwapMax=0`.
- A test of this plan gives the names, the values and the assertions. The implementer adds the
  imports and the calls of the helpers of the test folder that it names, and may wrap lines.
  No value and no assertion changes.
- Commits: one line, facts and numbers, no co-author line. Stage by path. No amend, no push.
- Do NOT run `ruff format` on a folder. Lint and typecheck: on the files of the task.

## Review Focus

1. **A sea with more components than the device table holds (1024).** Expected: a refusal that
   gives the count and the limit, before a step runs. Test in Task 6.
2. **A march with a sea and `free_surface="none"`, and no start height.** Expected: a refusal
   that says that a sea needs the height (the decay needs the depth). Test in Task 6.
3. **A fit of the plane when the points do not fix a slope** (one point; points on one line).
   Expected: a level plane in the direction that is not fixed, no NaN, no warning. Test in Task 1.
4. **A long march: the phase far from the start** (a place of 4 km, a time of 1000 s) in fp32.
   Expected: the device velocity is in the 1e-5 band of the host value, because the host reduces
   the phase in fp64. Test in Task 4.
5. **A gust and a sea in one case, or a heading with no sea.** Expected: a refusal with the
   reason. Test in Task 2.

## File Structure

| File | Task | Responsibility |
|---|---|---|
| `src/hydrosandbox/sea/frame.py` (new) | 1 | `SeaFrame`, `Plane`, the rows, the host evaluators in body axes, the fit of the plane |
| `src/hydrosandbox/sea/sea.py` | 1 | private evaluators with no checks (`_height`, `_velocity`) |
| `src/hydrosandbox/mesh/solve.py`, `project/document.py` | 2 | `Solve.sea_surface`; the document of a `Sea` |
| `src/hydrosandbox/case/cases.py` | 2 | `Prescribed(sea=, heading_deg=)`; `Captive` refuses a sea |
| `src/hydrosandbox/sim/simulator.py` | 2, 6 | `trim_problem` refuses a sea; the march in a sea |
| `src/hydrosandbox/solver/sea_step.py` (new) | 3 | `SeaStep`: what an engine gets for one step; the fit points; `sea_steps` |
| `src/hydrosandbox/solver/reference/step.py`, `march.py` | 3 | the sea in the reference step |
| `src/hydrosandbox/solver/device/sea.py`, `_sea_kernels.py` (new) | 4 | the rows on the device, the sum at points |
| `src/hydrosandbox/solver/device/step.py`, `geometry.py`, `wake.py`, `lift.py`, `drag.py` and their kernel files | 5 | the second graph; the kernels with a sea term |
| `src/hydrosandbox/sim/engines.py` | 6 | `prescribed(..., seas=)` on the two engines; `SEA_ROW_LIMIT` |
| `src/hydrosandbox/case/result.py` | 7 | `Result.sea`, the kept arrays, the health lines of a sea |
| `tests/sea/test_frame.py`, `tests/case/test_sea_case.py`, `tests/solver/test_sea_step.py`, `tests/solver/device/test_sea*.py`, `tests/sim/test_sea_march.py` | 1 to 7 | the focused tests |
| `tests/validation/test_sea_engines.py`, `test_sea_bands.py`, `test_sea_record.py`, `tests/validation/data/walree1999_fig533.json` | 8, 9, 10 | E1, P1, P2, P3 |
| `scripts/validate_sea.py`, `docs/validation/sea.json`, `docs/validation/sea.md` | 10 | the validation record |
| `docs/make-a-sea.md`, `docs/interface.md`, `README.md` | 11 | the guide |

---

### Task 1: The frame, the rows and the plane on the host

**Files:**
- Create: `src/hydrosandbox/sea/frame.py`
- Modify: `src/hydrosandbox/sea/sea.py` (private evaluators), `src/hydrosandbox/sea/__init__.py`
- Test: `tests/sea/test_frame.py`

**Interfaces:**
- Consumes: `hs.Sea` (fields `amplitude_m`, `omega_rads`, `toward_rad`, `phase_rad`;
  `height_m(points_ne, time_s)`, `velocity_ms(points_ne, depth_m, time_s)`), `G_MS2` of
  `sea/spectrum.py`.
- Produces (all in `hydrosandbox.sea.frame`, exported by `hydrosandbox.sea`):

```python
ROW_VALUES = 12
# One row: the wave vector in body axes (3, rad/m); the phase at the body origin (1, rad, in
# [0, 2 pi)); the decay rate (1, 1/m); the velocity amplitude of the cosine in body axes
# (3, m/s); the velocity amplitude of the sine in body axes (3, m/s); the height amplitude (1, m).
# Nothing in a row assumes the linear relation between its values (spec 6.4).

class SeaFrame(NamedTuple):
    position_ned: NDArray[np.float64]   # (3,) the body origin, m
    rotation: NDArray[np.float64]       # (3, 3) body to NED
    time_s: float

class Plane(NamedTuple):
    z0_m: float                         # the depth of the body origin below the plane, m
    down: NDArray[np.float64]           # (3,) the unit normal in body axes, into the water
    miss_m: float                       # the largest |sea height - plane| at the fit points, m
    height_m: NDArray[np.float64]       # (P,) the sea height at the fit points (read-only)

def rows(sea: Sea, frame: SeaFrame) -> NDArray[np.float64]                       # (N, ROW_VALUES)
def row_velocity(table, points_body, depth_m) -> NDArray[np.float64]             # (P, 3) body axes
def row_height(table, points_body) -> NDArray[np.float64]                        # (P,)
def velocity_body(sea, frame, points_body, depth_m) -> NDArray[np.float64]       # (P, 3) body axes
def height_at(sea, frame, points_body) -> NDArray[np.float64]                    # (P,)
def fit_plane(sea, frame, points_body, weights) -> Plane
def calm_plane(sea, frame, points_body) -> Plane
```

These functions do no check of their arguments (internal; the callers are the engines). In
`Sea`, `height_m` and `velocity_ms` keep their checks and call two new private methods
`_height(points_ne, time_s)` and `_velocity(points_ne, depth_m, time_s)` that hold the formulas
and work in blocks of at most 4096 points (a march asks at up to 50 000 wake corners; the
arrays are P by N). Each sum over the components is `np.sum(..., axis=1)` of a (P, N) array, as
`height_m` has it today, so the value at a point does not depend on the block.

The rules (spec 5.1, 6.4, 7; SOURCE `walree1999` eq. 4.23 to 4.25):

- A body point `p` is at the NED place `X = position_ned + rotation @ p`.
- `velocity_body` = `rotation.T @ sea._velocity(X[:, :2], depth_m, time_s)`.
  `height_at` = `sea._height(X[:, :2], time_s)`. These are the oracle: they do not use the rows.
- A row of component i (amplitude a, frequency w, direction chi, phase eps; `k = w^2 / G_MS2`):
  wave vector `rotation.T @ (k cos chi, k sin chi, 0)`; phase
  `(k (x0 cos chi + y0 sin chi) - w t + eps) mod 2 pi` with `(x0, y0)` the horizontal place of
  the body origin, made in fp64 (spec 7: "reduced modulo 2 pi, as the gust does today"); decay
  rate `k`; cosine amplitude `a w rotation.T @ (cos chi, sin chi, 0)`; sine amplitude
  `a w rotation.T @ (0, 0, -1)`; height amplitude `a`.
- `row_velocity`: `sum_i exp(-decay_i * depth) * (cosine_i cos(psi_i) + sine_i sin(psi_i))` with
  `psi_i = wave_i . p + phase_i`. `row_height`: `sum_i height_i cos(psi_i)`.
- `depth_m` is given by the caller (a number or (P,)); a value below 0 is read as 0.
- `fit_plane` (spec 5.3; the fit is of the designer): with `X_i` the NED places of the fit
  points, `eta_i = height_at(...)`, `c` the weighted mean of the horizontal places: the weighted
  least-squares solution `(level, s_n, s_e)` of `level + s . (X_h,i - c) = eta_i`, with
  `np.linalg.lstsq` on the rows scaled by `sqrt(weight)` (the answer of the smallest slope when
  the points do not fix a slope). The plane goes through `X0 = (c_n, c_e, -level)` with the NED
  normal `n = (s_n, s_e, 1) / sqrt(1 + s_n^2 + s_e^2)`. `z0_m = n . (position_ned - X0)`,
  `down = rotation.T @ n`, `miss_m = max_i |level + s . (X_h,i - c) - eta_i|`.
- `calm_plane`: `z0_m = position_ned[2]`, `down = rotation.T @ (0, 0, 1)`,
  `miss_m = max_i |eta_i|` (how far the calm plane is from the sea at the fit points).
- The two plane functions call `height_at` one time and give its values in `Plane.height_m`
  (Task 7 reads them; the sea is not summed a second time).

- [ ] **Step 1: Write the failing tests**

```python
SEA = hs.Sea.of(hs.WindSea(1.5, 5.5, from_deg=60.0), hs.Swell(0.6, 8.0, from_deg=110.0), seed=1)
FRAME = SeaFrame(np.array([3912.37, -55.1, 0.8]), rotation(quaternion(0.1, -0.05, 2.0)), 1000.0)
# `rotation`, `quaternion(roll, pitch, yaw)`: import them from `hydrosandbox.sim.body` (a test may
# import a higher layer; the module `sea/frame.py` may not).
POINTS = np.random.Generator(np.random.PCG64(7)).uniform(-2.0, 2.0, (40, 3))
DEPTH = np.linspace(0.0, 3.0, 40)


def test_k6_the_rows_give_the_water_velocity_of_the_host_function():
    table = rows(SEA, FRAME)
    assert table.shape == (450, ROW_VALUES)
    assert np.all((table[:, 3] >= 0.0) & (table[:, 3] < 2.0 * np.pi))
    want = velocity_body(SEA, FRAME, POINTS, DEPTH)
    scale = np.max(np.abs(want))
    assert np.max(np.abs(row_velocity(table, POINTS, DEPTH) - want)) <= 1e-9 * scale


def test_the_rows_give_the_height_of_the_host_function():
    assert row_height(rows(SEA, FRAME), POINTS) == pytest.approx(
        height_at(SEA, FRAME, POINTS), rel=1e-9, abs=1e-9)


def test_velocity_body_is_the_ned_velocity_turned_to_body_axes():
    ned = FRAME.position_ned + POINTS @ FRAME.rotation.T
    want = SEA.velocity_ms(ned[:, :2], DEPTH, FRAME.time_s) @ FRAME.rotation
    assert velocity_body(SEA, FRAME, POINTS, DEPTH) == pytest.approx(want, rel=1e-12, abs=1e-14)


def test_the_same_sea_from_another_place_and_yaw():
    # One fixed NED point, seen from two frames: the same NED velocity.
    world = np.array([[10.0, -4.0, 1.5]])
    found = []
    for position, yaw in (((0.0, 0.0, 0.0), 0.0), ((7.0, 3.0, 0.4), 1.3)):
        turn = rotation(quaternion(0.0, 0.0, yaw))
        frame = SeaFrame(np.array(position), turn, 12.5)
        body = (world - frame.position_ned) @ turn
        found.append(row_velocity(rows(SEA, frame), body, 1.5) @ turn.T)
    assert found[0] == pytest.approx(found[1], rel=1e-9, abs=1e-12)


def test_a_depth_below_zero_is_read_as_zero():
    table = rows(SEA, FRAME)
    assert np.array_equal(row_velocity(table, POINTS, -1.0), row_velocity(table, POINTS, 0.0))


LONG = hs.Sea.regular(height_m=0.2, period_s=12.0, from_deg=0.0)     # length 225 m


def test_the_plane_of_a_long_sea_is_the_local_sea():
    square = np.array([[1.0, 1.0, 0.0], [1.0, -1.0, 0.0], [-1.0, 1.0, 0.0], [-1.0, -1.0, 0.0]])
    frame = SeaFrame(np.zeros(3), np.eye(3), 2.0)
    plane = fit_plane(LONG, frame, square, np.ones(4))
    assert plane.miss_m <= 1e-4
    assert np.linalg.norm(plane.down) == pytest.approx(1.0, abs=1e-12)
    # the depth of each fit point below the plane is its depth below the local sea height
    eta = height_at(LONG, frame, square)
    assert plane.z0_m + square @ plane.down == pytest.approx(eta, abs=2e-4)


def test_one_point_gives_a_level_plane():
    frame = SeaFrame(np.array([5.0, 0.0, -0.3]), np.eye(3), 1.0)
    plane = fit_plane(SEA, frame, np.array([[0.5, 0.0, 0.2]]), np.ones(1))
    assert plane.down == pytest.approx(np.array([0.0, 0.0, 1.0]), abs=1e-12)
    assert plane.miss_m == pytest.approx(0.0, abs=1e-12)
    eta = float(height_at(SEA, frame, np.array([[0.5, 0.0, 0.2]]))[0])
    assert plane.z0_m == pytest.approx(-0.3 + eta, abs=1e-12)


def test_points_on_one_line_give_no_slope_across_the_line():
    line = np.column_stack((np.zeros(9), np.linspace(-2.0, 2.0, 9), np.zeros(9)))   # along east
    plane = fit_plane(SEA, SeaFrame(np.zeros(3), np.eye(3), 3.0), line, np.ones(9))
    assert plane.down[0] == pytest.approx(0.0, abs=1e-12)      # no slope along north
    assert np.all(np.isfinite(plane.down)) and np.isfinite(plane.z0_m)


def test_the_weights_of_the_fit():
    points = np.array([[1.0, 0.0, 0.0], [-1.0, 0.0, 0.0], [0.0, 30.0, 0.0]])
    frame = SeaFrame(np.zeros(3), np.eye(3), 0.5)
    two = fit_plane(SEA, frame, points[:2], np.ones(2))
    assert fit_plane(SEA, frame, points, np.array([1.0, 1.0, 0.0])).z0_m == pytest.approx(
        two.z0_m, abs=1e-12)


def test_the_calm_plane():
    frame = SeaFrame(np.array([0.0, 0.0, -0.15]), rotation(quaternion(0.0, -0.05, 0.7)), 4.0)
    plane = calm_plane(SEA, frame, POINTS)
    assert plane.z0_m == -0.15
    assert plane.down == pytest.approx(frame.rotation.T @ np.array([0.0, 0.0, 1.0]))
    assert plane.miss_m == pytest.approx(np.max(np.abs(height_at(SEA, frame, POINTS))))


def test_the_blocks_of_the_private_functions_give_the_values_of_one_block():
    points = np.random.Generator(np.random.PCG64(3)).uniform(-50.0, 50.0, (9000, 2))
    whole = SEA._velocity(points, 1.0, 3.0)
    assert whole.shape == (9000, 3)
    assert whole[:10] == pytest.approx(SEA._velocity(points[:10], 1.0, 3.0), rel=1e-13, abs=1e-15)
    assert whole[-10:] == pytest.approx(SEA.velocity_ms(points[-10:], 1.0, 3.0), rel=1e-13, abs=1e-15)
    assert SEA._height(points, 3.0)[-5:] == pytest.approx(SEA.height_m(points[-5:], 3.0), rel=1e-13)


def test_a_plane_holds_the_sea_height_at_its_fit_points():
    frame = SeaFrame(np.zeros(3), np.eye(3), 2.0)
    for plane in (fit_plane(SEA, frame, POINTS, np.ones(40)), calm_plane(SEA, frame, POINTS)):
        assert np.array_equal(plane.height_m, height_at(SEA, frame, POINTS))
        assert not plane.height_m.flags.writeable
```

- [ ] **Step 2: Run them, see them fail**

Run: `pixi run pytest tests/sea/test_frame.py -q`
Expected: FAIL (no module `hydrosandbox.sea.frame`).

- [ ] **Step 3: Write `sea/frame.py` and the private evaluators of `Sea`**

The rules above fix each value. Keep the digest pin of `tests/sea/test_sea.py`
(`ddee1c389f2e01ca`) and each existing test of `tests/sea` green: the public `height_m` and
`velocity_ms` give the same values as before.

- [ ] **Step 4: Run the tests**

Run: `pixi run pytest tests/sea tests/test_import_boundary.py -q`
Expected: PASS. Then `pixi run pytest tests/test_readme.py -q -k "interface or public_surface"`
after `pixi run python scripts/interface_summary.py` (the new names are in `docs/interface.md`).

- [ ] **Step 5: Commit**

`git add src/hydrosandbox/sea tests/sea/test_frame.py docs/interface.md` and commit with one
line (the counts of the tests, the largest K6 difference measured).

---

### Task 2: The setting, the case and the document of a sea

**Files:**
- Modify: `src/hydrosandbox/mesh/solve.py` (`Solve.sea_surface`), `src/hydrosandbox/project/document.py` (`_RECORDS`, `_LEFT_OUT`, the document of `Sea`), `src/hydrosandbox/case/cases.py` (`Prescribed`, `Captive`), `src/hydrosandbox/sim/simulator.py` (`trim_problem`)
- Test: `tests/case/test_sea_case.py` (new), `tests/mesh/test_solve.py` (the `sea_surface` test), `tests/sim/test_trim_problem.py` (one test)

**Interfaces:**
- Consumes: `hs.Sea` (`from_table`, the four arrays, `depth_m`, `digest`).
- Produces:
  - `SEA_SURFACES = ("plane", "calm")`; `Solve.sea_surface: Literal["plane", "calm"] = "plane"`.
    The name is in `_FLOW_FIELDS` and in the `optional` names of `Solve._layer_id`, and in
    `document._LEFT_OUT[Solve]`: at its default it is not in the document and the flow id of
    each solve of today does not change (the pattern of `solid_cuts` and of `SURFACE_FIELDS`,
    `recon-host.md` section 7). No `_ABSENT` entry.
  - `Prescribed.sea: Sea | None = None`, `Prescribed.heading_deg: float = 0.0`, keyword
    arguments of `__init__` after `gust`. Both names go in `document._LEFT_OUT[Prescribed]`.
  - The document of a `Sea`: `{"type": "Sea", "amplitude_m": [...], "omega_rads": [...],
    "toward_rad": [...], "phase_rad": [...], "depth_m": <number or null>}`, each number at full
    precision (`repr` of the fp64). Reading it gives `Sea.from_table(..., depth_m=...)`: the same
    digest. The recipe (`systems`, `seed`, `factor`, `note`) is not in the document.
  - Refusals (owner `"Prescribed"`): `sea` that is not a `Sea`; a `gust` and a `sea` in one case
    ("a case takes a gust or a sea, not both"); `heading_deg` that is not 0 with no sea
    ("heading_deg has an effect only with a sea"); `heading_deg` outside [-360, 360] or not
    finite. A rate with a sea is NOT refused (the rows are made at each step).
  - `Captive(..., sea=...)` and `Simulator.trim_problem(..., sea=...)` take the keyword `sea`
    only to refuse a value that is not None: "a sea changes with time, and a captive case (a
    trim) is a steady solve; use hs.Prescribed(..., sea=...)" (spec 6.3).

- [ ] **Step 1: Write the failing tests**

```python
SEA = hs.Sea.regular(height_m=0.1, period_s=2.5, from_deg=0.0)
MOTION = {hs.flight.surge: 6.0}


def test_a_case_with_no_sea_keeps_its_document_and_its_identity():
    case = hs.Prescribed(MOTION, duration_s=1.0)
    document = to_document(case)
    assert "sea" not in document and "heading_deg" not in document
    assert sorted(document) == ["angles", "declared_at", "duration_s", "format", "gust", "motion",
                                "type"]
    assert identity(document) == "1ad7b4f691baa8f9"       # the value on `main` fe8b2be


def test_a_case_with_a_sea_goes_through_its_document():
    case = hs.Prescribed(MOTION, duration_s=1.0, sea=SEA, heading_deg=45.0,
                         pose={hs.flight.height: -1.0})
    back = from_document(to_document(case))
    assert back.sea == SEA and back.sea.digest == SEA.digest
    assert back.heading_deg == 45.0
    assert identity(to_document(back)) == identity(to_document(case))
    other = hs.Prescribed(MOTION, duration_s=1.0, sea=SEA.scaled(2.0), heading_deg=45.0,
                          pose={hs.flight.height: -1.0})
    assert identity(to_document(other)) != identity(to_document(case))


def test_the_document_of_a_sea_holds_the_table_and_the_depth():
    sea = hs.Sea.jonswap(significant_height_m=0.2, peak_period_s=2.5, from_deg=60.0, seed=1,
                         depth_m=25.0)
    back = from_document(to_document(sea))
    assert back == sea and back.depth_m == 25.0
    for name in ("amplitude_m", "omega_rads", "toward_rad", "phase_rad"):
        assert np.array_equal(getattr(back, name), getattr(sea, name))


@pytest.mark.parametrize("fields, word", [
    ({"sea": 3.0}, "sea"),
    ({"sea": SEA, "gust": hs.SineGust((0.0, 0.0, 0.1), 2.0)}, "not both"),
    ({"heading_deg": 10.0}, "only with a sea"),
    ({"sea": SEA, "heading_deg": 400.0}, "heading_deg"),
    ({"sea": SEA, "heading_deg": float("nan")}, "heading_deg"),
])
def test_refusals_of_a_prescribed_case(fields, word):
    with pytest.raises(hs.InvalidDefinition, match=word):
        hs.Prescribed(MOTION, duration_s=1.0, **fields)


def test_a_rate_with_a_sea_is_taken():
    hs.Prescribed({hs.flight.surge: 6.0, hs.flight.yaw_rate: 0.1}, duration_s=1.0, sea=SEA)


def test_a_captive_case_refuses_a_sea():
    with pytest.raises(hs.InvalidDefinition, match="steady solve.*hs.Prescribed"):
        hs.Captive(MOTION, sea=SEA)
    hs.Captive(MOTION, sea=None)


def test_sea_surface_is_a_flow_setting_with_no_trace_at_its_default():
    base = hs.Solve(dt_s=0.005, reference_speed_ms=6.0, speed_range_ms=(4.0, 10.0))
    assert base.sea_surface == "plane"
    assert "sea_surface" not in to_document(base)
    assert base.flow_id == "e56533e89fd54e74"             # the value on `main` fe8b2be
    calm = base.with_(sea_surface="calm")
    assert calm.flow_id != base.flow_id
    assert calm.mesh_id == base.mesh_id and calm.viscous_id == base.viscous_id
    assert from_document(to_document(calm)).sea_surface == "calm"
    with pytest.raises(hs.InvalidDefinition, match="sea_surface"):
        hs.Solve(sea_surface="wave")
```

And in `tests/sim/test_trim_problem.py`, one test with the simulator fixture and the call form
of the first test of that file: the same call with `sea=SEA` added raises `InvalidDefinition`
with "steady solve"; with `sea=None` it gives the result of the call with no `sea`.

- [ ] **Step 2: Run them, see them fail.** `pixi run pytest tests/case/test_sea_case.py -q`: FAIL
  (`Prescribed` has no `sea`).

- [ ] **Step 3: Write the code.** `_value` of `project/document.py` has no branch for an array:
  give `Sea` an explicit `to_document` / `from_document` pair in the form of the other records
  of `_RECORDS` (`SineGust` is the model). `sea` has no import of `project` (layer 1): the pair
  lives in `project/document.py`.

- [ ] **Step 4: Run the tests and the guards**

Run: `pixi run pytest tests/case tests/mesh/test_solve.py tests/project/test_document.py
tests/sim/test_trim_problem.py tests/test_import_boundary.py -q`, then the test file of
`tests/baseline` that checks the frozen keys with no engine run (find it with
`command grep -ln "frozen" tests/baseline/*.py`).
Expected: PASS, with no change of a stored value.

- [ ] **Step 5: Commit** (one line).

---

### Task 3: The sea in the reference step

**Files:**
- Create: `src/hydrosandbox/solver/sea_step.py`
- Modify: `src/hydrosandbox/solver/reference/step.py` (`FlowSettings`, `StepInput`, `_onset_at`, `wake_advance`, `march_wake`), `src/hydrosandbox/solver/reference/march.py` (`MarchInput`, `march`)
- Test: `tests/solver/test_sea_step.py` (new, beside `tests/solver/test_step_wake.py`)

**Interfaces:**
- Consumes: `sea.frame` of Task 1; `Pose`, `depth` of `solver/surface.py`; `Layout`
  (`strip_point`, `strip_chord_m`, `strip_width_m`).
- Produces:

```python
# solver/sea_step.py
FIT_POINTS = 48      # the most fit points of the plane (designer; the cost of the host fit)

@dataclass(frozen=True, eq=False)
class SeaStep:
    """The sea of one flow step: the sea, the frame of the body at the time of the step, the
    plane of the decay depth as a pose (the wave plane or the calm plane, spec 5.3), and the
    record of the fit (None when the caller gives a plane of its own)."""
    sea: Sea
    frame: SeaFrame
    plane: Pose
    fit: Plane | None = None

def water_velocity(step: SeaStep, points_body: NDArray[np.float64]) -> NDArray[np.float64]:
    """The water velocity of the sea at body points (..., 3), in body axes, the same shape:
    `velocity_body` with the depth `max(0, depth(step.plane, points))`."""

def fit_points(layout: Layout) -> tuple[NDArray[np.float64], NDArray[np.float64]]:
    """The fit points of the plane (P, 3) in body axes and their weights (P,)."""

def sea_steps(sea: Sea, frames: Sequence[SeaFrame], points: NDArray[np.float64],
              weights: NDArray[np.float64], sea_surface: str) -> tuple[SeaStep, ...]:
    """One `SeaStep` for each frame: `fit_plane` for `"plane"`, `calm_plane` for `"calm"`,
    with `plane = Pose(fit.z0_m, fit.down)` and `fit` the `Plane`."""
```

  - `StepInput.sea: SeaStep | None = None` (after `pose`). `MarchInput.seas:
    tuple[SeaStep, ...] | None = None` (one for each step; after `poses`). `march` gives
    `seas[n]` to step n.
  - `FlowSettings.sea_moves_wake: bool = True` (the seam of check P3; reference engine only).
  - `wake_advance(wake_corners, nu, dt_s, sea: SeaStep | None = None)`.

The rules (spec 5.2, 5.3):

- `fit_points` (spec 11, "left to the builder"; designer): the strip points of the lifting
  parts at the rest geometry (`layout.strip_point`: all joint and flap angles 0) with the strip
  area `strip_chord_m * strip_width_m` as the weight. With more than `FIT_POINTS` strips: the
  strips `np.unique(np.round(np.linspace(0, S - 1, FIT_POINTS)).astype(int))`. MEASURED
  (`spike/plane_holds_results.txt`): a fit at the 224 strips of the MiniPOC with the public
  `Sea.height_m` cost 1.5 ms a step, half a flow step.
- The onset of the step, at each place where the step reads `onset_at` today (the strip points,
  the collocation points, the segment middles: `step.py` lines 999, 1013, 1114): plus
  `water_velocity(sea, points)`, added where the gust is added, in the same order
  (`body + water`). SOURCE `walree1999` section 4.3; `martin1967` eq. 15, 17a, 52.
- The wake: `wake_advance` with a sea gives
  `wake_corners + dt_s * (onset_of_body(nu, wake_corners) + water_velocity(sea, wake_corners))`.
  `march_wake` gives the sea of the step to its two calls (the rows of the state, line 823, and
  the start corners of the last step, line 838) when `settings.sea_moves_wake` is True, else
  None. SOURCE `walree1999` section 5.2, "Wake roll-up effect": "adding the wave orbital
  velocity components to the velocity components induced at the wake element corner points".
  One place for the fixed and the free wake: the free phase (`wake_free`) is not changed.
- Not in the sea (as the gust; stated limits, designer): the aft corners of rule D of the
  trailing-edge rings, and the patch.
- With `free_surface="none"` the step has no `pose`; the decay depth comes from `sea.plane`.
  With a free surface, `inputs.pose` and `inputs.sea.plane` are the same plane (the caller gives
  them so); the step does not check it.
- The time of the sea is `inputs.sea.frame.time_s`, not `steps_done * dt_s`.
- A sea and a gust in one step: `ValueError` (the case refuses it before).

- [ ] **Step 1: Write the failing tests**

```python
# imports: FlowSettings, FlowState, StepInput, StepOutput, step, wake_advance and the module
# itself (`step_module`, as tests/solver/test_step_wake.py imports it); small_reference_boat of
# tests/helpers.py; Pose, depth of solver.surface; SeaFrame, velocity_body of sea.frame.
SEA = hs.Sea.of(hs.WindSea(0.2, 2.5, from_deg=30.0, frequencies=4, directions=4), seed=3)
NU = np.array([6.0, 0.3, 0.2, 0.0, 0.0, 0.0])
DT = 0.005
CALM = Pose(0.4, np.array([0.0, 0.0, 1.0]))          # the body origin 0.4 m below calm water


def _lay():
    return small_reference_boat()[1]


def _settings(lay, **fields):
    # the settings of `_settings(lay, 3.0)` of tests/solver/test_step_wake.py (copy its body:
    # dt_s 0.005, wake length 3.0 m, density 1025.0, free_wake_m None), then
    return dataclasses.replace(base, **fields)


def _sea_step(n, sea=SEA, plane=CALM):
    place = np.array([NU[0] * n * DT, NU[1] * n * DT, plane.z0_m])
    return SeaStep(sea, SeaFrame(place, np.eye(3), n * DT), plane)


def test_water_velocity_uses_the_depth_below_the_plane_and_keeps_the_shape():
    step_3 = _sea_step(3)
    points = np.random.Generator(np.random.PCG64(1)).uniform(-1.0, 1.0, (5, 4, 3))
    flat = points.reshape(-1, 3)
    want = velocity_body(SEA, step_3.frame, flat, np.maximum(depth(CALM, flat), 0.0))
    assert water_velocity(step_3, points).shape == (5, 4, 3)
    assert np.array_equal(water_velocity(step_3, points), want.reshape(5, 4, 3))
    deep = SeaStep(SEA, step_3.frame, Pose(3.0, CALM.down))
    assert np.max(np.abs(water_velocity(deep, flat))) < np.max(np.abs(want))


def test_with_the_wake_seam_off_the_sea_is_a_gust_of_the_water_velocity():
    lay = _lay()
    settings = _settings(lay, sea_moves_wake=False)
    one, two = FlowState.start(lay), FlowState.start(lay)
    for n in range(4):
        sea = _sea_step(n)
        with_sea = step(lay, settings, one, StepInput(NU, {}, None, None, sea))
        with_gust = step(lay, settings, two, StepInput(
            NU, {}, lambda points, time_s, sea=sea: water_velocity(sea, points)))
        assert isinstance(with_sea, StepOutput) and isinstance(with_gust, StepOutput)
        assert np.allclose(with_sea.loads.part_wrench, with_gust.loads.part_wrench,
                           rtol=1e-12, atol=1e-12)
        assert np.allclose(with_sea.gamma, with_gust.gamma, rtol=1e-12, atol=1e-14)
        assert np.array_equal(one.wake_rows, two.wake_rows)
    calm = FlowState.start(lay)
    no_sea = step(lay, settings, calm, StepInput(NU, {}, None))
    first = step(lay, settings, FlowState.start(lay), StepInput(NU, {}, None, None, _sea_step(0)))
    assert not np.allclose(first.loads.part_wrench, no_sea.loads.part_wrench, rtol=1e-6)


def test_a_sea_of_zero_height_gives_the_step_with_no_sea():
    lay = _lay()
    settings = _settings(lay)
    one, two = FlowState.start(lay), FlowState.start(lay)
    for n in range(3):
        still = step(lay, settings, one, StepInput(NU, {}, None, None, _sea_step(n, SEA.scaled(0.0))))
        none = step(lay, settings, two, StepInput(NU, {}, None))
        assert np.array_equal(still.loads.part_wrench, none.loads.part_wrench)
        assert np.array_equal(one.wake_rows, two.wake_rows)


def test_wake_advance_adds_the_water_velocity():
    corners = np.random.Generator(np.random.PCG64(2)).uniform(-2.0, 0.5, (3, 6, 4, 3))
    sea = _sea_step(5)
    assert np.array_equal(wake_advance(corners, NU, DT, None), wake_advance(corners, NU, DT))
    want = wake_advance(corners, NU, DT) + DT * water_velocity(sea, corners)
    assert np.allclose(wake_advance(corners, NU, DT, sea), want, rtol=0.0, atol=1e-15)


@pytest.mark.parametrize("moves, sea_on", [(True, True), (False, True), (True, False)])
def test_the_step_gives_the_sea_to_each_wake_move_when_the_seam_is_on(monkeypatch, moves, sea_on):
    lay = _lay()
    settings = _settings(lay, sea_moves_wake=moves)
    seen = []
    real = step_module.wake_advance

    def spy(wake_corners, nu, dt_s, sea=None):
        seen.append(sea)
        return real(wake_corners, nu, dt_s, sea)

    monkeypatch.setattr(step_module, "wake_advance", spy)
    state = FlowState.start(lay)
    for n in range(3):
        seen.clear()
        sea = _sea_step(n) if sea_on else None
        assert isinstance(step(lay, settings, state, StepInput(NU, {}, None, None, sea)), StepOutput)
        want = sea if (moves and sea_on) else None
        assert all(item is want for item in seen)
    assert len(seen) == 2          # the rows of the state and the start corners of the last step


def test_with_no_free_surface_the_decay_uses_the_plane_of_the_sea():
    lay = _lay()
    settings = _settings(lay)
    shallow = step(lay, settings, FlowState.start(lay), StepInput(NU, {}, None, None, _sea_step(0)))
    deep = step(lay, settings, FlowState.start(lay),
                StepInput(NU, {}, None, None, _sea_step(0, plane=Pose(3.0, CALM.down))))
    assert not np.allclose(shallow.loads.part_wrench, deep.loads.part_wrench, rtol=1e-3)


def test_the_time_of_the_sea_is_the_time_of_the_frame():
    lay = _lay()
    settings = _settings(lay, sea_moves_wake=False)
    late = SeaStep(SEA, SeaFrame(np.array([0.0, 0.0, 0.4]), np.eye(3), 7.0), CALM)
    with_sea = step(lay, settings, FlowState.start(lay), StepInput(NU, {}, None, None, late))
    with_gust = step(lay, settings, FlowState.start(lay), StepInput(
        NU, {}, lambda points, time_s: water_velocity(late, points)))
    assert np.allclose(with_sea.loads.part_wrench, with_gust.loads.part_wrench, rtol=1e-12, atol=1e-12)


def test_a_gust_and_a_sea_in_one_step_is_a_fault_of_the_code():
    lay = _lay()
    with pytest.raises(ValueError, match="gust.*sea"):
        step(lay, _settings(lay), FlowState.start(lay),
             StepInput(NU, {}, lambda points, time_s: np.zeros_like(points), None, _sea_step(0)))


def test_the_fit_points():
    lay = _lay()                                    # 28 strips: each strip is a fit point
    points, weights = fit_points(lay)
    assert np.array_equal(points, lay.strip_point)
    assert np.array_equal(weights, lay.strip_chord_m * lay.strip_width_m)
    # a layout with more than 48 strips: `cases.craft("minipoc")[2]` of tests/solver/device/cases.py
    big = craft("minipoc")[2]
    points, weights = fit_points(big)
    keep = np.unique(np.round(np.linspace(0, len(big.strip_point) - 1, FIT_POINTS)).astype(int))
    assert len(points) == len(keep) <= FIT_POINTS
    assert np.array_equal(points, big.strip_point[keep])
    assert np.array_equal(weights, (big.strip_chord_m * big.strip_width_m)[keep])


@pytest.mark.parametrize("surface", ["plane", "calm"])
def test_sea_steps(surface):
    points, weights = fit_points(_lay())
    frames = [_sea_step(n).frame for n in range(3)]
    steps = sea_steps(SEA, frames, points, weights, surface)
    assert len(steps) == 3
    make = fit_plane if surface == "plane" else calm_plane
    args = (points, weights) if surface == "plane" else (points,)
    for item, frame in zip(steps, frames):
        want = make(SEA, frame, *args)
        assert item.sea is SEA and item.frame is frame
        assert item.plane.z0_m == want.z0_m and np.array_equal(item.plane.down, want.down)
        assert item.fit.miss_m == want.miss_m


def test_the_march_gives_each_step_its_sea():
    # `march(lay, MarchInput(nu, angles, None, None, seas), settings)` with 4 steps of NU and
    # `seas = sea_steps(...)` of the 4 frames of `_sea_step` with "calm": its part wrenches are
    # those of 4 calls of `step` with the same sea steps (np.array_equal).
    ...
```

Write the body of the last test from its comment (the call of `march` and its output fields are
in `tests/solver/test_march.py`).

- [ ] **Step 2: Run, see them fail.** `pixi run pytest tests/solver/test_sea_step.py -q`: FAIL
  (no module `hydrosandbox.solver.sea_step`).
- [ ] **Step 3: Write the code.** Keep `_onset_at` as the one place of the onset: give it the
  sea step. Update the docstring of `step.py:96-99` ("The gust does not move the wake"): the gust
  does not, the sea does, with the source.
- [ ] **Step 4: Run the tests and the guards.**
  `pixi run pytest tests/solver/test_sea_step.py tests/solver/test_step.py
  tests/solver/test_step_wake.py tests/solver/test_march.py tests/test_import_boundary.py -q`.
- [ ] **Step 5: Commit** (one line).

---

### Task 4: The rows on the device, and the sum at points

**Files:**
- Create: `src/hydrosandbox/solver/device/sea.py`, `src/hydrosandbox/solver/device/_sea_kernels.py`
- Modify: `src/hydrosandbox/solver/device/__init__.py` (the list of the modules)
- Test: `tests/solver/device/test_sea.py`

**Interfaces:**
- Consumes: `sea.frame.rows`, `ROW_VALUES` (Task 1); `depth_of` of `_surface_kernels.py`;
  `StepInputs.surface` (the four values of the pose).
- Produces (in `solver/device/sea.py`):

```python
SEA_ROWS = 1024    # the capacity of the table, set at the build (designer; spec 6.4 says 512:
                   # plan ruling B12, the default sea of three systems has 675 components)

@dataclass(frozen=True)
class SeaArrays:
    host: wp.array          # pinned, fp32, (SEA_ROWS * ROW_VALUES + 1,): the rows, then the count
    values: NDArray         # the NumPy view of `host`
    packed: wp.array        # device, the same size; one wp.copy in the graph fills it
    ring: wp.array          # (R,) vec3: the sea velocity at the collocation points
    middle: wp.array        # (M,) vec3: at the segment middles
    strip: wp.array         # (S,) vec3: at the strip points
    corner: wp.array        # (K * S, 4) vec3: at the wake corners of the state
    lead: wp.array          # (S, 2) vec3: at the start corners of the last step

def sea_arrays(dl: DeviceLayout, wake_rows: int, device: Any) -> SeaArrays
def write_rows(sea: SeaArrays, table: NDArray[np.float64] | None) -> None
    # the host side: fp64 cast to fp32 into `values`; None or no row: count 0.
    # More than SEA_ROWS rows: ValueError (the simulator refuses it before, Task 6).
def launch_sea_points(sea: SeaArrays, surface: wp.array, points: wp.array, out: wp.array,
                      device: Any) -> None
    # one launch: out[i] = the sea velocity at points[i] (a 1-D or a 2-D array of vec3).
```

- In `_sea_kernels.py`: `@wp.func sea_velocity(packed, surface, point) -> wp.vec3`: the sum of
  `row_velocity` (Task 1) over the live rows, in the order of the rows, with the depth
  `max(0, depth_of(surface, point))`. The count is read in the kernel from the last value of
  `packed` (a loop bound; no launch size reads it). IEEE math (no fast-math option in this
  module): the twin band needs `cos`, `sin` and `exp` of the default accuracy.
- The copy of the pinned rows to the device is `wp.copy(sea.packed, sea.host)`; Task 5 puts it
  in the graph. In this task the tests call it directly.

- [ ] **Step 1: Write the failing tests** (`gpu` fixture and helpers as in
  `tests/solver/device/test_step.py:401`, `test_the_gust_kernel_is_the_twin_of_sine_gust`)

```python
SEA = hs.Sea.of(hs.WindSea(0.2, 2.5, from_deg=60.0), hs.Swell(0.1, 4.0, from_deg=110.0), seed=1)
FAR = SeaFrame(np.array([3912.37, -55.1, 0.25]), rotation(quaternion(0.1, -0.05, 2.0)), 1000.0)
PLANE = Pose(0.6, FAR.rotation.T @ np.array([0.0, 0.0, 1.0]))


@pytest.mark.gpu
def test_k1_the_sum_kernel_is_the_twin_of_the_host_function(gpu):
    # 2000 body points in a box of 3 m (PCG64(5)); the pose values of PLANE in a (4,) fp32
    # device array; write_rows(arrays, rows(SEA, FAR)); wp.copy; launch_sea_points.
    want = velocity_body(SEA, FAR, points, np.maximum(PLANE.z0_m + points @ PLANE.down, 0.0))
    assert np.max(np.abs(found - want)) <= 1e-5 * np.max(np.abs(want))      # K1 and K6, fp32


@pytest.mark.gpu
def test_one_component_against_the_formula(gpu):
    # hs.Sea.regular(height_m=0.2, period_s=2.5, from_deg=0.0), frame at the origin, time 0.3 s,
    # level plane 0.5 m above the origin: the kernel against a w exp(-k h) (cos psi, 0, -sin psi)
    # typed in the test (walree1999 eq. 4.23 to 4.25), band 1e-5.


@pytest.mark.gpu
def test_no_row_gives_zero(gpu):
    # write_rows(arrays, None): each output is exactly 0.0 (np.array_equal with zeros).


@pytest.mark.gpu
def test_a_point_above_the_plane_has_the_depth_zero(gpu):
    # the same point with z0 that puts it 0.4 m above the plane and exactly on the plane: equal bits.


@pytest.mark.gpu
def test_two_runs_give_the_same_bits(gpu):
    # the launch two times: np.array_equal.


def test_more_rows_than_the_capacity_is_a_fault_of_the_code(gpu):
    with pytest.raises(ValueError, match="1024"):
        write_rows(arrays, np.zeros((SEA_ROWS + 1, ROW_VALUES)))


@pytest.mark.gpu
def test_a_2d_array_of_points(gpu):
    # points of shape (7, 4) vec3 (the wake corners): the values of the 1-D launch on the same
    # points, np.array_equal.
```

- [ ] **Step 2: Run, see them fail.** `pixi run pytest tests/solver/device/test_sea.py -q`.
- [ ] **Step 3: Write the two modules.** Check the shapes at the top of each `launch_*`
  function with `ValueError`, as the other phases do.
- [ ] **Step 4: Run the tests and the guards.**
  `pixi run pytest tests/solver/device/test_sea.py tests/test_import_boundary.py -q`.
  Report the largest relative difference of the K1 test, and the time of one launch for 450
  and for 675 rows at 2000 and at 50 000 points (`wp.ScopedTimer` or `time.perf_counter` around a launch
  and a synchronize, 100 launches after 10 warm ones): the spec measured 0.051 ms for 200 rows
  up to 14 000 points; the wake corners of the MiniPOC are about 44 000.
- [ ] **Step 5: Commit** (one line, with the measured numbers).

---

### Task 5: The second graph: a device step with a sea

**Files:**
- Modify: `src/hydrosandbox/solver/device/step.py` (`DeviceEngine`), `geometry.py`, `wake.py` and `_wake_kernels.py`, `lift.py` and `_lift_kernels.py`, `drag.py` and `_drag_kernels.py`, `sea.py`
- Test: `tests/solver/device/test_sea_twin.py`

**Interfaces:**
- Consumes: Task 3 (`SeaStep`, `sea_steps`, `fit_points`, `StepInput.sea`, `MarchInput.seas`),
  Task 4.
- Produces:
  - `DeviceEngine.start(state, nu, angles, gust=None, shift_m=None, *, pose=None,
    sea: SeaStep | None = None)`, the same keyword on `step`; `DeviceEngine.march(nu, angles,
    gust=None, shift_m=None, *, state=None, poses=None, seas: Sequence[SeaStep] | None = None)`.
  - A step with `sea=None` runs the graph of today (`self._graph`): the same launches, the same
    kernels, the same bits. A step with a sea runs `self._sea_graph`, captured at the first such
    step from `self._launch(sea=True)` (the engine has more than one graph today: the captive
    graphs). The arrays of the sea (`sea_arrays`) are made at the build of the engine, outside
    a capture. With `graph=False` the launches run one by one, as today.
  - The kernels `wake_shift_sea`, `strip_factors_sea`, `ring_lift_sea`, `strip_drag_sea`.

The launches of the sea graph, in the order of the step (`recon-device.md` sections 1 to 4):

1. After `launch_geometry`: `wp.copy(sea.packed, sea.host)`; the sum at
   `geometry.collocation` into `sea.ring` and at `geometry.seg_middle` into `sea.middle`; one
   launch that adds `sea.ring` to `geometry.onset` and one that adds `sea.middle` to
   `geometry.middle_onset`; the sum at the strip points into `sea.strip` (a kernel that makes
   the strip point as `strip_factors` does: `rotation[g] * strip_point[s] + position[g]`, from
   the layout view of the step, the cut view when there is a cut).
2. In `launch_wake`, before the wake shift: the sum at `state_wake.corners` into `sea.corner`
   and at `last_lead` into `sea.lead`. `wake_shift_sea` moves each corner that `advance` moves
   by `advance(p, nu, dt_s) + dt_s * (the sea velocity at p)`.
3. In `launch_lift_factors`: `strip_factors_sea` adds `sea.strip[s]` to its onset; `ring_lift`
   writes `geometry.onset` again, so `ring_lift_sea` adds `sea.ring[r]`.
4. In `launch_drag`: `strip_drag_sea` adds `sea.strip[s]` to its onset.

- Each of the four kernels is made by the factory form of the Global Constraints. The kernel
  with `SEA` False has the arguments of the kernel with `SEA` True (Warp needs one signature for
  the source); its launch gives an array of the right type that it does not read (the model
  patch gives an array of the layout).
- The pose slot `inputs.surface`: with `free_surface="none"` it is zeros today and no kernel of
  that graph reads it. In a step with a sea, `start` writes the values of `sea.plane` there for
  each `free_surface` value. With a free surface, `pose` must be given as today.
- The host side of `start` with a sea: `write_rows(self._sea, rows(sea.sea, sea.frame))`.
- The preconditioner, the gate and the rule "the step runs again" stay as they are (MEASURED,
  `spike/plane_holds_results.txt`: with the plane of a 0.2 m sea the MiniPOC step ran again in
  2 to 13 of 4001 steps).
- `settings.sea_moves_wake` False: `ValueError` at the build of `DeviceEngine` (the seam of P3
  is of the reference engine).
- The captive graphs have no sea.

- [ ] **Step 1: Write the failing tests**

All helpers are in the test file (a `@stored` function reads only its own file and the files of
`oracle.KEY_PATHS`; `tests/solver/device/cases.py` is one of them). The model of the file is
`tests/solver/device/test_image_twin.py` (`_settings`, `_pose`, `_nu`, `_engine`,
`_reference_march`, `_device_march`, `_errors`): copy these helpers and change what is below.

```python
SPEED_MS, ROLL, PITCH, STEPS = 6.0, math.radians(5.0), math.radians(2.0), 20
TOP_DEPTH_M = 0.3            # the top of the lattice below calm water (0.05 in the image twin)
REGULAR = hs.Sea.regular(height_m=0.1, period_s=2.5, from_deg=0.0)
SIXTEEN = hs.Sea.of(hs.WindSea(0.2, 2.5, from_deg=30.0, frequencies=4, directions=4), seed=2)
CASES = {                    # sea, sea_surface, free_surface, free_wake_m
    "regular": (REGULAR, "plane", "image", None),
    "sixteen": (SIXTEEN, "plane", "image", None),
    "calm": (SIXTEEN, "calm", "image", None),
    "none": (SIXTEEN, "plane", "none", None),
    "free": (SIXTEEN, "plane", "image", 0.0),
}


def _seas(name: str) -> tuple[SeaStep, ...]:
    # craft("minipoc") of `.cases`; the start height as `_pose` of the image twin with
    # TOP_DEPTH_M; the frame of step n: the place (SPEED_MS * n * dt_s, 0, -height), the
    # rotation `rotation(quaternion(ROLL, PITCH))` of sim.body, the time n * dt_s.
    sea, surface, _, _ = CASES[name]
    return sea_steps(sea, frames, *fit_points(lay), surface)


@stored
def _reference_march(name: str) -> MarchOutput:
    # march(lay, MarchInput(nu, ({},) * STEPS, None, poses=poses, seas=_seas(name)), settings):
    # nu = `_nu()` of the image twin at each step; settings = the settings of the craft with
    # `free_surface` and `free_wake_m` of the case; poses = the planes of the sea steps, or None
    # with "none".


def _device_march(name: str, graph: bool = True) -> DeviceMarchOutput:
    # a new DeviceEngine (as `_engine` of the image twin; `graph` is its keyword) and
    # `.march(nu, [{}] * STEPS, poses=..., seas=_seas(name))`.


@pytest.mark.gpu
@pytest.mark.parametrize("name", list(CASES))
def test_a_march_in_a_sea_is_in_the_run_band_of_the_reference(gpu, name):
    reference, device = _reference_march(name), _device_march(name)
    assert len(device.time_s) == STEPS == len(reference.time_s)
    force, moment = _errors(device.part_wrench, reference.part_wrench)
    print(f"sea twin {name}: force {force:.2e}, moment {moment:.2e}")
    assert force <= RUN_BAND and moment <= RUN_BAND                 # 1e-4
    if name == "free":
        assert _on_plane(device.health) == _on_plane(reference.health)


@pytest.mark.gpu
def test_the_sea_changes_the_loads(gpu):
    # the guard of the twin tests: the march "sixteen" against the march of the same engine
    # with no sea at the calm pose of the start: the largest force difference is above 1e-2 of
    # the largest part force.


@pytest.mark.gpu
def test_a_sea_of_zero_height_is_near_the_march_with_no_sea(gpu):
    # the march of "calm" with SIXTEEN.scaled(0.0) against the device march with no sea at the
    # same poses: `_errors` below 1e-6 (another graph and other kernels: not bit for bit).


@pytest.mark.gpu
def test_the_sea_graph_gives_the_bits_of_the_launches_with_no_graph(gpu):
    one, two = _device_march("sixteen"), _device_march("sixteen", graph=False)
    assert np.array_equal(one.part_wrench, two.part_wrench)


@pytest.mark.gpu
def test_two_marches_in_a_sea_give_the_same_bits(gpu):
    assert np.array_equal(_device_march("free").part_wrench, _device_march("free").part_wrench)
    # `_device_march` has no cache: two engines, two marches.


@pytest.mark.gpu
def test_a_march_with_no_sea_after_a_march_in_a_sea_has_its_bits(gpu):
    # one engine: a march of 5 steps with no sea; a march of 5 steps of "sixteen"; the first
    # march again: the first and the third are np.array_equal.


@pytest.mark.gpu
def test_the_wake_corners_move_with_the_water_as_the_reference(gpu):
    # "sixteen", 5 steps with `engine.step` and with the reference `step`: the live wake rows
    # of the device state (`rows_of` of `.cases`) against `FlowState.wake_rows`:
    # the largest difference is below KERNEL_BAND (2e-5) of the largest coordinate.


@pytest.mark.gpu
def test_a_march_in_a_sea_with_the_tables_is_in_the_run_band(gpu):
    # the model: `test_tables_twin_with_a_moving_pose` of tests/solver/device/test_cut_twin.py
    # (`_lay`, `_engine(tables=True)`, `_s2_poses`, `_reference_moving_march`): copy its
    # helpers; the same poses and velocities; the sea step of step n is
    # `SeaStep(SIXTEEN, frame_n, poses[n])` with the frame at the place of the body origin of
    # `_s2_poses` and the rotation of its roll and pitch. RUN_BAND on the part wrenches and on
    # the part wrenches of the drag (`out.drag.part_wrench`), as that test.


@pytest.mark.gpu
def test_a_march_in_a_sea_with_the_wave_part_is_in_the_run_band(gpu):
    # the default free surface. The model: the march "march_20_steps" of
    # tests/solver/device/test_wave_twin.py (`_settings`, `_setup`, `_pose`, `_nu`, `_engine`,
    # `_reference_march`; the coarse wave table of the tests): copy its helpers. The same march
    # with SIXTEEN and "plane": the frame of step n at the place (SPEED_MS * n * dt_s, 0,
    # -height of its `_pose`) with the rotation of its ROLL and PITCH; `seas` from `sea_steps`
    # and `fit_points`; the poses are the planes of the sea steps. RUN_BAND on the part
    # wrenches; the reference march is a `@stored` function.


def test_the_device_engine_refuses_the_seam_of_p3(gpu):
    _, mesh, lay, settings = craft("minipoc")
    with pytest.raises(ValueError, match="sea_moves_wake"):
        DeviceEngine(lay, dataclasses.replace(settings, sea_moves_wake=False),
                     mesh.solve.speed_range_ms[0], mesh.solve.reference_speed_ms,
                     runtime.start(None))
```

Write each body that is a comment from its comment; a value or a band in a comment is the value
to assert.

The time of the tests: each reference march is a stored value (computed one time, 20 steps of
the MiniPOC; report the wall time of each in the task report). If one test is above 10 s with
the stored values, give it the mark `validation_slow` and report it.

- [ ] **Step 2: Run, see them fail.** `pixi run pytest tests/solver/device/test_sea_twin.py -q`.
- [ ] **Step 3: The four kernels in the factory form, with no sea graph yet.** Change
  `wake_shift`, `strip_factors`, `ring_lift` and `strip_drag` to the factory form; the launches
  of today use the kernels with `SEA` False. Run the two guards of the Global Constraints. They
  must pass before Step 4. Commit (one line: "no change of a result").
- [ ] **Step 4: The sea graph.** The launches 1 to 4 above, `start`, `step`, `march`. Update the
  docstring of `step.py` (the order of the launches) and of `_geometry_kernels.py` ("The wake
  moves with the onset of the body only": and with the sea, in the sea graph).
- [ ] **Step 5: Run the tests and the guards.** In this order, one at a time (GPU):
  1. `pixi run pytest tests/solver/device/test_sea_twin.py tests/solver/device/test_sea.py -q`
  2. `pixi run pytest tests/solver/device/test_image_twin.py -q -k "none_graph"`
  3. `pixi run pytest tests/baseline/test_typed_crafts.py -q -k warp_flight`
  4. `pixi run pytest tests/solver/device/test_step.py tests/solver/device/test_lift_a.py
     tests/solver/device/test_drag.py tests/solver/device/test_wake.py -q`
  Expected: PASS with no change of a constant or of a stored key. If 2 or 3 fails: STOP and
  report (Global Constraints).
- [ ] **Step 6: Commit** (one line, with the largest band value of the twin tests).

---

### Task 6: The engine seam and the march of the simulator

**Files:**
- Modify: `src/hydrosandbox/sim/engines.py` (`ReferenceEngine.prescribed`, `WarpEngine.prescribed`, `SEA_ROW_LIMIT`), `src/hydrosandbox/sim/simulator.py` (`march_frames`, `start_pose`, `Simulator.prescribed`)
- Test: `tests/sim/test_sea_march.py`

**Interfaces:**
- Consumes: Tasks 1, 2, 3, 5.
- Produces:
  - `prescribed(nu, angles, gust, shift, *, poses=None, seas: Sequence[SeaStep] | None = None)`
    on the two engines. The reference gives `seas` to `MarchInput`; the Warp engine to
    `DeviceEngine.march`.
  - The seed of the march with `"wave"` stays the steady solve at `poses[0]` (plan ruling P7 of
    stage 5). With a sea, `poses[0]` is the plane of the first sea step, so the first step does
    not make the preconditioner again for the pose. The seed has no water velocity of the sea.
  - `march_frames(case: Prescribed, nu, dt_s) -> tuple[SeaFrame, ...]` in `sim/simulator.py`:
    the loop of `march_poses` with the start attitude
    `quaternion(roll, pitch, radians(case.heading_deg))`: for each step the NED place of the
    body origin (the start is `(0, 0, -height)`), the rotation body to NED (`body.rotation` of
    the attitude) and the time `n * dt_s`. `march_poses` stays as it is (the calm poses; a yaw
    does not change a calm pose).
  - `Simulator.prescribed` with `case.sea`:
    - `start_pose` refuses a case with a sea and no `flight.height`, for each `free_surface`
      value (spec 6.3), with: "a sea needs the start height: the water velocity of the sea
      decays with the depth". With `"none"` and a sea, the line `POSE_NO_EFFECT` is not given.
    - `seas = sea_steps(case.sea, march_frames(...), *fit_points(layout), solve.sea_surface)`.
      The fit points are made one time at the build of the simulator.
    - On the Warp engine a sea of more than `SEA_ROWS` components is refused before a step:
      "the sea has N components; the Warp engine takes 1024". The simulator reads the limit
      through `sim/engines.py` (`SEA_ROW_LIMIT` of the engine: `SEA_ROWS` for the Warp engine,
      None for the reference engine): `sim/simulator.py` does not import `solver.device`.
    - The engine poses: with a free surface, the planes of the sea steps (not the poses of
      `march_poses`). With `"none"`: `poses=None`, as today.
    - The viscous loads of the host (`_viscous_loads`: the strut drag at the waterline) get what
      they get today for the same case with no sea: with a free surface the calm poses of
      `march_poses`, with `"none"` no pose. They read no sea. A result of a case with a sea has the health
      line `SEA_HOST_LOADS = "sea: the strut drag at the waterline, the pods, the junctions and
      the propellers are those of calm water (the next plan)"`.
  - A case with no sea runs the code path of today (no frame is made, `seas=None`).

- [ ] **Step 1: Write the failing tests**

```python
FL = hs.flight
SEA = hs.Sea.of(hs.WindSea(0.2, 2.5, from_deg=0.0, frequencies=4, directions=4), seed=2)
DT = 0.005
HEIGHT = -0.3             # the body origin 0.3 m below calm water: each part is in the water


@cache
def _sim(engine: str, free_surface: str = "none", sea_surface: str = "plane") -> hs.Simulator:
    # the reference boat as `_boat` of tests/sim/test_engine.py (dt_s 0.005, reference speed
    # 6.0, speed range (4.0, 10.0), free_wake_m None), with `free_surface`, `sea_surface`; the
    # engine: `engine="reference"`, or the default engine for "warp".


def _case(steps=10, heading_deg=0.0, sea=SEA, pose=None):
    return hs.Prescribed({FL.surge: 6.0}, duration_s=(steps - 1) * DT, sea=sea,
                         heading_deg=heading_deg, pose={FL.height: HEIGHT, **(pose or {})})


def test_the_frames_of_a_march():
    case = _case(steps=4, heading_deg=90.0)
    nu = np.tile([6.0, 0.0, 0.0, 0.0, 0.0, 0.0], (4, 1))
    frames = march_frames(case, nu, DT)
    assert len(frames) == 4
    assert frames[0].position_ned == pytest.approx([0.0, 0.0, 0.3])
    assert frames[0].time_s == 0.0 and frames[3].time_s == pytest.approx(3 * DT)
    east = np.array([0.0, 1.0, 0.0])                    # heading 90: the body x axis points east
    assert frames[0].rotation @ np.array([1.0, 0.0, 0.0]) == pytest.approx(east, abs=1e-12)
    assert frames[3].position_ned == pytest.approx([0.0, 6.0 * 3 * DT, 0.3], abs=1e-12)


def test_the_heading_changes_the_march():
    lift = [_sim("reference").prescribed(_case(heading_deg=h)).total_wrench_body[:, 2]
            for h in (0.0, 90.0, 180.0)]
    scale = np.max(np.abs(lift[0]))
    for one, two in ((0, 1), (0, 2), (1, 2)):
        assert np.max(np.abs(lift[one] - lift[two])) > 1e-3 * scale


def test_a_march_in_a_sea_differs_from_the_march_with_no_sea_and_a_still_sea_does_not():
    sim = _sim("reference")
    calm = sim.prescribed(hs.Prescribed({FL.surge: 6.0}, duration_s=9 * DT))
    still = sim.prescribed(_case(sea=SEA.scaled(0.0)))
    moved = sim.prescribed(_case())
    assert np.array_equal(still.total_wrench_body, calm.total_wrench_body)
    assert not np.allclose(moved.total_wrench_body, calm.total_wrench_body, rtol=1e-3)


@pytest.mark.parametrize("free_surface", ["none", "image"])
def test_a_sea_needs_the_start_height(free_surface):
    case = hs.Prescribed({FL.surge: 6.0}, duration_s=9 * DT, sea=SEA)
    with pytest.raises(hs.InvalidDefinition, match="a sea needs the start height"):
        _sim("reference", free_surface).prescribed(case)


def test_with_no_free_surface_a_case_with_a_sea_has_no_pose_line():
    assert POSE_NO_EFFECT not in _sim("reference").prescribed(_case()).health


@pytest.mark.gpu
def test_the_warp_engine_refuses_a_sea_above_its_capacity(gpu):
    big = hs.Sea.of(hs.WindSea(0.2, 2.5, from_deg=0.0, frequencies=60, directions=18), seed=1)
    with pytest.raises(hs.InvalidDefinition, match="1080 components.*1024"):
        _sim("warp").prescribed(_case(sea=big))


@pytest.mark.gpu
def test_the_default_sea_of_three_systems_runs_on_the_warp_engine(gpu):
    three = hs.Sea.of(hs.WindSea(0.2, 2.5, from_deg=0.0), hs.Swell(0.1, 4.0, from_deg=40.0),
                      hs.Swell(0.1, 5.0, from_deg=200.0), seed=1)
    assert len(three) == 675
    result = _sim("warp").prescribed(_case(steps=3, sea=three))
    assert len(result.time_s) == 3


def test_the_two_sea_surface_settings_give_other_results():
    plane = _sim("reference", "image").prescribed(_case())
    calm = _sim("reference", "image", "calm").prescribed(_case())
    assert not np.allclose(plane.total_wrench_body, calm.total_wrench_body, rtol=1e-4)


def test_the_result_of_a_case_with_a_sea_has_the_line_of_the_host_loads():
    assert SEA_HOST_LOADS in _sim("reference").prescribed(_case()).health
    calm = _sim("reference").prescribed(hs.Prescribed({FL.surge: 6.0}, duration_s=9 * DT))
    assert SEA_HOST_LOADS not in calm.health


@pytest.mark.gpu
def test_the_two_engines_in_a_march_in_a_sea_through_the_simulator(gpu):
    reference = _sim("reference", "image").prescribed(_case())
    device = _sim("warp", "image").prescribed(_case())
    scale = np.max(np.abs(reference.total_wrench_body[:, :3]))
    assert np.max(np.abs(device.total_wrench_body[:, :3]
                         - reference.total_wrench_body[:, :3])) <= 1e-4 * scale
```

The reference marches of this file are 10 steps of the reference boat (seconds each). Make each
reference result that more than one test reads a `@stored` function in the form of
`_reference_march` of `tests/sim/test_engine.py` (with its `_stored`).

- [ ] **Step 2: Run, see them fail.** `pixi run pytest tests/sim/test_sea_march.py -q`.
- [ ] **Step 3: Write the code.**
- [ ] **Step 4: Run the tests and the guards.**
  `pixi run pytest tests/sim/test_sea_march.py tests/sim/test_engine.py
  tests/sim/test_prescribed_pose.py tests/test_import_boundary.py -q`.
- [ ] **Step 5: Measure the host cost.** The MiniPOC of `scripts/measure_step.py`, a sea of 450
  components (`hs.Sea.of(hs.WindSea(0.2, 2.5, from_deg=0.0), hs.Swell(0.1, 4.0, from_deg=40.0),
  seed=1)`), 400 frames: the mean time of one `fit_plane` at the fit points plus one `rows`
  (`time.perf_counter`, no GPU). Report the number in milliseconds and the count of the fit
  points. No band (reported; plan C has the step-time check S1).
- [ ] **Step 6: Commit** (one line, with the measured host time).

---

### Task 7: The record of the sea in a result, and its health lines

**Files:**
- Modify: `src/hydrosandbox/case/result.py` (`SeaRecord`, `Result.sea`, `result_arrays`, `result_from`), `src/hydrosandbox/sim/simulator.py` (`_result`, the lines)
- Test: `tests/sim/test_sea_march.py` (more tests, with the helpers of Task 6)

**Interfaces:**
- Consumes: Task 3 (`SeaStep.fit`: `miss_m`, `height_m`), Task 6.
- Produces:
  - `Result.sea: SeaRecord | None` (None for a case with no sea);
    `SeaRecord(height_m: NDArray (N,), plane_miss_m: NDArray (N,))`, read-only arrays: the sea
    height at the horizontal place of the body origin (one more `height_at` of one point for
    each step), and `fit.miss_m` of the step. In the kept form: the keys `sea/height_m`,
    `sea/plane_miss_m` and a flag `sea` in the record (the rule of `result_arrays`: a flag for
    each value that can be None). A kept result of before (no flag) reads as `sea=None`.
  - Health lines of a case with a sea, in `result.health`, after the lines of the engine:
    - each line of `case.sea.describe().lines`, one time, with the prefix `"sea: "` (spec 5.5:
      "one line at the first step, not at each step");
    - `SEA_HOST_LOADS` (Task 6);
    - `POINT_ABOVE_SEA = "{steps}: up to {count} fit points are above the local sea height and
      below the plane of the free surface: the plane keeps them in the water (ventilation is not
      modelled, stage 8)"`. For each step, the count of the fit points with
      `z_ned + fit.height_m < 0` (above the local sea) and `depth(plane, point) > 0` (below the
      plane), `z_ned` the NED z of the fit point. The steps with a count above 0 are grouped
      into runs by `health_lines` of `solver/reference/march.py` ("step a" or "steps a to b");
      `count` is the largest count of the run.

- [ ] **Step 1: Write the failing tests**

```python
def test_the_result_has_the_record_of_the_sea():
    result = _sim("reference").prescribed(_case())
    assert result.sea.height_m.shape == result.time_s.shape == result.sea.plane_miss_m.shape
    want = [float(SEA.height_m([[6.0 * n * DT, 0.0]], n * DT)[0]) for n in range(10)]
    assert result.sea.height_m == pytest.approx(want, abs=1e-12)
    assert np.all(result.sea.plane_miss_m >= 0.0) and np.any(result.sea.plane_miss_m > 0.0)
    assert not result.sea.height_m.flags.writeable


def test_a_case_with_no_sea_has_no_record():
    calm = _sim("reference").prescribed(hs.Prescribed({FL.surge: 6.0}, duration_s=9 * DT))
    assert calm.sea is None


def test_the_limit_lines_of_the_sea_are_in_the_health_one_time():
    steep = hs.Sea.jonswap(significant_height_m=1.0, peak_period_s=4.0, from_deg=0.0, seed=1,
                           frequencies=4, directions=4)
    assert steep.describe().lines                     # the test needs one line or more
    health = _sim("reference").prescribed(_case(sea=steep)).health
    for want in steep.describe().lines:
        assert health.count("sea: " + want) == 1


@pytest.mark.gpu
def test_a_point_above_the_local_sea_and_below_the_plane_gives_the_line(gpu):
    # sea_surface "calm": the plane stays at calm water, so in a trough a point just below calm
    # water is above the local sea. The highest fit point is put 0.05 m below calm water. 200
    # steps are 1 s: one encounter period of this head sea at 6 m/s is 0.985 s, so the craft
    # goes through a trough (0.3 m below calm water). The Warp engine: the line is made on the
    # host, and 200 reference steps are too slow for the default tier.
    vessel, mesh, _ = _boat()          # the craft and the mesh that `_sim` builds
    top = float(np.min(fit_points(layout(vessel, mesh))[0][:, 2]))
    shallow = {FL.height: top - 0.05}
    high = hs.Sea.regular(height_m=0.6, period_s=2.5, from_deg=0.0)
    low = hs.Sea.regular(height_m=0.02, period_s=2.5, from_deg=0.0)
    sim = _sim("warp", "none", "calm")
    word = "fit points are above the local sea height"
    lines = [line for line in sim.prescribed(_case(steps=200, sea=high, pose=shallow)).health
             if word in line]
    assert len(lines) >= 1 and lines[0].startswith("step")
    assert not [line for line in sim.prescribed(_case(steps=200, sea=low, pose=shallow)).health
                if word in line]


def test_the_kept_form_holds_the_record():
    result = _sim("reference").prescribed(_case())
    arrays, record = result_arrays(result)
    assert record["sea"] is True and "sea/height_m" in arrays and "sea/plane_miss_m" in arrays
    # `result_from` of these values (its other arguments as the present tests of the kept
    # results give them) has np.array_equal arrays in `.sea`; the same record with no "sea"
    # key and no "sea/..." arrays gives `.sea is None`.
```

`_boat` is the helper of Task 6 that `_sim` reads (make it a function of its own there);
`layout` is `hydrosandbox.solver.layout.layout`.

- [ ] **Step 2 to 5:** run and see them fail; write the code; run
  `pixi run pytest tests/sim/test_sea_march.py tests/sim/test_kept_case.py tests/case -q`;
  commit (one line).

---

### Task 8: Check E1: the two engines in a march in a sea, through the simulator

**Files:**
- Test: `tests/validation/test_sea_engines.py` (mark `validation_slow`; the reference marches
  are kept in the store of `tests/oracle.py`, as `_reference_march` of
  `tests/sim/test_engine.py:395`)

**Interfaces:** Consumes Tasks 2, 6, 7. Produces no code of the package.

The marches of E1 (spec 8), each on the reference engine (stored) and on the Warp engine. Four
with the image:
a regular sea (`hs.Sea.regular(height_m=0.1, period_s=2.5, from_deg=0.0)`) and a sea of 16
components (`hs.Sea.of(hs.WindSea(0.2, 2.5, from_deg=30.0, frequencies=4, directions=4),
seed=2)`), each with `sea_surface` `"plane"` and `"calm"`. The craft: the reference boat as
`_boat` of `tests/sim/test_engine.py` with `free_surface="image"`; the case
`hs.Prescribed({FL.surge: 6.0, FL.sway: 0.3}, duration_s=199 * 0.005, sea=..., heading_deg=0.0,
pose={FL.height: -0.3})` (200 steps; the body origin 0.3 m below calm water). The reference
results are `@stored` functions with `_stored` of `tests/sim/test_engine.py` (copy it).

A fifth march has the default free surface, `free_surface="wave"` (the coarse wave table of the
tests, `tests/wave_fixture.py`): the sea of 16 components with `"plane"`, 40 steps
(`duration_s=39 * 0.005`), the same band. Add it as a second test function
`test_e1_the_two_engines_with_the_wave_part`.

- [ ] **Step 1: Write the test**

```python
BAND = 1e-4        # RUN_BAND of solver/device/compare.py: the present twin band (spec 8, E1)


@pytest.mark.gpu
@pytest.mark.parametrize("sea", ["regular", "sixteen"])
@pytest.mark.parametrize("surface", ["plane", "calm"])
def test_e1_the_two_engines_in_a_march_in_a_sea(gpu, sea, surface):
    reference = _reference_march(sea, surface)          # the stored oracle
    device = _warp_march(gpu, sea, surface)
    scale = np.max(np.abs(reference.total_wrench_body[:, :3]))
    moment = np.max(np.abs(reference.total_wrench_body[:, 3:]))
    assert np.max(np.abs(device.total_wrench_body[:, :3] - reference.total_wrench_body[:, :3])) <= BAND * scale
    assert np.max(np.abs(device.total_wrench_body[:, 3:] - reference.total_wrench_body[:, 3:])) <= BAND * moment
    assert device.sea.height_m == pytest.approx(reference.sea.height_m, abs=1e-12)
    assert device.sea.plane_miss_m == pytest.approx(reference.sea.plane_miss_m, abs=1e-12)
    # the health lines but those of the preconditioner and of the residual are the same
```

- [ ] **Step 2: Run** `systemd-run --user --scope -q -p MemoryMax=16G -p MemorySwapMax=0 pixi run
  pytest tests/validation/test_sea_engines.py -q -m validation_slow` (the first run makes the
  five stored reference marches; state the wall time of each in the report). Expected: PASS. A band that fails is reported with the four values; it is not
  changed.
- [ ] **Step 3: Commit** (one line, with the five largest band values).

---

### Task 9: Check P1: a long regular sea against a heave

**Files:**
- Test: `tests/validation/test_sea_bands.py` (mark `validation_slow`), the model is
  `tests/validation/test_unsteady_bands.py` (`_stand_in`, `_run`, `_three_periods`, `_check`,
  `heave_lift`, `test_sears_gust`)

**Interfaces:** Consumes Tasks 2 and 6; `theodorsen_lift` of `validation/analytic.py:100`.

The case (spec 8, P1): a regular head sea 100 chords long (`k_w = 2 pi / (100 c)`,
`w = sqrt(G_MS2 k_w)`, `hs.Sea.regular(period_s=2 pi / w, from_deg=0.0)`, heading 0), the
stand-in foil of `test_unsteady_bands.py` (its aspect ratio is above 20), `free_surface="none"`,
the foil 10 chords below calm water (`pose={hs.flight.height: -10 c}`), `sea_surface="calm"`.
For each reduced encounter frequency `k_e` in (0.05, 0.1, 0.2, 0.3) the speed is
`U = w c / (2 k_e - k_w c)` (from `w_e = w + k_w U` and `k_e = w_e c / (2 U)`); the sea height is
chosen so that the orbital speed at the foil `a w exp(-k_w 10 c)` is `0.005 U` (below 1 % of
U, spec). The lift amplitude and phase of the last three encounter periods, with the vertical
water velocity of the sea at mid-chord as the phase reference, against:

- (a) the same foil with no sea in a heave of the same frequency `w_e` and the same normal
  velocity amplitude, on the same engine. **Band: 2 % in amplitude and 2 degrees in phase**
  (spec 8; SOURCE of the equivalence `faltinsen2005` section 6.12).
- (b) `theodorsen_lift` for that heave: reported in the test output with the present band of
  the heave check (`_check`), not asserted here.

`_stand_in` of `test_unsteady_bands.py` is built for one speed (`SPEED_MS`, `dt_s = c / (8 U)`).
P1 has one speed for each `k_e`: the helpers of this file call
`rectangular(aspect_ratio=2000.0, chord_m=CHORD_M, chordwise=8, spanwise=1, speed_ms=U,
tip_inset=0.0)` with the `U` of the case and use the solve that it gives (its `dt_s` and its
speed range), then `_run` in the form of that file with this craft and solve. The sea run and
the heave run of one `k_e` use the same craft, solve and step count.

The stand-in is a flat plate (`camber_ratio` 0) at zero pitch: the mean lift is zero. So the
horizontal water velocity of the sea (the same amplitude as the vertical one) changes the lift
only at the second order (0.5 % of the lift amplitude, at two times the encounter frequency):
the amplitude and the phase are read at the encounter frequency (the fit of `_three_periods`),
not from the largest value. The band (a) is not corrected for it.

- [ ] **Step 1: Write the test**

```python
REDUCED = (0.05, 0.10, 0.20, 0.30)
AMPLITUDE_BAND, PHASE_BAND_DEG = 0.02, 2.0


@pytest.mark.parametrize("k_e", REDUCED)
@pytest.mark.parametrize("engine", ["reference", "warp"])
def test_p1_a_long_head_sea_is_a_heave(k_e, engine, request):
    sea_lift = _sea_lift(k_e, engine)          # complex: amplitude and phase against the water velocity
    heave = _heave_lift(k_e, engine)           # complex: the same against the heave velocity
    assert abs(abs(sea_lift) / abs(heave) - 1.0) <= AMPLITUDE_BAND
    assert abs(np.degrees(np.angle(sea_lift / heave))) <= PHASE_BAND_DEG
    print(k_e, engine, abs(sea_lift) / abs(heave), np.degrees(np.angle(sea_lift / heave)),
          "theodorsen:", abs(heave) / abs(_theodorsen(k_e)))
```

  The sign of the phase reference: the heave of `test_unsteady_bands.heave_lift` is the model;
  a water velocity up at the foil acts as a body velocity down. Write the two helper functions
  from `heave_lift` and `test_sears_gust`.

- [ ] **Step 2: Run** `pixi run pytest tests/validation/test_sea_bands.py -q -s` (the reference
  engine marches are long: if one case takes more than 5 minutes, keep the Warp cases in this
  file and give the reference cases the mark `reference_slow`). Expected: PASS. A band that
  fails is reported with the eight pairs of values; it is not changed.
- [ ] **Step 3: Commit** (one line, with the largest amplitude and phase differences).

---

### Task 10: Checks P2 and P3, and the validation record

**Files:**
- Create: `scripts/validate_sea.py`, `docs/validation/sea.json` (made by the script),
  `docs/validation/sea.md`, `tests/validation/test_sea_record.py`
- Read: `tests/validation/data/walree1999_fig533.json`. **The controller makes this file before
  this task** from Fig. 5.33 of `walree1999` in the corpus (first-hand: the axes, the
  definitions of the plotted values, the measured points of each Froude number, with the
  corpus line of each definition). The implementer does not make or change it.

**Interfaces:** Consumes Tasks 2, 6, 7. The models: `scripts/validate_free_surface.py`,
`docs/validation/free_surface.md`, `tests/validation/test_free_surface_record.py` (a test reads
the stored record; it does not run the case).

- **P2** (spec 8 and D2; SOURCE `walree1999` Fig. 5.33, measured by Wilson 1983): a rectangular
  foil of aspect ratio 6, section NACA 64A010, zero mean incidence, no strut, 8 chordwise by 16
  spanwise panels, the submergence 0.5 chord, a regular head sea of amplitude 0.22 chord, the
  chord Froude numbers 1.22 and 3.66, the reduced encounter frequencies of the data file. The
  chord is 0.2 m (free: the case is fixed by the ratios). For each point: the lift amplitude in
  the form of the figure, the drag amplitude and the lift phase, from the last three encounter
  periods. Four runs at each Froude number: `sea_surface` `"plane"` and `"calm"`, each with
  `free_surface` `"image"` and `"wave"`, on the Warp engine.
  **Exit band (D2, approved): the lift amplitude within 10 % of each measured point at the
  Froude number 3.66, for the run with the defaults (`"plane"`, `"wave"`).** All other values
  are reported.
- **P3** (spec 8; reported): the same foil with `free_surface="none"`, 2 chords below calm
  water, in a regular beam sea (heading 90) of amplitude 0.5 chord at the Froude number 3.66
  and one period that the data file of P2 has; reference engine; two runs,
  `FlowSettings.sea_moves_wake` True and False (the simulator gets the setting through a
  private keyword of the script, not through `hs.Solve`). The record holds the relative change
  of the lift and the drag amplitudes. `walree1999` Table 5.6 gives 0.03 %.
- The record `docs/validation/sea.json`: the run (commit, GPU, Warp version), P2 (each point:
  the measured value, the four computed values, the relative difference), the verdict of the
  exit band, P3, and the counts of the health lines of each run. The page `sea.md`: the tables,
  the stated limits (at the Froude number 1.22 the steady wave part is below its stated range;
  the report of Wilson is not in the corpus; a miss cannot be given to the sea alone), and the
  commands.
- `tests/validation/test_sea_record.py`: the record has the parts and the commit; the P2 band
  of the record is 0.10; `test_p2_exit_band` asserts the verdict of the record. If the band is
  missed: do NOT change the band or the code; give the test `pytest.mark.xfail(strict=True)`
  with the measured values in the reason, and report to the controller.

- [ ] **Step 1:** write `test_sea_record.py` (it fails: no record).
- [ ] **Step 2:** write `scripts/validate_sea.py` with `--parts p2 p3`, `--store` (the kept
  wave table, as `validate_free_surface.py`), `--record`.
- [ ] **Step 3:** run it (one GPU job, under the memory cap), write `sea.md`.
- [ ] **Step 4:** `pixi run pytest tests/validation/test_sea_record.py -q`.
- [ ] **Step 5:** commit (one line, with the P2 differences at the Froude number 3.66 and the
  P3 changes).

---

### Task 11: The guide

**Files:**
- Modify: `docs/make-a-sea.md` (a new section "A march in a sea"), `tests/sea/test_guide_sea.py` (if the new blocks need a craft, mark them so that the test runs them with the smallest craft of the tests, or keep them out of the run with a stated reason), `README.md` (one line), `docs/interface.md` (made by `scripts/interface_summary.py`)

- [ ] **Step 1:** write the section: `hs.Prescribed(..., sea=, heading_deg=)`; what a heading is
  (0: the bow to the north; a sea from 0 degrees is then a head sea); `hs.Solve(sea_surface=)`
  with the two values, what each does and the source limits of spec 5.3 in four sentences;
  `result.sea.height_m` and `plane_miss_m`; the health lines; the limits of this step (the host
  loads are those of calm water; no free flight in a sea yet; 1024 components on the Warp
  engine; a captive case and a trim take no sea).
- [ ] **Step 2:** `pixi run pytest tests/sea/test_guide_sea.py tests/test_readme.py -q -k "guide or interface or public_surface"`.
- [ ] **Step 3:** commit (one line).

---

## Self-review of the plan

**Spec coverage.** 5.1 the formula in body axes: Tasks 1, 3, 4. 5.2 the lattice and the wake:
Tasks 3, 5; the appendages and the propeller: plan C (the line `SEA_HOST_LOADS` says so). 5.3
the wave plane, the calm setting, the miss as an output, the lone-foil rule, the wake against
the plane (the rule of stage 5 is not changed): Tasks 1, 2, 3, 6, 7. 5.5 the lines: Task 7 (the
line of the points above the sea; the limit lines one time). 5.6: no code (the pressure force is
neglected); the buoyancy against the plane is plan C. 6.3: `Prescribed`, the refusals, `"none"`
with a sea: Tasks 2, 6; `sim.advance(sea=)` and `out.sea`: plan C. 6.4 the rows, the capacity:
Tasks 1, 4; `sea.scaled` is of plan A. 7: the host each step, the two engines: Tasks 1, 3, 4, 5,
6. Checks: K1 device and K6 (Tasks 1, 4), B0 (the guards of Tasks 2 and 5, and the whole tier at
the end), E1 (Tasks 5, 8), P1 (Task 9), P2 and P3 (Task 10). F1, F2, S1, S2 and section 10 (the
main design): plan C.

**Not measured before this plan** (each is a risk of the build, with the task that finds it):
a launch of a kernel with `SEA` True, and the first twin of a march in a sea (Task 5); the time
of the sum at the wake corners with 450 and 675 rows (Task 4; the spec measured 0.051 ms for 200
rows up to 14 000 points); the host time of the fit and the rows with 48 fit points (Task 6).

**Rulings of the plan** (each can be changed by Denis):

- B1. Two plans in place of one "plan B": this one (a march in a sea) and plan C (the free
  flight, the host loads, the records). Cost: one more review; the host loads of a march are
  those of calm water until plan C (a health line says so).
- B2. The device reads the sea in a second graph, made at the first step with a sea; the four
  kernels with a sea term are second kernels from one source (`wp.static`). The spec says "the
  kernels that read the gust today add this buffer"; MEASURED: a run-time switch in those
  kernels changes stored results with no sea, and the two-kernel form does not (four kernels,
  with no sea). Cost: four kernels have two compiled forms; the first step with a sea compiles
  and captures (a pause of seconds, one time).
- B3. The sea moves the wake in one place, where the body motion moves it (`wake_advance`,
  `wake_shift`), for each row, with no weight of the free wake. Cost if wrong: the far wake
  moves with the water where the fixed-wake rule held it; no foil is behind it.
- B4. The aft corners of rule D and the patch do not read the sea (as the gust). Cost: not
  measured; the aft corners follow the body onset over a part of one step.
- B5. The fit points are the strip points at the rest geometry with the strip area as weight,
  at most 48 of them, spread evenly over the strips. Reason: MEASURED 1.5 ms of host time a
  step with the 224 strips of the MiniPOC. Cost: a part with few strips can have no fit point;
  `plane_miss_m` is the miss at the fit points only; a joint angle moves a strip by centimetres
  and the fit does not see it.
- B6. The document of a sea holds the table and the depth, not the recipe. Cost: a case read
  back from a document has no system lines in `describe()`; the document of a case with 450
  components has 1800 numbers.
- B7. A case takes a gust or a sea, not both; `heading_deg` with no sea is refused. Cost: none
  known.
- B8. `Captive` and `trim_problem` get a keyword `sea` that only refuses (spec 6.3 asks for the
  message).
- B9. The line of the points above the local sea counts fit points, on the host, the same for
  the two engines. Cost: with 48 fit points a strip between two of them is not counted.
- B10. P3 runs on the reference engine only, through a private setting.
- B11. E1 runs its four marches with the image and one more march with the wave part (the
  default free surface). The spec asks for four marches and does not name the free surface.
  Cost: the wave part with a sea has one twin of 20 steps at the engine (Task 5) and one of 40
  steps through the simulator; P2, the exit check, runs on the Warp engine only.
- B12. The device table has 1024 rows, not the 512 of spec 6.4 (a designer number there too).
  Reason: a wind sea and two swells with the default counts have 675 components, so the
  default sea of three systems was refused on the Warp engine. Cost: the time of the sum grows
  with the live rows, not with the capacity; it is measured in Task 4.
- B13. `Solve.sea_surface` is a flow setting for each case. So `"calm"` gives a solve with no
  sea a new flow id, and its kept results are made again. At the default nothing changes.
- B14. The seed of a march with the wave part is the steady solve at the plane of the first
  sea step, with no water velocity of the sea. Cost: the first steps start from a circulation
  that does not have the sea in it (as a gust case today).
- B15. P1 keeps the mid-chord phase reference of the spec. The flat plate has no mean lift, so
  the horizontal water velocity enters at the second order only (Task 9).
