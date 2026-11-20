# Stage 1b: Importers (MiniPOC, kitefoil) and the Position Gate — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Bring two real craft into the vessel definition of stage 1a: the MiniPOC from its `.foil` files and the kitefoil from its STEP file. Each one passes the build gates, which now include the distance to its source surface, and shows in ParaView.

**Architecture:** The lattice and the loft get one station rule that is right for a part that bends and for a part whose sections differ. A position gate in the core (numpy only) reads an import report that an importer writes. Two importers write that report: a reader of Gomboc `.foil` files (numpy only) and a CAD session that cuts a STEP solid with planes (the only module that imports a CAD kernel). Each craft is a definition script, its source files and a saved project in `vessels/<name>/`.

**Tech Stack:** Python 3.14, numpy (core), pixi, pytest, basedpyright, ruff, `python-gmsh` from conda-forge (gmsh 4.15.2, OpenCascade 8.0.1) for the CAD session only, ParaView `pvpython` for pictures.

**Spec:** `docs/superpowers/specs/2026-11-19-simulator-design.md` (sections 7, 8, 13, 14 row 1, 15, 18).

**Facts this plan stands on (read them when a task names them):**
- Recon of the inputs: `~/claude-scratch/2026-11-20/plan1b-recon/inputs.md` (the `.foil` format, `physical.py`, the STEP file, the earlier CAD code, the defect list).
- CAD kernel spike: `~/claude-scratch/2026-11-20/cad-spike/SPIKE-REPORT.md` and its scripts (calls that work, the traps).
- Stage 1a ledger and reviews: `~/claude-scratch/2026-11-20/stage1a-sdd/` (`progress.md`, `final-review.md`, `fix-wave-rereview.md`).
- Prototype of the station rule of Task 1 (numbers checked): `~/claude-scratch/2026-11-20/plan1b-recon/mitre.py` and the block "Station rule" below.

## Global Constraints

- Body axes are x forward, y starboard, z down. SI units. Angles in radians. A field name carries its unit.
- Every located part gives its coordinates in body axes at zero joint angles. The frame tree moves a part; it does not place it.
- A joint angle is positive by the right-hand rule about its declared axis.
- No string and no array position is a public key. Keys are handles made by parts.
- No global state. No module-level mutable object in `src/hydrosandbox`.
- Core dependency: `numpy` only. Only `src/hydrosandbox/cad/kernel.py` imports `gmsh`. No other module of `src/hydrosandbox` imports `gmsh`, `scipy`, `warp`, `jax`, `casadi`, `aerosandbox`, `cadquery`, `OCP`, `rclpy`, `fcs_poc_pycontrol`, `fcs_vessels`, `vtk`, `pyvista`.
- pixi only; one `pixi.lock`; Python 3.14. `pixi run test`, `pixi run typecheck` and `pixi run lint` pass before each commit.
- The default test run (`pixi run test`) stays under one minute. A test that needs more than a few seconds of CAD kernel time has the marker `cad_slow` and runs with `pixi run test-cad`.
- Errors carry data and text, and name the file and line where the object was declared. A user error at the `hs` command gives exit code 2 and no traceback.
- Tests use tolerances. No digest and no bitwise pin of a numeric array.
- A mesh gate reports; it never repairs the mesh. A number of a mesh guard that has no source in the corpus is a module constant with a comment "first setting of a mesh guard, not physics".
- No physics, coefficient or threshold without a source in the corpus (`/home/denis/myGit/marine-alexandria/corpus/`). A value copied from the old plant keeps its source file and line in a comment, and the word "assumed" where the old plant says so.
- A number that this plan gives as "expected" is a measured or computed value with its source. If your result differs by more than the stated tolerance, stop and report the two numbers. Do not change the expected number or the rule to make a test pass.
- Refactors delete the old name and move every caller in the same commit. No alias, no shim.
- Comments, docstrings and documents in simple, direct technical English. Short sentences.
- Commits: one line, a short subject plus the load-bearing facts and numbers. No body, no co-author line.
- Do not edit `docs/superpowers/`, `references/`, `CLAUDE.md`, `.claude/`, `.trail/`.
- Look at each mesh: each task that makes a mesh of a craft writes its pictures to `~/claude-scratch/<date>/stage1b-pictures/<craft>/`, opens them, and says in the task report what they show.

## Review Focus

Inputs that the spec implies and that are most likely to bite a person who uses the importers. Each has its test in the task named.

1. A STEP file whose declared unit is not the unit the user gave (inch, metre against millimetre): the session refuses it and names both units (Task 6).
2. A re-export of the CAD file with the solids in another order, or a changed solid: the binding finds each solid by its measured size and refuses a solid that does not match, by name (Task 7).
3. A cut that gives no loop or more than one loop (a station past the tip, a station in the top plate of the mast, a station through a hole): an error that names the part and the station, never a wrong section (Task 6).
4. A map from CAD axes to body axes that is a reflection (one axis sign wrong): refused at the session, because a mirrored craft passes every shape check (Task 6).
5. A vessel whose imported part was edited after the import, so that the stored distance to the source is stale: the position gate fails with the word "stale" and the name of the part (Task 3).
6. A `.foil` file of a version or with a spline form that the reader does not know: refused with the key and the value, never read with a guessed rule (Task 4).

## File Structure

```
src/hydrosandbox/mesh/stations.py          station frames, mitre, ruled surface (new; from lattice.py)
src/hydrosandbox/mesh/lattice.py           uses stations.py
src/hydrosandbox/mesh/loft.py              uses stations.py
src/hydrosandbox/mesh/position.py          distance of points to triangles; the source_position gate
src/hydrosandbox/project/import_report.py  ImportReport, PartDeviation, SourceFile (documents)
src/hydrosandbox/project/project.py        Project holds an optional import report
src/hydrosandbox/importers/__init__.py
src/hydrosandbox/importers/gomboc.py       reader of .foil files, clamped B-splines (numpy only)
src/hydrosandbox/cad/__init__.py           public names of the CAD session
src/hydrosandbox/cad/kernel.py             the only file that imports gmsh
src/hydrosandbox/cad/session.py            CadSession, SolidInfo, SectionCut, AxesMap
src/hydrosandbox/cad/binding.py            Binding document: choices, apply, deviation
vessels/minipoc/assets/                    .foil files, articulation.json, positions.json (copies)
vessels/minipoc/define.py                  the MiniPOC as a vessel, with sources
vessels/minipoc/project/                   vessel.json, mesh_plan.json, import_report.json
vessels/kitefoil/assets/                   the STEP file (copy)
vessels/kitefoil/define.py                 binding choices and the vessel
vessels/kitefoil/project/                  vessel.json, mesh_plan.json, cad_binding.json, import_report.json
tests/mesh/test_stations.py, tests/mesh/test_position.py
tests/importers/test_gomboc.py, tests/importers/data/
tests/cad/test_kernel.py, tests/cad/test_binding.py
tests/vessels/test_minipoc.py, tests/vessels/test_kitefoil.py
```

## Station rule (Task 1 builds it; the CAD session of Task 6 cuts by it)

For a part with sections k = 0 .. n-1: leading edge `E_k`, chord `ch_k`, twist `tw_k`, airfoil `A_k`. `X` is the body x axis (1, 0, 0).

- Lateral direction of segment k: `l_k = unit(d_k - (d_k . X) X)`, with `d_k = E_{k+1} - E_k`. A segment along x has no lateral direction: refused.
- Lateral direction of station k: `m_0 = l_0`, `m_{n-1} = l_{n-2}`, else `m_k = unit(l_{k-1} + l_k)`. The section plane of station k holds `X` and is normal to `m_k`.
- In-plane normal of station k: `u0_k = (-X) x m_k` (unit; the upper side of an untwisted section).
- Mitre scale: `sigma_k = 1 / (m_k . l)` with `l` one of the two segments at the station (both give the same value); 1 at an end station and at a station with no bend.
- Shear: `kappa_k` = the mean, over the segments j at the station, of `[(n_j . m_k) / (l_j . m_k)] * (d_j . X) / |d_j - (d_j . X) X|`, with `n_j = unit(-X x l_j)`; 0 at an end station and at a station with no bend. It moves a section point along x in proportion to its height, so that each side of a swept bend keeps its own section.
- Twist first: the section is turned by the twist in its own axes, `a = x cos(tw_k) + y sin(tw_k)`, `b = y cos(tw_k) - x sin(tw_k)`, with `(x, y)` in the unit-chord axes of the airfoil: `y = camber(x)` for the mean surface, `y = surface(x, side)` for the loft.
- Station curve: `P_k(x, y) = E_k + ch_k [ a (-X) + b (sigma_k u0_k - kappa_k X) ]`. With no bend this is `E_k + ch_k (x c_k + y u_k)`, with `c_k = -X cos(tw_k) + (m_k x -X) sin(tw_k)` and `u_k = c_k x m_k`: the chord turned by the twist in the section plane, right-hand about `m_k`.
- The twist of a station at a bend is the twist of each of the two sides in its own streamwise plane.
- When the rule is exact. Take a side of a bend with the same chord, twist and airfoil at its two stations. The rule makes that side the prism of its own section when the two sides of the bend mirror each other in the section plane of the station: the root of a V foil, with sweep and twist; any bend of an unswept part. When the two sides are swept the same way along the span (a swept wing that goes on into a swept winglet, a swept wing with a dihedral kink), one flat station curve cannot serve both sides. The mean shear is used, and a point of each side is moved along x, from the prism of its section, by `0.5 tan(bend / 2) |tan(sweep_in) + tan(sweep_out)| |b|max` of the chord, with the sweeps signed along the span; its distance normal to the side is that move times cos(sweep). The normal distance is 0 for mirrored sweeps; 4.3e-3 chord for a 10 degree kink of a wing swept 30 degrees; 4.9e-2 chord for a 90 degree corner with both sides swept 30 degrees (NACA 4412; the move along x there is 5.7e-2 chord). With taper the side is a ruled surface, not a prism, and the same comparison gives 4e-3 chord for a taper of 2 to 1 on a 30 degree V.
- An imported part has no such error at its stations: the importer stores each cut with the inverse of this rule (the height divided by `sigma`, the shear taken out), so the loft gives the cut back at every station, whatever the sweep. The error above is about a part that a person writes with nominal airfoils.
- Between two stations the surface is the straight line between the two station curves, point to point: `(1 - t) P_k + t P_{k+1}`, with `t` the fraction of `eta` between the two stations. `eta` stays the fraction of the length along the leading edges.
- A bend is refused when `l_{k-1} . l_k < cos(BEND_LIMIT)`, `BEND_LIMIT = 135 degrees` (first setting of a mesh guard, not physics). This replaces the fold check of stage 1a.

Numbers from the prototypes (`mitre.py`, `mitre3.py` in `~/claude-scratch/2026-11-20/plan1b-recon/`, run on the stage 1a code on 2026-11-20):
- V foil, both halves 30 degrees down, NACA 4412, chord 0.12, no twist: `sigma` at the root is 1.154701 (= 1/cos 30°); the root nodes have y = 0 to round-off; on each half the height of the mean surface above the chord line, measured along the normal of that half, is `camber(x) ch` to round-off. (The rule of stage 1a gave 13.4 % too little: cos 30° - 1.)
- The same V foil with its tips 0.15 m aft: `kappa` at the root is -0.216506. For every point of the upper and the lower surface, the vector from the root curve to the tip curve is parallel to the segment direction within 4e-16 chord: each half is the prism of its section. The same holds with a twist of 0.05 rad on the three sections.
- A straight part, twisted or not, gives the same points as `E + ch (x c + y u)` to round-off.
- Two airfoils (4412 and 0012) on a straight part of constant chord: the camber at mid segment is half the camber of the 4412 to round-off.
- A strut raked 30 degrees with twist 0.05 rad: the chord direction is (-0.99875, -0.049979, 0): 0.05 rad in the horizontal plane.
- A part with a 90 degree bend (a winglet): `sigma` at the corner is 1.414214 and `u0` is the bisector (0, -0.707107, -0.707107). With the wing and the winglet both swept aft by tan = 0.125 the two sides do not mirror: the departure from a prism is 1.2e-2 chord; with both swept 30 degrees it is 4.9e-2 chord (probe of the re-review).

---

### Task 1: Station frames, mitre at a bend, ruled blend of sections

**Files:**
- Create: `src/hydrosandbox/mesh/stations.py`, `tests/mesh/test_stations.py`
- Modify: `src/hydrosandbox/mesh/lattice.py` (`_mean_surface`, remove `station_axes`), `src/hydrosandbox/mesh/loft.py` (`_lifting_loft`), `src/hydrosandbox/mesh/gates.py` (callers), `src/hydrosandbox/definition/parts.py` (docstrings of `Section`, `Foil`: remove the two limits; state the section plane and the twist rule), `src/hydrosandbox/conventions.py` (the `twist` and `section` texts), tests that pin the old twist rule on a swept or raked part.

**Interfaces:**
- Consumes: `LiftingPart`, `Section`, `Airfoil.camber`, `Airfoil.surface`, `station_eta`, `segment_lengths_m`.
- Produces (in `hydrosandbox.mesh.stations`):
  - `StationFrames` (frozen, `eq=False`, read-only arrays): `edge (n, 3)`, `chord_m (n,)`, `twist_rad (n,)`, `m (n, 3)`, `u0 (n, 3)`, `sigma (n,)`, `kappa (n,)`, `lateral (n - 1, 3)`, and the methods `c() -> (n, 3)` and `u() -> (n, 3)` (the chord and the upper direction of the twisted section in the section plane).
  - `station_frames(part: LiftingPart) -> StationFrames`: the frames at the sections of the part, by the station rule. Raises `InvalidGeometry` or the error of `refused` for a segment along x, a bend above `BEND_LIMIT`, a chord direction along the lateral direction.
  - `mean_surface(part: LiftingPart, eta: NDArray, x_over_c: NDArray) -> tuple[NDArray, NDArray]`: nodes `(len(eta), len(x_over_c), 3)` and the upper vector `(len(eta), 3)` at each `eta` (the blend of `sigma u`, not made unit).
  - `surface_loops(part: LiftingPart, eta: NDArray, s: NDArray) -> tuple[NDArray, NDArray]`: upper and lower surface points `(len(eta), len(s), 3)` each, at the chordwise parameter `s` in [0, 1] (0 at the leading-edge point of each airfoil, 1 at the trailing edge), ruled between stations.
  - `BEND_LIMIT_RAD`.

- [ ] **Step 1: Write the failing tests** in `tests/mesh/test_stations.py`. Build the parts with the public constructors. Assert these properties, each with a tolerance of 1e-9 on lengths in metres unless stated:
  - `test_a_straight_part_keeps_its_stage_1a_nodes`: for the front foil and the rudder of `hs.reference_boat()`, `mean_surface` at the section stations equals `E + ch (x c + camber(x) u)` with `c = -X` turned by the twist about the span direction and `u = unit(c x s)`.
  - `test_a_v_foil_has_its_camber_normal_to_each_half`: sections at `(0, -h cos a, h sin a)`, `(0, 0, 0)`, `(0, h cos a, h sin a)` with `h = 0.4`, `a = 30 degrees`, chord 0.12, NACA 4412. `station_frames(...).sigma` is `[1, 1/cos a, 1]`. The nodes at `eta = 0.5` have y = 0. At `eta = 0.25` and `0.75`, `(node - (E + ch x c)) . n` equals `camber(x) * 0.12`, with `n = unit(-X x l)` of that half and `E` the leading edge at that `eta`.
  - `test_two_airfoils_blend_along_the_segment`: straight part, chord 0.12, NACA 4412 at one end and NACA 0012 at the other: at `eta = 0.5` the height of the mean surface is `0.5 * camber_4412(x) * 0.12`, and at `eta = 0.25` it is `0.75 *` that. The loft has no step: the largest distance between the loops at `eta = 0.5 - 1e-6` and `0.5 + 1e-6` is below 1e-6 m.
  - `test_twist_is_an_angle_in_the_section_plane`: a strut from `(0, 0, 0)` to `(-0.45 tan 30°, 0, 0.45)` with twist 0.05 at both sections: `c` is `(-cos 0.05, -sin 0.05, 0)` at each station.
  - `test_a_swept_foil_has_streamwise_sections`: the front foil of the reference boat (tips 0.05 m aft): each `u` is `(0, 0, -1)` and each `sigma` is 1.
  - `test_a_winglet_corner_is_a_mitre`: sections `(0, 0, 0)`, `(0, 0.4, 0)`, `(0, 0.4, -0.1)`: `sigma[1]` is `sqrt(2)`, `u[1]` is `(0, -1, -1)/sqrt(2)`.
  - `test_a_fold_and_a_segment_along_x_are_refused`: sections with y = -0.4, 0.4, 0.0 raise the fold error (text holds "bend"); two sections that differ in x only raise an error that says the segment is along x.
  - `test_the_loft_of_a_v_foil_is_closed_and_meets_at_the_root`: `loft(v_foil)` has a positive volume, each edge shared by two faces, and its points at the root station have y = 0.

- [ ] **Step 2: Run them and see them fail**

Run: `pixi run test tests/mesh/test_stations.py`
Expected: FAIL, `hydrosandbox.mesh.stations` does not exist.

- [ ] **Step 3: Implement `stations.py`; make `lattice.py` and `loft.py` use it; delete `station_axes`**

The loft keeps its point count and its face rules. Its loops come from `surface_loops` with the same `s` at every station, so two stations with different airfoils join point to point. A trailing edge that is open at one station and closed at the next keeps the stage 1a rule.

- [ ] **Step 4: Update the texts and the tests that pinned the old rule**

`Section.twist_rad`, `Foil`, `CONVENTIONS`: the section plane holds the body x axis and is normal to the lateral direction of the station; twist turns the chord in that plane, right-hand about the lateral direction; positive twist moves the trailing edge toward the lower side. Remove the two "limits of this stage" from the docstrings. A stage 1a test that pins the twist of a swept or raked part by value changes to the new rule; say each one in the report with the old and the new number.

- [ ] **Step 5: Run everything, then look**

Run: `pixi run test && pixi run typecheck && pixi run lint`
Expected: all pass. Export the V foil of the test and the user boat of `tests/helpers.py`, write the pictures, open the iso picture of each.

- [ ] **Step 6: Commit**

```bash
git add src tests
git commit -m "Stations: section planes follow the local span direction, mitre at a bend, ruled blend of sections, twist in the section plane; V foil 30 deg camber height exact (was -13 %)"
```

---

### Task 2: Carry-over from the stage 1a reviews

**Files:**
- Modify: `src/hydrosandbox/mesh/gates.py`, `src/hydrosandbox/project/document.py`, `src/hydrosandbox/definition/frames.py`, `src/hydrosandbox/errors.py`, `src/hydrosandbox/_checks.py`, `src/hydrosandbox/mesh/plan.py`, `pyproject.toml`, the tests of each.

**Interfaces:** none new.

Each item has one test that fails before the change.

- [ ] **Step 1: Crossing test of `junction_clearance` (re-review N1).** A ring edge that only grazes the other part is a touch. Rule: an edge crosses when it passes through a panel of the other part and its two ends are on opposite sides of the surface of that part, each farther from it than the touch tolerance. The side and the distance of an end are those of the nearest panel of the other part (signed by the normal of that panel), not of the plane of the crossed triangle. Tests: a strut foot set exactly on the highest point of the mean line of a NACA 4412 foil, and one 0.05 mm below it, pass; a foot 5 mm below it fails with "passes through".
- [ ] **Step 2: Text of the junction gate (N2).** A cross junction (a strut with a section on the foil that goes on past it) is valid. The failure text no longer tells the user to end the part on the surface; it gives the two parts, the distance, the limit and the two causes. Test on the text.
- [ ] **Step 3: `compare`.** A field that is missing on one side and at its default on the other is not a difference. Test: a vessel document with `twist_rad` removed compares equal to the full one.
- [ ] **Step 4: Small faults.** `FrameTree.pose` refuses a `bool` as an angle. `HsError.document()` writes NaN and infinity as text, so that `json.dumps(..., allow_nan=False)` works. `check_real` accepts a 0-d NumPy array of a real type.
- [ ] **Step 5: Line length.** Select `E501` in ruff; wrap the lines that are too long (`reference.py`, `gates.py`, `plan.py`, `document.py`); remove the two dead lines of `tests/project/test_document.py` (lines 330-331 at `e780ecf`) or give them their assertion.
- [ ] **Step 6: Run and commit**

Run: `pixi run test && pixi run typecheck && pixi run lint`

```bash
git add src tests pyproject.toml
git commit -m "Carry-over of stage 1a: junction crossing by depth, cross junction text, compare ignores a missing default, bool angle refused, error document strict JSON, E501 on"
```

---

### Task 3: Import report and the position gate

**Files:**
- Create: `src/hydrosandbox/mesh/position.py`, `src/hydrosandbox/project/import_report.py`, `tests/mesh/test_position.py`, `tests/project/test_import_report.py`
- Modify: `src/hydrosandbox/project/project.py`, `src/hydrosandbox/project/document.py` (record table), `src/hydrosandbox/mesh/mesh.py`, `src/hydrosandbox/mesh/gates.py` (gate list and table), `src/hydrosandbox/cli.py` and `describe.py` (show the report), `src/hydrosandbox/__init__.py`, `README.md`

**Interfaces:**
- Produces:
  - `distance_to_triangles(points: ArrayLike, triangles: ArrayLike) -> NDArray[np.float64]` in `hydrosandbox.mesh.position`: for each point `(n, 3)` the distance to the nearest of the triangles `(m, 3, 3)`. Exact point-to-triangle distance, in blocks, no array above about 50 MB.
  - `loft_triangles(loft: Loft) -> NDArray[np.float64]` `(m, 3, 3)`: each quad as two triangles.
  - `SourceFile(path: str, sha256: str)` (frozen).
  - `PartDeviation(part: str, part_id: str, on_surface_max_m: float, coverage_max_m: float, mean_m: float, p95_m: float, points: int, reference: str)` (frozen). `part_id` is `hs.identity(hs.to_document(part))` at the time of the measurement. `on_surface` is the distance from points of the loft to the source surface. `coverage` is the distance from points of the source surface to the loft. `reference` says how the source surface was evaluated.
  - `ImportReport(kind: str, sources: tuple[SourceFile, ...], deviations: tuple[PartDeviation, ...], notes: tuple[str, ...] = ())` (frozen), with `to_document` / `from_document` support (`"format": 1`) and `of(part) -> PartDeviation | None`.
  - `POSITION_LIMIT = 0.01`: the largest distance to the source, as a fraction of the mean chord of the part. First setting of a mesh guard, not physics. (Measured on the kitefoil wing with 20 stations and a straight-line loft: 0.77 mm on a mean chord of 92 mm, 0.84 %; spike report.)
  - `position_limit_m(part: LiftingPart) -> float`.
  - Gate `source_position` (the ninth gate): one result per lifting part that the report names. It fails when the larger of `on_surface_max_m` and `coverage_max_m` is above `position_limit_m(part)`; it fails with the word "stale" when `part_id` is not the identity of the part now. A part that the report does not name gets no row. With no report the gate does not run.
  - `Project(vessel, plan, report: ImportReport | None = None)`; `save` writes `import_report.json` when there is a report; `load` reads it when the file is there.
  - `hs.mesh(vessel, plan, report=None)`, `hs.mesh_unchecked(vessel, plan, report=None)`; `Mesh.import_report`.

- [ ] **Step 1: Write the failing tests**

```python
# tests/mesh/test_position.py
import numpy as np
import pytest
import hydrosandbox as hs
from hydrosandbox.mesh.loft import loft
from hydrosandbox.mesh.position import distance_to_triangles, loft_triangles, position_limit_m


def test_distance_to_one_triangle_by_region():
    tri = np.array([[[0.0, 0.0, 0.0], [1.0, 0.0, 0.0], [0.0, 1.0, 0.0]]])
    pts = np.array([[0.2, 0.2, 0.5], [-1.0, -1.0, 0.0], [2.0, 0.0, 0.0], [0.5, -0.3, 0.0], [1.0, 1.0, 0.0]])
    want = [0.5, np.sqrt(2.0), 1.0, 0.3, np.sqrt(0.5)]  # face, corner, corner, edge, hypotenuse
    assert distance_to_triangles(pts, tri) == pytest.approx(want, abs=1e-12)


def test_points_of_a_loft_are_on_its_triangles():
    part = hs.reference_boat().parts.front_foil
    surface = loft(part)
    assert distance_to_triangles(surface.points, loft_triangles(surface)).max() < 1e-12
    assert position_limit_m(part) == pytest.approx(0.01 * 0.12)
```

Add, with the helpers of `tests/helpers.py`:
- `test_the_gate_passes_a_part_that_is_on_its_source`: a report made from the loft of the front foil itself (both distances 0) passes; `m.report.table()` has a row `source_position`.
- `test_a_shifted_source_fails_by_name`: the same report with `on_surface_max_m = 0.003` fails; the message holds the part name, "3 mm" and the limit "1.2 mm" (distances in a message are in millimetres with `%.3g`).
- `test_a_mirrored_source_fails`: source points made from the loft with z negated about the foil plane of a cambered foil give `coverage_max_m` above the limit (compute it with `distance_to_triangles`; expect more than 2 mm for the NACA 4412 at chord 0.14).
- `test_a_stale_report_fails_with_the_word_stale`: change the chord of one section after the report was made; the gate fails and the message holds "stale" and the part name.
- `test_no_report_means_no_row` and `test_a_part_not_in_the_report_gets_no_row`.
- In `tests/project/test_import_report.py`: the document round trip; `Project.save` and `load` with and without a report; a report file with another format number or an unknown field is refused with the file name; `hs check` on a project with a failing report returns 1 and, with `--json`, the row.

- [ ] **Step 2: Run them and see them fail**

Run: `pixi run test tests/mesh/test_position.py tests/project/test_import_report.py`
Expected: FAIL, the modules do not exist.

- [ ] **Step 3: Implement**

The point-to-triangle distance is the closest-point test by regions of the triangle (corners, edges, face); write it with NumPy on blocks of points against all triangles, with a bounding-box test first when there are more than a few thousand triangles. `README.md`: "eight build gates, and a ninth when the project has an import report".

- [ ] **Step 4: Run everything**

Run: `pixi run python scripts/interface_summary.py && pixi run test && pixi run typecheck && pixi run lint`

- [ ] **Step 5: Commit**

```bash
git add src tests README.md docs/interface.md
git commit -m "Import report and the source_position gate: distance of loft and source in two directions, limit 1 % of the mean chord (first setting), stale report fails by name"
```

---

### Task 4: Reader of Gomboc `.foil` files

**Files:**
- Create: `src/hydrosandbox/importers/__init__.py`, `src/hydrosandbox/importers/gomboc.py`, `tests/importers/test_gomboc.py`, `tests/importers/data/` (reference values), `scripts/record_gomboc_reference.py`
- Create: `vessels/minipoc/assets/front_251017_v4.foil`, `vessels/minipoc/assets/aft_251017_v5_5cm.foil`, `vessels/minipoc/assets/articulation.json`, `vessels/minipoc/assets/positions.json`, `vessels/minipoc/assets/SOURCES.md` (copies from `/home/denis/chGit/fcs-sandbox2/packages/fcs-vessels/src/fcs_vessels/assets/minipoc/`, with the source path and the sha256 of each)

**Interfaces:**
- Produces (in `hydrosandbox.importers.gomboc`):
  - `clamped_bspline(control: ArrayLike, breaks: ArrayLike, t: ArrayLike, degree: int = 3) -> NDArray`: a clamped B-spline with the knot vector `[b0] * degree + breaks + [b_last] * degree`, evaluated at `t`. `control` is `(n,)` or `(n, d)`.
  - `GombocShape(morph_deg: float, xy: Points)`, `GombocSection(name: str, hinge_xy: tuple[float, float] | None, shapes: tuple[GombocShape, ...])` with `base() -> Airfoil` (the shape whose morph value is nearest 0, through `Airfoil.from_points`).
  - `GombocElement` (frozen): `name`, `reflected_name: str | None`, and `station(t: ArrayLike) -> GombocStations`.
  - `GombocStations` (frozen arrays, in the axes of the file): `t`, `quarter_chord_yz (n, 2)`, `chord_m (n,)`, `sweep_m (n,)` (x of the quarter chord), `twist_rad (n,)`, `section_id (n,)`.
  - `GombocFoil(name: str, elements: tuple[GombocElement, ...], sections_of: Mapping[str, tuple[GombocSection, ...]], source: SourceFile)` with `element(name) -> GombocElement`.
  - `read_foil(path: str | Path) -> GombocFoil`. It refuses a file that is not JSON, a `Version` other than 3, a missing key, and a spline whose counts do not fit the clamped cubic rule, each with the key and the value in the text and the data.
  - `leading_edge_body(stations: GombocStations, origin_m: Vec3, mirror_y: bool = False) -> NDArray`: the leading-edge points in body axes: file point `(sweep + chord / 4, y, z)` goes to body `(x, -y, -z)` plus `origin_m`; with `mirror_y` the body y changes sign.

The rules of the format are in the recon report, section 1.3. Two of them decide the geometry: the knot vector is not uniform (the active `tStations` are its inner breaks; `tKU` for the rondure), and the leading edge is at `sweep + chord / 4` (the code of the old reader, not its docstring).

- [ ] **Step 1: Record the reference values with the old reader.** `scripts/record_gomboc_reference.py` runs in the environment of `fcs-sandbox2` (find how that repository runs its tests; do not add it to this environment) and calls its `load_foil(path, n_span=25)` on the two files. It writes `tests/importers/data/minipoc_fs2_stations.json`: for each wing the name, and per station `xyz_le`, `chord`, `twist_deg`, the airfoil name; plus the source path, the commit of `fcs-sandbox2` and the date. If the old reader cannot be run, stop and report why; the numbers of the recon report (section 1.5) are then the fall-back with a tolerance of 1e-3 m, and the report must say so.

- [ ] **Step 2: Write the failing tests**
  - `test_clamped_bspline_ends_and_partition`: a cubic with 4 control values and breaks `[0, 1]` is the Bezier curve (check the value at 0, 0.5, 1 against the Bernstein form); with breaks `[0, 0.3, 1]` and 5 control values it meets its first and last control value at the ends and is continuous at 0.3.
  - `test_the_reader_agrees_with_the_old_reader`: for each element and each recorded station, the chord within 1e-6 m and the leading edge within 1e-6 m (after the map of each reader to body axes at the file origin).
  - `test_front_foil_numbers`: chord 0.10596 m within 1e-4 on every station of the four wing elements; section name `YAN_Minipoc_v6`; hinge point (0.5948, 0.0217).
  - `test_the_base_shape_is_a_valid_airfoil`: `base()` of each section used by an element builds; its trailing-edge gap is below 0.02 chord; the strut and rudder sections are symmetric within 1e-4.
  - `test_a_reflected_element_is_listed`: `AftElevatorStbd` has `reflected_name == "AftElevatorPort"`.
  - `test_bad_files_are_refused`: not JSON; `Version` 2; an element with no `Rondure`; a law whose control count does not fit its breaks. Each error names the key.
  - `test_the_reader_imports_no_forbidden_module` is covered by the import boundary test: check that `importers` is in its table.

- [ ] **Step 3: Run them and see them fail**

Run: `pixi run test tests/importers`
Expected: FAIL, the module does not exist.

- [ ] **Step 4: Implement `gomboc.py`** (de Boor's algorithm in NumPy; no SciPy).

- [ ] **Step 5: Run everything and commit**

Run: `pixi run test && pixi run typecheck && pixi run lint`

```bash
git add src tests scripts vessels/minipoc/assets
git commit -m "Gomboc .foil reader: clamped cubic B-splines with the file's breaks, leading edge at sweep + chord/4, agrees with the fcs-sandbox2 reader within 1e-6 m on N stations"
```

---

### Task 5: The MiniPOC as a vessel

**Files:**
- Create: `vessels/__init__.py`, `vessels/minipoc/__init__.py`, `vessels/minipoc/define.py`, `vessels/minipoc/project/` (written by the script), `tests/vessels/test_minipoc.py`
- Modify: `pyproject.toml` (pytest path and type-check include for `vessels`), `README.md`

**Interfaces:**
- Consumes: `read_foil`, `leading_edge_body`, the parts, `FrameTree`, `MeshPlan`, `ImportReport`, `Project`.
- Produces (in `vessels.minipoc.define`):
  - `MiniPocParts(NamedTuple)`: `body`, `front_foil`, `front_strut_port`, `front_strut_stbd`, `pod_port`, `pod_stbd`, `rudder_port`, `rudder_stbd`, `elevator_port`, `elevator_stbd`, `flap_port`, `flap_stbd`, `rake_port`, `rake_stbd`, `yaw_port`, `yaw_stbd`, `shaft_port`, `shaft_stbd`, `prop_port`, `prop_stbd`, `radar_port`, `radar_stbd`.
  - `minipoc() -> hs.Vessel[MiniPocParts]`, `mesh_plan(vessel) -> hs.MeshPlan`, `import_report(vessel) -> hs.ImportReport`, `project() -> hs.Project`, and a `__main__` that saves the project to `vessels/minipoc/project/`.

Every number comes from the files of `vessels/minipoc/assets/` or from `physical.py` of the old plant (`/home/denis/chGit/fcs-sandbox2/packages/fcs-vessels/src/fcs_vessels/minipoc/physical.py`); each one has its source file and line in a comment, and the word "assumed" where the old plant says so. The table of the recon report (sections 1.4, 1.5, 3.1) is the map. The points that the files do not settle are ruled here:

| Point | Ruling |
|---|---|
| Body | mass 71.1 kg, centre of gravity at the origin, inertia diag(9.474, 10.814, 10.375) kg m² (the old plant's estimate, not measured) |
| Origin and axes | body point = (Gomboc x - 0.85, y, 0.135 - Gomboc z); placement of each `.foil` from `positions.json` as the old plant does |
| Front foil | one `Foil`, port to starboard, built from the starboard half and mirrored, as the old plant does, so that the craft is exactly symmetric; the 2 degree incidence of the old plant is the twist of each section, with the leading edge moved so that the quarter-chord line stays where the file puts it |
| Flaps | hinge at 0.618 chord (`articulation.json`, fitted to the morph shapes), from the centre to the stops of `flap_span_stops_m` (the flap ends before each tip); limits -7 to +15 degrees; servo 0.05 s |
| Front struts | two `Strut`, top to foot; the port strut is the mirror of the starboard one (the two differ by 0.3 mm in the file). The foot ends above the mean surface of the front foil: move the last section back along the strut until the junction gate passes with the crossing test of Task 2, and give the distance moved in a comment |
| Rudders, elevators | on the frame chain rake then yaw of each side; the rudder has 5 sections or more, the elevator 7 or more (curved taper); a section count is enough when the position gate passes |
| Rake and yaw | rake axis (0, 1, 0), limits -4 to +10 degrees; yaw axis the unit of (-0.0862, 0, 0.9963), limits -30 to +30 degrees; pivot (-0.7439, ±0.3815, 0.0687); servo 0.05 s. Read the old plant to find what a positive rake does to the elevator incidence and state it; if it is not the right-hand rule about +y, stop and report |
| Shafts, propellers | 0 to 120 rev/s, 0.1 s (assumed in the old plant); diameter 0.1 m at (-0.188, ±0.249, 0.425), axis +x |
| Pods | two `Pod`, 9 stations, nose at (0.1894, ±0.249, 0.425) |
| Radars | two `HeightRadar` at (0.9401, ±0.145, -0.0669), boresight +z |
| Not imported | the hull, the inertial unit, the motor model of a servo, the thrust curve and the ramp of a shaft: `hs` has no field for them in this stage. List them in `notes` of the import report |
| Mesh plan | `dt_s = 0.005`, reference speed 6 m/s (the design speed). Speed range: the widest range around 6 m/s for which every gate passes. By estimate the hinge split of the front foil limits the top of the range to about 8 m/s: with 4 chordwise rings and the hinge at 0.618, the two rings behind the hinge are 0.191 chord long, 20 mm. Give the range and the step ratio of each part in the report. If no range of 5 to 7 m/s passes, stop and report |

The deviation of the import report: for each lifting part, `coverage` is the distance to the loft of points of the source surface, evaluated from the `.foil` at 5 times the station count of the part and at the points of its section shape; `on_surface` is the distance between the loft points at the mid stations and the source points at the same span and chord parameter (an upper bound of the true distance). `reference` says so.

- [ ] **Step 1: Write the failing tests** in `tests/vessels/test_minipoc.py`
  - `test_the_saved_project_is_current`: `compare(Project.load("vessels/minipoc/project").vessel, minipoc())` is empty, and the same for the plan and the report (paths from `__file__`).
  - `test_numbers_of_the_old_plant`: mass 71.1; the chord of the front foil 0.10596 within 1e-5; its tips at y = ±0.5324 within 1e-4 and its span 1.0648 within 2e-4; rudder chord 0.0931 at the top and 0.0500 at the foot within 1e-4; elevator root chord 0.0693 and tip chord 0.0206 within 2e-4; pivot, axes and limits as in the table; 6 servos, 2 shafts, 8 controls.
  - `test_the_frames_move_the_aft_parts`: at rake 0.1 rad on the starboard side the point of the starboard elevator root leading edge moves by `FrameTree.motion` as a rotation about the pivot and +y; the port parts do not move.
  - `test_all_gates_pass`: `hs.mesh(...)` of the saved project passes; the report has a `source_position` row for each of the 7 lifting parts; chordwise counts: front foil 4, front struts 3, rudders 2 or 3, elevators 2.
  - `test_the_craft_is_symmetric`: the port and starboard lattices mirror in y within 1e-9.
  - `test_the_import_report_lists_what_was_not_imported`.

- [ ] **Step 2: Run them and see them fail.** `pixi run test tests/vessels/test_minipoc.py`. Expected: FAIL, no module `vessels.minipoc.define`.

- [ ] **Step 3: Implement `define.py`; run it to write the project**

Run: `pixi run python -m vessels.minipoc.define`

- [ ] **Step 4: Run everything, then look**

Run: `pixi run test && pixi run typecheck && pixi run lint`, then `pixi run hs check vessels/minipoc/project` and `pixi run hs mesh vessels/minipoc/project --out <pictures folder> --pictures`. Open the four pictures. Say in the report: the two flaps and where they end, the struts and their feet, the two aft pairs, the tilt of the yaw axis if it shows, the step ratio of each part.

- [ ] **Step 5: Commit**

```bash
git add vessels tests pyproject.toml README.md
git commit -m "MiniPOC vessel from its .foil files: 7 lifting parts, 2 pods, rake and yaw chains, all gates pass at dt 5 ms over A to B m/s, largest distance to the source C mm"
```

---

### Task 6: CAD session: read a STEP file, cut a solid, measure a distance

**Files:**
- Create: `src/hydrosandbox/cad/__init__.py`, `src/hydrosandbox/cad/kernel.py`, `src/hydrosandbox/cad/session.py`, `tests/cad/__init__.py`, `tests/cad/conftest.py`, `tests/cad/test_kernel.py`
- Modify: `pixi.toml` (dependency `python-gmsh = ">=4.15.2,<5"`, task `test-cad`), `pyproject.toml` (pytest marker `cad_slow`, default `-m "not cad_slow"`; optional extra `cad = ["gmsh>=4.15"]`), `tests/test_import_boundary.py` (only `cad/kernel.py` may import `gmsh`), `src/hydrosandbox/__init__.py` (`hs.cad` is the subpackage; importing `hydrosandbox` must not import `gmsh`)

**Interfaces:**
- Produces (public in `hydrosandbox.cad`):
  - `AxesMap(forward: str, starboard: str, down: str, origin: Vec3)` (frozen): each of the three is one of `"+x" "-x" "+y" "-y" "+z" "-z"` of the CAD file; `origin` is the CAD point (in the unit of the file) that becomes the body origin. It refuses a map that is not a rotation (determinant +1), with the determinant in the text. `to_body(points_cad_m) -> NDArray`.
  - `SolidInfo(index: int, bbox_min_m: Vec3, bbox_max_m: Vec3, volume_m3: float, faces: int)` (frozen; the box in body axes), with `extent_m -> Vec3` and `matches(other, rel: float = 1e-3) -> bool`.
  - `SectionCut` (frozen): `plane_point_m: Vec3`, `plane_normal: Vec3`, `loop_m: NDArray (n, 3)` (closed, in body axes), `leading_edge_m: Vec3`, `trailing_edge_m: Vec3`, `chord_m: float`, `twist_rad: float`, `xy: NDArray (n, 2)` (unit-chord axes of the section: x along the chord from the leading edge, y along the in-plane normal toward the upper side), `te_gap: float`.
  - `open_step(path: str | Path, *, unit: str, axes: AxesMap) -> CadSession` (a context manager; one session at a time in a process).
  - `CadSession`: `source: SourceFile`; `solids() -> tuple[SolidInfo, ...]`; `cut(solid: int, point_m: Vec3, normal: Vec3, *, upper: Vec3, samples: int = 200) -> SectionCut`; `distance_m(solid: int, points_m: ArrayLike) -> NDArray` (exact distance to the faces of the solid); `surface_points(solid: int, spacing_m: float) -> NDArray (n, 3)`; `close()`.
- `kernel.py` holds every `gmsh` call. Settings from the spike report: `gmsh.initialize(readConfigFiles=False, interruptible=False)`, `General.Terminal = 0`, `Geometry.OCCTargetUnit = "M"`; a cut is `occ.intersect` of the volume with a plane face, the new entities are removed after each cut; the distance is `occ.getDistance` to each face (the closest-point call projects on the untrimmed surface and was wrong by up to 7.5 mm).

The chord line of a cut is its two farthest points (exact, over the convex hull). The leading edge is the forward one (larger body x). A cut whose chord line is more than 45 degrees from the body x axis is refused: no part of this stage needs it. The twist is the angle of the chord line in the cut plane from `-X`, with the sign of the station rule. `upper` chooses the sign of the in-plane normal.

- [ ] **Step 1: Write the failing tests** in `tests/cad/test_kernel.py`. The fixture `conftest.py` makes its own STEP files in a session-scoped temporary folder with the kernel (so the tests know the exact answer) and skips the folder's tests when `gmsh` cannot be imported:
  - a straight extruded foil: NACA 0012 loop (201 points, closed trailing edge), chord 100 mm along -x, extruded 400 mm along +y, written in millimetres;
  - a tapered, swept, twisted foil made by a ruled loft (`occ.addThruSections` with `makeRuled=True`) through three sections of the same airfoil;
  - a torus (a plane through its axis cuts two loops);
  - the same extruded foil written a second time with the unit declared in inches.

  Tests:
  - `test_solid_table`: one solid; extent (0.1, 0.4, 0.012) within 1e-4 m after the map; volume within 1 % of `0.685 * 0.12 * 0.1**2 * 0.4` (section area 0.685 t c², closed trailing edge a little less).
  - `test_a_cut_gives_the_section`: at mid span, normal +y: one closed loop; chord 0.1 within 1e-6; twist 0 within 1e-6 rad; `xy` equals the NACA 0012 shape within 1e-5 chord; leading edge at the expected body point.
  - `test_a_cut_of_the_twisted_foil`: chord, twist and leading edge at a station between two sections, against the straight-line loft of the input sections, within 1e-4 m and 1e-4 rad.
  - `test_distance`: points 1 mm outside the surface along the normal give 0.001 within 1e-6; a point inside the solid gives its distance to the surface, not 0.
  - `test_wrong_unit_is_refused`: the inch file opened with `unit="mm"` raises `InvalidDefinition` that names both units.
  - `test_a_reflection_is_refused`: `AxesMap("-x", "+y", "+z", ...)` raises, with "reflection" in the text.
  - `test_a_cut_past_the_tip_and_an_unknown_solid`: a plane that misses the solid raises `InvalidGeometry` that names the solid and the plane; solid index 5 raises `UnknownKeys`.
  - `test_a_cut_with_two_loops_is_refused`: the torus cut through its axis raises `InvalidGeometry` with the loop count.
  - `test_two_sessions_at_one_time_are_refused`, `test_a_closed_session_is_refused`.
  - `test_importing_hydrosandbox_does_not_import_gmsh` (a fresh interpreter).
  - `test_no_output_on_the_terminal`: opening and cutting writes nothing to stdout or stderr.

- [ ] **Step 2: Add the dependency and see the tests fail**

Run: `pixi install && pixi run test tests/cad`
Expected: FAIL, `hydrosandbox.cad` does not exist. Check `pixi list | grep -i -E "gmsh|occt|numpy"`: one numpy.

- [ ] **Step 3: Implement `kernel.py` and `session.py`**

- [ ] **Step 4: Run everything; measure the time**

Run: `pixi run test && pixi run typecheck && pixi run lint`
Expected: all pass. Give the time of `tests/cad` in the report; it must stay below 15 s. If it does not, move the slowest tests behind `cad_slow`.

- [ ] **Step 5: Commit**

```bash
git add src tests pixi.toml pixi.lock pyproject.toml
git commit -m "CAD session on gmsh/OpenCascade: STEP read with unit check, axes map (rotation only), exact plane cut to a section, exact distance to faces; only cad/kernel.py imports gmsh"
```

---

### Task 7: Binding: from solids to parts, with the deviation

**Files:**
- Create: `src/hydrosandbox/cad/binding.py`, `tests/cad/test_binding.py`
- Modify: `src/hydrosandbox/cad/__init__.py`, `src/hydrosandbox/project/document.py` (record table), `src/hydrosandbox/cli.py` (`hs cad solids <file> --unit <u>`)

**Interfaces:**
- Produces (public in `hydrosandbox.cad`):
  - `LiftingBinding(name: str, kind: str, solid: SolidInfo, stations_m: tuple[float, ...], lateral: str, upper: str, frame: Frame = BODY)` (frozen): `kind` is `"foil"` or `"strut"`; `solid` is the measured table row of the solid that the user chose (the binding finds the solid by it, not by its index); `stations_m` are positions along the body axis named by `lateral` (`"+y"`, `"-y"`, `"+z"`, `"-z"`), increasing in the order of the sections; `upper` is a body axis sign that fixes the upper side.
  - `PodBinding(name: str, solid: SolidInfo, stations_m: tuple[float, ...], frame: Frame = BODY)`: stations along body x from the nose; the radius of a station is the radius of the circle with the area of the cut.
  - `Binding(source: SourceFile, unit: str, axes: AxesMap, parts: tuple[LiftingBinding | PodBinding, ...])` with document support (`"format": 1`, file `cad_binding.json`).
  - `apply(binding: Binding, session: CadSession) -> BoundParts`: `BoundParts.parts: Mapping[str, Foil | Strut | Pod]` (lifting parts with no flap; the user adds flaps with `dataclasses.replace`), `BoundParts.cuts: Mapping[str, tuple[SectionCut, ...]]`.
  - `deviation(part: LiftingPart, binding: LiftingBinding, session: CadSession, *, points: int = 1500) -> PartDeviation`.
  - `find_solid(session: CadSession, wanted: SolidInfo) -> int`: the index of the one solid that matches; `UnknownKeys` with the table of the file when none or more than one matches.

How a lifting part is cut, by the station rule:
1. First pass: at each station, a cut with the plane normal to the `lateral` axis. Its leading edge gives `E_k`.
2. The lateral directions `l_k` and `m_k` come from the `E_k` (station rule).
3. Second pass: at each station, a cut with the plane through `E_k` normal to `m_k`. Its chord, twist and shape are the section. The `y` of the shape is divided by `sigma_k`, so that the loft, which multiplies by `sigma_k`, gives the cut back.
4. A second pass that moves the leading edge by more than 1e-4 chord repeats one time from step 2.

The deviation: `on_surface` from the loft of the part at its section stations (every loft point, and the mid points of the edges between two stations, thinned evenly to `points`) with `session.distance_m`; `coverage` from `session.surface_points` of the solid, kept between the two end section planes, to `loft_triangles` with `distance_to_triangles`. `reference` is `"exact distance to the CAD faces; CAD surface points at <spacing> m"`.

- [ ] **Step 1: Write the failing tests** in `tests/cad/test_binding.py` (same generated STEP files as Task 6, plus a V foil: two halves, 20 degrees down, made by a ruled loft through three sections; its tip sections are in planes normal to each half, and its root section is in the symmetry plane with its thickness and camber divided by cos 20°, which is the mitre of the station rule):
  - `test_a_straight_foil_comes_back`: 5 stations; each section has chord 0.1 and twist 0 within 1e-6; the deviation of the part has both distances below 1e-5 m.
  - `test_a_tapered_twisted_foil_comes_back`: sections at the three input stations equal the input chord, twist and leading edge within 1e-5; both distances below 2e-5 m.
  - `test_a_v_foil_comes_back`: with stations at the root and on each half, both distances below 5e-5 m, and the `sigma` of the root section is `1 / cos 20°` within 1e-6. With the root station left out, `coverage_max_m` is above the limit of the gate (the loft cuts the corner): the gate sees a missing station.
  - `test_a_solid_is_found_by_its_size`: a STEP file with the same two solids in the other order binds to the same parts; a solid scaled by 1.01 is refused with the table of the file in the data.
  - `test_binding_document_round_trip`, and `Project.save` writes `cad_binding.json` when the project has a binding (extend `Project` by one optional field `binding`, same pattern as the report).
  - `test_a_station_that_gives_no_loop_names_the_part_and_the_station`.
  - `test_hs_cad_solids`: `hs cad solids <file> --unit mm --json` prints the table; a wrong unit gives exit 2.

- [ ] **Step 2: Run them and see them fail.** `pixi run test tests/cad/test_binding.py`. Expected: FAIL, no `binding`.

- [ ] **Step 3: Implement**

- [ ] **Step 4: Run everything and commit**

Run: `pixi run python scripts/interface_summary.py && pixi run test && pixi run typecheck && pixi run lint`

```bash
git add src tests docs/interface.md
git commit -m "CAD binding: solids found by measured size, two-pass cut by the station rule, deviation in two directions; straight, tapered-twisted and V foils come back within N m"
```

---

### Task 8: The kitefoil as a vessel

**Files:**
- Create: `vessels/kitefoil/__init__.py`, `vessels/kitefoil/define.py`, `vessels/kitefoil/assets/V05_final_view_003_clean2.STEP` (copy of `/home/denis/myGit/hydrosandbox2/assets/cad/V05_final_view_003_clean2.STEP`, 10.2 MB), `vessels/kitefoil/assets/SOURCES.md`, `vessels/kitefoil/project/` (written by the script), `tests/vessels/test_kitefoil.py`

**Interfaces:**
- Produces (in `vessels.kitefoil.define`): `KitefoilParts(NamedTuple)`: `body`, `front_wing`, `stabiliser`, `mast`, `fuselage`, `elevator`; `binding() -> Binding`; `kitefoil(session) -> hs.Vessel[KitefoilParts]`; `project() -> hs.Project` (opens the STEP file); a `__main__` that saves the project.

Facts of the file (recon report, sections 2.1, 2.2, 3.2; spike report): millimetres; CAD x aft, z up; symmetry plane at y = 88 mm; four solids (front wing 0.120 × 0.634 × 0.041 m, stabiliser 0.080 × 0.342 × 0.019 m, fuselage 0.592 × 0.030 × 0.035 m, mast 0.235 × 0.130 × 0.905 m).

| Point | Ruling |
|---|---|
| Axes | `AxesMap(forward="-x", starboard="+y", down="-z", origin=(0, 88, 0))` in millimetres: the body origin is the CAD origin on the symmetry plane. The sign of y cannot be proven on a symmetric craft; the old projects took +y as starboard |
| Front wing | `Foil`, port to starboard. Stations: the centre, the two points of largest chord near ±0.063 m, and enough stations toward each tip for the position gate, the last one 0.005 of the span inside the tip (a plane through the rounded tip cuts nothing). The tips bend down about 14 degrees: the station rule handles it |
| Stabiliser | `Foil`, port to starboard, same method. Its camber is downward: the upper side stays -z, the airfoil has negative camber. One flap: hinge at 0.65 chord, from eta 0.25 to 0.74 (the hinge of the earlier project: a straight line across the centre) |
| Mast | `Strut`, top to foot. The top plate (the top 5 mm) is not a foil: the first station is below it. The foot is in the fuselage; the last station is the lowest one above the mean surface of the front wing for which the junction gate passes |
| Fuselage | `Pod` with the radius of equal area. It is not a body of revolution (the aft part is a keyhole): no gate judges it; say so in `notes` |
| Body | the mass, the centre of gravity and the inertia are not in the CAD file. Take the values that `hydrosandbox2` uses for this craft (its kitefoil definition; the design names "a 3.18 kg foil assembly") with the file and line as the source. If you find none, stop and report |
| Elevator servo | take the time constant and the limits of the earlier definition with their source; if there is none, 0.05 s and ±0.26 rad with the word "assumed" |
| Mesh plan | `dt_s` and the speed range from the tank speeds that `hydrosandbox2` uses for this craft (its validation documents), with the source; all gates must pass |

- [ ] **Step 1: Write the failing tests** in `tests/vessels/test_kitefoil.py`
  - Default run (no kernel needed, from the saved project): `test_all_gates_pass_on_the_saved_project` (the report has a `source_position` row for the front wing, the stabiliser and the mast); `test_reference_numbers`: front wing span between 0.620 and 0.634 m (the stations stop 0.005 of the span inside each tip; CAD span 0.63394), stabiliser span between 0.335 and 0.3423, largest front chord 0.1191 within 5e-4, centre chord 0.1055 within 5e-4, front twist between 1.9 and 2.5 degrees at every station, mast chord at its lowest station 0.105 within 2e-3; `test_the_craft_is_symmetric` (port and starboard halves of each foil mirror within 1e-4 m; the CAD is centred to better than 0.1 mm); `test_the_stabiliser_has_negative_camber`.
  - Marker `cad_slow`: `test_the_saved_project_is_current` (run `project()` and compare vessel, plan, binding; the deviations within 1e-5 m of the stored ones); `test_the_solids_are_found_in_the_file`.

- [ ] **Step 2: Run them and see them fail.** `pixi run test tests/vessels/test_kitefoil.py`. Expected: FAIL, no module.

- [ ] **Step 3: Implement `define.py`; run it to write the project**

Run: `pixi run python -m vessels.kitefoil.define`. Add stations where the position gate fails; the spike found 8 mm in the centre bay with no station at the centre and 0.77 mm elsewhere with 20 stations.

- [ ] **Step 4: Run everything, then look**

Run: `pixi run test && pixi run test-cad && pixi run typecheck && pixi run lint`, then `hs check` and `hs mesh ... --pictures` on the saved project. Open the four pictures. Say in the report: the bend of the wing tips, the flap of the stabiliser, the mast and where its lattice ends, the gate table with the distance to the CAD surface of each part, the time of `test-cad`.

- [ ] **Step 5: Commit**

```bash
git add vessels tests
git commit -m "Kitefoil vessel from its STEP file: 3 lifting parts by N cuts, all gates pass, largest distance to the CAD surface A mm on the wing (limit B mm)"
```

---

### Task 9: Exit of stage 1

**Files:**
- Modify: `README.md`, `docs/interface.md`, `examples/` (one example that loads each saved project and prints its description), `tests/test_readme.py`

- [ ] **Step 1: README.** Add: the two importers and what each needs (`.foil` files: numpy only; STEP: `python-gmsh`, GPL, used only by `hydrosandbox.cad`); the folder `vessels/`; the position gate and its limit as a first setting; the two commands `pixi run test-cad` and `hs cad solids`. Keep the sentence that this stage has no flow solver.
- [ ] **Step 2: A test for each example and for the README blocks** (the README block must not need the CAD kernel).
- [ ] **Step 3: Exit check.** For each of the three craft (the reference boat, `vessels/minipoc/project`, `vessels/kitefoil/project`): `hs describe`, `hs check`, `hs mesh --out ... --pictures`. All exit 0. Open the iso and the top picture of each craft. Put the three gate tables in the task report.
- [ ] **Step 4: Run everything and commit**

Run: `pixi run python scripts/interface_summary.py && pixi run test && pixi run test-cad && pixi run typecheck && pixi run lint`

```bash
git add README.md docs/interface.md examples tests
git commit -m "Stage 1 exit: reference boat, MiniPOC and kitefoil pass the gates and show in ParaView; README and interface summary current"
```

---

## Exit check of this plan

- `pixi run test` passes in under one minute; `pixi run test-cad` passes.
- The reference boat, the MiniPOC and the kitefoil pass all gates, with a `source_position` row for each imported lifting part.
- The pictures of the three craft were opened and described.
- Stage 2 (the flow solver) can start from `hs.Vessel`, `hs.MeshPlan`, `hs.mesh`, `LatticeMesh` and the saved projects of `vessels/` with no change to them.

## Open points that this plan decides by default (the user can change each one)

1. The CAD kernel is `python-gmsh` (GPL-2.0-or-later), used by one module. `ocp` (OpenCascade bindings, LGPL and Apache-2.0) also has a Python 3.14 build and was not tested.
2. The source files of the two craft are copied into `vessels/*/assets/` of this repository (the two `.foil` files, two JSON files, the 10 MB STEP file).
3. MiniPOC flap: hinge at 0.618 chord and a flap that ends at the stops, not at the tips. The old plant used the whole half span.
4. MiniPOC front strut: the foot is moved up to end above the mean surface of the front foil.
5. Position limit: 1 % of the mean chord of the part.
6. Kitefoil: body origin at the CAD origin on the symmetry plane; +y is starboard; mass data from `hydrosandbox2`.
