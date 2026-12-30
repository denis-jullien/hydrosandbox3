"""The compiled sea sums and the compiled clip (`hydrosandbox.kernels`) against the formulas in
NumPy."""

from typing import Any, NamedTuple

import numpy as np
import pytest
from numpy.typing import NDArray

import hydrosandbox as hs
from hydrosandbox._cross import cross
from hydrosandbox.mesh.loft import Loft, LoftClip


class Level(NamedTuple):
    """A plane of `LoftClip.wet`."""

    z0_m: float
    down: NDArray[np.float64]


def _sea(count):
    """A sea of `count` components."""
    draw = np.random.default_rng(count)
    return hs.Sea(amplitude_m=draw.uniform(0.01, 0.2, count), omega_rads=draw.uniform(0.6, 5.0, count),
                  toward_rad=draw.uniform(-3.0, 3.0, count), phase_rad=draw.uniform(0.0, 6.0, count))


def _phase(sea, points, time_s):
    k = sea.omega_rads**2 / 9.80665
    along = points[:, 0:1] * np.cos(sea.toward_rad) + points[:, 1:2] * np.sin(sea.toward_rad)
    return k * along - sea.omega_rads * time_s + sea.phase_rad, k


@pytest.mark.parametrize("count", [1, 3, 4, 7, 200])
def test_the_compiled_sea_is_the_sum_of_its_components(count):
    sea = _sea(count)
    points = np.random.default_rng(1).uniform(-300.0, 300.0, (40, 2))
    depth = np.linspace(-0.5, 6.0, 40)
    psi, k = _phase(sea, points, 321.0)
    speed = sea.amplitude_m * sea.omega_rads * np.exp(-k * np.maximum(depth, 0.0)[:, None])
    velocity = np.stack([(speed * np.cos(psi)) @ np.cos(sea.toward_rad),
                         (speed * np.cos(psi)) @ np.sin(sea.toward_rad),
                         -np.sum(speed * np.sin(psi), axis=1)], axis=1)
    height, slope = sea.height_and_slope(points, 321.0)
    assert np.allclose(height, np.cos(psi) @ sea.amplitude_m, rtol=0.0, atol=1e-11)
    assert np.array_equal(height, sea.height_m(points, 321.0))
    along = np.stack([k * np.cos(sea.toward_rad), k * np.sin(sea.toward_rad)], axis=1)
    assert np.allclose(slope, -np.sin(psi) @ (sea.amplitude_m[:, None] * along), rtol=0.0,
                       atol=1e-11)
    assert np.allclose(sea.velocity_ms(points, depth, 321.0), velocity, rtol=0.0, atol=1e-11)


def test_a_sea_value_does_not_depend_on_the_other_points():
    sea = _sea(50)
    points = np.random.default_rng(2).uniform(-50.0, 50.0, (9, 2))
    one = np.array([sea.height_m(point, 4.0)[0] for point in points])
    assert np.array_equal(one, sea.height_m(points, 4.0))


def _box(size):
    """The closed box of the edge lengths `size` with a corner at the origin."""
    points = np.array([[x, y, z] for x in (0, size[0]) for y in (0, size[1])
                       for z in (0, size[2])], dtype=float)
    quads = np.array([[0, 1, 3, 2], [4, 6, 7, 5], [0, 4, 5, 1], [2, 3, 7, 6], [0, 2, 6, 4],
                      [1, 5, 7, 3]])
    return Loft(part="box", points=points, quads=quads, tris=np.zeros((0, 3), dtype=np.int64),
                pairs=np.zeros((0, 2), dtype=np.int64), loops=np.array([0, 8]))


@pytest.mark.parametrize("wet", [0.25, 0.5, 0.9])
def test_the_clip_of_a_box_with_a_level_plane(wet):
    # +z down: the part of the box below the plane z = (1 - wet) * 3.
    clip = LoftClip.of(_box((2.0, 1.0, 3.0)))
    level = Level(z0_m=-(1.0 - wet) * 3.0, down=np.array([0.0, 0.0, 1.0]))
    volume, centroid = clip.wet(level)
    assert volume == pytest.approx(6.0 * wet, rel=1e-13)
    assert np.allclose(centroid, [1.0, 0.5, 3.0 - 1.5 * wet], rtol=0.0, atol=1e-13)


def test_the_clips_of_the_two_sides_of_a_plane_make_the_loft():
    draw = np.random.default_rng(3)
    clip = LoftClip.of(_box((2.0, 1.0, 3.0)))
    for _ in range(50):
        down = draw.normal(size=3)
        down /= np.linalg.norm(down)
        z0 = -float(down @ draw.uniform([0.2, 0.1, 0.3], [1.8, 0.9, 2.7]))
        one, at_one = clip.wet(Level(z0_m=z0, down=down))
        two, at_two = clip.wet(Level(z0_m=-z0, down=-down))
        assert 0.0 < one < 6.0
        assert one + two == pytest.approx(6.0, rel=1e-12)
        assert np.allclose(one * at_one + two * at_two, [6.0, 3.0, 9.0], rtol=0.0, atol=1e-11)


@pytest.mark.parametrize("shapes", [((3,), (3,)), ((3,), (7, 3)), ((7, 3), (3,)), ((7, 3), (7, 3)),
                                    ((4, 1, 3), (7, 3)), ((0, 3), (3,))])
def test_cross_has_the_bits_of_numpy(shapes):
    draw = np.random.default_rng(4)
    a, b = (draw.normal(size=shape) for shape in shapes)
    assert np.array_equal(cross(a, b), np.cross(a, b))


def test_the_nearest_water_is_the_foot_on_the_tangent_plane():
    sea, place, time_s = _sea(60), np.array([3.0, -8.0, -4.0]), 12.0
    foot: Any = place[:2]
    gap, slope = 0.0, np.zeros(2)
    for _ in range(3):
        level, (slope,) = sea.height_and_slope(foot, time_s)
        gap = -place[2] - level[0] - slope @ (place[:2] - foot)
        foot = place[:2] + gap * slope / (1.0 + slope @ slope)
    expected = [gap, *slope, *sea.velocity_ms(foot, 0.0, time_s)[0]]
    found = sea._nearest(place, time_s, 3)
    assert found is not None
    assert np.allclose(found, expected, rtol=0.0, atol=1e-11)
    under = np.array([3.0, -8.0, -sea.height_m(place[:2], time_s)[0]])
    assert sea._nearest(under, time_s, 3) is None
