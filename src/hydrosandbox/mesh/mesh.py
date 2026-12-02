"""The mesh of a vessel: a lattice of each lifting part, a loft of each foil, strut and pod, and
the report of the build gates.

`mesh` raises `GateFailed` when a gate fails. `mesh_unchecked` builds the same mesh and does not
raise. A gate never changes the mesh. With an import report, the gate `source_position` runs on
each lifting part that the report names.
"""

from __future__ import annotations

import math
from collections.abc import Mapping
from dataclasses import dataclass
from types import MappingProxyType
from typing import Any

import numpy as np
from numpy.typing import NDArray

from hydrosandbox._version import code_id
from hydrosandbox.definition.parts import Foil, LiftingPart, Pod, Strut
from hydrosandbox.definition.vessel import Vessel
from hydrosandbox.errors import GateFailed, InvalidDefinition, UnknownKeys, nearest
from hydrosandbox.mesh.gates import (
    GateReport,
    GateResult,
    chordwise_min,
    junction_clearance,
    loft_min_thickness,
    loft_volume_positive,
    normals,
    ring_aspect,
    ring_min_width,
    step_ratio,
)
from hydrosandbox.mesh.import_report import ImportReport
from hydrosandbox.mesh.junctions import Junction, junction_stations, snap_junction_ends
from hydrosandbox.mesh.junctions import junction_ends as find_junction_ends
from hydrosandbox.mesh.lattice import SAME_ETA, LatticeMesh, lattice
from hydrosandbox.mesh.loft import Loft, loft
from hydrosandbox.mesh.position import source_position
from hydrosandbox.mesh.solve import PartMesh, Solve, check_parts

_AROUND = 40
"""Points in each loop of a loft that `mesh` makes. A display setting, not physics, with no
source in the corpus: the loft is for pictures and the thickness gates, not for a solver."""


@dataclass(frozen=True, eq=False)
class Mesh:
    """The mesh of a vessel. `lattices` and `lofts` are read-only mappings by part name.

    `vessel_id` is the `id` of the vessel that the mesh was made from. `solve` is the solve
    that it was made with, and `part_meshes` holds the counts of each lifting part by part name,
    in the order of the craft (`Solve.part`: the given counts, else the rule). `import_report`
    is the import report that the gates read, or None. `junctions` holds a record of each junction
    that has the wake rule, and `junction_notes` tells each junction end that has no record and
    why (design 19.23, rules E and F; `hydrosandbox.mesh.junctions.snap_junction_ends`).
    `snapped_ends` holds `(part, end, other)` for each junction end that the foot snap moved
    onto the lattice of the other part, with a record or with a note only (ruling R16 of the
    plan: the health line of `wake_core` 0 reads it).
    `of(part)` and `loft_of(part)` take the part object. A mesh is a computed value: it compares
    and hashes by identity.
    """

    vessel_id: str
    solve: Solve
    part_meshes: Mapping[str, PartMesh]
    lattices: Mapping[str, LatticeMesh]
    lofts: Mapping[str, Loft]
    report: GateReport
    import_report: ImportReport | None
    junctions: tuple[Junction, ...]
    junction_notes: tuple[str, ...]
    snapped_ends: tuple[tuple[str, int, str], ...]

    def __post_init__(self) -> None:
        object.__setattr__(self, "part_meshes", MappingProxyType(dict(self.part_meshes)))
        object.__setattr__(self, "lattices", MappingProxyType(dict(self.lattices)))
        object.__setattr__(self, "lofts", MappingProxyType(dict(self.lofts)))

    @property
    def made_by(self) -> dict[str, str]:
        """What made the mesh: the vessel id, the mesh id of the solve (`Solve.mesh_id`) and the
        code id (`hs.code_id`)."""
        return {"vessel": self.vessel_id, "mesh": self.solve.mesh_id, "code": code_id()}

    def of(self, part: LiftingPart) -> LatticeMesh:
        """The lattice of `part`. Raise `UnknownKeys` with the nearest name if there is none."""
        return _lookup("lattice", self.lattices, part.name)

    def loft_of(self, part: Foil | Strut | Pod) -> Loft:
        """The loft of `part`. Raise `UnknownKeys` with the nearest name if there is none."""
        return _lookup("loft", self.lofts, part.name)


def mesh(
    vessel: Vessel[Any], solve: Solve, *, import_report: ImportReport | None = None
) -> Mesh:
    """Make the mesh of `vessel` with the mesh settings of `solve`. Raise `GateFailed` when a
    gate fails.

    With `import_report`, the gate `source_position` runs on each lifting part that it names.
    The error data is `report.document()` of the gate report. An import report that names a
    part that is not a lifting part of the vessel raises `InvalidDefinition`.
    """
    made = mesh_unchecked(vessel, solve, import_report=import_report)
    failed = made.report.failed()
    if failed:
        head = (
            f"mesh of vessel {vessel.name!r}: {len(failed)} gate result(s) failed, vessel "
            f"declared at {vessel.declared_at}, solve declared at {solve.declared_at}"
        )
        lines = [head]
        lines += [f"  {result.name} on {result.part}: {result.message}" for result in failed]
        raise GateFailed("\n".join(lines), data=made.report.document())
    return made


def mesh_unchecked(
    vessel: Vessel[Any], solve: Solve, *, import_report: ImportReport | None = None
) -> Mesh:
    """Make the mesh of `vessel` with the mesh settings of `solve` and run the gates. Do not
    raise when a gate fails.

    The lattice of each lifting part gets the junction stations of the part
    (`hydrosandbox.mesh.junctions`): hard points of its strip layout (design 19.13, item 1). It
    also gets the junction ends of the part: no free tip width there (design 19.17, rule A). The
    nodes of each junction end move onto the lattice of the other part before the gates (design
    19.23, rule F; `snap_junction_ends`): the gates see the moved lattices.

    With `import_report`, the gate `source_position` runs on each lifting part that it names.
    An import report that names a part that the vessel does not have, or a part that is not a
    lifting part, raises `InvalidDefinition`: a gate row for such a part would hide the fault.
    A `solve` whose `parts` names a part that is not a lifting part of the vessel raises
    `UnknownKeys` (`hydrosandbox.mesh.solve.check_parts`).
    """
    _named(vessel, import_report)
    lifting = vessel.lifting_parts()
    counts = _part_meshes(vessel, solve)
    junctions = junction_stations(lifting)
    made, records, notes, snapped_ends = _snapped(
        lifting, counts, junctions, find_junction_ends(lifting)
    )
    lofts: dict[str, Loft] = {}
    for part in vessel.parts:
        if isinstance(part, Foil | Strut):
            eta = _loft_eta(part, made[part.name])
            lofts[part.name] = loft(part, around=_AROUND, eta=eta)
        elif isinstance(part, Pod):
            lofts[part.name] = loft(part, around=_AROUND)

    results: list[GateResult] = []
    for part in vessel.parts:
        if isinstance(part, Pod):
            results.append(loft_volume_positive(lofts[part.name]))
        if not isinstance(part, Foil | Strut):
            continue
        lat = made[part.name]
        others = [other for name, other in made.items() if name != part.name]
        results += [
            loft_volume_positive(lofts[part.name]),
            loft_min_thickness(part, lofts[part.name]),
            chordwise_min(lat),
            ring_aspect(part, lat, counts[part.name]),
            ring_min_width(part, lat, junctions[part.name]),
        ]
        clearance = junction_clearance(lat, others)
        if clearance is not None:
            results.append(clearance)
        results += [normals(part, lat), step_ratio(lat, solve)]
        deviation = None if import_report is None else import_report.of(part)
        if deviation is not None:
            results.append(source_position(part, deviation))
    return Mesh(
        vessel_id=vessel.id,
        solve=solve,
        part_meshes=counts,
        lattices=made,
        lofts=lofts,
        report=GateReport(
            tuple(results),
            tuple(
                f"{j.part} end {j.end} on {j.other} line {j.line}, moved {j.moved_m * 1e3:.3f} mm, "
                f"lean {math.degrees(j.lean_rad):.2f} deg"
                for j in records
            )
            + notes,
        ),
        import_report=import_report,
        junctions=records,
        junction_notes=notes,
        snapped_ends=snapped_ends,
    )


def lattices(
    vessel: Vessel[Any],
    solve: Solve,
    junctions: Mapping[str, tuple[float, ...]] | None = None,
    junction_ends: Mapping[str, tuple[bool, bool]] | None = None,
) -> dict[str, LatticeMesh]:
    """The lattice of each lifting part of `vessel` with the counts of `solve` (`Solve.part`),
    by part name, in field order:
    the lattices of `mesh` and `mesh_unchecked`. Each lattice gets the junction stations of its
    part (`hydrosandbox.mesh.junctions`), hard points of its strip layout (design 19.13, item 1),
    and the junction ends of its part, with no free tip width (design 19.17, rule A). The nodes
    of each junction end are on the lattice of the other part (design 19.23, rule F;
    `snap_junction_ends`). `junctions` and `junction_ends` are the results of `junction_stations`
    and `junction_ends` on the lifting parts, if the caller has them already; None makes them
    here."""
    lifting = vessel.lifting_parts()
    return _snapped(lifting, _part_meshes(vessel, solve), junctions, junction_ends)[0]


def _part_meshes(vessel: Vessel[Any], solve: Solve) -> dict[str, PartMesh]:
    """The counts of each lifting part of `vessel` (`Solve.part`), by part name, in field order.
    A name of `solve.parts` that is not a lifting part raises `UnknownKeys`."""
    check_parts(solve, vessel)
    return {part.name: solve.part(vessel, part.name) for part in vessel.lifting_parts()}


def _snapped(
    lifting: tuple[LiftingPart, ...],
    counts: Mapping[str, PartMesh],
    junctions: Mapping[str, tuple[float, ...]] | None,
    junction_ends: Mapping[str, tuple[bool, bool]] | None,
) -> tuple[
    dict[str, LatticeMesh], tuple[Junction, ...], tuple[str, ...], tuple[tuple[str, int, str], ...]
]:
    """`lattices` with the records, the notes and the snapped ends of `snap_junction_ends`."""
    found = junction_stations(lifting) if junctions is None else junctions
    ends = find_junction_ends(lifting) if junction_ends is None else junction_ends
    built = {
        part.name: lattice(
            part, counts[part.name], junctions=found[part.name], junction_ends=ends[part.name]
        )
        for part in lifting
    }
    return snap_junction_ends(lifting, built)


def _loft_eta(part: LiftingPart, lat: LatticeMesh) -> NDArray[np.float64]:
    """The loft stations of a lifting part: each own station of the shape (`Shape.stations`), each
    lattice station and the two tips (design 19.13, item 5). With a tip inset the lattice ends
    inside each free tip; the loft keeps the full span (design 19.11, item 1a; design 19.17,
    rule A). Two stations nearer than `SAME_ETA` are one, and a station nearer than `SAME_ETA` to
    a tip is the tip, so that the loft has no band of zero width."""
    values = np.sort(np.concatenate((part.shape.stations, lat.eta)))
    inner = values[(values > SAME_ETA) & (values < 1.0 - SAME_ETA)]
    kept: list[float] = [0.0]
    for value in inner:
        if value - kept[-1] > SAME_ETA:
            kept.append(float(value))
    if 1.0 - kept[-1] <= SAME_ETA:
        kept.pop()
    kept.append(1.0)
    return np.array(kept, dtype=np.float64)


def _named(vessel: Vessel[Any], report: object) -> None:
    """Refuse an import report that is not an `ImportReport`, or that names a part that is not a
    lifting part of `vessel`."""
    if report is None:
        return
    if not isinstance(report, ImportReport):
        raise InvalidDefinition(
            f"mesh: import_report is {type(report).__name__}, give an ImportReport or None",
            data={"field": "import_report", "type": type(report).__name__},
        )
    names = list(vessel.part_names())
    lifting = [part.name for part in vessel.lifting_parts()]
    named = [deviation.part for deviation in report.deviations]
    unknown = [name for name in named if name not in names]
    not_lifting = [name for name in named if name in names and name not in lifting]
    if not unknown and not not_lifting:
        return
    faults: list[str] = []
    if unknown:
        hints = [nearest(name, names) for name in unknown]
        faults.append(
            "no part "
            + ", ".join(
                name if hint is None else f"{name} (did you mean {hint}?)"
                for name, hint in zip(unknown, hints, strict=True)
            )
        )
    if not_lifting:
        faults.append(f"not a lifting part: {', '.join(not_lifting)}")
    raise InvalidDefinition(
        f"mesh: the import report ({report.kind}) does not match vessel {vessel.name!r}: "
        f"{'; '.join(faults)}; the report is declared at {report.declared_at}",
        data={
            "vessel": vessel.name,
            "unknown": unknown,
            "not_lifting": not_lifting,
            "lifting": lifting,
            "site": report.declared_at,
        },
    )


def _lookup[T](kind: str, items: Mapping[str, T], name: str) -> T:
    if name in items:
        return items[name]
    near = nearest(name, items)
    hint = f"; did you mean {near}?" if near is not None else ""
    raise UnknownKeys(
        f"mesh has no {kind} for the part {name}{hint}",
        data={"owner": "mesh", "unknown": [name], "nearest": near, "known": list(items)},
    )
