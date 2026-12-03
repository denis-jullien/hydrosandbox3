"""Read a reference file as triangles in body axes and metres, for display and for a measure.
No physics.

`read(reference, budget=..., store=...)` gives a `ReferenceMesh`: the points, the triangles, the
group of each triangle and the groups (design 7.3 of the studio workbench). `reference` is an
`hs.Reference` (`hydrosandbox.definition.reference_file`): the file, its placement and `match`.
An error names the file of the reference. The bytes of the file must have the SHA-256 of the
reference: a file that changed after the reference was made is refused (`InvalidDefinition`).

- STL (`.stl`): `hydrosandbox.reference.stl`, one group. The points of the file are in its unit:
  they are made metres with the unit of the placement.
- STEP (`.stp`, `.step`): `hydrosandbox.cad.kernel.triangles`, one group for each shape (each
  solid, then each shell that is in no solid, then each face that is in no shell), from one
  read of the file. The kernel gives metres. The linear deflection is the one of the reference, else
  `kernel.DEFLECTION_OF_SIZE` of the size of the shapes; the angular deflection is
  `kernel.ANGULAR_DEFLECTION_RAD`. The name of a group is the name of its shape in the
  transfer map of the kernel; a shape with no name gets `shape_<k>`, and a note says so. A
  group with faces that the mesher did not make into triangles gets a note too.
- Rhino (`.3dm`): `hydrosandbox.reference.rhino`, one group for each object (a mesh, a Brep, an
  extrusion or a surface; each object of a block instance), with its layer, colour and
  visibility. The meshes that Rhino stored are used; a face that is its whole surface is
  evaluated when it has no stored mesh, or when its group is in `match`, at the deflection of
  the reference, else `kernel.DEFLECTION_OF_SIZE` of the size of the objects. The unit of the model
  in the file must be the unit of the placement (`UnitMismatch`). The points of the file are in
  its unit: they are made metres with the unit of the placement.
- Names: a name that the file gives two times gets `#2`, `#3` in the order of the shapes.
- Axes: `Placement.to_body` of the placement of the reference (`hs.Placement`): the points in metres
  turned by index and sign, then moved by `at_m`. The reader reads the placement against the
  body axes (`at_m` in body axes, `axes` the axes of the file against the body axes). A craft
  gives its references so (`hs.Craft.references`: the craft turned them). For a reference of a
  craft file in other axes that is not on the craft, give the reference that the craft turned.
- The size: a STEP file over `kernel.LARGEST_STEP_FILE_MB` and a Rhino file over
  `LARGEST_RHINO_FILE_MB` are refused before a reader opens them (`OverBudget`).
- The budget: no reader makes more triangles than `budget` (`OverBudget`; for a STEP file the
  guards of `kernel.triangles`; for a Rhino file the count of the stored meshes before their
  arrays, and the grid of each evaluated face before its points, with `kernel.FACE_BUDGET` for
  one face).
- Kept: with a store, the result is kept under the kind `"reference"` (on the disk when the
  store has a folder); `kept(name, key, store)` gives it back with no read of the file. `read`
  looks in the store first: a kept read needs no file (a saved project on another machine), and
  the checks of the file (it is there, its size, its SHA-256) apply only to a read. The
  key is made from `VERSION`, the SHA-256 of the reference, the placement (unit, axes, `at_m`),
  the deflection of the reference, the budget, and the rules of the kernel (`DEFLECTION_OF_SIZE`,
  `ANGULAR_DEFLECTION_RAD`): a changed file is read again; the path and the name of the
  reference are not in the key. For a Rhino file the key also has the sorted names
  of the groups that a `match` list of the reference names (they select the faces that are made from
  the exact surface); the names of the parts in `match` are not in it. `match` does not change
  the triangles of a STEP or an STL file: it is not in their key.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np
from numpy.typing import NDArray

from hydrosandbox._site import files_from_hint
from hydrosandbox.cad import kernel
from hydrosandbox.definition import reference_file
from hydrosandbox.errors import InvalidDefinition
from hydrosandbox.placement import UNITS
from hydrosandbox.reference import rhino as rhino_file
from hydrosandbox.reference import stl
from hydrosandbox.reference.names import numbered
from hydrosandbox.store import Store, file_hash, key_of

__all__ = ["BUDGET", "KIND", "LARGEST_RHINO_FILE_MB", "VERSION", "Group", "ReferenceMesh", "kept",
           "key", "read"]

KIND = "reference"
"""The kind of a kept reference in a `Store`."""

VERSION = 5
"""The version of the code of the reader; it is part of the key. Raise it when a change of the
code changes the result of a read: the results kept on the disk then are not used again.
2: names from the transfer map of the kernel, the face counts of the groups. 3: a Rhino file is
read (it was refused). 4: the groups of `match` are in the key of a Rhino file;
`Group.faces_evaluated`. 5: a placement (`hs.Placement`) in the place of the axes map; the key
holds the SHA-256 of the reference."""

BUDGET = 6_000_000
"""The default largest count of triangles of one reference (design 7.3)."""

LARGEST_RHINO_FILE_MB = 500.0
"""The largest Rhino file that is read as a reference, in megabytes (1e6 bytes). The reader of
rhino3dm loads the whole file before the triangles can be counted: a file of 211 MB took 825 MB
(measured). A guard on the memory, not physics. A STEP file has `kernel.LARGEST_STEP_FILE_MB`;
the STL reader checks the size of a file against the budget itself."""

STL_SUFFIXES = (".stl",)
STEP_SUFFIXES = (".stp", ".step")
RHINO_SUFFIXES = (".3dm",)


@dataclass(frozen=True)
class Group:
    """One group of the triangles of a reference: a shape of a STEP file, the one mesh of an STL,
    an object of a Rhino file.

    `name` is unique in the reference. `layer` is the path of the layer in the file (empty when
    the format has no layers), `colour` its RGB colour (None when the file gives none),
    `visible` its first visibility. Its triangles are `first` to `first + count - 1`. `faces` is
    the count of faces of a CAD shape and `faces_with_no_triangles` those that the mesher did
    not make into triangles, or, in a Rhino file, the trimmed faces with no stored mesh (both 0
    for a mesh file or a mesh object). `faces_evaluated`: in a Rhino file, the faces made from
    their exact surface (the other faces with triangles use the meshes that Rhino stored); 0
    for the other formats."""

    name: str
    layer: tuple[str, ...]
    colour: tuple[int, int, int] | None
    visible: bool
    first: int
    count: int
    faces: int = 0
    faces_with_no_triangles: int = 0
    faces_evaluated: int = 0


@dataclass(frozen=True, eq=False)
class ReferenceMesh:
    """A reference file as triangles, for display and for a measure.

    - `name`: the name of the entry of `references`.
    - `points` (n, 3): float64, body axes, metres. The points of an STL are welded; the points
      of a STEP file and of a Rhino file are not welded from one face to the next.
    - `triangles` (m, 3): int64, indices of `points`.
    - `group` (m,): int32, the index in `groups` of each triangle. The triangles of one group
      are contiguous.
    - `groups`: the groups: for a STEP file in the order of the kernel (module docstring),
      for the other files in the order of the file.
    - `deflection_m`: the linear deflection that made the triangles of a CAD file, in metres;
      None for a mesh file, and for a Rhino file in which no face was evaluated (all its
      triangles are the meshes that Rhino stored).
    - `notes`: what the reader says about the result (shapes with no name, faces with no
      triangles).
    - `key`: the key of the read (`key(reference, budget)`), so that a later measure names the
      reference with no second read of the file; None for a reference made by hand.

    All arrays are read-only (an array that can be written is copied)."""

    name: str
    points: NDArray[np.float64]
    triangles: NDArray[np.int64]
    group: NDArray[np.int32]
    groups: tuple[Group, ...]
    deflection_m: float | None
    notes: tuple[str, ...]
    key: str | None = None

    def __post_init__(self) -> None:
        for label in ("points", "triangles", "group"):
            array: NDArray[Any] = getattr(self, label)
            if array.flags.writeable:
                array = array.copy()
                array.setflags(write=False)
                object.__setattr__(self, label, array)


def key(reference: reference_file.Reference, budget: int) -> str:
    """The key of the kept result of a read (module docstring). It does not read the file: the
    reference holds the SHA-256 of its bytes."""
    placement = reference.placement
    parts: list[Any] = [reference.sha256, placement.unit,
                        {"axes": list(placement.axes), "at_m": list(placement.at_m)},
                        reference.deflection_m, budget,
                        {"deflection_of_size": kernel.DEFLECTION_OF_SIZE,
                         "angular_deflection_rad": kernel.ANGULAR_DEFLECTION_RAD}]
    if Path(reference.path).suffix.lower() in RHINO_SUFFIXES:
        parts.append({"match_groups": sorted({group for _, groups in reference.match
                                              for group in groups})})
    return key_of(KIND, VERSION, *parts)


def read(reference: reference_file.Reference, *, budget: int = BUDGET,
         store: Store | None = None) -> ReferenceMesh:
    """The triangles of the file of a reference (module docstring). `budget` is the largest
    count of triangles. With `store`, a kept result is used and a new result is kept."""
    if not isinstance(reference, reference_file.Reference):
        raise InvalidDefinition(f"read: reference is {type(reference).__name__}, give hs.Reference",
                                data={"type": type(reference).__name__})
    file = reference.file
    if isinstance(budget, bool) or not isinstance(budget, int) or budget < 1:
        raise InvalidDefinition(f"reference {reference.name!r}: budget={budget!r} must be an "
                                "integer >= 1", data={"file": str(file), "budget": budget})
    suffix = file.suffix.lower()
    if suffix not in STL_SUFFIXES + STEP_SUFFIXES + RHINO_SUFFIXES:
        kinds = ", ".join(STL_SUFFIXES + STEP_SUFFIXES + RHINO_SUFFIXES)
        raise InvalidDefinition(f"reference {reference.name!r}: {file}: a {suffix or 'file'} file "
                                f"is not a reference file ({kinds})", data={"file": str(file)})
    found = key(reference, budget)
    kept = None if store is None else store.get(KIND, found)
    if kept is None:
        # The file is needed only for a read: a kept read needs no file (review M6).
        if not file.is_file():
            raise InvalidDefinition(f"reference {reference.name!r}: there is no file at {file}"
                                    f"{files_from_hint(reference.path, str(file))}",
                                    data={"file": str(file)})
        largest_mb = (kernel.LARGEST_STEP_FILE_MB if suffix in STEP_SUFFIXES else
                      LARGEST_RHINO_FILE_MB if suffix in RHINO_SUFFIXES else None)
        if largest_mb is not None:
            kernel.size_guard(file, largest_mb, "a STEP file" if suffix in STEP_SUFFIXES else
                              "a Rhino file", "export only the parts to compare")
        now = file_hash(file)
        if now != reference.sha256:
            raise InvalidDefinition(
                f"reference {reference.name!r}: {file}: the bytes of the file have the SHA-256 "
                f"{now}, not {reference.sha256}: the file changed after the reference was made; "
                "make the reference again", data={"file": str(file), "sha256": now,
                                         "expected": reference.sha256})
        reader = (_stl if suffix in STL_SUFFIXES else _rhino if suffix in RHINO_SUFFIXES
                  else _step)
        arrays, record = reader(reference, file, budget)
        if store is None:
            return _reference(reference.name, arrays, record, found)
        kept = store.put(KIND, found, arrays, record)
        del arrays
    return _reference(reference.name, kept.arrays, kept.record, found)


def kept(name: str, key: str, store: Store) -> ReferenceMesh | None:
    """The `ReferenceMesh` that a read kept in `store` under `key` (`ReferenceMesh.key`, or
    `key(reference, budget)`), with the name `name`; None when the store does not have it. It does
    not open the file of the reference: a process that did not read it (the server of the studio
    after its worker) gets the result of the read."""
    found = store.get(KIND, key)
    return None if found is None else _reference(name, found.arrays, found.record, key)


Arrays = dict[str, NDArray[Any]]
Record = dict[str, Any]


def _stl(reference: reference_file.Reference, file: Path, budget: int) -> tuple[Arrays, Record]:
    points, triangles, name = stl.read(file, budget)
    points *= UNITS[reference.unit]  # the reader gives a new float64 array: made metres in place
    body = reference.placement.to_body(points)
    del points
    group = _group(name, 0, len(triangles), 0, 0)
    return _arrays(body, triangles, np.zeros(len(triangles), dtype=np.int32), [group], None,
                   [])


def _step(reference: reference_file.Reference, file: Path, budget: int) -> tuple[Arrays, Record]:
    path, site = str(file), f"references.{reference.name}"
    made = kernel.triangles(path, reference.deflection_m, kernel.ANGULAR_DEFLECTION_RAD, budget,
                            site)
    shapes = made.shapes
    counts = [len(shape.triangles) for shape in shapes]
    if sum(counts) == 0:
        raise InvalidDefinition(f"reference {reference.name!r}: {file}: the kernel gives no "
                                "triangle for its shapes", data={"file": path})
    names = numbered([shape.name or f"shape_{k + 1}" for k, shape in enumerate(shapes)])
    notes: list[str] = []
    unnamed = [names[k] for k, shape in enumerate(shapes) if not shape.name]
    if unnamed:
        notes.append(f"{len(unnamed)} of {len(shapes)} shapes have no name in the file: "
                     f"{', '.join(unnamed)}")
    points = np.empty((sum(len(shape.points) for shape in shapes), 3))
    triangles = np.empty((sum(counts), 3), dtype=np.int64)
    group = np.empty(sum(counts), dtype=np.int32)
    groups: list[dict[str, Any]] = []
    at_point = at_triangle = 0
    for k, (shape, name) in enumerate(zip(shapes, names, strict=True)):
        n, m = len(shape.points), len(shape.triangles)
        points[at_point:at_point + n] = shape.points
        np.add(shape.triangles, at_point, out=triangles[at_triangle:at_triangle + m])
        group[at_triangle:at_triangle + m] = k
        groups.append(_group(name, at_triangle, m, shape.faces, shape.faces_with_no_triangles))
        if shape.faces_with_no_triangles:
            note = (f"group {name}: {shape.faces_with_no_triangles} of {shape.faces} faces gave "
                    f"no triangles at a deflection of {shape.deflection_m * 1000.0:.4g} mm")
            if shape.deflection_m != made.deflection_m:
                note += (f" (the default), so the group was made at that deflection, not at "
                         f"{made.deflection_m * 1000.0:.4g} mm")
            notes.append(note)
        at_point += n
        at_triangle += m
    deflection_m = made.deflection_m
    del made, shapes
    body = reference.placement.to_body(points)  # the kernel gives metres
    del points
    return _arrays(body, triangles, group, groups, deflection_m, notes)


def _rhino(reference: reference_file.Reference, file: Path, budget: int) -> tuple[Arrays, Record]:
    made = rhino_file.read(reference, file, budget, face_budget=kernel.FACE_BUDGET,
                           deflection_of_size=kernel.DEFLECTION_OF_SIZE)
    points = made.points
    points *= UNITS[reference.unit]  # a new float64 array of the reader: made metres in place
    body = reference.placement.to_body(points)
    del points
    return _arrays(body, made.triangles, made.group, made.groups, made.deflection_m, made.notes)


def _group(name: str, first: int, count: int, faces: int, empty: int) -> dict[str, Any]:
    return {"name": name, "layer": [], "colour": None, "visible": True, "first": first,
            "count": count, "faces": faces, "faces_with_no_triangles": empty,
            "faces_evaluated": 0}


def _arrays(points: NDArray[np.float64], triangles: NDArray[np.int64], group: NDArray[np.int32],
            groups: Sequence[Mapping[str, Any]], deflection_m: float | None,
            notes: Sequence[str]) -> tuple[Arrays, Record]:
    """The arrays (made read-only, not copied) and the record of a reference."""
    for array in (points, triangles, group):
        array.setflags(write=False)
    return ({"points": points, "triangles": triangles, "group": group},
            {"groups": list(groups), "notes": list(notes), "deflection_m": deflection_m})


def _reference(name: str, arrays: Mapping[str, NDArray[Any]],
               record: Mapping[str, Any], found: str) -> ReferenceMesh:
    groups = tuple(Group(str(g["name"]), tuple(str(n) for n in g["layer"]), _colour(g["colour"]),
                         bool(g["visible"]), int(g["first"]), int(g["count"]), int(g["faces"]),
                         int(g["faces_with_no_triangles"]), int(g["faces_evaluated"]))
                   for g in record["groups"])
    deflection = record["deflection_m"]
    return ReferenceMesh(name, arrays["points"], arrays["triangles"], arrays["group"], groups,
                     None if deflection is None else float(deflection), tuple(record["notes"]),
                     found)


def _colour(value: Sequence[int] | None) -> tuple[int, int, int] | None:
    return None if value is None else (int(value[0]), int(value[1]), int(value[2]))
