"""The commands on the references of a craft (`hs.Craft(references=...)`): `hs references` and
`hs distance`, on a craft file or a project folder (`hydrosandbox.cli.target`).

With `--kept FOLDER` the triangles of each reference and the distance of each part are kept in
the store of that folder: a second run reads them and does not read the file again. With no
`--kept` they are kept in the default folder (`hydrosandbox.cli.kept`); with `--no-kept` they
are kept in the memory of the command only. No command writes into the tree.
"""

from __future__ import annotations

import argparse
import dataclasses
import math
from pathlib import Path
from typing import Any

from hydrosandbox.cli.output import SUCCESS, emit, vec
from hydrosandbox.cli.project import store_of
from hydrosandbox.cli.target import (
    head_line,
    load_target,
    shown_solve,
    solve_document,
    solve_line,
)
from hydrosandbox.definition.reference_file import Reference
from hydrosandbox.errors import HsError, InvalidDefinition
from hydrosandbox.export.rhino import axes_text
from hydrosandbox.mesh.mesh import mesh_unchecked
from hydrosandbox.reference.distances import distances
from hydrosandbox.reference.reader import ReferenceMesh, read
from hydrosandbox.store import Store

NO_REFERENCE_NOTE = "the craft has no reference (hs.Craft(references=...) is empty)"
"""The note of `hs references` for a craft with no reference."""
NO_MEASURED_NOTE = "the craft has no reference with measure=True: nothing is measured"
"""The line of `hs distance` for a craft with no reference that has `measure=True`."""
DEFAULT_TOLERANCE_MM = 1.0
"""The default tolerance of `hs distance`, in millimetres."""
MM_PER_M = 1000.0

KEPT = ("the folder of the kept results: the triangles of each reference, the distances of the "
        "parts and the cuts of a part from a STEP file; a second run reads them")
"""The help text of `--kept` of `hs references` and `hs distance`."""

REFERENCES_HELP = (
    "Read each reference file of the craft (hs.Craft(references=...)) and print its path as "
    "the craft gives it, its unit, its axes, the deflection used, its triangle count, its box in "
    "body axes and its groups. With --kept FOLDER the triangles are kept in that folder, and a "
    "second run reads them from it; with --no-kept they are kept in memory only. With neither "
    "option the default folder is used.")
"""The description of `hs references`."""

DISTANCE_HELP = (
    "Measure each foil, strut and pod against the references with measure=True: the distance "
    "of each vertex of its loft, at zero joint angles, to the nearest triangle. The measure "
    "goes one way: a surface of the reference that no built vertex is near is not seen, so a "
    "part that is shorter than its CAD reads as right. Print one row for each part, the notes, "
    "and the tolerance of the triangles of each reference. A craft file with no solve(p) is "
    "meshed with the display solve, and a line says so. A craft that fails a gate is measured "
    "all the same and the exit code is 0: a distance is a measure, not a gate (`hs check` is "
    "the gate).")
"""The description of `hs distance`."""


def run_references(args: argparse.Namespace) -> int:
    target = load_target(args.path)
    craft = target.craft
    if not craft.references:
        if args.json:
            emit({"craft": {"name": craft.name, "id": craft.id}, "set": target.set_name,
                  "references": [], "note": NO_REFERENCE_NOTE})
        else:
            print(head_line(target))
            print(NO_REFERENCE_NOTE)
        return SUCCESS
    store = store_of(args)
    rows = [_reference_row(_read(reference, store), reference)
            for reference in craft.references]
    if args.json:
        emit({"craft": {"name": craft.name, "id": craft.id}, "set": target.set_name,
              "references": rows})
        return SUCCESS
    print(head_line(target))
    for row in rows:
        print(f"reference {row['name']}")
        print(f"  file: {row['file']}")
        print(f"  unit: {row['unit']}")
        print(f"  axes: {row['axes']}")
        print(f"  measure: {'yes' if row['measure'] else 'no'}")
        deflection = _deflection_text(Path(row["file"]), row["deflection_m"], row["groups"])
        print(f"  deflection: {deflection}")
        print(f"  triangles: {row['triangles']}")
        print(f"  box min (m): {vec(row['box_min_m'])}")
        print(f"  box max (m): {vec(row['box_max_m'])}")
        print(f"  groups: {len(row['groups'])}")
        width = max(len(group["name"]) for group in row["groups"])
        for group in row["groups"]:
            lacking = group["faces_with_no_triangles"]
            mark = (f"  ({lacking} of {group['faces']} faces gave no triangles)" if lacking
                    else "")
            print(f"    {group['name']:<{width}}  {group['count']}{mark}")
        for note in row["notes"]:
            print(f"  note: {note}")
    return SUCCESS


def run_distance(args: argparse.Namespace) -> int:
    tolerance_mm = DEFAULT_TOLERANCE_MM if args.tolerance_mm is None else args.tolerance_mm
    for option, value in (("--tolerance-mm", tolerance_mm), ("--cap-mm", args.cap_mm)):
        if value is not None and not (math.isfinite(value) and value > 0.0):
            raise InvalidDefinition(f"{option} {value:g}: give a number of millimetres > 0",
                                    data={"field": option, "value": value})
    target = load_target(args.path)
    craft = target.craft
    measured = [reference for reference in craft.references if reference.measure]
    if not measured:
        if args.json:
            emit({"craft": {"name": craft.name, "id": craft.id}, "set": target.set_name,
                  "parts": [], "note": NO_MEASURED_NOTE})
        else:
            print(head_line(target))
            print(NO_MEASURED_NOTE)
        return SUCCESS
    solve, display = shown_solve(target)
    store = store_of(args)
    # One build: `mesh_unchecked` gives the mesh of `hs.mesh`, and its report says which gate
    # fails. A craft that fails a gate is measured all the same.
    made = mesh_unchecked(craft, solve, store=store)
    kept = [(reference, _read(reference, store)) for reference in measured]
    found = distances(craft, made, tolerance_m=tolerance_mm / MM_PER_M,
                      cap_m=None if args.cap_mm is None else args.cap_mm / MM_PER_M,
                      store=store, reference_meshes={ref.name: each for ref, each in kept})
    cap_m = next((d.cap_m for d, _ in found.values()
                  if d is not None and math.isfinite(d.cap_m)), None)
    failed = [f"{result.name} on {result.part}" for result in made.report.failed()]
    rows: list[dict[str, Any]] = []
    for _, summary in found.values():
        row = dataclasses.asdict(summary)
        row["nearest"] = [{"group": group, "share": share} for group, share in summary.nearest]
        rows.append(row)
    references = [{"name": ref.name, "file": ref.path, "deflection_m": each.deflection_m}
                  for ref, each in kept]
    if args.json:
        emit({"craft": {"name": craft.name, "id": craft.id}, "set": target.set_name,
              "solve": solve_document(solve, display),
              "gates": {"passed": not failed, "failed": failed},
              "tolerance_m": tolerance_mm / MM_PER_M, "cap_m": cap_m, "parts": rows,
              "references": references})
        return SUCCESS
    print(head_line(target))
    print(f"craft {craft.name} ({craft.id})")
    if display:
        print(solve_line(target, display))
    for each in failed:
        print(f"gate failed: {each}")
    print("measured: each vertex of the loft of each part (body axes, zero joint angles) to the "
          "nearest triangle of the references with measure=True, with no sign")
    print("not seen: a surface of the reference that no built vertex is near (a part that is "
          "shorter than its CAD reads as right)")
    print(f"tolerance {tolerance_mm:g} mm ("
          + ("the default; " if args.tolerance_mm is None else "") + "--tolerance-mm)")
    if cap_m is not None:
        print(f"no counterpart (a part that match does not limit): farther than "
              f"{cap_m * MM_PER_M:.1f} mm ("
              + ("5 % of the longest side of the box of the lofts; " if args.cap_mm is None
                 else "") + "--cap-mm); not in the numbers")
    else:
        print("no cap: match names the groups of each part measured, so each point is in the "
              "numbers")
    width = max(len("part"), *(len(row["part"]) for row in rows))
    print(f"{'part':<{width}}  {'points':>6}  {'mean mm':>8}  {'95 % mm':>8}  {'max mm':>8}  "
          f"{'within %':>8}  {'no counterpart':>14}  against")
    for row in rows:
        if not row["measured"]:
            print(f"{row['part']:<{width}}  not measured: {'; '.join(row['notes'])}")
            continue
        numbers = [_fixed_mm(row[key]) for key in ("mean_m", "p95_m", "max_m")]
        within = "-" if row["within"] is None else f"{row['within'] * 100.0:.1f}"
        print(f"{row['part']:<{width}}  {row['points']:>6}  {numbers[0]:>8}  {numbers[1]:>8}  "
              f"{numbers[2]:>8}  {within:>8}  {row['no_counterpart']:>14}  "
              f"{'; '.join(row['against'])}")
    notes = [f"  {row['part']}: {note}" for row in rows if row["measured"]
             for note in row["notes"]]
    if notes:
        print("notes:")
        print("\n".join(notes))
    print("references (a difference under this value can come from the triangles):")
    for ref, each in kept:
        print(f"  {ref.name}: {_triangle_tolerance(Path(ref.path), each)}")
    return SUCCESS


def _read(reference: Reference, store: Store | None) -> ReferenceMesh:
    """The triangles of `reference` (`hs.reference.read`). An error of the reader names the
    reference: an error of a file format names only the file."""
    try:
        return read(reference, store=store)
    except HsError as error:
        if error.message.startswith("reference "):
            raise
        raise type(error)(f"reference {reference.name!r}: {error.message}",
                          data={**error.data, "reference": reference.name}) from error


def _fixed_mm(value_m: float | None) -> str:
    return "-" if value_m is None else f"{value_m * MM_PER_M:.3f}"


def _triangle_tolerance(file: Path, made: ReferenceMesh) -> str:
    """The tolerance of the triangles of a reference, as `hs distance` prints it."""
    deflection_m = made.deflection_m
    stored = "the meshes that the file stored: their distance to the surface is not known"
    if file.suffix.lower() == ".3dm" and deflection_m is not None:
        evaluated = sum(group.faces_evaluated for group in made.groups)
        return (f"{evaluated} faces within {deflection_m * MM_PER_M:.4g} mm of the CAD surface "
                f"(deflection); for the other faces {stored}")
    if deflection_m is not None:
        return (f"triangles within {deflection_m * MM_PER_M:.4g} mm of the CAD surface "
                "(deflection)")
    if file.suffix.lower() == ".stl":
        return "a mesh file (STL): its triangles are the surface"
    return stored


def _deflection_text(file: Path, deflection_m: float | None,
                     groups: list[dict[str, Any]]) -> str:
    """The deflection line of `hs references`. For a Rhino file: the faces made from their
    exact surface at the deflection, and the faces and mesh objects that use the meshes that
    Rhino stored."""
    if file.suffix.lower() != ".3dm":
        return "none (a mesh file)" if deflection_m is None else (
            f"{deflection_m * MM_PER_M:.4g} mm")
    evaluated = sum(group["faces_evaluated"] for group in groups)
    stored = sum(group["faces"] - group["faces_evaluated"] - group["faces_with_no_triangles"]
                 for group in groups)
    meshes = sum(1 for group in groups if group["faces"] == 0 and group["count"])
    kept = f"the meshes stored in the file for {stored} faces and {meshes} mesh objects"
    if deflection_m is None:
        return f"none: {kept}"
    return (f"{deflection_m * MM_PER_M:.4g} mm for {evaluated} faces made from their exact "
            f"surface; {kept}")


def _reference_row(made: ReferenceMesh, reference: Reference) -> dict[str, Any]:
    """One reference as plain data: the path as the craft gives it (no path of this machine
    for a relative path), the unit and the axes of its placement (against the body axes), and
    the triangles that the reader made."""
    low, high = made.points.min(axis=0), made.points.max(axis=0)
    return {
        "name": made.name, "file": reference.path, "unit": reference.unit,
        "axes": axes_text(reference.placement), "measure": reference.measure,
        "deflection_m": made.deflection_m, "triangles": len(made.triangles),
        "points": len(made.points),
        "box_min_m": [float(v) for v in low], "box_max_m": [float(v) for v in high],
        "groups": [{"name": g.name, "first": g.first, "count": g.count, "faces": g.faces,
                    "faces_with_no_triangles": g.faces_with_no_triangles,
                    "faces_evaluated": g.faces_evaluated}
                   for g in made.groups],
        "notes": list(made.notes),
    }
