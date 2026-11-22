# Stage 2b, first plan: the wake core — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** The wake rings of the reference solver get the solid-body vortex core of `walree1999` §5.2 at the points of the other lifting parts, so that the load of a foil in the wake of another foil converges in the strip count and has no step-to-step jump.

**Architecture:** The core is one more input of the velocity kernel (a core radius for each segment of each wake ring, and the part of each point and of each ring). Two small functions make the radii from the wake rings (straight wake of a captive case, rows of a march). `hs.Lattice.wake_core` is the setting; the simulator passes it to the captive solve, to the march and to the loads. The wake of a part on its own points keeps the law of today, so each result of one wing is unchanged.

**Tech Stack:** Python 3.14, NumPy fp64, pixi, pytest, basedpyright, ruff. No new dependency.

**Spec:** `docs/superpowers/specs/2026-11-19-simulator-design.md`, section 19.15 (the rule, items 1 to 7, and the values of the prototype). Sections 19.10 to 19.14 give the state before. Prototype (scratch, read-only): `~/claude-scratch/2026-11-22/stage2b-recon/` (`core.py`, `marchcore.py`, `RESULTS.md`).

## Global Constraints

- pixi is the only package manager. Python 3.14. The package imports numpy and the standard library only. No new dependency.
- Body axes: +x forward, +y starboard, +z down. SI units; a field name carries its unit.
- Do not invent physics. The rule, its source and what has no source are in design 19.15. Where the plan gives no source for a number that you need, stop and report; do not choose one.
- The kernel functions keep flat arrays in their signatures (design 19.8, guard 1: each NumPy function is the twin of one future Warp kernel). No object and no callable goes into a kernel.
- With no core (`core_m` None, or `wake_core` 0) each function gives the result that it gives on `main`: the same code path, the same floats.
- A lifting part alone gives the same result for each `wake_core` (19.15, item 3).
- `src/hydrosandbox/mesh/` and `src/hydrosandbox/definition/` are not changed by this plan. If a task seems to need a change there, stop and report.
- A band is hard. Do not change a band, a resolution, a wake length, `te_fraction`, `tip_inset`, `least_strips` or `wake_core` to pass a check. If a band or a check of this plan fails, report the numbers.
- Refactors delete the old surface and move the callers in the same commit. No shim.
- A refused input raises an `HsError` subclass that names the wrong field, its value and the declaration site, as in stage 1.
- Comments, docstrings, error texts and reports: Simplified Technical English. A text says what is true now. Ruff E501 is on for `src`, `scripts`, `vessels`, `examples`.
- Sections 19.10 to 19.15 of the design are not edited. Task 3 adds 19.16.
- Commits: stage by path, one line (subject plus load-bearing facts and numbers), no co-author line. Never stage a file of `.trail/` and never run `trail note`.
- Each task ends with `pixi run test`, `pixi run lint` and `pixi run typecheck` clean. Tasks 2 and 3 also run `pixi run test-validation`.
- A long run (more than 9 minutes) is started detached with a log file and an exit-code file, and the wait is a foreground command that blocks on the exit-code file. Never end a turn to wait for a notice.
- Scratch files go to `~/claude-scratch/2026-11-22/stage2b-wake-core/`, not to `/tmp`.

## Review Focus

1. A point on the line of a wake segment (`r = 0`), at an end of it, or at the core radius: the velocity is zero on the line, has no step at the core radius, and is never NaN. (Task 1 tests.)
2. A wake ring of zero length or zero width (the first rows of a march at a very low speed): the radius is 0 and the law with no core applies; no division by zero. (Task 1 test.)
3. A march with steps of no forward motion (no row is shed): no fault from the rule of the first row. (Task 2 test.)
4. Two parts whose wake line lies on the surface of the other part (a strut foot on a foil): the loads are finite and the saved craft give the values of 19.15. (Task 3, record item 6.)
5. `wake_core=0` gives the record of `main` again for the cases with two or more parts. (Task 3 check.)

---

### Task 1: The core in the velocity kernel, and the radii of the wake rings

**Files:**
- Modify: `src/hydrosandbox/solver/reference/kernels.py`
- Test: `tests/solver/test_kernels.py`

**Interfaces:**
- Produces (all in `hydrosandbox.solver.reference.kernels`):
  - `segment_velocity(points, start, end, *, core_m=None) -> (P, Q, 3)`; `core_m`: None, or an array that broadcasts to (P, Q), the core radius in m of segment q at point p (0: no core).
  - `ring_velocity(points, corners, *, core_m=None, point_part=None, ring_part=None) -> (P, Q, 3)` and `induced_velocity(points, corners, gamma, *, core_m=None, point_part=None, ring_part=None) -> (P, 3)`; `core_m` (Q, 4): the core radius of each segment of each ring, segment k from corner k to corner k + 1; `point_part` (P,), `ring_part` (Q,), integers: segment k of ring q has its core at point p only when `point_part[p] != ring_part[q]`. The three are given together or not at all (`InvalidGeometry` otherwise).
  - `straight_wake_core(wake_corners, strip_part, factor) -> (S, 4)`: the radii of the rings of `straight_wake`.
  - `march_wake_core(wake_rows, strip_part, factor) -> (N, S, 4)`: the radii of the rows of a march, `wake_rows` (N, S, 4, 3), row 0 the newest.

- [ ] **Step 1: Write the failing tests** in `tests/solver/test_kernels.py` (names are the specification; use the helpers of the file):

  - `test_a_core_of_zero_is_the_law_with_no_core`: random points and segments; `segment_velocity(p, a, b, core_m=np.zeros((P, Q)))` equals `segment_velocity(p, a, b)` exactly (`np.array_equal`); the same for `ring_velocity` and `induced_velocity` with `core_m` of zeros.
  - `test_the_core_of_a_long_line_is_the_solid_body_core_of_the_source`: one segment from (-1000, 0, 0) to (1000, 0, 0), `core_m` 0.1, points (0, r, 0): speed at r = 0.2 is `1 / (2 pi 0.2)` (relative 1e-6); at r = 0.1 it is `1 / (2 pi 0.1)`; at r = 0.05 it is `2 * 0.05 / (pi * 0.2**2)` (`walree1999` Fig. 5.20 with the diameter 0.2); at r = 0 it is exactly 0; at r = 0.1 - 1e-9 and 0.1 + 1e-9 the two speeds differ by less than 1e-6 relative.
  - `test_inside_the_core_the_velocity_is_that_of_the_moved_point_times_r_over_rc`: a short segment (0, 0, 0) to (0.3, 0, 0), `core_m` 0.05, points at r = 0.02 with axial positions -0.1, 0.1, 0.4: each velocity equals `0.02 / 0.05` times the velocity of the law with no core at the point at r = 0.05 on the same radial line (absolute 1e-12), and has its direction.
  - `test_a_point_of_the_part_of_the_ring_gets_no_core`: `induced_velocity` with `point_part == ring_part` for half of the points: those points equal the result with no core exactly; the others differ.
  - `test_a_point_at_a_corner_or_on_a_line_gives_no_nan_with_a_core`: points at a ring corner, on a segment and on its line outside the segment, `core_m` 0.05: finite, and zero for the segment that the point is on.
  - `test_the_three_core_inputs_come_together`: `core_m` without `point_part` raises `InvalidGeometry`; a `core_m` of shape (Q, 3) raises `InvalidGeometry`.
  - `test_straight_wake_core_takes_the_smaller_width_on_a_shared_line`: three wake rings along -x of length 10: strips 0 and 1 of part 0 with widths 0.1 and 0.3 (y from 0 to 0.1 and 0.1 to 0.4), strip 2 of part 1 with width 0.2; `factor` 1.0 gives `[[0, 0.05, 0, 0.05], [0, 0.15, 0, 0.05], [0, 0.1, 0, 0.1]]`; `factor` 0.5 gives half of it; `factor` 0 gives zeros.
  - `test_march_wake_core_rows`: two rows of two strips of one part, widths 0.1 and 0.3, row lengths 0.02 (row 0) and 0.03 (row 1), `factor` 1.0: trailing segments as the straight wake, row by row; spanwise: row 0 segment 0 is 0 (the newest row), row 0 segment 2 and row 1 segment 0 are 0.01 (the smaller length), row 1 segment 2 is 0.015 (its own length).
  - `test_a_wake_ring_of_zero_size_has_no_core`: a row of length 0 and a strip of width 0: the radii of its segments are 0 and nothing is NaN.

- [ ] **Step 2: Run them; they fail** (`pixi run pytest -q tests/solver/test_kernels.py`): the new keywords and functions do not exist.

- [ ] **Step 3: Implement.**
  - The velocity with a core is item 1 of 19.15: with `re = max(r, rc)`, `(r / re) / (4 pi re) * (a1 / sqrt(a1^2 + re^2) - a2 / sqrt(a2^2 + re^2)) * (e x rho) / r`, zero at `r = 0`. Where the core does not apply, the code path of today runs (the same floats: the test of zero core is exact). The cut-off `CUTOFF` stays.
  - `induced_velocity` keeps its chunks (`PAIRS_PER_CHUNK`); the core must not make an array of (P, Q, 4) for all pairs at once.
  - Radii (19.15, items 4 to 6). Corner order of a wake ring: 0 and 1 at the leading edge (span index i and i + 1), 2 and 3 aft (i + 1 and i). Width of an element: `|c1 - c0|`. Length: the mean of `|c2 - c1|` and `|c3 - c0|`. Segment 1 is the trailing line at i + 1: `factor / 2` times the smaller of the width of the strip and the width of the next strip when `strip_part` of the two is equal, else the width of the strip. Segment 3 is the trailing line at i, with the strip before. `straight_wake_core`: segments 0 and 2 get 0. `march_wake_core`: segment 0 of row j gets `factor / 2` times the smaller of the lengths of rows j and j - 1, and 0 for row 0; segment 2 of row j gets the smaller of the lengths of rows j and j + 1, and its own length for the last row.
  - Docstrings name `walree1999` §5.2 and Fig. 5.20, say which items have no source (19.15, items 5 and 6), and give `WAKE_CORE = 1.0` ("the practical value of the source") as a module constant.

- [ ] **Step 4: Run the tests of the file and the suite** (`pixi run pytest -q tests/solver`, then `pixi run test`, `pixi run lint`, `pixi run typecheck`). Expected: all pass; the count of the suite grows by the new tests only.

- [ ] **Step 5: Commit** (`src/hydrosandbox/solver/reference/kernels.py`, `tests/solver/test_kernels.py`).

---

### Task 2: The setting, the captive solve, the march and the loads

**Files:**
- Modify: `src/hydrosandbox/sim/config.py` (`Lattice.wake_core`), `src/hydrosandbox/solver/reference/kernels.py` (`solve_steady`), `src/hydrosandbox/solver/reference/march.py` (`right_side`, `march`), `src/hydrosandbox/solver/reference/loads.py`, `src/hydrosandbox/sim/simulator.py`, `docs/interface.md` (made by `scripts/interface_summary.py`), each caller of `march`, `loads`, `solve_steady`, `right_side` in `src`, `scripts` and `tests`.
- Test: `tests/sim/test_simulator.py`, `tests/solver/test_march.py`, `tests/solver/test_loads.py`, the test file of `Lattice` (find it with `trail grep "Lattice("`).

**Interfaces:**
- Consumes: Task 1.
- Produces:
  - `hs.Lattice(te_fraction=0.2, wake_length_m=None, wake_core=1.0)`: `wake_core` is `delta_v` of `walree1999` §5.2; a real number, 0 or more; negative or not finite is refused with the field, the value and the site. It is in the configuration document.
  - `solve_steady(geometry, te_ring, onset, wake_corners, *, core_m=None, point_part=None, ring_part=None)`.
  - `right_side(geometry, onset, wake_corners, wake_gamma, *, core_m=None, point_part=None, ring_part=None)`.
  - `loads(..., middle_velocity=None, *, wake_core_m=None)`: `wake_core_m` (W, 4) for the wake rings; the function takes the part of each segment middle from `layout.ring_part[layout.seg_plus]` and the part of each wake ring from `layout.strip_part` (W is a whole number of rows of S strips). Bound rings have no core.
  - `march(layout, inputs, *, dt_s, te_fraction, wake_length_m, density_kgm3, wake_core)`: `wake_core` is a required keyword (the default is in `hs.Lattice` only).
  - `Simulator.captive` uses `straight_wake_core`; `Simulator.prescribed` passes `config.model.wake_core` to `march`.

- [ ] **Step 1: Write the failing tests.**
  - `Lattice`: default `wake_core == 1.0`; `Lattice(wake_core=0)` is accepted; `Lattice(wake_core=-0.5)` and `float("nan")` raise the refusal with `field="wake_core"`; the document of a `Config` has the field; two configurations that differ in `wake_core` only have different identities (`hs.compare` or the `made_by["config"]` of two results).
  - `test_one_part_gives_the_same_result_for_each_wake_core` (`tests/sim/test_simulator.py`): the rectangular test wing (`hydrosandbox.validation.wings.rectangular`, aspect ratio 6, 4 x 8 rings): `captive` and a `prescribed` march of 20 steps with `wake_core` 0, 1 and 2 give equal `total_wrench_body` and `fields.gamma` (`np.array_equal`).
  - `test_the_elevator_load_of_the_reference_boat_holds_when_the_front_foil_strips_change`: the reference boat (`hs.reference_boat()`, `hs.MeshPlan.for_vessel(vessel, dt_s=0.005, reference_speed_ms=6.0, speed_range_ms=(4.0, 10.0))`; take the three values from `scripts/validate_stage2a.py` (`BOAT_DT_S`, `BOAT_SPEED_MS`, `BOAT_SPEED_RANGE_MS`) if they differ), captive at surge 6 m/s, `least_strips` 12, 16, 20 on the front foil with 16 on the elevator. With the default configuration: the three elevator Fz are within 1.5 % of their mean, and each is within 0.5 N of 74.82, 75.27, 75.40 N (the prototype). With `Lattice(wake_core=0)`: they are 65.81, 55.88, 57.27 N within 0.05 N (the values of `main`), a spread above 10 %. The 1.5 % has no source: it pins the measured 0.8 %.
  - `test_wake_core_zero_is_the_march_with_no_core` (`tests/solver/test_march.py`): a two-part layout (use the tandem helper of the file if it has one, else the reference boat with 4 strips), 30 steps: `march(..., wake_core=0.0)` gives the same `part_wrench` (`np.array_equal`) as `march(..., wake_core=1.0)` with `march_wake_core` replaced by a function that returns zeros (monkeypatch); and `march(..., wake_core=1.0)` gives another elevator load. (The equality with `main` is checked on the record in Task 3.)
  - `test_a_march_with_steps_of_no_forward_motion_runs_with_a_core`: a two-part layout, `nu[0]` 0 for steps 5 to 8 inside a run of 20 steps with forward motion: no fault line, finite loads, the health lines of today.
  - `tests/solver/test_loads.py`: with `wake_core_m` of zeros the loads equal the loads with None exactly.

- [ ] **Step 2: Run them; they fail.**

- [ ] **Step 3: Implement.** The radii are made once for each call (`straight_wake_core` in `captive`; `march_wake_core` on `wake_rows` of the step, after the rows of the step are made and cut). The march and the loads of one step use the same radii. When `wake_core` is 0, pass None to the kernels (the code path of today). Update each caller; the scripts pass the setting through `hs.Config` only. Make `docs/interface.md` again.

- [ ] **Step 4: Stored documents.** Run `trail grep "wake_length_m"` and check each file that stores a configuration document (a project folder, a test data file). The reference file `tests/validation/data/stage2a_reference.json` is for one wing: its values cannot move. If its stale check fails because the configuration document changed, make it again (`pixi run validate-2a --unsteady`, about 9 minutes, detached) and prove that the harmonics are equal to 12 digits; if they are not equal, stop and report.

- [ ] **Step 5: Run** `pixi run test`, `pixi run lint`, `pixi run typecheck`, `pixi run test-validation` (19 passed, each band value as design 19.14). Report the wall time of `pixi run test` before and after.

- [ ] **Step 6: Commit** (the files above, by path).

---

### Task 3: The record made again, the march check, README, results in the design

**Files:**
- Modify: `scripts/validate_stage2a.py`, `tests/validation/test_reference_script.py`, `docs/validation/stage2a.json`, `docs/validation/stage2a.md`, `README.md`, `docs/superpowers/specs/2026-11-19-simulator-design.md` (new section 19.16 only).
- Test: `tests/validation/test_wake_core.py` (new, marker `validation_slow`).

**Interfaces:**
- Consumes: Tasks 1 and 2.

- [ ] **Step 1: The march check** (`tests/validation/test_wake_core.py`, `validation_slow`): the case of record item 9 (`wake_crossing("default")` of the script: the reference boat, heave `Sine(0.1, 0.3, 2 Hz)` at 6 m/s, 1.5 s). With the default configuration: no step of the elevator Fz is above 2 % of its amplitude (`_jumps`), and the largest one-step difference is below 1 N (prototype 0.38 N). The limit is the 2 % of the record measure of 19.10; it has no source. The test takes about 70 s.

- [ ] **Step 2: The record script.**
  - Item 9 gets a third case, the default wake with `Lattice(wake_core=0)`, so that the page keeps the value with no core (71.5 N, 14 steps) next to the value with the core.
  - Item 11b: M 8, 12, 16, 20, 24, 32, 48, 64, each with the core and with `wake_core=0`; and two rows of unequal counts with the core and without: front foil 12, 14, 18, 20 with the elevator at 16. The page gives the two tables and one computed sentence: the range of the elevator Fz with the core and without.
  - Item 11a: one more block for the MiniPOC with `wake_core=0` at each factor (the kitefoil does not change: say so on the page from a computed comparison, do not type it).
  - Item 6: nothing new in the script; its values move for the MiniPOC.
  - `record_settings` gets `wake_core`. The page text of items 8, 9 and 11 says what the core is in one sentence with the source.

- [ ] **Step 3: Make the record again.** `pixi run validate-2a --record` (about 22 minutes, detached), then `pixi run validate-2a --record --items craft --workers 1` for the step times of item 6, then `pixi run -e crosscheck crosscheck-ptera` (about 6 minutes). Checks, each a stop-and-report if it fails:
  - items 1, 2, 3, 4, 5, 7 and 10 are equal to the committed record to 10 digits (one part each);
  - item 11b with the core agrees with the table of 19.15 to 0.05 N and 0.05 N m; without the core it is the committed item 11b to 10 digits;
  - item 9 with the core: 0 steps above 2 %; without: the committed values to 10 digits;
  - the kitefoil of items 6 and 11a is equal to the committed record to 6 digits;
  - the MiniPOC of item 11a with the core gives My 68.92, 67.96, 67.45, 67.04 N m at factors 1, 2, 4, 8 within 0.02 N m.
  Report the step times of item 6 before and after (the cost of the core).

- [ ] **Step 4: README.** The wake paragraph gets the core (the rule in three sentences, the source, what has no source, the setting). The limits: the item on a part in the wake of another part and the reference boat item get their new values; add the limits of 19.15 that a user must know (the MiniPOC elevator load at the saved plan; the wake of a part on its own points has no core; bound segments have no core). Each number of README that comes from the record agrees with the record file.

- [ ] **Step 5: Design 19.16, "Results of the wake core".** The tables of item 11b and item 9 as measured by the project code, against the prototype values of 19.15; the saved craft before and after (items 6, 8, 11a); the step times; the bands (unchanged, with the run that shows it); the corrections of the plan found in the run; what stays open (start from the list of 19.15 and say for each item what the run adds). No pointer to a ledger or to scratch files.

- [ ] **Step 6: Run** `pixi run test`, `pixi run lint`, `pixi run typecheck`, `pixi run test-validation` (20 passed with the new test). Look at one picture of the reference boat wake with the elevator (`hs` export and `pvpython`, to `~/claude-scratch/2026-11-22/stage2b-wake-core/pictures/`) and say in the report what it shows.

- [ ] **Step 7: Commit** in two commits: script, tests, record, README; then design 19.16.
