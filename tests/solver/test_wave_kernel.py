"""The direct fp64 wave kernel `solver.wave_kernel` and the W1 identities (free-surface design 5.5, 8).

The checks compare the kernel with another spelling of the same Green function, with the free
surface condition, with the two Froude limits of `morch1992` §2.2.3, with the far-downstream
identity of `morch1992` §2.2.3 and with finite differences of `morch1992` App. A. None compares
with a number that this task chose. Each check that could pass with no content has a planted
fault that it must catch.

All tests are dimensionless (k0 = 1 unless the test is about k0). Frame of `morch1992`: z up,
calm water at z = 0, x downstream.
"""

import itertools
import math

import numpy as np
import pytest

from hydrosandbox.solver import wave_kernel as wk

#: W1 band of design 8 (D2): the Newman and the Havelock spellings agree to 1e-5.
W1_BAND = 1.0e-5

#: Twenty source-level pairs (dx, dy, z + zeta) at k0 = 1: upstream and downstream, on and off the
#: centre plane, shallow and deep. The largest k0 r is 4.4.
W1_PAIRS = np.array([(dx, dy, zs)
                     for dx in (-2.0, -0.4, 0.3, 1.5, 4.0)
                     for dy in (0.0, -1.2)
                     for zs in (-0.4, -1.5)])


def _rel(got, ref):
    return float(np.max(np.abs(got - ref) / np.maximum(np.abs(ref), 1e-14)))


def _segment_bs(p, a, b):
    """Biot-Savart velocity at the points `p` (P, 3) of a straight vortex a -> b, unit circulation."""
    r1, r2 = p - a, p - b
    cross = np.cross(r1, r2)
    c2 = np.sum(cross * cross, axis=1)
    k = np.dot(b - a, (r1.T / np.linalg.norm(r1, axis=1)) - (r2.T / np.linalg.norm(r2, axis=1)))
    return cross * (k / c2)[:, None] / (4.0 * math.pi)


def _leg_bs(p, a, e):
    """Biot-Savart velocity of a half-infinite vortex from `a` to infinity along the unit `e`."""
    r = p - a
    cross = np.cross(e, r)
    c2 = np.sum(cross * cross, axis=1)
    k = 1.0 + (r @ e) / np.linalg.norm(r, axis=1)
    return cross * (k / c2)[:, None] / (4.0 * math.pi)


def _horseshoe_bs(p, start, end):
    """A horseshoe of unit circulation (right hand about start -> end): the legs go to +x."""
    ex = np.array([1.0, 0.0, 0.0])
    return _segment_bs(p, start, end) + _leg_bs(p, end, ex) - _leg_bs(p, start, ex)


M = np.diag([1.0, 1.0, -1.0])  # the reflection about calm water z = 0


def _image_horseshoe(p, start, end):
    """The negative image (phi = 0 on z = 0, `morch1992` biplane image): v(p) = -M v_real(M p)."""
    return -(M @ _horseshoe_bs(p @ M, start, end).T).T


# --- W1: the two spellings ------------------------------------------------------------------

def test_newman_and_havelock_agree():
    """`morch1992` Eq. 2.2.9 (Newman form, I2 + I3) against the Havelock form with the residue
    term not gated (hydrosandbox2 correction 3): the wave part of 4 pi G at 20 pairs, band W1."""
    dx, dy, zs = W1_PAIRS.T
    newman = wk.newman_wave_part(dx, dy, zs, 1.0)
    havelock = wk.havelock_wave_part(dx, dy, zs, 1.0)
    worst = _rel(newman, havelock)
    assert worst < W1_BAND, f"the two spellings are {worst:.3e} apart (band {W1_BAND:.0e})"
    # Each spelling is converged on its own: a finer rule moves it by much less than the band.
    assert _rel(wk.newman_wave_part(dx, dy, zs, 1.0, n_theta=2 * wk.N_THETA), newman) < 0.1 * W1_BAND
    assert _rel(wk.havelock_wave_part(dx, dy, zs, 1.0, n_theta=2 * wk.N_HAVELOCK), havelock) \
        < 0.1 * W1_BAND


def test_app_a_is_the_sheet_integral_of_the_source_kernel():
    """App. A (the integral over the trailing sheet in closed form) against a quadrature over xi of
    the eta and zeta derivatives of the source-level Newman kernel (d/deta = -d/d(dy)). The xi
    rule is graded and reaches xi = 4000 / k0; the tail beyond falls as 1 / xi^2. The zeta band
    is relative to dI/dzeta; the eta band is relative to the larger of the two components, as
    dI/deta is 0 at dy = 0."""
    for x, dy, zs in ((3.0, 0.0, -0.8), (6.0, 1.5, -1.2), (-2.5, 0.7, -0.6), (0.4, -0.5, -1.0)):
        closed = wk.wave_part_d1(np.array([x]), np.array([dy]), np.array([zs]), 1.0)[0]
        edges = np.concatenate([[0.0], np.geomspace(0.02, 4000.0, 60)])
        if x > 0.0:
            edges = np.unique(np.concatenate([edges, [x]]))
        g, gw = np.polynomial.legendre.leggauss(24)
        mid, rad = 0.5 * (edges[1:] + edges[:-1]), 0.5 * (edges[1:] - edges[:-1])
        xi = (mid[:, None] + rad[:, None] * g).ravel()
        w = (rad[:, None] * gw).ravel()
        h = 1e-4
        numeric = np.zeros(2)
        for k, (step_y, step_z, sign) in enumerate(((h, 0.0, -1.0), (0.0, h, 1.0))):
            up = wk.newman_wave_part(x - xi, np.full_like(xi, dy + step_y),
                                     np.full_like(xi, zs + step_z), 1.0)
            dn = wk.newman_wave_part(x - xi, np.full_like(xi, dy - step_y),
                                     np.full_like(xi, zs - step_z), 1.0)
            numeric[k] = sign * float(np.sum(w * (up - dn) / (2.0 * h)))
        assert numeric[1] == pytest.approx(closed[1], rel=1e-5), (x, dy, zs, numeric, closed)
        assert abs(numeric[0] - closed[0]) <= 1e-5 * np.max(np.abs(closed)), \
            (x, dy, zs, numeric, closed)


# --- W1: the far-downstream identity ---------------------------------------------------------

def _image_far_d2(dy, zs):
    """d2 I1 of the biplane image far downstream, by hand from `morch1992` App. A (A2), (A3):
    the image halves tend to -2 dy / D and 2 zs / D (D = dy^2 + zs^2); their y and z derivatives
    give rows (d/deta, d/dzeta) and columns (x, y, z)."""
    d = dy * dy + zs * zs
    out = np.zeros(dy.shape + (2, 3))
    out[..., 0, 1] = 2.0 * (dy * dy - zs * zs) / d**2
    out[..., 0, 2] = 4.0 * dy * zs / d**2
    out[..., 1, 1] = -4.0 * dy * zs / d**2
    out[..., 1, 2] = 2.0 * (dy * dy - zs * zs) / d**2
    return out


FAR_CASES = np.array([(0.0, -1.0), (0.8, -1.0), (-2.0, -0.5), (0.3, -3.0), (4.0, -0.2)])


def test_far_downstream_mean_is_minus_two_biplane_images():
    """`morch1992` §2.2.3: far downstream the mean of the wave part is minus two times the biplane
    image. `far_downstream_d2` is the x -> infinity mean of `wave_part_d2` (the terms in v0 and
    the train phase go to 0) and uses the same I2 and I3 functions."""
    dy, zs = FAR_CASES.T
    for k0 in (1.0, 3.0):
        wave = wk.far_downstream_d2(dy, zs, k0)
        target = -2.0 * _image_far_d2(dy, zs)
        scale = np.max(np.abs(target), axis=(1, 2), keepdims=True)
        worst = float(np.max(np.abs(wave - target) / scale))
        assert worst < 1e-7, f"k0={k0}: far mean is {worst:.3e} of the image scale off"
    # The closed form is the limit of the kernel: the mean over one transverse wave length of
    # wave_part_d2 far downstream tends to it.
    xs = 300.0 + 2.0 * math.pi * np.arange(64) / 64
    for dyv, zsv in ((0.0, -1.0), (0.8, -1.0)):
        d2 = wk.wave_part_d2(xs, np.full_like(xs, dyv), np.full_like(xs, zsv), 1.0)
        mean = d2.mean(axis=0)
        far = wk.far_downstream_d2(np.array([dyv]), np.array([zsv]), 1.0)[0]
        assert np.max(np.abs(mean - far)) < 1e-3 * np.max(np.abs(far)), (dyv, mean, far)


# --- W1: the free-surface condition ----------------------------------------------------------

def _total_potential(x, y, z, zeta, k0, whole=1.0):
    """4 pi G: the Rankine pair of `morch1992` Eq. 2.2.9 plus the wave part (times `whole`)."""
    x, y, z = (np.atleast_1d(np.asarray(v, float)) for v in (x, y, z))
    rankine = (1.0 / np.sqrt(x**2 + y**2 + (z - zeta) ** 2)
               - 1.0 / np.sqrt(x**2 + y**2 + (z + zeta) ** 2))
    return rankine + whole * wk.newman_wave_part(x, y, z + zeta, k0)


def _residual(x, y, d, whole=1.0):
    """phi_xx + k0 phi_z at (x, y, 0) by central differences of step d, over |phi_xx| + k0 |phi_z|
    (the size of the two terms of the condition)."""
    def f(xx, zz):
        return float(_total_potential(xx, y, zz, -0.5, 1.0, whole)[0])
    fxx = (f(x + d, 0.0) - 2.0 * f(x, 0.0) + f(x - d, 0.0)) / d**2
    fz = (f(x, d) - f(x, -d)) / (2.0 * d)     # on the plane; z + zeta < 0 still holds
    return abs(fxx + fz) / (abs(fxx) + abs(fz))


def test_free_surface_condition_holds():
    """phi_xx + k0 phi_z = 0 on z = 0 (`morch1992` Eq. 2.2.6 via Eq. 2.2.9): the residual of
    central differences falls as O(d^2) (each halving of d takes it below 0.3 of its value), to
    below 1e-3 of the terms at d = 0.01. Control: with the whole wave part doubled the residual
    stops falling (the condition is linear, but the Rankine pair is not doubled)."""
    for x, y in ((0.8, 0.3), (3.0, 1.0), (2.0, 0.0), (-1.5, 0.5)):
        seq = [_residual(x, y, d) for d in (0.08, 0.04, 0.02, 0.01)]
        for prev, nxt in itertools.pairwise(seq):
            assert nxt < 0.3 * prev, (x, y, seq)
        assert seq[-1] < 1e-3, (x, y, seq)
        doubled = [_residual(x, y, d, whole=2.0) for d in (0.02, 0.01)]
        assert doubled[1] > 0.8 * doubled[0], (x, y, doubled)
        assert doubled[1] > 5.0 * seq[-1], (x, y, doubled, seq)


# --- W1: the two Froude limits ---------------------------------------------------------------

SEG_START = np.array([0.0, -1.0, -1.0 - math.tan(math.radians(20.0))])
SEG_END = np.array([0.0, 1.0, -1.0 + math.tan(math.radians(20.0))])
RECEIVERS = np.array([[2.0, 0.3, -1.2], [-1.5, 0.5, -0.9], [0.7, -1.6, -1.4], [4.0, 0.0, -0.8]])


def test_k0_to_zero_gives_the_negative_image_limit():
    """`morch1992` §2.2.3: at high speed (k0 -> 0, infinite Froude number) phi = 0 on z = 0, the
    foil and its biplane (negative) image; the wave part goes to 0. Measured at the velocity
    level of a dihedral segment, against the Biot-Savart image of its horseshoe."""
    image = _image_horseshoe(RECEIVERS, SEG_START, SEG_END)
    shares = []
    for k0 in (1e-2, 1e-3, 1e-4, 1e-5):
        wave = wk.segment_wave_velocity(RECEIVERS, SEG_START, SEG_END, k0, span_points=24)
        shares.append(float(np.max(np.linalg.norm(wave, axis=1) / np.linalg.norm(image, axis=1))))
    for prev, nxt in itertools.pairwise(shares):
        assert nxt < 0.2 * prev, shares
    assert shares[-1] < 1e-3, shares


def test_k0_to_infinity_gives_the_rigid_lid():
    """`morch1992` §2.2.3: at low speed (k0 -> infinity) dphi/dz = 0 on z = 0, the wall image, and
    the wave part is minus two times the biplane image. At the velocity level of a dihedral
    segment: wave -> -2 x (Biot-Savart negative image of the horseshoe), all three components.
    This pins the sign of the circulation (right hand about start -> end), beta and 1/(4 pi)."""
    target = -2.0 * _image_horseshoe(RECEIVERS, SEG_START, SEG_END)
    norm = np.linalg.norm(target, axis=1)
    errs = []
    for k0 in (4.0, 16.0, 64.0):
        wave = wk.segment_wave_velocity(RECEIVERS, SEG_START, SEG_END, k0, span_points=24)
        errs.append(float(np.max(np.linalg.norm(wave - target, axis=1) / norm)))
    for prev, nxt in itertools.pairwise(errs):
        assert nxt < 0.5 * prev, errs
    assert errs[-1] < 2e-2, errs


# --- W1: the radiation condition --------------------------------------------------------------

def test_waves_only_downstream():
    """No wave train upstream: far upstream the wave part is monotone in x, far downstream it
    turns over again and again (`morch1992` App. A: I3 = 0 for x < 0). Source level and d2."""
    span = np.linspace(4.0 * math.pi, 10.0 * math.pi, 400)
    zero = np.zeros_like(span)
    zs = np.full_like(span, -1.0)

    def turns(a):
        return int(np.sum(np.diff(np.sign(np.diff(a))) != 0))

    for down, up in (
        (wk.newman_wave_part(span, zero, zs, 1.0), wk.newman_wave_part(-span, zero, zs, 1.0)),
        (wk.wave_part_d2(span, zero + 0.5, zs, 1.0)[:, 1, 2],
         wk.wave_part_d2(-span, zero + 0.5, zs, 1.0)[:, 1, 2]),
    ):
        assert turns(down) >= 4
        assert turns(up) == 0


# --- W1: App. B and the x column against App. A -----------------------------------------------

FD_CASES = ((2.0, 0.8, -1.0), (-1.5, 0.6, -1.0), (4.0, 0.0, -1.3), (0.6, -1.7, -0.7),
            (0.05, 0.4, -0.6), (1.2, 2.5, -0.3))


def _fd_d2(x, y, zs, k0, h=1e-3):
    """Central differences of App. A (dI/deta, dI/dzeta) in the field directions x, y, z."""
    out = np.zeros((2, 3))
    for j in range(3):
        off = np.zeros(3)
        off[j] = h
        plus = wk.wave_part_d1(np.array([x + off[0]]), np.array([y + off[1]]),
                               np.array([zs + off[2]]), k0)[0]
        minus = wk.wave_part_d1(np.array([x - off[0]]), np.array([y - off[1]]),
                                np.array([zs - off[2]]), k0)[0]
        out[:, j] = (plus - minus) / (2.0 * h)
    return out


def _worst_against_fd(cases=FD_CASES):
    worst = 0.0
    for x, y, zs in cases:
        d2 = wk.wave_part_d2(np.array([x]), np.array([y]), np.array([zs]), 1.0)[0]
        fd = _fd_d2(x, y, zs, 1.0)
        worst = max(worst, float(np.max(np.abs(d2 - fd)) / np.max(np.abs(fd))))
    return worst


FD_BAND = 1e-5


def test_x_column_and_app_b_equal_finite_differences_of_app_a(monkeypatch):
    """App. B (with the correction +2/v1) and the x column (not in `morch1992`) against central
    differences of App. A. Also B6 = -B7 (the pair depends on y - eta and z + zeta only).
    Control: the printed App. B (+2/v0) fails by much more than the band."""
    assert _worst_against_fd() < FD_BAND
    for x, y, zs in FD_CASES:
        d2 = wk.wave_part_d2(np.array([x]), np.array([y]), np.array([zs]), 1.0)[0]
        assert d2[1, 1] == pytest.approx(-d2[0, 2], rel=1e-12, abs=1e-15)

    def printed(je0, je1, jp0, jp1):
        return je0 - 2.0 * je1 - jp0 + 2.0 * jp0
    monkeypatch.setattr(wk, "_b_downstream", printed)
    assert _worst_against_fd() > 100.0 * FD_BAND


def test_d2_is_continuous_through_dx_zero_and_dy_zero():
    """dx = 0 is the usual lattice pair (an unswept foil): the six entries are continuous there
    (the jump of the I3 x column is an odd integral in t, so 0), and at dy = 0."""
    eps = 1e-7
    for y, zs in ((0.7, -0.9), (0.0, -0.5), (-2.0, -1.4)):
        at = wk.wave_part_d2(np.array([-eps, 0.0, eps]), np.full(3, y), np.full(3, zs), 1.0)
        scale = np.max(np.abs(at[1]))
        assert np.max(np.abs(at[0] - at[1])) < 1e-5 * scale, (y, zs)
        assert np.max(np.abs(at[2] - at[1])) < 1e-5 * scale, (y, zs)
    for x in (-1.0, 0.0, 2.0):
        at = wk.wave_part_d2(np.full(3, x), np.array([-eps, 0.0, eps]), np.full(3, -0.8), 1.0)
        scale = np.max(np.abs(at[1]))
        assert np.max(np.abs(at[0] - at[1])) < 1e-5 * scale, x
        assert np.max(np.abs(at[2] - at[1])) < 1e-5 * scale, x


# --- planted faults ----------------------------------------------------------------------------

def test_planted_sign_flip_or_halved_train_fails_an_identity(monkeypatch):
    """(1) The main-text sign of u (`morch1992` Eq. 2.2.9 prints +i k0 |x - xi| sec theta; App. A
    has -i) breaks the spellings identity. (2) A halved wave train breaks the far-downstream
    identity. Both plants act on the functions that `wave_part_d2` itself calls."""
    dx, dy, zs = W1_PAIRS.T
    havelock = wk.havelock_wave_part(dx, dy, zs, 1.0)
    good = wk._train_phase
    with monkeypatch.context() as m:
        m.setattr(wk, "_train_phase", lambda x, q: np.conj(good(x, q)))
        flipped = wk.newman_wave_part(dx, dy, zs, 1.0)
    assert _rel(flipped, havelock) > 100.0 * W1_BAND

    dyf, zsf = FAR_CASES.T
    target = -2.0 * _image_far_d2(dyf, zsf)
    scale = np.max(np.abs(target), axis=(1, 2), keepdims=True)
    full = wk._i3_d2_unit
    monkeypatch.setattr(wk, "_i3_d2_unit", lambda *a, **k: 0.5 * full(*a, **k))
    halved = wk.far_downstream_d2(dyf, zsf, 1.0)
    assert float(np.max(np.abs(halved - target) / scale)) > 1e-2


def test_i2_pole_position_sign(monkeypatch):
    """The interior pole of the I2 velocity forms is where v1 = 0: tan(theta*) = -(z + zeta) /
    |y - eta| > 0 (hydrosandbox2). The page of `godo2023` §2.8 prints arctan(-(z+zeta)/|y-eta|),
    the same pole; the corpus text layer reads arctan(-|(z+zeta)/(y-eta)|), the opposite sign.
    The identities decide: the pole at +theta* passes, the pole at -theta* fails."""
    a, b = np.array([-1.0, -0.3]), np.array([0.8, 2.0])
    ts = wk._i2_pole(a, b)
    assert np.all(ts > 0.0)
    v1 = np.cos(ts) * (a * np.cos(ts) + b * np.sin(ts))
    assert np.max(np.abs(v1)) < 1e-15
    assert _worst_against_fd() < FD_BAND

    good = wk._i2_pole
    monkeypatch.setattr(wk, "_i2_pole", lambda a, b: -good(a, b))
    downstream = tuple(c for c in FD_CASES if c[0] > 0.0 and c[1] != 0.0)
    assert _worst_against_fd(downstream) > 100.0 * FD_BAND


# --- the parts that replace scipy and set the default rule -------------------------------------

def test_e1_scaled_matches_its_integral_and_its_branch():
    """exp(w) E1(w) without scipy: against int_0^inf exp(-t) / (w + t) dt (Gauss-Laguerre for
    Re w > 0 and away from 0, composite Gauss-Legendre for Re w < 0), refused for Im w < 0, against the branch from above on the negative real axis
    (Im = -pi exp(w), from E1(-x + i0) = -Ei(x) - i pi), and continuous at the seams of its
    three regions (|w| = 5, |w| = 40 and Re w = -2 |Im w|)."""
    t, wt = np.polynomial.laguerre.laggauss(120)
    w = np.array([2.0, 3.0 + 2.0j, 12.0j + 6.0, 30.0 + 1.0j, 45.0 + 20.0j, 4.0 + 0.5j])
    ref = np.array([np.sum(wt / (wi + t)) for wi in w])
    assert _rel(wk._e1_scaled(w), ref) < 1e-12

    # Re w < 0, |Im w| >= 4: the pole t = -w of the integrand is near the axis for Gauss-Laguerre,
    # so the reference is composite Gauss-Legendre on [0, 120] (e^-120 tail). 400 and 800 panels
    # agree to 2e-16; the kernel agrees to 7e-16.
    g, gw = np.polynomial.legendre.leggauss(40)
    edges = np.linspace(0.0, 120.0, 401)
    mid, rad = 0.5 * (edges[1:] + edges[:-1]), 0.5 * (edges[1:] - edges[:-1])
    tl, wl = (mid[:, None] + rad[:, None] * g).ravel(), (rad[:, None] * gw).ravel()
    w = np.array([-3.0 + 4.0j, -1.0 + 4.0j, -10.0 + 5.0j, -12.0 + 4.5j, -25.0 + 6.0j, -30.0 + 40.0j,
                  -60.0 + 4.0j])
    ref = np.array([np.sum(wl * np.exp(-tl) / (wi + tl)) for wi in w])
    assert _rel(wk._e1_scaled(w), ref) < 1e-12
    with pytest.raises(ValueError, match="Im w >= 0"):
        wk._e1_scaled(np.array([-4.0 - 6.0j]))

    x = np.array([0.3, 2.0, 4.9, 5.1, 12.0, 39.0, 41.0, 80.0])
    neg = wk._e1_scaled(-x + 0.0j)
    assert np.all(np.isfinite(neg))
    # Relative to |value|: beyond |w| = 40 the term pi e^-x is below fp64 against the real part.
    assert np.all(np.abs(neg.imag + math.pi * np.exp(-x)) <= 1e-12 * np.abs(neg))
    assert np.all(wk._e1_scaled(-x - 0.0j) == neg)   # -0.0 is read as +0

    for r in (5.0, 40.0):
        for phi in (0.1, 1.0, 1.7, 2.5, 3.0):
            pair = r * np.exp(1j * phi) * np.array([1.0 - 1e-12, 1.0 + 1e-12])
            got = wk._e1_scaled(pair)
            assert abs(got[0] - got[1]) < 1e-11 * abs(got[0]), (r, phi)
    for r in (8.0, 25.0):
        phi = math.pi - math.atan(0.5)
        pair = r * np.exp(1j * np.array([phi - 1e-12, phi + 1e-12]))
        got = wk._e1_scaled(pair)
        assert abs(got[0] - got[1]) < 1e-11 * abs(got[0]), r


def test_wave_part_d2_is_converged_at_its_default_rule():
    """Doubling the I2 rule and the I3 panels moves wave_part_d2 by much less than the W2 band
    (1e-3) of the table, from the shallow end (k0 (z + zeta) = -0.01) to the deep end (-88). The
    last pair (|dy / (z + zeta)| = 200) is past the cap of the real t rule; the contour takes it."""
    pairs = np.array([(dx, dy, zs) for dx in (-3.0, 0.0, 0.2, 2.5) for dy in (0.0, 1.0, 4.0)
                      for zs in (-0.1, -0.3, -2.0, -20.0, -88.0)]
                     + [(dx, dy, -0.01) for dx in (-0.5, 0.0, 0.3) for dy in (0.0, 0.2)]
                     + [(0.2, 4.0, -0.02)])
    dx, dy, zs = pairs.T
    base = wk.wave_part_d2(dx, dy, zs, 1.0)
    fine = wk.wave_part_d2(dx, dy, zs, 1.0, n_theta=2 * wk.N_THETA, t_panels_per_wave=4.0)
    scale = np.max(np.abs(fine), axis=(1, 2))
    worst = float(np.max(np.max(np.abs(base - fine), axis=(1, 2)) / scale))
    assert worst < 1e-6, worst


# --- I3: the hally1994 contour against the real t rule -----------------------------------------

def _worst_per_pair(got, ref):
    """Largest difference of each pair over its largest component, then the worst pair."""
    n = got.shape[0]
    return float(np.max(np.abs(got - ref).reshape(n, -1).max(axis=1)
                        / np.abs(ref).reshape(n, -1).max(axis=1)))


CONTOUR_BAND = 1e-9
"""Contour against the real t rule (both valid). Measured: 2.2e-12 (d1), 6.4e-13 (d2), 2.3e-13
(source), 1e-15 (far): the fp64 floor of the sums, with a margin."""


def test_contour_equals_the_real_rule_where_both_are_valid():
    """The hally1994 contour and the real t rule are two paths of one integral (Cauchy): on a grid
    of pairs where the real rule is inside its cap (at 4 panels per wave), all forms agree."""
    grid = np.array([(dx, dy, zs) for dx in (0.05, 0.4, 1.5, 4.0, 9.0)
                     for dy in (0.0, 0.3, -1.2, 5.0) for zs in (-0.05, -0.3, -1.5, -6.0)])
    need, _ = wk._real_need(grid[:, 0], np.abs(grid[:, 1]), -grid[:, 2], 4.0)
    dx, dy, zs = grid[wk._pow2(need, 4.0) <= wk.T_PANELS_MAX].T
    assert dx.size == 75
    for fn in (wk._i3_d2_unit, wk._i3_d1_unit, wk._i3_source_unit):
        real = fn(dx, dy, zs, rule="real", per_wave=4.0)
        contour = fn(dx, dy, zs, rule="contour")
        assert _worst_per_pair(contour, real) < CONTOUR_BAND, fn.__name__
    real = wk._i3_d2_unit(dx, dy, zs, far=True, rule="real", per_wave=4.0)
    contour = wk._i3_d2_unit(dx, dy, zs, far=True, rule="contour")
    assert _worst_per_pair(contour, real) < CONTOUR_BAND


def test_planted_train_sign_in_the_contour_fails(monkeypatch):
    """The contour has its own exponent; with the train phase sign flipped there (Eq. 2.2.9 as
    printed) it no longer equals the real rule."""
    real_exponent = wk._exponent

    def flipped(t, x, y, depth):
        u, q = real_exponent(t, x, y, depth)
        return u + 2j * x * q, q

    dx, dy, zs = np.array([1.5, 4.0]), np.array([0.3, -1.2]), np.array([-0.3, -0.3])
    real = wk._i3_d2_unit(dx, dy, zs, rule="real", per_wave=4.0)
    monkeypatch.setattr(wk, "_exponent", flipped)
    assert _worst_per_pair(wk._i3_d2_unit(dx, dy, zs, rule="contour"), real) > 1e-2


ALONE_BAND = 1e-12
"""A pair alone against the same pair in a batch. Measured in the review of task 8: up to 4.0e-14
(I3 contour) and 1.1e-13 (I2) relative; the sums of NumPy over a row can take another order."""


def test_contour_reaches_the_shallow_wide_corner():
    """zsum = -2 mm, |dy| up to 6 m, dx in +-5 m, k0 0.5 to 6: the real t rule needs up to 131072
    panels there (past its cap); the contour is converged (doubling its panels moves the result by
    3e-11 or less, measured; dx = 0.01 and 0.1 m, where the steady and train parts cancel,
    included) and `pair_cost` is finite. A contour pair alone gives the value it has in a mixed
    batch to `ALONE_BAND`: its rule is from the pair alone, but the NumPy sums are not always the
    same bits."""
    dxs = np.concatenate([np.linspace(-5.0, 5.0, 11), [0.01, 0.1]])
    dys = (0.0, 1e-3, 0.01, 0.1, 0.5, 1.5, 3.0, 6.0, -6.0)
    dx, dy = np.array(list(itertools.product(dxs, dys))).T
    zs = np.full(dx.shape, -0.002)
    for k0 in (0.5, 2.0, 6.0):
        need, _ = wk._real_need(k0 * np.maximum(dx, 0.0), k0 * np.abs(dy), -k0 * zs, 2.0)
        assert wk._pow2(need, 4.0).max() > wk.T_PANELS_MAX
        cost = wk.pair_cost(dx, dy, zs, k0)
        assert np.all(np.isfinite(cost)) and np.all(cost[dx <= 0.0] == 0.0)
        base = wk.wave_part_d2(dx, dy, zs, k0)
        fine = wk.wave_part_d2(dx, dy, zs, k0, t_panels_per_wave=4.0)
        assert _worst_per_pair(base, fine) < CONTOUR_BAND, k0
        alone = wk.wave_part_d2(dx[-5:-4], dy[-5:-4], zs[-5:-4], k0)     # (0.1, 0.5): contour
        assert _worst_per_pair(alone, base[-5:-4]) < ALONE_BAND


def test_no_valid_rule_raises_and_pair_cost_shows_it():
    """hally1994 §2: the contour fails with the source on the surface and the receiver directly
    downstream. Far past the 1 mm depth floor (k0 |zsum| = 1e-14, dy = 0) neither rule is valid:
    ValueError, and `pair_cost` is inf. At 1e-8 the contour still holds."""
    args = (np.array([30.0]), np.array([0.0]), np.array([-1e-14]))
    with pytest.raises(ValueError, match="hally1994"):
        wk.wave_part_d2(*args, 1.0)
    assert np.isinf(wk.pair_cost(*args, 1.0)[0])
    assert np.isfinite(wk.pair_cost(np.array([30.0]), np.array([0.0]), np.array([-1e-8]), 1.0)[0])


def test_pair_cost_follows_the_rule_switch():
    """Below `CONTOUR_SWITCH` the cost is the real rule (panels x 8); past it the contour
    (2 halves x 2 parts, the panels of each leg x 8, a leg of no length 0); upstream 0."""
    dx, dy, zs = np.array([1.0, 0.2, -1.0]), np.array([0.5, 4.0, 0.5]), np.array([-1.0, -0.02, -1.0])
    need, _ = wk._real_need(dx[:2], np.abs(dy[:2]), -zs[:2], wk.T_PANELS_PER_WAVE)
    assert need[0] <= wk.CONTOUR_SWITCH < need[1]
    cost = wk.pair_cost(dx, dy, zs, 1.0)
    assert cost[0] == wk._pow2(need[:1], 4.0)[0] * 8
    assert cost[1] % 8 == 0 and cost[1] < wk._pow2(need[1:2], 4.0)[0] * 8
    assert cost[2] == 0.0


def test_pair_cost_equals_the_contour_nodes_evaluated(monkeypatch):
    """`pair_cost` is the real work: on contour pairs it equals the count of integrand nodes that
    `wave_part_d2` evaluates on the contour (the 2-D calls of `_exponent`; the 3-D calls size the
    rule). A leg of no length is not evaluated: the steady contour (x = 0) of a pair with
    |t_s| <= 0.5 has one leg, so its cost is below 4 legs at the largest count."""
    nodes = []
    real_exponent = wk._exponent

    def counted(t, x, y, depth):
        if t.ndim == 2:
            nodes.append(t.size)
        return real_exponent(t, x, y, depth)

    monkeypatch.setattr(wk, "_exponent", counted)
    for dx, dy, zs in ((0.2, 4.0, -0.02), (3.0, 1.5, -0.002), (0.1, 0.5, -0.002)):
        args = np.array([dx]), np.array([dy]), np.array([zs])
        need, _ = wk._real_need(args[0], np.abs(args[1]), -args[2], wk.T_PANELS_PER_WAVE)
        assert need[0] > wk.CONTOUR_SWITCH
        nodes.clear()
        cost = wk.pair_cost(*args, 1.0)[0]
        assert not nodes                       # pair_cost sizes the rule only
        wk.wave_part_d2(*args, 1.0)
        assert sum(nodes) == cost, (dx, dy, zs, sum(nodes), cost)
    starts, _, n, ok, _ = wk._contour_rule(np.zeros(1), np.array([4.0]), np.array([0.02]),
                                           wk.T_PANELS_PER_WAVE)
    assert ok[0] and np.count_nonzero(n[0]) < starts.shape[1]


def test_a_fine_i2_rule_does_not_reach_past_the_ends():
    """n_theta 700: the graded map puts end nodes 1 ulp past +-pi/2 (cos theta = -1.6e-16, so
    Im v0 < 0 and the E1 guard raised at 650 and more). The clip keeps the rule valid; the value
    moves by less than 1e-6 from the default rule."""
    pairs = np.array([(dx, dy, zs) for dx in (-1.0, 0.0, 1.5) for dy in (0.0, 0.7)
                      for zs in (-0.05, -1.0, -6.0)])
    dx, dy, zs = pairs.T
    fine = wk.wave_part_d2(dx, dy, zs, 1.0, n_theta=700)
    assert np.all(np.isfinite(fine))
    assert _worst_per_pair(wk.wave_part_d2(dx, dy, zs, 1.0), fine) < 1e-6
