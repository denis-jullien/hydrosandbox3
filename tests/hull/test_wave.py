"""The wave drag of a slender hull (`hydrosandbox.hull.wave`) and its place in the load of a
step (`hydrosandbox.hull.forces`)."""

import numpy as np
import pytest

from hydrosandbox.hull import wave
from hydrosandbox.hull.forces import Fluid, HullStrips, Pose
from hydrosandbox.hull.tables import station_tables
from hydrosandbox.sim.body import quaternion, rotation

G = 9.81
WATER = Fluid(density_kgm3=1000.0, viscosity_m2s=1.2e-6, gravity_ms2=G)
LENGTH, HALF, DEEP = 2.0, 0.08, 0.30


def _wedge_hull() -> np.ndarray:
    """A closed hull with its deck at z = 0 and its keel at z = DEEP: a V section, constant from
    the transom (x = 0) to 1 m, and a point at the bow."""
    ring = lambda x, half: np.array([[x, 0.0, DEEP], [x, half, 0.0], [x, -half, 0.0]])
    aft, mid, bow = ring(0.0, HALF), ring(1.0, HALF), ring(LENGTH, 1e-3)
    tri = [[aft[0], aft[1], aft[2]], [bow[0], bow[2], bow[1]]]
    for a, b in ((aft, mid), (mid, bow)):
        for i in range(3):
            j = (i + 1) % 3
            tri += [[a[i], b[i], b[j]], [a[i], b[j], a[j]]]
    out = np.array(tri)
    volume = np.einsum("ij,ij->", out[:, 0], np.cross(out[:, 1], out[:, 2])) / 6.0
    return out if volume > 0 else out[:, ::-1]


@pytest.fixture(scope="module")
def hull() -> tuple[HullStrips, HullStrips]:
    """The hull with no wave drag and with it, on small grids."""
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(wave, "DEPTHS", 5)
        patch.setattr(wave, "FROUDE", (0.0, 0.3, 0.5, 0.75, 1.0))
        patch.setattr(wave, "SLOPE", (-0.04, 0.0, 0.04))
        tables = station_tables(_wedge_hull(), stations=30, immersions=16,
                                heel_rad=np.radians([-10.0, 0.0, 10.0]))
        plain = HullStrips(tables, (0.0, 0.0, 0.0), Fluid(1.0, 1e-6, G))
        made = wave.wave_tables(_wedge_hull(), deepest_m=float(tables.immersion_m[-1]),
                                gravity_ms2=G, strips=plain.steady_pressure_drag)
    return (HullStrips(tables, (0.0, 0.0, 0.0), WATER),
            HullStrips(tables, (0.0, 0.0, 0.0), WATER, wave=made))


def test_the_wave_drag_of_the_wigley_hull_is_the_curve_of_lunde():
    # `faltinsen2005` figure 4.14 (Lunde 1951), read from the figure: B / L = 0.75 / 8, D / L =
    # 1 / 16; the coefficient of his eq. 4.47 with the volume 0.002604 L^3.
    x, z = np.linspace(-0.5, 0.5, 121), np.linspace(0.0, 1 / 16, 25)
    half = 0.5 * 0.75 / 8 * (1 - 4 * x[:, None] ** 2) * (1 - (16 * z) ** 2)
    for froude, read in ((0.35, 0.34), (0.5, 1.24), (1.0, 0.50), (2.0, 0.13)):
        speed = froude * np.sqrt(G)
        drag = wave.wave_drag(x, z, half, speed, G)
        assert 125 / np.pi * drag / (0.5 * speed**2 * 0.002604 ** (2 / 3)) == pytest.approx(
            read, rel=0.03, abs=0.01)


def test_the_half_widths_of_a_mesh_and_the_hollow_that_closes_it():
    x, z = np.array([0.5, 1.5]), np.linspace(0.0, 0.2, 5)
    found = wave.half_widths(_wedge_hull(), x, z + 1e-9)
    np.testing.assert_allclose(found[0], HALF * (1 - z / DEEP), atol=1e-6)
    np.testing.assert_allclose(found[1], 0.5 * (HALF + 1e-3) * (1 - z / DEEP), atol=1e-6)
    # The hull and its hollow: `godo2024` table D.1, half of the depth at 0.235 m behind the
    # transom of a hull of 1.6 m at a Froude number of 0.9, within the step of the places.
    x, z = np.linspace(0.0, 1.6, 401), np.linspace(0.0, 0.02, 401)
    places, half = wave.with_hollow(x, z, np.full((401, 401), 0.05), 0.9 * np.sqrt(G * 1.6), G)
    depth = np.array([z[row > 0].max() if row.any() else 0.0 for row in half])
    assert np.interp(0.01, depth[places < 0], places[places < 0]) == pytest.approx(-0.235, abs=5e-3)
    assert not half[0].any() and len(places) == len(half)


@pytest.mark.parametrize("trim_deg", [0.0, 1.1457628])  # slopes 0 and -0.02: half of a grid step
def test_a_steady_hull_has_the_friction_and_the_wave_drag_only(hull, trim_deg):
    plain, with_wave = hull
    turn = rotation(quaternion(0.0, np.radians(trim_deg)))
    speed = 0.5 * float(np.sqrt(G * LENGTH))
    nu = np.concatenate([turn.T @ [speed, 0.0, 0.0], np.zeros(3)])
    pose = Pose(turn, np.array([0.0, 0.0, -0.15]))
    slope = -np.tan(np.radians(trim_deg))
    deepest = float(plain.immersion_m(pose, np.zeros(30)).max())
    loads = [h.load(start=pose, end=pose, nu=nu, dt_s=1e-3).wrench for h in hull]
    change = turn @ (loads[1] - loads[0])[:3]
    assert abs(change[2]) < 1e-9 * abs(loads[0][2])  # level: the lift is as before
    tables = with_wave._wave
    assert tables is not None
    strips = plain.steady_pressure_drag(speed, slope, deepest)
    u = int(np.argmin(abs(tables.speed_ms - speed)))
    waves = 1000.0 * np.mean([np.interp(deepest, tables.deepest_m, tables.wave_m4s2[u, t])
                              for t in ((1, 1) if trim_deg == 0.0 else (0, 1))])
    # The table of the strips is linear between its points: a few % of a small force.
    assert -change[0] == pytest.approx(waves - strips, rel=0.1)
    assert waves > 0.0


def test_a_hull_that_is_dry_or_goes_backward_has_no_wave_drag(hull):
    tables = hull[1]._wave
    assert tables is not None
    assert tables.added(3.0, 0.0, 0.0) == tables.added(-1.0, 0.0, 0.1) == 0.0
    # Outside the grid: the value at its edge.
    assert tables.added(99.0, 9.0, 9.0) == tables.added(
        *(float(grid[-1]) for grid in (tables.speed_ms, tables.slope, tables.deepest_m)))
    back = {"start": Pose(np.eye(3), np.array([0.0, 0.0, -0.15])), "dt_s": 1e-3,
            "end": Pose(np.eye(3), np.array([0.0, 0.0, -0.15])), "nu": [-1.0, 0, 0, 0, 0, 0]}
    np.testing.assert_array_equal(hull[0].load(**back).wrench, hull[1].load(**back).wrench)
