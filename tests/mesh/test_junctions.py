# tests/mesh/test_junctions.py
# Design 6.3: the junctions are declared. A foil or a strut says on which part an end stands
# (`ends_on`); the mesh finds the place on the other part (`declared_junctions`), and that place is
# a hard point of the other part. A joined end gets no free tip width (design 19.17, rule A).
import math
import warnings
from pathlib import Path

import numpy as np
import pytest
from built_crafts import typed_project
from helpers import BODY_PART, tee

import hydrosandbox as hs
from hydrosandbox.definition.shape import Corner
from hydrosandbox.definition.typed_shape import TypedShape
from hydrosandbox.mesh.junctions import (
    JUNCTION_FRACTION,
    declared_junctions,
    grid_triangles,
    point_segment_distances,
    point_triangle_distances,
)
from hydrosandbox.mesh.lattice import SAME_ETA

AF = hs.Airfoil.naca4("0012")
CHORD = 0.12
PLAN = hs.Solve(dt_s=0.005, reference_speed_ms=6.0, speed_range_ms=(4.0, 10.0))


def saved(craft):
    return typed_project(craft).craft


def flat_foil(name="f", y=(-0.4, 0.0, 0.4), chord=CHORD):
    return hs.Foil(name, sections=tuple(hs.Section((0.0, y_m, 0.45), chord, AF) for y_m in y))


def strut(name="s", y=0.0, z=(0.0, 0.45), on=None, chord=CHORD):
    """A strut at `y` through the leading edges at `z`; with `on` its last end is declared on
    that part."""
    return hs.Strut(name, sections=tuple(hs.Section((0.0, y, z_m), chord, AF) for z_m in z),
                    ends_on=None if on is None else {"last": on})


def places(parts):
    found = declared_junctions(parts)
    return {part.name: found.places(part.name) for part in parts}


def ends(parts):
    found = declared_junctions(parts)
    return [(item.part, item.end, item.other, item.eta, item.declared) for item in found.ends]


def test_reference_boat_has_a_place_on_each_foil_at_its_strut():
    assert places(hs.reference_boat().lifting_parts()) == {
        "front_foil": (0.5,), "front_strut": (), "elevator": (0.5,), "rudder": ()}
    assert ends(hs.reference_boat().lifting_parts()) == [
        ("front_strut", 1, "front_foil", 0.5, True), ("rudder", 1, "elevator", 0.5, True)]


def test_minipoc_front_foil_has_a_place_at_each_strut_and_each_elevator_at_its_rudder():
    parts = saved("minipoc").lifting_parts()
    found = places(parts)
    front = next(part for part in parts if part.name == "front_foil")
    assert found["front_foil"] == tuple(float(value) for value in front.shape.stations[[1, 3]])
    assert found["front_foil"] == pytest.approx((0.2656, 0.7344), abs=5e-5)
    for name in ("elevator_port", "elevator_stbd"):                # 0.5 to round-off of the import
        assert found[name] == pytest.approx((0.5,), abs=1e-12), name
    for name in ("front_strut_port", "front_strut_stbd", "rudder_port", "rudder_stbd"):
        assert found[name] == (), name
    assert list(found) == [part.name for part in parts]


def test_kitefoil_has_no_junction_and_no_warning():
    # The mast foot is 0.274 x its chord from the wing (ruling T13): not declared, a free tip,
    # and outside the 5 % of the warning.
    parts = saved("kitefoil").lifting_parts()
    found = declared_junctions(parts)
    assert found.ends == () and found.free == ()
    assert places(parts) == {part.name: () for part in parts}


def test_a_strut_foot_near_a_foil_section_lands_on_it_and_a_foot_farther_away_on_its_own_line():
    # Ruling T13 (design 6.3): before, a foot 0.06 x CHORD beside the foil section made no
    # station (the search found no section within 5 %). Declared, the foot gets the nearest
    # station line of the foil, at y = 0.0072 m: eta (0.4 + 0.0072) / 0.8 = 0.509.
    assert JUNCTION_FRACTION == 0.05
    foil = flat_foil()
    assert places([foil, strut(y=0.04 * CHORD, on=foil)]) == {"f": (0.5,), "s": ()}
    far = places([foil, strut(y=0.06 * CHORD, on=foil)])
    assert far["f"] == pytest.approx((0.509,), abs=1e-11) and far["s"] == ()


def test_the_limit_of_a_place_is_5_percent_of_the_end_chord():
    # Ruling T13 (design 6.3): the base chord of the 5 % rule is the chord of the end (the
    # strut, 0.1 m: 5 mm), not the chord of the station of the other part (the foil, 0.3 m: 15
    # mm, the rule before). A foot 8 mm beside the foil section is not on it: its place is its
    # own line, y = 0.008 m, eta (0.4 + 0.008) / 0.8 = 0.51.
    foil = flat_foil(chord=0.3)
    found = places([foil, strut(y=0.008, on=foil, chord=0.1)])
    assert found["f"] == pytest.approx((0.51,), abs=1e-11)
    assert places([foil, strut(y=0.004, on=foil, chord=0.1)])["f"] == (0.5,)


def test_two_foils_whose_end_sections_meet_get_no_inner_place():
    # The last end of the port foil is declared on the starboard foil: its place is the first end
    # of the starboard foil (eta 0), an end on an end, so that end is joined too (it touches the
    # port foil). No inner place on either foil.
    stbd = flat_foil("stbd", y=(0.0, 0.2, 0.4))
    port = hs.Foil("port", sections=tuple(hs.Section((0.0, y_m, 0.45), CHORD, AF)
                                          for y_m in (-0.4, -0.2, 0.0)), ends_on={"last": stbd})
    assert places([port, stbd]) == {"port": (), "stbd": ()}
    assert ends([port, stbd]) == [("port", 1, "stbd", 0.0, True), ("stbd", 0, "port", 1.0, False)]


def test_a_cross_junction_has_no_place_unless_each_side_is_a_part():
    # Design 6.3 declares ends only. A strut that goes on past the foil (z 0 to 0.6, the foil at
    # 0.45) has no end there: no place on either part (before, the search gave the foil 0.5 and
    # the strut 0.75), and no warning (the two strut ends are 0.45 m and 0.15 m away). Made of
    # two struts with their ends declared on the foil, the foil gets its place at 0.5.
    foil = flat_foil()
    crossing = strut(z=(0.0, 0.45, 0.6))
    found = declared_junctions([foil, crossing])
    assert found.ends == () and found.free == ()
    upper = strut("upper", z=(0.0, 0.45), on=foil)
    lower = hs.Strut("lower", sections=tuple(hs.Section((0.0, 0.0, z_m), CHORD, AF)
                                             for z_m in (0.45, 0.6)), ends_on={"first": foil})
    assert places([foil, upper, lower]) == {"f": (0.5,), "upper": (), "lower": ()}


def test_one_part_has_no_place_and_no_part_gives_an_empty_record():
    assert places([flat_foil()]) == {"f": ()}
    assert declared_junctions([]).ends == ()
    foil = flat_foil()
    on_foil = places([foil, strut(on=foil)])["f"]
    assert on_foil == (0.5,) and all(type(value) is float for value in on_foil)


# Design 19.17, rule A: a joined end has no free tip width.


def test_the_foot_of_a_strut_on_a_foil_is_a_junction_end_and_its_top_is_not():
    found = declared_junctions(hs.reference_boat().lifting_parts())
    assert {name: found.joined(name) for name in ("front_foil", "front_strut", "elevator",
                                                  "rudder")} == {
        "front_foil": (False, False), "front_strut": (False, True),
        "elevator": (False, False), "rudder": (False, True)}


def test_the_ends_of_the_saved_craft():
    parts = saved("minipoc").lifting_parts()
    found = declared_junctions(parts)
    for name in ("front_strut_port", "front_strut_stbd", "rudder_port", "rudder_stbd"):
        assert found.joined(name) == (False, True), name
    for name in ("front_foil", "elevator_port", "elevator_stbd"):
        assert found.joined(name) == (False, False), name
    parts = saved("kitefoil").lifting_parts()                    # the mast foot is 44 mm from the wing
    found = declared_junctions(parts)
    assert all(found.joined(part.name) == (False, False) for part in parts)


def test_a_foot_on_a_foil_with_no_section_there_gets_a_place():
    # Ruling T13 (design 6.3): the foil has its two end sections only, the foot is on the mean
    # surface between them. Before, the foil got no junction station there. Declared, the place
    # is the nearest station line, eta 0.5 (y 0), and it is a hard point of the foil.
    vessel, mesh = tee(0.002, middle_section=False)
    parts = vessel.lifting_parts()
    found = declared_junctions(parts)
    assert found.joined("strut") == (False, True)
    assert found.places("foil") == (0.5,)
    assert 0.5 in mesh.of(vessel.part("foil", hs.Foil)).eta
    strut_lat = mesh.of(vessel.part("strut", hs.Strut))
    assert strut_lat.eta[0] > 0.0 and strut_lat.eta[-1] == 1.0  # the foot keeps its place
    rows = {g.part: g for g in mesh.report.results if g.name == "junction_clearance"}
    assert list(rows) == ["foil", "strut"]
    # The row of the strut: the gate sees the foot as with a foil section at the strut.
    _, with_section = tee(0.002)
    before = next(g for g in with_section.report.results
                  if g.name == "junction_clearance" and g.part == "strut")
    assert rows["strut"].passed and "ring edge of foil" in rows["strut"].message
    assert rows["strut"].value == pytest.approx(before.value, rel=1e-12)
    assert rows["strut"].value < 2.0                             # about one ring chord from the foil


# Review focus 5 of the plan: the three cases of a declaration.


def test_a_declared_end_farther_than_the_fraction_of_its_chord_is_refused_with_the_distance():
    assert JUNCTION_FRACTION == 0.05                             # limit 0.05 x 0.1 m = 5 mm
    with pytest.raises(hs.InvalidDefinition) as caught:
        tee(0.006)
    message = str(caught.value)
    assert message.startswith(
        "strut 'strut': ends_on['last']: the last end is 0.006 m (0.06 x its chord) from the mean "
        "surface of foil 'foil', more than 0.05 x its chord (0.005 m); move the end onto 'foil' "
        "or do not declare it, declared at ")
    assert "tests/helpers.py" in message                         # the site of the declaration
    data = caught.value.data
    assert (data["part"], data["other"], data["end"]) == ("strut", "foil", "last")
    assert data["distance_m"] == pytest.approx(0.006, abs=1e-12)


def test_an_end_that_is_near_and_not_declared_gives_a_warning_that_names_both_parts():
    with pytest.warns(hs.JunctionWarning) as caught:
        vessel, mesh = tee(0.004, joined=False)
    (record,) = caught.list
    text = str(record.message)
    assert text.startswith(
        "strut 'strut': the last end is 0.004 m (0.04 x its chord) from the mean surface of "
        "foil 'foil', and no ends_on declares it: it is a free tip. If it stands on 'foil', give "
        "ends_on={'last': foil}; declared at ")
    assert record.filename.endswith("helpers.py")                # the first line outside the package
    assert declared_junctions(vessel.lifting_parts()).joined("strut") == (False, False)
    assert mesh.junctions == () and mesh.snapped_ends == ()
    assert mesh.of(vessel.part("strut", hs.Strut)).eta[-1] < 1.0  # a free tip width at the foot


def test_an_end_farther_than_the_fraction_and_not_declared_is_a_free_tip_with_no_warning():
    with warnings.catch_warnings():
        warnings.simplefilter("error", hs.JunctionWarning)
        vessel, mesh = tee(0.006, joined=False)
    assert declared_junctions(vessel.lifting_parts()).free == ()
    assert mesh.junctions == ()


def test_a_declared_end_near_a_corner_of_the_other_part_lands_on_the_corner():
    # A V foil, bent by 2 x atan(0.25) at y = 0 (its middle section), and a strut whose foot is
    # 3 mm to starboard of the corner, on the mean surface. The corner line is 3 mm from the
    # foot line (< 0.05 x 0.12 m = 6 mm): the place is the corner, not the own line of the foot.
    v_foil = hs.Foil("v", sections=tuple(hs.Section((0.0, y_m, 0.45 - 0.25 * abs(y_m)), CHORD, AF)
                                         for y_m in (-0.4, 0.0, 0.4)))
    (corner,) = v_foil.shape.corners
    assert corner.eta == 0.5 and corner.turn_rad == pytest.approx(2.0 * math.atan(0.25))
    foot = strut(y=0.003, z=(0.0, 0.45 - 0.25 * 0.003), on=v_foil)
    assert places([v_foil, foot])["v"] == (corner.eta,)
    vessel = hs.Craft("v_tee", [v_foil, foot], body=BODY_PART)
    mesh = hs.mesh_unchecked(vessel, PLAN)
    (record,) = mesh.junctions
    assert (record.part, record.end, record.other) == ("s", 1, "v")
    assert mesh.of(v_foil).eta[record.line] == 0.5


class _TwoElements(TypedShape):
    """A typed shape with two elements, "inboard" (eta 0 to 0.3) and "outboard" (0.3 to 1),
    and a break between them at 0.3. A test shape: no kind of the package has breaks yet."""

    @property
    def elements(self):
        return (hs.Element("inboard", 0.0, 0.3), hs.Element("outboard", 0.3, 1.0))

    @property
    def breaks(self):
        return (hs.Break(0.3, "inboard", "outboard"),)


def _with_break(foil):
    """`foil` with the shape `_TwoElements` of its sections (the shape is kept in the instance,
    as `Foil.shape` keeps it)."""
    vars(foil)["shape"] = _TwoElements(foil.sections, foil.shape.owner, foil.declared_at,
                                       name=foil.name)
    return foil


def test_a_declared_end_near_a_break_lands_on_the_break():
    # The foil has its two end sections only (y -0.4 and 0.4) and a break at eta 0.3 (y -0.16).
    # A foot 2 mm beside the break (< 6 mm) lands on the break; the same foot on the foil with
    # no break lands on its own line, eta (0.4 - 0.16 + 0.002) / 0.8 = 0.3025.
    y_foot = -0.16 + 0.002
    plain = flat_foil(y=(-0.4, 0.4))
    assert places([plain, strut(y=y_foot, on=plain)])["f"] == pytest.approx((0.3025,), abs=1e-11)
    broken = _with_break(flat_foil(y=(-0.4, 0.4)))
    assert places([broken, strut(y=y_foot, on=broken)])["f"] == (0.3,)


def test_the_lattice_and_the_loft_hold_a_break():
    # Design 6.2 and 6.4: the break is a hard point of the lattice (a ring edge, so no strip
    # crosses it) and a station of the loft. The foil with no break has no ring edge there.
    broken = _with_break(flat_foil(y=(-0.4, 0.4)))
    vessel = hs.Craft("broken", [broken], body=BODY_PART)
    mesh = hs.mesh_unchecked(vessel, PLAN)
    lat = mesh.of(broken)
    assert 0.3 in lat.eta
    assert not np.any((lat.eta[:-1] < 0.3) & (lat.eta[1:] > 0.3))   # no strip crosses it
    loft = mesh.loft_of(broken)
    loops = [loft.points[loft.loops[j]:loft.loops[j + 1]] for j in range(len(loft.loops) - 1)]
    assert any(np.allclose(loop[:, 1], -0.16, rtol=0.0, atol=1e-12) for loop in loops)
    plain = flat_foil(y=(-0.4, 0.4))
    plain_lat = hs.mesh_unchecked(hs.Craft("plain", [plain], body=BODY_PART), PLAN).of(plain)
    assert 0.3 not in plain_lat.eta


def test_a_strut_between_two_foils_has_two_joined_ends():
    # The strut goes from the foil at z = 0 to the foil at z = 0.45 m: its two ends are declared,
    # so it has no free tip width (eta 0 and 1) and gets `least_strips` 8 (rule B).
    bottom = flat_foil("bottom")                                 # at z = 0.45 m
    top = hs.Foil("top", sections=tuple(hs.Section((0.0, y_m, 0.0), CHORD, AF)
                                        for y_m in (-0.4, 0.0, 0.4)))
    between = hs.Strut("s", sections=tuple(hs.Section((0.0, 0.0, z_m), CHORD, AF)
                                           for z_m in (0.0, 0.45)),
                       ends_on={"first": top, "last": bottom})
    vessel = hs.Craft("two_foils", [top, bottom, between], body=BODY_PART)
    found = declared_junctions(vessel.lifting_parts())
    assert {name: found.joined(name) for name in ("top", "bottom", "s")} == {
        "top": (False, False), "bottom": (False, False), "s": (True, True)}
    assert places(vessel.lifting_parts()) == {"top": (0.5,), "bottom": (0.5,), "s": ()}
    lat = hs.mesh_unchecked(vessel, PLAN).of(vessel.part("s", hs.Strut))
    assert lat.eta[0] == 0.0 and lat.eta[-1] == 1.0
    assert lat.eta.size - 1 == 8


def test_a_part_alone_has_two_free_ends():
    found = declared_junctions([flat_foil()])
    assert found.joined("f") == (False, False) and found.free == ()
    found = declared_junctions([strut()])
    assert found.joined("s") == (False, False) and found.free == ()


class _BreakAtTheTip(_TwoElements):
    """The shape `_TwoElements` with its break at eta 0.005 (4 mm from the first tip of a span
    of 0.8 m)."""

    @property
    def elements(self):
        return (hs.Element("inboard", 0.0, 0.005), hs.Element("outboard", 0.005, 1.0))

    @property
    def breaks(self):
        return (hs.Break(0.005, "inboard", "outboard"),)


def test_a_break_that_the_short_end_rule_leaves_out_is_refused():
    # Design 6.4: no strip crosses a break. A break 4 mm from a free tip is shorter than the free
    # tip width plus the least ring width: the short end segment rule leaves it out, so the
    # lattice refuses it.
    broken = flat_foil(y=(-0.4, 0.4))
    vars(broken)["shape"] = _BreakAtTheTip(broken.sections, broken.shape.owner,
                                           broken.declared_at, name=broken.name)
    with pytest.raises(hs.InvalidDefinition, match=r"the break of the elements 'inboard' and "
                                                   r"'outboard' at eta 0.005 is too near a free tip"):
        hs.mesh_unchecked(hs.Craft("broken", [broken], body=BODY_PART), PLAN)


# Fix round 1 of Task 6.


def test_ruling_t22_one_declaration_joins_both_ends_of_an_l_junction_with_no_warning():
    # Ruling T22: the strut foot is declared on the foil at a tip of the foil (an L). Its place is
    # that end of the foil (eta 1 or 0), so the end of the foil is joined too: no second
    # declaration, no free tip width on either end and no JunctionWarning.
    for strut_y_m, foil_end in ((0.4, 1), (-0.4, 0)):
        with warnings.catch_warnings():
            warnings.simplefilter("error", hs.JunctionWarning)
            vessel, mesh = tee(0.0, strut_y_m=strut_y_m, foil_strips=16, strut_strips=8)
        assert vessel.part("foil", hs.Foil).ends_on is None
        found = declared_junctions(vessel.lifting_parts())
        assert found.free == ()
        assert ends(vessel.lifting_parts()) == [
            ("foil", foil_end, "strut", 1.0, False), ("strut", 1, "foil", float(foil_end), True)]
        records = {(j.part, j.end, j.other) for j in mesh.junctions}
        assert records == {("strut", 1, "foil"), ("foil", foil_end, "strut")}
        assert found.joined("foil") == (foil_end == 0, foil_end == 1)
        assert mesh.lattices["foil"].eta[0 if foil_end == 0 else -1] == float(foil_end)
        assert mesh.lattices["strut"].eta[-1] == 1.0


class _CornerAt(TypedShape):
    """A typed shape with one more corner at eta 0.3, with no turn (so no kink of the lattice).
    A typed shape has a corner only at a section, which is an own station: this test shape puts
    a corner where the shape has no station, to test the corner candidate of the place rule."""

    @property
    def corners(self):
        extra = Corner(0.3, "test corner", 0.0, np.zeros((2, 3)), 1.0, 1.0)
        return (*super().corners, extra)


def test_a_declared_end_near_a_corner_that_is_not_a_station_lands_on_the_corner():
    # Review M2: the foil has its two end sections only (stations 0 and 1) and a corner at eta
    # 0.3 (y -0.16). A foot 2 mm beside the corner (< 6 mm) lands on it (0.3); with no corner the
    # place is its own line, eta (0.4 - 0.16 + 0.002) / 0.8 = 0.3025. So this test fails when the
    # corners are not candidates.
    y_foot = -0.16 + 0.002
    plain = flat_foil(y=(-0.4, 0.4))
    assert places([plain, strut(y=y_foot, on=plain)])["f"] == pytest.approx((0.3025,), abs=1e-11)
    cornered = flat_foil(y=(-0.4, 0.4))
    vars(cornered)["shape"] = _CornerAt(cornered.sections, cornered.shape.owner,
                                        cornered.declared_at, name=cornered.name)
    assert 0.3 not in cornered.shape.stations
    assert places([cornered, strut(y=y_foot, on=cornered)])["f"] == (0.3,)


def test_the_place_reads_the_part_of_the_craft_not_the_object_in_ends_on():
    # Review M5: `ends_on` holds a foil that is equal (by value) to the foil of the parts, but
    # its shape has no break. The place reads the shape of the foil of the parts, which has the
    # break at 0.3: the foot 2 mm beside it lands on the break.
    held = flat_foil(y=(-0.4, 0.4))
    broken = _with_break(flat_foil(y=(-0.4, 0.4)))
    assert held == broken and held.shape.breaks == ()
    assert places([broken, strut(y=-0.16 + 0.002, on=held)])["f"] == (0.3,)


def test_a_declared_end_at_the_limit_fraction_is_accepted():
    # Review M6: the foot 4 mm above the foil (< 0.05 x 0.1 m = 5 mm) is declared: one record,
    # moved 4 mm onto the foil node line at y 0.
    vessel, mesh = tee(0.004)
    assert declared_junctions(vessel.lifting_parts()).places("foil") == (0.5,)
    (record,) = mesh.junctions
    assert (record.part, record.end, record.other) == ("strut", 1, "foil")
    assert record.moved_m == pytest.approx(0.004, abs=1e-12)
    assert mesh.junction_notes == ()


def test_the_place_off_a_sample_with_a_gap_is_the_own_line_of_the_foot():
    # Review M7: the foot 2 mm above the foil at y 12.3 mm, with no station of the foil within
    # 6 mm (the section at y 0 is 12.46 mm away). The place is the station line of the foil
    # under the foot: eta (0.4 + 0.0123) / 0.8 = 0.515375, not one of the 201 samples (steps of
    # 0.005). With the gap the distance is flat near the place, so it holds to round-off only.
    vessel, _ = tee(0.002, strut_y_m=0.0123)
    (place,) = declared_junctions(vessel.lifting_parts()).places("foil")
    assert type(place) is float
    assert place == pytest.approx((0.4 + 0.0123) / 0.8, abs=1e-9)


def test_of_two_near_candidates_the_nearest_is_the_place():
    # Review M8: the foil has sections at y 0 and y 4 mm, the foot is at y 3 mm (strut chord
    # 0.12 m, limit 6 mm). The two station lines are 3 mm and 1 mm away: the place is the
    # section at y 4 mm, eta 0.404 / 0.8 = 0.505.
    foil = flat_foil(y=(-0.4, 0.0, 0.004, 0.4))
    assert places([foil, strut(y=0.003, on=foil)])["f"] == (float(foil.shape.stations[2]),)
    assert float(foil.shape.stations[2]) == pytest.approx(0.505, abs=1e-12)


# Rule 3 of the POC craft design (6.3): a declared end with a stated gap (`end_gap_m`). The made
# case: a flat wing (chord 0.5 m, span from y -1 to 1 m at z 0) and a vertical strut (chord
# 0.4 m) whose last section is 0.15 m above the wing at y 0.3 m. The limit of today is 0.05 x
# 0.4 m = 0.02 m.

WING_CHORD = 0.5
STRUT_CHORD = 0.4


def wide_wing(y=(-1.0, 1.0)):
    return hs.Foil("wing", sections=tuple(hs.Section((0.0, y_m, 0.0), WING_CHORD, AF) for y_m in y))


def high_strut(on, end_gap_m=None):
    """The strut of the made case, its last end declared on `on`, 0.15 m above it."""
    return hs.Strut("strut", sections=(hs.Section((0.0, 0.3, -0.65), STRUT_CHORD, AF),
                                       hs.Section((0.0, 0.3, -0.15), STRUT_CHORD, AF)),
                    ends_on={"last": on}, end_gap_m=end_gap_m)


def test_a_far_end_with_no_stated_gap_is_refused_as_before():
    wing = wide_wing()
    with pytest.raises(hs.InvalidDefinition) as caught:
        declared_junctions([wing, high_strut(wing)])
    assert str(caught.value).startswith(
        "strut 'strut': ends_on['last']: the last end is 0.15 m (0.375 x its chord) from the mean "
        "surface of foil 'wing', more than 0.05 x its chord (0.02 m); move the end onto 'wing' "
        "or do not declare it, declared at ")
    assert caught.value.data["field"] == "ends_on"


def test_a_stated_gap_gives_the_place_at_the_crossing():
    wing = wide_wing()
    junctions = declared_junctions([wing, high_strut(wing, {"last": 0.16})])
    (end,) = junctions.ends
    assert (end.part, end.end, end.other, end.declared) == ("strut", 1, "wing", True)
    assert end.eta == pytest.approx(0.65, abs=1e-9)          # y 0.3 m on a span from -1 to 1 m
    assert junctions.free == () and junctions.touches == ()


def test_a_stated_gap_that_is_too_short_is_refused_with_the_length_along_the_span():
    # Stop S1 (Denis 2026-12-21): the length is measured on the lattice nodes of the end row, so
    # the refusal comes from the mesh (before: from `declared_junctions`, with the first
    # crossing of the line of the end). Here each node needs 0.15 m.
    wing = wide_wing()
    parts = [wing, high_strut(wing, {"last": 0.14})]
    assert declared_junctions(parts).places("wing") == pytest.approx((0.65,), abs=1e-9)
    with pytest.raises(hs.InvalidDefinition, match="end_gap_m") as caught:
        hs.mesh_unchecked(hs.Craft("short", parts, body=BODY_PART), PLAN)
    assert str(caught.value).startswith(
        "strut 'strut': ends_on['last']: the last end is 0.15 m (0.375 x its chord) from the "
        "lattice of foil 'wing'; 13 of the 13 nodes of its end row are over that lattice, and the "
        "line along the span of each of them meets it not more than 0.15 m from the end, more "
        "than end_gap_m['last'] = 0.14 m; give end_gap_m['last'] above 0.15 m or move the end "
        "onto 'wing', declared at ")
    data = caught.value.data
    assert (data["field"], data["end"], data["part"], data["other"]) == (
        "end_gap_m", "last", "strut", "wing")
    assert data["distance_m"] == pytest.approx(0.15, abs=1e-9)
    assert data["along_span_m"] == pytest.approx(0.15, abs=1e-9)
    assert data["end_gap_m"] == 0.14


# Stop S1 (Denis 2026-12-21, design 6.3): the stated length must reach each node of the end row
# that is over the other part (its line along the span meets the other part). The made case:
# the wing of above with a twist of 0.1 rad (its trailing edge 0.05 m lower), so each of the
# 13 nodes of the end row of the strut (12 rings along the chord: x 0, -0.4 / 12, ... -0.4 m)
# needs 0.15 m + |x| tan(0.1).

TWIST_RAD = 0.1


def twisted_wing():
    return hs.Foil("wing", sections=tuple(hs.Section((0.0, y_m, 0.0), WING_CHORD, AF, TWIST_RAD)
                                          for y_m in (-1.0, 1.0)))


def aft_strut(on, end_gap_m, x_m=0.0):
    """`high_strut` with its leading edge at `x_m`."""
    return hs.Strut("strut", sections=(hs.Section((x_m, 0.3, -0.65), STRUT_CHORD, AF),
                                       hs.Section((x_m, 0.3, -0.15), STRUT_CHORD, AF)),
                    ends_on={"last": on}, end_gap_m=end_gap_m)


def wing_distances(made, part="strut"):
    """The distance of each node of the end row of `part` to the lattice of the wing."""
    surface = grid_triangles(np.asarray(made.lattices["wing"].nodes))[0]
    return point_triangle_distances(np.asarray(made.lattices[part].nodes[-1]), surface)[1].min(axis=1)


def test_a_stated_gap_that_reaches_only_the_first_node_is_refused_with_the_length_of_each_node():
    wing = twisted_wing()
    first, full = 0.15, 0.15 + STRUT_CHORD * math.tan(TWIST_RAD)      # 0.15 and 0.1901 m
    parts = [wing, aft_strut(wing, {"last": 0.17})]                   # between the two
    assert len(declared_junctions(parts).ends) == 1                   # the first crossing is reached
    with pytest.raises(hs.InvalidDefinition, match="end_gap_m") as caught:
        hs.mesh_unchecked(hs.Craft("twisted", parts, body=BODY_PART), PLAN)
    text = str(caught.value)
    assert "13 of the 13 nodes of its end row are over that lattice" in text
    assert f"give end_gap_m['last'] above {full:.4g} m" in text
    assert f"above {first:.4g} m" not in text and f"not more than {full:.4g} m" in text
    assert caught.value.data["along_span_m"] == pytest.approx(full, abs=1e-9)
    assert caught.value.data["end_gap_m"] == 0.17
    made = hs.mesh_unchecked(hs.Craft("twisted", [wing, aft_strut(wing, {"last": 0.20})],
                                      body=BODY_PART), PLAN)
    (record,) = made.junctions
    assert (record.part, record.end, record.other) == ("strut", 1, "wing")
    assert record.moved_m == pytest.approx(full, abs=1e-9)
    assert wing_distances(made).max() <= 1e-12                        # each node on the wing
    line = np.asarray(made.lattices["wing"].nodes[record.line])       # and on its node line
    foot = np.asarray(made.lattices["strut"].nodes[-1])
    assert point_segment_distances(foot, line[:-1], line[1:]).min(axis=1).max() <= 1e-12
    assert made.junction_notes == ()


def test_a_foot_with_nodes_aft_of_the_other_part_needs_a_length_for_the_nodes_over_it_only():
    # The strut leading edge at x -0.32 m: the first 6 of its 13 end-row nodes (x -0.32 to
    # -0.4867 m) are over the wing (trailing edge at x -0.5 m), the 7 nodes from x -0.52 m aft are
    # not. The nodes over the wing need from 0.1821 m to 0.15 m + 0.4867 tan(0.1) = 0.1988 m:
    # 0.19 m is refused with 0.1988 m, 0.20 m loads.
    wing = twisted_wing()
    full = 0.15 + (0.32 + 0.4 * 5 / 12) * math.tan(TWIST_RAD)
    with pytest.raises(hs.InvalidDefinition, match="6 of the 13 nodes of its end row") as caught:
        hs.mesh_unchecked(hs.Craft("aft", [wing, aft_strut(wing, {"last": 0.19}, -0.32)],
                                   body=BODY_PART), PLAN)
    assert caught.value.data["along_span_m"] == pytest.approx(full, abs=1e-9)
    made = hs.mesh_unchecked(hs.Craft("aft", [wing, aft_strut(wing, {"last": 0.20}, -0.32)],
                                      body=BODY_PART), PLAN)
    (record,) = made.junctions
    assert record.moved_m == pytest.approx(full, abs=1e-9)
    distance = wing_distances(made)
    assert distance[:6].max() <= 1e-12 and distance[6:].min() > 0.01
    assert made.junction_notes == ()


def test_a_stated_end_whose_line_does_not_meet_the_other_part_is_refused():
    # The strut at y 1.2 m, 0.2 m outside the tip of the wing: its line along the span (z) does
    # not meet the wing at any length.
    wing = wide_wing()
    beside = hs.Strut("strut", sections=(hs.Section((0.0, 1.2, -0.65), STRUT_CHORD, AF),
                                         hs.Section((0.0, 1.2, -0.15), STRUT_CHORD, AF)),
                      ends_on={"last": wing}, end_gap_m={"last": 0.5})
    with pytest.raises(hs.InvalidDefinition) as caught:
        declared_junctions([wing, beside])
    assert str(caught.value).startswith(
        "strut 'strut': ends_on['last']: the last end is 0.25 m (0.625 x its chord) from the mean "
        "surface of foil 'wing'; its line along the span does not meet that surface; move the end "
        "onto 'wing' or do not declare it, declared at ")
    assert caught.value.data["field"] == "end_gap_m"
    assert caught.value.data["along_span_m"] is None


def test_a_near_break_is_the_place_of_a_continued_end():
    # A station of the wing at y 0.31 m, 0.01 m from the crossing (< 0.02 m): the place is that
    # station, and the wing gets no second hard point at the crossing.
    wing = wide_wing(y=(-1.0, 0.31, 1.0))
    station = float(wing.shape.stations[1])
    assert station == pytest.approx(0.655, abs=1e-12)
    parts = [wing, high_strut(wing, {"last": 0.16})]
    assert declared_junctions(parts).places("wing") == (station,)
    made = hs.mesh_unchecked(hs.Craft("near", parts, body=BODY_PART), PLAN)
    (record,) = made.junctions
    assert made.of(wing).eta[record.line] == station
    assert not np.any(np.abs(made.of(wing).eta - 0.65) <= 1e-9)
    assert record.moved_m == pytest.approx(math.hypot(0.15, 0.01), abs=1e-9)
    assert made.junction_notes == ()


def test_a_far_break_is_not_the_place_of_a_continued_end():
    # A station of the wing at y 0.40 m, 0.10 m from the crossing: inside the stated 0.16 m, but
    # outside the limit of the place (0.02 m). The place is the crossing.
    wing = wide_wing(y=(-1.0, 0.4, 1.0))
    parts = [wing, high_strut(wing, {"last": 0.16})]
    (place,) = declared_junctions(parts).places("wing")
    assert place == pytest.approx(0.65, abs=1e-9)
    made = hs.mesh_unchecked(hs.Craft("far", parts, body=BODY_PART), PLAN)
    (record,) = made.junctions
    assert record.part == "strut" and record.other == "wing"
    assert made.of(wing).eta[record.line] == place                 # the node line at the crossing
    assert record.moved_m == pytest.approx(0.15, abs=1e-9)
    assert made.junction_notes == ()


POC_AFT = Path(__file__).resolve().parents[2] / "vessels" / "poc" / "assets" / "aft_260706.foil"
POC_FRONT = POC_AFT.parent / "260723_elliptic_front_C.foil"
GOMBOC_AXES = hs.Axes(forward="+x", starboard="-y", down="-z")
POC_SOLVE = hs.Solve(dt_s=0.01, reference_speed_ms=12.861, speed_range_ms=(7.717, 18.006))


def test_the_real_rudder_stands_on_the_centre_joint_of_the_elevator():
    # The POC aft file (Gomboc 4be11b2): the rudder ends 0.0486 m from the elevator (design 4.1,
    # item 4), more than 0.05 x its end chord (0.0183 m). Continued along its span it crosses the
    # elevator between its two halves, about 6e-6 m from the centre joint: the joint is the place
    # (design 6.3), and the elevator gets no second hard point.
    file = hs.FoilFile(POC_AFT, at_m=(0, 0, 0))
    elevator = file.foil("elevator", ("AftElevatorPort", "AftElevatorStbd"),
                         joint_gap_m=2e-5, joint_angle_deg=0.05)
    rudder = file.strut("rudder", "AftStrut", ends_on={"last": elevator},
                        end_gap_m={"last": 0.06})
    (joint,) = elevator.shape.breaks
    junctions = declared_junctions([elevator, rudder])
    (end,) = junctions.ends
    assert (end.part, end.end, end.other) == ("rudder", 1, "elevator")
    assert end.eta == joint.eta
    assert junctions.places("elevator") in ((), (joint.eta,))
    made = hs.mesh_unchecked(hs.Craft("poc_aft", [elevator, rudder], body=BODY_PART), PLAN)
    (record,) = [item for item in made.junctions if item.part == "rudder"]
    assert record.other == "elevator" and record.end == 1
    assert record.moved_m == pytest.approx(0.050, abs=0.003)
    assert made.of(elevator).eta[record.line] == joint.eta
    assert np.count_nonzero(np.abs(made.of(elevator).eta - joint.eta) <= 1e-3) == 1
    assert made.junction_notes == ()


def test_the_real_rudder_has_one_foot_node_over_the_elevator_and_loads_as_before():
    # Stop S1: the 4 aft nodes of the rudder foot are aft of the elevator trailing edge (their
    # lines along the span do not meet it): they ask for no length. The leading node needs
    # less than 0.06 m. The place of the file and the solve of design 6.5.
    file = hs.FoilFile(POC_AFT, at_m=(0.563, 2.8615005, 0.472))
    elevator = file.foil("elevator", ("AftElevatorPort", "AftElevatorStbd"),
                         joint_gap_m=2e-5, joint_angle_deg=0.05)
    rudder = file.strut("rudder", "AftStrut", ends_on={"last": elevator},
                        end_gap_m={"last": 0.06})
    made = hs.mesh_unchecked(hs.Craft("poc_aft", [elevator, rudder], axes=GOMBOC_AXES,
                                      body=BODY_PART), POC_SOLVE)
    (record,) = made.junctions
    assert (record.part, record.other, record.line) == ("rudder", "elevator", 8)
    assert record.moved_m == pytest.approx(0.0498, abs=1e-4)
    surface = grid_triangles(np.asarray(made.lattices["elevator"].nodes))[0]
    foot = np.asarray(made.lattices["rudder"].nodes[-1])
    distance = point_triangle_distances(foot, surface)[1].min(axis=1)
    assert foot.shape[0] == 5 and distance[0] <= 1e-9 and distance[1:].min() > 0.05
    assert made.junction_notes == ()


# The real front file (Gomboc 4be11b2, file C) as in design 6.5. Only 2 of the 7 nodes of the
# end row of each front strut are over the wing chord; at 5 degrees the first one needs
# 0.1755 m and the second 0.2011 m (lattice nodes; on the 17 points of the definition line
# 0.1754 m and 0.2023 m: the lattice decides).


def poc_front(incidence_deg, end_gap_m):
    file = hs.FoilFile(POC_FRONT, at_m=(6.285, 2.78381935, 0.075))
    flaps = tuple(hs.Flap(f"flap_{side.lower()}", limits_deg=(-9, 15),
                          elements=(f"WingIB{side}", f"WingOB{side}")) for side in ("Port", "Stbd"))
    wing = file.foil("wing", ("WingOBPort", "WingIBPort", "WingIBStbd", "WingOBStbd"),
                     incidence_deg=incidence_deg, flaps=flaps, joint_gap_m=1e-3)
    struts = [file.strut(f"strut_{side.lower()}", f"Strut{side}", ends_on={"last": wing},
                         end_gap_m={"last": end_gap_m}) for side in ("Port", "Stbd")]
    return hs.Craft("poc_front", [wing, *struts], axes=GOMBOC_AXES, body=BODY_PART)


def test_the_real_front_strut_with_0_16_m_at_5_degrees_is_refused_with_the_length_of_each_node():
    with pytest.raises(hs.InvalidDefinition, match="end_gap_m") as caught:
        hs.mesh_unchecked(poc_front(5.0, 0.16), POC_SOLVE)
    text = str(caught.value)
    assert "2 of the 7 nodes of its end row are over that lattice" in text
    assert caught.value.data["along_span_m"] == pytest.approx(0.2011, abs=1e-3)
    assert f"give end_gap_m['last'] above {caught.value.data['along_span_m']:.4g} m" in text


@pytest.mark.parametrize("incidence_deg", [-5.0, 0.0, 2.0, 5.0])
def test_the_real_front_struts_with_0_21_m_have_each_node_over_the_wing_on_it(incidence_deg):
    made = hs.mesh_unchecked(poc_front(incidence_deg, 0.21), POC_SOLVE)
    assert sorted((j.part, j.other) for j in made.junctions) == [
        ("strut_port", "wing"), ("strut_stbd", "wing")]
    assert made.junction_notes == ()
    for part in ("strut_port", "strut_stbd"):
        distance = wing_distances(made, part)
        assert distance.shape == (7,), distance
        on = distance <= 1e-6
        assert np.count_nonzero(on) == 2 and distance[~on].min() > 0.05, (part, distance)


# The place of a continued end (Denis 2026-12-21, stop S2; design 6.3, "The crossing of a
# continued end, exactly"). The made case: a wing with incidence (a constant twist) and sweep
# (chord 0.2 m, leading edges at y -5, 0 and 5 m, x -0.1 |y|, z 0), and a canted strut (chord
# 0.4 m, leading edge at x 0.06 m, last end 0.15 m above the wing at |y| 0.3 m, root 0.3 m
# farther out at z -0.65 m). The line along the span of each chord point of the end meets the
# wing at a different y (the wing has incidence, the strut has cant): the continued end crosses
# several station lines of the wing. The first 4 chord points are forward of the wing leading
# edge and the points aft of x -0.22 m are aft of its trailing edge: only a part of the points
# is over the wing. The points forward of the wing take the move of the foremost point over it,
# and the sweep puts the station nearest to them away from the station under that point. No own
# station of the wing is near.

STATED_WING_CHORD = 0.2
STATED_HALF_SPAN = 5.0
SWEEP = 0.1
X = np.linspace(0.0, 1.0, 17)  # the points of a station line (`junctions._CHORD_POINTS`)


def stated_wing(incidence_deg, extra_y=()):
    """The wing of the made case; `extra_y` adds sections on the straight line of the leading
    edge of a half (the surface does not change, the own stations do)."""
    ys = sorted((-STATED_HALF_SPAN, *extra_y, 0.0, STATED_HALF_SPAN))
    return hs.Foil("wing", sections=tuple(
        hs.Section((-SWEEP * abs(y_m), y_m, 0.0), STATED_WING_CHORD, AF,
                   math.radians(incidence_deg))
        for y_m in ys))


def canted_strut(name, side, on):
    """The canted strut of the made case on the `side` (-1 port, +1 starboard) of `on`."""
    return hs.Strut(name, sections=(hs.Section((0.06, side * 0.6, -0.65), STRUT_CHORD, AF),
                                    hs.Section((0.06, side * 0.3, -0.15), STRUT_CHORD, AF)),
                    ends_on={"last": on}, end_gap_m={"last": 0.3})


def over_points(strut, wing):
    """An independent measure: for each chord point of the last end line of `strut` (on the
    port half of the made wing), the crossing of its line along the span (from the first
    station) with the plane of the port half of `wing`, and whether the crossing is over the
    chord of the wing. The measure is at any length: the stated length of the strut is not in
    it."""
    root, tip = strut.shape.mean_surface([0.0, 1.0], X)[0]
    le0, le1 = wing.shape.mean_surface([0.0, 0.5], [0.0])[0][:, 0]
    te0 = wing.shape.mean_surface([0.0], [1.0])[0][0, 0]
    normal = np.cross(le1 - le0, te0 - le0)
    normal /= np.linalg.norm(normal)
    along = tip - root
    t = ((le0 - tip) @ normal) / (along @ normal)
    crossing = tip + t[:, None] * along
    le = le0 + np.outer((crossing[:, 1] - le0[1]) / (le1[1] - le0[1]), le1 - le0)
    chord = te0 - le0
    fraction = np.sum((crossing - le) * chord, axis=1) / (chord @ chord)
    return crossing, (fraction >= 0.0) & (fraction <= 1.0)


def eta_of(point):
    """The `eta` of the station line of the made wing through `point` (the two halves of the
    leading-edge line have the same length, and each is straight)."""
    return (point[1] + STATED_HALF_SPAN) / (2.0 * STATED_HALF_SPAN)


def test_the_place_of_a_continued_end_is_under_its_foremost_point_on_the_other_part():
    wing = stated_wing(5.0)
    strut = canted_strut("strut", -1.0, wing)
    crossing, over = over_points(strut, wing)
    first = int(np.flatnonzero(over)[0])
    assert first == 4 and 1 < np.count_nonzero(over) < X.size        # a part of the points
    place = eta_of(crossing[first])
    line = wing.shape.mean_surface([place], X)[0][0]
    assert point_segment_distances(crossing[first:first + 1], line[:-1], line[1:]).min() < 1e-9
    # The stations under the next points are not the place: the test sees the foremost point.
    assert abs(eta_of(crossing[first + 1]) - place) > 5e-5
    (end,) = declared_junctions([wing, strut]).ends
    assert abs(end.eta - place) <= 1e-6
    assert min(abs(end.eta - value) for value in wing.shape.stations) > 0.01


@pytest.mark.parametrize("incidence_deg", [-6.0, 2.0, 5.0, 8.0])
def test_the_places_of_a_mirror_pair_of_continued_ends_are_a_mirror(incidence_deg):
    # The wing gets one more section on the line of its leading edge at y -0.16 m, on the port
    # side only: its surface is its own mirror, but its own stations (the samples of the search)
    # are not. On this wing with no extra section, the search over all the points of the end
    # (before the rule) gave a mirror at these incidences (at most 1.1e-16 in `eta`, measured in
    # Task 7a); with the extra section it gave places 2.1 to 10.6 mm off a mirror.
    wing = stated_wing(incidence_deg, extra_y=(-0.16,))
    parts = [wing, canted_strut("port", -1.0, wing), canted_strut("stbd", 1.0, wing)]
    places = {end.part: end.eta for end in declared_junctions(parts).ends}
    assert abs(places["port"] + places["stbd"] - 1.0) <= 1e-9
    made = hs.mesh_unchecked(hs.Craft("pair", parts, body=BODY_PART), PLAN)
    records = {item.part: item for item in made.junctions}
    assert sorted(records) == ["port", "stbd"]
    # The welded node line of the wing is the line at the place of `declared_junctions` (the
    # lattice merges hard points nearer than `SAME_ETA`).
    for name, record in records.items():
        assert abs(made.lattices["wing"].eta[record.line] - places[name]) <= SAME_ETA
    nodes = np.asarray(made.lattices["wing"].nodes)
    port, stbd = nodes[records["port"].line], nodes[records["stbd"].line]
    assert np.abs(port[:, 1] + stbd[:, 1]).max() <= 1e-9
    assert abs(records["port"].moved_m - records["stbd"].moved_m) <= 1e-9
    assert made.junction_notes == ()


@pytest.mark.parametrize("incidence_deg", [-5.0, 0.0, 2.0, 5.0])
def test_the_real_front_struts_get_mirror_places_on_the_wing(incidence_deg):
    # Stop S2: with the search over all the points of the end, the wing leading edge at the two
    # places was 7.5 mm (0 degrees) and 7.7 mm (2 degrees) off a mirror. The file is a mirror to
    # 0.057 mm.
    craft = poc_front(incidence_deg, 0.21)
    made = hs.mesh_unchecked(craft, POC_SOLVE)
    records = {item.part: item for item in made.junctions}
    # The welded node line of the wing is the line at the place of `declared_junctions`, on the
    # shapes that the mesh reads (the lattice merges hard points nearer than `SAME_ETA`).
    parts = craft.lifting_parts()
    junctions = declared_junctions(parts, shapes={part.name: made.shape_of(part) for part in parts},
                                   tolerance=POC_SOLVE.loft_tolerance)
    places = {end.part: end.eta for end in junctions.ends if end.other == "wing"}
    assert sorted(places) == ["strut_port", "strut_stbd"]
    for name, place in places.items():
        assert abs(made.lattices["wing"].eta[records[name].line] - place) <= SAME_ETA
    nodes = np.asarray(made.lattices["wing"].nodes)
    port = nodes[records["strut_port"].line][0]                       # leading-edge node
    stbd = nodes[records["strut_stbd"].line][0]
    assert abs(port[1] + stbd[1]) < 1e-4, (port, stbd)
    assert abs(records["strut_port"].moved_m - records["strut_stbd"].moved_m) < 1e-4
