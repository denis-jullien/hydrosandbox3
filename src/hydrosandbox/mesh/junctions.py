"""Junction stations: the inner section stations of a lifting part that a section station of
another lifting part touches (design 19.13, item 1). A junction station is a hard point of the
strip layout: the lattice keeps a ring edge there. The names of the parts must be unique (the
result is by part name; a `Vessel` makes sure of this).

- The line of a station is its mean line, `mean_surface(part, eta_k, x)` with `x` at
  `_CHORD_POINTS` values from 0 to 1. The lines are in body axes at zero joint angles, as the
  lattice.
- Station `k` of part A is a junction when it is an inner station (not an end) and, for a
  station `m` of another part B (an end station or an inner station), the smallest distance from
  the points of the line of B to the polyline of the line of A is not more than
  `JUNCTION_FRACTION` times the chord of section `k` of A.
- A part that meets another part where the other part has no section gets no station there. The
  gate `junction_clearance` reports that junction.
"""

from __future__ import annotations

from collections.abc import Sequence

import numpy as np
from numpy.typing import NDArray

from hydrosandbox.definition.parts import LiftingPart
from hydrosandbox.mesh.plan import station_eta
from hydrosandbox.mesh.stations import mean_surface

JUNCTION_FRACTION = 0.05
"""Two station lines touch when they are not farther apart than this fraction of the chord of the
inner station. It is also the limit of the gate `junction_clearance` (`hydrosandbox.mesh.gates`
imports it): the smallest distance from a collocation point to a ring edge or to a collocation
point of another part, as a fraction of the ring chord. A first setting of a mesh guard, not
physics, with no source in the corpus."""

_CHORD_POINTS = 17
"""The count of points along the chord on the line of a station (design 19.13, item 1). A mesh
guard with no source."""


def junction_stations(parts: Sequence[LiftingPart]) -> dict[str, tuple[float, ...]]:
    """For each part name: the `eta` (increasing) of each inner section station that a section
    station of another part of `parts` touches (module docstring). A part with no such station
    has an empty tuple."""
    x = np.linspace(0.0, 1.0, _CHORD_POINTS)
    lines = [mean_surface(part, station_eta(part), x)[0] for part in parts]
    found: dict[str, tuple[float, ...]] = {}
    for i, part in enumerate(parts):
        others = [line.reshape(-1, 3) for j, line in enumerate(lines) if j != i]
        if not others:
            found[part.name] = ()
            continue
        points = np.concatenate(others)
        eta = station_eta(part)
        found[part.name] = tuple(
            float(eta[k])
            for k in range(1, len(part.sections) - 1)
            if _distance(points, lines[i][k]) <= JUNCTION_FRACTION * part.sections[k].chord_m
        )
    return found


def point_segment_distances(
    points: NDArray[np.float64], start: NDArray[np.float64], end: NDArray[np.float64]
) -> NDArray[np.float64]:
    """(n_points, n_segments): the distance from each point to each segment `start -> end`. A
    segment of zero length is its start point. Dense: the gates give it one block only
    (`hydrosandbox.mesh.gates.nearest_ratio` makes the blocks)."""
    along = end - start
    length2 = np.sum(along * along, axis=-1)
    offset = points[:, None, :] - start[None, :, :]
    t = np.sum(offset * along[None], axis=-1) / np.where(length2 > 0.0, length2, 1.0)
    t = np.clip(t, 0.0, 1.0)
    nearest = start[None] + t[..., None] * along[None]
    return np.linalg.norm(points[:, None, :] - nearest, axis=-1)


def _distance(points: NDArray[np.float64], line: NDArray[np.float64]) -> float:
    """The smallest distance from `points` (n, 3) to the polyline `line` (p, 3)."""
    return float(np.min(point_segment_distances(points, line[:-1], line[1:])))
