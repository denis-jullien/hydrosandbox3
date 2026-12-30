"""A free flight in a sea (plan C of stage 6, task 2): `sim.advance(state, command, sea=sea)`
makes one sea step for each call, with the record `Outputs.sea` and the line of the fit points
above the sea.

The crafts are those of `tests/sim/test_free_surface_cases.py` (made again here: a test module
does not import the fixtures of another): the coarse reference boat with the image (`image`, the
trim at `HIGH_M`) and with `"none"` (`unbounded`). The values of this mesh are not checked
against a band: the tests check the plumbing of the sea step. The tests that run the GPU engine
have the marker `gpu`: with no CUDA device they fail, they do not skip (decision 13)."""

import dataclasses
from typing import Any, cast

import numpy as np
import pytest
from trim_craft import (
    Fault,
    Solved,
    TrimSetup,
    boat_craft,
    boat_solve,
    coarse_boat_solve,
    propelled_boat,
)

import hydrosandbox as hs
from hydrosandbox.case.result import SeaStepRecord
from hydrosandbox.health import Kind, texts
from hydrosandbox.sim import advance as advance_module
from hydrosandbox.sim.advance import StepTable
from hydrosandbox.sim.engines import WarpEngine
from hydrosandbox.sim.sea_report import (
    POINT_ABOVE_SEA_STEP,
    POINTS_ABOVE_SEA_KIND,
    above_counts,
    sea_record,
)
from hydrosandbox.sim.simulator import march_frames
from hydrosandbox.sim.water import Calm, Water
from hydrosandbox.solver.sea_step import SeaFit, SeaStep, sea_steps
from hydrosandbox.solver.surface import Pose

FL = hs.flight
HELD = (FL.surge, FL.sway, FL.heave, FL.roll_rate, FL.pitch_rate, FL.yaw_rate)
"""The six body velocities: a held flight keeps them at the trim."""

HIGH_M = 0.35
"""The height of the body origin above calm water of the trim with the image."""

K = 6
"""The steps of a held flight."""

SEA = hs.Sea.of(hs.WindSea(0.2, 2.5, from_deg=0.0, frequencies=4, directions=4), seed=2)
"""The sea of `tests/sim/test_sea_march.py`: 16 components."""

SHORT = hs.Sea.regular(height_m=0.4, period_s=0.7, from_deg=135.0)
"""A short, steep sea for the plumbing of the line only; no band is checked on its values."""

STEEP = hs.Sea.jonswap(significant_height_m=1.0, peak_period_s=3.0, from_deg=0.0, seed=1,
                       frequencies=4, directions=4)
"""The steep sea of `tests/sim/test_sea_march.py`."""


@pytest.fixture(scope="module")
def image() -> TrimSetup:
    return boat_craft(engine="reference", settings=coarse_boat_solve("image"))


@pytest.fixture(scope="module")
def unbounded() -> TrimSetup:
    return boat_craft(engine="reference", settings=coarse_boat_solve("none"))


def _trim(boat: TrimSetup, height_m: float) -> hs.Trim:
    problem = boat.sim.trim_problem(motion=hs.STRAIGHT)
    return problem.solve({**boat.pins, FL.height: height_m})


@pytest.fixture(scope="module")
def image_trim(image: TrimSetup) -> hs.Trim:
    return _trim(image, HIGH_M)


@pytest.fixture(scope="module")
def unbounded_trim(unbounded: TrimSetup) -> hs.Trim:
    return _trim(unbounded, HIGH_M)  # with "none" the height pin has no effect


class _Seas:
    """The seam of an engine that keeps the water of each `start` (`calls`, in order) and the
    part wrenches of each `finish` (`wrenches`), and passes the step on."""

    def __init__(self, engine: Any) -> None:
        self._engine = engine
        self.calls: list[Water] = []
        self.nus: list[np.ndarray] = []
        self.angles: list[dict[Any, float]] = []
        self.wrenches: list[np.ndarray] = []

    def __getattr__(self, name: str) -> Any:
        return getattr(self._engine, name)

    def start(self, state: Any, nu: Any, angles: Any, water: Water, *,
              air: Any = None) -> Any:
        self.calls.append(water)
        self.nus.append(np.array(nu, dtype=np.float64))
        self.angles.append(dict(angles))
        return self._engine.start(state, nu, angles, water, air=air)

    def finish(self, pending: Any) -> Any:
        out = self._engine.finish(pending)
        if out.part_wrench is not None:
            self.wrenches.append(np.array(out.part_wrench, dtype=np.float64))
        return out


def _spied(state: Any) -> _Seas:
    """Put the spy `_Seas` on the engine of `state` (its context) and give it."""
    context = state._context
    spy = _Seas(context.engine)
    state._context = dataclasses.replace(context, engine=spy)
    return spy


def _flight(boat: TrimSetup, trim: hs.Trim, sea: hs.Sea | None, steps: int = K,
            held: tuple[hs.Quantity, ...] = HELD) -> tuple[Any, _Seas, list[Any]]:
    """`steps` calls of `sim.advance(state, command, sea=sea)` on a new state of `trim` with
    `held` held, the spy on its engine: the state, the spy and the outputs."""
    sim = boat.sim
    state = sim.state(trim, held=held)
    spy = _spied(state)
    command = sim.command(trim)
    outs = [sim.advance(state, command, sea=sea) for _ in range(steps)]
    return state, spy, outs


def _fit(boat: TrimSetup) -> SeaFit:
    return boat.sim._sea_fit  # pyright: ignore[reportPrivateUsage]


def _march_seas(boat: TrimSetup, trim: hs.Trim, height_m: float, sea: hs.Sea,
                steps: int) -> tuple[SeaStep, ...]:
    """The sea steps of the march of the `hs.Prescribed` with the velocities of `trim`, the
    start height `height_m`, the pitch of the trim, roll 0, the sea `sea` and heading 0."""
    dt = boat.sim.solve.dt_s
    motion = {q: float(v) for q, v in zip(HELD, trim.nu, strict=True)}
    pose = {FL.height: height_m, FL.pitch: float(trim[FL.pitch]), FL.roll: 0.0}
    case = hs.Prescribed(motion, duration_s=(steps - 1) * dt, sea=sea, heading_deg=0.0,
                         pose=pose)
    nu = np.tile(np.asarray(trim.nu, dtype=np.float64), (steps, 1))
    fit = _fit(boat)
    return sea_steps(sea, march_frames(case, nu, dt)[:steps], fit.points, fit.weights, "plane")


@pytest.fixture(params=["none", "image"])
def surface(request: pytest.FixtureRequest) -> str:
    return request.param


def _boat_of(surface: str, request: pytest.FixtureRequest) -> tuple[TrimSetup, hs.Trim, float]:
    """The boat, its trim and the start height of the march of `surface`: 0.35 with the image,
    0.0 with `"none"` (a state with `"none"` starts at the origin)."""
    if surface == "none":
        return (request.getfixturevalue("unbounded"), request.getfixturevalue("unbounded_trim"),
                0.0)
    return request.getfixturevalue("image"), request.getfixturevalue("image_trim"), HIGH_M


def test_a_flight_in_a_sea_makes_the_frames_and_planes_of_the_march(
        surface: str, request: pytest.FixtureRequest) -> None:
    boat, trim, height = _boat_of(surface, request)
    _, spy, outs = _flight(boat, trim, SEA)
    assert all(out.stepped for out in outs)
    want = _march_seas(boat, trim, height, SEA, K)
    for seen, step in zip(spy.calls, want, strict=True):
        assert isinstance(seen, SeaStep)
        assert np.array_equal(seen.frame.position_ned, step.frame.position_ned)
        assert np.array_equal(seen.frame.rotation, step.frame.rotation)
        assert seen.frame.time_s == step.frame.time_s
        assert seen.plane.z0_m == step.plane.z0_m
        assert np.array_equal(seen.plane.down, step.plane.down)


def test_the_sea_record_of_a_step_is_the_record_of_the_march(
        image: TrimSetup, image_trim: hs.Trim) -> None:
    _, _, outs = _flight(image, image_trim, SEA)
    want = _march_seas(image, image_trim, HIGH_M, SEA, K)
    record = sea_record(want)
    for k, out in enumerate(outs):
        assert out.sea == SeaStepRecord(float(record.height_m[k]), float(record.plane_miss_m[k]))
    sim = image.sim
    calm_state = sim.state(image_trim, held=HELD)
    command = sim.command(image_trim)
    assert sim.advance(calm_state, command).sea is None


def test_the_buoyancy_of_a_flight_gets_the_plane_of_the_step(
        monkeypatch: pytest.MonkeyPatch, image: TrimSetup, image_trim: hs.Trim,
        unbounded: TrimSetup, unbounded_trim: hs.Trim) -> None:
    seen: list[Pose | None] = []
    real = StepTable.wet_lofts

    def wet_lofts(self: StepTable, poses: Any, pose: Pose | None) -> Any:
        seen.append(pose)
        return real(self, poses, pose)

    monkeypatch.setattr(StepTable, "wet_lofts", wet_lofts)
    _, engine, outs = _flight(image, image_trim, SEA, steps=1)
    assert outs[0].stepped and len(seen) == 1
    (sea,) = engine.calls
    assert isinstance(sea, SeaStep)
    assert seen[0] is sea.plane                                            # image
    seen.clear()
    _, engine, outs = _flight(unbounded, unbounded_trim, SEA, steps=1)
    assert outs[0].stepped and len(seen) == 1
    (sea,) = engine.calls
    assert seen[0] is None and isinstance(sea, SeaStep)                    # unbounded


@pytest.mark.gpu
def test_the_terms_of_a_flight_get_the_plane_and_the_sea_of_the_step(
        monkeypatch: pytest.MonkeyPatch, gpu: Any) -> None:
    # The terms run only on a craft that has them: the propelled boat with tables and a free
    # surface on the Warp engine, the trim with `flight.height` pinned at 0.35. BUILT with the
    # prototype (probe/real_steps.py): build and trim 1.4 s, the state has terms.
    boat = boat_craft(propelled_boat(), "warp", boat_solve("tripped", free_surface="image"))
    trim = boat.sim.trim_problem(motion=hs.STRAIGHT, ties=boat.ties).solve(
        {**boat.pins, FL.height: HIGH_M})
    seen: list[dict[str, Any]] = []
    real = advance_module.terms_of

    def terms_of(*args: Any, **kwargs: Any) -> Any:
        seen.append(kwargs)
        return real(*args, **kwargs)

    monkeypatch.setattr(advance_module, "terms_of", terms_of)
    state, engine, outs = _flight(boat, trim, SEA, steps=1, held=())
    assert state._table.terms and outs[0].stepped  # pyright: ignore[reportPrivateUsage]
    (sea,) = engine.calls
    _, terms = seen  # the first call is that of the start state (the added mass of the pods)
    assert isinstance(sea, SeaStep)
    assert terms["pose"] is sea.plane and terms["sea"] is sea


def test_a_step_names_the_fit_points_above_the_sea(
        image: TrimSetup, image_trim: hs.Trim, unbounded: TrimSetup,
        unbounded_trim: hs.Trim) -> None:
    # MEASURED with the prototype through `sim.advance` (probe/real_steps.py): each of the six
    # steps is made, and the counts are [0, 1, 1, 1, 0, 2].
    _, spy, outs = _flight(image, image_trim, SHORT)
    fit = _fit(image)
    seas = [sea for sea in spy.calls if isinstance(sea, SeaStep)]
    counts = above_counts(seas, fit.points, fit.foil)
    print(f"\ncounts of the fit points above the sea: {counts}")
    assert max(counts) > 0 and min(counts) == 0
    assert all(out.stepped for out in outs)
    for out, count in zip(outs, counts, strict=True):
        lines = [line for line in out.health_lines if line.kind == POINTS_ABOVE_SEA_KIND]
        assert len(lines) == (1 if count else 0)
        # The text of the step is the text of the line (no step words in a flight step). The
        # exact list (a (c) read on purpose): no other text of the step has the words of the line.
        assert [text for text in out.health
                if "fit points are above the local sea height" in text] == [
            line.text for line in lines]
        assert not lines or (lines[0].text == POINT_ABOVE_SEA_STEP.format(count=count)
                             and lines[0].number == count and lines[0].step == out.step)
    # With "none" no plane keeps a point in the water: no line (sea design 6.3).
    _, _, outs = _flight(unbounded, unbounded_trim, SHORT)
    assert not [line for out in outs for line in out.health_lines
                if line.kind == POINTS_ABOVE_SEA_KIND]


def test_a_logger_gets_the_groups_of_a_march(image: TrimSetup, image_trim: hs.Trim) -> None:
    # Decision 6 and ruling H6 of design 19.46: the lines of the steps of a flight, given to the
    # text function, give the form of a march. The flight of
    # `test_a_step_names_the_fit_points_above_the_sea`: the counts of the six steps are
    # [0, 1, 1, 1, 0, 2] (MEASURED there), so the steps with a line are 1, 2, 3 and 5.
    _, _, outs = _flight(image, image_trim, SHORT)
    assert [out.step for out in outs] == list(range(K))
    above = [line for out in outs for line in out.health_lines
             if line.kind == POINTS_ABOVE_SEA_KIND]
    assert [(line.step, line.number) for line in above] == [(1, 1), (2, 1), (3, 1), (5, 2)]
    (text,) = texts(above)
    print(f"\n{text}")
    assert text == "4 steps from 1 to 5, worst at step 5: " + POINT_ABOVE_SEA_STEP.format(count=2)


# Refusals and the Review Focus


def test_advance_refuses_what_is_not_a_sea(unbounded: TrimSetup,
                                           unbounded_trim: hs.Trim) -> None:
    sim = unbounded.sim
    state, command = sim.state(unbounded_trim), sim.command(unbounded_trim)
    with pytest.raises(hs.InvalidDefinition, match="sea is str, give Sea"):
        sim.advance(state, command, sea="head sea")  # pyright: ignore[reportArgumentType]


def test_advance_refuses_a_sea_with_too_many_components(
        monkeypatch: pytest.MonkeyPatch, unbounded: TrimSetup, unbounded_trim: hs.Trim) -> None:
    sim = unbounded.sim
    state, command = sim.state(unbounded_trim), sim.command(unbounded_trim)
    monkeypatch.setattr(sim._engine, "SEA_ROW_LIMIT", 15)  # pyright: ignore[reportPrivateUsage]
    with pytest.raises(hs.InvalidDefinition, match="the sea has 16 components") as error:
        sim.advance(state, command, sea=SEA)
    assert error.value.data["field"] == "sea" and error.value.data["limit"] == 15
    assert state.steps == 0


def test_a_state_with_a_fault_makes_no_sea_step(unbounded: TrimSetup,
                                                unbounded_trim: hs.Trim) -> None:
    # Review Focus 1. The fault as in `test_a_fault_holds_the_state_and_a_copy_flies_alone` of
    # `test_advance.py`: the seam `Fault` of `tests/trim_craft.py` gives a fault of the flow
    # step at its first step (a calm call: the water is `Calm(None)`).
    sim = unbounded.sim
    state, command = sim.state(unbounded_trim), sim.command(unbounded_trim)
    context = state._context  # pyright: ignore[reportPrivateUsage]
    state._context = dataclasses.replace(  # pyright: ignore[reportPrivateUsage]
        context, engine=Fault(context.engine, 1))
    assert not sim.advance(state, command).stepped and state.faulted
    state._context = context  # pyright: ignore[reportPrivateUsage]
    spy = _spied(state)
    out = sim.advance(state, command, sea=SEA)
    assert out.stepped is False and out.sea is None and spy.calls == []


class _Broken(_Seas):
    """The spy `_Seas` with a fault in each step: `finish` ends the step of the engine, then
    gives no wrench (`"flow"`: a fault of the flow step) or a wrench that is not finite
    (`"body"`: a fault of the body update)."""

    def __init__(self, engine: Any, kind: str) -> None:
        super().__init__(engine)
        self._kind = kind

    def finish(self, pending: Any) -> Any:
        out = super().finish(pending)
        if self._kind == "flow":
            return out._replace(part_wrench=None)
        return out._replace(part_wrench=np.full_like(out.part_wrench, np.nan))


@pytest.mark.parametrize(("kind", "word", "fault"), [
    ("flow", "the flow step has a fault", advance_module.FLOW_FAULT_KIND),
    ("body", "the wrench of the step is not finite", advance_module.WRENCH_NOT_FINITE_KIND)])
def test_a_step_with_a_fault_keeps_the_record_of_its_sea_step(
        kind: str, word: str, fault: Kind, unbounded: TrimSetup, unbounded_trim: hs.Trim) -> None:
    # Ruling R47 (P7): a fault of the flow step or of the body update comes after the sea step,
    # so `Outputs.sea` is the record of that sea step; None only for a call with no sea step.
    sim = unbounded.sim
    state, command = sim.state(unbounded_trim), sim.command(unbounded_trim)
    context = state._context  # pyright: ignore[reportPrivateUsage]
    spy = _Broken(context.engine, kind)
    state._context = dataclasses.replace(context, engine=spy)  # pyright: ignore[reportPrivateUsage]
    out = sim.advance(state, command, sea=SEA)
    (sea,) = spy.calls
    assert isinstance(sea, SeaStep)
    record = sea_record((sea,))
    assert out.stepped is False and state.faulted
    assert any(word in line for line in out.health)
    (line,) = [line for line in out.health_lines if line.kind == fault]
    assert line.kind.fault
    assert out.sea == SeaStepRecord(float(record.height_m[0]), float(record.plane_miss_m[0]))


def test_an_error_of_the_host_in_a_sea_step_ends_the_pending_step(
        monkeypatch: pytest.MonkeyPatch, unbounded: TrimSetup, unbounded_trim: hs.Trim) -> None:
    # Review Focus 2. The flow step is done when the host raises, so `state` is faulted (the
    # flow is one step ahead of the body): the next step is made on a copy made before, on the
    # same engine, which a pending step would refuse.
    sim = unbounded.sim
    state, command = sim.state(unbounded_trim), sim.command(unbounded_trim)
    fresh = state.copy()

    def raising(*args: Any, **kwargs: Any) -> Any:
        raise RuntimeError("probe")

    monkeypatch.setattr(advance_module, "sea_record", raising)
    with pytest.raises(RuntimeError, match="probe"):
        sim.advance(state, command, sea=SEA)
    monkeypatch.undo()
    assert state.faulted
    assert sim.advance(fresh, command, sea=SEA).stepped


def test_each_call_uses_the_sea_of_the_call(unbounded: TrimSetup,
                                            unbounded_trim: hs.Trim) -> None:
    # Review Focus 3: a state keeps no memory of a sea (ruling C6).
    sim = unbounded.sim
    state, command = sim.state(unbounded_trim), sim.command(unbounded_trim)
    spy = _spied(state)
    a = sim.advance(state, command, sea=SEA)
    b = sim.advance(state, command)
    c = sim.advance(state, command, sea=STEEP)
    assert a.sea is not None and b.sea is None and c.sea is not None
    assert [isinstance(spy.calls[i], Calm) for i in range(3)] == [False, True, False]


# The Warp engine


@pytest.mark.gpu
def test_the_warp_engine_in_a_flight_is_the_engine_of_the_march(
        gpu: Any, boat: TrimSetup, boat_solved: Solved) -> None:
    # 20 held steps of `sim.advance(state, command, sea=SEA)` against the march of the device
    # engine from a copy of the same flow state, with the frames and planes of the flight (the
    # model: part (b) of `spike/m2_frame.py`). The boat has `free_surface` "none": the flight
    # gives the engine the sea step, the wrapper gives its plane as the pose, and the march here
    # gets no pose. The equal bits prove that this is the same on the device (design 19.45,
    # change 7).
    trim = boat_solved.trim
    sim = boat.sim
    state = sim.state(trim, held=HELD)
    engine = state._context.engine  # pyright: ignore[reportPrivateUsage]
    flow = engine.copy_state(state._flow)  # pyright: ignore[reportPrivateUsage]
    spy = _spied(state)
    command = sim.command(trim)
    outs = [sim.advance(state, command, sea=SEA) for _ in range(20)]
    assert all(out.stepped for out in outs)
    assert all(isinstance(water, SeaStep) for water in spy.calls)
    device = cast(WarpEngine, engine)._engine  # pyright: ignore[reportPrivateUsage]
    march = device.march(np.array(spy.nus), spy.angles, state=device.copy_state(flow),
                         poses=None, seas=[sea for sea in spy.calls if isinstance(sea, SeaStep)])
    flight_part_wrenches = np.array(spy.wrenches)
    march_part_wrenches = np.asarray(march.part_wrench)
    assert flight_part_wrenches.shape == march_part_wrenches.shape
    assert len(flight_part_wrenches) == 20
    assert np.array_equal(flight_part_wrenches, march_part_wrenches)
