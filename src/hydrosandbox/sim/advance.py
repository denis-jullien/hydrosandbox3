"""The state of a flight and the inertia of one step (design 19.34).

- `State`: the body, the servos, the shafts and the flow of a craft in flight, made from a trim
  (`Simulator.state`). A user reads it by handle and sets one of the six body velocities by
  handle (a kick). `advance` (the next task of the plan) writes it.
- `WrenchMatrix`: a 6 x 6 matrix of wrench rows over body velocities, by handle.
- `make_state`, `measure_inertia`: what `Simulator` calls.

The inertia of one step ("The inertia of one step", design 19.34): for each of the six body
velocities, two copies of the flow state; two flow steps at `nu + d e_j` on one copy and two at
`nu - d e_j` on the other; the wrench of a step is the sum of the part wrenches. With `W1` the
first step and `W2` the second:

- `K[:, j] = -(W1_plus - W1_minus) dt / (2 d)`: the whole inertia of one step.
- `Ma[:, j] = -((W1_plus - W1_minus) - (W2_plus - W2_minus)) dt / (2 d)`: the part that needs
  an acceleration.

`d` is the step of `linearize` (`velocity_steps`). That choice has no source: it is measured. It
is 24 flow steps. The flow state of the `State` is not stepped; only copies are.
"""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from types import MappingProxyType
from typing import Any

import numpy as np
from numpy.typing import NDArray

from hydrosandbox._checks import is_real
from hydrosandbox.definition.parts import Servo, Shaft
from hydrosandbox.errors import InvalidDefinition, TrimFailed, UnknownKeys
from hydrosandbox.flight import flight
from hydrosandbox.handles import Handle, Quantity, Signal
from hydrosandbox.sim import body
from hydrosandbox.sim.linearize import VELOCITIES, velocity_steps
from hydrosandbox.sim.trim import (
    ROW_ORDER,
    Trim,
    TrimContext,
    context_of,
    flow_state_of,
    problem_of,
)


@dataclass(frozen=True, eq=False)
class WrenchMatrix:
    """A 6 x 6 matrix of the six rows of a wrench (`hs.rows`) over the six body velocities.

    - `rows`: the six handles of `hs.rows`. `columns`: `flight.surge`, `sway`, `heave`,
      `roll_rate`, `pitch_rate`, `yaw_rate`.
    - `matrix` (6, 6): read-only. `of(row, column)`: one entry. A handle that is not a row or a
      column of this matrix gives `UnknownKeys`.
    """

    rows: tuple[Quantity, ...]
    columns: tuple[Handle, ...]
    matrix: NDArray[np.float64]

    def __post_init__(self) -> None:
        array = np.array(self.matrix, dtype=np.float64)
        array.flags.writeable = False
        object.__setattr__(self, "matrix", array)

    def of(self, row: Quantity, column: Handle) -> float:
        """The entry of `row` and `column`."""
        missing = [
            str(h) for h, known in ((row, self.rows), (column, self.columns)) if h not in known
        ]
        if missing:
            raise UnknownKeys(
                f"wrench matrix: not a row or a column of this matrix: {', '.join(missing)}",
                data={"keys": missing},
            )
        return float(self.matrix[self.rows.index(row), self.columns.index(column)])


def _matrix(values: NDArray[np.float64]) -> WrenchMatrix:
    return WrenchMatrix(ROW_ORDER, VELOCITIES, values)


def _read_only(values: NDArray[np.float64]) -> NDArray[np.float64]:
    array = np.array(values, dtype=np.float64)
    array.flags.writeable = False
    return array


class State:
    """A craft in flight (design 19.34). `Simulator.state(trim)` makes it; its constructor is
    internal.

    - `state[handle]`: a body velocity (`flight.surge` ... `flight.yaw_rate`), `flight.roll`,
      `flight.pitch`, `flight.speed` (the size of the linear velocity), a servo `angle` or
      `rate`, or a shaft `speed`. Any other handle: `UnknownKeys`.
    - `state[quantity] = value`: sets one of the six body velocities (a kick). Any other handle
      is refused with `UnknownKeys` that names it; a value that is not finite is
      `InvalidDefinition`. The momentum of the step before changes with the velocity (a kick is
      not a change of the flow).
    - `time_s`, `steps`: the time and the count of steps made by `advance`.
    - `position_m` (3,) in NED, `attitude` (4,) the unit quaternion (scalar first, body to NED):
      read-only copies.
    - `held`: the held body velocities, in the order of `nu`.
    - `step_inertia`, `mass_added`: the `WrenchMatrix` of `K` and `Ma`.
    - `faulted`: True after a fault of the body update (design 19.34, "A fault").
    - `made_by`: the identities of the simulator that made the state (the form of
      `Trim.made_by`).
    - `copy()`: a copy with its own flow state. The two fly alone.

    The flow state, the last acceleration, the momentum of the step before, the servo angles and
    rates and the shaft speeds are private fields that `advance` writes.
    """

    def __init__(
        self,
        *,
        context: TrimContext,
        wired: frozenset[Signal],
        made_by: Mapping[str, str],
        held: tuple[Quantity, ...],
        nu: NDArray[np.float64],
        attitude: NDArray[np.float64],
        angles: Mapping[Signal, float],
        rates: Mapping[Signal, float],
        speeds: Mapping[Signal, float],
        flow: Any,
        momentum: NDArray[np.float64],
    ) -> None:
        self._context = context
        self._wired = wired
        self._made_by: Mapping[str, str] = MappingProxyType(dict(made_by))
        self._held = held
        self._nu = np.array(nu, dtype=np.float64)
        self._attitude = np.array(attitude, dtype=np.float64)
        self._position = np.zeros(3)
        self._angles = dict(angles)
        self._rates = dict(rates)
        self._speeds = dict(speeds)
        self._flow = flow
        self._momentum = np.array(momentum, dtype=np.float64)
        self._accel = np.zeros(6)
        self._time_s = 0.0
        self._steps = 0
        self._faulted: str | None = None
        self._k = _matrix(np.zeros((6, 6)))
        self._ma = _matrix(np.zeros((6, 6)))

    @property
    def made_by(self) -> Mapping[str, str]:
        """The identities of the simulator that made the state: a read-only mapping of the form
        of `Trim.made_by`."""
        return self._made_by

    @property
    def time_s(self) -> float:
        """The time of the state in s."""
        return self._time_s

    @property
    def steps(self) -> int:
        """The count of steps made."""
        return self._steps

    @property
    def position_m(self) -> NDArray[np.float64]:
        """The position of the body origin in NED, a read-only copy (3,)."""
        return _read_only(self._position)

    @property
    def attitude(self) -> NDArray[np.float64]:
        """The attitude, a unit quaternion, scalar first, body to NED: a read-only copy (4,)."""
        return _read_only(self._attitude)

    @property
    def held(self) -> tuple[Quantity, ...]:
        """The held body velocities, in the order of `nu`."""
        return self._held

    @property
    def step_inertia(self) -> WrenchMatrix:
        """`K`, the whole inertia of one step (kg, kg m, kg m2)."""
        return self._k

    @property
    def mass_added(self) -> WrenchMatrix:
        """`Ma`, the part of `K` that needs an acceleration."""
        return self._ma

    @property
    def faulted(self) -> bool:
        """True when the state has a fault of the body update."""
        return self._faulted is not None

    def _values(self) -> dict[Handle, float]:
        roll, pitch = body.roll_pitch(self._attitude)
        values: dict[Handle, float] = {
            quantity: float(self._nu[place]) for place, quantity in enumerate(VELOCITIES)
        }
        values[flight.roll], values[flight.pitch] = roll, pitch
        values[flight.speed] = float(np.linalg.norm(self._nu[:3]))
        for signals in (self._angles, self._rates, self._speeds):
            values.update(signals.items())
        return values

    def __getitem__(self, handle: Handle) -> float:
        values = self._values()
        if handle not in values:
            raise UnknownKeys(
                f"state: {handle} is not a handle of this state; known: "
                f"{', '.join(str(h) for h in values)}",
                data={"keys": [str(handle)]},
            )
        return values[handle]

    def __setitem__(self, handle: Quantity, value: float) -> None:
        if handle not in VELOCITIES:
            raise UnknownKeys(
                f"state: {handle} cannot be set; only a body velocity can: "
                f"{', '.join(str(h) for h in VELOCITIES)}",
                data={"keys": [str(handle)]},
            )
        if not is_real(value) or not math.isfinite(float(value)):
            raise InvalidDefinition(
                f"state: the value {value!r} of {handle} is not a finite number",
                data={"keys": [str(handle)]},
            )
        place = VELOCITIES.index(handle)
        change = np.zeros(6)
        change[place] = float(value) - self._nu[place]
        self._nu[place] = float(value)
        mass = body.mass_matrix(self._context.vessel, self._angles)
        self._momentum = self._momentum + mass @ change

    def copy(self) -> State:
        """A copy with its own flow state (a step of one does not change the other)."""
        out = State(
            context=self._context, wired=self._wired, made_by=self.made_by, held=self._held,
            nu=self._nu, attitude=self._attitude, angles=self._angles, rates=self._rates,
            speeds=self._speeds, flow=self._context.engine.copy_state(self._flow),
            momentum=self._momentum,
        )
        out._position = self._position.copy()
        out._accel = self._accel.copy()
        out._time_s, out._steps, out._faulted = self._time_s, self._steps, self._faulted
        out._k, out._ma = self._k, self._ma
        return out


def _held(held: Sequence[Quantity]) -> tuple[Quantity, ...]:
    """The held quantities in the order of `nu`. A quantity given two times is taken one time."""
    wrong = [str(h) for h in held if h not in VELOCITIES]
    if wrong:
        raise UnknownKeys(
            f"state: held takes body velocities only ({', '.join(str(h) for h in VELOCITIES)}); "
            f"not: {', '.join(wrong)}",
            data={"keys": wrong},
        )
    return tuple(h for h in VELOCITIES if h in held)


def make_state(trim: Trim, held: Sequence[Quantity]) -> State:
    """The state at `trim`: the body at the origin of NED with roll 0, the pitch of the trim and
    yaw 0; `nu` and the servo angles of the trim; servo rates and shaft speeds 0; a copy of the
    settled flow state; `K` and `Ma` measured. The caller checked that the trim is its own."""
    held_in_order = _held(held)
    problem = problem_of(trim)
    context = context_of(problem)
    vessel = context.vessel
    angles: dict[Signal, float] = {}
    rates: dict[Signal, float] = {}
    speeds: dict[Signal, float] = {}
    for name in vessel.part_names():
        part = vessel.part(name)
        if isinstance(part, Servo):
            angles[part.angle] = trim.angles[part.angle]
            rates[part.rate] = 0.0
        elif isinstance(part, Shaft):
            speeds[part.speed] = 0.0
    nu = np.array(trim.nu, dtype=np.float64)
    state = State(
        context=context, wired=problem.wired, made_by=trim.made_by, held=held_in_order, nu=nu,
        attitude=body.quaternion(0.0, trim[flight.pitch]), angles=angles, rates=rates,
        speeds=speeds, flow=context.engine.copy_state(flow_state_of(trim)),
        momentum=body.mass_matrix(vessel, angles) @ nu,
    )
    measure_inertia(state)
    return state


def measure_inertia(state: State) -> None:
    """`K` and `Ma` again, at the present `nu`, servo angles and flow state of `state` (module
    docstring). The state does not change but for the two matrices. A faulted state is refused
    (`InvalidDefinition`) and no flow step is made. A linear velocity of size zero is refused
    (`InvalidDefinition`) before a flow step: the step `d` is then zero; the state keeps its
    matrices. A flow step with a fault gives `TrimFailed` with the column and the health lines:
    the class name comes from the trim, and the measurement uses it for a fault of its flow."""
    if state._faulted is not None:
        raise InvalidDefinition(
            f"measure_inertia: this state has a fault ({state._faulted}); make a new state",
            data={"fault": state._faulted},
        )
    if not np.any(state._nu[:3] != 0.0):
        raise InvalidDefinition(
            "measure_inertia: the linear velocity of the state is zero; the measurement needs a "
            "speed that is not zero (its step is U tan(0.1 deg))",
            data={"nu": state._nu.tolist()},
        )
    context, engine = state._context, state._context.engine
    angles = {s: v for s, v in state._angles.items() if s in state._wired}
    steps = velocity_steps(state._nu, context.span_m)
    k_matrix = np.zeros((6, 6))
    ma_matrix = np.zeros((6, 6))
    for j, column in enumerate(VELOCITIES):
        wrench: list[list[NDArray[np.float64]]] = []
        for sign in (1.0, -1.0):
            nu = state._nu.copy()
            nu[j] += sign * steps[j]
            flow = engine.copy_state(state._flow)
            made: list[NDArray[np.float64]] = []
            for count in (1, 2):
                out = engine.step(flow, nu, angles)
                if out.part_wrench is None:
                    raise TrimFailed(
                        f"measure_inertia: flow step {count} of the {sign:+.0f} step of {column} "
                        f"has a fault; health: {'; '.join(out.health) or 'none'}",
                        data={"column": str(column), "sign": sign, "health": list(out.health)},
                    )
                made.append(np.asarray(out.part_wrench, dtype=np.float64).sum(axis=0))
            wrench.append(made)
        plus, minus = wrench
        scale = context.dt_s / (2.0 * steps[j])
        k_matrix[:, j] = -(plus[0] - minus[0]) * scale
        ma_matrix[:, j] = -((plus[0] - minus[0]) - (plus[1] - minus[1])) * scale
    state._k, state._ma = _matrix(k_matrix), _matrix(ma_matrix)
