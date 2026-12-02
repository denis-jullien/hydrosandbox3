"""The two craft of the trim tests, with their pins and ties, and a timed solve.

Shared by `tests/sim/test_trim.py`, `tests/sim/test_linearize.py` and
`tests/validation/test_trim_engines.py`. The engine is a parameter: `"warp"` (the default) or
`"reference"`.
"""

import dataclasses
import time
from collections.abc import Mapping
from pathlib import Path
from typing import Any, Literal, NamedTuple

import hydrosandbox as hs
from hydrosandbox.sim.engines import EngineStep
from hydrosandbox.sim.trim import TrimProblem
from vessels.minipoc.define import tables as minipoc_tables

ROOT = Path(__file__).parents[1]
SPEED_MS = 6.0


class Craft(NamedTuple):
    sim: hs.Simulator
    vessel: Any
    pins: dict[hs.Handle, float]
    ties: dict[hs.Control, hs.Control]
    rake: hs.Control


def boat_solve(transition: Literal["tripped", "free"] | None = None, **fields: Any) -> hs.Solve:
    """The solve of the boat: dt 5 ms, `SPEED_MS`, range 4 to 10 m/s, the counts of the rule,
    the other `fields` of `hs.Solve`; with `transition`, the tables of the boat
    (`tests/data/tables/boat`) in that setting, else no tables."""
    if transition is not None:
        fields = {**fields, "tables": hs.read_section_tables(TABLES / "boat"),
                  "transition": transition}
    return hs.Solve(dt_s=0.005, reference_speed_ms=SPEED_MS, speed_range_ms=(4.0, 10.0), **fields)


def boat_craft(
    vessel: Any = None,
    engine: Literal["warp", "reference"] = "warp",
    settings: hs.Solve | None = None,
) -> Craft:
    """The reference boat (or `vessel`) with `settings` (None: `boat_solve()`) on `engine`."""
    if vessel is None:
        vessel = hs.reference_boat()
    solve = boat_solve() if settings is None else settings
    sim = hs.build(vessel, hs.mesh(vessel, solve), dataclasses.replace(solve, engine=engine))
    p = vessel.parts
    pins = {
        hs.flight.speed: SPEED_MS,
        p.flap_port.command: 0.0,
        p.flap_stbd.command: 0.0,
        p.yaw.command: 0.0,
    }
    return Craft(sim, vessel, pins, {}, p.rake.command)


TABLES = ROOT / "tests" / "data" / "tables"
KT = (0.503559, -0.42431, 0.125257, -0.039024)  # the cubics of `tests/sim/test_propulsion.py`
KQ = (0.099406, -0.08904, 0.051152, -0.020949)


def propelled_boat() -> Any:
    """The reference boat with an `OpenWater` record on its propeller (`j_range` 0.2 to 1.6)."""
    boat = hs.reference_boat()
    record = hs.OpenWater(kt=KT, kq=KQ, j_range=(0.2, 1.6))
    parts = boat.parts._replace(prop=dataclasses.replace(boat.parts.prop, open_water=record))
    return hs.Vessel("propelled_boat", parts, frames=boat.frames)


class TwinParts(NamedTuple):
    body: hs.RigidBody
    front_foil: hs.Foil
    front_strut: hs.Strut
    elevator: hs.Foil
    rudder: hs.Strut
    flap_port: hs.Servo
    flap_stbd: hs.Servo
    rake: hs.Servo
    yaw: hs.Servo
    motor: hs.Shaft
    prop: hs.Propeller
    motor_2: hs.Shaft
    prop_2: hs.Propeller


def twin_boat() -> Any:
    """The propelled boat with a second shaft and propeller; the second propeller is the first
    mirrored in y."""
    one = propelled_boat().parts
    motor_2 = dataclasses.replace(one.motor, name="motor_2")
    x, y, z = one.prop.position_m
    prop_2 = dataclasses.replace(
        one.prop, name="prop_2", shaft_speed=motor_2.speed, position_m=(x, -y, z)
    )
    parts = TwinParts(*one, motor_2=motor_2, prop_2=prop_2)
    return hs.Vessel("twin_boat", parts, frames=hs.reference_boat().frames)


def propelled_boat_craft(
    viscous: bool = True,
    transition: Literal["tripped", "free"] = "tripped",
    engine: Literal["warp", "reference"] = "warp",
    vessel: Any = None,
) -> Craft:
    """The propelled boat (or `vessel`) with the pins of `boat_craft` (none on the shaft) and,
    with `viscous`, the tables of `tests/data/tables/boat` in the setting `transition`."""
    return boat_craft(
        propelled_boat() if vessel is None else vessel,
        engine,
        boat_solve(transition if viscous else None),
    )


def without_open_water(vessel: Any) -> Any:
    """`vessel` with no `OpenWater` record on its propellers (the MiniPOC of stage 2)."""
    parts = vessel.parts._replace(**{
        name: dataclasses.replace(part, open_water=None)
        for name, part in vessel.parts._asdict().items()
        if isinstance(part, hs.Propeller)
    })
    return hs.Vessel(vessel.name, parts, frames=vessel.frames)


def minipoc_craft(
    engine: Literal["warp", "reference"] = "warp",
    transition: Literal["tripped", "free"] | None = None,
    open_water: bool = True,
) -> Craft:
    """The saved MiniPOC. Its two propellers have their open-water record, so the trim has three
    rows; the unknowns are the pitch, `rake_port` and `shaft_port` (`shaft_stbd` is tied to it).

    With `transition` None (the default) the solve has no section tables: the thrust balances
    the induced drag only. With `"tripped"` or `"free"` it has the tables of the craft
    (`vessels.minipoc.define.tables`) in that setting. With `open_water` False the
    propellers have no record (`without_open_water`): the trim has two rows and no shaft tie."""
    project = hs.Project.load(ROOT / "vessels" / "minipoc" / "project")
    vessel, plan = project.vessel, project.solve
    if not open_water:
        vessel = without_open_water(vessel)
    mesh = hs.mesh(vessel, plan, import_report=project.import_report)
    viscous = {} if transition is None else {"tables": minipoc_tables(), "transition": transition}
    sim = hs.build(vessel, mesh, dataclasses.replace(plan, engine=engine, **viscous))
    p = vessel.parts
    pins = {
        hs.flight.speed: plan.reference_speed_ms,
        p.flap_port.command: 0.0,
        p.yaw_port.command: 0.0,
    }
    ties = {
        p.flap_stbd.command: p.flap_port.command,
        p.yaw_stbd.command: p.yaw_port.command,
        p.rake_stbd.command: p.rake_port.command,
    }
    if open_water:
        ties[p.shaft_stbd.command] = p.shaft_port.command
    return Craft(sim, vessel, pins, ties, p.rake_port.command)


class Solved(NamedTuple):
    problem: TrimProblem
    trim: hs.Trim
    wall_s: float


def solve(craft: Craft, **kwargs: Any) -> Solved:
    problem = craft.sim.trim_problem(motion=hs.STRAIGHT, ties=craft.ties)
    start = time.perf_counter()
    result = problem.solve(craft.pins, **kwargs)
    return Solved(problem, result, time.perf_counter() - start)


def values(trim: hs.Trim) -> dict[hs.Handle, float]:
    """The pinned and the solved values of a trim (the input of `TrimProblem.point`)."""
    return {h: v for h, v in trim.values.items() if trim.role(h) in ("pinned", "solved")}


class Fault:
    """The seam of an engine, with a fault (no wrench) at its step number `at`."""

    def __init__(self, engine: Any, at: int) -> None:
        self._engine, self._at, self._count = engine, at, 0

    def new_state(self) -> Any:
        return self._engine.new_state()

    def copy_state(self, state: Any) -> Any:
        return self._engine.copy_state(state)

    def step(self, state: Any, nu: Any, angles: Mapping[Any, float]) -> EngineStep:
        self._count += 1
        if self._count == self._at:
            return EngineStep(None, None, ("the engine had a fault: a test line",), None)
        return self._engine.step(state, nu, angles)  # type: ignore[no-any-return]


class Counting:
    """The seam of an engine that counts the steps that the engine makes."""

    def __init__(self, engine: Any) -> None:
        self._engine, self.steps = engine, 0

    def new_state(self) -> Any:
        return self._engine.new_state()

    def copy_state(self, state: Any) -> Any:
        return self._engine.copy_state(state)

    def step(self, state: Any, nu: Any, angles: Mapping[Any, float]) -> EngineStep:
        self.steps += 1
        return self._engine.step(state, nu, angles)  # type: ignore[no-any-return]


class Linear(NamedTuple):
    """A solved trim, its `Jacobian` and the wall time of `linearize` in s."""

    solved: Solved
    jac: hs.Jacobian
    wall_s: float


def linearize(craft: Craft, solved: Solved) -> Linear:
    start = time.perf_counter()
    jac = craft.sim.linearize(solved.trim)
    return Linear(solved, jac, time.perf_counter() - start)
