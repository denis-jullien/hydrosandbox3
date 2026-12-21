# tests/mesh/test_gates.py
import dataclasses
import re
from pathlib import Path
from typing import Any

import numpy as np
import pytest
from helpers import BODY_PART

import hydrosandbox as hs
from hydrosandbox.definition.shape import BEND_LIMIT_RAD
from hydrosandbox.errors import GateFailed, UnknownKeys
from hydrosandbox.mesh import gates, junctions
from hydrosandbox.mesh.loft import loft

PLAN: dict[str, Any] = {"dt_s": 0.005, "reference_speed_ms": 6.0, "speed_range_ms": (4.0, 10.0)}

def test_reference_boat_passes_all_gates():
    v = hs.reference_boat()
    m = hs.mesh(v, hs.Solve(**PLAN))
    assert m.report.passed and set(m.lattices) == {"front_foil", "front_strut", "elevator", "rudder"}
    assert m.of(v.part("front_foil", hs.Foil)).x_over_c.size == 5
    assert "step_ratio" in m.report.table()

def test_a_part_with_almost_no_thickness_fails_its_gate():
    x = 0.5 * (1.0 + np.cos(np.linspace(0.0, np.pi, 41)))          # 1 to 0
    y = 2.0e-6 * x * (1.0 - x)                                      # a film: 5e-7 of the chord thick
    loop = np.concatenate([np.stack([x, y], 1), np.stack([x[::-1][1:], -y[::-1][1:]], 1)])
    film = hs.Airfoil.from_points("film", loop)                     # a valid section, but far too thin
    sec = (hs.Section((0.0, -0.4, 0.45), 0.10, film), hs.Section((0.0, 0.4, 0.45), 0.10, film))
    v = hs.Craft("thin", [hs.Foil("foil", sections=sec)], body=BODY_PART)
    with pytest.raises(GateFailed, match="loft_min_thickness.*foil") as caught:
        hs.mesh(v, hs.Solve(**PLAN))
    assert caught.value.data["passed"] is False

def test_a_sliver_strip_fails_its_gate():
    af = hs.Airfoil.naca4("0012")
    sec = (hs.Section((0.0, -0.4, 0.45), 0.10, af), hs.Section((0.0, 0.0, 0.45), 0.10, af),
           hs.Section((0.0, 0.4, 0.45), 0.10, af))
    # Two flap ends 0.8 mm apart: two hard points (design 19.13, item 1), a strip of 0.8 mm.
    flaps = (hs.Flap("flap_a", 0.75, limits_rad=(-0.35, 0.35), eta=(0.0, 0.5)),
             hs.Flap("flap_b", 0.75, limits_rad=(-0.35, 0.35), eta=(0.501, 1.0)))
    v = hs.Craft("sliver", [hs.Foil("foil", sections=sec, flaps=flaps)], body=BODY_PART)
    report = hs.mesh_unchecked(v, hs.Solve(**PLAN)).report
    bad = [g for g in report.failed() if g.name == "ring_min_width"]
    assert bad and bad[0].part == "foil"
    assert bad[0].message.startswith("the hard points (an end, a flap end, a panel end, a kink, a break, a step of the airfoil or a junction) at eta 0.5 and "
                                     "eta 0.501 are too close")

def test_a_declared_foot_with_no_section_under_it_gets_a_ring_edge_and_passes_the_junction_gate():
    # Ruling T13 (design 6.3): the elevator has its two end sections only. Before, the rudder foot
    # got no ring edge under it (no section there): with an odd ring count a control point of the
    # elevator was at y = 0, under the rudder, and the gate junction_clearance failed. Declared,
    # the place of the foot (eta 0.5, y = 0) is a hard point of the elevator: a ring edge there,
    # an even ring count, and the gates pass.
    af = hs.Airfoil.naca4("0012")
    elevator = hs.Foil("elevator", sections=(hs.Section((-0.85, -0.25, 0.45), 0.08, af),
                                             hs.Section((-0.85, 0.25, 0.45), 0.08, af)))
    rudder = hs.Strut("rudder", sections=(hs.Section((-0.85, 0.0, 0.0), 0.08, af),
                                          hs.Section((-0.85, 0.0, 0.45), 0.08, af)),
                      ends_on={"last": elevator})
    v = hs.Craft("tee", [elevator, rudder], body=BODY_PART)
    plan = hs.Solve(**PLAN).with_part(elevator.name, least_strips=1)
    made = hs.mesh_unchecked(v, plan)
    lat = made.of(elevator)
    assert 0.5 in lat.eta and (lat.nodes.shape[0] - 1) % 2 == 0
    assert made.report.passed, made.report.table()

def test_a_time_step_too_long_for_the_chord_fails_the_step_ratio_gate():
    v = hs.reference_boat()
    plan = hs.Solve(dt_s=0.02, reference_speed_ms=6.0, speed_range_ms=(4.0, 10.0))
    report = hs.mesh_unchecked(v, plan).report
    failed = {(g.name, g.part) for g in report.failed()}
    assert ("step_ratio", "elevator") in failed and not report.passed
    with pytest.raises(GateFailed, match="step_ratio"):
        hs.mesh(v, plan)


# Tests added after the brief: the behaviours that the brief mandates and its tests do not cover.

V = hs.reference_boat()
M = hs.mesh(V, hs.Solve(**PLAN))
AF = hs.Airfoil.naca4("0012")


def lone_foil(foil, plan=PLAN):
    v = hs.Craft("one", [foil], body=BODY_PART)
    return v, hs.Solve(**plan)


def test_each_of_the_8_gates_passes_on_each_lifting_part_of_the_reference_boat():
    rows = {(g.name, g.part): g for g in M.report.results}
    for part in ("front_foil", "front_strut", "elevator", "rudder"):
        for name in gates.GATES:
            assert rows[(name, part)].passed, rows[(name, part)]
    assert len(M.report.results) == 32 and M.report.failed() == ()
    # the rows of a part come in the order of GATES (the report order)
    assert [r.name for r in M.report.results if r.part == "front_foil"] == list(gates.GATES)


def test_chordwise_min_fails_on_a_part_with_one_chordwise_ring():
    foil = hs.Foil("foil", sections=(hs.Section((0.0, -0.4, 0.45), 0.10, AF), hs.Section((0.0, 0.4, 0.45), 0.10, AF)))
    v, plan = lone_foil(foil)
    report = hs.mesh_unchecked(v, plan.with_part(foil.name, chordwise=1)).report
    failed = {(g.name, g.part, g.value) for g in report.failed()}
    assert ("chordwise_min", "foil", 1.0) in failed          # step_ratio fails too: U dt / 0.1 m = 0.2 at 4 m/s
    assert not [g for g in report.results if g.name == "junction_clearance"]   # no other part: no junction result


def test_ring_aspect_fails_when_the_lattice_is_wider_than_the_plan_allows():
    foil = hs.Foil("foil", sections=(hs.Section((0.0, -0.4, 0.45), 0.10, AF), hs.Section((0.0, 0.4, 0.45), 0.10, AF)))
    v, plan = lone_foil(foil)
    wide = hs.mesh_unchecked(v, plan.with_part(foil.name, max_ring_aspect=8.0, least_strips=1)).of(foil)
    result = gates.ring_aspect(foil, wide, plan.part(v, foil.name))  # the plan of the gate allows 4
    assert (result.name, result.part, result.passed) == ("ring_aspect", "foil", False)
    assert 4.04 < result.value <= 8.0 * 1.01


def test_normals_fail_when_one_is_flipped_or_not_unit():
    lat = M.of(V.part("front_foil", hs.Foil))
    assert gates.normals(V.part("front_foil", hs.Foil), lat).passed
    flipped = lat.normals.copy()
    flipped[2, 1] *= -1.0
    result = gates.normals(V.part("front_foil", hs.Foil), dataclasses.replace(lat, normals=flipped))
    assert result.name == "normals" and result.part == "front_foil" and not result.passed and result.value < 0.0
    longer = lat.normals.copy()
    longer[0, 0] *= 1.0 + 1e-6
    assert not gates.normals(V.part("front_foil", hs.Foil), dataclasses.replace(lat, normals=longer)).passed


def test_loft_volume_positive_fails_on_a_loft_with_reversed_faces():
    good = M.loft_of(V.part("rudder", hs.Strut))
    assert gates.loft_volume_positive(good).passed
    back = dataclasses.replace(good, quads=good.quads[:, ::-1])
    result = gates.loft_volume_positive(back)
    assert (result.name, result.part, result.passed) == ("loft_volume_positive", "rudder", False)
    assert result.value < 0.0


def test_step_ratio_reports_the_end_that_is_outside():
    v = hs.reference_boat()
    plan = hs.Solve(dt_s=0.005, reference_speed_ms=6.0, speed_range_ms=(1.0, 10.0))
    result = gates.step_ratio(hs.mesh_unchecked(v, plan).of(v.part("elevator", hs.Foil)), plan)
    assert not result.passed and np.isclose(result.value, 0.005 / (0.08 / 3), rtol=1e-6)
    assert "outside 0.5 to 2 at 1 m/s" in result.message
    chord = gates.mean_trailing_ring_chord_m(M.of(V.part("front_foil", hs.Foil)))
    assert 0.25 * 0.10 < chord < 0.25 * 0.14                          # the flap ring: 0.25 of the chord, 0.10 to 0.14 m


def test_gate_failed_names_each_failed_gate_and_part_and_carries_the_report():
    v = hs.reference_boat()
    plan = hs.Solve(dt_s=0.02, reference_speed_ms=6.0, speed_range_ms=(4.0, 10.0))
    with pytest.raises(GateFailed) as caught:
        hs.mesh(v, plan)
    report = hs.mesh_unchecked(v, plan).report
    assert caught.value.data == report.document()
    for g in report.failed():
        assert f"{g.name} on {g.part}: " in caught.value.message
    assert "test_gates.py" in caught.value.message                     # the plan declaration site


def test_report_table_and_document():
    doc = M.report.document()
    assert doc["passed"] is True and len(doc["results"]) == 32
    assert set(doc["results"][0]) == {"name", "part", "passed", "value", "limit", "message"}
    table = M.report.table().splitlines()
    assert table[0].split() == ["gate", "part", "result", "value", "limit"] and len(table) == 35
    # Ruling R12 (design 19.23): one line for each junction record at the end of the table, and
    # the same texts in the document.
    assert table[-2:] == [
        "junction: front_strut end 1 on front_foil line 8, moved 4.340 mm, lean 0.00 deg",
        "junction: rudder end 1 on elevator line 8, moved 0.000 mm, lean 0.00 deg"]
    assert doc["junctions"] == [line.removeprefix("junction: ") for line in table[-2:]]


def test_mesh_and_mesh_unchecked_build_the_same_mesh():
    plan = hs.Solve(**PLAN)
    a, b = hs.mesh(V, plan), hs.mesh_unchecked(V, plan)
    for name in a.lattices:
        assert np.array_equal(a.lattices[name].nodes, b.lattices[name].nodes)
        assert np.array_equal(a.lofts[name].points, b.lofts[name].points)
    assert a.report == b.report


def test_lofts_share_the_lattice_stations_and_mappings_are_read_only():
    for part in V.lifting_parts():
        lat, L = M.of(part), M.loft_of(part)
        # A free tip width: a loop at the tip. A strut foot is a junction end (design 19.17).
        first, last = int(lat.eta[0] > 0.0), int(lat.eta[-1] < 1.0)
        assert (first, last) == ((1, 1) if isinstance(part, hs.Foil) else (1, 0)), part.name
        assert L.points.shape[0] == 40 * (lat.eta.size + first + last)
        inner = L.points.reshape(-1, 40, 3)[first:first + lat.eta.size, 0]
        # The loft keeps the definition: the snap of design 19.23 (rule F) moves the lattice only.
        defined = part.shape.mean_surface(lat.eta, lat.x_over_c)[0]
        assert np.allclose(inner, defined[:, -1], atol=1e-9)
    with pytest.raises(TypeError):
        M.lattices["x"] = M.of(V.part("rudder", hs.Strut))  # pyright: ignore[reportIndexIssue]


def test_of_and_loft_of_name_the_nearest_part():
    stranger = hs.Foil("front_foyl", sections=V.part("front_foil", hs.Foil).sections)
    with pytest.raises(UnknownKeys, match="did you mean front_foil") as caught:
        M.of(stranger)
    assert caught.value.data["nearest"] == "front_foil"
    with pytest.raises(UnknownKeys, match="no loft for the part front_foyl"):
        M.loft_of(stranger)


def test_a_pod_gets_a_loft_and_a_volume_gate():
    pod = hs.Pod("pod", nose_m=(0.1, 0.0, 0.45), stations=((0.0, 0.0), (0.05, 0.02), (0.30, 0.02), (0.35, 0.0)))
    foil = hs.Foil("foil", sections=(hs.Section((0.0, -0.4, 0.45), 0.10, AF), hs.Section((0.0, 0.4, 0.45), 0.10, AF)))
    v = hs.Craft("pod", [foil, pod], body=BODY_PART)
    m = hs.mesh(v, hs.Solve(**PLAN))
    assert set(m.lofts) == {"foil", "pod"} and set(m.lattices) == {"foil"}
    assert np.isclose(m.loft_of(pod).volume_m3(), loft(pod).volume_m3())
    assert [g.name for g in m.report.results if g.part == "pod"] == ["loft_volume_positive"]


# Added after the first report: ring aspect on the mean ring chord, step ratio ends with round-off.

def test_ring_aspect_passes_on_a_lattice_made_by_its_own_rule():
    v = hs.reference_boat()
    plan = hs.Solve(dt_s=0.02, reference_speed_ms=6.0, speed_range_ms=(4.0, 10.0))
    report = hs.mesh_unchecked(v, plan).report
    assert {g.name for g in report.failed()} == {"step_ratio"}         # the 0.75 / 0.25 hinge split does not fail
    foil = hs.Foil("foil", sections=(hs.Section((0.0, -0.4, 0.45), 0.10, AF), hs.Section((0.0, 0.4, 0.45), 0.10, AF)),
                   flaps=(hs.Flap("flap", 0.75, limits_rad=(-0.35, 0.35)),))
    v, plan = lone_foil(foil)
    plan = plan.with_part(foil.name, chordwise=3)
    m = hs.mesh_unchecked(v, plan)
    assert m.of(foil).x_over_c.size == 4 and np.isclose(m.of(foil).x_over_c, 0.75).any()
    assert [g.passed for g in m.report.results if g.name == "ring_aspect"] == [True]
    tapered = hs.Foil("foil", sections=(hs.Section((0.0, -0.4, 0.45), 0.30, AF), hs.Section((0.0, 0.4, 0.45), 0.05, AF)))
    v, plan = lone_foil(tapered)
    for p in (plan, plan.with_part(tapered.name, tip_inset=0.0)):
        assert [g.passed for g in hs.mesh_unchecked(v, p).report.results if g.name == "ring_aspect"] == [True]


def test_a_step_ratio_on_a_limit_within_round_off_is_inside():
    v = hs.reference_boat()
    plan = hs.Solve(dt_s=0.02, reference_speed_ms=6.0, speed_range_ms=(4.0, 10.0))
    lat = hs.mesh_unchecked(v, plan).of(v.part("elevator", hs.Foil))
    assert 4.0 * 0.02 / gates.mean_trailing_ring_chord_m(lat) > 2.0           # 2 with round-off above
    result = gates.step_ratio(lat, plan)
    assert not result.passed and np.isclose(result.value, 5.0)
    assert result.message.endswith("outside 0.5 to 2 at 10 m/s")


# Added in fix round 1: messages that name the true cause; the reference boat at finer time steps.

def three_sections(chord=0.10):
    return hs.Foil("foil", sections=tuple(hs.Section((0.0, y, 0.45), chord, AF) for y in (-1.0, 0.0, 1.0)))


@pytest.mark.parametrize("dt_s", [0.002, 0.0025, 0.005])
def test_the_reference_boat_passes_all_gates_at_finer_time_steps(dt_s):
    v = hs.reference_boat()
    report = hs.mesh_unchecked(v, hs.Solve(dt_s=dt_s, reference_speed_ms=6.0, speed_range_ms=(4.0, 10.0))).report
    assert report.passed, report.table()


@pytest.mark.parametrize("tip_inset", [0.25, 0.0])
def test_a_narrow_ring_of_uniform_spacing_names_the_aspect_limit(tip_inset):
    foil = three_sections()
    v, plan = lone_foil(foil)
    report = hs.mesh_unchecked(v, plan.with_part(foil.name, max_ring_aspect=0.05, tip_inset=tip_inset)).report
    bad = [g for g in report.failed() if g.name == "ring_min_width"]
    assert bad and "uniform spacing of its segment" in bad[0].message and "max_ring_aspect" in bad[0].message
    assert ("the strip width comes from the smaller of max_ring_aspect x the mean ring chord and the span "
            "length / least_strips: give a lower least_strips when it sets the width, else a larger "
            "max_ring_aspect") in bad[0].message
    assert "hard point" not in bad[0].message and "cosine" not in bad[0].message


def test_a_hard_point_near_a_free_tip_is_left_out_and_with_no_inset_names_the_two_stations():
    # A flap end 2 mm from the tip. With the free tip width (the default of a foil) the short end
    # segment rule leaves the flap end out (design 19.13, item 4): no narrow strip. With no free
    # tip width there is no short end rule: the strip of 2 mm fails, and the cause is the hard
    # point next to the tip; a larger max_ring_aspect cannot help (the segment has one strip).
    flap = hs.Flap("flap", 0.75, limits_rad=(-0.35, 0.35), eta=(0.0, 0.998))
    foil = hs.Foil("foil", sections=tuple(hs.Section((0.0, y, 0.45), 0.10, AF) for y in (-0.5, 0.5)),
                   flaps=(flap,))
    v, plan = lone_foil(foil)
    assert plan.part(v, foil.name).tip_inset == 0.25
    report = hs.mesh_unchecked(v, plan).report
    assert report.passed, report.table()
    no_inset = hs.mesh_unchecked(v, plan.with_part(foil.name, tip_inset=0.0)).report.failed()
    bad = [g for g in no_inset if g.name == "ring_min_width"]
    assert bad and bad[0].message.startswith(
        "the hard points (an end, a flap end, a panel end, a kink, a break, a step of the airfoil or a junction) at eta 0.998 and eta 1 are too close")
    assert "move or merge them in the definition" in bad[0].message
    assert "max_ring_aspect" not in bad[0].message and "uniform spacing" not in bad[0].message


def test_the_junction_message_names_the_parts_the_distance_the_limit_and_the_two_causes():
    # Span 0.5 m: an odd strip count (5, least_strips 1), so a collocation point is under the
    # rudder foot. The foot is not declared (a free tip and a JunctionWarning) and the rudder has
    # no free tip width (tip_inset 0): its ring edges end on the elevator. Design 6.3: the words
    # of the first cause say that the junction is not declared (before: "give elevator and rudder
    # each a section there").
    elevator = hs.Foil("elevator", sections=(hs.Section((-0.85, -0.25, 0.45), 0.08, AF), hs.Section((-0.85, 0.25, 0.45), 0.08, AF)))
    rudder = hs.Strut("rudder", sections=(hs.Section((-0.85, 0.0, 0.0), 0.08, AF), hs.Section((-0.85, 0.0, 0.45), 0.08, AF)))

    v = hs.Craft("tee", [elevator, rudder], body=BODY_PART)
    plan = hs.Solve(**PLAN).with_part(elevator.name, least_strips=1).with_part(rudder.name, tip_inset=0.0)
    with pytest.warns(hs.JunctionWarning, match="strut 'rudder': the last end is 0 m"):
        report = hs.mesh_unchecked(v, plan).report
    bad = [g for g in report.failed() if (g.name, g.part) == ("junction_clearance", "elevator")]
    assert bad and "from a ring edge of rudder, limit 0.00133 m" in bad[0].message
    assert ("the collocation point of elevator is on or next to a ring edge of rudder: either elevator and "
            "rudder meet with no declared junction (a ring edge is made on a part at a junction only at the "
            "place of an end of the other part that is declared on it: give the end that stands on the other "
            "part ends_on), or one part passes through the mean surface of the other (a cross junction has no "
            "ring edge: make each side its own part, with its end declared on the other part)") in bad[0].message
    good = [g for g in M.report.results if g.name == "junction_clearance"]
    assert all("either" not in g.message for g in good)


# Added in the fix wave: defects that passed the gates (review issues 3 and 6), memory (issue 4).

CAMBERED = hs.Airfoil.naca4("4412")


def flat_foil(name="f", airfoil=AF, y=(-0.4, 0.0, 0.4), chord=0.12):
    return hs.Foil(name, sections=tuple(hs.Section((0.0, y_m, 0.45), chord, airfoil) for y_m in y))


def test_two_lattices_on_top_of_each_other_fail_the_junction_gate():
    f, g = flat_foil("f", CAMBERED), flat_foil("g", CAMBERED)
    v = hs.Craft("copy", [f, g], body=BODY_PART)
    with pytest.warns(hs.JunctionWarning):                       # each end touches the other part
        report = hs.mesh_unchecked(v, hs.Solve(**PLAN)).report
    bad = {g_.part: g_ for g_ in report.failed() if g_.name == "junction_clearance"}
    assert set(bad) == {"f", "g"} and bad["f"].value == 0.0
    assert "from a collocation point of g" in bad["f"].message
    assert "the two parts lie on top of each other" in bad["f"].message


def test_a_strut_that_passes_through_a_foil_fails_and_a_foot_on_the_foil_passes():
    def report(foot_z, declared=False):
        foil = flat_foil()
        strut = hs.Strut("s", sections=(hs.Section((0.0, 0.0, 0.0), 0.12, AF), hs.Section((0.0, 0.0, foot_z), 0.12, AF)),
                         ends_on={"last": foil} if declared else None)
        v = hs.Craft("through", [foil, strut], body=BODY_PART)
        return hs.mesh_unchecked(v, hs.Solve(**PLAN)).report
    through = [g for g in report(0.50).failed() if g.name == "junction_clearance"]
    assert [g.part for g in through] == ["s"] and through[0].value == 0.0
    assert "a ring edge of s passes through a panel of f at (" in through[0].message
    assert report(0.45, declared=True).passed                   # the foot stands on the foil
    assert report(0.40).passed                                  # a gap: no junction, no crossing


def test_the_reference_boat_and_the_tee_keep_their_junction_results():
    assert all(g.passed and "passes through" not in g.message
               for g in M.report.results if g.name == "junction_clearance")


def test_the_junction_distances_work_in_blocks_with_small_memory():
    import tracemalloc
    rng = np.random.default_rng(1)
    points, chords = rng.random((300, 3)), 0.5 + rng.random(300)
    start, end = rng.random((1100, 3)), rng.random((1100, 3))
    ratio = junctions.point_segment_distances(points, start, end).min(axis=1) / chords
    k = int(np.argmin(ratio))
    assert gates.nearest_ratio(points, chords, start, end)[0] == pytest.approx(ratio[k], abs=1e-15)
    assert gates.nearest_ratio(points, chords, start, end)[2] == k
    points, start = rng.random((300, 3)), rng.random((20_000, 3))    # dense: 144 MB for one array
    tracemalloc.start()
    try:
        gates.nearest_ratio(points, np.ones(300), start, start + 0.01)
        _, peak = tracemalloc.get_traced_memory()
    finally:
        tracemalloc.stop()
    assert peak < 50e6


def test_tapered_part_messages_give_the_local_ring_aspect_and_step_ratio():
    foil = hs.Foil("f", sections=(hs.Section((0.0, -0.5, 0.45), 0.04, AF), hs.Section((0.0, 0.0, 0.45), 0.16, AF),
                                  hs.Section((0.0, 0.5, 0.45), 0.04, AF)))
    v = hs.Craft("tapered", [foil], body=BODY_PART)
    plan = hs.Solve(**PLAN)
    rows = {g.name: g for g in hs.mesh_unchecked(v, plan).report.results}
    # 3 rings along the chord (mean chord 0.1 m); the root section is not a hard point, and
    # least_strips 16 gives 16 strips of 1 / 16.5 m and a free tip width of a quarter strip: 8 in
    # each half. The chord is linear: 0.04 m + 0.24 d, d from the tip.
    width, inset = 1.0 / 16.5, 0.25 / 16.5
    mean_chord = 0.04 + 0.24 * 0.5 * (inset + 0.5)                     # over the lattice span
    assert rows["step_ratio"].passed and np.isclose(rows["step_ratio"].value, 4.0 * 0.005 / (mean_chord / 3))
    lat = hs.mesh_unchecked(v, plan).of(foil)
    low, high = gates.local_step_ratios(lat, plan)
    widest, narrowest = (0.04 + 0.24 * (0.5 - width / 2)) / 3, (0.04 + 0.24 * (inset + width / 2)) / 3
    assert np.isclose(low, 4.0 * 0.005 / widest) and np.isclose(high, 10.0 * 0.005 / narrowest)
    assert np.isclose(low, 0.3929, atol=5e-5) and np.isclose(high, 2.946, atol=5e-4)
    assert f"local value of each strip from {low:.4g} to {high:.4g}" in rows["step_ratio"].message
    uniform = plan.with_part(foil.name, tip_inset=0.0)
    aspect = next(g for g in hs.mesh_unchecked(v, uniform).report.results if g.name == "ring_aspect")
    # 16 strips of 1 / 16 m over the mean ring chord 0.1 / 3 m. The largest local value is the
    # aft ring of the tip strip: its spanwise sides are 0.0633 m and 0.0643 m long (the trailing
    # edge goes aft by 0.015 m along the strip), its ring chord (0.04 + 0.055) / 2 / 3 m.
    assert aspect.passed and np.isclose(aspect.value, (1.0 / 16) / (0.1 / 3), rtol=0.0, atol=1e-9)
    assert aspect.message.endswith(" to 4.03")
    row = hs.describe(v, plan).document()["part_mesh"][0]
    assert row["step_ratio_local"] == pytest.approx([low, high])
    assert f"{low:.4g} to {high:.4g}" in hs.describe(v, plan).text()


# Added in plan 1b, task 2: the crossing is judged by the depth of the two ends (re-review N1),
# a cross junction is valid and the crossing text gives its causes (N2).

def strut_report(foil, foot_z, below=None, declared=False):
    """The mesh of a strut from z = 0 to `foot_z` on `foil`, with its last end declared on the
    foil when `declared`. With `below`, a cross junction made of two parts (design 6.3): the
    strut "s" (its last end declared on the foil) and the strut "s_below" from `foot_z` to
    `below` (its first end declared on the foil)."""
    strut = hs.Strut("s", sections=tuple(hs.Section((0.0, 0.0, z), 0.12, AF) for z in (0.0, foot_z)),
                     ends_on={"last": foil} if declared or below is not None else None)
    parts = [foil, strut]
    if below is not None:
        parts.append(hs.Strut("s_below", sections=tuple(hs.Section((0.0, 0.0, z), 0.12, AF)
                                                        for z in (foot_z, below)),
                              ends_on={"first": foil}))
    v = hs.Craft("junction", parts, body=BODY_PART)
    return hs.mesh_unchecked(v, hs.Solve(**PLAN))


def junction(report):
    return [g for g in report.results if g.name == "junction_clearance"]


def test_a_foot_that_touches_the_top_of_a_cambered_foil_passes_and_a_deep_one_passes_through():
    foil = flat_foil("f", CAMBERED)
    lat = strut_report(foil, 0.40).of(foil)
    root = int(np.argmin(np.abs(lat.eta - 0.5)))
    peak = float(lat.nodes[root, :, 2].min())                   # the highest point of the mean line (-z is up)
    assert 0.4453 < peak < 0.4454
    for foot in (peak, peak + 0.05e-3):                         # on the top, 0.05 mm into the foil
        rows = junction(strut_report(foil, foot, declared=True).report)
        assert len(rows) == 2 and all(g.passed and "passes through" not in g.message for g in rows), rows
    # Design 19.23, rule F: a foot 5 mm into the foil (inside the snap limit, 0.05 x 0.12 m =
    # 6 mm) is moved onto the foil lattice and passes. A foot 15 mm into the foil is no junction
    # end (each point of its line is farther than 6 mm from the mean surface; a declaration is
    # refused, design 6.3): no snap, it fails.
    snapped = strut_report(foil, peak + 5e-3, declared=True)
    assert [j.part for j in snapped.junctions] == ["s"]
    assert all(g.passed for g in junction(snapped.report))
    deep = [g for g in junction(strut_report(foil, peak + 15e-3).report) if not g.passed]
    assert [g.part for g in deep] == ["s"] and deep[0].value == 0.0
    assert "a ring edge of s passes through a panel of f at (" in deep[0].message
    # Review M6: the declaration of the foot 15 mm into the foil is refused. The nearest point
    # of the mean surface is not under the peak, so the distance is between 6 mm and 15 mm.
    with pytest.raises(hs.InvalidDefinition) as caught:
        strut_report(foil, peak + 15e-3, declared=True)
    data = caught.value.data
    assert (data["part"], data["other"], data["end"]) == ("s", "f", "last")
    assert data["limit_m"] == pytest.approx(0.006, abs=1e-15)
    distance_m = data["distance_m"]
    assert isinstance(distance_m, float) and 0.006 < distance_m < 0.015
    assert str(caught.value).startswith("strut 's': ends_on['last']: the last end is ")


def test_a_cross_junction_passes_and_the_crossing_text_gives_the_parts_the_distance_the_limit_and_the_causes():
    # Design 6.3: a cross junction is two parts, each with its end declared on the foil (before:
    # one strut with a section on the foil).
    for below in (0.50, 0.55, 0.60):                            # on the foil, then 5 to 15 cm past it
        report = strut_report(flat_foil(), 0.45, below).report
        assert report.passed, report.table()
    through = [g for g in junction(strut_report(flat_foil(), 0.50).report) if not g.passed]
    assert [g.part for g in through] == ["s"]
    text = through[0].message
    assert "a ring edge of s passes through a panel of f at (" in text
    assert "end the part on the surface of the other" not in text
    assert re.search(r"its two ends are [0-9.e-]+ m and [0-9.e-]+ m from the surface of f, on opposite sides, "
                     r"limit 0\.0003 m \(0\.01 x the panel chord\)", text), text
    assert ("either the foot of s is below the surface of f (set the end section of s on the surface), or s "
            "goes on past f (a cross junction: it has no ring edge on either part; make each side of s its own "
            "part, with its end declared on f by ends_on)") in text


# Stop S1 of the POC craft plan (Denis 2026-12-21, design 6.3): a ring edge crosses a panel
# triangle only when its two ends are on opposite sides of the plane of that triangle, each
# farther from that plane than the touch limit of that triangle (0.01 x the panel chord).

def aft_unit():
    """The layout of the POC aft unit, made: a strut foot (chord 0.12 m, 4 panels of 0.03 m)
    declared on a cambered foil (chord 0.12 m from x 0 to -0.12 m). The foot stands aft: only
    its leading node (x -0.115 m) is on the foil chord. The weld puts that node on the node line
    of the foil under the foot, so the last ring edge of the foil on that line (ring nodes 3 and
    4, x -0.0975 and -0.1275 m) goes through the leading corner of the foot panel, in the plane
    of the strut, and ends 1.3 mm below the foot (the camber slope at the trailing edge)."""
    foil = flat_foil("f", CAMBERED)
    lead = -0.115
    foot = foil.shape.mean_surface([0.5], np.array([-lead / 0.12]))[0][0][0]
    strut = hs.Strut("s", sections=(hs.Section((lead, 0.0, 0.0), 0.12, AF),
                                    hs.Section((lead, 0.0, float(foot[2])), 0.12, AF)),
                     ends_on={"last": foil})
    made = hs.mesh_unchecked(hs.Craft("aft", [foil, strut], body=BODY_PART), hs.Solve(**PLAN))
    return made, made.of(foil), made.of(strut)


def yawed(lat, angle_rad):
    """`lat` turned by `angle_rad` about the vertical line through its leading foot node."""
    c, s = np.cos(angle_rad), np.sin(angle_rad)
    turn = np.array([[c, -s, 0.0], [s, c, 0.0], [0.0, 0.0, 1.0]])
    origin = np.asarray(lat.nodes[-1, 0])

    def turned(points):
        return (np.asarray(points) - origin) @ turn.T + origin
    return dataclasses.replace(lat, nodes=turned(lat.nodes), ring_nodes=turned(lat.ring_nodes),
                               collocation=turned(lat.collocation))


@pytest.mark.parametrize("angle_rad", [1e-4, -1e-4])
def test_a_ring_edge_in_the_plane_of_a_panel_is_not_a_crossing(angle_rad):
    made, foil, strut = aft_unit()
    assert made.report.passed, made.report.table()
    (record,) = made.junctions
    edge = np.asarray(foil.ring_nodes[record.line, 3:5])             # the last ring edge on the line
    assert np.allclose(edge[:, 1], 0.0, rtol=0.0, atol=1e-15)        # in the plane of the strut (y 0)
    # A turn of 1e-4 rad (either sense) puts the two ends 1.75e-6 m and 1.25e-6 m from the plane
    # of the strut, on opposite sides: "opposite sides" by round-off size, as the real aft unit
    # (+1.16e-6 m and -3.95e-7 m).
    turned = yawed(strut, angle_rad)
    normal = np.array([-np.sin(angle_rad), np.cos(angle_rad), 0.0])
    plane = (edge - np.asarray(turned.nodes[-1, 0])) @ normal
    assert plane[0] * plane[1] < 0.0 and np.abs(plane).max() < 2e-6
    row = gates.junction_clearance(foil, [turned])
    assert row is not None and row.passed, row
    assert "passes through" not in row.message and "crossing" not in row.message


def test_a_shallow_ring_edge_through_a_panel_is_read_as_a_touch():
    # The stated limit of the rule: the same ring edge as above, with the strut turned more. At
    # 0.02 rad the end aft of the leading foot node is 0.25 mm from the plane of the foot panel,
    # less than the touch limit (0.01 x 0.03 m = 0.3 mm): no crossing, though the edge goes
    # through the plane. At 0.05 rad both ends are farther than 0.3 mm: a crossing.
    made, foil, strut = aft_unit()
    (record,) = made.junctions
    edge = np.asarray(foil.ring_nodes[record.line, 3:5])
    limit = 0.01 * float(gates.ring_chords_m(strut)[-1, 0])
    assert limit == pytest.approx(0.0003, abs=1e-12)
    for angle, crossing in ((0.02, False), (0.05, True)):
        turned = yawed(strut, angle)
        normal = np.array([-np.sin(angle), np.cos(angle), 0.0])
        plane = np.abs((edge - np.asarray(turned.nodes[-1, 0])) @ normal)
        assert (plane.min() > limit) == crossing and plane.max() > limit, (angle, plane)
        row = gates.junction_clearance(foil, [turned])
        assert row is not None and row.passed is not crossing, row
        assert ("a ring edge of f passes through a panel of s at (" in row.message) is crossing


POC_AFT = Path(__file__).resolve().parents[2] / "vessels" / "poc" / "assets" / "aft_260706.foil"
GOMBOC_AXES = hs.Axes(forward="+x", starboard="-y", down="-z")


def test_the_real_aft_unit_passes_the_clearance_gate_at_any_place():
    # Stop S1: the elevator ring edge on the junction line of the rudder is in the plane of the
    # rudder (its ends +1.16e-6 m and -3.95e-7 m from it). Before, the gate read it as a crossing
    # at each place of the file; the scratch file of the draft passed at y 2.8615 m and failed at
    # y 0 by round-off.
    solve = hs.Solve(dt_s=0.01, reference_speed_ms=12.861, speed_range_ms=(7.717, 18.006))
    values = []
    for y_m in (0.0, 2.8615005):
        file = hs.FoilFile(POC_AFT, at_m=(0.563, y_m, 0.472))
        elevator = file.foil("elevator", ("AftElevatorPort", "AftElevatorStbd"),
                             joint_gap_m=2e-5, joint_angle_deg=0.05)
        rudder = file.strut("rudder", "AftStrut", ends_on={"last": elevator},
                            end_gap_m={"last": 0.06})
        craft = hs.Craft("poc_aft", [elevator, rudder], axes=GOMBOC_AXES, body=BODY_PART)
        rows = {g.part: g for g in junction(hs.mesh_unchecked(craft, solve).report)}
        assert set(rows) == {"elevator", "rudder"}
        assert all(g.passed and "passes through" not in g.message for g in rows.values()), rows
        values.append(rows["elevator"].value)
    assert values[0] == pytest.approx(values[1], rel=0.0, abs=1e-9)


# Added in the fix wave of stage 1b (amended): the `normals` gate and the bend limit agree. A
# pair of spanwise neighbours across a bend is judged against cos(BEND_LIMIT_RAD); no pair is
# left out.

N0012 = hs.Airfoil.naca4("0012")
BEND_COS = float(np.cos(BEND_LIMIT_RAD))


def winglet(bend_deg, airfoil=N0012):
    """A foil from y = 0 to 0.4, then a winglet of 0.1 m that bends down by `bend_deg` from
    the span direction (the probe of the final review, `gate_probe2.py`)."""
    a = np.radians(bend_deg)
    edges = ((0.0, 0.0, 0.0), (0.0, 0.4, 0.0), (0.0, 0.4 + 0.1 * np.cos(a), -0.1 * np.sin(a)))
    return hs.Foil("w", sections=tuple(hs.Section(edge, 0.12, airfoil) for edge in edges))


def meshed(foil, make=hs.mesh_unchecked):
    v = hs.Craft("t", [foil], body=BODY_PART)
    plan = hs.Solve(dt_s=0.005, reference_speed_ms=6.0, speed_range_ms=(5.0, 7.0))
    return make(v, plan)


def normals_row(made):
    (row,) = [g for g in made.report.results if g.name == "normals"]
    return row


@pytest.mark.parametrize("bend_deg", [85, 90, 91, 100, 120, 134])
def test_a_winglet_within_the_bend_limit_passes_every_gate(bend_deg):
    made = meshed(winglet(bend_deg))
    assert made.report.passed, made.report.table()
    row = normals_row(made)
    assert row.value == pytest.approx(np.cos(np.radians(bend_deg)), abs=1e-9)
    assert "1 across a bend" in row.message and "left out" not in row.message


@pytest.mark.parametrize("bend_deg", [90, 120])
def test_a_winglet_of_90_and_120_degrees_passes_hs_mesh(bend_deg):
    foil = winglet(bend_deg)
    lat = meshed(foil, hs.mesh).of(foil)
    across = np.sum(lat.normals[1:] * lat.normals[:-1], axis=-1)
    assert np.min(across) == pytest.approx(np.cos(np.radians(bend_deg)), abs=1e-9)
    assert np.min(across) > BEND_COS


def test_a_bend_above_the_limit_is_refused_by_the_station_rule():
    with pytest.raises(hs.InvalidDefinition, match="bend limit"):
        meshed(winglet(136))


def curved_wing(flaps=()):
    """A wing like the kitefoil: its leading edge curves down toward each tip, so that the part
    bends a little at every inner station (2 to 8 degrees)."""
    y = np.linspace(-0.4, 0.4, 9)
    z = 0.3 * y**2  # down toward the tips
    return hs.Foil("curved", tuple(hs.Section((0.0, float(a), float(b)), 0.12, N0012)
                                   for a, b in zip(y, z, strict=True)), flaps=flaps)


def test_a_flipped_normal_next_to_a_small_bend_fails_by_name():
    # The strips cross the small bends (a section is not a ring edge, design 19.13, item 1); a flap
    # end at station 2 puts a ring edge on the bend there.
    edge = float(curved_wing().shape.stations[2])
    foil = curved_wing(flaps=(hs.Flap("flap", 0.75, limits_rad=(-0.35, 0.35), eta=(0.0, edge)),))
    made = meshed(foil)
    assert made.report.passed, made.report.table()
    lat = made.of(foil)
    row = gates.normals(foil, lat)
    inner = foil.shape.stations[1:-1]
    at_bend = sum(bool(np.min(np.abs(inner - value)) <= 1e-9) for value in lat.eta[1:-1])
    assert 1 <= at_bend < inner.size
    assert f"{lat.eta.size - 2} of {lat.eta.size - 2} spanwise pair(s) of strips judged" in row.message
    assert f"{at_bend} across a bend" in row.message
    # flip all the normals of the strip just inboard of station 2, so that only spanwise pairs fail
    j = int(np.argmin(np.abs(lat.eta - edge))) - 1
    assert abs(lat.eta[j + 1] - edge) < 1e-9
    flipped = lat.normals.copy()
    flipped[j] *= -1.0
    result = gates.normals(foil, dataclasses.replace(lat, normals=flipped))
    assert not result.passed and result.value < -0.9
    assert "across the bend at section 2" in result.message and "degrees" in result.message


def test_a_flipped_normal_inside_a_segment_of_a_winglet_still_fails():
    foil = winglet(90)
    lat = meshed(foil).of(foil)
    flipped = lat.normals.copy()
    flipped[1, 1] *= -1.0  # strip 1 is inside the first segment
    assert lat.eta[2] < 0.5
    result = gates.normals(foil, dataclasses.replace(lat, normals=flipped))
    assert not result.passed and result.value < -0.9
    # a straight foil has no bend: every pair against 0
    straight = hs.Foil("s", (hs.Section((0.0, -0.4, 0.0), 0.12, N0012),
                             hs.Section((0.0, 0.0, 0.0), 0.12, N0012),
                             hs.Section((0.0, 0.4, 0.0), 0.12, N0012)))
    v, plan = lone_foil(straight)
    row = gates.normals(straight, hs.mesh_unchecked(v, plan).of(straight))
    assert row.passed and "0 across a bend" in row.message


# Design 6.3 (design 19.13, item 1): the place of a declared strut foot on a foil is a junction,
# a ring edge of the foil: a section of the foil when one is near, else the own line of the foot.

def test_a_strut_on_a_section_of_the_foil_passes_and_off_a_section_gets_a_ring_edge_too():
    width = 1.0 / 16.5                                          # 16 strips, free tip width 0.25
    y_section = -0.5 + 8.75 * width                             # a strip centre with no hard point
    foil = hs.Foil("f", sections=tuple(hs.Section((0.0, y, 0.45), 0.12, AF) for y in (-0.5, y_section, 0.5)))

    def tee(y_strut):
        strut = hs.Strut("s", sections=tuple(hs.Section((0.0, y_strut, z), 0.12, AF) for z in (0.0, 0.45)),
                         ends_on={"last": foil})
        v = hs.Craft("tee", [foil, strut], body=BODY_PART)
        return hs.mesh_unchecked(v, hs.Solve(**PLAN))

    on = tee(y_section)
    assert on.report.passed, on.report.table()
    assert np.isclose(on.of(foil).nodes[:, 0, 1], y_section, rtol=0.0, atol=1e-12).any()   # a ring edge
    # Ruling T13: before, a strut off a section got no ring edge under it, a collocation point of
    # the foil was under the foot and the gate failed. Now the own line of the foot is the place.
    y_off = -0.5 + 3.75 * width                                 # a strip centre of the layout with no junction
    off = tee(y_off)
    assert off.report.passed, off.report.table()
    assert np.isclose(off.of(foil).nodes[:, 0, 1], y_off, rtol=0.0, atol=1e-12).any()


def test_a_cross_junction_of_one_strut_fails_and_asks_for_two_parts():
    # Design 6.3: a ring edge is made on a part at a junction only at the place of a declared end.
    # A strut that goes on past the foil has no end there: whatever its sections (before, a
    # section of each part at the junction passed), neither part gets a ring edge there and a
    # ring edge of the strut crosses the foil. The text asks for two parts, each with its end
    # declared on the foil.
    def cross(foil_ys):
        foil = hs.Foil("foil", sections=tuple(hs.Section((0.0, y, 0.45), 0.10, AF) for y in foil_ys))
        strut = hs.Strut("strut", sections=tuple(hs.Section((0.0, 0.0, z), 0.10, AF) for z in (0.0, 0.45, 0.6)))
        v = hs.Craft("cross", [foil, strut], body=BODY_PART)
        return hs.mesh_unchecked(v, hs.Solve(**PLAN)).report

    for foil_ys in ((-0.4, 0.0, 0.4), (-0.4, 0.4)):
        rows = junction(cross(foil_ys))
        assert [(g.part, g.passed) for g in rows] == [("foil", True), ("strut", False)], foil_ys
        assert rows[0].value == pytest.approx(0.7739475589385616, rel=1e-12)  # the foil row passes
        (crossing,) = [g for g in rows if not g.passed]
        assert crossing.value == 0.0
        assert "a ring edge of strut passes through a panel of foil" in crossing.message
        assert ("make each side of strut its own part, with its end declared on foil by ends_on"
                in crossing.message)


def test_a_declared_end_that_touches_a_third_part_gets_a_text_that_says_so():
    # Review M10: the strut foot (chord 0.12 m from x -0.06 to -0.18) stands on two tandem foils
    # (fore from x 0 to -0.12, aft from x -0.127 to -0.247; 7 mm between them, more than 0.05 x
    # 0.12 m) and is declared on the fore foil only. The foot is at the middle of a strip of the
    # aft foil (16 strips with a tip inset of 0.25: width 0.8 / 16.5 m), so a collocation point
    # of the aft foil is on the ring edge of the foot. An end stands on one part only: the text
    # does not ask for ends_on, it names the end and tells to move it or to cut a part.
    y_foot = -0.4 + 8.75 * 0.8 / 16.5
    fore = flat_foil("fore")
    aft = hs.Foil("aft", sections=tuple(hs.Section((-0.127, y, 0.45), 0.12, AF)
                                        for y in (-0.4, 0.0, 0.4)))
    strut = hs.Strut("s", sections=tuple(hs.Section((-0.06, y_foot, z), 0.12, AF)
                                         for z in (0.0, 0.45)), ends_on={"last": fore})
    found = junctions.declared_junctions([fore, aft, strut])
    assert found.touches == (junctions.TouchedEnd("s", 1, "fore", "aft"),) and found.free == ()
    mesh = hs.mesh_unchecked(hs.Craft("tandem", [fore, aft, strut], body=BODY_PART),
                             hs.Solve(**PLAN))
    assert [(j.part, j.end, j.other) for j in mesh.junctions] == [("s", 1, "fore")]
    rows = {g.part: g for g in junction(mesh.report)}
    assert [part for part, g in rows.items() if not g.passed] == ["aft"]
    message = rows["aft"].message
    assert message.startswith("a collocation point of aft is ")
    assert ("; the collocation point of aft is on or next to a ring edge of s: the last end of s "
            "touches aft, but its ends_on declares it on fore; an end stands on one part only, so "
            "aft gets no ring edge there: move the end of s off aft, or cut the parts so that "
            "each end touches only the part that it is declared on") in message
    assert "give the end that stands on the other part ends_on" not in message
