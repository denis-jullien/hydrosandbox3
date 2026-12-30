"""The open-water record of a propeller and its loads (design 19.36). Each expected value is
made in the test by another path than the code: the cubics by `numpy.polyval`, the moment by
`numpy.cross`, the pose of a frame by `FrameTree.motion`."""

import dataclasses
from pathlib import Path

import numpy as np
import pytest
from built_crafts import typed_project

import hydrosandbox as hs
from hydrosandbox.case.result import PropellerLoad
from hydrosandbox.definition.craft import frame_tree_of
from hydrosandbox.errors import InvalidDefinition
from hydrosandbox.handles import Frame
from hydrosandbox.project.document import from_document, identity, to_document
from hydrosandbox.sea.frame import SeaFrame
from hydrosandbox.sim import body
from hydrosandbox.sim.propulsion import (
    PROPELLER_ADVANCE_RATIO_KIND,
    PROPELLER_MOTOR_LIMITED_KIND,
    PROPELLER_ON_JOINT_FRAME_KIND,
    PROPELLER_OVER_MOTOR_KIND,
    PROPELLER_REVERSED_KIND,
    PROPELLER_STOPPED_KIND,
    carried_notes,
    propeller_items,
    propeller_loads,
)
from hydrosandbox.solver.sea_step import sea_steps, water_velocity

RHO = 1025.0
KT = (0.503559, -0.42431, 0.125257, -0.039024)
KQ = (0.099406, -0.08904, 0.051152, -0.020949)
AT = (-0.188, 0.249, 0.425)
LIMITS = (-100.0, 100.0)
SPEED = hs.Signal("prop", "speed", "rev/s")
"""The speed of the propeller `prop` of `_prop`."""


def _record(**kwargs):
    return hs.OpenWater(kt=KT, kq=KQ, j_range=(0.2, 1.6), **kwargs)


def _prop(**kwargs):
    kwargs.setdefault("open_water", _record())
    return hs.Propeller("prop", AT, 0.1, limits_revps=LIMITS, **kwargs)


BODY = hs.Body(10.0, (0.0, 0.0, 0.0), inertia_cg_kgm2=((1.0, 0, 0), (0, 1.0, 0), (0, 0, 1.0)))


def _vessel(prop):
    return hs.Craft("craft", [prop], body=BODY, actuators=[hs.FirstOrder("motor", prop, 0.1)])


def _loads(prop, nu, n, angles=None):
    vessel = _vessel(prop)
    return propeller_loads(propeller_items(vessel), frame_tree_of(vessel), np.array(nu, float),
                           angles or {}, {SPEED: n}, RHO)


def _cubic(c, j):
    return float(np.polyval(c[::-1], j))


def test_thrust_torque_and_power_at_one_point():
    (load,), lines = _loads(_prop(), (6, 0, 0, 0, 0, 0), 60.0)
    assert isinstance(load, PropellerLoad) and lines == ()
    assert load.advance_ratio == pytest.approx(1.0)
    thrust = RHO * 3600.0 * 1e-4 * _cubic(KT, 1.0)
    assert load.thrust_n == pytest.approx(thrust, rel=1e-12)
    assert load.thrust_n == pytest.approx(61.0, rel=0.005)
    torque = RHO * 3600.0 * 1e-5 * _cubic(KQ, 1.0)
    assert load.torque_nm == pytest.approx(torque, rel=1e-12)
    assert load.torque_nm == pytest.approx(1.508, rel=0.01)
    assert load.power_w == pytest.approx(2 * np.pi * 60.0 * load.torque_nm)
    assert load.wrench_body.shape == (6,) and load.wrench_body[0] > 0
    force = np.array([load.thrust_n, 0.0, 0.0])
    np.testing.assert_allclose(load.wrench_body[:3], force)
    np.testing.assert_allclose(load.wrench_body[3:], np.cross(AT, force))
    assert load.propeller == "prop"


CURVES = Path(__file__).parents[2] / "vessels" / "minipoc" / "assets" / "minipoc_propeller_cfd_curves.csv"
FILE_POINTS = (1.0, 1.10, 1.15)
"""Design 19.36 test 5: three points of the file. `J` 1.0 is the point of the test above; 1.10 and
1.15 are the points of the file nearest the `J` of the two trims of the MiniPOC at 6 m/s (1.069
tripped, 1.142 free; record item 17): a call of Task 12 of the plan `2026-11-27-force-balance`."""


@pytest.mark.parametrize("j", FILE_POINTS)
def test_thrust_and_torque_at_three_points_of_the_file(j):
    """The thrust and the torque of the cubics of the MiniPOC (`KT`, `KQ`) against
    `rho n^2 D^4 K_T` and `rho n^2 D^5 K_Q` with the values of the file at `J`, 60 rev/s, within
    the bands of the point above (0.5 % and 1 %)."""
    data = np.loadtxt(CURVES, delimiter=",", skiprows=1)
    row = data[np.flatnonzero(np.isclose(data[:, 0], j))[0]]
    n = 60.0
    (load,), lines = _loads(_prop(), (j * n * 0.1, 0, 0, 0, 0, 0), n)
    assert lines == () and load.advance_ratio == pytest.approx(j)
    thrust, torque = RHO * n**2 * 0.1**4 * row[1], RHO * n**2 * 0.1**5 * row[2] / 10.0
    print(f"J {j}: thrust {load.thrust_n:.4f} N against {thrust:.4f} N "
          f"({load.thrust_n / thrust - 1.0:+.3%}), torque {load.torque_nm:.5f} N m against "
          f"{torque:.5f} N m ({load.torque_nm / torque - 1.0:+.3%})")
    assert load.thrust_n == pytest.approx(thrust, rel=0.005)
    assert load.torque_nm == pytest.approx(torque, rel=0.01)


def test_the_wake_fraction_lowers_the_advance_speed():
    prop = _prop(open_water=_record(wake_fraction=0.2))
    (load,), _ = _loads(prop, (6, 0, 0, 0, 0, 0), 60.0)
    assert load.advance_ratio == pytest.approx(0.8)
    assert load.thrust_n == pytest.approx(RHO * 3600.0 * 1e-4 * _cubic(KT, 0.8), rel=1e-12)


def test_a_yaw_rate_changes_the_advance_speed_of_an_off_centre_propeller():
    r = 0.5
    (load,), _ = _loads(_prop(), (6, 0, 0, 0, 0, r), 60.0)
    # x component of v + omega x r with omega = (0, 0, r): 6 - r * y
    expected = (6.0 - r * AT[1]) / (60.0 * 0.1)
    assert load.advance_ratio == pytest.approx(expected)
    assert expected != pytest.approx(1.0)


def test_the_frame_moves_the_hub_and_the_axis():
    tilt = hs.Joint("tilt", (-0.1, 0.0, 0.4), (0, 1, 0), limits_rad=(-0.5, 0.5))
    angle = hs.Signal("tilt", "angle", "rad")
    prop = _prop(on=tilt)
    vessel = hs.Craft("craft", [prop], body=BODY, actuators=[hs.FirstOrder("tilt", tilt, 0.05)])
    a = 0.3
    (load,), _ = propeller_loads(
        propeller_items(vessel), frame_tree_of(vessel), np.array([6.0, 0, 0, 0, 0, 0]), {angle: a},
        {SPEED: 60.0}, RHO,
    )
    pose = frame_tree_of(vessel).motion(Frame("tilt"), {angle: a})
    rotation, position = np.array(pose.rotation), np.array(pose.position_m)
    axis = rotation @ np.array([1.0, 0, 0])
    hub = rotation @ np.array(AT) + position
    assert load.advance_ratio == pytest.approx(6.0 * axis[0] / 6.0)
    force = load.thrust_n * axis
    np.testing.assert_allclose(load.wrench_body[:3], force)
    np.testing.assert_allclose(load.wrench_body[3:], np.cross(hub, force))


def test_j_outside_the_range_keeps_the_end_value_and_gives_a_line():
    (load,), lines = _loads(_prop(), (6, 0, 0, 0, 0, 0), 10.0)
    assert load.advance_ratio == pytest.approx(1.6)
    assert load.thrust_n == pytest.approx(RHO * 100.0 * 1e-4 * _cubic(KT, 1.6), rel=1e-12)
    (line,) = lines
    assert line.kind == PROPELLER_ADVANCE_RATIO_KIND and line.subject == ("prop",)
    assert line.number == pytest.approx(6.0 - 1.6, rel=1e-12)  # J 6 against the end 1.6
    assert "6" in line.text and "0.2" in line.text and "1.6" in line.text


def test_a_stopped_and_a_reversed_shaft_give_no_force_and_a_line():
    (stopped,), lines = _loads(_prop(), (6, 0, 0, 0, 0, 0), 0.0)
    assert np.isnan(stopped.advance_ratio)
    assert stopped.thrust_n == 0.0 and stopped.torque_nm == 0.0 and stopped.power_w == 0.0
    assert not stopped.wrench_body.any()
    (line,) = lines
    assert (line.kind, line.subject, line.number) == (PROPELLER_STOPPED_KIND, ("prop",), None)
    assert "not modelled" in line.text
    (back,), lines = _loads(_prop(), (6, 0, 0, 0, 0, 0), -20.0)
    assert back.thrust_n == 0.0 and not back.wrench_body.any()
    (line,) = lines
    assert (line.kind, line.subject, line.number) == (PROPELLER_REVERSED_KIND, ("prop",), 20.0)
    assert "outside the range" in line.text


def test_a_craft_that_moves_backward():
    (load,), lines = _loads(_prop(), (-3, 0, 0, 0, 0, 0), 60.0)
    assert load.advance_ratio == pytest.approx(0.2)
    assert np.isfinite(load.thrust_n) and load.thrust_n > 0
    assert len(lines) == 1


def test_loads_only_for_propellers_with_a_record_in_vessel_order():
    other = hs.Propeller("bare", AT, 0.1, limits_revps=LIMITS)
    vessel = hs.Craft("craft", [other, _prop()], body=BODY)
    loads, _ = propeller_loads(propeller_items(vessel), frame_tree_of(vessel),
                               np.array([6.0, 0, 0, 0, 0, 0]), {}, {SPEED: 60.0}, RHO)
    assert [load.propeller for load in loads] == ["prop"]


def test_open_water_refuses_wrong_values():
    with pytest.raises(InvalidDefinition, match="kt has 3 items"):
        hs.OpenWater(kt=KT[:3], kq=KQ, j_range=(0.2, 1.6))  # pyright: ignore[reportArgumentType]
    with pytest.raises(InvalidDefinition, match="low < high"):
        hs.OpenWater(kt=KT, kq=KQ, j_range=(1.6, 0.2))
    with pytest.raises(InvalidDefinition, match=">= 0"):
        hs.OpenWater(kt=KT, kq=KQ, j_range=(-0.1, 1.6))
    with pytest.raises(InvalidDefinition, match="wake_fraction"):
        hs.OpenWater(kt=KT, kq=KQ, j_range=(0.2, 1.6), wake_fraction=1.0)
    with pytest.raises(InvalidDefinition, match="open_water"):
        hs.Propeller("p", AT, 0.1, limits_revps=LIMITS, open_water=KT)  # pyright: ignore[reportArgumentType]


def test_a_propeller_with_no_record_keeps_its_identity():
    bare = hs.Propeller("p", AT, 0.1, limits_revps=LIMITS)
    doc = to_document(bare)
    assert "open_water" not in doc
    assert from_document(doc) == bare
    with_none = {**doc, "open_water": None}
    assert identity(with_none) == identity(doc)
    kinds = to_document(_prop())
    assert kinds["open_water"]["type"] == "OpenWater"
    assert from_document(kinds) == _prop()
    assert identity(kinds) != identity(doc)


def test_the_wrench_of_a_load_is_read_only_and_not_shared():
    """M9 of the final review: each `wrench_body` is read-only, and two stopped propellers do not
    share one array."""
    prop_2 = hs.Propeller("prop_2", AT, 0.1, limits_revps=LIMITS, open_water=_record())
    vessel = hs.Craft("craft", [_prop(), prop_2], body=BODY)
    nu = np.array([6.0, 0, 0, 0, 0, 0])
    for speeds in ({SPEED: 0.0, prop_2.speed: 0.0},
                   {SPEED: -5.0, prop_2.speed: 0.0},
                   {SPEED: 60.0, prop_2.speed: 50.0}):
        loads, _ = propeller_loads(propeller_items(vessel), frame_tree_of(vessel), nu, {}, speeds, RHO)
        first, second = (load.wrench_body for load in loads)
        assert not first.flags.writeable and not second.flags.writeable
        assert not np.shares_memory(first, second)
        with pytest.raises(ValueError, match="read-only"):
            first[0] = 1.0


def test_a_propeller_on_a_joint_frame_gives_a_build_note():
    """Ruling F13: a propeller with a record on a frame that a joint carries gives one build
    note that names the propeller and the joint; the saved craft give none."""
    from flight_craft import with_parts
    from trim_craft import propelled_boat

    boat = propelled_boat()
    prop = dataclasses.replace(boat.part("prop", hs.Propeller), on=boat.thing("rake", hs.Joint))
    vessel = with_parts(boat, name="prop_on_rake", prop=prop)
    # "none": a check of stages 2 and 3 in unbounded water (free-surface design D1).
    plan = hs.Solve(dt_s=0.005, reference_speed_ms=6.0, speed_range_ms=(4.0, 10.0), free_surface="none")
    sim = hs.build(vessel, hs.mesh(vessel, plan), dataclasses.replace(plan, engine="reference"))
    notes = [line for line in sim._build_notes if line.kind == PROPELLER_ON_JOINT_FRAME_KIND]
    print("\n" + "\n".join(line.text for line in notes))
    assert len(notes) == 1
    note = notes[0]
    assert note.subject == ("prop",) and note.origin == "build"
    assert "propeller prop is on the frame rake, which the joint of rake.angle carries" in note.text
    assert "not in the joint load" in note.text and "not in the advance speed" in note.text
    assert note.text in sim.captive({hs.flight.surge: 6.0}).health
    saved = [boat, hs.reference_boat()]
    for craft in ("minipoc", "kitefoil"):
        saved.append(typed_project(craft).craft)
    for craft in saved:
        assert carried_notes(frame_tree_of(craft), propeller_items(craft)) == ()


LONG = hs.Sea.regular(height_m=6.0, period_s=60.0, from_deg=0.0)   # wave length 5.6 km
FRAME = SeaFrame(np.array([0.0, 0.0, -0.2]),
                 body.rotation(body.quaternion(0.0, np.radians(3.0), np.radians(30.0))), 22.5)
FIT = (np.array([[0.0, 0.0, 0.5], [-2.0, 0.3, 0.6]]), np.array([0.5, 0.5]))
STEP = sea_steps(LONG, (FRAME,), *FIT, "plane")[0]
WATER = water_velocity(STEP, np.zeros((1, 3)))[0]   # about (0.18, -0.11, 0.23) m/s, body axes
SEA_NU = np.array([6.0, 0.2, 0.1, 0.0, 0.05, 0.1])


def test_the_propeller_wrench_in_a_sea_is_the_wrench_at_the_relative_velocity():
    prop = _prop(open_water=_record(wake_fraction=0.1))
    vessel = _vessel(prop)
    items, tree = propeller_items(vessel), frame_tree_of(vessel)

    def load(nu, sea):
        loads, _ = propeller_loads(items, tree, nu, {}, {SPEED: 60.0}, RHO, sea=sea)
        return loads[0].wrench_body

    moved_nu = SEA_NU.copy()
    moved_nu[:3] -= WATER
    in_sea, calm, moved = load(SEA_NU, STEP), load(SEA_NU, None), load(moved_nu, None)
    scale = np.abs(calm).max()
    assert np.abs(in_sea - moved).max() <= 2e-3 * scale   # the sea is a relative velocity
    assert np.abs(in_sea - calm).max() >= 2e-2 * scale    # and the test sees the sea


# The power limit


def _power(j, n):
    return 2 * np.pi * RHO * n**3 * 1e-5 * _cubic(KQ, j)


def test_the_motor_limit_lowers_the_speed_to_the_power_limit():
    free, _ = _loads(_prop(), (6, 0, 0, 0, 0, 0), 90.0)
    (load,), lines = _loads(_prop(power_limit_w=1000.0), (6, 0, 0, 0, 0, 0), 90.0)
    assert free[0].power_w > 1000.0 and free[0].speed_revps == 90.0
    n = load.speed_revps
    assert 0.0 < n < 90.0
    assert _power(6.0 / (n * 0.1), n) == pytest.approx(1000.0, rel=1e-9)
    assert load.power_w == pytest.approx(1000.0, rel=1e-9)
    assert load.advance_ratio == pytest.approx(6.0 / (n * 0.1))
    assert load.thrust_n == pytest.approx(RHO * n**2 * 1e-4 * _cubic(KT, load.advance_ratio))
    (line,) = lines
    assert line.kind == PROPELLER_MOTOR_LIMITED_KIND and line.subject == ("prop",)
    assert line.number == pytest.approx(90.0 - n)


def test_below_the_power_limit_the_load_is_the_same():
    (free,), _ = _loads(_prop(), (6, 0, 0, 0, 0, 0), 60.0)
    (load,), lines = _loads(_prop(power_limit_w=1000.0), (6, 0, 0, 0, 0, 0), 60.0)
    assert lines == () and load[:5] == free[:5] and load.speed_revps == 60.0
    np.testing.assert_array_equal(load.wrench_body, free.wrench_body)


def test_the_power_limit_holds_at_rest_and_when_the_boat_goes_back():
    for u in (0.0, -3.0):
        (load,), _ = _loads(_prop(power_limit_w=1000.0), (u, 0, 0, 0, 0, 0), 90.0)
        assert load.power_w == pytest.approx(1000.0, rel=1e-9)
        assert load.speed_revps == pytest.approx(
            (1000.0 / (2 * np.pi * RHO * 1e-5 * _cubic(KQ, 0.2))) ** (1 / 3))


def test_a_power_limit_needs_a_torque_curve_and_one_crossing():
    with pytest.raises(InvalidDefinition, match="open_water"):
        _prop(open_water=None, power_limit_w=1000.0)
    with pytest.raises(InvalidDefinition, match="power_limit_w"):
        _prop(power_limit_w=0.0)
    steep = hs.OpenWater(kt=KT, kq=(0.01, 0.0, 0.0, 0.05), j_range=(0.2, 1.6))
    _prop(open_water=steep, power_limit_w=1000.0)  # 3 KQ - J KQ' = 0.03: rises
    with pytest.raises(InvalidDefinition, match="does not rise"):
        _prop(open_water=hs.OpenWater(kt=KT, kq=(-0.01, 0.0, 0.0, 0.05), j_range=(0.2, 1.6)),
              power_limit_w=1000.0)


def test_a_document_keeps_the_limits_and_leaves_them_out_when_there_are_none():
    plain = _vessel(_prop())
    text = str(to_document(plain))
    assert "power_limit_w" not in text and "torque_limit_nm" not in text and "rate_limit" not in text
    prop = _prop(power_limit_w=1000.0, torque_limit_nm=2.5)
    vessel = hs.Craft("craft", [prop], body=BODY,
                      actuators=[hs.FirstOrder("motor", prop, 0.1, rate_limit=50.0)])
    back = from_document(to_document(vessel))
    assert back.part("prop") == prop and back.actuators[0].rate_limit == 50.0
    assert identity(to_document(back)) == identity(to_document(vessel))
    assert identity(to_document(vessel)) != identity(to_document(plain))


def test_with_no_limit_applied_the_load_is_free_and_a_line_gives_the_power():
    """The trim and `linearize` (`limited` False): the load of the asked speed."""
    vessel = _vessel(_prop(power_limit_w=1000.0))
    nu = np.array([6.0, 0, 0, 0, 0, 0])
    (free,), _ = _loads(_prop(), nu, 90.0)
    (load,), lines = propeller_loads(propeller_items(vessel), frame_tree_of(vessel), nu, {},
                                     {SPEED: 90.0}, RHO, limited=False)
    assert load[:5] == free[:5] and load.speed_revps == 90.0
    (line,) = lines
    assert line.kind == PROPELLER_OVER_MOTOR_KIND and line.subject == ("prop",)
    (held,), _ = _loads(_prop(power_limit_w=1000.0), nu, 90.0)
    assert line.number == pytest.approx(90.0 - held.speed_revps)
    _, none = propeller_loads(propeller_items(vessel), frame_tree_of(vessel), nu, {},
                              {SPEED: 60.0}, RHO, limited=False)
    assert none == ()


def test_the_torque_limit_acts_at_low_speed_and_the_power_limit_at_high_speed():
    """The motor has the two limits; the lower speed of the two is used, and the line names the
    limit that acts. They meet at `P / (2 pi Q)`: 1000 W and 2.5 N m at 63.7 rev/s."""
    prop = _prop(power_limit_w=1000.0, torque_limit_nm=2.5)
    names = []
    for u in (0.0, 3.0, 6.0, 9.0):
        (load,), (line, *_) = _loads(prop, (u, 0, 0, 0, 0, 0), 100.0)
        (power,), _ = _loads(_prop(power_limit_w=1000.0), (u, 0, 0, 0, 0, 0), 100.0)
        (torque,), _ = _loads(_prop(torque_limit_nm=2.5), (u, 0, 0, 0, 0, 0), 100.0)
        assert torque.torque_nm == pytest.approx(2.5, rel=1e-9) or torque.speed_revps == 100.0
        assert load.speed_revps == pytest.approx(min(power.speed_revps, torque.speed_revps))
        assert load.power_w <= 1000.0 * (1 + 1e-9) and load.torque_nm <= 2.5 * (1 + 1e-9)
        assert line.kind == PROPELLER_MOTOR_LIMITED_KIND
        first = "torque" if load.speed_revps < 1000.0 / (2 * np.pi * 2.5) else "power"
        assert f"its {first} limit" in line.text
        names.append(first)
    assert names[0] == "torque" and names[-1] == "power"


def test_a_torque_limit_is_checked_as_the_power_limit():
    with pytest.raises(InvalidDefinition, match="open_water"):
        _prop(open_water=None, torque_limit_nm=2.5)
    with pytest.raises(InvalidDefinition, match="torque_limit_nm"):
        _prop(torque_limit_nm=-1.0)
    # 2 KQ - J KQ' = 0.02 - 0.05 J^3 < 0 above J 0.74, 3 KQ - J KQ' = 0.03: the power rises, the
    # torque does not.
    steep = hs.OpenWater(kt=KT, kq=(0.01, 0.0, 0.0, 0.05), j_range=(0.2, 1.6))
    _prop(open_water=steep, power_limit_w=1000.0)
    with pytest.raises(InvalidDefinition, match="does not rise"):
        _prop(open_water=steep, torque_limit_nm=2.5)


def test_a_flat_torque_curve_is_the_torque_limit():
    curve = hs.TorqueCurve((0.0, 100.0), (2.5, 2.5))
    for u in (-3.0, 0.0, 3.0, 6.0, 9.0):
        (held,), lines = _loads(_prop(torque_curve=curve), (u, 0, 0, 0, 0, 0), 100.0)
        (limit,), other = _loads(_prop(torque_limit_nm=2.5), (u, 0, 0, 0, 0, 0), 100.0)
        assert held.speed_revps == pytest.approx(limit.speed_revps, rel=1e-12)
        assert held.thrust_n == pytest.approx(limit.thrust_n, rel=1e-11)
        assert [line.kind for line in lines] == [line.kind for line in other]


def test_the_propeller_turns_where_its_torque_is_on_the_curve():
    """At rest `J` is the low end of the range, so the torque of the propeller is `c n^2`."""
    c = RHO * 1e-5 * _cubic(KQ, 0.2)
    curve = hs.TorqueCurve((20.0, 60.0), (3.0, 1.0))
    (load,), (line, *_) = _loads(_prop(torque_curve=curve), (0,) * 6, 90.0)
    n = load.speed_revps
    assert 20.0 < n < 60.0 and load.torque_nm == pytest.approx(3.0 - (n - 20.0) / 20.0, rel=1e-9)
    assert c * n**2 == pytest.approx(load.torque_nm, rel=1e-12)
    assert line.kind == PROPELLER_MOTOR_LIMITED_KIND and "torque curve" in line.text
    # Outside the points the curve keeps its end value.
    for speeds, torques, held in (((70.0, 80.0), (1.0, 9.0), 1.0), ((5.0, 10.0), (9.0, 1.0), 1.0)):
        (load,), _ = _loads(_prop(torque_curve=hs.TorqueCurve(speeds, torques)), (0,) * 6, 60.0)
        assert load.torque_nm == pytest.approx(held, rel=1e-9)
    # Below the curve nothing changes.
    free, none = _loads(_prop(), (0,) * 6, n - 0.1)
    same, lines = _loads(_prop(torque_curve=curve), (0,) * 6, n - 0.1)
    assert same[0].torque_nm == free[0].torque_nm and len(lines) == len(none)


def test_the_propeller_stops_at_the_first_crossing_of_a_curve_that_rises_later():
    """A motor that is weak at 40 rev/s and strong at 60 does not get past 40 from rest."""
    c = RHO * 1e-5 * _cubic(KQ, 0.2)
    curve = hs.TorqueCurve((10.0, 40.0, 60.0, 90.0), tuple(
        c * n**2 * part for n, part in ((10.0, 9.0), (40.0, 0.9), (60.0, 1.5), (90.0, 0.5))))
    (load,), _ = _loads(_prop(torque_curve=curve), (0,) * 6, 60.0)
    assert load.speed_revps < 40.0
    assert load.torque_nm == pytest.approx(c * load.speed_revps**2, rel=1e-12)


def test_the_trim_side_gives_a_line_past_the_torque_curve():
    vessel = _vessel(_prop(torque_curve=hs.TorqueCurve((0.0, 100.0), (2.5, 2.5))))
    (load,), lines = propeller_loads(propeller_items(vessel), frame_tree_of(vessel), np.zeros(6),
                                     {}, {SPEED: 90.0}, RHO, limited=False)
    assert load.speed_revps == 90.0
    assert PROPELLER_OVER_MOTOR_KIND in [line.kind for line in lines]


def test_a_torque_curve_is_checked_and_a_document_keeps_it():
    curve = hs.TorqueCurve((5, 10.0, 20.0), (3.0, 4, 2.0))
    assert curve.speed_revps == (5.0, 10.0, 20.0)
    for speeds, torques in (((5.0,), (1.0,)), ((5.0, 5.0), (1.0, 1.0)), ((-1.0, 5.0), (1.0, 1.0)),
                            ((1.0, 5.0), (1.0, 0.0)), ((1.0, 5.0), (1.0, 2.0, 3.0)),
                            ((1.0, float("nan")), (1.0, 2.0))):
        with pytest.raises(InvalidDefinition, match="TorqueCurve"):
            hs.TorqueCurve(speeds, torques)
    with pytest.raises(InvalidDefinition, match="torque_curve needs"):
        _prop(open_water=None, torque_curve=curve)
    for other in ({"power_limit_w": 9.0}, {"torque_limit_nm": 9.0}):
        with pytest.raises(InvalidDefinition, match="not both"):
            _prop(torque_curve=curve, **other)
    assert "torque_curve" not in str(to_document(_vessel(_prop())))
    vessel = _vessel(_prop(torque_curve=curve))
    back = from_document(to_document(vessel))
    assert back.part("prop") == vessel.part("prop")
    assert identity(to_document(back)) == identity(to_document(vessel))
    assert identity(to_document(vessel)) != identity(to_document(_vessel(_prop())))


def test_a_torque_curve_is_read_at_the_shaft_of_the_propeller(tmp_path):
    file = tmp_path / "motor.csv"
    file.write_text("RPM,TORQUE_NM\n600,100\n1200,200\n")
    curve = hs.TorqueCurve.read(file, gear_ratio=2.0, efficiency=0.8)
    assert curve.speed_revps == (5.0, 10.0) and curve.torque_nm == pytest.approx((160.0, 320.0))
    with pytest.raises(InvalidDefinition, match="efficiency"):
        hs.TorqueCurve.read(file, efficiency=1.2)
    file.write_text("RPM,OTHER\n600,100\n1200,200\n")
    with pytest.raises(InvalidDefinition, match="TORQUE_NM"):
        hs.TorqueCurve.read(file)
