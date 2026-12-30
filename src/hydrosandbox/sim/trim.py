"""The trim: the steady state of a straight flight and its settled march (design 19.32).

The steady state of a straight flight is `tau_flow + tau_weight + tau_buoyancy = 0` (`fossen2011`
Eq. 3.1 with section 4.1, Eq. 4.3 to 4.6). The form of the motion, the unknowns, the pins and
the ties is that of `analysis/trim.py` of pycontrol (design section 6, rule 6).

- `hs.STRAIGHT` is the one motion. Its solved rows are `rows.force_z` and `rows.moment_y`. A
  craft with a propeller that has an `OpenWater` record also solves `rows.force_x` (design
  19.36, "The trim"). Roll, sway and the turn rate are 0. The other rows have a value in the
  result only.
- The unknowns are `flight.pitch`, `flight.surge`, each command of an angle that is not tied (in the
  order of `craft.controls()`) and, with the row `force_x`, each command of a speed that drives
  a propeller with an `OpenWater` record and is not tied (the speed unknowns). Another command
  of a speed is not an unknown: no row depends on it. `flight.speed` can be pinned in place of the
  surge. A pin on a command of a speed that is not an unknown is taken; its role is "no
  effect". With `Solve.free_surface` `"none"` a pin on `flight.height` is taken with the role
  "no effect" too. With a free surface (`"image"`, `"wave"`) the height is a pin with an effect
  and is needed (free-surface design 6): its role is "pinned", and a trim with no height pin is
  refused (`InvalidDefinition`, the field `flight.height`).
- The pose against calm water of each solve of the trim (`TrimProblem.pose`, free-surface design
  5.1): the pinned height, roll 0 and the pitch of the point. The stage 1 solves and the
  settled march are level (`point`), so the case has no vertical velocity in the earth frame;
  these internal solves are never refused (plan ruling P6).
- A tie `{a: b}` gives the command `a` the value of the command `b`: a command of an angle to a
  command of an angle, or a speed unknown to a speed unknown.
- The rows are `tau_flow + tau_weight + tau_buoyancy + tau_appendages + tau_propellers`
  (design 19.36, "Where the terms enter"). `tau_flow` is the lattice wrench plus the section
  drag wrench of the engine. With the section tables of the solve, `tau_appendages` is the
  junction drag and the pod drag (`sim.appendages`), plus with a free surface the strut drag
  at the waterline (free-surface design 5.6); with a free surface `tau_buoyancy` is that of
  the lofts below the calm plane (design 5.4); with an `OpenWater` record, `tau_propellers`
  is the thrust of the propellers at the propeller speeds of the point (`sim.propulsion`). With no
  record a term is not added, so the trim of a craft with no record is that of design 19.32.
- The level path: with the speed `U` pinned, `u = U cos(pitch)` and `w = U sin(pitch)`; with
  the surge `u`, `w = u tan(pitch)`. A command is the angle of its thing at a steady state.

The solve has two stages (`TrimProblem.solve`):

- Stage 1 (`stage_1`): Newton on the solved rows (two, or three with the row `force_x`) with
  captive solves (a straight wake). The Jacobian is made again at each iteration by central
  differences of captive solves. The rank is checked (`RankDeficient`).
- Stage 2: one new engine state marches at the point of stage 1 until it is settled (`settle`).
  The correction `x = x - J^-1 r` uses the Jacobian of stage 1; the same march goes on at the new
  point. When a correction does not make the largest row smaller by `FALL_BACK_FACTOR`, the
  Jacobian is made again by central differences of `settle` on copies of the running state
  (`settled_jacobian`).
- The lines of the section tables (stall, Reynolds number, flap angle; `sim.validity.DragCheck`)
  of a trim are those of the last step of the last march of stage 2, at the final point
  (`Settled.table_lines`). The captive solves of stage 1 have no such lines.
- The health lines of a trim (design 19.46) are records (`hydrosandbox.health`): run lines with
  no step, also those of the steps of a settled march (question 23). A trim and a settled
  march keep one record for each condition, the worst line by its number
  (`health.worst_lines`, ruling H17); `Trim.health` gives its text (`health.texts`, change 9).

The seam: the engine runs through `captive` (stage 1) and through `new_state`, `copy_state` and
`step` (the march). `settle`, `with_terms` and the context (`context_of`, `flow_state_of`,
`problem_of`) are internal and are what `linearize` uses; `terms_of` is the path of the host terms
of design 19.36 for the trim, `linearize` and `advance`. A command outside the limits of its
thing is not clipped and not refused (design 19.32); it is a health line.

The result is a `Trim`: the values by handle with their roles, the six rows left, the weight and
the buoyancy, the health, the case of the call (`Trim.case`) and the settled flow state (private).
Its arrays are read-only copies.

`hs.TrimCase` is the trim problem as a plain, frozen record: the motion,
the ties, the pins and the guess, as handles. `TrimProblem.solve` makes the case of its call and
gives it to the `Trim`. `TrimCase.document()` is the case as JSON data, with each float at full
precision: a key of a kept trim holds it.

The numbers are those of design 19.32 (no source): the tolerance (1e-5 of the weight for a force,
1e-5 of the weight times the largest span for a moment), and the steps of the differences (0.1
deg for an angle, `U tan(0.1 deg)` for a velocity). The step for a command of a speed is 0.5 rev/s
(`SPEED_STEP_REVPS`, a call of the plan `2026-11-27-force-balance`).

Calls of the trim plan (`2026-11-27-trim-and-linearize`; no source, 19.32 leaves them open): the
error `IllPosedTrim`; the handles `rows`; 8 iterations at most in stage 1; a free surge needs a
guess. The rank tolerance 1e-4 is the choice of Denis (2026-11-27, design 19.35, probe 2).
A call of Task 8 of the plan `2026-11-27-force-balance` (ruling F6 of its ledger; no source): a
free command of a speed with no guess starts at the middle of the `J` range of its open-water record
at the start speed (`TrimProblem._speed_start`).
Internal: `Stage1`, `stage_1` and `straight_jacobian` are not in `hydrosandbox.__all__`.
"""

from __future__ import annotations

import math
from collections.abc import Mapping
from dataclasses import dataclass, field
from types import MappingProxyType
from typing import TYPE_CHECKING, Any, Final, Literal, NamedTuple, cast

import numpy as np
from numpy.typing import NDArray

from hydrosandbox._checks import is_real, refused
from hydrosandbox._site import caller_site
from hydrosandbox.case.result import PropellerLoad
from hydrosandbox.definition.craft import command_map_of
from hydrosandbox.definition.parts import Propeller
from hydrosandbox.errors import (
    IllPosedTrim,
    InvalidDefinition,
    LooksLikeDegrees,
    MissingKeys,
    RankDeficient,
    TrimFailed,
    UnknownKeys,
    nearest,
)
from hydrosandbox.flight import flight
from hydrosandbox.handles import Control, Frame, Handle, Quantity, Signal
from hydrosandbox.health import HealthLine, Kind, health_records, texts, worst_lines
from hydrosandbox.sim.appendages import AppendageLoads, StrutLoads, appendage_loads, strut_loads
from hydrosandbox.sim.propulsion import PropellerItem, propeller_loads
from hydrosandbox.sim.statics import G_MS2, buoyancy_wrench, masses, volumes, weight_wrench
from hydrosandbox.sim.water import Calm
from hydrosandbox.solver.lift_tables import StripStall
from hydrosandbox.solver.sea_step import SeaStep
from hydrosandbox.solver.surface import Pose, pose_of
from hydrosandbox.units import angle_rad

if TYPE_CHECKING:
    from collections.abc import Callable

    from hydrosandbox.definition.craft import CommandEntry, Craft
    from hydrosandbox.definition.frames import FrameTree
    from hydrosandbox.definition.parts import Flap, Joint, MovingPanel, Part
    from hydrosandbox.mesh.mesh import Mesh
    from hydrosandbox.mesh.solve import Solve
    from hydrosandbox.sim.appendages import Appendages, WaterlineItem
    from hydrosandbox.sim.cavitation import CavitationCheck
    from hydrosandbox.sim.cavitation_loss import CavitationLoss
    from hydrosandbox.sim.engines import Engine
    from hydrosandbox.sim.ventilation import FlightAir
    from hydrosandbox.solver.drag_tables import StripDrag
    from hydrosandbox.solver.layout import Layout
    from hydrosandbox.store import Store

STEP_DEG = 0.1
"""The step of a difference for an angle, in degrees (design 19.32; no source)."""

SPEED_STEP_REVPS: Final = 0.5
"""The step of a difference for a command of a speed, in rev/s (a call of the plan
`2026-11-27-force-balance`; no source)."""

TOLERANCE_FRACTION = 1e-5
"""The tolerance of a row, as a fraction of the weight (a moment: times the largest span)
(design 19.32; no source)."""

MAX_ITERATIONS = 8
"""The most points that stage 1 tests (a call of the trim plan; no source)."""

RANK_TOLERANCE = 1e-4
"""A singular value at or below this fraction of the largest one is zero. The choice of Denis
(2026-11-27; no source) from probe 2 of design 19.35: the ratio of a sound trim is 0.045 or more
(boat, MiniPOC, kitefoil); that of two commands that act the same is 1.6e-6 or less on the fp32
engine and 2.6e-9 or less on the fp64 engine. The value before was 1e-9 (pycontrol, an fp64
code): it saw no such case on the fp32 engine."""

NULL_PART = 1e-6
"""A component of a null direction above this value names an unknown or a row in `RankDeficient`
(pycontrol)."""

WINDOW: Final = 20
"""The steps of the window of the settled rule (design 19.32; no source)."""

SETTLED_FRACTION: Final = 0.1
"""A march is settled when the mean of each of the six rows over the last `WINDOW` steps is within
this fraction of its own tolerance of its mean over the `WINDOW` steps before (design 19.32; no
source)."""

FAIL_WAKE_LENGTHS: Final = 4.0
"""A march that is not settled after the steps in which the craft moves by this many wake lengths
fails the trim. Design 19.32 says 2 (no source). A ruling of 2026-11-27 made it 4: a march from
rest settles after more than 2 wake lengths (reference boat: step 177 for a limit of 159;
MiniPOC: step 206 for a limit of 193). The limit only stops a march that never settles. No
source."""

MAX_CORRECTIONS: Final = 8
"""The most corrections of stage 2 (design 19.32; no source)."""

FALL_BACK_FACTOR: Final = 2.0
"""A correction must make the largest row, in units of its tolerance, smaller by this factor, or
the Jacobian is made again on the running march (design 19.32; no source)."""

ROLE_PINNED: Final = "pinned"
ROLE_SOLVED: Final = "solved"
ROLE_DERIVED: Final = "derived"
ROLE_NO_EFFECT: Final = "no effect"
"""The roles of a value in a trim result."""

Role = Literal["pinned", "solved", "derived", "no effect"]

TRIM_OUTSIDE_LIMITS_KIND = Kind("trim_outside_limits")
"""The kind of the line of a command of a trim whose thing is outside its travel (an angle in
rad or a propeller speed in rev/s; design 19.46, rows A68 and A69). Subject: the name of the
thing. Number: the distance of the value past the limit that it passes."""

TRIM_NOT_SYMMETRIC_KIND = Kind("trim_not_symmetric")
"""The kind of the line of a row that the motion does not solve (`force_y`, `moment_x`,
`moment_z`) and that is above its tolerance (design 19.46, row A70). Subject: the row. Number:
the size of the row minus its tolerance."""

TRIM_HEIGHT_PINNED_KIND = Kind("trim_height_pinned")
"""The kind of the line of a pin on `flight.height` with `free_surface` `"none"` (design 19.46,
row A71). Subject: the handle. No number."""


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
"""The straight motion: the rows are `rows.force_z` and `rows.moment_y`, and `rows.force_x` for a
craft with a propeller that has an `OpenWater` record; roll, sway and the turn rate are 0
(design 19.32, 19.36)."""

SOLVED_ROWS: Final = MappingProxyType({STRAIGHT: (rows.force_z, rows.moment_y)})
"""The rows that each motion solves for a craft with no `OpenWater` record. With a record, the
row `rows.force_x` comes first (design 19.36, "The trim")."""


def _handle_text(handle: Handle) -> str:
    """The text of a handle of a trim case with its kind: `"quantity:speed"`,
    `"control:flap_port_cmd"`. The unit is not in it (two handles of one name are equal)."""
    kind = "quantity" if isinstance(handle, Quantity) else "control"
    return f"{kind}:{handle.name}"


def _in_order(handles: Any) -> list[Any]:
    """`handles` in the order of the document and of the label: the quantities, then the
    controls, each by name. So two equal cases give one document and one label."""
    return sorted(handles, key=lambda h: (not isinstance(h, Quantity), h.name))


def _values_of(
    what: str, given: object, site: str
) -> MappingProxyType[Handle, float]:
    """The pins or the guess of a trim case: each key a `Quantity` or a `Control`, each value a
    real number (not a bool) as a `float`, in the order given. None is an empty mapping."""
    if given is None:
        return MappingProxyType({})
    if not isinstance(given, Mapping):
        raise refused("trim case", f"{what}={given!r} must be a mapping of handles to numbers",
                      site, field=what)
    out: dict[Handle, float] = {}
    for handle, value in given.items():  # pyright: ignore[reportUnknownVariableType]
        if not isinstance(handle, Quantity | Control):
            raise refused(
                "trim case",
                f"the key {handle!r} of {what} is not a flight quantity or a control; give a "
                "handle such as hs.flight.speed or thing.command",
                site, field=what, key=repr(handle))
        if not is_real(value):
            raise refused(
                "trim case",
                f"the value {value!r} of {what} on {handle} is a {type(value).__name__}; give a "
                "real number (int or float)",
                site, field=what, key=str(handle))
        out[handle] = float(value)  # pyright: ignore[reportArgumentType]
    return MappingProxyType(out)


@dataclass(frozen=True, init=False)
class TrimCase:
    """A trim problem as a plain, frozen record (a key of a kept trim holds its document).

    `hs.TrimCase(pins, *, motion=hs.STRAIGHT, ties=None, guess=None)` holds what
    `sim.trim_problem(motion=, ties=)` and `TrimProblem.solve(pins, guess=)` take:

    - `pins`: the pinned handles (a flight quantity or a control) to their values, in the order
      given; each value a `float`.
    - `motion`: the motion (`hs.STRAIGHT`).
    - `ties`: `{a: b}` of controls: the command `a` takes the value of `b`. None: no tie.
    - `guess`: the start values of free unknowns, as `pins`. None: no guess.

    Refused (`InvalidDefinition`, with the site of the call): a motion that is not a `Motion`;
    a key of `pins` or `guess` that is not a `Quantity` or a `Control`; a value that is not a
    real number (a bool, a text, None); a tie that is not a `Control` to a `Control`. The
    record checks the types only: the trim problem checks the rest when it solves (an unknown
    handle, a value that is not finite or a speed at or below 0, a value in degrees).

    `document()`: the case as JSON data, each handle with its kind and each float at full
    precision. `label`: a short text for a person. Two cases are equal when their four fields
    are equal (the order of a mapping does not count). A case is not hashable (it holds
    mappings). `dataclasses.replace`, `copy.deepcopy` and `pickle` give an equal case."""

    pins: Mapping[Handle, float]
    motion: Motion
    ties: Mapping[Control, Control]
    guess: Mapping[Handle, float]
    declared_at: str = field(init=False, compare=False, repr=False)

    def __init__(
        self,
        pins: Mapping[Handle, float],
        *,
        motion: Motion = STRAIGHT,
        ties: Mapping[Control, Control] | None = None,
        guess: Mapping[Handle, float] | None = None,
    ) -> None:
        site = caller_site()
        if not isinstance(motion, Motion):
            raise refused("trim case", f"motion={motion!r} is not a motion; give hs.STRAIGHT",
                          site, field="motion")
        given_ties: object = {} if ties is None else ties
        if not isinstance(given_ties, Mapping):
            raise refused("trim case", f"ties={ties!r} must be a mapping of controls to "
                          "controls", site, field="ties")
        tied: dict[Control, Control] = {}
        for a, b in given_ties.items():  # pyright: ignore[reportUnknownVariableType]
            if not isinstance(a, Control) or not isinstance(b, Control):
                raise refused(
                    "trim case",
                    f"the tie {a!r}: {b!r} is not a control to a control; give "
                    "{thing.command: other.command}",
                    site, field="ties", key=repr(a))
            tied[a] = b
        object.__setattr__(self, "pins", _values_of("pins", pins, site))
        object.__setattr__(self, "motion", motion)
        object.__setattr__(self, "ties", MappingProxyType(tied))
        object.__setattr__(self, "guess", _values_of("guess", guess, site))
        object.__setattr__(self, "declared_at", site)

    def __getstate__(self) -> dict[str, object]:
        # `pickle` and `copy` cannot copy a read-only mapping: the state holds plain dicts (the
        # form of `Solve.__getstate__`).
        state = dict(self.__dict__)
        for name in ("pins", "ties", "guess"):
            state[name] = dict(cast(Mapping[Any, Any], state[name]))
        return state

    def __setstate__(self, state: dict[str, object]) -> None:
        for name, value in state.items():
            object.__setattr__(self, name, value)
        for name in ("pins", "ties", "guess"):
            object.__setattr__(self, name,
                               MappingProxyType(dict(cast(Mapping[Any, Any], state[name]))))

    def document(self) -> dict[str, Any]:
        """The case as JSON data: `type`, `motion` (its name), `pins` and `guess` (the text of
        each handle with its kind, `"quantity:speed"` or `"control:flap_port_cmd"`, to its float)
        and `ties` (text to text). The quantities first, then the controls, each by name. A float
        is the float itself: JSON writes it at full precision, so two cases that differ in one
        value give two documents and two keys (`hs.store.key_of`)."""
        return {
            "type": "TrimCase",
            "motion": self.motion.name,
            "pins": {_handle_text(h): self.pins[h] for h in _in_order(self.pins)},
            "ties": {_handle_text(a): _handle_text(self.ties[a]) for a in _in_order(self.ties)},
            "guess": {_handle_text(h): self.guess[h] for h in _in_order(self.guess)},
        }

    @property
    def label(self) -> str:
        """A short text for a person: the motion, each pin with its value at 9 significant
        digits, each tie and, when there is one, the guess. For example `"straight: speed=6,
        flap_port_cmd=0; ties flap_stbd_cmd=flap_port_cmd"`. The order is that of `document()`."""
        def values(mapping: Mapping[Handle, float]) -> str:
            return ", ".join(f"{h.name}={mapping[h]:.9g}" for h in _in_order(mapping))

        text = f"{self.motion.name}: " + (values(self.pins) if self.pins else "no pins")
        if self.ties:
            text += "; ties " + ", ".join(
                f"{a.name}={self.ties[a].name}" for a in _in_order(self.ties))
        if self.guess:
            text += "; guess " + values(self.guess)
        return text


def context_of(problem: TrimProblem) -> TrimContext:
    """What the trim needs of the simulator. Internal: for `settle` and `linearize`."""
    return problem._context


class Terms(NamedTuple):
    """The host terms of design 19.36 at one point ("Where the terms enter"). Internal.

    - `appendages`: the junction and pod wrenches (`appendage_loads`); None with no section
      tables.
    - `propellers`: the load of each propeller with an `OpenWater` record (`propeller_loads`), in
      the order of the craft; empty with no record.
    - `health_lines`: the health lines of `propeller_loads`.
    - `struts`: the strut drag at the waterline (`strut_loads`, free-surface design 5.6); None
      with no section tables or with no pose (`free_surface` `"none"`).
    """

    appendages: AppendageLoads | None
    propellers: tuple[PropellerLoad, ...]
    health_lines: tuple[HealthLine, ...]
    struts: StrutLoads | None

    def add_to(self, wrench: NDArray[np.float64]) -> NDArray[np.float64]:
        """`wrench` (6,) plus the sum of the junction and pod wrenches, then plus the strut drag
        at the waterline, then plus the propeller wrenches. With no term, `wrench` with the same
        values."""
        out = np.asarray(wrench, dtype=np.float64)
        if self.appendages is not None:
            out = out + self.appendages.total
        if self.struts is not None:
            out = out + self.struts.total
        if self.propellers:
            out = out + sum((load.wrench_body for load in self.propellers), np.zeros(6))
        return out


def _joints_of(context: TrimContext, angles: Mapping[Signal, float]) -> dict[Signal, float]:
    """The joint angles of a point: each joint of the lattice (0 when no command drives it), then
    the joint and flap `angles`."""
    return {**dict.fromkeys(context.layout.joint_signals, 0.0), **angles}


def terms_of(
    context: TrimContext,
    nu: NDArray[np.float64],
    angles: Mapping[Signal, float],
    speeds: Mapping[Signal, float],
    poses: Mapping[Frame, Any] | None = None,
    *,
    pose: Pose | None = None,
    sea: SeaStep | None = None,
    limited: bool = True,
) -> Terms:
    """The junction and pod drag (with the section tables of the solve) and the loads of the
    propellers (with an `OpenWater` record) at the body velocities `nu`, the joint and flap
    `angles` and the propeller `speeds` (design 19.36, "Where the terms enter"). These terms are
    host functions: they need no march. The one path of these terms for the trim, `linearize`
    and `advance`, so that the three cannot differ (but for `limited`). `poses`: the motion of the
    frames at `angles` that `advance` has already (`StepTable.poses`, the same values), or None.
    `pose`: the pose against calm water, or in a sea the plane of the sea step (None with
    `free_surface` `"none"`): with a pose and the section tables the strut drag at the
    waterline is in `struts` (free-surface design 5.6). `sea`: the sea of the step or None
    (calm water): it goes to the three load functions. `limited`: apply the limits of the
    motors (`propeller_loads`): True for a flight, False for the trim and `linearize`. Internal.
    """
    joints = _joints_of(context, angles)
    appendages = struts = None
    if context.drag_solve is not None and context.appendages is not None:
        appendages = appendage_loads(
            context.appendages, context.frames, nu, joints, context.drag_solve,
            context.density_kgm3, poses, pose=pose, sea=sea,
        )
        if pose is not None:
            struts = strut_loads(context.waterlines, context.frames, nu, joints,
                                 context.density_kgm3, pose, poses, sea=sea)
    loads, lines = propeller_loads(
        context.propellers, context.frames, nu, joints, speeds, context.density_kgm3, poses,
        sea=sea, limited=limited,
    )
    return Terms(appendages, loads, lines, struts)


def with_terms(
    problem: TrimProblem,
    wrench: NDArray[np.float64],
    nu: NDArray[np.float64],
    angles: Mapping[Signal, float],
    speeds: Mapping[Signal, float],
    pose: Pose | None = None,
) -> NDArray[np.float64]:
    """`wrench` (6,) plus the terms of `terms_of` at `nu`, `angles`, `speeds` and the pose
    against calm water `pose` (None with `"none"`) (`Terms.add_to`), with no motor limit.
    With no record no term is added and `wrench` is given back with the same values. The health
    lines of `propeller_loads` are not kept: those of the trim point are in `Trim.health_lines`.
    Internal: for `TrimProblem.residual` and `linearize`."""
    terms = terms_of(problem._context, nu, angles, speeds, pose=pose, limited=False)
    return terms.add_to(wrench)


def flow_state_of(trim: Trim) -> Any:
    """The settled flow state of `trim` (an engine state; copy it before use). Internal."""
    return trim._flow_state


def problem_of(trim: Trim) -> TrimProblem:
    """The problem that made `trim`. Internal."""
    return trim._problem


def private_fields_of(
    trim: Trim,
) -> tuple[NDArray[np.float64], NDArray[np.float64], Mapping[str, float]]:
    """The rows left (6,), the tolerances (6,) and the buoyancy of each part of `trim` (the
    private fields that `Trim.row_left`, `tolerance_of` and `buoyancy_of` read). Internal: for
    the kept trim (`sim.kept`)."""
    return trim._rows_left, trim._tolerance, trim._buoyancy_of


def _text(handles: Any) -> str:
    return ", ".join(str(handle) for handle in handles)


def _turned(entry: CommandEntry) -> tuple[Joint | Flap | MovingPanel, ...]:
    """The things of a command of an angle: joints, flaps and moving panels."""
    return tuple(t for t in entry.things if not isinstance(t, Propeller))


def _spun(entry: CommandEntry) -> tuple[Propeller, ...]:
    """The things of a command of a speed: propellers."""
    return tuple(t for t in entry.things if isinstance(t, Propeller))


def _limit_subject(entry: CommandEntry, name: str) -> str:
    """The subject of a limit line of the trim for the thing `name` of `entry`: "the command of
    <thing>" for a command of one thing (the text of before); for a command of several things,
    "the value of <thing> (command <command>)"."""
    if len(entry.things) == 1:
        return f"the command of {name}"
    return f"the value of {name} (command {entry.command})"


def _limit_line(entry: CommandEntry, name: str, value: float, limits: tuple[float, float],
                unit: str) -> HealthLine:
    """The line (`TRIM_OUTSIDE_LIMITS_KIND`) of the thing `name` of `entry` at `value` (in
    `unit`, `"rad"` or `"rev/s"`) outside its travel `limits`. The trim does not clip it."""
    low, high = limits
    return TRIM_OUTSIDE_LIMITS_KIND.line(
        f"{_limit_subject(entry, name)} is {value:g} {unit}, outside its limits ({low:g}, "
        f"{high:g}) {unit}; the trim does not clip it",
        subject=(name,), number=abs(value - min(max(value, low), high)))


def _common(travels: tuple[tuple[float, float], ...]) -> tuple[float, float]:
    """The range that is inside each travel of `travels`: one travel is given back as it is."""
    if len(travels) == 1:
        return travels[0]
    return max(low for low, _ in travels), min(high for _, high in travels)


@dataclass(frozen=True)
class TrimContext:
    """What the trim needs of a simulator. `Simulator.trim_problem` makes it. Internal: not in
    `hydrosandbox.__all__`.

    - `craft`, `mesh`, `density_kgm3`, `layout`, `span_m` (`largest_span_m`), `dt_s`,
      `wake_length_m` (the length of the wake of a march).
    - `made_by`: the ids of a trim of the simulator (`simulator.TRIM_IDS`): the
      layers of the craft that a trim reads (all but `actuation` and `sensors`, design
      6.7), the three ids of the solve, the engine, the platform and the code id.
    - `engine`: the engine, with the seam of design 19.32 (`new_state`, `step`, `copy_state`);
      its type is the protocol `engines.Engine` (design 19.45).
    - `check_angles(angles)`: refuses an angle that looks like degrees (`LooksLikeDegrees`, with
      the keys). It has no travel check. `TrimProblem.point` calls it, so a captive solve
      and a march step both pass it.
    - `captive(nu, angles, pose)`: one captive solve (a straight wake) at the pose `pose`
      against calm water (None with `free_surface` `"none"`). It gives the lattice part
      wrench (parts, 6), the section drag (`StripDrag`, or None with no section tables) and the
      health lines of `Simulator.captive` with no line of the section tables. It has no
      travel check: a trim does not clip a command (design 19.32), and no D3 refusal (plan
      ruling P6).
    - `drag_lines(drag, angles, incidence, stall)`: the lines of the section tables
      (`DragCheck.captive_lines`) for the section drag `drag` of one step at the joint and flap
      `angles`, with the summed corrections of part B of that step (`EngineStep.lift_incidence`)
      and the stall test of the Warp graph (`EngineStep.lift_stall`), read with
      `lift="coupled"`; `settle` and `advance` call it.
    - `flap_section(drag, angles, wet)`: the moment of each flap from the section tables, for
      the section drag `drag` of one step at the joint and flap `angles`, with the area fraction
      `wet` (S,) of each strip of the cut at the plane (`EngineStep.strip_wet`, None with no
      cut): the pair `(flap_nm, lines)`
      with `flap_nm` (F,) in N m in the order of `Layout.flap_signals` and the health lines of the
      hinge value (`HingeCheck`, run lines). `(None, ())` with no section tables or no flap;
      `advance` calls it.
    - `drag_solve`: the solve when it has section tables, or None. `appendages`: the junction
      and pod items of the simulator (`sim.appendages`), None with no section tables.
      `waterlines`: the waterline items of the struts (`appendages.waterline_items`, the strut
      drag at the waterline of free-surface design 5.6); empty with no section tables or with
      `free_surface` `"none"`.
      `propellers`: the items of the propellers with an `OpenWater` record
      (`propulsion.propeller_items`), made one time at build. `frames`: the frame tree of the
      lattice (`Layout.frames`).
    - `free_surface`: `Solve.free_surface` of the simulator (`"none"`, `"image"`, `"wave"`).
      With a value that is not `"none"` each solve and each step of the engine gets a pose.
    - `store`: the store of the build (`hs.build(..., store=)`): a trim is kept
      there and read from there (`sim.kept`); None: nothing is kept.
    - `straight_wake_below_ms`: that of the solve (`sim.low_speed`; a trim does not read it).
    - `air`: the ventilation rule of the flights (`sim.ventilation`), or None (a trim does not read
      it).
    - `cavitation`: the cavitation warning of the flights (`sim.cavitation`), or None.
    - `loss`: the "what if" loss of lift of the flights (`sim.cavitation_loss`), or None (a trim
      does not read it).
    - `owner`: the simulator that made the context. A simulator adopts a trim whose context has
      another owner (`kept.adopted`). A copy of a context with another engine (a test seam) keeps
      its owner.
    """

    craft: Craft
    mesh: Mesh
    density_kgm3: float
    layout: Layout
    span_m: float
    dt_s: float
    wake_length_m: float
    made_by: Mapping[str, str]
    engine: Engine
    captive: Callable[
        [NDArray[np.float64], Mapping[Signal, float], Pose | None],
        tuple[NDArray[np.float64], StripDrag | None, tuple[HealthLine, ...]],
    ]
    check_angles: Callable[[Mapping[Signal, float]], None]
    drag_lines: Callable[
        [StripDrag, Mapping[Signal, float], NDArray[np.float64] | None, StripStall | None],
        tuple[HealthLine, ...]
    ]
    flap_section: Callable[
        [StripDrag, Mapping[Signal, float], NDArray[np.float64] | None],
        tuple[NDArray[np.float64] | None, tuple[HealthLine, ...]],
    ]
    drag_solve: Solve | None
    appendages: Appendages | None
    waterlines: tuple[WaterlineItem, ...]
    propellers: tuple[PropellerItem, ...]
    frames: FrameTree
    free_surface: str
    store: Store | None = field(default=None, repr=False, compare=False)
    owner: object = field(default=None, repr=False, compare=False)
    straight_wake_below_ms: float | None = None
    air: FlightAir | None = field(default=None, repr=False, compare=False)
    cavitation: CavitationCheck | None = field(default=None, repr=False, compare=False)
    loss: CavitationLoss | None = field(default=None, repr=False, compare=False)


class TrimProblem:
    """The trim problem of a simulator. `Simulator.trim_problem` makes it; its constructor is not
    public (the `context` is internal).

    The trim of the simulator behind `context` for `motion`, with `ties` (a mapping `{a: b}`
    of commands of angles or of speed unknowns: `a` takes the value of `b`; None: no tie).

    Refused: a motion that is not `STRAIGHT` or a handle that is not a command of an angle or a
    speed unknown of the craft (`UnknownKeys`); a tie of a command of a speed to a command of an
    angle, a tie to itself and a chain of ties (`IllPosedTrim`)."""

    def __init__(
        self, context: TrimContext, motion: Motion, ties: Mapping[Control, Control] | None
    ) -> None:
        if motion not in SOLVED_ROWS:
            raise UnknownKeys(
                f"trim: the motion {motion!r} is not known; the motion is hs.STRAIGHT",
                data={"keys": [str(motion)]},
            )
        self._context = context
        self._craft: Craft = context.craft
        self._mesh: Any = context.mesh
        self._density: float = context.density_kgm3
        self._motion = motion
        # The command map (`command_map_of`): the commands of angles (joints and flaps) and
        # the commands of speeds (propellers), each in the order of the map.
        entries: tuple[CommandEntry, ...] = command_map_of(self._craft)
        self._angle_entries: tuple[CommandEntry, ...] = tuple(e for e in entries if e.unit == "rad")
        self._speed_entries: tuple[CommandEntry, ...] = tuple(e for e in entries if e.unit != "rad")
        recorded = {
            t.speed for e in self._speed_entries for t in e.things
            if isinstance(t, Propeller) and t.open_water is not None
        }
        self._propellers: tuple[Propeller, ...] = tuple(item.prop for item in context.propellers)
        self._driven: tuple[CommandEntry, ...] = tuple(
            e for e in self._speed_entries
            if any(isinstance(t, Propeller) and t.speed in recorded for t in e.things)
        )
        self._solved: tuple[Quantity, ...] = (
            (rows.force_x, *SOLVED_ROWS[motion]) if self._driven else SOLVED_ROWS[motion]
        )
        self._ties = MappingProxyType(dict(ties or {}))
        self._check_ties()
        lay = context.layout
        self._wired = frozenset((*lay.joint_signals, *lay.flap_signals))
        zero = {thing.angle: 0.0 for e in self._angle_entries for thing in _turned(e)}
        self._weight_n = G_MS2 * sum(load.value for load in masses(self._craft, zero))
        span_m = context.span_m
        scale = TOLERANCE_FRACTION * self._weight_n
        self._tolerance = np.array([scale] * 3 + [scale * span_m] * 3)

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
        """The rows that the motion solves: `(rows.force_x, rows.force_z, rows.moment_y)` when a
        propeller of the craft has an `OpenWater` record, else `(rows.force_z, rows.moment_y)`
        (design 19.36, "The trim")."""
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
    def wired(self) -> frozenset[Signal]:
        """The joint and flap signals of the lattice: the angles that the engine reads."""
        return self._wired

    @property
    def speed_commands(self) -> tuple[Control, ...]:
        """The commands of speeds of the craft. A pin on one that is not a speed unknown has no
        effect."""
        return tuple(entry.command for entry in self._speed_entries)

    @property
    def speed_unknowns(self) -> tuple[Control, ...]:
        """The commands of speeds that drive a propeller with an `OpenWater` record, in the
        order of the craft. They are unknowns of the row `force_x` (design 19.36)."""
        return tuple(entry.command for entry in self._driven)

    @property
    def candidates(self) -> tuple[Handle, ...]:
        """The unknowns that a pin can fix: `flight.pitch`, `flight.surge`, each command of an angle
        that is not tied, in the order of `craft.controls()`, then each speed unknown that is not
        tied."""
        commands = tuple(
            entry.command for entry in self._angle_entries if entry.command not in self._ties
        )
        spun = tuple(c for c in self.speed_unknowns if c not in self._ties)
        return (flight.pitch, flight.surge, *commands, *spun)

    def _check_ties(self) -> None:
        turns = {entry.command for entry in self._angle_entries}
        spun = set(self.speed_unknowns)
        known = turns | spun
        unknown = [h for pair in self._ties.items() for h in pair if h not in known]
        if unknown:
            others = {entry.command for entry in self._speed_entries}
            names = _text(dict.fromkeys(unknown))
            note = (
                " (a command of a speed is an unknown only when it drives a propeller with an "
                "open-water record)"
                if any(h in others for h in unknown)
                else ""
            )
            raise UnknownKeys(
                f"trim: ties name handles that are not commands of angles or speed unknowns of the "
                f"craft: {names}{note}; give commands of {_text(sorted(known, key=str))}",
                data={"keys": [str(h) for h in unknown]},
            )
        mixed = [(a, b) for a, b in self._ties.items() if (a in spun) != (b in spun)]
        if mixed:
            shown = ", ".join(f"{a} to {b}" for a, b in mixed)
            raise IllPosedTrim(
                f"trim: a tie of a command of a speed and a command of an angle: {shown}; tie a "
                "command of a speed to a command of a speed and a command of an angle to a "
                "command of an angle",
                data={"keys": [str(h) for pair in mixed for h in pair]},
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
    ) -> tuple[NDArray[np.float64], dict[Signal, float], dict[Signal, float]]:
        """The body velocities `nu` (6,), the joint and flap angles and the propeller speeds of a
        full set of `values`.

        `values` has `flight.pitch`, `flight.speed` or `flight.surge`, each command of an angle that
        is not tied and each speed unknown that is not tied. `flight.height` is not read. The
        angle of each joint and flap of the craft (also 0) is its command; a tied command has the
        value of its target. The speed (rev/s) of each propeller is its command: the value of the
        target for a tied command, the value in `values` for a pinned command, and 0.0 for a
        command that is not pinned, not tied and not a candidate. An angle that looks like degrees
        is refused (`LooksLikeDegrees`). The level path: `u = U cos(pitch)`, `w = U sin(pitch)` with
        the speed `U`, or `w = u tan(pitch)` with the surge `u`. Refused: a missing value
        (`MissingKeys`), a value for a tied command or both a speed and a surge
        (`IllPosedTrim`)."""
        needed = [
            flight.pitch,
            *(e.command for e in self._angle_entries if e.command not in self._ties),
            *(c for c in self.speed_unknowns if c not in self._ties),
        ]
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
        try:
            angle_rad(pitch, str(flight.pitch))
        except LooksLikeDegrees as error:
            raise LooksLikeDegrees(
                f"trim: {error.message}", data={"keys": [str(flight.pitch)], "values": [pitch]}
            ) from None
        if have_speed:
            speed = float(values[flight.speed])
            u, w = speed * math.cos(pitch), speed * math.sin(pitch)
        else:
            u = float(values[flight.surge])
            w = u * math.tan(pitch)
        nu = np.array([u, 0.0, w, 0.0, 0.0, 0.0])
        angles = {
            thing.angle: float(values[self._ties.get(entry.command, entry.command)])
            for entry in self._angle_entries
            for thing in _turned(entry)
        }
        self._context.check_angles(angles)
        speeds = {
            thing.speed: float(values.get(self._ties.get(entry.command, entry.command), 0.0))
            for entry in self._speed_entries
            for thing in _spun(entry)
        }
        return nu, angles, speeds

    def pose(self, values: Mapping[Handle, float]) -> Pose | None:
        """The pose against calm water of the point of `values` (free-surface design 5.1):
        `pose_of(values[flight.height], 0.0, values[flight.pitch])`, roll 0 (`hs.STRAIGHT`).
        None with `free_surface` `"none"`: the engine then reads no pose. `unknowns` checks that
        the height is pinned when it is needed."""
        if self._context.free_surface == "none":
            return None
        return pose_of(float(values[flight.height]), 0.0, float(values[flight.pitch]))

    def captive_solve(
        self, values: Mapping[Handle, float]
    ) -> tuple[NDArray[np.float64], tuple[HealthLine, ...]]:
        """`tau_flow` (6,) and the health lines of a captive solve (a straight wake) at
        `point(values)` and the pose `pose(values)`: one solve of the engine. `tau_flow` is the
        lattice wrench plus the section drag wrench (with section tables)."""
        nu, angles, _ = self.point(values)
        wired = {signal: value for signal, value in angles.items() if signal in self._wired}
        part_wrench, drag, lines = self._context.captive(nu, wired, self.pose(values))
        flow = np.asarray(part_wrench.sum(axis=0), dtype=np.float64)
        if drag is not None:
            flow = flow + np.asarray(drag.part_wrench, dtype=np.float64).sum(axis=0)
        return flow, lines

    def captive_wrench(self, values: Mapping[Handle, float]) -> NDArray[np.float64]:
        """`tau_flow` (6,): the wrench of `captive_solve` with no health lines."""
        return self.captive_solve(values)[0]

    def residual(
        self, wrench_flow: NDArray[np.float64], values: Mapping[Handle, float]
    ) -> NDArray[np.float64]:
        """The six rows (6,): `tau_flow + tau_weight + tau_buoyancy` at the pitch of `values`
        and roll 0, with the point masses and the volumes at the joint and flap angles of `values`
        (`fossen2011` Eq. 3.1, 4.3 to 4.5; `sim.statics`), plus the junction and pod drag (with
        the section tables) and the thrust of the propellers (with an `OpenWater` record) at
        `point(values)` (design 19.36, "Where the terms enter"). `wrench_flow` is the lattice
        wrench plus the section drag wrench (`captive_solve`, `Settled.wrench`). With a free
        surface (`pose(values)` not None) the volumes are those of the lofts below the calm
        plane and the strut drag at the waterline is in the terms (free-surface design 5.4,
        5.6)."""
        nu, angles, speeds = self.point(values)
        pitch = float(values[flight.pitch])
        pose = self.pose(values)
        weight = weight_wrench(masses(self._craft, angles), 0.0, pitch)
        buoyancy = buoyancy_wrench(
            volumes(self._craft, self._mesh, angles, pose), 0.0, pitch, self._density
        )
        out = np.asarray(wrench_flow, dtype=np.float64) + weight + buoyancy
        return with_terms(self, out, nu, angles, speeds, pose)

    def _speed_start(self, values: Mapping[Handle, float], command: Control) -> float:
        """The start of the free speed unknown `command` with no guess, at the start `values`: the
        propeller speed `n = (1 - w) U / (J D)` at which the advance ratio of the first propeller
        of the command is the middle `J` of the range of its record, with the speed `U` of the
        start point, clipped to the common range of the travels of the command. At a propeller
        speed of 0 there is no thrust and the difference has no slope, so the start is never 0:
        with `U` = 0 (the trim refuses a speed or a surge of 0; a guard only) or a clipped value
        of 0 or less, the start is the upper limit of that range. Ruling F6 of the plan
        `2026-11-27-force-balance` (a call of Task 8, no source; a start, not a physics term)."""
        nu, _, _ = self.point(values)
        entry = next(s for s in self._driven if s.command == command)
        driven = {thing.speed for thing in _spun(entry)}
        prop = next(p for p in self._propellers if p.speed in driven)
        record = prop.open_water
        assert record is not None
        low, high = _common(entry.travels)
        middle = 0.5 * (record.j_range[0] + record.j_range[1])
        speed = float(np.linalg.norm(nu[:3]))
        start = (1.0 - record.wake_fraction) * speed / (middle * prop.diameter_m)
        start = min(max(start, low), high)
        return start if start > 0.0 else high

    def solve(
        self, pins: Mapping[Handle, float], guess: Mapping[Handle, float] | None = None
    ) -> Trim:
        """The trim: stage 1, then stage 2 (design 19.32, "The solve (approach B)").

        Stage 1 gives the point on the straight wake. Then one new state marches at that point
        until it is settled (`settle`). While a solved row is out of its tolerance, the
        correction `x = x - J^-1 r` is made with the Jacobian of stage 1 (not made again), and the
        same march goes on at the new point. When a correction does not make the largest row, in
        units of its tolerance, smaller by `FALL_BACK_FACTOR`, the Jacobian is made again by
        central differences of `settle` on copies of the running state (`fall_back`), and again
        after each later correction that fails the same test. After `MAX_CORRECTIONS`
        corrections with a row out of its tolerance: `TrimFailed` with the values, the rows and
        the history. A march that does not settle, or a step with a fault: `TrimFailed` (see
        `settle`). A command outside its travel is not clipped: it is a health line. The
        lines of the section tables are those of the final march only (`Settled.table_lines`).
        The numbers have no source (design 19.32). `pins` and `guess` are those of `stage_1`.

        A key of `pins` or `guess` that is not a flight quantity or a control (a signal, a text)
        gives `UnknownKeys` with the known unknowns (`unknowns`). Then the call makes its
        `TrimCase` (the motion and the ties of this problem, `pins` and `guess`): a value that
        is not a real number (also a bool) is refused there (`InvalidDefinition`).
        `Trim.case` gives it.

        The kept trim (`sim.kept`): with the store of the simulator, a trim of the same ids and
        case that the store keeps is read back before `stage_1` (no solve and no step), as a trim
        of this problem with the case of this call; a trim that is made is kept there. With no
        store nothing is read and nothing is kept."""
        given = {} if guess is None else guess
        if isinstance(pins, Mapping) and isinstance(given, Mapping) and any(
            not isinstance(h, Quantity | Control) for h in (*pins, *given)
        ):
            self.unknowns(pins, given)  # `UnknownKeys`: no such key is a known unknown
        case = TrimCase(pins, motion=self._motion, ties=self._ties, guess=guess)
        from hydrosandbox.sim.kept import keep_trim, kept_trim

        found = kept_trim(self, case)
        if found is not None:
            return found
        one = stage_1(self, case.pins, dict(case.guess))
        solved = [ROW_ORDER.index(row) for row in self._solved]
        tolerance = self._tolerance
        engine = self._context.engine
        state = engine.new_state()
        values = dict(one.values)
        jacobian = one.jacobian[solved]
        lines: list[HealthLine] = list(one.health_lines)
        history: list[dict[str, object]] = []
        steps = 0
        corrections = 0
        fall_back = False
        previous = math.inf
        rows_now = np.full(len(ROW_ORDER), np.nan)
        while True:
            try:
                nu, angles, _ = self.point(values)
            except LooksLikeDegrees as error:
                raise _failed(_diverged(error), self, values, rows_now, history) from None
            settled = settle(self, state, nu, angles, self.pose(values))
            steps += settled.steps
            lines.extend(settled.health_lines)
            table = settled.table_lines
            rows_now = self.residual(settled.wrench, values)
            largest = float(np.max(np.abs(rows_now[solved]) / tolerance[solved]))
            history.append(
                {
                    "correction": corrections,
                    "steps": settled.steps,
                    "values": {str(h): float(v) for h, v in values.items()},
                    "rows": {str(r): float(v) for r, v in zip(ROW_ORDER, rows_now, strict=True)},
                    "largest_in_tolerances": largest,
                }
            )
            if largest <= 1.0:
                break
            if corrections == MAX_CORRECTIONS:
                raise _failed(
                    f"the solved rows are not within their tolerance after {MAX_CORRECTIONS} "
                    f"corrections of the settled march (largest row {largest:.3g} tolerances)",
                    self,
                    values,
                    rows_now,
                    history,
                )
            if largest > previous / FALL_BACK_FACTOR:
                fall_back = True
                try:
                    jacobian, more, extra = settled_jacobian(self, state, values, one.free)
                except LooksLikeDegrees as error:
                    raise _failed(_diverged(error), self, values, rows_now, history) from None
                steps += more
                lines.extend(extra)
            previous = largest
            try:
                correction = -np.linalg.solve(jacobian, rows_now[solved])
            except np.linalg.LinAlgError:
                raise _failed(
                    "the Jacobian of the correction is singular", self, values, rows_now, history
                ) from None
            values = {
                **values,
                **{h: values[h] + float(d) for h, d in zip(one.free, correction, strict=True)},
            }
            if not all(math.isfinite(values[h]) for h in one.free):
                raise _failed("a value is not finite", self, values, rows_now, history)
            corrections += 1
        trim = self._result(
            one, case, values, rows_now, state, (steps, corrections, fall_back), [*lines, *table]
        )
        keep_trim(trim)
        return trim

    def _result(
        self,
        one: Stage1,
        case: TrimCase,
        values: dict[Handle, float],
        rows_now: NDArray[np.float64],
        state: Any,
        counts: tuple[int, int, bool],
        lines: list[HealthLine],
    ) -> Trim:
        steps, corrections, fall_back = counts
        nu, angles, speeds = self.point(values)
        roles = dict(one.roles)
        out = dict(values)
        for a, b in self._ties.items():
            out[a], roles[a] = values[b], ROLE_DERIVED
        speed = float(np.linalg.norm(nu[:3]))
        for handle, value in ((flight.speed, speed), (flight.surge, nu[0]), (flight.heave, nu[2])):
            if handle not in out:
                out[handle], roles[handle] = float(value), ROLE_DERIVED
        weight = masses(self._craft, angles)
        pose = self.pose(values)
        wet = volumes(self._craft, self._mesh, angles, pose)
        weight_n = G_MS2 * sum(load.value for load in weight)
        weight_at = sum((load.value * load.at_m for load in weight), np.zeros(3)) / sum(
            load.value for load in weight
        )
        volume = sum(load.value for load in wet)
        buoyancy_n = self._density * G_MS2 * volume
        buoyancy_at = (
            sum((load.value * load.at_m for load in wet), np.zeros(3)) / volume
            if volume > 0.0
            else None
        )
        health = list(lines)
        terms = terms_of(self._context, nu, angles, speeds, pose=pose, limited=False)
        if terms.struts is not None:
            health.extend(terms.struts.health_lines)
        if self._driven:
            health.extend(terms.health_lines)
        for entry in self._angle_entries:
            for thing, (low, high) in zip(_turned(entry), entry.travels, strict=True):
                if not low <= angles[thing.angle] <= high:
                    health.append(_limit_line(entry, thing.name, angles[thing.angle], (low, high),
                                              "rad"))
        for entry in self._driven:
            for thing, (low, high) in zip(_spun(entry), entry.travels, strict=True):
                if not low <= speeds[thing.speed] <= high:
                    health.append(_limit_line(entry, thing.name, speeds[thing.speed], (low, high),
                                              "rev/s"))
        for row, value, tol in zip(ROW_ORDER, rows_now, self._tolerance, strict=True):
            if row in (rows.force_y, rows.moment_x, rows.moment_z) and abs(value) > tol:
                health.append(TRIM_NOT_SYMMETRIC_KIND.line(
                    f"{row} is {value:g}, above its tolerance {tol:g}: the craft or its commands "
                    "are not symmetric; this motion cannot trim it",
                    subject=(str(row),), number=float(abs(value) - tol)))
        if flight.height in case.pins and self._context.free_surface == "none":
            health.append(TRIM_HEIGHT_PINNED_KIND.line(
                f"{flight.height} is pinned: no effect in unbounded water",
                subject=(str(flight.height),)))
        return Trim(
            values=out,
            roles=roles,
            thrust_needed_n=math.nan if rows.force_x in self._solved else -float(rows_now[0]),
            weight_n=weight_n,
            weight_at_m=weight_at,
            buoyancy_n=buoyancy_n,
            buoyancy_at_m=buoyancy_at,
            conditioning=one.conditioning,
            weakest=one.weakest,
            steps=steps,
            corrections=corrections,
            fall_back=fall_back,
            straight_wake=dict(one.values),
            health_lines=worst_lines(health),
            made_by=dict(self._context.made_by),
            nu=nu,
            angles=angles,
            speeds=speeds,
            case=case,
            _rows_left=rows_now,
            _tolerance=self._tolerance,
            _buoyancy_of={load.name: self._density * G_MS2 * load.value for load in wet},
            _flow_state=state,
            _problem=self,
        )

    def unknowns(
        self, pins: Mapping[Handle, float], guess: Mapping[Handle, float]
    ) -> tuple[Handle, ...]:
        """The free unknowns for `pins` and `guess`, in the order of `candidates`.

        A pin fixes a candidate; `flight.speed` can be pinned in place of the surge; a pin on
        `flight.height` or on any command of a speed is taken. A guess is for a free unknown only.
        With `free_surface` not `"none"` the pin on `flight.height` is needed (else
        `InvalidDefinition` that names it). Refused: a handle that the motion does not know
        (`UnknownKeys`: also `flight.height` in the guess, which is never a free unknown); pins on
        the speed and the surge, a pin on a tied command, a guess on a pinned, a tied or a not free
        handle, a value that is not a finite number, a free surge with no guess, and a count of free
        unknowns that is not the count of solved rows (`IllPosedTrim`, naming the free unknowns and
        the rows)."""
        candidates = self.candidates
        spun = self.speed_commands
        pinnable = {*candidates, *self._ties, flight.speed, flight.height, *spun}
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
                f"{flight.height} and the commands of speeds",
                data={"pins": [str(h) for h in wrong_pins], "guess": [str(h) for h in wrong_guess]},
            )
        for what, mapping in (("pin", pins), ("guess", guess)):
            bad = [h for h, v in mapping.items() if not math.isfinite(float(v))]
            if bad:
                raise IllPosedTrim(
                    f"trim: the value of the {what} on {_text(bad)} is not a finite number",
                    data={"keys": [str(h) for h in bad]},
                )
        for what, mapping in (("pin", pins), ("guess", guess)):
            low = [h for h in (flight.speed, flight.surge) if h in mapping and mapping[h] <= 0.0]
            if low:
                raise IllPosedTrim(
                    f"trim: the value of the {what} on {_text(low)} is {mapping[low[0]]:g}; a "
                    "speed or a surge must be above 0",
                    data={"keys": [str(h) for h in low]},
                )
        surface = self._context.free_surface
        if surface != "none" and flight.height not in pins:
            raise InvalidDefinition(
                f"trim: free_surface={surface!r} needs the height of the body origin above calm "
                "water: pin hs.flight.height (m, positive up) in the pins of the trim",
                data={"field": "pins", "keys": [str(flight.height)]},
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
                "(a surge of 0 has no level path)",
                data={"keys": [str(flight.surge)]},
            )
        return free


@dataclass(frozen=True)
class Stage1:
    """The result of stage 1.

    - `values`: the value of each pinned and free unknown, by handle (the speed or the surge,
      the pitch, each command; a pin on the height or on a command of a speed too).
    - `roles`: the role of each handle of `values` (`ROLE_PINNED`, `ROLE_SOLVED`,
      `ROLE_NO_EFFECT`).
    - `jacobian`: (6, n), the six rows by the `free` unknowns at the solution (central
      differences of captive solves).
    - `free`: the free unknowns, in the order of the columns.
    - `iterations`: the count of corrections that were made.
    - `conditioning`: the smallest over the largest singular value of the solved rows of the
      Jacobian, each row divided by its tolerance and each column times its step.
    - `weakest`: the free unknown with the largest part in the direction of the smallest.
    - `health_lines`: the health lines of the captive solve at the solution (those of
      `Simulator.captive`, with no travel line), as records.
    """

    values: dict[Handle, float]
    roles: dict[Handle, Role]
    jacobian: NDArray[np.float64]
    free: tuple[Handle, ...]
    iterations: int
    conditioning: float
    weakest: Handle
    health_lines: tuple[HealthLine, ...]


def _step(problem: TrimProblem, values: Mapping[Handle, float], handle: Handle) -> float:
    """The step of a difference of `handle` at `values`: 0.1 deg for an angle (the pitch and a
    command of an angle), `U tan(0.1 deg)` for the surge (design 19.32; no source),
    `SPEED_STEP_REVPS` for a command of a speed (a call of the plan `2026-11-27-force-balance`)."""
    angle = math.radians(STEP_DEG)
    if handle == flight.surge:
        nu, _, _ = problem.point(values)
        return float(np.linalg.norm(nu[:3])) * math.tan(angle)
    if handle in problem.speed_unknowns:
        return SPEED_STEP_REVPS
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
        f"undetermined, rows {dependent} dependent on the others. Pin or tie one of the "
        "undetermined unknowns",
        data={"rank": rank, "undetermined": undetermined, "dependent": dependent, "where": where},
    )


def _diverged(error: LooksLikeDegrees) -> str:
    """The reason of a failed trim whose iterate (a value that the solver made: a Newton step, a
    correction or a step of a Jacobian) has an angle above 1.6 rad, the guard of
    `units.angle_rad`. Such a value is not an input in degrees, so the reason names the iterate
    and its values in rad, not the teaching text of `LooksLikeDegrees` (final fix wave of stage
    5, item 12). A pin or a guess in degrees is still refused at once with that text
    (`stage_1`)."""
    keys = error.data.get("keys", [])
    values = error.data.get("values", [])
    names = [str(key) for key in keys] if isinstance(keys, list) else []
    numbers = [float(value) for value in values] if isinstance(values, list) else []
    shown = ", ".join(f"{name}={value:g} rad"
                      for name, value in zip(names, numbers, strict=False)) or ", ".join(names)
    return (f"the trim diverged: the iterate has {shown}, above 1.6 rad (a value of the solver, "
            "not an input)")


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
        f"trim failed: {reason}. Last values {names}; rows {row_values}",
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
    solves of at most `MAX_ITERATIONS` times 1 + 2 for each free unknown). A free speed unknown
    with no guess starts at `TrimProblem._speed_start`."""
    free = problem.unknowns(pins, guess)
    solved = [ROW_ORDER.index(row) for row in problem.solved_rows]
    values: dict[Handle, float] = {h: float(v) for h, v in pins.items()}
    for handle in free:
        values[handle] = float(guess.get(handle, 0.0))
    problem.point(values)  # a pin or a guess in degrees: `LooksLikeDegrees` at once
    for handle in free:
        if handle in problem.speed_unknowns and handle not in guess:
            values[handle] = problem._speed_start(values, handle)
    history: list[dict[str, object]] = []
    last = np.full(len(ROW_ORDER), np.nan)
    for iteration in range(MAX_ITERATIONS):
        try:
            flow, health_lines = problem.captive_solve(values)
            residual = problem.residual(flow, values)
        except LooksLikeDegrees as error:
            raise _failed(_diverged(error), problem, values, last, history) from None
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
            raise _failed(_diverged(error), problem, values, residual, history) from None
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
                health_lines=health_lines,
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
) -> dict[Handle, Role]:
    """The role of each pinned and free handle. A pin on a command of a speed that is not a speed
    unknown has no effect (design 19.32, 19.36); a pin on the height too with `free_surface`
    `"none"` (with a free surface the height is pinned: free-surface design 6)."""
    spun = set(problem.speed_unknowns)
    no_effect: set[Handle] = {c for c in problem.speed_commands if c not in spun}
    if context_of(problem).free_surface == "none":
        no_effect.add(flight.height)
    roles: dict[Handle, Role] = {h: ROLE_NO_EFFECT if h in no_effect else ROLE_PINNED for h in pins}
    roles.update({h: ROLE_SOLVED for h in free})
    return roles


@dataclass(frozen=True)
class Settled:
    """The result of `settle`: a march that is settled.

    - `wrench`: (6,) the mean of the last `WINDOW` steps of the sum of the part wrenches of the
      lattice and of the section drag (with section tables; design 19.36).
    - `steps`: the count of steps of this call.
    - `health_lines`: the lines of the engine at those steps, as run lines with no step
      (design 19.46, question 23), one record for each condition: the worst line by its number
      (`health.worst_lines`, ruling H17).
    - `table_lines`: the lines of the section tables (stall, Reynolds number, flap angle) of
      the last step of the march, the settled step (`TrimContext.drag_lines`); empty with no
      section tables. They are in a field of their own so that `TrimProblem.solve` takes those
      of its final march only.
    """

    wrench: NDArray[np.float64]
    steps: int
    health_lines: tuple[HealthLine, ...]
    table_lines: tuple[HealthLine, ...] = ()


def settle(
    problem: TrimProblem,
    state: Any,
    nu: NDArray[np.float64],
    angles: Mapping[Signal, float],
    pose: Pose | None = None,
) -> Settled:
    """March `state` (a state of the engine seam) at `nu` (6,) and `angles` until it is settled.
    Each step is at the pose `pose` against calm water (`TrimProblem.pose`; None with
    `free_surface` `"none"`: the engine gets no pose).

    Settled (design 19.32; the numbers have no source): the march has made the steps in which
    the craft moves by its length plus the largest chord (`ceil((length + chord) / (U dt))`; the
    length is the range of x of the lattice at zero angles) and at least 2 windows; and the mean
    of each of the six rows over the last `WINDOW` steps is within `SETTLED_FRACTION` of its
    tolerance of its mean over the `WINDOW` steps before. A march that is not settled after
    `ceil(FAIL_WAKE_LENGTHS * wake_length / (U dt))` steps: `TrimFailed`, with the range of each
    of the six rows over the last 2 windows in `data["ranges"]`. A step with no wrench (a fault)
    or a load that is not finite: `TrimFailed` with the step of the fault in `data["step"]` (from
    0, design 19.46, change 12). Each `TrimFailed` of this function holds the texts of the
    health lines of the march in `data["health"]` and in `data["health_lines"]` the document of
    the worst line of each condition (change 14, ruling H17); the state is then not to be used.
    `state` goes on from where it was: a second call at new values is the correction of stage 2.
    `nu` and `angles` are the point of a trim (`Trim.nu`, `Trim.angles`) or a point near it
    (`linearize`). The march has the lattice wrench and the
    section drag (design 19.36); the junction, pod and propeller terms are added by `with_terms`
    (in `TrimProblem.residual` and `linearize`), so their health lines are not in
    `Settled.health_lines`. The section drag of the last step (the settled step) is checked
    against its tables (`Settled.table_lines`): the check of one step, not of the window."""
    context = context_of(problem)
    wired = {signal: value for signal, value in angles.items() if signal in problem.wired}
    speed_step = float(np.linalg.norm(nu[:3])) * context.dt_s
    layout = context.layout
    travel = float(np.ptp(layout.corners[..., 0])) + float(np.max(layout.strip_chord_m))
    first = max(math.ceil(travel / speed_step), 2 * WINDOW)
    limit = math.ceil(FAIL_WAKE_LENGTHS * context.wake_length_m / speed_step)
    tolerance = problem.tolerance
    sums: list[NDArray[np.float64]] = []
    lines: list[HealthLine] = []
    for count in range(1, limit + 1):
        out = context.engine.step(state, nu, wired, Calm(pose))
        lines.extend(out.health_lines)
        total = None
        if out.part_wrench is not None:
            total = np.asarray(out.part_wrench, dtype=np.float64).sum(axis=0)
            if out.drag is not None:
                total = total + np.asarray(out.drag.part_wrench, dtype=np.float64).sum(axis=0)
        if total is None or not np.all(np.isfinite(total)):
            reason = "a step of the march has a fault" if total is None else (
                "a load of the march is not finite"
            )
            kept = worst_lines(lines)
            found = texts(kept)
            raise TrimFailed(
                f"trim failed: {reason} at step {count - 1} of this march; health: "
                f"{'; '.join(found) or 'none'}",
                data={"step": count - 1, "health": list(found),
                      "health_lines": [line.document() for line in kept]},
            )
        sums.append(total)
        if count < first:
            continue
        last = np.mean(sums[-WINDOW:], axis=0)
        before = np.mean(sums[-2 * WINDOW : -WINDOW], axis=0)
        if np.all(np.abs(last - before) <= SETTLED_FRACTION * tolerance):
            table = (
                context.drag_lines(out.drag, angles, out.lift_incidence, out.lift_stall)
                if out.drag is not None else ()
            )
            return Settled(last, count, worst_lines(lines), table)
    kept = worst_lines(lines)
    recent = np.array(sums[-2 * WINDOW :])
    ranges = {str(row): float(np.ptp(recent[:, i])) for i, row in enumerate(ROW_ORDER)}
    limits = {str(row): float(t) for row, t in zip(ROW_ORDER, tolerance, strict=True)}
    raise TrimFailed(
        f"trim failed: the march is not settled after {limit} steps "
        f"({FAIL_WAKE_LENGTHS:g} wake lengths); range of each row over the last {len(recent)} "
        f"steps: {ranges}; tolerance {limits}",
        data={
            "ranges": ranges,
            "steps": limit,
            "tolerance": limits,
            "health": list(texts(kept)),
            "health_lines": [line.document() for line in kept],
        },
    )


def settled_jacobian(
    problem: TrimProblem, state: Any, values: Mapping[Handle, float], free: tuple[Handle, ...]
) -> tuple[NDArray[np.float64], int, tuple[HealthLine, ...]]:
    """The fall back Jacobian (solved rows, n): central differences of `settle` on copies of the
    running `state`, with the steps of `_step`. Also the count of steps and the health lines
    (the worst line of each condition, ruling H17)."""
    engine = context_of(problem).engine
    solved = [ROW_ORDER.index(row) for row in problem.solved_rows]
    out = np.zeros((len(solved), len(free)))
    steps = 0
    lines: list[HealthLine] = []
    for column, handle in enumerate(free):
        step = _step(problem, values, handle)
        rows_pm = []
        for sign in (1.0, -1.0):
            moved = {**values, handle: values[handle] + sign * step}
            nu, angles, _ = problem.point(moved)
            settled = settle(problem, engine.copy_state(state), nu, angles, problem.pose(moved))
            steps += settled.steps
            lines.extend(settled.health_lines)
            rows_pm.append(problem.residual(settled.wrench, moved)[solved])
        out[:, column] = (rows_pm[0] - rows_pm[1]) / (2.0 * step)
    return out, steps, worst_lines(lines)


@dataclass(frozen=True, eq=False)
class Trim:
    """The result of `TrimProblem.solve`: the steady state of a straight flight (design 19.32).

    - `trim[handle]`: the value of a handle (a pin, a solved unknown, a tied command, a derived
      flight quantity); `trim.role(handle)`: `"pinned"`, `"solved"`, `"derived"` or `"no effect"`.
      A pin on a command of a speed that is not a speed unknown has no effect, and a pin on the
      height with `free_surface` `"none"` (with a free surface it is pinned). A key that is not
      in the trim: `UnknownKeys`.
    - `trim.row_left(row)` (N or N m): the value of a row of `hs.rows` at the settled march.
      `trim.tolerance_of(row)`: the tolerance of the row. A handle that is not a row:
      `UnknownKeys`. `thrust_needed_n`: minus the row `force_x` for a trim with two solved rows
      (the stand-in thrust of design 19.34); `nan` for a trim that solves the row `force_x`
      (a craft with an `OpenWater` record, design 19.36).
    - `weight_n`, `weight_at_m` (3,), `buoyancy_n`, `buoyancy_at_m` (3,) or None with no
      buoyancy. `trim.buoyancy_of(part)` (N): the buoyancy of a part of the craft that has a
      loft (a foil, a strut or a pod). With a free surface: of the loft below the calm plane at
      the pose of the trim (free-surface design 5.4). The form of `LoadsView.of`: a part that
      has no buoyancy (a part with no loft, a text, a part of another craft) gives
      `UnknownKeys`.
    - `conditioning`, `weakest`: of the straight-wake Jacobian of stage 1 (see `Stage1`).
    - `steps`: the steps of all the marches of stage 2 (the fall back too); `corrections`;
      `fall_back`.
    - `straight_wake`: the values of stage 1.
    - `health_lines`: the health lines (design 19.46; records, `hydrosandbox.health`): of stage
      1, of each step of the marches, of the section tables at the settled step, of the struts
      at the waterline and of the propellers at the point (`propeller_loads`), of the commands
      outside their limits (`TRIM_OUTSIDE_LIMITS_KIND`), of the rows that are not solved
      (`TRIM_NOT_SYMMETRIC_KIND`), of a pin with no effect (`TRIM_HEIGHT_PINNED_KIND`), and the
      build notes. Run lines and build notes: no line has a step (question 23). One record for
      each condition, the worst line by its number (`health.worst_lines`, ruling H17); a build
      note is a record of its own. `health` (a property) gives the text of each condition: the
      worst line by its number, with no step words (`health.texts`). The limits of a command
      here are the travel of each thing, not the limit of an actuator (design 7.2): a command
      that the limit of an actuator clips gets no line here, and it moves the state at the first
      step of a march (the march clips it, with a line).
    - `made_by`: the ids of what the trim reads (`simulator.TRIM_IDS`: the layers
      of the craft that a trim reads, the three solve ids, the engine, the platform and
      the code id; no id of the simulator, so a simulator with another time constant takes the
      trim). `nu` (6,) and `angles` (joint or flap angle signal to rad): the point.
      `speeds` (propeller speed signal to rev/s): the propeller speeds of the point
      (`TrimProblem.point`).
    - `case`: the `TrimCase` of the call of `TrimProblem.solve` (the motion, the ties, the pins
      and the guess).

    Each array that a `Trim` holds or gives is a read-only copy made at the construction. The
    fields with a leading underscore are private: the rows left, the tolerances, the buoyancy of
    each part, the settled flow state of the engine and the problem that made the trim
    (`flow_state_of`, `problem_of`: for `linearize`; `private_fields_of`: for `sim.kept`).

    A trim that a simulator with a store reads back (`sim.kept`) has the
    same fields with the same bits, a new flow state of its engine with the bits of the state
    that was kept, the problem and the case of the call that asks, and its values in the order
    of that call.
    """

    values: Mapping[Handle, float]
    roles: Mapping[Handle, Role]
    thrust_needed_n: float
    weight_n: float
    weight_at_m: NDArray[np.float64]
    buoyancy_n: float
    buoyancy_at_m: NDArray[np.float64] | None
    conditioning: float
    weakest: Handle
    steps: int
    corrections: int
    fall_back: bool
    straight_wake: Mapping[Handle, float]
    health_lines: tuple[HealthLine, ...]
    made_by: Mapping[str, str]
    nu: NDArray[np.float64]
    angles: Mapping[Signal, float]
    speeds: Mapping[Signal, float]
    case: TrimCase
    _rows_left: NDArray[np.float64] = field(repr=False)
    _tolerance: NDArray[np.float64] = field(repr=False)
    _buoyancy_of: Mapping[str, float] = field(repr=False)
    _flow_state: Any = field(repr=False)
    _problem: TrimProblem = field(repr=False)

    def __post_init__(self) -> None:
        for name in (
            "values", "roles", "_buoyancy_of", "straight_wake", "made_by", "angles", "speeds"
        ):
            object.__setattr__(self, name, MappingProxyType(dict(getattr(self, name))))
        object.__setattr__(self, "health_lines", health_records(self.health_lines, "a Trim"))
        for name in ("weight_at_m", "buoyancy_at_m", "nu", "_rows_left", "_tolerance"):
            value = getattr(self, name)
            if value is not None:
                array = np.array(value, dtype=np.float64)
                array.flags.writeable = False
                object.__setattr__(self, name, array)

    @property
    def health(self) -> tuple[str, ...]:
        """The text of each condition of `health_lines` (`health.texts`): one line for each
        condition, the worst by its number, with no step words. The order: the faults, the run
        lines, the build notes."""
        return texts(self.health_lines)

    def __getitem__(self, handle: Handle) -> float:
        if handle not in self.values:
            raise UnknownKeys(
                f"trim: {handle} is not in this trim; known: {_text(self.values)}",
                data={"keys": [str(handle)]},
            )
        return self.values[handle]

    def role(self, handle: Handle) -> Role:
        """The role of `handle`."""
        self[handle]
        return self.roles[handle]

    def _row_index(self, row: Quantity) -> int:
        if row not in ROW_ORDER:
            raise UnknownKeys(
                f"trim: {row} is not a row; the rows are {_text(ROW_ORDER)}",
                data={"keys": [str(row)]},
            )
        return ROW_ORDER.index(row)

    def row_left(self, row: Quantity) -> float:
        """The value of `row` (a handle of `hs.rows`) at the settled march, in N or N m."""
        return float(self._rows_left[self._row_index(row)])

    def tolerance_of(self, row: Quantity) -> float:
        """The tolerance of `row` (a handle of `hs.rows`), in N or N m."""
        return float(self._tolerance[self._row_index(row)])

    def buoyancy_of(self, part: Part) -> float:
        """The buoyancy of `part` in N: a part object of the craft (for example
        `craft.part("front_foil")`) that has a loft, a part equal to it, or the part as the craft
        file writes it (`Craft.own`: a craft in other axes). As `LoadsView.of`: a text, a part
        that has no buoyancy (no loft, or not a foil, a strut or a pod), a part with an unknown
        name, or a part with the name of a part of the craft and another definition gives
        `UnknownKeys` with the nearest name and the names of the parts that have a buoyancy."""
        craft = context_of(self._problem).craft
        known = list(self._buoyancy_of)
        name = part if isinstance(part, str) else getattr(part, "name", None)
        key = name if isinstance(name, str) else repr(part)
        if not isinstance(part, str) and key in known:
            try:
                own = craft.own(part)
            except UnknownKeys:
                pass  # the refusal below names the parts with a buoyancy
            else:
                # A thing can have the name of a part (a flap `elevator` on the foil
                # `elevator`): `own` gives that thing, which is not the part.
                if own is craft.part(key):
                    return self._buoyancy_of[key]
        hint = nearest(key, known)
        if isinstance(part, str):
            reason = f"give the part object, not the text {key!r}"
        elif key in known:
            reason = (
                f"the given part is not the part {key!r} of the craft (same name, other "
                "definition)"
            )
        else:
            shown = f"; did you mean {hint}?" if hint is not None else ""
            reason = f"no buoyancy of the part {key!r}{shown}"
        raise UnknownKeys(
            f"trim: buoyancy_of: {reason}. The parts with a buoyancy are {', '.join(known)}",
            data={"keys": [key], "nearest": [hint], "known": known},
        )

    def __str__(self) -> str:
        lines = [
            f"{h}: {v:.6g}{' ' + h.unit if h.unit else ''} ({self.roles[h]})"
            for h, v in self.values.items()
        ]
        lines += [
            f"row {row}: {value:+.4g} {row.unit} (tolerance {tol:.2g} {row.unit})"
            for row, value, tol in zip(ROW_ORDER, self._rows_left, self._tolerance, strict=True)
        ]
        lines.append(
            f"conditioning {self.conditioning:.3g}, weakest unknown {self.weakest}; "
            f"{self.steps} steps, {self.corrections} corrections"
            + (", fall back" if self.fall_back else "")
        )
        return "\n".join(lines)
