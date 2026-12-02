"""The MiniPOC vessel of `vessels/minipoc/define.py`: the saved project, the numbers of the old
plant (fcs-sandbox2), the frames, the gates, the symmetry and the import report."""

import hashlib
import json
import math
from pathlib import Path

import numpy as np
import pytest

import hydrosandbox as hs
from hydrosandbox.definition.craft import frame_tree_of
from hydrosandbox.definition.parts import frame_of
from hydrosandbox.definition.typed_shape import typed_shape
from hydrosandbox.handles import BODY
from hydrosandbox.importers.gomboc import loft_chord_parameter, shape_at
from hydrosandbox.mesh.gates import step_ratios
from vessels.minipoc.define import (
    TABLES,
    _read_files,
    _sources,
    import_report,
    minipoc,
    solve,
    tables,
)

ROOT = Path(__file__).parents[2]
PROJECT = ROOT / "vessels" / "minipoc" / "project"
ASSETS = ROOT / "vessels" / "minipoc" / "assets"
DEG = math.pi / 180.0
LIFTING = ("front_foil", "front_strut_port", "front_strut_stbd", "rudder_port", "rudder_stbd",
           "elevator_port", "elevator_stbd")


@pytest.fixture(scope="module")
def vessel():
    return minipoc()


@pytest.fixture(scope="module")
def saved():
    return hs.Project.load(PROJECT)


@pytest.fixture(scope="module")
def made(saved):
    return hs.mesh(saved.craft, saved.solve, import_report=saved.import_report)


def test_the_saved_project_is_current(saved, vessel):
    assert hs.compare(saved.craft, vessel) == []
    assert hs.compare(saved.solve, solve()) == []
    assert saved.import_report is not None
    assert hs.compare(saved.import_report, import_report(vessel)) == []


def test_numbers_of_the_old_plant(vessel):
    p = vessel
    assert p.body.mass_kg == 71.1
    assert np.allclose(p.body.inertia_cg_kgm2, np.diag([9.474, 10.814, 10.375]), atol=1e-3)
    foil = np.array([s.le_m for s in p.part("front_foil", hs.Foil).sections])
    assert all(s.chord_m == pytest.approx(0.10596, abs=1e-5) for s in p.part("front_foil", hs.Foil).sections)
    # The front foil is the starboard half of the file mirrored, as the old plant builds it
    # (cad/wings.py:127-142): the starboard tip is at file y -0.904 and the centre line at -0.372,
    # so the tips are at +-(0.904 - 0.372) = +-0.532 and the span is 1.064. The port element of
    # the file (tip at file y 0.16077, 0.5328 from the centre line) is not used.
    assert foil[0, 1] == pytest.approx(-0.532, abs=1e-4)
    assert foil[-1, 1] == pytest.approx(0.532, abs=1e-4)
    assert foil[-1, 1] - foil[0, 1] == pytest.approx(1.064, abs=2e-4)
    rudder = p.part("rudder_stbd", hs.Strut).sections
    assert rudder[0].chord_m == pytest.approx(0.0931, abs=1e-4)
    assert rudder[-1].chord_m == pytest.approx(0.0500, abs=1e-4)
    elevator = p.part("elevator_stbd", hs.Foil).sections
    root = elevator[len(elevator) // 2]
    assert root.chord_m == pytest.approx(0.0693, abs=2e-4)
    assert elevator[0].chord_m == pytest.approx(0.0206, abs=2e-4)
    assert elevator[-1].chord_m == pytest.approx(0.0206, abs=2e-4)
    yaw_axis = np.array([-0.0862, 0.0, 0.9963]) / np.linalg.norm([-0.0862, 0.0, 0.9963])
    for side, sign in (("port", -1.0), ("stbd", 1.0)):
        # The yaw joint is next to the body; the rake joint is on the yaw joint, and the rudder
        # and the elevator are on the rake joint (the old plant's order).
        yaw = p.thing(f"yaw_{side}", hs.Joint)
        rake = p.thing(f"rake_{side}", hs.Joint)
        assert p.part(f"rudder_{side}", hs.Strut).on is rake and rake.parent is yaw
        assert rake.at_m == yaw.at_m                                # one place in the craft axes
        assert frame_of(p.part(f"elevator_{side}", hs.Foil)) == frame_of(p.part(f"rudder_{side}", hs.Strut))
        rake_joint = frame_tree_of(vessel).joint(frame_of(p.part(f"rudder_{side}", hs.Strut)))
        assert rake_joint is not None and rake_joint.axis is not None and rake_joint.angle == rake.angle
        assert np.allclose(rake_joint.axis, (0.0, 1.0, 0.0), atol=1e-15)
        assert np.allclose(rake_joint.at_m, (0.0, 0.0, 0.0), atol=1e-15)
        yaw_joint = frame_tree_of(vessel).joint(rake_joint.parent)
        assert yaw_joint is not None and yaw_joint.axis is not None and yaw_joint.angle == yaw.angle
        assert yaw_joint.parent == BODY
        assert np.allclose(yaw_joint.axis, yaw_axis, atol=1e-4)
        assert np.allclose(yaw_joint.at_m, (-0.7439, sign * 0.3815, 0.0687), atol=1e-4)
        assert rake.limits_rad == pytest.approx((-4 * DEG, 10 * DEG))
        assert yaw.limits_rad == pytest.approx((-30 * DEG, 30 * DEG))
        flap = p.thing(f"flap_{side}", hs.Flap)
        assert flap.limits_rad == pytest.approx((-7 * DEG, 15 * DEG))
        taus = {a.name: a.time_constant_s for a in p.actuators}
        assert {taus[f"rake_{side}"], taus[f"yaw_{side}"], taus[f"flap_{side}"]} == {0.05}
        prop = p.part(f"prop_{side}", hs.Propeller)
        assert prop.limits_revps == (0.0, 120.0) and taus[f"prop_{side}"] == 0.1
    assert {f.hinge_x_over_c for f in p.part("front_foil", hs.Foil).flaps} == {0.618}
    assert [a.name for a in p.actuators] == ["flap_port", "flap_stbd", "rake_port", "rake_stbd",
                                             "yaw_port", "yaw_stbd", "prop_port", "prop_stbd"]
    assert all(len(a.drives) == 1 and a.limits is None for a in p.actuators)
    assert len(p.parts) == 13 and len(vessel.controls()) == 8


def test_positions_of_the_dispatch(vessel):
    """The placement, against the positions that the study computed from the files and the old
    plant's placement (body axes at zero joint angles, tolerance 1e-3 m)."""
    p = vessel
    tol = 1e-3
    for s in p.part("front_foil", hs.Foil).sections:  # the quarter chord stays where the file puts it
        assert s.twist_rad == pytest.approx(2.0 * DEG, abs=1e-12)
        quarter = np.array(s.le_m) + 0.25 * s.chord_m * np.array(
            [-math.cos(s.twist_rad), 0.0, math.sin(s.twist_rad)])
        assert quarter[[0, 2]] == pytest.approx([0.0982 - 0.25 * 0.10596, 0.4244], abs=tol)
    for side, sign in (("port", -1.0), ("stbd", 1.0)):
        strut = p.part(f"front_strut_{side}", hs.Strut).sections
        assert strut[0].le_m == pytest.approx((0.0388, sign * 0.373, 0.0864), abs=tol)
        assert all(s.chord_m == pytest.approx(0.0846, abs=tol) for s in strut)
        # The foot is on the line from the top to the foot of the file (0.249, 0.4244), above it.
        top, foot = np.array(strut[0].le_m), np.array(strut[-1].le_m)
        line = np.array([0.0388, sign * 0.249, 0.4244]) - top
        off = (foot - top) - np.dot(foot - top, line) / np.dot(line, line) * line
        assert np.linalg.norm(off) < tol and foot[2] < 0.4244
        rudder = p.part(f"rudder_{side}", hs.Strut).sections
        assert rudder[0].le_m == pytest.approx((-0.7439, sign * 0.3815, 0.0687), abs=tol)
        assert rudder[-1].le_m[2] == pytest.approx(0.4141, abs=tol)
        assert rudder[-1].le_m[0] == pytest.approx(-0.7836, abs=tol)
        elevator = np.array([s.le_m for s in p.part(f"elevator_{side}", hs.Foil).sections])
        assert elevator[:, 2] == pytest.approx(0.4141, abs=tol)
        root = elevator[len(elevator) // 2]
        assert root == pytest.approx((-0.7153, sign * 0.3815, 0.4141), abs=tol)
        assert elevator[[0, -1], 0] == pytest.approx([-0.7639, -0.7639], abs=tol)
        assert elevator[[0, -1], 1] - sign * 0.3815 == pytest.approx([-0.1442, 0.1442], abs=tol)
        pod = p.part(f"pod_{side}", hs.Pod)
        assert pod.nose_m == pytest.approx((0.1894, sign * 0.249, 0.425), abs=tol)
        assert pod.stations[-1][0] - pod.stations[0][0] == pytest.approx(0.3774, abs=tol)
        prop = p.part(f"prop_{side}", hs.Propeller)
        assert prop.position_m == pytest.approx((-0.188, sign * 0.249, 0.425), abs=tol)
        assert prop.axis == (1.0, 0.0, 0.0) and prop.diameter_m == 0.1
        assert str(prop.speed) == f"prop_{side}.speed" and str(prop.command) == f"prop_{side}_cmd"
        radar = p.part(f"radar_{side}", hs.HeightRadar)
        assert radar.position_m == pytest.approx((0.9401, sign * 0.145, -0.0669), abs=tol)
        assert radar.boresight == (0.0, 0.0, 1.0)


def test_the_frames_move_the_aft_parts(vessel):
    angles = {vessel.thing("rake_stbd", hs.Joint).angle: 0.1, vessel.thing("yaw_stbd", hs.Joint).angle: 0.0,
              vessel.thing("rake_port", hs.Joint).angle: 0.0, vessel.thing("yaw_port", hs.Joint).angle: 0.0}
    tree, elevator = frame_tree_of(vessel), frame_of(vessel.part("elevator_stbd", hs.Foil))
    yaw_frame, elevator_joint = tree.parent(elevator), tree.joint(elevator)
    assert yaw_frame is not None and elevator_joint is not None
    yaw_joint = tree.joint(yaw_frame)
    assert yaw_joint is not None and yaw_joint.axis is not None
    pivot = np.array(yaw_joint.at_m)
    assert np.allclose(elevator_joint.at_m, 0.0)
    sections = vessel.part("elevator_stbd", hs.Foil).sections
    root = np.array(sections[len(sections) // 2].le_m)
    c, s = math.cos(0.1), math.sin(0.1)
    turn = np.array([[c, 0.0, s], [0.0, 1.0, 0.0], [-s, 0.0, c]])  # right-hand about +y
    moved = frame_tree_of(vessel).motion(frame_of(vessel.part("elevator_stbd", hs.Foil)), angles).apply(root)
    assert np.allclose(moved, turn @ (root - pivot) + pivot, atol=1e-12)
    # The root is below the pivot: a positive rake moves it forward, and the nose goes up.
    assert moved[0] > root[0]
    tip = np.array(sections[-1].le_m)
    trailing = tip + sections[-1].chord_m * np.array([-1.0, 0.0, 0.0])
    after = frame_tree_of(vessel).motion(frame_of(vessel.part("elevator_stbd", hs.Foil)), angles).apply(np.stack([tip, trailing]))
    assert after[1, 2] - after[0, 2] > 0.0  # the trailing edge is lower than the leading edge
    # Rake and yaw together: the old plant's rule, p' = pivot + R_yaw R_rake (p - pivot), each
    # axis in the body at zero angles (fcs-sim articulation.py, ll_core/core.py:414-422).
    both = {vessel.thing("rake_stbd", hs.Joint).angle: 0.1, vessel.thing("yaw_stbd", hs.Joint).angle: 0.2,
            vessel.thing("rake_port", hs.Joint).angle: 0.0, vessel.thing("yaw_port", hs.Joint).angle: 0.0}
    yaw_axis = np.array(yaw_joint.axis)
    old_plant = pivot + _turn(yaw_axis, 0.2) @ _turn(np.array([0.0, 1.0, 0.0]), 0.1) @ (root - pivot)
    other_order = pivot + _turn(np.array([0.0, 1.0, 0.0]), 0.1) @ _turn(yaw_axis, 0.2) @ (root - pivot)
    moved = frame_tree_of(vessel).motion(frame_of(vessel.part("elevator_stbd", hs.Foil)), both).apply(root)
    assert np.allclose(moved, old_plant, atol=1e-12)
    assert np.linalg.norm(old_plant - other_order) > 1e-3   # the test tells the two orders apart
    for part in (vessel.part("elevator_port", hs.Foil), vessel.part("rudder_port", hs.Strut)):
        still = frame_tree_of(vessel).motion(frame_of(part), both).apply(np.array(part.sections[0].le_m))
        assert np.allclose(still, part.sections[0].le_m, atol=1e-15)
    for part in (vessel.part("elevator_port", hs.Foil), vessel.part("rudder_port", hs.Strut)):
        still = frame_tree_of(vessel).motion(frame_of(part), angles).apply(np.array(part.sections[0].le_m))
        assert np.allclose(still, part.sections[0].le_m, atol=1e-15)
    for part in (vessel.part("front_foil", hs.Foil), vessel.part("front_strut_stbd", hs.Strut), vessel.part("pod_stbd", hs.Pod), vessel.part("prop_stbd", hs.Propeller)):
        assert frame_of(part) == BODY


def _turn(axis, angle):
    """The rotation matrix of `angle` about the unit `axis`, right-hand rule (Rodrigues)."""
    k = np.array([[0.0, -axis[2], axis[1]], [axis[2], 0.0, -axis[0]], [-axis[1], axis[0], 0.0]])
    return np.eye(3) + math.sin(angle) * k + (1.0 - math.cos(angle)) * (k @ k)


def test_all_gates_pass(saved, made):
    assert made.report.passed, made.report.table()
    rows = [r.part for r in made.report.results if r.name == "source_position"]
    assert sorted(rows) == sorted(LIFTING)

    def count(part):
        return made.of(part).x_over_c.size - 1

    assert count(saved.craft.part("front_foil", hs.Foil)) == 4
    assert count(saved.craft.part("front_strut_port", hs.Strut)) == 3 and count(saved.craft.part("front_strut_stbd", hs.Strut)) == 3
    assert count(saved.craft.part("rudder_port", hs.Strut)) in (2, 3) and count(saved.craft.part("rudder_stbd", hs.Strut)) in (2, 3)
    assert count(saved.craft.part("elevator_port", hs.Foil)) == 2 and count(saved.craft.part("elevator_stbd", hs.Foil)) == 2


def test_the_speed_range_is_the_range_of_use_inside_the_limits_with_a_margin(saved, made):
    """The speed range is the speed sweep of the old plant, 4.5 to 8.0 m/s (surfaces.py:64-67,
    82 of fcs-sandbox2). At each end the step ratio of each lifting part is inside the limits of
    the `step_ratio` gate by more than 1 %."""
    plan = saved.solve
    assert plan.dt_s == 0.005 and plan.reference_speed_ms == 6.0
    assert plan.speed_range_ms == (4.5, 8.0)
    low, high = plan.step_ratio_limits
    for part in saved.craft.lifting_parts():
        for ratio in step_ratios(made.of(part), plan):   # the lattice of the mesh
            assert 1.01 * low < ratio < high / 1.01, (part.name, ratio)


def test_the_craft_is_symmetric(made, saved):
    def mirrored(points):
        return points * np.array([1.0, -1.0, 1.0])

    p = saved.craft
    whole = made.of(p.part("front_foil", hs.Foil))
    assert np.allclose(mirrored(whole.nodes[::-1]), whole.nodes, atol=1e-9, rtol=0.0)
    for name in ("front_strut", "rudder"):  # listed top to foot on each side
        port, stbd = made.of(p.part(f"{name}_port", hs.Strut)), made.of(p.part(f"{name}_stbd", hs.Strut))
        for field in ("nodes", "ring_nodes", "collocation"):
            assert np.allclose(mirrored(getattr(stbd, field)), getattr(port, field), atol=1e-9)
        # The upper side of a strut is chord x m: listed top to foot on both sides, the port
        # normal is the mirror of the starboard normal with its sign changed. The x part differs
        # by up to 1.6e-6: StrutSec and RudderSec are symmetric to 5e-7 of the chord, not exactly.
        # The camber line of StrutSec is -1.32e-7 of the chord at x/c = 1/3. The normal of a ring
        # is the normal of the aft half of its panel (design 19.11, item 1b), so the first ring
        # takes this camber over a sixth of the chord: n_x = 6 x 1.32e-7 = 7.9e-7 on each side,
        # with the same sign.
        assert np.allclose(mirrored(stbd.normals)[..., 1:], -port.normals[..., 1:], atol=1e-9)
        assert np.allclose(mirrored(stbd.normals), -port.normals, atol=2e-6)
    port, stbd = made.of(p.part("elevator_port", hs.Foil)), made.of(p.part("elevator_stbd", hs.Foil))  # port to starboard
    for field in ("nodes", "ring_nodes", "collocation", "normals"):
        assert np.allclose(mirrored(getattr(stbd, field)[::-1]), getattr(port, field), atol=1e-9)


def test_the_import_report_lists_what_was_not_imported(saved):
    report = saved.import_report
    assert report is not None and report.kind == "gomboc"
    names = sorted(Path(source.path).name for source in report.sources)
    assert names == ["aft_251017_v5_5cm.foil", "articulation.json", "front_251017_v4.foil",
                     "minipoc_propeller_cfd_curves.csv", "positions.json"]
    for source in report.sources:
        assert not Path(source.path).is_absolute()
        assert hashlib.sha256((ROOT / source.path).read_bytes()).hexdigest() == source.sha256
    notes = " ".join(report.notes).lower()
    for item in ("hull", "inertial unit", "motor model", "ramp"):
        assert item in notes, item
    assert "thrust curve" not in notes and "wake fraction" not in notes
    for part in ("front_strut_port", "front_strut_stbd"):
        assert any(part in note and "trimmed" in note for note in report.notes), part
    assert "rake" in notes and "right-hand" in notes
    for deviation in report.deviations:
        assert "5 x" in deviation.reference and "between the two end sections" in deviation.reference


CURVES = ASSETS / "minipoc_propeller_cfd_curves.csv"


def test_the_open_water_record_of_the_minipoc(vessel):
    """The two propellers have the cubics fitted to the CFD curve file (design 19.36): within
    0.19 % of the largest `K_T` and 0.93 % of the largest `K_Q` at the 13 points (bands 0.25 %
    and 1.0 %)."""
    data = np.loadtxt(CURVES, delimiter=",", skiprows=1)
    assert data.shape == (13, 4)
    j, kt, kq = data[:, 0], data[:, 1], data[:, 2] / 10.0
    for side in ("port", "stbd"):
        record = vessel.part(f"prop_{side}").open_water
        assert record is not None
        assert record.kt == pytest.approx((0.503559, -0.42431, 0.125257, -0.039024), abs=1e-5)
        assert record.kq == pytest.approx((0.099406, -0.08904, 0.051152, -0.020949), abs=1e-5)
        assert record.j_range == (0.2, 1.6) and record.wake_fraction == 0.0
        kt_error = np.abs(np.polyval(record.kt[::-1], j) - kt).max() / np.abs(kt).max()
        kq_error = np.abs(np.polyval(record.kq[::-1], j) - kq).max() / np.abs(kq).max()
        print(f"{side}: K_T {kt_error:.4%}, K_Q {kq_error:.4%} of the largest value")
        assert kt_error < 0.0025 and kq_error < 0.010


def test_mean_and_p95_of_a_deviation_are_over_the_on_surface_distances(saved, vessel):
    """`PartDeviation.mean_m` and `p95_m` are over the on-surface distances only (the record
    docstring): computed again here for the front foil, the same rule as the importer."""
    part = vessel.part("front_foil", hs.Foil)
    surface = _sources(_read_files()).front_foil
    eta = part.shape.stations
    s = loft_chord_parameter()
    upper, lower = part.shape.surface(0.5 * (eta[:-1] + eta[1:]), s)
    shape_upper, shape_lower = shape_at(surface.section.base_xy(), s)
    values = np.array([section.le_m[1] for section in part.sections])
    mid = surface.cut(0.5 * (values[:-1] + values[1:]))
    on_surface = np.concatenate([
        np.linalg.norm(upper - mid.points(shape_upper), axis=-1).ravel(),
        np.linalg.norm(lower - mid.points(shape_lower), axis=-1).ravel(),
    ])
    stored = saved.import_report.of(saved.craft.part("front_foil", hs.Foil))
    assert stored.on_surface_max_m == pytest.approx(on_surface.max(), abs=1e-12)
    assert stored.mean_m == pytest.approx(on_surface.mean(), abs=1e-12)
    assert stored.p95_m == pytest.approx(np.percentile(on_surface, 95.0), abs=1e-12)
    for deviation in saved.import_report.deviations:
        assert deviation.mean_m <= deviation.p95_m <= deviation.on_surface_max_m


def test_the_saved_documents_hold_no_path_of_this_machine():
    for path in sorted(PROJECT.glob("*.json")):
        text = path.read_text()
        assert str(ROOT) not in text and "/home/" not in text, path.name
        assert "vessels/minipoc/define.py" in text, path.name


def test_the_strut_feet_end_on_the_mean_surface_of_the_front_foil(vessel):
    p = vessel
    foil = p.part("front_foil", hs.Foil)
    edges = np.array([s.le_m for s in foil.sections])
    lengths = np.linalg.norm(np.diff(edges, axis=0), axis=1)
    stations = np.concatenate(([0.0], np.cumsum(lengths) / lengths.sum()))
    x_over_c = np.linspace(0.0, 1.0, 4001)
    for side in ("port", "stbd"):
        strut = p.part(f"front_strut_{side}", hs.Strut).sections
        foot = np.array(strut[-1].le_m)
        # The front foil has a section where the strut meets it.
        k = int(np.argmin(np.abs(edges[:, 1] - foot[1])))
        assert edges[k, 1] == pytest.approx(foot[1], abs=1e-12)
        nodes, _ = foil.shape.mean_surface(np.array([stations[k]]), x_over_c)
        under = nodes[0][(nodes[0, :, 0] <= foot[0]) & (nodes[0, :, 0] >= foot[0] - strut[-1].chord_m)]
        assert under.size > 0
        highest = under[:, 2].min()
        assert foot[2] <= highest + 1e-12        # not below the mean surface
        assert foot[2] >= highest - 1e-4         # and not far above it


def test_the_elevator_has_its_root_section_at_the_leg(vessel):
    p = vessel
    for side in ("port", "stbd"):
        rudder_foot = p.part(f"rudder_{side}", hs.Strut).sections[-1].le_m
        y = [s.le_m[1] for s in p.part(f"elevator_{side}", hs.Foil).sections]
        assert min(abs(value - rudder_foot[1]) for value in y) < 1e-12


# Added in the fix wave of stage 1b: the placement against the old plant itself.

PLACEMENT = ROOT / "tests" / "vessels" / "data" / "minipoc_fs2_placement.json"
OLD_NAMES = {"front_foil": "front_foil", "front_strut_port": "front_strut_P",
             "front_strut_stbd": "front_strut_S", "rudder_port": "rudder_P",
             "rudder_stbd": "rudder_S", "elevator_port": "elev_P", "elevator_stbd": "elev_S"}


@pytest.fixture(scope="module")
def old_plant():
    """The placed wings and the mounts of the old plant (scripts/record_minipoc_placement.py)."""
    return json.loads(PLACEMENT.read_text())


def test_the_sections_are_where_the_old_plant_puts_them(saved, old_plant):
    """Each section of the saved MiniPOC at a station of the old plant (the same span
    coordinate within 1e-9 m) has its leading and its trailing edge within 1e-6 m of the
    edges of the old plant (`xsec_le_te` of fcs-sim). The front struts are trimmed at the foot,
    so only their top is at a station of the old plant."""
    fewest = {"front_foil": 3, "front_strut_port": 1, "front_strut_stbd": 1, "rudder_port": 2,
              "rudder_stbd": 2, "elevator_port": 3, "elevator_stbd": 3}
    for name, old_name in OLD_NAMES.items():
        part = saved.craft.part(name)
        axis = 1 if isinstance(part, hs.Foil) else 2
        frames = typed_shape(part).frames
        le = frames.edge
        te = le + frames.chord_m[:, None] * frames.c()
        old = old_plant["wings"][old_name]
        matched = 0
        for old_le, old_te in zip(np.array(old["le_m"]), np.array(old["te_m"]), strict=True):
            k = int(np.argmin(np.abs(le[:, axis] - old_le[axis])))
            if abs(le[k, axis] - old_le[axis]) > 1e-9:
                continue
            matched += 1
            assert np.linalg.norm(le[k] - old_le) < 1e-6, (name, k)
            assert np.linalg.norm(te[k] - old_te) < 1e-6, (name, k)
        assert matched >= fewest[name], (name, matched)


def test_the_pivots_and_the_axes_are_those_of_the_old_plant(saved, old_plant):
    tree = frame_tree_of(saved.craft)
    for side, old_side in (("port", "P"), ("stbd", "S")):
        for part_name in (f"rudder_{side}", f"elevator_{side}"):
            old_name = OLD_NAMES[part_name]
            rake_old, yaw_old = old_plant["mounts"][old_name]  # innermost first
            assert (rake_old["angle"], yaw_old["angle"]) == (f"rake_{old_side}", f"yaw_{old_side}")
            rake = tree.joint(frame_of(saved.craft.part(part_name)))
            assert rake is not None and rake.axis is not None
            yaw = tree.joint(rake.parent)
            assert yaw is not None and yaw.axis is not None and yaw.parent == BODY
            assert np.allclose(rake.at_m, 0.0, atol=1e-9)  # the rake turns about the yaw pivot
            assert np.allclose(yaw.at_m, rake_old["hinge_m"], atol=1e-9, rtol=0.0)
            assert np.allclose(yaw.at_m, yaw_old["hinge_m"], atol=1e-9, rtol=0.0)
            assert np.allclose(rake.axis, rake_old["axis"], atol=1e-9, rtol=0.0)
            assert np.allclose(yaw.axis, yaw_old["axis"], atol=1e-9, rtol=0.0)


def test_a_point_moves_by_rake_and_yaw_as_in_the_old_plant(saved, old_plant):
    """A starboard point moved by rake 0.1 rad and yaw 0.2 rad: `FrameTree.motion` against the
    rule of the old plant, written here with plain rotation matrices from the recorded hinge
    and axes (innermost mount first: p <- R (p - hinge) + hinge), and against the point that the
    old plant moved itself."""
    motion = old_plant["motion"]
    point = np.array(motion["point_m"])
    moved = point.copy()
    for mount in old_plant["mounts"][motion["wing"]]:
        hinge = np.array(mount["hinge_m"])
        moved = _turn(np.array(mount["axis"]), motion["angles"][mount["angle"]]) @ (
            moved - hinge) + hinge
    angles = {saved.craft.thing("rake_stbd", hs.Joint).angle: motion["angles"]["rake_S"],
              saved.craft.thing("yaw_stbd", hs.Joint).angle: motion["angles"]["yaw_S"],
              saved.craft.thing("rake_port", hs.Joint).angle: 0.0, saved.craft.thing("yaw_port", hs.Joint).angle: 0.0}
    ours = frame_tree_of(saved.craft).motion(frame_of(saved.craft.part("elevator_stbd", hs.Foil)), angles).apply(point)
    assert np.linalg.norm(ours - moved) < 1e-12
    assert np.linalg.norm(ours - np.array(motion["moved_m"])) < 1e-12
    assert np.linalg.norm(ours - point) > 1e-2


def test_no_part_bends_and_a_bend_swept_the_same_way_is_refused(vessel):
    """The parts are made from nominal sections; the station rule is exact for them only where
    no bend has its two sides swept the same way. No MiniPOC part bends; `_check_bends` refuses
    a swept wing that goes on into a swept winglet."""
    from vessels.minipoc.define import _check_bends

    for part in vessel.lifting_parts():
        lateral = typed_shape(part).frames.lateral
        assert np.all(np.sum(lateral[1:] * lateral[:-1], axis=1) > 1.0 - 1e-12), part.name
        _check_bends(part)
    airfoil = hs.Airfoil.naca4("0012")
    swept = hs.Foil("swept", (hs.Section((0.0, 0.0, 0.0), 0.1, airfoil),
                              hs.Section((-0.1, 0.4, 0.0), 0.1, airfoil),
                              hs.Section((-0.15, 0.4, -0.1), 0.1, airfoil)))
    with pytest.raises(hs.InvalidDefinition, match="swept the same way") as error:
        _check_bends(swept)
    assert error.value.data["part"] == "swept" and error.value.data["section"] == 1
    mirrored = hs.Foil("v", (hs.Section((-0.1, -0.4, 0.1), 0.1, airfoil),
                             hs.Section((0.0, 0.0, 0.0), 0.1, airfoil),
                             hs.Section((-0.1, 0.4, 0.1), 0.1, airfoil)))
    _check_bends(mirrored)  # a V foil with mirrored sweeps: the rule is exact


def test_the_tables_of_the_craft_belong_to_it(saved):
    """Each section of each lifting part has a table with its `section_id` and the hinge of the
    flap of its part (None with no flap); there is no other table. The Reynolds axis covers
    `U c / nu` for each chord of the section and each speed up to the top of the speed range (design 19.36)."""
    found = {table.section: table for table in tables()}
    needed = {}
    for part in saved.craft.lifting_parts():
        hinges = {flap.hinge_x_over_c for flap in getattr(part, "flaps", ())}
        hinge = hinges.pop() if hinges else None
        for section in part.sections:
            key = hs.section_id(section.airfoil)
            assert key in found, (part.name, section.airfoil.name)
            assert found[key].name == section.airfoil.name
            assert found[key].hinge_x_over_c == hinge, (part.name, key)
            needed.setdefault(key, []).append(section.chord_m)
    assert set(found) == set(needed) and len(found) == 4
    low, high = saved.solve.speed_range_ms[0], saved.solve.speed_range_ms[1]
    for key, chords in needed.items():
        re = found[key].re
        assert re[0] <= low * min(chords) / 1.189e-6 and re[-1] >= high * max(chords) / 1.189e-6
    print(f"{len(found)} tables, {sum(p.stat().st_size for p in TABLES.glob('*.npz'))} bytes")
