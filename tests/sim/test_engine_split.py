"""The split step of the engine seam (lever H1 of design 2026-12-07-step-time): `start` and
`finish` of the two engines, and `Outputs.flow_step_s` of `advance`.

`start` begins a step and `finish` gives its `EngineStep`. One step at a time can be pending on
an engine. The engines run the reference boat. A reference step of the boat costs about 0.5 s,
so each test makes one or two steps (ruling P3). The tests that run the GPU engine have the
marker `gpu`: with no CUDA device they fail, they do not skip (decision 13)."""

import dataclasses
from functools import cache
from types import SimpleNamespace
from typing import Any, Literal

import numpy as np
import pytest
import warp as wp
from trim_craft import Solved, TrimSetup

import hydrosandbox as hs
import hydrosandbox.sim.advance as advance_module
import hydrosandbox.solver.device.step as step_module
from hydrosandbox.sim.engines import EngineStep

SPEED_MS = 6.0
ANGLE_RAD = 0.01

ENGINES = [
    pytest.param("reference", id="reference"),
    pytest.param("warp", id="warp", marks=pytest.mark.gpu),
]


@cache
def _boat(engine: Literal["reference", "warp"]) -> tuple[Any, hs.Signal]:
    """The engine of the reference boat on `engine`, and the signal of the rake angle."""
    vessel = hs.reference_boat()
    plan = hs.Solve(dt_s=0.005, reference_speed_ms=SPEED_MS, speed_range_ms=(4.0, 10.0))
    sim = hs.build(vessel, hs.mesh(vessel, plan), dataclasses.replace(plan, engine=engine))
    return sim._engine, vessel.thing("rake", hs.Joint).angle  # pyright: ignore[reportPrivateUsage]


def _engine(name: str, request: pytest.FixtureRequest) -> tuple[Any, hs.Signal]:
    if name == "warp":
        request.getfixturevalue("gpu")
    return _boat("warp" if name == "warp" else "reference")


def _nu(sway: float = 0.0) -> np.ndarray:
    return np.array([SPEED_MS, sway, 0.0, 0.0, 0.0, 0.0])


def _bytes(step: EngineStep) -> tuple[Any, ...]:
    """The bytes of each array of `step`, and its health."""
    def raw(values: Any) -> bytes | None:
        return None if values is None else np.ascontiguousarray(values, np.float64).tobytes()

    return (raw(step.part_wrench), raw(step.strip_force_n), raw(step.strip_moment_nm),
            raw(step.strip_drag_moment_nm), raw(step.flap_moment_nm), step.health)


@pytest.mark.parametrize("name", ENGINES)
def test_split_step_gives_the_values_of_step(name: str, request: pytest.FixtureRequest) -> None:
    """`finish(start(...))` on a state and `step` on its twin give the same bits, two steps."""
    engine, rake = _engine(name, request)
    one = engine.new_state()
    two = engine.copy_state(one)
    angles = {rake: ANGLE_RAD}
    for _ in range(2):
        whole = engine.step(one, _nu(), angles)
        split = engine.finish(engine.start(two, _nu(), angles))
        assert whole.part_wrench is not None
        assert _bytes(split) == _bytes(whole)


@pytest.mark.parametrize("name", ENGINES)
def test_a_second_start_before_finish_raises(name: str, request: pytest.FixtureRequest) -> None:
    engine, rake = _engine(name, request)
    owner = type(engine).__name__
    state = engine.new_state()
    pending = engine.start(state, _nu(), {rake: ANGLE_RAD})
    with pytest.raises(RuntimeError, match=rf"{owner}\.start: a step is pending"):
        engine.start(engine.new_state(), _nu(), {rake: ANGLE_RAD})
    # The first step is still pending and gives its values.
    assert engine.finish(pending).part_wrench is not None


@pytest.mark.parametrize("name", ENGINES)
def test_finish_with_no_start_raises(name: str, request: pytest.FixtureRequest) -> None:
    engine, rake = _engine(name, request)
    owner = type(engine).__name__
    pending = engine.start(engine.new_state(), _nu(), {rake: ANGLE_RAD})
    engine.finish(pending)
    with pytest.raises(RuntimeError, match=rf"{owner}\.finish: .*not pending"):
        engine.finish(pending)


@pytest.mark.parametrize("name", ENGINES)
def test_a_step_that_is_not_finite_makes_no_launch_and_the_next_step_works(
    name: str, request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Review Focus 4: a `nu` that is not finite writes no input and makes no launch; `finish`
    gives the fault line and no wrench; the next finite step is that of a state with no fault."""
    engine, rake = _engine(name, request)
    angles = {rake: ANGLE_RAD}
    calls: list[str] = []
    launch, write = wp.capture_launch, step_module.write_inputs

    def counted_launch(*args: Any, **kwargs: Any) -> Any:
        calls.append("launch")
        return launch(*args, **kwargs)

    def counted_write(*args: Any, **kwargs: Any) -> Any:
        calls.append("write")
        return write(*args, **kwargs)

    monkeypatch.setattr(wp, "capture_launch", counted_launch)
    monkeypatch.setattr(step_module, "write_inputs", counted_write)
    state = engine.new_state()
    pending = engine.start(state, _nu(np.nan), angles)
    assert calls == []
    bad = engine.finish(pending)
    assert bad.part_wrench is None and bad.strip_force_n is None
    assert bad.health[-1] == "fault, not a number in nu"
    after = engine.finish(engine.start(state, _nu(), angles))
    if name == "warp":
        assert calls == ["write", "launch"]
    assert _bytes(after) == _bytes(engine.step(engine.new_state(), _nu(), angles))


class _Clocked:
    """The seam of an engine whose `start` and `finish` move the clock of `advance` by 1 s and
    by 10 s. The work between them moves it by 100 s (`body.mass_matrix_of`)."""

    def __init__(self, engine: Any, clock: list[float]) -> None:
        self._engine, self._clock = engine, clock

    def start(self, state: Any, nu: Any, angles: Any) -> Any:
        self._clock[0] += 1.0
        return self._engine.start(state, nu, angles)

    def finish(self, pending: Any) -> EngineStep:
        self._clock[0] += 10.0
        return self._engine.finish(pending)  # type: ignore[no-any-return]


@pytest.mark.gpu
def test_flow_step_s_is_start_plus_finish(
    boat: TrimSetup, boat_solved: Solved, monkeypatch: pytest.MonkeyPatch
) -> None:
    """`Outputs.flow_step_s` is the time of `start` plus the time of `finish`: the host work
    between them is not in it."""
    sim, trim = boat.sim, boat_solved.trim
    state = sim.state(trim)
    clock = [0.0]
    context = state._context  # pyright: ignore[reportPrivateUsage]
    state._context = dataclasses.replace(  # pyright: ignore[reportPrivateUsage]
        context, engine=_Clocked(context.engine, clock))
    mass_matrix_of = advance_module.body.mass_matrix_of

    def slow_mass(*args: Any, **kwargs: Any) -> Any:
        clock[0] += 100.0
        return mass_matrix_of(*args, **kwargs)

    monkeypatch.setattr(advance_module, "time", SimpleNamespace(perf_counter=lambda: clock[0]))
    monkeypatch.setattr(advance_module.body, "mass_matrix_of", slow_mass)
    out = sim.advance(state, sim.command(trim), outside=sim.thrust_of(trim))
    assert out.stepped
    assert out.flow_step_s == 11.0
