"""Phase 1 of the step on the device (`geometry`) and the inputs of a step (design 19.27,
decisions 3 and 4).

Before each step the host writes the small arrays of `StepInputs` (`write_inputs`): the body
velocity, the pose of each rigid group from the frame tree and its rate (made in fp64, then
cast), the flap angles and their rate, the gust, the pose against calm water (free-surface design
7: four values, read only with the image) and the scalars of the step. The ten arrays are parts of
one packed device array, and the host writes them into one pinned host array; `launch_geometry`
copies that host array to the device in one copy (lever H2 of design 2026-12-07-step-time; the
copy is in the captured graph). `launch_geometry` then makes the arrays of `StepGeometry` on the
device: the twin of `Layout.geometry`, of the point
and middle velocities of `step.step`, of `collocation_onset`, of the onset at the segment
middles (with the gust) and of `aft_corners` with the aft corners put in the trailing-edge rings
(`march_wake`), with the velocity of the trailing-edge nodes from their joints (design
19.34). The kernels are in `_geometry_kernels`.

A captive case (`captive_solve`) uses the geometry of `Layout.geometry`: the aft corners are the
corners of the layout behind the trailing edge, not those of rule D. `write_inputs` with
`layout_aft` sets the switch of `StepInputs.scalars` that keeps them.

The velocity of the points of a rigid group is `rotation_rate x0 + position_rate` (`x0`: the
point at zero joint angles), with the rates of its pose `(pose - last pose) / dt_s` made in fp64
on the host. This is `(moved - last) / dt_s` of the reference, with no difference of two fp32
positions: in fp32 that difference has an error of about 1e-7 m / dt_s, 1.3e-4 of the largest
point velocity of the reference boat in the manoeuvre of the tests (above the kernel band).

The gust (`hs.SineGust`, design 19.27, decision 10; the solver does not import `case`, so the
gust is the protocol `Gust`, which `hs.SineGust` meets): the water velocity at a body point `p` is
`amplitude * cos(wave . (p + shift) + phase_rad)`, `shift` the body origin in the water axes at
the step (`sim.engines.gust_velocity`). The host makes `wave . shift + phase_rad` in fp64 and
reduces it modulo 2 pi (`gust_values`); the device adds `wave . p` in fp32. So the fp32 error of
the phase does not grow with the distance that the body went (at 6 m/s for 600 s, `shift` is
3.6 km, and an fp32 `shift` would have an error of 2.4e-4 m). `StepInputs.scalars` holds the
time of the step, which no kernel reads.
"""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Protocol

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
"""`StepInputs.gust`: amplitude (3, m/s), wave vector `2 pi along / wavelength` (3, rad/m), phase
`wave . shift + phase_rad` modulo 2 pi (rad), on (1.0) or off (0.0)."""
SURFACE_VALUES = 4
"""`StepInputs.surface`: the pose of the step against calm water (free-surface design 5.1 and 7),
`z0_m` (m) and the down unit vector `down` (3,) in body axes; zeros in unbounded water
(`surface.surface_values`). In a step with a sea it holds the plane of the decay depth of the
sea (`sea_step.SeaStep.plane`, sea design 5.3), also in unbounded water (`step` module
docstring)."""
SCALARS = 5
"""`StepInputs.scalars`: `dt_s`, `te_fraction`, `time_s`, first step (1.0) or not (0.0), the aft
corners of the layout (1.0, a captive case) or of rule D (0.0, a march step)."""


class Gust(Protocol):
    """A frozen sinusoidal gust, as `hs.SineGust` (the solver does not import `case`): the water
    velocity `amplitude_ms * cos(2 pi (X . along) / wavelength_m + phase_rad)` at the point X of
    the water axes, `along` used as a unit vector."""

    @property
    def amplitude_ms(self) -> Sequence[float]: ...
    @property
    def wavelength_m(self) -> float: ...
    @property
    def along(self) -> Sequence[float]: ...
    @property
    def phase_rad(self) -> float: ...


Poses = tuple[NDArray[np.float64], NDArray[np.float64]]
"""The rotation (G, 3, 3) and the position (G, 3) of each rigid group, fp64, read-only."""


@dataclass(frozen=True, eq=False)
class StepInputs:
    """The small host-to-device arrays of one step (`write_inputs`). G rigid groups, F flaps.

    - `nu` (6,) fp32: the body velocities u, v, w (m/s) and p, q, r (rad/s).
    - `rotation` (G,) mat33, `position` (G,) vec3: the pose of each rigid group
      (`FrameTree.motion`). `rotation_rate` (G,) mat33, `position_rate` (G,) vec3: their rate,
      `(pose - last pose) / dt_s`, 0 at the first step.
    - `flap` (F + 1,) fp32: the flap angles (rad), the last value 0. `flap_rate` (F + 1,) fp32:
      their rate (rad/s), 0 at the first step, the last value 0.
    - `gust` (`GUST_VALUES`,) fp32: the gust of the step (`gust_values`).
    - `surface` (`SURFACE_VALUES`,) fp32: the pose of the step against calm water, `z0_m` and
      `down` (`surface.surface_values`; zeros with no pose); in a step with a sea, the plane of
      the sea step.
    - `scalars` (5,) fp32: `dt_s`, `te_fraction`, `time_s`, first step (1.0) or not (0.0), the
      aft corners of the layout (1.0) or of rule D (0.0).
    - `pod_wet` (K,) fp32: the wet part of the volume of each pod (no value with no pod).

    The eleven arrays are views of parts of `packed` (T,) fp32 on the device, in the order above
    (no copy of their own). `host` (T,) fp32 is a pinned host array with the same order, and
    `values` its numpy view: `write_inputs` writes there, and `launch_geometry` copies `host` to
    `packed`. Write `host` only when no launch that reads it runs: one step at a time is pending
    on `DeviceEngine` (`start` writes and launches, `finish` synchronizes), so the next
    `write_inputs` comes after the copy.
    """

    nu: wp.array
    rotation: wp.array
    position: wp.array
    rotation_rate: wp.array
    position_rate: wp.array
    flap: wp.array
    flap_rate: wp.array
    gust: wp.array
    surface: wp.array
    scalars: wp.array
    pod_wet: wp.array
    packed: wp.array
    host: wp.array
    values: NDArray[np.float32]


@dataclass(frozen=True, eq=False)
class StepGeometry:
    """The geometry of one step on the device: the twin of `Geometry`, with the aft corners of
    rule D in the corners (in a captive case, those of the layout), and the onsets and the
    velocities of phase 1. R rings, S strips, M bound segments.

    - `corners` (R, 4) vec3: moved by the joints, with the aft corners of the step in corners 2
      and 3 of each trailing-edge ring (`march_wake`).
    - `collocation`, `normals`, `normals_kinematic` (R,) vec3; `flap_arm_m` (R,) fp32 (signed:
      negative for a ring of a moving panel ahead of its pivot, `DeviceLayout.ring_arm_sign`).
    - `te_nodes` (S, 2) vec3; `aft` (S, 2) vec3: the aft corners `[side 0, side 1]`.
    - `seg_start`, `seg_end`, `seg_middle` (M,) vec3.
    - `onset` (R,) vec3: `collocation_onset`, with the gust. With part A of the lift
      corrections `lift.launch_lift_factors` writes it again (the flap rate times `f_d`, along
      the turned normal), before the right side. `middle_onset` (M,) vec3: the onset of the body
      and the gust at the segment middles.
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


def _input_parts(dl: DeviceLayout, pods: int) -> tuple[tuple[str, Any, int, int], ...]:
    """The parts of the packed inputs: (name, Warp type, count of items, fp32 values of one
    item), in the order of the fields of `StepInputs`."""
    groups, flaps = dl.groups, dl.flaps + 1
    return (("nu", wp.float32, 6, 1), ("rotation", wp.mat33, groups, 9),
            ("position", wp.vec3, groups, 3), ("rotation_rate", wp.mat33, groups, 9),
            ("position_rate", wp.vec3, groups, 3), ("flap", wp.float32, flaps, 1),
            ("flap_rate", wp.float32, flaps, 1), ("gust", wp.float32, GUST_VALUES, 1),
            ("surface", wp.float32, SURFACE_VALUES, 1), ("scalars", wp.float32, SCALARS, 1),
            ("pod_wet", wp.float32, pods, 1))


def step_inputs(dl: DeviceLayout, device: wp.Device, pods: int = 0) -> StepInputs:
    """New input arrays of `dl` with `pods` pods on `device`, all 0: the packed device
    array, its views and the pinned host array (`StepInputs`)."""
    parts = _input_parts(dl, pods)
    total = sum(count * size for _, _, count, size in parts)
    packed = wp.zeros(total, dtype=wp.float32, device=device)
    host = wp.zeros(total, dtype=wp.float32, device="cpu", pinned=True)
    address = int(packed.ptr)  # pyright: ignore[reportArgumentType]  (a device array has one)
    views: dict[str, wp.array] = {}
    start = 0
    for name, kind, count, size in parts:
        # A view does not own its memory; `packed` (in the record) keeps it.
        views[name] = (wp.array(ptr=address + 4 * start, dtype=kind, shape=(count,),
                                device=device) if count else wp.zeros(0, dtype=kind,
                                                                      device=device))
        start += count * size
    # `np.asarray` of an fp32 array is the same view (no copy).
    values = np.asarray(host.numpy(), dtype=np.float32)
    return StepInputs(**views, packed=packed, host=host, values=values)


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


def _poses(layout: Layout, angles: Mapping[Signal, float]) -> Poses:
    """The `Poses` of each rigid group at `angles`, as `Layout.geometry` makes them (a missing
    joint angle is 0; `LooksLikeDegrees` above 1.6 rad, as `FrameTree.motion`). The poses are
    plain arrays (`FrameTree.motion_arrays`), with the same values."""
    # The degrees check is for each joint signal of the layout, one time for each call (stricter
    # than a check of the joints on the chain of a group frame only).
    joints = {signal: angle_rad(float(angles.get(signal, 0.0)), str(signal))
              for signal in layout.joint_signals}
    count = len(layout.group_frames)
    rotation = np.empty((count, 3, 3), dtype=np.float64)
    position = np.empty((count, 3), dtype=np.float64)
    for k, frame in enumerate(layout.group_frames):
        rotation[k], position[k] = layout.frames.motion_arrays(frame, joints)
    rotation.setflags(write=False)
    position.setflags(write=False)
    return rotation, position


def _flaps(layout: Layout, angles: Mapping[Signal, float]) -> NDArray[np.float64]:
    """The flap angles (F,) of `angles`, fp64 (a missing angle is 0; `LooksLikeDegrees` above
    1.6 rad, as `Layout.geometry`)."""
    return np.array([angle_rad(float(angles.get(signal, 0.0)), str(signal))
                     for signal in layout.flap_signals], dtype=np.float64)


def gust_values(gust: Gust | None, shift_m: ArrayLike | None) -> NDArray[np.float64]:
    """The values of `StepInputs.gust` (`GUST_VALUES`,) in fp64 for the gust `gust` (None: off,
    all 0) with the body origin at `shift_m` (3,) in the water axes (None: at the origin):
    `amplitude_ms`, `wave = 2 pi along / wavelength_m` (`along` as a unit vector, as
    `SineGust.velocity_ms`), `(wave . shift_m + phase_rad) mod 2 pi`, 1."""
    values = np.zeros(GUST_VALUES)
    if gust is None:
        return values
    shift = np.zeros(3) if shift_m is None else np.asarray(shift_m, dtype=np.float64).reshape(3)
    unit = np.array(gust.along, dtype=np.float64) / math.hypot(*gust.along)
    wave = 2.0 * np.pi * unit / gust.wavelength_m
    values[:3] = gust.amplitude_ms
    values[3:6] = wave
    values[6] = math.fmod(float(wave @ shift) + gust.phase_rad, 2.0 * np.pi)
    values[7] = 1.0
    return values


def write_inputs(
    inputs: StepInputs,
    layout: Layout,
    nu: ArrayLike,
    angles: Mapping[Signal, float],
    last_angles: Mapping[Signal, float],
    settings: FlowSettings,
    time_s: float,
    first: bool,
    *,
    gust: Gust | None = None,
    shift_m: ArrayLike | None = None,
    last_poses: Poses | None = None,
    layout_aft: bool = False,
    surface: ArrayLike | None = None,
    pod_wet: ArrayLike | None = None,
) -> Poses:
    """Write the inputs of one step into `inputs` (host side).

    `angles`: the joint and flap angles of the step; `last_angles`: those of the last step done
    (not read at the `first` step). The pose of each rigid group is
    `layout.frames.motion_arrays(frame, joint angles)` in fp64 (the values of `Layout.geometry`),
    then cast. The rates of the poses and of the flap angles are `(value - last value) / dt_s`
    in fp64, then cast; 0 at the `first` step (`step.step`: the state has no last geometry).
    `gust` and `shift_m`: the gust of the step and the body origin in the water axes
    (`gust_values`; None: no gust). `last_poses`: the poses of `last_angles` when the caller has
    them (None: made from `last_angles`; one set of poses takes about 0.04 ms on the boat and
    0.07 ms on the MiniPOC).
    `layout_aft`: True keeps the aft corners of the layout in the trailing-edge rings (a captive
    case, `captive_solve`); False makes those of rule D (a march step). `surface`: the
    `SURFACE_VALUES` values of the pose against calm water (`surface.surface_values`; None:
    zeros). `pod_wet`: the wet part of each pod (`pod_flow.PodFlow.wet`), or None (no pods).
    Gives the poses of `angles`.

    The values go into the pinned host array `inputs.values` (fp64 cast to fp32, the bits of
    `np.float32`); the device arrays get them at the next `launch_geometry` (one copy)."""
    rotation, position = _poses(layout, angles)
    flap = _flaps(layout, angles)
    if first:
        rotation_rate, position_rate = np.zeros_like(rotation), np.zeros_like(position)
        flap_rate = np.zeros_like(flap)
    else:
        last_rotation, last_position = (_poses(layout, last_angles) if last_poses is None
                                         else last_poses)
        rotation_rate = (rotation - last_rotation) / settings.dt_s
        position_rate = (position - last_position) / settings.dt_s
        flap_rate = (flap - _flaps(layout, last_angles)) / settings.dt_s
    parts = (np.asarray(nu, dtype=np.float64).reshape(6), rotation, position, rotation_rate,
             position_rate, np.append(flap, 0.0), np.append(flap_rate, 0.0),
             gust_values(gust, shift_m),
             np.zeros(SURFACE_VALUES) if surface is None
             else np.asarray(surface, dtype=np.float64).reshape(SURFACE_VALUES),
             np.array([settings.dt_s, settings.te_fraction, time_s, 1.0 if first else 0.0,
                       1.0 if layout_aft else 0.0]),
             np.zeros(0) if pod_wet is None else np.asarray(pod_wet, dtype=np.float64))
    values, start = inputs.values, 0
    for part in parts:
        end = start + part.size
        values[start:end] = part.reshape(-1)
        start = end
    if start != values.shape[0]:
        raise ValueError(f"write_inputs: {start} values for the {values.shape[0]} values of "
                         "inputs (another layout)")
    return rotation, position


def launch_geometry(dl: DeviceLayout, inputs: StepInputs, out: StepGeometry,
                    device: wp.Device) -> None:
    """Phase 1 on the device (module docstring), into `out`. First the copy of the pinned host
    inputs `inputs.host` to `inputs.packed` (the inputs of `write_inputs`). Then three
    launches: the rings, the bound segments, then the strips (the aft corners need the moved
    front corners of the trailing-edge rings)."""
    wp.copy(inputs.packed, inputs.host)
    wp.launch(
        ring_geometry, dim=dl.rings, device=device,
        inputs=[dl.corners, dl.collocation, dl.normals, dl.ring_group, dl.ring_flap,
                dl.ring_arm_sign, dl.hinge_point, dl.hinge_axis, inputs.rotation,
                inputs.position, inputs.flap, inputs.flap_rate, inputs.rotation_rate,
                inputs.position_rate, inputs.nu, inputs.gust],
        outputs=[out.corners, out.collocation, out.normals, out.normals_kinematic,
                 out.flap_arm_m, out.point_velocity, out.onset],
    )
    wp.launch(
        segment_geometry, dim=dl.segments, device=device,
        inputs=[dl.seg_start, dl.seg_end, dl.seg_group, inputs.rotation, inputs.position,
                inputs.rotation_rate, inputs.position_rate, inputs.nu, inputs.gust],
        outputs=[out.seg_start, out.seg_end, out.seg_middle, out.middle_onset,
                 out.middle_velocity],
    )
    wp.launch(
        strip_geometry, dim=dl.strips, device=device,
        inputs=[dl.te_nodes, dl.te_ring, dl.ring_group, inputs.rotation, inputs.position,
                inputs.rotation_rate, inputs.position_rate, inputs.nu, inputs.scalars],
        outputs=[out.corners, out.te_nodes, out.aft],
    )
