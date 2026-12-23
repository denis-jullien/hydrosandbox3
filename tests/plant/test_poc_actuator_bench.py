"""The measures of the bench of the POC actuators (`scripts/poc_actuator_bench.py`)."""

import json
import math

import pytest

from scripts.poc_actuator_bench import (
    following_error,
    json_text,
    main_frequency_hz,
    peak_to_peak,
    rate_10_90,
    rate_between,
    rod_force_n,
    time_to,
)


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


def test_a_rate_of_a_move_that_starts_after_the_low_level_is_nan():
    # A leg that starts at 30 % of the commanded move has no time at 20 %.
    assert math.isnan(rate_between([0.3, 0.5, 0.7], 5.0, 0.001, 0.2, 0.6))


def test_main_frequency_of_a_sine_on_an_offset():
    force = [4.0e4 + 100.0 * math.sin(2 * math.pi * 345.0 * k * 0.001) for k in range(5000)]
    assert main_frequency_hz(force, 0.001) == pytest.approx(345.0, abs=0.2)


def test_main_frequency_of_a_constant_is_nan():
    assert math.isnan(main_frequency_hz([1.0] * 100, 0.001))


def test_rod_force_of_the_flap():
    # Bore 74 mm, rod 25.4 mm: 4300.8 and 3794.1 mm2.
    assert rod_force_n("flap", 1e7, 1e7) == pytest.approx(5067.1, abs=0.1)
    assert rod_force_n("flap", 0.0, 1e7) == pytest.approx(-37941.0, abs=2.0)


def test_a_value_that_was_never_reached_is_null_in_the_json():
    text = json_text({"rows": [{"t90_ms": math.nan, "t63_ms": 1.0}]})
    assert json.loads(text) == {"rows": [{"t90_ms": None, "t63_ms": 1.0}]}
    assert "NaN" not in text
