"""The mesh of a craft: a lattice of each lifting part, a loft of each foil, strut and pod, and
the report of the build gates.

`mesh` raises `GateFailed` when a gate fails. `mesh_unchecked` builds the same mesh and does not
raise. A gate never changes the mesh. With an import report, the gate `source_position` runs on
each lifting part that the report names. The gate `source_distance` runs on each lifting part
whose sampled shape is not its source (the blend of a solid part, design 6.1).
"""

from __future__ import annotations

import math
import warnings
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from types import MappingProxyType

import numpy as np
from numpy.typing import NDArray

from hydrosandbox._checks import refused
from hydrosandbox._version import code_id
from hydrosandbox.definition.craft import Craft
from hydrosandbox.definition.parts import Foil, LiftingPart, Pod, Strut
from hydrosandbox.definition.shape import Shape
from hydrosandbox.errors import GateFailed, InvalidDefinition, JunctionWarning, UnknownKeys, nearest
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
    source_distance,
    step_ratio,
)
from hydrosandbox.mesh.import_report import ImportReport
from hydrosandbox.mesh.junctions import (
    Junction,
    Junctions,
    declared_junctions,
    snap_joined_ends,
)
from hydrosandbox.mesh.lattice import SAME_ETA, LatticeMesh, lattice
from hydrosandbox.mesh.loft import Loft, loft, loop_points, tolerance_eta
from hydrosandbox.mesh.position import source_position
from hydrosandbox.mesh.solve import PartMesh, Solve, check_parts, part_counts
from hydrosandbox.store import Store

_PACKAGE = str(Path(__file__).resolve().parents[1])
"""The folder of the package: a `JunctionWarning` names the first line of code outside it."""

_AROUND = 40
"""Points in each loop of a loft that `mesh` makes. A display setting, not physics, with no
source in the corpus: the loft is for pictures and the thickness gates, not for a solver."""


@dataclass(frozen=True, eq=False)
class Mesh:
    """The mesh of a craft. `lattices` and `lofts` are read-only mappings by part name.

    `shape_id` is the shape id of the craft that the mesh was made from (`Craft.ids.shape`,
    design 6.6): the mesh reads the shape layer only, so it is good for each craft with that
    shape. This is also true with an import report: the gate `source_position` compares the
    `part_id` of the report with `part_shape_id(part)`, the entry of the part in the shape layer.
    The rows of that gate are of the import report that the mesh was made with. `code_id` is
    the code id (`hs.code_id`) of the code that made it. `solve` is the solve that it was made
    with, and `part_meshes` holds the counts of each lifting part by part name,
    in the order of the craft (`Solve.part`: the given counts, else the rule). `import_report`
    is the import report that the gates read, or None. `junctions` holds a record of each junction
    that has the wake rule, and `junction_notes` tells each junction end that has no record and
    why (design 19.23, rules E and F; `hydrosandbox.mesh.junctions.snap_joined_ends`).
    `snapped_ends` holds `(part, end, other)` for each junction end that the foot snap moved
    onto the lattice of the other part, with a record or with a note only (ruling R16 of the
    plan: the health line of `wake_core` 0 reads it).
    `of(part)`, `loft_of(part)` and `shape_of(part)` take the part object: a part of the craft
    that the mesh was made from, an equal part, or a part with the same entry in the shape layer
    (`part_shape_id`: a part of another craft with this shape). `shape_of(part)` gives the shape
    that the mesh was made from: `part.shape.sampled(solve.sampling)`, asked one time for each
    lifting part (`Shape.sampled`, ruling W13 of the stage 3 plan). Each reader that has a mesh
    reads that shape, not `part.shape`. They refuse a part with that name
    and another shape (`UnknownKeys`). A mesh does not know the axes of a craft file: give a part
    of a craft in other axes as the craft holds it (`craft.part(name)`, in body axes). `_parts`
    holds the parts that the mesh was made from, by name (empty: the name only), and `_shapes`
    the shape of each lifting part that the mesh was made from (not in `made_by` and in no
    document). A mesh is a computed value: it compares and hashes by identity.
    """

    shape_id: str
    code_id: str
    solve: Solve
    part_meshes: Mapping[str, PartMesh]
    lattices: Mapping[str, LatticeMesh]
    lofts: Mapping[str, Loft]
    report: GateReport
    import_report: ImportReport | None
    junctions: tuple[Junction, ...]
    junction_notes: tuple[str, ...]
    snapped_ends: tuple[tuple[str, int, str], ...]
    _parts: Mapping[str, Foil | Strut | Pod] = field(default_factory=dict[str, Foil | Strut | Pod],
                                                     repr=False)
    _shapes: Mapping[str, Shape] = field(default_factory=dict[str, Shape], repr=False)

    def __post_init__(self) -> None:
        object.__setattr__(self, "part_meshes", MappingProxyType(dict(self.part_meshes)))
        object.__setattr__(self, "lattices", MappingProxyType(dict(self.lattices)))
        object.__setattr__(self, "lofts", MappingProxyType(dict(self.lofts)))
        object.__setattr__(self, "_parts", MappingProxyType(dict(self._parts)))
        object.__setattr__(self, "_shapes", MappingProxyType(dict(self._shapes)))
        # The shape id of each held part (`part_shape_id`), kept at its first use by `_name_of`.
        # Not a field: not in `made_by` or a document. 9 parts of the MiniPOC take about 47 ms,
        # so the mesh does not make them before a part needs them.
        object.__setattr__(self, "_held_shape_ids", {})

    @property
    def made_by(self) -> dict[str, str]:
        """What made the mesh: the shape id of the craft (`Craft.ids.shape`), the mesh id of the
        solve (`Solve.mesh_id`) and the code id (`hs.code_id`) (design 6.6, 6.7)."""
        return {"shape": self.shape_id, "mesh": self.solve.mesh_id, "code": self.code_id}

    def of(self, part: LiftingPart) -> LatticeMesh:
        """The lattice of `part`. Raise `UnknownKeys` with the nearest name if there is none,
        and for a part with that name and another shape (class docstring)."""
        return _lookup("lattice", self.lattices, self._name_of("of", part))

    def loft_of(self, part: Foil | Strut | Pod) -> Loft:
        """The loft of `part`. Raise `UnknownKeys` with the nearest name if there is none,
        and for a part with that name and another shape (class docstring)."""
        return _lookup("loft", self.lofts, self._name_of("loft_of", part))

    def shape_of(self, part: LiftingPart) -> Shape:
        """The shape that the lattice and the loft of `part` were made from: the shape that the
        mesh read (`part.shape.sampled(solve.sampling)`, `Shape.sampled`). Raise `UnknownKeys`
        with the nearest name if there is none (a pod), and for a part with that name and another
        shape (class docstring)."""
        return _lookup("shape", self._shapes, self._name_of("shape_of", part))

    def _name_of(self, call: str, part: Foil | Strut | Pod) -> str:
        """The name of `part` when the mesh takes it: the part that the mesh was made from, an
        equal part, or a part with the same entry in the shape layer. Else `UnknownKeys`."""
        name = part.name
        held = self._parts.get(name)
        if held is None or held is part or held == part:
            return name
        # The shape id of a part is in the document module, a higher layer: import it here, in
        # the function, as the gate `source_position` does.
        from hydrosandbox.project.document import part_shape_id

        kept: dict[str, str] = self._held_shape_ids  # pyright: ignore[reportAttributeAccessIssue]
        if name not in kept:
            kept[name] = part_shape_id(held)
        if kept[name] == part_shape_id(part):
            return name
        raise UnknownKeys(
            f"mesh: {call}: the given part {name!r} is not the part {name!r} that the mesh was "
            f"made from (same name, other shape); give craft.part({name!r}). A craft in other "
            "axes holds its parts in body axes, and a mesh does not know the axes of a craft "
            "file: the part as the file writes it is not a key",
            data={"owner": "mesh", "unknown": [name], "known": list(self._parts)},
        )


def check_shape(caller: str, mesh: Mesh, craft: Craft, site: str) -> None:
    """Refuse a mesh that was made for another shape: its shape id is not the shape id of
    `craft` (`Craft.ids.shape`, design 6.6). The error names the shape layer and says what it
    holds. An edit of another layer (a mass, a joint, a propeller, a radar, an actuator) keeps
    the mesh good."""
    shape = craft.ids.shape
    if mesh.shape_id != shape:
        raise refused(
            caller,
            f"the mesh was made for the shape {mesh.shape_id}, not for the shape of "
            f"{craft.name!r} ({shape}): the shape layer differs (a section, a pod, the place or "
            "the hinge of a flap, a junction, or the joint or mount of a foil, a strut or a "
            "pod); make the mesh of this craft",
            site,
            field="mesh",
            layer="shape",
            mesh_shape=mesh.shape_id,
            craft_shape=shape,
        )


def mesh(
    craft: Craft, solve: Solve, *, import_report: ImportReport | None = None,
    store: Store | None = None,
) -> Mesh:
    """Make the mesh of `craft` with the mesh settings of `solve`. Raise `GateFailed` when a
    gate fails.

    `store`: the store of the kept results (`hs.store.Store(folder)`), or None. A shape that is
    costly to ask keeps its samples in it (`Shape.sampled`: a solid part keeps the read of its
    file and its cuts; `hydrosandbox.cad.solid_file`), so a second process with a store of the
    same folder does not make them again. With no store they are kept in memory only.

    With `import_report`, the gate `source_position` runs on each lifting part that it names.
    The error data is `report.document()` of the gate report. An import report that names a
    part that is not a lifting part of the craft raises `InvalidDefinition`.
    """
    made = mesh_unchecked(craft, solve, import_report=import_report, store=store)
    failed = made.report.failed()
    if failed:
        head = (
            f"mesh of craft {craft.name!r}: {len(failed)} gate result(s) failed, craft "
            f"declared at {craft.declared_at}, solve declared at {solve.declared_at}"
        )
        lines = [head]
        lines += [f"  {result.name} on {result.part}: {result.message}" for result in failed]
        raise GateFailed("\n".join(lines), data=made.report.document())
    return made


def mesh_unchecked(
    craft: Craft, solve: Solve, *, import_report: ImportReport | None = None,
    store: Store | None = None,
) -> Mesh:
    """Make the mesh of `craft` with the mesh settings of `solve` and run the gates. Do not
    raise when a gate fails.

    The junctions are declared (`ends_on`, design 6.3; `hydrosandbox.mesh.junctions`). The
    lattice of each lifting part gets the junction places on the part: hard points of its strip
    layout (design 19.13, item 1). It also gets its joined ends: no free tip width there (design
    19.17, rule A). The nodes of each joined end move onto the lattice of the other part before
    the gates (design 19.23, rule F; `snap_joined_ends`): the gates see the moved lattices. A
    declared end that is too far from its other part is refused (`InvalidDefinition`). An end
    that is near another part and is not declared gives a `JunctionWarning` (Python `warnings`):
    it is a free tip.

    With `import_report`, the gate `source_position` runs on each lifting part that it names.
    An import report that names a part that the craft does not have, or a part that is not a
    lifting part, raises `InvalidDefinition`: a gate row for such a part would hide the fault.
    A `solve` whose `parts` names a part that is not a lifting part of the craft raises
    `UnknownKeys` (`hydrosandbox.mesh.solve.check_parts`). `store`: as for `mesh`.
    """
    _named(craft, import_report)
    lifting = craft.lifting_parts()
    shapes = sampled_shapes(lifting, solve, store=store)
    counts = _part_meshes(craft, solve, shapes)
    junctions = declared_junctions(lifting, shapes=shapes, tolerance=solve.loft_tolerance)
    for text in junctions.free:
        warnings.warn(text, JunctionWarning, skip_file_prefixes=(_PACKAGE,))
    made, records, notes, snapped_ends = _snapped(lifting, counts, junctions, shapes)
    lofts: dict[str, Loft] = {}
    for part in craft.parts:
        if isinstance(part, Foil | Strut):
            shape = shapes[part.name]
            eta = loft_eta(shape, made[part.name], solve.loft_tolerance)
            lofts[part.name] = loft(part, around=_AROUND, eta=eta, shape=shape)
        elif isinstance(part, Pod):
            lofts[part.name] = loft(part, around=_AROUND)

    results: list[GateResult] = []
    for part in craft.parts:
        if isinstance(part, Pod):
            results.append(loft_volume_positive(lofts[part.name]))
        if not isinstance(part, Foil | Strut):
            continue
        lat = made[part.name]
        shape = shapes[part.name]
        others = [other for name, other in made.items() if name != part.name]
        results += [
            loft_volume_positive(lofts[part.name]),
            loft_min_thickness(part, lofts[part.name], shape=shape),
            chordwise_min(lat),
            ring_aspect(part, lat, counts[part.name], shape=shape),
            ring_min_width(part, lat, junctions.places(part.name), shape=shape),
        ]
        clearance = junction_clearance(lat, others, junctions.touches)
        if clearance is not None:
            results.append(clearance)
        results += [normals(part, lat, shape=shape), step_ratio(lat, solve)]
        deviation = None if import_report is None else import_report.of(part)
        if deviation is not None:
            results.append(source_position(part, deviation, shape=shape))
        distance = source_distance(part, shape, solve)
        if distance is not None:
            results.append(distance)
    return Mesh(
        shape_id=craft.ids.shape,
        code_id=code_id(),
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
        _parts={part.name: part for part in craft.parts if isinstance(part, Foil | Strut | Pod)},
        _shapes=shapes,
    )


def lattices(
    craft: Craft, solve: Solve, *, shapes: Mapping[str, Shape] | None = None
) -> dict[str, LatticeMesh]:
    """The lattice of each lifting part of `craft` with the counts of `solve` (`Solve.part`),
    by part name, in the order of the parts of the craft (`craft.lifting_parts()`): the lattices
    of `mesh` and `mesh_unchecked`. Each lattice gets the junction places on its part
    (`hydrosandbox.mesh.junctions`), hard points of its strip layout (design 19.13, item 1),
    and the joined ends of its part, with no free tip width (design 19.17, rule A). The nodes
    of each joined end are on the lattice of the other part (design 19.23, rule F;
    `snap_joined_ends`). It gives no `JunctionWarning`: `mesh` does. The lattices are made
    from the shapes that the mesh reads (`Shape.sampled`): `shapes` holds them by part name
    (`sampled_shapes`, for a reader that also reads the shapes); None asks them here."""
    lifting = craft.lifting_parts()
    shapes = sampled_shapes(lifting, solve) if shapes is None else shapes
    junctions = declared_junctions(lifting, shapes=shapes, tolerance=solve.loft_tolerance)
    return _snapped(lifting, _part_meshes(craft, solve, shapes), junctions, shapes)[0]


def sampled_shapes(
    lifting: Sequence[LiftingPart], solve: Solve, *, store: Store | None = None
) -> dict[str, Shape]:
    """The shape that the mesh reads for each part of `lifting`, by part name:
    `part.shape.sampled(solve.sampling, store=store)` (`Shape.sampled`, ruling W13 of the stage
    3 plan), asked one time for each part. A value that is not a `Shape` is refused
    (`InvalidDefinition`)."""
    shapes: dict[str, Shape] = {}
    for part in lifting:
        shape = part.shape.sampled(solve.sampling, store=store)
        if not isinstance(shape, Shape):  # pyright: ignore[reportUnnecessaryIsInstance]
            raise refused(
                part.shape.owner,
                f"the shape gives a {type(shape).__name__} for the sampling of the solve, not a "
                "Shape",
                part.declared_at,
                field="shape",
            )
        shapes[part.name] = shape
    return shapes


def _part_meshes(
    craft: Craft, solve: Solve, shapes: Mapping[str, Shape]
) -> dict[str, PartMesh]:
    """The counts of each lifting part of `craft` (`Solve.part`, on the shape of `shapes`), by
    part name, in the order of the parts of the craft (`craft.lifting_parts()`). A name of
    `solve.parts` that is not a lifting part raises `UnknownKeys`."""
    check_parts(solve, craft)
    return {
        part.name: part_counts(solve, part, lambda part=part: shapes[part.name])
        for part in craft.lifting_parts()
    }


def _snapped(
    lifting: tuple[LiftingPart, ...],
    counts: Mapping[str, PartMesh],
    junctions: Junctions,
    shapes: Mapping[str, Shape],
) -> tuple[
    dict[str, LatticeMesh], tuple[Junction, ...], tuple[str, ...], tuple[tuple[str, int, str], ...]
]:
    """`lattices` with the records, the notes and the snapped ends of `snap_joined_ends`."""
    built = {
        part.name: lattice(
            part,
            counts[part.name],
            junctions=junctions.places(part.name),
            joined_ends=junctions.joined(part.name),
            shape=shapes[part.name],
        )
        for part in lifting
    }
    return snap_joined_ends(lifting, built, junctions, shapes=shapes)


def loft_eta(shape: Shape, lat: LatticeMesh, tolerance: float) -> NDArray[np.float64]:
    """The loft stations of a lifting part with the shape `shape` (the shape that the mesh reads)
    and the lattice `lat`: each own station of the shape (`Shape.stations`), each break of the
    shape (`Shape.breaks`, design 6.2), each lattice station and the two tips (design 19.13, item
    5). With a tip inset the lattice ends inside each free tip; the loft keeps the full span
    (design 19.11, item 1a; design 19.17, rule A). Two stations nearer than `SAME_ETA` are one,
    and a station nearer than `SAME_ETA` to a tip is the tip, so that the loft has no band of
    zero width. A shape that is not typed then gets the places of `tolerance_eta` on the loops
    of the loft (`tolerance`: `hs.Solve.loft_tolerance`, a fraction of the mean chord; design
    6.2): the corners, the steps of the airfoil, a band at each jump of the surface, and places
    until the straight blend of two neighbour loops is within the tolerance at their middle. A
    typed shape gets no place by it."""
    breaks = np.array([item.eta for item in shape.breaks], dtype=np.float64)
    values = np.sort(np.concatenate((shape.stations, breaks, lat.eta)))
    inner = values[(values > SAME_ETA) & (values < 1.0 - SAME_ETA)]
    kept: list[float] = [0.0]
    for value in inner:
        if value - kept[-1] > SAME_ETA:
            kept.append(float(value))
    if 1.0 - kept[-1] <= SAME_ETA:
        kept.pop()
    kept.append(1.0)
    return tolerance_eta(shape, np.array(kept, dtype=np.float64), loop_points(shape, _AROUND),
                         tolerance, surface="the loft")


def _named(craft: Craft, report: object) -> None:
    """Refuse an import report that is not an `ImportReport`, or that names a part that is not a
    lifting part of `craft`."""
    if report is None:
        return
    if not isinstance(report, ImportReport):
        raise InvalidDefinition(
            f"mesh: import_report is {type(report).__name__}, give an ImportReport or None",
            data={"field": "import_report", "type": type(report).__name__},
        )
    names = list(craft.part_names())
    lifting = [part.name for part in craft.lifting_parts()]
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
        f"mesh: the import report ({report.kind}) does not match craft {craft.name!r}: "
        f"{'; '.join(faults)}; the report is declared at {report.declared_at}",
        data={
            "craft": craft.name,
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
