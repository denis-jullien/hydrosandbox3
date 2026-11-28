"""Read a reference file as triangles in body axes and metres, for display and for a measure.
No physics.

`read(spec, budget=..., store=...)` gives a `Reference`: the points, the triangles, the group of
each triangle and the groups (design 7.3 of the studio workbench).

- STL (`.stl`): `hydrosandbox.reference.stl`, one group. The points of the file are in its unit:
  they are made metres with the unit of the spec.
- STEP (`.stp`, `.step`): `hydrosandbox.cad.kernel.triangles`, one group for each shape (each
  solid, then each shell that is in no solid, then each face that is in no shell). The kernel
  gives metres. The linear deflection is the one of the spec, else
  `kernel.default_deflection_m` (5e-4 of the size of the shapes); the angular deflection is
  `kernel.ANGULAR_DEFLECTION_RAD`. The names of the groups come from the text of the file
  (`kernel.shape_names`). When the count of names does not agree with the count of shapes, the
  groups are `shape_1`, `shape_2`, ... and `Reference.notes` says so. An empty name gives
  `shape_<k>` for that shape alone.
- `.3dm`: not read yet (an `InvalidDefinition` says so).
- Names: a name that the file gives two times gets `#2`, `#3` in the order of the file.
- Axes: `AxesMap.to_body` of the spec, as for a STEP source; its origin is in the unit of the
  file.
- The budget: no reader makes more triangles than `budget` (`OverBudget`).
- Kept: with a store, the result is kept under the kind `"reference"` (on the disk when the
  store has a folder). The key is made from `VERSION`, the SHA-256 of the file, the unit, the
  axes map, the deflection of the spec and the budget: a changed file is read again; the path
  and the name of the entry are not in the key.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np
from numpy.typing import NDArray

from hydrosandbox.cad import kernel
from hydrosandbox.cad.session import UNITS
from hydrosandbox.errors import InvalidDefinition
from hydrosandbox.reference import stl
from hydrosandbox.reference.spec import ReferenceSpec
from hydrosandbox.store import Store, file_hash, key_of

__all__ = ["BUDGET", "KIND", "VERSION", "Group", "Reference", "read"]

KIND = "reference"
"""The kind of a kept reference in a `Store`."""

VERSION = 1
"""The version of the code of the reader; it is part of the key. Raise it when a change of the
code changes the result of a read: the results kept on the disk then are not used again."""

BUDGET = 6_000_000
"""The default largest count of triangles of one reference (design 7.3)."""

STL_SUFFIXES = (".stl",)
STEP_SUFFIXES = (".stp", ".step")
RHINO_SUFFIXES = (".3dm",)


@dataclass(frozen=True)
class Group:
    """One group of the triangles of a reference: a shape of a STEP file, the one mesh of an STL.

    `name` is unique in the reference. `layer` is the path of the layer in the file (empty when
    the format has no layers), `colour` its RGB colour (None when the file gives none),
    `visible` its first visibility. Its triangles are `first` to `first + count - 1`."""

    name: str
    layer: tuple[str, ...]
    colour: tuple[int, int, int] | None
    visible: bool
    first: int
    count: int


@dataclass(frozen=True, eq=False)
class Reference:
    """A reference file as triangles, for display and for a measure.

    - `name`: the name of the entry of `references`.
    - `points` (n, 3): float64, body axes, metres. The points of an STL are welded; the points
      of a STEP file are not welded from one face to the next.
    - `triangles` (m, 3): int64, indices of `points`.
    - `group` (m,): int32, the index in `groups` of each triangle. The triangles of one group
      are contiguous.
    - `groups`: the groups, in the order of the file.
    - `deflection_m`: the linear deflection that made the triangles of a CAD file, in metres;
      None for a mesh file.
    - `notes`: what the reader says about the result (a name rule that did not apply).

    All arrays are read-only."""

    name: str
    points: NDArray[np.float64]
    triangles: NDArray[np.int64]
    group: NDArray[np.int32]
    groups: tuple[Group, ...]
    deflection_m: float | None
    notes: tuple[str, ...]

    def __post_init__(self) -> None:
        for label in ("points", "triangles", "group"):
            array: NDArray[Any] = getattr(self, label)
            if array.flags.writeable:
                array = array.copy()
                array.setflags(write=False)
                object.__setattr__(self, label, array)


def read(spec: ReferenceSpec, *, budget: int = BUDGET, store: Store | None = None) -> Reference:
    """The triangles of the file of a reference (module docstring). `budget` is the largest
    count of triangles. With `store`, a kept result is used and a new result is kept."""
    file = Path(spec.file)
    if isinstance(budget, bool) or not isinstance(budget, int) or budget < 1:
        raise InvalidDefinition(f"reference {spec.name!r}: budget={budget!r} must be an "
                                "integer >= 1", data={"file": str(file), "budget": budget})
    suffix = file.suffix.lower()
    if suffix in RHINO_SUFFIXES:
        raise InvalidDefinition(f"reference {spec.name!r}: {file}: a Rhino file (.3dm) is not "
                                "read yet", data={"file": str(file)})
    if suffix not in STL_SUFFIXES + STEP_SUFFIXES:
        kinds = ", ".join(STL_SUFFIXES + STEP_SUFFIXES + RHINO_SUFFIXES)
        raise InvalidDefinition(f"reference {spec.name!r}: {file}: a {suffix or 'file'} file "
                                f"is not a reference file ({kinds})", data={"file": str(file)})
    if not file.is_file():
        raise InvalidDefinition(f"reference {spec.name!r}: there is no file at {file}",
                                data={"file": str(file)})
    if spec.unit not in UNITS:
        raise InvalidDefinition(f"reference {spec.name!r}: unit={spec.unit!r} is not one of "
                                f"{', '.join(map(repr, UNITS))}", data={"file": str(file),
                                                                        "unit": spec.unit})
    axes = spec.axes
    key = key_of(KIND, VERSION, file_hash(file), spec.unit,
                 {"forward": axes.forward, "starboard": axes.starboard, "down": axes.down,
                  "origin": list(axes.origin)}, spec.deflection_m, budget)
    kept = None if store is None else store.get(KIND, key)
    if kept is None:
        arrays, record = (_stl if suffix in STL_SUFFIXES else _step)(spec, file, budget)
        if store is None:
            return _reference(spec.name, arrays, record)
        kept = store.put(KIND, key, arrays, record)
    return _reference(spec.name, kept.arrays, kept.record)


Arrays = dict[str, NDArray[Any]]
Record = dict[str, Any]


def _stl(spec: ReferenceSpec, file: Path, budget: int) -> tuple[Arrays, Record]:
    points, triangles, name = stl.read(file, budget)
    body = spec.axes.to_body(points * UNITS[spec.unit], unit=spec.unit)
    return _result(file, body, [triangles], [name], None, [])


def _step(spec: ReferenceSpec, file: Path, budget: int) -> tuple[Arrays, Record]:
    path, site = str(file), f"references.{spec.name}"
    deflection_m = spec.deflection_m
    if deflection_m is None:
        deflection_m = kernel.default_deflection_m(path, site)
    shapes = kernel.triangles(path, deflection_m, kernel.ANGULAR_DEFLECTION_RAD, budget, site)
    if not shapes:
        raise InvalidDefinition(f"reference {spec.name!r}: {file} has no solid, no shell and "
                                "no face", data={"file": path})
    names = kernel.shape_names(path)
    notes: list[str] = []
    if len(names) != len(shapes):
        notes.append(f"the text of the file gives {len(names)} names for {len(shapes)} shapes: "
                     f"the groups are shape_1 to shape_{len(shapes)}")
        names = [""] * len(shapes)
    names = [name or f"shape_{k + 1}" for k, name in enumerate(names)]
    offsets = np.cumsum([0] + [len(points) for points, _ in shapes])
    points_m = np.concatenate([points for points, _ in shapes])
    body = spec.axes.to_body(points_m, unit=spec.unit)
    triangles = [corners + offset
                 for (_, corners), offset in zip(shapes, offsets[:-1], strict=True)]
    return _result(file, body, triangles, names, float(deflection_m), notes)


def _result(file: Path, points: NDArray[np.float64], triangles: Sequence[NDArray[np.int64]],
            names: Sequence[str], deflection_m: float | None,
            notes: Sequence[str]) -> tuple[Arrays, Record]:
    """The arrays and the record of a reference: one block of triangles for each name."""
    counts = [len(block) for block in triangles]
    if sum(counts) == 0:
        raise InvalidDefinition(f"{file}: the kernel gives no triangle for its shapes",
                                data={"file": str(file)})
    groups: list[dict[str, Any]] = []
    first = 0
    for name, count in zip(_numbered(names), counts, strict=True):
        groups.append({"name": name, "layer": [], "colour": None, "visible": True,
                       "first": first, "count": count})
        first += count
    arrays: Arrays = {
        "points": np.asarray(points, dtype=np.float64).reshape(-1, 3),
        "triangles": np.concatenate(triangles).astype(np.int64).reshape(-1, 3),
        "group": np.repeat(np.arange(len(counts), dtype=np.int32), counts),
    }
    return arrays, {"groups": groups, "notes": list(notes), "deflection_m": deflection_m}


def _numbered(names: Sequence[str]) -> list[str]:
    """The names with `#2`, `#3`, ... on the second, third, ... use of one name."""
    seen: dict[str, int] = {}
    out: list[str] = []
    for name in names:
        seen[name] = seen.get(name, 0) + 1
        out.append(name if seen[name] == 1 else f"{name}#{seen[name]}")
    return out


def _reference(name: str, arrays: Mapping[str, NDArray[Any]],
               record: Mapping[str, Any]) -> Reference:
    groups = tuple(Group(str(g["name"]), tuple(str(n) for n in g["layer"]), _colour(g["colour"]),
                         bool(g["visible"]), int(g["first"]), int(g["count"]))
                   for g in record["groups"])
    deflection = record["deflection_m"]
    return Reference(name, arrays["points"], arrays["triangles"], arrays["group"], groups,
                     None if deflection is None else float(deflection), tuple(record["notes"]))


def _colour(value: Sequence[int] | None) -> tuple[int, int, int] | None:
    return None if value is None else (int(value[0]), int(value[1]), int(value[2]))
