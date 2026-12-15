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
hit: the slope of `Sea.height_and_slope` with the half base `_DIFFERENCE_STEP_M`, in its closed
form with the slope weights `Sea._slope_weight`). It is the square root of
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

The time: the sea is read at `t_s` exactly. The cost: one read of the sea at each hit for each
iteration (the origin too in the first; the last gives the height and the central differences
from one evaluation of each phase); no read with no sea. The compiled kernel `kernels.echo_set`
does the work (sensors design 10.2): the phase `psi = (north k cos chi + east k sin chi) +
(phase - w t)`, its own sine and cosine (Arm Optimized Routines, at most 3.5 ulp; not libm) and
its own fixed order of the sums (four part sums), so its heights differ from those of
`Sea.height_m` by the rounding; the radar only reads, so the flight does not change. The A121
calls the same kernel in its frame (`kernels.radar_frame`).
"""

import math
from collections.abc import Mapping
from dataclasses import dataclass, field
from itertools import repeat
from types import MappingProxyType
from typing import Final

import numpy as np
from numpy.typing import ArrayLike, NDArray

from hydrosandbox._checks import check_real, refused
from hydrosandbox._site import caller_site
from hydrosandbox.health import Kind
from hydrosandbox.sea import Sea
from hydrosandbox.sensors.kinds import HOUSING_UNDER_WATER_KIND, RADAR_POINTS_AWAY_KIND

__all__ = ["ECHO_MSS", "REACH_TOLERANCE_M", "REASONS", "Echo", "Footprint", "SeaArrays",
           "echoes_of", "footprint_arrays", "sea_arrays"]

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


def _vector(label: str, value: ArrayLike, what: str) -> tuple[float, float, float]:
    """The three finite numbers of `value`, or `ValueError` that says what to give."""
    array = np.asarray(value, dtype=np.float64)
    if array.shape != (3,) or not bool(np.isfinite(array).all()):
        raise ValueError(f"{label} is {what}, not {value!r}")
    x, y, z = array.tolist()
    return x, y, z


def _read_only(array: NDArray[np.float64]) -> NDArray[np.float64]:
    array.flags.writeable = False
    return array


SeaArrays = tuple[NDArray[np.float64], NDArray[np.float64], NDArray[np.float64],
                  NDArray[np.float64], NDArray[np.float64]]
"""The sea arguments of the echo kernels (`sea_arrays`)."""

_CALM: SeaArrays = (_read_only(np.zeros((2, 0))), _read_only(np.zeros(0)),
                    _read_only(np.zeros(0)), _read_only(np.zeros(0)),
                    _read_only(np.zeros((0, 2))))
"""The sea arguments of the kernels with no sea (calm water): no component. Read-only, as the
arrays of a `Sea`, so that the kernels see one type of argument."""

REASONS: Final[Mapping[int, Kind]] = MappingProxyType(
    {1: HOUSING_UNDER_WATER_KIND, 2: RADAR_POINTS_AWAY_KIND})
"""The health kinds of the reason codes of `kernels.echo_set` (0: no reason)."""


def sea_arrays(sea: Sea | None) -> SeaArrays:
    """The sea arguments of the echo kernels (`kernels.echo_set`, `kernels.radar_frame`): the
    wave vectors (2, N), the phases, the angular frequencies and the amplitudes (N,), and the
    slope weights (N, 2) of the half base `_DIFFERENCE_STEP_M`; no component with no sea."""
    if sea is None:
        return _CALM
    return (sea._wave_vectors, sea.phase_rad, sea.omega_rads, sea.amplitude_m,
            sea._slope_weight(_DIFFERENCE_STEP_M))


def footprint_arrays(footprint: Footprint, hull_strength: float,
                     hull_factor: float = 2.0
                     ) -> tuple[NDArray[np.float64], NDArray[np.float64], NDArray[np.float64]]:
    """The footprint arguments of the echo kernels (`kernels.echo_set`, `kernels.radar_frame`):
    the cone (3, R), the weights (R,), and the numbers (8,): the cosine of the largest angle of a
    ray from the vertical, the iterations, the hull strength, the hull factor, `ECHO_MSS`,
    `REACH_TOLERANCE_M`, the cosine floor and the north limit of this module."""
    return (footprint._cone, footprint._weights,
            np.array([footprint._cos_vertical, float(footprint.iterations), float(hull_strength),
                      float(hull_factor), ECHO_MSS, REACH_TOLERANCE_M, _COS_FLOOR, _NORTH_LIMIT]))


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

    The compiled kernel `kernels.echo_set` computes the echoes (the A121 sensor calls the same
    kernel in its frame); this function checks the arguments and makes the `Echo` objects.
    """
    from hydrosandbox.sensors import kernels

    origin = np.array(_vector("origin_ned", origin_ned, "a finite NED point (3,)"))
    boresight = np.array(_vector("boresight_ned", boresight_ned,
                                 "a finite NED vector (3,) of length above 0"))
    if not float(np.sqrt(boresight @ boresight)) > 0.0:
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
    size = footprint.rays + 1
    ranges, amps, weights = np.empty(size), np.empty(size), np.empty(size)
    reason, count = kernels.echo_set(
        origin, boresight, 0 if sea is None else 1, *sea_arrays(sea), float(t_s),
        *footprint_arrays(footprint, hull_strength, hull_factor), ranges, amps, weights)
    if reason != 0:
        return (), REASONS[reason]
    echoes = tuple(map(Echo, ranges[:count].tolist(), amps[:count].tolist(), repeat(False),
                       weights[:count].tolist()))
    if hull_strength > 0.0:
        echoes += (Echo(float(ranges[count]), float(hull_strength), True),)
    return echoes, None
