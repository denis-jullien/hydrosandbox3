"""The flow of the pods at the lattice on the device: the arrays and the launches of
`pod_flow.PodFlow` (pods design, items 1 to 4 and 8 to 10). The kernels are in `_pod_kernels`.

The tables are made on the host in fp64 (`pod_flow.pod_flow`) and cast to fp32 at the build. A step:

1. `launch_pod_matrix`, after the last ring part of the matrix and before the dry rows;
2. `launch_wake_reading`, in `wake.launch_right_side`: the wake at the collocation points and at the
   points on the pods;
3. `launch_pod_right`, after that right side: the sea and the gust are added there;
4. `launch_pod_middle`, in the loads, before the forces of the segments.

A captive case has the straight wake in the matrix (`launch_pod_columns`), a right side with still
water (`still`), and the water of the solved circulation in the loads (`launch_pod_straight`).
The wet part of each pod comes from the host with the inputs of the step (`StepInputs.pod_wet`).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, cast

import numpy as np
import warp as wp
from numpy.typing import NDArray

from hydrosandbox.solver.device._pod_kernels import (
    fixed_lanes,
    pod_columns,
    pod_matrix,
    pod_middle,
    pod_right,
    pod_still,
    pod_straight,
    pod_unit,
    pod_water,
    ring_lanes,
)
from hydrosandbox.solver.device.arrays import DeviceLayout
from hydrosandbox.solver.device.geometry import StepGeometry, StepInputs
from hydrosandbox.solver.device.segments import WakeSegments
from hydrosandbox.solver.device.velocity import NO_POINT_CORE, launch_wake_induced, partial_sums
from hydrosandbox.solver.pod_flow import PodFlow

if TYPE_CHECKING:
    # `wake` imports this module (`launch_wake_reading`).
    from hydrosandbox.solver.device.wake import WakeBuffer


LANES = 16
"""The lanes of a sum over the columns of a table (a choice of speed only)."""


@dataclass(frozen=True, eq=False)
class PodArrays:
    """The arrays on one device. K pods, A points where the water is read on each, R rings, M
    middles, S strips.

    - The tables, vec3: `ring` (K, R, R), `ring_middle` (K, R, M) and `fixed` (K, 6 + 3 A, R + M),
      the columns of `PodFlow.onset`, then those of `PodFlow.line`.
    - The reading of the wake, in one launch with the collocation points (the time of that launch
      follows the length of the wake, not the count of points): `points`, `part`, `core`,
      `velocity` (R + K A,) and `partial`; `ring_points`, `ring_velocity` (R,) and `pod_points`,
      `induced` (K A,) are parts of them.
    - `sea` (K A,): the sea velocity at the points; `calm` (K A,): zeros, for a step with no sea.
    - `unit` (K, A, S) vec3: the straight wake of a captive case. `reads`: A.
    - `drive` (K, 6 + 3 A) fp32, `lanes` (`LANES`, R + M) and `ring_lanes` (`LANES`, M) vec3: work
      arrays of the sums."""

    ring: wp.array
    ring_middle: wp.array
    fixed: wp.array
    points: wp.array
    part: wp.array
    core: wp.array
    velocity: wp.array
    partial: wp.array
    ring_points: wp.array
    ring_velocity: wp.array
    pod_points: wp.array
    induced: wp.array
    sea: wp.array
    calm: wp.array
    unit: wp.array
    reads: int
    drive: wp.array
    lanes: wp.array
    ring_lanes: wp.array


def pod_arrays(flow: PodFlow, dl: DeviceLayout, device: Any) -> PodArrays:
    """The arrays of `flow` for `dl` on `device`."""
    rings, middles = dl.rings, dl.segments
    pods, points, count = flow.ring.shape[:3]
    if count != rings or points != rings + middles:
        raise ValueError(f"pod_arrays: the tables are for {count} rings and {points - count} "
                         f"middles, not {rings} and {middles}")
    reads = flow.read_m.shape[1]

    def vec3s(values: NDArray[np.float64]) -> wp.array:
        return wp.array(np.ascontiguousarray(values, dtype=np.float32), dtype=wp.vec3,
                        device=device)

    def zeros(shape: int | tuple[int, ...], kind: Any = wp.vec3) -> wp.array:
        return wp.zeros(shape, dtype=kind, device=device)

    def part_of(array: wp.array, first: int, stop: int) -> wp.array:
        return cast(wp.array, array[first:stop])

    size, columns = rings + pods * reads, 6 + 3 * reads
    at = vec3s(np.concatenate([np.zeros((rings, 3)), flow.read_m.reshape(-1, 3)]))
    velocity = zeros(size)
    part = np.concatenate([dl.ring_part.numpy(), np.full(pods * reads, -1)])
    return PodArrays(
        ring=vec3s(flow.ring[:, :rings]),
        ring_middle=vec3s(flow.ring[:, rings:].transpose(0, 2, 1, 3)),
        fixed=vec3s(np.concatenate(
            [flow.onset, flow.line.reshape(pods, points, 3, -1)], axis=3).transpose(0, 3, 1, 2)),
        points=at, part=wp.array(part.astype(np.int32), dtype=wp.int32, device=device),
        core=wp.full(size, NO_POINT_CORE, dtype=wp.float32, device=device),
        velocity=velocity, partial=partial_sums(size, device),
        ring_points=part_of(at, 0, rings), ring_velocity=part_of(velocity, 0, rings),
        pod_points=part_of(at, rings, size), induced=part_of(velocity, rings, size),
        sea=zeros(pods * reads),
        calm=zeros(pods * reads), unit=zeros((pods, reads, dl.strips)), reads=reads,
        drive=zeros((pods, columns), wp.float32), lanes=zeros((LANES, points)),
        ring_lanes=zeros((LANES, middles)),
    )


def launch_pod_matrix(pods: PodArrays, inputs: StepInputs, geometry: StepGeometry,
                      matrix: wp.array, device: Any) -> None:
    """The flow of the pods from the bound rings, added to `matrix` (R, R)."""
    wp.launch(pod_matrix, dim=matrix.shape, device=device,
              inputs=[pods.ring, geometry.normals, inputs.pod_wet], outputs=[matrix])


def launch_wake_reading(pods: PodArrays, geometry: StepGeometry, wake: WakeBuffer,
                        segs: WakeSegments, device: Any) -> None:
    """The velocity of the wake rows `wake` at the collocation points (`pods.ring_velocity`) and at
    the points on the pods (`pods.induced`), in one sum (`velocity.launch_wake_induced`)."""
    wp.copy(pods.ring_points, geometry.collocation)
    launch_wake_induced(pods.points, pods.part, pods.core, wake, wake.core, segs, pods.velocity,
                        pods.partial, device)


def _launch_fixed(pods: PodArrays, device: Any) -> None:
    """The flow of the pods from `pods.drive` (the body motion and the water), into the lanes
    `pods.lanes`."""
    wp.launch(fixed_lanes, dim=pods.lanes.shape, device=device,
              inputs=[pods.fixed, pods.drive, LANES], outputs=[pods.lanes])


def launch_pod_right(pods: PodArrays, inputs: StepInputs, geometry: StepGeometry,
                     right: wp.array, device: Any, *, sea: bool = False, still: bool = False
                     ) -> None:
    """The flow of the pods from the body motion and from the water into the right side `right`
    (R,): the wake of `launch_wake_reading`, with `sea` the sea at the points (`pods.sea`, written
    by `sea.launch_sea_step`), and the gust. With `still` (a captive case, where the wake is in the
    matrix) the body motion only."""
    size = (pods.drive.shape[0], pods.reads)
    if still:
        wp.launch(pod_still, dim=size, device=device, inputs=[inputs.pod_wet, inputs.nu],
                  outputs=[pods.drive])
    else:
        wp.launch(pod_water, dim=size, device=device,
                  inputs=[pods.induced, pods.sea if sea else pods.calm, pods.pod_points,
                          inputs.gust, inputs.pod_wet, inputs.nu, pods.reads],
                  outputs=[pods.drive])
    _launch_fixed(pods, device)
    wp.launch(pod_right, dim=right.shape[0], device=device,
              inputs=[pods.lanes, geometry.normals], outputs=[right])


def launch_pod_middle(pods: PodArrays, inputs: StepInputs, gamma: wp.array, velocity: wp.array,
                      device: Any) -> None:
    """The flow of the pods at the segment middles, added to `velocity` (M,): the fixed part of
    the last `launch_pod_right` or `launch_pod_straight`, and that of the circulation `gamma` (R,)
    of the solve."""
    wp.launch(ring_lanes, dim=pods.ring_lanes.shape, device=device,
              inputs=[pods.ring_middle, inputs.pod_wet, gamma, LANES],
              outputs=[pods.ring_lanes])
    wp.launch(pod_middle, dim=velocity.shape[0], device=device,
              inputs=[pods.lanes, pods.ring_lanes], outputs=[velocity])


def launch_pod_columns(pods: PodArrays, dl: DeviceLayout, inputs: StepInputs,
                       geometry: StepGeometry, wake: WakeBuffer, matrix: wp.array,
                       device: Any) -> None:
    """The flow of the pods from the bound rings and from the straight wake `wake` (one row) of a
    captive case, added to `matrix`."""
    launch_pod_matrix(pods, inputs, geometry, matrix, device)
    wp.launch(pod_unit, dim=pods.unit.shape, device=device,
              inputs=[pods.pod_points, wake.corners, wake.core], outputs=[pods.unit])
    wp.launch(pod_columns, dim=(dl.rings, dl.strips), device=device,
              inputs=[pods.fixed, pods.unit, inputs.pod_wet, geometry.normals, dl.te_ring],
              outputs=[matrix])


def launch_pod_straight(pods: PodArrays, inputs: StepInputs, wake: WakeBuffer, device: Any
                        ) -> None:
    """The fixed part of a captive case with the straight wake and its circulation `wake.gamma`,
    for `launch_pod_middle`."""
    wp.launch(pod_straight, dim=(pods.drive.shape[0], pods.reads), device=device,
              inputs=[pods.unit, wake.gamma, inputs.pod_wet, inputs.nu], outputs=[pods.drive])
    _launch_fixed(pods, device)
