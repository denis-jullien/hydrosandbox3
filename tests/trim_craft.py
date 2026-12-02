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

from flight_craft import with_parts

import hydrosandbox as hs
from hydrosandbox.sim.engines import EngineStep
from hydrosandbox.sim.trim import TrimProblem
from vessels.minipoc.define import tables as minipoc_tables

ROOT = Path(__file__).parents[1]
SPEED_MS = 6.0


class TrimSetup(NamedTuple):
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
) -> TrimSetup:
    """The reference boat (or `vessel`) with `settings` (None: `boat_solve()`) on `engine`."""
    if vessel is None:
        vessel = hs.reference_boat()
    solve = boat_solve() if settings is None else settings
    sim = hs.build(vessel, hs.mesh(vessel, solve), dataclasses.replace(solve, engine=engine))
    pins = {
        hs.flight.speed: SPEED_MS,
        vessel.thing("flap_port", hs.Flap).command: 0.0,
        vessel.thing("flap_stbd", hs.Flap).command: 0.0,
        vessel.thing("yaw", hs.Joint).command: 0.0,
    }
    return TrimSetup(sim, vessel, pins, {}, vessel.thing("rake", hs.Joint).command)


TABLES = ROOT / "tests" / "data" / "tables"
KT = (0.503559, -0.42431, 0.125257, -0.039024)  # the cubics of `tests/sim/test_propulsion.py`
KQ = (0.099406, -0.08904, 0.051152, -0.020949)


def propelled_boat() -> Any:
    """The reference boat with an `OpenWater` record on its propeller (`j_range` 0.2 to 1.6)."""
    boat = hs.reference_boat()
    record = hs.OpenWater(kt=KT, kq=KQ, j_range=(0.2, 1.6))
    prop = dataclasses.replace(boat.part("prop", hs.Propeller), open_water=record)
    return with_parts(boat, name="propelled_boat", prop=prop)


def twin_boat() -> Any:
    """The propelled boat with a second propeller and its actuator; the second propeller is the
    first mirrored in y."""
    one = propelled_boat()
    x, y, z = one.part("prop", hs.Propeller).position_m
    prop_2 = dataclasses.replace(one.part("prop", hs.Propeller), name="prop_2",
                                 position_m=(x, -y, z))
    return with_parts(one, prop_2, name="twin_boat",
                      actuators=(hs.FirstOrder("prop_2", prop_2, 0.1),))


def propelled_boat_craft(
    viscous: bool = True,
    transition: Literal["tripped", "free"] = "tripped",
    engine: Literal["warp", "reference"] = "warp",
    vessel: Any = None,
) -> TrimSetup:
    """The propelled boat (or `vessel`) with the pins of `boat_craft` (none on the shaft) and,
    with `viscous`, the tables of `tests/data/tables/boat` in the setting `transition`."""
    return boat_craft(
        propelled_boat() if vessel is None else vessel,
        engine,
        boat_solve(transition if viscous else None),
    )


def without_open_water(vessel: Any) -> Any:
    """`vessel` with no `OpenWater` record on its propellers (the MiniPOC of stage 2)."""
    changed = {part.name: dataclasses.replace(part, open_water=None)
               for part in vessel.parts if isinstance(part, hs.Propeller)}
    return with_parts(vessel, **changed)  # pyright: ignore[reportArgumentType]  # part names


def minipoc_craft(
    engine: Literal["warp", "reference"] = "warp",
    transition: Literal["tripped", "free"] | None = None,
    open_water: bool = True,
) -> TrimSetup:
    """The saved MiniPOC. Its two propellers have their open-water record, so the trim has three
    rows; the unknowns are the pitch, `rake_port` and `prop_port` (`prop_stbd` is tied to it).

    With `transition` None (the default) the solve has no section tables: the thrust balances
    the induced drag only. With `"tripped"` or `"free"` it has the tables of the craft
    (`vessels.minipoc.define.tables`) in that setting. With `open_water` False the
    propellers have no record (`without_open_water`): the trim has two rows and no shaft tie."""
    project = hs.Project.load(ROOT / "vessels" / "minipoc" / "project")
    vessel, plan = project.craft, project.solve
    if not open_water:
        vessel = without_open_water(vessel)
    mesh = hs.mesh(vessel, plan, import_report=project.import_report)
    viscous = {} if transition is None else {"tables": minipoc_tables(), "transition": transition}
    sim = hs.build(vessel, mesh, dataclasses.replace(plan, engine=engine, **viscous))
    pins = {
        hs.flight.speed: plan.reference_speed_ms,
        vessel.thing("flap_port", hs.Flap).command: 0.0,
        vessel.thing("yaw_port", hs.Joint).command: 0.0,
    }
    ties = {
        vessel.thing("flap_stbd", hs.Flap).command: vessel.thing("flap_port", hs.Flap).command,
        vessel.thing("yaw_stbd", hs.Joint).command: vessel.thing("yaw_port", hs.Joint).command,
        vessel.thing("rake_stbd", hs.Joint).command: vessel.thing("rake_port", hs.Joint).command,
    }
    if open_water:
        ties[vessel.thing("prop_stbd", hs.Propeller).command] = vessel.thing("prop_port", hs.Propeller).command
    return TrimSetup(sim, vessel, pins, ties, vessel.thing("rake_port", hs.Joint).command)


class Solved(NamedTuple):
    problem: TrimProblem
    trim: hs.Trim
    wall_s: float


def solve(craft: TrimSetup, **kwargs: Any) -> Solved:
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


def linearize(craft: TrimSetup, solved: Solved) -> Linear:
    start = time.perf_counter()
    jac = craft.sim.linearize(solved.trim)
    return Linear(solved, jac, time.perf_counter() - start)
