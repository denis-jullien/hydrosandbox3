"""Sources of a craft: stations from a Gomboc `.foil` file or from a solid of a STEP file, the
first table, the open-water curve of a propeller (design 9 and 10).

A part with `from: {source: <name>}`, where the source file ends with `.foil`, has a table of
kind `stations_gomboc`: a column `element` and one of `t`, `at_y_m`, `at_z_m`.

- The element is a name of the file, or the name of the reflection of an element
  (`DuplicatedAndReflectedName`): the same laws, mirrored about the plane y = 0 of the file.
- `t` is the place along the laws (0 to 1). `at_y_m` and `at_z_m` are the place where the path
  of the element has this coordinate, in the axes of the file that holds the part (the top
  file: body axes; a piece: the axes of the piece), found by bisection
  (`GombocSurface.t_of`). A coordinate that the path reaches at two places is an error.
- The axes of a `.foil` file are those of its format (`leading_edge_body` turns them). The
  source has no `axes` key (ruling V19): its `at_m` (three numbers, formulas or a point) is the
  place of the origin of the `.foil` file in the axes of the file that declares the source, as
  the `at_m` of a frame or of a placed piece; the default is the origin.
- `from: {source, incidence_deg}` (or `incidence_rad`; ruling V18) turns each station nose up
  about its quarter-chord point, and the source surface with it, as `GombocSurface`. It is not
  a replaced cell.
- The rows go in the order of the span. They can use several elements; where two elements
  meet, the station is listed one time. The span coordinate of the rows (y or z, the one that
  changes more from the first row to the last) changes in one direction. The lateral
  direction of each station follows the rows (`GombocSurface.descending`), as the core does.
- The section of a station is the base shape (flap angle nearest 0) of the section whose index
  the `SectionID` law gives at the station. A station where the law is between two indexes is
  refused. The rows of a part take one section of the source.
- Optional cells `chord_m`, `twist_deg` (or `twist_rad`) and `section` replace the value of the
  source in their row; an empty cell takes the value of the source. A changed chord or twist
  keeps the quarter-chord point of the source (`GombocCut.with_values`): the leading edge
  moves. A row with a replaced cell is a choice of the user: the distance to the source
  (`hydrosandbox.importers.gomboc.surface_deviation`) is measured only on the segments between
  two rows with no replaced cell, and the import report lists each replaced row.
- A `symmetric: true` foil gives the rows with y >= 0, as a typed one
  (`hydrosandbox.craft.geometry.symmetric`). Its source surface is the elements and their
  mirror about y = 0 of the file that holds the part.

The cut is in the axes of the file that holds the part. The build moves and reflects each copy
of a piece (`hydrosandbox.craft.place`).

A part with `from: {source: <name>, solid: {...}}` is cut from a solid of a STEP file
(`cut_step`, the rules of `hydrosandbox.cad.binding`). Its table has kind `stations_cad`: one
column `station_m`.

- The source has `unit` and `axes` (an axes map in metres, as `hs.cad.AxesMap`; `origin_m` is the
  CAD point that is the origin of the axes of the file that declares the source). The cut is in
  the axes of that file.
- The solid is its measured row of `hs cad solids` (`hs.cad.SolidInfo` with no index): the cut
  finds the one solid of the file that matches it (`hs.cad.find_solid`).
- A foil or a strut is a `hs.cad.LiftingBinding`: `lateral` is the body axis of its stations,
  `upper` its upper side (`UPPER_AXES`). A pod is a `hs.cad.PodBinding`: its stations are along
  -x from the front end of the box of the solid.
- All parts of one source are one `hs.cad.Binding`: the file is opened one time, `hs.cad.apply`
  cuts them in one call, `hs.cad.deviation` measures each foil and strut. A pod has no distance
  to the source. So a `station_m` cell cannot read a point of a part of the same source: it is a
  loop.

`propose` and `first_rows` make the rows of a first table (the command `hs stations`).
`open_water` reads a propeller curve (columns `J`, `KT` and `KQ` or `10KQ`).
"""

from __future__ import annotations

import hashlib
import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from pathlib import Path
from types import MappingProxyType
from typing import Literal

import numpy as np
from numpy.typing import NDArray

from hydrosandbox._checks import refused
from hydrosandbox._site import caller_site
from hydrosandbox.cad import (
    AxesMap,
    Binding,
    LiftingBinding,
    PodBinding,
    apply,
    find_solid,
    open_step,
)
from hydrosandbox.cad import deviation as cad_deviation
from hydrosandbox.craft.files import Table
from hydrosandbox.craft.formula import Values
from hydrosandbox.craft.geometry import cell_airfoil, section_error, symmetric
from hydrosandbox.craft.text import TWIST, cell_value, core_message, placed_in_table
from hydrosandbox.definition.airfoil import Airfoil
from hydrosandbox.definition.parts import Foil, OpenWater, Pod, Section, Strut
from hydrosandbox.errors import HsError, InvalidCraft, InvalidGeometry, UnknownKeys, nearest
from hydrosandbox.importers.gomboc import (
    STATION_FACTOR,
    GombocCut,
    GombocElement,
    GombocFoil,
    GombocPiece,
    GombocSection,
    GombocSurface,
    leading_edge_body,
    piece_name,
    surface_deviation,
)
from hydrosandbox.mesh.import_report import PartDeviation, SourceFile

__all__ = ["PLACES", "SPACINGS", "UPPER_AXES", "GombocPart", "GombocSource", "Replaced",
           "Spacing", "StepCut", "StepSource", "cut_step", "deviation", "first_rows",
           "open_water", "propose", "sections_of_gomboc"]

Vec3 = tuple[float, float, float]
Spacing = Literal["uniform", "cosine", "shape"]
SPACINGS: tuple[Spacing, ...] = ("uniform", "cosine", "shape")
"""The spacings of `propose`."""
PLACES = ("t", "at_y_m", "at_z_m")
"""The columns that place a row on its element. A table has exactly one of them."""

_SECTION_ROUND_OFF = 1e-9
"""A `SectionID` value within this of an integer is that index. Round-off only."""
_JOINT_M = 1e-9
"""Two ends of elements closer than this meet (`first_rows`). Round-off only."""
_SHAPE_SAMPLES = 2000
"""The steps of t on which `propose` measures the bend of the laws."""
UPPER_AXES = MappingProxyType({"up": "-z", "down": "+z", "starboard": "+y", "port": "-y"})
"""The words of the key `upper` as the body axes of `hs.cad.LiftingBinding.upper` (up is -z,
starboard is +y)."""


# The source


@dataclass(frozen=True, eq=False)
class GombocSource:
    """A `.foil` source of a file: its key under `sources`, the file as read, its full path, and
    the place of the origin of the file in the axes of the file that declares the source (its
    `at_m`)."""

    name: str
    foil: GombocFoil
    path: Path
    origin_m: Vec3


# Stations


@dataclass(frozen=True)
class Replaced:
    """A row with a replaced cell: the row (from 1) and its line, the cells, the distance of
    the leading edge to that of the source, and the change of the chord and of the twist."""

    row: int
    line: int
    cells: tuple[str, ...]
    moved_m: float
    chord_change_m: float
    twist_change_rad: float


@dataclass(frozen=True, eq=False)
class GombocPart:
    """The stations of a part from a `.foil` source, in the axes of the file that holds it.

    - `sections`: the stations of the part (with the port half of a symmetric foil);
    - `rows`: the number of rows as written;
    - `replaced`: the rows with a replaced cell;
    - `surface`, `span`, `kept`, `reference`: what `deviation` measures (the source surface,
      the span coordinate of each station on the source, the segments with no replaced row,
      the text of the report row).
    """

    source: GombocSource
    sections: tuple[Section, ...]
    rows: int
    replaced: tuple[Replaced, ...]
    surface: GombocSurface
    span: NDArray[np.float64]
    kept: NDArray[np.bool_]
    reference: str


def sections_of_gomboc(source: GombocSource, table: Table, values: Values, *, name: str,
                       is_symmetric: bool, airfoils: dict[str, Airfoil],
                       incidence_rad: float = 0.0) -> GombocPart:
    """The stations of the part `name` from its `.foil` source and its table (module
    docstring), in the order of the rows, in the axes of the file that holds the part.

    `incidence_rad` (the `incidence_deg` or `incidence_rad` of `from`) turns each station, nose
    up, about its quarter-chord point, and the source surface of the distance with it
    (`GombocSurface.incidence_rad`, as `vessels/minipoc/define.py` turns the front foil). It is
    not a replaced cell: the twist of the source is the incidence.

    `values` read the number cells. `airfoils` keeps one `Airfoil` for each section of the
    craft. A formula error raises `InvalidCraft`; an error of the geometry raises the error of
    the core or of the reader, placed at its row and column (`file`, `line`, `row`,
    `column_name`).
    """
    column = next(c for c in PLACES if c in table.columns)
    count = len(table.rows)
    rows = range(1, count + 1)
    pieces: list[GombocPiece] = []
    piece_of: list[int] = []
    for row in rows:
        found = source.foil.find(table.rows[row - 1]["element"].strip())
        assert found is not None  # the text pass checks the names
        element, mirror = found
        index = next((k for k, p in enumerate(pieces)
                      if p.element is element and p.mirror_y == mirror), len(pieces))
        if index == len(pieces):
            pieces.append(GombocPiece(element, source.origin_m, mirror))
        piece_of.append(index)
    first = source.foil.sections_of[pieces[0].element.name][0]

    # The t of each row: the cell, or the bisection on the path of its element (the rows of
    # one element in one call; the bisection of each value is its own).
    probe = GombocSurface(name, tuple(pieces), 2 if column == "at_z_m" else 1, first)
    place = np.array([cell_value(table, row, column, values) for row in rows])
    t = place.copy()
    for row in rows:
        if column == "t" and not 0.0 <= place[row - 1] <= 1.0:
            raise _geometry(table, row, column, f"t = {place[row - 1]:g} is outside 0 to 1. t is "
                            "the place along the laws of the element: 0 at its first end, 1 at "
                            "its last.")
    for k in range(len(pieces)) if column != "t" else ():
        on = np.flatnonzero(np.array(piece_of) == k)
        try:
            t[on] = probe.t_of(k, place[on])
        except HsError as error:
            value = error.data.get("value")
            row = next((int(j) + 1 for j in on if place[j] == value), int(on[0]) + 1)
            raise placed_in_table(error, table, row, column) from None

    # The span coordinate: the one that changes more from the first row to the last.
    edges = np.array([_at(probe, piece_of[k], t[k]).le_m[0] for k in range(count)])
    change = np.abs(edges[-1] - edges[0])
    axis = 1 if is_symmetric or change[1] >= change[2] else 2
    span = edges[:, axis]
    step = np.diff(span)
    descending = bool(count > 1 and step[0] < 0.0)
    wrong = np.flatnonzero(step >= 0.0) if descending else np.flatnonzero(step <= 0.0)
    if wrong.size:
        row = int(wrong[0]) + 2
        raise _geometry(table, row, column, f"the rows go in the order of the span: "
                        f"{'yz'[axis - 1]} goes {'down' if descending else 'up'} from row 1, "
                        f"and row {row} has {'yz'[axis - 1]} = {span[row - 1]:g} m after "
                        f"{span[row - 2]:g} m. List the stations in the order of the span, "
                        "and each station one time.")

    # The section of the source at each row with no `section` cell, and the section of the
    # surface (the first section of the first element when each row gives its section: then
    # no distance is measured).
    given = [k for k in range(count) if table.rows[k].get("section", "").strip()]
    shapes = {k: _section_at(source.foil, pieces[piece_of[k]].element, float(t[k]), table,
                             k + 1, column) for k in range(count) if k not in given}
    section = _one_section(name, shapes, table) if shapes else first
    surface = GombocSurface(name, tuple(pieces), axis, section, incidence_rad,
                            descending=descending)
    cut = _cut(surface, piece_of, t)
    span = np.array(cut.le_m[:, axis])  # of the source, turned by the incidence

    # The replaced cells.
    twist_column = next((c for c in TWIST if c in table.columns), None)
    chord = np.array(cut.chord_m)
    twist = np.array(cut.twist_rad)
    cells: list[tuple[str, ...]] = []
    for row in rows:
        here: list[str] = []
        if table.rows[row - 1].get("chord_m", "").strip():
            chord[row - 1] = cell_value(table, row, "chord_m", values)
            here.append("chord_m")
        if twist_column is not None and table.rows[row - 1][twist_column].strip():
            angle = cell_value(table, row, twist_column, values)
            twist[row - 1] = math.radians(angle) if twist_column == "twist_deg" else angle
            here.append(twist_column)
        if row - 1 in given:
            here.append("section")
        cells.append(tuple(here))
    placed_cut = cut.with_values(chord, twist) if any(
        set(c) - {"section"} for c in cells) else cut

    sections: list[Section] = []
    for row in rows:
        k = row - 1
        if k in given:
            airfoil = cell_airfoil(table, row, table.path.parent, airfoils)
        else:
            airfoil = _source_airfoil(source, shapes[k], airfoils)
        try:
            sections.append(Section(
                (float(placed_cut.le_m[k, 0]), float(placed_cut.le_m[k, 1]),
                 float(placed_cut.le_m[k, 2])),
                float(placed_cut.chord_m[k]), airfoil, float(placed_cut.twist_rad[k]),
                declared_at=f"{table.path}:{table.lines[k]}"))
        except HsError as error:
            raise section_error(error, table, row, twist_column) from None
    replaced = tuple(
        Replaced(k + 1, table.lines[k], cells[k],
                 float(np.linalg.norm(placed_cut.le_m[k] - cut.le_m[k])),
                 float(placed_cut.chord_m[k] - cut.chord_m[k]),
                 float(placed_cut.twist_rad[k] - cut.twist_rad[k]))
        for k in range(count) if cells[k])
    changed = np.array([bool(c) for c in cells])

    every: tuple[Section, ...] = tuple(sections)
    measured = surface
    if is_symmetric:
        try:
            every = symmetric(sections, column)
        except InvalidGeometry as error:
            row = error.data["row"]
            assert isinstance(row, int)
            raise placed_in_table(error, table, row, column) from None
        outer = slice(1, None) if len(every) == 2 * count - 1 else slice(None)  # a centre row
        span = np.concatenate([-span[outer][::-1], span])
        changed = np.concatenate([changed[outer][::-1], changed])
        mirrored = tuple(piece.mirrored() for piece in pieces)  # as define.py orders them
        measured = GombocSurface(name, (*mirrored, *pieces), 1, section, incidence_rad)
    kept = ~(changed[:-1] | changed[1:])
    return GombocPart(source, every, count, replaced, measured, span, kept,
                      _reference(source, measured, table, replaced, is_symmetric))


def deviation(made: GombocPart, part: Foil | Strut, part_id: str) -> PartDeviation | None:
    """The distance of `part` (built from `made.sections`, in the axes of its file) to its
    source surface, on the segments with no replaced row; None when each segment has one.
    `part_id` is the identity of the part that the report names."""
    if not made.kept.any():
        return None
    return surface_deviation(part, made.surface, part_id=part_id, reference=made.reference,
                             values=made.span, kept=made.kept)


def _geometry(table: Table, row: int, column: str, message: str) -> HsError:
    error = InvalidGeometry(message, data={"kind": "Stations"})
    return placed_in_table(error, table, row, column)


def _at(surface: GombocSurface, piece: int, t: float) -> GombocCut:
    return surface.cut_at_t(piece, [t])


def _cut(surface: GombocSurface, piece_of: list[int], t: NDArray[np.float64]) -> GombocCut:
    """The cut at each row: its piece, at its t."""
    each = [_at(surface, piece_of[k], float(t[k])) for k in range(t.size)]
    return GombocCut(np.concatenate([c.le_m for c in each]),
                     np.concatenate([c.chord_m for c in each]),
                     np.concatenate([c.twist_rad for c in each]),
                     np.concatenate([c.lateral for c in each]))


def _section_at(foil: GombocFoil, element: GombocElement, t: float, table: Table, row: int,
                column: str) -> GombocSection:
    """The section whose index the `SectionID` law gives at t. The law between two indexes is
    refused."""
    law = float(element.section_id.at([t])[0])
    index = round(law)
    if abs(law - index) > _SECTION_ROUND_OFF:
        sections = foil.sections_of[element.name]
        low, high = max(0, math.floor(law)), min(len(sections) - 1, math.ceil(law))
        raise _geometry(table, row, column, f"the element {element.name!r} is between two "
                        f"sections at t = {t:g}: its SectionID law is {law:g}, between "
                        f"{sections[low].name!r} and {sections[high].name!r}. Place the station "
                        "where the law gives one section, or give the section in the `section` "
                        "column.")
    return foil.sections_of[element.name][index]


def _same(a: GombocSection, b: GombocSection) -> bool:
    return a.name == b.name and np.array_equal(a.base_xy(), b.base_xy())


def _one_section(name: str, shapes: dict[int, GombocSection], table: Table) -> GombocSection:
    """The section of the source of the rows (by index from 0) with no `section` cell: one for
    the part."""
    start = min(shapes)
    first = shapes[start]
    for k, shape in shapes.items():
        if not _same(shape, first):
            raise _geometry(table, k + 1, "element", f"the rows of `{name}` use two sections of "
                            f"the source: {first.name!r} (row {start + 1}) and {shape.name!r} "
                            f"(row {k + 1}). A part takes one section of its source along its "
                            "span. Give the section of the other rows in the `section` column, "
                            "or make two parts.")
    return first


def _source_airfoil(source: GombocSource, section: GombocSection,
                    airfoils: dict[str, Airfoil]) -> Airfoil:
    """The base shape of a section of the source: one object for each name and shape of a
    file (the elements of a file can list one section each)."""
    shape = hashlib.sha256(section.base_xy().tobytes()).hexdigest()
    key = f"gomboc:{source.path}:{section.name}:{shape}"
    if key not in airfoils:
        airfoils[key] = section.base()
    return airfoils[key]


def _reference(source: GombocSource, surface: GombocSurface, table: Table,
               replaced: tuple[Replaced, ...], is_symmetric: bool) -> str:
    """The text of the row of the import report."""
    names = ", ".join(dict.fromkeys(piece_name(p) for p in surface.pieces))
    left = (f" The rows with a replaced cell ({', '.join(str(r.row) for r in replaced)} of "
            f"{table.path.name}) are a choice of the user: the segments next to them are left "
            "out.") if replaced else ""
    half = ", and its mirror about y = 0 for the symmetric foil" if is_symmetric else ""
    turn = (f", turned {math.degrees(surface.incidence_rad):g} degrees nose up about the "
            "quarter chord (incidence of `from`)") if surface.incidence_rad else ""
    return (
        f"Gomboc .foil file {source.path.name} (source {source.name}), elements {names}, "
        f"section {surface.section.name}, read by hydrosandbox.importers.gomboc and placed at "
        f"the at_m of the source{half}{turn}. Coverage: the source points at {STATION_FACTOR} x "
        f"(number of sections) stations between the two end sections of the part, at the "
        f"points of the section shape, to loft(part) with no eta. On surface: the loft points "
        f"at the mid station of each segment, to the source points at the same span coordinate "
        f"and chord parameter (an upper bound of the true distance).{left} The source is "
        "placed by the same file as the part: this row measures the reader and the stations, "
        "not the placement."
    )


# STEP sources


@dataclass(frozen=True, eq=False)
class StepSource:
    """A STEP source of a file: its key under `sources`, its full path, its unit and its axes
    map (`origin` in the unit of the file, as `open_step` takes it)."""

    name: str
    path: Path
    unit: str
    axes: AxesMap


@dataclass(frozen=True, eq=False)
class StepCut:
    """The cut of the parts of one STEP source, in the axes of the file that declares it.

    - `binding`: the binding of all the parts of the source. Each solid has the index that
      `find_solid` gives; the path of the file is the full path.
    - `parts`: the part of each binding, by its name as written (no flap, frame `body`).
    - `deviations`: the distance of each foil and strut to the CAD surface, by its name as
      written. A pod has none.
    """

    source: StepSource
    binding: Binding
    parts: Mapping[str, Foil | Strut | Pod]
    deviations: Mapping[str, PartDeviation]


def cut_step(source: StepSource, parts: Sequence[LiftingBinding | PodBinding],
             declared_at: str) -> StepCut:
    """Open the file of `source` one time, find the solid of each part, cut all parts in one
    `hs.cad.apply` call and measure each foil and strut (`hs.cad.deviation`).

    The index of the solid of each item of `parts` is not read: `find_solid` gives it.
    `declared_at` is the site of the binding and of the source file. An error of the core keeps
    its class; an error about one part has the name of the part under `part` in its data, and
    a solid that matches no solid of the file (`UnknownKeys`, with the table of the solids of
    the file) has `solid: True`.
    """
    with open_step(source.path, unit=source.unit, axes=source.axes,
                   declared_at=declared_at) as session:
        found: list[LiftingBinding | PodBinding] = []
        for item in parts:
            try:
                index = find_solid(session, item.solid)
            except UnknownKeys as error:
                error.data.update(part=item.name, solid=True)
                raise
            found.append(replace(item, solid=replace(item.solid, index=index)))
        file = SourceFile(str(source.path), session.source.sha256, declared_at=declared_at)
        binding = Binding(file, source.unit, source.axes, tuple(found), declared_at=declared_at)
        bound = apply(binding, session)
        deviations: dict[str, PartDeviation] = {}
        for item in found:
            part = bound.parts[item.name]
            if isinstance(part, Foil | Strut):
                try:
                    deviations[item.name] = cad_deviation(part, binding, session)
                except HsError as error:
                    error.data.setdefault("part", item.name)
                    raise
    return StepCut(source, binding, MappingProxyType(dict(bound.parts)),
                   MappingProxyType(deviations))


# The first table


def propose(element: GombocElement, count: int, spacing: Spacing) -> list[float]:
    """The t of `count` stations on `element`, from its first end to its last, increasing.

    - `uniform`: equal steps of t.
    - `cosine`: `(1 - cos(pi k / (count - 1))) / 2`, closer near the two ends.
    - `shape`: equal steps of the integral along t of `1 + b(t) / mean(b)`, with
      `b = |second difference of the chord law| + |second difference of the quarter-chord path
      (sweep, y, z)|` on 2000 steps of t: closer where the chord law or the path bends more.
      With no bend it is `uniform`. This weight is a choice of the plan (design 10 leaves the
      rule to the builder), not physics.
    """
    site, owner = caller_site(), "propose"
    if isinstance(count, bool) or not isinstance(count, int) or count < 2:
        raise refused(owner, f"count={count!r} must be an integer >= 2", site, field="count")
    if spacing not in SPACINGS:
        raise refused(owner, f"spacing={spacing!r} is not one of {', '.join(SPACINGS)}", site,
                      field="spacing")
    low, high = (float(v) for v in element.rondure.breaks[[0, -1]])
    k = np.arange(count) / (count - 1)
    if spacing == "uniform":
        fraction = k
    elif spacing == "cosine":
        fraction = 0.5 * (1.0 - np.cos(np.pi * k))
    else:
        fine = np.linspace(low, high, _SHAPE_SAMPLES + 1)
        laws = element.station(fine)
        path = np.column_stack([laws.sweep_m, laws.quarter_chord_yz])
        bend = np.abs(np.diff(laws.chord_m, 2)) + np.linalg.norm(np.diff(path, 2, axis=0), axis=1)
        mean = float(bend.mean())
        inner = 1.0 + bend / mean if mean > 0.0 else np.ones(bend.size)
        weight = np.concatenate([inner[:1], inner, inner[-1:]])
        area = np.concatenate([[0.0], np.cumsum(0.5 * (weight[1:] + weight[:-1]))])
        fraction = np.interp(k * area[-1], area, (fine - low) / (high - low))
    t = low + fraction * (high - low)
    t[0], t[-1] = low, high
    return [float(v) for v in t]


def first_rows(foil: GombocFoil, elements: list[str], count: int,
               spacing: Spacing) -> list[tuple[str, float]]:
    """The rows `(element, t)` of a first table for a part made of `elements` in the order of
    the span: `count` stations on each element (`propose`). Where two elements of the list
    meet (an end of each within 1e-9 m), the joint is listed one time and the t of each
    element run toward or from it; an element that meets no neighbour runs from t = 0 to 1."""
    site = caller_site()
    found: list[tuple[str, GombocElement, bool]] = []
    for name in elements:
        match = foil.find(name)
        if match is None:
            near = nearest(name, list(foil.names()))
            hint = f"; did you mean {near}?" if near is not None else ""
            raise refused("first_rows", f"the file {foil.source.path} has no element "
                          f"{name!r}{hint}", site, field="elements", nearest=near)
        found.append((name, *match))
    ends = [leading_edge_body(element.station(element.rondure.breaks[[0, -1]]),
                              (0.0, 0.0, 0.0), mirror) for _, element, mirror in found]
    rows: list[tuple[str, float]] = []
    last: NDArray[np.float64] | None = None
    for k, (name, element, _) in enumerate(found):
        t = propose(element, count, spacing)
        start, end = ends[k]
        # The joint with the element before is the first row; with the element after, the last.
        toward_before = last is not None and _meets(end, last)
        toward_after = last is None and k + 1 < len(found) and _meets(start, *ends[k + 1])
        if toward_before or toward_after:
            t.reverse()
        joint = last is not None and (_meets(start, last) or _meets(end, last))
        rows += [(name, value) for value in (t[1:] if joint else t)]
        last = end if t[-1] > t[0] else start
    return rows


def _meets(point: NDArray[np.float64], *others: NDArray[np.float64]) -> bool:
    return any(float(np.linalg.norm(point - other)) <= _JOINT_M for other in others)


# The propeller curve


def open_water(table: Table, values: Values,
               wake_fraction: float) -> tuple[OpenWater, tuple[float, float]]:
    """The open-water record of a propeller from its curve table, and the residuals of the fit
    (`OpenWater.fit`). `K_Q` is the column `KQ`, or `10KQ / 10`. Other columns are not read."""
    rows = range(1, len(table.rows) + 1)
    j = np.array([cell_value(table, row, "J", values) for row in rows])
    kt = np.array([cell_value(table, row, "KT", values) for row in rows])
    column = "KQ" if "KQ" in table.columns else "10KQ"
    kq = np.array([cell_value(table, row, column, values) for row in rows])
    if column == "10KQ":
        kq = kq / 10.0
    try:
        return OpenWater.fit(j, kt, kq, wake_fraction=wake_fraction)
    except HsError as error:
        raise InvalidCraft.from_errors([{
            "kind": "Curve", "message": f"the curve ({len(table.rows)} rows): "
            f"{core_message(error)}",
            "file": str(table.path), "line": 1, "column": 1, "path": []}]) from None
