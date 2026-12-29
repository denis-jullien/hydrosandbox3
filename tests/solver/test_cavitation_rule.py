"""The test of one rule for the forces in cavitation `scripts/cavitation_rule.py` (mark `tables`).
Only the last test runs XFOIL (4 s with 8 processes).

Run: `pixi run -e tables pytest -q -m tables tests/solver/test_cavitation_rule.py`.
"""

import importlib.util
import sys
from pathlib import Path

import numpy as np
import pytest

from hydrosandbox.sim.cavitation_loss import CURVES, X

pytestmark = pytest.mark.tables

SCRIPT = Path(__file__).parents[2] / "scripts" / "cavitation_rule.py"


@pytest.fixture(scope="module")
def script():
    pytest.importorskip("aerosandbox")
    sys.path[:0] = [str(SCRIPT.parent), str(SCRIPT.parents[1] / "cfd")]
    spec = importlib.util.spec_from_file_location("cavitation_rule", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules["cavitation_rule"] = module  # a dataclass looks for its module there
    spec.loader.exec_module(module)
    return module


def _case(script, section, part, ref=0.5, low_k=0.0):
    k = np.array([2.0, 1.0, 0.5])
    part = np.array(part)
    return script.Case(section, 0.0, 0.0, 1e6, k, 0.5 * part, 0.01 + 0.1 * k * (1.0 - part),
                       0.05 * (1.0 - part), {"L": ref}, low_k, 0.1)


def test_the_curve_is_the_mean_of_the_sections_not_of_the_cases(script):
    others = [_case(script, "a", (1.0, 1.0, 0.8)), _case(script, "a", (1.0, 1.0, 0.6)),
              _case(script, "b", (1.0, 1.0, 0.5))]
    value = script.curve(script.SHAPES["lift"], "L", others, np.array([9.0, 1.5, 1.0, 0.5]))
    assert value[:3] == pytest.approx([1.0, 0.5 * (0.85 + 0.75), 0.5 * (0.7 + 0.5)])
    assert np.isnan(value[3])  # below the lowest row of each case


def test_a_section_like_the_others_has_no_error(script):
    case, others = _case(script, "a", (1.0, 0.9, 0.6)), [_case(script, "b", (1.0, 0.9, 0.6))]
    for quantity, shape in script.SHAPES.items():
        error, limit = script.errors(
            case, quantity, script.curve(shape, "L", others, case.k / case.ref["L"]))
        assert error == pytest.approx(0.0, abs=1e-12)
        assert np.all(limit > 0.0)


def test_only_rows_with_an_effect_count(script):
    case = _case(script, "4412", (1.0, 1.0, 0.6))
    assert script.counted(case, np.ones(3)).tolist() == [False, False, True]
    assert script.counted(case, np.array([1.0, 0.9, 1.0])).tolist() == [False, True, True]
    assert script.counted(case, np.array([1.0, np.nan, 1.0])).tolist() == [False, True, True]
    lower = _case(script, "4412", (1.0, 1.0, 0.6), low_k=0.7)
    assert not script.counted(lower, np.ones(3)).any()


def test_the_height_of_a_flat_plate_is_the_height_of_its_nose(script):
    plate = np.array([[1.0, 0.0], [0.0, 0.0], [1.0, 0.0]])
    assert script.height(plate, 10.0) == pytest.approx(np.sin(np.radians(10.0)))


def test_the_fall_is_the_last_crossing(script):
    k, cl = np.array([2.0, 1.0, 0.5]), np.array([1.0, 1.05, 0.85])
    found = script.fall_k(k, cl)
    assert found == (pytest.approx(0.75), 0.5, 1.0)
    assert script.fall_k(k, np.array([1.0, 1.1, 1.0])) is None


def test_the_curves_of_the_what_if_loss_are_the_means_of_the_tests(script):
    """`sim.cavitation_loss.CURVES`: 0.001 at each `x` (check 3 of design
    2026-12-29-cavitation-what-if). The lift is not above 1. The drag and the moment are 0 at the
    last `x`, where the test has a small rest: a choice (`sim.cavitation_loss`)."""
    ready = script.filled_cases()[1]
    x = np.array(X)
    for section, curve in CURVES.items():
        lift = np.minimum(script.section_curve(ready, section, "lift", x), 1.0)
        assert curve.lift == pytest.approx(lift, abs=1e-3)
        for values, quantity in ((curve.drag, "drag D1"), (curve.moment, "moment")):
            assert values[:-1] == pytest.approx(
                script.section_curve(ready, "64A309", quantity, x[:-1]), abs=1e-3)
            assert values[-1] == 0.0
