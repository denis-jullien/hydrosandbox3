"""The jobs of a picture: what the session gives to the worker, and what it makes of the
results. Plain functions, no session state.

- `planned(picture, base)`: the jobs of a picture, in order: a `load` job when the load waits
  for a kept cut; else one `reference` job for each reference (order of the file), then one
  `measure` job for each key of `Craft.waiting` (the two copies of a mirrored piece share one
  key, so they share one job). Each with its name for a person.
- `kept_reference`: the `reference` message of a reference that a job kept.
- `measured`: the craft with its measures and its `craft` message.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import hydrosandbox as hs
from hydrosandbox.reference import reader
from hydrosandbox_studio.messages import craft_message
from hydrosandbox_studio.picture import Picture
from hydrosandbox_studio.scene import reference_error, reference_message


@dataclass
class Job:
    """A job of the session: its kind, what it works on (the name of a reference, the key of a
    measure) and its last `job` message (no `t_s`)."""

    kind: str
    what: str
    message: dict[str, Any]


@dataclass(frozen=True)
class Planned:
    """A job to submit: its kind, what it works on (as `Job.what`), its name for a person and
    the document of its step."""

    kind: str
    what: str
    name: str
    document: dict[str, Any]


def planned(picture: Picture, base: dict[str, Any]) -> list[Planned]:
    """The jobs of `picture` (module docstring). `base` has `top`, `texts` and `folder` (the
    kept folder), as the steps of the worker take them."""
    if picture.needs is not None:
        return [Planned("load", "", "build the CAD parts", base)]
    built = picture.built
    if built is None:
        return []
    listed = [Planned("reference", spec.name, f"read the reference {spec.name}",
                      {**base, "name": spec.name, "budget": reader.BUDGET})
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
                              documents[key]))
    return listed


def kept_reference(spec: hs.reference.ReferenceSpec, key: str, kept: Path,
                   folder: Path) -> tuple[dict[str, Any], list[bytes]]:
    """The `reference` message of the reference that a job put in the store of `kept` under
    `key` (a `get`, no read of the file)."""
    found = hs.store.Store(kept).get(reader.KIND, key)
    if found is None:
        return reference_error(spec, {"kind": "InternalError", "message": "the store has no "
                                      "result of the job of this reference"}, folder), []
    made = reader._reference(spec.name, found.arrays, found.record, key)  # pyright: ignore[reportPrivateUsage]
    return reference_message(spec, made, folder)


def measured(craft: hs.craft.Craft, generation: int,
             kept: Path) -> tuple[hs.craft.Craft, dict[str, Any]]:
    """The craft with its measures (`hs.craft.measure`, from the store of `kept`) and its
    `craft` message with the mesh report of the measured craft."""
    done = hs.craft.measure(craft, hs.store.Store(kept))
    plan = hs.export.display_plan(done.vessel) if done.plan is None else done.plan
    report = hs.mesh_unchecked(done.vessel, plan, import_report=done.import_report).report
    return done, craft_message(generation, done.text, done, report, old=False)
