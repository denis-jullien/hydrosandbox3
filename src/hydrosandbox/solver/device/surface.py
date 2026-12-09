"""The negative image of the calm-water plane on the device (free-surface design 5.1, 5.2, 5.7
and 7): the twin of `reference.image` in the step and the captive case. The kernels are in
`_surface_kernels`.

Sources of the image: `young2003` §4 eq. 19-21, `walree1999` eq. 4.35/4.36 and 4.56-4.58,
`godo2023` §2.6 eq. 11, `faltinsen2005` §6.8.2 (design 5.2; `reference.image` gives them). The
velocity of the image of a set of sources at `x` is `-M v(x~)`, with `x~` the mirror point and
`M` the reflection (`solver.surface`). It is exact Biot-Savart on the mirror, not a quadrature.

On the device (design 7) the pose of the step is four values of the pinned inputs
(`geometry.StepInputs.surface`: `z0_m` and `down`). `launch_mirror` runs after
`geometry.launch_geometry`: it writes the mirror points of the collocation points and of the
segment middles and the normals of the image `-(M n)` into arrays of `SurfaceArrays` (made at
build). Each velocity sum then runs a second time on the mirror points and adds `-M` times its
result into the same output (`velocity.launch_induced`, `velocity.launch_wake_induced` and
`junction.launch_patch_velocity` with `image=`); the matrix gets `launch_image_matrix`, and the
patch columns and the straight wake columns of a captive case run again on the mirror points
with the image normals (they add). A mirror point keeps the part and the core radius of its
real point, and has no own segments (as in `reference.loads`).

The free wake nodes exist only in the free wake phase: `free.launch_free` writes their mirror
points after the list of the active nodes, and with the image moves them with the rule of design
5.7 (`plane_shift`: a node that ends above the plane goes on the plane and is counted). The
count `SurfaceArrays.on_plane` goes into the packed output of the step.

The cut of the lifting parts at the plane (design 5.3 as amended on 2026-12-08, the twin of
`reference.cut`; stage 5 plan task 5). `launch_cut` runs first in the step and in the captive
case, before `geometry.launch_geometry`: from the pose of each rigid group against the plane
(`write_cut_plane`, fp64 on the host) it makes, on the device, the rest arrays of the step
(`CutArrays`): the arrays of the layout with each crossed strut laid out over its wetted span,
the dry flag and the wet area of each ring, and the wet fraction and the wet width of each
strip. The engine gives the geometry kernels a view of the layout with these arrays
(`cut_layout`), so they move the laid-out points with the joints as they move the points of
the layout: the velocity of a laid-out point is that of the same lattice point (`rotation_rate
x0 + position_rate`, rule 6 of `reference.cut`), the aft corners and the new wake row start at
the new trailing-edge nodes (rule 7), and the layout is made one time in a step. The image then
sees the laid-out points (`launch_mirror` comes after the geometry). A dry ring gets an
identity row and a zero column (`launch_dry_matrix`, after the last add to the matrix), a zero
right side before each solve and a zero circulation after it (`launch_dry`). The flags of the
health lines and the strip fractions go into the packed output (`cut_values`, `cut_health`).

The depths, the waterline and the laid-out nodes are made in fp64 (the pose of `StepInputs` is
fp32, about 3e-8 m at a depth of 0.3 m: a plane 1e-9 m from a ring edge would give another dry
set than the reference); the outputs are cast to fp32. A row that the cut does not change keeps
the bits of the layout, so with no part at the plane the step is that of the image only.

A stated limit (controller ruling (c) of 2026-12-09): within about 1 mm of the plane the loads
leave the run band of the reference (1e-4), with the same dry set and a converged solve. Measured
(force error of the captive case against the depth of the shallowest wet foil corner; the table
and its probes are in `tests/solver/device/test_cut_twin.py`): 8.3 mm 3.2e-7; 1.1 mm 3.5e-5;
0.23 to 0.31 mm with the struts in the zero form 1.5e-4 (cause not shown); 0.35 to 0.74 mm with
the struts laid out over a wet span of about 1 mm 8.3e-4 to 1.5e-2. The cause of the last group
is shown, and it is a defect of the cut form on both engines (a decision for the owner): the
root ring keeps its snapped junction corners (about 7 mm along the chord from the lattice grid
from which the node lines are laid out), so with a wet span of about 1 mm its leading segment
folds back over that of the ring above it, and the two engines meet a pair of segments 1e-8 m
apart: the fp64 reference keeps it (2e4 m/s), the fp32 device cuts it off. These poses have the
lines `FOIL_CUTS_SURFACE` and/or `SHALLOW_PART`: outside the linear free-surface model.
"""

from __future__ import annotations

import dataclasses
from dataclasses import dataclass
from typing import Any

import numpy as np
import warp as wp
from numpy.typing import NDArray

from hydrosandbox.solver.device._surface_kernels import (
    FOIL_FLAG,
    SHALLOW_FLAG,
    STRUT_FLAG,
    cut_parts,
    cut_rows,
    dry_matrix,
    dry_values,
    influence_image,
    mirror_listed,
    mirror_points,
    put_count,
)
from hydrosandbox.solver.device.arrays import DeviceLayout, floats, ints
from hydrosandbox.solver.device.geometry import StepGeometry, StepInputs
from hydrosandbox.solver.device.velocity import check_active_list
from hydrosandbox.solver.layout import Layout
from hydrosandbox.solver.reference.cut import (
    FOIL_CUTS_SURFACE,
    SHALLOW_CHORDS,
    SHALLOW_PART,
    STRUT_CUTS_SURFACE,
    WET_SPAN_FLOOR,
)
from hydrosandbox.solver.surface import Pose


@dataclass(frozen=True, eq=False)
class SurfaceArrays:
    """The arrays of the image (made at build by `surface_arrays`). R rings, M bound segments,
    N free wake nodes (0 with no free wake).

    - `pose` (4,) fp32: the pose of the step, `z0_m` and `down` (the view
      `StepInputs.surface` of the engine; `write_inputs` writes it).
    - `collocation` (R,) vec3: the mirror points of the collocation points.
    - `normals` (R,) vec3: the normals of the image, `-(M n)`.
    - `middle` (M,) vec3: the mirror points of the segment middles.
    - `nodes` (N,) vec3: the mirror points of the active free wake nodes; `shift` (N,) vec3: the
      move of each active node with the rule of design 5.7. Written at the active nodes only.
    - `on_plane` (1,) int32: the count of the free nodes put on the plane in the step (set to 0
      by `launch_mirror`).
    """

    pose: wp.array
    collocation: wp.array
    normals: wp.array
    middle: wp.array
    nodes: wp.array
    shift: wp.array
    on_plane: wp.array


def surface_arrays(dl: DeviceLayout, inputs: StepInputs, nodes: int, device: Any
                   ) -> SurfaceArrays:
    """New arrays of the image for the layout `dl` and `nodes` free wake nodes, all 0, with the
    pose of `inputs` (`StepInputs.surface`)."""

    def vec3s(count: int) -> wp.array:
        return wp.zeros(count, dtype=wp.vec3, device=device)

    return SurfaceArrays(pose=inputs.surface, collocation=vec3s(dl.rings), normals=vec3s(dl.rings),
                         middle=vec3s(dl.segments), nodes=vec3s(nodes), shift=vec3s(nodes),
                         on_plane=wp.zeros(1, dtype=wp.int32, device=device))


def launch_mirror(dl: DeviceLayout, geometry: StepGeometry, out: SurfaceArrays,
                  device: Any) -> None:
    """One launch after `geometry.launch_geometry`: the mirror points of the collocation points
    and of the segment middles of `geometry` at the pose `out.pose`, the image normals, and
    `out.on_plane` set to 0."""
    if out.collocation.shape[0] != dl.rings or out.middle.shape[0] != dl.segments:
        raise ValueError("launch_mirror: out is not made for this layout (surface_arrays)")
    wp.launch(mirror_points, dim=dl.rings + dl.segments, device=device,
              inputs=[out.pose, geometry.collocation, geometry.normals, geometry.seg_middle],
              outputs=[out.collocation, out.normals, out.middle, out.on_plane])


def launch_mirror_listed(surface: wp.array, points: wp.array, index: wp.array | None,
                         count: wp.array | None, out: wp.array, device: Any) -> None:
    """The mirror points of `points` (N,) vec3 at the pose `surface` (4,) fp32, into `out` (N,)
    vec3, at the places of the list `index`, `count` (the active free nodes; None and None:
    each point, `velocity.check_active_list`)."""
    size = points.shape[0]
    if out.shape[0] != size:
        raise ValueError(f"launch_mirror_listed: out has the shape {out.shape}, not ({size},)")
    check_active_list("launch_mirror_listed", size, index, count)
    wp.launch(mirror_listed, dim=size, device=device, inputs=[surface, points, index, count],
              outputs=[out])


def launch_image_matrix(dl: DeviceLayout, geometry: StepGeometry, image: SurfaceArrays,
                        matrix: wp.array, device: Any) -> None:
    """Adds to `matrix` (R, R) fp32, after `velocity.launch_matrix`, the image of the bound
    rings of `geometry`: `-(M n_i) . v_j(x~_i)` (`reference.image.image_matrix`)."""
    rings = dl.rings
    if matrix.shape != (rings, rings):
        raise ValueError(f"launch_image_matrix: matrix has the shape {matrix.shape}, not "
                         f"{(rings, rings)}")
    wp.launch(influence_image, dim=(rings, rings), device=device,
              inputs=[image.collocation, image.normals, geometry.corners], outputs=[matrix])


def launch_put_count(image: SurfaceArrays, out: wp.array, offset: int, device: Any) -> None:
    """`out[offset]` gets the count of the free wake nodes put on the plane in the step."""
    wp.launch(put_count, dim=1, device=device, inputs=[image.on_plane, int(offset)],
              outputs=[out])


def surface_values(pose: Pose | None) -> NDArray[np.float64]:
    """The four input values of the pose (`StepInputs.surface`): `z0_m` and `down`; zeros for
    None (unbounded water: no kernel reads them)."""
    if pose is None:
        return np.zeros(4)
    return np.array([pose.z0_m, *np.asarray(pose.down, dtype=np.float64).reshape(3)])


@dataclass(frozen=True, eq=False)
class CutArrays:
    """The arrays of the cut at the plane (made at build by `cut_arrays`; module docstring). P
    parts, R rings, S strips, M bound segments, G rigid groups, N panel nodes and L node lines
    of the struts.

    Inputs: `plane_host` (4 G,) fp64, a pinned host array, and `plane_values` its numpy view
    (`write_cut_plane` writes them); `plane` (4 G,) fp64 on the device (`launch_cut` copies).

    Constants of the layout (fp64 rest points; int32 counts and indices): `part_strut`,
    `part_group`, `part_ring` (first ring), `part_rings` (count), `part_span` (n_span),
    `part_chord` (n_chord), `part_node` (first panel node of a strut, -1 for a foil),
    `part_line` (first node line of a strut, -1), `part_side` (first chordwise bound segment),
    `part_strip` (first strip), `part_floor` (the least wet span of ruling R10, m),
    `part_shallow` (0.25 of the mean chord, m) (P,); `seg_part` (M,); `corners64` (R, 4),
    `collocation64`, `normals64` (R,) vec3d, `area64` (R,); `nodes64` (N,) vec3d, the rest panel
    nodes of the struts (`Layout.lattice_of`), by node line; `eta64` (L,), the node-line
    parameters (`LatticeMesh.eta`). `rest`: the layout on the device (its fp32 arrays are the
    bits of a row that the cut does not change).

    Work: `mode`, `root` (P,) int32 (`_surface_kernels.cut_parts`); `new_eta` (N,) fp64,
    `new_nodes` (N,) vec3d.

    The rest arrays of the step (fp32; `cut_layout` puts them in a view of the layout):
    `corners` (R, 4), `collocation`, `normals` (R,) vec3, `area_m2` (R,) (the wet area, 0 for a
    dry ring), `dry` (R,) int32, `seg_start`, `seg_end` (M,) vec3, `te_nodes` (S, 2) vec3,
    `strip_point` (S,) vec3, `strip_width_m` (S,) (the width times the fraction), `strip_wet`
    (S,) (the wet fraction of `reference.cut.Cut.strip_wet`).

    Host: `part_names`, `strut_parts` (P,).
    """

    plane_host: wp.array
    plane_values: NDArray[np.float64]
    plane: wp.array
    part_strut: wp.array
    part_group: wp.array
    part_ring: wp.array
    part_rings: wp.array
    part_span: wp.array
    part_chord: wp.array
    part_node: wp.array
    part_line: wp.array
    part_side: wp.array
    part_strip: wp.array
    part_floor: wp.array
    part_shallow: wp.array
    seg_part: wp.array
    corners64: wp.array
    collocation64: wp.array
    normals64: wp.array
    area64: wp.array
    nodes64: wp.array
    eta64: wp.array
    rest: DeviceLayout
    mode: wp.array
    root: wp.array
    new_eta: wp.array
    new_nodes: wp.array
    corners: wp.array
    collocation: wp.array
    normals: wp.array
    area_m2: wp.array
    dry: wp.array
    seg_start: wp.array
    seg_end: wp.array
    te_nodes: wp.array
    strip_point: wp.array
    strip_width_m: wp.array
    strip_wet: wp.array
    part_names: tuple[str, ...]
    strut_parts: tuple[bool, ...]


def cut_arrays(layout: Layout, dl: DeviceLayout, device: Any) -> CutArrays:
    """The `CutArrays` of `layout` (`dl` on `device`), made one time at build."""
    parts = len(layout.part_names)
    groups = len(layout.group_frames)
    first_ring, ring_count, spans, chords, node_first, line_first = [], [], [], [], [], []
    side_first, strip_first, floor, shallow, group = [], [], [], [], []
    nodes: list[NDArray[np.float64]] = []
    etas: list[NDArray[np.float64]] = []
    count_nodes = count_lines = 0
    for index in range(parts):
        rings = np.flatnonzero(layout.ring_part == index)
        strips = np.flatnonzero(layout.strip_part == index)
        sides = np.flatnonzero(np.asarray(layout.seg_chordwise)
                               & (layout.ring_part[layout.seg_plus] == index))
        chord = int(layout.ring_chord_index[rings].max()) + 1
        first_ring.append(int(rings[0]))
        ring_count.append(len(rings))
        spans.append(len(strips))
        chords.append(chord)
        side_first.append(int(sides[0]) if len(sides) else -1)
        strip_first.append(int(strips[0]))
        group.append(int(layout.ring_group[rings[0]]))
        floor.append(WET_SPAN_FLOOR * float(np.min(layout.strip_width_m[strips])))
        shallow.append(SHALLOW_CHORDS * float(np.average(layout.strip_chord_m[strips],
                                                         weights=layout.strip_width_m[strips])))
        if layout.strut_parts[index]:
            lattice = layout.lattice_of(index)
            grid = np.asarray(lattice.nodes, dtype=np.float64)
            node_first.append(count_nodes)
            line_first.append(count_lines)
            nodes.append(grid.reshape(-1, 3))
            etas.append(np.asarray(lattice.eta, dtype=np.float64))
            count_nodes += grid.shape[0] * grid.shape[1]
            count_lines += grid.shape[0]
        else:
            node_first.append(-1)
            line_first.append(-1)
    all_nodes = np.concatenate(nodes) if nodes else np.zeros((1, 3))
    all_eta = np.concatenate(etas) if etas else np.zeros(1)
    plane_host = wp.zeros(4 * groups, dtype=wp.float64, device="cpu", pinned=True)

    def doubles(values: Any) -> wp.array:
        return wp.array(np.asarray(values, dtype=np.float64), dtype=wp.float64, device=device)

    def points(values: Any) -> wp.array:
        return wp.array(np.asarray(values, dtype=np.float64), dtype=wp.vec3d, device=device)

    return CutArrays(
        plane_host=plane_host,
        plane_values=np.asarray(plane_host.numpy(), dtype=np.float64),
        plane=wp.zeros(4 * groups, dtype=wp.float64, device=device),
        part_strut=ints([1 if strut else 0 for strut in layout.strut_parts], device),
        part_group=ints(group, device),
        part_ring=ints(first_ring, device),
        part_rings=ints(ring_count, device),
        part_span=ints(spans, device),
        part_chord=ints(chords, device),
        part_node=ints(node_first, device),
        part_line=ints(line_first, device),
        part_side=ints(side_first, device),
        part_strip=ints(strip_first, device),
        part_floor=doubles(floor),
        part_shallow=doubles(shallow),
        seg_part=ints(layout.ring_part[layout.seg_plus], device),
        corners64=points(layout.corners),
        collocation64=points(layout.collocation),
        normals64=points(layout.normals),
        area64=doubles(layout.area_m2),
        nodes64=points(all_nodes),
        eta64=doubles(all_eta),
        rest=dl,
        mode=wp.zeros(parts, dtype=wp.int32, device=device),
        root=wp.zeros(parts, dtype=wp.int32, device=device),
        new_eta=wp.zeros(len(all_nodes), dtype=wp.float64, device=device),
        new_nodes=wp.zeros(len(all_nodes), dtype=wp.vec3d, device=device),
        corners=wp.clone(dl.corners),
        collocation=wp.clone(dl.collocation),
        normals=wp.clone(dl.normals),
        area_m2=wp.clone(dl.area_m2),
        dry=wp.zeros(dl.rings, dtype=wp.int32, device=device),
        seg_start=wp.clone(dl.seg_start),
        seg_end=wp.clone(dl.seg_end),
        te_nodes=wp.clone(dl.te_nodes),
        strip_point=wp.clone(dl.strip_point),
        strip_width_m=wp.clone(dl.strip_width_m),
        strip_wet=floats(np.ones(dl.strips), device),
        part_names=tuple(layout.part_names),
        strut_parts=tuple(layout.strut_parts),
    )


def cut_layout(dl: DeviceLayout, cut: CutArrays) -> DeviceLayout:
    """The view of `dl` that the step reads with the cut: the rest arrays of the step of `cut`
    in place of those of the layout (module docstring). The other arrays and the counts are
    those of `dl`."""
    return dataclasses.replace(
        dl, corners=cut.corners, collocation=cut.collocation, normals=cut.normals,
        area_m2=cut.area_m2, seg_start=cut.seg_start, seg_end=cut.seg_end,
        te_nodes=cut.te_nodes, strip_point=cut.strip_point, strip_width_m=cut.strip_width_m)


def cut_values(dl: DeviceLayout) -> int:
    """The count of values of the cut in a packed output: the flags of each part, then the wet
    fraction of each strip."""
    return dl.parts + dl.strips


def write_cut_plane(cut: CutArrays, rotation: NDArray[np.float64],
                    position: NDArray[np.float64], pose: Pose) -> None:
    """Write the plane of each rigid group in its rest axes into `cut.plane_values` (fp64, host
    side; the device gets it at the next `launch_cut`): `a_g = R_g^T down` and `c_g = z0 +
    down . p_g`, so the depth of a rest point `x0` of group g is `c_g + a_g . x0` (the depth of
    `R_g x0 + p_g`). `rotation` (G, 3, 3) and `position` (G, 3): the poses of the groups at the
    angles of the step (`geometry.write_inputs`)."""
    down = np.asarray(pose.down, dtype=np.float64)
    values = cut.plane_values.reshape(-1, 4)
    values[:, :3] = np.einsum("gij,i->gj", rotation, down)
    values[:, 3] = position @ down + pose.z0_m


def launch_cut(cut: CutArrays, out: wp.array, offset: int, device: Any) -> None:
    """The cut of one step or captive case (module docstring): the copy of the plane of the
    groups, then `cut_parts` (one thread for each part) and `cut_rows` (one thread for each
    ring, bound segment and strip). The flags of the parts and the strip fractions go into
    `out` from `out[offset]` (`cut_values`). No launch size or argument reads a device value."""
    rest = cut.rest
    if offset < 0 or offset + cut_values(rest) > out.shape[0]:
        raise ValueError(f"launch_cut: out has {out.shape[0]} values, the cut needs "
                         f"{cut_values(rest)} from {offset}")
    wp.copy(cut.plane, cut.plane_host)
    wp.launch(cut_parts, dim=rest.parts, device=device,
              inputs=[cut.plane, cut.part_strut, cut.part_group, cut.part_ring, cut.part_rings,
                      cut.part_span, cut.part_chord, cut.part_node, cut.part_line,
                      cut.part_floor, cut.part_shallow, cut.corners64, cut.collocation64,
                      cut.nodes64, cut.eta64, int(offset)],
              outputs=[cut.mode, cut.root, cut.new_eta, cut.new_nodes, out])
    wp.launch(cut_rows, dim=rest.rings + rest.segments + rest.strips, device=device,
              inputs=[cut.plane, rest.ring_part, cut.seg_part, rest.strip_part, cut.part_group,
                      cut.part_ring, cut.part_span, cut.part_chord, cut.part_node,
                      cut.part_line, cut.part_side, cut.part_strip, rest.seg_chordwise,
                      cut.corners64, cut.normals64, cut.area64, cut.eta64, rest.corners,
                      rest.collocation, rest.normals, rest.area_m2, rest.seg_start,
                      rest.seg_end, rest.te_nodes, rest.strip_point, rest.strip_width_m,
                      cut.mode, cut.root, cut.new_eta, cut.new_nodes,
                      int(offset) + rest.parts],
              outputs=[cut.corners, cut.collocation, cut.normals, cut.area_m2, cut.dry,
                       cut.seg_start, cut.seg_end, cut.te_nodes, cut.strip_point,
                       cut.strip_width_m, cut.strip_wet, out])


def launch_dry_matrix(cut: CutArrays, matrix: wp.array, device: Any) -> None:
    """An identity row and a zero column of `matrix` (R, R) for each dry ring of the cut, after
    the last add to the matrix (`reference.cut.dry_rows`)."""
    rings = cut.rest.rings
    if matrix.shape != (rings, rings):
        raise ValueError(f"launch_dry_matrix: matrix has the shape {matrix.shape}, not "
                         f"{(rings, rings)}")
    wp.launch(dry_matrix, dim=(rings, rings), device=device, inputs=[cut.dry], outputs=[matrix])


def launch_dry(cut: CutArrays, values: wp.array, device: Any) -> None:
    """`values` (R,) gets 0 at each dry ring of the cut: the right side before a solve, the
    circulation after it."""
    if values.shape != (cut.rest.rings,):
        raise ValueError(f"launch_dry: values has the shape {values.shape}, not "
                         f"{(cut.rest.rings,)}")
    wp.launch(dry_values, dim=cut.rest.rings, device=device, inputs=[cut.dry],
              outputs=[values])


def cut_health(cut: CutArrays, flags: NDArray[np.float64]) -> tuple[str, ...]:
    """The health lines of the cut from the part flags (P,) of a packed output, in the order of
    the reference (`reference.step.step`, `ReferenceEngine.captive`): `FOIL_CUTS_SURFACE`,
    `STRUT_CUTS_SURFACE`, `SHALLOW_PART`, each with the part names in the order of the layout."""
    bits = np.asarray(flags, dtype=np.float64).astype(np.int64)
    lines = []
    for flag, text in ((FOIL_FLAG, FOIL_CUTS_SURFACE), (STRUT_FLAG, STRUT_CUTS_SURFACE),
                       (SHALLOW_FLAG, SHALLOW_PART)):
        names = [name for name, value in zip(cut.part_names, bits, strict=True)
                 if value & int(flag)]
        if names:
            lines.append(text.format(names=", ".join(names)))
    return tuple(lines)
