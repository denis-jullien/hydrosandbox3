"""The tree of the `craft` message: two sections (SOURCES and CRAFT) and their groups, in the
order of the work (design 7 of the studio page redesign).

Each node has `id`, `label`, `state`, `count`, `note`, `thing` and `children`, and the fields
of the page: `icon` (`section`, `group`, or the kind of the row), `mark` (`checked`, `fault`,
`busy`, `unchecked`, or None), and the key that the selection can hold: `thing`, `inside` (a
key path inside the thing or the group), `group` and `gate`. The page makes no key and has no
copy of these tables.

A group with no row is not in the tree, unless an error has that group. An error of no one
group (a fault of a whole file) is in each group but Mesh, as step 1 put it in each text step.
`Mesh` is always in the tree. The first row of `Mass` is the rigid body (the thing
`top.body`), so `Mass` is in each tree of a craft whose text gives its names. The marks are
made again from the rows of `checks` (`with_checks`) and from the states of the references
(`with_references`), so that the jobs can change them.
"""

from __future__ import annotations

import copy
from collections.abc import Iterable, Mapping, Sequence
from pathlib import Path
from typing import Any

import hydrosandbox as hs
from hydrosandbox_studio.craft import (
    MARK_OF_STATE,
    WAITING_GATE,
    Names,
    checks,
    entries,
    errors,
    keys_of,
    names_of,
    top_keys,
)
from hydrosandbox_studio.values import descriptions, named, relative, value_at, written

GROUPS: tuple[tuple[str, str], ...] = (
    ("references", "References"), ("sources", "Source files"), ("values", "Values"),
    ("parts", "Parts"), ("joints", "Joints"), ("servos", "Servos"),
    ("propulsion", "Propulsion"), ("mass", "Mass"), ("sensors", "Sensors"), ("mesh", "Mesh"))
"""The groups of the tree (id, label), in the order of the work."""
SECTIONS: tuple[tuple[str, str, tuple[str, ...]], ...] = (
    ("sources", "SOURCES", ("references", "sources")),
    ("craft", "CRAFT", ("values", "parts", "joints", "servos", "propulsion", "mass", "sensors",
                        "mesh")))
"""The sections of the tree (id, label, the ids of their groups). The id of a section node
is `s/<id>`."""
GROUP_OF_KEY = {"sources": "sources", "axes": "sources", "references": "references",
                "values": "values", "parts": "parts", "use": "parts", "name": "parts",
                "body": "mass", "servos": "servos", "shafts": "propulsion",
                "frames": "joints", "mesh": "mesh"}
"""The group of an error, by the first key of its path (an error under `parts.<name>` goes to
the group of the kind of that part: `GROUP_OF_KIND`)."""
GROUP_OF_KIND = {"foil": "parts", "strut": "parts", "pod": "parts", "propeller": "propulsion",
                 "shaft": "propulsion", "point_mass": "mass", "body": "mass", "radar": "sensors",
                 "servo": "servos"}
"""The group of a thing, by its kind. A kind that is not here goes to `parts`."""
MARKS = ("fault", "busy", "unchecked", "checked")
"""The marks, the worst first. No mark (None) comes after `checked`."""
DISPLAY_NOTE = "display plan: the file has no `mesh` key"
"""The note of Mesh for a craft with no `mesh` key: the page must say that the mesh is not the
one of the file."""
PLAN_NOTE = "the plan of the `mesh` key"
NO_CRAFT_NOTE = "the craft does not build"
NEEDS_NOTE = "the craft waits for the cut of its STEP solids"


def tree(text: hs.craft.Text, craft: hs.craft.Craft | None, report: hs.GateReport | None,
         failure: hs.HsError | None = None, names: Names | None = None,
         needs: hs.NeedsKept | None = None) -> list[dict[str, Any]]:
    """The two section nodes of the tree (`SECTIONS`). A group with an error has the state
    `error`; an error of no one group is in each group but Mesh. `names` (None: those of
    `craft`) give the things; a node has the same id with a craft and without one (the page
    keeps its open nodes). `needs`: the craft (None) waits for a kept cut."""
    names = names_of(craft) if names is None else names
    rows = checks(craft, report, needs)
    things = _things(text, names)
    groups = {"references": _references(text, craft, names), "sources": _sources(text),
              "values": _values(text), "parts": _parts(text, things),
              "joints": _joints(text, craft, names),
              "mesh": {**_mesh(craft, failure, needs), "children": _gates(rows)}}
    for group in ("servos", "propulsion", "mass", "sensors"):
        rows_of = _body(text, names) if group == "mass" else []
        taken = {each["id"] for each in rows_of}
        rows_of += [_thing_node(f"{group}/{name}", name, kind, text, made)
                    for name, (kind, made) in things.items()
                    if _group_of_kind(kind) == group and f"{group}/{name}" not in taken]
        groups[group] = node(group, "", count=len(rows_of), children=rows_of)
    found = error_groups(text, craft, failure)
    failed = {group for group in found if group is not None}
    if None in found:  # a fault of a whole file
        failed.update(id for id, _ in GROUPS if id != "mesh")
    # the note of a group in error: the message of its first error (the hover of `fault`)
    listed = list(zip(found, (error["message"] for error in errors(text, failure)),
                      strict=True))
    message_of = {group: next((words for each, words in listed if each == group),
                              next((words for each, words in listed if each is None), None))
                  for group in failed}
    labels = dict(GROUPS)
    sections = []
    for section, label, ids in SECTIONS:
        shown = []
        for group in ids:
            each = groups[group]
            each.update(label=labels[group], icon="group", group=group)
            if group in failed:
                each["state"] = "error"
                if group != "mesh" and each["note"] is None:
                    each["note"] = message_of[group]
            if each["children"] or group in failed or group == "mesh":
                shown.append(each)
        sections.append(node(f"s/{section}", label, icon="section", children=shown))
    return _marked(sections, rows)


def find(nodes: Iterable[dict[str, Any]], id: str) -> dict[str, Any] | None:
    """The node with the id `id`, at any depth; None when there is none."""
    for each in nodes:
        if each["id"] == id:
            return each
        found = find(each["children"], id)
        if found is not None:
            return found
    return None


def with_references(nodes: list[dict[str, Any]],
                    read: Mapping[str, tuple[str, int | None]]) -> list[dict[str, Any]]:
    """A copy of the tree `nodes` in which each reference of `read` (by name: its state and its
    count of groups) has that state, that count and its mark. References is `error` when a
    reference has an error, else `waiting` when one waits, else `missing` when one is missing,
    else `good`, made again from its rows at each call (the server applies each `reference`
    message to the tree of the one before: a stopped read must not keep `missing` after a
    failed one, so that the state agrees with the mark). With no craft each reference is
    `missing`, so References stays `missing`. A tree with no References is the same."""
    out = copy.deepcopy(nodes)
    references = find(out, "references")
    if references is None:
        return out
    for child in references["children"]:
        if child["label"] in read:
            child["state"], child["count"] = read[child["label"]]
    states = [child["state"] for child in references["children"]]
    if states:
        references["state"] = _worst_state(states)
    _mark(references, [])  # no row of `checks` is on a reference
    return out


def reference_marks(nodes: list[dict[str, Any]], name: str) -> dict[str, str | None]:
    """The marks of the `reference` message of the reference `name`: of its row and of the group
    References, as the tree `nodes` (made by `with_references`) has them."""
    return {id: None if each is None else each["mark"]
            for id in (f"references/{name}", "references") for each in [find(nodes, id)]}


def with_checks(nodes: list[dict[str, Any]],
                rows: Sequence[dict[str, Any]]) -> list[dict[str, Any]]:
    """A copy of the tree `nodes` with the gate rows of Mesh and all marks made again from the
    rows `rows` of `checks` (a job changed their states)."""
    out = copy.deepcopy(nodes)
    mesh = find(out, "mesh")
    if mesh is not None:
        mesh["children"] = _gates(rows)
    return _marked(out, rows)


def node(id: str, label: str, state: str = "good", count: int | None = None,
         note: str | None = None, thing: str | None = None,
         children: Iterable[dict[str, Any]] = (), *, icon: str = "group",
         mark: str | None = None, inside: str | None = None, group: str | None = None,
         gate: str | None = None) -> dict[str, Any]:
    """A node of the tree."""
    return {"id": id, "label": label, "state": state, "count": count, "note": note,
            "thing": thing, "icon": icon, "mark": mark, "inside": inside, "group": group,
            "gate": gate, "children": list(children)}


def error_groups(text: hs.craft.Text, craft: hs.craft.Craft | None,
                 failure: hs.HsError | None) -> list[str | None]:
    """The group (an id of `GROUPS`) of each error of `craft.entries`, in its order: by the
    first key of its path (`GROUP_OF_KEY`), an error under `parts.<name>` by the kind of that
    part (`GROUP_OF_KIND`) when the text gives it; a table or the geometry is `parts`; when
    the craft builds and its mesh fails, `mesh`. None for an error of no one group (a fault
    of a whole file). The `group` of each error of the `craft` message."""
    found: list[str | None] = []
    for entry in entries(text, failure):
        path = entry.get("path") or []
        group = GROUP_OF_KEY.get(str(path[0])) if path else None
        if group == "parts" and len(path) > 1 and path[0] == "parts":
            group = _group_of_kind(_kind_at(text, entry.get("file"), str(path[1])))
        if not text.errors and failure is not None and craft is not None:
            group = "mesh"  # the craft builds and its mesh fails
        elif group is None and (str(entry.get("file") or "").lower().endswith(".csv")
                                or failure is not None):
            group = "parts"  # a table, or the geometry
        found.append(group)
    return found


def waits(craft: dict[str, Any]) -> bool:
    """True when a `craft` message has a reference or a check that waits for a job."""
    references = find(craft["tree"], "references")
    return (any(child["state"] == "waiting"
                for child in ([] if references is None else references["children"]))
            or any(row["state"] == "waiting" for row in craft["checks"]))


# The rows


def _group_of_kind(kind: str | None) -> str:
    return GROUP_OF_KIND.get(kind or "", "parts")


def _description(text: hs.craft.Text, piece: str | None) -> Any:
    return text.pieces[piece] if piece is not None else text.description


def _kind_at(text: hs.craft.Text, file: Any, name: str) -> str | None:
    """The kind of the part `name` as the text writes it (its key `kind`), in the description
    that read `file`: a piece first, because the top description also read the files of its
    pieces; the top description when no piece read it. None when the text does not give it."""
    found = text.description
    if file is not None:
        found = next((description for description in text.pieces.values()
                      if Path(file) in description.files), text.description)
    kind = value_at(found.data, ("parts", name, "kind"))
    return kind if isinstance(kind, str) else None


def _things(text: hs.craft.Text, names: Names | None) -> dict[str, tuple[str | None, Any]]:
    """Each part, servo and shaft by its final name: its kind (of a part: the text of its key
    `kind`; None when the text does not give it) and its `Made`."""
    found: dict[str, tuple[str | None, Any]] = {}
    for name, made in ({} if names is None else names.vessel).items():
        kind = made.kind
        if kind == "part":
            written_kind = value_at(_description(text, made.piece).data, (*made.key, "kind"))
            kind = written_kind if isinstance(written_kind, str) else None
        found[name] = (kind, made)
    return found


def _body(text: hs.craft.Text, names: Names | None) -> list[dict[str, Any]]:
    """The row of the rigid body, the first row of Mass: the thing `top.body`. No row when the
    text gives no body (`top_keys`). A point mass with the name `body` then has no row: the
    core refuses that name (`DuplicateName`), and its error marks Mass."""
    if "body" not in top_keys(text, names):
        return []
    return [node(f"mass/{hs.BODY.name}", hs.BODY.name, thing="top.body", icon="body")]


def _thing_node(id: str, name: str, kind: str | None, text: hs.craft.Text,
                made: Any) -> dict[str, Any]:
    """The row of a part, a servo or a shaft. A part has a row for each of its flaps: one for
    each distinct second step of its keys `flaps.<flap>...` (`keys_of`)."""
    flaps: list[str] = []
    if made.kind == "part":
        for row in keys_of(text, made.key, made.piece):
            steps = row["key"].split(".")
            if steps[0] == "flaps" and len(steps) > 1 and steps[1] not in flaps:
                flaps.append(steps[1])
    children = [node(f"{id}/flaps/{flap}", flap, thing=name, icon="flap",
                     inside=f"flaps.{flap}") for flap in flaps]
    return node(id, name, thing=name, icon=kind or "part", children=children)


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
                     note=_file_of(text, description, "sources", name), icon="source",
                     inside=f"{piece or ''}/{name}", group="sources")
                for piece, description in descriptions(text)
                for name in named(description.data, "sources")]
    return node("sources", "", count=len(children), children=children)


def _references(text: hs.craft.Text, craft: hs.craft.Craft | None,
                names: Names | None) -> dict[str, Any]:
    """A reference waits for its job; with no craft it cannot be read (`missing`)."""
    state = "waiting" if craft is not None else "missing"
    children = [node(f"references/{name}", name, state,
                     note=_file_of(text, text.description, "references", name),
                     thing=None if names is None else f"references.{name}", icon="reference")
                for name in named(text.description.data, "references")]
    return node("references", "", state if children else "good", len(children),
                children=children)


def _values(text: hs.craft.Text) -> dict[str, Any]:
    values = named(text.description.data, "values")
    children = [node(f"values/{name}", name, note=written(value), icon="value", inside=name,
                     group="values")
                for name, value in values.items()]
    return node("values", "", count=len(children), children=children)


def _parts(text: hs.craft.Text, things: Mapping[str, tuple[str | None, Any]]) -> dict[str, Any]:
    """The parts of the group Parts; a placed piece is a row with its copies below it."""
    children: list[dict[str, Any]] = []
    pieces: dict[str, dict[str, Any]] = {}
    count = 0
    for name, (kind, made) in things.items():
        if made.kind != "part" or _group_of_kind(kind) != "parts":
            continue
        count += 1
        if made.piece is None:
            children.append(_thing_node(f"parts/{name}", name, kind, text, made))
            continue
        if made.piece not in pieces:
            file = relative(text.pieces[made.piece].top, text.top.parent)
            pieces[made.piece] = node(f"parts/{made.piece}", made.piece, count=0,
                                      note=f"piece {file}", icon="piece")
            children.append(pieces[made.piece])
        piece = pieces[made.piece]
        piece["children"].append(_thing_node(f"parts/{made.piece}/{name}", name, kind, text,
                                             made))
        piece["count"] += 1
    return node("parts", "", count=count, children=children)


def _joints(text: hs.craft.Text, craft: hs.craft.Craft | None,
            names: Names | None) -> dict[str, Any]:
    """The frame tree of the vessel: a frame with a joint has the icon `joint`, else `frame`.
    With no craft the parents are not known: the frames of the text pass are a flat list under
    `body`, with the same ids, and a joint is a frame whose text has the key `joint`."""
    if craft is None:
        if names is None:
            return node("joints", "", count=0)
        flat = [node(f"joints/{name}", name, thing=f"frames.{name}",
                     icon="joint" if value_at(_description(text, made.piece).data,
                                              (*made.key, "joint")) is not None else "frame")
                for name, made in names.frames.items()]
        return node("joints", "", count=len(flat) + 1,
                    children=[node(f"joints/{hs.BODY.name}", hs.BODY.name, icon="frame",
                                   children=flat)])
    frames = craft.vessel.frames
    under: dict[str, list[str]] = {}
    for frame in frames.frames():
        parent = frames.parent(frame)
        if parent is not None:
            under.setdefault(parent.name, []).append(frame.name)

    def frame_node(name: str) -> dict[str, Any]:
        joint = frames.joint(hs.Frame(name))
        thing = f"frames.{name}" if name in craft.frame_names else None
        return node(f"joints/{name}", name, note=None if joint is None else joint.kind,
                    thing=thing, icon="frame" if joint is None else "joint",
                    children=[frame_node(child) for child in under.get(name, [])])

    return node("joints", "", count=len(frames.frames()), children=[frame_node(hs.BODY.name)])


def _mesh(craft: hs.craft.Craft | None, failure: hs.HsError | None,
          needs: hs.NeedsKept | None) -> dict[str, Any]:
    if craft is None:
        return node("mesh", "", "missing", note=NO_CRAFT_NOTE if needs is None else NEEDS_NOTE)
    if failure is not None:
        return node("mesh", "", "error", note=failure.message)
    return node("mesh", "", note=DISPLAY_NOTE if craft.plan is None else PLAN_NOTE)


def _gates(rows: Sequence[dict[str, Any]]) -> list[dict[str, Any]]:
    """A row for each gate name of the rows of `checks` on a thing, in the order of first use;
    not the measures that wait (`WAITING_GATE`): they are in the marks of their parts. Its
    state is the worst state of its rows, its count the count of its rows."""
    gates: dict[str, list[str]] = {}
    for row in rows:
        if row["thing"] is not None and row["name"] != WAITING_GATE:
            gates.setdefault(row["name"], []).append(row["state"])
    return [node(f"mesh/{name}", name, _worst_state(states), len(states),
                 f"{states.count('good')} of {len(states)} good", icon="gate", gate=name)
            for name, states in gates.items()]


# The marks


def _worst_state(states: Iterable[str]) -> str:
    found = set(states)
    return next((state for state in ("error", "waiting", "missing") if state in found), "good")


def _worst(marks: Iterable[str | None]) -> str | None:
    found = set(marks)
    return next((mark for mark in MARKS if mark in found), None)


def _marked(nodes: list[dict[str, Any]], rows: Sequence[dict[str, Any]]) -> list[dict[str, Any]]:
    """The tree `nodes` with all marks made again from the rows of `checks` (in place)."""
    for section in nodes:
        section["mark"] = None  # a section has no mark of its own
        for group in section["children"]:
            _mark(group, rows)
    return nodes


def _mark(group: dict[str, Any], rows: Sequence[dict[str, Any]]) -> None:
    """The marks of the group `group` and of its rows (in place).

    - A thing: the worst state of the rows of `checks` on that thing; None with no row. The
      note of a part, a servo or a shaft is the message of its first failed row (the hover
      text of `fault`), or None; it is made again at each pass. A
      reference: the mark of its own state, None for `good`. A flap, a value, a source and a
      frame that is not a thing have no mark; a piece takes the worst mark of its rows.
    - A gate: the worst state of its rows.
    - Mesh: the worst of the mark of its own state (`MARK_OF_STATE`; none for `good`), the
      marks of its gates, and the mark of each row of `checks` on no thing (the row of a
      load job: it waits for a kept cut, or the job failed or stopped). A fault must have a
      mark in the tree.
    - Another group: `fault` for the state `error` (an error has that group, or a reference
      has an error), else the worst mark of its rows."""
    on: dict[str, list[str]] = {}
    failed: dict[str, str | None] = {}
    for row in rows:
        if row["thing"] is not None:
            on.setdefault(row["thing"], []).append(MARK_OF_STATE[row["state"]])
            if row["state"] == "error":
                failed.setdefault(row["thing"], row["message"])

    def mark(each: dict[str, Any]) -> str | None:
        below = [mark(child) for child in each["children"]]
        if each["icon"] == "reference":
            each["mark"] = None if each["state"] == "good" else MARK_OF_STATE[each["state"]]
        elif each["icon"] == "gate":
            each["mark"] = MARK_OF_STATE[each["state"]]
        elif each["icon"] == "piece":
            each["mark"] = _worst(below)
        elif each["icon"] in ("flap", "value", "source") or each["thing"] is None:
            each["mark"] = None
        else:
            each["mark"] = _worst(on.get(each["thing"], ()))
            if each["icon"] not in ("frame", "joint"):  # a frame has its own note
                each["note"] = failed.get(each["thing"])
        return _worst([each["mark"], *below])

    worst = _worst(mark(child) for child in group["children"])
    if group["id"] == "mesh":
        own = None if group["state"] == "good" else MARK_OF_STATE[group["state"]]
        group["mark"] = _worst([own, worst, *(MARK_OF_STATE[row["state"]] for row in rows
                                              if row["thing"] is None)])
    elif group["state"] == "error":
        group["mark"] = "fault"
    else:
        group["mark"] = worst
