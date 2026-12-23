"""The measures of the bench of the POC actuators (`scripts/poc_actuator_bench.py`)."""

import json
import math

import pytest

from scripts.poc_actuator_bench import (
    FORCE_PAD_S,
    following_error,
    force_ripple,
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


def _force(size, frequency_hz=345.0, growth_per_s=0.0, drift_n_per_s=0.0):
    """A force of 5 s with the pad of the filter at each end."""
    count = round((5.0 + 2 * FORCE_PAD_S) * 1000)
    return [4.0e4 + drift_n_per_s * t + size * math.exp(growth_per_s * t)
            * math.sin(2 * math.pi * frequency_hz * t) for t in (k * 0.001 for k in range(count))]


@pytest.mark.parametrize("frequency_hz", [45.0, 70.0, 246.0, 345.0])
def test_the_ripple_of_a_cycle_on_a_drift(frequency_hz):
    ripple = force_ripple(_force(100.0, frequency_hz, drift_n_per_s=1000.0), 0.001)
    assert ripple["force_ripple_n"] == pytest.approx(200.0, rel=0.03)
    assert ripple["force_ripple_hz"] == pytest.approx(frequency_hz, abs=0.3)
    assert ripple["force_drift_n"] == pytest.approx(5000.0, rel=0.03)
    assert not ripple["force_ripple_grows"]


def test_a_slow_drift_is_no_ripple():
    ripple = force_ripple(_force(400.0, 0.5), 0.001)
    assert ripple["force_ripple_n"] < 1.0
    assert ripple["force_drift_n"] == pytest.approx(800.0, rel=0.01)
    assert ripple["force_drift_turns"] >= 4   # it oscillates


def test_a_ripple_that_grows_is_found_when_it_is_still_small():
    # 17 N at first; the limit of the flap is 446 N.
    assert force_ripple(_force(8.0, growth_per_s=0.3), 0.001)["force_ripple_grows"]
    assert not force_ripple(_force(0.5, growth_per_s=0.3), 0.001)["force_ripple_grows"]
