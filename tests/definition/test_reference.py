# tests/definition/test_reference.py
import math

import numpy as np
import pytest

import hydrosandbox as hs
from examples import reference_boat


def test_reference_boat():
    v = hs.reference_boat()
    p = v.parts
    assert v.name == "reference" and p.body.mass_kg == 70.0
    assert {str(c) for c in v.controls()} == {"flap_port_cmd", "flap_stbd_cmd", "rake_cmd", "yaw_cmd", "motor_cmd"}
    assert [part.name for part in v.lifting_parts()] == ["front_foil", "front_strut", "elevator", "rudder"]
    assert p.elevator.frame == hs.Frame("aft_yaw") and v.frames.parent(hs.Frame("aft_yaw")) == hs.Frame("aft_rake")
    assert p.front_foil.flaps[0].angle == p.flap_port.angle and p.front_foil.flaps[0].eta_to == 0.5


# Tests added after the brief's test: each value of the brief's table.

def les(part: hs.Foil | hs.Strut) -> list[tuple[float, float, float]]:
    return [section.le_m for section in part.sections]


def test_reference_boat_body_and_actuators():
    p = hs.reference_boat().parts
    assert p.body.cg_m == (0.0, 0.0, 0.0)
    assert p.body.inertia_cg_kgm2 == ((20.0, 0.0, 0.0), (0.0, 35.0, 0.0), (0.0, 0.0, 35.0))
    for servo, limit in ((p.flap_port, 0.35), (p.flap_stbd, 0.35), (p.rake, 0.26), (p.yaw, 0.35)):
        assert servo.time_constant_s == pytest.approx(0.05)
        assert servo.limits_rad == pytest.approx((-limit, limit))
    assert p.motor.time_constant_s == pytest.approx(0.1)
    assert p.motor.limits_revps == pytest.approx((0.0, 100.0))
    assert p.prop.shaft_speed == p.motor.speed and p.prop.diameter_m == pytest.approx(0.1)
    assert p.prop.position_m == pytest.approx((0.0, 0.0, 0.0)) and p.prop.frame == hs.BODY


def test_reference_boat_lifting_parts():
    p = hs.reference_boat().parts
    naca4412, naca0012 = hs.Airfoil.naca4("4412"), hs.Airfoil.naca4("0012")
    # Foils from port to starboard; struts from the top (z = 0) to the foot (0.444 and 0.45).
    assert les(p.front_foil) == [(-0.05, -0.40, 0.45), (0.0, 0.0, 0.45), (-0.05, 0.40, 0.45)]
    assert [s.chord_m for s in p.front_foil.sections] == pytest.approx([0.10, 0.14, 0.10])
    assert les(p.front_strut) == [(-0.01, 0.0, 0.0), (-0.01, 0.0, 0.444)]   # above the 4412 mean line
    assert les(p.elevator) == [(-0.85, -0.22, 0.45), (-0.85, 0.0, 0.45), (-0.85, 0.22, 0.45)]
    assert les(p.rudder) == [(-0.85, 0.0, 0.0), (-0.85, 0.0, 0.45)]
    for part, chord in ((p.front_strut, 0.10), (p.elevator, 0.08), (p.rudder, 0.08)):
        assert all(s.chord_m == pytest.approx(chord) for s in part.sections)
        assert all(s.airfoil == naca0012 for s in part.sections)
    assert all(s.airfoil == naca4412 for s in p.front_foil.sections)
    assert all(s.twist_rad == 0.0 for part in (p.front_foil, p.front_strut, p.elevator, p.rudder)
               for s in part.sections)
    port, stbd = p.front_foil.flaps
    assert (port.eta_from, port.eta_to, port.hinge_x_over_c) == pytest.approx((0.0, 0.5, 0.75))
    assert stbd.angle == p.flap_stbd.angle
    assert (stbd.eta_from, stbd.eta_to, stbd.hinge_x_over_c) == pytest.approx((0.5, 1.0, 0.75))
    assert p.front_foil.frame == hs.BODY and p.front_strut.frame == hs.BODY
    assert p.rudder.frame == hs.Frame("aft_yaw")


def test_reference_boat_frames():
    v = hs.reference_boat()
    p = v.parts
    tree = v.frames
    rake, yaw = hs.Frame("aft_rake"), hs.Frame("aft_yaw")
    assert tree.frames() == (hs.BODY, rake, yaw) and tree.parent(rake) == hs.BODY
    assert tree.joint_signal(rake) == p.rake.angle and tree.joint_signal(yaw) == p.yaw.angle
    pose = tree.pose(yaw)
    assert pose.position_m == pytest.approx([-0.83, 0.0, 0.0])
    assert pose.rotation == pytest.approx(np.eye(3))
    # Rake about +y by the right-hand rule: +x of aft_rake goes to -z of the body (nose up).
    turned = tree.pose(rake, {p.rake.angle: math.pi / 2})
    assert turned.rotation @ np.array([1.0, 0.0, 0.0]) == pytest.approx([0.0, 0.0, -1.0])
    # Yaw about +z of aft_rake: +x of aft_yaw goes to +y.
    turned = tree.pose(yaw, {p.rake.angle: 0.0, p.yaw.angle: math.pi / 2})
    assert turned.rotation @ np.array([1.0, 0.0, 0.0]) == pytest.approx([0.0, 1.0, 0.0])


def test_example_prints_parts_controls_and_tree(capsys: pytest.CaptureFixture[str]):
    reference_boat.main()
    out = capsys.readouterr().out
    assert "vessel: reference" in out and "parts (11):" in out and "controls (5):" in out
    assert "aft_rake: revolute" in out and "aft_yaw: revolute" in out
    assert "solve, mesh id " in out and "dt_s 0.005" in out and "front_foil   4          16" in out
