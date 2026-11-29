"""The tree of the `craft` message: the seven steps of the work, with their states."""

from __future__ import annotations

from collections.abc import Iterable
from typing import Any

import hydrosandbox as hs
from hydrosandbox_studio.craft import checks, entries
from hydrosandbox_studio.values import descriptions, named, relative, written

STEPS = ("Sources", "References", "Values", "Parts", "Frames", "Mesh", "Checks")
"""The steps of the tree, in the order of the work."""
TEXT_STEPS = STEPS[:5]
"""The steps that the text pass gives. A fault of a whole file (a YAML syntax error) is in all
of them: no thing of that file is known."""
STEP_OF = {"sources": "Sources", "axes": "Sources", "references": "References",
           "values": "Values", "parts": "Parts", "use": "Parts", "body": "Parts",
           "servos": "Parts", "shafts": "Parts", "name": "Parts", "frames": "Frames",
           "mesh": "Mesh"}
"""The step of an error, by the first key of its path."""
DISPLAY_NOTE = "display plan: the file has no `mesh` key"
"""The note of the step Mesh for a craft with no `mesh` key (Review Focus 5)."""
PLAN_NOTE = "the plan of the `mesh` key"
NO_CRAFT_NOTE = "the craft does not build"


def tree(text: hs.craft.Text, craft: hs.craft.Craft | None, report: hs.GateReport | None,
         failure: hs.HsError | None = None) -> list[dict[str, Any]]:
    """The seven steps of the tree (`STEPS`). A step with an error has the state `error`."""
    nodes = [_sources(text), _references(text, craft), _values(text), _parts(text, craft),
             _frames(text, craft), _mesh(craft, failure), _checks(craft, report)]
    marked = _error_steps(text, craft, failure)
    for each in nodes:
        if each["label"] in marked:
            each["state"] = "error"
    return nodes


def node(id: str, label: str, state: str = "good", count: int | None = None,
         note: str | None = None, thing: str | None = None,
         children: Iterable[dict[str, Any]] = ()) -> dict[str, Any]:
    """A node of the tree."""
    return {"id": id, "label": label, "state": state, "count": count, "note": note,
            "thing": thing, "children": list(children)}


def _error_steps(text: hs.craft.Text, craft: hs.craft.Craft | None,
                 failure: hs.HsError | None) -> set[str]:
    found: set[str] = set()
    if not text.errors and failure is not None and craft is not None:
        return {"Mesh"}  # the craft builds and its mesh fails
    for entry in entries(text, failure):
        path = entry.get("path") or []
        step = STEP_OF.get(str(path[0])) if path else None
        if step is not None:
            found.add(step)
        elif str(entry.get("file") or "").lower().endswith(".csv") or failure is not None:
            found.add("Parts")  # a table, or the geometry
        else:
            found.update(TEXT_STEPS)
    return found




def _file_of(text: hs.craft.Text, description: Any, plural: str, name: str) -> str | None:
    """The file of a source or of a reference as written, from the folder of the top file."""
    file = named(description.data, plural).get(name)
    file = file.get("file") if isinstance(file, dict) else None
    if not isinstance(file, str) or (plural, name) not in description.origins:
        return None
    return relative(description.folder_of((plural, name)) / file, text.top.parent)


def _sources(text: hs.craft.Text) -> dict[str, Any]:
    children = [node(f"sources/{piece or ''}/{name}",
                     name if piece is None else f"{name} (piece {piece})",
                     note=_file_of(text, description, "sources", name))
                for piece, description in descriptions(text)
                for name in named(description.data, "sources")]
    return node("sources", "Sources", count=len(children), children=children)


def _references(text: hs.craft.Text, craft: hs.craft.Craft | None) -> dict[str, Any]:
    """A reference waits for its job; with no craft it cannot be read (`missing`)."""
    state = "waiting" if craft is not None else "missing"
    children = [node(f"references/{name}", name, state,
                     note=_file_of(text, text.description, "references", name),
                     thing=None if craft is None else f"references.{name}")
                for name in named(text.description.data, "references")]
    return node("references", "References", state if children else "good", len(children),
                children=children)


def _values(text: hs.craft.Text) -> dict[str, Any]:
    values = named(text.description.data, "values")
    children = [node(f"values/{name}", name, note=written(value))
                for name, value in values.items()]
    return node("values", "Values", count=len(children), children=children)


def _parts(text: hs.craft.Text, craft: hs.craft.Craft | None) -> dict[str, Any]:
    children: list[dict[str, Any]] = []
    groups: dict[str, dict[str, Any]] = {}
    if craft is None:  # the names as written: no final name is known
        children = [node(f"parts/{name}", name) for name in named(text.description.data, "parts")]
        for piece, description in text.pieces.items():
            names = named(description.data, "parts")
            children.append(node(f"parts/{piece}", piece, count=len(names), note="piece",
                                 children=(node(f"parts/{piece}/{n}", n) for n in names)))
        count = sum(1 if c["count"] is None else c["count"] for c in children)
        return node("parts", "Parts", count=count, children=children)
    count = 0
    for name, made in craft.names.items():
        if made.kind != "part":
            continue
        count += 1
        if made.piece is None:
            children.append(node(f"parts/{name}", name, thing=name))
            continue
        if made.piece not in groups:
            file = relative(text.pieces[made.piece].top, text.top.parent)
            groups[made.piece] = node(f"parts/{made.piece}", made.piece, count=0,
                                      note=f"piece {file}")
            children.append(groups[made.piece])
        group = groups[made.piece]
        group["children"].append(node(f"parts/{made.piece}/{name}", name, thing=name))
        group["count"] += 1
    return node("parts", "Parts", count=count, children=children)


def _frames(text: hs.craft.Text, craft: hs.craft.Craft | None) -> dict[str, Any]:
    if craft is None:
        children = [node(f"frames/{piece or ''}/{name}", name)
                    for piece, description in descriptions(text)
                    for name in named(description.data, "frames")]
        return node("frames", "Frames", count=len(children), children=children)
    frames = craft.vessel.frames
    carried: dict[str, list[str]] = {}
    for part in craft.vessel.parts:
        made = craft.names.get(part.name)
        frame = getattr(part, "frame", None)
        if made is not None and made.kind == "part" and frame is not None:
            carried.setdefault(str(frame), []).append(part.name)
    under: dict[str, list[str]] = {}
    for frame in frames.frames():
        parent = frames.parent(frame)
        if parent is not None:
            under.setdefault(parent.name, []).append(frame.name)

    def frame_node(name: str) -> dict[str, Any]:
        joint = frames.joint(hs.Frame(name))
        thing = f"frames.{name}" if name in craft.frame_names else None
        return node(f"frames/{name}", name, note=None if joint is None else joint.kind,
                    thing=thing, children=[*(frame_node(child) for child in under.get(name, [])),
                                           *(node(f"frames/{name}/{part}", part, thing=part)
                                             for part in carried.get(name, []))])

    return node("frames", "Frames", count=len(frames.frames()), children=[frame_node(hs.BODY.name)])


def _mesh(craft: hs.craft.Craft | None, failure: hs.HsError | None) -> dict[str, Any]:
    if craft is None:
        return node("mesh", "Mesh", "missing", note=NO_CRAFT_NOTE)
    if failure is not None:
        return node("mesh", "Mesh", "error", note=failure.message)
    return node("mesh", "Mesh", note=DISPLAY_NOTE if craft.plan is None else PLAN_NOTE)


def _checks(craft: hs.craft.Craft | None, report: hs.GateReport | None) -> dict[str, Any]:
    rows = checks(craft, report)
    if report is None and not rows:
        return node("checks", "Checks", "missing", note="no mesh: the gates did not run")
    states = [row["state"] for row in rows]
    good, failed, waiting = (states.count(each) for each in ("good", "error", "waiting"))
    state = "error" if failed else "waiting" if waiting else "good"
    children = [node(f"checks/{k}", f"{row['name']} on {row['thing']}", row["state"],
                     note=row["message"], thing=row["thing"])
                for k, row in enumerate(rows) if row["state"] != "good"]
    return node("checks", "Checks", state, len(rows),
                f"{good} good, {failed} failed, {waiting} waiting", children=children)
