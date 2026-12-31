"""Closed bodies of source panels: the pods (pods design, section 4).

A pod is a body of revolution. Its surface is a net of flat panels with one source strength each.
No water goes through the surface at each panel centre (`tugnoli2021` eq. 9; that source has
sources and doublets, here the sources are sufficient, because a pod has no circulation of its
own). `Body` is in pod axes: the nose is the origin, x is forward, so the body is at x <= 0.

The flow of a panel is the closed formula of a flat source panel (`katz1991` section 10.4.1): a
logarithm for each edge and the solid angle of the panel. The code of DUST uses the same formula.

- The radius of the net is a little larger than that of the stations, so that each cross section
  has the area of the circle (a net inside the circle has less volume).
- An end with a radius goes to the axis over the last interval of the net (a blunt cone).
"""

from __future__ import annotations

from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from functools import lru_cache
from itertools import pairwise

import numpy as np
from numpy.typing import NDArray

from hydrosandbox._blas import blas_on_one_thread
from hydrosandbox.solver.surface import Pose

_Array = NDArray[np.float64]

PANELS_LONG = 48
"""Panels from the nose to the tail (a choice: the spheroids of the test are within 2 %)."""

THREADS, GROUP = 6, 50_000
"""The threads of a large sum over panels, and the smallest count of pairs of a point and a panel
for one thread (a choice of speed only)."""

PANELS_ROUND = 24
"""Panels around the axis (a choice, as `PANELS_LONG`). A multiple of 4 keeps the symmetry."""


def _in_groups(kernel: Callable[[_Array, _Array, _Array], None], points: _Array, corners: _Array,
               out: _Array) -> _Array:
    """`out` with the values of `kernel(points, corners, out)` (`hydrosandbox.kernels`), with the
    points in groups on `THREADS` threads. The value of a point does not depend on the other
    points."""
    points = np.ascontiguousarray(points, dtype=np.float64)
    corners = np.ascontiguousarray(corners, dtype=np.float64)
    groups = min(THREADS, len(points) * len(corners) // GROUP)
    if groups <= 1:
        kernel(points, corners, out)
        return out
    ends = np.linspace(0, len(points), groups + 1).astype(int)
    parts = [slice(a, b) for a, b in pairwise(ends)]
    with ThreadPoolExecutor(groups) as pool:
        list(pool.map(lambda at: kernel(points[at], corners, out[at]), parts))
    return out


def panel_flow(points: _Array, corners: _Array) -> _Array:
    """The velocity (P, N, 3) at `points` (P, 3) of flat panels `corners` (N, 4, 3), each with a
    source strength of 1 (volume of water for each second and square metre). On the panel itself
    the value is the mean of its two sides."""
    from hydrosandbox.kernels import panel_flow as compiled
    return _in_groups(compiled, points, corners, np.empty((len(points), len(corners), 3)))


def _potential(points: _Array, corners: _Array) -> _Array:
    """The velocity potential (P, N) of the same panels."""
    from hydrosandbox.kernels import panel_potential
    return _in_groups(panel_potential, points, corners,
                      np.empty((len(points), len(corners))))


@dataclass(frozen=True, eq=False)
class Body:
    """The net of one body, pod axes. `corners` (N, 4, 3), `centres` (N, 3), outward `normals`
    (N, 3), `areas_m2` (N,), `volume_m3`, `centre_m` (3,) the centre of the volume and
    `length_m`. The arrays are read-only."""

    corners: _Array
    centres: _Array
    normals: _Array
    areas_m2: _Array
    volume_m3: float
    centre_m: _Array
    length_m: float
    _inverse: _Array

    def strength(self, onset: _Array) -> _Array:
        """The source strengths (N,) or (N, C) that stop the `onset` (N, 3) or (N, 3, C) at the
        panel centres."""
        through = np.einsum("nk,nk...->n...", self.normals, onset)
        return -np.asarray(np.tensordot(self._inverse, through, axes=1), dtype=np.float64)


@lru_cache(maxsize=16)
@blas_on_one_thread
def body_of(stations: tuple[tuple[float, float], ...]) -> Body:
    """The `Body` of the stations of a pod: `(x from the nose, radius)`, as `Pod.stations`. Kept:
    the two pods of a boat with the same stations are solved one time. With one BLAS thread, so
    that the kept bits do not depend on the thread count of the first caller."""
    x, radius = np.array(stations, dtype=np.float64).T
    length = float(x[-1] - x[0])
    at = x[0] + length * (1.0 - np.cos(np.linspace(0.0, np.pi, PANELS_LONG + 1))) / 2.0
    step = 2.0 * np.pi / PANELS_ROUND
    out = np.interp(at, x, radius) * np.sqrt(step / np.sin(step))
    out[0] = out[-1] = 0.0
    turn = np.arange(PANELS_ROUND + 1) * step
    net = np.stack([np.broadcast_to(-at[:, None], (len(at), len(turn))),
                    out[:, None] * np.cos(turn), out[:, None] * np.sin(turn)], axis=-1)
    corners = np.stack([net[:-1, :-1], net[:-1, 1:], net[1:, 1:], net[1:, :-1]],
                       axis=2).reshape(-1, 4, 3)
    normals = np.cross(corners[:, 2] - corners[:, 0], corners[:, 3] - corners[:, 1])
    twice = np.linalg.norm(normals, axis=1)
    normals /= twice[:, None]
    # The centroid of a trapezoid (a triangle at the two ends).
    first = np.linalg.norm(corners[:, 1] - corners[:, 0], axis=1)
    second = np.linalg.norm(corners[:, 2] - corners[:, 3], axis=1)
    part = ((first + 2.0 * second) / (3.0 * (first + second)))[:, None]
    centres = ((1.0 - part) * (corners[:, 0] + corners[:, 1])
               + part * (corners[:, 2] + corners[:, 3])) / 2.0
    if float(np.sum(normals[:, 1:] * centres[:, 1:])) < 0.0:
        corners, normals = corners[:, ::-1], -normals
    areas = twice / 2.0
    # Exact for the frusta: each cross section is a regular polygon with the area of the circle.
    r2 = (np.interp(at, x, radius)) ** 2
    r2[0] = r2[-1] = 0.0
    r = np.sqrt(r2)
    slices = np.pi * np.diff(at) * (r2[1:] + r[1:] * r[:-1] + r2[:-1]) / 3.0
    volume = float(slices.sum())
    middle = np.pi * np.diff(at) ** 2 * (r2[:-1] + 2.0 * r[:-1] * r[1:] + 3.0 * r2[1:]) / 12.0
    centre = np.array([-float((at[:-1] * slices + middle).sum()) / volume, 0.0, 0.0])
    through = np.einsum("pnk,pk->pn", panel_flow(centres, corners), normals)
    # The self term: a source on a closed surface sends all its water out through that surface
    # (Gauss), so the area sum of each column is the area of its panel. A flat panel alone gives
    # 0.5 and misses the curvature: 4 % too much added mass with 24 panels around.
    np.fill_diagonal(through, 0.0)
    np.fill_diagonal(through, 1.0 - (areas @ through) / areas)
    inverse = np.linalg.inv(through)
    for array in (corners, centres, normals, areas, centre, inverse):
        array.setflags(write=False)
    return Body(corners, centres, normals, areas, volume, centre, length, inverse)


def added_mass(body: Body) -> _Array:
    """The added mass (6, 6) of `body` about the centre of its volume, pod axes, divided by the
    water density (`newman2018` section 4.13: `m_ij = rho * integral(phi_i n_j)` with the
    normal of that source out of the water): m^3, m^4 and m^5. Symmetric."""
    arm = body.centres - body.centre_m
    motion = np.concatenate([body.normals, np.cross(arm, body.normals)], axis=1)  # (N, 6)
    strength = body._inverse @ motion
    potential = _potential(body.centres, body.corners) @ strength
    matrix = -(potential * body.areas_m2[:, None]).T @ motion
    matrix = 0.5 * (matrix + matrix.T)
    matrix.setflags(write=False)
    return matrix


@dataclass(frozen=True, eq=False)
class Slices:
    """The slices of the axis of a pod: `middle_m` (N, 3) in body axes at zero joint angles,
    `radius_m` (N,), `length_m` of each and `share` (N,), the part of the volume in each."""

    middle_m: _Array
    radius_m: _Array
    length_m: float
    share: _Array

    def wet(self, rotation: _Array, position: _Array, pose: Pose | None) -> _Array:
        """The wet part (N,) of the section of each slice, 1 with no plane: the part of a circle
        below the plane. `rotation`, `position`: the pose of the frame of the pod."""
        if pose is None:
            return np.ones(len(self.middle_m))
        depth = pose.z0_m + (self.middle_m @ rotation.T + position) @ pose.down
        s = np.clip(depth / self.radius_m, -1.0, 1.0)
        return 0.5 + (np.arcsin(s) + s * np.sqrt(1.0 - s * s)) / np.pi
