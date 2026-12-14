"""`linearize`: the derivatives of the six rows at a trim (design 19.32).

The rows are the wrench of the craft about the body origin in body axes (`hs.rows`). The
columns are handles.

- A flow column (a body velocity, a rate, a command of an angle): central differences of the wrench
  of `settle` (the lattice and the section drag), on two copies of the settled state of the
  trim, at plus and minus the step, plus the junction and pod drag (with the section tables of
  the solve) and the propeller wrench (with an `OpenWater` record) at the same point
  (`with_terms`; design 19.36, "Where the terms enter"). The other values stay at the trim.
  The attitude stays at the trim too: the weight and the buoyancy do not change with a velocity
  or a rate, so those columns have the flow wrench only.
- A speed column (a command of a speed that drives a propeller with an `OpenWater` record,
  design 19.36): the central difference of the propeller wrench over the propeller speed, at
  the body velocities and the angles of the trim. The propeller speed does not change the flow,
  so this column has no march; the propeller speed replaces its command (the speed at a steady
  state).
- The roll and the pitch column with `Solve.free_surface` `"none"`: the weight and the buoyancy
  in closed form (`fossen2011` section 2.2.1 and section 4.1, Eq. 4.3 to 4.5; `_statics_columns`).
  The derivative of `R^T (0, 0, 1)` is taken by hand. The junction, pod and propeller terms do
  not change with the attitude at fixed body velocities, so these columns do not have them. The
  flow does not change with the attitude: the columns are the closed form only, with a spread of
  0.
- The pose columns with a free surface (free-surface design 6; stage 5 plan tasks 6 and 7): the
  roll and the pitch columns, and the column `flight.height` after them, are the derivative of
  the whole wrench over the pose. Each is the central difference, at the pose of the trim with
  the roll, the pitch (step 0.1 deg) or the height (step `HEIGHT_STEP_M`) moved, of: `settle` on
  two copies of the settled state of the trim at the body velocities and the angles of the trim
  (the flow part, as a velocity column), the junction, pod and propeller terms with the strut
  drag at the waterline at the moved pose (`with_terms`, free-surface design 5.6), and the
  weight and the buoyancy of the lofts below the calm plane at the moved pose (`_statics`,
  free-surface design 5.4). So the closed form of `_statics_columns` is not used with a free
  surface: the clipped buoyancy changes with the height, the roll and the pitch through the
  wet volume too. These marches are internal steady solves (plan ruling P6): a moved attitude
  at the body velocities of the trim gives a small vertical velocity in the earth frame, and it
  is not refused. With `"none"` the Jacobian has no height column: the Jacobian of before, and
  no march more. The linear model takes the height column with the height as its last state
  (`sim.linear`; the height rate is `fossen2011` Eq. 2.23).
- A command column is the derivative of the whole wrench: the flow part by the marches plus
  the derivative of the weight and the buoyancy over the command (the masses and the volumes of
  the parts on the frame of the joint move with it), by a central difference at the same step,
  with the attitude at the trim. A velocity or rate column has the flow part only.
- Two steps, `h` and `2 h`, also for the terms with no march. `matrix` is at `h`. `spread` is
  the matrix at `h` minus the matrix at `2 h`. An entry whose spread is above 0.1 % of the
  largest entry of its row is a health line (`JACOBIAN_SPREAD_KIND`).
- The steps: 0.1 deg for a command, `U tan(0.1 deg)` for a velocity, `U tan(0.1 deg) / span`
  for a rate. `U` is the speed of the trim, `span` is `largest_span_m`. The numbers have no
  source (design 19.32). The step of a command of a speed is `SPEED_STEP_REVPS` (0.5 rev/s, a call
  of the plan `2026-11-27-force-balance`).
- Each march is settled in the six rows (the rule of `settle`), also a march of a column that
  moves no solved row.
- A steady rotation rate gives a curved wake. The derivative is that of the steady turn: a
  quasi-steady derivative with no lag of the wake.
- The added mass and the A and B matrices come with the second design. The added mass `Ma`
  and the inertia `K` of a flight are measured at the pose of the state (design 19.34,
  `advance.measure_inertia`); with a free surface they stay those of the start pose (a stated
  limit; cost if wrong: a wrong inertia near the plane, where the image changes the added
  mass).
"""

from __future__ import annotations

import math
from collections.abc import Mapping
from dataclasses import dataclass
from types import MappingProxyType
from typing import TYPE_CHECKING, Final

import numpy as np
from numpy.typing import NDArray

from hydrosandbox.definition.craft import command_map_of
from hydrosandbox.definition.parts import Propeller
from hydrosandbox.errors import TrimFailed, UnknownKeys
from hydrosandbox.flight import flight
from hydrosandbox.handles import Handle, Quantity, Signal
from hydrosandbox.health import HealthLine, Kind, texts, worst_lines
from hydrosandbox.sim.statics import (
    G_MS2,
    buoyancy_wrench,
    masses,
    volumes,
    weight_wrench,
)
from hydrosandbox.sim.trim import (
    ROW_ORDER,
    SPEED_STEP_REVPS,
    STEP_DEG,
    Trim,
    TrimProblem,
    context_of,
    flow_state_of,
    health_records,
    problem_of,
    settle,
    with_terms,
)
from hydrosandbox.solver.surface import Pose, pose_of
from hydrosandbox.wrench import Wrench

if TYPE_CHECKING:
    from hydrosandbox.definition.craft import CommandEntry, Craft

SPREAD_FLAG: Final = 1e-3
"""An entry whose spread is above this fraction of the largest entry of its row is a health line
(design 19.32; no source)."""

JACOBIAN_SPREAD_KIND = Kind("jacobian_spread")
"""The kind of the line of an entry whose spread is above `SPREAD_FLAG` of the largest entry of
its row (design 19.46, row A72). Subject: the row and the column. Number: the size of the spread
minus `SPREAD_FLAG` times the largest entry."""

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
"""The columns of closed form (with a free surface, also with the flow part)."""

HEIGHT_STEP_M: Final = 1e-3
"""The step `h` of the height column (m). No source: the 1 mm of check I3 of the plan (the
scale of a smooth change of the loads with the height). Cost if wrong: a smaller step divides
the settle noise by a smaller `2 h`, a larger step adds the curvature of the image loads near
the plane; the spread (`h` and `2 h`) shows both in `health`."""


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
      `pitch_rate`, `yaw_rate`, `roll`, `pitch`, then `flight.height` with a free surface (not
      with `"none"`), then each command of an angle of the craft in the
      order of `craft.controls()`, then each command of a speed that drives a propeller with
      an `OpenWater` record, in the same order (design 19.36). Another command of a speed has
      no column. Read a column by its handle (`of`, `columns.index`), not by its place.
    - `matrix` (6, n): the derivative at the step `h`, in N or N m for each unit of the column
      (a velocity or rate column: flow part by central differences, with the junction, pod and
      propeller terms; a command of an angle column: that flow part plus statics part; a speed
      column: the propeller term only; the roll and pitch columns: closed form with `"none"`;
      with a free surface the roll, pitch and height columns are the derivative of the whole
      wrench over the pose: flow, terms, weight and the buoyancy below the calm plane).
    - `spread` (6, n): the matrix at `h` minus the matrix at `2 h`. With `"none"` it is 0 in the
      roll and pitch columns.
    - `health_lines`: the health lines (design 19.46; records, `hydrosandbox.health`): the lines
      of the engine at each step of the marches, the entries whose spread is above 0.1 % of the
      largest entry of their row (`JACOBIAN_SPREAD_KIND`: the row, the column and the two
      values), and the build notes of the simulator (the line of `junction_without_core`, the
      notes of the propellers on a joint frame, the viscous line and the viscous notes). No
      line has a step (question 23). One record for each condition, the worst line by its
      number (`health.worst_lines`, ruling H17). It has no line of the section tables and no
      line of the propellers (`propeller_loads`): those of the trim point are in
      `Trim.health_lines`, and the differences are at points one step from it
      (`Settled.table_lines` and the lines of `with_terms` are not read). `health` (a
      property) gives the text of each condition: the worst line by its number, with no step
      words, the build notes last (`health.texts`).
    - `steps`: the count of steps of all the marches. `made_by`: the ids of its trim
      (`Trim.made_by`, `simulator.TRIM_IDS`).

    `of(row, column)` and `spread_of(row, column)` take two handles; a handle that is not in
    the Jacobian gives `UnknownKeys`.
    """

    rows: tuple[Quantity, ...]
    columns: tuple[Handle, ...]
    matrix: NDArray[np.float64]
    spread: NDArray[np.float64]
    health_lines: tuple[HealthLine, ...]
    steps: int
    made_by: Mapping[str, str]

    def __post_init__(self) -> None:
        object.__setattr__(self, "made_by", MappingProxyType(dict(self.made_by)))
        for name in ("matrix", "spread"):
            array = np.array(getattr(self, name), dtype=np.float64)
            array.flags.writeable = False
            object.__setattr__(self, name, array)
        object.__setattr__(self, "health_lines",
                           health_records(self.health_lines, "a Jacobian"))

    @property
    def health(self) -> tuple[str, ...]:
        """The text of each condition of `health_lines` (`health.texts`, class docstring)."""
        return texts(self.health_lines)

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
    and the pitch of the trim, each part wet in full: the roll and pitch columns with
    `free_surface` `"none"` (with a free surface the pose columns are differences of the whole
    wrench, module docstring). `R^T e_z = (-sin p, cos p sin r, cos p cos r)`, so at roll 0:
    the derivative over roll is `(0, cos p, 0)` and over pitch is `(-cos p, 0, -sin p)`."""
    context = context_of(problem_of(trim))
    pitch = trim[flight.pitch]
    cp, sp = math.cos(pitch), math.sin(pitch)
    direction = (np.array([0.0, cp, 0.0]), np.array([-cp, 0.0, -sp]))
    loads = (
        (G_MS2, masses(context.craft, trim.angles)),
        (-context.density_kgm3 * G_MS2, volumes(context.craft, context.mesh, trim.angles)),
    )
    out = np.zeros((6, 2))
    for column, down in enumerate(direction):
        for factor, points in loads:
            for load in points:
                wrench = Wrench._at(factor * load.value * down, load.at_m)
                out[:3, column] += wrench.force_n
                out[3:, column] += wrench.moment_nm
    return out


def _statics(
    trim: Trim, angles: Mapping[Signal, float], pose: Pose | None = None,
    attitude: tuple[float, float] | None = None,
) -> NDArray[np.float64]:
    """The weight and buoyancy wrench (6,) at the joint and flap `angles`, at `attitude` (roll,
    pitch; None: roll 0 and the pitch of the trim). `pose`: the pose against calm water (None
    with `"none"`): with a pose the volumes are those of the lofts below the plane
    (`statics.volumes`, free-surface design 5.4)."""
    context = context_of(problem_of(trim))
    roll, pitch = (0.0, trim[flight.pitch]) if attitude is None else attitude
    return weight_wrench(masses(context.craft, angles), roll, pitch) + buoyancy_wrench(
        volumes(context.craft, context.mesh, angles, pose), roll, pitch, context.density_kgm3
    )


def _moved_pose(trim: Trim, column: Handle, delta: float) -> tuple[Pose, tuple[float, float]]:
    """The pose of `trim` (roll 0, its pitch and its height) with `column` (`flight.roll`,
    `flight.pitch` or `flight.height`) moved by `delta` (rad or m), and its roll and pitch."""
    moved = {flight.roll: 0.0, flight.pitch: trim[flight.pitch], flight.height: trim[flight.height]}
    moved[column] += delta  # pyright: ignore[reportArgumentType]  # a pose handle
    attitude = (moved[flight.roll], moved[flight.pitch])
    return pose_of(moved[flight.height], *attitude), attitude


def _commands(craft: Craft) -> list[CommandEntry]:
    """The commands of angles (joints and flaps) of `craft`, in the order of its command map."""
    return [entry for entry in command_map_of(craft) if entry.unit == "rad"]


def _speed_entries(problem: TrimProblem) -> list[CommandEntry]:
    """The commands of speeds that drive a propeller with an `OpenWater` record
    (`speed_unknowns`, tied or not), in the order of the command map. Another command of a
    speed has no column."""
    craft = context_of(problem).craft
    driven = set(problem.speed_unknowns)
    return [entry for entry in command_map_of(craft) if entry.command in driven]


def linearize(trim: Trim, notes: tuple[HealthLine, ...]) -> Jacobian:
    """The `Jacobian` of the six rows at `trim` (module docstring). `notes`: the build notes of
    the simulator (the text of `health` gives them last).

    A march that does not settle, or a step with a fault, gives `TrimFailed` (see `settle`) that
    names the column: there is no `Jacobian` with a `nan`."""
    problem = problem_of(trim)
    context = context_of(problem)
    engine = context.engine
    turns = _commands(context.craft)
    speed_entries = _speed_entries(problem)
    angle_step = math.radians(STEP_DEG)
    steps = velocity_steps(trim.nu, context.span_m)
    # Each march is at the pose of the trim (free-surface design 5.1; None with
    # `free_surface` "none"), but those of the pose columns.
    pose = problem.pose(trim.values)
    # (the column, the index of its place in `nu` or None, the step h)
    flow: list[tuple[Handle, int | None, float]] = [
        (column, place, float(steps[place])) for place, column in enumerate(VELOCITIES)
    ]
    surface = () if pose is None else (flight.height,)
    if pose is not None:
        flow += [(column, None, angle_step) for column in ATTITUDES]
        flow += [(flight.height, None, HEIGHT_STEP_M)]
    flow += [(entry.command, None, angle_step) for entry in turns]
    columns = (
        *VELOCITIES,
        *ATTITUDES,
        *surface,
        *(entry.command for entry in turns),
        *(entry.command for entry in speed_entries),
    )
    matrices = [np.zeros((6, len(columns))), np.zeros((6, len(columns)))]
    count = 0
    engine_lines: list[HealthLine] = []
    for column, place, base in flow:
        j = columns.index(column)
        for which, size in enumerate((base, 2.0 * base)):
            wrench: list[NDArray[np.float64]] = []
            held: list[NDArray[np.float64]] = []
            for sign in (1.0, -1.0):
                nu, angles, at = trim.nu.copy(), dict(trim.angles), pose
                if place is not None:
                    nu[place] += sign * size
                elif column in (*ATTITUDES, flight.height):
                    # The whole wrench over the pose (module docstring): the statics with the
                    # clip at the moved pose.
                    at, attitude = _moved_pose(trim, column, sign * size)
                    held.append(_statics(trim, angles, at, attitude))
                else:
                    entry = next(s for s in turns if s.command == column)
                    for thing in entry.things:
                        if not isinstance(thing, Propeller):
                            angles[thing.angle] += sign * size
                    held.append(_statics(trim, angles, pose))
                try:
                    settled = settle(problem, engine.copy_state(flow_state_of(trim)), nu, angles,
                                     at)
                except TrimFailed as error:
                    raise TrimFailed(
                        f"linearize: the march of the column {column} ({sign:+.0f} step, size "
                        f"{size:.3g}) failed: {error.message}",
                        data={**error.data, "column": str(column), "sign": sign},
                    ) from None
                count += settled.steps
                engine_lines.extend(settled.health_lines)
                wrench.append(with_terms(problem, settled.wrench, nu, angles, trim.speeds, at))
            matrices[which][:, j] = (wrench[0] - wrench[1]) / (2.0 * size)
            if held:
                matrices[which][:, j] += (held[0] - held[1]) / (2.0 * size)
    for entry in speed_entries:
        j = columns.index(entry.command)
        props = [thing for thing in entry.things if isinstance(thing, Propeller)]
        for which, size in enumerate((SPEED_STEP_REVPS, 2.0 * SPEED_STEP_REVPS)):
            ends = [
                with_terms(
                    problem,
                    np.zeros(6),
                    trim.nu,
                    trim.angles,
                    {**trim.speeds, **{p.speed: trim.speeds[p.speed] + sign * size for p in props}},
                    pose,
                )
                for sign in (1.0, -1.0)
            ]
            matrices[which][:, j] = (ends[0] - ends[1]) / (2.0 * size)
    if pose is None:
        closed = _statics_columns(trim)
        for matrix in matrices:
            matrix[:, 6:8] = closed  # "none": the closed form only, the bits of before
    matrix, spread = matrices[0], matrices[0] - matrices[1]
    health = list(engine_lines)
    for i, row in enumerate(ROW_ORDER):
        largest = float(np.max(np.abs(matrix[i])))
        for j, column in enumerate(columns):
            if abs(spread[i, j]) > SPREAD_FLAG * largest:
                health.append(JACOBIAN_SPREAD_KIND.line(
                    f"the spread of {row} over {column} is {spread[i, j]:.4g} (value "
                    f"{matrices[0][i, j]:.6g} at h, {matrices[1][i, j]:.6g} at 2 h), above "
                    f"0.1 % of the largest entry of the row, {largest:.6g}",
                    subject=(str(row), str(column)),
                    number=float(abs(spread[i, j]) - SPREAD_FLAG * largest)))
    return Jacobian(
        rows=ROW_ORDER,
        columns=columns,
        matrix=matrix,
        spread=spread,
        health_lines=worst_lines((*health, *notes)),
        steps=count,
        made_by=dict(trim.made_by),
    )
