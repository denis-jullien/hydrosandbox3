"""A captive case on the device (design 19.27, decision 11): the twin of
`sim.simulator.captive_solve`, one steady solve with a straight wake. `DeviceEngine.captive`
(`step`) writes the inputs and runs `run_captive` with the launches of this module (each in a
captured graph of the engine).

`launch_captive` makes, in this order:

1. `geometry.launch_geometry` with the aft corners of the layout (`write_inputs` with
   `layout_aft`): the geometry of `Layout.geometry` at the angles, the onset of the body at the
   points (a captive case is a first step: the points have no velocity; no gust);
2. `junction.launch_patch`: the patch of that geometry and the start corners of the wakes. The
   form of the patch (task 4, aft corners on the trailing-edge nodes) holds the patch of the
   captive geometry: its aft corners are farther aft, so a path can only be shorter (a point
   that leaves the path goes to the aft corner). Measured in fp64 on the seven craft of the
   tests (`tests/solver/device/test_captive.py`);
3. `wake.launch_straight_wake`: one wake ring for each strip from the start corners along
   `-nu[:3]`, `length_m` long, with the radii of `kernels.straight_wake_core`;
4. `launch_steady_matrix`: the bound matrix, the straight wake columns added to the columns of
   the trailing-edge rings, then the patch columns (`kernels.solve_steady`);
5. only with section tables and a lift record in the settings (part A of the lift
   corrections, `lift`): `lift.launch_lift_factors`; then `launch_steady_right`: `-scale *
   (onset . normals_kinematic + speed * incidence)` with the arrays of part A (with no part A:
   `-onset . normals_kinematic`);
6. `solve.launch_solve` with the solver of the steady inverse (`solve.steady_inverse`), from
   zero;
7. the circulation of the straight wake rings, `gamma[te_ring]`;
8. `loads.launch_loads` with `gamma_rate` 0, the straight wake, the patch and the junction core
   `wake_core` (`captive_solve`: no velocity of the segment middles from a motion);
9. only with section tables: `drag.launch_drag` (design 19.36; the onset of the body at the
   strip points, as `captive_solve`: the inputs have no gust and no rate);
10. the packed output: the part wrenches, the strip forces, the strip moments, with tables the
    values of `drag.DRAG_LAYOUT`, then the residual and the sign flag of the patch
    (`CAPTIVE_VALUES`).

`run_captive` reads the packed output. When the residual is not in `RESIDUAL_BAND` (ruling P19 of
plan 2026-11-24-stage2b-warp-engine: the stored inverse of a straight run holds the band only
near a straight run), it runs the solve again from its last circulation (`launch_captive_again`,
5 more iterations) and reads the residual, up to `CAPTIVE_SOLVES` runs in all; then it makes
steps 7 to 10 again (`launch_captive_loads`). A case that is in the band after the first run has
one launch and one read.

The phases write the work arrays of the march step of the engine (`StepInputs`, `StepGeometry`,
`StepPatch`, the matrix, the right side, `StepLoads`, `StepDrag` and the fault flag; a march
step writes each of them before it reads it) and the arrays of `CaptiveArrays`; no array of a
march state. The kernels are in `_captive_kernels`.
"""

from __future__ import annotations

import math
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

import numpy as np
import warp as wp
from numpy.typing import ArrayLike, NDArray

from hydrosandbox.errors import InvalidGeometry
from hydrosandbox.solver.device._captive_kernels import (
    captive_pack,
    steady_right,
    wake_circulation,
    wake_columns,
)
from hydrosandbox.solver.device.arrays import DeviceLayout
from hydrosandbox.solver.device.compare import RESIDUAL_BAND
from hydrosandbox.solver.device.drag import StepDrag, drag_values, launch_drag
from hydrosandbox.solver.device.geometry import StepGeometry, StepInputs, launch_geometry
from hydrosandbox.solver.device.junction import (
    PatchForm,
    StepPatch,
    launch_patch,
    launch_patch_columns,
)
from hydrosandbox.solver.device.lift import LiftTables, RingLiftArrays, launch_lift_factors
from hydrosandbox.solver.device.loads import StepLoads, launch_loads
from hydrosandbox.solver.device.segments import WakeSegments, wake_segments
from hydrosandbox.solver.device.solve import Solver, launch_solve, make_solver, steady_inverse
from hydrosandbox.solver.device.velocity import launch_matrix
from hydrosandbox.solver.device.wake import WakeBuffer, launch_straight_wake, wake_buffer
from hydrosandbox.solver.layout import Layout
from hydrosandbox.solver.reference.step import FlowSettings

CAPTIVE_SOLVES = 4
"""The largest count of runs of the solve (`solve.ITERATIONS` iterations each) in a captive case
(ruling P19). A numerical choice with no source: two times the measured need. When the flow is
less than about 90 degrees from the straight run of each part (the joint angle of the part
counted with its sign), 2 runs are enough on the boat and the MiniPOC up to a beam flow of the
craft with no joint angle and for a pure heave (on the host in fp32:
`controller/captive_restart.log` of the run records of plan 2026-11-24-stage2b-warp-engine; on
the device: `test_captive.py`, `FAR`). The boat at 6 m/s with the aft yaw joint (ruling P25,
`controller/limit_probe.log`; record item 14 gives the count of runs of each case): with +0.35
rad it is in band up to a signed angle of 91.1 degrees and not at 95.1; with +0.2 rad in band at
91.5 and not at 96.5; with -0.35 rad each leeway up to 89 degrees is in band. Past the limit the
4 runs do not bring the residual into the band and the case gets the residual line; the
reference gives the same wrong loads there (at 95.1 degrees the largest part force of the two
engines is the same to 4 digits, 5.865e4 N). The simulator gives its own health line for a flow
more than 90 degrees from the chord of a part, on the two engines (`sim.validity`, design
19.29). At the level of this engine a reverse
surge (120 and 180 degrees) does not converge (`captive_restart.log`); `hs.Captive` refuses a
surge of 0 or less."""

CAPTIVE_VALUES = 2
"""The last values of the packed output of a captive case: the residual of the solve and the
sign flag of the patch (`captive_pack`)."""


@dataclass(frozen=True, eq=False)
class CaptiveArrays:
    """The arrays of a captive case that a march step does not have (`captive_arrays`). R
    rings, S strips.

    - `solver`: the solver of task 5 with the steady inverse as the preconditioner.
    - `wake`: a wake buffer of one row (S rings): the straight wake; `segments`: its segment
      table (`segments.wake_segments`).
    - `zeros` (R,) fp32: zeros, the start of the solve and the rate of the circulation.
    - `out` (`flags + CAPTIVE_VALUES`,) fp32: the packed output.
    - `flags`: the index of the residual in `out`: `parts * 6 + S * 6`, plus
      `drag.drag_values` with section tables.
    - `length_m`: the length of the straight wake.
    """

    solver: Solver
    wake: WakeBuffer
    segments: WakeSegments
    zeros: wp.array
    out: wp.array
    flags: int
    length_m: float


def captive_arrays(layout: Layout, settings: FlowSettings, length_m: float, dl: DeviceLayout,
                   device: Any) -> CaptiveArrays:
    """The arrays of a captive case of `layout` (`dl` on `device`) with `settings` and a straight
    wake of `length_m` (the steady inverse is made here, on the host in fp64). The packed output
    has the values of the section drag when `settings.tables` is not None. `ValueError` when
    `length_m` is not a finite number above 0."""
    length = float(length_m)
    if not (math.isfinite(length) and length > 0.0):
        raise ValueError(f"captive_arrays: length_m={length:g} is not a finite number above 0")
    flags = dl.parts * 6 + dl.strips * 6
    if settings.tables is not None:
        flags += drag_values(dl)
    return CaptiveArrays(
        solver=make_solver(steady_inverse(layout, settings, length), device),
        wake=wake_buffer(dl, 1, device),
        segments=wake_segments(layout.strip_line, layout.strip_part, 1, device),
        zeros=wp.zeros(dl.rings, dtype=wp.float32, device=device),
        out=wp.zeros(flags + CAPTIVE_VALUES, dtype=wp.float32, device=device),
        flags=flags,
        length_m=length,
    )


def check_wake_direction(nu: ArrayLike) -> None:
    """Refuse a body velocity `nu` (6,) whose straight wake has no direction, with the error and
    the text of `kernels.straight_wake` (`InvalidGeometry`): `-nu[:3]` is not finite, or it is
    zero."""
    unit = -np.asarray(nu, dtype=np.float64).reshape(6)[:3]
    size = float(np.linalg.norm(unit))
    if not (np.isfinite(size) and size > 0.0):
        raise InvalidGeometry(
            f"straight wake: direction={unit.tolist()} is not a finite nonzero vector of "
            "shape (3,)",
            data={"field": "direction", "value": unit.tolist()},
        )


def launch_steady_matrix(dl: DeviceLayout, form: PatchForm, geometry: StepGeometry,
                         patch: StepPatch, wake: WakeBuffer, matrix: wp.array,
                         device: Any) -> None:
    """The matrix of `kernels.solve_steady` into `matrix` (R, R) fp32: the bound rings
    (`velocity.launch_matrix`), plus the velocity of the straight wake ring of each strip (row 0
    of `wake`, unit circulation, its core at the points of another part) along the normals,
    added to the column of its trailing-edge ring, plus the patch (`launch_patch_columns`)."""
    if wake.capacity != 1:
        raise ValueError(f"launch_steady_matrix: the straight wake has {wake.capacity} rows, "
                         "not 1")
    launch_matrix(dl, geometry, matrix, device)
    wp.launch(wake_columns, dim=(dl.rings, dl.strips), device=device,
              inputs=[geometry.collocation, geometry.normals, dl.ring_part, dl.te_ring,
                      wake.corners, wake.core, wake.part],
              outputs=[matrix])
    launch_patch_columns(dl, form, geometry, patch, matrix, device)


def launch_steady_right(dl: DeviceLayout, geometry: StepGeometry, lift: RingLiftArrays,
                        out: wp.array, device: Any) -> None:
    """The right side of `kernels.solve_steady` into `out` (R,) fp32: `-scale * (onset .
    normals_kinematic + speed * incidence)` at each collocation point (`geometry.onset` and the
    arrays of `lift`: part A, or `lift.no_lift`, which gives `-onset . normals_kinematic`; no
    wake term)."""
    if out.shape[0] != dl.rings:
        raise ValueError(f"launch_steady_right: out has {out.shape[0]} values, not {dl.rings}")
    wp.launch(steady_right, dim=dl.rings, device=device,
              inputs=[geometry.onset, lift.normals_kinematic, lift.scale, lift.incidence_rad,
                      lift.speed_ms], outputs=[out])


def launch_captive(dl: DeviceLayout, form: PatchForm, settings: FlowSettings, inputs: StepInputs,
                   geometry: StepGeometry, patch: StepPatch, matrix: wp.array, right: wp.array,
                   loads: StepLoads, arrays: CaptiveArrays, drag: StepDrag | None,
                   lift_dev: LiftTables | None, lift: RingLiftArrays, fault: wp.array,
                   device: Any) -> None:
    """The launches of one captive case (module docstring, steps 1 to 10, one run of the
    solve), from the inputs `inputs` (written with `layout_aft`), into the work arrays
    `geometry`, `patch`, `matrix`, `right`, `loads`, `drag` (None: no section drag), `lift` and
    `fault`, and the arrays of `arrays`. `lift_dev`: the lift tables of part A (None: no part
    A; `lift` is then `lift.no_lift`). `settings`: the wake core and the density. No launch
    size or argument reads a device value: the launches can be in a captured graph."""
    wake = arrays.wake
    launch_geometry(dl, inputs, geometry, device)
    launch_patch(dl, form, geometry, settings.wake_core, patch, device)
    launch_straight_wake(dl, patch.lead, inputs.nu, arrays.length_m, settings.wake_core, wake,
                         device)
    launch_steady_matrix(dl, form, geometry, patch, wake, matrix, device)
    if lift_dev is not None:
        launch_lift_factors(dl, inputs, geometry, lift_dev, lift, device)
    launch_steady_right(dl, geometry, lift, right, device)
    launch_solve(arrays.solver, matrix, right, arrays.zeros, device)
    launch_captive_loads(dl, form, settings, inputs, geometry, patch, loads, arrays, drag, fault,
                         device)


def launch_captive_again(matrix: wp.array, right: wp.array, arrays: CaptiveArrays,
                         device: Any) -> None:
    """One more run of the solve of a captive case (ruling P19): `solve.launch_solve` from the
    last circulation (`start` is `solver.x`) on the same matrix and right side."""
    solver = arrays.solver
    launch_solve(solver, matrix, right, solver.x, device)


def launch_captive_loads(dl: DeviceLayout, form: PatchForm, settings: FlowSettings,
                         inputs: StepInputs, geometry: StepGeometry, patch: StepPatch,
                         loads: StepLoads, arrays: CaptiveArrays, drag: StepDrag | None,
                         fault: wp.array, device: Any) -> None:
    """Steps 7 to 10 of a captive case (module docstring) from the circulation `solver.x`:
    the circulation of the straight wake, the loads, the section drag (only when `drag` is not
    None; `fault` is the flag of `drag.launch_drag`) and the packed output."""
    solver, wake = arrays.solver, arrays.wake
    wp.launch(wake_circulation, dim=dl.strips, device=device, inputs=[solver.x, dl.te_ring],
              outputs=[wake.gamma])
    launch_loads(dl, form, geometry, wake, arrays.segments, patch, solver.x, arrays.zeros,
                 settings.density_kgm3, settings.wake_core, loads, device)
    if drag is not None:
        launch_drag(dl, inputs, solver.x, settings.density_kgm3, loads.tables, drag, fault,
                    arrays.out, dl.parts * 6 + dl.strips * 6, device)
    wp.launch(captive_pack, dim=arrays.out.shape[0], device=device,
              inputs=[loads.part_wrench, loads.strip_force, loads.strip_moment, solver.residual,
                      patch.sign_flag, arrays.flags],
              outputs=[arrays.out])


def run_captive(first: Callable[[], None], again: Callable[[], None],
                loads: Callable[[], None], arrays: CaptiveArrays
                ) -> tuple[NDArray[np.float64], int]:
    """Run a captive case (ruling P19) and give `(packed output (fp64), count of solve runs)`.
    `first`, `again` and `loads` run `launch_captive`, `launch_captive_again` and
    `launch_captive_loads` (in a graph or as plain launches).

    `first`; read the output. While the residual is not `<= RESIDUAL_BAND` (also NaN) and the
    count is below `CAPTIVE_SOLVES`: `again`, read the residual. After a second run: `loads`,
    read the output. The loop ends at the count: a circulation that is not finite does not make
    it run for ever."""
    first()
    out = arrays.out.numpy().astype(np.float64)
    residual, runs = float(out[-CAPTIVE_VALUES]), 1
    if residual <= RESIDUAL_BAND:
        return out, runs
    while runs < CAPTIVE_SOLVES and not residual <= RESIDUAL_BAND:
        again()
        runs += 1
        residual = float(arrays.solver.residual.numpy()[0])
    loads()
    return arrays.out.numpy().astype(np.float64), runs
