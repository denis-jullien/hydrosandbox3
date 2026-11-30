"""The text pass of a craft as a result (design 7.6 of the studio workbench).

`read(path, texts)` reads the top file, its includes, the pieces and the tables
(`hydrosandbox.craft.place.placed`) with a `Reader` that takes the text of a file from `texts`
before the disk. It gives a `Text`: the descriptions, the tables and all errors of the text,
with the span (`Text.span`) and the origin (`Text.origin_of`, `ValueOrigin`) of each value and
of each cell, also when the craft does not build. `made_by` gives the key that makes each final
name of a built craft (`Made`). `piece_values` gives the values that a piece of a built craft
writes and reads; `piece_scene` gives the picture of a piece (`hs.export.PieceScene`) from the
scene of the craft. They are here because the craft knows which thing belongs to a piece.
`hydrosandbox.craft.build.load` builds from `read_placed`.
"""

from __future__ import annotations

import math
import re
from collections.abc import Mapping
from dataclasses import dataclass, field, replace
from pathlib import Path
from types import MappingProxyType
from typing import TYPE_CHECKING, Any, Literal

import numpy as np
from numpy.typing import NDArray

from hydrosandbox._checks import refused
from hydrosandbox._site import caller_site
from hydrosandbox.craft.files import Description, KeyPath, Reader, Span, Table, load_description
from hydrosandbox.craft.formula import FormulaError, Values, names_of
from hydrosandbox.craft.keys import ANGLE_UNITS, key_at, table_kind
from hydrosandbox.craft.place import THINGS, Copy, PlacedCraft, placed
from hydrosandbox.craft.text import NUMBERS, TWIST, Deferred, named, text_values
from hydrosandbox.errors import InvalidCraft, InvalidDefinition, nearest
from hydrosandbox.export.scene import FrameScene, PieceScene, Scene

if TYPE_CHECKING:
    from hydrosandbox.craft.build import Craft

__all__ = ["Made", "Text", "ValueOrigin", "made_by", "piece_scene", "piece_values", "read",
           "read_placed"]

_PLAIN = re.compile(r"[+-]?(\d+\.?\d*|\.\d+)([eE][+-]?\d+)?")
"""A number as typed in a cell: no name, no operator."""
_NUMBER_KEYS = ("number", "integer", "pair", "vec3", "mat3", "position")
"""The kinds of key whose text is a formula (a position as a text is a point)."""
_TABLE_KEYS = ("stations", "curve")
"""The keys of a part that name a table."""
_FROM_SOURCE = ("chord_m", "section", *TWIST)
"""The cells of a table of a `.foil` source that take the value of the source when empty."""


@dataclass(frozen=True)
class ValueOrigin:
    """Where a value of a craft comes from (`Text.origin_of`).

    - `typed`: the text gives a number (`result`), or a text that is not a formula, as a
      section or a name (`result` None).
    - `formula`: the text gives a formula. `names` are the names that it reads (values and
      points), sorted. `result` is its value; None when it reads a point (a point needs the
      stations of a part: the geometry) or when it has an error. A position given as a point
      name (`at_m: rudder.first.le`) is a formula too: the point is in `names` and `result` is
      None.
    - `source`: the text gives no value and the loader takes it from a source file: an empty
      cell, or a column that the table does not have, of `chord_m`, `twist_deg`, `twist_rad` or
      `section` in a table of a `.foil` source. `result` is None: the value is in the part.
    - `default`: the text does not give the key and the key table has a default for it
      (`Key.default`). `result` is the default number; None for a default that is not a number
      (`frame: body`, `measure: true`) or a list.
    """

    kind: Literal["typed", "formula", "source", "default"]
    names: tuple[str, ...] = ()
    result: float | None = None


@dataclass(frozen=True)
class Text:
    """The text pass of a craft as a result (`hs.craft.read`), also when the craft does not
    build.

    - `top`: the top file, resolved.
    - `description`: the merged top file, with the values of the whole craft.
    - `pieces`: the description of each piece that could be read, by the name of its `use` entry.
    - `tables`: each table that was read, by its resolved path.
    - `errors`: all errors of the text, in the form of `InvalidCraft.data["errors"]`, sorted by
      file and line; `()` when the text is good.
    - `files`: each file that was read (YAML files and tables), resolved, in the order of the
      first read.

    With a fault in the top file or in one of its includes (a YAML syntax error, a header, an
    include that does not exist), `description`, `pieces` and `tables` are empty: only
    `errors` and `files` are set. A page keeps the places of its last good read until then.

    The error entries are the same dict objects as `InvalidCraft.data["errors"]` of the error
    that `load` raises, and `Description.spans` is a dict: do not change them.

    A `KeyPath` names a key of the top file (`piece` None) or of a piece (`piece`: the name of
    its `use` entry). A cell of a table has the path of the key that names the table, then the
    row (from 1) and the column: `("parts", "rudder", "stations", 2, "le_z_m")`.
    """

    top: Path
    description: Description = field(repr=False)
    pieces: Mapping[str, Description] = field(repr=False)
    tables: Mapping[Path, Table] = field(repr=False)
    errors: tuple[dict[str, Any], ...]
    files: tuple[Path, ...]

    def span(self, path: KeyPath, piece: str | None = None) -> Span:
        """The span of the value at `path` (`Reader.yaml`), or of a cell (`Table.span`).

        A key that the text does not give and that has a default (`origin_of`) gives the span
        of its nearest parent key that the text has. A cell of a `.foil` table that takes its
        value from the source, in a column that the table does not have, gives the span of its
        row. Another path raises `KeyError`.
        """
        description = self._description(piece)
        cell = self._cell(path, description)
        if cell is not None:
            table, kind, row, column = cell
            if column in table.columns:
                return table.span(row, column)
            if _from_source(table, kind, column):
                return table.span(row)
            raise KeyError(f"the table {table.path} has no column {column!r}")
        if path in description.spans:
            return description.spans[path]
        if self._default(path, description) is None:
            raise KeyError(f"no value at {path!r} in {description.top}")
        near = path[:-1]
        while near and near not in description.spans:
            near = near[:-1]
        return description.spans[near] if near else Span(description.top, 1, 1, 1, 1)

    def cell(self, table: Path, row: int, column: str) -> Span:
        """The span of a cell of a table that the text read (`Table.span`). `row` counts the
        data rows from 1. Raises `KeyError` for a table that was not read and for no cell."""
        return self.tables[Path(table).resolve()].span(row, column)

    def origin_of(self, path: KeyPath, piece: str | None = None) -> ValueOrigin:
        """The origin of the value at `path`, or of a cell (`ValueOrigin`). A formula is
        evaluated with the values of the whole craft. A path to a list or a map (not one
        number), and a path that the text does not give and the key table has no default for,
        raise `KeyError`.

        The origin of a value of a piece (`piece`) is the origin of the piece's own value. When
        a later file replaces a value (an include, or the top file over a value of a piece),
        the merged description has the winner, and each pair is in `Description.overrides`
        (`Craft.overrides`)."""
        description = self._description(piece)
        values = text_values(self.description)
        cell = self._cell(path, description)
        if cell is not None:
            return _cell_origin(*cell, values)
        if path in description.origins:
            return _key_origin(path, description.data, values)
        found = self._default(path, description)
        if found is None:
            raise KeyError(f"no value at {path!r} in {description.top}, and no default")
        return found

    def _description(self, piece: str | None) -> Description:
        if piece is None:
            return self.description
        if piece not in self.pieces:
            raise KeyError(f"no piece {piece!r}: the pieces are {', '.join(self.pieces)}")
        return self.pieces[piece]

    def _cell(self, path: KeyPath, description: Description,
              ) -> tuple[Table, str | None, int, str] | None:
        """The table, its kind, the row and the column of a cell path; None for a path that
        is not the path of a cell."""
        if not (len(path) == 5 and path[0] == "parts" and path[2] in _TABLE_KEYS
                and isinstance(path[3], int) and isinstance(path[4], str)):
            return None
        name, key, row, column = str(path[1]), str(path[2]), path[3], path[4]
        table = self._table(description, name, key)
        if table is None:
            raise KeyError(f"no table at {path[:3]!r} in {description.top}")
        if not 1 <= row <= len(table.rows):
            raise KeyError(f"no row {row} in {table.path}: it has {len(table.rows)}")
        spec = named(description.data, "parts")[name]
        kind = "curve" if key == "curve" else table_kind(spec, named(description.data, "sources"))
        return table, kind, row, column

    def _table(self, description: Description, name: str, key: str) -> Table | None:
        """The table that the key `key` (`stations` or `curve`) of the part `name` names; None
        when the part does not name one. Raises `KeyError` for a table that was not read."""
        spec = named(description.data, "parts").get(name)
        given = spec.get(key) if isinstance(spec, dict) else None
        if not isinstance(given, str):
            return None
        file = (description.folder_of(("parts", name, key)) / given).resolve()
        if file not in self.tables:
            raise KeyError(f"the table {file} was not read")
        return self.tables[file]

    def _cell_paths(self, piece: str | None = None) -> tuple[KeyPath, ...]:
        """The path of each cell of each table of the parts of the top file (`piece` None) or
        of a piece, in the order of the parts, the rows and the columns of the table:
        `("parts", "rudder", "stations", 2, "le_z_m")`."""
        description = self._description(piece)
        found: list[KeyPath] = []
        for name in named(description.data, "parts"):
            for key in _TABLE_KEYS:
                table = self._table(description, name, key)
                if table is None:
                    continue
                found += [("parts", name, key, row, column)
                          for row in range(1, len(table.rows) + 1) for column in table.columns]
        return tuple(found)

    @staticmethod
    def _default(path: KeyPath, description: Description) -> ValueOrigin | None:
        """The default of a key that the text does not give, in a map that the text has (an
        item of a list default: its index after the key); None if there is none."""
        stem = path
        while stem and isinstance(stem[-1], int):
            stem = stem[:-1]
        index = path[len(stem):]
        if not stem or len(index) > 1:
            return None
        parent = _value_at(description.data, stem[:-1])
        name = stem[-1]
        if not isinstance(parent, dict) or name in parent:
            return None
        key = key_at(stem, description.data)
        if key is None or key.default is None:
            return None
        if key.angle and any(f"{str(name).rsplit('_', 1)[0]}_{unit}" in parent
                             for unit in ANGLE_UNITS):
            return None  # the angle is given in the other unit
        value = key.default
        if key.angle and str(name).endswith("_deg") and isinstance(value, float):
            value = math.degrees(value)  # the table gives an angle in radians
        if index:
            if not isinstance(value, tuple) or not 0 <= int(index[0]) < len(value):
                return None
            value = value[int(index[0])]
        if isinstance(value, bool) or not isinstance(value, int | float):
            return ValueOrigin("default")  # not a number: a name, a bool
        return ValueOrigin("default", (), float(value))


def _value_at(data: Any, path: KeyPath) -> Any:
    """The value at `path` of plain data; None when there is none."""
    node = data
    for step in path:
        if isinstance(node, dict) and step in node:
            node = node[step]
            continue
        if not (isinstance(node, list) and isinstance(step, int) and 0 <= step < len(node)):
            return None
        node = node[step]
    return node


def _formula(text: str, values: Values) -> ValueOrigin:
    """The origin of a formula: the names that it reads and its value (None: it reads a point,
    or it has an error)."""
    try:
        names = tuple(sorted(names_of(text)))
    except FormulaError:
        return ValueOrigin("formula")
    try:
        result: float | None = values.evaluate(text)
    except (Deferred, FormulaError):
        result = None
    return ValueOrigin("formula", names, result)


def _key_origin(path: KeyPath, data: dict[str, Any], values: Values) -> ValueOrigin:
    """The origin of the value of a key (or of an item of a list) that the text gives."""
    raw = _value_at(data, path)
    if isinstance(raw, list | dict):
        raise KeyError(f"the value at {path!r} is a {'list' if isinstance(raw, list) else 'map'}, "
                       "not one number: give the path of one of its items")
    if isinstance(raw, int | float) and not isinstance(raw, bool):
        return ValueOrigin("typed", (), float(raw))
    key = key_at(path, data)
    if isinstance(raw, str) and key is not None and key.kind in _NUMBER_KEYS:
        return _formula(raw, values)
    return ValueOrigin("typed")


def _from_source(table: Table, kind: str | None, column: str) -> bool:
    """An empty cell of the column takes the value of the `.foil` source. A twist column takes
    it when the table has no twist column or has this one."""
    if kind != "stations_gomboc" or column not in _FROM_SOURCE:
        return False
    return column not in TWIST or column in table.columns or not any(
        each in table.columns for each in TWIST)


def _cell_origin(table: Table, kind: str | None, row: int, column: str,
                 values: Values) -> ValueOrigin:
    """The origin of a cell (`ValueOrigin`)."""
    text = table.rows[row - 1].get(column, "").strip()
    if not text:
        if _from_source(table, kind, column):
            return ValueOrigin("source")
        raise KeyError(f"row {row} of {table.path} has no value in the column {column!r}")
    if kind is None or column not in NUMBERS.get(kind, ()):
        return ValueOrigin("typed")
    if _PLAIN.fullmatch(text):
        return ValueOrigin("typed", (), float(text))
    return _formula(text, values)


def read_placed(path: str | Path, texts: Mapping[Path, str] | None = None,
                ) -> tuple[Text, PlacedCraft | None]:
    """The text pass of the craft of the top file `path` (`read`) and the checked craft for the
    build; None when the top file or one of its includes is not a correct craft file."""
    reader = Reader(texts)
    top = Path(path).resolve()
    reader.text(top)  # a top file that cannot be read raises
    try:
        description = load_description(top, reader)
    except InvalidCraft as problem:
        listed = problem.data["errors"]
        assert isinstance(listed, list)
        empty = Description(top, {}, {}, (), (), {})
        return Text(top, empty, MappingProxyType({}), MappingProxyType({}), tuple(listed),
                    reader.files), None
    craft = placed(description, reader)
    tables = [*craft.tables.values(), *(t for p in craft.pieces for t in p.tables.values())]
    text = Text(top, craft.description,
                MappingProxyType({piece.use: piece.description for piece in craft.pieces}),
                MappingProxyType({table.path.resolve(): table for table in tables}),
                craft.errors, reader.files)
    return text, craft


def read(path: str | Path, texts: Mapping[Path, str] | None = None) -> Text:
    """The text pass of the craft of the top file `path`, as a result (`Text`): the
    descriptions, the tables, all errors of the text, the span and the origin of each value.

    `texts` maps a file (a YAML file or a table) to its text: the reader takes that text in
    place of the file on the disk (the unsaved buffers of an editor). Its paths are compared
    after `Path.resolve()`; a path that the craft does not read is not used. A fault of the
    text is in `Text.errors`: `read` raises `InvalidCraft` only when the top file cannot be
    read (`FileNotReadable`, `FileNotText`).
    """
    return read_placed(path, texts)[0]


@dataclass(frozen=True)
class Made:
    """The key that makes a final name of the craft (`made_by`): `kind` (`"part"`, `"frame"`,
    `"servo"` or `"shaft"`), the key in its file (`("parts", "rudder")`), the file that holds the
    key (the top file, a piece or one of their includes), the `use` entry of the piece (None
    for the top file) and the copy (`"stbd"`, `"port"`, or None with no mirror)."""

    kind: str
    key: KeyPath
    file: Path
    piece: str | None
    copy: Literal["stbd", "port"] | None


def made_by(craft: PlacedCraft) -> tuple[dict[str, Made], dict[str, Made]]:
    """The key that makes each final name: of each part, servo and shaft (the names of the
    vessel; the rigid body is not here), and of each frame (the frames have names of their
    own: a frame and a servo can have one name). In the order of the files: the top file, then
    each copy of each piece."""
    copies = [(craft.description, Copy()), *((piece.description, copy) for piece in craft.pieces
                                              for copy in piece.copies)]
    names: dict[str, Made] = {}
    frames: dict[str, Made] = {}
    for description, copy in copies:
        for plural, _ in THINGS:
            for name in named(description.data, plural):
                key: KeyPath = (plural, name)
                made = Made(plural[:-1], key, Path(description.origin(key).file), copy.use,
                            copy.side)
                (frames if plural == "frames" else names)[copy.name(name)] = made
    return names, frames


def piece_values(craft: Craft, use: str) -> tuple[str, ...]:
    """The names of the values of the piece of the `use` entry `use`: each value that the piece
    writes (its file after its includes), and each value of the craft that the piece reads, in
    the order of the values of the craft (`Craft.description`), each name one time.

    A piece reads a value through a formula of one of its keys or of a cell of one of its
    tables (`Text.origin_of`: the same rule of which keys and columns hold a formula), and
    through the values that such a value reads. A value reads the others with its formula in
    effect: the one of the top file when the top file replaces a value of the piece. A value
    that only the `use` entry of the top file reads (in `at_m`) is not in the list. A point is
    not a value.

    A name that is not a `use` entry of `craft` raises `InvalidDefinition` with the nearest
    name and the names of the pieces."""
    text = craft.text
    if use not in text.pieces:
        raise _no_piece(craft.top, use, list(text.pieces))
    piece = text.pieces[use]
    keys = [path for path in _leaves(piece.data, ()) if path[0] != "values"]
    reads = set(named(piece.data, "values"))
    for path in (*keys, *text._cell_paths(use)):
        try:
            reads |= set(text.origin_of(path, use).names)
        except KeyError:
            continue  # an empty cell, or a key with no value
    merged = named(text.description.data, "values")
    waiting = [name for name in reads if name in merged]
    found: set[str] = set()
    while waiting:
        name = waiting.pop()
        if name in found:
            continue
        found.add(name)
        waiting += [each for each in text.origin_of(("values", name)).names if each in merged]
    return tuple(name for name in merged if name in found)


def _leaves(data: Any, path: KeyPath) -> list[KeyPath]:
    """The path of each value of plain data that is not a map or a list."""
    if isinstance(data, dict):
        return [leaf for key, item in data.items() for leaf in _leaves(item, (*path, key))]
    if isinstance(data, list):
        return [leaf for index, item in enumerate(data) for leaf in _leaves(item, (*path, index))]
    return [path]


def _no_piece(top: Path, use: str, pieces: list[str]) -> InvalidDefinition:
    """The error of a name that is not a `use` entry of the craft of `top`."""
    near = nearest(use, pieces)
    return InvalidDefinition(
        f"the craft {top.name} has no piece {use!r}"
        + (f"; did you mean {near!r}?" if near else "")
        + (f" Its pieces are {', '.join(pieces)}." if pieces else ": it has no piece. A piece "
           "is a file that the top file places under `use`."),
        data={"use": use, "nearest": near, "pieces": pieces})


def piece_scene(scene: Scene, craft: Craft, use: str) -> PieceScene:
    """The picture of the piece of the `use` entry `use` of `craft`, from `scene`: the scene
    that `hs.export.scene` gave for the vessel of `craft` (`hs.export.PieceScene`). No build
    and no mesh: each number is a number of `scene`, moved by minus the offset of the piece
    (`Placement.offset_m`), and each name is a written name. A thing is of the piece when the
    key that makes it (`Craft.names`, `Craft.frame_names`) is of this piece and of the copy as
    written (`stbd`, or the one copy).

    A name that is not a `use` entry of `craft` raises `InvalidDefinition` with the nearest
    name and the names of the pieces. A scene of another vessel is refused
    (`InvalidDefinition`).
    """
    site = caller_site()
    if use not in craft.placements:
        raise _no_piece(craft.top, use, list(craft.placements))
    if scene.vessel is not craft.vessel and scene.vessel.id != craft.vessel.id:
        raise refused("hs.craft.piece_scene", f"the scene was made for the vessel "
                      f"{scene.vessel.id}, not for the vessel of the craft {craft.top.name} "
                      f"({craft.vessel.id}); make the scene of this craft", site, field="scene")
    placing = craft.placements[use]
    offset = np.array(placing.offset_m, dtype=np.float64)

    def written(names: Mapping[str, Made]) -> dict[str, Made]:
        return {final: made for final, made in names.items()
                if made.piece == use and made.copy in (None, "stbd")}

    things, frames = written(craft.names), written(craft.frame_names)
    thing_names = {final: str(made.key[1]) for final, made in things.items()}
    frame_names = {placing.frame: "body",
                   **{final: str(made.key[1]) for final, made in frames.items()}}

    def moved(points: NDArray[np.float64]) -> NDArray[np.float64]:
        array = points - offset
        array.setflags(write=False)
        return array

    def signal(name: str) -> str:
        part, _, quantity = name.rpartition(".")
        return f"{thing_names.get(part, part)}.{quantity}"

    parts = tuple(
        replace(
            part,
            name=thing_names[part.name],
            frame=frame_names[part.frame],
            loft_points=moved(part.loft_points),
            lattice_corners=None if part.lattice_corners is None else moved(
                part.lattice_corners),
            outlines=tuple(moved(outline) for outline in part.outlines),
            flaps=tuple(
                replace(flap, signal=signal(flap.signal), hinge_a=moved(flap.hinge_a),
                        hinge_b=moved(flap.hinge_b), trailing_edge=moved(flap.trailing_edge))
                for flap in part.flaps),
        )
        for part in scene.parts if part.name in thing_names)
    origin = np.zeros(3)
    origin.setflags(write=False)
    root = FrameScene("body", None, None, origin, None, None, None)
    piece_frames = tuple(
        replace(frame, name=frame_names[frame.name],
                parent=None if frame.parent is None else frame_names[frame.parent],
                pivot=moved(frame.pivot),
                signal=None if frame.signal is None else signal(frame.signal))
        for frame in scene.frames if frame.name in frames)
    return PieceScene(
        use=use,
        offset_m=placing.offset_m,
        frame=placing.frame,
        parts=parts,
        frames=(root, *piece_frames),
        point_masses=tuple(
            replace(mass, name=thing_names[mass.name], frame=frame_names[mass.frame],
                    position_m=moved(mass.position_m))
            for mass in scene.point_masses if mass.name in thing_names),
        radars=tuple(
            replace(radar, name=thing_names[radar.name], frame=frame_names[radar.frame],
                    position_m=moved(radar.position_m))
            for radar in scene.radars if radar.name in thing_names),
        propellers=tuple(
            replace(propeller, name=thing_names[propeller.name],
                    frame=frame_names[propeller.frame], centre_m=moved(propeller.centre_m),
                    signal=signal(propeller.signal))
            for propeller in scene.propellers if propeller.name in thing_names),
        final=MappingProxyType({
            **{name: final for final, name in frame_names.items() if final in frames},
            **{thing_names[final]: final for final, made in things.items()
               if made.kind == "part"}}),
    )
