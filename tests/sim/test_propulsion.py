"""The open-water record of a propeller and its loads (design 19.36). Each expected value is
made in the test by another path than the code: the cubics by `numpy.polyval`, the moment by
`numpy.cross`, the pose of a frame by `FrameTree.motion`."""

import dataclasses
from pathlib import Path
from typing import NamedTuple

import numpy as np
import pytest

import hydrosandbox as hs
from hydrosandbox.case.result import PropellerLoad
from hydrosandbox.errors import InvalidDefinition
from hydrosandbox.project.document import from_document, identity, to_document
from hydrosandbox.sim.propulsion import carried_notes, propeller_items, propeller_loads

ROOT = Path(__file__).parents[2]
RHO = 1025.0
KT = (0.503559, -0.42431, 0.125257, -0.039024)
KQ = (0.099406, -0.08904, 0.051152, -0.020949)
AT = (-0.188, 0.249, 0.425)
MOTOR = hs.Shaft("motor", time_constant_s=0.1, limits_revps=(-100.0, 100.0))


def _record(**kwargs):
    return hs.OpenWater(kt=KT, kq=KQ, j_range=(0.2, 1.6), **kwargs)


def _prop(**kwargs):
    kwargs.setdefault("open_water", _record())
    return hs.Propeller("prop", MOTOR.speed, 0.1, AT, **kwargs)


BODY = hs.RigidBody("body", 10.0, (0.0, 0.0, 0.0), ((1.0, 0, 0), (0, 1.0, 0), (0, 0, 1.0)))


class _Parts(NamedTuple):
    motor: hs.Shaft
    prop: hs.Propeller
    body: hs.RigidBody


class _Tilted(NamedTuple):
    tilt: hs.Servo
    motor: hs.Shaft
    prop: hs.Propeller
    body: hs.RigidBody


class _TwoProps(NamedTuple):
    bare: hs.Propeller
    motor: hs.Shaft
    prop: hs.Propeller
    body: hs.RigidBody


def _vessel(prop, frames=None):
    return hs.Vessel("craft", _Parts(MOTOR, prop, BODY), frames=frames)


def _loads(prop, nu, n, angles=None):
    vessel = _vessel(prop)
    return propeller_loads(propeller_items(vessel), vessel.frames, np.array(nu, float),
                           angles or {}, {MOTOR.speed: n}, RHO)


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
    tree = hs.FrameTree()
    pod = tree.revolute("tilt", parent=hs.BODY, at_m=(-0.1, 0.0, 0.4), axis=(0, 1, 0), angle=hs.Signal("tilt", "angle", "rad"))
    angle = hs.Signal("tilt", "angle", "rad")
    prop = _prop(frame=pod)
    servo = hs.Servo("tilt", time_constant_s=0.05, limits_rad=(-0.5, 0.5))
    vessel = hs.Vessel("craft", _Tilted(servo, MOTOR, prop, BODY), frames=tree)
    a = 0.3
    (load,), _ = propeller_loads(
        propeller_items(vessel), vessel.frames, np.array([6.0, 0, 0, 0, 0, 0]), {angle: a},
        {MOTOR.speed: 60.0}, RHO,
    )
    pose = tree.motion(pod, {angle: a})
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
    assert len(lines) == 1
    assert "prop" in lines[0] and "6" in lines[0] and "0.2" in lines[0] and "1.6" in lines[0]


def test_a_stopped_and_a_reversed_shaft_give_no_force_and_a_line():
    (stopped,), lines = _loads(_prop(), (6, 0, 0, 0, 0, 0), 0.0)
    assert np.isnan(stopped.advance_ratio)
    assert stopped.thrust_n == 0.0 and stopped.torque_nm == 0.0 and stopped.power_w == 0.0
    assert not stopped.wrench_body.any()
    assert len(lines) == 1 and "stopped" in lines[0] and "not modelled" in lines[0]
    (back,), lines = _loads(_prop(), (6, 0, 0, 0, 0, 0), -20.0)
    assert back.thrust_n == 0.0 and not back.wrench_body.any()
    assert len(lines) == 1 and "reversed" in lines[0] and "outside the range" in lines[0]


def test_a_craft_that_moves_backward():
    (load,), lines = _loads(_prop(), (-3, 0, 0, 0, 0, 0), 60.0)
    assert load.advance_ratio == pytest.approx(0.2)
    assert np.isfinite(load.thrust_n) and load.thrust_n > 0
    assert len(lines) == 1


def test_loads_only_for_propellers_with_a_record_in_vessel_order():
    other = hs.Propeller("bare", MOTOR.speed, 0.1, AT)
    vessel = hs.Vessel("craft", _TwoProps(other, MOTOR, _prop(), BODY))
    loads, _ = propeller_loads(propeller_items(vessel), vessel.frames,
                               np.array([6.0, 0, 0, 0, 0, 0]), {}, {MOTOR.speed: 60.0}, RHO)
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
        hs.Propeller("p", MOTOR.speed, 0.1, AT, open_water=KT)  # pyright: ignore[reportArgumentType]


def test_a_propeller_with_no_record_keeps_its_identity():
    bare = hs.Propeller("p", MOTOR.speed, 0.1, AT)
    doc = to_document(bare)
    assert "open_water" not in doc
    assert from_document(doc) == bare
    with_none = {**doc, "open_water": None}
    assert identity(with_none) == identity(doc)
    kinds = to_document(_prop())
    assert kinds["open_water"]["type"] == "OpenWater"
    assert from_document(kinds) == _prop()
    assert identity(kinds) != identity(doc)


class _ServoDriven(NamedTuple):
    tilt: hs.Servo
    prop: hs.Propeller
    body: hs.RigidBody
    motor: hs.Shaft


def test_a_propeller_with_a_record_on_a_servo_signal_is_refused():
    """M4 of the final review: a propeller with an `OpenWater` record cannot read a signal of a
    servo, so `propeller_loads` cannot meet a shaft speed that is missing. The propeller refuses
    a signal that is not in rev/s (the angle and the rate of a servo), and the vessel refuses a
    rev/s signal that no shaft produces, with the name of the speed of the shaft."""
    servo = hs.Servo("tilt", time_constant_s=0.05, limits_rad=(-0.5, 0.5))
    for signal in (servo.angle, servo.rate):
        with pytest.raises(hs.UnitMismatch, match="expects rev/s"):
            hs.Propeller("prop", signal, 0.1, AT, open_water=_record())
    prop = hs.Propeller("prop", hs.Signal("tilt", "speed", "rev/s"), 0.1, AT,
                        open_water=_record())
    with pytest.raises(hs.UnknownKeys) as error:
        hs.Vessel("craft", _ServoDriven(servo, prop, BODY, MOTOR))
    text = str(error.value)
    print("\n" + text)
    assert "tilt.speed" in text and "did you mean motor.speed?" in text


class _TwoShafts(NamedTuple):
    motor: hs.Shaft
    prop: hs.Propeller
    motor_2: hs.Shaft
    prop_2: hs.Propeller
    body: hs.RigidBody


def test_the_wrench_of_a_load_is_read_only_and_not_shared():
    """M9 of the final review: each `wrench_body` is read-only, and two stopped propellers do not
    share one array."""
    motor_2 = hs.Shaft("motor_2", time_constant_s=0.1, limits_revps=(-100.0, 100.0))
    prop_2 = hs.Propeller("prop_2", motor_2.speed, 0.1, AT, open_water=_record())
    vessel = hs.Vessel("craft", _TwoShafts(MOTOR, _prop(), motor_2, prop_2, BODY))
    nu = np.array([6.0, 0, 0, 0, 0, 0])
    for speeds in ({MOTOR.speed: 0.0, motor_2.speed: 0.0},
                   {MOTOR.speed: -5.0, motor_2.speed: 0.0},
                   {MOTOR.speed: 60.0, motor_2.speed: 50.0}):
        loads, _ = propeller_loads(propeller_items(vessel), vessel.frames, nu, {}, speeds, RHO)
        first, second = (load.wrench_body for load in loads)
        assert not first.flags.writeable and not second.flags.writeable
        assert not np.shares_memory(first, second)
        with pytest.raises(ValueError, match="read-only"):
            first[0] = 1.0


def test_a_propeller_on_a_joint_frame_gives_a_build_note():
    """Ruling F13: a propeller with a record on a frame that a joint carries gives one build
    note that names the propeller and the joint; the saved craft give none."""
    from trim_craft import propelled_boat

    boat = propelled_boat()
    aft_rake = next(frame for frame in boat.frames.frames() if frame.name == "aft_rake")
    parts = boat.parts._replace(prop=dataclasses.replace(boat.parts.prop, frame=aft_rake))
    vessel = hs.Vessel("prop_on_rake", parts, frames=boat.frames)
    plan = hs.MeshPlan.for_vessel(
        vessel, dt_s=0.005, reference_speed_ms=6.0, speed_range_ms=(4.0, 10.0)
    )
    sim = hs.build(vessel, hs.mesh(vessel, plan), hs.Config(dt_s=0.005), engine="reference")
    notes = [line for line in sim._build_health if line.startswith("propeller ")]
    print("\n" + "\n".join(notes))
    assert len(notes) == 1
    assert "propeller prop" in notes[0] and "aft_rake" in notes[0] and "rake" in notes[0]
    assert "not in the joint load" in notes[0] and "not in the advance speed" in notes[0]
    assert notes[0] in sim.captive({hs.flight.surge: 6.0}).health
    saved = [boat, hs.reference_boat()]
    for craft in ("minipoc", "kitefoil"):
        saved.append(hs.Project.load(ROOT / "vessels" / craft / "project").vessel)
    for craft in saved:
        assert carried_notes(craft.frames, propeller_items(craft)) == ()
