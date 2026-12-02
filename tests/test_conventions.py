# tests/test_conventions.py
import dataclasses

import pytest

import hydrosandbox as hs


def test_conventions_are_declared_and_frozen():
    c = hs.CONVENTIONS
    assert c.body_axes == "forward-starboard-down"
    assert c.world_axes == "north-east-down"
    assert c.angle_unit == "rad"
    assert c.joint_sign == "right-hand rule about the declared axis"
    assert c.height == "positive up, of the body origin above calm water"
    assert c.wave_elevation == "positive up"
    assert c.quaternion == "scalar first"
    with pytest.raises(dataclasses.FrozenInstanceError):
        c.angle_unit = "deg"  # type: ignore[misc]


def test_the_geometry_conventions_are_declared():
    c = hs.CONVENTIONS
    assert c.part_coordinates == (
        "axes of the craft file at zero joint angles (body axes by default; the craft turns "
        "them to body axes); the frame of a part moves it and does not place it")
    assert c.section_order == (
        "along the span from the first section to the last; section plane holds x and is normal "
        "to the lateral direction m; upper side = chord direction x m")
    assert c.twist == ("in the section plane, right-hand about m through the leading edge; "
                       "positive moves the trailing edge to the lower side")
    assert c.flap_sign == "right-hand about m; positive moves the trailing edge to the lower side"
    assert c.ring_winding == "[i, j] -> [i, j+1] -> [i+1, j+1] -> [i+1, j]: right-hand normal = normals"
    assert c.gamma_sign == ("positive when the leading segment, right-hand in the katz1991 §12.3 "
                            "order, gives lift toward the upper side of a part that moves forward")
    with pytest.raises(dataclasses.FrozenInstanceError):
        c.ring_winding = "other"  # type: ignore[misc]
