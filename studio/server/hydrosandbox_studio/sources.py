"""In the worker process: the `source` message of each outside file of a craft (the job
`sources` of the maker).

A `source` says where the file is and how it is turned: `origin_m`, the place of the origin of
the file in body axes, and `axes`, whose row `k` is the unit axis `k` of the file in body axes.
These come from the placement of the file (`placements`):

- a `.foil` file: its origin `at_m` (the shape source of each part, in body axes) and the axes
  that the format fixes: x forward, y to port, z up (`FOIL_FILE_AXES`; the rule of
  `hydrosandbox.importers.foil_file`, "The axes");
- a STEP solid file: the placement of the shape source of each part;
- a reference: the placement of each reference of the file.

A file that is placed more than one time (two calls of `hs.FoilFile` with one path) gives the
place of its first part, and its `note` says it.

The curves of a `.foil` file come from the shape of each part that is built from it: for each
element of the file (in the order of `hs.FoilFile(...).elements`) and each part that uses it,
`SOURCE_STATIONS` stations in the range of the element on the shape of the part: equal steps
from `eta_from + 1e-6 w` to `eta_to - 1e-6 w` (`w` the width of the range: a station at a break
is of one side only). At each station: `span_m = eta * shape.length_m`, the chord and the twist
of `shape.station(eta)`, `sweep_m`, the forward place of the leading edge from the origin of
the file of that part, and `section`, the index of the airfoil of `shape.airfoil(eta)` in
`sections`. An element that no part uses has no station (`part` null, `count` 0). The names of
the elements come from the read of the file that the load made (`FoilSource.read`, kept in
memory by the SHA-256 of the bytes), not from a second read: a save of the file after the load
does not change them. The sections are these airfoils, each one time (by name);
`section_points` holds the upper points, then the lower points of each, as the airfoil holds
them, and `upper` is the count of the upper points. A solid file and a reference have no curve.

The digest of a `source` (`key`) is made with no shape: the SHA-256 of the file, its kind, the
name and the values of the shape source of each part (the elements, the place, the incidence),
the place, the axes and the unit of each reference, and `SOURCE_STATIONS`. So a change of a
mass gives the same digest, and a change of the incidence of a part gives a new digest for the
file of that part only.
"""

from __future__ import annotations

import hashlib
import json
import math
from pathlib import Path
from typing import Any

import numpy as np
from numpy.typing import NDArray

import hydrosandbox as hs
from hydrosandbox.cad.solid_file import SolidSource
from hydrosandbox.importers.foil_file import FoilSource
from hydrosandbox_studio import scene

SOURCE_STATIONS = 33
"""The count of the stations of each element of a `.foil` file in its curves."""
FOIL_FILE_AXES = hs.Axes(forward="+x", starboard="-y", down="-z")
"""The axes of a `.foil` file against the body axes: the format fixes them (x forward, y to
port, z up; `hydrosandbox.importers.foil_file`, "The axes")."""
SOLID_NOTE = ("the whole file is not drawn: give it also as a reference (hs.Reference(path, "
              "placement, measure=False)) to see it")
"""The note of a STEP solid file: only the parts that are cut from it are drawn."""
EDGE = 1e-6
"""The first and the last station of an element are this fraction of its width inside it."""


def placements(outside: hs.OutsideFile, craft: hs.Craft) -> list[tuple[str, hs.Placement]]:
    """The placement of the file `outside` against the body axes for each part that is built
    from it and each reference of it, in their order (the thing key and the placement). A part
    with no shape source of a known kind has no entry."""
    parts = {part.name: part for part in craft.parts}
    references = {reference.name: reference for reference in craft.references}
    found: list[tuple[str, hs.Placement]] = []
    for name in outside.parts:
        source = getattr(parts[name], "source", None)
        if isinstance(source, FoilSource):
            found.append((name, hs.Placement(source.at_m, FOIL_FILE_AXES, "m")))
        elif isinstance(source, SolidSource):
            found.append((name, source.placement))
    for name in outside.references:
        found.append((f"references.{name}", references[name].placement))
    return found


def distinct(placed: list[tuple[str, hs.Placement]]) -> list[hs.Placement]:
    """The placements of `placed` that differ (the place, the axes, the unit), in their
    order."""
    seen: dict[tuple[Any, ...], hs.Placement] = {}
    for _, placement in placed:
        seen.setdefault((tuple(placement.at_m), tuple(placement.axes), placement.unit),
                        placement)
    return list(seen.values())


def key(outside: hs.OutsideFile, craft: hs.Craft) -> str:
    """The digest of the `source` of the file `outside` (module docstring)."""
    parts = {part.name: part for part in craft.parts}
    references = {reference.name: reference for reference in craft.references}
    sources = [(name, getattr(parts[name], "source", None)) for name in outside.parts]
    data = {"sha256": outside.sha256, "kind": outside.kind, "stations": SOURCE_STATIONS,
            "parts": [[name, None if source is None else source.kind,
                       None if source is None else source.values()]
                      for name, source in sources],
            "references": [[name, list(references[name].placement.at_m),
                            list(references[name].placement.axes),
                            references[name].placement.unit]
                           for name in outside.references]}
    return hashlib.sha256(json.dumps(data, sort_keys=True).encode()).hexdigest()


def source_message(outside: hs.OutsideFile, craft: hs.Craft,
                   folder: Path) -> tuple[dict[str, Any], list[bytes]]:
    """The `source` message of the file `outside` of `craft` and its frames (module docstring).
    `file`: the path from the folder `folder` of the craft file."""
    from hydrosandbox_studio.documents import shown

    placed = placements(outside, craft)
    places = distinct(placed)
    # a part with no placement of its file (a typed part): the body origin and the body axes
    first = places[0] if places else hs.Placement()
    origin = first.to_body(np.zeros(3))
    axes = hs.Placement(axes=first.axes).to_body(np.eye(3))  # no move: exact signs
    notes = []
    if outside.kind == "solid_file":
        notes.append(SOLID_NOTE)
    if len(places) > 1:
        notes.append(f"the file is placed {len(places)} times: the origin is that of "
                     f"{placed[0][0]}; the sweep of each part is from the origin of its own "
                     "place")
    elements: list[dict[str, Any]] = []
    sections: list[dict[str, Any]] = []
    arrays: dict[str, NDArray[Any]] = {}
    if outside.kind == "foil_file":
        elements, sections, arrays = _curves(outside, craft)
    header = {"type": "source", "file": shown(outside.path, folder),
              "digest": key(outside, craft), "kind": outside.kind,
              "origin_m": scene.vector(origin), "axes": scene.matrix(axes),
              "unit": first.unit, "parts": list(outside.parts),
              "references": list(outside.references), "elements": elements,
              "sections": sections, "note": "; ".join(notes) or None,
              "arrays": scene.listed(arrays)}
    return header, scene.frames_of(arrays)


def _curves(outside: hs.OutsideFile, craft: hs.Craft) -> tuple[
        list[dict[str, Any]], list[dict[str, Any]], dict[str, NDArray[Any]]]:
    """The elements, the sections and the arrays of the curves of the `.foil` file `outside`
    (module docstring)."""
    parts = [part for part in craft.lifting_parts() if part.name in outside.parts]
    read = next(part.source for part in parts if isinstance(part.source, FoilSource))
    names = read.read().names()
    elements: list[dict[str, Any]] = []
    rows: dict[str, list[float]] = {"span_m": [], "chord_m": [], "sweep_m": [],
                                    "twist_deg": []}
    section: list[int] = []
    airfoils: dict[str, hs.Airfoil] = {}
    for name in names:
        users = [(part, element) for part in parts for element in part.shape.elements
                 if element.name == name]
        if not users:
            elements.append({"name": name, "part": None, "first": len(section), "count": 0})
            continue
        for part, element in users:
            shape = part.shape
            source = part.source
            assert isinstance(source, FoilSource)  # a part of a `.foil` file
            elements.append({"name": name, "part": part.name, "first": len(section),
                             "count": SOURCE_STATIONS})
            width = element.eta_to - element.eta_from
            for eta in np.linspace(element.eta_from + EDGE * width,
                                   element.eta_to - EDGE * width, SOURCE_STATIONS):
                station = shape.station(float(eta))
                airfoil = shape.airfoil(float(eta))
                airfoils.setdefault(airfoil.name, airfoil)
                rows["span_m"].append(float(eta) * shape.length_m)
                rows["chord_m"].append(station.chord_m)
                rows["sweep_m"].append(float(station.le_m[0]) - source.at_m[0])
                rows["twist_deg"].append(math.degrees(station.twist_rad))
                section.append(list(airfoils).index(airfoil.name))
    sections: list[dict[str, Any]] = []
    points: list[tuple[float, float]] = []
    for airfoil in airfoils.values():
        outline = [*airfoil.upper, *airfoil.lower]
        sections.append({"name": airfoil.name, "first": len(points), "count": len(outline),
                         "upper": len(airfoil.upper)})
        points.extend(outline)
    arrays: dict[str, NDArray[Any]] = {name: np.asarray(values, dtype="<f4")
                                       for name, values in rows.items()}
    arrays["section"] = np.asarray(section, dtype="<u4")
    arrays["section_points"] = np.asarray(points, dtype="<f4").reshape(-1, 2)
    return elements, sections, arrays
