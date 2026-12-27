"""The commands, the angles and the height of the case `tip` of `scripts/ventilation_flights.py`.
The flights need FS2, a store and a GPU, so no test makes one."""

import math
from types import SimpleNamespace

import numpy as np
import pytest
from trim_craft import TABLES, coarse_boat_solve

import hydrosandbox as hs
from hydrosandbox.solver.surface import depth, pose_of
from scripts.ventilation_flights import (
    TIP_UNITS,
    TipTurn,
    angle_deg,
    ideal_bank,
    tip_case,
    tip_depth,
    tip_height,
)


def test_the_commands_of_the_turn_by_hand():
    tip = TipTurn()
    # tan(bank) = 7.5 x 0.34907 / 9.80665 = 0.26696: 14.947 deg, and 0.45 of it is 6.726 deg.
    assert math.degrees(ideal_bank(7.5, math.radians(20.0))) == pytest.approx(14.947, abs=1e-3)
    assert tip.commands(2.9) == {"speed": 7.5, "turn_rate": 0.0, "roll": 0.0}
    assert tip.commands(5.5)["turn_rate"] == pytest.approx(math.radians(10.0))
    for now in (8.0, 12.99):
        got = tip.commands(now)
        assert got["speed"] == 7.5 and got["turn_rate"] == pytest.approx(math.radians(20.0))
        assert math.degrees(got["roll"]) == pytest.approx(6.726, abs=1e-3)
    assert tip.commands(13.0) == {"speed": 6.0, "turn_rate": 0.0, "roll": 0.0}


def test_the_angle_of_a_unit_from_its_ratios():
    # air, load, start_ratio, stay_ratio, reach. A strut at 7.5 m/s has the limit 21 deg.
    assert angle_deg([0.0, 0.1, 0.5, 9.0, 0.0], 0.1, 7.5, True) == pytest.approx(10.5)
    # A foil half: 10 / Fr_c deg, Fr_c = 7.5 / sqrt(9.80665 x 0.1) = 7.5735.
    assert angle_deg([1.0, 0.1, 9.0, 2.0, 0.0], 0.1, 7.5, False) == pytest.approx(2.6408, abs=1e-4)


def test_the_start_and_the_hold_move_the_end_of_the_turn():
    tip = TipTurn(air_s=8.6, after_s=8.0)
    assert tip.commands(16.59)["turn_rate"] == pytest.approx(math.radians(20.0))
    assert tip.commands(16.6) == {"speed": 6.0, "turn_rate": 0.0, "roll": 0.0}
    assert set(TipTurn(turn_deg_s=0.0).commands(9.0).values()) == {7.5, 0.0}


def test_the_speed_falls_in_the_turn_and_the_bank_is_that_of_the_speed():
    tip = TipTurn(after_s=12.0, slow_s=11.0, slow_to_ms=5.0)
    assert tip.commands(10.99) == TipTurn(after_s=12.0).commands(10.99)
    # 0.5 m/s2: 6.5 m/s after 2 s, 5 m/s after 5 s, and no less.
    assert [tip.commands(t)["speed"] for t in (13.0, 16.0, 22.9)] == pytest.approx([6.5, 5.0, 5.0])
    rate = math.radians(20.0)
    assert tip.commands(22.9) == pytest.approx(
        {"speed": 5.0, "turn_rate": rate, "roll": 0.45 * ideal_bank(5.0, rate)})
    # The end of the turn does not make the boat faster again.
    assert tip.commands(23.0) == {"speed": 5.0, "turn_rate": 0.0, "roll": 0.0}
    assert tip_case(tip, False, ()) == "tip20-hold12-slow11-to5-no-air"


def test_the_name_of_a_flight_has_only_what_is_not_the_default():
    outer = TIP_UNITS[:1]
    assert tip_case(TipTurn(), False, outer) == "tip20"
    assert tip_case(TipTurn(), True, TIP_UNITS) == "tip20-ballast-rudder"
    assert tip_case(TipTurn(turn_deg_s=0.0), False, ()) == "tip0-no-air"
    both = ("elevator_port port half", "elevator_port starboard half")
    assert tip_case(TipTurn(height_m=0.28, air_s=8.595, after_s=8.0), True, both) == (
        "tip20-0.28-start8.595-hold8-ballast-elevator_port_port_half-elevator_port_starboard_half")


def test_at_the_tip_height_the_depth_of_the_tip_is_0():
    """A foil with the names of the MiniPOC. The places come from the mesh, not from the rule."""
    wing = hs.reference_boat().part("front_foil", hs.Foil).sections[0].airfoil
    parts = [hs.Foil("elevator_port", tuple(hs.Section((-0.3, y, 0.5), 0.1, wing)
                                            for y in (-0.4, 0.4))),
             hs.Strut("rudder_port", tuple(hs.Section((-0.3, 0.0, z), 0.1, wing)
                                           for z in (-0.2, 0.45)))]
    craft = hs.Craft("tip", axes=hs.Axes.BODY, parts=parts,
                     body=hs.Body(10.0, cg_m=(0.0, 0.0, 0.0), gyradius_m=(0.5, 0.5, 0.5)))
    solve = coarse_boat_solve("image").with_(
        parts={part.name: hs.PartMesh(2, least_strips=4, max_ring_aspect=20.0) for part in parts},
        engine="reference", ventilation="on", tables=hs.read_section_tables(TABLES / "boat"))
    sim = hs.build(craft, hs.mesh(craft, solve), solve)
    fixed = SimpleNamespace(layout=sim.layout, _air=sim._air, state=lambda _trim: {})
    point = (0.8, 0.0, -0.1)
    run = SimpleNamespace(simulator=fixed, trim=None, controller_point_m=point)
    roll, pitch = math.radians(6.7), math.radians(-2.9)
    height = tip_height(run, roll, pitch)
    # The body height that puts the controller point `height` above the water.
    pose = pose_of(height + float(depth(pose_of(0.0, roll, pitch), point)), roll, pitch)
    assert -float(depth(pose, point)) == pytest.approx(height)
    assert tip_depth(fixed, {}, pose) == pytest.approx(0.0, abs=1e-12)
    foil = np.asarray(sim.layout.strip_part)[sim.layout.ring_strip] == 0
    assert sim.layout.part_names[0] == "elevator_port"
    lead = np.asarray(sim.layout.corners)[foil & (sim.layout.ring_chord_index == 0)]
    assert depth(pose, lead).min() == pytest.approx(0.0, abs=2e-3)
