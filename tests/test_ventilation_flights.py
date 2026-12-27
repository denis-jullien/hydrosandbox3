"""The commands and the angles of the case `tip` of `scripts/ventilation_flights.py`. The flights
need FS2, a store and a GPU, so no test makes one."""

import math

import pytest

from scripts.ventilation_flights import TipTurn, angle_deg, ideal_bank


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
