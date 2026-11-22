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
| `source_position` | the larger distance between the loft and its source surface (the two
  directions of the import report) is <= 0.01 x the mean chord, and the report is not stale
  (`hydrosandbox.mesh.position`) |

`source_position` runs only when the mesh has an import report, one result per lifting part that
the report names. A part that the report does not name gets no result.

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

from hydrosandbox.definition.parts import Foil, LiftingPart
from hydrosandbox.mesh.lattice import SAME_ETA, LatticeMesh
from hydrosandbox.mesh.loft import Loft
from hydrosandbox.mesh.plan import MeshPlan, PartPlan, mean_chord_m, station_eta
from hydrosandbox.mesh.stations import BEND_LIMIT_RAD, station_frames

# First settings of a mesh guard, not physics. Stage 2 measures the error over the speed range
# and sets them. `step_ratio_limits` (0.5 to 2.0) is in `MeshPlan`.
_THICKNESS_FRACTION = 1e-4
"""`loft_min_thickness`: the smallest thickness, as a fraction of the mean chord."""
_ASPECT_MARGIN = 1.01
"""`ring_aspect`: the margin on `max_ring_aspect`, for round-off."""
_MIN_WIDTH_FRACTION = 0.1
"""`ring_min_width`: the narrowest ring width, as a fraction of the mean ring chord."""
_CLEARANCE_FRACTION = 0.05
"""`junction_clearance`: the smallest distance, as a fraction of the ring chord."""
_TOUCH_FRACTION = 0.01
"""`junction_clearance`: a ring edge end nearer than this fraction of the panel chord to its
nearest panel of another part touches that part (a foot that stands on it): no crossing.
No source in the corpus."""

PAIR_BLOCK = 1 << 18
"""The largest number of (point, segment) pairs in one block of a distance computation: each
(pairs, 3) float array is then about 6.3 MB. A memory bound only."""
_POINT_BLOCK = 256
"""Points in one block of `nearest_ratio`. A speed setting only."""
_BORDER = 1e-9
"""Round-off on the barycentric coordinates of a crossing point: a point on the border of a
panel is inside. Round-off only."""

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
    "source_position",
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
    """The results of all gates of a mesh."""

    results: tuple[GateResult, ...]

    @property
    def passed(self) -> bool:
        """True if each gate passed."""
        return all(result.passed for result in self.results)

    def failed(self) -> tuple[GateResult, ...]:
        """The results that did not pass, in report order."""
        return tuple(result for result in self.results if not result.passed)

    def table(self) -> str:
        """A text table: one row per result, then the message of each failed result."""
        rows = [("gate", "part", "result", "value", "limit")] + [
            (r.name, r.part, "pass" if r.passed else "FAIL", f"{r.value:.4g}", r.limit)
            for r in self.results
        ]
        widths = [max(len(row[k]) for row in rows) for k in range(5)]
        lines = ["  ".join(v.ljust(w) for v, w in zip(row, widths)).rstrip() for row in rows]
        lines += [f"{r.name} {r.part}: {r.message}" for r in self.failed()]
        return "\n".join(lines)

    def document(self) -> dict[str, Any]:
        """The report as a plain dictionary: `passed` and the list of `results`."""
        return {"passed": self.passed, "results": [asdict(result) for result in self.results]}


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


def step_ratios(lat: LatticeMesh, plan: MeshPlan) -> tuple[float, float]:
    """`U dt / mean trailing ring chord` at the low and the high end of `speed_range_ms`."""
    chord = mean_trailing_ring_chord_m(lat)
    low, high = plan.speed_range_ms
    return (low * plan.dt_s / chord, high * plan.dt_s / chord)


def local_step_ratios(lat: LatticeMesh, plan: MeshPlan) -> tuple[float, float]:
    """The smallest and the largest local `U dt / trailing ring chord`: each strip has its own
    trailing ring chord, at the low and the high end of `speed_range_ms`."""
    chords = ring_chords_m(lat)[:, -1]
    low, high = plan.speed_range_ms
    return (low * plan.dt_s / float(np.max(chords)), high * plan.dt_s / float(np.min(chords)))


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


def loft_min_thickness(part: LiftingPart, loft: Loft) -> GateResult:
    """The loft of a lifting part is thicker than 1e-4 x its mean chord."""
    thickness = loft.min_thickness_m()
    limit = _THICKNESS_FRACTION * mean_chord_m(part)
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


def ring_aspect(part: LiftingPart, lat: LatticeMesh, plan: PartPlan) -> GateResult:
    """The widest ring of the part over the mean ring chord of the part is not above
    `max_ring_aspect` x 1.01.

    This is the measure of the sizing rule of the lattice: the ring width is the strip width
    along the leading edge, and the mean ring chord is the mean chord of the part over the
    chordwise count. A lattice made with `plan` passes; the margin covers round-off only. The aft
    ring behind a hinge split can be shorter than the mean ring chord, so its own aspect can be
    higher. Stage 2 measures whether this needs a tighter rule. The message also gives the
    smallest and the largest local value: the width of each ring over its own ring chord.
    """
    widths = np.linalg.norm(np.diff(lat.nodes[:, 0], axis=0), axis=-1)
    strip = int(np.argmax(widths))
    mean_ring_chord = mean_chord_m(part) / (lat.x_over_c.size - 1)
    largest = float(widths[strip]) / mean_ring_chord
    limit = plan.max_ring_aspect * _ASPECT_MARGIN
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


def ring_min_width(part: LiftingPart, lat: LatticeMesh) -> GateResult:
    """The narrowest ring is not narrower than 0.1 x the mean ring chord of the part.

    The message names the cause of a narrow strip: two break points of the definition (section
    stations or flap ends) that are too close, a break point too close to a free tip, or a ring
    of the uniform spacing of a segment. A station is on a break point by its value. The inset
    station next to a free tip (the first or the last station when the lattice starts or ends
    inside the tip) stands for the tip: the strip next to it is the end strip of a segment that
    ends at the tip.
    """
    widths = ring_widths_m(lat)
    strip = int(np.unravel_index(int(np.argmin(widths)), widths.shape)[0])
    narrowest = float(np.min(widths))
    count = lat.x_over_c.size - 1
    limit = _MIN_WIDTH_FRACTION * mean_chord_m(part) / count
    passed = narrowest >= limit
    start, end = float(lat.eta[strip]), float(lat.eta[strip + 1])
    a, b = _eta_text(start), _eta_text(end)
    size = f"{narrowest:.3g} m wide, limit {limit:.3g} m"
    message = f"narrowest ring {narrowest:.3g} m wide, in the strip from eta {a} to {b}"
    breaks = _break_points(part)
    on_break = [bool(np.min(np.abs(breaks - value)) <= SAME_ETA) for value in (start, end)]
    at_tip = [strip == 0 and float(lat.eta[0]) > SAME_ETA,
              strip == lat.eta.size - 2 and float(lat.eta[-1]) < 1.0 - SAME_ETA]
    ends = [known or tip for known, tip in zip(on_break, at_tip, strict=True)]
    if not passed and all(ends) and any(at_tip) and not all(at_tip):
        point, tip = (b, "0") if at_tip[0] else (a, "1")
        message = (
            f"the break point at eta {point} and the tip at eta {tip} are too close: the strip "
            f"between them (the lattice ends a free tip width inside the tip) is {size}; move or "
            "merge them in the definition"
        )
    elif not passed and all(ends):
        shown = ["0" if at_tip[0] else a, "1" if at_tip[1] else b]
        message = (
            f"the break points at eta {shown[0]} and eta {shown[1]} are too close: the strip "
            f"between them is {size}; move or merge them in the definition"
        )
    elif not passed:
        message = (
            f"the strip from eta {a} to {b} is a ring of the uniform spacing of its segment: "
            f"{size}; give a larger max_ring_aspect or a lower chordwise count"
        )
    return GateResult(
        "ring_min_width",
        lat.part,
        passed,
        narrowest,
        f">= {limit:.3g} m ({_MIN_WIDTH_FRACTION:g} x mean ring chord)",
        message,
    )


def junction_clearance(lat: LatticeMesh, others: Sequence[LatticeMesh]) -> GateResult | None:
    """The junction of `lat` with the other parts. None if there is no other part.

    It fails when a collocation point of `lat` is nearer than 0.05 x its ring chord to a ring
    edge of a different part, or to a collocation point of a different part (two lattices on
    top of each other), or when a ring edge of `lat` passes through a panel of a different part.

    A ring edge passes through the other part when it crosses a panel of that part (each panel
    is two triangles; the crossing point is inside or on the border of a triangle) and its two
    ends are on opposite sides of the other part, each farther than 0.01 x the panel chord from
    it. The side and the distance of an end are those of its nearest panel of the other part,
    signed by the normal of that panel. So an end that touches the other part is not a crossing:
    a foot that stands on it, or a part that goes on past it with a section on its surface (a
    cross junction). An edge that only grazes the other part is not a crossing either.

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
    passed = ratio >= _CLEARANCE_FRACTION and crossing is None
    message = (
        f"a collocation point of {lat.part} is {distance:.3g} m ({ratio:.3g} x its ring "
        f"chord) from a {what} of {part}, limit {_CLEARANCE_FRACTION * chord:.3g} m"
    )
    if ratio < _CLEARANCE_FRACTION and what == "ring edge":
        message += (
            f"; the collocation point of {lat.part} is on or next to a ring edge of "
            f"{part}: either {part} has no break point where {lat.part} meets it, "
            "or one part passes through the mean surface of the other"
        )
    elif ratio < _CLEARANCE_FRACTION:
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
            f"{lat.part} goes on past {other_part} with no section on the surface of "
            f"{other_part} (a cross junction: give {lat.part} a section there)"
        )
    return GateResult(
        "junction_clearance",
        lat.part,
        passed,
        0.0 if crossing is not None else ratio,
        f">= {_CLEARANCE_FRACTION:g} x ring chord; no ring edge through a panel",
        message,
    )


def normals(part: LiftingPart, lat: LatticeMesh) -> GateResult:
    """Each normal is unit within 1e-9, and each pair of neighbours (along the span and along the
    chord) has a dot product above its limit. The value is the smallest dot product of a pair.

    The limit is 0 for each pair, except for a pair of spanwise neighbours across a station
    where the part bends (a station whose two lateral directions differ, `station_frames`).
    Those two normals differ by the bend, which the station rule allows up to `BEND_LIMIT_RAD`
    (135 degrees): their limit is `cos(BEND_LIMIT_RAD)`, about -0.707. So a winglet of 90 or 120
    degrees passes, and a flipped normal next to a small bend (dot near -1) fails. No pair is
    left out. A failure across a bend names the station and its bend angle.
    """
    n = lat.normals
    unit_error = float(np.max(np.abs(np.linalg.norm(n, axis=-1) - 1.0)))
    lateral = station_frames(part).lateral
    cosines = np.clip(np.sum(lateral[1:] * lateral[:-1], axis=1), -1.0, 1.0)
    bent = np.flatnonzero(cosines < 1.0 - _SAME_DIRECTION) + 1  # the stations that bend
    bend_eta = station_eta(part)[bent]
    edges = lat.eta[1:-1]  # the edge between strip j and strip j + 1
    station = np.full(edges.size, -1)  # the bent station at each edge, or -1
    for k, value in zip(bent, bend_eta, strict=True):
        station[np.abs(edges - value) <= SAME_ETA] = k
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
        k = int(station[j])
        angle = math.degrees(math.acos(float(cosines[k - 1])))
        message += (
            f"; across the bend at section {k} ({angle:.3g} degrees) the dot is "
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


def step_ratio(lat: LatticeMesh, plan: MeshPlan) -> GateResult:
    """`U dt / mean trailing ring chord` is inside `step_ratio_limits`, ends included within a
    relative round-off of 1e-9, at the two ends of `speed_range_ms`. The value is the ratio at
    the end that is nearer to a limit, or farther outside one: the end with the larger
    `max(low / ratio, ratio / high)`. The message also gives the smallest and the largest local
    value (`local_step_ratios`).
    """
    chord = mean_trailing_ring_chord_m(lat)
    low, high = plan.step_ratio_limits
    speeds = plan.speed_range_ms
    ratios = step_ratios(lat, plan)
    inside = [low * (1.0 - _ROUND_OFF) <= r <= high * (1.0 + _ROUND_OFF) for r in ratios]
    outside = [f"{u:g}" for u, ok in zip(speeds, inside) if not ok]
    worst = max(ratios, key=lambda r: max(low / r, r / high))
    local = local_step_ratios(lat, plan)
    message = (
        f"U dt / trailing ring chord = {ratios[0]:.4g} at {speeds[0]:g} m/s and {ratios[1]:.4g} "
        f"at {speeds[1]:g} m/s (dt {plan.dt_s:g} s, trailing ring chord {chord:.4g} m); local "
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


# Helpers


def _eta_text(value: float) -> str:
    """`eta` as a person types it: 0.5, 0.501."""
    return f"{round(float(value), 6):g}"


def _break_points(part: LiftingPart) -> NDArray[np.float64]:
    """The break points of the definition, sorted: the section stations and the flap ends."""
    flaps = part.flaps if isinstance(part, Foil) else ()
    ends = [value for flap in flaps for value in (flap.eta_from, flap.eta_to)]
    return np.unique(np.concatenate((station_eta(part), np.array(ends, dtype=np.float64))))


def _ring_edges(lat: LatticeMesh) -> tuple[NDArray[np.float64], NDArray[np.float64]]:
    """The start and end points of each ring side (spanwise and chordwise), each side once."""
    r = lat.ring_nodes
    span_start, span_end = r[:-1].reshape(-1, 3), r[1:].reshape(-1, 3)
    chord_start, chord_end = r[:, :-1].reshape(-1, 3), r[:, 1:].reshape(-1, 3)
    return np.concatenate((span_start, chord_start)), np.concatenate((span_end, chord_end))


def _point_segment_distance(
    points: NDArray[np.float64], start: NDArray[np.float64], end: NDArray[np.float64]
) -> NDArray[np.float64]:
    """(n_points, n_segments): the distance from each point to each segment. Dense: give it
    one block only (`nearest_ratio` makes the blocks)."""
    along = end - start
    length2 = np.sum(along * along, axis=-1)
    offset = points[:, None, :] - start[None, :, :]
    t = np.sum(offset * along[None], axis=-1) / np.where(length2 > 0.0, length2, 1.0)
    t = np.clip(t, 0.0, 1.0)
    nearest = start[None] + t[..., None] * along[None]
    return np.linalg.norm(points[:, None, :] - nearest, axis=-1)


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
            distance = _point_segment_distance(block, start[a:b], end[a:b]).min(axis=1)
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
    n = other.nodes
    a = np.concatenate((n[:-1, :-1], n[:-1, :-1])).reshape(-1, 3)
    b = np.concatenate((n[:-1, 1:], n[1:, 1:])).reshape(-1, 3)
    c = np.concatenate((n[1:, 1:], n[1:, :-1])).reshape(-1, 3)
    chord = ring_chords_m(other)
    touch = _TOUCH_FRACTION * np.concatenate((chord, chord)).reshape(-1)
    normal = np.cross(b - a, c - a)
    size = np.linalg.norm(normal, axis=-1)
    keep = size > 0.0
    return _Panels(a[keep], b[keep], c[keep], normal[keep] / size[keep, None], touch[keep])


def _crossing_point(
    start: NDArray[np.float64], end: NDArray[np.float64], other: LatticeMesh
) -> _Crossing | None:
    """The first segment `start -> end` that passes through `other`, or None.

    A segment passes through `other` when it crosses a triangle of a panel (its two ends on
    opposite sides of the triangle plane, the crossing point inside the triangle or on its
    border), and its two ends are on opposite sides of `other`, each farther than the touch
    limit from it (`_nearest_panel`). The work goes in blocks of segments; a block reads only
    the triangles whose box meets the box of the block.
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
        pairs = np.argwhere(d0 * d1 < 0.0)
        if pairs.size == 0:
            continue
        seg, k = pairs[:, 0], pairs[:, 1]
        share = (d0[seg, k] / (d0[seg, k] - d1[seg, k]))[:, None]
        point = p[seg] + share * (q[seg] - p[seg])
        tri = near[k]
        inside = _in_triangle(point, a[tri], b[tri], c[tri])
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

    The distance is to the projection of the point when the projection is inside the triangle,
    else to the nearest of its three sides. The work goes in blocks of at most `PAIR_BLOCK`
    (point, triangle) pairs.
    """
    a, b, c, normal = panels.a, panels.b, panels.c, panels.normal
    count = a.shape[0]
    side = np.zeros(points.shape[0])
    distance = np.full(points.shape[0], np.inf)
    limit = np.zeros(points.shape[0])
    rows = max(1, PAIR_BLOCK // max(1, count))
    for i in range(0, points.shape[0], rows):
        block = points[i : i + rows]
        plane = np.einsum("pk,tk->pt", block, normal) - np.sum(a * normal, axis=1)
        foot = (block[:, None, :] - plane[..., None] * normal[None]).reshape(-1, 3)
        corners = [np.broadcast_to(v, (block.shape[0], count, 3)).reshape(-1, 3) for v in (a, b, c)]
        inside = _in_triangle(foot, *corners).reshape(block.shape[0], count)
        edges = np.minimum(
            np.minimum(_point_segment_distance(block, a, b), _point_segment_distance(block, b, c)),
            _point_segment_distance(block, c, a),
        )
        gap = np.where(inside, np.abs(plane), edges)
        k = np.argmin(gap, axis=1)
        rows_k = np.arange(block.shape[0])
        side[i : i + rows] = plane[rows_k, k]
        distance[i : i + rows] = gap[rows_k, k]
        limit[i : i + rows] = panels.touch[k]
    return side, distance, limit


def _in_triangle(
    point: NDArray[np.float64],
    a: NDArray[np.float64],
    b: NDArray[np.float64],
    c: NDArray[np.float64],
) -> NDArray[np.bool_]:
    """For points in the plane of their triangle: inside or on the border, within `_BORDER`."""
    v0, v1, v2 = b - a, c - a, point - a
    d00 = np.sum(v0 * v0, axis=1)
    d01 = np.sum(v0 * v1, axis=1)
    d11 = np.sum(v1 * v1, axis=1)
    d20 = np.sum(v2 * v0, axis=1)
    d21 = np.sum(v2 * v1, axis=1)
    det = d00 * d11 - d01 * d01
    u = (d11 * d20 - d01 * d21) / det
    v = (d00 * d21 - d01 * d20) / det
    return (u >= -_BORDER) & (v >= -_BORDER) & (u + v <= 1.0 + _BORDER)
