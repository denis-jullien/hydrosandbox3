"""The direct fp64 wave kernel of the free surface (free-surface design 5.5): `morch1992` I2 + I3.

`morch1992` Eq. 2.2.15 writes the potential of a lifting line under a linearised free surface
(deep water, `k0 = g / U^2`) as three parts: I1 (the line and its biplane mirror), I2 (local
waves) and I3 (the wave train, downstream only). The negative image of design 5.2 is I1, so this
module gives I2 + I3 only. I1 here would count the image two times.

Frame of `morch1992` Fig. 2.2.1: z up, calm water at z = 0, x downstream (along U), y right
handed. A pair is a receiver (x, y, z) and a source (xi, eta, zeta), both under the plane:
`dx = x - xi`, `dy = y - eta`, `zsum = z + zeta < 0`. The kernel is fp64 NumPy. It is for the
build of the wave table and for checks, never for the step.

The parts (each in the dimensionless arguments `k0 dx`, `k0 dy`, `k0 zsum`, then scaled):

- `wave_part_d2`: `d2 I / d(eta, zeta) d(x, y, z)`, `morch1992` App. B (B5-B12) plus the x
  column, times `k0^2`. `morch1992` §2.5 drops the x column as second order; on a lattice a
  spanwise circulation times u gives a vertical force, so it is kept. Its two terms are the x
  derivatives of App. A (`dv0/dx = i k0 cos(theta) sgn(x)`, `dA/dx = i k0 sec(theta) e^(a')
  e^(-i k0 x sec(theta))`).
- `segment_wave_velocity`: the velocity of one bound segment per unit circulation,
  `morch1992` Eq. 2.2.14 (with I1 dropped) differentiated, as Eq. 2.5.2-2.5.3 use it.
- `wave_part_d1`: App. A (`dI/deta`, `dI/dzeta`), for the checks.
- `newman_wave_part`: the source level of Eq. 2.2.9 (Newman form), for the checks.
- `havelock_wave_part`: the same source level in the Havelock form (hydrosandbox2, ported):
  the second spelling, the arbiter of check W1.
- `far_downstream_d2`: the x -> infinity mean of `wave_part_d2` (`morch1992` §2.2.3).

Three corrections to the printed equations (hydrosandbox2 found them; the checks hold them):

1. `morch1992` App. B prints `B = [e^v0 E1(v0) - 1/v0 - 2 e^v1 E1(v1) + 2/v0]` for x >= 0. The
   last term is `+2/v1`: B is `d/dv (e^v E1(v)) = e^v E1(v) - 1/v` applied to the App. A bracket
   `[e^v0 E1(v0) - 2 e^v1 E1(v1)]` (see `_b_downstream`). fcs-sandbox2 claims the same finding.
2. `morch1992` Eq. 2.2.9 prints `u = ... + i k0 |x - xi| sec(theta)`; App. A prints `- i k0 |x -
   xi| sec(theta)`. App. A is used: only it integrates over the sheet to the App. A factor
   `(1 - e^(-i k0 x sec(theta)))`. `hally1994` Eq. 1-2 (text layer; the corpus has no page
   image) has the same sign. Check W1 holds it (`_train_phase`).
3. No factor-2 fault: the wave train keeps the coefficient `i 4 k0` of `morch1992` Eq. 2.2.9
   (`hally1994` Eq. 1 also has `4i`). The Havelock code of the first hydrosandbox
   (`foil_sandbox_warp2`) gated its residue term to upstream and so halved the train downstream;
   `havelock_wave_part` here has the residue term not gated. The far-downstream identity of
   `morch1992` §2.2.3 holds the size.

Quadrature (numerical method, not physics):

- I2: the velocity forms have a real pole where `v1 = 0`, at `theta* = arctan(-(z + zeta) /
  |y - eta|)` in (0, pi/2] (`_i2_pole`), and a near pole where `v0` is small (the receiver near
  the plane x = xi). Pole subtraction: `v1 = k0 cos(theta) R sin(theta - theta*)` and `v0 = k0
  cos(theta) (R sin(theta - theta*) + i |x|)`, with `R = |(z + zeta, |y - eta|)|`. The function
  `P(theta*) cos(theta - theta*)` is taken out of the numerator and integrated in closed form:
  its principal value over a full period of cot is 0, and the v0 term is `(P*/R) [log(R
  cos(theta*) + i|x|) - log(-R cos(theta*) + i|x|)]` (the path stays in Im >= 0, the side of
  `morch1992` App. A). The rest is smooth. Gauss-Legendre on each side of `theta*`, with the map
  `u^3 / (u^3 + (1 - u)^3)` to put nodes near the ends, where `e^v E1(v)` has its log (no source
  for the map; cost if wrong: slower convergence, which `test_wave_part_d2_is_converged_at_its_
  default_rule` would show). Pole subtraction for I2 is the method claimed by fcs-sandbox2;
  this code is written again. The pole sign: `godo2023` §2.8 on its page prints `arctan(-(z +
  zeta) / |y - eta|)`, the same pole; the corpus text layer reads `arctan(-|(z + zeta) / (y -
  eta)|)`, the opposite sign (a corpus fault). The W1 identities chose +theta* (`test_i2_pole_
  position_sign`).
- I3: `t = tan(theta)` (`hally1994` Eq. 2, `godo2023` §2.8). The range is cut where `e^(k0 zsum
  (1 + t^2)) < e^-40`, and cut in equal panels of 8 Gauss-Legendre nodes, `T_PANELS_PER_WAVE`
  panels per wave of the phase and 8 panels per width of the Gauss envelope. The panel count is
  a power of 2 from the pair alone, so a pair does not depend on its batch. Upstream (`dx <= 0`)
  I3 is 0 and is not evaluated (`morch1992` App. A). A pair that needs more than
  `T_PANELS_MAX` panels raises ValueError: the real `t` axis cannot follow the phase. This is the
  case of a shallow pair far apart: the count is about `25.5 |dy / zsum| + 4.03 |k0 dx| /
  sqrt(|k0 zsum|)` (`|dy / zsum| > 161` raises when dx is small). The steepest descent contour of
  `hally1994` §2 is the remedy if the table needs it.

Cost: about 0.25 ms per pair at the default rule (one core, `|k0 dx|, |k0 dy| <= 3`,
`k0 zsum` from -3 to -0.05), most of it in `_e1_scaled`.

The depth floor (1 mm, `morch1992` §2.5) is applied by the caller: `zsum` must be < 0 here.
"""

from __future__ import annotations

import functools
import math

import numpy as np
from numpy.typing import ArrayLike, NDArray

__all__ = ["N_HAVELOCK", "N_THETA", "T_PANELS_MAX", "T_PANELS_PER_WAVE", "far_downstream_d2",
           "havelock_wave_part", "newman_wave_part", "segment_wave_velocity", "wave_part_d1",
           "wave_part_d2"]

N_THETA = 96
"""Gauss-Legendre nodes of the I2 rule on each side of the pole theta*. Measured against 600
nodes: 3e-10 relative or better at k0 (z + zeta) = -9, -20 and -88 (48 nodes gave 9e-4 at -88);
the convergence test holds it to 1e-6 from -0.01 to -88."""

N_HAVELOCK = 256
"""Gauss-Legendre nodes on each of the two panels of the Havelock rule (the arbiter)."""

T_PANELS_PER_WAVE = 2.0
"""Panels of the I3 `t` rule per wave of the phase (8 nodes each, so 16 nodes per wave)."""

T_PANELS_MAX = 4096
"""Largest panel count of the I3 `t` rule; a pair that needs more raises ValueError. With the
default rule a pair is accepted when `25.5 |dy / zsum| + 4.03 |k0 dx| / sqrt(|k0 zsum|) <= 4096`
(so `|dy / zsum| <= 161` when dx is small). At the cap a pair costs about 3 ms and a block of 512
pairs about 1.9 GB (measured)."""

_LOG_TOL = 40.0   # the I3 range ends where the Gauss envelope is below e^-40
_T_GL = 8         # Gauss-Legendre nodes per panel of the I3 rule
_CHUNK = 512      # pairs per block (memory of the (pairs, nodes) arrays)
_EULER = 0.5772156649015329


# --- exp(w) E1(w) -----------------------------------------------------------------------------

def _e1_scaled(w: ArrayLike) -> NDArray[np.complex128]:
    """`exp(w) E1(w)`, E1 the exponential integral of Abramowitz and Stegun (as `morch1992`
    §2.2.1 defines it), on the side Im w >= 0 of the cut.

    `morch1992` v1 is real and negative on part of the theta range; its path comes from Im v >= 0
    (`v` has `+ i k0 |x - xi| cos(theta)`), so the cut is taken from above: a zero imaginary part
    (also -0.0) is read as +0. Three regions, each checked against the others and against the
    integral `int_0^inf exp(-t) / (w + t) dt` in the tests:
    the power series `E1 = -gamma - log w - sum (-w)^k / (k k!)` for |w| <= 5 and for
    Re w < -2 Im w with |w| < 40; the continued fraction `1 / (w + 1 - 1 / (w + 3 - 4 / (w + 5 -
    ...)))` (200 terms, from the end) for 5 < |w| < 40 elsewhere; the asymptotic series
    `sum (-1)^k k! / w^(k + 1)`, cut at its smallest term, for |w| >= 40. Replaces
    `scipy.special.exp1` of hydrosandbox2 (no scipy in this repo)."""
    w = np.asarray(w, dtype=np.complex128)
    w = w.real + 1j * np.abs(w.imag)
    out = np.empty_like(w)
    r = np.abs(w)
    series = (r <= 5.0) | ((w.real < -2.0 * w.imag) & (r < 40.0))
    asym = (r >= 40.0) & ~series
    frac = ~series & ~asym
    if np.any(series):
        out[series] = _e1_series(w[series])
    if np.any(frac):
        out[frac] = _e1_fraction(w[frac])
    if np.any(asym):
        out[asym] = _e1_asymptotic(w[asym])
    return out


def _e1_series(w: NDArray[np.complex128]) -> NDArray[np.complex128]:
    term = np.ones_like(w)
    total = np.zeros_like(w)
    for k in range(1, 200):
        term = term * (-w) / k
        total = total + term / k
        if k % 10 == 0 and np.all(np.abs(term) <= 1e-17 * np.maximum(np.abs(total), 1e-300)):
            break
    with np.errstate(divide="ignore", invalid="ignore"):
        return np.exp(w) * (-_EULER - np.log(w) - total)


def _e1_fraction(w: NDArray[np.complex128], terms: int = 200) -> NDArray[np.complex128]:
    f = w + (2 * terms + 1)
    for k in range(terms, 0, -1):
        f = w + (2 * k - 1) - (k * k) / f
    return 1.0 / f


def _e1_asymptotic(w: NDArray[np.complex128]) -> NDArray[np.complex128]:
    term = 1.0 / w
    total = term.copy()
    size = np.abs(term)
    live = np.ones(w.shape, dtype=bool)
    for k in range(1, 80):
        term = term * (-k) / w
        a = np.abs(term)
        live &= a < size
        total = np.where(live, total + term, total)
        size = np.where(live, a, size)
        if not np.any(live):
            break
    return total


# --- I2: the rule and the pole -----------------------------------------------------------------

def _i2_pole(a: NDArray[np.float64], b: NDArray[np.float64]) -> NDArray[np.float64]:
    """The zero of `v1 = k0 cos(theta) (a cos(theta) + b sin(theta))` in (-pi/2, pi/2]:
    `theta* = arctan(-a / b)`, a = z + zeta < 0, b = |y - eta| >= 0. With b = 0 it is pi/2 (no
    pole inside the range)."""
    return np.arctan2(-a, b)


@functools.cache
def _graded(n: int) -> tuple[NDArray[np.float64], NDArray[np.float64]]:
    """Nodes and weights on (0, 1): Gauss-Legendre in u with the map u^3 / (u^3 + (1 - u)^3)."""
    g, gw = np.polynomial.legendre.leggauss(n)
    u = 0.5 * (g + 1.0)
    den = u**3 + (1.0 - u) ** 3
    return u**3 / den, 0.5 * gw * 3.0 * u**2 * (1.0 - u) ** 2 / den**2


def _i2_rule(a: NDArray[np.float64], b: NDArray[np.float64], n: int):
    """The offsets `delta = theta - theta*` and weights (P, 2n): one graded panel on each side of
    `theta* = _i2_pole(a, b)`. The offset is kept apart so that a node near the pole does not
    round onto it."""
    ts = _i2_pole(a, b)
    phi, wphi = _graded(n)
    left, right = ts + 0.5 * math.pi, 0.5 * math.pi - ts
    delta = np.concatenate([-left[:, None] * phi, right[:, None] * phi], axis=1)
    weight = np.concatenate([left[:, None] * wphi, right[:, None] * wphi], axis=1)
    return delta, weight, ts


def _b_downstream(je0, je1, jp0, jp1):
    """App. B bracket for x >= 0, as integrals of `[e^v0 E1(v0) - 1/v0] - 2 [e^v1 E1(v1) -
    1/v1]`: `+2/v1`, not the printed `+2/v0` (correction 1, `morch1992` App. B)."""
    return je0 - 2.0 * je1 - (jp0 - 2.0 * jp1)


def _b_upstream(je0, jp0):
    """App. B bracket for x < 0: `-[e^v0 E1(v0) - 1/v0]`."""
    return -(je0 - jp0)


class _I2:
    """The theta rule of one block of pairs (k0 = 1) and its integrals."""

    def __init__(self, dx, dy, zs, n, far):
        a, b = zs, np.abs(dy)
        delta, self.w, ts = _i2_rule(a, b, n)
        theta = ts[:, None] + delta
        self.c, self.s = np.cos(theta), np.sin(theta)
        self.cts, self.sts = np.cos(ts)[:, None], np.sin(ts)[:, None]
        self.cdiff = np.cos(delta)
        self.r = np.hypot(a, b)
        self.x = np.abs(dx)
        # a cos(theta) + b sin(theta) = cos(delta) D(theta*) + sin(delta) D'(theta*); at the true
        # pole D(theta*) = 0 (set exactly when it is only rounding) and D' = R.
        d0 = a * np.cos(ts) + b * np.sin(ts)
        d0 = np.where(np.abs(d0) <= 1e-13 * self.r, 0.0, d0)
        d1 = b * np.cos(ts) - a * np.sin(ts)
        self.den = np.cos(delta) * d0[:, None] + np.sin(delta) * d1[:, None]
        self.far = far
        self.e1 = _e1_scaled(self.c * self.den)                          # v1, real
        if not far:
            self.e0 = _e1_scaled(self.c * self.den + 1j * self.c * self.x[:, None])   # v0
            lim = self.r * self.cts[:, 0]
            with np.errstate(divide="ignore", invalid="ignore"):
                self.log0 = np.log(lim + 1j * self.x) - np.log(-lim + 1j * self.x)

    def sum(self, values):
        """The rule sum over theta. A node of weight 0 (the empty panel when b = 0, theta* =
        pi/2) is left out: its values can be 0/0 there."""
        with np.errstate(invalid="ignore"):
            return np.sum(np.where(self.w > 0.0, self.w * values, 0.0), axis=1)

    def parts(self, pfun):
        """`(int F e(v0), int F e(v1), int F / v0, PV int F / v1)` for `F = cos(theta) P(theta)`."""
        p = pfun(self.c, self.s)
        pstar = pfun(self.cts, self.sts)
        f = self.c * p
        num = p - pstar * self.cdiff
        with np.errstate(divide="ignore", invalid="ignore"):
            je1 = self.sum(f * self.e1)
            jp1 = self.sum(num / self.den)                            # closed-form PV part is 0
            if self.far:
                return 0.0, je1, 0.0, jp1
            je0 = self.sum(f * self.e0)
            near = pstar[:, 0] / self.r * self.log0
            near = np.where(pstar[:, 0] == 0.0, 0.0, near)
            jp0 = self.sum(num / (self.den + 1j * self.x[:, None])) + near
        return je0, je1, jp0, jp1


def _i2_d2_unit(dx, dy, zs, n, far=False):
    """I2 second derivatives at k0 = 1, (P, 2, 3): App. B (B5)-(B8) and the x column."""
    rule = _I2(dx, dy, zs, n, far)
    down = np.ones(dx.shape, bool) if far else dx >= 0.0
    out = np.zeros(dx.shape + (2, 3))
    k = 2.0 / math.pi
    for (i, j), pfun, coef in (((0, 1), lambda c, s: c * s * s, -k),                  # B5
                               ((0, 2), lambda c, s: c * c * s, -k * np.sign(dy)),   # B6
                               ((1, 2), lambda c, s: c**3, k)):                       # B8
        je0, je1, jp0, jp1 = rule.parts(pfun)
        val = _b_downstream(je0, je1, jp0, jp1)
        if not far:
            val = np.where(down, val, _b_upstream(je0, jp0))
        out[:, i, j] = coef * np.real(val)
    out[:, 1, 1] = -out[:, 0, 2]                                                      # B7 = -B6
    if not far:
        # x column: d/dx of the App. A bracket is (e^v0 E1(v0) - 1/v0) i k0 cos(theta) on both
        # sides (upstream the bracket and sgn(x) each give a minus).
        for i, pfun, coef in ((0, lambda c, s: c * s, k * np.sign(-dy)),
                              (1, lambda c, s: c * c, k)):
            je0, _, jp0, _ = rule.parts(pfun)
            out[:, i, 0] = coef * np.real(1j * (je0 - jp0))
    return out


def _i2_d1_unit(dx, dy, zs, n):
    """App. A dI2/deta and dI2/dzeta at k0 = 1, (P, 2)."""
    rule = _I2(dx, dy, zs, n, False)
    with np.errstate(invalid="ignore"):   # inf at the nodes of weight 0; `rule.sum` drops them
        bracket = np.where((dx >= 0.0)[:, None], rule.e0 - 2.0 * rule.e1, -rule.e0)
    k = 2.0 / math.pi
    eta = k * np.sign(-dy) * np.real(rule.sum(rule.c * rule.s * bracket))
    zeta = k * np.real(rule.sum(rule.c * rule.c * bracket))
    return np.stack([eta, zeta], axis=1)


def _i2_source_unit(dx, dy, zs, n):
    """Eq. 2.2.9 local term at k0 = 1: Re{(2 i / pi) int cos(theta) e^v E1(v) dtheta}."""
    rule = _I2(dx, dy, zs, n, False)
    return np.real(2j / math.pi * rule.sum(rule.c * rule.e0))


# --- I3: the t rule ----------------------------------------------------------------------------

def _train_phase(x: NDArray[np.float64], q: NDArray[np.float64]) -> NDArray[np.complex128]:
    """`e^(-i k0 x sec(theta))` at k0 = 1, `q = sec(theta)`: the sign of `morch1992` App. A
    (correction 2; Eq. 2.2.9 prints the other sign)."""
    return np.exp(-1j * x[:, None] * q)


def _t_buckets(dx, dy, zs, per_wave):
    """Group the pairs by the panel count of their own `t` rule: yields (index, t, weight)."""
    decay = np.abs(zs)
    top = np.sqrt(np.maximum(_LOG_TOL / decay - 1.0, 0.0))
    phase = 2.0 * np.abs(dy) * top**2 + 2.0 * np.abs(dx) * top
    need = np.maximum(per_wave * phase / (2.0 * math.pi), 8.0 * top * np.sqrt(decay))
    panels = np.exp2(np.ceil(np.log2(np.maximum(need, 4.0)))).astype(np.int64)
    if np.any(panels > T_PANELS_MAX):
        bad = int(np.argmax(panels))
        raise ValueError(
            f"the I3 t rule needs {int(panels[bad])} panels (largest {T_PANELS_MAX}) at k0 dx = "
            f"{dx[bad]:.4g}, k0 dy = {dy[bad]:.4g}, k0 (z + zeta) = {zs[bad]:.4g}: a shallow pair "
            "far apart; the real t axis cannot follow the phase (hally1994 contour needed)")
    g, gw = np.polynomial.legendre.leggauss(_T_GL)
    for n in np.unique(panels):
        idx = np.flatnonzero(panels == n)
        edges = np.linspace(-1.0, 1.0, int(n) + 1)
        mid, rad = 0.5 * (edges[1:] + edges[:-1]), 0.5 * (edges[1:] - edges[:-1])
        unit = (mid[:, None] + rad[:, None] * g).ravel()
        wunit = (rad[:, None] * gw).ravel()
        yield idx, top[idx, None] * unit, top[idx, None] * wunit


def _i3_d2_unit(dx, dy, zs, far=False, per_wave=T_PANELS_PER_WAVE):
    """I3 second derivatives at k0 = 1, (P, 2, 3): App. B (B9)-(B12) in t and the x column.

    `sec^5 sin^2 dtheta = q t^2 dt`, `sec^5 sin dtheta = q^2 t dt`, `sec^5 dtheta = q^3 dt`,
    `q = sqrt(1 + t^2)`. `far` drops the train phase: the x -> infinity mean."""
    out = np.zeros(dx.shape + (2, 3))
    live = np.ones(dx.shape, bool) if far else dx > 0.0
    sel = np.flatnonzero(live)
    if sel.size == 0:
        return out
    lx = np.zeros(sel.size) if far else dx[sel]
    for idx, t, w in _t_buckets(lx, dy[sel], zs[sel], per_wave):
        rows = sel[idx]
        a, b, x = zs[rows, None], np.abs(dy[rows])[:, None], lx[idx]
        q = np.sqrt(1.0 + t * t)
        base = np.exp(a * q * q + 1j * b * t * q)
        sg = np.sign(-dy[rows])                                                 # sgn(eta - y)
        if far:
            c = base
        else:
            phase = _train_phase(x, q)
            c = base * (1.0 - phase)
        out[rows, 0, 1] = np.real(4.0 * np.sum(w * q * t * t * c, axis=1))           # B9
        out[rows, 0, 2] = np.real(4j * np.sum(w * q * q * t * c, axis=1)) * sg       # B10
        out[rows, 1, 1] = -out[rows, 0, 2]                                            # B11
        out[rows, 1, 2] = np.real(4.0 * np.sum(w * q**3 * c, axis=1))               # B12
        if not far:
            da = base * (1j * q) * phase                    # dA/dx over e^(...) at k0 = 1
            out[rows, 0, 0] = np.real(4j * np.sum(w * t * da, axis=1)) * sg
            out[rows, 1, 0] = np.real(4.0 * np.sum(w * q * da, axis=1))
    return out


def _i3_d1_unit(dx, dy, zs, per_wave=T_PANELS_PER_WAVE):
    """App. A (A6), (A7) at k0 = 1, (P, 2): `sec^3 sin dtheta = t dt`, `sec^3 dtheta = q dt`."""
    out = np.zeros(dx.shape + (2,))
    sel = np.flatnonzero(dx > 0.0)
    if sel.size == 0:
        return out
    for idx, t, w in _t_buckets(dx[sel], dy[sel], zs[sel], per_wave):
        rows = sel[idx]
        q = np.sqrt(1.0 + t * t)
        amp = (np.exp(zs[rows, None] * q * q + 1j * np.abs(dy[rows])[:, None] * t * q)
               * (1.0 - _train_phase(dx[rows], q)))
        out[rows, 0] = np.real(4j * np.sum(w * t * amp, axis=1)) * np.sign(-dy[rows])
        out[rows, 1] = np.real(4.0 * np.sum(w * q * amp, axis=1))
    return out


def _i3_source_unit(dx, dy, zs, per_wave=T_PANELS_PER_WAVE):
    """Eq. 2.2.9 train at k0 = 1: Re{4 i H(x) int e^u dt}, `sec^2 dtheta = dt`."""
    out = np.zeros(dx.shape)
    sel = np.flatnonzero(dx > 0.0)
    if sel.size == 0:
        return out
    for idx, t, w in _t_buckets(dx[sel], dy[sel], zs[sel], per_wave):
        rows = sel[idx]
        q = np.sqrt(1.0 + t * t)
        eu = (np.exp(zs[rows, None] * q * q + 1j * np.abs(dy[rows])[:, None] * t * q)
              * _train_phase(dx[rows], q))
        out[rows] = np.real(4j * np.sum(w * eu, axis=1))
    return out


# --- the public functions ----------------------------------------------------------------------

def _pairs(k0, *arrays):
    if not k0 > 0.0:
        raise ValueError(f"k0 must be > 0, got {k0}")
    arrs = np.broadcast_arrays(*(np.asarray(a, dtype=np.float64) for a in arrays))
    if not np.all(arrs[-1] < 0.0):
        raise ValueError("z + zeta must be < 0 at each pair (both points under calm water; "
                         "the caller applies the depth floor of morch1992 §2.5)")
    return arrs[0].shape, [k0 * a.ravel() for a in arrs]


def _blocks(fn, shape, tail, *flat):
    n = flat[0].size
    out = np.zeros((n,) + tail)
    for lo in range(0, n, _CHUNK):
        out[lo:lo + _CHUNK] = fn(*(f[lo:lo + _CHUNK] for f in flat))
    return out.reshape(shape + tail)


def wave_part_d2(dx: ArrayLike, dy: ArrayLike, zsum: ArrayLike, k0: float, *,
                 n_theta: int = N_THETA,
                 t_panels_per_wave: float = T_PANELS_PER_WAVE) -> NDArray[np.float64]:
    """`d2 (I2 + I3) / d(eta, zeta) d(x, y, z)`, shape (..., 2, 3), in 1/m^2 (no I1).

    Axis -2 is (d/deta, d/dzeta) at the source, axis -1 is (d/dx, d/dy, d/dz) at the receiver;
    `morch1992` App. B (B5)-(B12) with correction 1, plus the x column. `dx = x - xi`, `dy = y -
    eta`, `zsum = z + zeta < 0` (frame of `morch1992`, z up), `k0 = g / U^2` in 1/m. The value is
    `k0^2 F(k0 dx, k0 dy, k0 zsum)`: the five functions of the universal table are entries of F."""
    shape, (x, y, z) = _pairs(k0, dx, dy, zsum)
    return k0**2 * _blocks(lambda a, b, c: (_i2_d2_unit(a, b, c, n_theta)
                                            + _i3_d2_unit(a, b, c, per_wave=t_panels_per_wave)),
                           shape, (2, 3), x, y, z)


def far_downstream_d2(dy: ArrayLike, zsum: ArrayLike, k0: float, *,
                      n_theta: int = N_THETA) -> NDArray[np.float64]:
    """The x -> infinity mean of `wave_part_d2`, (..., 2, 3). As x grows, `v0 = v1 + i k0 x
    cos(theta)` goes to `i infinity`, where `e^v E1(v)` and `1/v0` go to 0, and the phase
    `e^(-i k0 x sec(theta))` of the train averages to 0. What stays is `-2 [e^v1 E1(v1) - 1/v1]`
    of I2 and the train without its phase. `morch1992` §2.2.3: this mean is minus two times the
    biplane image (check W1). It uses the I2 and I3 functions of `wave_part_d2`."""
    shape, (y, z) = _pairs(k0, dy, zsum)
    zero = np.zeros_like(y)

    def block(b, c):
        x = zero[: b.size]
        return _i2_d2_unit(x, b, c, n_theta, far=True) + _i3_d2_unit(x, b, c, far=True)
    return k0**2 * _blocks(block, shape, (2, 3), y, z)


def wave_part_d1(dx: ArrayLike, dy: ArrayLike, zsum: ArrayLike, k0: float, *,
                 n_theta: int = N_THETA) -> NDArray[np.float64]:
    """`morch1992` App. A: `(dI/deta, dI/dzeta)` of I2 + I3, shape (..., 2), in 1/m."""
    shape, (x, y, z) = _pairs(k0, dx, dy, zsum)
    return k0 * _blocks(lambda a, b, c: _i2_d1_unit(a, b, c, n_theta) + _i3_d1_unit(a, b, c),
                        shape, (2,), x, y, z)


def newman_wave_part(dx: ArrayLike, dy: ArrayLike, zsum: ArrayLike, k0: float, *,
                     n_theta: int = N_THETA) -> NDArray[np.float64]:
    """The wave part of `4 pi G`, `morch1992` Eq. 2.2.9 (Newman 1987), with the App. A sign of u:
    `Re{(2 i k0 / pi) int cos(theta) e^v E1(v) dtheta + 4 i k0 H(x - xi) int sec^2(theta) e^u
    dtheta}`, in 1/m. The Rankine pair `1/R0 - 1/R` is not in it."""
    shape, (x, y, z) = _pairs(k0, dx, dy, zsum)
    return k0 * _blocks(lambda a, b, c: (_i2_source_unit(a, b, c, n_theta)
                                         + _i3_source_unit(a, b, c)),
                        shape, (), x, y, z)


def havelock_wave_part(dx: ArrayLike, dy: ArrayLike, zsum: ArrayLike, k0: float, *,
                       n_theta: int = N_HAVELOCK) -> NDArray[np.float64]:
    """The same quantity as `newman_wave_part` in the Havelock form: the second spelling.

    Ported from hydrosandbox2 `fs_green.havelock_wave_part` (from its predecessor): a principal
    value in the wave number in the closed form `Re{e^w E1(w)} - pi e^(kappa mu) sin(kappa |c|)`,
    `w = kappa (mu + i |c|)`, `kappa = k0 sec^2(theta)`, plus the residue term
    `4 k0 sec^2(theta) e^(kappa mu) sin(kappa dx cos(theta)) cos(kappa dy sin(theta))`, NOT gated
    (correction 3: one term cancels the standing wave of the principal value upstream and doubles
    it downstream). theta on [0, pi/2] in two Gauss-Legendre panels split where `|c|` has its
    kink (`tan(theta) = |dx / dy|`)."""
    shape, (x, y, z) = _pairs(k0, dx, dy, zsum)
    return k0 * _blocks(lambda a, b, c: _havelock_unit(a, b, c, n_theta), shape, (), x, y, z)


def _havelock_unit(dx, dy, zs, n):
    g, gw = np.polynomial.legendre.leggauss(n)
    with np.errstate(divide="ignore"):
        kink = np.where((dx != 0.0) & (dy != 0.0), np.arctan(np.abs(dx / np.where(dy == 0, 1, dy))),
                        0.25 * math.pi)
    lo = np.stack([np.zeros_like(kink), kink], axis=1)
    hi = np.stack([kink, np.full_like(kink, 0.5 * math.pi)], axis=1)
    theta = (0.5 * (hi + lo)[..., None] + 0.5 * (hi - lo)[..., None] * g).reshape(dx.size, -1)
    wt = (0.5 * (hi - lo)[..., None] * gw).reshape(dx.size, -1)
    cx, sy = np.cos(theta), np.sin(theta)
    s2 = 1.0 / cx**2
    kap, mu = s2, zs[:, None]
    total = np.zeros_like(theta)
    for sign in (-1.0, 1.0):
        c = np.abs(dx[:, None] * cx + sign * dy[:, None] * sy)
        pv = np.real(_e1_scaled(kap * (mu + 1j * c))) - math.pi * np.exp(kap * mu) * np.sin(kap * c)
        total = total - (4.0 / math.pi) * s2 * 0.5 * pv
    total = total + 4.0 * s2 * np.exp(kap * mu) * (np.sin(kap * dx[:, None] * cx)
                                                    * np.cos(kap * dy[:, None] * sy))
    return np.sum(wt * total, axis=1)


def segment_wave_velocity(receivers: ArrayLike, start: ArrayLike, end: ArrayLike, k0: float, *,
                          span_points: int) -> NDArray[np.float64]:
    """Wave-part velocity (I2 + I3) at `receivers` (P, 3) of a bound segment start -> end with
    unit circulation, (P, 3) in m/s per m^2/s, frame of `morch1992` (z up, x downstream).

    `morch1992` Eq. 2.2.14 with I1 dropped, differentiated at the receiver (as Eq. 2.3.1 and
    2.5.2-2.5.3): `(1 / 4 pi) int [-d2I/deta d(x,y,z) sin(beta) + d2I/dzeta d(x,y,z) cos(beta)]
    ds*`, with the trailing legs along +x. `span_points` Gauss-Legendre stations on the segment.
    The circulation is positive by the right hand about start -> end (the rigid-lid check holds
    this against Biot-Savart). `beta = atan2(dz, dy)` and `ds*` is the length of the segment
    projected on the plane normal to x. Each station keeps its own x: a swept segment is a row of
    unswept elements, each projected on its y-z plane (no source; `morch1992` has no sweep; cost
    if wrong: the wave part of a swept or sideslipping foil)."""
    p = np.asarray(receivers, dtype=np.float64)
    s0, s1 = np.asarray(start, dtype=np.float64), np.asarray(end, dtype=np.float64)
    d = s1 - s0
    beta = math.atan2(d[2], d[1])
    g, gw = np.polynomial.legendre.leggauss(int(span_points))
    src = s0 + 0.5 * (g + 1.0)[:, None] * d
    ds = 0.5 * math.hypot(d[1], d[2]) * gw
    d2 = wave_part_d2(p[:, None, 0] - src[None, :, 0], p[:, None, 1] - src[None, :, 1],
                      p[:, None, 2] + src[None, :, 2], k0)
    kernel = -d2[..., 0, :] * math.sin(beta) + d2[..., 1, :] * math.cos(beta)
    return np.einsum("psk,s->pk", kernel, ds) / (4.0 * math.pi)
