"""The command `hs status <path> [--kept FOLDER] [--json]`: the kept results of a craft, each
current or out of date with the ids that changed (`hs.status`)."""

from __future__ import annotations

import argparse
import dataclasses
from typing import Any

from hydrosandbox._version import code_id
from hydrosandbox.cli.kept import kept_folder, say_kept
from hydrosandbox.cli.output import SUCCESS, emit
from hydrosandbox.cli.target import head_line, load_target, solve_of
from hydrosandbox.project.status import status
from hydrosandbox.store import Store

HELP = ("list the kept results of the craft in the store of --kept, each current or out of date "
        "with the ids that changed. A mesh is kept in the memory of one process only: this "
        "command lists no mesh. When the solve takes the kept drag tables and a kept result "
        "reads them, the command makes the mesh: a solid part with no kept cuts is cut from its "
        "STEP file (this can take a minute), and the cuts are kept in --kept. The platform of "
        "the engine warp is that of the GPU cuda:0: a result made on another GPU model shows "
        "out of date (platform)")
"""The help text of `hs status`."""

KEPT = "the folder of the kept results (with --no-kept there is no store, and nothing to list)"
"""The help text of `--kept` of `hs status`."""

NO_STORE = ("there is no store: --no-kept keeps no result from one command to the next; "
            "leave it out, or give --kept FOLDER")
"""The text of `hs status` with `--no-kept`."""

NO_FOLDER = "the folder {folder} does not exist: no result is kept there"
"""The text of `hs status` with a `--kept` folder that does not exist (it makes no folder)."""

NO_DEFAULT_FOLDER = ("the default folder {folder} does not exist yet: the first kept result makes "
                     "it")
"""The text of `hs status` with the default folder when it does not exist yet."""

NOT_FOLDER = "{folder} is not a folder: no result is kept there"
"""The text of `hs status` with a `--kept` path that exists and is not a folder (a file)."""


def run_status(args: argparse.Namespace) -> int:
    target = load_target(args.path)
    solve = solve_of(target, "status")
    head: dict[str, Any] = {"path": str(target.path), "target": target.kind,
                            "set": target.set_name}
    first = head_line(target)
    kept = kept_folder(args)
    say_kept(kept)
    if kept is None or not kept.is_dir():
        # No store, a folder that does not exist or a path that is not a folder: nothing to
        # list, and no folder is made. The JSON form has the keys of a status with no line
        # (`Status.document`).
        message = (NO_STORE if kept is None else
                   NOT_FOLDER.format(folder=kept) if kept.exists() else
                   NO_DEFAULT_FOLDER.format(folder=kept) if args.kept is None else
                   NO_FOLDER.format(folder=kept))
        if args.json:
            emit({**head, "craft": target.craft.name,
                  "store": None if kept is None else str(kept), "lines": [],
                  "tables_missing": [], "code": code_id(), "no_device": None,
                  "message": message})
        else:
            print(f"{first}\n{message}")
        return SUCCESS
    made = status(target.craft, solve, store=Store(kept))
    made = dataclasses.replace(made, store=str(kept))  # the folder as the person gave it
    if args.json:
        emit({**head, **made.document()})
    else:
        print(f"{first}\n{made.text()}")
    return SUCCESS
