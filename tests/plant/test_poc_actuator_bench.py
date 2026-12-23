"""The measures of the bench of the POC actuators (`scripts/poc_actuator_bench.py`)."""

import math

import pytest

from scripts.poc_actuator_bench import following_error, peak_to_peak, rate_10_90, time_to


def test_time_to_interpolates():
    assert time_to([0.0, 0.5, 1.0], 0.75, 0.001) == pytest.approx(0.0015)


def test_time_to_gives_nan_when_the_level_is_not_reached():
    assert math.isnan(time_to([0.0, 0.5], 0.9, 0.001))


def test_time_to_of_an_exact_lag():
    part = [1 - math.exp(-k * 0.001 / 0.1) for k in range(1000)]
    assert time_to(part, 1 - math.exp(-1), 0.001) == pytest.approx(0.1, abs=1e-4)


def test_rate_10_90_of_a_line():
    assert rate_10_90([k / 100 for k in range(101)], 5.0, 0.001) == pytest.approx(50.0)


def test_following_error_of_a_late_ramp():
    ref = [k * 0.001 for k in range(1000)]
    late = [max(0.0, r - 0.02) for r in ref]
    assert following_error(ref, late, 0.001, 0.5) == pytest.approx(0.02)


def test_peak_to_peak():
    assert peak_to_peak([1.0, -1.0, 0.5]) == 2.0
