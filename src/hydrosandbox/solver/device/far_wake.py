"""The merged rows of the far wake on the device: the twin of `reference.far_wake` (the rule, its
sources and its limits are there).

`MergedWake.rows` is a `WakeBuffer` with the row count of the wake of the step, so the segment
table of the step (`segments.wake_segments`) serves it too. Its live rows are the groups."""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any

import warp as wp

from hydrosandbox.solver.device._far_wake_kernels import group_rows, merge_rows, row_places
from hydrosandbox.solver.device.arrays import DeviceLayout
from hydrosandbox.solver.device.wake import WakeBuffer, wake_buffer


@dataclass(frozen=True, eq=False)
class MergedWake:
    """The arrays of the merged wake (made at build). K rows of the wake of the step.

    - `rows`: the merged rows; `rows.live[0]` is the count of the groups. `rows.flags` is not
      written.
    - `front` (K,), `size` (K,) fp32: the foremost body x of the leading corners and the largest
      ring length of each row.
    - `aftmost` (1,) fp32: the smallest body x of the trailing-edge nodes.
    - `first` (K + 1,) int32: the first row of each group, then the count of the live rows.
    """

    rows: WakeBuffer
    front: wp.array
    size: wp.array
    aftmost: wp.array
    first: wp.array


def merged_wake(dl: DeviceLayout, capacity: int, device: Any) -> MergedWake:
    """New arrays for a wake buffer of `capacity` rows."""
    return MergedWake(
        rows=wake_buffer(dl, capacity, device),
        front=wp.zeros(capacity, dtype=wp.float32, device=device),
        size=wp.zeros(capacity, dtype=wp.float32, device=device),
        aftmost=wp.zeros(1, dtype=wp.float32, device=device),
        first=wp.zeros(capacity + 1, dtype=wp.int32, device=device),
    )


def launch_merged(merged: MergedWake, wake: WakeBuffer, te_nodes: wp.array, share: float,
                  device: Any) -> None:
    """The merged rows of `wake` (the rows of the step, after `wake.launch_wake`) into
    `merged.rows`. `te_nodes` (S, 2) vec3: `StepGeometry.te_nodes`. Three launches and
    three fills; no launch size or argument reads a device value."""
    rows = merged.rows
    if (rows.capacity, rows.strips) != (wake.capacity, wake.strips):
        raise ValueError(f"launch_merged: the merged wake is of {rows.capacity} rows of "
                         f"{rows.strips} strips, the buffer of {wake.capacity} rows of "
                         f"{wake.strips} strips")
    merged.front.fill_(-math.inf)
    merged.size.zero_()
    merged.aftmost.fill_(math.inf)
    wp.launch(row_places, dim=(wake.capacity, wake.strips), device=device,
              inputs=[wake.corners, te_nodes, wake.live, wake.strips],
              outputs=[merged.front, merged.size, merged.aftmost])
    wp.launch(group_rows, dim=1, device=device,
              inputs=[merged.front, merged.size, merged.aftmost, wake.live, float(share)],
              outputs=[merged.first, rows.live])
    wp.launch(merge_rows, dim=(wake.capacity, wake.strips), device=device,
              inputs=[merged.first, rows.live, wake.strips, wake.corners, wake.gamma, wake.core],
              outputs=[rows.corners, rows.gamma, rows.core])
