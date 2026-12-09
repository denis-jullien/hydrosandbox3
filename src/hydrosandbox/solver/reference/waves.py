"""The wave part of the free surface in the reference engine (free-surface design 5.5).

SOURCE `morch1992` eq. 2.2.15, App. A, App. B (also `walree1999` §2.5, `godo2023` §2.8): the
potential of a half-infinite horseshoe vortex under a linearised free surface (deep water,
`k0 = g / U^2`) is I1 + I2 + I3. I1 is the negative image of design 5.2 (`reference.image`), so
this module gives I2 + I3 only, from the universal table of `solver.wave_table` (task 9).

Sources and receivers (design 5.5, global constraints):

- Sources: the spanwise bound segments of the lifting parts that are not struts, except the
  trailing-edge segment. These are the leading segments of the rings (`Layout`: the aft
  segment of a trailing-edge ring is the newest shed vortex, not a bound segment). The lattice
  is a sum of horseshoes: a ring of circulation G is a horseshoe on its front segment (+G) and
  one on its rear segment (-G), and the rear segment of a ring is the front segment of the ring
  behind it. So each source has the net circulation `G_k - G_(k-1)` (`G_(-1) = 0` at the leading
  edge): the map of `WaveSources`. (Algebra of the lattice, no physics.) `godo2023` §2.8: only
  the bound circulation makes waves; each horseshoe has straight trailing legs along the
  `morch1992` x axis.
- Receivers: the collocation points (the matrix and the right side) and the segment middles
  (the loads) of the same parts. Not the free-wake nodes (`godo2023` §2.5.2), not the patch
  triangles of a junction.
- Struts: no wave part as source or receiver (`godo2023` §3.2.1, `chen2018`); they keep the
  image.
- The cut (design 5.3): a dry ring has the circulation 0. A source with two dry rings (or one
  dry ring and none) is left out; a dry ring is not a receiver; a segment middle is a receiver
  when one of its two rings is wet. So no point above the plane enters a pair or a count.

The frame of `morch1992` (`wave_frame`): `x_M` the unit vector of the horizontal onset (the
horizontal part of `-nu[:3]`, made horizontal with the down vector `n` of the pose), `z_M = -n`
(up), `y_M = z_M x x_M`. `U` is the horizontal speed of the body origin through the water and
`k0 = g / U^2`. Below `min_speed_ms` (plan ruling P4) k0 uses that speed, with the line
`WAVE_LOW_SPEED`. A pair enters the table through `a = k0 dx_M`, `b = k0 |dy_M|`, `z' = k0
(d_receiver + d_source)`.

A swept or sideslipping source segment (`_influence`): each Gauss-Legendre station of the
segment keeps its own x and is projected on the plane normal to `x_M`: its length is the length
of the segment in that plane times the weight, its dihedral `beta = atan2(dz_M, dy_M)` (as
`wave_kernel.segment_wave_velocity`). No source: `morch1992` has no sweep; a stated limit. Cost
if wrong: the wave part of a swept or sideslipping foil.

The span points of a pair: `wave_table.SPAN_RULE` (task 9, check W2), from the length of the
segment in the plane normal to `x_M` and the crossflow distance between the receiver and the
mirrored segment middle.

Depth floor (`morch1992` §2.5): a source station or a receiver shallower than `DEPTH_FLOOR_M`
uses that depth. The count is a health line (`WAVE_FLOOR`): the receivers (in the `counts` of
`wave_velocity` and `wave_matrix`) and the sources (`WaveSources.floor`: a source with an end
shallower than the floor). A table read outside the range of the table is clamped and counted
(`WAVE_CLAMPED`). No refusal in a step.
"""

from __future__ import annotations

from collections.abc import MutableMapping
from dataclasses import dataclass
from typing import NamedTuple

import numpy as np
from numpy.typing import NDArray

from hydrosandbox.solver import wave_table
from hydrosandbox.solver.layout import Geometry, Layout
from hydrosandbox.solver.reference.cut import Cut
from hydrosandbox.solver.surface import Pose, depth
from hydrosandbox.solver.wave_table import DEPTH_FLOOR_M, G_MS2, WaveGrid, WaveTable

__all__ = ["WAVE_CLAMPED", "WAVE_FLOOR", "WAVE_LOW_SPEED", "WAVE_PREFIX", "WAVE_UNSTEADY",
           "WaveSetup", "WaveSources", "count_lines", "line_kind", "min_speed_of", "run_line",
           "wave_frame", "wave_lines", "wave_matrix", "wave_sources", "wave_velocity"]

WAVE_PREFIX = "wave part: "
"""The start of each health line of a step of the wave part. A march gives one line for a run of
consecutive steps with a line of the same kind (`line_kind`, `run_line`, `reference.march`)."""

WAVE_FLOOR = (WAVE_PREFIX + "{count} sources or receivers above the depth floor of 1 mm took the "
              "floor (morch1992 §2.5)")
WAVE_CLAMPED = (WAVE_PREFIX + "{count} table reads were outside the range of the wave table and "
                "were read at its end (free-surface design 5.5)")
WAVE_LOW_SPEED = (WAVE_PREFIX + "the horizontal speed is below wave_min_speed_ms={speed:g} m/s; "
                  "k0 uses that speed (plan ruling P4)")
WAVE_UNSTEADY = ("the steady wave part in unsteady motion is a stated limit (free-surface design "
                 "12): the march reads the wave velocity of the circulation of the step before")
"""The build line of each march with `free_surface="wave"` (one line, not one for each step)."""

_FRAME_FLOOR_MS = 1e-12
"""Below this horizontal speed the onset has no direction: `wave_frame` takes the body -x axis
made horizontal (no source)."""


@dataclass(frozen=True, eq=False)
class WaveSetup:
    """The wave part of a run: the table (`wave_table.shared` at build) and the lowest speed of
    k0 in m/s (`Solve.wave_min_speed_ms`, or `min_speed_of` the craft; plan ruling P4)."""

    table: WaveTable
    min_speed_ms: float


class WaveSources(NamedTuple):
    """The wave sources of one step (module docstring). N sources, R rings, M bound segments.

    - `start`, `end` (N, 3): the source segments in body axes (the leading segments of the
      rings, from `Geometry.seg_start` to `Geometry.seg_end`); `middle` (N, 3).
    - `ring`, `source`, `sign` (E,): the map of the ring circulation to the net circulation of
      the sources: source `source[e]` gets `sign[e] * gamma[ring[e]]`. +1 from the ring of the
      segment (its front segment), -1 from the ring ahead of it (the rear segment of that
      ring); a trailing-edge ring has no rear segment.
    - `ring_receiver` (R,): the rings whose collocation point is a receiver.
    - `middle_receiver` (M,): the bound segments whose middle is a receiver.
    - `floor`: the count of sources with an end shallower than the depth floor.
    """

    start: NDArray[np.float64]
    end: NDArray[np.float64]
    middle: NDArray[np.float64]
    ring: NDArray[np.int64]
    source: NDArray[np.int64]
    sign: NDArray[np.float64]
    ring_receiver: NDArray[np.bool_]
    middle_receiver: NDArray[np.bool_]
    floor: int

    def net(self, gamma: NDArray[np.float64]) -> NDArray[np.float64]:
        """The net circulation (N,) of each source from the ring circulation `gamma` (R,)."""
        g = np.asarray(gamma, dtype=np.float64)
        return np.bincount(self.source, weights=self.sign * g[self.ring],
                           minlength=len(self.start))

    def ring_map(self, rings: int) -> NDArray[np.float64]:
        """The map (N, R) of `net` as a dense matrix."""
        out = np.zeros((len(self.start), rings))
        np.add.at(out, (self.source, self.ring), self.sign)
        return out


def wave_sources(layout: Layout, geometry: Geometry, cut: Cut | None, pose: Pose
                 ) -> WaveSources:
    """The sources and the receivers of the wave part at `geometry` (the wet geometry of the
    step) with the cut `cut` (None: no dry ring) at `pose` (module docstring)."""
    rings = len(layout.ring_part)
    strut = np.asarray(layout.strut_parts, dtype=bool)
    wet = np.ones(rings, dtype=bool) if cut is None else ~np.asarray(cut.dry)
    plus, minus = layout.seg_plus, layout.seg_minus
    minus_wet = (minus >= 0) & wet[np.maximum(minus, 0)]
    lifting = ~strut[layout.ring_part[plus]]
    middle_receiver = lifting & (wet[plus] | minus_wet)
    chosen = np.flatnonzero(~layout.seg_chordwise & middle_receiver)
    start, end = geometry.seg_start[chosen], geometry.seg_end[chosen]
    index = np.arange(len(chosen))
    ahead = minus[chosen]
    has = ahead >= 0
    ring = np.concatenate((plus[chosen], ahead[has]))
    source = np.concatenate((index, index[has]))
    sign = np.concatenate((np.ones(len(chosen)), -np.ones(int(np.count_nonzero(has)))))
    shallow = np.minimum(depth(pose, start), depth(pose, end)) < DEPTH_FLOOR_M
    return WaveSources(start, end, 0.5 * (start + end), ring.astype(np.int64),
                       source.astype(np.int64), sign, ~strut[layout.ring_part] & wet,
                       middle_receiver, int(np.count_nonzero(shallow)))


def wave_frame(pose: Pose, nu: NDArray[np.float64], min_speed_ms: float
               ) -> tuple[NDArray[np.float64], float, str | None]:
    """The rotation (3, 3) from body axes to the `morch1992` frame (rows `x_M`, `y_M`, `z_M` in
    body axes), k0 in 1/m and the health line of the low speed (`WAVE_LOW_SPEED`) or None.

    `U` is the horizontal part of the velocity of the body origin `nu[:3]` (the gust does not
    enter; no source). With `U < min_speed_ms`, k0 is `g / min_speed_ms^2` and the line is
    given. With `U` below `_FRAME_FLOOR_MS` the onset has no direction: `x_M` is the body -x
    axis made horizontal (the onset of a forward motion), or the body y axis made horizontal
    when the body x axis is vertical. No source; cost if wrong: the direction of the waves of a
    craft at rest, where k0 is clamped anyway."""
    n = np.asarray(pose.down, dtype=np.float64)
    onset = -np.asarray(nu[:3], dtype=np.float64)
    flat = onset - (onset @ n) * n
    speed = float(np.linalg.norm(flat))
    if speed > _FRAME_FLOOR_MS:
        x = flat / speed
    else:
        x = np.array([-1.0, 0.0, 0.0]) - (-n[0]) * n
        if np.linalg.norm(x) < 1e-6:
            x = np.array([0.0, 1.0, 0.0]) - n[1] * n
        x = x / np.linalg.norm(x)
    z = -n
    frame = np.stack((x, np.cross(z, x), z))
    line = None
    if speed < min_speed_ms:
        speed = min_speed_ms
        line = WAVE_LOW_SPEED.format(speed=min_speed_ms)
    return frame, G_MS2 / (speed * speed), line


def _influence(table: WaveTable, sources: WaveSources, receivers: NDArray[np.float64],
               pose: Pose, frame: NDArray[np.float64], k0: float,
               counts: MutableMapping[str, int]) -> NDArray[np.float64]:
    """The wave velocity (P, N, 3) in body axes at `receivers` (P, 3) of each source with a unit
    net circulation (module docstring). `counts["floor"]` gets the receivers shallower than the
    floor, `counts["clamped"]` the reads out of the range."""
    p = np.asarray(receivers, dtype=np.float64)
    out = np.zeros((len(p), len(sources.start), 3))
    d_r = depth(pose, p)
    counts["floor"] = counts.get("floor", 0) + int(np.count_nonzero(d_r < DEPTH_FLOOR_M))
    counts.setdefault("clamped", 0)
    if not len(p) or not len(sources.start):
        return out
    d_r = np.maximum(d_r, DEPTH_FLOOR_M)
    r_m = p @ frame.T
    segment = (sources.end - sources.start) @ frame.T
    ds = np.hypot(segment[:, 1], segment[:, 2])                # length normal to x_M
    beta = np.arctan2(segment[:, 2], segment[:, 1])
    mid_m = sources.middle @ frame.T
    d_mid = np.maximum(depth(pose, sources.middle), DEPTH_FLOOR_M)
    count = wave_table.span_points(ds[None, :], r_m[:, None, 1] - mid_m[None, :, 1],
                                   -(d_r[:, None] + d_mid[None, :]))
    for n in np.unique(count):
        rec, src = np.nonzero(count == n)
        g, gw = np.polynomial.legendre.leggauss(int(n))
        stations = (sources.start[src][:, None, :] + 0.5 * (g + 1.0)[None, :, None]
                    * (sources.end - sources.start)[src][:, None, :])        # (Q, n, 3)
        s_m = stations @ frame.T
        d_s = np.maximum(depth(pose, stations), DEPTH_FLOOR_M)
        v = wave_table.segment_velocity_from_table(
            table, r_m[rec][:, None, 0] - s_m[..., 0], r_m[rec][:, None, 1] - s_m[..., 1],
            -(d_r[rec][:, None] + d_s), 0.5 * ds[src][:, None] * gw[None, :],
            beta[src][:, None], k0, counts=counts)
        out[rec, src] = v.sum(axis=1)
    return out @ frame                                         # back to body axes


def wave_velocity(table: WaveTable, sources: WaveSources, gamma: NDArray[np.float64],
                  receivers: NDArray[np.float64], pose: Pose, frame: NDArray[np.float64],
                  k0: float, *, receive: NDArray[np.bool_] | None = None
                  ) -> tuple[NDArray[np.float64], dict[str, int]]:
    """The wave velocity (P, 3) in body axes at `receivers` (P, 3) of the sources with the ring
    circulation `gamma` (R,), and the counts `"floor"` (receivers at the depth floor) and
    `"clamped"` (table reads out of the range). `receive` (P,) or None (all): the points that
    are receivers; the others get 0 and are not counted."""
    p = np.asarray(receivers, dtype=np.float64)
    rows = np.ones(len(p), dtype=bool) if receive is None else np.asarray(receive, dtype=bool)
    counts: dict[str, int] = {}
    out = np.zeros((len(p), 3))
    unit = _influence(table, sources, p[rows], pose, frame, k0, counts)
    out[rows] = np.einsum("pnk,n->pk", unit, sources.net(gamma))
    return out, counts


def wave_matrix(table: WaveTable, sources: WaveSources, collocation: NDArray[np.float64],
                normals: NDArray[np.float64], pose: Pose, frame: NDArray[np.float64],
                k0: float, *, receive: NDArray[np.bool_] | None = None,
                counts: MutableMapping[str, int] | None = None) -> NDArray[np.float64]:
    """The wave columns (R, R) of the steady solve: entry (i, j) is the normal velocity at the
    collocation point i of ring j with the unit circulation, through its sources (the map of
    `WaveSources`). `receive` (R,) or None (all): the rings whose row gets the wave part (the
    other rows are 0). `counts` (when given) gets `"floor"` and `"clamped"` as
    `wave_velocity`."""
    c = np.asarray(collocation, dtype=np.float64)
    rows = np.ones(len(c), dtype=bool) if receive is None else np.asarray(receive, dtype=bool)
    made: dict[str, int] = {}
    unit = _influence(table, sources, c[rows], pose, frame, k0, made)
    normal = np.einsum("pnk,pk->pn", unit, np.asarray(normals, dtype=np.float64)[rows])
    out = np.zeros((len(c), len(c)))
    out[rows] = normal @ sources.ring_map(len(c))
    if counts is not None:
        for name, value in made.items():
            counts[name] = counts.get(name, 0) + value
    return out


def wave_lines(sources: WaveSources, counts: MutableMapping[str, int], low: str | None
               ) -> tuple[str, ...]:
    """The health lines of the wave part of a solve or a step: the low speed (`low`), the depth
    floor (the sources and the receivers of `counts["floor"]`) and the clamped reads
    (`count_lines`)."""
    return count_lines(sources.floor + counts.get("floor", 0), counts.get("clamped", 0), low)


def count_lines(floor: int, clamped: int, low: str | None) -> tuple[str, ...]:
    """The health lines of the wave part from the counts: the low speed (`low`, or None),
    `WAVE_FLOOR` with the count of sources and receivers at the depth floor `floor`, and
    `WAVE_CLAMPED` with the count of clamped table reads `clamped` (each line only when its
    count is above 0). The Warp engine gives its counts through its flags."""
    lines = [] if low is None else [low]
    if floor:
        lines.append(WAVE_FLOOR.format(count=floor))
    if clamped:
        lines.append(WAVE_CLAMPED.format(count=clamped))
    return tuple(lines)


def line_kind(text: str) -> tuple[str, int | None] | None:
    """The kind and the count of a health line of the wave part, or None for another text. The
    kind of `WAVE_FLOOR` and `WAVE_CLAMPED` is the text after the count (the count is the first
    word after `WAVE_PREFIX`); the kind of `WAVE_LOW_SPEED` is its text, with no count."""
    if not text.startswith(WAVE_PREFIX):
        return None
    rest = text[len(WAVE_PREFIX):]
    head, _, tail = rest.partition(" ")
    if head.isdigit():
        return tail, int(head)
    return rest, None


def run_line(kind: str, count: int | None, steps: int) -> str:
    """The line (without the step numbers) of a run of `steps` consecutive steps with a line of
    the wave part of the kind `kind` (`line_kind`). `count`: the largest count of one step of
    the run, given as `"up to <count>"` for a run of more than one step; None for a line with no
    count. The largest count of one step has no source (fix round 1 of task 10); the cost if
    wrong: the line shows the worst single step, not the sum over the run."""
    if count is None:
        return WAVE_PREFIX + kind
    return f"{WAVE_PREFIX}{'' if steps == 1 else 'up to '}{count} {kind}"


def min_speed_of(layout: Layout, grid: WaveGrid) -> float:
    """The default of `Solve.wave_min_speed_ms` (plan ruling P4): `wave_table.min_speed_ms` of
    the extents of the craft at rest, in body axes at zero joint angles.

    - Sources: the middles of the leading segments of the parts that are not struts; receivers:
      their collocation points and the middles of all their bound segments (module docstring).
    - `dx`, `dy`: the largest |x| and |y| difference between a receiver and a source (body
      axes: a level craft with no sideslip; a pitch or a sideslip turns the pairs and a pair
      out of the range is clamped and counted).
    - The depth sum: two times the depth of the deepest source or receiver with the highest
      ring corner of the craft (a strut top, or the top of a foil) on the calm plane: the
      lowest ride height of task 9 (`wave_table.CRAFT_EXTENTS`). No source; cost if wrong: a
      craft that flies deeper reads z' clamped (counted).

    A craft with no source gets `wave_table.U_LOW_MS` (nothing reads it)."""
    strut = np.asarray(layout.strut_parts, dtype=bool)
    lifting = ~strut[layout.ring_part[layout.seg_plus]]
    middles = 0.5 * (layout.seg_start + layout.seg_end)
    src = middles[lifting & ~layout.seg_chordwise]
    if not len(src):
        return wave_table.U_LOW_MS
    rec = np.concatenate((layout.collocation[~strut[layout.ring_part]], middles[lifting]))

    def largest(axis: int) -> float:
        return float(max(rec[:, axis].max() - src[:, axis].min(),
                         src[:, axis].max() - rec[:, axis].min()))

    top = float(np.min(np.asarray(layout.corners)[..., 2]))
    deepest = float(max(rec[:, 2].max(), src[:, 2].max())) - top
    return wave_table.min_speed_ms(grid, largest(0), largest(1), 2.0 * max(deepest, 0.0))

