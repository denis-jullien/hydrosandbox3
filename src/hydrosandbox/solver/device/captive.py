"""A captive case on the device (design 19.27, decision 11): the twin of
`sim.simulator.captive_solve`, one steady solve with a straight wake. `DeviceEngine.captive`
(`step`) writes the inputs, runs `launch_captive` (in a second captured graph) and reads the
output.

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
5. `launch_steady_right`: `-onset . normals_kinematic`;
6. `solve.launch_solve` with the solver of the steady inverse (`solve.steady_inverse`), from
   zero;
7. the circulation of the straight wake rings, `gamma[te_ring]`;
8. `loads.launch_loads` with `gamma_rate` 0, the straight wake, the patch and the junction core
   `wake_core` (`captive_solve`: no velocity of the segment middles from a motion);
9. the packed output: the part wrenches, the strip forces and the residual.

The phases write the work arrays of the march step of the engine (`StepInputs`, `StepGeometry`,
`StepPatch`, the matrix, the right side, `StepLoads`; a march step writes each of them before it
reads it) and the arrays of `CaptiveArrays`; no array of a march state. The kernels are in
`_captive_kernels`.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any

import numpy as np
import warp as wp
from numpy.typing import ArrayLike

from hydrosandbox.errors import InvalidGeometry
from hydrosandbox.solver.device._captive_kernels import (
    captive_pack,
    steady_right,
    wake_circulation,
    wake_columns,
)
from hydrosandbox.solver.device.arrays import DeviceLayout
from hydrosandbox.solver.device.geometry import StepGeometry, StepInputs, launch_geometry
from hydrosandbox.solver.device.junction import (
    PatchForm,
    StepPatch,
    launch_patch,
    launch_patch_columns,
)
from hydrosandbox.solver.device.loads import StepLoads, launch_loads
from hydrosandbox.solver.device.solve import Solver, launch_solve, make_solver, steady_inverse
from hydrosandbox.solver.device.velocity import launch_matrix
from hydrosandbox.solver.device.wake import WakeBuffer, launch_straight_wake, wake_buffer
from hydrosandbox.solver.layout import Layout
from hydrosandbox.solver.reference.step import FlowSettings


@dataclass(frozen=True, eq=False)
class CaptiveArrays:
    """The arrays of a captive case that a march step does not have (`captive_arrays`). R
    rings, S strips.

    - `solver`: the solver of task 5 with the steady inverse as the preconditioner.
    - `wake`: a wake buffer of one row (S rings): the straight wake.
    - `zeros` (R,) fp32: zeros, the start of the solve and the rate of the circulation.
    - `out` (parts * 6 + S * 3 + 1,) fp32: the packed output.
    - `length_m`: the length of the straight wake.
    """

    solver: Solver
    wake: WakeBuffer
    zeros: wp.array
    out: wp.array
    length_m: float


def captive_arrays(layout: Layout, settings: FlowSettings, length_m: float, dl: DeviceLayout,
                   device: Any) -> CaptiveArrays:
    """The arrays of a captive case of `layout` (`dl` on `device`) with `settings` and a straight
    wake of `length_m` (the steady inverse is made here, on the host in fp64). `ValueError` when
    `length_m` is not a finite number above 0."""
    length = float(length_m)
    if not (math.isfinite(length) and length > 0.0):
        raise ValueError(f"captive_arrays: length_m={length:g} is not a finite number above 0")
    return CaptiveArrays(
        solver=make_solver(steady_inverse(layout, settings, length), device),
        wake=wake_buffer(dl, 1, device),
        zeros=wp.zeros(dl.rings, dtype=wp.float32, device=device),
        out=wp.zeros(dl.parts * 6 + dl.strips * 3 + 1, dtype=wp.float32, device=device),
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


def launch_steady_right(dl: DeviceLayout, geometry: StepGeometry, out: wp.array,
                        device: Any) -> None:
    """The right side of `kernels.solve_steady` into `out` (R,) fp32: `-onset .
    normals_kinematic` at each collocation point (`geometry.onset`; no wake term)."""
    if out.shape[0] != dl.rings:
        raise ValueError(f"launch_steady_right: out has {out.shape[0]} values, not {dl.rings}")
    wp.launch(steady_right, dim=dl.rings, device=device,
              inputs=[geometry.onset, geometry.normals_kinematic], outputs=[out])


def launch_captive(dl: DeviceLayout, form: PatchForm, settings: FlowSettings, inputs: StepInputs,
                   geometry: StepGeometry, patch: StepPatch, matrix: wp.array, right: wp.array,
                   loads: StepLoads, arrays: CaptiveArrays, device: Any) -> None:
    """The launches of one captive case (module docstring), from the inputs `inputs` (written
    with `layout_aft`), into the work arrays `geometry`, `patch`, `matrix`, `right`, `loads` and
    the arrays of `arrays`. `settings`: the wake core and the density. No launch size or
    argument reads a device value: the launches can be in a captured graph."""
    solver, wake = arrays.solver, arrays.wake
    launch_geometry(dl, inputs, geometry, device)
    launch_patch(dl, form, geometry, settings.wake_core, patch, device)
    launch_straight_wake(dl, patch.lead, inputs.nu, arrays.length_m, settings.wake_core, wake,
                         device)
    launch_steady_matrix(dl, form, geometry, patch, wake, matrix, device)
    launch_steady_right(dl, geometry, right, device)
    launch_solve(solver, matrix, right, arrays.zeros, device)
    wp.launch(wake_circulation, dim=dl.strips, device=device, inputs=[solver.x, dl.te_ring],
              outputs=[wake.gamma])
    launch_loads(dl, form, geometry, wake, patch, solver.x, arrays.zeros, settings.density_kgm3,
                 settings.wake_core, loads, device)
    wp.launch(captive_pack, dim=arrays.out.shape[0], device=device,
              inputs=[loads.part_wrench, loads.strip_force, solver.residual],
              outputs=[arrays.out])
