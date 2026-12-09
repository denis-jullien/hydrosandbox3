"""The fp64 NumPy reference of the flow solver: the test oracle of stage 2.

Each phase of the flow step is one function on flat arrays (no loop over rings, segments or
points). Each phase here is the twin of the Warp kernel of the same name in stage 2b: the two
must give the same values.

| Phase          | Function                                                                |
|----------------|-------------------------------------------------------------------------|
| `geometry`     | `hydrosandbox.solver.layout.Layout.geometry`; `step.collocation_onset`  |
| `assemble`     | `kernels.assemble`, with `ring_velocity`, `segment_velocity`            |
| `assemble`     | the patch of a junction: `kernels.add_patch` (design 19.23, rule E)     |
| `geometry`     | part A of the lift corrections (lift-corrections design 6.2):           |
|                | `kernels.ring_lift` (`kernels.RingLift`) from                           |
|                | `hydrosandbox.solver.lift_tables.read_factors`, with                    |
|                | `FlowSettings.lift`                                                     |
| `right_side`   | `step.right_side`, with `kernels.induced_velocity`; the kinematic part: |
|                | `kernels.kinematic_normal` (also in `kernels.solve_steady`)             |
| `solve`        | `kernels.solve_steady` (steady); `kernels.solve` (march)                |
| `loads`        | `loads.loads`, with `kernels.induced_velocity`; the onset at the        |
|                | segment middles (`loads.segment_middles`) is an array of the caller     |
| `loads`        | the junction core radii: `kernels.bound_core`                           |
| `loads`        | the section drag of the strips: `drag.section_drag` (design 19.36),     |
|                | with `FlowSettings.tables`; the onset of the strips is an array of the  |
|                | caller (`step.step`, `hydrosandbox.sim.simulator.captive_solve`)        |
| `wake_advance` | `step.straight_step_wake` (steady): `kernels.straight_wake`,            |
|                | `kernels.straight_wake_core`, `kernels.patch_core`                      |
| `wake_advance` | `step.march_wake` (march): `step.wake_advance`, `step.aft_corners`,     |
|                | `kernels.march_wake_core`, `kernels.patch_core`; `delta_v`              |
|                | `hydrosandbox.mesh.solve.WAKE_CORE`                                     |
| `wake_advance` | the wake at a junction: `junction.junction_wake` (design 19.23, rule    |
|                | E). The march calls it after `step.aft_corners`; the captive solve      |
|                | (`hydrosandbox.sim.simulator.captive_solve`) after `Layout.geometry`    |
| `wake_advance` | the wake of the step: `wake.StepWake` (design 19.25, decision 4), one   |
|                | record for `assemble`, `right_side` and `loads`                         |
| `wake_free`    | `free_wake.wake_free` (march, `free_wake_m` not None and `nu[0] > 0`    |
|                | in `step`: rule 9; design 19.31),                                       |
|                | with `free_wake.wake_nodes`, `free_wake.node_weights`,                    |
|                | `free_wake.node_velocity` and `free_wake.moved_wake`. The Warp twin:    |
|                | `hydrosandbox.solver.device.free.launch_free` (with                     |
|                | `launch_wake_fault` for the fault of rule 8)                            |
| each sum       | the negative image about the calm-water plane (free-surface design      |
|                | 5.2): `image.image_matrix`, `kernels.image_targets` (the matrix and     |
|                | `solve_steady`), `image.image_velocity` and `image.imaged` (the right   |
|                | side, the loads, the free wake), with the pose of                       |
|                | `hydrosandbox.solver.surface`; the wake-node rule of design 5.7 in      |
|                | `free_wake.wake_free`                                                   |
| `assemble`     | the wave part of the free surface (free-surface design 5.5,             |
|                | `free_surface="wave"`): `waves.wave_matrix` in the steady matrix        |
|                | (`kernels.steady_matrix`, `wave=`); `waves.wave_velocity` on the right  |
|                | side of the march (the circulation of the step before) and in the loads |
|                | (`loads.loads`, `wave_velocity=`, the circulation of the solve), with   |
|                | `waves.wave_sources` and `waves.wave_frame`                             |

`step.step` runs the seven phases of one time step, from a `step.FlowState` with the settings of
`step.FlowSettings` (design 19.25); `march.march` is a loop over `step.step`.
`loads.free_stream_force` is not a phase: it gives the free-stream force of the force check
(design 19.19, decision 2), a diagnostic value for the record of stage 2a with no limit and no
health line (design 19.21).
"""

from hydrosandbox.solver.reference.drag import section_drag
from hydrosandbox.solver.reference.free_wake import WAKE_FAULT, wake_free
from hydrosandbox.solver.reference.image import image_matrix, image_velocity, imaged
from hydrosandbox.solver.reference.junction import SAME_POINT_M, JunctionWake, junction_wake
from hydrosandbox.solver.reference.kernels import (
    CUTOFF,
    PAIRS_PER_CHUNK,
    RingLift,
    add_patch,
    assemble,
    bound_core,
    image_targets,
    induced_velocity,
    kinematic_normal,
    march_wake_core,
    patch_core,
    ring_lift,
    ring_velocity,
    segment_velocity,
    solve,
    solve_steady,
    straight_wake,
    straight_wake_core,
)
from hydrosandbox.solver.reference.loads import Loads, free_stream_force, loads, segment_middles
from hydrosandbox.solver.reference.march import MarchInput, MarchOutput, march
from hydrosandbox.solver.reference.step import (
    FlowSettings,
    FlowState,
    StepFault,
    StepInput,
    StepOutput,
    WakePhase,
    collocation_onset,
    march_wake,
    right_side,
    step,
    straight_step_wake,
    wake_advance,
)
from hydrosandbox.solver.reference.wake import StepWake

__all__ = [
    "CUTOFF",
    "PAIRS_PER_CHUNK",
    "SAME_POINT_M",
    "WAKE_FAULT",
    "FlowSettings",
    "FlowState",
    "JunctionWake",
    "Loads",
    "MarchInput",
    "MarchOutput",
    "RingLift",
    "StepFault",
    "StepInput",
    "StepOutput",
    "StepWake",
    "WakePhase",
    "add_patch",
    "assemble",
    "bound_core",
    "collocation_onset",
    "free_stream_force",
    "image_matrix",
    "image_targets",
    "image_velocity",
    "imaged",
    "induced_velocity",
    "junction_wake",
    "kinematic_normal",
    "loads",
    "march",
    "march_wake",
    "march_wake_core",
    "patch_core",
    "right_side",
    "ring_lift",
    "ring_velocity",
    "section_drag",
    "segment_middles",
    "segment_velocity",
    "solve",
    "solve_steady",
    "step",
    "straight_step_wake",
    "straight_wake",
    "straight_wake_core",
    "wake_advance",
    "wake_free",
]
