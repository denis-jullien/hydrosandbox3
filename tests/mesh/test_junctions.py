# tests/mesh/test_junctions.py
# Design 6.3: the junctions are declared. A foil or a strut says on which part an end stands
# (`ends_on`); the mesh finds the place on the other part (`declared_junctions`), and that place is
# a hard point of the other part. A joined end gets no free tip width (design 19.17, rule A).
import math
import warnings
from pathlib import Path

import numpy as np
import pytest
from helpers import BODY_PART, tee

import hydrosandbox as hs
from hydrosandbox.definition.shape import Corner
from hydrosandbox.definition.typed_shape import TypedShape
from hydrosandbox.mesh.junctions import JUNCTION_FRACTION, declared_junctions

ROOT = Path(__file__).resolve().parents[2]
AF = hs.Airfoil.naca4("0012")
CHORD = 0.12
PLAN = hs.Solve(dt_s=0.005, reference_speed_ms=6.0, speed_range_ms=(4.0, 10.0))


def saved(craft):
    return hs.Project.load(ROOT / "vessels" / craft / "project").craft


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
