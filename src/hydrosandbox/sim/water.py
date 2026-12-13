"""The water of a step (design 19.45, `GLOSSARY.md`): what the water is at one flow step: where
its surface is and how it moves. It is calm water or a gust (each with a plane or with no plane),
or a sea step. The engine seam takes it as one value.

Three cases. `Calm` is calm water, with a plane or with none. `GustStep` is a gust and the
place of the body origin in the water axes at the step. `SeaStep` is the sea of one step (it has
its own plane). `solver_arguments` gives the four values that a solver step takes:
`(gust, shift_m, pose, sea)`.

With these cases, two rules cannot be written: a gust and a sea in one step, and a pose that is
not the plane of the sea step.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from numpy.typing import NDArray

from hydrosandbox.case.cases import SineGust
from hydrosandbox.solver.sea_step import SeaStep
from hydrosandbox.solver.surface import Pose


@dataclass(frozen=True, eq=False)
class Calm:
    """Calm water. `plane`: the pose of the calm plane, or None for no plane."""

    plane: Pose | None


@dataclass(frozen=True, eq=False)
class GustStep:
    """A gust at one step. `shift_m` (3,): the body origin in the water axes at the step."""

    gust: SineGust
    shift_m: NDArray[np.float64]
    plane: Pose | None

    def __post_init__(self) -> None:
        if np.shape(self.shift_m) != (3,):
            raise ValueError(
                f"GustStep: shift_m must have shape (3,), got {np.shape(self.shift_m)}")


type Water = Calm | GustStep | SeaStep


def solver_arguments(
    water: Water,
) -> tuple[SineGust | None, NDArray[np.float64] | None, Pose | None, SeaStep | None]:
    """`(gust, shift_m, pose, sea)` for a solver step."""
    match water:
        case Calm(plane=plane):
            return None, None, plane, None
        case GustStep(gust=gust, shift_m=shift_m, plane=plane):
            return gust, shift_m, plane, None
        case SeaStep():
            return None, None, water.plane, water
        case _:
            raise TypeError(
                f"a {type(water).__name__} is not a water of a step: give `Calm(pose)`, a "
                "`GustStep` or a `SeaStep`")
