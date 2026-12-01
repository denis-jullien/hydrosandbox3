"""The tree of the `craft` message: two sections (SOURCES and CRAFT) and their groups, in the
order of the work (design 7 of the studio page redesign).

Each node has `id`, `label`, `state`, `count`, `note`, `thing` and `children`, and the fields
of the page: `icon` (`section`, `group`, or the kind of the row), `mark` (`checked`, `fault`,
`busy`, `unchecked`, or None), the key that the selection can hold: `thing`, `inside` (a
key path inside the thing or the group), `group` and `gate`, and `error`: on a group in error,
the index of its first error in the `errors` of the `craft` message (None on each other node).
The page makes no key and has no copy of these tables.

A group with no row is not in the tree, unless an error has that group. An error of no one
group (a fault of a whole file) is in each group but Mesh, as step 1 put it in each text step.
`Mesh` is always in the tree. The first row of `Mass` is the rigid body (the thing
`top.body`), so `Mass` is in each tree of a craft whose text gives its names. The marks are
made again from the rows of `checks` (`with_checks`) and from the states of the references
(`with_references`), so that the jobs can change them.

The tree of a piece (`piece_tree`, for `hydrosandbox_studio.pieces`) is made by the same group
functions, given the things of the piece (`Listed`): the sections SOURCES and PIECE, and the
groups `PIECE_GROUPS`.
"""

from __future__ import annotations

import copy
from collections.abc import Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass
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
    frame_id,
    keys_of,
    names_of,
    top_id,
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
PIECE_GROUPS: tuple[tuple[str, str], ...] = (
    ("sources", "Source files"), ("placement", "Placement"), ("values", "Values"),
    ("parts", "Parts"), ("joints", "Joints"), ("servos", "Servos"),
    ("propulsion", "Propulsion"), ("mass", "Mass"), ("sensors", "Sensors"), ("mesh", "Mesh"))
"""The groups of the tree of a piece (id, label): no References (they belong to the craft),
and `Placement`, the one row of the `use` entry of the piece."""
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
    things = listed(text, names)
    frames = {} if names is None else {
        name: Listed(name, frame_id(name), "frame", made) for name, made in names.frames.items()}
    groups = {"references": _references(text, craft, names),
              "sources": _sources(text, descriptions(text)),
              "values": {**_values(text), "thing": top_id("values")
                         if "values" in top_keys(text, names) else None},
              "parts": _parts(text, things),
              "joints": _joints(text, None if craft is None else craft.vessel.frames,
                                hs.BODY.name, frames, alone=names is not None),
              **_kind_groups(text, things, _body(text, names)),
              "mesh": {**_mesh(craft, failure, needs), "children": _gates(rows)}}
    return _marked(_sections(SECTIONS, GROUPS, groups, _failed(text, craft, failure, None),
                             {"mesh"}), rows)


@dataclass(frozen=True)
class Listed:
    """A part, a servo, a shaft or a frame as one tree lists it: `name`, the name of its row
    and of its node id (the final name in the tree of the craft, the written name in the tree
    of a piece); `thing`, the id of its thing; `kind`, of a part the text of its key `kind`
    (None when the text does not give it), else the kind of `made`; `made`, the key that makes
    it (`hs.craft.Made`)."""

    name: str
    thing: str
    kind: str | None
    made: hs.craft.Made


def listed(text: hs.craft.Text, names: Names | None) -> dict[str, Listed]:
    """Each part, servo and shaft of the craft by its final name, as the tree of the craft lists
    it (`Listed`; its thing id is its final name)."""
    found: dict[str, Listed] = {}
    for name, made in ({} if names is None else names.vessel).items():
        kind: str | None = made.kind
        if kind == "part":
            written_kind = value_at(_description(text, made.piece).data, (*made.key, "kind"))
            kind = written_kind if isinstance(written_kind, str) else None
        found[name] = Listed(name, name, kind, made)
    return found


def piece_tree(text: hs.craft.Text, craft: hs.craft.Craft | None, failure: hs.HsError | None,
               needs: hs.NeedsKept | None, use: str, things: Mapping[str, Listed],
               frames: Mapping[str, Listed], carrier: str | None,
               values: Sequence[str] | None,
               values_thing: str | None) -> list[dict[str, Any]]:
    """The two section nodes of the tree of the piece `use` (SOURCES, `PIECE <use>`), with the
    ids of the tree of the craft and no mark (`hydrosandbox_studio.pieces` adds the prefix and
    the marks). `things`: the parts, the servos and the shafts of the copy as written, by final
    name, each with its written name (`Listed`); `frames`: its frames, the same way;
    `carrier`: the final name of the frame that carries the copy (None with no craft: the
    frames are a flat list); `values`: the names of its values (None: no list, no group);
    `values_thing`: the id of the thing of its values, on the node of the group Values (the
    page reads the thing of a group from the node).

    A group with no row is not in the tree, but `Placement`; Mesh is in it when the piece has a
    part or Mesh is not `good`. A group has the state `error` for an error of a file of the
    piece; `Placement` for an error under `use.<use>` of the top file."""
    description = text.pieces[use]
    groups = {"placement": node("placement", ""),
              "sources": _sources(text, [(use, description)], own=use),
              "values": {**_values(text, values or ()), "thing": values_thing},
              "parts": _parts(text, things, own=use),
              "joints": _joints(text, None if craft is None else craft.vessel.frames,
                                carrier or hs.BODY.name, frames, alone=False),
              **_kind_groups(text, things, []),
              "mesh": {**_mesh(craft, failure, needs), "children": []}}
    files = {path.resolve() for path in (*description.files, *_tables(text, description))}
    sections = (("sources", "SOURCES", ("sources",)),
                ("piece", f"PIECE {use}", tuple(id for id, _ in PIECE_GROUPS
                                                  if id != "sources")))
    # Mesh gets its gates from the rows of `checks` (`with_checks`): it is in the tree of a
    # piece with a part, and of a piece whose Mesh is not good
    meshed = groups["parts"]["children"] or groups["mesh"]["state"] != "good"
    always = {"placement"} | ({"mesh"} if meshed else set())
    return _sections(sections, PIECE_GROUPS, groups,
                     _failed(text, craft, failure, files, use), always)


def piece_files(text: hs.craft.Text, use: str) -> list[Path]:
    """The files of the piece `use`, resolved: its file, the files that it includes, then its
    tables (`_tables`), each one time."""
    description = text.pieces[use]
    found = [description.top.resolve()]
    for path in (*description.files, *_tables(text, description)):
        if path.resolve() not in found:
            found.append(path.resolve())
    return found


def _tables(text: hs.craft.Text, description: Any) -> list[Path]:
    """The tables that the values of `description` name: each value that is a path, from the
    folder of the file that holds it (`Description.folder_of`), of a table that the text read
    (`Text.tables`), in the order of the values.

    This is a copy of a rule of the core (ruling P13): the core reads a table at
    `parts.<name>.stations` or `parts.<name>.curve` and keeps the tables of each piece in
    `place.Piece.tables`; the text pass (`Text.tables`) merges them. Remove it when the text
    pass gives the tables of each piece."""
    found: list[Path] = []
    for path in description.origins:
        value = value_at(description.data, path)
        if not isinstance(value, str):
            continue
        file = (description.folder_of(path) / value).resolve()
        if file in text.tables and file not in found:
            found.append(file)
    return found


@dataclass(frozen=True)
class Failed:
    """The errors of a tree: `groups`, the groups of the errors; `whole`, True for an error of
    no one group (a fault of a whole file: each group but Mesh is in error); `first`, the
    first error of each group (None for no one group): its index in the `errors` of the
    `craft` message and its message."""

    groups: set[str]
    whole: bool
    first: dict[str | None, tuple[int, str | None]]

    def of(self, group: str) -> tuple[int, str | None] | None:
        """The first error of the group `group` in error: its own first error, else (not
        Mesh) the first error of no one group. None for a group with no error."""
        own = self.first.get(group)
        return own if own is not None or group == "mesh" else self.first.get(None)


def _failed(text: hs.craft.Text, craft: hs.craft.Craft | None, failure: hs.HsError | None,
            files: set[Path] | None, use: str | None = None) -> Failed:
    """The groups of the errors (`error_groups`) of the files `files` (None: all errors). An
    error of no one group (a fault of a whole file) puts each group but Mesh in error. `use`:
    an error under `use.<use>` of the top file (the placement of that piece) is of the group
    `placement`. The index of an error is its index in all errors (`craft.errors`)."""
    found: list[tuple[str | None, int, str | None]] = []
    for k, (entry, group, error) in enumerate(zip(
            entries(text, failure), error_groups(text, craft, failure), errors(text, failure),
            strict=True)):
        path = list(entry.get("path") or [])
        if use is not None and path[:2] == ["use", use]:
            found.append(("placement", k, error["message"]))
        elif files is None or (entry.get("file") is not None
                               and Path(entry["file"]).resolve() in files):
            found.append((group, k, error["message"]))
    first: dict[str | None, tuple[int, str | None]] = {}
    for group, k, words in found:
        first.setdefault(group, (k, words))
    return Failed({group for group, _, _ in found if group is not None}, None in first, first)


def _sections(sections: Sequence[tuple[str, str, tuple[str, ...]]],
              labelled: Sequence[tuple[str, str]], groups: dict[str, dict[str, Any]],
              failed: Failed, always: set[str]) -> list[dict[str, Any]]:
    """The section nodes `sections` with their groups (`labelled`: id and label). A group in
    error (`failed`) has the state `error`, the index of its first error (`Failed.of`) as
    `error`, and the message of that error as its note (not Mesh). A group with no row is not
    shown, unless it is in error or in `always`."""
    labels = dict(labelled)
    out = []
    for section, label, ids in sections:
        shown = []
        for group in ids:
            each = groups[group]
            each.update(label=labels[group], icon="group", group=group)
            first = failed.of(group)
            if first is not None:
                each["state"] = "error"
                # the page shows this error at a click on the group (the one rule)
                each["error"] = first[0]
                if group != "mesh" and each["note"] is None:
                    each["note"] = first[1]  # the hover of `fault`
            if each["children"] or first is not None or group in always:
                shown.append(each)
        out.append(node(f"s/{section}", label, icon="section", children=shown))
    return out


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


def with_checks(nodes: list[dict[str, Any]], rows: Sequence[dict[str, Any]],
                prefix: str = "") -> list[dict[str, Any]]:
    """A copy of the tree `nodes` with the gate rows of Mesh and all marks made again from the
    rows `rows` of `checks` (a job changed their states). `prefix`: the prefix of each id of
    the tree (`prefixed`; the tree of a piece)."""
    out = copy.deepcopy(nodes)
    mesh = find(out, f"{prefix}mesh")
    if mesh is not None:
        mesh["children"] = prefixed(_gates(rows), prefix)
    return _marked(out, rows)


def prefixed(nodes: list[dict[str, Any]], prefix: str) -> list[dict[str, Any]]:
    """The tree `nodes` with `prefix` before each id (in place)."""
    for each in walk(nodes):
        each["id"] = prefix + each["id"]
    return nodes


def walk(nodes: Iterable[dict[str, Any]]) -> Iterator[dict[str, Any]]:
    """Each node of `nodes` and below them, depth first."""
    for each in nodes:
        yield each
        yield from walk(each["children"])


def node(id: str, label: str, state: str = "good", count: int | None = None,
         note: str | None = None, thing: str | None = None,
         children: Iterable[dict[str, Any]] = (), *, icon: str = "group",
         mark: str | None = None, inside: str | None = None, group: str | None = None,
         gate: str | None = None) -> dict[str, Any]:
    """A node of the tree. `error` is None: `_sections` gives a group in error the index of
    its first error."""
    return {"id": id, "label": label, "state": state, "count": count, "note": note,
            "thing": thing, "icon": icon, "mark": mark, "inside": inside, "group": group,
            "gate": gate, "error": None, "children": list(children)}


def error_groups(text: hs.craft.Text, craft: hs.craft.Craft | None,
                 failure: hs.HsError | None) -> list[str | None]:
    """The group (an id of `GROUPS`) of each error of `craft.entries`, in its order: by the
    first key of its path (`GROUP_OF_KEY`), an error under `parts.<name>` by the kind of that
    part (`GROUP_OF_KIND`) when the text gives it; a table or the geometry is `parts`; when
    the craft builds and its mesh fails, `mesh`. None for an error of no one group (a fault
    of a whole file). `_failed` reads it to mark the group nodes and to give their `error`."""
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


def _body(text: hs.craft.Text, names: Names | None) -> list[dict[str, Any]]:
    """The row of the rigid body, the first row of Mass: the thing `top.body`. No row when the
    text gives no body (`top_keys`). A point mass with the name `body` then has no row: the
    core refuses that name (`DuplicateName`), and its error marks Mass."""
    if "body" not in top_keys(text, names):
        return []
    return [node(f"mass/{hs.BODY.name}", hs.BODY.name, thing=top_id("body"), icon="body")]


def _kind_groups(text: hs.craft.Text, things: Mapping[str, Listed],
                 body: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    """The groups Servos, Propulsion, Mass and Sensors: the rows of `things` by the group of
    their kind (`GROUP_OF_KIND`). Mass starts with the rows `body` (the rigid body)."""
    groups = {}
    for group in ("servos", "propulsion", "mass", "sensors"):
        rows_of = list(body) if group == "mass" else []
        taken = {each["id"] for each in rows_of}
        rows_of += [_thing_node(f"{group}/{each.name}", each, text)
                    for each in things.values()
                    if _group_of_kind(each.kind) == group and f"{group}/{each.name}" not in taken]
        groups[group] = node(group, "", count=len(rows_of), children=rows_of)
    return groups


def _thing_node(id: str, each: Listed, text: hs.craft.Text) -> dict[str, Any]:
    """The row of a part, a servo or a shaft. A part has a row for each of its flaps: one for
    each distinct second step of its keys `flaps.<flap>...` (`keys_of`)."""
    made = each.made
    flaps: list[str] = []
    if made.kind == "part":
        for row in keys_of(text, made.key, made.piece):
            steps = row["key"].split(".")
            if steps[0] == "flaps" and len(steps) > 1 and steps[1] not in flaps:
                flaps.append(steps[1])
    children = [node(f"{id}/flaps/{flap}", flap, thing=each.thing, icon="flap",
                     inside=f"flaps.{flap}") for flap in flaps]
    return node(id, each.name, thing=each.thing, icon=each.kind or "part", children=children)


def _file_of(text: hs.craft.Text, description: Any, plural: str, name: str) -> str | None:
    """The file of a source or of a reference as written, from the folder of the top file."""
    file = named(description.data, plural).get(name)
    file = file.get("file") if isinstance(file, dict) else None
    if not isinstance(file, str) or (plural, name) not in description.origins:
        return None
    return relative(description.folder_of((plural, name)) / file, text.top.parent)


def _sources(text: hs.craft.Text, described: Iterable[tuple[str | None, Any]],
             own: str | None = None) -> dict[str, Any]:
    """The rows of the sources of the descriptions `described` (piece name, description). A
    source of a piece says its piece, but in the tree of that piece (`own`)."""
    children = [node(f"sources/{piece or ''}/{name}",
                     name if piece is None or piece == own else f"{name} (piece {piece})",
                     note=_file_of(text, description, "sources", name), icon="source",
                     inside=f"{piece or ''}/{name}", group="sources")
                for piece, description in described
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


def _values(text: hs.craft.Text, names: Iterable[str] | None = None) -> dict[str, Any]:
    """The rows of the values of the craft (`names`: of these values only), each with the text
    of the value in effect."""
    values = named(text.description.data, "values")
    children = [node(f"values/{name}", name, note=written(values[name]), icon="value",
                     inside=name, group="values")
                for name in (values if names is None else names)]
    return node("values", "", count=len(children), children=children)


def _parts(text: hs.craft.Text, things: Mapping[str, Listed],
           own: str | None = None) -> dict[str, Any]:
    """The parts of the group Parts; a placed piece is a row with its copies below it, but in
    the tree of that piece (`own`)."""
    children: list[dict[str, Any]] = []
    pieces: dict[str, dict[str, Any]] = {}
    count = 0
    for each in things.values():
        made = each.made
        if made.kind != "part" or _group_of_kind(each.kind) != "parts":
            continue
        count += 1
        if made.piece is None or made.piece == own:
            children.append(_thing_node(f"parts/{each.name}", each, text))
            continue
        if made.piece not in pieces:
            file = relative(text.pieces[made.piece].top, text.top.parent)
            pieces[made.piece] = node(f"parts/{made.piece}", made.piece, count=0,
                                      note=f"piece {file}", icon="piece")
            children.append(pieces[made.piece])
        piece = pieces[made.piece]
        piece["children"].append(_thing_node(f"parts/{made.piece}/{each.name}", each, text))
        piece["count"] += 1
    return node("parts", "", count=count, children=children)


def _joints(text: hs.craft.Text, tree_of: Any, root: str, frames: Mapping[str, Listed],
            alone: bool) -> dict[str, Any]:
    """The frame tree below the frame `root` of the frame tree `tree_of` of the vessel (None:
    the craft does not build), through the frames `frames` (by final name), each with the row
    name and the thing of its `Listed`: a frame with a joint has the icon `joint`, else
    `frame`. The root is the row `body`, with no thing: `body` of the vessel, or the frame that
    carries a piece (inside the piece it is `body`). With no craft the parents are not known:
    the frames are a flat list under `body`, with the same ids, and a joint is a frame whose
    text has the key `joint`. With no frame the group has the row `body` alone when `alone`,
    else no row."""
    if not frames and not alone:
        return node("joints", "", count=0)
    if tree_of is None:
        children = [node(f"joints/{each.name}", each.name, thing=each.thing,
                         icon="joint" if value_at(_description(text, each.made.piece).data,
                                                  (*each.made.key, "joint")) is not None
                         else "frame")
                    for each in frames.values()]
    else:
        under: dict[str, list[str]] = {}
        for frame in tree_of.frames():
            parent = tree_of.parent(frame)
            if parent is not None and frame.name in frames:
                under.setdefault(parent.name, []).append(frame.name)

        def frame_node(name: str) -> dict[str, Any]:
            joint = tree_of.joint(hs.Frame(name))
            each = frames[name]
            return node(f"joints/{each.name}", each.name,
                        note=None if joint is None else joint.kind, thing=each.thing,
                        icon="frame" if joint is None else "joint",
                        children=[frame_node(child) for child in under.get(name, [])])

        children = [frame_node(child) for child in under.get(root, [])]
    body = node(f"joints/{hs.BODY.name}", hs.BODY.name, icon="frame", children=children)
    return node("joints", "", count=sum(1 for _ in walk([body])), children=[body])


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


def worst(marks: Iterable[str | None]) -> str | None:
    """The worst of `marks` in the order of `MARKS`; None when there is none."""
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
            each["mark"] = worst(below)
        elif each["icon"] in ("flap", "value", "source") or each["thing"] is None:
            each["mark"] = None
        else:
            each["mark"] = worst(on.get(each["thing"], ()))
            if each["icon"] not in ("frame", "joint"):  # a frame has its own note
                each["note"] = failed.get(each["thing"])
        return worst([each["mark"], *below])

    below = worst(mark(child) for child in group["children"])
    if group["group"] == "mesh":  # also the Mesh of a piece, whose id has a prefix
        own = None if group["state"] == "good" else MARK_OF_STATE[group["state"]]
        group["mark"] = worst([own, below, *(MARK_OF_STATE[row["state"]] for row in rows
                                             if row["thing"] is None)])
    elif group["state"] == "error":
        group["mark"] = "fault"
    else:
        group["mark"] = below
