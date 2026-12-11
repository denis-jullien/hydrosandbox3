import numpy as np
import pytest

from hydrosandbox.sea import spectrum as sp
from hydrosandbox.sim.statics import G_MS2


def test_gravity_is_the_value_of_the_statics():
    assert sp.G_MS2 == G_MS2 == 9.80665


@pytest.mark.parametrize(
    "hs, tp, gamma",
    [
        (1.0, 3.6, 5.0),
        (1.0, 5.0, 1.0),
        (1.0, 9.0, 1.0),
        (1.5, 5.0, 2.872391),
        (2.0, 6.0, 2.389211),
        (1.0, 4.5, 1.777131),
    ],
)
def test_peak_factor_rule_of_dnv(hs, tp, gamma):  # dnv2010 3.5.5.5
    assert sp.peak_factor(hs, tp) == pytest.approx(gamma, rel=1e-6)


@pytest.mark.parametrize(
    "gamma, peak, m0_band",
    [(1.0, 0.341990, 1e-3), (3.3, 0.741857, 5e-3), (5.0, 0.920109, 1e-3)],
)
def test_jonswap_value_at_the_peak_and_its_area(gamma, peak, m0_band):  # dnv2010 3.5.5.1-3
    wp = 2 * np.pi / 6.0
    assert sp.jonswap([wp], 2.0, 6.0, gamma)[0] == pytest.approx(peak, rel=1e-5)
    w = np.linspace(0.2 * wp, 12 * wp, 400001)
    assert np.trapezoid(sp.jonswap(w, 2.0, 6.0, gamma), w) == pytest.approx(
        2.0**2 / 16, rel=m0_band
    )


def test_jonswap_is_zero_at_zero_frequency_and_refuses_a_negative_one():
    assert sp.jonswap([0.0], 2.0, 6.0, 3.3)[0] == 0.0
    with pytest.raises(ValueError):
        sp.jonswap([-1.0], 2.0, 6.0, 3.3)


def test_period_ratios():  # dnv2010 3.5.5.4
    assert sp.period_ratios(3.3) == pytest.approx((0.777683, 0.834766), rel=1e-6)
    assert sp.period_ratios(1.0) == pytest.approx((0.711774, 0.773465), rel=1e-6)
    with pytest.raises(ValueError):
        sp.period_ratios(7.0)  # the relations hold for 1 <= gamma < 7


def test_steepness_and_its_limit():  # dnv2010 3.5.4
    assert sp.steepness(2.0, 6.0) == pytest.approx(0.035595, rel=1e-5)
    assert sp.steepness_limit(5.0) == sp.steepness_limit(8.0) == pytest.approx(1 / 15)
    assert sp.steepness_limit(10.0) == pytest.approx(0.059048, rel=1e-5)
    assert sp.steepness_limit(15.0) == sp.steepness_limit(20.0) == pytest.approx(1 / 25)
