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
