"""`linear_model`: the matrices A and B of the small motions about a trim (design 19.34, "The
linear model").

The states are the six body velocities, the roll and the pitch. The inputs are the joint and flap
angles, then the speed of each propeller with an `OpenWater` record (design 19.36, "`linearize`
and the linear model"), one input for each command of the craft. A command that drives several
things gives the tuple of their signals (ruling T20). All values are the difference from the
trim.

    (M + Ma) d(nu)/dt = J_nu d(nu) + J_att d(roll, pitch) - D d(nu) + J_cmd d(inputs)
    d(roll)/dt = p + tan(pitch) r        d(pitch)/dt = q

- `J` is the `Jacobian` of `linearize`. A command of an angle column has the flow part and the
  statics part. A joint or flap angle replaces its command: the model has no actuator dynamics. A
  propeller speed replaces its command in the same way: the model has no dynamics of the speed.
- `M` is the mass matrix at the joint and flap angles of the trim. `Ma` is the added mass that
  `measure_inertia` gives at the settled state of the trim.
- `D` is the derivative of `rotating_axes_term(M nu, nu)` over `nu` at the trim, by central
  differences of step 1e-6. The term is quadratic in `nu`: the difference is exact to rounding.
- With an `OpenWater` record the thrust is in `J` (the velocity columns and the columns of the
  propeller speeds).
  With no record the wrench from outside (the stand-in thrust) is constant: it has no column and
  no term.

Sources: the equation of motion is `fossen2011` Eq. 3.1. The mass matrix is Eq. 3.44. The
roll rate is Eq. 2.29 (the component form of the attitude kinematics, Eq. 2.26) at roll 0.
The linearization about the trim (the derivative `D`, the use of `Ma` on the left side, the
columns of the command) is the writer's algebra: it has no source.

Limits: the model has no memory of the wake, no actuator dynamics and no wake of a
rotation that changes in time. The trim must be straight: the roll and the three rates are 0.
The kinematic rows and the terms that the model leaves out need this; a trim in a turn would
give wrong rows.

With a free surface (free-surface design 6) the `Jacobian` has the column `flight.height`. The
model has no height state: no source in the design gives its row, so the height column is not
in `a`, and the model gets the health line `NO_HEIGHT_STATE` (cost: the model misses the
change of the loads with the height, which can be large near the plane). `Ma` is measured at
the pose of the trim (a stated limit of `linearize`). The model reads the columns of the
`Jacobian` by their handles.
"""

from __future__ import annotations

import math
from collections.abc import Mapping
from dataclasses import dataclass
from types import MappingProxyType
from typing import Any, Final, cast

import numpy as np
from numpy.typing import NDArray

from hydrosandbox.definition.craft import command_map_of
from hydrosandbox.definition.parts import Propeller
from hydrosandbox.errors import UnknownKeys
from hydrosandbox.flight import flight
from hydrosandbox.handles import Handle, Signal
from hydrosandbox.sim import body
from hydrosandbox.sim.advance import make_state
from hydrosandbox.sim.linearize import ATTITUDES, VELOCITIES, Jacobian
from hydrosandbox.sim.trim import Trim, context_of, problem_of

STATES: Final = (*VELOCITIES, *ATTITUDES)
"""The states of the model, in order."""

NO_HEIGHT_STATE: Final = (
    "linear model: no height state; the height column of the Jacobian (free surface) is not in "
    "a, so the model misses the change of the loads with the height"
)
"""The health line of a linear model made from a `Jacobian` with the column `flight.height`
(module docstring)."""

D_STEP: Final = 1e-6
"""The step of the central differences of `D`: the writer's call (the term is quadratic in `nu`:
a central difference is exact to rounding)."""


@dataclass(frozen=True, eq=False)
class LinearModel:
    """The small motions about a trim: `d(state)/dt = A d(state) + B d(inputs)` (module
    docstring).

    - `states`: `flight.surge`, `sway`, `heave`, `roll_rate`, `pitch_rate`, `yaw_rate`,
      `roll`, `pitch`. `inputs`: one input for each command column of the `Jacobian`, in its
      order: the `angle` handle of the joint or the flap of each command of an angle (in the
      order of the command map), then the `speed` handle of the propeller of each command of a
      speed that has a column (a propeller with an `OpenWater` record; design 19.36). A command
      that drives several things gives the tuple of their handles. An input is keyed by the
      signal of the thing, or by the tuple of the signals for a command over several things, as
      the model is built (ruling T20). The model has no actuator dynamics: the angle or the speed
      stands for its command, so no input is keyed by the command itself.
    - `a` (8, 8) and `b` (8, n): read-only. A row is a state, a column is a state or an input.
    - `eigenvalues` (8,): of `a`, complex, read-only.
    - `made_by`: the ids of its trim (`Trim.made_by`, `simulator.TRIM_IDS`). The model reads
      the trim and no law of an actuator, so the actuation id is not in it (design 6.7 names
      it; a kept model has the key of its trim).
    - `health`: the health lines of the `Jacobian` that the model was made from
      (`Jacobian.health`), then `NO_HEIGHT_STATE` when the `Jacobian` has a height column.

    `a_of(state_row, state_column)` and `b_of(state_row, input_column)` take handles. For
    `b_of`, the signal of one thing of a command of several things also names the column of
    that command: the entry is the derivative when all the things of the command move together,
    not when the one thing moves alone. A handle that is not in the model gives `UnknownKeys`.

    Sources: `fossen2011` Eq. 3.1 (the equation), Eq. 3.44 (the mass matrix), Eq. 2.29 (the
    roll rate; Eq. 2.26 is its matrix form). The linearization about the trim is the writer's
    algebra (19.34 says the same).

    Limits: no memory of the wake, no actuator dynamics. The trim must be straight: the
    roll and the three rates are 0 (the kinematic rows and the left-out terms need it; a trim in
    a turn gives wrong rows).
    """

    states: tuple[Handle, ...]
    inputs: tuple[Signal | tuple[Signal, ...], ...]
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
            _handle_text(h) for h, known in ((row, self.states), (column, columns))
            if h not in known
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

    def b_of(self, state_row: Handle, input_column: Signal | tuple[Signal, ...]) -> float:
        """The entry of `b` for the state row `state_row` and the input `input_column`: the
        angle of a joint or a flap, the speed of a propeller, or for a command of several things
        the tuple of their signals or the signal of one of them. The signal of one thing of a
        command of several things gives the column of the whole command: the derivative when all
        its things move together (not the derivative for that one thing alone)."""
        column: object = input_column
        for given in self.inputs:
            if isinstance(given, tuple) and input_column in given:
                column = given
        i, j = self._index("input", state_row, cast(Any, column), cast(Any, self.inputs))
        return float(self.b[i, j])


def _handle_text(handle: object) -> str:
    """The text of a handle, or of a tuple of handles: `(flap_port.angle, flap_stbd.angle)`."""
    if isinstance(handle, tuple):
        return "(" + ", ".join(str(item) for item in cast(tuple[object, ...], handle)) + ")"
    return str(handle)


def linear_model(trim: Trim, jacobian: Jacobian) -> LinearModel:
    """The `LinearModel` of `trim` from its `Jacobian` (module docstring). The caller checked
    that the trim is its own and that `jacobian` is the `Jacobian` of `trim`."""
    context = context_of(problem_of(trim))
    craft = context.craft
    mass = body.mass_matrix(craft, trim.angles)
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
    # The input of a command column: the angle of a joint or a flap, the speed of a propeller.
    # A command of several things gives the tuple of their signals.
    input_of: dict[Handle, Signal | tuple[Signal, ...]] = {}
    for entry in command_map_of(craft):
        signals = tuple(
            thing.speed if isinstance(thing, Propeller) else thing.angle for thing in entry.things
        )
        input_of[entry.command] = signals[0] if len(signals) == 1 else signals
    columns = jacobian.columns
    states = [columns.index(state) for state in STATES]
    commands = [j for j, column in enumerate(columns)
                if column not in STATES and column != flight.height]
    inputs = tuple(input_of[columns[j]] for j in commands)
    j_matrix = np.asarray(jacobian.matrix, dtype=np.float64)
    inverse = np.linalg.inv(mass + added)
    a = np.zeros((8, 8))
    a[:6, :6] = inverse @ (j_matrix[:, states[:6]] - d_matrix)
    a[:6, 6:] = inverse @ j_matrix[:, states[6:]]
    a[6, 3], a[6, 5] = 1.0, math.tan(trim[flight.pitch])
    a[7, 4] = 1.0
    b = np.zeros((8, len(inputs)))
    b[:6] = inverse @ j_matrix[:, commands]
    height = (NO_HEIGHT_STATE,) if flight.height in columns else ()
    return LinearModel(
        states=STATES,
        inputs=inputs,
        a=a,
        b=b,
        eigenvalues=np.linalg.eigvals(a).astype(np.complex128),
        made_by=dict(trim.made_by),
        health=(*jacobian.health, *height),
    )
