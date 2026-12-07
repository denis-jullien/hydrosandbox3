# Section CFD Check Points Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A separate package `hydrosandbox-cfd` that runs steady 2-D RANS (URANS when steady does not settle) of a flapped section on the exact table geometry, and a validation record `docs/validation/rans_section.md` that compares the hinge slopes with Toll and with XFOIL on the NACA 0009, the POC and the MiniPOC front sections.

**Architecture:** The package lives in `cfd/` (as `studio/server`) and uses the public interface of `hydrosandbox`. It writes OpenFOAM cases with foamlib, meshes them with a structured C-grid that it writes as a `blockMeshDict`, runs `simpleFoam` (then `pimpleFoam` if needed) in systemd scopes, and gives one JSON result record for each case, plus a fixed set of view files that PyVista computes (no drawing) for the later studio page. Two scripts in `scripts/` run the cases of the record and write the record; a fast default-tier test checks the bands on the kept results.

**Tech Stack:** Python 3.14, numpy, foamlib 1.10.7, OpenFOAM v2412 (openfoam.com, conda-forge), aerosandbox (through the `tables` feature), PyVista 0.49 / VTK 9.6 (conda-forge, feature `cfd`, compute only), pixi, pytest.

**Spec:** `docs/superpowers/specs/2026-12-06-section-cfd-check-points-design.md` (approved 2026-12-06, commit 96fdc31; amended 2026-12-07 with section 5.10, the view files). Spike with the working prototype, read only: `~/claude-scratch/2026-12-06/rans2d-spike/` (`notes.md`, `scripts/case.py`, `scripts/mesh_block.py`, `scripts/run_urans.py`, `scripts/wall_post.py`, `scripts/slopes.py`).

## Global Constraints

- OpenFOAM: `openfoam = "2412.*"` from conda-forge; foamlib from conda-forge. No sudo, no docker.
- The package `hydrosandbox-cfd` (import name `hydrosandbox_cfd`) is in `cfd/`; it uses `hydrosandbox` public names and the modules the scripts already use (`hydrosandbox.solver.table_jobs`, `hydrosandbox.solver.hinge`, `hydrosandbox.solver.drag_tables`). No file of `src/` imports `hydrosandbox_cfd` or `foamlib` (`tests/test_import_boundary.py`).
- No scipy in `cfd/`, `src/`, `tests/`, `scripts/`, `vessels/`.
- Geometry: coordinates = `flap_shape(airfoil, hinge, flap_rad)` (aerosandbox `add_control_surface`, positive flap = trailing edge toward the lower side); hinge point = `(hinge, camber at hinge of the section at flap 0)`. One function, two callers (table maker and CFD package). The CFD tool never closes or smooths the trailing edge.
- Mesh (spec 5.2): 13 blocks; `polyLine` edges; per-cell edge grading; hLE = 6e-4 c, hTE = min(6e-4 c, base / 20), hH = 1e-3 c, hmax = 4e-3 c, g = 0.1; first cell 2.16e-5 c at Re 1.43e6 scaled as `Re^-0.9`; growth 1.162; 82 cells normal to the wall, 43 in the inner layer to 0.085 c; hinge normal smoothing sigma 0.03 c; fold test before `blockMesh`; far field radius 30 c about the trailing edge, outlet 30 c aft; refinement by one factor `f` (1 = medium).
- Solver (spec 5.3): `simpleFoam` SIMPLEC, relaxation U 0.9, k 0.7, omega 0.7; `kOmegaSST` fully turbulent, `decayControl yes`, Tu 0.1 %, nut/nu 1; `bounded Gauss linearUpwind grad(<field>)` for U, k, omega; `cellLimited Gauss linear 1` for grad U, k, omega; walls `kqRWallFunction`, `omegaWallFunction` blended, `nutUSpaldingWallFunction`, U `noSlip`; far field `freestreamVelocity` / `freestreamPressure`, k and omega `inletOutlet`; front and back `empty`; incidence by inflow direction.
- Convergence (spec 5.4): converged = span of `cl`, `cd`, `cm`, `ch_f` over the last 500 iterations below 1e-5 AND each initial residual 4 orders or more below its maximum in the first 20 iterations. Otherwise URANS continuation (`pimpleFoam`, backward, dt 2e-4 c/U, PCG/DIC for p, 2 outer, 2 correctors) until the means of the last two windows of 0.1 c/U differ by less than 0.1 % in each coefficient; value = mean of the last window. ("0.1 %" is read as 0.1 % of the value or 1e-5 absolute, whichever is larger, so that a coefficient near 0, such as `cm` of the NACA 0009, can settle: my reading of Denis's rule, reported to him.) URANS time limit: 2.0 c/U; past it the case is "not settled" and gives no value. The steady cycle mean and half amplitude are always kept beside the URANS value.
- Coefficients (spec 5.5): U = 1, c = 1, rho = 1, q = 0.5; from raw `forces` totals; `cm` about (0.25, 0), nose up positive; `ch` positive toward a positive flap angle (trailing edge down), `/ (q c^2)`; `ch_f = ch / (1 - hinge)^2`; the flap patch is every wall face aft of `x = hinge` on both sides plus the base.
- Health (spec 5.6): checkMesh and fold test; convergence class with iterations, residual drops, half amplitudes; y+ mean on walls below 1, max below 2 away from the trailing-edge corner cells, base y+ apart; second hinge moment (own integration) within 0.1 % of `forces`; mirror check for symmetric sections; reversed wall shear on the flap and near-separation (cf < 5e-4) with the x where it starts; `cd` always "not verified".
- Processes: each OpenFOAM process in `systemd-run --user --scope -q -p MemoryMax=8G -p MemorySwapMax=0`, all inside one parent scope with `MemoryMax=24G`; one core for each case; at most 12 cases at once. No window. End a process by its exact pid, never `pkill`/`killall`. Refuse to start (clear error) when there is no systemd user session.
- Case folders (about 20 MB each) go in the `work` folder given by the caller, never in the repository. Kept result records (JSON) of the record go in `tests/validation/data/rans_section/`.
- Result key: made from the case values, `MAKER_VERSION` of the package (start: 1) and the OpenFOAM version string. A record with another key is old.
- Tests: `cfd/tests/`, tier `test-cfd` (no OpenFOAM, each test well below 10 s) and `test-cfd-run` (marker `openfoam`, the coarse NACA 0009 case, about 3 min), both by hand, never in `test-all`. Each task runs only the test files of its change; whole tiers one time at the end. Every heavy run under a systemd scope with a memory cap.
- Commits: one line, short subject plus load-bearing facts and numbers, no co-author line. Stage by path, never `-a`/`-A`; no `git stash`; no amend. Never stage `.trail/` or `.superpowers/`. Never run `trail`.
- Comments, docstrings, reports and the record: at least 80 % ASD-STE100 Simplified Technical English.
- Each implementer checks `pixi run lint`, `pixi run typecheck` and `pixi run -e cfd typecheck-cfd` on its change.
- XFOIL runs only through `scripts/xfoil_hinge.py`. Other repositories (`~/chGit/poc_sim`) and `references/` are read only.
- Bands are hard: a miss is reported, never tuned.
- PyVista (spec 5.10) only computes: no `Plotter`, no `show`, no screenshot, no render window. It is imported only inside the functions of `views.py`, so `import hydrosandbox_cfd` does not load VTK. The view code runs with `DISPLAY` and `WAYLAND_DISPLAY` unset. View files stay in the work folder, never in the repository.

## Bands (approved by Denis on 2026-12-07, "ok"; B3 and B6 may miss on the shedding NACA cases: a miss is reported, not tuned)

| Id | Check | Band | Why this value |
|---|---|---|---|
| B1 | NACA 0009, flap chords 0.15, 0.20, 0.30, 0.40, Re 1.43e6: RANS flap slope of `ch_f` against Toll | within 10 % | Spike: 1.05 at 0.20. The open trailing-edge effect measured up to 5 % on this section; the band is half of the XFOIL band (20 %). |
| B2 | Same cases, incidence slope against Toll | within 15 % | Spike: 0.98 at 0.20. Toll's incidence slopes are small (-0.0035 at 0.15), so a reading error of Toll's table is a larger fraction; XFOIL band was 25 %. |
| B3 | NACA 0009 0.20, incidence 2: spread of `ch_f` of the three finest grids (f = 1, 0.71, 0.5) | at most 1 % of the medium value | Spike: 0.14 %. |
| B4 | NACA 0009 0.20, both slopes, radius 30 c against 60 c | within 2 % | Spike: 0.7 % and 0.2 %. |
| B5 | Every case: second hinge moment against `forces` | within 0.1 % | Spike: 0.02 % to 0.03 %. |
| B6 | NACA 0009 mirror pairs (incidence +-2, flap +-2) | equal and opposite within 1e-5 absolute in `cl` and `ch_f` | Spike: equal to 5 digits on a mirror mesh; 1e-5 is the spike's noise floor of a slope. |
| - | POC and MiniPOC against XFOIL | no band: a comparison, reported | No measured hinge data on these sections. |

## Review Focus

1. A section with a closed (sharp) trailing edge, such as `hs.Airfoil.naca4("0009")`: base = 0, so hTE = 0 and there is no base block. Expected: the mesher refuses with an error that names the section and says this slice needs a blunt trailing edge; no crash inside the geometry code. Test in Task 3.
2. A check point outside the Reynolds or flap axis of the XFOIL table (the POC at Re 3e6 may be outside its table): the table column must show the "outside" cause, not a silently clipped value. Test in Task 8.
3. A case folder left by a killed run (mesh and some times written, no result): a task found again must run that case again from the start, never read a partial history as a result. Test in Task 7.
4. A flap angle where the turned flap folds the inner mesh layer (thick section, flap 10 deg and more): the fold test refuses with the case and the place of the fold before `blockMesh` runs. Test in Task 3 (POC flap 15 deg must either mesh with no fold or refuse with that message; flap 10 deg must mesh, as in the spike).
5. OpenFOAM not on the path (the call made from the default environment): a clear error that says to use `pixi run -e cfd`. Test in Task 5.

---

### Task 1: The package, the environment and the shared section shape

**Files:**
- Create: `cfd/pyproject.toml`, `cfd/hydrosandbox_cfd/__init__.py`, `cfd/hydrosandbox_cfd/shape.py`, `cfd/tests/__init__.py`, `cfd/tests/conftest.py`, `cfd/tests/test_shape.py`
- Modify: `scripts/make_tables.py` (delete its `flap_shape`; import `flap_shape` and `hinge_point` from `hydrosandbox_cfd.shape`; `_hinge_sweep` uses `hinge_point`), `pixi.toml`, `tests/test_import_boundary.py`

**Interfaces:**
- Produces: `hydrosandbox_cfd.MAKER_VERSION: int = 1`; `hydrosandbox_cfd.shape.flap_shape(airfoil: hs.Airfoil, hinge: float | None, flap_rad: float) -> asb.Airfoil` (moved as it is); `hinge_point(airfoil: hs.Airfoil, hinge: float) -> tuple[float, float]`; `section_points(airfoil: hs.Airfoil, hinge: float | None, flap_rad: float) -> NDArray[np.float64]` (Selig order, shape `(N, 2)`, the exact `flap_shape(...).coordinates`); `trailing_edge_gap(points) -> float` (distance between the first and the last point).

- [ ] **Step 1: pixi.** Feature `tables` gets `hydrosandbox-cfd = { path = "cfd", editable = true }` (pypi) and `foamlib` (conda). New feature `cfd` with `openfoam = "2412.*"` and `pyvista` (conda) and tasks `test-cfd = "pytest -q cfd/tests -m 'not openfoam'"`, `test-cfd-run = "pytest -q cfd/tests -m openfoam"`, `typecheck-cfd = "basedpyright -p cfd"`, `cfd-hinge = "python -m hydrosandbox_cfd hinge"`. Environment `cfd = ["tables", "cfd"]`. `cfd/pyproject.toml` as `studio/server/pyproject.toml` (hatchling; dependencies `hydrosandbox`, `numpy`, `foamlib`, `aerosandbox`; optional extra `views = ["pyvista"]`, so that the `tables` environment does not pull VTK from PyPI; basedpyright include `hydrosandbox_cfd`, `tests`). Register the marker `openfoam` in `cfd/tests/conftest.py`. Comment the new pixi lines as the other features are commented.
- [ ] **Step 2: Failing tests** in `cfd/tests/test_shape.py`:
  - `test_section_points_are_the_flap_shape_coordinates`: for the MiniPOC front airfoil (from `hs.load("vessels/minipoc/minipoc.py")`, the job of `hs.tables_needed` with a hinge) at flap -2, 0, 2, 10 deg: `np.array_equal(section_points(a, h, f), flap_shape(a, h, f).coordinates)`.
  - `test_hinge_point_is_on_the_camber_line_of_the_unturned_section`: `hinge_point(a, h) == (h, float(flap_shape(a, h, 0.0).local_camber(h)))`; for the MiniPOC, `abs(y - 0.02125) < 1e-4`.
  - `test_a_positive_flap_moves_the_trailing_edge_down`: NACA 0009 of the Toll check (`asb.Airfoil("naca0009").repanel(n_points_per_side=120)` as an `hs.Airfoil`), flap +10 deg: mean y of the first and last point < 0.
  - `test_trailing_edge_gap`: NACA 0009 of the Toll check: `abs(gap - 0.00189) < 2e-5`.
- [ ] **Step 3:** Run `pixi run -e cfd pytest -q cfd/tests/test_shape.py`. Expected: FAIL (module missing).
- [ ] **Step 4:** Implement `shape.py`; migrate `scripts/make_tables.py` (no copy left behind). `hydrosandbox_cfd/__init__.py` must not import foamlib or start OpenFOAM at import.
- [ ] **Step 5:** `tests/test_import_boundary.py`: add `"hydrosandbox_cfd"` and `"foamlib"` to `FORBIDDEN`.
- [ ] **Step 6:** Run `pixi run -e cfd pytest -q cfd/tests/test_shape.py`, `pixi run test-tables` (the maker changed; its tables must not change: no `TABLE_MAKER_VERSION` change), `pixi run pytest -q tests/test_import_boundary.py`. Expected: PASS.
- [ ] **Step 7:** Commit `cfd/ scripts/make_tables.py pixi.toml pixi.lock tests/test_import_boundary.py`.

### Task 2: The POC front-foil craft file and its XFOIL table

**Files:**
- Create: `vessels/poc/__init__.py`, `vessels/poc/poc.py`, `vessels/poc/assets/260617_lowermain_front_B.foil` (copy, unchanged), `vessels/poc/assets/SOURCES.md`, `vessels/poc/project/` (as `vessels/minipoc/project/`, made the same way), `tests/vessels/test_poc.py`
- Source (read only): `~/chGit/poc_sim/GombocRoot/` (`FrontFoil/FrontFoil2Flap.bic`, `Parameters/Parameters.bic`, `Parameters/States.bic`, `VPP/`)

**Interfaces:**
- Produces: `hs.load("vessels/poc/poc.py")` gives a craft `poc` with one foil part `front_foil` (elements `WingOBPort`, `WingIBPort`, `WingIBStbd`, `WingOBStbd`), flaps with limits (-10, 15) deg (`FrontFoil2Flap.bic:93-94`), the flap stops of `FrontFoil2Flap.bic:148-165`, a placeholder `hs.Body` (as the TR-688 tail crafts of `tests/validation/flap_hinge_tails.py`, with a comment that it is a placeholder), and a `solve` with the speed range of the Gomboc project.

- [ ] **Step 1:** Read the Gomboc sources. Follow the layout and the source comments of `vessels/minipoc/minipoc.py` (each number with `file:line`). The craft has the front foil only (Denis, 2026-12-06); no struts, no aft foil, no hull. **If the Gomboc project does not give the speed range or the front-foil position, stop and report (BLOCKED); do not guess.**
- [ ] **Step 2: Failing tests** in `tests/vessels/test_poc.py`: the craft loads; `hs.tables_needed(craft, solve, store=...)` (or `table_jobs`) gives one job with a hinge, `abs(hinge - 0.6486) < 1e-4`, flap range (-10, 15) deg in rad; the airfoil of the job has thickness 0.160 (abs 0.002) and trailing-edge gap 0.0040 (abs 2e-4) of the chord.
- [ ] **Step 3:** Run `pixi run pytest -q tests/vessels/test_poc.py`. Expected: FAIL.
- [ ] **Step 4:** Write the craft file and the project files. Then run the tests that read every vessel folder (`pixi run pytest -q tests/vessels`) and `tests/baseline` if the new vessel adds keys (new keys: `record --add --no-flight`).
- [ ] **Step 5:** Make the XFOIL table of the POC: write the jobs (`table_jobs.write_jobs`) and run `systemd-run --user --scope -q -p MemoryMax=6G -p MemorySwapMax=0 pixi run -e tables make-tables <jobs file>`. Report the cells, the empty cells and the time. The kept table is in the store of the craft (not committed, as for the MiniPOC).
- [ ] **Step 6:** Run the tests. Expected: PASS.
- [ ] **Step 7:** Commit `vessels/poc/ tests/vessels/test_poc.py` (and baseline files if changed).

### Task 3: The mesher

**Files:**
- Create: `cfd/hydrosandbox_cfd/mesh.py`, `cfd/tests/test_mesh.py`
- Port from: spike `scripts/mesh_block.py` (read only; rewrite without scipy)

**Interfaces:**
- Consumes: `section_points`, `hinge_point`, `trailing_edge_gap` (Task 1).
- Produces: `first_cell(re: float) -> float` (`2.16e-5 * (re / 1.43e6) ** -0.9`); `dataclass(frozen=True) class MeshPlan: block_mesh_dict: dict[str, Any]; wall_points: NDArray; n_cells: int; base_cells: int; hte: float`; `plan_mesh(points: NDArray, hinge_xy: tuple[float, float], re: float, f: float = 1.0, radius_c: float = 30.0) -> MeshPlan`; `class MeshRefused(ValueError)` (raised for a closed trailing edge and for a fold, with the reason and the place). Patch names: `foil_main`, `foil_flap`, `farfield`, `frontAndBack`.

- [ ] **Step 1: Failing tests** in `cfd/tests/test_mesh.py` (no OpenFOAM; each well below 10 s):
  - `test_first_cell`: `first_cell(1.43e6) == 2.16e-5`; `abs(first_cell(1e6) - 2.76e-5) < 1e-7`; `abs(first_cell(3e6) - 1.03e-5) < 1e-7`; `abs(first_cell(6e5) - 4.37e-5) < 1e-7`.
  - `test_a_vertex_is_at_the_hinge_on_each_side`: NACA 0009 (Toll check), hinge 0.8: the wall points include x = 0.8 exactly on the upper and the lower side.
  - `test_the_mesh_of_a_mirror_section_is_a_mirror`: every vertex and edge point of the plan for the NACA 0009 at flap 0 has its mirror (y -> -y) within 1e-12.
  - `test_the_cell_count_scales_with_f`: `plan_mesh(..., f=0.70710678).n_cells / plan_mesh(..., f=1).n_cells` in [1.9, 2.1]; medium NACA 0009 count within 5 % of 60 892.
  - `test_the_base_is_resolved`: POC front section (from `vessels/poc/`, Task 2) and MiniPOC front section: `hte == min(6e-4, gap / 20)` and `base_cells >= 20`.
  - `test_a_closed_trailing_edge_is_refused`: `hs.Airfoil.naca4("0009")` -> `MeshRefused`, message names "trailing edge".
  - `test_flaps_up_to_10_deg_mesh_with_no_fold`: POC and MiniPOC at flap -10, 0, 5, 10 deg: no `MeshRefused`.
  - `test_a_fold_is_refused_before_blockmesh`: a section with a wall turned back on itself (a zig-zag of 3 points near x = 0.7) -> `MeshRefused` naming the x of the fold.
- [ ] **Step 2:** Run `pixi run -e cfd pytest -q cfd/tests/test_mesh.py`. Expected: FAIL.
- [ ] **Step 3:** Implement `mesh.py` with the values of the Global Constraints. The plan dict is what foamlib writes as `system/blockMeshDict` (Task 5).
- [ ] **Step 4:** Run the test file. Expected: PASS.
- [ ] **Step 5:** Commit `cfd/hydrosandbox_cfd/mesh.py cfd/tests/test_mesh.py`.

### Task 4: The coefficients, the health and the convergence classes

**Files:**
- Create: `cfd/hydrosandbox_cfd/post.py`, `cfd/tests/test_post.py`, `cfd/tests/data/` (small extracts of spike outputs: `forcesAll` and `forcesFlap` `force.dat`/`moment.dat` and `residuals` of `runs/n0_a2_f1`, cut to the last 600 iterations; the raw `wallSample` of the same case; the URANS `forcesFlap` of `runs/u_p1_d0_a2_te`, cut to t >= 0.25; each file below 200 kB)
- Port from: spike `scripts/case.py` (`history`, `conv_state`, the cycle mean), `scripts/wall_post.py`

**Interfaces:**
- Produces: `class Coefficients(NamedTuple): cl, cd, cm, ch, ch_f: float`; `coefficients(force: NDArray, moment_all: NDArray, moment_flap: NDArray, alpha_deg: float, hinge: float) -> Coefficients` (rows of the raw totals, slab depth 1); `history(case_dir: Path, alpha_deg: float, hinge: float) -> dict[str, NDArray]` (keys `it`, `cl`, `cd`, `cm`, `ch`, `ch_f`, and residuals `Ux`, `Uy`, `p`, `k`, `omega`); `classify_steady(h: dict) -> Steady` with `Steady(NamedTuple): converged: bool; means: Coefficients; half_amplitudes: Coefficients; residual_drops: dict[str, float]; iterations: int`; `settled_urans(t: NDArray, values: dict[str, NDArray], window: float = 0.1, tolerance: float = 0.001) -> Coefficients | None`; `wall_distribution(case_dir: Path, alpha_deg: float) -> dict[str, NDArray]` (keys `x`, `y`, `side` (+1 upper, -1 lower, 0 base), `cp`, `cf`; `cf` signed, negative = reversed flow; used by `wall_check` and by the view files of Task 6); `wall_check(case_dir: Path, hinge_xy, alpha_deg, hinge) -> WallCheck` with `WallCheck(NamedTuple): ch_own: float; yplus_mean: float; yplus_max_away: float; yplus_base_max: float; reversed_x: float | None; near_separation_x: float | None`.

- [ ] **Step 1: Failing tests** in `cfd/tests/test_post.py`:
  - `test_coefficients_of_the_spike_case`: from the data of `n0_a2_f1` (alpha 2, hinge 0.8): last row gives `cl` 0.21723, `ch_f` -0.00887 (abs 5e-6).
  - `test_signs`: a synthetic force (0, 1, 0) at alpha 0 gives `cl = 2.0`; a moment Mz = -1 about the hinge gives `ch = +2.0` (positive toward a positive flap angle, `ch = -Mz / q`).
  - `test_the_spike_case_is_converged`: `classify_steady(...).converged is True`; drops all >= 4.
  - `test_a_limit_cycle_is_not_converged`: a synthetic `cl = 0.2 + 1e-4 sin(2 pi it / 120)` history with dropping residuals -> `converged is False`, `half_amplitudes.cl` within 2 % of 1e-4, mean within 1e-6 of 0.2.
  - `test_the_urans_window_rule`: a series that settles to -0.191 with a decaying oscillation settles (value within 1e-5 of the last-window mean); a series that drifts 0.5 % per 0.1 does not (`None`).
  - `test_the_second_hinge_moment`: from the `wallSample` data, `abs(ch_own / ch_forces - 1) < 0.001`.
  - `test_wall_distribution`: from the `wallSample` data (NACA 0009, alpha 2, attached): `abs(cp.max() - 1) < 0.02`; `cf > 0` at every upper and lower point with `x < 0.95`.
- [ ] **Step 2:** Run `pixi run -e cfd pytest -q cfd/tests/test_post.py`. Expected: FAIL.
- [ ] **Step 3:** Implement `post.py` (numpy only; the FFT of the cycle mean with `numpy.fft`). Note from the spike: OpenFOAM `wallShearStress` is the stress on the fluid, the force on the body is minus it.
- [ ] **Step 4:** Run the test file. Expected: PASS.
- [ ] **Step 5:** Commit.

### Task 5: The case files and one run

**Files:**
- Create: `cfd/hydrosandbox_cfd/case.py`, `cfd/hydrosandbox_cfd/foam.py`, `cfd/hydrosandbox_cfd/run.py`, `cfd/tests/test_case.py`, `cfd/tests/test_run_openfoam.py` (marker `openfoam`)
- Port from: spike `scripts/case.py` (`one`, `sh`, the watcher), `scripts/run_urans.py`

**Interfaces:**
- Consumes: Tasks 1 to 4.
- Produces: `dataclass(frozen=True) class SectionCase: airfoil: hs.Airfoil; hinge: float; flap_deg: float; alpha_deg: float; re: float; f: float = 1.0; radius_c: float = 30.0; name: str = ""` with property `key: str` (hash of the values, `MAKER_VERSION` and the OpenFOAM version); `dataclass(frozen=True) class CaseResult: key: str; case: dict; mesh: dict (checkMesh numbers, n_cells, hte); steady: dict (class, means, half amplitudes, drops, iterations); urans: dict | None (value, last-window ptp, period, t_end); value: Coefficients | None; health: dict (wall check, flags list); wall_s: float; openfoam: str` with `to_json() -> str` and `from_json(text) -> CaseResult`; `write_case(case: SectionCase, folder: Path) -> MeshPlan`; `run_case(case: SectionCase, folder: Path, scope: Scope) -> CaseResult` (mesh, checkMesh, steady with watcher, URANS continuation when not converged, post, writes `folder/result.json` LAST, after all else); `openfoam_version() -> str` (raises `OpenFoamMissing` with "use `pixi run -e cfd`" when `simpleFoam` is not on the path); `class Scope` (the parent scope and the per-process cap; raises when there is no systemd user session).

- [ ] **Step 1: Failing tests** in `cfd/tests/test_case.py` (no OpenFOAM):
  - `test_the_case_files_have_the_settings_of_the_spec`: after `write_case`, read back with foamlib: `fvSchemes` `div(phi,U)` is `bounded Gauss linearUpwind grad(U)`; `turbulenceProperties` model `kOmegaSST` with `decayControl` true; `0/U` far field `freestreamVelocity` with value (cos 2 deg, sin 2 deg, 0) for alpha 2; `0/nut` wall `nutUSpaldingWallFunction`; `controlDict` has two `forces` objects with `CofR` (0.25 0 0) and (hinge_x hinge_y 0).
  - `test_the_key_changes_with_each_value`: changing any field of `SectionCase`, `MAKER_VERSION` or the OpenFOAM version string gives a new key; equal values give the same key.
  - `test_openfoam_missing_is_a_clear_error`: with `PATH` set to an empty folder, `openfoam_version()` raises `OpenFoamMissing` and the message contains `pixi run -e cfd`.
  - `test_no_systemd_session_is_refused`: with `XDG_RUNTIME_DIR` unset (monkeypatch), `Scope(...)` raises with a message about the systemd user session.
- [ ] **Step 2:** Failing test in `cfd/tests/test_run_openfoam.py` (marker `openfoam`, about 3 min, run under the scope): `test_a_coarse_naca_0009_case_runs`: NACA 0009 of the Toll check, hinge 0.8, alpha 2, Re 1.43e6, f = 1.41421356; result class "converged"; `cl` within 0.5 % of 0.21770 and `ch_f` within 1 % of -0.00892 (spike values of this grid); `health` has no flag but "cd not verified".
- [ ] **Step 3:** Run `pixi run -e cfd pytest -q cfd/tests/test_case.py`. Expected: FAIL.
- [ ] **Step 4:** Implement. The watcher reads the force files every 20 s and writes `stopAt writeNow` with foamlib. URANS settings and time limit from the Global Constraints. Each OpenFOAM call: `systemd-run --user --scope -q -p MemoryMax=8G -p MemorySwapMax=0` inside the parent scope.
- [ ] **Step 5:** Run `pixi run -e cfd pytest -q cfd/tests/test_case.py`, then `pixi run -e cfd test-cfd-run`. Expected: PASS.
- [ ] **Step 6:** Commit.

### Task 6: The view files

**Files:**
- Create: `cfd/hydrosandbox_cfd/views.py`, `cfd/tests/test_views.py`
- Modify: `cfd/hydrosandbox_cfd/run.py` (`run_case` writes the views after the post and before `result.json`), `cfd/hydrosandbox_cfd/case.py` (`CaseResult` gets `views: dict[str, str]`, names relative to the case folder; `write_case` also writes an empty `case.foam` for the reader), `cfd/tests/test_run_openfoam.py`
- Probe to port from (read only): `~/claude-scratch/2026-12-07/pyvista-probe/probe.py`

**Interfaces:**
- Consumes: `wall_distribution`, `wall_check`, `history`, `Steady` (Task 4); `SectionCase`, `CaseResult`, `run_case` (Task 5).
- Produces: `NEAR_BOX = (-1.0, 3.0, -1.5, 1.5)` (x and y, chords); `FIELDS = ("U", "p", "k", "omega", "nut")`; `near_field(mesh: pv.DataSet) -> pv.PolyData` (mid-plane in z, cell data to point data, clipped to `NEAR_BOX`, only `FIELDS`, float32); `streamlines(mesh: pv.DataSet) -> pv.PolyData` (31 seeds on x = -0.4, y from -0.12 to 0.18, forward, `max_length` 3.0, `initial_step_length` 0.2, `max_steps` 20000); `thin(n: int, limit: int = 500) -> NDArray[np.intp]` (indices, evenly spaced, last index kept); `write_views(folder: Path, case: SectionCase, steady: Steady, urans: dict | None) -> dict[str, str]` (writes `views/field.vtp`, `views/streamlines.vtp`, `views/wall.json`, `views/history.json` of spec 5.10; returns name -> relative path).

- [ ] **Step 1: Failing tests** in `cfd/tests/test_views.py` (no OpenFOAM; synthetic `pv.ImageData` slab, x from -2 to 4, y from -2 to 2, one cell in z; each test well below 10 s):
  - `test_streamlines_of_a_uniform_flow_are_straight`: U = (cos 2 deg, sin 2 deg, 0) everywhere -> 31 lines; on each line the slope dy/dx is tan 2 deg within 1e-6.
  - `test_the_near_field_is_clipped_and_keeps_the_fields`: the bounds of `near_field` are inside `NEAR_BOX` (tolerance one cell); its point arrays are exactly `FIELDS`, each float32; the z of every point is the mid-plane.
  - `test_thin_keeps_the_last_sample`: `thin(5818)` has at most 500 indices, strictly rising, first 0, last 5817; `thin(300)` is `arange(300)`.
  - `test_views_need_no_display`: a subprocess with `DISPLAY` and `WAYLAND_DISPLAY` removed from its environment imports `hydrosandbox_cfd.views` and runs `near_field` on the slab; exit code 0. Also `import hydrosandbox_cfd` alone does not put `vtkmodules` in `sys.modules` (subprocess check).
- [ ] **Step 2:** Run `pixi run -e cfd pytest -q cfd/tests/test_views.py`. Expected: FAIL.
- [ ] **Step 3:** Implement `views.py` (PyVista `OpenFOAMReader` on `case.foam`, last time; for a URANS case the last time of the URANS run) and call `write_views` in `run_case` after the post, before `result.json`.
- [ ] **Step 4:** Add to `test_a_coarse_naca_0009_case_runs` (marker `openfoam`): `result.views` names the four files; each exists; `pv.read(field.vtp)` has `FIELDS`; `wall.json` has the keys of `wall_distribution`; `history.json` has at most 500 samples and the last iteration of the run.
- [ ] **Step 5:** Run `pixi run -e cfd pytest -q cfd/tests/test_views.py`, then `pixi run -e cfd test-cfd-run`. Expected: PASS.
- [ ] **Step 6:** Commit.

### Task 7: The task and the command

**Files:**
- Create: `cfd/hydrosandbox_cfd/task.py`, `cfd/hydrosandbox_cfd/__main__.py`, `cfd/tests/test_task.py`
- Modify: `cfd/hydrosandbox_cfd/__init__.py` (public names)

**Interfaces:**
- Consumes: `SectionCase`, `CaseResult`, `run_case`, `Scope` (Task 5); the view files (Task 6).
- Produces: `dataclass(frozen=True) class Local: cores: int = 12; memory_gb: int = 24`; `submit(cases: Sequence[SectionCase], on: Local, work: Path, runner: Callable = run_case) -> Task`; `class Task: work: Path; def wait(self) -> None; def results(self) -> list[CaseResult]` (in the order of the cases; a case with no result raises); `Task.clean() -> None` (in each finished case folder, deletes everything except `result.json` and `views/`); `attach(work: Path) -> Task` (from the folders on disk); `hinge_points(airfoil, hinge, re, *, step_deg: float = 2.0, f: float = 1.0) -> tuple[SectionCase, ...]` (alpha -2, 0, +2 at flap 0; flap -2, +2 at alpha 0); `class Slopes(NamedTuple): dch_f_dalpha: float; dch_f_ddelta: float; ch_f0: float; dcl_dalpha: float; dcl_ddelta: float`; `hinge_slopes(results: Sequence[CaseResult]) -> Slopes` (central differences, per degree). Command: `python -m hydrosandbox_cfd hinge <craft file> <part> --re <Re> [--re ...] --work <folder> [--cores 12]` prints one JSON object (the slopes and the health flags of each case) and exits 1 when a case has no value.

- [ ] **Step 1: Failing tests** in `cfd/tests/test_task.py`, with a fake runner (no OpenFOAM) that writes a `result.json` after a short sleep and counts the runs at the same time:
  - `test_at_most_cores_cases_run_at_once`: 30 cases, `Local(cores=4)` -> the largest count at the same time is 4.
  - `test_a_task_found_again_skips_finished_cases`: submit 5, finish 3 (fake runner raises for the last 2), `attach(work)` and wait with a good runner -> it runs only the 2.
  - `test_a_killed_case_runs_again_from_the_start`: a case folder with `constant/`, `system/`, a time folder and no `result.json` -> the runner is called for it with an empty folder (the old content removed).
  - `test_an_old_key_runs_again`: a `result.json` with another key -> the case runs again.
  - `test_clean_keeps_the_result_and_the_views`: a finished case folder with `constant/`, `system/`, a time folder, `views/` and `result.json` -> after `clean()` only `result.json` and `views/` are left; an unfinished case folder is not touched.
  - `test_hinge_slopes`: synthetic results with `ch_f = -0.18 - 0.007 alpha - 0.011 delta` -> slopes -0.007 and -0.011 within 1e-12, `ch_f0 = -0.18`.
  - `test_the_command_finds_the_part`: `hinge` on `vessels/minipoc/minipoc.py` part `front_foil` with a fake runner gives 5 cases with hinge 0.5948 (abs 1e-4) and the airfoil of the table job of that part; a part with no flap exits 2 with a message that names the part.
- [ ] **Step 2:** Run `pixi run -e cfd pytest -q cfd/tests/test_task.py`. Expected: FAIL.
- [ ] **Step 3:** Implement. The parent scope wraps the whole task; the runner gets a cleared folder for each case it runs.
- [ ] **Step 4:** Run the test file. Expected: PASS.
- [ ] **Step 5:** Commit.

### Task 8: The record

**Files:**
- Create: `scripts/rans_section_cases.py`, `scripts/rans_section_record.py`, `tests/validation/test_rans_section.py`, `tests/validation/data/rans_section/*.json` (kept results), `docs/validation/rans_section.md`
- Modify: `README.md` (one short section: what the CFD package does, how to run `cfd-hinge` and the record)

**Interfaces:**
- Consumes: the package (Tasks 1 to 7), the POC craft and its table (Task 2), `scripts/xfoil_hinge.hinge_sweep`, `hydrosandbox.solver.hinge.hinge_branch_of`, `hydrosandbox.solver.drag_tables.read_branch`, `hydrosandbox.solver.table_jobs.kept_table`.
- Produces: `RECORD_CASES: tuple[SectionCase, ...]` in `scripts/rans_section_cases.py`; the command `pixi run -e cfd python scripts/rans_section_cases.py --work <folder>` runs the missing or old cases and copies each `result.json` to `tests/validation/data/rans_section/<key>.json`; `pixi run -e cfd python scripts/rans_section_record.py` writes the record from the kept results and runs no CFD.

The cases of the record (spec section 6):
1. Verification: NACA 0009 (Toll check coordinates), hinge 0.80, alpha 2, flap 0, Re 1.43e6, f = 1.41421356, 1, 0.70710678, 0.5; radius 60 c at f = 1 for alpha 2 and for flap +2.
2. Validation: NACA 0009, hinges 0.85, 0.80, 0.70, 0.60 (flap chords 0.15, 0.20, 0.30, 0.40), Re 1.43e6, the 5 `hinge_points`.
3. POC front foil (Task 2 table job), Re 1e6 and 3e6; MiniPOC front foil, Re 6e5: the 5 `hinge_points` each.
4. POC Re 1e6, alpha 2, flap 0, f = 1.41421356 and 0.70710678 (with the medium case of item 3: three grids).
5. POC Re 1e6, alpha 0, flap 5 and 10 deg.

- [ ] **Step 1: Failing test** `tests/validation/test_rans_section.py` (default tier, numpy and json only, below 2 s): reads the kept JSON; asserts B1 to B6 of the Bands table; asserts every case of `RECORD_CASES` has a kept result with the current key (the list of keys is written by `rans_section_cases.py` to `tests/validation/data/rans_section/cases.json`, so the test does not import the package).
- [ ] **Step 2:** Implement the two scripts. The record holds, for each check point: the class (converged / settled by URANS / not settled), the value, the steady cycle mean and half amplitude beside the URANS value, the health flags, and two XFOIL columns: (a) the table reading at the RANS `cl`, Reynolds number and flap (`read_branch` on `hinge_branch_of(table)`, with the outside and borrowed causes); (b) a new XFOIL tripped run at the exact point on `section_points` (through `xfoil_hinge.hinge_sweep`). It states that RANS includes wall shear in `ch` and XFOIL `FMOM` does not. Tables: verification, validation with Toll (`grumman1965` 3.3.4.2-II, 3.3.4.3-II values of `tests/solver/test_xfoil_hinge.py`) and XFOIL beside, the owner's sections, the POC grid study, the trailing-edge effect (steady against URANS), the POC flap 5 and 10, cost (wall time, cells, iterations).
- [ ] **Step 3:** The record script also writes `tests/validation/data/rans_section/record.json` (every row of the record, with the XFOIL columns and their causes). Add to `tests/validation/test_rans_section.py`: a table reading outside the Reynolds or flap axis of its table has the cause "outside" in `record.json` (Review Focus 2).
- [ ] **Step 4:** The controller (not the implementer) runs `rans_section_cases.py` as one heavy job in the background (about 45 cases; about 3 h with 12 at once, plus URANS continuations). The implementer writes the scripts and runs them on 2 cases only (`--only` option) to prove the chain.
- [ ] **Step 5:** After the full run: `rans_section_record.py`, then `pixi run pytest -q tests/validation/test_rans_section.py`. A band miss is reported in the record and to Denis, never tuned.
- [ ] **Step 6:** Commit the scripts, the test, the kept JSON, the record and the README section.

### Close

- [ ] Whole tiers one time on the final tree: `pixi run test-all`, `pixi run test-tables`, `pixi run -e cfd test-cfd`, `pixi run -e cfd test-cfd-run`, lint, typecheck, `typecheck-cfd`.
- [ ] Results block in the spec (built, measured, rulings, what waits for Denis); merge only on his word.
