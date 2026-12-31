"""The hulls of a craft in a flight (`hydrosandbox.sim.hulls`): when a flight has them, the load
of a step, and `advance` with them."""

import numpy as np
import pytest
from trim_craft import boat_craft, coarse_boat_solve
from trim_craft import solve as solved_trim

import hydrosandbox as hs
from hydrosandbox.hull.forces import Fluid, HullStrips, Pose
from hydrosandbox.hull.radiation import radiation_tables
from hydrosandbox.hull.tables import station_tables
from hydrosandbox.project.document import from_document, to_document
from hydrosandbox.sim import body
from hydrosandbox.sim.body import quaternion
from hydrosandbox.sim.hulls import (
    HULL_IN_WATER_KIND,
    HULL_NOT_IN_FLIGHT_KIND,
    HULL_OUTSIDE_SOURCE_KIND,
    FlightHulls,
    flight_hulls,
)
from hydrosandbox.store import Store

LEVEL = quaternion(0.0, 0.0)
DT = 0.005


def _box() -> np.ndarray:
    """A closed box, 2 m x 0.2 m x 0.3 m, its bottom at z = 0, its triangles outward."""
    c = np.array([(a, b, d) for a in (0.0, 2.0) for b in (-0.1, 0.1) for d in (-0.3, 0.0)])
    quads = [(0, 1, 3, 2), (4, 6, 7, 5), (0, 4, 5, 1), (2, 3, 7, 6), (0, 2, 6, 4), (1, 5, 7, 3)]
    tri = [c[[q[0], q[i], q[i + 1]]] for q in quads for i in (1, 2)]
    middle = c.mean(axis=0)
    return np.array([t if np.dot(np.cross(t[1] - t[0], t[2] - t[0]), t[0] - middle) > 0
                     else t[::-1] for t in tri])


@pytest.fixture(scope="module")
def hulls() -> FlightHulls:
    tables = station_tables(_box(), stations=6, heel_rad=np.radians([-10.0, 0.0, 10.0]),
                            immersions=8)
    fluid = Fluid(1025.0, 1.2e-6, 9.80665)
    return FlightHulls({"stbd": HullStrips(tables, (-1.0, 0.4, 0.0), fluid),
                        "port": HullStrips(tables, (-1.0, -0.4, 0.0), fluid)})


def _step(hulls: FlightHulls, depth_m: float, nu, *, sea=None, last=None):
    return hulls.step(np.array([0.0, 0.0, depth_m]), LEVEL, np.asarray(nu, float), DT, 0.0, sea,
                      last)


def test_a_flight_is_without_its_hulls_by_choice_only():
    loaded = hs.load("vessels/minipoc/minipoc.py")
    assert loaded.solve is not None
    found = flight_hulls(loaded.craft, loaded.solve, Store())
    assert found.missing == ("hull_stbd", "hull_port") and found.hulls is None and not found.note
    chosen = flight_hulls(loaded.craft, loaded.solve, Store(), False)
    dry = flight_hulls(loaded.craft, loaded.solve.with_(free_surface="none"), None)
    for each, why in ((chosen, "hulls=False"), (dry, "free_surface")):
        assert each.hulls is None and not each.missing
        assert "hull_stbd, hull_port" in each.note and why in each.note


@pytest.mark.gpu
def test_no_flight_starts_without_the_hull_tables():
    """The trim of a craft with a hull needs no table of it; a flight does, or `hulls=False`."""
    minipoc = hs.load("vessels/minipoc/minipoc.py").craft
    craft = from_document({**to_document(hs.reference_boat()),
                           "hulls": to_document(minipoc)["hulls"][:1]},
                          files_from="vessels/minipoc")
    setup = boat_craft(craft, settings=coarse_boat_solve("image"))
    sim, made, solve = setup.sim, setup.sim.mesh, setup.sim.solve
    trim = sim.trim_problem(motion=hs.STRAIGHT).solve({**setup.pins, hs.flight.height: 0.2})
    with pytest.raises(hs.MissingHullTables, match=r"hs hull .*hulls=False") as caught:
        sim.state(trim)
    assert caught.value.data["hulls"] == ["hull_stbd"]
    bare = hs.build(craft, made, solve, hulls=False)
    out = bare.advance(bare.state(trim), bare.command(trim))
    assert HULL_NOT_IN_FLIGHT_KIND in [line.kind for line in out.health_lines] and not out.hulls


def test_a_dry_step_then_a_wet_step(hulls: FlightHulls):
    dry = _step(hulls, -0.05, [6.0, 0, 0, 0, 0, 0])
    assert not dry.wet and dry.clearance_m == pytest.approx((0.05, 0.05))
    assert not hulls.contacts(dry, np.zeros(6))["port"].wrench_body.any()
    wet = _step(hulls, 0.05, [6.0, 0, 0.5, 0, 0, 0], last=dry)
    contacts = hulls.contacts(wet, np.zeros(6))
    stbd, port = contacts["stbd"].wrench_body, contacts["port"].wrench_body
    assert stbd[2] < 0.0 and stbd[0] < 0.0  # up and against the motion
    np.testing.assert_allclose(stbd, port * [1, -1, 1, -1, 1, -1], rtol=1e-6, atol=1e-6)
    assert contacts["stbd"].clearance_m == pytest.approx(-0.0525)
    lines = hulls.lines(wet)
    assert [line.kind for line in lines] == [HULL_IN_WATER_KIND] * 2
    slow = hulls.lines(_step(hulls, 0.05, [1.0, 0, 0, 0, 0, 0]))
    assert HULL_OUTSIDE_SOURCE_KIND in [line.kind for line in slow]


def test_the_two_hulls_of_a_pair_keep_their_waves_until_both_are_dry(hulls: FlightHulls):
    tables = station_tables(_box(), stations=6, heel_rad=np.radians([-10.0, 0.0, 10.0]),
                            immersions=8)
    made = radiation_tables(_box(), tables, apart_m=0.4)
    fluid = Fluid(1025.0, 1.2e-6, 9.80665)
    pair = FlightHulls({name: HullStrips(tables, (-1.0, y, 0.0), fluid, radiation=made)
                        for name, y in (("stbd", 0.4), ("port", -0.4))})
    down = [6.0, 0, 0.5, 0, 0, 0]
    first = _step(pair, 0.05, down)
    (waves,) = first.waves
    assert waves is not None and waves.momentum.shape[0] == 2
    kept = waves.height.copy()
    second = _step(pair, 0.0525, down, last=first)
    np.testing.assert_array_equal(waves.height, kept)  # a step can run again
    plain = _step(hulls, 0.0525, down, last=_step(hulls, 0.05, down))
    extra = second.wrench - plain.wrench
    assert np.isfinite(extra).all() and abs(extra[2]) > 1.0
    np.testing.assert_allclose(second.added, plain.added)
    loads = [load.wrench for load in second.loads if load is not None]
    np.testing.assert_allclose(sum(loads), second.wrench)
    np.testing.assert_allclose(loads[0], loads[1] * [1, -1, 1, -1, 1, -1], rtol=1e-6, atol=1e-6)
    ahead = _step(pair, 0.05, [6.0, 0, 0, 0, 0, 0])
    np.testing.assert_allclose(ahead.wrench, _step(hulls, 0.05, [6.0, 0, 0, 0, 0, 0]).wrench)
    dry = _step(pair, -0.05, down, last=second)
    assert not dry.wet and not any(dry.waves)
    again = _step(pair, 0.05, down, last=dry)
    np.testing.assert_array_equal(again.wrench, first.wrench)


def test_a_crest_of_the_sea_touches_a_dry_hull(hulls: FlightHulls):
    sea = hs.Sea.regular(height_m=0.2, period_s=2.0, from_deg=0.0)
    calm = _step(hulls, -0.05, [0.0] * 6)
    heights = [_at(hulls, sea, t) for t in np.linspace(0.0, 2.0, 9)]
    assert not calm.wet
    assert any(step.wet for step in heights) and not all(step.wet for step in heights)


def _at(hulls: FlightHulls, sea, time_s: float):
    return hulls.step(np.array([0.0, 0.0, -0.05]), LEVEL, np.zeros(6), DT, time_s, sea, None)


@pytest.mark.gpu
def test_advance_with_hulls(hulls: FlightHulls):
    """Dry hulls change no bit of a flight. Wet hulls push the body up, and the mean wrench of
    the step is the change that they make."""
    setup = boat_craft()
    trim = solved_trim(setup).trim
    command = setup.sim.command(trim)

    def fly(with_hulls: FlightHulls | None, depth_m: float):
        state = setup.sim.state(trim)
        state._hulls = with_hulls
        state._position[2] = depth_m
        outs = [setup.sim.advance(state, command) for _ in range(3)]
        return state, outs

    plain, _ = fly(None, -1.0)
    dry, outs = fly(hulls, -1.0)
    assert plain._nu.tobytes() == dry._nu.tobytes()
    assert outs[-1].hulls["port"].clearance_m > 0.9
    wet, outs = fly(hulls, 0.05)
    assert wet._nu[2] < plain._nu[2]
    assert HULL_IN_WATER_KIND in [line.kind for line in outs[0].health_lines]
    assert "hull" not in wet.made_by  # the simulator of this test has no hull of its own
    twin = wet.copy()
    a, b = setup.sim.advance(wet, command), setup.sim.advance(twin, command)
    assert a.hulls["stbd"].wrench_body.tobytes() == b.hulls["stbd"].wrench_body.tobytes()


@pytest.mark.gpu
@pytest.mark.parametrize("depth_m, wet", [(0.05, True), (-1.0, False)])
def test_the_pose_of_a_wet_step_moves_with_the_mean_velocity(hulls: FlightHulls, depth_m, wet):
    setup = boat_craft()
    trim = solved_trim(setup).trim
    state = setup.sim.state(trim)
    state._hulls, state._position[2] = hulls, depth_m
    state[hs.flight.pitch_rate] = 0.3
    nu, attitude, position = state._nu.copy(), state._attitude.copy(), state._position.copy()
    out = setup.sim.advance(state, setup.sim.command(trim))
    assert out.stepped and state._hull_step.wet == wet
    moves = 0.5 * (nu + state._nu) if wet else state._nu
    q, at = body.pose_step(attitude, position, moves, setup.sim.solve.dt_s)
    np.testing.assert_array_equal(state._attitude, q)
    np.testing.assert_array_equal(state._position, at)


def test_the_first_touch_of_a_hull_reads_the_same_water_as_the_next_one(hulls: FlightHulls):
    sea = hs.Sea.jonswap(significant_height_m=0.2, peak_period_s=2.5, from_deg=30.0, seed=2)
    nu = [5.0, 0.2, 0.4, 0.05, 0.02, 0.1]
    fresh = _step(hulls, 0.08, nu, sea=sea)
    after_dry = _step(hulls, 0.08, nu, sea=sea, last=_step(hulls, -5.0, nu))
    assert fresh.wet and after_dry.wet and fresh.clearance_m == after_dry.clearance_m
    assert np.array_equal(fresh.wrench, after_dry.wrench)
    assert np.array_equal(fresh.added, after_dry.added)
    turn = body.rotation(np.array([0.9, 0.05, 0.1, 0.4]) / np.sqrt(0.9825))
    place = np.array([1500.0, -800.0, 0.08])
    points = (place + hulls._strips[0]._axis @ turn.T)[:, :2]
    water = hulls._water(hulls._strips[0], Pose(turn, place), sea, 0.7)
    np.testing.assert_allclose(water.height_m, sea._height(points, 0.7), rtol=0.0, atol=1e-13)
    np.testing.assert_allclose(water.velocity_ms, sea._velocity(points, 0.0, 0.7), rtol=0.0,
                               atol=1e-13)


def test_the_warm_step_of_the_hulls_makes_a_load_in_a_sea(hulls: FlightHulls, monkeypatch):
    made = []
    real = HullStrips.load

    def load(self, **given):
        made.append(given)
        return real(self, **given)

    monkeypatch.setattr(HullStrips, "load", load)
    hulls.warm(hs.Sea.regular(height_m=0.01, period_s=2.0, from_deg=0.0))
    assert made and all(given["water_end"].velocity_ms.any() for given in made)


def test_a_value_that_is_not_a_number_gives_a_load_that_is_not_a_number(hulls: FlightHulls):
    # The gate of the body update reads the wrench. The kernel has no check of its indices, so the
    # infinite values are here too: no read outside a table.
    strips, turn = hulls._strips[0], np.eye(3)
    good = Pose(turn, np.array([0.0, 0.0, 0.1]))
    nu = np.array([5.0, 0.0, 0.1, 0.0, 0.0, 0.0])
    for bad in (np.nan, np.inf, -np.inf):
        there = Pose(turn, np.array([0.0, 0.0, bad]))
        lost = strips.load(start=there, end=there, nu=nu, dt_s=DT).wrench
        fast = strips.load(start=good, end=good, nu=nu * [bad, 1, 1, 1, 1, 1], dt_s=DT).wrench
        assert not np.isfinite(fast).all()
        assert not np.isnan(bad) or np.isnan(lost).all()


@pytest.mark.parametrize("roll, pitch", [(0.0, 0.0), (0.12, -0.08), (-0.1, 0.07)])
def test_the_station_forces_add_up_to_the_vertical_force_of_the_hull(hulls, roll, pitch):
    """Desk hull waves design, check 1: the extra lift and the weight of the displaced water (the
    load at rest) are the upward force, with the acceleration of the step."""
    attitude, at = body.quaternion(roll, pitch), np.array([0.0, 0.0, 0.05])
    nu = np.array([6.0, 0.3, 0.8, 0.1, -0.2, 0.05])
    accel = np.array([-1.0, 0.5, -9.0, 2.0, 3.0, -1.0])
    first = hulls.step(at, attitude, nu, DT, 0.0, None, None)
    at = body.pose_step(attitude, at, nu, DT)[1]
    for step in (first, hulls.step(at, attitude, nu, DT, DT, None, first)):
        rest = hulls.step(np.array([0.0, 0.0, 0.05]) if step is first else at, attitude,
                          np.zeros(6), DT, 0.0, None, None)
        down = body.rotation(attitude)[2]
        for name, contact in hulls.contacts(step, accel).items():
            still = hulls.contacts(rest, np.zeros(6))[name]
            np.testing.assert_allclose(still.extra_lift_n, 0.0, atol=1e-9)
            up, weight = (-down @ c.wrench_body[:3] for c in (contact, still))
            assert contact.extra_lift_n.sum() == pytest.approx(up - weight, rel=1e-9)
            y = contact.place[:, 1]
            assert np.all(np.sign(y) == (1 if name == "stbd" else -1)) and contact.place[:, 3].any()
