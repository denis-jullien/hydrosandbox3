"""The messages of the picture (protocol version 4): plain functions from the results of the core
to the documents of the messages and to their array frames. No websocket, no state, and no rule
of geometry: each number comes from the core.

- `craft_message` (here): the text pass and the build, as `tree` (`hydrosandbox_studio.tree`),
  `things`, `places`, `checks` and `errors` (`hydrosandbox_studio.craft`), and `pieces`
  (`hydrosandbox_studio.pieces`).
- `scene_message` and `part_message` (`hydrosandbox_studio.scene`): the records of the picture
  and the arrays of each part.

A path in a message is relative to the folder of the top file, with `/`. A number that is NaN
or infinite is sent as null (JSON has no NaN; `hydrosandbox_studio.values`).
"""

from __future__ import annotations

from typing import Any

import hydrosandbox as hs
from hydrosandbox_studio.craft import Names, checks, errors, names_of, places, things
from hydrosandbox_studio.pieces import pieces
from hydrosandbox_studio.tree import error_groups, tree


def craft_message(generation: int, text: hs.craft.Text, craft: hs.craft.Craft | None,
                  report: hs.GateReport | None, old: bool,
                  failure: hs.HsError | None = None,
                  names: Names | None = None,
                  needs: hs.NeedsKept | None = None) -> dict[str, Any]:
    """The `craft` message. `craft` is None when the craft does not build; `report` is the
    report of its mesh (None with no mesh). `failure` is the error of the build (craft None)
    or of the mesh (craft given), when the text is good. `names`: the final names (None: those
    of `craft`); with no craft, those of the text pass give the things and the tree. `old`:
    this text has an error and the last good picture stays on the page. Each error has its
    `group` (`hydrosandbox_studio.tree.error_groups`: the id of its group of the tree, or None
    for an error of no one group). `needs`: the load
    stopped for a kept cut that is not there yet (craft None): not an error, one check that
    waits for its job. `pieces`: each piece as its file writes it, with the marks of the
    rows of `checks` (`hydrosandbox_studio.pieces`)."""
    names = names_of(craft) if names is None else names
    rows = checks(craft, report, needs)
    listed = [{**error, "group": group}
              for error, group in zip(errors(text, failure), error_groups(text, craft, failure),
                                      strict=True)]
    return {"type": "craft", "generation": generation,
            "vessel": None if craft is None else {"name": craft.vessel.name,
                                                  "id": craft.vessel.id},
            "old": old, "errors": listed,
            "tree": tree(text, craft, report, failure, names, needs),
            "things": things(text, names), "places": places(text), "checks": rows,
            "pieces": pieces(text, craft, failure, names, needs, rows)}
