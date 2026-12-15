"""The sensor suite: the sensor models of a simulator and their state in a flight (sensors design,
sections 6.1, 6.2, 6.7, 6.8 and 7a, call 1).

- `SensorModel`: the settings of one sensor (a protocol). It names the part of the craft that it
  reads and makes the state of the sensor for one flight.
- `SensorState`: the state of one sensor in a flight (a protocol): one call per step.
- `SensorSuite`: the models of a simulator and the seed of their noise (`hs.build(...,
  sensors=...)`). It is not part of the craft: the layer ids and the identity of the simulator do
  not change.
- `SuiteState`: the states of all the sensors of one flight. `State` keeps it, `State.copy`
  copies it.
- `clock_times`: the instants of a clock in a step, clamped to the step.
- `sample_lines`: the health lines of the samples of one step.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Protocol

from hydrosandbox._checks import refused
from hydrosandbox._site import caller_site
from hydrosandbox.definition.craft import Craft
from hydrosandbox.health import HealthLine, Kind, at_step
from hydrosandbox.sea import Sea
from hydrosandbox.sensors.element import Clock, Sample, Status
from hydrosandbox.sensors.trajectory import StepTrajectory


class SensorState(Protocol):
    """The state of one sensor in one flight."""

    def step(self, trajectory: StepTrajectory, sea: Sea | None) -> tuple[Sample, ...]:
        """Sample the step `trajectory` (and `sea`, None in calm water) at the instants of the
        clock of the sensor, and give the samples whose `t_available_s` is in the step, in order
        of `t_available_s`."""
        ...

    def copy(self) -> SensorState:
        """A copy that does not share a changing value (queue, noise stream, filter) with this
        state."""
        ...


class SensorModel(Protocol):
    """The settings of one sensor. `name`: the name of the sensor in its samples (unique in a
    suite); `part`: the name of the part of the craft that the sensor reads. `make_state(craft,
    seed)`: the state of the sensor at the start of a flight. For its noise the state uses
    `NoiseSource(seed, name)`: each sensor has its own stream, so a sensor that is added does
    not change the samples of another."""

    @property
    def name(self) -> str: ...

    @property
    def part(self) -> str: ...

    def make_state(self, craft: Craft, seed: int) -> SensorState: ...


@dataclass(frozen=True)
class SensorSuite:
    """The sensor models of a simulator (`hs.build(..., sensors=suite)`) and the seed of their
    noise. Refused (`InvalidDefinition`): a seed that is not an `int` or is less than 0 (NumPy
    `SeedSequence` takes no negative entropy; as `hs.Sea`), a sensor name given two times.
    `hs.build` refuses a suite with a model whose part is not a part of the craft."""

    models: tuple[SensorModel, ...]
    seed: int = 0

    def __post_init__(self) -> None:
        site = caller_site()
        object.__setattr__(self, "models", tuple(self.models))
        if type(self.seed) is not int:
            raise refused("sensor suite", f"seed={self.seed!r} is not an int; give an int",
                          site, field="seed", value=self.seed)
        if self.seed < 0:
            raise refused("sensor suite", f"seed={self.seed!r} is less than 0; give an int >= 0",
                          site, field="seed", value=self.seed)
        names: set[str] = set()
        for model in self.models:
            if model.name in names:
                raise refused(
                    "sensor suite",
                    f"the sensor name {model.name!r} is given two times; give each sensor its own "
                    "name", site, field="models", name=model.name)
            names.add(model.name)

    def missing_parts(self, craft: Craft) -> tuple[tuple[str, str], ...]:
        """The (sensor name, part name) of each model whose part is not a part of `craft`."""
        parts = {part.name for part in craft.parts}
        return tuple((model.name, model.part) for model in self.models
                     if model.part not in parts)

    def make_state(self, craft: Craft) -> SuiteState:
        """The state of the suite at the start of a flight of `craft`: each model makes its state
        with the seed of the suite."""
        return SuiteState(tuple(model.make_state(craft, self.seed) for model in self.models))


class SuiteState:
    """The states of the sensors of one flight, in the order of the models of the suite."""

    def __init__(self, states: tuple[SensorState, ...]) -> None:
        self._states = states

    def step(self, trajectory: StepTrajectory, sea: Sea | None) -> tuple[Sample, ...]:
        """The samples of all the sensors that become available in the step, sorted by
        `(t_available_s, sensor)`."""
        found = [sample for state in self._states for sample in state.step(trajectory, sea)]
        found.sort(key=lambda sample: (sample.t_available_s, sample.sensor))
        return tuple(found)

    def copy(self) -> SuiteState:
        """A copy whose sensors do not share a changing value with this one."""
        return SuiteState(tuple(state.copy() for state in self._states))


def clock_times(clock: Clock, trajectory: StepTrajectory) -> tuple[float, ...]:
    """The instants of `clock` in the step of `trajectory`, each clamped to
    `[t_start_s, t_end_s]`. The clamp keeps a read of the trajectory at a clock instant inside the
    step when a float error puts the instant outside by more than the tolerance of the trajectory
    (1e-12 s; one float step is above it at times above 8192 s)."""
    t_start, t_end = trajectory.t_start_s, trajectory.t_end_s
    return tuple(min(max(t, t_start), t_end) for t in clock.times(t_start, t_end))


def sample_lines(samples: Sequence[Sample], step: int) -> tuple[HealthLine, ...]:
    """The health lines of the samples of the step `step` (sensors design 7a, call 4): one line
    for each sensor and reason (`Sample.reason`), with the count of its samples in `number`
    and the sensor name as its subject; the lines in the order of their first sample. A sample
    with no reason gives no line. An `INVALID` sample with no reason is a fault of the sensor
    code: `ValueError`."""
    counts: dict[tuple[str, Kind], int] = {}
    for sample in samples:
        if sample.reason is None:
            if sample.status is Status.INVALID:
                raise ValueError(f"the INVALID sample of the sensor {sample.sensor!r} at "
                                 f"{sample.t_sample_s} s has no reason: give a health kind")
            continue
        key = (sample.sensor, sample.reason)
        counts[key] = counts.get(key, 0) + 1
    lines = [
        kind.line(f"the sensor {sensor!r} gave {count} samples for the reason {kind.name} in "
                  "this step", subject=(sensor,), number=float(count))
        for (sensor, kind), count in counts.items()
    ]
    return at_step(lines, step)
