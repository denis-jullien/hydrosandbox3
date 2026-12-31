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
count `SurfaceArrays.on_plane` goes to the host with the fault of the wake.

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

A stated limit (controller ruling (c) of 2026-12-09): within about 0.5 mm of the plane the loads
leave the run band of the reference (1e-4), with the same dry set and a converged solve. Measured
(force error of the captive case against the depth of the shallowest wet foil corner; the table
and its probes are in `tests/solver/device/test_cut_twin.py`): 8.3 mm 4.5e-7; 1.1 mm 3.5e-5;
0.74 mm with the struts laid out 3.0e-5; 0.23 to 0.31 mm with the struts in the zero form
1.5e-4; 0.35 to 0.43 mm with the struts laid out 1.7e-4 to 2.9e-4. No ring folds at these poses
(the ring nodes of a laid-out strut are laid out between the snapped root corner and the
waterline, rule 2 of `reference.cut`); the worst segment is a leading segment of the front foil;
the cause of the misses is not shown. These poses have the lines `FOIL_CUTS_SURFACE` and/or
`SHALLOW_PART`: outside the linear free-surface model.

The wave part (free-surface design 5.5, the twin of `reference.waves`; stage 5 plan task 11),
with `free_surface="wave"`. Sources: the leading segments of the parts that are not struts;
receivers: the collocation points and the segment middles of the same parts (`WaveArrays`, lists
made at build); the cut of the step sets which are wet (`_surface_kernels.wave_active`), so no
dry point enters a pair or a count. The `morch1992` frame and k0 come from the host
(`write_wave_frame`, `reference.waves.wave_frame` in fp64). One thread for each (receiver,
source) pair (`_surface_kernels.wave_pairs`) gives the velocity of the source with a unit net
circulation: the span points of `wave_table.SPAN_RULE` in an inner loop, each a separable
Catmull-Rom read of the table (`table_read`, the twin of `wave_table.read`). Then one thread for
each receiver sums its pairs in the order of the sources, with the net circulation `G_k - G_(k-1)`
(`wave_right`: the right side of a march step from the circulation of the state, one step of lag;
`wave_middle`: the loads from the circulation of the solve), or one thread for each matrix entry
adds the wave columns of a steady solve (`wave_columns`, a ring is its front segment minus its
rear segment). No float atomic add, so the bits do not depend on the order of the threads. The
counts of the depth floor and of the clamped reads are integer atomic adds (`counts`), one place
for each phase, and go into the packed output (`launch_wave_counts`). The table is on the device
one time for each table key while an engine holds it (`device_table`, a weak cache).
"""

from __future__ import annotations

import dataclasses
import math
import weakref
from dataclasses import dataclass
from typing import Any

import numpy as np
import warp as wp
from numpy.typing import NDArray

from hydrosandbox.health import HealthLine
from hydrosandbox.solver.device._solve_kernels import BLOCK
from hydrosandbox.solver.device._surface_kernels import (
    FOIL_FLAG,
    MIDDLE_CLAMPED,
    MIDDLE_FLOOR,
    RING_CLAMPED,
    SHALLOW_FLAG,
    SOURCE_FLOOR,
    STRUT_FLAG,
    cut_parts,
    cut_rows,
    dry_matrix,
    dry_values,
    influence_image,
    mirror_listed,
    mirror_points,
    wave_columns,
    wave_counts,
    wave_middle,
    wave_pairs,
    wave_reset,
    wave_right,
    wave_source_floor,
)
from hydrosandbox.solver.device.arrays import DeviceLayout, floats, ints
from hydrosandbox.solver.device.geometry import StepGeometry, StepInputs
from hydrosandbox.solver.device.velocity import check_active_list
from hydrosandbox.solver.layout import Layout
from hydrosandbox.solver.reference.cut import SHALLOW_CHORDS, WET_SPAN_FLOOR, cut_lines
from hydrosandbox.solver.reference.waves import WaveSetup, count_lines, wave_frame
from hydrosandbox.solver.surface import Pose
from hydrosandbox.solver.wave_table import DEPTH_FLOOR_M, SPAN_RULE, WaveTable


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
    `part_group`, `part_ring` (first ring), `part_span` (n_span),
    `part_chord` (n_chord), `part_node` (first panel node of a strut, -1 for a foil),
    `part_line` (first node line of a strut, -1), `part_side` (first chordwise bound segment),
    `part_strip` (first strip), `part_floor` (the least wet span of ruling R10, m),
    `part_shallow` (0.25 of the mean chord, m) (P,); `seg_part` (M,); `corners64` (R, 4),
    `collocation64`, `normals64` (R,) vec3d, `area64` (R,); `nodes64` (N,) vec3d, the rest panel
    nodes of the struts (`Layout.lattice_of`), by node line; `node_part` (N,), the part of each
    of them (-1 with no strut); `eta64` (L,), the node-line parameters (`LatticeMesh.eta`).
    `rest`: the layout on the device (its fp32 arrays are the bits of a row that the cut does not
    change).

    Work: `tests` (P,) int32, `longest` (P,) fp64, `mode`, `root` (P,) int32
    (`_surface_kernels.cut_parts`); `new_eta` (N,) fp64,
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
    part_span: wp.array
    part_chord: wp.array
    part_node: wp.array
    part_line: wp.array
    part_side: wp.array
    part_strip: wp.array
    part_floor: wp.array
    part_shallow: wp.array
    seg_part: wp.array
    node_part: wp.array
    corners64: wp.array
    collocation64: wp.array
    normals64: wp.array
    area64: wp.array
    nodes64: wp.array
    eta64: wp.array
    rest: DeviceLayout
    tests: wp.array
    longest: wp.array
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
    first_ring, spans, chords, node_first, line_first = [], [], [], [], []
    side_first, strip_first, floor, shallow, group = [], [], [], [], []
    nodes: list[NDArray[np.float64]] = []
    etas: list[NDArray[np.float64]] = []
    node_part: list[int] = []
    count_nodes = count_lines = 0
    for index in range(parts):
        rings = np.flatnonzero(layout.ring_part == index)
        strips = np.flatnonzero(layout.strip_part == index)
        sides = np.flatnonzero(np.asarray(layout.seg_chordwise)
                               & (layout.ring_part[layout.seg_plus] == index))
        chord = int(layout.ring_chord_index[rings].max()) + 1
        first_ring.append(int(rings[0]))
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
            node_part += [index] * (grid.shape[0] * grid.shape[1])
            count_nodes = len(node_part)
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
        part_span=ints(spans, device),
        part_chord=ints(chords, device),
        part_node=ints(node_first, device),
        part_line=ints(line_first, device),
        part_side=ints(side_first, device),
        part_strip=ints(strip_first, device),
        part_floor=doubles(floor),
        part_shallow=doubles(shallow),
        seg_part=ints(layout.ring_part[layout.seg_plus], device),
        node_part=ints(node_part or [-1], device),
        corners64=points(layout.corners),
        collocation64=points(layout.collocation),
        normals64=points(layout.normals),
        area64=doubles(layout.area_m2),
        nodes64=points(all_nodes),
        eta64=doubles(all_eta),
        rest=dl,
        tests=wp.zeros(parts, dtype=wp.int32, device=device),
        longest=wp.zeros(parts, dtype=wp.float64, device=device),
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
    groups, then `cut_parts` (one block of threads) and `cut_rows` (one thread for each
    ring, bound segment and strip). The flags of the parts and the strip fractions go into
    `out` from `out[offset]` (`cut_values`). No launch size or argument reads a device value."""
    rest = cut.rest
    if offset < 0 or offset + cut_values(rest) > out.shape[0]:
        raise ValueError(f"launch_cut: out has {out.shape[0]} values, the cut needs "
                         f"{cut_values(rest)} from {offset}")
    wp.copy(cut.plane, cut.plane_host)
    wp.launch(cut_parts, dim=BLOCK, block_dim=BLOCK, device=device,
              inputs=[cut.plane, rest.ring_part, cut.node_part, cut.part_strut, cut.part_group,
                      cut.part_ring, cut.part_span, cut.part_chord, cut.part_node, cut.part_line,
                      cut.part_floor, cut.part_shallow, cut.corners64, cut.collocation64,
                      cut.nodes64, cut.eta64, int(offset)],
              outputs=[cut.tests, cut.longest, cut.mode, cut.root, cut.new_eta, cut.new_nodes,
                       out])
    wp.launch(cut_rows, dim=rest.rings + rest.segments + rest.strips, device=device,
              inputs=[cut.plane, rest.ring_part, cut.seg_part, rest.strip_part, cut.part_group,
                      cut.part_ring, cut.part_span, cut.part_chord, cut.part_node,
                      cut.part_line, cut.part_side, cut.part_strip, rest.seg_chordwise,
                      cut.corners64, cut.normals64, cut.area64, cut.nodes64, cut.eta64,
                      rest.corners,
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


def cut_health(cut: CutArrays, flags: NDArray[np.float64]) -> tuple[HealthLine, ...]:
    """The health lines of the cut from the part flags (P,) of a packed output, with the lines
    of the reference (`reference.cut.cut_lines`): `FOIL_CUTS_SURFACE`, `STRUT_CUTS_SURFACE`,
    `SHALLOW_PART`, each with the part names in the order of the layout."""
    bits = np.asarray(flags, dtype=np.float64).astype(np.int64)

    def names(flag: int) -> tuple[str, ...]:
        return tuple(name for name, value in zip(cut.part_names, bits, strict=True)
                     if value & flag)

    return cut_lines(names(int(FOIL_FLAG)), names(int(STRUT_FLAG)), names(int(SHALLOW_FLAG)))


# The wave part (free-surface design 5.5, the twin of `reference.waves`; stage 5 plan task 11).

WAVE_END_TOL = 1e-6
"""The relative tolerance of the clamp count at the ends of an axis of the table on the device
(`wave_table._END_TOL` is 1e-12, below the fp32 round-off): a read within 1e-6 of an end (as k0
dx of the farthest pair at the P4 speed) is not counted. No source; cost if wrong: near the
P4 speed the clamp count of the device can differ from the reference by the reads within 1e-6
of an end (the values read are the same)."""

WAVE_VALUES = 2
"""The values of the wave part in a packed output: the count of the sources and the receivers
at the depth floor, and the count of the clamped table reads (`_surface_kernels.wave_counts`)."""

class _DeviceTables:
    """The holder of the wave tables on the devices of this process (as the holder in memory of
    design 6.7), by table key and device (`device_table`), held weakly: the arrays of the wave
    part of each engine (`WaveArrays.table`) hold them, and a table that no engine holds goes
    (final fix wave of stage 5, item 3). It keeps the values of a table file only, no state of a
    craft."""

    def __init__(self) -> None:
        self.tables: weakref.WeakValueDictionary[tuple[str, str], DeviceTable] = (
            weakref.WeakValueDictionary())


_TABLES = _DeviceTables()

_UPLOAD_BYTES = 1 << 24
"""The largest host slab of one copy of `device_table` (16 MB): the full table goes to the device
in slabs of a nodes, with no second host copy of the whole table. No source (a size of memory
use, not physics)."""


@dataclass(frozen=True, eq=False)
class DeviceTable:
    """The values of a wave table on a device (`device_table`), node by node with the node index
    `(ia * nz + iz) * nb + ib` of `_surface_kernels.table_read` (b last): `quad` (nodes,) vec4
    holds the first four functions of each node (`wave_table.FUNCTIONS`), `last` (nodes,) fp32
    the fifth.
    The start of `quad` is a multiple of 16 B, so that `_surface_kernels.quad_at` reads a node
    with one 16 B load. The same fp32 values as the file; 20 B a node (626 MB for the full
    table). `__post_init__` refuses arrays that break this layout (`ValueError`): the native
    load of `quad_at` reads the memory of `quad` with no check of its own."""

    quad: wp.array
    last: wp.array

    def __post_init__(self) -> None:
        quad, last = self.quad, self.last
        if quad.dtype != wp.vec4 or last.dtype != wp.float32:
            raise ValueError(f"DeviceTable: quad must be vec4 and last fp32, not {quad.dtype} "
                             f"and {last.dtype}")
        if quad.ndim != 1 or last.ndim != 1 or quad.shape[0] != last.shape[0]:
            raise ValueError(f"DeviceTable: quad and last must be 1-D with one entry a node, not "
                             f"{quad.shape} and {last.shape}")
        if not (quad.is_contiguous and last.is_contiguous):
            raise ValueError("DeviceTable: quad and last must be contiguous")
        if quad.ptr is None or quad.ptr % 16 != 0:
            raise ValueError("DeviceTable: the start of quad must be a multiple of 16 B")


def device_table(table: WaveTable, device: Any) -> DeviceTable:
    """The values of `table` on `device` (`DeviceTable`). Made one time for each table key and
    device while an engine holds it: a second engine with a table of the same key gets the same
    arrays (the full table is 626 MB). A device that is not a CUDA device gives `ValueError`
    (`_surface_kernels.quad_at` is a native 16 B load; its CPU branch is not used).

    The copy goes in slabs of a nodes of at most `_UPLOAD_BYTES` (16 MB). Each slab is made one
    time in the device layout, directly as the two host arrays of `quad` and `last` (16 B and
    4 B a node); the Warp host arrays use the same memory (`copy=False`). So the host has one
    slab at a time, and for a short time two (about 32 MB), in addition to `table.values`."""
    if not wp.get_device(device).is_cuda:
        raise ValueError(f"device_table: the device {device!r} is not a CUDA device (the table "
                         "read of the wave part is a native 16 B load)")
    name = (table.key, str(wp.get_device(device)))
    found = _TABLES.tables.get(name)
    if found is None:
        values = table.values
        functions, count_a, count_b, count_z = values.shape
        if functions != 5:  # f0..f3 in quad, f4 in last (wave_table.FUNCTIONS)
            raise ValueError(f"device_table: the table has {functions} functions, not 5")
        plane = count_b * count_z
        found = DeviceTable(quad=wp.zeros(count_a * plane, dtype=wp.vec4, device=device),
                            last=wp.zeros(count_a * plane, dtype=wp.float32, device=device))
        step = max(1, _UPLOAD_BYTES // (4 * functions * plane))
        for start in range(0, count_a, step):
            stop = min(count_a, start + step)
            # (function, a, b, z') of the file -> (a, z', b, function), split into f0..f3 and f4.
            quad = np.ascontiguousarray(
                np.transpose(values[:4, start:stop], (1, 3, 2, 0)), dtype=np.float32)
            last = np.ascontiguousarray(
                np.transpose(values[4, start:stop], (0, 2, 1)), dtype=np.float32)
            count = (stop - start) * plane
            wp.copy(found.quad, wp.array(quad.reshape(count, 4), dtype=wp.vec4, device="cpu",
                                         copy=False),
                    dest_offset=start * plane, count=count)
            wp.copy(found.last, wp.array(last.reshape(count), dtype=wp.float32, device="cpu",
                                         copy=False),
                    dest_offset=start * plane, count=count)
        _TABLES.tables[name] = found
    return found


@dataclass(frozen=True, eq=False)
class WaveArrays:
    """The arrays of the wave part (made at build by `wave_arrays`). R rings, N sources (the
    leading segments of the parts that are not struts), Pr ring receivers (the rings of these
    parts), Pm middle receivers (the bound segments of these parts); the cut sets which of them
    are wet in each step (`_surface_kernels.wave_active`, as `reference.waves.wave_sources`).

    - `min_speed_ms`: the lowest speed of k0 (`WaveSetup.min_speed_ms`, plan ruling P4).
    - `table` (`DeviceTable`, `device_table`), `grid` (10,) fp32 and `nodes` (3,) int32 (the
      places of `_surface_kernels`: the range, the sinh scale, the offset and the steps of the
      axes, the tolerance `WAVE_END_TOL`; the node counts), `parity` (5,) int32.
    - `span_limit` (K - 1,) fp32 and `span_count` (K,) int32: `wave_table.SPAN_RULE`;
      `gauss_start` (K,), `gauss_x`, `gauss_w`: the Gauss-Legendre nodes and weights of each
      count (`numpy.polynomial.legendre.leggauss`).
    - `frame_host` (10,) fp32, a pinned host array, and `frame_values` its numpy view
      (`write_wave_frame`); `frame` (10,) on the device: the rows `x_M`, `y_M`, `z_M` of the
      `morch1992` frame in body axes, then k0. One copy from `frame_host` to `frame` in each
      march step or captive case, at the start of the phase of the ring receivers
      (`_sources_phase`, from `launch_wave_right` or `launch_wave_matrix`); the phase of the
      loads (`launch_wave_loads`) reads that copy, so it runs after one of them.
    - `source_seg`, `source_plus`, `source_minus` (N,): the segment of each source and its two
      rings (`Layout.seg_plus`, `Layout.seg_minus`).
    - `ring_receiver`, `ring_plus`, `ring_minus` (Pr,): the ring of each ring receiver (and -1).
    - `middle_receiver`, `middle_plus`, `middle_minus` (Pm,): the segment of each middle
      receiver and its two rings.
    - `front`, `rear` (R,): the source of the front segment of each ring and of its rear
      segment (the front segment of the ring behind it), -1 for none (a strut ring; the rear of
      a trailing-edge ring).
    - `pairs` (max(Pr, Pm), N) vec3: the work array of `wave_pairs`.
    - `counts` (5,) int32: the counts of the phases (`_surface_kernels.SOURCE_FLOOR` to
      `MIDDLE_CLAMPED`).
    """

    min_speed_ms: float
    table: DeviceTable
    grid: wp.array
    nodes: wp.array
    parity: wp.array
    span_limit: wp.array
    span_count: wp.array
    gauss_start: wp.array
    gauss_x: wp.array
    gauss_w: wp.array
    frame_host: wp.array
    frame_values: NDArray[np.float32]
    frame: wp.array
    source_seg: wp.array
    source_plus: wp.array
    source_minus: wp.array
    ring_receiver: wp.array
    ring_plus: wp.array
    ring_minus: wp.array
    middle_receiver: wp.array
    middle_plus: wp.array
    middle_minus: wp.array
    front: wp.array
    rear: wp.array
    pairs: wp.array
    counts: wp.array


def wave_arrays(layout: Layout, setup: WaveSetup, device: Any) -> WaveArrays:
    """The `WaveArrays` of `layout` with the table and the lowest speed of `setup`, on
    `device`, made one time at build (the table one time for each key while an engine holds it,
    `device_table`)."""
    if DEPTH_FLOOR_M != 1.0e-3:
        raise RuntimeError("wave_arrays: the depth floor of the kernels is 1 mm")
    grid = setup.table.grid
    strut = np.asarray(layout.strut_parts, dtype=bool)
    plus, minus = np.asarray(layout.seg_plus), np.asarray(layout.seg_minus)
    lifting = ~strut[layout.ring_part[plus]]
    sources = np.flatnonzero(lifting & ~np.asarray(layout.seg_chordwise))
    middles = np.flatnonzero(lifting)
    rings = np.flatnonzero(~strut[layout.ring_part])
    count = len(layout.ring_part)
    front = np.full(count, -1)
    rear = np.full(count, -1)
    front[plus[sources]] = np.arange(len(sources))
    behind = minus[sources] >= 0
    rear[minus[sources][behind]] = np.arange(len(sources))[behind]
    span_limit = [limit for limit, _ in SPAN_RULE[:-1]]
    span_count = [n for _, n in SPAN_RULE]
    gauss = [np.polynomial.legendre.leggauss(n) for n in span_count]
    gauss_start = np.cumsum([0, *span_count[:-1]])
    frame_host = wp.zeros(10, dtype=wp.float32, device="cpu", pinned=True)
    scale = grid.scale
    values = [grid.a_max, grid.b_max, grid.z_min, grid.z_max, scale,
              math.asinh(grid.a_max / scale), grid.a_step, grid.b_step, grid.z_step,
              WAVE_END_TOL]
    return WaveArrays(
        min_speed_ms=float(setup.min_speed_ms),
        table=device_table(setup.table, device),
        grid=floats(values, device),
        nodes=ints([grid.a_nodes, grid.b_nodes, grid.z_nodes], device),
        parity=ints(setup.table.parity, device),
        span_limit=floats(span_limit, device),
        span_count=ints(span_count, device),
        gauss_start=ints(gauss_start, device),
        gauss_x=floats(np.concatenate([x for x, _ in gauss]), device),
        gauss_w=floats(np.concatenate([w for _, w in gauss]), device),
        frame_host=frame_host,
        frame_values=np.asarray(frame_host.numpy(), dtype=np.float32),
        frame=wp.zeros(10, dtype=wp.float32, device=device),
        source_seg=ints(sources, device),
        source_plus=ints(plus[sources], device),
        source_minus=ints(minus[sources], device),
        ring_receiver=ints(rings, device),
        ring_plus=ints(rings, device),
        ring_minus=ints(np.full(len(rings), -1), device),
        middle_receiver=ints(middles, device),
        middle_plus=ints(plus[middles], device),
        middle_minus=ints(minus[middles], device),
        front=ints(front, device),
        rear=ints(rear, device),
        pairs=wp.zeros((max(len(rings), len(middles), 1), max(len(sources), 1)),
                       dtype=wp.vec3, device=device),
        counts=wp.zeros(5, dtype=wp.int32, device=device),
    )


def write_wave_frame(wave: WaveArrays, pose: Pose, nu: NDArray[np.float64]
                     ) -> HealthLine | None:
    """Write the `morch1992` frame and k0 of the body velocities `nu` (6,) at `pose` into
    `wave.frame_values` (fp64 on the host by `reference.waves.wave_frame`, stored fp32; the
    device gets them at the next phase of the wave part) and give the health line of the low
    speed (`WAVE_LOW_SPEED`) or None."""
    frame, k0, low = wave_frame(pose, np.asarray(nu, dtype=np.float64).reshape(6),
                                wave.min_speed_ms)
    wave.frame_values[:9] = np.asarray(frame, dtype=np.float64).reshape(9)
    wave.frame_values[9] = k0
    return low


def _sources_phase(wave: WaveArrays, geometry: StepGeometry, cut: CutArrays,
                   image: SurfaceArrays, device: Any) -> None:
    """The start of the phase of the ring receivers: the copy of the frame, the counts of the
    phase set to 0, the sources at the depth floor, then the pairs of the ring receivers."""
    wp.copy(wave.frame, wave.frame_host)
    wp.launch(wave_reset, dim=3, device=device, inputs=[int(SOURCE_FLOOR)],
              outputs=[wave.counts])
    sources = wave.source_seg.shape[0]
    if sources == 0 or wave.ring_receiver.shape[0] == 0:
        return
    wp.launch(wave_source_floor, dim=sources, device=device,
              inputs=[wave.source_seg, wave.source_plus, wave.source_minus, cut.dry,
                      geometry.seg_start, geometry.seg_end, image.pose],
              outputs=[wave.counts])
    _launch_pairs(wave, geometry.collocation, wave.ring_receiver, wave.ring_plus,
                  wave.ring_minus, geometry, cut, image, int(RING_CLAMPED), device)


def _launch_pairs(wave: WaveArrays, points: wp.array, receiver: wp.array, plus: wp.array,
                  minus: wp.array, geometry: StepGeometry, cut: CutArrays,
                  image: SurfaceArrays, slot: int, device: Any) -> None:
    """The launch of `_surface_kernels.wave_pairs` on (receivers, sources): `wave.pairs[p, n]`
    gets the wave velocity in body axes at receiver p (the point `points[receiver[p]]`: the
    collocation points or the segment middles; its rings `plus[p]`, `minus[p]`) of source n
    with a unit net circulation (`reference.waves._influence`: the table read in the
    `morch1992` frame of `wave.frame`, Gauss-Legendre stations over the segment by
    `wave_table.SPAN_RULE`), 0 when the receiver or the source is not wet. The table reads out
    of range are counted in `wave.counts[slot]` (`RING_CLAMPED` or `MIDDLE_CLAMPED`)."""
    wp.launch(wave_pairs, dim=(receiver.shape[0], wave.source_seg.shape[0]), device=device,
              inputs=[points, receiver, plus, minus, cut.dry, wave.source_seg,
                      wave.source_plus, wave.source_minus, geometry.seg_start, geometry.seg_end,
                      image.pose, wave.frame, wave.table.quad, wave.table.last, wave.grid,
                      wave.nodes, wave.parity, wave.span_limit, wave.span_count,
                      wave.gauss_start, wave.gauss_x, wave.gauss_w, slot],
              outputs=[wave.pairs, wave.counts])


def launch_wave_right(wave: WaveArrays, geometry: StepGeometry, cut: CutArrays,
                      image: SurfaceArrays, gamma: wp.array, right: wp.array,
                      device: Any) -> None:
    """The wave part of the right side of a march step (`reference.step.step`), after
    `wake.launch_right_side`: at each wet ring receiver, `right` gets minus the normal part of
    the wave velocity of the circulation `gamma` (R,) (the state: the circulation of the step
    before, one step of lag). It also makes the counts of the sources and of the ring
    receivers. The march matrix has no wave part."""
    _sources_phase(wave, geometry, cut, image, device)
    if wave.source_seg.shape[0] == 0 or wave.ring_receiver.shape[0] == 0:
        return
    wp.launch(wave_right, dim=wave.ring_receiver.shape[0], device=device,
              inputs=[wave.ring_receiver, cut.dry, wave.pairs, gamma, wave.source_plus,
                      wave.source_minus, geometry.collocation, geometry.normals, image.pose],
              outputs=[right, wave.counts])


def launch_wave_matrix(wave: WaveArrays, geometry: StepGeometry, cut: CutArrays,
                       image: SurfaceArrays, matrix: wp.array, device: Any) -> None:
    """The wave columns of the steady matrix of a captive case (`reference.waves.wave_matrix`;
    no lag in a steady solve), added before the dry rows. It also makes the counts of the
    sources and of the ring receivers."""
    _sources_phase(wave, geometry, cut, image, device)
    rings = matrix.shape[0]
    if wave.source_seg.shape[0] == 0 or wave.ring_receiver.shape[0] == 0:
        return
    wp.launch(wave_columns, dim=(wave.ring_receiver.shape[0], rings), device=device,
              inputs=[wave.ring_receiver, cut.dry, wave.pairs, wave.front, wave.rear,
                      geometry.collocation, geometry.normals, image.pose],
              outputs=[matrix, wave.counts])


def launch_wave_loads(wave: WaveArrays, geometry: StepGeometry, cut: CutArrays,
                      image: SurfaceArrays, gamma: wp.array, velocity: wp.array,
                      device: Any) -> None:
    """The wave part of the loads (`reference.loads.loads` with `wave_velocity`): at each wet
    middle receiver, `velocity` (M,) gets the wave velocity of the circulation `gamma` (R,) of
    this solve (no lag). Its counts are set to 0 first, so a run of the loads again (a captive
    case) does not count two times."""
    wp.launch(wave_reset, dim=2, device=device, inputs=[int(MIDDLE_FLOOR)],
              outputs=[wave.counts])
    if wave.source_seg.shape[0] == 0 or wave.middle_receiver.shape[0] == 0:
        return
    _launch_pairs(wave, geometry.seg_middle, wave.middle_receiver, wave.middle_plus,
                  wave.middle_minus, geometry, cut, image, int(MIDDLE_CLAMPED), device)
    wp.launch(wave_middle, dim=wave.middle_receiver.shape[0], device=device,
              inputs=[wave.middle_receiver, wave.middle_plus, wave.middle_minus, cut.dry,
                      wave.pairs, gamma, wave.source_plus, wave.source_minus,
                      geometry.seg_middle, image.pose],
              outputs=[velocity, wave.counts])


def launch_wave_counts(wave: WaveArrays, out: wp.array, offset: int, device: Any) -> None:
    """`out[offset]` and `out[offset + 1]` get the counts of the wave part (`WAVE_VALUES`)."""
    if offset < 0 or offset + WAVE_VALUES > out.shape[0]:
        raise ValueError(f"launch_wave_counts: out has {out.shape[0]} values, the wave part "
                         f"needs {WAVE_VALUES} from {offset}")
    wp.launch(wave_counts, dim=1, device=device, inputs=[wave.counts, int(offset)],
              outputs=[out])


def wave_health(values: NDArray[np.float64], low: HealthLine | None
                ) -> tuple[HealthLine, ...]:
    """The health lines of the wave part from the `WAVE_VALUES` values of a packed output and
    the line of the low speed (`reference.waves.count_lines`)."""
    return count_lines(int(values[0]), int(values[1]), low)
