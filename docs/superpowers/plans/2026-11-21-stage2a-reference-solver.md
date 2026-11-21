# Stage 2a: Reference Lattice Solver Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A NumPy fp64 reference of the real-time lattice tier in unbounded water (vortex rings, a ring wake, loads, flaps), reached through `hs.build`, with the steady and unsteady checks of stage 2a inside their approved bands and a record of the error at the working resolution.

**Architecture:** A `Layout` turns a vessel and its mesh into flat arrays (one row for each ring, segment, strip). The reference solver is a set of pure NumPy functions on these arrays, one for each phase of the flow step that the second spike measured (geometry, assembly, right-hand side, solve, loads, wake advance); each is the twin of one future Warp kernel. `hs.build` gives a `Simulator` whose `captive` and `prescribed` run a case record and return a `Result`. Validation cases use this same public path.

**Tech Stack:** Python 3.14, NumPy 2 (fp64), pixi, pytest, basedpyright, ruff. No GPU, no Warp, no SciPy.

**Spec:** `docs/superpowers/specs/2026-11-19-simulator-design.md`, sections 6, 6.1, 9.1, 9.2, 12, 13 and section 19 (amendments of 2026-11-21: ring count, wake scheme, bands, split of stage 2). Corpus reading with places: `~/claude-scratch/2026-11-21/stage2-recon/bands.md`. Second spike: `~/claude-scratch/2026-11-21/stage2-spike/SPIKE2-REPORT.md`.

## Global Constraints

- pixi is the only package manager. Python 3.14. The package imports numpy and the standard library only. No new dependency in the default environment. One exception, for development only: the pixi environment `crosscheck` of Task 9 holds Ptera Software; no file of `src/` imports it (the import boundary test forbids `pterasoftware` there).
- Body axes: +x forward, +y starboard, +z down. SI units; a field name carries its unit. Angles in radians.
- `F_body[0] < 0` for a craft that moves forward with lift (the induced drag opposes the motion).
- Do not invent physics. Each equation and each threshold in this plan names its source. Where the plan gives no source for a number you need, stop and report; do not choose one.
- **Guard 1, same shape as the spike.** The solver works on flat arrays (one leading axis over rings, segments, strips or wake rings). No object for each part inside the solver, no Python loop over rings, segments or collocation points. A loop over parts is allowed only where `Layout` is made.
- **Guard 2, test oracle only.** `hydrosandbox.solver.reference` is the fp64 reference. In stage 2a it is the engine of `hs.build`; `Result.made_by["engine"]` is `"reference-numpy"`. No option of `hs.Config` selects an engine or a precision.
- **Guard 3, small scope.** Not in this plan: particles, the image, section tables, actuator dynamics, rigid-body dynamics, trim, `advance`, the `hs` command, the project folder.
- The circulation `gamma` of a ring is positive when its leading segment, by the right-hand rule in the order of `katz1991` §12.3 (Eq. 12.16), gives lift toward the upper side of a part that moves forward. This is the opposite of the ring winding of `hs.LatticeMesh` (its docstring says so). `hs.CONVENTIONS` gets this sentence.
- Wake scheme: `katz1991` §13.12. The aft edge of each trailing-edge ring is at `te_fraction` of the path that the trailing edge covered in the last step; the newest wake ring has the circulation of its trailing-edge ring at the last step (Eq. 13.142); all wake rings are on the right-hand side (Eq. 13.145). `te_fraction` is inside 0.2 to 0.3; first setting 0.25 (set to 0.2 during the run, from the Wagner case: design 19.10).
- The wake of the reference moves with the onset flow only (no self-induced motion), as the linear wake of `walree1999`. Roll-up belongs to the particle wake of stage 2b.
- Loads: the force of each bound segment is `rho * V x (gamma_net * l)` with the velocity at the middle of the segment (`walree1999` eq. 4.63 to 4.65; `alvarez2024a` eq. 14 to 15), plus `rho * dgamma/dt * A * n` for each ring (`walree1999` eq. 4.68; `alvarez2024a` §II.D.3), with `dgamma/dt` as a backward difference (`walree1999` eq. 4.69).
- Flap: a rotation of the normals of the rings behind the hinge, in the kinematic boundary condition only (design 9.1; `walree1999` §5.3). The matrix does not change.
- Layer table (the import boundary test holds it): `definition` < `case`, `mesh` < `solver` < `sim` < `project`, `export`, `importers`, `validation` < `describe` < `cli`. `solver` does not import `case`; `sim` joins them.
- A refused input raises an `HsError` subclass that names each wrong key, the nearest name and the declaration site, as in stage 1.
- Comments, docstrings, error texts and reports: Simplified Technical English. Ruff E501 is on for `src`, `scripts`, `vessels`, `examples`.
- Commits: stage by path, one line (subject plus load-bearing facts and numbers), no co-author line. Never stage a file of `.trail/`.
- A band of this plan is hard. If a band fails, report the numbers. Do not change the band, the resolution, the wake length or `te_fraction` to pass.

## Review Focus

1. A case that names a flight quantity the stage cannot use (`height`, `pitch`, `roll`, `position`, `q`): the build of the case must refuse it with a text that says why (unbounded water) and what to give in its place. Test in Task 5.
2. A handle of another vessel, or a joint angle outside the limits of its servo, in a case: refused once, with all wrong keys in one error. Test in Task 5.
3. `hs.Config.dt_s` that differs from the `dt_s` of the mesh plan: refused at `hs.build` with both values. Test in Task 5.
4. A motion that stops or reverses (`surge` of 0 or below at a step): the trailing-edge path has no length. The march must not divide by zero; the step is solved with the aft edge at the trailing edge and `Result.health` names the steps. Test in Task 4.
5. A not-a-number in a law or in the solution: `Result.health` holds a fault with the step index, the march stops there and returns the steps before it. Test in Task 4.

---

## File structure

| File | Responsibility |
|---|---|
| `src/hydrosandbox/solver/__init__.py` | Exports `Layout`, `Geometry`, `layout` |
| `src/hydrosandbox/solver/layout.py` | Flat arrays of a vessel and its mesh; geometry at given joint and flap angles |
| `src/hydrosandbox/solver/reference/__init__.py` | The phase table (docstring) and the exports |
| `src/hydrosandbox/solver/reference/kernels.py` | Segment and ring velocity; assembly; steady solve with a straight wake |
| `src/hydrosandbox/solver/reference/loads.py` | Segment forces, ring unsteady forces, strip and part sums |
| `src/hydrosandbox/solver/reference/march.py` | Wake state, shedding, right-hand side, the time march |
| `src/hydrosandbox/case/__init__.py`, `case/laws.py`, `case/cases.py`, `case/result.py` | Time laws, `Captive`, `Prescribed`, `SineGust`, `Result` |
| `src/hydrosandbox/sim/__init__.py`, `sim/config.py`, `sim/simulator.py` | `Config`, `Lattice`, `build`, `Simulator` |
| `src/hydrosandbox/validation/__init__.py`, `validation/analytic.py`, `validation/wings.py`, `validation/measure.py` | Sourced reference formulas; test wings through the public path; coefficients and harmonic fit |
| `src/hydrosandbox/export/result.py` | ParaView files of the lattice and the wake of a result |
| `scripts/validate_stage2a.py` | Makes the finer reference values and the resolution record |
| `tests/solver/`, `tests/case/`, `tests/sim/`, `tests/validation/` | Tests; `tests/validation/data/stage2a_reference.json` |
| `docs/validation/stage2a.md`, `docs/validation/stage2a.json` | The record (made by the script) |

`pixi.toml`: task `test-validation = "pytest -q -m validation_slow tests/validation"` and task `validate-2a = "python scripts/validate_stage2a.py"`. `pyproject.toml`: marker `validation_slow` (not run by `pixi run test`).

---

### Task 1: Layout, the flat arrays of a craft

**Files:**
- Create: `src/hydrosandbox/solver/__init__.py`, `src/hydrosandbox/solver/layout.py`
- Modify: `tests/test_import_boundary.py` (layer table of Global Constraints), `src/hydrosandbox/conventions.py` (the sentence on the sign of `gamma`)
- Test: `tests/solver/test_layout.py`

**Interfaces:**
- Consumes: `hs.Vessel`, `hs.Mesh` (`mesh.of(part) -> LatticeMesh`), `vessel.lifting_parts()`, `vessel.frames.motion(frame, angles) -> Pose`, `vessel.frames.joint_signals()`, `Flap.angle` (a `Signal`), `LatticeMesh` fields (`nodes`, `ring_nodes`, `collocation`, `normals`, `flap`, `hinge_index`).
- Produces:

```python
@dataclass(frozen=True, eq=False)
class Layout:
    """Flat arrays of the lifting parts of a vessel, body axes at zero joint angles.
    R rings, S strips, T trailing-edge rings (T == S), G rigid groups (one for each frame that
    holds a lifting part), F flaps."""
    part_names: tuple[str, ...]            # in the order of vessel.lifting_parts()
    ring_part: NDArray[np.int64]           # (R,) index in part_names
    ring_strip: NDArray[np.int64]          # (R,) index of the strip
    ring_chord_index: NDArray[np.int64]    # (R,) 0 at the leading edge
    ring_group: NDArray[np.int64]          # (R,) index in group_frames
    ring_flap: NDArray[np.int64]           # (R,) index in flap_signals, or -1
    corners: NDArray[np.float64]           # (R, 4, 3) order: leading inboard, leading outboard,
                                           #   aft outboard, aft inboard (the order of katz1991 §12.3)
    collocation: NDArray[np.float64]       # (R, 3)
    normals: NDArray[np.float64]           # (R, 3) unit, toward the upper side
    area_m2: NDArray[np.float64]           # (R,) area of the panel (from `nodes`)
    te_ring: NDArray[np.int64]             # (S,) the last chordwise ring of each strip
    te_nodes: NDArray[np.float64]          # (S, 2, 3) the two trailing-edge nodes of each strip
    strip_part: NDArray[np.int64]          # (S,)
    strip_width_m: NDArray[np.float64]     # (S,)
    strip_chord_m: NDArray[np.float64]     # (S,) mean chord of the strip
    group_frames: tuple[Frame, ...]        # (G,)
    flap_signals: tuple[Signal, ...]       # (F,)
    hinge_point: NDArray[np.float64]       # (F, 3) a point of the hinge line
    hinge_axis: NDArray[np.float64]        # (F, 3) unit; a positive angle about it moves the
                                           #   trailing edge toward the lower side
    joint_signals: tuple[Signal, ...]      # the joint signals of the frame tree

    def geometry(self, angles: Mapping[Signal, float] | None = None) -> Geometry: ...

@dataclass(frozen=True, eq=False)
class Geometry:
    """The moved arrays at one set of joint and flap angles. Same shapes as in Layout."""
    corners: NDArray[np.float64]           # (R, 4, 3)
    collocation: NDArray[np.float64]       # (R, 3)
    normals: NDArray[np.float64]           # (R, 3) the surface normals (in the matrix)
    normals_kinematic: NDArray[np.float64] # (R, 3) rotated by the flap angle behind a hinge
    te_nodes: NDArray[np.float64]          # (S, 2, 3)
    flap_arm_m: NDArray[np.float64]        # (R,) distance of the collocation point behind its
                                           #   hinge line, 0 for a ring with no flap

def layout(vessel: Vessel[Any], mesh: Mesh) -> Layout: ...
```

A missing angle is 0. `geometry` moves each group with `vessel.frames.motion(frame, angles)` (one pose for each group, applied to all its rows at once). `normals_kinematic` is `normals` rotated by the flap angle about `hinge_axis` for the rings with `ring_flap >= 0`.

- [ ] **Step 1: Write the failing tests** in `tests/solver/test_layout.py`:

```python
def test_layout_counts_and_order_of_the_reference_boat():
    vessel, mesh = _reference()          # hs.reference_boat(), plan dt 5 ms, 6 m/s, range (4, 10)
    lay = layout(vessel, mesh)
    rings = sum(mesh.of(p).collocation.shape[0] * mesh.of(p).collocation.shape[1]
                for p in vessel.lifting_parts())
    assert lay.corners.shape == (rings, 4, 3)
    assert lay.part_names == tuple(p.name for p in vessel.lifting_parts())
    assert lay.te_ring.shape == lay.strip_width_m.shape
    first = mesh.of(vessel.lifting_parts()[0])
    np.testing.assert_allclose(lay.collocation[: first.collocation[0].shape[0]], first.collocation[0])

def test_corner_order_gives_the_upper_normal_with_a_minus_sign():
    # katz1991 §12.3 order: the right-hand normal of the corner loop is -normals
    lay = layout(*_reference())
    a, b, c, d = (lay.corners[:, k] for k in range(4))
    loop = np.cross(c - a, d - b)
    assert np.all(np.sum(loop * lay.normals, axis=1) < 0.0)

def test_geometry_moves_a_group_as_the_frame_tree_does():
    vessel, mesh = _reference()
    lay = layout(vessel, mesh)
    p = vessel.parts
    angles = {p.rake.angle: 0.05, p.yaw.angle: -0.03}
    geo = lay.geometry(angles)
    part = p.elevator
    pose = vessel.frames.motion(part.frame, angles)
    rows = lay.ring_part == lay.part_names.index(part.name)
    np.testing.assert_allclose(geo.collocation[rows], pose.apply(lay.collocation[rows]), atol=1e-12)
    np.testing.assert_allclose(np.linalg.norm(geo.normals, axis=1), 1.0, atol=1e-12)

def test_positive_flap_angle_turns_the_kinematic_normal_toward_the_stern():
    # CONVENTIONS: a positive flap angle moves the trailing edge toward the lower side (+z for a
    # level foil). The flap surface then runs from the hinge aft and down, and its upper normal
    # (-z at zero angle) leans aft: (-sin(beta), 0, -cos(beta)) for a level foil.
    vessel, mesh = _reference()
    lay = layout(vessel, mesh)
    geo = lay.geometry({vessel.parts.flap_port.angle: 0.1})
    rows = lay.ring_flap == lay.flap_signals.index(vessel.parts.flap_port.angle)
    assert rows.any()
    turned = geo.normals_kinematic[rows] - geo.normals[rows]
    assert np.all(turned[:, 0] < 0.0)
    np.testing.assert_allclose(geo.normals_kinematic[~rows], geo.normals[~rows])
    np.testing.assert_allclose(geo.normals[rows], lay.geometry().normals[rows])  # matrix normals stay
    assert np.all(geo.flap_arm_m[rows] > 0.0) and np.all(geo.flap_arm_m[~rows] == 0.0)

def test_areas_sum_to_the_lattice_area():
    vessel, mesh = _reference()
    lay = layout(vessel, mesh)
    for index, part in enumerate(vessel.lifting_parts()):
        nodes = mesh.of(part).nodes
        d1 = nodes[1:, 1:] - nodes[:-1, :-1]
        d2 = nodes[1:, :-1] - nodes[:-1, 1:]
        want = 0.5 * np.linalg.norm(np.cross(d1, d2), axis=-1).sum()
        assert lay.area_m2[lay.ring_part == index].sum() == pytest.approx(want, rel=1e-12)
```

- [ ] **Step 2: Run** `pixi run pytest tests/solver/test_layout.py -q`. Expected: FAIL, `hydrosandbox.solver` not found.
- [ ] **Step 3: Implement** `layout` and `Layout.geometry`. Rings are stored strip by strip, leading edge first. The corner order is `[i, j] -> [i + 1, j] -> [i + 1, j + 1] -> [i, j + 1]` of `LatticeMesh.ring_nodes` (span index `i`, chord index `j`). The hinge line of a flap goes through the nodes `nodes[i, hinge_index]` of its first and last strip; its direction is chosen so that the rule of `hinge_axis` holds.
- [ ] **Step 4: Update** the layer table of `tests/test_import_boundary.py` and add the sentence on the sign of `gamma` to `hs.CONVENTIONS`. Run `pixi run test`, `pixi run lint`, `pixi run typecheck`. Expected: all pass.
- [ ] **Step 5: Commit.**

---

### Task 2: Reference kernels, assembly and the steady solve

**Files:**
- Create: `src/hydrosandbox/solver/reference/__init__.py`, `src/hydrosandbox/solver/reference/kernels.py`
- Test: `tests/solver/test_kernels.py`

**Interfaces:**
- Consumes: `Geometry` of Task 1.
- Produces:

```python
CUTOFF = 1e-12
"""A segment gives no velocity at a point whose distance to its line, over the segment length,
is below this value. Numerical guard (the velocity of a straight filament on its own line is
zero by symmetry); the cut-off idea is the VORING routine of katz1991 §10.4.5."""

def segment_velocity(points, start, end) -> NDArray[np.float64]:
    """Velocity at `points` (P, 3) of straight segments start -> end (Q, 3) with unit
    circulation: (P, Q, 3). Biot-Savart, katz1991 Eq. 10.115."""

def ring_velocity(points, corners) -> NDArray[np.float64]:
    """Velocity at `points` (P, 3) of rings (Q, 4, 3) with unit circulation: (P, Q, 3)."""

def assemble(collocation, normals, corners) -> NDArray[np.float64]:
    """a[k, l] = velocity at collocation k of ring l with unit gamma, dot normals[k]
    (katz1991 Eq. 13.143a). Shape (R, R)."""

def straight_wake(geometry: Geometry, te_ring, direction, length_m: float) -> NDArray[np.float64]:
    """One wake ring behind each trailing-edge ring, from its aft corners along the unit
    vector `direction` over `length_m`: (S, 4, 3), in the corner order of the bound rings."""

def solve_steady(geometry, te_ring, onset, wake_corners) -> NDArray[np.float64]:
    """gamma (R,) of the steady problem: each wake ring has the circulation of its
    trailing-edge ring (katz1991 §12.3, the steady trailing-edge condition, Eq. 12.19).
    `onset` (R, 3) is the fluid velocity relative to each collocation point without the
    induced part. Uses `geometry.normals` in the matrix and `geometry.normals_kinematic`
    on the right-hand side."""
```

`ring_velocity` with `gamma > 0` in the sign of Global Constraints: the four segments run in the corner order of `Layout.corners`.

- [ ] **Step 1: Write the failing tests** in `tests/solver/test_kernels.py`:

```python
def test_long_segment_gives_the_line_vortex_velocity():
    # an infinite line vortex: |v| = gamma / (2 pi r), katz1991 Eq. 2.69 (3.8 in 2-D form)
    start, end = np.array([[0.0, -1e4, 0.0]]), np.array([[0.0, 1e4, 0.0]])
    v = segment_velocity(np.array([[0.3, 0.0, 0.0]]), start, end)[0, 0]
    assert np.linalg.norm(v) == pytest.approx(1.0 / (2.0 * np.pi * 0.3), rel=1e-7)
    assert abs(v[0]) < 1e-15 and abs(v[1]) < 1e-15

def test_square_ring_centre_velocity():
    # four segments of side a seen from the centre: |v| = 2 sqrt(2) gamma / (pi a)
    a = 0.4
    ring = np.array([[[0, 0, 0], [0, a, 0], [-a, a, 0], [-a, 0, 0]]], dtype=float)
    v = ring_velocity(np.array([[-a / 2, a / 2, 0.0]]), ring)[0, 0]
    assert np.linalg.norm(v) == pytest.approx(2.0 * np.sqrt(2.0) / (np.pi * a), rel=1e-12)

def test_positive_gamma_induces_downwash_behind_the_leading_segment():
    # a ring in the plane z = 0, leading segment first along +y, body z down: positive gamma
    # (lift toward -z) gives a velocity toward +z (down) at the ring centre.
    a = 0.4
    ring = np.array([[[0, 0, 0], [0, a, 0], [-a, a, 0], [-a, 0, 0]]], dtype=float)
    assert ring_velocity(np.array([[-a / 2, a / 2, 0.0]]), ring)[0, 0, 2] > 0.0

def test_a_point_on_a_segment_line_gets_no_velocity_from_it():
    v = segment_velocity(np.array([[0.0, 0.5, 0.0], [0.0, 2.0, 0.0]]),
                         np.array([[0.0, 0.0, 0.0]]), np.array([[0.0, 1.0, 0.0]]))
    assert np.all(v == 0.0) and np.all(np.isfinite(v))

def test_far_field_of_a_ring_is_a_dipole():
    # at distance d >> a on the axis: |v| = gamma * area / (2 pi d^3)
    a, d = 0.1, 50.0
    ring = np.array([[[0, 0, 0], [0, a, 0], [-a, a, 0], [-a, 0, 0]]], dtype=float)
    v = ring_velocity(np.array([[-a / 2, a / 2, d]]), ring)[0, 0]
    assert abs(v[2]) == pytest.approx(a * a / (2.0 * np.pi * d**3), rel=1e-4)

def test_two_dimensional_flat_plate_has_the_thin_airfoil_circulation():
    # One strip of aspect ratio 2000, a straight wake of 1e5 chords. The lumped-vortex plate
    # (vortex at the quarter, collocation at three quarters of each panel: katz1991 §9.8,
    # §11.1.1) gives the thin-airfoil circulation pi c U sin(alpha). Finite span of the
    # stand-in: c / b = 5e-4. If one count of rings fails and the others pass, report it.
    for chordwise in (1, 4, 8):
        geo, lay = _plate(aspect_ratio=2000.0, chord_m=0.1, chordwise=chordwise, spanwise=1)
        alpha, speed = np.deg2rad(2.0), 6.0
        onset = np.tile(-speed * np.array([np.cos(alpha), 0.0, np.sin(alpha)]), (len(lay.corners), 1))
        wake = straight_wake(geo, lay.te_ring, np.array([-np.cos(alpha), 0.0, -np.sin(alpha)]), 1e4)
        gamma = solve_steady(geo, lay.te_ring, onset, wake)
        assert gamma[lay.te_ring[0]] == pytest.approx(np.pi * 0.1 * speed * np.sin(alpha), rel=2e-3)
        assert np.all(gamma > 0.0)
```

`_plate` is a test helper that makes a flat rectangular foil through the public path (`hs.Foil` with `hs.Airfoil.naca4("0012")`, sections at the two tips, `hs.MeshPlan`, `hs.mesh_unchecked`) and returns `layout(...).geometry()` and the layout. The quarter-chord line is on the body y axis.

- [ ] **Step 2: Run** `pixi run pytest tests/solver/test_kernels.py -q`. Expected: FAIL, module not found.
- [ ] **Step 3: Implement** the five functions. `solve_steady` adds the influence of each wake ring to the column of its trailing-edge ring and calls `np.linalg.solve`. The module docstring of `solver/reference/__init__.py` holds the phase table: `geometry` (Task 1), `assemble`, `right_side`, `solve`, `loads`, `wake_advance`, each with its function and "twin of the Warp kernel of the same name in stage 2b".
- [ ] **Step 4: Run** the tests, lint and typecheck. Expected: PASS.
- [ ] **Step 5: Commit.**

---

### Task 3: Loads

**Files:**
- Create: `src/hydrosandbox/solver/reference/loads.py`
- Modify: `src/hydrosandbox/solver/layout.py` (segment table, below)
- Test: `tests/solver/test_loads.py`

**Interfaces:**
- Consumes: `Layout`, `Geometry`, `ring_velocity`, `segment_velocity`.
- Produces, in `Layout` (made in `layout`):

```python
    seg_start: NDArray[np.float64]     # (M, 3) bound segments, body axes at zero angles
    seg_end: NDArray[np.float64]       # (M, 3)
    seg_plus: NDArray[np.int64]        # (M,) ring whose gamma counts with +
    seg_minus: NDArray[np.int64]       # (M,) ring whose gamma counts with -, or -1
    seg_strip: NDArray[np.int64]       # (M,) strip that takes the force
    seg_group: NDArray[np.int64]       # (M,)
```

and `Geometry.seg_start`, `Geometry.seg_end` (moved). The segments are: the leading segment of each ring (net circulation `gamma[ring] - gamma[ring ahead in the strip]`, or `gamma[ring]` in the first row: `walree1999` eq. 4.64), and each chordwise segment between two neighbour strips of a part or at a tip (net circulation: the difference of the two rings, or the one ring at a tip). A chordwise segment of the last row ends at the trailing-edge node, not at the aft corner. The aft segment of a trailing-edge ring is not a bound segment (it is the newest shed vortex, `katz1991` §13.12).

```python
@dataclass(frozen=True, eq=False)
class Loads:
    segment_force_n: NDArray[np.float64]   # (M, 3) body axes
    ring_unsteady_n: NDArray[np.float64]   # (R, 3)
    strip_force_n: NDArray[np.float64]     # (S, 3)
    part_wrench: NDArray[np.float64]       # (parts, 6) force and moment about the body origin
    total_wrench: NDArray[np.float64]      # (6,)

def loads(layout, geometry, gamma, gamma_rate, onset_at, wake_corners, wake_gamma,
          density_kgm3: float) -> Loads:
    """`onset_at(points) -> (P, 3)`: the fluid velocity relative to the body at `points`
    without the induced part. The velocity at the middle of each bound segment adds the
    velocity of all bound rings and all wake rings."""
```

Segment force: `density * cross(V_mid, gamma_net * (seg_end - seg_start))` with the segment direction such that a leading segment with positive `gamma` in a forward motion gives a force toward the upper side. Ring unsteady force: `density * gamma_rate * area_m2 * normals` (toward the upper side for a growing lift circulation: `katz1991` Eq. 13.36 has the same sign for the two terms). Its moment acts at the collocation point.

- [ ] **Step 1: Write the failing tests** in `tests/solver/test_loads.py`:

```python
def test_two_dimensional_plate_lift_and_no_drag():
    # 2-D thin airfoil: lift rho U Gamma = pi rho U^2 c sin(alpha) for each metre of span,
    # normal to the onset flow; no force along the flow (leading-edge suction is in the
    # Kutta-Joukowski form: walree1999 §4.5).
    rho, speed, chord, alpha = 1025.0, 6.0, 0.1, np.deg2rad(2.0)
    lay, geo, gamma, wake, onset_at = _steady_plate(2000.0, chord, 8, 1, speed, alpha)
    out = loads(lay, geo, gamma, np.zeros_like(gamma), onset_at, wake, gamma[lay.te_ring], rho)
    span = 2000.0 * chord
    wind = np.array([-np.cos(alpha), 0.0, -np.sin(alpha)])       # direction of the onset flow
    up = np.array([-np.sin(alpha), 0.0, np.cos(alpha)]) * -1.0    # normal to it, toward -z
    force = out.total_wrench[:3]
    assert force @ up == pytest.approx(np.pi * rho * speed**2 * chord * np.sin(alpha) * span, rel=3e-3)
    assert abs(force @ wind) < 2e-3 * abs(force @ up)
    assert force[2] < 0.0                                         # lift is toward -z

def test_finite_wing_has_induced_drag_against_the_motion():
    lay, geo, gamma, wake, onset_at = _steady_plate(6.0, 0.1, 4, 12, 6.0, np.deg2rad(4.0))
    out = loads(lay, geo, gamma, np.zeros_like(gamma), onset_at, wake, gamma[lay.te_ring], 1025.0)
    assert out.total_wrench[0] < 0.0 and out.total_wrench[2] < 0.0
    assert abs(out.total_wrench[1]) < 1e-9 * abs(out.total_wrench[2])   # symmetric wing
    np.testing.assert_allclose(out.strip_force_n.sum(axis=0), out.total_wrench[:3], rtol=1e-12)

def test_unsteady_term_has_the_direction_of_the_upper_normal():
    lay, geo, gamma, wake, onset_at = _steady_plate(6.0, 0.1, 4, 12, 6.0, np.deg2rad(4.0))
    rate = np.full_like(gamma, 2.0)
    out = loads(lay, geo, gamma, rate, onset_at, wake, gamma[lay.te_ring], 1025.0)
    np.testing.assert_allclose(out.ring_unsteady_n, 1025.0 * 2.0 * lay.area_m2[:, None] * geo.normals)

def test_wrench_moment_is_about_the_body_origin():
    # the same wing moved 1 m forward: the same force, pitch moment changed by -1 m * Fz
    a = _wrench_of_plate(offset_x_m=0.0)
    b = _wrench_of_plate(offset_x_m=1.0)
    np.testing.assert_allclose(a[:3], b[:3], rtol=1e-9)
    assert b[4] - a[4] == pytest.approx(-1.0 * a[2], rel=1e-6)
```

- [ ] **Step 2: Run** the tests. Expected: FAIL, module not found.
- [ ] **Step 3: Implement** the segment table and `loads`. One call of `ring_velocity` gives the induced velocity at all segment middles.
- [ ] **Step 4: Run** `pixi run test`, lint, typecheck. Expected: PASS.
- [ ] **Step 5: Commit.**

---

### Task 4: The march, with the ring wake

**Files:**
- Create: `src/hydrosandbox/solver/reference/march.py`
- Test: `tests/solver/test_march.py`

**Interfaces:**
- Consumes: Tasks 1 to 3.
- Produces:

```python
@dataclass(frozen=True, eq=False)
class MarchInput:
    """Arrays over the N steps of a run, made by the simulator from a case."""
    nu: NDArray[np.float64]                 # (N, 6) body velocities u v w p q r at each step
    angles: tuple[Mapping[Signal, float], ...]   # (N,) joint and flap angles at each step
    gust: Callable[[NDArray[np.float64], float], NDArray[np.float64]] | None
    # gust(points_body (P, 3), time_s) -> velocity of the water (P, 3) in body axes, or None

@dataclass(frozen=True, eq=False)
class MarchOutput:
    time_s: NDArray[np.float64]             # (K,) K <= N steps done
    gamma: NDArray[np.float64]              # (K, R)
    part_wrench: NDArray[np.float64]        # (K, parts, 6)
    strip_force_n: NDArray[np.float64]      # (K, S, 3)
    wake_corners: NDArray[np.float64]       # (W, 4, 3) at the last step
    wake_gamma: NDArray[np.float64]         # (W,)
    geometry: Geometry                      # at the last step
    health: tuple[str, ...]

def march(layout: Layout, inputs: MarchInput, *, dt_s: float, te_fraction: float,
          wake_length_m: float, density_kgm3: float) -> MarchOutput: ...
```

The step, in this order (each line is one phase of the table of Task 2):

1. `geometry`: `layout.geometry(angles[n])`. The velocity of a point `r` of the body relative to the water is `nu[:3] + cross(nu[3:], r)`; the onset at `r` is its negative, plus the gust. A collocation point of a moved group adds the velocity of its own motion relative to the body, as the backward difference of its position over `dt_s` (0 at the first step). A ring behind a hinge adds `flap_rate * flap_arm_m` along its kinematic normal, with the sign that a growing positive flap angle moves the surface toward the lower side.
2. `wake_advance`: each wake point moves by `dt_s` times the onset at that point (body motion only, no gust, no induced part). The aft corners of each trailing-edge ring go to `te_node + te_fraction * dt_s * onset(te_node)`. A new wake row is made between these aft corners and the aft corners of the last step after their move, with `gamma` of the trailing-edge rings at the last step (`katz1991` Eq. 13.142). At the first step there is no wake ring. Rows whose leading points are farther than `wake_length_m` from their trailing edge are dropped.
3. `assemble`: with the new aft corners. When no joint angle changed since the last step and the onset at the trailing edge did not change, the stored matrix and its inverse are used again.
4. `right_side`: `-(onset + wake velocity) . n` (`katz1991` Eq. 13.145), with `normals_kinematic` for the onset part and `normals` for the wake part.
5. `solve`.
6. `loads`, with `gamma_rate = (gamma - gamma_last) / dt_s` (0 at the first step: `walree1999` eq. 4.69 has no value there).

A motion with `nu[0] <= 0` at a step: the aft corners stay at the trailing-edge nodes for that step, no wake row is made, and `health` gets `"step <n>: no forward motion, no wake shed"`. A not-a-number in `nu`, in an angle or in `gamma`: the march stops, returns the steps before it, and `health` gets `"step <n>: fault, not a number in <what>"`.

- [ ] **Step 1: Write the failing tests** in `tests/solver/test_march.py`:

```python
def test_first_step_has_no_wake_and_second_step_sheds_the_last_circulation():
    lay = _wing_layout(6.0, 0.1, 4, 12)
    out2 = march(lay, _straight(2, speed=6.0, alpha=np.deg2rad(4.0)), **SETTINGS)
    assert out2.wake_gamma.shape == (len(lay.te_ring),)
    np.testing.assert_allclose(out2.wake_gamma, out2.gamma[0, lay.te_ring])      # Eq. 13.142

def test_wake_rows_keep_their_circulation_and_move_with_the_onset():
    lay = _wing_layout(6.0, 0.1, 4, 12)
    out = march(lay, _straight(6, speed=6.0, alpha=0.05), **SETTINGS)
    strips = len(lay.te_ring)
    oldest = out.wake_gamma[-strips:]
    np.testing.assert_allclose(oldest, out.gamma[0, lay.te_ring])
    # the oldest row was shed at step 1 and moved 4 more steps: 4 * U * dt behind where it was made
    assert out.wake_corners[-strips:, :, 0].min() < lay.te_nodes[:, :, 0].min() - 4 * 6.0 * DT

def test_impulsive_start_settles_to_the_steady_solution():
    # The march must go to the straight-wake steady solve. A guard, not a band: in 2-D the
    # Wagner function is 1.2 % below 1 after 80 chords (bisplinghoff1955 eq. 5-372 at s = 160)
    # and a wing of finite span settles faster (katz1991 Fig. 13.34), so 1 % at 80 chords.
    lay = _wing_layout(6.0, 0.1, 4, 12)
    steady = _steady_wrench(lay, speed=6.0, alpha=np.deg2rad(4.0))
    error = []
    for chords in (20, 40, 80):
        out = march(lay, _straight(_steps_for(chords), 6.0, np.deg2rad(4.0)), **SETTINGS_LONG)
        error.append(abs(out.part_wrench[-1].sum(axis=0)[2] / steady[2] - 1.0))
    assert error[0] > error[1] > error[2] and error[2] < 1e-2

def test_lift_after_an_impulsive_start_grows_from_about_half_the_steady_lift():
    # katz1991 §13.7: the lift at t = 0+ "is exactly half of the steady-state lift"; it then
    # grows to the steady value. The exact curve is the band of Task 8. Here: the 2-D stand-in
    # (aspect ratio 2000, 8 rings, one strip), lift over the steady 2-D lift.
    lay = _wing_layout(2000.0, 0.1, 8, 1)
    alpha, speed, rho = np.deg2rad(1.0), 6.0, 1025.0
    out = march(lay, _straight(8 * 10, speed, alpha), dt_s=0.1 / (8 * speed), te_fraction=0.25,
                wake_length_m=20.0, density_kgm3=rho)
    lift = -out.part_wrench[:, 0, 2] * np.cos(alpha) + out.part_wrench[:, 0, 0] * np.sin(alpha)
    ratio = lift / (np.pi * rho * speed**2 * 0.1 * np.sin(alpha) * 200.0)
    assert 0.45 < ratio[4] < 0.75            # after half a chord of travel
    assert np.all(np.diff(ratio[4:]) > 0.0) and ratio[-1] < 1.0

def test_a_stopped_motion_sheds_no_wake_and_reports_it():
    lay = _wing_layout(6.0, 0.1, 4, 12)
    nu = np.zeros((3, 6)); nu[0, 0] = 6.0; nu[2, 0] = 6.0
    out = march(lay, MarchInput(nu, ({},) * 3, None), **SETTINGS)
    assert any("step 1: no forward motion" in line for line in out.health)
    assert np.all(np.isfinite(out.gamma))

def test_a_not_a_number_stops_the_march_and_keeps_the_steps_before():
    lay = _wing_layout(6.0, 0.1, 4, 12)
    nu = np.tile([6.0, 0, 0.2, 0, 0, 0], (5, 1)); nu[3, 2] = np.nan
    out = march(lay, MarchInput(nu, ({},) * 5, None), **SETTINGS)
    assert out.gamma.shape[0] == 3 and "step 3: fault" in out.health[-1]

def test_wake_longer_than_the_limit_is_dropped():
    lay = _wing_layout(6.0, 0.1, 4, 12)
    out = march(lay, _straight(60, 6.0, 0.05), dt_s=DT, te_fraction=0.25,
                wake_length_m=0.3, density_kgm3=1025.0)
    assert out.wake_corners[:, :, 0].min() > lay.te_nodes[:, :, 0].min() - 0.3 - 2 * 6.0 * DT

def test_a_flap_step_gives_more_lift_and_a_moved_leg_changes_its_own_load():
    # A positive flap angle moves the trailing edge down: more lift, Fz more negative.
    vessel, mesh = _reference()
    lay = layout(vessel, mesh)
    p = vessel.parts
    nu = np.tile([6.0, 0.0, 0.1, 0.0, 0.0, 0.0], (40, 1))
    flap = tuple({p.flap_port.angle: 0.05, p.flap_stbd.angle: 0.05} if n >= 10 else {}
                 for n in range(40))
    base = march(lay, MarchInput(nu, ({},) * 40, None), **SETTINGS_BOAT)
    with_flap = march(lay, MarchInput(nu, flap, None), **SETTINGS_BOAT)
    front = lay.part_names.index(p.front_foil.name)
    np.testing.assert_allclose(with_flap.part_wrench[:10], base.part_wrench[:10])
    assert with_flap.part_wrench[-1, front, 2] < base.part_wrench[-1, front, 2]
    # a yaw of the aft leg gives a side force on the rudder (none at zero yaw)
    yaw = tuple({p.yaw.angle: 0.05} for _ in range(40))
    turned = march(lay, MarchInput(nu, yaw, None), **SETTINGS_BOAT)
    rudder = lay.part_names.index(p.rudder.name)
    assert abs(base.part_wrench[-1, rudder, 1]) < 1e-6 * abs(base.part_wrench[-1, front, 2])
    assert abs(turned.part_wrench[-1, rudder, 1]) > 1e-3 * abs(base.part_wrench[-1, front, 2])
```

`SETTINGS_BOAT = dict(dt_s=0.005, te_fraction=0.25, wake_length_m=3.0, density_kgm3=1025.0)`. If the frame of the rudder of the reference boat does not hold the yaw joint, use the joint signal that its frame tree gives for that part. `DT = 0.1 / (4 * 6.0)` (dt = c / (N U) for chord 0.1 m, 4 rings, 6 m/s: `walree1999` eq. 5.2); `SETTINGS = dict(dt_s=DT, te_fraction=0.25, wake_length_m=5.0, density_kgm3=1025.0)`; `SETTINGS_LONG` is the same with `wake_length_m=20.0`. `_straight(n, speed, alpha)` is a `MarchInput` of `n` steps with `nu = (speed cos(alpha), 0, speed sin(alpha), 0, 0, 0)` and no angle; `_steps_for(chords)` is `4 * chords`.

- [ ] **Step 2: Run** the tests. Expected: FAIL, module not found.
- [ ] **Step 3: Implement** `march` as the six phases. The wake is a pair of arrays that grows by one row a step (preallocate for `N` rows; drop from the old end).
- [ ] **Step 4: Run** `pixi run test`, lint, typecheck. Expected: PASS, and `pixi run test` stays under 90 s.
- [ ] **Step 5: Commit.**

---

### Task 5: Cases, results and `hs.build`

**Files:**
- Create: `src/hydrosandbox/case/__init__.py`, `case/laws.py`, `case/cases.py`, `case/result.py`, `src/hydrosandbox/sim/__init__.py`, `sim/config.py`, `sim/simulator.py`
- Modify: `src/hydrosandbox/__init__.py` (exports), the module that holds the table of document kinds (find it from `hs.to_document`; follow the way `MeshPlan.id` and `Mesh.made_by` reach it, with no import against the layer table), `scripts/interface_summary.py` if it lists subpackages, `docs/interface.md` (made again), `README.md` (a section "Run a case", with code that the README test runs)
- Test: `tests/case/test_cases.py`, `tests/sim/test_simulator.py`, `tests/typing/` (one line that pyright must refuse: a string as a key of a case)

**Interfaces:**
- Consumes: `layout`, `solve_steady`, `straight_wake`, `loads`, `march`, `hs.flight`, handles (`Signal`, `Quantity`), `hs.to_document`, `hs.identity`.
- Produces (all frozen records with `declared_at`, documents and identities as in stage 1):

```python
# case/laws.py: a value in time
class Hold:   value: float
class Sine:   mean: float; amplitude: float; frequency_hz: float; phase_rad: float = 0.0
              # value(t) = mean + amplitude * sin(2 pi frequency_hz t + phase_rad)
class Step:   before: float; after: float; at_s: float          # `after` from t >= at_s
class Samples: time_s: tuple[float, ...]; values: tuple[float, ...]   # linear between samples
Law = Hold | Sine | Step | Samples
def law_values(law: Law | float, time_s: NDArray[np.float64]) -> NDArray[np.float64]: ...

# case/cases.py
class SineGust:
    """A frozen sinusoidal gust: water velocity amplitude_ms * cos(2 pi (X . along) /
    wavelength_m + phase_rad), X in axes fixed to the water that are the body axes at t = 0."""
    amplitude_ms: Vec3; wavelength_m: float; along: Vec3 = (1.0, 0.0, 0.0); phase_rad: float = 0.0

class Captive:
    """Body velocities and joint angles that are held. `motion` maps flight quantities
    (surge, sway, heave, roll_rate, pitch_rate, yaw_rate) to values; a quantity that is not
    given is 0. `angles` maps joint and flap angle signals to values."""
    def __init__(self, motion: Mapping[Quantity, float],
                 angles: Mapping[Signal, float] | None = None, *, declared_at: str | None = None)

class Prescribed:
    def __init__(self, motion: Mapping[Quantity, Law | float],
                 angles: Mapping[Signal, Law | float] | None = None, *, duration_s: float,
                 gust: SineGust | None = None, declared_at: str | None = None)

# case/result.py
class PartLoads:  wrench_body: NDArray[np.float64]      # (6,) settled, or (K, 6) in time
                  strip_force_n: NDArray[np.float64]    # (strips, 3) or (K, strips, 3)
class Result:
    time_s: NDArray[np.float64] | None        # None for a settled result
    total_wrench_body: NDArray[np.float64]    # (6,) or (K, 6)
    health: tuple[str, ...]
    step_time_s: float                        # mean wall time of one flow step
    made_by: Mapping[str, str]                # vessel, mesh_plan, config, case identities,
                                              #   engine "reference-numpy", version
    fields: Fields                            # corners, gamma, wake_corners, wake_gamma (last step)
    @property
    def loads(self) -> LoadsView              # .of(part: LiftingPart) -> PartLoads
    def document(self) -> dict[str, Any]

# sim/config.py
class Lattice:  te_fraction: float = 0.25; wake_length_m: float | None = None   # 0.2 after the run (design 19.10)
                # None: 2 times the largest span of a lifting part (design 9.3)
class Config:   dt_s: float; model: Lattice = Lattice(); density_kgm3: float = 1025.0
                # density_kgm3 moves to the sea record when the sea arrives (stage 5)

# sim/simulator.py
def build(vessel: Vessel[Any], mesh: Mesh, config: Config) -> Simulator
class Simulator:
    id: str;  layout: Layout
    def document(self) -> dict[str, Any]
    def captive(self, case: Captive | Mapping[Quantity, float]) -> Result     # straight wake
    def prescribed(self, case: Prescribed) -> Result                          # the march
```

`captive` is one steady solve with a straight wake along the onset direction at the body origin, of length 100 times the largest span of a lifting part (a geometric margin: the downwash of the far end of a horseshoe of span b at distance L is of order `(b / L)^2` of that of its near end; 1e-4 at 100 spans), then `loads` with `gamma_rate = 0`. `prescribed` samples the laws at `t = n * dt_s`, `n = 0 .. floor(duration_s / dt_s)`, and calls `march`.

Refusals (each an `InvalidDefinition` or `UnknownKeys`, all wrong keys in one error):
- `te_fraction` outside 0.2 to 0.3: "outside the range of `katz1991` §13.12".
- a motion key that is not one of the six body velocity quantities. For `height`, `down`, `position`, `pitch`, `roll`, `q`: "stage 2 runs in unbounded water: height and attitude have no effect. Give the body velocities (surge, sway, heave) and the rates."
- an angle key that is not a joint signal or a flap angle signal of the vessel of the simulator; an angle outside the `limits_rad` of its servo.
- `Captive` with no forward speed (`surge <= 0`).
- a `SineGust` with a motion that has a rate (roll, pitch or yaw rate not 0): "a gust needs a motion with no rotation in stage 2a".
- `config.dt_s` that differs from `mesh.plan.dt_s`: both values in the text.
- a `mesh` that was not made for this `vessel` (`mesh.vessel_id != vessel.id`).

- [ ] **Step 1: Write the failing tests.** `tests/case/test_cases.py`:

```python
def test_laws_give_their_values():
    t = np.array([0.0, 0.5, 1.0, 1.5])
    np.testing.assert_allclose(law_values(hs.Hold(2.0), t), 2.0)
    np.testing.assert_allclose(law_values(hs.Step(0.0, 1.0, at_s=1.0), t), [0, 0, 1, 1])
    np.testing.assert_allclose(law_values(hs.Sine(1.0, 2.0, frequency_hz=0.5), t), [1, 3, 1, -1], atol=1e-12)
    np.testing.assert_allclose(law_values(hs.Samples((0.0, 1.0), (0.0, 4.0)), t), [0, 2, 4, 4])
    np.testing.assert_allclose(law_values(3.0, t), 3.0)

def test_a_case_converts_to_a_document_and_back_with_the_same_identity():
    p = hs.reference_boat().parts
    case = hs.Prescribed({hs.flight.surge: 6.0, hs.flight.heave: hs.Sine(0.0, 0.1, frequency_hz=2.0)},
                         {p.flap_port.angle: hs.Step(0.0, 0.05, at_s=0.1)}, duration_s=0.5)
    doc = hs.to_document(case)
    again = hs.from_document(doc)
    assert hs.identity(hs.to_document(again)) == hs.identity(doc)
    assert doc["kind"] == "Prescribed"

def test_attitude_and_height_are_refused_with_the_reason():
    with pytest.raises(hs.InvalidDefinition, match="unbounded water") as error:
        hs.Captive({hs.flight.surge: 6.0, hs.flight.pitch: 0.02, hs.flight.height: 0.3})
    assert set(error.value.data["keys"]) == {"pitch", "height"}
```

`tests/sim/test_simulator.py`:

```python
def test_captive_of_the_reference_boat_gives_lift_and_drag_signs():
    vessel = hs.reference_boat()
    plan = hs.MeshPlan.for_vessel(vessel, dt_s=0.005, reference_speed_ms=6.0, speed_range_ms=(4.0, 10.0))
    sim = hs.build(vessel, hs.mesh(vessel, plan), hs.Config(dt_s=0.005))
    out = sim.captive({hs.flight.surge: 6.0, hs.flight.heave: 0.2})
    assert out.time_s is None and out.total_wrench_body.shape == (6,)
    assert out.total_wrench_body[2] < 0.0 and out.total_wrench_body[0] < 0.0
    front = out.loads.of(vessel.parts.front_foil)
    assert front.wrench_body[2] < 0.0
    assert out.made_by["engine"] == "reference-numpy" and out.made_by["vessel"] == vessel.id
    assert out.health == ()

def test_prescribed_gives_a_time_series_with_one_row_a_step():
    sim, vessel = _reference_sim()
    out = sim.prescribed(hs.Prescribed({hs.flight.surge: 6.0, hs.flight.heave: 0.2}, duration_s=0.1))
    assert out.time_s is not None and out.time_s.shape == (21,)
    assert out.total_wrench_body.shape == (21, 6)
    assert out.loads.of(vessel.parts.elevator).wrench_body.shape == (21, 6)
    assert out.step_time_s > 0.0

def test_wrong_keys_are_all_named_in_one_error():
    sim, vessel = _reference_sim()
    other = hs.Servo("other", time_constant_s=0.05, limits_rad=(-0.2, 0.2))
    with pytest.raises(hs.UnknownKeys) as error:
        sim.captive(hs.Captive({hs.flight.surge: 6.0}, {other.angle: 0.1}))
    assert "other.angle" in str(error.value)
    with pytest.raises(hs.InvalidDefinition, match="limits_rad"):
        sim.captive(hs.Captive({hs.flight.surge: 6.0}, {vessel.parts.flap_port.angle: 1.0}))

def test_time_step_of_the_plan_and_of_the_configuration_must_agree():
    vessel = hs.reference_boat()
    plan = hs.MeshPlan.for_vessel(vessel, dt_s=0.005, reference_speed_ms=6.0, speed_range_ms=(4.0, 10.0))
    with pytest.raises(hs.InvalidDefinition, match="0.005") as error:
        hs.build(vessel, hs.mesh(vessel, plan), hs.Config(dt_s=0.004))
    assert "0.004" in str(error.value)

def test_te_fraction_outside_the_source_range_is_refused():
    with pytest.raises(hs.InvalidDefinition, match="katz1991"):
        hs.Lattice(te_fraction=0.5)

def test_gust_with_a_rotation_is_refused():
    sim, _ = _reference_sim()
    gust = hs.SineGust(amplitude_ms=(0.0, 0.0, -0.1), wavelength_m=2.0)
    with pytest.raises(hs.InvalidDefinition, match="no rotation"):
        sim.prescribed(hs.Prescribed({hs.flight.surge: 6.0, hs.flight.pitch_rate: 0.1},
                                     duration_s=0.1, gust=gust))

def test_simulator_identity_changes_with_the_configuration():
    a, _ = _reference_sim()
    b, _ = _reference_sim(density_kgm3=1000.0)
    assert a.id != b.id and "density_kgm3" in " ".join(hs.compare(a.document(), b.document()))
```

- [ ] **Step 2: Run** the tests. Expected: FAIL, `hs.Captive` not found.
- [ ] **Step 3: Implement** the records, `build` and `Simulator`. `hs.__all__` gains `Captive`, `Prescribed`, `SineGust`, `Hold`, `Sine`, `Step`, `Samples`, `Result`, `Config`, `Lattice`, `Simulator`, `build`.
- [ ] **Step 4: README.** Add the section "Run a case" (captive and prescribed on the reference boat, the text of what stage 2a is and is not: unbounded water, no viscous effect, reference engine in NumPy). Make `docs/interface.md` again. Add the typing test line.
- [ ] **Step 5: Run** `pixi run test`, lint, typecheck. Expected: PASS.
- [ ] **Step 6: Commit.**

---

### Task 6: Sourced reference formulas and the test wings

**Files:**
- Create: `src/hydrosandbox/validation/__init__.py`, `validation/analytic.py`, `validation/wings.py`, `validation/measure.py`
- Test: `tests/validation/test_analytic.py`, `tests/validation/test_wings.py`

**Interfaces:**
- Produces:

```python
# analytic.py  (numpy only; each docstring names its source)
def bessel_j(order: int, x: ArrayLike) -> NDArray[np.float64]     # orders 0 and 1, x > 0
def bessel_y(order: int, x: ArrayLike) -> NDArray[np.float64]
def theodorsen(k: ArrayLike) -> NDArray[np.complex128]
    # C(k) = H1(2)(k) / (H1(2)(k) + i H0(2)(k)), Hn(2) = Jn - i Yn: bisplinghoff1955 eq. 5-309, 5-310
def theodorsen_lift(k, *, heave_m: complex = 0, pitch_rad: complex = 0, axis_a: float,
                    semichord_m: float, speed_ms: float, density_kgm3: float) -> complex
    # complex amplitude of the lift for each metre of span, positive up, for
    # h = heave_m e^{i w t} (positive down) and alpha = pitch_rad e^{i w t} (positive nose up),
    # w = k U / b: bisplinghoff1955 eq. 5-311 with eq. 5-307
def sears_lift(k, *, gust_ms: complex, semichord_m, speed_ms, density_kgm3) -> complex
    # L = 2 pi rho U b w_G {C(k) [J0(k) - i J1(k)] + i J1(k)}, gust w_G e^{i w (t - x / U)}
    # positive up, x aft of the midchord: bisplinghoff1955 eq. 5-374, 5-376
def wagner(s: ArrayLike) -> NDArray[np.float64]
    # phi(s) = 1 + (2 / pi) Integral_0^inf (G(k) / k) cos(k s) dk, C = F + i G, s in semichords:
    # bisplinghoff1955 eq. 5-369, by quadrature
def elliptic_lift_slope(aspect_ratio: float) -> float          # 2 pi / (1 + 2 / AR): katz1991 Eq. 8.36
def elliptic_induced_drag(cl: float, aspect_ratio: float) -> float   # CL^2 / (pi AR): katz1991 Eq. 8.37
def flap_effectiveness(flap_chord_ratio: float) -> float
    # steady d(alpha) / d(beta) of a plain flap in thin-airfoil theory, the steady part of
    # bisplinghoff1955 eq. 5-298: (sqrt(1 - c^2) + arccos(c)) / pi with c = 1 - 2 * flap_chord_ratio

# wings.py  (public path only: hs.Foil, hs.Section, hs.Airfoil, hs.Vessel, hs.MeshPlan)
class TestWing(NamedTuple):  body: hs.RigidBody; wing: hs.Foil; flap: hs.Servo   # the flap is wired when flap_chord_ratio is given
def rectangular(*, aspect_ratio, chord_m, chordwise, spanwise, speed_ms, sweep_rad=0.0,
                camber_ratio=0.0, flap_chord_ratio=None) -> tuple[hs.Vessel[TestWing], hs.MeshPlan]
def elliptic(*, aspect_ratio, root_chord_m, chordwise, spanwise, speed_ms)
    -> tuple[hs.Vessel[TestWing], hs.MeshPlan]

# measure.py
def lift_drag(wrench_body, motion_nu) -> tuple[NDArray, NDArray]
    # force normal to and along the body velocity of the origin (lift positive toward -z side)
def harmonic(time_s, values, frequency_hz) -> complex
    # least-squares complex amplitude A of values ~ mean + Re(A e^{i w t}) over the last whole period
```

`rectangular`: `spanwise + 1` equal sections along body y, centred, the quarter-chord line through the body origin (sweep moves it aft with |y|); `dt_s = chord_m / (chordwise * speed_ms)` (`walree1999` eq. 5.2) and `speed_range_ms = (speed_ms, speed_ms)`; `PartPlan(chordwise, max_ring_aspect=<enough for one strip a segment>, tip_cosine=False)`. `camber_ratio` f/c gives a parabolic camber line with a zero-thickness-like section (use `hs.Airfoil.from_points` on a 1 % thick shape around the camber line; the lattice uses the mean line). `elliptic`: chord `root * sqrt(1 - (2 y / b)^2)`, the end sections at 0.995 of the half span.

- [ ] **Step 1: Write the failing tests** in `tests/validation/test_analytic.py`:

```python
def test_bessel_functions_keep_the_wronskian():
    x = np.array([0.01, 0.05, 0.25, 1.0, 5.0, 20.0])
    w = bessel_j(1, x) * bessel_y(0, x) - bessel_j(0, x) * bessel_y(1, x)
    np.testing.assert_allclose(w, 2.0 / (np.pi * x), rtol=1e-9)

def test_theodorsen_limits_and_the_value_of_the_source():
    assert abs(theodorsen(1e-6) - 1.0) < 1e-4
    assert abs(theodorsen(1e4) - 0.5) < 1e-3
    c = theodorsen(0.25)
    # walree1999 §1.6: "For a reduced frequency of k=0.25, the lift curve slope reduction is
    # 27% while the phase angle is 15 degrees."
    assert abs(c) == pytest.approx(0.73, abs=0.01)
    assert np.rad2deg(np.angle(c)) == pytest.approx(-15.0, abs=0.5)

def test_wagner_starts_at_one_half_and_goes_to_one():
    phi = wagner(np.array([1e-6, 2.0, 20.0, 400.0]))
    assert phi[0] == pytest.approx(0.5, abs=2e-3)          # katz1991 §13.7
    assert np.all(np.diff(phi) > 0.0) and phi[-1] == pytest.approx(1.0, abs=6e-3)
    # the two closed approximations of the source bracket the use of the function
    s = np.array([1.0, 4.0, 10.0])
    jones = 1 - 0.165 * np.exp(-0.0455 * s) - 0.335 * np.exp(-0.3 * s)     # eq. 5-371
    garrick = (s + 2) / (s + 4)                                             # eq. 5-372
    assert np.max(np.abs(wagner(s) - jones)) < 0.02 and np.max(np.abs(wagner(s) - garrick)) < 0.02

def test_sears_goes_to_the_steady_lift_at_low_frequency():
    lift = sears_lift(1e-6, gust_ms=0.1, semichord_m=0.05, speed_ms=6.0, density_kgm3=1025.0)
    assert lift.real == pytest.approx(2 * np.pi * 1025.0 * 6.0 * 0.05 * 0.1, rel=1e-4)

def test_theodorsen_lift_at_zero_frequency_is_the_steady_lift():
    lift = theodorsen_lift(1e-8, pitch_rad=0.02, axis_a=-0.5, semichord_m=0.05, speed_ms=6.0,
                           density_kgm3=1025.0)
    assert lift.real == pytest.approx(2 * np.pi * 1025.0 * 36.0 * 0.05 * 0.02, rel=1e-6)

def test_flap_effectiveness_limits():
    assert flap_effectiveness(1.0) == pytest.approx(1.0)
    assert flap_effectiveness(0.25) == pytest.approx((np.sqrt(0.75) + np.arccos(0.5)) / np.pi)
```

The 0.02 of the Wagner approximations is not a band of the solver: it is a guard on our quadrature against the two formulas that the source prints. If the quadrature is right and one of them is farther than 0.02, report it and keep the assertion on the nearer one.

`tests/validation/test_wings.py`: the rectangular wing has exactly `chordwise` by `spanwise` rings, equal strips, `mesh.plan.dt_s == chord / (chordwise * speed)`, its quarter-chord line through the origin; the camber of a `camber_ratio=0.025` wing shows in the lattice (the largest height of the mean surface over the chord is 0.025 within 2 %); the elliptic wing area is `pi * root * b / 4` within 1 %; `harmonic` recovers amplitude and phase of a made signal to 1e-10; `lift_drag` of a force along -z with a motion along +x gives lift = the force and drag = 0.

- [ ] **Step 2: Run** the tests. Expected: FAIL, module not found.
- [ ] **Step 3: Implement.** Bessel functions by numerical quadrature of their integral forms (`J_n(x) = (1 / pi) Integral_0^pi cos(n t - x sin t) dt`; `Y_n(x) = (1 / pi) Integral_0^pi sin(x sin t - n t) dt - (1 / pi) Integral_0^inf (e^{n t} + (-1)^n e^{-n t}) e^{-x sinh t} dt`). These are mathematical identities, not physics.
- [ ] **Step 4: Run** `pixi run test`, lint, typecheck. Expected: PASS.
- [ ] **Step 5: Commit.**

---

### Task 7: Steady bands

**Files:**
- Create: `tests/validation/test_steady_bands.py`, `scripts/validate_stage2a.py` (first part: the finer steady values), `tests/validation/data/stage2a_reference.json`
- Modify: `pixi.toml`, `pyproject.toml` (tasks and marker of "File structure")

**Interfaces:**
- Consumes: `validation.wings`, `validation.analytic`, `validation.measure`, `hs.build`, `sim.captive`.
- Produces: `stage2a_reference.json` with, for each finer case, its settings, the identities of its vessel and plan, and its values; the script writes it, the tests read it.

Bands (hard; approved by Denis on 2026-11-21; design section 19.7):

| Test | Case | Reference | Band |
|---|---|---|---|
| `test_rectangular_wing_8x16_against_16x32` | AR 6, uncambered, incidence 4 degrees | 16 x 32 of the JSON file | lift 1 %, induced drag 2 % (`walree1999` §3.2, §5.2) |
| `test_elliptic_wing_against_lifting_line` | AR 20, 8 x 32, incidence 2 degrees | `elliptic_lift_slope`, `elliptic_induced_drag` | lift slope 3 %, induced drag 3 % |
| `test_untapered_wings_of_aspect_ratio_4` | AR 4, 8 x 32, sweep 0 and 45 degrees, lift slope from incidences 1 and 3 degrees | 3.63 and 3.00 per radian (`katz1991` Fig. 12.17) | 2 % |

All three are `captive` cases at 6 m/s, chord 0.1 m, density 1025. Lift and drag from `lift_drag`; coefficients on the planform area.

- [ ] **Step 1: Write** `scripts/validate_stage2a.py --steady`: it runs the 16 x 32 rectangular case and writes its lift and induced drag coefficients into the JSON file.
- [ ] **Step 2: Write the three tests** (marker `validation_slow`), each with the numbers of the table as literals and the source in a comment.
- [ ] **Step 3: Run** `pixi run python scripts/validate_stage2a.py --steady`, then `pixi run test-validation`.
- [ ] **Step 4: Report the result of each band** with its numbers (value, reference, difference in percent). A band that fails stays failing: report it with what you measured about the cause (for example the effect of `tip_cosine`, of the spanwise count), and stop the task with status DONE_WITH_CONCERNS. Do not change a band or a resolution.
- [ ] **Step 5: Commit** (the tests, the script, the JSON file).

---

### Task 8: Unsteady bands

**Files:**
- Create: `tests/validation/test_unsteady_bands.py`
- Modify: `scripts/validate_stage2a.py` (`--unsteady`: the finer oscillating values), `tests/validation/data/stage2a_reference.json`

Bands (hard):

| Test | Case | Reference | Band |
|---|---|---|---|
| `test_theodorsen_heave` and `test_theodorsen_pitch` | 2-D stand-in (AR 2000, 8 x 1), k = 0.05, 0.10, 0.25; heave with a velocity amplitude of U tan(1 degree); pitch of 1 degree about the quarter chord | `theodorsen_lift` | amplitude 2 %, phase 2 degrees |
| `test_wagner` | 2-D stand-in, 8 x 1, impulsive start at incidence 1 degree | `wagner(2 U t / c)` times the steady lift | 3 % at each step with U t / c from 0.5 to 20 |
| `test_sears_gust` | 2-D stand-in, 8 x 1, `SineGust` upward amplitude 0.1 m/s, k = 0.05, 0.10, 0.25 | `sears_lift` | amplitude 2 %, phase 2 degrees |
| `test_oscillating_wing_8x16_against_16x32` | AR 6, mean incidence 4 degrees, heave and pitch as above at k = 0.20 | 16 x 32 of the JSON file | first-harmonic amplitude of the lift 1 %, of the force along the body x axis 1 % (`walree1999` §5.2, Fig. 5.4a) |
| `test_oscillating_wing_4x16_against_16x32` | same, 4 x 16 | 16 x 32 of the JSON file | first-harmonic amplitude of the lift 2.5 %, of the force along the body x axis 1 % (`walree1999` §5.2) |

The source does not state the mean incidence of its oscillating wing; a mean incidence is needed for the force along x to have a first harmonic, and 4 degrees is the incidence of the steady band of Task 7.

Settings of all cases: chord 0.1 m, 6 m/s, `dt_s = c / (N U)`, `te_fraction = 0.25` (0.2 after the ruling of the run, design 19.10). Reduced frequency `k = omega c / (2 U)`. A pitch case gives `surge = U cos(theta)`, `heave = U sin(theta)`, `pitch_rate = d theta / dt` as `Samples` laws at each step. Each oscillating run lasts 3 periods and is measured on the last one with `harmonic` (`walree1999` §5.2: start-up effects decay after one oscillation; at least 50 steps a period: with 8 rings and k of 0.25 or less a period has 100 steps or more). Wake length: 75 chords for the 2-D cases (`walree1999` §5.2: "more than sufficient"); 30 chords for the AR 6 cases at the three resolutions, with one run at 8 x 16 and 75 chords written to the JSON file to show the size of the truncation (it must be below 0.2 % of the lift amplitude; if not, report it and use 75 chords for all three). The phase of the gust is taken at the midchord (the midchord is a quarter chord aft of the body origin; set `phase_rad` of the gust for it). Each test states in a comment its mapping from the laws of the case to the complex amplitudes of the reference function (for example a heave velocity `W sin(w t)` is `h = (-W / w) e^{i w t}` in the real-part convention).

- [ ] **Step 1: Extend the script** (`--unsteady`): the 16 x 32 heave and pitch runs (about 20 minutes each on one core; run it in the background and wait for it), the 75-chord check run.
- [ ] **Step 2: Write the tests** (marker `validation_slow`) with the table values as literals.
- [ ] **Step 3: Run** the script, then `pixi run test-validation`.
- [ ] **Step 4: Report each band** with its numbers, as in Task 7. If the Wagner band fails only near U t / c = 0.5, run `te_fraction` 0.2 and 0.3 once, report the three curves, and stop: the choice of the fraction inside 0.2 to 0.3 is a ruling of the controller (`katz1991` §13.12 names this figure as the way to set it).
- [ ] **Step 5: Commit.**

---

### Task 9: The resolution record, the flap record, the cross-check, pictures

**Files:**
- Create: `src/hydrosandbox/export/result.py`, `docs/validation/stage2a.md`, `docs/validation/stage2a.json`, `scripts/crosscheck_ptera.py`
- Modify: `pixi.toml` (the `crosscheck` environment), `tests/test_import_boundary.py`, `scripts/validate_stage2a.py` (`--record`), `src/hydrosandbox/export/__init__.py`, `README.md` (a section "Validation" with the band table and a link to the record), `tests/export/test_result_export.py`

**Interfaces:**
- Produces: `hs.export.result(result: Result, folder: str | Path) -> list[Path]`: `lattice.vtp` (bound rings as quads with the cell data `gamma`, `part`) and `wake.vtp` (wake rings with `gamma`), display axes as the other exports, plus `index.json`.

The record (values declared, no band; the script writes the JSON file and makes the markdown table from it):

1. AR 6 wing, chordwise 2, 3, 4, 8 with 16 strips, against 16 x 32: steady lift and induced drag; lift amplitude and phase in heave and in pitch at k = 0.20.
2. The same with a cambered section (parabolic, f/c = 0.025; `walree1999` §5.2 case): chordwise 2, 3, 4, 8, 16 against 32, steady lift at zero incidence and heave amplitude at k = 0.20.
3. `te_fraction` 0.2, 0.25, 0.3 on the Wagner case: the largest difference from `wagner` for U t / c from 0.5 to 20.
4. The ratio U dt / (ring chord) of 0.5, 1 and 2 (the limits of the `step_ratio` gate) on the Theodorsen pitch case at k = 0.10 with 8 rings: amplitude and phase error.
5. Flap: 2-D stand-in with a flap of 0.25 chord, chordwise 4, 8, 16, 32 (the hinge on a ring edge): steady `d(alpha) / d(beta)` against `flap_effectiveness(0.25)`; the lift in time after a flap step of 2 degrees at 8 rings.
6. The saved craft: `captive` of `vessels/minipoc/project` at 6 m/s and of `vessels/kitefoil/project` at 4 m/s, heave for an incidence of 2 degrees: the wrench of each part, the mean wall time of one reference step in a 40-step `prescribed` run (for the record only; the reference is not the real-time engine).

7. Cross-check with Ptera Software, an independent code of the same method (unsteady ring vortex lattice after Katz and Plotkin, MIT licence, PyPI package `pterasoftware`; a copy of its source is in `references/pterasoftware`, which git ignores). The script `scripts/crosscheck_ptera.py` runs in the pixi environment `crosscheck` and writes its values into `docs/validation/stage2a.json`:
   - (a) AR 6 flat rectangular wing (the camber line of a NACA 0012), 8 x 16 rings with equal spacing in the two directions, chord 0.1 m, 6 m/s, `dt = c / (N U)`, an impulsive start at an incidence of 4 degrees, a prescribed (fixed) wake, Kutta-Joukowski loads: lift and induced drag coefficients at each step over 20 chords of travel, in the two codes. Record: the largest relative difference after 1 chord of travel, and the difference at the end.
   - (b) The same wing in heave at k = 0.20 about the mean incidence of 4 degrees (in Ptera Software: an oscillation of the position of the airplane), 3 periods: amplitude and phase of the first harmonic of the lift in the two codes.
   - Read in the Ptera Software source how it places the rings, the first wake row (its source names "a quarter of the distance traveled by the trailing edge") and how it sums the loads. Each difference from our scheme goes into the record page as one sentence. Do not change our solver to match; a difference above 1 % in (a) at the end of the run is a finding to report with its cause, if you can find it in an hour.

- [ ] **Step 0: The cross-check environment.** In `pixi.toml`: `[feature.crosscheck.pypi-dependencies]` with `pterasoftware` (pin the version that installs), `[environments] crosscheck = ["crosscheck"]`, and the task `crosscheck-ptera = "python scripts/crosscheck_ptera.py"` (run as `pixi run -e crosscheck crosscheck-ptera`). `pixi run test` in the default environment must not need it. Add `pterasoftware` to the forbidden imports of `src/` in `tests/test_import_boundary.py`.
- [ ] **Step 1: Write the failing test** `tests/export/test_result_export.py`: a `prescribed` run of the reference boat, `hs.export.result` writes two files and an index; read back with `pvpython` when it is on the path (skip if not): the cell count of `lattice.vtp` is the ring count, `gamma` has no not-a-number.
- [ ] **Step 2: Implement** the export and the `--record` part of the script.
- [ ] **Step 3: Run** `pixi run validate-2a` (all parts), `pixi run -e crosscheck crosscheck-ptera`, `pixi run test`, `pixi run test-validation`, lint, typecheck.
- [ ] **Step 4: Pictures.** Write the lattice and the wake of the oscillating AR 6 wing (pitch, k = 0.20, last step) and of the MiniPOC run to `~/claude-scratch/<date>/stage2a-pictures/` as PNG with `pvpython`, coloured by `gamma`. Look at each picture and say in the report what it shows (the wake is a flat sheet with alternating circulation at the wavelength `pi c / k`; no ring is twisted).
- [ ] **Step 5: README and record page.** The band table with the measured values; the record tables; one paragraph "What the record says about the working resolution" that states the measured error of 2, 3 and 4 chordwise rings without a judgement on what to do.
- [ ] **Step 6: Commit.**
