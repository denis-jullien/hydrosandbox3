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
    return loaded.solve.with_(tables=None, engine="reference")


def test_the_craft_file_loads_with_no_cad_work():
    solid_file.forget()
    before = solid_file.kernel_counts()
    loaded = hs.load(CRAFT_FILE)
    assert solid_file.kernel_counts() == before == {"open": 0, "read": 0, "cut": 0, "blend": 0}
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
    # the lattice (no tables), the lift is toward -z (+z is down).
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
    # hand of today (planes normal to the span axis, Task 8). The bounds are two times the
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


@pytest.mark.cad_slow
def test_the_drag_tables_that_the_craft_needs(loaded, store):
    # One table for each strip section of the blend of each part (no two equal): 53 jobs (Task 8:
    # wing 23, stabiliser 19, mast 11).
    assert loaded.solve is not None
    jobs = hs.tables_needed(loaded.craft, loaded.solve, store)
    counts: dict[str, int] = {}
    for job in jobs:
        for part in job.parts:
            counts[part] = counts.get(part, 0) + 1
    assert len(jobs) == 53 and counts == {"front_wing": 23, "stabiliser": 19, "mast": 11}
    hinged = {job.hinge_x_over_c for job in jobs if "stabiliser" in job.parts}
    assert hinged == {0.65}


if __name__ == "__main__":
    sys.exit(pytest.main([__file__, "-q"]))
