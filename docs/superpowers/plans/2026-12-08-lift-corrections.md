# Lift Corrections Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Correct the lattice lift for viscosity: part A (one-pass `walree1999` factors from the
craft's own section tables, on by default with tables) and part B (table coupling, iterated in
each step, behind `lift="coupled"`), in both engines as twins.

**Architecture:** One new module `solver/lift_tables.py` reads the lift branch of the section
tables, fits the viscous line per Reynolds node, computes the potential 2-D values of each strip
from its own rings, and packs per-strip tables for the engines (as `StripTables` does for drag).
Each engine gets a per-strip "lift factors" phase before the right side; the right side takes the
factors (slope scale, flap-angle scale, added incidence). Part B adds a fixed count of passes after
the solve and one state array, the summed incidence correction of each strip.

**Tech Stack:** Python 3, NumPy (reference, fp64), NVIDIA Warp (fp32, CUDA graph), pytest, pixi.

**Spec:** `docs/superpowers/specs/2026-12-08-lift-corrections-design.md` (approved by Denis
2026-12-08). Read sections 6 and 7 before any task. Section numbers below (6.1, C4 and so on) are
of the spec.

## Global Constraints

- Body-FSD axes: +x forward, +y starboard, +z down. `F_body[0] < 0` for a forward-moving boat at
  zero incidence.
- Do not invent physics. Every equation traces to the corpus (`walree1999` §2.6 eq. 2.85-2.88,
  `katz1991` §11.1.1, `godo2023` §2.2, `kontogiannis2021`); a choice with no source is written in
  the docstring as "no source" with the cost if wrong, as the spec does.
- Field names: `hs.Solve.lift` with the values `"lattice"`, `"factors"`, `"coupled"`, default
  `"factors"`; `hs.Solve.lift_passes`, default `2`. Both in `_VISCOUS_FIELDS`.
- The lift tables use the transition setting of the solve (`Solve.transition`, default `tripped`).
- Fit window of 6.1: incidence -4 to +4 deg and flap angle -5 to +5 deg, all table points inside it.
- Fit checks: a point of the window with confidence below `CONFIDENCE_NOTE` (0.5) gives a build
  note; `a_v <= 0`, or `tau_v <= 0` on a strip with a flap, refuses the table (`InvalidDefinition`,
  names section, Reynolds node, value). No clamp, no replaced value.
- Bands: B residual 0.005 in `cl`; twins `RUN_BAND` 1e-4 (`device/compare.py`); MiniPOC
  `sim.advance` median under 4 ms at 6 m/s with A and with B at `lift_passes=2`; C4, C5, C9, C10,
  C11 recorded with no band.
- B relaxation `omega = 1`. The plan may only change it to a value in 0.1 to 0.3, measured, past
  stall, by the rule of 6.3; any change is a ledger ruling and a line in the record.
- With `tables=None` nothing changes: no key of the frozen baseline, no `viscous_id`.
- Refactors delete the old surface; no shims. No scipy in src, tests or scripts.
- Commands: `pixi run python`, never bare `python`; zsh: quote globs, `command grep`.
- Tests: focused tests per task; the whole tiers (`pixi run test-all`, `pixi run test-reference`)
  one time at the end on the final tree. No new test above about 10 s without Denis.
- Heavy jobs: `systemd-run --user --scope -q -p MemoryMax=16G -p MemorySwapMax=0`, one at a time.
  GPU: read `memory.free` from `nvidia-smi`, leave 1 GB.
- Validation data (C10, C11): digitised again from the corpus figure image (marine-alexandria
  `get_image`); no number, geometry or source name from `~/chGit/fcs-sandbox2`.
- Read-only: `references/`, `~/chGit/poc_sim`, `~/chGit/fcs-sandbox2`, the Gomboc `.bic` files.
- Commits: one line, short subject plus facts and numbers, no co-author. Stage by path. Never
  commit `.trail/` or `.superpowers/`. Nothing merges to `main` without Denis.
- Docs and comments: at least 80 % ASD-STE100.

## Review Focus

1. A strip that mixes two sections (`strip_mix` between 0 and 1, one with a flap, one with no
   flap): the factors mix linearly; a strip with no flap gets `f_d = 1`. Test in Task 3.
2. A strip speed out of the Reynolds axis (slow start of a march, `speed_low_ms`): the factors are
   read clamped at the axis end and the existing clamp line of 19.36 is given, no new line, no
   fault. Test in Task 3.
3. A strip whose table has a flap axis of one node (a section with no flap) on a part with a flap
   ring: refused at build by the existing table match; with no flap rings, `tau_p` is not used.
   Test in Task 2.
4. Speed 0 or reverse flow (`nu[0] <= 0`): the factors are read at the lowest Reynolds node,
   B passes still run, no fault from a 0/0 (`cl_l` with `|V| = 0`). Test in Task 6.
5. A saved state of the march from before this change (no `lift_incidence` array) given to
   `state_from_host`: refused with a message that names the missing array, not a KeyError. Test in
   Task 6.

---

### Task 1: Lift branch and viscous fit

**Files:**
- Create: `src/hydrosandbox/solver/lift_tables.py`
- Test: `tests/solver/test_lift_tables.py`

**Interfaces:**
- Consumes: `SectionTable` (`definition/section_table.py:200`: `alpha_deg`, `re`, `flap_rad`,
  `cl`, `confidence` with the setting axis first), `CONFIDENCE_NOTE`, `uniform_axis`
  (`drag_tables.py:86`).
- Produces:
  - `@dataclass(frozen=True) class LiftBranch`: `alpha0_rad, dalpha_rad, n_alpha, log_re0,
    dlog_re, n_re, flap0_rad, dflap_rad, n_flap` (floats and ints of the uniform axes) and `cl`
    `(n_flap, n_re, n_alpha)` float64, read-only.
  - `lift_branch_of(table: SectionTable, setting: str) -> LiftBranch`.
  - `@dataclass(frozen=True) class ViscousLine`: `a_v` `(n_re,)` per rad, `alpha_0v` `(n_re,)`
    rad, `tau_v` `(n_re,)` (NaN when the table has one flap node), `notes: tuple[str, ...]`.
  - `fit_viscous_line(branch: LiftBranch, confidence: NDArray, name: str) -> ViscousLine`.
  - `read_cl(branch: LiftBranch, alpha_rad: ArrayLike, log_re: ArrayLike, flap_rad: ArrayLike)
    -> NDArray[np.float64]`: trilinear, clamped at each axis end.
  - `WINDOW_ALPHA_DEG = 4.0`, `WINDOW_FLAP_DEG = 5.0`.

- [ ] **Step 1: Write the failing tests**

```python
def test_fit_gives_back_a_linear_table():
    # cl = 5.8 * (alpha - (-0.035) + 0.55 * flap) on the axes of a real table, every Re node.
    branch = linear_branch(a=5.8, alpha_0=-0.035, tau=0.55)
    line = fit_viscous_line(branch, full_confidence(branch), "linear")
    assert np.allclose(line.a_v, 5.8, rtol=1e-12)
    assert np.allclose(line.alpha_0v, -0.035, atol=1e-12)
    assert np.allclose(line.tau_v, 0.55, rtol=1e-12)
    assert line.notes == ()

def test_fit_uses_only_the_window():
    # Outside |alpha| <= 4 deg or |flap| <= 5 deg the table is set to 99: no change of the fit.

def test_low_confidence_in_the_window_gives_a_note():
    # one point in the window with confidence 0.4 -> one note naming the table, Re node, alpha, flap

def test_slope_of_zero_or_less_is_refused():
    with pytest.raises(InvalidDefinition, match="a_v"):
        fit_viscous_line(linear_branch(a=0.0, alpha_0=0.0, tau=0.5), ...)

def test_flap_efficiency_of_zero_or_less_is_refused():   # match="tau_v"

def test_one_flap_node_gives_nan_tau():
    # a table with flap axis (0,) fits a_v and alpha_0v; tau_v is NaN.

def test_read_cl_is_exact_on_nodes_and_clamped_outside():
    # node values exact; alpha 30 deg reads the 20 deg column.
```

- [ ] **Step 2: Run** `pixi run pytest -q tests/solver/test_lift_tables.py` — Expected: FAIL (module missing).
- [ ] **Step 3: Implement** `lift_branch_of`, `fit_viscous_line`, `read_cl` in `solver/lift_tables.py`. The fit is least squares of `cl = A alpha + B flap + C` over the window points of one Reynolds node; `a_v = A`, `alpha_0v = -C / A`, `tau_v = B / A` (`walree1999` eq. 2.86 written as `C_lv = a_v (alpha - alpha_0v + tau_v delta)`). Angles in rad inside; the table axes are in deg and rad as `SectionTable` gives them.
- [ ] **Step 4: Run** the same command — Expected: PASS.
- [ ] **Step 5: Commit** `git add src/hydrosandbox/solver/lift_tables.py tests/solver/test_lift_tables.py && git commit -m "lift_tables: lift branch, viscous line fit (window +-4 deg, +-5 deg flap), read_cl"`

### Task 2: Potential 2-D values of each strip

**Files:**
- Modify: `src/hydrosandbox/solver/lift_tables.py`
- Test: `tests/solver/test_lift_tables.py`

**Interfaces:**
- Consumes: `Layout` (`solver/layout.py:94`: `ring_strip`, `ring_chord_index`, `ring_flap`,
  `corners`, `collocation`, `normals`, `te_ring`, `strip_flap`, `hinge_point`, `hinge_axis`),
  `Layout.geometry(angles)` for the kinematic normals at a flap angle.
- Produces: `strip_potential(layout: Layout) -> tuple[NDArray, NDArray]`: `alpha_0p` `(S,)` rad,
  `tau_p` `(S,)` (NaN for a strip with no flap).

The 2-D lattice of a strip (`katz1991` §11.1.1, discrete vortex method): its chordwise rings, in
the strip's chord plane; one point vortex at the quarter point and the collocation at the
three-quarter point of each ring (the ring corners give the panel ends; the normals are the ring
normals projected on the chord plane). `alpha_0p`: the onset angle that gives zero total
circulation. `tau_p`: `-d alpha_0 / d delta` from the kinematic normals at flap angles +1 deg and
-1 deg (central difference; the lattice is linear, so the step size changes only round-off).

- [ ] **Step 1: Write the failing tests**

```python
def test_flat_strip_has_zero_lift_angle_zero():
    assert np.allclose(strip_potential(flat_rectangle_layout())[0], 0.0, atol=1e-12)

def test_parabolic_camber_one_ring_is_exact():
    # katz1991 §11.1.1 / walree1999 lumped vortex: one element is exact for a parabolic arc.
    # Thin-airfoil zero-lift angle of a parabolic arc of camber m (katz1991, find the eq. there
    # and cite it in the test docstring): alpha_0 = -2 m.
    alpha_0p, _ = strip_potential(parabolic_layout(camber=0.04, chord_rings=1))
    assert np.allclose(alpha_0p, -0.08, rtol=1e-9)

def test_flap_efficiency_goes_to_thin_airfoil_value():
    # 25 % flap, chordwise rings 4, 8, 16: tau_p moves monotonically to the thin-airfoil value
    # (katz1991, cite eq.); record the three errors in the test docstring; assert the 16-ring
    # error is below the 4-ring error and below 0.02.

def test_strip_with_no_flap_has_nan_tau():
```

- [ ] **Step 2: Run** `pixi run pytest -q tests/solver/test_lift_tables.py -k potential or flat or parabolic or flap_eff` — Expected: FAIL.
- [ ] **Step 3: Implement** `strip_potential` (vectorised per strip; no Warp).
- [ ] **Step 4: Run** the same — Expected: PASS. If the thin-airfoil equation is not found in the corpus, stop and report (do not write it from memory).
- [ ] **Step 5: Commit** `git commit -m "lift_tables: strip_potential, 2-D discrete vortex of the strip's own rings (katz1991 11.1.1): alpha_0p, tau_p"`

### Task 3: Strip lift record, the `Solve` fields, the host read

**Files:**
- Modify: `src/hydrosandbox/solver/lift_tables.py`, `src/hydrosandbox/mesh/solve.py:157,288-460,580-600`,
  `src/hydrosandbox/solver/reference/step.py:135-197` (`FlowSettings`),
  `src/hydrosandbox/sim/simulator.py:595-620`
- Test: `tests/solver/test_lift_tables.py`, `tests/mesh/test_solve.py` (or the existing test file of `Solve`)

**Interfaces:**
- Consumes: Tasks 1 and 2; `strip_tables`, `match_strips`, `StripTables.strip_table`,
  `strip_mix` (`drag_tables.py:391-495`).
- Produces:
  - `@dataclass(frozen=True, eq=False) class StripLift`: `mode: Literal["factors", "coupled"]`,
    `passes: int`, per table `T`: the `LiftBranch` axes and `cl` packed as `StripTables` packs drag
    (`(T, Fmax, Rmax, Amax)`), `a_v, alpha_0v, tau_v` `(T, Rmax)`; per strip: `strip_table`
    `(S, 2)`, `strip_mix` `(S,)` (the same as `StripTables`), `alpha_0p, tau_p` `(S,)`;
    `viscosity_m2s`. Read-only arrays.
  - `strip_lift(craft, lay, solve, tables: StripTables) -> tuple[StripLift | None, tuple[str, ...]]`:
    None when `solve.lift == "lattice"`; the notes of Task 1.
  - `@dataclass(frozen=True) class StripFactors`: `f_s, f_d, incidence_rad` `(S,)`;
    `clamped: NDArray[np.bool_]` `(S,)`.
  - `read_factors(lift: StripLift, speed_ms: ArrayLike, chord_m: ArrayLike) -> StripFactors`:
    Reynolds `speed * chord / viscosity`, linear in log Re, clamped at the axis; mix of the two
    tables linear in `strip_mix` on `a_v, alpha_0v, tau_v`; then `f_s = a_v / (2 pi)`,
    `f_d = tau_v / tau_p` (1 where `tau_p` is NaN), `incidence_rad = alpha_0p - alpha_0v`.
  - `Solve.lift: Literal["lattice", "factors", "coupled"] = "factors"`,
    `Solve.lift_passes: int = 2` (an int of 1 or more, else refused); both appended to
    `_VISCOUS_FIELDS`; the `Solve` text (`:580-600`) prints `lift: factors` and, for coupled,
    `lift: coupled, 2 passes` only when `tables` is not None.
  - `FlowSettings.lift: StripLift | None = None` (docstring as for `tables`).
  - `viscous_id` of a `Solve` with `tables=None` is the id of today: the two new fields are left
    out of the id when `tables` is None.

- [ ] **Step 1: Write the failing tests**

```python
def test_viscous_id_with_no_tables_does_not_change():
    assert Solve().viscous_id == KNOWN_ID_OF_TODAY   # read the value on main before the change

def test_lift_fields_change_the_id_with_tables():
    ids = {Solve(tables=T, lift=m).viscous_id for m in ("lattice", "factors", "coupled")}
    assert len(ids) == 3

def test_lift_passes_of_zero_is_refused():

def test_factors_of_a_table_equal_to_the_lattice_are_one():
    # table made as 2 pi (alpha - alpha_0p + tau_p flap) for the strip's own alpha_0p, tau_p
    f = read_factors(lift, speed_ms, chord_m)
    assert np.allclose(f.f_s, 1, rtol=1e-12) and np.allclose(f.f_d, 1, rtol=1e-12)
    assert np.allclose(f.incidence_rad, 0, atol=1e-12)

def test_mixed_strip_mixes_the_fit_values():          # Review Focus 1
def test_speed_out_of_the_axis_is_clamped_and_flagged(): # Review Focus 2: clamped True
```

- [ ] **Step 2: Run** `pixi run pytest -q tests/solver/test_lift_tables.py tests/mesh/test_solve.py` — Expected: FAIL.
- [ ] **Step 3: Implement** the record, the read, the fields, and the build in `Simulator` (`simulator.py:595-620`: `strip_lift(...)` after `strip_tables`, its notes in the build health lines, `FlowSettings(..., lift=...)`).
- [ ] **Step 4: Run** the same — Expected: PASS. Also run the focused tests of `Solve` text and ids that exist today (`command grep -rln "viscous_id" tests`).
- [ ] **Step 5: Commit** `git commit -m "lift: StripLift, read_factors, Solve.lift (default factors) and lift_passes in viscous_id, unchanged id with no tables"`

### Task 4: Part A in the reference engine

**Files:**
- Modify: `src/hydrosandbox/solver/reference/step.py:427-483,693-840`,
  `src/hydrosandbox/solver/reference/kernels.py:620-653` (`solve_steady`),
  `src/hydrosandbox/sim/simulator.py:314-360` (`captive_solve`)
- Test: `tests/solver/reference/test_lift_a.py`

**Interfaces:**
- Consumes: Task 3 (`read_factors`, `StripFactors`, `FlowSettings.lift`).
- Produces:
  - `@dataclass(frozen=True) class RingLift`: `normals_kinematic` `(R, 3)` (the ring normal turned
    by `f_d * delta` about the moved hinge axis, Rodrigues as `Layout.geometry`), `scale` `(R,)`
    (`f_s` of the strip, 1 for a strip with no table), `incidence_rad` `(R,)` (of the strip, 0 for
    no table), `speed_ms` `(R,)` (the strip speed).
  - `ring_lift(layout, geometry, factors: StripFactors, speed_ms: NDArray, flap: NDArray) -> RingLift`.
  - `right_side(..., lift: RingLift | None = None)`: with a `RingLift`, `-(scale * (onset .
    lift.normals_kinematic + speed * incidence_sign * incidence_rad) + wake . normals)`, where the
    sign is fixed by the test `test_added_incidence_equals_a_turn_of_the_onset` below.
  - `collocation_onset`: the flap-rate term uses `f_d * flap_rate` and `lift.normals_kinematic`
    when a `RingLift` is given.
  - `solve_steady(..., lift: RingLift | None = None)` with the same rule.
  - Strip speed: `|onset_at(moved.strip_point) - strip_velocity|`, the value the drag read uses
    (`step.py` drag phase); factors read once per step, before the right side.

- [ ] **Step 1: Write the failing tests** (rectangular wing of aspect ratio 8, `tests/data` builder used by the drag tests)

```python
def test_unit_factors_give_the_lattice_result():                       # C1
    # a table equal to the lattice line (Task 3 helper): gamma equal within 1e-12 relative
def test_slope_factor_scales_the_lift():                               # C2
    # f_d = 1, incidence 0, one f_s = 0.9 on all strips: captive lift = 0.9 x lattice lift, rtol 1e-12
def test_added_incidence_equals_a_turn_of_the_onset():
    # incidence 0.01 rad on all strips, f_s = 1: lift equal, rtol 1e-9, to the lattice at
    # alpha + 0.01 rad (rotate the onset in the plane of chord and normal)
def test_flap_factor_equals_a_smaller_flap():
    # f_d = 0.6, flap 10 deg: gamma equal to the lattice at flap 6 deg, rtol 1e-12
def test_flap_rate_term_is_scaled_by_f_d():
def test_no_tables_calls_no_lift_code(monkeypatch):    # tables=None: ring_lift never called
```

- [ ] **Step 2: Run** `pixi run pytest -q tests/solver/reference/test_lift_a.py` — Expected: FAIL.
- [ ] **Step 3: Implement** `ring_lift`, the `right_side` / `collocation_onset` / `solve_steady` argument, the call in `step` (between geometry and right side) and in `captive_solve`.
- [ ] **Step 4: Run** the same, then the focused reference guard set: `pixi run pytest -q tests/solver/reference -m "not reference_slow"` — Expected: PASS except tests that read frozen keys of crafts with tables (they change; Task 8 rules them). List them in the report; do not update keys here.
- [ ] **Step 5: Commit** `git commit -m "reference: part A in right side and captive (f_s on kinematic part, flap turned by f_d delta, added incidence alpha_0p - alpha_0v), C1 C2 exact"`

### Task 5: Part A in the Warp engine (twin)

**Files:**
- Create: `src/hydrosandbox/solver/device/_lift_kernels.py`, `src/hydrosandbox/solver/device/lift.py`
- Modify: `src/hydrosandbox/solver/device/arrays.py` (device copy of `StripLift`),
  `src/hydrosandbox/solver/device/step.py:439-667` (`DeviceEngine.__init__`, `_launch`),
  `src/hydrosandbox/solver/device/_wake_kernels.py:319-329` (`right`),
  `src/hydrosandbox/solver/device/captive.py:184-241` (`steady_right`, captive launches),
  `src/hydrosandbox/solver/device/geometry.py` (flap-rate term, if it is there)
- Test: `tests/solver/device/test_lift_a.py`

**Interfaces:**
- Consumes: Task 4 (`RingLift` rule), `DeviceLayout`, `StepGeometry`.
- Produces: `launch_lift_factors(dl, inputs, geometry, lift_dev, out: RingLiftArrays, device)`
  with `RingLiftArrays`: `normals_kinematic` vec3 `(R,)`, `scale`, `incidence_rad`, `speed_ms`
  fp32 `(R,)`, `clamped` int32 `(S,)`. Called in `_launch` and the captive launches between
  `launch_geometry` and `launch_right_side`; `right` and `steady_right` take the four arrays.
  With `settings.lift is None` the launch is not recorded and the kernels get the geometry normals,
  scale 1, incidence 0 (one constant array set at build), so the graph of a solve with no tables
  has the same kernels as today plus no new launch.
- [ ] **Step 1: Write the failing tests**

```python
def test_twin_captive_lift_factors(case):        # boat, MiniPOC, kitefoil with tables; C6
    # reference vs Warp captive part wrench within RUN_BAND (1e-4), as compare.py does today
def test_twin_march_lift_factors(case):          # 20 steps, boat with flap motion; C6
def test_no_tables_graph_has_no_lift_launch():
```

- [ ] **Step 2: Run** `pixi run pytest -q tests/solver/device/test_lift_a.py` — Expected: FAIL.
- [ ] **Step 3: Implement** the kernels (one thread per strip for the factor read; one per ring for `RingLift`).
- [ ] **Step 4: Run** the same — Expected: PASS. Then measure, not gate: `pixi run python scripts/measure_step.py` for the MiniPOC at 6 m/s (heavy-job wrapper); write the median in the task report.
- [ ] **Step 5: Commit** `git commit -m "warp: part A twin (lift factor kernels before right side, captive and march), twins within RUN_BAND, MiniPOC median <value> ms"`

### Task 6: Part B in the reference engine

**Files:**
- Modify: `src/hydrosandbox/solver/lift_tables.py`, `src/hydrosandbox/solver/reference/step.py`
  (`FlowState`, `step`), `src/hydrosandbox/sim/simulator.py` (`captive_solve`),
  `src/hydrosandbox/sim/validity.py:142-260` (health lines)
- Test: `tests/solver/reference/test_lift_b.py`

**Interfaces:**
- Consumes: Tasks 1, 3, 4.
- Produces:
  - `FlowState.lift_incidence` `(S,)` rad: the sum of the B corrections; zeros in `start`; in
    `copy`, `host_form`, `from_host_form` (array name `lift_incidence`; a host form with no such
    array is refused with `InvalidState`-style message "saved state has no lift_incidence"; Review
    Focus 5).
  - `coupling_pass(lift: StripLift, cl_l, speed_ms, chord_m, flap_rad, factors) -> tuple[NDArray, NDArray]`:
    the correction `d_alpha` `(S,)` and `cl_t - cl_l` `(S,)`, by 6.3 steps 2-4:
    `alpha_e = cl_l / a_v + alpha_0v - tau_v delta`, `cl_t = read_cl(...)`,
    `d_alpha = omega (cl_t - cl_l) / a_v` with `omega = 1` (`COUPLING_RELAXATION = 1.0`).
    `cl_l` with `speed_ms == 0` is 0 (no division; Review Focus 4).
  - In `step` with `lift.mode == "coupled"`: the solve of A starts with `incidence_rad +
    state.lift_incidence`; then `lift.passes` times: `coupling_pass`, add `d_alpha` to the strip
    incidence, right side, solve. The residual after the last pass is in `StepOutput.lift_residual`
    (float, the largest `|cl_t - cl_l|` over strips with a table).
  - Captive: one pass after each of the `CAPTIVE_SOLVES` solves (the same count as Warp; the
    reference does not stop early, so the twins run the same passes).
  - Health: `lift coupling: residual {r:.4f} above 0.005 in cl` when `lift_residual > 0.005`;
    the outside-branch line of 19.36 (`DragCheck`) adds ", lift coupled" when the mode is coupled.
- [ ] **Step 1: Write the failing tests**

```python
def test_converged_strip_lift_equals_the_table():          # C3
    # rectangular foil aspect ratio 40, table with a slope change; captive coupled: middle strip
    # cl within 0.005 of read_cl(alpha_e)
def test_factors_slope_on_the_middle_strip():               # C3, A part: slope ratio = f_s, rtol 1e-3
def test_lift_incidence_is_a_state():                       # copy, host form round trip, exact
def test_old_host_form_is_refused_with_a_message():         # Review Focus 5
def test_zero_speed_gives_no_fault():                       # Review Focus 4
def test_residual_line_above_band():
```

- [ ] **Step 2: Run** `pixi run pytest -q tests/solver/reference/test_lift_b.py` — Expected: FAIL.
- [ ] **Step 3: Implement.** If C3 does not reach 0.005 at `lift_passes=2` in attached flow, follow 6.3 ("When a measurement of the plan fails"): raise `K` in the test case only, record the count; stop for Denis only if no `K` under the 4 ms gate reaches the band (the gate is measured in Task 7).
- [ ] **Step 4: Run** the same — Expected: PASS.
- [ ] **Step 5: Commit** `git commit -m "reference: part B coupling (alpha method, omega 1, fixed passes, lift_incidence state), C3 residual <value>"`

### Task 7: Part B in the Warp engine (twin)

**Files:**
- Modify: `src/hydrosandbox/solver/device/_lift_kernels.py`, `lift.py`, `step.py`
  (`_StateArrays` with `lift_incidence`, `_launch`, `host_state`, `state_from_host`, `commit`),
  `captive.py`, `_step_kernels.py` (`pack`: the residual into the out block)
- Test: `tests/solver/device/test_lift_b.py`

**Interfaces:**
- Consumes: Task 6 rule and names.
- Produces: `launch_coupling_pass(dl, lift_dev, solver_x, ring_lift, strip_incidence, residual, device)`;
  `lift.passes` copies of (pass, right side, solve) recorded in the graph after the first solve;
  `DeviceStepOutput.lift_residual`.
- [ ] **Step 1: Write the failing tests**

```python
def test_twin_captive_coupled(case):   # boat, MiniPOC; C6 RUN_BAND
def test_twin_march_coupled():         # 20 steps boat with flap motion; C6 RUN_BAND
def test_device_state_has_lift_incidence_round_trip():
```

- [ ] **Step 2: Run** `pixi run pytest -q tests/solver/device/test_lift_b.py` — Expected: FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** the same — Expected: PASS. Measure the MiniPOC median at 6 m/s with `lift="coupled"`, `lift_passes=2` (C8). Above 4 ms: stop and report (gate).
- [ ] **Step 5: Commit** `git commit -m "warp: part B twin (2 fixed passes in graph, lift_incidence state), twins within RUN_BAND, MiniPOC median A <a> ms, B <b> ms"`

### Task 8: Frozen baseline change, kept tests, design texts

**Files:**
- Modify: frozen keys through `tests/baseline/update.py --change`; `tests/baseline/rulings.md`
  (new section `## 2026-12-xx: <crafts>`, `kind: change`, prefixes, keys changed, one digest per
  craft, ruling line "lift corrections design D1: lift=factors default with tables"); the trim and
  stage-3 tests that read values from the store (list them from the Task 4 report);
  `docs/superpowers/specs/2026-11-19-simulator-design.md` (new 19.37 pointing to the lift design;
  19.36 text "the lift is that of the lattice" and §9.6 amended; the 19.36 transition default
  `tripped` closed by D2).
- Test: `tests/baseline/test_frozen_keys.py`, the listed tests.
- [ ] **Step 1:** Run `pixi run python tests/baseline/update.py --change ...` (read its `--help`; route (a) of the step-time work) under the heavy-job wrapper; write the section with digests in the same commit.
- [ ] **Step 2:** Run `pixi run pytest -q tests/baseline` — Expected: PASS. A key of a craft with no tables that changes is a fault: stop and find the cause.
- [ ] **Step 3:** Update the kept trim values and texts; run those tests — Expected: PASS.
- [ ] **Step 4: Commit** `git commit -m "baseline: lift=factors change section, <n> keys of <crafts> with digests; 19.37 and 19.36 text"`

### Task 9: Records C4, C5, C7, C8, C9

**Files:**
- Create: `scripts/validate_lift.py`, `docs/validation/lift.md`, `docs/validation/lift.json`
- Test: `tests/validation/test_lift_record.py` (reads the JSON; checks the bands that exist: C6
  values below 1e-4, C8 medians below 4 ms, B residuals recorded; no band on C4, C5, C9)
- [ ] **Step 1:** Write `validate_lift.py` with one function per check: `c4_a_against_b(case)` (boat, MiniPOC, kitefoil captive, attached range: lift of `factors` and `coupled`, the difference in per cent), `c5_table_slopes()` (NeuralFoil slope of the stores against the RANS slopes of `docs/validation/rans_section.md`, POC Re 1e6 and 3e6, MiniPOC 6e5), `c7_free_flights()` (boat and MiniPOC stage-2c flights with `coupled`: faults, residual per step), `c8_step_time()`, `c9_kitefoil()` (the 19.36 rows with each mode, `scripts/validate_stage2a.py` `_kitefoil_case`).
- [ ] **Step 2:** Run it once under the heavy-job wrapper; write `lift.md` (ASD-STE100; measured values only, each with the command that made it) and `lift.json`.
- [ ] **Step 3:** Write and run the record test — Expected: PASS.
- [ ] **Step 4: Commit** `git commit -m "validation: lift record C4 A vs B <x>%, C5, C7 flights no fault, C8 <a>/<b> ms, C9 kitefoil"`

### Task 10: C10 Wadlin and C11 64A309 (data digitised again)

**Files:**
- Create: `tests/validation/data/wadlin1955_ar10.json`, `tests/validation/data/grumman1965_64a309_flap.json`,
  `tests/data/crafts/wadlin_ar10.py` (test craft), section tables for NACA 64A412 and 64A309 with
  `scripts/make_tables.py` (pixi env `tables`), into the store
- Modify: `scripts/validate_lift.py` (`c10_wadlin()`, `c11_flap_section()`), `docs/validation/lift.md`, `lift.json`
- [ ] **Step 1:** With marine-alexandria `get_image`, read `wadlin1955` Fig. 7 (aspect ratio 10, lift against incidence, depth 3.84c) and Fig. 10 (slope and zero-lift angle against Re), and `grumman1965` Fig. 3.3.5-1 and 3.3.5-2. For each figure write the axis calibration (two known ticks per axis), the points, the source, page and figure, and the scatter you can read, into the JSON. No number from fcs-sandbox2.
- [ ] **Step 2:** Build the test craft (rectangular, aspect ratio 10, chord 8 in = 0.2032 m, NACA 64A412 from the coordinates of `wadlin1955` Table I, no twist, no strut) and the two tables.
- [ ] **Step 3:** Run `c10_wadlin` (three modes; the speeds of Fig. 7; slope and zero-lift against Re as Fig. 10) and `c11_flap_section` (table slope, zero-lift angle and flap efficiency against the figures); write the rows and the free-surface note at 3.84c into `lift.md`.
- [ ] **Step 4: Commit** `git commit -m "validation: C10 wadlin1955 AR10 (<n> points re-digitised), C11 grumman1965 64A309 flap, recorded, no band"`

### Final

- [ ] Run `pixi run test-all` and `pixi run test-reference` one time each on the final tree (heavy-job wrapper is in the task). Report pass/fail counts as measured.
- [ ] Update the "Results" block of the lift design with the measured values, the rulings of the run and what waits for Denis.
