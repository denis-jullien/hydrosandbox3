# tests/mesh/test_junction_snap.py
# Design 19.23, rule F, with the rulings R7 to R9 of the plan: the nodes of a junction end move
# along the span direction of their node line onto the lattice of the other part and are welded
# onto its nearest node line; the rows to the nearest hard point move with the end (one strip
# width); the ring nodes of the end row go onto the other lattice; the mesh keeps a record of
# each welded junction.
import math

import numpy as np
import pytest
from built_crafts import typed_project
from helpers import AF, BODY_PART, lone_wing, reference, tee

import hydrosandbox as hs
from hydrosandbox.mesh.gates import GateReport, junction_clearance
from hydrosandbox.mesh.junctions import (
    JUNCTION_FRACTION,
    JoinedEnd,
    Junction,
    Junctions,
    declared_junctions,
    grid_triangles,
    point_segment_distances,
    point_triangle_distances,
    reach_m,
    snap_joined_ends,
)
from hydrosandbox.mesh.lattice import hard_points, lattice, rings_and_collocation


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
    built = lattice(vessel.part("strut", hs.Strut), mesh.part_meshes["strut"],
                    joined_ends=(False, True))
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


def test_end_beside_a_section_of_a_wide_foil_is_welded_at_its_own_place():
    # Ruling T13 (design 6.3): a foil chord of 0.3 m, the foot 8 mm beside the foil section at
    # y 0. Before, that section was a junction station (8 mm < 0.05 x 0.3 m, the chord of the
    # foil) and the foot got the note "beside the node lines of foil (8.000 mm)". Now the limit is
    # 0.05 x the end chord (0.1 m: 5 mm), so the section is not the place: the place is the own
    # line of the foot (y 8 mm), a hard point of the foil, and the foot is welded there.
    _, mesh = tee(0.0, foil_chord_m=0.3, strut_y_m=0.008)
    (record,) = mesh.junctions
    line = _line_at(mesh.lattices["foil"], 0.008)
    assert (record.part, record.end, record.other, record.line) == ("strut", 1, "foil", line)
    assert record.moved_m <= 1e-12
    assert mesh.junction_notes == ()
    assert np.abs(_foot(mesh)[:, 1] - 0.008).max() <= 1e-12


@pytest.mark.parametrize("foil_strips", [16, 32, 64, 128])
def test_end_off_a_section_is_welded_at_its_place_at_each_strip_count(foil_strips):
    # Ruling R15: the weld takes a node line of the other part only when it is a hard point of
    # its strip layout or is at the foot within round-off. The strut is at y 20 mm and the foil
    # has no section there (its section at y 0 is 20 mm > 5 mm away). Ruling T13 (design 6.3):
    # before, no node line of the foil was at a hard point, the foot got the note "no node line
    # of foil at a hard point or at the foot" and the gate junction_clearance failed. Now the
    # place of the declared foot is its own line (y 20 mm), a hard point of the foil: the foot is
    # welded there at each strip count (at 52f8c26 the weld moved with the strip count) and the
    # gates pass.
    _, mesh = tee(0.0, foil_chord_m=0.14, strut_x_m=-0.01, strut_y_m=0.02,
                  foil_strips=foil_strips, strut_strips=foil_strips // 2)
    (record,) = mesh.junctions
    assert record.line == _line_at(mesh.lattices["foil"], 0.02)
    assert record.moved_m <= 1e-12
    assert mesh.junction_notes == ()
    assert np.abs(_foot(mesh)[:, 1] - 0.02).max() <= 1e-12
    assert mesh.report.passed, mesh.report.table()
    assert mesh.snapped_ends == (("strut", 1, "foil"),)


def test_end_on_a_foil_with_no_section_there_is_welded_at_its_place():
    # Ruling T13 (design 6.3): the foil has its two end sections only. Before, its node line at
    # y 0 was not a hard point and the foot got the weld by the round-off part of ruling R15.
    # Declared, the place of the foot is the station line of the foil at y 0 (eta 0.5): a hard
    # point of the foil, with a node line there.
    _, mesh = tee(0.0, middle_section=False, foil_strips=16, strut_strips=8)
    assert 0.5 in mesh.lattices["foil"].eta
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


def _hinged_tee():
    """The flat T with the strut on a joint `rake` and the foil on the body; the foot is
    declared on the foil, 2 mm above it. `hs.mesh_unchecked` of the default plan."""
    hinge = hs.Joint("rake", (0.0, 0.0, 0.0), (0.0, 1.0, 0.0), limits_rad=(-0.2, 0.2))
    foil = hs.Foil("foil", sections=tuple(hs.Section((0.0, y_m, 0.45), 0.1, AF)
                                          for y_m in (-0.4, 0.0, 0.4)))
    strut = hs.Strut("strut", sections=(hs.Section((0.0, 0.0, 0.0), 0.1, AF),
                                        hs.Section((0.0, 0.0, 0.448), 0.1, AF)), on=hinge,
                     ends_on={"last": foil})
    vessel = hs.Craft("hinged_tee", [foil, strut], body=BODY_PART,
                      actuators=[hs.FirstOrder("rake", hinge, 0.05)])
    plan = hs.Solve(dt_s=0.005, reference_speed_ms=6.0, speed_range_ms=(4.0, 10.0))
    return hs.mesh_unchecked(vessel, plan)


def test_parts_on_two_frames_are_snapped_and_get_a_note():
    mesh = _hinged_tee()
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
    project = typed_project("minipoc")
    mesh = hs.mesh(project.craft, project.solve)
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
    wing = vessel.part("wing", hs.Foil)
    built = lattice(wing, mesh.part_meshes[wing.name])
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
    hinged = _hinged_tee()
    assert hinged.report.table().splitlines()[-1] == (
        "junction: strut end 1: foil is on another frame, no wake rule")
    assert hinged.report.document()["junctions"] == list(hinged.junction_notes)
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


def _strut_on_foil(points, end):
    """The flat T foil (NACA 0012, y = -0.4, 0 and 0.4 m at z = 0.45 m) with a strut through the
    leading-edge `points` (x, y, z), NACA 0012 of chord 0.1 m, its end `end` ("first" or "last")
    declared on the foil; `hs.mesh_unchecked` of the default plan (dt 5 ms, 6 m/s, range 4 to 10
    m/s)."""
    foil_af = hs.Airfoil.naca4("0012")
    foil = hs.Foil("foil", sections=tuple(hs.Section((0.0, y_m, 0.45), 0.1, foil_af)
                                          for y_m in (-0.4, 0.0, 0.4)))
    strut = hs.Strut("strut", sections=tuple(hs.Section(point, 0.1, AF) for point in points),
                     ends_on={end: foil})
    vessel = hs.Craft("tee", [foil, strut], body=BODY_PART)
    plan = hs.Solve(dt_s=0.005, reference_speed_ms=6.0, speed_range_ms=(4.0, 10.0))
    return hs.mesh_unchecked(vessel, plan)


def test_a_strut_that_ends_at_its_first_section_leans_by_the_same_rule():
    # The strut runs from the foil (z 0.45, y 1 mm) up to z 0: its junction end is end 0.
    mesh = _strut_on_foil([(0.0, 0.001, 0.45), (0.0, 0.0, 0.0)], "first")
    (record,) = mesh.junctions
    assert record.end == 0
    assert record.moved_m == pytest.approx(0.001)
    assert record.lean_rad == pytest.approx(math.atan2(0.001, 0.45), rel=1e-6)


def test_a_strut_with_a_kink_leans_over_the_segment_between_the_kink_and_the_foot():
    # The leading edge line turns by 45 degrees at the middle section (more than KINK_RAD), so
    # that section is a hard point with a node row. The last segment goes 0.2 m back in x and
    # 0.25 m in z from it; the foot at y = 1 mm moves 1 mm in y, at a right angle to the segment.
    mesh = _strut_on_foil([(0.0, 0.0, 0.0), (0.2, 0.0, 0.2), (0.0, 0.001, 0.45)], "last")
    (record,) = mesh.junctions
    assert record.end == 1
    assert record.moved_m == pytest.approx(0.001)
    assert record.lean_rad == pytest.approx(math.atan2(0.001, math.hypot(0.2, 0.25)), rel=1e-6)


def test_a_strut_with_a_kink_at_end_0_leans_over_the_segment_between_the_kink_and_the_foot():
    # The strut of the test before, in the other order: the foot is the first section and the
    # hard point (the kink, with a node row) is on the side of the last rows.
    mesh = _strut_on_foil([(0.0, 0.001, 0.45), (0.2, 0.0, 0.2), (0.0, 0.0, 0.0)], "first")
    (record,) = mesh.junctions
    assert record.end == 0
    assert record.moved_m == pytest.approx(0.001)
    assert record.lean_rad == pytest.approx(math.atan2(0.001, math.hypot(0.2, 0.25)), rel=1e-6)


# Review M3 of Task 6: the three branches of the snap that the old tests reached. The place
# rule of design 6.3 puts a hard point of the foil under a declared foot, so on the old
# geometries the snap welds at that place. To reach each branch on its old geometry with its old
# expected values, the snap gets the joined end and the places of the search before design 6.3.


def _snap_with_search_places(vessel, mesh, place):
    """`snap_joined_ends` of the T `vessel` (the part meshes of `mesh`) with the strut foot
    joined on the foil and the junction place `place` on the foil (None: no place, as the search
    before design 6.3 gave; the end `eta` 1.0 is not an inner place)."""
    junctions = Junctions((JoinedEnd("strut", 1, "foil", 1.0 if place is None else place, True),),
                          ())
    parts = vessel.lifting_parts()
    built = {part.name: lattice(part, mesh.part_meshes[part.name],
                                junctions=junctions.places(part.name),
                                joined_ends=junctions.joined(part.name)) for part in parts}
    return snap_joined_ends(parts, built, junctions)


def test_end_beside_the_node_line_at_a_place_gets_a_note():
    # The old geometry of the note "beside": foil chord 0.3 m, foot 8 mm beside the section at
    # y 0, which the search made a junction station (8 mm < 0.05 x 0.3 m). The node line at y 0
    # is a hard point; 8 mm > 0.05 x 0.1 m (the end chord), so no weld.
    vessel, mesh = tee(0.0, foil_chord_m=0.3, strut_y_m=0.008)
    snapped, records, notes, ends = _snap_with_search_places(vessel, mesh, 0.5)
    assert records == ()
    assert notes == ("strut end 1: beside the node lines of foil (8.000 mm), no wake rule",)
    assert np.abs(np.asarray(snapped["strut"].nodes[-1])[:, 1] - 0.008).max() <= 1e-12  # no weld
    assert ends == (("strut", 1, "foil"),)


@pytest.mark.parametrize("foil_strips", [16, 32, 64, 128])
def test_end_with_no_node_line_at_a_hard_point_gets_a_note_at_each_strip_count(foil_strips):
    # The old geometry of ruling R15: the strut at y 20 mm, the foil with no junction place, so
    # no node line of the foil is at a hard point (its tips have a free tip width).
    vessel, mesh = tee(0.0, foil_chord_m=0.14, strut_x_m=-0.01, strut_y_m=0.02,
                       foil_strips=foil_strips, strut_strips=foil_strips // 2)
    snapped, records, notes, ends = _snap_with_search_places(vessel, mesh, None)
    assert records == ()
    assert notes == (
        "strut end 1: no node line of foil at a hard point or at the foot, no wake rule",)
    assert np.abs(np.asarray(snapped["strut"].nodes[-1])[:, 1] - 0.02).max() <= 1e-12  # no weld
    assert ends == (("strut", 1, "foil"),)
    # The gate junction_clearance of the foil fails (no ring edge of the foil under the foot).
    foil_gate = junction_clearance(snapped["foil"], [snapped["strut"]])
    assert foil_gate is not None and not foil_gate.passed


def test_end_on_a_node_line_that_is_not_a_hard_point_is_welded_by_round_off():
    # The old geometry of the round-off part of ruling R15: the foil has its two end sections
    # only and no junction place, so its node line at y 0 is not a hard point; the foot is on it
    # within round-off (`_AT_THE_FOOT_M`) and gets the record.
    vessel, mesh = tee(0.0, middle_section=False, foil_strips=16, strut_strips=8)
    foil = vessel.part("foil", hs.Foil)
    assert hard_points(foil, (), ()) == (0.0, 1.0)
    snapped, records, notes, _ = _snap_with_search_places(vessel, mesh, None)
    (record,) = records
    assert (record.part, record.end, record.other) == ("strut", 1, "foil")
    assert record.line == _line_at(snapped["foil"], 0.0)
    assert record.moved_m <= 1e-12
    assert notes == ()


def test_a_declared_place_that_the_short_end_rule_leaves_out_gets_the_note():
    # The note "no node line ... at a hard point" with a declared place (no hand-made place):
    # the foot is at y 0.3865 m, 13.5 mm inside the tip of the foil (16 strips). Its place,
    # eta 0.983125, is nearer the free tip than the short end rule allows, so the foil lattice
    # leaves it out; the foot is over the lattice of the foil, and no node line is at a hard
    # point.
    vessel, mesh = tee(0.002, strut_y_m=0.3865, foil_strips=16)
    assert declared_junctions(vessel.lifting_parts()).places("foil") == pytest.approx(
        ((0.4 + 0.3865) / 0.8,), abs=1e-9)
    assert not np.any(np.abs(mesh.lattices["foil"].eta - (0.4 + 0.3865) / 0.8) <= 1e-9)
    assert mesh.junctions == ()
    assert mesh.junction_notes == (
        "strut end 1: no node line of foil at a hard point or at the foot, no wake rule",)
    assert mesh.snapped_ends == (("strut", 1, "foil"),)


# Rule 3 of the POC craft design (6.3): the snap reads the stated length of a declared end
# (`end_gap_m`) for the node move and the ring move; the weld keeps the limit of today.


def _continued(end_gap_m):
    """The made case of `tests/mesh/test_junctions.py`: a flat wing (chord 0.5 m, y -1 to 1 m,
    z 0) and a vertical strut (chord 0.4 m) whose last section is 0.15 m above it at y 0.3 m."""
    wing = hs.Foil("wing", sections=tuple(hs.Section((0.0, y_m, 0.0), 0.5, AF)
                                          for y_m in (-1.0, 1.0)))
    strut = hs.Strut("strut", sections=(hs.Section((0.0, 0.3, -0.65), 0.4, AF),
                                        hs.Section((0.0, 0.3, -0.15), 0.4, AF)),
                     ends_on={"last": wing}, end_gap_m=end_gap_m)
    craft = hs.Craft("continued", [wing, strut], body=BODY_PART)
    return craft, hs.mesh_unchecked(
        craft, hs.Solve(dt_s=0.005, reference_speed_ms=6.0, speed_range_ms=(4.0, 10.0)))


def test_a_stated_gap_gives_a_record_with_the_continuation():
    craft, made = _continued({"last": 0.16})
    (record,) = made.junctions
    assert record.part == "strut" and record.moved_m == pytest.approx(0.15, abs=1e-9)
    assert (record.end, record.other) == (1, "wing")
    assert record.lean_rad == pytest.approx(0.0, abs=1e-12) and made.junction_notes == ()
    assert made.snapped_ends == (("strut", 1, "wing"),)
    wing = made.of(craft.part("wing"))
    assert wing.eta[record.line] == pytest.approx(0.65, abs=1e-9)
    foot = np.asarray(made.lattices["strut"].nodes[-1])
    assert np.abs(foot[:, 2]).max() <= 1e-12                     # on the wing at z 0
    assert _on_lattice(made.lattices["strut"].ring_nodes[-1, :-1], wing) <= 1e-12
    assert any("strut end 1 on wing" in line and "moved 150.000 mm" in line
               for line in made.report.junctions)


def test_reach_is_the_stated_length_else_the_fraction_of_the_end_chord():
    assert reach_m(0.16, 0.4) == 0.16
    assert reach_m(None, 0.4) == JUNCTION_FRACTION * 0.4
    assert reach_m(None, 0.5) == JUNCTION_FRACTION * 0.5


def test_a_stated_gap_does_not_weld_an_end_onto_a_far_hard_point():
    # Fix round 1 of Task 4 (spec 6.3: a longer stated length cannot move a junction onto a far
    # break). The foil of the flat T (chord 0.1 m, y -0.4 to 0.4 m) has a flap to y 0.3435 m (a
    # hard point), 44 mm from the foot of the strut at y 0.3875 m: inside the stated 0.05 m,
    # outside 0.05 x 0.1 m = 5 mm. The place of the foot (eta 0.984375, 12.5 mm inside the tip)
    # is nearer the free tip than the short end rule allows, so the foil lattice leaves it out;
    # its outermost node line is at y 0.38773 m, so the foot is over the lattice (by 0.23 mm). The
    # weld keeps the limit of today: a note "beside the node lines", no record, no move sideways.
    # The node move reads the stated length: the foot is 30 mm above the foil.
    flap = hs.Flap("flap", 0.75, limits_rad=(-0.2, 0.2), eta=(0.5, (0.4 + 0.3435) / 0.8))
    foil = hs.Foil("foil", sections=tuple(hs.Section((0.0, y_m, 0.45), 0.1, AF)
                                          for y_m in (-0.4, 0.0, 0.4)), flaps=(flap,))
    strut = hs.Strut("strut", sections=(hs.Section((0.0, 0.3875, 0.0), 0.1, AF),
                                        hs.Section((0.0, 0.3875, 0.42), 0.1, AF)),
                     ends_on={"last": foil}, end_gap_m={"last": 0.05})
    craft = hs.Craft("far_weld", [foil, strut], body=BODY_PART)
    solve = hs.Solve(dt_s=0.005, reference_speed_ms=6.0, speed_range_ms=(4.0, 10.0),
                     free_surface="none")
    solve = solve.with_part("foil", chordwise=4, least_strips=16).with_part("strut", chordwise=4)
    place = (0.4 + 0.3875) / 0.8
    assert declared_junctions(craft.lifting_parts()).places("foil") == pytest.approx(
        (place,), abs=1e-9)
    mesh = hs.mesh_unchecked(craft, solve)
    eta = np.asarray(mesh.lattices["foil"].eta)
    assert not np.any(np.abs(eta - place) <= 1e-6)                    # no node line at the place
    assert np.any(np.abs(eta - (0.4 + 0.3435) / 0.8) <= 1e-12)        # the far hard point
    assert mesh.junctions == ()
    assert mesh.junction_notes == (
        "strut end 1: beside the node lines of foil (44.000 mm), no wake rule",)
    foot = _foot(mesh)
    assert np.abs(foot[:, 1] - 0.3875).max() <= 1e-12                 # no move sideways
    assert np.abs(foot[:, 2] - 0.45).max() <= 1e-12                   # the node move: 30 mm
    assert mesh.snapped_ends == (("strut", 1, "foil"),)


def test_a_stated_gap_cuts_back_an_end_that_passes_through_the_other_part():
    # Fix round 1 of Task 4: the nearest crossing in both senses. The strut foot is 0.1 m below
    # the wing (through it); with a stated length of 0.12 m it is cut back to the wing.
    wing = hs.Foil("wing", sections=tuple(hs.Section((0.0, y_m, 0.0), 0.5, AF)
                                          for y_m in (-1.0, 1.0)))
    strut = hs.Strut("strut", sections=(hs.Section((0.0, 0.3, -0.4), 0.4, AF),
                                        hs.Section((0.0, 0.3, 0.1), 0.4, AF)),
                     ends_on={"last": wing}, end_gap_m={"last": 0.12})
    craft = hs.Craft("through", [wing, strut], body=BODY_PART)
    made = hs.mesh_unchecked(
        craft, hs.Solve(dt_s=0.005, reference_speed_ms=6.0, speed_range_ms=(4.0, 10.0)))
    (record,) = made.junctions
    assert (record.part, record.end, record.other) == ("strut", 1, "wing")
    assert record.moved_m == pytest.approx(0.1, abs=1e-9)
    assert made.of(craft.part("wing")).eta[record.line] == pytest.approx(0.65, abs=1e-9)
    assert np.abs(np.asarray(made.lattices["strut"].nodes[-1])[:, 2]).max() <= 1e-12
    assert made.junction_notes == ()


def test_the_ring_move_of_a_stated_gap_reaches_the_stated_length():
    # The ring move (`snap_joined_ends`, 5) with the reach of the end. The wing is flat with a
    # twist of 30 degrees (its chord plane slants along x: the trailing edge at x -0.433 m is
    # 0.25 m lower than the leading edge). The strut (chord 0.4 m, chordwise 2) is vertical, its
    # foot 0.15 m above the leading edge of the wing at y 0.3 m and x -0.1 to -0.5 m. The two
    # front foot nodes move onto the wing; the aft node (aft of the trailing edge) gets the move
    # of the node before it, so it is above the plane of the wing. Then the second ring node of
    # the foot (x -0.35 m, over the wing) is 28.9 mm from the wing along its line (25 mm from its
    # plane): more than 0.05 x the end chord (20 mm; the snap measures the chord on the end row
    # as built, 0.4 m), and less than the stated 0.35 m.
    wing = hs.Foil("wing", sections=tuple(hs.Section((0.0, y_m, 0.0), 0.5, AF, math.radians(30.0))
                                          for y_m in (-1.0, 1.0)))
    strut = hs.Strut("strut", sections=(hs.Section((-0.1, 0.3, -0.65), 0.4, AF),
                                        hs.Section((-0.1, 0.3, -0.15), 0.4, AF)),
                     ends_on={"last": wing}, end_gap_m={"last": 0.35})
    solve = hs.Solve(dt_s=0.005, reference_speed_ms=6.0, speed_range_ms=(4.0, 10.0),
                     free_surface="none").with_part("strut", chordwise=2)
    made = hs.mesh_unchecked(hs.Craft("ring_move", [wing, strut], body=BODY_PART), solve)
    (record,) = made.junctions
    assert (record.part, record.end, record.other) == ("strut", 1, "wing")
    nodes = np.asarray(made.lattices["strut"].nodes)
    rings = np.asarray(made.lattices["strut"].ring_nodes)[-1]
    over = rings[:-1, 0] > -0.5 * math.cos(math.radians(30.0))   # forward of the trailing edge
    assert over.tolist() == [True, True]
    # The ring nodes as `rings_and_collocation` makes them from the moved nodes: the ring move of
    # the second one is more than 0.05 x the end chord.
    before = rings_and_collocation(nodes)[0][-1]
    limit_m = JUNCTION_FRACTION * 0.4                    # the end row as built: the foot section
    assert float(np.linalg.norm(rings[1] - before[1])) > limit_m
    assert _on_lattice(before[1:2], made.lattices["wing"]) > 0.02
    # After the ring move each ring node over the wing is on the node grid of the wing (a flat
    # grid). 1e-12 m: round-off of the crossing of a line with a plane, on coordinates of 1 m or
    # less, as the other snap tests.
    assert _on_lattice(rings[:-1][over], made.lattices["wing"]) <= 1e-12


# Denis 2026-12-22 (POC craft design 6.3): an end with a stated length that gets no junction is
# refused. An end with no stated length and an end that the record of another part joins keep
# their notes.


def _stated_tee_parts():
    """The geometry of `test_end_over_the_free_tip_width_of_the_foil_gets_a_note` (the flat T,
    the foot 2 mm above the foil and 8 mm inside its tip at y 0.392 m), with the stated length
    0.01 m on the foot: `(foil, strut)`."""
    foil = hs.Foil("foil", sections=tuple(hs.Section((0.0, y_m, 0.45), 0.1, AF)
                                          for y_m in (-0.4, 0.0, 0.4)))
    strut = hs.Strut("strut", sections=(hs.Section((0.0, 0.392, 0.0), 0.1, AF),
                                        hs.Section((0.0, 0.392, 0.448), 0.1, AF)),
                     ends_on={"last": foil}, end_gap_m={"last": 0.01})
    return foil, strut


def _stated_solve():
    """The solve of `tee`: 4 chordwise rings on the foil and the strut."""
    solve = hs.Solve(dt_s=0.005, reference_speed_ms=6.0, speed_range_ms=(4.0, 10.0),
                     free_surface="none")
    return solve.with_part("foil", chordwise=4).with_part("strut", chordwise=4)


def test_a_stated_end_with_no_node_over_the_other_part_is_refused():
    foil, strut = _stated_tee_parts()
    craft = hs.Craft("stated_tee", [foil, strut], body=BODY_PART)
    assert declared_junctions(craft.lifting_parts()).other("strut", 1) == "foil"   # accepted
    nodes = 5                  # chordwise 4 on the strut (`_stated_solve`): 4 rings, 5 nodes
    with pytest.raises(hs.InvalidDefinition, match="end_gap_m") as caught:
        hs.mesh_unchecked(craft, _stated_solve())
    data = caught.value.data
    assert (data["field"], data["end"], data["part"], data["other"]) == (
        "end_gap_m", "last", "strut", "foil")
    assert (data["over"], data["nodes"], data["end_gap_m"]) == (0, nodes, 0.01)
    text = str(caught.value)
    assert text.startswith(
        f"strut 'strut': ends_on['last']: 0 of the {nodes} nodes of the last end row")
    assert ("; end_gap_m['last'] = 0.01 m is stated, and at this length and at each other "
            "length the mesh gives no junction record and no wake rule for this end, declared "
            "at ") in text
    assert "give end_gap_m" not in text


def test_a_stated_end_that_a_record_of_another_part_joins_keeps_its_note():
    # The foot of the refused case above, and a third part whose first end is declared on the
    # foot: its record is welded onto the last row of the strut. So the strut foot is joined and
    # keeps its note, with no error. The third part goes up to port from the foot, so the tip of
    # the foil (y 0.4 m) is 8 mm from it: not a free tip near it.
    foil, strut = _stated_tee_parts()
    third = hs.Foil("third", sections=(hs.Section((0.0, 0.392, 0.448), 0.1, AF),
                                       hs.Section((0.0, 0.0, 0.2), 0.1, AF)),
                    ends_on={"first": strut})
    mesh = hs.mesh_unchecked(hs.Craft("stated_l", [foil, strut, third], body=BODY_PART),
                             _stated_solve())
    line = mesh.lattices["strut"].nodes.shape[0] - 1
    assert [(r.part, r.end, r.other, r.line) for r in mesh.junctions] == [
        ("third", 0, "strut", line)]
    note = ("strut end 1: third end 0 is joined on this end (its record has the wake rule); "
            "no lattice of another part under this end")
    assert mesh.junction_notes == (note,)
