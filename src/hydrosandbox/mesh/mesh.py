"""The mesh of a craft: a lattice of each lifting part, a loft of each foil, strut and pod, and
the report of the build gates.

`mesh` raises `GateFailed` when a gate fails. `mesh_unchecked` builds the same mesh and does not
raise. A gate never changes the mesh. The gate `source_distance` runs on each lifting part
whose sampled shape is not its source (the blend of a solid part, design 6.1).

With a store, a mesh is kept in the memory of the store, of the kind `KIND` (design 6.7;
memory only, no disk form). Its key is the shape id of the craft (`Craft.ids.shape`), the mesh id
of the solve (`Solve.mesh_id`) and the code id (`hs.code_id`). The ids hold 9 significant digits:
two crafts that differ below the 9th digit of a value of the shape layer get one kept mesh.
"""

from __future__ import annotations

import dataclasses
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
from hydrosandbox.errors import GateFailed, JunctionWarning, UnknownKeys, nearest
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
from hydrosandbox.mesh.junctions import (
    Junction,
    Junctions,
    declared_junctions,
    snap_joined_ends,
)
from hydrosandbox.mesh.lattice import SAME_ETA, LatticeMesh, lattice
from hydrosandbox.mesh.loft import Loft, loft, loop_points, tolerance_eta
from hydrosandbox.mesh.solve import PartMesh, Solve, check_parts, part_counts
from hydrosandbox.store import Store, key_of

KIND = "mesh"
"""The kind of a kept mesh in a `Store` (`hydrosandbox.store.NEW_KINDS`): in memory only
(no disk form)."""

MESH_IDS = ("shape", "mesh", "code")
"""The names of the ids in the `made_by` of a mesh (`Mesh.made_by`), in this order: the shape
id of the craft, the mesh id of the solve and the code id. `hs.status` compares these ids."""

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
    shape. `code_id` is the code id (`hs.code_id`) of the code that made it. `solve` is the
    solve of the call that gave the mesh (`mesh`, `mesh_unchecked`): it has the mesh id of the
    mesh. `made_with` is the solve that the mesh was made with (the private field
    `_made_with`): it has the mesh settings of the build. `part_meshes` holds the counts of
    each lifting part by part name, in the order of the craft (`Solve.part`: the
    given counts, else the rule). `junctions` holds a record of each junction that has the wake
    rule, and
    `junction_notes` tells each junction end that has no record and why (design 19.23, rules E
    and F; `hydrosandbox.mesh.junctions.snap_joined_ends`).
    `snapped_ends` holds `(part, end, other)` for each junction end that the foot snap moved
    onto the lattice of the other part, with a record or with a note only (ruling R16 of the
    plan: the health line of `wake_core` 0 reads it).
    `build_notes` holds the build notes of the shapes of the lifting parts (`Shape.build_notes`,
    the shapes that the mesh reads), in the order of the craft, each with its part name first
    (`"elevator: the joint of ..."`). A craft with no note has none (the class default `()`, so a
    kept mesh of an earlier code also reads `()`). The report tells them (`GateReport`).
    `of(part)`, `loft_of(part)` and `shape_of(part)` take the part object: a part of the craft
    that the mesh was made from, an equal part, or a part with the same entry in the shape layer
    (`part_shape_id`: a part of another craft with this shape). `shape_of(part)` gives the shape
    that the mesh was made from: `part.shape.sampled(solve.sampling)`, asked one time for each
    lifting part (`Shape.sampled`, ruling W13 of the stage 3 plan). Each reader that has a mesh
    reads that shape, not `part.shape`. They refuse a part with that name
    and another shape (`UnknownKeys`). A mesh does not know the axes of a craft file: give a part
    of a craft in other axes as the craft holds it (`craft.part(name)`, in body axes). `_parts`
    holds the parts of the craft of the call that gave the mesh, by name (empty: the name
    only), and `_shapes` the shape of each lifting part that the mesh was made from (not in
    `made_by` and in no document). `_free_ends` holds the text of each `JunctionWarning` of the
    build (an end near another part with no `ends_on`): a kept mesh gives these warnings again
    at each call of `mesh`, with the site of the part of the caller (not in `made_by` and in no
    document). A mesh is a computed value:
    it compares and hashes by identity.

    A kept mesh (`mesh_unchecked` with a store) given to a second caller holds the solve and the
    parts of that caller (`solve`, `_parts`), and shares all else with the kept mesh: the
    lattices, the lofts, the shapes, the counts, the junctions, the gate report and the warning
    texts (the same objects: a kept mesh is not copied). So `solve` is always the solve of
    the call that gave the mesh: it has the mesh id of the key, but a mesh setting of it can
    differ from that of the build below the 9th significant digit. `_made_with` stays the solve
    of the build: it has the settings of the build, and `made_by` and the check of
    the mesh settings of `hs.build` read it.
    """

    shape_id: str
    code_id: str
    solve: Solve
    part_meshes: Mapping[str, PartMesh]
    lattices: Mapping[str, LatticeMesh]
    lofts: Mapping[str, Loft]
    report: GateReport
    junctions: tuple[Junction, ...]
    junction_notes: tuple[str, ...]
    snapped_ends: tuple[tuple[str, int, str], ...]
    build_notes: tuple[str, ...] = ()
    _parts: Mapping[str, Foil | Strut | Pod] = field(default_factory=dict[str, Foil | Strut | Pod],
                                                     repr=False)
    _shapes: Mapping[str, Shape] = field(default_factory=dict[str, Shape], repr=False)
    _free_ends: tuple[str, ...] = field(default=(), repr=False)
    _made_with: Solve | None = field(default=None, repr=False)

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
    def made_with(self) -> Solve:
        """The solve that the mesh was made with (`_made_with`; `solve` for a mesh made with no
        `_made_with`). For a kept mesh given to another call it is the solve of the first call,
        not `solve`: read only its mesh settings."""
        return self.solve if self._made_with is None else self._made_with

    @property
    def made_by(self) -> dict[str, str]:
        """What made the mesh: the shape id of the craft (`Craft.ids.shape`), the mesh id of the
        solve that it was made with (`made_with`, `Solve.mesh_id`) and the code id
        (`hs.code_id`) (design 6.6, 6.7)."""
        made_by = {"shape": self.shape_id, "mesh": self.made_with.mesh_id, "code": self.code_id}
        assert tuple(made_by) == MESH_IDS, "the ids of a mesh follow MESH_IDS"
        return made_by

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
        # the function.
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
    craft: Craft, solve: Solve, *, store: Store | None = None,
) -> Mesh:
    """Make the mesh of `craft` with the mesh settings of `solve`. Raise `GateFailed` when a
    gate fails.

    `store`: the store of the kept results (`hs.store.Store(folder)`), or None. A shape that is
    costly to ask keeps its samples in it (`Shape.sampled`: a solid part keeps the read of its
    file and its cuts; `hydrosandbox.cad.solid_file`), so a second process with a store of the
    same folder does not make them again. With no store they are kept in memory only. With a
    store the mesh itself is kept in the memory of the store (`mesh_unchecked`): a second call
    with a craft of the same shape id and a solve of the same mesh id makes nothing, and raises
    `GateFailed` again if a gate of the kept mesh failed. Its mesh holds the solve and the parts
    of this call and shares the arrays and the report of the kept mesh (`Mesh` docstring); with
    the same solve and part objects it is the kept mesh itself. Two solves whose mesh settings
    differ below the 9th significant digit share one kept mesh (one mesh id);
    `hs.build` refuses the one whose mesh id, `dt_s`, reference speed or speed range differ
    exactly from those of the solve that made it (`Mesh.made_with`); other settings are taken
    from the first solve. To get a mesh of the second solve, make it with no store.

    The error data is `report.document()` of the gate report.
    """
    made = mesh_unchecked(craft, solve, store=store)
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
    craft: Craft, solve: Solve, *, store: Store | None = None,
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

    A `solve` whose `parts` names a part that is not a lifting part of the craft raises
    `UnknownKeys` (`hydrosandbox.mesh.solve.check_parts`).

    `store`: as for `mesh`. With a store the mesh is kept in its memory, of the kind `KIND`
    (`Store.hold`; module docstring): the key is the shape id of `craft`, the mesh id of
    `solve` and the code id. A mesh with a failed gate is kept too (the gate report is a part of
    the mesh). A call whose key is kept makes nothing. It gives a mesh that holds `solve` and
    the parts of `craft` and shares the lattices, the lofts, the shapes, the junctions, the gate
    report and the warning texts of the kept mesh (no array is copied); when `solve` and the
    parts of `craft` are the objects of the kept mesh, it gives the kept mesh itself. So
    `Mesh.solve` is `solve`, also for its flow and viscous settings.
    It gives the `JunctionWarning` of each free end again, with the texts of the build and the
    site of the part of `craft` (`declared_at`), not the site of the first craft.
    With the code id `"no-source"` the store keeps nothing (`hydrosandbox.store`): each call
    makes the mesh.
    """
    key = key_of(KIND, craft.ids.shape, solve.mesh_id, code_id()) if store is not None else ""
    if store is not None:
        kept = store.held(KIND, key)
        if isinstance(kept, Mesh):
            for text in _sited(kept, craft):
                warnings.warn(text, JunctionWarning, skip_file_prefixes=(_PACKAGE,))
            return _for_caller(kept, craft, solve)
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

    build_notes = tuple(f"{part.name}: {note}" for part in lifting
                        for note in shapes[part.name].build_notes)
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
        distance = source_distance(part, shape, solve)
        if distance is not None:
            results.append(distance)
    made_mesh = Mesh(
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
            build_notes,
        ),
        junctions=records,
        junction_notes=notes,
        snapped_ends=snapped_ends,
        build_notes=build_notes,
        _parts=_meshed_parts(craft),
        _shapes=shapes,
        _free_ends=junctions.free,
        _made_with=solve,
    )
    if store is not None:
        store.hold(KIND, key, made_mesh, craft=craft.name, label=KIND,
                   made_by=made_mesh.made_by)
    return made_mesh


def _sited(kept: Mesh, craft: Craft) -> tuple[str, ...]:
    """The warning texts of `kept` (`_free_ends`), each with the site of the part of `craft` in
    place of the site of the part of the first craft (a text ends with `; declared at <site>`,
    `hydrosandbox.mesh.junctions`). A text whose end names no held part stays as it is."""
    parts = _meshed_parts(craft)
    texts: list[str] = []
    for text in kept._free_ends:
        for name, part in kept._parts.items():
            tail = f"; declared at {part.declared_at}"
            if name in parts and text.endswith(tail):
                text = f"{text.removesuffix(tail)}; declared at {parts[name].declared_at}"
                break
        texts.append(text)
    return tuple(texts)


def _meshed_parts(craft: Craft) -> dict[str, Foil | Strut | Pod]:
    """The foils, struts and pods of `craft` by name: the parts of a mesh (`Mesh._parts`)."""
    return {part.name: part for part in craft.parts if isinstance(part, Foil | Strut | Pod)}


def _for_caller(kept: Mesh, craft: Craft, solve: Solve) -> Mesh:
    """The kept mesh `kept` for the caller with `craft` and `solve` (`Mesh`
    docstring): `kept` itself when `solve` and the parts of `craft` are the objects that it holds;
    else a new `Mesh` that holds `solve` and the parts of `craft` and shares all else of `kept`
    (the same lattice, loft, shape, junction and report objects, the same warning texts and the
    same `_made_with`; no array is copied). The key of `kept` holds the mesh id of `solve` and
    the shape id of `craft`: so the mesh settings of `solve` are those of `kept.made_with`, and
    each part of `craft` has the shape entry of the part of `kept` with its name."""
    parts = _meshed_parts(craft)
    held = kept._parts
    if solve is kept.solve and parts.keys() == held.keys() and all(
            part is held[name] for name, part in parts.items()):
        return kept
    return dataclasses.replace(kept, solve=solve, _parts=parts)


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
    return snapped_lattices(craft, solve, shapes=shapes)[0]


def snapped_lattices(
    craft: Craft, solve: Solve, *, shapes: Mapping[str, Shape] | None = None
) -> tuple[dict[str, LatticeMesh], tuple[Junction, ...]]:
    """`lattices` and the junction records of the foot snap (`Mesh.junctions`), for a reader
    that tells them with no mesh (`hs.describe`)."""
    lifting = craft.lifting_parts()
    shapes = sampled_shapes(lifting, solve) if shapes is None else shapes
    junctions = declared_junctions(lifting, shapes=shapes, tolerance=solve.loft_tolerance)
    made, records, _, _ = _snapped(lifting, _part_meshes(craft, solve, shapes), junctions, shapes)
    return made, records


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


def _lookup[T](kind: str, items: Mapping[str, T], name: str) -> T:
    if name in items:
        return items[name]
    near = nearest(name, items)
    hint = f"; did you mean {near}?" if near is not None else ""
    raise UnknownKeys(
        f"mesh has no {kind} for the part {name}{hint}",
        data={"owner": "mesh", "unknown": [name], "nearest": near, "known": list(items)},
    )
