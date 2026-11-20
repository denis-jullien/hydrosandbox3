"""Airfoil sections.

An `Airfoil` holds two surfaces in chord axes: x/c along the chord line, y/c up. Each surface
starts at the leading-edge point (the point of smallest x) and ends at the trailing edge. On
each surface, x increases strictly.

Constructors:
- `Airfoil.naca4(code)`: a NACA 4-digit section. The NACA x axis is the chord line.
- `Airfoil.from_dat(path)`: a .dat file in Selig order or in Lednicer order.
- `Airfoil.from_points(name, xy)`: a point loop in Selig order.

A point loop (from a .dat file or from `from_points`) goes through one normalisation. A NACA
section does not. On a cambered section the two chord lines are a little different: the point
of the loop farthest from the trailing edge is not the NACA origin.

`camber` and `thickness` interpolate linearly on the stored points.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from functools import cached_property
from pathlib import Path
from typing import Literal, cast

import numpy as np
from numpy.typing import ArrayLike, NDArray

from hydrosandbox._checks import is_real
from hydrosandbox._site import caller_site
from hydrosandbox.errors import InvalidDefinition, InvalidGeometry

Points = tuple[tuple[float, float], ...]
"""Points (x/c, y/c) of one surface, from the leading edge to the trailing edge."""

_CHECK_X = (0.01, 0.99)
"""Range of x/c in which the upper surface must be above the lower surface."""

_REPEAT_TOL = 1e-9
"""Two consecutive loop points nearer than this fraction of the loop size are one point."""

_LEDNICER_COUNT = 1.5
"""A .dat file is in Lednicer order if both values of its first row are above this."""


@dataclass(frozen=True)
class Airfoil:
    """An airfoil section: two surfaces in chord axes, chord length 1.

    The constructor checks and enforces:

    - `name` is a text that is not empty;
    - `upper` and `lower` are sequences of 2 points or more, each point two real numbers
      (x/c, y/c), finite; the record keeps them as tuples of tuples of floats, so an airfoil
      made from arrays is hashable;
    - the two surfaces start at the same point, the leading-edge point;
    - on each surface, x increases strictly (so the leading-edge point is the point of
      smallest x);
    - the upper surface is above the lower surface from x/c 0.01 to 0.99.

    The surfaces end at the trailing edge, near x = 1: a point loop puts the midpoint of its two
    end points at x = 1; a NACA section ends at x = 1. The leading-edge point of a point loop is
    at x = 0. For a cambered NACA section it can be slightly negative (NACA 4412, n = 81:
    x = -2.94e-4), because the thickness is at right angles to the camber line.

    A wrong type of value raises `InvalidDefinition`; a wrong geometry raises
    `InvalidGeometry`.
    """

    name: str
    upper: Points
    lower: Points

    def __post_init__(self) -> None:
        site = caller_site()
        if not isinstance(self.name, str) or not self.name.strip():
            raise InvalidDefinition(
                f"airfoil name {self.name!r} is not a text with a character, declared at {site}",
                data={"name": self.name, "site": site},
            )
        upper = _surface_array(self.name, "upper", self.upper, site)
        lower = _surface_array(self.name, "lower", self.lower, site)
        if not np.array_equal(upper[0], lower[0]):
            raise _refused(
                self.name,
                f"the surfaces do not start at the same point (lower starts at x="
                f"{lower[0][0]:.6g}, y={lower[0][1]:.6g})",
                "upper",
                0,
                upper[0],
                site,
            )
        fault = _fault(upper, lower)
        if fault is not None:
            reason, side, position = fault
            point = (upper if side == "upper" else lower)[position]
            raise _refused(self.name, reason, side, position, point, site)
        object.__setattr__(self, "upper", _points(upper))
        object.__setattr__(self, "lower", _points(lower))

    # Constructors

    @classmethod
    def naca4(cls, code: str, n: int = 81) -> Airfoil:
        """A NACA 4-digit section with a closed trailing edge.

        `n` is the number of x stations, cosine-spaced from 0 to 1. The thickness is added at
        right angles to the camber line. The NACA x axis is the chord line.

        On a cambered section the upper surface goes a little forward of x = 0 near the leading
        edge. The surfaces therefore split at the point of smallest x, not at the NACA origin,
        so that x increases on each surface. So `camber(0)` is not 0 on a cambered section:
        measured for NACA 4412, n = 81, the split point is at x = -2.94e-4, y = 3.48e-3, and
        the mean of the two surfaces at x = 0 is 2.8e-3 chord. With 4 chordwise panels this
        turns the first panel by about 0.011 rad.
        """
        site = caller_site()
        if not (isinstance(code, str) and len(code) == 4 and code.isascii() and code.isdigit()):
            raise InvalidDefinition(
                f"NACA code {code!r} is not 4 digits, declared at {site}",
                data={"code": code, "site": site},
            )
        if n < 3:
            raise InvalidDefinition(
                f"NACA {code}: n={n} stations, give 3 or more, declared at {site}",
                data={"code": code, "n": n, "site": site},
            )
        camber_max = int(code[0]) / 100.0
        camber_at = int(code[1]) / 10.0
        thickness_max = int(code[2:]) / 100.0
        if thickness_max == 0.0:
            raise InvalidGeometry(
                f"NACA {code}: zero thickness, declared at {site}",
                data={"code": code, "site": site},
            )
        if camber_max > 0.0 and camber_at == 0.0:
            raise InvalidDefinition(
                f"NACA {code}: camber {camber_max:g} with its maximum at x/c = 0, "
                f"declared at {site}",
                data={"code": code, "site": site},
            )

        x = 0.5 * (1.0 - np.cos(np.linspace(0.0, np.pi, n)))
        # Camber line and thickness law: phillips2004, problem 1.12. For an open trailing edge
        # that source gives -1.015 in this full-thickness form (-0.1015 in the half-thickness
        # form). -1.036 (-0.1036) is the common closed-trailing-edge variant. It has no source
        # in the project corpus yet.
        full = thickness_max * (
            2.969 * np.sqrt(x) - 1.260 * x - 3.516 * x**2 + 2.843 * x**3 - 1.036 * x**4
        )
        half = 0.5 * full
        if camber_max > 0.0:
            fore = x <= camber_at
            u_fore = x / camber_at
            u_aft = (1.0 - x) / (1.0 - camber_at)
            y_c = camber_max * np.where(fore, 2.0 * u_fore - u_fore**2, 2.0 * u_aft - u_aft**2)
            slope = np.where(
                fore,
                2.0 * camber_max / camber_at**2 * (camber_at - x),
                2.0 * camber_max / (1.0 - camber_at) ** 2 * (camber_at - x),
            )
        else:
            y_c = np.zeros_like(x)
            slope = np.zeros_like(x)
        theta = np.arctan(slope)
        upper = np.column_stack([x - half * np.sin(theta), y_c + half * np.cos(theta)])
        lower = np.column_stack([x + half * np.sin(theta), y_c - half * np.cos(theta)])
        loop = np.vstack([upper[::-1], lower[1:]])
        i_le = int(np.argmin(loop[:, 0]))
        return cls(f"NACA {code}", _points(loop[: i_le + 1][::-1]), _points(loop[i_le:]))

    @classmethod
    def from_dat(cls, path: str | Path) -> Airfoil:
        """A section from a .dat file, in Selig order or in Lednicer order.

        Selig: one loop from the trailing edge over the upper surface to the leading edge, then
        over the lower surface to the trailing edge. Lednicer: a row with the two point counts,
        then the upper block and the lower block, each from the leading edge, separated by a
        blank line. Each count must equal the number of points in its block.

        A first line that is not two numbers is the name. If there is no such line, the name is
        the file stem. Errors name the file and the line of the bad point.
        """
        path = Path(path)
        name, loop, lines = _read_dat(path)
        upper, lower = _normalised(name, loop, [f"{path}:{k}" for k in lines])
        return cls(name, upper, lower)

    @classmethod
    def from_points(cls, name: str, xy: ArrayLike) -> Airfoil:
        """A section from a point loop of shape (n, 2) in Selig order, in any position and size."""
        upper, lower = _normalised(name, np.asarray(xy, dtype=float), None)
        return cls(name, upper, lower)

    # Queries

    @cached_property
    def _upper_xy(self) -> NDArray[np.float64]:
        return np.asarray(self.upper, dtype=float)

    @cached_property
    def _lower_xy(self) -> NDArray[np.float64]:
        return np.asarray(self.lower, dtype=float)

    def surface(
        self, x_over_c: ArrayLike, side: Literal["upper", "lower"]
    ) -> NDArray[np.float64]:
        """y/c of one surface at `x_over_c`, by linear interpolation."""
        if side == "upper":
            pts = self._upper_xy
        elif side == "lower":
            pts = self._lower_xy
        else:
            raise ValueError(f"side {side!r} is not 'upper' or 'lower'")
        x = np.asarray(x_over_c, dtype=float)
        return np.asarray(np.interp(x, pts[:, 0], pts[:, 1]), dtype=float)

    def camber(self, x_over_c: ArrayLike) -> NDArray[np.float64]:
        """Mean of the upper and lower y/c at `x_over_c`."""
        return 0.5 * (self.surface(x_over_c, "upper") + self.surface(x_over_c, "lower"))

    def thickness(self, x_over_c: ArrayLike) -> NDArray[np.float64]:
        """Full thickness over chord at `x_over_c`: upper y/c minus lower y/c."""
        return self.surface(x_over_c, "upper") - self.surface(x_over_c, "lower")

    @property
    def thickness_ratio(self) -> float:
        """Largest full thickness over chord.

        The thickness is linear between the x of the stored points, so its largest value is at
        one of them.
        """
        x = np.union1d(self._upper_xy[:, 0], self._lower_xy[:, 0])
        return float(np.max(self.thickness(x)))


def _points(xy: NDArray[np.float64]) -> Points:
    return tuple((float(x), float(y)) for x, y in xy)


def _refused(
    name: str,
    reason: str,
    side: str | None,
    index: int,
    point: NDArray[np.float64],
    site: str,
    *,
    loop: bool = False,
) -> InvalidGeometry:
    x, y = float(point[0]), float(point[1])
    where = f"loop point {index}" if loop else f"{side} point {index}"
    on = f" ({side} surface)" if loop and side is not None else ""
    return InvalidGeometry(
        f"airfoil {name!r}: {reason} at {where}{on} (x={x:.6g}, y={y:.6g}), declared at {site}",
        data={
            "name": name,
            "reason": reason,
            "side": side,
            "index": index,
            "point": (x, y),
            "site": site,
        },
    )


def _surface_array(name: str, side: str, points: object, site: str) -> NDArray[np.float64]:
    """The points of one surface as an (n, 2) array. A value that is not a sequence of pairs of
    real numbers raises `InvalidDefinition`; fewer than 2 points raise `InvalidGeometry`."""
    if isinstance(points, str) or not isinstance(points, Sequence | np.ndarray):
        raise InvalidDefinition(
            f"airfoil {name!r}: {side} is a {type(points).__name__}, give a sequence of "
            f"(x/c, y/c) points, declared at {site}",
            data={"name": name, "side": side, "site": site},
        )
    rows: list[tuple[float, float]] = []
    for index, point in enumerate(cast(Sequence[object], points)):
        pair = point if isinstance(point, Sequence | np.ndarray) else None
        if (
            pair is None
            or isinstance(pair, str)
            or len(pair) != 2
            or not all(is_real(value) for value in pair)
        ):
            raise InvalidDefinition(
                f"airfoil {name!r}: {side} point {index} is {point!r}, give two real numbers "
                f"(x/c, y/c), declared at {site}",
                data={"name": name, "side": side, "index": index, "site": site},
            )
        rows.append((float(pair[0]), float(pair[1])))
    xy = np.array(rows, dtype=float).reshape(-1, 2)
    if xy.shape[0] < 2:
        raise InvalidGeometry(
            f"airfoil {name!r}: {side} surface has {xy.shape[0]} point(s), give 2 or more, "
            f"declared at {site}",
            data={"name": name, "side": side, "count": xy.shape[0], "site": site},
        )
    bad = np.flatnonzero(~np.isfinite(xy).all(axis=1))
    if bad.size:
        i = int(bad[0])
        raise _refused(name, "coordinate is not finite", side, i, xy[i], site)
    return xy


def _fault(
    upper: NDArray[np.float64], lower: NDArray[np.float64]
) -> tuple[str, Literal["upper", "lower"], int] | None:
    """The first fault of two surfaces: (reason, side, position on that side), or None.

    The checks, in order: x increases strictly on the upper surface, then on the lower surface;
    upper is above lower between x = 0.01 and 0.99, upper points first, then lower points.
    """
    sides: tuple[tuple[Literal["upper", "lower"], NDArray[np.float64], NDArray[np.float64]], ...]
    sides = (("upper", upper, lower), ("lower", lower, upper))
    for side, pts, _ in sides:
        steps = np.flatnonzero(np.diff(pts[:, 0]) <= 0.0)
        if steps.size:
            return ("x does not increase", side, int(steps[0]) + 1)
    lo, hi = _CHECK_X
    for side, pts, other in sides:
        sign = 1.0 if side == "upper" else -1.0
        x = pts[:, 0]
        inside = (x >= lo) & (x <= hi)
        gap = sign * (pts[:, 1] - np.interp(x, other[:, 0], other[:, 1]))
        bad = np.flatnonzero(inside & (gap <= 0.0))
        if bad.size:
            return ("upper surface is not above lower surface", side, int(bad[0]))
    return None


def _normalised(
    name: str, loop: NDArray[np.float64], sites: Sequence[str] | None
) -> tuple[Points, Points]:
    """Normalise a point loop in Selig order. Return the upper and lower surfaces.

    Steps, in order: remove repeated points; find the leading edge as the point farthest from
    the trailing-edge midpoint; move it to the origin; turn the loop so that the trailing-edge
    midpoint is on +x; scale the chord to 1; split at the leading edge; check the surfaces.

    `sites[i]` names the declaration of input point i. If `sites` is None, all points have the
    site of the caller. An error gives the input index and the input coordinates of the point.
    """
    caller = caller_site()

    def refused(reason: str, index: int, side: str | None) -> InvalidGeometry:
        site = caller if sites is None else sites[index]
        return _refused(name, reason, side, index, loop[index], site, loop=True)

    if loop.ndim != 2 or loop.shape[1] != 2 or loop.shape[0] < 5:
        raise InvalidGeometry(
            f"airfoil {name!r}: a point loop needs shape (n, 2) with n >= 5, not {loop.shape}, "
            f"declared at {caller}",
            data={"name": name, "shape": loop.shape, "site": caller},
        )
    bad = np.flatnonzero(~np.isfinite(loop).all(axis=1))
    if bad.size:
        raise refused("coordinate is not finite", int(bad[0]), None)

    # Remove repeated points.
    size = float(np.max(np.ptp(loop, axis=0)))
    step = np.linalg.norm(np.diff(loop, axis=0), axis=1)
    keep = np.concatenate([[True], step > _REPEAT_TOL * size])
    index = np.flatnonzero(keep)
    pts = loop[keep]
    if size == 0.0 or len(pts) < 5:
        raise refused("fewer than 5 different points", 0, None)

    # Leading edge: the point farthest from the trailing-edge midpoint.
    te_mid = 0.5 * (pts[0] + pts[-1])
    i_le = int(np.argmax(np.linalg.norm(pts - te_mid, axis=1)))
    if i_le in (0, len(pts) - 1):
        raise refused(
            "leading edge (farthest point from the trailing-edge midpoint) is an end of the loop",
            int(index[i_le]),
            None,
        )

    # Move, turn and scale: leading edge at (0, 0), trailing-edge midpoint at (1, 0).
    chord = te_mid - pts[i_le]
    length = float(np.hypot(chord[0], chord[1]))
    c, s = chord / length
    turn = np.array([[c, -s], [s, c]])  # row @ turn: x' = c x + s y, y' = -s x + c y
    pts = (pts - pts[i_le]) @ turn / length

    # Split at the leading edge and check.
    upper, lower = pts[: i_le + 1][::-1], pts[i_le:]
    upper_index, lower_index = index[: i_le + 1][::-1], index[i_le:]
    fault = _fault(upper, lower)
    if fault is not None:
        reason, side, position = fault
        source = upper_index if side == "upper" else lower_index
        raise refused(reason, int(source[position]), side)
    return _points(upper), _points(lower)


def _read_dat(path: Path) -> tuple[str, NDArray[np.float64], list[int]]:
    """The name, the point loop in Selig order and the line number of each loop point."""
    name = path.stem
    rows: list[tuple[float, float]] = []
    lines: list[int] = []
    blocks: list[int] = []  # block number of each row; a blank line after a row starts a block
    block = 0
    first = True
    for k, text in enumerate(path.read_text().splitlines(), start=1):
        parts = text.split()
        if not parts:
            if rows and blocks[-1] == block:
                block += 1
            continue
        try:
            values = [float(v) for v in parts]
        except ValueError:
            values = None
        if values is None and first:
            name = text.strip()
        elif values is None or len(values) != 2:
            raise InvalidGeometry(
                f"{path}:{k}: {text.strip()!r} is not two numbers",
                data={"file": str(path), "line": k, "text": text},
            )
        else:
            rows.append((values[0], values[1]))
            lines.append(k)
            blocks.append(block)
        first = False

    if rows and rows[0][0] > _LEDNICER_COUNT and rows[0][1] > _LEDNICER_COUNT:
        return name, *_lednicer_loop(path, rows, lines, blocks)
    return name, np.array(rows, dtype=float).reshape(-1, 2), lines


def _lednicer_loop(
    path: Path, rows: list[tuple[float, float]], lines: list[int], blocks: list[int]
) -> tuple[NDArray[np.float64], list[int]]:
    """The Selig loop of a Lednicer file: the counts row, then the upper and the lower block.

    Each count must equal the number of points in its block. Blank lines separate the blocks.
    """
    counts = rows[0]
    data_blocks = blocks[1:]
    sizes = [data_blocks.count(b) for b in sorted(set(data_blocks))]
    if len(sizes) != 2 or counts != (float(sizes[0]), float(sizes[1])):
        found = " and ".join(str(n) for n in sizes)
        raise InvalidGeometry(
            f"{path}:{lines[0]}: Lednicer count {counts[0]:g} {counts[1]:g} does not match "
            f"the {len(sizes)} blocks of {found} points (give upper and lower blocks, "
            f"separated by a blank line)",
            data={"file": str(path), "line": lines[0], "counts": counts, "blocks": sizes},
        )
    n_upper = sizes[0]
    upper, lower = rows[1 : 1 + n_upper], rows[1 + n_upper :]
    upper_lines, lower_lines = lines[1 : 1 + n_upper], lines[1 + n_upper :]
    loop = np.array(upper[::-1] + lower, dtype=float).reshape(-1, 2)
    return loop, upper_lines[::-1] + lower_lines
