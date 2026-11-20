"""The mesh of a vessel: a lattice of each lifting part, a loft of each foil, strut and pod, and
the report of the build gates.

`mesh` raises `GateFailed` when a gate fails. `mesh_unchecked` builds the same mesh and does not
raise. A gate never changes the mesh.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from types import MappingProxyType
from typing import Any

from hydrosandbox._version import __version__
from hydrosandbox.definition.parts import Foil, LiftingPart, Pod, Strut
from hydrosandbox.definition.vessel import Vessel
from hydrosandbox.errors import GateFailed, UnknownKeys, nearest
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
from hydrosandbox.mesh.lattice import LatticeMesh, lattice
from hydrosandbox.mesh.loft import Loft, loft
from hydrosandbox.mesh.plan import MeshPlan

_AROUND = 40
"""Points in each loop of a loft that `mesh` makes. A display setting, not physics, with no
source in the corpus: the loft is for pictures and the thickness gates, not for a solver."""


@dataclass(frozen=True, eq=False)
class Mesh:
    """The mesh of a vessel. `lattices` and `lofts` are read-only mappings by part name.

    `vessel_id` is the `id` of the vessel that the mesh was made from. `of(part)` and
    `loft_of(part)` take the part object. A mesh is a computed value: it compares and hashes by
    identity.
    """

    vessel_id: str
    plan: MeshPlan
    lattices: Mapping[str, LatticeMesh]
    lofts: Mapping[str, Loft]
    report: GateReport

    def __post_init__(self) -> None:
        object.__setattr__(self, "lattices", MappingProxyType(dict(self.lattices)))
        object.__setattr__(self, "lofts", MappingProxyType(dict(self.lofts)))

    @property
    def made_by(self) -> dict[str, str]:
        """What made the mesh: the vessel id, the plan id and the hydrosandbox version."""
        return {"vessel": self.vessel_id, "plan": self.plan.id, "code": __version__}

    def of(self, part: LiftingPart) -> LatticeMesh:
        """The lattice of `part`. Raise `UnknownKeys` with the nearest name if there is none."""
        return _lookup("lattice", self.lattices, part.name)

    def loft_of(self, part: Foil | Strut | Pod) -> Loft:
        """The loft of `part`. Raise `UnknownKeys` with the nearest name if there is none."""
        return _lookup("loft", self.lofts, part.name)


def mesh(vessel: Vessel[Any], plan: MeshPlan) -> Mesh:
    """Make the mesh of `vessel` with `plan`. Raise `GateFailed` when a gate fails.

    The error data is `report.document()`.
    """
    made = mesh_unchecked(vessel, plan)
    failed = made.report.failed()
    if failed:
        head = (
            f"mesh of vessel {vessel.name!r}: {len(failed)} gate result(s) failed, vessel "
            f"declared at {vessel.declared_at}, plan declared at {plan.declared_at}"
        )
        lines = [head]
        lines += [f"  {result.name} on {result.part}: {result.message}" for result in failed]
        raise GateFailed("\n".join(lines), data=made.report.document())
    return made


def mesh_unchecked(vessel: Vessel[Any], plan: MeshPlan) -> Mesh:
    """Make the mesh of `vessel` with `plan` and run the gates. Do not raise when a gate fails."""
    lifting = vessel.lifting_parts()
    lattices = {part.name: lattice(part, plan.of(part)) for part in lifting}
    lofts: dict[str, Loft] = {}
    for part in vessel.parts:
        if isinstance(part, Foil | Strut):
            lofts[part.name] = loft(part, around=_AROUND, eta=lattices[part.name].eta)
        elif isinstance(part, Pod):
            lofts[part.name] = loft(part, around=_AROUND)

    results: list[GateResult] = []
    for part in vessel.parts:
        if isinstance(part, Pod):
            results.append(loft_volume_positive(lofts[part.name]))
        if not isinstance(part, Foil | Strut):
            continue
        lat = lattices[part.name]
        others = [other for name, other in lattices.items() if name != part.name]
        results += [
            loft_volume_positive(lofts[part.name]),
            loft_min_thickness(part, lofts[part.name]),
            chordwise_min(lat),
            ring_aspect(part, lat, plan.of(part)),
            ring_min_width(part, lat, plan.of(part)),
        ]
        clearance = junction_clearance(lat, others)
        if clearance is not None:
            results.append(clearance)
        results += [normals(lat), step_ratio(lat, plan)]
    return Mesh(
        vessel_id=vessel.id,
        plan=plan,
        lattices=lattices,
        lofts=lofts,
        report=GateReport(tuple(results)),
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
