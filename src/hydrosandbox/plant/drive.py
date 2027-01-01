"""The drive of a plant (POC hydraulics design 5.2 and 5.4,
`docs/superpowers/specs/2026-12-22-poc-hydraulics-design.md`): a model outside
`Simulator.advance` that moves things of the craft, for example the hydraulics of a boat.

A run names its drive (`Run.drive`), and the plant steps it before each step of the craft
(`hydrosandbox.plant.core`). The angle of the drive goes into `advance` as the command of a thing
with no actuator (`Craft.without_actuators`), which takes its command at once.

- `Drive`: the interface.
- `DriveStep`: what a drive gives at its start and at each step.
- `DriveFault`: the error that a drive raises when it cannot give its angles. The plant makes a
  health line of `DRIVE_FAULT_KIND` from it and stops until a reset.
- `LoadLaw`: how the load of a thing changes with its motion inside a step.
- `loads_of`: the loads that the plant gives to a drive; `load_of`: the load of one thing.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from types import MappingProxyType
from typing import TYPE_CHECKING, Protocol

from hydrosandbox.definition.craft import Craft
from hydrosandbox.definition.parts import Flap, Joint, MovingPanel, Propeller
from hydrosandbox.errors import HsError, InvalidDefinition
from hydrosandbox.health import HealthLine, Kind
from hydrosandbox.solver.load_slopes import LoadSlopes

if TYPE_CHECKING:
    from hydrosandbox.sim.advance import Outputs

__all__ = ["DRIVE_FAULT_KIND", "Drive", "DriveFault", "DriveStep", "LoadLaw", "load_of",
           "loads_of"]

DRIVE_FAULT_KIND = Kind("drive_fault", fault=True)
"""The kind of the line of a drive that raised `DriveFault`, or gave an angle that is not finite or
no angle for one of its things: the plant made no step. Its subject: `("drive",)`. No number."""


class DriveFault(HsError):
    """A drive cannot give its angles (for example, its model stopped). The drive raises it from
    its constructor, `start` or `step`. The plant makes a fault of it
    (`DRIVE_FAULT_KIND`)."""


@dataclass(frozen=True)
class DriveStep:
    """What a drive gives at its start and at each step.

    - `angles`: the angle in rad of each thing of the drive at the END of the step, by the name of
      the thing.
    - `signals`: the other values of the drive, by name (for example pressures). They go into
      `StepRecord.drive`. The prefix `load.` is reserved: the plant adds `load.<thing>`, and it
      replaces a signal of the drive with that name.
    - `health_lines`: run lines (`Kind.line`). The plant makes them lines of its step."""

    angles: Mapping[str, float]
    signals: Mapping[str, float]
    health_lines: tuple[HealthLine, ...] = ()

    def __post_init__(self) -> None:
        for name in ("angles", "signals"):
            object.__setattr__(self, name, MappingProxyType(dict(getattr(self, name))))


@dataclass(frozen=True)
class LoadLaw:
    """How the load of a thing changes with its motion inside a step (design
    `2027-01-01-hydraulic-linear-load-design.md`, section 2): at the angle `a` the load is

        load + slopes.per_rad (a - angle) + slopes.per_rad_s (a' - rate)
             + slopes.per_rad_s2 (a'' - accel)

    with `load` the load of the step and `angle` the angle of the drive at the start of the step.
    `rate_rad_s`, `accel_rad_s2`: the motion that `load` has in it (0 for a flap: its section
    tables know no motion)."""

    slopes: LoadSlopes
    rate_rad_s: float = 0.0
    accel_rad_s2: float = 0.0


NO_LAWS: Mapping[str, LoadLaw] = MappingProxyType({})


class Drive(Protocol):
    """A model that moves things of a craft. The names of the mappings are the names of the
    things. Angles are in rad and loads in N m; a load is positive toward a positive angle.

    The constructor must be cheap: `Run` makes one drive, reads `things` and closes it. Work that
    takes time (for example, the settling of the model) belongs to `start`."""

    @property
    def things(self) -> tuple[str, ...]:
        """The names of the joints and the flaps that the drive moves."""
        ...

    @property
    def failures(self) -> Mapping[str, Mapping[str, str]]:
        """The failures that the model of the drive can have: for each name (a part of the drive,
        or one of its things) its modes, each with the words of its health line, for example
        `{"pump": {"off": "gives no flow"}}`. Empty for a drive with none. The same for each
        drive of a run."""
        ...

    def start(self, angles: Mapping[str, float], loads: Mapping[str, float]) -> DriveStep:
        """Start at rest at `angles` with the constant `loads`. Called one time, before the
        first `step`."""
        ...

    def step(self, references: Mapping[str, float], loads: Mapping[str, float],
             dt_s: float, laws: Mapping[str, LoadLaw] = NO_LAWS) -> DriveStep:
        """One step of `dt_s` with the references (the commands, limited to the travel) held. The
        load of a thing in `laws` follows the motion of the thing in the step (`LoadLaw`); that of
        another thing is held. A drive that has no use for the laws can leave them."""
        ...

    def fail(self, name: str, mode: str) -> None:
        """Start the failure `mode` of `name`, one of `failures`, in the next `step`. It stays
        until `close`."""
        ...

    def close(self) -> None:
        """Free what the drive holds. Called one time for each drive, also with no `start`."""
        ...


def load_of(thing: Joint | Flap | MovingPanel, out: Outputs) -> float | None:
    """The load in N m of `thing` in the step `out`, positive toward a positive angle: `total_nm` of
    a joint (`Outputs.joint_load_of`) and `section_nm` of a flap (`Outputs.flap_load_of`). None for
    a flap of a solve with no section tables and for a moving panel. The actuator applies minus
    this load."""
    if isinstance(thing, Joint):
        return out.joint_load_of(thing).total_nm
    return out.flap_load_of(thing).section_nm


def loads_of(craft: Craft, things: Sequence[str], out: Outputs) -> dict[str, float]:
    """The load in N m of each thing of `things` in the step `out` of `craft`, positive toward a
    positive angle (`load_of`). A propeller, and a flap or a moving panel with no hinge load from
    section tables, is `InvalidDefinition`; a step that was not made is `UnknownKeys`."""
    loads: dict[str, float] = {}
    for name in things:
        thing = craft.thing(name)
        load = None if isinstance(thing, Propeller) else load_of(thing, out)
        if load is None:
            raise InvalidDefinition(f"loads_of: {name} has no hinge load; give a joint, or a flap "
                                    "of a solve with section tables", data={"thing": name})
        loads[name] = load
    return loads
