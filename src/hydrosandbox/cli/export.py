"""`hs export rhino <path> --out FILE.3dm [--reference NAME | --body] [--unit mm|m|inch]`: write
the built craft as a Rhino file (`hs.export.rhino.write`).

The axes and the unit of the file come from a placement (`hs.Placement`):

- `--reference NAME`: the placement of that reference of the craft (`hs.Craft(references=...)`);
- `--body`: the body axes, at the body origin;
- neither: the placement of the first reference; with no reference, the body axes (and a note
  says how to lay the file on a CAD model).

`--unit` wins over the unit of the placement; the body axes have the unit `m`. `--out` is
required (no command writes into the tree by default) and must end with `.3dm`. A file that the
craft reads (a reference, the source of a part) is not replaced.
"""

from __future__ import annotations

import argparse
import dataclasses
from pathlib import Path

from hydrosandbox.axes import marked
from hydrosandbox.cli.output import SUCCESS, emit
from hydrosandbox.cli.project import store_of
from hydrosandbox.cli.target import (
    Target,
    head_line,
    load_target,
    shown_solve,
    solve_document,
    solve_line,
)
from hydrosandbox.definition.craft import Craft
from hydrosandbox.errors import InvalidDefinition, UnknownKeys, nearest
from hydrosandbox.export import rhino as rhino_export
from hydrosandbox.export.points import points as craft_points
from hydrosandbox.mesh.mesh import mesh_unchecked
from hydrosandbox.placement import Placement
from hydrosandbox.rhino import open_file

EXPORT_RHINO_SITE = "hs export rhino"
"""The declaration site of the placement of the body axes and of the file read of
`hs export rhino`."""

EXPORT_RHINO_HELP = (
    "Write the built craft at zero joint angles as a Rhino file (.3dm) in the axes and the unit "
    "of a CAD model, so that it lies on that model in Rhino: a layer for each part (the loft, "
    "the station outlines, the named points, the flap hinges), for each propeller, and for the "
    "frames. The default axes and unit are those of the placement of the first reference of "
    "the craft; with no reference, body axes and metres. The file is an output: nothing reads "
    "it back. A craft file with no solve(p) is meshed with the display solve, and a line says "
    "so. A craft that fails a gate is written all the same and the exit code is 0.")
"""The description of `hs export rhino`."""

NO_REFERENCE_NOTE = ("note: to lay the file on a CAD model, give the craft a reference with its "
                     "placement (hs.Craft(references=[hs.Reference(path, hs.Placement(...))])), "
                     "then the file takes its axes and its unit")
"""The note of `hs export rhino` for a craft with no reference."""


def run_export_rhino(args: argparse.Namespace) -> int:
    out: Path = args.out
    if out.suffix.lower() != rhino_export.SUFFIX:
        raise InvalidDefinition(f"--out {out}: a Rhino file ends with {rhino_export.SUFFIX}; "
                                f"give a file that ends with {rhino_export.SUFFIX}",
                                data={"field": "--out", "file": str(out)})
    target = load_target(args.path)
    craft = target.craft
    reads = _what_reads(target, out.resolve())
    if reads is not None:
        raise InvalidDefinition(f"--out {out}: the craft reads this file ({reads}); give "
                                "another file", data={"field": "--out", "file": str(out),
                                                      "read_by": reads})
    placement, axes_from, unit_from = _placement(craft, args)
    solve, display = shown_solve(target)
    # The mesh of `hs.mesh`; its report says which gate fails. The file is written all the same.
    made = mesh_unchecked(craft, solve, store=store_of(args))
    out.parent.mkdir(parents=True, exist_ok=True)
    text = {"craft_file" if target.kind == "craft file" else "project": target.path.name}
    rhino_export.write(craft, made, out, placement=placement, points=craft_points(craft),
                       text=text)
    opened = open_file(out, EXPORT_RHINO_SITE)
    layers, objects = len(opened.layers), sum(1 for _ in opened.objects())
    failed = [f"{result.name} on {result.part}" for result in made.report.failed()]
    unit = "m" if placement is None else placement.unit
    words = rhino_export.axes_text(placement)  # the words of the text `axes` of the file
    if args.json:
        emit({"craft": {"name": craft.name, "id": craft.id}, "set": target.set_name,
              "solve": solve_document(solve, display),
              "gates": {"passed": not failed, "failed": failed},
              "file": str(out), "axes": words, "unit": unit, "layers": layers,
              "objects": objects})
        return SUCCESS
    print(head_line(target))
    print(f"craft {craft.name} ({craft.id})")
    if display:
        print(solve_line(target, display))
    for each in failed:
        print(f"gate failed: {each}")
    print(f"file {out}")
    print(f"axes: {words} ({axes_from})")
    print(f"unit: {unit} ({unit_from})")
    if not args.body and not craft.references:
        print(NO_REFERENCE_NOTE)
    print(f"layers {layers}, objects {objects}")
    return SUCCESS


def _what_reads(target: Target, file: Path) -> str | None:
    """What of the craft reads `file` (resolved): a reference or the source of a part (`"reference
    'model'"`, `"the source of the part 'wing'"`); None when the craft does not read it. The
    craft file and its params file, and the files of a project folder, do not end with `.3dm`."""
    craft = target.craft
    for reference in craft.references:
        if reference.file.expanduser().resolve() == file:
            return f"reference {reference.name!r}"
    for part in craft.parts:
        source = getattr(part, "source", None)
        located = getattr(source, "located", "") or getattr(source, "path", "")
        if isinstance(located, str) and located and Path(located).expanduser().resolve() == file:
            return f"the source of the part {part.name!r}"
    return None


def _placement(craft: Craft, args: argparse.Namespace) -> tuple[Placement | None, str, str]:
    """The placement of the file (None: body axes, metres) and where its axes and its unit come
    from, in words (module docstring). The placement of a reference of the craft is against the
    body axes already (the craft turned it); the placement of the body axes has the mark of the
    turn, so that `write` does not turn it by the axes of the craft file."""
    names = [reference.name for reference in craft.references]
    if args.reference is not None and args.reference not in names:
        near = nearest(args.reference, names)
        hint = f"; did you mean {near}?" if near is not None else ""
        listed = ", ".join(names) if names else "none"
        raise UnknownKeys(
            f"--reference {args.reference}: the craft {craft.name!r} has no reference "
            f"{args.reference} (its references: {listed}){hint}",
            data={"field": "--reference", "unknown": [args.reference], "nearest": near,
                  "known": names})
    if args.body or not craft.references:
        axes_from = "--body" if args.body else "the craft has no reference"
        if args.unit is None or args.unit == "m":
            unit_from = "--unit" if args.unit else axes_from
            return None, axes_from, unit_from
        body = Placement(unit=args.unit, declared_at=marked(EXPORT_RHINO_SITE))
        return body, axes_from, "--unit"
    chosen = (craft.references[0] if args.reference is None
              else craft.references[names.index(args.reference)])
    axes_from = (f"--reference {chosen.name}" if args.reference is not None
                 else f"reference {chosen.name}")
    placement = chosen.placement
    if args.unit is None:
        return placement, axes_from, axes_from
    return dataclasses.replace(placement, unit=args.unit), axes_from, "--unit"
