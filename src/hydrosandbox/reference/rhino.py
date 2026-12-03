"""Read a Rhino file (`.3dm`) as triangles, for display and for a measure. No physics.

`read(reference, file, budget, ...)` gives a `Made` (`reference` is an `hs.Reference`): the points
in the unit and in the axes of the file, the triangles, the group of each triangle, the groups and
the notes.
`hydrosandbox.reference.reader` makes the points body axes and metres. The file is read with
`hydrosandbox.rhino`, the one module that imports rhino3dm.

- Unit. The unit of the model in the file must be the unit of the placement of the reference: a
  wrong unit scales each distance (1000 for mm and m, 25.4 for mm and inch). When they differ,
  `UnitMismatch` names both (data `file_unit` and `unit`) and the factor; a model in a unit that a
  reference does not take (`UNITS`: mm, m, inch) must be saved in one of them. A file that gives no
  unit is read in the unit of the reference, and a note says so.
- Groups. One group for each object of the kinds Mesh, Brep, Extrusion and Surface, in the
  order of the file; each object of a block instance is one group (`hydrosandbox.rhino`). The
  name of a group is the name of its object; for an object with no name, the name of its block;
  else `<layer>_<n>`: the last name of the path of its layer, and its number (1, 2, ...) among
  the objects with no name on that layer. A name that comes again gets `#2`, `#3` in the order
  of the file (`numbered`). `layer`, `colour` and `visible` come from `hydrosandbox.rhino`.
  `faces` is the count of faces of a Brep, a Surface or an Extrusion (0 for a mesh);
  `faces_evaluated` the count of its faces made from their exact surface.
- Triangles of a group.
  - Mesh: its triangles (a quad gives two).
  - Brep and Surface, face by face: a face that is a whole surface is evaluated
    (`RhinoFace.evaluate`) when it has no stored mesh, or when its group is named in a `match`
    list of the reference (so that a coarse stored mesh does not limit a measure). Every other face
    uses the mesh that Rhino stored. A face that is not a whole surface and has no stored mesh
    gives no triangle: it counts in `faces_with_no_triangles`, and a note names its group.
  - Extrusion: its stored mesh, when it has one and its group is not in `match`; else the
    faces of its Brep, as for a Brep (its caps are trimmed faces with no mesh of their own: they
    give no triangle; in `match` the stored mesh of the extrusion is not used, as it cannot be
    split by face, and a note says so).
- Deflection of an evaluated face: the deflection of the reference, else `deflection_of_size` of the
  longest side of the box of the objects (as for a STEP file). `Made.deflection_m` is the
  deflection of the evaluated faces in metres, or None when no face was evaluated.
- Budget. A first pass counts the triangles of the stored meshes, object by object, with no
  array (a quad counts as two). At the first object that passes `budget` the read stops: the
  count goes on, with no array, only to give the count of each top layer of the whole file in
  the message of `OverBudget` (a hidden top layer is marked). Then each face to evaluate gets
  the limit min(`face_budget`, the rest of the budget): `RhinoFace.evaluate` raises
  `OverBudget` before the triangles of a grid over it are made (after the sag was measured on a
  grid under the limit; `hydrosandbox.rhino`). Then
  the arrays are made one time, to their full size, and the stored meshes are copied in one at a
  time. All objects are read: the objects of hidden layers too.
- Other kinds (curves, points, annotations, SubD, ...) are counted in one note. A block
  instance that cannot be read has a note.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import numpy as np
from numpy.typing import NDArray

from hydrosandbox.definition.reference_file import Reference
from hydrosandbox.errors import InvalidDefinition, OverBudget, UnitMismatch
from hydrosandbox.placement import UNITS
from hydrosandbox.reference.names import numbered
from hydrosandbox.rhino import RhinoFace, RhinoObject, open_file

__all__ = ["READ_KINDS", "Made", "read"]

READ_KINDS = ("Mesh", "Brep", "Extrusion", "Surface")
"""The kinds of objects that give triangles."""

_LISTED = 8
"""The most names that one note lists."""

_MM_PER_M = 1000.0

Arrays = tuple[NDArray[np.float64], NDArray[np.int64]]


@dataclass(frozen=True)
class Made:
    """The triangles of a Rhino file (module docstring): `points` (n, 3) in the unit and the
    axes of the file, `triangles` (m, 3), `group` (m,), the `groups` as records (as the reader
    keeps them), `deflection_m` and `notes`."""

    points: NDArray[np.float64]
    triangles: NDArray[np.int64]
    group: NDArray[np.int32]
    groups: list[dict[str, Any]]
    deflection_m: float | None
    notes: list[str]


@dataclass
class _Piece:
    """One part of the triangles of a group: the stored mesh of the object (`face` None), the
    stored mesh of a face, or a face to evaluate (`arrays` after the evaluation)."""

    evaluate: bool
    face: RhinoFace | None
    points: int = 0
    triangles: int = 0
    arrays: Arrays | None = None


@dataclass
class _Plan:
    item: RhinoObject
    name: str
    pieces: list[_Piece] = field(default_factory=list[_Piece])
    empty: int = 0
    unused_stored: bool = False  # an extrusion in `match`: its stored mesh is not used

    @property
    def stored(self) -> int:
        return sum(piece.triangles for piece in self.pieces if not piece.evaluate)


def read(reference: Reference, file: Path, budget: int, *, face_budget: int,
         deflection_of_size: float) -> Made:
    """The triangles of the Rhino file of `reference` (module docstring)."""
    model = open_file(file, f"references.{reference.name}")
    notes: list[str] = []
    if model.unit != reference.unit:
        if model.unit:
            raise _unit_mismatch(file, model.unit, reference.unit)
        notes.append(f"the file gives no unit: it is read in the unit of the reference, "
                     f"{reference.unit}")
    readable: list[RhinoObject] = []
    skipped: Counter[str] = Counter()
    for item in model.objects():
        if item.problem:
            notes.append(f"a block instance{_named(item.name)} on the layer "
                         f"{'::'.join(item.layer)} is not read: {item.problem}")
        elif item.kind in READ_KINDS:
            readable.append(item)
        else:
            skipped[item.kind] += 1
    names, nameless = _names(readable)
    wanted = {name for _, names_of_part in reference.match for name in names_of_part}
    plans: list[_Plan] = []
    layers: Counter[str] = Counter()
    total, stopped = 0, None
    for item, name in zip(readable, names, strict=True):
        plan = _plan(item, name, name in wanted)
        layers[item.layer[0] if item.layer else ""] += plan.stored
        total += plan.stored
        if stopped is None and total > budget:
            stopped = (name, total)
        if stopped is None:
            plans.append(plan)
    if stopped is not None:
        hidden = {path[0] for path, shown in zip(model.layers, model.layers_visible, strict=True)
                  if len(path) == 1 and not shown}
        raise _over_stored(file, budget, stopped, layers, total, hidden)
    unit_m = UNITS[reference.unit]
    deflection_file_unit = _deflection(reference, plans, unit_m, deflection_of_size)
    used = total
    for plan in plans:
        for piece in plan.pieces:
            if not piece.evaluate or piece.face is None or deflection_file_unit is None:
                continue
            limit = min(face_budget, budget - used)
            try:
                points, triangles = piece.face.evaluate(deflection_file_unit, limit)
            except OverBudget as error:
                raise _over_face(file, budget, face_budget, plan.name, error,
                                 deflection_file_unit * unit_m, total) from None
            piece.arrays = (points, triangles)
            piece.points, piece.triangles = len(points), len(triangles)
            used += len(triangles)
    made = _filled(file, plans)
    notes += _notes(plans, readable, nameless, skipped, deflection_file_unit, unit_m)
    if not len(made[1]):
        raise InvalidDefinition(f"Rhino file {file}: it gives no triangle"
                                + (f" ({'; '.join(notes)})" if notes else ""),
                                data={"file": str(file)})
    return Made(*made, deflection_m=(None if deflection_file_unit is None
                                     else deflection_file_unit * unit_m),
                notes=notes)


def _named(name: str) -> str:
    return f" {name}" if name else " (no name)"


def _names(items: Sequence[RhinoObject]) -> tuple[list[str], list[str]]:
    """The names of the groups and the names given to objects with no name (module
    docstring)."""
    given: list[str] = []
    count: Counter[str] = Counter()
    for item in items:
        if item.name:
            given.append(item.name)
            continue
        if item.blocks:
            base = item.blocks[-1]
        else:
            leaf = item.layer[-1] if item.layer else "object"
            count[leaf] += 1
            base = f"{leaf}_{count[leaf]}"
        given.append(base)
    names = numbered(given)
    return names, [names[k] for k, item in enumerate(items) if not item.name]


def _plan(item: RhinoObject, name: str, matched: bool) -> _Plan:
    """Which mesh each face of `item` uses (module docstring); counts only, no array."""
    plan = _Plan(item, name)
    whole_object = item.kind in ("Mesh", "Extrusion")
    size = item.stored_size() if whole_object else None
    if size is not None and not (matched and item.kind == "Extrusion"):
        plan.pieces.append(_Piece(False, None, *size))
        return plan
    plan.unused_stored = size is not None
    for face in item.faces():
        stored = None if matched and face.is_whole_surface else face.stored_size()
        if stored is not None:
            plan.pieces.append(_Piece(False, face, *stored))
        elif face.is_whole_surface:
            plan.pieces.append(_Piece(True, face))
        else:
            plan.empty += 1
    return plan


def _deflection(reference: Reference, plans: Sequence[_Plan], unit_m: float,
                deflection_of_size: float) -> float | None:
    """The deflection of the evaluated faces in the unit of the file; None with no such
    face."""
    if not any(piece.evaluate for plan in plans for piece in plan.pieces):
        return None
    if reference.deflection_m is not None:
        return reference.deflection_m / unit_m
    boxes = [box for plan in plans if (box := plan.item.box()) is not None]
    if not boxes:
        raise InvalidDefinition(f"Rhino file {reference.file}: its objects give no box, so the "
                                "default deflection cannot be found: give deflection_mm",
                                data={"file": str(reference.file)})
    low = np.min([box[0] for box in boxes], axis=0)
    high = np.max([box[1] for box in boxes], axis=0)
    size_file_unit = float((high - low).max())
    if not size_file_unit > 0.0:
        raise InvalidDefinition(f"Rhino file {reference.file}: the box of its objects has no "
                                "size, so the default deflection cannot be found: give "
                                "deflection_mm",
                                data={"file": str(reference.file)})
    return deflection_of_size * size_file_unit


def _filled(file: Path, plans: Sequence[_Plan]) -> tuple[NDArray[np.float64],
                                                          NDArray[np.int64], NDArray[np.int32],
                                                          list[dict[str, Any]]]:
    """The arrays, made one time to their full size, and the group records."""
    count_points = sum(piece.points for plan in plans for piece in plan.pieces)
    count_triangles = sum(piece.triangles for plan in plans for piece in plan.pieces)
    points = np.empty((count_points, 3))
    triangles = np.empty((count_triangles, 3), dtype=np.int64)
    group = np.empty(count_triangles, dtype=np.int32)
    groups: list[dict[str, Any]] = []
    at_point = at_triangle = 0
    for k, plan in enumerate(plans):
        first = at_triangle
        for piece in plan.pieces:
            arrays = piece.arrays if piece.evaluate else (
                plan.item.stored_mesh() if piece.face is None else piece.face.stored_mesh())
            piece.arrays = None
            if arrays is None or arrays[0].shape != (piece.points, 3) or len(arrays[1]) != (
                    piece.triangles):
                raise InvalidDefinition(f"Rhino file {file}: a mesh of the group {plan.name} "
                                        "does not have the size that was counted",
                                        data={"file": str(file), "group": plan.name})
            n, m = piece.points, piece.triangles
            points[at_point:at_point + n] = arrays[0]
            np.add(arrays[1], at_point, out=triangles[at_triangle:at_triangle + m])
            del arrays
            at_point += n
            at_triangle += m
        group[first:at_triangle] = k
        item = plan.item
        groups.append({"name": plan.name, "layer": list(item.layer),
                       "colour": None if item.colour is None else list(item.colour),
                       "visible": item.visible, "first": first, "count": at_triangle - first,
                       "faces": item.face_count, "faces_with_no_triangles": plan.empty,
                       "faces_evaluated": sum(piece.evaluate for piece in plan.pieces)})
    return points, triangles, group, groups


def _notes(plans: Sequence[_Plan], readable: Sequence[RhinoObject],
           nameless: Sequence[str], skipped: Counter[str], deflection_file_unit: float | None,
           unit_m: float) -> list[str]:
    notes: list[str] = []
    if nameless:
        notes.append(f"{len(nameless)} of {len(readable)} objects have no name in the file; "
                     f"their groups have the name of their block or of their layer: "
                     f"{_listed(nameless)}")
    for plan in plans:
        if plan.empty and plan.unused_stored:
            notes.append(f"group {plan.name} is in match: its whole faces are made from their "
                         f"exact surface; its {plan.empty} trimmed faces (the caps) give no "
                         "triangles, because the stored mesh of the extrusion is not used (it "
                         "cannot be split by face)")
        elif plan.empty:
            notes.append(f"group {plan.name}: {plan.empty} of {plan.item.face_count} faces are "
                         "trimmed and the file has no mesh for them: they give no triangles")
        elif not any(piece.triangles for piece in plan.pieces):
            notes.append(f"group {plan.name}: the {plan.item.kind} has no triangle in the file")
    evaluated = [piece for plan in plans for piece in plan.pieces if piece.evaluate]
    if evaluated and deflection_file_unit is not None:
        made = sum(piece.triangles for piece in evaluated)
        deflection_mm = deflection_file_unit * unit_m * _MM_PER_M
        notes.append(f"{len(evaluated)} faces were made into {made} triangles from their exact "
                     f"surface at a deflection of {deflection_mm:.4g} mm; the other faces use the "
                     "meshes that Rhino stored")
    if skipped:
        notes.append("objects that are not a mesh or a surface are not read: "
                     + ", ".join(f"{count} {kind}" for kind, count in skipped.items()))
    return notes


def _listed(names: Sequence[str]) -> str:
    shown = ", ".join(names[:_LISTED])
    return shown if len(names) <= _LISTED else f"{shown} and {len(names) - _LISTED} more"


def _unit_mismatch(file: Path, file_unit: str, unit: str) -> UnitMismatch:
    data: dict[str, object] = {"file": str(file), "file_unit": file_unit, "unit": unit}
    if file_unit not in UNITS:
        return UnitMismatch(
            f"Rhino file {file}: the unit of its model is {file_unit}; a reference takes the "
            f"unit {', '.join(UNITS)}: save the model in one of them in Rhino", data=data)
    scale = UNITS[unit] / UNITS[file_unit]  # the factor of each distance read with `unit`
    wrong = (f"{scale:.6g} times too large" if scale > 1.0 else
             f"{1.0 / scale:.6g} times too small")
    return UnitMismatch(
        f"Rhino file {file}: the unit of its model is {file_unit}, but the reference gives "
        f"unit: {unit} (each distance would be {wrong}): write unit: {file_unit}",
        data={**data, "factor": scale})


def _over_stored(file: Path, budget: int, stopped: tuple[str, int], layers: Counter[str],
                 total: int, hidden: set[str]) -> OverBudget:
    name, count = stopped
    each = "; ".join(f"{layer or '(no layer)'} {value}"
                     + (" (hidden)" if layer in hidden else "")
                     for layer, value in layers.most_common() if value)
    return OverBudget(
        f"Rhino file {file}: the meshes that Rhino stored pass the budget of {budget} "
        f"triangles at the group {name} ({count} triangles to there), before any array. The "
        f"stored meshes of each top layer of the whole file, hidden layers too (a hidden layer is "
        f"read): {each} (all: {total}). Make the reference smaller: delete layers or objects in "
        "a copy of the file, or mesh them coarser in Rhino",
        data={"count": count, "budget": budget, "file": str(file), "estimated": False,
              "group": name, "layers": dict(layers), "total": total,
              "hidden_layers": sorted(hidden & set(layers))})


def _over_face(file: Path, budget: int, face_budget: int, name: str, error: OverBudget,
               deflection_m: float, stored: int) -> OverBudget:
    data = error.data
    limit = data["budget"]
    what = (f"the budget of {face_budget} for one face" if limit == face_budget else
            f"the rest of the budget ({limit} of {budget}; the meshes that Rhino stored have "
            f"{stored})")
    return OverBudget(
        f"Rhino file {file}: face {data['face']} of the group {name} needs {data['count']} "
        f"triangles or more from its exact surface for a deflection of "
        f"{deflection_m * _MM_PER_M:.4g} mm, more than {what}. Give a larger deflection "
        "(deflection_mm of the reference)",
        data={"count": data["count"], "budget": budget, "file": str(file), "estimated": False,
              "group": name, "face": data["face"], "limit": limit, "face_budget": face_budget,
              "grid_deflection_m": deflection_m})
