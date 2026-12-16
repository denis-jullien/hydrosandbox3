# SiFly craft file and moving panel: implementation plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Make SiFly a hydrosandbox3 craft (`vessels/sifly/sifly.py`) with a welded elevator whose two panels turn (`hs.MovingPanel`), and give the plant node a SiFly run file (`vessels/sifly/plant.py`).

**Architecture:** A moving panel is a span range of one typed foil. Its strips are marked in the existing `flap` array of the lattice from chord index 0, so the flap path of both engines turns the kinematic normals of all its rings. Two new layout arrays (`flap_whole`, `ring_arm_sign`) and one new lattice field (`pivot`) carry what differs from a flap. One Warp kernel changes. The craft file is hand-written literals with an origin for each value.

**Tech Stack:** Python 3.14, NumPy reference engine, Warp device engine, pytest, pixi (envs `default`, `tables`, `ros`).

**Spec:** `docs/superpowers/specs/2026-12-16-sifly-craft-design.md` (approved by Denis 2026-12-16). Section numbers below ("design 8.3") are of this spec. The sister spec `docs/superpowers/specs/2026-12-16-controller-node-design.md` owns the applied-command states (its 6.1 item 3).

## Global Constraints

- Body axes: +x forward, +y starboard, +z down. World NED. `F_body[0] < 0` for forward motion.
- No invented physics. A number or a rule has a corpus source, a source line of the definition, or the words "no source". Search the marine-alexandria corpus with full questions.
- Never use validation data, digitised points, citations or fitted numbers of fcs-sandbox2 ("S2"). Only its SiFly geometry definition is trusted. Read S2 only with `git -C /home/denis/chGit/fcs-sandbox2 show e19fdcbf:<path>`; never write there.
- The B-series table is transcribed from the corpus page image (`lewandowski2004`, Appendix B, p. 136), not from S2 and not from the OCR text.
- Commits: ONE line, facts and numbers, no co-author line, no session line.
- A refactor deletes the old surface and migrates the callers in the same commit. No shims.
- Text (comments, docstrings, documents): ASD-STE100 style.
- Never touch or commit `.trail/learnings/`, nor the local edits of `CLAUDE.md` and `.gitignore` of the main checkout.
- Scratch, stores and clones: `~/claude-scratch/2026-12-16/sifly/`. Never `/tmp` for large files. Delete clones and build folders when a task ends; keep results and reports.
- GPU: read `memory.free` from `nvidia-smi`, leave 1 GB free, one heavy job at a time. The test tasks of pixi already cap memory at 16 GB; a job outside them runs under `systemd-run --user --scope -q -p MemoryMax=16G -p MemorySwapMax=0`.
- Tests per task: the focused tests of the task plus the guard set `pixi run test tests/baseline/test_frozen_keys.py tests/baseline/test_typed_crafts.py tests/test_import_boundary.py` (the task `test` has the memory cap and the workers; the default options of `pyproject.toml` leave out the marks `cad_slow` and `reference_slow`; the Warp flight keys run on the GPU). Run the guard set one time for each task, on its final tree. The whole tier runs one time, in Task 8.
- The gate of the panel work (design C11): 0 existing baseline keys with a changed value.
- Names of the contract (design 5.3), exact: parts `main_foil`, `mast`, `pod`, `elevator`, `shaft`, `ballast`; panels `elevator_p`, `elevator_s`; actuators `servo_p`, `servo_s`, `esc`; sensors `a121_left`, `a121_right`, `vn300`; commands `elevator_p_cmd`, `elevator_s_cmd`, `shaft_cmd`.

## Rulings of this plan (my calls; Denis checks them)

- **PR1. The run file has 16 states in this plan.** The three applied-command states (x16 to x18) need the source kind `"<control>.applied"`, which the controller plan builds (controller design 6.1 item 3, order step 3; SiFly design B13). So goal G7 lands in two steps: 16 states and 3 controls here, 19 states in the controller plan. `Run.stale_periods` is also built there.
- **PR2. A document writes `panels` only when the foil has a panel.** So each saved `craft.json` and each document digest of the existing crafts stays byte-equal. A document with no `panels` key reads as no panels.
- **PR3. New baseline keys are not changed keys.** `tests/baseline/record.py` walks each field of the lattice and of the layout, so the new fields (`pivot`, `flap_whole`, `ring_arm_sign`) add keys to each craft. They are added with `tests/baseline/update.py` and one section in `tests/baseline/rulings.md`. No existing key may change its value.
- **PR4. A121 `start_m = 0.10` for SiFly (no source).** The radars are at z = 0, so the range at the trim height is 0.20 m, which is exactly the MiniPOC `start_m`. 0.10 m leaves 0.10 m below the trim range. Design open point O5 stays open for the real value.
- **PR5. No board STL and no `hs.Reference`.** Design 5.8: only after the owner's word (O7), which he did not give.
- **PR6. The run-file tests use the mark `plant_run`.** The run file builds the simulator and solves the trim at import and needs `HS_STORE`. The mark text in `pyproject.toml` is widened to both run files.
- **PR7. The panel tests use a small typed wing** (`tests/panel_wing.py`), not SiFly. So Tasks 1 to 5 need no SiFly file and no tables.
- **PR8. The display reuses `FlapScene`** with the pivot ends as `hinge_a`, `hinge_b` and all rings of the panel strips. So the studio page needs no change. If the page has logic that holds only for a trailing-edge flap, the implementer reports it and stops at the scene.
- **PR9. The limit "no hull force below height 0" is text** in the docstring of the craft file and in the record (design B6), not a new health line.
- **PR10. SiFly joins the baseline** as the craft `file_sifly` (Task 8), so the panel path has frozen keys. It is loaded as the other file crafts are (`tests/baseline/crafts._loaded`: the solve with `tables=None`), so it needs no store and no tables in the repository. The kept tables of SiFly stay in the scratch store (design B7: the MiniPOC practice). The added tier time is reported.

## Review Focus

1. A foil with panels that is mirrored (`hs.reflected` or the reflection rule of the document): the panel must cover the mirrored span range `(n-1-j, n-1-i)` and keep its sign. Test in Task 1.
2. A craft with a flapped foil and another foil with panels: the flap signals and the panel signals must keep the order "flaps then panels of each part, in part order" in the layout and in both engines. Test in Task 3.
3. A collocation point exactly on the pivot line (the T2 case: 7 rings, pivot 0.25): arm 0, finite values, no NaN in the onset. Test in Task 3.
4. A foil with panels on a joint (`on=`): the pivot line moves with its rigid group, the arm sign does not change. Test in Task 3.
5. A saved project of a craft with panels: `hs.to_document` then `hs.from_document` gives an equal craft, and an old document with no `panels` key still loads. Test in Task 1.

---

### Task 1: `hs.MovingPanel` in the definition

**Files:**
- Modify: `src/hydrosandbox/definition/parts.py` (new class near `Flap` at :455; `Foil` at :905; `Thing` at :1477; `FirstOrder` at :301; `unit_of`, `travel_of`)
- Modify: `src/hydrosandbox/definition/craft.py` (`_JOINT_OR_FLAP` near :610, `thing`, `things`, `controls`)
- Modify: `src/hydrosandbox/definition/reflection.py` (:109-133, :240)
- Modify: `src/hydrosandbox/project/document.py` (layers table near :939, the flap records near :1133)
- Modify: `src/hydrosandbox/__init__.py` (export `MovingPanel`), `hs describe` (find the flap lines of the describe text)
- Modify: `docs/write-a-craft.md`, `docs/interface.md`, `GLOSSARY.md` (term "moving panel")
- Create: `tests/panel_wing.py`, `tests/definition/test_moving_panel.py`

**Interfaces:**
- Produces:
  ```python
  @dataclass(frozen=True)
  class MovingPanel:
      name: str
      pivot_x_over_c: float = 0.25
      # keyword only:
      sections: tuple[int, int]
      limits_rad: tuple[float, float]      # from exactly one of limits_deg / limits_rad
      declared_at: str | None = None
      # signals and command as Flap: .angle (rad), .rate (rad/s), .command (name "<name>_cmd")
  hs.Foil(name, sections=(...), *, source=None, flaps=(), panels=(), on=None, ends_on=None)
  Thing = Joint | Flap | MovingPanel | Propeller
  ```
- Produces: `tests/panel_wing.py`:
  ```python
  CHORD_M = 0.2; SPEED_MS = 6.0; PIVOT = 0.25
  def panel_craft(*, flapped_tail: bool = False, on_joint: bool = False) -> hs.Craft
      # foil "wing": NACA 0012, sections at y = -1.0, -0.4, 0.4, 1.0, chord 0.2, twist 0, z 0;
      # panels "panel_p" sections (0, 1) and "panel_s" sections (2, 3), limits_deg (-20, 20);
      # actuators FirstOrder("servo_p", panel_p, 0.02), FirstOrder("servo_s", panel_s, 0.02);
      # flapped_tail: a second foil "tail" 1 m aft with one hs.Flap("tail_flap", 0.7, ...);
      # on_joint: the wing is on a Joint "tilt" about +y at the wing quarter chord.
  def panel_solve(chordwise: int = 4) -> hs.Solve     # as tests/lattice_hinge.flap_wing builds it
  ```

- [ ] **Step 1: Write the failing tests** in `tests/definition/test_moving_panel.py`:
  - `test_a_panel_owns_angle_rate_and_command`: `panel.command.name == "panel_p_cmd"`; `craft.thing("panel_p", hs.MovingPanel) is panel`; `[c.name for c in craft.controls()]` holds `panel_p_cmd` and `panel_s_cmd`; `hs.unit_of(panel) == "rad"`; `hs.travel_of(panel) == (-math.radians(20), math.radians(20))`.
  - `test_a_first_order_drives_a_panel`.
  - `test_refusals` (parametrized; each raises `hs.InvalidDefinition`, design T-9): `sections=(1, 1)`, `(2, 1)`, `(0, 4)` on a 4-section foil, `(-1, 1)`, two panels `(0, 2)` and `(1, 3)` (overlap), a foil with `flaps` and `panels`, a foil with `source=` and a panel, `pivot_x_over_c` -0.01 and 1.01, both limits, no limits, a name with a dot, a panel name equal to a frame or thing name of the craft.
  - `test_two_panels_may_share_a_section` : `(0, 1)` and `(1, 3)` is accepted.
  - `test_document_round_trip` (Review Focus 5): `hs.from_document(hs.to_document(craft)) == craft`; `"panels" not in` the document of a foil with no panel; the document of `tests/baseline` craft `saved_minipoc` is byte-equal to `vessels/minipoc/project/craft.json` (PR2).
  - `test_a_mirrored_foil_mirrors_its_panels` (Review Focus 1): a foil with one panel `(0, 1)` of 4 sections, mirrored by `hs.reflected(part, name=...)` (`definition/reflection.py:89`), has the panel `(2, 3)`, named as a mirrored flap is named (`_reflected_flap`, :245), with the same travel and pivot.
  - `test_describe_lists_the_panels`: the text of `hs.describe(craft)` holds `panel_p` with its pivot 0.25, its sections and its travel in degrees.
- [ ] **Step 2: Run** `pixi run pytest -q tests/definition/test_moving_panel.py`. Expected: FAIL (`hs.MovingPanel` does not exist).
- [ ] **Step 3: Implement** the class, the `Foil.panels` field and its checks, the `Thing` union and each place that switches on `Flap` as a thing (`FirstOrder`, `unit_of`, `travel_of`, `craft.py`). Do not touch `_flap_rule`, `flap_range`, `flap_hinge`: a panel is not a flap there (design 8.2, "not chosen"). Sign text in the docstring: a positive angle turns the trailing edge toward the lower side of the foil.
- [ ] **Step 4: Document, reflection, describe.** Document form of a panel: `{"name", "pivot_x_over_c", "sections": [i, j], "limits_rad": [lo, hi], "declared_at"}` in the list `panels` of the foil, written only when not empty (PR2).
- [ ] **Step 5: Docs.** `docs/write-a-craft.md`: a section "A moving panel" with the SiFly example of design 8.2 and the stated limit L1 (design 8.5) in 4 lines. `GLOSSARY.md`: "moving panel: a span range of a foil that turns as one piece about a pivot line" (no implementation detail).
- [ ] **Step 6: Run** the focused test, the guard set, `pixi run lint`, `pixi run typecheck`. Expected: PASS, clean.
- [ ] **Step 7: Commit** (one line, for example `hs.MovingPanel in the definition: Foil.panels by section index, thing with angle/rate/command, document writes panels only when present, mirrored (n-1-j, n-1-i); N refusals tested; saved projects byte-equal`).

### Task 2: the panel in the lattice

**Files:**
- Modify: `src/hydrosandbox/mesh/lattice.py` (`LatticeMesh` :136, `lattice` :190-260, `_chordwise` :278, `hard_points` :301)
- Test: `tests/mesh/test_panel_lattice.py`

**Interfaces:**
- Consumes: `Foil.panels`, `tests/panel_wing.py`.
- Produces: `LatticeMesh.pivot: NDArray[np.float64]` of shape (P, 2, 3): the two ends of the pivot line of each panel of the part, in the order of `Foil.panels`, in the axes of the lattice nodes; shape (0, 2, 3) for a part with no panel. `LatticeMesh.flap` holds the number `len(flaps) + k` for every ring of the strips of panel `k`, from chord index 0. `hinge_index` stays -1 for a foil with panels and no flap.

- [ ] **Step 1: Write the failing tests** (design T-10):
  - `test_all_rings_of_the_panel_strips_are_marked`: on the panel wing, for each strip between the `eta` of sections 0 and 1, `flap[strip, :] == 0`; between sections 2 and 3, `== 1`; between 1 and 2, `== -1`.
  - `test_no_hinge_edge`: `hinge_index == -1` and `x_over_c` equals the `x_over_c` of the same wing with no panel (bit-equal).
  - `test_the_panel_ends_are_strip_edges`: the `eta` of sections 1 and 2 are in the spanwise node `eta` (bit-equal to `Shape.stations`).
  - `test_no_tiny_strip`: no strip width under 0.1 times the mean ring chord.
  - `test_the_pivot_ends`: `pivot[0, 0]` equals the point at 0.25 of the chord of section 0 and `pivot[0, 1]` that of section 1, to 1e-12 m; a panel with `pivot_x_over_c=0.4` gives the 0.4 points.
  - `test_a_part_with_no_panel_has_an_empty_pivot`: shape `(0, 2, 3)`, and `flap` of `tests/lattice_hinge.flap_wing(4)`'s lattice is bit-equal to before (compare with a literal copy made before the change).
- [ ] **Step 2: Run** `pixi run pytest -q tests/mesh/test_panel_lattice.py`. Expected: FAIL.
- [ ] **Step 3: Implement.** The panel ends are hard points with the `eta` of their sections read from the shape stations (the same numbers as the kinks; never computed again from metres: design 8.2, a difference of 1.2e-7 gave a strip of 1.19e-7 m).
- [ ] **Step 4: Run** the focused test and the guard set. The guard set now reports new keys `mesh/lattice/<part>/pivot` only if `test_typed_crafts.py` compares key sets; if it does, add the keys with `tests/baseline/update.py` and one section in `rulings.md` (PR3) in this task. Expected: no existing key changed.
- [ ] **Step 5: Commit.**

### Task 3: the panel in the layout and the reference engine

**Files:**
- Modify: `src/hydrosandbox/solver/layout.py` (`Geometry.flap_arm_m` :68-85, `Layout` :94-200, `geometry` :246-316, `layout` :325-460, `_hinge` :487-504)
- Modify (only if the audit of Step 5 finds a fault): `src/hydrosandbox/sim/validity.py`, `sim/trim.py`, `sim/simulator.py`, `sim/advance.py`, `solver/reference/cut.py`, `solver/reference/step.py`, `solver/hinge.py`, `solver/lift_tables.py`, `solver/table_jobs.py`
- Test: `tests/solver/test_panel_layout.py`, `tests/sim/test_panel_reference.py`

**Interfaces:**
- Consumes: `LatticeMesh.pivot`, the panel marks in `LatticeMesh.flap`.
- Produces on `Layout`:
  - `flap_signals`: the flap angle signals of each part and then its panel angle signals, in part order.
  - `hinge_point`, `hinge_axis`: a row for each panel: the pivot ends and the unit axis, signed so that a positive angle moves the trailing edge toward the lower side.
  - `flap_whole: NDArray[np.bool_]` (F,): True for a panel row.
  - `strip_flap` (S,): -1 for a panel strip.
  - `ring_arm_sign: NDArray[np.float64]` (R,): -1.0 for a panel ring whose collocation chord fraction is less than `pivot_x_over_c` (read from the chordwise stations, not from the pose); +1.0 for every other ring.
  - `Geometry.flap_arm_m = ring_arm_sign * |arm|`.

- [ ] **Step 1: Write the failing layout tests** in `tests/solver/test_panel_layout.py`:
  - `test_panel_sign` (T-6): `panel_p` at +0.1 rad; the kinematic normals of its rings equal the 0-angle normals turned +0.1 rad about body +y, to 1e-12; the normals of the matrix, the corners and the collocation points are bit-equal to the 0-angle case.
  - `test_identity` (T-11): for each panel ring and an onset `(6, 0, 0.3)`, `onset @ n_kin(delta)` equals `(R_y(-delta) @ onset) @ n` to 1e-12 at delta 0.1 and 0.35 rad.
  - `test_signed_arm` (T-12): with `chordwise=4`, `ring_arm_sign` is -1.0 for the rings of chord index 0 of the panel strips (collocation at 0.1875 of the chord) and +1.0 for all others; `flap_arm_m` is negative there and equals `ring_arm_sign * abs(flap_arm_m)`.
  - `test_existing_crafts_keep_their_arm`: for `tests/lattice_hinge.flap_wing(4)` and `tests.built_crafts.typed_minipoc()`: `ring_arm_sign` is all +1.0 and `flap_arm_m >= 0` everywhere.
  - `test_a_collocation_point_on_the_pivot` (Review Focus 3): `chordwise=7`: the ring of chord index 1 has `abs(flap_arm_m) < 1e-12`; all geometry arrays are finite.
  - `test_panel_strips_have_no_flap` (T-13): `strip_flap == -1` on the panel strips; `flap_whole` is `[True, True]`; `hydrosandbox.solver.hinge.flap_tables(...)` gives None for the panel craft; `hs.tables_needed` gives no hinge job; the lift factor `f_d` of each panel strip is 1.0 (`tau_p` NaN, `solver/lift_tables.py:570`); the drag read of a panel strip is the read at flap angle 0 (`solver/reference/drag.py:71`): its section drag at panel angle +0.1 rad equals the table value at the strip lift coefficient and flap 0.
  - `test_flaps_then_panels_in_part_order` (Review Focus 2): `panel_craft(flapped_tail=True)`: `flap_signals == (panel_p.angle, panel_s.angle, tail_flap.angle)`; `flap_whole == [True, True, False]`; `strip_flap` of the tail strips is 2.
  - `test_a_panel_on_a_joint` (Review Focus 4): `panel_craft(on_joint=True)` with the joint at 0.2 rad: `hinge_point` of the panels equals the 0-angle pivot ends turned by the joint; `ring_arm_sign` is equal to the 0-angle case.
- [ ] **Step 2: Run.** Expected: FAIL.
- [ ] **Step 3: Implement** in `layout.py`. In `_hinge`, a panel reads `LatticeMesh.pivot`; the "aft" direction for the axis sign is from the pivot to the trailing-edge nodes (design 8.3). `strip_flap` is `ring_flap[te_ring]` with the panel rows set to -1.
- [ ] **Step 4: Write the reference-engine tests** in `tests/sim/test_panel_reference.py` (reference engine, formula tables as `tests/baseline/crafts._formula_table` makes them, captive cases):
  - `test_a_positive_panel_angle_gives_more_lift`: both panels at +0.05 rad against 0: `F_body[2]` is more negative (more lift up); both at -0.05: less.
  - `test_differential_panels_roll_the_craft`: `panel_p` +0.05, `panel_s` -0.05: the roll moment `M_body[0]` is not 0 and changes sign when the two angles are swapped; the lift is equal for the two swapped cases to relative 1e-9 (the wing is symmetric about y = 0).
  - `test_the_panel_moment_is_about_the_pivot`: the flap moment output of `panel_p` equals the sum over its rings of `(r - pivot) x F . axis`, to 1e-9 relative.
  - `test_the_rate_term_changes_sign_ahead_of_the_pivot`: `collocation_onset` with `flap_rate = 1 rad/s` for `panel_p` and no body motion: the added onset along `normals_kinematic` is `+|arm|` behind the pivot and `-|arm|` ahead, to 1e-12.
  - `test_a_march_with_a_panel_step_is_finite`: 200 steps, the command of both panels steps from 0 to 0.1 rad at step 20: all outputs finite, the panel angle reaches 0.1 rad to 1e-3, no health line of the kind hinge.
- [ ] **Step 5: Audit (design B11).** Read each use of `ring_flap`, `flap_arm_m`, `strip_flap`, `flap_signals`, `hinge_index` in `sim/validity.py` (:286, :408, :470), `sim/trim.py`, `sim/simulator.py`, `sim/advance.py`, `solver/reference/cut.py`, `solver/reference/loads.py`, `solver/reference/drag.py`, `solver/lift_tables.py`, `solver/hinge.py`, `solver/table_jobs.py`, `solver/drag_tables.py`, `cad/solid_file.py`. For each, write one line in the task report: file:line, what it does for a panel row or a panel strip, "right" or "fixed". A use that reads `hinge_index` or `x_over_c[hinge_index]` for a flap row must not run for a panel row (`flap_whole`). Fix each fault with a test.
- [ ] **Step 6: Run** the focused tests and the guard set; add the new layout keys to the baseline as in Task 2 Step 4 (PR3). Expected: PASS; 0 existing keys changed.
- [ ] **Step 7: Commit.**

### Task 4: the panel in the Warp engine

**Files:**
- Modify: `src/hydrosandbox/solver/device/_geometry_kernels.py` (:73, :91-112), `src/hydrosandbox/solver/device/geometry.py` (:140-211, :344), `src/hydrosandbox/solver/device/arrays.py` (:5-55)
- Read (audit, change only on a fault): `src/hydrosandbox/solver/device/_lift_kernels.py` (:175-236), `_loads_kernels.py` (:238-264), `_captive_kernels.py`, `_wake_kernels.py`, `lift.py`
- Test: `tests/sim/test_panel_engines.py`

**Interfaces:**
- Consumes: `Layout.ring_arm_sign`, `Layout.flap_whole`, the panel rows of `hinge_point`, `hinge_axis`, `ring_flap`.
- Produces: a device array `ring_arm_sign` (fp32, R) made from the layout field; the geometry kernel computes `length = ring_arm_sign[r] * wp.length(arm)`.

- [ ] **Step 1: Find the tolerance.** Read `tests/sim/test_engine.py` and `tests/sim/test_engine_seam.py`; take the engine-pair tolerances from there (design E-1). Write them in the task report with file:line. Do not choose a new number.
- [ ] **Step 2: Write the failing tests** (`@pytest.mark.gpu`):
  - `test_the_device_geometry_has_the_signed_arm`: the device `flap_arm_m` of the panel craft agrees with the reference `Geometry.flap_arm_m` by the rule that `tests/solver/device/test_geometry.py` uses for its field `flap_arm_m` (read the rule there; do not choose a new tolerance), and it is negative on the rings ahead of the pivot.
  - `test_the_device_arm_of_a_craft_with_no_panel_keeps_its_bits`: the device `flap_arm_m` of `tests/lattice_hinge.flap_wing(4)`'s craft is bit-equal to a copy stored before the kernel change (write the copy as a `.npy` under `tests/data/` in the first commit of the task, before the kernel edit).
  - `test_reference_against_warp_captive` (parametrized over both panels at 0, +10, -20 deg, and the differential case +10 / -10): forces, moments and the two panel moments agree within the tolerance of Step 1.
  - `test_reference_against_warp_march`: the march of Task 3 (panel step at step 20, 200 steps): the outputs agree within the march tolerance of Step 1.
  - `test_reference_against_warp_with_a_flapped_tail`: `panel_craft(flapped_tail=True)`, panels +5 deg and the tail flap -5 deg, captive: agree within the tolerance.
- [ ] **Step 3: Run.** Expected: the first test FAILS (the device arm is not signed); the others fail or pass by chance.
- [ ] **Step 4: Implement** the device array and the one kernel line. Audit `_captive_kernels.py`, `_wake_kernels.py`, `_lift_kernels.py`, `_loads_kernels.py`, `lift.py` for each use of `ring_flap` and `flap_arm_m` as Task 3 Step 5 (one line each in the report).
- [ ] **Step 5: Run** the focused tests, then the guard set (it includes the Warp keys of the typed crafts). Expected: PASS; 0 existing keys changed (with +1.0 the fp32 product has the same bits).
- [ ] **Step 6: Commit.**

### Task 5: the drawn panel

**Files:**
- Modify: `src/hydrosandbox/export/scene.py` (:15-21, `FlapScene` near :115)
- Test: `tests/export/test_panel_scene.py`
- Check only: `studio/web` and `studio/server` uses of the flap scene (grep `hinge_a`)

**Interfaces:**
- Consumes: the panel marks, `LatticeMesh.pivot`.
- Produces: one `FlapScene` for each panel (PR8): `hinge_a`, `hinge_b` = the pivot ends; its rings or loft faces = all those of the panel strips; its signal = the panel angle.

- [ ] **Step 1: Write the failing tests:** `test_the_scene_has_one_turning_piece_for_each_panel` (2 pieces for the panel wing, names `panel_p`, `panel_s`, hinge ends equal to `pivot` to 1e-12); `test_the_piece_holds_the_whole_chord` (the piece of `panel_p` holds the leading-edge and the trailing-edge vertices of its span range; the fixed part of the foil holds none of them); `test_a_flap_scene_is_unchanged` (the scene document of `saved_minipoc` is equal to the one made before the change; store the digest in the test).
- [ ] **Step 2: Run.** Expected: FAIL.
- [ ] **Step 3: Implement.** Grep the page (`studio/web/src`) for flap-scene logic; if a rule there holds only for a trailing-edge flap, report it and do not change the page.
- [ ] **Step 4: Run** the focused test, `pixi run test-studio` (the server tests only; not the page tiers), the guard set.
- [ ] **Step 5: Commit.**

### Task 6: the SiFly craft file

**Files:**
- Create: `vessels/sifly/__init__.py`, `vessels/sifly/sifly.py`, `vessels/sifly/assets/e837.dat`, `vessels/sifly/assets/SOURCES.md`
- Create: `tests/vessels/data/bseries_lewandowski2004_appB.csv`, `tests/vessels/test_sifly_file.py`
- Modify: `vessels/projects.py` (`CRAFTS`), `tests/vessels/test_projects.py` (if it lists the crafts)
- Written by a command: `vessels/sifly/project/craft.json`, `solve.json` (`pixi run python -m vessels.projects sifly`)

**Interfaces:**
- Consumes: `hs.MovingPanel`, `Foil.panels`.
- Produces: `craft(p)` with the parameter `elevator_way_a` (0 or 1, default 0) and `solve(p)` with the parameter `full_band` (0 or 1, default 0), exact values of design 5.4 to 5.9:
  - T1: `hs.Solve(dt_s=0.005, reference_speed_ms=6.0, speed_range_ms=(4.0, 11.2), tables="kept")`
  - T2: `hs.Solve(dt_s=0.0025, reference_speed_ms=8.0, speed_range_ms=(4.2, 15.0), tables="kept").with_part("main_foil", chordwise=6)`
  - `KT = (0.5463838888915197, -0.19396867941548812, -0.20235918896531194, 0.06008552672668481)`, `KQ = (0.11120640064936, -0.042383015753353605, -0.02640542023999999, 0.005269126194612795)`, `j_range=(0.0, 1.50)`, `wake_fraction=0.0`.

- [ ] **Step 1: Make the station record from S2's own code.** In `~/claude-scratch/2026-12-16/sifly/s2/`, write `P/cad/cleanup.py`, `P/cad/scan.py` (and what they import) and `assets/sifly/planform.json` with `git -C /home/denis/chGit/fcs-sandbox2 show e19fdcbf:<path>`. Run `clean_main_stations()` and `clean_mast_stations(root_z=0.7690561566472787)` with `pixi run python -I` (design section 4). Compare the output with `~/claude-scratch/2026-12-16/designs/sifly-sketch/stations.py` (equal to 1e-10, or stop and report). Compute the SHA-256 of the station tuple rounded to 1e-10 (state the exact text form that is hashed in `SOURCES.md` and use the same function in the test).
- [ ] **Step 2: Copy `e837.dat`** from `.pixi/envs/tables/lib/python3.14/site-packages/aerosandbox/geometry/airfoil/airfoil_database/e837.dat`; check SHA-256 `2d49e245c5a844a003d06b2ad42bfe6ceb3e1483793b2d0c74b4ec4c19ad75e9`. `SOURCES.md` (ASD-STE100): the S2 commit, the clean-up command, the station digest, the path, package, version (aerosandbox 4.2.10) and digest of `e837.dat`, the licence of aerosandbox as its package metadata gives it (design B12), "the UIUC origin is not confirmed", and the note on t/c 0.161 against the scan 0.159.
- [ ] **Step 3: Transcribe the B-series table** (design 9.2, B2) from the page image of `lewandowski2004` Appendix B p. 136 (marine-alexandria `get_page` or `get_image`; not the OCR text: six exponent cells are damaged there). CSV columns `kind,C,s,t,u,v`; 39 rows `kt`, 47 rows `kq`.
- [ ] **Step 4: Write the failing tests** in `tests/vessels/test_sifly_file.py`:
  - `test_the_craft_file_loads_from_another_folder` (as the MiniPOC test).
  - `test_all_gates_pass` (T-1, parametrized `full_band` 0 and 1, way C): `hs.mesh(craft, solve)` raises nothing and each gate row passes; no `JunctionWarning` (the suite turns it into an error).
  - `test_the_station_digest` (T-2): the digest of the literals `MAIN_STATIONS`, `MAST_TOP`, `MAST_FOOT` rounded to 1e-10 equals the line of `SOURCES.md`.
  - `test_the_mass` (T-3): total 37.0 kg; CG `(0.0095946, 0, 0.0775757)` to 1e-6 m (the design gives 7 digits); the inertia about the total CG equals the parallel-axis sum of `Body(30 kg, cg (-0.1515, 0, 0.13), diag(2.461, 7.331, 6.164))` and the 7 kg point at `(0.7, 0, -0.1471)`, computed in the test, to relative 1e-9; and equals `[[2.89680, 0, 1.33918], [0, 11.88196, 0], [1.33918, 0, 10.27916]]` to 1e-5.
  - `test_the_open_water_record` (T-4): the cubic `KT`, `KQ` of the craft file equal the sum over the CSV rows at P/D 1.4, AE/A0 0.50, Z 3, for J in `linspace(0, 1.5, 31)`, to 1e-12; `abs(KT(1.5074)) < 1e-4`; the CSV has 39 and 47 rows.
  - `test_the_names` (T-5): the part, panel, actuator, sensor and control names of Global Constraints; `craft.thing("elevator_p", hs.MovingPanel).sections == (0, 1)`, `elevator_s` `(5, 6)`; limits ±20 deg; `servo_p`, `servo_s` tau 0.02, `esc` tau 0.1; shaft limits (0, 90).
  - `test_the_elevator_sections`: the 7 rows of design 5.4.3 (y, chord) and LE x `-0.7508 + c/4`, z 0.8840.
  - `test_way_a` (T-8): `params={"elevator_way_a": 1}` gives parts `elevator_centre`, `elevator_panel_p`, `elevator_panel_s`, joints `elevator_p`, `elevator_s`, the same three control names; `hs.mesh` under `pytest.warns(JunctionWarning)` gives exactly 4 warnings.
  - `test_each_assumed_value_is_flagged` (G5): for each constant of this list, the line of `sifly.py` that defines it, or the comment line above it, holds `# assumed: P/` with a file and a line: the E837 section, the mast foot depth, the elevator travel, the servo tau, P/D, AE/A0, the B-series record, the shaft limits, the ESC tau, the platform mass, the ballast, the VN300 mount, the A121 mounts. For each of these it holds `# no origin`: the pod stations, the wake fraction, the platform inertia. The test names the constants as the craft file names them (the implementer fixes the names in Step 6 and the test in the same commit). The shaft ramp and the motor power are not in the craft file (not modelled).
  - `test_the_saved_project_is_the_craft_file` (as the test of the other crafts in `tests/vessels/test_projects.py`).
- [ ] **Step 5: Run.** Expected: FAIL (no craft file).
- [ ] **Step 6: Write `sifly.py`** by the layout of design 5.10 and the tables 5.4 to 5.8. Copy the station literals at full precision from `stations.py` of the sketch. Nothing runs at import (C1). No sensors settings here (they are in the run file); the sensor parts are here. The mast pierces the water surface at the trim: give it the same solve treatment as the surface-piercing struts of `vessels/minipoc/minipoc.py` and `vessels/kitefoil/kitefoil.py` (design B5; read both and write in the report what they set). No `hs.Reference` (PR5). The docstring states: foilborne only, no hull force below height 0 (PR9), the origin, the S2 commit. Check S2 for design B3 (`POD_PITCH` unused by the pod part) and write the result in the report.
- [ ] **Step 7: Run** `pixi run hs check vessels/sifly/sifly.py --no-kept` and `pixi run hs describe vessels/sifly/sifly.py`; then `pixi run python -m vessels.projects sifly`; then the focused test, `tests/vessels/test_projects.py`, the guard set, lint, typecheck. Expected: PASS.
- [ ] **Step 8: Commit.**

### Task 7: the tables and the run file

**Files:**
- Create: `vessels/sifly/plant.py`
- Modify: `tests/plant/test_run.py`, `pyproject.toml` (the text of the mark `plant_run`: both run files)
- Store (not in the repository): `~/claude-scratch/2026-12-16/sifly/store`

**Interfaces:**
- Consumes: the craft file; `hs.plant.Run`, `hs.plant.StateEntry`, `hs.plant.ControlEntry`, `hs.plant.TRUTH_NAMES`; the helper `a121(name)` and `echo_width_m()` of `vessels/minipoc/plant.py:53` (copied: a run file imports no other run file).
- Produces: `run` with 16 states (PR1): the 13 `TRUTH_NAMES`, then `"elevator_p.angle"`, `"elevator_s.angle"`, `"shaft.speed"`; controls in the order `elevator_p_cmd`, `elevator_s_cmd`, `shaft_cmd`; all scales 1.0; `controller_period_s=0.05`. A comment at the tuple points to the controller plan for x16 to x18.

- [ ] **Step 1: Make the tables.** `HS_STORE=~/claude-scratch/2026-12-16/sifly/store`; get the jobs with `hs.tables_needed(craft, solve, store=hs.Store(folder))` and `hydrosandbox.solver.table_jobs.write_jobs`, for `full_band` 0 and then 1; run `pixi run -e tables make-tables <jobs file>` for each, one at a time (GPU rule). Report the sections, the Reynolds ranges, the wall time and the store size.
- [ ] **Step 2: Write the failing tests** in `tests/plant/test_run.py`:
  - `test_the_sifly_run_file_refuses_with_no_store` (as the MiniPOC test at :179).
  - `test_the_sifly_run_file_loads_in_contract_order` (`plant_run`, skip with no `HS_STORE`; T-7 by PR1): `[e.source for e in run.states] == [*TRUTH_NAMES, "elevator_p.angle", "elevator_s.angle", "shaft.speed"]`; `[e.control for e in run.controls] == ["elevator_p_cmd", "elevator_s_cmd", "shaft_cmd"]`; each scale 1.0; `run.controller_period_s == 0.05`; `round(0.05 / sim.solve.dt_s) == 10`; the A121 models have `start_m == 0.10`.
  - In `test_the_sifly_trim`: the MEASURED ranges of `a121_left` and `a121_right` over the 100 steps agree with 0.20 m (the radars are at x = 0, z = 0, so the range is the height at roll 0, for each pitch) by the tolerance that the MiniPOC test uses for its expected range (read it below `tests/plant/test_run.py:213`).
  - `test_the_sifly_trim` (`plant_run`; R-1): the trim has speed 6.0 and height 0.20; `elevator_s` command equals `elevator_p` command; the hydrodynamic `F_body[0]` without thrust is negative; the panel command is inside the travel ±20 deg and the shaft command inside 0 to 90 rev/s (limits of the craft, not a pass band of the model); 100 steps of `sim.advance` from the trim each have `out.stepped`, and the sensor names of the samples are `{"a121_left", "a121_right", "vn300"}` (the form of the MiniPOC test at `tests/plant/test_run.py:189`). No band on pitch or height: no source gives one.
- [ ] **Step 3: Write `plant.py`** by design 5.11 with PR1 and PR4. The trim: `sim.trim_problem(motion=hs.STRAIGHT, ties={s.command: p.command}).solve({hs.flight.speed: 6.0, hs.flight.height: 0.20})`.
- [ ] **Step 4: Run** `HS_STORE=... pixi run pytest -q -m plant_run tests/plant/test_run.py` and the tests without the mark. Expected: PASS. If the trim does not converge: stop, write the residuals and the last iterate in the report (do not change the craft to make it pass).
- [ ] **Step 5: Commit.**

### Task 8: the measurements, the record, the baseline craft, the whole tier

**Files:**
- Create: `scripts/sifly_report.py` (writes the tables of the record from the store), `docs/validation/sifly.md`
- Create: `tests/vessels/test_sifly_engines.py` (E-1 on SiFly; `gpu` and `plant_run` marks)
- Modify: `tests/baseline/crafts.py` (`file_sifly`), `tests/baseline/typed_crafts.json` and `rulings.md` (by `update.py`), `docs/superpowers/specs/2026-12-16-sifly-craft-design.md` (a block "Built": results, the rulings PR1 to PR10 and those of the run, open points), `README.md` (the craft list, if it has one), `ros/README.md` (the SiFly run file as a `run:=` value)

**Interfaces:**
- Consumes: everything above; the store of Task 7; `ros/src/hs_plant/launch/loop.launch.py` (argument `run`).

- [ ] **Step 1: E-1 on SiFly.** `test_reference_against_warp_sifly` (parametrized: both panels at 0, +10, -20 deg; captive at the trim pose): within the tolerance found in Task 4 Step 1.
- [ ] **Step 2: `scripts/sifly_report.py`**, one function for each report (each prints a markdown table; `--only <name>`):
  - `trim` (R-2): pitch, panel angle with its sign, shaft speed, thrust, against the S2 values 1.1297 deg, -3.0347 deg, 36.432 rev/s, with the text "comparison only; S2 is another solver". Confirm the S2 water density first (design B4) with `git show`.
  - `ways` (R-3, design 8.7): way C and way A, both panels at 0, ±5, ±10, ±20 deg, captive at the way C trim pitch and shaft speed, U 6 m/s, height 0.20 m, roll 0: elevator lift, pitch moment about the CG, induced drag, the moment of each panel about its pivot, the load of the wide strip on each side of each 1.9 mm sliver; absolute and relative differences C minus A. Also the differential row +10 / -10 with the roll and yaw moments (design O12). Report only.
  - `sliver` (B14): `wake_core` in metres against 1.9 mm; the strip loads of each sliver and its two neighbours at 0 deg.
  - `step_time` (R-4): the median flight step time of T1 and of T2 on the Warp engine with `scripts` practice of `docs/validation/plant_node.md` (the same measure as its "step in flight"), and the ratio `steps per period x step time / 50 ms`.
  - `mast` (R-6): the mast side force at the trim and at 5 deg sideslip.
- [ ] **Step 3: R-5, the lockstep run.** `pixi run -e ros` launch of `loop.launch.py` with `run:=vessels/sifly/plant.py`, `mode:=lockstep`, the stand-in and the trim controller, 10 s of simulated time (the practice of `ros/scripts/loop_gate.py`; add a `--run` argument there if it has none). Report: max abs panel rate against 462 deg/s, max `2 pi n Q` against 5 kW, max shaft acceleration against 100 rev/s2, the fallback count (state next to it: the stale limit is still 50 ms, one period, because `stale_periods` comes with the controller plan, PR1), and the height and pitch at 10 s (the trim controller has no feedback: a departure is a fact to report, not a fault).
- [ ] **Step 4: The baseline craft** `file_sifly` (PR10) in `tests/baseline/crafts.py`: `_loaded("vessels/sifly/sifly.py")`, in `crafts()`, with no tables and no store (as `file_minipoc_gomboc`); add a `MOVED` case with both panels turned and, if the trims of the baseline run with no tables, no trim case. Add its keys with `update.py` and a section in `rulings.md`. Report the added time of `tests/baseline/test_typed_crafts.py`.
- [ ] **Step 5: The record** `docs/validation/sifly.md` (ASD-STE100): what was built, each report table of Steps 2 and 3 with the commit and the command, the stated limits L1 to L14 of the design in one table, each value with the status "assumed" or "no origin" (design section 10), and "what has no source". No S2 validation number other than the three trim values marked "comparison only".
- [ ] **Step 6: The design block "Built".** The results, each ruling (PR1 to PR10 and those made in the run), what moved on purpose (the new baseline keys), and the open points O1 to O12 with their state.
- [ ] **Step 7: The whole tier, one time, on the final tree:** `pixi run lint`; `pixi run typecheck`; `pixi run typecheck-ros`; `pixi run test-all`; `HS_STORE=... pixi run pytest -q -m plant_run tests/plant tests/vessels`; `pixi run test-ros`; `pixi run test-studio`; `pixi run test-reference` (by hand tier, before a merge). Write the counts in the record and in the block "Built". Expected: 0 failed.
- [ ] **Step 8: Commit.** Delete `~/claude-scratch/2026-12-16/sifly/s2/` and each build folder; keep the store and the reports.
