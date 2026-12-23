"""`Craft.without_actuators`: a craft with fewer actuators, and nothing else changed."""

import pytest
from built_crafts import typed_project

import hydrosandbox as hs
from hydrosandbox.definition.craft import axes_given

SIX = ("flap_port", "flap_stbd", "rake_port", "rake_stbd", "yaw_port", "yaw_stbd")


def test_without_actuators():
    craft = hs.load("vessels/minipoc/minipoc.py").craft
    less = craft.without_actuators(*SIX)
    kept = [a for a in craft.actuators if a.name not in SIX]
    assert list(less.actuators) == kept and len(kept) == len(craft.actuators) - 6 > 0
    assert set(less.controls()) == set(craft.controls())
    assert less.name == craft.name and less.body == craft.body and less.parts == craft.parts
    assert less.axes == craft.axes and axes_given(less) == axes_given(craft)
    assert less.references == craft.references and less.display == craft.display
    assert less.declared_at == craft.declared_at
    assert craft.hulls and less.hulls == craft.hulls
    before, after = craft.ids, less.ids
    for layer in ("shape", "mass", "propulsion", "sensors", "hull", "references"):
        assert getattr(after, layer) == getattr(before, layer), layer
    # The actuators and what they drive are a part of the mechanism (design 3 of the hydraulics).
    assert after.mechanism != before.mechanism and after.actuation != before.actuation


def test_without_actuators_keeps_the_display_meshes():
    craft = hs.load("vessels/sifly/sifly.py").craft
    assert craft.display
    name = craft.actuators[0].drives[0].name
    others = [t.name for t in craft.actuators[0].drives]
    assert craft.without_actuators(name, *others[1:]).display == craft.display


@pytest.mark.parametrize(("names", "match"), [
    ((), "at least one"),
    (("nothing",), "'nothing'"),
    (("flap_port", "imu"), "'imu'"),
])
def test_without_actuators_refuses_a_name_with_no_actuator(names, match):
    craft = typed_project("minipoc").craft
    with pytest.raises(hs.InvalidDefinition, match=match) as caught:
        craft.without_actuators(*names)
    assert caught.value.data["field"] == "actuators"


def test_without_actuators_refuses_a_thing_that_has_none_now():
    craft = typed_project("minipoc").craft.without_actuators("flap_port")
    with pytest.raises(hs.InvalidDefinition, match="'flap_port'"):
        craft.without_actuators("flap_port")


def test_without_actuators_refuses_to_split_an_actuator():
    craft = typed_project("minipoc").craft
    flaps = [craft.thing(n, hs.Flap) for n in ("flap_port", "flap_stbd")]
    both = hs.Craft("one_drive", craft.parts, body=craft.body, axes=craft.axes,
                    actuators=[hs.FirstOrder("flaps", flaps, 0.05)])
    with pytest.raises(hs.InvalidDefinition, match="'flaps'.*flap_stbd"):
        both.without_actuators("flap_port")
    less = both.without_actuators("flap_port", "flap_stbd")
    assert less.actuators == ()
    assert {str(f.command) for f in flaps} <= {str(c) for c in less.controls()}
