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

from built_crafts import typed_project, typed_tables
from flight_craft import with_parts

import hydrosandbox as hs
from hydrosandbox.health import HealthLine, Kind
from hydrosandbox.sim.engines import EngineStep, PendingStep
from hydrosandbox.sim.trim import TrimProblem
from hydrosandbox.sim.water import Water

ROOT = Path(__file__).parents[1]
SPEED_MS = 6.0
TEST_FAULT = Kind("a_test_engine_fault", fault=True)
"""The kind of the fault line of the engine fake of the tests (`Fault`)."""


class TrimSetup(NamedTuple):
    sim: hs.Simulator
    craft: Any
    pins: dict[hs.Handle, float]
    ties: dict[hs.Control, hs.Control]
    rake: hs.Control


def boat_solve(transition: Literal["tripped", "free"] | None = None, **fields: Any) -> hs.Solve:
    """The solve of the boat: dt 5 ms, `SPEED_MS`, range 4 to 10 m/s, the counts of the rule,
    `free_surface` "none" unless `fields` gives it, the other `fields` of `hs.Solve`; with
    `transition`, the tables of the boat
    (`tests/data/tables/boat`) in that setting, else no tables. `lift` is "factors" (part A)
    unless `fields` gives it: the pins of the tests and the records have that lift."""
    if transition is not None:
        fields = {**fields, "tables": hs.read_section_tables(TABLES / "boat"),
                  "transition": transition}
    # "none": a check of stages 2 and 3 in unbounded water (free-surface design D1).
    fields = {"free_surface": "none", "lift": "factors", **fields}
    return hs.Solve(dt_s=0.005, reference_speed_ms=SPEED_MS, speed_range_ms=(4.0, 10.0), **fields)


def coarse_boat_solve(free_surface: Literal["none", "image", "wave"]) -> hs.Solve:
    """A coarse solve of the boat with `free_surface` (stage 5 plan, tasks 3 and 6), so that a
    reference trim costs about 5 s and a Warp trim with `linearize` about 1.5 s: two chordwise
    rings and four strips on each part, `dt_s` 0.015 s, a wake of 2 m, no free wake and a wide
    step-ratio gate. The tests that use it check the plumbing of the pose, not the physics of
    the image: no band is checked on its values."""
    one = hs.PartMesh(chordwise=2, least_strips=4, max_ring_aspect=20.0)
    parts: dict[str, hs.PartMesh] = dict.fromkeys(
        ("front_foil", "front_strut", "elevator", "rudder"), one)
    return hs.Solve(dt_s=0.015, reference_speed_ms=SPEED_MS, speed_range_ms=(5.0, 7.0),
                    parts=parts, wake_length_m=2.0, free_wake_m=None,
                    step_ratio_limits=(0.2, 5.0), free_surface=free_surface)


def boat_craft(
    craft: Any = None,
    engine: Literal["warp", "reference"] = "warp",
    settings: hs.Solve | None = None,
) -> TrimSetup:
    """The reference boat (or `craft`) with `settings` (None: `boat_solve()`) on `engine`."""
    if craft is None:
        craft = hs.reference_boat()
    solve = boat_solve() if settings is None else settings
    sim = hs.build(craft, hs.mesh(craft, solve), dataclasses.replace(solve, engine=engine))
    pins = {
        hs.flight.speed: SPEED_MS,
        craft.thing("flap_port", hs.Flap).command: 0.0,
        craft.thing("flap_stbd", hs.Flap).command: 0.0,
        craft.thing("yaw", hs.Joint).command: 0.0,
    }
    return TrimSetup(sim, craft, pins, {}, craft.thing("rake", hs.Joint).command)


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
    craft: Any = None,
) -> TrimSetup:
    """The propelled boat (or `craft`) with the pins of `boat_craft` (none on the propeller) and,
    with `viscous`, the tables of `tests/data/tables/boat` in the setting `transition`."""
    return boat_craft(
        propelled_boat() if craft is None else craft,
        engine,
        boat_solve(transition if viscous else None),
    )


def without_open_water(craft: Any) -> Any:
    """`craft` with no `OpenWater` record on its propellers (the MiniPOC of stage 2)."""
    changed = {part.name: dataclasses.replace(part, open_water=None)
               for part in craft.parts if isinstance(part, hs.Propeller)}
    return with_parts(craft, **changed)  # pyright: ignore[reportArgumentType]  # part names


def minipoc_craft(
    engine: Literal["warp", "reference"] = "warp",
    transition: Literal["tripped", "free"] | None = None,
    open_water: bool = True,
) -> TrimSetup:
    """The frozen typed MiniPOC (`built_crafts.typed_project`). Its two propellers have their
    open-water record, so the trim has three rows; the unknowns are the pitch, `rake_port` and
    `prop_port` (`prop_stbd` is tied to it).

    With `transition` None (the default) the solve has no section tables: the thrust balances
    the induced drag only. With `"tripped"` or `"free"` it has the tables of the craft
    (`built_crafts.typed_tables`) in that setting. With `open_water` False the
    propellers have no record (`without_open_water`): the trim has two rows and no shaft tie."""
    project = typed_project("minipoc")
    craft, solve = project.craft, project.solve
    if not open_water:
        craft = without_open_water(craft)
    mesh = hs.mesh(craft, solve)
    viscous = ({} if transition is None
               else {"tables": typed_tables("minipoc"), "transition": transition})
    sim = hs.build(craft, mesh, dataclasses.replace(solve, engine=engine, **viscous))
    pins = {
        hs.flight.speed: solve.reference_speed_ms,
        craft.thing("flap_port", hs.Flap).command: 0.0,
        craft.thing("yaw_port", hs.Joint).command: 0.0,
    }
    ties = {
        craft.thing("flap_stbd", hs.Flap).command: craft.thing("flap_port", hs.Flap).command,
        craft.thing("yaw_stbd", hs.Joint).command: craft.thing("yaw_port", hs.Joint).command,
        craft.thing("rake_stbd", hs.Joint).command: craft.thing("rake_port", hs.Joint).command,
    }
    if open_water:
        ties[craft.thing("prop_stbd", hs.Propeller).command] = craft.thing("prop_port", hs.Propeller).command
    return TrimSetup(sim, craft, pins, ties, craft.thing("rake_port", hs.Joint).command)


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
    """The seam of an engine, with a fault (no wrench) at its step number `at`: that `start`
    does not start a step of the engine, and its `finish` gives the fault with the health lines
    `lines` (None: one line of `TEST_FAULT`). The host form of a state (`host_state`,
    `state_from_host`: a kept trim) is that of the engine."""

    def __init__(self, engine: Any, at: int, lines: tuple[HealthLine, ...] | None = None) -> None:
        self._engine, self._at, self._count = engine, at, 0
        self._lines = ((TEST_FAULT.line("the engine had a fault: a test line"),)
                       if lines is None else lines)
        self._fault: PendingStep | None = None

    def new_state(self) -> Any:
        return self._engine.new_state()

    def copy_state(self, state: Any) -> Any:
        return self._engine.copy_state(state)

    def host_state(self, state: Any) -> Any:
        return self._engine.host_state(state)

    def state_from_host(self, arrays: Any, record: Any) -> Any:
        return self._engine.state_from_host(arrays, record)

    def start(self, state: Any, nu: Any, angles: Mapping[Any, float], water: Water, *,
              air: Any = None) -> PendingStep:
        self._count += 1
        if self._count == self._at:
            self._fault = PendingStep(EngineStep(None, None, self._lines, None))
            return self._fault
        return self._engine.start(state, nu, angles, water, air=air)  # type: ignore[no-any-return]

    def finish(self, pending: PendingStep) -> EngineStep:
        if pending is self._fault:
            self._fault = None
            made: EngineStep = pending.value
            return made
        return self._engine.finish(pending)  # type: ignore[no-any-return]

    def step(self, state: Any, nu: Any, angles: Mapping[Any, float], water: Water
             ) -> EngineStep:
        return self.finish(self.start(state, nu, angles, water))


class Counting:
    """The seam of an engine that counts the steps that the engine makes. The host form of a
    state (`host_state`, `state_from_host`: a kept trim) is that of the engine."""

    def __init__(self, engine: Any) -> None:
        self._engine, self.steps = engine, 0

    def new_state(self) -> Any:
        return self._engine.new_state()

    def copy_state(self, state: Any) -> Any:
        return self._engine.copy_state(state)

    def host_state(self, state: Any) -> Any:
        return self._engine.host_state(state)

    def state_from_host(self, arrays: Any, record: Any) -> Any:
        return self._engine.state_from_host(arrays, record)

    def step(self, state: Any, nu: Any, angles: Mapping[Any, float], water: Water
             ) -> EngineStep:
        self.steps += 1
        return self._engine.step(state, nu, angles, water)  # type: ignore[no-any-return]


class Linear(NamedTuple):
    """A solved trim, its `Jacobian` and the wall time of `linearize` in s."""

    solved: Solved
    jac: hs.Jacobian
    wall_s: float


def linearize(craft: TrimSetup, solved: Solved) -> Linear:
    start = time.perf_counter()
    jac = craft.sim.linearize(solved.trim)
    return Linear(solved, jac, time.perf_counter() - start)
