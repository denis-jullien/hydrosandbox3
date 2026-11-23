# Junction Wake Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Make the loads of a strut-foil junction converge with the mesh in a sway, in the captive solve and in the march (design 19.23, rules D, E, F).

**Architecture:** Rule D puts the aft corners of the march on their node lines. Rule F moves the nodes of a junction end onto the lattice of the other part and the mesh keeps a record of each junction. Rule E is one pure function, `junction_wake`, that gives the start corners of the wake, the patch triangles and the weights of the path on bound segments; the captive solve, the march and the loads use its result.

**Tech Stack:** Python 3.14, numpy, pixi (`pixi run test`, `test-validation`, `lint`, `typecheck`, `validate-2a --record`).

**Spec:** `docs/superpowers/specs/2026-11-19-simulator-design.md`, section 19.23 (and 19.15, 19.17, 19.19 for the cores and rules A to C).

**Prototype (read-only reference, not to import):** `~/claude-scratch/2026-11-23/junction-mesh/jw.py` (`snapped`, `line`, `patches`, `fan_arrays`, `net_with_path`, `steady`, `marched`), logs `jw_steady.log`, `jw_march3.log`, `real_march.log`. The prototype finds the junction by geometry; the code uses the arrays of the layout.

## Global Constraints

- Body axes: +x forward, +y starboard, +z down. `F_body[0] < 0` for a boat that moves forward.
- Do not invent physics: each new constant gets a docstring with its source or the words "no source" and the design section.
- A refactor deletes the old surface and moves all callers in the same commit. No shim.
- Comments, docstrings, reports: Simplified Technical English.
- Commits: one line, short subject plus the load-bearing numbers, no co-author line. Stage by path. Never stage `.trail/`. Do not run `trail note`.
- Bands are hard. A band that fails is reported with its numbers (status BLOCKED or DONE_WITH_CONCERNS); it is not changed and the code is not tuned to it.
- `references/`, `/home/denis/chGit/fcs-sandbox2`, `/home/denis/myGit/hydrosandbox2`, `/home/denis/myGit/marine-alexandria` are read-only.
- Each task ends with `pixi run test`, `pixi run lint` and `pixi run typecheck` clean. Tasks 4 to 6 also run `pixi run test-validation`.
- Large or lasting scratch files go to `~/claude-scratch/2026-11-23/junction-wake-sdd/`; not `/tmp`.
- The case of all numbers: a T (`tests/helpers.tee`), foil span 0.8 m at z 0.45, strut 0.45 m, surge 6, heave 0.2 m/s, with and without a sway of 0.5 m/s. "dFz" = total Fz with the sway minus total Fz without it. Mesh "16/8 x 4" = 16 foil strips, 8 strut strips, 4 chordwise panels on each.

## Review Focus

- Two parts of a junction on different frames, or a junction end beside the node lines of the other part, or a junction with no station on the other part: no junction record, one note for each in the mesh, the solver runs as before (Task 2 tests).
- A step with `nu[0] <= 0`, and a corner where the path along the side of the panel is negative: the aft corner is the trailing-edge node; `junction_wake` with equal corners gives no patch (Task 1, Task 3 tests).
- `wake_core` 0: the flat T with rules E and F gives finite loads and the far-field dFz of the design table within 0.6 N (Task 4 test). (On a cambered foil `wake_core` 0 has no junction core; that setting is for study only, design 19.23 rule F.)
- A joint angle on the frame that holds both parts (reference boat, rudder and elevator on `aft_yaw`): the captive case runs, the health is empty, the patch count is 0 for equal chords (Task 4 test).
- The wing between two tip plates (record item 12d, `hoerner1965` ch. VII eq. 18): the ratio stays in its band after rules E and F (Task 6, existing validation test).

---

### Task 1: Rule D, the aft corners of the march

**Files:**
- Modify: `src/hydrosandbox/solver/reference/march.py` (new `aft_corners`; `march` step 2 and 3; delete `_on_the_ring_sides`)
- Modify: tests of `_on_the_ring_sides` under `tests/solver/` (delete), `README.md` where it describes the aft corners
- Test: `tests/solver/test_march_aft_corners.py` (new)

**Interfaces:**
- Produces: `aft_corners(geometry: Geometry, te_ring: NDArray[np.int64], nu: NDArray[np.float64], dt_s: float, te_fraction: float) -> NDArray[np.float64]` (S, 2, 3). For strip `s`, side `g` (0 or 1): `t` = unit vector from `geometry.corners[te_ring[s], g]` (front corner of the trailing-edge ring) to `geometry.te_nodes[s, g]`; `path = dt_s * onset_of_body(nu, te_node)`; result `te_node + te_fraction * max(0, path . t) * t`.
- `march` uses it when `nu[0] > 0`; else the trailing-edge nodes, as now. `step_geometry` is `dataclasses.replace(moved, corners=corners)`.

- [ ] **Step 1: Write the failing tests** in `tests/solver/test_march_aft_corners.py`:
  - `test_aft_corner_is_on_its_node_line`: a lone wing layout, `nu = (6, 0.5, 0.2, 0, 0, 0.3)`, `dt_s` 0.005, `te_fraction` 0.25: for each strip and side, `cross(aft - te_node, te_node - front)` is below 1e-15 m^2 and `norm(aft - te_node) == pytest.approx(0.25 * 0.005 * dot(onset, t), rel=1e-12)`.
  - `test_aft_corner_is_the_node_when_the_path_is_backward`: `nu = (-1, 0, 0, 0, 0, 0)` given to `aft_corners` returns `geometry.te_nodes` exactly.
  - `test_march_keeps_bound_segments`: after one step of `march` on the lone wing with a sway of 0.5 m/s, `out.geometry.seg_end` and `seg_start` equal those of `layout.geometry()` (the old code moved the last-row ends).
- [ ] **Step 2: Run them, expect FAIL** (`aft_corners` not defined). `pixi run pytest tests/solver/test_march_aft_corners.py -q`
- [ ] **Step 3: Implement `aft_corners`, use it in `march`, delete `_on_the_ring_sides`** and its tests; update the module docstring and the `te_fraction` docstrings (`march`, `hs.Lattice`): "on the node line, design 19.23 rule D; the size is `katz1991` §13.12, the direction has no source".
- [ ] **Step 4: Add the validation test** `test_march_end_agrees_with_captive_equal_chords` to `tests/validation/test_junction.py`: T with equal chords (`tee(0.0)`), meshes 16/8 x 4 and 32/16 x 4, `hs.Lattice(wake_length_m=3.0)`, `dt_s` 0.005, march of 0.7 s: `abs(dFz_march_end - dFz_captive) <= 1.5` N at each mesh (7ca881a: 0.5 and 1.5 N; prototype with rule D: 0.1 and 0.2 N).
- [ ] **Step 5: Run `pixi run test`, `pixi run test-validation`, lint, typecheck.** A validation band of a march item that fails now: stop, report the item, the value and the band (BLOCKED).
- [ ] **Step 6: Commit** (`git add` the files by path): subject "Rule D: aft corners of the march on their node lines", with the two march-against-captive numbers.

### Task 2: Rule F, the foot snap, and the junction records

**Files:**
- Modify: `src/hydrosandbox/mesh/junctions.py` (new `Junction`, `snap_junction_ends`, `JUNCTION_LINE_TOLERANCE`), `src/hydrosandbox/mesh/mesh.py` (`Mesh.junctions`, `Mesh.junction_notes`; `mesh_unchecked` and `lattices` call the snap before the gates), `src/hydrosandbox/definition/reference.py` (comment of the front strut), `README.md`
- Test: `tests/mesh/test_junction_snap.py` (new); `tests/helpers.py` (`tee` gets `foil_airfoil: str = "0012"`, `strut_end_z_m: float | None = None`, `strut_y_m: float = 0.0`)

**Interfaces:**
- Produces: `Junction(part: str, end: int, other: str, line: int, moved_m: float)` frozen dataclass: `part` = part A with the junction end, `end` 0 (first section) or 1 (last), `other` = part B, `line` = span node index of the node line of B that the end is on, `moved_m` = largest node move.
- Produces: `snap_junction_ends(parts: Sequence[LiftingPart], lattices: Mapping[str, LatticeMesh]) -> tuple[dict[str, LatticeMesh], tuple[Junction, ...], tuple[str, ...]]` (moved lattices, records, notes).
- Produces: `Mesh.junctions: tuple[Junction, ...]`, `Mesh.junction_notes: tuple[str, ...]`.
- Rules (design 19.23, rule F): for each junction end (`junction_ends`), each node of the end row: direction = unit vector from its inner neighbour node to it; the nearest crossing (both senses) of that line with the triangles (`grid_triangles`) of the node grids of the other parts as built (before any snap); used when `abs(move) <= JUNCTION_FRACTION *` (straight distance from the first to the last node of the end row). A node with no crossing gets the move vector of the nearest node (by chord index) that has one. No node with a crossing: no move, no record, note `"<part> end <end>: no lattice of another part under it"`. `other` = the part with the most crossings. `ring_nodes` and `collocation` are made again from the moved nodes with the expressions of `lattice()`; `normals`, `eta`, `flap` stay.
- `line`: the span node index of `other` whose node polyline is nearest to the moved end nodes that had a crossing; a record is made when the largest distance is not more than `JUNCTION_LINE_TOLERANCE = 1e-6` times the end chord (a mesh guard, no source), else note `"<part> end <end>: beside the node lines of <other> (<d> mm), no wake rule"`. Parts on different frames: note `"<part> end <end>: <other> is on another frame, no wake rule"`, no record (the snap is done).

- [ ] **Step 1: Write the failing tests** in `tests/mesh/test_junction_snap.py`:
  - `test_flat_tee_gap_closes`: `tee(0.002)`: all nodes of the last row of the strut have z 0.45 within 1e-12; `mesh.junctions == (Junction("strut", 1, "foil", line, 0.002),)` with `line` the index of the foil node line at y 0 and `moved_m == pytest.approx(0.002)`.
  - `test_strut_behind_the_foil_keeps_a_straight_foot`: `tee(0.002, strut_chord_m=0.13)`: every node of the end row has z 0.45 (the nodes behind the foil trailing edge too).
  - `test_cambered_foot_is_on_the_foil_lattice`: `tee(0.0, foil_chord_m=0.14, strut_x_m=-0.01, foil_airfoil="4412", strut_end_z_m=0.444)`: each end node over the foil is on a triangle of the foil node grid within 1e-12 m; `moved_m` is above 0 and below 0.006.
  - `test_end_beside_a_node_line_gets_a_note`: `tee(0.0, strut_y_m=0.003)`: `mesh.junctions == ()` and one note that holds `"beside the node lines of foil"`.
  - `test_reference_boat_records`: `hs.reference_boat()` default plan: records for `("front_strut", 1, "front_foil")` and `("rudder", 1, "elevator")`; no notes; `mesh.report.passed`.
  - `test_free_wing_has_no_record`: a lone wing: `junctions == ()`, `junction_notes == ()`, lattice arrays equal to those of `lattice()`.
- [ ] **Step 2: Run them, expect FAIL.**
- [ ] **Step 3: Implement** the snap, the records and the two `Mesh` fields; `mesh.document`-style outputs that list the mesh get the records and notes if such an output exists (follow what `report` does).
- [ ] **Step 4: Run `pixi run test`.** Tests that pin loads of the T with a gap or of the boat change with the snap: update a pinned value only where the test pins the code of before on purpose; say each one in the report with old and new value. A gate that fails on a reference vessel after the snap: BLOCKED.
- [ ] **Step 5: lint, typecheck, commit**: subject "Rule F: junction end nodes snapped onto the other lattice; Mesh.junctions", with the largest move of the reference boat in mm.

### Task 3: The junction arrays of the layout and `junction_wake`

**Files:**
- Modify: `src/hydrosandbox/solver/layout.py` (`Layout.seg_line`, `Layout.strip_line`, `Layout.junction_line`)
- Create: `src/hydrosandbox/solver/reference/junction.py`
- Test: `tests/solver/test_junction_wake.py` (new)

**Interfaces:**
- Produces in `Layout`: node lines are counted over all parts in part order, `n_span + 1` for each part. `strip_line (S, 2)`: the node line of side 0 and side 1 of each strip. `seg_line (M,)`: the node line of a chordwise bound segment, -1 for a leading segment. `junction_line (J, 2)`: for each `Mesh.junctions` record, the node line of the end of A and the node line of B.
- Produces: `JunctionWake` frozen dataclass: `lead (S, 2, 3)` start corners of the wake of each strip (side 0, side 1); `patch_corners (P, 4, 3)`; `patch_strip (P,)`; `patch_edge (P,)` 1 or 3, the path edge of the triangle; `seg_index (K,)`; `seg_strip (K,)`; `seg_weight (K,)`.
- Produces: `junction_wake(layout: Layout, geometry: Geometry) -> JunctionWake`. `geometry.corners` holds the aft corners of the step. Default `lead[s] = corners[te_ring[s]][[3, 2]]`.
- Rule (design 19.23, rule E; prototype `patches`, `net_with_path`): for each junction, the points of a line of a strip side = the front corners of its rings from the leading edge, then the aft corner of its trailing-edge ring. `t` = unit vector from the front corner of the trailing-edge ring of B on the line to the trailing-edge node there. `P_A`, `P_B` = aft corners of A and of B on the line. `(P_A - P_B) . t < -1e-9` m: A ends ahead, its end strip gets the patch and `lead = P_B`, path = `P_A`, then the line points of B (not its last) with `(q - P_A) . t > 1e-9`, then `P_B`. `> 1e-9`: each strip of B on the line gets the patch and `lead = P_A`, path along the line points of A. Else nothing. Triangle of piece `k` for a strip whose side on the line is 1: `[up, path[k], path[k+1], path[k+1]]`, `patch_edge` 1; side 0: `[path[k], up, path[k+1], path[k+1]]`, `patch_edge` 3; `up` = the other aft corner of the strip.
- Weights: for each chordwise bound segment on the line of the other part (`seg_line`), `front` and `aft` its ends in the sense of `t`: covered part `c = 1 - clip(((P_old - front) . (aft - front)) / |aft - front|^2, 0, 1)`; when `c > 0`: `seg_weight = c * (+1 if the strip side is 1 else -1) * (+1 if the segment runs from front to aft else -1)`, `seg_strip` = the patched strip. The loads add `seg_weight * gamma[te_ring[seg_strip]]` to the net circulation of `seg_index`.

- [ ] **Step 1: Write the failing tests** in `tests/solver/test_junction_wake.py` (layouts of `tee` meshes 16/8 x 4, `hs.mesh_unchecked` is not needed: `hs.mesh`):
  - `test_equal_chords_give_no_patch`: `tee(0.0)`: `P == 0`, `K == 0`, `lead` equals the default.
  - `test_strut_ahead_patches_the_strut_foot`: `tee(0.0, foil_chord_m=0.14, strut_x_m=-0.01)`: `patch_strip` is the last strip of the strut only; `lead[foot, 1]` equals the aft corner of the foil rings on the line; all other `lead` rows are the default; `patch_corners[:, 2] == patch_corners[:, 3]`; `patch_corners[k, 2] == patch_corners[k + 1, 1]` (the path is one chain from the strut aft corner to the foil aft corner); every `seg_index` is a chordwise segment of the foil on the junction line; exactly one weight has a size in (0, 1), the others 1.
  - `test_strut_behind_patches_the_two_foil_strips`: `tee(0.0, strut_chord_m=0.13)`: two values in `patch_strip`, both foil strips with a side on the line; their `lead` on that side equals the strut foot aft corner; `seg_index` are chordwise segments of the strut end line.
  - `test_weights_close_the_line`: strut ahead; `gamma` = 1 on all rings of the strut foot strip, and on the foil the values that make the net circulation of the foil segments on the line equal to minus the circulation of the strut ring beside them... simpler and exact: with `gamma` 0 on the foil and 1 on the strut foot strip, `sum(seg_weight * 1.0 * (seg_end - seg_start)[seg_index])` equals, within 1e-12 m, the vector from the projection of the strut aft corner on the line to the trailing-edge node of the foil on the line, times -1 or +1 (one sign for all pieces; pin the sign that Task 4 needs after its far-field test passes).
  - `test_layout_lines`: `strip_line[s, 1] == strip_line[s + 1, 0]` inside a part; `seg_line` is -1 exactly where `seg_chordwise` is False; `junction_line` of the T names the last line of the strut and the middle line of the foil.
- [ ] **Step 2: Run them, expect FAIL.**
- [ ] **Step 3: Implement** the layout arrays and `junction.py`.
- [ ] **Step 4: Run tests, lint, typecheck; commit**: subject "junction_wake: start corners, patch triangles, path weights (rule E geometry)".

### Task 4: Rule E in the captive solve and the loads

**Files:**
- Modify: `src/hydrosandbox/solver/reference/kernels.py` (`straight_wake` takes the start corners; `solve_steady` takes the patch), `src/hydrosandbox/solver/reference/loads.py` (`loads` and `free_stream_force` take the junction wake), `src/hydrosandbox/sim/simulator.py` (`captive_solve`, `CaptiveSolve.junction`, `force_check_differences`, `_fields`), `scripts/validate_stage2a.py` (callers only), `README.md`
- Test: `tests/solver/test_junction_loads.py` (new), `tests/validation/test_junction.py`

**Interfaces:**
- Consumes: `junction_wake`, `JunctionWake` (Task 3).
- `straight_wake(lead: ArrayLike, direction: ArrayLike, length_m: float)`: `lead` (S, 2, 3); all callers move.
- `solve_steady(..., patch: JunctionWake | None = None, patch_core_m: ArrayLike | None = None)`: the velocity of each patch triangle at the collocation points is added to the column of `te_ring[patch_strip]` (`np.add.at`).
- Patch core: radius (P, 4), 0 but on `patch_edge`, where it is `wake_core / 2` times the distance of the two trailing-edge nodes of the strip (the rule of a trailing segment, design 19.15); it acts at points of other parts (`point_part` / `ring_part` of `ring_velocity`, the part of a triangle is the part of its strip); `wake_core` 0: no core.
- `loads(..., junction: JunctionWake | None = None)`: net circulation with the weights; the triangles in the induced velocity with `gamma[te_ring[patch_strip]]` and the patch core.
- `free_stream_force(layout, geometry, gamma, onset_velocity, density_kgm3, lead=None)`: the span vector of a strip is `lead[s, 1] - lead[s, 0]` (None: the trailing-edge nodes).
- `CaptiveSolve` gets `junction: JunctionWake`; the fields of a result list the wake rings and then the patch triangles with their circulation.

- [ ] **Step 1: Write the failing tests.** `tests/solver/test_junction_loads.py`:
  - `test_no_junction_is_unchanged`: lone wing and `tee(0.0)` (equal chords): `captive_solve` gives the loads of the commit of Task 3 (pin `total_wrench` of both before the change, 1e-12 relative).
  - `test_wake_core_zero_is_finite_on_the_flat_tee`: strut ahead, `hs.Lattice(wake_core=0.0)`, 32/16 x 4: all loads finite; far-field dFz (`free_stream_force` with `lead`) within 0.6 N of -3.87.
  - `test_joint_angle_on_the_shared_frame`: reference boat, captive, rudder joint angle 0.1 rad, sway 0.5: health `()`, `junction.patch_strip` has no strip of the rudder or the elevator.
  `tests/validation/test_junction.py`:
  - `test_far_field_converges_strut_ahead` and `..._strut_behind`, flat, meshes 16/8, 32/16, 64/32 x 4: largest minus smallest far-field dFz is not more than 1.5 N (prototype: -4.03, -3.87, -3.95 and -7.61, -7.96, -8.21).
  - `test_loads_agree_with_far_field`: the same six cases: `abs(dFz_loads - dFz_far) <= 2.5` N (prototype up to 1.6 N).
  - `test_strut_behind_strut_loads_are_steady`: strut Fy at the sway, three meshes: largest minus smallest is not more than 1 % of the mean (prototype -364.6, -365.6, -366.7; 7ca881a -365.9, -368.1, -370.5 is 1.3 %).
- [ ] **Step 2: Run them, expect FAIL.**
- [ ] **Step 3: Implement.** `captive_solve`: geometry, `junction_wake`, `straight_wake(junction.lead, ...)`, cores, `solve_steady` with the patch, `loads` with the junction.
- [ ] **Step 4: Run `pixi run test`, `pixi run test-validation`, lint, typecheck.** A value-pinned test of the reference boat changes (its front strut ends 30 mm ahead): update the pin, give old and new value in the report. A band that fails: BLOCKED with the numbers.
- [ ] **Step 5: Commit**: subject "Rule E in the captive solve and the loads", with the far-field dFz of the two shapes at the three meshes.

### Task 5: Rule E in the march

**Files:**
- Modify: `src/hydrosandbox/solver/reference/march.py` (`march`, `MarchOutput.patch_corners`, `MarchOutput.patch_gamma`), `src/hydrosandbox/sim/simulator.py` (`prescribed`, fields)
- Test: `tests/solver/test_march_junction.py` (new), `tests/validation/test_junction.py`

**Interfaces:**
- Consumes: `aft_corners` (Task 1), `junction_wake` (Task 3), patch core and `loads(..., junction=...)` (Task 4).
- In a step: `corners` with the aft corners; `junction = junction_wake(layout, step_geometry)`; the newest wake row goes from `junction.lead` to `wake_advance(last_lead, nu, dt_s)` (`last_lead` replaces `last_aft`); the patch triangles are added to the matrix columns of `te_ring[patch_strip]` before the inverse (the key of the inverse does not change); the loads get the junction.
- `MarchOutput.patch_corners (P, 4, 3)`, `patch_gamma (P,)` of the last step; `wake_corners` keeps whole rows of S strips.

- [ ] **Step 1: Write the failing tests.** `tests/solver/test_march_junction.py`:
  - `test_newest_row_starts_at_the_common_corner`: strut ahead, 16/8 x 4, two steps with a sway: the corner of the newest wake row of the strut foot strip on the junction side equals the corner of the foil strips there, and equals the last point of the patch path.
  - `test_no_junction_march_is_unchanged`: lone wing, 10 steps: `part_wrench` equals that of the commit of Task 4 (pin before the change, 1e-12 relative).
  `tests/validation/test_junction.py`:
  - `test_march_end_agrees_with_captive_unequal_chords`: strut ahead and strut behind, flat, 16/8 and 32/16 x 4, `wake_length_m` 3, 0.7 s: `abs(dFz_march_end - dFz_captive) <= 1.5` N.
- [ ] **Step 2: Run them, expect FAIL.**
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run tests, validation, lint, typecheck; commit**: subject "Rule E in the march", with the four march-against-captive differences.

### Task 6: Record item 13, the whole record made again, the texts

**Files:**
- Modify: `scripts/validate_stage2a.py` (item 13, page), `tests/validation/data/` (the record), `tests/validation/test_junction.py` (bands of item 13 from the record), `README.md`, `docs/superpowers/specs/2026-11-19-simulator-design.md` (new section 19.24, results)

**Interfaces:**
- Item 13 (design 19.23): shapes `equal` (`tee(0.0)`), `ahead_flat` (`foil_chord_m=0.14, strut_x_m=-0.01`), `ahead_4412` (the same with `foil_airfoil="4412", strut_end_z_m=0.444`), `behind_flat` (`strut_chord_m=0.13`), `behind_4412` (the same with `foil_airfoil="4412", strut_end_z_m=0.444`); meshes 16/8, 32/16, 64/32 x 4 and 64/32 x 8; for each: captive far-field dFz, captive dFz from the loads, strut Fy and Fz at the sway, the sum of the strut foot circulation and the foil jump at the trailing-edge rings (design 19.23, cause 1), the dFz from the loads at the end of a march of 0.7 s (`wake_length_m` 3, `dt_s` 0.005).
- Bands (hard): band 1, for each shape the largest minus the smallest captive far-field dFz over the four meshes is not more than 1.5 N; band 2, for each shape and mesh `abs(march dFz - captive dFz from the loads) <= 1.5` N; band 3, for each shape the largest minus the smallest march dFz over the four meshes is not more than 1.5 N.

- [ ] **Step 1:** Add item 13 to the script and its part of the page (a table for each shape, the three bands with pass or fail). Keep the run time in bounds with `--workers`; say the time of item 13 in the report.
- [ ] **Step 2:** `pixi run validate-2a --record` for all items. Compare with the record of the commit before Task 1: for each item, the count of numbers that changed and the largest relative change; each band that changed state.
- [ ] **Step 3:** Tests of item 13 bands from the record in `tests/validation/test_junction.py`; `pixi run test-validation`.
- [ ] **Step 4:** README (rules D, E, F; limits of design 19.23) and design section 19.24 "Results of 19.23": the tables of item 13, the changes of the other items, every band that failed, what the reference boat and the MiniPOC give (dFz with a sway of the boat at default, x2 and x4 strips, captive), what is not done.
- [ ] **Step 5:** `pixi run test`, `test-validation`, `test-cad`, lint, typecheck; commit: subject "Record item 13 and the record made again after rules D, E, F", with the three band results.
