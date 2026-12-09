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
- I3: `t = tan(theta)` (`hally1994` Eq. 2, `godo2023` §2.8). Two rules, each a sum of
  Gauss-Legendre panels of 8 nodes with a panel count that is a power of 2 from the pair alone
  (so the rule of a pair does not depend on its batch). The NumPy sums of a pair alone and of the
  same pair in a batch are not always the same bits: the review of task 8 measured up to 4.0e-14
  (I3 contour) and 1.1e-13 (I2) relative; task 9 measured 3.9e-16 on 43 random pairs. So a table
  is not bit-identical across block layouts; compare its values with a band, never by a digest.
  Upstream (`dx <= 0`) I3 is 0 and is not evaluated (`morch1992` App. A).
  The real `t` rule: the range is cut where `e^(k0 zsum (1 + t^2)) < e^-40`, `T_PANELS_PER_WAVE`
  panels per wave of the phase and 8 panels per width of the Gauss envelope. Its count is about
  `25.5 |dy / zsum| + 4.03 |k0 dx| / sqrt(|k0 zsum|)`: large for a shallow pair far apart.
  The contour of `hally1994` §2 (Eq. 3-5): each half line of t (`S = S1(y) + S1(-y)`, Eq. 2) is
  moved off the real axis to the saddle of the exponent and its line of steepest descent, where
  the integrand does not oscillate. The steady part `E` and the train part `E e^(-i k0 x sec)`
  each get their own contour (the steady one is the x = 0 case). `_hally_legs` gives the legs
  and two changes to the cases of §2; `_leg_cost` grades the panels near the branch points
  t = +-i. Used where the real rule needs more than `CONTOUR_SWITCH` panels.
  ValueError where neither rule is valid: the contour needs more than `CONTOUR_PANELS_MAX`
  panels per leg and the real rule more than `T_PANELS_MAX`. This is the case that `hally1994`
  §2 names (the source on the surface and the receiver directly downstream: k0 |zsum| = 1e-14,
  dy = 0, k0 dx = 30 raises; k0 |zsum| = 1e-8 does not). `pair_cost` finds such pairs before
  a build.

Cost (one core): about 0.25 ms per pair at the default rule for `|k0 dx|, |k0 dy| <= 3`,
`k0 zsum` from -3 to -0.05, most of it in `_e1_scaled`; about 0.56 to 0.63 ms per pair at zsum =
-2 mm, |dy| <= 6 m, |dx| <= 5 m, k0 0.5 to 6 (contour, 32 panels per leg or fewer; about half of
it sizes the rule). Each leg has its own panel count, so a leg of no length costs nothing (task 9:
0.31 of the nodes of one count for all legs, values within 4.5e-13).

The depth floor (1 mm, `morch1992` §2.5) is applied by the caller: `zsum` must be < 0 here.
"""

from __future__ import annotations

import functools
import math

import numpy as np
from numpy.typing import ArrayLike, NDArray

__all__ = ["CONTOUR_PANELS_MAX", "CONTOUR_SWITCH", "N_HAVELOCK", "N_THETA", "T_PANELS_MAX",
           "T_PANELS_PER_WAVE", "far_downstream_d2", "havelock_wave_part", "newman_wave_part",
           "pair_cost", "segment_wave_velocity", "wave_part_d1", "wave_part_d2"]

N_THETA = 96
"""Gauss-Legendre nodes of the I2 rule on each side of the pole theta*. Measured against 600
nodes: 3e-10 relative or better at k0 (z + zeta) = -9, -20 and -88 (48 nodes gave 9e-4 at -88).
The deep end -88: there the I3 train (it carries `e^(k0 zsum sec^2(theta))`, at most
`e^(k0 zsum)`) is below the smallest normal fp32 number of the stored table (1.2e-38, about
e^-87.3). I2 is algebraic and not small there (2.6e-4 at dy = 1, measured), so a table deeper than
-88 needs this rule checked deeper. The convergence test holds the rule to 1e-6 from -0.01 to
-88."""

N_HAVELOCK = 256
"""Gauss-Legendre nodes on each of the two panels of the Havelock rule (the arbiter)."""

T_PANELS_PER_WAVE = 2.0
"""Panels of the I3 `t` rule per wave of the phase (8 nodes each, so 16 nodes per wave)."""

T_PANELS_MAX = 4096
"""Largest panel count of the real I3 `t` rule. It is used past `CONTOUR_SWITCH` only where the
contour is not valid. At the cap a pair costs about 3 ms and a block of 512 pairs about 1.9 GB
(measured)."""

CONTOUR_SWITCH = 256
"""Real `t` rule panels above which I3 uses the `hally1994` contour. A cost choice, measured on
one core for `_i3_d2_unit` (192 pairs per row): real rule 0.06, 0.11, 0.18, 0.35, 0.69, 1.5 and
3.0 ms per pair at 64 to 4096 panels; contour 0.31 to 0.43 ms per pair at all of them. The two
are equal at 512 panels, the first count past the switch. (`hally1994` §2 found its contour
faster when z < max(y, x / 5).)"""

CONTOUR_PANELS_MAX = 512
"""Largest panel count per leg of the contour; past it the contour is not valid for the pair
(then the real rule, or ValueError). The shallow corner (zsum = -2 mm, |dy| <= 6 m, |dx| <= 5 m,
k0 0.5 to 6) needs 32 or fewer."""

# The live window of a contour leg (`_live_window`). No source; numerical choices. A leg is live
# where Re U is within `_C_MARGIN` of the largest Re U of the pair (e^-60 = 9e-27 of the largest
# term, far below fp64 against it); `_C_SAMPLES` samples per leg, `_C_PASSES` passes (each pass
# about 64 times shorter). Cost if wrong: a live region narrower than 1/128 of its leg is missed
# on the first pass and its part of the integral is lost (not seen in a probe; the legs 3 and 4
# end at the saddle, so the largest term is always sampled), or a margin too small cuts a tail of
# more than fp64 size. The contour test against the real t rule (1e-9) would show either.
_C_MARGIN = 60.0
_C_SAMPLES = 129
_C_PASSES = 6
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
    (also -0.0) is read as +0; Im w < 0 is a ValueError. Three regions, each checked against
    the others and against the integral `int_0^inf exp(-t) / (w + t) dt` in the tests:
    the power series `E1 = -gamma - log w - sum (-w)^k / (k k!)` for |w| <= 5 and for
    Re w < -2 Im w with |w| < 40; the continued fraction `1 / (w + 1 - 1 / (w + 3 - 4 / (w + 5 -
    ...)))` (200 terms, from the end) for 5 < |w| < 40 elsewhere; the asymptotic series
    `sum (-1)^k k! / w^(k + 1)`, cut at its smallest term, for |w| >= 40. Replaces
    `scipy.special.exp1` of hydrosandbox2 (no scipy in this repo)."""
    w = np.asarray(w, dtype=np.complex128)
    if np.any(w.imag < 0.0):
        raise ValueError("exp(w) E1(w) is defined here for Im w >= 0 only (the cut from above)")
    w = w.real + 1j * (w.imag + 0.0)                                    # -0.0 becomes +0.0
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
        # A fine rule (n_theta 650 or more) puts its end nodes 1 ulp past +-pi/2; there cos(theta)
        # is -1.6e-16 and Im v0 < 0 (the E1 guard raises). The clip keeps cos(theta) >= 0.
        theta = np.clip(ts[:, None] + delta, -0.5 * math.pi, 0.5 * math.pi)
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
        """`(int F e(v0), int F / v0, int F e(v1), PV int F / v1)` for `F = cos(theta) P(theta)`
        (the v0 pair is 0 when `far`)."""
        p = pfun(self.c, self.s)
        pstar = pfun(self.cts, self.sts)
        f = self.c * p
        num = p - pstar * self.cdiff
        with np.errstate(divide="ignore", invalid="ignore"):
            je1 = self.sum(f * self.e1)
            jp1 = self.sum(num / self.den)                            # closed-form PV part is 0
        if self.far:
            return 0.0, 0.0, je1, jp1
        return *self._moving(f, num, pstar), je1, jp1

    def moving_parts(self, pfun):
        """`(int F e(v0), int F / v0)` only: the x column needs no v1 term."""
        p = pfun(self.c, self.s)
        pstar = pfun(self.cts, self.sts)
        return self._moving(self.c * p, p - pstar * self.cdiff, pstar)

    def _moving(self, f, num, pstar):
        with np.errstate(divide="ignore", invalid="ignore"):
            je0 = self.sum(f * self.e0)
            near = pstar[:, 0] / self.r * self.log0
            near = np.where(pstar[:, 0] == 0.0, 0.0, near)
            jp0 = self.sum(num / (self.den + 1j * self.x[:, None])) + near
        return je0, jp0


def _i2_d2_unit(dx, dy, zs, n, far=False):
    """I2 second derivatives at k0 = 1, (P, 2, 3): App. B (B5)-(B8) and the x column."""
    rule = _I2(dx, dy, zs, n, far)
    down = np.ones(dx.shape, bool) if far else dx >= 0.0
    out = np.zeros(dx.shape + (2, 3))
    k = 2.0 / math.pi
    for (i, j), pfun, coef in (((0, 1), lambda c, s: c * s * s, -k),                  # B5
                               ((0, 2), lambda c, s: c * c * s, -k * np.sign(dy)),   # B6
                               ((1, 2), lambda c, s: c**3, k)):                       # B8
        je0, jp0, je1, jp1 = rule.parts(pfun)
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
            je0, jp0 = rule.moving_parts(pfun)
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


# --- I3: the real t rule and the hally1994 contour --------------------------------------------

def _train_phase(x: NDArray[np.float64], q: NDArray[np.float64]) -> NDArray[np.complex128]:
    """`e^(-i k0 x sec(theta))` at k0 = 1, `q = sec(theta)`: the sign of `morch1992` App. A
    (correction 2; Eq. 2.2.9 prints the other sign). Used by the real `t` rule."""
    return np.exp(-1j * x[:, None] * q)


def _pow2(need, low):
    return np.exp2(np.ceil(np.log2(np.maximum(need, low)))).astype(np.int64)


def _composite(n: int) -> tuple[NDArray[np.float64], NDArray[np.float64]]:
    """n equal panels of `_T_GL` Gauss-Legendre nodes on [0, 1]."""
    g, gw = np.polynomial.legendre.leggauss(_T_GL)
    edges = np.linspace(0.0, 1.0, int(n) + 1)
    mid, rad = 0.5 * (edges[1:] + edges[:-1]), 0.5 * (edges[1:] - edges[:-1])
    return (mid[:, None] + rad[:, None] * g).ravel(), (rad[:, None] * gw).ravel()


def _real_need(x, b, depth, per_wave):
    """The panel count of the real `t` rule (before the power of 2) and its end T."""
    top = np.sqrt(np.maximum(_LOG_TOL / depth - 1.0, 0.0))
    phase = 2.0 * b * top**2 + 2.0 * np.abs(x) * top
    return np.maximum(per_wave * phase / (2.0 * math.pi), 8.0 * top * np.sqrt(depth)), top


def _real_integrals(x, b, depth, kfuns, per_wave):
    """Full-line integrals on the real `t` axis: S_k = int K_k E dt and
    W_k = int K_k E e^(-i x q) dt, `E = e^(-depth q^2 + i b t q)`. Each pair uses its own panel
    count (a power of 2)."""
    need, top = _real_need(x, b, depth, per_wave)
    panels = _pow2(need, 4.0)
    steady = np.zeros((x.size, len(kfuns)), complex)
    train = np.zeros((x.size, len(kfuns)), complex)
    for n in np.unique(panels):
        idx = np.flatnonzero(panels == n)
        u, wu = _composite(int(n))
        t = top[idx, None] * (2.0 * u - 1.0)
        w = top[idx, None] * 2.0 * wu
        q = np.sqrt(1.0 + t * t)
        base = w * np.exp(-depth[idx, None] * q * q + 1j * b[idx, None] * t * q)
        moving = base * _train_phase(x[idx], q)
        for k, (fun, _) in enumerate(kfuns):
            kv = fun(t, q)
            steady[idx, k] = np.sum(kv * base, axis=1)
            train[idx, k] = np.sum(kv * moving, axis=1)
    return steady, train


def _exponent(t, x, y, depth):
    """`U = -depth (1 + t^2) + i y t q - i x q`, `q = sqrt(1 + t^2)` (principal root: analytic off
    the cuts t = i s, |s| >= 1), and q. `hally1994` Eq. 2 with z = depth (z down there)."""
    q = np.sqrt(1.0 + t * t)
    return -depth * (1.0 + t * t) + 1j * y * t * q - 1j * x * q, q


def _hally_legs(x, y, depth):
    """The four straight legs of the contour for `int_0^inf e^U dt` (`hally1994` §2, two changes):
    starts, unit directions and lengths, each (P, 4); leg 4 is the ray of steepest descent.

    Saddle `t_s = x (y - i depth) / (2 rho^2)`, `rho = |(y, depth)|`; steepest descent line
    `t_s + s e^(i alpha/2)`, `tan(alpha) = y / depth` (Eq. 3-4). The cases of §2:

    1. Re t_s >= -Im t_s: 0 -> t_s, then the ray.
    2. 0 < Re t_s < -Im t_s: 0 -> 1 - i -> t_s, then the ray.
    3. Re t_s <= 0: 0 -> 1 - i, down the line Re t = 1 to the descent line, then outward.

    Changes (no source; Cauchy needs only that no cut t = i s, |s| >= 1, is crossed, and the
    checks hold the value against the real `t` rule):

    - When |t_s| <= 0.5, case 1 (it stays 0.5 from the branch point -i). At x = 0 the contour is
      the ray from 0.
    - Case 1 with Re t_s > 1 takes the path of case 3 and then follows the descent line back up
      to t_s (legs 3 and 4 both on the line, t_s between them). On the straight leg 0 -> t_s of
      case 1 the phase of U turns y / depth times faster than its real part falls, so a shallow
      pair far downstream (y >> depth, x large) oscillates there as on the real axis; on the line
      Re t = 1 the real part falls first.

    Cost if wrong (both changes): speed, or a pair that the contour cannot take (then the real
    rule, or ValueError). The value cannot change without a check failing: by Cauchy each valid
    path gives the same integral, and the contour test holds it against the real `t` rule (1e-9).

    Leg 4 is long enough for `Re U` to fall `_C_MARGIN + 20` below its value at its start."""
    rho = np.hypot(y, depth)
    ray = np.exp(0.5j * np.arctan2(y, depth))
    ts = x * (y - 1j * depth) / (2.0 * rho * rho)
    first = ts.real >= -ts.imag
    direct = (np.abs(ts) <= 0.5) | (first & (ts.real <= 1.0))
    back = ~direct & first                               # the change: case 1 with Re t_s > 1
    down = ~direct & ~back & (ts.real <= 0.0)            # case 3
    corner = np.full(ts.shape, 1.0 - 1.0j)
    meet = ts + (1.0 - ts.real) / ray.real * ray         # the descent line at Re t = 1
    v1 = np.where(direct, ts, corner)
    v2 = np.where(down | back, meet, ts)
    v3 = np.where(down, meet, ts)
    starts = np.stack([np.zeros_like(ts), v1, v2, v3], axis=1)
    ends = np.stack([v1, v2, v3, v3], axis=1)
    lengths = np.abs(ends - starts)
    dirs = np.where(lengths > 0.0, (ends - starts) / np.where(lengths > 0.0, lengths, 1.0), 1.0)
    dirs[:, 3] = ray
    lengths[:, 3] = 2.0 * np.sqrt((_C_MARGIN + 20.0) / rho) + 2.0
    return starts, dirs, lengths


def _leg_exponent(starts, dirs, s, x, y, depth):
    """U at the leg points `start + dir s`, s (P, legs, M)."""
    t = starts[..., None] + dirs[..., None] * s
    u, _ = _exponent(t, x[:, None, None], y[:, None, None], depth[:, None, None])
    return u


def _live_window(starts, dirs, lo, hi, x, y, depth):
    """Narrow each leg to where `Re U > max(Re U) - _C_MARGIN`, one sample kept each side."""
    s = lo[..., None] + (hi - lo)[..., None] * np.linspace(0.0, 1.0, _C_SAMPLES)
    re = _leg_exponent(starts, dirs, s, x, y, depth).real
    live = re > re.max(axis=(1, 2), keepdims=True) - _C_MARGIN
    j = np.arange(_C_SAMPLES)
    first = np.where(live, j, _C_SAMPLES).min(axis=2)
    last = np.where(live, j, -1).max(axis=2)
    empty = last < 0
    j0 = np.clip(first - 1, 0, _C_SAMPLES - 1)
    j1 = np.clip(last + 1, 0, _C_SAMPLES - 1)
    new_lo = np.take_along_axis(s, j0[..., None], axis=2)[..., 0]
    new_hi = np.take_along_axis(s, j1[..., None], axis=2)[..., 0]
    return np.where(empty, lo, new_lo), np.where(empty, lo, new_hi)


def _leg_cost(starts, dirs, lo, hi, x, y, depth, per_wave, samples):
    """Samples s (P, legs, M) and the cumulative cost C at them, in panels: `per_wave` panels per
    2 pi of phase, `per_wave / 16` per unit fall of Re U, `per_wave / 2` per unit of
    `asinh(distance along the leg / distance to a branch point +-i)` (Gauss-Legendre panels as
    wide as half their distance to the branch point), and one panel per leg. Also the largest
    phase step between samples.

    No source for the weights (`per_wave` per wave, `per_wave / 16` per unit fall of Re U, the
    `asinh` grade at `per_wave / 2` per unit, one panel per leg); they were set by measurement in
    task 8 (a saddle 0.5 from -i gave 1.6e-6 before the grade). Cost if wrong: too few panels
    give a value that is not converged (the doubling checks of the contour tests, 1e-9, would
    show it); too many give a slower build."""
    u = np.linspace(0.0, 1.0, samples)
    s = [lo[..., None] + (hi - lo)[..., None] * u]
    near = []
    side = np.geomspace(2.0**-3, 2.0**12, 16)
    grade = np.concatenate([-side[::-1], [0.0], side])
    for point in (1j, -1j):
        rel = np.conj(dirs) * (point - starts)
        mid, gap = rel.real, np.maximum(np.abs(rel.imag), 1e-12)
        near.append((mid, gap))
        s.append(mid[..., None] + gap[..., None] * grade)
    s = np.sort(np.clip(np.concatenate(s, axis=2), lo[..., None], hi[..., None]), axis=2)
    expo = _leg_exponent(starts, dirs, s, x, y, depth)
    d_im = np.abs(np.diff(expo.imag, axis=2))
    inc = per_wave * d_im / (2.0 * math.pi) + per_wave * np.abs(np.diff(expo.real, axis=2)) / 16.0
    for mid, gap in near:
        inc += 0.5 * per_wave * np.diff(np.arcsinh((s - mid[..., None]) / gap[..., None]), axis=2)
    span = np.where(hi > lo, hi - lo, 1.0)
    inc += np.diff(s, axis=2) / span[..., None]
    cost = np.concatenate([np.zeros(s.shape[:2] + (1,)), np.cumsum(inc, axis=2)], axis=2)
    return s, cost, d_im.max(axis=(1, 2))


def _contour_rule(x, y, depth, per_wave):
    """The contour rule of each pair: the legs (starts, directions), the panel count per leg n
    (P,), a mask of the pairs where the rule is valid, and the cost samples (rows, s, C) from
    which `_edges` places the panels.

    The legs are first cut to their live window (`_C_PASSES` passes), then each leg gets its own
    panel count n (P, legs), a power of 2 (2 or more), with the edges at equal steps of the cost
    `_leg_cost` (so the panels are graded near a branch point and follow the phase). A leg of no
    length or with no live window (cost 0) gets 0 panels and is not evaluated: its integral is 0
    (an empty live window holds less than e^-60 of the largest term). A phase step above 1 rad
    between cost samples is sampled 16 times finer; above 2 rad after that, or a leg with
    `n > CONTOUR_PANELS_MAX`, the pair is not valid. No source for the 1 rad and 2 rad steps and
    the 16 times finer samples (numerical; cost if wrong: panels placed from a phase that is not
    resolved, so a value that is not converged, which the doubling checks of the contour tests
    would show, or pairs sent to the real rule that the contour could take)."""
    starts, dirs, lengths = _hally_legs(x, y, depth)
    lo, hi = np.zeros_like(lengths), lengths
    for _ in range(_C_PASSES):
        lo, hi = _live_window(starts, dirs, lo, hi, x, y, depth)
    s, cost, step = _leg_cost(starts, dirs, lo, hi, x, y, depth, per_wave, _C_SAMPLES)
    n = _leg_panels(cost[..., -1])
    ok = (step <= 1.0) & (n.max(axis=1) <= CONTOUR_PANELS_MAX)
    rough = np.flatnonzero((step > 1.0) & (n.max(axis=1) <= CONTOUR_PANELS_MAX))
    results = []
    if rough.size:
        s2, cost2, step2 = _leg_cost(starts[rough], dirs[rough], lo[rough], hi[rough], x[rough],
                                     y[rough], depth[rough], per_wave, 16 * (_C_SAMPLES - 1) + 1)
        n[rough] = _leg_panels(cost2[..., -1])
        ok[rough] = (step2 <= 2.0) & (n[rough].max(axis=1) <= CONTOUR_PANELS_MAX)
        results.append((rough, s2, cost2))
    smooth = np.flatnonzero(step <= 1.0)
    results.append((smooth, s[smooth], cost[smooth]))
    return starts, dirs, n, ok, results


def _leg_panels(total: NDArray[np.float64]) -> NDArray[np.int64]:
    """Panel count of each leg from its total cost: a power of 2 (2 or more), 0 for cost 0."""
    return np.where(total > 0.0, _pow2(total, 2.0), 0)


def _edges(s, cost, n):
    """Panel edges (R, n + 1) at equal steps of the cumulative cost (R, M) of each row. One
    `np.interp` per row, so a row does not depend on the other rows of its batch."""
    target = np.linspace(0.0, 1.0, n + 1)
    out = np.empty((cost.shape[0], n + 1))
    for r in range(cost.shape[0]):
        total = cost[r, -1]
        if total > 0.0:
            out[r] = np.interp(target, cost[r] / total, s[r])
        else:
            out[r] = s[r, 0]
    return out


def _contour_integrals(x, y, depth, kfuns, per_wave):
    """`int_0^inf K_k(t) e^U dt` on the `hally1994` contour, (P, len(kfuns)), and a mask of the
    pairs where the contour is valid."""
    starts, dirs, n, ok, results = _contour_rule(x, y, depth, per_wave)
    out = np.zeros((x.size, len(kfuns)), complex)
    g, gw = np.polynomial.legendre.leggauss(_T_GL)
    for rows, s, cost in results:
        counts = np.where(ok[rows, None], n[rows], 0)                  # (R, legs); 0: skip
        for panels in np.unique(counts[counts > 0]):
            pick, leg = np.nonzero(counts == panels)                     # in pair, then leg order
            idx = rows[pick]
            edge = _edges(s[pick, leg], cost[pick, leg], int(panels))   # (K, panels + 1)
            mid = 0.5 * (edge[:, 1:] + edge[:, :-1])
            rad = 0.5 * (edge[:, 1:] - edge[:, :-1])
            sn = (mid[..., None] + rad[..., None] * g).reshape(idx.size, -1)
            ws = (rad[..., None] * gw).reshape(idx.size, -1)
            t = starts[idx, leg, None] + dirs[idx, leg, None] * sn
            dt = dirs[idx, leg, None] * ws
            expo, q = _exponent(t, x[idx, None], y[idx, None], depth[idx, None])
            with np.errstate(over="ignore", invalid="ignore"):
                val = dt * np.exp(expo)
            for k, (fun, _) in enumerate(kfuns):
                np.add.at(out[:, k], idx, np.sum(fun(t, q) * val, axis=1))
    ok &= np.all(np.isfinite(out), axis=1)
    return out, ok


def _contour_full(x, b, depth, kfuns, per_wave):
    """Full-line integral from the two half lines: `int_0^inf K(t) e^U(y = b) dt + parity(K)
    int_0^inf K(t) e^U(y = -b) dt` (t -> -t maps the left half line on the right one)."""
    plus, ok_p = _contour_integrals(x, b, depth, kfuns, per_wave)
    minus, ok_m = _contour_integrals(x, -b, depth, kfuns, per_wave)
    parity = np.array([p for _, p in kfuns], dtype=float)
    return plus + parity * minus, ok_p & ok_m


def _i3_integrals(x, b, depth, kfuns, *, moving=True, per_wave=T_PANELS_PER_WAVE, rule="auto"):
    """S_k = int K_k E dt and W_k = int K_k E e^(-i x q) dt over the whole t axis, (P, len(kfuns))
    each, `E = e^(-depth q^2 + i b t q)` (k0 = 1, `x >= 0`, `b >= 0`, `depth > 0`).

    `rule="auto"`: the real `t` rule where it needs at most `CONTOUR_SWITCH` panels, else the
    `hally1994` contour; where the contour is not valid the real rule up to `T_PANELS_MAX`;
    else ValueError. `"real"` and `"contour"` force one rule (for the checks)."""
    need, _ = _real_need(x if moving else np.zeros_like(x), b, depth, per_wave)
    use_contour = (need > CONTOUR_SWITCH) if rule == "auto" else np.full(x.shape, rule == "contour")
    steady = np.zeros((x.size, len(kfuns)), complex)
    train = np.zeros((x.size, len(kfuns)), complex)
    real = ~use_contour
    sel = np.flatnonzero(use_contour)
    if sel.size:
        zero = np.zeros(sel.size)
        s_c, ok_s = _contour_full(zero, b[sel], depth[sel], kfuns, per_wave)
        steady[sel] = s_c
        ok = ok_s
        if moving:
            w_c, ok_w = _contour_full(x[sel], b[sel], depth[sel], kfuns, per_wave)
            train[sel] = w_c
            ok = ok & ok_w
        if rule == "contour" and not np.all(ok):
            raise ValueError("the hally1994 contour is not valid at some pairs (rule='contour')")
        real[sel[~ok]] = True
    idx = np.flatnonzero(real)
    if idx.size:
        p = _pow2(need[idx], 4.0)
        if np.any(p > T_PANELS_MAX):
            bad = idx[int(np.argmax(p))]
            where = (f"I3 at k0 dx = {x[bad]:.4g}, k0 |dy| = {b[bad]:.4g}, k0 (z + zeta) = "
                     f"{-depth[bad]:.4g}: ")
            if rule == "real":
                raise ValueError(where + f"the real t rule needs more than {T_PANELS_MAX} panels "
                                 "(rule='real'; the hally1994 contour was not tried)")
            raise ValueError(
                where + f"the hally1994 contour is not valid there and the real t rule needs "
                f"more than {T_PANELS_MAX} panels. hally1994 §2 names the case: the source on the "
                "surface and the receiver directly downstream (the 1 mm depth floor of morch1992 "
                "§2.5 keeps pairs away from it)")
        s_r, w_r = _real_integrals(x[idx] if moving else np.zeros(idx.size), b[idx], depth[idx],
                                   kfuns, per_wave)
        steady[idx], train[idx] = s_r, w_r
    return steady, train


_K_D2 = ((lambda t, q: q * t * t, 1.0), (lambda t, q: q * q * t, -1.0), (lambda t, q: q**3, 1.0),
         (lambda t, q: t * q, -1.0), (lambda t, q: q * q, 1.0))
_K_D1 = ((lambda t, q: t, -1.0), (lambda t, q: q, 1.0))
_K_SOURCE = ((lambda t, q: np.ones_like(t), 1.0),)


def _i3_d2_unit(dx, dy, zs, far=False, per_wave=T_PANELS_PER_WAVE, rule="auto"):
    """I3 second derivatives at k0 = 1, (P, 2, 3): App. B (B9)-(B12) in t and the x column.

    `sec^5 sin^2 dtheta = q t^2 dt`, `sec^5 sin dtheta = q^2 t dt`, `sec^5 dtheta = q^3 dt`,
    `q = sqrt(1 + t^2)`, `C = E (1 - e^(-i x q))`. The x column: `dA/dx = i q E e^(-i x q)`, with
    `sec^3 sin dtheta = t dt` and `sec^3 dtheta = q dt`. `far` drops the train phase: the
    x -> infinity mean."""
    out = np.zeros(dx.shape + (2, 3))
    sel = np.flatnonzero(np.ones(dx.shape, bool) if far else dx > 0.0)
    if sel.size == 0:
        return out
    x = np.zeros(sel.size) if far else dx[sel]
    steady, train = _i3_integrals(x, np.abs(dy[sel]), -zs[sel], _K_D2, moving=not far,
                                  per_wave=per_wave, rule=rule)
    c = steady if far else steady - train
    sg = np.sign(-dy[sel])                                                      # sgn(eta - y)
    out[sel, 0, 1] = np.real(4.0 * c[:, 0])                                         # B9
    out[sel, 0, 2] = np.real(4j * c[:, 1]) * sg                                     # B10
    out[sel, 1, 1] = -out[sel, 0, 2]                                                # B11
    out[sel, 1, 2] = np.real(4.0 * c[:, 2])                                         # B12
    if not far:
        out[sel, 0, 0] = np.real(-4.0 * train[:, 3]) * sg
        out[sel, 1, 0] = np.real(4j * train[:, 4])
    return out


def _i3_d1_unit(dx, dy, zs, per_wave=T_PANELS_PER_WAVE, rule="auto"):
    """App. A (A6), (A7) at k0 = 1, (P, 2): `sec^3 sin dtheta = t dt`, `sec^3 dtheta = q dt`."""
    out = np.zeros(dx.shape + (2,))
    sel = np.flatnonzero(dx > 0.0)
    if sel.size == 0:
        return out
    steady, train = _i3_integrals(dx[sel], np.abs(dy[sel]), -zs[sel], _K_D1, per_wave=per_wave,
                                  rule=rule)
    c = steady - train
    out[sel, 0] = np.real(4j * c[:, 0]) * np.sign(-dy[sel])
    out[sel, 1] = np.real(4.0 * c[:, 1])
    return out


def _i3_source_unit(dx, dy, zs, per_wave=T_PANELS_PER_WAVE, rule="auto"):
    """Eq. 2.2.9 train at k0 = 1: Re{4 i H(x) int e^u dt}, `sec^2 dtheta = dt`."""
    out = np.zeros(dx.shape)
    sel = np.flatnonzero(dx > 0.0)
    if sel.size == 0:
        return out
    _, train = _i3_integrals(dx[sel], np.abs(dy[sel]), -zs[sel], _K_SOURCE, per_wave=per_wave,
                             rule=rule)
    out[sel] = np.real(4j * train[:, 0])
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


def _i3_cost(x, b, depth, per_wave):
    """I3 nodes of the rule that `_i3_integrals` (auto) uses for each pair (`x > 0`); inf where
    no rule is valid."""
    need, _ = _real_need(x, b, depth, per_wave)
    real = _pow2(need, 4.0)
    cost = (real * _T_GL).astype(float)
    sel = np.flatnonzero(need > CONTOUR_SWITCH)
    if sel.size:
        total, ok = np.zeros(sel.size), np.ones(sel.size, bool)
        for xs in (np.zeros(sel.size), x[sel]):
            for ys in (b[sel], -b[sel]):
                _, _, n, valid, _ = _contour_rule(xs, ys, depth[sel], per_wave)
                total += n.sum(axis=1) * _T_GL
                ok &= valid
        fallback = np.where(real[sel] <= T_PANELS_MAX, real[sel] * _T_GL, np.inf)
        cost[sel] = np.where(ok, total, fallback)
    return cost


def pair_cost(dx: ArrayLike, dy: ArrayLike, zsum: ArrayLike, k0: float, *,
              t_panels_per_wave: float = T_PANELS_PER_WAVE) -> NDArray[np.float64]:
    """Pre-flight cost of `wave_part_d2` per pair, in I3 integrand nodes: the real `t` rule
    (panels x 8) or the `hally1994` contour (over 2 halves x 2 parts (steady, train), the sum of
    the panels of each leg x 8; a leg with 0 panels costs 0). 0 upstream (no I3). inf where no
    rule is valid: `wave_part_d2` raises ValueError there. Every pair also has the fixed I2 cost
    (2 `N_THETA` theta nodes with E1).

    Measured on one core (fp64, blocks of 512 pairs): real rule about 0.18 ms per pair at 2048
    nodes and 3 ms at 32768 nodes (the cap); contour about 0.3 ms per pair at 512 to 2048
    nodes; I2 about 0.2 ms per pair. This check costs about 0.3 ms per contour pair (half of
    `wave_part_d2`; the four contours are sized). A coarser grid on the same box shows the counts;
    only the full grid is a proof. It does not check that the result is finite (the build does)."""
    shape, (x, y, z) = _pairs(k0, dx, dy, zsum)

    def block(a, b, c):
        out = np.zeros(a.shape)
        sel = np.flatnonzero(a > 0.0)
        if sel.size:
            out[sel] = _i3_cost(a[sel], np.abs(b[sel]), -c[sel], t_panels_per_wave)
        return out

    return _blocks(block, shape, (), x, y, z)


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
