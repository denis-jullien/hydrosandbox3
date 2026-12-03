"""Description of a craft, of the mesh settings of its solve and of its import report, as a
document and as text. No mesh is made.

`describe(craft, solve)` reads the craft, and with a solve it makes the vortex lattice of each
lifting part to count the spanwise rings. It makes no loft and runs no gate. The step ratio is
the value of the `step_ratio` gate: `U dt / mean trailing ring chord`, with the functions of
`hydrosandbox.mesh.gates`. With an import report, it shows the report: its kind, its source
files, its notes, one row per part that it names (the two largest distances in millimetres,
the limit of the `source_position` gate and the uncovered distance) and the lifting parts that
it does not name. It runs no gate: a stale report is not marked.

The document holds plain JSON values only. The text is made from the document.
"""

from __future__ import annotations

import copy
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

import numpy as np
from numpy.typing import NDArray

from hydrosandbox.definition.craft import Craft, command_map_of
from hydrosandbox.definition.parts import Foil, Joint, Mount, Part, Strut
from hydrosandbox.mesh.gates import local_step_ratios, mean_trailing_ring_chord_m, step_ratios
from hydrosandbox.mesh.import_report import ImportReport
from hydrosandbox.mesh.mesh import lattices, sampled_shapes
from hydrosandbox.mesh.position import position_limit_m
from hydrosandbox.mesh.solve import Solve


@dataclass(frozen=True)
class Description:
    """The description of a craft and, if given, of the mesh settings of its solve.

    `document()` gives a copy of the document. Its keys: `craft` (`name`, `id`,
    `declared_at`, `body`: the mass, the centre of gravity and the inertia of the body),
    `parts` (each with the name of its joint or mount `on`, or None, and its `ends_on` by the
    names of the other parts, or None), `frames` (the body, then
    each joint and mount in the order of the frames, with its place and axis in the axes of the
    craft), `controls` (each command of the command map: its unit, its limits, the things that
    it drives, their travels, its actuator and time constant), `signals`, `part_mesh` (the mesh
    row of each lifting part, or None), `solve` (the mesh settings of the solve and its
    `mesh_id`, or None) and `import_report` (`kind`, `sources`, `notes`, `parts` and
    `not_named`, or None).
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
            *_report_text(doc["import_report"]),
        ]
        return "\n".join(lines)


def describe(
    craft: Craft, solve: Solve | None = None, import_report: ImportReport | None = None
) -> Description:
    """The description of `craft` and, if given, of `solve` and of `import_report`.

    With a solve, each lifting part gets a row: `part`, `chordwise`, `spanwise`, `upper` (the
    body axis nearest to the mean normal of the lattice, the upper side: `-z` is up, so a foil
    listed from starboard to port shows `+z`), `mean_chord_m`,
    `mean_trailing_ring_chord_m`, `step_ratio` (the ratio at the low and the high end of
    `speed_range_ms`) and `step_ratio_local` (the smallest and the largest local value: each
    strip with its own trailing ring chord, at the two ends of the speed range). The lattice of
    each row is the lattice of the mesh (`hydrosandbox.mesh.mesh.lattices`, with the junction
    places on the part), made from the shapes that the mesh reads (`Shape.sampled`); `mean_chord_m`
    is of that shape. A part whose lattice cannot be made raises the error of the lattice.

    With an import report, each part that it names gets a row: `part`, `on_surface_max_mm`,
    `coverage_max_mm`, `limit_mm` (the limit of the `source_position` gate; None for a name
    that is not a lifting part of the craft) and `uncovered_max_mm` (the distance of the source
    points outside the end section planes; no gate judges it). `not_named` lists the lifting
    parts of the craft that the report does not name: the gate does not see them.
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
        "parts": [
            {
                "name": part.name,
                "type": type(part).__name__,
                "on": None if part.on is None else part.on.name,
                "ends_on": _ends_on(part),
                "declared_at": part.declared_at,
            }
            for part in craft.parts
        ],
        "frames": frames,
        "controls": controls,
        "signals": [{"name": str(s), "unit": s.unit} for s in craft.signals()],
        "part_mesh": None if solve is None else _part_mesh_rows(craft, solve),
        "solve": None if solve is None else _solve_settings(solve),
        "import_report": None if import_report is None else _report(craft, import_report),
    }
    return Description(content)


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


def _part_mesh_rows(craft: Craft, solve: Solve) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    # The shapes that the mesh reads (`Shape.sampled`, one time for each part), and the lattices
    # of the mesh made from them, with their junction places.
    shapes = sampled_shapes(craft.lifting_parts(), solve)
    made = lattices(craft, solve, shapes=shapes)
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
    return rows


def _report(craft: Craft, report: ImportReport) -> dict[str, Any]:
    lifting = {part.name: part for part in craft.lifting_parts()}
    rows: list[dict[str, Any]] = []
    for deviation in report.deviations:
        part = lifting.get(deviation.part)
        rows.append(
            {
                "part": deviation.part,
                "on_surface_max_mm": deviation.on_surface_max_m * 1e3,
                "coverage_max_mm": deviation.coverage_max_m * 1e3,
                "limit_mm": None if part is None else position_limit_m(part) * 1e3,
                "uncovered_max_mm": deviation.uncovered_max_m * 1e3,
            }
        )
    named = {deviation.part for deviation in report.deviations}
    return {
        "kind": report.kind,
        "sources": [{"path": s.path, "sha256": s.sha256} for s in report.sources],
        "notes": list(report.notes),
        "parts": rows,
        "not_named": [name for name in lifting if name not in named],
    }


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
    return [head + ":", *table]


def _report_text(report: dict[str, Any] | None) -> list[str]:
    """The report section, after a blank line; nothing when there is no report."""
    if report is None:
        return []
    return [
        "",
        f"import report: {report['kind']}",
        f"sources ({len(report['sources'])}):",
        *_table(("path", "sha256"), [(s["path"], s["sha256"]) for s in report["sources"]]),
        f"notes ({len(report['notes'])}):",
        *(f"  {note}" for note in report["notes"]),
        "distance to the source (uncovered: source points outside the end sections, not judged):",
        *_table(
            ("part", "on_surface_mm", "coverage_mm", "limit_mm", "uncovered_mm"),
            [
                (
                    r["part"],
                    f"{r['on_surface_max_mm']:.3g}",
                    f"{r['coverage_max_mm']:.3g}",
                    "-" if r["limit_mm"] is None else f"{r['limit_mm']:.3g}",
                    f"{r['uncovered_max_mm']:.3g}",
                )
                for r in report["parts"]
            ],
        ),
        "lifting parts that the report does not name (no source_position gate): "
        + (", ".join(report["not_named"]) or "none"),
    ]
