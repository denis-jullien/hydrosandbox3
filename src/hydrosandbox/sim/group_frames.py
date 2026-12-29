"""The place of the groups of a layout at the joint angles of a step (host, fp64)."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

import numpy as np
from numpy.typing import NDArray

from hydrosandbox.handles import Signal
from hydrosandbox.solver.layout import Layout

Array = NDArray[np.float64]


class GroupFrames:
    """The rotation and the position of each group of `lay`. It keeps the answer of the last joint
    angles: most steps of a flight move no joint."""

    def __init__(self, lay: Layout) -> None:
        self._lay = lay
        self._last: tuple[tuple[float, ...], tuple[Array, Array]] | None = None

    def at(self, angles: Mapping[Signal, float]) -> tuple[Array, Array]:
        """The rotation (G, 3, 3) and the position (G, 3) of each group at the joint angles of
        `angles` (a missing angle is 0)."""
        lay = self._lay
        key = tuple(float(angles.get(s, 0.0)) for s in lay.joint_signals)
        if self._last is None or self._last[0] != key:
            joints = dict(zip(lay.joint_signals, key, strict=True))
            made: list[Any] = [lay.frames.motion_arrays(f, joints) for f in lay.group_frames]
            self._last = (key, (np.array([m[0] for m in made]), np.array([m[1] for m in made])))
        return self._last[1]
