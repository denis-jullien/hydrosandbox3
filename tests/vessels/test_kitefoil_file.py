"""The kitefoil craft file `vessels/kitefoil/kitefoil.py` (stage 3, Task 9; design 6.1; rulings W5,
W9, W10). The craft file is in the axes of the CAD model (x aft, y to starboard, z up) at its
origin, so a point (x, y, z) of the file is the body point (-x, y, -z). The typed kitefoil
(`tests/data/crafts/kitefoil_typed`, the kitefoil of the deleted `define.py`) had its origin at
the point (0, 0.088, 0) of the file: its body point p is the body point p + (0, 0.088, 0) here.

The tests with no mark read the craft only: loading the file opens no STEP file. The tests with
the mark `cad_slow` cut the solids. They share one store folder (module scope), so the cuts are
made one time for the whole file: a first build is about 75 s (measured), then each mesh is
less than 1 s.
"""

import math
import sys
from pathlib import Path

import numpy as np
import pytest

import hydrosandbox as hs
from hydrosandbox.cad import solid_file
from hydrosandbox.cad.solid_file import SolidShape, SolidSource
from hydrosandbox.definition.parts import flap_range
from hydrosandbox.definition.shape import Station
from hydrosandbox.store import Store
from tests.built_crafts import typed_kitefoil

ROOT = Path(__file__).resolve().parents[2]
CRAFT_FILE = ROOT / "vessels" / "kitefoil" / "kitefoil.py"
STEP = ROOT / "vessels" / "kitefoil" / "assets" / "V05_final_view_003_clean2.STEP"
DEG = math.pi / 180.0
PLANE_Y_M = 0.088
"""The plane of symmetry of the craft: y = 88 mm of the CAD model (assets/SOURCES.md)."""
FLAP_END_Y_M = 0.08471
"""The ends of the elevator from the plane of symmetry (hydrosandbox2 kitefoil.py:109-112)."""

# One worker of pytest-xdist (`--dist loadgroup`) for the module: its tests share the cuts of the
# module fixtures `store` and `made` (one first build, about 65 s).
pytestmark = pytest.mark.xdist_group("kitefoil-file")


@pytest.fixture(scope="module")
def loaded() -> hs.Loaded:
    return hs.load(CRAFT_FILE)


@pytest.fixture(scope="module")
def typed() -> tuple[hs.Craft, hs.Solve]:
    return typed_kitefoil()


@pytest.fixture(scope="module")
def store(tmp_path_factory: pytest.TempPathFactory) -> Store:
    """One store for the cad_slow tests of this file. The memory of the process is emptied first:
    a cut near the seam of the stabiliser can depend on the cuts made before it in the session
    (`hydrosandbox.cad.solid_file`, rule K0)."""
    solid_file.forget()
    return Store(tmp_path_factory.mktemp("kitefoil_store"))


@pytest.fixture(scope="module")
def plain(loaded: hs.Loaded) -> hs.Solve:
    """The solve of the file on the reference engine with no drag tables (the kept tables need
    the `tables` environment)."""
    assert loaded.solve is not None
    # "none": the records of these checks are of before stage 5, in unbounded water (D1).
    return loaded.solve.with_(tables=None, engine="reference", free_surface="none")


def test_the_craft_file_loads_with_no_cad_work():
    solid_file.forget()
    before = solid_file.kernel_counts()
    loaded = hs.load(CRAFT_FILE)
    # The counts of the process are not set to 0 by `forget` (an earlier test can have cut):
    # the load adds nothing to them.
    assert solid_file.kernel_counts() == before
    for part in loaded.craft.lifting_parts():
        assert isinstance(part.source, SolidSource)
        assert part.source.path == "assets/V05_final_view_003_clean2.STEP"
        assert Path(part.source.located) == STEP


def test_the_parts_the_flap_and_the_actuator(loaded, typed):
    craft = loaded.craft
    assert craft.name == "kitefoil" and craft.axes == hs.Axes("-x", "+y", "-z")
    assert [(part.name, type(part).__name__) for part in craft.parts] == [
        ("front_wing", "Foil"), ("stabiliser", "Foil"), ("mast", "Strut"), ("fuselage", "Pod")]
    sources = {part.name: part.source for part in craft.lifting_parts()}
    assert {name: source.solid for name, source in sources.items()} == {
        "front_wing": "Skin mit Leitprofilen[1]", "stabiliser": "Skin mit Leitprofilen[2]",
        "mast": "Sweep-Körper[1]"}
    # The placement against the body axes (the craft turned it): the axes of the typed kitefoil,
    # and no move (the origin of the craft is the origin of the CAD model).
    for source in sources.values():
        assert (tuple(source.axes), source.at_m, source.unit) == (("-x", "+y", "-z"),
                                                                 (0.0, 0.0, 0.0), "mm")
    assert sources["front_wing"].inset_m is None and sources["stabiliser"].inset_m is None
    assert sources["mast"].inset_m == pytest.approx((0.0091245, 0.000501), abs=1e-12)
    assert all(part.ends_on is None and part.on is None for part in craft.lifting_parts())
    (flap,) = craft.part("stabiliser", hs.Foil).flaps
    assert (flap.name, flap.hinge_x_over_c, flap.eta) == ("elevator", 0.65, None)
    assert flap.span_m == (("stabiliser", (0.0987778646, 0.2696556083)),)
    assert flap.limits_rad == pytest.approx((0.0, 20.0 * DEG), abs=1e-15)
    (actuator,) = craft.actuators
    assert (actuator.name, actuator.drives, actuator.time_constant_s, actuator.limits) == (
        "elevator", (flap,), 0.02, None)
    assert loaded.params == ()
    solve = loaded.solve
    assert solve is not None and solve.tables == "kept"
    assert (solve.dt_s, solve.reference_speed_ms, solve.speed_range_ms) == (0.005, 4.0, (3.0, 5.0))
    assert solve.sampling == typed[1].sampling  # the default cut rule and tolerance


def test_the_body_and_the_pod_are_those_of_the_typed_kitefoil_moved(loaded, typed):
    # The body numbers of hydrosandbox2 are in the axes of the CAD model: the craft turns them
    # by index and sign as the typed kitefoil did, so the inertia is equal by bits and the
    # centre of gravity is moved by the 0.088 m of the origin only.
    craft, old = loaded.craft, typed[0]
    assert craft.body.mass_kg == old.body.mass_kg == pytest.approx(3.18133, abs=1e-5)
    assert craft.body.inertia_cg_kgm2 == old.body.inertia_cg_kgm2
    np.testing.assert_allclose(np.subtract(craft.body.cg_m, old.body.cg_m), [0.0, PLANE_Y_M, 0.0],
                               rtol=0.0, atol=1e-15)
    # The pod: the numbers of the typed kitefoil rounded to 0.1 micrometre (the largest change
    # measured: 4.8e-8 m); its axis goes from the nose (body x +0.057) along body -x.
    pod, old_pod = craft.part("fuselage", hs.Pod), old.part("fuselage", hs.Pod)
    np.testing.assert_allclose(np.subtract(pod.nose_m, old_pod.nose_m), [0.0, PLANE_Y_M, 0.0],
                               rtol=0.0, atol=5e-8)
    np.testing.assert_allclose(pod.stations, old_pod.stations, rtol=0.0, atol=5e-8)
    assert pod.nose_m[0] == pytest.approx(0.0568324, abs=1e-12)
    assert pod.nose_m[0] - pod.stations[-1][0] == pytest.approx(-0.5350012, abs=1e-7)


@pytest.mark.cad_slow
def test_the_flap_ends_are_the_ends_of_the_elevator_of_today(loaded, store):
    # `span_m` is measured from the port end of the stabiliser (ruling W10: the end nearer to
    # the plane y = 0 of the CAD model). The two numbers of the craft file are rounded to 1e-10 m
    # along the leading-edge line; the bound 1e-9 m is ten times that rounding.
    stabiliser = loaded.craft.part("stabiliser", hs.Foil)
    shape = stabiliser.shape
    assert isinstance(shape, SolidShape)
    ends = shape.chord_line(np.array([0.0, 1.0]), 0.0)
    assert abs(ends[0, 1]) < abs(ends[1, 1])  # the port end is nearer to y = 0
    low, high = flap_range(stabiliser, stabiliser.flaps[0])
    found = (shape.coordinate_at(low, store=store), shape.coordinate_at(high, store=store))
    assert found == (pytest.approx(PLANE_Y_M - FLAP_END_Y_M, abs=1e-9),
                     pytest.approx(PLANE_Y_M + FLAP_END_Y_M, abs=1e-9))


@pytest.mark.cad_slow
def test_the_craft_meshes_with_all_gates_passed(loaded, plain, store):
    made = hs.mesh(loaded.craft, plain, store=store)
    assert made.report.passed, made.report.table()
    counts: dict[str, int] = {}
    for result in made.report.results:
        counts[result.name] = counts.get(result.name, 0) + 1
    # One row of each gate for each lifting part (3), loft_volume_positive also for the pod, and
    # the gate source_distance of the solid kind: the blend within 0.01 of the mean chord of the
    # solid (measured: 0.003991, 0.005326 and 0.003095).
    assert counts == {"chordwise_min": 3, "junction_clearance": 3, "loft_min_thickness": 3,
                      "loft_volume_positive": 4, "normals": 3, "ring_aspect": 3,
                      "ring_min_width": 3, "source_distance": 3, "step_ratio": 3}, counts
    cuts = {name: made.shape_of(loaded.craft.part(name)).stations.size
            for name in ("front_wing", "stabiliser", "mast")}
    assert cuts == {"front_wing": 37, "stabiliser": 25, "mast": 11}  # Task 8, the same cuts


@pytest.mark.cad_slow
def test_a_captive_case_straight_ahead_has_drag_and_lift(loaded, plain, store):
    # 4 m/s straight ahead, every angle 0, reference engine, no drag tables, about the body
    # origin. Measured: force (-1.8211, -0.0599, -115.0579) N. The drag is the induced drag of
    # the lattice (no tables), the lift is toward -z (+z is down). The side force of a craft that
    # is symmetric within 1.4e-6 m (-0.0599 N, 5.2e-4 of the lift): cause not shown.
    made = hs.mesh(loaded.craft, plain, store=store)
    result = hs.build(loaded.craft, made, plain).captive(hs.Captive({hs.flight.surge: 4.0}))
    force = np.asarray(result.wrench().force_n)
    print(f"captive 4 m/s: force {force} N")
    assert force[0] < 0.0 and force[2] < 0.0


@pytest.mark.cad_slow
def test_the_same_motion_as_the_typed_kitefoil(loaded, plain, typed, store):
    # The case of Task 8: surge 4.0 m/s, heave 0.1 m/s, no rotation (so the velocity is the
    # same at both origins), no tables, reference engine. Both wrenches about the origin of the
    # CAD model: the body point (0, -0.088, 0) of the typed kitefoil. Measured: typed (1.083228,
    # -0.219909, -180.248071) N, (-15.961515, 21.488006, -0.105971) N m; craft file (1.002260,
    # -0.060084, -180.195300) N, (-15.892584, 21.515025, -0.127169) N m: the force differs by
    # 1.036e-3 of its size (Task 8 with the placement of define.py: 1.037e-3) and the moment by
    # 2.9e-3. The cause is the shape: the cuts that the solve chooses against the 40 stations by
    # hand of today (planes normal to the span axis, Task 8). Most of the force difference is the
    # side force (F_y -0.2199 N typed, -0.0601 N here: 73 % of the squared difference); the cause
    # of each side force is not shown. The bounds are two times the
    # measured differences. An origin taken at the wrong place moves the roll moment by
    # 0.088 m x 180 N = 15.9 N m, far outside them.
    case = hs.Captive({hs.flight.surge: 4.0, hs.flight.heave: 0.1})
    old, old_solve = typed
    old_solve = old_solve.with_(engine="reference")
    before = hs.build(old, hs.mesh(old, old_solve), old_solve).captive(case).wrench()
    before = before.about([0.0, -PLANE_Y_M, 0.0])
    now = hs.build(loaded.craft, hs.mesh(loaded.craft, plain, store=store), plain).captive(
        case).wrench()
    force, moment = np.asarray(now.force_n), np.asarray(now.moment_nm)
    old_force, old_moment = np.asarray(before.force_n), np.asarray(before.moment_nm)
    print(f"force {force} N, typed {old_force} N; moment {moment} N m, typed {old_moment} N m")
    size = float(np.linalg.norm(old_force))
    assert float(np.linalg.norm(force - old_force)) / size <= 2.0 * 1.036e-3
    assert (float(np.linalg.norm(moment - old_moment)) / float(np.linalg.norm(old_moment))
            <= 2.0 * 2.9e-3)


@pytest.fixture(scope="module")
def made(loaded, plain, store) -> hs.Mesh:
    return hs.mesh(loaded.craft, plain, store=store)


# The tests below come from tests/vessels/test_kitefoil.py (the typed kitefoil of the deleted
# define.py), on the craft file: the bounds of before, against the numbers measured on the blend
# of the cuts that the solve chooses.


@pytest.mark.cad_slow
def test_the_speed_range_is_the_range_of_use_inside_the_limits_with_a_margin(loaded, plain,
                                                                             made):
    """3.0 to 5.0 m/s, about the tank speeds 3.5 and 4.0 m/s. At each end the step ratio of each
    lifting part is inside the limits of the `step_ratio` gate by more than 1 % (measured: by
    28 % at the low end, by 64 % at the high end at least)."""
    from hydrosandbox.mesh.gates import step_ratios

    assert plain.dt_s == 0.005 and plain.reference_speed_ms == 4.0
    assert plain.speed_range_ms == (3.0, 5.0)
    low, high = plain.step_ratio_limits
    for part in loaded.craft.lifting_parts():
        for ratio in step_ratios(made.of(part), plain):
            assert 1.01 * low < ratio < high / 1.01, (part.name, ratio)


@pytest.mark.cad_slow
def test_the_normals_gate_judges_every_spanwise_pair_of_the_wing(loaded, made):
    """The tips of the wing curve down. The wing has no hard point inside, so its 16 strips go
    across the bends: the gate judges every spanwise pair of strips (15 of 15); no pair is left
    out."""
    lat = made.of(loaded.craft.part("front_wing", hs.Foil))
    assert lat.eta.size - 2 == 15
    (row,) = [r for r in made.report.results if r.name == "normals" and r.part == "front_wing"]
    assert row.passed and "15 of 15 spanwise pair(s) of strips judged" in row.message
    assert "left out" not in row.message


def _stations(made: hs.Mesh, part: hs.Foil | hs.Strut) -> list[Station]:
    """The station of each cut of the blend of `part`."""
    blend = made.shape_of(part)
    return [blend.station(float(eta)) for eta in blend.stations]


@pytest.mark.cad_slow
def test_the_numbers_of_the_cuts(loaded, made):
    craft = loaded.craft
    wing = _stations(made, craft.part("front_wing", hs.Foil))
    stabiliser = _stations(made, craft.part("stabiliser", hs.Foil))
    edges = np.array([s.le_m for s in wing])
    # The end cuts are 0.005 of the span inside each tip; the CAD span is 0.63394 m (measured
    # 0.62760 and 0.33884 m between the end cuts).
    assert 0.620 <= edges[-1, 1] - edges[0, 1] <= 0.634
    assert 0.335 <= stabiliser[-1].le_m[1] - stabiliser[0].le_m[1] <= 0.3423
    chords = np.array([s.chord_m for s in wing])
    # The largest chord of the CAD is 0.11986 m at y = +-0.038 m from the plane of symmetry
    # (measured 0.119859 on the cuts).
    assert chords.max() == pytest.approx(0.11985, abs=5e-4)
    # A cut at the plane of symmetry. The boxes of the solids are centred 1.4e-6 m to starboard
    # of y = 0.088 (the solid table); the cut is at 0.0880014 m (measured).
    centre = int(np.argmin(np.abs(edges[:, 1] - PLANE_Y_M)))
    assert edges[centre, 1] == pytest.approx(PLANE_Y_M, abs=2e-6)
    assert chords[centre] == pytest.approx(0.1055, abs=5e-4)
    # The twist of a cut normal to y: 1.968 to 2.246 degrees (measured), inside the 1.85 to 2.5
    # degrees of the typed kitefoil; 1.9 to 2.5 degrees where the wing is flat.
    for section in wing:
        assert 1.85 * DEG <= section.twist_rad <= 2.5 * DEG, section.twist_rad / DEG
        if abs(section.le_m[1] - PLANE_Y_M) < 0.21:
            assert 1.9 * DEG <= section.twist_rad <= 2.5 * DEG, section.twist_rad / DEG
    mast = _stations(made, craft.part("mast", hs.Strut))
    assert mast[-1].chord_m == pytest.approx(0.105, abs=2e-3)  # measured 0.10508 m
    assert mast[0].le_m[2] < mast[-1].le_m[2]  # top to foot: the top is at the most negative z


@pytest.mark.cad_slow
def test_the_craft_is_symmetric_about_its_plane(loaded, made, store):
    """The STEP file has 4 solids, and their boxes are centred on y = 0.088 m within 1e-4 m (the
    bound of the typed kitefoil; measured 1.38e-6 m). The cuts are exact, so the lattice of each
    foil is its own mirror about that plane within 1e-5 m (measured 2.75e-6 m: the offset of the
    boxes). On the front wing, as on the typed kitefoil, each pair of port and starboard stations
    mirrors within 1e-4 m (measured: leading edge 2.75e-6 m, chord 3.5e-8 m, twist x chord 8.6e-6
    m), and each point of the loft has a mirror point on the loft within 1e-4 m (measured
    9.1e-6 m). The lattice check covers the stabiliser too. Its stations have no check of the
    leading edge in y and its loft no mirror check: the seam rule moves its middle cut by
    1.03e-4 m along y (`SEAM_STEP`; measured: station pair 2.08e-4 m, loft 1.06e-4 m). Its pairs
    of stations mirror in chord, twist x chord and the x and z of the leading edge within 1e-4 m
    (review N8 of the Task 9b re-review). Measured one time in the final wave of stage 3 (25
    stations; the largest of each column): leading edge x 8.46e-6 m, leading edge z 4.8e-9 m,
    chord 1.40e-5 m (stations 11 and 13, beside the moved middle cut), twist x chord 8.4e-6 m
    (the end stations). The bound 1e-4 m is the bound of the typed kitefoil and of the front wing
    above, about 7 times the largest value."""
    mirror, shift = np.array([1.0, -1.0, 1.0]), np.array([0.0, 2.0 * PLANE_Y_M, 0.0])
    for name in ("front_wing", "stabiliser"):
        nodes = made.of(loaded.craft.part(name, hs.Foil)).nodes
        assert np.abs(nodes[::-1] * mirror + shift - nodes).max() < 1e-5, name
    wing = loaded.craft.part("front_wing", hs.Foil)
    shape = wing.shape
    assert isinstance(shape, SolidShape)
    record = shape._read(shape._cutter(store)).record  # the kept read: no open
    assert len(record["names"]) == 4  # the 4 solids of the file (the fuselage is not cut)
    for row in record["rows"]:  # box min (x, y, z), box max (x, y, z), volume, faces
        assert 0.5 * (row[1] + row[4]) == pytest.approx(PLANE_Y_M, abs=1e-4)
    stations = _stations(made, wing)
    edges = np.array([s.le_m for s in stations])
    chords = np.array([s.chord_m for s in stations])
    turns = np.array([s.twist_rad for s in stations]) * chords
    np.testing.assert_allclose(edges[::-1] * mirror + shift, edges, rtol=0.0, atol=1e-4)
    np.testing.assert_allclose(chords[::-1], chords, rtol=0.0, atol=1e-4)
    np.testing.assert_allclose(turns[::-1], turns, rtol=0.0, atol=1e-4)
    stabiliser = _stations(made, loaded.craft.part("stabiliser", hs.Foil))
    tail = np.array([[s.le_m[0], s.le_m[2], s.chord_m, s.twist_rad * s.chord_m]
                     for s in stabiliser])
    np.testing.assert_allclose(tail[::-1], tail, rtol=0.0, atol=1e-4)
    lofted = made.loft_of(wing).points
    mirrored = lofted * mirror + shift
    gaps = np.min(np.linalg.norm(mirrored[:, None, :] - lofted[None, :, :], axis=2), axis=1)
    assert gaps.max() < 1e-4, gaps.max()


@pytest.mark.cad_slow
def test_the_stabiliser_has_negative_camber(loaded, made):
    """The stabiliser is cambered toward +z (down). The rule of the cuts sets its upper side to
    -z: its airfoils have a negative camber (measured -0.0149 to -0.0062), its normals point up
    and its mean surface bulges down from the chord line. The front wing has a positive camber
    (0.0075 to 0.0177)."""
    x = np.linspace(0.1, 0.9, 9)
    stabiliser = loaded.craft.part("stabiliser", hs.Foil)
    blend = made.shape_of(stabiliser)
    for eta in blend.stations:
        assert np.all(blend.airfoil(float(eta)).camber(x) < 0.0), float(eta)
    lattice = made.of(stabiliser)
    assert np.all(lattice.normals[..., 2] < -0.5)  # up; the tips bend down
    nodes = lattice.nodes
    chord_line = nodes[:, :1] + lattice.x_over_c[None, :, None] * (nodes[:, -1:] - nodes[:, :1])
    middle = (lattice.x_over_c > 0.0) & (lattice.x_over_c < 1.0)
    assert np.all(nodes[:, middle, 2] > chord_line[:, middle, 2])
    front = made.shape_of(loaded.craft.part("front_wing", hs.Foil))
    assert all(np.all(front.airfoil(float(eta)).camber(x) > 0.0) for eta in front.stations)


@pytest.mark.cad_slow
def test_each_strip_airfoil_has_its_round_end_forward(loaded, made):
    """Each strip airfoil of the three lifting parts is thicker at 0.05 of the chord than at 0.95
    by more than two times (measured: 4.28 times at least): the forward axis of the placement is
    not reversed (the guard of the CAD binding of stage 2)."""
    for part in loaded.craft.lifting_parts():
        blend = made.shape_of(part)
        for eta in blend.stations:
            fore, aft = blend.airfoil(float(eta)).thickness(np.array([0.05, 0.95]))
            assert fore > 2.0 * aft, (part.name, float(eta), fore, aft)


@pytest.mark.cad_slow
def test_the_drag_tables_that_the_craft_needs(loaded, store):
    # One table for each strip section of the blend of each part (no two equal): 53 jobs (Task 8:
    # wing 23, stabiliser 19, mast 11).
    assert loaded.solve is not None
    jobs = hs.tables_needed(loaded.craft, loaded.solve, store=store)
    counts: dict[str, int] = {}
    for job in jobs:
        for part in job.parts:
            counts[part] = counts.get(part, 0) + 1
    assert len(jobs) == 53 and counts == {"front_wing": 23, "stabiliser": 19, "mast": 11}
    hinged = {job.hinge_x_over_c for job in jobs if "stabiliser" in job.parts}
    assert hinged == {0.65}


if __name__ == "__main__":
    sys.exit(pytest.main([__file__, "-q"]))
