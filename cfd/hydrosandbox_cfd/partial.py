"""Steady potential flow round a section with a cavity that closes on its upper side, for a given
length (`kinnas1993` section 2; design of 2026-12-28, section 5).

The cavity has the speed `U sqrt(1 + K)` (eq. 7). In the last part of its length the speed falls
(eq. 10 and 11), and its height is 0 at the end (eq. 12). The first pass has the cavity panels on
the foil. Each next pass moves them by the height that the flow through them gives (eq. 16).
"""

from dataclasses import dataclass
from itertools import pairwise
from typing import Any

import numpy as np
from numpy.typing import NDArray

from hydrosandbox_cfd import panels
from hydrosandbox_cfd.panels import Plane, Real

END, FALL = 0.1, 0.5
"""`lambda` and `A` of eq. 11, with `nu` 1: the part of the cavity length in which the speed falls,
and by how much. "Arbitrary constants" of `kinnas1993`; the values of its figures."""
N = 100
"""Panels on the lower side. A part of the upper side with the length `a` has `N sqrt(a)`: then the
panels on the two sides of each joint have the same size. At the trailing edge this is necessary:
the Kutta condition compares the middles of the two last panels."""
FEWEST = 8
PASSES = 30
LARGEST = 1.0
"""A pass that moves a panel end by more than one chord does not go to a solution."""
LOWEST = 1e-4
"""The surface may be this far in the foil, in chords, in front of the closing part."""
CLOSED = 1e-7
"""The passes stop when no panel end moves more than this."""
ORDER = 4
"""The wet panels before the start that give the potential there (`kinnas1993` 2.2)."""


class NoCavity(RuntimeError):
    """The passes find no cavity of this length."""


@dataclass(frozen=True)
class PartialFlow:
    k: float
    cl: float
    cd: float
    """The drag of the cavity (see `_forces`)."""
    cm: float
    """About the quarter chord, nose up."""
    start: float
    length: float
    """x of the two ends of the cavity."""
    line: Plane
    """The panel ends of the foil and its cavity, in the frame of the flow."""
    foil: Plane
    """The same panel ends on the foil."""
    vapour: NDArray[np.bool_]
    """The panels of the cavity."""
    vapour_ends: tuple[int, int]
    """The indices of the two ends of the cavity in `line`."""
    falls: Real
    """`f` of eq. 11 on each panel."""
    speed: Real
    """Along each panel, positive from the lower to the upper trailing edge."""


def partial_cavity(points: NDArray[np.floating[Any]], alpha_deg: float, *, length: float,
                   start: float = 0.0, height: float | None = None, end: float = END,
                   passes: int = PASSES) -> PartialFlow:
    """`length` and `start` are x of the end and of the start of the cavity, in chords. `points`
    start at the upper trailing edge, which must be closed."""
    if not 0.0 <= start < length < 1.0:
        raise ValueError("the cavity must start on the foil and end on the foil behind its start")
    foil, first, last = _foil(np.asarray(points, dtype=np.float64), start, length)
    foil = panels.turned(foil, alpha_deg, height)
    under = np.concatenate([[0.0], np.cumsum(np.abs(np.diff(foil[first: last + 1])))])
    part = 0.5 * (under[1:] + under[:-1]) / under[-1]
    falls = np.zeros(len(foil) - 1)
    falls[first:last] = FALL * np.clip((part - 1.0 + end) / end, 0.0, None)
    line = foil.copy()
    p, total, through, speed = _solve(line, first, last, falls, height)
    for _ in range(passes - 1):
        moved = np.concatenate([[0.0], np.cumsum(
            through * p.size[first:last] / (speed * (1.0 - falls[first:last])))])
        if not float(np.abs(moved).max()) < LARGEST:
            raise NoCavity("the passes grow: no steady cavity of this length")
        if float(np.abs(moved).max()) < CLOSED:
            break
        line[first: last + 1] += moved * _node_normals(line)[first: last + 1]
        p, total, through, speed = _solve(line, first, last, falls, height)
    lift = ((line - foil) * _node_normals(foil).conj()).real[first:last][falls[first:last] == 0.0]
    if len(lift) and float(lift.min()) < -LOWEST:
        raise NoCavity("the surface of the cavity would be in the foil")
    along = np.gradient(total, p.way, edge_order=2)
    along[first:last] = speed * (1.0 - falls[first:last])
    vapour = np.zeros(len(foil) - 1, dtype=bool)
    vapour[first:last] = True
    k = speed**2 - 1.0
    cl, cd, cm = _forces(1.0 - along**2, k, p, foil, vapour, height)
    return PartialFlow(k, cl, cd, cm, start, length, line, foil, vapour, (first, last), falls,
                       along)


def _foil(points: Real, start: float, length: float) -> tuple[Plane, int, int]:
    """The panel ends on the foil, close together at the two edges and at the two ends of the
    cavity; and the indices of these two ends."""
    section = (points[:, 0] + 1j * points[:, 1])[::-1]
    way = np.concatenate([[0.0], np.cumsum(np.abs(np.diff(section)))])
    nose = int(np.argmin(section.real))
    lower, upper = panels.curve(way[: nose + 1], section[: nose + 1]), panels.curve(
        way[nose:], section[nose:])
    places = [float(np.interp(x, section[nose:].real, way[nose:])) for x in (start, length)]
    ends = [way[nose], *places, way[-1]]
    parts, joints = [lower(way[nose] * panels.both_ends(N))], [N]
    for a, b in pairwise(ends):
        n = max(FEWEST, round(N * np.sqrt((b - a) / way[nose]))) if b > a else 0
        parts.append(upper(a + (b - a) * panels.both_ends(n))[1:] if n else np.empty(0, complex))
        joints.append(joints[-1] + n)
    return np.concatenate(parts), joints[1], joints[2]


def _solve(line: Plane, first: int, last: int, falls: Real,
           height: float | None) -> tuple[panels.Panels, Real, Real, float]:
    """The panels, the potential, the flow through the cavity panels and the speed on the cavity.
    Unknown are the potential on the wet panels, `dphi/dn` on the others, and that speed."""
    p = panels.closed_line(line, height)
    n, cave = len(p.size), np.arange(first, last)
    wet = np.setdiff1d(np.arange(n), cave)
    x, normal = p.middle.real, p.normal.real
    near = np.arange(first - ORDER, first)
    weights = panels.to_zero(p.way[near] - p.ends[first])
    slow = 1.0 - falls[cave]
    size = p.size[cave]
    along = np.cumsum(slow * size) - 0.5 * slow * size
    # phi = a @ v + a0 and dphi/dn = b @ v + b0
    a, b, a0, b0 = np.zeros((n, n + 1)), np.zeros((n, n + 1)), np.zeros(n), np.zeros(n)
    a[wet, wet] = 1.0
    b0[wet] = -normal[wet]
    b[cave, cave] = 1.0
    a[np.ix_(cave, near)] = weights
    a[cave, -1] = along - weights @ (p.way[near] - p.ends[first])
    a0[cave] = weights @ x[near] - x[cave]
    system = np.empty((n + 1, n + 1))
    system[:-1] = p.dipole @ a - p.source @ b
    system[-1] = 0.0
    system[-1, cave] = size / slow
    right = np.append(p.source @ b0 - p.dipole @ a0, -(normal[cave] * size / slow).sum())
    v = np.linalg.solve(system, right)
    return p, a @ v + a0 + x, v[cave] + normal[cave], float(v[-1])


def _node_normals(line: Plane) -> Plane:
    """The unit normal at each panel end: the mean of the two panels."""
    step = np.diff(line)
    unit = 1j * step / np.abs(step)
    both = np.concatenate([unit[:1], unit[1:] + unit[:-1], unit[-1:]])
    return both / np.abs(both)


def _forces(cp: Real, k: float, p: panels.Panels, foil: Plane, vapour: NDArray[np.bool_],
            height: float | None) -> tuple[float, float, float]:
    """The pressure on the foil and its cavity as one body gives the lift and the moment
    (`brewer1995` eq. 3.40). In potential flow such a body has no drag. But the foil below the end
    of the cavity has the pressure of the cavity, not the higher one on the outer side: that is the
    drag of the cavity (3.3)."""
    everywhere = np.arange(len(cp))
    cl, _, cm = panels.loads(cp, p, everywhere, height)
    cave = np.flatnonzero(vapour)
    _, cd, _ = panels.loads(-(cp[cave] + k), p, cave, height)
    return cl, cd, cm


def solid(line: Plane, height: float | None = None) -> Real:
    """The speed along the panels of a solid body with the shape `line`."""
    p = panels.closed_line(line, height)
    phi = np.linalg.solve(p.dipole, -p.source @ p.normal.real)
    return np.gradient(phi + p.middle.real, p.way, edge_order=2)
