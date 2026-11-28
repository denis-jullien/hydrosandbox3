"""The costly steps of a load and their kept results (design 7.7).

Two steps of `hs.craft.load` cost more than a second:

- `gomboc_distance`: the distance of a part from a Gomboc `.foil` file to its source
  (`hydrosandbox.importers.gomboc.surface_deviation`), about 0.9 s for each part. Only a
  measure needs it: the import report and the gate `source_position`.
- `step_cut`: the cut of the parts of one STEP source from their solids, and the distance of
  each foil and strut to the CAD surface (`hydrosandbox.craft.sources.cut_step`), about 24 s for
  the wing of the kitefoil. The craft needs it: it gives the sections of the parts.

A step is a plain function of a job. A job is JSON data: documents
(`hydrosandbox.project.document`), paths as text, numbers. The step reads its source file from
the path in the job, so it can run in another process that has only the job. It gives arrays
and a record (JSON data). `run(kind, job)` runs one step. `load`, `measure` and a worker use
the same functions. `kept` is the one way of the build to get a result: from the store first;
on a miss it runs the step and puts the result in the store, or (`costly="kept"`) gives None.

The key of a job in the store (`hydrosandbox.store.key_of`) changes when an input of the step
changes:

- `gomboc_distance`: the identity of the part (`identity(to_document(part))`, in the axes of
  its file), the SHA-256 of the source file, the place of the source (its `at_m`), the
  incidence, and the other fields of the job (the elements and their places, the span axis,
  the section, the span values, the segments that are measured, the text of the report row).
  The path of the file is not in the key: the bytes are.
- `step_cut`: the identity of the binding before the cut (the unit, the axes map, each part
  with its solid row and its stations; not the path, not the places in the files) and the
  SHA-256 of the STEP file.

An identity rounds each number to 9 significant digits (`hydrosandbox.project.document`).

The hash of a source file: the build reads a `.foil` file and a STEP file from the disk, never
from `texts` (`texts` gives YAML files and tables). So the key holds the SHA-256 of the bytes on
the disk: `hydrosandbox.store.file_hash` for a STEP file; for a `.foil` file the reader makes
the same hash from the bytes it read (`GombocFoil.source`). The step checks it: a source file
that changed after the job was made raises `HsError`. In the process of a load, the step takes
the `.foil` file that the load holds (`read_source`), by its path and SHA-256: the same bytes.

What is kept:

- `gomboc_distance`: no arrays; the record `{"deviation": <PartDeviation document>}`, with the
  place of the part of the job. The build gives the row its final part name, the identity of
  the part of the vessel and its place (`declared_at`).
- `step_cut`: no arrays; the record `{"indexes": {part: solid index}, "parts": {part: Foil,
  Strut or Pod document}, "deviations": {part: PartDeviation document}}`. The build makes the
  binding again from the parts of this load and the indexes, and gives each part and each of
  its sections the place of the part in the files of this load.

This module does no physics: it moves the inputs and the results of two steps.
"""

from __future__ import annotations

import weakref
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from pathlib import Path
from types import MappingProxyType
from typing import Any

import numpy as np
from numpy.typing import NDArray

from hydrosandbox.cad import AxesMap, Binding, LiftingBinding, PodBinding
from hydrosandbox.craft import sources
from hydrosandbox.craft.sources import GombocPart, StepCut, StepSource
from hydrosandbox.definition.parts import Foil, Pod, Strut
from hydrosandbox.errors import HsError
from hydrosandbox.importers.gomboc import (
    GombocFoil,
    GombocPiece,
    GombocSurface,
    read_foil,
    surface_deviation,
)
from hydrosandbox.mesh.import_report import PartDeviation, SourceFile
from hydrosandbox.project.document import from_document, identity, to_document
from hydrosandbox.store import Store, file_hash, key_of

__all__ = ["KINDS", "Waiting", "cut_of", "deviation_of", "gomboc_distance", "gomboc_job",
           "gomboc_key", "kept", "read_source", "run", "step_cut", "step_job", "step_key"]

KINDS = ("gomboc_distance", "step_cut")
"""The costly steps, by their kind in the store."""

Arrays = dict[str, NDArray[Any]]
Record = dict[str, Any]


@dataclass(frozen=True)
class Waiting:
    """A measure of a craft that waits (`hs.craft.load(..., costly="kept")`): its result is not
    in the store.

    - `kind`: the step (`gomboc_distance`).
    - `key`: the key of its result in the store.
    - `part`: the final name of the part of the vessel. The two copies of a mirrored piece have
      one job and one key.
    - `job`: JSON data; `run(kind, job)` makes the result, also in another process.
    """

    kind: str
    key: str
    part: str
    job: Mapping[str, Any]


# Steps


def run(kind: str, job: Mapping[str, Any]) -> tuple[Arrays, Record]:
    """Run the costly step `kind` on `job`: the arrays and the record of its result."""
    if kind == "gomboc_distance":
        return gomboc_distance(job)
    if kind == "step_cut":
        return step_cut(job)
    raise HsError(f"there is no costly step {kind!r}; the steps are {', '.join(KINDS)}",
                  data={"kind": kind, "known": list(KINDS)})


def kept(store: Store | None, kind: str, key: str, job: Mapping[str, Any], *,
         compute: bool) -> tuple[Arrays, Record] | None:
    """The result of the step `kind` for `job`: from `store` when it has `key`. Else, with
    `compute`, run the step here and put its result in `store` (when there is one); with no
    `compute`, None."""
    if store is not None:
        found = store.get(kind, key)
        if found is not None:
            return dict(found.arrays), dict(found.record)
    if not compute:
        return None
    arrays, record = run(kind, job)
    if store is None:
        return arrays, record
    put = store.put(kind, key, arrays, record)
    return dict(put.arrays), dict(put.record)


def _same_bytes(path: Path, read: str, job: str | None) -> None:
    """The file that the step read has the bytes of the job."""
    if job is not None and read != job:
        raise HsError(f"the source file {path} changed after the job was made (SHA-256 {read}, "
                      f"the job has {job}). Load the craft again to make a new job.",
                      data={"path": str(path), "sha256": read, "job_sha256": job})


# The distance of a part from a `.foil` source

_IN_USE: weakref.WeakValueDictionary[tuple[str, str], GombocFoil] = (
    weakref.WeakValueDictionary())
"""The `.foil` files that a load of this process holds, by their path and SHA-256. A file goes
out when no load holds it."""


def read_source(path: Path) -> GombocFoil:
    """Read a `.foil` file (`read_foil`). While the file is in use, `gomboc_distance` in this
    process takes it from here by its path and SHA-256 (the same bytes), not from the disk: a
    large file takes 0.13 s to read (the front file of the MiniPOC, 3.3 MB)."""
    foil = read_foil(path)
    _IN_USE[(str(path), foil.source.sha256)] = foil
    return foil


def gomboc_job(made: GombocPart, part: Foil | Strut) -> Record:
    """The job of the distance of `part` (built from `made.sections`, in the axes of its file)
    to its source surface. Call it only when a segment is measured (`made.kept.any()`)."""
    surface, foil = made.surface, made.source.foil
    section = next({"element": element, "index": index}
                   for element, shapes in foil.sections_of.items()
                   for index, shape in enumerate(shapes) if shape is surface.section)
    return {
        "part": to_document(part),
        "source": {"path": str(made.source.path), "sha256": foil.source.sha256,
                   "origin_m": [float(v) for v in made.source.origin_m]},
        "pieces": [{"element": piece.element.name, "mirror_y": piece.mirror_y,
                    "origin_m": [float(v) for v in piece.origin_m]} for piece in surface.pieces],
        "axis": surface.axis,
        "section": section,
        "incidence_rad": float(surface.incidence_rad),
        "descending": surface.descending,
        "values": [float(v) for v in made.span],
        "kept": [bool(v) for v in made.kept],
        "reference": made.reference,
    }


def gomboc_key(job: Mapping[str, Any]) -> str:
    """The key of a `gomboc_distance` job (module docstring)."""
    source = job["source"]
    rest = {name: value for name, value in job.items()
            if name not in ("part", "source", "incidence_rad")}
    return key_of(identity(job["part"]), source["sha256"], source["origin_m"],
                  job["incidence_rad"], rest)


def gomboc_distance(job: Mapping[str, Any]) -> tuple[Arrays, Record]:
    """The distance of the part of the job to its source surface
    (`hydrosandbox.importers.gomboc.surface_deviation`): read the `.foil` file (`read_source`),
    place its elements, measure. No arrays; the record has the `PartDeviation` document."""
    path, sha256 = Path(job["source"]["path"]), job["source"]["sha256"]
    foil = _IN_USE.get((str(path), sha256)) or read_foil(path)
    _same_bytes(path, foil.source.sha256, sha256)
    part = from_document(job["part"])
    if not isinstance(part, Foil | Strut):
        raise HsError(f"the part of a gomboc_distance job is a {type(part).__name__}; give a "
                      "Foil or a Strut document", data={"type": type(part).__name__})
    pieces = tuple(GombocPiece(foil.element(piece["element"]), _vec3(piece["origin_m"]),
                               bool(piece["mirror_y"])) for piece in job["pieces"])
    section = foil.sections_of[job["section"]["element"]][int(job["section"]["index"])]
    surface = GombocSurface(part.name, pieces, int(job["axis"]), section,
                            float(job["incidence_rad"]), descending=bool(job["descending"]))
    measured = surface_deviation(part, surface, part_id=identity(job["part"]),
                                 reference=job["reference"],
                                 values=np.array(job["values"], dtype=np.float64),
                                 kept=np.array(job["kept"], dtype=bool))
    # The place of the row is that of the part: the record is a function of the job alone.
    return {}, {"deviation": to_document(replace(measured, declared_at=part.declared_at))}


def deviation_of(record: Mapping[str, Any]) -> PartDeviation:
    """The `PartDeviation` of a `gomboc_distance` record."""
    measured = from_document(record["deviation"])
    assert isinstance(measured, PartDeviation)
    return measured


def _vec3(values: Sequence[float]) -> tuple[float, float, float]:
    x, y, z = (float(v) for v in values)
    return (x, y, z)


# The cut of the parts of a STEP source


def step_job(source: StepSource, parts: Sequence[LiftingBinding | PodBinding],
             declared_at: str) -> Record:
    """The job of the cut of `parts` from the STEP file of `source` (`sources.cut_step`). The
    SHA-256 of the file is None when there is no file: the cut then fails at once with the
    error of the file."""
    return {
        "source": {"name": source.name, "path": str(source.path), "unit": source.unit,
                   "axes": to_document(source.axes),
                   "sha256": file_hash(source.path) if source.path.is_file() else None},
        "parts": [to_document(part) for part in parts],
        "declared_at": declared_at,
    }


def step_key(job: Mapping[str, Any]) -> str:
    """The key of a `step_cut` job (module docstring)."""
    source = job["source"]
    binding = {"unit": source["unit"], "axes": source["axes"], "parts": job["parts"]}
    return key_of(identity(binding), source["sha256"])


def step_cut(job: Mapping[str, Any]) -> tuple[Arrays, Record]:
    """Cut the parts of the job from their solids and measure each foil and strut
    (`hydrosandbox.craft.sources.cut_step`). No arrays; the record of the module docstring."""
    given = job["source"]
    axes = from_document(given["axes"])
    assert isinstance(axes, AxesMap)
    items: list[LiftingBinding | PodBinding] = []
    for document in job["parts"]:
        item = from_document(document)
        assert isinstance(item, LiftingBinding | PodBinding)
        items.append(item)
    source = StepSource(given["name"], Path(given["path"]), given["unit"], axes)
    cut = sources.cut_step(source, items, job["declared_at"])
    _same_bytes(source.path, cut.binding.source.sha256, given["sha256"])
    return {}, {
        "indexes": {item.name: item.solid.index for item in cut.binding.parts},
        "parts": {name: to_document(part) for name, part in cut.parts.items()},
        "deviations": {name: to_document(replace(found, declared_at=cut.parts[name].declared_at))
                       for name, found in cut.deviations.items()},
    }


def cut_of(record: Mapping[str, Any], job: Mapping[str, Any], source: StepSource,
           parts: Sequence[LiftingBinding | PodBinding]) -> StepCut:
    """The `StepCut` of a `step_cut` record, for the source and the parts of this load (those
    of `job`): the binding as `cut_step` makes it, and each part and each of its sections with
    the place of its part in the files of this load."""
    sha256, site = job["source"]["sha256"], job["declared_at"]
    assert isinstance(sha256, str)  # with no file the cut failed
    indexes = record["indexes"]
    found = tuple(replace(item, solid=replace(item.solid, index=int(indexes[item.name])))
                  for item in parts)
    binding = Binding(SourceFile(str(source.path), sha256, declared_at=site), source.unit,
                      source.axes, found, declared_at=site)
    places = {item.name: item.declared_at for item in parts}
    made: dict[str, Foil | Strut | Pod] = {}
    for name, document in record["parts"].items():
        part = from_document(document)
        assert isinstance(part, Foil | Strut | Pod)
        made[name] = _placed(part, places[name])
    deviations: dict[str, PartDeviation] = {}
    for name, document in record["deviations"].items():
        measured = from_document(document)
        assert isinstance(measured, PartDeviation)
        deviations[name] = measured
    return StepCut(source, binding, MappingProxyType(made), MappingProxyType(deviations))


def _placed(part: Foil | Strut | Pod, site: str) -> Foil | Strut | Pod:
    """The part with the place `site`, as `hs.cad.apply` gives it to a part and its
    sections."""
    if isinstance(part, Pod):
        return replace(part, declared_at=site)
    return replace(part, sections=tuple(replace(s, declared_at=site) for s in part.sections),
                   declared_at=site)
