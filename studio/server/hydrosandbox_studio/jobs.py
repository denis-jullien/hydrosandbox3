"""The jobs of a picture: what the session gives to the worker, and what it makes of the
results. Plain functions, no session state.

- `planned(picture, base)`: the jobs of a picture, in order: a `load` job when the load waits
  for a kept cut; else one `reference` job for each reference (order of the file), then one
  `measure` job for each key of `Craft.waiting` (the two copies of a mirrored piece share one
  key, so they share one job). Each with its name for a person and the things it works on.
- `kept_message`: the `reference` message of a reference that the store has already, with no
  job; `kept_reference`: the same after a job, by the key of the job.
- `measured`: the craft with its measures and its `craft` message.
- `final_craft`: the `craft` message when the jobs of a picture ended and a measure or the
  load did not end `done`: each row and each node with a final state (none waits).
"""

from __future__ import annotations

import copy
import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import hydrosandbox as hs
from hydrosandbox.craft.steps import Waiting
from hydrosandbox_studio import pieces
from hydrosandbox_studio.craft import WAITING_GATE, marked, piece_prefix
from hydrosandbox_studio.messages import craft_message
from hydrosandbox_studio.picture import Picture
from hydrosandbox_studio.scene import reference_error, reference_message
from hydrosandbox_studio.tree import NEEDS_NOTE, find, with_checks

NO_CUT_NOTE = ("the craft has no cut of its STEP solids: the job 'build the CAD parts' did not "
               "give it")
"""The note of Mesh when the `load` job did not give the cut."""


@dataclass
class Job:
    """A job of the session: its kind, what it works on (the name of a reference, the key of a
    measure), the generation of its picture and its last `job` message (no `t_s`)."""

    kind: str
    what: str
    generation: int
    message: dict[str, Any]


@dataclass(frozen=True)
class Planned:
    """A job to submit: its kind, what it works on (as `Job.what`), its name for a person, the
    document of its step, and `things`: the keys of the things that it works on (the field
    `thing` of the `job` message is the first; for a mirrored pair, the starboard copy first)."""

    kind: str
    what: str
    name: str
    document: dict[str, Any]
    things: tuple[str, ...] = ()


def planned(picture: Picture, base: dict[str, Any]) -> list[Planned]:
    """The jobs of `picture` (module docstring). `base` has `top`, `texts` and `folder` (the
    kept folder), as the steps of the worker take them."""
    if picture.needs is not None:
        return [Planned("load", "", "build the CAD parts", base)]
    built = picture.built
    if built is None:
        return []
    listed = [Planned("reference", spec.name, f"read the reference {spec.name}",
                      {**base, "name": spec.name, "budget": hs.reference.BUDGET},
                      (f"references.{spec.name}",))
              for spec in built.references]
    parts: dict[str, list[str]] = {}
    documents: dict[str, dict[str, Any]] = {}
    for waiting in built.waiting:
        parts.setdefault(waiting.key, []).append(waiting.part)
        documents.setdefault(waiting.key, {
            "kind": waiting.kind, "key": waiting.key, "folder": base["folder"],
            "job": json.loads(json.dumps(dict(waiting.job)))})
    for key, names in parts.items():
        listed.append(Planned("measure", key,
                              f"measure {' and '.join(names)} against "
                              f"{'its' if len(names) == 1 else 'their'} source",
                              documents[key], tuple(names)))
    return listed


def kept_message(spec: hs.reference.ReferenceSpec, budget: int, kept: Path,
                 folder: Path) -> tuple[dict[str, Any], list[bytes]] | None:
    """The `reference` message of the reference `spec` when the store of `kept` has its read
    with `budget` (`hs.reference.key` reads the bytes of the file for its SHA-256; no other
    read); None when it does not, or when the key cannot be made (the job then gives the
    error)."""
    try:
        key = hs.reference.key(spec, budget)
    except (OSError, hs.HsError):
        return None
    found = hs.reference.kept(spec.name, key, hs.store.Store(kept))
    return None if found is None else reference_message(spec, found, folder)


def kept_reference(spec: hs.reference.ReferenceSpec, key: str, kept: Path,
                   folder: Path) -> tuple[dict[str, Any], list[bytes]]:
    """The `reference` message of the reference that a job put in the store of `kept` under
    `key` (no read of the file)."""
    found = hs.reference.kept(spec.name, key, hs.store.Store(kept))
    if found is None:
        return reference_error(spec, {"kind": "InternalError", "message": "the store has no "
                                      "result of the job of this reference"}, folder), []
    return reference_message(spec, found, folder)


def measured(craft: hs.craft.Craft, generation: int,
             kept: Path) -> tuple[hs.craft.Craft, dict[str, Any]]:
    """The craft with its measures (`hs.craft.measure`, from the store of `kept`) and its
    `craft` message with the mesh report of the measured craft. Call it only when each
    measure is in the store: the core measures a missing one in the calling process."""
    done = hs.craft.measure(craft, hs.store.Store(kept))
    plan = hs.export.display_plan(done.vessel) if done.plan is None else done.plan
    report = hs.mesh_unchecked(done.vessel, plan, import_report=done.import_report).report
    return done, craft_message(generation, done.text, done, report, old=False)


@dataclass(frozen=True)
class Outcome:
    """How a job of a picture ended: its kind, what it worked on, its final state and the
    message of its `job` message."""

    kind: str
    what: str
    state: str
    message: str | None


def final_craft(craft: Mapping[str, Any], waiting: Sequence[Waiting],
                outcomes: Sequence[Outcome], failure: str | None = None) -> dict[str, Any]:
    """The `craft` message `craft` with each check that waits made final, from the end of the
    jobs (`outcomes`) of its picture. `waiting` is `Craft.waiting` of the picture. `failure`:
    the message of an error of `hs.craft.measure` after all measures (each row gets it).

    - The row of a part whose measure failed is `error` with the message of its job; stopped,
      `missing` with the word "stopped". The other rows of `source_position` are `missing`:
      the import report needs every measure, and the message names the parts whose measure
      did not end `done`.
    - The row of a load that waits for a kept cut: `error` with the message of the `load` job
      when it failed, or when it was done and the cut is still not kept; `missing` when it was
      stopped. Mesh (of the craft and of each piece) then has the note `NO_CUT_NOTE`.
    - Each row has the mark of its new state (`marked`). The gates of Mesh and all marks of
      the tree and of the trees of the pieces follow the rows (`with_checks`)."""
    out = copy.deepcopy(dict(craft))
    key_of = {item.part: item.key for item in waiting}
    measures = {o.what: o for o in outcomes if o.kind == "measure"}
    parts_of: dict[str, list[str]] = {}
    for item in waiting:
        parts_of.setdefault(item.key, []).append(item.part)
    bad = [part for key, o in measures.items() if o.state != "done"
           for part in parts_of.get(key, [])]
    load = next((o for o in outcomes if o.kind == "load"), None)
    for row in out["checks"]:
        if row["state"] != "waiting":
            continue
        if row["name"] == WAITING_GATE:
            found = measures.get(key_of.get(row["thing"], ""))
            if failure is not None:
                row["state"], row["message"] = "error", failure
            elif found is not None and found.state == "failed":
                row["state"], row["message"] = "error", found.message
            elif found is not None and found.state == "stopped":
                row["state"] = "missing"
                row["message"] = f"stopped: the measure of {row['thing']} was stopped"
            else:
                row["state"] = "missing"
                row["message"] = ("the import report needs every measure, and the measure of "
                                  f"{', '.join(bad) or 'a part'} did not end")
        elif load is None or load.state == "stopped":
            row["state"] = "missing"
            row["message"] = "stopped: the job 'build the CAD parts' was stopped"
        else:
            row["state"] = "error"
            row["message"] = (load.message if load.state == "failed" else
                              "the store has no cut of the STEP solids after the job 'build "
                              "the CAD parts'")
    out["checks"] = marked(out["checks"])
    out["tree"] = with_checks(out["tree"], out["checks"])
    out["pieces"] = pieces.with_checks(out["pieces"], out["checks"])
    # the Mesh of the craft and the Mesh of each piece say the same
    for nodes, prefix in [(out["tree"], ""), *((piece["tree"], piece_prefix(piece["use"]))
                                               for piece in out["pieces"])]:
        mesh = find(nodes, f"{prefix}mesh")
        if mesh is not None and mesh["note"] == NEEDS_NOTE:
            mesh["note"] = NO_CUT_NOTE
    return out
