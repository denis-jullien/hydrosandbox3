"""The sea on the device (sea design 6.4 and 7): the table of the harmonic rows and the sum of
the sea velocity at points, the twin of `sea.frame.row_velocity`. The kernels are in
`_sea_kernels`.

The host writes the rows of the step (`sea.frame.rows`, fp64) into a pinned host array, cast to
fp32, with the count of the live rows as the last value (`write_rows`). One `wp.copy(sea.packed,
sea.host)` puts them on the device. The table has a fixed capacity `SEA_ROWS`, set at the build:
the launch size does not read the count; the kernel reads it as the bound of its loop over the
rows. Each sum runs over the rows in their order (no atomic add), so the bits do not depend on
the order of the threads.

`SeaArrays` also holds the output buffers of the sea velocity at the points of a step (made at
build): the collocation points, the segment middles, the strip points, the wake corners of the
state and the start corners of the last step.

The pinned array `host` has the rule of the pinned inputs of a step (`geometry.StepInputs`,
`step` module docstring): the copy to the device does not wait for the host, so the host must
not call `write_rows` again before the device has read `host`. One step at a time is pending
on `DeviceEngine`: `start` writes the rows and launches, `finish` waits for the device, so the
next `write_rows` comes after the copy.

A step with a sea (`DeviceEngine`, the sea graph) has the sum at five point sets in one launch,
`launch_sea_step`, after `geometry.launch_geometry`: the copy of the rows; the sums at the
collocation points, at the segment middles, at the strip points, at the wake corners of the
state and at the start corners of the last step (the wake is not yet moved there); and the two
adds into the onsets of the geometry. A captive case has no sea. `launch_sea_points` is the sum
at one array of points (the kernel tests of the sum use it; no step launches it).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

import numpy as np
import warp as wp
from numpy.typing import NDArray

from hydrosandbox.sea.frame import ROW_VALUES
from hydrosandbox.solver.device._sea_kernels import sea_points, sea_points_2d, sea_step
from hydrosandbox.solver.device.arrays import DeviceLayout
from hydrosandbox.solver.device.geometry import SURFACE_VALUES, StepGeometry, StepInputs

if TYPE_CHECKING:
    # `wake` imports this module (`SeaArrays`).
    from hydrosandbox.solver.device.wake import WakeBuffer

SEA_ROWS = 1024
"""The capacity of the table of rows, set at the build (designer; sea design 6.4 says 512: plan
ruling B12, the default sea of three systems has 675 components)."""

_PACKED = SEA_ROWS * ROW_VALUES + 1
"""The values of the table: the rows, then the count of the live rows."""


@dataclass(frozen=True, eq=False)
class SeaArrays:
    """The arrays of the sea on one device (made at build by `sea_arrays`). R rings, M bound
    segments, S strips, K wake rows.

    - `host` (SEA_ROWS * ROW_VALUES + 1,) fp32, a pinned host array: the rows, then the count;
      `values` its NumPy view (`write_rows`).
    - `packed` on the device, the same size: one `wp.copy(packed, host)` fills it.
    - `ring` (R,) vec3: the sea velocity at the collocation points.
    - `middle` (M,) vec3: at the segment middles.
    - `strip` (S,) vec3: at the strip points.
    - `corner` (K * S, 4) vec3: at the wake corners of the state.
    - `lead` (S, 2) vec3: at the start corners of the last step.
    """

    host: wp.array
    values: NDArray[np.float32]
    packed: wp.array
    ring: wp.array
    middle: wp.array
    strip: wp.array
    corner: wp.array
    lead: wp.array


def sea_arrays(dl: DeviceLayout, wake_rows: int, device: Any) -> SeaArrays:
    """New `SeaArrays` of `dl` with `wake_rows` wake rows on `device`, all 0 (no live row)."""
    host = wp.zeros(_PACKED, dtype=wp.float32, device="cpu", pinned=True)
    strips = dl.strips

    def vec3s(shape: int | tuple[int, int]) -> wp.array:
        return wp.zeros(shape, dtype=wp.vec3, device=device)

    return SeaArrays(
        host=host,
        # `np.asarray` of an fp32 array is the same view (no copy).
        values=np.asarray(host.numpy(), dtype=np.float32),
        packed=wp.zeros(_PACKED, dtype=wp.float32, device=device),
        ring=vec3s(dl.rings),
        middle=vec3s(dl.segments),
        strip=vec3s(strips),
        corner=vec3s((wake_rows * strips, 4)),
        lead=vec3s((strips, 2)),
    )


def write_rows(sea: SeaArrays, table: NDArray[np.float64] | None) -> None:
    """Writes the rows `table` (N, ROW_VALUES) fp64 into the pinned host array, cast to fp32,
    and the count N as the last value. None or no row: the count is 0. More than `SEA_ROWS`
    rows is a fault of the code (the simulator refuses such a sea before)."""
    if table is None or len(table) == 0:
        sea.values[-1] = 0.0
        return
    count = len(table)
    if count > SEA_ROWS:
        raise ValueError(f"write_rows: {count} rows, the capacity is {SEA_ROWS}")
    if table.shape != (count, ROW_VALUES):
        raise ValueError(f"write_rows: table has the shape {table.shape}, not "
                         f"({count}, {ROW_VALUES})")
    sea.values[: count * ROW_VALUES] = table.reshape(-1)
    sea.values[-1] = count


def launch_sea_points(sea: SeaArrays, surface: wp.array, points: wp.array, out: wp.array,
                      device: Any) -> None:
    """One launch: `out[i]` is the sea velocity at `points[i]` in body axes, from the rows of
    `sea.packed` and the pose `surface` (4,) fp32. `points` and `out` are 1-D or 2-D arrays of
    vec3 with the same shape."""
    if surface.shape != (SURFACE_VALUES,):
        raise ValueError(f"launch_sea_points: surface has the shape {surface.shape}, not "
                         f"({SURFACE_VALUES},)")
    if sea.packed.shape != (_PACKED,):
        raise ValueError(f"launch_sea_points: packed has the shape {sea.packed.shape}, not "
                         f"({_PACKED},)")
    if points.dtype != wp.vec3 or out.dtype != wp.vec3:
        raise ValueError("launch_sea_points: points and out must be arrays of vec3")
    if out.shape != points.shape:
        raise ValueError(f"launch_sea_points: out has the shape {out.shape}, not "
                         f"{points.shape}")
    if points.ndim not in (1, 2):
        raise ValueError(f"launch_sea_points: points has {points.ndim} axes, not 1 or 2")
    kernel = sea_points if points.ndim == 1 else sea_points_2d
    wp.launch(kernel, dim=points.shape, device=device, inputs=[sea.packed, surface, points],
              outputs=[out])


def launch_sea_step(sea: SeaArrays, dl: DeviceLayout, inputs: StepInputs,
                    geometry: StepGeometry, state_wake: WakeBuffer, last_lead: wp.array,
                    device: Any) -> None:
    """The sea of one step in one launch (`_sea_kernels.sea_step`), after
    `geometry.launch_geometry` and before each launch that reads an onset or moves the wake.
    `dl`: the layout view of the step (with the cut at the plane, the view with the laid-out
    strip points). `state_wake` and `last_lead` (S, 2) vec3: the wake rows of the state and the
    start corners of the last step, those that `wake.launch_wake` gets (not yet moved).

    1. The copy of the pinned rows `sea.host` to `sea.packed` (the rows of `write_rows`).
    2. One launch of `R + M + S + 4 K S + 2 S` threads: the sea velocity at
       `geometry.collocation` into `sea.ring`, at `geometry.seg_middle` into `sea.middle`, at
       the strip points of the step into `sea.strip`, at the corners of the live rows of
       `state_wake` into `sea.corner` (0 in a row that is not live) and at `last_lead` into
       `sea.lead`. The same threads add `sea.ring` to `geometry.onset` and `sea.middle` to
       `geometry.middle_onset`: the onsets of `reference.step._onset_at` with a sea
       (`walree1999` section 4.3).

    The readers: part A of the lift corrections writes `geometry.onset` again, and
    `_lift_kernels.ring_lift_sea` adds `sea.ring` again; `_lift_kernels.strip_factors_sea` and
    `_drag_kernels.strip_drag_sea` read `sea.strip`; `_wake_kernels.wake_shift_sea` reads
    `sea.corner` and `sea.lead`.

    Why one launch (measured in tasks 4 and 5b of plan 2026-12-12-sea-engines, 450 rows: one
    sum launch takes 0.096 ms at 2000 points and 0.248 ms at 50 000 points): below some
    thousand points the time of a sum launch follows the count of the rows, not of the points.
    On the MiniPOC the five sum launches and the two add launches took 0.65 ms; this launch
    takes 0.23 ms.

    The launch size comes from the shapes of the arrays (set at build); no launch argument
    reads a device value. The kernel reads the count of the rows and of the live wake rows."""
    site = "launch_sea_step"
    if inputs.surface.shape != (SURFACE_VALUES,):
        raise ValueError(f"{site}: surface has the shape {inputs.surface.shape}, not "
                         f"({SURFACE_VALUES},)")
    if (sea.ring.shape != geometry.collocation.shape
            or sea.ring.shape != geometry.onset.shape
            or sea.middle.shape != geometry.seg_middle.shape
            or sea.middle.shape != geometry.middle_onset.shape
            or sea.strip.shape != dl.strip_point.shape
            or sea.corner.shape != state_wake.corners.shape
            or sea.lead.shape != last_lead.shape):
        raise ValueError(f"{site}: sea is not made for this layout and this wake (sea_arrays)")
    wp.copy(sea.packed, sea.host)
    size = (sea.ring.shape[0] + sea.middle.shape[0] + sea.strip.shape[0]
            + 4 * sea.corner.shape[0] + 2 * sea.lead.shape[0])
    wp.launch(sea_step, dim=size, device=device,
              inputs=[sea.packed, inputs.surface, geometry.collocation, geometry.seg_middle,
                      dl.strip_point, dl.te_ring, dl.ring_group, inputs.rotation,
                      inputs.position, state_wake.corners, state_wake.live, last_lead],
              outputs=[geometry.onset, geometry.middle_onset, sea.ring, sea.middle, sea.strip,
                       sea.corner, sea.lead])
