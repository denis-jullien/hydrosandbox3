"""The section drag of the strips on the device (design 19.36, "The section drag of a strip"):
the twin of `reference.drag.section_drag` with the strip onset of `step.step` (march) and of
`captive_solve` (captive). The kernels are in `_drag_kernels`.

`DeviceEngine` makes the arrays of `StepDrag` at build only when its settings have section
tables (`FlowSettings.tables`). With None it makes no array of this module, and the step graph
and the packed outputs are those with no section drag.

`launch_drag` makes two launches:

1. `strip_drag`, one thread for each strip: the strip point moved by its group, its onset
   (`body_onset + gust - velocity` of the point from the joints; in a captive case the inputs
   have no gust and no rate, so the onset is that of the body), the speed, `c_l = 2 Gamma /
   (|V| c)`, `c_d` of the tables (the rule of `drag_tables.read_strip_drag`), the force `dF =
   (1/2 rho |V| c w c_d) V` and its moment `p x dF`;
2. `drag_out`, one thread for each value of `DRAG_LAYOUT`: the strip values and the sums of
   the parts into the packed output of the step or of the captive case, at `offset`. A part
   wrench that is not finite sets the fault flag of the loads (2) when the flag is 0. The
   moments of the strips come last (stage 3, Task 5: the loads of an element read them).

In a step with a sea (`launch_drag` with `sea`) launch 1 is the kernel `strip_drag_sea` of the
same source: the onset of the strips has the water velocity of the sea (`sea` module).

The fault rule needs the flag of `_step_kernels.find_fault` first: in the step graph
`launch_drag` comes after `find_fault` (which is after `loads.launch_loads`) and before the
free wake. In a captive case the flag is the work array of the march step, which a march step
writes before it reads it.

Each launch size is a count of the build (a Python int); `launch_drag` reads no device value
and makes no array, so it can be in a captured graph. The tables are device arrays made at
build (fp32).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import numpy as np
import warp as wp
from numpy.typing import NDArray

from hydrosandbox.solver.device._drag_kernels import (
    drag_out,
    strip_drag,
    strip_drag_given,
    strip_drag_given_sea,
    strip_drag_sea,
)
from hydrosandbox.solver.device.arrays import DeviceLayout, floats, ints
from hydrosandbox.solver.device.geometry import StepInputs
from hydrosandbox.solver.device.loads import LoadTables
from hydrosandbox.solver.device.sea import SeaArrays
from hydrosandbox.solver.drag_tables import StripDrag, StripTables
from hydrosandbox.solver.layout import read_only

DRAG_LAYOUT = ("strip_drag_n (S, 3)", "part_wrench (parts, 6)", "strip_cl (S,)",
               "strip_speed_ms (S,)", "strip_moment_nm (S, 3)")
"""The values of the drag in the packed output, in this order, each by row (`drag_out`). In
the packed output of a step and of a captive case they come after the strip forces and before
the flags."""


def drag_values(dl: DeviceLayout) -> int:
    """The count of values of `DRAG_LAYOUT`: `S * 3 + parts * 6 + 2 S + S * 3`."""
    return dl.strips * 3 + dl.parts * 6 + 2 * dl.strips + dl.strips * 3


@dataclass(frozen=True, eq=False)
class DragTables:
    """The arrays of `StripTables` on the device, fp32 (int32 for the counts and the indices).
    T tables, S strips, `flaps` and `res` the largest flap and Reynolds counts.

    - `log_re0`, `dlog_re`, `flap0`, `dflap` (T,); `n_re`, `n_flap` (T,).
    - `cl_low`, `cl_high` (T * flaps * res,): flat, cell `(t, f, r)` at `(t * flaps + f) * res
      + r`. `cd` (T * flaps * res * CL_NODES,): the drag values of that cell from `CL_NODES`
      times its index.
    - `strip_table` (S, 2), `strip_mix` (S,).
    - `flaps`, `res`, `viscosity_m2s`: Python values of the build.
    """

    log_re0: wp.array
    dlog_re: wp.array
    flap0: wp.array
    dflap: wp.array
    n_re: wp.array
    n_flap: wp.array
    cl_low: wp.array
    cl_high: wp.array
    cd: wp.array
    strip_table: wp.array
    strip_mix: wp.array
    flaps: int
    res: int
    viscosity_m2s: float


@dataclass(frozen=True, eq=False)
class StepDrag:
    """The section drag of one step or captive case on the device (`step_drag`). S strips.

    - `tables`: the tables (`DragTables`).
    - `drag` (S,) vec3: the force of each strip, N; `moment` (S,) vec3: `p x dF` about the body
      origin, N m; `strip_cl` (S,) fp32; `strip_speed` (S,) fp32, m/s.
    """

    tables: DragTables
    drag: wp.array
    moment: wp.array
    strip_cl: wp.array
    strip_speed: wp.array


def step_drag(dl: DeviceLayout, tables: StripTables, device: Any) -> StepDrag:
    """The device arrays of the section drag of `dl` with `tables` (the work arrays are 0).
    `ValueError` when `tables` is not made for the S strips of `dl`."""
    if tables.strip_table.shape != (dl.strips, 2):
        raise ValueError(f"step_drag: the tables have {tables.strip_table.shape[0]} strips, not "
                         f"{dl.strips}")
    count, flaps, res = tables.cl_low.shape
    return StepDrag(
        tables=DragTables(
            log_re0=floats(tables.log_re0, device),
            dlog_re=floats(tables.dlog_re, device),
            flap0=floats(tables.flap0, device),
            dflap=floats(tables.dflap, device),
            n_re=ints(tables.n_re, device),
            n_flap=ints(tables.n_flap, device),
            cl_low=floats(tables.cl_low.reshape(count * flaps * res), device),
            cl_high=floats(tables.cl_high.reshape(count * flaps * res), device),
            cd=floats(tables.cd.reshape(-1), device),
            strip_table=ints(tables.strip_table, device),
            strip_mix=floats(tables.strip_mix, device),
            flaps=int(flaps),
            res=int(res),
            viscosity_m2s=float(tables.viscosity_m2s),
        ),
        drag=wp.zeros(dl.strips, dtype=wp.vec3, device=device),
        moment=wp.zeros(dl.strips, dtype=wp.vec3, device=device),
        strip_cl=wp.zeros(dl.strips, dtype=wp.float32, device=device),
        strip_speed=wp.zeros(dl.strips, dtype=wp.float32, device=device),
    )


def launch_drag(dl: DeviceLayout, inputs: StepInputs, gamma: wp.array, density_kgm3: float,
                lists: LoadTables, drag: StepDrag, fault: wp.array, out: wp.array, offset: int,
                device: Any, *, sea: SeaArrays | None = None, given: wp.array | None = None
                ) -> None:
    """The section drag (module docstring) from the inputs of the step `inputs` and the
    circulation `gamma` (R,), with the density `density_kgm3`, into `drag` and into
    `out[offset: offset + drag_values(dl)]`; the part sums in the order of
    `lists.part_strip`. `fault` (1,): the fault flag (module docstring). Two launches.
    `ValueError` on a shape that does not fit.

    `sea` (a step with a sea, after `sea.launch_sea_step`): the kernel `strip_drag_sea`, which
    adds the sea velocity `sea.strip` to the onset of the strips.

    `given` (S,): the section drag coefficients that part B read at the incidence of each strip
    (`lift.CouplingArrays.cd`); None: the tables are read at the lift coefficient."""
    site = "launch_drag"
    if gamma.shape != (dl.rings,):
        raise ValueError(f"{site}: gamma has the shape {gamma.shape}, not {(dl.rings,)}")
    if drag.drag.shape[0] != dl.strips:
        raise ValueError(f"{site}: drag is not made for this layout (step_drag)")
    if offset < 0 or offset + drag_values(dl) > out.shape[0]:
        raise ValueError(f"{site}: out has {out.shape[0]} values, the drag needs "
                         f"{drag_values(dl)} from {offset}")
    tables = drag.tables
    # `strip_drag` does not read its sea array (`_drag_kernels._make_strip_drag`): it gets an
    # array of the right type.
    strips, sea_strip = strip_drag if given is None else strip_drag_given, dl.strip_point
    if sea is not None:
        strips = strip_drag_sea if given is None else strip_drag_given_sea
        sea_strip = sea.strip
    wp.launch(
        strips, dim=dl.strips, device=device,
        inputs=[dl.strip_point, sea_strip, dl.te_ring, dl.ring_group, dl.strip_flap,
                dl.strip_chord_m, dl.strip_width_m, inputs.rotation, inputs.position,
                inputs.rotation_rate, inputs.position_rate, inputs.nu, inputs.gust, inputs.flap,
                gamma, drag.strip_cl if given is None else given,
                tables.strip_table, tables.strip_mix, tables.log_re0, tables.dlog_re,
                tables.flap0, tables.dflap, tables.n_re, tables.n_flap, tables.cl_low,
                tables.cl_high, tables.cd, tables.flaps, tables.res, tables.viscosity_m2s,
                float(density_kgm3)],
        outputs=[drag.drag, drag.moment, drag.strip_cl, drag.strip_speed],
    )
    wp.launch(
        drag_out, dim=drag_values(dl), device=device,
        inputs=[drag.drag, drag.moment, drag.strip_cl, drag.strip_speed, lists.part_strip_start,
                lists.part_strip, int(offset)],
        outputs=[fault, out],
    )


def unpack_drag(values: NDArray[np.float64], strips: int, parts: int
                ) -> tuple[StripDrag, NDArray[np.float64]]:
    """`StripDrag` and the moments of the strips (S, 3) (host fp64, read-only) from the
    `drag_values` values of `DRAG_LAYOUT`."""
    flat = np.asarray(values, dtype=np.float64)
    if flat.shape != (strips * 8 + parts * 6,):
        raise ValueError(f"unpack_drag: {flat.shape[0]} values, not {strips * 8 + parts * 6}")
    forces, wrench = strips * 3, strips * 3 + parts * 6
    moments = wrench + 2 * strips
    return StripDrag(
        strip_drag_n=read_only(flat[:forces].reshape(strips, 3), np.float64),
        part_wrench=read_only(flat[forces:wrench].reshape(parts, 6), np.float64),
        strip_cl=read_only(flat[wrench: wrench + strips], np.float64),
        strip_speed_ms=read_only(flat[wrench + strips: moments], np.float64),
    ), read_only(flat[moments:].reshape(strips, 3), np.float64)


def stacked_drag(drags: list[StripDrag], strips: int, parts: int) -> StripDrag:
    """The `StripDrag` of K steps (each array with the axis of the steps first), as
    `reference.march.march` makes it; K may be 0."""
    done = len(drags)
    return StripDrag(
        strip_drag_n=read_only(np.reshape([d.strip_drag_n for d in drags], (done, strips, 3)),
                               np.float64),
        part_wrench=read_only(np.reshape([d.part_wrench for d in drags], (done, parts, 6)),
                              np.float64),
        strip_cl=read_only(np.reshape([d.strip_cl for d in drags], (done, strips)), np.float64),
        strip_speed_ms=read_only(np.reshape([d.strip_speed_ms for d in drags], (done, strips)),
                                 np.float64),
    )
