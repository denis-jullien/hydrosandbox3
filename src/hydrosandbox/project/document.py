"""Documents: each definition object as plain data, and back; identity and compare.

A document is a dictionary of plain values: `str`, `int`, `float`, `bool`, `None`, lists and
dictionaries. `json.dumps` writes it with no custom encoder. Each record has the key `"type"`,
the name of its class. A tuple becomes a list; it comes back as a tuple.

- A part, a `Body`, a `Section`, a `Flap`, an `Airfoil`, a handle, a `Solve`, a `PartMesh`, a
  `PartChange`, an `ImportReport`, a `PartDeviation`, a `SourceFile`, a CAD `Binding`, a
  `LiftingBinding`, a `PodBinding`, a `SolidInfo`, an `AxesMap`, a case (`Captive`,
  `Prescribed`), a `SineGust` and a law (`Hold`, `Sine`, `Step`, `Samples`) give one key per
  dataclass field. A handle is its kind and its fields: `{"type": "Signal", "part": ...,
  "name": ..., "unit": ...}`. The `motion` and `angles` of a case are lists of `[key, value]`
  pairs. The `parts` of a `Solve` are a list of `[part name, PartMesh or PartChange]` pairs.
  A `Solve`, an `ImportReport`, a `Binding` and a case also give `"format"`; `from_document`
  requires it in a top-level document only.
- A `FrameTree` gives `"joints"`: one `Joint` record per frame, in the order of declaration.
- A `Craft` gives `"format"`, `"name"`, `"axes"` (the three axis words), `"body"`, `"parts"`
  (a list, in the order of the craft), `"frames"` and `"declared_at"`. A document of the old
  form (`"type": "Craft"`, a NamedTuple of parts with the body in it) is refused with a
  message that says so.
- A `Body` gives its mass, its centre of gravity and its inertia. It does not keep the radii of
  gyration: a body from radii has the document of the same body from its inertia.

`Solve.free_wake_m` is a number, `null` (None) or the text `"inf"` (`math.inf`; JSON has no
infinity). The `tables` of a `Solve` hold the keys and the `digest` of each table and no array:
`from_document` does not read a `Solve` document with tables.

`declared_at` is written. `from_document` gives it back to each record; a record with no
`declared_at` gets the text `"document"`. `identity` and `compare` do not read it.

The document rule (so that a field added later breaks no saved file and changes no identity):

- `to_document` writes every field: a file says all it knows.
- On read, a field that has a default in its record is optional; a missing one takes the
  default, or the value of `_ABSENT` when the field is in that table.
  A field with no default is required (`MissingKeys`). An unknown field is refused.
- `identity` does not read a field that is at its default value (for a field of `_ABSENT`: at
  the value of that table). `compare` gives no line for a field that is missing on one side and
  at that value on the other.

Paths name a place in a document: `body.mass_kg`, `parts[front_foil].sections[0]`. A list of
records that each have a different `name` is indexed by the name; a list of joints by the frame
name; the part meshes of a solve by the part name; any other list by the position.
"""

from __future__ import annotations

import dataclasses
import hashlib
import json
import math
from collections.abc import Callable, Mapping, Sequence
from types import MappingProxyType
from typing import Any, cast, get_args

from hydrosandbox.axes import Axes, axes_of
from hydrosandbox.cad.binding import Binding, LiftingBinding, PodBinding
from hydrosandbox.cad.session import AxesMap, SolidInfo
from hydrosandbox.case.cases import Captive, Prescribed, SineGust
from hydrosandbox.case.laws import Hold, Samples, Sine, Step
from hydrosandbox.definition.airfoil import Airfoil
from hydrosandbox.definition.craft import Craft
from hydrosandbox.definition.frames import FrameTree, Joint
from hydrosandbox.definition.parts import Body, Flap, OpenWater, Part, Propeller, Section
from hydrosandbox.definition.section_table import SectionTable
from hydrosandbox.errors import HsError, InvalidDefinition, MissingKeys, UnknownKeys, nearest
from hydrosandbox.handles import Control, Frame, Quantity, Signal
from hydrosandbox.mesh.import_report import ImportReport, PartDeviation, SourceFile
from hydrosandbox.mesh.solve import PartChange, PartMesh, Solve

FORMAT_VERSION = 1
"""The format of a craft document, a solve document, an import report document, a CAD binding
document and a case document that this version writes and reads. A change of the default value
of a record field needs a new format: a document without the field, and the identity of each
document with the field at its default, then mean another value. A new field keeps the format
when a document with no field means the behaviour of before the field (`_ABSENT`).
`Solve.wake_core` (it came in as `Lattice.wake_core`, commit 8b47c13) has a default that is not
the behaviour of before it: a solve document with no field reads as 1.0 (the core), in format
1. This stays as it is. Its question is open and waits for Denis (design 19.31, amendment 1)."""

_ABSENT: Mapping[tuple[str, str], object] = MappingProxyType({})
"""The value that a document with no such field means: the behaviour of before the field. The
key is the record type and the field. `from_document` gives this value to a missing field, and
`identity` and `compare` leave a field out when it has this value (in place of the dataclass
default)."""

_INF = "inf"
"""`Solve.free_wake_m` `math.inf` in a document (JSON has no infinity)."""

_SITE = "declared_at"
_NO_SITE = "document"
"""The declaration site of a record whose document has no `declared_at`."""

_RECORDS: Mapping[str, type] = MappingProxyType({
    kind.__name__: kind
    for kind in (
        *get_args(Part),
        Body,
        Section,
        Flap,
        OpenWater,
        Airfoil,
        Signal,
        Control,
        Quantity,
        Frame,
        Solve,
        PartMesh,
        PartChange,
        ImportReport,
        PartDeviation,
        SourceFile,
        Binding,
        LiftingBinding,
        PodBinding,
        SolidInfo,
        AxesMap,
        Captive,
        Prescribed,
        SineGust,
        Hold,
        Sine,
        Step,
        Samples,
    )
})
"""The records that convert field by field: type name to class. Read-only."""

_TYPES: tuple[str, ...] = (*_RECORDS, "Craft", "FrameTree", "Joint")

_OLD_TYPES = ("Vessel",)
"""The record types of the old form of a craft document (before `hs.Craft`): refused with a
message that says so."""

_FORMATTED: Mapping[type, str] = MappingProxyType({
    Solve: "solve",
    ImportReport: "import report",
    Binding: "CAD binding",
    Captive: "case",
    Prescribed: "case",
})
"""The records that give `"format"`, with the text of their document in an error. Read-only."""


def _has_default(item: dataclasses.Field[Any]) -> bool:
    return (
        item.default is not dataclasses.MISSING or item.default_factory is not dataclasses.MISSING
    )


_KINDS = ("fixed", "revolute")


# To a document


def to_document(obj: object) -> dict[str, Any]:
    """The document of a definition object: a part, a `Body`, a `Section`, a `Flap`, an
    `Airfoil`, a handle, a `FrameTree`, a `Craft`, a `Solve`, a `PartMesh`, an `ImportReport`, a
    `PartDeviation`, a `SourceFile`, a record of a CAD binding (`Binding`, `LiftingBinding`,
    `PodBinding`, `SolidInfo`, `AxesMap`), a case (`Captive`, `Prescribed`), a `SineGust` or a
    law (`Hold`, `Sine`, `Step`, `Samples`).

    A `SectionTable` also has a document, with its `digest` and no array, and so has a `Solve`
    with tables. `from_document` does not read them back. A `Propeller` with no open-water
    record has no `"open_water"` key."""
    if isinstance(obj, Craft):
        return {
            "type": "Craft",
            "format": FORMAT_VERSION,
            "name": obj.name,
            "axes": list(obj.axes),
            "body": to_document(obj.body),
            "parts": [to_document(part) for part in obj.parts],
            "frames": to_document(obj.frames),
            _SITE: obj.declared_at,
        }
    if isinstance(obj, FrameTree):
        joints = (obj.joint(frame) for frame in obj.frames())
        return {
            "type": "FrameTree",
            "joints": [_joint_document(joint) for joint in joints if joint is not None],
        }
    if isinstance(obj, SectionTable):
        return _table_document(obj)
    kind = type(obj)
    if _RECORDS.get(kind.__name__) is not kind:
        raise InvalidDefinition(
            f"{kind.__name__} has no document form; give one of {', '.join(_TYPES[:-1])}",
            data={"type": kind.__name__, "known": list(_TYPES[:-1])},
        )
    doc: dict[str, Any] = {"type": kind.__name__}
    if kind in _FORMATTED:
        doc["format"] = FORMAT_VERSION
    for item in dataclasses.fields(cast(Any, obj)):
        value = getattr(obj, item.name)
        if kind is Solve and item.name == "parts" and value is not None:
            parts = cast(Mapping[str, PartMesh | PartChange], value)
            doc["parts"] = [[name, to_document(mesh)] for name, mesh in parts.items()]
            continue
        if kind is Solve and item.name == "tables" and value is not None:
            tables = cast(tuple[SectionTable, ...], value)
            doc["tables"] = [_table_document(table) for table in tables]
            continue
        if kind is Propeller and item.name == "open_water" and value is None:
            continue  # a propeller with no open-water record has the document of before
        doc[item.name] = _value(value)
    if kind is Solve and doc["free_wake_m"] == math.inf:
        doc["free_wake_m"] = _INF  # JSON has no infinity
    return doc


def _table_document(table: SectionTable) -> dict[str, Any]:
    """The document of a section table: its keys and its `digest`, no array. The digest names
    the file that was used (design 19.36: the identity holds the hash of a table, not its
    arrays). A document with a table cannot be read back: the arrays are in the file."""
    return {
        "section": table.section,
        "name": table.name,
        "hinge_x_over_c": table.hinge_x_over_c,
        "tool": table.tool,
        "n_crit": table.n_crit,
        "trip_x_over_c": table.trip_x_over_c,
        "digest": table.digest,
    }


def _joint_document(joint: Joint) -> dict[str, Any]:
    doc: dict[str, Any] = {
        "type": "Joint",
        "kind": joint.kind,
        "frame": to_document(joint.frame),
        "parent": to_document(joint.parent),
        "at_m": _value(joint.at_m),
    }
    if joint.axis is None or joint.angle is None:
        doc["rotation"] = _value(joint.rotation)
    else:
        doc["axis"] = _value(joint.axis)
        doc["angle"] = to_document(joint.angle)
    doc[_SITE] = joint.declared_at
    return doc


def _value(value: object) -> Any:
    """A field value as plain data. A NumPy scalar becomes a Python `int` or `float`."""
    if value is None or isinstance(value, bool | str):
        return value
    if isinstance(value, int):
        return int(value)
    if isinstance(value, float):
        return float(value)
    if hasattr(value, "dtype") and hasattr(value, "item"):  # a NumPy scalar
        return _value(cast(Any, value).item())
    if isinstance(value, tuple | list):
        return [_value(item) for item in cast(Sequence[object], value)]
    return to_document(value)


# From a document


def from_document(doc: Mapping[str, Any]) -> Any:
    """The object of a document: the inverse of `to_document`.

    A craft comes back as a `Craft`; its parts are a tuple in the order of the document.
    Errors name the path in the document: `UnknownKeys` for an unknown type or field (with the
    nearest name), `MissingKeys` for a missing field, `InvalidDefinition` for a craft,
    solve, import report, CAD binding or case format that is not
    `FORMAT_VERSION`, and for a document of the old form (`"type": "Craft"`). A check of a
    record keeps its own error kind.
    """
    return _decode(doc, "")


def _decode(doc: object, path: str) -> Any:
    record = _record(doc, path)
    kind = _type_of(record, path)
    if kind == "Craft":
        return _craft(record, path)
    if kind == "FrameTree":
        return _tree(record, path)
    if kind == "Joint":
        raise InvalidDefinition(
            f"{_where(path)}: a Joint document is read only in the joints of a FrameTree",
            data={"path": path, "type": kind},
        )
    cls = _RECORDS[kind]
    fields = [item for item in dataclasses.fields(cls) if item.name != _SITE]
    names = [item.name for item in dataclasses.fields(cls)]
    required = [item.name for item in fields if not _has_default(item)]
    optional = [item.name for item in fields if _has_default(item)]
    if _SITE in names:
        optional.append(_SITE)
    if cls in _FORMATTED:  # the format is required at the top level only
        if not path or "format" in record:
            _format(record, path, _FORMATTED[cls])
        optional.append("format")
    _keys(record, path, required, optional)
    given = [item.name for item in fields if item.name in record]
    values = {name: _plain(record[name], _child(path, name)) for name in given}
    for (type_name, name), absent in _ABSENT.items():
        if type_name == kind and name not in record:
            values[name] = absent
    for item in fields:  # a missing record field reads as its default with `_ABSENT` applied
        if item.name not in record and dataclasses.is_dataclass(item.default):
            plain = _value(item.default)
            if _before(plain) != plain:
                values[item.name] = _decode(_before(plain), _child(path, item.name))
    if cls is Solve and values.get("free_wake_m") == _INF:
        values["free_wake_m"] = math.inf
    if _SITE in names:
        values[_SITE] = _site(record, path)
    return _built(path, lambda: cls(**values))


def _plain(value: object, path: str) -> Any:
    """A field value from a document: a record, a tuple of values, or the value itself."""
    if isinstance(value, Mapping):
        return _decode(value, path)
    if isinstance(value, list | tuple):
        items = cast(Sequence[object], value)
        keys, by_name = _list_keys(items)
        if by_name and not isinstance(items[0], Mapping):  # (part name, record) pairs
            pairs = cast(Sequence[Sequence[object]], items)
            return tuple(
                (pair[0], _plain(pair[1], f"{path}[{key}]"))
                for key, pair in zip(keys, pairs, strict=True)
            )
        return tuple(_plain(item, f"{path}[{key}]") for key, item in zip(keys, items, strict=True))
    return value


def _format(record: Mapping[str, Any], path: str, what: str) -> None:
    """Refuse a document with no `format`, or with a format that is not `FORMAT_VERSION`."""
    if "format" not in record:
        raise _missing(path, ["format"])
    version = record["format"]
    if isinstance(version, bool) or version != FORMAT_VERSION:
        raise InvalidDefinition(
            f"{_where(path)}: {what} document format {version!r}; this version of hydrosandbox "
            f"reads format {FORMAT_VERSION}",
            data={"path": path, "format": version, "expected": FORMAT_VERSION},
        )


def _craft(record: Mapping[str, Any], path: str) -> Craft:
    _format(record, path, "craft")
    _keys(record, path, ["format", "name", "body", "parts", "frames"], ["axes", _SITE])
    axes_path, parts_path = _child(path, "axes"), _child(path, "parts")
    words = _list(record.get("axes", list(Axes.BODY)), axes_path)
    axes = _built(axes_path, lambda: axes_of(cast(list[str], words)))
    body_path = _child(path, "body")
    body = _decode(record["body"], body_path)
    if not isinstance(body, Body):
        raise InvalidDefinition(
            f"{body_path}: a {type(body).__name__} document, give a Body",
            data={"path": body_path, "type": type(body).__name__},
        )
    items = _list(record["parts"], parts_path)
    keys, _ = _list_keys(items)
    parts = [_decode(item, f"{parts_path}[{key}]") for key, item in zip(keys, items, strict=True)]
    frames_path = _child(path, "frames")
    tree = _decode(record["frames"], frames_path)
    if not isinstance(tree, FrameTree):
        raise InvalidDefinition(
            f"{frames_path}: a {type(tree).__name__} document, give a FrameTree",
            data={"path": frames_path, "type": type(tree).__name__},
        )
    site = _site(record, path)
    return _built(
        path,
        lambda: Craft(
            record["name"], parts, body=body, axes=axes, frames=tree, declared_at=site
        ),
    )


def _tree(record: Mapping[str, Any], path: str) -> FrameTree:
    _keys(record, path, ["joints"], [])
    joints_path = _child(path, "joints")
    items = _list(record["joints"], joints_path)
    tree = FrameTree()
    keys, _ = _list_keys(items)
    for key, item in zip(keys, items, strict=True):
        _joint(tree, item, f"{joints_path}[{key}]")
    return tree


def _joint(tree: FrameTree, doc: object, path: str) -> None:
    record = _record(doc, path)
    kind = _type_of(record, path)
    if kind != "Joint":
        raise InvalidDefinition(
            f"{path}: a {kind} document in the joints of a FrameTree; give a Joint",
            data={"path": path, "type": kind},
        )
    if "kind" not in record:
        raise _missing(path, ["kind"])
    joint_kind = record["kind"]
    if joint_kind not in _KINDS:
        raise _unknown(path, "joint kind", [str(joint_kind)], _KINDS)
    shape = ["rotation"] if joint_kind == "fixed" else ["axis", "angle"]
    _keys(record, path, ["kind", "frame", "parent", "at_m", *shape], [_SITE])
    frame = _handle(record, "frame", path)
    parent = _handle(record, "parent", path)
    at_m = _plain(record["at_m"], _child(path, "at_m"))
    site = _site(record, path)
    if joint_kind == "fixed":
        rotation = _plain(record["rotation"], _child(path, "rotation"))
        _built(
            path,
            lambda: tree.fixed(
                frame.name, parent=parent, at_m=at_m, rotation=rotation, declared_at=site
            ),
        )
        return
    axis = _plain(record["axis"], _child(path, "axis"))
    angle = _plain(record["angle"], _child(path, "angle"))
    _built(
        path,
        lambda: tree.revolute(
            frame.name, parent=parent, at_m=at_m, axis=axis, angle=angle, declared_at=site
        ),
    )


def _handle(record: Mapping[str, Any], key: str, path: str) -> Frame:
    where = _child(path, key)
    frame = _plain(record[key], where)
    if not isinstance(frame, Frame):
        raise InvalidDefinition(
            f"{where}: a {type(frame).__name__}, give a Frame document",
            data={"path": where, "type": type(frame).__name__},
        )
    return frame


# Checks of a document


def _where(path: str) -> str:
    return path if path else "document"


def _child(path: str, key: str) -> str:
    return f"{path}.{key}" if path else key


def _record(doc: object, path: str) -> Mapping[str, Any]:
    if not isinstance(doc, Mapping):
        raise InvalidDefinition(
            f"{_where(path)}: a {type(doc).__name__}, give a record (a mapping with a type)",
            data={"path": path, "given": type(doc).__name__},
        )
    return cast(Mapping[str, Any], doc)


def _list(value: object, path: str) -> list[object]:
    if not isinstance(value, list | tuple):
        raise InvalidDefinition(
            f"{path}: a {type(value).__name__}, give a list",
            data={"path": path, "given": type(value).__name__},
        )
    return list(cast(Sequence[object], value))


_NOT_READ = ("SectionTable",)
"""The record types that have a document but that `from_document` does not read. A `Solve`
document with tables is not read either (`_type_of`)."""


def _type_of(record: Mapping[str, Any], path: str) -> str:
    if "type" not in record:
        raise _missing(path, ["type"])
    kind = record["type"]
    if kind in _NOT_READ or (kind == "Solve" and record.get("tables") is not None):
        raise InvalidDefinition(
            f"{_where(path)}: a {kind} document holds the digests of its section tables, not the "
            "tables. The tables are files: make the record again with "
            "`hs.read_section_tables(folder)` and `hs.Solve(..., tables=...)`",
            data={"path": path, "type": kind},
        )
    if kind in _OLD_TYPES:
        raise InvalidDefinition(
            f"{_where(path)}: a {kind} document is of the old form, before hs.Craft (a "
            "NamedTuple of parts with the body in it); make the document again from its "
            "define.py: hs.Project(craft, solve).save(folder)",
            data={"path": path, "type": kind},
        )
    if not isinstance(kind, str) or kind not in _TYPES:
        raise _unknown(path, "type", [str(kind)], _TYPES)
    return kind


def _keys(
    record: Mapping[str, Any], path: str, required: Sequence[str], optional: Sequence[str]
) -> None:
    known = (*required, *optional)
    unknown = [str(key) for key in record if key != "type" and key not in known]
    if unknown:
        raise _unknown(path, "field", unknown, known)
    missing = [key for key in required if key not in record]
    if missing:
        raise _missing(path, missing)


def _unknown(path: str, what: str, unknown: list[str], known: Sequence[str]) -> UnknownKeys:
    near = [nearest(key, known) for key in unknown]
    shown = ", ".join(
        f"{key}; did you mean {hint}?" if hint is not None else key
        for key, hint in zip(unknown, near, strict=True)
    )
    return UnknownKeys(
        f"{_where(path)}: unknown {what} {shown}",
        data={"path": path, "unknown": unknown, "nearest": near, "known": list(known)},
    )


def _missing(path: str, missing: list[str]) -> MissingKeys:
    return MissingKeys(
        f"{_where(path)}: missing field(s) {', '.join(missing)}",
        data={"path": path, "missing": missing},
    )


def _site(record: Mapping[str, Any], path: str) -> str:
    site = record.get(_SITE, _NO_SITE)
    if not isinstance(site, str):
        where = _child(path, _SITE)
        raise InvalidDefinition(
            f"{where}: a {type(site).__name__}, give a text", data={"path": where}
        )
    return site


def _built[T](path: str, make: Callable[[], T]) -> T:
    """`make()`. An error gets the path: a hydrosandbox error keeps its kind; a `ValueError`
    (for example a handle name with a '.') becomes `InvalidDefinition`."""
    try:
        return make()
    except HsError as error:
        if "path" in error.data:
            raise
        message = f"{path}: {error.message}" if path else error.message
        raise type(error)(message, data={**error.data, "path": path}) from error
    except ValueError as error:
        raise InvalidDefinition(
            f"{_where(path)}: {error}", data={"path": path, "reason": str(error)}
        ) from error


# Paths


def _item_key(item: object) -> str | None:
    """The name that indexes `item` in a list, or None."""
    if isinstance(item, Mapping):
        record = cast(Mapping[str, Any], item)
        if record.get("type") == "Joint":
            frame = record.get("frame")
            if isinstance(frame, Mapping):
                name = cast(Mapping[str, Any], frame).get("name")
                return name if isinstance(name, str) else None
            return None
        name = record.get("name")
        return name if isinstance(name, str) else None
    if isinstance(item, list | tuple):
        pair = cast(Sequence[object], item)
        if len(pair) == 2 and isinstance(pair[0], str) and isinstance(pair[1], Mapping):
            return pair[0]
    return None


def _list_keys(items: Sequence[object]) -> tuple[list[str], bool]:
    """The key of each item, and True if the keys are names (each item has a different name)."""
    names = [_item_key(item) for item in items]
    if items and None not in names and len(set(names)) == len(names):
        return [name for name in names if name is not None], True
    return [str(index) for index in range(len(items))], False


# Identity and compare


def _number(value: float) -> str:
    """An integer as it is; a float with 9 significant digits, an integer value as the integer."""
    if isinstance(value, int):
        return str(value)
    text = format(value, ".9g")
    rounded = float(text)
    return str(int(rounded)) if rounded.is_integer() else text


def _before(value: Any) -> Any:
    """`value` (plain data) with each field of `_ABSENT` set to its value in a record. The
    default of a field that holds a record is read this way."""
    if isinstance(value, list):
        return [_before(item) for item in cast(list[Any], value)]
    if isinstance(value, Mapping):
        record = {key: _before(item) for key, item in cast(Mapping[str, Any], value).items()}
        for (type_name, name), absent in _ABSENT.items():
            if record.get("type") == type_name and name in record:
                record[name] = absent
        return record
    return value


def _default_texts(kind: object) -> Mapping[str, str]:
    """The canonical text of the default of each field of the record type `kind` that has a
    plain default (not `declared_at`); for a field of `_ABSENT`, the text of that value. Empty
    for a type that is not a record."""
    cls = _RECORDS.get(kind) if isinstance(kind, str) else None
    if cls is None:
        return {}
    texts = {
        item.name: _canonical(_before(_value(item.default)))
        for item in dataclasses.fields(cls)
        if item.name != _SITE and item.default is not dataclasses.MISSING
    }
    for (type_name, name), absent in _ABSENT.items():
        if type_name == kind:
            texts[name] = _canonical(_value(absent))
    return texts


def _canonical(value: object) -> str:
    """Canonical text: keys sorted, numbers by `_number`, `declared_at` removed at all depths, and
    in a record each field at its default value removed."""
    if value is None:
        return "null"
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, int | float):
        return _number(value)
    if isinstance(value, str):
        return json.dumps(value)
    if isinstance(value, Mapping):
        record = cast(Mapping[str, object], value)
        defaults = _default_texts(record.get("type"))
        texts = {str(key): _canonical(item) for key, item in record.items() if key != _SITE}
        keys = sorted(key for key, text in texts.items() if defaults.get(key) != text)
        return "{" + ",".join(f"{json.dumps(key)}:{texts[key]}" for key in keys) + "}"
    if isinstance(value, list | tuple):
        items = cast(Sequence[object], value)
        return "[" + ",".join(_canonical(item) for item in items) + "]"
    if hasattr(value, "dtype") and hasattr(value, "item"):  # a NumPy scalar
        return _canonical(cast(Any, value).item())
    raise InvalidDefinition(
        f"a document holds a {type(value).__name__}, which is not plain data",
        data={"type": type(value).__name__},
    )


def identity(doc: Mapping[str, Any]) -> str:
    """16 hex digits of the SHA-256 of the canonical text of `doc`.

    The canonical text has the keys sorted and each float with 9 significant digits; a float
    with an integer value is the integer. `declared_at` (at all depths), the top-level `format`
    and each record field at its default value are not part of it (for a field of `_ABSENT`: the
    value of that table, None for `free_wake_m`). So a document without an optional field and the
    same document with the field at that value have one identity.
    """
    body = {key: value for key, value in doc.items() if key != "format"}
    return hashlib.sha256(_canonical(body).encode()).hexdigest()[:16]


def compare(old: object, new: object) -> list[str]:
    """One line per difference between two documents: `path: old -> new`.

    Give two documents, or two objects that `to_document` accepts (two `Craft`s, two
    `Solve`s); the objects are compared by their documents. A document and an object, or an
    object with no document form, raise `InvalidDefinition`.

    Numbers compare and print as in `identity` (`body.mass_kg: 70 -> 73`). A key or a
    named list item on one side only gives `path: added` or `path: removed`. `compare` follows
    the document rule as `identity` does: a record field that is missing on one side and at its
    default value on the other is not a difference (for a field of `_ABSENT`: at the value of
    that table). `declared_at` and the top-level `format`
    are not compared. So two documents with one identity give no line. Mapping keys come in
    sorted order; named list items in the order of `old`, then the new names.
    """
    documents = (isinstance(old, Mapping), isinstance(new, Mapping))
    if documents[0] != documents[1]:
        kinds = " and ".join(
            "a document" if is_document else f"a {type(item).__name__}"
            for item, is_document in zip((old, new), documents, strict=True)
        )
        raise InvalidDefinition(
            f"compare: {kinds}; give two documents or two definition objects",
            data={"old": type(old).__name__, "new": type(new).__name__},
        )
    if not documents[0]:
        old, new = to_document(old), to_document(new)
    lines: list[str] = []
    top = ("format",)  # the top-level format is not in the identity
    _diff(_without(old, top), _without(new, top), "", lines)
    return lines


def _without(doc: object, keys: tuple[str, ...]) -> object:
    """A mapping with `keys` removed; any other value as it is."""
    if not isinstance(doc, Mapping):
        return doc
    record = cast(Mapping[str, object], doc)
    return {key: value for key, value in record.items() if key not in keys}


def _diff(old: object, new: object, path: str, lines: list[str]) -> None:
    if isinstance(old, Mapping) and isinstance(new, Mapping):
        before = cast(Mapping[str, object], old)
        after = cast(Mapping[str, object], new)
        same_type = before.get("type") == after.get("type")
        defaults = _default_texts(before.get("type")) if same_type else {}
        for key in sorted({str(key) for key in (*before, *after)} - {_SITE}):
            where = _child(path, key)
            if key not in after:
                if key not in defaults or defaults[key] != _canonical(before[key]):
                    lines.append(f"{where}: removed")
            elif key not in before:
                if key not in defaults or defaults[key] != _canonical(after[key]):
                    lines.append(f"{where}: added")
            else:
                _diff(before[key], after[key], where, lines)
        return
    if isinstance(old, list | tuple) and isinstance(new, list | tuple):
        _diff_list(cast(Sequence[object], old), cast(Sequence[object], new), path, lines)
        return
    if _canonical(old) != _canonical(new):
        lines.append(f"{_where(path)}: {_canonical(old)} -> {_canonical(new)}")


def _diff_list(old: Sequence[object], new: Sequence[object], path: str, lines: list[str]) -> None:
    old_keys, old_named = _list_keys(old)
    new_keys, new_named = _list_keys(new)
    named = old_named and new_named
    if not named:
        old_keys = [str(index) for index in range(len(old))]
        new_keys = [str(index) for index in range(len(new))]
    before = dict(zip(old_keys, old, strict=True))
    after = dict(zip(new_keys, new, strict=True))
    for key in [*old_keys, *(key for key in new_keys if key not in before)]:
        where = f"{path}[{key}]"
        if key not in after:
            lines.append(f"{where}: removed")
        elif key not in before:
            lines.append(f"{where}: added")
        elif named:
            _diff(_named_value(before[key]), _named_value(after[key]), where, lines)
        else:
            _diff(before[key], after[key], where, lines)


def _named_value(item: object) -> object:
    """The record of a (part name, record) pair; a record as it is."""
    if isinstance(item, list | tuple):
        return cast(Sequence[object], item)[1]
    return item
