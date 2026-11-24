# tests/mesh/test_junction_snap.py
# Design 19.23, rule F, with the rulings R7 to R9 of the plan: the nodes of a junction end move
# along the span direction of their node line onto the lattice of the other part and are welded
# onto its nearest node line; the rows to the nearest hard point move with the end (one strip
# width); the ring nodes of the end row go onto the other lattice; the mesh keeps a record of
# each welded junction.
import math
from pathlib import Path
from typing import NamedTuple

import numpy as np
import pytest
from helpers import AF, BODY_PART, TeeParts, lone_wing, reference, tee

import hydrosandbox as hs
from hydrosandbox.mesh.gates import GateReport
from hydrosandbox.mesh.junctions import (
    JUNCTION_FRACTION,
    Junction,
    grid_triangles,
    point_segment_distances,
    point_triangle_distances,
)
from hydrosandbox.mesh.lattice import lattice, rings_and_collocation

ROOT = Path(__file__).resolve().parents[2]


def _on_lattice(points, other):
    """The largest distance from `points` (n, 3) to the triangles of the node grid of `other`."""
    triangles = grid_triangles(np.asarray(other.nodes))[0]
    return float(point_triangle_distances(np.asarray(points), triangles)[1].min(axis=1).max())


def _foot(mesh):
    """The nodes of the last row (the foot) of the strut."""
    return np.asarray(mesh.lattices["strut"].nodes[-1])


def _line_at(lat, y_m):
    """The span node index of `lat` whose nodes are all at y = `y_m`."""
    found = [i for i in range(lat.nodes.shape[0]) if np.allclose(lat.nodes[i, :, 1], y_m,
                                                                  atol=1e-12)]
    assert len(found) == 1
    return found[0]


def test_flat_tee_gap_closes():
    _, mesh = tee(0.002)
    assert np.abs(_foot(mesh)[:, 2] - 0.45).max() <= 1e-12
    line = _line_at(mesh.lattices["foil"], 0.0)
    (record,) = mesh.junctions
    assert (record.part, record.end, record.other, record.line) == ("strut", 1, "foil", line)
    assert record.moved_m == pytest.approx(0.002)
    assert mesh.junction_notes == ()


def test_rows_to_the_hard_point_move_with_the_end_and_normals_stay():
    # R8: the strut has no inner hard point, so row i moves by eta_i x the move of the end (the
    # other end is the hard point at eta 0): the strips keep one width. R7: the ring nodes of the
    # end row are on the foil lattice; the other ring nodes and the collocation points are made
    # from the moved nodes.
    vessel, mesh = tee(0.002)
    snapped = mesh.lattices["strut"]
    built = lattice(vessel.parts.strut, mesh.plan.of(vessel.parts.strut),
                    junction_ends=(False, True))
    share = np.asarray(built.eta)
    np.testing.assert_allclose(snapped.nodes[..., 2] - built.nodes[..., 2],
                               0.002 * share[:, None] * np.ones((1, built.nodes.shape[1])),
                               rtol=0.0, atol=1e-15)
    np.testing.assert_array_equal(snapped.nodes[..., :2], built.nodes[..., :2])
    widths = np.diff(np.asarray(snapped.nodes[:, 0, 2]))
    inner = widths[1:] if built.eta[0] > 0.0 else widths              # the free tip strip
    assert inner.max() - inner.min() <= 1e-12                          # one strip width
    rings, collocation = rings_and_collocation(np.asarray(snapped.nodes))
    np.testing.assert_array_equal(snapped.ring_nodes[:-1], rings[:-1])
    np.testing.assert_array_equal(snapped.collocation, collocation)
    foot_rings = np.asarray(snapped.ring_nodes[-1])
    assert _on_lattice(foot_rings[:-1], mesh.lattices["foil"]) <= 1e-12
    assert foot_rings[-1, 0] < -0.1                                    # behind the foil
    assert np.abs(foot_rings[:, 2] - 0.45).max() <= 1e-12              # the move of the nearest
    np.testing.assert_array_equal(snapped.normals, built.normals)
    np.testing.assert_array_equal(snapped.eta, built.eta)
    np.testing.assert_array_equal(snapped.flap, built.flap)
    assert np.abs(built.nodes[-1, :, 2] - 0.448).max() <= 1e-12


def test_strut_behind_the_foil_keeps_a_straight_foot():
    _, mesh = tee(0.002, strut_chord_m=0.13)
    foot = _foot(mesh)
    assert foot[:, 0].min() < -0.1                               # a node behind the foil
    assert np.abs(foot[:, 2] - 0.45).max() <= 1e-12


def test_cambered_foot_is_on_the_foil_lattice():
    _, mesh = tee(0.0, foil_chord_m=0.14, strut_x_m=-0.01, foil_airfoil="4412",
                  strut_end_z_m=0.444)
    foot = _foot(mesh)
    assert foot[:, 0].min() >= -0.14                             # the strut is over the foil
    foil = mesh.lattices["foil"]
    assert _on_lattice(foot, foil) <= 1e-12
    rings = np.asarray(mesh.lattices["strut"].ring_nodes)
    assert _on_lattice(rings[-1, :-1], foil) <= 1e-12            # R7
    # The ring node aft of the trailing edge is on the line from the ring node before it
    # through the trailing-edge node (the bound side of the trailing-edge ring ends there).
    np.testing.assert_allclose(rings[-1, -1] - foot[-1], (foot[-1] - rings[-1, -2]) / 3.0,
                               rtol=0.0, atol=1e-15)
    assert np.abs(foot[:, 1]).max() <= 1e-12                     # on the foil node line at y 0
    (record,) = mesh.junctions
    assert (record.part, record.end, record.other) == ("strut", 1, "foil")
    assert 0.0 < record.moved_m < 0.006


def test_end_near_a_node_line_is_welded_onto_it():
    # R9: 3 mm beside the foil node line at y 0, inside the limit of 0.05 x 0.1 m = 5 mm.
    _, mesh = tee(0.0, strut_y_m=0.003)
    assert JUNCTION_FRACTION == 0.05
    (record,) = mesh.junctions
    line = _line_at(mesh.lattices["foil"], 0.0)
    assert (record.part, record.end, record.other, record.line) == ("strut", 1, "foil", line)
    assert record.moved_m == pytest.approx(0.003)
    assert np.abs(_foot(mesh)[:, 1]).max() <= 1e-12
    assert mesh.junction_notes == ()


def test_end_beside_a_node_line_gets_a_note():
    # A foil chord of 0.3 m: the foil station at y 0 is a junction station (8 mm < 0.05 x 0.3 m),
    # so its node line is a hard point and can take the weld; 8 mm > 0.05 x 0.1 m.
    _, mesh = tee(0.0, foil_chord_m=0.3, strut_y_m=0.008)
    assert mesh.junctions == ()
    (note,) = mesh.junction_notes
    assert "beside the node lines of foil" in note
    assert note == "strut end 1: beside the node lines of foil (8.000 mm), no wake rule"
    assert np.abs(_foot(mesh)[:, 1] - 0.008).max() <= 1e-12     # no weld


@pytest.mark.parametrize("foil_strips", [16, 32, 64, 128])
def test_end_beside_a_hard_point_gets_a_note_at_each_strip_count(foil_strips):
    # Ruling R15: the weld takes a node line of the other part only when it is a hard point of
    # its strip layout or is at the foot within round-off. The strut is at y 20 mm and the foil
    # has no section there; its section at y 0 is not a junction station (20 mm > 7 mm) and its
    # tips have a free tip width, so no node line of the foil is at a hard point. At 52f8c26 the
    # foot went onto a node line that is not a hard point from 32 strips: y 24.615, 24.806 and
    # 18.677 mm at 32, 64 and 128 strips, and all gates passed.
    _, mesh = tee(0.0, foil_chord_m=0.14, strut_x_m=-0.01, strut_y_m=0.02,
                  foil_strips=foil_strips, strut_strips=foil_strips // 2)
    assert mesh.junctions == ()
    assert mesh.junction_notes == (
        "strut end 1: no node line of foil at a hard point or at the foot, no wake rule",)
    assert np.abs(_foot(mesh)[:, 1] - 0.02).max() <= 1e-12       # no weld
    assert {gate.name for gate in mesh.report.failed()} == {"junction_clearance"}
    assert mesh.snapped_ends == (("strut", 1, "foil"),)


def test_end_on_a_node_line_with_no_section_is_welded():
    # Ruling R15, round-off part: the foil has its two end sections only, so its node line at
    # y 0 is not a hard point; the strut foot is on it (within round-off) and gets the record.
    _, mesh = tee(0.0, middle_section=False, foil_strips=16, strut_strips=8)
    (record,) = mesh.junctions
    assert (record.part, record.end, record.other) == ("strut", 1, "foil")
    assert record.line == _line_at(mesh.lattices["foil"], 0.0)
    assert record.moved_m <= 1e-12
    assert mesh.junction_notes == ()


def test_end_over_the_free_tip_width_of_the_foil_gets_a_note():
    # The foot touches the mean surface of the foil 8 mm inside its tip (the tip of the foil is
    # not a junction end: 8 mm > 5 mm); the lattice of the foil ends a free tip width inside the
    # tip, so no node of the foot has a lattice under it.
    _, mesh = tee(0.002, strut_y_m=0.392)
    assert float(np.max(mesh.lattices["foil"].nodes[..., 1])) < 0.392
    assert mesh.junctions == ()
    assert mesh.junction_notes == ("strut end 1: no lattice of another part under it",)
    assert np.abs(_foot(mesh)[:, 2] - 0.448).max() <= 1e-12     # no move
    assert mesh.snapped_ends == ()


@pytest.mark.parametrize(("strut_y_m", "end"), [(0.4, 1), (-0.4, 0)])
def test_foil_end_of_an_l_on_a_cambered_foil_says_the_strut_is_joined_on_it(strut_y_m, end):
    # An L on a NACA 4412 foil: the strut is welded onto the end line of the foil (a record of
    # the strut). The span lines of the end row of the foil do not cross the strut lattice, so
    # the foil end has no record; its note says that the strut is joined on that end.
    _, mesh = tee(0.0, strut_y_m=strut_y_m, foil_airfoil="4412", strut_end_z_m=0.444,
                  foil_strips=16, strut_strips=8)
    (record,) = mesh.junctions
    line = 0 if end == 0 else mesh.lattices["foil"].nodes.shape[0] - 1
    assert (record.part, record.end, record.other, record.line) == ("strut", 1, "foil", line)
    note = (f"foil end {end}: strut end 1 is joined on this end (its record has the wake rule); "
            "no lattice of another part under this end")
    assert mesh.junction_notes == (note,)


class _HingedTeeParts(NamedTuple):
    body: hs.RigidBody
    foil: hs.Foil
    strut: hs.Strut
    rake: hs.Servo


def test_parts_on_two_frames_are_snapped_and_get_a_note():
    rake = hs.Servo("rake", time_constant_s=0.05, limits_rad=(-0.2, 0.2))
    frames = hs.FrameTree()
    hinge = frames.revolute("hinge", at_m=(0.0, 0.0, 0.0), axis=(0.0, 1.0, 0.0),
                            angle=rake.angle)
    foil = hs.Foil("foil", sections=tuple(hs.Section((0.0, y_m, 0.45), 0.1, AF)
                                          for y_m in (-0.4, 0.0, 0.4)))
    strut = hs.Strut("strut", sections=(hs.Section((0.0, 0.0, 0.0), 0.1, AF),
                                        hs.Section((0.0, 0.0, 0.448), 0.1, AF)), frame=hinge)
    vessel = hs.Vessel("hinged_tee", _HingedTeeParts(BODY_PART, foil, strut, rake),
                       frames=frames)
    plan = hs.MeshPlan.for_vessel(vessel, dt_s=0.005, reference_speed_ms=6.0,
                                  speed_range_ms=(4.0, 10.0))
    mesh = hs.mesh_unchecked(vessel, plan)
    assert np.abs(_foot(mesh)[:, 2] - 0.45).max() <= 1e-12
    assert mesh.junctions == ()
    assert mesh.junction_notes == ("strut end 1: foil is on another frame, no wake rule",)
    assert mesh.snapped_ends == (("strut", 1, "foil"),)       # ruling R16: snapped, no record


def test_reference_boat_records():
    _, mesh = reference()                                        # hs.mesh: the gates pass
    assert mesh.report.passed
    found = [(j.part, j.end, j.other) for j in mesh.junctions]
    assert found == [("front_strut", 1, "front_foil"), ("rudder", 1, "elevator")]
    assert mesh.junction_notes == ()
    assert mesh.snapped_ends == tuple(found)
    for record in mesh.junctions:
        other = mesh.lattices[record.other]
        assert np.allclose(other.nodes[record.line, :, 1], 0.0, atol=1e-12)
        assert 0.0 <= record.moved_m < 0.006
    assert isinstance(mesh.junctions[0], Junction)


def test_minipoc_front_struts_get_records():
    project = hs.Project.load(ROOT / "vessels" / "minipoc" / "project")
    mesh = hs.mesh(project.vessel, project.plan, import_report=project.import_report)
    assert mesh.report.passed
    found = {(j.part, j.end, j.other) for j in mesh.junctions}
    assert found == {("front_strut_port", 1, "front_foil"), ("front_strut_stbd", 1, "front_foil"),
                     ("rudder_port", 1, "elevator_port"), ("rudder_stbd", 1, "elevator_stbd")}
    assert mesh.junction_notes == ()
    for record in mesh.junctions:
        # The foot nodes over the other part are on its node line; those behind its trailing
        # edge have the move of the nearest one.
        foot = np.asarray(mesh.lattices[record.part].nodes[-1])
        line = np.asarray(mesh.lattices[record.other].nodes[record.line])
        over = foot[point_triangle_distances(foot, grid_triangles(
            np.asarray(mesh.lattices[record.other].nodes))[0])[1].min(axis=1) <= 1e-12]
        assert len(over) >= 1, record                        # a rudder foot: 1 node
        to_line = point_segment_distances(over, line[:-1], line[1:]).min(axis=1)
        assert to_line.max() <= 1e-12, record


def test_free_wing_has_no_record():
    vessel, mesh = lone_wing(8)
    assert mesh.junctions == ()
    assert mesh.junction_notes == ()
    assert mesh.snapped_ends == ()
    wing = vessel.parts.wing
    built = lattice(wing, mesh.plan.of(wing))
    for name in ("nodes", "ring_nodes", "collocation", "normals", "eta", "flap"):
        np.testing.assert_array_equal(getattr(mesh.of(wing), name), getattr(built, name))


def test_the_gate_report_tells_the_records_and_the_notes():
    # Ruling R12 (design 19.23: "the mesh report says it"): the table of the gate report ends
    # with one line for each junction record and one for each junction note.
    _, mesh = reference()
    lines = mesh.report.table().splitlines()
    assert lines[-1] == "junction: rudder end 1 on elevator line 8, moved 0.000 mm, lean 0.00 deg"
    assert lines[-2] == (
        "junction: front_strut end 1 on front_foil line 8, moved 4.340 mm, lean 0.00 deg")
    _, beside = tee(0.0, foil_chord_m=0.3, strut_y_m=0.008)
    assert beside.report.table().splitlines()[-1] == (
        "junction: strut end 1: beside the node lines of foil (8.000 mm), no wake rule")
    assert beside.report.document()["junctions"] == list(beside.junction_notes)
    _, wing = lone_wing(8)
    table = wing.report.table()
    assert "junction:" not in table and wing.report.junctions == ()
    assert table == GateReport(wing.report.results).table()


def test_a_strut_that_gets_longer_has_no_lean():
    # The flat T with the strut 2 mm short of the foil (strut_end_z_m=0.448): the foot moves
    # 2 mm along the span of the strut.
    _, mesh = tee(0.002)
    (record,) = mesh.junctions
    assert record.moved_m == pytest.approx(0.002)
    assert record.lean_rad == pytest.approx(0.0, abs=1e-12)


def test_a_strut_beside_the_node_line_leans_by_its_side_move_over_its_last_segment():
    # The strut at y = 1 mm: the weld moves the foot 1 mm to the node line of the foil at y = 0.
    # The strut has one segment of 0.45 m (hard points at its two ends only).
    _, mesh = tee(0.0, strut_y_m=0.001)
    (record,) = mesh.junctions
    assert record.moved_m == pytest.approx(0.001)
    assert record.lean_rad == pytest.approx(math.atan2(0.001, 0.45), rel=1e-6)


def test_the_lean_is_in_the_text_of_the_gate_report():
    _, mesh = reference()
    lines = mesh.report.table().splitlines()
    assert lines[-1] == "junction: rudder end 1 on elevator line 8, moved 0.000 mm, lean 0.00 deg"
    assert lines[-2].startswith(
        "junction: front_strut end 1 on front_foil line 8, moved 4.340 mm, lean ")


def test_junction_is_a_public_name():
    _, mesh = reference()
    assert hs.Junction is type(mesh.junctions[0])


def _strut_on_foil(points):
    """The flat T foil (NACA 0012, y = -0.4, 0 and 0.4 m at z = 0.45 m) with a strut through the
    leading-edge `points` (x, y, z), NACA 0012 of chord 0.1 m; `hs.mesh_unchecked` of the default
    plan (dt 5 ms, 6 m/s, range 4 to 10 m/s)."""
    foil_af = hs.Airfoil.naca4("0012")
    foil = hs.Foil("foil", sections=tuple(hs.Section((0.0, y_m, 0.45), 0.1, foil_af)
                                          for y_m in (-0.4, 0.0, 0.4)))
    strut = hs.Strut("strut", sections=tuple(hs.Section(point, 0.1, AF) for point in points))
    vessel = hs.Vessel("tee", TeeParts(BODY_PART, foil, strut))
    plan = hs.MeshPlan.for_vessel(vessel, dt_s=0.005, reference_speed_ms=6.0,
                                  speed_range_ms=(4.0, 10.0))
    return hs.mesh_unchecked(vessel, plan)


def test_a_strut_that_ends_at_its_first_section_leans_by_the_same_rule():
    # The strut runs from the foil (z 0.45, y 1 mm) up to z 0: its junction end is end 0.
    mesh = _strut_on_foil([(0.0, 0.001, 0.45), (0.0, 0.0, 0.0)])
    (record,) = mesh.junctions
    assert record.end == 0
    assert record.moved_m == pytest.approx(0.001)
    assert record.lean_rad == pytest.approx(math.atan2(0.001, 0.45), rel=1e-6)


def test_a_strut_with_a_kink_leans_over_the_segment_between_the_kink_and_the_foot():
    # The leading edge line turns by 45 degrees at the middle section (more than KINK_RAD), so
    # that section is a hard point with a node row. The last segment goes 0.2 m back in x and
    # 0.25 m in z from it; the foot at y = 1 mm moves 1 mm in y, at a right angle to the segment.
    mesh = _strut_on_foil([(0.0, 0.0, 0.0), (0.2, 0.0, 0.2), (0.0, 0.001, 0.45)])
    (record,) = mesh.junctions
    assert record.end == 1
    assert record.moved_m == pytest.approx(0.001)
    assert record.lean_rad == pytest.approx(math.atan2(0.001, math.hypot(0.2, 0.25)), rel=1e-6)


def test_a_strut_with_a_kink_at_end_0_leans_over_the_segment_between_the_kink_and_the_foot():
    # The strut of the test before, in the other order: the foot is the first section and the
    # hard point (the kink, with a node row) is on the side of the last rows.
    mesh = _strut_on_foil([(0.0, 0.001, 0.45), (0.2, 0.0, 0.2), (0.0, 0.0, 0.0)])
    (record,) = mesh.junctions
    assert record.end == 0
    assert record.moved_m == pytest.approx(0.001)
    assert record.lean_rad == pytest.approx(math.atan2(0.001, math.hypot(0.2, 0.25)), rel=1e-6)
