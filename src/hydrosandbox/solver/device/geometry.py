"""Phase 1 of the step on the device (`geometry`) and the inputs of a step (design 19.27,
decisions 3 and 4).

Before each step the host writes the small arrays of `StepInputs` (`write_inputs`): the body
velocity, the pose of each rigid group from the frame tree and its rate (made in fp64, then
cast), the flap angles and their rate, and the scalars of the step. `launch_geometry` then
makes the arrays of `StepGeometry` on the device: the twin of `Layout.geometry`, of the point
and middle velocities of `step.step`, of `collocation_onset`, of the onset at the segment
middles and of `aft_corners` with the aft corners put in the trailing-edge rings
(`march_wake`). The kernels are in `_geometry_kernels`.

The velocity of the points of a rigid group is `rotation_rate x0 + position_rate` (`x0`: the
point at zero joint angles), with the rates of its pose `(pose - last pose) / dt_s` made in fp64
on the host. This is `(moved - last) / dt_s` of the reference, with no difference of two fp32
positions: in fp32 that difference has an error of about 1e-7 m / dt_s, 1.3e-4 of the largest
point velocity of the reference boat in the manoeuvre of the tests (above the kernel band).

The gust is 0 here: `StepInputs.gust` and `shift` are kept for the gust kernel of a later task.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass

import numpy as np
import warp as wp
from numpy.typing import ArrayLike, NDArray

from hydrosandbox.handles import Signal
from hydrosandbox.solver.device._geometry_kernels import (
    ring_geometry,
    segment_geometry,
    strip_geometry,
)
from hydrosandbox.solver.device.arrays import DeviceLayout
from hydrosandbox.solver.layout import Layout
from hydrosandbox.solver.reference.step import FlowSettings
from hydrosandbox.units import angle_rad

GUST_VALUES = 8
"""`StepInputs.gust`: amplitude (3), wave vector 2 pi along / wavelength (3), phase, on/off."""
SCALARS = 4
"""`StepInputs.scalars`: `dt_s`, `te_fraction`, `time_s`, first step (1.0) or not (0.0)."""


@dataclass(frozen=True, eq=False)
class StepInputs:
    """The small host-to-device arrays of one step (`write_inputs`). G rigid groups, F flaps.

    - `nu` (6,) fp32: the body velocities u, v, w (m/s) and p, q, r (rad/s).
    - `rotation` (G,) mat33, `position` (G,) vec3: the pose of each rigid group
      (`FrameTree.motion`). `rotation_rate` (G,) mat33, `position_rate` (G,) vec3: their rate,
      `(pose - last pose) / dt_s`, 0 at the first step.
    - `flap` (F + 1,) fp32: the flap angles (rad), the last value 0. `flap_rate` (F + 1,) fp32:
      their rate (rad/s), 0 at the first step, the last value 0.
    - `gust` (8,) fp32 and `shift` (1,) vec3 (the body origin in the water axes): 0, kept for
      the gust kernel of a later task.
    - `scalars` (4,) fp32: `dt_s`, `te_fraction`, `time_s`, first step (1.0) or not (0.0).
    """

    nu: wp.array
    rotation: wp.array
    position: wp.array
    rotation_rate: wp.array
    position_rate: wp.array
    flap: wp.array
    flap_rate: wp.array
    gust: wp.array
    shift: wp.array
    scalars: wp.array


@dataclass(frozen=True, eq=False)
class StepGeometry:
    """The geometry of one step on the device: the twin of `Geometry`, with the aft corners of
    rule D in the corners, and the onsets and the velocities of phase 1. R rings, S strips, M
    bound segments.

    - `corners` (R, 4) vec3: moved by the joints, with the aft corners of the step in corners 2
      and 3 of each trailing-edge ring (`march_wake`).
    - `collocation`, `normals`, `normals_kinematic` (R,) vec3; `flap_arm_m` (R,) fp32.
    - `te_nodes` (S, 2) vec3; `aft` (S, 2) vec3: the aft corners `[side 0, side 1]`.
    - `seg_start`, `seg_end`, `seg_middle` (M,) vec3.
    - `onset` (R,) vec3: `collocation_onset`. `middle_onset` (M,) vec3: the onset of the body
      at the segment middles.
    - `point_velocity` (R,) vec3, `middle_velocity` (M,) vec3: the velocity of the collocation
      points and of the segment middles relative to the body.
    """

    corners: wp.array
    collocation: wp.array
    normals: wp.array
    normals_kinematic: wp.array
    flap_arm_m: wp.array
    te_nodes: wp.array
    aft: wp.array
    seg_start: wp.array
    seg_end: wp.array
    seg_middle: wp.array
    onset: wp.array
    middle_onset: wp.array
    point_velocity: wp.array
    middle_velocity: wp.array


def step_inputs(dl: DeviceLayout, device: wp.Device) -> StepInputs:
    """New input arrays of `dl` on `device`, all 0."""
    return StepInputs(
        nu=wp.zeros(6, dtype=wp.float32, device=device),
        rotation=wp.zeros(dl.groups, dtype=wp.mat33, device=device),
        position=wp.zeros(dl.groups, dtype=wp.vec3, device=device),
        rotation_rate=wp.zeros(dl.groups, dtype=wp.mat33, device=device),
        position_rate=wp.zeros(dl.groups, dtype=wp.vec3, device=device),
        flap=wp.zeros(dl.flaps + 1, dtype=wp.float32, device=device),
        flap_rate=wp.zeros(dl.flaps + 1, dtype=wp.float32, device=device),
        gust=wp.zeros(GUST_VALUES, dtype=wp.float32, device=device),
        shift=wp.zeros(1, dtype=wp.vec3, device=device),
        scalars=wp.zeros(SCALARS, dtype=wp.float32, device=device),
    )


def step_geometry(dl: DeviceLayout, device: wp.Device) -> StepGeometry:
    """New geometry arrays of `dl` on `device`, all 0."""
    rings, strips, segments = dl.rings, dl.strips, dl.segments

    def vec3s(shape: int | tuple[int, int]) -> wp.array:
        return wp.zeros(shape, dtype=wp.vec3, device=device)

    return StepGeometry(
        corners=vec3s((rings, 4)),
        collocation=vec3s(rings),
        normals=vec3s(rings),
        normals_kinematic=vec3s(rings),
        flap_arm_m=wp.zeros(rings, dtype=wp.float32, device=device),
        te_nodes=vec3s((strips, 2)),
        aft=vec3s((strips, 2)),
        seg_start=vec3s(segments),
        seg_end=vec3s(segments),
        seg_middle=vec3s(segments),
        onset=vec3s(rings),
        middle_onset=vec3s(segments),
        point_velocity=vec3s(rings),
        middle_velocity=vec3s(segments),
    )


def _fp32(values: ArrayLike) -> NDArray[np.float32]:
    return np.ascontiguousarray(values, dtype=np.float32)


def _poses(layout: Layout, angles: Mapping[Signal, float]
           ) -> tuple[NDArray[np.float64], NDArray[np.float64]]:
    """The rotation (G, 3, 3) and the position (G, 3) of each rigid group at `angles`, fp64, as
    `Layout.geometry` makes them (a missing joint angle is 0)."""
    joints = {signal: float(angles.get(signal, 0.0)) for signal in layout.joint_signals}
    poses = [layout.frames.motion(frame, joints) for frame in layout.group_frames]
    rotation = np.array([pose.rotation for pose in poses], dtype=np.float64).reshape(-1, 3, 3)
    position = np.array([pose.position_m for pose in poses], dtype=np.float64).reshape(-1, 3)
    return rotation, position


def _flaps(layout: Layout, angles: Mapping[Signal, float]) -> NDArray[np.float64]:
    """The flap angles (F,) of `angles`, fp64 (a missing angle is 0; `LooksLikeDegrees` above
    1.6 rad, as `Layout.geometry`)."""
    return np.array([angle_rad(float(angles.get(signal, 0.0)), str(signal))
                     for signal in layout.flap_signals], dtype=np.float64)


def write_inputs(
    inputs: StepInputs,
    layout: Layout,
    nu: ArrayLike,
    angles: Mapping[Signal, float],
    last_angles: Mapping[Signal, float],
    settings: FlowSettings,
    time_s: float,
    first: bool,
) -> None:
    """Write the inputs of one step into `inputs` (host side).

    `angles`: the joint and flap angles of the step; `last_angles`: those of the last step done
    (not read at the `first` step). The pose of each rigid group is `layout.frames.motion(frame,
    joint angles)` in fp64, as `Layout.geometry` makes it, then cast. The rates of the poses and
    of the flap angles are `(value - last value) / dt_s` in fp64, then cast; 0 at the `first`
    step (`step.step`: the state has no last geometry). `gust` and `shift` are not written."""
    rotation, position = _poses(layout, angles)
    flap = _flaps(layout, angles)
    if first:
        rotation_rate, position_rate = np.zeros_like(rotation), np.zeros_like(position)
        flap_rate = np.zeros_like(flap)
    else:
        last_rotation, last_position = _poses(layout, last_angles)
        rotation_rate = (rotation - last_rotation) / settings.dt_s
        position_rate = (position - last_position) / settings.dt_s
        flap_rate = (flap - _flaps(layout, last_angles)) / settings.dt_s
    inputs.nu.assign(_fp32(np.asarray(nu, dtype=np.float64).reshape(6)))
    inputs.rotation.assign(_fp32(rotation))
    inputs.position.assign(_fp32(position))
    inputs.rotation_rate.assign(_fp32(rotation_rate))
    inputs.position_rate.assign(_fp32(position_rate))
    inputs.flap.assign(_fp32(np.append(flap, 0.0)))
    inputs.flap_rate.assign(_fp32(np.append(flap_rate, 0.0)))
    inputs.scalars.assign(_fp32([settings.dt_s, settings.te_fraction, time_s,
                                 1.0 if first else 0.0]))


def launch_geometry(dl: DeviceLayout, inputs: StepInputs, out: StepGeometry,
                    device: wp.Device) -> None:
    """Phase 1 on the device (module docstring), into `out`. Three launches: the rings, the
    bound segments, then the strips (the aft corners need the moved front corners of the
    trailing-edge rings)."""
    wp.launch(
        ring_geometry, dim=dl.rings, device=device,
        inputs=[dl.corners, dl.collocation, dl.normals, dl.ring_group, dl.ring_flap,
                dl.hinge_point, dl.hinge_axis, inputs.rotation, inputs.position, inputs.flap,
                inputs.flap_rate, inputs.rotation_rate, inputs.position_rate, inputs.nu],
        outputs=[out.corners, out.collocation, out.normals, out.normals_kinematic,
                 out.flap_arm_m, out.point_velocity, out.onset],
    )
    wp.launch(
        segment_geometry, dim=dl.segments, device=device,
        inputs=[dl.seg_start, dl.seg_end, dl.seg_group, inputs.rotation, inputs.position,
                inputs.rotation_rate, inputs.position_rate, inputs.nu],
        outputs=[out.seg_start, out.seg_end, out.seg_middle, out.middle_onset,
                 out.middle_velocity],
    )
    wp.launch(
        strip_geometry, dim=dl.strips, device=device,
        inputs=[dl.te_nodes, dl.te_ring, dl.ring_group, inputs.rotation, inputs.position,
                inputs.nu, inputs.scalars],
        outputs=[out.corners, out.te_nodes, out.aft],
    )
