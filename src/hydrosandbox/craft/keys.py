"""The keys of a craft file: one table, the check of a description, the JSON Schema.

`KEYS` holds each key of a top file (design 9) and `COLUMNS` the columns of each kind of table
(design 10). The checks, their messages and the schema read only these two. Keys beyond design 9
follow the fields of the constructors of the core.

A piece (`piece=True`) has the keys of a top file except `PIECE_REFUSED`.

`check` walks a merged description and gives all errors of the text in one pass. It reads no
table and evaluates no formula: it parses each formula and checks the names in it. Error kinds:
`UnknownKey`, `MissingKey`, `WrongKind`, `OutOfRange`, `Unit` (an angle with no unit or with
two), `Conflict` (two keys where one is allowed), `UnknownName`, `ReservedName`, `Formula`.
A typo gives one error: a required key that is the nearest key of an unknown key is not also
reported as missing.

In a map of named things (`parts`, `frames`, `flaps`...) a name that is a key of one thing
(`frame`, `joint`, `kind`...) is a key that slipped one level up: it is refused with one error.
So a thing cannot have the name of a key of its own entry.

The schema is the schema of one file. One file of a craft can be partial (a variant, a file that
sets some values), so the schema has no required key except the header; `check` sees the merged
craft and checks the required keys.
"""

from __future__ import annotations

import difflib
import math
import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from types import MappingProxyType
from typing import Any, Literal, cast

from hydrosandbox.cad.session import rotation_problem
from hydrosandbox.craft.files import Description, KeyPath, Origin, Table
from hydrosandbox.craft.formula import RESERVED, FormulaError, names_of

__all__ = ["COLUMNS", "KEYS", "Columns", "Fields", "Key", "check", "check_table", "default_of",
           "defaults_under", "json_schema", "key_at", "piece_schema", "point_value_message",
           "table_kind"]


KeyKind = Literal["number", "integer", "text", "texts", "bool", "path", "choice", "name", "pair",
                  "vec3", "mat3", "position", "axes", "map", "named"]


@dataclass(frozen=True)
class Key:
    """One key. `kind` is one of `KINDS`. `refers` is the kind of thing that a `name` names (for
    a `named` map: the things that its names must name). `angle`: the key is the stem of two
    keys, `<stem>_deg` and `<stem>_rad`, and exactly one of them is given. `needs`: other keys
    that must be there with this one. The limits hold for each plain number of the key.
    `default`: the value that the loader uses when the key is not given (its doc text says it;
    the build reads it with `default_of`); None when the key has no default or when the default
    is not a fixed value. The default of an angle key is in radians."""

    kind: KeyKind
    doc: str
    required: bool = False
    refers: str = ""
    choices: tuple[str, ...] = ()
    low: float | None = None
    high: float | None = None
    open_low: bool = False
    open_high: bool = False
    angle: bool = False
    needs: tuple[str, ...] = ()
    fields: Fields | None = None
    item: Key | None = None
    default: bool | float | str | tuple[float, ...] | None = None


@dataclass(frozen=True)
class Fields:
    """The keys of a map. `by_kind`: the keys for each value of the key `kind`. `one_of`:
    groups of keys of which exactly one is given."""

    keys: Mapping[str, Key]
    by_kind: Mapping[str, tuple[str, ...]] = field(default_factory=dict)
    one_of: tuple[tuple[str, ...], ...] = ()

    def __post_init__(self) -> None:  # the table cannot change
        object.__setattr__(self, "keys", MappingProxyType(dict(self.keys)))
        object.__setattr__(self, "by_kind", MappingProxyType(dict(self.by_kind)))


@dataclass(frozen=True)
class Columns:
    """The columns of a kind of table. `one_of`: exactly one of these columns, and its cells are
    required. `angles`: optional angle stems (`twist` gives `twist_deg` or `twist_rad`). With
    `other`, other columns are allowed and not read."""

    doc: str
    required: tuple[str, ...] = ()
    optional: tuple[str, ...] = ()
    angles: tuple[str, ...] = ()
    one_of: tuple[str, ...] = ()
    other: bool = False


KINDS: Mapping[KeyKind, str] = MappingProxyType({
    "number": "a number or a formula text, as 0.5 or beam_m / 2",
    "integer": "a whole number or a formula text",
    "text": "a text",
    "texts": "a list of texts, as [WingIBPort, WingIBStbd]",
    "bool": "true or false",
    "path": "a file path, relative to the folder of this file",
    "choice": "one of the words",
    "name": "a name",
    "pair": "a list of two numbers, [low, high]",
    "vec3": "a list of three numbers, [x, y, z]",
    "mat3": "three rows of three numbers, as [[1, 0, 0], [0, 1, 0], [0, 0, 1]]",
    "position": "three numbers, a point as rudder.first.le, or {in: <axes>, at_m: [x, y, z]}",
    "axes": "the name of an axes map, or a map of the axes",
    "map": "a map of keys",
    "named": "a map with one entry for each name",
})
ANGLE_UNITS = ("deg", "rad")
NAME = r"[a-z][a-z0-9_]*"
POINT = NAME + r"\.(first|last|at\(([^()]*)\))\.(le|te|qc)"
GOMBOC = (".foil",)
STEP = (".step", ".stp")
REFERENCE = (".stp", ".step", ".stl", ".3dm")
"""The extensions of the file of a reference (in any case)."""
AXIS_WORDS = ("+x", "-x", "+y", "-y", "+z", "-z")


def _num(doc: str, required: bool = False, **limits: Any) -> Key:
    return Key("number", doc, required, **limits)


def _ref(refers: str, doc: str, required: bool = False, default: str | None = None) -> Key:
    return Key("name", doc, required, refers=refers, default=default)


_AXES_KEYS = MappingProxyType({
    "forward": Key("choice", "The axis of the source that points forward.", True,
                   choices=AXIS_WORDS),
    "starboard": Key("choice", "The axis of the source that points to starboard.", True,
                     choices=AXIS_WORDS),
    "down": Key("choice", "The axis of the source that points down.", True, choices=AXIS_WORDS),
    "origin_m": Key("vec3", "The point of the source, in its own axes and in metres, that is "
                    "the origin of the axes of this file (as hs.cad.AxesMap.origin).", True),
})
_IN_AXES = Fields({
    "in": _ref("axes", "The name of the axes map of the position.", True),
    "at_m": Key("vec3", "The position in those axes.", True),
})


def _pos(doc: str, required: bool = False,
         default: tuple[float, float, float] | None = None) -> Key:
    return Key("position", doc, required, fields=_IN_AXES, default=default)


_PART_KIND = Key("choice", "The kind of the part.", True,
                 choices=("foil", "strut", "pod", "propeller", "point_mass", "radar"))
_FRAME = _ref("frames", "The frame that moves the part. The default is body.", default="body")
_UNIT = ("mm", "m", "inch")
_LIFTING = ("kind", "frame", "stations", "from", "upper", "lateral")

KEYS = Fields({
    "name": Key("text", "The name of the vessel. The default is the stem of the top file."),
    "values": Key("named", "Named numbers. Each is a number or a formula of other values.",
                  item=_num("A number or a formula.")),
    "axes": Key("named", "Named maps from the axes of a source to body axes.",
                item=Key("map", "An axes map.", fields=Fields(_AXES_KEYS))),
    "sources": Key("named", "Files of other tools: a Gomboc .foil file or a STEP file.",
                   item=Key("map", "A source file.", fields=Fields({
                       "file": Key("path", "The path of the source file.", True),
                       "axes": Key("axes", "A STEP file: the name of an axes map or the map.",
                                   fields=Fields({k: Key(v.kind, v.doc, choices=v.choices)
                                                  for k, v in _AXES_KEYS.items()})),
                       "at_m": _pos("A .foil file: the place of the origin of the file, in the "
                                    "axes of this file. The default is the origin.",
                                    default=(0.0, 0.0, 0.0)),
                       "unit": Key("choice", "The length unit of a STEP file.", choices=_UNIT),
                   }))),
    "body": Key("map", "The rigid body of the craft.", True, fields=Fields({
        "mass_kg": _num("The mass of the craft.", True, low=0, open_low=True),
        "cg_m": _pos("The centre of gravity.", True),
        "gyration_m": Key("vec3", "The radii of gyration about the centre of gravity, about x, "
                          "y and z. The inertia is mass * k**2 on the diagonal.", low=0,
                          open_low=True),
        "inertia_cg_kgm2": Key("mat3", "The inertia about the centre of gravity, by rows."),
    }, one_of=(("gyration_m", "inertia_cg_kgm2"),))),
    "servos": Key("named", "Servos that turn a joint or a flap.", item=Key("map", "A servo.",
                  fields=Fields({
                      "time_constant_s": _num("The time constant.", True, low=0, open_low=True),
                      "limits": Key("pair", "The lowest and the highest angle.", True,
                                    angle=True),
                  }))),
    "shafts": Key("named", "Shafts that turn a propeller.", item=Key("map", "A shaft.",
                  fields=Fields({
                      "time_constant_s": _num("The time constant.", True, low=0, open_low=True),
                      "limits_revps": Key("pair", "The lowest and the highest speed.", True),
                  }))),
    "frames": Key("named", "Frames: a frame with no joint is fixed, one with a joint turns.",
                  item=Key("map", "A frame.", fields=Fields({
                      "parent": _ref("frames", "The parent frame. The default is body.",
                                     default="body"),
                      "at_m": _pos("The origin of the frame, the pivot of its joint. Three "
                                   "numbers: from the origin of the parent frame. A point or "
                                   "{in, at_m}: a place in the axes of the file.", True),
                      "joint": Key("map", "The joint: it turns the frame about an axis.",
                                   fields=Fields({
                                       "axis": Key("vec3", "The axis of the joint.", True),
                                       "servo": _ref("servos", "The servo that turns it.",
                                                     True),
                                       "mirror_command": Key(
                                           "choice", "A joint of a mirrored piece: the axis of "
                                           "its port copy. `symmetric` (the default): "
                                           "(-ax, ay, -az), equal commands give mirror-image "
                                           "motions (two rake joints both lift the nose; two "
                                           "rudders turn in opposite directions). "
                                           "`antisymmetric`: (ax, -ay, az), equal commands give "
                                           "the opposite of the mirror image (two rudders both "
                                           "turn the craft the same way; not for a rake or an "
                                           "elevator joint: the two would pitch in opposite "
                                           "directions).",
                                           choices=("symmetric", "antisymmetric"),
                                           default="symmetric"),
                                   })),
                  }))),
    "parts": Key("named", "The parts of the craft.", item=Key("map", "A part.", fields=Fields({
        "kind": _PART_KIND,
        "frame": _FRAME,
        "stations": Key("path", "The table of the stations (CSV)."),
        "from": Key("map", "The source of the geometry.", fields=Fields({
            "source": _ref("sources", "The name of the source.", True),
            "solid": Key("map", "The solid of a STEP file, by its row of `hs cad solids`.",
                         fields=Fields({
                             "bbox_min_m": Key("vec3", "The lowest corner of its box.", True),
                             "bbox_max_m": Key("vec3", "The highest corner of its box.", True),
                             "volume_m3": _num("Its volume.", True, low=0, open_low=True),
                             "faces": Key("integer", "Its number of faces.", True, low=0),
                         })),
            "incidence": Key("number", "A .foil source: one turn of each station about its "
                             "quarter-chord point, nose up, and of the source surface. The "
                             "default is 0.", angle=True, default=0.0),
        })),
        "symmetric": Key("bool", "A foil through the centre plane: the table gives y >= 0. "
                         "first, last and at() name the rows of the table (the starboard half); "
                         "the eta of a flap goes over the whole foil."),
        "upper": Key("choice", "The upper side of the part. The rows must give this side.",
                     choices=("up", "down", "port", "starboard")),
        "lateral": Key("choice", "A part cut from a solid: the body axis of its stations.",
                       choices=("+y", "-y", "+z", "-z")),
        "flaps": Key("named", "The flaps of a foil.", item=Key("map", "A flap.", fields=Fields({
            "servo": _ref("servos", "The servo that turns the flap.", True),
            "hinge_x_over_c": _num("The hinge, as a fraction of the chord.", True, low=0,
                                   high=1, open_low=True, open_high=True),
            "eta": Key("pair", "The span of the flap, from 0 to 1, along the rows: on a "
                       "symmetric foil over the whole foil, from port to starboard. The default "
                       "is [0, 1].",
                       low=0, high=1, default=(0.0, 1.0)),
        }))),
        "nose_m": _pos("The nose of the pod."),
        "shaft": _ref("shafts", "The shaft that turns the propeller.", True),
        "diameter_m": _num("The diameter.", True, low=0, open_low=True),
        "position_m": _pos("The position of the part.", True),
        "axis": Key("vec3", "The thrust direction. The default is [1, 0, 0].",
                    default=(1.0, 0.0, 0.0)),
        "curve": Key("path", "The open-water curve (CSV): columns J, KT and KQ or 10KQ."),
        "wake_fraction": _num("The wake fraction w of the curve. The default is 0.", low=0,
                              high=1, open_high=True, needs=("curve",), default=0.0),
        "mass_kg": _num("The mass.", True, low=0, open_low=True),
        "boresight": Key("vec3", "The beam direction. The default is down, [0, 0, 1].",
                         default=(0.0, 0.0, 1.0)),
    }, by_kind={
        "foil": (*_LIFTING, "symmetric", "flaps"),
        "strut": _LIFTING,
        "pod": ("kind", "frame", "stations", "from", "nose_m"),
        "propeller": ("kind", "frame", "shaft", "diameter_m", "position_m", "axis", "curve",
                      "wake_fraction"),
        "point_mass": ("kind", "frame", "mass_kg", "position_m"),
        "radar": ("kind", "frame", "position_m", "boresight"),
    }))),
    "use": Key("named", "Pieces placed in the craft.", item=Key("map", "A placed piece.",
               fields=Fields({
                   "file": Key("path", "The YAML file of the piece.", True),
                   "at_m": _pos("The origin of the piece, in body axes.", True),
                   "frame": _ref("frames", "What `body` means inside the piece. The default "
                                 "is body.", default="body"),
                   "mirror": Key("bool", "Make the piece two times: as written (_stbd) and "
                                 "reflected (_port)."),
               }))),
    "mesh": Key("map", "The mesh plan.", fields=Fields({
        "dt_s": _num("The time step.", True, low=0, open_low=True),
        "reference_speed_ms": _num("The reference speed.", True, low=0, open_low=True),
        "speed_range_ms": Key("pair", "The lowest and the highest speed.", True, low=0,
                              open_low=True),
        "parts": Key("named", "Fields of the plan of a part that replace the counts.",
                     refers="parts", item=Key("map", "The plan of a part.", fields=Fields({
                         "chordwise": Key("integer", "Rings along the chord.", low=1),
                         "max_ring_aspect": _num("The largest aspect of a ring.", low=0,
                                                 open_low=True),
                         "tip_inset": _num("The free tip width over the strip width.", low=0,
                                           high=1, open_high=True),
                         "least_strips": Key("integer", "The least number of strips.", low=1),
                     }))),
    })),
    "references": Key("named", "Files of the whole craft (CAD or mesh) to measure the built "
                      "parts against (hs distance) and to list (hs references). No part is made "
                      "from them.",
                      item=Key("map", "A reference.", fields=Fields({
                          "file": Key("path", "The path of the file: .stp, .step, .stl or .3dm.",
                                      True),
                          "unit": Key("choice", "The length unit of the file.", True,
                                      choices=_UNIT),
                          "axes": _ref("axes", "The name of the axes map of the file.", True),
                          "measure": Key("bool", "Measure the built parts against this "
                                         "reference. The default is true.", default=True),
                          "match": Key("named", "For a foil, a strut or a pod (its final name): "
                                       "the names of the groups of the file that it is measured "
                                       "against. A name that the file gives two times gets #2, "
                                       "#3 in the order of the groups (the order of hs "
                                       "references). An empty list: the part is "
                                       "not measured against this reference. A part that is not "
                                       "here is measured against all groups.", refers="parts",
                                       item=Key("texts", "The names of groups of the file.")),
                          "deflection_mm": _num("The largest distance of the triangles of a CAD "
                                                "file from its surface. The default comes from "
                                                "the size of the model.", low=0, open_low=True),
                      }))),
})
"""The keys of a top file. A piece has the same keys except `PIECE_REFUSED`."""

PIECE_REFUSED = ("use", "body", "name", "mesh", "references")
"""The keys that only a top file holds. The mesh plan and the references are for the whole
craft."""


COLUMNS = MappingProxyType({
    "stations": Columns("Typed stations, one row for each, in the order of the span.",
                        required=("le_x_m", "le_y_m", "le_z_m", "chord_m", "section"),
                        angles=("twist",)),
    "stations_gomboc": Columns("Stations on the elements of a .foil file. An empty optional "
                               "cell takes the value of the source.", required=("element",),
                               optional=("chord_m", "section"), angles=("twist",),
                               one_of=("t", "at_y_m", "at_z_m")),
    "stations_cad": Columns("Stations of a part cut from a solid.", required=("station_m",)),
    "pod": Columns("The stations of a pod: distance from the nose and radius.",
                   required=("x_m", "radius_m")),
    "curve": Columns("An open-water curve.", required=("J", "KT"), one_of=("KQ", "10KQ"),
                     other=True),
})
THINGS = MappingProxyType({"values": "value", "axes": "axes map", "sources": "source",
                          "frames": "frame", "servos": "servo", "shafts": "shaft",
                          "parts": "part"})
"""The kinds of things with a name, and the word for one of them."""
OWNERS = ("parts", "frames", "servos", "shafts", "sources")
"""A value cannot have the name of one of these things."""


def _suffix(file: object) -> str | None:
    if not isinstance(file, str) or "." not in file:
        return None
    return "." + file.rsplit(".", 1)[1].lower()


def _source_suffix(origin: Mapping[str, Any], sources: Mapping[str, Any]) -> str | None:
    """The suffix of the file of the source that `from` names, or None if it is not known."""
    name = origin.get("source")
    source = sources.get(name) if isinstance(name, str) else None
    return _suffix(source.get("file")) if isinstance(source, dict) else None


def table_kind(part: Mapping[str, Any], sources: Mapping[str, Any]) -> str | None:
    """The kind of table (a key of `COLUMNS`) of a part, or None: a part with no table, or a
    source that is not in `sources` or not known."""
    kind, origin = part.get("kind"), part.get("from")
    if kind not in ("foil", "strut", "pod"):
        return None
    if not isinstance(origin, dict):
        return "pod" if kind == "pod" else "stations"
    if "solid" in origin:
        return "stations_cad"
    if kind != "pod" and _source_suffix(origin, sources) in GOMBOC:
        return "stations_gomboc"
    return None


_LISTS = ("pair", "vec3", "mat3", "position")
"""The kinds of key whose value can be a list of numbers."""


def key_at(path: KeyPath, data: Mapping[str, Any]) -> Key | None:
    """The key of the table for `path` in a merged description (`data`), or None: a path that
    is not a key of the table, or a key that the kind of its part does not take. An angle key
    (`limits_deg`) gives its stem key (`limits`). An item of a list of numbers (a `pair`, a
    `vec3`, a row or an item of a `mat3`, a position as three numbers) gives the key of the
    list. `data` can lack the last keys of the path."""
    key: Key | None = None
    node: Any = data
    for step in path:
        if isinstance(step, int):
            if key is None or key.kind not in _LISTS:
                return None
        elif key is not None and key.kind == "named":
            key = key.item
        else:
            fields = KEYS if key is None else key.fields
            name = _stem_of(step, fields) if fields is not None else None
            if fields is None or name is None:
                return None
            kind = node.get("kind") if isinstance(node, dict) else None
            if isinstance(kind, str) and kind in fields.by_kind and name not in fields.by_kind[
                    kind]:
                return None
            key = fields.keys[name]
        if isinstance(node, dict):
            node = node.get(step)
        elif isinstance(node, list) and isinstance(step, int) and 0 <= step < len(node):
            node = node[step]
        else:
            node = None
    return key


def default_of[T](path: KeyPath, kind: type[T]) -> T:
    """The default of the key at `path` in the key table (`Key.default`), as `kind` (`float`,
    `str`, `bool`, or `list` for a list of numbers). The names of the path are as written:
    `("parts", "rudder", "frame")`; an angle key gives its default in radians. A key with no
    default, or with a default of another kind, raises: it is a fault of the program."""
    key = key_at(path, {})
    if key is None or key.default is None:
        raise KeyError(f"the key {_dotted(path)} has no default in the key table")
    value = cast(object, list(key.default) if isinstance(key.default, tuple) else key.default)
    if not isinstance(value, kind):
        raise TypeError(f"the default of {_dotted(path)} is not a {kind.__name__}: {value!r}")
    return value


def defaults_under(path: KeyPath, data: Mapping[str, Any]) -> tuple[KeyPath, ...]:
    """The paths of the keys under the map at `path` of a merged description (`data`) that the
    text does not give and that have a default (`Key.default`): for example the `frame` of a
    part. The walk goes into each map and each item of a named map under `path` that the text
    gives, and takes the keys of the kind of a part only. The order is that of the key table.
    An angle key gives `<stem>_deg` (none when the text gives the other unit); a default that is
    a list gives one path for each item. `Text.origin_of` gives the value of each path. A path
    that is not a map of the text, or not a map of the key table, gives `()`."""
    node: Any = data
    for step in path:
        node = node.get(step) if isinstance(node, dict) else None
    key = key_at(path, data) if path else None
    fields = KEYS if not path else None if key is None else key.fields
    if not isinstance(node, dict) or fields is None:
        return ()
    return tuple(_defaults(path, node, fields))


def _defaults(path: KeyPath, node: dict[str, Any], fields: Fields) -> Iterable[KeyPath]:
    kind = node.get("kind")
    names = fields.by_kind[kind] if isinstance(kind, str) and kind in fields.by_kind else (
        tuple(fields.keys))
    for name in names:
        key = fields.keys[name]
        given = [each for each in ([f"{name}_{u}" for u in ANGLE_UNITS] if key.angle else [name])
                 if each in node]
        if not given:
            if key.default is None:
                continue
            written = (*path, f"{name}_deg" if key.angle else name)
            if isinstance(key.default, tuple):
                yield from ((*written, k) for k in range(len(key.default)))
            else:
                yield written
            continue
        value = node[given[0]]
        if key.kind == "map" and key.fields is not None and isinstance(value, dict):
            yield from _defaults((*path, given[0]), value, key.fields)
        elif key.kind == "named" and key.item is not None and key.item.fields is not None and (
                isinstance(value, dict)):
            for item, entry in value.items():
                if isinstance(entry, dict):
                    yield from _defaults((*path, given[0], item), entry, key.item.fields)


def _stem_of(name: str, fields: Fields) -> str | None:
    """The name of the key of `fields` for the key `name` as written: the stem of an angle key
    (`limits_deg` gives `limits`), else the name itself; None if `fields` has no such key."""
    if name in fields.keys and not fields.keys[name].angle:
        return name
    stem, _, unit = name.rpartition("_")
    if unit in ANGLE_UNITS and stem in fields.keys and fields.keys[stem].angle:
        return stem
    return None


def _dotted(path: KeyPath) -> str:
    return ".".join(str(p) for p in path) or "the file"


def _keys_of(fields: Fields, names: Iterable[str]) -> dict[str, tuple[Key, str]]:
    """The key names that a map accepts: each with its key and its stem (`""` if no angle)."""
    found: dict[str, tuple[Key, str]] = {}
    for name in names:
        key = fields.keys[name]
        for each in ([f"{name}_{u}" for u in ANGLE_UNITS] if key.angle else [name]):
            found[each] = (key, name if key.angle else "")
    return found


def _short(item: object) -> str:
    text = repr(item)
    return text if len(text) <= 40 else text[:37] + "..."


def _finite(item: object) -> bool:
    if isinstance(item, bool) or not isinstance(item, int | float):
        return False
    try:
        return math.isfinite(item)
    except OverflowError:  # an int too large for a float
        return False


def _what(doc: str) -> str:
    """`A frame.` gives `a frame`: the words for one thing of a named map."""
    return doc[0].lower() + doc[1:].rstrip(".")


def _limits(key: Key) -> str:
    parts = []
    if key.low is not None:
        parts.append(f"{'>' if key.open_low else '>='} {key.low:g}")
    if key.high is not None:
        parts.append(f"{'<' if key.open_high else '<='} {key.high:g}")
    return " and ".join(parts)


def point_value_message(name: str, link: tuple[str, ...]) -> str:
    """The message of `PointValueInPiece` (ruling V22) for the value `name`, with its chain to
    the point that it reads (the values between, then the point)."""
    *between, point = link
    through = f" through {', '.join(f'`{v}`' for v in between)}" if between else ""
    return (f"the value `{name}` reads the point `{point}`{through}. A value that reads a "
            "point is in body axes: a formula of a piece cannot use it. Inside a piece write the "
            "point itself (it is then in the axes of the piece).")


class _Walk:
    def __init__(self, description: Description, known: Mapping[str, Iterable[str]],
                 point_values: Mapping[str, tuple[str, ...]]) -> None:
        self.description = description
        self.point_values = point_values
        self.errors: list[dict[str, Any]] = []
        data = description.data
        self.names = {kind: set(known.get(kind, ())) for kind in THINGS}
        for kind in THINGS:
            if isinstance(data.get(kind), dict):
                self.names[kind] |= set(data[kind])
        self.names["frames"].add("body")
        self.names["axes"].add("body")
        self.parts = data["parts"] if isinstance(data.get("parts"), dict) else {}
        self.sources = data["sources"] if isinstance(data.get("sources"), dict) else {}
        self.references = data["references"] if isinstance(data.get("references"), dict) else {}

    def origin(self, path: KeyPath) -> Origin:
        for end in range(len(path), 0, -1):
            if path[:end] in self.description.origins:
                return self.description.origins[path[:end]]
        return Origin(str(self.description.top), 1, 1)

    def add(self, kind: str, path: KeyPath, message: str, nearest: str | None = None) -> None:
        where = self.origin(path)
        entry: dict[str, Any] = {"kind": kind, "message": f"{_dotted(path)}: {message}",
                                 "file": where.file, "line": where.line,
                                 "column": where.column, "path": list(path)}
        if nearest is not None:
            entry["nearest"] = nearest
        self.errors.append(entry)

    def unknown(self, kind: str, path: KeyPath, name: str, things: Iterable[str],
                what: str) -> None:
        known = set(things)
        close = difflib.get_close_matches(name, sorted(known), n=1)
        hint = f" Did you mean `{close[0]}`?" if close else ""
        copies = [f"{name}_stbd", f"{name}_port"]
        if all(copy in known for copy in copies):  # a thing of a mirrored piece
            hint = (f" The mirrored piece makes two copies of it: `{copies[0]}` and "
                    f"`{copies[1]}`. Name each copy that you mean.")
        self.add(kind, path, f"no {what} has the name `{name}`.{hint}",
                 close[0] if close else None)

    def map(self, value: dict[str, Any], fields: Fields, path: KeyPath, what: str) -> None:
        names: Iterable[str] = fields.keys
        kind = value.get("kind") if fields.by_kind else None
        known_kind = isinstance(kind, str) and kind in fields.by_kind
        if isinstance(kind, str) and known_kind:
            names, what = fields.by_kind[kind], f"a {kind}"
        accepted = _keys_of(fields, names)
        stems = {stem for _, stem in accepted.values() if stem}
        typos: set[str] = set()  # keys that an unknown key was meant to be: not also missing
        for key, item in value.items():
            if key in accepted:
                self.value(item, accepted[key][0], (*path, key))
            elif key in stems:
                typos.add(key)
                self.add("Unit", (*path, key), f"an angle needs its unit in its name: write "
                         f"`{key}_deg` or `{key}_rad`.")
            else:
                close = difflib.get_close_matches(key, list(accepted), n=1)
                owners = [f"a {k}" for k, keys in fields.by_kind.items() if key in keys]
                if close:
                    typos.add(accepted[close[0]][1] or close[0])
                hint = f" Did you mean `{close[0]}`?" if close else ""
                where = (f"`{key}` is a key of {' or '.join(owners)}, not of {what}."
                         if owners and known_kind else f"`{key}` is not a key of {what}.")
                self.add("UnknownKey", (*path, key), f"{where} The keys of {what} are "
                         f"{', '.join(accepted)}.{hint}", close[0] if close else None)
        for name in dict.fromkeys(name for _, name in accepted.values() if name):
            given = [f"{name}_{u}" for u in ANGLE_UNITS if f"{name}_{u}" in value]
            if len(given) == 2:
                self.add("Unit", path, f"give `{name}` one time: `{given[0]}` or "
                         f"`{given[1]}`, not both.")
            elif not given and fields.keys[name].required and name not in typos:
                self.add("MissingKey", path, f"{what} needs `{name}_deg` or `{name}_rad`: "
                         f"{fields.keys[name].doc}")
        for name in names:
            key = fields.keys[name]
            if key.required and not key.angle and name not in value and name not in typos and (
                    known_kind or not fields.by_kind or name == "kind"):
                words = f" Write one of {', '.join(key.choices)}." if key.choices else ""
                self.add("MissingKey", path, f"{what} needs `{name}`: {key.doc}{words}")
            for need in key.needs if name in value else ():
                if need not in value and need not in typos:
                    self.add("MissingKey", path, f"`{name}` needs `{need}` with it: "
                             f"{fields.keys[need].doc}")
        for group in fields.one_of:
            given = [name for name in group if name in value]
            if len(given) > 1:
                self.add("Conflict", path, f"give one of {' or '.join(group)}, not "
                         f"{' and '.join(given)}.")
            elif not given and not typos & set(group):
                self.add("MissingKey", path, f"{what} needs one of "
                         f"{' or '.join(f'`{g}`' for g in group)}. Write one of them.")

    def wrong(self, item: object, key: Key, path: KeyPath) -> None:
        self.add("WrongKind", path, f"write {KINDS[key.kind]}, not {_short(item)}. {key.doc}")

    def value(self, item: object, key: Key, path: KeyPath) -> None:
        kind = key.kind
        if kind in ("number", "integer"):
            self.number(item, key, path)
        elif kind in ("text", "path"):
            if not isinstance(item, str) or not item.strip():
                self.wrong(item, key, path)
        elif kind == "texts":
            if not isinstance(item, list) or not all(isinstance(e, str) and e.strip()
                                                     for e in item):
                self.wrong(item, key, path)
        elif kind == "bool":
            if not isinstance(item, bool):
                self.wrong(item, key, path)
        elif kind == "choice":
            if item not in key.choices:
                close = difflib.get_close_matches(str(item), key.choices, n=1)
                self.add("WrongKind", path, f"write one of {', '.join(key.choices)}, not "
                         f"{_short(item)}. {key.doc}", close[0] if close else None)
        elif kind == "name":
            if not isinstance(item, str):
                self.wrong(item, key, path)
            elif item not in self.names[key.refers]:
                self.unknown("UnknownName", path, item, self.names[key.refers],
                             THINGS[key.refers])
        elif kind in ("pair", "vec3"):
            size = 2 if kind == "pair" else 3
            if not isinstance(item, list) or len(item) != size:
                self.wrong(item, key, path)
                return
            for index, each in enumerate(item):
                self.number(each, key, (*path, index))
        elif kind == "mat3":
            rows = item if isinstance(item, list) else []
            if len(rows) != 3 or any(not isinstance(r, list) or len(r) != 3 for r in rows):
                self.wrong(item, key, path)
                return
            for i, row in enumerate(rows):
                for j, each in enumerate(row):
                    self.number(each, key, (*path, i, j))
        elif kind == "position":
            if isinstance(item, list):
                self.value(item, Key("vec3", key.doc), path)
            elif isinstance(item, str):
                self.point(item, path, coordinate=False)
            elif isinstance(item, dict):
                self.map(item, key.fields or _IN_AXES, path, "a position in axes")
            else:
                self.wrong(item, key, path)
        elif kind in ("axes", "map"):
            if kind == "axes" and isinstance(item, str):
                self.value(item, _ref("axes", key.doc), path)
            elif isinstance(item, dict) and key.fields is not None:
                self.map(item, key.fields, path, f"`{path[-1]}`")
            else:
                self.wrong(item, key, path)
        elif not isinstance(item, dict) or key.item is None:
            self.wrong(item, key, path)
        else:
            self.named(item, key, path)

    def named(self, value: dict[str, Any], key: Key, path: KeyPath) -> None:
        assert key.item is not None
        fields = key.item.fields
        slips = set(_keys_of(fields, fields.keys)) | set(fields.keys) if fields else set()
        one = _what(key.item.doc)
        the_one = re.sub(r"^an? ", "the ", one)
        for name, entry in value.items():
            here = (*path, name)
            if name in slips:
                self.add("UnknownKey", here, f"`{name}` is a key of {one}, not the name of "
                         f"{one}: indent it under {the_one} that it belongs to. An entry of "
                         f"`{path[-1]}` cannot have the name of a key of its own entry.")
                continue
            if key.refers:
                if name not in self.names[key.refers]:
                    self.unknown("UnknownName", here, name, self.names[key.refers],
                                 THINGS[key.refers])
            else:
                self.name(name, here)
            if fields is not None and isinstance(entry, dict):
                self.map(entry, fields, here, one)
            else:
                self.value(entry, key.item, here)

    def name(self, name: str, path: KeyPath) -> None:
        """The name of a new thing (a value, a frame, a part...)."""
        block = path[0] if len(path) == 2 else ""
        if not re.fullmatch(NAME, name):
            why = "a name is lowercase: a letter a to z, then letters, digits and `_`"
        elif name in RESERVED:
            why = "it is a function or a constant of formulas"
        elif name == "body" and block in ("frames", "axes"):
            why = "`body` is the frame and the axes of the body"
        elif block == "values" and (owner := next((t for t in OWNERS
                                                   if name in self.names[t]), None)):
            why = f"a {THINGS[owner]} has this name, and a formula could not tell them apart"
        else:
            return
        self.add("ReservedName", path, f"the name `{name}` is not allowed: {why}. Choose "
                 "another name.")

    def number(self, item: object, key: Key, path: KeyPath) -> None:
        if isinstance(item, str):
            self.formula(item, path)
            return
        if not _finite(item):
            self.add("WrongKind", path, f"write {KINDS['number']}, not {_short(item)}. {key.doc}")
            return
        assert isinstance(item, int | float)
        if key.kind == "integer" and not float(item).is_integer():
            self.add("WrongKind", path, f"write a whole number, not {item!r}. {key.doc}")
            return
        low_bad = key.low is not None and (item <= key.low if key.open_low else item < key.low)
        high_bad = key.high is not None and (item >= key.high if key.open_high
                                             else item > key.high)
        if low_bad or high_bad:
            self.add("OutOfRange", path, f"{item!r} is out of range: give a number "
                     f"{_limits(key)}. {key.doc}")

    def formula(self, text: str, path: KeyPath) -> None:
        try:
            names = names_of(text)
        except FormulaError as error:
            self.add("Formula", path, f"the formula {text!r} is not valid. {error.message}")
            return
        for name in sorted(names):
            if "." in name:
                self.point(name, path, coordinate=True)
            elif name not in self.names["values"]:
                self.unknown("UnknownName", path, name, self.names["values"], "value")
            elif name in self.point_values:
                self.add("PointValueInPiece", path,
                         point_value_message(name, self.point_values[name]))

    def point(self, text: str, path: KeyPath, *, coordinate: bool) -> None:
        form = POINT + (r"\.[xyz]" if coordinate else "")
        match = re.fullmatch(form, text.strip())
        if match is None:
            shape = "rudder.first.le.x" if coordinate else "rudder.first.le"
            self.add("Formula" if coordinate else "WrongKind", path, f"{text!r} is not a "
                     f"{'coordinate of a point' if coordinate else 'position'}. Write "
                     f"{KINDS['position'] if not coordinate else 'a point as ' + shape}: "
                     "<part>.first, .last or .at(eta), then .le, .te or .qc"
                     + (", then .x, .y or .z." if coordinate else "."))
            return
        part = text.strip().split(".", 1)[0]
        if match[2] is not None:
            try:
                eta = float(match[2])
            except ValueError:
                eta = math.nan
            if not 0.0 <= eta <= 1.0:
                self.add("OutOfRange", path, f"in {text!r}, at(...) takes a number from 0 to 1 "
                         "(the place along the span).")
        if part not in self.names["parts"]:
            self.unknown("UnknownName", path, part, self.names["parts"], "part")
        elif isinstance(entry := self.parts.get(part), dict) and entry.get("kind") in (
                _PART_KIND.choices) and entry.get("kind") not in ("foil", "strut"):
            self.add("WrongKind", path, f"the part `{part}` is a {entry.get('kind')}: only a "
                     "foil or a strut has points.")

    def sources_rules(self) -> None:
        for name, source in self.sources.items():
            if not isinstance(source, dict) or not isinstance(source.get("file"), str):
                continue
            path, suffix, axes = ("sources", name), _suffix(source["file"]), source.get("axes")
            if suffix in GOMBOC:
                if "unit" in source:
                    self.add("UnknownKey", (*path, "unit"), "a .foil file has the unit of its "
                             "format: delete `unit`.")
                if axes is not None:
                    self.add("UnknownKey", (*path, "axes"), "a .foil file has the axes of its "
                             "format: delete `axes`. A .foil source takes `at_m: [x, y, z]`, "
                             "the place of the origin of the file in the axes of this file.")
            elif suffix in STEP:
                if "at_m" in source:
                    self.add("UnknownKey", (*path, "at_m"), "a STEP source takes `axes` (an "
                             "axes map: the axis words and origin_m), not `at_m`. `at_m` is for "
                             "a .foil source.")
                for key in ("unit", "axes"):
                    if key not in source:
                        self.add("MissingKey", path, f"a STEP file needs `{key}`.")
                for key, spec in _AXES_KEYS.items():
                    if isinstance(axes, dict) and key not in axes:
                        self.add("MissingKey", (*path, "axes"), f"the axes of a STEP file "
                                 f"need `{key}`: {spec.doc}")
            else:
                self.add("WrongKind", (*path, "file"), "a source is a Gomboc .foil file or "
                         "a STEP file (.step, .stp). Give a file of one of these kinds.")

    def axes_rules(self) -> None:
        """Each axes map (of the `axes` key, and the map of a STEP source) is a rotation: the
        rule of `AxesMap` (`rotation_problem`). It is checked here, so that a map that nothing
        uses is an error of the text too."""
        maps = self.description.data.get("axes")
        found = [(("axes", name), spec) for name, spec in maps.items()] if isinstance(
            maps, dict) else []
        found += [(("sources", name, "axes"), source.get("axes"))
                  for name, source in self.sources.items() if isinstance(source, dict)]
        for path, spec in found:
            words = [spec.get(key) for key in ("forward", "starboard", "down")] if isinstance(
                spec, dict) else []
            if len(words) != 3 or not all(word in AXIS_WORDS for word in words):
                continue  # no map, or a wrong word: the walk gives its error
            forward, starboard, down = (str(word) for word in words)
            problem = rotation_problem(forward, starboard, down)
            if problem is not None:
                letters = {forward[1], starboard[1], down[1]}
                hint = ("Change the sign of one axis." if len(letters) == 3
                        else "Use each of x, y and z one time.")
                self.add("NotARotation", path, f"{problem}. {hint}")

    def references_rules(self) -> None:
        for name, spec in self.references.items():
            given = spec.get("file") if isinstance(spec, dict) else None
            if isinstance(given, str) and given.strip() and _suffix(given) not in REFERENCE:
                self.add("WrongKind", ("references", name, "file"), "a reference is a STEP file "
                         "(.stp, .step), an STL file (.stl) or a Rhino file (.3dm), in any case. "
                         "Give a file of one of these kinds.")

    def parts_rules(self) -> None:
        for name, part in self.parts.items():
            kind = part.get("kind") if isinstance(part, dict) else None
            if not isinstance(part, dict) or kind not in ("foil", "strut", "pod"):
                continue
            path, origin = ("parts", name), part.get("from")
            if origin is None:
                if "stations" not in part:
                    self.add("MissingKey", path, f"a {kind} with no `from` needs `stations`: "
                             "the path of its table.")
                if kind == "pod" and "nose_m" not in part:
                    self.add("MissingKey", path, "a pod with no `from` needs `nose_m`.")
                self.not_lateral(part, path)
                continue
            if not isinstance(origin, dict):
                continue
            suffix = _source_suffix(origin, self.sources)
            here = (*path, "from", "source")
            if "solid" in origin:
                if suffix is not None and suffix not in STEP:
                    self.add("WrongKind", here, "a part with `solid` is cut from a STEP file: "
                             "name a source with a .step or .stp file.")
                if kind == "pod" and "nose_m" in part:
                    self.add("UnknownKey", (*path, "nose_m"), "a pod cut from a solid gets "
                             "its nose from the solid: delete `nose_m`.")
                for key in ("lateral", "upper") if kind != "pod" else ():
                    if key not in part:
                        self.add("MissingKey", path, f"a part cut from a solid needs `{key}`.")
                for key in ("incidence_deg", "incidence_rad"):
                    if key in origin:
                        self.add("UnknownKey", (*path, "from", key), f"`{key}` is for a part "
                                 "from a .foil source: the solid gives the stations as they "
                                 "are. Delete it, or turn the solid in the source file.")
                if "stations" not in part:
                    self.add("MissingKey", path, f"a {kind} cut from a solid needs `stations`: "
                             "the table of its stations (one column station_m).")
                if "symmetric" in part:
                    self.add("UnknownKey", (*path, "symmetric"), "a foil cut from a solid has "
                             "no `symmetric`: the solid gives the whole foil. Delete it, and "
                             "list the stations over the whole span.")
            elif kind == "pod":
                self.add("MissingKey", (*path, "from"), "a pod from a source is cut from a "
                         "solid of a STEP file: write `solid`.")
            else:
                if suffix is not None and suffix not in GOMBOC:
                    self.add("WrongKind", here, "a part from a source with no `solid` is "
                             "sampled on a Gomboc file: name a source with a .foil file.")
                elif suffix in GOMBOC and "stations" not in part:
                    self.add("MissingKey", path, f"a {kind} from a .foil source needs "
                             "`stations`: the table of its stations (columns element and t, "
                             f"at_y_m or at_z_m). Write `stations: {path[-1]}.stations.csv`; "
                             f"then `hs stations <top file> {path[-1]} --count 7 --spacing "
                             "cosine` writes a first table in that file.")
                self.not_lateral(part, path)

    def not_lateral(self, part: dict[str, Any], path: KeyPath) -> None:
        if "lateral" in part:
            self.add("UnknownKey", (*path, "lateral"), "`lateral` is only for a part cut from "
                     "a solid (`from: {source, solid}`): delete it.")


def check(description: Description, *, piece: bool = False,
          known: Mapping[str, Iterable[str]] | None = None,
          point_values: Mapping[str, tuple[str, ...]] | None = None) -> list[dict[str, Any]]:
    """All errors of the text of a merged description, in one pass; `[]` when it is valid.

    Each error is `{"kind", "message", "file", "line", "column", "path"}` and, where it applies,
    `"nearest"`. With `piece`, the keys of `PIECE_REFUSED` are refused. `known` maps a kind
    of thing (`THINGS`) to the names that exist outside this description. `body` is always a
    frame and an axes map. A formula that reads a value of `point_values` (a value that reads a
    point, with its chain to the point) is `PointValueInPiece`: the caller gives them for a
    piece only.
    """
    walk = _Walk(description, known or {}, point_values or {})
    data = dict(description.data)
    for key in PIECE_REFUSED if piece else ():
        if key in data:
            del data[key]
            walk.add("UnknownKey", (key,), f"a piece cannot hold `{key}`. Write it in the top "
                     "file.")
    top = Fields({k: v for k, v in KEYS.keys.items() if not (piece and k in PIECE_REFUSED)})
    walk.map(data, top, (), "a piece" if piece else "a top file")
    walk.sources_rules()
    walk.axes_rules()
    walk.parts_rules()
    if not piece:
        walk.references_rules()
    return sorted(walk.errors, key=lambda e: (e["file"], e["line"], e["column"]))


def check_table(table: Table, kind: str) -> list[dict[str, Any]]:
    """All errors of the header of a table of the kind `kind` (a key of `COLUMNS`) and of its
    empty required cells. The cells are not evaluated. Each error has `file`, `line`, `column`,
    `column_name` and, for a cell, `row` (from 1). An error of the header is on line 1, column 1.
    """
    columns = COLUMNS[kind]
    errors: list[dict[str, Any]] = []
    file = str(table.path)

    def add(error: str, message: str, name: str, row: int = 0, nearest: str | None = None) -> None:
        where = table.origin(row, name) if row else Origin(file, 1, 1)
        entry: dict[str, Any] = {"kind": error, "message": message, "file": where.file,
                                 "line": where.line, "column": where.column, "path": [],
                                 "column_name": name}
        if row:
            entry["row"] = row
        if nearest is not None:
            entry["nearest"] = nearest
        errors.append(entry)

    angles = [f"{s}_{u}" for s in columns.angles for u in ANGLE_UNITS]
    valid = [*columns.required, *columns.one_of, *columns.optional, *angles]
    typos: set[str] = set()  # columns that an unknown column was meant to be: not also missing
    for name in table.columns:
        if name in columns.angles:
            add("Unit", f"the column `{name}` needs its unit in its name: write `{name}_deg` or "
                f"`{name}_rad`.", name)
        elif name not in valid and not columns.other:
            close = difflib.get_close_matches(name, valid, n=1)
            typos.update(close)
            hint = f" Did you mean `{close[0]}`?" if close else ""
            if ";" in name:
                hint += (" The separator of a table is a comma, not `;`: save the table as CSV "
                         "with commas.")
            add("UnknownKey", f"the column `{name}` is not a column of this table. Its columns "
                f"are {', '.join(valid)}.{hint}", name, nearest=close[0] if close else None)
    for stem in columns.angles:
        given = [f"{stem}_{u}" for u in ANGLE_UNITS if f"{stem}_{u}" in table.columns]
        if len(given) == 2:
            add("Unit", f"give the column `{stem}` one time: `{given[0]}` or `{given[1]}`, not "
                "both.", given[1])
    needed = [name for name in columns.required if name in table.columns]
    for name in columns.required:
        if name not in table.columns and name not in typos:
            add("MissingKey", f"the table has no column `{name}`. {columns.doc}", name)
    chosen = [name for name in columns.one_of if name in table.columns]
    if columns.one_of and len(chosen) != 1 and not (typos & set(columns.one_of)):
        which = " or ".join(columns.one_of)
        add("Conflict" if chosen else "MissingKey", f"the table needs one column of {which}, "
            f"not {len(chosen)}. {columns.doc}", chosen[-1] if chosen else columns.one_of[0])
    needed += chosen[:1] if len(chosen) == 1 else []
    for row, cells in enumerate(table.rows, start=1):
        for name in needed:
            if not cells[name].strip():
                add("MissingKey", f"row {row} has no value in the column `{name}`. Write one.",
                    name, row)
    return sorted(errors, key=lambda e: (e["line"], e["column"]))


def _number_schema(key: Key) -> dict[str, Any]:
    kind = "integer" if key.kind == "integer" else "number"
    schema: dict[str, Any] = {"type": [kind, "string"]}
    if key.low is not None:
        schema["exclusiveMinimum" if key.open_low else "minimum"] = key.low
    if key.high is not None:
        schema["exclusiveMaximum" if key.open_high else "maximum"] = key.high
    return schema


def _key_schema(key: Key) -> dict[str, Any]:
    kind = key.kind
    names = {"type": "string", "pattern": f"^{NAME}$"}
    if kind in ("number", "integer"):
        schema = _number_schema(key)
    elif kind in ("text", "path"):
        schema = {"type": "string", "minLength": 1}
    elif kind == "texts":
        schema = {"type": "array", "items": {"type": "string", "minLength": 1}}
    elif kind == "bool":
        schema = {"type": "boolean"}
    elif kind == "choice":
        schema = {"enum": list(key.choices)}
    elif kind == "name":
        schema = dict(names)
    elif kind in ("pair", "vec3"):
        size = 2 if kind == "pair" else 3
        schema = {"type": "array", "items": _number_schema(key), "minItems": size,
                  "maxItems": size}
    elif kind == "mat3":
        schema = {"type": "array", "items": _key_schema(Key("vec3", "")), "minItems": 3,
                  "maxItems": 3}
    elif kind == "position":
        schema = {"anyOf": [_key_schema(Key("vec3", "")),
                            {"type": "string", "pattern": f"^{POINT}$"},
                            _fields_schema(key.fields or _IN_AXES, _IN_AXES.keys)]}
    elif kind == "axes":
        assert key.fields is not None
        schema = {"anyOf": [names, _fields_schema(key.fields, key.fields.keys)]}
    elif kind == "map":
        assert key.fields is not None
        schema = _map_schema(key.fields)
    else:
        assert key.item is not None
        schema = {"type": "object", "additionalProperties": _key_schema(key.item),
                  "propertyNames": {"pattern": f"^{NAME}$"}}
    return {"description": key.doc, **schema} if key.doc else schema


def _map_schema(fields: Fields) -> dict[str, Any]:
    """With `by_kind`: the union of the keys of all kinds, and for each kind an `if` the file
    has this kind, `then` only its keys."""
    schema = _fields_schema(fields, fields.keys)
    for kind, names in fields.by_kind.items():
        schema.setdefault("allOf", []).append({
            "if": {"properties": {"kind": {"const": kind}}, "required": ["kind"]},
            "then": {"properties": {name: {} for name in _keys_of(fields, names)},
                     "additionalProperties": False},
        })
    return schema


def _fields_schema(fields: Fields, names: Iterable[str]) -> dict[str, Any]:
    """A closed map of the keys `names`. No key is required: one file can be partial. Two keys
    that cannot be together (the two units of an angle, a `one_of` group) are refused."""
    names = list(names)
    properties = {each: _key_schema(key) for each, (key, _) in _keys_of(fields, names).items()}
    groups = [tuple(f"{n}_{u}" for u in ANGLE_UNITS) for n in names if fields.keys[n].angle]
    groups += [g for g in fields.one_of if set(g) <= set(names)]
    schema: dict[str, Any] = {"type": "object", "properties": properties,
                              "additionalProperties": False}
    rules = [{"not": {"required": [a, b]}} for g in groups for i, a in enumerate(g)
             for b in g[i + 1:]]
    if rules:
        schema["allOf"] = rules
    return schema


def _schema(piece: bool) -> dict[str, Any]:
    names = [k for k in KEYS.keys if not (piece and k in PIECE_REFUSED)]
    top = _fields_schema(KEYS, names)
    header = {"type": "object", "properties": {
        "format": {"const": 1},
        "includes": {"type": "array", "items": {"type": "string", "minLength": 1}},
    }, "required": ["format"], "additionalProperties": False}
    top["properties"] = {"header": header, **top["properties"]}
    top["required"] = ["header"]
    title = "A piece of a craft" if piece else "A file of a craft"
    return {"$schema": "https://json-schema.org/draft/2020-12/schema", "title": title, **top}


def json_schema() -> dict[str, Any]:
    """A JSON Schema (draft 2020-12) of one file of a craft (a top file or a file that it
    includes), made from `KEYS`. It holds the keys, their kinds, their limits and the keys of each
    kind of part. It requires only the header: one file can be partial. The required keys and the
    rules that depend on a name or on a file are in `check`, which sees the merged craft."""
    return _schema(piece=False)


def piece_schema() -> dict[str, Any]:
    """The JSON Schema of a piece: that of a top file with no `use`, `body`, `name`, `mesh` or
    `references` (`PIECE_REFUSED`)."""
    return _schema(piece=True)
