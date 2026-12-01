"""Build a craft: from the files of a craft to the vessel of the core (design 13).

`load(path, texts, store, costly)` reads the top file and its includes, then works in two
passes. `texts` maps a file (a YAML file or a table) to its text: the loader takes that text in
place of the file on the disk (`hydrosandbox.craft.result.read`).

1. The text (`hydrosandbox.craft.result.read`): the pieces of `use` are read, and all errors of
   the text of the top file and of the pieces come in one `InvalidCraft`.
2. The geometry. The objects of the core: servos and shafts, the lifting parts (a part is made
   when a point asks for it), the frames, the other parts, the body, the vessel. The first error
   is raised alone: an error of the core keeps its class and gets the place in the file
   (`file`, `line`, and `row`, `column_name` and `path` for a table) in its data and at the start
   of its message. A formula error or a loop of points raises `InvalidCraft` with its place.

A part from a `.foil` source, a part cut from a solid of a STEP source and the curve of a
propeller are read by `hydrosandbox.craft.sources`. The import report (`Craft.import_report`)
holds one `SourceFile` for each source file that a part reads (its path relative to the folder
of the top file, its SHA-256), one `PartDeviation` for each copy of each foil and strut from a
source (measured in the axes of its file, with the name and the identity of the part of the
vessel), and a note for each row with a replaced cell, for each curve and for each copy of a pod
cut from a solid (no distance is measured). `Craft.binding` is the CAD binding of the craft
when it has one STEP source.

The distance of a part from a `.foil` source to its source and the cut of a STEP source are
costly steps (`hydrosandbox.craft.steps`). `store` (a `hydrosandbox.store.Store`) keeps their
results. With `costly="compute"` (the default) each step that the store does not have runs in
the call, and its result goes in the store: with no store, the load is the load of before the
store. With `costly="kept"` no step runs: a cut that the store does not have raises `NeedsKept`
(the craft needs it), and a distance that the store does not have waits (`Craft.waiting`; the
craft has no import report until `measure` puts the distances in).

The `references` key of the top file gives `Craft.references` (`hs.reference.ReferenceSpec`):
the files to measure the built craft against and to list. The build does not open them, and
the vessel does not depend on them.

The `mesh` key of the top file gives `Craft.plan`: `hs.MeshPlan.for_vessel` with `dt_s`,
`reference_speed_ms` and `speed_range_ms`, then the fields of `mesh.parts.<part>` (final names)
replace those of the plan of that part. `Craft.write` and the other outputs are in
`hydrosandbox.craft.output`.

Each file (the top file, each piece) is read in its own axes (`hydrosandbox.craft.scope`):
body axes for the top file, the axes of the piece for a piece. The parts, pods, propellers and
all other positions are in the axes of the file at zero joint angles. A frame is the one
exception for three numbers: its `at_m` as three numbers is in its parent frame, as `FrameTree`
takes it (under `body` of a piece: from the origin of the piece); as a point or `{in, at_m}` it
is a place in the axes of the file. A frame with no joint is fixed, with no rotation (ruling
V9). Each copy of a piece is then moved to body axes (`hydrosandbox.craft.place.Move`): the core
gets body axes at zero joint angles.

The fields of the vessel: the body; the foils, struts and pods; the servos; the shafts; then the
propellers, point masses and radars. In each group: the things of the top file in the order of
the file, then those of each copy of each piece (in the order of `use`; the starboard copy, then
the port copy). Each field has the final name of its part.

Each error that `load` raises has the attribute `text`: the `Text` of the read (the error of a
top file that cannot be read has none: `text` is None).
"""

from __future__ import annotations

import math
import os
import shlex
from collections import namedtuple
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field, replace
from pathlib import Path
from types import MappingProxyType
from typing import Any, Literal, Self

import numpy as np
from numpy.typing import NDArray

from hydrosandbox._checks import refused
from hydrosandbox._site import caller_site
from hydrosandbox.cad import AxesMap, Binding
from hydrosandbox.craft import output
from hydrosandbox.craft.files import Description, KeyPath, Origin, Override, Table
from hydrosandbox.craft.formula import FormulaError, Values
from hydrosandbox.craft.keys import default_of
from hydrosandbox.craft.place import Copy, Move, PlacedCraft, Placement
from hydrosandbox.craft.result import Made, Text, made_by, read_placed
from hydrosandbox.craft.scope import FileScope
from hydrosandbox.craft.sources import Replaced, StepCut
from hydrosandbox.craft.steps import Waiting, deviation_of, kept
from hydrosandbox.craft.text import LIFTING, cell_value, named, parse_point, placed_in_table
from hydrosandbox.craft.text import placed as placed_error
from hydrosandbox.definition.airfoil import Airfoil
from hydrosandbox.definition.frames import FrameTree
from hydrosandbox.definition.parts import (
    Flap,
    Foil,
    HeightRadar,
    Part,
    Pod,
    PointMass,
    Propeller,
    RigidBody,
    Servo,
    Shaft,
    Strut,
)
from hydrosandbox.definition.reflection import reflected_axis
from hydrosandbox.definition.vessel import Vessel
from hydrosandbox.errors import HsError, InvalidCraft, InvalidGeometry
from hydrosandbox.handles import BODY, Frame
from hydrosandbox.mesh.import_report import ImportReport, PartDeviation, SourceFile
from hydrosandbox.mesh.plan import MeshPlan, PartPlan
from hydrosandbox.mesh.stations import CHORD_POINTS, station_points
from hydrosandbox.project.document import identity, to_document
from hydrosandbox.project.typegen import retyped
from hydrosandbox.reference import ReferenceSpec
from hydrosandbox.store import Store

__all__ = ["Craft", "load", "load_typed", "measure", "points"]

COSTLY = ("compute", "kept")
"""The values of `costly` of `load`."""

Vec3 = tuple[float, float, float]
_ORIGIN: Vec3 = (0.0, 0.0, 0.0)


@dataclass(frozen=True)
class Craft:
    """A craft loaded from its files (`load`).

    - `vessel`: the vessel of the core.
    - `import_report`: the source files that the parts read, the distance of each part from a
      `.foil` source to its source, and the notes; None when no part reads a source file (a
      `from` or a `curve`), and None while a distance waits (`waiting`).
    - `plan`: the mesh plan of the `mesh` key (module docstring); None with no `mesh` key.
    - `binding`: the CAD binding (`hs.cad.Binding`) when the craft cuts parts from exactly one
      STEP source, else None. Its file has its path from the folder of the top file. Its parts
      are in the axes of the file that declares the source (a piece: the axes of the piece),
      with their names as written and the frame `body`: the build places each copy of a piece
      and gives the frame. With two or more STEP sources the bindings are not kept: the import
      report has the file and the distance of each part.
    - `description`: the merged top file as plain data, with the values of the whole craft
      (those of the pieces included). The other keys of a piece stay in the piece.
    - `top`: the top file.
    - `origins`: the place of each value of `description` (read-only).
    - `pieces`: the description of each placed piece (its file after its includes), by the
      name of its `use` entry, in the order of `use`.
    - `overrides`: the values of an included file (or of a piece) that a later file replaced or
      removed. The overrides of the includes of a piece are in its description.
    - `text`: the text pass of the read (`hydrosandbox.craft.result.Text`): the spans and the
      origin of each value.
    - `names`: the key that makes each final name of a part, a servo and a shaft (the names of
      the vessel, the rigid body aside), as `rudder_port` (`hydrosandbox.craft.result.Made`).
    - `frame_names`: the key that makes each final name of a frame. A frame has a name of its
      own: a frame and a servo can have one name (`rake_stbd`). The frame tree is
      `vessel.frames`.
    - `waiting`: the measures that wait (`load` with `costly="kept"`): one `Waiting` for each
      part from a `.foil` source whose distance to its source is not in the store, in the order
      of the import report. While a measure waits there is no import report, so the gate
      `source_position` is not there: the gates of the craft are not complete. `measure` puts
      the distances in: the tuple of a load also holds the rows of the report that the
      distances complete (a craft made by `dataclasses.replace` keeps them with the tuple).
    - `references`: the references of the `references` key, in the order of the file
      (`hs.reference.ReferenceSpec`). The vessel does not depend on them.
    - `axes`: the axes maps of the `axes` key of the top file, by name, in the order of the
      file, with the origin in metres as the file gives it (`AxesMap.in_unit` gives it in the
      unit of a file). Read-only. The vessel does not depend on them. Each map is checked, also
      a map that nothing uses: the text pass refuses a map that is not a rotation (with the
      other errors of the text), and the load makes each map, so an `origin_m` that cannot be
      computed stops the load with a placed error.
    - `placements`: where the top file places each piece (`hydrosandbox.craft.place.Placement`:
      the offset, the frame, the mirror and the final names of each thing), by the name of its
      `use` entry, in the order of `use`. Empty for a craft with no piece. Read-only. The load
      computes the `at_m` of each piece, also of a piece with no frame and no part: an `at_m`
      that cannot be computed stops the load. The side check of a mirrored piece (y > 0) is
      only for a piece with a frame or a part, as before.
    - `_points`: the named points of the lifting parts that `points` gives, made by the load.
    """

    vessel: Vessel[Any]
    import_report: ImportReport | None
    plan: MeshPlan | None
    binding: Binding | None
    description: dict[str, Any]
    top: Path
    origins: Mapping[KeyPath, Origin] = field(repr=False)
    pieces: Mapping[str, Description] = field(repr=False)
    text: Text = field(repr=False)
    names: Mapping[str, Made] = field(repr=False)
    frame_names: Mapping[str, Made] = field(repr=False)
    overrides: tuple[Override, ...] = ()
    waiting: tuple[Waiting, ...] = ()
    references: tuple[ReferenceSpec, ...] = ()
    axes: Mapping[str, AxesMap] = field(default_factory=lambda: MappingProxyType({}),
                                        repr=False)
    placements: Mapping[str, Placement] = field(default_factory=lambda: MappingProxyType({}),
                                                repr=False)
    _points: Mapping[str, NDArray[np.float64]] = field(
        default_factory=lambda: MappingProxyType({}), repr=False, compare=False)

    def origin(self, path: KeyPath) -> Origin:
        """The place where the value at `path` was set, as `("parts", "rudder")`. Raises
        `KeyError` if there is no value."""
        try:
            return self.origins[path]
        except KeyError:
            raise KeyError(f"no value at {path!r} in the description of {self.top}") from None

    def write(self) -> Path:
        """Write `build/<stem of the top file>/` next to the top file and return it
        (`hydrosandbox.craft.output.write`): `vessel.json`, `import_report.json` and
        `cad_binding.json` when the craft has them, `mesh_plan.json` with a `mesh` key (the
        folder is then a project folder), `merged.yaml`. A file of an earlier write that no
        longer applies is removed. A craft whose measures wait (`waiting`) is refused: its
        project would have no import report."""
        if self.waiting:
            raise HsError(f"the craft {self.top} has {len(self.waiting)} measure(s) that wait "
                          f"({', '.join(w.part for w in self.waiting)}): call "
                          "hs.craft.measure(craft, store) before write, or load with "
                          "costly=\"compute\".", data={"waiting": [w.part for w in self.waiting]})
        return output.write(self)

    def changed_sources(self) -> tuple[str, ...]:
        """The source files (paths from the folder of the top file) whose SHA-256 is not the one
        in `build/<stem>/import_report.json`; `()` when that file does not exist."""
        return output.changed_sources(self)


def load(path: str | Path, texts: Mapping[Path, str] | None = None, store: Store | None = None,
         costly: Literal["compute", "kept"] = "compute") -> Craft:
    """Load a craft from its top file: read (`hydrosandbox.craft.result.read`, with `texts` in
    place of the files on the disk), check, build (module docstring).

    `store` keeps the results of the costly steps (`hydrosandbox.craft.steps`). `costly`:
    `"compute"` runs each step that `store` does not have (with no store: each step);
    `"kept"` runs none: a distance to a `.foil` source waits (`Craft.waiting`, no import
    report), and a cut of a STEP solid raises `NeedsKept`.

    Raises `InvalidCraft` with all errors of the text, or the first error of the geometry. The
    error has the attribute `text`, the `Text` of the read.
    """
    if costly not in COSTLY:
        raise refused("hs.craft.load", f"costly={costly!r} is not one of "
                      f"{', '.join(map(repr, COSTLY))}", caller_site(), field="costly")
    text, craft = read_placed(path, texts)
    if craft is None or text.errors:
        error = InvalidCraft.from_errors(list(text.errors))
        error.text = text
        raise error
    try:
        build = _Build(craft, store, compute=costly == "compute")
        vessel = build.vessel()
        names, frame_names = made_by(craft)
        pending = build.import_report(vessel)
        waiting = _Measures(pending) if pending is not None and pending.waiting() else ()
        report = None if pending is None or waiting else pending.report(vessel, {})
        return Craft(vessel, report, build.plan(vessel), build.binding(),
                     craft.description.data, text.top,
                     MappingProxyType(dict(craft.description.origins)), text.pieces, text,
                     MappingProxyType(names), MappingProxyType(frame_names),
                     craft.description.overrides, waiting, build.references(),
                     build.axes(), build.placements(craft, names, frame_names),
                     build.points(vessel))
    except HsError as error:
        error.text = text
        raise


def points(craft: Craft) -> Mapping[str, NDArray[np.float64]]:
    """The named points of each lifting part of `craft`, by its final name: `<part>.first.le`,
    `.first.te`, `.first.qc`, `.last.le`, `.last.te` and `.last.qc`, in body axes, metres, at
    zero joint angles. Read-only.

    Each point is the point that a formula with that name in the top file gives: the load
    finds it with the lookup of the formulas (`first` and `last` are the rows as written). On a
    symmetric foil `first` is the first row as written (the centre section); on the reflected
    copy of a mirrored piece it is the reflected place of the first row of the piece.
    """
    return craft._points


def measure(craft: Craft, store: Store) -> Craft:
    """The craft with its import report: each waiting distance (`Craft.waiting`) from `store`,
    or measured here (`hydrosandbox.craft.steps.run`, which reads the source file from the
    disk) and put in `store`. The two copies of a mirrored piece share one measure. The report
    is the one that `load` with `costly="compute"` gives. A craft with nothing waiting is given
    back as it is.

    An error of a step (a source file that was deleted, or that changed since the craft was
    loaded: load the craft again) is placed at the `file` key of the source (`Waiting.place`):
    `file`, `line`, `column` and `path` in its data; `source_file` is the path of the source
    file; `text` is the `Text` of the craft. Waiting measures that do not come from `load`
    raise `HsError`."""
    if not craft.waiting:
        return craft
    if not isinstance(craft.waiting, _Measures):
        raise HsError("the waiting measures of this craft do not come from hs.craft.load: the "
                      "rows of the import report are not known. Load the craft again.",
                      data={"waiting": [item.part for item in craft.waiting]})
    results: dict[str, PartDeviation] = {}
    for item in craft.waiting:
        if item.key in results:
            continue
        try:
            found = kept(store, item.kind, item.key, item.job, compute=True)
        except HsError as error:
            place = item.place
            error.data.setdefault("source_file", item.job["source"]["path"])
            placed_error(error, Origin(place["file"], place["line"], place["column"]),
                         path=list(place["path"]))
            error.text = craft.text
            raise
        assert found is not None  # computed on a miss
        results[item.key] = deviation_of(found[1])
    return replace(craft, import_report=craft.waiting.report.report(craft.vessel, results),
                   waiting=())


class _Measures(tuple[Waiting, ...]):
    """The waiting measures of a load (`Craft.waiting`), with the rows of the import report
    that they complete (`report`). The rows go with the tuple: a craft made by
    `dataclasses.replace` keeps both, or (`waiting=()`) neither."""

    report: _PendingReport

    def __new__(cls, report: _PendingReport) -> Self:
        made = super().__new__(cls, report.waiting())
        made.report = report
        return made


@dataclass(frozen=True)
class _PendingReport:
    """The import report of a craft before its distances are all known: the source files, one
    row for each measured part (a `PartDeviation`, or the `Waiting` of its distance), the notes
    and the place of the report. `report` puts the distances in."""

    sources: tuple[SourceFile, ...]
    rows: tuple[PartDeviation | Waiting, ...]
    notes: tuple[str, ...]
    declared_at: str

    def waiting(self) -> tuple[Waiting, ...]:
        """The rows that wait, in the order of the report."""
        return tuple(row for row in self.rows if isinstance(row, Waiting))

    def report(self, vessel: Vessel[Any], results: Mapping[str, PartDeviation]) -> ImportReport:
        """The import report, with the distance of each waiting row from `results` (by its key):
        named for its part of `vessel`, with the identity and the place of that part."""
        rows: list[PartDeviation] = []
        for row in self.rows:
            if isinstance(row, Waiting):
                part = getattr(vessel.parts, row.part)
                row = replace(results[row.key], part=row.part,
                              part_id=identity(to_document(part)), declared_at=part.declared_at)
            rows.append(row)
        return ImportReport("craft", self.sources, tuple(rows), self.notes,
                            declared_at=self.declared_at)


def load_typed[P: tuple[Any, ...]](path: str | Path, parts_class: type[P]) -> Vessel[P]:
    """The vessel of the craft of the top file `path`, with its parts as an instance of
    `parts_class`: the class of the module that `hs project types <top file>` writes. As
    `hydrosandbox.project.typegen.load_typed`: a field or a type that differs raises
    `InvalidDefinition` with the command that makes the class again."""
    top = Path(path)
    return retyped(load(top).vessel, parts_class, where=f"craft {top}", place={"file": str(top)},
                   command=f"hs project types {shlex.quote(str(top))}")


# The geometry


class _Build:
    """The geometry pass. Each method makes objects of the core from a checked craft."""

    def __init__(self, craft: PlacedCraft, store: Store | None, *, compute: bool) -> None:
        self.reader = craft.reader
        airfoils: dict[str, Airfoil] = {}
        # The values read their points in the top file: body axes, final names.
        values = Values(named(craft.description.data, "values"),
                        lambda name: self.top.lookup(name))
        self.top = FileScope(craft.description, craft.tables, values, airfoils, self.piece_point,
                             store=store, compute=compute, reader=self.reader)
        self.copies: list[tuple[FileScope, Copy]] = [(self.top, Copy())]
        for piece in craft.pieces:
            file = FileScope(piece.description, piece.tables, values, airfoils, store=store,
                             compute=compute, reader=self.reader)
            self.copies += [(file, copy) for copy in piece.copies]
        self.owners: dict[tuple[str, str], tuple[FileScope, Copy, str]] = {
            (kind, copy.name(name)): (file, copy, name) for file, copy in self.copies
            for kind in ("frames", "parts") for name in named(file.data, kind)}
        self.servos: dict[str, Servo] = {}
        self.shafts: dict[str, Shaft] = {}
        self.frames = FrameTree()
        self.handles: dict[str, Frame] = {"body": BODY}
        self.places: dict[str, Vec3] = {"body": _ORIGIN}
        self.making: list[str] = []
        self.offsets: dict[str, Vec3] = {}
        self.placing: list[str] = []

    @staticmethod
    def ref(file: FileScope, copy: Copy, kind: str, written: str) -> str:
        """The final name of a frame, a servo or a shaft that `file` names. `body` is the frame
        of the placement. A servo or a shaft of the top file keeps its name."""
        if kind == "frames":
            return copy.frame if written == "body" else copy.name(written)
        return copy.name(written) if written in named(file.data, kind) else written

    # The placement

    def move(self, copy: Copy) -> Move:
        """The move of a copy to body axes (`offset`). A mirrored piece is placed on the
        starboard side: its offset must have y > 0. The check is here, so a mirrored piece with
        no point (no frame and no part) can have any offset."""
        use = copy.use
        if use is None:
            return Move()
        offset = self.offset(use)
        if copy.side is not None and not offset[1] > 0.0:
            raise self.side_error(self.top, ("use", use, "at_m"), f"the piece `{use}` is placed "
                                  f"with `mirror: true` at y = {offset[1]:g} m. A mirrored piece "
                                  "is placed on the starboard side: give `at_m` a y > 0; the "
                                  "loader makes the port copy.")
        return Move(offset, copy.reflected)

    def offset(self, use: str) -> Vec3:
        """The origin of the piece `use` in body axes (`use.<use>.at_m`), computed one time.
        The place of a piece is in body axes: it can read values and points of the craft, but
        not a point of the same piece."""
        if use not in self.offsets:
            if use in self.placing:
                raise FormulaError(use, f"the piece `{use}` is placed by a point of itself: the "
                                   "point needs the place of the piece. Give `at_m` with "
                                   "numbers, values or points of other parts.", (use, use))
            path = ("use", use, "at_m")
            self.placing.append(use)
            try:
                self.offsets[use] = self.top.position(self.top.data["use"][use]["at_m"], path)
            finally:
                self.placing.pop()
        return self.offsets[use]

    def placements(self, craft: PlacedCraft, names: Mapping[str, Made],
                   frame_names: Mapping[str, Made]) -> Mapping[str, Placement]:
        """The placement of each piece (`Craft.placements`). The offset is the one of `move`
        (`offset`), with no side check: a piece whose things did not ask for it gets it here.
        `written` comes from `names` and `frame_names` (`made_by`), the frames first, then the
        servos, the shafts and the parts; each final name is `Copy.name` of a copy."""
        found: dict[str, Placement] = {}
        for piece in craft.pieces:
            offset = self.offset(piece.use)
            sides = tuple(copy.side for copy in piece.copies if copy.side is not None)
            written = dict.fromkeys(str(made.key[1]) for made in (*frame_names.values(),
                                                                   *names.values())
                                    if made.piece == piece.use)
            found[piece.use] = Placement(
                piece.use, piece.description.top, offset, piece.copies[0].frame, bool(sides),
                sides, MappingProxyType({name: tuple(copy.name(name) for copy in piece.copies)
                                         for name in written}))
        return MappingProxyType(found)

    def piece_point(self, name: str) -> NDArray[np.float64] | None:
        """A point of a part of a piece, by its final name, in body axes; None if no piece has
        the part. On the reflected copy, `first`, `last` and `at(eta)` name the reflected place
        of the rows as written."""
        part, _, _, _, axis = parse_point(name)
        owner = self.owners.get(("parts", part))
        if owner is None or owner[1].use is None:
            return None
        file, copy, written = owner
        if written not in file.lifting:
            return None  # the error of the top file names the final name
        text = name.strip()
        if axis is not None:
            text = text[: text.rfind(".")]
        place = self.move(copy).point(file.point(written + text[len(part):]))
        return np.array(place if axis is None else place["xyz".index(axis)])

    def axes(self) -> Mapping[str, AxesMap]:
        """The axes maps of the top file (`Craft.axes`), origin in metres."""
        return MappingProxyType({name: self.top.axes_map(name)
                                 for name in named(self.top.data, "axes")})

    def points(self, vessel: Vessel[Any]) -> Mapping[str, NDArray[np.float64]]:
        """The points of `hs.craft.points`: each by the lookup of a formula of the top file
        (`FileScope.point`, which asks `piece_point` for a part of a piece)."""
        found: dict[str, NDArray[np.float64]] = {}
        for part in vessel.lifting_parts():
            for place in ("first", "last"):
                for edge in CHORD_POINTS:
                    name = f"{part.name}.{place}.{edge}"
                    value = np.array(self.top.point(name), dtype=np.float64)
                    value.setflags(write=False)
                    found[name] = value
        return MappingProxyType(found)

    def side_error(self, file: FileScope, path: KeyPath, message: str) -> InvalidGeometry:
        error = InvalidGeometry(message, data={"kind": "MirrorSide"})
        placed_error(error, file.description.origin(path), path=list(path))
        return error

    def starboard(self, file: FileScope, copy: Copy, written: str, places: Iterable[float]) -> None:
        """The starboard copy of a mirrored piece has no point at `y <= 0`. `places` are the y
        of the points that are checked: the leading and the trailing edge of each station, the
        nose of a pod less its largest radius, the position of another part."""
        if copy.side != "stbd":
            return
        low = min(places)
        if low > 0.0:
            return
        raise self.side_error(file, ("parts", written), f"the part `{written}` of the piece "
                              f"`{copy.use}` (placed as {copy.name(written)}) has a point at "
                              f"y = {low:g} m. A piece placed with `mirror: true` stays on the "
                              "starboard side (y > 0): its port copy is its mirror image in the "
                              "centre plane. Place the piece further to starboard, or make the "
                              "part shorter.")

    # Servos, shafts, frames

    def make_servos(self) -> None:
        for file, copy in self.copies:
            for name, spec in named(file.data, "servos").items():
                path, final = ("servos", name), copy.name(name)
                time_constant = file.number(spec["time_constant_s"], (*path, "time_constant_s"))
                low, high = file.angles(spec, "limits", path)
                with file.at(path):
                    self.servos[final] = Servo(final, time_constant, (low, high),
                                               declared_at=file.site(path))
        for file, copy in self.copies:
            for name, spec in named(file.data, "shafts").items():
                path, final = ("shafts", name), copy.name(name)
                time_constant = file.number(spec["time_constant_s"], (*path, "time_constant_s"))
                low, high = file.numbers(spec["limits_revps"], (*path, "limits_revps"))
                with file.at(path):
                    self.shafts[final] = Shaft(final, time_constant, (low, high),
                                               declared_at=file.site(path))

    def make_frames(self) -> None:
        """The frames in the order of the files; a parent that is written later comes first."""
        for file, copy in self.copies:
            for name in named(file.data, "frames"):
                self.frame(copy.name(name))

    def frame(self, name: str) -> Frame:
        """Make the frame `name` (a final name), after its parent.

        The `at_m` of a frame as three numbers (or formulas) is relative to its parent frame, as
        `FrameTree` takes it; under `body` of a piece it is relative to the origin of the piece.
        As a point name (`rudder.first.le`) or `{in, at_m}`, it is a place in the axes of the
        file. The place in body axes is the place in the file, moved (`move`); the loader
        subtracts the place of the parent in body axes. At zero joint angles a frame has no
        rotation (ruling V9). The joint axis of the reflected copy is `reflected_axis`.
        """
        if name in self.handles:
            return self.handles[name]
        if name in self.making:
            raise self.frame_loop(name)
        file, copy, written = self.owners[("frames", name)]
        spec, path = file.data["frames"][written], ("frames", written)
        parent_written = spec.get("parent", default_of((*path, "parent"), str))
        parent_name = self.ref(file, copy, "frames", parent_written)
        self.making.append(name)
        try:
            parent = self.frame(parent_name)
        finally:
            self.making.pop()
        raw, move = spec["at_m"], self.move(copy)
        if isinstance(raw, list) and (copy.use is None or parent_written != "body"):
            # In its parent frame: the numbers are kept (their mirror image on the reflected
            # copy, which is a direction: at zero joint angles no frame has a rotation).
            at = move.direction(file.vec3(raw, (*path, "at_m")))
            base = self.places[parent_name]
            self.places[name] = (base[0] + at[0], base[1] + at[1], base[2] + at[2])
        else:
            # A place in the axes of the file (three numbers under `body` of a piece: from the
            # origin of the piece), moved to body axes, less the place of the parent.
            local = file.vec3(raw, (*path, "at_m")) if isinstance(raw, list) else file.position(
                raw, (*path, "at_m"))
            place = move.point(local)
            base = self.places[parent_name]
            self.places[name] = place
            at = (place[0] - base[0], place[1] - base[1], place[2] - base[2])
        with file.at(path):
            joint = spec.get("joint")
            if joint is None:
                handle = self.frames.fixed(name, parent=parent, at_m=at,
                                           declared_at=file.site(path))
            else:
                axis = file.vec3(joint["axis"], (*path, "joint", "axis"))
                if copy.reflected:
                    command = joint.get("mirror_command",
                                        default_of((*path, "joint", "mirror_command"), str))
                    axis = reflected_axis(axis, antisymmetric=command == "antisymmetric")
                servo = self.servos[self.ref(file, copy, "servos", joint["servo"])]
                handle = self.frames.revolute(name, parent=parent, at_m=at, axis=axis,
                                              angle=servo.angle, declared_at=file.site(path))
        self.handles[name] = handle
        return handle

    def frame_loop(self, name: str) -> InvalidCraft:
        """A piece placed on a frame of itself, or on a frame under one of its frames."""
        chain = (*self.making[self.making.index(name):], name)
        use = next(self.owners[("frames", each)][1].use for each in chain
                   if self.owners[("frames", each)][1].use is not None)
        assert use is not None  # the text pass refuses a loop of the frames of one file
        return self.top.error("Loop", ("use", use, "frame"), f"the frames are their own "
                              f"parents: {' -> '.join(chain)}. The piece `{use}` is placed on "
                              f"a frame that is in the piece or under it. Place it on another "
                              "frame, or on body.")

    # Parts

    def part(self, name: str) -> Part:
        file, copy, written = self.owners[("parts", name)]
        spec, path = file.parts[written], ("parts", written)
        kind, site = spec["kind"], file.site(path)
        written_frame = spec.get("frame", default_of((*path, "frame"), str))
        frame = self.handles[self.ref(file, copy, "frames", written_frame)]
        move = self.move(copy)
        if kind in LIFTING:
            sections = move.sections(file.lifting[written].part.sections)
            with file.at(path):
                if kind == "strut":
                    made: Foil | Strut = Strut(name, sections, frame=frame, declared_at=site)
                else:
                    made = Foil(name, sections, self.flaps(file, copy, written), frame=frame,
                                declared_at=site)
            if copy.side == "stbd":
                with file.at(path):
                    edges = (station_points(made, 0.0), station_points(made, 1.0))
                self.starboard(file, copy, written, [float(y) for e in edges for y in e[:, 1]])
            return made
        if kind == "pod":
            return self.pod(file, copy, written, frame)
        position = move.point(file.position(spec["position_m"], (*path, "position_m")))
        self.starboard(file, copy, written, [position[1]])
        if kind == "propeller":
            axis = move.direction(file.vec3(spec.get("axis", default_of((*path, "axis"), list)),
                                            (*path, "axis")))
            diameter = file.number(spec["diameter_m"], (*path, "diameter_m"))
            shaft = self.shafts[self.ref(file, copy, "shafts", spec["shaft"])]
            record = file.curve(written) if "curve" in spec else None
            with file.at(path):
                return Propeller(name, shaft.speed, diameter, position, axis, frame=frame,
                                 open_water=record, declared_at=site)
        if kind == "point_mass":
            mass = file.number(spec["mass_kg"], (*path, "mass_kg"))
            with file.at(path):
                return PointMass(name, mass, position, frame=frame, declared_at=site)
        boresight = move.direction(
            file.vec3(spec.get("boresight", default_of((*path, "boresight"), list)),
                      (*path, "boresight")))
        with file.at(path):
            return HeightRadar(name, position, boresight, frame=frame, declared_at=site)

    def flaps(self, file: FileScope, copy: Copy, written: str) -> tuple[Flap, ...]:
        """The flaps of a foil. The `eta` of a flap is given for the rows as written: on the
        reflected copy (rows reversed) it is `1 - eta`."""
        flaps: list[Flap] = []
        for flap, spec in named(file.parts[written], "flaps").items():
            path = ("parts", written, "flaps", flap)
            hinge = file.number(spec["hinge_x_over_c"], (*path, "hinge_x_over_c"))
            low, high = file.numbers(spec.get("eta", default_of((*path, "eta"), list)),
                                     (*path, "eta"))
            if copy.reflected:
                low, high = 1.0 - high, 1.0 - low
            servo = self.servos[self.ref(file, copy, "servos", spec["servo"])]
            with file.at(path):
                flaps.append(Flap(servo.angle, hinge, low, high, declared_at=file.site(path)))
        return tuple(flaps)

    def pod(self, file: FileScope, copy: Copy, written: str, frame: Frame) -> Pod:
        """A pod from its table and `nose_m`, or cut from a solid (`from`), moved to body
        axes."""
        spec, path = file.parts[written], ("parts", written)
        table = None if "from" in spec else file.tables[written]
        if table is None:
            cut = file.step_part(written)
            assert isinstance(cut, Pod)  # the key table: a pod
            nose, stations = self.move(copy).point(cut.nose_m), cut.stations
        else:
            nose = self.move(copy).point(file.position(spec["nose_m"], (*path, "nose_m")))
            stations = tuple(
                (cell_value(table, row, "x_m", file.values),
                 cell_value(table, row, "radius_m", file.values))
                for row in range(1, len(table.rows) + 1))
        self.starboard(file, copy, written, [nose[1] - max((r for _, r in stations), default=0.0)])
        try:
            return Pod(copy.name(written), nose, stations, frame=frame,
                       declared_at=file.site(path))
        except HsError as error:
            index = error.data.get("index")
            if isinstance(index, int) and table is not None:
                column = "radius_m" if "radius" in error.message else "x_m"
                placed_in_table(error, table, index + 1, column)
            else:
                placed_error(error, file.description.origin(path), path=list(path))
            raise

    def body(self) -> RigidBody:
        file = self.top
        spec, path = file.data["body"], ("body",)
        mass = file.number(spec["mass_kg"], (*path, "mass_kg"))
        cg = file.position(spec["cg_m"], (*path, "cg_m"))
        if "gyration_m" in spec:
            kx, ky, kz = file.vec3(spec["gyration_m"], (*path, "gyration_m"))
            inertia = ((mass * kx**2, 0.0, 0.0), (0.0, mass * ky**2, 0.0),
                       (0.0, 0.0, mass * kz**2))
        else:
            rows = spec["inertia_cg_kgm2"]
            inertia = (file.vec3(rows[0], (*path, "inertia_cg_kgm2", 0)),
                       file.vec3(rows[1], (*path, "inertia_cg_kgm2", 1)),
                       file.vec3(rows[2], (*path, "inertia_cg_kgm2", 2)))
        with file.at(path):
            return RigidBody("body", mass, cg, inertia, declared_at=file.site(path))

    # The import report

    def import_report(self, vessel: Vessel[Any]) -> _PendingReport | None:
        """The import report of the craft (module docstring), with a `Waiting` row for each
        distance that waits, or None when no part reads a source file. The order: the parts of
        each copy, in the order of the build."""
        folder = self.top.description.top.parent
        sources: dict[Path, SourceFile] = {}
        deviations: list[PartDeviation | Waiting] = []
        notes: list[str] = []
        for file, copy in self.copies:
            for written in file.parts:
                final = copy.name(written)
                if written in file.imported:
                    made, measured = file.imported[written]
                    sources.setdefault(made.source.path, SourceFile(
                        os.path.relpath(made.source.path, folder), made.source.foil.source.sha256,
                        declared_at=file.site(("sources", made.source.name))))
                    part = getattr(vessel.parts, final)
                    if measured is None:
                        notes.append(f"{final}: each segment has a row with a replaced cell; "
                                     "no distance to the source is measured.")
                    elif isinstance(measured, Waiting):
                        deviations.append(replace(measured, part=final))
                    else:
                        deviations.append(replace(
                            measured, part=final, part_id=identity(to_document(part)),
                            declared_at=part.declared_at))
                    notes += [_replaced_note(final, made.surface.section.name, row)
                              for row in made.replaced]
                if "solid" in file.parts[written].get("from", {}):
                    cut = file.steps[file.parts[written]["from"]["source"]]
                    sources.setdefault(cut.source.path, _step_file(cut, folder))
                    part = getattr(vessel.parts, final)
                    if written in cut.deviations:
                        deviations.append(replace(
                            cut.deviations[written], part=final,
                            part_id=identity(to_document(part)), declared_at=part.declared_at))
                    else:
                        notes.append(f"{final}: a pod cut from a solid of "
                                     f"{cut.source.path.name}; no distance to the CAD surface is "
                                     "measured (hs.cad.deviation measures a foil or a strut), "
                                     "and no gate judges a pod.")
                if written in file.curves:
                    _, residuals, curve_file = file.curves[written]
                    sources.setdefault(curve_file.resolve(), SourceFile(
                        os.path.relpath(curve_file.resolve(), folder),
                        self.reader.sha256(curve_file),
                        declared_at=file.site(("parts", written, "curve"))))
                    notes.append(_curve_note(final, file.tables[written], residuals))
        if not sources:
            return None
        return _PendingReport(tuple(sources.values()), tuple(deviations), tuple(notes),
                             f"{self.top.description.top}:1")

    def binding(self) -> Binding | None:
        """The CAD binding of the craft when it cuts parts from one STEP source, else None
        (`Craft.binding`). The two copies of a mirrored piece share one cut. One piece file
        placed by a mirrored `use` entry and by one with no mirror is cut two times, with one
        binding (two `use` entries that give one name two times are refused)."""
        folder = self.top.description.top.parent
        found: list[Binding] = []
        for file in dict.fromkeys(file for file, _ in self.copies):
            for cut in file.steps.values():
                binding = replace(cut.binding, source=_step_file(cut, folder))
                if binding not in found:
                    found.append(binding)
        return found[0] if len(found) == 1 else None

    # The references

    def references(self) -> tuple[ReferenceSpec, ...]:
        """The references of the top file, in the order of the file (`Craft.references`). The
        file is not opened: the text pass checks that it exists."""
        file, found = self.top, list[ReferenceSpec]()
        for name, spec in named(file.data, "references").items():
            path = ("references", name)
            unit = spec["unit"]
            axes = file.file_axes(spec["axes"], unit, (*path, "axes"))
            measure = spec.get("measure", default_of((*path, "measure"), bool))
            deflection = spec.get("deflection_mm")
            deflection_m = None if deflection is None else file.number(
                deflection, (*path, "deflection_mm")) / 1000.0
            with file.at(path):
                found.append(ReferenceSpec(
                    name, (file.description.folder_of((*path, "file")) / spec["file"]).resolve(),
                    unit, axes, measure, named(spec, "match"), deflection_m))
        return tuple(found)

    # The mesh plan

    def plan(self, vessel: Vessel[Any]) -> MeshPlan | None:
        """The plan of the `mesh` key, or None (module docstring). Each plan has the place of
        the `mesh` key, or of its `mesh.parts.<part>` entry. An error of the core about a part
        (it gives the site of the part) is placed at the part; another error at the `mesh`
        key."""
        file, path = self.top, ("mesh",)
        spec = file.data.get("mesh")
        if spec is None:
            return None
        dt_s = file.number(spec["dt_s"], (*path, "dt_s"))
        speed = file.number(spec["reference_speed_ms"], (*path, "reference_speed_ms"))
        low, high = file.numbers(spec["speed_range_ms"], (*path, "speed_range_ms"))
        site = file.site(path)
        try:
            made = MeshPlan.for_vessel(vessel, dt_s=dt_s, reference_speed_ms=speed,
                                       speed_range_ms=(low, high))
        except HsError as error:
            raise self.plan_error(vessel, error) from None
        changes = named(spec, "parts")
        plans = dict(made.plans)
        for name in changes:
            if name not in plans:
                owner, _, written = self.owners[("parts", name)]
                kind = owner.parts[written]["kind"]
                raise file.error("WrongKind", (*path, "parts", name), f"`{name}` is a {kind}: "
                                 "a mesh plan is for a foil or a strut. Delete the entry.")
        parts: list[tuple[str, PartPlan]] = []
        for name, plan in plans.items():
            if name not in changes:
                parts.append((name, replace(plan, declared_at=site)))
                continue
            here = (*path, "parts", name)
            fields = {key: self.plan_field(raw, (*here, key)) for key, raw in changes[name].items()}
            with file.at(here):
                parts.append((name, replace(plan, **fields, declared_at=file.site(here))))
        with file.at(path):
            return replace(made, plans=tuple(parts), declared_at=site)

    def plan_error(self, vessel: Vessel[Any], error: HsError) -> HsError:
        """Place an error of `MeshPlan.for_vessel`: at the part whose site it gives, else at
        the `mesh` key."""
        if isinstance(error, InvalidCraft) or "file" in error.data:
            return error
        name = next((p.name for p in vessel.lifting_parts()
                     if p.declared_at == error.data.get("site")), None)
        if name is None:
            path: KeyPath = ("mesh",)
            return placed_error(error, self.top.description.origin(path), path=list(path))
        file, _, written = self.owners[("parts", name)]
        path = ("parts", written)
        return placed_error(error, file.description.origin(path), path=list(path))

    def plan_field(self, raw: str | float, path: KeyPath) -> int | float:
        """A field of `hs.PartPlan`: a whole number for a count (`chordwise`, `least_strips`)."""
        value = self.top.number(raw, path)
        if path[-1] not in ("chordwise", "least_strips"):
            return value
        if not value.is_integer():
            raise self.top.error("WrongKind", path, f"`{raw}` is {value:g}: write a whole "
                                 "number.")
        return int(value)

    # The vessel

    def vessel(self) -> Vessel[Any]:
        self.make_servos()
        for file in dict.fromkeys(file for file, _ in self.copies):
            for name in file.lifting:
                _ = file.lifting[name]  # each part in the order of `parts`: its first error first
        self.make_frames()
        made = [self.part(copy.name(name)) for file, copy in self.copies for name in file.parts]
        first = [p for p in made if isinstance(p, Foil | Strut | Pod)]
        last = [p for p in made if not isinstance(p, Foil | Strut | Pod)]
        items: list[Part] = [self.body(), *first, *self.servos.values(),
                             *self.shafts.values(), *last]
        shape = namedtuple("Parts", [item.name for item in items])
        data, top = self.top.data, self.top.description.top
        site = self.top.site(("name",)) if "name" in data else f"{top}:1"
        try:
            return Vessel(data.get("name", top.stem), shape(*items),
                          frames=self.frames, declared_at=site)
        except HsError as error:
            where = self.top.description.origin(("name",)) if "name" in data else Origin(
                str(top), 1, 1)
            placed_error(error, where)
            raise


def _step_file(cut: StepCut, folder: Path) -> SourceFile:
    """The STEP file of a cut, with its path from `folder` (the folder of the top file)."""
    return SourceFile(os.path.relpath(cut.source.path, folder), cut.binding.source.sha256,
                      declared_at=cut.binding.source.declared_at)


def _replaced_note(part: str, section: str, row: Replaced) -> str:
    """The note of the import report for a row with a replaced cell."""
    return (f"{part}, row {row.row} (line {row.line} of its table): {', '.join(row.cells)} "
            f"replaced, a choice of the user; the leading edge is {row.moved_m * 1e3:.3f} mm from "
            f"the source, chord {row.chord_change_m * 1e3:+.3f} mm, twist "
            f"{math.degrees(row.twist_change_rad):+.3g} degrees"
            + (f", the section of the cell in place of {section}" if "section" in row.cells
               else "")
            + ". The segments next to this row are not in the distance to the source.")


def _curve_note(part: str, table: Table, residuals: tuple[float, float]) -> str:
    """The note of the import report for the curve of a propeller."""
    tenkq = "10KQ" in table.columns and "KQ" not in table.columns
    return (f"{part}: open-water curve {table.path.name}, {len(table.rows)} points; K_T and K_Q "
            f"are cubics in J fitted by hs.OpenWater.fit{' (K_Q = 10KQ / 10)' if tenkq else ''}. "
            f"Largest residuals: {residuals[0]:.3g} (K_T) and {residuals[1]:.3g} (K_Q), as a "
            "fraction of the largest value of the points.")
