"""The wake on the device: a buffer of fixed size for the wake rows, the wake phase of a march
step, the right side of the linear system, and the straight wake of a captive case (design
19.27, decisions 4 and 6). The kernels are in `_wake_kernels`.

The buffer (`WakeBuffer`) has K rows of S rings, K from `wake_capacity`; row 0 is the newest.
The count of live rows is a device value (`WakeBuffer.live`): no launch size and no launch
argument reads it (one captured graph). A ring of a row that is not live has corners 0,
circulation 0 and radii 0, so a sum over all K * S rings (`velocity.launch_wake_induced`)
gets no velocity from it.

`launch_wake` is the twin of the wake part of `march_wake`: it reads the rows of the last step
(`state_wake`) and writes the rows of this step into another buffer (`out`), one row aft when
the step sheds a row. The state of a march is then the two buffers in turn.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any

import numpy as np
import warp as wp

from hydrosandbox.solver.device._wake_kernels import (
    cut_fraction,
    cut_row,
    live_rows,
    right,
    row_distance,
    straight_row,
    wake_radii,
    wake_shift,
    wake_shift_sea,
)
from hydrosandbox.solver.device.arrays import DeviceLayout, ints
from hydrosandbox.solver.device.geometry import StepGeometry, StepInputs
from hydrosandbox.solver.device.lift import RingLiftArrays
from hydrosandbox.solver.device.pods import PodArrays, launch_wake_reading
from hydrosandbox.solver.device.sea import SeaArrays
from hydrosandbox.solver.device.segments import WakeSegments
from hydrosandbox.solver.device.surface import SurfaceArrays
from hydrosandbox.solver.device.velocity import NO_POINT_CORE, launch_wake_induced, partial_sums
from hydrosandbox.solver.reference.step import FlowSettings

FLAGS = 2
"""`WakeBuffer.flags`: [the buffer was full and the oldest row went, the cut left no row]."""


def wake_capacity(settings: FlowSettings, speed_low_ms: float) -> int:
    """The count of rows of the wake buffer (design 19.27, decision 6):
    `ceil(wake_length_m / (speed_low_ms * dt_s)) + 1`, with `speed_low_ms` the low end of the
    speed range of the solve (`Solve.speed_range_ms[0]`). No margin for the rates (no
    rule gives one)."""
    return math.ceil(settings.wake_length_m / (speed_low_ms * settings.dt_s)) + 1


@dataclass(frozen=True, eq=False)
class WakeBuffer:
    """The wake rows on the device: K = `capacity` rows of S = `strips` rings, ring `k * S + s`
    is row k, strip s; row 0 is the newest.

    - `corners` (K * S, 4) vec3: the corners in the order of `kernels.straight_wake` (0 and 1
      at the leading edge, span index i and i + 1; 2 and 3 aft, i + 1 and i).
    - `gamma` (K * S,) fp32: the circulation.
    - `core` (K * S,) vec4: the core radii of the four segments (`kernels.march_wake_core`;
      0: no core).
    - `part` (K * S,) int32: the part of the strip of each ring (constant).
    - `live` (1,) int32: the count of live rows. The rows from `live[0]` on have corners 0,
      circulation 0 and radii 0.
    - `flags` (2,) int32, written by each launch: `flags[0]` 1 when K rows were live and the
      step shed a row (the oldest row went, the reference keeps it); `flags[1]` 1 when there
      was a row before the cut and the cut left none (the reference text "no wake").
    """

    corners: wp.array
    gamma: wp.array
    core: wp.array
    part: wp.array
    live: wp.array
    flags: wp.array
    capacity: int
    strips: int


@dataclass(frozen=True, eq=False)
class WakeScratch:
    """The work arrays of `launch_wake` and `launch_right_side` (made at build, no allocation
    in a step). K rows, R rings.

    - `distance` (K,) fp32: the smallest distance of the leading corners of each row to the
      trailing-edge nodes.
    - `fraction` (1,) fp32: the cut fraction `t` of the last live row (design 19.33).
    - `point_core` (R,) fp32: `NO_POINT_CORE` for each collocation point.
    - `velocity` (R,) vec3: the wake velocity at the collocation points.
    - `partial` (R, `velocity.CHUNKS`) vec3: the partial sums of `launch_wake_induced`.
    """

    distance: wp.array
    fraction: wp.array
    point_core: wp.array
    velocity: wp.array
    partial: wp.array


def wake_buffer(dl: DeviceLayout, capacity: int, device: Any) -> WakeBuffer:
    """A new wake buffer of `capacity` rows with no live row: zeros, the part of each ring."""
    if capacity < 1:
        raise ValueError(f"wake_buffer: capacity {capacity} is not 1 or more")
    strips, rings = dl.strips, capacity * dl.strips
    part = np.tile(dl.strip_part.numpy(), capacity)
    return WakeBuffer(
        corners=wp.zeros((rings, 4), dtype=wp.vec3, device=device),
        gamma=wp.zeros(rings, dtype=wp.float32, device=device),
        core=wp.zeros(rings, dtype=wp.vec4, device=device),
        part=ints(part, device),
        live=wp.zeros(1, dtype=wp.int32, device=device),
        flags=wp.zeros(FLAGS, dtype=wp.int32, device=device),
        capacity=capacity,
        strips=strips,
    )


def wake_scratch(dl: DeviceLayout, capacity: int, device: Any) -> WakeScratch:
    """New work arrays for buffers of `capacity` rows of the layout `dl`."""
    return WakeScratch(
        distance=wp.zeros(capacity, dtype=wp.float32, device=device),
        fraction=wp.ones(1, dtype=wp.float32, device=device),
        point_core=wp.full(dl.rings, NO_POINT_CORE, dtype=wp.float32, device=device),
        velocity=wp.zeros(dl.rings, dtype=wp.vec3, device=device),
        partial=partial_sums(dl.rings, device),
    )


def _check(dl: DeviceLayout, site: str, wake: WakeBuffer) -> None:
    if wake.strips != dl.strips:
        raise ValueError(f"{site}: the buffer has {wake.strips} strips, not {dl.strips}")


def _check_lead(dl: DeviceLayout, site: str, name: str, lead: wp.array) -> None:
    if lead.shape != (dl.strips, 2):
        raise ValueError(f"{site}: {name} has the shape {lead.shape}, not {(dl.strips, 2)}")


def launch_wake(dl: DeviceLayout, inputs: StepInputs, geometry: StepGeometry, lead: wp.array,
                last_lead: wp.array, last_gamma: wp.array, state_wake: WakeBuffer,
                out: WakeBuffer, wake_length_m: float, wake_core: float, scratch: WakeScratch,
                device: Any, *, sea: SeaArrays | None = None) -> None:
    """The twin of the wake part of `march_wake`, from the rows of `state_wake` into `out`.

    1. Each live row of `state_wake` is moved by `dt_s` times the onset of the body
       (`wake_advance`). When `inputs.nu[0] > 0` and it is not the first step
       (`inputs.scalars[3]`), the step sheds a new row 0 from `lead` (S, 2) vec3, the start
       corners of this step, and `last_lead` (S, 2) vec3, those of the last step, moved; its
       circulation is `last_gamma[te_ring]` (`last_gamma` (R,) fp32: the circulation of the
       last step). The other rows go one row aft. With K rows live, the oldest row goes and
       `out.flags[0]` is 1.
       With `sea` (a step with a sea, after `sea.launch_sea_step`, which made the sea velocity
       at the corners of `state_wake` in `sea.corner` and at `last_lead` in `sea.lead`): the
       kernel `wake_shift_sea` moves each corner that is moved by `dt_s` times the sea velocity
       at its place before the move too (`reference.step.wake_advance` with a sea:
       `walree1999` section 5.2, "Wake roll-up effect").
    2. The cut: the first row whose leading corners are all farther than `wake_length_m` from
       their trailing-edge nodes (`geometry.te_nodes`) and the rows behind it are not live;
       `out.flags[1]` is 1 when the cut leaves no row.
    3. The cut of the last live row at `wake_length_m` (design 19.33): one fraction `t` for the
       row into `scratch.fraction`, then the aft corners of the row become `lead + t * (aft -
       lead)` when `t < 1`. The nearest line and the one fraction for the row have no source.
    4. The core radii of the live rows (`kernels.march_wake_core`, `wake_core`: `delta_v`, 0
       gives no core); zeros in the rows that are not live.

    `out` must not be `state_wake`. `scratch.distance` holds the distance of each row (step 2).
    Six launches and one fill; no launch size or argument reads a device value."""
    site = "launch_wake"
    if out is state_wake:
        raise ValueError(f"{site}: out is state_wake; give two buffers")
    for wake in (state_wake, out):
        _check(dl, site, wake)
    if state_wake.capacity != out.capacity or scratch.distance.shape[0] != out.capacity:
        raise ValueError(f"{site}: the buffers and the scratch have other row counts "
                         f"({state_wake.capacity}, {out.capacity}, {scratch.distance.shape[0]})")
    _check_lead(dl, site, "lead", lead)
    _check_lead(dl, site, "last_lead", last_lead)
    if last_gamma.shape[0] != dl.rings:
        raise ValueError(f"{site}: last_gamma has {last_gamma.shape[0]} values, not {dl.rings}")
    rows, strips = out.capacity, dl.strips
    # `wake_shift` does not read its two sea arrays (`_wake_kernels._make_wake_shift`): they
    # get arrays of the right type.
    shift, sea_corner, sea_lead = wake_shift, state_wake.corners, last_lead
    if sea is not None:
        shift, sea_corner, sea_lead = wake_shift_sea, sea.corner, sea.lead
    wp.launch(shift, dim=(rows, strips), device=device,
              inputs=[sea_corner, sea_lead, state_wake.corners, state_wake.gamma,
                      state_wake.live, lead, last_lead, last_gamma, dl.te_ring, inputs.nu,
                      inputs.scalars],
              outputs=[out.corners, out.gamma, out.live, out.flags])
    scratch.distance.fill_(math.inf)
    wp.launch(row_distance, dim=(rows, strips), device=device,
              inputs=[out.corners, geometry.te_nodes, out.live], outputs=[scratch.distance])
    wp.launch(live_rows, dim=1, device=device, inputs=[scratch.distance, float(wake_length_m)],
              outputs=[out.live, out.flags, scratch.fraction])
    wp.launch(cut_fraction, dim=(strips, 2), device=device,
              inputs=[out.corners, geometry.te_nodes, out.live, float(wake_length_m)],
              outputs=[scratch.fraction])
    wp.launch(cut_row, dim=strips, device=device,
              inputs=[strips, out.live, scratch.fraction], outputs=[out.corners])
    wp.launch(wake_radii, dim=(rows, strips), device=device,
              inputs=[dl.strip_part, float(wake_core), 1, out.live],
              outputs=[out.corners, out.gamma, out.core])


def launch_right_side(dl: DeviceLayout, geometry: StepGeometry, lift: RingLiftArrays,
                      wake: WakeBuffer, segs: WakeSegments, out: wp.array, scratch: WakeScratch,
                      device: Any, image: SurfaceArrays | None = None,
                      pods: PodArrays | None = None) -> None:
    """The twin of `right_side` into `out` (R,) fp32: `-(scale * (onset . normals_kinematic +
    speed * incidence) + wake velocity . normals)` at each collocation point, with
    `geometry.onset`, the arrays of `lift` (part A, `lift.launch_lift_factors`; with no part A
    `lift.no_lift`: `-(onset . normals_kinematic + wake velocity . normals)`) and the velocity of
    all K * S rings of `wake` (`launch_wake_induced` with the segments `segs` of the buffer, the
    core radii of `wake` at the points of another part; no point radius). The rings that are
    not live give 0. `scratch.velocity` gets the wake velocity. With `image` (the arrays of
    the image, `surface.launch_mirror` done) the wake velocity also has the image of the wake
    rings (free-surface design 5.2): the same sum on the mirror collocation points, added as
    `-M` times the sum. With `pods` the first sum also reads the wake at the points on the pods
    (`pods.launch_wake_reading`), and the wake velocity is in `pods.ring_velocity`."""
    site = "launch_right_side"
    _check(dl, site, wake)
    if out.shape[0] != dl.rings:
        raise ValueError(f"{site}: out has {out.shape[0]} values, not {dl.rings}")
    velocity = scratch.velocity if pods is None else pods.ring_velocity
    if pods is None:
        launch_wake_induced(geometry.collocation, dl.ring_part, scratch.point_core, wake,
                            wake.core, segs, velocity, scratch.partial, device)
    else:
        launch_wake_reading(pods, geometry, wake, segs, device)
    if image is not None:
        launch_wake_induced(image.collocation, dl.ring_part, scratch.point_core, wake,
                            wake.core, segs, velocity, scratch.partial, device,
                            image=image.pose)
    wp.launch(right, dim=dl.rings, device=device,
              inputs=[geometry.onset, lift.normals_kinematic, lift.scale, lift.incidence_rad,
                      lift.speed_ms, velocity, geometry.normals],
              outputs=[out])


def launch_straight_wake(dl: DeviceLayout, lead: wp.array, nu: wp.array, length_m: float,
                         wake_core: float, out: WakeBuffer, device: Any) -> None:
    """The twin of `kernels.straight_wake` and `straight_wake_core` into `out`: one live row
    from the start corners `lead` (S, 2) vec3 along the onset of the body velocity `nu` (6,)
    fp32 over `length_m`, with the radii of `straight_wake_core` (`wake_core`: `delta_v`, 0
    gives no core). The circulation of the row is 0 (the caller writes that of the
    trailing-edge rings after the solve); the other rows hold zeros; the flags are 0. The
    patch radii of `straight_step_wake` are not made here (the junction patch, task 4)."""
    site = "launch_straight_wake"
    _check(dl, site, out)
    _check_lead(dl, site, "lead", lead)
    rows, strips = out.capacity, dl.strips
    wp.launch(straight_row, dim=(rows, strips), device=device,
              inputs=[lead, nu, float(length_m)],
              outputs=[out.corners, out.gamma, out.live, out.flags])
    wp.launch(wake_radii, dim=(rows, strips), device=device,
              inputs=[dl.strip_part, float(wake_core), 0, out.live],
              outputs=[out.corners, out.gamma, out.core])
