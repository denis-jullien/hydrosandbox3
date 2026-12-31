"""The compiled sea sums and the compiled clip (`hydrosandbox.kernels`) against the formulas in
NumPy."""

from typing import Any, NamedTuple

import numpy as np
import pytest
from numpy.typing import NDArray

import hydrosandbox as hs
from hydrosandbox._cross import cross
from hydrosandbox.handles import BODY
from hydrosandbox.kernels import plane_fit, pod_side, strut_waterline
from hydrosandbox.mesh.loft import Loft, LoftClip
from hydrosandbox.sim.statics import RestLoad, wet_load
from hydrosandbox.solver.bodies import Slices
from hydrosandbox.solver.surface import Pose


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


def _panels(points, corners):
    """The velocity (P, N, 3) and the potential (P, N) of flat source panels (`katz1991` section
    10.4.1), in NumPy."""
    along = np.roll(corners, -1, axis=1) - corners
    length = np.linalg.norm(along, axis=2)
    normal = np.cross(corners[:, 2] - corners[:, 0], corners[:, 3] - corners[:, 1])
    normal /= np.linalg.norm(normal, axis=1, keepdims=True)
    outward = np.cross(along, normal[:, None]) / np.where(length > 0.0, length, 1.0)[:, :, None]
    to = corners[None] - points[:, None, None]
    far = np.linalg.norm(to, axis=3)
    both = far + np.roll(far, -1, axis=2)
    log = np.where(length > 0.0, np.log((both + length) / np.maximum(both - length, 1e-300)), 0.0)
    angle = np.zeros(far.shape[:2])
    for i, j in ((1, 2), (2, 3)):
        a, b, c = to[:, :, 0], to[:, :, i], to[:, :, j]
        ra, rb, rc = far[:, :, 0], far[:, :, i], far[:, :, j]
        top = np.sum(a * np.cross(b, c), axis=2)
        below = (ra * rb * rc + np.sum(a * b, axis=2) * rc + np.sum(b * c, axis=2) * ra
                 + np.sum(a * c, axis=2) * rb)
        angle -= 2.0 * np.arctan2(top, below)
    height = np.einsum("pnk,nk->pn", -to[:, :, 0], normal)
    distance = np.sum(to * outward[None], axis=3)
    potential = -(np.sum(distance * log, axis=2) - np.abs(height * angle)) / (4.0 * np.pi)
    angle = np.where(np.abs(height) < 1e-12, 0.0, angle)
    flow = np.einsum("pne,nek->pnk", log, outward) + angle[:, :, None] * normal
    return flow / (4.0 * np.pi), potential


def test_the_compiled_panels_are_the_closed_formula():
    from hydrosandbox import kernels
    draw = np.random.default_rng(3)
    # A quadrilateral and a triangle (two corners at one point) in each of 30 planes.
    flat = np.array([[[0, 0], [1, 0.1], [1.2, 0.9], [-0.1, 1.1]],
                     [[0, 0], [1, 0.1], [0.4, 0.8], [0.4, 0.8]]], dtype=np.float64)
    turns = np.linalg.qr(draw.normal(size=(30, 3, 3)))[0]
    corners = (np.einsum("qek,tkx->tqex", flat, turns[:, :2])
               + draw.uniform(-2.0, 2.0, (30, 1, 1, 3))).reshape(-1, 4, 3)
    middle = corners.mean(axis=1)  # each one is in the plane of its own panel
    points = np.concatenate([draw.uniform(-3.0, 3.0, (50, 3)), middle])
    flow, potential = np.empty((len(points), 60, 3)), np.empty((len(points), 60))
    kernels.panel_flow(points, corners, flow)
    kernels.panel_potential(points, corners, potential)
    expected = _panels(points, corners)
    np.testing.assert_allclose(flow, expected[0], rtol=0.0, atol=1e-12)
    np.testing.assert_allclose(potential, expected[1], rtol=0.0, atol=1e-12)


def _turned(rng):
    """A turn of about 0.3 rad and a move."""
    turn, _ = np.linalg.qr(np.eye(3) + 0.3 * rng.normal(size=(3, 3)))
    return turn * np.sign(np.linalg.det(turn)), rng.normal(size=3) * 0.2


def test_the_volume_of_a_moved_loft_is_that_of_the_moved_plane():
    rng = np.random.default_rng(3)
    box, down = _box((2.0, 1.0, 3.0)), np.array([0.1, -0.2, 1.0]) / np.sqrt(1.05)
    rest = RestLoad("box", 6.0, np.array([1.0, 0.5, 1.5]), BODY)
    rotation, position = _turned(rng)
    middle = float(down @ (rotation @ rest.at_m + position))
    for z0, state in ((-middle + 0.2, "cut"), (50.0, "wet"), (-50.0, "dry")):
        volume, place = wet_load(box, rest, rotation, position, Pose(z0, down))
        moved = LoftClip.of(Loft(part="box", points=box.points @ rotation.T + position,
                                 quads=box.quads, tris=box.tris, pairs=box.pairs,
                                 loops=box.loops))
        expected, at = moved.wet(Level(z0, down))
        assert volume == pytest.approx(expected, rel=1e-12)
        assert (0.0 < volume < 6.0) == (state == "cut")
        if state != "dry":
            assert place == pytest.approx(at, rel=1e-12)


def test_the_plane_fit_is_the_least_squares_solution():
    rng = np.random.default_rng(4)
    points, weight, height = rng.normal(size=(48, 3)), rng.uniform(0.1, 2.0, 48), rng.normal(size=48)
    rotation, position = _turned(rng)
    out = np.empty(5)
    assert plane_fit(points, weight, height, rotation, position, out)
    place = points @ rotation.T + position
    root = np.sqrt(weight)
    level, north, east = np.linalg.lstsq(
        np.column_stack((np.ones(48), place[:, :2])) * root[:, None], height * root, rcond=None)[0]
    normal = np.array([north, east, 1.0]) / np.sqrt(1.0 + north**2 + east**2)
    assert out[1:4] == pytest.approx(rotation.T @ normal, abs=1e-13)
    assert out[0] == pytest.approx(normal @ (position + [0.0, 0.0, level]), abs=1e-13)
    fitted = level + place[:, :2] @ [north, east]
    assert out[4] == pytest.approx(np.abs(fitted - height).max(), rel=1e-12)
    # Points on one line do not fix the slope across it.
    line = np.outer(np.linspace(-1.0, 1.0, 48), [1.0, 2.0, 0.0])
    assert not plane_fit(line, weight, height, np.eye(3), position, out)


@pytest.mark.parametrize("case", [None, 0.0, 9.0, -9.0])
def test_the_side_load_of_a_pod_is_the_formula(case):
    z0 = case
    rng = np.random.default_rng(5)
    count, density = 12, 1025.0
    middle = np.column_stack((np.linspace(0.6, -0.6, count), np.zeros(count), np.zeros(count)))
    radius = np.linspace(0.05, 0.1, count)
    share = radius**2 / np.sum(radius**2)
    own = rng.normal(size=(6, 6))
    own = own @ own.T
    at, nu = np.array([0.1, 0.0, 0.0]), np.array([8.0, 0.5, -0.7, 0.2, -0.3, 0.4])
    rotation, position = _turned(rng)
    down = np.array([0.1, 0.05, 0.99])
    if z0 is not None:
        z0 -= float(down @ position)  # 0: the plane cuts the pod
    wrench, added = np.empty(6), np.empty((6, 6))
    pod_side(middle, radius, share, own, at, 70.0, z0 is not None, z0 or 0.0, down, rotation,
             position, nu, density, wrench, added)
    wet = Slices(middle, radius, 0.1, share).wet(rotation, position,
                                                 None if z0 is None else Pose(z0, down))
    assert {None: wet.min() == 1.0, 0.0: 0.0 < wet @ share < 1.0, 9.0: wet.min() == 1.0,
            -9.0: wet.max() == 0.0}[case]
    x, y, z = rotation @ at + position
    to_pod = np.zeros((6, 6))
    to_pod[:3, :3] = to_pod[3:, 3:] = rotation.T
    to_pod[:3, 3:] = rotation.T @ np.array([[0.0, z, -y], [-z, 0.0, x], [y, -x, 0.0]])
    mass = density * float(wet @ share) * (to_pod.T @ own @ to_pod)
    push, turn = (mass @ nu)[:3], (mass @ nu)[3:]
    expected = -np.concatenate((np.cross(nu[3:], push),
                                np.cross(nu[3:], turn) + np.cross(nu[:3], push)))
    place = middle @ rotation.T + position
    onset = -(nu[:3] + np.cross(nu[3:], place))
    across = onset - np.outer(onset @ rotation[:, 0], rotation[:, 0])
    force = (70.0 * radius * wet * np.linalg.norm(across, axis=1))[:, None] * across
    expected += np.concatenate((force.sum(axis=0), np.cross(place, force).sum(axis=0)))
    assert added == pytest.approx(mass, rel=1e-11, abs=1e-9)
    assert wrench == pytest.approx(expected, rel=1e-11, abs=1e-9)


@pytest.mark.parametrize("flip", [False, True])
def test_the_waterline_of_a_strut_is_the_change_nearest_the_first_station(flip):
    # The depths change sign three times: the first change from station 0 is read.
    z = np.array([1.0, 0.5, -0.5, -1.0, 0.5, -1.0])
    z = -z if flip else z
    points = np.column_stack((np.arange(6.0), np.zeros(6), z))
    eta = np.linspace(0.0, 1.0, 6)
    out = np.empty(6)
    down, still = np.array([0.0, 0.0, 1.0]), np.zeros(3)
    assert strut_waterline(points, 1.0 + eta, 0.1 * (1.0 + eta), eta, np.eye(3), still, 0.0, down,
                           out)
    assert out == pytest.approx([1.5, 0.0, 0.0, 1.3, 0.13, 0.3], abs=1e-12)
    assert not strut_waterline(points[:5], eta[:5], eta[:5], eta[:5],
                               np.eye(3), still, 0.0, down, out)
