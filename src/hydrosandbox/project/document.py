"""Documents: each definition object as plain data, and back; identity and compare; the
documents of the layers of a craft (`layer_documents`, `craft_ids`, `part_shape_id`; design
6.6).

A document is a dictionary of plain values: `str`, `int`, `float`, `bool`, `None`, lists and
dictionaries. `json.dumps` writes it with no custom encoder. Each record has the key `"type"`,
the name of its class. A tuple becomes a list; it comes back as a tuple.

- A part, a `Body`, a `Section`, a `Flap`, a `MovingPanel`, an `Airfoil`, a handle, a `Solve`,
  a `PartMesh`, a `PartChange`, a `Placement`, a case (`Captive`, `Prescribed`), a `SineGust` and
  a law (`Hold`, `Sine`, `Step`, `Samples`) give one key per dataclass field. A handle is its
  kind and its fields: `{"type": "Signal", "part": ..., "name": ..., "unit": ...}`. The `motion`
  and `angles` of a case are lists of `[key, value]` pairs. The `parts` of a `Solve` are a list of
  `[part name, PartMesh or PartChange]` pairs. A `Solve` and a case also give `"format"`;
  `from_document` requires it in a top-level document only.
- A `Joint` and a `Mount` give one key per field; the `on` of a part and the `parent` of a joint
  or a mount hold the whole record (so the document of a part holds the chain of its frames). A
  `Flap` gives its name, hinge (`null`: the hinge of the shape source), travel (`limits_rad`)
  and `eta` (`null` for a flap given by `span_m` or `elements`), `span_m` (a list of `[element
  name, [from_m, to_m]]`) when it is given, and `elements` (a list of element names) when it is
  given, and `lift_effect` when it is not 1. A `MovingPanel` gives its name, pivot
  (`pivot_x_over_c`), `sections` (`[i, j]`) and travel (`limits_rad`). A `Foil` gives
  `"panels"` only when it has a panel: so the saved files and the ids of the crafts of before do
  not move.
- The `source` of a `Foil` or a `Strut` (a part that is not typed, ruling W6 of the stage 3 plan)
  is the source document (`hydrosandbox.definition.source.source_document`): a mapping with the
  kind, the path, the SHA-256 of the file and the values that the craft file gave, with no
  `"type"`. The reader finds the kind by its name (`source_of_document`). A part with a source
  has no `"sections"`; a typed part has no `"source"`.
- The `ends_on` of a `Foil` or a `Strut` (design 6.3) gives the name of each other part:
  `{"last": "front_foil"}`, or `null`. It is read only in the parts of a `Craft`: the names
  find the parts of the craft, and a part is made after the parts that it stands on. The
  `end_gap_m` of a `Foil` or a `Strut` (rule 3 of the POC craft design, 6.3) is a mapping from
  an end to a length, `{"last": 0.16}`, when it is given; it is read with `ends_on`. The
  `faired_ends` of a `Strut` is a list of ends, `["last"]`, when it has one.
- A `FirstOrder` gives `"name"`, `"drives"` (the names of its things), `"time_constant_s"`,
  `"limits"` and `"declared_at"`. It is read only in the `"actuators"` of a craft: the names
  find the things of the parts of the craft (`hydrosandbox.definition.craft.walk`). Each field
  but `declared_at` is required; a field that comes later with a default follows the document
  rule below by `_FIRST_ORDER_DEFAULTS`.
- A `Craft` gives `"format"`, `"name"`, `"axes"` (the three axis words of the craft file), `"body"`,
  `"parts"` (a list, in the order of the craft), `"actuators"` (a list, in the order of the craft),
  `"references"` (a list, in the order of the craft; left out when the craft has no reference, so
  that no saved file and no id of a craft of before moves), `"hulls"` (a list of `hs.Hull`, by the
  same rule) and `"declared_at"`. A `Reference` gives
  its path as written, its placement, `measure`, `match` (a list of `[part, [group, ...]]` pairs),
  `deflection_m`, `sha256` and `declared_at`: not where the file was read (`located`, a path of
  one machine; `from_document(doc, files_from=...)` sets it, and the `located` of a shape
  source, from the folder of the craft file). The placement of a reference of a craft is
  against the body axes (the craft turned it, `hs.Placement.turned`). The frame tree is not
  written: the craft makes it from the parts. The body and the parts are in body axes, as the
  craft holds them (a craft file in other axes is turned when the craft is made;
  `hydrosandbox.definition.axes`): `from_document` turns
  nothing again (`craft_of_document`), and `"axes"` gives `craft.axes` back. So a craft and its
  document give one craft with the same ids, and one boat written in two axes has one document
  but for `"axes"`. A document of an old form is
  refused with a message that says so: `"type": "Vessel"` (a NamedTuple of parts with the body in
  it) and a craft with `"frames"` (actuators as parts, a frame tree; the form before the joints, the
  mounts and the actuators of the craft-in-Python design).
- A `Body` gives its mass, its centre of gravity and its inertia. It does not keep the radii of
  gyration: a body from radii has the document of the same body from its inertia.

`Solve.free_wake_m` is a number, `null` (None) or the text `"inf"` (`math.inf`; JSON has no
infinity). The `tables` of a `Solve` hold the keys and the `digest` of each table and no array:
`from_document` does not read a `Solve` document with tables. A `Solve` with `tables="kept"` has
the text `"kept"` there, and `from_document` reads it.

`declared_at` is written, with no mark of `hs.reflected` (`hydrosandbox.axes.REFLECTED_MARK`).
`from_document` gives it back to each record; a record with no `declared_at` gets the text
`"document"`. `identity` and `compare` do not read it.

The document rule (so that a field added later breaks no saved file and changes no identity):

- `to_document` writes every field: a file says all it knows. A field of `_LEFT_OUT` at its
  default value (for a field of `_ABSENT`: at the value of that table) is not written: these
  fields came after saved files, and so the saved files of before stay byte-equal.
- On read, a field that has a default in its record is optional; a missing one takes the
  default, or the value of `_ABSENT` when the field is in that table.
  A field with no default is required (`MissingKeys`). An unknown field is refused.
- `identity` does not read a field that is at its default value (for a field of `_ABSENT`: at
  the value of that table). `compare` gives no line for a field that is missing on one side and
  at that value on the other.

Paths name a place in a document: `body.mass_kg`, `parts[front_foil].sections[0]`. A list of
records that each have a different `name` is indexed by the name; the part meshes of a solve
by the part name; any other list by the position.
"""

from __future__ import annotations

import dataclasses
import hashlib
import json
import math
from collections.abc import Callable, Mapping, Sequence
from types import MappingProxyType
from typing import Any, cast, get_args

from hydrosandbox._site import absolute_path
from hydrosandbox.axes import Axes, axes_of, has_mark, marked, without_reflected_mark
from hydrosandbox.case.cases import Captive, Prescribed, SineGust
from hydrosandbox.case.laws import Hold, Samples, Sine, Step
from hydrosandbox.definition.airfoil import Airfoil
from hydrosandbox.definition.axes import TURNED_TYPES
from hydrosandbox.definition.craft import Craft, CraftIds, craft_of_document, walk
from hydrosandbox.definition.hull import Hull
from hydrosandbox.definition.parts import (
    Body,
    FirstOrder,
    Flap,
    Foil,
    Joint,
    Mount,
    MovingPanel,
    OpenWater,
    Part,
    Propeller,
    Section,
    Strut,
    TorqueCurve,
)
from hydrosandbox.definition.reference_file import Reference
from hydrosandbox.definition.section_table import SectionTable
from hydrosandbox.definition.source import (
    ShapeSource,
    marked_source,
    read_from,
    source_document,
    source_of_document,
)
from hydrosandbox.errors import HsError, InvalidDefinition, MissingKeys, UnknownKeys, nearest
from hydrosandbox.handles import Control, Quantity, Signal
from hydrosandbox.mesh.solve import (
    FAR_WAKE_FIELDS,
    LIFT_FIELDS,
    LOW_SPEED_FIELDS,
    SAMPLING_FIELDS,
    SEA_FIELDS,
    SURFACE_FIELDS,
    VENTILATION_FIELDS,
    PartChange,
    PartMesh,
    Solve,
    given_parts,
)
from hydrosandbox.placement import Placement
from hydrosandbox.sea.sea import Sea

FORMAT_VERSION = 1
"""The format of a craft document, a solve document and a case document that this version
writes and reads. A change of the default value
of a record field needs a new format: a document without the field, and the identity of each
document with the field at its default, then mean another value. A new field keeps the format
when a document with no field means the behaviour of before the field (`_ABSENT`).
`Solve.wake_core` (it came in as `Lattice.wake_core`, commit 8b47c13) has a default that is not
the behaviour of before it: a solve document with no field reads as 1.0 (the core), in format
1. This stays as it is. Its question is open and waits for Denis (design 19.31, amendment 1).
`Solve.lift` and `Solve.lift_passes` are a second exception. Their value with no field,
`"factors"`, is not the behaviour of before them (the lift of the lattice). A saved solve
document with tables from before them now reads as `lift="factors"`, in format 1. This is
decision D1 of
`docs/superpowers/specs/2026-12-08-lift-corrections-design.md`: every result of a craft with
tables changes, by one ruled change. A kept result stays safe, because `Solve.viscous_id` holds
`lift_setting`. The default of `Solve.lift` is `"coupled"` since 2027-01-02 (the lift stalls with
the section table); by `_ABSENT` a document with no field still reads as `"factors"`.
`Solve.free_surface` keeps the format by `_ABSENT`: its default `"wave"` (decision D1 of
`docs/superpowers/specs/2026-12-08-free-surface-design.md`) is not the behaviour of before it, so
a solve document with no field reads as `"none"` (unbounded water), `to_document` leaves the
field out at `"none"` and writes `"wave"` and `"image"`, and `identity` leaves it out at
`"none"`: a saved solve and a kept result of before keep their flow id."""

_ABSENT: Mapping[tuple[str, str], object] = MappingProxyType({
    ("Solve", "free_surface"): "none",
    ("Solve", "lift"): "factors",
    ("Solve", "wake_merge"): 0.0,
})
"""The value that a document with no such field means: the behaviour of before the field. The
key is the record type and the field. `from_document` gives this value to a missing field, and
`to_document` (for a field of `_LEFT_OUT`), `identity` and `compare` leave a field out when it
has this value (in place of the dataclass default). `Solve.free_surface`: `"none"`, the
unbounded water of before stage 5 (the default is `"wave"`). `Solve.lift`: `"factors"`, the lift
with no stall (the default is `"coupled"`). `Solve.wake_merge`: 0, the sums over
each wake row (the default is 0.2)."""

_FIRST_ORDER_DEFAULTS: Mapping[str, str] = MappingProxyType({"rate_limit": "null"})
"""The canonical text of the default of each field of a `FirstOrder` document that `identity`
leaves out and that `compare` reads as missing (the document rule; `FirstOrder` is not in
`_RECORDS`, so `_default_texts` reads this table). `limits` is not here: it is required in a
document (`_actuator`), so a document with no `limits` cannot have a second identity, and each
identity keeps `"limits": null`. A field that came later with a default (`rate_limit`) is here,
so that no saved identity moves."""

_LEFT_OUT: Mapping[type, frozenset[str]] = MappingProxyType({
    Propeller: frozenset({"open_water", "power_limit_w", "torque_limit_nm",
                          "torque_curve"}),
    Foil: frozenset({"sections", "source", "panels", "end_gap_m"}),
    Strut: frozenset({"sections", "source", "end_gap_m", "faired_ends"}),
    Flap: frozenset({"span_m", "elements", "lift_effect"}),
    Solve: frozenset((*SAMPLING_FIELDS, *LIFT_FIELDS, *SURFACE_FIELDS, *SEA_FIELDS,
                      *LOW_SPEED_FIELDS, *VENTILATION_FIELDS, *FAR_WAKE_FIELDS)),
    Prescribed: frozenset({"pose", "sea", "heading_deg"}),
    Captive: frozenset({"pose"}),
    Hull: frozenset({"stern_edge_x_m", "wave_drag"}),
})
"""The fields that `to_document` leaves out at their default value (for a field of `_ABSENT`: at
the value of that table; the document rule): a
propeller with no open-water record or no motor limit, a typed part (no `source`), a part with
a source (no `sections`), a foil with no moving panel, a foil or a strut with no `end_gap_m`,
a strut with no `faired_ends`, a flap with no `span_m`, no `elements` and the lift effect 1,
a solve with the default sampling, lift and free-surface settings,
a captive or a prescribed case with no pose, a hull with no stern edge and no
wave drag.
Each came after saved files: with this rule the
saved files of before stay byte-equal. Read-only."""

_INF = "inf"
"""`Solve.free_wake_m` `math.inf` in a document (JSON has no infinity)."""

_SITE = "declared_at"
_NO_SITE = "document"
"""The declaration site of a record whose document has no `declared_at`."""
_LOCATED = "located"
"""The field of `hs.Reference` and `hs.Hull` that holds where its file was read on this machine.
It is not in a document (so it is in no id), and a document that gives it is refused (an
unknown key)."""

_RECORDS: Mapping[str, type] = MappingProxyType({
    kind.__name__: kind
    for kind in (
        *get_args(Part),
        Body,
        Section,
        Flap,
        MovingPanel,
        Joint,
        Mount,
        OpenWater,
        TorqueCurve,
        Airfoil,
        Signal,
        Control,
        Quantity,
        Solve,
        PartMesh,
        PartChange,
        Placement,
        Reference,
        Hull,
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

_TYPES: tuple[str, ...] = (*_RECORDS, "Craft", "FirstOrder", "Sea")
_SEA_ARRAYS = ("amplitude_m", "omega_rads", "toward_rad", "phase_rad")
"""The four arrays of the document of a `Sea`, in the order of the document."""

_BEFORE_CRAFT = "before hs.Craft (a NamedTuple of parts with the body in it)"
_BEFORE_JOINTS = (
    "before the joints, the mounts and the actuators (actuators as parts, a frame tree)"
)
_OLD_TYPES: Mapping[str, str] = MappingProxyType({
    "Vessel": _BEFORE_CRAFT,
    "RigidBody": _BEFORE_CRAFT,
    "Servo": _BEFORE_JOINTS,
    "Shaft": _BEFORE_JOINTS,
    "FrameTree": _BEFORE_JOINTS,
})
"""The record types of an old form of a craft document, with the form: refused with a message
that says so. Read-only."""

_FORMATTED: Mapping[type, str] = MappingProxyType({
    Solve: "solve",
    Captive: "case",
    Prescribed: "case",
})
"""The records that give `"format"`, with the text of their document in an error. Read-only."""


def _has_default(item: dataclasses.Field[Any]) -> bool:
    return (
        item.default is not dataclasses.MISSING or item.default_factory is not dataclasses.MISSING
    )


# To a document


def to_document(obj: object) -> dict[str, Any]:
    """The document of a definition object: a part, a `Body`, a `Section`, a `Flap`, a
    `MovingPanel`, a `Joint`, a `Mount`, a `FirstOrder`, an `Airfoil`, a handle, a `Craft`, a
    `Solve`, a `PartMesh`, a `Placement`, a `Reference`, a `Hull`, a case (`Captive`,
    `Prescribed`), a `SineGust`, a `Sea` or a law (`Hold`, `Sine`, `Step`, `Samples`).

    A `SectionTable` also has a document, with its `digest` and no array, and so has a `Solve`
    with tables. `from_document` does not read them back. A `Propeller` with no open-water
    record has no `"open_water"` key."""
    if isinstance(obj, Craft):
        craft: dict[str, Any] = {
            "type": "Craft",
            "format": FORMAT_VERSION,
            "name": obj.name,
            "axes": list(obj.axes),
            "body": to_document(obj.body),
            "parts": [to_document(part) for part in obj.parts],
            "actuators": [to_document(actuator) for actuator in obj.actuators],
        }
        if obj.references:  # left out with no reference: the documents of before stay
            craft["references"] = [to_document(ref) for ref in obj.references]
        if obj.hulls:  # as the references
            craft["hulls"] = [to_document(hull) for hull in obj.hulls]
        craft[_SITE] = obj.declared_at
        return craft
    if isinstance(obj, FirstOrder):
        return {
            "type": "FirstOrder",
            "name": obj.name,
            "drives": [thing.name for thing in obj.drives],
            "time_constant_s": obj.time_constant_s,
            "limits": _value(obj.limits),
            **({} if obj.rate_limit is None else {"rate_limit": obj.rate_limit}),
            _SITE: obj.declared_at,
        }
    if isinstance(obj, Sea):
        return _sea_document(obj)
    if isinstance(obj, SectionTable):
        return _table_document(obj)
    kind = type(obj)
    if _RECORDS.get(kind.__name__) is not kind:
        raise InvalidDefinition(
            f"{kind.__name__} has no document form; give one of {', '.join(_TYPES)}",
            data={"type": kind.__name__, "known": list(_TYPES)},
        )
    doc: dict[str, Any] = {"type": kind.__name__}
    if kind in _FORMATTED:
        doc["format"] = FORMAT_VERSION
    for item in dataclasses.fields(cast(Any, obj)):
        if item.name.startswith("_") or item.name == _LOCATED:
            continue  # a private field is not in a document (`Solve._changes`: in "parts")
        value = getattr(obj, item.name)
        if kind is Solve and item.name == "parts":
            given = given_parts(cast(Solve, obj))
            doc["parts"] = [[name, to_document(mesh)] for name, mesh in given.items()] or None
            continue
        if kind is Solve and item.name == "tables" and isinstance(value, tuple):
            tables = cast(tuple[SectionTable, ...], value)
            doc["tables"] = [_table_document(table) for table in tables]
            continue
        if item.name in _LEFT_OUT.get(kind, ()) and value == _ABSENT.get(
                (kind.__name__, item.name), item.default):
            continue  # the document of before (`_LEFT_OUT`)
        if kind in (Foil, Strut) and item.name == "source":
            doc["source"] = source_document(cast(ShapeSource, value))
            continue
        if kind in (Foil, Strut) and item.name == "ends_on" and value is not None:
            ends = cast(Mapping[str, Foil | Strut], value)
            doc["ends_on"] = {end: other.name for end, other in ends.items()}
            continue
        if kind in (Foil, Strut) and item.name == "end_gap_m" and value is not None:
            doc["end_gap_m"] = {end: float(length)
                                for end, length in cast(tuple[tuple[str, float], ...], value)}
            continue
        if item.name == _SITE and isinstance(value, str):
            doc[_SITE] = without_reflected_mark(value)  # the mark of hs.reflected stays out
            continue
        doc[item.name] = _value(value)
    if kind is Solve and doc["free_wake_m"] == math.inf:
        doc["free_wake_m"] = _INF  # JSON has no infinity
    return doc


def _sea_document(sea: Sea) -> dict[str, Any]:
    """The document of a sea: the four arrays of its components (each number at full fp64
    precision) and the depth. The recipe (`systems`, `seed`, `factor`, `note`) is not in it:
    the arrays are the sea, and its `digest` says so."""
    doc: dict[str, Any] = {"type": "Sea"}
    for name in _SEA_ARRAYS:
        doc[name] = [float(x) for x in getattr(sea, name)]
    doc["depth_m"] = None if sea.depth_m is None else float(sea.depth_m)
    return doc


def _sea(record: Mapping[str, Any], path: str) -> Sea:
    _keys(record, path, [*_SEA_ARRAYS, "depth_m"], [])
    arrays = [_plain(record[name], _child(path, name)) for name in _SEA_ARRAYS]
    depth = record["depth_m"]
    return _built(path, lambda: Sea.from_table(*arrays, depth_m=depth))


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


def from_document(doc: Mapping[str, Any], *, files_from: str | None = None) -> Any:
    """The object of a document: the inverse of `to_document`.

    A craft comes back as a `Craft`; its parts are a tuple in the order of the document.
    Errors name the path in the document: `UnknownKeys` for an unknown type or field (with the
    nearest name), `MissingKeys` for a missing field, `InvalidDefinition` for a craft,
    solve or case format that is not
    `FORMAT_VERSION`, and for a document of the old form (`"type": "Vessel"`). A check of a
    record keeps its own error kind.

    `files_from`: the folder that the relative path of an outside file of the document (the
    shape source of a part, a reference) is read from: the folder of the craft file that the
    document was written from (stage 3, Task 9). The objects get it as `located`
    (`hydrosandbox.definition.source.read_from`). None: no folder; such a path is read from the
    current folder.
    """
    return _decode(doc, "", files_from)


def _decode(doc: object, path: str, files_from: str | None = None) -> Any:
    record = _record(doc, path)
    kind = _type_of(record, path)
    if kind == "Craft":
        return _craft(record, path, files_from)
    if kind == "Sea":
        return _sea(record, path)
    if kind == "FirstOrder":
        raise InvalidDefinition(
            f"{_where(path)}: a FirstOrder document is read only in the actuators of a Craft",
            data={"path": path, "type": kind},
        )
    cls = _RECORDS[kind]
    if cls in (Foil, Strut) and record.get("ends_on") is not None:
        raise InvalidDefinition(
            f"{_where(path)}: a {kind} document with ends_on is read only in the parts of a "
            "Craft: the names in ends_on find the other parts of the craft",
            data={"path": _child(path, "ends_on"), "type": kind},
        )
    fields = [item for item in dataclasses.fields(cls)
              if item.name not in (_SITE, _LOCATED) and not item.name.startswith("_")]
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
    if (
        cls is Flap
        and "eta" in record
        and record["eta"] is None
        and record.get("span_m") is None
        and record.get("elements") is None
    ):
        # One spelling of the whole span: `"eta": [0.0, 1.0]` (`to_document` writes it so).
        raise InvalidDefinition(
            f"{_child(path, 'eta')}: eta is null and the flap has no span_m or elements; give "
            "eta (the whole span is [0.0, 1.0]), span_m or elements",
            data={"path": _child(path, "eta")},
        )
    given = [item.name for item in fields if item.name in record]
    values: dict[str, Any] = {
        name: (source_of_document(record[name], _child(path, name))
               if cls in (Foil, Strut) and name == "source" and record[name] is not None
               else _plain(record[name], _child(path, name)))
        for name in given
    }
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
    if cls is Solve and values.get("parts") is not None:
        # One list in the document; a `PartChange` (of `with_part`) is in a private field.
        pairs = cast(Sequence[tuple[str, object]], values["parts"])
        values["parts"] = [(n, r) for n, r in pairs if not isinstance(r, PartChange)] or None
        values["_changes"] = {n: r for n, r in pairs if isinstance(r, PartChange)} or None
    if _SITE in names:
        values[_SITE] = _site(record, path)
    if cls in (Foil, Strut) and values.get("source") is not None and has_mark(values[_SITE]):
        # A part of a craft document in other axes is in body axes, and so is its source.
        values["source"] = marked_source(cast(ShapeSource, values["source"]))
    if files_from is not None and cls in (Foil, Strut) and values.get("source") is not None:
        values["source"] = read_from(cast(ShapeSource, values["source"]), files_from)
    if files_from is not None and cls in (Reference, Hull):
        values[_LOCATED] = absolute_path(str(values["path"]), files_from)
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


def _craft(record: Mapping[str, Any], path: str, files_from: str | None = None) -> Craft:
    _format(record, path, "craft")
    if "frames" in record:
        raise InvalidDefinition(
            f"{_where(path)}: a craft document with \"frames\" is of the old form, before the "
            "joints, the mounts and the actuators (actuators as parts); make the "
            "document again from its craft file: hs.Project(craft, solve).save(folder)",
            data={"path": path, "type": "Craft"},
        )
    _keys(record, path, ["format", "name", "axes", "body", "parts"],
          ["actuators", "references", "hulls", _SITE])
    axes_path, parts_path = _child(path, "axes"), _child(path, "parts")
    words = _list(record["axes"], axes_path)
    axes = _built(axes_path, lambda: axes_of(cast(list[str], words)))
    if axes != Axes.BODY:
        # The parts and the body of the document are turned already: they get the mark of the
        # turn, as the craft gave it (`hydrosandbox.definition.axes`).
        record = {**record, "body": _turned_mark(record["body"]),
                  "parts": _turned_mark(record["parts"]),
                  "references": _turned_mark(record.get("references", [])),
                  "hulls": _turned_mark(record.get("hulls", []))}
    body_path = _child(path, "body")
    body = _decode(record["body"], body_path)
    if not isinstance(body, Body):
        raise InvalidDefinition(
            f"{body_path}: a {type(body).__name__} document, give a Body",
            data={"path": body_path, "type": type(body).__name__},
        )
    items = _list(record["parts"], parts_path)
    keys, _ = _list_keys(items)
    parts = _parts(items, keys, parts_path, files_from)
    site = _site(record, path)
    _, things = _built(parts_path, lambda: walk(f"craft {record['name']!r}", parts, site))
    actuators_path = _child(path, "actuators")
    acts = _list(record.get("actuators", []), actuators_path)
    act_keys, _ = _list_keys(acts)
    actuators = [
        _actuator(item, f"{actuators_path}[{key}]", things)
        for key, item in zip(act_keys, acts, strict=True)
    ]
    references = _files(record, "references", Reference, path, files_from)
    hulls = _files(record, "hulls", Hull, path, files_from)
    return _built(
        path,
        lambda: craft_of_document(
            record["name"], parts, body=body, axes=axes, actuators=actuators,
            references=references, hulls=hulls, declared_at=site
        ),
    )


def _files[K: Reference | Hull](record: Mapping[str, Any], field: str, kind: type[K], path: str,
                                files_from: str | None) -> list[K]:
    """The records of the kind `kind` in the list `field` of a craft document (none when it has no
    such list)."""
    list_path = _child(path, field)
    items = _list(record.get(field, []), list_path)
    keys, _ = _list_keys(items)
    found: list[K] = []
    for key, item in zip(keys, items, strict=True):
        where = f"{list_path}[{key}]"
        made = _decode(item, where, files_from)
        if not isinstance(made, kind):
            raise InvalidDefinition(
                f"{where}: a {type(made).__name__} document, give a {kind.__name__}",
                data={"path": where, "type": type(made).__name__},
            )
        found.append(made)
    return found


def _turned_mark(value: object) -> Any:
    """`value` (a part of a craft document) with the mark of the turn after the site of each
    record that the turn makes (`TURNED_TYPES`); a record with no site gets `"document"` with
    the mark. A site that has the mark stays. A site that is not a text stays (`_site` refuses
    it)."""
    if isinstance(value, Mapping):
        record = cast(Mapping[str, object], value)
        out = {key: _turned_mark(item) for key, item in record.items()}
        site = record.get(_SITE, _NO_SITE)
        if record.get("type") in TURNED_TYPES and isinstance(site, str):
            out[_SITE] = marked(site)
        return out
    if isinstance(value, list):
        return [_turned_mark(item) for item in cast(list[object], value)]
    return value


def _parts(items: list[object], keys: list[str], path: str,
           files_from: str | None = None) -> list[Any]:
    """The parts of a craft document. A foil or a strut with `ends_on` (end to part name) is
    made first with no `ends_on` and no `end_gap_m`; then each name finds its part, a part
    before the part that stands on it, and the part gets the two together (`end_gap_m` needs
    the ends of `ends_on`). A name that is not a part is refused (`UnknownKeys`), and so is a
    loop (two parts that each stand on the other: Python cannot make such parts either)."""
    parts: list[Any] = []
    named: dict[int, dict[str, str]] = {}
    gaps: dict[int, object] = {}
    for index, (key, item) in enumerate(zip(keys, items, strict=True)):
        where = f"{path}[{key}]"
        record = _record(item, where)
        given = record.get("ends_on")
        if given is not None and record.get("type") in ("Foil", "Strut"):
            named[index] = _end_names(given, _child(where, "ends_on"))
            gaps[index] = record.get("end_gap_m")
            record = {name: value for name, value in record.items()
                      if name not in ("ends_on", "end_gap_m")}
        parts.append(_decode(record, where, files_from))
    by_name = {getattr(part, "name", None): index for index, part in enumerate(parts)}
    made: set[int] = set()

    def make(index: int, chain: tuple[int, ...]) -> Any:
        if index not in named or index in made:
            return parts[index]
        where = f"{path}[{keys[index]}]"
        if index in chain:
            loop = [str(getattr(parts[i], "name", i)) for i in (*chain, index)]
            raise InvalidDefinition(
                f"{_child(where, 'ends_on')}: the parts {' -> '.join(loop)} stand on each other "
                "in a loop; an end stands on a part that is made before it",
                data={"path": _child(where, "ends_on"), "loop": loop},
            )
        others: dict[str, Any] = {}
        for end, name in named[index].items():
            if name not in by_name:
                known = [str(n) for n in by_name if isinstance(n, str)]
                raise _unknown(_child(_child(where, "ends_on"), end), "part", [name], known)
            others[end] = make(by_name[name], (*chain, index))
        part = parts[index]
        parts[index] = _built(where, lambda: dataclasses.replace(
            part, ends_on=others, end_gap_m=gaps[index]))
        made.add(index)
        return parts[index]

    for index in named:
        make(index, ())
    return parts


def _end_names(value: object, path: str) -> dict[str, str]:
    """The `ends_on` of a part document: a mapping from an end name to a part name."""
    if not isinstance(value, Mapping) or not all(
        isinstance(end, str) and isinstance(name, str)
        for end, name in cast(Mapping[object, object], value).items()
    ):
        raise InvalidDefinition(
            f"{path}: give a mapping from an end ('first' or 'last') to a part name",
            data={"path": path, "given": type(value).__name__},
        )
    return dict(cast(Mapping[str, str], value))


def _actuator(doc: object, path: str, things: Mapping[str, Any]) -> FirstOrder:
    """A `FirstOrder` from its document: the names of `drives` find the things of the parts."""
    record = _record(doc, path)
    kind = _type_of(record, path)
    if kind != "FirstOrder":
        raise InvalidDefinition(
            f"{path}: a {kind} document in the actuators of a Craft; give a FirstOrder",
            data={"path": path, "type": kind},
        )
    _keys(record, path, ["name", "drives", "time_constant_s", "limits"],
          ["rate_limit", _SITE])
    drives_path = _child(path, "drives")
    names = _list(record["drives"], drives_path)
    unknown = [str(name) for name in names if not isinstance(name, str) or name not in things]
    if unknown:
        raise _unknown(drives_path, "thing", unknown, list(things))
    limits = record["limits"]
    given = None if limits is None else _plain(limits, _child(path, "limits"))
    site = _site(record, path)
    return _built(
        path,
        lambda: FirstOrder(
            record["name"],
            tuple(things[cast(str, name)] for name in names),
            record["time_constant_s"],
            limits=given,
            rate_limit=record.get("rate_limit"),
            declared_at=site,
        ),
    )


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
    if kind in _NOT_READ or (kind == "Solve" and isinstance(record.get("tables"), list)):
        raise InvalidDefinition(
            f"{_where(path)}: a {kind} document holds the digests of its section tables, not the "
            "tables. The tables are files: make the record again with "
            "`hs.read_section_tables(folder)` and `hs.Solve(..., tables=...)`",
            data={"path": path, "type": kind},
        )
    if isinstance(kind, str) and kind in _OLD_TYPES:
        raise InvalidDefinition(
            f"{_where(path)}: a {kind} document is of the old form, {_OLD_TYPES[kind]}; make the "
            "document again from its craft file: hs.Project(craft, solve).save(folder)",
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
    plain default (not `declared_at`); for a field of `_ABSENT`, the text of that value; for a
    `FirstOrder`, `_FIRST_ORDER_DEFAULTS`. Empty for a type that is not a record."""
    if kind == "FirstOrder":
        return _FIRST_ORDER_DEFAULTS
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


# The layers of a craft (design 6.6)

LAYERS: tuple[str, ...] = (
    "shape", "mechanism", "mass", "propulsion", "sensors", "actuation", "hull", "references"
)
"""The layers of a craft, in the order of the fields of `CraftIds` (the whole craft is apart)."""

_SHAPE, _MECHANISM, _MASS, _PROPULSION, _SENSORS, _ACTUATION, _HULL, _REFERENCES = LAYERS

_CRAFT_LAYERS: Mapping[str, tuple[str, ...]] = MappingProxyType({
    "name": (),  # a text for a person: no layer reads it (the whole id has it)
    "axes": (),  # the axes of the craft file: the parts of the document are in body axes
    "body": (_MASS,),
    "references": (_REFERENCES,),  # each reference with no path (`_field_in`)
    "hulls": (_HULL,),  # each hull with no path (`_field_in`)
})
"""The layers of each field of a craft document but `parts` and `actuators` (each part and
each actuator goes in its layers by `_PART_LAYERS` and `_ACTUATOR_LAYERS`). Read-only.

The axes of the craft file are in the whole id only. The references layer holds each reference
with each key but `"path"` (the SHA-256 of the file, the placement in body axes, `measure`,
`match`, `deflection_m`): a reference read and a distance are kept by the hash of the file, not
by its path (`hydrosandbox.reference.reader.key`), and the path is in the whole id only, as the
path of a shape source. A craft with no reference has no `"references"` key: its references
layer is the empty layer, and no other id moves. The hulls (`"hulls"`, the layer `hull`) follow
the same rule. The shape layer holds `"axes"` with the body
axes, the axes of the parts of a craft document (`_PART_AXES`): one boat written in two axes has
one id for each layer, and a mesh of one is good for the other. Before the axes of a craft
file, the shape layer held the axes of the file, which were always the body axes: so no id of a
layer moved when the axes came."""

_PART_AXES: tuple[str, ...] = tuple(Axes.BODY)
"""The axes of the parts and the body of a craft document: the body axes (the craft holds them
turned). The shape layer holds them as `"axes"`."""

_PART_LAYERS: Mapping[str, Mapping[str, tuple[str, ...]]] = MappingProxyType({
    "Foil": MappingProxyType({
        "name": (_SHAPE, _MECHANISM),
        "sections": (_SHAPE,),
        "source": (_SHAPE,),  # each key of the source but its path (`_field_in`)
        "flaps": (_SHAPE, _MECHANISM),  # each field of a flap by `_FLAP_LAYERS`
        "panels": (_SHAPE, _MECHANISM),  # each field of a panel by `_PANEL_LAYERS`
        "on": (_SHAPE, _MECHANISM),
        "ends_on": (_SHAPE,),
        "end_gap_m": (_SHAPE,),
    }),
    "Strut": MappingProxyType({
        "name": (_SHAPE, _MECHANISM),
        "sections": (_SHAPE,),
        "source": (_SHAPE,),
        "on": (_SHAPE, _MECHANISM),
        "ends_on": (_SHAPE,),
        "end_gap_m": (_SHAPE,),
        "faired_ends": (_SHAPE,),
    }),
    "Pod": MappingProxyType({
        "name": (_SHAPE, _MECHANISM),
        "nose_m": (_SHAPE,),
        "stations": (_SHAPE,),
        "on": (_SHAPE, _MECHANISM),
    }),
    "Propeller": MappingProxyType({
        "name": (_MECHANISM, _PROPULSION),
        "position_m": (_PROPULSION,),
        "diameter_m": (_PROPULSION,),
        "limits_revps": (_MECHANISM,),
        "axis": (_PROPULSION,),
        "on": (_MECHANISM, _PROPULSION),
        "open_water": (_PROPULSION,),
        "power_limit_w": (_PROPULSION,),
        "torque_limit_nm": (_PROPULSION,),
        "torque_curve": (_PROPULSION,),
    }),
    "PointMass": MappingProxyType({
        "name": (_MECHANISM, _MASS),
        "mass_kg": (_MASS,),
        "position_m": (_MASS,),
        "on": (_MECHANISM, _MASS),
    }),
    "HeightRadar": MappingProxyType({
        "name": (_MECHANISM, _SENSORS),
        "position_m": (_SENSORS,),
        "boresight": (_SENSORS,),
        "on": (_MECHANISM, _SENSORS),
    }),
    "Vn300": MappingProxyType({
        "name": (_MECHANISM, _SENSORS),
        "position_m": (_SENSORS,),
        "x_axis": (_SENSORS,),
        "z_axis": (_SENSORS,),
        "on": (_MECHANISM, _SENSORS),
    }),
})
"""The layers of each field of the document of each kind of part (design 6.6). A field that
two layers read is in the two. A record in a field (a section, an airfoil, an open-water
record) goes with all its fields. `on` is the whole record of the joint or the mount (with its
parents) in the mechanism layer, and its name in another layer. The `source` of a part goes in
the shape layer with each key but `"path"`: the shape id is made from the kind, the hash of the
file and the values that the craft file gave (ruling W6), and the path is in the whole id only,
as the name of the craft. Read-only."""

_FLAP_LAYERS: Mapping[str, tuple[str, ...]] = MappingProxyType({
    "name": (_MECHANISM,),
    "hinge_x_over_c": (_SHAPE,),
    "limits_rad": (_MECHANISM,),
    "eta": (_SHAPE,),
    "span_m": (_SHAPE,),
    "elements": (_SHAPE,),
    "lift_effect": (_SHAPE,),
})
"""The layers of each field of a flap: the mesh reads its place and its hinge, the lift of a
strip its lift effect; the mechanism holds the thing (its name) and its travel. Read-only."""

_PANEL_LAYERS: Mapping[str, tuple[str, ...]] = MappingProxyType({
    "name": (_MECHANISM,),
    "pivot_x_over_c": (_SHAPE,),
    "sections": (_SHAPE,),
    "limits_rad": (_MECHANISM,),
})
"""The layers of each field of a moving panel, as for a flap: the mesh reads its sections and
its pivot; the mechanism holds the thing (its name) and its travel. Read-only."""

_THING_LAYERS: Mapping[str, tuple[str, Mapping[str, tuple[str, ...]]]] = MappingProxyType({
    "flaps": ("Flap", _FLAP_LAYERS),
    "panels": ("MovingPanel", _PANEL_LAYERS),
})
"""The fields of a foil that hold things: the record type and the layer table of the fields of
each thing. Read-only."""

_ACTUATOR_LAYERS: Mapping[str, tuple[str, ...]] = MappingProxyType({
    "name": (_MECHANISM, _ACTUATION),
    "drives": (_MECHANISM,),
    "time_constant_s": (_ACTUATION,),
    "limits": (_ACTUATION,),
    "rate_limit": (_ACTUATION,),
})
"""The layers of each field of an actuator (ruling T5): which command drives which thing is
in the mechanism; the law (the time constant, the limits, the rate limit) is in the actuation.
Read-only."""

_NOT_A_FIELD = ("type", "format", _SITE)
"""The keys of a record that are not fields of a layer: the type goes in each record of a layer,
and `identity` reads no `format` and no `declared_at`."""


def layer_documents(doc: Mapping[str, Any]) -> dict[str, dict[str, Any]]:
    """The document of each layer (`LAYERS`) of the craft document `doc` (design 6.6).

    Each field of `doc` goes in the layers of `_CRAFT_LAYERS`, each field of a part in those
    of `_PART_LAYERS` (a flap by `_FLAP_LAYERS`, a moving panel by `_PANEL_LAYERS`), each field
    of an actuator in those of `_ACTUATOR_LAYERS`. The shape layer also holds `"axes"`: the body
    axes of the parts (`_PART_AXES`), not the axes of the craft file. A part or an actuator is in
    a layer when it has a field there, other than its name, that is not null and not an empty
    list; it keeps its `type` and its order.
    So the mechanism layer has each part on a joint or a mount (its `on` with the whole chain),
    each foil with flaps or moving panels, each propeller and each actuator: the command map
    and the order of the frames come from these alone (`hydrosandbox.definition.craft`).

    Each layer document has `"type": "Craft"` and `"layer"`: two empty layers do not have one
    identity. A field that has no layer (a field that a later change adds to a part, and not to
    these tables) raises `InvalidDefinition`: no field of a craft is in no layer."""
    layers: dict[str, dict[str, Any]] = {
        name: {"type": "Craft", "layer": name} for name in LAYERS
    }
    layers[_SHAPE]["axes"] = list(_PART_AXES)
    for key, value in doc.items():
        if key in _NOT_A_FIELD or key in ("parts", "actuators"):
            continue
        for layer in _layers_of("Craft", key, _CRAFT_LAYERS):
            layers[layer][key] = _field_in(layer, key, value)
    for part in doc.get("parts", []):
        kind = part["type"]
        table = _PART_LAYERS.get(kind)
        if table is None:
            raise _no_layer(kind, "type")
        _place(layers, "parts", kind, part, table)
    for actuator in doc.get("actuators", []):
        _place(layers, "actuators", "FirstOrder", actuator, _ACTUATOR_LAYERS)
    return layers


def _layers_of(
    kind: str, key: str, table: Mapping[str, tuple[str, ...]]
) -> tuple[str, ...]:
    if key not in table:
        raise _no_layer(kind, key)
    return table[key]


def _no_layer(kind: str, key: str) -> InvalidDefinition:
    return InvalidDefinition(
        f"the field {key!r} of a {kind} document is in no layer of a craft; add it to the "
        "tables of the layers (hydrosandbox.project.document, design 6.6)",
        data={"type": kind, "field": key},
    )


def _place(
    layers: dict[str, dict[str, Any]],
    group: str,
    kind: str,
    record: Mapping[str, Any],
    table: Mapping[str, tuple[str, ...]],
) -> None:
    """Put the fields of `record` (a part or an actuator) in their layers, below `group`."""
    for layer, entry in _entries(kind, record, table).items():
        if any(
            value is not None and value != []
            for key, value in entry.items()
            if key not in ("type", "name")
        ):
            layers[layer].setdefault(group, []).append(entry)


def _entries(
    kind: str, record: Mapping[str, Any], table: Mapping[str, tuple[str, ...]]
) -> dict[str, dict[str, Any]]:
    """The entry of `record` (a part or an actuator) in each layer, by layer name: its type and
    the fields of `record` that `table` puts in that layer."""
    entries: dict[str, dict[str, Any]] = {name: {"type": kind} for name in LAYERS}
    for key, value in record.items():
        if key in _NOT_A_FIELD:
            continue
        for layer in _layers_of(kind, key, table):
            entries[layer][key] = _field_in(layer, key, value)
    return entries


def part_shape_id(part: Part) -> str:
    """The identity of the entry of `part` in the shape layer of a craft (`layer_documents`):
    16 hex digits.

    The entry holds the type and the name of the part, its sections (or the nose and the
    stations of a pod, or the source document with no path for a part with a source), the place
    and the hinge of each flap, its `ends_on` and the name of its joint or mount. It does not
    hold the travel of a flap, or the place, the axis, the travel or the parent of the joint or
    mount: these are in the mechanism layer.

    A mesh reads the shape layer only (design 6.6): `Mesh.of` takes a part of another craft with
    this identity (`hydrosandbox.mesh.mesh`). (It also keyed the import report, deleted in stage
    3, Task 9.)"""
    doc = to_document(part)
    kind = doc["type"]
    table = _PART_LAYERS.get(kind)
    if table is None:
        raise _no_layer(kind, "type")
    return identity(_entries(kind, doc, table)[_SHAPE])


def _field_in(layer: str, key: str, value: Any) -> Any:
    """The value of the field `key` in `layer`: the name of the joint or mount of `on` out of
    the mechanism layer; a shape source, each reference and each hull of a craft with no
    `"path"`; the fields of each flap and of each moving panel that are in `layer`; else
    the value."""
    if key == "on" and layer != _MECHANISM:
        return None if value is None else value["name"]
    if key in ("references", "hulls"):
        files = cast(list[Mapping[str, Any]], value)
        return [{name: item for name, item in each.items() if name != "path"} for each in files]
    if key == "source" and value is not None:
        source = cast(Mapping[str, Any], value)
        return {name: item for name, item in source.items() if name != "path"}
    if key in _THING_LAYERS:
        kind, table = _THING_LAYERS[key]
        things = cast(list[Mapping[str, Any]], value)
        return [
            {"type": kind, **{
                name: item
                for name, item in thing.items()
                if name not in _NOT_A_FIELD and layer in _layers_of(kind, name, table)
            }}
            for thing in things
        ]
    return value


def layer_ids(doc: Mapping[str, Any]) -> tuple[dict[str, str], str]:
    """The identity of each layer of the craft document `doc` (`layer_documents`), by layer
    name, and the identity of the whole document."""
    documents = layer_documents(doc)
    return {name: identity(documents[name]) for name in LAYERS}, identity(doc)


def craft_ids(doc: Mapping[str, Any], whole: str) -> CraftIds:
    """The identities of the layers of the craft document `doc` (`layer_documents`) and the
    whole id `whole`, `identity(doc)`, that the craft keeps (`Craft.ids`): the whole document is
    not hashed two times."""
    documents = layer_documents(doc)
    return CraftIds(**{name: identity(documents[name]) for name in LAYERS}, whole=whole)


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
