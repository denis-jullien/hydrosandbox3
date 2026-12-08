# Free Surface (Stage 5) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Put the calm-water free surface in both engines: the pose against calm water, the
negative image of all vorticity, the cut of every part at the waterline, the clipped buoyancy, the
strut spray and wave drag, and the steady `morch1992` wave part from one universal table. The
default `free_surface` becomes `"wave"` in the last task.

**Architecture:** A pose (the NED z of the body origin and the down vector in body axes) goes
into each flow step. The image enters as mirrored target points through the present velocity
kernels: `v_img(x) = -M v(x~)`. The cut clips the ring corners above the plane in the geometry
phase; dry rings get an identity row. The wave part reads five functions of `(a, b, z')` from a
table built one time in fp64. In the steady solve it is in the matrix. In the march it is on the
right side with the circulation of the step before, and the loads use the present circulation.

**Tech Stack:** Python 3, NumPy (reference, fp64), NVIDIA Warp (fp32, one CUDA graph), pytest,
pixi. No scipy.

**Spec:** `docs/superpowers/specs/2026-12-08-free-surface-design.md` (approved by Denis
2026-12-08, `main` eec4ed4). Read sections 5 to 9 before any task. Section numbers (5.3, W2, D3)
below are of the spec. Recon reports (outside the repo, read only):
`~/claude-scratch/2026-12-08/stage5-recon/` A (corpus), B (code seams, with file:line), C
(earlier code), D (builder check).

## Global Constraints

- Body-FSD axes: +x forward, +y starboard, +z down. `F_body[0] < 0` for forward motion.
  `flight.height` is positive up (the body origin above calm water). The body origin is at NED
  z0 = -height.
- Pose geometry (5.1): `n = R^T e_z` (the down unit vector in body axes), depth
  `d(x) = z0 + n . x` (positive in the water), mirror `x~ = x - 2 d(x) n`, reflection
  `M = I - 2 n n^T`. Image velocity `v_img(x) = -M v(x~)`. Matrix entry of the image:
  `-(M n_i) . v_j(x~_i)`.
- `hs.Solve.free_surface`: `"none"`, `"image"`, `"wave"`. Default `"none"` until Task 13, then
  `"wave"` (D1). In Tasks 1 to 9 a solve with `"wave"` is refused at build with the text
  `free_surface="wave" is not built yet (stage 5 plan task 10)`. Task 10 removes that refusal for
  the reference engine and Task 11 for Warp.
- With `free_surface="none"` no result changes: no baseline key changes in Tasks 1 to 12. Each
  task runs `pixi run pytest -q tests/baseline -m "not cad_slow and not reference_slow"` as its guard:
  `test_typed_crafts.py` computes the keys again; `test_frozen_keys.py` only compares the file.
- Until Task 4, a Warp build with `free_surface` not `"none"` is refused with the text
  `free_surface="<value>" on the warp engine is not built yet (stage 5 plan task 4)`; Tasks 1 to 3
  test on the reference engine.
- The table key is a hash of the source of `solver/wave_kernel.py`. After Task 9, a commit that
  changes that file (a comment too) builds the coarse table again and commits it in the same
  commit, and says in the ledger that the full table must be built again.
- The image is exact Biot-Savart on the mirror, never a quadrature (5.2).
- Cut (5.3, AMENDED 2026-12-08 by Denis, option b): struts that the plane crosses get the
  wetted-span layout (same strip count, node lines laid out between the root node line and the
  plane along each chordwise station; top node line on the plane). Foils that the plane crosses get
  the `young2003` zero form (a ring with a corner above the plane is dry) and the ventilation health
  line. A whole part with no corner at depth > 0 is dry. A dry ring: identity row, zero column,
  zero right side. No thickness or area cut-off anywhere. The clip (split) form is not used.
- Wave part (5.5): sources are the spanwise bound segments of the lifting parts that are not
  struts, except the trailing-edge segment, each with its net circulation (`G_k - G_(k-1)`, with
  `G_(-1) = 0` at the leading edge). Receivers: collocation points and segment middles of the
  same parts. Struts: image only. Free-wake nodes: no wave part. Junction patch triangles: no
  wave part.
- `morch1992` frame of the wave part: `x_M` = the unit vector of the horizontal onset (the
  horizontal part of `-nu[:3]`, made horizontal with `n`), `z_M = -n` (up), `y_M = z_M x x_M`.
  `k0 = g / U^2`, U the horizontal speed of the body origin through the water. `a = k0 dx_M`,
  `b = k0 |dy_M|`, `z' = k0 (d_receiver + d_source)`. `g = 9.80665 m/s^2`.
- Depth floor 1 mm (`morch1992` §2.5): a wave source or receiver shallower than 1 mm uses 1 mm,
  is counted, and the count is a health line. Out of the table range: clamp, count, health line.
  No refusal in a step (anti-goal of section 2).
- Strut drag (5.6): spray `C_Ds = 0.24` on `t^2`; wave `C_Dw = 2.0 - Fn_c` on `t^2` for
  `0.5 < Fn_c < 2.0`, 0 at and above 2.0, a health line below 0.5 (and 0 there).
- Wake node rule (5.7, no source): a free node above the plane at the end of a step is set to
  depth 0 and counted; the count is a health line.
- Bands (D2): I1 1e-12 (reference); I2 0.1 % at h/c 20; I3 no step larger than 3 times the change
  between two heights 1 mm apart; I4 `RUN_BAND` 1e-4 (`dev/compare.py`); W1 1e-5 for the two
  spellings; W2 1e-3 relative of the wave part; W4 today's settled difference plus 1e-3 in lift;
  W5 1 % on C_Zr; M1 3 % for h/c of 1 and more; S1 4 ms.
- S1 stop rule: if the MiniPOC `"image"` step is above 4 ms at the end of Task 4, the build stops
  and reports to Denis. Nothing is tuned to pass.
- Do not invent physics. Every equation traces to the corpus key the spec gives. A choice with no
  source says "no source" in its docstring, with the cost if wrong.
- Data rule: no number, geometry, digitised point or citation from `~/chGit/fcs-sandbox2`; its
  method only, marked "claimed". Validation data is digitised again from the corpus
  (marine-alexandria `get_image`, `read_section`).
- Read-only: `references/`, `~/chGit/poc_sim`, `~/chGit/fcs-sandbox2`, the Gomboc `.bic` files,
  `~/myGit/hydrosandbox2` (port code from it; do not change it).
- Refactors delete the old surface; no shims. No scipy anywhere.
- Commands: `pixi run python`, `pixi run pytest`; never bare `python`. zsh: quote globs, use
  `command grep`.
- Tests: focused tests per task; the whole tiers (`pixi run test-all`, `pixi run test-reference`)
  one time at the end on the final tree. No new test above about 10 s. The table builds are
  scripts, not tests.
- Heavy jobs (table build, validation runs): `systemd-run --user --scope -q -p MemoryMax=16G -p
  MemorySwapMax=0`, one at a time. GPU: read `memory.free` from `nvidia-smi`, leave 1 GB, set
  `XLA_PYTHON_CLIENT_PREALLOCATE=false` if JAX is imported. Large outputs go in
  `~/claude-scratch/<date>/`, not `/tmp`.
- Commits: one line, short subject plus facts and numbers, no co-author, no attribution lines.
  Stage by path, never `-a`/`-A`. No stash, amend, push or rebase. Never commit `.trail/` or
  `.superpowers/`. Nothing merges to `main` without Denis.
- Docs and comments: at least 80 % ASD-STE100.

## Plan rulings (calls this plan makes where the spec leaves the builder a choice)

- P1. S1 is measured at the end of Task 4, the first task with the image in the Warp graph and
  before the cut and the wave part (spec: "measured in the first task, before the cut and the
  wave part are built"; Tasks 1 to 3 are the reference oracle, which has no gate, and the pose
  in the trim, the state and `sim.advance`, which the S1 harness `scripts/measure_step.py` uses). With no cut
  yet, the MiniPOC runs with every lifting part below the plane (the top of each strut 0.05 m
  deep): the pair counts, so the cost, are those of a real ride height; a dry strut top with an
  image and no cut gives a near-singular matrix (recon B finding 3). Task 11 measures S1 again at
  a real ride height with `"wave"`.
- P2. Names: `hydrosandbox.solver.surface` (shared pose geometry), `solver/reference/image.py`,
  `solver/reference/cut.py`, `solver/reference/waves.py`, `solver/wave_kernel.py` (direct fp64
  kernel), `solver/wave_table.py` (grid, build, file, read), `solver/device/surface.py` and
  `_surface_kernels.py`, `scripts/make_wave_table.py`, `scripts/validate_free_surface.py`,
  records `docs/validation/free_surface.md` and `.json`.
- P3. The table file: `~/.cache/hydrosandbox/wave/wave-<key>.npz` (`$XDG_CACHE_HOME` when set),
  key = the sha256 of the source text of `wave_kernel.py` and the grid record. `hs.Solve` gets
  `wave_table: str | None = None`: a path to a table file, None for the default full table.
  A coarse test table (same range, few nodes, under 5 MB) is committed at
  `tests/data/wave_table_coarse.npz`; an autouse fixture in `tests/conftest.py` sets the module
  default `wave_table.DEFAULT_FILE` to it, so no test needs the full table. The baseline tools
  (`tests/baseline/record.py`, `update.py`) set the same default through one helper
  (`tests/wave_fixture.py: use_coarse_table()`), which the fixture also calls, so the recorded
  keys and the recomputed keys use one table. The table key is in the solve identity, so a result
  of one table never stands for a result of another.
- P4. `wave_min_speed_ms: float | None = None` on `hs.Solve`: None means the build computes the
  lowest speed at which the largest `|dx_M|` and `|dy_M|` between a source and a receiver of the
  craft at rest stay inside the table range; a number overrides it. Below that speed, k0 uses it
  and a health line says so.
- P5. Captive and Prescribed get a keyword `pose: Mapping[Quantity, float] | None` with the keys
  `flight.height`, `flight.pitch`, `flight.roll` (numbers, not laws). For Prescribed it is the
  start pose. With `free_surface="none"` a given pose has no effect and gives the health line
  `"height and attitude have no effect with free_surface='none'"` (the trim already does this for
  a height pin). The motion keys stay the six body velocities; a pose quantity in `motion` is
  refused with a text that names `pose=`.
- P6. D3 test: with `free_surface` not `"none"`, `|w_e| > 1e-9 * U` refuses the captive case at
  `Simulator.captive`, where `w_e` is the NED z component of `R(roll, pitch) nu[:3]` and
  `U = |nu[:3]|`. The text gives `w_e`, and for no roll and no sway the level values
  `surge = U cos(pitch)`, `heave = U sin(pitch)`. Internal steady solves (trim, `linearize`) are
  not refused: a Jacobian needs small steps off the level path (a stated limit).
- P7. A Prescribed march with `"wave"` seeds `FlowState.gamma` with the circulation of the steady
  solve at the start pose (the wave part of step 1 reads it, 5.5). The wake still starts from rest.
  With `"none"` and `"image"` the start is as today. A march from a trim has the trim circulation.
- P8. The Warp preconditioner (`dev/solve.py` `group_inverse`) is made on the host from the
  matrix with the image at the pose of the first step of a state, and kept. S2 measures its miss.
  If the residual band fails, the first lever is more iterations; the count is a measured ruling.

## Review Focus

1. The plane 1e-9 m from a ring edge (a clipped ring of almost zero width): the forces are finite
   and continuous with the height, no NaN, no fault. Tests in Task 2 (reference) and Task 5
   (Warp).
2. A whole lifting part above the plane (a foil out of the water at the start of a take-off or
   in a broach): all its rings dry, circulation 0, the foil-cuts-the-surface health line, no
   singular matrix, the march goes on. Tests in Task 2 and Task 5.
3. Roll of 30 deg and pitch of 10 deg (`n` far from `e_z`): the image identity I1 holds and a
   vertical strut gets the tilted mirror. Test in Task 1.
4. Horizontal speed at or near 0 (a start from rest, a reverse, a hover in a gust): no 0/0 in
   `x_M`; k0 uses `wave_min_speed_ms`; a health line; no fault. Test in Task 10.
5. A wave source or receiver at the surface (depth below 1 mm): the floor and the count; no NaN
   from the table at `z' -> 0`. Test in Task 10.

---

### Task 1: Pose and the reference image

**Files:**
- Create: `src/hydrosandbox/solver/surface.py`, `src/hydrosandbox/solver/reference/image.py`
- Modify: `src/hydrosandbox/mesh/solve.py` (fields), `solver/reference/step.py` (`StepInput`,
  `step`, `FlowSettings`), `solver/reference/kernels.py` (`solve_steady`, `steady_matrix`),
  `solver/reference/loads.py` (`_induced`, `_from_patch`), `solver/reference/free_wake.py`
  (`node_velocity`, `wake_free`), `sim/engines.py` (`ReferenceEngine` seam), `sim/simulator.py`
  (`captive_solve`)
- Test: `tests/solver/test_surface.py`, `tests/solver/reference/test_image.py`

**Interfaces:**
- Produces (`solver/surface.py`):
  - `class Pose(NamedTuple)`: `z0_m: float` (NED z of the body origin), `down: NDArray` (3,) unit.
  - `pose_of(height_m: float, roll_rad: float, pitch_rad: float) -> Pose`
  - `pose_from(position_ned: ArrayLike, attitude_q: ArrayLike) -> Pose`
  - `depth(pose: Pose, points: ArrayLike) -> NDArray` (P,)
  - `mirror(pose: Pose, points: ArrayLike) -> NDArray` (P, 3)
  - `reflect(pose: Pose, vectors: ArrayLike) -> NDArray` (P, 3), `M v`
  - `FREE_SURFACES = ("none", "image", "wave")`
- Produces (`hs.Solve`): `free_surface: Literal["none", "image", "wave"] = "none"`,
  `wave_table: str | None = None`, `wave_min_speed_ms: float | None = None` (P3, P4; checked:
  a path string, a number above 0).
- Produces (`reference/image.py`): `imaged(pose: Pose, points: NDArray, velocity: Callable[[NDArray],
  NDArray]) -> NDArray`: `velocity(points) - reflect(pose, velocity(mirror(pose, points)))`;
  `image_matrix(pose, collocation, normals, corners) -> NDArray` (R, R): `-assemble(mirror(c),
  reflect(n), corners)`.
- Produces: `StepInput.pose: Pose | None = None`; `FlowSettings.free_surface`; the engine seam
  `ReferenceEngine.captive(nu, angles, *, pose=None)`, `prescribed(nu, angles, gust, shift, *,
  poses: Sequence[Pose] | None = None)`, `start(state, nu, angles, *, pose=None)`,
  `step(state, nu, angles, *, pose=None)`; `captive_solve(..., pose: Pose | None = None)`.
  With `free_surface` not `"none"` a None pose is a `ValueError` (internal fault, not user text).

- [ ] **Step 1: Write the failing tests**

```python
def test_mirror_and_depth_of_a_tilted_pose():
    pose = pose_of(height_m=0.4, roll_rad=math.radians(30), pitch_rad=math.radians(10))
    p = np.array([[0.1, -0.2, 0.7]])
    assert np.allclose(depth(pose, mirror(pose, p)), -depth(pose, p), atol=1e-15)
    assert np.allclose(mirror(pose, mirror(pose, p)), p, atol=1e-15)

@pytest.mark.parametrize("element", ["horizontal_segment", "vertical_segment", "ring",
                                     "patch_triangle", "wake_ring"])
@pytest.mark.parametrize("attitude_deg", [(0, 0), (30, 10)])
def test_i1_horizontal_velocity_is_zero_on_the_plane(element, attitude_deg):
    # young2003 eq. 19: phi = 0 on the plane, so the velocity there is along n.
    v = imaged(pose, points_on_plane, velocity_of(element))
    tangential = v - (v @ pose.down)[:, None] * pose.down
    assert np.max(np.abs(tangential)) < 1e-12

def test_vertical_segment_image_turns_over_horizontal_keeps_direction():
    # 5.2: same corner order, same circulation; checked against the closed-form two-line sum.

def test_i2_deep_wing_tends_to_unbounded():
    # Rectangular AR 6 wing, captive, h/c = 20: lift within 0.1 % of free_surface="none".

def test_none_gives_the_same_bits_with_and_without_a_pose():
    # captive_solve and 5 march steps of the MiniPOC, free_surface="none": arrays equal (==).

def test_wake_node_above_the_plane_is_put_on_it_and_counted():
    # 5.7: a free node forced above the plane ends at depth 0; health line has the count.

def test_solve_identity_of_none_is_unchanged():
    # The three new fields stay out of the document and the id when they have their "off"
    # values (free_surface="none", wave_table=None, wave_min_speed_ms=None), as tables=None
    # does: the id of the MiniPOC solve equals its id at eec4ed4 (a literal in the test).

def test_image_on_warp_is_refused_until_task_4():

def test_wave_is_refused_until_built():
    with pytest.raises(InvalidDefinition, match="not built yet"):
        build(craft, mesh, Solve(..., free_surface="wave", engine="reference"))
```

- [ ] **Step 2: Run** `pixi run pytest -q tests/solver/test_surface.py tests/solver/reference/test_image.py` — Expected: FAIL (no module `solver.surface`).
- [ ] **Step 3: Implement** the pose module, the `Solve` fields, and the image in every reference sum that has a real source: the matrix (bound rings and patch triangles, `image_matrix` plus the patch the same way), the right side (wake rings), the loads at the segment middles (bound, wake, patch; the own-segment rule does not apply to an image; a middle on the plane meets its own image and the `segment_velocity` cut-off gives 0 there), the free-wake convection (bound, wake, patch), and `solve_steady`/`steady_matrix` with the straight wake. A mirrored point keeps the part of its real point for the core rules. The inverse key gets the pose. The wake-node rule of 5.7 in `wake_free`. With `"none"`, no new code runs.
- [ ] **Step 4: Run** the Step 2 command and `pixi run pytest -q tests/test_readme.py` (if it fails on the new fields, run `pixi run python scripts/interface_summary.py` and commit its output), then `pixi run pytest -q tests/solver/reference -m "not reference_slow"` and `pixi run pytest -q tests/baseline -m "not cad_slow and not reference_slow"` — Expected: PASS, 0 frozen keys changed.
- [ ] **Step 5: Commit** `git commit -m "free surface 1: pose and reference image in matrix, right side, loads, free wake, steady solve; I1 <max> on 5 elements, I2 <pct> % at h/c 20"`

### Task 2: The reference cut at the waterline (AMENDED: wetted-span layout of struts, spec 5.3)

**Files:**
- Create: `src/hydrosandbox/solver/reference/cut.py`
- Modify: `solver/reference/step.py` (geometry phase, matrix rows, right side, wake shed),
  `solver/reference/kernels.py` (steady solve), `solver/reference/drag.py` and the lift-factor
  strip arrays (wet fraction), `sim/simulator.py` (`captive_solve`)
- Test: `tests/solver/reference/test_cut.py`

**Interfaces:**
- Consumes: `Pose`, `depth` (Task 1).
- Produces (`reference/cut.py`):
  - `class Cut(NamedTuple)`: `dry: NDArray[bool]` (R,), `corners: NDArray` (R, 4, 3) clipped,
    `collocation: NDArray` (R, 3), `strip_wet: NDArray` (S,) wet fraction of each strip area,
    `foils_cut: tuple[str, ...]` (names of lifting parts that are not struts with a dry or
    clipped ring).
  - `cut(layout: Layout, geometry: Geometry, pose: Pose) -> Cut`
  - `FOIL_CUTS_SURFACE = "lifting foil {names} cuts the surface: ventilation is not modelled (stage 8)"`

- [ ] **Step 1: Write the failing tests**

```python
def test_dry_rings_have_zero_circulation():
    # MiniPOC captive at a ride height with the strut tops in the air, "image":
    assert np.all(result_gamma[cut.dry] == 0.0)

def test_i3_strut_force_is_continuous_across_a_ring_edge():
    # Heights h_e - 2 mm .. h_e + 2 mm in 0.25 mm steps, h_e = the height where the plane is on
    # a strut ring edge. Each step of the strut side force <= 3 * |F(h+1mm) - F(h)| away from h_e.

def test_i3_strut_loading_tends_to_zero_at_the_plane():
    # navalhydro1990: the spanwise load of the top wet strip goes to 0 as its wet width -> 0.

def test_plane_1e_9_from_a_ring_edge_is_finite():          # Review Focus 1
def test_whole_foil_above_the_plane_is_dry_and_goes_on():   # Review Focus 2: 5 march steps, health line, no fault

def test_strip_drag_uses_the_wet_fraction():
    # Section drag of a half-wet strip is 0.5 of the wet strip, within 1e-12.
```

- [ ] **Step 2: Run** `pixi run pytest -q tests/solver/reference/test_cut.py` — Expected: FAIL.
- [ ] **Step 3: Implement** the cut in the geometry phase, before the wake phase, so a clipped trailing-edge strip sheds from its clipped corners. `FlowState.moved` stays the uncut geometry, because the point velocities of the joints and flaps come from the difference of two geometries; a clipped collocation point takes the point velocity of the collocation point of its uncut ring (no source; the relative velocity of a joint, small). A dry ring gets an identity row, a zero column and a zero right side; a clipped ring moves each corner above the plane to the plane along the ring side that joins it to a wet corner (a spanwise side first), and its collocation point and segment middles follow; the trailing-edge ring of a dry strip sheds rings of circulation 0; the strip arrays of the section drag and of the lift factors use `strip_wet`. The cut applies to struts and foils; a foil with a dry or clipped ring gives `FOIL_CUTS_SURFACE`. Write the docstring with the sources of 5.3 and "split form: a numerical form of `kinnas1993` eq. 20, no new physics".
- [ ] **Step 4: Run** the Step 2 command, the Task 1 tests, `pixi run pytest -q tests/baseline -m "not cad_slow and not reference_slow"` — Expected: PASS.
- [ ] **Step 5: Commit** `git commit -m "free surface 2: reference cut at the waterline (split form, dry identity rows, wet strip fraction); I3 max step <x> of band"`

### Task 3: Height and attitude in captive cases, the trim and the free flight

**Files:**
- Modify: `src/hydrosandbox/case/cases.py` (`Captive(pose=...)`, `_POSE` text), `sim/simulator.py`
  (`captive`, D3), `sim/trim.py` (height pin with an effect; pose in the stage 1 solves and the
  settled march), `sim/advance.py` (`State._position` from the trim height; `pose_from` of the
  state before the step into `engine.start`)
- Test: `tests/case/test_cases.py` (`:31` changes), `tests/sim/test_trim.py` (`:407-413` change),
  `tests/sim/test_free_surface_cases.py`

**Interfaces:**
- Consumes: `pose_of`, `pose_from`, the reference engine seam (Task 1); Warp gets the same seam in Task 4.
- Produces: `Captive(motion, angles=None, *, pose: Mapping[Quantity, float] | None = None,
  declared_at=None)` with the field `pose: tuple[tuple[Quantity, float], ...]` in the order
  height, roll, pitch (P5); the D3 refusal (P6); the trim pins `flight.height` with the role
  pinned when `free_surface` is not `"none"`.

- [ ] **Step 1: Write the failing tests**

```python
def test_captive_with_vertical_earth_velocity_is_refused():
    # D3: free_surface="image", pose pitch 0.05 rad, motion surge 6 only:
    with pytest.raises(InvalidDefinition, match=r"heave = .*sin\(pitch\)"):
        sim.captive(Captive({flight.surge: 6.0}, pose={flight.height: 0.5, flight.pitch: 0.05}))

def test_level_captive_with_pitch_runs():
    # surge 6 cos 0.05, heave 6 sin 0.05, pose height 0.5, pitch 0.05: runs, no D3 line.

def test_captive_without_height_is_refused_with_the_field_name():
    with pytest.raises(InvalidDefinition, match="flight.height"):

def test_pose_with_none_has_no_effect_and_says_so():
    # free_surface="none": same loads as no pose (==), the P5 health line.

def test_pose_key_in_motion_names_pose_keyword():

def test_trim_height_has_an_effect():
    # MiniPOC trim at 6 m/s, "image": heights 0.45 and 0.55 m give different pitch; role pinned.

def test_trim_without_height_is_refused():

def test_state_starts_at_the_trim_height():
    assert state[flight.height] == pytest.approx(0.5, abs=1e-12)
```

- [ ] **Step 2: Run** `pixi run pytest -q tests/sim/test_free_surface_cases.py tests/case/test_cases.py tests/sim/test_trim.py` — Expected: FAIL.
- [ ] **Step 3: Implement.** The tests use the reference engine and a small test craft (`tests/trim_craft.py` or a lone wing), each under about 10 s. The trim stage 1 solves are level (`sim/trim.py:755-759`) and get the pose of the trim unknowns. The flow step of `advance` uses the pose of the state before the update (5.1).
- [ ] **Step 4: Run** the Step 2 command, `pixi run pytest -q tests/sim -m "not reference_slow"`, `pixi run pytest -q tests/baseline -m "not cad_slow and not reference_slow"` — Expected: PASS.
- [ ] **Step 5: Commit** `git commit -m "free surface 5: captive pose and D3 refusal, trim height pin with effect, free flight starts at the trim height"`

### Task 4: Warp pose and image, and the S1 gate

**Files:**
- Create: `src/hydrosandbox/solver/device/surface.py`, `solver/device/_surface_kernels.py`
- Modify: `solver/device/geometry.py` (`StepInputs.values` + 4 floats, `write_inputs`),
  `solver/device/step.py` (`_launch`), `velocity.py`, `junction.py`, `wake.py`, `loads.py`,
  `free.py`, `captive.py`, `sim/engines.py` (`WarpEngine` seam, same signatures as Task 1),
  `scripts/measure_step.py` (`--free-surface`, `--height-m`)
- Test: `tests/solver/device/test_image_twin.py`

**Interfaces:**
- Consumes: `Pose` and the seam of Task 1.
- Produces: the pinned input values `z0_m, down[3]` after the gust values; one kernel
  `mirror_points` after `launch_geometry` that writes the mirrored collocation points, middles
  and active wake nodes into arrays sized at build; each velocity launch of Task 1's sums runs a
  second time on the mirrored points with `-M` and adds into the same output. No allocation in the
  graph.

- [ ] **Step 1: Write the failing tests**

```python
@pytest.mark.parametrize("case", ["captive", "march_20_steps"])
def test_i4_image_twin(case):
    # MiniPOC at 6 m/s, all parts below the plane (strut tops 0.05 m deep), roll 5 deg:
    # Warp against reference within RUN_BAND (dev/compare.py), as the present twin tests.

def test_i1_on_warp():
    # Horizontal velocity on the plane of real + image, fp32: below 1e-5 of the real velocity.

def test_none_graph_unchanged():
    # free_surface="none": the graph has the launches of today (count) and the same results.
```

- [ ] **Step 2: Run** `pixi run pytest -q tests/solver/device/test_image_twin.py` — Expected: FAIL.
- [ ] **Step 3: Implement** the inputs, the mirror kernel and the image launches (the preconditioner is still that of unbounded water until Task 5: a residual miss in the twin test points to it first, not to the image); the wake-node rule of 5.7 in `launch_free` with a counter in the flags; the captive steady matrix and right side with the image of the straight wake.
- [ ] **Step 4: Run** the Step 2 command and `pixi run pytest -q tests/solver/device -m "not reference_slow"`, `pixi run pytest -q tests/baseline -m "not cad_slow and not reference_slow"` — Expected: PASS.
- [ ] **Step 5: Measure S1** (P1): `systemd-run --user --scope -q -p MemoryMax=16G -p MemorySwapMax=0 pixi run python scripts/measure_step.py --craft minipoc --speed 6 --lift factors --free-surface image --height-m <strut tops 0.05 m deep>` (the height is a pin of the trim, Task 3) and the same with `--lift coupled` and with `--free-surface none`. Write the three medians in the ledger. **If the `"image"` `factors` median is above 4 ms: stop the build and report to Denis.**
- [ ] **Step 6: Commit** `git commit -m "free surface 3: Warp pose and image in all sums; twin I4 in band; S1 image <p50> ms (none <p50>, coupled <p50>)"`

### Task 5: Warp cut and preconditioner (the cut as AMENDED in Task 2 and spec 5.3)

**Files:**
- Modify: `solver/device/surface.py`, `_surface_kernels.py` (cut kernel), `solver/device/solve.py`
  (`group_inverse` at the start pose, P8), `solver/device/drag.py`, `solver/device/lift.py` (wet
  fraction), `solver/device/step.py`, `solver/device/captive.py`, `solver/device/compare.py`
- Test: `tests/solver/device/test_cut_twin.py`

**Interfaces:**
- Consumes: `cut` of Task 2 (as the oracle); the mirror kernel of Task 4.
- Produces: one `cut_rings` kernel after `mirror_points` (dry flag, clipped corners, collocation,
  strip wet fraction, foil-cut flag in the flags word); the dry rows set in `launch_matrix`; the
  preconditioner made at the first step of a state with the image.

- [ ] **Step 1: Write the failing tests**

```python
def test_i4_cut_twin_at_ride_height():           # MiniPOC captive and 20 steps, strut tops dry
def test_plane_1e_9_from_a_ring_edge_on_warp():  # Review Focus 1, finite, twin band
def test_whole_foil_dry_on_warp():               # Review Focus 2, flag and health line, no fault
def test_s2_residual_in_a_heave_and_a_roll():
    # Prescribed-like engine march: heave +-0.5 chord and roll +-10 deg sines, 200 steps: the
    # residual stays under RESIDUAL_BAND; record the worst value and the iteration count.
```

- [ ] **Step 2: Run** `pixi run pytest -q tests/solver/device/test_cut_twin.py` — Expected: FAIL.
- [ ] **Step 3: Implement.** If S2 fails with 5 iterations, raise `ITERATIONS` to the least count that passes, and write a ledger ruling with the measured residuals (P8).
- [ ] **Step 4: Run** the Step 2 command, the Task 4 tests, `pixi run pytest -q tests/baseline -m "not cad_slow and not reference_slow"` — Expected: PASS.
- [ ] **Step 5: Commit** `git commit -m "free surface 4: Warp cut and image preconditioner at start pose; twin in band at ride height; S2 worst residual <x>, <n> iterations"`

### Task 6: Prescribed pose and the linearize columns

**Files:**
- Modify: `case/cases.py` (`Prescribed(pose=...)`), `sim/simulator.py` (`prescribed`: the pose
  integrated from the velocity laws; P7 seed), `sim/advance.py` (share the pose update of
  `:1207-1217` as one function), `sim/linearize.py` (height column; the flow part of the roll and
  pitch columns)
- Test: `tests/sim/test_prescribed_pose.py`, `tests/sim/test_linearize.py`

**Interfaces:**
- Consumes: the seam `prescribed(..., poses=...)` (Tasks 1, 4).
- Produces: `Prescribed(motion, angles=None, *, duration_s, gust=None, pose=None,
  declared_at=None)`; `pose_step(attitude_q, position_ned, nu, dt_s) -> (attitude_q,
  position_ned)` in `sim/body.py` (the one update that `advance` and `prescribed` use); the
  `Jacobian` gets the column `flight.height`.

- [ ] **Step 1: Write the failing tests**

```python
def test_prescribed_pose_follows_the_velocity_laws():
    # heave law 0.2 sin(2 t), pitch_rate law: the pose of each step equals pose_step summed.

def test_prescribed_with_gust_keeps_the_no_rotation_rule():

def test_prescribed_wave_seeds_gamma_from_the_steady_solve():
    # P7 (runs after Task 10 lands; mark it xfail(strict=True, reason="wave: task 10") here and
    # remove the mark in Task 10).

def test_linearize_has_a_height_column_with_the_flow():
    # MiniPOC "image" at 6 m/s: dFz/dheight != 0 and equals a central difference of two
    # captive solves within 1e-6 relative.

def test_linearize_none_unchanged():
    # free_surface="none": the Jacobian of today, with a zero height column.
```

- [ ] **Step 2: Run** `pixi run pytest -q tests/sim/test_prescribed_pose.py tests/sim/test_linearize.py` — Expected: FAIL.
- [ ] **Step 3: Implement.** The pose columns of `linearize` are internal steady solves (P6: not refused). The `K` and `Ma` of 19.34 stay measured at the start pose (stated limit in the docstring).
- [ ] **Step 4: Run** the Step 2 command and `pixi run pytest -q tests/baseline -m "not cad_slow and not reference_slow"` — Expected: PASS.
- [ ] **Step 5: Commit** `git commit -m "free surface 6: prescribed start pose integrated from velocity laws, linearize height column and flow part of roll and pitch"`

### Task 7: Clipped buoyancy and strut drag at the waterline

**Files:**
- Modify: `src/hydrosandbox/sim/statics.py` (`volumes`, `buoyancy_wrench`), `mesh/loft.py`
  (clip of a loft by a plane), the drag phase of both engines next to the pod drag of 19.36, the
  callers in `sim/trim.py`, `sim/advance.py`, `sim/linearize.py`
- Test: `tests/sim/test_statics_clip.py`, `tests/solver/test_strut_drag.py`

**Interfaces:**
- Produces: `wet_volume(loft: Loft, pose: Pose) -> tuple[float, NDArray]` (m^3 and the centroid in
  body axes); `buoyancy_wrench(..., pose: Pose | None)` (None: wet in full, today's rule);
  `strut_waterline_drag(t_m: float, speed_ms: float, chord_m: float, density_kgm3: float) ->
  tuple[float, str | None]` (N, health line or None).

- [ ] **Step 1: Write the failing tests**

```python
def test_box_loft_half_wet():
    # A loft of constant section, plane at mid span: volume 0.5 of the full, centroid at the
    # middle of the wet half, within 1e-9.

def test_roll_changes_the_wet_volume_of_a_strut():

def test_spray_and_wave_drag_values():
    # walree1999 eq. 2.111/2.112: Fn_c 1.0 -> C_Ds 0.24, C_Dw 1.0 on t^2; Fn_c 2.5 -> C_Dw 0;
    # Fn_c 0.3 -> C_Dw 0 and the health line.

def test_none_buoyancy_unchanged():

def test_linearize_pose_columns_include_the_clipped_buoyancy():
    # MiniPOC "image": the height, roll and pitch columns equal a central difference of the
    # whole wrench (flow and statics with the clip) within 1e-6 relative; the closed-form
    # statics columns of `_statics_columns` are replaced for these three columns.
```

- [ ] **Step 2: Run** the two test files — Expected: FAIL.
- [ ] **Step 3: Implement.** Docstrings: `newman2018` §6.16 for the clip; "GAP: no hydrofoil source for a partly wet part; the clip is the general rule"; `walree1999` eq. 2.111, 2.112 with the range rule of the Global Constraints. The clip is host work between `start` and `finish` (lever H1).
- [ ] **Step 4: Run** the Step 2 tests and `pixi run pytest -q tests/baseline -m "not cad_slow and not reference_slow"` — Expected: PASS.
- [ ] **Step 5: Commit** `git commit -m "free surface 7: buoyancy of the loft below the calm plane, strut spray and wave drag (walree1999 2.111, 2.112)"`

### Task 8: The direct wave kernel and the W1 identities

**Files:**
- Create: `src/hydrosandbox/solver/wave_kernel.py`
- Test: `tests/solver/test_wave_kernel.py`

**Interfaces:**
- Produces (fp64, NumPy, z up, x downstream, `morch1992` frame, k0 as an argument):
  - `wave_part_d2(dx: NDArray, dy: NDArray, zsum: NDArray, k0: float) -> NDArray` (..., 2, 3):
    the second derivatives `d2I/d(eta, zeta) d(x, y, z)` of I2 + I3 (no I1).
  - `segment_wave_velocity(receivers: NDArray, start: NDArray, end: NDArray, k0: float, *,
    span_points: int) -> NDArray` (P, 3) per unit circulation (`morch1992` eq. 2.5.2-2.5.3 with
    the x column).
  - `havelock_wave_part(...)`: the second spelling, the arbiter of W1.

Port from `~/myGit/hydrosandbox2/src/hydrosandbox/solver/fs_green.py` (branch `linear-element`) (recon C §3.2, §7.1 item 1) the
Newman path with the three corrections as short comments with their cites (App. B `+2/v1`,
App. A sign of u, no factor-2 fault). Replace the I2 rule by pole subtraction (closed-form
principal value at the pole, Gauss-Legendre on each side; recon C §7.2 item 2). I3 by the Hally
substitution `t = tan(theta)`, upstream set to 0 before evaluation. Port the identity tests of
`~/myGit/hydrosandbox2/tests/solver/test_fs_green.py` (recon C §3.5) and write them again with the corrected limits.

- [ ] **Step 1: Write the failing tests**

```python
def test_newman_and_havelock_agree():            # 1e-5 on a grid of 20 pairs
def test_far_downstream_mean_is_minus_two_biplane_images():   # morch1992 §2.2.3
def test_free_surface_condition_holds():
def test_k0_to_zero_gives_the_negative_image_limit():          # infinite Froude number
def test_k0_to_infinity_gives_the_rigid_lid():                 # navalhydro1990
def test_waves_only_downstream():
def test_x_column_and_app_b_equal_finite_differences_of_app_a():
def test_planted_sign_flip_or_halved_train_fails_an_identity():
def test_i2_pole_position_sign():   # decides godo2023 against hydrosandbox2 by the identities
```

- [ ] **Step 2: Run** `pixi run pytest -q tests/solver/test_wave_kernel.py` — Expected: FAIL.
- [ ] **Step 3: Implement.** Each test under about 10 s.
- [ ] **Step 4: Run** the Step 2 command — Expected: PASS. Write the pole sign that the identities chose in the docstring.
- [ ] **Step 5: Commit** `git commit -m "free surface 8: direct morch1992 wave kernel (I2 pole subtraction, I3 Hally, x column), W1 identities pass, spellings <max> apart"`

### Task 9: The universal wave table

**Files:**
- Create: `src/hydrosandbox/solver/wave_table.py`, `scripts/make_wave_table.py`,
  `tests/data/wave_table_coarse.npz`
- Modify: `tests/conftest.py` (autouse fixture, P3)
- Test: `tests/solver/test_wave_table.py`

**Interfaces:**
- Consumes: `wave_part_d2` (Task 8).
- Produces:
  - `@dataclass(frozen=True) class WaveGrid`: the a, b, z' axes (mapping, node counts, ranges),
    `name: str` ("full" or "coarse").
  - `FULL_GRID`, `COARSE_GRID`; `DEFAULT_FILE: Path` (P3).
  - `@dataclass(frozen=True, eq=False) class WaveTable`: `grid`, `key: str`, `values` float32
    (5, Na, Nb, Nz) with ghost nodes, `parity: tuple[int, ...]` (+1 even, -1 odd in dy per
    function, measured on the direct kernel).
  - `build_table(grid: WaveGrid) -> WaveTable` (fp64 build, fp32 store), `save(table, path)`,
    `load(path: Path) -> WaveTable` (checks the key against the present kernel source; a wrong
    key or no file raises `MissingWaveTable` with the text `run: pixi run python
    scripts/make_wave_table.py --grid full`).
  - `read(table, a, b, zp) -> NDArray` (5, ...): separable Catmull-Rom, clamped at the axis ends,
    with a count of the clamped reads.
  - `segment_velocity_from_table(table, dx, dy, zsum, ds, beta, k0) -> NDArray` (..., 3): the
    composition `(1/4 pi) k0^2 ds [ -F_eta sin(beta) + F_zeta cos(beta) ]` per column.

- [ ] **Step 1: Write the failing tests**

```python
def test_table_equals_direct_kernel_at_nodes():    # coarse table, 50 nodes, 1e-6 relative (fp32)
def test_parity_in_dy_matches_the_direct_kernel():
def test_scaling_with_k0():                        # k0 0.5 and 2.0: table composition = direct
def test_error_falls_with_refinement():            # two small grids, the rate >= 2
def test_dihedral_segment_reads_both_x_functions():# beta 30 deg against the direct kernel
def test_missing_table_teaches_the_command(tmp_path):
def test_wrong_key_is_refused(tmp_path):
def test_committed_coarse_table_key_is_current():   # the key of tests/data/wave_table_coarse.npz
```

- [ ] **Step 2: Run** `pixi run pytest -q tests/solver/test_wave_table.py` — Expected: FAIL.
- [ ] **Step 3: Implement**; build the coarse table with the script and commit it (under 5 MB). Then start the full build as a background heavy job (about 50 min, recon C §7.2 item 4) and go on: `systemd-run --user --scope -q -p MemoryMax=16G -p MemorySwapMax=0 pixi run python scripts/make_wave_table.py --grid full`.
- [ ] **Step 4: Run** the Step 2 command — Expected: PASS. When the full table is built, run W2 with the script: `pixi run python scripts/make_wave_table.py --check-random 2000`; write the worst relative error and the span-point rule of near pairs in the ledger (band 1e-3; the rule is set here).
- [ ] **Step 5: Commit** `git commit -m "free surface 9: universal wave table (5 functions, coarse test table <size> MB, full <nodes> nodes <MB> MB); W2 worst <x>"`

### Task 10: The reference wave part

**Files:**
- Create: `src/hydrosandbox/solver/reference/waves.py`
- Modify: `solver/reference/step.py` (right side with the lag, loads with the present
  circulation), `solver/reference/kernels.py` (wave columns in the steady matrix),
  `solver/reference/loads.py`, `sim/simulator.py` (build: load the table, P4 speed, remove the
  "not built yet" refusal for the reference engine; P7 seed), `mesh/solve.py`
- Test: `tests/solver/reference/test_waves.py`

**Interfaces:**
- Consumes: `WaveTable`, `segment_velocity_from_table` (Task 9); `Pose`, `Cut` (Tasks 1, 2).
- Produces:
  - `class WaveSources(NamedTuple)`: points (N, 3), `ds`, `beta`, the ring-to-source map
    (N, R) sparse as two index arrays and signs (+1 front segment, -1 rear segment, no rear
    segment for a trailing-edge ring).
  - `wave_sources(layout, geometry, cut, pose) -> WaveSources`
  - `wave_frame(pose, nu, min_speed_ms) -> tuple[NDArray, float, str | None]`
    (rotation body to `morch1992`, k0, health line).
  - `wave_velocity(table, sources, gamma, receivers, pose, frame, k0) -> tuple[NDArray, dict[str, int]]`
    (P, 3) in body axes and the counts (`"floor"`, `"clamped"`); `wave_matrix(table, sources,
    collocation, normals, pose, frame, k0) -> NDArray` (R, R), the wave columns of the steady solve.

- [ ] **Step 1: Write the failing tests**

```python
def test_sources_skip_struts_and_trailing_edge_segments():
def test_steady_wave_matrix_column_equals_horseshoe_sum():   # one ring, direct kernel, 1e-6
def test_march_uses_previous_gamma_and_loads_use_present():
def test_march_settles_to_the_steady_solve():   # 300 steps held: lift within 1e-3 of steady
def test_low_speed_clamps_k0_with_a_line():     # Review Focus 4: U 0.0, 0.3 m/s, nu[0] < 0
def test_depth_floor_counts_and_is_finite():    # Review Focus 5
def test_none_and_image_do_not_read_the_table():
    # wave_table set to a missing file: "none" and "image" build and give results equal (==)
    # to those with the coarse table; no MissingWaveTable.
def test_missing_table_stops_at_build():        # MissingWaveTable text, not in a step
def test_wave_is_refused_on_warp_until_task_11():
```

- [ ] **Step 2: Run** `pixi run pytest -q tests/solver/reference/test_waves.py` — Expected: FAIL.
- [ ] **Step 3: Implement.** The health lines: the depth floor count, the clamp count, the low speed line (each one line a run of steps, as `march_lines`), and one build note for every march with `"wave"`: "the steady wave part in unsteady motion is a stated limit (spec 12)". Remove the `xfail` of Task 6's P7 test. Swept and sideslip source segments are projected on the plane normal to `x_M` (docstring: no source, stated limit).
- [ ] **Step 4: Run** the Step 2 command, `tests/sim/test_prescribed_pose.py`, `pixi run pytest -q tests/baseline -m "not cad_slow and not reference_slow"` — Expected: PASS.
- [ ] **Step 5: Commit** `git commit -m "free surface 10: reference wave part (steady in matrix, march lag one step, loads present gamma); settles within <x> of steady"`

### Task 11: The Warp wave part and S1 with waves

**Files:**
- Modify: `solver/device/surface.py`, `_surface_kernels.py` (frame, k0, table gather), `step.py`,
  `captive.py`, `loads.py`, `sim/engines.py` (table to the device at build, one time a process),
  `sim/simulator.py` (remove the Warp refusal)
- Test: `tests/solver/device/test_wave_twin.py`

**Interfaces:**
- Consumes: `WaveTable`, `wave_sources` (as the oracle).
- Produces: the table as one device array loaded at build; a launch `wave_right` before
  `launch_solve` (reads `state.gamma`, the step before) and `wave_loads` in `launch_loads`
  (reads `solver.x`); the steady wave columns in `launch_steady_matrix`; counters in the flags.

- [ ] **Step 1: Write the failing tests**

```python
@pytest.mark.parametrize("case", ["captive", "march_20_steps"])
def test_i4_wave_twin(case):     # MiniPOC ride height, coarse table, RUN_BAND
def test_table_loaded_once_per_process():
```

- [ ] **Step 2: Run** `pixi run pytest -q tests/solver/device/test_wave_twin.py` — Expected: FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** the Step 2 command, `pixi run pytest -q tests/solver/device -m "not reference_slow"`, `pixi run pytest -q tests/baseline -m "not cad_slow and not reference_slow"` — Expected: PASS.
- [ ] **Step 5: Measure S1 again** at a real MiniPOC ride height with the full table: `"image"` and `"wave"` with `factors` (gate 4 ms) and `"wave"` with `coupled` (reported, not gated). Above 4 ms with `"wave"` and `factors`: stop and report to Denis.
- [ ] **Step 6: Commit** `git commit -m "free surface 11: Warp wave part, twin in band; S1 at ride height image <p50> ms, wave <p50> ms, coupled <p50> ms"`

### Task 12: Validation data and the record

**Files:**
- Create: `scripts/validate_free_surface.py`, `docs/validation/free_surface.md`, `.json`,
  `tests/validation/data/wadlin1955_ar4.json`, `morch1992_tandem.json`, `day2019_moth.json`,
  `martinezbarbera2025_shallow.json`, `walree1999_table52.json`, `tests/data/crafts/wadlin_ar4.py`
  (and the craft files the checks need), `tests/validation/test_free_surface_record.py`
- Modify: `tests/data/crafts/wadlin_ar10.py` (the depth now has an effect), `scripts/validate_lift.py`
  and `docs/validation/lift.md` (C10: the estimate 0.9704 is replaced by the stage 5 run)

Data: digitise from the corpus figure and table images (`get_image`, `read_section`); each file
names the corpus key, page, figure or table and the digitise method. No fcs-sandbox2 data.

- [ ] **Step 1:** Write the script for the checks W3 (Kutta-Joukowski wave drag against the Havelock far-field Kochin sum, implemented in the script), W4, W5, M1 to M4, S2 (final), B1 to B3 and the C10 replacement, each with its band of the Global Constraints or "record, no band". Run it as one heavy job on the full table. `test_free_surface_record.py` reads the `.json` only (no run) and checks each band row.
- [ ] **Step 2: Run** `pixi run pytest -q tests/validation/test_free_surface_record.py` — Expected: PASS, or a failed band. A failed band is written in the record and reported; it is not tuned (spec section 2).
- [ ] **Step 3: Commit** `git commit -m "free surface 12: record W3-W5 M1-M4 S2 B1-B3; W5 C_Zr <pct> %, M1 worst <pct> %, C10 replaced"`

### Task 13: Default "wave", the ruled baseline change, D3 test rewrites, design texts

**Files:**
- Modify: `mesh/solve.py` (default `"wave"`, docstring of the three fields), the validation
  wings (rectangular, elliptic, Weber-Brebner) set `"none"`; the test crafts and cases that need a
  height; the captive tests that set incidence by heave (`tests/validation/test_junction.py:30`,
  `:211`, `tests/validation/test_trim_engines.py:117`, and the others that a search finds) are
  rewritten with pitch (D3); `tests/baseline/` through `update.py --change` with a ruling section
  and the digest of each craft in `tests/baseline/rulings.md`; `docs/write-a-craft.md`, the
  interface summary (`scripts/interface_summary.py`); the main design
  `docs/superpowers/specs/2026-11-19-simulator-design.md` (a new 19.39 entry with the changes of
  spec section 10, and the text of 9.5, section 14 row 5 and section 16 corrected)

- [ ] **Step 1:** Set the default and run `pixi run pytest -q tests/baseline -m "not cad_slow and not reference_slow"` (`test_typed_crafts.py` lists the changed keys); check that no key of a craft that sets `"none"` changed (a change there is a fault: stop and find the cause).
- [ ] **Step 2:** Rewrite the heave-incidence captive tests with pitch (surge `U cos(pitch)`, heave `U sin(pitch)`, pose height), and give the other crafts a height.
- [ ] **Step 3:** Run `pixi run python tests/baseline/update.py --change ...` (read `--help`) under the heavy-job wrapper; write the ruling section with the key count and the digests.
- [ ] **Step 4:** Write the design texts.
- [ ] **Step 5: Run** the whole tiers one time on the final tree: `pixi run test-all`, then `pixi run test-reference`. Expected: PASS. Report failures with their output.
- [ ] **Step 6: Commit** `git commit -m "free surface 13: default free_surface wave; baseline change <n> keys of <crafts> with digests; D3 captive tests by pitch; 19.39"`
