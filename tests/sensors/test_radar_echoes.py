"""The radar echoes: the rays of the beam cone on the analytic sea (sensors design 6.4 and 7; plan
task 6).

The tests make the ray directions again from the formula of the `Footprint` docstring
(`_rays`), and the sea height of one regular wave from its analytic formula (`_eta`,
`_slope_ne`). The root of a ray on the sea is found by a bisection written here (no scipy).
The half angle 26.5 deg is half of the TX HPBW of the A121 in the E-plane (typical 53 deg, A121
datasheet table 8).
"""

import json
import math
import warnings
from pathlib import Path
from typing import Any

import numpy as np
import pytest

from hydrosandbox.errors import InvalidDefinition
from hydrosandbox.health import Kind
from hydrosandbox.sea import Sea
from hydrosandbox.sea.spectrum import G_MS2
from hydrosandbox.sensors.kinds import (
    ACQUIRING_KIND,
    COASTING_KIND,
    DELAYED_KIND,
    FRAME_FAILED_KIND,
    HOUSING_UNDER_WATER_KIND,
    LOCKED_ON_HULL_ECHO_KIND,
    NO_ECHO_KIND,
    OUT_OF_RANGE_KIND,
    RADAR_POINTS_AWAY_KIND,
    RECOVERY_KIND,
    SATURATED_KIND,
)
from hydrosandbox.sensors.radar_echoes import ECHO_MSS, Footprint, echoes_of

HALF_ANGLE_DEG = 26.5
"""Half of the A121 TX HPBW in the E-plane (typical 53 deg; A121 datasheet table 8)."""
H_PLANE_HALF_ANGLE_DEG = 32.5
"""Half of the A121 TX HPBW in the H-plane (typical 65 deg; A121 datasheet table 8)."""
DOWN = np.array([0.0, 0.0, 1.0])


def _rays(boresight, half_angle_deg, count):
    """The ray directions (count, 3) of the `Footprint` docstring, made again here."""
    b = np.asarray(boresight, dtype=np.float64)
    b = b / np.linalg.norm(b)
    reference = np.array([1.0, 0.0, 0.0]) if abs(b[0]) <= 0.9 else np.array([0.0, 1.0, 0.0])
    e1 = reference - (reference @ b) * b
    e1 = e1 / np.linalg.norm(e1)
    e2 = np.cross(b, e1)
    cos_half = math.cos(math.radians(half_angle_deg))
    out = []
    for i in range(count):
        cos_t = 1.0 if count == 1 else 1.0 - i / (count - 1) * (1.0 - cos_half)
        sin_t = math.sqrt(max(0.0, 1.0 - cos_t * cos_t))
        phi = i * math.pi * (3.0 - math.sqrt(5.0))
        out.append(cos_t * b + sin_t * (math.cos(phi) * e1 + math.sin(phi) * e2))
    return np.array(out)


def _long_wave(height_m, length_m, from_deg=30.0, phase_rad=0.4):
    """One regular deep-water wave of the wave length `length_m` (T = sqrt(2 pi L / g))."""
    period = math.sqrt(2.0 * math.pi * length_m / G_MS2)
    return Sea.regular(height_m=height_m, period_s=period, from_deg=from_deg,
                       phase_rad=phase_rad)


def _psi(sea, n, e, t):
    k = sea.omega_rads[0] ** 2 / G_MS2
    chi = sea.toward_rad[0]
    return k * (n * math.cos(chi) + e * math.sin(chi)) - sea.omega_rads[0] * t + sea.phase_rad[0]


def _eta(sea, n, e, t):
    return sea.amplitude_m[0] * math.cos(_psi(sea, n, e, t))


def _slope_ne(sea, n, e, t):
    k = sea.omega_rads[0] ** 2 / G_MS2
    chi = sea.toward_rad[0]
    rate = -sea.amplitude_m[0] * k * math.sin(_psi(sea, n, e, t))
    return rate * math.cos(chi), rate * math.sin(chi)


def _bisect_range(sea, origin, direction, t):
    """The range r of the first root of z + eta(n, e) = 0 on the ray, by bisection."""
    def f(r):
        p = origin + r * direction
        return p[2] + _eta(sea, p[0], p[1], t)

    lo, hi = 0.0, 0.01
    assert f(lo) < 0.0
    while f(hi) < 0.0:
        lo, hi = hi, hi + 0.01
    for _ in range(200):
        mid = 0.5 * (lo + hi)
        if f(mid) < 0.0:
            lo = mid
        else:
            hi = mid
    return 0.5 * (lo + hi)


def _amplitude(cos_incidence):
    """The amplitude law of the module docstring (a212sim): sec^2 exp(-tan^2 / (2 mss))."""
    tan2 = 1.0 / cos_incidence**2 - 1.0
    return math.exp(-tan2 / (2.0 * ECHO_MSS)) / cos_incidence**2


def test_flat_calm_level():
    origin = np.array([2.0, -1.0, -0.6])
    footprint = Footprint(half_angle_deg=HALF_ANGLE_DEG)
    echoes, reason = echoes_of(origin, DOWN, None, 0.0, footprint)
    assert reason is None
    assert len(echoes) == footprint.rays == 12
    rays = _rays(DOWN, HALF_ANGLE_DEG, 12)
    # Each ray meets the flat water at the slant range 0.6 / cos(angle from the vertical).
    np.testing.assert_allclose([e.range_m for e in echoes], 0.6 / rays[:, 2], rtol=0, atol=1e-12)
    assert min(e.range_m for e in echoes) == pytest.approx(0.6, abs=1e-12)
    assert echoes[0].range_m == pytest.approx(0.6, abs=1e-12)
    assert not any(e.hull for e in echoes)
    # Normal incidence on the central ray: amplitude 1; the others fall with the angle.
    assert echoes[0].amplitude == pytest.approx(1.0, abs=1e-12)
    np.testing.assert_allclose([e.amplitude for e in echoes],
                               [_amplitude(c) for c in rays[:, 2]], rtol=1e-12)
    # A pencil beam (half angle 0): every echo is at 0.6 m.
    pencil, _ = echoes_of(origin, DOWN, None, 0.0, Footprint(half_angle_deg=0.0))
    assert [e.range_m for e in pencil] == pytest.approx([0.6] * 12, abs=1e-12)


def test_tilted_craft_perpendicular():
    h, tilt = 0.6, math.radians(10.0)
    boresight = np.array([math.sin(tilt), 0.0, math.cos(tilt)])
    echoes, reason = echoes_of((0.0, 0.0, -h), boresight, None, 0.0,
                               Footprint(half_angle_deg=HALF_ANGLE_DEG))
    assert reason is None and len(echoes) == 12
    assert echoes[0].range_m == pytest.approx(h / math.cos(tilt), abs=1e-12)
    # Hand calculation: e1 = (cos t, 0, -sin t), e2 = (0, 1, 0) for this boresight, so the
    # cosine of the angle from the vertical of ray i is cos t cos th_i - sin t sin th_i cos ph_i
    # (spherical law of cosines).
    cos_half = math.cos(math.radians(HALF_ANGLE_DEG))
    best = 0.0
    for i in range(12):
        cos_th = 1.0 - i / 11 * (1.0 - cos_half)
        sin_th = math.sqrt(1.0 - cos_th * cos_th)
        phi = i * math.pi * (3.0 - math.sqrt(5.0))
        best = max(best, math.cos(tilt) * cos_th - math.sin(tilt) * sin_th * math.cos(phi))
    closest = min(e.range_m for e in echoes)
    assert closest == pytest.approx(h / best, abs=1e-12)
    assert closest <= h / math.cos(tilt)
    assert closest >= h  # the cone holds the nadir: no range is below the vertical clearance


def test_plane_wave_slope_bias():
    sea = _long_wave(0.4, 30.0)  # amplitude 0.2 m, wave length 30 m
    t = 1.3
    footprint = Footprint(half_angle_deg=HALF_ANGLE_DEG)
    for north, east, clearance, boresight in (
        (3.0, 1.0, 0.8, DOWN),
        (-7.5, 4.2, 0.5, np.array([0.1, -0.15, 1.0])),
        (11.0, -2.0, 1.2, np.array([-0.2, 0.05, 1.0])),
    ):
        origin = np.array([north, east, -_eta(sea, north, east, t) - clearance])
        echoes, reason = echoes_of(origin, boresight, sea, t, footprint)
        assert reason is None and len(echoes) == 12
        for echo, direction in zip(echoes, _rays(boresight, HALF_ANGLE_DEG, 12), strict=True):
            assert echo.range_m == pytest.approx(_bisect_range(sea, origin, direction, t),
                                                 abs=1e-6)


def test_strongest_echo_is_nearest_the_surface_normal():
    """The amplitude falls with the angle between the ray and the surface normal (a212sim law),
    not with the angle from the nadir. On a steep flank the ray nearest the normal is not the
    central ray, so a flipped normal picks another ray."""
    sea = _long_wave(0.6, 8.0, from_deg=0.0, phase_rad=0.0)
    t = 0.0
    k = sea.omega_rads[0] ** 2 / G_MS2
    chi = sea.toward_rad[0]
    # psi = pi / 2 at the origin: eta = 0, the slope is the largest (a k = 0.236).
    along = (math.pi / 2.0 - sea.phase_rad[0]) / k
    north, east = along * math.cos(chi), along * math.sin(chi)
    origin = np.array([north, east, -0.7])
    echoes, reason = echoes_of(origin, DOWN, sea, t, Footprint(half_angle_deg=HALF_ANGLE_DEG))
    assert reason is None and len(echoes) == 12
    rays = _rays(DOWN, HALF_ANGLE_DEG, 12)
    cos_incidence = []
    for direction in rays:
        hit = origin + _bisect_range(sea, origin, direction, t) * direction
        s_n, s_e = _slope_ne(sea, hit[0], hit[1], t)
        normal_down = np.array([s_n, s_e, 1.0]) / math.sqrt(1.0 + s_n * s_n + s_e * s_e)
        cos_incidence.append(float(direction @ normal_down))
    strongest = int(np.argmax([e.amplitude for e in echoes]))
    assert strongest == int(np.argmax(cos_incidence))
    assert strongest != 0
    np.testing.assert_allclose([e.amplitude for e in echoes],
                               [_amplitude(c) for c in cos_incidence], rtol=2e-2)


def test_under_water_reason():
    sea = _long_wave(0.4, 30.0)
    t = 0.7
    origin = np.array([1.0, 2.0, -_eta(sea, 1.0, 2.0, t) + 0.1])
    echoes, reason = echoes_of(origin, DOWN, sea, t, Footprint(half_angle_deg=HALF_ANGLE_DEG),
                               hull_strength=0.5)
    assert echoes == ()
    assert reason == HOUSING_UNDER_WATER_KIND
    calm, calm_reason = echoes_of((0.0, 0.0, 0.05), DOWN, None, 0.0,
                                  Footprint(half_angle_deg=HALF_ANGLE_DEG))
    assert calm == () and calm_reason == HOUSING_UNDER_WATER_KIND


def test_points_up_and_roll_past_90():
    """Review Focus 1. Both datasheet half angles: with 32.5 deg (H-plane) the edge rays of the
    120 deg roll point 2.5 deg below the horizon; the vertical bound of the footprint removes
    them, so no hull echo is made either."""
    roll = math.radians(120.0)
    rolled = np.array([0.0, -math.sin(roll), math.cos(roll)])  # body z of a craft rolled 120 deg
    east = np.array([0.0, 1.0, 0.0])  # a radar that points to the side
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        for half_angle in (HALF_ANGLE_DEG, H_PLANE_HALF_ANGLE_DEG):
            footprint = Footprint(half_angle_deg=half_angle)
            for sea in (None, _long_wave(0.4, 30.0)):
                for boresight in (-DOWN, rolled, east):
                    echoes, reason = echoes_of((0.0, 0.0, -0.6), boresight, sea, 0.2,
                                               footprint, hull_strength=0.5)
                    assert echoes == ()
                    assert reason == RADAR_POINTS_AWAY_KIND


def test_sideways_radar_gives_no_echo():
    """A radar that points east (to the side), on calm water and on one wave: no echo, no hull
    echo, `RADAR_POINTS_AWAY_KIND`."""
    footprint = Footprint(half_angle_deg=H_PLANE_HALF_ANGLE_DEG)
    for sea in (None, _long_wave(0.4, 30.0)):
        echoes, reason = echoes_of((0.0, 0.0, -0.6), (0.0, 1.0, 0.0), sea, 0.2, footprint,
                                   hull_strength=0.3)
        assert echoes == ()
        assert reason == RADAR_POINTS_AWAY_KIND


def test_vertical_bound_49_and_51_deg():
    """The bound `max_from_vertical_deg` (default 50 deg, a212sim): a pencil beam 49 deg from the
    vertical meets flat water, 51 deg does not (and makes no hull echo)."""
    footprint = Footprint(half_angle_deg=0.0, rays=1)
    assert footprint.max_from_vertical_deg == 50.0
    for sea in (None, Sea.regular(height_m=1e-9, period_s=4.0, from_deg=0.0)):
        angle = math.radians(49.0)
        echoes, reason = echoes_of((0.0, 0.0, -0.6), (math.sin(angle), 0.0, math.cos(angle)),
                                   sea, 0.0, footprint, hull_strength=0.3)
        assert reason is None and len(echoes) == 2
        assert echoes[0].range_m == pytest.approx(0.6 / math.cos(angle), abs=1e-8)
        angle = math.radians(51.0)
        echoes, reason = echoes_of((0.0, 0.0, -0.6), (math.sin(angle), 0.0, math.cos(angle)),
                                   sea, 0.0, footprint, hull_strength=0.3)
        assert echoes == ()
        assert reason == RADAR_POINTS_AWAY_KIND


def test_hull_echo_added():
    footprint = Footprint(half_angle_deg=HALF_ANGLE_DEG)
    echoes, reason = echoes_of((0.0, 0.0, -0.6), DOWN, None, 0.0, footprint, hull_strength=0.3)
    assert reason is None
    assert len(echoes) == footprint.rays + 1
    direct = [e for e in echoes if not e.hull]
    hull = [e for e in echoes if e.hull]
    assert len(direct) == 12 and len(hull) == 1
    assert echoes[-1] is hull[0]
    assert hull[0].range_m == pytest.approx(2.0 * min(e.range_m for e in direct), abs=1e-12)
    assert hull[0].amplitude == pytest.approx(0.3)
    other, _ = echoes_of((0.0, 0.0, -0.6), DOWN, None, 0.0, footprint, hull_factor=3.0,
                         hull_strength=0.3)
    assert other[-1].range_m == pytest.approx(1.8, abs=1e-12)
    plain, _ = echoes_of((0.0, 0.0, -0.6), DOWN, None, 0.0, footprint)
    assert not any(e.hull for e in plain)


def test_time_dependence():
    """The sea is read at the time of the frame: the range of the central ray is the height of
    the sea under the radar at that time (two times, one long wave)."""
    sea = _long_wave(0.4, 30.0)
    footprint = Footprint(half_angle_deg=HALF_ANGLE_DEG, rays=1)
    origin = np.array([0.0, 0.0, -0.8])
    first, _ = echoes_of(origin, DOWN, sea, 0.25, footprint)
    second, _ = echoes_of(origin, DOWN, sea, 1.9, footprint)
    assert first[0].range_m == pytest.approx(0.8 - _eta(sea, 0.0, 0.0, 0.25), abs=1e-9)
    assert second[0].range_m == pytest.approx(0.8 - _eta(sea, 0.0, 0.0, 1.9), abs=1e-9)
    assert abs(first[0].range_m - second[0].range_m) > 0.01


def test_footprint_settings_refused():
    bads: tuple[dict[str, Any], ...] = (
        {"half_angle_deg": -1.0}, {"half_angle_deg": 90.0}, {"half_angle_deg": "wide"},
        {"half_angle_deg": 20.0, "rays": 0}, {"half_angle_deg": 20.0, "rays": 2.0},
        {"half_angle_deg": 20.0, "iterations": 0},
        {"half_angle_deg": 20.0, "max_from_vertical_deg": 0.0},
        {"half_angle_deg": 20.0, "max_from_vertical_deg": 90.0})
    for bad in bads:
        with pytest.raises(InvalidDefinition):
            Footprint(**bad)


def test_bad_call_values():
    footprint = Footprint(half_angle_deg=HALF_ANGLE_DEG)
    with pytest.raises(ValueError, match="boresight"):
        echoes_of((0.0, 0.0, -0.6), (0.0, 0.0, 0.0), None, 0.0, footprint)
    with pytest.raises(ValueError, match="hull_strength"):
        echoes_of((0.0, 0.0, -0.6), DOWN, None, 0.0, footprint, hull_strength=-0.1)
    with pytest.raises(ValueError, match="hull_factor"):
        echoes_of((0.0, 0.0, -0.6), DOWN, None, 0.0, footprint, hull_factor=0.5)
    for bad in (float("nan"), float("inf")):  # the echo kernel does not check the time
        with pytest.raises(ValueError, match="t_s"):
            echoes_of((0.0, 0.0, -0.6), DOWN, _long_wave(0.4, 30.0), bad, footprint)


def test_radar_kinds():
    kinds = (HOUSING_UNDER_WATER_KIND, RADAR_POINTS_AWAY_KIND, OUT_OF_RANGE_KIND, NO_ECHO_KIND,
             FRAME_FAILED_KIND, RECOVERY_KIND, LOCKED_ON_HULL_ECHO_KIND, SATURATED_KIND,
             DELAYED_KIND, COASTING_KIND, ACQUIRING_KIND)
    assert all(isinstance(kind, Kind) for kind in kinds)
    assert len({kind.name for kind in kinds}) == len(kinds)
    assert [kind for kind in kinds if kind.fault] == [LOCKED_ON_HULL_ECHO_KIND]


PINNED_PATH = Path(__file__).parents[1] / "data" / "sensors" / "echoes_at_0eb4d58c.json"
PINNED_SEAS: dict[str, Sea | None] = {
    "calm": None,
    "one_wave": Sea.regular(height_m=0.4, period_s=4.0, from_deg=30.0),
    "jonswap_225": Sea.jonswap(significant_height_m=1.0, peak_period_s=3.0, from_deg=0.0, seed=1),
}
"""The seas of the pinned echoes (`tests/data/sensors/SOURCE.md`)."""


def test_echoes_equal_those_of_the_central_differences():
    """The echoes equal those of commit 0eb4d58c, where the gradient of the last iteration was
    four extra height points around each hit (central differences, step 0.01 m). Now the
    compiled kernel `kernels.echo_set` reads the sea with the same central difference in its
    own fixed order of the sums and its own sine and cosine (sensors design 10.2): the ranges
    are equal to 1e-14 m (no source, the rounding: the largest difference on these 12 cases is
    6.7e-16 m), the amplitudes to 1e-12 (largest 8.5e-14)."""
    pinned = json.loads(PINNED_PATH.read_text())
    assert pinned["commit"] == "0eb4d58c" and len(pinned["cases"]) == 12
    footprint = Footprint(half_angle_deg=26.5)
    for case in pinned["cases"]:
        sea = PINNED_SEAS[case["sea"]]
        assert sea is None or len(sea) in (1, 225)
        echoes, reason = echoes_of(np.array(case["origin"]), np.array(case["boresight"]), sea,
                                   case["time_s"], footprint, hull_strength=0.3)
        assert (None if reason is None else reason.name) == case["reason"]
        assert len(echoes) == len(case["range_m"])
        if echoes:
            assert np.max(np.abs(np.array([e.range_m for e in echoes])
                                 - np.array(case["range_m"]))) <= 1e-14
        assert [e.hull for e in echoes] == case["hull"]
        assert np.max(np.abs(np.array([e.amplitude for e in echoes])
                             - np.array(case["amplitude"]))) <= 1e-12


def test_weights_make_the_calm_scale_free_of_the_ray_count():
    """Fix round 1 (I1a): each ray has the weight of its solid angle over `pi ECHO_MSS`, so the
    return of calm water at normal incidence (the root of the sum of `weight * amplitude^2`) is
    about 1 for any ray count from 12 up: inside 5 % of that of 192 rays (the stated tolerance,
    no source; measured 3.5 % at 12 rays) and inside 5 % of 1. One ray has the weight 1."""
    def scale(rays):
        echoes, _ = echoes_of((0.0, 0.0, -1.0), DOWN, None, 0.0, Footprint(26.5, rays=rays))
        assert all(echo.weight > 0.0 for echo in echoes)
        return math.sqrt(sum(echo.weight * echo.amplitude**2 for echo in echoes))

    converged = scale(192)
    assert converged == pytest.approx(1.0, rel=0.05)
    for rays in (12, 24, 48, 96):
        assert scale(rays) == pytest.approx(converged, rel=0.05)
    echoes, _ = echoes_of((0.0, 0.0, -1.0), DOWN, None, 0.0, Footprint(0.0, rays=1))
    assert [echo.weight for echo in echoes] == [1.0]


def test_sea_sine_and_cosine_are_those_of_libm_to_the_stated_error():
    """The echo kernel reads the sea with the sine and cosine of Arm Optimized Routines v20.02
    (`kernels._cos_sin_row`, sensors design 10.2), not libm. Arm states a worst-case error of
    3.5 ulp; with libm inside 0.5 ulp of the exact value (glibc; measured 0.51), the two differ by
    at most 4 ulp of the value (measured against the exact value: 3.3 ulp). The values: the
    phases of the sea reads up to 1000 m and 3600 s (|psi| to 4e4 rad), the doubles nearest to
    multiples of pi/2 (the reduction), a row length with a scalar tail (1003). A row with a value
    at or above 2^23 rad is made again with libm: equal to the bit."""
    from hydrosandbox.sensors import kernels

    rng = np.random.default_rng(11)
    near = rng.integers(0, 5_000_000, 1003) * (math.pi / 2)
    for psi in (rng.uniform(-4e4, 4e4, 1003), near, rng.uniform(-math.pi, math.pi, 1003)):
        cosines, sines = np.empty_like(psi), np.empty_like(psi)
        kernels._cos_sin_row(psi, cosines, sines, True)
        libm_cos = np.array([math.cos(v) for v in psi])  # not np.cos: it may take SIMD forms
        libm_sin = np.array([math.sin(v) for v in psi])
        for values, exact in ((cosines, libm_cos), (sines, libm_sin)):
            assert np.all(np.abs(values - exact) <= 4.0 * np.spacing(np.abs(exact)))
    psi = rng.uniform(-4e4, 4e4, 225)
    psi[100] = 2.0**23
    cosines, sines = np.empty_like(psi), np.empty_like(psi)
    kernels._cos_sin_row(psi, cosines, sines, True)
    assert cosines.tolist() == [math.cos(v) for v in psi]
    assert sines.tolist() == [math.sin(v) for v in psi]
