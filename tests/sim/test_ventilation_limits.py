"""The limits of the start and the return of ventilation (`sim.ventilation_limits`) against the
measured rows of `tests/data/ventilation` (design 2026-12-26, sections 4, 5 and 8).

A start or a return is right when the rule keeps the state 25 % before the measured boundary and
changes it 25 % after it (a choice): the angle moves for a start, `Fn_h` for a return."""

from __future__ import annotations

import json
import math
import warnings
from pathlib import Path

import numpy as np
import pytest

from hydrosandbox.sim.ventilation_limits import (
    COVER_RAD,
    START_MARGIN,
    STEEP_RAD,
    TIP_OUT,
    strut_return_froude,
    strut_start_angle,
    tip_return_angle,
    tip_start_angle,
    vortex_reach,
)

DATA = Path(__file__).parents[1] / "data" / "ventilation"
STEP = 1.25


def _rows(event: str) -> np.ndarray:
    """The columns of all rows of an event: depth ratio, `Fn_h`, `sigma_v`, angle (deg), loads."""
    series = json.loads((DATA / "starts_returns.json").read_text())["series"]
    return np.array([row for one in series if one["event"] == event for row in one["rows"]]).T


def _near_rows() -> np.ndarray:
    """All rows of `near_tips.json`: `Fr_c`, depth ratio, load, angle (deg), ventilated."""
    series = json.loads((DATA / "near_tips.json").read_text())["series"]
    return np.array([row for one in series for row in one["rows"]])


def _starts(angle_deg, froude, sigma_v, load, depth_ratio):
    return ((np.radians(angle_deg) > strut_start_angle(sigma_v))
            & (froude > START_MARGIN * strut_return_froude(load, depth_ratio)))


def _returns(froude, load, depth_ratio):
    return froude < strut_return_froude(load, depth_ratio)


def _counts(before, after) -> tuple[int, int, int, int]:
    """Right, late, early and all; the two arguments: the state changed before and after."""
    return (int((~before & after).sum()), int((~after).sum()), int(before.sum()), before.size)


def test_the_starts():
    ratio, froude, sigma_v, angle, low, high = _rows("start")
    assert _counts(_starts(angle / STEP, froude, sigma_v, low, ratio),
                   _starts(angle * STEP, froude, sigma_v, high, ratio)) == (284, 181, 30, 495)
    ratio, froude, sigma_v, angle, load = _rows("stayed wet")
    false = _starts(angle, froude, sigma_v, load, ratio)
    assert (int(false.sum()), false.size) == (7, 178)


def test_the_returns():
    ratio, froude, _, _, fast, slow = _rows("return")
    assert _counts(_returns(froude * STEP, fast, ratio),
                   _returns(froude / STEP, slow, ratio)) == (124, 70, 61, 255)
    ratio, froude, _, _, load = _rows("stayed ventilated")
    false = _returns(froude, load, ratio)
    assert (int(false.sum()), false.size) == (20, 139)


def test_the_foil_tips():
    right = total = 0
    for one in json.loads((DATA / "foil_tips.json").read_text())["series"]:
        angle, out, froude_c, ventilated = np.array(one["rows"]).T
        starts = ((out > TIP_OUT) & (math.radians(one["heel_deg"]) < STEEP_RAD)
                  & (np.radians(angle - one["zero_lift_angle_deg"]) > tip_start_angle(froude_c)))
        right += int((starts == (ventilated == 1)).sum())
        total += starts.size
    assert (right, total) == (41, 44)


def test_the_near_tip_law_has_53_of_59_points():
    """Design 2026-12-27, section 3."""
    rows = _near_rows()
    starts = (vortex_reach(rows[:, 0], rows[:, 2], rows[:, 1]) > 1.0) & (
        np.radians(rows[:, 3]) > COVER_RAD)
    assert len(rows) == 59 and int((starts == (rows[:, 4] > 0)).sum()) == 53
    assert not starts[rows[:, 4] == 0].any()     # no early start on the 45 wet T-foil points


def test_the_number_of_step_1_by_hand():
    """`0.1 x 10 x 0.2 / 0.1 = 2`."""
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        assert vortex_reach(10.0, 0.2, 0.1) == pytest.approx(2.0)
        assert vortex_reach(10.0, 0.2, 0.0) == math.inf and vortex_reach(10.0, 0.2, -0.2) == math.inf
        assert vortex_reach(10.0, 0.0, -0.2) == 0.0 and vortex_reach(10.0, -0.2, 0.1) == 0.0
        both = vortex_reach(10.0, np.array([-0.2, 0.2, 0.2]), np.array([0.0, 0.0, 0.1]))
    assert np.asarray(both).tolist() == pytest.approx([0.0, math.inf, 2.0])


def test_eq_4_5_by_hand():
    """`A = 1`, `C = 0.5`: above, `pi/2 - 4 + 18 + 8 = 23.570796`; below,
    `2.31 x 0.5 x (pi - 2 pi + 3 pi + 4) = 1.155 x 10.283185 = 11.877079`;
    `(pi/4) sqrt(1.984562) = 0.785398 x 1.408745 = 1.106426`.

    `A = 2`, `C = 0.5`: above, `8 pi - 32 + 72 + 16 = 81.132741`; below,
    `1.155 x (8 pi - 8 pi + 6 pi + 4) = 1.155 x 22.849556 = 26.391237`;
    `(pi/4) sqrt(3.074230) = 0.785398 x 1.753348 = 1.377077`."""
    assert strut_return_froude(0.5, 1.0) == pytest.approx(1.106426, abs=2e-6)
    assert strut_return_froude(0.5, 2.0) == pytest.approx(1.377077, abs=2e-6)


def test_the_angles_by_hand():
    """28 x 0.5 = 14 deg, and 21 deg at the top; `1.3 (2 + 78 / 100) = 3.614` deg; 10 / 10 = 1 deg."""
    assert np.degrees(strut_start_angle(np.array([0.5, 0.75, 9.0]))) == pytest.approx([14, 21, 21])
    assert math.degrees(tip_start_angle(10.0)) == pytest.approx(3.614)
    assert math.degrees(tip_return_angle(10.0)) == pytest.approx(1.0)


@pytest.mark.parametrize("slope", [1.5, 2.5, 3.5])
def test_there_is_a_loop_at_each_speed(slope):
    """The smallest angle that starts is 1.2 times the largest angle that returns, or more, or no
    angle up to 90 deg starts. The steps of the angle are 0.1 %, so the ratio has an error of
    0.2 % at most."""
    angle = np.geomspace(math.radians(0.01), math.pi / 2.0, 9200)
    load = slope * np.sin(angle)
    smallest, at, loops = math.inf, "no point", 0
    for ratio in (0.5, 0.75, 1.0, 1.5, 2.0, 2.5, 3.0):
        stay = strut_return_froude(load, ratio)
        for froude in np.geomspace(0.6, 14.0, 60):
            back = angle[froude < stay]
            for sigma_v in np.geomspace(0.4, 20.0, 20):
                start = angle[(angle > strut_start_angle(sigma_v)) & (froude > START_MARGIN * stay)]
                if start.size == 0:
                    continue
                loops += 1
                assert back.size, "the smallest angle of the test does not return"
                if start[0] / back[-1] < smallest:
                    smallest = start[0] / back[-1]
                    at = f"h/c {ratio}, Fn_h {froude:.2f}, sigma_v {sigma_v:.2f}"
    message = (f"slope {slope}: smallest start / return {smallest:.3f} at {at}; "
               f"{loops} points with a start")
    print(message)
    assert loops and smallest >= 1.2, message


def test_a_load_of_zero_or_below():
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        assert strut_return_froude(0.0, 1.0) == math.inf
        assert strut_return_froude(-0.1, 1.0) == math.inf
        both = strut_return_froude(np.array([-0.1, 0.0, 0.5]), 1.0)
    assert np.isinf(both).tolist() == [True, True, False]
