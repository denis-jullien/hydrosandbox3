"""The segment table of the wake sum by segment (lever K1 of design 2026-12-07-step-time).

A wake ring has four sides (`wake.WakeBuffer`: side k from corner k to corner k + 1). Two rings
of one wake line have one side on that line, in opposite directions. The sum over the rings
then computes that line two times. The sum by segment (`velocity.launch_wake_induced`) computes
it one time, with the net circulation `gamma[a] - gamma[b]` of the two rings.

The table is made at build from the node identity of the buffer (row, node line, side), not from
positions. It gives the pairs that can be one line:

- Side 2 of row k, strip s and side 0 of row k + 1, strip s. They are one line when the step
  that shed row k came just after the step that shed row k + 1. A step with no shed
  (`nu[0] <= 0`) keeps the rows while the start corners move, so the next shed row and the row
  before it have a gap.
- Side 1 of strip s and side 3 of strip s' in one row are on one trailing line when
  `strip_line[s, 1] == strip_line[s', 0]` (`Layout.strip_line`) and the two strips are of one
  part. A line of two parts stays two segments (the core rule of `kernels._trailing_core` gives
  one radius to a line of one part only). A line that is side 0 or side 1 of more than one
  strip of one part is not one pair: its sides stay segments of their own rings (no real craft
  has such a line; the sum is the same, only slower).

Each other side is a segment of its own ring. A pair is one segment in a sum only when its two
sides are one line in the values of that sum (`velocity.launch_wake_induced`: the form
`pair`, made in the graph from the same corners, radii and parts, before each sum); else the
sum takes its two sides. So the sum is that of the rings, to the last bits. On one line, the
core rule gives the two sides one radius (`kernels.march_wake_core`: the smaller of the two
lengths; `_trailing_core`: the smaller of the two widths, one part only); the flag checks it.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import numpy as np
import warp as wp
from numpy.typing import ArrayLike, NDArray

from hydrosandbox.solver.device.arrays import ints

__all__ = ["WakeSegments", "segment_table", "wake_segments"]


@dataclass(frozen=True, eq=False)
class WakeSegments:
    """The segments of a wake buffer of K = `capacity` rows of S = `strips` rings (made at
    build by `wake_segments`; constant except the work arrays, the last four). M = `count`
    segments, in the order of the rows: all segments of row k come before those of row k + 1.

    - `ring_a` (M,) int32: ring a of each segment (`k * S + s`).
    - `side_a` (M,) int32: the side of ring a (0 to 3, from corner `side_a` to corner
      `side_a + 1`). The segment has the corners of this side.
    - `ring_b` (M,) int32: ring b of a merged segment, or -1 for a segment of one ring. Ring b
      has the same line in the opposite direction: side 3 when `side_a` is 1, side 0 when
      `side_a` is 2. Ring b is in the row of ring a or in the next row.
    - `row` (M,) int32: the row of ring a.
    - `row_end` (K,) int32: the count of segments of rows 0 to k.
    - `pair` (M,) int32: the work array of the form of each segment in a sum: ring b of a pair
      on one line, `-2 - b` for a pair that is not one line, -1 for a segment of one ring
      (`velocity.launch_wake_induced` writes it before each sum, from the values of that sum).
    - `start` (M,) vec4, `end` (M,) vec4, `part` (M,) int32: the work arrays of the record of
      each segment, written with `pair`: the start corner and the circulation (`gamma[a]`, less
      `gamma[b]` for a pair on one line), the end corner and the core radius of side a, and the
      part of ring a (`-1 - part` for a pair that is not one line).
    """

    ring_a: wp.array
    side_a: wp.array
    ring_b: wp.array
    row: wp.array
    row_end: wp.array
    pair: wp.array
    start: wp.array
    end: wp.array
    part: wp.array
    count: int
    capacity: int
    strips: int


def _next_strip(strip_line: NDArray[np.int64], strip_part: NDArray[np.int64]
                ) -> NDArray[np.int64]:
    """For each strip s, the strip s' whose side 0 is on the line of side 1 of s, in the same
    part; -1 for none. A line that is side 0 or side 1 of more than one strip of one part gives
    -1 (no merge: the pair is not one pair; module docstring)."""
    first: dict[tuple[int, int], int] = {}
    count: dict[tuple[int, int, int], int] = {}
    for side in (0, 1):
        for s, (line, part) in enumerate(zip(strip_line[:, side], strip_part, strict=True)):
            key = (int(line), int(part))
            count[(side, *key)] = count.get((side, *key), 0) + 1
            if side == 0:
                first[key] = s

    def single(key: tuple[int, int]) -> bool:
        return count.get((0, *key), 0) <= 1 and count.get((1, *key), 0) <= 1

    return np.array([first.get(key, -1) if single(key := (int(line), int(part))) else -1
                     for line, part in zip(strip_line[:, 1], strip_part, strict=True)],
                    dtype=np.int64)


def segment_table(strip_line: ArrayLike, strip_part: ArrayLike, capacity: int
                  ) -> dict[str, NDArray[np.int64]]:
    """The segment table on the host (module docstring): the arrays `ring_a`, `side_a`,
    `ring_b`, `row` (M,) and `row_end` (K,) of `WakeSegments`, for `strip_line` (S, 2), the node
    line of each strip side, `strip_part` (S,) and K = `capacity` rows. In each row the
    segments are in the order of the strips, then of the sides."""
    lines = np.asarray(strip_line, dtype=np.int64)
    parts = np.asarray(strip_part, dtype=np.int64)
    strips = len(parts)
    if lines.shape != (strips, 2):
        raise ValueError(f"wake_segments: strip_line has the shape {lines.shape}, not "
                         f"{(strips, 2)}")
    if capacity < 1:
        raise ValueError(f"wake_segments: capacity {capacity} is not 1 or more")
    following = _next_strip(lines, parts)
    claimed = np.zeros(strips, dtype=bool)
    claimed[following[following >= 0]] = True
    k = np.arange(capacity, dtype=np.int64)[:, None]
    s = np.repeat(np.arange(strips, dtype=np.int64), 4)[None, :]
    side = np.tile(np.arange(4, dtype=np.int64), strips)[None, :]
    # Side 0 of a row after row 0 is side b of side 2 of the row before it; side 3 of a strip
    # that another strip of its part follows is side b of side 1 of that strip.
    keep = np.where(side == 0, k == 0, np.where(side == 3, ~claimed[s], True))
    ring_a = k * strips + s
    spanwise = np.where(k + 1 < capacity, (k + 1) * strips + s, -1)
    trailing = np.where(following[s] >= 0, k * strips + following[s], -1)
    ring_b = np.where(side == 1, trailing, np.where(side == 2, spanwise, -1))
    row = np.broadcast_to(k, keep.shape)
    return {
        "ring_a": ring_a[keep],
        "side_a": np.broadcast_to(side, keep.shape)[keep],
        "ring_b": ring_b[keep],
        "row": row[keep],
        "row_end": np.cumsum(keep.sum(axis=1)),
    }


def wake_segments(strip_line: ArrayLike, strip_part: ArrayLike, capacity: int,
                  device: Any) -> WakeSegments:
    """The segment table of a wake buffer of `capacity` rows (`segment_table`) on `device`.
    Make it at build: a launch makes no array."""
    table = segment_table(strip_line, strip_part, capacity)
    return WakeSegments(
        ring_a=ints(table["ring_a"], device),
        side_a=ints(table["side_a"], device),
        ring_b=ints(table["ring_b"], device),
        row=ints(table["row"], device),
        row_end=ints(table["row_end"], device),
        pair=wp.zeros(len(table["ring_a"]), dtype=wp.int32, device=device),
        start=wp.zeros(len(table["ring_a"]), dtype=wp.vec4, device=device),
        end=wp.zeros(len(table["ring_a"]), dtype=wp.vec4, device=device),
        part=wp.zeros(len(table["ring_a"]), dtype=wp.int32, device=device),
        count=len(table["ring_a"]),
        capacity=capacity,
        strips=len(np.asarray(strip_part)),
    )
