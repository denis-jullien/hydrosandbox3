"""The MiniPOC craft file `vessels/minipoc/minipoc.py` (stage 3, Task 9; design 7.1 to 7.3;
rulings W2, W9, W10). The expected values are written by hand from the sources that the comments
of the craft file name, turned to body axes (+x forward, +y starboard, +z down): the craft file
is in CAD axes (x forward, y to port, z up), so a point (x, y, z) of the file is the body point
(x, -y, -z), and the body origin is the origin of the CAD model."""

import importlib.util
import math
import sys
import tempfile
from pathlib import Path

import numpy as np
import pytest
from foil_files import minipoc_craft

import hydrosandbox as hs
from hydrosandbox.importers.foil_file import FoilSource
from hydrosandbox.store import Store

ROOT = Path(__file__).resolve().parents[2]
CRAFT_FILE = ROOT / "vessels" / "minipoc" / "minipoc.py"
ASSETS = ROOT / "vessels" / "minipoc" / "assets"
DEG = math.pi / 180.0
MM = 1e-3
LIFTING = ("front_foil", "front_strut_port", "front_strut_stbd", "elevator_stbd", "rudder_stbd",
           "elevator_port", "rudder_port")


@pytest.fixture(scope="module")
def loaded() -> hs.Loaded:
    return hs.load(CRAFT_FILE, params={})


@pytest.fixture(scope="module")
def plain(loaded: hs.Loaded) -> hs.Solve:
    """The solve of the file with no drag tables (the kept tables need a store and a maker)."""
    assert loaded.solve is not None
    return loaded.solve.with_(tables=None)


def test_the_craft_file_loads_from_another_folder(loaded, monkeypatch):
    with tempfile.TemporaryDirectory() as folder:
        monkeypatch.chdir(folder)
        other = hs.load(CRAFT_FILE, params={})
    assert other.craft.id == loaded.craft.id
    for part in loaded.craft.lifting_parts():
        assert isinstance(part.source, FoilSource)
        assert part.source.path.startswith("assets/")
        assert Path(part.source.located).parent == ASSETS
        assert part.declared_at.startswith(f"{CRAFT_FILE}:")
    assert [Path(ref.path).name for ref in loaded.craft.references] == [
        "minipoc_surfaces_and_points.stp", "MINIPOC_2m_cut.stl"]
    # The two demihulls, in body axes (y to starboard).
    assert [(h.name, h.placement.at_m) for h in loaded.craft.hulls] == [
        ("hull_stbd", (0.0, 0.4, -0.0)), ("hull_port", (0.0, -0.4, -0.0))]
    assert {h.file for h in loaded.craft.hulls} == {ASSETS / "MINIPOC_2m_cut.stl"}


def test_only_the_rudders_have_a_fairing_at_the_foil(loaded):
    # Denis, 2026-12-27: the real boat has a fairing between each rudder and its elevator. The
    # front struts have no statement: it is not known.
    assert {part.name: part.faired_ends for part in loaded.craft.lifting_parts()
            if isinstance(part, hs.Strut)} == {
        "front_strut_port": (), "front_strut_stbd": (), "rudder_stbd": ("last",),
        "rudder_port": ("last",)}


def test_the_parts_the_mechanism_and_the_actuators(loaded):
    craft = loaded.craft
    assert craft.name == "minipoc" and craft.axes == hs.Axes("+x", "-y", "-z")
    assert craft.part_names() == (
        "front_foil", "front_strut_port", "front_strut_stbd",
        "elevator_stbd", "rudder_stbd", "prop_stbd", "pod_stbd", "radar_stbd",
        "elevator_port", "rudder_port", "prop_port", "pod_port", "radar_port")
    assert tuple(part.name for part in craft.lifting_parts()) == LIFTING
    assert [joint.name for joint in craft.mechanism] == ["yaw_stbd", "rake_stbd", "yaw_port",
                                                         "rake_port"]
    assert [flap.name for flap in craft.part("front_foil", hs.Foil).flaps] == ["flap_port",
                                                                               "flap_stbd"]
    # The actuators: the names, time constants and limits (none) of the typed MiniPOC of stage
    # 2; the order of the parts of the craft file (the sketch), starboard unit first.
    assert [(a.name, a.time_constant_s, a.limits) for a in craft.actuators] == [
        ("flap_port", 0.05, None), ("flap_stbd", 0.05, None), ("yaw_stbd", 0.05, None),
        ("rake_stbd", 0.05, None), ("yaw_port", 0.05, None), ("rake_port", 0.05, None),
        ("prop_stbd", 0.1, None), ("prop_port", 0.1, None)]
    assert [[thing.name for thing in a.drives] for a in craft.actuators] == [
        [a.name] for a in craft.actuators]
    assert [str(control) for control in craft.controls()] == [
        "flap_port_cmd", "flap_stbd_cmd", "yaw_stbd_cmd", "rake_stbd_cmd", "yaw_port_cmd",
        "rake_port_cmd", "prop_stbd_cmd", "prop_port_cmd"]
    assert loaded.params == (hs.Parameter("mass_kg", 55.54, 45.0, 75.0, 55.54),
                             hs.Parameter("incidence_deg", 2.0, -5.0, 5.0, 2.0),
                             hs.Parameter("full_band", 0.0, 0.0, 1.0, 0.0))


def test_the_numbers_in_body_axes(loaded):
    craft = loaded.craft
    body = craft.body
    # Parameters.bic:17, 20-22, 54-65: m = 55.54 kg, CG (0.794, 0, 0.185) up, I = m r r.
    assert body.mass_kg == 55.54 and body.cg_m == (0.794, 0.0, -0.185)
    radii = (0.338 * 1.08, 0.195 * 2.0, 0.191 * 2.0)
    assert body.inertia_cg_kgm2 == tuple(
        tuple(55.54 * r * r if i == k else 0.0 for k in range(3)) for i, r in enumerate(radii))
    # The pivot is the origin of the aft file (Parameters.bic:114-117), both joints at it; one
    # yaw axis on the two sides (AftFoil03.bic:10, in body axes it points up); rake about +y.
    for side, sign in (("port", -1.0), ("stbd", 1.0)):
        yaw = craft.mechanism[[j.name for j in craft.mechanism].index(f"yaw_{side}")]
        rake = craft.mechanism[[j.name for j in craft.mechanism].index(f"rake_{side}")]
        assert isinstance(yaw, hs.Joint) and isinstance(rake, hs.Joint) and rake.parent == yaw
        assert yaw.at_m == rake.at_m == (0.084641, sign * 0.381541, -0.066301)
        assert yaw.axis == (0.013361, 0.0, -0.154423) and rake.axis == (0.0, 1.0, 0.0)
        # States.bic:39, Propeller01.bic:15 and 84 (decision B1 of 2026-12-07).
        assert yaw.limits_rad == (-15 * DEG, 15 * DEG) and rake.limits_rad == (-4 * DEG, 10 * DEG)
        prop = craft.part(f"prop_{side}", hs.Propeller)
        assert prop.position_m == (0.662, sign * 0.249, 0.29) and prop.diameter_m == 0.1
        assert prop.limits_revps == (0.0, 116.7) and prop.axis == (1.0, 0.0, 0.0)
        assert prop.open_water == hs.OpenWater.read(ASSETS / "minipoc_propeller_cfd_curves.csv",
                                                    wake_fraction=0.09)
        pod = craft.part(f"pod_{side}", hs.Pod)
        assert pod.nose_m == (0.662 + 0.3774, sign * 0.249, 0.29)
        assert pod.stations == ((0.0, 0.0063), (0.0314, 0.0229), (0.0629, 0.0273),
                                (0.0943, 0.0275), (0.1887, 0.0275), (0.283, 0.0275),
                                (0.3145, 0.0268), (0.3459, 0.0208), (0.3774, 0.0078))
        radar = craft.part(f"radar_{side}", hs.HeightRadar)
        assert radar.position_m == (1.7901, sign * 0.145, -0.2019)
        assert radar.boresight == (0.0, 0.0, 1.0)  # down
        for part in (craft.part(f"rudder_{side}"), craft.part(f"elevator_{side}")):
            assert isinstance(part, hs.Foil | hs.Strut) and part.on == rake
    flap_port, flap_stbd = craft.part("front_foil", hs.Foil).flaps
    for flap, side in ((flap_port, "Port"), (flap_stbd, "Stbd")):
        assert flap.hinge_x_over_c is None  # the hinge of the file
        assert flap.limits_rad == (-7 * DEG, 15 * DEG)  # FrontFoil2Flap.bic:92-93
        assert flap.span_m == ((f"WingIB{side}", (0.0, 0.327)), (f"WingOB{side}", (0.0, 0.182)))
    solve = loaded.solve
    assert solve is not None and solve.tables == "kept"
    assert (solve.dt_s, solve.reference_speed_ms, solve.speed_range_ms) == (0.005, 6.0, (4.5, 8.0))


def test_the_lifting_parts_are_the_parts_of_the_file_helper(loaded):
    # tests/foil_files.py (Task 4) makes the MiniPOC from its two files with no joints, in the
    # same axes. The parts of the craft file are the same parts: the same file bytes, elements,
    # places, incidence, flaps and junctions (`ends_on`), and the same mean surface (bit for bit)
    # at zero joint angles.
    # The differences: the aft parts are on their rake joints (`on=`), and the craft file writes
    # its paths from its own folder.
    helper = minipoc_craft()
    eta = np.linspace(0.0, 1.0, 21)
    x_over_c = np.array([0.0, 0.25, 0.5, 0.75, 1.0])
    for part in loaded.craft.lifting_parts():
        other = helper.part(part.name)
        assert isinstance(other, hs.Foil | hs.Strut)
        mine, theirs = part.source, other.source
        assert isinstance(mine, FoilSource) and isinstance(theirs, FoilSource)
        assert (mine.sha256, mine.elements, mine.at_m, mine.incidence_deg) == (
            theirs.sha256, theirs.elements, theirs.at_m, theirs.incidence_deg), part.name
        assert mine.path == "assets/" + Path(theirs.path).name
        if isinstance(part, hs.Foil):
            assert isinstance(other, hs.Foil) and part.flaps == other.flaps
        assert (part.on is None) == part.name.startswith("front") and other.on is None
        assert _ends(part) == _ends(other), part.name
        assert np.array_equal(part.shape.mean_surface(eta, x_over_c)[0],
                              other.shape.mean_surface(eta, x_over_c)[0]), part.name


def _ends(part: hs.Foil | hs.Strut) -> dict[str, str]:
    """The junctions of `part`: the end and the name of the part that it stands on."""
    return {end: other.name for end, other in (part.ends_on or {}).items()}


def test_the_craft_meshes_with_all_gates_passed(loaded, plain):
    made = hs.mesh(loaded.craft, plain)
    assert made.report.passed, made.report.table()
    counts: dict[str, int] = {}
    for result in made.report.results:
        counts[result.name] = counts.get(result.name, 0) + 1
    # One row of each gate for each lifting part (7), and loft_volume_positive also for each pod
    # (2): 58 rows, all passed (measured on this tree; the worst step ratio is 1.846 on the front
    # foil at 8 m/s, limit 2; the smallest junction_clearance 0.485 on the elevators, limit 0.05).
    assert counts == {"chordwise_min": 7, "junction_clearance": 7, "loft_min_thickness": 7,
                      "loft_volume_positive": 9, "normals": 7, "ring_aspect": 7,
                      "ring_min_width": 7, "step_ratio": 7}, counts


def test_the_solve_of_the_take_off_passes_all_gates():
    loaded = hs.load(CRAFT_FILE, params={"full_band": 1})
    assert loaded.solve is not None
    solve = loaded.solve.with_(tables=None)
    assert (solve.speed_range_ms, solve.straight_wake_below_ms) == ((1.0, 8.0), 1.0)
    made = hs.mesh(loaded.craft, solve)
    assert made.report.passed, made.report.table()


def test_the_measured_asymmetry_of_the_geometry_of_the_front_file(loaded):
    # Ruling W2: the front foil is the whole front file at yFoil 0.372125, and the file is not
    # symmetric. The numbers come from the shapes of the loaded craft (leading edge of the station
    # at each end and at each break), body axes (+y starboard), exact to 1e-9 m. This is also the
    # check of the placement of the front file in the default tier.
    craft = loaded.craft
    wing = craft.part("front_foil", hs.Foil).shape
    assert [e.name for e in wing.elements] == ["WingOBPort", "WingIBPort", "WingIBStbd",
                                              "WingOBStbd"]

    def y(shape: hs.Shape, eta: float) -> float:
        return float(shape.station(eta).le_m[1])

    port_tip, port_break, centre, stbd_break, stbd_tip = (
        y(wing, 0.0), *(y(wing, b.eta) for b in wing.breaks), y(wing, 1.0))
    # The two halves meet 0.125 mm to port of the centre plane (CAD y +0.000125).
    assert centre == pytest.approx(-0.000125, abs=1e-9)
    # The tips: port 0.53277 m and starboard 0.532 m from where the halves meet (0.77 mm);
    # from the centre plane 0.532895 and 0.531875 m.
    assert port_tip == pytest.approx(-0.532895, abs=1e-9)
    assert stbd_tip == pytest.approx(0.531875, abs=1e-9)
    assert (centre - port_tip) - (stbd_tip - centre) == pytest.approx(0.00077, abs=1e-9)
    # The inboard elements are 0.327 m on each side of the meet point: they are symmetric.
    assert (port_break, stbd_break) == (pytest.approx(-0.327125, abs=1e-9),
                                        pytest.approx(0.326875, abs=1e-9))
    # The struts (eta 0 the top, eta 1 the foot): from the meet point, the tops at 0.372 (port)
    # and 0.373 m (starboard), the feet at 0.250 and 0.249 m; chords 84.86 and 84.60 mm.
    port = craft.part("front_strut_port", hs.Strut).shape
    stbd = craft.part("front_strut_stbd", hs.Strut).shape
    assert (y(port, 0.0), y(port, 1.0)) == (pytest.approx(-0.372125, abs=1e-9),
                                          pytest.approx(-0.250125, abs=1e-9))
    assert (y(stbd, 0.0), y(stbd, 1.0)) == (pytest.approx(0.372875, abs=1e-9),
                                          pytest.approx(0.248875, abs=1e-9))
    for eta in (0.0, 0.5, 1.0):  # the chord of each strut is constant (measured at 5 places)
        assert port.station(eta).chord_m == pytest.approx(0.08486, abs=1e-9)
        assert stbd.station(eta).chord_m == pytest.approx(0.08460, abs=1e-9)


def test_the_craft_is_not_symmetric_in_a_captive_case(loaded, plain):
    # Ruling W2: so the craft has a side force and roll and yaw moments at zero yaw. One captive
    # case straight ahead at 6 m/s, reference engine, no drag tables, every angle 0; the wrench
    # about the centre of gravity, body axes. Mz about the CG holds -x_cg Fy. Measured on this
    # tree: |F| 1131.21 N; Fy/|F| +7.28e-5, Mx/|F| +3.81e-4 m, Mz/|F| +8.38e-5 m. The frozen typed
    # MiniPOC (symmetric by construction) gives in the same case 2.8e-7, -7.3e-8 m, 1.2e-7 m (cause
    # not shown): one run of this case on `tests/data/crafts/minipoc_typed` (stage 3, Task 9a).
    # No baseline key holds these ratios (the captive keys of `saved_minipoc` hold digests). The measured ratios are 260, 5200 and 700 times these. The test asks the
    # measured sign and at least 20 times the floor: a symmetric craft fails it, and Fy can fall
    # by 13 times before it fails.
    # Mx/|F| also has a band of 25 %. By part (N m, about the CG): front foil +0.507 (its four
    # elements +78.94, +64.71, -64.63, -78.52), struts +7.507 - 7.487, elevators +4.889 - 5.038,
    # rudders +12.320 - 12.267: the sum of the three pairs is -0.077, 18 % of Mx. So the front
    # foil alone gives the sign and most of the value; but its 0.507 is itself the difference of
    # the moments of its two halves (+143.66 and -143.15 N m). Fy (struts +0.196, rudders -0.143,
    # elevators +0.029 N) is a sum whose terms have opposite signs, so it has no band. The exact
    # values are for the baseline keys of the craft file. "none": the values were measured in
    # unbounded water (stage 3, free-surface design D1).
    solve = plain.with_(engine="reference", free_surface="none")
    made = hs.mesh(loaded.craft, solve)
    result = hs.build(loaded.craft, made, solve).captive(hs.Captive({hs.flight.surge: 6.0}))
    wrench = result.wrench(about="cg")
    force, moment = np.asarray(wrench.force_n), np.asarray(wrench.moment_nm)
    size = float(np.linalg.norm(force))
    ratios = (force[1] / size, moment[0] / size, moment[2] / size)
    for ratio, floor in zip(ratios, (2.8e-7, 7.3e-8, 1.2e-7), strict=True):
        assert ratio > 20.0 * floor
    assert ratios[1] == pytest.approx(3.8067e-4, rel=0.25)


def _craft_with_incidence(incidence_deg: float) -> hs.Craft:
    """The craft of the craft file with `incidence_deg` in the place of the written value: the
    function `craft` of the file, given a `Params` that changes only that number. It runs
    `craft` outside `hs.load` (no check of the loader), so the declaration site of these
    parameters is this test file, not the craft file."""
    spec = importlib.util.spec_from_file_location("minipoc_craft_file", CRAFT_FILE)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)

    class Changed(hs.Params):
        def number(self, name: str, value: float, *, low: float, high: float) -> float:
            given = incidence_deg if name == "incidence_deg" else value
            return super().number(name, given, low=low, high=high)

    return module.craft(Changed())


def test_the_incidence_of_the_front_foil_gives_more_lift(loaded, plain):
    # The sign of the 2 degree incidence: at one captive state straight ahead (6 m/s, reference
    # engine, no tables) the front foil gives more lift (a force toward -z: +z is down) with the
    # incidence than with 0. Measured: Fz -1169.03 N at 2 degrees, -820.22 N at 0, in
    # unbounded water ("none", stage 3; free-surface design D1).
    solve = plain.with_(engine="reference", free_surface="none")
    lift = {}
    for incidence, craft in ((2.0, loaded.craft), (0.0, _craft_with_incidence(0.0))):
        result = hs.build(craft, hs.mesh(craft, solve), solve).captive(
            hs.Captive({hs.flight.surge: 6.0}))
        lift[incidence] = float(np.asarray(
            result.wrench(craft.part("front_foil", hs.Foil)).force_n)[2])
    print(f"front foil Fz: {lift[2.0]:.6g} N at 2 degrees, {lift[0.0]:.6g} N at 0")
    assert lift[2.0] < lift[0.0] < 0.0


def test_the_drag_tables_that_the_craft_needs(loaded):
    assert loaded.solve is not None
    with tempfile.TemporaryDirectory() as folder:
        jobs = hs.tables_needed(loaded.craft, loaded.solve, store=Store(Path(folder)))
    assert [(job.airfoil.name, job.hinge_x_over_c, job.parts) for job in jobs] == [
        ("minipoc_aft_elev_v3_root_top", None, ("elevator_stbd", "elevator_port")),
        ("YAN_Minipoc_v6", 0.5948, ("front_foil",)),  # the hinge of the section of the file
        ("RudderSec", None, ("rudder_stbd", "rudder_port")),
        ("StrutSec", None, ("front_strut_port", "front_strut_stbd"))]
    flap = jobs[1].flap_range_rad
    assert flap == (-7 * DEG, 15 * DEG)


def test_the_hull_reference_is_at_the_origin_of_the_craft_file(loaded):
    # The STL hull is in metres in the axes of the craft file (x forward from the transom, y to
    # port, z up from the base line). In body axes its box is x 0 to 2, y +-0.135, z -0.409 to
    # -0.0024 (the box of tests/vessels/test_minipoc_reference.py moved by the origin of before,
    # (0.85, 0, 0.135)).
    hull = loaded.craft.references[1]
    assert not hull.measure
    made = hs.reference.read(hull)
    np.testing.assert_allclose(made.points.min(axis=0), [0.0, -0.135, -0.409], atol=1e-3)
    np.testing.assert_allclose(made.points.max(axis=0), [2.0, 0.135, -0.0024], atol=1e-3)


@pytest.mark.cad_slow
def test_the_parts_against_the_step_model(loaded, plain):
    # The distances of each part to its shells of the STEP model (95th percentile of the loft
    # vertices; measured on this tree: front foil 2.631 mm (the 2 degree incidence; the CAD has
    # none), struts 0.468 / 0.436 mm, rudders 0.323 / 0.310 mm, elevators 0.096 / 0.096 mm). The
    # bands are those of tests/vessels/test_minipoc_reference.py (the deflection of the triangles
    # moves the values by hundredths of a millimetre). A place off by centimetres would show here.
    made = hs.mesh(loaded.craft, plain)
    found = hs.reference.distances(loaded.craft, made, tolerance_m=1.0 * MM)
    s = {name: summary for name, (_, summary) in found.items()}
    assert s["front_foil"].p95_m == pytest.approx(2.63 * MM, abs=0.15 * MM)
    for side in ("port", "stbd"):
        assert s[f"front_strut_{side}"].p95_m == pytest.approx(0.45 * MM, abs=0.05 * MM)
        assert s[f"rudder_{side}"].p95_m == pytest.approx(0.31 * MM, abs=0.05 * MM)
        assert s[f"elevator_{side}"].p95_m == pytest.approx(0.10 * MM, abs=0.03 * MM)
        assert not s[f"pod_{side}"].measured
    assert s["rudder_stbd"].against == ("minipoc_surfaces_and_points: AftStrut#2",)
    assert all(summary.no_counterpart == 0 for summary in s.values())


if __name__ == "__main__":
    sys.exit(pytest.main([__file__, "-q"]))
