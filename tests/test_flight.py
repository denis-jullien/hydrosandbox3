# tests/test_flight.py
import pytest

import hydrosandbox as hs

EXPECTED = [  # copied from fcs_poc_pycontrol/core/flight.py: name, size, unit
    ("position", 3, "m"), ("q", 4, None), ("nu", 6, None), ("height", 1, "m"), ("down", 1, "m"),
    ("roll", 1, "rad"), ("pitch", 1, "rad"), ("surge", 1, "m/s"), ("sway", 1, "m/s"),
    ("heave", 1, "m/s"), ("roll_rate", 1, "rad/s"), ("pitch_rate", 1, "rad/s"),
    ("yaw_rate", 1, "rad/s"), ("turn_rate", 1, "rad/s"), ("climb_rate", 1, "m/s"),
    ("speed", 1, "m/s"),
]

def test_flight_quantities_match_the_contract():
    assert [(q.name, q.size, q.unit) for q in hs.flight] == EXPECTED
    assert hs.flight.height.name == "height"

def test_flight_contract_against_pycontrol_when_installed():
    fpc = pytest.importorskip("fcs_poc_pycontrol")
    ours = {q.name: (q.size, q.unit) for q in hs.flight}
    theirs = {q.name: (q.size, q.unit) for q in fpc.flight}
    assert ours == theirs
