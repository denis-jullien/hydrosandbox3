"""The trim problem and stage 1 of the trim: Newton on the straight wake (design 19.32).

The steady state of a straight flight is `tau_flow + tau_weight + tau_buoyancy = 0` (`fossen2011`
Eq. 3.1 with section 4.1, Eq. 4.3 to 4.6). The form of the motion, the unknowns, the pins and
the ties is that of `analysis/trim.py` of pycontrol (design section 6, rule 6).

- `hs.STRAIGHT` is the one motion. Its solved rows are `rows.force_z` and `rows.moment_y`.
  Roll, sway and the turn rate are 0. The other rows have a value in the result only.
- The unknowns are `flight.pitch`, `flight.surge` and each servo command that is not tied (in
  the order of `vessel.controls()`). A shaft command is not an unknown: no row depends on it.
  `flight.speed` can be pinned in place of the surge. A pin on `flight.height` or on a shaft
  command is taken; its role is "no effect".
- A tie `{a: b}` gives the command `a` the value of the command `b`.
- The level path: with the speed `U` pinned, `u = U cos(pitch)` and `w = U sin(pitch)`; with
  the surge `u`, `w = u tan(pitch)`. A command is the angle of its servo at a steady state.
- Stage 1: Newton on the two solved rows with captive solves (a straight wake). The Jacobian is
  made again at each iteration by central differences of captive solves.

The numbers are those of design 19.32 (no source): the tolerance (1e-5 of the weight for a force,
1e-5 of the weight times the largest span for a moment), and the steps of the differences (0.1
deg for an angle, `U tan(0.1 deg)` for a velocity).

Calls of the trim plan (`2026-11-27-trim-and-linearize`; no source, 19.32 leaves them open): the
error `IllPosedTrim` for the count rule; the handles `rows`; 8 iterations at most in stage 1; the
rank tolerance 1e-9 of pycontrol; a free surge needs a guess.

The engine runs through its `captive` method only. A command outside the limits of its servo is
not clipped and not refused (design 19.32). Internal: `Stage1`, `stage_1` and
`straight_jacobian` are not in `hydrosandbox.__all__`.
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
from hydrosandbox.errors import (
    IllPosedTrim,
    LooksLikeDegrees,
    MissingKeys,
    RankDeficient,
    TrimFailed,
    UnknownKeys,
)
from hydrosandbox.flight import flight
from hydrosandbox.handles import Control, Handle, Quantity, Signal
from hydrosandbox.sim.statics import G_MS2, buoyancy_wrench, masses, volumes, weight_wrench

if TYPE_CHECKING:
    from collections.abc import Callable

    from hydrosandbox.definition.vessel import Vessel
    from hydrosandbox.mesh.mesh import Mesh
    from hydrosandbox.solver.layout import Layout

STEP_DEG = 0.1
"""The step of a difference for an angle, in degrees (design 19.32; no source)."""

TOLERANCE_FRACTION = 1e-5
"""The tolerance of a row, as a fraction of the weight (a moment: times the largest span)
(design 19.32; no source)."""

MAX_ITERATIONS = 8
"""The most points that stage 1 tests (a call of the trim plan; no source)."""

RANK_TOLERANCE = 1e-9
"""A singular value at or below this fraction of the largest one is zero (pycontrol; a call of
the trim plan; no source)."""

NULL_PART = 1e-6
"""A component of a null direction above this value names an unknown or a row in `RankDeficient`
(pycontrol)."""

ROLE_PINNED: Final = "pinned"
ROLE_SOLVED: Final = "solved"
ROLE_NO_EFFECT: Final = "no effect"
"""The roles of a value in a trim result."""


class Rows:
    """The six rows of a steady state, as quantities of the wrench on the craft about the body
    origin in body axes (a call of the trim plan: 19.32 names the rows by handle and gives no
    names). Read-only. There is one instance, `rows`. Iteration gives them in this order."""

    __slots__ = ()

    force_x: Final = Quantity("force_x", unit="N")
    force_y: Final = Quantity("force_y", unit="N")
    force_z: Final = Quantity("force_z", unit="N")
    moment_x: Final = Quantity("moment_x", unit="N m")
    moment_y: Final = Quantity("moment_y", unit="N m")
    moment_z: Final = Quantity("moment_z", unit="N m")

    def __iter__(self) -> Any:
        return iter(tuple(q for q in vars(Rows).values() if isinstance(q, Quantity)))


rows: Final = Rows()
"""The one set of rows. Read-only."""

ROW_ORDER: Final[tuple[Quantity, ...]] = tuple(rows)


@dataclass(frozen=True)
class Motion:
    """A motion of a trim: the kind of steady flight. It has a name."""

    name: str


STRAIGHT: Final = Motion("straight")
"""The straight motion: the rows are `rows.force_z` and `rows.moment_y`; roll, sway and the turn
rate are 0 (design 19.32)."""

SOLVED_ROWS: Final = MappingProxyType({STRAIGHT: (rows.force_z, rows.moment_y)})
"""The rows that each motion solves."""


def _text(handles: Any) -> str:
    return ", ".join(str(handle) for handle in handles)


@dataclass(frozen=True)
class TrimContext:
    """What the trim needs of a simulator. `Simulator.trim_problem` makes it. Internal: not in
    `hydrosandbox.__all__`.

    - `vessel`, `mesh`, `density_kgm3`, `layout`, `span_m` (`largest_span_m`), `simulator_id`.
    - `engine`: the engine, with the seam of design 19.32 (`new_state`, `step`, `copy_state`).
    - `check_angles(angles)`: refuses an angle that looks like degrees (`LooksLikeDegrees`, with
      the keys). It has no servo-limit check. `TrimProblem.point` calls it, so a captive solve
      and a march step both pass it.
    - `captive(nu, angles)`: one captive solve (a straight wake). It gives the part wrench
      (parts, 6) and the health lines of `Simulator.captive`. It has no servo-limit check: a trim
      does not clip a command (design 19.32).
    """

    vessel: Vessel[Any]
    mesh: Mesh
    density_kgm3: float
    layout: Layout
    span_m: float
    simulator_id: str
    engine: Any
    captive: Callable[
        [NDArray[np.float64], Mapping[Signal, float]],
        tuple[NDArray[np.float64], tuple[str, ...]],
    ]
    check_angles: Callable[[Mapping[Signal, float]], None]


class TrimProblem:
    """The trim of the simulator behind `context` for `motion`, with `ties` (a mapping `{a: b}`
    of servo commands: `a` takes the value of `b`; None: no tie).

    Refused: a motion that is not `STRAIGHT` or a handle that is not a servo command of the
    vessel (`UnknownKeys`); a tie to itself and a chain of ties (`IllPosedTrim`)."""

    def __init__(
        self, context: TrimContext, motion: Motion, ties: Mapping[Control, Control] | None
    ) -> None:
        if motion not in SOLVED_ROWS:
            raise UnknownKeys(
                f"trim: the motion {motion!r} is not known; the motion is hs.STRAIGHT",
                data={"keys": [str(motion)]},
            )
        self._context = context
        self._vessel: Any = context.vessel
        self._mesh: Any = context.mesh
        self._density: float = context.density_kgm3
        self._motion = motion
        self._solved = SOLVED_ROWS[motion]
        parts = [self._vessel.part(name) for name in self._vessel.part_names()]
        self._servos: tuple[Servo, ...] = tuple(p for p in parts if isinstance(p, Servo))
        self._shafts: tuple[Shaft, ...] = tuple(p for p in parts if isinstance(p, Shaft))
        self._ties = MappingProxyType(dict(ties or {}))
        self._check_ties()
        lay = context.layout
        self._wired = frozenset((*lay.joint_signals, *lay.flap_signals))
        zero = {servo.angle: 0.0 for servo in self._servos}
        self._weight_n = G_MS2 * sum(load.value for load in masses(self._vessel, zero))
        span_m = context.span_m
        scale = TOLERANCE_FRACTION * self._weight_n
        self._tolerance = np.array([scale] * 3 + [scale * span_m] * 3)

    @property
    def context(self) -> TrimContext:
        """What the trim needs of the simulator."""
        return self._context

    @property
    def motion(self) -> Motion:
        """The motion."""
        return self._motion

    @property
    def ties(self) -> Mapping[Control, Control]:
        """The ties `{a: b}`: the command `a` has the value of `b`. Read-only."""
        return self._ties

    @property
    def solved_rows(self) -> tuple[Quantity, ...]:
        """The rows that the motion solves."""
        return self._solved

    @property
    def tolerance(self) -> NDArray[np.float64]:
        """The tolerance of each row (6,), in the order of `rows`: a force row 1e-5 of the
        weight, a moment row 1e-5 of the weight times the largest span (`largest_span_m`)."""
        return self._tolerance.copy()

    @property
    def weight_n(self) -> float:
        """The weight `W` of the craft in N."""
        return self._weight_n

    @property
    def shaft_commands(self) -> tuple[Control, ...]:
        """The shaft commands of the vessel. They are not unknowns; a pin on one has no effect."""
        return tuple(shaft.command for shaft in self._shafts)

    @property
    def candidates(self) -> tuple[Handle, ...]:
        """The unknowns that a pin can fix: `flight.pitch`, `flight.surge`, then each servo
        command that is not tied, in the order of `vessel.controls()`."""
        commands = tuple(servo.command for servo in self._servos if servo.command not in self._ties)
        return (flight.pitch, flight.surge, *commands)

    def _check_ties(self) -> None:
        known = {servo.command for servo in self._servos}
        unknown = [h for pair in self._ties.items() for h in pair if h not in known]
        if unknown:
            shafts = {shaft.command for shaft in self._shafts}
            names = _text(dict.fromkeys(unknown))
            note = (
                " (a shaft command is not an unknown in this stage)"
                if any(h in shafts for h in unknown)
                else ""
            )
            raise UnknownKeys(
                f"trim: ties name handles that are not servo commands of the vessel: {names}"
                f"{note}; give commands of {_text(sorted(known, key=str))}",
                data={"keys": [str(h) for h in unknown]},
            )
        own = [a for a, b in self._ties.items() if a == b]
        if own:
            raise IllPosedTrim(
                f"trim: a tie of a command to itself: {_text(own)}",
                data={"keys": [str(h) for h in own]},
            )
        chain = [(a, b) for a, b in self._ties.items() if b in self._ties]
        if chain:
            shown = ", ".join(f"{a} to {b}, which is tied" for a, b in chain)
            raise IllPosedTrim(
                f"trim: a chain of ties: {shown}; tie each command to a command that is not tied",
                data={"keys": [str(h) for pair in chain for h in pair]},
            )

    def point(
        self, values: Mapping[Handle, float]
    ) -> tuple[NDArray[np.float64], dict[Signal, float]]:
        """The body velocities `nu` (6,) and the servo angles of a full set of `values`.

        `values` has `flight.pitch`, `flight.speed` or `flight.surge`, and each servo command that
        is not tied. A shaft command and `flight.height` are not read. The angle of each servo of
        the vessel (also 0) is its command; a tied command has the value of its target. An angle
        that looks like degrees is refused (`LooksLikeDegrees`). The level
        path: `u = U cos(pitch)`, `w = U sin(pitch)` with the speed `U`, or `w = u tan(pitch)` with
        the surge `u`. Refused: a missing value (`MissingKeys`), a value for a tied command or both
        a speed and a surge (`IllPosedTrim`)."""
        needed = [flight.pitch, *(s.command for s in self._servos if s.command not in self._ties)]
        have_speed, have_surge = flight.speed in values, flight.surge in values
        if have_speed and have_surge:
            raise IllPosedTrim(
                f"trim: values for {flight.speed} and {flight.surge}; give one of them",
                data={"keys": [str(flight.speed), str(flight.surge)]},
            )
        if not (have_speed or have_surge):
            needed.append(flight.surge)
        tied = [h for h in self._ties if h in values]
        if tied:
            raise IllPosedTrim(
                f"trim: values for the tied command(s) {_text(tied)}",
                data={"keys": [str(h) for h in tied]},
            )
        missing = [h for h in needed if h not in values]
        if missing:
            raise MissingKeys(
                f"trim: no value for {_text(missing)}", data={"keys": [str(h) for h in missing]}
            )
        pitch = float(values[flight.pitch])
        if have_speed:
            speed = float(values[flight.speed])
            u, w = speed * math.cos(pitch), speed * math.sin(pitch)
        else:
            u = float(values[flight.surge])
            w = u * math.tan(pitch)
        nu = np.array([u, 0.0, w, 0.0, 0.0, 0.0])
        angles = {
            servo.angle: float(values[self._ties.get(servo.command, servo.command)])
            for servo in self._servos
        }
        self._context.check_angles(angles)
        return nu, angles

    def captive_solve(
        self, values: Mapping[Handle, float]
    ) -> tuple[NDArray[np.float64], tuple[str, ...]]:
        """`tau_flow` (6,) and the health lines of a captive solve (a straight wake) at
        `point(values)`: one solve of the engine."""
        nu, angles = self.point(values)
        wired = {signal: value for signal, value in angles.items() if signal in self._wired}
        part_wrench, health = self._context.captive(nu, wired)
        return np.asarray(part_wrench.sum(axis=0), dtype=np.float64), health

    def captive_wrench(self, values: Mapping[Handle, float]) -> NDArray[np.float64]:
        """`tau_flow` (6,): the wrench of `captive_solve` with no health lines."""
        return self.captive_solve(values)[0]

    def residual(
        self, wrench_flow: NDArray[np.float64], values: Mapping[Handle, float]
    ) -> NDArray[np.float64]:
        """The six rows (6,): `tau_flow + tau_weight + tau_buoyancy` at the pitch of `values`
        and roll 0, with the point masses and the volumes at the servo angles of `values`
        (`fossen2011` Eq. 3.1, 4.3 to 4.5; `sim.statics`)."""
        _, angles = self.point(values)
        pitch = float(values[flight.pitch])
        weight = weight_wrench(masses(self._vessel, angles), 0.0, pitch)
        buoyancy = buoyancy_wrench(
            volumes(self._vessel, self._mesh, angles), 0.0, pitch, self._density
        )
        return np.asarray(wrench_flow, dtype=np.float64) + weight + buoyancy

    def unknowns(
        self, pins: Mapping[Handle, float], guess: Mapping[Handle, float]
    ) -> tuple[Handle, ...]:
        """The free unknowns for `pins` and `guess`, in the order of `candidates`.

        A pin fixes a candidate; `flight.speed` can be pinned in place of the surge; a pin on
        `flight.height` or on a shaft command is taken. A guess is for a free unknown only.
        Refused: a handle that the motion does not know (`UnknownKeys`: also `flight.height` in
        the guess, which is never a free unknown); pins on the speed and the surge, a pin on a tied
        command, a guess on a pinned, a tied or a not free handle, a value that is not a finite
        number, a free surge with no guess, and a count of free unknowns that is not the count of
        solved rows (`IllPosedTrim`, naming the free unknowns and the rows)."""
        candidates = self.candidates
        shafts = self.shaft_commands
        pinnable = {*candidates, *self._ties, flight.speed, flight.height, *shafts}
        wrong_pins = [h for h in pins if h not in pinnable]
        wrong_guess = [h for h in guess if h not in candidates]
        tied = {h for h in guess if h in self._ties}
        wrong_guess = [h for h in wrong_guess if h not in tied]
        if wrong_pins or wrong_guess:
            raise UnknownKeys(
                "trim: handles that the motion does not know: "
                + "; ".join(
                    f"{what} {_text(keys)}"
                    for what, keys in (("pins", wrong_pins), ("guess", wrong_guess))
                    if keys
                )
                + f". Known unknowns: {_text(candidates)}; pins also take {flight.speed}, "
                f"{flight.height} and the shaft commands",
                data={"pins": [str(h) for h in wrong_pins], "guess": [str(h) for h in wrong_guess]},
            )
        for what, mapping in (("pin", pins), ("guess", guess)):
            bad = [h for h, v in mapping.items() if not math.isfinite(float(v))]
            if bad:
                raise IllPosedTrim(
                    f"trim: the value of the {what} on {_text(bad)} is not a finite number",
                    data={"keys": [str(h) for h in bad]},
                )
        if flight.speed in pins and flight.surge in pins:
            raise IllPosedTrim(
                f"trim: pins on {flight.speed} and on {flight.surge}; pin one of them",
                data={"keys": [str(flight.speed), str(flight.surge)]},
            )
        tied_pins = [h for h in pins if h in self._ties]
        if tied_pins or tied:
            names = [*tied_pins, *sorted(tied, key=str)]
            raise IllPosedTrim(
                f"trim: a pin or a guess on the tied command(s) {_text(names)}; a tied command has "
                "the value of its target: pin or guess the target",
                data={"keys": [str(h) for h in names]},
            )
        speed_pinned = flight.speed in pins
        free = tuple(
            h for h in candidates if h not in pins and not (h == flight.surge and speed_pinned)
        )
        stray = [h for h in guess if h not in free]
        if stray:
            raise IllPosedTrim(
                f"trim: a guess on {_text(stray)}, which {'is' if len(stray) == 1 else 'are'} "
                f"not free; free unknowns: {_text(free)}",
                data={"keys": [str(h) for h in stray], "free": [str(h) for h in free]},
            )
        if len(free) != len(self._solved):
            raise IllPosedTrim(
                f"trim: {len(free)} free unknowns [{_text(free)}] for {len(self._solved)} solved "
                f"rows [{_text(self._solved)}]; pin or tie unknowns, or free some",
                data={"free": [str(h) for h in free], "rows": [str(r) for r in self._solved]},
            )
        if flight.surge in free and flight.surge not in guess:
            raise IllPosedTrim(
                f"trim: the surge is free and has no guess; give a guess for {flight.surge} "
                "(a call of the trim plan: a velocity of 0 has no level path)",
                data={"keys": [str(flight.surge)]},
            )
        return free


@dataclass(frozen=True)
class Stage1:
    """The result of stage 1.

    - `values`: the value of each pinned and free unknown, by handle (the speed or the surge,
      the pitch, each command; a pin on the height or on a shaft command too).
    - `roles`: the role of each handle of `values` (`ROLE_PINNED`, `ROLE_SOLVED`,
      `ROLE_NO_EFFECT`).
    - `jacobian`: (6, n), the six rows by the `free` unknowns at the solution (central
      differences of captive solves).
    - `free`: the free unknowns, in the order of the columns.
    - `iterations`: the count of corrections that were made.
    - `conditioning`: the smallest over the largest singular value of the solved rows of the
      Jacobian, each row divided by its tolerance and each column times its step.
    - `weakest`: the free unknown with the largest part in the direction of the smallest.
    - `residual`: the six rows at the solution (6,); `wrench_flow`: `tau_flow` there (6,).
    - `health`: the health lines of the captive solve at the solution (those of
      `Simulator.captive`, with no servo-limit line).
    """

    values: dict[Handle, float]
    roles: dict[Handle, str]
    jacobian: NDArray[np.float64]
    free: tuple[Handle, ...]
    iterations: int
    conditioning: float
    weakest: Handle
    residual: NDArray[np.float64]
    wrench_flow: NDArray[np.float64]
    health: tuple[str, ...]


def _step(problem: TrimProblem, values: Mapping[Handle, float], handle: Handle) -> float:
    """The step of a difference of `handle` at `values`: 0.1 deg for an angle (the pitch and a
    command), `U tan(0.1 deg)` for the surge (design 19.32; no source)."""
    angle = math.radians(STEP_DEG)
    if handle == flight.surge:
        nu, _ = problem.point(values)
        return float(np.linalg.norm(nu[:3])) * math.tan(angle)
    return angle


def straight_jacobian(
    problem: TrimProblem, values: Mapping[Handle, float], free: tuple[Handle, ...]
) -> NDArray[np.float64]:
    """The Jacobian (6, n) of the six rows by the `free` unknowns at `values`: central
    differences of captive solves, 2 solves for each unknown, with the steps of `_step`."""
    out = np.zeros((len(ROW_ORDER), len(free)))
    for column, handle in enumerate(free):
        step = _step(problem, values, handle)
        plus = {**values, handle: values[handle] + step}
        minus = {**values, handle: values[handle] - step}
        row_plus = problem.residual(problem.captive_wrench(plus), plus)
        row_minus = problem.residual(problem.captive_wrench(minus), minus)
        out[:, column] = (row_plus - row_minus) / (2.0 * step)
    return out


def _scaled(
    problem: TrimProblem,
    jacobian: NDArray[np.float64],
    values: Mapping[Handle, float],
    free: tuple[Handle, ...],
    solved: list[int],
) -> NDArray[np.float64]:
    """The solved rows of `jacobian`, each row divided by its tolerance and each column times
    its step."""
    steps = np.array([_step(problem, values, handle) for handle in free])
    return jacobian[solved] / problem.tolerance[solved, None] * steps[None, :]


def _require_rank(
    matrix: NDArray[np.float64],
    free: tuple[Handle, ...],
    solved: tuple[Quantity, ...],
    where: str,
) -> tuple[float, Handle]:
    """`(smallest / largest singular value, the free unknown with the largest part in the
    smallest direction)` of `matrix`; `RankDeficient` when a singular value is at or below
    `RANK_TOLERANCE` times the largest, naming the unknowns that no row sees and the rows that
    depend on the others (the form of `_require_rank` of pycontrol)."""
    left, sigma, right = np.linalg.svd(matrix)
    rank = int(np.sum(sigma > RANK_TOLERANCE * (float(sigma[0]) if sigma.size else 0.0)))
    if rank == len(free):
        return float(sigma[-1] / sigma[0]), free[int(np.argmax(np.abs(right[-1])))]
    null = right[rank:]
    undetermined = [str(free[i]) for i in np.flatnonzero(np.linalg.norm(null, axis=0) > NULL_PART)]
    dependent = [
        str(solved[i]) for i in np.flatnonzero(np.linalg.norm(left[:, rank:], axis=1) > NULL_PART)
    ]
    raise RankDeficient(
        f"steady rows of rank {rank} for {len(free)} unknowns {where}: {undetermined} "
        f"undetermined, rows {dependent} dependent on the others. Choose a motion that fixes "
        "them, pin or tie them, or use a constrained formulation",
        data={"rank": rank, "undetermined": undetermined, "dependent": dependent, "where": where},
    )


def _failed(
    reason: str,
    problem: TrimProblem,
    values: Mapping[Handle, float],
    residual: NDArray[np.float64],
    history: list[dict[str, object]],
) -> TrimFailed:
    names = {str(h): float(v) for h, v in values.items()}
    row_values = {str(r): float(v) for r, v in zip(ROW_ORDER, residual, strict=True)}
    return TrimFailed(
        f"trim stage 1 failed: {reason}. Last values {names}; rows {row_values}",
        data={
            "reason": reason,
            "values": names,
            "rows": row_values,
            "history": history,
            "tolerance": {
                str(r): float(v) for r, v in zip(ROW_ORDER, problem.tolerance, strict=True)
            },
        },
    )


def stage_1(
    problem: TrimProblem, pins: Mapping[Handle, float], guess: Mapping[Handle, float]
) -> Stage1:
    """Stage 1: Newton on the solved rows with captive solves (a straight wake).

    `pins` fixes unknowns (`TrimProblem.unknowns` has the rules); each free unknown starts at its
    `guess` or at 0 (a free surge needs a guess). The Jacobian is made again at each iteration
    with `straight_jacobian`. Stage 1 tests at most `MAX_ITERATIONS` points; it stops at the
    first point at which each solved row is within its tolerance. The rank is checked at the guess
    and at the solution (`RankDeficient`). A point that does not converge, or a value that is not
    finite, gives `TrimFailed` with the values, the rows and the history (a count of captive
    solves of at most `MAX_ITERATIONS` times 1 + 2 for each free unknown)."""
    free = problem.unknowns(pins, guess)
    solved = [ROW_ORDER.index(row) for row in problem.solved_rows]
    values: dict[Handle, float] = {h: float(v) for h, v in pins.items()}
    for handle in free:
        values[handle] = float(guess.get(handle, 0.0))
    problem.point(values)  # a pin or a guess in degrees: `LooksLikeDegrees` at once
    history: list[dict[str, object]] = []
    last = np.full(len(ROW_ORDER), np.nan)
    for iteration in range(MAX_ITERATIONS):
        try:
            flow, health = problem.captive_solve(values)
            residual = problem.residual(flow, values)
        except LooksLikeDegrees as error:
            raise _failed(error.message, problem, values, last, history) from None
        last = residual
        history.append(
            {
                "iteration": iteration,
                "values": {str(h): float(v) for h, v in values.items()},
                "rows": {str(r): float(v) for r, v in zip(ROW_ORDER, residual, strict=True)},
            }
        )
        if not np.all(np.isfinite(residual)):
            raise _failed("a row is not finite", problem, values, residual, history)
        mine = residual[solved]
        done = bool(np.all(np.abs(mine) <= problem.tolerance[solved]))
        if iteration == MAX_ITERATIONS - 1 and not done:
            break
        try:
            jacobian = straight_jacobian(problem, values, free)
        except LooksLikeDegrees as error:
            raise _failed(error.message, problem, values, residual, history) from None
        if not np.all(np.isfinite(jacobian)):
            raise _failed("the Jacobian is not finite", problem, values, residual, history)
        where = (
            "at the solution"
            if done
            else "at the guess"
            if iteration == 0
            else f"at iteration {iteration}"
        )
        conditioning, weakest = _require_rank(
            _scaled(problem, jacobian, values, free, solved), free, problem.solved_rows, where
        )
        if done:
            return Stage1(
                values=values,
                roles=_roles(problem, pins, free),
                jacobian=jacobian,
                free=free,
                iterations=iteration,
                conditioning=conditioning,
                weakest=weakest,
                residual=residual,
                wrench_flow=flow,
                health=health,
            )
        correction = -np.linalg.solve(jacobian[np.ix_(solved, range(len(free)))], mine)
        values = {
            **values,
            **{h: values[h] + float(d) for h, d in zip(free, correction, strict=True)},
        }
        if not all(math.isfinite(values[h]) for h in free):
            raise _failed("a value is not finite", problem, values, residual, history)
    raise _failed(
        f"the solved rows are not within their tolerance after {MAX_ITERATIONS} points",
        problem,
        values,
        last,
        history,
    )


def _roles(
    problem: TrimProblem, pins: Mapping[Handle, float], free: tuple[Handle, ...]
) -> dict[Handle, str]:
    """The role of each pinned and free handle. A pin on the height or on a shaft command has
    no effect (design 19.32)."""
    no_effect = {flight.height, *problem.shaft_commands}
    roles = {h: ROLE_NO_EFFECT if h in no_effect else ROLE_PINNED for h in pins}
    roles.update({h: ROLE_SOLVED for h in free})
    return roles
