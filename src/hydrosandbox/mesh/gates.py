"""Build gates of a mesh: checks that report a defect by name. A gate never changes the mesh.

| Gate | Passes when |
|---|---|
| `loft_volume_positive` | the loft volume is > 0 |
| `loft_min_thickness` | the loft thickness is > 1e-4 x the mean chord (lifting parts) |
| `chordwise_min` | the chordwise count is >= 2 |
| `ring_aspect` | the widest ring over the mean ring chord is <= max_ring_aspect x 1.01 |
| `ring_min_width` | the narrowest ring is not narrower than 0.1 x the mean ring chord |
| `junction_clearance` | no collocation point is nearer than 0.05 x its ring chord to a ring
  edge or to a collocation point of a different part, and no ring edge passes through a panel
  of a different part with its two ends on opposite sides of that part, each farther than 0.01
  x the panel chord from it |
| `normals` | each normal is unit within 1e-9 and has a positive dot product with its neighbours;
  a pair of spanwise neighbours across a station where the part bends has a dot product above
  cos(`BEND_LIMIT_RAD`) of the station rule, about -0.707; no pair is left out |
| `step_ratio` | U dt / mean trailing ring chord is inside `step_ratio_limits` at the two ends of
  `speed_range_ms` |
| `source_distance` | the distance from the shape that the mesh reads to its source
  (`Shape.source_distance_m`: one-sided, from points of the shape to the surface of the source,
  at the places of the measure) is <= `solid_tolerance` x the mean chord of the exact shape |

`source_distance` runs only on a part whose sampled shape is not its source: the blend of a solid
part (`solid_cuts="tolerance"`, design 6.1). A typed or a spline part gets no result.

`ring_aspect` and `step_ratio` judge the mean of the part. Their messages also give the
smallest and the largest local value (each ring, each strip), so that a tapered part shows its
local values.

Ring chord: the length of a panel along the chord, the mean of its two chordwise sides. Ring
width: the length of a panel along the span, the mean of its two spanwise sides. Both come from
the panel corners (`LatticeMesh.nodes`). `ring_aspect` uses the measure of the lattice sizing
rule instead: see its docstring.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import asdict, dataclass
from typing import Any, NamedTuple

import numpy as np
from numpy.typing import NDArray

from hydrosandbox.definition.parts import END_NAMES, Foil, LiftingPart
from hydrosandbox.definition.shape import BEND_LIMIT_RAD, Shape
from hydrosandbox.mesh.junctions import (
    JUNCTION_FRACTION,
    TouchedEnd,
    grid_triangles,
    in_triangle,
    point_segment_distances,
    point_triangle_distances,
)
from hydrosandbox.mesh.lattice import MIN_WIDTH_FRACTION, SAME_ETA, LatticeMesh, hard_points
from hydrosandbox.mesh.loft import Loft
from hydrosandbox.mesh.solve import PartMesh, Solve

# First settings of a mesh guard, not physics. Stage 2 measures the error over the speed range
# and sets them. `step_ratio_limits` (0.5 to 2.0) is in `Solve`. The limit of `ring_min_width`
# is `MIN_WIDTH_FRACTION` of `hydrosandbox.mesh.lattice` (the short end segment rule uses it too);
# the limit of `junction_clearance` is `JUNCTION_FRACTION` of `hydrosandbox.mesh.junctions` (the
# declared junctions use it too).
_THICKNESS_FRACTION = 1e-4
"""`loft_min_thickness`: the smallest thickness, as a fraction of the mean chord."""
_ASPECT_MARGIN = 1.01
"""`ring_aspect`: the margin on `max_ring_aspect`, for round-off."""
_TOUCH_FRACTION = 0.01
"""`junction_clearance`: a ring edge end nearer than this fraction of the panel chord to its
nearest panel of another part touches that part (a foot that stands on it), and a ring edge end
nearer than this fraction to the plane of a panel triangle does not cross that triangle: no
crossing. No source in the corpus."""

PAIR_BLOCK = 1 << 18
"""The largest number of (point, segment) pairs in one block of a distance computation: each
(pairs, 3) float array is then about 6.3 MB. A memory bound only."""
_POINT_BLOCK = 256
"""Points in one block of `nearest_ratio`. A speed setting only."""

_UNIT_TOL = 1e-9
"""`normals`: the largest difference between the length of a normal and 1."""
_SAME_DIRECTION = 1e-12
"""`normals`: two lateral directions whose dot product is within this of 1 are the same: the
station has no bend. Round-off only."""
_ROUND_OFF = 1e-9
"""`step_ratio`: relative round-off tolerance at each end of `step_ratio_limits`, so that "ends
included" holds in floating point. Round-off only, not a limit."""

GATES = (
    "loft_volume_positive",
    "loft_min_thickness",
    "chordwise_min",
    "ring_aspect",
    "ring_min_width",
    "junction_clearance",
    "normals",
    "step_ratio",
)
"""The names of the gates, in report order."""


@dataclass(frozen=True)
class GateResult:
    """The result of one gate on one part. `value` is compared with the text `limit`."""

    name: str
    part: str
    passed: bool
    value: float
    limit: str
    message: str


@dataclass(frozen=True)
class GateReport:
    """The results of all gates of a mesh. `junctions` holds one text for each junction record
    and for each junction note of the mesh (design 19.23, rule F: `Mesh.junctions` and
    `Mesh.junction_notes` are the data; the report tells them). `build_notes` holds the build
    notes of the mesh (`Mesh.build_notes`); a report with none has no line and no key for them,
    so the table and the document of such a mesh do not change."""

    results: tuple[GateResult, ...]
    junctions: tuple[str, ...] = ()
    build_notes: tuple[str, ...] = ()

    @property
    def passed(self) -> bool:
        """True if each gate passed."""
        return all(result.passed for result in self.results)

    def failed(self) -> tuple[GateResult, ...]:
        """The results that did not pass, in report order."""
        return tuple(result for result in self.results if not result.passed)

    def table(self) -> str:
        """A text table: one row per result, then the message of each failed result, then a
        line for each junction text and for each build note."""
        rows = [("gate", "part", "result", "value", "limit")] + [
            (r.name, r.part, "pass" if r.passed else "FAIL", f"{r.value:.4g}", r.limit)
            for r in self.results
        ]
        widths = [max(len(row[k]) for row in rows) for k in range(5)]
        lines = ["  ".join(v.ljust(w) for v, w in zip(row, widths)).rstrip() for row in rows]
        lines += [f"{r.name} {r.part}: {r.message}" for r in self.failed()]
        lines += [f"junction: {text}" for text in self.junctions]
        lines += [f"build: {text}" for text in self.build_notes]
        return "\n".join(lines)

    def document(self) -> dict[str, Any]:
        """The report as a plain dictionary: `passed`, the list of `results` and the list of
        `junctions`; then the list of `build_notes` when the report has one or more."""
        document: dict[str, Any] = {
            "passed": self.passed,
            "results": [asdict(result) for result in self.results],
            "junctions": list(self.junctions),
        }
        if self.build_notes:
            document["build_notes"] = list(self.build_notes)
        return document


# Ring sizes


def ring_chords_m(lat: LatticeMesh) -> NDArray[np.float64]:
    """(n_span, n_chord): the chord of each ring, the mean of its two chordwise sides."""
    sides = np.linalg.norm(np.diff(lat.nodes, axis=1), axis=-1)
    return 0.5 * (sides[:-1] + sides[1:])


def ring_widths_m(lat: LatticeMesh) -> NDArray[np.float64]:
    """(n_span, n_chord): the width of each ring, the mean of its two spanwise sides."""
    sides = np.linalg.norm(np.diff(lat.nodes, axis=0), axis=-1)
    return 0.5 * (sides[:, :-1] + sides[:, 1:])


def mean_trailing_ring_chord_m(lat: LatticeMesh) -> float:
    """The chord of the last chordwise ring, its mean over the span length."""
    widths = ring_widths_m(lat)[:, -1]
    return float(np.sum(ring_chords_m(lat)[:, -1] * widths) / np.sum(widths))


def step_ratios(lat: LatticeMesh, solve: Solve) -> tuple[float, float]:
    """`U dt / mean trailing ring chord` at the low and the high end of `speed_range_ms`."""
    chord = mean_trailing_ring_chord_m(lat)
    low, high = solve.speed_range_ms
    return (low * solve.dt_s / chord, high * solve.dt_s / chord)


def local_step_ratios(lat: LatticeMesh, solve: Solve) -> tuple[float, float]:
    """The smallest and the largest local `U dt / trailing ring chord`: each strip has its own
    trailing ring chord, at the low and the high end of `speed_range_ms`."""
    chords = ring_chords_m(lat)[:, -1]
    low, high = solve.speed_range_ms
    return (low * solve.dt_s / float(np.max(chords)), high * solve.dt_s / float(np.min(chords)))


def local_ring_aspects(lat: LatticeMesh) -> tuple[float, float]:
    """The smallest and the largest ring width over its own ring chord, over all rings."""
    aspect = ring_widths_m(lat) / ring_chords_m(lat)
    return (float(np.min(aspect)), float(np.max(aspect)))


# Gates


def loft_volume_positive(loft: Loft) -> GateResult:
    """The volume of the loft is > 0."""
    volume = loft.volume_m3()
    passed = volume > 0.0
    return GateResult(
        "loft_volume_positive",
        loft.part,
        passed,
        volume,
        "> 0 m3",
        f"loft volume {volume:.4g} m3" + ("" if passed else ": the surface is not closed outward"),
    )


def loft_min_thickness(
    part: LiftingPart, loft: Loft, *, shape: Shape | None = None
) -> GateResult:
    """The loft of a lifting part is thicker than 1e-4 x its mean chord. `shape` is the shape to
    read (the mesh gives the shape that it reads, `Shape.sampled`); None reads `part.shape`."""
    shape = part.shape if shape is None else shape
    thickness = loft.min_thickness_m()
    limit = _THICKNESS_FRACTION * shape.mean_chord_m
    passed = thickness > limit
    return GateResult(
        "loft_min_thickness",
        part.name,
        passed,
        thickness,
        f"> {limit:.3g} m ({_THICKNESS_FRACTION:g} x mean chord)",
        f"smallest thickness {thickness:.3g} m from x/c 0.05 to 0.9, limit {limit:.3g} m",
    )


def chordwise_min(lat: LatticeMesh) -> GateResult:
    """The chordwise ring count is 2 or more."""
    count = lat.x_over_c.size - 1
    passed = count >= 2
    return GateResult(
        "chordwise_min",
        lat.part,
        passed,
        float(count),
        ">= 2",
        f"{count} ring(s) along the chord" + ("" if passed else ", give 2 or more"),
    )


def ring_aspect(
    part: LiftingPart, lat: LatticeMesh, counts: PartMesh, *, shape: Shape | None = None
) -> GateResult:
    """The widest ring of the part over the mean ring chord of the part is not above
    `max_ring_aspect` x 1.01.

    This is the measure of the sizing rule of the lattice: the ring width is the strip width
    along the leading edge, and the mean ring chord is the mean chord of the part over the
    chordwise count. A lattice made with `counts` passes; the margin covers round-off only. The
    aft ring behind a hinge split can be shorter than the mean ring chord, so its own aspect can be
    higher. Stage 2 measures whether this needs a tighter rule. The message also gives the
    smallest and the largest local value: the width of each ring over its own ring chord.
    `shape` is the shape to read (the mesh gives the shape that it reads, `Shape.sampled`); None
    reads `part.shape`.
    """
    shape = part.shape if shape is None else shape
    widths = np.linalg.norm(np.diff(lat.nodes[:, 0], axis=0), axis=-1)
    strip = int(np.argmax(widths))
    mean_ring_chord = shape.mean_chord_m / (lat.x_over_c.size - 1)
    largest = float(widths[strip]) / mean_ring_chord
    limit = counts.max_ring_aspect * _ASPECT_MARGIN
    passed = largest <= limit
    smallest_local, largest_local = local_ring_aspects(lat)
    return GateResult(
        "ring_aspect",
        lat.part,
        passed,
        largest,
        f"<= {limit:.4g} (max_ring_aspect x {_ASPECT_MARGIN:g})",
        f"widest ring {float(widths[strip]):.3g} m over mean ring chord {mean_ring_chord:.3g} m = "
        f"{largest:.4g}, in the strip from eta {_eta_text(lat.eta[strip])} to "
        f"{_eta_text(lat.eta[strip + 1])}; local ring width over its own ring chord from "
        f"{smallest_local:.3g} to {largest_local:.3g}",
    )


def ring_min_width(
    part: LiftingPart, lat: LatticeMesh, junctions: Sequence[float], *, shape: Shape | None = None
) -> GateResult:
    """The narrowest ring is not narrower than 0.1 x the mean ring chord of the part
    (`MIN_WIDTH_FRACTION`).

    The message names the cause of a narrow strip: two hard points (an end, a flap end, a panel
    end, a kink, a break, a step of the airfoil or a junction; `hard_points`, with the `junctions`
    of the part) that are too close, a hard point too close to a free tip, or a ring of the
    uniform spacing of a segment. A station is on a hard point by its value. The inset station
    next to a free tip (the first or the last station when the lattice starts or ends inside the
    tip) stands for the tip: the strip next to it is the end strip of a segment that ends at the
    tip. `shape` is the shape to read (the mesh gives the shape that it reads, `Shape.sampled`);
    None reads `part.shape`.
    """
    shape = part.shape if shape is None else shape
    widths = ring_widths_m(lat)
    strip = int(np.unravel_index(int(np.argmin(widths)), widths.shape)[0])
    narrowest = float(np.min(widths))
    count = lat.x_over_c.size - 1
    limit = MIN_WIDTH_FRACTION * shape.mean_chord_m / count
    passed = narrowest >= limit
    start, end = float(lat.eta[strip]), float(lat.eta[strip + 1])
    a, b = _eta_text(start), _eta_text(end)
    size = f"{narrowest:.3g} m wide, limit {limit:.3g} m"
    message = f"narrowest ring {narrowest:.3g} m wide, in the strip from eta {a} to {b}"
    flaps = part.flaps if isinstance(part, Foil) else ()
    points = np.array(hard_points(part, flaps, junctions, shape=shape), dtype=np.float64)
    on_point = [bool(np.min(np.abs(points - value)) <= SAME_ETA) for value in (start, end)]
    at_tip = [strip == 0 and float(lat.eta[0]) > SAME_ETA,
              strip == lat.eta.size - 2 and float(lat.eta[-1]) < 1.0 - SAME_ETA]
    ends = [known or tip for known, tip in zip(on_point, at_tip, strict=True)]
    if not passed and all(ends):
        shown = ["0" if at_tip[0] else a, "1" if at_tip[1] else b]
        message = (
            "the hard points (an end, a flap end, a panel end, a kink, a break, a step of the "
            f"airfoil or a junction) at eta {shown[0]} and eta {shown[1]} are too close: the "
            f"strip between them is {size}; move or merge them in the definition"
        )
    elif not passed:
        message = (
            f"the strip from eta {a} to {b} is a ring of the uniform spacing of its segment: "
            f"{size}; the strip width comes from the smaller of max_ring_aspect x the mean ring "
            "chord and the span length / least_strips: give a lower least_strips when it sets "
            "the width, else a larger max_ring_aspect (a lower chordwise count does not help: "
            "it makes the ring chord, and so the limit, larger)"
        )
    return GateResult(
        "ring_min_width",
        lat.part,
        passed,
        narrowest,
        f">= {limit:.3g} m ({MIN_WIDTH_FRACTION:g} x mean ring chord)",
        message,
    )


def junction_clearance(
    lat: LatticeMesh, others: Sequence[LatticeMesh], touches: Sequence[TouchedEnd] = ()
) -> GateResult | None:
    """The junction of `lat` with the other parts. None if there is no other part.

    It fails when a collocation point of `lat` is nearer than 0.05 x its ring chord to a ring
    edge of a different part, or to a collocation point of a different part (two lattices on
    top of each other), or when a ring edge of `lat` passes through a panel of a different part.

    A ring edge passes through the other part when it crosses a panel of that part and its two
    ends are on opposite sides of the other part, each farther than 0.01 x the panel chord from
    it. Each panel is two triangles. The edge crosses a triangle when its two ends are on
    opposite sides of the plane of that triangle, each farther from that plane than 0.01 x the
    chord of its panel, and the crossing point is inside or on the border of the triangle. The
    side and the distance of an end from the other part are those of its nearest panel of the
    other part, signed by the normal of that panel. So an end that touches the other part is not
    a crossing: a foot that stands on it, or a part that goes on past it with a ring edge on its
    surface (a cross junction). An edge that only grazes the other part is not a crossing either.
    Stated limit (stop S1 of the POC craft plan, Denis 2026-12-21): an edge that lies in the
    plane of a panel (an edge on the junction line that goes on past the leading corner of a
    foot that stands aft) is not read by the crossing test; the distance check of the
    collocation points is the guard for two surfaces that lie on top of each other. A ring edge
    is made on a part at a junction only at the place of an end of another part that is declared
    on it (`ends_on`, design 6.3; `hydrosandbox.mesh.junctions`). So an end that meets the other
    part with no declaration, and a cross junction (a part that goes on past the other, with no
    end there), have no ring edge on the other part; the messages say so and name the two parts.
    An end stands on one part only: when a declared end of one of the two parts also touches the
    other (`touches`, `hydrosandbox.mesh.junctions.Junctions.touches`), the message names the end
    and the part that it is declared on, and tells to move the end or to cut a part.

    The value is the smallest distance over ring chord, of the two distances; it is 0 when a
    ring edge passes through a panel.
    """
    if not others:
        return None
    points = lat.collocation.reshape(-1, 3)
    chords = ring_chords_m(lat).reshape(-1)
    start, end = _ring_edges(lat)
    worst = (np.inf, np.inf, np.inf, "", "")  # ratio, distance, chord, part, what
    crossing: tuple[str, _Crossing] | None = None
    for other in others:
        other_points = other.collocation.reshape(-1, 3)
        measures = (
            ("ring edge", *_ring_edges(other)),
            ("collocation point", other_points, other_points),
        )
        for what, first, last in measures:
            ratio, distance, k = nearest_ratio(points, chords, first, last)
            if ratio < worst[0]:
                worst = (ratio, distance, float(chords[k]), other.part, what)
        if crossing is None:
            found = _crossing_point(start, end, other)
            if found is not None:
                crossing = (other.part, found)
    ratio, distance, chord, part, what = worst
    passed = ratio >= JUNCTION_FRACTION and crossing is None
    message = (
        f"a collocation point of {lat.part} is {distance:.3g} m ({ratio:.3g} x its ring "
        f"chord) from a {what} of {part}, limit {JUNCTION_FRACTION * chord:.3g} m"
    )
    pair = {lat.part, part}
    touched = [item for item in touches if {item.part, item.touched} == pair]
    if ratio < JUNCTION_FRACTION and what == "ring edge" and touched:
        item = touched[0]
        message += (
            f"; the collocation point of {lat.part} is on or next to a ring edge of {part}: "
            f"the {END_NAMES[item.end]} end of {item.part} touches {item.touched}, but its "
            f"ends_on declares it on {item.other}; an end stands on one part only, so "
            f"{item.touched} gets no ring edge there: move the end of {item.part} off "
            f"{item.touched}, or cut the parts so that each end touches only the part that it "
            "is declared on"
        )
    elif ratio < JUNCTION_FRACTION and what == "ring edge":
        message += (
            f"; the collocation point of {lat.part} is on or next to a ring edge of "
            f"{part}: either {lat.part} and {part} meet with no declared junction (a ring edge "
            "is made on a part at a junction only at the place of an end of the other part that "
            "is declared on it: give the end that stands on the other part ends_on), or one part "
            "passes through the mean surface of the other (a cross junction has no ring edge: "
            "make each side its own part, with its end declared on the other part)"
        )
    elif ratio < JUNCTION_FRACTION:
        message += (
            f"; the collocation points of {lat.part} and {part} are on or next to each other: "
            "the two parts lie on top of each other (a copied part?)"
        )
    if crossing is not None:
        other_part, found = crossing
        where = ", ".join(f"{value:.4g}" for value in found.point)
        message += (
            f"; a ring edge of {lat.part} passes through a panel of {other_part} at ({where}) m: "
            f"its two ends are {found.distances[0]:.3g} m and {found.distances[1]:.3g} m from "
            f"the surface of {other_part}, on opposite sides, limit {found.limit:.3g} m "
            f"({_TOUCH_FRACTION:g} x the panel chord); either the foot of {lat.part} is below the "
            f"surface of {other_part} (set the end section of {lat.part} on the surface), or "
            f"{lat.part} goes on past {other_part} (a cross junction: it has no ring edge on "
            f"either part; make each side of {lat.part} its own part, with its end declared on "
            f"{other_part} by ends_on)"
        )
    return GateResult(
        "junction_clearance",
        lat.part,
        passed,
        0.0 if crossing is not None else ratio,
        f">= {JUNCTION_FRACTION:g} x ring chord; no ring edge through a panel",
        message,
    )


def normals(part: LiftingPart, lat: LatticeMesh, *, shape: Shape | None = None) -> GateResult:
    """Each normal is unit within 1e-9, and each pair of neighbours (along the span and along the
    chord) has a dot product above its limit. The value is the smallest dot product of a pair.

    The limit is 0 for each pair, except for a pair of spanwise neighbours across a corner of
    the shape where the part bends (a corner whose two lateral directions differ,
    `Corner.lateral_cos`). Those two normals differ by the bend, which the station rule allows up
    to `BEND_LIMIT_RAD` (135 degrees): their limit is `cos(BEND_LIMIT_RAD)`, about -0.707. So a
    winglet of 90 or 120 degrees passes, and a flipped normal next to a small bend (dot near -1)
    fails. No pair is left out. A failure across a bend names the place (`Corner.where`) and its
    bend angle. `shape` is the shape to read (the mesh gives the shape that it reads,
    `Shape.sampled`); None reads `part.shape`.
    """
    shape = part.shape if shape is None else shape
    n = lat.normals
    unit_error = float(np.max(np.abs(np.linalg.norm(n, axis=-1) - 1.0)))
    # The corners that bend.
    bent = [c for c in shape.corners if c.lateral_cos < 1.0 - _SAME_DIRECTION]
    edges = lat.eta[1:-1]  # the edge between strip j and strip j + 1
    station = np.full(edges.size, -1)  # the index in `bent` of the corner at each edge, or -1
    for index, corner in enumerate(bent):
        station[np.abs(edges - corner.eta) <= SAME_ETA] = index
    bend_cos = math.cos(BEND_LIMIT_RAD)
    limits = np.where(station >= 0, bend_cos, 0.0)
    span = np.sum(n[1:] * n[:-1], axis=-1)  # (edges, chordwise)
    chord = np.sum(n[:, 1:] * n[:, :-1], axis=-1)
    every = np.concatenate((span.ravel(), chord.ravel()))
    smallest = float(np.min(every)) if every.size else 1.0
    span_ok = span > limits[:, None]
    passed = unit_error <= _UNIT_TOL and bool(np.all(span_ok)) and bool(np.all(chord > 0.0))
    at_bend = int(np.count_nonzero(station >= 0))
    message = (
        f"largest unit error {unit_error:.3g}, smallest dot with a neighbour {smallest:.4g}; "
        f"{edges.size} of {edges.size} spanwise pair(s) of strips judged, {at_bend} across a bend "
        f"against cos(bend limit) {bend_cos:.4g}, the others against 0"
    )
    for j in np.flatnonzero(~np.all(span_ok, axis=1) & (station >= 0)):
        corner = bent[int(station[j])]
        angle = math.degrees(math.acos(corner.lateral_cos))
        message += (
            f"; across the bend at {corner.where} ({angle:.3g} degrees) the dot is "
            f"{float(np.min(span[j])):.4g}, below {bend_cos:.4g}: a normal is flipped"
        )
    return GateResult(
        "normals",
        lat.part,
        passed,
        smallest,
        f"unit within {_UNIT_TOL:g}; dot with each neighbour > 0, > cos(bend limit) "
        f"({bend_cos:.4g}) across a bend",
        message,
    )


def step_ratio(lat: LatticeMesh, solve: Solve) -> GateResult:
    """`U dt / mean trailing ring chord` is inside `step_ratio_limits`, ends included within a
    relative round-off of 1e-9, at the two ends of `speed_range_ms`. The value is the ratio at
    the end that is nearer to a limit, or farther outside one: the end with the larger
    `max(low / ratio, ratio / high)`. The message also gives the smallest and the largest local
    value (`local_step_ratios`).
    """
    chord = mean_trailing_ring_chord_m(lat)
    low, high = solve.step_ratio_limits
    speeds = solve.speed_range_ms
    ratios = step_ratios(lat, solve)
    inside = [low * (1.0 - _ROUND_OFF) <= r <= high * (1.0 + _ROUND_OFF) for r in ratios]
    outside = [f"{u:g}" for u, ok in zip(speeds, inside) if not ok]
    worst = max(ratios, key=lambda r: max(low / r, r / high))
    local = local_step_ratios(lat, solve)
    message = (
        f"U dt / trailing ring chord = {ratios[0]:.4g} at {speeds[0]:g} m/s and {ratios[1]:.4g} "
        f"at {speeds[1]:g} m/s (dt {solve.dt_s:g} s, trailing ring chord {chord:.4g} m); local "
        f"value of each strip from {local[0]:.4g} to {local[1]:.4g}"
    )
    if outside:
        message += f"; outside {low:g} to {high:g} at {' and '.join(outside)} m/s"
    return GateResult(
        "step_ratio",
        lat.part,
        not outside,
        worst,
        f"{low:g} to {high:g} at U = {speeds[0]:g} and {speeds[1]:g} m/s",
        message,
    )


def source_distance(part: LiftingPart, shape: Shape, solve: Solve) -> GateResult | None:
    """The distance from the shape that the mesh reads (`shape`, `Shape.sampled`) to its source
    (`Shape.source_distance_m`, design 6.1) is <= `solid_tolerance` of `solve` x the mean chord
    of the exact shape of the part (`part.shape.mean_chord_m`: for a solid part, the chord of the
    limit of the tolerance rule). None (no result) for a shape that is its source: a typed
    shape, a spline shape, the exact shape of a solid. The value is the distance over that mean
    chord; the message gives the distance, the limit and the `eta` of the place
    (`Shape.source_distance_eta`).

    A stated limit: the measure is one-sided, from points of the shape to the surface of the
    source, at the places of the measure only (for a solid blend: 200 equal steps of `eta`). A
    part of the source outside the shape at a thin trailing edge (a chord of the source longer
    than the shape's) shows only as the local half thickness, and a feature narrower than a step
    is not seen."""
    distance = shape.source_distance_m
    if distance is None:
        return None
    chord = part.shape.mean_chord_m
    tolerance = solve.sampling.solid_tolerance
    limit = tolerance * chord
    where = shape.source_distance_eta
    at = "" if where is None else f" at eta {where:.4g}"
    message = (
        f"the largest distance from the shape of {part.name} to its source at the places of the "
        f"gate is {distance * 1e3:.3g} mm{at}; limit {limit * 1e3:.3g} mm (solid_tolerance "
        f"{tolerance:g} x mean chord {chord:.4g} m)"
    )
    if distance > limit:
        message += (
            f"; the cuts that the tolerance rule chose do not follow a feature of the solid "
            f"there (two kinks in one interval, a feature between the places of the rule, or a "
            f"seam). Look at the solid{at}. A smaller solid_tolerance moves the cuts (it does not "
            "always clear the failure); solid_cuts=\"lattice\" reads the exact cuts (no gate; "
            "slow on a costly file)"
        )
    return GateResult("source_distance", part.name, distance <= limit, distance / chord,
                      f"<= {tolerance:g} x mean chord ({limit * 1e3:.3g} mm)", message)


# Helpers


def _eta_text(value: float) -> str:
    """`eta` as a person types it: 0.5, 0.501."""
    return f"{round(float(value), 6):g}"


def _ring_edges(lat: LatticeMesh) -> tuple[NDArray[np.float64], NDArray[np.float64]]:
    """The start and end points of each ring side (spanwise and chordwise), each side once."""
    r = lat.ring_nodes
    span_start, span_end = r[:-1].reshape(-1, 3), r[1:].reshape(-1, 3)
    chord_start, chord_end = r[:, :-1].reshape(-1, 3), r[:, 1:].reshape(-1, 3)
    return np.concatenate((span_start, chord_start)), np.concatenate((span_end, chord_end))


def nearest_ratio(
    points: NDArray[np.float64],
    chords: NDArray[np.float64],
    start: NDArray[np.float64],
    end: NDArray[np.float64],
) -> tuple[float, float, int]:
    """The smallest `distance / chord` over the points, with the distance from each point to its
    nearest segment `start -> end` (a segment with `start == end` is a point). Return the ratio,
    the distance and the index of the point; `(inf, inf, -1)` with no segment.

    The work goes in blocks: `_POINT_BLOCK` points by `PAIR_BLOCK / _POINT_BLOCK` segments. For
    each block of points, the blocks of segments go from the nearest box to the farthest; a
    block whose box is too far to give a smaller ratio ends the search for that block of points.
    Memory stays small and far parts cost little.
    """
    best = (np.inf, np.inf, -1)
    if start.shape[0] == 0 or points.shape[0] == 0:
        return best
    columns = max(1, PAIR_BLOCK // _POINT_BLOCK)
    blocks = [(k, min(k + columns, start.shape[0])) for k in range(0, start.shape[0], columns)]
    low = np.array([np.minimum(start[a:b], end[a:b]).min(axis=0) for a, b in blocks])
    high = np.array([np.maximum(start[a:b], end[a:b]).max(axis=0) for a, b in blocks])
    for i in range(0, points.shape[0], _POINT_BLOCK):
        block, chord = points[i : i + _POINT_BLOCK], chords[i : i + _POINT_BLOCK]
        gap = np.maximum(0.0, np.maximum(low - block.max(axis=0), block.min(axis=0) - high))
        apart = np.linalg.norm(gap, axis=1)
        largest_chord = float(chord.max())
        for k in np.argsort(apart, kind="stable"):
            if apart[k] / largest_chord >= best[0]:
                break
            a, b = blocks[int(k)]
            distance = point_segment_distances(block, start[a:b], end[a:b]).min(axis=1)
            ratio = distance / chord
            j = int(np.argmin(ratio))
            if ratio[j] < best[0]:
                best = (float(ratio[j]), float(distance[j]), i + j)
    return best


class _Crossing(NamedTuple):
    """A ring edge that passes through another part: the crossing point, the distance of each
    end from the other part, and the touch limit of the nearer end."""

    point: NDArray[np.float64]
    distances: tuple[float, float]
    limit: float


class _Panels(NamedTuple):
    """The triangles of the panels of a lattice: corners, unit normals, touch limits."""

    a: NDArray[np.float64]
    b: NDArray[np.float64]
    c: NDArray[np.float64]
    normal: NDArray[np.float64]
    touch: NDArray[np.float64]


def _panels(other: LatticeMesh) -> _Panels:
    """Each panel of `other` as two triangles, with no triangle of zero area. The touch limit of
    a triangle is `_TOUCH_FRACTION` x the chord of its panel."""
    (a, b, c, normal), keep = grid_triangles(other.nodes)
    chord = ring_chords_m(other)
    touch = _TOUCH_FRACTION * np.concatenate((chord, chord)).reshape(-1)
    return _Panels(a, b, c, normal, touch[keep])


def _crossing_point(
    start: NDArray[np.float64], end: NDArray[np.float64], other: LatticeMesh
) -> _Crossing | None:
    """The first segment `start -> end` that passes through `other`, or None.

    A segment passes through `other` when two tests are true:

    1. It crosses a triangle of a panel: its two ends are on opposite sides of the plane of that
       triangle, each farther from that plane than the touch limit of that triangle
       (`_Panels.touch`), and the crossing point is inside the triangle or on its border.
    2. Its two ends are on opposite sides of `other`, each farther than the touch limit from it
       (`_nearest_panel`).

    Stated limit of test 1 (stop S1 of the POC craft plan, Denis 2026-12-21): a segment that
    lies in the plane of a triangle, or that goes through it at a small angle with one end
    nearer to the plane than the touch limit, is not a crossing. Before, the sign of a plane
    distance of 1e-6 m decided, so the verdict followed round-off. The guard for two surfaces
    that lie on top of each other is the distance check of the collocation points
    (`junction_clearance`), not this test. The work goes in blocks of segments; a block reads
    only the triangles whose box meets the box of the block.
    """
    panels = _panels(other)
    a, b, c, normal = panels.a, panels.b, panels.c, panels.normal
    low = np.minimum(np.minimum(a, b), c)
    high = np.maximum(np.maximum(a, b), c)
    rows = max(1, PAIR_BLOCK // max(1, a.shape[0]))
    for i in range(0, start.shape[0], rows):
        p, q = start[i : i + rows], end[i : i + rows]
        box_low = np.minimum(p, q).min(axis=0)
        box_high = np.maximum(p, q).max(axis=0)
        near = np.flatnonzero(np.all(high >= box_low, axis=1) & np.all(low <= box_high, axis=1))
        if near.size == 0:
            continue
        origin, unit = a[near], normal[near]
        d0 = np.einsum("pk,tk->pt", p, unit) - np.sum(origin * unit, axis=1)
        d1 = np.einsum("pk,tk->pt", q, unit) - np.sum(origin * unit, axis=1)
        reach = panels.touch[near]
        pairs = np.argwhere((d0 * d1 < 0.0) & (np.abs(d0) > reach) & (np.abs(d1) > reach))
        if pairs.size == 0:
            continue
        seg, k = pairs[:, 0], pairs[:, 1]
        share = (d0[seg, k] / (d0[seg, k] - d1[seg, k]))[:, None]
        point = p[seg] + share * (q[seg] - p[seg])
        tri = near[k]
        inside = in_triangle(point, a[tri], b[tri], c[tri])
        if not inside.any():
            continue
        through, first = np.unique(seg[inside], return_index=True)
        side0, gap0, limit0 = _nearest_panel(p[through], panels)
        side1, gap1, limit1 = _nearest_panel(q[through], panels)
        deep = (side0 * side1 < 0.0) & (gap0 > limit0) & (gap1 > limit1)
        if deep.any():
            j = int(np.argmax(deep))
            nearer = limit0[j] if gap0[j] <= gap1[j] else limit1[j]
            return _Crossing(
                point[inside][first[j]], (float(gap0[j]), float(gap1[j])), float(nearer)
            )
    return None


def _nearest_panel(
    points: NDArray[np.float64], panels: _Panels
) -> tuple[NDArray[np.float64], NDArray[np.float64], NDArray[np.float64]]:
    """For each point, its nearest triangle of `panels`: the signed distance to the plane of
    that triangle (the side, by its normal), the distance to the triangle and its touch limit.

    The distance is that of `point_triangle_distances` (`hydrosandbox.mesh.junctions`). The work
    goes in blocks of at most `PAIR_BLOCK` (point, triangle) pairs.
    """
    triangles = (panels.a, panels.b, panels.c, panels.normal)
    side = np.zeros(points.shape[0])
    distance = np.full(points.shape[0], np.inf)
    limit = np.zeros(points.shape[0])
    rows = max(1, PAIR_BLOCK // max(1, panels.a.shape[0]))
    for i in range(0, points.shape[0], rows):
        block = points[i : i + rows]
        plane, gap = point_triangle_distances(block, triangles)
        k = np.argmin(gap, axis=1)
        rows_k = np.arange(block.shape[0])
        side[i : i + rows] = plane[rows_k, k]
        distance[i : i + rows] = gap[rows_k, k]
        limit[i : i + rows] = panels.touch[k]
    return side, distance, limit

