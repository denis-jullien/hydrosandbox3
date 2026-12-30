"""Description of a craft and of the mesh settings of its solve, as a document and as text. No
mesh is made.

`describe(craft, solve)` reads the craft, and with a solve it makes the vortex lattice of each
lifting part to count the spanwise rings. It makes no loft and runs no gate. The step ratio is
the value of the `step_ratio` gate: `U dt / mean trailing ring chord`, with the functions of
`hydrosandbox.mesh.gates`. (The import report and its section went in stage 3, Task 9.)

The document holds plain JSON values only. The text is made from the document.

`outside_files(craft)` lists the files outside the craft file that the craft holds: the source
file of each lifting part and the file of each reference. It reads no file.
"""

from __future__ import annotations

import copy
import math
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal, cast

import numpy as np
from numpy.typing import NDArray

from hydrosandbox._site import absolute_path
from hydrosandbox.definition.craft import Craft, command_map_of
from hydrosandbox.definition.parts import (
    END_NAMES,
    Foil,
    Joint,
    Mount,
    Part,
    Propeller,
    Strut,
    panel_range,
)
from hydrosandbox.mesh.gates import local_step_ratios, mean_trailing_ring_chord_m, step_ratios
from hydrosandbox.mesh.mesh import sampled_shapes, snapped_lattices
from hydrosandbox.mesh.solve import Solve
from hydrosandbox.store import Store


@dataclass(frozen=True)
class Description:
    """The description of a craft and, if given, of the mesh settings of its solve.

    `document()` gives a copy of the document. Its keys: `craft` (`name`, `id`,
    `declared_at`, `body`: the mass, the centre of gravity and the inertia of the body),
    `parts` (each with the name of its joint or mount `on`, or None, and its `ends_on` by the
    names of the other parts, or None; a foil with moving panels also has `panels`: the name,
    the pivot, the sections and the travel of each), `frames` (the body, then
    each joint and mount in the order of the frames, with its place and axis in the axes of the
    craft), `controls` (each command of the command map: its unit, its limits, the things that
    it drives, their travels, its actuator and time constant), `signals`, `part_mesh` (the mesh
    row of each lifting part, or None) and `solve` (the mesh settings of the solve and its
    `mesh_id`, or None).
    """

    content: dict[str, Any]

    def document(self) -> dict[str, Any]:
        """A copy of the document: plain JSON values only."""
        return copy.deepcopy(self.content)

    def text(self) -> str:
        """The document as text for a person: tables, the frame tree and the mesh rows."""
        doc = self.content
        craft = doc["craft"]
        lines = [
            f"craft: {craft['name']}",
            f"id: {craft['id']}",
            f"declared at: {craft['declared_at']}",
            _body_text(craft["body"]),
            "",
            f"parts ({len(doc['parts'])}):",
            *_table(
                ("part", "type", "on", "declared at"),
                [
                    (p["name"], p["type"], p["on"] or "-", p["declared_at"])
                    for p in doc["parts"]
                ],
            ),
            *_faired_text(doc["parts"]),
            *_panels_text(doc["parts"]),
            "",
            "frames:",
            *_tree(doc["frames"]),
            "",
            f"controls ({len(doc['controls'])}):",
            *_table(
                ("control", "unit", "limits", "drives", "actuator"),
                [
                    (c["name"], c["unit"], f"{c['limits'][0]:g} to {c['limits'][1]:g}",
                     ", ".join(c["drives"]), c["actuator"] or "- (at once)")
                    for c in doc["controls"]
                ],
            ),
            "",
            f"signals ({len(doc['signals'])}):",
            *_table(("signal", "unit"), [(s["name"], s["unit"]) for s in doc["signals"]]),
            "",
            *_solve_text(doc["solve"], doc["part_mesh"]),
        ]
        return "\n".join(lines)


@dataclass(frozen=True)
class OutsideFile:
    """A file outside the craft file that a craft holds (`outside_files`).

    - `path`: the absolute path of the file: where the bytes were read (`located`), else the
      path as the craft file wrote it, from the current folder.
    - `sha256`: the SHA-256 of the bytes that the craft holds (64 hex digits). The file is not
      read again: a file that changed after the load has another digest on the disk.
    - `kind`: the kind of the shape source (`"foil_file"`, `"solid_file"`) when a lifting part
      is made from the file, else `"reference"` for a reference, else `"hull"`.
    - `parts`: the lifting parts made from the file, in the order of the parts.
    - `references`: the names of the references of the file, in the order of the craft.
    - `hulls`: the names of the hulls (`hs.Hull`) of the file, in the order of the craft.
    """

    path: Path
    sha256: str
    kind: Literal["foil_file", "solid_file", "reference", "hull"]
    parts: tuple[str, ...]
    references: tuple[str, ...]
    hulls: tuple[str, ...] = ()


def outside_files(craft: Craft) -> tuple[OutsideFile, ...]:
    """The files outside the craft file that `craft` holds, one entry for each absolute path
    (`OutsideFile`): first the source file of each lifting part with a shape source, in the
    order of the parts, then the file of each reference (`craft.references`) and of each hull
    (`craft.hulls`), in their order. A
    path that is a source and a reference has the kind of the source and the name of the
    reference. A typed part has no file. A file that the craft file reads by another call (an
    open-water curve, an airfoil file, a section table) is not in the list."""
    found: dict[Path, tuple[str, str, list[str], list[str], list[str]]] = {}
    for part in craft.lifting_parts():
        source = part.source
        if source is None:
            continue
        path = Path(getattr(source, "located", "") or absolute_path(source.path, None))
        found.setdefault(path, (source.sha256, source.kind, [], [], []))[2].append(part.name)
    for reference in craft.references:
        path = Path(reference.located or absolute_path(reference.path, None))
        found.setdefault(path, (reference.sha256, "reference", [], [], []))[3].append(
            reference.name)
    for hull in craft.hulls:
        path = Path(hull.located or absolute_path(hull.path, None))
        found.setdefault(path, (hull.sha256, "hull", [], [], []))[4].append(hull.name)
    return tuple(
        OutsideFile(path, sha256, cast(Literal["foil_file", "solid_file", "reference", "hull"],
                                        kind),
                    tuple(parts), tuple(references), tuple(hulls))
        for path, (sha256, kind, parts, references, hulls) in found.items()
    )


def describe(craft: Craft, solve: Solve | None = None, *, store: Store | None = None
             ) -> Description:
    """The description of `craft` and, if given, of `solve`. `store`: the store of the kept
    results (`hs.store.Store(folder)`), or None, as for `hs.mesh`: with a solve, a solid part
    cuts its file for the rows (`hydrosandbox.cad.solid_file`).

    With a solve, each lifting part gets a row: `part`, `chordwise`, `spanwise`, `upper` (the
    body axis nearest to the mean normal of the lattice, the upper side: `-z` is up, so a foil
    listed from starboard to port shows `+z`), `mean_chord_m`,
    `mean_trailing_ring_chord_m`, `step_ratio` (the ratio at the low and the high end of
    `speed_range_ms`) and `step_ratio_local` (the smallest and the largest local value: each
    strip with its own trailing ring chord, at the two ends of the speed range). The lattice of
    each row is the lattice of the mesh (`hydrosandbox.mesh.mesh.lattices`, with the junction
    places on the part), made from the shapes that the mesh reads (`Shape.sampled`); `mean_chord_m`
    is of that shape. A part whose lattice cannot be made raises the error of the lattice. A row
    whose shape has build notes (`Shape.build_notes`, for example a joint inside a declared
    tolerance of a `.foil` part) also has `build_notes`, and the text has a line for each; a row
    with none has no such key, so the description of such a craft does not change. With no
    solve no shape is read, so no note is told. A row of a part with a stated length at an end
    (`end_gap_m`, rule 3 of the POC craft design, 6.3) also has `continued`: for each junction
    record of such an end (`Mesh.junctions`), the end name, the other part, the stated length
    and `moved_m` (the continuation of the end); the text has a line for each. A row of a part
    with no stated length has no such key.
    """
    frames: list[dict[str, Any]] = [
        {"frame": "body", "parent": None, "kind": "root", "text": "body"}
    ]
    for item in craft.mechanism:
        frames.append(_frame_row(item))
    laws = {actuator.command: actuator for actuator in craft.actuators}
    controls: list[dict[str, Any]] = []
    for entry in command_map_of(craft):
        actuator = laws.get(entry.command)
        limits = (
            actuator.limits if actuator is not None and actuator.limits is not None
            else (max(low for low, _ in entry.travels), min(high for _, high in entry.travels))
        )
        controls.append(
            {
                "name": str(entry.command),
                "unit": entry.unit,
                "limits": list(limits),
                "drives": [thing.name for thing in entry.things],
                "travels": [list(travel) for travel in entry.travels],
                "actuator": None if actuator is None else actuator.name,
                "time_constant_s": None if actuator is None else actuator.time_constant_s,
                **({} if actuator is None or actuator.rate_limit is None
                   else {"rate_limit": actuator.rate_limit}),
            }
        )
    body = craft.body
    content: dict[str, Any] = {
        "craft": {
            "name": craft.name,
            "id": craft.id,
            "declared_at": craft.declared_at,
            "body": {
                "mass_kg": body.mass_kg,
                "cg_m": list(body.cg_m),
                "inertia_cg_kgm2": [list(row) for row in body.inertia_cg_kgm2],
                "declared_at": body.declared_at,
            },
        },
        "parts": [_part_row(part) for part in craft.parts],
        "frames": frames,
        "controls": controls,
        "signals": [{"name": str(s), "unit": s.unit} for s in craft.signals()],
        "part_mesh": None if solve is None else _part_mesh_rows(craft, solve, store),
        "solve": None if solve is None else _solve_settings(solve),
    }
    return Description(content)


def _part_row(part: Part) -> dict[str, Any]:
    """The row of a part. A foil with moving panels has `panels`, a strut with a fairing has
    `faired_ends` and a propeller with a motor limit has `power_limit_w`, `torque_limit_nm` or
    `torque_curve` (the speeds and the torques of its points); another part has no such key, so the
    row of a craft with none does not change."""
    row: dict[str, Any] = {
        "name": part.name,
        "type": type(part).__name__,
        "on": None if part.on is None else part.on.name,
        "ends_on": _ends_on(part),
        "declared_at": part.declared_at,
    }
    if isinstance(part, Foil) and part.panels:
        row["panels"] = [
            {"name": panel.name, "pivot_x_over_c": panel.pivot_x_over_c,
             "sections": list(panel_range(panel)), "limits_rad": list(panel.limits_rad)}
            for panel in part.panels
        ]
    if isinstance(part, Strut) and part.faired_ends:
        row["faired_ends"] = list(part.faired_ends)
    if isinstance(part, Propeller) and part.power_limit_w is not None:
        row["power_limit_w"] = part.power_limit_w
    if isinstance(part, Propeller) and part.torque_limit_nm is not None:
        row["torque_limit_nm"] = part.torque_limit_nm
    if isinstance(part, Propeller) and part.torque_curve is not None:
        row["torque_curve"] = {"speed_revps": list(part.torque_curve.speed_revps),
                               "torque_nm": list(part.torque_curve.torque_nm)}
    return row


def _faired_text(parts: list[dict[str, Any]]) -> list[str]:
    """The line of the struts with a faired end; no line for a craft with none."""
    ends = [f"{part['name']} {end}" for part in parts for end in part.get("faired_ends", ())]
    return [f"faired ends: {', '.join(ends)}"] if ends else []


def _panels_text(parts: list[dict[str, Any]]) -> list[str]:
    """The table of the moving panels, with a blank line before it; no line for a craft with no
    panel. The travel is in degrees."""
    rows = [
        (panel["name"], part["name"], f"{panel['pivot_x_over_c']:g}",
         f"{panel['sections'][0]} to {panel['sections'][1]}",
         f"{math.degrees(panel['limits_rad'][0]):g} to {math.degrees(panel['limits_rad'][1]):g}")
        for part in parts for panel in part.get("panels", ())
    ]
    if not rows:
        return []
    return ["", f"panels ({len(rows)}):",
            *_table(("panel", "foil", "pivot x/c", "sections", "travel deg"), rows)]


def _ends_on(part: Part) -> dict[str, str] | None:
    """The `ends_on` of a foil or a strut, by the names of the other parts; None for a part with
    none or of another kind."""
    if not isinstance(part, Foil | Strut) or part.ends_on is None:
        return None
    return {end: other.name for end, other in part.ends_on.items()}


def _show(vector: Sequence[float]) -> str:
    return "(" + ", ".join(f"{value:g}" for value in vector) + ")"


def _frame_row(item: Joint | Mount) -> dict[str, Any]:
    """The row of a joint or a mount: its place (and axis) in the axes of the craft at zero
    joint angles, as the definition gives them."""
    parent = "body" if item.parent is None else item.parent.name
    at = _show(item.at_m)
    if isinstance(item, Joint):
        low, high = item.limits_rad
        return {
            "frame": item.name, "parent": parent, "kind": "joint", "at_m": list(item.at_m),
            "rotation": None, "axis": list(item.axis), "limits_rad": [low, high],
            "angle": str(item.angle), "declared_at": item.declared_at,
            "text": f"{item.name}: joint at {at} m, axis {_show(item.axis)}, travel "
                    f"{low:g} to {high:g} rad",
        }
    rotation = None if item.rotation is None else [list(row) for row in item.rotation]
    turn = "" if item.rotation is None else (
        ", rotation (" + ", ".join(_show(row) for row in item.rotation) + ")"
    )
    return {
        "frame": item.name, "parent": parent, "kind": "mount", "at_m": list(item.at_m),
        "rotation": rotation, "axis": None, "limits_rad": None, "angle": None,
        "declared_at": item.declared_at, "text": f"{item.name}: mount at {at} m{turn}",
    }


def _part_mesh_rows(craft: Craft, solve: Solve, store: Store | None) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    # The shapes that the mesh reads (`Shape.sampled`, one time for each part), and the lattices
    # of the mesh made from them, with their junction places.
    shapes = sampled_shapes(craft.lifting_parts(), solve, store=store)
    made, records = snapped_lattices(craft, solve, shapes=shapes)
    for part in craft.lifting_parts():
        lat = made[part.name]
        rows.append(
            {
                "part": part.name,
                "chordwise": int(lat.x_over_c.size - 1),
                "spanwise": int(lat.eta.size - 1),
                "upper": _axis_text(lat.normals.reshape(-1, 3).mean(axis=0)),
                "mean_chord_m": shapes[part.name].mean_chord_m,
                "mean_trailing_ring_chord_m": mean_trailing_ring_chord_m(lat),
                "step_ratio": list(step_ratios(lat, solve)),
                "step_ratio_local": list(local_step_ratios(lat, solve)),
            }
        )
        notes = shapes[part.name].build_notes
        if notes:
            rows[-1]["build_notes"] = list(notes)
        if part.end_gap_m is not None:
            gaps = dict(part.end_gap_m)
            continued = [
                {"end": END_NAMES[r.end], "other": r.other, "end_gap_m": gaps[END_NAMES[r.end]],
                 "moved_m": r.moved_m}
                for r in records if r.part == part.name and END_NAMES[r.end] in gaps
            ]
            if continued:
                rows[-1]["continued"] = continued
    return rows


def _axis_text(vector: NDArray[np.float64]) -> str:
    """The body axis nearest to `vector`, with its sign: `+x`, `-z`."""
    k = int(np.argmax(np.abs(vector)))
    return f"{'+' if vector[k] >= 0.0 else '-'}{'xyz'[k]}"


def _solve_settings(solve: Solve) -> dict[str, Any]:
    return {
        "mesh_id": solve.mesh_id,
        "dt_s": solve.dt_s,
        "reference_speed_ms": solve.reference_speed_ms,
        "speed_range_ms": list(solve.speed_range_ms),
        "step_ratio_limits": list(solve.step_ratio_limits),
    }


# Text


def _body_text(body: dict[str, Any]) -> str:
    """The line of the body: its mass and its centre of gravity."""
    return f"body: mass {body['mass_kg']:g} kg, centre of gravity {_vector(body['cg_m'])} m"


def _vector(values: Sequence[float]) -> str:
    """A vector as text: `(x, y, z)`, each with `:g`."""
    return "(" + ", ".join(f"{value:g}" for value in values) + ")"


def _table(head: Sequence[str], rows: Sequence[Sequence[str]]) -> list[str]:
    """Rows of text, in columns, left-aligned, with two spaces between columns."""
    every = [tuple(head), *(tuple(row) for row in rows)]
    widths = [max(len(row[k]) for row in every) for k in range(len(head))]
    return ["  " + "  ".join(v.ljust(w) for v, w in zip(row, widths)).rstrip() for row in every]


def _tree(frames: list[dict[str, Any]]) -> list[str]:
    """The frames as a tree: each frame below its parent, two spaces deeper than the
    parent."""
    lines: list[str] = []

    def children(parent: str | None, depth: int) -> None:
        for frame in frames:
            if frame["parent"] == parent:
                lines.append("  " * depth + frame["text"])
                children(frame["frame"], depth + 1)

    children(None, 1)
    return lines


def _solve_text(settings: dict[str, Any] | None, rows: list[dict[str, Any]] | None) -> list[str]:
    if settings is None or rows is None:
        return ["solve: none"]
    low, high = settings["speed_range_ms"]
    head = (
        f"solve, mesh id {settings['mesh_id']}: dt_s {settings['dt_s']:g}, reference speed "
        f"{settings['reference_speed_ms']:g} m/s, speed range {low:g} to {high:g} m/s, "
        f"step ratio limits {settings['step_ratio_limits'][0]:g} to "
        f"{settings['step_ratio_limits'][1]:g}"
    )
    table = _table(
        (
            "part",
            "chordwise",
            "spanwise",
            "upper",
            "mean_chord_m",
            "trailing_ring_chord_m",
            f"step_ratio at {low:g} and {high:g} m/s",
            "local step_ratio",
        ),
        [
            (
                r["part"],
                str(r["chordwise"]),
                str(r["spanwise"]),
                r["upper"],
                f"{r['mean_chord_m']:.4g}",
                f"{r['mean_trailing_ring_chord_m']:.4g}",
                f"{r['step_ratio'][0]:.4g} and {r['step_ratio'][1]:.4g}",
                f"{r['step_ratio_local'][0]:.4g} to {r['step_ratio_local'][1]:.4g}",
            )
            for r in rows
        ],
    )
    notes = [f"build note: {r['part']}: {note}" for r in rows for note in r.get("build_notes", ())]
    continued = [
        f"continued: {r['part']} {item['end']} end on {item['other']}, moved "
        f"{item['moved_m']:.4g} m (end_gap_m {item['end_gap_m']:g} m)"
        for r in rows for item in r.get("continued", ())
    ]
    return [head + ":", *table, *notes, *continued]
