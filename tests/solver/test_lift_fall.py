"""The small parts of `scripts/lift_fall.py`. No simulator and no XFOIL here."""

import importlib.util
import math
from pathlib import Path

import numpy as np
import pytest

SCRIPT = Path(__file__).parents[2] / "scripts" / "lift_fall.py"
spec = importlib.util.spec_from_file_location("lift_fall", SCRIPT)
assert spec is not None and spec.loader is not None
lift_fall = importlib.util.module_from_spec(spec)
spec.loader.exec_module(lift_fall)


def test_the_crossing_is_the_first_one_on_a_line_between_two_nodes():
    flap = np.array([0.0, 2.0, 4.0, 6.0])
    assert lift_fall.crossing(flap, np.array([-0.3, -0.1, 0.1, -0.1])) == pytest.approx(3.0)
    assert lift_fall.crossing(flap, np.array([0.1, 0.2, 0.3, 0.4])) == 0.0
    assert math.isnan(lift_fall.crossing(flap, np.array([-0.3, -0.2, -0.1, -0.05])))


def test_half_of_the_area_is_weighted_with_the_strips():
    over = np.array([0.5, 0.2, -0.1])
    assert lift_fall.half_area(over, np.array([1.0, 1.0, 1.0])) == 0.2
    assert lift_fall.half_area(over, np.array([1.0, 1.0, 8.0])) == -0.1
    # a strip with no solution counts as not cavitating
    assert lift_fall.half_area(np.array([-np.inf, 0.2, -np.inf]), np.ones(3)) == -np.inf
