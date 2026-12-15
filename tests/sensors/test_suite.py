"""The sensor suite and its wiring in `Simulator.advance` (sensors design 6.1, 6.2, 6.7, 6.8;
plan task 3; Review Focus 3, 4 and 5).

A small fake sensor (`ClockSensor`) gives one sample at each instant of its clock: the value is
the surge of the step trajectory at that instant and one draw of its noise stream. The flight
tests run on the GPU with the trim boat of `tests/trim_craft.py`.
"""

import dataclasses
import math
from typing import Any

import numpy as np
import pytest
from trim_craft import Fault, TrimSetup, boat_craft
from trim_craft import solve as _solve

import hydrosandbox as hs
from hydrosandbox.health import Kind
from hydrosandbox.sea import Sea
from hydrosandbox.sensors.element import Clock, DelayQueue, NoiseSource, Sample, Status
from hydrosandbox.sensors.suite import SensorSuite, SuiteState, clock_times, sample_lines
from hydrosandbox.sensors.trajectory import StepEnd, StepTrajectory, trajectory_of
from hydrosandbox.sim.advance import SENSOR_STEP_ERROR_KIND

DT_S = 0.005
FAKE_KIND = Kind("a_test_sensor_reason", fault=True)
"""The reason of the samples of the fake sensor `dark`."""
VELOCITIES = (
    hs.flight.surge, hs.flight.sway, hs.flight.heave,
    hs.flight.roll_rate, hs.flight.pitch_rate, hs.flight.yaw_rate,
)


@dataclasses.dataclass(frozen=True)
class ClockSensor:
    """A fake sensor model (a frozen dataclass, as the real models): one sample at each instant
    of `Clock(period_s)`, available `delay_s` later. With `reason` each sample is INVALID with
    that reason."""

    name: str
    part: str
    period_s: float = 0.002
    delay_s: float = 0.0
    reason: Kind | None = None

    def make_state(self, craft: Any, seed: int) -> ClockState:
        del craft
        return ClockState(self, Clock(self.period_s), DelayQueue(), NoiseSource(seed, self.name))


class ClockState:
    def __init__(self, model: ClockSensor, clock: Clock, queue: DelayQueue,
                 noise: NoiseSource) -> None:
        self._model, self._clock, self._queue, self._noise = model, clock, queue, noise

    def step(self, trajectory: StepTrajectory, sea: Sea | None) -> tuple[Sample, ...]:
        del sea
        model = self._model
        status = Status.OK if model.reason is None else Status.INVALID
        for t in clock_times(self._clock, trajectory):
            value = (float(trajectory.nu(t)[0]), float(self._noise.white(1.0)))
            self._queue.push(Sample(model.name, t, t + model.delay_s, value, status,
                                    model.reason))
        return self._queue.release(trajectory.t_start_s, trajectory.t_end_s)

    def copy(self) -> ClockState:
        return ClockState(self._model, self._clock, self._queue.copy(), self._noise.copy())


@dataclasses.dataclass(frozen=True)
class FailingSensor:
    """A fake sensor model whose state raises `RuntimeError` in each step that starts at or
    after `fail_from_s`, and gives no sample before."""

    name: str
    part: str
    fail_from_s: float

    def make_state(self, craft: Any, seed: int) -> FailingState:
        del craft, seed
        return FailingState(self.fail_from_s)


class FailingState:
    def __init__(self, fail_from_s: float) -> None:
        self._fail_from_s = fail_from_s

    def step(self, trajectory: StepTrajectory, sea: Sea | None) -> tuple[Sample, ...]:
        del sea
        if trajectory.t_start_s >= self._fail_from_s - 1e-12:
            raise RuntimeError("a test sensor error")
        return ()

    def copy(self) -> FailingState:
        return FailingState(self._fail_from_s)


SUITE = SensorSuite((
    ClockSensor("fast", "front_foil", period_s=0.002),
    ClockSensor("late", "elevator", period_s=0.005, delay_s=0.012),
    ClockSensor("dark", "rudder", period_s=0.0025, reason=FAKE_KIND),
), seed=7)


@pytest.fixture(scope="module")
def boat() -> TrimSetup:
    return boat_craft()


@pytest.fixture(scope="module")
def trim(boat: TrimSetup) -> hs.Trim:
    return _solve(boat).trim


@pytest.fixture(scope="module")
def sensed(boat: TrimSetup) -> hs.Simulator:
    """The simulator of `boat` with the fake suite `SUITE`."""
    sim = boat.sim
    return hs.build(sim.craft, sim.mesh, sim.solve, sensors=SUITE)


def _of(samples: tuple[Sample, ...], name: str) -> list[Sample]:
    return [sample for sample in samples if sample.sensor == name]


def _flight(sim: hs.Simulator, trim: hs.Trim, steps: int) -> tuple[list[hs.Outputs], hs.State]:
    state = sim.state(trim)
    command, push = sim.command(trim), sim.thrust_of(trim)
    return [sim.advance(state, command, outside=push) for _ in range(steps)], state


def _flown(sim: hs.Simulator, trim: hs.Trim, steps: int,
           part: Any) -> tuple[list[hs.Outputs], list[bytes]]:
    """The outputs of a flight of `steps` and, after each step, the bytes of `nu`, the position,
    the attitude and the lattice wrench of `part` (`out.loads`)."""
    state = sim.state(trim)
    command, push = sim.command(trim), sim.thrust_of(trim)
    outs: list[hs.Outputs] = []
    found: list[bytes] = []
    for _ in range(steps):
        out = sim.advance(state, command, outside=push)
        nu = np.array([out[q] for q in VELOCITIES])
        found.append(nu.tobytes() + state.position_m.tobytes() + state.attitude.tobytes()
                     + out.loads.of(part).wrench_body.tobytes())
        outs.append(out)
    return outs, found


@pytest.mark.gpu
def test_no_suite_outputs_equal(boat: TrimSetup, trim: hs.Trim, sensed: hs.Simulator) -> None:
    """No suite: no sample, and the flight of `build(..., sensors=None)` equals that of a build
    with no argument to the bit. The sensors only read: the flight with the suite is the same
    flight (also the loads of an `Outputs` with samples), and the suite is not in the identity
    of the simulator."""
    sim = boat.sim
    none = hs.build(sim.craft, sim.mesh, sim.solve, sensors=None)
    assert sim.sensors is None and none.sensors is None and sensed.sensors is SUITE
    assert sensed.id == sim.id == none.id
    elevator = boat.craft.part("elevator", hs.Foil)
    (base, base_values), (other, other_values), (with_suite, suite_values) = (
        _flown(each, trim, 20, elevator) for each in (sim, none, sensed))
    assert all(out.samples == () for out in (*base, *other))
    assert all(out.stepped for out in (*base, *other, *with_suite))
    assert base_values == other_values == suite_values
    assert all(out.samples for out in with_suite)


@pytest.mark.gpu
def test_samples_follow_clock(sensed: hs.Simulator, trim: hs.Trim) -> None:
    """Period 0.002 s: 2 or 3 samples per step of 5 ms, each instant of the clock once, each in
    the step that holds it; the samples of a step are in order of `t_available_s`."""
    outs, _ = _flight(sensed, trim, 10)
    stamps: list[float] = []
    for out in outs:
        fast = _of(out.samples, "fast")
        assert len(fast) in (2, 3)
        t_start, t_end = out.time_s - DT_S, out.time_s
        assert all(t_start - 1e-12 <= s.t_sample_s < t_end for s in fast)
        assert all(s.t_available_s == s.t_sample_s and s.status is Status.OK for s in fast)
        keys = [(s.t_available_s, s.sensor) for s in out.samples]
        assert keys == sorted(keys)
        stamps += [s.t_sample_s for s in fast]
    assert stamps == list(Clock(0.002).times(0.0, 10 * DT_S))
    assert len(stamps) == len(set(stamps)) == 25


@pytest.mark.gpu
def test_delay_appears_later(sensed: hs.Simulator, trim: hs.Trim) -> None:
    """Delay 0.012 s: the sample of step 0 (t = 0) shows in step 2 ([0.010, 0.015) s)."""
    outs, _ = _flight(sensed, trim, 4)
    late = [_of(out.samples, "late") for out in outs]
    assert late[0] == [] and late[1] == []
    (first,) = late[2]
    assert first.t_sample_s == 0.0 and first.t_available_s == pytest.approx(0.012, abs=1e-15)
    assert [s.t_sample_s for s in late[3]] == [pytest.approx(0.005, abs=1e-15)]


@pytest.mark.gpu
def test_invalid_samples_give_one_line_of_the_step(sensed: hs.Simulator, trim: hs.Trim) -> None:
    """The INVALID samples of `dark` (2 in each step) give one line of the step, after the build
    notes, with the count of samples."""
    outs, _ = _flight(sensed, trim, 3)
    for out in outs:
        lines = [line for line in out.health_lines if line.kind == FAKE_KIND]
        (line,) = lines
        assert line.subject == ("dark",) and line.step == out.step and line.number == 2.0
        assert out.health_lines[-1] == line
        assert len(_of(out.samples, "dark")) == 2


@pytest.mark.gpu
def test_not_stepped_gives_nothing(sensed: hs.Simulator, trim: hs.Trim,
                                   boat: TrimSetup) -> None:
    """Review Focus 3. A faulted state gives no sample, also in a second call. A call that makes
    no step (a command that is not finite) in the middle of a flight gives no sample and moves
    no clock and no noise: the next calls give the samples of a flight with no such call."""
    command, push = sensed.command(trim), sensed.thrust_of(trim)
    state = sensed.state(trim)
    context = state._context  # pyright: ignore[reportPrivateUsage]
    state._context = dataclasses.replace(  # pyright: ignore[reportPrivateUsage]
        context, engine=Fault(context.engine, 3))
    outs = [sensed.advance(state, command, outside=push) for _ in range(4)]
    assert [out.stepped for out in outs] == [True, True, False, False]
    assert outs[0].samples and outs[1].samples
    assert outs[2].samples == () and outs[3].samples == ()
    assert not any(line.kind == FAKE_KIND for out in outs[2:] for line in out.health_lines)
    # A call with a command that is not finite, between good steps.
    rake = boat.craft.thing("rake", hs.Joint)
    broken = sensed.state(trim)
    whole = broken.copy()
    got = [sensed.advance(broken, command, outside=push) for _ in range(3)]
    bad = sensed.advance(broken, command.with_(rake.command, float("nan")), outside=push)
    assert bad.stepped is False and bad.samples == ()
    got += [sensed.advance(broken, command, outside=push) for _ in range(4)]
    want = [sensed.advance(whole, command, outside=push) for _ in range(7)]
    assert [out.samples for out in got] == [out.samples for out in want]


@pytest.mark.gpu
def test_state_copy_independent(sensed: hs.Simulator, trim: hs.Trim, boat: TrimSetup) -> None:
    """Review Focus 5. Two copies of a state fly with different commands: the sensor state of
    one does not touch the other. A third copy with the same command gives equal samples to the
    bit (the same stream position of the noise)."""
    rake = boat.craft.thing("rake", hs.Joint)
    command, push = sensed.command(trim), sensed.thrust_of(trim)
    other = command.with_(rake.command, trim.angles[rake.angle] + 0.02)
    source = sensed.state(trim)
    for _ in range(3):
        sensed.advance(source, command, outside=push)
    turned, same = source.copy(), source.copy()
    turned_outs = [sensed.advance(turned, other, outside=push) for _ in range(6)]
    source_outs = [sensed.advance(source, command, outside=push) for _ in range(6)]
    same_outs = [sensed.advance(same, command, outside=push) for _ in range(6)]
    assert [o.samples for o in source_outs] == [o.samples for o in same_outs]
    # The same instants and the same noise draws, other surge values.
    for a, b in zip(source_outs, turned_outs, strict=True):
        assert [(s.sensor, s.t_sample_s, s.value[1]) for s in a.samples] == [
            (s.sensor, s.t_sample_s, s.value[1]) for s in b.samples]
    assert [s.value[0] for s in source_outs[-1].samples] != [
        s.value[0] for s in turned_outs[-1].samples]


@pytest.mark.gpu
def test_sensor_error_marks_the_state(boat: TrimSetup, trim: hs.Trim) -> None:
    """An error of a sensor in step 1 (after the body made the step): the error comes out, the
    state is faulted with a `SENSOR_STEP_ERROR_KIND` line of step 1, and the flight values equal
    those of a flight with no suite. The `fast` sensor stepped before the error (its samples of
    step 1 are lost); the faulted state, and a copy of it, make no step and run no sensor, so
    no later call gives a sample again or skips one without the fault record."""
    sim = boat.sim
    suite = SensorSuite((ClockSensor("fast", "front_foil"),
                         FailingSensor("broken", "elevator", fail_from_s=DT_S)))
    failing = hs.build(sim.craft, sim.mesh, sim.solve, sensors=suite)
    command, push = sim.command(trim), sim.thrust_of(trim)
    state, base = failing.state(trim), sim.state(trim)
    first = failing.advance(state, command, outside=push)
    assert first.stepped and len(_of(first.samples, "fast")) == 3
    with pytest.raises(RuntimeError, match="a test sensor error"):
        failing.advance(state, command, outside=push)
    assert state.faulted and state.steps == 2
    for _ in range(2):
        sim.advance(base, command, outside=push)
    assert [state[q] for q in VELOCITIES] == [base[q] for q in VELOCITIES]
    assert state.position_m.tobytes() == base.position_m.tobytes()
    assert state.attitude.tobytes() == base.attitude.tobytes()
    for each in (state, state.copy()):
        again = failing.advance(each, command, outside=push)
        assert again.stepped is False and again.samples == () and again.step == 2
        (line,) = [line for line in again.health_lines if line.kind == SENSOR_STEP_ERROR_KIND]
        assert line.step == 1 and line.kind.fault
        assert each.steps == 2


def test_added_sensor_keeps_the_stream() -> None:
    """Sensors design 3: each sensor has its own noise stream from the seed and its name, so the
    samples of `fast` are equal to the bit with a second sensor added before or after it."""
    fast = ClockSensor("fast", "front_foil")
    other = ClockSensor("other", "elevator", period_s=0.0025)
    craft = hs.reference_boat()
    states = [SensorSuite(models, seed=7).make_state(craft)
              for models in ((fast,), (other, fast), (fast, other))]
    found: list[list[Sample]] = [[], [], []]
    for k in range(20):
        trajectory = trajectory_of(_end(k * DT_S), _end((k + 1) * DT_S), np.zeros(6))
        for index, state in enumerate(states):
            found[index] += _of(state.step(trajectory, None), "fast")
    assert len(found[0]) == 50
    assert found[0] == found[1] == found[2]


def test_negative_seed_refused() -> None:
    with pytest.raises(hs.InvalidDefinition, match="seed=-1"):
        SensorSuite((ClockSensor("fast", "front_foil"),), seed=-1)
    assert SensorSuite((ClockSensor("fast", "front_foil"),), seed=0).seed == 0


def test_duplicate_names_refused() -> None:
    with pytest.raises(hs.InvalidDefinition, match="'fast'"):
        SensorSuite((ClockSensor("fast", "front_foil"), ClockSensor("fast", "elevator")))


@pytest.mark.gpu
def test_missing_part_refused(boat: TrimSetup) -> None:
    sim = boat.sim
    suite = SensorSuite((ClockSensor("height", "radar"),))
    with pytest.raises(hs.InvalidDefinition, match="'radar'"):
        hs.build(sim.craft, sim.mesh, sim.solve, sensors=suite)
    with pytest.raises(hs.InvalidDefinition, match="sensors"):
        hs.build(sim.craft, sim.mesh, sim.solve,
                 sensors=(ClockSensor("height", "front_foil"),))  # pyright: ignore[reportArgumentType]


def test_sample_lines_one_per_kind_and_step() -> None:
    """7 INVALID samples of one kind give one line with `number == 7`; another sensor or another
    kind is its own line; a sample with no reason gives no line."""
    note = Kind("a_test_sensor_note")
    samples = (
        *(Sample("r", 0.001 * k, 0.001 * k, 0.0, Status.INVALID, FAKE_KIND) for k in range(7)),
        Sample("r", 0.002, 0.002, 0.0, Status.MEASURED),
        Sample("r", 0.003, 0.003, 0.0, Status.COASTING, note),
        Sample("s", 0.003, 0.003, 0.0, Status.INVALID, FAKE_KIND),
    )
    lines = sample_lines(samples, 4)
    assert [(line.kind, line.subject, line.number, line.step) for line in lines] == [
        (FAKE_KIND, ("r",), 7.0, 4), (note, ("r",), 1.0, 4), (FAKE_KIND, ("s",), 1.0, 4)]
    assert all(line.origin == "step" for line in lines)
    assert sample_lines((), 4) == ()
    with pytest.raises(ValueError, match="reason"):
        sample_lines((Sample("r", 0.0, 0.0, 0.0, Status.INVALID),), 0)


def _end(time_s: float) -> StepEnd:
    return StepEnd(time_s, np.array([6.0 * time_s, 0.0, 0.0]), np.array([1.0, 0.0, 0.0, 0.0]),
                   np.array([6.0, 0.0, 0.0, 0.0, 0.0, 0.0]))


def test_flight_clock_far_from_zero() -> None:
    """A step near 5000 s (the time of a long flight): the fake sensor reads the trajectory at
    the instants of its clock with no error, 2 or 3 instants of period 0.002 s in each step."""
    state: SuiteState = SensorSuite((ClockSensor("fast", "front_foil"),)).make_state(
        hs.reference_boat())
    n = 1_000_000
    count = 0
    for k in range(n, n + 200):
        trajectory = trajectory_of(_end(k * DT_S), _end((k + 1) * DT_S), np.zeros(6))
        samples = state.step(trajectory, None)
        assert len(samples) in (2, 3)
        assert all(trajectory.t_start_s <= s.t_sample_s < trajectory.t_end_s for s in samples)
        assert all(s.value[0] == pytest.approx(6.0, abs=1e-12) for s in samples)
        count += len(samples)
    assert count == 500


class _Outside(Clock):
    """A clock whose instants are two float steps outside the step, at both ends."""

    def times(self, t_start_s: float, t_end_s: float) -> tuple[float, ...]:
        early = math.nextafter(math.nextafter(t_start_s, -math.inf), -math.inf)
        late = math.nextafter(math.nextafter(t_end_s, math.inf), math.inf)
        return (early, late)


def test_clock_times_are_clamped_to_the_step() -> None:
    """Above 8192 s one float step is above the 1e-12 s tolerance of the trajectory: an instant
    two float steps outside the step is clamped to its edge, so the read does not fail."""
    t0 = 9000.0
    trajectory = trajectory_of(_end(t0), _end(t0 + DT_S), np.zeros(6))
    with pytest.raises(ValueError, match="inside the step"):
        trajectory.nu(_Outside(0.002).times(t0, t0 + DT_S)[0])
    times = clock_times(_Outside(0.002), trajectory)
    assert times == (trajectory.t_start_s, trajectory.t_end_s)
    assert all(trajectory.nu(t)[0] == pytest.approx(6.0, abs=1e-12) for t in times)
