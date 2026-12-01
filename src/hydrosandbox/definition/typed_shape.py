"""The typed shape: the shape of a lifting part made from the sections that the person gives.

The station rule is in the docstring of `hydrosandbox.mesh.stations`. It moves to this module
when the functions of that module go (stage 1, Task 4).
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass
from functools import cached_property
from typing import TYPE_CHECKING

import numpy as np
from numpy.typing import ArrayLike, NDArray

from hydrosandbox._checks import refused
from hydrosandbox._site import caller_site
from hydrosandbox.definition.airfoil import Airfoil
from hydrosandbox.definition.shape import Corner, Shape, Station
from hydrosandbox.errors import InvalidGeometry

if TYPE_CHECKING:
    from hydrosandbox.definition.parts import LiftingPart, Section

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


class TypedShape(Shape):
    """The shape of a lifting part made from its sections, by the station rule.

    Making the shape computes nothing. Each costly value (the segment lengths, the stations, the
    frames) is computed at its first ask and kept. A geometry error (two sections with one
    leading edge, a segment along x, a bend above `BEND_LIMIT_RAD`) is raised by the first call
    that needs the value, with the declaration site of the part.

    At the `eta` of a section (`eta == stations[k]`, for example `0.0` or `1.0`) each call gives
    the value of the station rule at that section. Between two sections:

    - `mean_surface`, `surface` and `chord_line` give the ruled blend of the station rule;
    - `station` gives the linear blend of the leading edge, the chord and the twist, with the
      lateral direction of the segment;
    - `airfoil` gives the airfoil of the two sections if they have one airfoil, and refuses two
      different airfoils: there the surface is a blend of points, not one airfoil. `airfoils`
      gives the airfoil at each section.
    """

    sections: tuple[Section, ...]

    def __init__(self, sections: Sequence[Section], owner: str, declared_at: str) -> None:
        super().__init__(owner, declared_at)
        self.sections = tuple(sections)

    def __getstate__(self) -> dict[str, object]:
        """The state for `pickle` and `copy`: the sections, the owner and the site. A copy
        computes each value again at its first ask."""
        return {"sections": self.sections, "owner": self.owner, "declared_at": self.declared_at}

    def __repr__(self) -> str:
        return f"TypedShape({self.owner}, {len(self.sections)} sections)"

    # Span measure

    @cached_property
    def _lengths(self) -> NDArray[np.float64]:
        """The distance between the leading edges of successive sections. Each one is > 0."""
        edges = np.array([section.le_m for section in self.sections], dtype=np.float64)
        lengths = np.linalg.norm(np.diff(edges, axis=0), axis=1)
        if not np.all(lengths > 0.0):
            index = int(np.argmin(lengths))
            owner = self.owner
            raise InvalidGeometry(
                f"{owner}: sections {index} and {index + 1} have the same leading edge, "
                f"declared at {self.declared_at}",
                data={"owner": owner, "segment": index, "site": self.declared_at},
            )
        lengths.setflags(write=False)
        return lengths

    @property
    def length_m(self) -> float:
        """The length of the leading-edge line: the sum of the segment lengths."""
        return float(np.sum(self._lengths))

    @property
    def stations(self) -> NDArray[np.float64]:
        """`eta` of each section: 0 at the first section, 1 at the last. Read-only."""
        return self._stations

    @cached_property
    def _stations(self) -> NDArray[np.float64]:
        lengths = self._lengths
        eta = np.concatenate(([0.0], np.cumsum(lengths) / np.sum(lengths)))
        eta[-1] = 1.0
        eta.setflags(write=False)
        return eta

    @property
    def mean_chord_m(self) -> float:
        """The mean chord over the span length. The chord is linear between two sections."""
        return self._mean_chord_m

    @cached_property
    def _mean_chord_m(self) -> float:
        lengths = self._lengths
        chords = np.array([section.chord_m for section in self.sections], dtype=np.float64)
        return float(np.sum(lengths * 0.5 * (chords[:-1] + chords[1:])) / np.sum(lengths))

    # Station rule

    @cached_property
    def frames(self) -> StationFrames:
        """The frames at the sections, by the station rule.

        Raises `InvalidGeometry` for two sections with the same leading edge, and the error of
        `refused` (`InvalidDefinition`) for a segment along x and for a bend above
        `BEND_LIMIT_RAD`. The chord direction is always normal to the lateral direction of its
        station, so it cannot be along it.
        """
        sections = self.sections
        owner = self.owner
        edges = np.array([section.le_m for section in sections], dtype=np.float64)
        chords = np.array([section.chord_m for section in sections], dtype=np.float64)
        twists = np.array([section.twist_rad for section in sections], dtype=np.float64)
        lengths = self._lengths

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
                self.declared_at,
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
                self.declared_at,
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

    @cached_property
    def _chord(self) -> NDArray[np.float64]:
        """`frames.c()` at each section (n, 3), computed one time. Read-only."""
        return _read_only(self.frames.c())

    @cached_property
    def _turns(self) -> NDArray[np.float64]:
        """The turn of the 3-D line through the leading edges at each inner section (n - 2,):
        the angle between the unit vectors of the segments `k - 1 -> k` and `k -> k + 1`."""
        edges = np.array([section.le_m for section in self.sections], dtype=np.float64)
        along = np.diff(edges, axis=0) / self._lengths[:, None]
        cosines = np.clip(np.sum(along[:-1] * along[1:], axis=1), -1.0, 1.0)
        return _read_only(np.arccos(cosines))

    @property
    def corners(self) -> tuple[Corner, ...]:
        """One corner for each inner section where the leading-edge line turns (`turn_rad` is not
        0), where the mitre scale is not 1, or where the two lateral directions differ in one bit
        or more. It needs the frames, so it raises the errors of `frames` (ruling S9)."""
        return self._corners

    @cached_property
    def _lateral_cos(self) -> NDArray[np.float64]:
        """The cosine of the two lateral directions at each inner section (n - 2,), clipped to
        [-1, 1]: the expression of `gates.normals`, on all rows at one time."""
        lateral = self.frames.lateral
        return _read_only(np.clip(np.sum(lateral[1:] * lateral[:-1], axis=1), -1.0, 1.0))

    @cached_property
    def _corners(self) -> tuple[Corner, ...]:
        frames = self.frames
        turns = self._turns
        cosines = self._lateral_cos
        stations = self.stations
        found: list[Corner] = []
        for k in range(1, len(self.sections) - 1):
            turn = float(turns[k - 1])
            lateral = frames.lateral[k - 1 : k + 1]
            mitre = float(frames.sigma[k])
            if turn != 0.0 or mitre != 1.0 or lateral[0].tobytes() != lateral[1].tobytes():
                where = f"section {k}"
                cos = float(cosines[k - 1])
                found.append(Corner(float(stations[k]), where, turn, lateral, mitre, cos))
        return tuple(found)

    @property
    def airfoils(self) -> tuple[tuple[float, Airfoil], ...]:
        """`(eta, airfoil)` of each section, in section order."""
        return self._airfoils

    @cached_property
    def _airfoils(self) -> tuple[tuple[float, Airfoil], ...]:
        return tuple(
            (float(eta), section.airfoil)
            for eta, section in zip(self.stations, self.sections, strict=True)
        )

    # Surfaces

    def mean_surface(
        self, eta: ArrayLike, x_over_c: ArrayLike
    ) -> tuple[NDArray[np.float64], NDArray[np.float64]]:
        """The mean surface: the nodes `(len(eta), len(x_over_c), 3)` and the upper vector
        `(len(eta), 3)` at each `eta`.

        The nodes are the ruled blend of the station curves with `y = camber(x)`. The upper vector
        is the same blend of the y direction of the station curves, `dP / dy / ch =
        sin(tw) (-X) + cos(tw) (sigma u0 - kappa X)`; it is not made unit. `eta` and `x_over_c`
        are in [0, 1].
        """
        site = caller_site()
        frames = self.frames
        eta = self._fractions("eta", eta, site)
        x = self._fractions("x_over_c", x_over_c, site)
        camber = np.array([section.airfoil.camber(x) for section in self.sections])
        curves = _curves(frames, np.broadcast_to(x, camber.shape), camber)
        segment, t = _segments(self.stations, eta)
        normal = _normal_axis(frames)
        rise = np.sin(frames.twist_rad)[:, None] * -_X + np.cos(frames.twist_rad)[:, None] * normal
        upper = (1.0 - t)[:, None] * rise[segment] + t[:, None] * rise[segment + 1]
        return _blend(curves, segment, t), upper

    def surface(
        self, eta: ArrayLike, s: ArrayLike
    ) -> tuple[NDArray[np.float64], NDArray[np.float64]]:
        """The upper and the lower surface: points `(len(eta), len(s), 3)` each.

        `s` in [0, 1] is the chordwise parameter: 0 at the leading-edge point of each airfoil (its
        smallest x), 1 at the trailing edge, linear in x between them. Two stations with different
        airfoils join at the same `s`, point to point. Between two stations the surface is ruled.
        """
        site = caller_site()
        frames = self.frames
        eta = self._fractions("eta", eta, site)
        s = self._fractions("s", s, site)
        airfoils = [section.airfoil for section in self.sections]
        x = np.array([s + airfoil.upper[0][0] * (1.0 - s) for airfoil in airfoils])
        segment, t = _segments(self.stations, eta)
        surfaces: list[NDArray[np.float64]] = []
        for side in ("upper", "lower"):
            y = np.array([airfoil.surface(x[k], side) for k, airfoil in enumerate(airfoils)])
            surfaces.append(_blend(_curves(frames, x, y), segment, t))
        return surfaces[0], surfaces[1]

    def chord_line(self, eta: ArrayLike, fraction: float) -> NDArray[np.float64]:
        """The point at `fraction` of the chord on the chord line at each `eta` (len(eta), 3).

        At a section this is the station curve at `y = 0`,
        `E + ch x [cos(tw) (-X) - sin(tw) (sigma u0 - kappa X)]`; with no bend this is
        `E + ch x c`. Between two sections it is the ruled blend `(1 - t) P_k + t P_{k+1}` of the
        points of the two sections. Body axes at zero joint angles; the points are on the loft.
        """
        site = caller_site()
        frames = self.frames
        eta = self._fractions("eta", eta, site)
        twist = frames.twist_rad[:, None]
        normal = frames.sigma[:, None] * frames.u0 - frames.kappa[:, None] * _X
        chord = np.cos(twist) * -_X - np.sin(twist) * normal
        points = frames.edge + fraction * frames.chord_m[:, None] * chord
        segment, t = _segments(self.stations, eta)
        weight = t[:, None]
        line = (1.0 - weight) * points[segment] + weight * points[segment + 1]
        index, exact = _exact(self.stations, eta)
        line[exact] = points[index[exact]]
        return line

    # One place

    def station(self, eta: float) -> Station:
        """The frame at `eta`. At a section k: the frame of the station rule there (`le_m`,
        `chord_m`, `twist_rad`, `m` and `c()` of row k of `frames`). Between two sections: the
        linear blend of the leading edge, the chord and the twist, with the lateral direction of
        the segment; the chord direction is `c` of that twist and that lateral direction."""
        site = caller_site()
        frames = self.frames
        value = self._fraction("eta", eta, site)
        index, exact = _exact(self.stations, np.array([value]))
        if exact[0]:
            k = int(index[0])
            return Station(
                eta=value,
                le_m=frames.edge[k],
                chord_m=float(frames.chord_m[k]),
                twist_rad=float(frames.twist_rad[k]),
                lateral=frames.m[k],
                chord=self._chord[k],
            )
        segment, t = _segments(self.stations, np.array([value]))
        k, w = int(segment[0]), float(t[0])
        twist = (1.0 - w) * float(frames.twist_rad[k]) + w * float(frames.twist_rad[k + 1])
        lateral = frames.lateral[k]
        return Station(
            eta=value,
            le_m=_read_only((1.0 - w) * frames.edge[k] + w * frames.edge[k + 1]),
            chord_m=(1.0 - w) * float(frames.chord_m[k]) + w * float(frames.chord_m[k + 1]),
            twist_rad=twist,
            lateral=lateral,
            chord=_read_only(-_X * np.cos(twist) + np.cross(lateral, -_X) * np.sin(twist)),
        )

    def airfoil(self, eta: float) -> Airfoil:
        """The airfoil at `eta`: the airfoil of the section at the `eta` of a section, and between
        two sections their airfoil if the two have one airfoil. Two different airfoils are
        refused (ruling S4 of stage 1): the surface between them is a blend of points."""
        site = caller_site()
        stations = self.stations
        value = self._fraction("eta", eta, site)
        index, exact = _exact(stations, np.array([value]))
        if exact[0]:
            return self.sections[int(index[0])].airfoil
        segment, _ = _segments(stations, np.array([value]))
        k = int(segment[0])
        first, second = self.sections[k].airfoil, self.sections[k + 1].airfoil
        if first == second:
            return first
        raise refused(
            self.owner,
            f"eta={value:g} is between sections {k} and {k + 1}, which have two different "
            f"airfoils ({first.name!r} and {second.name!r}): the surface there is a blend of "
            "points, not one airfoil; read the airfoils of the sections (`airfoils`)",
            site,
            field="eta",
            sections=[k, k + 1],
        )


def typed_shape(part: LiftingPart) -> TypedShape:
    """The typed shape of `part`. Raises `TypeError` for an object that is not a `Foil` or a
    `Strut`, and for a part with another kind of shape."""
    from hydrosandbox.definition.parts import Foil, Strut  # parts imports this module

    if not isinstance(part, Foil | Strut):
        raise TypeError(f"typed_shape: the part is {type(part).__name__}, give a Foil or a Strut")
    shape = part.shape
    if not isinstance(shape, TypedShape):
        raise TypeError(
            f"typed_shape: {shape.owner} has a shape of kind {type(shape).__name__}, not a "
            "typed shape"
        )
    return shape


def _exact(
    stations: NDArray[np.float64], eta: NDArray[np.float64]
) -> tuple[NDArray[np.intp], NDArray[np.bool_]]:
    """The section of each `eta` and True where `eta` is exactly the `eta` of that section."""
    index = np.minimum(np.searchsorted(stations, eta), stations.size - 1)
    return index, stations[index] == eta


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
    stations: NDArray[np.float64], eta: NDArray[np.float64]
) -> tuple[NDArray[np.intp], NDArray[np.float64]]:
    """The segment of each `eta` and the fraction `t` of `eta` between its two stations."""
    segment = np.clip(np.searchsorted(stations, eta, side="right") - 1, 0, stations.size - 2)
    t = (eta - stations[segment]) / (stations[segment + 1] - stations[segment])
    return segment, t


def _blend(
    curves: NDArray[np.float64], segment: NDArray[np.intp], t: NDArray[np.float64]
) -> NDArray[np.float64]:
    """The ruled blend `(1 - t) P_k + t P_{k+1}` of the station curves, point to point."""
    weight = t[:, None, None]
    return (1.0 - weight) * curves[segment] + weight * curves[segment + 1]
