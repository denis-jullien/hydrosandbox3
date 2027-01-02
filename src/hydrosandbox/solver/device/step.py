"""The flow step on the device: one captured graph for a march step, the state on the device and
the march (design 19.27, decisions 4 to 10 and 15). The twin of `reference.step.step` and
`reference.march.march`.

`DeviceEngine` makes at build every array of the step (no allocation in the graph) and captures
the launches of one march step in one graph, in the order of `step.step`:

1. `geometry.launch_geometry`: the geometry at the angles of the step, the aft corners of rule D
   (in `StepGeometry.aft` and in the trailing-edge rings: one fp32 source), the onsets with the
   gust;
2. `junction.launch_patch`: the patch of the step from these aft corners, and the start corners
   of the wakes (`StepPatch.lead`);
3. `wake.launch_wake`: the wake rows of the state moved, a new row from the start corners of
   the step and of the last step, the cut, the core radii (`march_wake`);
4. `velocity.launch_matrix` and `junction.launch_patch_columns`: the matrix with the patch;
4a. only with section tables and a lift record (`FlowSettings.tables` and `FlowSettings.lift`,
    lift-corrections design 6.2): `lift.launch_lift_factors`, part A of the lift corrections
    (the factors of the strips at the speed of the strip onset, the turned kinematic normals,
    the onset with the flap rate times `f_d`); with no lift record the graph has no launch of
    part A, and the right side reads `lift.no_lift` (the right side of today, bit for bit);
4b. only with `FlowSettings.wake_merge` above 0: `far_wake.launch_merged`, the merged rows of
    the far wake; the wake sums of 5, 8 and 10 and of the pods read them in place of the rows of
    the step;
5. `wake.launch_right_side`, with the arrays of part A;
6. `solve.launch_solve`, from the circulation of the last valid step (the state);
6a. only with part B of the lift corrections (`StripLift.mode` `"coupled"`, lift-corrections
    design 6.3): before the solve of 6, `lift.launch_coupling_start` (the summed corrections
    `D` of the state on the right side); after it, `StripLift.passes` times
    `lift.launch_coupling_pass` and `solve.launch_solve` from the last circulation, then the
    pass of the residual (`lift` module docstring). The count is fixed at build: the graph
    has each pass, with no branch;
7. the rate of the circulation (0 at the first step);
8. `loads.launch_loads`, then `loads.launch_flap_moments` (only for a craft with a flap);
9. the fault flag of the step (`gamma`, then the loads, not finite);
9a. only with section tables (`FlowSettings.tables`, design 19.36): `drag.launch_drag`, the
    section drag of the strips with the onset of the strip points (`step.step`: the body onset,
    the gust and the velocity from the joints) into the packed output; a drag wrench that is not
    finite gives the fault of the loads. It comes after the fault flag of the lattice loads, so
    that it can set that flag; with None the graph has no launch of the drag;
10. the free wake (design 19.31), only when `settings.free_wake_m` is not None:
    `free.launch_free` moves the free nodes of the work wake buffer with the circulation of the
    step and writes the moved start corners into `FreeWake.lead`; then `free.launch_wake_fault`
    (the wake, not finite). With a fault of the step the phase runs too (no branch on a device
    value), and the commit writes nothing. Rule 9 (no forward motion, `nu[0] <= 0`) is in the
    launch `free_limit`: no node is active, with no branch on the host. `launch_wake_fault` is
    in the graph for each step, also a step with no forward motion, where the reference makes
    no check of the rows. A wake corner that is not finite with finite loads is not reachable
    there, so the state after such a step is that of None;
11. the packed output and its copy to a pinned host array (lever H2 of design
    2026-12-07-step-time), and the commit: the values of the step go into the state only when
    the flag is 0 (section 6, rule 13). The start corners of the state are `FreeWake.lead` with
    the free wake, else `StepPatch.lead`. With part B, `lift.launch_coupling_out` before the
    pack writes the `5 S + 1` values of part B into the packed output (`D`, `alpha_e`, `low`,
    `high`, the flag `past` (S, each) and the residual; `lift.coupling_values`); the commit puts
    `D` into the state too.

The step is two graphs that run one after the other (step time 3, 2026-12-30). The first one, the
loads: 1 to 9a, then the packed output and its copy to the host. The second one, the wake: 10 and
the commit, with the fault flag and the count of the nodes on the plane in two pinned values of
their own. No load of a step reads 10, so `finish(pending, wake=False)` gives the loads when the
first graph is done, and the host works while the second one runs ("the early finish").

The negative image of the calm-water plane (free-surface design 5.1, 5.2, 5.7 and 7; only with
`FlowSettings.free_surface` not `"none"`): `start` and `captive` take the pose of the step
(`solver.surface.Pose`) and write it into the pinned inputs (`StepInputs.surface`). The graph
then has `surface.launch_mirror` after 1, the image of the bound rings after 4
(`surface.launch_image_matrix`) and of the patch columns, and the image in each sum of 5, 8 and
10 (`surface` module docstring); 10 moves the free nodes with the rule of design 5.7 and puts
their count goes to the host beside the fault of the wake, and `finish` gives the line
`solver.surface.WAKE_ON_PLANE`. With `"none"` the graph has none of these launches.

The cut of the lifting parts at the plane (free-surface design 5.3, `surface` module docstring;
only with the image): `start` and `captive` write the plane of each rigid group
(`surface.write_cut_plane`, fp64); the graph has `surface.launch_cut` before 1, and the
launches read the view of the layout with the laid-out rest arrays (`surface.cut_layout`), so
1 moves the laid-out points. The matrix gets the dry rows after its last add
(`surface.launch_dry_matrix`), the right side is 0 at each dry ring before each solve and the
circulation is 0 there after it (`surface.launch_dry`), and a dry strip gets no correction of
part B. The flags of the parts and the strip fractions go into the packed output: `finish`
gives the lines `FOIL_CUTS_SURFACE`, `STRUT_CUTS_SURFACE` and `SHALLOW_PART` of
`reference.cut` (first, as `reference.step.step`) and the strip fractions
(`DeviceStepOutput.strip_wet`). A step never refuses a pose.

The preconditioner of the solve with the image (plan ruling P8 of stage 5): the first `start`
of a state with no preconditioner (a new state, or a state made from a host form that has
none; a host form keeps the preconditioner of its state) makes
`solve.part_inverse` at the angles and the pose of that step (with the image and the cut), on
the host in fp64, and the dry set of the host cut there (`reference.cut.cut`); the state keeps
them after that step when the step has no fault (`DeviceState.preconditioner` and
`preconditioner_dry`, a copy keeps the same ones), and the engine puts them on the device when
the step of another state ran last. A block that cannot be inverted (singular, not
finite, or not finite in fp32: `solve.finite_inverse`) is the identity, as in the inverse of a
captive case: a march step never raises for it, and `RESIDUAL_LINE` says how far the solve is
(final fix wave of stage 5, item 5; no source). A captive case gets the fp64 inverse of its own
steady matrix (`captive`).

The preconditioner made again on the device (design
`2026-12-12-preconditioner-on-device-design.md`, section 3; it replaces the host
`part_inverse` of a repair of stage 5 decisions, item 4). Only with the cut. The own block of
a part changes as the part moves against the plane, most of all when a ring of the craft goes
dry or wet: in a march where a foil comes near the plane and crosses it, the solve with the
preconditioner of step 0 left `RESIDUAL_BAND` (1e-5) up to 1.0e-1 (measured 2026-12-09). The
graph has one launch `precond.launch_block_inverse` after `surface.launch_dry_matrix` (the
matrix of the step is complete) and before part A, the right side and the solve. It makes the
own block of each part again from the device matrix of the step (fp32, Gauss-Jordan with a row
pivot; a block that it cannot invert is the identity) on one of three triggers:

- trigger 1, in each step: the device keeps, with the preconditioner, the dry set at which it
  was made (`BlockInverse.made_dry`). When the dry flag of a ring differs from that of the step,
  each part gets its block again (a ring that goes dry or wet also changes the parts beside it).
  With no difference nothing is made, so a march with no dry-set change keeps its bits. This
  gives no health line;
- trigger 3, before the band is missed: when the residual of a step is above `EARLY_BAND` (0.2 of
  the band) and the step made no block, the dry set of the state becomes -1 for each ring, so the
  next step makes each block again (the state keeps the mark in its host form). The residual goes
  up over some steps as a group moves near the plane, and a step that runs two times is the
  longest one. This gives no health line. The value has no source (designer); cost if wrong: a
  block made too early, or a step that runs two times;
- trigger 2, the repair of a missed band: the graph has `_step_kernels.hold_on_band` after the
  last launch that writes the fault flag: when the residual of the solve is finite and above
  `RESIDUAL_BAND` and the step has no fault, it sets the flag `HOLD`, and the commit (and the
  commit of `D` of part B) writes nothing. `finish` (where the host waits for the device
  already) then sets the force flag `BlockInverse.force`, opens the gate and runs the graph one
  more time (the state and the pinned inputs are those of the first run): each block is made
  again. The second run cannot hold (the gate is open), so a step runs at most two times; when
  it still misses, it keeps `RESIDUAL_LINE`. Each step that runs again gives
  `surface.PRECONDITIONER_LINE` (one line for each such step).
  A residual that is not finite (with a finite circulation and finite loads) does not hold: the
  step runs one time and keeps `RESIDUAL_LINE` ("nan"). The graph does not hold a step whose
  preconditioner was made at the same pose and the same angles (`DeviceState.preconditioned_at`).

The packed output has one value for each block (made or not, `DeviceStepOutput.blocks_made`
counts them over the runs of the step). When the device made a block and the step has no fault,
`finish` reads the preconditioner and the dry set back to the host, and the state keeps them
with the pose and the angles of the step as `preconditioned_at`. With a fault the state does not
change, and the engine forgets which preconditioner the device holds: the next `start` puts that
of its state on the device. A state made from a host form with a preconditioner and no dry set
gets the dry set of the host cut at its `preconditioned_at`. A captive case has its own solver
and launches: it gets no block launch.

Measured with the prototype (design section 4; MiniPOC, 6 m/s, body held, 1000 steps of 5 ms in
the sea of 450 components, on the basis of `engine.step`): 31 steps that ran again with the host
repair, 10 with this rule; the worst step 151 ms before, 7.5 ms after; the median step 2.98 ms
(no change); a step where the kernel has nothing to do 0.021 ms more; a step where the block of
128 rings is made again 4.2 to 4.5 ms (a step time); the kernel time alone: 1.18 ms for the three
MiniPOC blocks (128, 48 and 48 rings), 4.27 ms for the kitefoil block of 195 rings. That the
kernel time grows with the cube of the block size is an estimate from these two points; the fp32
blocks against the fp64 inverse of the same
blocks: median 8.9e-9, worst 4.9e-7 (relative). The two triggers and the count of one repair run
are designer choices with no source. Cost if wrong: a step keeps `RESIDUAL_LINE`.

The wave part of the free surface (free-surface design 5.5, `surface` module, the twin of
`reference.waves`; only with `FlowSettings.free_surface` `"wave"`, so with the image and the cut):
`start` and `captive` write the `morch1992` frame and k0 of the step (`surface.write_wave_frame`,
fp64 on the host; the line `WAVE_LOW_SPEED` is a host value). The graph has
`surface.launch_wave_right` after 5 (the right side gets the wave velocity of the circulation of
the state: the step before, one step of lag; the march matrix and its preconditioner do not
change), the wave velocity of the circulation of the step in the loads of 8 (`loads.launch_loads`
with `wave`) and the counts of the depth floor and of the clamped reads in the packed output
(`surface.launch_wave_counts`); `finish` gives their lines (`reference.waves.count_lines`). A
captive case has the wave columns in its steady matrix (no lag), so the preconditioner of the case
holds them. The table is on the device one time for each table key while an engine holds it
(`surface.device_table`, a weak cache).

A step with a sea (sea design 6.4 and 7; plan 2026-12-12-sea-engines, task 5; the twin of
`reference.step.step` with `StepInput.sea`): `start`, `step` and `march` take the sea of the
step (`solver.sea_step.SeaStep`). A step with no sea runs the graph above (the same launches,
the same kernels, the same bits). A step with a sea runs a second graph (`_sea_graph`), captured
at the build from the same launch function with these changes, in the order of the
step:

- after 1, `sea.launch_sea_step`: the copy of the pinned rows of the sea to the device, then
  ONE launch for the sum of the sea velocity at the collocation points, at the segment middles,
  at the strip points, at the wake corners of the state and at the start corners of the last
  step, with the sea velocity added to the two onsets of the geometry. At this place each
  point set has its value of the step: 1 made the points of the geometry and copied the
  inputs (the poses of the groups, the plane); the cut, before 1, made the strip points of the
  step; the wake rows and the start corners of the state are written only by the load of the
  state before the graph and by the commit of 11, and 3 reads them not yet moved;
- in 3: the kernel `wake_shift_sea` moves the wake corners and the start corners of the last
  step with the onset of the body and the sea velocity (`walree1999` section 5.2, "Wake
  roll-up effect"). The free wake of 10 does not change;
- in 4a and 9a: the kernels `strip_factors_sea`, `ring_lift_sea` and `strip_drag_sea` add the
  sea velocity to the onset of the strips and to the onset of the rings that part A writes
  again.

Each of these four kernels and its kernel with no sea come from one source
(`_wake_kernels._make_wake_shift`): the graph with no sea keeps its kernels and its bits. The
arrays of the sea (`sea.sea_arrays`) are made at build. On the host, `start` writes the rows of
the sea in the frame of the step (`sea.frame.rows`, fp64, `sea.write_rows`) and puts the plane
of the decay depth `SeaStep.plane` into the pose slot `StepInputs.surface`, for each
`free_surface` value (with `"none"` no kernel of the graph with no sea reads that slot). With a
free surface the caller gives `pose` as with no sea, and `pose` is the plane `SeaStep.plane`:
the cut, the preconditioner, the gate and the wave frame read `pose`; the kernels of the image
and of the sea read the slot. A pose that is given with a sea and whose four slot values are not
those of `SeaStep.plane`: `ValueError`, as the reference step (the image at one plane and the
cut at another is a wrong step with no line). The preconditioner, the gate and the rule "the
step runs again" do not change (a step that the sea graph held runs the sea graph again). A
gust and a sea in one step: `ValueError`, as the reference step. A sea with more rows than
`sea_step.SEA_ROWS`: `ValueError` (`sea.write_rows`). `start` raises each of these before it
writes an array of the engine. The
captive graphs have no sea. `FlowSettings.sea_moves_wake` False is refused at build
(`ValueError`): that seam is of the reference engine only.

The fault flag: 1 `gamma`, 2 the loads, 3 the wake (`FAULTS`). An earlier fault stays.

A step has two halves (lever H1 of design 2026-12-07-step-time). `DeviceEngine.start` writes
the inputs of the step (`geometry.write_inputs`, into one pinned host array that the graph
copies) and launches the graph; it does not wait. `DeviceEngine.finish` waits for the device
(a synchronize) and reads one pinned host array that the graph wrote (`DeviceEngine._out_values`;
`finish` gives new fp64 arrays, so a later step does not change the arrays of an earlier step):
the part wrenches, the strip forces, the strip moments (stage 3, Task 5: the loads of an element
read them), with section tables the values of `drag.DRAG_LAYOUT`, with part B its `5 S + 1`
values (`D`, `alpha_e`, `low`, `high`, the flag `past` (S, each) and the residual;
`lift.coupling_values`), then the moment of each flap about its hinge axis
(`loads.launch_flap_moments`, the check value of the lattice; none with no flap), then the
residual of the solve and the flags. Between the two halves the host can do
other work. `step` is `finish(start(...))`.

The early finish does not know what the wake phase of its step found. The next `start` of the
engine waits for that phase before it launches (`DeviceEngine._settle`), and the state keeps the
two values (`DeviceState.wake_fault`, `DeviceState.on_plane`):

- a fault of the wake (3): the step did not go into the device state, and its loads, which are
  finite, went to the caller. The next `start` of the state launches nothing and gives that fault;
- the count of the nodes on the plane: its line comes with the health lines of the next step.

So these two come one step late, and those of the last step of a flight do not come. `step` and
`march` wait for the two graphs, and give them in their own step.

One step at a time is pending on an engine: the graph copies the pinned inputs when it runs,
so the host must not write them again before `finish`. While a step is pending, `start`,
`captive`, `copy_state`, `state_values`, `host_state` and `fields` raise `RuntimeError`.

The state (`DeviceState`): on the device, the wake buffer, the circulation, the start corners,
the ring corners, the patch triangles and the summed corrections `D` of part B (zeros with no
part B) of the last valid step; on the host, the count of steps done, the mark "no wake, said
once" and the angles of the last valid step (the rates of the poses are made on the host from
them, ruling P5). The graph reads and writes one set of state
arrays of the engine: the state of the last `step` lives there, and its own arrays get the values
when the engine goes to another state (`DeviceEngine._load`).

A captive case (`DeviceEngine.captive`, design 19.27, decision 11) is one steady solve with a
straight wake (`captive`): three more graphs (the case with one run of the solve, one more run of
the solve, the loads) with the work arrays of the march step and arrays of their own; it writes
no array of a march state. Its health: `PATCH_SIGN_LINE`, then `RESIDUAL_LINE` (rulings P18 and
P19 of plan 2026-11-24-stage2b-warp-engine); with part B, `lift_tables.coupling_line` before
them (as `ReferenceEngine.captive`).

The health lines of a step (records, `hydrosandbox.health`; run lines with no step: the march
gives them their step), in this order: the lines of the cut at the plane (with the image),
`NO_FORWARD_MOTION`, the "no wake" line `NO_WAKE_LINE` (one time for a state),
`WAKE_FULL_LINE`, `PATCH_SIGN_LINE`, `surface.PRECONDITIONER_LINE` (a step that ran again),
`RESIDUAL_LINE`, the line of part B (`lift_tables.coupling_line`, above `COUPLING_BAND`), the
lines of the wave part (not with the fault of `gamma`), `WAKE_ON_PLANE` (a step with no fault),
and a line of the fault kind `NOT_A_NUMBER_KIND`. Each flag of the packed output is a flag of
the step, so each line is a line of one step. The twin lines of the reference (no forward
motion, "no wake", the fault) have one template and one kind there (`reference.step`).
"""

from __future__ import annotations

import math
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from functools import partial
from typing import Any

import numpy as np
import warp as wp
from numpy.typing import ArrayLike, NDArray

from hydrosandbox._checks import refused
from hydrosandbox._site import caller_site
from hydrosandbox.errors import MissingKeys
from hydrosandbox.handles import Signal
from hydrosandbox.health import HealthLine, Kind, at_step
from hydrosandbox.sea import rows
from hydrosandbox.solver.device._step_kernels import (
    FAULT,
    HOLD,
    NO_WAKE,
    RESIDUAL,
    SIGN_FLAG,
    WAKE_FULL,
    circulation_rate,
    commit,
    commit_delay,
    commit_incidence,
    find_fault,
    hold_on_band,
    pack,
)
from hydrosandbox.solver.device.arrays import device_layout
from hydrosandbox.solver.device.captive import (
    CAPTIVE_VALUES,
    captive_arrays,
    check_wake_direction,
    launch_captive,
    launch_captive_again,
    launch_captive_loads,
    launch_captive_matrix,
    launch_captive_solve,
    run_captive,
)
from hydrosandbox.solver.device.compare import RESIDUAL_BAND
from hydrosandbox.solver.device.drag import (
    StepDrag,
    drag_values,
    launch_drag,
    stacked_drag,
    step_drag,
    unpack_drag,
)
from hydrosandbox.solver.device.far_wake import MergedWake, launch_merged, merged_wake
from hydrosandbox.solver.device.free import FreeWake, free_wake, launch_free, launch_wake_fault
from hydrosandbox.solver.device.geometry import (
    Gust,
    Poses,
    launch_geometry,
    step_geometry,
    step_inputs,
    write_inputs,
)
from hydrosandbox.solver.device.junction import (
    launch_patch,
    launch_patch_columns,
    patch_form,
    step_patch,
)
from hydrosandbox.solver.device.lift import (
    CouplingArrays,
    LiftTables,
    coupling_arrays,
    coupling_values,
    launch_coupling_out,
    launch_coupling_pass,
    launch_coupling_start,
    launch_delay,
    launch_lift_factors,
    lift_tables,
    no_lift,
    ring_lift_arrays,
)
from hydrosandbox.solver.device.loads import launch_flap_moments, launch_loads, step_loads
from hydrosandbox.solver.device.pods import (
    PodArrays,
    launch_pod_matrix,
    launch_pod_right,
    pod_arrays,
)
from hydrosandbox.solver.device.precond import (
    BlockInverse,
    launch_block_inverse,
    make_block_inverse,
)
from hydrosandbox.solver.device.sea import launch_sea_step, sea_arrays, write_rows
from hydrosandbox.solver.device.segments import wake_segments
from hydrosandbox.solver.device.solve import (
    finite_inverse,
    launch_solve,
    make_solver,
    part_inverse,
)
from hydrosandbox.solver.device.surface import (
    WAVE_VALUES,
    CutArrays,
    SurfaceArrays,
    WaveArrays,
    cut_arrays,
    cut_health,
    cut_layout,
    cut_values,
    launch_cut,
    launch_dry,
    launch_dry_matrix,
    launch_image_matrix,
    launch_mirror,
    launch_wave_counts,
    launch_wave_right,
    surface_arrays,
    surface_values,
    wave_arrays,
    wave_health,
    write_cut_plane,
    write_wave_frame,
)
from hydrosandbox.solver.device.velocity import launch_matrix
from hydrosandbox.solver.device.ventilation import (
    AirArrays,
    air_arrays,
    air_values,
    launch_air_out,
    launch_air_pass,
    launch_air_start,
    write_air,
)
from hydrosandbox.solver.device.wake import (
    WakeBuffer,
    launch_right_side,
    launch_wake,
    wake_buffer,
    wake_capacity,
    wake_scratch,
)
from hydrosandbox.solver.drag_tables import StripDrag
from hydrosandbox.solver.layout import Layout, read_only
from hydrosandbox.solver.lift_tables import COUPLING_BAND, StripStall, coupling_line
from hydrosandbox.solver.load_slopes import SlopeFlow
from hydrosandbox.solver.reference.cut import cut as host_cut
from hydrosandbox.solver.reference.step import (
    NO_FORWARD_MOTION,
    NO_FORWARD_MOTION_KIND,
    NO_WAKE_KIND,
    NO_WAKE_LINE,
    FlowSettings,
    not_a_number_line,
)
from hydrosandbox.solver.sea_step import SeaStep
from hydrosandbox.solver.surface import (
    PRECONDITIONER_LINE,
    PRECONDITIONER_MADE_AGAIN_KIND,
    WAKE_ON_PLANE,
    WAKE_ON_PLANE_KIND,
    Pose,
)
from hydrosandbox.solver.ventilation import AIR_PASSES, AirInput

EARLY_BAND = 0.2 * RESIDUAL_BAND
"""A residual above this value (and in the band) makes the next step make each block of the
preconditioner again (module docstring, trigger 3; designer, no source)."""

RESIDUAL_LINE = "solve residual {value:.1e} above 1e-05"
"""The health line of a step whose relative residual is above `RESIDUAL_BAND` (decision 5), or
not a number."""
SOLVE_RESIDUAL_KIND = Kind("solve_residual")
"""The kind of `RESIDUAL_LINE`. Its number is `residual - RESIDUAL_BAND`, infinity for a
residual that is not a number."""
WAKE_FULL_LINE = "wake buffer full ({rows} rows), the oldest row is dropped"
"""The health line of a step that shed a row into a full wake buffer (decision 6)."""
WAKE_BUFFER_FULL_KIND = Kind("wake_buffer_full")
"""The kind of `WAKE_FULL_LINE`. No number: `rows` is the size of the buffer."""
PATCH_SIGN_LINE = "junction patch: an aft corner passed the other one"
"""The health line of a step whose patch has a gap with the other sign than the form (decision
7): the device then makes no patch on that line, the reference patches the other part."""
JUNCTION_PATCH_SIGN_KIND = Kind("junction_patch_sign")
"""The kind of `PATCH_SIGN_LINE`."""
FAULTS = ("gamma", "the loads", "the wake")
"""The `what` of the fault line of the device fault flag 1 to 3 (`_step_kernels.find_fault`,
`_step_kernels.merge_wake_fault`; `reference.step.not_a_number_line`)."""
WAKE_FAULT = 3
"""The fault flag of the wake (`FAULTS`)."""

OUTPUT_VALUES = 5
"""The last values of the packed output: the residual, the fault, the two wake flags and the
sign flag of the patch (`_step_kernels.RESIDUAL` to `SIGN_FLAG`)."""


def step_health(
    settings: FlowSettings,
    capacity: int,
    *,
    forward: bool,
    no_wake: bool,
    no_wake_said: bool,
    wake_full: bool,
    sign_flag: bool,
    residual: float,
    fault: int,
    lift_residual: float = 0.0,
    on_plane: int = 0,
    cut_lines: tuple[HealthLine, ...] = (),
    wave_lines: tuple[HealthLine, ...] = (),
    rebuilt: bool = False,
) -> tuple[HealthLine, ...]:
    """The health lines of one device step (run lines, no step), in the order of the module
    docstring. `forward`: `nu[0] > 0`. `no_wake`: the cut left no row (`WakeBuffer.flags[1]`);
    its text comes when the state has not said it (`no_wake_said`). `wake_full`, `sign_flag`:
    the flags of decisions 6 and 7. A `residual` that is not `<= RESIDUAL_BAND` (also NaN)
    gives `RESIDUAL_LINE`. A `lift_residual` of part B above `COUPLING_BAND` gives
    `coupling_line` (0.0 with no part B). `on_plane`: the count of the free wake nodes put on
    the calm-water plane (design 5.7); above 0 it gives `WAKE_ON_PLANE` in a step with no fault,
    as `reference.step.step`. `fault`: the flag of `FAULTS` (0: none). `cut_lines`: the lines of
    the cut at the plane (`surface.cut_health`), first. `wave_lines`: the lines of the wave part
    (`surface.wave_health`), after the line of part B; not with the fault of `gamma` (flag 1),
    as `reference.step.step` stops before its wave lines then. `rebuilt`: the step ran again
    with a new preconditioner (module docstring); it gives `PRECONDITIONER_LINE` before the
    residual line."""
    lines: list[HealthLine] = list(cut_lines)
    if not forward:
        lines.append(NO_FORWARD_MOTION_KIND.line(NO_FORWARD_MOTION))
    if no_wake and not no_wake_said:
        lines.append(NO_WAKE_KIND.line(NO_WAKE_LINE.format(length=settings.wake_length_m)))
    if wake_full:
        lines.append(WAKE_BUFFER_FULL_KIND.line(WAKE_FULL_LINE.format(rows=capacity)))
    if sign_flag:
        lines.append(JUNCTION_PATCH_SIGN_KIND.line(PATCH_SIGN_LINE))
    if rebuilt:
        lines.append(PRECONDITIONER_MADE_AGAIN_KIND.line(PRECONDITIONER_LINE))
    if not residual <= RESIDUAL_BAND:
        distance = math.inf if math.isnan(residual) else residual - RESIDUAL_BAND
        lines.append(SOLVE_RESIDUAL_KIND.line(RESIDUAL_LINE.format(value=residual),
                                              number=distance))
    if lift_residual > COUPLING_BAND:
        lines.append(coupling_line(lift_residual))
    if fault != 1:
        lines.extend(wave_lines)
    if on_plane > 0 and not fault:
        lines.append(WAKE_ON_PLANE_KIND.line(WAKE_ON_PLANE.format(count=on_plane),
                                             number=on_plane))
    if fault:
        lines.append(not_a_number_line(FAULTS[fault - 1]))
    return tuple(lines)


@dataclass(frozen=True, eq=False)
class _StateArrays:
    """The device arrays of a state: the wake buffer (`WakeBuffer.flags` is not used), the
    circulation (R,), the start corners (S, 2), the ring corners (R, 4), the patch triangles
    (P, 4) and the summed corrections `lift_incidence` (S,) (`FlowState`) of the last valid
    step: those of part B, and those of a step with air in each lift mode (`ventilation`). With no
    part B they are zeros until the first step with air, and the step with air 0 after the last
    ventilated one makes them zeros again. `stall_delay` (S, 6) is that of `FlowState`. With a
    free wake, the wake corners and the start corners are those after the move; `wake.core` holds
    the radii of the wake that the solve of the step used."""

    wake: WakeBuffer
    gamma: wp.array
    lead: wp.array
    corners: wp.array
    patch: wp.array
    lift_incidence: wp.array
    stall_delay: wp.array

    def copy_into(self, other: _StateArrays) -> None:
        """Copy each array into the same array of `other` (on the stream of the device)."""
        for (_, source), (_, target) in zip(self.named(), other.named(), strict=True):
            wp.copy(target, source)

    def named(self) -> tuple[tuple[str, wp.array], ...]:
        """Each device array of the state with its name (the names of
        `DeviceEngine.state_values` and `host_state`). This is the one list of the arrays of a
        state: a copy, the host form and the restore read it. `wake.part` (a constant of the
        layout), `wake.flags` (written by each launch) and the two ints of the buffer are not
        state."""
        wake = self.wake
        return (("wake_corners", wake.corners), ("wake_gamma", wake.gamma),
                ("wake_core", wake.core), ("wake_live", wake.live), ("gamma", self.gamma),
                ("lead", self.lead), ("corners", self.corners), ("patch", self.patch),
                ("lift_incidence", self.lift_incidence), ("stall_delay", self.stall_delay))


class DeviceState:
    """The state of a march on the device between two steps (module docstring).

    - `steps_done`: the count of steps done; the time of the next step is `steps_done * dt_s`.
    - `no_wake_said`: True when the "no wake" text was given for this state.
    - `last_angles`: the joint and flap angles of the last valid step ({} before the first);
      `last_poses`: the poses of the rigid groups at these angles (None before the first).
    - `preconditioner`: with the image, the preconditioner of the solve of this state (R, R)
      fp32, read-only (plan ruling P8, module docstring); None before the first step (the
      next step makes it). A state made from a host form keeps the preconditioner of the host
      form (`host_state`), or None for a host form with none.
    - `preconditioned_at`: the pose and the angles at which this engine made
      `preconditioner` (`_preconditioned_at`), or None (no preconditioner, or a host form kept
      before this key). The host form keeps it (`host_state`). A step at that pose and those
      angles does not run again on a missed band (module docstring; the gate of stage 5,
      kept, a designer rule). When each block was made at that place (the first step on the
      host, or a repair), a repair there would make the blocks at the same place again, from
      the matrix of that step, which differs only by the `nu` of the step (the aft corners
      and the patch). After a step that made only some blocks (trigger 1), the place is that
      of the last block made; the other blocks can be older, and the gate then skips a repair
      at that exact place (designer, no source; cost if wrong: a step at that place that
      misses keeps `RESIDUAL_LINE`).
    - `preconditioner_dry`: the dry set (R,) int32 (1 dry, 0 wet) at which `preconditioner` was
      made, read-only, or None (with a preconditioner, the device then makes each block again
      at the next step). It is -1 for each ring after a step that trigger 3 marked: the next
      step makes each block. The three values travel together: in a copy, in the host form and when
      the engine puts the preconditioner of this state on the device.
    - `wake_fault`, `on_plane`: what the wake phase of the last step found, when the caller took
      its loads early (module docstring, "the early finish"): True for a wake that is not finite,
      and the count of the nodes put on the plane. The next step of the state gives them.

    Make one with `DeviceEngine.new_state`. A state goes on only with the engine that made it
    (not checked). A step with a fault changes nothing of the state.
    """

    def __init__(self, engine: DeviceEngine, arrays: _StateArrays, steps_done: int,
                 no_wake_said: bool, last_angles: Mapping[Signal, float],
                 last_poses: Poses | None,
                 preconditioner: NDArray[np.float32] | None = None,
                 preconditioned_at: _PreconditionedAt | None = None,
                 preconditioner_dry: NDArray[np.int32] | None = None) -> None:
        self._engine = engine
        self._arrays = arrays
        self.steps_done = steps_done
        self.no_wake_said = no_wake_said
        self.last_angles: dict[Signal, float] = dict(last_angles)
        self.last_poses = last_poses
        self.preconditioner = preconditioner
        self.preconditioned_at = preconditioned_at
        self.preconditioner_dry = preconditioner_dry
        self.wake_fault = False
        self.on_plane = 0

    def copy(self) -> DeviceState:
        """A new state with new device arrays that hold the values of this one, and a copy of
        the host part."""
        return self._engine.copy_state(self)


@dataclass(frozen=True)
class DeviceStepOutput:
    """The host values of a step that is done: `time_s` (`steps_done * dt_s` before the step),
    `part_wrench` (parts, 6) N and N m about the body origin, `strip_force_n` (S, 3), the
    relative `residual` of the solve, the `health_lines` (run lines, no step), and the section
    `drag` of the strips (design 19.36) when the settings have tables, else None.
    `strip_moment_nm` (S, 3): the moment of the loads of each strip about the body origin
    (`loads.strip_moments`); `strip_drag_moment_nm` (S, 3): the moment of the section drag of
    each strip, with `drag` only, else None. `flap_moment_nm` (F,): the moment of each flap
    about its hinge axis (`loads.flap_moments`, the check value of the lattice).
    `lift_incidence` (S,): with part B the summed corrections `D` that the last solve of the
    step used (the new state), else None; `lift_residual`: the residual of part B (0.0 with no
    part B); `lift_stall`: with part B the stall test of the graph (`StripStall`, (S,) each),
    else None. `strip_wet` (S,): with the image the wet fraction of each strip of the cut at the
    plane (`reference.cut.Cut.strip_wet`, fp32 values), else None. `blocks_made`: the count of
    blocks of the preconditioner that the device made again in the step, in all its runs
    (module docstring; 0 with no cut). `air_margin` (S,): of a ventilated step
    (`reference.step.StepOutput`), else None; such a step gives `lift_incidence` in each lift
    mode."""

    time_s: float
    part_wrench: NDArray[np.float64]
    strip_force_n: NDArray[np.float64]
    residual: float
    health_lines: tuple[HealthLine, ...]
    drag: StripDrag | None
    strip_moment_nm: NDArray[np.float64]
    strip_drag_moment_nm: NDArray[np.float64] | None
    flap_moment_nm: NDArray[np.float64]
    lift_incidence: NDArray[np.float64] | None = None
    lift_residual: float = 0.0
    lift_stall: StripStall | None = None
    strip_wet: NDArray[np.float64] | None = None
    blocks_made: int = 0
    air_margin: NDArray[np.float64] | None = None


@dataclass(frozen=True)
class DeviceStepFault:
    """A step with a fault: the state is as it was before the step. `health_lines`: the lines of
    the step (run lines, no step), with one line of a fault kind."""

    time_s: float
    health_lines: tuple[HealthLine, ...]


@dataclass(frozen=True, eq=False)
class DevicePending:
    """A step that `DeviceEngine.start` began and that `DeviceEngine.finish` ends (module
    docstring). `fault`: the fault of a value of `nu` or of the angles that is not finite; then
    no input was written and no graph was launched. Else None, and the other fields are what
    `finish` needs: the state, the time of the step (`steps_done * dt_s` before the step), True
    for a forward speed (`nu[0] > 0`), a copy of the angles and their poses (from
    `write_inputs`), with the wave part the line of the low speed (`write_wave_frame`) or
    None, with the image the preconditioner that this step made for a state with none
    (`DeviceEngine._precondition`; `finish` gives it to the state after a step with no fault)
    or None, its `preconditioned_at` (`_preconditioned_at`) or None and its dry set
    `preconditioner_dry` or None; `pose`: the pose of the step with the image (the place of a
    preconditioner that the device makes in the step), else None; `sea`: True for a step with a
    sea (a step that runs again runs the sea graph); `air`: True for a ventilated step."""

    state: DeviceState
    time_s: float
    forward: bool
    angles: dict[Signal, float]
    poses: Poses | None
    fault: DeviceStepFault | None
    wave_low: HealthLine | None = None
    preconditioner: NDArray[np.float32] | None = None
    preconditioned_at: _PreconditionedAt | None = None
    pose: Pose | None = None
    sea: bool = False
    preconditioner_dry: NDArray[np.int32] | None = None
    air: bool = False


@dataclass(frozen=True)
class DeviceFields:
    """The host fp64 arrays of the last valid step of a state (design 19.27, decision 15). R
    rings, W live wake rings, P patch triangles with an area.

    - `corners` (R, 4, 3): the ring corners, with the aft corners of the step in the
      trailing-edge rings (the layout corners before the first step); `gamma` (R,).
    - `wake_corners` (W, 4, 3), `wake_gamma` (W,): the live wake rows, the newest row first, one
      ring for each strip in a row (the order of the reference). With a free wake: the rows
      after the move of the last valid step, as `MarchOutput.wake_corners`.
    - `patch_corners` (P, 4, 3), `patch_gamma` (P,): the patch triangles whose two path corners
      are not the same point (bit for bit), in the order of the form, and the circulation of the
      trailing-edge ring of their strip.

    The arrays are read-only.
    """

    corners: NDArray[np.float64]
    gamma: NDArray[np.float64]
    wake_corners: NDArray[np.float64]
    wake_gamma: NDArray[np.float64]
    patch_corners: NDArray[np.float64]
    patch_gamma: NDArray[np.float64]


@dataclass(frozen=True)
class DeviceMarchOutput:
    """The result of `DeviceEngine.march`: K steps done in this call. `time_s` (K,),
    `part_wrench` (K, parts, 6), `strip_force_n` (K, S, 3), `residual` (K,); `health_lines`: the
    lines of each step done in this call and of a step with a fault, each with its step
    (`DeviceState.steps_done` before the step; not grouped); `state`: the state
    after the march; `fields`: the fields of that state; `drag`: with section tables the drag
    of the K steps (each array with the axis of the steps first, as `MarchOutput.drag`), else
    None. `strip_moment_nm` (K, S, 3) and `strip_drag_moment_nm` (K, S, 3) or None: as
    `MarchOutput`. With part B `lift_incidence` (K, S), `lift_residual` (K,) and `lift_stall`
    ((K, S) each) of each step (`DeviceStepOutput`), else None. The arrays are read-only."""

    time_s: NDArray[np.float64]
    part_wrench: NDArray[np.float64]
    strip_force_n: NDArray[np.float64]
    residual: NDArray[np.float64]
    health_lines: tuple[HealthLine, ...]
    state: DeviceState
    fields: DeviceFields
    drag: StripDrag | None
    strip_moment_nm: NDArray[np.float64]
    strip_drag_moment_nm: NDArray[np.float64] | None
    lift_incidence: NDArray[np.float64] | None = None
    lift_residual: NDArray[np.float64] | None = None
    lift_stall: StripStall | None = None


@dataclass(frozen=True)
class DeviceCaptive:
    """The result of `DeviceEngine.captive`: `part_wrench` (parts, 6) N and N m about the body
    origin, `strip_force_n` (S, 3), the relative `residual` of the last run of the solve, the
    `health_lines` (run lines: `PATCH_SIGN_LINE` when a gap of the patch has not the sign of
    the build, then `RESIDUAL_LINE` when the residual is not in the band after the last run; or
    none),
    `solve_runs`: the count of runs of the solve (1 to
    `reference.step.CAPTIVE_SOLVES`, ruling P19),
    and the `fields`: the ring corners of the captive geometry (the aft corners of the layout),
    the circulation, the straight wake (S rings, one for each strip, with the circulation of
    its trailing-edge ring) and the patch triangles with an area; the section `drag` of the
    strips (the onset of the body at the strip points, as `captive_solve`) when the settings
    have tables, else None. `strip_moment_nm` (S, 3) and `strip_drag_moment_nm` (S, 3) or None:
    as `DeviceStepOutput`. With part B (`lift` module docstring) the case runs
    `CAPTIVE_SOLVES` solves with no early stop, `lift_incidence` (S,) is `D` after the last
    pass that changes it, `lift_residual` the residual of part B and `lift_stall` the stall
    test of the graph; else None, 0.0 and None; the
    health then also has `coupling_line` first above `COUPLING_BAND`; with the image the lines of
    the cut at the plane come first of all, and `strip_wet` is as in `DeviceStepOutput`. The
    arrays are read-only."""

    part_wrench: NDArray[np.float64]
    strip_force_n: NDArray[np.float64]
    residual: float
    health_lines: tuple[HealthLine, ...]
    solve_runs: int
    fields: DeviceFields
    drag: StripDrag | None
    strip_moment_nm: NDArray[np.float64]
    strip_drag_moment_nm: NDArray[np.float64] | None
    lift_incidence: NDArray[np.float64] | None = None
    lift_residual: float = 0.0
    lift_stall: StripStall | None = None
    strip_wet: NDArray[np.float64] | None = None


def _case_inverse(matrix: NDArray[Any]) -> NDArray[np.float32]:
    """The preconditioner of a captive case with the image (`DeviceEngine.captive`): the
    inverse of `matrix` (R, R) in fp64, cast to fp32; the identity when `solve.finite_inverse`
    cannot make it (no source: then the residual line says how far the solve is)."""
    inverse = finite_inverse(matrix)
    if inverse is None:
        return np.eye(len(matrix), dtype=np.float32)
    return inverse.astype(np.float32)


def _fields(corners: NDArray[Any], gamma: NDArray[Any], wake_corners: NDArray[Any],
            wake_gamma: NDArray[Any], patch: NDArray[Any], patch_ring: NDArray[np.int64]
            ) -> DeviceFields:
    """`DeviceFields` from host copies of the device arrays: the ring corners (R, 4), the
    circulation (R,), the wake rings to give (W, 4) and their circulation (W,), all the patch
    triangles of the form (P, 4) and the trailing-edge ring of the strip of each (P,). A
    triangle has an area when its path corners are not the same point, bit for bit."""
    values = np.asarray(gamma, dtype=np.float64)
    triangles = np.asarray(patch, dtype=np.float64).reshape(-1, 4, 3)
    area = ~(np.all(triangles[:, 2] == triangles[:, 0], axis=-1)
             | np.all(triangles[:, 2] == triangles[:, 1], axis=-1))
    return DeviceFields(
        corners=read_only(np.asarray(corners, dtype=np.float64), np.float64),
        gamma=read_only(values, np.float64),
        wake_corners=read_only(np.asarray(wake_corners, dtype=np.float64).reshape(-1, 4, 3),
                               np.float64),
        wake_gamma=read_only(np.asarray(wake_gamma, dtype=np.float64), np.float64),
        patch_corners=read_only(triangles[area], np.float64),
        patch_gamma=read_only(values[patch_ring[area]], np.float64),
    )


_PreconditionedAt = tuple[float, bytes, dict[Signal, float]]
"""The pose and the angles at which a preconditioner was made (`_preconditioned_at`)."""


def _preconditioned_at(pose: Pose, angles: Mapping[Signal, float]) -> _PreconditionedAt:
    """The key of a preconditioner made at `pose` and `angles`
    (`DeviceState.preconditioned_at`): `z0_m`, the bytes of `down` (fp64) and a copy of the
    angles."""
    return (float(pose.z0_m), np.asarray(pose.down, dtype=np.float64).tobytes(), dict(angles))


def _same_place(preconditioned_at: _PreconditionedAt | None, pose: Pose,
                angles: Mapping[Signal, float]) -> bool:
    """True when `preconditioned_at` is the key of `pose` and `angles` (`_preconditioned_at`),
    bit for bit."""
    return (preconditioned_at is not None and preconditioned_at[0] == float(pose.z0_m)
            and preconditioned_at[1] == np.asarray(pose.down, dtype=np.float64).tobytes()
            and preconditioned_at[2] == dict(angles))


def _not_finite(values: ArrayLike) -> bool:
    return not bool(np.all(np.isfinite(np.asarray(values, dtype=np.float64))))


class DeviceEngine:
    """The march step of `layout` with `settings` on the CUDA device `device` (module
    docstring).

    Build: the device layout, the patch form, the solver with the group inverse of the reference
    speed `reference_speed_ms` (`solve.part_inverse`), the wake buffers of `wake_capacity` with
    the low speed `speed_low_ms` of the solve and their segment table
    (`segments.wake_segments`, in `_segments`; the state buffers have no table of their own),
    every work array (with `settings.free_wake_m` not None, the arrays of `free.free_wake` in
    `_free`; else `_free` is None; with `settings.tables` not None, the arrays of
    `drag.step_drag` in `_drag`; else `_drag` is None; with `settings.tables` and
    `settings.lift` not None, the lift tables of `lift.lift_tables` in `_lift` and the arrays
    of `lift.ring_lift_arrays` in `_ring_lift`; else `_lift` is None and `_ring_lift` is
    `lift.no_lift`; with part B, `StripLift.mode` `"coupled"`, also the arrays of
    `lift.coupling_arrays` in `_coupling`, else None; with `settings.free_surface` not
    `"none"`, the arrays of the image `surface.surface_arrays` in `_surface`, else None; with
    `"wave"`, the arrays of the wave part `surface.wave_arrays` in `_wave`, else None),
    the arrays of the sea `sea.sea_arrays` in `_sea` (each engine has them: a step with a sea
    needs no array made after the build),
    and the graph of one step and the sea graph of a step with a sea (both captured at the
    build, module docstring); for a captive case, the arrays of `captive.captive_arrays` (the
    solver with the steady inverse of a straight wake of `straight_wake_m`:
    `STRAIGHT_WAKE_SPANS` times `largest_span_m` in `Simulator.captive`) and three more graphs.
    `graph` False runs the same launches one by one with no graph (for the test of the
    capture).

    `settings.sea_moves_wake` False: `ValueError` (the seam of check P3 of sea plan B is of the
    reference engine only: the device moves the wake with the sea in each step with a sea).
    """

    def __init__(self, layout: Layout, settings: FlowSettings, speed_low_ms: float,
                 reference_speed_ms: float, device: Any, *, straight_wake_m: float,
                 graph: bool = True) -> None:
        if not settings.sea_moves_wake:
            raise ValueError(
                "DeviceEngine: sea_moves_wake=False is of the reference engine only (the seam "
                "of check P3); the device moves the wake with the sea (a fault of the code, "
                "not of the input)")
        self._layout = layout
        self._settings = settings
        self._device = device
        self._reference_speed = float(reference_speed_ms)
        dl = device_layout(layout, device)
        form = patch_form(layout, device)
        self._dl, self._form = dl, form
        self.capacity = wake_capacity(settings, speed_low_ms)
        self._solver = make_solver(part_inverse(layout, settings, reference_speed_ms), device)
        # The tables of the flow of the pods (pods design): None with no pod.
        self._pods: PodArrays | None = (None if settings.pods is None
                                        else pod_arrays(settings.pods, dl, device))
        self._inputs = step_inputs(
            dl, device, 0 if settings.pods is None else len(settings.pods.places))
        self._geometry = step_geometry(dl, device)
        self._patch = step_patch(dl, form, device)
        self._wake = wake_buffer(dl, self.capacity, device)
        self._segments = wake_segments(layout.strip_line, layout.strip_part, self.capacity,
                                       device)
        # The wake that the sums of a step read: the merged rows (`far_wake`), or the rows of the
        # step with `wake_merge` 0.
        self._merged: MergedWake | None = None
        self._read_wake = self._wake
        if settings.wake_merge > 0.0:
            self._merged = merged_wake(dl, self.capacity, device)
            self._read_wake = self._merged.rows
        self._scratch = wake_scratch(dl, self.capacity, device)
        rings = dl.rings
        self._matrix = wp.zeros((rings, rings), dtype=wp.float32, device=device)
        self._right = wp.zeros(rings, dtype=wp.float32, device=device)
        self._rate = wp.zeros(rings, dtype=wp.float32, device=device)
        self._loads = step_loads(dl, form, device)
        self._fault = wp.zeros(1, dtype=wp.int32, device=device)
        # The arrays of the free wake (design 19.31): none with `free_wake_m` None.
        self._free: FreeWake | None = None
        if settings.free_wake_m is not None:
            self._free = free_wake(layout, dl, self.capacity, device)
        # The arrays of the image of the calm-water plane (free-surface design 7): none with
        # `free_surface` "none".
        self._surface: SurfaceArrays | None = None
        # The cut at the plane (free-surface design 5.3): only with the image. `_step_dl` is the
        # layout that the launches read: the view with the laid-out rest arrays, or `dl`.
        self._cut: CutArrays | None = None
        self._step_dl = dl
        # The preconditioner in the solver now (plan ruling P8): that of a state, or None (the
        # one of the build).
        self._preconditioner: NDArray[np.float32] | None = None
        # The gate of the hold on a missed band (module docstring): only with the image. 1:
        # the graph holds a step out of the band; 0 (open): it does not.
        self._gate: wp.array | None = None
        self._gate_open = False
        if settings.free_surface != "none":
            self._gate = wp.ones(1, dtype=wp.int32, device=device)
            nodes = 0 if self._free is None else self._free.nodes
            self._surface = surface_arrays(dl, self._inputs, nodes, device)
            self._cut = cut_arrays(layout, dl, device)
            self._step_dl = cut_layout(dl, self._cut)
        # The arrays of the wave part (free-surface design 5.5): only with "wave" (the settings
        # refuse "wave" with no table).
        self._wave: WaveArrays | None = None
        if settings.free_surface == "wave" and settings.wave is not None:
            self._wave = wave_arrays(layout, settings.wave, device)
        # The arrays of the sea (sea design 6.4): made here, outside a capture, for each engine.
        # Only the sea graph reads them.
        self._sea = sea_arrays(dl, self.capacity, device)
        # The arrays of the section drag (design 19.36): none with `tables` None.
        self._drag: StepDrag | None = None
        self._wrench_values = dl.parts * 6
        self._strip_values = dl.strips * 3
        # The strip forces, then the strip moments (stage 3, Task 5), then the drag, then the
        # moments of the flaps, then the flags.
        self._flags = self._wrench_values + 2 * self._strip_values
        if settings.tables is not None:
            self._drag = step_drag(dl, settings.tables, device)
            self._flags += drag_values(dl)
        # The arrays of part A of the lift corrections (lift-corrections design 6.2): the
        # tables only with section tables and a lift record, as the reference step reads them;
        # else the arrays of a right side with no part A.
        self._lift: LiftTables | None = None
        # The work arrays of part B (lift-corrections design 6.3): only with `"coupled"`. Its
        # values in the packed output come after those of the drag.
        self._coupling: CouplingArrays | None = None
        self._coupling_offset = self._flags
        if settings.tables is not None and settings.lift is not None:
            self._lift = lift_tables(dl, settings.lift, device)
            self._ring_lift = ring_lift_arrays(dl, device)
            if settings.lift.mode == "coupled":
                self._coupling = coupling_arrays(
                    dl, settings.lift, device,
                    wet=None if self._cut is None else self._cut.strip_wet)
                self._flags += coupling_values(dl)
        else:
            self._ring_lift = no_lift(dl, self._geometry, device)
        # The flags of the parts and the strip fractions of the cut (design 5.3): only with the
        # image, after the values of part B.
        self._cut_offset: int | None = None
        if self._cut is not None:
            self._cut_offset = self._flags
            self._flags += cut_values(dl)
        # The dry set of a state whose next step makes each block (module docstring, trigger 3).
        self._make_all = read_only(np.full(layout.ring_part.shape[0], -1), np.int32)
        # The blocks of the preconditioner made again on the device (module docstring): only
        # with the cut; one value for each part in the packed output, after those of the
        # cut.
        self._blocks: BlockInverse | None = None
        self._blocks_offset = -1
        if self._cut is not None:
            self._blocks = make_block_inverse(layout.ring_part, len(layout.part_names), device)
            self._blocks_offset = self._flags
            self._flags += self._blocks.count
        # The counts of the wave part (design 5.5): two values, only with "wave".
        self._wave_offset = -1
        if self._wave is not None:
            self._wave_offset = self._flags
            self._flags += WAVE_VALUES
        # The arrays of the ventilated strips: only with section tables, a lift record and a
        # surface; their values before the moments of the flaps.
        self._air: AirArrays | None = None
        self._air_offset = -1
        if self._lift is not None and self._cut is not None:
            self._air = air_arrays(dl, self._coupling, self._cut.strip_wet, device)
            self._air_offset = self._flags
            self._flags += air_values(dl)
        self._flags += dl.flaps
        self._out = wp.zeros(self._flags + OUTPUT_VALUES, dtype=wp.float32, device=device)
        # The pinned host copy of `_out` (lever H2): the graph copies `_out` there.
        self._out_host = wp.zeros(self._out.shape[0], dtype=wp.float32, device="cpu",
                                  pinned=True)
        self._out_values = self._out_host.numpy()
        # What the wake phase found, for the host: the fault flag after it, and the count of the
        # free nodes put on the plane (design 5.7; only with the image and the free wake).
        self._wake_fault_host = wp.zeros(1, dtype=wp.int32, device="cpu", pinned=True)
        self._on_plane_host = wp.zeros(1, dtype=wp.int32, device="cpu", pinned=True)
        self._wake_fault_value = self._wake_fault_host.numpy()
        self._on_plane_value = self._on_plane_host.numpy()
        # The device passes this event when the loads of a step are on the host.
        self._loads_done = wp.Event(device)
        # The host copy of the fields (`start_fields`), made at its first use, and its number.
        self._fields_host: tuple[wp.array, ...] | None = None
        self._fields_copy = 0
        # The host copies of `slope_flow` and the stream that makes them, made at its first use.
        self._slopes_host: list[wp.array] | None = None
        self._slopes_stream: wp.Stream | None = None
        # The state whose last step ended with the early finish, until `_settle`.
        self._unsettled: DeviceState | None = None
        # The step that `start` began and `finish` did not end (one at a time).
        self._pending: DevicePending | None = None
        self._resident_arrays = self._new_arrays()
        self._resident: DeviceState | None = None
        self._patch_ring = np.asarray(layout.te_ring)[np.asarray(form.tables.tri_strip)]
        self._commit_size = max(self.capacity * dl.strips, rings, dl.strips, form.triangles, 1)
        self._captive = captive_arrays(layout, settings, straight_wake_m, dl, device,
                                       cut=self._cut is not None, wave=self._wave is not None)
        # The two graphs of a step, the loads and the wake (module docstring), or None.
        self._graph: tuple[Any, Any] | None = None
        # Those of a step with a sea: captured at the build, after the graphs with no sea
        # (plan C, ruling C9). The arrays of the sea exist and hold zeros, and the capture reads
        # no value of a sea step. Always None with `graph` False.
        self._sea_graph: tuple[Any, Any] | None = None
        # The graphs of a ventilated step, with no sea and with a sea: captured by `capture_air`,
        # else at the first such step (`_run_graph`).
        self._air_graphs: dict[bool, tuple[Any, Any]] = {}
        self._captive_graphs: tuple[Any, Any, Any, Any] | None = None
        if graph:
            self._graph = self._captured()
            self._sea_graph = self._captured(sea=True)
            graphs = []
            for launch in self._captive_launches():
                if launch is None:
                    graphs.append(None)
                    continue
                with wp.ScopedCapture(device=device) as capture:
                    launch()
                graphs.append(capture.graph)
            self._captive_graphs = (graphs[0], graphs[1], graphs[2], graphs[3])

    def _pod_wet(self, angles: Mapping[Signal, float], pose: Pose | None
                 ) -> NDArray[np.float64] | None:
        """The wet part of each pod at `angles` and `pose` (`StepInputs.pod_wet`)."""
        pods = self._settings.pods
        return None if pods is None else pods.wet(self._layout, angles, pose)

    # The state.

    def _new_arrays(self) -> _StateArrays:
        dl, device = self._dl, self._device
        return _StateArrays(
            wake=wake_buffer(dl, self.capacity, device),
            gamma=wp.zeros(dl.rings, dtype=wp.float32, device=device),
            lead=wp.zeros((dl.strips, 2), dtype=wp.vec3, device=device),
            corners=wp.clone(dl.corners),
            patch=wp.zeros((self._form.triangles, 4), dtype=wp.vec3, device=device),
            lift_incidence=wp.zeros(dl.strips, dtype=wp.float32, device=device),
            stall_delay=wp.zeros((dl.strips, 6), dtype=wp.float32, device=device),
        )

    def new_state(self, gamma: ArrayLike | None = None) -> DeviceState:
        """A new state: no step done, no wake row, the corners of the layout, and the
        circulation `gamma` (R,) (cast to fp32), or 0 with None. A circulation is the start
        state of plan ruling P7 (a march with the wave part: the circulation of the steady solve
        of step 1, `sim.engines.WarpEngine.prescribed`); the wake still starts from rest."""
        arrays = self._new_arrays()
        if gamma is not None:
            values = np.asarray(gamma, dtype=np.float32)
            if values.shape != (self._dl.rings,):
                raise ValueError(f"DeviceEngine.new_state: gamma has the shape {values.shape}, "
                                 f"not {(self._dl.rings,)}")
            arrays.gamma.assign(values)
        return DeviceState(self, arrays, 0, False, {}, None)

    def _current(self, state: DeviceState) -> _StateArrays:
        """The arrays that hold the values of `state` now."""
        return self._resident_arrays if self._resident is state else state._arrays

    def _load(self, state: DeviceState) -> None:
        """Make `state` the state of the graph: the values of the state that was there go back
        to its own arrays, and those of `state` go to the arrays of the graph."""
        if self._resident is state:
            return
        if self._resident is not None:
            self._resident_arrays.copy_into(self._resident._arrays)
        state._arrays.copy_into(self._resident_arrays)
        self._resident = state

    @property
    def pending(self) -> DevicePending | None:
        """The step that `start` began and `finish` did not end, or None."""
        return self._pending

    def _no_pending(self, method: str) -> None:
        """Raise `RuntimeError` when a step is pending (module docstring)."""
        if self._pending is not None:
            raise RuntimeError(
                f"DeviceEngine.{method}: a step is pending; give it to DeviceEngine.finish first "
                "(one pending step for each engine)")

    def _settle(self) -> None:
        """After an early finish: wait for the wake phase and put what it found into its state
        (module docstring)."""
        state = self._unsettled
        if state is None:
            return
        wp.synchronize_device(self._device)
        state.wake_fault = bool(self._wake_fault_value[0])
        state.on_plane = int(self._on_plane_value[0])
        self._unsettled = None

    def _settled(self, method: str) -> None:
        """`_no_pending`, then `_settle`: before a method that reads a state."""
        self._no_pending(method)
        self._settle()

    def copy_state(self, state: DeviceState) -> DeviceState:
        """A copy of `state` (`DeviceState.copy`)."""
        self._settled("copy_state")
        arrays = self._new_arrays()
        self._current(state).copy_into(arrays)
        made = DeviceState(self, arrays, state.steps_done, state.no_wake_said, state.last_angles,
                           state.last_poses, state.preconditioner, state.preconditioned_at,
                           state.preconditioner_dry)
        made.wake_fault, made.on_plane = state.wake_fault, state.on_plane
        return made

    def state_values(self, state: DeviceState) -> dict[str, NDArray[Any]]:
        """Host copies of the device arrays of `state` (for a check): the wake buffer (corners,
        circulation, radii, live rows), the circulation, the start corners, the ring corners and
        the patch triangles."""
        self._settled("state_values")
        return {name: array.numpy() for name, array in self._current(state).named()}

    def host_state(self, state: DeviceState) -> tuple[dict[str, NDArray[Any]], dict[str, Any]]:
        """`state` as host arrays and a plain record (a kept trim): the device
        arrays (`state_values`), the angles of the last valid step (`last_angles`, fp64, in the
        order of the record) and their poses (`pose_rotation`, `pose_position`), and with the
        image the preconditioner of the state (`preconditioner`, (R, R) fp32: 4 R^2 bytes,
        186624 for the MiniPOC; plan ruling P8) and the place where it was made
        (`DeviceState.preconditioned_at`: `preconditioned_at_z0_m` fp64 scalar,
        `preconditioned_at_down` (3,) fp64, `preconditioned_at_angles` fp64 in the order of the
        record) and the dry set at which it was made (`preconditioner_dry` (R,) int32), so that
        a state read back steps to the same bits and gives the same health; the record
        `steps_done`, `no_wake_said`, the names of the angles, a flag for poses of None, one for
        a preconditioner of None, one for a `preconditioned_at` of None and the names of its
        angles, and one for a `preconditioner_dry` of None. It reads the device; it does not
        change `state` and adds no operation to a step."""
        self._settled("host_state")
        if state.wake_fault:
            raise RuntimeError("DeviceEngine.host_state: the last step of this state has a fault "
                               "of the wake; it has no host form")
        arrays = self.state_values(state)
        signals = list(state.last_angles)
        arrays["last_angles"] = np.array([float(state.last_angles[s]) for s in signals],
                                         dtype=np.float64)
        if state.last_poses is not None:
            arrays["pose_rotation"] = np.array(state.last_poses[0], dtype=np.float64)
            arrays["pose_position"] = np.array(state.last_poses[1], dtype=np.float64)
        if state.preconditioner is not None:
            arrays["preconditioner"] = np.array(state.preconditioner, dtype=np.float32)
        if state.preconditioner_dry is not None:
            arrays["preconditioner_dry"] = np.array(state.preconditioner_dry, dtype=np.int32)
        record = {"steps_done": int(state.steps_done), "no_wake_said": bool(state.no_wake_said),
                  "last_angles": [str(s) for s in signals],
                  "last_poses": state.last_poses is not None,
                  "preconditioner": state.preconditioner is not None,
                  "preconditioned_at": state.preconditioned_at is not None,
                  "preconditioner_dry": state.preconditioner_dry is not None}
        if state.preconditioned_at is not None:
            z0_m, down, made_angles = state.preconditioned_at
            arrays["preconditioned_at_z0_m"] = np.array(z0_m, dtype=np.float64)
            arrays["preconditioned_at_down"] = np.frombuffer(down, dtype=np.float64).copy()
            names = list(made_angles)
            arrays["preconditioned_at_angles"] = np.array([float(made_angles[s]) for s in names],
                                                dtype=np.float64)
            record["preconditioned_at_angles"] = [str(s) for s in names]
        return arrays, record

    def state_from_host(self, arrays: Mapping[str, NDArray[Any]], record: Mapping[str, Any]
                        ) -> DeviceState:
        """A new state of this engine from the arrays and the record of `host_state`, with the
        same bits: new device arrays get the host values (`wp.array.assign`). Each name of an
        angle is a joint or flap signal of the layout. The poses and the preconditioner are
        read-only copies. A record with no flag `preconditioner` (a state kept before stage 5
        plan task 5) gives a state with no preconditioner: its next step makes it, as for a new
        state. A record with no flag `preconditioned_at` (a state kept before stage 5 decisions,
        task 1) gives `preconditioned_at` None, and so a dry set of None (below): its next step
        makes each block again on the device (trigger 1), so its loads can differ in the last
        bits from those of the state it came from, and a step at the place of its
        preconditioner can run again where that state does not. A record with no flag
        `preconditioner_dry` (a
        state kept before the device makes the blocks again) and with a preconditioner and its
        `preconditioned_at` gives the dry set of the host cut at that place (`reference.cut`),
        as the first step of a state takes it; with no `preconditioned_at` it gives None, so the
        next step makes each block again on the device.

        A host form with no `lift_incidence` (a state kept before part B of the lift
        corrections) is refused (`MissingKeys`, with the name), as
        `FlowState.from_host_form`: its correction is not known. One with no `stall_delay` (kept
        before the stall delay) starts with a steady section, as there."""
        if "lift_incidence" not in arrays:
            raise MissingKeys(
                "DeviceEngine.state_from_host: saved state has no lift_incidence (a state kept "
                "before part B of the lift corrections); make the state again",
                data={"keys": ["lift_incidence"]},
            )
        new = self._new_arrays()
        for name, target in new.named():
            if name == "stall_delay" and name not in arrays:
                continue  # zeros: a steady section
            target.assign(np.asarray(arrays[name]))
        lay = self._layout
        by_name = {str(s): s for s in (*lay.joint_signals, *lay.flap_signals)}
        angles = {by_name[str(name)]: float(value)
                  for name, value in zip(record["last_angles"], arrays["last_angles"],
                                         strict=True)}
        poses: Poses | None = None
        if record["last_poses"]:
            poses = (read_only(arrays["pose_rotation"], np.float64),
                     read_only(arrays["pose_position"], np.float64))
        preconditioner: NDArray[np.float32] | None = None
        if record.get("preconditioner", False):
            preconditioner = read_only(np.array(arrays["preconditioner"], dtype=np.float32),
                                       np.float32)
        preconditioned_at: _PreconditionedAt | None = None
        if record.get("preconditioned_at", False):
            made_angles = {by_name[str(name)]: float(value)
                           for name, value in zip(record["preconditioned_at_angles"],
                                                  arrays["preconditioned_at_angles"], strict=True)}
            preconditioned_at = (float(arrays["preconditioned_at_z0_m"]),
                       np.asarray(arrays["preconditioned_at_down"], dtype=np.float64).tobytes(),
                       made_angles)
        preconditioner_dry: NDArray[np.int32] | None = None
        if record.get("preconditioner_dry", False):
            preconditioner_dry = read_only(np.array(arrays["preconditioner_dry"],
                                                    dtype=np.int32), np.int32)
        elif preconditioner is not None and preconditioned_at is not None:
            z0_m, down, made_angles = preconditioned_at
            preconditioner_dry = self._host_dry(
                made_angles, Pose(z0_m, np.frombuffer(down, dtype=np.float64).copy()))
        return DeviceState(self, new, int(record["steps_done"]), bool(record["no_wake_said"]),
                           angles, poses, preconditioner, preconditioned_at, preconditioner_dry)

    # The step.

    def _launch(self, sea: bool = False, air: bool = False) -> None:
        """The launches of one march step: the loads, then the wake (module docstring)."""
        self._launch_loads(sea, air)
        self._launch_wake(air)

    def _captured(self, sea: bool = False, air: bool = False) -> tuple[Any, Any]:
        """The two graphs of a step: `_launch_loads` and `_launch_wake`."""
        with wp.ScopedCapture(device=self._device) as loads:
            self._launch_loads(sea, air)
        with wp.ScopedCapture(device=self._device) as wake:
            self._launch_wake(air)
        return loads.graph, wake.graph

    def _launch_loads(self, sea: bool, air: bool) -> None:
        """The launches of the first graph (module docstring), with the state arrays of the
        graph. `sea` True: the launches of a step with a sea (the sea graph); False: the
        launches with no sea. `air` True: those of a ventilated step (`ventilation`)."""
        dl, form, device, settings = self._step_dl, self._form, self._device, self._settings
        inputs, geometry, patch, wake = self._inputs, self._geometry, self._patch, self._wake
        state, solver, loads = self._resident_arrays, self._solver, self._loads
        image, cut, wave = self._surface, self._cut, self._wave
        water, pods = self._sea if sea else None, self._pods
        if cut is not None and self._cut_offset is not None:
            launch_cut(cut, self._out, self._cut_offset, device)
        launch_geometry(dl, inputs, geometry, device)
        if water is not None:
            # Before each launch that reads an onset, and before `launch_wake` moves the wake
            # of the state (module docstring).
            launch_sea_step(water, dl, inputs, geometry, state.wake, state.lead, device,
                            pods=None if pods is None else (pods.pod_points, pods.sea))
        if image is not None:
            launch_mirror(dl, geometry, image, device)
        launch_patch(dl, form, geometry, settings.wake_core, patch, device)
        launch_wake(dl, inputs, geometry, patch.lead, state.lead, state.gamma, state.wake, wake,
                    settings.wake_length_m, settings.wake_core, self._scratch, device, sea=water)
        launch_matrix(dl, geometry, self._matrix, device)
        launch_patch_columns(dl, form, geometry, patch, self._matrix, device)
        if image is not None:
            launch_image_matrix(dl, geometry, image, self._matrix, device)
            launch_patch_columns(dl, form, geometry, patch, self._matrix, device, image=image)
        if pods is not None:
            launch_pod_matrix(pods, inputs, geometry, self._matrix, device)
        if cut is not None:
            launch_dry_matrix(cut, self._matrix, device)
            if self._blocks is not None:
                # The matrix of the step is complete here: before part A, the right side and
                # the solve (module docstring).
                launch_block_inverse(self._blocks, self._matrix, cut.dry, solver.preconditioner,
                                     self._out, self._blocks_offset, device)
        if self._lift is not None:
            launch_lift_factors(dl, inputs, geometry, self._lift, self._ring_lift, device,
                                sea=water)
        segs, read_wake = self._segments, self._read_wake
        if self._merged is not None:
            launch_merged(self._merged, wake, geometry.te_nodes, settings.wake_merge, device)
        launch_right_side(dl, geometry, self._ring_lift, read_wake, segs, self._right,
                          self._scratch, device, image=image, pods=pods)
        if pods is not None:
            launch_pod_right(pods, inputs, geometry, self._right, device, sea=sea)
        if wave is not None and cut is not None and image is not None:
            launch_wave_right(wave, geometry, cut, image, state.gamma, self._right, device)
        coupling, lift_dev = self._coupling, self._lift
        vent = self._air if air else None
        if vent is not None:
            launch_air_start(dl, state.lift_incidence, self._ring_lift, vent, self._right,
                             device)
        elif coupling is not None:
            launch_coupling_start(dl, state.lift_incidence, self._ring_lift, coupling,
                                  self._right, device)
        self._solve(state.gamma)
        if coupling is not None and lift_dev is not None:
            launch_delay(dl, inputs, lift_dev, solver.x, self._ring_lift, coupling,
                         state.stall_delay, device)
        if vent is not None and lift_dev is not None:
            for _ in range(AIR_PASSES):
                launch_air_pass(dl, inputs, lift_dev, solver.x, self._ring_lift, coupling, vent,
                                self._right, device, apply=True)
                self._solve(solver.x)
            launch_air_pass(dl, inputs, lift_dev, solver.x, self._ring_lift, coupling, vent,
                            self._right, device, apply=False)
        elif coupling is not None and lift_dev is not None:
            for _ in range(coupling.passes):
                launch_coupling_pass(dl, inputs, lift_dev, solver.x, self._ring_lift, coupling,
                                     self._right, device, apply=True,
                                     delayed=True)
                self._solve(solver.x)
            launch_coupling_pass(dl, inputs, lift_dev, solver.x, self._ring_lift, coupling,
                                 self._right, device, apply=False, delayed=True)
        wp.launch(circulation_rate, dim=dl.rings, device=device,
                  inputs=[solver.x, state.gamma, inputs.scalars], outputs=[self._rate])
        launch_loads(dl, form, geometry, read_wake, segs, patch, solver.x, self._rate,
                     settings.density_kgm3, settings.wake_core, loads, device, image=image,
                     wave=None if wave is None or cut is None else (wave, cut),
                     pods=None if pods is None else (pods, inputs))
        if wave is not None:
            launch_wave_counts(wave, self._out, self._wave_offset, device)
        launch_flap_moments(dl, inputs, geometry, loads, device)
        wp.launch(find_fault, dim=1, device=device,
                  inputs=[solver.x, loads.strip_force, loads.part_wrench], outputs=[self._fault])
        if self._drag is not None:
            launch_drag(dl, inputs, solver.x, settings.density_kgm3, loads.tables, self._drag,
                        self._fault, self._out, self._wrench_values + 2 * self._strip_values,
                        device, sea=water, given=None if coupling is None else coupling.cd)
        if self._gate is not None:
            # After the last launch of this graph that writes the fault flag (module docstring).
            wp.launch(hold_on_band, dim=1, device=device,
                      inputs=[solver.residual, self._gate, RESIDUAL_BAND], outputs=[self._fault])
        if coupling is not None:
            launch_coupling_out(dl, coupling, self._out, self._coupling_offset, device)
        if vent is not None:
            launch_air_out(dl, vent, self._out, self._air_offset, device)
        wp.launch(pack, dim=self._out.shape[0], device=device,
                  inputs=[loads.part_wrench, loads.strip_force, loads.strip_moment,
                          loads.flap_moment, solver.residual, self._fault, wake.flags,
                          patch.sign_flag, self._flags],
                  outputs=[self._out])
        wp.copy(self._out_host, self._out)

    def _launch_wake(self, air: bool) -> None:
        """The launches of the second graph (module docstring): the free wake and the commit. `air`
        as in `_launch_loads`. A step with a fault runs them too: the commit then writes nothing."""
        dl, form, device, settings = self._step_dl, self._form, self._device, self._settings
        inputs, geometry, patch, wake = self._inputs, self._geometry, self._patch, self._wake
        state, solver, segs, image = (self._resident_arrays, self._solver, self._segments,
                                      self._surface)
        lead = patch.lead
        free = self._free
        if free is not None and settings.free_wake_m is not None:
            # The free wake moves the work rows in place and writes the start corners into
            # `free.lead`. `launch_wake` copied `patch.lead` into corners 0 and 1 of row 0, so
            # node (0, l) and lead node l have the same bits.
            launch_free(dl, form, free, inputs, geometry, patch, wake, self._read_wake, segs,
                        solver.x, settings.free_wake_m, settings.wake_core, device, image=image)
            launch_wake_fault(free, wake, self._fault, device)
            lead = free.lead
            if image is not None:
                wp.copy(self._on_plane_host, image.on_plane)
        wp.copy(self._wake_fault_host, self._fault)
        summed = self._air if air else self._coupling
        if summed is not None:
            wp.launch(commit_incidence, dim=dl.strips, device=device,
                      inputs=[self._fault, summed.incidence], outputs=[state.lift_incidence])
        if self._coupling is not None:
            wp.launch(commit_delay, dim=(dl.strips, 6), device=device,
                      inputs=[self._fault, self._coupling.delay], outputs=[state.stall_delay])
        wp.launch(commit, dim=self._commit_size, device=device,
                  inputs=[self._fault, wake.corners, wake.gamma, wake.core, wake.live, solver.x,
                          lead, geometry.corners, patch.corners],
                  outputs=[state.wake.corners, state.wake.gamma, state.wake.core,
                           state.wake.live, state.gamma, state.lead, state.corners,
                           state.patch])

    def _solve(self, start: wp.array) -> None:
        """`solve.launch_solve` of the march step from `start`; with the cut, the right side is 0
        at each dry ring before it and the circulation is 0 there after it."""
        solver, cut, device = self._solver, self._cut, self._device
        if cut is not None:
            launch_dry(cut, self._right, device)
        launch_solve(solver, self._matrix, self._right, start, device)
        if cut is not None:
            launch_dry(cut, solver.x, device)

    def _surface_values(self, pose: Pose | None, owner: str) -> NDArray[np.float64] | None:
        """The input values of `pose` with the image (`surface.surface_values`), or None with
        `free_surface` "none" (the pose is not read). With the image and no pose, `ValueError`
        (a fault of the code, as `reference.step.step`)."""
        if self._surface is None:
            return None
        if pose is None:
            raise ValueError(
                f"{owner}: free_surface={self._settings.free_surface!r} needs the pose of the "
                "step; the caller gave none (a fault of the code, not of the input)")
        return surface_values(pose)

    def start(self, state: DeviceState, nu: NDArray[np.float64], angles: Mapping[Signal, float],
              gust: Gust | None = None, shift_m: NDArray[np.float64] | None = None, *,
              pose: Pose | None = None, sea: SeaStep | None = None,
              air: AirInput | None = None) -> DevicePending:
        """The first half of a march step of `state` at the time `state.steps_done * dt_s`:
        `nu` (6,), the joint and flap angles `angles` (a missing angle is 0), the gust `gust`
        with the body origin at `shift_m` (3,) in the water axes (None: at the origin). It writes
        the inputs and launches the graph, and does not wait for the device. Give the result to
        `finish`.

        A value of `nu` or of `angles` that is not finite writes no input and makes no launch:
        the result holds the fault, and `finish` gives it. A step that is pending (a `start`
        with no `finish`) gives `RuntimeError`: the graph can still read the pinned inputs.

        `pose`: the pose of the plane of the step (module docstring); needed with the image
        (else `ValueError`). With no sea it is the pose against calm water, and with `"none"`
        it is not read. With a sea it must be the plane of the sea step `sea.plane`, for each
        `free_surface` value (also `"none"`; see `sea` below). With the image, the first step
        of a state with no preconditioner makes it and its dry set at this pose (plan ruling
        P8); the state keeps them when `finish` gives a step with no fault. With the image the
        graph holds a step whose solve misses the band, except when the preconditioner was made
        at this pose and these angles (module docstring).

        `sea`: the sea of the step (module docstring), or None. Its rows in the frame
        `sea.frame` go into the pinned table of the sea, its plane `sea.plane` into the pose slot
        of the inputs (for each `free_surface` value), and the step runs the sea graph. The time
        of the sea is `sea.frame.time_s`. Faults of the code (`ValueError`, each before an
        array of the engine is written; the state and the pending step do not change): a gust
        and a sea in one step (as `reference.step.step`); a `pose` that is given with a sea and
        is not the plane `sea.plane` (the four values of the pose slot differ; as
        `reference.step.step`); a sea with more rows than `sea_step.SEA_ROWS`.

        `air`: the ventilated strips (`ventilation`), or None. It needs section tables, a lift
        record and a surface (else `ValueError`, as `reference.step.step`)."""
        self._no_pending("start")
        if air is not None and self._air is None:
            raise ValueError("DeviceEngine.start: ventilated strips need section tables, a lift "
                             "record and a pose (a fault of the code, not of the input)")
        if gust is not None and sea is not None:
            raise ValueError(
                "DeviceEngine.start: the step has a gust and a sea; the case refuses them in "
                "one run (a fault of the code, not of the input)")
        surface = self._surface_values(pose, "DeviceEngine.start")
        if sea is not None:
            # The plane of the decay depth of the sea (sea design 5.3), also with "none", where
            # the slot is zeros with no sea and no kernel of that graph reads it.
            plane = surface_values(sea.plane)
            if pose is not None and not np.array_equal(surface_values(pose), plane):
                # The image kernels read the slot; the cut, the preconditioner, the gate and
                # the wave frame read `pose`: two planes give a wrong step with no line.
                raise ValueError(
                    "DeviceEngine.start: the pose of the step and the plane of the sea step "
                    f"(SeaStep.plane) are not the same plane: {surface_values(pose).tolist()} "
                    f"and {plane.tolist()} (z0_m, down; a fault of the code, not of the input)")
            surface = plane
            # First of all writes: `write_rows` raises on a table above `SEA_ROWS` before it
            # writes, so the fault leaves each array of the engine as it was. No launch reads
            # the pinned rows here (`_no_pending` above).
            write_rows(self._sea, rows(sea.sea, sea.frame))
        time_s = state.steps_done * self._settings.dt_s
        values = np.asarray(nu, dtype=np.float64)
        fault = None
        if _not_finite(values):
            fault = DeviceStepFault(time_s, (not_a_number_line("nu"),))
        elif _not_finite([float(v) for v in angles.values()]):
            fault = DeviceStepFault(time_s, (not_a_number_line("angles"),))
        if fault is not None:
            pending = DevicePending(state, time_s, False, {}, None, fault)
        else:
            poses = write_inputs(self._inputs, self._layout, values, angles, state.last_angles,
                                 self._settings, time_s, state.steps_done == 0, gust=gust,
                                 shift_m=shift_m, last_poses=state.last_poses, surface=surface,
                                 pod_wet=self._pod_wet(angles, pose))
            wave_low, made, preconditioned_at, made_dry = None, None, None, None
            if pose is not None and self._cut is not None:
                write_cut_plane(self._cut, poses[0], poses[1], pose)
                made, made_dry = self._precondition(state, angles, pose)
                if made is not None:
                    preconditioned_at = _preconditioned_at(pose, angles)
                self._open_gate(made is not None
                                or _same_place(state.preconditioned_at, pose, angles))
                if self._wave is not None:
                    wave_low = write_wave_frame(self._wave, pose, values)
            self._settle()
            if state.wake_fault:
                # The step before took its loads early, and its wake is not finite.
                pending = DevicePending(state, time_s, False, {}, None, DeviceStepFault(
                    time_s, (not_a_number_line(FAULTS[WAKE_FAULT - 1]),)))
                self._pending = pending
                return pending
            try:
                self._load(state)
                if air is not None and self._air is not None:
                    write_air(self._air, air)
                self._run_graph(sea is not None, air is not None)
            except BaseException:
                # The graph may have made blocks: forget the preconditioner on the device.
                self._preconditioner = None
                raise
            pending = DevicePending(state, time_s, bool(values.reshape(6)[0] > 0.0),
                                    dict(angles), poses, None, wave_low, made, preconditioned_at,
                                    None if self._cut is None else pose, sea=sea is not None,
                                    preconditioner_dry=made_dry, air=air is not None)
        self._pending = pending
        return pending

    def finish(self, pending: DevicePending, *, wake: bool = True
               ) -> DeviceStepOutput | DeviceStepFault:
        """The second half of the step `pending` of `start`: wait for the device, read the
        output and give it. A circulation, a load or (with the free wake) a moved wake node
        that is not finite gives `DeviceStepFault` (the device state is not written). A step
        that is done writes the state (the device arrays in the graph; on the host
        `steps_done + 1`, the angles, the mark "no wake, said once") and gives
        `DeviceStepOutput`. A step that is not the pending step of this engine (no `start`, or a
        step that `finish` gave already) gives `RuntimeError`. With the image, a step that the
        graph held (its solve missed the band) runs again here, and the device makes each block
        of the preconditioner again from the matrix of the step (`_run_again`, module
        docstring). When the device made a block (in either run) and the step has no fault, the
        state gets the preconditioner and the dry set of the device, made at the pose and the
        angles of the step. With a fault the state does not change. On an exception after the
        graph ran, the engine forgets which preconditioner the device holds, and raises.

        `wake` False: the early finish (module docstring). It waits for the loads and not for the
        wake phase, and what that phase finds comes with the next step of the state."""
        if self._pending is None or pending is not self._pending:
            raise RuntimeError(
                "DeviceEngine.finish: this step is not pending on this engine (no start, or a "
                "step that finish gave already)")
        self._pending = None
        if pending.fault is not None:
            return pending.fault
        try:
            return self._end(pending, wake)
        except BaseException:
            # The step did not end with the read-back into its state: the device can hold blocks
            # and a dry set that are not those of a state (rule 3 of the design, also for an
            # exception). The next `start` puts those of its state on the device.
            self._preconditioner = None
            raise

    def _end(self, pending: DevicePending, wake: bool) -> DeviceStepOutput | DeviceStepFault:
        """The body of `finish` for a step whose graph ran (`finish` docstring)."""
        settings, state, time_s = self._settings, pending.state, pending.time_s
        # The copy to the pinned host array does not wait for the host: wait here. Then
        # `astype` makes a new array.
        self._wait(wake)
        out = self._out_values.astype(np.float64)
        preconditioner, preconditioned_at = pending.preconditioner, pending.preconditioned_at
        preconditioner_dry = pending.preconditioner_dry
        # The count of the first run, before a second run writes the packed output again.
        blocks_made = self._blocks_made(out)
        rebuilt = int(out[self._flags + FAULT]) == HOLD
        if rebuilt:
            self._run_again(pending, wake)
            out = self._out_values.astype(np.float64)
            blocks_made += self._blocks_made(out)
        after = out[self._flags:]
        residual = float(after[RESIDUAL])
        fault = int(after[FAULT])
        if fault == HOLD:
            raise RuntimeError("DeviceEngine.finish: the second run of a step held again (a "
                               "fault of the code: the gate is open in that run)")
        # The count of the last step, when that one ended early, and with `wake` that of this one.
        on_plane, state.on_plane = state.on_plane, 0
        if wake:
            fault = fault or int(self._wake_fault_value[0])
            on_plane = max(on_plane, int(self._on_plane_value[0]))
        no_wake = bool(after[NO_WAKE])
        lift_incidence, lift_residual, lift_stall = self._unpack_coupling(out)
        air_margin = None
        if pending.air:
            lift_incidence, air_margin = (
                read_only(row, np.float64) for row in
                out[self._air_offset: self._air_offset + air_values(self._dl)].reshape(2, -1))
        cut_lines, strip_wet = self._unpack_cut(out, self._cut_offset)
        health = step_health(
            settings, self.capacity, forward=pending.forward, no_wake=no_wake,
            no_wake_said=state.no_wake_said, wake_full=bool(after[WAKE_FULL]),
            sign_flag=bool(after[SIGN_FLAG]), residual=residual, fault=fault,
            lift_residual=lift_residual, on_plane=on_plane, cut_lines=cut_lines,
            wave_lines=self._wave_lines(out, self._wave_offset, pending.wave_low),
            rebuilt=rebuilt)
        if fault:
            if blocks_made:
                # The device holds blocks that are not of a state: the next `start` puts the
                # preconditioner and the dry set of its state on the device.
                self._preconditioner = None
            return DeviceStepFault(time_s, health)
        state.steps_done += 1
        if not wake:
            self._unsettled = state
        if blocks_made and self._blocks is not None and pending.pose is not None:
            # The device made blocks of this step: the state gets the preconditioner and the dry
            # set of the device (a read of 4 R^2 + 4 R bytes, only on such a step).
            preconditioner = read_only(self._solver.preconditioner.numpy(), np.float32)
            preconditioner_dry = read_only(self._blocks.made_dry.numpy(), np.int32)
            preconditioned_at = _preconditioned_at(pending.pose, pending.angles)
            self._preconditioner = preconditioner
        if preconditioner is not None:
            state.preconditioner = preconditioner
            state.preconditioned_at = preconditioned_at
            state.preconditioner_dry = preconditioner_dry
        elif self._blocks is not None and residual > EARLY_BAND:
            state.preconditioner_dry = self._make_all
        state.no_wake_said = state.no_wake_said or no_wake
        state.last_angles = pending.angles
        state.last_poses = pending.poses
        dl = self._dl
        drag, drag_moment = self._unpack_drag(out)
        wrench, strips = self._wrench_values, self._strip_values
        return DeviceStepOutput(
            time_s=time_s,
            part_wrench=read_only(out[:wrench].reshape(dl.parts, 6), np.float64),
            strip_force_n=read_only(out[wrench: wrench + strips].reshape(dl.strips, 3),
                                    np.float64),
            residual=residual,
            health_lines=health,
            drag=drag,
            strip_moment_nm=read_only(
                out[wrench + strips: wrench + 2 * strips].reshape(dl.strips, 3), np.float64),
            strip_drag_moment_nm=drag_moment,
            flap_moment_nm=read_only(out[self._flags - dl.flaps: self._flags], np.float64),
            lift_incidence=lift_incidence,
            lift_residual=lift_residual,
            lift_stall=lift_stall,
            strip_wet=strip_wet,
            blocks_made=blocks_made,
            air_margin=air_margin,
        )

    def _blocks_made(self, out: NDArray[np.float64]) -> int:
        """The count of the blocks that the device made again in the run of the packed
        output `out` (1.0 made, 2.0 made as the identity; `precond.launch_block_inverse`), or 0
        with no cut."""
        if self._blocks is None:
            return 0
        values = out[self._blocks_offset: self._blocks_offset + self._blocks.count]
        return int(np.count_nonzero(values > 0.5))

    def _host_dry(self, angles: Mapping[Signal, float], pose: Pose) -> NDArray[np.int32]:
        """The dry set (R,) int32 of the host cut (`reference.cut.cut`) at `angles` and `pose`:
        the cut of `solve.part_inverse` there."""
        made = host_cut(self._layout, self._layout.geometry(angles), pose)
        return read_only(np.asarray(made.dry, dtype=np.int32), np.int32)

    def _precondition(self, state: DeviceState, angles: Mapping[Signal, float], pose: Pose
                      ) -> tuple[NDArray[np.float32] | None, NDArray[np.int32] | None]:
        """Plan ruling P8 (module docstring): for a state with no preconditioner, make
        `solve.part_inverse` at `angles` and `pose` (on the host, fp64, cast to fp32; a block
        that cannot be inverted is the identity) and the dry set of the host cut there
        (`_host_dry`), and give them: `finish` keeps them in the state only after a step with
        no fault (a step with a fault changes nothing of the state; the next step makes them
        again). The solver gets the preconditioner of the step, and the block arrays its dry set
        (-1 for each ring when the state has none), when the device holds another one (a copy to
        the device before the launch of the graph, which reads the same arrays). This is the
        only place that puts the preconditioner of a state on the device. `(None, None)` when
        the state has its preconditioner."""
        made, made_dry = None, None
        wanted, wanted_dry = state.preconditioner, state.preconditioner_dry
        if wanted is None:
            inverse = part_inverse(self._layout, self._settings, self._reference_speed,
                                    angles=angles, pose=pose)
            made = wanted = read_only(inverse.astype(np.float32), np.float32)
            made_dry = wanted_dry = self._host_dry(angles, pose)
        if self._preconditioner is not wanted:
            self._solver.preconditioner.assign(wanted)
            if self._blocks is not None:
                if wanted_dry is None:
                    self._blocks.made_dry.fill_(-1)
                else:
                    self._blocks.made_dry.assign(wanted_dry)
            self._preconditioner = wanted
        elif wanted_dry is self._make_all and self._blocks is not None:
            self._blocks.made_dry.fill_(-1)
        return made, made_dry

    def _open_gate(self, open_: bool) -> None:
        """Open (True) or close the hold of the graph on a missed band (module docstring). A copy
        to the device only when the value changes, so a march with no rebuild makes none."""
        if self._gate is not None and open_ != self._gate_open:
            self._gate.assign(np.array([0 if open_ else 1], dtype=np.int32))
            self._gate_open = open_

    def _run_graph(self, sea: bool = False, air: bool = False) -> None:
        """Launch the two graphs of the step, with the event of the loads between them (or the
        same launches one by one with no graph). `sea` True: the graphs with a sea (captured at
        the build, as those with no sea). `air` True: those of a ventilated step, captured here
        when `capture_air` did not."""
        stream = wp.get_stream(self._device)
        graphs = self._sea_graph if sea else self._graph
        if graphs is None:
            self._launch_loads(sea, air)
            stream.record_event(self._loads_done)
            self._launch_wake(air)
            return
        if air:
            self._capture_air(sea)
            graphs = self._air_graphs[sea]
        loads, wake = graphs
        wp.capture_launch(loads)
        stream.record_event(self._loads_done)
        wp.capture_launch(wake)

    def _wait(self, wake: bool) -> None:
        """Wait for the two graphs of the step, or with `wake` False for the first one."""
        if wake:
            wp.synchronize_device(self._device)
        else:
            wp.synchronize_event(self._loads_done)

    def _capture_air(self, sea: bool) -> None:
        if sea not in self._air_graphs:
            self._air_graphs[sea] = self._captured(sea, air=True)

    def capture_air(self) -> None:
        """Capture the graphs of a ventilated step, with no sea and with a sea, and compile their
        kernels (1.5 s with an empty kernel cache). A flight with ventilation calls it at the build,
        so the first start does not stop a real-time run. Nothing to do with no graph."""
        if self._graph is not None and self._air is not None:
            for sea in (False, True):
                self._capture_air(sea)

    def _run_again(self, pending: DevicePending, wake: bool) -> None:
        """The step `pending` that the graph held (module docstring): set the force flag (the
        device makes each block of the preconditioner again from the matrix of the step), open
        the gate, run the graph again on the same state and inputs, wait for the device, and
        clear the flag (also on an exception). `finish` reads the new preconditioner back and
        keeps it in the state only after a step with no fault."""
        blocks = self._blocks
        if pending.pose is None or blocks is None:
            raise RuntimeError("DeviceEngine.finish: a held step has no pose (a fault of the "
                               "code: only a step with the image can hold)")
        try:
            blocks.force.fill_(1)
            self._open_gate(True)
            self._run_graph(pending.sea, pending.air)
            self._wait(wake)
        finally:
            # Also when the second run raises: a later step must not make each block again.
            blocks.force.fill_(0)

    def _wave_lines(self, out: NDArray[np.float64], offset: int, low: HealthLine | None
                    ) -> tuple[HealthLine, ...]:
        """The health lines of the wave part of a packed output `out` from `out[offset]`
        (`surface.wave_health`) with the line of the low speed `low`, or `()` with no wave
        part."""
        if self._wave is None or offset < 0:
            return ()
        return wave_health(out[offset: offset + WAVE_VALUES], low)

    def _unpack_cut(self, out: NDArray[np.float64], offset: int | None
                    ) -> tuple[tuple[HealthLine, ...], NDArray[np.float64] | None]:
        """The health lines of the cut and the strip fractions (S,) of a packed output `out`
        from `out[offset]` (`surface.cut_values`), or `((), None)` with no cut."""
        cut = self._cut
        if cut is None or offset is None:
            return (), None
        parts, strips = self._dl.parts, self._dl.strips
        lines = cut_health(cut, out[offset: offset + parts])
        return lines, read_only(out[offset + parts: offset + parts + strips], np.float64)

    def step(self, state: DeviceState, nu: NDArray[np.float64], angles: Mapping[Signal, float],
             gust: Gust | None = None, shift_m: NDArray[np.float64] | None = None, *,
             pose: Pose | None = None, sea: SeaStep | None = None
             ) -> DeviceStepOutput | DeviceStepFault:
        """One march step:
        `finish(start(state, nu, angles, gust, shift_m, pose=pose, sea=sea))`."""
        return self.finish(self.start(state, nu, angles, gust, shift_m, pose=pose, sea=sea))

    def _unpack_drag(self, out: NDArray[np.float64]
                     ) -> tuple[StripDrag | None, NDArray[np.float64] | None]:
        """The section drag of a packed output `out` (of a step or of a captive case) and the
        moments of the section drag of the strips, or `(None, None)` with no tables."""
        if self._drag is None:
            return None, None
        dl = self._dl
        start = self._wrench_values + 2 * self._strip_values
        return unpack_drag(out[start: start + drag_values(dl)], dl.strips, dl.parts)

    def _unpack_coupling(self, out: NDArray[np.float64], offset: int | None = None
                         ) -> tuple[NDArray[np.float64] | None, float, StripStall | None]:
        """`D` (S,), the residual and the stall test of part B in a packed output `out` (of a
        step, or of a captive case from `offset`; `lift.coupling_values`), or
        `(None, 0.0, None)` with no part B."""
        if self._coupling is None:
            return None, 0.0, None
        start = self._coupling_offset if offset is None else offset
        strips = self._dl.strips
        blocks = [out[start + k * strips: start + (k + 1) * strips] for k in range(5)]
        stall = StripStall(read_only(blocks[1], np.float64), read_only(blocks[2], np.float64),
                           read_only(blocks[3], np.float64), read_only(blocks[4] != 0.0, np.bool_))
        return read_only(blocks[0], np.float64), float(out[start + 5 * strips]), stall

    def fields(self, state: DeviceState) -> DeviceFields:
        """The fields of the last valid step of `state` (`DeviceFields`), host fp64."""
        self._settled("fields")
        return self.start_fields(state)()

    def start_fields(self, state: DeviceState) -> Callable[[], DeviceFields]:
        """Begin a copy of the fields of the last valid step of `state` to the host, after the work
        that the device has in its queue (also the wake phase after an early finish). It does not
        wait. The result, called, waits for the copy and gives the fields. A step can start between
        the two. The engine has one host copy: after a later `start_fields` (or `fields`) a result
        of before gives `RuntimeError`."""
        self._no_pending("start_fields")
        arrays = self._current(state)
        sources = (arrays.corners, arrays.gamma, arrays.wake.live, arrays.wake.corners,
                   arrays.wake.gamma, arrays.patch)
        if self._fields_host is None:
            self._fields_host = tuple(wp.empty(a.shape, dtype=a.dtype, device="cpu", pinned=True)
                                      for a in sources)
        host = self._fields_host
        for target, source in zip(host, sources, strict=True):
            wp.copy(target, source)
        done = wp.record_event(wp.Event(self._device))
        self._fields_copy += 1
        number = self._fields_copy

        def read() -> DeviceFields:
            if number != self._fields_copy:
                raise RuntimeError("DeviceEngine.start_fields: a later copy took the place of "
                                   "this one")
            wp.synchronize_event(done)
            corners, gamma, live, wake_corners, wake_gamma, patch = (a.numpy() for a in host)
            rings = int(live[0]) * self._dl.strips
            return _fields(corners, gamma, wake_corners[:rings], wake_gamma[:rings], patch,
                           self._patch_ring)

        return read

    def slope_flow(self) -> SlopeFlow:
        """What the slopes of the loads need of the last step (`solver.load_slopes`), read from the
        device. Call it after the `finish` of a step with no fault and before the next `start`:
        the arrays are those of the engine, not of a state. `respond` of the result holds until the
        next call."""
        self._no_pending("slope_flow")
        geometry, lift, cut = self._geometry, self._ring_lift, self._cut
        rings = self._dl.rings
        sources = [
            self._matrix, geometry.collocation, geometry.normals, geometry.onset,
            geometry.point_velocity, lift.normals_kinematic, lift.scale, geometry.seg_middle,
            geometry.seg_start, geometry.seg_end, geometry.middle_onset, geometry.middle_velocity,
            self._loads.velocity, self._solver.x,
            *([] if cut is None else [cut.area_m2, cut.dry])]
        if self._slopes_host is None:
            self._slopes_host = [wp.empty(a.shape, dtype=a.dtype, device="cpu", pinned=True)
                                 for a in sources]
            self._slopes_stream = wp.Stream(self._device)
        # A stream of its own: the copies do not wait for the wake phase, which comes after the
        # loads and writes none of these arrays.
        for target, source in zip(self._slopes_host, sources, strict=True):
            wp.copy(target, source, stream=self._slopes_stream)
        wp.synchronize_stream(self._slopes_stream)
        # `astype` and the differences make new arrays: a later step writes the host copies again.
        matrix = self._slopes_host[0].numpy()
        (collocation, normals, onset, point_velocity, turned, scale, middle, start, end,
         middle_onset, middle_velocity, velocity, gamma, *wet) = (
            a.numpy().astype(np.float64) for a in self._slopes_host[1:])
        return SlopeFlow(
            respond=lambda own, right: np.linalg.solve(
                matrix[np.ix_(own, own)].astype(np.float64), right),
            collocation=collocation, normals=normals, onset=onset - point_velocity,
            normals_kinematic=turned, scale=scale,
            area_m2=wet[0] if wet else self._layout.area_m2,
            dry=wet[1] != 0.0 if wet else np.zeros(rings, dtype=np.bool_),
            middle=middle, segment=end - start, velocity=velocity,
            middle_onset=middle_onset - middle_velocity, gamma=gamma,
            density_kgm3=self._settings.density_kgm3)

    # The captive case.

    def _captive_launches(self) -> tuple[Callable[[], None] | None, Callable[[], None],
                                         Callable[[], None], Callable[[], None]]:
        """The launches of a captive case with the work arrays of the march step: `matrix`,
        `first`, `again` and `last`. With no image `matrix` is None and `first` is
        `captive.launch_captive`; with the image (the cut) `matrix` is
        `captive.launch_captive_matrix` and `first` is `captive.launch_captive_solve` (the
        engine makes the preconditioner of the case between them, `captive`). `again` and `last`:
        `launch_captive_again` and `launch_captive_loads`. With part B
        (`lift` module docstring): `first` sets `D` to 0, `again` has one pass of part B before
        the solve, `last` the pass of the residual before the loads, and
        `lift.launch_coupling_out` (no state) after them."""
        dl, form, settings, device = self._step_dl, self._form, self._settings, self._device
        geometry, patch, loads, arrays = self._geometry, self._patch, self._loads, self._captive

        coupling, lift_dev, cut = self._coupling, self._lift, self._cut

        wave = self._wave

        def matrix() -> None:
            launch_captive_matrix(dl, form, settings, self._inputs, geometry, patch, self._matrix,
                                  arrays, device, image=self._surface, cut=cut, wave=wave,
                                  pods=self._pods)

        def first() -> None:
            if coupling is not None:
                # A captive case starts part B from D = 0 (`captive_solve`).
                wp.copy(coupling.incidence, coupling.zeros)
            if cut is None:
                launch_captive(dl, form, settings, self._inputs, geometry, patch, self._matrix,
                               self._right, loads, arrays, self._drag, self._lift,
                               self._ring_lift, self._fault, device, image=self._surface,
                               pods=self._pods)
                return
            launch_captive_solve(dl, form, settings, self._inputs, geometry, patch, self._matrix,
                                 self._right, loads, arrays, self._drag, self._lift,
                                 self._ring_lift, self._fault, device, image=self._surface,
                                 cut=cut, wave=wave, pods=self._pods)

        def again() -> None:
            if coupling is not None and lift_dev is not None:
                launch_coupling_pass(dl, self._inputs, lift_dev, arrays.solver.x,
                                     self._ring_lift, coupling, self._right, device, apply=True,
                                     delayed=False)
            launch_captive_again(self._matrix, self._right, arrays, device, cut=cut)

        def last() -> None:
            if coupling is not None and lift_dev is not None:
                launch_coupling_pass(dl, self._inputs, lift_dev, arrays.solver.x,
                                     self._ring_lift, coupling, self._right, device,
                                     apply=False, delayed=False)
            launch_captive_loads(dl, form, settings, self._inputs, geometry, patch, loads, arrays,
                                 self._drag, self._fault, device, image=self._surface, cut=cut,
                                 wave=wave, pods=self._pods,
                                 given=None if coupling is None else coupling.cd)
            if coupling is not None:
                launch_coupling_out(dl, coupling, arrays.out, arrays.coupling_offset, device)

        return (None if cut is None else matrix), first, again, last

    def captive(self, nu: NDArray[np.float64], angles: Mapping[Signal, float], *,
                pose: Pose | None = None) -> DeviceCaptive:
        """The steady solve of a captive case (the twin of `sim.simulator.captive_solve`):
        the body velocities `nu` (6,), the joint and flap angles `angles` (a missing angle is
        0). The state of a march does not change.

        Refused: `nu` that is not (6,) (`InvalidDefinition`, owner `DeviceEngine.captive`), and
        a wake direction `-nu[:3]` that is not finite or zero (`InvalidGeometry`, the text of
        `kernels.straight_wake`). The solve runs again from its last circulation while the
        residual is not in `RESIDUAL_BAND`, up to `reference.step.CAPTIVE_SOLVES` runs
        (`captive.run_captive`); with part B it runs `CAPTIVE_SOLVES` times with no early stop
        (ruling R4 of the lift-corrections plan). The health has `PATCH_SIGN_LINE` when the
        sign flag of the patch is set, and `RESIDUAL_LINE` when the last residual is above
        `RESIDUAL_BAND` or not a number; with part B `coupling_line` first above
        `COUPLING_BAND`. A step that is pending gives `RuntimeError` (module docstring).

        `pose`: the pose of the case against calm water, as in `start` (needed with the image).
        With the image the preconditioner is that of the case (`captive` module docstring):
        the launches of steps 1 to 4 run, the engine reads the steady matrix (with the cut, the
        image and the dry rows), inverts it on the host in fp64 and puts it in the captive
        solver, then the rest runs. No cache: the bits of a case do not depend on the cases
        before it. A matrix that `numpy.linalg.inv` refuses (singular) or that is not finite,
        or whose inverse is not finite after the cast to fp32, gives the identity (no
        preconditioner; no source: the residual line then says how far the solve is)."""
        self._settled("captive")
        surface = self._surface_values(pose, "DeviceEngine.captive")
        values = np.asarray(nu, dtype=np.float64)
        if values.shape != (6,):
            raise refused("DeviceEngine.captive", f"nu has the shape {values.shape}, give (6,)",
                          caller_site(), field="nu", value=list(values.shape))
        check_wake_direction(values)
        poses = write_inputs(self._inputs, self._layout, values, angles, {}, self._settings, 0.0,
                             True, layout_aft=True, surface=surface,
                             pod_wet=self._pod_wet(angles, pose))
        wave_low = None
        if pose is not None and self._cut is not None:
            write_cut_plane(self._cut, poses[0], poses[1], pose)
            if self._wave is not None:
                wave_low = write_wave_frame(self._wave, pose, values)
        if self._captive_graphs is None:
            matrix, first, again, last = self._captive_launches()
        else:
            graphs = self._captive_graphs
            matrix = None if graphs[0] is None else partial(wp.capture_launch, graphs[0])
            first, again, last = (partial(wp.capture_launch, graph) for graph in graphs[1:])
        if matrix is not None:
            matrix()
            self._captive.solver.preconditioner.assign(_case_inverse(self._matrix.numpy()))
        arrays, dl = self._captive, self._dl
        out, runs = run_captive(first, again, last, arrays, fixed=self._coupling is not None)
        wrench, strips = self._wrench_values, self._strip_values
        residual = float(out[-CAPTIVE_VALUES])
        gamma = arrays.solver.x.numpy()
        fields = _fields(self._geometry.corners.numpy(), gamma, arrays.wake.corners.numpy(),
                         arrays.wake.gamma.numpy(), self._patch.corners.numpy(),
                         self._patch_ring)
        health = step_health(self._settings, self.capacity, forward=True, no_wake=False,
                             no_wake_said=False, wake_full=False,
                             sign_flag=bool(out[-CAPTIVE_VALUES + 1]), residual=residual,
                             fault=0)
        lift_incidence, lift_residual, lift_stall = self._unpack_coupling(
            out, arrays.coupling_offset)
        if lift_residual > COUPLING_BAND:
            # First, as `ReferenceEngine.captive` gives it.
            health = (coupling_line(lift_residual), *health)
        cut_lines, strip_wet = self._unpack_cut(
            out, None if arrays.cut_offset < 0 else arrays.cut_offset)
        # The lines of the wave part first of all, then those of the cut, as
        # `ReferenceEngine.captive` gives them.
        health = (*self._wave_lines(out, arrays.wave_offset, wave_low), *cut_lines, *health)
        drag, drag_moment = self._unpack_drag(out)
        return DeviceCaptive(
            part_wrench=read_only(out[:wrench].reshape(dl.parts, 6), np.float64),
            strip_force_n=read_only(out[wrench: wrench + strips].reshape(dl.strips, 3),
                                    np.float64),
            residual=residual,
            health_lines=health,
            solve_runs=runs,
            fields=fields,
            drag=drag,
            strip_moment_nm=read_only(
                out[wrench + strips: wrench + 2 * strips].reshape(dl.strips, 3), np.float64),
            strip_drag_moment_nm=drag_moment,
            lift_incidence=lift_incidence,
            lift_residual=lift_residual,
            lift_stall=lift_stall,
            strip_wet=strip_wet,
        )

    # The march.

    def march(self, nu: NDArray[np.float64], angles: Sequence[Mapping[Signal, float]],
              gust: Gust | None = None, shift_m: NDArray[np.float64] | None = None, *,
              state: DeviceState | None = None, poses: Sequence[Pose] | None = None,
              seas: Sequence[SeaStep] | None = None) -> DeviceMarchOutput:
        """March the N steps of `nu` (N, 6) and `angles` (N mappings) from `state` (None:
        `new_state()`), with the gust `gust` and the body origin `shift_m` (N, 3) in the water
        axes at each step (None: at the origin). The twin of `reference.march.march`: the health
        lines of each step get the step of the state (`steps_done` before the step,
        `health.at_step`; not grouped), and a fault stops the march (the lines of that step are
        the last lines; the state is that after the last step done).

        `poses`: the pose of each step against calm water (`start`), or None (needed with the
        image). `seas`: the sea of each step (`start`), or None (no sea); the twin of
        `MarchInput.seas`.

        Refused (`InvalidDefinition`, owner `DeviceEngine.march`): `nu` that is not (N, 6),
        `angles` with a length other than N, `shift_m` that is not (N, 3), `poses` or `seas`
        with a length other than N."""
        site, owner = caller_site(), "DeviceEngine.march"
        values = np.asarray(nu, dtype=np.float64)
        if values.ndim != 2 or values.shape[1] != 6:
            raise refused(owner, f"nu has the shape {values.shape}, give (N, 6)", site,
                          field="nu", value=list(values.shape))
        steps = len(values)
        if len(angles) != steps:
            raise refused(owner, f"angles has {len(angles)} steps and nu has {steps}: give one "
                          "mapping of angles for each step", site, field="angles",
                          value=len(angles), steps=steps)
        shift = None if shift_m is None else np.asarray(shift_m, dtype=np.float64)
        if shift is not None and shift.shape != (steps, 3):
            raise refused(owner, f"shift_m has the shape {shift.shape}, give ({steps}, 3)", site,
                          field="shift_m", value=list(shift.shape))
        if poses is not None and len(poses) != steps:
            raise refused(owner, f"poses has {len(poses)} steps and nu has {steps}: give one "
                          "pose for each step", site, field="poses", value=len(poses),
                          steps=steps)
        if seas is not None and len(seas) != steps:
            raise refused(owner, f"seas has {len(seas)} steps and nu has {steps}: give one sea "
                          "step for each step", site, field="seas", value=len(seas),
                          steps=steps)
        if state is None:
            state = self.new_state()
        times: list[float] = []
        wrenches: list[NDArray[np.float64]] = []
        strip_forces: list[NDArray[np.float64]] = []
        moments: list[NDArray[np.float64]] = []
        residuals: list[float] = []
        drags: list[StripDrag] = []
        drag_moments: list[NDArray[np.float64]] = []
        incidences: list[NDArray[np.float64]] = []
        lift_residuals: list[float] = []
        stalls: list[StripStall] = []
        health: list[HealthLine] = []
        for n in range(steps):
            number = int(state.steps_done)
            out = self.step(state, values[n], angles[n], gust,
                            None if shift is None else shift[n],
                            pose=None if poses is None else poses[n],
                            sea=None if seas is None else seas[n])
            health.extend(at_step(out.health_lines, number))
            if isinstance(out, DeviceStepFault):
                break
            times.append(out.time_s)
            wrenches.append(out.part_wrench)
            strip_forces.append(out.strip_force_n)
            moments.append(out.strip_moment_nm)
            residuals.append(out.residual)
            if out.drag is not None:
                drags.append(out.drag)
            if out.strip_drag_moment_nm is not None:
                drag_moments.append(out.strip_drag_moment_nm)
            if out.lift_incidence is not None:
                incidences.append(out.lift_incidence)
                lift_residuals.append(out.lift_residual)
            if out.lift_stall is not None:
                stalls.append(out.lift_stall)
        done, dl = len(times), self._dl
        coupled = self._coupling is not None
        return DeviceMarchOutput(
            time_s=read_only(times, np.float64),
            part_wrench=read_only(np.reshape(wrenches, (done, dl.parts, 6)), np.float64),
            strip_force_n=read_only(np.reshape(strip_forces, (done, dl.strips, 3)), np.float64),
            residual=read_only(residuals, np.float64),
            health_lines=tuple(health),
            state=state,
            fields=self.fields(state),
            drag=None if self._drag is None else stacked_drag(drags, dl.strips, dl.parts),
            strip_moment_nm=read_only(np.reshape(moments, (done, dl.strips, 3)), np.float64),
            strip_drag_moment_nm=None if self._drag is None else read_only(
                np.reshape(drag_moments, (done, dl.strips, 3)), np.float64),
            lift_incidence=read_only(np.reshape(incidences, (done, dl.strips)), np.float64)
            if coupled else None,
            lift_residual=read_only(lift_residuals, np.float64) if coupled else None,
            lift_stall=self._stacked_stall(stalls, done) if coupled else None,
        )

    def _stacked_stall(self, stalls: Sequence[StripStall], done: int) -> StripStall:
        """The stall tests of `done` steps as one `StripStall` of (K, S) arrays."""
        shape = (done, self._dl.strips)

        def stacked(values: list[NDArray[Any]]) -> NDArray[np.float64]:
            return read_only(np.reshape(values, shape), np.float64)

        return StripStall(stacked([one.alpha_e for one in stalls]),
                          stacked([one.low for one in stalls]),
                          stacked([one.high for one in stalls]),
                          read_only(np.reshape([one.past for one in stalls], shape), np.bool_))
