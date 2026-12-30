"""The parameters of the sea node `hs_sea` and the sea that they make (live desk design 7.4), with
no ROS package.

`SPECS` holds each parameter: its default, its text, its range and unit, or its choices. The seas
are those of the core: `hs.Sea.regular`, or `hs.Sea.of` with a `hs.WindSea` (the group `waves`) and
a `hs.Swell` (the group `swell`). A height of 0 leaves the system out. The peak factor and the
counts of frequencies and directions are the defaults of the core: 225 waves for one system with a
spread.

The ranges have no source: they are choices. 3 m is above the 2 m sea in which the POC must fly, and
12 s is above the peak periods of 4 to 10 s of the Valencia buoy.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

import hydrosandbox as hs

__all__ = ["CALM", "REGULAR", "SPECS", "SPECTRUM", "UNCHANGED", "Spec", "make_sea"]

UNCHANGED, CALM, REGULAR, SPECTRUM = "unchanged", "calm", "regular", "spectrum"
"""The choices of the parameter `sea`."""


@dataclass(frozen=True)
class Spec:
    """One parameter: `default` (its type is that of the parameter), `text` (the description), and
    the range `low` to `high` with its `unit`, or the `choices` of a text."""

    default: float | int | str
    text: str
    low: float = 0
    high: float = 0
    unit: str = ""
    choices: tuple[str, ...] = ()


_FROM = ("compass direction that the {} come from (0: from north). The Sea card shows where they "
         "go to: 180 deg more")
_SPREAD = ("spread of the directions: s_max of Goda; a larger value is narrower ({}); 0: all waves "
           "go in one direction")
SPECS: Mapping[str, Spec] = {
    "sea": Spec(UNCHANGED, "unchanged: this node sends nothing and the plant keeps its sea; "
                           "calm: no waves; regular: one wave (group waves); spectrum: a wind "
                           "sea (group waves) and a swell (group swell)",
                choices=(UNCHANGED, CALM, REGULAR, SPECTRUM)),
    "seed": Spec(1, "the same number gives the same sea (spectrum only)", 0, 999),
    "waves.height": Spec(0.3, "height of the wave (regular) or significant height of the wind "
                              "sea (spectrum); 0: none", 0.0, 3.0, "m"),
    "waves.period": Spec(2.5, "period (regular) or peak period (spectrum)", 1.0, 12.0, "s"),
    "waves.from": Spec(0.0, _FROM.format("waves"), 0.0, 360.0, "°"),
    "waves.s_max": Spec(10.0, _SPREAD.format("10: a wind sea") + " (spectrum only)", 0.0, 100.0),
    "swell.height": Spec(0.0, "significant height of the swell (spectrum only); 0: no swell",
                         0.0, 3.0, "m"),
    "swell.period": Spec(6.0, "peak period of the swell", 1.0, 12.0, "s"),
    "swell.from": Spec(40.0, _FROM.format("swell waves"), 0.0, 360.0, "°"),
    "swell.s_max": Spec(25.0, _SPREAD.format("25: a swell from near, 75: from far"), 0.0, 100.0),
}


def make_sea(values: Mapping[str, Any], depth_m: float | None) -> hs.Sea | None:
    """The sea of the parameter `values` in water of `depth_m` (None: deep), or None for calm water.
    `UNCHANGED` gives the sea of `SPECTRUM`: the node uses it to check the values only. Raises the
    `HsError` of the core for a sea that it refuses."""
    kind = values["sea"]
    if kind == CALM:
        return None
    if kind == REGULAR:
        if values["waves.height"] == 0.0:
            return None
        return hs.Sea.regular(height_m=values["waves.height"], period_s=values["waves.period"],
                              from_deg=values["waves.from"], depth_m=depth_m)
    systems = [system(values[f"{group}.height"], values[f"{group}.period"],
                      from_deg=values[f"{group}.from"], s_max=values[f"{group}.s_max"] or None)
               for group, system in (("waves", hs.WindSea), ("swell", hs.Swell))
               if values[f"{group}.height"] > 0.0]
    return hs.Sea.of(*systems, seed=values["seed"], depth_m=depth_m) if systems else None
