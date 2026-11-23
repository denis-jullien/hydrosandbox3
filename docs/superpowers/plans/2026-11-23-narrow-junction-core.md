# Narrow Junction Core and Force Check Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Apply the two decisions of design 19.19: the junction core of rule C only at the load points of chordwise bound segments, and a force check that gives a health line of a captive case.

**Architecture:** `kernels.bound_core` gets the chordwise flags and gives a point radius of 0 to a leading segment. `loads.py` gets `free_stream_force`. `Simulator.captive` adds one health line from it. The record gets item 12d (a wing between tip plates) and the force check values of item 12; one validation test pins the end-plate value of `hoerner1965`.

**Tech Stack:** Python 3.14, NumPy, pixi (`pixi run test`, `test-validation`, `test-cad`, `lint`, `typecheck`, `validate-2a --record [--items X] [--page]`).

**Spec:** `docs/superpowers/specs/2026-11-19-simulator-design.md`, section 19.19 (and 19.17, 19.18 for rule C as it was).

## Global Constraints

- Branch `open-items-junction`. Design sections 19.10 to 19.19 are not edited; Task 2 appends 19.20 (results).
- Body axes: +x forward, +y starboard, +z down. `F_body[0] < 0` for a forward-moving boat at incidence 0.
- No physics without a source: an equation or a limit traces to a corpus paper, or the text says "no source". Rule C has no source; `FORCE_CHECK_LIMIT` has no source; the band width of the end-plate test has no source. Say so where each is defined.
- No band, limit, `tip_inset`, `least_strips`, `JUNCTION_FRACTION` or `wake_core` value changes. A number that does not meet its expected value is reported, never tuned.
- One-part cases and `wake_core` 0 are bit-equal to the code before (`a522218`).
- The collocation solve does not change.
- No back-compat shims: a changed signature changes each caller in the same commit.
- Comments, docstrings and documents in ASD-STE100 Simplified Technical English (at least 80 %).
- Each number in README and in 19.20 is in the record (`docs/validation/stage2a.json`) or is marked "not in the record" with its source.
- Commits: one line, short subject plus the load-bearing numbers, no co-author line; stage by path; never stage `.trail/`; never run `trail note`.
- Scratch: `~/claude-scratch/2026-11-23/narrow-core/`. Long runs detached with an exit-code file and a foreground wait loop.

## Review Focus

- A lifting part with one chordwise ring, a trailing-edge ring, a flap or a joint angle: `seg_chordwise` selects the same segments at each angle.
- A vessel with one lifting part, `wake_core` 0, a rotation rate, a zero free stream (speed 0): no force check, no division by zero, no health line.
- Three parts that meet (the foil cut at the strut): finite loads and a finite check value.
- A captive case whose total free-stream force is near zero (incidence 0 on symmetric sections): no false health line.
- The health line names one part and one number; a second captive call on the same simulator gives the same line.

---

### Task 1: The narrow rule C and the force check

**Files:**
- Modify: `src/hydrosandbox/solver/reference/kernels.py` (`bound_core`, module docstring)
- Modify: `src/hydrosandbox/solver/reference/loads.py` (`_induced`, `loads` docstring, module docstring, new `free_stream_force`)
- Modify: `src/hydrosandbox/solver/reference/__init__.py` (export `free_stream_force`)
- Modify: `src/hydrosandbox/sim/simulator.py` (`FORCE_CHECK_LIMIT`, the health line in `captive`), `src/hydrosandbox/sim/config.py` (docstring of `wake_core`)
- Modify: `scripts/validate_stage2a.py` (the one call of `bound_core`)
- Test: `tests/solver/test_kernels.py`, `tests/solver/test_loads.py`, `tests/sim/test_simulator.py`

**Interfaces:**
- Produces: `bound_core(corners, ring_part, te_ring, seg_start, seg_end, seg_plus, seg_minus, seg_chordwise, factor) -> (ring_core (R, 4), point_core (M,))`: `point_core` is 0 where `seg_chordwise` is False; `ring_core` as before.
- Produces: `free_stream_force(layout: Layout, geometry: Geometry, gamma: ArrayLike, onset_velocity: ArrayLike, density_kgm3: float) -> NDArray[np.float64]` of shape (parts, 3): `rho * U x sum over the strips of the part of gamma[te_ring] * (te_nodes[:, 1] - te_nodes[:, 0])`, `U = onset_velocity` (3,), the fluid velocity relative to the body.
- Produces: `hydrosandbox.sim.simulator.FORCE_CHECK_LIMIT = 0.01`; health line `f"captive: the force of {part} differs from its free-stream force by {percent:.1f} % of the total (limit 1 %)"`.

- [ ] **Step 1: Save the values of before.** In the scratch folder, save to an `.npz` the part wrenches, strip forces and circulations of `sim.captive` for: one rectangular wing; the reference boat with `wake_core` 0 and sway 0.5; the reference boat (default plan) with sway 0 and 0.5; `tests/helpers.py::tee(0.002)` with sway 0.5; the saved MiniPOC and kitefoil (`hs.Project.load`) at the motion of record item 6. The later steps compare with this file.

- [ ] **Step 2: Write the failing tests.**

`tests/solver/test_kernels.py`:
- `test_the_point_radius_of_a_leading_segment_is_zero`: on the two-row plate of the file, `bound_core(..., seg_chordwise, 1.0)` gives `point_core[~seg_chordwise] == 0` and `point_core[seg_chordwise]` equal to the values of before for those segments; `ring_core` equal to before.
- The tests of the file that call `bound_core` pass the new argument.

`tests/solver/test_loads.py`:
- `test_a_leading_segment_gets_no_junction_core`: on `tee(0.002)` with a sway, the force of each leading segment with `junction_core` 1.0 is equal (`np.array_equal`) to that with `junction_core` 0.0; the force of one chordwise segment or more differs.
- `test_free_stream_force_of_one_wing_is_its_force_across_the_flow`: a rectangular wing (16 strips x 4), surge 6 and heave 0.42 m/s: `free_stream_force` differs from the near-field force less its part along the flow by less than 0.1 % of its size (prototype 0.04 %); its part along the flow is 0 to round-off.
- `test_free_stream_force_sums_the_strips_of_each_part`: on `tee(0.0)` with a sway the row of the strut has no z part (below 1e-9 N) and the rows sum to `rho * U x sum(gamma_te * s)` of all strips.

`tests/sim/test_simulator.py`:
- `test_a_junction_with_the_core_gives_no_health_line`: the reference boat at the default plan, surge 6 and sway 0.5 m/s: `health == ()`.
- `test_a_false_junction_force_gives_the_force_check_line`: `tee(0.002)` built with `hs.Lattice(wake_core=0.0)` (neither core), surge 6, heave 0.2, sway 0.5: exactly one health line; it starts with `"captive: the force of "`, names `foil` or `strut`, and its percent is above 5 (prototype with the wake core and no junction core: 13.3 %; measure the value of `wake_core` 0 and pin it within 0.1).
- `test_no_force_check_for_one_part_a_rotation_rate_or_no_free_stream`: one wing: `()`; the reference boat with a yaw rate: only the rotation line of before; the reference boat at speed 0: `()`; a T at incidence 0 and no sway (symmetric sections): `()`.
- `test_the_end_plate_thrust_stays`: a wing (span 0.6 m, chord 0.1 m, NACA 0012) between two tip plates (struts with sections at z 0.35, 0.45, 0.55 m at y -0.3 and +0.3 m), 32 / 16 strips x 4 rings, surge 6, heave 0.42 m/s: the drag (the force against the body velocity) is 4.582 N within 0.005 N (rule C of 19.17 gave 6.362 N).

- [ ] **Step 3: Run the tests; they fail** (`bound_core` has no such argument; `free_stream_force` does not exist; the end-plate drag is 6.362 N).

- [ ] **Step 4: Implement.** `bound_core`: one more argument `seg_chordwise` (M,) bool, before `factor`; the point radius of a segment that is not chordwise is 0. `_induced` passes `layout.seg_chordwise`. `free_stream_force` as in Interfaces (`np.add.at` or `bincount` over `layout.strip_part`). In `Simulator.captive`, after the solve: when the layout has two or more lifting parts, `nu[3:]` is all 0 and the size of the total free-stream force is above 1e-9 N, compute `difference(part)` of design 19.19 from `out.part_wrench[:, :3]`; above `FORCE_CHECK_LIMIT` add the line for the part with the largest difference after the lines of before. Docstrings: rule C acts at chordwise load points only (design 19.19, no source); the force check is not a load and its limit has no source (`katz1991` §8.1.3 for the free-stream force).

- [ ] **Step 5: Run the tests; they pass.** `pixi run test`, `pixi run lint`, `pixi run typecheck`.

- [ ] **Step 6: Compare with the values of before.** One wing and the boat with `wake_core` 0: `np.array_equal`. Boat default plan: each part wrench within 0.001 N or N m. `tee(0.002)`: strut Fz +0.290 N and foil Fz -231.580 N within 0.001 N. MiniPOC and kitefoil: each part force within 0.0002 N. Circulations: `np.array_equal` in each case. Report the largest difference of each case.

- [ ] **Step 7: Commit** (one line; give the end-plate drag before and after and the largest change of the saved craft).

---

### Task 2: The record, the validation test, README and design 19.20

**Files:**
- Modify: `scripts/validate_stage2a.py` (item 12d, the force check values of item 12, the page)
- Modify: `docs/validation/stage2a.json`, `docs/validation/stage2a.md` (made by the script)
- Modify: `tests/validation/test_junction.py`, `tests/validation/test_reference_script.py`
- Modify: `README.md`; append `### 19.20` to the design

**Interfaces:**
- Consumes: `free_stream_force`, `FORCE_CHECK_LIMIT`, `captive_solve(..., junction_core=...)` of Task 1 and of before.

- [ ] **Step 1: Write the validation test first** (`tests/validation/test_junction.py`, public interface only): `test_a_wing_between_tip_plates_has_the_end_plate_drag`: the wing and plates of Task 1 at 16 / 8 and at 32 / 16 strips, and the wing alone with 32 strips; the ratio of drag over lift squared (lift: the force across the body velocity) with plates to that of the wing alone is within 3 % of `1 / (1 + 1.9 * h / b)` = 0.6122 (`hoerner1965` chapter VII, equation 18, `k` about 1.9; `h / b` = 1 / 3). Prototype: 0.6113 and 0.6148. The width of 3 % has no source (the source gives `k` as "about 1.9"): say so in the docstring. Run it on the code of Task 1: it passes. `test-validation` is then 24 tests.

- [ ] **Step 2: Record item 12d and the force check values.**
  - 12d: the wing between tip plates at 16 / 8, 32 / 16 and 64 / 32 strips and the wing alone (32 strips), variants "rule C" (the code) and "no junction core": drag, lift, the ratio to the wing alone, the value of `hoerner1965`. The script makes its own vessel (no import from `tests`); a test in `tests/validation/test_reference_script.py` pins its lattice to that of the validation test.
  - For each case of 12a and 12b at a sway above 0: the largest part difference of the force check in percent and its part name, for the variants "rule C" and "no junction core" (`free_stream_force` with the part forces of the case).
  - The page (12d and one column or sentence for the check in 12a and 12b) computes each comparison from the record.

- [ ] **Step 3: Make the record again.** Copy the record of before from `git show a522218:docs/validation/stage2a.json`. Run the whole record (`pixi run validate-2a --record`, about 24 minutes, detached; then `--items craft --workers 1` for the step times as in 19.18; the cross-check item 7 is not run again). Compare by script:
  - Items 1 to 5, 7, 8 and 10 (one part): largest relative difference 0 (item 8 as in 19.18).
  - Items 6, 9, 11 and 12a, 12b default plan, 12c: each force within 0.001 N of the record before; report the largest difference of each item.
  - Item 12b, fine plan, rule C, sway 0.5 m/s: change of the sum -12.309 N within 0.005 N; front strut Fz +3.796 N within 0.005 N.
  - Item 12d: drag 4.521, 4.582, 4.603 N within 0.005 N in the two variants; ratios 0.611, 0.615, 0.616 within 0.001; if a ratio is outside, report it with the wing-alone value.
  - Force check: reference boat default plan, sway 0.25 and 0.5: 0.51 % and 0.79 % (rule C), 3.39 % and 10.95 % (no junction core); flat T 2 mm: 0.31 % and 13.3 %; 1 mm: 27.5 % (no junction core); "unequal" 2 mm: 0.46 % and 13.7 %; boat fine plan, sway 0.5: 1.26 % (rule C). Within 0.05 percent points.
  - Stop and report if a band fails, a one-part item moves or an expected number is not met.

- [ ] **Step 4: Tests.** `tests/validation/test_reference_script.py`: the jobs of item 12d; the tip-plate lattice of the script equal to that of the validation test. `pixi run test`, `pixi run test-validation` (24), `pixi run test-cad`, `pixi run lint`, `pixi run typecheck`.

- [ ] **Step 5: README.** The junction core paragraph and the limits: rule C acts at chordwise load points only (design 19.19); the end-plate value from the record; the force check line, what it is and what it is not, its limit with no source; the reference boat at the fine plan gives the line (the known limit). The record paragraph names item 12d.

- [ ] **Step 6: Design 19.20** (append; 19.10 to 19.19 not edited): the results of this plan: the expected numbers of 19.19 against the record (a table), the items before and after, the tests, what the run found that 19.19 does not say, what stays open (as 19.19, with what the run adds).

- [ ] **Step 7: Commit** (the record commit and the text commit, one line each).
