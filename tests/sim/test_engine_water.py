"""The water of a step at the engine seam (design 19.45): `start` and `step` of the two engines
take one required value `Water` (`Calm`, `GustStep` or `SeaStep`, `sim.water`).

The engines run the reference boat, made as `_boat` of `tests/sim/test_engine_split.py` makes it
(made again here: a test module does not import the helpers of another), with `free_surface` as
a parameter. The tests check equal bits of two call paths of one engine (a loop of steps through
the seam against the march of `prescribed`), not the physics. The tests that run the GPU engine
have the marker `gpu`: with no CUDA device they fail, they do not skip (decision 13)."""

import dataclasses
from functools import cache
from typing import Any, Literal

import numpy as np
import pytest

import hydrosandbox as hs
from hydrosandbox.sea.frame import SeaFrame
from hydrosandbox.sim.engines import Engine, ReferenceEngine, WarpEngine
from hydrosandbox.sim.water import Calm, GustStep
from hydrosandbox.solver.sea_step import sea_steps
from hydrosandbox.solver.surface import pose_of

SPEED_MS = 6.0
DT_S = 0.005
N = 4
"""The steps of each march (a count, not a physics value)."""

NU = np.array([SPEED_MS, 0.2, 0.0, 0.0, 0.0, 0.0])
"""The body velocities of each step: surge and a small sway, no rate."""

POSE = pose_of(0.4, 0.0, 0.0)
"""The pose of each step with the image: the body origin 0.4 m above calm water, level (the
craft has no heave)."""

GUST = hs.SineGust(amplitude_ms=(0.0, 0.0, 0.1), wavelength_m=2.0, along=(2.0, 0.0, 0.0),
                   phase_rad=0.5)
"""The gust of `tests/sim/test_water.py`."""

SEA = hs.Sea.of(hs.WindSea(0.2, 2.5, from_deg=0.0, frequencies=4, directions=4), seed=2)
"""The sea `SEA` of `tests/sim/test_sea_flight.py`: 16 components."""

ENGINES = [
    pytest.param("reference", id="reference"),
    pytest.param("warp", id="warp", marks=pytest.mark.gpu),
]


@cache
def _boat(engine: Literal["reference", "warp"],
          free_surface: Literal["none", "image"]) -> hs.Simulator:
    """The simulator of the reference boat on `engine` with `free_surface`."""
    vessel = hs.reference_boat()
    plan = hs.Solve(dt_s=DT_S, reference_speed_ms=SPEED_MS, speed_range_ms=(4.0, 10.0),
                    free_surface=free_surface)
    return hs.build(vessel, hs.mesh(vessel, plan), dataclasses.replace(plan, engine=engine))


def _engine(name: str, free_surface: Literal["none", "image"],
            request: pytest.FixtureRequest) -> Any:
    if name == "warp":
        request.getfixturevalue("gpu")
    sim = _boat("warp" if name == "warp" else "reference", free_surface)
    return sim._engine  # pyright: ignore[reportPrivateUsage]


def _nu() -> np.ndarray:
    """`NU` at each of the `N` steps, (N, 6)."""
    return np.tile(NU, (N, 1))


def _shift(nu: np.ndarray) -> np.ndarray:
    """The body origin in the water axes at each step, (N, 3): the trapezoid sum of the body
    velocity, as `Simulator.prescribed` makes it for a gust (no rotation)."""
    return np.concatenate(
        (np.zeros((1, 3)), np.cumsum(0.5 * DT_S * (nu[1:, :3] + nu[:-1, :3]), axis=0)))


@pytest.mark.parametrize("free_surface", ["none", "image"])
@pytest.mark.parametrize("name", ENGINES)
def test_a_gust_at_each_step_gives_the_march_with_that_gust(
        name: str, free_surface: Literal["none", "image"], request: pytest.FixtureRequest
) -> None:
    engine = _engine(name, free_surface, request)
    nu, plane = _nu(), (None if free_surface == "none" else POSE)
    shift = _shift(nu)
    poses = None if plane is None else [plane] * N
    state, still = engine.new_state(), engine.new_state()
    stepped, calm = [], []
    for n in range(N):
        stepped.append(engine.step(state, NU, {}, GustStep(GUST, shift[n], plane)).part_wrench)
        calm.append(engine.step(still, NU, {}, Calm(plane)).part_wrench)
    march = engine.prescribed(nu, [{}] * N, GUST, shift, poses=poses, seas=None)
    assert np.array_equal(np.array(stepped), np.asarray(march.part_wrench))
    assert not np.array_equal(np.array(stepped), np.array(calm))  # the gust acts


@pytest.mark.parametrize("name", ENGINES)
def test_with_no_free_surface_a_sea_step_gives_the_march_with_no_pose(
        name: str, request: pytest.FixtureRequest) -> None:
    # Design 19.45, change 7: the wrapper gives the plane of the sea step as the pose, also with
    # "none"; the march here gets no pose. The frames are those of a straight run at `NU` from
    # the origin: the position is the trapezoid sum of the velocity, no attitude, time n dt.
    engine = _engine(name, "none", request)
    nu = _nu()
    sim = _boat("warp" if name == "warp" else "reference", "none")
    fit = sim._sea_fit  # pyright: ignore[reportPrivateUsage]
    frames = [SeaFrame(position, np.eye(3), n * DT_S)
              for n, position in enumerate(_shift(nu))]
    seas = sea_steps(SEA, frames, fit.points, fit.weights, fit.surface)
    state = engine.new_state()
    stepped = [engine.step(state, NU, {}, seas[n]).part_wrench for n in range(N)]
    march = engine.prescribed(nu, [{}] * N, None, None, poses=None, seas=seas)
    assert np.array_equal(np.array(stepped), np.asarray(march.part_wrench))


@pytest.mark.parametrize("name", ENGINES)
def test_calm_water_with_no_plane_is_refused_with_a_free_surface(
        name: str, request: pytest.FixtureRequest) -> None:
    engine = _engine(name, "image", request)
    with pytest.raises(ValueError, match="needs the pose"):
        engine.step(engine.new_state(), NU, {}, Calm(None))


@pytest.mark.parametrize("name", ENGINES)
def test_a_value_that_is_not_a_water_leaves_no_pending_step(
        name: str, request: pytest.FixtureRequest) -> None:
    engine = _engine(name, "none", request)
    state = engine.new_state()
    with pytest.raises(TypeError, match="Calm"):
        engine.start(state, NU, {}, POSE)  # a bare pose
    assert engine.finish(engine.start(state, NU, {}, Calm(None))).part_wrench is not None


@pytest.mark.gpu
def test_the_two_wrappers_satisfy_the_type_of_the_seam(gpu: Any) -> None:
    reference = _boat("reference", "none")._engine  # pyright: ignore[reportPrivateUsage]
    warp = _boat("warp", "none")._engine  # pyright: ignore[reportPrivateUsage]
    assert isinstance(reference, ReferenceEngine)
    assert isinstance(warp, WarpEngine)
    reference_seam: Engine = reference  # basedpyright checks the two assignments
    warp_seam: Engine = warp
    assert reference_seam is reference and warp_seam is warp
