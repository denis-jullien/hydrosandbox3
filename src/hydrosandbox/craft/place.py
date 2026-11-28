"""Placed pieces and the mirror (design 12).

A top file places a piece file under `use`: `file`, `at_m` (the origin of the piece in body
axes), `frame` (what `body` means inside the piece; the default is `body`) and `mirror`.

- The axes of a piece. A piece is written in its own axes: parallel to body axes, with an
  origin of its own. Each position of the piece is in these axes: the stations, the frames, the
  parts, the points, a position `{in, at_m}` (`in: body` is the axes of the piece), the origin
  of an axes map and the centre plane of a symmetric foil. `use.at_m` moves all of them.
- The frames. A frame of the piece under `body` with three numbers is at `use.at_m + at_m` in
  body axes, and its parent is the frame of the placement. A frame under another frame of the
  piece keeps its numbers (relative to its parent). A mirrored piece placed on the `_stbd`
  frame of another mirrored piece puts its port copy on the `_port` twin of that frame; it
  cannot name a `_port` frame. Any other frame of the placement carries both copies.
- The names. Inside a piece a name means a thing of the same piece and of the same copy. A piece
  with no mirror can name a servo or a shaft of the top file. The axes maps and the sources of a
  piece are known only inside it. The top file names a thing of a piece by its final name: the
  name as written with no mirror. With `mirror: true` the copy as written adds `_stbd` to the
  name of each of its frames, servos, shafts and parts (and flaps), the reflected copy `_port`.
  A final name that the craft has already is an error that names both places.
- The values are one map for the whole craft. The values of the pieces come first, in the order
  of `use` (a later one wins), then the values of the top file (they win). Each replaced value
  is an `Override`, as for an include. A value of a piece cannot read a point. A value that
  reads a point (directly or through other values) is in body axes: a formula of a piece that
  reads it is refused (`PointValueInPiece`, ruling V22); the top file can use it.
- The mirror. The reflected copy is the mirror image of the placed copy in the centre plane of
  the craft: `y -> -y` in body axes. The stations of a lifting part go in the reverse order, so
  that its upper side is the mirror image (`reflect`); the twist and the section shapes do not
  change. The `eta` of a flap and the points `first`, `last` and `at(eta)` are given for the
  rows as written (on a symmetric foil, `first`, `last` and `at(eta)` name the starboard half
  of the table, and the `eta` of a flap goes over the whole foil): on the reflected copy they
  name the reflected place. A joint gets the axis `(-ax, ay, -az)` with `mirror_command:
  symmetric` (the default), or `(ax, -ay, az)` with `mirror_command: antisymmetric`
  (`reflected_axis`). A flap keeps its sign. Each copy has its own servos and shafts: a
  mirrored piece that names a servo or a shaft of the top file is refused. A mirrored piece is
  placed with `y > 0`, and no point of its starboard copy has `y <= 0` (the geometry pass
  checks the leading and the trailing edge of each station, the nose of a pod less its largest
  radius, and the position of the other parts).

Stated limits:

- A flap has no name in the core (`hs.Flap`): the suffix of a flap shows nowhere.
- A mirrored propeller has the hand of its source: the core has no direction of rotation.

`placed(description, reader)` reads the pieces and makes the whole text pass of the craft: all
errors of the top file and of the pieces in one sorted list. `read(path, texts)` gives the text
pass as a result (`hydrosandbox.craft.text.Text`), with the unsaved texts of `texts` in place of
the files on the disk. `made_by` gives the key that makes each final name. The build moves the
things of each copy with a `Move`.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from types import MappingProxyType
from typing import Any, Literal

from hydrosandbox.craft.files import (
    Description,
    KeyPath,
    Origin,
    Override,
    Reader,
    Span,
    Table,
    load_description,
)
from hydrosandbox.craft.formula import FormulaError, names_of
from hydrosandbox.craft.text import (
    LIFTING,
    Text,
    entry,
    file_errors,
    named,
    point_values,
    text_values,
    value_errors,
)
from hydrosandbox.definition.parts import Section
from hydrosandbox.errors import InvalidCraft

__all__ = ["Copy", "Made", "Move", "Piece", "PlacedCraft", "made_by", "moved", "placed", "read",
           "read_placed", "reflect", "reflected_axis"]

Vec3 = tuple[float, float, float]

_THINGS = (("frames", "a frame"), ("servos", "a servo"), ("shafts", "a shaft"),
           ("parts", "a part"))
"""The things of a piece that get a final name, and the word for one of them."""


# The reflection and the move (pure functions)


def reflect(sections: Sequence[Section]) -> tuple[Section, ...]:
    """The mirror image of the stations of a lifting part in the plane `y = 0`.

    Each leading edge gets `y -> -y`; the chord, the twist, the airfoil and `declared_at` do not
    change. The order is reversed: the upper side `c x m` of the image is the mirror image of
    the upper side, and a positive twist or flap moves the trailing edge toward the lower side,
    as on the part (`hydrosandbox.definition.parts`).
    """
    return tuple(Section((s.le_m[0], -s.le_m[1], s.le_m[2]), s.chord_m, s.airfoil, s.twist_rad,
                         declared_at=s.declared_at) for s in reversed(sections))


def reflected_axis(axis: Vec3, antisymmetric: bool) -> Vec3:
    """The axis of a joint of the reflected copy (ruling V21).

    `mirror_command: symmetric` (the default): `(-ax, ay, -az)`, equal commands give
    mirror-image motions. Two rake joints (axis y) both lift the nose; two rudders (axis z) turn
    in opposite directions (both toe in or both toe out).

    `mirror_command: antisymmetric` (`antisymmetric=True`): `(ax, -ay, az)`, equal commands give the
    opposite of the mirror image. Two rudders (axis z) both turn the craft the same way. Two
    rake joints (axis y) would pitch in opposite directions: it is not for a rake or an elevator
    joint.

    The hinge line is the mirror image in both cases; only its direction differs (the sign flag
    `SgnDup` of AVL).
    """
    ax, ay, az = axis
    return (ax, -ay, az) if antisymmetric else (-ax, ay, -az)


def moved(sections: Sequence[Section], offset: Vec3) -> tuple[Section, ...]:
    """The stations moved by `offset`, in the same order."""
    dx, dy, dz = offset
    return tuple(Section((s.le_m[0] + dx, s.le_m[1] + dy, s.le_m[2] + dz), s.chord_m, s.airfoil,
                         s.twist_rad, declared_at=s.declared_at) for s in sections)


@dataclass(frozen=True)
class Move:
    """The move of one copy from the axes of its file to body axes: add `offset` (the
    `use.at_m` of the piece), then, for the reflected copy (`mirror`), `y -> -y`. The top file
    has no move."""

    offset: Vec3 = (0.0, 0.0, 0.0)
    mirror: bool = False

    def point(self, place: Iterable[float]) -> Vec3:
        """A point."""
        x, y, z = (float(v) for v in place)
        if self.offset != (0.0, 0.0, 0.0):
            x, y, z = x + self.offset[0], y + self.offset[1], z + self.offset[2]
        return (x, -y, z) if self.mirror else (x, y, z)

    def direction(self, vector: Vec3) -> Vec3:
        """A direction (the thrust axis of a propeller, the boresight of a radar)."""
        x, y, z = vector
        return (x, -y, z) if self.mirror else (x, y, z)

    def sections(self, sections: Sequence[Section]) -> tuple[Section, ...]:
        """The stations of a lifting part: moved, then reflected (`reflect`) for the reflected
        copy."""
        if self.offset == (0.0, 0.0, 0.0) and not self.mirror:
            return tuple(sections)
        placed_sections = moved(sections, self.offset)
        return reflect(placed_sections) if self.mirror else placed_sections


# The pieces


@dataclass(frozen=True)
class Copy:
    """One copy of a file in the craft. The top file is one copy with no `use`.

    `side` is None for a piece with no mirror, `"stbd"` for the copy as written of a mirrored
    piece and `"port"` for the reflected copy. `frame` is the final name of the frame that
    `body` means inside the file.
    """

    use: str | None = None
    side: Literal["stbd", "port"] | None = None
    frame: str = "body"

    @property
    def reflected(self) -> bool:
        """The copy is the mirror image of the piece as written."""
        return self.side == "port"

    def name(self, written: str) -> str:
        """The final name of a thing of the file (a frame, a servo, a shaft, a part, a flap)."""
        return written if self.side is None else f"{written}_{self.side}"


@dataclass(frozen=True)
class Piece:
    """A piece placed by the top file: its key under `use`, its merged description, the table
    of each part that has one, and its copies (one, or two with `mirror: true`)."""

    use: str
    description: Description
    tables: dict[str, Table]
    copies: tuple[Copy, ...]


@dataclass(frozen=True)
class PlacedCraft:
    """A craft whose text is read: the top file with the values of the whole craft
    (`description`), the tables of its parts, the pieces in the order of `use`, all errors of
    the text (sorted; `()` when the text is good) and the reader of its files."""

    description: Description
    tables: dict[str, Table]
    pieces: tuple[Piece, ...]
    errors: tuple[dict[str, Any], ...]
    reader: Reader = field(repr=False)


def placed(description: Description, reader: Reader | None = None) -> PlacedCraft:
    """Read the pieces of a top file with `reader` (default: from the disk) and check the text
    of the whole craft (module docstring).

    `PlacedCraft.errors` has all errors of the text of the top file and of the pieces: the
    key check of each file (a piece with `piece=True`), the tables, the values of the craft, a
    piece file that cannot be read, a name that two things have, a servo or a shaft of the top
    file in a mirrored piece, a value of a piece that reads a point, a formula of a piece that
    reads a value that reads a point (ruling V22). They are sorted by file, line and column; a
    piece file placed two times gives its errors one time.
    """
    reader = Reader() if reader is None else reader
    errors: list[dict[str, Any]] = []
    found = _read_pieces(description, errors, reader)
    merged = _merged_values(description, [piece for _, piece, _ in found])
    values = text_values(merged)
    top_known = {kind: [copy.name(name) for _, piece, copies in found for copy in copies
                        for name in named(piece.data, kind)]
                 for kind, _ in _THINGS}
    top_known["values"] = list(named(merged.data, "values"))
    lifting = [copy.name(name) for _, piece, copies in found for copy in copies
               for name, part in named(piece.data, "parts").items()
               if isinstance(part, dict) and part.get("kind") in LIFTING]
    tables, top_errors = file_errors(description, values, reader, known=top_known,
                                     lifting=lifting)
    errors += top_errors
    piece_known = {"values": top_known["values"],
                   "servos": list(named(description.data, "servos")),
                   "shafts": list(named(description.data, "shafts"))}
    reads_points = point_values(named(merged.data, "values"))
    pieces: list[Piece] = []
    for use, piece_description, copies in found:
        piece_tables, piece_errors = file_errors(piece_description, values, reader, piece=True,
                                                 known=piece_known, point_values=reads_points)
        piece = Piece(use, piece_description, piece_tables, copies)
        pieces.append(piece)
        errors += piece_errors
        if len(copies) == 2:
            errors += _shared(piece, description)
        errors += _point_values(piece_description)
    errors += _clashes(description, pieces)
    done = {(e["file"], tuple(e["path"])) for e in errors}
    errors += [e for e in value_errors(merged, values) if (e["file"], tuple(e["path"])) not in done]
    # A piece file placed two times gives its errors one time.
    unique = {(e["file"], e["line"], e["column"], e["message"]): e for e in errors}
    ordered = sorted(unique.values(), key=lambda e: (e["file"], e["line"], e["column"]))
    return PlacedCraft(merged, tables, tuple(pieces), tuple(ordered), reader)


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
        for plural, _ in _THINGS:
            for name in named(description.data, plural):
                key: KeyPath = (plural, name)
                made = Made(plural[:-1], key, Path(description.origin(key).file), copy.use,
                            copy.side)
                (frames if plural == "frames" else names)[copy.name(name)] = made
    return names, frames


def _read_pieces(description: Description, errors: list[dict[str, Any]], reader: Reader,
                 ) -> list[tuple[str, Description, tuple[Copy, ...]]]:
    """Read the file of each entry of `use` that names one, and make its copies (`_copies`). An
    entry that the key check refuses is left to it. A file that does not exist, or that cannot be
    read, adds to `errors`."""
    read: list[tuple[str, Description, bool, str]] = []
    for use, spec in named(description.data, "use").items():
        if not isinstance(spec, dict) or not isinstance(spec.get("file"), str) or not spec[
                "file"].strip():
            continue
        path = ("use", use, "file")
        file = (description.folder_of(path) / spec["file"]).resolve()
        if not reader.is_file(file):
            errors.append(entry(description, "PieceNotFound", path, f"the piece file "
                                f"{spec['file']!r} does not exist (looked for {file}). A path is "
                                "relative to the folder of the file that names it. Check the "
                                "name."))
            continue
        try:
            piece = load_description(file, reader)
        except InvalidCraft as problem:
            listed = problem.data["errors"]
            assert isinstance(listed, list)
            errors += listed
            continue
        frame = spec.get("frame", "body")
        read.append((use, piece, spec.get("mirror") is True,
                     frame if isinstance(frame, str) else "body"))
    return _copies(description, read, errors)


def _copies(description: Description, read: list[tuple[str, Description, bool, str]],
            errors: list[dict[str, Any]]) -> list[tuple[str, Description, tuple[Copy, ...]]]:
    """The copies of each piece and the frame that `body` means in each copy (ruling V17).

    A mirrored piece placed on the `_stbd` frame of another mirrored piece puts its port copy on
    the `_port` twin of that frame. A mirrored piece placed on a `_port` frame is refused: it
    names the `_stbd` frame. Any other frame (`body`, a frame of the top file, a frame of a piece
    with no mirror) carries both copies. The order of `use` does not matter.
    """
    twins: dict[str, tuple[str, str]] = {}  # final name -> (twin, piece) of a mirrored piece
    for use, piece, mirror, _ in read:
        for name in named(piece.data, "frames") if mirror else ():
            twins[f"{name}_stbd"] = (f"{name}_port", use)
            twins[f"{name}_port"] = (f"{name}_stbd", use)
    found: list[tuple[str, Description, tuple[Copy, ...]]] = []
    for use, piece, mirror, frame in read:
        if not mirror:
            found.append((use, piece, (Copy(use, None, frame),)))
            continue
        twin, owner = twins.get(frame, (frame, ""))
        if owner and frame.endswith("_port"):
            errors.append(entry(description, "MirrorFrame", ("use", use, "frame"),
                                f"`{frame}` is the port copy of a frame of the mirrored piece "
                                f"`{owner}`. A mirrored piece names the starboard frame: write "
                                f"`frame: {twin}`. Its port copy goes on `{frame}`."))
            twin = frame
        found.append((use, piece, (Copy(use, "stbd", frame), Copy(use, "port", twin))))
    return found


def _merged_values(top: Description, pieces: Iterable[Description]) -> Description:
    """The top file with the values of the whole craft: the values of the pieces first, in the
    order of `use`, then those of the top file. A replaced value is an `Override`."""
    pieces = list(pieces)
    values: dict[str, Any] = {}
    origins: dict[KeyPath, Origin] = {}
    spans: dict[KeyPath, Span] = {}
    overrides: list[Override] = []
    for source in (*pieces, top):
        for name, raw in named(source.data, "values").items():
            here = ("values", name)
            if origins.get(here) == source.origin(here):
                continue  # one piece file placed two times: one value
            if here in origins:
                overrides.append(Override(here, source.origin(here), origins[here]))
                for gone in [k for k in origins if k[:2] == here and len(k) > 2]:
                    del origins[gone]
                    del spans[gone]
            values[name] = raw
            origins.update((k, v) for k, v in source.origins.items() if k[:2] == here)
            spans.update((k, v) for k, v in source.spans.items() if k[:2] == here)
    if not pieces:
        return top
    data = dict(top.data)
    all_origins = {k: v for k, v in top.origins.items() if not (k[:1] == ("values",) and
                                                                 len(k) > 1)}
    all_origins.update(origins)
    all_spans = {k: v for k, v in top.spans.items() if k in all_origins}
    all_spans.update(spans)
    if values:
        data["values"] = values
        first = next(p for p in (top, *pieces) if ("values",) in p.origins)
        all_origins.setdefault(("values",), first.origin(("values",)))
        all_spans.setdefault(("values",), first.spans[("values",)])
    files: list[Path] = [f for p in pieces for f in p.files]
    return Description(top.top, data, all_origins, (*top.overrides, *overrides),
                       (*files, *top.files), all_spans)


def _shared(piece: Piece, top: Description) -> list[dict[str, Any]]:
    """The servos and the shafts of the top file that a mirrored piece names."""
    data = piece.description.data
    names: list[tuple[str, KeyPath]] = []
    for frame, spec in named(data, "frames").items():
        joint = spec.get("joint") if isinstance(spec, dict) else None
        if isinstance(joint, dict) and isinstance(joint.get("servo"), str):
            names.append(("servos", ("frames", frame, "joint", "servo")))
    for part, spec in named(data, "parts").items():
        if not isinstance(spec, dict):
            continue
        if isinstance(spec.get("shaft"), str):
            names.append(("shafts", ("parts", part, "shaft")))
        for flap, flap_spec in named(spec, "flaps").items():
            if isinstance(flap_spec, dict) and isinstance(flap_spec.get("servo"), str):
                names.append(("servos", ("parts", part, "flaps", flap, "servo")))
    errors: list[dict[str, Any]] = []
    for kind, path in names:
        node: Any = data
        for key in path:
            node = node[key]
        if node in named(data, kind) or node not in named(top.data, kind):
            continue
        word = kind[:-1]
        site = top.origin((kind, node)).text()
        errors.append(entry(piece.description, f"Shared{word.capitalize()}", path,
                            f"`{node}` is a {word} of the top file ({site}). The piece "
                            f"`{piece.use}` is placed with `mirror: true`: its two copies would "
                            f"share one {word}. Define the {word} in the piece: each copy gets "
                            f"its own ({node}_stbd, {node}_port)."))
    return errors


def _point_values(piece: Description) -> list[dict[str, Any]]:
    """The values of a piece that read a point."""
    errors: list[dict[str, Any]] = []
    for name, raw in named(piece.data, "values").items():
        try:
            reads = names_of(raw) if isinstance(raw, str) else frozenset()
        except FormulaError:
            continue  # the key check reports it
        if any("." in each for each in reads):
            errors.append(entry(piece, "Formula", ("values", name), "a value of a piece cannot "
                                "read a point: the values are one map for the whole craft, and "
                                "a point of a piece is in the axes of the piece. Write the "
                                "formula where the point is used, in a key or a cell of the "
                                "piece."))
    return errors


def _placed_twice(top: Description, first: str, second: str, name: str) -> dict[str, Any]:
    """The error of one piece file that the `use` entries `first` and `second` place, so that a
    thing (`name`) has one final name two times."""
    file = top.data["use"][second]["file"]
    return entry(top, "DuplicateName", ("use", second, "file"),
                 f"the piece file {file!r} is placed by the `use` entries `{first}` "
                 f"({top.origin(('use', first)).text()}) and `{second}` "
                 f"({top.origin(('use', second)).text()}): the two copies give the name "
                 f"`{name}` two times. A piece file is placed one time, or as a mirrored pair "
                 "with `mirror: true`. For a second such piece, copy the file and give its "
                 "things other names.")


def _clashes(top: Description, pieces: Iterable[Piece]) -> list[dict[str, Any]]:
    """A final name of a thing of a piece that the craft has already: a frame among the frames;
    a servo, a shaft or a part among the parts of the vessel (the rigid body included). Two
    things of one piece with one name are left to the check of the piece. One piece file that
    two `use` entries place with the same names gives one error at the second `use` entry."""
    pieces = list(pieces)
    files = {piece.use: piece.description.top for piece in pieces}
    twice: set[tuple[str, str]] = set()
    owners: dict[str, dict[str, tuple[str, str, str | None]]] = {"frames": {}, "vessel": {}}
    if ("body",) in top.origins:
        owners["vessel"]["body"] = ("the rigid body", top.origin(("body",)).text(), None)
    for kind, word in _THINGS:
        space = "frames" if kind == "frames" else "vessel"
        for name in named(top.data, kind):
            owners[space].setdefault(name, (f"{word} of the top file",
                                            top.origin((kind, name)).text(), None))
    errors: list[dict[str, Any]] = []
    for piece in pieces:
        for copy in piece.copies:
            for kind, word in _THINGS:
                space = "frames" if kind == "frames" else "vessel"
                for name in named(piece.description.data, kind):
                    final, path = copy.name(name), (kind, name)
                    site = piece.description.origin(path).text()
                    first = owners[space].get(final)
                    if first is None:
                        owners[space][final] = (f"{word} of the piece `{piece.use}`", site,
                                                piece.use)
                    elif (first[2] is not None and first[2] != piece.use
                          and files[first[2]] == files[piece.use]):
                        if (first[2], piece.use) not in twice:
                            twice.add((first[2], piece.use))
                            errors.append(_placed_twice(top, first[2], piece.use, final))
                    elif first[2] != piece.use:
                        errors.append(entry(
                            piece.description, "DuplicateName", path,
                            f"the name `{final}` is the name of {first[0]} ({first[1]}) and "
                            f"of {word} of the piece `{piece.use}` ({site}). The craft names "
                            "each thing by its name: give each one its own name."))
    return errors
