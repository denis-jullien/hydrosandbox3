"""One file of a craft in the geometry pass: the top file or a piece.

`FileScope` reads the numbers, the positions and the points of one file in the axes of that
file: body axes for the top file, the axes of the piece for a piece (design 12). It makes the
lifting parts of the file (`LiftingParts`, each one when a point asks for it) in the same axes:
from typed stations, from a `.foil` source, or cut from a solid of a STEP source
(`hydrosandbox.craft.sources`; the distance to the source is measured in the axes of the file).
The parts of one STEP source, pods included, are cut together when the first of them is asked
for (`steps`). It reads the curve of a propeller.
`hydrosandbox.craft.build` moves the things of each copy of a piece to body axes.

The distance of a part to its `.foil` source and the cut of a STEP source are costly steps
(`hydrosandbox.craft.steps`): the scope takes each result from `store` first. On a miss it runs
the step and puts the result in `store` (`compute`). Else a distance waits (a `Waiting` in
`imported`), and a cut raises `NeedsKept` at the source key (the craft cannot be made without
it).

A position is three numbers, a point (`rudder.first.le`), or `{in: <axes>, at_m: [x, y, z]}` in
the axes of a source (`hs.cad.AxesMap`, unit m; `in: body` is the axes of the file). An error
of the core keeps its class and gets the place in the file; a formula error or a loop of points
raises `InvalidCraft` with its place.
"""

from __future__ import annotations

import math
from collections.abc import Callable, Iterator, Mapping
from contextlib import contextmanager
from dataclasses import replace
from pathlib import Path
from types import MappingProxyType
from typing import Any

import numpy as np
from numpy.typing import NDArray

from hydrosandbox.cad import AxesMap, LiftingBinding, PodBinding, SolidInfo
from hydrosandbox.cad.binding import RULE_UPPER
from hydrosandbox.cad.session import UNITS
from hydrosandbox.craft.files import Description, KeyPath, Reader, Table
from hydrosandbox.craft.formula import FormulaError, Values
from hydrosandbox.craft.geometry import Rows, point, sections_of_table, symmetric, upper_side
from hydrosandbox.craft.keys import default_of
from hydrosandbox.craft.sources import (
    UPPER_AXES,
    GombocPart,
    GombocSource,
    StepCut,
    StepSource,
    open_water,
    sections_of_gomboc,
)
from hydrosandbox.craft.steps import (
    Waiting,
    cut_of,
    deviation_of,
    gomboc_job,
    gomboc_key,
    kept,
    run,
    step_job,
    step_key,
)
from hydrosandbox.craft.text import (
    LIFTING,
    cell_value,
    entry,
    named,
    parse_point,
    placed,
    placed_in_table,
)
from hydrosandbox.definition.airfoil import Airfoil
from hydrosandbox.definition.parts import Foil, OpenWater, Pod, Strut
from hydrosandbox.errors import HsError, InvalidCraft, InvalidGeometry, LooksLikeDegrees, NeedsKept
from hydrosandbox.mesh.import_report import PartDeviation
from hydrosandbox.store import Store

__all__ = ["FileScope", "LiftingParts"]

Vec3 = tuple[float, float, float]


class LiftingParts(Mapping[str, Rows]):
    """The lifting parts (as built, with their rows as written), each one made when it is
    asked for. A part that asks for a point of itself, through its cells and the values, is a
    loop."""

    def __init__(self, names: tuple[str, ...], make: Callable[[str], Rows]) -> None:
        self._names = names
        self._make = make
        self._made: dict[str, Rows] = {}
        self._making: list[str] = []

    def __getitem__(self, name: str) -> Rows:
        if name not in self._names:
            raise KeyError(name)
        if name in self._made:
            return self._made[name]
        if name in self._making:
            chain = (*self._making[self._making.index(name):], name)
            if len(chain) == 2:
                message = (f"the part `{name}` is placed by a point of itself: a point needs "
                           "the stations of the part. Give the position with numbers or values.")
            else:
                message = (f"the parts are placed by points of each other: "
                           f"{' -> '.join(chain)}. Give one of them with numbers or values.")
            raise FormulaError(name, message, chain)
        self._making.append(name)
        try:
            self._made[name] = self._make(name)
        finally:
            self._making.pop()
        return self._made[name]

    def __contains__(self, name: object) -> bool:
        return name in self._names

    def __iter__(self) -> Iterator[str]:
        return iter(self._names)

    def __len__(self) -> int:
        return len(self._names)


class FileScope:
    """One file of the craft in the geometry pass: the top file or a piece (the copies of a
    piece share it). Its numbers, positions and points are in the axes of the file. `others`
    answers a point of a part of another file (the top file names the parts of the pieces by
    their final names), or None. `store` and `compute` say how the costly steps are made
    (module docstring). `reader` reads the `.foil` source files: the reader of the load, so
    that each file is read one time in a load."""

    def __init__(self, description: Description, tables: Mapping[str, Table], values: Values,
                 airfoils: dict[str, Airfoil],
                 others: Callable[[str], NDArray[np.float64] | None] | None = None, *,
                 store: Store | None = None, compute: bool = True,
                 reader: Reader | None = None) -> None:
        self.description = description
        self.store = store
        self.compute = compute
        self.reader = Reader() if reader is None else reader
        self.data = description.data
        self.tables = tables
        self.parts = named(self.data, "parts")
        self.airfoils = airfoils
        self.axes: dict[str, AxesMap] = {}
        self.others = others
        self.values = values.view(self.lookup)
        self.lifting = LiftingParts(tuple(n for n, p in self.parts.items() if p["kind"] in LIFTING),
                              self._rows)
        self.sources: dict[str, GombocSource] = {}
        self.imported: dict[str, tuple[GombocPart, PartDeviation | Waiting | None]] = {}
        """The parts from a `.foil` source, with their distance to it (None: no segment with no
        replaced row; a `Waiting`: the distance is not in the store, with `costly="kept"`), in
        the order in which they were made."""
        self.curves: dict[str, tuple[OpenWater, tuple[float, float], Path]] = {}
        """The propellers with a curve: the record, the residuals of the fit, the file."""
        self.steps: dict[str, StepCut] = {}
        """The cut of each STEP source of the file that a part uses, by the name of the
        source, in the order in which they were made."""

    # Places and numbers

    def site(self, path: KeyPath) -> str:
        return self.description.origin(path).text()

    @contextmanager
    def at(self, path: KeyPath) -> Iterator[None]:
        """An error of the core in the block gets the place of the key at `path`."""
        try:
            yield
        except HsError as error:
            if not isinstance(error, InvalidCraft) and "file" not in error.data:
                placed(error, self.description.origin(path), path=list(path))
            raise

    def error(self, kind: str, path: KeyPath, message: str) -> InvalidCraft:
        return InvalidCraft.from_errors([entry(self.description, kind, path, message)])

    def _formula_error(self, path: KeyPath, error: FormulaError) -> InvalidCraft:
        return self.error("Loop" if error.chain else "Formula", path, error.message)

    def number(self, raw: str | float, path: KeyPath) -> float:
        try:
            return self.values.evaluate(raw)
        except FormulaError as error:
            raise self._formula_error(path, error) from None

    def numbers(self, raw: list[Any], path: KeyPath) -> tuple[float, ...]:
        return tuple(self.number(item, (*path, k)) for k, item in enumerate(raw))

    def vec3(self, raw: list[Any], path: KeyPath) -> Vec3:
        x, y, z = self.numbers(raw, path)
        return (x, y, z)

    def angles(self, spec: Mapping[str, Any], stem: str, path: KeyPath) -> tuple[float, ...]:
        if f"{stem}_rad" in spec:
            return self.numbers(spec[f"{stem}_rad"], (*path, f"{stem}_rad"))
        degrees = self.numbers(spec[f"{stem}_deg"], (*path, f"{stem}_deg"))
        return tuple(math.radians(value) for value in degrees)

    def position(self, raw: object, path: KeyPath) -> Vec3:
        """Three numbers, a point of a part, or `{in: <axes>, at_m: [...]}`, in the axes of the
        file."""
        if isinstance(raw, str):
            try:
                x, y, z = (float(v) for v in self.point(raw))
            except FormulaError as error:
                raise self._formula_error(path, error) from None
            return (x, y, z)
        if isinstance(raw, dict):
            at = self.vec3(raw["at_m"], (*path, "at_m"))
            if raw["in"] == "body":
                return at
            x, y, z = (float(v) for v in self.axes_map(raw["in"]).to_body(at, unit="m"))
            return (x, y, z)
        assert isinstance(raw, list)
        return self.vec3(raw, path)

    def axes_map(self, name: str) -> AxesMap:
        if name not in self.axes:
            spec, path = self.data["axes"][name], ("axes", name)
            origin = self.vec3(spec["origin_m"], (*path, "origin_m"))
            with self.at(path):
                self.axes[name] = AxesMap(spec["forward"], spec["starboard"], spec["down"],
                                          origin, declared_at=self.site(path))
        return self.axes[name]

    def point(self, name: str) -> NDArray[np.float64]:
        """A point of a lifting part of the file, or of another file (`others`). An error of the
        core about the part (a segment along x) gets the place of the part."""
        part = parse_point(name)[0]
        if part not in self.lifting:
            found = self.others(name) if self.others is not None else None
            if found is not None:
                return found
            return point(self.lifting, name)  # the error names the part
        with self.at(("parts", part)):
            return point(self.lifting, name)

    def lookup(self, name: str) -> float:
        """One coordinate of a point, for a formula."""
        found = self.point(name)
        if found.shape != ():
            raise FormulaError(name, f"'{name}' is a point; a formula takes one coordinate of "
                               "it: add .x, .y or .z.")
        return float(found)

    # Sources

    def source(self, name: str) -> GombocSource:
        """The `.foil` source `name` of the file, read one time. `at_m` is the place of the
        origin of the `.foil` file in the axes of this file (the default is the origin)."""
        if name not in self.sources:
            spec, path = self.data["sources"][name], ("sources", name)
            origin = self.position(spec.get("at_m", default_of((*path, "at_m"), list)),
                                   (*path, "at_m"))
            file = (self.description.folder_of((*path, "file")) / spec["file"]).resolve()
            with self.at((*path, "file")):
                foil = self.reader.foil(file)
            self.sources[name] = GombocSource(name, foil, file, origin)
        return self.sources[name]

    def curve(self, name: str) -> OpenWater:
        """The open-water record of the propeller `name` from its curve table."""
        if name not in self.curves:
            spec, table = self.parts[name], self.tables[name]
            here = ("parts", name, "wake_fraction")
            wake = self.number(spec.get("wake_fraction", default_of(here, float)), here)
            record, residuals = open_water(table, self.values, wake)
            record = replace(record, declared_at=self.site(("parts", name, "curve")))
            self.curves[name] = (record, residuals, table.path)
        return self.curves[name][0]

    # Lifting parts

    def _rows(self, name: str) -> Rows:
        """The lifting part as built in the axes of the file (no flap, no frame: those come
        with the part of the vessel), with the place of its rows as written. A symmetric foil
        gets its port half. The part must give its `upper` side (a foil: `up` by default). A
        part from a `.foil` source gets its distance to the source (`imported`)."""
        spec, path = self.parts[name], ("parts", name)
        if "from" in spec and "solid" in spec["from"]:
            built = self.step_part(name)
            assert isinstance(built, Foil | Strut)  # the key table: a foil or a strut
            return Rows(built, 0, len(built.sections))
        if "from" in spec:
            return self._gomboc(name)
        table = self.tables[name]
        rows = sections_of_table(table, self.values, table.path.parent, airfoils=self.airfoils)
        kind = Foil if spec["kind"] == "foil" else Strut
        site = self.site(path)
        with self.at(path):
            built = kind(name, rows, declared_at=site)
        if spec.get("symmetric", False):
            try:
                sections = symmetric(rows)
            except InvalidGeometry as error:
                row = error.data["row"]
                assert isinstance(row, int)
                placed_in_table(error, table, row, "le_y_m")
                raise
            with self.at(path):
                built = kind(name, sections, declared_at=site)
        self._check_upper(name, built, len(built.sections) - len(rows))
        return Rows(built, len(built.sections) - len(rows), len(rows))

    def _gomboc(self, name: str) -> Rows:
        """A lifting part from a `.foil` source (`hydrosandbox.craft.sources`), then its
        distance to the source, after the check of its upper side."""
        spec, path = self.parts[name], ("parts", name)
        source = self.source(spec["from"]["source"])
        given = spec["from"]
        incidence = default_of((*path, "from", "incidence_rad"), float)
        if "incidence_rad" in given:
            incidence = self.number(given["incidence_rad"], (*path, "from", "incidence_rad"))
        elif "incidence_deg" in given:
            incidence = math.radians(self.number(given["incidence_deg"],
                                                 (*path, "from", "incidence_deg")))
        kind = Foil if spec["kind"] == "foil" else Strut
        if not self.tables[name].rows:
            # A table with no row: the error of the core for a part with no section, at the
            # part, as for a table of typed stations.
            with self.at(path):
                kind(name, (), declared_at=self.site(path))
        try:
            made = sections_of_gomboc(source, self.tables[name], self.values, name=name,
                                      is_symmetric=bool(spec.get("symmetric", False)),
                                      airfoils=self.airfoils, incidence_rad=incidence)
        except LooksLikeDegrees as error:
            if error.data.get("name") != "incidence_rad" or "file" in error.data:
                raise
            raise self._incidence_error(name, error) from None
        with self.at(path):
            built = kind(name, made.sections, declared_at=self.site(path))
        self._check_upper(name, built, len(built.sections) - made.rows)
        with self.at(path):
            self.imported[name] = (made, self._distance(name, made, built))
        return Rows(built, len(built.sections) - made.rows, made.rows)

    def _distance(self, name: str, made: GombocPart,
                  built: Foil | Strut) -> PartDeviation | Waiting | None:
        """The distance of the part to its source (`hydrosandbox.craft.steps.gomboc_distance`,
        with the `.foil` file that this load read): None when no segment is measured; a
        `Waiting` (named as written, at the `file` key of its source) when the result is not in
        the store and is not computed."""
        if not made.kept.any():
            return None
        job = gomboc_job(made, built)
        key = gomboc_key(job)
        found = kept(self.store, "gomboc_distance", key, job, compute=self.compute,
                     foil=made.source.foil)
        if found is None:
            path: KeyPath = ("sources", made.source.name, "file")
            origin = self.description.origin(path)
            place = {"file": origin.file, "line": origin.line, "column": origin.column,
                     "path": list(path)}
            return Waiting("gomboc_distance", key, name, MappingProxyType(job),
                           MappingProxyType(place))
        return deviation_of(found[1])

    def _incidence_error(self, name: str, error: LooksLikeDegrees) -> LooksLikeDegrees:
        """An incidence that the angle check of the core refuses, placed at its key. A value of
        `incidence_deg` gets a message for degrees."""
        given = self.parts[name]["from"]
        key = "incidence_rad" if "incidence_rad" in given else "incidence_deg"
        path = ("parts", name, "from", key)
        if key == "incidence_deg":
            error.message = (f"Gomboc surface {name!r}: incidence_deg={given[key]} is too large "
                             "for an incidence in degrees. Check the value: this key takes "
                             "degrees.")
        placed(error, self.description.origin(path), path=list(path))
        return error

    def _check_upper(self, name: str, built: Foil | Strut, first: int) -> None:
        """The station rule of the core on the part, and its `upper` side (a foil: `up` by
        default). The rule runs on each part, also with no `upper`: two rows at one leading
        edge, a segment along x and a bend are refused here (`_station_error`). `first` is the
        section of the first row as written."""
        spec = self.parts[name]
        try:
            given = upper_side(built)
        except HsError as error:
            raise self._station_error(name, built, first, error) from None
        wanted = spec.get("upper", "up" if spec["kind"] == "foil" else None)
        if wanted is not None and given != wanted:
            raise self._upper_error(name, wanted, given, "upper" not in spec)

    def _station_error(self, name: str, built: Foil | Strut, first: int,
                       error: HsError) -> HsError:
        """Place an error of the station rule: at the row of the table when the core names a
        segment (the row of its second station) or a section, else at the part. On the port
        half of a symmetric foil (`first` > 0) the row is that of the mirror image."""
        if "file" in error.data:
            return error
        segment, section = error.data.get("segment"), error.data.get("section")
        count = len(built.sections)
        index: int | None = None
        if isinstance(segment, int):
            index = segment + 1 if segment >= first else count - 1 - segment
        elif isinstance(section, int):
            index = section if section >= first else count - 1 - section
        table = self.tables.get(name)
        if index is not None and table is not None and 0 < index - first + 1 <= len(table.rows):
            return placed_in_table(error, table, index - first + 1, None)
        path = ("parts", name)
        return placed(error, self.description.origin(path), path=list(path))

    def _upper_error(self, name: str, wanted: str, given: str, default: bool) -> InvalidGeometry:
        path = ("parts", name)
        why = " (the default of a foil)" if default else ""
        table = self.tables[name].path.name
        error = InvalidGeometry(
            f"the {self.parts[name]['kind']} `{name}`: the order of its rows gives the upper "
            f"side {given}, and its upper side is {wanted}{why}. The upper side is c x m: list a "
            f"foil from port to starboard to have its upper side up. To keep {wanted}, reverse "
            f"the order of the rows of {table}; or write `upper: {given}`. The loader never "
            "reorders rows.", data={"kind": "UpperSide", "upper": wanted, "rows_give": given})
        placed(error, self.description.origin(path), path=list(path))
        return error

    # STEP sources

    def step_part(self, name: str) -> Foil | Strut | Pod:
        """The part `name` cut from its solid (no flap, frame `body`), in the axes of the file.
        The first part of a source that is asked for cuts all parts of that source."""
        return self._step_cut(self.parts[name]["from"]["source"], name).parts[name]

    def step_source(self, name: str) -> StepSource:
        """The STEP source `name` of the file: its full path, its unit and its axes map, with
        the origin in the unit of the file."""
        spec, path = self.data["sources"][name], ("sources", name)
        unit = spec["unit"]
        axes = self.file_axes(spec["axes"], unit, (*path, "axes"))
        file = (self.description.folder_of((*path, "file")) / spec["file"]).resolve()
        return StepSource(name, file, unit, axes)

    def file_axes(self, raw: str | Mapping[str, Any], unit: str, here: KeyPath) -> AxesMap:
        """The axes map of a file of another tool (a STEP source, a reference), with the origin
        in the unit of the file. `raw` is the name of an axes map (`body`: the axes of this
        file) or the map, at the key `here`."""
        if isinstance(raw, str):
            given = AxesMap("+x", "+y", "+z", (0.0, 0.0, 0.0), declared_at=self.site(here)) if (
                raw == "body") else self.axes_map(raw)
            words, origin = (given.forward, given.starboard, given.down), given.origin
        else:
            words = (raw["forward"], raw["starboard"], raw["down"])
            origin = self.vec3(raw["origin_m"], (*here, "origin_m"))
        scale = UNITS[unit]
        with self.at(here):
            return AxesMap(*words, (origin[0] / scale, origin[1] / scale, origin[2] / scale),
                           declared_at=self.site(here))

    def _step_cut(self, source: str, name: str) -> StepCut:
        """The cut of all parts of the STEP source `source`, made one time
        (`hydrosandbox.craft.steps.step_cut`). `name` is the part that asks for it. A cut that
        is not in the store and is not computed raises `NeedsKept` at the source."""
        if source in self.steps:
            return self.steps[source]
        items = [self._step_item(each) for each, spec in self.parts.items()
                 if "solid" in spec.get("from", {}) and spec["from"]["source"] == source]
        try:
            step = self.step_source(source)
            job = step_job(step, items, self.site(("sources", source)))
            key = step_key(job)
            if job["source"]["sha256"] is None:  # no file: the error of the file, at once
                found = run("step_cut", job)
            else:
                found = kept(self.store, "step_cut", key, job, compute=self.compute)
            if found is not None:
                self.steps[source] = cut_of(found[1], job, step, items)
        except HsError as error:
            raise self._cut_error(error, source) from None
        if found is None:
            raise self._needs_cut(source, name, step, key, job)
        return self.steps[source]

    def _needs_cut(self, source: str, name: str, step: StepSource, key: str,
                   job: dict[str, Any]) -> NeedsKept:
        """The error of a cut that is not in the store, at the source key."""
        error = NeedsKept(
            f"the part `{name}` is cut from a solid of the STEP source `{source}` "
            f"({step.path.name}), and the store has no cut of it. Run the step `step_cut` first "
            "(hs.craft.steps.run with the job of this error), put its result in the store, then "
            "load again.", data={"kind": "step_cut", "key": key, "job": job})
        path: KeyPath = ("sources", source)
        placed(error, self.description.origin(path), path=list(path))
        return error

    def _step_item(self, name: str) -> LiftingBinding | PodBinding:
        """The binding of the part `name`: its solid row, the stations of its table, and for a
        foil or a strut `lateral` and `upper`."""
        spec, path = self.parts[name], ("parts", name)
        at, given = (*path, "from", "solid"), spec["from"]["solid"]
        low = self.vec3(given["bbox_min_m"], (*at, "bbox_min_m"))
        high = self.vec3(given["bbox_max_m"], (*at, "bbox_max_m"))
        volume = self.number(given["volume_m3"], (*at, "volume_m3"))
        faces = self.number(given["faces"], (*at, "faces"))
        if not faces.is_integer():
            raise self.error("WrongKind", (*at, "faces"), f"the formula gives {faces:g}: give "
                             "a whole number, the face count of `hs cad solids`.")
        with self.at(at):
            row = SolidInfo(0, low, high, volume, round(faces), declared_at=self.site(at))
        table = self.tables[name]
        stations = tuple(cell_value(table, k, "station_m", self.values)
                         for k in range(1, len(table.rows) + 1))
        site = self.site(path)
        with self.at((*path, "stations")):
            if spec["kind"] == "pod":
                return PodBinding(name, row, stations, declared_at=site)
            lateral, upper = spec["lateral"], spec["upper"]
            if UPPER_AXES[upper] != RULE_UPPER[lateral]:
                raise self._step_upper_error(name, lateral, upper)
            return LiftingBinding(name, spec["kind"], row, stations, lateral, UPPER_AXES[upper],
                                  declared_at=site)

    def _step_upper_error(self, name: str, lateral: str, upper: str) -> InvalidGeometry:
        """`upper` is not the upper side that the station rule gives to stations along
        `lateral`: `(-X) x lateral`."""
        words = {axis: word for word, axis in UPPER_AXES.items()}
        given = words[RULE_UPPER[lateral]]
        needed = {axis: along for along, axis in RULE_UPPER.items()}[UPPER_AXES[upper]]
        how = (" (each value with the other sign, in increasing order)"
               if needed[1] == lateral[1] else "")
        path = ("parts", name, "upper")
        error = InvalidGeometry(
            f"the {self.parts[name]['kind']} `{name}`: its stations go along {lateral}, and the "
            f"station rule gives the upper side {given} ((-X) x lateral), not {upper}. Write "
            f"`upper: {given}`; or, to keep `upper: {upper}`, write `lateral: {needed}` and give "
            f"the stations along {needed}{how}. The loader never reorders stations.",
            data={"kind": "UpperSide", "upper": upper, "rows_give": given})
        placed(error, self.description.origin(path), path=list(path))
        return error

    def _cut_error(self, error: HsError, source: str) -> HsError:
        """Place an error of the cut of `source`: a solid that is not in the file at the
        `solid` key of its part, an error at a station at the row of the station, another error
        of a part at the part, an error of the file at the source (its unit or its file)."""
        if isinstance(error, InvalidCraft) or "line" in error.data:
            return error
        part, station = error.data.get("part"), error.data.get("station")
        if part in self.parts and error.data.get("solid") is True:
            path: KeyPath = ("parts", str(part), "from", "solid")
        elif part in self.parts and isinstance(station, int) and str(part) in self.tables:
            return placed_in_table(error, self.tables[str(part)], station + 1, "station_m")
        elif part in self.parts:
            path = ("parts", str(part))
        elif "file_unit" in error.data or "file_units" in error.data:
            path = ("sources", source, "unit")
        else:
            path = ("sources", source, "file")
        return placed(error, self.description.origin(path), path=list(path))
