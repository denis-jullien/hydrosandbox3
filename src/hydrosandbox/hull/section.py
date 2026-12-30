"""The added mass of a two-dimensional hull section at infinite frequency.

SOURCE `garme2005` section 2 (after eq. 4): the wet part of the section is mirrored at the water
surface to a double body, potential sources are on its surface, and the source strengths make the
flow tangent to the body in a motion of unit velocity. `faltinsen2005` section 10.3, figure 10.6:
at infinite frequency the potential is zero on the water surface, so the flow of the double body
is anti-symmetric. Thus the image of each source has the opposite strength.

The numbers (no physics): straight panels of constant source strength, one collocation point at
the middle of each panel, the potential and the velocity of a panel in closed form. Each run of
the section between two corners has its panels closer together at its two ends, because the
source strength is singular at a corner and at the water surface. The error goes down with the
first power of the panel size, so `added_mass_m2` solves with `PANELS_PER_RUN` and with two times
that count and extrapolates to size zero (check C2, `tests/hull`: within 0.2 % of the closed
forms).

Axes: y to starboard, z down, the water surface is z = 0, and the wet section has z >= 0. The
modes are sway (along y), heave (along z) and roll (about the x axis through y = z = 0; positive
turns y to z). All values are for one metre of length.
"""

from collections.abc import Sequence

import numpy as np
from numpy.typing import ArrayLike, NDArray

__all__ = ["PANELS_PER_RUN", "added_mass_m2", "influence", "panels"]

PANELS_PER_RUN = 24
CORNER_DEG = 15.0  # two edges that turn more than this make a corner (numbers only)


def panels(line: NDArray[np.float64], per_run: int) -> NDArray[np.float64]:
    """The panel points of `line` (P, 2): `per_run` cosine-spaced panels in arc length on each
    smooth run between two corners (`CORNER_DEG`). All points are on `line`."""
    edge = np.diff(line, axis=0)
    size = np.hypot(edge[:, 0], edge[:, 1])
    line, edge, size = line[np.r_[True, size > 0.0]], edge[size > 0.0], size[size > 0.0]
    turn = np.arctan2(edge[:-1, 0] * edge[1:, 1] - edge[:-1, 1] * edge[1:, 0],
                      np.einsum("ij,ij->i", edge[:-1], edge[1:]))
    at = np.r_[0.0, np.cumsum(size)]
    ends = at[np.r_[0, 1 + np.flatnonzero(np.abs(turn) > np.radians(CORNER_DEG)), len(size)]]
    share = 0.5 * (1.0 - np.cos(np.pi * np.arange(per_run) / per_run))
    arc = np.r_[(ends[:-1, None] + share * np.diff(ends)[:, None]).ravel(), ends[-1]]
    return np.column_stack([np.interp(arc, at, line[:, 0]), np.interp(arc, at, line[:, 1])])


def influence(points: NDArray[np.float64], a: NDArray[np.float64], b: NDArray[np.float64]
              ) -> tuple[NDArray[np.float64], NDArray[np.float64]]:
    """The potential (P, N) and the velocity (P, N, 2) at `points` of straight source panels
    a -> b of unit strength: the integral of ln(r) / (2 pi) along each panel."""
    d = b - a
    length = np.hypot(d[:, 0], d[:, 1])
    t = d / length[:, None]
    n = np.stack([-t[:, 1], t[:, 0]], axis=1)  # into the water
    rel = points[:, None] - a[None]
    x = np.einsum("pnk,nk->pn", rel, t)
    h = np.einsum("pnk,nk->pn", rel, n)
    h = np.where(np.abs(h) < 1e-12 * length, 0.0, h)
    x2 = x - length
    log1, log2 = 0.5 * np.log(x * x + h * h), 0.5 * np.log(x2 * x2 + h * h)
    # The angle that the panel subtends; on the panel itself h = 0 is the side of +n.
    angle = np.where(h == 0.0, np.where((x > 0.0) & (x2 < 0.0), np.pi, 0.0),
                     np.arctan2(h * length, x * x2 + h * h))
    potential = (x * log1 - x2 * log2 - length + h * angle) / (2.0 * np.pi)
    along, across = (log1 - log2) / (2.0 * np.pi), angle / (2.0 * np.pi)
    return potential, along[..., None] * t[None] + across[..., None] * n[None]


def added_mass_m2(lines: Sequence[ArrayLike], *, per_run: int = PANELS_PER_RUN
                  ) -> NDArray[np.float64]:
    """The added mass of the wet section for each metre, divided by the water density: (3, 3) for
    sway, heave and roll (m^2, m^3 and m^4).

    `lines`: the wet contour as one or more lines of (y, z) points in metres, z >= 0 (the module
    docstring has the axes). The water is on the side of `(-dz, dy)` of each edge: a section that
    is a hull goes from port to starboard below the water. The part of the contour on the water
    surface is not given."""
    points = [np.asarray(line, dtype=np.float64) for line in lines]
    return 2.0 * _solved(points, 2 * per_run) - _solved(points, per_run)


def _solved(lines: Sequence[NDArray[np.float64]], per_run: int) -> NDArray[np.float64]:
    """`added_mass_m2` with one panel count."""
    pieces = [panels(line, per_run) for line in lines]
    a = np.concatenate([p[:-1] for p in pieces])
    b = np.concatenate([p[1:] for p in pieces])
    d = b - a
    length = np.hypot(d[:, 0], d[:, 1])
    normal = np.stack([-d[:, 1], d[:, 0]], axis=1) / length[:, None]
    middle = 0.5 * (a + b)
    mirror = np.array([1.0, -1.0])
    potential, velocity = influence(middle, a, b)
    image_potential, image_velocity = influence(middle, a * mirror, b * mirror)
    modes = np.column_stack([normal, middle[:, 0] * normal[:, 1] - middle[:, 1] * normal[:, 0]])
    flow = velocity - image_velocity
    matrix = np.einsum("pnk,pk->pn", flow, normal)
    strength = np.linalg.solve(matrix, modes)
    mass = -np.einsum("pi,pj,p->ij", (potential - image_potential) @ strength, modes, length)
    return 0.5 * (mass + mass.T)
