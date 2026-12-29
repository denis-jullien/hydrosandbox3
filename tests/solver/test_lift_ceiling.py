"""The test of the lift ceiling `scripts/lift_ceiling.py` (mark `tables`). No run of XFOIL here.

Run: `pixi run -e tables pytest -q -m tables tests/solver/test_lift_ceiling.py`.
"""

import importlib.util
import math
import sys
from pathlib import Path

import numpy as np
import pytest

pytestmark = pytest.mark.tables

SCRIPT = Path(__file__).parents[2] / "scripts" / "lift_ceiling.py"


@pytest.fixture(scope="module")
def script():
    pytest.importorskip("aerosandbox")
    sys.path[:0] = [str(SCRIPT.parent), str(SCRIPT.parents[1] / "cfd")]
    spec = importlib.util.spec_from_file_location("lift_ceiling", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules["lift_ceiling"] = module  # a dataclass looks for its module there
    spec.loader.exec_module(module)
    return module


def _wet(script, low):
    cl = np.linspace(0.0, 1.0, 11)
    return script.Wet(cl, low(cl), cl, cl, cl, np.tile(cl, (4, 1)))


def test_the_ceiling_is_where_the_lift_is_k_plus_the_lower_side(script):
    # P = 0.4 L - 0.1 gives L = (K - 0.1) / 0.6
    wet = _wet(script, lambda cl: 0.4 * cl - 0.1)
    assert script.ceiling(wet, 0.4) == pytest.approx(0.5)
    assert script.ceiling(wet, 2.0) == math.inf  # higher than each lift of the wet flow
    assert math.isnan(script.ceiling(wet, 0.05))  # below the range: no result, not the wet lift


def test_the_fall_is_on_a_line_between_the_two_rows_of_the_test(script):
    case = script.Case("s", 0.0, 0.0, 1e6, 1.0, 2.0, ((1.0, 1.0), (0.5, 0.9), (0.3, 0.2)))
    assert script.fall_k(case) == pytest.approx((0.75, 0.5, 1.0))
    flat = script.Case("s", 0.0, 0.0, 1e6, 1.0, 2.0, ((1.0, 1.0), (0.5, 0.97)))
    assert script.fall_k(flat) is None


def test_the_sections_have_the_thickness_and_camber_of_their_names(script):
    for name, thickness, camber in (("4412", 0.12, 0.04), ("66(1)-012", 0.12, 0.0),
                                    ("16-309", 0.09, 0.0165), ("64A309", 0.09, 0.0195)):
        shape = sys.modules["section_pressure"].flap_shape(script.sections()[name], None, 0.0)
        assert shape.max_thickness() == pytest.approx(thickness, abs=0.001), name
        assert shape.max_camber() == pytest.approx(camber, abs=0.0025), name


def test_each_case_starts_at_its_highest_k_and_goes_down(script):
    cases = script.cases()
    assert {c.section for c in cases} == {"4412", "66(1)-012", "16-309", "64A309"}
    for case in cases:
        k = [case.wet_k, *(row[0] for row in case.rows)]
        assert k == sorted(k, reverse=True) and len(set(k)) == len(k), case
        assert case.wet >= 0.2
