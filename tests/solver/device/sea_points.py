# pyright: reportInvalidTypeForm=false
# A Warp kernel takes its array types as calls (`wp.array(dtype=wp.vec3)`), which the type check
# does not accept in an annotation. This rule is off in the kernel files only.
"""The sum of the sea velocity at one array of points on the device: the instrument of K1 and of
the bit test of the one launch of a step with a sea (`tests/solver/device/test_sea.py`). No step
launches it, so it is here and not in `src` (Minor 9 of the final review of plan B). The
kernels call the sum of a step, `_sea_kernels.sea_velocity`, so they make the same sum.
"""

from typing import Any

import warp as wp

from hydrosandbox.solver.device._sea_kernels import sea_velocity
from hydrosandbox.solver.device.geometry import SURFACE_VALUES
from hydrosandbox.solver.device.sea import _PACKED, SeaArrays


@wp.kernel
def sea_points(
    packed: wp.array(dtype=wp.float32),
    surface: wp.array(dtype=wp.float32),
    points: wp.array(dtype=wp.vec3),
    out: wp.array(dtype=wp.vec3),
):
    """One thread for each point of a 1-D array: `out[i]` is the sea velocity at `points[i]`."""
    i = wp.tid()
    out[i] = sea_velocity(packed, surface, points[i])


@wp.kernel
def sea_points_2d(
    packed: wp.array(dtype=wp.float32),
    surface: wp.array(dtype=wp.float32),
    points: wp.array2d(dtype=wp.vec3),
    out: wp.array2d(dtype=wp.vec3),
):
    """One thread for each point of a 2-D array: `out[i, j]` is the sea velocity at
    `points[i, j]`."""
    i, j = wp.tid()  # pyright: ignore[reportAssignmentType, reportGeneralTypeIssues]
    out[i, j] = sea_velocity(packed, surface, points[i, j])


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
