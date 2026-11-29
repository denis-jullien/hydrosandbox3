"""The messages of the picture (protocol version 1): plain functions from the results of the core
to the documents of the messages and to their array frames. No websocket, no state, and no rule
of geometry: each number comes from the core.

- `craft_message`: the text pass and the build, as `tree`, `things`, `places` and `checks`.
- `scene_message`: the records of the picture that are not arrays (`hs.export.scene`).
- `part_message`: the arrays of one part, as little-endian float32 and uint32 frames.

A path in a message is relative to the folder of the top file, with `/`. A number that is NaN
or infinite is sent as null (JSON has no NaN). A thing of `things` has the final name of the
vessel (a part, a servo, a shaft); a frame is `frames.<name>` and a reference
`references.<name>`, because a frame can have the name of a servo (`rake_stbd`).
"""

from __future__ import annotations

import hashlib
import math
import os
from collections.abc import Iterable, Mapping
from pathlib import Path
from typing import Any

import numpy as np
from numpy.typing import NDArray

import hydrosandbox as hs
from hydrosandbox.craft.keys import defaults_under, key_at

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
WAITING_GATE = "source_position"
"""The gate that a measure that waits completes (`Craft.waiting`)."""


# The craft message


def craft_message(generation: int, text: hs.craft.Text, craft: hs.craft.Craft | None,
                  report: hs.GateReport | None, old: bool,
                  failure: hs.HsError | None = None) -> dict[str, Any]:
    """The `craft` message. `craft` is None when the craft does not build; `report` is the
    report of its mesh (None with no mesh). `failure` is the error of the build (craft None)
    or of the mesh (craft given), when the text is good. `old`: this text has an error and the
    last good picture stays on the page."""
    return {"type": "craft", "generation": generation,
            "vessel": None if craft is None else {"name": craft.vessel.name,
                                                  "id": craft.vessel.id},
            "old": old, "errors": errors(text, failure),
            "tree": tree(text, craft, report, failure), "things": things(text, craft),
            "places": places(text), "checks": checks(craft, report)}


def errors(text: hs.craft.Text, failure: hs.HsError | None = None) -> list[dict[str, Any]]:
    """The errors of the text (all of them), else the errors of `failure`: each with `kind`,
    `message`, `file`, `line`, `column` and `path`."""
    folder = text.top.parent
    return [{"kind": entry.get("kind"), "message": entry.get("message"),
             "file": None if entry.get("file") is None else relative(entry["file"], folder),
             "line": entry.get("line"), "column": entry.get("column"),
             "path": list(entry.get("path") or [])} for entry in _entries(text, failure)]


def _entries(text: hs.craft.Text, failure: hs.HsError | None) -> list[dict[str, Any]]:
    if text.errors or failure is None:
        return list(text.errors)
    listed = failure.data.get("errors") if isinstance(failure, hs.InvalidCraft) else None
    if isinstance(listed, list) and listed:
        return [entry for entry in listed if isinstance(entry, dict)]
    data = failure.data
    message = failure.message
    if data.get("file") is not None:  # the build puts the place at the start of the message
        message = message.removeprefix(f"{data['file']}:{data.get('line')}: ")
    path = data.get("path")
    return [{"kind": failure.kind, "message": message, "file": data.get("file"),
             "line": data.get("line"), "column": data.get("column"),
             "path": path if isinstance(path, list) else []}]


# The tree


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
    for entry in _entries(text, failure):
        path = entry.get("path") or []
        step = STEP_OF.get(str(path[0])) if path else None
        if step is not None:
            found.add(step)
        elif str(entry.get("file") or "").lower().endswith(".csv") or failure is not None:
            found.add("Parts")  # a table, or the geometry
        else:
            found.update(TEXT_STEPS)
    return found


def _descriptions(text: hs.craft.Text) -> list[tuple[str | None, Any]]:
    """The top description and each piece description, with the name of the piece."""
    return [(None, text.description), *text.pieces.items()]


def _file_of(text: hs.craft.Text, description: Any, plural: str, name: str) -> str | None:
    """The file of a source or of a reference as written, from the folder of the top file."""
    file = _named(description.data, plural).get(name)
    file = file.get("file") if isinstance(file, dict) else None
    if not isinstance(file, str) or (plural, name) not in description.origins:
        return None
    return relative(description.folder_of((plural, name)) / file, text.top.parent)


def _sources(text: hs.craft.Text) -> dict[str, Any]:
    children = [node(f"sources/{piece or ''}/{name}",
                     name if piece is None else f"{name} (piece {piece})",
                     note=_file_of(text, description, "sources", name))
                for piece, description in _descriptions(text)
                for name in _named(description.data, "sources")]
    return node("sources", "Sources", count=len(children), children=children)


def _references(text: hs.craft.Text, craft: hs.craft.Craft | None) -> dict[str, Any]:
    """A reference waits for its job; with no craft it cannot be read (`missing`)."""
    state = "waiting" if craft is not None else "missing"
    children = [node(f"references/{name}", name, state,
                     note=_file_of(text, text.description, "references", name),
                     thing=None if craft is None else f"references.{name}")
                for name in _named(text.description.data, "references")]
    return node("references", "References", state if children else "good", len(children),
                children=children)


def _values(text: hs.craft.Text) -> dict[str, Any]:
    values = _named(text.description.data, "values")
    children = [node(f"values/{name}", name, note=written(value))
                for name, value in values.items()]
    return node("values", "Values", count=len(children), children=children)


def _parts(text: hs.craft.Text, craft: hs.craft.Craft | None) -> dict[str, Any]:
    children: list[dict[str, Any]] = []
    groups: dict[str, dict[str, Any]] = {}
    if craft is None:  # the names as written: no final name is known
        children = [node(f"parts/{name}", name) for name in _named(text.description.data, "parts")]
        for piece, description in text.pieces.items():
            names = _named(description.data, "parts")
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
                    for piece, description in _descriptions(text)
                    for name in _named(description.data, "frames")]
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


# The things, the places and the checks


def things(text: hs.craft.Text, craft: hs.craft.Craft | None) -> dict[str, dict[str, Any]]:
    """Each thing of a built craft by its name (module docstring): `kind`, `file`, `key`,
    `piece`, `copy`, `note` and `keys`. `{}` when the craft does not build."""
    if craft is None:
        return {}
    found = {name: _thing(text, made.kind, made.key, made.file, made.piece, made.copy)
             for name, made in craft.names.items()}
    for name, made in craft.frame_names.items():
        found[f"frames.{name}"] = _thing(text, "frame", made.key, made.file, made.piece,
                                         made.copy)
    for spec in craft.references:
        key = ("references", spec.name)
        found[f"references.{spec.name}"] = _thing(
            text, "reference", key, Path(text.description.origin(key).file), None, None)
    return found


def _thing(text: hs.craft.Text, kind: str, key: tuple[Any, ...], file: Path,
           piece: str | None, copy: str | None) -> dict[str, Any]:
    folder = text.top.parent
    note = None
    if piece is not None:
        source = relative(text.pieces[piece].top, folder)
        side = {"port": "port copy of", "stbd": "starboard copy of"}.get(copy or "", "from")
        note = f"{side} the piece '{piece}' ({source})"
    return {"kind": kind, "file": relative(file, folder), "key": list(key), "piece": piece,
            "copy": copy, "note": note, "keys": keys_of(text, key, piece)}


def keys_of(text: hs.craft.Text, key: tuple[Any, ...], piece: str | None) -> list[dict[str, Any]]:
    """The values that the text gives under `key` (each number and each item of a list), then
    each default of the key table (`defaults_under`), with `origin` and `result`
    (`Text.origin_of`). A key is the dotted path under `key`: `from.incidence_deg`."""
    description = text.pieces[piece] if piece is not None else text.description
    given = [path for path in description.spans
             if len(path) > len(key) and path[:len(key)] == key]
    rows = []
    for path in [*given, *defaults_under(key, description.data)]:
        try:
            origin = text.origin_of(path, piece)
        except KeyError:  # a map or a list: its items are rows
            continue
        if origin.kind == "default":
            shown = written(origin.result) if origin.result is not None else _default(
                path, description.data)
        else:
            shown = written(_value_at(description.data, path))
        rows.append({"key": ".".join(str(step) for step in path[len(key):]), "text": shown,
                     "origin": origin.kind, "result": number(origin.result)})
    return rows


def _default(path: tuple[Any, ...], data: Mapping[str, Any]) -> str | None:
    """The text of a default that is not a number (`frame: body`, `measure: true`)."""
    key = key_at(path, data)
    value = None if key is None else key.default
    if isinstance(value, tuple) and path and isinstance(path[-1], int):
        value = value[path[-1]]
    return None if value is None else written(value)


def places(text: hs.craft.Text) -> list[dict[str, Any]]:
    """The span of each value of the top description and of each piece (`Description.spans`):
    `file`, `path`, `piece`, `line`, `column`, `end_line` and `end_column`."""
    folder = text.top.parent
    return [{"file": relative(span.file, folder), "path": list(path), "piece": piece,
             "line": span.line, "column": span.column, "end_line": span.end_line,
             "end_column": span.end_column}
            for piece, description in _descriptions(text)
            for path, span in description.spans.items()]


def checks(craft: hs.craft.Craft | None, report: hs.GateReport | None) -> list[dict[str, Any]]:
    """The rows of the checks: each result of the gates of the mesh report, then one row that
    waits for each measure that waits (`Craft.waiting`)."""
    rows = [] if report is None else [
        {"name": result.name, "state": "good" if result.passed else "error",
         "value": number(result.value), "limit": result.limit, "thing": result.part,
         "message": result.message} for result in report.results]
    for waiting in () if craft is None else craft.waiting:
        rows.append({"name": WAITING_GATE, "state": "waiting", "value": None, "limit": None,
                     "thing": waiting.part,
                     "message": f"the distance of {waiting.part} to its source waits for its "
                                "measure"})
    return rows


# The scene and the parts


def scene_message(generation: int, scene: hs.export.Scene,
                  hashes: Mapping[str, str]) -> dict[str, Any]:
    """The `scene` message: the frames, the propellers and the records of each part, with the
    hash of its `part` message. `end_faces` gives, for the first and the last end, the ranges
    `[start, stop)` of the triangles of `loft_triangles` that close it."""
    return {
        "type": "scene", "generation": generation, "plan_is_display": scene.plan_is_display,
        "frames": [{"name": f.name, "parent": f.parent, "kind": f.kind, "pivot": vector(f.pivot),
                    "axis": None if f.axis is None else vector(f.axis),
                    "limits_rad": None if f.limits_rad is None else vector(f.limits_rad),
                    "signal": f.signal} for f in scene.frames],
        "propellers": [{"name": p.name, "centre_m": vector(p.centre_m), "axis": vector(p.axis),
                        "diameter_m": number(p.diameter_m), "frame": p.frame}
                       for p in scene.propellers],
        "parts": [{"name": p.name, "kind": p.kind, "frame": p.frame, "hash": hashes[p.name],
                   "end_faces": _end_faces(p),
                   "flaps": [{"signal": f.signal, "hinge_a": vector(f.hinge_a),
                              "hinge_b": vector(f.hinge_b), "eta": vector(f.eta)}
                             for f in p.flaps]} for p in scene.parts]}


def _end_faces(part: hs.export.PartScene) -> list[list[list[int]]]:
    first = len(part.loft_tris)  # the triangles of the quads come after those of the loft
    ends = []
    for tris, quads in zip(part.end_faces, part.end_quads, strict=True):
        ranges = [[tris.start, tris.stop]] if len(tris) else []
        if len(quads):
            ranges.append([first + 2 * quads.start, first + 2 * quads.stop])
        ends.append(ranges)
    return ends


def part_message(part: hs.export.PartScene) -> tuple[dict[str, Any], list[bytes]]:
    """The `part` message and its frames. `loft_triangles` holds the triangles of the loft,
    then each quad `(a, b, c, d)` as `(a, b, c)` and `(a, c, d)`, with the winding of the quad.
    `outline_points` holds the outline of each station one after the other; outline `j` is the
    rows `outline_starts[j]` to `outline_starts[j + 1]`. A pod has no `lattice_corners`. The
    hash is the SHA-256 of the frames, 16 hex digits."""
    quads = np.asarray(part.loft_quads).reshape(-1, 4)
    triangles = np.concatenate([np.asarray(part.loft_tris).reshape(-1, 3),
                                np.stack([quads[:, [0, 1, 2]], quads[:, [0, 2, 3]]],
                                         axis=1).reshape(-1, 3)])
    arrays: dict[str, NDArray[Any]] = {"loft_points": _f4(part.loft_points),
                                       "loft_triangles": _u4(triangles),
                                       "loft_station": _u4(part.loft_station)}
    if part.lattice_corners is not None:
        arrays["lattice_corners"] = _f4(part.lattice_corners)
    sizes = [len(outline) for outline in part.outlines]
    arrays["outline_points"] = _f4(np.concatenate(part.outlines) if sizes
                                   else np.zeros((0, 3)))
    arrays["outline_starts"] = _u4(np.concatenate([[0], np.cumsum(sizes, dtype=np.int64)]))
    frames = frames_of(arrays)
    digest = hashlib.sha256()
    for frame in frames:
        digest.update(frame)
    return ({"type": "part", "name": part.name, "hash": digest.hexdigest()[:16],
             "arrays": listed(arrays)}, frames)


def listed(arrays: Mapping[str, NDArray[Any]]) -> list[dict[str, Any]]:
    """The `arrays` field of a message: `name`, `dtype` (`f4` or `u4`) and `shape`, in the
    order of the frames."""
    return [{"name": name, "dtype": f"{array.dtype.kind}{array.dtype.itemsize}",
             "shape": list(array.shape)} for name, array in arrays.items()]


def frames_of(arrays: Mapping[str, NDArray[Any]]) -> list[bytes]:
    """The binary frame of each array: its raw little-endian bytes in C order."""
    return [np.ascontiguousarray(array, dtype=array.dtype.newbyteorder("<")).tobytes()
            for array in arrays.values()]


def _f4(values: Any) -> NDArray[np.float32]:
    return np.ascontiguousarray(values, dtype="<f4")


def _u4(values: Any) -> NDArray[np.uint32]:
    array = np.asarray(values)
    if array.size and (array.min() < 0 or array.max() >= 2**32):
        raise ValueError(f"an index array has values out of uint32: {array.min()} to "
                         f"{array.max()}")
    return np.ascontiguousarray(array, dtype="<u4")


# Small helpers


def number(value: Any) -> float | None:
    """A finite number as a float; None for None, NaN and infinity."""
    if value is None:
        return None
    result = float(value)
    return result if math.isfinite(result) else None


def vector(values: Any) -> list[float | None]:
    """The numbers of an array or a tuple (`number` of each)."""
    return [number(value) for value in np.asarray(values, dtype=float).reshape(-1)]


def relative(path: str | Path, folder: Path) -> str:
    """The path from `folder`, with `/`."""
    return Path(os.path.relpath(path, folder)).as_posix()


def written(value: Any) -> str | None:
    """A value of the text as text: a number as Python writes it, a bool as YAML writes it."""
    if value is None:
        return None
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, float):
        return repr(value)
    return str(value)


def _named(data: Mapping[str, Any], key: str) -> dict[str, Any]:
    value = data.get(key)
    return value if isinstance(value, dict) else {}


def _value_at(data: Any, path: tuple[Any, ...]) -> Any:
    node = data
    for step in path:
        if isinstance(node, dict):
            node = node.get(step)
        elif isinstance(node, list) and isinstance(step, int) and 0 <= step < len(node):
            node = node[step]
        else:
            return None
    return node
