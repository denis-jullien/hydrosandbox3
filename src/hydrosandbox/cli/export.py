"""`hs export rhino`: write the built craft as a Rhino file."""

from __future__ import annotations

import argparse
from collections.abc import Iterator
from pathlib import Path
from typing import Any

from hydrosandbox.cad.session import AxesMap
from hydrosandbox.cli.motion import DISPLAY_PLAN_NOTE
from hydrosandbox.cli.output import SUCCESS, emit
from hydrosandbox.cli.project import is_top
from hydrosandbox.cli.reference import ignored_build_folder
from hydrosandbox.craft.build import Craft, load
from hydrosandbox.craft.build import points as craft_points
from hydrosandbox.craft.output import build_folder
from hydrosandbox.errors import InvalidDefinition, UnknownKeys, nearest
from hydrosandbox.export import rhino as rhino_export
from hydrosandbox.export.scene import display_plan
from hydrosandbox.mesh.mesh import mesh_unchecked
from hydrosandbox.rhino import open_file

EXPORT_RHINO_SITE = "hs export rhino"
"""The declaration site of the axes map and the file read of `hs export rhino`."""


def run_export_rhino(args: argparse.Namespace) -> int:
    if not is_top(args.top):
        raise InvalidDefinition(f"{args.top}: hs export rhino takes a top file (a .yaml file)",
                                data={"file": str(args.top)})
    if args.out is not None and args.out.suffix.lower() != rhino_export.SUFFIX:
        raise InvalidDefinition(f"--out {args.out}: a Rhino file ends with {rhino_export.SUFFIX}; "
                                f"give a file that ends with {rhino_export.SUFFIX}",
                                data={"field": "--out", "file": str(args.out)})
    craft = load(args.top)
    file = build_folder(args.top) / f"{args.top.stem}.3dm" if args.out is None else args.out
    read = _key_that_reads(craft, file.resolve())
    if read is not None:
        key, place = read
        raise InvalidDefinition(f"--out {file}: the craft reads this file ({key}{place}); give "
                                "another file", data={"field": "--out", "file": str(file),
                                                      "key": key})
    axes, unit, axes_from, unit_from = _export_axes(craft, args)
    vessel = craft.vessel
    display = craft.plan is None
    plan = display_plan(vessel) if display else craft.plan
    assert plan is not None
    # The mesh of `hs.mesh`; its report says which gate fails. The file is written all the same.
    made = mesh_unchecked(vessel, plan, import_report=craft.import_report)
    if args.out is None:
        ignored_build_folder(args.top).mkdir(exist_ok=True)
    else:
        file.parent.mkdir(parents=True, exist_ok=True)
    rhino_export.write(vessel, made, file, axes=axes, unit=unit, points=craft_points(craft),
                       text={"top_file": args.top.name})
    opened = open_file(file, EXPORT_RHINO_SITE)
    layers, objects = len(opened.layers), sum(1 for _ in opened.objects())
    failed = [f"{result.name} on {result.part}" for result in made.report.failed()]
    words = rhino_export.axes_text(axes, unit)
    if args.json:
        emit({"vessel": {"name": vessel.name, "id": vessel.id},
               "plan": {"display": display, "dt_s": plan.dt_s,
                        "reference_speed_ms": plan.reference_speed_ms,
                        "speed_range_ms": list(plan.speed_range_ms)},
               "gates": {"passed": not failed, "failed": failed},
               "file": str(file), "axes": words, "unit": unit, "layers": layers,
               "objects": objects})
        return SUCCESS
    print(f"vessel {vessel.name} ({vessel.id})")
    if display:
        print(f"plan: {DISPLAY_PLAN_NOTE}")
    for each in failed:
        print(f"gate failed: {each}")
    print(f"file {file}")
    print(f"axes: {words} ({axes_from})")
    print(f"unit: {unit} ({unit_from})")
    if args.axes is None and not craft.references:
        print("note: to lay the file on a CAD model, " + (
            "add a references entry to the top file, or give --axes with one of its axes maps: "
            + ", ".join(craft.axes) if craft.axes else
            "add an axes map and a references entry to the top file"))
    print(f"layers {layers}, objects {objects}")
    return SUCCESS


def _key_that_reads(craft: Craft, file: Path) -> tuple[str, str] | None:
    """The key of the craft text that reads `file` (resolved) and its place (`", cat.yaml line
    12"`), or None when the craft does not read the file. A text value of a key is a path from
    the folder of its file: a reference, a source, a table or a piece. The top file gives `the
    top file`, an include `header.includes`, each with no place."""
    text = craft.text
    for description in (text.description, *text.pieces.values()):
        for path, value in _texts(description.data, ()):
            if path in description.origins and (
                    description.folder_of(path) / value).resolve() == file:
                where = description.origin(path)
                return ".".join(map(str, path)), f", {Path(where.file).name} line {where.line}"
    if file == text.top:
        return "the top file", ""
    return ("header.includes", "") if file in text.files else None


def _texts(data: Any, path: tuple[str | int, ...]) -> Iterator[tuple[tuple[str | int, ...], str]]:
    """Each text value of `data` (maps and lists in it) with its key path."""
    if isinstance(data, str):
        yield path, data
    elif isinstance(data, dict):
        for key, value in data.items():
            yield from _texts(value, (*path, key))
    elif isinstance(data, list):
        for index, value in enumerate(data):
            yield from _texts(value, (*path, index))


def _export_axes(craft: Craft, args: argparse.Namespace) -> tuple[AxesMap | None, str, str, str]:
    """The axes map and the unit of `hs export rhino`, and where each comes from, in words.

    `--unit` wins. With `--axes NAME` the unit is that of the first reference whose axes map is
    NAME, else metres; with no `--axes`, the axes and the unit of the first reference; with no
    reference, body axes and metres. The origin of the map is in the unit."""
    if args.axes is not None and args.axes != "body" and args.axes not in craft.axes:
        known = ["body", *craft.axes]
        near = nearest(args.axes, known)
        hint = f"; did you mean {near}?" if near is not None else ""
        raise UnknownKeys(
            f"--axes {args.axes}: the axes key of {args.top} has no axes map {args.axes} "
            f"(give one of {', '.join(known)}){hint}",
            data={"field": "--axes", "file": str(args.top), "unknown": [args.axes],
                  "nearest": near, "known": known})
    listed = craft.description.get("references") or {}
    if args.axes is not None:
        users = [spec for spec in craft.references
                 if listed.get(spec.name, {}).get("axes") == args.axes]
        source = users[0] if users else None
        unit = args.unit or (source.unit if source is not None else "m")
        unit_from = ("--unit" if args.unit else f"reference {source.name}, which uses the axes "
                     f"map {args.axes}" if source is not None else
                     f"no reference uses the axes map {args.axes}")
        axes = None if args.axes == "body" else craft.axes[args.axes].in_unit("m", unit)
        return axes, unit, f"--axes {args.axes}", unit_from
    if craft.references:
        first = craft.references[0]
        unit = args.unit or first.unit
        axes = first.axes if unit == first.unit else first.axes.in_unit(first.unit, unit)
        return (axes, unit, f"reference {first.name}",
                "--unit" if args.unit else f"reference {first.name}")
    return (None, args.unit or "m", "the craft has no reference",
            "--unit" if args.unit else "the craft has no reference")

