"""The junction patch on the device (design 19.23, rule E; design 19.27, decision 7).

The reference (`junction.junction_wake`) makes the patch of each step with tests on distances of
1e-9 m (`SAME_POINT_M`), which fp32 cannot hold. So the FORM of the patch is made one time at
build, on the host in fp64 (`patch_tables`): `junction_wake` at zero joint angles with the aft
corners on the trailing-edge nodes (a step with `nu[0] <= 0`). That is the largest form: an aft
corner moves only aft along its node line (rule D), so a point of a path can leave the path at a
speed but cannot join it; and rule E needs the two parts on one frame, so a joint does not
change the form. The device makes only the VALUES of each step (`launch_patch`):

- the common point of each junction line: the aft corner (of the two strip sides of the form)
  that is farthest aft along the line;
- the start corners of the wakes (`StepPatch.lead`): the common point on a patched strip side,
  else the aft corner;
- the triangles: each point is a fixed "which value" of the form. A ring corner of the other part
  that is not behind the aft corner of the patched strip side goes to that aft corner, so its
  triangle has two equal path points and gives no velocity (and no column value);
- the weights of the covered bound segments (`1 - clip(ratio, 0, 1)` with the sign of the form);
- `StepPatch.sign_flag`: 1 when the gap of a line has not the sign of the build (the reference
  then patches the other part, which the form does not hold; Task 7 gives a health line).

`launch_patch_columns` adds the patch to the matrix (`kernels.add_patch`),
`launch_patch_velocity` adds the velocity of the patch at points (`loads._from_patch`). The
kernels are in `_junction_kernels`. Each launch size is a count of the form (a Python int fixed
at build); no launch reads a device value on the host.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import numpy as np
import warp as wp
from numpy.typing import NDArray

from hydrosandbox.solver.device._junction_kernels import (
    patch_columns,
    patch_lead,
    patch_lines,
    patch_triangles,
    patch_velocity,
    patch_weights,
)
from hydrosandbox.solver.device._surface_kernels import patch_velocity_image
from hydrosandbox.solver.device.arrays import DeviceLayout, floats, ints
from hydrosandbox.solver.device.geometry import StepGeometry
from hydrosandbox.solver.device.surface import SurfaceArrays
from hydrosandbox.solver.device.velocity import check_active_list
from hydrosandbox.solver.layout import Layout, read_only
from hydrosandbox.solver.reference.junction import SAME_POINT_M

OWN = -1
"""`PatchTables.tri_path`: the aft corner of the patched strip side."""
COMMON = -2
"""`PatchTables.tri_path`: the common point of the junction line."""

GAP_ROUND_OFF = 1e-6
"""The fp32 guard of the sign of a gap (design 19.27, decision 8; numerical guard, no source):
`sign_flag` is set when the gap of a line has the other sign than at the build by more than
`GAP_ROUND_OFF * (|aft A| + |aft B|)` (about 8 fp32 units of the size of the two positions), and
for a line with no patch (a gap of 0 at the build) when the gap is larger than that. Measured on
the seven craft of the device tests, two states each: the fp32 gap differs from the fp64 gap by
0.18 fp32 units of `|aft A| + |aft B|` at most, 46 times below the guard; the smallest gap of a
patched line at the build is 3.0e-2 m (2.96e-2 m on the T ahead with the 4412 foil). The limit:
on a line with no patch, an fp64 gap between `SAME_POINT_M` (1e-9 m) and the guard (about 1e-6
m on these craft) gives a small patch in the reference that the device does not make and does
not flag (a difference of `lead` of 1e-6 m at most); on the seven craft the fp64 gap of these
lines stays exactly 0."""


@dataclass(frozen=True, eq=False)
class PatchTables:
    """The form of the patch on the host (`patch_tables`): the identities of each value, made in
    fp64 at the geometry of the form. L junction lines (`Layout.junction_line`), S strips, P
    triangles, W weighted segments, C patch columns.

    Lines:
    - `line_sides` (L, 4): strip A, side A, strip B, side B: the two strip sides whose aft corners
      give the gap (`junction_wake`: the first strip side of each node line; `t` from side B).
    - `line_sign` (L,): the sign of the gap at the build: -1 (A ends ahead, A has the patch), 1
      (B has the patch), 0 (no patch: equal aft corners).
    - `line_donor_side` (L,): the side of the strip of the other part on the line (the corner of
      its rings on the line); 0 for a line with no patch.
    - `lead_line` (S, 2): the line whose common point is the start corner of each strip side, -1
      for the aft corner.

    Triangles, in the order of `junction_wake`:
    - `tri_line`, `tri_strip`, `tri_side` (P,): the line, the patched strip (its trailing-edge
      ring gives the circulation) and its side on the line.
    - `tri_apex` (P,): the fan apex, -1 for the aft corner of the other side of the strip, else
      the line whose common point it is (ruling R17 of plan 2026-11-23: two fans of a strip with
      a patch on its two sides tile the gap one time).
    - `tri_path` (P, 2): the two path points, a ring index of the other part, `OWN` or `COMMON`.
    - `tri_width` (P,): the distance of the trailing-edge nodes of the strip (`kernels.patch_core`;
      a joint does not change it, the two nodes move with one group).
    - `tri_part` (P,): the part of the strip.

    Weighted segments, in the order of `junction_wake`:
    - `seg_index`, `seg_strip`, `seg_side` (W,): the bound segment of the other part, the patched
      strip and its side. `seg_runs_aft` (W,): 1 when the segment runs aft along the line.
      `seg_sign` (W,): + for side 1, and + for a segment that runs aft.

    Columns: `columns` (C,), the trailing-edge rings of the patched strips; `column_start`
    (C + 1,) and `column_triangles` (P,): the triangles of column c are
    `column_triangles[column_start[c]:column_start[c + 1]]`, in their order.

    The arrays are read-only. A value compares and hashes by identity.
    """

    line_sides: NDArray[np.int64]
    line_sign: NDArray[np.int64]
    line_donor_side: NDArray[np.int64]
    lead_line: NDArray[np.int64]
    tri_line: NDArray[np.int64]
    tri_strip: NDArray[np.int64]
    tri_side: NDArray[np.int64]
    tri_apex: NDArray[np.int64]
    tri_path: NDArray[np.int64]
    tri_width: NDArray[np.float64]
    tri_part: NDArray[np.int64]
    seg_index: NDArray[np.int64]
    seg_strip: NDArray[np.int64]
    seg_side: NDArray[np.int64]
    seg_runs_aft: NDArray[np.int64]
    seg_sign: NDArray[np.float64]
    columns: NDArray[np.int64]
    column_start: NDArray[np.int64]
    column_triangles: NDArray[np.int64]


def patch_tables(layout: Layout) -> PatchTables:
    """The form of the patch of `layout` (`PatchTables`), on the host in fp64: the steps of
    `junction.junction_wake` at zero joint angles with the aft corners on the trailing-edge
    nodes, with the identity of each value in place of the value."""
    geometry = layout.geometry({})
    te_ring = layout.te_ring
    aft = geometry.te_nodes                         # the aft corners of the form
    strips = len(te_ring)
    lead_line = np.full((strips, 2), -1, dtype=np.int64)
    line_sides: list[list[int]] = []
    line_sign: list[int] = []
    line_donor_side: list[int] = []
    triangles: list[tuple[int, int, int, int, int, int]] = []
    weights: list[tuple[int, int, int, int, float]] = []

    for line, (line_a, line_b) in enumerate(layout.junction_line):
        sides_a = np.argwhere(layout.strip_line == line_a)
        sides_b = np.argwhere(layout.strip_line == line_b)
        strip_b, side_b = (int(v) for v in sides_b[0])
        strip_a, side_a = (int(v) for v in sides_a[0])
        t = geometry.te_nodes[strip_b, side_b] - geometry.corners[te_ring[strip_b], side_b]
        t /= np.linalg.norm(t)
        gap = float((aft[strip_a, side_a] - aft[strip_b, side_b]) @ t)
        line_sides.append([strip_a, side_a, strip_b, side_b])
        if gap < -SAME_POINT_M:
            sign, patched, donor, donor_line = -1, sides_a, (strip_b, side_b), line_b
        elif gap > SAME_POINT_M:
            sign, patched, donor, donor_line = 1, sides_b, (strip_a, side_a), line_a
        else:
            line_sign.append(0)
            line_donor_side.append(0)
            continue
        line_sign.append(sign)
        line_donor_side.append(donor[1])

        rings = np.flatnonzero(layout.ring_strip == donor[0])
        points = geometry.corners[rings, donor[1]]
        segments = np.flatnonzero(layout.seg_line == donor_line)
        start, end = geometry.seg_start[segments], geometry.seg_end[segments]
        runs_aft = (end - start) @ t > 0.0
        front = np.where(runs_aft[:, None], start, end)
        along = np.where(runs_aft[:, None], end, start) - front

        for strip, side in ((int(s), int(g)) for s, g in patched):
            own = aft[strip, side]
            # The apex: the start corner of the other side as it is now (ruling R17).
            apex = int(lead_line[strip, 1 - side])
            lead_line[strip, side] = line
            path = [OWN, *(int(r) for r in rings[(points - own) @ t > SAME_POINT_M]), COMMON]
            triangles.extend((line, strip, side, apex, path[k], path[k + 1])
                             for k in range(len(path) - 1))
            ratio = np.einsum("kx,kx->k", own - front, along) / np.einsum("kx,kx->k", along,
                                                                          along)
            hit = (1.0 - np.clip(ratio, 0.0, 1.0)) > 0.0
            side_sign = 1.0 if side == 1 else -1.0
            weights.extend((int(m), strip, side, int(runs), side_sign * (1.0 if runs else -1.0))
                           for m, runs in zip(segments[hit], runs_aft[hit], strict=True))

    tri = np.array(triangles, dtype=np.int64).reshape(-1, 6)
    seg = np.array([w[:4] for w in weights], dtype=np.int64).reshape(-1, 4)
    tri_strip = tri[:, 1]
    nodes = geometry.te_nodes[tri_strip]
    # The columns: the trailing-edge rings of the patched strips, each with its triangles.
    columns, first = np.unique(te_ring[tri_strip], return_index=True)
    columns = columns[np.argsort(first)]
    column_triangles = np.concatenate(
        [np.flatnonzero(te_ring[tri_strip] == column) for column in columns] or
        [np.zeros(0, dtype=np.int64)])
    counts = [int(np.sum(te_ring[tri_strip] == column)) for column in columns]
    return PatchTables(
        line_sides=read_only(np.reshape(line_sides, (-1, 4)), np.int64),
        line_sign=read_only(line_sign, np.int64),
        line_donor_side=read_only(line_donor_side, np.int64),
        lead_line=read_only(lead_line, np.int64),
        tri_line=read_only(tri[:, 0], np.int64),
        tri_strip=read_only(tri_strip, np.int64),
        tri_side=read_only(tri[:, 2], np.int64),
        tri_apex=read_only(tri[:, 3], np.int64),
        tri_path=read_only(tri[:, 4:6], np.int64),
        tri_width=read_only(np.linalg.norm(nodes[:, 1] - nodes[:, 0], axis=-1), np.float64),
        tri_part=read_only(layout.strip_part[tri_strip], np.int64),
        seg_index=read_only(seg[:, 0], np.int64),
        seg_strip=read_only(seg[:, 1], np.int64),
        seg_side=read_only(seg[:, 2], np.int64),
        seg_runs_aft=read_only(seg[:, 3], np.int64),
        seg_sign=read_only([w[4] for w in weights], np.float64),
        columns=read_only(columns, np.int64),
        column_start=read_only(np.concatenate(([0], np.cumsum(counts))), np.int64),
        column_triangles=read_only(column_triangles, np.int64),
    )


@dataclass(frozen=True, eq=False)
class PatchForm:
    """The form of the patch on the device (`patch_form`): the arrays of `tables` (fp32, int32;
    the same names) and the counts `lines` (L), `triangles` (P), `weights` (W) and `columns`
    (C). `tables` keeps the host values."""

    tables: PatchTables
    lines: int
    triangles: int
    weights: int
    columns: int
    line_sides: wp.array
    line_sign: wp.array
    line_donor_side: wp.array
    lead_line: wp.array
    tri_line: wp.array
    tri_strip: wp.array
    tri_side: wp.array
    tri_apex: wp.array
    tri_path: wp.array
    tri_width: wp.array
    tri_part: wp.array
    seg_index: wp.array
    seg_strip: wp.array
    seg_side: wp.array
    seg_runs_aft: wp.array
    seg_sign: wp.array
    column_ring: wp.array
    column_start: wp.array
    column_triangles: wp.array


def patch_form(layout: Layout, device: Any) -> PatchForm:
    """The form of the patch of `layout` on `device` (`patch_tables`, then cast)."""
    tables = patch_tables(layout)
    return PatchForm(
        tables=tables,
        lines=len(tables.line_sign),
        triangles=len(tables.tri_strip),
        weights=len(tables.seg_index),
        columns=len(tables.columns),
        line_sides=ints(tables.line_sides, device),
        line_sign=ints(tables.line_sign, device),
        line_donor_side=ints(tables.line_donor_side, device),
        lead_line=ints(tables.lead_line, device),
        tri_line=ints(tables.tri_line, device),
        tri_strip=ints(tables.tri_strip, device),
        tri_side=ints(tables.tri_side, device),
        tri_apex=ints(tables.tri_apex, device),
        tri_path=ints(tables.tri_path, device),
        tri_width=floats(tables.tri_width, device),
        tri_part=ints(tables.tri_part, device),
        seg_index=ints(tables.seg_index, device),
        seg_strip=ints(tables.seg_strip, device),
        seg_side=ints(tables.seg_side, device),
        seg_runs_aft=ints(tables.seg_runs_aft, device),
        seg_sign=floats(tables.seg_sign, device),
        column_ring=ints(tables.columns, device),
        column_start=ints(tables.column_start, device),
        column_triangles=ints(tables.column_triangles, device),
    )


@dataclass(frozen=True, eq=False)
class StepPatch:
    """The patch of one step on the device (`launch_patch`). S strips, L lines, P triangles, W
    weighted segments of the form.

    - `lead` (S, 2) vec3: the start corners of the wakes (`JunctionWake.lead`), the `lead` of
      `wake.launch_wake`.
    - `corners` (P, 4) vec3: the triangles in the corner order of a ring (a triangle that this
      step leaves out has two equal path points). `core` (P,) vec4: their radii
      (`kernels.patch_core`). `part`, `strip` (P,) int32: the part and the patched strip of each
      triangle (the arrays of the form).
    - `seg_weight` (W,) fp32: the weight of each weighted segment of the form
      (`PatchForm.seg_index`, `seg_strip`); 0 where this step does not cover the segment.
    - `sign_flag` (1,) int32: 1 when a gap has not the sign of the build.
    - `common`, `direction` (L,) vec3: the common point and the unit vector aft along each line.
    """

    lead: wp.array
    corners: wp.array
    core: wp.array
    part: wp.array
    strip: wp.array
    seg_weight: wp.array
    sign_flag: wp.array
    common: wp.array
    direction: wp.array


def step_patch(dl: DeviceLayout, form: PatchForm, device: Any) -> StepPatch:
    """New arrays of the patch of one step (zeros) for the form `form` of the layout `dl`."""
    return StepPatch(
        lead=wp.zeros((dl.strips, 2), dtype=wp.vec3, device=device),
        corners=wp.zeros((form.triangles, 4), dtype=wp.vec3, device=device),
        core=wp.zeros(form.triangles, dtype=wp.vec4, device=device),
        part=form.tri_part,
        strip=form.tri_strip,
        seg_weight=wp.zeros(form.weights, dtype=wp.float32, device=device),
        sign_flag=wp.zeros(1, dtype=wp.int32, device=device),
        common=wp.zeros(form.lines, dtype=wp.vec3, device=device),
        direction=wp.zeros(form.lines, dtype=wp.vec3, device=device),
    )


def _check(dl: DeviceLayout, form: PatchForm, patch: StepPatch, site: str) -> None:
    if patch.lead.shape != (dl.strips, 2) or patch.corners.shape[0] != form.triangles or (
            patch.seg_weight.shape[0] != form.weights or patch.common.shape[0] != form.lines):
        raise ValueError(f"{site}: the patch arrays are not those of the form (step_patch)")


def launch_patch(dl: DeviceLayout, form: PatchForm, geometry: StepGeometry, wake_core: float,
                 out: StepPatch, device: Any) -> None:
    """The twin of `junction.junction_wake` and `kernels.patch_core` into `out`: the values of
    the form at the step geometry `geometry` (the aft corners `geometry.aft`, the front corners
    of the rings, the trailing-edge nodes and the bound segments). `wake_core`: `delta_v` of the
    patch core (0: no core). Two launches, and one more each for the triangles and the weights
    when the form has them."""
    _check(dl, form, out, "launch_patch")
    wp.launch(patch_lines, dim=1, device=device,
              inputs=[form.line_sides, form.line_sign, geometry.te_nodes, geometry.corners,
                      dl.te_ring, geometry.aft, GAP_ROUND_OFF],
              outputs=[out.common, out.direction, out.sign_flag])
    wp.launch(patch_lead, dim=dl.strips, device=device,
              inputs=[form.lead_line, geometry.aft, out.common], outputs=[out.lead])
    if form.triangles:
        wp.launch(patch_triangles, dim=form.triangles, device=device,
                  inputs=[form.tri_line, form.tri_strip, form.tri_side, form.tri_apex,
                          form.tri_path, form.tri_width, form.line_donor_side, geometry.corners,
                          geometry.aft, out.common, out.direction, float(wake_core)],
                  outputs=[out.corners, out.core])
    if form.weights:
        wp.launch(patch_weights, dim=form.weights, device=device,
                  inputs=[form.seg_index, form.seg_strip, form.seg_side, form.seg_runs_aft,
                          form.seg_sign, geometry.seg_start, geometry.seg_end, geometry.aft],
                  outputs=[out.seg_weight])


def launch_patch_columns(dl: DeviceLayout, form: PatchForm, geometry: StepGeometry,
                         patch: StepPatch, matrix: wp.array, device: Any,
                         image: SurfaceArrays | None = None) -> None:
    """The twin of `kernels.add_patch`: adds to `matrix` (R, R) fp32 the velocity of each
    triangle of `patch` at the collocation points of `geometry`, along `geometry.normals`, in
    the column of the trailing-edge ring of its strip; the core at the points of another part
    only. No launch when the form has no triangle. With `image` (`surface.SurfaceArrays`, the
    mirror points done) the launch runs at the mirror collocation points along the image
    normals `-(M n)`: it adds the image of the triangles (free-surface design 5.2), and the
    caller makes the launch with no image first."""
    _check(dl, form, patch, "launch_patch_columns")
    if matrix.shape != (dl.rings, dl.rings):
        raise ValueError(f"launch_patch_columns: matrix has the shape {matrix.shape}, not "
                         f"{(dl.rings, dl.rings)}")
    if not form.triangles:
        return
    points, normals = geometry.collocation, geometry.normals
    if image is not None:
        points, normals = image.collocation, image.normals
    wp.launch(patch_columns, dim=(dl.rings, form.columns), device=device,
              inputs=[points, normals, dl.ring_part, form.column_ring,
                      form.column_start, form.column_triangles, patch.corners, patch.core,
                      patch.part],
              outputs=[matrix])


def launch_patch_velocity(dl: DeviceLayout, form: PatchForm, patch: StepPatch, points: wp.array,
                          point_part: wp.array, gamma: wp.array, out: wp.array,
                          device: Any, active_index: wp.array | None = None,
                          active_count: wp.array | None = None, image: wp.array | None = None
                          ) -> None:
    """The twin of `loads._from_patch`: adds to `out` (N,) vec3 the velocity at `points` (N,)
    vec3 of the triangles of `patch`, each with the circulation `gamma[te_ring[strip]]` (`gamma`
    (R,) fp32, the bound circulation), with the core at the points of another part
    (`point_part` (N,) int32) only. No point radius and no own segments (ruling P9). No launch
    when the form has no triangle. `active_index`, `active_count`: the list of the points, as
    `velocity.launch_induced` (None and None: each point). `image` (4,) fp32 or None: with the
    pose of the step (`StepInputs.surface`), `points` are mirror points and the velocity of the
    triangles is added as `-M` times the velocity (the image, free-surface design 5.2;
    `_surface_kernels.patch_velocity_image`)."""
    _check(dl, form, patch, "launch_patch_velocity")
    count = points.shape[0]
    if point_part.shape[0] != count or out.shape[0] != count:
        raise ValueError(f"launch_patch_velocity: point_part and out must have the {count} "
                         "values of points")
    if gamma.shape[0] != dl.rings:
        raise ValueError(f"launch_patch_velocity: gamma has {gamma.shape[0]} values, not "
                         f"{dl.rings}")
    check_active_list("launch_patch_velocity", count, active_index, active_count)
    if not form.triangles:
        return
    if image is None:
        wp.launch(patch_velocity, dim=count, device=device,
                  inputs=[points, point_part, gamma, dl.te_ring, patch.strip, patch.part,
                          patch.corners, patch.core, active_index, active_count],
                  outputs=[out])
    else:
        wp.launch(patch_velocity_image, dim=count, device=device,
                  inputs=[points, point_part, gamma, dl.te_ring, patch.strip, patch.part,
                          patch.corners, patch.core, active_index, active_count, image],
                  outputs=[out])
