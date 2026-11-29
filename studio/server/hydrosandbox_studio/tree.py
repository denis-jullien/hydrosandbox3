"""The tree of the `craft` message: the seven steps of the work, with their states."""

from __future__ import annotations

import copy
from collections.abc import Iterable, Mapping
from typing import Any

import hydrosandbox as hs
from hydrosandbox_studio.craft import Names, checks, entries, names_of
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
"""The note of the step Mesh for a craft with no `mesh` key: the page must say that the mesh
is not the one of the file."""
PLAN_NOTE = "the plan of the `mesh` key"
NO_CRAFT_NOTE = "the craft does not build"
NEEDS_NOTE = "the craft waits for the cut of its STEP solids"


def tree(text: hs.craft.Text, craft: hs.craft.Craft | None, report: hs.GateReport | None,
         failure: hs.HsError | None = None, names: Names | None = None,
         needs: hs.NeedsKept | None = None) -> list[dict[str, Any]]:
    """The seven steps of the tree (`STEPS`). A step with an error has the state `error`.
    `names` (None: those of `craft`) give the parts and the frames; a node has the same id and
    the same form of note with a craft and without one (the page keeps its open nodes).
    `needs`: the craft (None) waits for a kept cut; Checks waits for its job."""
    names = names_of(craft) if names is None else names
    nodes = [_sources(text), _references(text, craft, names), _values(text),
             _parts(text, names), _frames(craft, names), _mesh(craft, failure, needs),
             _checks(craft, report, needs)]
    marked = _error_steps(text, craft, failure)
    for each in nodes:
        if each["label"] in marked:
            each["state"] = "error"
    return nodes


def with_references(nodes: list[dict[str, Any]],
                    read: Mapping[str, tuple[str, int | None]]) -> list[dict[str, Any]]:
    """A copy of the tree `nodes` in which each reference of `read` (by name: its state and its
    count of groups) has that state and count. References is `error` when a reference has an
    error, else `waiting` when one waits, else `missing` when one is missing, else `good`."""
    out = copy.deepcopy(nodes)
    references = next(each for each in out if each["label"] == "References")
    for child in references["children"]:
        if child["label"] in read:
            child["state"], child["count"] = read[child["label"]]
    states = {child["state"] for child in references["children"]}
    if states and references["state"] != "missing":
        references["state"] = next((state for state in ("error", "waiting", "missing")
                                    if state in states), "good")
    return out


def node(id: str, label: str, state: str = "good", count: int | None = None,
         note: str | None = None, thing: str | None = None,
         children: Iterable[dict[str, Any]] = ()) -> dict[str, Any]:
    """A node of the tree."""
    return {"id": id, "label": label, "state": state, "count": count, "note": note,
            "thing": thing, "children": list(children)}


def error_steps(text: hs.craft.Text, craft: hs.craft.Craft | None,
                failure: hs.HsError | None) -> list[str | None]:
    """The step (a label of `STEPS`) of each error of `craft.entries`, in its order: by the
    first key of its path (`STEP_OF`); a table or the geometry is Parts; when the craft builds
    and its mesh fails, Mesh. None for an error of no one step (a fault of a whole file): it
    is in each step of `TEXT_STEPS`. The `step` of each error of the `craft` message."""
    found: list[str | None] = []
    for entry in entries(text, failure):
        path = entry.get("path") or []
        step = STEP_OF.get(str(path[0])) if path else None
        if not text.errors and failure is not None and craft is not None:
            step = "Mesh"  # the craft builds and its mesh fails
        elif step is None and (str(entry.get("file") or "").lower().endswith(".csv")
                               or failure is not None):
            step = "Parts"  # a table, or the geometry
        found.append(step)
    return found


def _error_steps(text: hs.craft.Text, craft: hs.craft.Craft | None,
                 failure: hs.HsError | None) -> set[str]:
    found: set[str] = set()
    for step in error_steps(text, craft, failure):
        found.update(TEXT_STEPS if step is None else (step,))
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


def _references(text: hs.craft.Text, craft: hs.craft.Craft | None,
                names: Names | None) -> dict[str, Any]:
    """A reference waits for its job; with no craft it cannot be read (`missing`)."""
    state = "waiting" if craft is not None else "missing"
    children = [node(f"references/{name}", name, state,
                     note=_file_of(text, text.description, "references", name),
                     thing=None if names is None else f"references.{name}")
                for name in named(text.description.data, "references")]
    return node("references", "References", state if children else "good", len(children),
                children=children)


def _values(text: hs.craft.Text) -> dict[str, Any]:
    values = named(text.description.data, "values")
    children = [node(f"values/{name}", name, note=written(value))
                for name, value in values.items()]
    return node("values", "Values", count=len(children), children=children)


def _parts(text: hs.craft.Text, names: Names | None) -> dict[str, Any]:
    children: list[dict[str, Any]] = []
    groups: dict[str, dict[str, Any]] = {}
    count = 0
    for name, made in ({} if names is None else names.vessel).items():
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


def _frames(craft: hs.craft.Craft | None, names: Names | None) -> dict[str, Any]:
    """The frame tree of the vessel. With no craft the parents are not known: the frames of
    the text pass are a flat list under `body`, with the same ids."""
    if craft is None:
        if names is None:
            return node("frames", "Frames", count=0)
        flat = [node(f"frames/{name}", name, thing=f"frames.{name}") for name in names.frames]
        return node("frames", "Frames", count=len(flat) + 1,
                    children=[node(f"frames/{hs.BODY.name}", hs.BODY.name, children=flat)])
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


def _mesh(craft: hs.craft.Craft | None, failure: hs.HsError | None,
          needs: hs.NeedsKept | None) -> dict[str, Any]:
    if craft is None:
        return node("mesh", "Mesh", "missing", note=NO_CRAFT_NOTE if needs is None
                    else NEEDS_NOTE)
    if failure is not None:
        return node("mesh", "Mesh", "error", note=failure.message)
    return node("mesh", "Mesh", note=DISPLAY_NOTE if craft.plan is None else PLAN_NOTE)


def _checks(craft: hs.craft.Craft | None, report: hs.GateReport | None,
            needs: hs.NeedsKept | None) -> dict[str, Any]:
    """`missing` when the mesh did not run, also when measures wait; `waiting` when the craft
    waits for a kept cut (`needs`)."""
    rows = checks(craft, report, needs)
    if needs is None and report is None:
        return node("checks", "Checks", "missing", note="no mesh: the gates did not run")
    return checks_node(rows)


def checks_node(rows: list[dict[str, Any]]) -> dict[str, Any]:
    """The node Checks of the rows of `checks`: `error` when a row failed, else `waiting` when
    one waits, else `missing` when one is missing, else `good`. A child for each row, the rows
    that are not good first (each group in the order of the rows): its label is the name of
    the gate and its thing, its note the value and the limit (`check_note`)."""
    states = [row["state"] for row in rows]
    good, failed, waiting, missing = (states.count(each)
                                      for each in ("good", "error", "waiting", "missing"))
    state = ("error" if failed else "waiting" if waiting else "missing" if missing
             else "good")
    note = f"{good} good, {failed} failed, {waiting} waiting" + (
        f", {missing} missing" if missing else "")
    order = sorted(range(len(rows)), key=lambda k: rows[k]["state"] == "good")
    children = [node(f"checks/{k}", rows[k]["name"] if rows[k]["thing"] is None
                     else f"{rows[k]['name']} on {rows[k]['thing']}", rows[k]["state"],
                     note=check_note(rows[k]), thing=rows[k]["thing"])
                for k in order]
    return node("checks", "Checks", state, len(rows), note, children=children)


def check_note(row: dict[str, Any]) -> str | None:
    """The note of the node of a row of `checks`: `value <v>, limit <l>: <message>`. The value
    is the number of the core in its shortest exact text (`repr`: no rounding), the limit and
    the message are the texts of the core. A row with no value (one that waits): its message."""
    if row["value"] is None:
        return row["message"]
    return f"value {row['value']!r}, limit {row['limit']}: {row['message']}"


def waits(craft: dict[str, Any]) -> bool:
    """True when a `craft` message has a reference or a check that waits for a job."""
    references = next(each for each in craft["tree"] if each["label"] == "References")
    return (any(child["state"] == "waiting" for child in references["children"])
            or any(row["state"] == "waiting" for row in craft["checks"]))
