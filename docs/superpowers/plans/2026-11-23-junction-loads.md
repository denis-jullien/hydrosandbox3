# The open items of 19.16: free ends, strut strips, junction core of the loads — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** The loads of a strut and of the foil that it stands on are right part by part (no false force between them), and the side force of a strut converges at the default plan.

**Architecture:** Three rules of design 19.17. Rule A (mesh): the free tip width is at free ends only; an end that touches the mean surface of another part is a junction end. Rule B (plan defaults): a strut gets `least_strips` 8 and `tip_inset` 0.25. Rule C (loads): at a load point, a bound segment of another part has a solid-body core with a pair radius. The circulation solve does not change. One new record item shows a T-foil and the reference boat with leeway.

**Tech Stack:** Python 3.14, NumPy fp64, pixi, pytest, basedpyright, ruff. No new dependency.

**Spec:** `docs/superpowers/specs/2026-11-19-simulator-design.md`, section 19.17 (the measures, rules A to C, the expected numbers). Sections 19.11, 19.13, 19.15 and 19.16 give the state before. Prototype scripts (not in the repository; read them when a number does not agree): `~/claude-scratch/2026-11-22/open-items/` (`common.py`: `bound_core`, `seg_core`, `captive_pair`; `inset_patch.py`; `q13_tee_final.py`; `q14_expected.py` and `q14.log`: the expected numbers).

## Global Constraints

- pixi is the only package manager. Python 3.14. The package imports numpy and the standard library only. No new dependency.
- Body axes: +x forward, +y starboard, +z down. SI units; a field name carries its unit.
- Do not invent physics. The rules, their sources and what has no source are in design 19.17. Where the plan gives no source or no value for a number that you need, stop and report; do not choose one.
- The kernel functions keep flat arrays in their signatures (design 19.8, guard 1). No object and no callable goes into a kernel.
- A case of one lifting part gives the floats of `main` (`aac3bb5`) bit for bit: the mesh, the circulation, the loads. So do the cases of two or more parts with `wake_core` 0 on a mesh that rules A and B do not change. Record items 1, 2, 3, 4, 5, 7 and 10 are equal to the record before (largest relative difference 0).
- The circulation solve (`solve_steady`, `right_side`, `assemble`) is not changed by this plan. If a task seems to need a change there, stop and report.
- A band is hard. Do not change a band, a resolution, a wake length, `te_fraction` or `wake_core` to pass a check. `tip_inset` and `least_strips` change only as rules A and B say. If a band or a check of this plan fails, report the numbers; do not tune.
- An expected number of this plan is a prototype value. The project code must agree within 0.05 N or 0.05 N m. If it does not, stop and report the two values; do not change a rule to meet a number.
- Refactors delete the old surface and move the callers in the same commit. No shim.
- A refused input raises an `HsError` subclass that names the wrong field, its value and the declaration site, as in stage 1.
- Comments, docstrings, error texts and reports: Simplified Technical English. A text says what is true now. Ruff E501 is on for `src`, `scripts`, `vessels`, `examples`.
- Sections 19.10 to 19.17 of the design are not edited. Task 3 adds 19.18.
- Commits: stage by path, one line (subject plus load-bearing facts and numbers), no co-author line. Never stage a file of `.trail/` and never run `trail note`.
- Each task ends with `pixi run test`, `pixi run lint` and `pixi run typecheck` clean. Tasks 2 and 3 also run `pixi run test-validation`; Task 1 runs `pixi run test-cad`.
- A long run (more than 9 minutes) is started detached with a log file and an exit-code file, and the wait is a foreground command that blocks on the exit-code file. Never end a turn to wait for a notice.
- Scratch files go to `~/claude-scratch/2026-11-23/junction-loads/`, not to `/tmp` and not to the repository.

## Review Focus

1. A part with a junction at its two ends (a strut between two foils), and a part with `tip_inset` 0: the layout has no free tip width at a junction end, at least one strip, and the short end rule does not act at a junction end. (Task 1 tests.)
2. A strut foot on a foil that has no section there: the foot is a junction end (the test is against the mean surface, not against the sections), so the foot keeps its place and the gate `junction_clearance` reports as before. (Task 1 test.)
3. A load point on the line of a bound segment of another part (distance 0), at the pair radius, and in the core of one segment but not of the other: the velocity is finite, zero on the line, with no step at the radius. (Task 2 tests.)
4. One lifting part, and `wake_core` 0: one kernel call, the floats of `main`. (Task 2 tests.)
5. A march in which a joint turns a part (the rudder on its yaw joint): the radii come from the geometry of each step. An old plan document (strut `tip_inset` 0, `least_strips` 1) still loads and meshes. (Task 2 and Task 1 tests.)

---

### Task 1: Rule A (free ends) and rule B (strut defaults); the saved craft plans made again

**Files:**
- Modify: `src/hydrosandbox/mesh/junctions.py`, `src/hydrosandbox/mesh/lattice.py`, `src/hydrosandbox/mesh/mesh.py`, `src/hydrosandbox/mesh/plan.py`; `src/hydrosandbox/mesh/gates.py` only if the triangle distance moves (below)
- Modify (made again by their scripts): `vessels/minipoc/project/mesh_plan.json`, `vessels/kitefoil/project/mesh_plan.json`
- Modify: `tests/helpers.py` (add `tee`), and each test that pins a ring or strip count of a craft with a strut
- Test: `tests/mesh/test_junctions.py`, `tests/mesh/test_lattice.py`, `tests/mesh/test_plan.py`, `tests/sim/test_simulator.py`, `tests/vessels/`

**Interfaces:**
- Produces:
  - `hydrosandbox.mesh.junctions.junction_ends(parts: Sequence[LiftingPart]) -> dict[str, tuple[bool, bool]]`: for each part name, whether the first and the last section station is a junction end. An end is a junction end when the smallest distance from the `_CHORD_POINTS` points of its station line to the mean surface of another part of `parts` is not more than `JUNCTION_FRACTION` times the chord of that end section. The mean surface of the other part is the triangles between its station lines at its section stations (`mean_surface(part, station_eta(part), x)`; the surface between two sections is ruled, `mesh/stations.py`). One function gives the distance from points to triangles: if `gates._nearest_panel` can use it, it uses it (no second copy of that code).
  - `hydrosandbox.mesh.lattice.lattice(part, plan, *, junctions=(), junction_ends=(False, False)) -> LatticeMesh`.
  - `hydrosandbox.mesh.mesh.lattices(vessel, plan, junctions=None, junction_ends=None)`; `mesh_unchecked` makes the two once and gives them to `lattices`.
  - `hydrosandbox.mesh.plan.STRUT_LEAST_STRIPS = 8`; `MeshPlan.for_vessel` gives `tip_inset=TIP_INSET` to each lifting part and `least_strips=STRUT_LEAST_STRIPS` to a strut (`LEAST_STRIPS` to a foil).
  - `tests/helpers.py::tee(gap_m, *, strut_chord_m=0.1, strut_x_m=0.0) -> tuple[hs.Vessel, hs.Mesh]`: foil `"foil"` with sections at `(0, -0.4, 0.45)`, `(0, 0, 0.45)`, `(0, 0.4, 0.45)`, chord 0.1 m, NACA 0012; strut `"strut"` from `(strut_x_m, 0, 0)` to `(strut_x_m, 0, 0.45 - gap_m)`, chord `strut_chord_m`, NACA 0012; plan `hs.MeshPlan.for_vessel(vessel, dt_s=0.005, reference_speed_ms=6.0, speed_range_ms=(4.0, 10.0))` with `chordwise=4` on the two parts; `hs.mesh_unchecked`.

- [ ] **Step 1: Write the failing tests** (names are the specification):

  `tests/mesh/test_junctions.py`:
  - `test_the_foot_of_a_strut_on_a_foil_is_a_junction_end_and_its_top_is_not`: reference boat: `junction_ends` gives `(False, True)` for `front_strut` and `rudder`, `(False, False)` for `front_foil` and `elevator`.
  - `test_the_ends_of_the_saved_craft`: MiniPOC: `(False, True)` for the two front struts and the two rudders, `(False, False)` for the three foils; kitefoil: `(False, False)` for each part (the mast foot is 44 mm from the wing).
  - `test_a_foot_on_a_foil_with_no_section_there_is_a_junction_end`: `tee(0.002)` with the middle section of the foil taken out (two sections): the strut gives `(False, True)`; `junction_stations` of the foil is `()`.
  - `test_an_end_farther_than_the_fraction_of_its_chord_is_free`: `tee(0.006)`: `(False, False)` (limit 0.05 x 0.1 m = 5 mm); `tee(0.004)`: `(False, True)`.
  - `test_a_part_alone_has_two_free_ends`.

  `tests/mesh/test_lattice.py`:
  - `test_a_junction_end_gets_no_free_tip_width`: a strut, `tip_inset` 0.25, 8 strips: with `junction_ends=(False, True)` the stations are `eta[0] = 0.25 w`, `eta[-1] == 1.0` exactly, one width `w = 1 / 8.25`; with `(True, True)`: `eta[0] == 0.0`, `eta[-1] == 1.0`, `w = 1 / 8`; with `(False, False)`: the layout of `main` (`np.array_equal` with `lattice(part, plan)`).
  - `test_the_short_end_rule_does_not_act_at_a_junction_end`: a part with a hard point 0.3 strip widths from its last end: with `junction_ends=(False, True)` the rule of a free tip is not used at that end (the end segment has its own strips from the hard point to `eta = 1.0`, or the gate `ring_min_width` names the two hard points); with `(False, False)` the result of `main`.
  - `test_the_layout_holds_its_rules_on_random_parts` (the property test of the file): add a random `junction_ends` and the two checks: no free tip width at a junction end; `eta` of a junction end is exactly 0.0 or 1.0.

  `tests/mesh/test_plan.py`:
  - `test_for_vessel_gives_a_strut_the_tip_inset_of_a_foil_and_8_strips`: reference boat: strut plans `tip_inset == 0.25`, `least_strips == 8`; foil plans as before.
  - `test_a_plan_document_of_before_keeps_its_strut_values`: a plan document with a strut `tip_inset` 0.0 and `least_strips` 1 loads with those values and `hs.mesh` gives the strut no free tip width.

  `tests/sim/test_simulator.py` (loads of `main`, rules A and B only; tolerance 0.05 N):
  - `test_the_craft_have_the_rings_of_design_19_17`: reference boat 160 rings (strips 16, 8, 16, 8), MiniPOC 216, kitefoil 195; no gate fails on the three (`hs.mesh`, the saved craft with their import report).
  - `test_the_reference_boat_with_no_sway_keeps_its_loads`: captive surge 6 m/s: front foil Fz -595.689 N, elevator Fz 75.269 N, total My 10.741 N m.

- [ ] **Step 2: Run them and see them fail** (`pixi run pytest tests/mesh tests/sim -q`).

- [ ] **Step 3: Implement rule A.** `junction_ends` in `junctions.py`. In `lattice.py`: `_spanwise` takes `junction_ends`; the free tip width of an end is `plan.tip_inset` when the end is free and 0 when it is a junction end; `_short_ends` takes the two widths and tests a free end only. With `(False, False)` each float of the layout is the float of `main`. The module docstring says the rule (replace the paragraph on the strut choice of 19.11 item 1a). `mesh.py`: `mesh_unchecked` and `lattices` pass the ends.

- [ ] **Step 4: Implement rule B** in `MeshPlan.for_vessel` (and its docstring: the reading of `walree1999` §3.2 for a strut is of design 19.17). Then make the saved plans again: `pixi run python -m vessels.minipoc.define` and `pixi run python -m vessels.kitefoil.define`. `git diff --stat vessels/` must show the two `mesh_plan.json` only (strut rows: `tip_inset` 0.25, `least_strips` 8); if `vessel.json` or `import_report.json` changes, stop and report.

- [ ] **Step 5: Update the tests that pin a count.** A test that pins a ring count, a strip count or a wake ring count of a craft with a strut takes the new count (`small_reference_boat` of `tests/helpers.py`: say its new counts in its docstring). A test that pins a load of the reference boat with no sway must pass with no change of its tolerance. A test that pins a load of the MiniPOC or of a strut with load takes the value of the list below; say each changed value in the report. If a test fails for another reason, stop and report.

- [ ] **Step 6: Check the loads of rules A and B** with a scratch script (captive, `hs.Lattice()` default; tolerance 0.05 N or N m), and put the table in the report:
  - Reference boat, surge 6, sway 0.5 m/s: front strut Fy -308.458 N and Fz +70.859 N; front foil Fz -679.415 N; rudder Fy -192.965 N; total Fy -502.899 N.
  - MiniPOC (item 6 motion: 6 m/s at 2 degrees, `scripts/validate_stage2a.py::_craft_case`): total Fx 18.447 N, Fz -1,552.935 N, My 68.676 N m; `rudder_stbd` Fy -39.714 N; `front_strut_stbd` Fy -21.664 N and Fz -8.048 N; `elevator_stbd` Fz -11.292 N.
  - Kitefoil (4 m/s at 2 degrees): total Fx 2.8794 N, Fy -0.2195 N, Fz -206.1083 N, My 19.8046 N m.
  - `tee(0.0)` and `tee(0.002)`, surge 6, heave 0.2, sway 0.5 m/s: foil Fz -231.378 N and -281.214 N; strut Fz -0.026 N and +49.963 N; strut Fy -307.018 N and -301.904 N. With no sway the foil Fz is -224.888 N in the two.

- [ ] **Step 7: Run** `pixi run test`, `pixi run test-cad`, `pixi run lint`, `pixi run typecheck`. `pixi run test-validation` must give its 20 tests with no change of a band value (the bands are one wing; the march check of the reference boat must pass with no change of its limit).

- [ ] **Step 8: Commit** (source, tests, the two `mesh_plan.json`).

### Task 2: Rule C, the junction core of the loads

**Files:**
- Modify: `src/hydrosandbox/solver/reference/kernels.py`, `src/hydrosandbox/solver/reference/loads.py`, `src/hydrosandbox/solver/reference/march.py`, `src/hydrosandbox/solver/reference/__init__.py`, `src/hydrosandbox/sim/simulator.py`, `src/hydrosandbox/sim/config.py` (docstring of `Lattice.wake_core`), `docs/interface.md`
- Test: `tests/solver/test_kernels.py`, `tests/solver/test_loads.py`, `tests/solver/test_march.py`, `tests/sim/test_simulator.py`

**Interfaces:**
- Consumes: `tests/helpers.py::tee` and the meshes of Task 1.
- Produces (in `hydrosandbox.solver.reference`):
  - `kernels.induced_velocity(points, corners, gamma, *, core_m=None, point_part=None, ring_part=None, point_core_m=None)` and the same keyword on `ring_velocity`: `point_core_m` (P,), m, or None. With it, the radius of segment k of ring q at point p is `min(core_m[q, k], point_core_m[p])` (design 19.17, rule C item 3). With None each float is the float of `main`. `point_core_m` with no `core_m` is refused (`InvalidGeometry`, as the other core inputs).
  - `kernels.bound_core(corners, ring_part, te_ring, seg_start, seg_end, seg_plus, seg_minus, factor) -> tuple[NDArray (R, 4), NDArray (M,)]`: the radius of each segment of each bound ring (segment k from corner k to corner k + 1) and of each bound segment of the layout (rule C item 2): `factor / 2` times the mean length of the two neighbour segments of the ring; a line that two rings of one part share (a bound segment with `seg_minus >= 0`) has one value, the smaller; segment 2 (the aft segment) of each ring of `te_ring` gets 0; the radius of bound segment m is the radius of the ring segment of `seg_plus[m]` that it lies on. Flat arrays only.
  - `loads.loads(..., wake_core_m=None, junction_core=0.0)`: `junction_core` is `delta_v` of rule C. When it is above 0 and `layout.ring_part` holds more than one value: the bound rings go in one kernel call with `core_m` and `point_core_m` from `bound_core` and the parts of the points and rings, and the wake rings go in a second call as on `main` (their `core_m` or None). Else: the one call of `main` (the floats of `main`). A negative value is refused.
  - `march.march(..., wake_core)`: gives `junction_core=wake_core` to the loads of each step (radii from the geometry of that step). `Simulator.captive` gives `junction_core=config.model.wake_core`.

- [ ] **Step 1: Write the failing tests** (names are the specification):

  `tests/solver/test_kernels.py`:
  - `test_no_point_radius_gives_the_floats_of_before`: `induced_velocity` with `point_core_m=None` and with `point_core_m` of `np.inf` equal each other and the call with no keyword (`np.array_equal`), random cores, 2 to 4 part values.
  - `test_the_radius_of_a_pair_is_the_smaller_of_the_two`: one long segment, `core_m` 0.10; a point at r = 0.05 with `point_core_m` 0.02 gets the velocity of no core; with `point_core_m` 0.08 it gets the solid-body value of a core of 0.08 (`r / 0.08**2 / (2 pi)`, relative 1e-6); with `point_core_m` 0.5 the value of a core of 0.10.
  - `test_a_point_on_the_line_gets_zero_and_the_radius_gives_no_step`: r = 0 gives 0; the values at `r = rc (1 - 1e-9)` and `r = rc (1 + 1e-9)` differ by less than 1e-6 relative; no NaN with a `point_core_m` of 0.
  - `test_a_point_of_the_part_of_the_ring_gets_no_core_with_a_point_radius`.
  - `test_the_bound_radii_of_a_plate`: a flat plate of 2 x 3 rings with strips of two widths: the radius of a chordwise segment is half the strip width times `factor`, of a leading segment half the ring length; the line between the two strips has the smaller value in the two rings; segment 2 of the trailing-edge rings is 0; the radius of each layout segment is the radius of its ring segment; `factor` 0 gives zeros.
  - `test_point_core_with_no_core_is_refused`.

  `tests/solver/test_loads.py`:
  - `test_one_part_and_no_junction_core_take_the_one_call`: spy on `induced_velocity`: one call for a plate with `junction_core=1.0`, one call for `small_reference_boat` with `junction_core=0.0`, two calls for it with 1.0; the first two give `Loads` arrays `np.array_equal` to the call with no keyword.
  - `test_the_loads_of_two_parts_against_an_independent_sum`: `small_reference_boat` with a sway of 0.5 m/s, `junction_core=1.0`: `segment_force_n` equals `rho * cross(v, net * dl)` with `v` made in the test from `segment_velocity` on each bound ring segment with the pair radius by hand (other parts only) plus the wake rings (relative 1e-10).
  - `test_a_negative_junction_core_is_refused`.

  `tests/solver/test_march.py`:
  - `test_the_march_gives_the_loads_the_junction_core_and_the_radii_of_each_step`: spy on `loads`: each step gets `junction_core == wake_core`; a march of `small_reference_boat` with a yaw law on the rudder joint: the loads of a step equal a direct `loads` call with the geometry of that step.

  `tests/sim/test_simulator.py` (captive, default `hs.Lattice()`; tolerance 0.05 N or N m unless a limit is given):
  - `test_a_strut_on_a_foil_with_a_gap_gets_the_loads_of_the_conformal_junction`: `tee(0.0)` and `tee(0.002)`, surge 6, heave 0.2, sway 0.5: gap 0: foil Fz -231.436 N, strut Fz -0.026 N, strut Fy -307.096 N; gap 2 mm: foil Fz -231.580 N, strut Fz +0.291 N, strut Fy -301.971 N. With `hs.Lattice(wake_core=0.0)` the gap of 2 mm gives a strut Fz above 40 N (the test can fail).
  - `test_the_sum_of_a_strut_and_its_foil_does_not_move_with_the_junction_core`: `tee(0.002)`: the sum of the two Fz with `wake_core` 1 and 0 differs by less than 0.1 N (prototype: -231.289 N and -231.251 N).
  - `test_the_reference_boat_with_sway`: surge 6, sway 0.5: front foil Fz -601.695 N, front strut Fy -305.264 N and Fz +0.223 N, rudder Fy -192.912 N, elevator Fz 79.703 N, total Fy -499.651 N, total Fz -521.737 N, total Mz 178.508 N m. With no sway: the values of Task 1 (front foil Fz -595.689 N, elevator Fz 75.269 N, total My 10.741 N m).
  - `test_one_part_gives_the_same_loads_for_each_wake_core` (the test of the file): must pass with no change.

- [ ] **Step 2: Run them and see them fail.**

- [ ] **Step 3: Implement** the kernel keyword (the mask of correction 1 of 19.16 stays: no (P, Q, 4) radius array; the point radius is one more broadcast in the test of the pairs), `bound_core`, the two calls of `loads`, the keyword in `march` and `Simulator.captive`. Docstrings: rule C has no source; the reference is the flat T of design 19.17; the core acts at load points only. `hs.Lattice.wake_core`: one setting for the wake core and the junction core. `docs/interface.md` and the phase table and `__all__` of `solver/reference/__init__.py` name `bound_core`.

- [ ] **Step 4: Prove that no float changed where none may change.** A scratch script: for 30 cases of one part and of `wake_core` 0 (plates, the reference boat with `wake_core` 0, a 40-step march of one wing) the arrays of `Loads` and `gamma` are `np.array_equal` to `main` (`git worktree` of `aac3bb5` in the scratch folder, or the saved kernels of `~/claude-scratch/2026-11-22/stage2b-wake-core/kernels_main.py`; delete the worktree after). Put the count in the report.

- [ ] **Step 5: Check the saved craft** (scratch script, tolerance 0.05): MiniPOC total Fx 18.434 N, Fz -1,552.905 N, My 68.670 N m; `rudder_stbd` Fy -39.713 N; `front_strut_stbd` Fy -21.663 N and Fz -7.970 N; `elevator_stbd` Fz -11.292 N; the loads of port and starboard mirror each other within 1e-3 N. Kitefoil: the totals of Task 1 within 1e-3 N. Time: a 100-step march of the reference boat and of one rectangular wing (8 x 16, 150 steps) with `wake_core` 1, against Task 1 (report the four times; one part must pay nothing).

- [ ] **Step 6: Run** `pixi run test`, `pixi run test-validation`, `pixi run lint`, `pixi run typecheck`.

- [ ] **Step 7: Commit.**

### Task 3: The record with the leeway item, the validation test, README, results in the design

**Files:**
- Modify: `scripts/validate_stage2a.py`, `docs/validation/stage2a.json`, `docs/validation/stage2a.md`, `tests/validation/data/` (only if a file there holds a value that rules A to C change; say which), `README.md`, `docs/superpowers/specs/2026-11-19-simulator-design.md` (add 19.18)
- Create: `tests/validation/test_junction.py`
- Test: `tests/validation/test_reference_script.py`, `tests/validation/test_record_page.py`

**Interfaces:**
- Consumes: Tasks 1 and 2.
- Produces: record item `"junction"` (item 12 of the page), in `RECORD_ITEMS`.

- [ ] **Step 1: Write the failing validation test** `tests/validation/test_junction.py` (marker `validation_slow`), the flat T of design 19.17 through the public interface (`hs.build`, `sim.captive`), default plan of `tee`:
  - `test_a_gap_of_2_mm_at_the_strut_foot_gives_the_loads_of_no_gap`: with a sway of 0.5 m/s, `tee(0.002)` against `tee(0.0)`: the strut Fz is below 1.0 N in size, and the change of the foil Fz with the sway differs from that of `tee(0.0)` by less than 0.5 N (prototype: 0.29 N; -6.69 N against -6.55 N). The two limits are limits of this plan with no source; say so in the docstring.
  - `test_the_strut_side_force_of_the_default_plan_is_near_the_fine_plan`: reference boat, sway 0.5 m/s: the front strut Fy of the default plan (8 strips) differs from that with `least_strips` 32 on the two struts by less than 2 % (prototype: -305.3 N against -301.8 N with 27 strips, 1.2 %). A limit of this plan with no source.

- [ ] **Step 2: Add record item 12, `junction`,** to `scripts/validate_stage2a.py` (jobs, record keys, a page section in the style of item 11; each sentence that gives a comparison is computed from the record):
  - 12a, the flat T (`tee` geometry made in the script, not imported from `tests`): gaps 0, 1 and 2 mm; sway 0 and 0.5 m/s; `wake_core` 1 and 0: the force of the foil and of the strut, and the sum.
  - 12b, the reference boat captive at surge 6 m/s with sway 0, 0.25 and 0.5 m/s: the wrench of each lifting part and the total, at the default plan and at the fine plan (`least_strips` 64 on the two foils, 32 on the two struts), with `wake_core` 1 and 0.
  - 12c, the side force of the front strut and of the rudder at sway 0.5 m/s against `least_strips` 4, 8, 16, 32 of the two struts (`wake_core` 1).
  The page says: what rule C is and that it has no source; that the gap is in the definition (reference boat: the strut ends at z = 0.444 m); the limit of 19.17 (gap against radius).

- [ ] **Step 3: Make the record again:** `pixi run validate-2a --record` (detached, log and exit-code file; about 25 minutes with 12 processes; report the wall time and the load average), then item 6 alone with `--items craft --workers 1` for its step times, then `pixi run -e crosscheck crosscheck-ptera`. Check and report:
  - items 1, 2, 3, 4, 5, 7 and 10 equal to the record before (largest relative difference 0);
  - item 6: the MiniPOC and kitefoil values of Task 2 Step 5; rings 216 and 195; the step times before and after;
  - items 8, 9 and 11b (reference boat, no sway): each value within 1e-6 relative of the record before (a strut in the plane of symmetry carries no load); the rings 160; the march check of item 9 passes;
  - item 11a: the MiniPOC table of the four strip factors with the new plan; say the change of the saved plan against the finest.
  - item 12: the values of design 19.17 within 0.05 N.

- [ ] **Step 4: README and design.** README: the paragraph on the wake core gets the junction core (what it does, no source, load points only); "Known limits": take out the leeway limit as it reads now and put the limits of 19.17 "What will stay open"; the numbers of the saved craft and of the reference boat that the record changed. Design: add `### 19.18 Results of the open items of 19.16` in the form of 19.16: the project code against the expected numbers of 19.17 (a table), the record before and after, the bands (equal), the step times, each correction of the plan found in the run, and "what stays open" (the list of 19.17 with what the run adds; then the order of stage 2b as in 19.16, with the foot of a strut on the mean surface of the foil and the captive period of a free flight added).

- [ ] **Step 5: Run** `pixi run test`, `pixi run test-validation` (22 tests), `pixi run test-cad`, `pixi run lint`, `pixi run typecheck`.

- [ ] **Step 6: Commit** (script, record files, test, README, design).
