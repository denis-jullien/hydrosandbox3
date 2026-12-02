"""`linearize`: the derivatives of the six rows at a trim (design 19.32).

The rows are the wrench of the craft about the body origin in body axes (`hs.rows`). The
columns are handles.

- A flow column (a body velocity, a rate, a servo command): central differences of the wrench
  of `settle` (the lattice and the section drag), on two copies of the settled state of the
  trim, at plus and minus the step, plus the junction and pod drag (with the viscous record of
  the config) and the propeller wrench (with an `OpenWater` record) at the same point
  (`with_terms`; design 19.36, "Where the terms enter"). The other values stay at the trim.
  The attitude stays at the trim too: the weight and the buoyancy do not change with a velocity
  or a rate, so those columns have the flow wrench only.
- A shaft column (the command of a shaft that drives a propeller with an `OpenWater` record,
  design 19.36): the central difference of the propeller wrench over the shaft speed, at the
  body velocities and the angles of the trim. The shaft speed does not change the flow, so this
  column has no march; the shaft speed replaces its command (the speed at a steady state).
- The roll and the pitch column: the weight and the buoyancy in closed form (`fossen2011`
  section 2.2.1 and section 4.1, Eq. 4.3 to 4.5). The derivative of `R^T (0, 0, 1)` is taken
  by hand. Their spread is 0. The junction, pod and propeller terms do not change with the
  attitude at fixed body velocities, so these columns do not have them.
- A command column is the derivative of the whole wrench: the flow part by the marches plus
  the derivative of the weight and the buoyancy over the command (the masses and the volumes of
  the parts on the frame of the servo move with it), by a central difference at the same step,
  with the attitude at the trim. A velocity or rate column has the flow part only.
- Two steps, `h` and `2 h`, also for the terms with no march. `matrix` is at `h`. `spread` is
  the matrix at `h` minus the matrix at `2 h`. An entry whose spread is above 0.1 % of the
  largest entry of its row is in `health`.
- The steps: 0.1 deg for a command, `U tan(0.1 deg)` for a velocity, `U tan(0.1 deg) / span`
  for a rate. `U` is the speed of the trim, `span` is `largest_span_m`. The numbers have no
  source (design 19.32). The step of a shaft command is `SHAFT_STEP_REVPS` (0.5 rev/s, a call of
  the plan `2026-11-27-force-balance`).
- Each march is settled in the six rows (the rule of `settle`), also a march of a column that
  moves no solved row.
- A steady rotation rate gives a curved wake. The derivative is that of the steady turn: a
  quasi-steady derivative with no lag of the wake.
- The added mass and the A and B matrices come with the second design.
"""

from __future__ import annotations

import math
from collections.abc import Mapping
from dataclasses import dataclass
from types import MappingProxyType
from typing import TYPE_CHECKING, Any, Final

import numpy as np
from numpy.typing import NDArray

from hydrosandbox.definition.parts import Servo, Shaft
from hydrosandbox.errors import TrimFailed, UnknownKeys
from hydrosandbox.flight import flight
from hydrosandbox.handles import Handle, Quantity, Signal
from hydrosandbox.sim.statics import (
    G_MS2,
    buoyancy_wrench,
    masses,
    volumes,
    weight_wrench,
)
from hydrosandbox.sim.trim import (
    ROW_ORDER,
    SHAFT_STEP_REVPS,
    STEP_DEG,
    Trim,
    TrimProblem,
    context_of,
    flow_state_of,
    problem_of,
    settle,
    with_terms,
)
from hydrosandbox.wrench import Wrench

if TYPE_CHECKING:
    from hydrosandbox.definition.vessel import Vessel

SPREAD_FLAG: Final = 1e-3
"""An entry whose spread is above this fraction of the largest entry of its row is in `health`
(design 19.32; no source)."""

VELOCITIES: Final = (
    flight.surge,
    flight.sway,
    flight.heave,
    flight.roll_rate,
    flight.pitch_rate,
    flight.yaw_rate,
)
"""The body velocities, in the order of `nu`."""

ATTITUDES: Final = (flight.roll, flight.pitch)
"""The columns of closed form."""


def velocity_steps(nu: NDArray[np.float64], span_m: float) -> NDArray[np.float64]:
    """The step `h` of each body velocity (6,): `U tan(0.1 deg)` for a linear velocity, that value
    over `span_m` for a rate. `U` is the size of the linear velocity of `nu`. The numbers have no
    source (design 19.32). The inertia measurement of the flight uses the same steps (design
    19.34)."""
    step = float(np.linalg.norm(nu[:3])) * math.tan(math.radians(STEP_DEG))
    return np.array([step] * 3 + [step / span_m] * 3)


@dataclass(frozen=True, eq=False)
class Jacobian:
    """The derivative of the six rows at a trim (design 19.32).

    - `rows`: the six rows (`hs.rows`). `columns`: `flight.surge`, `sway`, `heave`, `roll_rate`,
      `pitch_rate`, `yaw_rate`, `roll`, `pitch`, then each servo command of the vessel in the
      order of `vessel.controls()`, then the command of each shaft that drives a propeller with
      an `OpenWater` record, in the same order (design 19.36). Another shaft has no column.
    - `matrix` (6, n): the derivative at the step `h`, in N or N m for each unit of the column
      (a velocity or rate column: flow part by central differences, with the junction, pod and
      propeller terms; a servo command column: that flow part plus statics part; a shaft
      column: the propeller term only; the roll and pitch columns: closed form).
    - `spread` (6, n): the matrix at `h` minus the matrix at `2 h`. It is 0 in the roll and
      pitch columns.
    - `health`: the lines of the engine, the entries whose spread is above 0.1 % of the largest
      entry of their row (the row, the column and the two values), then the build lines of
      the simulator (the line of `junction_without_core`, the notes of the propellers on a
      joint frame, the viscous line and the viscous notes). It has no line of the section
      tables and no line of the propellers (`propeller_loads`): those of the trim point are in
      `Trim.health`, and the differences are at points one step from it (`Settled.table_health`
      and the lines of `with_terms` are not read).
    - `steps`: the count of steps of all the marches. `made_by`: the identities of the
      simulator (the form of `Trim.made_by`).

    `of(row, column)` and `spread_of(row, column)` take two handles; a handle that is not in
    the Jacobian gives `UnknownKeys`.
    """

    rows: tuple[Quantity, ...]
    columns: tuple[Handle, ...]
    matrix: NDArray[np.float64]
    spread: NDArray[np.float64]
    health: tuple[str, ...]
    steps: int
    made_by: Mapping[str, str]

    def __post_init__(self) -> None:
        object.__setattr__(self, "made_by", MappingProxyType(dict(self.made_by)))
        for name in ("matrix", "spread"):
            array = np.array(getattr(self, name), dtype=np.float64)
            array.flags.writeable = False
            object.__setattr__(self, name, array)

    def _index(self, row: Quantity, column: Handle) -> tuple[int, int]:
        missing = [
            str(h) for h, known in ((row, self.rows), (column, self.columns)) if h not in known
        ]
        if missing:
            raise UnknownKeys(
                f"jacobian: not a row or a column of this Jacobian: {', '.join(missing)}",
                data={"keys": missing},
            )
        return self.rows.index(row), self.columns.index(column)

    def of(self, row: Quantity, column: Handle) -> float:
        """The derivative of `row` over `column` at the step `h`."""
        i, j = self._index(row, column)
        return float(self.matrix[i, j])

    def spread_of(self, row: Quantity, column: Handle) -> float:
        """The spread of the entry (`row`, `column`): the value at `h` minus the value at `2 h`."""
        i, j = self._index(row, column)
        return float(self.spread[i, j])


def _statics_columns(trim: Trim) -> NDArray[np.float64]:
    """The derivative of the weight and buoyancy wrench over roll and pitch (6, 2), at roll 0
    and the pitch of the trim. `R^T e_z = (-sin p, cos p sin r, cos p cos r)`, so at roll 0:
    the derivative over roll is `(0, cos p, 0)` and over pitch is `(-cos p, 0, -sin p)`."""
    context = context_of(problem_of(trim))
    pitch = trim[flight.pitch]
    cp, sp = math.cos(pitch), math.sin(pitch)
    direction = (np.array([0.0, cp, 0.0]), np.array([-cp, 0.0, -sp]))
    loads = (
        (G_MS2, masses(context.vessel, trim.angles)),
        (-context.density_kgm3 * G_MS2, volumes(context.vessel, context.mesh, trim.angles)),
    )
    out = np.zeros((6, 2))
    for column, down in enumerate(direction):
        for factor, points in loads:
            for load in points:
                wrench = Wrench.of_force(factor * load.value * down, load.at_m)
                out[:3, column] += wrench.force_n
                out[3:, column] += wrench.moment_nm
    return out


def _statics(trim: Trim, angles: Mapping[Signal, float]) -> NDArray[np.float64]:
    """The weight and buoyancy wrench (6,) at the attitude of the trim and the servo `angles`."""
    context = context_of(problem_of(trim))
    pitch = trim[flight.pitch]
    return weight_wrench(masses(context.vessel, angles), 0.0, pitch) + buoyancy_wrench(
        volumes(context.vessel, context.mesh, angles), 0.0, pitch, context.density_kgm3
    )


def _commands(vessel: Vessel[Any]) -> list[Servo]:
    """The servos of `vessel` in the order of `vessel.controls()`."""
    servos = {
        part.command: part
        for part in (vessel.part(name) for name in vessel.part_names())
        if isinstance(part, Servo)
    }
    return [servos[command] for command in vessel.controls() if command in servos]


def _shafts(problem: TrimProblem) -> list[Shaft]:
    """The shafts that drive a propeller with an `OpenWater` record (`shaft_unknowns`, tied or
    not), in the order of `vessel.controls()`. Another shaft has no column."""
    vessel = context_of(problem).vessel
    driven = set(problem.shaft_unknowns)
    shafts = {
        part.command: part
        for part in (vessel.part(name) for name in vessel.part_names())
        if isinstance(part, Shaft) and part.command in driven
    }
    return [shafts[command] for command in vessel.controls() if command in shafts]


def linearize(trim: Trim, lines: tuple[str, ...]) -> Jacobian:
    """The `Jacobian` of the six rows at `trim` (module docstring). `lines`: the lines of the
    simulator that `health` gets last.

    A march that does not settle, or a step with a fault, gives `TrimFailed` (see `settle`) that
    names the column: there is no `Jacobian` with a `nan`."""
    problem = problem_of(trim)
    context = context_of(problem)
    engine = context.engine
    servos = _commands(context.vessel)
    shafts = _shafts(problem)
    angle_step = math.radians(STEP_DEG)
    steps = velocity_steps(trim.nu, context.span_m)
    # (the column, the index of its place in `nu` or None, the step h)
    flow: list[tuple[Handle, int | None, float]] = [
        (column, place, float(steps[place])) for place, column in enumerate(VELOCITIES)
    ]
    flow += [(servo.command, None, angle_step) for servo in servos]
    columns = (
        *VELOCITIES,
        *ATTITUDES,
        *(servo.command for servo in servos),
        *(shaft.command for shaft in shafts),
    )
    matrices = [np.zeros((6, len(columns))), np.zeros((6, len(columns)))]
    count = 0
    engine_lines: list[str] = []
    for column, place, base in flow:
        j = columns.index(column)
        for which, size in enumerate((base, 2.0 * base)):
            wrench: list[NDArray[np.float64]] = []
            held: list[NDArray[np.float64]] = []
            for sign in (1.0, -1.0):
                nu, angles = trim.nu.copy(), dict(trim.angles)
                if place is not None:
                    nu[place] += sign * size
                else:
                    angles[next(s.angle for s in servos if s.command == column)] += sign * size
                    held.append(_statics(trim, angles))
                try:
                    settled = settle(problem, engine.copy_state(flow_state_of(trim)), nu, angles)
                except TrimFailed as error:
                    raise TrimFailed(
                        f"linearize: the march of the column {column} ({sign:+.0f} step, size "
                        f"{size:.3g}) failed: {error.message}",
                        data={**error.data, "column": str(column), "sign": sign},
                    ) from None
                count += settled.steps
                engine_lines.extend(settled.health)
                wrench.append(with_terms(problem, settled.wrench, nu, angles, trim.speeds))
            matrices[which][:, j] = (wrench[0] - wrench[1]) / (2.0 * size)
            if held:
                matrices[which][:, j] += (held[0] - held[1]) / (2.0 * size)
    for shaft in shafts:
        j = columns.index(shaft.command)
        for which, size in enumerate((SHAFT_STEP_REVPS, 2.0 * SHAFT_STEP_REVPS)):
            ends = [
                with_terms(
                    problem,
                    np.zeros(6),
                    trim.nu,
                    trim.angles,
                    {**trim.speeds, shaft.speed: trim.speeds[shaft.speed] + sign * size},
                )
                for sign in (1.0, -1.0)
            ]
            matrices[which][:, j] = (ends[0] - ends[1]) / (2.0 * size)
    closed = _statics_columns(trim)
    for matrix in matrices:
        matrix[:, 6:8] = closed
    matrix, spread = matrices[0], matrices[0] - matrices[1]
    health = list(dict.fromkeys(engine_lines))
    for i, row in enumerate(ROW_ORDER):
        largest = float(np.max(np.abs(matrix[i])))
        for j, column in enumerate(columns):
            if abs(spread[i, j]) > SPREAD_FLAG * largest:
                health.append(
                    f"the spread of {row} over {column} is {spread[i, j]:.4g} (value "
                    f"{matrices[0][i, j]:.6g} at h, {matrices[1][i, j]:.6g} at 2 h), above "
                    f"0.1 % of the largest entry of the row, {largest:.6g}"
                )
    return Jacobian(
        rows=ROW_ORDER,
        columns=columns,
        matrix=matrix,
        spread=spread,
        health=(*health, *lines),
        steps=count,
        made_by=dict(trim.made_by),
    )
