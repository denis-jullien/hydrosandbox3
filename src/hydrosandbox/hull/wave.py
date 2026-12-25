"""The wave drag of a slender hull in steady motion (hull design 4, section 2).

**The integral.** The thin-ship theory of Michell in the form of `tuck1987` section 4. With
`Y(x, z)` the half width of the hull at the depth z, `k = g / U^2` and t the angle of a wave,

    F(x, t) = int Y exp(-k z sec^2 t) dz,   P + i Q = int F exp(i k x sec t) dx
    R = 4 rho g^4 / (pi U^6) int_0^(pi/2) (P^2 + Q^2) sec^5 t dt

Y is linear between its points in z and in x, and those two integrals are then exact (the rule of
`tuck1987` in z; the same idea in x, in place of his parabolas). The hull is upright and alone:
`godo2024` section 3.3 neglects the effect of a second hull from a Froude number of 0.6 to 1.0.

**The hollow.** The water leaves the transom and closes behind it. The hollow closes the hull
(`godo2024` section 3.1): constant width, and a depth that goes with `1 - (s / l)^1.5` at the
distance s behind the transom (his eq. 8 with no angle at the stern). He gives the length for one
model of 1.6 m: half of the depth is closed at 0.235 m at a Froude number of 0.9, and the length
goes with `U^(2/3)`. HS scales this with the wet length (a choice: he leaves the scale open). An
error of 10 % in the length changes his total drag by 0.05 %.

**The tables.** `wave_tables` gives the drag, divided by the density, on a grid of the speed, the
slope of the hull against the water and the depth of its deepest station. `strips` is the
backward pressure force of the strip method for the same steady motion (`HullStrips`), which the
wave drag replaces: a 2.5-D theory gives the divergent part of the same waves (`faltinsen2005`
section 4.3.3). So a step adds `wave - strips`. This composition is a choice of HS.

**The transom term.** The hollow is at the pressure of the air and gives no force, so the integral
over the hull and its hollow already has the loss of pressure at a dry transom. `godo2024` eq. 11
adds that loss as one more term; HS does not (`docs/validation/hull.md`, section 8).
"""

from collections.abc import Callable
from dataclasses import dataclass
from functools import cached_property

import numpy as np
from numpy.typing import ArrayLike, NDArray

from hydrosandbox.hull.tables import cut

__all__ = ["FROUDE", "SLOPE", "WaveTables", "half_widths", "wave_drag", "wave_tables",
           "with_hollow"]

Array = NDArray[np.float64]

FROUDE = (0.0, 0.15, 0.2, 0.25, 0.3, 0.35, 0.4, 0.45, 0.5, 0.55, 0.6, 0.7, 0.8, 0.9, 1.0, 1.2, 1.4,
          1.7, 2.0, 2.5, 3.0)
"""The speeds of the tables, `U / sqrt(g L)` with L the length of the hull."""
SLOPE = tuple(round(0.04 * i, 2) for i in range(-7, 8))
"""The slopes of the tables: how much deeper the hull is for each metre forward."""
DEPTHS = 16
PLACES, LEVELS, ANGLES = 121, 24, 240  # of the integrals: half of each moves the drag under 1 %
HOLLOW = 0.235 / 1.6 / 0.9 ** (2 / 3) * 2 ** (2 / 3)  # length / wet length at a Froude number of 1


@dataclass(frozen=True, eq=False)
class WaveTables:
    """The tables (module docstring): U speeds, T slopes, D depths; each array is read-only.

    - `speed_ms` (U), `slope` (T), `deepest_m` (D): the grids.
    - `wave_m4s2`, `strips_m4s2` (U, T, D): the two drags divided by the density."""

    speed_ms: Array
    slope: Array
    deepest_m: Array
    wave_m4s2: Array
    strips_m4s2: Array

    def added(self, speed_ms: float, slope: float, deepest_m: float) -> float:
        """`wave - strips` at one point, linear between the grid points. Outside the grid: the
        value at its edge. 0 for a dry hull and for a hull that goes backward."""
        if deepest_m <= 0.0 or speed_ms <= 0.0:
            return 0.0
        value = self._net
        for grid, at in ((self.speed_ms, speed_ms), (self.slope, slope),
                         (self.deepest_m, deepest_m)):
            at = min(max(at, float(grid[0])), float(grid[-1]))
            i = min(int(np.searchsorted(grid, at, side="right")) - 1, len(grid) - 2)
            share = (at - float(grid[i])) / float(grid[i + 1] - grid[i])
            value = (1.0 - share) * value[i] + share * value[i + 1]
        return float(value)

    @cached_property
    def _net(self) -> Array:
        return self.wave_m4s2 - self.strips_m4s2


def half_widths(triangles_m: ArrayLike, x_m: Array, z_m: Array) -> Array:
    """The half width (X, Z) of the closed mesh (T, 3, 3) at the places `x_m` and the levels `z_m`
    (down) of its own axes: half of the solid on the horizontal line there."""
    tri = np.asarray(triangles_m, dtype=np.float64)
    found = np.zeros((len(x_m), len(z_m)))
    for i, x in enumerate(x_m):
        for loop in cut(tri, float(x)):
            (y0, z0), (y1, z1) = loop[:-1].T, loop[1:].T
            up, down = z0[:, None] > z_m, z1[:, None] > z_m
            crossed = up != down
            share = np.divide(z_m - z0[:, None], (z1 - z0)[:, None], where=crossed,
                              out=np.zeros(crossed.shape))
            y = y0[:, None] + share * (y1 - y0)[:, None]
            # Outward is (-dz, dy): the solid ends to starboard where the contour goes up.
            found[i] += 0.5 * np.sum(np.where(crossed, np.where(up, y, -y), 0.0), axis=0)
    return found


def with_hollow(x_m: Array, z_m: Array, half_m: Array, speed_ms: float, gravity_ms2: float
                ) -> tuple[Array, Array]:
    """The places and the half widths of the wet hull `half_m` (X, Z) at the depths `z_m` from 0,
    with its hollow behind `x_m[0]` (module docstring). `x_m` has equal steps."""
    transom = half_m[0]
    if not transom.any():
        return x_m, half_m
    wet = x_m[half_m.any(axis=1)]
    step = float(x_m[1] - x_m[0])
    length = float(np.ptp(wet)) + step
    froude = speed_ms / np.sqrt(gravity_ms2 * length)
    end = max(HOLLOW * froude ** (2 / 3) * length, step)
    behind = step * np.arange(int(np.ceil(end / step)), 0, -1)
    open_ = 1.0 - np.minimum(behind / end, 1.0) ** 1.5
    rows = [np.interp(z_m, z_m * share, transom, right=0.0) if share > 1e-9
            else np.zeros(len(z_m)) for share in open_]
    return np.concatenate([x_m[0] - behind, x_m]), np.concatenate([rows, half_m])


def wave_drag(x_m: Array, z_m: Array, half_m: Array, speed_ms: float, gravity_ms2: float,
              angles: int = ANGLES) -> float:
    """The wave drag divided by the density (m4/s2) of the closed hull `half_m` (X, Z) at `x_m`
    and the depths `z_m` from 0, each with equal steps (module docstring)."""
    k = gravity_ms2 / speed_ms**2
    dx, dz = float(x_m[1] - x_m[0]), float(z_m[1] - z_m[0])
    sec = 1.0 / np.cos(np.pi / 2 * (np.arange(angles) + 0.5) / angles)
    a = np.minimum(k * sec**2 * dz, 500.0)
    # int of a linear Y times exp(-a s) over one layer: the shares of its upper and lower point.
    fall = np.exp(-a)
    small = a < 1e-3
    upper = np.where(small, 0.5 - a / 6, (a - 1 + fall) / np.where(small, 1.0, a) ** 2)
    lower = np.where(small, 0.5 - a / 3, (1 - fall - a * fall) / np.where(small, 1.0, a) ** 2)
    layer = np.exp(-np.outer(a, np.arange(len(z_m) - 1)))
    weight = np.zeros((angles, len(z_m)))
    weight[:, :-1] += upper[:, None] * layer
    weight[:, 1:] += lower[:, None] * layer
    f = dz * weight @ half_m.T
    phase = k * np.outer(sec, x_m - x_m[0])
    flat = dx * np.sinc(k * sec * dx / (2 * np.pi)) ** 2
    p, q = flat * np.sum(f * np.cos(phase), axis=1), flat * np.sum(f * np.sin(phase), axis=1)
    return float(4 * gravity_ms2**4 / (np.pi * speed_ms**6)
                 * np.sum((p**2 + q**2) * sec**5) * np.pi / 2 / angles)


def wave_tables(triangles_m: ArrayLike, *, deepest_m: float, gravity_ms2: float,
                strips: Callable[[float, float, float], float]) -> WaveTables:
    """The tables of the closed mesh `triangles_m` (T, 3, 3) in body axes, to the depth
    `deepest_m` of the deepest station. `strips(speed, slope, deepest)`: the backward pressure force
    of the strip method divided by the density."""
    tri = np.asarray(triangles_m, dtype=np.float64)
    aft, bow = float(tri[..., 0].min()), float(tri[..., 0].max())
    top, low = float(tri[..., 2].min()), float(tri[..., 2].max())
    # The end planes are read a hair inside the mesh, so that the transom has its width.
    x = np.linspace(aft, bow, PLACES)
    hair = 1e-6 * (bow - aft)
    levels = np.linspace(top, low, 8 * LEVELS + 1)
    solid = half_widths(tri, np.clip(x, aft + hair, bow - hair), levels)
    keel = np.array([levels[row > 0.0].max() if (row > 0.0).any() else top for row in solid])
    speeds = np.array(FROUDE) * np.sqrt(gravity_ms2 * (bow - aft))
    slopes, depths = np.array(SLOPE), deepest_m * np.linspace(0.0, 1.0, DEPTHS) ** 2
    wave = np.zeros((len(speeds), len(slopes), len(depths)))
    old = np.zeros(wave.shape)
    for t, slope in enumerate(slopes):
        under = slope * x  # how much deeper a station is than the station at x = 0
        for d, deep in enumerate(depths[1:], start=1):
            surface = float((keel + under).max()) - deep - under  # its level at each station
            z = np.linspace(0.0, deep, LEVELS + 1)
            half = np.array([np.interp(level + z, levels, row, left=0.0, right=0.0)
                             for level, row in zip(surface, solid, strict=True)])
            for u, speed in enumerate(speeds[1:], start=1):
                wave[u, t, d] = wave_drag(*_placed(x, z, half, float(speed), gravity_ms2),
                                          float(speed), gravity_ms2)
                old[u, t, d] = strips(float(speed), float(slope), float(deep))
    arrays = (speeds, slopes, depths, wave, old)
    for array in arrays:
        array.setflags(write=False)
    return WaveTables(*arrays)


def _placed(x: Array, z: Array, half: Array, speed: float, gravity: float
            ) -> tuple[Array, Array, Array]:
    places, closed = with_hollow(x, z, half, speed, gravity)
    return places, z, closed
