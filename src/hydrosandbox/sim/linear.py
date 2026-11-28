"""`linear_model`: the matrices A and B of the small motions about a trim (design 19.34, "The
linear model").

The states are the six body velocities, the roll and the pitch. The inputs are the servo
angles, then the speed of each shaft that drives a propeller with an `OpenWater` record (design
19.36, "`linearize` and the linear model"). All values are the difference from the trim.

    (M + Ma) d(nu)/dt = J_nu d(nu) + J_att d(roll, pitch) - D d(nu) + J_cmd d(inputs)
    d(roll)/dt = p + tan(pitch) r        d(pitch)/dt = q

- `J` is the `Jacobian` of `linearize`. A servo command column has the flow part and the
  statics part. A servo angle replaces its command: the model has no servo dynamics. A shaft
  speed replaces its command in the same way: the model has no shaft dynamics.
- `M` is the mass matrix at the servo angles of the trim. `Ma` is the added mass that
  `measure_inertia` gives at the settled state of the trim.
- `D` is the derivative of `rotating_axes_term(M nu, nu)` over `nu` at the trim, by central
  differences of step 1e-6. The term is quadratic in `nu`: the difference is exact to rounding.
- With an `OpenWater` record the thrust is in `J` (the velocity columns and the shaft columns).
  With no record the wrench from outside (the stand-in thrust) is constant: it has no column and
  no term.

Sources: the equation of motion is `fossen2011` Eq. 3.1. The mass matrix is Eq. 3.44. The
roll rate is Eq. 2.29 (the component form of the attitude kinematics, Eq. 2.26) at roll 0.
The linearization about the trim (the derivative `D`, the use of `Ma` on the left side, the
columns of the command) is the writer's algebra: it has no source.

Limits: the model has no memory of the wake, no servo or shaft dynamics and no wake of a
rotation that changes in time. The trim must be straight: the roll and the three rates are 0.
The kinematic rows and the terms that the model leaves out need this; a trim in a turn would
give wrong rows.
"""

from __future__ import annotations

import math
from collections.abc import Mapping
from dataclasses import dataclass
from types import MappingProxyType
from typing import Final

import numpy as np
from numpy.typing import NDArray

from hydrosandbox.definition.parts import Servo, Shaft
from hydrosandbox.errors import UnknownKeys
from hydrosandbox.flight import flight
from hydrosandbox.handles import Handle, Signal
from hydrosandbox.sim import body
from hydrosandbox.sim.advance import make_state
from hydrosandbox.sim.linearize import ATTITUDES, VELOCITIES, Jacobian
from hydrosandbox.sim.trim import Trim, context_of, problem_of

STATES: Final = (*VELOCITIES, *ATTITUDES)
"""The states of the model, in order."""

D_STEP: Final = 1e-6
"""The step of the central differences of `D`: the writer's call (the term is quadratic in `nu`:
a central difference is exact to rounding)."""


@dataclass(frozen=True, eq=False)
class LinearModel:
    """The small motions about a trim: `d(state)/dt = A d(state) + B d(inputs)` (module
    docstring).

    - `states`: `flight.surge`, `sway`, `heave`, `roll_rate`, `pitch_rate`, `yaw_rate`,
      `roll`, `pitch`. `inputs`: the `angle` handle of each servo of the vessel, in the order
      of `vessel.controls()`, then the `speed` handle of each shaft that has a column in the
      `Jacobian` (a shaft that drives a propeller with an `OpenWater` record; design 19.36).
    - `a` (8, 8) and `b` (8, n): read-only. A row is a state, a column is a state or an input.
    - `eigenvalues` (8,): of `a`, complex, read-only.
    - `made_by`: the identities of the simulator (the form of `Trim.made_by`).
    - `health`: the health lines of the `Jacobian` that the model was made from
      (`Jacobian.health`).

    `a_of(state_row, state_column)` and `b_of(state_row, input_column)` take handles. A handle
    that is not in the model gives `UnknownKeys`.

    Sources: `fossen2011` Eq. 3.1 (the equation), Eq. 3.44 (the mass matrix), Eq. 2.29 (the
    roll rate; Eq. 2.26 is its matrix form). The linearization about the trim is the writer's
    algebra (19.34 says the same).

    Limits: no memory of the wake, no servo or shaft dynamics. The trim must be straight: the
    roll and the three rates are 0 (the kinematic rows and the left-out terms need it; a trim in
    a turn gives wrong rows).
    """

    states: tuple[Handle, ...]
    inputs: tuple[Signal, ...]
    a: NDArray[np.float64]
    b: NDArray[np.float64]
    eigenvalues: NDArray[np.complex128]
    made_by: Mapping[str, str]
    health: tuple[str, ...]

    def __post_init__(self) -> None:
        object.__setattr__(self, "made_by", MappingProxyType(dict(self.made_by)))
        for name, kind in (("a", np.float64), ("b", np.float64), ("eigenvalues", np.complex128)):
            array = np.array(getattr(self, name), dtype=kind)
            array.flags.writeable = False
            object.__setattr__(self, name, array)

    def _index(
        self, what: str, row: Handle, column: Handle, columns: tuple[Handle, ...]
    ) -> tuple[int, int]:
        missing = [
            str(h) for h, known in ((row, self.states), (column, columns)) if h not in known
        ]
        if missing:
            raise UnknownKeys(
                f"linear model: not a state or {what} of this model: {', '.join(missing)}",
                data={"keys": missing},
            )
        return self.states.index(row), columns.index(column)

    def a_of(self, state_row: Handle, state_column: Handle) -> float:
        """The entry of `a` for the state row `state_row` and the state column `state_column`."""
        i, j = self._index("state", state_row, state_column, self.states)
        return float(self.a[i, j])

    def b_of(self, state_row: Handle, input_column: Signal) -> float:
        """The entry of `b` for the state row `state_row` and the input `input_column` (a servo
        angle or a shaft speed)."""
        i, j = self._index("input", state_row, input_column, self.inputs)
        return float(self.b[i, j])


def linear_model(trim: Trim, jacobian: Jacobian) -> LinearModel:
    """The `LinearModel` of `trim` from its `Jacobian` (module docstring). The caller checked
    that the trim is its own and that `jacobian` is the `Jacobian` of `trim`."""
    context = context_of(problem_of(trim))
    vessel = context.vessel
    mass = body.mass_matrix(vessel, trim.angles)
    added = make_state(trim, ()).mass_added.matrix
    nu = np.asarray(trim.nu, dtype=np.float64)
    d_matrix = np.zeros((6, 6))
    for j in range(6):
        step = np.zeros(6)
        step[j] = D_STEP
        d_matrix[:, j] = (
            body.rotating_axes_term(mass @ (nu + step), nu + step)
            - body.rotating_axes_term(mass @ (nu - step), nu - step)
        ) / (2.0 * D_STEP)
    # The input of a command column: the angle of a servo, the speed of a shaft.
    input_of: dict[Handle, Signal] = {}
    for part in (vessel.part(name) for name in vessel.part_names()):
        if isinstance(part, Servo):
            input_of[part.command] = part.angle
        elif isinstance(part, Shaft):
            input_of[part.command] = part.speed
    command_columns = jacobian.columns[len(STATES):]
    inputs = tuple(input_of[command] for command in command_columns)
    j_matrix = np.asarray(jacobian.matrix, dtype=np.float64)
    inverse = np.linalg.inv(mass + added)
    a = np.zeros((8, 8))
    a[:6, :6] = inverse @ (j_matrix[:, :6] - d_matrix)
    a[:6, 6:] = inverse @ j_matrix[:, 6:8]
    a[6, 3], a[6, 5] = 1.0, math.tan(trim[flight.pitch])
    a[7, 4] = 1.0
    b = np.zeros((8, len(inputs)))
    b[:6] = inverse @ j_matrix[:, len(STATES):]
    return LinearModel(
        states=STATES,
        inputs=inputs,
        a=a,
        b=b,
        eigenvalues=np.linalg.eigvals(a).astype(np.complex128),
        made_by=dict(trim.made_by),
        health=tuple(jacobian.health),
    )
