# tests/validation/test_analytic.py
import numpy as np
import pytest

from hydrosandbox.validation.analytic import (
    bessel_j,
    bessel_y,
    flap_effectiveness,
    sears_lift,
    theodorsen,
    theodorsen_lift,
    wagner,
)


def test_bessel_functions_keep_the_wronskian():
    x = np.array([0.01, 0.05, 0.25, 1.0, 5.0, 20.0])
    w = bessel_j(1, x) * bessel_y(0, x) - bessel_j(0, x) * bessel_y(1, x)
    np.testing.assert_allclose(w, 2.0 / (np.pi * x), rtol=1e-9)


def test_theodorsen_limits_and_the_value_of_the_source():
    assert abs(theodorsen(1e-6) - 1.0) < 1e-4
    assert abs(theodorsen(1e4) - 0.5) < 1e-3
    c = theodorsen(0.25)
    # walree1999 §1.6: "For a reduced frequency of k=0.25, the lift curve slope reduction is
    # 27% while the phase angle is 15 degrees."
    # The sentence is rounded to two digits. The exact value of bisplinghoff1955 eq. 5-309 is
    # |C| = 0.7169 (a reduction of 28.3 %); the approximation of eq. 5-371 gives 0.729.
    assert abs(c) == pytest.approx(0.73, abs=0.02)
    assert np.rad2deg(np.angle(c)) == pytest.approx(-15.0, abs=0.5)


def test_wagner_starts_at_one_half_and_goes_to_one():
    phi = wagner(np.array([1e-6, 2.0, 20.0, 400.0]))
    assert phi[0] == pytest.approx(0.5, abs=2e-3)          # katz1991 §13.7
    assert np.all(np.diff(phi) > 0.0) and phi[-1] == pytest.approx(1.0, abs=6e-3)
    # the two closed approximations of the source bracket the use of the function
    s = np.array([1.0, 4.0, 10.0])
    jones = 1 - 0.165 * np.exp(-0.0455 * s) - 0.335 * np.exp(-0.3 * s)     # eq. 5-371
    garrick = (s + 2) / (s + 4)                                             # eq. 5-372
    assert np.max(np.abs(wagner(s) - jones)) < 0.02 and np.max(np.abs(wagner(s) - garrick)) < 0.02


def test_sears_goes_to_the_steady_lift_at_low_frequency():
    lift = sears_lift(1e-6, gust_ms=0.1, semichord_m=0.05, speed_ms=6.0, density_kgm3=1025.0)
    assert lift.real == pytest.approx(2 * np.pi * 1025.0 * 6.0 * 0.05 * 0.1, rel=1e-4)


def test_theodorsen_lift_at_zero_frequency_is_the_steady_lift():
    lift = theodorsen_lift(1e-8, pitch_rad=0.02, axis_a=-0.5, semichord_m=0.05, speed_ms=6.0,
                           density_kgm3=1025.0)
    assert lift.real == pytest.approx(2 * np.pi * 1025.0 * 36.0 * 0.05 * 0.02, rel=1e-6)


def test_flap_effectiveness_limits():
    assert flap_effectiveness(1.0) == pytest.approx(1.0)
    assert flap_effectiveness(0.25) == pytest.approx((np.sqrt(0.75) + np.arccos(0.5)) / np.pi)
