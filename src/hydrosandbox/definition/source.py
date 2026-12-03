"""The shape source: what a lifting part that is not typed holds in the place of its sections
(design 6.1, ruling W6 of the stage 3 plan).

A `Foil` or a `Strut` is typed (its `sections`) or has a shape source (`source=`). A kind of
source is a subclass of `ShapeSource` with a kind name: `class FoilSource(ShapeSource,
kind="foil_file")`. The reader of a document (`hydrosandbox.project.document`) finds the class
by the kind name among the subclasses of `ShapeSource` (`source_kinds`): the package keeps no
table of kinds (no global state). Each class in that walk must have its own kind name: two
classes with one kind name, and a subclass that takes the kind name of its parent class (no
`kind=` of its own), are refused when a document is read (the message names the two classes).
The part, the documents, the ids, the turn of a craft and the flap readers use only the calls
of `ShapeSource`. They know no kind.

A source is a frozen value of plain values (texts, numbers, tuples of them): it compares and
hashes by value (a frozen dataclass does), and it goes through `pickle` and `copy`. The craft
compares parts with `==`, and a part hashes its source. Keep the read of a file out of the
fields (design 6.7).

The turn. A source written in a craft file in other axes is turned to body axes by `turned`
(the turn of a craft calls it). A source has a declaration site, `declared_at` (the line of the
craft file that made it; not in equality, in the hash, in a document or in an id). `turned`
writes the mark of the turn after the site of the source that it gives, the same text as for a
turned part (`hydrosandbox.axes.TURNED_MARK`; `is_turned` reads it). So `pickle`,
`copy` and `dataclasses.replace` keep the mark, as for a part. `turned` refuses a source that
has the mark, and `hs.Craft` in other axes refuses a part that holds one (`marked_objects`): a
second turn would put the numbers of the file in the place of body numbers. The reader of a
craft document in other axes marks each source of the document (`marked_source`).

The document of a source (`source_document`) is a mapping of plain data:

- `"kind"`: the kind name;
- `"path"`: the path of the file as the craft file wrote it;
- `"sha256"`: the SHA-256 of the bytes of the file, 64 hex digits;
- the values that the craft file gave (`ShapeSource.values`): for example the elements, the
  place `at_m` and the incidence of a part of a `.foil` file.

It holds no laws and no points of the file. The shape layer of a craft holds the kind, the hash
and the values; the path is in the whole id only (`hydrosandbox.project.document`). So a file
that moves to another folder with the same bytes keeps the shape id.
"""

from __future__ import annotations

import copy
from abc import ABC, abstractmethod
from collections.abc import Mapping
from types import MappingProxyType
from typing import Any, ClassVar, Self

from hydrosandbox._site import absolute_path
from hydrosandbox.axes import Axes, has_mark, marked
from hydrosandbox.definition.shape import Shape
from hydrosandbox.errors import HsError, InvalidDefinition, UnknownKeys, nearest

SOURCE_KEYS = ("kind", "path", "sha256")
"""The keys of a source document that each kind has. `ShapeSource.values` may not use them."""

DOCUMENT_KEYS = ("type", "format", "declared_at")
"""The keys that the document layer reads in each mapping of a document
(`hydrosandbox.project.document`: the record type, the format and the declaration site). A key
of a source document may not be one of them: `"type"` would make the source document a record,
and the identity of a document drops `"declared_at"`."""


class ShapeSource(ABC):
    """What a lifting part that is not typed holds: the place where its shape comes from.

    A subclass gives its kind name in the class statement (`kind="..."`). It gives:

    - `path`, `sha256`: the path of the file as the craft file wrote it, and the SHA-256 of its
      bytes (64 hex digits).
    - `declared_at`: the declaration site of the source (module docstring, "The turn"). Not in
      equality, in the hash, in the document or in an id.
    - `values()`: the values that the craft file gave, as plain data (texts, numbers, lists and
      mappings of them), with no key of `SOURCE_KEYS`. The document of the source and the shape
      id hold them.
    - `from_document(path, sha256, values)`: the source of a document (a class method). The
      reader of a saved craft calls it.
    - `shape(owner, name, declared_at)`: the shape of the part made from this source. `owner`
      names the part in an error (`foil 'wing'`), `name` is the part name (the name of the one
      element of a part that has no other element names), `declared_at` is the site of the part.
      The part calls it one time, at the first ask of `part.shape`.
    - `to_body_axes(axes)`: this source, written in a craft file in the axes `axes`, with its
      places and directions in body axes. A source that holds no place in the axes of the craft
      file gives itself. Only `turned` calls it: the turn of a craft calls `turned`
      (`hydrosandbox.definition.axes`), which refuses a second turn and marks the result
      (module docstring). It must be pure and give an equal value on each call.
    - `flap_hinge(shape, eta)`: the hinge (a fraction of the chord) of a flap with no
      `hinge_x_over_c` from `eta[0]` to `eta[1]` on `shape` (the shape of this source). The flap
      readers call it through `hydrosandbox.definition.parts.flap_hinge`.
    - `flap_range(shape, span_m)`: the `eta` range `(from, to)` of a flap given by `span_m` (a
      tuple of `(element name, (from_m, to_m))`, ruling W10) on `shape`. The flap readers call
      it through `hydrosandbox.definition.parts.flap_range`.

    The part checks each value that these calls give (a range in [0, 1], a hinge in (0, 1), the
    flap rule of a foil).

    A source is a frozen value of plain values (module docstring): use a frozen dataclass with no
    `__slots__`, and declare `declared_at` as a field with `compare=False` and the site of the
    call as its default (`hydrosandbox._site.caller_site`), as the parts do. Make `values()` from
    the fields, never from `__dict__`.
    """

    kind: ClassVar[str]
    _kind_refused: ClassVar[bool] = False
    """True on a class whose class statement was refused (`__init_subclass__`)."""

    def __init_subclass__(cls, *, kind: str | None = None, **rest: Any) -> None:
        super().__init_subclass__(**rest)
        if kind is None:
            return
        known = _subclasses().get(kind)
        if known is not None and known is not cls:
            # The class object lives on until the garbage collector frees it, and the walk of
            # the subclasses sees it: the mark makes the walk skip it.
            cls._kind_refused = True
            raise InvalidDefinition(
                f"a shape source kind {kind!r} is the class {known.__module__}."
                f"{known.__qualname__}; give the class {cls.__qualname__} another kind name",
                data={"kind": kind},
            )
        cls.kind = kind

    path: str
    """The path of the file as the craft file wrote it. A subclass sets it (for example as a
    field of a frozen dataclass)."""

    sha256: str
    """The SHA-256 of the bytes of the file: 64 hex digits. A subclass sets it."""

    declared_at: str
    """The declaration site of the source. A subclass sets it (a field with `compare=False`).
    `turned` writes the mark of the turn after it."""

    @abstractmethod
    def values(self) -> Mapping[str, Any]:
        """The values that the craft file gave, as plain data."""

    @classmethod
    @abstractmethod
    def from_document(cls, path: str, sha256: str, values: Mapping[str, Any]) -> Self:
        """The source of a document: the inverse of `source_document`."""

    @abstractmethod
    def shape(self, owner: str, name: str, declared_at: str) -> Shape:
        """The shape of the part made from this source."""

    def turned(self, axes: Axes) -> ShapeSource:
        """This source, written in a craft file in the axes `axes`, turned to body axes: the
        source that `to_body_axes` gives, with the mark of the turn after its site (`is_turned`;
        a copy, so the source of the person stays as it is). A source that has the mark is
        refused (`InvalidDefinition`): it is in body axes already. A kind does not change this
        call."""
        if is_turned(self):
            raise InvalidDefinition(
                f"the shape source {self.kind!r} ({self.path}) is in body axes already (it came "
                f"from a part of a craft in other axes, or of a loaded craft document), and the "
                f"axes {tuple(axes)} would turn it a second time; give the source as the craft "
                "file writes it",
                data={"kind": self.kind, "path": self.path, "axes": list(axes)},
            )
        made = self.to_body_axes(axes)
        if not isinstance(made, ShapeSource):  # pyright: ignore[reportUnnecessaryIsInstance]
            raise InvalidDefinition(
                f"the shape source {self.kind!r} gives a {type(made).__name__} for the axes "
                f"{tuple(axes)}, not a shape source",
                data={"kind": self.kind, "type": type(made).__name__},
            )
        return marked_source(made)

    @abstractmethod
    def to_body_axes(self, axes: Axes) -> ShapeSource:
        """This source, written in the axes `axes`, with its places and directions in body
        axes (class docstring). Only `turned` calls it."""

    @abstractmethod
    def flap_hinge(self, shape: Shape, eta: tuple[float, float]) -> float:
        """The hinge of a flap with no `hinge_x_over_c`, from `eta[0]` to `eta[1]`."""

    @abstractmethod
    def flap_range(
        self, shape: Shape, span_m: tuple[tuple[str, tuple[float, float]], ...]
    ) -> tuple[float, float]:
        """The `eta` range of a flap given by `span_m`."""


def is_turned(source: ShapeSource) -> bool:
    """True when the site of `source` has the mark of the turn: it is in body axes already
    (module docstring)."""
    return has_mark(getattr(source, "declared_at", None))


def marked_source(source: ShapeSource) -> ShapeSource:
    """`source` with the mark of the turn after its site (module docstring): `source` itself when
    it has the mark, else a copy of it with the mark (the source of the person stays as it is).
    The reader of a craft document in other axes calls it: the sources of such a document are in
    body axes already."""
    if is_turned(source):
        return source
    made = copy.copy(source)
    object.__setattr__(made, "declared_at", marked(str(getattr(source, "declared_at", ""))))
    return made


def read_from(source: ShapeSource, folder: str) -> ShapeSource:
    """`source` with its file read from `folder`: a copy with `located` set to the path of the
    source from `folder` (an absolute path stays as it is), when the source has a field `located`
    that is empty (a source of a document). Another source is given as it is. The reader of a
    saved project calls it (`hs.Project.load`, `files_from`): the path of a document is as the
    craft file wrote it, from the folder of the craft file (stage 3, Task 9)."""
    if getattr(source, "located", None) != "":
        return source
    made = copy.copy(source)
    object.__setattr__(made, "located", absolute_path(source.path, folder))
    return made


def _subclasses() -> dict[str, type[ShapeSource]]:
    """Each subclass of `ShapeSource` with a kind name of its own, by kind name, at all depths;
    the first class of a kind name only (`__init_subclass__` refuses a second one)."""
    found: dict[str, type[ShapeSource]] = {}
    waiting = list(ShapeSource.__subclasses__())
    while waiting:
        cls = waiting.pop(0)
        if cls.__dict__.get("_kind_refused") is True:
            continue
        waiting += cls.__subclasses__()
        kind = cls.__dict__.get("kind")
        if isinstance(kind, str):
            found.setdefault(kind, cls)
    return found


def _name(cls: type) -> str:
    return f"{cls.__module__}.{cls.__qualname__}"


def _not_a_value(cls: type) -> InvalidDefinition | None:
    """The refusal of a kind class that does not compare and hash by value (no `__eq__` of its
    own or of a parent kind class, or no hash: a dataclass with `eq=False`, a dataclass that is
    not frozen, a plain class), or None. The craft compares parts with `==` and a part hashes its
    source, so such a class breaks the round trip of a document with no error."""
    if cls.__eq__ is not object.__eq__ and cls.__hash__ is not None:
        return None
    return InvalidDefinition(
        f"the shape source class {_name(cls)} does not compare and hash by value; make it a "
        f"frozen dataclass (@dataclass(frozen=True) class {cls.__qualname__}(...))",
        data={"class": _name(cls)},
    )


def _kinds() -> dict[str, type[ShapeSource]]:
    """Each subclass of `ShapeSource` with a kind name, by kind name, at all depths. Refuses
    (`InvalidDefinition`, with the two classes) two classes with one kind name, a subclass
    with no kind name of its own that takes the kind name of a parent class (a document of it
    would read back as the parent class), and a kind class that does not compare and hash by
    value (`_not_a_value`)."""
    found: dict[str, type[ShapeSource]] = {}
    seen: set[type[ShapeSource]] = set()
    waiting = list(ShapeSource.__subclasses__())
    while waiting:
        cls = waiting.pop(0)
        if cls in seen or cls.__dict__.get("_kind_refused") is True:
            continue
        seen.add(cls)
        waiting += cls.__subclasses__()
        own = cls.__dict__.get("kind")
        if isinstance(own, str):
            known = found.get(own)
            if known is not None and known is not cls:
                raise InvalidDefinition(
                    f"the shape source classes {_name(known)} and {_name(cls)} have one kind "
                    f"name {own!r}; give each class its own kind name",
                    data={"kind": own, "classes": [_name(known), _name(cls)]},
                )
            fault = _not_a_value(cls)
            if fault is not None:
                raise fault
            found[own] = cls
            continue
        inherited = getattr(cls, "kind", None)
        if isinstance(inherited, str):
            holder = next(base for base in cls.__mro__ if base.__dict__.get("kind") == inherited)
            raise InvalidDefinition(
                f"the shape source class {_name(cls)} has no kind name of its own and takes the "
                f"kind name {inherited!r} of the class {_name(holder)}: a document of it would "
                f"read back as {holder.__qualname__}; give it its own kind name "
                f"(class {cls.__qualname__}(..., kind=\"...\"))",
                data={"kind": inherited, "classes": [_name(cls), _name(holder)]},
            )
    return found


def source_kinds() -> Mapping[str, type[ShapeSource]]:
    """The kinds of source, by kind name: each subclass of `ShapeSource` with a kind name. A
    read-only view, made at each call. Refuses the faults of `_kinds` (two classes with one kind
    name, a subclass with the kind name of its parent)."""
    return MappingProxyType(_kinds())


def source_document(source: ShapeSource) -> dict[str, Any]:
    """The document of `source` (module docstring): the kind, the path, the hash and the values
    of the source. Refuses a source whose class has no kind name of its own (it would read back
    as its parent class) or does not compare and hash by value (`_not_a_value`), and a value with
    a key of `SOURCE_KEYS` or `DOCUMENT_KEYS`."""
    cls = type(source)
    if not isinstance(cls.__dict__.get("kind"), str):
        raise InvalidDefinition(
            f"the shape source class {_name(cls)} has no kind name of its own; give it one "
            f"(class {cls.__qualname__}(..., kind=\"...\"))",
            data={"class": _name(cls)},
        )
    fault = _not_a_value(cls)
    if fault is not None:
        raise fault
    values = dict(source.values())
    clash = [key for key in (*SOURCE_KEYS, *DOCUMENT_KEYS) if key in values]
    if clash:
        raise InvalidDefinition(
            f"the shape source {source.kind!r} gives the value(s) {', '.join(clash)}; the keys "
            f"{', '.join(SOURCE_KEYS)} are for the kind, the path and the hash, and the keys "
            f"{', '.join(DOCUMENT_KEYS)} are for the document",
            data={"kind": source.kind, "keys": clash},
        )
    return {"kind": source.kind, "path": source.path, "sha256": source.sha256, **values}


def source_of_document(doc: Mapping[str, Any], path: str) -> ShapeSource:
    """The source of the source document `doc` at the place `path` of a document. Refuses a
    document that is not a mapping, has no kind, a path or a hash, has a key of
    `DOCUMENT_KEYS`, or has a kind that no class registered (`UnknownKeys`, with the nearest kind
    name), and the faults of the kinds (`_kinds`). An error of the class while it reads the
    document is an error of this package with `path`: an `HsError` keeps its kind, another
    exception becomes `InvalidDefinition`."""
    if not isinstance(doc, Mapping):  # pyright: ignore[reportUnnecessaryIsInstance]
        raise InvalidDefinition(
            f"{path}: a {type(doc).__name__}, give a shape source document (a mapping with a kind)",
            data={"path": path},
        )
    missing = [key for key in SOURCE_KEYS if key not in doc]
    if missing:
        raise InvalidDefinition(
            f"{path}: the shape source has no {', '.join(missing)}",
            data={"path": path, "missing": missing},
        )
    reserved = [key for key in DOCUMENT_KEYS if key in doc]
    if reserved:
        raise InvalidDefinition(
            f"{path}: the shape source has the key(s) {', '.join(reserved)}; the keys "
            f"{', '.join(DOCUMENT_KEYS)} are for the document, not for a source",
            data={"path": path, "keys": reserved},
        )
    kind = doc["kind"]
    kinds = _kinds()
    cls = kinds.get(kind) if isinstance(kind, str) else None
    if cls is None:
        known = sorted(kinds)
        near = nearest(str(kind), known)
        hint = f"; did you mean {near}?" if near is not None else ""
        raise UnknownKeys(
            f"{path}.kind: unknown shape source kind {kind!r}{hint}",
            data={"path": f"{path}.kind", "unknown": [str(kind)], "nearest": near,
                  "known": known},
        )
    values = {key: value for key, value in doc.items() if key not in SOURCE_KEYS}
    try:
        made = cls.from_document(doc["path"], doc["sha256"], values)
    except HsError as error:
        if error.data.get("path"):
            raise
        raise type(error)(f"{path}: {error.message}",
                          data={**error.data, "path": path}) from error
    except Exception as error:  # an error of the class: give the path in the document
        raise InvalidDefinition(
            f"{path}: the shape source kind {kind!r} cannot read its document: "
            f"{type(error).__name__}: {error}",
            data={"path": path, "kind": kind, "error": type(error).__name__},
        ) from error
    if not isinstance(made, cls):
        raise InvalidDefinition(
            f"{path}: the shape source kind {kind!r} gives a {type(made).__name__}, not a "
            f"{cls.__qualname__}",
            data={"path": path, "kind": kind},
        )
    return made
