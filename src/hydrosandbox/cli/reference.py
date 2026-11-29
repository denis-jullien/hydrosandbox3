"""The commands on the references of a craft: `hs references` and `hs distance`, and the folder
where they keep the triangles."""

from __future__ import annotations

import argparse
import dataclasses
import math
from pathlib import Path
from typing import Any

from hydrosandbox.cli.output import SUCCESS, emit, vec
from hydrosandbox.cli.project import is_top
from hydrosandbox.craft.build import load
from hydrosandbox.craft.output import IGNORE_FILE, IGNORE_TEXT, build_folder
from hydrosandbox.craft.references import distances, reference
from hydrosandbox.errors import InvalidDefinition
from hydrosandbox.export.scene import display_plan
from hydrosandbox.mesh.mesh import mesh_unchecked
from hydrosandbox.reference import Reference
from hydrosandbox.store import Store

NO_REFERENCE_NOTE = "the craft has no reference (no references key in the top file)"
"""The note of `hs references` for a craft with no reference."""
NO_MEASURED_NOTE = "the craft has no reference with measure: true: nothing is measured"
"""The line of `hs distance` for a craft with no reference that has `measure: true`."""
DEFAULT_TOLERANCE_MM = 1.0
"""The default tolerance of `hs distance`, in millimetres."""
MM_PER_M = 1000.0
KEPT_FOLDER = "kept"
"""The folder in `build/<stem>/` where `hs references` keeps the triangles of the references."""


def run_references(args: argparse.Namespace) -> int:
    if not is_top(args.top):
        raise InvalidDefinition(f"{args.top}: hs references takes a top file (a .yaml file)",
                                data={"file": str(args.top)})
    craft = load(args.top)
    if not craft.references:
        if args.json:
            emit({"references": [], "note": NO_REFERENCE_NOTE})
        else:
            print(NO_REFERENCE_NOTE)
        return SUCCESS
    store = Store(kept_folder(craft.top))
    rows = [_reference_row(reference(craft, spec.name, store=store), str(spec.file), spec.unit)
            for spec in craft.references]
    if args.json:
        emit({"references": rows})
        return SUCCESS
    for row in rows:
        deflection = row["deflection_m"]
        print(f"reference {row['name']}")
        print(f"  file: {row['file']}")
        print(f"  unit: {row['unit']}")
        print(f"  deflection: {_deflection_text(Path(row['file']), deflection, row['groups'])}")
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
    if not is_top(args.top):
        raise InvalidDefinition(f"{args.top}: hs distance takes a top file (a .yaml file)",
                                data={"file": str(args.top)})
    tolerance_mm = DEFAULT_TOLERANCE_MM if args.tolerance_mm is None else args.tolerance_mm
    for option, value in (("--tolerance-mm", tolerance_mm), ("--cap-mm", args.cap_mm)):
        if value is not None and not (math.isfinite(value) and value > 0.0):
            raise InvalidDefinition(f"{option} {value:g}: give a number of millimetres > 0",
                                    data={"field": option, "value": value})
    craft = load(args.top)
    specs = [spec for spec in craft.references if spec.measure]
    if not specs:
        if args.json:
            emit({"parts": [], "note": NO_MEASURED_NOTE})
        else:
            print(NO_MEASURED_NOTE)
        return SUCCESS
    vessel = craft.vessel
    plan = display_plan(vessel) if craft.plan is None else craft.plan
    # One build: `mesh_unchecked` gives the mesh of `hs.mesh`, and its report says which gate
    # fails. A craft that fails a gate is measured all the same.
    made = mesh_unchecked(vessel, plan, import_report=craft.import_report)
    store = Store(kept_folder(craft.top))
    kept = [(spec, reference(craft, spec.name, store=store)) for spec in specs]
    found = distances(craft, made, tolerance_m=tolerance_mm / MM_PER_M,
                      cap_m=None if args.cap_mm is None else args.cap_mm / MM_PER_M,
                      store=store, references={spec.name: each for spec, each in kept})
    cap_m = next((d.cap_m for d, _ in found.values()
                  if d is not None and math.isfinite(d.cap_m)), None)
    failed = [f"{result.name} on {result.part}" for result in made.report.failed()]
    rows: list[dict[str, Any]] = []
    for _, summary in found.values():
        row = dataclasses.asdict(summary)
        row["nearest"] = [{"group": group, "share": share} for group, share in summary.nearest]
        rows.append(row)
    references = [{"name": spec.name, "file": str(spec.file),
                   "deflection_m": each.deflection_m} for spec, each in kept]
    if args.json:
        emit({"vessel": {"name": vessel.name, "id": vessel.id},
               "gates": {"passed": not failed, "failed": failed},
               "tolerance_m": tolerance_mm / MM_PER_M, "cap_m": cap_m, "parts": rows,
               "references": references})
        return SUCCESS
    print(f"vessel {vessel.name} ({vessel.id})")
    for each in failed:
        print(f"gate failed: {each}")
    print("measured: each vertex of the loft of each part (body axes, zero joint angles) to the "
          "nearest triangle of the references with measure: true, with no sign")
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
    for spec, each in kept:
        print(f"  {spec.name}: {_triangle_tolerance(spec.file, each)}")
    return SUCCESS


def _fixed_mm(value_m: float | None) -> str:
    return "-" if value_m is None else f"{value_m * MM_PER_M:.3f}"


def _triangle_tolerance(file: Path, made: Reference) -> str:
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


def kept_folder(top: Path) -> Path:
    """`build/<stem>/kept/` of a top file. It writes `build/.gitignore` (as `hs build`), so that
    git does not see the kept files; the store makes the folder when it keeps a result."""
    return ignored_build_folder(top, KEPT_FOLDER) / KEPT_FOLDER


def ignored_build_folder(top: Path, *inside: str) -> Path:
    """`build/<stem>/` of a top file. It makes `build/` and writes `build/.gitignore` (as `hs
    build`), so that git does not see the files. A file in the place of the folder or of a
    folder of `inside` is an error."""
    folder = build_folder(top)
    for each in (folder.parent, folder, *(folder / name for name in inside)):
        if each.exists() and not each.is_dir():
            raise InvalidDefinition(f"{each} is not a folder: delete the file, then run the "
                                    "command again", data={"folder": str(each)})
    folder.parent.mkdir(parents=True, exist_ok=True)
    (folder.parent / IGNORE_FILE).write_text(IGNORE_TEXT)
    return folder


def _reference_row(made: Reference, file: str, unit: str) -> dict[str, Any]:
    low, high = made.points.min(axis=0), made.points.max(axis=0)
    return {
        "name": made.name, "file": file, "unit": unit,
        "deflection_m": made.deflection_m, "triangles": len(made.triangles),
        "points": len(made.points),
        "box_min_m": [float(v) for v in low], "box_max_m": [float(v) for v in high],
        "groups": [{"name": g.name, "first": g.first, "count": g.count, "faces": g.faces,
                    "faces_with_no_triangles": g.faces_with_no_triangles,
                    "faces_evaluated": g.faces_evaluated}
                   for g in made.groups],
        "notes": list(made.notes),
    }

