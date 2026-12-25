"""The station tables of a hull: what the water sees of each station against heel and immersion.

A **station** is one cross-section of the hull at a constant x. The hull is cut in `stations`
slices of equal length, and the station is the middle of its slice. The slices start at the aft
end of the mesh, or at a given place in front of it: the part of the mesh behind that place is
then not in the tables. The mesh is in body axes (x forward, y to starboard, z down, metres) and
is closed, with its triangles outward.

**Heel** is the angle (rad) of the down direction in the plane of the station: positive heel puts
the starboard side down (a rotation about x that turns y to z). **Immersion** is the depth (m) of
the lowest point of the station below the water surface; it is 0 at the first contact. The water
surface is a straight line in the plane of the station.

The values are in the **level axes** of the station: y horizontal to starboard and z down, with
the origin at the x axis of the mesh, turned by the heel. So the depth of the origin is
`immersion - lowest_m`. Each value is for one metre of length. The added mass is divided by the
water density (`hydrosandbox.hull.section`); it is taken at the undisturbed water surface, with
no pile-up factor.

The immersion grid is closer near the first contact: `immersion_m[k] = depth (k / K)^2`. The last
immersion is that of the deepest station fully below the water. No physics here.
"""

import os
from collections.abc import Generator
from concurrent.futures import ProcessPoolExecutor
from contextlib import contextmanager
from dataclasses import dataclass
from itertools import pairwise
from multiprocessing import get_context

import numpy as np
from numpy.typing import ArrayLike, NDArray

from hydrosandbox.hull.section import added_mass_m2

__all__ = ["StationTables", "cut", "station_tables", "wet_lines"]

Array = NDArray[np.float64]
PANELS = 12  # for each smooth run: 8, 16 and 24 agree within 0.3 % at 0.5 to 1.5 m of the MiniPOC


@dataclass(frozen=True, eq=False)
class StationTables:
    """The tables (module docstring). S stations, H heel angles, K immersions; each array is
    read-only.

    - `x_m`, `length_m`: the place of each station and the length of its slice.
    - `heel_rad` (H), `immersion_m` (K): the grids.
    - `lowest_m` (S, H): the level z of the lowest point of the station.
    - `area_m2`, `centroid_m` (.., 2), `beam_m`, `girth_m`, `side_m` (S, H, K): the wet area and
      its centroid (y, z), the width between the outer water lines, the length of the wet contour
      and the vertical extent of the wet section.
    - `added_m` (S, H, K, 3, 3): the added mass for sway, heave and roll about the origin."""

    x_m: Array
    length_m: float
    heel_rad: Array
    immersion_m: Array
    lowest_m: Array
    area_m2: Array
    centroid_m: Array
    beam_m: Array
    girth_m: Array
    side_m: Array
    added_m: Array


def cut(triangles_m: ArrayLike, x_m: float) -> list[Array]:
    """The closed contours (P, 2) of (y, z) of the mesh (T, 3, 3) in the plane x = `x_m`. The last
    point of a contour is its first. The outside of the solid is on the side of `(-dz, dy)`."""
    tri = np.asarray(triangles_m, dtype=np.float64)
    above = tri[:, :, 0] > x_m  # a vertex in the plane counts as below, so each cut is clean
    crossed = tri[(above.any(axis=1)) & (~above.all(axis=1))]
    follow: dict[tuple[float, ...], tuple[tuple[float, ...], Array, Array]] = {}
    for t in crossed:
        ends, keys = [], []
        for i, j in ((0, 1), (1, 2), (2, 0)):
            p, q = (t[i], t[j]) if tuple(t[i]) < tuple(t[j]) else (t[j], t[i])
            if (p[0] > x_m) != (q[0] > x_m):
                share = (x_m - p[0]) / (q[0] - p[0])
                ends.append((p + share * (q - p))[1:])
                keys.append((*p, *q))
        outward = np.cross(t[1] - t[0], t[2] - t[0])[1:]
        d = ends[1] - ends[0]
        if -d[1] * outward[0] + d[0] * outward[1] < 0.0:
            ends.reverse()
            keys.reverse()
        if keys[0] in follow:
            raise ValueError(f"the mesh is not closed or its triangles are not outward at x={x_m}")
        follow[keys[0]] = (keys[1], ends[0], ends[1])
    loops = []
    while follow:
        start, (key, first, last) = follow.popitem()
        points = [first, last]
        while key != start:
            if key not in follow:
                raise ValueError(f"the mesh is not closed at x={x_m}")
            key, _, last = follow.pop(key)
            points.append(last)
        loops.append(np.array(points))
    return loops


def wet_lines(loops: list[Array], surface_m: float) -> list[Array]:
    """The parts of the closed contours below the level z = `surface_m`, each a line (P, 2) with z
    from the water surface. A contour that is all wet stays closed."""
    lines: list[Array] = []
    for loop in loops:
        p = loop - (0.0, surface_m)
        wet = p[:-1, 1] > 0.0
        if wet.all():
            lines.append(p)
            continue
        if not wet.any():
            continue
        dry = int(np.flatnonzero(~wet)[0])
        p = np.concatenate([p[dry:-1], p[:dry + 1]])
        line: list[Array] = []
        for a, b in pairwise(p):
            if (a[1] > 0.0) != (b[1] > 0.0):
                cross = np.array([a[0] - a[1] * (b[0] - a[0]) / (b[1] - a[1]), 0.0])
                if b[1] > 0.0:
                    line = [cross, b]
                else:
                    lines.append(np.array([*line, cross]))
            elif a[1] > 0.0:
                line.append(b)
    return lines


def _sums(lines: list[Array]) -> tuple[float, Array, float, float, float]:
    """Area, centroid, water line beam, wet girth and side depth of the wet lines. The area is the
    contour integral of z dy: the water line has z = 0 and adds nothing."""
    area, girth = 0.0, 0.0
    moment = np.zeros(2)
    for line in lines:
        (y0, z0), (y1, z1) = line[:-1].T, line[1:].T
        dy = y1 - y0
        area += float(np.sum(0.5 * (z0 + z1) * dy))
        moment += (np.sum(dy * (y0 * (2 * z0 + z1) + y1 * (z0 + 2 * z1)) / 6.0),
                   np.sum(dy * (z0 * z0 + z0 * z1 + z1 * z1) / 6.0))
        girth += float(np.sum(np.hypot(dy, z1 - z0)))
    ends = [y for line in lines for (y, z) in (line[0], line[-1]) if z == 0.0]
    points = np.concatenate(lines)
    return (area, moment / area, max(ends) - min(ends) if ends else 0.0, girth,
            float(np.ptp(points[:, 1])))


@contextmanager
def one_blas_thread() -> Generator[None]:
    """The processes that start in this block have one BLAS thread each: a new process reads these
    variables when it loads NumPy. With the default (a thread for each processor) 8 workers have
    160 threads on a laptop of 20 processors, and most of the time is lost between them."""
    names = ("OPENBLAS_NUM_THREADS", "OMP_NUM_THREADS")
    before = {name: os.environ.get(name) for name in names}
    os.environ.update(dict.fromkeys(names, "1"))
    try:
        yield
    finally:
        for name, value in before.items():
            if value is None:
                del os.environ[name]
            else:
                os.environ[name] = value


type _Station = tuple[Array, Array, Array, Array, Array, Array]


def _station(args: tuple[list[list[Array]], Array, Array]) -> _Station:
    """The area, centroid, beam, girth, side depth and added mass (H, K, ..) of one station: one
    task of a worker. `args`: its contours at each heel, its lowest points, the immersions."""
    turned, lowest, immersion = args
    shape = (len(turned), len(immersion))
    area, beam, girth, side = (np.zeros(shape) for _ in range(4))
    centroid, added = np.zeros((*shape, 2)), np.zeros((*shape, 3, 3))
    centroid[:, 0, 1] = lowest
    for h, loops in enumerate(turned):
        deep = max(loops, key=lambda p: p[:, 1].max())
        centroid[h, 0, 0] = deep[deep[:, 1].argmax(), 0]
        for k in range(1, len(immersion)):
            surface = lowest[h] - immersion[k]
            lines = wet_lines(loops, surface)
            area[h, k], middle, beam[h, k], girth[h, k], side[h, k] = _sums(lines)
            centroid[h, k] = middle + (0.0, surface)
            # From roll about the water line to roll about the origin of the station, which is
            # `surface` above it: a unit roll moves the water line point by -surface in y.
            move = np.array([[1.0, 0.0, -surface], [0.0, 1.0, 0.0], [0.0, 0.0, 1.0]])
            added[h, k] = move.T @ added_mass_m2(lines, per_run=PANELS) @ move
    return area, centroid, beam, girth, side, added


def station_tables(triangles_m: ArrayLike, *, stations: int, heel_rad: ArrayLike,
                   immersions: int, from_x_m: float | None = None, workers: int = 1
                   ) -> StationTables:
    """The tables of the closed mesh `triangles_m` (T, 3, 3) in body axes (module docstring), for
    `stations` slices, the heel angles `heel_rad` and `immersions` values of immersion with 0.
    `from_x_m`: the aft end of the first slice (None: the aft end of the mesh).
    `workers` > 1: the stations go to worker processes (the caller needs a `__main__` guard)."""
    tri = np.asarray(triangles_m, dtype=np.float64)
    heel = np.array(heel_rad, dtype=np.float64)
    aft, bow = float(tri[..., 0].min()), float(tri[..., 0].max())
    if from_x_m is not None:
        if not aft <= from_x_m < bow:
            raise ValueError(f"the stern edge at x={from_x_m:g} m is not on the mesh, which goes "
                             f"from x={aft:g} to {bow:g} m")
        aft = from_x_m
    edges = np.linspace(aft, bow, stations + 1)
    x = 0.5 * (edges[1:] + edges[:-1])
    turned = []
    for place in x:
        loops = cut(tri, float(place))
        turned.append([[loop @ np.array([[np.cos(h), np.sin(h)], [-np.sin(h), np.cos(h)]])
                        for loop in loops] for h in heel])
    lowest = np.array([[max(p[:, 1].max() for p in loops) for loops in row] for row in turned])
    highest = np.array([[min(p[:, 1].min() for p in loops) for loops in row] for row in turned])
    immersion = float((lowest - highest).max()) * np.linspace(0.0, 1.0, immersions) ** 2
    tasks = [(row, low, immersion) for row, low in zip(turned, lowest, strict=True)]
    if workers <= 1:
        found = [_station(task) for task in tasks]
    else:
        # `spawn`: a fork of a process that holds a GPU context or threads is not safe.
        with (one_blas_thread(),
              ProcessPoolExecutor(workers, mp_context=get_context("spawn")) as pool):
            found = list(pool.map(_station, tasks))
    arrays = [x, heel, immersion, lowest, *(np.stack(each) for each in zip(*found, strict=True))]
    for array in arrays:
        array.setflags(write=False)
    return StationTables(x, float(edges[1] - edges[0]), *arrays[1:])
