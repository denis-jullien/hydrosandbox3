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

In a step with a sea (`launch_lift_factors` with `sea`) the two launches are the kernels
`strip_factors_sea` and `ring_lift_sea` of the same source: the onset of the strips and the onset
of the rings that is written again have the water velocity of the sea (`sea` module).

`RingLiftArrays.clamped` holds the clamp flag of each strip (the Reynolds number outside the axis
of a table). No step reads it: the health line of the clamp comes from `sim.validity.DragCheck`
(ruling R1 of the plan: no new line). Each launch size is a count of the build; the launches
read no device value and make no array, so they can be in a captured graph.

Part B (`StripLift.mode` `"coupled"`, lift-corrections design 6.3; the twin of the phase `solve`
of `reference.step.step` and of `simulator.captive_solve`). `DeviceEngine` makes the arrays of
`CouplingArrays` at build only with part B. The launches of this module (each only with part
B):

1. `launch_coupling_start` (a march step): the summed corrections `D` of the state go into the
   work array `CouplingArrays.incidence`, and the right side gets them
   (`right - scale * speed * D`, before the first solve: the solve of part A starts from the
   corrections of the last step);
2. `launch_coupling_pass` with `apply` True, `StripLift.passes` times after a solve (in a
   captive case `CAPTIVE_SOLVES - 1` times): the pass of each strip (`d_alpha` added to `D`)
   and the right side with `d_alpha`; then the engine solves again from the last circulation;
3. `launch_coupling_pass` with `apply` False, after the last solve: the pass gives only the
   difference of each strip and the residual (the largest `|cl_t - cl_l|`, one thread, in the
   order of the strips), then the stall test of each strip (`coupling_stall`, ruling R18 of
   the lift-corrections plan: `alpha_e`, the limits of `StripLift.attached_rad` and the flag,
   so that `sim.validity.DragCheck` reads no table on the host at a step);
4. `launch_coupling_out`: `D`, the stall test and the residual into the packed output (the
   host reads them with the other values of the step, no other read). The commit of a march step
   puts `D` into the state when the step has no fault.

The count of passes is fixed at build: the graph has the launches of each pass one after the
other, with no branch on a device value and no read of the host.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import numpy as np
import warp as wp

from hydrosandbox.solver.device._lift_kernels import (
    advance_delay,
    coupling_out,
    coupling_pass,
    coupling_residual,
    coupling_right,
    coupling_stall,
    ring_lift,
    ring_lift_sea,
    strip_factors,
    strip_factors_sea,
)
from hydrosandbox.solver.device.arrays import DeviceLayout, floats, ints, vec3s
from hydrosandbox.solver.device.geometry import StepGeometry, StepInputs
from hydrosandbox.solver.device.sea import SeaArrays
from hydrosandbox.solver.lift_tables import COUPLING_RELAXATION, StripLift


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
    - `alpha0_rad`, `dalpha_rad`, `n_alpha`, `flap0_rad`, `dflap_rad`, `n_flap` (T,): the
      incidence and the flap axes of each table (part B reads the lift coefficient).
    - `cl` (T * flaps * res * alphas,): `StripLift.cl` flat, cell `(t, f, r, a)` at
      `((t * flaps + f) * res + r) * alphas + a`. `cd`: `StripLift.cd`, the same cells.
    - `attached` (T * flaps * res * 3,): `StripLift.attached_rad` (the limit incidences of the
      stall test of part B) and `StripLift.zero_rad` flat, cell `(t, f, r, side)` at
      `((t * flaps + f) * res + r) * 3 + side` (side 0 low, 1 high, 2 zero lift).
    - `separation`, `gain`: the cells of the stall delay, as `cl`. `chord_axis`, `normal_axis`
      (S,) vec3, `panel` (S,), `panel_turn` (S,): `StripLift.axes`, `panel` and `panel_turn`.
    - `res`, `flaps`, `alphas`, `viscosity_m2s`: Python values of the build (the padded counts
      of `StripLift.cl`).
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
    alpha0_rad: wp.array
    dalpha_rad: wp.array
    n_alpha: wp.array
    flap0_rad: wp.array
    dflap_rad: wp.array
    n_flap: wp.array
    cl: wp.array
    cd: wp.array
    attached: wp.array
    separation: wp.array
    gain: wp.array
    chord_axis: wp.array
    normal_axis: wp.array
    panel: wp.array
    panel_turn: wp.array
    res: int
    flaps: int
    alphas: int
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
    _, flaps, cells, alphas = lift.cl.shape
    if cells != res:
        raise ValueError(f"lift_tables: the lift table has {cells} Reynolds cells and the "
                         f"viscous line {res}")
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
        alpha0_rad=floats(lift.alpha0_rad, device),
        dalpha_rad=floats(lift.dalpha_rad, device),
        n_alpha=ints(lift.n_alpha, device),
        flap0_rad=floats(lift.flap0_rad, device),
        dflap_rad=floats(lift.dflap_rad, device),
        n_flap=ints(lift.n_flap, device),
        cl=floats(np.asarray(lift.cl, dtype=np.float64).reshape(-1), device),
        cd=floats(np.asarray(lift.cd, dtype=np.float64).reshape(-1), device),
        attached=floats(np.concatenate((lift.attached_rad, lift.zero_rad[..., None]),
                                       axis=-1).reshape(-1), device),
        separation=floats(lift.separation.reshape(-1), device),
        gain=floats(lift.gain.reshape(-1), device),
        chord_axis=vec3s(lift.axes[:, 0], device),
        normal_axis=vec3s(lift.axes[:, 1], device),
        panel=ints(lift.panel, device),
        panel_turn=floats(lift.panel_turn, device),
        res=int(res),
        flaps=int(flaps),
        alphas=int(alphas),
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
    gives the values of `-(onset . normals_kinematic + wake)`: in fp32 `1 * x` is `x`, and
    `x + 0 * 0` is the same value (the sign of a zero can differ: `-0.0 + 0.0` is `+0.0`). The
    strip arrays are 0; no launch writes them."""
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
                        lift_dev: LiftTables, out: RingLiftArrays, device: Any, *,
                        sea: SeaArrays | None = None) -> None:
    """Part A of one step or captive case (module docstring), from the inputs `inputs` and the
    geometry `geometry` of `geometry.launch_geometry`, with the tables `lift_dev`, into `out`;
    it writes `geometry.onset` again. Two launches. `ValueError` on a shape that does not fit.

    `sea` (a step with a sea, after `sea.launch_sea_step`): the kernels `strip_factors_sea` and
    `ring_lift_sea`, which add the sea velocity `sea.strip` to the onset of the strips and
    `sea.ring` to the onset of the rings that is written again."""
    site = "launch_lift_factors"
    if out.scale.shape[0] != dl.rings or out.strip_scale.shape[0] != dl.strips:
        raise ValueError(f"{site}: out is not made for this layout (ring_lift_arrays)")
    if lift_dev.strip_mix.shape[0] != dl.strips:
        raise ValueError(f"{site}: the tables are not made for this layout (lift_tables)")
    # `strip_factors` and `ring_lift` do not read their sea array
    # (`_lift_kernels._make_strip_factors`): each gets an array of the right type.
    strips, sea_strip = strip_factors, dl.strip_point
    rings, sea_ring = ring_lift, geometry.collocation
    if sea is not None:
        strips, sea_strip = strip_factors_sea, sea.strip
        rings, sea_ring = ring_lift_sea, sea.ring
    wp.launch(
        strips, dim=dl.strips, device=device,
        inputs=[dl.strip_point, sea_strip, dl.te_ring, dl.ring_group, dl.strip_chord_m,
                inputs.rotation, inputs.position, inputs.rotation_rate, inputs.position_rate,
                inputs.nu, inputs.gust, lift_dev.strip_table, lift_dev.strip_mix, lift_dev.log_re0,
                lift_dev.dlog_re, lift_dev.n_re, lift_dev.a_v, lift_dev.alpha_0v, lift_dev.tau_v,
                lift_dev.table_flap, lift_dev.alpha_0p, lift_dev.tau_p, lift_dev.strip_flapped,
                lift_dev.res, lift_dev.viscosity_m2s],
        outputs=[out.strip_scale, out.strip_flap_factor, out.strip_incidence_rad,
                 out.strip_speed_ms, out.clamped],
    )
    wp.launch(
        rings, dim=dl.rings, device=device,
        inputs=[sea_ring, dl.ring_strip, dl.ring_group, dl.ring_flap, dl.hinge_axis,
                inputs.rotation, inputs.flap, inputs.flap_rate, inputs.nu, inputs.gust,
                geometry.collocation, geometry.normals, geometry.normals_kinematic,
                geometry.flap_arm_m, geometry.point_velocity, out.strip_scale,
                out.strip_flap_factor, out.strip_incidence_rad, out.strip_speed_ms],
        outputs=[out.normals_kinematic, out.scale, out.incidence_rad, out.speed_ms,
                 geometry.onset],
    )


@dataclass(frozen=True, eq=False)
class CouplingArrays:
    """The work arrays of part B (module docstring), fp32. S strips.

    - `incidence` (S,): the summed corrections `D` of the step (rad); `zeros` (S,): zeros, the
      start of a captive case.
    - `d_alpha`, `difference` (S,): the correction and `cl_t - cl_l` of the last pass;
      `effective` (S,): `alpha_e` of the last pass. `cd` (S,): the section drag coefficient at
      `alpha_e` after the last solve (the pass with `apply` False).
    - `low`, `high`, `past` (S,): the stall test of `coupling_stall` (`past` 1.0 or 0.0).
    - `residual` (1,): the largest `|cl_t - cl_l|` after the last solve.
    - `wet` (S,): the wet fraction of each strip (`surface.CutArrays.strip_wet` with the cut at
      the calm-water plane, else ones): a dry strip gets no correction (`coupling_pass`).
    - `delay` (S, 6): the state of the stall delay of this step (`launch_delay`).
    - `passes`: the count of passes of a march step (`StripLift.passes`).
    """

    incidence: wp.array
    zeros: wp.array
    d_alpha: wp.array
    difference: wp.array
    effective: wp.array
    cd: wp.array
    low: wp.array
    high: wp.array
    past: wp.array
    residual: wp.array
    wet: wp.array
    delay: wp.array
    passes: int


def coupling_values(dl: DeviceLayout) -> int:
    """The count of values of part B in a packed output: `D`, `alpha_e`, `low`, `high`, `past`
    (S, each) and the residual."""
    return 5 * dl.strips + 1


def coupling_arrays(dl: DeviceLayout, lift: StripLift, device: Any,
                    wet: wp.array | None = None) -> CouplingArrays:
    """New work arrays of part B for `dl`, all 0, with the passes of `lift`. `wet`: the wet
    fraction of the strips of the cut at the calm-water plane (`CouplingArrays.wet`), or None
    (ones: no cut)."""

    def values(count: int) -> wp.array:
        return wp.zeros(count, dtype=wp.float32, device=device)

    return CouplingArrays(
        incidence=values(dl.strips), zeros=values(dl.strips), d_alpha=values(dl.strips),
        difference=values(dl.strips), effective=values(dl.strips),
        cd=values(dl.strips), low=values(dl.strips),
        high=values(dl.strips), past=values(dl.strips), residual=values(1),
        wet=floats(np.ones(dl.strips), device) if wet is None else wet,
        delay=wp.zeros((dl.strips, 6), dtype=wp.float32, device=device),
        passes=int(lift.passes),
    )


def launch_coupling_start(dl: DeviceLayout, state_incidence: wp.array, lift: RingLiftArrays,
                          coupling: CouplingArrays, right: wp.array, device: Any) -> None:
    """Step 1 of part B in a march step (module docstring), after the right side of part A:
    `D` of the state into `coupling.incidence`, and `right - scale * speed * D` (the right side
    of `reference.step.step` with the incidence `incidence of part A + D`)."""
    wp.copy(coupling.incidence, state_incidence)
    wp.launch(coupling_right, dim=dl.rings, device=device,
              inputs=[dl.ring_strip, lift.scale, lift.speed_ms, coupling.incidence],
              outputs=[right])


def launch_delay(dl: DeviceLayout, inputs: StepInputs, lift_dev: LiftTables, gamma: wp.array,
                 lift: RingLiftArrays, coupling: CouplingArrays, state_delay: wp.array,
                 device: Any) -> None:
    """The state of the stall delay of a march step into `coupling.delay`, from that of the last
    valid step `state_delay` (S, 6) and the circulation `gamma` (R,) of the first solve of the step
    (`lift_tables.advance_delay`). The passes of the step hold it."""
    wp.launch(
        advance_delay, dim=dl.strips, device=device,
        inputs=[dl.te_ring, dl.ring_group, dl.strip_flap, dl.strip_chord_m, inputs.nu,
                inputs.rotation, inputs.rotation_rate, inputs.flap, inputs.flap_rate,
                inputs.scalars, gamma, lift.strip_scale, lift.strip_flap_factor,
                lift.strip_incidence_rad, lift.strip_speed_ms, lift_dev.strip_table,
                lift_dev.strip_mix, lift_dev.alpha_0p, lift_dev.tau_p, lift_dev.strip_flapped,
                lift_dev.alpha0_rad, lift_dev.dalpha_rad, lift_dev.n_alpha, lift_dev.log_re0,
                lift_dev.dlog_re, lift_dev.n_re, lift_dev.flap0_rad, lift_dev.dflap_rad,
                lift_dev.n_flap, lift_dev.attached, lift_dev.separation, lift_dev.chord_axis,
                lift_dev.normal_axis, lift_dev.panel, lift_dev.panel_turn, lift_dev.flaps,
                lift_dev.res, lift_dev.alphas, lift_dev.viscosity_m2s, coupling.wet,
                coupling.incidence, state_delay],
        outputs=[coupling.delay],
    )


def launch_coupling_pass(dl: DeviceLayout, inputs: StepInputs, lift_dev: LiftTables,
                         gamma: wp.array, lift: RingLiftArrays, coupling: CouplingArrays,
                         right: wp.array, device: Any, *, apply: bool,
                         delayed: bool) -> None:
    """One pass of part B (module docstring) on the circulation `gamma` (R,) of the last solve,
    with the factors of `lift` (of `launch_lift_factors` of the same step) and the flap angles
    of `inputs`. `apply` True: `D` gets `d_alpha` and `right` gets `- scale * speed * d_alpha`
    (then solve again). False: the difference, the residual and the stall test only
    (`right` does not change). `delayed` True (a march step): with the stall delay of
    `coupling.delay` (`launch_delay`)."""
    wp.launch(
        coupling_pass, dim=dl.strips, device=device,
        inputs=[dl.te_ring, dl.strip_flap, dl.strip_chord_m, inputs.flap, gamma,
                lift.strip_scale, lift.strip_flap_factor, lift.strip_incidence_rad,
                lift.strip_speed_ms, lift_dev.strip_table, lift_dev.strip_mix,
                lift_dev.alpha_0p, lift_dev.tau_p, lift_dev.strip_flapped, lift_dev.alpha0_rad,
                lift_dev.dalpha_rad, lift_dev.n_alpha, lift_dev.log_re0, lift_dev.dlog_re,
                lift_dev.n_re, lift_dev.flap0_rad, lift_dev.dflap_rad, lift_dev.n_flap,
                lift_dev.cl, lift_dev.cd, lift_dev.flaps, lift_dev.res, lift_dev.alphas,
                lift_dev.viscosity_m2s, COUPLING_RELAXATION, int(apply), coupling.wet,
                lift_dev.attached, lift_dev.separation, lift_dev.gain, coupling.delay,
                int(delayed), coupling.incidence],
        outputs=[coupling.d_alpha, coupling.difference, coupling.effective, coupling.cd],
    )
    if apply:
        wp.launch(coupling_right, dim=dl.rings, device=device,
                  inputs=[dl.ring_strip, lift.scale, lift.speed_ms, coupling.d_alpha],
                  outputs=[right])
    else:
        wp.launch(coupling_residual, dim=1, device=device, inputs=[coupling.difference],
                  outputs=[coupling.residual])
        wp.launch(
            coupling_stall, dim=dl.strips, device=device,
            inputs=[dl.strip_flap, dl.strip_chord_m, inputs.flap, lift.strip_speed_ms,
                    lift_dev.strip_table, lift_dev.strip_mix, lift_dev.log_re0, lift_dev.dlog_re,
                    lift_dev.n_re, lift_dev.flap0_rad, lift_dev.dflap_rad, lift_dev.n_flap,
                    lift_dev.attached, lift_dev.flaps, lift_dev.res, lift_dev.viscosity_m2s,
                    coupling.effective],
            outputs=[coupling.low, coupling.high, coupling.past],
        )


def launch_coupling_out(dl: DeviceLayout, coupling: CouplingArrays, out: wp.array, offset: int,
                        device: Any) -> None:
    """Step 4 of part B (module docstring): `D`, the stall test (S, each) and the residual into
    `out` from `out[offset]` (`coupling_values`)."""
    wp.launch(coupling_out, dim=coupling_values(dl), device=device,
              inputs=[coupling.incidence, coupling.effective, coupling.low, coupling.high,
                      coupling.past, coupling.residual, offset],
              outputs=[out])
