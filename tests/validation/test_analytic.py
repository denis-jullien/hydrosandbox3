# tests/validation/test_analytic.py
import numpy as np
import pytest

import hydrosandbox as hs
from hydrosandbox.validation.analytic import (
    bessel_j,
    bessel_y,
    elliptic_induced_drag,
    elliptic_lift_slope,
    flap_effectiveness,
    sears_lift,
    theodorsen,
    theodorsen_flap_lift,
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


# Added in the fix round of Task 6: the terms of the two lift functions, through printed
# formulas of other sources (no table value).

RHO, U, B = 1025.0, 6.0, 0.05


def _katz_13_73a(k, heave_down, pitch):
    """katz1991 eq. 13.73a (pitch axis at the leading edge, h positive up):
    L' = pi rho U c C(k) (U alpha - hdot + (3/4) c alphadot)
         + (pi rho c^2 / 4) (U alphadot - hddot + (c/2) alphaddot)."""
    c, omega = 2 * B, k * U / B
    h_up = -heave_down
    rate_h, accel_h = 1j * omega * h_up, -omega**2 * h_up
    rate_a, accel_a = 1j * omega * pitch, -omega**2 * pitch
    return (np.pi * RHO * U * c * complex(theodorsen(k)) * (U * pitch - rate_h + 0.75 * c * rate_a)
            + np.pi * RHO * c**2 / 4 * (U * rate_a - accel_h + c / 2 * accel_a))


def test_theodorsen_flap_lift_with_the_hinge_at_the_leading_edge_is_a_pitch_about_it():
    # A flap of the whole chord is the airfoil in pitch about its leading edge (a = -1).
    same = {"semichord_m": 0.05, "speed_ms": 6.0, "density_kgm3": 1025.0}
    for k in (0.05, 0.25, 1.0):
        flap = theodorsen_flap_lift(k, flap_rad=0.02, flap_chord_ratio=1.0, **same)
        pitch = theodorsen_lift(k, pitch_rad=0.02, axis_a=-1.0, **same)
        assert abs(flap / pitch - 1.0) < 1e-12


def test_theodorsen_flap_lift_at_zero_frequency_is_the_flap_effectiveness():
    lift = theodorsen_flap_lift(1e-8, flap_rad=0.02, flap_chord_ratio=0.25, semichord_m=0.05,
                                speed_ms=6.0, density_kgm3=1025.0)
    steady = np.pi * 1025.0 * 6.0**2 * 0.1 * 0.02 * flap_effectiveness(0.25)
    assert abs(lift / steady - 1.0) < 1e-6


def test_theodorsen_lift_with_the_axis_at_the_leading_edge_is_katz_eq_13_73a():
    heave, pitch = 0.003 + 0.002j, 0.01 - 0.02j
    lift = theodorsen_lift(0.25, heave_m=heave, pitch_rad=pitch, axis_a=-1.0, semichord_m=B,
                           speed_ms=U, density_kgm3=RHO)
    expected = _katz_13_73a(0.25, heave, pitch)
    assert abs(lift - expected) < 1e-12 * abs(expected)
    assert lift.imag == pytest.approx(expected.imag, rel=1e-12)


def test_theodorsen_lift_of_heave_alone_is_katz_eq_13_73a():
    heave = 0.004 - 0.001j
    lift = theodorsen_lift(0.25, heave_m=heave, axis_a=-1.0, semichord_m=B, speed_ms=U,
                           density_kgm3=RHO)
    expected = _katz_13_73a(0.25, heave, 0.0)
    assert abs(lift - expected) < 1e-12 * abs(expected)


@pytest.mark.parametrize("k", [0.1, 0.25, 1.0, 5.0])
def test_sears_bracket_is_the_sears_function_of_walree_eq_4_4(k):
    # walree1999 eq. 4.4: (2 i / (pi k)) / (H1 + i H0) = 2 / (pi k (H0 - i H1)), Hn = Jn - i Yn
    bracket = sears_lift(k, gust_ms=1.0, semichord_m=B, speed_ms=U, density_kgm3=RHO) / (
        2 * np.pi * RHO * U * B)
    h0 = bessel_j(0, k) - 1j * bessel_y(0, k)
    h1 = bessel_j(1, k) - 1j * bessel_y(1, k)
    expected = complex(2.0 / (np.pi * k * (h0 - 1j * h1)))
    assert abs(bracket - expected) < 1e-10
    assert bracket.imag == pytest.approx(expected.imag, abs=1e-10)


@pytest.mark.parametrize("call", [
    lambda: flap_effectiveness(-0.1),
    lambda: flap_effectiveness(1.1),
    lambda: elliptic_lift_slope(0.0),
    lambda: elliptic_lift_slope(-2.0),
    lambda: elliptic_induced_drag(0.5, 0.0),
    lambda: elliptic_induced_drag(0.5, -6.0),
])
def test_formulas_refuse_inputs_outside_their_range(call):
    with pytest.raises(hs.InvalidDefinition):
        call()
