"""Vortex lattice of a lifting part: panels on the mean surface and their vortex rings.

The panel corners (`nodes`) are on the mean surface of the station rule
(`hydrosandbox.mesh.stations`), in body axes at zero joint angles: the section coordinates as
the part gives them (`hydrosandbox.definition.parts`, "Part coordinates"). The frame of the part
moves the lattice (`FrameTree.motion`); this module applies no motion.

Ring and collocation placement (`katz1991` §12.3): the leading segment of the vortex ring of a
panel is on the quarter-chord line of the panel; the collocation point is the centre of the
three-quarter-chord line of the panel. So each ring node is the panel node moved aft by a
quarter of its local panel chord. The ring of the last panel ends a quarter panel chord behind
the trailing edge.

Normal of a ring (`katz1991` §11.1.1, Eq. (11.3); `walree1999` eq. 2.53): the normal of the mean
surface at the collocation point. It is the diagonal normal of the aft half of the panel: the
quadrilateral with its corners on the mean surface at the middle and at the aft edge of the
panel, on the two strip edges. The centre of this quadrilateral has the chord and span position of
the collocation point, so the normal is a centred difference of the mean surface about that point;
it gives the exact slope of a parabolic camber line. The normal of the flat panel has the slope at
the middle of the panel: for a parabolic camber line of camber `f/c` and `N` chordwise rings, the
two normals differ by `2 (f/c) / N` radians at most. The one normal array is also the direction of
the unsteady force term `rho dGamma/dt A n` (design 9.2).

Chordwise edges: uniform, as `walree1999` §5.2 ties the time step to the chordwise panel. With
flaps, the hinge is an edge: `n_fore` uniform panels from the leading edge to the hinge and
`N - n_fore` uniform panels from the hinge to the trailing edge.

Spanwise edges (`walree1999` §2.5, after Hough 1976; design 19.11, item 1a): break points at the
sections and at the flap ends. Each end of the part (`eta` 0 and 1, the first and the last
section) is a free tip when the part plan has `tip_inset` above 0; `MeshPlan.for_vessel` gives
0.25 to a foil and 0 to a strut (a choice so that the gate `junction_clearance` sees a strut
foot; no source gives a rule for the end of a part at a junction; design 19.11, item 1a). In
each segment between two break points the strips have one width. A
segment of length `L` with `n` strips and `t` free tips (0, 1 or 2) has the strip width
`w = L / (n + t * tip_inset)`; `n` is the smallest count, 1 or more, for which `w` is not wider
than `max_ring_aspect` times the mean ring chord of the part. At a free tip the outermost ring
edge is `tip_inset * w` inside the tip: the free tip width of the source. A break point inside
the span is a ring edge.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from itertools import pairwise

import numpy as np
from numpy.typing import ArrayLike, NDArray

from hydrosandbox._checks import refused
from hydrosandbox.definition.parts import Flap, Foil, LiftingPart
from hydrosandbox.mesh.plan import (
    PartPlan,
    mean_chord_m,
    part_owner,
    segment_lengths_m,
    station_eta,
)
from hydrosandbox.mesh.stations import mean_surface

SAME_ETA = 1e-9
"""Two break points nearer than this in `eta` are one break point."""

STRIP_LIMIT = 2000
"""The largest number of spanwise strips of one part. A first setting of a mesh guard, not
physics, with no source in the corpus: it is far above a real-time mesh. A part that needs more
strips has, most often, its coordinates in the wrong unit."""


def _read_only(values: ArrayLike, dtype: type) -> NDArray[np.generic]:
    array = np.array(values, dtype=dtype)
    array.setflags(write=False)
    return array


@dataclass(frozen=True, eq=False)
class LatticeMesh:
    """The vortex lattice of one lifting part: the arrays of its panels and rings. The arrays
    are read-only copies. (The design keeps the name `hs.Lattice` for the flow model.)

    With `n_span` panels along the span and `n_chord` panels along the chord:

    - `nodes` (n_span + 1, n_chord + 1, 3): panel corners on the mean surface, body axes at zero
      joint angles.
    - `ring_nodes` (n_span + 1, n_chord + 1, 3): each node moved aft by a quarter of its local
      panel chord (`katz1991` §12.3).
    - `collocation` (n_span, n_chord, 3): the centre of the three-quarter-chord line of each
      panel (`katz1991` §12.3).
    - `normals` (n_span, n_chord, 3): unit, toward the upper side. The normal of the mean
      surface at the collocation point, by the aft half of the panel (`katz1991` Eq. (11.3),
      `walree1999` eq. 2.53; module docstring). It is also the direction of the unsteady force
      term. For a parabolic camber line it differs from the flat-panel normal by
      `2 (f/c) / N` radians at most, with `N` chordwise rings.
    - `flap` (n_span, n_chord): -1, or the index of the flap in `part.flaps`.
    - `eta` (n_span + 1,): span stations of the ring edges, fractions of the span length. With
      a `tip_inset` above 0 the first is above 0 and the last is below 1 (module docstring).
    - `x_over_c` (n_chord + 1,): chordwise stations, fractions of the chord.
    - `hinge_index`: the chordwise node index of the hinge line (`x_over_c[hinge_index]` is the
      hinge), or -1 for a part with no flap.

    Index `i` is along the span, index `j` along the chord. Ring winding: the corner order
    `[i, j] -> [i, j + 1] -> [i + 1, j + 1] -> [i + 1, j]` (aft along the chord, then along the
    span) has its right-hand normal on the side of `normals`. The segment order of `katz1991`
    §12.3, Eq. (12.16), has its index i along the chord and j along the span; in the indices of
    this record it is `[i, j] -> [i + 1, j] -> [i + 1, j + 1] -> [i, j + 1]`: the leading
    segment first, along the span. Its right-hand normal is `-normals`. `katz1991`
    defines a positive circulation by the right-hand rule for the leading segment, in that
    order.

    A lattice is a computed value: it compares and hashes by identity.
    """

    part: str
    nodes: NDArray[np.float64]
    ring_nodes: NDArray[np.float64]
    collocation: NDArray[np.float64]
    normals: NDArray[np.float64]
    flap: NDArray[np.int64]
    eta: NDArray[np.float64]
    x_over_c: NDArray[np.float64]
    hinge_index: int

    def __post_init__(self) -> None:
        for name in ("nodes", "ring_nodes", "collocation", "normals", "eta", "x_over_c"):
            object.__setattr__(self, name, _read_only(getattr(self, name), np.float64))
        object.__setattr__(self, "flap", _read_only(self.flap, np.int64))
        object.__setattr__(self, "hinge_index", int(self.hinge_index))


def lattice(part: LiftingPart, plan: PartPlan) -> LatticeMesh:
    """Make the vortex lattice of `part` with the counts of `plan`."""
    flaps: tuple[Flap, ...] = part.flaps if isinstance(part, Foil) else ()
    x_over_c, hinge_index = _chordwise(part, plan, flaps)
    eta = _spanwise(part, plan, flaps)
    nodes, upper = mean_surface(part, eta, x_over_c)

    along = np.diff(nodes, axis=1)
    ring_nodes = nodes.copy()
    ring_nodes[:, :-1] += 0.25 * along
    ring_nodes[:, -1] += 0.25 * along[:, -1]
    three_quarter = nodes[:, :-1] + 0.75 * along
    collocation = 0.5 * (three_quarter[:-1] + three_quarter[1:])

    half = mean_surface(part, eta, 0.5 * (x_over_c[:-1] + x_over_c[1:]))[0]
    first = nodes[1:, 1:] - half[:-1]
    second = half[1:] - nodes[:-1, 1:]
    normals = np.cross(first, second)
    normals /= np.linalg.norm(normals, axis=-1, keepdims=True)
    panel_upper = 0.5 * (upper[:-1] + upper[1:])[:, None, :]
    normals *= np.where(np.sum(normals * panel_upper, axis=-1, keepdims=True) < 0.0, -1.0, 1.0)

    mid_eta = 0.5 * (eta[:-1] + eta[1:])
    flap = np.full((eta.size - 1, x_over_c.size - 1), -1, dtype=np.int64)
    for index, item in enumerate(flaps):
        strips = np.flatnonzero((mid_eta > item.eta_from) & (mid_eta < item.eta_to))
        flap[strips, hinge_index:] = index

    return LatticeMesh(
        part=part.name,
        nodes=nodes,
        ring_nodes=ring_nodes,
        collocation=collocation,
        normals=normals,
        flap=flap,
        eta=eta,
        x_over_c=x_over_c,
        hinge_index=hinge_index,
    )


def _chordwise(
    part: LiftingPart, plan: PartPlan, flaps: tuple[Flap, ...]
) -> tuple[NDArray[np.float64], int]:
    """The chordwise stations and the node index of the hinge (-1 with no flap)."""
    count = plan.chordwise
    if not flaps:
        return np.linspace(0.0, 1.0, count + 1), -1
    if count < 2:
        raise refused(
            part_owner(part),
            f"chordwise={count}: a part with flaps needs chordwise >= 2 to put the hinge on a "
            "ring edge",
            part.declared_at,
            chordwise=count,
        )
    hinge = flaps[0].hinge_x_over_c
    fore = max(1, min(count - 1, round(count * hinge)))
    stations = np.concatenate(
        (np.linspace(0.0, hinge, fore + 1), np.linspace(hinge, 1.0, count - fore + 1)[1:])
    )
    return stations, fore


def _spanwise(part: LiftingPart, plan: PartPlan, flaps: tuple[Flap, ...]) -> NDArray[np.float64]:
    span_m = float(np.sum(segment_lengths_m(part)))
    breaks = [float(value) for value in station_eta(part)]
    for item in flaps:
        for value in (item.eta_from, item.eta_to):
            if min(abs(value - known) for known in breaks) > SAME_ETA:
                breaks.append(value)
    breaks.sort()
    mean_m = mean_chord_m(part)
    widest_m = plan.max_ring_aspect * mean_m / plan.chordwise
    inset = plan.tip_inset
    # (start, end, free tip width at the start, at the end), in strip widths.
    segments = [
        (start, end, inset if start == 0.0 else 0.0, inset if end == 1.0 else 0.0)
        for start, end in pairwise(breaks)
    ]
    estimates = [
        _strip_estimate((end - start) * span_m / widest_m - fore - aft)
        for start, end, fore, aft in segments
    ]
    # An estimate can be one count high by round-off (`_strip_count` finds the exact count); a
    # sum far above the limit needs no exact count.
    counts: list[int] = []
    if sum(estimates) <= STRIP_LIMIT + len(segments):
        counts = [
            _strip_count(int(estimate), (end - start) * span_m, widest_m, fore + aft)
            for (start, end, fore, aft), estimate in zip(segments, estimates, strict=True)
        ]
    needed = sum(counts) if counts else sum(estimates)
    if needed > STRIP_LIMIT:
        raise refused(
            part_owner(part),
            f"about {needed:.4g} spanwise strips are needed (span {span_m:.4g} m, mean chord "
            f"{mean_m:.4g} m, widest ring {widest_m:.4g} m); the limit is {STRIP_LIMIT} "
            "strips: check the units (metres) of the sections, or give a larger "
            "max_ring_aspect or a lower chordwise count",
            part.declared_at,
            span_m=span_m,
            mean_chord_m=mean_m,
            strips=needed,
            limit=STRIP_LIMIT,
        )
    eta: list[float] = []
    for (start, end, fore, aft), count in zip(segments, counts, strict=True):
        edges = start + (end - start) * (fore + np.arange(count + 1)) / (count + fore + aft)
        if fore == 0.0:
            edges[0] = start  # a break point stays exactly on its value
        if aft == 0.0:
            edges[-1] = end
        eta += [float(value) for value in (edges if not eta else edges[1:])]
    return np.array(eta, dtype=np.float64)


def _strip_count(estimate: int, length_m: float, widest_m: float, free: float) -> int:
    """The smallest strip count, 1 or more, for which the strip width `length_m / (count + free)`
    is not wider than `widest_m`. `free` is the sum of the free tip widths of the segment, in
    strip widths.

    The width falls as the count grows, so the smallest count is the first one that meets the
    limit in a short window around the estimate.
    """
    count = max(1, estimate - 2)
    while count < estimate + 3 and length_m / (count + free) > widest_m:
        count += 1
    return count


def _strip_estimate(strips: float) -> float:
    """The strip count `strips` rounded up, 1 or more. A float, so that a units error gives a
    large number and not an overflow."""
    if not strips > 1.0:
        return 1.0
    return float(math.ceil(strips)) if math.isfinite(strips) else math.inf
