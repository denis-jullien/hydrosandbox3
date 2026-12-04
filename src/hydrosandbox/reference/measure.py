"""The distance of points to the triangles of a reference: a measure for display and for a
check, no physics (design 7.4 of the studio workbench).

- `distance(points_body_m, reference, groups=None, cap_m=...)` gives, for each point, the
  distance to the nearest triangle (no sign), the group of that triangle, and "no counterpart"
  when the distance is over `cap_m` (`math.inf`: no point lacks a counterpart). The method:
  the exact distance from a point to a triangle in float64, with libigl
  (`igl.point_mesh_squared_distance`; licence MPL-2.0). This module is the one module that
  imports `igl`, inside its functions only. `groups` takes the triangles of those groups only.
- `smallest(named, cap_m=...)` joins the distances of one set of points to several references:
  for each point the smallest.
- `summary(part, distance, tolerance_m=..., against=..., notes=...)` gives the numbers of one
  part: the count, the mean, the 95th percentile, the largest value, the share within the
  tolerance, the count with no counterpart, and the share of the points of each group that
  holds their nearest triangles. A point with no counterpart is not in the numbers. The 95th
  percentile is that of the distances of the points, by linear interpolation between the two
  ordered values next to it (`numpy.percentile`, its default method).
- `key(...)` is the key of a kept distance (kind `KIND`). A store with a folder writes it to
  disk (`KIND` is in `hydrosandbox.store.ON_DISK`).

The triangles of a CAD reference can be up to `ReferenceMesh.deflection_m` from the CAD surface,
so a difference under that value can come from the triangles: a `Distance` holds the value,
and each display of a distance states it. This module knows no craft:
`hydrosandbox.reference.distances` measures the parts of a mesh.
"""

from __future__ import annotations

import math
from collections.abc import Collection, Iterable, Sequence
from dataclasses import dataclass
from typing import Any

import numpy as np
from numpy.typing import ArrayLike, NDArray

from hydrosandbox.errors import InvalidDefinition, nearest
from hydrosandbox.reference.reader import ReferenceMesh
from hydrosandbox.store import key_of

__all__ = ["IGL_PIXI_LINE", "KIND", "VERSION", "Distance", "PartSummary", "distance", "key",
           "smallest", "summary"]

KIND = "reference_distance"
"""The kind of a kept distance in a `Store`: in memory, and on disk for a store with a folder
(`hydrosandbox.store.ON_DISK`)."""

VERSION = 1
"""The version of the code of this module; it is part of the key of a kept distance."""

IGL_PIXI_LINE = 'libigl = ">=2.6"'
"""The line of `[pypi-dependencies]` in `pixi.toml` that installs libigl."""

PERCENTILE = 95.0
"""The percentile of `PartSummary.p95_m` (linear interpolation, the default of
`numpy.percentile`)."""

JOIN = "/"
"""`smallest` names a group of one of several references `<reference>/<group>`."""


@dataclass(frozen=True, eq=False)
class Distance:
    """The distance of each point to the nearest triangle of a reference (a measure).

    - `distance_m` (n,): float64, metres, no sign; also for a point with no counterpart.
    - `group` (n,): int32, the index in `groups` of the group of the nearest triangle.
    - `groups`: the names that `group` indexes: the names of all groups of the reference, in
      its order (`smallest` of several references: `<reference>/<group>`).
    - `no_counterpart` (n,): bool, the distance is over `cap_m`.
    - `cap_m`: the distance over which a point has no counterpart, in metres; `math.inf`: no
      point lacks a counterpart.
    - `deflection_m`: the tolerance of the triangles of the reference (`ReferenceMesh.deflection_m`;
      of several references, the largest); None for a mesh file. A difference under it can come
      from the triangles.

    The arrays are read-only."""

    distance_m: NDArray[np.float64]
    group: NDArray[np.int32]
    groups: tuple[str, ...]
    no_counterpart: NDArray[np.bool_]
    cap_m: float
    deflection_m: float | None

    def __post_init__(self) -> None:
        for label in ("distance_m", "group", "no_counterpart"):
            array: NDArray[Any] = getattr(self, label)
            if array.flags.writeable:
                array = array.copy()
                array.setflags(write=False)
                object.__setattr__(self, label, array)


@dataclass(frozen=True)
class PartSummary:
    """The numbers of the distance of one part to the references (a measure).

    - `part`: the name of the part in the craft.
    - `points`: the count of points in the numbers (the points with no counterpart are not).
    - `mean_m`, `p95_m`, `max_m`: metres. `p95_m` is the 95th percentile of the distances of
      the points, by linear interpolation between the two ordered values next to it.
    - `within`: the share of those points within the tolerance, 0 to 1.
    - `no_counterpart`: the count of points farther than the cap.
    - `measured`: False when no reference measures the part (each gives an empty `match`).
    - `against`: what the part was measured against, one text for each reference, as the
      caller gives it (`hydrosandbox.reference.distances`: the reference and the groups that
      `match` names, or the groups that hold the nearest triangles with their share).
    - `nearest`: `(group, share)` for each group that holds the nearest triangle of a point in
      the numbers, the largest share first (a name of `Distance.groups`; shares 0 to 1, their
      sum is 1). `()` with no point in the numbers.
    - `notes`: the known causes of a difference, said beside the number (principle P7); for a
      part that is not measured, why.

    The four numbers are None for a part that is not measured and for a part with no point in
    the numbers (all points have no counterpart): never nan."""

    part: str
    points: int
    mean_m: float | None
    p95_m: float | None
    max_m: float | None
    within: float | None
    no_counterpart: int
    measured: bool
    against: tuple[str, ...]
    nearest: tuple[tuple[str, float], ...]
    notes: tuple[str, ...]


def distance(points_body_m: ArrayLike, reference: ReferenceMesh, *,
             groups: Collection[str] | None = None, cap_m: float) -> Distance:
    """The distance of each point (body axes, metres) to the nearest triangle of `reference`,
    or of its groups `groups` only (module docstring). A name that the reference does not have
    raises `InvalidDefinition` with the nearest name."""
    try:
        import igl  # libigl (MPL-2.0): this module is its one importer
    except ImportError as error:
        raise InvalidDefinition(
            f"the Python package 'libigl' cannot be imported ({error}); install it: add "
            f"{IGL_PIXI_LINE} to [pypi-dependencies] in pixi.toml (or pip install "
            "'hydrosandbox[distance]')",
            data={"package": "libigl", "pixi_line": IGL_PIXI_LINE}) from None

    points = _points(points_body_m)
    cap_m = _cap(cap_m)
    names = tuple(group.name for group in reference.groups)
    if groups is None:
        triangles = reference.triangles
        of_triangle = reference.group
    else:
        chosen = _chosen(reference, groups)
        if not chosen:
            triangles, of_triangle = reference.triangles[:0], reference.group[:0]
        elif len(chosen) == 1:  # one group: a view of its triangles, not a copy
            first, count = reference.groups[chosen[0]].first, reference.groups[chosen[0]].count
            triangles = reference.triangles[first:first + count]
            of_triangle = reference.group[first:first + count]
        else:
            ranges = [slice(reference.groups[k].first,
                            reference.groups[k].first + reference.groups[k].count)
                      for k in chosen]
            triangles = np.concatenate([reference.triangles[r] for r in ranges])
            of_triangle = np.concatenate([reference.group[r] for r in ranges])
    if len(triangles) == 0:
        raise InvalidDefinition(
            f"reference {reference.name!r}: the groups {', '.join(sorted(groups or names))} "
            "have no triangle: there is nothing to measure against",
            data={"reference": reference.name, "groups": list(groups or names)})
    if len(points) == 0:
        found_m = np.zeros(0)
        group = np.zeros(0, dtype=np.int32)
    else:
        # libigl takes C-contiguous float64 points and int64 triangles: no copy of a reference
        # (its arrays are both), and of the triangles of the groups only when they are several.
        squared, index, _ = igl.point_mesh_squared_distance(
            points, np.ascontiguousarray(reference.points, dtype=np.float64),
            np.ascontiguousarray(triangles, dtype=np.int64))
        found_m = np.sqrt(np.maximum(np.asarray(squared, dtype=np.float64), 0.0))
        group = np.asarray(of_triangle[np.asarray(index)], dtype=np.int32)
    return Distance(found_m, group, names, found_m > cap_m, cap_m, reference.deflection_m)


def smallest(named: Sequence[tuple[str, Distance]], *, cap_m: float) -> Distance:
    """For each point, the smallest of the distances of one set of points to several
    references (`(name of the reference, distance)`). One distance is given back as it is.
    The groups are named `<reference>/<group>`; the deflection is the largest of them."""
    if not named:
        raise InvalidDefinition("smallest: give one distance or more", data={})
    cap_m = _cap(cap_m)
    if len(named) == 1:
        return named[0][1]
    sizes = {len(each.distance_m) for _, each in named}
    if len(sizes) != 1:
        raise InvalidDefinition(f"smallest: the distances have {sorted(sizes)} points; give "
                                "the distances of one set of points", data={})
    stacked_m = np.vstack([each.distance_m for _, each in named])
    which = np.argmin(stacked_m, axis=0)
    found_m = stacked_m[which, np.arange(stacked_m.shape[1])]
    offsets = np.cumsum([0, *(len(each.groups) for _, each in named)])[:-1]
    groups = np.vstack([each.group + offset for (_, each), offset in zip(named, offsets,
                                                                         strict=True)])
    group = groups[which, np.arange(stacked_m.shape[1])].astype(np.int32)
    names = tuple(f"{reference}{JOIN}{name}" for reference, each in named for name in each.groups)
    deflections = [each.deflection_m for _, each in named if each.deflection_m is not None]
    return Distance(found_m, group, names, found_m > cap_m, cap_m,
                    max(deflections) if deflections else None)


def summary(part: str, distance: Distance | None, *, tolerance_m: float,
            against: Iterable[str], notes: Iterable[str]) -> PartSummary:
    """The numbers of one part (`PartSummary`). `distance` None: the part is not measured."""
    tolerance_m = _positive("tolerance_m", tolerance_m)
    if distance is None:
        return PartSummary(part, 0, None, None, None, None, 0, False, tuple(against), (),
                           tuple(notes))
    inside = ~distance.no_counterpart
    kept_m = distance.distance_m[inside]
    lacking = int(np.count_nonzero(distance.no_counterpart))
    if kept_m.size == 0:
        return PartSummary(part, 0, None, None, None, None, lacking, True, tuple(against), (),
                           tuple(notes))
    counts = np.bincount(distance.group[inside], minlength=len(distance.groups))
    order = sorted(np.flatnonzero(counts).tolist(), key=lambda k: (-int(counts[k]), k))
    nearest = tuple((distance.groups[k], float(counts[k]) / kept_m.size) for k in order)
    return PartSummary(
        part, int(kept_m.size), float(kept_m.mean()), float(np.percentile(kept_m, PERCENTILE)),
        float(kept_m.max()), float(np.count_nonzero(kept_m <= tolerance_m)) / kept_m.size,
        lacking, True, tuple(against), nearest, tuple(notes))


def key(points_body_m: ArrayLike, references: Sequence[tuple[str, Collection[str] | None]],
        cap_m: float) -> str:
    """The key of a kept distance: `VERSION`, the bytes of the points, the key of each
    reference used (`hydrosandbox.reference.reader.key`) with the names of its groups that
    were used (sorted: their order does not change the result; None: all), and `cap_m`."""
    return key_of(KIND, VERSION, _points(points_body_m),
                  [[found, None if groups is None else sorted(groups)]
                   for found, groups in references], float(cap_m))


def _points(points_body_m: ArrayLike) -> NDArray[np.float64]:
    points = np.ascontiguousarray(points_body_m, dtype=np.float64)
    if points.ndim != 2 or points.shape[1] != 3:
        raise InvalidDefinition(f"distance: the points must have the shape (n, 3); got "
                                f"{points.shape}", data={"shape": list(points.shape)})
    if not np.isfinite(points).all():
        raise InvalidDefinition("distance: each coordinate of the points must be finite",
                                data={"shape": list(points.shape)})
    return points


def _positive(name: str, value: float) -> float:
    if isinstance(value, bool) or not isinstance(value, int | float) or not (
            math.isfinite(value) and value > 0.0):
        raise InvalidDefinition(f"{name}={value!r} must be a finite number > 0 (metres)",
                                data={name: repr(value)})
    return float(value)


def _cap(cap_m: float) -> float:
    """`cap_m` > 0; `math.inf` is a cap too (no point lacks a counterpart)."""
    if isinstance(cap_m, bool) or not isinstance(cap_m, int | float) or not cap_m > 0.0:
        raise InvalidDefinition(f"cap_m={cap_m!r} must be a number > 0 (metres), or math.inf",
                                data={"cap_m": repr(cap_m)})
    return float(cap_m)


def _chosen(reference: ReferenceMesh, groups: Collection[str]) -> list[int]:
    """The indices of the groups `groups` of `reference`, in the order of the reference."""
    names = [group.name for group in reference.groups]
    for name in groups:
        if name not in names:
            near = nearest(name, names)
            hint = f"; did you mean {near!r}?" if near else ""
            raise InvalidDefinition(
                f"reference {reference.name!r} has no group {name!r}{hint}",
                data={"reference": reference.name, "group": name, "nearest": near})
    wanted = set(groups)
    return [k for k, name in enumerate(names) if name in wanted]
