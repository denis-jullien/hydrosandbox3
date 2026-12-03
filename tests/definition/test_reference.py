# tests/definition/test_reference.py
import math

import numpy as np
import pytest

import hydrosandbox as hs
from examples import reference_boat
from hydrosandbox.definition.craft import frame_tree_of
from hydrosandbox.definition.parts import flap_range, frame_of
from hydrosandbox.handles import BODY, Frame


def test_reference_boat():
    v = hs.reference_boat()
    assert v.name == "reference" and v.body.mass_kg == 70.0
    assert {str(c) for c in v.controls()} == {"flap_port_cmd", "flap_stbd_cmd", "rake_cmd", "yaw_cmd", "prop_cmd"}
    assert [part.name for part in v.lifting_parts()] == ["front_foil", "front_strut", "elevator", "rudder"]
    assert frame_of(v.part("elevator", hs.Foil)) == Frame("yaw") and frame_tree_of(v).parent(Frame("yaw")) == Frame("rake")
    assert v.part("front_foil", hs.Foil).flaps[0] is v.thing("flap_port", hs.Flap) and flap_range(v.part("front_foil", hs.Foil), v.part("front_foil", hs.Foil).flaps[0])[1] == 0.5


# Tests added after the brief's test: each value of the brief's table.

def les(part: hs.Foil | hs.Strut) -> list[tuple[float, float, float]]:
    return [section.le_m for section in part.sections]


def test_reference_boat_body_and_actuators():
    p = hs.reference_boat()
    assert p.body.cg_m == (0.0, 0.0, 0.0)
    assert p.body.inertia_cg_kgm2 == ((20.0, 0.0, 0.0), (0.0, 35.0, 0.0), (0.0, 0.0, 35.0))
    actuators = {actuator.name: actuator for actuator in p.actuators}
    assert list(actuators) == ["flap_port", "flap_stbd", "rake", "yaw", "prop"]
    for name, limit in (("flap_port", 0.35), ("flap_stbd", 0.35), ("rake", 0.26), ("yaw", 0.35)):
        assert actuators[name].time_constant_s == pytest.approx(0.05)
        assert actuators[name].drives == (p.thing(name),) and actuators[name].limits is None
        assert p.thing(name).limits_rad == pytest.approx((-limit, limit))  # type: ignore[union-attr]
    prop = p.part("prop", hs.Propeller)
    assert actuators["prop"].time_constant_s == pytest.approx(0.1) and actuators["prop"].drives == (prop,)
    assert prop.limits_revps == pytest.approx((0.0, 100.0))
    assert str(prop.speed) == "prop.speed" and prop.diameter_m == pytest.approx(0.1)
    assert prop.position_m == pytest.approx((0.0, 0.0, 0.0)) and prop.on is None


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
    front = p.part("front_foil", hs.Foil)
    assert (*flap_range(front, port), port.hinge_x_over_c) == pytest.approx((0.0, 0.5, 0.75))
    assert stbd.angle == p.thing("flap_stbd", hs.Flap).angle
    assert (*flap_range(front, stbd), stbd.hinge_x_over_c) == pytest.approx((0.5, 1.0, 0.75))
    assert frame_of(p.part("front_foil", hs.Foil)) == BODY and frame_of(p.part("front_strut", hs.Strut)) == BODY
    assert p.part("rudder", hs.Strut).on is p.thing("yaw", hs.Joint) and frame_of(p.part("rudder", hs.Strut)) == Frame("yaw")


def test_reference_boat_frames():
    v = hs.reference_boat()
    tree = frame_tree_of(v)
    rake, yaw = Frame("rake"), Frame("yaw")
    assert tree.frames() == (BODY, rake, yaw) and tree.parent(rake) == BODY
    # Both joints are at (-0.83, 0, 0) in the axes of the craft: yaw is at (0, 0, 0) in rake.
    assert v.thing("yaw", hs.Joint).at_m == (-0.83, 0.0, 0.0) and tree.joint(yaw).at_m == (0.0, 0.0, 0.0)  # type: ignore[union-attr]
    assert tree.joint_signal(rake) == v.thing("rake", hs.Joint).angle and tree.joint_signal(yaw) == v.thing("yaw", hs.Joint).angle
    pose = tree.pose(yaw)
    assert pose.position_m == pytest.approx([-0.83, 0.0, 0.0])
    assert pose.rotation == pytest.approx(np.eye(3))
    # Rake about +y by the right-hand rule: +x of rake goes to -z of the body (nose up).
    turned = tree.pose(rake, {v.thing("rake", hs.Joint).angle: math.pi / 2})
    assert turned.rotation @ np.array([1.0, 0.0, 0.0]) == pytest.approx([0.0, 0.0, -1.0])
    # Yaw about +z of rake: +x of yaw goes to +y.
    turned = tree.pose(yaw, {v.thing("rake", hs.Joint).angle: 0.0, v.thing("yaw", hs.Joint).angle: math.pi / 2})
    assert turned.rotation @ np.array([1.0, 0.0, 0.0]) == pytest.approx([0.0, 1.0, 0.0])


def test_example_prints_parts_controls_and_tree(capsys: pytest.CaptureFixture[str]):
    reference_boat.main()
    out = capsys.readouterr().out
    assert "craft: reference" in out and "parts (5):" in out and "controls (5):" in out
    assert "rake: joint at (-0.83, 0, 0) m" in out and "yaw: joint at (-0.83, 0, 0) m" in out
    assert "solve, mesh id " in out and "dt_s 0.005" in out and "front_foil   4          16" in out
