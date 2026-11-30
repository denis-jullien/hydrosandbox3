"""The things, the places, the checks and the errors of a craft, for the `craft` message.

A thing has the final name of the vessel (a part, a servo, a shaft); a key of the top file
that is a thing is `top.<key>` (`top.values`, `top.body`); a frame is `frames.<name>` and a
reference `references.<name>`, because a frame can have the name of a servo (`rake_stbd`) and
a part the name `values`. A name of the core has no dot, so no id is the name of a part. The
things come from the final names (`Names`): of the built craft, or of the text pass when the
craft does not build, so that the page keeps its selection. A path is relative to the folder
of the top file, with `/`.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import hydrosandbox as hs
from hydrosandbox.craft.keys import defaults_under, key_at
from hydrosandbox_studio.values import descriptions, named, number, relative, value_at, written

WAITING_GATE = "source_position"
"""The gate that a measure that waits completes (`Craft.waiting`)."""
NEEDS_MESSAGE = ("the parts cut from a STEP solid wait for the job 'build the CAD parts': the "
                 "store has no cut of them yet")
"""The message of the check of a craft that waits for a kept cut (`hs.NeedsKept`)."""


@dataclass(frozen=True)
class Names:
    """The key that makes each final name (`hs.craft.Made`): `vessel` for the parts, the servos
    and the shafts, `frames` for the frames. `Craft.names` and `Craft.frame_names` of a built
    craft (`names_of`), or `made_by` of the text pass when the craft does not build."""

    vessel: Mapping[str, hs.craft.Made]
    frames: Mapping[str, hs.craft.Made]


def names_of(craft: hs.craft.Craft | None) -> Names | None:
    """The final names of a built craft; None for no craft."""
    return None if craft is None else Names(craft.names, craft.frame_names)


def errors(text: hs.craft.Text, failure: hs.HsError | None = None) -> list[dict[str, Any]]:
    """The errors of the text (all of them), else the errors of `failure`: each with `kind`,
    `message`, `file`, `line`, `column` and `path`."""
    folder = text.top.parent
    return [{"kind": entry.get("kind"), "message": entry.get("message"),
             "file": None if entry.get("file") is None else relative(entry["file"], folder),
             "line": entry.get("line"), "column": entry.get("column"),
             "path": list(entry.get("path") or [])} for entry in entries(text, failure)]


def entries(text: hs.craft.Text, failure: hs.HsError | None) -> list[dict[str, Any]]:
    """The error entries as the core gives them (`Text.errors`, else those of `failure`), with
    absolute files: `errors` makes them relative, `tree` finds their groups."""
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


TOP_KEYS = ("values", "body")
"""The keys of the top file that are a thing, each with the id `top.<key>` and the kind
`<key>`: the values and the rigid body."""


def top_keys(text: hs.craft.Text, names: Names | None) -> list[str]:
    """The keys of `TOP_KEYS` that are a thing: those that the text gives as a map that is not
    empty. No key with no names (as `things`). The tree takes the row of the body from this
    list too, so that a row and its thing agree."""
    if names is None:
        return []
    return [key for key in TOP_KEYS if named(text.description.data, key)]


def things(text: hs.craft.Text, names: Names | None) -> dict[str, dict[str, Any]]:
    """Each thing by its id (module docstring): `kind`, `file`, `key`, `piece`, `copy`, `note`
    and `keys`. The keys of the top file that are a thing come first (`top_keys`); the
    references of the top file come after the frames. `{}` with no names (the top file or one
    of its includes is not a correct craft file)."""
    if names is None:
        return {}
    found = {}
    for top in top_keys(text, names):
        key = (top,)
        found[f"top.{top}"] = _thing(text, top, key, Path(text.description.origin(key).file),
                                     None, None)
    found.update({name: _thing(text, made.kind, made.key, made.file, made.piece, made.copy)
                  for name, made in names.vessel.items()})
    for name, made in names.frames.items():
        found[f"frames.{name}"] = _thing(text, "frame", made.key, made.file, made.piece,
                                         made.copy)
    for name in named(text.description.data, "references"):
        key = ("references", name)
        found[f"references.{name}"] = _thing(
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
            shown = written(value_at(description.data, path))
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
            for piece, description in descriptions(text)
            for path, span in description.spans.items()]


MARK_OF_STATE = {"error": "fault", "waiting": "busy", "missing": "unchecked", "good": "checked"}
"""The mark of a state of a row of `checks`. The tree takes it, and each row of `checks` has
it (`marked`): the page reads the mark and has no copy of this table."""


def marked(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The rows `rows` of `checks`, each with the `mark` of its state (`MARK_OF_STATE`). Each
    path that makes or changes a row ends with it: `checks` and `jobs.final_craft`."""
    for row in rows:
        row["mark"] = MARK_OF_STATE[row["state"]]
    return rows


def checks(craft: hs.craft.Craft | None, report: hs.GateReport | None,
           needs: hs.NeedsKept | None = None) -> list[dict[str, Any]]:
    """The rows of the checks: each result of the gates of the mesh report, then one row that
    waits for each measure that waits (`Craft.waiting`). A craft that waits for a kept result
    to exist (`needs`, with no craft) has one row that waits for that step. Each row has the
    `mark` of its state (`marked`)."""
    if needs is not None:
        return marked([{"name": str(needs.data.get("kind")), "state": "waiting", "value": None,
                        "limit": None, "thing": None, "message": NEEDS_MESSAGE}])
    rows = [] if report is None else [
        {"name": result.name, "state": "good" if result.passed else "error",
         "value": number(result.value), "limit": result.limit, "thing": result.part,
         "message": result.message} for result in report.results]
    for waiting in () if craft is None else craft.waiting:
        rows.append({"name": WAITING_GATE, "state": "waiting", "value": None, "limit": None,
                     "thing": waiting.part,
                     "message": f"the distance of {waiting.part} to its source waits for its "
                                "measure"})
    return marked(rows)
