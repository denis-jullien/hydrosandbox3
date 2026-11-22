"""The steady bands of stage 2a: the bands of design section 19.7 (approved by Denis on
2026-11-21) as amended by section 19.11 (Denis, 2026-11-22). A band is never tuned. When a band
fails and the failure is known and accepted by Denis, its test gets a strict expected-failure
mark with the reason and the measured value, so the validation suite is green and a new failure
is visible; a marked band that starts to pass fails the suite until the mark is removed. A mark
is added only on a decision of Denis (design 19.11, item 4); no band has a mark.

All cases are captive at 6 m/s, chord 0.1 m, density 1025 kg/m^3 (`SPEED_MS`, `CHORD_M` and
`DENSITY_KGM3` of `scripts/validate_stage2a.py`). The lift and the drag are the force normal to
and along the velocity of the body origin (`lift_drag`); the coefficients are on the planform
area of the wing (for the elliptic wing, the full ellipse), not on the lattice area. All wings
use `hs.mesh` (the gates pass) and the layout of the source: strips of one width with the free
tip width 0.25 (`walree1999` §2.5; design 19.11, item 1a). The mesher lays the strips (design
19.13, items 1, 2 and 6). A rectangular wing has sections at its two tips only (and at the root
when it is swept: the root of the wing of 45 degrees of sweep is a kink, a ring edge); its part
plan has `least_strips` 1, so M is the strip count. The elliptic wing has `2 M + 1` sections,
uniform in the angle `asin(2 y / b)`, that give its shape only; its part plan has `least_strips`
M, so the mesher lays M strips of one width along the leading-edge line. The rectangular bands
compare with our own finer results, which the tests make.
"""

import math

import pytest

from hydrosandbox.validation.analytic import elliptic_induced_drag, elliptic_lift_slope
from hydrosandbox.validation.wings import elliptic, rectangular
from scripts.validate_stage2a import CHORD_M, SPEED_MS, Steady, steady_coefficients

pytestmark = pytest.mark.validation_slow

RECTANGULAR_INCIDENCE_RAD = math.radians(4.0)
RECTANGULAR_AREA_M2 = 6.0 * CHORD_M**2


def _difference(value: float, reference: float) -> float:
    """The difference of `value` from `reference`, as a fraction of `reference`."""
    return value / reference - 1.0


def _rectangular(chordwise: int, spanwise: int) -> Steady:
    """The rectangular wing of aspect ratio 6, uncambered, at 4 degrees: N `chordwise` by M
    `spanwise` rings."""
    vessel, plan = rectangular(aspect_ratio=6.0, chord_m=CHORD_M, chordwise=chordwise,
                               spanwise=spanwise, speed_ms=SPEED_MS)
    return steady_coefficients(vessel, plan, RECTANGULAR_INCIDENCE_RAD, RECTANGULAR_AREA_M2)


def test_rectangular_wing_chordwise_count():
    # Band: lift 1 %, induced drag 2 %, N 2 x M 16 against N 16 x M 16 (design 19.11, item 2;
    # walree1999 §3.2 compares N = 1 with N = 32 at M = 16; our lattice has 2 rings or more).
    coarse, finer = _rectangular(2, 16), _rectangular(16, 16)
    lift = _difference(coarse.lift_coefficient, finer.lift_coefficient)
    drag = _difference(coarse.drag_coefficient, finer.drag_coefficient)
    # One assertion, so that a failure gives the two differences.
    assert abs(lift) <= 0.01 and abs(drag) <= 0.02, (
        f"2 x 16 against 16 x 16: CL {lift:+.2%} (band 1 %), CDi {drag:+.2%} (band 2 %)")


def test_rectangular_wing_spanwise_count():
    # Band: lift 1 %, induced drag 2 %, N 8 x M 16 against the value extrapolated to 1/M -> 0,
    # linear in 1/M from M = 32 and 64: 2 v64 - v32 (design 19.11, item 2; walree1999 §3.2,
    # "the extrapolated result for 1/M -> 0 as the true value", and §5.2).
    v16, v32, v64 = (_rectangular(8, spanwise) for spanwise in (16, 32, 64))
    lift_limit = 2.0 * v64.lift_coefficient - v32.lift_coefficient
    drag_limit = 2.0 * v64.drag_coefficient - v32.drag_coefficient
    lift = _difference(v16.lift_coefficient, lift_limit)
    drag = _difference(v16.drag_coefficient, drag_limit)
    assert abs(lift) <= 0.01 and abs(drag) <= 0.02, (
        f"8 x 16 against the value extrapolated to 1/M -> 0 (CL {lift_limit:.6f}, CDi "
        f"{drag_limit:.8f}): CL {lift:+.2%} (band 1 %), CDi {drag:+.2%} (band 2 %)")


def test_elliptic_wing_against_lifting_line():
    # Band: lift slope 3 %, induced drag 3 % against katz1991 eq. 8.36, 8.37 (design 19.7;
    # proposed, no tolerance in the corpus). AR 20, N 8 x M 32, incidence 2 degrees; 65
    # sections give the shape, the ends at -+ 0.995 of the half span (design 19.12, 19.13 item 6).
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
