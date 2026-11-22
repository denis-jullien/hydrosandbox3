# tests/mesh/test_junctions.py
from pathlib import Path

import pytest

import hydrosandbox as hs
from hydrosandbox.mesh.junctions import JUNCTION_FRACTION, junction_stations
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
