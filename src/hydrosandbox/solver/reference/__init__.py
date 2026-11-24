"""The fp64 NumPy reference of the flow solver: the test oracle of stage 2.

Each phase of the flow step is one function on flat arrays (no loop over rings, segments or
points). Each phase here is the twin of the Warp kernel of the same name in stage 2b: the two
must give the same values.

| Phase          | Function                                                                |
|----------------|-------------------------------------------------------------------------|
| `geometry`     | `hydrosandbox.solver.layout.Layout.geometry`; `march.collocation_onset` |
| `assemble`     | `kernels.assemble`, with `ring_velocity`, `segment_velocity`            |
| `assemble`     | the patch of a junction: `kernels.add_patch` (design 19.23, rule E)     |
| `right_side`   | `march.right_side`, with `kernels.induced_velocity`                     |
| `solve`        | `kernels.solve_steady` (steady); `kernels.solve` (march)                |
| `loads`        | `loads.loads`, with `kernels.induced_velocity`; the onset at the        |
|                | segment middles (`loads.segment_middles`) is an array of the caller     |
| `loads`        | the junction core radii: `kernels.bound_core`                           |
| `wake_advance` | `kernels.straight_wake` (steady); `march.wake_advance`                  |
| `wake_advance` | the wake at a junction: `junction.junction_wake` (design 19.23, rule    |
|                | E). The march calls it after `march.aft_corners`; the captive solve     |
|                | (`hydrosandbox.sim.simulator.captive_solve`) after `Layout.geometry`    |
| `wake_advance` | the core radii: `kernels.straight_wake_core` (steady);                  |
|                | `kernels.patch_core` (the patch of a junction, design 19.23, rule E);   |
|                | `kernels.march_wake_core` (march), `delta_v` `kernels.WAKE_CORE`        |
| `wake_advance` | the wake of the step: `wake.StepWake` (design 19.25, decision 4), one   |
|                | record for `assemble`, `right_side` and `loads`                         |

`march.march` runs the six phases at each time step. `loads.free_stream_force` is not a phase:
it gives the free-stream force of the force check (design 19.19, decision 2), a diagnostic
value for the record of stage 2a with no limit and no health line (design 19.21).
"""

from hydrosandbox.solver.reference.junction import SAME_POINT_M, JunctionWake, junction_wake
from hydrosandbox.solver.reference.kernels import (
    CUTOFF,
    PAIRS_PER_CHUNK,
    WAKE_CORE,
    add_patch,
    assemble,
    bound_core,
    induced_velocity,
    march_wake_core,
    patch_core,
    ring_velocity,
    segment_velocity,
    solve,
    solve_steady,
    straight_wake,
    straight_wake_core,
)
from hydrosandbox.solver.reference.loads import Loads, free_stream_force, loads, segment_middles
from hydrosandbox.solver.reference.march import (
    MarchInput,
    MarchOutput,
    collocation_onset,
    march,
    right_side,
    wake_advance,
)
from hydrosandbox.solver.reference.wake import StepWake

__all__ = [
    "CUTOFF",
    "PAIRS_PER_CHUNK",
    "SAME_POINT_M",
    "WAKE_CORE",
    "JunctionWake",
    "Loads",
    "MarchInput",
    "MarchOutput",
    "StepWake",
    "add_patch",
    "assemble",
    "bound_core",
    "collocation_onset",
    "free_stream_force",
    "induced_velocity",
    "junction_wake",
    "loads",
    "march",
    "march_wake_core",
    "patch_core",
    "right_side",
    "ring_velocity",
    "segment_middles",
    "segment_velocity",
    "solve",
    "solve_steady",
    "straight_wake",
    "straight_wake_core",
    "wake_advance",
]
