"""Placement: where an outside file is on a craft (design 7.1).

`hs.Placement(at_m, axes=hs.Axes.BODY, unit="m")` is the one way to place an outside file: a
reference (`hs.Reference`), a STEP file that the CAD session opens, a Rhino export.

- `unit`: the length unit of the file (`"mm"`, `"m"` or `"inch"`, `UNITS`).
- `axes`: the axes of the file, as `hs.Axes` says them for a craft file: word `i` names the axis
  of the file that is body axis `i` (forward, starboard, down). A placement whose axes are not a
  rotation is refused by `hs.Axes` (the one rotation check of the package).
- `at_m`: where the origin of the file is, in metres, in the axes of the craft file. A craft in
  other axes turns `at_m` to body axes, as it turns each place (`Placement.turned`). Before that
  turn (a placement that is not on a craft in other axes), `at_m` is read as body axes.

A point `p` of the file (unit of the file, axes of the file) is at the body point

    body = turn(axes, unit_m * p) + at_m

with `at_m` in body axes. The turn is by index and sign (`hydrosandbox.axes.turn_of`), never by a
matrix product: body component `i` is the file component `j` that `axes` names for body axis
`i`, with the sign of that word (`0.0 - v` for a minus sign: a zero is +0.0). The unit factor
multiplies the point before the turn. `to_body` and `to_file` take points in metres: the CAD
kernel gives metres, and a mesh reader multiplies the points of the file by `unit_m` first.

The axes of a placement are the axes of the file against the body axes, as the axes of a
`.foil` file are fixed against the body axes (`hs.FoilFile`): a craft in other axes turns
`at_m` only.
"""

from __future__ import annotations

from dataclasses import dataclass, field, replace
from types import MappingProxyType

import numpy as np
from numpy.typing import ArrayLike, NDArray

from hydrosandbox._checks import check_vec3, refused
from hydrosandbox._site import caller_site
from hydrosandbox.axes import Axes, axes_of, turn_of

__all__ = ["UNITS", "Placement"]

UNITS = MappingProxyType({"mm": 1e-3, "m": 1.0, "inch": 0.0254})
"""The units of an outside file, and their length in metres."""

type Vec3 = tuple[float, float, float]


@dataclass(frozen=True)
class Placement:
    """Where an outside file is on a craft (module docstring).

    - `at_m`: the origin of the file, metres, in the axes of the craft file.
    - `axes`: the axes of the file (`hs.Axes`, or three axis words that make one).
    - `unit`: the length unit of the file, one of `UNITS`.
    - `declared_at`: the declaration site. Not in equality or in an id.
    """

    at_m: Vec3
    axes: Axes = Axes.BODY
    unit: str = "m"
    declared_at: str = field(default_factory=caller_site, compare=False, repr=False,
                             kw_only=True)

    def __post_init__(self) -> None:
        owner, site = "placement", self.declared_at
        object.__setattr__(self, "at_m", check_vec3(owner, "at_m", self.at_m, site))
        if not isinstance(self.axes, Axes):
            if not isinstance(self.axes, tuple | list):
                raise refused(owner, f"axes is {type(self.axes).__name__}, give hs.Axes", site,
                              field="axes")
            object.__setattr__(self, "axes", axes_of(self.axes))
        if self.unit not in UNITS:
            raise refused(owner, f"unit={self.unit!r} is not one of "
                          f"{', '.join(map(repr, UNITS))}", site, field="unit")

    @property
    def unit_m(self) -> float:
        """The length of the unit of the file in metres."""
        return UNITS[self.unit]

    def to_body(self, points_m: ArrayLike) -> NDArray[np.float64]:
        """Points of the file in metres (axes of the file), shape (3,) or (n, 3), as body points:
        `turn(axes, p) + at_m`, by index and sign."""
        file = np.asarray(points_m, dtype=np.float64)
        body = np.empty(file.shape, dtype=np.float64)
        for i, (j, minus) in enumerate(turn_of(tuple(self.axes))):
            column = file[..., j]
            body[..., i] = (0.0 - column if minus else column) + self.at_m[i]
        return body

    def to_file(self, points_m: ArrayLike) -> NDArray[np.float64]:
        """Body points in metres, shape (3,) or (n, 3), as points of the file in metres (axes of
        the file): the inverse of `to_body`, by index and sign."""
        body = np.asarray(points_m, dtype=np.float64)
        file = np.empty(body.shape, dtype=np.float64)
        for i, (j, minus) in enumerate(turn_of(tuple(self.axes))):
            moved = body[..., i] - self.at_m[i]
            file[..., j] = 0.0 - moved if minus else moved
        return file

    def direction_to_file(self, direction: ArrayLike) -> NDArray[np.float64]:
        """A body direction, shape (3,), in the axes of the file (no move), by index and sign."""
        body = np.asarray(direction, dtype=np.float64)
        file = np.empty(3, dtype=np.float64)
        for i, (j, minus) in enumerate(turn_of(tuple(self.axes))):
            file[j] = 0.0 - body[i] if minus else body[i]
        return file

    def turned(self, axes: Axes, *, declared_at: str | None = None) -> Placement:
        """This placement written in a craft file in the axes `axes`, with `at_m` in body axes
        (by index and sign). The axes of the file do not change (module docstring).
        `declared_at` is the site of the result (None: the site of this placement)."""
        (j0, n0), (j1, n1), (j2, n2) = turn_of(tuple(axes))
        at = self.at_m
        turned_at = (0.0 - at[j0] if n0 else at[j0], 0.0 - at[j1] if n1 else at[j1],
                     0.0 - at[j2] if n2 else at[j2])
        site = self.declared_at if declared_at is None else declared_at
        return replace(self, at_m=turned_at, declared_at=site)
