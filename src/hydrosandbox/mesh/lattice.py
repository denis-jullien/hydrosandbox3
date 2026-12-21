"""Vortex lattice of a lifting part: panels on the mean surface and their vortex rings.

The panel corners (`nodes`) are on the mean surface of the shape of the part
(`Shape.node_surface`: `Shape.mean_surface`, but at a break a kind can give the element before
it; the spline kind does this past the middle joint of a part with a declared joint tolerance,
POC craft design 6.2), in body axes at zero joint angles: the coordinates as the part gives
them (`hydrosandbox.definition.parts`, "Part coordinates"). The frame of the part moves the
lattice (`FrameTree.motion`); this module applies no motion.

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
`N - n_fore` uniform panels from the hinge to the trailing edge. A moving panel (`MovingPanel`)
has no hinge edge: a foil with panels keeps the uniform edges (SiFly design 8.3).

Spanwise edges (design 19.13, items 1 to 4). The own stations of the shape (`Shape.stations`) are
not ring edges. A ring edge is kept at each hard point (`hard_points`) only: the two ends of the
part, each flap end, each panel end, each kink, each junction place and each break. The `eta` of a
panel end is the `eta` of its section in the own stations of the shape (`Shape.stations`): the same
number that a kink at that section has, never a value computed again from metres (SiFly design 8.2:
a value 1.2e-7 off the station gave a strip of 1.19e-7 m). A kink is a corner of the shape
(`Shape.corners`) where the leading-edge line turns by more than `KINK_RAD`. A junction place is the
place on the part of an end of another lifting part that is declared on it (`ends_on`, design 6.3;
`hydrosandbox.mesh.junctions`; the mesh gives the values to `lattice`). A break is the place where
one element of the shape ends and the next starts (`Shape.breaks`, design 6.4): no strip crosses a
break. A shape that is not ruled also has a hard point at each step of its airfoil (`step_places`;
ruling X7 of the stage 3 plan): a strip takes the drag table of one airfoil run (design 6.2), so no
strip crosses a step. A typed shape has none. Two hard points nearer than `SAME_ETA` are one.

Between two hard points the strips have one width: `walree1999` §2.5, after Hough 1976, vortex
elements of a constant width. A segment of length `L` has the strip width
`w = L / (n + f_start + f_end)`, with `f_start` and `f_end` the free tip widths at its two ends,
in strip widths; `n` is the smallest count, 1 or more, for which `w` is not wider than the strip
limit of the part (within `WIDTH_TOLERANCE`). The strip limit is the smaller of `max_ring_aspect`
times the mean ring chord and the span length over `least_strips` (`walree1999` §3.2: "N=4 and
M=16 are required for errors less than 1% in lift"; design 19.13, item 3).

The free tip width is at a free end only (design 19.17, rule A). An end of the part is a
junction end when it is joined to another lifting part (a declared end, design 6.3;
`hydrosandbox.mesh.junctions`; the mesh gives the values to `lattice`); each other end is a free
tip. At a free tip the free tip width is `tip_inset` of the part mesh: the outermost ring edge is
`tip_inset * w` inside the tip (`walree1999` §2.5, after Hough 1976). At a junction end the free
tip width is 0: the ring edge is exactly on the end, so the gate `junction_clearance` sees a
strut foot. An inner hard point and an end with a `tip_inset` of 0 also get a free tip width of 0.

A short end segment (design 19.13, item 4; no source): when the segment from a free tip with a
free tip width above 0 to the first hard point is shorter than `(1 + tip_inset)` strips of the
next segment, the free tip width is `tip_inset` strips of the next segment and the end segment is
one strip of the rest. When the rest is narrower than the least ring width (`MIN_WIDTH_FRACTION`
times the mean ring chord), the hard point is left out: the end segment and the next segment are
one segment, and the counts are made again. The rule does not act at a junction end. The rule
looks at the next segment only, and it tests the two ends against the same layout (so the layout
does not depend on the order of the sections). A flap that gets no strip is refused, and so is a
break, a step of the airfoil or a panel end that the rule leaves out (a strip would cross it).

The two mesh guards of the layout, `KINK_RAD` and `MIN_WIDTH_FRACTION`, have no source.
`WIDTH_TOLERANCE` is a numerical guard against round-off when a width is compared with a limit.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass
from itertools import pairwise

import numpy as np
from numpy.typing import ArrayLike, NDArray

from hydrosandbox._checks import check_real, refused
from hydrosandbox.definition.parts import (
    Flap,
    Foil,
    LiftingPart,
    MovingPanel,
    flap_hinge,
    flap_range,
    panel_range,
)
from hydrosandbox.definition.shape import Shape
from hydrosandbox.mesh.solve import PartMesh

SAME_ETA = 1e-9
"""Two hard points nearer than this in `eta` are one hard point."""

KINK_RAD = math.radians(30.0)
"""A corner of the shape where the leading-edge line turns by more than this angle
(`Corner.turn_rad`) is a kink: a hard point of the strip layout (design 19.13, item 1). A first
setting of a mesh guard, not physics, with no source in the corpus. The largest turn of a smooth
line on the saved craft is 20.6 degrees; the root of a wing with 45 degrees of sweep turns by 90
degrees."""

MIN_WIDTH_FRACTION = 0.1
"""The least ring width over the mean ring chord: the limit of the gate `ring_min_width` and of
the short end segment rule (design 19.13, item 4). A first setting of a mesh guard, not physics,
with no source in the corpus.

The rule keeps a rest only when it is wider than the least width by more than `WIDTH_TOLERANCE`,
so on a straight part a kept rest passes the gate. But the two do not measure the same width: the
short end rule measures the rest strip along the leading-edge line; the gate `ring_min_width`
measures the mean of the two spanwise sides of each ring (`ring_widths_m`). So in a narrow band of
cases (the aft sides of the rings of the rest strip shorter than its leading-edge side) a rest
strip that the rule keeps fails the gate, and the gate gives the text of the hard points that are
too close."""

WIDTH_TOLERANCE = 1e-9
"""The relative tolerance of the strip layout when it compares a width with a limit. A numerical
guard against round-off, not physics, with no source: the two end segments of a symmetric part can
differ by round-off (`a` against `1 - (1 - a)`), and without the guard the two ends of the part
then get different layouts. Its three uses:

- `_strip_count`: a strip width within this fraction above the strip limit is at the limit (not
  too wide);
- `_short_ends`: an end segment within this fraction below `(1 + tip_inset)` strips of the next
  segment is not short;
- `_short_ends`: a rest within this fraction above the least width (`MIN_WIDTH_FRACTION`) is too
  narrow, and its hard point is left out. A rest at the least width is left out, and a kept rest
  is wider than the least width by more than the round-off of the measure of the gate
  `ring_min_width` (which has no tolerance)."""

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
    are read-only copies.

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
    - `flap` (n_span, n_chord): -1, or the index of the flap in `part.flaps` for the rings
      behind its hinge edge, or `len(part.flaps) + k` for each ring (from chord index 0) of the
      strips of panel `k` of `part.panels` (SiFly design 8.3).
    - `eta` (n_span + 1,): span stations of the ring edges, fractions of the span length. With
      a `tip_inset` above 0 the first is above 0 at a free tip and the last is below 1 at a free
      tip; at a junction end it is exactly 0 or 1 (module docstring).
    - `x_over_c` (n_chord + 1,): chordwise stations, fractions of the chord.
    - `hinge_index`: the chordwise node index of the hinge line (`x_over_c[hinge_index]` is the
      hinge), or -1 for a part with no flap (also a foil with panels and no flap).
    - `pivot` (P, 2, 3): the two ends of the pivot line of each panel of `part.panels`, in that
      order: the points at `pivot_x_over_c` of the chord (`Shape.chord_line`) of the first and of
      the last section of the panel, in the axes of `nodes`. (0, 2, 3) for a part with no
      panel. The pivot is on the sections of the foil: a junction snap moves end nodes, not the
      pivot.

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
    pivot: NDArray[np.float64]

    def __post_init__(self) -> None:
        for name in ("nodes", "ring_nodes", "collocation", "normals", "eta", "x_over_c"):
            object.__setattr__(self, name, _read_only(getattr(self, name), np.float64))
        object.__setattr__(self, "flap", _read_only(self.flap, np.int64))
        object.__setattr__(self, "hinge_index", int(self.hinge_index))
        pivot = np.array(self.pivot, dtype=np.float64)
        if pivot.ndim != 3 or pivot.shape[1:] != (2, 3):
            raise ValueError(
                f"lattice: pivot has the shape {pivot.shape}; give (P, 2, 3), the two ends of the "
                "pivot line of each panel"
            )
        object.__setattr__(self, "pivot", _read_only(pivot, np.float64))


def lattice(
    part: LiftingPart,
    part_mesh: PartMesh,
    *,
    junctions: Sequence[float] = (),
    joined_ends: tuple[bool, bool] = (False, False),
    shape: Shape | None = None,
) -> LatticeMesh:
    """Make the vortex lattice of `part` with the counts `part_mesh`. `junctions` is the `eta` of
    each junction place on the part (`hydrosandbox.mesh.junctions`): a hard point of the strip
    layout. `joined_ends` tells whether the first and the last end of the part is a junction
    end: it gets no free tip width and no short end rule (module docstring). `shape` is the shape
    to read: the mesh gives the shape that it reads (`Shape.sampled`, `Mesh.shape_of`); None
    reads `part.shape`. The flaps are read on the part (`flap_range`, `flap_hinge`), and so are
    the panels (`panel_range`, with the `eta` of `shape.stations`)."""
    shape = part.shape if shape is None else shape
    flaps: tuple[Flap, ...] = part.flaps if isinstance(part, Foil) else ()
    panels: tuple[MovingPanel, ...] = part.panels if isinstance(part, Foil) else ()
    x_over_c, hinge_index = _chordwise(part, shape, part_mesh, flaps)
    eta, left_out = _spanwise(part, shape, part_mesh, flaps, junctions, joined_ends)
    for item in shape.breaks:
        if any(abs(value - item.eta) <= SAME_ETA for value in left_out):
            raise refused(
                shape.owner,
                f"the break of the elements {item.before!r} and {item.after!r} at eta "
                f"{item.eta:g} is too near a free tip: the short end segment rule leaves it out, "
                "so a strip would cross it; give a smaller tip_inset or a larger least_strips",
                part.declared_at,
                field="breaks",
                eta=item.eta,
            )
    for value in step_places(shape):
        if any(abs(out - value) <= SAME_ETA for out in left_out):
            raise refused(
                shape.owner,
                f"the step of the airfoil at eta {value:g} is too near a free tip: the short end "
                "segment rule leaves it out, so a strip would cross it; give a smaller tip_inset "
                "or a larger least_strips",
                part.declared_at,
                field="airfoils",
                eta=value,
            )
    places = panel_places(panels, shape)
    for item, (start, end), sections in zip(panels, places, map(panel_range, panels), strict=True):
        for value, section in ((start, sections[0]), (end, sections[1])):
            if any(abs(out - value) <= SAME_ETA for out in left_out):
                raise refused(
                    shape.owner,
                    f"the end of the panel {item.name!r} at section {section} (eta {value:g}) "
                    "is too near a free tip: the short end segment rule leaves it out, so a "
                    "strip would cross it; give a smaller tip_inset or a larger least_strips",
                    part.declared_at,
                    field="panels",
                    panel=item.name,
                    eta=value,
                )
    nodes, upper = shape.node_surface(eta, x_over_c)
    ring_nodes, collocation = rings_and_collocation(nodes)

    half = shape.node_surface(eta, 0.5 * (x_over_c[:-1] + x_over_c[1:]))[0]
    first = nodes[1:, 1:] - half[:-1]
    second = half[1:] - nodes[:-1, 1:]
    normals = np.cross(first, second)
    normals /= np.linalg.norm(normals, axis=-1, keepdims=True)
    panel_upper = 0.5 * (upper[:-1] + upper[1:])[:, None, :]
    normals *= np.where(np.sum(normals * panel_upper, axis=-1, keepdims=True) < 0.0, -1.0, 1.0)

    mid_eta = 0.5 * (eta[:-1] + eta[1:])
    flap = np.full((eta.size - 1, x_over_c.size - 1), -1, dtype=np.int64)
    for index, item in enumerate(flaps):
        place = flap_range(part, item)
        strips = np.flatnonzero((mid_eta > place[0]) & (mid_eta < place[1]))
        if strips.size == 0:
            raise _no_strip(part, shape, index, item, eta, left_out)
        flap[strips, hinge_index:] = index
    # The panel numbers follow the flap numbers; all rings of a panel strip turn (design 8.1).
    for index, (start, end) in enumerate(places, start=len(flaps)):
        flap[(mid_eta > start) & (mid_eta < end), :] = index
    pivot = np.zeros((len(panels), 2, 3))
    for index, (item, (start, end)) in enumerate(zip(panels, places, strict=True)):
        pivot[index] = shape.chord_line([start, end], item.pivot_x_over_c)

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
        pivot=pivot,
    )


def rings_and_collocation(
    nodes: NDArray[np.float64],
) -> tuple[NDArray[np.float64], NDArray[np.float64]]:
    """The ring nodes and the collocation points of the panel corners `nodes` (n_span + 1,
    n_chord + 1, 3), as `LatticeMesh` tells (`katz1991` §12.3): each node moved aft by a quarter
    of its local panel chord, and the centre of the three-quarter-chord line of each panel."""
    along = np.diff(nodes, axis=1)
    ring_nodes = nodes.copy()
    ring_nodes[:, :-1] += 0.25 * along
    ring_nodes[:, -1] += 0.25 * along[:, -1]
    three_quarter = nodes[:, :-1] + 0.75 * along
    collocation = 0.5 * (three_quarter[:-1] + three_quarter[1:])
    return ring_nodes, collocation


def _chordwise(
    part: LiftingPart, shape: Shape, part_mesh: PartMesh, flaps: tuple[Flap, ...]
) -> tuple[NDArray[np.float64], int]:
    """The chordwise stations and the node index of the hinge (-1 with no flap)."""
    count = part_mesh.chordwise
    if not flaps:
        return np.linspace(0.0, 1.0, count + 1), -1
    if count < 2:
        raise refused(
            shape.owner,
            f"chordwise={count}: a part with flaps needs chordwise >= 2 to put the hinge on a "
            "ring edge",
            part.declared_at,
            chordwise=count,
        )
    hinge = flap_hinge(part, flaps[0])
    fore = max(1, min(count - 1, round(count * hinge)))
    stations = np.concatenate(
        (np.linspace(0.0, hinge, fore + 1), np.linspace(hinge, 1.0, count - fore + 1)[1:])
    )
    return stations, fore


def hard_points(
    part: LiftingPart,
    flaps: Sequence[Flap],
    junctions: Sequence[float],
    *,
    shape: Shape | None = None,
) -> tuple[float, ...]:
    """The hard points of the strip layout of `part`, in `eta`, increasing, from 0.0 to 1.0: the
    two ends, each flap end, each end of a panel of `part.panels` (the `eta` of its section in
    `shape.stations`), each kink (`KINK_RAD`), each value of `junctions`, each break of
    the shape (`Shape.breaks`) and each step of the airfoil of a shape that is not ruled
    (`step_places`). Two values nearer than `SAME_ETA` are one (the first in that order is
    kept). The short end segment rule can leave out a hard point of this tuple in the lattice
    (module docstring).

    A value of `junctions` that is not a finite number from 0 to 1 is refused. The kinks need the
    corners of the shape: for a part that the station rule refuses (for example a segment along
    x), this function raises the refusal of the station rule (ruling S9 of stage 1).

    `shape` is the shape to read (the mesh gives the shape that it reads, `Shape.sampled`); None
    reads `part.shape`.
    """
    shape = part.shape if shape is None else shape
    owner, site = shape.owner, part.declared_at
    values: list[float] = []  # the junction places
    for value in junctions:
        number = check_real(owner, "junctions", value, site)
        if not 0.0 <= number <= 1.0:
            raise refused(
                owner,
                f"junctions: eta {number:g} is outside 0 to 1",
                site,
                field="junctions",
                value=number,
            )
        values.append(number)
    points = [0.0, 1.0]
    places = [flap_range(part, item) for item in flaps]
    panels = part.panels if isinstance(part, Foil) else ()
    places += panel_places(panels, shape)
    ends = [value for place in places for value in (place[0], place[1])]
    breaks = [item.eta for item in shape.breaks]
    for value in (*ends, *_kinks(shape), *values, *breaks, *step_places(shape)):
        if min(abs(value - known) for known in points) > SAME_ETA:
            points.append(float(value))
    return tuple(sorted(points))


def panel_places(
    panels: Sequence[MovingPanel], shape: Shape
) -> list[tuple[float, float]]:
    """The `eta` range of each panel of `panels`: the `eta` of its first and of its last section in
    the own stations of the typed shape (`Shape.stations`), the same numbers as the kinks."""
    stations = shape.stations
    return [(float(stations[i]), float(stations[j])) for i, j in map(panel_range, panels)]


def step_places(shape: Shape) -> tuple[float, ...]:
    """The `eta` of each step of the airfoil of `shape` that is not ruled (`Shape.ruled`): each
    place where one airfoil run ends and the next starts (`Shape.airfoils`), when one of the two
    runs is a step run (`AirfoilRun.step`). A ruled shape (the typed shape) gives none. A hard
    point of the strip layout (ruling X7 of the stage 3 plan; design 6.2: the drag tables take one
    airfoil in a step), so no strip crosses a step."""
    if shape.ruled:
        return ()
    runs = shape.airfoils
    return tuple(float(after.eta_from) for before, after in pairwise(runs)
                 if before.step or after.step)


def _kinks(shape: Shape) -> list[float]:
    """The `eta` of each corner of the shape where the leading-edge line turns by more than
    `KINK_RAD` (`Corner.turn_rad`). The corners need the frames of the shape, so a part that the
    station rule refuses raises that refusal here (ruling S9 of stage 1)."""
    return [corner.eta for corner in shape.corners if corner.turn_rad > KINK_RAD]


# A segment of the layout: (start, end, free tip width at the start, at the end). The free tip
# widths are in strip widths: `tip_inset` at a free tip, else 0.
type _Segment = tuple[float, float, float, float]


def _spanwise(
    part: LiftingPart,
    shape: Shape,
    part_mesh: PartMesh,
    flaps: tuple[Flap, ...],
    junctions: Sequence[float],
    joined_ends: tuple[bool, bool],
) -> tuple[NDArray[np.float64], list[float]]:
    """The ring edges of the strip layout (module docstring) and the hard points that the short
    end segment rule left out."""
    span_m = shape.length_m
    ring_chord_m = shape.mean_chord_m / part_mesh.chordwise
    widest_m = min(part_mesh.max_ring_aspect * ring_chord_m, span_m / part_mesh.least_strips)
    least_m = MIN_WIDTH_FRACTION * ring_chord_m
    # The free tip width of the first and the last end: 0 at a junction end (design 19.17).
    first, last = (0.0 if joined else part_mesh.tip_inset for joined in joined_ends)
    points = list(hard_points(part, flaps, junctions, shape=shape))
    left_out: list[float] = []
    while True:
        segments: list[_Segment] = [
            (start, end, first if start == 0.0 else 0.0, last if end == 1.0 else 0.0)
            for start, end in pairwise(points)
        ]
        counts = _strip_counts(part, shape, part_mesh, segments, span_m, widest_m)
        # The strip width of each segment, in eta.
        widths = [
            (end - start) / (count + fore + aft)
            for (start, end, fore, aft), count in zip(segments, counts, strict=True)
        ]
        short, out = _short_ends(segments, widths, span_m, (first, last), least_m)
        if not out:
            break
        left_out += [points[index] for index in out]
        points = [value for index, value in enumerate(points) if index not in out]
    eta: list[float] = []
    for index, ((start, end, fore, aft), count) in enumerate(zip(segments, counts, strict=True)):
        if index == 0 and short[0]:
            edges = np.array([first * widths[1], end])
        elif index == len(segments) - 1 and short[1]:
            edges = np.array([start, 1.0 - last * widths[-2]])
        else:
            edges = start + (end - start) * (fore + np.arange(count + 1)) / (count + fore + aft)
            if fore == 0.0:
                edges[0] = start  # a hard point stays exactly on its value
            if aft == 0.0:
                edges[-1] = end
        eta += [float(value) for value in (edges if not eta else edges[1:])]
    return np.array(eta, dtype=np.float64), left_out


def _short_ends(
    segments: list[_Segment],
    widths: list[float],
    span_m: float,
    tips: tuple[float, float],
    least_m: float,
) -> tuple[tuple[bool, bool], set[int]]:
    """The short end segment rule (design 19.13, item 4) at the first and the last end, with the
    free tip widths `tips` of the two ends: whether each end segment is short (one strip, with the
    free tip width of the next segment), and the indices in the hard points of the hard points to
    leave out. An end with a free tip width of 0 (a junction end, or a `tip_inset` of 0) is not
    tested. The two ends are tested against the same layout, so that the result does not depend
    on the order of the sections. The two comparisons use `WIDTH_TOLERANCE`: an end segment at
    `(1 + inset)` strips of the next segment is not short, and a rest at the least width is too
    narrow."""
    if len(segments) < 2:
        return (False, False), set()
    last = len(segments) - 1
    short = [False, False]
    out: set[int] = set()
    # (end segment, next segment, the hard point between them), at the first and the last tip.
    for side, (end, after, point) in enumerate(((0, 1, 1), (last, last - 1, last))):
        inset = tips[side]
        if inset == 0.0:
            continue
        start_eta, end_eta = segments[end][:2]
        length_m = (end_eta - start_eta) * span_m
        next_m = widths[after] * span_m
        if length_m >= (1.0 + inset) * next_m * (1.0 - WIDTH_TOLERANCE):
            continue
        if length_m - inset * next_m < least_m * (1.0 + WIDTH_TOLERANCE):
            out.add(point)
        else:
            short[side] = True
    return (short[0], short[1]), out


def _strip_counts(
    part: LiftingPart,
    shape: Shape,
    part_mesh: PartMesh,
    segments: list[_Segment],
    span_m: float,
    widest_m: float,
) -> list[int]:
    """The strip count of each segment: the smallest count, 1 or more, with a strip width not
    wider than `widest_m` (within `WIDTH_TOLERANCE`). More than `STRIP_LIMIT` strips in all is
    refused."""
    estimates = [
        _strip_estimate((end - start) * span_m / widest_m - fore - aft)
        for start, end, fore, aft in segments
    ]
    # An estimate can be one count high by round-off (`_strip_count` finds the exact count,
    # within `WIDTH_TOLERANCE`); a sum far above the limit needs no exact count.
    counts: list[int] = []
    if sum(estimates) <= STRIP_LIMIT + len(segments):
        counts = [
            _strip_count(int(estimate), (end - start) * span_m, widest_m, fore + aft)
            for (start, end, fore, aft), estimate in zip(segments, estimates, strict=True)
        ]
    needed = sum(counts) if counts else sum(estimates)
    if needed > STRIP_LIMIT:
        mean_m = shape.mean_chord_m
        raise refused(
            shape.owner,
            f"about {needed:.4g} spanwise strips are needed (span {span_m:.4g} m, mean chord "
            f"{mean_m:.4g} m, widest strip {widest_m:.4g} m, least_strips "
            f"{part_mesh.least_strips}); "
            f"the limit is {STRIP_LIMIT} strips: check the units (metres) of the sections, or "
            "give a larger max_ring_aspect, a lower chordwise count or a lower least_strips",
            part.declared_at,
            span_m=span_m,
            mean_chord_m=mean_m,
            strips=needed,
            limit=STRIP_LIMIT,
            least_strips=part_mesh.least_strips,
        )
    return counts


def _no_strip(
    part: LiftingPart,
    shape: Shape,
    index: int,
    item: Flap,
    eta: NDArray[np.float64],
    left_out: list[float],
) -> Exception:
    """The refusal of a flap that gets no strip of the layout."""
    span_m = shape.length_m
    place = flap_range(part, item)
    near_start = place[0] + place[1] < 1.0
    tip, free_eta = ("0", float(eta[0])) if near_start else ("1", 1.0 - float(eta[-1]))
    strip = float(eta[1] - eta[0]) if near_start else float(eta[-1] - eta[-2])
    problem = (
        f"flap {index} (eta {place[0]:g} to {place[1]:g}) gets no strip: no strip centre "
        f"is between its two ends; the free tip width at eta {tip} is {free_eta * span_m:.3g} m "
        f"and the strip next to it is {strip * span_m:.3g} m wide"
    )
    if left_out:
        shown = ", ".join(f"{value:g}" for value in left_out)
        problem += (
            f"; the short end segment rule left out the hard point(s) at eta {shown}: the end "
            "segment is shorter than the free tip width plus the least ring width"
        )
    problem += "; move the flap end away from the tip, or give a larger least_strips"
    return refused(
        shape.owner,
        problem,
        part.declared_at,
        field="flaps",
        flap=index,
        eta_from=place[0],
        eta_to=place[1],
    )


def _strip_count(estimate: int, length_m: float, widest_m: float, free: float) -> int:
    """The smallest strip count, 1 or more, for which the strip width `length_m / (count + free)`
    is not wider than `widest_m`. `free` is the sum of the free tip widths of the segment, in
    strip widths.

    The width falls as the count grows, so the smallest count is the first one that meets the
    limit in a short window around the estimate. A width within `WIDTH_TOLERANCE` of the limit is
    at the limit.
    """
    count = max(1, estimate - 2)
    while count < estimate + 3 and length_m / (count + free) > widest_m * (1.0 + WIDTH_TOLERANCE):
        count += 1
    return count


def _strip_estimate(strips: float) -> float:
    """The strip count `strips` rounded up, 1 or more. A float, so that a units error gives a
    large number and not an overflow."""
    if not strips > 1.0:
        return 1.0
    return float(math.ceil(strips)) if math.isfinite(strips) else math.inf
