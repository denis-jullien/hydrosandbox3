"""The engine seam (design 19.32, "The engine"): `new_state`, `step` and `copy_state` of the two
engines, below the simulator.

The reference engine runs a small wing with a flap (a march of the reference boat costs about
0.5 s for each step); the GPU engine runs the reference boat. The test of the prescribed march
also runs the reference boat on the reference engine, in the tier `reference_slow`.

The tests that run the GPU engine have the marker `gpu`: with no CUDA device they fail, they do
not skip (decision 13)."""

import dataclasses
from collections.abc import Mapping
from functools import cache
from typing import Any, Literal, NamedTuple

import numpy as np
import pytest

import hydrosandbox as hs
from hydrosandbox.handles import Signal
from hydrosandbox.sim.engines import EngineStep
from hydrosandbox.sim.water import Calm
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
    # "none": a check of stages 2 and 3 in unbounded water (free-surface design D1).
    plan = hs.Solve(dt_s=0.005, reference_speed_ms=SPEED_MS, speed_range_ms=(4.0, 10.0), free_surface="none")
    sim = hs.build(vessel, hs.mesh(vessel, plan), dataclasses.replace(plan, engine=engine))
    return Case(sim, vessel.thing("rake", hs.Joint).angle, 0.005)


@cache
def _wing() -> Case:
    vessel, plan = rectangular(aspect_ratio=6.0, chord_m=0.1, chordwise=4, spanwise=8,
                               speed_ms=SPEED_MS, flap_chord_ratio=0.3)
    sim = hs.build(vessel, hs.mesh(vessel, plan), dataclasses.replace(plan, engine="reference"))
    return Case(sim, vessel.thing("flap", hs.Flap).angle, plan.dt_s)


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


def _run(case: Case, steps: int, state: Any = None, surge: float = SPEED_MS,
         strips: list[bytes] | None = None) -> tuple[Any, list[bytes]]:
    """`steps` seam steps from `state` (None: a new state); the bytes of each wrench. The bytes
    of the strip forces of each step go to `strips` when it is given."""
    engine = _engine(case)
    state = engine.new_state() if state is None else state
    angles: Mapping[Signal, float] = {case.angle: ANGLE_RAD}
    out: list[bytes] = []
    for _ in range(steps):
        step = engine.step(state, _nu(surge), angles, Calm(None))
        assert isinstance(step, EngineStep) and step.part_wrench is not None
        out.append(step.part_wrench.tobytes())
        if strips is not None:
            assert step.strip_force_n is not None
            strips.append(np.ascontiguousarray(step.strip_force_n, dtype=np.float64).tobytes())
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


def _prescribed_strip_bytes(case: Case, steps: int) -> list[bytes]:
    """The bytes of the strip forces (S, 3) of each step of the prescribed march, in the order of
    the lattice."""
    run = case.sim.prescribed(hs.Prescribed(
        {hs.flight.surge: SPEED_MS}, {case.angle: ANGLE_RAD}, duration_s=(steps - 1) * case.dt_s
    ))
    loads = run._part_loads  # pyright: ignore[reportPrivateUsage]
    lay = case.sim.layout
    out = []
    for n in range(steps):
        whole = np.zeros((len(lay.strip_part), 3))
        for index, name in enumerate(lay.part_names):
            whole[lay.strip_part == index] = loads[name].strip_force_n[n]
        out.append(whole.tobytes())
    return out


@pytest.mark.parametrize("name", ENGINES)
def test_the_seam_gives_the_strip_forces(name: str, request: pytest.FixtureRequest) -> None:
    if "warp" in name:
        request.getfixturevalue("gpu")
    case = _case(name)
    strips: list[bytes] = []
    _run(case, 10, strips=strips)
    assert len(strips) == 10 and strips[0] != strips[9]
    assert strips == _prescribed_strip_bytes(case, 10)


@pytest.mark.reference_slow
def test_the_seam_gives_the_strip_forces_of_the_reference_boat() -> None:
    case = _boat("reference")
    strips: list[bytes] = []
    _run(case, 10, strips=strips)
    assert strips == _prescribed_strip_bytes(case, 10)


@pytest.mark.parametrize("name", ENGINES)
def test_a_step_with_a_fault_gives_no_strip_forces(name: str, request: pytest.FixtureRequest
                                                   ) -> None:
    if "warp" in name:
        request.getfixturevalue("gpu")
    case = _case(name)
    state, _ = _run(case, 3)
    bad = _engine(case).step(state, np.array([SPEED_MS, np.nan, 0.0, 0.0, 0.0, 0.0]),
                             {case.angle: ANGLE_RAD}, Calm(None))
    assert bad.part_wrench is None and bad.strip_force_n is None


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
                      {case.angle: ANGLE_RAD}, Calm(None))
    assert bad.part_wrench is None
    assert [line.text for line in bad.health_lines if line.kind.fault] == [
        "fault, not a number in nu"]
    _, after = _run(case, 1, state)
    _, whole = _run(case, 4)
    assert after[0] == whole[3]


@pytest.mark.parametrize("name", ENGINES)
def test_a_copy_of_the_flow_is_read_after_the_next_step(name: str, request: pytest.FixtureRequest
                                                        ) -> None:
    if "warp" in name:
        request.getfixturevalue("gpu")
    case = _case(name)
    engine = _engine(case)
    lay = case.sim.layout
    strips, rings = len(lay.te_ring), len(lay.ring_part)
    empty = engine.start_fields(engine.new_state())()
    assert empty.wake_corners.shape == (0, strips, 4, 3) and empty.wake_gamma.shape == (0, strips)
    state, _ = _run(case, 10)
    want = engine.start_fields(engine.copy_state(state))()
    read = engine.start_fields(state)
    _run(case, 1, state, surge=SPEED_MS + 1.0)
    got = read()
    for value, expected in zip(got, want, strict=True):
        assert np.array_equal(value, expected) and not value.flags.writeable
    rows = len(got.wake_gamma)
    assert got.corners.shape == (rings, 4, 3) and got.gamma.shape == (rings,) and rows > 5
    # the newest row has the circulation that the trailing edge had one step before; a ring has a
    # side in common with the ring of the next strip of its part, and one with that of the next row
    before, _ = _run(case, 9)
    assert np.array_equal(got.wake_gamma[0], engine.start_fields(before)().gamma[lay.te_ring])
    same = np.flatnonzero(np.diff(lay.strip_part) == 0)
    corners = got.wake_corners
    for left, right in ((1, 0), (2, 3)):
        assert corners[:, same, left] == pytest.approx(corners[:, same + 1, right], abs=1e-5)
    for back, front in ((3, 0), (2, 1)):
        assert corners[:-1, :, back] == pytest.approx(corners[1:, :, front], abs=1e-5)


@pytest.mark.gpu
def test_only_the_newest_copy_of_the_flow_can_be_read(gpu: object) -> None:
    case = _case("warp")
    engine = _engine(case)
    state, _ = _run(case, 3)
    before = engine.start_fields(state)
    engine.start_fields(state)
    with pytest.raises(RuntimeError, match="a later copy"):
        before()
