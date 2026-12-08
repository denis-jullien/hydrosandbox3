"""Part A of the lift corrections on the device (lift-corrections design 6.2): the twin of
`lift_tables.read_factors` and `kernels.ring_lift` of the reference, with the flap term of
`step.collocation_onset`. The kernels are in `_lift_kernels`.

`DeviceEngine` makes the arrays of `LiftTables` at build only when its settings have section
tables and a lift record (`FlowSettings.tables` and `FlowSettings.lift`, as the reference step
reads them). Then `launch_lift_factors` is in the step graph and in the first captive launch,
after `geometry.launch_geometry` and before the right side, and the right side reads its
`RingLiftArrays`. With no lift record the engine makes `no_lift` (the geometry normals, scale 1,
incidence 0, speed 0: the right side of today, bit for bit) and no launch of this module.

`launch_lift_factors` makes two launches:

1. `strip_factors`, one thread for each strip: the speed of the strip onset (the expression of
   `_drag_kernels.strip_drag`, so the factors and the drag read one Reynolds number) and the
   factors of the strip (`read_factors`);
2. `ring_lift`, one thread for each ring: the kinematic normal turned by `f_d * delta` behind a
   hinge, the values of the strip, and the onset of the ring written again with the flap rate
   times `f_d` along the turned normal (`StepGeometry.onset`: only the right side reads it).

`RingLiftArrays.clamped` holds the clamp flag of each strip (the Reynolds number outside the axis
of a table). No step reads it: the health line of the clamp comes from `sim.validity.DragCheck`
(ruling R1 of the plan: no new line). Each launch size is a count of the build; the launches
read no device value and make no array, so they can be in a captured graph.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import numpy as np
import warp as wp

from hydrosandbox.solver.device._lift_kernels import ring_lift, strip_factors
from hydrosandbox.solver.device.arrays import DeviceLayout, floats, ints
from hydrosandbox.solver.device.geometry import StepGeometry, StepInputs
from hydrosandbox.solver.lift_tables import StripLift


@dataclass(frozen=True, eq=False)
class LiftTables:
    """The arrays of `StripLift` that part A reads, on the device, fp32 (int32 for the counts,
    the indices and the flags). T tables, S strips, `res` the largest Reynolds count.

    - `log_re0`, `dlog_re` (T,), `n_re` (T,): the Reynolds axis of each table.
    - `a_v`, `alpha_0v`, `tau_v` (T * res,): the viscous line of each Reynolds node, flat, node
      r of table t at `t * res + r`. `tau_v` is 0 where the host value is NaN (a table with one
      flap node, or a table that no strip uses): `table_flap` (T,) is 1 for a table whose
      `tau_v` is a number at each node, else 0.
    - `strip_table` (S, 2), `strip_mix` (S,): the two tables of each strip and the weight of the
      second.
    - `alpha_0p`, `tau_p` (S,): the potential values of each strip. `tau_p` is 1 where the host
      value is NaN (a strip with no flap): `strip_flapped` (S,) is 1 for a strip whose `tau_p` is
      a number, else 0.
    - `res`, `viscosity_m2s`: Python values of the build.
    """

    log_re0: wp.array
    dlog_re: wp.array
    n_re: wp.array
    a_v: wp.array
    alpha_0v: wp.array
    tau_v: wp.array
    table_flap: wp.array
    strip_table: wp.array
    strip_mix: wp.array
    alpha_0p: wp.array
    tau_p: wp.array
    strip_flapped: wp.array
    res: int
    viscosity_m2s: float


@dataclass(frozen=True, eq=False)
class RingLiftArrays:
    """The twin of `kernels.RingLift` on the device, and the factors of the strips. R rings, S
    strips.

    - `normals_kinematic` (R,) vec3: the kinematic normals of the right side.
    - `scale`, `incidence_rad`, `speed_ms` (R,) fp32: `f_s`, the added incidence and the speed
      of the strip of each ring.
    - `clamped` (S,) int32: 1 where the Reynolds number of the strip is outside the axis of a
      table that it reads (module docstring).
    - `strip_scale`, `strip_flap_factor`, `strip_incidence_rad`, `strip_speed_ms` (S,) fp32: the
      factors of each strip (`strip_factors`), the work arrays of `ring_lift`.
    """

    normals_kinematic: wp.array
    scale: wp.array
    incidence_rad: wp.array
    speed_ms: wp.array
    clamped: wp.array
    strip_scale: wp.array
    strip_flap_factor: wp.array
    strip_incidence_rad: wp.array
    strip_speed_ms: wp.array


def lift_tables(dl: DeviceLayout, lift: StripLift, device: Any) -> LiftTables:
    """The device arrays of `lift` for `dl`. `ValueError` when `lift` is not made for the S
    strips of `dl`."""
    if lift.strip_table.shape != (dl.strips, 2):
        raise ValueError(f"lift_tables: the lift record has {lift.strip_table.shape[0]} strips, "
                         f"not {dl.strips}")
    count, res = lift.a_v.shape
    tau_v = np.asarray(lift.tau_v, dtype=np.float64)
    tau_p = np.asarray(lift.tau_p, dtype=np.float64)
    known = np.isfinite(tau_p)
    return LiftTables(
        log_re0=floats(lift.log_re0, device),
        dlog_re=floats(lift.dlog_re, device),
        n_re=ints(lift.n_re, device),
        a_v=floats(np.nan_to_num(lift.a_v, nan=0.0).reshape(count * res), device),
        alpha_0v=floats(np.nan_to_num(lift.alpha_0v, nan=0.0).reshape(count * res), device),
        tau_v=floats(np.nan_to_num(tau_v, nan=0.0).reshape(count * res), device),
        table_flap=ints(np.all(np.isfinite(tau_v), axis=1), device),
        strip_table=ints(lift.strip_table, device),
        strip_mix=floats(lift.strip_mix, device),
        alpha_0p=floats(lift.alpha_0p, device),
        tau_p=floats(np.where(known, tau_p, 1.0), device),
        strip_flapped=ints(known, device),
        res=int(res),
        viscosity_m2s=float(lift.viscosity_m2s),
    )


def ring_lift_arrays(dl: DeviceLayout, device: Any) -> RingLiftArrays:
    """New arrays of `launch_lift_factors` for `dl`, all 0."""
    rings, strips = dl.rings, dl.strips

    def values(count: int) -> wp.array:
        return wp.zeros(count, dtype=wp.float32, device=device)

    return RingLiftArrays(
        normals_kinematic=wp.zeros(rings, dtype=wp.vec3, device=device),
        scale=values(rings),
        incidence_rad=values(rings),
        speed_ms=values(rings),
        clamped=wp.zeros(strips, dtype=wp.int32, device=device),
        strip_scale=values(strips),
        strip_flap_factor=values(strips),
        strip_incidence_rad=values(strips),
        strip_speed_ms=values(strips),
    )


def no_lift(dl: DeviceLayout, geometry: StepGeometry, device: Any) -> RingLiftArrays:
    """The arrays of a right side with no part A: `geometry.normals_kinematic` itself (no copy),
    scale 1, added incidence 0 and speed 0 (one constant set of the build). The right side then
    gives the bits of `-(onset . normals_kinematic + wake)`: `1 * x` and `x + 0 * 0` are `x` in
    fp32. The strip arrays are 0; no launch writes them."""
    zeros = ring_lift_arrays(dl, device)
    return RingLiftArrays(
        normals_kinematic=geometry.normals_kinematic,
        scale=wp.full(dl.rings, 1.0, dtype=wp.float32, device=device),
        incidence_rad=zeros.incidence_rad,
        speed_ms=zeros.speed_ms,
        clamped=zeros.clamped,
        strip_scale=zeros.strip_scale,
        strip_flap_factor=zeros.strip_flap_factor,
        strip_incidence_rad=zeros.strip_incidence_rad,
        strip_speed_ms=zeros.strip_speed_ms,
    )


def launch_lift_factors(dl: DeviceLayout, inputs: StepInputs, geometry: StepGeometry,
                        lift_dev: LiftTables, out: RingLiftArrays, device: Any) -> None:
    """Part A of one step or captive case (module docstring), from the inputs `inputs` and the
    geometry `geometry` of `geometry.launch_geometry`, with the tables `lift_dev`, into `out`;
    it writes `geometry.onset` again. Two launches. `ValueError` on a shape that does not fit."""
    site = "launch_lift_factors"
    if out.scale.shape[0] != dl.rings or out.strip_scale.shape[0] != dl.strips:
        raise ValueError(f"{site}: out is not made for this layout (ring_lift_arrays)")
    if lift_dev.strip_mix.shape[0] != dl.strips:
        raise ValueError(f"{site}: the tables are not made for this layout (lift_tables)")
    wp.launch(
        strip_factors, dim=dl.strips, device=device,
        inputs=[dl.strip_point, dl.te_ring, dl.ring_group, dl.strip_chord_m, inputs.rotation,
                inputs.position, inputs.rotation_rate, inputs.position_rate, inputs.nu,
                inputs.gust, lift_dev.strip_table, lift_dev.strip_mix, lift_dev.log_re0,
                lift_dev.dlog_re, lift_dev.n_re, lift_dev.a_v, lift_dev.alpha_0v, lift_dev.tau_v,
                lift_dev.table_flap, lift_dev.alpha_0p, lift_dev.tau_p, lift_dev.strip_flapped,
                lift_dev.res, lift_dev.viscosity_m2s],
        outputs=[out.strip_scale, out.strip_flap_factor, out.strip_incidence_rad,
                 out.strip_speed_ms, out.clamped],
    )
    wp.launch(
        ring_lift, dim=dl.rings, device=device,
        inputs=[dl.ring_strip, dl.ring_group, dl.ring_flap, dl.hinge_axis, inputs.rotation,
                inputs.flap, inputs.flap_rate, inputs.nu, inputs.gust, geometry.collocation,
                geometry.normals, geometry.normals_kinematic, geometry.flap_arm_m,
                geometry.point_velocity, out.strip_scale, out.strip_flap_factor,
                out.strip_incidence_rad, out.strip_speed_ms],
        outputs=[out.normals_kinematic, out.scale, out.incidence_rad, out.speed_ms,
                 geometry.onset],
    )
