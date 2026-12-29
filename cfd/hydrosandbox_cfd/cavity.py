"""Steady potential flow round a section with a cavity that closes behind it (design of
2026-12-28, section 11).

Constant sources and dipoles on straight panels, Green's formula and Morino's Kutta condition
(`kinnas1993` eq. 13 and 15). The wet part of the section has no flow through it. The cavity has
the speed `U sqrt(1 + K)` (eq. 7) and no flow through it (eq. 5). It starts at `start` on the upper
side and at the trailing edge, and it ends with the curved end plate of `fine1992` (eq. C.4).

`fine1992` moves the panels step by step and picks the two lengths of the end plate by hand, until
the pressure is smooth where the cavity meets the plate (C.2.1). Without that condition the flow
speed is infinite there and K is not unique. Here the smooth pressure is an equation at the two
joints, and all equations are solved together with Newton's method. Unknown are the angles of the
cavity panels, the height of the end point, and K or the length.

The chord is 1, the speed is 1 and the flow goes along x. Lift, drag and moment are for the
pressure of the cavity on the part of the section that is not wet.
"""

import dataclasses
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

import numpy as np
from numpy.typing import NDArray
from scipy.interpolate import CubicSpline
from scipy.optimize import brentq

type Real = NDArray[np.float64]
type Plane = NDArray[np.complex128]

END = (0.11 / 1.5, 0.15 / 1.5)
"""The lengths of the lower and the upper end plate, in parts of the length of the cavity: the
values of `fine1992` Table C.2, where the length is 1.5. The result almost does not depend on them,
because the pressure is smooth at the joints."""
OPEN = 0.3
"""The height of the first shape at the joints is at least this part of its largest height."""
SHORTEST = 1.2
"""A cavity ends at this length or behind it, in chords. A choice: the end plate must fit behind
the trailing edge. `brennen2014` 8.8 gives 4/3 as the shortest steady one."""
FIRST_LENGTH, FIRST_INCIDENCE = 2.0, 20.0
"""The first solution has this length (chords) for a given K, and this incidence (degrees): there
the cavity is thick and the first shape is good enough. The other solutions follow from it."""
FIRST_STEPS = (3, 6, 2, 10)
"""The steps of the first shape before Newton's method: the next value when there is no solution."""
N_WET, N_END = 40, 12
"""Panels on the wet lower side, and on each end plate."""
N_FIRST, N_BEHIND = 20, 30
"""Panels on each side of the cavity behind the trailing edge: of the first solution, and of all
others. On the upper side there are `N_WET` more: they are opposite the wet panels, because the two
sides of a thin cavity are closer together than the size of a panel."""
MOST = 2
"""A step from one solution to the next that needs new slopes more often is halved."""
ORDER = 4
"""The panels of the extrapolation to the ends of the wet part (`_to_zero`)."""
TOLERANCE = 1e-8
STARTS = (0.1, 0.0005, 0.001, 0.002, 0.005, 0.01, 0.02, 0.05, 0.2, 0.3, 0.4, 0.5, 0.65, 0.8)
"""x of the start points of the search for the smooth start; the first is its begin."""


@dataclass(frozen=True)
class Flow:
    k: float | None
    """The cavitation number (`None`: wet)."""
    cl: float
    cd_pressure: float
    cd_friction: float
    """The ITTC 57 line on the wet length (0 with no Reynolds number)."""
    cm: float
    """About the quarter chord, nose up."""
    x: Real
    cp: Real
    """The pressure coefficient of the wet panels at `x`, from the lower trailing edge."""
    start: float | None = None
    """x of the start of the cavity on the upper side."""
    length: float | None = None
    """From the leading edge to the end of the cavity, along the flow."""
    lowest: float | None = None
    """The lowest `Cp + K` on the wet part. Below 0 the lower side cavitates too."""
    lowest_before_start: float | None = None
    """The same, only on the upper side."""
    clearance: float | None = None
    """The smallest height of the cavity above the section. Below 0 the cavity cuts it."""
    shape: Real | None = None
    """The panel ends of the section and its cavity in the frame of the flow."""

    @property
    def cd(self) -> float:
        return self.cd_pressure + self.cd_friction


class NoSolution(RuntimeError):
    """Newton's method finds no cavity."""


def _influence(at: Plane, z1: Plane, z2: Plane, height: float | None) -> tuple[Real, Real]:
    """The integrals of `ln R` and of `d ln R / dn` over each panel (columns) at each point (rows).
    The normal is on the left side of the way from `z1` to `z2`. The channel has walls at y = 0 and
    `height`: its images are a closed form."""
    size = np.abs(z2 - z1)
    along = (z2 - z1) / size
    first: Plane = np.asarray((at[:, None] - z1) / along, dtype=np.complex128)
    last: Plane = np.asarray(first - size, dtype=np.complex128)
    # A point on its own panel is on the line: the dipole integral has no value of its own there.
    first = np.where(np.abs(first.imag) < 1e-14, first.real, first)
    last = np.where(np.abs(last.imag) < 1e-14, last.real, last)
    source = (first * np.log(first) - last * np.log(last)).real - size
    dipole = -np.angle(last / first)
    dipole = np.where((first.imag == 0.0) & (first.real > 0.0) & (last.real < 0.0), 0.0, dipole)
    if height is None:
        return source, dipole
    a, normal = 0.5 * np.pi / height, 1j * along
    for g, w in zip(*np.polynomial.legendre.leggauss(2), strict=True):
        point, weight = z1 + 0.5 * (1.0 + g) * size * along, 0.5 * w * size
        u = a * (at[:, None] - point)
        near = np.abs(u) < 1e-3
        safe = np.where(near, 1.0, u)
        source = source + weight * np.log(np.abs(2.0 * a * np.where(near, 1.0 + u**2 / 6.0,
                                                                    np.sinh(safe) / safe)))
        slope = a * np.where(near, u / 3.0, 1.0 / np.tanh(safe) - 1.0 / safe)
        dipole = dipole - weight * (normal * slope).real
        v = a * (at[:, None] - point.conj())
        source = source + weight * np.log(np.abs(2.0 * np.sinh(v)))
        dipole = dipole - weight * (normal.conj() * a / np.tanh(v)).real
    return source, dipole


def _wake(at: Plane, end: complex, height: float | None) -> Real:
    """The integral of `d ln R / dn` over the straight wake from `end` to infinity."""
    if height is None:
        return np.angle(end - at)
    a = np.pi / height
    return (np.angle(1.0 - np.exp(a * (at - end)))
            - np.angle(1.0 - np.exp(a * (at - np.conj(end)))))


@dataclass(frozen=True)
class _Panels:
    middle: Plane
    size: Real
    normal: Plane
    ends: Real
    """The length of the way at the panel ends."""
    way: Real
    """The length of the way at the panel middles."""
    dipole: Real
    source: Real


def _panels(z: Plane, height: float | None) -> _Panels:
    """The equation `dipole @ phi = source @ dphi/dn` for a closed line with its wake."""
    step = np.diff(z)
    size, middle = np.abs(step), 0.5 * (z[1:] + z[:-1])
    source, dipole = _influence(middle, z[:-1], z[1:], height)
    dipole[np.diag_indices(len(size))] += np.pi
    wake = _wake(middle, z[0], height)
    dipole[:, -1] += wake
    dipole[:, 0] -= wake
    ends = np.concatenate([[0.0], np.cumsum(size)])
    return _Panels(middle, size, 1j * step / size, ends, 0.5 * (ends[1:] + ends[:-1]),
                   dipole, source)


def _to_zero(distance: Real) -> Real:
    """The weights that extrapolate the potential to the start of a cavity, after the part with the
    speed of the cavity is taken away. The rest goes with the powers 0, 3/2, 2 and 5/2 of the
    distance: at a free streamline the angle of the flow goes with the root of the distance."""
    d = np.abs(distance) / np.abs(distance).max()
    return np.linalg.inv(d[:, None] ** np.array([0.0, 1.5, 2.0, 2.5])[: len(d)])[0]


def _spaced(n: int, first: float) -> Real:
    """`n + 1` values from 0 to 1, close together at 0. The first step is near `first`."""
    even = 1.0 - np.cos(np.linspace(0.0, 0.5 * np.pi, n + 1))
    return even ** float(np.clip(np.log(first) / np.log(even[1]), 0.7, 2.5))


def _both(n: int, power: float = 1.0) -> Real:
    """`n + 1` values from 0 to 1, close together at both ends; at 1 more with `power`."""
    return 1.0 - np.cos(np.linspace(0.0, 0.5 * np.pi, n + 1)) ** (2.0 * power)


def _loop(points: NDArray[np.floating[Any]], alpha_deg: float, height: float | None) -> Plane:
    """The section in the frame of the flow, from the lower trailing edge. It turns about its
    quarter chord, which is in the middle of the channel."""
    p = np.asarray(points, dtype=np.float64)
    return _turned((p[:, 0] + 1j * p[:, 1])[::-1], alpha_deg, height)


def _turned(z: Plane, alpha_deg: float, height: float | None) -> Plane:
    """From the frame of the chord to the frame of the flow."""
    middle = 0.0 if height is None else 0.5j * height
    return (z - 0.25) * np.exp(-1j * np.radians(alpha_deg)) + middle


def _friction(re: float | None) -> float:
    """The ITTC 57 line. `kinnas2003` 5.1 puts a friction coefficient for the Reynolds number on
    the wet part and does not name the line; the simulator uses this one (`walree1999` 2.7)."""
    return 0.0 if re is None else 0.075 / (np.log10(re) - 2.0) ** 2


def _loads(pressure: Real, p: _Panels, which: NDArray[np.intp],
           height: float | None) -> tuple[float, float, float]:
    """Lift, drag and moment of a pressure on some panels."""
    force = -pressure * p.normal[which] * p.size[which]
    arm = p.middle[which] - (0.0 if height is None else 0.5j * height)
    return (float(force.imag.sum()), float(force.real.sum()),
            float(-(arm.conj() * force).imag.sum()))


def wet(points: NDArray[np.floating[Any]], alpha_deg: float, *, height: float | None = None,
        re: float | None = None, n: int = 100) -> Flow:
    """The flow with no cavity. `points` start at the upper trailing edge, which must be closed."""
    z = _loop(points, alpha_deg, height)
    if abs(z[0] - z[-1]) > 1e-6:
        raise ValueError("the wet flow needs a closed trailing edge")
    way = np.concatenate([[0.0], np.cumsum(np.abs(np.diff(z)))])
    nose = int(np.argmax(np.abs(z - z[0])))
    curves = (_curve(way[: nose + 1], z[: nose + 1]), _curve(way[nose:], z[nose:]))
    line = np.concatenate([curves[0](way[nose] * _both(n)),
                           curves[1](way[nose] + (way[-1] - way[nose]) * _both(n))[1:]])
    p = _panels(line, height)
    phi = np.linalg.solve(p.dipole, -p.source @ p.normal.real)
    speed = np.gradient(phi + p.middle.real, p.way, edge_order=2)
    cl, cd, cm = _loads(1.0 - speed**2, p, np.arange(2 * n), height)
    x = _chord(p.middle, alpha_deg, height)
    return Flow(None, cl, cd, _friction(re) * float(p.size.sum()), cm, x, 1.0 - speed**2)


def _curve(way: Real, z: Plane) -> Any:
    """A smooth curve through the points; a straight line for two of them."""
    if len(z) < 4:
        return lambda s: np.interp(s, way, z.real) + 1j * np.interp(s, way, z.imag)
    return CubicSpline(way, z)


def _chord(z: Plane, alpha_deg: float, height: float | None) -> Real:
    """x along the chord."""
    centre = 0.0 if height is None else 0.5j * height
    return ((z - centre) * np.exp(1j * np.radians(alpha_deg))).real + 0.25


def incidence(points: NDArray[np.floating[Any]], cl: float, *,
              height: float | None = None) -> float:
    """The incidence (degrees) at which the wet flow has the lift `cl`."""
    return float(brentq(lambda a: wet(points, a, height=height).cl - cl, -10.0, 20.0,
                        xtol=1e-6))  # pyright: ignore[reportArgumentType]


@dataclass
class _Cavity:
    """The equations of one start point."""

    line: Plane
    """The panel ends of the wet part, from the lower trailing edge to the start."""
    end: tuple[float, float]
    height: float | None
    n: int
    """Panels on each side of the cavity behind the trailing edge."""

    def __post_init__(self) -> None:
        self.front = float(self.line.real.min())

    def guess(self, length: float, steps: int) -> Real:
        """The first state: a slender cavity, then some steps of `kinnas1993` eq. 16, where each
        panel turns until there is no flow through it."""
        tail = float(np.angle(self.line[0] - self.line[1]))
        head = self.line[-1] - self.line[-2]
        slope = max(abs(tail), 0.01)
        begin = float(np.angle(head)) if head.real > 0.0 else 1.6 * slope
        n = N_WET + self.n
        w = np.concatenate([np.linspace(begin, -1.2 * slope, n),
                            np.linspace(tail, 0.3 * slope, self.n), [0.0, 1.0, length]])
        for _ in range(steps):
            w = self._opened(w)
            # The rest is a straight line over the speed: take the speed of the smallest jumps.
            one, two = w.copy(), w.copy()
            one[-2], two[-2] = 1.0, 1.1
            one, two = self.solve(one)[0], self.solve(two)[0]
            slope = (two - one) / 0.1
            w[-2] = 1.0 - float(slope[-2:] @ one[-2:] / (slope[-2:] @ slope[-2:]))
            turn = (one + slope * (w[-2] - 1.0))[:-2] / w[-2]
            turn[n:] *= -1.0
            w[:-3] += np.clip(turn, -0.3, 0.3)
        return self._opened(w)

    def _opened(self, w: Real) -> Real:
        """The same shape with its two sides apart at the joints (`OPEN`), and with the end point
        at half the height between them."""
        z, n = self.shape(w), N_WET + self.n
        low, up = z[N_END: N_END + self.n + 1][::-1], z[-1 - N_END - n: -N_END]
        behind = np.linspace(0.0, 1.0, 21)[:-1] * (low[-1].real - low[0].real) + low[0].real
        height = np.interp(behind, up.real, up.imag) - np.interp(behind, low.real, low.imag)
        missing = OPEN * float(height.max()) - (up[-1].imag - low[-1].imag)
        w = w.copy()
        if missing > 0.0:
            # Each side turns by an angle that grows from its start; half of `missing` for each.
            for part, side, sign in ((slice(0, n), up, 1.0), (slice(n, -3), low, -1.0)):
                way = np.cumsum(np.abs(np.diff(side)))
                w[part] += sign * missing * way / way[-1] ** 2
        z = self.shape(w)
        w[-3] = 0.5 * (z[N_END].imag + z[-1 - N_END].imag)
        return w

    def is_open(self, w: Real) -> bool:
        """The upper side is above the lower side. The equations also have solutions where the
        sides cross near the end; they are not a flow."""
        z = self.shape(w)
        low, up = z[: N_END + self.n + 1][::-1], z[-1 - N_END - self.n:]
        return bool((np.interp(low.real[1:-1], up.real, up.imag) > low.imag[1:-1]).all())

    def finer(self, w: Real) -> Real:
        """A state of `N_FIRST` panels on the panels of this one."""
        def more(angle: Real) -> Real:
            old, new = ((np.arange(n) + 0.5) / n for n in (N_FIRST, self.n))
            return np.interp(new, old, angle)

        over, up, low, rest = np.split(w, [N_WET, N_WET + N_FIRST, N_WET + 2 * N_FIRST])
        return np.concatenate([over, more(up), more(low), rest])

    def shape(self, w: Real) -> Plane:
        """The panel ends for a state: the angles of the panels on the upper and the lower side, the
        height of the end point, the speed on the cavity and its length."""
        length, n = float(w[-1]), N_WET + self.n
        x, angle = self.front + length, (w[:n], w[n:-3])
        end = x + 1j * w[-3]
        sides = []
        tail = self.line[0]
        for first, t, plate in zip((self.line[-1], tail), angle, self.end[::-1], strict=True):
            behind = x - plate * length - tail.real
            step = behind * np.diff(_spaced(self.n, abs(self.line[1] - tail) / behind))
            if len(t) > self.n:
                over = np.diff(_both(N_WET, 1.5)) * (tail.real - first.real)
                step = np.concatenate([over[::-1], step])
            scale = (x - plate * length - first.real) / float((step * np.cos(t)).sum())
            side = first + scale * np.concatenate([[0.0], np.cumsum(step * np.exp(1j * t))])
            sides.append((side, _plate(side[-1], np.tan(1.5 * t[-1] - 0.5 * t[-2]), end)))
        (up, up_end), (low, low_end) = sides
        return np.concatenate([low_end[::-1], low[::-1][1:], self.line[1:], up[1:], up_end[1:]])

    def solve(self, w: Real) -> tuple[Real, dict[str, Any]]:
        """What is left of the equations: the flow through the cavity panels, and the jump of the
        potential at the two joints. The second value has the flow."""
        z, speed = self.shape(w), float(w[-2])
        p = _panels(z, self.height)
        n, n_wet = len(p.size), len(self.line) - 1
        low = np.arange(N_END, N_END + self.n)
        wetted = np.arange(low[-1] + 1, low[-1] + 1 + n_wet)
        up = np.arange(wetted[-1] + 1, wetted[-1] + 1 + N_WET + self.n)
        solid = np.concatenate([np.arange(N_END), wetted, np.arange(n - N_END, n)])
        x, normal = p.middle.real, p.normal.real
        # phi = a @ v + a0 and dphi/dn = b @ v + b0; v is phi on solid panels, dphi/dn on others.
        a, b, a0, b0 = np.zeros((n, n)), np.zeros((n, n)), np.zeros(n), np.zeros(n)
        a[solid, solid] = 1.0
        b0[solid] = -normal[solid]
        potential = {}
        for name, side, near, begin, sign in (
            ("up", up, wetted[-ORDER:], p.ends[up[0]], 1.0),
            ("low", low, wetted[:ORDER], p.ends[wetted[0]], -1.0),
        ):
            weights = _to_zero(p.way[near] - begin)
            b[side, side] = 1.0
            a[np.ix_(side, near)] = weights
            shift = weights @ (x[near] - speed * sign * (p.way[near] - begin))
            a0[side] = shift - x[side] + speed * sign * (p.way[side] - begin)
            potential[name] = (weights, near, begin, sign)
        v = np.linalg.solve(p.dipole @ a - p.source @ b, p.source @ b0 - p.dipole @ a0)
        total = a @ v + a0 + x
        through = b @ v + b0 + normal
        at_start = {name: weights @ (total[near] - speed * sign * (p.way[near] - begin))
                    for name, (weights, near, begin, sign) in potential.items()}
        jump = []
        for name, plate, joint in (("up", np.arange(n - N_END, n - N_END + ORDER),
                                    p.ends[n - N_END]),
                                   ("low", np.arange(N_END - ORDER, N_END), p.ends[N_END])):
            sign, begin = potential[name][3], potential[name][2]
            rise = total[plate] - speed * sign * (p.way[plate] - begin)
            jump.append(_to_zero(p.way[plate] - joint) @ rise - at_start[name])
        rest = np.concatenate([through[up], through[low[::-1]], 20.0 * np.array(jump)])
        return rest, {"p": p, "z": z, "total": total, "wet": wetted, "up": up,
                      "ends": at_start}

    def newton(self, w: Real, hold: int, slopes: Real | None = None,
               most: int = 20) -> tuple[Real, Real | None]:
        """The solution near `w`, with the speed (`hold` -2) or the length (`hold` -1) as it is,
        and its slopes. `slopes` are those of a solution near it. They are found again only when a
        step with the old ones is not good, and `most` times."""
        free = np.delete(np.arange(len(w)), hold)
        now, fresh = self._rest(w), False
        for _ in range(60):
            size = float(np.linalg.norm(now))
            if not np.isfinite(size):
                raise NoSolution("the first shape is not possible")
            if size < TOLERANCE:
                if not self.is_open(w):
                    raise NoSolution("the two sides of the cavity cross")
                return w, slopes
            if slopes is None:
                most -= 1
                if most < 0:
                    raise NoSolution("Newton's method needs too many steps")
                slopes, fresh = np.empty((len(free), len(free))), True
                for column, j in enumerate(free):
                    moved = w.copy()
                    moved[j] += 1e-6
                    slopes[:, column] = (self.solve(moved)[0] - now) / 1e-6
            try:
                step = np.linalg.solve(slopes, -now)
            except np.linalg.LinAlgError:
                raise NoSolution("the equations have no single solution") from None
            part = min(1.0, 0.25 / float(np.abs(step).max()))
            while True:
                after = w.copy()
                after[free] += part * step
                rest = self._rest(after)
                good = float(np.linalg.norm(rest)) / size
                if good < (1.0 - 0.1 * part if fresh else 0.3):
                    break
                part *= 0.5
                if part < 1e-2 or not fresh:
                    break
            if good >= (1.0 - 0.1 * part if fresh else 0.3):
                if fresh:
                    raise NoSolution("Newton's method has no smaller rest")
                slopes = None
                continue
            # Broyden's change of the slopes.
            moved = part * step
            slopes = slopes + np.outer(rest - now - slopes @ moved, moved) / (moved @ moved)
            w, now, fresh = after, rest, False
        raise NoSolution("Newton's method did not finish")

    def _rest(self, w: Real) -> Real:
        """The rest, or infinity for a shape that is not possible: also one with its joints in front
        of the trailing edge."""
        if self.front + (1.0 - max(self.end)) * w[-1] <= self.line[0].real:
            return np.full(len(w) - 1, np.inf)
        with np.errstate(all="ignore"):
            try:
                rest = self.solve(w)[0]
            except np.linalg.LinAlgError:
                return np.full(len(w) - 1, np.inf)
        return np.where(np.isfinite(rest), rest, np.inf)


def _follow(at: Callable[[float], _Cavity], w: Real, hold: int, begin: float, to: float,
            held: bool = False, slopes: Real | None = None) -> tuple[Real, Real | None]:
    """The state at `to` from the state `w` at `begin`: in steps, each from the straight line
    through the last two states. A step without a solution is halved. With `held` the value that
    changes is the held part of the state itself. The second value has the slopes there."""
    done, step, before = 0.0, 1.0 if slopes is not None else 0.5, None
    while done < 1.0:
        part = min(1.0, done + step)
        guess = w if before is None else w + (part - done) / (done - before[0]) * (w - before[1])
        guess = guess.copy()
        if held:
            guess[hold] = begin + part * (to - begin)
        try:
            found, slopes = at(begin + part * (to - begin)).newton(guess, hold, slopes,
                                                                       MOST)
        except NoSolution:
            step, slopes = 0.5 * step, None
            if step < 0.01:
                raise NoSolution(f"no cavity between {begin:.4g} and {to:.4g}") from None
            continue
        before, w, done = (done, w), found, part
        step *= 1.5
    return w, slopes


def _plate(first: complex, slope: float, end: complex) -> Plane:
    """The end plate `y = a x + b sqrt(length - x) + c` (`fine1992` eq. C.4): it has the slope of
    the cavity at `first` and it is vertical at `end`."""
    length = end.real - first.real
    b = 2.0 * (first.imag - end.imag + length * slope) / np.sqrt(length)
    a = slope + b / (2.0 * np.sqrt(length))
    t = np.linspace(1.0, 0.0, N_END + 1)
    x = length * (1.0 - t**2)
    return first.real + x + 1j * (a * (x - length) + b * np.sqrt(length) * t + end.imag)


def full_cavity(points: NDArray[np.floating[Any]], alpha_deg: float, *, k: float | None = None,
                length: float | None = None, start: float | None = None,
                height: float | None = None, re: float | None = None,
                end: tuple[float, float] = END) -> Flow:
    """The flow with a cavity that closes behind the section, for a given `k` or a given `length`.
    `start` is x of the start on the upper side; `None` finds the smooth start (`kinnas2003`
    2.2.5). `height` is the height of a channel, in chords."""
    if (k is None) == (length is None):
        raise ValueError("give one of k and length")
    if length is not None and length < SHORTEST:
        raise ValueError(f"the cavity must be longer than {SHORTEST:g} chords")
    problem = _Problem(np.asarray(points, dtype=np.float64), alpha_deg, k, length, height, re, end)
    return problem.at(start) if start is not None else problem.smooth()


class _Problem:
    """One section and one K or length, with the last solution as the first shape of the next."""

    def __init__(self, points: Real, alpha_deg: float, k: float | None, length: float | None,
                 height: float | None, re: float | None, end: tuple[float, float]) -> None:
        self.alpha, self.k, self.length = alpha_deg, k, length
        self.height, self.re, self.end = height, re, end
        self.section = (points[:, 0] + 1j * points[:, 1])[::-1]
        self.way = np.concatenate([[0.0], np.cumsum(np.abs(np.diff(self.section)))])
        nose = int(np.argmin(self.section.real))
        self.nose = float(self.way[nose])
        self.parts = (_curve(self.way[: nose + 1], self.section[: nose + 1]),
                      _curve(self.way[nose:], self.section[nose:]))
        self.last: tuple[float, Real, Real | None] | None = None

    def _line(self, start: float) -> Plane:
        """The panel ends on the wet part, in the frame of the chord: close together at the trailing
        edge, the nose and the start."""
        if start <= 0.0:
            return self.parts[0](self.nose * _both(N_WET, 1.5))
        front = self.parts[0](self.nose * _both(N_WET))
        after = self.way >= self.nose
        to = float(np.interp(start, self.section.real[after], self.way[after]))
        n = max(8, round(N_WET * np.sqrt((to - self.nose) / self.nose) / 1.2))
        return np.concatenate([front,
                               self.parts[1](self.nose + (to - self.nose) * _both(n))[1:]])

    def _cavity(self, start: float, alpha: float, n: int | None = None) -> _Cavity:
        return _Cavity(_turned(self._line(start), alpha, self.height), self.end, self.height,
                       n or N_BEHIND)

    def at(self, start: float) -> Flow:
        hold = -1 if self.k is None else -2
        cavity = self._cavity(start, self.alpha)
        if self.last is None:
            w, slopes = self._first(start), None
            if self.k is not None:
                w, slopes = _follow(lambda _: cavity, w, hold, float(w[-2]),
                                    float(np.sqrt(1.0 + self.k)), held=True)
        else:
            before, w, slopes = self.last
            w, slopes = _follow(lambda x: self._cavity(x, self.alpha), w, hold, before, start,
                                slopes=slopes)
        self.last = start, w, slopes
        return self._flow(cavity, start, w)

    def _first(self, start: float) -> Real:
        """The state with the given length, or the first length, at the incidence of the problem."""
        length = FIRST_LENGTH if self.length is None else self.length
        begin = max(self.alpha, FIRST_INCIDENCE)
        coarse, fine = (self._cavity(start, begin, n) for n in (N_FIRST, N_BEHIND))
        for steps in FIRST_STEPS:
            try:
                w, _ = coarse.newton(coarse.guess(length, steps), -1)
                w, _ = fine.newton(fine.finer(w), -1)
                break
            except NoSolution:
                continue
        else:
            raise NoSolution(f"no first cavity from x = {start:g}")
        return w if begin == self.alpha else _follow(
            lambda a: self._cavity(start, a), w, -1, begin, self.alpha)[0]

    def _flow(self, cavity: _Cavity, start: float, w: Real) -> Flow:
        k, length = float(w[-2] ** 2 - 1.0), float(w[-1])
        _, f = cavity.solve(w)
        p, wetted = f["p"], f["wet"]
        # The potential at the two ends of the wet part is known too.
        way = np.concatenate([[p.ends[wetted[0]]], p.way[wetted], [p.ends[wetted[-1] + 1]]])
        total = np.concatenate([[f["ends"]["low"]], f["total"][wetted], [f["ends"]["up"]]])
        cp = 1.0 - np.gradient(total, way)[1:-1] ** 2
        cl, cd, cm = _loads(cp + k, p, wetted, self.height)
        x = _chord(p.middle[wetted], self.alpha, self.height)
        upper = np.arange(len(wetted)) >= N_WET
        return Flow(
            k, cl, cd, _friction(self.re) * float(p.size[wetted].sum()), cm, x, cp, start,
            length, float((cp + k).min()),
            float((cp + k)[upper].min()) if upper.any() else 0.0,
            self._clearance(f["z"][f["up"][0] + 1: f["up"][-1] + 2]),
            np.stack([f["z"].real, f["z"].imag], axis=1))

    def _clearance(self, cavity: Plane) -> float:
        """The smallest height of the points of the cavity above the upper side."""
        middle = 0.0 if self.height is None else 0.5j * self.height
        own = (cavity - middle) * np.exp(1j * np.radians(self.alpha)) + 0.25
        after = self.way >= self.nose
        over = own.real < self.section[-1].real
        upper = np.interp(own.real[over], self.section.real[after], self.section.imag[after])
        return float((own.imag[over] - upper).min()) if over.any() else np.inf

    def _bend(self, start: float) -> float:
        """The part of the pressure just before the start that goes with the root of the distance:
        `Cp + K` is fitted with the powers 1/2 and 3/2. Above 0 the start is too far forward (the
        cavity bends into the section); below 0 it is too far back (pressure below vapour
        pressure). At 0 it is smooth."""
        flow = self.at(start)
        assert flow.k is not None
        distance = np.abs(start - flow.x[-5:])
        powers = distance[:, None] ** np.array([0.5, 1.5])
        return float(np.linalg.lstsq(powers, flow.cp[-5:] + flow.k)[0][0])

    def smooth(self) -> Flow:
        """The smooth start nearest to `STARTS[0]`: aft of a point with a cavity that bends into
        the section, forward of a point with a pressure below vapour pressure."""
        near, bend = STARTS[0], self._bend(STARTS[0])
        way = [x for x in STARTS if (x - near) * bend > 0.0]
        for x in sorted(way, reverse=bend < 0.0):
            try:
                other = self._bend(x)
            except NoSolution:
                break
            if other * bend <= 0.0:
                low, high = sorted((near, x))
                return self.at(float(brentq(self._bend, low, high, xtol=1e-4)))  # pyright: ignore[reportArgumentType]
            near, bend = x, other
        raise NoSolution(f"no smooth start on the upper side, last look at x = {near:g}")


def as_record(flow: Flow) -> dict[str, float | None]:
    """The numbers of a flow for a table."""
    skip = {"x", "cp", "shape"}
    return {f.name: getattr(flow, f.name) for f in dataclasses.fields(flow) if f.name not in skip}
