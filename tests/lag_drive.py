"""The drive of the tests (`hydrosandbox.plant.drive.Drive`): each thing follows its reference
with a first-order lag. `tests/plant` and `ros/tests` use it.

`LagDrive` writes down its calls and gives the constant signal `"p"` = 1.0. The law is the
expression of `hydrosandbox.sim.actuators.first_order`, so a craft with this drive can fly the
bits of the craft with the actuators. `DriveMaker` is the function of `Run(drive=...)`: it keeps
each drive that it makes.
"""

import math
from collections.abc import Callable, Mapping

from hydrosandbox.plant import DriveStep


class LagDrive:
    """A drive of `things` with one time constant for all (0.1 s: a test value, no source).

    `starts`: the angles and the loads of each call of `start`. `steps`: the references, the
    loads and the time step of each call of `step`. `closed`: the count of calls of `close`."""

    def __init__(self, things: tuple[str, ...], time_constant_s: float = 0.1) -> None:
        self.things = things
        self.time_constant_s = time_constant_s
        self.starts: list[tuple[dict[str, float], dict[str, float]]] = []
        self.steps: list[tuple[dict[str, float], dict[str, float], float]] = []
        self.closed = 0
        self.angles: dict[str, float] = {}

    def start(self, angles: Mapping[str, float], loads: Mapping[str, float]) -> DriveStep:
        self.starts.append((dict(angles), dict(loads)))
        self.angles = dict(angles)
        return DriveStep(self.angles, {"p": 1.0})

    def step(self, references: Mapping[str, float], loads: Mapping[str, float],
             dt_s: float) -> DriveStep:
        self.steps.append((dict(references), dict(loads), dt_s))
        self.angles = {
            name: held + (self.angles[name] - held) * math.exp(-dt_s / self.time_constant_s)
            for name, held in references.items()
        }
        return DriveStep(self.angles, {"p": 1.0})

    def close(self) -> None:
        self.closed += 1


class DriveMaker[D: LagDrive]:
    """Makes a drive at each call with `make` and keeps it in `made`. `Run` makes the first one
    for its check, so the drives of the plants are `made[1:]`."""

    def __init__(self, make: Callable[[], D]) -> None:
        self._make = make
        self.made: list[D] = []

    def __call__(self) -> D:
        self.made.append(self._make())
        return self.made[-1]
