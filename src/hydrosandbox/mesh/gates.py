"""Build gates of a mesh: checks that report a defect by name. A gate never changes the mesh.

| Gate | Passes when |
|---|---|
| `loft_volume_positive` | the loft volume is > 0 |
| `loft_min_thickness` | the loft thickness is > 1e-4 x the mean chord (lifting parts) |
| `chordwise_min` | the chordwise count is >= 2 |
| `ring_aspect` | the widest ring over the mean ring chord is <= max_ring_aspect x 1.01 |
| `ring_min_width` | the narrowest ring is not narrower than 0.1 x the mean ring chord |
| `junction_clearance` | no collocation point is nearer than 0.05 x its ring chord to a ring
  edge of a different part |
| `normals` | each normal is unit within 1e-9 and has a positive dot product with its neighbours |
| `step_ratio` | U dt / mean trailing ring chord is inside `step_ratio_limits` at the two ends of
  `speed_range_ms` |

Ring chord: the length of a panel along the chord, the mean of its two chordwise sides. Ring
width: the length of a panel along the span, the mean of its two spanwise sides. Both come from
the panel corners (`LatticeMesh.nodes`). `ring_aspect` uses the measure of the lattice sizing
rule instead: see its docstring.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import asdict, dataclass
from typing import Any

import numpy as np
from numpy.typing import NDArray

from hydrosandbox.definition.parts import Foil, LiftingPart
from hydrosandbox.mesh.lattice import _SAME_ETA, LatticeMesh  # pyright: ignore[reportPrivateUsage]
from hydrosandbox.mesh.loft import Loft
from hydrosandbox.mesh.plan import MeshPlan, PartPlan, mean_chord_m, station_eta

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

_UNIT_TOL = 1e-9
"""`normals`: the largest difference between the length of a normal and 1."""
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
    higher. Stage 2 measures whether this needs a tighter rule.
    """
    widths = np.linalg.norm(np.diff(lat.nodes[:, 0], axis=0), axis=-1)
    strip = int(np.argmax(widths))
    mean_ring_chord = mean_chord_m(part) / (lat.x_over_c.size - 1)
    largest = float(widths[strip]) / mean_ring_chord
    limit = plan.max_ring_aspect * _ASPECT_MARGIN
    passed = largest <= limit
    return GateResult(
        "ring_aspect",
        lat.part,
        passed,
        largest,
        f"<= {limit:.4g} (max_ring_aspect x {_ASPECT_MARGIN:g})",
        f"widest ring {float(widths[strip]):.3g} m over mean ring chord {mean_ring_chord:.3g} m = "
        f"{largest:.4g}, in the strip from eta {_eta_text(lat.eta[strip])} to "
        f"{_eta_text(lat.eta[strip + 1])}",
    )


def ring_min_width(part: LiftingPart, lat: LatticeMesh, plan: PartPlan) -> GateResult:
    """The narrowest ring is not narrower than 0.1 x the mean ring chord of the part.

    The message names the cause of a narrow strip: two break points of the definition (section
    stations or flap ends) that are too close, a ring of the tip-cosine spacing of the plan, or a
    ring of the uniform spacing of a segment.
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
    on_break = [bool(np.min(np.abs(breaks - value)) <= _SAME_ETA) for value in (start, end)]
    at_tip = end <= breaks[1] + _SAME_ETA or start >= breaks[-2] - _SAME_ETA  # a free-tip segment
    if not passed and all(on_break):
        message = (
            f"the break points at eta {a} and eta {b} are too close: the strip between them is "
            f"{size}; move or merge them in the definition"
        )
    elif not passed and plan.tip_cosine and at_tip:
        message = (
            f"the strip from eta {a} to {b} is a ring of the tip-cosine spacing of the plan: "
            f"{size}; give tip_cosine=False for this part (plan.with_(part, tip_cosine=False)) "
            f"or a lower chordwise count"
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
    """No collocation point of `lat` is nearer than 0.05 x its ring chord to a ring edge of a
    different part. The value is the smallest distance over ring chord. None if there is no
    other part.
    """
    if not others:
        return None
    points = lat.collocation.reshape(-1, 3)
    chords = ring_chords_m(lat).reshape(-1)
    worst_ratio, worst_m, worst_chord, worst_part = np.inf, np.inf, np.inf, ""
    for other in others:
        start, end = _ring_edges(other)
        distance = _point_segment_distance(points, start, end).min(axis=1)
        ratio = distance / chords
        k = int(np.argmin(ratio))
        if ratio[k] < worst_ratio:
            worst_ratio, worst_m, worst_part = float(ratio[k]), float(distance[k]), other.part
            worst_chord = float(chords[k])
    passed = worst_ratio >= _CLEARANCE_FRACTION
    message = (
        f"a collocation point of {lat.part} is {worst_m:.3g} m ({worst_ratio:.3g} x its ring "
        f"chord) from a ring edge of {worst_part}, limit "
        f"{_CLEARANCE_FRACTION * worst_chord:.3g} m"
    )
    if not passed:
        message += (
            f"; the collocation point of {lat.part} is on or next to a ring edge of "
            f"{worst_part}: either {worst_part} has no break point where {lat.part} meets it, "
            "or one part passes through the mean surface of the other"
        )
    return GateResult(
        "junction_clearance",
        lat.part,
        passed,
        worst_ratio,
        f">= {_CLEARANCE_FRACTION:g} x ring chord",
        message,
    )


def normals(lat: LatticeMesh) -> GateResult:
    """Each normal is unit within 1e-9 and has a positive dot product with its neighbours along
    the span and along the chord. The value is the smallest dot product with a neighbour.
    """
    n = lat.normals
    unit_error = float(np.max(np.abs(np.linalg.norm(n, axis=-1) - 1.0)))
    dots = [np.sum(n[1:] * n[:-1], axis=-1).ravel(), np.sum(n[:, 1:] * n[:, :-1], axis=-1).ravel()]
    every = np.concatenate(dots)
    smallest = float(np.min(every)) if every.size else 1.0
    passed = unit_error <= _UNIT_TOL and smallest > 0.0
    return GateResult(
        "normals",
        lat.part,
        passed,
        smallest,
        f"unit within {_UNIT_TOL:g}; dot with each neighbour > 0",
        f"largest unit error {unit_error:.3g}, smallest dot with a neighbour {smallest:.4g}",
    )


def step_ratio(lat: LatticeMesh, plan: MeshPlan) -> GateResult:
    """`U dt / mean trailing ring chord` is inside `step_ratio_limits`, ends included within a
    relative round-off of 1e-9, at the two ends of `speed_range_ms`. The value is the ratio at the end that is nearer to a limit, or
    farther outside one: the end with the larger `max(low / ratio, ratio / high)`.
    """
    chord = mean_trailing_ring_chord_m(lat)
    low, high = plan.step_ratio_limits
    speeds = plan.speed_range_ms
    ratios = step_ratios(lat, plan)
    inside = [low * (1.0 - _ROUND_OFF) <= r <= high * (1.0 + _ROUND_OFF) for r in ratios]
    outside = [f"{u:g}" for u, ok in zip(speeds, inside) if not ok]
    worst = max(ratios, key=lambda r: max(low / r, r / high))
    message = (
        f"U dt / trailing ring chord = {ratios[0]:.4g} at {speeds[0]:g} m/s and {ratios[1]:.4g} "
        f"at {speeds[1]:g} m/s (dt {plan.dt_s:g} s, trailing ring chord {chord:.4g} m)"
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
    """(n_points, n_segments): the distance from each point to each segment."""
    along = end - start
    length2 = np.sum(along * along, axis=-1)
    offset = points[:, None, :] - start[None, :, :]
    t = np.sum(offset * along[None], axis=-1) / np.where(length2 > 0.0, length2, 1.0)
    t = np.clip(t, 0.0, 1.0)
    nearest = start[None] + t[..., None] * along[None]
    return np.linalg.norm(points[:, None, :] - nearest, axis=-1)
