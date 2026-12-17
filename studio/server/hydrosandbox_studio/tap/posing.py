"""The posing of the tap with the core (design 6.2, 7.1 and 8.3 of the live desk): the frames of
the craft file at the angles of the plant, the calm-water plane in body axes, and the match of
the craft of the plant and the craft file.
"""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from typing import Any

import numpy as np
from numpy.typing import ArrayLike, NDArray

import hydrosandbox as hs
from hydrosandbox.sim.body import rotation

Vector3 = tuple[float, float, float]

NOT_AN_ANGLE = "not an angle of the craft file"
"""Why a name of the actuator state is not posed: the craft file has no such angle."""
NOT_FINITE = "not a finite number"
"""Why an angle is not posed: its value is NaN or infinite."""
NO_CRAFT = "the tap has no craft loaded yet"
"""The reason of the match `unknown` when no craft is loaded (design 12.4)."""


class Posed:
    """The frames of one craft, posed by the angles of the plant with `hs.export.frame_motion`.

    A name that the craft does not know as an angle, a value that is not finite, and a value
    that the core refuses (`LooksLikeDegrees`) are not posed: the other angles still are, and
    `dropped` tells why for each such name. The plant's craft can have a thing that the file
    has not when the match is `same` by the shape and the mechanism only.
    """

    def __init__(self, craft: hs.Craft) -> None:
        self._craft = craft
        self._angles = frozenset(str(signal) for signal in craft.signals()
                                 if signal.name == "angle")
        self._frames = list(hs.export.frame_motion(craft, {}))
        self._dropped: dict[str, str] = {}

    @property
    def frames(self) -> list[str]:
        """The frame names (`Frame.name`), in the order of the arrays of `pose`."""
        return list(self._frames)

    @property
    def dropped(self) -> Mapping[str, str]:
        """Each name that was not posed the last time it came, with the reason (a name goes
        from here when a later pose uses it)."""
        return dict(self._dropped)

    def pose(self, angles: Mapping[str, float]
             ) -> tuple[NDArray[np.float32], NDArray[np.float32], list[str]]:
        """The rotations (n, 3, 3) f4 and the positions (n, 3) f4 of the frames of `frames` at
        the angles `angles` ("<thing>.angle" in rad; other names are not posed), and the names
        of the posed angle signals outside their travel (`hs.export.outside`). A name that the
        core refuses (`UnknownKeys`, `LooksLikeDegrees`) is not posed; the others still are."""
        used: dict[str, float] = {}
        for name, value in angles.items():
            if name not in self._angles:
                self._dropped[name] = NOT_AN_ANGLE
            elif not math.isfinite(value):
                self._dropped[name] = NOT_FINITE
            else:
                used[name] = float(value)
        while True:
            try:
                moved = hs.export.frame_motion(self._craft, used)
                outside = hs.export.outside(self._craft, used)
                break
            except (hs.UnknownKeys, hs.LooksLikeDegrees) as error:
                refused = _refused(error)
                if not refused or not refused <= set(used):
                    raise
                for name in refused:
                    self._dropped[name] = error.message
                    del used[name]
        for name in used:
            self._dropped.pop(name, None)
        rotations = np.array([moved[name][0] for name in self._frames], dtype=np.float32)
        positions = np.array([moved[name][1] for name in self._frames], dtype=np.float32)
        return rotations.reshape(-1, 3, 3), positions.reshape(-1, 3), list(outside)


def _refused(error: hs.HsError) -> set[str]:
    """The angle names that the core refused in `error`: `data["unknown"]` of `UnknownKeys`,
    `data["name"]` of `LooksLikeDegrees`."""
    if isinstance(error, hs.UnknownKeys):
        unknown = error.data.get("unknown")
        return {str(name) for name in unknown} if isinstance(unknown, list) else set()
    name = error.data.get("name")
    return {str(name)} if name is not None else set()


def water(quaternion_wxyz: ArrayLike, position_ned_m: Sequence[float]
          ) -> tuple[Vector3, float]:
    """The calm-water plane `n . x = offset_m` in body axes (design 8.3): `n = R^T e_z` with `R`
    the rotation body to NED of the core, and `offset_m = -p_z`."""
    normal = rotation(np.asarray(quaternion_wxyz, dtype=np.float64)).T @ np.array([0.0, 0.0, 1.0])
    return (float(normal[0]), float(normal[1]), float(normal[2])), -float(position_ned_m[2])


def match(run: Mapping[str, Any], ids: hs.CraftIds | None) -> tuple[str, str | None]:
    """The match of the craft of the plant (the ids of the `PlantRun` record `run`) and the
    craft file (`ids`, None: no craft loaded) on the shape and the mechanism (design 7.1):
    `("same", None)`, `("other", <the layers that differ>)` or `("unknown", NO_CRAFT)`."""
    if ids is None:
        return "unknown", NO_CRAFT
    differ = [layer for layer, key in (("shape", "shape_id"), ("mechanism", "mechanism_id"))
              if run.get(key) != getattr(ids, layer)]
    if not differ:
        return "same", None
    if len(differ) == 2:
        return "other", "the shape and the mechanism differ"
    return "other", f"the {differ[0]} differs"
