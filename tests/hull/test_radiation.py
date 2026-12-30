"""The waves that a hull makes (`hydrosandbox.hull.radiation`), on a prism with a half circle for
its section."""

from types import SimpleNamespace
from typing import Any

import numpy as np
import pytest

from hydrosandbox.hull import radiation
from hydrosandbox.hull.radiation import HullWaves, WaveState, radiation_tables, section_waves
from hydrosandbox.hull.tables import StationTables, station_tables

RADIUS, LENGTH, RHO, G = 0.15, 1.0, 1000.0, 9.81
AREA = np.pi * RADIUS**2 / 2


def _half_circle() -> np.ndarray:
    """The prism: x from 0 to LENGTH, the flat of the half circle at z = 0, sides of 0.1 m."""
    t = np.linspace(0.0, np.pi, 41)
    ring = np.vstack([np.column_stack([RADIUS * np.cos(t), RADIUS * np.sin(t)]),
                      [[-RADIUS, -0.1], [RADIUS, -0.1]]])
    aft, bow = (np.column_stack([np.full(len(ring), x), ring]) for x in (0.0, LENGTH))
    tri, count = [], len(ring)
    for i in range(count):
        j = (i + 1) % count
        tri += [[aft[i], aft[j], bow[j]], [aft[i], bow[j], bow[i]]]
    for k in range(1, count - 1):
        tri += [[aft[0], aft[k + 1], aft[k]], [bow[0], bow[k], bow[k + 1]]]
    out = np.array(tri)
    volume = np.einsum("ij,ij->", out[:, 0], np.cross(out[:, 1], out[:, 2]))
    return out if volume > 0 else out[:, ::-1]


@pytest.fixture(scope="module")
def stations() -> StationTables:
    return station_tables(_half_circle(), stations=3, heel_rad=np.radians([-5.0, 0.0, 5.0]),
                          immersions=12)


@pytest.fixture(scope="module")
def alone(stations: StationTables) -> HullWaves:
    return HullWaves(radiation_tables(_half_circle(), stations), 1, RHO, G, slices=4)


@pytest.fixture(scope="module")
def pair(stations: StationTables) -> HullWaves:
    return HullWaves(radiation_tables(_half_circle(), stations, apart_m=0.5), 2, RHO, G, slices=4)


def moved(down_ms: float, depth_m: float = RADIUS) -> Any:
    """The two values of a load that the waves read."""
    return SimpleNamespace(down_ms=np.full(3, down_ms), depth_m=np.full(3, depth_m))


def damping(waves: HullWaves, omega: float, dt: float) -> float:
    """The force against the velocity of a heave at rest, for each hull, N s/m, from the last of 8
    periods."""
    state, work, count = None, 0.0, round(2 * np.pi / omega / dt)
    dt = 2 * np.pi / omega / count
    for i in range(8 * count):
        state, force = waves.step(state, [moved(np.cos(omega * i * dt))] * waves.hulls, 0.0, dt)
        if i >= 7 * count:
            work -= force[0].sum() * np.cos(omega * (i + 0.5) * dt) * 2 / count
    return work


# `vugts1968` figure 3.1, read from the figure: omega sqrt(B / 2g) and b / (rho A) sqrt(B / 2g).
@pytest.mark.parametrize("x, measured", [(0.50, 0.584), (0.74, 0.530), (0.99, 0.391),
                                         (1.24, 0.251)])
def test_the_damping_of_a_half_circle_is_that_of_the_tests(alone: HullWaves, x, measured):
    omega = x * np.sqrt(G / RADIUS)
    found = damping(alone, omega, 0.005) / (RHO * AREA * LENGTH) * np.sqrt(RADIUS / G)
    assert found == pytest.approx(measured, rel=0.1)


def test_a_long_step_gives_the_same_damping(alone: HullWaves):
    omega = 6.0
    assert damping(alone, omega, 0.02) == pytest.approx(damping(alone, omega, 0.0025), rel=0.06)


@pytest.mark.parametrize("dt", [0.002, 0.0125, 0.03])
@pytest.mark.parametrize("depth", [0.01, RADIUS])
def test_waves_under_a_hull_at_rest_die_out(alone: HullWaves, pair: HullWaves, dt, depth):
    """Without the lid the waves inside a flat section grow by e in one second."""
    for waves in (alone, pair):
        still = waves.still()
        push = np.random.default_rng(1).normal(size=still.height.shape)
        state = WaveState(still.aft_m, push * waves.tables.dk_m, 0.0 * push, still.momentum)
        for _ in range(round(20.0 / dt)):
            state, _ = waves.step(state, [moved(0.0, depth)] * waves.hulls, 0.0, dt)
        assert abs(state.height).max() < 0.02 * waves.tables.dk_m.max()


def test_two_hulls_share_their_waves(alone: HullWaves, pair: HullWaves):
    opposite: Any = None
    both: Any = None
    one: Any = None
    single: Any = None
    rolled = together = first = np.zeros((2, 3))
    for _ in range(40):
        opposite, rolled = pair.step(opposite, [moved(1.0), moved(-1.0)], 0.0, 0.005)
        both, together = pair.step(both, [moved(1.0), moved(1.0)], 0.0, 0.005)
        one, first = pair.step(one, [moved(1.0), None], 0.0, 0.005)
        single, _ = alone.step(single, [moved(1.0)], 0.0, 0.005)
    np.testing.assert_allclose(rolled, 0.0, atol=1e-9)
    np.testing.assert_allclose(together[0], together[1])
    assert not first[1].any()
    assert abs(both.momentum).max() > 0.0 and abs(single.momentum).max() > 0.0


def test_the_slices_stand_still_in_the_water(alone: HullWaves):
    """A dry pass moves the slices along the hull, one place for each spacing, and changes only the
    phase of the waves. New slices at the bow have none."""
    still, dt = alone.still(), 1e-9
    marks = np.arange(1.0, still.height.shape[0] + 1)[:, None] * np.ones(still.height.shape)
    state = WaveState(still.aft_m + 1e-6, marks, 0.0 * marks, still.momentum)
    ahead, _ = alone.step(state, [moved(0.0, 0.0)], 2.0 * alone.spacing_m / dt, dt)
    np.testing.assert_allclose(ahead.height[:-2], marks[2:], rtol=1e-6)
    assert not ahead.height[-2:].any()
    assert ahead.aft_m == pytest.approx(state.aft_m)
    astern, _ = alone.step(state, [moved(0.0, 0.0)], -2.0 * alone.spacing_m / dt, dt)
    np.testing.assert_allclose(astern.height[2:], marks[:-2], rtol=1e-6)
    assert not astern.height[:2].any()
    assert (state.height == marks).all()  # a step does not change the state before


def test_a_value_that_is_not_a_number_stays_one(alone: HullWaves):
    for speed, load in ((np.nan, moved(1.0)), (0.0, moved(1.0, np.nan)), (0.0, moved(np.nan))):
        state, force = alone.step(None, [load], speed, 0.005)
        assert np.isnan(force).all()
        assert np.isnan(state.height).any()


def test_a_section_under_water_has_no_lid():
    t = np.linspace(0.0, 2 * np.pi, 41)
    k, _ = radiation.wave_numbers(0.3)
    ring = np.column_stack([0.1 * np.sin(t), 0.3 + 0.1 * np.cos(t)])
    felt, sent, own, lid = section_waves([ring], k)
    assert not lid.any()
    assert np.isfinite(felt).all() and np.isfinite(sent).all() and np.isfinite(own).all()


def test_a_deck_under_water_keeps_the_last_section_with_a_water_line(alone: HullWaves,
                                                                     stations: StationTables):
    t = alone.tables
    under = np.asarray(stations.immersion_m) > RADIUS + 0.1
    first = int(np.flatnonzero(under)[0])
    for each in (t.felt_m2, t.sent_m, t.give_m, t.take, t.lid_m):
        np.testing.assert_array_equal(each[:, first:], each[:, first - 1:-1])
    assert abs(t.felt_m2[:, first]).max() > 0.0


def test_no_entry_of_the_tables_has_growing_waves(alone: HullWaves, pair: HullWaves):
    for t in (alone.tables, pair.tables):
        for d in range(1, len(t.immersion_m)):
            own, lid = t.give_m[1, d].T @ t.take[1, d], t.lid_m[1, d].T @ t.lid_m[1, d]
            assert radiation._growth(own, lid, t.k_m, t.dk_m, t.beam_m) < 0.0
