"""The boundary layer and the wake of a section, together with the potential flow round it (design
of 2026-12-28, sections 12 and 14). The section can have a cavity as a part of its shape.

Limit: a thin nose at a high incidence, where a laminar layer separates and closes again on a few
panels, has no solution here (the section of `brewer1995` at 6 deg). The answer is then `NoLayer`.

The equations are those of XFOIL (`drela1989` eq. 21 to 29) with the closure relations of
`drela1987` (eq. 23 to 25, 28, 32 to 41) for constant density, and the growth of the waves before
transition from `zhang2022` (eq. B.5 to B.9). The layer pushes the potential flow outward: each
panel is a source of the strength `d(u delta*)/ds`, on the panels of Green's formula
(`brewer1995` eq. 3.30 to 3.36). A cavity has no friction (`brewer1995` 3.1.2).

All equations are solved together with Newton's method. Unknown at each panel end are the momentum
thickness `theta`, the mass defect `m = u delta*`, and a third value: the amplitude `n` of the waves
in the laminar part, the root of the shear stress coefficient in the turbulent part. The speed at
the edge of the layer goes with the mass defects (`drela1989` eq. 33). It has its own value during
the steps, because near the trailing edge a first guess of the mass gives a speed that is not
possible.

The chord is 1, the speed is 1 and the flow goes along x.
"""

from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

import numpy as np
from numpy.typing import NDArray

from hydrosandbox_cfd import panels, partial
from hydrosandbox_cfd.panels import Plane, Real

type Complex = NDArray[np.complex128]
type Index = NDArray[np.intp]

N_WAKE = 40
WAKE = 5.0
"""The wake ends this many chords behind the trailing edge (`brewer1995` 3.3)."""
FIRST_SHEAR = 0.7
"""The root of the shear stress at transition, in parts of its equilibrium value (`drela1987`
eq. 41)."""
WAKE_SCALE = 0.9
"""`K_dl` of `zhang2022` eq. B.12 in the wake."""
BIAS = 1.0
"""The shape equation takes its right side from the downstream end of a panel: `drela1987` 5 does
this at high Reynolds numbers, and it changes the drag by less than 1 percent."""
H_LAMINAR, H_TURBULENT = 3.8, 2.5
"""The first pass with a given speed keeps the shape factor below these values. Only the start of
Newton's method depends on them."""
AFT = 0.05
"""The part of the chord with a constant speed in the first state. Only the start depends on it."""
RETURNS = 3
"""The transition point stays at a panel end after it came back to it so many times."""
H_LEAST = 1.02, 1.00005
"""The shape factor stays above these values during the steps: on the foil; on the cavity and in the
wake, where there is no friction and it goes to 1."""
NEAR = 0.1
"""A panel end nearer to the stagnation point than this part of its panel is not the start."""
WHOLE, STEPS = 20, 100
"""After `WHOLE` steps each step is a half one: a transition point near a panel end makes a kink in
the equations, and whole steps can go from one side of it to the other."""
TOLERANCE = 1e-7


class NoLayer(RuntimeError):
    """Newton's method finds no boundary layer."""


@dataclass(frozen=True)
class Side:
    """The layer along one side with a given speed."""

    theta: Real
    delta: Real
    third: Real
    speed: Real
    """As given, or lower where the layer would separate."""
    turbulent: NDArray[np.bool_]
    transition: float
    """The way to the transition point."""


@dataclass(frozen=True)
class Layer:
    cl: float
    cd: float
    """Two times the momentum thickness at the end of the wake (`brewer1995` eq. 3.43)."""
    cm: float
    x: Real
    """x at the panel ends, from the lower trailing edge, then of the wake."""
    speed: Real
    theta: Real
    delta: Real
    friction: Real
    """The friction coefficient of the panels, along the flow."""
    cp: Real
    """The pressure coefficient of the panels of the body."""
    ways: Real
    """The length of the panels of the body."""
    transition: tuple[float, float]
    """x of transition on the upper and the lower side."""
    steps: int


# --- Closure ---------------------------------------------------------------------------------


def _laminar(h: Any, re: Any) -> tuple[Any, Any, Any]:
    """`ln H*`, `Cf / 2` and `2 CD / H*` (`drela1987` eq. 23 to 25)."""
    low = h.real < 4.0
    energy = 1.515 + np.where(low, 0.076, 0.040) * (h - 4.0) ** 2 / h
    friction = -0.067 + np.where(h.real < 7.4, 0.01977 * (7.4 - h) ** 2 / (h - 1.0),
                                 0.022 * (1.0 - 1.4 / np.where(h.real < 7.4, 7.4, h - 6.0)) ** 2)
    loss = np.where(low, 0.207 + 0.00205 * np.where(low, 4.0 - h, 0.0) ** 5.5,
                    0.207 - 0.003 * (h - 4.0) ** 2 / (1.0 + 0.02 * (h - 4.0) ** 2))
    return np.log(energy), friction / re, loss / re


def _energy(h: Any, re: Any) -> Any:
    """`H*` of a turbulent layer (`drela1987` eq. 32 and 33)."""
    h0: Any = np.where(re.real < 400.0, 4.0, 3.0 + 400.0 / re)
    low = h.real < h0.real
    log = np.log(re)
    under = (0.165 - 1.6 / np.sqrt(re)) * np.where(low, h0 - h, 0.0) ** 1.6 / h
    over = (h - h0) ** 2 * (0.04 / h + 0.007 * log / np.where(low, 1.0, h - h0 + 4.0 / log) ** 2)
    return 1.505 + 4.0 / re + np.where(low, under, over)


def _slip(h: Any, energy: Any) -> Any:
    return 0.5 * energy * (1.0 - 4.0 / 3.0 * (h - 1.0) / h)  # eq. 35


def _equilibrium(h: Any, re: Any) -> Any:
    """The root of the equilibrium shear stress coefficient (eq. 38)."""
    energy = _energy(h, re)
    return np.sqrt(energy * 0.015 / (1.0 - _slip(h, energy)) * ((h - 1.0) / h) ** 3)


def _turbulent_friction(h: Any, re: Any) -> Any:
    """`Cf / 2` (eq. 28)."""
    return 0.5 * (0.3 * np.exp(-1.33 * h) / (np.log(re) / np.log(10.0)) ** (1.74 + 0.31 * h)
                  + 0.00011 * (np.tanh(4.0 - h / 0.875) - 1.0))


def _growth(h: Any, re: Any) -> Any:
    """`theta dn/ds` (`zhang2022` eq. B.5 to B.9)."""
    a = 1.0 / (h - 1.0)
    first = 5.738 * a**0.43 + 1.612 * (np.tanh(14.0 * a - 9.24) + 1.0)
    ramp = 0.5 + 0.5 * np.tanh(10.0 * (np.log(re) - first))
    slope = 0.028 / a - 0.0345 * np.exp(-((3.87 * a - 2.52) ** 2))
    return ramp * slope * (-0.05 + 2.7 * a - 5.5 * a**2 + 3.0 * a**3 + 0.1 * np.exp(-20.0 * a))


# --- The equations of one panel --------------------------------------------------------------


@dataclass(frozen=True)
class _At:
    """The layer at one end of each panel."""

    s: Any
    theta: Any
    delta: Any
    third: Any
    u: Any

    @property
    def h(self) -> Any:
        return self.delta / self.theta


def _right(at: _At, nu: float, turbulent: bool, skin: Any) -> tuple[Any, Any, Any]:
    """`ln H*`, and `Cf / 2` and `2 CD / H*` times `s / theta`."""
    h, re = at.h, at.u * at.theta / nu
    if turbulent:
        energy, friction = _energy(h, re), skin * _turbulent_friction(h, re)
        slip = _slip(h, energy)
        loss = 2.0 * (friction * slip + at.third**2 * (1.0 - slip)) / energy  # eq. 34
        log = np.log(energy)
    else:
        log, friction, loss = _laminar(h, re)
        friction = skin * friction
    return log, friction * at.s / at.theta, loss * at.s / at.theta


def _panel(one: _At, two: _At, nu: float, turbulent: bool, skin: Any, scale: Any = 1.0) -> Any:
    """What is left of the three equations on each panel."""
    ways, speeds = np.log(two.s / one.s), np.log(two.u / one.u)
    (log1, f1, d1), (log2, f2, d2) = (_right(at, nu, turbulent, skin) for at in (one, two))
    momentum = (np.log(two.theta / one.theta) + (2.0 + 0.5 * (one.h + two.h)) * speeds
                - 0.5 * (f1 + f2) * ways)
    w = 0.5 * (1.0 + BIAS)
    shape = (log2 - log1 - (w * (d2 - f2) + (1.0 - w) * (d1 - f1)) * ways
             - (w * two.h + (1.0 - w) * one.h - 1.0) * speeds)
    if turbulent:
        third = _lag(one, two, nu, skin, scale) - speeds * 2.0
    else:
        rates = [_growth(at.h, at.u * at.theta / nu) / at.theta for at in (one, two)]
        third = two.third - one.third - 0.5 * (rates[0] + rates[1]) * (two.s - one.s)
    return np.stack([momentum, shape, third])


def _lag(one: _At, two: _At, nu: float, skin: Any, scale: Any) -> Any:
    """The growth of the shear stress (`drela1989` eq. 23), without its speed term: positive on the
    right side of the equation is minus here, so that the sum is 0."""
    h, theta = 0.5 * (one.h + two.h), 0.5 * (one.theta + two.theta)
    u, c = 0.5 * (one.u + two.u), 0.5 * (one.third + two.third)
    delta = 0.5 * (one.delta + two.delta)
    thick = theta * (3.15 + 1.72 / (h - 1.0)) + delta  # `drela1987` eq. 37
    re = u * theta / nu
    even = 0.5 * (_equilibrium(one.h, one.u * one.theta / nu)
                  + _equilibrium(two.h, two.u * two.theta / nu))
    friction = skin * _turbulent_friction(h, re)
    step = two.s - one.s
    return (5.6 * (even - c) * step / thick
            + 8.0 / (3.0 * delta) * (friction - ((h - 1.0) / (6.7 * scale * h)) ** 2) * step
            - 2.0 * np.log(two.third / one.third))


def _between(one: _At, two: _At, s: Any) -> _At:
    part = (s - one.s) / (two.s - one.s)
    return _At(s, *(getattr(one, n) + part * (getattr(two, n) - getattr(one, n))
                    for n in ("theta", "delta", "third", "u")))


def _transition(one: _At, two: _At, nu: float, n_crit: float, trip: float) -> Any:
    """The way to the point on a panel where the amplitude is `n_crit`, or the trip before it."""
    def left(s: Any) -> Any:
        at = _between(one, two, s)
        rates = [_growth(a.h, a.u * a.theta / nu) / a.theta for a in (one, at)]
        return one.third + 0.5 * (rates[0] + rates[1]) * (s - one.s) - n_crit

    low, high = one.s.real, two.s.real
    # The trip is a place on the foil: its way moves with that of the panel ends.
    fixed = one.s + (trip - low)
    if left(high + 0j).real.item() < 0.0:
        return np.where(high < trip, two.s, fixed)
    for _ in range(50):
        middle = 0.5 * (low + high)
        below = left(middle + 0j).real < 0.0
        low, high = np.where(below, middle, low), np.where(below, high, middle)
    s = 0.5 * (low + high)
    if s.item() >= trip:
        return fixed
    # One step of Newton's method on complex values gives the place its slopes.
    slope = (left(s + 1e-7) - left(s - 1e-7)).real / 2e-7
    return s - left(s) / slope


def _change(one: _At, two: _At, nu: float, skin: Any, n_crit: float, trip: float) -> Any:
    """The panel with the transition point: a laminar and a turbulent part."""
    s = _transition(one, two, nu, n_crit, trip)
    at = _between(one, two, s)
    first = _panel(one, at, nu, False, skin)
    at = _At(at.s, at.theta, at.delta, FIRST_SHEAR * _equilibrium(at.h, at.u * at.theta / nu),
             at.u)
    second = _panel(at, two, nu, True, skin)
    return np.stack([first[0] + second[0], first[1] + second[1], second[2]])


def _begin(at: _At, nu: float) -> Any:
    """The first point behind the stagnation point: the speed goes with the way, and `theta` and
    `H` are constant there."""
    _, friction, loss = _right(at, nu, False, 1.0)
    return np.stack([2.0 + at.h - friction, loss - friction + at.h - 1.0, at.third])


# --- A layer with a given speed --------------------------------------------------------------


def _solve3(rest: Callable[[Complex], Any], v: Real) -> Real | None:
    """The root of three equations of three values, or `None`."""
    v = v.astype(float)
    for _ in range(40):
        moved = np.tile(v, (4, 1)).T.astype(complex)
        moved[(0, 1, 2), (1, 2, 3)] += 1e-20j * np.abs(v) + 1e-30j
        r: Any = np.stack([rest(moved[:, j: j + 1])[:, 0] for j in range(4)], axis=1)
        now = r[:, 0].real
        slopes = r[:, 1:].imag / (1e-20 * np.abs(v) + 1e-30)
        if not (np.isfinite(slopes).all() and np.isfinite(now).all()):
            return None
        try:
            step = np.linalg.solve(slopes, -now)
        except np.linalg.LinAlgError:
            return None
        part = min(1.0, 0.3 / max(float(np.abs(step[:2] / v[:2]).max()), 1e-12))
        v = v + part * step
        if v[0] <= 0.0 or v[1] <= 0.0:
            return None
        if float(np.abs(step / (np.abs(v) + 1e-6)).max()) < 1e-9:
            return v
    return None


def march(s: Real, u: Real, nu: float, *, skin: Real | None = None, n_crit: float = 9.0,
          trip: float = np.inf, begin: tuple[float, float | None] | None = None,
          turbulent: float | None = None, scale: float = 1.0) -> Side:
    """The layer along the way `s` with the speed `u`. It starts at a stagnation point, or with
    `begin` (`theta` and `delta`). Where the shape factor would pass its limit, that limit is given
    and the speed is found. With `turbulent` the layer starts turbulent with this third value."""
    n = len(s)
    skin = np.ones(n - 1) if skin is None else skin
    out = np.empty((n, 4))
    is_turbulent = np.zeros(n, dtype=bool)
    place = np.inf
    if begin is None:
        theta = np.sqrt(0.075 * nu * s[0] / u[0])
        first = _solve3(lambda v: _begin(_At(s[0], v[0], v[1], v[2], u[0]), nu),
                        np.array([theta, 2.2 * theta, 0.0]))
        if first is None:
            raise NoLayer("no layer at the stagnation point")
        out[0] = *first, u[0]
    else:
        delta = 2.59 * begin[0] if begin[1] is None else begin[1]
        out[0] = begin[0], delta, turbulent or 0.0, u[0]
        is_turbulent[0] = turbulent is not None
    for i in range(1, n):
        one = _At(*(np.array([v + 0j]) for v in (s[i - 1], *out[i - 1])))
        mode = "turbulent" if is_turbulent[i - 1] else "laminar"
        while True:
            now = _station(one, float(s[i]), float(u[i]), nu, float(skin[i - 1]), mode, n_crit,
                           trip, scale)
            if mode == "laminar" and (now[2] > n_crit or s[i] > trip):
                mode = "change"
                continue
            break
        out[i] = now
        is_turbulent[i] = mode != "laminar"
        if mode == "change":
            two = _At(*(np.array([v + 0j]) for v in (s[i], now[0], now[1], 0.0, now[3])))
            place = float(_transition(one, two, nu, n_crit, trip).real[0])
    return Side(out[:, 0], out[:, 1], out[:, 2], out[:, 3], is_turbulent, place)


def _station(one: _At, s: float, u: float, nu: float, skin: float, mode: str, n_crit: float,
             trip: float, scale: float) -> tuple[float, float, float, float]:
    """The next point of `march`."""
    def rest(two: _At) -> Any:
        if mode == "change":
            return _change(one, two, nu, skin, n_crit, trip)
        return _panel(one, two, nu, mode == "turbulent", skin, scale)

    limit = H_LAMINAR if mode == "laminar" else H_TURBULENT
    theta, delta, third = (float(v.real[0]) for v in (one.theta, one.delta, one.third))
    if mode == "change":
        third = 0.05
    v = _solve3(lambda v: rest(_At(s, v[0], v[1], v[2], u)), np.array([theta, delta, third]))
    if v is not None and 1.0 < v[1] / v[0] < limit and (mode == "laminar" or 0.0 < v[2] < 1.0):
        return float(v[0]), float(v[1]), float(v[2]), u
    # The limit moves with the layer in front, so that the wake can go back to a low value.
    h = min(max(limit, delta / theta * 0.98), limit) if delta / theta > limit else limit
    v = _solve3(lambda v: rest(_At(s, v[0], h * v[0], v[2], v[1])),
                np.array([theta, float(one.u.real[0]), third]))
    if v is None or (mode != "laminar" and not 0.0 < v[2] < 1.0):
        return theta, delta, third, u
    return float(v[0]), h * float(v[0]), float(v[2]), float(v[1])


# --- The potential flow with sources from the layer ------------------------------------------


@dataclass(frozen=True)
class _Potential:
    """The speed along the panel ends of the body and of the wake: `still + push @ mass`, where
    `mass` is `m` with the sign of the speed."""

    p: panels.Panels
    wake: Real
    """The way from the trailing edge to the panel ends of the wake."""
    still: Real
    push: Real


def _potential(line: Plane, height: float | None) -> _Potential:
    p = panels.closed_line(line, height)
    n = len(p.size)
    first = 0.5 * (p.size[0] + p.size[-1])
    wake = _geometric(first, WAKE, N_WAKE)
    ends = line[0] + wake
    middle, size = 0.5 * (ends[1:] + ends[:-1]), np.diff(wake)
    from_body, dipole = panels.influence(middle, line[:-1], line[1:], height)
    from_wake, _ = panels.influence(middle, ends[:-1], ends[1:], height)
    on_body, _ = panels.influence(p.middle, ends[:-1], ends[1:], height)
    jump = 0.5 * (panels.wake(middle + 1e-9j, line[0], height)
                  + panels.wake(middle - 1e-9j, line[0], height))
    # Each column is a source strength on one panel; the last one is the flow with no layer.
    flow = np.zeros((n + N_WAKE, n + N_WAKE + 1))
    flow[np.arange(n + N_WAKE), np.arange(n + N_WAKE)] = 1.0
    flow[:n, -1] = -p.normal.real
    known = np.column_stack([p.source @ flow[:n] + on_body @ flow[n:],
                             -panels.wake(p.middle, line[0], height)])
    phi = np.linalg.solve(p.dipole, known)
    speed = np.empty((n + 1 + N_WAKE + 1, n + N_WAKE + 2))
    speed[1:n] = np.diff(phi, axis=0) / np.diff(p.way)[:, None]
    speed[1:n, -2] += np.diff(p.middle.real) / np.diff(p.way)
    for end, a, b in ((0, 1, 2), (n, n - 1, n - 2)):
        part = (p.ends[end] - p.ends[a]) / (p.ends[b] - p.ends[a])
        speed[end] = speed[a] + part * (speed[b] - speed[a])
    # Green's formula is true for each circulation. The sources near the trailing edge can change
    # it, so the Kutta condition is a separate equation: the speed is the same on the two sides
    # (`drela1989` eq. 8). `more` is the circulation above the step of the potential.
    more = -(speed[0, :-1] + speed[n, :-1]) / (speed[0, -1] + speed[n, -1])
    phi = phi[:, :-1] + np.outer(phi[:, -1], more)
    speed = speed[:, :-1] + np.outer(speed[:, -1], more)
    behind = (from_body @ flow[:n] + from_wake @ flow[n:] - dipole @ phi
              - np.outer(jump, phi[-1] - phi[0] + more)) / (2.0 * np.pi)
    behind[:, -1] += middle.real
    way = 0.5 * (wake[1:] + wake[:-1])
    speed[n + 1] = 0.5 * (speed[n] - speed[0])
    speed[n + 2: -1] = np.diff(behind, axis=0) / np.diff(way)[:, None]
    speed[-1] = speed[-2]
    # The source strength is the change of the mass along each panel.
    change = np.zeros((n + N_WAKE, n + 1 + N_WAKE + 1))
    for offset, count, sizes, column in ((0, n, p.size, 0), (n, N_WAKE, size, n + 1)):
        i = np.arange(count)
        change[offset + i, column + i] = -1.0 / sizes
        change[offset + i, column + i + 1] = 1.0 / sizes
    along: Real = speed.astype(np.float64)
    return _Potential(p, wake, along[:, -1], along[:, :-1] @ change)


def _geometric(first: float, total: float, n: int) -> Real:
    """`n + 1` values from 0 to `total`; each step is a constant times the one before."""
    low, high = 1.0 + 1e-9, 10.0
    for _ in range(100):
        ratio = 0.5 * (low + high)
        if first * (ratio**n - 1.0) / (ratio - 1.0) > total:
            high = ratio
        else:
            low = ratio
    steps = first * low ** np.arange(n)
    return np.concatenate([[0.0], np.cumsum(steps)]) * total / steps.sum()


# --- All equations together ------------------------------------------------------------------


@dataclass
class _Course:
    """One side from the stagnation point, or the wake."""

    nodes: Index
    sign: float
    s: Real
    skin: Real
    trip: float
    change: int = -1
    """The panel of this side with the transition point."""
    still: tuple[int, float, float] = (0, 0.0, 0.0)
    """The point before the stagnation point, and the slopes of the way `s` over the speeds of the
    state at that point and at the next one."""
    first: int = 0
    """The point where the layer starts: 1 if point 0 is so near the stagnation point that its
    speed is almost 0. `theta` and `delta` are constant there, so point 0 has those of point 1."""


class _System:
    def __init__(self, line: Plane, re: float, vapour: NDArray[np.bool_], height: float | None,
                 trip: tuple[float, float], n_crit: float, x: Real) -> None:
        self.flow = _potential(line, height)
        self.nu, self.vapour, self.n_crit = 1.0 / re, vapour, n_crit
        self.trip, self.x = trip, x
        self.n = len(vapour)
        solid = np.concatenate([[True], ~vapour]) & np.concatenate([~vapour, [True]])
        self.least = np.where(np.concatenate([solid, np.zeros(N_WAKE + 1, dtype=bool)]), *H_LEAST)
        self.returns: Counter[tuple[float, int]] = Counter()
        self.count = self.n + 1 + N_WAKE + 1
        self.nose = float(self.flow.p.ends[int(np.argmin(x[: self.n + 1]))])

    def courses(self, u: Real) -> list[_Course]:
        """The two sides and the wake for the speed `u`: the stagnation point is where the speed
        changes its sign, nearest to the nose."""
        ends, n = self.flow.p.ends, self.n
        turns = np.flatnonzero((u[:n] < 0.0) & (u[1: n + 1] >= 0.0))
        if not len(turns):
            raise NoLayer("no stagnation point")
        i = int(turns[np.argmin(np.abs(ends[turns] - self.nose))])
        still = ends[i] - u[i] * (ends[i + 1] - ends[i]) / (u[i + 1] - u[i])
        # The slopes of `still` over the two speeds, which are positive in the state.
        size, both = ends[i + 1] - ends[i], (u[i + 1] - u[i]) ** 2
        by = -(-u[i + 1] * size / both), u[i] * size / both
        out = []
        for nodes, sign, trip in ((np.arange(i + 1, n + 1), 1.0, self.trip[0]),
                                  (np.arange(i, -1, -1), -1.0, self.trip[1])):
            s = np.maximum(sign * (ends[nodes] - still), 1e-12)
            between = np.minimum(nodes[1:], nodes[:-1])
            # The last panel at the trailing edge is turbulent: the wake is (`drela1987` 4.5).
            last = 0.5 * (s[-1] + s[-2])
            aft = int(np.argmin(self.x[nodes]))
            place = float(np.interp(trip, self.x[nodes][aft:], s[aft:]))
            skin = np.where(self.vapour[between], 0.0, 1.0)
            out.append(_Course(nodes, sign, s, skin, min(place, last),
                               still=(i, -sign * by[0], -sign * by[1]),
                               first=int(s[0] < NEAR * size)))
        nodes = np.arange(n + 1, self.count)
        out.append(_Course(nodes, 1.0, out[0].s[-1] + self.flow.wake, np.zeros(N_WAKE), 0.0))
        return out

    def begin(self) -> tuple[Real, list[_Course]]:
        """The first state: a layer with the speed of the flow without a layer. That speed falls
        to 0 at the trailing edge; a layer that separates there can lead to a second solution with
        a large separation. So the first speed is constant over the last part of the chord."""
        u, n = self.flow.still.copy(), self.n
        aft = np.flatnonzero(self.x[: n + 1] <= self.x[: n + 1].max() - AFT)[[0, -1]]
        u[: aft[0]], u[aft[1] + 1: n + 1] = u[aft]
        u[n + 1:] = np.maximum(u[n + 1:], 0.5 * (u[n] - u[0]))
        sides, state = self.courses(u), np.empty((self.count, 4))
        for side in sides[:2]:
            speed = np.maximum(side.sign * u[side.nodes], 1e-4)
            f = side.first
            found = march(side.s[f:], speed[f:], self.nu, skin=side.skin[f:], n_crit=self.n_crit,
                          trip=side.trip)
            side.change = int(np.argmax(found.turbulent)) - 1 + f
            state[side.nodes[f:]] = np.stack([found.theta, found.speed * found.delta, found.third,
                                          found.speed], axis=1)
            if f:
                state[side.nodes[0]] = state[side.nodes[1]]
                state[side.nodes[0], [1, 3]] *= speed[0] / found.speed[0]
        upper, lower, wake = sides
        a, b = state[upper.nodes[-1]], state[lower.nodes[-1]]
        theta = a[0] + b[0]
        found = march(wake.s, np.maximum(u[wake.nodes], 1e-4), self.nu, skin=wake.skin,
                      begin=(0.5 * theta, min(0.5 * (a[1] / a[3] + b[1] / b[3]),
                                              1.25 * theta)),
                      turbulent=float((a[2] * a[0] + b[2] * b[0]) / theta), scale=WAKE_SCALE)
        state[wake.nodes] = np.stack([2.0 * found.theta, 2.0 * found.speed * found.delta,
                                      found.third, found.speed], axis=1)
        return state, sides

    def signs(self, sides: list[_Course]) -> Real:
        """The sign of the speed along the line at each point."""
        sign = np.ones(self.count)
        sign[sides[1].nodes] = -1.0
        return sign

    def missing(self, state: Real, sign: Real) -> Real:
        """The speed that goes with the mass defects, less the speed of the state."""
        return sign * (self.flow.still + self.flow.push @ (sign * state[:, 1])) - state[:, 3]

    def equations(self, state: Real, sides: list[_Course]) -> tuple[Real, Real]:
        """What is left of the equations, and their slopes over `theta`, `m` and the third value of
        all points. The speed is taken out with its linear equation."""
        sign, u = self.signs(sides), state[:, 3]
        delta = state[:, 1] / u
        rest, slopes = np.zeros((self.count, 3)), np.zeros((self.count, 3, self.count, 3))
        by_speed = np.zeros((self.count, 3, self.count))

        def put(row: Index, function: Callable[..., Any], points: tuple[Index, ...],
                side: _Course, at: tuple[Index, ...]) -> None:
            """The rest of `function` in the rows of the points `row`. It gets for each of `points`
            the values s, theta, delta, third and u; `at` is their place on the side."""
            base = [np.stack([side.s[k], state[q, 0], delta[q], state[q, 2], u[q]]).astype(complex)
                    for k, q in zip(at, points, strict=True)]
            rest[row] = function(*base).real.T
            for number, q in enumerate(points):
                for value in range(5):
                    step = 1e-20 * (np.abs(base[number][value].real) + 1e-10)
                    moved = [b.copy() for b in base]
                    moved[number][value] += 1j * step
                    slope = (function(*moved).imag / step).T
                    if value == 0:
                        i, *by = side.still
                        by_speed[row, :, i] += slope * by[0]
                        by_speed[row, :, i + 1] += slope * by[1]
                    elif value == 1:
                        slopes[row, :, q, 0] += slope
                    elif value == 2:
                        slopes[row, :, q, 1] += slope / u[q][:, None]
                        by_speed[row, :, q] -= slope * (delta[q] / u[q])[:, None]
                    elif value == 3:
                        slopes[row, :, q, 2] += slope
                    else:
                        by_speed[row, :, q] += slope

        nu = self.nu
        for side in sides[:2]:
            q, zero = side.nodes, np.zeros(1, dtype=int)
            f = side.first
            put(q[f: f + 1], lambda v: _begin(_At(*v), nu), (q[f: f + 1],), side, (zero + f,))
            if f:
                put(q[:1], _same, (q[:1], q[1:2]), side, (zero, zero + 1))
            k = np.arange(len(q) - 1)
            for which, turbulent in ((k[f: side.change], False), (k[k > side.change], True)):
                if len(which):
                    put(q[which + 1],
                        lambda a, b, t=turbulent, skin=side.skin[which]: _panel(
                            _At(*a), _At(*b), nu, t, skin),
                        (q[which], q[which + 1]), side, (which, which + 1))
            one = k[side.change: side.change + 1]
            put(q[one + 1],
                lambda a, b, skin=side.skin[one], trip=side.trip: _change(
                    _At(*a), _At(*b), nu, skin, self.n_crit, trip),
                (q[one], q[one + 1]), side, (one, one + 1))
        wake, k = sides[2], np.arange(N_WAKE)

        def in_wake(a: Any, b: Any) -> Any:
            # Two layers with no friction, each with half the thickness (`drela1987` 4.5).
            half = np.array([1.0, 0.5, 0.5, 1.0, 1.0])[:, None]
            return _panel(_At(*(half * a)), _At(*(half * b)), nu, True, wake.skin, WAKE_SCALE)

        put(wake.nodes[1:], in_wake, (wake.nodes[:-1], wake.nodes[1:]), wake, (k, k + 1))
        put(wake.nodes[:1], _join, (sides[0].nodes[-1:], sides[1].nodes[-1:], wake.nodes[:1]),
            wake, (k[:1],) * 3)
        slopes[:, :, :, 1] += by_speed @ (sign[:, None] * self.flow.push * sign)
        rest += by_speed @ self.missing(state, sign)
        return rest, slopes

    def update(self, state: Real, sides: list[_Course]) -> list[_Course]:
        """The sides for the new speed, with the transition points for the new state."""
        turbulent = self._turbulent(sides)
        new = self.courses(self.signs(sides) * state[:, 3])
        for side in new[:2]:
            q = side.nodes
            state[q, 3] = np.maximum(np.abs(state[q, 3]), 1e-9)
            old = sides[0 if side.sign > 0.0 else 1]
            before = int(np.flatnonzero(q == old.nodes[old.change + 1])[0]) - 1
            moved = ~np.isin(q, old.nodes)
            if moved.any():
                # Points that were on the other side of the stagnation point.
                first = int(np.argmin(moved))
                state[q[:first], 0] = state[q[first], 0]
                state[q[:first], 3] = state[q[first], 3] * side.s[:first] / side.s[first]
                state[q[:first], 1] = (state[q[first], 1] / state[q[first], 3]
                                       * state[q[:first], 3])
            u, theta = state[q, 3], state[q, 0]
            h = state[q, 1] / u / theta
            rate = _growth(h + 0j, u * theta / self.nu + 0j).real / theta
            waves = np.concatenate([[0.0], np.cumsum(0.5 * (rate[1:] + rate[:-1])
                                                     * np.diff(side.s))])
            over = np.flatnonzero((waves[1:] >= self.n_crit) | (side.s[1:] >= side.trip))
            # Behind the old transition point the shape is still that of a turbulent layer, in which
            # no waves grow, so the point goes downstream by one panel in each step.
            side.change = min(int(over[0]), before + 1)
            # A panel end can be laminar with transition before it, and turbulent with transition
            # behind it. Then the steps go from one panel to the next and back. The transition
            # point is that panel end.
            if side.change < before:
                self.returns[side.sign, int(q[side.change + 1])] += 1
            elif self.returns[side.sign, int(q[before + 1])] >= RETURNS:
                side.change = before
            laminar = np.arange(len(q)) <= side.change
            state[q[laminar], 2] = waves[laminar]
            fresh = ~laminar & ~turbulent[q]
            state[q[fresh], 2] = FIRST_SHEAR * _equilibrium(
                h[fresh] + 0j, (u * theta / self.nu)[fresh] + 0j).real
        return new

    def solve(self) -> tuple[Real, list[_Course], int]:
        state, sides = self.begin()
        for step in range(STEPS):
            rest, slopes = self.equations(state, sides)
            if not (np.isfinite(rest).all() and np.isfinite(slopes).all()):
                raise NoLayer("the equations have no value")
            size = 3 * self.count
            change = np.linalg.solve(slopes.reshape(size, size), -rest.reshape(size)).reshape(
                self.count, 3)
            sign = self.signs(sides)
            faster = self.missing(state, sign) + sign * (self.flow.push @ (sign * change[:, 1]))
            u = state[:, 3]
            delta = state[:, 1] / u
            thicker = (change[:, 1] - delta * faster) / u
            change = np.column_stack([change[:, 0], thicker, change[:, 2], faster])
            whole = self._part(state, delta, change, sides)
            part = whole if step < WHOLE else 0.5 * whole
            state = state + part * change
            state[:, 1] = np.maximum(delta + part * thicker, self.least * state[:, 0]) * state[:, 3]
            small = np.abs(change[:, [0, 1, 3]]) / np.stack(
                [state[:, 0], delta, np.ones(self.count)], axis=1)
            most = float(small[self._started(sides)].max())
            old, sides = sides, self.update(state, sides)
            same = all(a.nodes[a.change] == b.nodes[b.change]
                       for a, b in zip(old[:2], sides[:2], strict=True))
            if whole == 1.0 and same and most < TOLERANCE:
                return state, sides, step + 1
        raise NoLayer(f"not finished after {STEPS} steps")

    def _turbulent(self, sides: list[_Course]) -> NDArray[np.bool_]:
        turbulent = np.zeros(self.count, dtype=bool)
        for side in sides[:2]:
            turbulent[side.nodes[side.change + 1:]] = True
        turbulent[sides[2].nodes] = True
        return turbulent

    def _started(self, sides: list[_Course]) -> NDArray[np.bool_]:
        started = np.ones(self.count, dtype=bool)
        for side in sides[:2]:
            started[side.nodes[:side.first]] = False
        return started

    def _part(self, state: Real, delta: Real, change: Real,
              sides: list[_Course]) -> float:
        """The part of a step that keeps each change small (the limits of a step are a choice)."""
        turbulent = self._turbulent(sides)
        started = self._started(sides)
        # The points beside the stagnation point can change their side, so their speed is free.
        inner = np.concatenate([sides[0].nodes[2:], sides[1].nodes[2:], sides[2].nodes])
        relative = np.concatenate([(change[:, 0] / state[:, 0])[started],
                                   (change[:, 1] / delta)[started],
                                   change[turbulent, 2] / state[turbulent, 2],
                                   change[inner, 3] / state[inner, 3]])
        most = max(float((relative / 1.5).max()), float((-relative / 0.5).max()),
                   float(np.abs(change[:, 3]).max()) / 0.25)
        return min(1.0, 1.0 / most) if most > 0.0 else 1.0


def _same(one: Any, two: Any) -> Any:
    a, b = _At(*one), _At(*two)
    return np.stack([a.theta / b.theta - 1.0, a.delta / b.delta - 1.0, a.third])


def _join(upper: Any, lower: Any, wake: Any) -> Any:
    """The start of the wake (`drela1989` eq. 28 and 29)."""
    (a, b, w) = (_At(*v) for v in (upper, lower, wake))
    theta = a.theta + b.theta
    shear = (a.third**2 * a.theta + b.third**2 * b.theta) / theta
    return np.stack([w.theta / theta - 1.0, w.delta / (a.delta + b.delta) - 1.0,
                     w.third**2 / shear - 1.0])


# --- Results ---------------------------------------------------------------------------------


def viscous(line: Plane, *, re: float, vapour: NDArray[np.bool_] | None = None,
            height: float | None = None, trip: tuple[float, float] = (1.0, 1.0),
            n_crit: float = 9.0, x: Real | None = None) -> Layer:
    """The flow round the closed line `line` (in the frame of the flow, from the lower trailing
    edge) with its boundary layer. `trip` is x of the trips on the upper and the lower side, `x`
    the place of the panel ends along the chord (`None`: along the flow), and `vapour` says which
    panels are a cavity."""
    if abs(line[0] - line[-1]) > 1e-6:
        raise ValueError("the boundary layer needs a closed trailing edge")
    vapour = np.zeros(len(line) - 1, dtype=bool) if vapour is None else vapour
    front = line.real - line.real.min() if x is None else x
    system = _System(line, re, vapour, height, trip, n_crit,
                     np.concatenate([front, front[0] + _wake_ends(line)]))
    with np.errstate(all="ignore"):
        state, sides, steps = system.solve()
    u = state[:, 3]
    total = system.signs(sides) * u
    n, p = system.n, system.flow.p
    cp = 1.0 - (0.5 * (total[1: n + 1] + total[:n])) ** 2
    cl, _, cm = panels.loads(cp, p, np.arange(n), height)
    delta = state[:, 1] / u
    friction = np.zeros(n)
    places = []
    for side in sides[:2]:
        q, k = side.nodes, np.arange(len(side.nodes) - 1)
        h, reynolds = delta[q] / state[q, 0] + 0j, u[q] * state[q, 0] * re + 0j
        both = np.where(np.arange(len(q)) <= side.change, _laminar(h, reynolds)[1].real,
                        _turbulent_friction(h, reynolds).real)
        friction[np.minimum(q[1:], q[:-1])] = side.skin * (both[1:] + both[:-1])
        i = side.change
        ends = [_At(side.s[k[i: i + 1] + j] + 0j, *(v[q[i + j: i + j + 1]] + 0j for v in (
            state[:, 0], delta, state[:, 2], u))) for j in (0, 1)]
        s = _transition(ends[0], ends[1], 1.0 / re, n_crit, side.trip).real
        places.append(float(np.interp(s, side.s, system.x[q])[0]))
    return Layer(cl, 2.0 * float(state[-1, 0]), cm, system.x, total, state[:, 0], delta, friction,
                 cp, p.size, (places[0], places[1]), steps)


@dataclass(frozen=True)
class CavityLayer:
    k: float
    """The mean of `-cp` over the cavity in front of its closing part (`krishnaswamy2000` 5.4: with
    a boundary layer the pressure is only about constant)."""
    cl: float
    cd: float
    cd_cavity: float
    """The part of `cd` from the closing part of the cavity (`brewer1995` eq. 3.41 and 3.42)."""
    cm: float
    still: partial.PartialFlow
    """The cavity in potential flow, which gives the shape."""
    layer: Layer


def with_cavity(points: NDArray[np.floating[Any]], alpha_deg: float, *, length: float, re: float,
                start: float = 0.0, height: float | None = None, end: float = partial.END,
                trip: tuple[float, float] = (1.0, 1.0), n_crit: float = 9.0) -> CavityLayer:
    """A section with a cavity from x = `start` to x = `length` on its upper side. The shape of the
    cavity is that of the potential flow (`brewer1995` 3.2)."""
    still = partial.partial_cavity(points, alpha_deg, length=length, start=start, height=height,
                                   end=end)
    line, turn = still.line, np.exp(1j * np.deg2rad(alpha_deg))
    layer = viscous(line, re=re, vapour=still.vapour, height=height, trip=trip, n_crit=n_crit,
                    x=1.0 + ((line - line[0]) * turn).real)
    even = still.vapour & (still.falls == 0.0)
    size = np.abs(np.diff(line))[even]
    k = float(-(layer.cp[even] * size).sum() / size.sum())
    return CavityLayer(k, layer.cl, layer.cd + still.cd, still.cd, layer.cm, still, layer)


def separation(points: NDArray[np.floating[Any]], alpha_deg: float, *, re: float,
               height: float | None = None) -> float | None:
    """x where a laminar layer separates on the upper side of the wet section, or `None`. A cavity
    starts just behind this place (`brewer1995` 3.6)."""
    flow = wet(points, alpha_deg, re=re, height=height)
    n = len(flow.cp)
    ends = np.concatenate([[0.0], np.cumsum(flow.ways)])
    first = int(np.argmax(flow.speed[: n + 1] > 0.0))
    s = ends[first:] - ends[first] + 0.5 * flow.ways[first]
    with np.errstate(all="ignore"):
        side = march(s, flow.speed[first: n + 1], 1.0 / re, n_crit=np.inf)
    apart = np.flatnonzero(side.delta / side.theta >= H_LAMINAR - 1e-6)
    return float(flow.x[first + apart[0]]) if len(apart) else None


def _wake_ends(line: Plane) -> Real:
    size = np.abs(np.diff(line))
    return _geometric(0.5 * float(size[0] + size[-1]), WAKE, N_WAKE)


def wet(points: NDArray[np.floating[Any]], alpha_deg: float, *, re: float,
        height: float | None = None, trip: tuple[float, float] = (1.0, 1.0),
        n_crit: float = 9.0, n: int = 100) -> Layer:
    """The section with no cavity. `points` start at the upper trailing edge, which must be
    closed."""
    section = np.asarray(points, dtype=np.float64)
    z: Plane = (section[:, 0] + 1j * section[:, 1])[::-1]
    if abs(z[0] - z[-1]) > 1e-6:
        raise ValueError("the boundary layer needs a closed trailing edge")
    way = np.concatenate([[0.0], np.cumsum(np.abs(np.diff(z)))])
    nose = int(np.argmin(z.real))
    parts = panels.curve(way[: nose + 1], z[: nose + 1]), panels.curve(way[nose:], z[nose:])
    line = np.concatenate([parts[0](way[nose] * panels.both_ends(n)),
                           parts[1](way[nose] + (way[-1] - way[nose]) * panels.both_ends(n))[1:]])
    return viscous(panels.turned(line, alpha_deg, height), re=re, height=height, trip=trip,
                   n_crit=n_crit, x=np.real(line))
