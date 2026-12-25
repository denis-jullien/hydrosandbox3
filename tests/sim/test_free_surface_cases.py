"""Height and attitude in captive cases, the trim and the free flight (free-surface design 5.1
and 6; stage 5 plan task 3, rulings P5 and P6, decision D3).

The tests run the reference engine on a coarse mesh of the reference boat (section 4 runs the
Warp engine, plan task 4), so that a trim costs about 5 s: two chordwise rings and four strips
on each part, `dt_s` 0.015 s, a wake of 2 m, no free wake and a wide step-ratio gate. The values
of this mesh are not checked against a band: the tests check the plumbing of the pose, not the
physics of the image (`tests/solver/reference/test_image.py`, `test_cut.py`).

The foils of the boat are about 0.45 m below the body origin, so a height of the body origin
of 0.45 m or more puts them above calm water. The heights here are 0.30 m and 0.35 m (front
foil 0.15 m and 0.10 m deep, about 1.0 and 0.7 of its chord: above the 0.25 chord of
`SHALLOW_PART`). The unbounded-water cases (`free_surface="none"`) of the earlier tests stay
in `tests/case/test_cases.py` and `tests/sim/test_trim.py` (ruling F2 of the plan).
"""

import dataclasses
import math
import re
from typing import Any

import numpy as np
import pytest
from trim_craft import TrimSetup, boat_craft, coarse_boat_solve

import hydrosandbox as hs
from hydrosandbox.sim.simulator import POSE_NO_EFFECT, POSE_NO_EFFECT_KIND
from hydrosandbox.sim.trim import TRIM_HEIGHT_PINNED_KIND
from hydrosandbox.sim.water import Calm, Water
from hydrosandbox.solver.surface import pose_from

HIGH_M, LOW_M = 0.35, 0.30
"""The two heights of the body origin above calm water of the trims (module docstring)."""

PITCH = 0.05


@pytest.fixture(scope="module")
def image() -> TrimSetup:
    return boat_craft(engine="reference", settings=coarse_boat_solve("image"))


@pytest.fixture(scope="module")
def unbounded() -> TrimSetup:
    return boat_craft(engine="reference", settings=coarse_boat_solve("none"))


def _trim(boat: TrimSetup, height_m: float) -> hs.Trim:
    problem = boat.sim.trim_problem(motion=hs.STRAIGHT)
    return problem.solve({**boat.pins, hs.flight.height: height_m})


@pytest.fixture(scope="module")
def trim_high(image: TrimSetup) -> hs.Trim:
    return _trim(image, HIGH_M)


@pytest.fixture(scope="module")
def trim_low(image: TrimSetup) -> hs.Trim:
    return _trim(image, LOW_M)


def _level(speed_ms: float, pitch: float) -> dict[hs.Quantity, float]:
    """The level body velocities at `pitch` (no roll, no sway): `U cos(pitch)`, `U sin(pitch)`."""
    return {hs.flight.surge: speed_ms * math.cos(pitch), hs.flight.heave: speed_ms * math.sin(pitch)}


def _force(result: hs.Result) -> np.ndarray:
    return np.asarray(result.total_wrench_body)


# 1. The captive case (D3, P5)


HEAVE_TEXT = r"cos\(pitch\) cos\(roll\)\) = (\S+) m/s"
PITCH_TEXT = r"atan2\(sway sin\(roll\) \+ heave cos\(roll\), surge\) = (\S+) rad"
"""The two values of the D3 text: the heave at the pose of the case, the pitch at the body
velocities of the case (each makes the earth vertical velocity zero)."""


def _pasted_back(message: str) -> tuple[float, float]:
    heave, pitch = re.search(HEAVE_TEXT, message), re.search(PITCH_TEXT, message)
    assert heave is not None and pitch is not None, message
    return float(heave[1]), float(pitch[1])


def test_captive_with_vertical_earth_velocity_is_refused(image: TrimSetup) -> None:
    case = hs.Captive({hs.flight.surge: 6.0}, pose={hs.flight.height: 0.5, hs.flight.pitch: PITCH})
    with pytest.raises(hs.InvalidDefinition, match=r"heave = .*sin\(pitch\)") as error:
        image.sim.captive(case)
    message = str(error.value)
    assert "pitch" in message and "test_free_surface_cases.py" in message  # the declaration site
    w_e = -6.0 * math.sin(PITCH)  # down . nu: the nose-up pitch makes the surge climb
    assert error.value.data["w_e"] == pytest.approx(w_e, rel=1e-12)
    # The two values of the text, given back, make cases that run.
    heave, pitch = _pasted_back(message)
    assert heave == pytest.approx(6.0 * math.tan(PITCH), rel=1e-15) and pitch == 0.0
    level = hs.Captive({hs.flight.surge: 6.0, hs.flight.heave: heave},
                       pose={hs.flight.height: LOW_M, hs.flight.pitch: PITCH})
    assert np.all(np.isfinite(image.sim.captive(level).total_wrench_body))


def test_the_d3_text_with_roll_and_sway_gives_values_that_run(image: TrimSetup) -> None:
    """Ruling of the task 3 review: with roll and sway the values of the text make the earth
    vertical velocity zero too. The heave at the pose of the case and the pitch at the body
    velocities of the case, each given back, run with no D3 refusal."""
    motion = {hs.flight.surge: 6.0, hs.flight.sway: 0.4, hs.flight.heave: 0.1}
    pose = {hs.flight.height: LOW_M, hs.flight.roll: 0.08, hs.flight.pitch: PITCH}
    with pytest.raises(hs.InvalidDefinition, match="atan2") as error:
        image.sim.captive(hs.Captive(motion, pose=pose))
    heave, pitch = _pasted_back(str(error.value))
    for case in (hs.Captive({**motion, hs.flight.heave: heave}, pose=pose),
                 hs.Captive(motion, pose={**pose, hs.flight.pitch: pitch})):
        assert np.all(np.isfinite(image.sim.captive(case).total_wrench_body))


def test_level_captive_with_pitch_runs(image: TrimSetup) -> None:
    pose = {hs.flight.height: LOW_M, hs.flight.pitch: PITCH}
    result = image.sim.captive(hs.Captive(_level(6.0, PITCH), pose=pose))
    force = _force(result)
    assert np.all(np.isfinite(force)) and force[2] < 0.0  # lift is up: -z
    assert POSE_NO_EFFECT not in result.health
    higher = image.sim.captive(hs.Captive(_level(6.0, PITCH), pose={**pose, hs.flight.height: HIGH_M}))
    assert not np.array_equal(force, _force(higher))  # the height moves the loads


def test_captive_without_height_is_refused_with_the_field_name(image: TrimSetup) -> None:
    for pose in (None, {hs.flight.pitch: 0.0}):
        with pytest.raises(hs.InvalidDefinition, match="flight.height") as error:
            image.sim.captive(hs.Captive({hs.flight.surge: 6.0}, pose=pose))
        assert error.value.data["field"] == "pose"
    with pytest.raises(hs.InvalidDefinition, match="flight.height"):
        image.sim.captive({hs.flight.surge: 6.0})  # a mapping is a case with no pose


def test_pose_with_none_has_no_effect_and_says_so(unbounded: TrimSetup) -> None:
    motion = _level(6.0, PITCH)
    plain = unbounded.sim.captive(hs.Captive(motion))
    posed = unbounded.sim.captive(hs.Captive(motion, pose={hs.flight.height: LOW_M,
                                                           hs.flight.pitch: PITCH}))
    assert np.array_equal(_force(plain), _force(posed))
    assert POSE_NO_EFFECT in posed.health and POSE_NO_EFFECT not in plain.health
    # With "none" a vertical velocity is the old form: no D3 refusal.
    unbounded.sim.captive(hs.Captive({hs.flight.surge: 6.0, hs.flight.heave: 0.3},
                                     pose={hs.flight.height: LOW_M}))


def test_pose_key_in_motion_names_pose_keyword() -> None:
    with pytest.raises(hs.InvalidDefinition, match="pose=") as error:
        hs.Captive({hs.flight.surge: 6.0, hs.flight.height: 0.3})
    assert error.value.data["keys"] == ["height"]
    with pytest.raises(hs.InvalidDefinition, match="not pose keys"):
        hs.Captive({hs.flight.surge: 6.0}, pose={hs.flight.heave: 0.3})
    with pytest.raises(hs.LooksLikeDegrees):
        hs.Captive({hs.flight.surge: 6.0}, pose={hs.flight.height: 0.3, hs.flight.pitch: 3.0})


def test_a_pose_is_in_the_document_and_the_identity_of_a_case() -> None:
    motion = {hs.flight.surge: 6.0}
    posed = hs.Captive(motion, pose={hs.flight.pitch: PITCH, hs.flight.height: LOW_M})
    assert [key for key, _ in posed.pose] == [hs.flight.height, hs.flight.pitch]  # stored order
    again = hs.from_document(hs.to_document(posed))
    assert again == posed
    assert hs.identity(hs.to_document(again)) == hs.identity(hs.to_document(posed))
    plain = hs.to_document(hs.Captive(motion))
    assert "pose" not in plain  # a case with no pose keeps the document of before
    assert hs.identity(plain) != hs.identity(hs.to_document(posed))


# 2. The free flight (first: its setup makes one trim, the next test the other)


class _Poses:
    """The seam of an engine that keeps the pose of each `start` (the plane of its water) and
    passes the step on."""

    def __init__(self, engine: Any) -> None:
        self._engine, self.poses = engine, []

    def __getattr__(self, name: str) -> Any:
        return getattr(self._engine, name)

    def start(self, state: Any, nu: Any, angles: Any, water: Water, *,
              air: Any = None) -> Any:
        assert isinstance(water, Calm)  # a calm flight gives no sea
        self.poses.append(water.plane)
        return self._engine.start(state, nu, angles, water, air=air)


def test_state_starts_at_the_trim_height(image: TrimSetup, trim_high: hs.Trim) -> None:
    sim = image.sim
    state = sim.state(trim_high)
    assert state[hs.flight.height] == pytest.approx(HIGH_M, abs=1e-12)
    assert state.position_m[2] == -HIGH_M
    # Each flow step runs at the pose of the state before the update (design 5.1).
    context = state._context  # pyright: ignore[reportPrivateUsage]
    spy = _Poses(context.engine)
    state._context = dataclasses.replace(context, engine=spy)  # pyright: ignore[reportPrivateUsage]
    command, push = sim.command(trim_high), sim.thrust_of(trim_high)
    state[hs.flight.heave] = trim_high.nu[2] + 0.05  # a kick: the craft moves down
    before = []
    for _ in range(3):
        before.append(pose_from(state.position_m, state.attitude))
        assert sim.advance(state, command, outside=push).stepped
    assert len(spy.poses) == 3
    for made, expected in zip(spy.poses, before, strict=True):
        assert made.z0_m == expected.z0_m and np.array_equal(made.down, expected.down)
    assert state[hs.flight.height] < HIGH_M  # the kick moved the body origin down


def test_state_of_a_none_trim_stays_at_the_origin(unbounded: TrimSetup) -> None:
    """With "none" the height pin has no effect: the state starts at the origin of NED and has
    no height (`tests/sim/test_state.py`)."""
    problem = unbounded.sim.trim_problem(motion=hs.STRAIGHT)
    trim = problem.solve({**unbounded.pins, hs.flight.height: LOW_M})
    assert trim.role(hs.flight.height) == "no effect"
    state = unbounded.sim.state(trim)
    assert np.array_equal(state.position_m, np.zeros(3))
    with pytest.raises(hs.UnknownKeys, match="height"):
        state[hs.flight.height]


# 3. The trim (the height is a pin with an effect)


def test_trim_height_has_an_effect(trim_low: hs.Trim, trim_high: hs.Trim) -> None:
    assert trim_low[hs.flight.pitch] != pytest.approx(trim_high[hs.flight.pitch], abs=1e-4)
    for trim, height in ((trim_low, LOW_M), (trim_high, HIGH_M)):
        assert trim.role(hs.flight.height) == "pinned" and trim[hs.flight.height] == height
        assert not [line for line in trim.health_lines
                    if line.kind in (TRIM_HEIGHT_PINNED_KIND, POSE_NO_EFFECT_KIND)]


def test_trim_without_height_is_refused(image: TrimSetup) -> None:
    problem = image.sim.trim_problem(motion=hs.STRAIGHT)
    with pytest.raises(hs.InvalidDefinition, match="flight.height") as error:
        problem.solve(image.pins)
    assert error.value.data["keys"] == ["height"]


# 4. The Warp engine (plan tasks 4 and 5): the image and the cut at the plane

DEEP_M = -1.0
"""A height of the body origin that puts each lifting part of the boat well under calm water
(the body origin 1 m deep), so that no part needs the cut."""


@pytest.fixture(scope="module")
def image_warp() -> TrimSetup:
    return boat_craft(engine="warp", settings=coarse_boat_solve("image"))


@pytest.mark.gpu
def test_warp_captive_with_a_pose_is_in_the_run_band_of_the_reference(
        image: TrimSetup, image_warp: TrimSetup) -> None:
    from hydrosandbox.solver.device.compare import RUN_BAND

    case = hs.Captive(_level(6.0, PITCH), pose={hs.flight.height: DEEP_M, hs.flight.pitch: PITCH})
    want, found = _force(image.sim.captive(case)), _force(image_warp.sim.captive(case))
    assert np.abs(found - want).max() <= RUN_BAND * np.abs(want).max()
    deeper = hs.Captive(_level(6.0, PITCH), pose={hs.flight.height: 2.0 * DEEP_M,
                                                  hs.flight.pitch: PITCH})
    assert not np.array_equal(found, _force(image_warp.sim.captive(deeper)))  # the pose is read


@pytest.mark.gpu
def test_warp_captive_with_the_struts_cut_is_in_the_run_band_of_the_reference(
        image: TrimSetup, image_warp: TrimSetup) -> None:
    from hydrosandbox.solver.device.compare import RUN_BAND

    # The struts of the boat pass the plane at a height of 0.30 m: the cut (task 5) lays them
    # out over their wetted span on both engines.
    case = hs.Captive(_level(6.0, PITCH), pose={hs.flight.height: LOW_M, hs.flight.pitch: PITCH})
    want, found = _force(image.sim.captive(case)), _force(image_warp.sim.captive(case))
    assert np.abs(found - want).max() <= RUN_BAND * np.abs(want).max()
