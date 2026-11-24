"""The constant arrays of a `Layout` on the device (design 19.27, decision 3).

The layout is made in fp64 on the host; `device_layout` casts it last: positions and normals to
`wp.vec3` (fp32), areas to `wp.float32`, indices to `wp.int32`. The shapes are those of
`Layout`. `hinge_point` and `hinge_axis` have one zero row after the flap rows, as
`Layout.geometry` makes them: a ring with no flap (`ring_flap` -1) reads that row.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import numpy as np
import warp as wp
from numpy.typing import ArrayLike

from hydrosandbox.solver.layout import Layout


@dataclass(frozen=True, eq=False)
class DeviceLayout:
    """The constant arrays of a `Layout` on one device. R rings, S strips, M bound segments, G
    rigid groups, F flaps.

    - `corners` (R, 4) vec3; `collocation`, `normals` (R,) vec3; `area_m2` (R,) fp32.
    - `ring_part`, `ring_strip`, `ring_group`, `ring_flap` (R,) int32 (`ring_flap` -1: no flap).
    - `te_ring` (S,) int32; `te_nodes` (S, 2) vec3; `strip_part` (S,) int32.
    - `hinge_point`, `hinge_axis` (F + 1,) vec3, the last row zero.
    - `seg_start`, `seg_end` (M,) vec3; `seg_plus`, `seg_minus`, `seg_strip`, `seg_strip_other`,
      `seg_group`, `seg_chordwise` (M,) int32 (`seg_chordwise` 1 for a chordwise segment).
    - `rings`, `strips`, `segments`, `groups`, `flaps`, `parts`: the counts.
    """

    corners: wp.array
    collocation: wp.array
    normals: wp.array
    area_m2: wp.array
    ring_part: wp.array
    ring_strip: wp.array
    ring_group: wp.array
    ring_flap: wp.array
    te_ring: wp.array
    te_nodes: wp.array
    strip_part: wp.array
    hinge_point: wp.array
    hinge_axis: wp.array
    seg_start: wp.array
    seg_end: wp.array
    seg_plus: wp.array
    seg_minus: wp.array
    seg_strip: wp.array
    seg_strip_other: wp.array
    seg_group: wp.array
    seg_chordwise: wp.array
    rings: int
    strips: int
    segments: int
    groups: int
    flaps: int
    parts: int


def vec3s(values: ArrayLike, device: Any) -> wp.array:
    """A device array of `wp.vec3` from fp64 values (..., 3): the last axis is the vector."""
    return wp.array(np.asarray(values, dtype=np.float32), dtype=wp.vec3, device=device)


def floats(values: ArrayLike, device: Any) -> wp.array:
    """A device array of `wp.float32`."""
    return wp.array(np.asarray(values, dtype=np.float32), dtype=wp.float32, device=device)


def ints(values: ArrayLike, device: Any) -> wp.array:
    """A device array of `wp.int32`."""
    return wp.array(np.asarray(values, dtype=np.int32), dtype=wp.int32, device=device)


def device_layout(layout: Layout, device: Any) -> DeviceLayout:
    """The arrays of `layout` on `device` (module docstring)."""
    zero = np.zeros((1, 3))
    return DeviceLayout(
        corners=vec3s(layout.corners, device),
        collocation=vec3s(layout.collocation, device),
        normals=vec3s(layout.normals, device),
        area_m2=floats(layout.area_m2, device),
        ring_part=ints(layout.ring_part, device),
        ring_strip=ints(layout.ring_strip, device),
        ring_group=ints(layout.ring_group, device),
        ring_flap=ints(layout.ring_flap, device),
        te_ring=ints(layout.te_ring, device),
        te_nodes=vec3s(layout.te_nodes, device),
        strip_part=ints(layout.strip_part, device),
        hinge_point=vec3s(np.vstack((layout.hinge_point, zero)), device),
        hinge_axis=vec3s(np.vstack((layout.hinge_axis, zero)), device),
        seg_start=vec3s(layout.seg_start, device),
        seg_end=vec3s(layout.seg_end, device),
        seg_plus=ints(layout.seg_plus, device),
        seg_minus=ints(layout.seg_minus, device),
        seg_strip=ints(layout.seg_strip, device),
        seg_strip_other=ints(layout.seg_strip_other, device),
        seg_group=ints(layout.seg_group, device),
        seg_chordwise=ints(layout.seg_chordwise, device),
        rings=len(layout.ring_part),
        strips=len(layout.te_ring),
        segments=len(layout.seg_plus),
        groups=len(layout.group_frames),
        flaps=len(layout.flap_signals),
        parts=len(layout.part_names),
    )
