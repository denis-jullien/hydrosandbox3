"""The shape source: what a lifting part that is not typed holds in the place of its sections
(design 6.1, ruling W6 of the stage 3 plan).

A `Foil` or a `Strut` is typed (its `sections`) or has a shape source (`source=`). A kind of
source is a subclass of `ShapeSource` with a kind name: `class FoilSource(ShapeSource,
kind="foil_file")`. The reader of a document (`hydrosandbox.project.document`) finds the class
by the kind name among the subclasses of `ShapeSource` (`source_kinds`): the package keeps no
table of kinds (no global state). The part, the documents, the ids, the turn of a craft and the
flap readers use only the calls of `ShapeSource`. They know no kind.

A source is a value: it compares and hashes by value (a frozen dataclass does), and it goes
through `pickle` and `copy`. The craft compares parts with `==`.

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

from abc import ABC, abstractmethod
from collections.abc import Mapping
from types import MappingProxyType
from typing import Any, ClassVar, Self

from hydrosandbox.axes import Axes
from hydrosandbox.definition.shape import Shape
from hydrosandbox.errors import InvalidDefinition, UnknownKeys, nearest

SOURCE_KEYS = ("kind", "path", "sha256")
"""The keys of a source document that each kind has. `ShapeSource.values` may not use them."""

class ShapeSource(ABC):
    """What a lifting part that is not typed holds: the place where its shape comes from.

    A subclass gives its kind name in the class statement (`kind="..."`). It gives:

    - `path`, `sha256`: the path of the file as the craft file wrote it, and the SHA-256 of its
      bytes (64 hex digits).
    - `values()`: the values that the craft file gave, as plain data (texts, numbers, lists and
      mappings of them), with no key of `SOURCE_KEYS`. The document of the source and the shape
      id hold them.
    - `from_document(path, sha256, values)`: the source of a document (a class method). The
      reader of a saved craft calls it.
    - `shape(owner, name, declared_at)`: the shape of the part made from this source. `owner`
      names the part in an error (`foil 'wing'`), `name` is the part name (the name of the one
      element of a part that has no other element names), `declared_at` is the site of the part.
      The part calls it one time, at the first ask of `part.shape`.
    - `turned(axes)`: this source, written in a craft file in the axes `axes`, turned to body
      axes. The turn of a craft calls it (`hydrosandbox.definition.axes`). A source that holds
      no place in the axes of the craft file gives itself.
    - `flap_hinge(shape, eta)`: the hinge (a fraction of the chord) of a flap with no
      `hinge_x_over_c` from `eta[0]` to `eta[1]` on `shape` (the shape of this source). The flap
      readers call it through `hydrosandbox.definition.parts.flap_hinge`.
    - `flap_range(shape, span_m)`: the `eta` range `(from, to)` of a flap given by `span_m` (a
      tuple of `(element name, (from_m, to_m))`, ruling W10) on `shape`. The flap readers call
      it through `hydrosandbox.definition.parts.flap_range`.

    The part checks each value that these calls give (a range in [0, 1], a hinge in (0, 1), the
    flap rule of a foil).
    """

    kind: ClassVar[str]

    def __init_subclass__(cls, *, kind: str | None = None, **rest: Any) -> None:
        super().__init_subclass__(**rest)
        if kind is None:
            return
        known = _subclasses().get(kind)
        if known is not None and known is not cls:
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

    @abstractmethod
    def turned(self, axes: Axes) -> ShapeSource:
        """This source, written in the axes `axes`, turned to body axes."""

    @abstractmethod
    def flap_hinge(self, shape: Shape, eta: tuple[float, float]) -> float:
        """The hinge of a flap with no `hinge_x_over_c`, from `eta[0]` to `eta[1]`."""

    @abstractmethod
    def flap_range(
        self, shape: Shape, span_m: tuple[tuple[str, tuple[float, float]], ...]
    ) -> tuple[float, float]:
        """The `eta` range of a flap given by `span_m`."""


def _subclasses() -> dict[str, type[ShapeSource]]:
    """Each subclass of `ShapeSource` with a kind name, by kind name, at all depths."""
    found: dict[str, type[ShapeSource]] = {}
    waiting = list(ShapeSource.__subclasses__())
    while waiting:
        cls = waiting.pop(0)
        waiting += cls.__subclasses__()
        kind = cls.__dict__.get("kind")
        if isinstance(kind, str):
            found.setdefault(kind, cls)
    return found


def source_kinds() -> Mapping[str, type[ShapeSource]]:
    """The kinds of source, by kind name: each subclass of `ShapeSource` with a kind name. A
    read-only view, made at each call."""
    return MappingProxyType(_subclasses())


def source_document(source: ShapeSource) -> dict[str, Any]:
    """The document of `source` (module docstring): the kind, the path, the hash and the values
    of the source. Refuses a value with a key of `SOURCE_KEYS`."""
    values = dict(source.values())
    clash = [key for key in SOURCE_KEYS if key in values]
    if clash:
        raise InvalidDefinition(
            f"the shape source {source.kind!r} gives the value(s) {', '.join(clash)}; the keys "
            f"{', '.join(SOURCE_KEYS)} are for the kind, the path and the hash",
            data={"kind": source.kind, "keys": clash},
        )
    return {"kind": source.kind, "path": source.path, "sha256": source.sha256, **values}


def source_of_document(doc: Mapping[str, Any], path: str) -> ShapeSource:
    """The source of the source document `doc` at the place `path` of a document. Refuses a
    document that is not a mapping, has no kind, a path or a hash, or has a kind that no class
    registered (`UnknownKeys`, with the nearest kind name)."""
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
    kind = doc["kind"]
    kinds = _subclasses()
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
    return cls.from_document(doc["path"], doc["sha256"], values)
