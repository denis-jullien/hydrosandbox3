"""The health line of a part that moves trailing edge first (design 19.29).

The lattice sheds its wake from the trailing edge, with the steady Kutta condition there.
`walree1999` (wake model) takes the criteria of `katz1991` for that condition; two of them:
the angle of attack does not exceed the stall angle, and the velocity normal to the surface at
the trailing edge is small against the speed of advance. When the trailing edge of a strip goes
ahead of its leading edge, the flow at the strip is more than 90 degrees from its chord: the
wake would leave an edge that is not the downstream edge, so the model does not hold. This is a
statement about the model, with no threshold from a measurement. The stall angle, which comes
far before 90 degrees, needs the section tables of stage 3 (design section 11.2 and stage 3).

Measured on the reference boat with the aft yaw joint at +0.35 rad (design 19.28, "Limits"):
at 90.1 and 91.1 degrees the loads are still the normal ones; at 95 to 105 degrees a captive
case gives loads 16 to 2,200 times those of a normal case on the reference, and with
`free_wake_m=None` from about 93 degrees the loads of a march grow step by step (with the
default free wake this was not seen; README, the limits of the free wake). The run goes on
(design section 6, rule 13); the line says that the result is outside the model.

The check is on the host, in fp64, the same for the two engines. For each strip: the chord from
the middle of the leading corners of its first ring (a quarter of a panel aft of the leading
edge, `Layout.corners`) to the middle of its trailing-edge nodes, moved by the joint angles of
the step, and the velocity of the middle of its trailing edge from the body velocities. The
rate of a joint, a flap angle and a gust are not counted. There is no tolerance: with no
forward speed each strip is near 90 degrees, and the parts in the line then follow the sign of
a small angle (design 19.29).
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence

import numpy as np
from numpy.typing import NDArray

from hydrosandbox.handles import Signal
from hydrosandbox.solver.layout import Layout

FLOW_FROM_TRAILING_EDGE = "flow from the trailing edge of {parts}: outside the lattice model"

type Moved = tuple[NDArray[np.float64], NDArray[np.float64]]
"""The chord (S, 3) and the middle of the trailing edge (S, 3) of each strip, body axes."""


class ChordCheck:
    """The strips of a layout that move trailing edge first (module docstring)."""

    def __init__(self, lay: Layout) -> None:
        strips = len(lay.te_ring)
        first = np.empty(strips, dtype=np.int64)
        leading = np.flatnonzero(lay.ring_chord_index == 0)
        first[lay.ring_strip[leading]] = leading
        # The corners 0 and 1 of a ring are its leading corners (`Layout.corners`).
        self._trailing = lay.te_nodes.mean(axis=1)
        self._chord = self._trailing - lay.corners[first, :2].mean(axis=1)
        self._group = lay.ring_group[lay.te_ring]
        self._strip_part = lay.strip_part
        self._names = lay.part_names
        self._layout = lay

    def _moved(self, angles: Mapping[Signal, float], cache: dict[tuple[float, ...], Moved]
               ) -> Moved:
        """The chord and the middle of the trailing edge of each strip at the joint angles of
        `angles`. One frame tree for each set of joint angles; `cache` keeps them for one
        call (a cache on the object would grow with each march)."""
        lay = self._layout
        joints = {signal: float(angles.get(signal, 0.0)) for signal in lay.joint_signals}
        key = tuple(joints.values())
        if key not in cache:
            poses = [lay.frames.motion(frame, joints) for frame in lay.group_frames]
            rotation = np.array([pose.rotation for pose in poses]).reshape(-1, 3, 3)
            position = np.array([pose.position_m for pose in poses]).reshape(-1, 3)
            turn = rotation[self._group]
            chord = np.einsum("sij,sj->si", turn, self._chord)
            trailing = np.einsum("sij,sj->si", turn, self._trailing) + position[self._group]
            cache[key] = (chord, trailing)
        return cache[key]

    def strips(self, nu: NDArray[np.float64], angles: Mapping[Signal, float],
               cache: dict[tuple[float, ...], Moved] | None = None) -> NDArray[np.bool_]:
        """(S,): True for a strip whose trailing edge goes ahead of its leading edge, at the
        body velocities `nu` (6,) and the joint angles `angles` (a missing angle is 0)."""
        chord, trailing = self._moved(angles, {} if cache is None else cache)
        velocity = nu[:3] + np.cross(nu[3:], trailing)
        return np.einsum("si,si->s", velocity, chord) > 0.0

    def parts(self, nu: NDArray[np.float64], angles: Mapping[Signal, float],
              cache: dict[tuple[float, ...], Moved] | None = None) -> tuple[str, ...]:
        """The names of the lifting parts with a strip of `strips`, in the order of the layout.
        No part at rest."""
        found = np.unique(self._strip_part[self.strips(nu, angles, cache)])
        return tuple(self._names[index] for index in found)

    def steps(self, nu: NDArray[np.float64], angles: Sequence[Mapping[Signal, float]]
              ) -> tuple[tuple[str, ...], ...]:
        """`parts` of each step of a march: `nu` (N, 6) and the N mappings `angles`. The poses
        of a set of joint angles are made one time for the march and are not kept after it."""
        cache: dict[tuple[float, ...], Moved] = {}
        return tuple(self.parts(row, step, cache) for row, step in zip(nu, angles, strict=True))


def captive_line(parts: Sequence[str]) -> tuple[str, ...]:
    """The health line of a captive case: none when `parts` is empty."""
    if not parts:
        return ()
    return (FLOW_FROM_TRAILING_EDGE.format(parts=", ".join(parts)),)


def march_lines(steps: Sequence[Sequence[str]]) -> tuple[str, ...]:
    """The health lines of a march from the parts of each step (`ChordCheck.steps`): one line
    `"steps <first> to <last>: ..."` (or `"step <n>: ..."`) for each run of consecutive steps
    with the same parts, as the lines of the march say a run of steps."""
    lines: list[str] = []
    start = 0
    for number in range(1, len(steps) + 1):
        if number < len(steps) and tuple(steps[number]) == tuple(steps[start]):
            continue
        if steps[start]:
            last = number - 1
            said = f"step {start}" if last == start else f"steps {start} to {last}"
            lines.append(f"{said}: " + FLOW_FROM_TRAILING_EDGE.format(
                parts=", ".join(steps[start])))
        start = number
    return tuple(lines)
