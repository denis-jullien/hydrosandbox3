"""Velocity kernels, the influence matrix and the steady solve with a straight wake.

All functions work on flat arrays (one leading axis over points, segments or rings) and use
fp64. The velocities are for a unit circulation; the sign of `gamma` is the sign of
`hs.CONVENTIONS.gamma_sign`: the four segments of a ring run in the corner order of
`Layout.corners` (`katz1991` §12.3, Eq. 12.16).
"""

from __future__ import annotations

import numpy as np
from numpy.typing import ArrayLike, NDArray

from hydrosandbox.errors import InvalidGeometry
from hydrosandbox.solver.layout import Geometry

CUTOFF = 1e-12
"""A segment gives no velocity at a point whose distance to its line, over the segment length,
is below this value. Numerical guard (the velocity of a straight filament on its own line is
zero by symmetry); the cut-off idea is the VORING routine of katz1991 §10.4.5."""


def segment_velocity(points: ArrayLike, start: ArrayLike, end: ArrayLike) -> NDArray[np.float64]:
    """Velocity at `points` (P, 3) of straight segments start -> end (Q, 3) with unit
    circulation: (P, Q, 3). Biot-Savart, katz1991 Eq. 10.115."""
    p = np.asarray(points, dtype=np.float64)[:, None, :]
    a = np.asarray(start, dtype=np.float64)[None, :, :]
    b = np.asarray(end, dtype=np.float64)[None, :, :]
    r1 = p - a
    r2 = p - b
    r0 = b - a
    normal = np.cross(r1, r2)
    normal_2 = np.sum(normal * normal, axis=-1)
    length_2 = np.sum(r0 * r0, axis=-1)
    # |r1 x r2| / |r0| is the distance to the line; over |r0| it is |r1 x r2| / |r0|^2. A point
    # at an end or a segment of zero length gives r1 x r2 = 0: it is in the cut-off too.
    near = normal_2 <= (CUTOFF * length_2) ** 2
    n1 = np.where(near, 1.0, np.linalg.norm(r1, axis=-1))
    n2 = np.where(near, 1.0, np.linalg.norm(r2, axis=-1))
    along = np.sum(r0 * (r1 / n1[..., None] - r2 / n2[..., None]), axis=-1)
    factor = np.where(near, 0.0, along / (4.0 * np.pi * np.where(near, 1.0, normal_2)))
    return factor[..., None] * normal


def ring_velocity(points: ArrayLike, corners: ArrayLike) -> NDArray[np.float64]:
    """Velocity at `points` (P, 3) of rings (Q, 4, 3) with unit circulation: (P, Q, 3)."""
    ring = np.asarray(corners, dtype=np.float64)
    start = ring.reshape(-1, 3)
    end = np.roll(ring, -1, axis=1).reshape(-1, 3)
    v = segment_velocity(points, start, end)
    return v.reshape(v.shape[0], ring.shape[0], 4, 3).sum(axis=2)


def assemble(collocation: ArrayLike, normals: ArrayLike, corners: ArrayLike) -> NDArray[np.float64]:
    """a[k, l] = velocity at collocation k of ring l with unit gamma, dot normals[k]
    (katz1991 Eq. 13.143a). Shape (R, R)."""
    v = ring_velocity(collocation, corners)
    return np.einsum("klx,kx->kl", v, np.asarray(normals, dtype=np.float64))


def straight_wake(
    geometry: Geometry, te_ring: ArrayLike, direction: ArrayLike, length_m: float
) -> NDArray[np.float64]:
    """One wake ring behind each trailing-edge ring, from its aft corners along `direction`
    over `length_m`: (S, 4, 3), in the corner order of the bound rings. The function makes
    `direction` a unit vector. A direction that is not a finite vector of shape (3,), or that is
    zero, is refused (`InvalidGeometry`)."""
    unit = np.asarray(direction, dtype=np.float64)
    size = float(np.linalg.norm(unit)) if unit.shape == (3,) else 0.0
    if not (np.isfinite(size) and size > 0.0):
        raise InvalidGeometry(
            f"straight wake: direction={unit.tolist()} is not a finite nonzero vector of "
            "shape (3,)",
            data={"field": "direction", "value": unit.tolist()},
        )
    rings = geometry.corners[np.asarray(te_ring, dtype=np.int64)]
    # Aft corners of a bound ring: 3 at span index i, 2 at i + 1. They are the leading corners
    # 0 and 1 of the wake ring, so the two shared segments run in opposite directions.
    lead = rings[:, [3, 2]]
    step = unit / size * float(length_m)
    return np.concatenate((lead, lead[:, ::-1] + step), axis=1)


def solve_steady(
    geometry: Geometry, te_ring: ArrayLike, onset: ArrayLike, wake_corners: ArrayLike
) -> NDArray[np.float64]:
    """gamma (R,) of the steady problem: each wake ring has the circulation of its
    trailing-edge ring (katz1991 §12.3, the steady trailing-edge condition, Eq. 12.19).
    `onset` (R, 3) is the fluid velocity relative to each collocation point without the
    induced part. Uses `geometry.normals` in the matrix and `geometry.normals_kinematic`
    on the right-hand side."""
    matrix = assemble(geometry.collocation, geometry.normals, geometry.corners)
    wake = np.einsum(
        "ksx,kx->ks", ring_velocity(geometry.collocation, wake_corners), geometry.normals
    )
    # Add each wake column to the column of its trailing-edge ring. `np.add.at` adds each one
    # also for a repeated index (`+=` with a fancy index adds a repeated index only once).
    np.add.at(matrix.T, np.asarray(te_ring, dtype=np.int64), wake.T)
    right = -np.sum(np.asarray(onset, dtype=np.float64) * geometry.normals_kinematic, axis=1)
    return np.linalg.solve(matrix, right)
