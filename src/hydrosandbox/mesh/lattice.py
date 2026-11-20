"""Vortex lattice of a lifting part: panels on the mean surface and their vortex rings.

The panel corners (`nodes`) are on the mean surface, in body axes at zero joint angles: the
section coordinates as the part gives them (`hydrosandbox.definition.parts`, "Part
coordinates"). The frame of the part moves the lattice (`FrameTree.motion`); this module
applies no motion.

Ring and collocation placement (`katz1991` §12.3): the leading segment of the vortex ring of a
panel is on the quarter-chord line of the panel; the collocation point is the centre of the
three-quarter-chord line of the panel. So each ring node is the panel node moved aft by a
quarter of its local panel chord. The ring of the last panel ends a quarter panel chord behind
the trailing edge.

Chordwise edges: uniform, as `walree1999` §5.2 ties the time step to the chordwise panel. With
flaps, the hinge is an edge: `n_fore` uniform panels from the leading edge to the hinge and
`N - n_fore` uniform panels from the hinge to the trailing edge.

Spanwise edges: break points at the sections and at the flap ends. A segment between two break
points gets the smallest ring count, 1 or more, for which its widest ring is not wider than
`max_ring_aspect` times the mean ring chord of the part. With `tip_cosine`, a segment with a
free tip (the first or the last section) at one end has half-cosine spacing, fine toward the
tip; a segment with a free tip at each end has full cosine spacing.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from itertools import pairwise

import numpy as np
from numpy.typing import ArrayLike, NDArray

from hydrosandbox.definition._checks import _refused  # pyright: ignore[reportPrivateUsage]
from hydrosandbox.definition.parts import Flap, Foil, LiftingPart
from hydrosandbox.definition.vessel import _flaps  # pyright: ignore[reportPrivateUsage]
from hydrosandbox.errors import InvalidGeometry
from hydrosandbox.mesh.plan import (
    PartPlan,
    mean_chord_m,
    part_owner,
    segment_lengths_m,
    station_eta,
)

_SAME_ETA = 1e-9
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
    - `normals` (n_span, n_chord, 3): unit, toward the upper side.
    - `flap` (n_span, n_chord): -1, or the index of the flap in `part.flaps`.
    - `eta` (n_span + 1,): span stations, fractions of the span length.
    - `x_over_c` (n_chord + 1,): chordwise stations, fractions of the chord.
    - `hinge_index`: the chordwise node index of the hinge line (`x_over_c[hinge_index]` is the
      hinge), or -1 for a part with no flap.

    Index `i` is along the span, index `j` along the chord. Ring winding: the corner order
    `[i, j] -> [i, j + 1] -> [i + 1, j + 1] -> [i + 1, j]` (aft along the chord, then along the
    span) has its right-hand normal on the side of `normals`. The segment order of `katz1991`
    §12.3, Eq. (12.16), has its index i along the chord and j along the span; in the indices of
    this record it is `[i, j] -> [i + 1, j] -> [i + 1, j + 1] -> [i, j + 1]`: the leading
    segment first, along the span direction `s`. Its right-hand normal is `-normals`. `katz1991`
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
    if isinstance(part, Foil):
        _flaps(part)
    x_over_c, hinge_index = _chordwise(part, plan, flaps)
    eta = _spanwise(part, plan, flaps)
    nodes, upper = _mean_surface(part, eta, x_over_c)

    along = np.diff(nodes, axis=1)
    ring_nodes = nodes.copy()
    ring_nodes[:, :-1] += 0.25 * along
    ring_nodes[:, -1] += 0.25 * along[:, -1]
    three_quarter = nodes[:, :-1] + 0.75 * along
    collocation = 0.5 * (three_quarter[:-1] + three_quarter[1:])

    first = nodes[1:, 1:] - nodes[:-1, :-1]
    second = nodes[1:, :-1] - nodes[:-1, 1:]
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
        raise _refused(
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
            if min(abs(value - known) for known in breaks) > _SAME_ETA:
                breaks.append(value)
    breaks.sort()
    mean_m = mean_chord_m(part)
    widest_m = plan.max_ring_aspect * mean_m / plan.chordwise
    segments = [
        (start, end, plan.tip_cosine and start == 0.0, plan.tip_cosine and end == 1.0)
        for start, end in pairwise(breaks)
    ]
    estimates = [
        _strip_estimate(widest_m / ((end - start) * span_m), fine_start, fine_end)
        for start, end, fine_start, fine_end in segments
    ]
    # The estimates can be high by round-off; a sum far above the limit needs no exact count.
    spacings: list[NDArray[np.float64]] = []
    if sum(estimates) <= STRIP_LIMIT + 4 * len(segments):
        for (start, end, fine_start, fine_end), estimate in zip(segments, estimates, strict=True):
            count = int(estimate)
            spacings.append(
                _segment_spacing(count, end - start, span_m, widest_m, fine_start, fine_end)
            )
    needed = sum(estimates) if not spacings else sum(spacing.size - 1 for spacing in spacings)
    if needed > STRIP_LIMIT:
        raise _refused(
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
    eta = [0.0]
    for (start, end, _, _), spacing in zip(segments, spacings, strict=True):
        eta += [start + (end - start) * float(t) for t in spacing[1:]]
    eta[-1] = 1.0
    return np.array(eta, dtype=np.float64)


def _segment_spacing(
    estimate: int, share: float, span_m: float, widest_m: float, fine_start: bool, fine_end: bool
) -> NDArray[np.float64]:
    """The spacing of the smallest ring count whose widest ring is not wider than `widest_m`.

    The widest ring falls as the count grows, so the smallest count is the first one that
    meets the limit in a short window around the estimate.
    """
    spacing = _spacing(1, fine_start, fine_end)
    for count in range(max(1, estimate - 2), estimate + 4):
        spacing = _spacing(count, fine_start, fine_end)
        if float(np.max(np.diff(spacing))) * share * span_m <= widest_m:
            break
    return spacing


def _strip_estimate(ratio: float, fine_start: bool, fine_end: bool) -> float:
    """The ring count for which the widest ring of `_spacing` is `ratio` of the segment, rounded
    up: uniform `1 / n`; half-cosine and full cosine `sin(pi / (2 n))` (full cosine with an
    even count: `sin(pi / n) / 2`, a little smaller). A float, so that a units error gives a
    large number and not an overflow."""
    if ratio >= 1.0:
        return 1.0
    ratio = max(ratio, 1e-300)  # no division by a number that underflows
    if fine_start or fine_end:
        return float(math.ceil(math.pi / (2.0 * math.asin(ratio))))
    return float(math.ceil(1.0 / ratio))


def _spacing(count: int, fine_start: bool, fine_end: bool) -> NDArray[np.float64]:
    """`count + 1` points from 0 to 1: uniform, half-cosine fine at one end, or full cosine."""
    k = np.arange(count + 1) / count
    if fine_start and fine_end:
        points = 0.5 * (1.0 - np.cos(math.pi * k))
    elif fine_start:
        points = 1.0 - np.cos(0.5 * math.pi * k)
    elif fine_end:
        points = np.sin(0.5 * math.pi * k)
    else:
        points = k
    points[0], points[-1] = 0.0, 1.0
    return points


def _mean_surface(
    part: LiftingPart, eta: NDArray[np.float64], x_over_c: NDArray[np.float64]
) -> tuple[NDArray[np.float64], NDArray[np.float64]]:
    """The nodes at each `(eta, x_over_c)`, and the unit upper direction `u` at each `eta`.

    The camber comes from the airfoil of the nearer section.
    """
    edge, chord, c, upper, nearer = _station_axes(part, eta)
    sections = part.sections
    camber = np.array([sections[k].airfoil.camber(x_over_c) for k in nearer], dtype=np.float64)
    nodes = edge[:, None, :] + chord[:, None, None] * (
        x_over_c[None, :, None] * c[:, None, :] + camber[:, :, None] * upper[:, None, :]
    )
    return nodes, upper


def _station_axes(
    part: LiftingPart, eta: NDArray[np.float64]
) -> tuple[
    NDArray[np.float64],
    NDArray[np.float64],
    NDArray[np.float64],
    NDArray[np.float64],
    NDArray[np.intp],
]:
    """At each `eta`: the leading edge, the chord, the unit chord direction `c`, the unit upper
    direction `u` and the index of the nearer section.

    The leading edge, the chord and the twist are linear between two sections. `s` goes from the
    first to the last section; the chord direction `c` is -x of the body turned by the twist
    about `s` (right-hand rule); the upper side is `u = c x s`, made unit.
    """
    sections = part.sections
    edges = np.array([section.le_m for section in sections], dtype=np.float64)
    chords = np.array([section.chord_m for section in sections], dtype=np.float64)
    twists = np.array([section.twist_rad for section in sections], dtype=np.float64)
    stations = station_eta(part)

    span = edges[-1] - edges[0]
    span_m = float(np.linalg.norm(span))
    owner = part_owner(part)
    if span_m == 0.0:
        raise InvalidGeometry(
            f"{owner}: the first and the last section have the same leading edge, declared at "
            f"{part.declared_at}",
            data={"owner": owner, "site": part.declared_at},
        )
    s = span / span_m
    along = np.diff(edges, axis=0) @ s
    if not np.all(along > 0.0):
        k = int(np.argmin(along))
        raise _refused(
            owner,
            f"sections {k} and {k + 1}: the segment between them does not go along the span "
            "direction s (from the first section to the last), so the surface folds back on "
            "itself; list the sections in order along the span",
            part.declared_at,
            segment=k,
            along_s_m=float(along[k]),
        )

    segment = np.clip(np.searchsorted(stations, eta, side="right") - 1, 0, len(sections) - 2)
    t = (eta - stations[segment]) / (stations[segment + 1] - stations[segment])
    edge = edges[segment] + t[:, None] * (edges[segment + 1] - edges[segment])
    chord = chords[segment] + t * (chords[segment + 1] - chords[segment])
    twist = twists[segment] + t * (twists[segment + 1] - twists[segment])

    aft = np.array([-1.0, 0.0, 0.0])
    cos, sin = np.cos(twist)[:, None], np.sin(twist)[:, None]
    c = aft * cos + np.cross(s, aft) * sin + s * float(s @ aft) * (1.0 - cos)
    upper = np.cross(c, s)
    size = np.linalg.norm(upper, axis=-1, keepdims=True)
    if not np.all(size > 0.0):
        raise InvalidGeometry(
            f"{owner}: the chord direction is along the span direction, declared at "
            f"{part.declared_at}",
            data={"owner": owner, "site": part.declared_at},
        )
    upper /= size

    nearer = np.where(t <= 0.5, segment, segment + 1)
    return edge, chord, c, upper, nearer
