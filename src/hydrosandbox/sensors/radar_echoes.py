"""The echoes of a height radar: the rays of the beam cone on the sea surface (sensors design 6.4,
item 2; plan task 6).

- `Echo`: one echo, its range, its amplitude and the hull flag.
- `Footprint`: the beam cone and its rays.
- `echoes_of`: the echoes of one frame, or the reason when there is no echo.

Axes: NED, z down. The sea height `eta` is positive up, so the surface is at `z = -eta(n, e, t)`.
With no sea the surface is the calm water, `z = 0`.

The rays (the builder's choice, design 8). Ray `i` of `N` (from 0) has the angle `th_i` from the
boresight `b` and the turn `ph_i` about it:

    cos(th_i) = 1 - i / (N - 1) * (1 - cos(half angle))   (cos(th_0) = 1 when N = 1)
    ph_i = i * pi * (3 - sqrt(5))                          (the golden angle)
    d_i = cos(th_i) b + sin(th_i) (cos(ph_i) e1 + sin(ph_i) e2)

Equal steps of `cos(th)` give equal solid angles. Ray 0 is the central ray (the boresight), and
ray `N - 1` is on the edge of the cone. `e1` is the part of north at a right angle to `b` (east
when `|b . north| > 0.9`), and `e2 = b x e1`.

The hit (design 6.4, item 2). Each ray starts at the calm plane (`z = 0`; at the origin when the
origin is below the calm plane) and does `iterations` fixed-point updates: read the sea height at
the hit, put the hit on the ray where `z = -eta`. A ray meets the water when its angle from the
downward vertical (in NED) is not more than `Footprint.max_from_vertical_deg`, the last update
moved the hit by not more than `REACH_TOLERANCE_M`, and the range is above 0. The
update shrinks the error by about `|slope| tan(angle of the ray from the vertical)` each time.

The amplitude (origin a212sim). The amplitude is a function of the angle `th` between the ray and
the surface normal (the normal from the sea height gradient by central differences at the
hit: the slope of `Sea.height_and_slope` with the half base `_DIFFERENCE_STEP_M`, read by the
matrix path `Sea._matrix_height_and_slope`). It is the square root of
the geometric-optics backscatter of `a212sim`
(`doc/a212/physics.rst`, section 1; `a212sim/radar.py`, `_sigma0`, isotropic roughness; the
simulator also takes the square root of `sigma0` for the amplitude), divided by its value at
normal incidence:

    amplitude = sec(th)^2 exp(-tan(th)^2 / (2 ECHO_MSS))

No number is fitted. The shape and `ECHO_MSS` are those of `a212sim`. The closest-point bias then
comes from the geometry (design 6.4, item 5: it is not added a second time). The amplitude is 1 at
normal incidence. Each echo of a ray has the weight of its solid angle (`Footprint`, "The
weights"). The model has no antenna gain in the cone and no range spread `1 / R^2`; the A121
sensor (task 8) makes the sweep from these echoes.

The time: the sea is read at `t_s` exactly. The cost: one call of the sea for each iteration,
with all the rays in it (the origin is in the first call; the last call gives the height and the
central differences in one evaluation of the phases, as `Sea.height_and_slope`); no call with no
sea. The calls are the matrix path of `Sea` (`Sea._matrix_height`,
`Sea._matrix_height_and_slope`): no check (the origin and the time are checked finite here and
the points are made from the origin, so they are finite fp64), and the phase as one matrix
product. Its values differ
from those of `Sea.height_m` by the rounding (sensors design 10.2); the radar only reads, so the
flight does not change.
"""

import math
from dataclasses import dataclass, field
from itertools import repeat
from typing import Final

import numpy as np
from numpy.typing import ArrayLike, NDArray

from hydrosandbox._checks import check_real, refused
from hydrosandbox._site import caller_site
from hydrosandbox.health import Kind
from hydrosandbox.sea import Sea
from hydrosandbox.sensors.kinds import HOUSING_UNDER_WATER_KIND, RADAR_POINTS_AWAY_KIND

__all__ = ["ECHO_MSS", "REACH_TOLERANCE_M", "Echo", "Footprint", "echoes_of"]

ECHO_MSS: Final = 0.02
"""The mean square slope of the roughness that the sea does not resolve, in the amplitude law.
Origin: a212sim (the reference scenario of `doc/a212/simulation.rst`, "mss 0.02", and the default
of `SeaState.mss` in `a212sim/sea.py`). Real water: about 0.005 to 0.04 (the a212sim sweeps)."""

REACH_TOLERANCE_M: Final = 1e-3
"""The largest move of the hit in the last fixed-point update for a ray that meets the water, m.
No source (numerics): 1 mm is small next to the A121 error per frame of about 17 mm (a212sim)."""

_DIFFERENCE_STEP_M: Final = 0.01
"""The step of the central differences of the sea height gradient, m. No source (numerics): the
relative error is `(k h)^2 / 6`, 0.2 % for the shortest wave of 0.6 m that a212sim resolves."""

_COS_FLOOR: Final = 1e-6
"""The smallest cosine of the angle of incidence in the amplitude law. No source (numerics): it
keeps `sec^2` finite at grazing incidence, where the amplitude is 0 in float64."""

_GOLDEN_ANGLE_RAD: Final = math.pi * (3.0 - math.sqrt(5.0))
_NORTH_LIMIT: Final = 0.9
"""Above this `|b . north|` the azimuth reference of the rays is east (any value well below 1)."""


@dataclass(frozen=True)
class Echo:
    """One echo of a frame: its range from the radar (m), its amplitude (1 at normal incidence),
    the hull flag (True: the water, hull, water echo) and its weight: the share of the return
    that the ray stands for (`Footprint` docstring, "The weights"). The power of the echo in a
    sweep is `weight * amplitude^2`. The hull echo has the weight 1."""

    range_m: float
    amplitude: float
    hull: bool
    weight: float = 1.0


@dataclass(frozen=True)
class Footprint:
    """The beam cone of the radar and its rays (the module docstring gives the ray set).

    `half_angle_deg` has no default. The A121 datasheet (table 8, from simulation) gives the TX
    half power beam width as typical 53 deg (E-plane, 42 to 64) and 65 deg (H-plane, 52 to 78),
    so half angles of 26.5 and 32.5 deg. The value of the real boat (with a lens or not) is open
    (design 9, item 1). Range: 0 (a pencil beam) to below 90.
    `rays`: the count of rays (origin: the plan, 12). `iterations`: the fixed-point updates and
    the calls of the sea height (origin: the plan, 4; on the wave of 0.2 m amplitude and 30 m
    length of the tests, the largest range error is 3e-7 m after three updates and 5e-9 m after
    four).
    `max_from_vertical_deg`: a ray at a larger angle from the downward vertical (in NED) gives
    no echo, so a radar that points to the side gives no echo. Origin: a212sim (the facet bound
    `max_incidence_deg = 50.0` of `RadarConfig` in `a212sim/radar.py`, "facets considered": the
    simulator makes no facet farther from the nadir than this angle). Range: above 0, below 90.

    The weights (a quadrature of the cone). The rays are at equal steps `dc` of `cos(th)`, so
    each ray stands for the solid angle `2 pi dc` (the trapezoid rule: half of it for ray 0 and
    ray N - 1). The weight of a ray is its solid angle divided by `pi ECHO_MSS`: the integral of
    the squared amplitude law over the solid angle, on calm water at normal incidence, is
    `pi ECHO_MSS` to first order in `ECHO_MSS` (a212sim `physics.rst`, the glistening zone of
    angular radius `sqrt(mss / 2)` per axis). So the sum of `weight * amplitude^2` on calm water
    at normal incidence is about 1 from 12 rays, when the cone holds the glistening zone
    (12 rays: 1.08, an amplitude of 1.04; 192 rays: 1.01). With fewer rays the sum is larger
    (6 rays: 1.34, an amplitude of 1.16; 2 rays: 5.25, an amplitude of 2.29; half angle
    26.5 deg, 1 m). One ray, or a half angle of 0, has the total weight 1.
    """

    half_angle_deg: float
    rays: int = 12
    iterations: int = 4
    max_from_vertical_deg: float = 50.0
    _cone: NDArray[np.float64] = field(init=False, repr=False, compare=False)
    """(3, rays): cos(th_i), sin(th_i) cos(ph_i), sin(th_i) sin(ph_i). Read-only."""
    _cos_vertical: float = field(init=False, repr=False, compare=False)
    """The cosine of `max_from_vertical_deg`: the smallest NED z of a ray that can echo."""
    _weights: NDArray[np.float64] = field(init=False, repr=False, compare=False)
    """(rays,): the weight of each ray (the docstring, "The weights"). Read-only."""

    def __post_init__(self) -> None:
        site, owner = caller_site(), "radar footprint"
        half = check_real(owner, "half_angle_deg", self.half_angle_deg, site)
        if not 0.0 <= half < 90.0:
            raise refused(owner, f"half_angle_deg={half:g} is outside [0, 90); give the half "
                          "angle of the beam cone in degrees", site, field="half_angle_deg",
                          value=half)
        for label in ("rays", "iterations"):
            count = getattr(self, label)
            if type(count) is not int or count < 1:
                raise refused(owner, f"{label}={count!r} is not a whole number of 1 or more",
                              site, field=label)
        bound = check_real(owner, "max_from_vertical_deg", self.max_from_vertical_deg, site)
        if not 0.0 < bound < 90.0:
            raise refused(owner, f"max_from_vertical_deg={bound:g} is outside (0, 90); give the "
                          "largest angle of a ray from the vertical in degrees", site,
                          field="max_from_vertical_deg", value=bound)
        object.__setattr__(self, "half_angle_deg", half)
        object.__setattr__(self, "max_from_vertical_deg", bound)
        object.__setattr__(self, "_cos_vertical", math.cos(math.radians(bound)))
        index = np.arange(self.rays, dtype=np.float64)
        if self.rays == 1:
            cos_t = np.ones(1)
        else:
            cos_t = 1.0 - index / (self.rays - 1) * (1.0 - math.cos(math.radians(half)))
        sin_t = np.sqrt(np.maximum(0.0, 1.0 - cos_t * cos_t))
        phi = index * _GOLDEN_ANGLE_RAD
        cone = np.stack((cos_t, sin_t * np.cos(phi), sin_t * np.sin(phi)))
        cone.flags.writeable = False
        object.__setattr__(self, "_cone", cone)
        step = 0.0 if self.rays == 1 else (1.0 - math.cos(math.radians(half))) / (self.rays - 1)
        if step == 0.0:
            weights = np.full(self.rays, 1.0 / self.rays)
        else:
            weights = np.full(self.rays, 2.0 * math.pi * step / (math.pi * ECHO_MSS))
            weights[[0, -1]] *= 0.5
        weights.flags.writeable = False
        object.__setattr__(self, "_weights", weights)


def _directions(bx: float, by: float, bz: float, footprint: Footprint) -> NDArray[np.float64]:
    """The unit ray directions (rays, 3) in NED about the unit boresight (bx, by, bz)."""
    rx, ry = (1.0, 0.0) if abs(bx) <= _NORTH_LIMIT else (0.0, 1.0)
    dot = rx * bx + ry * by
    ex, ey, ez = rx - dot * bx, ry - dot * by, -dot * bz
    size = math.sqrt(ex * ex + ey * ey + ez * ez)
    ex, ey, ez = ex / size, ey / size, ez / size
    frame = np.array(((bx, by, bz), (ex, ey, ez),
                      (by * ez - bz * ey, bz * ex - bx * ez, bx * ey - by * ex)))
    return footprint._cone.T @ frame


def _vector(label: str, value: ArrayLike, what: str) -> tuple[float, float, float]:
    """The three finite numbers of `value`, or `ValueError` that says what to give."""
    array = np.asarray(value, dtype=np.float64)
    if array.shape != (3,) or not bool(np.isfinite(array).all()):
        raise ValueError(f"{label} is {what}, not {value!r}")
    x, y, z = array.tolist()
    return x, y, z


def _amplitude(cos_incidence: NDArray[np.float64]) -> NDArray[np.float64]:
    """The amplitude law of the module docstring (origin a212sim)."""
    c2 = np.clip(cos_incidence, _COS_FLOOR, 1.0) ** 2
    return np.exp(-(1.0 - c2) / c2 / (2.0 * ECHO_MSS)) / c2


def _sea_hits(origin: tuple[float, float, float], rays: NDArray[np.float64], sea: Sea,
              t_s: float, iterations: int) -> tuple[bool, NDArray[np.float64],
                                                    NDArray[np.float64], NDArray[np.bool_]]:
    """The fixed-point hits of the down rays (R, 3) on the sea. Returns: the origin is under the
    water; the ranges (R,); the cosines of incidence (R,); the rays that meet the water (R,)."""
    count = len(rays)
    north, east, z = origin
    rate = rays[:, 2]
    rng = max(-z, 0.0) / rate
    last = rng
    slope_n = slope_e = rng
    for k in range(iterations):
        first, final = k == 0, k == iterations - 1
        points = np.empty((count + first, 2))
        hits = points[first:]
        np.multiply(rng[:, None], rays[:, :2], out=hits)
        hits += (north, east)
        if first:
            points[0] = (north, east)
        if final:
            eta, slope = sea._matrix_height_and_slope(points, t_s, _DIFFERENCE_STEP_M)
            slope_n, slope_e = slope[first:, 0], slope[first:, 1]
        else:
            eta = sea._matrix_height(points, t_s)
        if first:
            if z + float(eta[0]) >= 0.0:
                return True, rng, rng, np.zeros(count, dtype=np.bool_)
            eta = eta[1:]
        last = rng
        rng = (-eta - z) / rate
    reach = (np.abs(rng - last) <= REACH_TOLERANCE_M) & (rng > 0.0)
    cos_incidence = (rays[:, 0] * slope_n + rays[:, 1] * slope_e + rate) / np.sqrt(
        1.0 + slope_n * slope_n + slope_e * slope_e)
    return False, rng, cos_incidence, reach


def echoes_of(origin_ned: ArrayLike, boresight_ned: ArrayLike, sea: Sea | None, t_s: float,
              footprint: Footprint, hull_factor: float = 2.0,
              hull_strength: float = 0.0) -> tuple[tuple[Echo, ...], Kind | None]:
    """The echoes of one frame of a radar at `origin_ned` (m) that points along `boresight_ned`
    (any length above 0), on `sea` at the time `t_s` (no sea: the calm water).

    Returns the echoes and the reason when there is no echo. The echoes are in the order of the
    rays (the rays that do not meet the water give none), then the hull echo. The reason is
    `HOUSING_UNDER_WATER_KIND` when the origin is at or below the surface (the sea height at the
    north and east of the origin), `RADAR_POINTS_AWAY_KIND` when no ray meets the water (a ray
    more than `Footprint.max_from_vertical_deg` from the vertical does not), else None.

    The hull echo: with `hull_strength > 0` and at least one direct echo, one echo with
    `hull=True` at `hull_factor` times the nearest range, with the amplitude `hull_strength` and
    the weight 1 (in units of the return of calm water at normal incidence, the sum of
    `weight * amplitude^2` of the rays, about 1; it does not fall with the direct echo). No
    source for the range factor 2 and the strength (design 6.4, item 2: the minipoc log gives
    only the rate of the fault); strength 0 (the default) means no hull echo.
    """
    origin = _vector("origin_ned", origin_ned, "a finite NED point (3,)")
    bx, by, bz = _vector("boresight_ned", boresight_ned,
                         "a finite NED vector (3,) of length above 0")
    length = math.sqrt(bx * bx + by * by + bz * bz)
    if not length > 0.0:
        raise ValueError(f"boresight_ned is a finite NED vector (3,) of length above 0, not "
                         f"{boresight_ned!r}")
    if not (math.isfinite(hull_strength) and hull_strength >= 0.0):
        raise ValueError(f"hull_strength is a finite number >= 0 (0: no hull echo), not "
                         f"{hull_strength!r}")
    if not math.isfinite(t_s):
        raise ValueError(f"t_s is a finite time in s, not {t_s!r}")
    if not (math.isfinite(hull_factor) and hull_factor > 1.0):
        raise ValueError(f"hull_factor is a finite number above 1 (the hull echo is farther "
                         f"than the direct echo), not {hull_factor!r}")
    rays = _directions(bx / length, by / length, bz / length, footprint)
    down = rays[:, 2] >= footprint._cos_vertical
    rays, weights = rays[down], footprint._weights[down]
    z = origin[2]
    if sea is None:
        if z >= 0.0:
            return (), HOUSING_UNDER_WATER_KIND
        rng = -z / rays[:, 2]
        cos_incidence = rays[:, 2]
        reach = np.ones(len(rays), dtype=np.bool_)
    elif len(rays) == 0:
        if z + float(sea._matrix_height(np.array([origin[:2]]), t_s)[0]) >= 0.0:
            return (), HOUSING_UNDER_WATER_KIND
        return (), RADAR_POINTS_AWAY_KIND
    else:
        under, rng, cos_incidence, reach = _sea_hits(origin, rays, sea, t_s,
                                                     footprint.iterations)
        if under:
            return (), HOUSING_UNDER_WATER_KIND
    if not np.any(reach):
        return (), RADAR_POINTS_AWAY_KIND
    ranges = rng[reach]
    echoes = tuple(map(Echo, ranges.tolist(), _amplitude(cos_incidence[reach]).tolist(),
                       repeat(False), weights[reach].tolist()))
    if hull_strength > 0.0:
        echoes += (Echo(hull_factor * float(np.min(ranges)), float(hull_strength), True),)
    return echoes, None
