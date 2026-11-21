# Stage 2a Closure: Free Tip Width, Ring Normal, Bands as Decided — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** The stage 1 lattice gets the free tip width of the source and the ring normal at the collocation point; the bands of stage 2a are worded as decided on 2026-11-22, the held bands on the oscillating wing run, and the record is made again.

**Architecture:** Two changes of `hydrosandbox.mesh.lattice` (the spanwise stations and the normals), with their callers: the mesh plan record, the loft stations, one gate text, the project document, the saved craft, the test wings. Then the validation tests and the record script follow the new layout. The reference solver does not change.

**Tech Stack:** Python 3.14, NumPy 2 (fp64), pixi, pytest, basedpyright, ruff. No GPU.

**Spec:** `docs/superpowers/specs/2026-11-19-simulator-design.md`, section 19.11 (decisions of 2026-11-22), with 19.7 and 19.10 for the bands and the values before the change. Scratch probe of the two rules (not project code): `~/claude-scratch/2026-11-22/lattice-plan/probe.py`.

## Global Constraints

- pixi is the only package manager. Python 3.14. The package imports numpy and the standard library only. No new dependency.
- Body axes: +x forward, +y starboard, +z down. SI units; a field name carries its unit. Angles in radians.
- Do not invent physics. Each rule and each threshold in this plan names its source. Where the plan gives no source for a number you need, stop and report; do not choose one.
- Refactors delete the old surface and move the callers in the same commit. No shim: a mesh plan document that holds `tip_cosine` is refused as an unknown key, with the nearest name.
- A band of this plan is hard. If a band fails, report the numbers. Do not change the band, the resolution, the wake length, `te_fraction` or `tip_inset` to pass, and do not add an expected-failure mark: a mark needs a decision of Denis (design 19.11, item 4).
- A gate of a saved craft that fails after a change is reported with its table. Do not change a gate limit or a plan value of a saved craft to pass.
- The reference solver (`src/hydrosandbox/solver/`) is not changed by this plan. If a task seems to need a change there, stop and report.
- A refused input raises an `HsError` subclass that names each wrong key, the nearest name and the declaration site, as in stage 1.
- Comments, docstrings, error texts and reports: Simplified Technical English. Ruff E501 is on for `src`, `scripts`, `vessels`, `examples`.
- Commits: stage by path, one line (subject plus load-bearing facts and numbers), no co-author line. Never stage a file of `.trail/` and never run `trail note`.
- Each task ends with `pixi run test`, `pixi run lint` and `pixi run typecheck` clean. Tasks 3 to 5 also run `pixi run test-validation`.
- Large or lasting scratch files go to `~/claude-scratch/2026-11-22/stage2a-closure/`, not to `/tmp`.

## Review Focus

1. A mesh plan document written before this plan (it holds `tip_cosine`): loading it must fail with `UnknownKeys` that names `tip_cosine` and the nearest name, not with a `TypeError`. Test in Task 2.
2. `tip_inset` outside `0 <= tip_inset < 1`, a bool, or a not-a-number: refused at `PartPlan` with the field name. Test in Task 2.
3. A part with one strip and two free tips (the least case: `w = L / (1 + 2 * tip_inset)`), and a part whose flap ends at the tip (the flap strips must still be found by their middle `eta`). Tests in Task 2.
4. A user who reads `LatticeMesh.eta` as "0 at the first section, 1 at the last": with an inset it starts above 0 and ends below 1. The docstring must say so, the loft must still reach the two tips, and `hs.export` must still write the files. Tests in Task 2.
5. A twisted and tapered part: the new normal must stay unit, on the upper side, and within the `normals` gate; a flat part must keep its old normal to round-off. Tests in Task 1.

---

## File structure

| File | Change |
|---|---|
| `src/hydrosandbox/mesh/lattice.py` | Normal on the aft half of each panel (Task 1); spanwise stations with the free tip width, no cosine spacing (Task 2) |
| `src/hydrosandbox/mesh/plan.py` | `PartPlan.tip_inset` in place of `tip_cosine`; `with_`; the table of `__str__` (Task 2) |
| `src/hydrosandbox/mesh/mesh.py` | The loft stations: the lattice stations plus the two tips (Task 2) |
| `src/hydrosandbox/mesh/gates.py` | `ring_min_width`: no tip-cosine text (Task 2) |
| `src/hydrosandbox/project/document.py`, `docs/interface.md` | The stored form and the interface page follow `PartPlan` (Task 2) |
| `vessels/minipoc/project/`, `vessels/kitefoil/project/` | Written again by their `define` modules (Task 2) |
| `src/hydrosandbox/validation/wings.py` | Sections only where the shape needs them; `tip_inset` argument (Task 3) |
| `tests/validation/test_steady_bands.py`, `test_unsteady_bands.py`, `tests/validation/data/stage2a_reference.json` | Bands of design 19.11 (Tasks 3 and 4) |
| `scripts/validate_stage2a.py`, `scripts/crosscheck_ptera.py`, `docs/validation/stage2a.md`, `.json` | The record with the new lattice (Task 5) |
| `README.md`, design section 19.12 | Results (Task 5) |

---

### Task 1: The normal of a ring, on the aft half of its panel

**Files:**
- Modify: `src/hydrosandbox/mesh/lattice.py` (module docstring, `LatticeMesh` docstring, `lattice`)
- Test: `tests/mesh/test_lattice.py`; other tests that pin a normal of a cambered part

**Interfaces:**
- Consumes: `mean_surface(part, eta, x_over_c) -> (nodes, upper)` of `hydrosandbox.mesh.stations`.
- Produces: `LatticeMesh.normals` (n_span, n_chord, 3) with the new meaning. No field is added or renamed.

The rule (design 19.11, item 1b; `katz1991` Eq. 11.3; `walree1999` eq. 2.53): with `half = mean_surface(part, eta, 0.5 * (x_over_c[:-1] + x_over_c[1:]))[0]`, the quadrilateral of ring `(i, j)` has the corners `half[i, j]`, `nodes[i, j + 1]`, `nodes[i + 1, j + 1]`, `half[i + 1, j]`. Its normal is the unit cross product of its two diagonals, turned to the upper side with the same test as today. The ring nodes, the collocation points and the winding do not change.

- [ ] **Step 1: Write the failing tests** in `tests/mesh/test_lattice.py`:
  - `test_normal_of_a_parabolic_camber_line_has_the_slope_at_the_collocation_point`: an untwisted rectangular foil along y with the parabolic camber line `z_c / c = 4 f x (1 - x)`, `f = 0.025` (build the airfoil with at least 401 points on each side so that linear interpolation is not the limit), `chordwise` 2, 3 and 4. For each ring, with `x_c` the chord fraction of its collocation point (`x_over_c[j] + 0.75 * (x_over_c[j + 1] - x_over_c[j])`), the exact unit normal is `(s, 0, -1) / sqrt(1 + s^2)` in body axes with `s = +4 f (1 - 2 x_c)` (corrected in the run: the first text had the opposite sign) (the chord goes along -x and the upper side is -z; derive the sign from the node coordinates in the test and state it in a comment). Assert `np.allclose(normals, exact, atol=2e-5)`.
  - `test_flat_panel_normal_is_not_the_normal_of_a_cambered_ring`: the same foil, `chordwise=2`: the angle between `normals[0, 0]` and the diagonal normal of the whole panel `nodes[0:2, 0:2]` is `2 f / N` radians within 5 % (0.025 rad).
  - `test_normals_of_a_flat_twisted_tapered_part_are_unit_and_on_the_upper_side`: a foil with a flat section, taper 2 to 1 and twist 0 to 5 degrees: `|n| = 1` to 1e-12, `n . upper > 0`, and the angle of each normal to the diagonal normal of its whole panel is below 0.01 rad (the surface is ruled, not flat, so the two are not equal).
  - `test_normals_of_a_flat_untwisted_part_do_not_change`: for the flat strut of the existing tests, the normals equal the whole-panel diagonal normals to 1e-12.
- [ ] **Step 2: Run them.** `pixi run pytest -q tests/mesh/test_lattice.py` — the first two fail.
- [ ] **Step 3: Implement** the rule in `lattice`. Update the module docstring ("Ring and collocation placement") and the `normals` line of the `LatticeMesh` docstring: the normal is the normal of the mean surface at the collocation point, by the aft half of the panel; name the two sources; say that it is also the direction of the unsteady force term and that it differs from the flat-panel normal by `2 (f/c) / N` rad at most for a parabolic camber line.
- [ ] **Step 4: Run the whole default suite** (`pixi run test`). A test that pinned a flat-panel normal of a cambered part gets its new value with a comment that names the rule; a test of a flat part must pass with no change. List each changed expectation in the report with the old and the new value.
- [ ] **Step 5: Measure, for the report** (scratch script, not committed): the wing `rectangular(aspect_ratio=6, chord_m=0.1, chordwise=N, spanwise=16, speed_ms=6, camber_ratio=0.025)` captive at zero incidence, lift coefficient for N = 2, 3, 4, 8 against N = 32 (as `steady_coefficients` of `scripts/validate_stage2a.py`). Before this task the record has -47.45 %, -30.36 %, -21.89 %, -9.35 %; the probe of the rule gave about -1.2 %, -0.5 %, -0.3 %, -0.03 % (with another spanwise layout). Report the four values. A value above 3 % in size means the rule is not as specified: stop and report.
- [ ] **Step 6: Lint, type check, commit.** `git add src/hydrosandbox/mesh/lattice.py tests/...` then one line with the four measured values.

---

### Task 2: The free tip width in the mesher; `tip_cosine` deleted; saved craft written again

**Files:**
- Modify: `src/hydrosandbox/mesh/plan.py`, `src/hydrosandbox/mesh/lattice.py`, `src/hydrosandbox/mesh/mesh.py`, `src/hydrosandbox/mesh/gates.py`, `src/hydrosandbox/project/document.py` (only if the stored form is not derived from the dataclass), `docs/interface.md`, `src/hydrosandbox/validation/wings.py` and `tests/helpers.py` (the two `tip_cosine=False` become `tip_inset=0.0`: no value of an existing solver or validation test may move in this task)
- Modify by their tools: `vessels/minipoc/project/*`, `vessels/kitefoil/project/*`
- Test: `tests/mesh/test_plan.py`, `tests/mesh/test_lattice.py`, `tests/mesh/test_gates.py`, `tests/project/test_document.py`, `tests/vessels/*`, `tests/export/*`

**Interfaces:**
- Produces:
  - `PartPlan(chordwise: int, max_ring_aspect: float = 4.0, tip_inset: float = 0.25)`; `tip_inset` is the free tip width over the strip width, `0 <= tip_inset < 1`, a real number (a bool is refused).
  - `MeshPlan.with_(part, *, chordwise=None, max_ring_aspect=None, tip_inset=None)`.
  - `hydrosandbox.mesh.lattice.TIP_INSET = 0.25`, the default, with its source in the docstring; `PartPlan` uses it.
  - `LatticeMesh.eta`: the stations of the ring edges; with an inset the first is above 0 and the last is below 1.
- Consumes: Task 1.

The rule (design 19.11, item 1a; `walree1999` §2.5): the break points are as today (sections, flap ends). Each end of the part (`eta` 0 and 1) is a free tip. A segment of length `L` (metres along the span) with `n` strips and `t` free tips (0, 1 or 2) has the strip width `w = L / (n + t * tip_inset)`; `n` is the smallest count, 1 or more, with `w <= max_ring_aspect * mean chord / chordwise`. The stations of the segment are the strip edges; at a free tip the first edge is `tip_inset * w` inside the tip. No cosine spacing.

- [ ] **Step 1: Write the failing tests.**
  - `tests/mesh/test_plan.py`: `PartPlan(chordwise=4).tip_inset == 0.25`; `with_(part, tip_inset=0.0)`; each of `tip_inset=-0.1`, `1.0`, `True`, `float("nan")` is refused with the field `tip_inset`; `tip_cosine=False` is a `TypeError` of the constructor (the field is gone); the `__str__` table has the column `tip_inset`.
  - `tests/mesh/test_lattice.py`:
    - `test_one_segment_two_free_tips`: a rectangular foil of span 1.0 m, chord 0.1 m, `PartPlan(chordwise=4, max_ring_aspect=...)` chosen for 8 strips: `eta == (0.25 + arange(9)) / 8.5` to 1e-12; all ring widths equal `1.0 / 8.5` m; the first node is `0.25 / 8.5` m from the tip section.
    - `test_one_strip_two_free_tips`: `max_ring_aspect` large: one strip, `eta == [0.25 / 1.5, 1.25 / 1.5]`.
    - `test_tip_inset_zero_gives_equal_strips_to_the_tips`: `tip_inset=0.0`: `eta == linspace(0, 1, 9)`.
    - `test_three_segments`: a foil with 4 sections at y = 0, 0.2, 0.7, 1.0 m: the middle segment has strips of `0.5 / n` m with no inset; the first has `0.2 / (n + 0.25)`; the stations at 0.2 and 0.7 are kept to 1e-12.
    - `test_flap_to_the_tip`: a flap with `eta_from=0.5`, `eta_to=1.0`: the `flap` array marks every strip whose middle is above 0.5, the last strip included.
    - `test_strip_count_is_the_smallest_within_the_aspect_limit`: for 5 values of `max_ring_aspect`, the widest ring is within the limit and one strip less is not.
    - Delete the tests of the cosine spacing.
  - `tests/mesh/test_gates.py`: the test of the tip-cosine message is deleted; a narrow strip of a segment still gets the "uniform spacing of its segment" text.
  - `tests/project/test_document.py`: a plan with `tip_inset=0.1` round-trips; a document with the key `tip_cosine` raises `UnknownKeys` whose text holds `tip_cosine`; a document without `tip_inset` gets 0.25.
  - A mesh test: `hs.mesh_unchecked(vessel, plan).loft_of(part)` has its first and last loop at the tip sections (the leading-edge points of the end loops are the leading edges of the first and last section to 1e-12) when `tip_inset=0.25`.
- [ ] **Step 2: Run them, see them fail.**
- [ ] **Step 3: Implement.**
  - `plan.py`: the field, its check (`0 <= tip_inset < 1`, text: "tip_inset is the free tip width over the strip width: 0 for no inset, 0.25 from walree1999 §2.5, below 1"), `with_`, `__str__`. Delete `tip_cosine`.
  - `lattice.py`: `_spanwise` by the rule; delete `_spacing`, the cosine branch of `_strip_estimate` and of `_segment_spacing`; keep `STRIP_LIMIT` and its error. Module docstring "Spanwise edges" and the `eta` line of `LatticeMesh` rewritten.
  - `mesh.py`: the loft gets `eta` = the lattice stations with 0.0 put in front when the first is above `SAME_ETA` and 1.0 put behind when the last is below `1 - SAME_ETA`.
  - `gates.py`: `ring_min_width` loses the tip-cosine branch and its docstring words. Check each other gate that reads `lat.eta` (`_break_points` and the `at_tip` test): a station is "on a break point" only by its value, and the inset stations are not break points; fix what this breaks and say so in the report.
  - Callers: `tests/helpers.py` and `validation/wings.py` pass `tip_inset=0.0`.
  - `docs/interface.md`: make it again by its tool if a tool makes it (find it by the test that checks the page); else edit the two lines.
- [ ] **Step 4: Write the saved craft again.** `pixi run python -m vessels.minipoc.define` and `pixi run python -m vessels.kitefoil.define` (the second takes about 150 s). Both use `MeshPlan.for_vessel`, so each part gets `tip_inset` 0.25. Then `pixi run test` and `pixi run test-cad`. For each craft put in the report: the ring count of each part before and after (before: MiniPOC 182 rings, kitefoil 239 in total), the gate table, and each test expectation that moved. A gate that fails: stop and report (Global Constraints).
- [ ] **Step 5: Pictures.** Write the lattice of each craft with `hs.export` and make one PNG for each craft with `pvpython` (the stage 1 picture function) in `~/claude-scratch/2026-11-22/stage2a-closure/pictures/`. Look at each picture: the lattice of each part must end inside its loft at each tip, with no ring outside. Name the files in the report.
- [ ] **Step 6: Lint, type check, commit** (one commit; the saved craft files in it).

---

### Task 3: Test wings in the layout of the source; steady bands; Wagner start; the rule for a known failure

**Files:**
- Modify: `src/hydrosandbox/validation/wings.py`, `tests/validation/test_wings.py`, `tests/validation/test_steady_bands.py`, `tests/validation/test_unsteady_bands.py`, `tests/solver/test_unsteady_guard.py` (only if it builds a wing), `scripts/validate_stage2a.py` (`steady` part), `tests/validation/data/stage2a_reference.json`, `README.md` (section "Validation")

**Interfaces:**
- Produces:
  - `rectangular(*, aspect_ratio, chord_m, chordwise, spanwise, speed_ms, sweep_rad=0.0, camber_ratio=0.0, flap_chord_ratio=None, tip_inset=0.25)` and `elliptic(*, aspect_ratio, root_chord_m, chordwise, spanwise, speed_ms, tip_inset=0.25)`, each `-> (Vessel[WingParts], MeshPlan)`. The lattice has `chordwise` by `spanwise` rings and all its strips have one width.
- Consumes: Task 2.

Layout of the wings. With `tip_inset = d` and `M = spanwise`, the strip width is `w = b / (M + 2 d)` for a span `b` between the two end sections.
- `rectangular`: sections only at the two tips, and at y = 0 when `sweep_rad != 0` (then `M` must be even, as today). `max_ring_aspect` is `w * chordwise / chord * (1 + 1e-9)`, so the mesher gives `M` strips in all (`M / 2` in each half of a swept wing).
- `elliptic`: the sections give the chord, so there is one section at each ring edge and the builder makes the inset itself: `M + 1` sections at y = `(k - M / 2) * w` for `k = 0 .. M`, with `w = 0.995 * b / (M + 2 d)` (`_ELLIPTIC_END` = 0.995, as today), each with the chord of the ellipse of span `b` at its y. The part plan of this wing has `tip_inset=0.0`: the end sections are the outer ring edges, `d * w` inside `-+ 0.995 * b / 2`. (A section at each tip would make the mesher interpolate the chord of the outer ring edge between two sections, which is not the ellipse.) The docstring says that the defined part is shorter than the wing by `d * w` at each end and that the coefficients use the area of the full ellipse. `max_ring_aspect` as above with the mean chord of the part.
- The 2-D stand-in (aspect ratio 2000, one strip) is used with `tip_inset=0.0`: its lift for each metre of span divides by the full span.

- [ ] **Step 1: Tests of the wings** (`tests/validation/test_wings.py`): for `rectangular` (unswept and 45 degrees) and `elliptic` with `tip_inset` 0.25 and 0.0, through `hs.mesh`: the ring count is `chordwise x spanwise`; all ring widths along y are equal to 1e-9 relative; the first ring edge is `tip_inset * w` inside the end section; the swept wing has a ring edge at y = 0. Keep the existing tests; move their expectations to the new section layout.
- [ ] **Step 2: Implement the wings.** All callers of the 2-D stand-in pass `tip_inset=0.0` (`tests/validation/test_unsteady_bands.py::_stand_in`, `scripts/validate_stage2a.py::stand_in`, the guard of the default suite). The 3-D callers take the default 0.25 unless this plan says otherwise.
- [ ] **Step 3: Steady bands** (`tests/validation/test_steady_bands.py`; module docstring: the bands of design 19.7 as amended by 19.11):
  - `test_rectangular_wing_chordwise_count`: AR 6, 4 degrees, `spanwise=16`: `chordwise=2` against `chordwise=16`, both run in the test (no file): `abs(lift) <= 0.01 and abs(drag) <= 0.02`, one assertion with the two differences in the text.
  - `test_rectangular_wing_spanwise_count`: AR 6, 4 degrees, `chordwise=8`: `v16`, `v32`, `v64` for `spanwise` 16, 32, 64; the reference is `2 * v64 - v32` for the lift coefficient and for the induced drag coefficient; `abs(lift) <= 0.01 and abs(drag) <= 0.02`. Probe values: -0.28 % and -0.54 %.
  - `test_elliptic_wing_against_lifting_line` and `test_untapered_wings_of_aspect_ratio_4`: unchanged bands (3 %; 2 %), now with the inset layout. Probe for AR 4 unswept: -0.64 %.
  - Delete `test_rectangular_wing_8x16_against_16x32`, the `steady` entry of the reference file and the `--steady` part of the script if nothing else uses them (the file stays for Task 4; an empty file is deleted and Task 4 makes it again).
- [ ] **Step 4: Wagner** (`test_wagner`): the band is 3 % for `U t / c` from 1 to 20 (`inside = travel >= 1.0 - 1e-9`); the message still gives the curve from 0.5. Module docstring and comment say: design 19.11, item 3; the values before one chord are in the record.
- [ ] **Step 5: The rule for a known failure.** Module docstrings of the two band files: replace "a failing band stays in the suite and fails" by the rule of design 19.11 item 4 (three sentences). `README.md`, section "Validation": the same rule, the reworded bands, and the state after this task. No mark is added.
- [ ] **Step 6: Run** `pixi run test-validation` and `pixi run test`. Report each band with its measured value and limit in one table. A band that fails: report it; do not change it.
- [ ] **Step 7: Lint, type check, commit.**

---

### Task 4: The bands on the oscillating wing (the held Task 8b)

**Files:**
- Modify: `scripts/validate_stage2a.py` (part `--unsteady`), `tests/validation/data/stage2a_reference.json`, `tests/validation/test_unsteady_bands.py` (or a new `tests/validation/test_oscillating_wing.py` if the file would pass 400 lines), `tests/validation/test_reference_script.py`

**Interfaces:**
- Consumes: `rectangular` of Task 3; `harmonic`, `lift_drag` of `hydrosandbox.validation.measure`; `wing_heave`, `wing_pitch` of the script if they fit (they are the record cases of the same motions: use one definition of each motion for the record and the bands).
- Produces: `stage2a_reference.json["unsteady"]["rectangular_ar6_16x16"]` with `vessel_id`, `plan_id`, `settings` and, for `heave` and `pitch`, the complex first harmonics `lift` and `force_x` (as `[re, im]`), 12 digits.

The cases (design 19.11, item 2, rows 3 and 4; `walree1999` §5.2). Rectangular wing AR 6, chord 0.1 m, 6 m/s, flat section, `spanwise=16`, `tip_inset` 0.25, `dt_s = c / (N U)`, `te_fraction` 0.2, the default wake length of `hs.Lattice` (design 9.3). Reduced frequency `k = omega c / (2 U) = 0.20`; 3 periods, measured on the last one with `harmonic`.
- Heave: mean incidence 4 degrees from the body velocities (`surge = U cos(4 deg)`, mean `heave = U sin(4 deg)`), plus a heave velocity `U tan(1 deg) sin(omega t)`.
- Pitch: the body turns about its origin (the quarter chord) by `theta = 4 deg + 1 deg * sin(omega t)`, with the origin on a straight path at U: `surge = U cos(theta)`, `heave = U sin(theta)`, `pitch_rate = d theta / dt`, as `Samples` at the step times (the form of `test_theodorsen_pitch`).
- Quantities: `lift` is the force normal to the mean flight path (heave: `lift_drag` with the mean velocity; pitch: `lift_drag` with the velocity of the origin, as the 2-D pitch band); `force_x` is the body x force `wrench[:, 0]`. Compare the amplitudes `abs(first harmonic)` only.

| Test | Coarse | Reference | Band |
|---|---|---|---|
| `test_oscillating_wing_8x16_against_16x16` (heave, pitch) | N 8 | N 16 of the file | lift amplitude 1 %, `force_x` amplitude 1 % |
| `test_oscillating_wing_4x16_against_16x16` (heave, pitch) | N 4 | N 16 of the file | lift amplitude 2.5 %, `force_x` amplitude 1 % |

- [ ] **Step 1: The script part `--unsteady`**: the N 16 runs of the two motions, written to the reference file with the identities and settings (the form of the old `steady` entry). Run it in the background and wait for it; put its wall time in the report.
- [ ] **Step 2: The tests**, marked `validation_slow`, each parametrised on the motion. Each first checks that the file is not stale (`vessel_id`, `plan_id`, settings), as the old steady band did. One assertion for each test, with the two differences in the text.
- [ ] **Step 3: A check of the wake length, for the report only** (not a test): the N 8 heave case with a wake twice as long; give the change of the two amplitudes.
- [ ] **Step 4: Run** `pixi run test-validation`; report the eight differences (2 tests x 2 motions x 2 quantities) and the run time of the suite. A band that fails: report it with the eight numbers; do not change it, do not mark it.
- [ ] **Step 5: `pixi run test`, lint, type check, commit.**

---

### Task 5: The record made again; the Ptera cross-check; README; results in the design

**Files:**
- Modify: `scripts/validate_stage2a.py`, `scripts/crosscheck_ptera.py`, `docs/validation/stage2a.json`, `docs/validation/stage2a.md` (made by the script), `tests/validation/test_record_page.py`, `README.md`, `docs/superpowers/specs/2026-11-19-simulator-design.md` (new section 19.12)

**Interfaces:**
- Consumes: Tasks 1 to 4.

- [ ] **Step 1: Settings of the record items.**
  - Items 1 and 2 (chordwise count, flat and cambered wing) and item 5 (flap): the wing with the default `tip_inset` 0.25. The texts of the page say "16 strips, free tip width 0.25".
  - Item 7 (Ptera Software): our wing with `tip_inset=0.0`: the two codes must solve the same lattice. The page says so.
  - Items 3 and 4 (2-D): `tip_inset=0.0`, values must not move (check: equal to the committed record to 10 digits; a difference is a fault of Task 2 or 3: stop and report).
  - New item `spanwise`: AR 6 at 4 degrees, 8 rings, lift and induced drag coefficients for 8, 16, 32, 64 strips with `tip_inset` 0.0 and 0.25, each against `2 v(64) - v(32)` of the inset layout. A section of the page with one table.
  - `tests/validation/test_record_page.py` requires each item of `RECORD_ITEMS` in the record file (today it does not require `default_wake` and `wake_crossing`: a parked finding of the last review).
- [ ] **Step 2: Run the record** (`pixi run validate-2a --record`, about 20 minutes, in the background; then `pixi run -e crosscheck crosscheck-ptera`). Wait for both. `pixi run test-validation` and `pixi run test` after.
- [ ] **Step 3: Check the page against the values before** (the committed page of `git show HEAD~N:docs/validation/stage2a.md`). In the report, one table "before / after" for: item 1 steady CL and heave amplitude at N 2, 3, 4, 8; item 2 steady CL at N 2, 3, 4, 8; item 5 flap effectiveness at 4, 8, 16, 32 rings; item 6 total wrench and ring count of each craft; item 7 the steady difference and the end values; items 8 and 9 (the reference boat: default wake, wake crossing). The section "What the record says about the working resolution" is rewritten from the new values (camber no longer loses 1/N).
- [ ] **Step 4: README**: sections "Validation" and the limits: the bands and their state, the free tip width and the normal rule in one paragraph each with their sources, the kept limits (flap effectiveness, wake crossing, wake length).
- [ ] **Step 5: Design section 19.12 "Results of the closure of stage 2a"**: the table of all bands as measured (the form of the table of 19.10), the before / after values of Step 3 in short, the ring counts of the saved craft, each plan correction found in the run, and what stays open. Do not edit 19.10 or 19.11.
- [ ] **Step 6: Pictures**: the oscillating wing (pitch, k = 0.20, last step, coloured by `gamma`) and the MiniPOC run, as PNG in `~/claude-scratch/2026-11-22/stage2a-closure/pictures/`; look at each.
- [ ] **Step 7: Lint, type check, commit** (the script and tests in one commit, the made record in it; the design text in a second commit).
