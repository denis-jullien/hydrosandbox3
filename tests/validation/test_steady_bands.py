"""The steady bands of stage 2a (design section 19.7, approved by Denis on 2026-11-21). The bands
are hard: a failing band stays in the suite and fails.

All cases are captive at 6 m/s, chord 0.1 m, density 1025 kg/m^3 (`SPEED_MS`, `CHORD_M` and
`DENSITY_KGM3` of `scripts/validate_stage2a.py`). The lift and the drag are the force normal to
and along the velocity of the body origin (`lift_drag`); the coefficients are on the planform
area of the wing as defined, not on the lattice area. All wings use `hs.mesh`: the gates pass.

The finer result of the rectangular band is in `data/stage2a_reference.json`; make it with
`pixi run python scripts/validate_stage2a.py --steady`.
"""

import json
import math
from pathlib import Path

import pytest

from hydrosandbox.validation.analytic import elliptic_induced_drag, elliptic_lift_slope
from hydrosandbox.validation.wings import elliptic, rectangular
from scripts.validate_stage2a import CHORD_M, DENSITY_KGM3, SPEED_MS, steady_coefficients

pytestmark = pytest.mark.validation_slow

REFERENCE = Path(__file__).parent / "data" / "stage2a_reference.json"


def _difference(value: float, reference: float) -> float:
    """The difference of `value` from `reference`, as a fraction of `reference`."""
    return value / reference - 1.0


def test_rectangular_wing_8x16_against_16x32():
    # Band: lift 1 %, induced drag 2 % against N 16 x M 32 (walree1999 §3.2, §5.2; design 19.7).
    # AR 6, uncambered, incidence 4 degrees; N chordwise by M spanwise rings.
    finer = json.loads(REFERENCE.read_text())["steady"]["rectangular_ar6_16x32"]
    vessel, plan = rectangular(aspect_ratio=6.0, chord_m=CHORD_M, chordwise=16, spanwise=32,
                               speed_ms=SPEED_MS)
    # The file holds the finer case of this test: a change of the wing builder or of the
    # settings makes it stale (run the script again).
    assert (finer["vessel_id"], finer["plan_id"]) == (vessel.id, plan.id)
    settings = finer["settings"]
    assert settings["incidence_rad"] == pytest.approx(math.radians(4.0), rel=1e-11)
    assert (settings["speed_ms"], settings["chord_m"], settings["density_kgm3"]) == (
        SPEED_MS, CHORD_M, DENSITY_KGM3)

    vessel, plan = rectangular(aspect_ratio=6.0, chord_m=CHORD_M, chordwise=8, spanwise=16,
                               speed_ms=SPEED_MS)
    coarse = steady_coefficients(vessel, plan, math.radians(4.0), 6.0 * CHORD_M**2)
    lift = _difference(coarse.lift_coefficient, finer["values"]["lift_coefficient"])
    drag = _difference(coarse.drag_coefficient, finer["values"]["induced_drag_coefficient"])
    # One assertion, so that a failure gives the two differences.
    assert abs(lift) <= 0.01 and abs(drag) <= 0.02, (
        f"8 x 16 against 16 x 32: CL {lift:+.2%} (band 1 %), CDi {drag:+.2%} (band 2 %)")


def test_elliptic_wing_against_lifting_line():
    # Band: lift slope 3 %, induced drag 3 % against katz1991 eq. 8.36, 8.37 (design 19.7;
    # proposed, no tolerance in the corpus). AR 20, N 8 x M 32, incidence 2 degrees.
    # Flat sections: the zero-lift angle is 0, so the lift slope is CL / alpha.
    alpha = math.radians(2.0)
    vessel, plan = elliptic(aspect_ratio=20.0, root_chord_m=CHORD_M, chordwise=8, spanwise=32,
                            speed_ms=SPEED_MS)
    span = 20.0 * math.pi * CHORD_M / 4.0
    area = math.pi * CHORD_M * span / 4.0            # the area of the ellipse
    found = steady_coefficients(vessel, plan, alpha, area)
    slope = _difference(found.lift_coefficient / alpha, elliptic_lift_slope(20.0))
    drag = _difference(found.drag_coefficient,
                       elliptic_induced_drag(found.lift_coefficient, 20.0))
    assert abs(slope) <= 0.03 and abs(drag) <= 0.03, (
        f"against eq. 8.36, 8.37: lift slope {slope:+.2%}, CDi {drag:+.2%} (band 3 % each)")


@pytest.mark.parametrize(("sweep_deg", "reference_per_rad"), [(0.0, 3.63), (45.0, 3.00)])
def test_untapered_wings_of_aspect_ratio_4(sweep_deg, reference_per_rad):
    # Band: lift slope 2 % against katz1991 Fig. 12.17: 3.63 per radian unswept, 3.00 per
    # radian at 45 degrees (design 19.7; proposed, no tolerance in the corpus). AR 4 (span over
    # chord), N 8 x M 32; the sweep turns the quarter-chord line; slope from 1 and 3 degrees.
    vessel, plan = rectangular(aspect_ratio=4.0, chord_m=CHORD_M, chordwise=8, spanwise=32,
                               speed_ms=SPEED_MS, sweep_rad=math.radians(sweep_deg))
    area = 4.0 * CHORD_M**2
    low = steady_coefficients(vessel, plan, math.radians(1.0), area).lift_coefficient
    high = steady_coefficients(vessel, plan, math.radians(3.0), area).lift_coefficient
    slope = _difference((high - low) / math.radians(2.0), reference_per_rad)
    assert abs(slope) <= 0.02, (
        f"lift slope differs from katz1991 Fig. 12.17 by {slope:+.2%} (band 2 %)")
