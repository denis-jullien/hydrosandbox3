"""The hull forces of `/fcs/view/loads` (desk hull waves design, section 5): the forces of the
steps between two messages, as one mean force for the time until the next message, so that the
page puts the full impulse on the water."""

import math
from collections.abc import Mapping

import numpy as np
from numpy.typing import NDArray

from hydrosandbox import HullContact

HULL_PERIOD_S = 0.020
"""The sim time between two messages with a hull in the water (a choice: a touch is short)."""
PER_VALUE = 2  # stations of one value

Values = NDArray[np.float64]


class HullWaves:
    """The sum of the hull forces since the last message. `add` each step, `take` for a message."""

    def __init__(self, dt_s: float) -> None:
        self._steps = max(1, math.ceil(HULL_PERIOD_S / dt_s - 0.5))
        self.period_s = self._steps * dt_s
        self.clear()

    def clear(self) -> None:
        """No force is left and the page has none (a reset, a topic with no reader)."""
        self._sums: dict[str, tuple[Values, HullContact]] = {}
        self._shown = False

    @property
    def active(self) -> bool:
        """A force waits for a message, or the page has one that must end."""
        return bool(self._sums) or self._shown

    def add(self, hulls: Mapping[str, HullContact]) -> None:
        """The forces of one step."""
        for name, hull in hulls.items():
            if hull.place.any():  # in the water
                old = self._sums.get(name)
                lift = hull.extra_lift_n if old is None else old[0] + hull.extra_lift_n
                self._sums[name] = (lift, hull)

    def take(self) -> tuple[Values, Values]:
        """The values of a message: the forces (V,) and their places (V, 4: point, width), those of
        the last step of each hull in the water."""
        sums = list(self._sums.values())
        self.clear()
        if not sums:
            return np.zeros(0), np.zeros((0, 4))
        self._shown = True
        total = np.concatenate([_pairs(lift) for lift, _ in sums])
        place = np.concatenate([_places(hull) for _, hull in sums])
        on = total != 0.0
        return total[on] / self._steps, place[on]


def _pairs(values: Values) -> Values:
    return np.add.reduceat(values, np.arange(0, len(values), PER_VALUE))


def _places(hull: HullContact) -> Values:
    at = np.arange(0, len(hull.place), PER_VALUE)
    count = np.minimum(PER_VALUE, len(hull.place) - at)
    place = np.add.reduceat(hull.place, at, axis=0) / count[:, None]
    if len(hull.place) > 1:
        length = np.linalg.norm(hull.place[-1, :3] - hull.place[0, :3]) / (len(hull.place) - 1)
        place[:, 3] = np.maximum(place[:, 3], 2 * PER_VALUE * length)
    return place
