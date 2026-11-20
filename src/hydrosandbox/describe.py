"""Description of a vessel and of its mesh plan, as a document and as text. No mesh is made.

`describe(vessel, plan)` reads the vessel, and with a plan it makes the vortex lattice of each
lifting part to count the spanwise rings. It makes no loft and runs no gate. The step ratio is
the value of the `step_ratio` gate: `U dt / mean trailing ring chord`, with the functions of
`hydrosandbox.mesh.gates`.

The document holds plain JSON values only. The text is made from the document.
"""

from __future__ import annotations

import copy
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

import numpy as np
from numpy.typing import NDArray

from hydrosandbox.definition.parts import Servo, Shaft
from hydrosandbox.definition.vessel import Vessel
from hydrosandbox.mesh.gates import local_step_ratios, mean_trailing_ring_chord_m, step_ratios
from hydrosandbox.mesh.lattice import lattice
from hydrosandbox.mesh.plan import MeshPlan, mean_chord_m


@dataclass(frozen=True)
class Description:
    """The description of a vessel and, if given, of its mesh plan.

    `document()` gives a copy of the document. Its keys: `vessel` (`name`, `id`,
    `declared_at`), `parts`, `frames`, `controls`, `signals`, `plan` (one row per lifting part,
    or None) and `mesh_plan` (the plan settings, or None).
    """

    content: dict[str, Any]

    def document(self) -> dict[str, Any]:
        """A copy of the document: plain JSON values only."""
        return copy.deepcopy(self.content)

    def text(self) -> str:
        """The document as text for a person: tables, the frame tree and the plan table."""
        doc = self.content
        vessel = doc["vessel"]
        lines = [
            f"vessel: {vessel['name']}",
            f"id: {vessel['id']}",
            f"declared at: {vessel['declared_at']}",
            "",
            f"parts ({len(doc['parts'])}):",
            *_table(
                ("part", "type", "frame", "declared at"),
                [
                    (p["name"], p["type"], p["frame"] or "-", p["declared_at"])
                    for p in doc["parts"]
                ],
            ),
            "",
            "frames:",
            *_tree(doc["frames"]),
            "",
            f"controls ({len(doc['controls'])}):",
            *_table(
                ("control", "unit", "limits", "part"),
                [
                    (c["name"], c["unit"], f"{c['limits'][0]:g} to {c['limits'][1]:g}", c["part"])
                    for c in doc["controls"]
                ],
            ),
            "",
            f"signals ({len(doc['signals'])}):",
            *_table(("signal", "unit"), [(s["name"], s["unit"]) for s in doc["signals"]]),
            "",
            *_plan_text(doc["mesh_plan"], doc["plan"]),
        ]
        return "\n".join(lines)


def describe(vessel: Vessel[Any], plan: MeshPlan | None = None) -> Description:
    """The description of `vessel` and, if given, of `plan`.

    With a plan, each lifting part gets a row: `part`, `chordwise`, `spanwise`, `upper` (the
    body axis nearest to the mean normal of the lattice, the upper side: `-z` is up, so a foil
    listed from starboard to port shows `+z`), `mean_chord_m`,
    `mean_trailing_ring_chord_m`, `step_ratio` (the ratio at the low and the high end of
    `speed_range_ms`) and `step_ratio_local` (the smallest and the largest local value: each
    strip with its own trailing ring chord, at the two ends of the speed range). A part whose
    lattice cannot be made raises the error of the lattice.
    """
    tree = vessel.frames
    frames: list[dict[str, Any]] = []
    for frame in tree.frames():
        joint = tree.joint(frame)
        if joint is None:
            frames.append({"frame": str(frame), "parent": None, "kind": "root", "text": str(frame)})
            continue
        frames.append(
            {
                "frame": str(frame),
                "parent": str(joint.parent),
                "kind": joint.kind,
                "at_m": list(joint.at_m),
                "rotation": [list(row) for row in joint.rotation],
                "axis": None if joint.axis is None else list(joint.axis),
                "angle": None if joint.angle is None else str(joint.angle),
                "declared_at": joint.declared_at,
                "text": joint.text(),
            }
        )
    controls: list[dict[str, Any]] = []
    for part in vessel.parts:
        if isinstance(part, Servo):
            limits = part.limits_rad
        elif isinstance(part, Shaft):
            limits = part.limits_revps
        else:
            continue
        control = part.command
        controls.append(
            {"name": str(control), "unit": control.unit, "limits": list(limits), "part": part.name}
        )
    content: dict[str, Any] = {
        "vessel": {"name": vessel.name, "id": vessel.id, "declared_at": vessel.declared_at},
        "parts": [
            {
                "name": part.name,
                "field": field,
                "type": type(part).__name__,
                "frame": _frame_of(part),
                "declared_at": part.declared_at,
            }
            for field, part in zip(vessel.fields(), vessel.parts, strict=True)
        ],
        "frames": frames,
        "controls": controls,
        "signals": [{"name": str(s), "unit": s.unit} for s in vessel.signals()],
        "plan": None if plan is None else _plan_rows(vessel, plan),
        "mesh_plan": None if plan is None else _plan_settings(plan),
    }
    return Description(content)


def _frame_of(part: object) -> str | None:
    frame = getattr(part, "frame", None)
    return None if frame is None else str(frame)


def _plan_rows(vessel: Vessel[Any], plan: MeshPlan) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for part in vessel.lifting_parts():
        lat = lattice(part, plan.of(part))
        rows.append(
            {
                "part": part.name,
                "chordwise": int(lat.x_over_c.size - 1),
                "spanwise": int(lat.eta.size - 1),
                "upper": _axis_text(lat.normals.reshape(-1, 3).mean(axis=0)),
                "mean_chord_m": mean_chord_m(part),
                "mean_trailing_ring_chord_m": mean_trailing_ring_chord_m(lat),
                "step_ratio": list(step_ratios(lat, plan)),
                "step_ratio_local": list(local_step_ratios(lat, plan)),
            }
        )
    return rows


def _axis_text(vector: NDArray[np.float64]) -> str:
    """The body axis nearest to `vector`, with its sign: `+x`, `-z`."""
    k = int(np.argmax(np.abs(vector)))
    return f"{'+' if vector[k] >= 0.0 else '-'}{'xyz'[k]}"


def _plan_settings(plan: MeshPlan) -> dict[str, Any]:
    return {
        "id": plan.id,
        "dt_s": plan.dt_s,
        "reference_speed_ms": plan.reference_speed_ms,
        "speed_range_ms": list(plan.speed_range_ms),
        "step_ratio_limits": list(plan.step_ratio_limits),
    }


# Text


def _table(head: Sequence[str], rows: Sequence[Sequence[str]]) -> list[str]:
    """Rows of text, in columns, left-aligned, with two spaces between columns."""
    every = [tuple(head), *(tuple(row) for row in rows)]
    widths = [max(len(row[k]) for row in every) for k in range(len(head))]
    return ["  " + "  ".join(v.ljust(w) for v, w in zip(row, widths)).rstrip() for row in every]


def _tree(frames: list[dict[str, Any]]) -> list[str]:
    """The frame tree as `str(FrameTree)` gives it, two spaces deeper: each frame below its
    parent, two spaces deeper than the parent."""
    lines: list[str] = []

    def children(parent: str | None, depth: int) -> None:
        for frame in frames:
            if frame["parent"] == parent:
                lines.append("  " * depth + frame["text"])
                children(frame["frame"], depth + 1)

    children(None, 1)
    return lines


def _plan_text(settings: dict[str, Any] | None, rows: list[dict[str, Any]] | None) -> list[str]:
    if settings is None or rows is None:
        return ["mesh plan: none"]
    low, high = settings["speed_range_ms"]
    head = (
        f"mesh plan {settings['id']}: dt_s {settings['dt_s']:g}, reference speed "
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
