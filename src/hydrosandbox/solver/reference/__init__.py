"""The fp64 NumPy reference of the flow solver: the test oracle of stage 2.

Each phase of the flow step is one function on flat arrays (no loop over rings, segments or
points). Each phase here is the twin of the Warp kernel of the same name in stage 2b: the two
must give the same values.

| Phase          | Function                                                   |
|----------------|------------------------------------------------------------|
| `geometry`     | `hydrosandbox.solver.layout.Layout.geometry`               |
| `assemble`     | `kernels.assemble`, with `ring_velocity`, `segment_velocity` |
| `right_side`   | the right-hand side step of the time march (to come)       |
| `solve`        | `kernels.solve_steady`; the solve step of the time march   |
| `loads`        | `loads.loads`                                              |
| `wake_advance` | `kernels.straight_wake` (steady); the wake step of the march |

Twin of each row: the Warp kernel of the same name in stage 2b.
"""

from hydrosandbox.solver.reference.kernels import (
    CUTOFF,
    assemble,
    ring_velocity,
    segment_velocity,
    solve_steady,
    straight_wake,
)
from hydrosandbox.solver.reference.loads import Loads, loads

__all__ = [
    "CUTOFF",
    "Loads",
    "assemble",
    "loads",
    "ring_velocity",
    "segment_velocity",
    "solve_steady",
    "straight_wake",
]
