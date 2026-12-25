"""The POC craft file `vessels/poc/poc.py`: the full POC of the Gomboc project (clone head 4be11b2,
beam version C, 30 000 kg; design `2026-12-21-poc-craft-design.md` sections 6.5 and 6.7).

The expected values are written by hand from the Gomboc files that the comments of the craft file
name (the lines are in the recon report `gomboc-facts.md` of the design). The craft file is in the
Gomboc axes (x forward, y to port, z up) and `hs.load` gives body axes (+x forward, +y starboard,
+z down): a point (x, y, z) of the file is the body point (x, -y, -z). So the values here are in
body axes. None of these tests needs a store of tables: a mesh and the table jobs use an empty
store."""

import hashlib
import importlib.util
import math
from pathlib import Path
from types import ModuleType

import pytest

import hydrosandbox as hs
from hydrosandbox.definition.parts import flap_range
from hydrosandbox.importers.foil_file import FoilSource
from hydrosandbox.store import Store

ROOT = Path(__file__).resolve().parents[2]
CRAFT_FILE = ROOT / "vessels" / "poc" / "poc.py"
ASSETS = ROOT / "vessels" / "poc" / "assets"
DEG = math.pi / 180.0
KNOT_MS = 1852.0 / 3600.0

FRONT_SHA256 = "b350d716dd1f5dfa34d8f558bb243c3f242cf7a400d7f2aa7dbef5742c2c30d1"
AFT_SHA256 = "994ee930c8299ed8905d6b5c97426790e717c7473e34328daeb44c3329bdc964"
FRONT_AT = (6.285, -2.78381935, -0.075)
AFT_AT = {"port": (0.563, -2.8615005, -0.472), "stbd": (0.563, 2.8615005, -0.472)}
PIVOT = {"port": (0.471, -2.8615005, -0.562), "stbd": (0.471, 2.8615005, -0.562)}
PROP_AT = {"port": (5.371, -1.8666055, 1.926735), "stbd": (5.371, 1.8666055, 1.926735)}
POD_NOSE = {"port": (7.785, -1.8666055, 1.926735), "stbd": (7.785, 1.8666055, 1.926735)}
LIFTING = ("front_foil", "front_strut_port", "front_strut_stbd", "elevator_stbd", "rudder_stbd",
           "elevator_port", "rudder_port")


@pytest.fixture(scope="module")
def loaded() -> hs.Loaded:
    return hs.load(CRAFT_FILE, params={})


def _plain(params: dict[str, float]) -> tuple[hs.Craft, hs.Solve]:
    """The craft and the solve of the file with no drag tables."""
    each = hs.load(CRAFT_FILE, params=params)
    assert each.solve is not None
    if "mass_kg" in params:
        assert each.craft.body.mass_kg == params["mass_kg"]
    return each.craft, each.solve.with_(tables=None)


def _joint(craft: hs.Craft, name: str) -> hs.Joint:
    (joint,) = [j for j in craft.mechanism if j.name == name]
    assert isinstance(joint, hs.Joint)
    return joint


def test_the_craft_has_the_parts_of_the_full_poc(loaded):
    craft = loaded.craft
    assert craft.name == "poc" and craft.axes == hs.Axes("+x", "-y", "-z")
    # The 7 lifting parts, 2 propellers and 2 pods: the front parts, then the starboard unit and
    # the port unit (each unit: elevator, rudder, propeller, pod), as the MiniPOC file.
    assert craft.part_names() == (
        "front_foil", "front_strut_port", "front_strut_stbd",
        "elevator_stbd", "rudder_stbd", "prop_stbd", "pod_stbd",
        "elevator_port", "rudder_port", "prop_port", "pod_port")
    assert tuple(part.name for part in craft.lifting_parts()) == LIFTING
    assert [j.name for j in craft.mechanism] == ["yaw_stbd", "rake_stbd", "yaw_port", "rake_port"]
    assert [flap.name for flap in craft.part("front_foil", hs.Foil).flaps] == ["flap_port",
                                                                               "flap_stbd"]
    assert craft.references == ()
    assert [Path(d.file).name for d in craft.display] == ["hull.glb"]
    assert loaded.params == (hs.Parameter("mass_kg", 30000.0, 16000.0, 30000.0, 30000.0),
                             hs.Parameter("incidence_deg", 2.0, -5.0, 5.0, 2.0),
                             hs.Parameter("full_band", 0.0, 0.0, 1.0, 0.0))


def test_the_parts_read_the_two_gomboc_files(loaded):
    craft = loaded.craft
    expected = {
        "front_foil": ("260723_elliptic_front_C.foil", FRONT_SHA256, FRONT_AT,
                       ("WingOBPort", "WingIBPort", "WingIBStbd", "WingOBStbd")),
        "front_strut_port": ("260723_elliptic_front_C.foil", FRONT_SHA256, FRONT_AT,
                             ("StrutPort",)),
        "front_strut_stbd": ("260723_elliptic_front_C.foil", FRONT_SHA256, FRONT_AT,
                             ("StrutStbd",)),
    }
    for side in ("port", "stbd"):
        expected[f"elevator_{side}"] = ("aft_260706.foil", AFT_SHA256, AFT_AT[side],
                                        ("AftElevatorPort", "AftElevatorStbd"))
        expected[f"rudder_{side}"] = ("aft_260706.foil", AFT_SHA256, AFT_AT[side], ("AftStrut",))
    for name, (file, sha256, at_m, elements) in expected.items():
        source = craft.part(name).source
        assert isinstance(source, FoilSource), name
        assert source.path == f"assets/{file}", name
        assert source.sha256 == sha256, name
        assert hashlib.sha256((ASSETS / file).read_bytes()).hexdigest() == sha256
        assert tuple(source.at_m) == pytest.approx(at_m, abs=1e-12), name
        assert tuple(source.elements) == elements, name
    assert craft.part("front_foil").source.incidence_deg == 2.0
    # The junctions: each strut end on the part under it (design 6.3, 6.5).
    for strut, other, gap in (("front_strut_port", "front_foil", 0.21),
                              ("front_strut_stbd", "front_foil", 0.21),
                              ("rudder_port", "elevator_port", 0.06),
                              ("rudder_stbd", "elevator_stbd", 0.06)):
        part = craft.part(strut, hs.Strut)
        assert {end: o.name for end, o in (part.ends_on or {}).items()} == {"last": other}
        assert dict(part.end_gap_m or ()) == {"last": gap}


def test_the_aft_joints_are_at_the_pivot(loaded):
    craft = loaded.craft
    for side in ("port", "stbd"):
        yaw, rake = _joint(craft, f"yaw_{side}"), _joint(craft, f"rake_{side}")
        assert rake.parent == yaw and yaw.parent is None
        # The pivot: the aft file origin plus rRotC (-0.092, 0, 0.09), AftFoil03.bic:7 (P1).
        assert yaw.at_m == pytest.approx(PIVOT[side], abs=1e-12)
        assert rake.at_m == pytest.approx(PIVOT[side], abs=1e-12)
        # AftFoil03.bic:10 (yaw axis (0, 0, 0.983) up, so down -0.983 in body axes) and
        # AftFoil03.bic:103 (rake axis (0, -1, 0), so +y in body axes).
        assert yaw.axis == pytest.approx((0.0, 0.0, -0.983), abs=1e-15)
        assert rake.axis == pytest.approx((0.0, 1.0, 0.0), abs=1e-15)
        assert yaw.limits_rad == pytest.approx((-35 * DEG, 35 * DEG))   # States.bic:42
        assert rake.limits_rad == pytest.approx((-4 * DEG, 10 * DEG))   # AftFoil03.bic:73
        for name in (f"elevator_{side}", f"rudder_{side}"):
            part = craft.part(name)
            assert isinstance(part, hs.Foil | hs.Strut) and part.on == rake
    for name in ("front_foil", "front_strut_port", "front_strut_stbd"):
        part = craft.part(name)
        assert isinstance(part, hs.Foil | hs.Strut) and part.on is None


def test_the_flaps_cover_their_two_elements(loaded):
    wing = loaded.craft.part("front_foil", hs.Foil)
    breaks = wing.shape.breaks
    assert len(breaks) == 3
    # The centre break (the joint of the two inboard elements) is on the centre plane. Its eta
    # is 0.5000036, not 0.5: the eta follows the leading-edge length, and the port half of the
    # file is 0.056 mm longer than the starboard half (measured 2026-12-21).
    assert breaks[1].eta == pytest.approx(0.5, abs=1e-5)
    port, stbd = wing.flaps
    assert port.elements == ("WingIBPort", "WingOBPort")
    assert stbd.elements == ("WingIBStbd", "WingOBStbd")
    assert flap_range(wing, port) == (0.0, breaks[1].eta)
    assert flap_range(wing, stbd) == (breaks[1].eta, 1.0)
    for flap in wing.flaps:
        assert flap.hinge_x_over_c is None        # the hinge of the file
        assert flap.span_m is None and flap.eta is None
        assert flap.limits_rad == pytest.approx((-9 * DEG, 15 * DEG))  # HeightControl.bic:40-43


def test_the_body_and_the_drive_have_the_gomboc_values(loaded):
    craft = loaded.craft
    body = craft.body
    # Parameters.bic:21, 26-28 (z = 0.9911744048 + 0.15), 60-71 (gyradii), 84-92 (I = m R^2).
    assert body.mass_kg == 30000.0
    assert body.cg_m == pytest.approx((6.518, 0.0, -1.1411744), abs=1e-12)
    radii = (0.338 * 8.1, 0.195 * 15.0, 0.191 * 15.0)
    for i in range(3):
        for k in range(3):
            value = 30000.0 * radii[i] ** 2 if i == k else 0.0
            assert body.inertia_cg_kgm2[i][k] == pytest.approx(value, rel=1e-12, abs=1e-9)
    curve = hs.OpenWater.read(ASSETS / "poc_propeller_cfd_curves.csv", wake_fraction=0.02)
    for side in ("port", "stbd"):
        prop = craft.part(f"prop_{side}", hs.Propeller)
        assert prop.position_m == pytest.approx(PROP_AT[side], abs=1e-12)  # Parameters.bic:127-130
        assert prop.diameter_m == 0.55                                  # Propeller01.bic:94
        assert prop.limits_revps == (0.0, 29.17)  # 3500 rpm / 2 (Propeller01.bic:13-28)
        assert prop.axis == (1.0, 0.0, 0.0)
        assert prop.open_water == curve           # wake fraction 0.02 (Propeller01.bic:95)
    # The lags of the FS2 POC model (Q6, "assumed" there; no source in the Gomboc project).
    assert [(a.name, a.time_constant_s, a.limits) for a in craft.actuators] == [
        ("flap_port", 0.1, None), ("flap_stbd", 0.1, None), ("yaw_stbd", 0.1, None),
        ("rake_stbd", 0.1, None), ("yaw_port", 0.1, None), ("rake_port", 0.1, None),
        ("prop_stbd", 1.0, None), ("prop_port", 1.0, None)]
    assert [[thing.name for thing in a.drives] for a in craft.actuators] == [
        [a.name] for a in craft.actuators]
    assert [str(control) for control in craft.controls()] == [
        "flap_port_cmd", "flap_stbd_cmd", "yaw_stbd_cmd", "rake_stbd_cmd", "yaw_port_cmd",
        "rake_port_cmd", "prop_stbd_cmd", "prop_port_cmd"]


def _script() -> ModuleType:
    spec = importlib.util.spec_from_file_location(
        "poc_pod_stations", ROOT / "scripts" / "poc_pod_stations.py")
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_the_pod_stations_are_those_of_the_script(loaded):
    script = _script()
    triangles = script.read_triangles(ASSETS / "torpedo_260513_hydrostatics.stl")
    measured = script.stations(triangles, script.DEFAULT_COUNT)
    assert len(measured) == 24
    for side in ("port", "stbd"):
        pod = loaded.craft.part(f"pod_{side}", hs.Pod)
        assert pod.nose_m == pytest.approx(POD_NOSE[side], abs=1e-12)  # Propeller01.bic:43-47
        assert len(pod.stations) == len(measured)
        for (x, r), (x_script, r_script) in zip(pod.stations, measured, strict=True):
            assert abs(x - x_script) <= 1e-9 and abs(r - r_script) <= 1e-9


def test_the_solve_has_the_step_and_the_band(loaded):
    solve = loaded.solve
    assert solve is not None
    assert solve.dt_s == 0.0125
    assert solve.reference_speed_ms == pytest.approx(12.861, abs=1e-3)         # 25 kt
    assert solve.speed_range_ms == pytest.approx((7.717, 18.006), abs=1e-3)    # 15 to 35 kt
    assert solve.reference_speed_ms == pytest.approx(25 * KNOT_MS, rel=1e-12)
    assert solve.speed_range_ms == pytest.approx((15 * KNOT_MS, 35 * KNOT_MS), rel=1e-12)
    assert solve.tables == "kept"


def test_the_craft_needs_four_section_tables(loaded, tmp_path):
    assert loaded.solve is not None
    jobs = hs.tables_needed(loaded.craft, loaded.solve, store=Store(tmp_path / "kept"))
    found = {job.airfoil.name: job for job in jobs}
    assert len(jobs) == 4 and len(found) == 4
    assert {name: tuple(sorted(job.parts)) for name, job in found.items()} == {
        "POC_main_260723": ("front_foil",),
        "StrutSec": ("front_strut_port", "front_strut_stbd"),
        "RudderSec": ("rudder_port", "rudder_stbd"),
        "minipoc_aft_elev_v3_root_top": ("elevator_port", "elevator_stbd"),
    }
    main = found["POC_main_260723"]
    assert main.hinge_x_over_c is not None and abs(main.hinge_x_over_c - 0.6391) < 1e-4
    assert main.flap_range_rad == pytest.approx((-9 * DEG, 15 * DEG))
    for name in ("StrutSec", "RudderSec", "minipoc_aft_elev_v3_root_top"):
        assert found[name].hinge_x_over_c is None and found[name].flap_range_rad is None


@pytest.mark.parametrize("params", [
    {"incidence_deg": -5.0}, {"incidence_deg": 5.0}, {"mass_kg": 16000.0}, {"mass_kg": 30000.0},
    {"full_band": 1.0}])
def test_the_craft_loads_at_the_ends_of_its_parameters(params, tmp_path):
    # With the gates (`hs.mesh`): at the ends of the incidence the gate `junction_clearance` and
    # the ring move at the stated length hold too (58 gates, 0 failed at -5 and 5 degrees,
    # measured in the final review), and with the solve of the take-off (`full_band`).
    craft, solve = _plain(params)
    made = hs.mesh(craft, solve, store=Store(tmp_path / "kept"))
    assert made.report.passed, made.report.table()
    assert tuple(made.lattices) == LIFTING
    assert len(made.junctions) == 4 and made.junction_notes == ()


def test_the_craft_meshes_with_four_junction_records_and_no_note(tmp_path):
    craft, solve = _plain({})
    made = hs.mesh(craft, solve, store=Store(tmp_path / "kept"))
    assert made.report.passed, made.report.table()
    assert all(result.passed for result in made.report.results), made.report.table()
    assert made.junction_notes == ()
    assert sorted((j.part, j.other) for j in made.junctions) == [
        ("front_strut_port", "front_foil"), ("front_strut_stbd", "front_foil"),
        ("rudder_port", "elevator_port"), ("rudder_stbd", "elevator_stbd")]
    counts = {name: lattice.collocation.shape[:2] for name, lattice in made.lattices.items()}
    assert sum(a * b for a, b in counts.values()) == 364      # bound rings
    assert sum(a for a, _ in counts.values()) == 82           # strips


def test_the_wing_and_the_elevators_have_their_build_notes(tmp_path):
    craft, solve = _plain({})
    notes = hs.mesh(craft, solve, store=Store(tmp_path / "kept")).build_notes
    assert len(notes) == 4
    assert [note.split(":")[0] for note in notes] == [
        "front_foil", "front_foil", "elevator_stbd", "elevator_port"]
    assert "'WingOBPort' and 'WingIBPort'" in notes[0]
    assert "'WingIBStbd' and 'WingOBStbd'" in notes[1]
    for note in notes[2:]:
        assert "'AftElevatorPort' and 'AftElevatorStbd'" in note
        assert "joint_gap_m=2e-05 m, joint_angle_deg=0.05" in note
    for note in notes[:2]:
        assert "joint_gap_m=0.001 m" in note
