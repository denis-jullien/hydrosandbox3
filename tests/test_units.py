# tests/test_units.py
import pytest

from hydrosandbox.errors import LooksLikeDegrees
from hydrosandbox.units import angle_rad, show_angle


def test_angle_guard():
    assert angle_rad(0.26, "twist_rad") == 0.26
    with pytest.raises(LooksLikeDegrees, match=r"twist_rad=5 looks like degrees \(5 rad = 286 deg\)"):
        angle_rad(5, "twist_rad")

def test_show_angle():
    assert show_angle(-0.021) == "-0.0210 rad (-1.20 deg)"
