# pyright: reportInvalidTypeForm=false
# A Warp kernel takes its array types as calls (`wp.array(dtype=wp.vec3)`), which the type check
# does not accept in an annotation. This rule is off in the kernel files of the device package
# only; `sea.py` holds the typed launch functions.
"""The Warp kernels of the sea velocity at points (sea design 6.4 and 7): the twin of
`sea.frame.row_velocity`, and the kernels that put it into the onsets of a step with a sea
(`sea.launch_sea_onset`). fp32.

`packed` (SEA_ROWS * ROW_VALUES + 1,) fp32 holds the harmonic rows of the step in the layout of
`sea.frame.ROW_VALUES`, then the count of the live rows as its last value (`sea.write_rows`).
`surface` (4,) fp32 is the pose slot of the step (`geometry.StepInputs.surface`).

This module has the default options of Warp (IEEE `cos`, `sin` and `exp`, no fast math): the
twin band of the sum needs their default accuracy.
"""

import warp as wp

from hydrosandbox.sea.frame import ROW_VALUES
from hydrosandbox.solver.device._surface_kernels import depth_of

ROW = wp.constant(ROW_VALUES)


@wp.func
def sea_velocity(packed: wp.array(dtype=wp.float32), surface: wp.array(dtype=wp.float32),
                 point: wp.vec3) -> wp.vec3:
    """The water velocity of the sea at a body point, in body axes: the sum over the live rows,
    in the order of the rows, of `exp(-decay h) (cosine cos(psi) + sine sin(psi))` with
    `psi = wave . point + phase` (walree1999 eq. 4.23 to 4.25, through the rows of
    `sea.frame.rows`). The decay depth `h` is `max(0, depth_of(surface, point))`: the depth
    below the plane, not less than 0 (sea design 5.3; at a point above the plane: designer, no
    source). The count of the live rows is the last value of `packed`."""
    count = wp.int32(packed[packed.shape[0] - 1])
    depth = wp.max(0.0, depth_of(surface, point))
    total = wp.vec3(0.0, 0.0, 0.0)
    for i in range(count):
        base = i * ROW
        wave = wp.vec3(packed[base], packed[base + 1], packed[base + 2])
        # The stubs of Warp 1.19: `dot` takes `vec3` here.
        psi = wp.dot(wave, point) + packed[base + 3]  # pyright: ignore[reportCallIssue, reportArgumentType]
        decay = wp.exp(-packed[base + 4] * depth)
        cosine = wp.vec3(packed[base + 5], packed[base + 6], packed[base + 7])
        sine = wp.vec3(packed[base + 8], packed[base + 9], packed[base + 10])
        total = total + decay * (wp.cos(psi) * cosine + wp.sin(psi) * sine)
    return total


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


@wp.kernel
def sea_strips(
    packed: wp.array(dtype=wp.float32),
    surface: wp.array(dtype=wp.float32),
    strip_point: wp.array(dtype=wp.vec3),
    te_ring: wp.array(dtype=wp.int32),
    ring_group: wp.array(dtype=wp.int32),
    rotation: wp.array(dtype=wp.mat33),
    position: wp.array(dtype=wp.vec3),
    out: wp.array(dtype=wp.vec3),
):
    """One thread for each strip: `out[s]` is the sea velocity at the strip point of the step.
    The strip point is not in a buffer: it is made here as `_lift_kernels.strip_factors` and
    `_drag_kernels.strip_drag` make it, `rotation[g] * strip_point[s] + position[g]` with `g`
    the rigid group of the trailing-edge ring of the strip."""
    s = wp.tid()
    g = ring_group[te_ring[s]]
    point = wp.mul(rotation[g], strip_point[s]) + position[g]
    out[s] = sea_velocity(packed, surface, point)


@wp.kernel
def add_sea(
    sea: wp.array(dtype=wp.vec3),
    onset: wp.array(dtype=wp.vec3),
):
    """One thread for each point: `onset[i] + sea[i]` into `onset[i]`, the water velocity of
    the sea added to an onset where the gust is added (`reference.step._onset_at`: `walree1999`
    section 4.3; `martin1967` eq. 15, 17a, 52)."""
    i = wp.tid()
    onset[i] = onset[i] + sea[i]
