"""Check 3 of the flap hinge load: the elevators of four tails of NACA Report 688
(`silverstein1940`), a record with no band. The crafts, the measured points and the solve are in
`flap_hinge_tails.py`; the record is `docs/validation/flap_hinge.md`.

The test pins the computed slopes of 2026-12-06 within 2 %, so that a later change of the code
shows here. It is not a band against the measurement: the owner sets that band after he reads
the record. Tails 4 and 11 are the tails of the plan; tails 13 and 14 were added in the build
(the plan's tails 2 and 8 have a balance). Tail 4 has no section value: each reading of its
section table is outside the hinge branch (the record says why).

72 captive solves of the reference engine with section tables: 9.7 s measured (2026-12-06), at
the limit of 10 s of a default test, so the mark of the slow validation tests.
"""

import numpy as np
import pytest
from validation.flap_hinge_tails import (
    INCIDENCES_DEG,
    SLOPE_DEG,
    STATIONS,
    TAILS,
    Summary,
    summary,
    thickness_fit,
    thickness_of,
    trailing_edge_angle_deg,
)

pytestmark = [pytest.mark.validation_slow, pytest.mark.xdist_group("flap-hinge-tails")]

PIN = 0.02
"""The relative tolerance of a pin (not a band)."""

PINNED: dict[int, dict[str, dict[float, float] | None]] = {
    4: {"section": None, "lattice": {0.0: -0.011922, 10.0: -0.011993}},
    11: {"section": {0.0: -0.00454, 10.0: -0.003519},
         "lattice": {0.0: -0.012361, 10.0: -0.012398}},
    13: {"section": {0.0: -0.011611, 10.0: -0.010668},
         "lattice": {0.0: -0.01221, 10.0: -0.012268}},
    14: {"section": {0.0: -0.012492, 10.0: -0.010574},
         "lattice": {0.0: -0.01135, 10.0: -0.011434}},
}
"""`C_he` of the craft per degree, the least-squares slope over `SLOPE_DEG` at incidence 0 and
10 deg (`flap_hinge_tails.summary`)."""

OUTSIDE: dict[int, dict[float, int]] = {
    4: {0.0: 9, 10.0: 9}, 11: {0.0: 0, 10.0: 0}, 13: {0.0: 0, 10.0: 0}, 14: {0.0: 1, 10.0: 1},
}
"""The count of the points of `SLOPE_DEG` whose section reading has the flag `outside`. The flag
of today compares the lift coefficient with the ends after they are mixed over the cells, so it
misses an end value of one cell (the record, result 6): a check of each cell gives 9, 9 / 0, 1 /
2, 3 / 4, 4. A fix of the flag changes these counts; that is the fix, not a fault of this test."""

_FOUND: dict[int, Summary] = {}


def _summary(number: int) -> Summary:
    if number not in _FOUND:
        _FOUND[number] = summary(number)
    return _FOUND[number]


@pytest.mark.parametrize("number", sorted(TAILS))
def test_the_computed_slopes_are_those_of_the_record(number):
    found = _summary(number)
    for kind in ("section", "lattice"):
        pinned = PINNED[number][kind]
        if pinned is None:
            continue
        for alpha in INCIDENCES_DEG:
            assert found.slope[kind][alpha] == pytest.approx(pinned[alpha], rel=PIN), (kind, alpha)
    assert found.outside == OUTSIDE[number]


def test_tail_4_has_no_section_value():
    # Each reading of the slope points is outside the hinge branch: the record gives no section
    # value for tail 4 (its sharp nose: XFOIL fails at the leading edge).
    found = _summary(4)
    assert found.outside == {alpha: len(SLOPE_DEG) for alpha in INCIDENCES_DEG}


@pytest.mark.parametrize("number", sorted(TAILS))
def test_the_measured_points_have_the_sign_of_the_flap_load(number):
    # The report: delta_e down positive, C_he = H_e / (q c_e^2 b_e). The slope and the change
    # with the incidence are below 0, as for `FlapLoad` (positive toward a positive flap angle).
    found = _summary(number)
    assert all(found.slope["measured"][alpha] < 0.0 for alpha in INCIDENCES_DEG)
    assert found.offset["measured"] < 0.0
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
