"""Placement: where an outside file is on a craft (design 7.1; ruling X11 of stage 3).

`hs.Placement(at_m=(0.0, 0.0, 0.0), axes=hs.Axes.BODY, unit="m")` is the one way to place an
outside file: a reference (`hs.Reference`), a STEP file that the CAD session opens, a Rhino
export. The axes and the place of a placement are against the axes of the CRAFT FILE:

- `unit`: the length unit of the file (`"mm"`, `"m"` or `"inch"`, `UNITS`).
- `axes`: word `i` names the axis of the file that is axis `i` (x, y, z) of the craft file, with
  its sign. The default `hs.Axes.BODY` (`("+x", "+y", "+z")`) is the identity: the file has the
  axes of the craft file. The names `forward`, `starboard` and `down` of `hs.Axes` tell the
  body direction of each word only for a craft file in body axes. Axes that are not a rotation
  are refused by `hs.Axes` (the one rotation check of the package).
- `at_m`: where the origin of the file is, in metres, in the axes of the craft file. The default
  is the origin of the craft file.

A point `p` of the file (unit of the file, axes of the file) is at the point

    craft_file = turn(axes, unit_m * p) + at_m

of the craft file, and at the body point `body = turn(craft.axes, craft_file)`.

The turn to body axes. A craft in axes other than the body axes turns each placement when it is
made (`Placement.turned(craft.axes)`). It composes the two turns (file to craft file, craft file
to body) into one turn, by index and sign, and it turns `at_m` by the craft axes. The result is a
placement against the body axes: its `axes` are the axes of the file against the body axes, and
its `at_m` is in body axes. Its site has the mark of the turn (`hydrosandbox.axes.TURNED_MARK`),
and `turned` refuses a placement with the mark: a second turn would read body numbers as numbers
of the craft file. A craft in body axes turns nothing.

Out of a craft (the CAD session, `hs cad solids`, a list of references given to
`hs.reference.distances`) there is no craft file, so the axes of the craft file are the body
axes: `axes` is against the body axes and `at_m` is in body axes. For a file of a craft in other
axes, give the placement that the craft turned (`craft.references`, or
`placement.turned(craft.axes)`).

`to_body`, `to_file` and `direction_to_file` read the placement against the body axes (a turned
placement, or a placement out of a craft). The turn is by index and sign
(`hydrosandbox.axes.turn_of`), never by a matrix product: component `i` of the result is the
component `j` of the file that word `i` names, with the sign of that word (`0.0 - v` for a minus
sign: a zero is +0.0). The unit factor multiplies the point before the turn. `to_body` and
`to_file` take points in metres: the CAD kernel gives metres, and a mesh reader multiplies the
points of the file by `unit_m` first.

A `.foil` file (`hs.FoilFile`) has another rule: the format fixes its axes against the boat (x
forward, y to port, z up), not against the craft file, so a craft turns its `at_m` only.
"""

from __future__ import annotations

from dataclasses import dataclass, field, replace
from types import MappingProxyType

import numpy as np
from numpy.typing import ArrayLike, NDArray

from hydrosandbox._checks import check_vec3, refused
from hydrosandbox._site import caller_site
from hydrosandbox.axes import Axes, axes_of, has_mark, marked, turn_of

__all__ = ["UNITS", "Placement"]

UNITS = MappingProxyType({"mm": 1e-3, "m": 1.0, "inch": 0.0254})
"""The units of an outside file, and their length in metres."""

type Vec3 = tuple[float, float, float]


@dataclass(frozen=True)
class Placement:
    """Where an outside file is on a craft (module docstring).

    - `at_m`: the origin of the file, metres, in the axes of the craft file.
    - `axes`: the axes of the file against the axes of the craft file (`hs.Axes`, or three axis
      words that make one). Slot `i` (`forward`, `starboard`, `down`) names the signed axis of
      the file that is axis `i` (x, y, z) of the CRAFT FILE, not of the body. The default is the
      identity: the axes of the craft file.
    - `unit`: the length unit of the file, one of `UNITS`.
    - `declared_at`: the declaration site. Not in equality or in an id. A placement that a
      craft turned has the mark of the turn after its site.
    """

    at_m: Vec3 = (0.0, 0.0, 0.0)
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
        `turn(axes, p) + at_m`, by index and sign. The placement is read against the body axes
        (module docstring)."""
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

    def turned(self, axes: Axes) -> Placement:
        """This placement, written in a craft file in the axes `axes`, as a placement against
        the body axes (module docstring). For each body axis `i`: `(j, s)` is the craft-file
        axis of word `i` of `axes`, and `(k, t)` the file axis of word `j` of this placement;
        the new word `i` is file axis `k` with the sign `s t`. `at_m` is turned by `axes`. All by
        index and sign. The result has the mark of the turn after its site. A placement with the
        mark is refused (`InvalidDefinition`, field `axes`): it is against the body axes
        already."""
        site = self.declared_at
        if has_mark(site):
            raise refused(
                "placement", f"it is against the body axes already (it came from "
                f"craft.references, a turned placement or a loaded project), and "
                f"axes={tuple(axes)} would turn it a second time; give the placement as the "
                "craft file writes it", site, field="axes", axes=list(axes))
        craft = turn_of(tuple(axes))
        file = turn_of(tuple(self.axes))
        words: list[str] = []
        for j, minus in craft:
            k, file_minus = file[j]
            words.append(("-" if minus != file_minus else "+") + "xyz"[k])
        at = self.at_m
        (j0, n0), (j1, n1), (j2, n2) = craft
        turned_at = (0.0 - at[j0] if n0 else at[j0], 0.0 - at[j1] if n1 else at[j1],
                     0.0 - at[j2] if n2 else at[j2])
        return replace(self, at_m=turned_at, axes=axes_of(words), declared_at=marked(site))
