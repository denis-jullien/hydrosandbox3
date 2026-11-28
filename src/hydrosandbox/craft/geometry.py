"""Geometry of a lifting part of a craft file: typed stations, the upper side, the points.

- `sections_of_table`: one `Section` for each row of a table of typed stations, in the order of
  the rows (design 10). A number cell is a number or a formula. The `section` cell is
  `naca:<4 digits>` or the path of a `.dat` file, relative to the folder of the table.
- `symmetric`: the stations of a symmetric foil. The rows give `y >= 0` from the centre plane
  outward; the reflected stations come first, in the reverse order, so that the foil runs from
  port to starboard. A first row at `y = 0` is one station.
- `upper_side`: the side that the order of the sections of a part gives: the largest component
  of the mean `c x m` of the stations (the rule of the core, `hydrosandbox.definition.parts`).
- `Rows` and `point`: `<part>.first`, `.last` or `.at(eta)`, then `.le`, `.te` or `.qc`, and
  for one coordinate `.x`, `.y` or `.z` (design 11). The rows are as written; each point is on
  the chord line of the built part, by the station rule of the core
  (`hydrosandbox.mesh.stations`), so it is on the loft.

No function here reads a YAML file: each one works on data, so that the placed pieces and the
mirror can call them on reflected sections. An error of the core keeps its class and gets the
place in the file (`hydrosandbox.craft.text.placed`).
"""

from __future__ import annotations

import difflib
import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from types import MappingProxyType

import numpy as np
from numpy.typing import NDArray

from hydrosandbox.craft.files import Table
from hydrosandbox.craft.formula import FormulaError, Values
from hydrosandbox.craft.text import (
    EDGE,
    NACA,
    TWIST,
    cell_entry,
    cell_value,
    parse_point,
    placed_in_table,
    section_problem,
)
from hydrosandbox.definition.airfoil import Airfoil
from hydrosandbox.definition.parts import Foil, Section, Strut
from hydrosandbox.errors import HsError, InvalidCraft, InvalidGeometry, LooksLikeDegrees
from hydrosandbox.mesh.stations import station_frames

__all__ = ["Rows", "cell_airfoil", "point", "section_error", "sections_of_table",
           "station_points", "symmetric", "upper_side"]

_X = np.array([1.0, 0.0, 0.0])
_X.setflags(write=False)
_FRACTION = MappingProxyType({"le": 0.0, "qc": 0.25, "te": 1.0})


# Stations


def cell_airfoil(table: Table, row: int, folder: Path, airfoils: dict[str, Airfoil]) -> Airfoil:
    """The airfoil of the `section` cell of a row (`naca:<4 digits>` or a `.dat` file in
    `folder`). One object for each section text of a craft, kept in `airfoils`."""
    text = table.rows[row - 1]["section"].strip()
    problem = section_problem(text, folder)
    if problem is not None:
        raise InvalidCraft.from_errors([cell_entry(table, row, "section", "Section", problem)])
    naca = NACA.fullmatch(text)
    key = text if naca else str((folder / text).resolve())
    if key not in airfoils:
        try:
            airfoils[key] = Airfoil.naca4(naca[1]) if naca else Airfoil.from_dat(folder / text)
        except HsError as error:
            raise placed_in_table(error, table, row, "section") from None
    return airfoils[key]


def section_error(error: HsError, table: Table, row: int, twist: str | None) -> HsError:
    """Place an error of `Section` at its cell. The core names the field under `field` (a
    value check) or `name` (the angle check). `le_m` does not say which component: the error
    gets the row only. A twist in degrees that the angle check refuses gets a message for
    degrees."""
    field = error.data.get("field", error.data.get("name"))
    column = {"chord_m": "chord_m", "twist_rad": twist}.get(str(field))
    if isinstance(error, LooksLikeDegrees) and twist == "twist_deg":
        given = table.rows[row - 1][twist].strip()
        error.message = (f"section: twist_deg={given} is too large for a twist in degrees. "
                         "Check the value: this column takes degrees, declared at "
                         f"{error.data.get('site')}")
    return placed_in_table(error, table, row, column)


def sections_of_table(table: Table, values: Values, folder: Path, *,
                      airfoils: dict[str, Airfoil] | None = None) -> tuple[Section, ...]:
    """One `Section` for each row of a table of typed stations, in the order of the rows.

    `folder` is the folder of the table: the path of a `.dat` file starts there. `airfoils`
    keeps one `Airfoil` for each section text (a `.dat` file by its full path), so that the
    rows of a craft that name one section share one object. A row with no twist column has no
    twist. A section has `declared_at` = `<table>:<line of the row>`. A formula error raises
    `InvalidCraft`; a value that the core refuses raises the error of the core, placed at the
    cell (`row`, `column_name` and `path` in its data).
    """
    known = {} if airfoils is None else airfoils
    twist = next((name for name in TWIST if name in table.columns), None)
    sections: list[Section] = []
    for row in range(1, len(table.rows) + 1):
        x, y, z = (cell_value(table, row, column, values) for column in EDGE)
        chord = cell_value(table, row, "chord_m", values)
        angle = 0.0 if twist is None else cell_value(table, row, twist, values)
        angle = math.radians(angle) if twist == "twist_deg" else angle
        airfoil = cell_airfoil(table, row, folder, known)
        try:
            section = Section((x, y, z), chord, airfoil, angle,
                              declared_at=f"{table.path}:{table.lines[row - 1]}")
        except HsError as error:
            raise section_error(error, table, row, twist) from None
        sections.append(section)
    return tuple(sections)


def symmetric(sections: Sequence[Section], column: str = "le_y_m") -> tuple[Section, ...]:
    """The stations of a whole symmetric foil from the stations of its starboard half.

    The rows as written give `y >= 0`, from the centre plane outward. The reflected stations
    (`y -> -y`, the same chord, twist and airfoil) come first, in the reverse order. A first row
    at `y = 0` is the centre station, one time. A row with `y < 0`, or a row that does not go
    outward, raises `InvalidGeometry` with `row` (from 1) in its data. `column` is the column
    of the table that places a station (`le_y_m` for typed stations; `t`, `at_y_m` or `at_z_m`
    for a `.foil` source): the message names it.
    """
    what = "le_y_m is" if column == "le_y_m" else (
        f"the station (placed by the column `{column}`) has y =")
    previous = -math.inf
    for row, section in enumerate(sections, start=1):
        y = section.le_m[1]
        if y < 0.0:
            raise InvalidGeometry(
                f"row {row}: {what} {y:g}. A symmetric foil gives its stations with y >= 0, "
                "from the centre plane outward; the loader makes the port half. Delete the rows "
                "with y < 0.", data={"kind": "Symmetric", "row": row})
        if not y > previous:
            raise InvalidGeometry(
                f"row {row}: {what} {y:g}, and the row before has {previous:g}. The rows of "
                "a symmetric foil go outward, from the centre plane to the tip: give each row "
                "a larger y than the row before.", data={"kind": "Symmetric", "row": row})
        previous = y
    outer = sections[1:] if sections and sections[0].le_m[1] == 0.0 else sections
    reflected = tuple(
        Section((s.le_m[0], -s.le_m[1], s.le_m[2]), s.chord_m, s.airfoil, s.twist_rad,
                declared_at=s.declared_at)
        for s in reversed(outer))
    return (*reflected, *sections)


def upper_side(part: Foil | Strut) -> str:
    """The upper side that the order of the sections of `part` gives: `up`, `down`, `port` or
    `starboard`. It is the direction of the largest component, y or z, of the mean of `c x m`
    over the stations (up is -z, starboard is +y). An error of the station rule names the
    part."""
    mean = station_frames(part).u().mean(axis=0)
    if abs(mean[1]) >= abs(mean[2]):
        return "starboard" if mean[1] > 0.0 else "port"
    return "down" if mean[2] > 0.0 else "up"


# Points


@dataclass(frozen=True)
class Rows:
    """A lifting part as built, and the place of its rows as written among its sections: row
    `k` (from 0) is the section `first + k`, for `count` rows. For a symmetric foil the rows are
    the starboard half: `first = len(sections) - count`."""

    part: Foil | Strut
    first: int
    count: int


def station_points(part: Foil | Strut, fraction: float) -> NDArray[np.float64]:
    """The point at `fraction` of the chord on the chord line of each station (n, 3): the
    station curve of the core at `y = 0`, `E + ch x [cos(tw) (-X) - sin(tw) (sigma u0 -
    kappa X)]` (`hydrosandbox.mesh.stations`). With no bend this is `E + ch x c`."""
    frames = station_frames(part)
    twist = frames.twist_rad[:, None]
    normal = frames.sigma[:, None] * frames.u0 - frames.kappa[:, None] * _X
    chord = np.cos(twist) * -_X - np.sin(twist) * normal
    return frames.edge + fraction * frames.chord_m[:, None] * chord


def point(parts: Mapping[str, Foil | Strut | Rows], name: str) -> NDArray[np.float64]:
    """A point of a lifting part, in body axes at zero joint angles: the 3 coordinates, or one
    coordinate (a 0-d array) when the name ends with `.x`, `.y` or `.z`.

    A part given as a `Foil` or a `Strut` has its sections as its rows. `first` and `last` are
    the first and the last row as written; `at(eta)` is between them, with `eta` the fraction
    of the length along the leading edges of the rows as written (the measure of the `eta` of a
    flap, `hydrosandbox.mesh.plan.station_eta`); between two rows the point is on the straight
    line that joins the two points of the rows (the ruled surface of the core). `le` is the
    leading edge, `te` the trailing edge and `qc` the point at a quarter of the chord, on the
    chord line of the built part (`station_points`), so they are on the loft. Raise
    `FormulaError` for a wrong name or a part that is not in `parts`.
    """
    part_name, place, eta, edge, axis = parse_point(name)
    if part_name not in parts:
        close = difflib.get_close_matches(part_name, list(parts), n=1)
        hint = f" Did you mean '{close[0]}'?" if close else ""
        raise FormulaError(name, f"'{name}': no foil or strut has the name '{part_name}'.{hint}")
    given = parts[part_name]
    rows = given if isinstance(given, Rows) else Rows(given, 0, len(given.sections))
    stations = station_points(rows.part, _FRACTION[edge])[rows.first:rows.first + rows.count]
    if place == "first":
        found = stations[0]
    elif place == "last":
        found = stations[-1]
    else:
        assert eta is not None
        edges = np.array([s.le_m for s in rows.part.sections])[rows.first:rows.first + rows.count]
        found = _between(_eta_of(edges), stations, eta)
    return np.array(found if axis is None else found["xyz".index(axis)])


def _eta_of(edges: NDArray[np.float64]) -> NDArray[np.float64]:
    """The `eta` of each row: the fraction of the length along the leading edges, 0 at the
    first row, 1 at the last (as `station_eta` of the core)."""
    lengths = np.linalg.norm(np.diff(edges, axis=0), axis=1)
    eta = np.concatenate(([0.0], np.cumsum(lengths) / np.sum(lengths)))
    eta[-1] = 1.0
    return eta


def _between(eta_of: NDArray[np.float64], stations: NDArray[np.float64],
             eta: float) -> NDArray[np.float64]:
    """The point at `eta` on the straight line between the two stations around it."""
    segment = int(np.clip(np.searchsorted(eta_of, eta, side="right") - 1, 0, eta_of.size - 2))
    t = (eta - eta_of[segment]) / (eta_of[segment + 1] - eta_of[segment])
    return (1.0 - t) * stations[segment] + t * stations[segment + 1]
