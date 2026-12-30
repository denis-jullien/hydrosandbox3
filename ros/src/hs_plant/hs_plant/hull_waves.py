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
        self._sum: Values | None = None
        self._place = np.zeros((0, 4))
        self._shown = False

    @property
    def active(self) -> bool:
        """A force waits for a message, or the page has one that must end."""
        return self._sum is not None or self._shown

    def add(self, hulls: Mapping[str, HullContact]) -> None:
        """The forces of one step."""
        wet = [bool(h.place.any()) for h in hulls.values()]
        if not any(wet):
            return
        lift = np.concatenate([_pairs(h.extra_lift_n) for h in hulls.values()])
        place = np.concatenate([_places(h) for h in hulls.values()])
        if self._sum is None:
            self._sum, self._place = lift, place
        else:
            self._sum = self._sum + lift
            now = np.concatenate([np.full(len(_pairs(h.extra_lift_n)), on)
                                  for h, on in zip(hulls.values(), wet, strict=True)])
            self._place = np.where(now[:, None], place, self._place)

    def take(self) -> tuple[Values, Values]:
        """The values of a message: the forces (V,) and their places (V, 4: point, width)."""
        total, place = self._sum, self._place
        self.clear()
        if total is None:
            return np.zeros(0), np.zeros((0, 4))
        self._shown = True
        on = total != 0.0
        return total[on] / self._steps, place[on]


def _pairs(values: Values) -> Values:
    return np.add.reduceat(values, np.arange(0, len(values), PER_VALUE))


def _places(hull: HullContact) -> Values:
    count = _pairs(np.ones(len(hull.place)))
    place = np.stack([_pairs(column) / count for column in hull.place.T], axis=1)
    if len(hull.place) > 1:
        length = np.linalg.norm(hull.place[-1, :3] - hull.place[0, :3]) / (len(hull.place) - 1)
        place[:, 3] = np.maximum(place[:, 3], 2 * PER_VALUE * length)
    return place
