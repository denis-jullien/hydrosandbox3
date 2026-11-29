"""Station frames of a lifting part: the section plane at each section, and the surface between
two sections. The vortex lattice (`lattice.py`) and the loft (`loft.py`) use this one rule.

A part has sections k = 0 .. n-1: leading edge `E_k`, chord `ch_k`, twist `tw_k`, airfoil
`A_k`. `X` is the body x axis.

- Lateral direction of segment k: `l_k = unit(d_k - (d_k . X) X)`, with `d_k = E_{k+1} - E_k`.
  A segment along x has no lateral direction: it is refused.
- Lateral direction of station k: `m_0 = l_0`, `m_{n-1} = l_{n-2}`, else
  `m_k = unit(l_{k-1} + l_k)`. The section plane of station k holds `X` and is normal to `m_k`.
- In-plane normal of station k: `u0_k = (-X) x m_k`, the upper side of a section with no twist.
- Mitre scale: `sigma_k = 1 / (m_k . l)`, with `l` one of the two segments at the station (the
  two give the same value). It is 1 at an end station and at a station with no bend.
- Shear: `kappa_k` is the mean, over the segments j at the station, of
  `[(n_j . m_k) / (l_j . m_k)] (d_j . X) / |d_j - (d_j . X) X|`, with `n_j = unit(-X x l_j)`.
  It is 0 at an end station and at a station with no bend. It moves a section point along x in
  proportion to its height, so that each side of a swept bend keeps its own section.
- Twist first: the section turns by the twist in its own axes, `a = x cos(tw_k) + y sin(tw_k)`,
  `b = y cos(tw_k) - x sin(tw_k)`, with `(x, y)` in the unit-chord axes of the airfoil:
  `y = camber(x)` for the mean surface, `y = surface(x, side)` for the loft.
- Station curve: `P_k(x, y) = E_k + ch_k [a (-X) + b (sigma_k u0_k - kappa_k X)]`. With no bend
  this is `E_k + ch_k (x c_k + y u_k)`, with `c_k = -X cos(tw_k) + (m_k x -X) sin(tw_k)` and
  `u_k = c_k x m_k`: the chord turned by the twist in the section plane, right-hand about `m_k`.
  A positive twist moves the trailing edge toward the lower side. At a bend, the twist of the
  station is the twist of each of the two sides in its own streamwise plane.
- Between two stations the surface is ruled: `(1 - t) P_k + t P_{k+1}`, point to point, with `t`
  the fraction of `eta` between the two stations. `eta` is the fraction of the length along the
  leading edges (`hydrosandbox.mesh.plan.station_eta`).
- A bend is refused when `l_{k-1} . l_k < cos(BEND_LIMIT_RAD)`.

When the rule is exact. Take a side of a bend with the same chord, twist and airfoil at its two
stations. The rule makes that side the prism of its own section (the airfoil cut normal to the
lateral direction of that side, at its twist) when the two sides of the bend mirror each other
in the section plane of the station: the root of a V foil, with sweep and twist, and any bend of
an unswept part. When the two sides are swept the same way along the span (a swept wing that
goes on into a swept winglet, a swept wing with a dihedral kink), one flat station curve cannot
serve both sides. The mean shear is used. Then each point of a side is moved along x from the
prism of its section by up to `0.5 tan(bend / 2) |tan(sweep_in) + tan(sweep_out)| |b|max` of
the chord, with the sweeps signed along the span; its distance from the prism, normal to the
side, is this value times the cosine of the sweep of the side. It is 0 for mirrored sweeps.
Distance from the prism, NACA 4412: 4.3e-3 chord for a 10 degree kink of a wing swept 30
degrees; 4.9e-2 chord for a 90 degree corner with both sides swept 30 degrees. With taper the
side is a ruled surface, not a prism, and the same comparison gives 4e-3 chord for a taper of 2
to 1 on a 30 degree V.

A part cut by the CAD binding (`hydrosandbox.cad.binding`) has no such error at its stations:
the binding stores each cut with the inverse of this rule (the height divided by `sigma`, the
shear taken out), so the loft gives the cut back at every station, whatever the sweep. The error
above is about a part made from nominal airfoils: a part that a person writes, or a part that a
script makes from nominal sections (the MiniPOC from its `.foil` files, which has no bend).

The design records the rule in its section 18 ("Sections and bends").
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from types import MappingProxyType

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


def _read_only(values: ArrayLike) -> NDArray[np.float64]:
    array = np.array(values, dtype=np.float64)
    array.setflags(write=False)
    return array


_X = _read_only([1.0, 0.0, 0.0])
"""The body x axis. Read-only."""


@dataclass(frozen=True, eq=False)
class StationFrames:
    """The frames at the n sections of a lifting part, by the station rule (module docstring).
    The arrays are read-only copies, in body axes at zero joint angles.

    - `edge` (n, 3): the leading edge `E_k`.
    - `chord_m` (n,): the chord `ch_k`.
    - `twist_rad` (n,): the twist `tw_k`.
    - `m` (n, 3): the unit lateral direction of the station, the normal of the section plane.
    - `u0` (n, 3): the unit in-plane normal `(-X) x m`, the upper side with no twist.
    - `sigma` (n,): the mitre scale.
    - `kappa` (n,): the shear along x.
    - `lateral` (n - 1, 3): the unit lateral direction of each segment.

    A frame record is a computed value: it compares and hashes by identity.
    """

    edge: NDArray[np.float64]
    chord_m: NDArray[np.float64]
    twist_rad: NDArray[np.float64]
    m: NDArray[np.float64]
    u0: NDArray[np.float64]
    sigma: NDArray[np.float64]
    kappa: NDArray[np.float64]
    lateral: NDArray[np.float64]

    def __post_init__(self) -> None:
        for name in ("edge", "chord_m", "twist_rad", "m", "u0", "sigma", "kappa", "lateral"):
            object.__setattr__(self, name, _read_only(getattr(self, name)))

    def c(self) -> NDArray[np.float64]:
        """The unit chord direction of the section before the mitre, at each station (n, 3):
        `-X cos(tw) + (m x -X) sin(tw)`. With no bend this is the chord of the station curve. At
        a bend with twist the chord of the station curve is `cos(tw) (-X) - sin(tw) (sigma u0 -
        kappa X)`, which is not this vector."""
        cos, sin = np.cos(self.twist_rad)[:, None], np.sin(self.twist_rad)[:, None]
        return -_X * cos + np.cross(self.m, -_X) * sin

    def u(self) -> NDArray[np.float64]:
        """The unit upper direction of the section before the mitre, at each station (n, 3):
        `c x m`, with `c` of `c()`. With no bend this is the upper direction of the station
        curve; at a bend the station curve has `sigma u0 - kappa X` in place of `u0`."""
        return np.cross(self.c(), self.m)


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
    u0 = np.cross(-_X, m)
    sigma = 1.0 / np.sum(m * np.concatenate((lateral, lateral[-1:])), axis=1)
    # Shear: the term of each segment at each station, then the mean over the segments there.
    normal = np.cross(-_X, lateral)  # unit: each lateral direction is normal to X
    tan_sweep = (edges[1:, 0] - edges[:-1, 0]) / size
    before = np.sum(normal * m[1:], axis=1) / np.sum(lateral * m[1:], axis=1) * tan_sweep
    after = np.sum(normal * m[:-1], axis=1) / np.sum(lateral * m[:-1], axis=1) * tan_sweep
    count = np.full(len(sections), 2.0)
    count[[0, -1]] = 1.0
    kappa = (np.concatenate(([0.0], before)) + np.concatenate((after, [0.0]))) / count
    return StationFrames(
        edge=edges,
        chord_m=chords,
        twist_rad=twists,
        m=m,
        u0=u0,
        sigma=sigma,
        kappa=kappa,
        lateral=lateral,
    )


def mean_surface(
    part: LiftingPart, eta: NDArray[np.float64], x_over_c: NDArray[np.float64]
) -> tuple[NDArray[np.float64], NDArray[np.float64]]:
    """The mean surface of `part`: the nodes `(len(eta), len(x_over_c), 3)` and the upper vector
    `(len(eta), 3)` at each `eta`.

    The nodes are the ruled blend of the station curves with `y = camber(x)`. The upper vector
    is the same blend of the y direction of the station curves, `dP / dy / ch =
    sin(tw) (-X) + cos(tw) (sigma u0 - kappa X)`; it is not made unit. `eta` and `x_over_c` are
    in [0, 1].
    """
    site = caller_site()
    frames = station_frames(part)
    eta = _fractions(part, "eta", eta, site)
    x = _fractions(part, "x_over_c", x_over_c, site)
    camber = np.array([section.airfoil.camber(x) for section in part.sections])
    curves = _curves(frames, np.broadcast_to(x, camber.shape), camber)
    segment, t = _segments(part, eta)
    normal = _normal_axis(frames)
    rise = np.sin(frames.twist_rad)[:, None] * -_X + np.cos(frames.twist_rad)[:, None] * normal
    upper = (1.0 - t)[:, None] * rise[segment] + t[:, None] * rise[segment + 1]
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


CHORD_POINTS = MappingProxyType({"le": 0.0, "qc": 0.25, "te": 1.0})
"""The named points of a station, as a fraction of the chord on its chord line
(`station_points`): the leading edge, the quarter chord and the trailing edge."""


def station_points(part: LiftingPart, fraction: float) -> NDArray[np.float64]:
    """The point at `fraction` of the chord on the chord line of each station (n, 3): the
    station curve at `y = 0`, `E + ch x [cos(tw) (-X) - sin(tw) (sigma u0 - kappa X)]`. With no
    bend this is `E + ch x c`. Body axes at zero joint angles; the points are on the loft."""
    frames = station_frames(part)
    twist = frames.twist_rad[:, None]
    normal = frames.sigma[:, None] * frames.u0 - frames.kappa[:, None] * _X
    chord = np.cos(twist) * -_X - np.sin(twist) * normal
    return frames.edge + fraction * frames.chord_m[:, None] * chord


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
    """The station curves `E_k + ch_k [a (-X) + b (sigma_k u0_k - kappa_k X)]`, with the
    twisted coordinates `a`, `b` of `(x, y)`; `x` and `y` are (n, p)."""
    cos, sin = np.cos(frames.twist_rad)[:, None], np.sin(frames.twist_rad)[:, None]
    a = x * cos + y * sin
    b = y * cos - x * sin
    shape = a[:, :, None] * -_X + b[:, :, None] * _normal_axis(frames)[:, None, :]
    return frames.edge[:, None, :] + frames.chord_m[:, None, None] * shape


def _normal_axis(frames: StationFrames) -> NDArray[np.float64]:
    """The axis of the normal coordinate `b` at each station: `sigma u0 - kappa X` (n, 3)."""
    return frames.sigma[:, None] * frames.u0 - frames.kappa[:, None] * _X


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
