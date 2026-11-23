# tests/mesh/test_junctions.py
from pathlib import Path
from typing import NamedTuple

import pytest
from helpers import BODY_PART, tee

import hydrosandbox as hs
from hydrosandbox.mesh.junctions import JUNCTION_FRACTION, junction_ends, junction_stations
from hydrosandbox.mesh.plan import station_eta

ROOT = Path(__file__).resolve().parents[2]
AF = hs.Airfoil.naca4("0012")
CHORD = 0.12


def saved(craft):
    return hs.Project.load(ROOT / "vessels" / craft / "project").vessel


def flat_foil(name="f", y=(-0.4, 0.0, 0.4)):
    return hs.Foil(name, sections=tuple(hs.Section((0.0, y_m, 0.45), CHORD, AF) for y_m in y))


def strut(name="s", y=0.0, z=(0.0, 0.45)):
    return hs.Strut(name, sections=tuple(hs.Section((0.0, y, z_m), CHORD, AF) for z_m in z))


def test_reference_boat_has_a_station_on_each_foil_at_its_strut():
    found = junction_stations(hs.reference_boat().lifting_parts())
    assert found == {"front_foil": (0.5,), "front_strut": (), "elevator": (0.5,), "rudder": ()}


def test_minipoc_front_foil_has_a_station_at_each_strut_and_each_elevator_at_its_rudder():
    parts = saved("minipoc").lifting_parts()
    found = junction_stations(parts)
    front = next(part for part in parts if part.name == "front_foil")
    assert found["front_foil"] == tuple(float(value) for value in station_eta(front)[[1, 3]])
    assert found["front_foil"] == pytest.approx((0.2656, 0.7344), abs=5e-5)
    for name in ("elevator_port", "elevator_stbd"):                # 0.5 to round-off of the import
        assert found[name] == pytest.approx((0.5,), abs=1e-12), name
    for name in ("front_strut_port", "front_strut_stbd", "rudder_port", "rudder_stbd"):
        assert found[name] == (), name
    assert list(found) == [part.name for part in parts]


def test_kitefoil_has_no_junction_station():
    parts = saved("kitefoil").lifting_parts()
    assert junction_stations(parts) == {part.name: () for part in parts}


def test_a_strut_foot_near_a_foil_section_makes_a_station_and_a_foot_farther_away_does_not():
    assert JUNCTION_FRACTION == 0.05
    near = junction_stations([flat_foil(), strut(y=0.04 * CHORD)])
    assert near == {"f": (0.5,), "s": ()}
    far = junction_stations([flat_foil(), strut(y=0.06 * CHORD)])
    assert far == {"f": (), "s": ()}


def test_two_foils_whose_end_sections_meet_get_no_station():
    port = flat_foil("port", y=(-0.4, -0.2, 0.0))
    stbd = flat_foil("stbd", y=(0.0, 0.2, 0.4))
    assert junction_stations([port, stbd]) == {"port": (), "stbd": ()}


def test_a_cross_junction_gives_a_station_to_each_part():
    found = junction_stations([flat_foil(), strut(z=(0.0, 0.45, 0.6))])
    assert found["f"] == (0.5,)
    assert found["s"] == pytest.approx((0.75,), abs=1e-12)


def test_one_part_has_no_station_and_no_part_gives_an_empty_map():
    assert junction_stations([flat_foil()]) == {"f": ()}
    assert junction_stations([]) == {}
    on_foil = junction_stations([flat_foil(), strut()])["f"]
    assert on_foil == (0.5,) and all(type(value) is float for value in on_foil)


# Design 19.17, rule A: an end of a part is a junction end when its end section station touches
# the mean surface of another lifting part (`JUNCTION_FRACTION` x the chord of the end section).


def test_the_foot_of_a_strut_on_a_foil_is_a_junction_end_and_its_top_is_not():
    found = junction_ends(hs.reference_boat().lifting_parts())
    assert found == {"front_foil": (False, False), "front_strut": (False, True),
                     "elevator": (False, False), "rudder": (False, True)}


def test_the_ends_of_the_saved_craft():
    parts = saved("minipoc").lifting_parts()
    found = junction_ends(parts)
    assert list(found) == [part.name for part in parts]
    for name in ("front_strut_port", "front_strut_stbd", "rudder_port", "rudder_stbd"):
        assert found[name] == (False, True), name
    for name in ("front_foil", "elevator_port", "elevator_stbd"):
        assert found[name] == (False, False), name
    parts = saved("kitefoil").lifting_parts()                    # the mast foot is 44 mm from the wing
    assert junction_ends(parts) == {part.name: (False, False) for part in parts}


def test_a_foot_on_a_foil_with_no_section_there_is_a_junction_end():
    # The foil has its two end sections only: the foot is on the mean surface between them.
    vessel, mesh = tee(0.002, middle_section=False)
    parts = vessel.lifting_parts()
    assert junction_ends(parts)["strut"] == (False, True)
    assert junction_stations(parts)["foil"] == ()
    strut = mesh.of(vessel.parts.strut)
    assert strut.eta[0] > 0.0 and strut.eta[-1] == 1.0          # the foot keeps its place
    rows = {g.part: g for g in mesh.report.results if g.name == "junction_clearance"}
    assert list(rows) == ["foil", "strut"]
    # The row of the strut: the gate sees the foot as with a foil section at the strut.
    _, with_section = tee(0.002)
    before = next(g for g in with_section.report.results
                  if g.name == "junction_clearance" and g.part == "strut")
    assert rows["strut"].passed and "ring edge of foil" in rows["strut"].message
    assert rows["strut"].value == pytest.approx(before.value, rel=1e-12)
    assert rows["strut"].value < 2.0                             # about one ring chord from the foil


def test_an_end_farther_than_the_fraction_of_its_chord_is_free():
    assert JUNCTION_FRACTION == 0.05                             # limit 0.05 x 0.1 m = 5 mm
    far, _ = tee(0.006)
    assert junction_ends(far.lifting_parts()) == {"foil": (False, False), "strut": (False, False)}
    near, _ = tee(0.004)
    assert junction_ends(near.lifting_parts()) == {"foil": (False, False), "strut": (False, True)}


class _StrutBetweenTwoFoils(NamedTuple):
    body: hs.RigidBody
    top: hs.Foil
    bottom: hs.Foil
    strut: hs.Strut


def test_a_strut_between_two_foils_has_two_junction_ends():
    # The strut goes from the foil at z = 0 to the foil at z = 0.45 m: its two ends are junction
    # ends, so it has no free tip width (eta 0 and 1) and gets `least_strips` 8 (rule B).
    bottom = flat_foil("bottom")                                 # at z = 0.45 m
    top = hs.Foil("top", sections=tuple(hs.Section((0.0, y_m, 0.0), CHORD, AF)
                                        for y_m in (-0.4, 0.0, 0.4)))
    vessel = hs.Vessel("two_foils", _StrutBetweenTwoFoils(BODY_PART, top, bottom, strut()))
    ends = junction_ends(vessel.lifting_parts())
    assert ends == {"top": (False, False), "bottom": (False, False), "s": (True, True)}
    plan = hs.MeshPlan.for_vessel(vessel, dt_s=0.005, reference_speed_ms=6.0,
                                  speed_range_ms=(4.0, 10.0))
    lat = hs.mesh_unchecked(vessel, plan).of(vessel.parts.strut)
    assert lat.eta[0] == 0.0 and lat.eta[-1] == 1.0
    assert lat.eta.size - 1 == 8


def test_a_part_alone_has_two_free_ends():
    assert junction_ends([flat_foil()]) == {"f": (False, False)}
    assert junction_ends([strut()]) == {"s": (False, False)}
    assert junction_ends([]) == {}
