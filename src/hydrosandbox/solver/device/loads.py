"""Phase 6 of the step on the device: the loads (design 19.27, decision 12). The twin of
`loads.loads` as `step.step` calls it. The kernels are in `_loads_kernels`.

`launch_loads` makes, from the circulation of the step:

1. The junction core radii of the bound rings and of the load points (`kernels.bound_core`,
   design 19.17, rule C) at the step geometry (the aft corners of the step are in the
   trailing-edge rings, so the radii of the last ring of each strip change with the speed). The
   ring segment on which a bound segment lies is `DeviceLayout.seg_own_ring` /
   `seg_own_side` (made at build in fp64; a rigid motion does not change it). As in the
   reference, the core is on when `junction_core > 0` and the rings are of more than one part;
   else the radii are 0 (no core).
2. The velocity at the segment middles: the onset of the body (`StepGeometry.middle_onset`),
   plus the bound rings (with the junction core and the own segments of ruling P9), plus all
   K * S rings of the wake buffer with their core radii, by segment
   (`velocity.launch_wake_induced`; ruling P1: a ring that is not live gives 0), plus the
   patch triangles (`junction.launch_patch_velocity`), minus the velocity of the middle from
   the motion of its group (`StepGeometry.middle_velocity`).
3. The force of each bound segment, `density * velocity x (net * (end - start))`, with the net
   circulation `gamma[seg_plus] - gamma[seg_minus]` plus the patch weights times the
   circulation of the trailing-edge ring of the patched strip; the unsteady force of each
   ring, `density * gamma_rate * area * normal`.
4. The sums, in the order of the index lists of `LoadTables` (made at build): a strip gets
   half of each segment that it shares with a neighbour strip, all of its other segments and
   the unsteady force of its rings; a part gets its strips; the moment of a part about the body
   origin is the sum of `middle x force` of its segments plus the sum of `collocation x
   unsteady force` of its rings. A segment is of the part of its ring `seg_plus`.
5. The moment of each strip (`loads.strip_moments`, stage 3, Task 5): the moments of its
   segments with the shares of the strip forces, then the moments of its rings. A launch of
   its own after the sums: the kernels of step 4 keep their code.

`launch_flap_moments` makes, after `launch_loads`, the moment of each flap about its hinge axis
at the pose (`loads.flap_moments`): the check value of the lattice. A launch of its own; the
march step makes it, a captive case does not.

One thread for each strip and one thread for each part: the measurement of the time is in the
report of task 6 of plan 2026-11-24-stage2b-warp-engine. Each launch size is a count of the
build (a Python int); `launch_loads` reads no device value and makes no array, so it can be in a
captured graph.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any

import numpy as np
import warp as wp
from numpy.typing import NDArray

from hydrosandbox.solver.device._loads_kernels import (
    flap_moments,
    part_sums,
    point_radii,
    ring_forces,
    ring_radii,
    ring_radii_raw,
    segment_forces,
    strip_moments,
    strip_sums,
)
from hydrosandbox.solver.device.arrays import DeviceLayout, floats, ints
from hydrosandbox.solver.device.geometry import StepGeometry, StepInputs
from hydrosandbox.solver.device.junction import PatchForm, StepPatch, launch_patch_velocity
from hydrosandbox.solver.device.pods import PodArrays, launch_pod_middle
from hydrosandbox.solver.device.segments import WakeSegments
from hydrosandbox.solver.device.surface import (
    CutArrays,
    SurfaceArrays,
    WaveArrays,
    launch_wave_loads,
)
from hydrosandbox.solver.device.velocity import (
    NO_POINT_CORE,
    launch_induced,
    launch_wake_induced,
    partial_sums,
)
from hydrosandbox.solver.device.wake import WakeBuffer


@dataclass(frozen=True, eq=False)
class LoadTables:
    """The constant index lists of the loads of one layout and one patch form (`load_tables`),
    on the device, int32 (fp32 for `strip_share` and `no_point_core`). R rings, S strips, M
    bound segments, W patch weights, `parts` parts. A list `x` with `x_start` holds the entries
    of item i in `x[x_start[i]:x_start[i + 1]]`, in increasing index order.

    - `point_part` (M,): the part of each load point, `ring_part[seg_plus]`.
    - `no_point_core` (M,): `NO_POINT_CORE` (the wake sum: no point radius).
    - `partner_ring`, `partner_side` (R, 4): for segment k of ring j on a line that a ring of
      the same part shares, the other ring and its segment; else -1.
    - `ring_te` (R,): 1 for a trailing-edge ring.
    - `weight_start` (M + 1,), `weight_list` (W,): the patch weights of each bound segment (an
      index into `PatchForm.seg_index`).
    - `strip_seg_start` (S + 1,), `strip_seg`, `strip_share`: the segments of each strip with
      their share (1, or 0.5 for a segment that two strips share): first the segments of
      `seg_strip`, then those of `seg_strip_other`. `strip_ring_start` (S + 1,), `strip_ring`
      (R,): the rings of each strip.
    - `part_strip_start` (parts + 1,), `part_strip` (S,); `part_seg_start` (parts + 1,),
      `part_seg` (M,); `part_ring_start` (parts + 1,), `part_ring` (R,): the strips, the
      segments and the rings of each part.
    - `many_parts`: True when the rings are of more than one part (the junction core can act).
    - F flaps. `flap_group` (F,): the rigid group of the rings of each flap.
      `flap_seg_start` (F + 1,), `flap_seg`, `flap_share`: the segments of each flap with their
      share (`loads.flap_moments`): first the segments whose `seg_plus` is a ring of the flap
      (share 1, or 0.5 for a segment that two strips share), then the shared segments whose
      `seg_minus` is a ring of the flap (share 0.5). `flap_ring_start` (F + 1,), `flap_ring`:
      the rings of each flap.
    """

    point_part: wp.array
    no_point_core: wp.array
    partner_ring: wp.array
    partner_side: wp.array
    ring_te: wp.array
    weight_start: wp.array
    weight_list: wp.array
    strip_seg_start: wp.array
    strip_seg: wp.array
    strip_share: wp.array
    strip_ring_start: wp.array
    strip_ring: wp.array
    part_strip_start: wp.array
    part_strip: wp.array
    part_seg_start: wp.array
    part_seg: wp.array
    part_ring_start: wp.array
    part_ring: wp.array
    many_parts: bool
    flap_group: wp.array
    flap_seg_start: wp.array
    flap_seg: wp.array
    flap_share: wp.array
    flap_ring_start: wp.array
    flap_ring: wp.array


@dataclass(frozen=True, eq=False)
class StepLoads:
    """The loads of one step on the device (`step_loads`, `launch_loads`). R rings, S strips, M
    bound segments.

    Outputs:
    - `velocity` (M,) vec3: the fluid velocity relative to each segment middle.
    - `strip_force` (S,) vec3: the force of each strip, N.
    - `part_wrench` (parts, 6) fp32: the force (N) and the moment (N m) about the body origin of
      each part, in the order of `Layout.part_names`.
    - `strip_moment` (S,) vec3: the moment of the loads of each strip about the body origin, N m.
    - `flap_moment` (F,) fp32: the moment of each flap about its hinge axis, N m
      (`launch_flap_moments`).

    Work arrays (written by each launch): `segment_force`, `segment_moment` (M,) vec3;
    `unsteady`, `ring_moment` (R,) vec3; `bound`, `induced` (M,) vec3 (the velocity of the
    bound rings; of the wake rings and the patch); `raw_core`, `ring_core` (R,) vec4 and
    `point_core` (M,) fp32 (the junction core radii); `partial` (M, `velocity.CHUNKS`) vec3
    (the partial sums of `launch_induced` and `launch_wake_induced`). `tables`: the index lists.
    """

    velocity: wp.array
    strip_force: wp.array
    part_wrench: wp.array
    strip_moment: wp.array
    flap_moment: wp.array
    segment_force: wp.array
    segment_moment: wp.array
    unsteady: wp.array
    ring_moment: wp.array
    bound: wp.array
    induced: wp.array
    raw_core: wp.array
    ring_core: wp.array
    point_core: wp.array
    partial: wp.array
    tables: LoadTables


def _lists(index: NDArray[np.int64], count: int) -> tuple[NDArray[np.int64], NDArray[np.int64]]:
    """`(start (count + 1,), entries)`: the entries 0 to N - 1 grouped by `index` (N,), each
    group in increasing order."""
    order = np.argsort(index, kind="stable")
    start = np.concatenate(([0], np.cumsum(np.bincount(index, minlength=count))))
    return start, order


def _partners(plus: NDArray[np.int64], minus: NDArray[np.int64], side: NDArray[np.int64],
              ring_part: NDArray[np.int64]) -> tuple[NDArray[np.int64], NDArray[np.int64]]:
    """`(partner_ring, partner_side)` (R, 4) of `LoadTables` (the shared lines of
    `kernels.bound_core`). `ValueError` when one ring segment is on two shared lines."""
    rings = len(ring_part)
    ring = np.full((rings, 4), -1, dtype=np.int64)
    other = np.full((rings, 4), -1, dtype=np.int64)
    shared = np.flatnonzero((minus >= 0) & (ring_part[plus] == ring_part[np.maximum(minus, 0)]))
    for m in shared:
        a, k_a = int(plus[m]), int(side[m])
        b, k_b = int(minus[m]), (k_a + 2) % 4
        if ring[a, k_a] >= 0 or ring[b, k_b] >= 0:
            raise ValueError(f"load_tables: a ring segment is on two shared lines (bound "
                             f"segment {m}, rings {a} and {b})")
        ring[a, k_a], other[a, k_a] = b, k_b
        ring[b, k_b], other[b, k_b] = a, k_a
    return ring, other


def load_tables(dl: DeviceLayout, form: PatchForm, device: Any) -> LoadTables:
    """The index lists of the loads of the layout `dl` and the patch form `form` on `device`
    (`LoadTables`). Made on the host at build from the index arrays of `dl` and the tables of
    `form`."""
    plus = dl.seg_plus.numpy().astype(np.int64)
    minus = dl.seg_minus.numpy().astype(np.int64)
    seg_strip = dl.seg_strip.numpy().astype(np.int64)
    other = dl.seg_strip_other.numpy().astype(np.int64)
    ring_part = dl.ring_part.numpy().astype(np.int64)
    ring_strip = dl.ring_strip.numpy().astype(np.int64)
    strip_part = dl.strip_part.numpy().astype(np.int64)
    te_ring = dl.te_ring.numpy().astype(np.int64)
    side = dl.seg_own_side.numpy()[:, 0].astype(np.int64)
    rings, strips, segments, parts = dl.rings, dl.strips, dl.segments, dl.parts

    partner_ring, partner_side = _partners(plus, minus, side, ring_part)
    ring_te = np.zeros(rings, dtype=np.int64)
    ring_te[te_ring] = 1
    weight_start, weight_list = _lists(np.asarray(form.tables.seg_index, dtype=np.int64),
                                       segments)

    shared = np.flatnonzero(other >= 0)
    first_start, first = _lists(seg_strip, strips)
    second_start, second = _lists(other[shared], strips)
    second = shared[second]
    strip_seg: list[NDArray[np.int64]] = []
    for s in range(strips):
        strip_seg.append(first[first_start[s]:first_start[s + 1]])
        strip_seg.append(second[second_start[s]:second_start[s + 1]])
    entries = np.concatenate(strip_seg)
    strip_seg_start = np.concatenate(([0], np.cumsum(np.bincount(seg_strip, minlength=strips)
                                                      + np.bincount(other[shared],
                                                                    minlength=strips))))
    strip_share = np.where(other[entries] >= 0, 0.5, 1.0)
    strip_ring_start, strip_ring = _lists(ring_strip, strips)
    part_strip_start, part_strip = _lists(strip_part, parts)
    part_seg_start, part_seg = _lists(ring_part[plus], parts)
    part_ring_start, part_ring = _lists(ring_part, parts)

    ring_flap = dl.ring_flap.numpy().astype(np.int64)
    flaps = dl.flaps
    plus_flap = ring_flap[plus]
    minus_flap = np.where(other >= 0, ring_flap[np.maximum(minus, 0)], -1)
    flap_seg: list[NDArray[np.int64]] = []
    flap_share: list[NDArray[np.float64]] = []
    for f in range(flaps):
        as_plus = np.flatnonzero(plus_flap == f)
        as_minus = np.flatnonzero(minus_flap == f)
        flap_seg += [as_plus, as_minus]
        flap_share += [np.where(other[as_plus] >= 0, 0.5, 1.0), np.full(len(as_minus), 0.5)]
    flap_seg_start = np.concatenate(([0], np.cumsum(
        np.bincount(plus_flap[plus_flap >= 0], minlength=flaps)
        + np.bincount(minus_flap[minus_flap >= 0], minlength=flaps))))
    has_flap = ring_flap >= 0
    flap_ring_start = np.concatenate(([0], np.cumsum(np.bincount(ring_flap[has_flap],
                                                                 minlength=flaps))))
    flap_ring = np.flatnonzero(has_flap)[np.argsort(ring_flap[has_flap], kind="stable")]
    ring_group = dl.ring_group.numpy().astype(np.int64)
    flap_group = ring_group[[int(flap_ring[flap_ring_start[f]]) for f in range(flaps)]]
    return LoadTables(
        point_part=ints(ring_part[plus], device),
        no_point_core=floats(np.full(segments, NO_POINT_CORE), device),
        partner_ring=ints(partner_ring, device),
        partner_side=ints(partner_side, device),
        ring_te=ints(ring_te, device),
        weight_start=ints(weight_start, device),
        weight_list=ints(weight_list, device),
        strip_seg_start=ints(strip_seg_start, device),
        strip_seg=ints(entries, device),
        strip_share=floats(strip_share, device),
        strip_ring_start=ints(strip_ring_start, device),
        strip_ring=ints(strip_ring, device),
        part_strip_start=ints(part_strip_start, device),
        part_strip=ints(part_strip, device),
        part_seg_start=ints(part_seg_start, device),
        part_seg=ints(part_seg, device),
        part_ring_start=ints(part_ring_start, device),
        part_ring=ints(part_ring, device),
        many_parts=bool(np.unique(ring_part).size > 1),
        flap_group=ints(flap_group, device),
        flap_seg_start=ints(flap_seg_start, device),
        flap_seg=ints(np.concatenate(flap_seg) if flaps else np.zeros(0), device),
        flap_share=floats(np.concatenate(flap_share) if flaps else np.zeros(0), device),
        flap_ring_start=ints(flap_ring_start, device),
        flap_ring=ints(flap_ring, device),
    )


def step_loads(dl: DeviceLayout, form: PatchForm, device: Any) -> StepLoads:
    """New arrays of the loads of the layout `dl` with the patch form `form` (zeros), and their
    index lists (`load_tables`). Make them at build: `launch_loads` makes no array."""
    rings, segments = dl.rings, dl.segments

    def vec3s(count: int) -> wp.array:
        return wp.zeros(count, dtype=wp.vec3, device=device)

    return StepLoads(
        velocity=vec3s(segments),
        strip_force=vec3s(dl.strips),
        part_wrench=wp.zeros((dl.parts, 6), dtype=wp.float32, device=device),
        strip_moment=vec3s(dl.strips),
        flap_moment=wp.zeros(dl.flaps, dtype=wp.float32, device=device),
        segment_force=vec3s(segments),
        segment_moment=vec3s(segments),
        unsteady=vec3s(rings),
        ring_moment=vec3s(rings),
        bound=vec3s(segments),
        induced=vec3s(segments),
        raw_core=wp.zeros(rings, dtype=wp.vec4, device=device),
        ring_core=wp.zeros(rings, dtype=wp.vec4, device=device),
        point_core=wp.zeros(segments, dtype=wp.float32, device=device),
        partial=partial_sums(segments, device),
        tables=load_tables(dl, form, device),
    )


def launch_loads(dl: DeviceLayout, form: PatchForm, geometry: StepGeometry, wake: WakeBuffer,
                 segs: WakeSegments, patch: StepPatch, gamma: wp.array, gamma_rate: wp.array,
                 density_kgm3: float, junction_core: float, out: StepLoads,
                 device: Any, image: SurfaceArrays | None = None,
                 wave: tuple[WaveArrays, CutArrays] | None = None,
                 pods: tuple[PodArrays, StepInputs] | None = None) -> None:
    """The twin of `loads.loads` as `step.step` calls it (module docstring), into `out`.

    `geometry`: the step geometry (with the aft corners); `wake`: the wake rows of the step
    (`wake.launch_wake`) and `segs` their segments (`segments.wake_segments`); `patch`: the
    patch of the step (`junction.launch_patch`); `gamma`, `gamma_rate` (R,) fp32: the
    circulation and its rate; `density_kgm3`: the fluid density;
    `junction_core`: `delta_v` of the junction core (`hs.Solve.wake_core`; 0: no core), a
    finite number of 0 or more. 12 launches, and one more for the patch when the form has a
    triangle. With `image` (the arrays of the image, `surface.launch_mirror` done; free-surface
    design 5.2) each of the three sums of step 2 runs again at the mirror middles and adds its
    image: the middle keeps its part and its core radius, and the image of the own segment gives
    nothing at a chordwise segment of a strut (`reference.loads`); 5 launches more, and one more
    for the patch. With `wave` (the arrays of the wave part and of the cut; only with `image`,
    free-surface design 5.5) the wave velocity of `gamma` at the wet segment middles is added after
    the image (`surface.launch_wave_loads`). With `pods` (the arrays of the pods and the inputs of
    the step) the flow of the pods is added there too. `ValueError` on a shape that does not fit or
    a `junction_core` that is not a finite number of 0 or more."""
    site = "launch_loads"
    factor = float(junction_core)
    if not (math.isfinite(factor) and factor >= 0.0):
        raise ValueError(f"{site}: junction_core={factor:g} is not a finite number of 0 or more")
    rings, segments = dl.rings, dl.segments
    for name, array in (("gamma", gamma), ("gamma_rate", gamma_rate)):
        if array.shape != (rings,):
            raise ValueError(f"{site}: {name} has the shape {array.shape}, not {(rings,)}")
    if wake.strips != dl.strips:
        raise ValueError(f"{site}: the wake buffer has {wake.strips} strips, not {dl.strips}")
    if out.velocity.shape[0] != segments or out.unsteady.shape[0] != rings or (
            out.tables.weight_list.shape[0] != form.weights):
        raise ValueError(f"{site}: out is not made for this layout and form (step_loads)")
    tables = out.tables
    if not tables.many_parts:
        factor = 0.0
    density = float(density_kgm3)

    # 1. The junction core radii (all 0 with no core).
    wp.launch(ring_radii_raw, dim=rings, device=device, inputs=[geometry.corners, factor],
              outputs=[out.raw_core])
    wp.launch(ring_radii, dim=rings, device=device,
              inputs=[out.raw_core, tables.partner_ring, tables.partner_side, tables.ring_te],
              outputs=[out.ring_core])
    wp.launch(point_radii, dim=segments, device=device,
              inputs=[out.ring_core, dl.seg_own_ring, dl.seg_own_side, dl.seg_chordwise],
              outputs=[out.point_core])

    # 2. The velocity at the middles: the bound rings (own segments, ruling P9), the wake rings
    # (no own segments, no point radius), then the patch added to the wake velocity.
    middle = geometry.seg_middle
    launch_induced(middle, tables.point_part, out.point_core, geometry.corners, gamma,
                   out.ring_core, dl.ring_part, rings, out.bound, out.partial, device,
                   own_ring=dl.seg_own_ring, own_side=dl.seg_own_side)
    launch_wake_induced(middle, tables.point_part, tables.no_point_core, wake, wake.core, segs,
                        out.induced, out.partial, device)
    launch_patch_velocity(dl, form, patch, middle, tables.point_part, gamma, out.induced, device)
    if image is not None:
        launch_induced(image.middle, tables.point_part, out.point_core, geometry.corners, gamma,
                       out.ring_core, dl.ring_part, rings, out.bound, out.partial, device,
                       own_ring=dl.seg_image_ring, own_side=dl.seg_image_side, image=image.pose)
        launch_wake_induced(image.middle, tables.point_part, tables.no_point_core, wake,
                            wake.core, segs, out.induced, out.partial, device, image=image.pose)
        launch_patch_velocity(dl, form, patch, image.middle, tables.point_part, gamma,
                              out.induced, device, image=image.pose)
        if wave is not None:
            launch_wave_loads(wave[0], geometry, wave[1], image, gamma, out.induced, device)

    if pods is not None:
        launch_pod_middle(pods[0], pods[1], gamma, out.induced, device)

    # 3. The forces of the segments and of the rings.
    wp.launch(segment_forces, dim=segments, device=device,
              inputs=[geometry.middle_onset, out.bound, out.induced, geometry.middle_velocity,
                      gamma, dl.seg_plus, dl.seg_minus, tables.weight_start, tables.weight_list,
                      patch.seg_weight, form.seg_strip, dl.te_ring, geometry.seg_start,
                      geometry.seg_end, middle, density],
              outputs=[out.velocity, out.segment_force, out.segment_moment])
    wp.launch(ring_forces, dim=rings, device=device,
              inputs=[gamma_rate, dl.area_m2, geometry.normals, geometry.collocation, density],
              outputs=[out.unsteady, out.ring_moment])

    # 4. The sums.
    wp.launch(strip_sums, dim=dl.strips, device=device,
              inputs=[tables.strip_seg_start, tables.strip_seg, tables.strip_share,
                      tables.strip_ring_start, tables.strip_ring, out.segment_force,
                      out.unsteady],
              outputs=[out.strip_force])
    wp.launch(part_sums, dim=dl.parts, device=device,
              inputs=[tables.part_strip_start, tables.part_strip, tables.part_seg_start,
                      tables.part_seg, tables.part_ring_start, tables.part_ring,
                      out.strip_force, out.segment_moment, out.ring_moment],
              outputs=[out.part_wrench])

    # 5. The moment of each strip.
    wp.launch(strip_moments, dim=dl.strips, device=device,
              inputs=[tables.strip_seg_start, tables.strip_seg, tables.strip_share,
                      tables.strip_ring_start, tables.strip_ring, out.segment_moment,
                      out.ring_moment],
              outputs=[out.strip_moment])


def launch_flap_moments(dl: DeviceLayout, inputs: StepInputs, geometry: StepGeometry,
                        out: StepLoads, device: Any) -> None:
    """The twin of `loads.flap_moments` into `out.flap_moment`, after `launch_loads` wrote the
    forces of the segments and of the rings of `out`: one thread for each flap, with the pose of
    its rigid group from `inputs` (the hinge at the pose) and the lists of `LoadTables`. A
    layout with no flap has no launch. The launch size is a count of the build: it can be in a
    captured graph."""
    if dl.flaps == 0:
        return
    tables = out.tables
    wp.launch(flap_moments, dim=dl.flaps, device=device,
              inputs=[tables.flap_group, dl.hinge_point, dl.hinge_axis, inputs.rotation,
                      inputs.position, tables.flap_seg_start, tables.flap_seg,
                      tables.flap_share, tables.flap_ring_start, tables.flap_ring,
                      geometry.seg_middle, out.segment_force, geometry.collocation,
                      out.unsteady],
              outputs=[out.flap_moment])
