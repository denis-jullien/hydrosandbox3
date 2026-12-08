"""Check 3 of the flap hinge load: the elevators of four tails of NACA Report 688
(`silverstein1940`), a record with no band. The crafts, the measured points and the solve are in
`flap_hinge_tails.py`; the record is `docs/validation/flap_hinge.md`.

The test pins the computed slopes within 2 %, so that a later change of the code shows here.
The pins of 2026-12-06 had the lift of the lattice. Since 2026-12-08 the solve has the lift
factors of the default `lift="factors"` (the simulator path; ruling R11 of the lift
corrections), and the pins of tails 11, 13 and 14 are those of that solve. Old to new: tail 11
section -0.00454 to -0.004727 (+4.1 %) and -0.00352 to -0.003572 (+1.5 %), lattice -0.012361 to
-0.0103786 (-16.0 %) and -0.012398 to -0.0103789 (-16.3 %), marked at incidence 10 1 to 0;
tails 13 and 14 within 1.3 %. Tail 4 has no table, so no lift factors: no change. The two
lattice slopes of tail 11 differ by 2.7e-5 of their value (-0.0103786045 and -0.0103788876),
so their pins have 7 digits. It is not a band against the measurement: the owner sets that
band after he reads the record. Tails 4 and 11 are the tails of the plan; tails 13 and 14 were
added in the build (the plan's tails 2 and 8 have a balance). Tail 4 has the lattice value
only: XFOIL gives no usable table for its section, so no table is kept (the record says why).

72 captive solves of the reference engine (54 with section tables): about 10 s, at the limit of
a default test, so the mark of the slow validation tests.
"""

import numpy as np
import pytest
from validation.flap_hinge_tails import (
    INCIDENCES_DEG,
    NO_TABLE,
    STATIONS,
    TAILS,
    Summary,
    point,
    summary,
    thickness_fit,
    thickness_of,
    trailing_edge_angle_deg,
)

pytestmark = [pytest.mark.validation_slow, pytest.mark.xdist_group("flap-hinge-tails")]

PIN = 0.02
"""The relative tolerance of a pin (not a band)."""

PINNED: dict[int, dict[str, dict[float, float] | None]] = {
    4: {"section": None, "unmarked": None, "lattice": {0.0: -0.011922, 10.0: -0.011993}},
    11: {"section": {0.0: -0.004727, 10.0: -0.003572},
         "unmarked": {0.0: -0.004727, 10.0: -0.003572},
         "lattice": {0.0: -0.0103786, 10.0: -0.0103789}},
    13: {"section": {0.0: -0.011646, 10.0: -0.010785},
         "unmarked": {0.0: -0.01164, 10.0: -0.011165},
         "lattice": {0.0: -0.012357, 10.0: -0.012416}},
    14: {"section": {0.0: -0.01248, 10.0: -0.010896},
         "unmarked": {0.0: -0.011693, 10.0: -0.011195},
         "lattice": {0.0: -0.011318, 10.0: -0.011397}},
}
"""`C_he` of the craft per degree, the least-squares slope over `SLOPE_DEG` at incidence 0 and
10 deg (`flap_hinge_tails.summary`): the section value of all points, of the points with no flag
`outside` only ("unmarked"), and the lattice value."""

OUTSIDE: dict[int, dict[float, int]] = {
    4: {0.0: 0, 10.0: 0}, 11: {0.0: 0, 10.0: 0}, 13: {0.0: 2, 10.0: 3}, 14: {0.0: 4, 10.0: 4},
}
"""The count of the points of `SLOPE_DEG` whose section reading has the flag `outside` (each cell
that the reading uses is tested at its own ends). Tail 4 has no section table: 0."""

UNMARKED_RATIO: dict[int, dict[float, tuple[float, float]]] = {
    11: {0.0: (0.4657, 8.0), 10.0: (0.3509, 8.0)},
    13: {0.0: (1.1254, 4.0), 10.0: (1.1003, 2.0)},
    14: {0.0: (1.2017, 0.0), 10.0: (1.1057, 0.0)},
}
"""The ratio of the slope of the unmarked points to the measured slope over the same angles, and
the last angle of that window (the window starts at -8 deg), at incidence 0 and 10 deg."""

_FOUND: dict[int, Summary] = {}


def _summary(number: int) -> Summary:
    if number not in _FOUND:
        _FOUND[number] = summary(number)
    return _FOUND[number]


@pytest.mark.parametrize("number", sorted(TAILS))
def test_the_computed_slopes_are_those_of_the_record(number):
    found = _summary(number)
    for kind in ("section", "unmarked", "lattice"):
        pinned = PINNED[number][kind]
        if pinned is None:
            assert kind not in found.slope
            continue
        for alpha in INCIDENCES_DEG:
            assert found.slope[kind][alpha] == pytest.approx(pinned[alpha], rel=PIN), (kind, alpha)
    assert found.outside == OUTSIDE[number]


@pytest.mark.parametrize("number", sorted(UNMARKED_RATIO))
def test_the_ratio_of_the_unmarked_points_uses_the_same_angles(number):
    # The measured slope of a ratio is a line over the angles of the computed slope.
    found = _summary(number)
    for alpha, (ratio, last) in UNMARKED_RATIO[number].items():
        matched = found.ratio["unmarked"][alpha]
        assert matched.window[0] == -8.0 and matched.window[-1] == last
        assert matched.ratio == pytest.approx(ratio, rel=PIN)


def test_tail_4_has_the_lattice_value_only():
    # Its section has a sharp nose and XFOIL gives no table (the record): no table is kept, the
    # point has no section value and the summary has no section slope.
    assert 4 in NO_TABLE
    assert point(4, 0.0, 4.0).section is None
    assert "section" not in _summary(4).slope


@pytest.mark.parametrize("number", sorted(TAILS))
def test_the_measured_points_have_the_sign_of_the_flap_load(number):
    # The report: delta_e down positive, C_he = H_e / (q c_e^2 b_e). The slope and the change
    # with the incidence are below 0, as for `FlapLoad` (positive toward a positive flap angle).
    found = _summary(number)
    assert all(found.slope["measured"][alpha] < 0.0 for alpha in INCIDENCES_DEG)
    assert found.offset["lattice"].measured < 0.0
    assert all(found.slope["lattice"][alpha] < 0.0 for alpha in INCIDENCES_DEG)


@pytest.mark.parametrize("number", sorted(TAILS))
def test_the_section_is_the_section_of_the_report(number):
    # The fit of the Table II ordinates: within 0.12 % of the chord at the 12 stations, the
    # ordinate at 100 % exact; the trailing-edge angle over the last 20 % of the chord.
    tail = TAILS[number]
    x = np.array(STATIONS) / 100.0
    fit = thickness_of(thickness_fit(tail.thickness_pct), x) * 100.0
    np.testing.assert_allclose(fit, tail.thickness_pct, rtol=0.0, atol=0.12)
    assert fit[-1] == pytest.approx(tail.thickness_pct[-1], abs=1e-12)
    want = {4: 8.58, 11: 17.06, 13: 10.23, 14: 10.23}[number]
    assert trailing_edge_angle_deg(tail)[1] == pytest.approx(want, abs=0.01)
