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
- `tree`: the tree of the tab (`tree.piece_tree`), each id after `piece_prefix(use)`. The node
  of the group Values has the id of the thing of the values.
- `things`: each thing of the piece by its id (`craft.piece_id`), in the form of the things of
  the craft (`craft.thing_of`) with no `keys` (the keys as written are the keys of the thing
  of the craft `in_craft[0]`), with `names` (its final names, in the order of the copies) and
  `in_craft` (the ids of the things of the craft, in the same order). The thing of the values
  `piece.<use>.top.values` has `keys`: a row for each value of the piece (`piece_values`) with
  `key`, `text`, `origin`, `result`, `file`, `line` and `replaces`; its `file` is the piece
  file when the piece writes a `values` key, else None; `names` is empty; `in_craft` is
  `["top.values"]` when the top file has a `values` thing (`top_keys`), else `[]`.
- `marks`: for each node where another copy has a worse mark than the copy as written:
  `{mark, worse}` (`with_checks`). The mark of the copy as written is on the node.

No rule of the core is here. With a craft, the things of a piece, their written names and
their final names come from `Placement.written`, and the kind of each from the key that makes
it (`hs.craft.Made`); with no craft, from the names of the text pass (`Made.piece`,
`Made.key`). The values come from `hs.craft.piece_values`. With no craft the tree and the
things come from the text: no number, and no `Values` (`piece_values` needs a built craft).

The copy as written is the first of the final names of a written name: `Placement.written`
gives them "in the order of `copies`", `copies` is `("stbd", "port")`, and `place.Copy` says
that `stbd` is "the copy as written of a mirrored piece" (with no mirror there is one copy).
With no craft the text pass gives the names in the same order (`made_by` goes through
`Piece.copies`).
"""

from __future__ import annotations

from collections.abc import Sequence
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
    first). A node has `worse` when another copy has a mark that is worse in the order of
    `tree.worst`, but a copy as written with no mark has a worse copy only for a fault."""
    out = []
    for piece in found:
        copies = piece["placement"]["copies"] or []
        on: list[dict[str, str]] = []
        for key, thing in piece["things"].items():
            for k, name in enumerate(thing["in_craft"] if thing["names"] else ()):
                while len(on) <= k:
                    on.append({})
                on[k][name] = key
        trees = []
        for k in range(max(1, len(on))):
            by_name = on[k] if on else {}
            of_copy = [{**row, "thing": by_name[row["thing"]]} if row["thing"] is not None
                       else row for row in rows
                       if row["thing"] is None or row["thing"] in by_name]
            trees.append(tree_with_checks(piece["tree"], of_copy, piece_prefix(piece["use"])))
        marks: dict[str, dict[str, Any]] = {}
        others = [{each["id"]: each["mark"] for each in walk(tree)} for tree in trees[1:]]
        for each in walk(trees[0]):
            mark = each["mark"]
            worse = None
            for k, other in enumerate(others, start=1):
                theirs = other.get(each["id"])
                if theirs is None or theirs == mark or worst([mark, theirs]) != theirs:
                    continue
                if mark is None and theirs != "fault":
                    continue
                if worse is None or worst([worse["mark"], theirs]) != worse["mark"]:
                    worse = {"copy": copies[k] if k < len(copies) else None, "mark": theirs}
            if worse is not None:
                marks[each["id"]] = {"mark": mark, "worse": worse}
        out.append({**piece, "tree": trees[0], "marks": marks})
    return out


def _piece(text: hs.craft.Text, craft: hs.craft.Craft | None, failure: hs.HsError | None,
           names: Names, needs: hs.NeedsKept | None, use: str) -> dict[str, Any]:
    folder = text.top.parent
    description = text.pieces[use]
    placement = None if craft is None else craft.placements[use]
    finals, frame_finals = _finals(names, use, placement)
    kinds = listed(text, names)
    # the things of the copy as written (the first final name: module docstring)
    things = {final[0]: Listed(written_name, piece_id(use, written_name),
                               kinds[final[0]].kind, kinds[final[0]].made)
              for written_name, final in finals.items()}
    frames = {final[0]: Listed(written_name, piece_id(use, frame_id(written_name)), "frame",
                               names.frames[final[0]])
              for written_name, final in frame_finals.items()}
    values = None if craft is None else hs.craft.piece_values(craft, use)
    values_id = piece_id(use, top_id("values")) if values else None
    nodes = piece_tree(text, craft, failure, needs, use, things, frames,
                       None if placement is None else placement.frame, values, values_id)
    found: dict[str, dict[str, Any]] = {}
    for each, final in [*((each, finals) for each in things.values()),
                        *((each, frame_finals) for each in frames.values())]:
        made = each.made
        found[each.thing] = {
            **thing_of(text, made.kind, made.key, made.file, use, None),
            "names": final[each.name],
            "in_craft": [thing_id(made.kind, name) for name in final[each.name]]}
    if values_id is not None and values:  # a thing when the group Values has a row
        writes = ("values",) in description.origins
        found[values_id] = {
            **thing_of(text, "values", ("values",), description.top if writes else None, use,
                       None),
            "keys": _values(text, use, values), "names": [],
            "in_craft": [top_id("values")] if "values" in top_keys(text, names) else []}
    return {"use": use, "file": relative(description.top, folder),
            "files": [relative(path, folder) for path in piece_files(text, use)
                      if path.suffix.lower() in KINDS],
            "placement": _placement(text, use, placement),
            "tree": prefixed(nodes, piece_prefix(use)), "things": found, "marks": {}}


def _finals(names: Names, use: str, placement: hs.craft.Placement | None,
            ) -> tuple[dict[str, list[str]], dict[str, list[str]]]:
    """The final names of each written name of the piece `use`, in the order of the copies:
    of its parts, servos and shafts, and of its frames (a frame and a servo can have one
    written name). With a craft, those of `Placement.written` (one source); with no craft,
    those of the text pass (`Made.piece`, `Made.key`), in their order."""
    if placement is not None:
        written_finals = {key: list(final) for key, final in placement.written.items()}
    else:
        written_finals = {}
        for made_names in (names.vessel, names.frames):
            for name, made in made_names.items():
                if made.piece == use:
                    final = written_finals.setdefault(str(made.key[1]), [])
                    if name not in final:
                        final.append(name)
    return ({key: final for key, final in written_finals.items() if final[0] in names.vessel},
            {key: final for key, final in written_finals.items() if final[0] in names.frames})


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
