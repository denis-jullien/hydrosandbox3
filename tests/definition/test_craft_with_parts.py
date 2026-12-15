"""`Craft.with_parts`: a craft with more parts, and nothing else changed."""

import pytest

import hydrosandbox as hs


def test_with_parts_keeps_axes_references_actuators_and_ids_of_the_other_layers():
    craft = hs.load("vessels/minipoc/minipoc.py").craft
    more = craft.with_parts(hs.Vn300("imu", (0.5, 0.0, -0.3)))
    assert more.part_names() == (*craft.part_names(), "imu")
    assert more.name == craft.name and more.body == craft.body
    assert more.axes == craft.axes and more.references == craft.references
    assert [a.name for a in more.actuators] == [a.name for a in craft.actuators]
    assert more.controls() == craft.controls()
    # A sensor part is not a moving thing and has no flow: only the sensors layer changes.
    before, after = craft.ids, more.ids
    assert after.sensors != before.sensors
    for layer in ("shape", "mechanism", "mass", "propulsion", "actuation", "references"):
        assert getattr(after, layer) == getattr(before, layer), layer


def test_with_parts_refuses_a_name_in_use_and_an_empty_call():
    craft = hs.load("vessels/minipoc/minipoc.py").craft
    with pytest.raises(hs.InvalidDefinition):
        craft.with_parts()
    with pytest.raises(hs.InvalidDefinition):
        craft.with_parts(hs.Vn300("radar_port", (0, 0, 0)))
