"""The induced velocity on the device: the matrix of the bound rings and the velocity of rings at
points (design 19.27). The kernels and the functions `segment` and `ring` are in
`_velocity_kernels`; later kernels call `segment` and `ring` too.

`launch_matrix` is the twin of `kernels.assemble`, `launch_induced` the twin of
`kernels.induced_velocity` with the core inputs of `kernels._ring_core` (the wake core of
design 19.15 and the junction core of design 19.17, rule C). One thread for each matrix entry
and one thread for each point; a thread sums the rings in their order, so each run gives the
same bits.

`CUTOFF_SINE` (9e-5) is the fp32 guard of decision 8; its docstring in `_velocity_kernels`
gives the measurement that sets it.
"""

from __future__ import annotations

import math
from typing import Any

import warp as wp

from hydrosandbox.solver.device._velocity_kernels import (
    CUTOFF_SINE,
    induced,
    influence,
    ring,
    segment,
)
from hydrosandbox.solver.device.arrays import DeviceLayout
from hydrosandbox.solver.device.geometry import StepGeometry

__all__ = ["CUTOFF_SINE", "NO_POINT_CORE", "launch_induced", "launch_matrix", "ring",
           "segment"]

NO_POINT_CORE = math.inf
"""The point radius of `launch_induced` for a point with no radius of its own: the radius of a
pair is then the radius of the segment."""


def launch_matrix(dl: DeviceLayout, geometry: StepGeometry, matrix: wp.array,
                  device: Any) -> None:
    """The twin of `kernels.assemble` into `matrix` (R, R) fp32: `matrix[i, j]` is the velocity
    of bound ring j with unit circulation at collocation point i, along `normals[i]`, with the
    corners, collocation points and normals of `geometry` (no core). The patch columns are not
    in it."""
    rings = dl.rings
    if matrix.shape != (rings, rings):
        raise ValueError(f"launch_matrix: matrix has the shape {matrix.shape}, not "
                         f"{(rings, rings)}")
    wp.launch(influence, dim=(rings, rings), device=device,
              inputs=[geometry.collocation, geometry.normals, geometry.corners],
              outputs=[matrix])


def launch_induced(points: wp.array, point_part: wp.array, point_core: wp.array,
                   corners: wp.array, gamma: wp.array, core: wp.array, ring_part: wp.array,
                   count: int, out: wp.array, device: Any) -> None:
    """The twin of `kernels.induced_velocity` into `out` (P,) vec3: the velocity at `points`
    (P,) vec3 of the rings 0 to `count - 1` of `corners` (Q, 4) vec3 with the circulation
    `gamma` (Q,) fp32.

    The core: `core` (Q,) vec4, the radius of segment k of each ring (0: no core); `ring_part`
    (Q,) and `point_part` (P,) int32, a ring has its core only at the points of another part;
    `point_core` (P,) fp32, the radius of each point (`NO_POINT_CORE`: none), the radius of a
    pair is the smaller of the two.

    `count` is a fixed Python int (the size of the ring array, known at build; design 19.27,
    decision 4: a launch argument is not a device value). A ring that must give no velocity has
    a circulation of 0 and finite corners."""
    size = points.shape[0]
    if not 0 <= count <= corners.shape[0]:
        raise ValueError(f"launch_induced: count {count} is not in 0 to {corners.shape[0]}")
    for name, array in (("gamma", gamma), ("core", core), ("ring_part", ring_part)):
        if array.shape[0] < count:
            raise ValueError(f"launch_induced: {name} has {array.shape[0]} values, fewer than "
                             f"count {count}")
    for name, array in (("point_part", point_part), ("point_core", point_core), ("out", out)):
        if array.shape[0] != size:
            raise ValueError(f"launch_induced: {name} has {array.shape[0]} values, not the "
                             f"{size} points")
    wp.launch(induced, dim=size, device=device,
              inputs=[points, point_part, point_core, corners, gamma, core, ring_part, count],
              outputs=[out])
