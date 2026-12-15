"""The sea fade of the plant (ROS node design 5.1, "Sea change"): a change of sea is a weighted
sum of the old and the new sea, so the surface of the water has no jump.

`joined` makes one `Sea` from seas with weights: the table of each sea, scaled by its weight, in
one table. `Fade` is the change from an old sea to a new sea, with a linear weight over
`length_s`. Both refuse a table of more than `SEA_ROWS` components (the rows of the solver
step) and seas of different depths, with `InvalidDefinition` (field `sea`).
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass

import numpy as np

from hydrosandbox._checks import refused
from hydrosandbox._site import caller_site
from hydrosandbox.sea import Sea
from hydrosandbox.solver.sea_step import SEA_ROWS

__all__ = ["Fade", "joined"]


def joined(parts: Sequence[tuple[Sea | None, float]]) -> Sea | None:
    """One sea from `(sea, factor)` parts: each sea scaled by its factor, in one table.

    A part with no sea or with a factor 0 is left out. Nothing left: None. Refused
    (`InvalidDefinition`, field `sea`): more than `SEA_ROWS` components, and seas that have
    different depths (`Sea.depth_m`).
    """
    site = caller_site()
    seas = [sea.scaled(factor) for sea, factor in parts if sea is not None and factor != 0.0]
    if not seas:
        return None
    counts = [len(sea) for sea in seas]
    if sum(counts) > SEA_ROWS:
        raise refused("sea fade", f"the seas have {' + '.join(map(str, counts))} = "
                      f"{sum(counts)} components; give at most {SEA_ROWS}", site, field="sea")
    depths = {sea.depth_m for sea in seas}
    if len(depths) != 1:
        raise refused("sea fade", f"the seas have different depths {sorted(map(str, depths))}; "
                      "give seas of one depth", site, field="sea")
    return Sea.from_table(
        np.concatenate([sea.amplitude_m for sea in seas]),
        np.concatenate([sea.omega_rads for sea in seas]),
        np.concatenate([sea.toward_rad for sea in seas]),
        np.concatenate([sea.phase_rad for sea in seas]),
        depth_m=seas[0].depth_m,
    )


@dataclass(frozen=True)
class Fade:
    """The change from `old` to `new` (None: no sea) from `start_s` over `length_s`.

    The weight of the new sea is linear from 0 at `start_s` to 1 at `start_s + length_s`; that of
    the old sea is the rest. `length_s` 0 gives the new sea at once. The two seas are checked at
    once as `joined` checks them (a sum of more than `SEA_ROWS` components, different depths).
    """

    old: Sea | None
    new: Sea | None
    start_s: float
    length_s: float

    def __post_init__(self) -> None:
        site = caller_site()
        if not (math.isfinite(self.start_s) and math.isfinite(self.length_s)
                and self.length_s >= 0.0):
            raise refused("sea fade", f"start_s={self.start_s!r} and length_s={self.length_s!r} "
                          "must be finite and length_s must be >= 0", site, field="sea")
        joined(((self.old, 1.0), (self.new, 1.0)))

    def _weight(self, time_s: float) -> float:
        if self.length_s == 0.0:
            return 1.0
        return min(1.0, max(0.0, (time_s - self.start_s) / self.length_s))

    def at(self, time_s: float) -> Sea | None:
        """The sea at `time_s`: `old` times (1 - f) and `new` times f, f linear from 0 to 1."""
        weight = self._weight(time_s)
        return joined(((self.old, 1.0 - weight), (self.new, weight)))

    def done(self, time_s: float) -> bool:
        """True from the end of the fade."""
        return time_s >= self.start_s + self.length_s

    def changed(self, new: Sea | None, time_s: float) -> Fade:
        """A fade from the sea of this fade at `time_s` to `new`, from `time_s`, with the same
        length (no jump). Refused as `joined` refuses; this fade then goes on."""
        return Fade(self.at(time_s), new, time_s, self.length_s)
