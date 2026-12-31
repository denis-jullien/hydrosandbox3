"""The load of a hull over one step (`hydrosandbox.hull.forces`), on a prism with a wedge
section, against closed forms of the sources that the module names."""

import numpy as np
import pytest

from hydrosandbox.hull.forces import (
    Fluid,
    HullStrips,
    Pose,
    Water,
    pile_up,
    side_drag_coefficient,
)
from hydrosandbox.hull.tables import station_tables
from hydrosandbox.sim.body import pose_step, quaternion, rotation

WATER = Fluid(density_kgm3=1000.0, viscosity_m2s=1.2e-6, gravity_ms2=9.81)
LENGTH, HALF, KEEL, TOP = 2.0, 0.15, 0.15, 0.30  # a wedge of 45 deg with vertical sides above it
STEP = 1e-3


def prism() -> np.ndarray:
    """The triangles of the prism: x from 0 to LENGTH, the keel at z = 0, outward."""
    ring = np.array([[0.0, 0.0], [HALF, -KEEL], [HALF, -TOP], [-HALF, -TOP], [-HALF, -KEEL]])
    aft, bow = (np.column_stack([np.full(5, x), ring]) for x in (0.0, LENGTH))
    tri = []
    for i in range(5):
        j = (i + 1) % 5
        tri += [[aft[i], aft[j], bow[j]], [aft[i], bow[j], bow[i]]]
    for k in range(1, 4):
        tri += [[aft[0], aft[k + 1], aft[k]], [bow[0], bow[k], bow[k + 1]]]
    out = np.array(tri)
    volume = np.einsum("ij,ij->", out[:, 0], np.cross(out[:, 1], out[:, 2])) / 6.0
    return out if volume > 0 else out[:, ::-1]


@pytest.fixture(scope="module")
def strips() -> HullStrips:
    tables = station_tables(prism(), stations=8, heel_rad=np.radians([-10.0, 0.0, 10.0]),
                            immersions=24)
    return HullStrips(tables, (0.0, 0.0, 0.0), WATER)


def poses(depth_m: float, nu: list[float], *, roll: float = 0.0, pitch: float = 0.0,
          dt_s: float = STEP) -> dict[str, Pose]:
    q, p = quaternion(roll, pitch), np.array([0.0, 0.0, depth_m])
    q1, p1 = pose_step(q, p, np.array(nu), dt_s)
    return {"start": Pose(rotation(q), p), "end": Pose(rotation(q1), p1)}


def test_the_factors_of_the_sources():
    beta = np.radians([5.0, 30.0, 45.0])
    np.testing.assert_allclose(pile_up(np.tan(beta), np.full(3, 2.0)),
                               np.pi / 2 - beta * (1 - 2 / np.pi))
    assert pile_up(0.0, 0.0) == 1.0
    assert side_drag_coefficient(0.3) == 0.0
    assert side_drag_coefficient(8.0) == pytest.approx(1.52, abs=0.01)  # the largest value
    assert side_drag_coefficient(1e6) == side_drag_coefficient(25.0)


def test_a_dry_hull_has_no_load(strips: HullStrips):
    nu = [6.0, 0.0, 0.0, 0.0, 0.0, 0.0]
    load = strips.load(**poses(-0.1, nu), nu=nu, dt_s=STEP)
    assert not load.added.any() and not load.wrench.any() and not load.immersion_m.any()


def test_at_rest_the_load_is_the_weight_of_the_water(strips: HullStrips):
    nu = [0.0] * 6
    load = strips.load(**poses(0.10, nu), nu=nu, dt_s=STEP)
    force = -1000.0 * 9.81 * LENGTH * 0.10**2  # the wet section is a triangle of area z^2
    np.testing.assert_allclose(load.wrench, [0, 0, force, 0, -LENGTH / 2 * force, 0],
                               atol=abs(force) * 5e-3)
    np.testing.assert_allclose(load.immersion_m, 0.10)


@pytest.mark.parametrize("start, end", [(0.10, 0.12), (-0.05, 0.10), (0.10, -0.05)])
def test_the_weight_of_the_water_is_a_mean_over_the_step(strips: HullStrips, start, end):
    # At nu 0 the poses are given, so no other force acts but the change of the added mass.
    def load(a: float, b: float):
        level = [Pose(np.eye(3), np.array([0.0, 0.0, z])) for z in (a, b)]
        return strips.load(start=level[0], end=level[1], nu=np.zeros(6), dt_s=STEP)

    whole, first, last = load(start, end), load(start, start), load(end, end)
    np.testing.assert_allclose(whole.wrench, 0.5 * (first.wrench + last.wrench), rtol=1e-12,
                               atol=1e-9)
    assert whole.wrench[2] < 0.0


def test_entry_at_a_constant_speed(strips: HullStrips):
    """The force of a wedge that enters is `C_pu^2 w dA/dt` (`garme2005` eq. 5, 6); at the exit
    there is none."""
    def pushed(w: float) -> float:
        nu = [0.0, 0.0, w, 0.0, 0.0, 0.0]
        there = poses(0.06, nu)
        still = strips.load(**there, nu=[0.0] * 6, dt_s=STEP)
        load = strips.load(**there, nu=nu, dt_s=STEP)
        return float((load.wrench - still.wrench)[2])

    t = strips.tables
    k = 12
    unit = t.added_m[0, 1, k, 1, 1] / t.immersion_m[k] ** 2  # the added mass is unit * z^2
    factor = np.pi / 2 - np.pi / 4 * (1 - 2 / np.pi)
    assert pushed(1.0) == pytest.approx(-1000 * LENGTH * 2 * unit * factor**2 * 0.06, rel=0.05)
    assert pushed(-1.0) == pytest.approx(0.0, abs=1e-6)


def test_the_step_keeps_the_momentum(strips: HullStrips):
    """A free drop with no weight and no weight of water: the momentum of the body and the water
    stays, for a coarse step also, when each step starts from the one before."""
    massless = HullStrips(strips.tables, (0.0, 0.0, 0.0), Fluid(1000.0, 1.2e-6, 1e-12))
    dt, mass, w, depth, last = 5e-3, 40.0, 1.0, -0.002, None
    for _ in range(12):
        nu = [0.0, 0.0, w, 0.0, 0.0, 0.0]
        last = massless.load(**poses(depth, nu, dt_s=dt), nu=nu, dt_s=dt, last=last)
        w += dt * last.wrench[2] / (mass + last.added[2, 2])
        depth += dt * w
    assert w < 0.9
    assert (mass + last.added[2, 2]) * w == pytest.approx(mass, rel=1e-9)


def test_bow_up_at_speed_lifts_and_drags(strips: HullStrips):
    """`faltinsen2005` eq. 9.3: the lift is `U^2 tau A` at the transom, here less by the transom
    factor. The keel is 0.08 m deep there, and the bow is dry."""
    pitch, u = np.radians(3.0), 6.0
    nu = [u * np.cos(pitch), 0.0, u * np.sin(pitch), 0.0, 0.0, 0.0]
    there = poses(0.08, nu, pitch=pitch)
    still = strips.load(start=there["start"], end=there["start"], nu=[0.0] * 6, dt_s=STEP)
    load = strips.load(**there, nu=nu, dt_s=STEP)
    level = there["start"].rotation @ load.wrench[:3]
    assert level[0] < 0.0
    t = strips.tables
    deep = 0.08 * float(pile_up(0.08, 0.16))
    most = 1000 * u**2 * pitch * np.interp(deep, t.immersion_m, t.added_m[0, 1, :, 1, 1])
    lift = -(load.wrench[2] - still.wrench[2])
    assert 0.0 < lift < most


def test_a_dry_stern_has_the_drag_of_the_static_lift(strips: HullStrips):
    """`savitsky1964` eq. 17 for the static lift: `lift tan(trim)`, level, times
    `U^2 / (2 g z)` below the speed of a dry stern; nothing at rest or with the bow down."""
    sharp = HullStrips(strips.tables, (0.0, 0.0, 0.0), WATER, sharp_stern=True)
    depth = 0.08

    def more(u: float, pitch: float) -> np.ndarray:
        nu = [u * np.cos(pitch), 0.0, u * np.sin(pitch), 0.0, 0.0, 0.0]
        there = poses(depth, nu, pitch=pitch)
        both = [s.load(**there, nu=nu, dt_s=STEP).wrench for s in (sharp, strips)]
        return there["start"].rotation @ (both[0] - both[1])[:3]

    pitch = np.radians(3.0)
    half, full = (more(np.sqrt(2 * 9.81 * depth * share), pitch) for share in (0.5, 1.0))
    dry = more(1e3, pitch)  # far above the speed of a dry stern: the share stays 1
    for drag in (half, full, dry):
        np.testing.assert_allclose(drag[1:], 0.0, atol=1e-9)
        assert drag[0] < 0.0
    reach = [np.tanh(2.5 * sharp.x_m / (0.34 * 2 * HALF * u * np.cos(pitch)
                                         / np.sqrt(9.81 * 2 * HALF)))
             for u in (np.sqrt(9.81 * depth), np.sqrt(2 * 9.81 * depth))]
    z = np.maximum(depth - sharp.x_m * np.sin(pitch), 0.0) / np.cos(pitch)
    for drag, share, factor in zip((half, full), (0.5 * np.cos(pitch) ** 2, np.cos(pitch) ** 2),
                                   reach, strict=True):
        lift = 1000 * 9.81 * LENGTH / 8 * float(np.sum(z**2 * factor))
        assert -drag[0] == pytest.approx(lift * np.tan(pitch) * share, rel=0.02)
    assert not more(0.0, pitch).any() and not more(4.0, -pitch).any()


def test_the_loss_at_the_transom_goes_with_the_wet_width_there(strips: HullStrips):
    """`a = min(0.34 B C_v, 1.36 b)`, `b` the water line beam at the transom, mean of the start and
    the end of the step; no loss for a dry transom."""
    def weight(u: float) -> np.ndarray:
        nu = [u, 0.0, 0.0, 0.0, 0.0, 0.0]
        return strips.load(**poses(0.08, nu), nu=nu, dt_s=STEP).weight_m

    def expected(reach: float) -> np.ndarray:
        return LENGTH / 8 * np.tanh(2.5 * strips.x_m / reach)

    slow = 0.34 * 2 * HALF / np.sqrt(9.81 * 2 * HALF)
    np.testing.assert_allclose(weight(3.0), expected(3.0 * slow), rtol=5e-3)
    np.testing.assert_allclose(weight(20.0), expected(1.36 * 0.16), rtol=5e-3)
    np.testing.assert_array_equal(weight(40.0), weight(20.0))
    # Up out of the water in one step: the width at the end is 0, so the reach is half.
    up = strips.load(start=poses(0.08, [0.0] * 6)["start"], end=poses(-0.01, [0.0] * 6)["start"],
                     nu=[20.0, 0.0, 0.0, 0.0, 0.0, 0.0], dt_s=STEP)
    np.testing.assert_allclose(up.weight_m, expected(0.5 * 1.36 * 0.16), rtol=5e-3)
    # Bow down: the transom is dry and the bow is wet.
    down = np.radians(-6.0)
    nu = [20.0, 0.0, 0.0, 0.0, 0.0, 0.0]
    dry = strips.load(**poses(-0.05, nu, pitch=down), nu=nu, dt_s=STEP)
    assert dry.immersion_m[0] == 0.0 and dry.immersion_m[-1] > 0.0
    np.testing.assert_allclose(dry.weight_m, LENGTH / 8)


def test_the_two_sides_are_mirrors(strips: HullStrips):
    mirror = np.array([1.0, -1.0, 1.0, -1.0, 1.0, -1.0])
    nu = np.array([5.0, 0.4, 0.3, 0.1, 0.05, 0.2])
    one = strips.load(**poses(0.08, list(nu), roll=0.1), nu=nu, dt_s=STEP)
    other = strips.load(**poses(0.08, list(nu * mirror), roll=-0.1), nu=nu * mirror, dt_s=STEP)
    np.testing.assert_allclose(one.wrench, other.wrench * mirror, rtol=1e-6, atol=1e-6)


def test_water_that_moves_with_the_hull_leaves_only_its_weight(strips: HullStrips):
    nu, count = [1.0, 0.2, 0.3, 0.0, 0.0, 0.0], len(strips.x_m)
    there = poses(0.08, nu)
    held = {"start": there["start"], "end": there["start"]}
    water = Water(np.zeros(count), np.tile(nu[:3], (count, 1)))
    moved = strips.load(**held, nu=nu, dt_s=STEP, water_start=water, water_end=water)
    weight = strips.load(**held, nu=[0.0] * 6, dt_s=STEP)
    np.testing.assert_allclose(moved.wrench[[0, 1, 5]], weight.wrench[[0, 1, 5]], atol=1e-6)
