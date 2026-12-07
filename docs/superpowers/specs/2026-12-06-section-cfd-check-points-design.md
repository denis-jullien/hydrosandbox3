# Section CFD, first slice: RANS check points of the flap hinge moment

Date: 2026-12-06. State: approved by Denis on 2026-12-06; amended on 2026-12-07 (section 5.10,
the view files, approved "ok"); built on the branch `section-cfd` and merged to `main` on 2026-12-07
(section 11).
Spike (throwaway, measured): `~/claude-scratch/2026-12-06/rans2d-spike/notes.md`, with its scripts,
cases and figures.

## 1. Intent

Denis's goal (2026-12-06): "an automated way to run the same exact geometry used in openfoam,
using openfoam.com, foamlib. first use would be 2d section, then urans for unsteady response and
cavitation. then full boats with free surface." He said: "start whith steady 2d".

The flap hinge load of the simulator (design `2026-12-06-flap-hinge-load-design.md`) reads its
hinge value from section tables. XFOIL makes these tables (tripped). No check covers a thick
section with a steep aft body, such as the POC and MiniPOC front foils. The hydraulic actuator
work needs a hinge value that we can trust on the POC.

The spike measured this:

- NACA 0009, flap 20 %, Re 1.43e6, against Toll's measured slopes (grumman1965): steady RANS
  gives 0.98 (incidence) and 1.05 (flap). XFOIL tripped gives 1.16 and 1.10.
- On the owner's sections, every RANS slope is 9 % to 16 % smaller than the XFOIL tripped slope,
  and `ch_f` at zero incidence and zero flap is 5 % to 9 % smaller.

Denis chose approach A on 2026-12-06: **check points**, not a table column. A check point is a
RANS case at one incidence, one flap angle and one Reynolds number. Each check point has a
health record. The slice gives a validation record that compares RANS with Toll and with the
XFOIL table values that the simulator reads.

This slice is also the first part of the CFD capability. Its case and runner shape must carry
the later steps (URANS, cavitation, full boats) without a rewrite.

## 2. Goals

- **G1. One call from a section to the coefficients.** Input: an `hs.Airfoil`, the hinge, the
  flap angle, the incidence and the Reynolds number. Output: `cl`, `cd`, `cm` (c/4), `ch` and
  `ch_f`, with a health record. The chain has no hand step.
- **G2. The same exact geometry as the table.** The CFD case uses the coordinates that XFOIL
  gets for the same flap angle, and the same hinge point (section 5.1).
- **G3. Checks on each case, with flags.** A value never goes out without its health (section
  5.6).
- **G4. The resource / case / task shape** (decision of 2026-11-19, memory "CFD compute,
  Inductiva style"). This slice has a local runner only.
- **G5. The validation record** `docs/validation/rans_section.md` (section 6).

## 3. Non-goals and anti-goals

Non-goals of this slice:

- No hinge column from RANS in the section tables, and no change of the hinge values that the
  simulator reads (approach B, not chosen).
- No scale factor on the XFOIL table (approach C, not chosen: a calibration from one thin
  section is not physics from a source).
- No drag from CFD for any use. `cd` does not converge with the grid (+0.9 % for each
  refinement step; cause not found). The record gives `cd` with the flag "not verified".
- No cloud runner. The interface keeps the shape (`on=`), the runner is local.
- No URANS as a product feature, no cavitation, no free surface, no 3-D. URANS runs only as the
  continuation of a steady case that does not settle (section 5.4).
- No transition model. Fully turbulent k-omega SST stands for the tripped setting of the tables
  (ruling R9 of the hinge load). The spike's `kOmegaSSTLM` runs did not converge and gave an
  incidence slope with the opposite sign to XFOIL free.
- No drawing on the server: no window, no picture, no ParaView. PyVista only computes the view
  files (section 5.10). The studio page that shows them is a later slice.

Anti-goals (a failure even if the code works):

- A number with no health record, or a failed check with no flag.
- A CFD geometry that is not the table geometry: a closed trailing edge, a smoothed section, a
  different hinge point.
- Settings tuned until RANS agrees with XFOIL or with Toll. Bands are hard: a miss is reported.
- A default test tier that gets longer.

## 4. Approaches

| | What it gives | Cost on this machine | Chosen |
|---|---|---|---|
| A. Check points and a validation record | About 5 cases for each section and Reynolds number (incidence -2, 0, +2 at flap 0; flap -2, +2 at incidence 0), the hinge slopes, the health flags | About 1 h for each section and Reynolds number | Yes (Denis) |
| B. A RANS hinge column in the tables | A full table: the MiniPOC flap table is 6 x 4 x 73 = 1 752 points | About 90 h; about 15 h for the attached range only; steady RANS does not converge past stall | No |
| C. Scale the XFOIL table by the RANS / XFOIL ratio | A changed table | Small | No: not physics from a source |

Mesher (measured in the spike):

| | Result | Chosen |
|---|---|---|
| Structured C-grid that our code writes as a `blockMeshDict` | `ch_f` of the three finest grids within 0.14 %; exact mirror; 2 s to mesh | Yes |
| gmsh, boundary-layer field and triangles | `ch` moves away with refinement: -8 %, -13 %, -19 % | No |
| snappyHexMesh | Not for a 2-D section with a resolved boundary layer; kept for full boats | No |

OpenFOAM version: openfoam.com v2412 from conda-forge. v2606 needs the apt repository or docker,
and both need sudo, which Denis cannot use now. A later move to v2606 changes only the
environment.

## 5. Design

### 5.1 The geometry

- The coordinates of a case are the coordinates of `flap_shape(airfoil, hinge, flap_rad)` of the
  table maker (`scripts/make_tables.py`): aerosandbox `add_control_surface`, a positive flap
  angle moves the trailing edge toward the lower side.
- The hinge point is `(hinge, camber(hinge))` of the section at flap 0, as in `_hinge_sweep`.
- One function gives the shape to the two callers (the table maker and the CFD package). A test
  proves that the CFD case gets the same coordinates as the XFOIL sweep, to the last digit.
- The mesher puts a vertex at `x = hinge` on each side. The flap patch is all the wall faces aft
  of `x = hinge`, on the two sides, and the blunt base.
- The trailing edge stays as the section has it (blunt). The CFD tool does not close it.

### 5.2 The mesh

The structured C-grid of the spike (`scripts/mesh_block.py`), rewritten for the package:

- 13 blocks: four wall segments (upper aft, upper fore, lower fore, lower aft), each with an
  inner and an outer block; upper and lower wake blocks; a base block.
- Each block edge is a `polyLine`. The wall edge goes through the section points. Each edge has
  a per-cell grading, so the code places every edge point and `blockMesh` only interpolates
  inside the blocks.
- Wall sizes: `h = f * min(hmax, hLE + g|s - sLE|, hTE + g s_TE, hH + g|s - sH|)`, with
  hLE = 6e-4 c, hTE = min(6e-4 c, base / 20), hH = 1e-3 c, hmax = 4e-3 c, g = 0.1 (Denis,
  2026-12-06: every case has a resolved base). The base block has its cells across the base
  sized from the same rule.
- First cell height 2.16e-5 c at Re 1.43e6, scaled as `Re^-0.9`. Growth 1.162, 82 cells normal
  to the wall, 43 of them in the inner layer to 0.085 c.
- Smoothed wall normals near the hinge (Gaussian, sigma 0.03 c). A test for folded quads runs
  before `blockMesh`.
- The base block runs downstream to the outlet as a strip that widens.
- Far field: a semicircle of radius 30 c about the trailing edge, and straight lines to the
  outlet at 30 c aft of the trailing edge.
- One factor `f` refines all sizes. `f = 1` is the medium grid (about 60 000 cells).
- A mirror section gives a mirror mesh.

### 5.3 The solver settings

The settings of the spike (`notes.md`, section 3), unchanged:

- `simpleFoam`, SIMPLEC, relaxation U 0.9, k 0.7, omega 0.7.
- `kOmegaSST`, fully turbulent, `decayControl yes`. Inlet Tu 0.1 %, nut/nu 1.
- `bounded Gauss linearUpwind` for U, k and omega; `cellLimited Gauss linear 1` gradients.
- Wall: `kqRWallFunction`, `omegaWallFunction` (blended), `nutUSpaldingWallFunction`.
- Far field: `freestreamVelocity` and `freestreamPressure`; the incidence is the inflow
  direction, the mesh does not turn.
- Front and back `empty`, one cell deep.

### 5.4 The run and its stop

- A watcher reads the force output during the run. It stops the solver with `stopAt noWriteNow`
  (written with foamlib) when the convergence class is known.
  (Ruling R13, 2026-12-07, maker 2: the class is judged at fixed checkpoints, steady every 100 iterations and URANS every 0.01 c/U, and the output is cut at the checkpoint of the stop, so the stop does not depend on the poll; was `stopAt writeNow`.)
- Convergence classes:
  - **converged**: over the last 500 iterations, the span of `cl`, `cd`, `cm` and `ch_f` is
    below 1e-5, and each initial residual is 4 orders or more below its maximum in the first
    20 iterations.
  - **settled by URANS**: the steady run does not meet the rule (a limit cycle, or the limit of
    iterations). The runner continues the case with URANS (`pimpleFoam`, backward, dt 2e-4 c/U,
    PCG/DIC for p) from the last steady fields. The value is the time mean over the last window
    of 0.1 c/U, when the means of the last two windows of 0.1 c/U differ by less than 0.1 % in
    each coefficient (Denis, 2026-12-06). The record gives the oscillation (peak to peak) of the
    last window and, if found, its period.
  - **not settled**: the URANS run reaches its time limit and the window rule fails. No value is
    given; the record shows the case and its history.
- The steady cycle mean and its half amplitude are always written in the record beside the URANS
  value, so that the difference stays visible.
- Each OpenFOAM process runs in its own `systemd-run --user --scope -p MemoryMax=8G
  -p MemorySwapMax=0`, inside one parent scope with a total cap (section 9). One core for each case; the runner runs at most 12 cases at the same
  time. (The spike measured the best output with one core for each case.)

**The next maker version.** These changes alter the content or the key of a kept result, so
they wait for the next `MAKER_VERSION` change (and a full record run):
- The base rule of the wall faces (`post.py`, `abs(n_x) > 0.9`) also takes nose faces (10 of 36:
  measured on `cfd/tests/data/n0_a2_f1`): the y+ check and the `wall.json` side labels near the
  nose are wrong; `ch`, `ch_own` and B5 are not affected (final review I6; stated in the
  record).
- The aerosandbox version in the CFD key (the flapped geometry comes from aerosandbox).
- The OpenFOAM build id in the key, and the record label against the key name.
- An optional `overrun_steps` field (the steps after the stop checkpoint, ruling R13).

### 5.5 The coefficients

- From the raw totals of two `forces` objects (not `forceCoeffs`): the whole section about
  (0.25 c, 0), and the flap patch about the hinge point. U = 1, c = 1, rho = 1.
- `cl`, `cd` from the inflow direction; `cm` about c/4, nose up positive.
- `ch` is positive when it pushes the trailing edge toward the lower side (toward a positive
  flap angle), divided by `1/2 rho U^2 c^2`. This is the sign of `SectionTable.ch` and of
  `hs.FlapLoad`. `ch_f = ch / (1 - hinge)^2`.
- RANS includes the wall shear in `ch`. XFOIL `FMOM` uses the pressure only. The record states
  this difference.

### 5.6 The checks (the health record)

1. `checkMesh` passes; the fold test passes.
2. The convergence class, the iteration count, the residual drops, and the half amplitude of
   each coefficient.
3. y+: the mean on the walls below 1, and the maximum below 2 on the wall faces that are not at
   the trailing-edge corner. The base y+ is given apart.
4. A second hinge moment: our own integration of the pressure and the wall shear aft of the
   hinge. It must agree with the `forces` value (the spike measured 0.02 % to 0.03 %).
5. For a symmetric section: the mirror check (opposite incidence and opposite flap give opposite
   values).
6. Separation flags on the flap: reversed wall shear, and "near separation" (cf below 5e-4)
   with the x where it starts.
7. `cd` always has the flag "not verified" in this slice.

### 5.7 The blunt trailing edge

On the NACA 0009, a fine base (first cell 1e-4 c) makes the base shed vortices. The steady
solver then does not converge. The URANS time mean of `ch_f` is +5.4 % (incidence 2 deg) and
-1.2 % (flap 2 deg) from the steady value on the standard grid, where the coarser base damps the
shedding. The POC and MiniPOC bases are 2 to 5 times thicker.

The URANS check with a resolved base (first cell base/20: 2e-4 c on the POC, 5e-4 c on the
MiniPOC), incidence 2 deg, flap 0, was measured on 2026-12-06
(`runs/u_p1_d0_a2_te`, `runs/u_mp_d0_a2_te` of the spike):

| section, Re | steady, standard grid (cycle mean) | URANS time mean | change | oscillation at the end |
|---|---|---|---|---|
| POC, 1e6 (t = 0.1 to 0.5 c/U) | -0.19191 | -0.19104 to -0.19076 (windows of 0.1) | -0.5 % to -0.6 % | ptp 2.7e-5, falls with time |
| MiniPOC, 6e5 (t = 0.1 to 1.0 c/U) | -0.24587 | -0.24548 to -0.24555 | -0.13 % | ptp 5e-6, falls with time |

- No sustained shedding on either section: the time-accurate run settles. So the steady limit
  cycles of these two cases are not base shedding. Their cycle means are within 0.6 % of the
  settled URANS value.
- The POC URANS mean still drifts slowly (2.8e-4 over 0.3 c/U).
- One case per section only (incidence 2, flap 0). Flap 5 and 10 deg, with more load on the
  flap, are not measured.

How the record treats the trailing edge and the limit cycles: section 8. The slice keeps a URANS
continuation of a steady case (`pimpleFoam`, backward, PCG/DIC for p) for this check.

### 5.8 The interface

A separate package, as the simulator design (section 5) asks: `hydrosandbox-cfd` in `cfd/`, the
same layout as `studio/server`. It uses the public interface of `hydrosandbox` only. No file of
`src/` imports it (`tests/test_import_boundary.py`).

The shape (names are the builder's; the shape is not):

```python
import hydrosandbox as hs
import hydrosandbox_cfd as cfd

points = cfd.hinge_points(airfoil, hinge=0.6486, re=1e6)      # the 5 cases of the slopes
task = cfd.submit(points, on=cfd.Local(cores=12), work=folder) # resource / case / task
task.wait()
results = task.results()             # one record for each case: coefficients and health
slopes = cfd.hinge_slopes(results)   # d ch_f / d alpha, d ch_f / d delta, ch_f(0, 0)
```

- A case is a value (frozen): section, hinge, flap, incidence, Reynolds number, grid factor,
  domain radius, settings. Its key is made from these values.
- A task owns the case folders in `work` (about 20 MB each, outside the repository). The result
  records are small JSON files. The case folders can be deleted after the run.
- A command runs the check points of a part of a craft file, for example
  `pixi run -e cfd cfd-hinge <craft file> <part> --re 1e6`.

### 5.9 The environment

- A pixi feature `cfd`: `openfoam = "2412.*"` and `foamlib` from conda-forge. A pixi lock with
  Python 3.14 solves (checked 2026-12-06).
- The shape function needs aerosandbox (section 5.1): the `cfd` environment also includes the
  `tables` feature.
- No scipy (the rule of this repository). The spike used scipy in two scripts; the package uses
  numpy.
- Parallel runs of one case need `mpirun -genv LD_PRELOAD $CONDA_PREFIX/lib/mpich-3.3/libPstream.so`
  (the conda package has a wrong RPATH). This slice runs one core for each case and does not
  need it.
- PyVista from conda-forge in the feature `cfd` (section 5.10). A probe on 2026-12-07 solved
  Python 3.14, `openfoam 2412`, `foamlib 1.10.7`, `pyvista 0.49.3` and `vtk-base 9.6.2` in one
  environment.

### 5.10 The view files (amendment of 2026-12-07)

Denis, 2026-12-07: he wants a simple post-processing that is the same for each case ("i want to
use pyvista and have a simple predernimined postprocessing displayed"), and "studio stays
view/inspector": the case setup stays in Python (craft file and `cfd.submit`), the studio only
shows. He pointed at trame, VTK.wasm and dicehub; the dicehub "Ship hydro (OpenFOAM)" page (steps
panel, property panel, objects tree, "colour by" toolbar) is close to the look he wants.

Approaches considered:

| | What it gives | Against | Chosen |
|---|---|---|---|
| A. PyVista computes the view files on the server; the studio draws them with vtk.js | One fixed set for each case; no drawing on the server; the studio keeps its look; vtk.js reads `.vtp` and has colour maps and scale bars | vtk.js beside three.js in the page | Yes |
| B. A trame app (Python UI, Vue) | Open-ended post-processing with live VTK filters, almost no code | A second GUI in Vue, apart from the Svelte studio | No (it can open the same files later, for the large 3-D cases) |
| C. Three.js draws the files | One 3-D engine in the page | Colour maps, scale bars and the file reader written by hand | No |
| D. PyVista pictures or a PyVista window | No studio work | Not in the studio; the tools open no window (headless rule) | No |

VTK.wasm (Kitware, October 2024) draws real VTK in the browser, but the post shows it only through
trame (`trame-vtklocal`) and names no package for a plain web page. The view files of approach A
are plain `.vtp` and JSON, so a later change of the drawing library does not change them.

**Part 1, in this slice (the CFD package).** After each case, before `result.json`, the package
writes the folder `views/` in the case folder. PyVista reads the case with its OpenFOAM reader and
only computes:

- `views/field.vtp`: the mid-plane of the cells in the box x from -1 c to 3 c, y from -1.5 c to
  1.5 c, with the point fields U, p, k, omega and nut (float32).
- `views/streamlines.vtp`: streamlines from 31 seeds on a line 0.4 c ahead of the leading edge,
  across the section (-0.12 c to 0.18 c), forward, at most 3 c long.
- `views/wall.json`: x, y, side (upper, lower, base), Cp and cf (signed: negative is reversed
  flow) along the wall, and the x where reversed flow and near-separation start (section 5.6).
- `views/history.json`: `cl`, `cd`, `cm`, `ch_f` and the residuals over the iterations, thinned
  to at most 500 samples (the last one kept), with the window that gave the value; for a URANS
  case also the time series, thinned the same way.

The probe of 2026-12-07 on the spike case `p1_d0_a2` (POC, Re 1e6, 60 376 cells) read, sliced
and traced the streamlines in 2.5 s with no display (`DISPLAY` and `WAYLAND_DISPLAY` unset);
`field.vtp` of the near field was 4.0 MB. The view files stay in the work folder; the repository
keeps only the JSON results (45 cases x 4 MB is too large for the repository).

**Part 2, a later slice with its own design (the studio).** A CFD-case page, read only, in the
look of the dicehub page: a steps panel (geometry, mesh, settings, run state, result, each with
its health flag, from `result.json`), an objects tree (patches, fields, streamlines, wall plots),
a toolbar with "colour by" and the representation, the view drawn by vtk.js, and the Cp, cf and
history plots. It reads only the files of part 1.

## 6. The validation record

`docs/validation/rans_section.md`, made again by one script:

1. **Verification, NACA 0009**, incidence 2 deg, Re 1.43e6: four grids (f = 1.41, 1, 0.71,
   0.5), the observed order and the Richardson value of `cl`, the spread of `ch_f`; domain
   radius 30 c against 60 c.
2. **Validation, NACA 0009 against Toll** (incidence and flap slopes of `ch_f`), with XFOIL
   tripped beside it. The band is proposed in the plan and approved by Denis with the plan
   (simulator design, section 13).
3. **POC front foil** at Re 1e6 and 3e6, **MiniPOC front foil** at Re 6e5: the check points,
   the slopes and `ch_f(0, 0)`, beside the two XFOIL columns of section 9. The POC comes from a
   new craft file `vessels/poc/` (section 8).
4. **A grid study on one POC case** (three grids), which the spike did not do.
5. **The trailing-edge effect**: for each case settled by URANS, the steady cycle mean beside
   the URANS mean (section 5.4).
6. **POC at flap 5 deg and 10 deg**, incidence 0: where the steady solution stops, with its
   separation flags.

## 7. Tests

- Fast unit tests in `cfd/tests/`, tier `test-cfd` (each well below 10 s, no OpenFOAM run;
  section 9): the geometry is the table geometry;
  the vertex at the hinge; the fold test; the mirror mesh; the cell count scales with `f`; the
  case files that foamlib writes; the coefficients and the second hinge moment from a small
  stored force file; the convergence classes on stored histories.
- The view files: fast tests on small synthetic PyVista grids (no OpenFOAM); the slow test
  below also checks that the four view files of a real case are written and read back.
- One slow test that runs OpenFOAM on a coarse NACA 0009 case (about 3 min), in its own task
  `test-cfd-run`, by hand only, never in `test-all` (Denis, 2026-12-06).

## 8. Decisions of Denis (2026-12-06)

- **Approach A**: check points and a validation record (section 4).
- **A case that does not settle**: every case has a resolved base; a steady case that does not
  meet the rule goes on with URANS, and the record gives its settled time mean (section 5.4).
- **The POC**: a craft file `vessels/poc/` with the front foil only, in this slice: the section
  `260617_lowermain_front_B.foil`, the planform, the four flap elements
  (`WingOBPort`, `WingIBPort`, `WingIBStbd`, `WingOBStbd`), the hinge 0.6486, and a placeholder
  body (as the test crafts of the TR-688 tails). Its source is the Gomboc project
  `~/chGit/poc_sim/GombocRoot/` (read only). The rest of the POC (aft foil, hull, mass,
  actuators) comes later in its own design. The flap travel and the Reynolds range of its
  table come from the Gomboc project; where the project does not give them, the builder stops
  and asks.
- **The slow test**: a by-hand tier, never in `test-all` (section 7).

## 8b. Decisions of Denis (2026-12-07)

- **The view files** (section 5.10): PyVista computes a fixed set for each case, with no
  drawing on the server; the studio shows them later.
- **"studio stays view/inspector"**: no case setup in the studio; the setup stays in Python.
- **Two parts**: the view files in this slice; the studio CFD-case page in a later slice with
  its own design.

## 9. Calls made after the builder check (my calls, for Denis to check)

- **Two XFOIL columns beside each check point.** (a) The reading of the kept XFOIL table at the
  same incidence, flap and Reynolds number, interpolated as the simulator reads it: this is the
  value the simulator uses. (b) A new XFOIL tripped run at the exact point, on the same
  coordinates: this compares the two methods on one geometry. The test of G2 compares the
  coordinates of (b) with the CFD case. XFOIL runs only through `scripts/xfoil_hinge.py`.
- **Kept results.** The CFD result records (small JSON) are kept in the repository under
  `tests/validation/data/rans_section/`. Each record has a key made from the case values, the
  maker version of the CFD package and the OpenFOAM version. The record script reads the kept
  results and runs no CFD. A second command runs the cases that are missing or have an old key.
- **Tasks on disk.** Each case folder holds its state and its result. A task found again from its
  work folder skips the finished cases and runs the others. The local runner stays inside the
  calling process (no detached service in this slice); the state on disk is the part that a
  cloud runner needs later.
- **Memory.** One parent scope for all cases of a task, with one total cap (24 GB), and a cap of
  8 GB on each OpenFOAM process inside it. The spike's cases used well below 1 GB each.
- **Test tiers.** The tests of the CFD package need aerosandbox and foamlib, which the default
  environment does not have and `tests/` must not import. So they live in `cfd/tests/` and run
  in a `cfd` tier: `test-cfd` (fast, no OpenFOAM run, seconds) by hand, as `test-tables`. The
  daily tier gets one change only: the import-boundary test also forbids `hydrosandbox_cfd` in
  `src/`.

## 10. Left to the builder

- The names of the package, the functions and the command.
- The file layout of the package.
- Where the shared shape function lives, so that the table maker and the CFD package call the
  same code.
- The plot files of the record, if any.

## 11. Results of the build (2026-12-07)

Built on the branch `section-cfd` (base `main` d0d0ef1), in 8 tasks, one later fix (R13) and one
final fix wave. Merged to `main` on 2026-12-07 (Denis: "ok, do both and merge"). The record is `docs/validation/rans_section.md`.

### Measured

- The full record: 44 cases of 44 kept, 0 failed, 7.6 h with 12 cases at a time. 23 of the 25
  NACA 0009 cases shed at the base and settle by URANS. The POC cases converge or settle by URANS.
- The bands (approved 2026-12-07):

  | Band | Result | Measured |
  |---|---|---|
  | B1 flap slope against Toll, 10 % | pass | 7.2, 3.4, 1.6, 0.8 % (flap chords 0.15 to 0.40) |
  | B2 incidence slope against Toll, 15 % | pass | 0.05 to 4.2 % |
  | B3 grid spread, 1 % | miss | 2.47 %; f = 1 settles by URANS, f = 0.71 and 0.5 converge steady |
  | B4 radius 30 c against 60 c, 2 % | pass | 0.17 %, 0.08 % |
  | B5 second hinge moment, 0.1 % | miss, 5 of 44 | NACA cases with ch near 0; absolute differences 3.3e-8 to 1.5e-7 |
  | B6 mirror pairs, 1e-5 | miss, 10 checks | cl 1.5e-5 to 4.1e-5, ch_f to 8.9e-5 |

- The misses are reported, not tuned. The default tier holds them as 16 strict expected
  failures (R16).
- One case, run three times before R13 (NACA 0009, hinge 0.8, alpha 2, f 1.41): URANS ch_f
  -0.0094344, -0.0093158, -0.0093368. The steady cycle means agree to 1e-10. Two runs continued
  to 2.0 c/U keep two levels 1.4 % apart (cl 0.06 %), and the gap does not close. After R13 the
  same case gives one value (-0.0094319) with polls of 5 s and 20 s. The 1.4 % was measured on
  this one case only.
- The whole tiers on the final tree: lint and both typechecks 0 errors; `test-all` 3210 passed,
  18 xfailed (11 min 24 s); `test-tables` 35 passed; `test-cfd` 88 passed (9.7 s);
  `test-cfd-run` 1 passed (5 min 24 s).

### Rulings made during the build (for Denis to check)

- R1: `test_wall_distribution` checks `cf > 0` only for 0.02 < x < 0.95 (the stagnation point
  at alpha 2). If wrong: a weaker test near the nose.
- R2: the OpenFOAM test runs with `urans_limit = 0` and expects "not settled". The spike's
  "converged" used the old trailing-edge cell. If wrong: the test checks less of the URANS path.
- R3: checkMesh failures are health flags, never a refusal. If wrong: a bad mesh runs and is
  only flagged.
- R4: the POC flap spans are the whole two elements of each flap. The stops in the project file
  are not consistent. If wrong: the flap span and the hinge load per flap change; the 2-D
  section does not.
- R5: the POC speed range is 4 to 35 kt, with 20 kt as the reference. If wrong: a wider table
  than needed.
- R6: the POC beam is version B, the one Denis named. If wrong: the positions of beam C.
- R7, R8, R10: three test values of the brief were corrected to the measured or formula values.
  If wrong: none.
- R9: the lower side of the mesh is built as an exact mirror. This moves 7 to 9 MiniPOC wall
  points near the nose by up to 2.3e-3 c. If wrong: MiniPOC values differ a little from the
  spike.
- C1: `urans_limit` is a case field and part of the key.
- C5: the view files are made in a child process, because a VTK crash would lose the case.
- C7: the fast tests use a fake systemd scope.
- R12: `submit` writes the manifest; `wait()` runs the cases and blocks. If wrong: an API change
  later.
- R13: the stop of each phase depends on the case only: fixed checkpoints, stop at the first
  checkpoint that fires, output cut at that point; MAKER_VERSION 2. If wrong: one fix round.
- R14: the record carries the three-run measurement and says that B3 and B4 cannot be judged
  below that spread on the shedding NACA cases.
- R15: the final fix wave waited for the record run.
- R16 (provisional): a measured band miss is a strict expected failure per check, with its value.
  If wrong: a small test change.
- R17: five minor findings of the last review are parked (see "Open").

### Decided by Denis (2026-12-07, "ok as recomanded")

1. The start-state spread: it is a stated uncertainty of the shedding cases (1.4 % in ch_f,
   measured on one case). No more compute for it now. If it matters later, run each shedding
   case from 3 starts and report the mean and the spread (about 3 times the URANS time).
2. B3, B5 and B6 stay as approved. The misses stay as strict expected failures, one per check
   (R16 confirmed).
3. B5 stays relative (no absolute floor): a floor chosen after the data is tuning.
4. Done before the merge: the record and two test notes say that the 1.4 % was measured on one
   case; the POC and MiniPOC XFOIL stores moved to `~/claude-scratch/stores/xfoil/` (`poc`,
   `minipoc`).

### Still open

1. R4, R5, R6 (POC project readings): Denis checks them when he next has the POC `.bic` files
   open. They change the 3-D flap span and load only, not the 2-D sections.
2. Parked minors, fixed on 2026-12-07 (Denis: "do the small fixes"): the solvers and the view
   child start in their own session, so a Ctrl-C in the terminal goes to Python only and the
   task marks the cut cases; the reason of a failed case writes the home folder as `~`
   (`error.txt` keeps the full text); a test checks the hand-written numbers and classes of
   the notes of the reported misses against the kept results. Not fixed: commit da299ea is red
   alone (history; only a bisect sees it).
3. For the next MAKER_VERSION: the nose faces counted as base faces (y+ and the wall side labels
   near the nose), the aerosandbox version and the OpenFOAM build id in the key, and
   `overrun_steps`.
