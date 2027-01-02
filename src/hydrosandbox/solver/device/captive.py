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
6. `solve.launch_solve` from zero, with the preconditioner of the captive solver: the steady
   inverse of unbounded water (`solve.steady_inverse`, made at build) with no image; with the
   image, the fp64 inverse of the matrix of step 4 of this case (module docstring);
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

With part B of the lift corrections (`StripLift.mode` `"coupled"`; ruling R4 of the
lift-corrections plan) the count is fixed, as in `captive_solve`: `CAPTIVE_SOLVES` runs with no
early stop and no read between them (`run_captive` with `fixed`); the engine puts a pass of part
B before each run after the first and the pass of the residual before the loads
(`DeviceEngine._captive_launches`). The packed output then also has the `5 S + 1` values of
part B (`D`, `alpha_e`, `low`, `high`, the flag `past` (S, each) and the residual;
`lift.coupling_values`) from `CaptiveArrays.coupling_offset`.

The phases write the work arrays of the march step of the engine (`StepInputs`, `StepGeometry`,
`StepPatch`, the matrix, the right side, `StepLoads`, `StepDrag` and the fault flag; a march
step writes each of them before it reads it) and the arrays of `CaptiveArrays`; no array of a
march state. The kernels are in `_captive_kernels`.

With the negative image of the calm-water plane (free-surface design 5.2, `surface`): step 1 is
followed by `surface.launch_mirror` (the mirror points and normals at the pose of the inputs);
the matrix of step 4 gets the image of the bound rings, of the straight wake columns and of the
patch columns (the same launches on the mirror points with the image normals), and the loads
of step 8 the image of each sum (`loads.launch_loads` with `image`). The right side of a captive
case has no wake term, so it has no image. With the image the preconditioner is that of the
case: `DeviceEngine.captive` runs `launch_captive_matrix` (steps 1 to 4), reads the matrix,
inverts it on the host in fp64 and puts it in `CaptiveArrays.solver`, then runs the rest
(controller ruling on task 5 of stage 5, I2). There is no cache, so the bits of a case do not
depend on the cases before it. With the inverse of unbounded water the captive solve did not
converge near the plane (residual 4e-4 with a dry foil, up to 2.5e-2 with a foil 0.4 mm under
the plane).

With the cut at the plane (free-surface design 5.3, `surface.launch_cut`; `cut` not None): the
cut runs before step 1 and writes its values into the packed output from
`CaptiveArrays.cut_offset`; the layout `dl` of the launches is then the view `surface.cut_layout`
(the laid-out rest arrays, the wet areas and the wet widths); the matrix of step 4 gets the dry
rows (`surface.launch_dry_matrix`) after its last add, the right side is 0 at each dry ring
before each solve and the circulation is 0 there after it (`surface.launch_dry`).

With the wave part (free-surface design 5.5, `surface.launch_wave_matrix`; `wave` not None, only
with the cut): the matrix of step 4 gets the wave columns before the dry rows (no lag in a steady
solve), so the preconditioner of the case holds them; the loads of step 8 get the wave velocity of
the circulation of the solve (`loads.launch_loads` with `wave`), and the counts of the wave part
go into the packed output from `CaptiveArrays.wave_offset` (`surface.WAVE_VALUES`). The engine
writes the frame and k0 of the case (`surface.write_wave_frame`) before the launches.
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
from hydrosandbox.solver.device.lift import (
    LiftTables,
    RingLiftArrays,
    coupling_values,
    launch_lift_factors,
)
from hydrosandbox.solver.device.loads import StepLoads, launch_loads
from hydrosandbox.solver.device.pods import (
    PodArrays,
    launch_pod_columns,
    launch_pod_right,
    launch_pod_straight,
)
from hydrosandbox.solver.device.segments import WakeSegments, wake_segments
from hydrosandbox.solver.device.solve import (
    CAPTIVE_ITERATIONS,
    Solver,
    launch_solve,
    make_solver,
    steady_inverse,
)
from hydrosandbox.solver.device.surface import (
    WAVE_VALUES,
    CutArrays,
    SurfaceArrays,
    WaveArrays,
    cut_values,
    launch_cut,
    launch_dry,
    launch_dry_matrix,
    launch_image_matrix,
    launch_mirror,
    launch_wave_counts,
    launch_wave_matrix,
)
from hydrosandbox.solver.device.velocity import launch_matrix
from hydrosandbox.solver.device.wake import WakeBuffer, launch_straight_wake, wake_buffer
from hydrosandbox.solver.layout import Layout
from hydrosandbox.solver.reference.step import CAPTIVE_SOLVES, FlowSettings

CAPTIVE_VALUES = 2
"""The last values of the packed output of a captive case: the residual of the solve and the
sign flag of the patch (`captive_pack`)."""


@dataclass(frozen=True, eq=False)
class CaptiveArrays:
    """The arrays of a captive case that a march step does not have (`captive_arrays`). R
    rings, S strips.

    - `solver`: the solver of task 5 with the steady inverse as the preconditioner (with `cut`:
      zeros; `DeviceEngine.captive` puts the preconditioner of each case in it).
    - `wake`: a wake buffer of one row (S rings): the straight wake; `segments`: its segment
      table (`segments.wake_segments`).
    - `zeros` (R,) fp32: zeros, the start of the solve and the rate of the circulation.
    - `out` (`flags + CAPTIVE_VALUES`,) fp32: the packed output.
    - `flags`: the index of the residual in `out`: `parts * 6 + S * 6`, plus
      `drag.drag_values` with section tables, plus `lift.coupling_values` with part B.
    - `coupling_offset`: the index of the values of part B in `out` (after those of the drag).
    - `cut_offset`: the index of the values of the cut at the plane in `out` (after those of
      part B; `surface.cut_values`), or -1 with no cut.
    - `wave_offset`: the index of the counts of the wave part in `out` (after those of the cut;
      `surface.WAVE_VALUES`), or -1 with no wave part.
    - `length_m`: the length of the straight wake.
    """

    solver: Solver
    wake: WakeBuffer
    segments: WakeSegments
    zeros: wp.array
    out: wp.array
    flags: int
    coupling_offset: int
    cut_offset: int
    length_m: float
    wave_offset: int = -1


def captive_arrays(layout: Layout, settings: FlowSettings, length_m: float, dl: DeviceLayout,
                   device: Any, *, cut: bool = False, wave: bool = False) -> CaptiveArrays:
    """The arrays of a captive case of `layout` (`dl` on `device`) with `settings` and a straight
    wake of `length_m` (the steady inverse is made here, on the host in fp64). The packed output
    has the values of the section drag when `settings.tables` is not None, and those of part B
    when `settings.lift` is a record with the mode `"coupled"` (and tables), and those of the cut
    at the plane with `cut`, and the counts of the wave part with `wave`. `ValueError` when
    `length_m` is not a finite number above 0."""
    length = float(length_m)
    if not (math.isfinite(length) and length > 0.0):
        raise ValueError(f"captive_arrays: length_m={length:g} is not a finite number above 0")
    flags = dl.parts * 6 + dl.strips * 6
    if settings.tables is not None:
        flags += drag_values(dl)
    coupling_offset = flags
    lift = settings.lift
    if settings.tables is not None and lift is not None and lift.mode == "coupled":
        flags += coupling_values(dl)
    cut_offset = -1
    if cut:
        cut_offset = flags
        flags += cut_values(dl)
    wave_offset = -1
    if wave:
        wave_offset = flags
        flags += WAVE_VALUES
    return CaptiveArrays(
        # With the cut (only with the image) each case gets its own preconditioner.
        solver=make_solver(np.zeros((dl.rings, dl.rings)) if cut
                           else steady_inverse(layout, settings, length), device),
        wake=wake_buffer(dl, 1, device),
        segments=wake_segments(layout.strip_line, layout.strip_part, 1, device),
        zeros=wp.zeros(dl.rings, dtype=wp.float32, device=device),
        out=wp.zeros(flags + CAPTIVE_VALUES, dtype=wp.float32, device=device),
        flags=flags,
        coupling_offset=coupling_offset,
        cut_offset=cut_offset,
        length_m=length,
        wave_offset=wave_offset,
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
                         device: Any, image: SurfaceArrays | None = None,
                         cut: CutArrays | None = None, wave: WaveArrays | None = None,
                         pods: tuple[PodArrays, StepInputs] | None = None) -> None:
    """The matrix of `kernels.solve_steady` into `matrix` (R, R) fp32: the bound rings
    (`velocity.launch_matrix`), plus the velocity of the straight wake ring of each strip (row 0
    of `wake`, unit circulation, its core at the points of another part) along the normals,
    added to the column of its trailing-edge ring, plus the patch (`launch_patch_columns`).
    With `image` (`surface.launch_mirror` done) each of the three also adds its image: the
    image of a matrix entry is `-(M n_i) . v_j(x~_i)` (`reference.kernels.steady_matrix` with a
    pose). With `wave` (and `image` and `cut`) the wave columns after the image
    (`surface.launch_wave_matrix`). With `pods` the flow of the pods
    (`pods.launch_pod_columns`). With `cut` the dry rows last (`surface.launch_dry_matrix`).
    """
    if wake.capacity != 1:
        raise ValueError(f"launch_steady_matrix: the straight wake has {wake.capacity} rows, "
                         "not 1")
    launch_matrix(dl, geometry, matrix, device)
    wp.launch(wake_columns, dim=(dl.rings, dl.strips), device=device,
              inputs=[geometry.collocation, geometry.normals, dl.ring_part, dl.te_ring,
                      wake.corners, wake.core, wake.part],
              outputs=[matrix])
    launch_patch_columns(dl, form, geometry, patch, matrix, device)
    if image is not None:
        launch_image_matrix(dl, geometry, image, matrix, device)
        wp.launch(wake_columns, dim=(dl.rings, dl.strips), device=device,
                  inputs=[image.collocation, image.normals, dl.ring_part, dl.te_ring,
                          wake.corners, wake.core, wake.part],
                  outputs=[matrix])
        launch_patch_columns(dl, form, geometry, patch, matrix, device, image=image)
        if wave is not None and cut is not None:
            launch_wave_matrix(wave, geometry, cut, image, matrix, device)
    if pods is not None:
        launch_pod_columns(pods[0], dl, pods[1], geometry, wake, matrix, device)
    if cut is not None:
        launch_dry_matrix(cut, matrix, device)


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
                   device: Any, image: SurfaceArrays | None = None,
                   cut: CutArrays | None = None, wave: WaveArrays | None = None,
                   pods: PodArrays | None = None) -> None:
    """The launches of one captive case (module docstring, steps 1 to 10, one run of the
    solve), from the inputs `inputs` (written with `layout_aft`), into the work arrays
    `geometry`, `patch`, `matrix`, `right`, `loads`, `drag` (None: no section drag), `lift` and
    `fault`, and the arrays of `arrays`. `lift_dev`: the lift tables of part A (None: no part
    A; `lift` is then `lift.no_lift`). `settings`: the wake core and the density. `image`: the
    arrays of the image (module docstring), or None. `cut`: the arrays of the cut at the plane
    (module docstring; `dl` is then `surface.cut_layout`), or None. `wave`: the arrays of the
    wave part (module docstring, with `cut`), or None. `pods`: the arrays of the pods, or None. No
    launch
    size or argument reads a device value: the launches can be in a captured graph. It is
    `launch_captive_matrix` then `launch_captive_solve`."""
    launch_captive_matrix(dl, form, settings, inputs, geometry, patch, matrix, arrays, device,
                          image=image, cut=cut, wave=wave, pods=pods)
    launch_captive_solve(dl, form, settings, inputs, geometry, patch, matrix, right, loads,
                         arrays, drag, lift_dev, lift, fault, device, image=image, cut=cut,
                         wave=wave, pods=pods)


def launch_captive_matrix(dl: DeviceLayout, form: PatchForm, settings: FlowSettings,
                          inputs: StepInputs, geometry: StepGeometry, patch: StepPatch,
                          matrix: wp.array, arrays: CaptiveArrays, device: Any,
                          image: SurfaceArrays | None = None,
                          cut: CutArrays | None = None, wave: WaveArrays | None = None,
                          pods: PodArrays | None = None) -> None:
    """Steps 1 to 4 of a captive case (`launch_captive`): the cut (with `cut`), the geometry,
    the mirror points (with `image`), the patch, the straight wake and the steady matrix (with
    the wave columns with `wave`), with the dry rows last. With the image the engine reads
    `matrix` after these launches and makes the preconditioner of the case from it (module
    docstring)."""
    wake = arrays.wake
    if cut is not None:
        launch_cut(cut, arrays.out, arrays.cut_offset, device)
    launch_geometry(dl, inputs, geometry, device)
    if image is not None:
        launch_mirror(dl, geometry, image, device)
    launch_patch(dl, form, geometry, settings.wake_core, patch, device)
    launch_straight_wake(dl, patch.lead, inputs.nu, arrays.length_m, settings.wake_core, wake,
                         device)
    launch_steady_matrix(dl, form, geometry, patch, wake, matrix, device, image=image, cut=cut,
                         wave=wave, pods=None if pods is None else (pods, inputs))


def launch_captive_solve(dl: DeviceLayout, form: PatchForm, settings: FlowSettings,
                         inputs: StepInputs, geometry: StepGeometry, patch: StepPatch,
                         matrix: wp.array, right: wp.array, loads: StepLoads,
                         arrays: CaptiveArrays, drag: StepDrag | None,
                         lift_dev: LiftTables | None, lift: RingLiftArrays, fault: wp.array,
                         device: Any, image: SurfaceArrays | None = None,
                         cut: CutArrays | None = None, wave: WaveArrays | None = None,
                         pods: PodArrays | None = None) -> None:
    """Steps 5 to 10 of a captive case (`launch_captive`), after `launch_captive_matrix`: part
    A of the lift corrections, the right side, one run of the solve from zero (with `cut`, the
    right side and the circulation are 0 at each dry ring) and the loads."""
    if lift_dev is not None:
        launch_lift_factors(dl, inputs, geometry, lift_dev, lift, device)
    launch_steady_right(dl, geometry, lift, right, device)
    if pods is not None:
        launch_pod_right(pods, inputs, geometry, right, device, still=True)
    if cut is not None:
        launch_dry(cut, right, device)
    launch_solve(arrays.solver, matrix, right, arrays.zeros, device, CAPTIVE_ITERATIONS)
    if cut is not None:
        launch_dry(cut, arrays.solver.x, device)
    launch_captive_loads(dl, form, settings, inputs, geometry, patch, loads, arrays, drag, fault,
                         device, image=image, cut=cut, wave=wave, pods=pods)


def launch_captive_again(matrix: wp.array, right: wp.array, arrays: CaptiveArrays,
                         device: Any, cut: CutArrays | None = None) -> None:
    """One more run of the solve of a captive case (ruling P19): `solve.launch_solve` from the
    last circulation (`start` is `solver.x`) on the same matrix and right side. With `cut` the
    right side is 0 at each dry ring before the solve (a pass of part B can change it) and the
    circulation is 0 there after it."""
    solver = arrays.solver
    if cut is not None:
        launch_dry(cut, right, device)
    launch_solve(solver, matrix, right, solver.x, device, CAPTIVE_ITERATIONS)
    if cut is not None:
        launch_dry(cut, solver.x, device)


def launch_captive_loads(dl: DeviceLayout, form: PatchForm, settings: FlowSettings,
                         inputs: StepInputs, geometry: StepGeometry, patch: StepPatch,
                         loads: StepLoads, arrays: CaptiveArrays, drag: StepDrag | None,
                         fault: wp.array, device: Any, image: SurfaceArrays | None = None,
                         cut: CutArrays | None = None, wave: WaveArrays | None = None,
                         pods: PodArrays | None = None, given: wp.array | None = None) -> None:
    """Steps 7 to 10 of a captive case (module docstring) from the circulation `solver.x`:
    the circulation of the straight wake, the loads, the section drag (only when `drag` is not
    None; `fault` is the flag of `drag.launch_drag`) and the packed output. `image`: the arrays
    of the image (the mirror points of `launch_captive`), or None. `wave` (with `cut`): the
    wave velocity in the loads and the counts of the wave part into the packed output. `given`: as
    `drag.launch_drag`."""
    solver, wake = arrays.solver, arrays.wake
    wp.launch(wake_circulation, dim=dl.strips, device=device, inputs=[solver.x, dl.te_ring],
              outputs=[wake.gamma])
    if pods is not None:
        launch_pod_straight(pods, inputs, wake, device)
    both = None if wave is None or cut is None else (wave, cut)
    launch_loads(dl, form, geometry, wake, arrays.segments, patch, solver.x, arrays.zeros,
                 settings.density_kgm3, settings.wake_core, loads, device, image=image,
                 wave=both, pods=None if pods is None else (pods, inputs))
    if wave is not None:
        launch_wave_counts(wave, arrays.out, arrays.wave_offset, device)
    if drag is not None:
        launch_drag(dl, inputs, solver.x, settings.density_kgm3, loads.tables, drag, fault,
                    arrays.out, dl.parts * 6 + dl.strips * 6, device, given=given)
    wp.launch(captive_pack, dim=arrays.out.shape[0], device=device,
              inputs=[loads.part_wrench, loads.strip_force, loads.strip_moment, solver.residual,
                      patch.sign_flag, arrays.flags],
              outputs=[arrays.out])


def run_captive(first: Callable[[], None], again: Callable[[], None],
                loads: Callable[[], None], arrays: CaptiveArrays, *, fixed: bool = False
                ) -> tuple[NDArray[np.float64], int]:
    """Run a captive case (ruling P19) and give `(packed output (fp64), count of solve runs)`.
    `first`, `again` and `loads` run `launch_captive` (with the cut: `launch_captive_solve`,
    after `launch_captive_matrix` and the preconditioner of the case, `DeviceEngine.captive`),
    `launch_captive_again` and `launch_captive_loads` (in a graph or as plain launches).

    `first`; read the output. While the residual is not `<= RESIDUAL_BAND` (also NaN) and the
    count is below `CAPTIVE_SOLVES`: `again`, read the residual. After a second run: `loads`,
    read the output. The loop ends at the count: a circulation that is not finite does not make
    it run for ever.

    `fixed` (part B, module docstring): `first`, `again` `CAPTIVE_SOLVES - 1` times, `loads`,
    with no read between them; then read the output."""
    if fixed:
        first()
        for _ in range(CAPTIVE_SOLVES - 1):
            again()
        loads()
        return arrays.out.numpy().astype(np.float64), CAPTIVE_SOLVES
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
