"""The engine seam (design 19.32, "The engine"): `new_state`, `step` and `copy_state` of the two
engines, below the simulator.

The reference engine runs a small wing with a flap (a march of the reference boat costs about
0.5 s for each step); the GPU engine runs the reference boat. The test of the prescribed march
also runs the reference boat on the reference engine, in the tier `reference_slow`.

The tests that run the GPU engine have the marker `gpu`: with no CUDA device they fail, they do
not skip (decision 13)."""

from collections.abc import Mapping
from functools import cache
from typing import Any, Literal, NamedTuple

import numpy as np
import pytest

import hydrosandbox as hs
from hydrosandbox.handles import Signal
from hydrosandbox.sim.engines import EngineStep
from hydrosandbox.validation.wings import rectangular

SPEED_MS = 6.0
ANGLE_RAD = 0.01
STEPS = 30


class Case(NamedTuple):
    sim: hs.Simulator
    angle: Signal
    dt_s: float


@cache
def _boat(engine: Literal["reference", "warp"]) -> Case:
    vessel = hs.reference_boat()
    plan = hs.MeshPlan.for_vessel(vessel, dt_s=0.005, reference_speed_ms=SPEED_MS,
                                  speed_range_ms=(4.0, 10.0))
    sim = hs.build(vessel, hs.mesh(vessel, plan), hs.Config(dt_s=0.005), engine=engine)
    return Case(sim, vessel.parts.rake.angle, 0.005)


@cache
def _wing() -> Case:
    vessel, plan = rectangular(aspect_ratio=6.0, chord_m=0.1, chordwise=4, spanwise=8,
                               speed_ms=SPEED_MS, flap_chord_ratio=0.3)
    sim = hs.build(vessel, hs.mesh(vessel, plan), hs.Config(dt_s=plan.dt_s), engine="reference")
    return Case(sim, vessel.parts.flap.angle, plan.dt_s)


def _case(name: str) -> Case:
    if name == "wing":
        return _wing()
    return _boat("warp")


ENGINES = [
    pytest.param("wing", id="reference-wing"),
    pytest.param("warp", id="warp-boat", marks=pytest.mark.gpu),
]


def _engine(case: Case) -> Any:
    return case.sim._engine  # pyright: ignore[reportPrivateUsage]


def _nu(surge: float = SPEED_MS) -> np.ndarray:
    return np.array([surge, 0.0, 0.0, 0.0, 0.0, 0.0])


def _run(case: Case, steps: int, state: Any = None, surge: float = SPEED_MS
         ) -> tuple[Any, list[bytes]]:
    """`steps` seam steps from `state` (None: a new state); the bytes of each wrench."""
    engine = _engine(case)
    state = engine.new_state() if state is None else state
    angles: Mapping[Signal, float] = {case.angle: ANGLE_RAD}
    out: list[bytes] = []
    for _ in range(steps):
        step = engine.step(state, _nu(surge), angles)
        assert isinstance(step, EngineStep) and step.part_wrench is not None
        out.append(step.part_wrench.tobytes())
    return state, out


def _prescribed_bytes(case: Case) -> list[bytes]:
    """The bytes of the part wrenches (parts, 6) of each step of the prescribed march."""
    run = case.sim.prescribed(hs.Prescribed(
        {hs.flight.surge: SPEED_MS}, {case.angle: ANGLE_RAD}, duration_s=(STEPS - 1) * case.dt_s
    ))
    assert run.time_s is not None and len(run.time_s) == STEPS
    loads = run._part_loads  # pyright: ignore[reportPrivateUsage]
    wrench = np.stack([loads[name].wrench_body for name in case.sim.layout.part_names], axis=1)
    return [np.ascontiguousarray(row, dtype=np.float64).tobytes() for row in wrench]


@pytest.mark.parametrize("name", ENGINES)
def test_seam_steps_equal_the_prescribed_march(name: str, request: pytest.FixtureRequest) -> None:
    if "warp" in name:
        request.getfixturevalue("gpu")
    case = _case(name)
    _, steps = _run(case, STEPS)
    assert steps == _prescribed_bytes(case)


@pytest.mark.reference_slow
def test_seam_steps_equal_the_prescribed_march_of_the_reference_boat() -> None:
    case = _boat("reference")
    _, steps = _run(case, STEPS)
    assert steps == _prescribed_bytes(case)


@pytest.mark.parametrize("name", ENGINES)
def test_a_copy_goes_on_alone(name: str, request: pytest.FixtureRequest) -> None:
    if "warp" in name:
        request.getfixturevalue("gpu")
    case = _case(name)
    engine = _engine(case)
    state, _ = _run(case, 10)
    copy = engine.copy_state(state)
    _run(case, 5, copy, surge=SPEED_MS + 1.0)
    _, after = _run(case, 1, state)
    _, whole = _run(case, 11)
    assert after[0] == whole[10]


@pytest.mark.parametrize("name", ENGINES)
def test_a_step_that_is_not_finite_gives_no_wrench(name: str, request: pytest.FixtureRequest
                                                   ) -> None:
    if "warp" in name:
        request.getfixturevalue("gpu")
    case = _case(name)
    engine = _engine(case)
    state, _ = _run(case, 3)
    bad = engine.step(state, np.array([SPEED_MS, np.nan, 0.0, 0.0, 0.0, 0.0]),
                      {case.angle: ANGLE_RAD})
    assert bad.part_wrench is None
    assert bad.health[-1] == "fault, not a number in nu"
    _, after = _run(case, 1, state)
    _, whole = _run(case, 4)
    assert after[0] == whole[3]
