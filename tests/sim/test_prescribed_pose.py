"""The pose of a `Prescribed` case (free-surface design 6; stage 5 plan task 6, rulings P5 and
P7): the start pose of the case, then the pose of each step from the velocity laws with the one
update of the free flight (`body.pose_step`).

The tests run the coarse boat of `trim_craft.coarse_boat_solve` (the plumbing of the pose, not
the physics of the image). The heights put the foils of the boat under calm water and the struts
through it (the cut lays them out over their wetted span).
"""

import dataclasses
import math
from typing import Any, Literal

import numpy as np
import pytest
from trim_craft import TrimSetup, boat_craft, coarse_boat_solve

import hydrosandbox as hs
from hydrosandbox.health import START_STATE_WORDS, texts
from hydrosandbox.sim import body
from hydrosandbox.sim.simulator import POSE_NO_EFFECT
from hydrosandbox.solver.surface import Pose, pose_from

HEIGHT_M, ROLL, PITCH = 0.30, 0.02, 0.04
"""The start pose of the cases: the front foil about 0.15 m deep."""

DT_S = 0.015
"""The time step of `coarse_boat_solve`."""


@pytest.fixture(scope="module")
def image() -> TrimSetup:
    return boat_craft(engine="reference", settings=coarse_boat_solve("image"))


@pytest.fixture(scope="module")
def unbounded() -> TrimSetup:
    return boat_craft(engine="reference", settings=coarse_boat_solve("none"))


class _Spy:
    """The engine seam with a `prescribed` that keeps its arguments and passes the call on."""

    def __init__(self, engine: Any) -> None:
        self._engine, self.calls = engine, []

    def __getattr__(self, name: str) -> Any:
        return getattr(self._engine, name)

    def prescribed(self, nu: Any, angles: Any, gust: Any, shift: Any, *, poses: Any,
                   seas: Any) -> Any:
        self.calls.append({"nu": nu, "shift": shift, "poses": poses, "seas": seas})
        return self._engine.prescribed(nu, angles, gust, shift, poses=poses, seas=seas)


def _spied(boat: TrimSetup, monkeypatch: pytest.MonkeyPatch) -> _Spy:
    spy = _Spy(boat.sim._engine)  # pyright: ignore[reportPrivateUsage]
    monkeypatch.setattr(boat.sim, "_engine", spy)
    return spy


def _pose() -> dict[hs.Quantity, float]:
    return {hs.flight.height: HEIGHT_M, hs.flight.roll: ROLL, hs.flight.pitch: PITCH}


def _same(made: Pose, expected: Pose) -> bool:
    return made.z0_m == expected.z0_m and np.array_equal(made.down, expected.down)


# 1. The one pose update


def test_pose_step_is_the_update_of_the_free_flight() -> None:
    """`pose_step`: the attitude of `attitude_step` at the rates, then the position moved by
    `dt` times the body velocity turned to NED with the new attitude (semi-implicit, as the
    free flight). At no rotation the height changes by `dt` times the earth vertical velocity."""
    q = body.quaternion(ROLL, PITCH)
    position = np.array([0.1, -0.2, -HEIGHT_M])
    nu = np.array([6.0, 0.3, 0.2, 0.1, -0.4, 0.05])
    q_new, position_new = body.pose_step(q, position, nu, DT_S)
    assert np.array_equal(q_new, body.attitude_step(q, nu[3:], DT_S))
    assert np.allclose(position_new, position + DT_S * body.rotation(q_new) @ nu[:3],
                       rtol=0.0, atol=1e-15)
    still = np.array([6.0, 0.0, 0.2, 0.0, 0.0, 0.0])
    q_same, moved = body.pose_step(q, position, still, DT_S)
    assert np.allclose(q_same, q, rtol=0.0, atol=1e-15)
    w_e = float(pose_from(position, q).down @ still[:3])
    assert moved[2] - position[2] == pytest.approx(DT_S * w_e, rel=1e-12)


# 2. The pose of a Prescribed case


def test_prescribed_pose_follows_the_velocity_laws(image: TrimSetup,
                                                   monkeypatch: pytest.MonkeyPatch) -> None:
    """Heave law 0.2 sin(2 t), a pitch-rate law: the pose of each step is the start pose moved
    by `pose_step` at the body velocities of each step after the first (the free flight: the
    flow step of step n runs at the pose before the update to step n + 1)."""
    spy = _spied(image, monkeypatch)
    motion = {hs.flight.surge: 6.0,
              hs.flight.heave: hs.Sine(0.0, 0.2, 1.0 / math.pi),
              hs.flight.pitch_rate: hs.Sine(0.0, 0.3, 2.0)}
    result = image.sim.prescribed(hs.Prescribed(motion, duration_s=0.09, pose=_pose()))
    assert np.all(np.isfinite(result.total_wrench_body))
    (call,) = spy.calls
    nu, poses = call["nu"], call["poses"]
    time_s = np.arange(len(nu)) * DT_S
    assert np.allclose(nu[:, 2], 0.2 * np.sin(2.0 * time_s), rtol=0.0, atol=1e-15)
    q, position = body.quaternion(ROLL, PITCH), np.array([0.0, 0.0, -HEIGHT_M])
    expected = [pose_from(position, q)]
    for n in range(1, len(nu)):
        q, position = body.pose_step(q, position, nu[n], DT_S)
        expected.append(pose_from(position, q))
    assert len(poses) == len(nu) == 7
    assert all(_same(made, want) for made, want in zip(poses, expected, strict=True))
    assert poses[0].z0_m == -HEIGHT_M
    assert np.allclose(poses[0].down, [-math.sin(PITCH), math.cos(PITCH) * math.sin(ROLL),
                                       math.cos(PITCH) * math.cos(ROLL)], rtol=0.0, atol=1e-15)
    assert not _same(poses[-1], poses[0])  # the laws move the pose


def test_prescribed_with_gust_keeps_the_no_rotation_rule(image: TrimSetup,
                                                         monkeypatch: pytest.MonkeyPatch) -> None:
    """A gust still needs a motion with no rotation, with a pose too. With no rotation the water
    axes of the gust are the body axes at t = 0: the shift of the body origin does not read the
    pose (a trapezoid sum of the body velocity), while the pose moves by `pose_step`."""
    gust = hs.SineGust(amplitude_ms=(0.0, 0.0, -0.1), wavelength_m=2.0)
    with pytest.raises(hs.InvalidDefinition, match="no rotation"):
        hs.Prescribed({hs.flight.surge: 6.0, hs.flight.pitch_rate: 0.1}, duration_s=0.03,
                      gust=gust, pose=_pose())
    spy = _spied(image, monkeypatch)
    motion = {hs.flight.surge: 6.0, hs.flight.heave: 0.1}
    result = image.sim.prescribed(hs.Prescribed(motion, duration_s=0.045, gust=gust,
                                                pose=_pose()))
    assert np.all(np.isfinite(result.total_wrench_body))
    (call,) = spy.calls
    steps = np.arange(len(call["nu"]))[:, None]
    assert np.allclose(call["shift"], steps * DT_S * np.array([6.0, 0.0, 0.1]), rtol=0.0,
                       atol=1e-15)
    w_e = float(call["poses"][0].down @ np.array([6.0, 0.0, 0.1]))
    assert call["poses"][-1].z0_m == pytest.approx(-HEIGHT_M + 3 * DT_S * w_e, rel=1e-12)


def test_prescribed_with_a_free_surface_needs_the_height(image: TrimSetup) -> None:
    for pose in (None, {hs.flight.pitch: PITCH}):
        with pytest.raises(hs.InvalidDefinition, match="flight.height") as error:
            image.sim.prescribed(hs.Prescribed({hs.flight.surge: 6.0}, duration_s=0.03, pose=pose))
        assert error.value.data["field"] == "pose"


def test_prescribed_pose_with_none_has_no_effect_and_says_so(unbounded: TrimSetup) -> None:
    motion = {hs.flight.surge: 6.0, hs.flight.heave: 0.2}
    plain = unbounded.sim.prescribed(hs.Prescribed(motion, duration_s=0.045))
    posed = unbounded.sim.prescribed(hs.Prescribed(motion, duration_s=0.045, pose=_pose()))
    assert np.array_equal(plain.total_wrench_body, posed.total_wrench_body)
    assert POSE_NO_EFFECT in posed.health and POSE_NO_EFFECT not in plain.health


def test_a_prescribed_pose_is_in_the_document_and_the_identity() -> None:
    motion = {hs.flight.surge: 6.0}
    posed = hs.Prescribed(motion, duration_s=0.1,
                          pose={hs.flight.pitch: PITCH, hs.flight.height: HEIGHT_M})
    assert [key for key, _ in posed.pose] == [hs.flight.height, hs.flight.pitch]  # stored order
    again = hs.from_document(hs.to_document(posed))
    assert again == posed
    plain = hs.to_document(hs.Prescribed(motion, duration_s=0.1))
    assert "pose" not in plain  # a case with no pose keeps the document of before
    assert hs.identity(plain) != hs.identity(hs.to_document(posed))
    with pytest.raises(hs.InvalidDefinition, match="pose=") as error:
        hs.Prescribed({hs.flight.surge: 6.0, hs.flight.height: 0.3}, duration_s=0.1)
    assert error.value.data["keys"] == ["height"]
    with pytest.raises(hs.LooksLikeDegrees):
        hs.Prescribed(motion, duration_s=0.1, pose={hs.flight.height: 0.3, hs.flight.roll: 3.0})


def test_prescribed_wave_seeds_gamma_from_the_steady_solve(monkeypatch: pytest.MonkeyPatch
                                                           ) -> None:
    """Plan ruling P7: a Prescribed march with `"wave"` starts from a flow state whose
    circulation is that of the steady solve at the start pose and the first body velocities (the
    wave part of step 1 reads it, design 5.5); the wake starts from rest. The march of the
    reference engine gets that state (`state=`)."""
    from hydrosandbox.sim import engines

    boat = boat_craft(engine="reference", settings=coarse_boat_solve("wave"))
    started: list[Any] = []
    march = engines.march

    def spy(*args: Any, **kwargs: Any) -> Any:
        given = kwargs.get("state")  # a snapshot: `march` writes the state in place
        started.append(None if given is None else given.copy())
        return march(*args, **kwargs)

    monkeypatch.setattr(engines, "march", spy)
    level = {hs.flight.surge: 6.0 * math.cos(PITCH), hs.flight.heave: 6.0 * math.sin(PITCH)}
    pose = {hs.flight.height: HEIGHT_M, hs.flight.pitch: PITCH}
    boat.sim.prescribed(hs.Prescribed(level, duration_s=0.03, pose=pose))
    steady = boat.sim.captive(hs.Captive(level, pose=pose))
    (state,) = started
    assert state is not None and state.steps_done == 0
    assert np.allclose(state.gamma, steady.fields.gamma, rtol=0.0, atol=1e-12)


def test_the_start_state_lines_keep_their_kind(monkeypatch: pytest.MonkeyPatch) -> None:
    """Design 19.46, change 6: the lines of the steady solve of the start state of a `"wave"`
    march are run lines of the march with the flag `start_state` and the kinds and texts of the
    lines of that engine captive solve (no line inside a line; the spy keeps the run of the
    engine). Their texts start with `START_STATE_WORDS`. The coarse boat at `SHALLOW_HEIGHT_M`
    gives `SHALLOW_PART` in that solve."""
    from hydrosandbox.sim import engines
    from hydrosandbox.solver.reference.cut import PART_SHALLOW_KIND

    boat = boat_craft(engine="reference", settings=coarse_boat_solve("wave"))
    solves: list[Any] = []
    captive = engines.ReferenceEngine.captive

    def spy(self: Any, *args: Any, **kwargs: Any) -> Any:
        solves.append(captive(self, *args, **kwargs))
        return solves[-1]

    monkeypatch.setattr(engines.ReferenceEngine, "captive", spy)
    level = {hs.flight.surge: 6.0 * math.cos(PITCH), hs.flight.heave: 6.0 * math.sin(PITCH)}
    pose = {hs.flight.height: SHALLOW_HEIGHT_M, hs.flight.pitch: PITCH}
    found = boat.sim.prescribed(hs.Prescribed(level, duration_s=0.03, pose=pose))
    (seed,) = solves
    seeded = [line for line in found.health_lines if line.start_state]
    assert seeded and all(line.origin == "run" and line.step is None for line in seeded)
    assert [(line.kind, line.text) for line in seeded] == [
        (line.kind, line.text) for line in seed.health_lines]
    assert PART_SHALLOW_KIND in {line.kind for line in seeded}
    # The text of each line of the start state has the start-state words (design 19.46, D3).
    assert sorted(texts(seeded)) == sorted(START_STATE_WORDS + line.text for line in seeded)
    # The exact list (a (c) read on purpose): no other text of the result has the start-state
    # words. The order is not compared (question 24 of design 19.46).
    assert sorted(text for text in found.health if text.startswith(START_STATE_WORDS)) == sorted(
        texts(seeded))


# 3. The Warp engine (plan task 4 carry: the twin at the engine seam with a pose that moves)


@pytest.fixture(scope="module")
def image_warp() -> TrimSetup:
    return boat_craft(engine="warp", settings=coarse_boat_solve("image"))


@pytest.mark.gpu
def test_warp_prescribed_with_a_moving_pose_is_in_the_run_band_of_the_reference(
        image: TrimSetup, image_warp: TrimSetup) -> None:
    from hydrosandbox.solver.device.compare import RUN_BAND

    motion = {hs.flight.surge: 6.0,
              hs.flight.heave: hs.Sine(0.0, 0.2, 1.0 / math.pi),
              hs.flight.pitch_rate: hs.Sine(0.0, 0.3, 2.0)}
    case = hs.Prescribed(motion, duration_s=0.3, pose=_pose())
    want = np.asarray(image.sim.prescribed(case).total_wrench_body)
    found = np.asarray(image_warp.sim.prescribed(case).total_wrench_body)
    assert want.shape == found.shape == (21, 6)
    scale = np.abs(want).max(axis=1, keepdims=True)
    assert np.all(np.abs(found - want) <= RUN_BAND * scale)
    still = dataclasses.replace(case, pose=((hs.flight.height, HEIGHT_M - 0.05),))
    assert not np.array_equal(found, image_warp.sim.prescribed(still).total_wrench_body)


SHALLOW_HEIGHT_M = 0.43
"""A start height with the front foil of the coarse boat shallower than 0.25 of its chord: the
steady solve of the start state gives `SHALLOW_PART`."""


@pytest.mark.gpu
def test_warp_prescribed_wave_seeds_gamma_and_is_in_the_run_band(
        monkeypatch: pytest.MonkeyPatch) -> None:
    """Plan ruling P7 on the Warp engine (stage 5 plan task 11): a Prescribed march with
    `"wave"` starts from a new device state with the circulation of the steady solve of the
    device at the start pose, the lines of that solve are the lines of the start state (the flag
    `start_state`), and the march is the twin of the reference march (`RUN_BAND`, the same
    lines)."""
    from hydrosandbox.solver.device.compare import RUN_BAND
    from hydrosandbox.solver.device.step import DeviceEngine

    reference = boat_craft(engine="reference", settings=coarse_boat_solve("wave"))
    warp = boat_craft(engine="warp", settings=coarse_boat_solve("wave"))
    started: list[Any] = []
    march = DeviceEngine.march

    def spy(self: DeviceEngine, *args: Any, **kwargs: Any) -> Any:
        given = kwargs.get("state")
        started.append(None if given is None else self.state_values(given)["gamma"])
        return march(self, *args, **kwargs)

    monkeypatch.setattr(DeviceEngine, "march", spy)
    level = {hs.flight.surge: 6.0 * math.cos(PITCH), hs.flight.heave: 6.0 * math.sin(PITCH)}
    pose = {hs.flight.height: SHALLOW_HEIGHT_M, hs.flight.pitch: PITCH}
    case = hs.Prescribed(level, duration_s=0.06, pose=pose)
    found = warp.sim.prescribed(case)
    want = reference.sim.prescribed(case)
    steady = warp.sim.captive(hs.Captive(level, pose=pose))
    (gamma,) = started
    assert gamma is not None
    assert np.array_equal(gamma, np.asarray(steady.fields.gamma, dtype=np.float32))
    assert steady.health
    seeded = [line for line in found.health_lines if line.start_state]
    assert [(line.kind, line.text) for line in seeded] == [
        (line.kind, line.text) for line in steady.health_lines]
    assert found.health == want.health
    total, expected = np.asarray(found.total_wrench_body), np.asarray(want.total_wrench_body)
    assert total.shape == expected.shape == (5, 6)
    scale = np.abs(expected).max(axis=1, keepdims=True)
    error = float(np.max(np.abs(total - expected) / scale))
    print(f"warp wave prescribed against the reference: {error:.2e}")
    assert error <= RUN_BAND, error


@pytest.mark.parametrize("engine", ["reference", pytest.param("warp", marks=pytest.mark.gpu)])
def test_a_wave_march_from_zero_speed_starts_from_rest_with_one_line(
        engine: Literal["reference", "warp"]) -> None:
    """Final fix wave, item 2 (option (a) of the controller): a Prescribed march with `"wave"`
    whose first step has no onset speed has no steady solve of step 1 (its straight wake has no
    direction). It starts from rest, as with `"image"`, with the line `SEED_SKIPPED` one time
    and the lines of no forward motion, on the two engines."""
    from hydrosandbox.sim.engines import SEED_SKIPPED, START_STATE_SKIPPED_KIND
    from hydrosandbox.solver.reference.step import NO_FORWARD_MOTION

    boat = boat_craft(engine=engine, settings=coarse_boat_solve("wave"))
    pose = {hs.flight.height: HEIGHT_M, hs.flight.pitch: PITCH}
    result = boat.sim.prescribed(hs.Prescribed({hs.flight.pitch_rate: 0.1}, duration_s=0.06,
                                               pose=pose))
    assert np.all(np.isfinite(result.total_wrench_body))
    skipped = [line for line in result.health_lines if line.kind == START_STATE_SKIPPED_KIND]
    assert [(line.text, line.origin, line.start_state) for line in skipped] == [
        (SEED_SKIPPED, "run", False)]
    assert result.health.count(SEED_SKIPPED) == 1
    assert f"steps 0 to 4: {NO_FORWARD_MOTION}" in result.health
