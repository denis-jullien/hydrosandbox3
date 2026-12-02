# tests/definition/test_reference.py
import math

import numpy as np
import pytest

import hydrosandbox as hs
from examples import reference_boat


def test_reference_boat():
    v = hs.reference_boat()
    assert v.name == "reference" and v.body.mass_kg == 70.0
    assert {str(c) for c in v.controls()} == {"flap_port_cmd", "flap_stbd_cmd", "rake_cmd", "yaw_cmd", "motor_cmd"}
    assert [part.name for part in v.lifting_parts()] == ["front_foil", "front_strut", "elevator", "rudder"]
    assert v.part("elevator", hs.Foil).frame == hs.Frame("aft_yaw") and v.frames.parent(hs.Frame("aft_yaw")) == hs.Frame("aft_rake")
    assert v.part("front_foil", hs.Foil).flaps[0].angle == v.part("flap_port", hs.Servo).angle and v.part("front_foil", hs.Foil).flaps[0].eta_to == 0.5


# Tests added after the brief's test: each value of the brief's table.

def les(part: hs.Foil | hs.Strut) -> list[tuple[float, float, float]]:
    return [section.le_m for section in part.sections]


def test_reference_boat_body_and_actuators():
    p = hs.reference_boat()
    assert p.body.cg_m == (0.0, 0.0, 0.0)
    assert p.body.inertia_cg_kgm2 == ((20.0, 0.0, 0.0), (0.0, 35.0, 0.0), (0.0, 0.0, 35.0))
    for servo, limit in ((p.part("flap_port", hs.Servo), 0.35), (p.part("flap_stbd", hs.Servo), 0.35), (p.part("rake", hs.Servo), 0.26), (p.part("yaw", hs.Servo), 0.35)):
        assert servo.time_constant_s == pytest.approx(0.05)
        assert servo.limits_rad == pytest.approx((-limit, limit))
    assert p.part("motor", hs.Shaft).time_constant_s == pytest.approx(0.1)
    assert p.part("motor", hs.Shaft).limits_revps == pytest.approx((0.0, 100.0))
    assert p.part("prop", hs.Propeller).shaft_speed == p.part("motor", hs.Shaft).speed and p.part("prop", hs.Propeller).diameter_m == pytest.approx(0.1)
    assert p.part("prop", hs.Propeller).position_m == pytest.approx((0.0, 0.0, 0.0)) and p.part("prop", hs.Propeller).frame == hs.BODY


def test_reference_boat_lifting_parts():
    p = hs.reference_boat()
    naca4412, naca0012 = hs.Airfoil.naca4("4412"), hs.Airfoil.naca4("0012")
    # Foils from port to starboard; struts from the top (z = 0) to the foot (0.444 and 0.45).
    assert les(p.part("front_foil", hs.Foil)) == [(-0.05, -0.40, 0.45), (0.0, 0.0, 0.45), (-0.05, 0.40, 0.45)]
    assert [s.chord_m for s in p.part("front_foil", hs.Foil).sections] == pytest.approx([0.10, 0.14, 0.10])
    assert les(p.part("front_strut", hs.Strut)) == [(-0.01, 0.0, 0.0), (-0.01, 0.0, 0.444)]   # above the 4412 mean line
    assert les(p.part("elevator", hs.Foil)) == [(-0.85, -0.22, 0.45), (-0.85, 0.0, 0.45), (-0.85, 0.22, 0.45)]
    assert les(p.part("rudder", hs.Strut)) == [(-0.85, 0.0, 0.0), (-0.85, 0.0, 0.45)]
    for part, chord in ((p.part("front_strut", hs.Strut), 0.10), (p.part("elevator", hs.Foil), 0.08), (p.part("rudder", hs.Strut), 0.08)):
        assert all(s.chord_m == pytest.approx(chord) for s in part.sections)
        assert all(s.airfoil == naca0012 for s in part.sections)
    assert all(s.airfoil == naca4412 for s in p.part("front_foil", hs.Foil).sections)
    assert all(s.twist_rad == 0.0 for part in (p.part("front_foil", hs.Foil), p.part("front_strut", hs.Strut), p.part("elevator", hs.Foil), p.part("rudder", hs.Strut))
               for s in part.sections)
    port, stbd = p.part("front_foil", hs.Foil).flaps
    assert (port.eta_from, port.eta_to, port.hinge_x_over_c) == pytest.approx((0.0, 0.5, 0.75))
    assert stbd.angle == p.part("flap_stbd", hs.Servo).angle
    assert (stbd.eta_from, stbd.eta_to, stbd.hinge_x_over_c) == pytest.approx((0.5, 1.0, 0.75))
    assert p.part("front_foil", hs.Foil).frame == hs.BODY and p.part("front_strut", hs.Strut).frame == hs.BODY
    assert p.part("rudder", hs.Strut).frame == hs.Frame("aft_yaw")


def test_reference_boat_frames():
    v = hs.reference_boat()
    tree = v.frames
    rake, yaw = hs.Frame("aft_rake"), hs.Frame("aft_yaw")
    assert tree.frames() == (hs.BODY, rake, yaw) and tree.parent(rake) == hs.BODY
    assert tree.joint_signal(rake) == v.part("rake", hs.Servo).angle and tree.joint_signal(yaw) == v.part("yaw", hs.Servo).angle
    pose = tree.pose(yaw)
    assert pose.position_m == pytest.approx([-0.83, 0.0, 0.0])
    assert pose.rotation == pytest.approx(np.eye(3))
    # Rake about +y by the right-hand rule: +x of aft_rake goes to -z of the body (nose up).
    turned = tree.pose(rake, {v.part("rake", hs.Servo).angle: math.pi / 2})
    assert turned.rotation @ np.array([1.0, 0.0, 0.0]) == pytest.approx([0.0, 0.0, -1.0])
    # Yaw about +z of aft_rake: +x of aft_yaw goes to +y.
    turned = tree.pose(yaw, {v.part("rake", hs.Servo).angle: 0.0, v.part("yaw", hs.Servo).angle: math.pi / 2})
    assert turned.rotation @ np.array([1.0, 0.0, 0.0]) == pytest.approx([0.0, 1.0, 0.0])


def test_example_prints_parts_controls_and_tree(capsys: pytest.CaptureFixture[str]):
    reference_boat.main()
    out = capsys.readouterr().out
    assert "craft: reference" in out and "parts (10):" in out and "controls (5):" in out
    assert "aft_rake: revolute" in out and "aft_yaw: revolute" in out
    assert "solve, mesh id " in out and "dt_s 0.005" in out and "front_foil   4          16" in out
