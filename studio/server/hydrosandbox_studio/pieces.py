"""The pieces of the `craft` message (protocol 4): for each `use` entry of the craft, in the
order of `use`, the piece as its file writes it, for a tab of the page.

Each piece has `use`, `file`, `files`, `placement`, `tree`, `things` and `marks`:

- `file`: the piece file that the `use` entry names. `files`: the files of the session that
  are of the piece (`tree.piece_files`): its file first, the files that it includes, its tables.
- `placement`: each key of the `use` entry (`file`, `at_m`, `frame`, `mirror`) with its
  `text`, `origin`, `result`, and the `file` and `line` that hold it (both None for a
  default); `offset_m` and `copies` (`hs.craft.Placement`). A result comes from the built
  craft: `at_m` gives the offset, `frame` the final name of the frame that carries the copy as
  written, `file` the piece file. With no craft each result is None.
- `tree`: the tree of the tab (`tree.piece_tree`), each id after `piece/<use>/`.
- `things`: each thing of the piece by its id (`craft.piece_id`), in the form of the things
  of the craft (`craft.thing_of`), with `names` (its final names, in the order of the copies)
  and `in_craft` (the ids of the things of the craft, in the same order). The thing
  `piece.<use>.top.values` has a row in `keys` for each value of the piece (`piece_values`):
  `key`, `text`, `origin`, `result`, `file`, `line` and `replaces`.
- `marks`: for each node that has a mark in a copy, the mark of the copy as written (`mark`)
  and `worse`: `{copy, mark}` when another copy has a worse mark, else None (`with_checks`).

No rule of the core is here. Which things belong to a piece and their written names come
from the keys that make the final names (`hs.craft.Made`: its `piece`, its `key`), their
final names from `Craft.placements` (with no craft: from the names of the text pass, in their
order), the values from `hs.craft.piece_values`. With no craft the tree and the things come
from the text: no number, and no `Values` (`piece_values` needs a built craft).
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

import hydrosandbox as hs
from hydrosandbox_studio.craft import (
    Names,
    default_text,
    frame_id,
    piece_id,
    piece_prefix,
    thing_id,
    thing_of,
    top_id,
    top_keys,
)
from hydrosandbox_studio.tree import (
    Listed,
    listed,
    piece_files,
    piece_tree,
    prefixed,
    walk,
    worst,
)
from hydrosandbox_studio.tree import with_checks as tree_with_checks
from hydrosandbox_studio.values import KINDS, number, relative, value_at, vector, written

PLACEMENT_KEYS = ("file", "at_m", "frame", "mirror")
"""The keys of a `use` entry, in the order of `placement`."""


def pieces(text: hs.craft.Text, craft: hs.craft.Craft | None, failure: hs.HsError | None,
           names: Names | None, needs: hs.NeedsKept | None,
           rows: Sequence[dict[str, Any]]) -> list[dict[str, Any]]:
    """The pieces of the `craft` message (module docstring), in the order of `use`, with the
    marks of the rows `rows` of `checks`. `[]` with no names (the top file or one of its
    includes is not a correct craft file) and for a craft with no piece."""
    if names is None:
        return []
    made = [_piece(text, craft, failure, names, needs, use) for use in text.pieces]
    return with_checks(made, rows)


def with_checks(found: Sequence[dict[str, Any]],
                rows: Sequence[dict[str, Any]]) -> list[dict[str, Any]]:
    """A copy of the pieces `found` with the trees and the marks made again from the rows
    `rows` of `checks` (`tree.with_checks`). The rows of copy `k` are those on the `k`-th
    thing of the craft of each thing of the piece (`in_craft`), each on the thing of the piece;
    the rows on no thing are in each copy. The tree has the marks of the copy as written (the
    first). `worse` is the worst mark of the other copies, when it is worse (`tree.worst`)."""
    out = []
    for piece in found:
        prefix = piece_prefix(piece["use"])
        copies = piece["placement"]["copies"] or []
        on: list[dict[str, str]] = []
        for id, thing in piece["things"].items():
            for k, name in enumerate(thing["in_craft"] if thing["names"] else ()):
                while len(on) <= k:
                    on.append({})
                on[k][name] = id
        trees = []
        for k in range(max(1, len(on))):
            by_name = on[k] if on else {}
            of_copy = [{**row, "thing": by_name[row["thing"]]} if row["thing"] is not None
                       else row for row in rows
                       if row["thing"] is None or row["thing"] in by_name]
            trees.append(tree_with_checks(piece["tree"], of_copy, prefix))
        marks: dict[str, dict[str, Any]] = {}
        others = [{each["id"]: each["mark"] for each in walk(tree)} for tree in trees[1:]]
        for each in walk(trees[0]):
            mark = each["mark"]
            worse = None
            for k, other in enumerate(others, start=1):
                theirs = other.get(each["id"])
                if theirs != mark and worst([mark, theirs]) == theirs and (
                        worse is None or worst([worse["mark"], theirs]) != worse["mark"]):
                    worse = {"copy": copies[k] if k < len(copies) else None, "mark": theirs}
            if mark is not None or worse is not None:
                marks[each["id"]] = {"mark": mark, "worse": worse}
        out.append({**piece, "tree": trees[0], "marks": marks})
    return out


def _piece(text: hs.craft.Text, craft: hs.craft.Craft | None, failure: hs.HsError | None,
           names: Names, needs: hs.NeedsKept | None, use: str) -> dict[str, Any]:
    folder = text.top.parent
    placement = None if craft is None else craft.placements[use]
    finals = _finals(names.vessel, use, placement)
    frame_finals = _finals(names.frames, use, placement)
    # the things of the copy as written (the first of the copies), by final name
    things: dict[str, Listed] = {}
    for name, each in listed(text, names).items():
        written_name = str(each.made.key[1]) if each.made.piece == use else None
        if written_name is not None and finals[written_name][0] == name:
            things[name] = Listed(written_name, piece_id(use, written_name), each.kind,
                                  each.made)
    frames = {name: Listed(str(made.key[1]), piece_id(use, frame_id(str(made.key[1]))),
                           "frame", made)
              for name, made in names.frames.items()
              if made.piece == use and frame_finals[str(made.key[1])][0] == name}
    values = None if craft is None else hs.craft.piece_values(craft, use)
    nodes = piece_tree(text, craft, failure, needs, use, things, frames,
                       None if placement is None else placement.frame, values)
    found: dict[str, dict[str, Any]] = {}
    for each, final in [*((each, finals) for each in things.values()),
                        *((each, frame_finals) for each in frames.values())]:
        made = each.made
        found[each.thing] = {
            **thing_of(text, made.kind, made.key, made.file, use, None),
            "names": final[each.name],
            "in_craft": [thing_id(made.kind, name) for name in final[each.name]]}
    if values:  # a thing when the group Values has a row
        description = text.pieces[use]
        found[piece_id(use, top_id("values"))] = {
            **thing_of(text, "values", ("values",), description.top, use, None),
            "keys": _values(text, use, values), "names": [],
            "in_craft": [top_id("values")] if "values" in top_keys(text, names) else []}
    return {"use": use, "file": relative(text.pieces[use].top, folder),
            "files": [relative(path, folder) for path in piece_files(text, use)
                      if path.suffix.lower() in KINDS],
            "placement": _placement(text, use, placement),
            "tree": prefixed(nodes, piece_prefix(use)), "things": found, "marks": {}}


def _finals(made_names: Mapping[str, hs.craft.Made], use: str,
            placement: hs.craft.Placement | None) -> dict[str, list[str]]:
    """The final names of each written name of the piece `use` among `made_names` (the names of
    the vessel or of the frames): those of `Placement.written` (in the order of the copies);
    with no craft those of the text pass, in their order."""
    found: dict[str, list[str]] = {}
    for name, made in made_names.items():
        if made.piece == use:
            found.setdefault(str(made.key[1]), []).append(name)
    if placement is None:
        return found
    return {written_name: list(placement.written[written_name]) for written_name in found}


def _placement(text: hs.craft.Text, use: str,
               placement: hs.craft.Placement | None) -> dict[str, Any]:
    """The keys of the `use` entry `use` (module docstring), as the text pass gives them
    (`Description.origins`, `Text.origin_of`), with the results of `placement` (None: no
    craft)."""
    folder = text.top.parent
    results: dict[str, Any] = dict.fromkeys(PLACEMENT_KEYS)
    if placement is not None:
        results = {"file": relative(placement.file, folder),
                   "at_m": vector(placement.offset_m), "frame": placement.frame,
                   "mirror": placement.mirror}
    out: dict[str, Any] = {}
    description = text.description
    for key in PLACEMENT_KEYS:
        path = ("use", use, key)
        raw = value_at(description.data, path)
        if path not in description.origins:
            try:
                shown = default_text(text.origin_of(path), path, description.data)
            except KeyError:  # no default
                shown = None
            out[key] = {"text": shown, "origin": "default", "result": results[key],
                        "file": None, "line": None}
            continue
        if isinstance(raw, list):
            items = [(*path, index) for index in range(len(raw))]
            kinds = {_origin(text, item) for item in items}
            shown = "[" + ", ".join(str(written(item)) for item in raw) + "]"
            kind = "formula" if "formula" in kinds else "typed"
        else:
            shown, kind = written(raw), _origin(text, path)
        origin = description.origin(path)
        out[key] = {"text": shown, "origin": kind, "result": results[key],
                    "file": relative(origin.file, folder), "line": origin.line}
    out["offset_m"] = None if placement is None else vector(placement.offset_m)
    out["copies"] = None if placement is None else list(placement.copies)
    return out


def _origin(text: hs.craft.Text, path: tuple[Any, ...]) -> str:
    """The kind of the origin of the value at `path` of the top file (`Text.origin_of`);
    `typed` for a value that has none."""
    try:
        return text.origin_of(path).kind
    except KeyError:
        return "typed"


def _values(text: hs.craft.Text, use: str, values: Sequence[str]) -> list[dict[str, Any]]:
    """A row for each value `values` of the piece `use`: the value in effect (of the merged
    values of the craft: `text`, `origin`, `result`, the `file` and the `line` that hold it),
    and `replaces`: the text that the piece wrote, when a later file replaced it (an
    `Override` of `Description.overrides` whose loser is the value of the piece), else None."""
    folder = text.top.parent
    merged = text.description
    own = text.pieces[use]
    rows = []
    for name in values:
        path = ("values", name)
        origin = merged.origin(path)
        try:
            found: hs.craft.ValueOrigin | None = text.origin_of(path)
        except KeyError:
            found = None
        replaced = path in own.origins and any(
            override.path == path and override.loser == own.origin(path)
            for override in merged.overrides)
        rows.append({"key": name, "text": written(value_at(merged.data, path)),
                     "origin": "typed" if found is None else found.kind,
                     "result": None if found is None else number(found.result),
                     "file": relative(origin.file, folder), "line": origin.line,
                     "replaces": written(value_at(own.data, path)) if replaced else None})
    return rows
