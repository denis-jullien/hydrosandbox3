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
A load gives the step the `.foil` file that it read (`foil` of `run`), so that a file is read
one time in a load; `measure` and a worker read the file from the disk.

`run` checks the fields of a job: a job with a missing field or a field of a wrong type raises
`InvalidDefinition` with `kind` and `field` in its data, so that a worker can send the error
back as a document (`HsError.document`).

The key of a job in the store (`hydrosandbox.store.key_of`) changes when an input of the step
changes. Each key starts with the kind and its number in `VERSIONS`:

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
that changed after the load raises `HsError` ("changed since the craft was loaded"): load the
craft again.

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
from hydrosandbox.errors import HsError, InvalidDefinition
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

__all__ = ["KINDS", "VERSIONS", "Waiting", "cut_of", "deviation_of", "gomboc_distance",
           "gomboc_job", "gomboc_key", "kept", "run", "step_cut", "step_job", "step_key"]

KINDS = ("gomboc_distance", "step_cut")
"""The costly steps, by their kind in the store."""

VERSIONS: Mapping[str, int] = MappingProxyType({"gomboc_distance": 1, "step_cut": 1})
"""The version of the code of each step; it is part of the key of each kind. Raise the number
of a kind when a change of the code changes the result of its step: the results kept on the
disk then are not used again."""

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
    - `job`: the job, read-only; `run(kind, job)` makes the result, also in another process.
      Its values are plain JSON data: `json.dumps(dict(job))` gives the JSON text.
    - `place`: the place of the source key of the part (`sources.<name>.file` in the file that
      declares the source): `file`, `line`, `column` and `path`, read-only. An error of the step
      is placed there (`hs.craft.measure`).
    """

    kind: str
    key: str
    part: str
    job: Mapping[str, Any]
    place: Mapping[str, Any]


# Steps


def run(kind: str, job: Mapping[str, Any], *,
        foil: GombocFoil | None = None) -> tuple[Arrays, Record]:
    """Run the costly step `kind` on `job`: the arrays and the record of its result. `foil`:
    the `.foil` file of a `gomboc_distance` job as the caller read it (a load); with None the
    step reads the file from the disk. A job with a missing field or a field of a wrong type
    raises `InvalidDefinition` (`kind`, `field` in its data)."""
    if kind not in KINDS:
        raise HsError(f"there is no costly step {kind!r}; the steps are {', '.join(KINDS)}",
                      data={"kind": kind, "known": list(KINDS)})
    _check_job(kind, job)
    if kind == "gomboc_distance":
        return gomboc_distance(job, foil)
    return step_cut(job)


def kept(store: Store | None, kind: str, key: str, job: Mapping[str, Any], *, compute: bool,
         foil: GombocFoil | None = None) -> tuple[Arrays, Record] | None:
    """The result of the step `kind` for `job`: from `store` when it has `key`. Else, with
    `compute`, run the step here (`run`, with `foil`) and put its result in `store` (when there
    is one); with no `compute`, None."""
    if store is not None:
        found = store.get(kind, key)
        if found is not None:
            return dict(found.arrays), dict(found.record)
    if not compute:
        return None
    arrays, record = run(kind, job, foil=foil)
    if store is None:
        return arrays, record
    put = store.put(kind, key, arrays, record)
    return dict(put.arrays), dict(put.record)


def _same_bytes(path: Path, read: str, job: str | None) -> None:
    """The file that the step read has the bytes that the load read."""
    if job is not None and read != job:
        raise HsError(f"the source file {path} changed since the craft was loaded (the load read "
                      f"SHA-256 {job}, the file now has {read}). Load the craft again.",
                      data={"path": str(path), "sha256": read, "job_sha256": job})


# The fields of a job

_NUMBER = (int, float)
_JOBS: Mapping[str, tuple[tuple[str, type | tuple[type, ...]], ...]] = MappingProxyType({
    "gomboc_distance": (
        ("part", Mapping), ("source", Mapping), ("source.path", str), ("source.sha256", str),
        ("source.origin_m", list), ("pieces", list), ("axis", int), ("section", Mapping),
        ("section.element", str), ("section.index", int), ("incidence_rad", _NUMBER),
        ("descending", bool), ("values", list), ("kept", list), ("reference", str)),
    "step_cut": (
        ("source", Mapping), ("source.name", str), ("source.path", str), ("source.unit", str),
        ("source.axes", Mapping), ("source.sha256", (str, type(None))), ("parts", list),
        ("declared_at", str)),
})
"""The fields of a job of each kind (a dotted path) and their types."""


def _job_error(kind: str, field: str, problem: str) -> InvalidDefinition:
    return InvalidDefinition(f"the {kind} job: `{field}` {problem}",
                             data={"kind": kind, "field": field})


def _is(value: object, kind: type | tuple[type, ...]) -> bool:
    """`isinstance`, where a bool is not a number."""
    return isinstance(value, kind) and (kind is bool or not isinstance(value, bool))


def _check_job(kind: str, job: Mapping[str, Any]) -> None:
    """Each field of `_JOBS` is there with its type; the lists of a `gomboc_distance` job hold
    their items (three numbers for a place, a number for a value, a bool for a segment)."""
    if not isinstance(job, Mapping):
        raise _job_error(kind, "job", f"is a {type(job).__name__}, not a map")
    for field, wanted in _JOBS[kind]:
        value: Any = job
        for name in field.split("."):
            if not isinstance(value, Mapping) or name not in value:
                raise _job_error(kind, field, "is missing")
            value = value[name]
        if not _is(value, wanted):
            raise _job_error(kind, field, f"is a {type(value).__name__}")
    if kind != "gomboc_distance":
        return
    places = [("source.origin_m", job["source"]["origin_m"])]
    for k, piece in enumerate(job["pieces"]):
        here = f"pieces.{k}"
        if not isinstance(piece, Mapping):
            raise _job_error(kind, here, "is not a map")
        for name, wanted in (("element", str), ("mirror_y", bool), ("origin_m", list)):
            if not _is(piece.get(name), wanted):
                raise _job_error(kind, f"{here}.{name}", "is missing or of a wrong type")
        places.append((f"{here}.origin_m", piece["origin_m"]))
    for field, place in places:
        if len(place) != 3 or not all(_is(v, _NUMBER) for v in place):
            raise _job_error(kind, field, "is not three numbers")
    if not all(_is(v, _NUMBER) for v in job["values"]):
        raise _job_error(kind, "values", "holds an item that is not a number")
    if not all(isinstance(v, bool) for v in job["kept"]):
        raise _job_error(kind, "kept", "holds an item that is not true or false")


# The distance of a part from a `.foil` source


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
    return key_of("gomboc_distance", VERSIONS["gomboc_distance"], identity(job["part"]),
                  source["sha256"], source["origin_m"], job["incidence_rad"], rest)


def gomboc_distance(job: Mapping[str, Any],
                    foil: GombocFoil | None = None) -> tuple[Arrays, Record]:
    """The distance of the part of the job to its source surface
    (`hydrosandbox.importers.gomboc.surface_deviation`): read the `.foil` file (or take `foil`,
    the file as the load read it), check its SHA-256, place its elements, measure. No arrays;
    the record has the `PartDeviation` document."""
    path, sha256 = Path(job["source"]["path"]), job["source"]["sha256"]
    read = read_foil(path) if foil is None else foil
    _same_bytes(path, read.source.sha256, sha256)
    part = from_document(job["part"])
    if not isinstance(part, Foil | Strut):
        raise _job_error("gomboc_distance", "part", f"is a {type(part).__name__} document, not "
                         "a Foil or a Strut")
    pieces = tuple(GombocPiece(read.element(piece["element"]), _vec3(piece["origin_m"]),
                               piece["mirror_y"]) for piece in job["pieces"])
    shapes = read.sections_of.get(job["section"]["element"])
    if shapes is None:
        raise _job_error("gomboc_distance", "section.element", "is not an element of the file")
    if not 0 <= job["section"]["index"] < len(shapes):
        raise _job_error("gomboc_distance", "section.index", "is not a section of the element")
    section = shapes[job["section"]["index"]]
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
    return key_of("step_cut", VERSIONS["step_cut"], identity(binding), source["sha256"])


def step_cut(job: Mapping[str, Any]) -> tuple[Arrays, Record]:
    """Cut the parts of the job from their solids and measure each foil and strut
    (`hydrosandbox.craft.sources.cut_step`). No arrays; the record of the module docstring."""
    given = job["source"]
    axes = from_document(given["axes"])
    if not isinstance(axes, AxesMap):
        raise _job_error("step_cut", "source.axes", "is not an AxesMap document")
    items: list[LiftingBinding | PodBinding] = []
    for k, document in enumerate(job["parts"]):
        item = from_document(document)
        if not isinstance(item, LiftingBinding | PodBinding):
            raise _job_error("step_cut", f"parts.{k}", "is not a LiftingBinding or a "
                             "PodBinding document")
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
