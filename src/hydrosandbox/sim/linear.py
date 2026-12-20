"""`linear_model`: the matrices A and B of the small motions about a trim (design 19.34, "The
linear model").

The states are the six body velocities, the roll and the pitch, then, with a free surface, the
height (`flight.height`, the last state). The inputs are the joint and flap
angles, then the speed of each propeller with an `OpenWater` record (design 19.36, "`linearize`
and the linear model"), one input for each command of the craft. A command that drives several
things gives the tuple of their signals (ruling T20). All values are the difference from the
trim.

    (M + Ma) d(nu)/dt = J_nu d(nu) + J_att d(roll, pitch) + J_h d(height) - D d(nu)
                        + J_cmd d(inputs)
    d(roll)/dt = p + tan(pitch) r        d(pitch)/dt = q
    d(height)/dt = sin(pitch) d(u) - cos(pitch) d(w) + (u cos(pitch) + w sin(pitch)) d(pitch)
                   - v cos(pitch) d(roll)

(`pitch`, `u`, `v`, `w`: the values of the trim; `J_h d(height)` and the height row only with a
free surface.)

- `J` is the `Jacobian` of `linearize`. A command of an angle column has the flow part and the
  statics part. A joint or flap angle replaces its command: the model has no actuator dynamics. A
  propeller speed replaces its command in the same way: the model has no dynamics of the speed.
- `M` is the mass matrix at the joint and flap angles of the trim. `Ma` is the added mass that
  `measure_inertia` gives at the settled state of the trim.
- `D` is the derivative of `rotating_axes_term(M nu, nu)` over `nu` at the trim, by central
  differences of step 1e-6 (`rotating_axes_derivative`). The term is quadratic in `nu`: the
  difference is exact to rounding.
- With an `OpenWater` record the thrust is in `J` (the velocity columns and the columns of the
  propeller speeds).
  With no record the wrench from outside (the stand-in thrust) is constant: it has no column and
  no term.

Sources: the equation of motion is `fossen2011` Eq. 3.1. The mass matrix is Eq. 3.44. The
roll rate is Eq. 2.29 (the component form of the attitude kinematics, Eq. 2.26) at roll 0.
The height rate is the down row of the position kinematics `p_dot = R(Theta) v`
(`fossen2011` Eq. 2.20), in the component form of Eq. 2.23:
`D_dot = -u sin(pitch) + v cos(pitch) sin(roll) + w cos(pitch) cos(roll)`, and
`height = -D`, so `height_dot = u sin(pitch) - v cos(pitch) sin(roll) - w cos(pitch) cos(roll)`.
The height row above is this relation at roll 0. `steinert2026` Eq. 1 and 5 have the height
as a state with `h_dot = -w` (w: the down velocity in the NED frame, so the same relation
before the turn to body axes). `j_oceaneng_02_0042004` (kim2004) section 2.2 has the states
`z`, `theta`, `z_dot`, `theta_dot` of a heave-pitch model. Those two put the origin at the
CG. Here the point is the body origin: `flight.height` is the height of the body origin
above calm water (positive up; `solver.surface.pose_of`), and `nu[:3]` is the velocity of the
body origin, the `v` of Eq. 2.20 (`p` is the position of the body origin `o_b`). So the
point of the height and the point of the velocity are the same, and the pitch moves the
height through `(u cos(pitch) + w sin(pitch)) d(pitch)` only: there is no lever-arm term.
At a level trim (no vertical earth velocity) that factor is the speed U.
The linearization about the trim (the derivative `D`, the use of `Ma` on the left side, the
columns of the command, the height row as the derivative of Eq. 2.23 at the trim) is the
writer's algebra: it has no source.

Limits: the model has no memory of the wake, no actuator dynamics and no wake of a
rotation that changes in time. The trim must be straight: the roll and the three rates are 0.
The kinematic rows and the terms that the model leaves out need this; a trim in a turn would
give wrong rows.

With a free surface (free-surface design 6) the `Jacobian` has the column `flight.height`, and
the model has the height as its ninth and last state (stage 5 decisions, item 5): the column
`J_h` goes in `a` over `(M + Ma)`, the height row is the kinematic row above, and the roll and
pitch rows have 0 in the height column. The height is last so that the first eight states keep
their places (a reader by place, as `_roll_pole` of `scripts/validate_free_surface.py`, reads
the same state). With `"none"` the model has the eight states of before and the same bits.
`Ma` is measured at the pose of the trim (a stated limit of `linearize`). The model reads the
columns of the `Jacobian` by their handles.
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
from hydrosandbox.health import HealthLine, health_records, texts
from hydrosandbox.sim import body
from hydrosandbox.sim.advance import make_state
from hydrosandbox.sim.linearize import ATTITUDES, VELOCITIES, Jacobian
from hydrosandbox.sim.trim import Trim, context_of, problem_of

STATES: Final = (*VELOCITIES, *ATTITUDES)
"""The states of a model with `free_surface` `"none"`, in order. With a free surface the model
also has `flight.height`, last (module docstring). `LinearModel.states` gives the states of a
model."""

D_STEP: Final = 1e-6
"""The step of the central differences of `D`: the writer's call (the term is quadratic in `nu`:
a central difference is exact to rounding)."""


@dataclass(frozen=True, eq=False)
class LinearModel:
    """The small motions about a trim: `d(state)/dt = A d(state) + B d(inputs)` (module
    docstring).

    - `states`: `flight.surge`, `sway`, `heave`, `roll_rate`, `pitch_rate`, `yaw_rate`,
      `roll`, `pitch`, then `height` with a free surface (`n` = 8, or 9 with the height).
      `inputs`: one input for each command column of the `Jacobian`, in its
      order: the `angle` handle of the joint or the flap of each command of an angle (in the
      order of the command map), then the `speed` handle of the propeller of each command of a
      speed that has a column (a propeller with an `OpenWater` record; design 19.36). A command
      that drives several things gives the tuple of their handles. An input is keyed by the
      signal of the thing, or by the tuple of the signals for a command over several things, as
      the model is built (ruling T20). The model has no actuator dynamics: the angle or the speed
      stands for its command, so no input is keyed by the command itself.
    - `a` (n, n) and `b` (n, m): read-only. A row is a state, a column is a state or an input.
    - `eigenvalues` (n,): of `a`, complex, read-only.
    - `made_by`: the ids of its trim (`Trim.made_by`, `simulator.TRIM_IDS`). The model reads
      the trim and no law of an actuator, so the actuation id is not in it (design 6.7 names
      it; a kept model has the key of its trim).
    - `health_lines`: the health lines of the `Jacobian` that the model was made from
      (`Jacobian.health_lines`; records, `hydrosandbox.health`). `health` (a property) gives
      their texts (`Jacobian.health`).

    `a_of(state_row, state_column)` and `b_of(state_row, input_column)` take handles. For
    `b_of`, the signal of one thing of a command of several things also names the column of
    that command: the entry is the derivative when all the things of the command move together,
    not when the one thing moves alone. A handle that is not in the model gives `UnknownKeys`.

    Sources: `fossen2011` Eq. 3.1 (the equation), Eq. 3.44 (the mass matrix), Eq. 2.29 (the
    roll rate; Eq. 2.26 is its matrix form), Eq. 2.23 (the height rate; Eq. 2.20 is its matrix
    form). The linearization about the trim is the writer's algebra (19.34 says the same).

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
    health_lines: tuple[HealthLine, ...]

    def __post_init__(self) -> None:
        object.__setattr__(self, "made_by", MappingProxyType(dict(self.made_by)))
        for name, kind in (("a", np.float64), ("b", np.float64), ("eigenvalues", np.complex128)):
            array = np.array(getattr(self, name), dtype=kind)
            array.flags.writeable = False
            object.__setattr__(self, name, array)
        object.__setattr__(self, "health_lines",
                           health_records(self.health_lines, "a LinearModel"))

    @property
    def health(self) -> tuple[str, ...]:
        """The text of each condition of `health_lines` (`health.texts`, as `Jacobian.health`)."""
        return texts(self.health_lines)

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


def rotating_axes_derivative(
    mass: NDArray[np.float64], nu: NDArray[np.float64]
) -> NDArray[np.float64]:
    """`D` (6, 6): the derivative of `body.rotating_axes_term(mass @ nu, nu)` (`C(nu) nu` of
    `fossen2011` Eq. 3.46) over `nu` at `nu`, by central differences of step `D_STEP`. The term
    is quadratic in `nu`, so the difference is exact to rounding. `linear_model` uses it, and the
    identification record (`scripts/identification_record.py`) writes it."""
    nu = np.asarray(nu, dtype=np.float64)
    d_matrix = np.zeros((6, 6))
    for j in range(6):
        step = np.zeros(6)
        step[j] = D_STEP
        d_matrix[:, j] = (
            body.rotating_axes_term(mass @ (nu + step), nu + step)
            - body.rotating_axes_term(mass @ (nu - step), nu - step)
        ) / (2.0 * D_STEP)
    return d_matrix


def linear_model(trim: Trim, jacobian: Jacobian) -> LinearModel:
    """The `LinearModel` of `trim` from its `Jacobian` (module docstring). The caller checked
    that the trim is its own and that `jacobian` is the `Jacobian` of `trim`."""
    context = context_of(problem_of(trim))
    craft = context.craft
    mass = body.mass_matrix(craft, trim.angles)
    added = make_state(trim, ()).mass_added.matrix
    nu = np.asarray(trim.nu, dtype=np.float64)
    d_matrix = rotating_axes_derivative(mass, nu)
    # The input of a command column: the angle of a joint or a flap, the speed of a propeller.
    # A command of several things gives the tuple of their signals.
    input_of: dict[Handle, Signal | tuple[Signal, ...]] = {}
    for entry in command_map_of(craft):
        signals = tuple(
            thing.speed if isinstance(thing, Propeller) else thing.angle for thing in entry.things
        )
        input_of[entry.command] = signals[0] if len(signals) == 1 else signals
    columns = jacobian.columns
    # With a free surface the height is the last state (module docstring).
    model_states = (*STATES, flight.height) if flight.height in columns else STATES
    states = [columns.index(state) for state in STATES]
    commands = [j for j, column in enumerate(columns) if column not in model_states]
    inputs = tuple(input_of[columns[j]] for j in commands)
    j_matrix = np.asarray(jacobian.matrix, dtype=np.float64)
    inverse = np.linalg.inv(mass + added)
    n = len(model_states)
    pitch = trim[flight.pitch]
    a = np.zeros((n, n))
    a[:6, :6] = inverse @ (j_matrix[:, states[:6]] - d_matrix)
    a[:6, 6:8] = inverse @ j_matrix[:, states[6:]]
    a[6, 3], a[6, 5] = 1.0, math.tan(pitch)
    a[7, 4] = 1.0
    if n == 9:
        # The height column over (M + Ma), and the height row: `fossen2011` Eq. 2.23 at roll 0
        # (module docstring). Its own product, so the first eight columns keep their bits.
        a[:6, 8] = inverse @ j_matrix[:, columns.index(flight.height)]
        u, v, w = (float(value) for value in nu[:3])
        cp, sp = math.cos(pitch), math.sin(pitch)
        a[8, 0], a[8, 2] = sp, -cp
        a[8, 6] = -v * cp
        a[8, 7] = u * cp + w * sp
    b = np.zeros((n, len(inputs)))
    b[:6] = inverse @ j_matrix[:, commands]
    return LinearModel(
        states=model_states,
        inputs=inputs,
        a=a,
        b=b,
        eigenvalues=np.linalg.eigvals(a).astype(np.complex128),
        made_by=dict(trim.made_by),
        health_lines=jacobian.health_lines,
    )
