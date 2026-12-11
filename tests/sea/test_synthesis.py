import numpy as np
import pytest

from hydrosandbox.sea import spectrum as sp
from hydrosandbox.sea import spreading as sd
from hydrosandbox.sea import synthesis
from hydrosandbox.sea.systems import Swell, WindSea


def rng(seed):
    return np.random.Generator(np.random.PCG64(seed))


CASES = [
    WindSea(1.5, 5.5, from_deg=0.0),
    WindSea(0.2, 2.5, from_deg=0.0),
    Swell(0.6, 8.0, from_deg=0.0),
]


def test_band():
    r = WindSea(1.5, 5.5, from_deg=0.0).resolved()
    wp = 2 * np.pi / 5.5
    assert synthesis.band(r) == pytest.approx((0.5 * wp, np.sqrt(2 * 9.80665 / 1.5)))
    swell = Swell(0.6, 8.0, from_deg=0.0).resolved()  # 4 w_p = 3.142 < sqrt(2 g / Hs) = 5.717
    assert synthesis.band(swell) == pytest.approx((0.5 * 2 * np.pi / 8.0, 4 * 2 * np.pi / 8.0))


@pytest.mark.parametrize("system", CASES)
def test_k3_height_exact_and_one_frequency_for_each_component(system):
    r = system.resolved()
    a, w, _toward, phase = synthesis.components(r, rng(1))
    assert len(a) == r.frequencies * r.directions == 225
    assert 4 * np.sqrt(np.sum(a * a) / 2) == pytest.approx(r.significant_height_m, rel=1e-12)
    assert len(np.unique(w)) == len(w)
    lo, hi = synthesis.band(r)
    assert lo <= w.min() and w.max() <= hi and 0.0 <= phase.min() and phase.max() < 2 * np.pi


@pytest.mark.parametrize("system", CASES)
@pytest.mark.parametrize("seed", [0, 1, 2, 3])
def test_k3_moments_and_direction(system, seed):
    # Bands from a pre-study of this algorithm (200 seeds, the three systems of CASES; script and
    # results: ~/claude-scratch/2026-12-11/waves-design/spike/synthesis_prestudy*): the largest
    # misses were 2.1 % (m1/m0), 4.2 % (m2/m0), 1.1 % (first circular moment), 1.5 degrees.
    r = system.resolved()
    a, w, toward, _ = synthesis.components(r, rng(seed))
    e = a * a / 2
    lo, hi = synthesis.band(r)
    grid = np.linspace(lo, hi, 40001)
    s = sp.jonswap(grid, r.significant_height_m, r.peak_period_s, r.peak_factor)
    m = [np.trapezoid(s * grid**n, grid) for n in range(3)]
    assert np.sum(e * w) / e.sum() == pytest.approx(m[1] / m[0], rel=0.03)
    assert np.sum(e * w * w) / e.sum() == pytest.approx(m[2] / m[0], rel=0.06)
    theta = toward - r.toward_rad
    cx, sx = np.sum(e * np.cos(theta)) / e.sum(), np.sum(e * np.sin(theta)) / e.sum()
    assert abs(np.degrees(np.arctan2(sx, cx))) < 2.0
    fine = np.linspace(-np.pi / 2, np.pi / 2, 2001)
    coarse = grid[::40]
    c = np.cos(fine[None, :] / 2) ** (
        2 * sd.goda_s(coarse[:, None] * r.peak_period_s / (2 * np.pi), r.s_max)
    )
    r1 = np.trapezoid(c * np.cos(fine), fine, axis=1) / np.trapezoid(c, fine, axis=1)
    expected = np.trapezoid(s[::40] * r1, coarse) / np.trapezoid(s[::40], coarse)
    assert np.hypot(cx, sx) == pytest.approx(expected, rel=0.02)


def test_a_long_crested_system_has_one_direction():
    r = Swell(0.6, 8.0, from_deg=90.0, s_max=None).resolved()
    a, _w, toward, _ = synthesis.components(r, rng(5))
    assert len(a) == 100 and np.all(toward == r.toward_rad)


def test_the_draw_order_is_fixed():
    r = WindSea(1.5, 5.5, from_deg=0.0, frequencies=2, directions=3).resolved()
    g = rng(9)
    u, v = g.random((2, 3)), g.random((2, 3))
    lo, hi = synthesis.band(r)
    _a, w, toward, phase = synthesis.components(r, rng(9))
    assert w == pytest.approx((lo + (np.arange(2)[:, None] + u) * (hi - lo) / 2).ravel(), rel=1e-15)
    assert phase == pytest.approx((2 * np.pi * v).ravel(), rel=1e-15)
    assert toward.reshape(2, 3)[0] == pytest.approx(r.toward_rad + sd.cell_directions(3)[0])
