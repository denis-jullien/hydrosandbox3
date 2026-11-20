"""Station frames of a lifting part: the section plane at each section, and the surface between
two sections. The vortex lattice (`lattice.py`) and the loft (`loft.py`) use this one rule.

A part has sections k = 0 .. n-1: leading edge `E_k`, chord `ch_k`, twist `tw_k`, airfoil
`A_k`. `X` is the body x axis.

- Lateral direction of segment k: `l_k = unit(d_k - (d_k . X) X)`, with `d_k = E_{k+1} - E_k`.
  A segment along x has no lateral direction: it is refused.
- Lateral direction of station k: `m_0 = l_0`, `m_{n-1} = l_{n-2}`, else
  `m_k = unit(l_{k-1} + l_k)`. The section plane of station k holds `X` and is normal to `m_k`.
- Chord direction: `c_k = -X cos(tw_k) + (m_k x -X) sin(tw_k)`. This is -X turned by the twist
  in the section plane, right-hand about `m_k`. A positive twist moves the trailing edge toward
  the lower side.
- Upper direction: `u_k = c_k x m_k` (unit, because `c_k` is normal to `m_k`).
- Mitre scale: `sigma_k = sqrt(1 - (c_k . l)^2) / (m_k . l)`, with `l` one of the two segments
  at the station (the two give the same value). It is 1 at an end station and at a station with
  no bend. Where a part bends, the two halves meet in a mitre: the section in the bisector plane
  is the section of each half, made longer by `sigma_k` along `u_k`.
- Station curve: `P_k(x, y) = E_k + ch_k (x c_k + sigma_k y u_k)`, with `(x, y)` in the
  unit-chord axes of the airfoil: `y = camber(x)` for the mean surface, `y = surface(x, side)`
  for the loft.
- Between two stations the surface is ruled: `(1 - t) P_k + t P_{k+1}`, point to point, with `t`
  the fraction of `eta` between the two stations. `eta` is the fraction of the length along the
  leading edges (`hydrosandbox.mesh.plan.station_eta`).
- A bend is refused when `l_{k-1} . l_k < cos(BEND_LIMIT_RAD)`.

The design records the rule in its section 18 ("Sections and bends").
"""

from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np
from numpy.typing import ArrayLike, NDArray

from hydrosandbox._checks import refused
from hydrosandbox._site import caller_site
from hydrosandbox.definition.parts import LiftingPart
from hydrosandbox.mesh.plan import part_owner, segment_lengths_m, station_eta

BEND_LIMIT_RAD = 0.75 * math.pi
"""The largest angle between the lateral directions of two successive segments: 135 degrees.
A first setting of a mesh guard, not physics, with no source in the corpus. A larger bend makes
a mitre more than 2.6 times the section; a bend of 180 degrees folds the surface back on
itself."""

_ALONG_X = 1e-9
"""A segment is along x when its lateral length is less than this fraction of its length.
Round-off only."""

_X = np.array([1.0, 0.0, 0.0])


def _read_only(values: ArrayLike) -> NDArray[np.float64]:
    array = np.array(values, dtype=np.float64)
    array.setflags(write=False)
    return array


@dataclass(frozen=True, eq=False)
class StationFrames:
    """The frames at the n sections of a lifting part, by the station rule (module docstring).
    The arrays are read-only copies, in body axes at zero joint angles.

    - `edge` (n, 3): the leading edge `E_k`.
    - `chord_m` (n,): the chord `ch_k`.
    - `c` (n, 3): the unit chord direction, from the leading edge to the trailing edge.
    - `u` (n, 3): the unit upper direction, `c x m`.
    - `m` (n, 3): the unit lateral direction of the station, the normal of the section plane.
    - `sigma` (n,): the mitre scale.
    - `lateral` (n - 1, 3): the unit lateral direction of each segment.

    A frame record is a computed value: it compares and hashes by identity.
    """

    edge: NDArray[np.float64]
    chord_m: NDArray[np.float64]
    c: NDArray[np.float64]
    u: NDArray[np.float64]
    m: NDArray[np.float64]
    sigma: NDArray[np.float64]
    lateral: NDArray[np.float64]

    def __post_init__(self) -> None:
        for name in ("edge", "chord_m", "c", "u", "m", "sigma", "lateral"):
            object.__setattr__(self, name, _read_only(getattr(self, name)))


def station_frames(part: LiftingPart) -> StationFrames:
    """The frames at the sections of `part`, by the station rule.

    Raises `InvalidGeometry` for two sections with the same leading edge, and the error of
    `refused` (`InvalidDefinition`) for a segment along x and for a bend above
    `BEND_LIMIT_RAD`. The chord direction is always normal to the lateral direction of its
    station, so it cannot be along it.
    """
    sections = part.sections
    owner = part_owner(part)
    edges = np.array([section.le_m for section in sections], dtype=np.float64)
    chords = np.array([section.chord_m for section in sections], dtype=np.float64)
    twists = np.array([section.twist_rad for section in sections], dtype=np.float64)
    lengths = segment_lengths_m(part)

    across = np.diff(edges, axis=0)
    across[:, 0] = 0.0
    size = np.linalg.norm(across, axis=1)
    along_x = size < _ALONG_X * lengths
    if along_x.any():
        k = int(np.argmax(along_x))
        raise refused(
            owner,
            f"sections {k} and {k + 1}: the segment between them is along x (lateral length "
            f"{size[k]:.3g} m of {lengths[k]:.4g} m), so it has no lateral direction and no "
            "section plane; a lifting part goes across the body x axis",
            part.declared_at,
            segment=k,
            lateral_m=float(size[k]),
            length_m=float(lengths[k]),
        )
    lateral = across / size[:, None]

    cosines = np.sum(lateral[:-1] * lateral[1:], axis=1)
    bent = cosines < math.cos(BEND_LIMIT_RAD)
    if bent.any():
        k = int(np.argmax(bent)) + 1
        bend_rad = math.acos(max(-1.0, min(1.0, float(cosines[k - 1]))))
        raise refused(
            owner,
            f"section {k}: the part bends by {math.degrees(bend_rad):.4g} degrees between "
            f"sections {k - 1}, {k} and {k + 1}, more than the bend limit of "
            f"{math.degrees(BEND_LIMIT_RAD):.4g} degrees: the surface folds back on itself; "
            "list the sections in order along the span",
            part.declared_at,
            section=k,
            bend_rad=bend_rad,
            limit_rad=BEND_LIMIT_RAD,
        )

    m = np.concatenate((lateral[:1], lateral[:-1] + lateral[1:], lateral[-1:]))
    m /= np.linalg.norm(m, axis=1, keepdims=True)
    cos, sin = np.cos(twists)[:, None], np.sin(twists)[:, None]
    c = -_X * cos + np.cross(m, -_X) * sin
    u = np.cross(c, m)
    beside = np.concatenate((lateral, lateral[-1:]))  # a segment at each station
    sigma = np.sqrt(1.0 - np.sum(c * beside, axis=1) ** 2) / np.sum(m * beside, axis=1)
    return StationFrames(
        edge=edges, chord_m=chords, c=c, u=u, m=m, sigma=sigma, lateral=lateral
    )


def mean_surface(
    part: LiftingPart, eta: NDArray[np.float64], x_over_c: NDArray[np.float64]
) -> tuple[NDArray[np.float64], NDArray[np.float64]]:
    """The mean surface of `part`: the nodes `(len(eta), len(x_over_c), 3)` and the upper vector
    `(len(eta), 3)` at each `eta`.

    The nodes are the ruled blend of the station curves with `y = camber(x)`. The upper vector
    is the same blend of `sigma u`; it is not made unit. `eta` and `x_over_c` are in [0, 1].
    """
    site = caller_site()
    frames = station_frames(part)
    eta = _fractions(part, "eta", eta, site)
    x = _fractions(part, "x_over_c", x_over_c, site)
    camber = np.array([section.airfoil.camber(x) for section in part.sections])
    curves = _curves(frames, np.broadcast_to(x, camber.shape), camber)
    segment, t = _segments(part, eta)
    lifted = frames.sigma[:, None] * frames.u
    upper = (1.0 - t)[:, None] * lifted[segment] + t[:, None] * lifted[segment + 1]
    return _blend(curves, segment, t), upper


def surface_loops(
    part: LiftingPart, eta: NDArray[np.float64], s: NDArray[np.float64]
) -> tuple[NDArray[np.float64], NDArray[np.float64]]:
    """The upper and the lower surface of `part`: points `(len(eta), len(s), 3)` each.

    `s` in [0, 1] is the chordwise parameter: 0 at the leading-edge point of each airfoil (its
    smallest x), 1 at the trailing edge, linear in x between them. Two stations with different
    airfoils join at the same `s`, point to point. Between two stations the surface is ruled.
    """
    site = caller_site()
    frames = station_frames(part)
    eta = _fractions(part, "eta", eta, site)
    s = _fractions(part, "s", s, site)
    airfoils = [section.airfoil for section in part.sections]
    x = np.array([s + airfoil.upper[0][0] * (1.0 - s) for airfoil in airfoils])
    segment, t = _segments(part, eta)
    surfaces: list[NDArray[np.float64]] = []
    for side in ("upper", "lower"):
        y = np.array([airfoil.surface(x[k], side) for k, airfoil in enumerate(airfoils)])
        surfaces.append(_blend(_curves(frames, x, y), segment, t))
    return surfaces[0], surfaces[1]


def _fractions(part: LiftingPart, label: str, values: ArrayLike, site: str) -> NDArray[np.float64]:
    array = np.asarray(values, dtype=np.float64)
    if array.ndim != 1 or not np.all((array >= 0.0) & (array <= 1.0)):
        raise refused(
            part_owner(part), f"{label} must be a 1-D array of values in [0, 1]", site, field=label
        )
    return array


def _curves(
    frames: StationFrames, x: NDArray[np.float64], y: NDArray[np.float64]
) -> NDArray[np.float64]:
    """The station curves `E_k + ch_k (x c_k + sigma_k y u_k)`; `x` and `y` are (n, p)."""
    lifted = (frames.sigma[:, None] * y)[:, :, None] * frames.u[:, None, :]
    along = x[:, :, None] * frames.c[:, None, :]
    return frames.edge[:, None, :] + frames.chord_m[:, None, None] * (along + lifted)


def _segments(
    part: LiftingPart, eta: NDArray[np.float64]
) -> tuple[NDArray[np.intp], NDArray[np.float64]]:
    """The segment of each `eta` and the fraction `t` of `eta` between its two stations."""
    stations = station_eta(part)
    segment = np.clip(np.searchsorted(stations, eta, side="right") - 1, 0, stations.size - 2)
    t = (eta - stations[segment]) / (stations[segment + 1] - stations[segment])
    return segment, t


def _blend(
    curves: NDArray[np.float64], segment: NDArray[np.intp], t: NDArray[np.float64]
) -> NDArray[np.float64]:
    """The ruled blend `(1 - t) P_k + t P_{k+1}` of the station curves, point to point."""
    weight = t[:, None, None]
    return (1.0 - weight) * curves[segment] + weight * curves[segment + 1]
