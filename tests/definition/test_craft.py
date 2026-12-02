# tests/definition/test_craft.py
import copy
import json
import pickle
from pathlib import Path

import numpy as np
import pytest
from helpers import BODY_PART, FLAP, SEC, flap, small

import hydrosandbox as hs
from hydrosandbox.errors import DuplicateName, InvalidDefinition, UnknownKeys
from hydrosandbox.handles import Frame

ROOT = Path(__file__).resolve().parents[2]


def test_craft_lists_its_handles_and_resolves_text():
    v = small()
    assert v.part_names() == ("foil",)
    assert v.controls() == (FLAP.command,) and FLAP.angle in v.signals()
    assert v.resolve("flap_cmd") == FLAP.command and v.resolve("flap.angle") == FLAP.angle
    assert v.resolve("height") == hs.flight.height
    with pytest.raises(UnknownKeys, match=r"flap_cdm; did you mean flap_cmd\?"):
        v.resolve("flap_cdm")


def test_a_part_is_on_a_joint_a_mount_or_the_body_only():
    with pytest.raises(InvalidDefinition, match="on is Frame, give hs.Joint, hs.Mount or None") as caught:
        hs.Foil("foil", sections=SEC, on=Frame("nowhere"))  # type: ignore[arg-type]
    assert "test_craft.py" in str(caught.value)   # the foil was declared here

def test_duplicate_names_and_a_missing_body():
    twin = hs.PointMass("foil", 1.0, (0.0, 0.0, 0.0))
    with pytest.raises(DuplicateName, match="2 parts claim the part name 'foil'"):
        hs.Craft("v", [hs.Foil("foil", sections=SEC), twin], body=BODY_PART)
    with pytest.raises(TypeError, match="body"):
        hs.Craft("v", [hs.Foil("foil", sections=SEC)])  # type: ignore[call-arg]
    with pytest.raises(InvalidDefinition, match="body is NoneType, give Body"):
        hs.Craft("v", [hs.Foil("foil", sections=SEC)], body=None)  # type: ignore[arg-type]
    with pytest.raises(InvalidDefinition, match="parts is dict, give a list or a tuple"):
        hs.Craft("v", {"foil": hs.Foil("foil", sections=SEC)}, body=BODY_PART)  # type: ignore[arg-type]

def test_overlapping_flaps_are_refused():
    a = flap("a", eta=(0.0, 0.6))
    b = flap("b", eta=(0.5, 1.0))
    with pytest.raises(InvalidDefinition, match="overlap"):
        small(foil=hs.Foil("foil", sections=SEC, flaps=(a, b)))


# Tests added after the brief: the behaviours that the brief mandates and its tests do not cover.

def driven(prop=None, strut_on=None):
    """A strut and a propeller with the actuator `motor` (time constant 0.1 s)."""
    prop = prop or hs.Propeller("prop", (-0.5, 0.0, 0.6), 0.2, limits_revps=(0.0, 50.0))
    strut = hs.Strut("strut", sections=SEC, on=strut_on)
    return hs.Craft("driven", [prop, strut], body=BODY_PART,
                    actuators=[hs.FirstOrder("motor", prop, 0.1)])


def test_craft_reads_its_parts():
    v = driven()
    prop = v.part("prop", hs.Propeller)
    assert v.name == "driven" and prop.name == "prop"
    assert v.controls() == (prop.command,) and str(prop.command) == "prop_cmd"
    assert v.signals() == (prop.speed,) and v.things() == (prop,)
    assert v.body is BODY_PART and v.lifting_parts() == (v.part("strut"),)
    assert v.actuators[0].name == "motor" and v.actuators[0].drives == (prop,)
    assert v.resolve("prop.speed") == prop.speed and v.resolve("prop_cmd") == prop.command
    with pytest.raises(UnknownKeys, match=r"prp; did you mean prop\?") as caught:
        v.part("prp")
    assert caught.value.data["unknown"] == ["prp"]
    assert small().lifting_parts() == (small().part("foil"),)


def test_resolve_gives_the_nearest_name_over_controls_signals_and_flight():
    v = small()
    with pytest.raises(UnknownKeys, match=r"heigth; did you mean height\?") as caught:
        v.resolve("heigth")
    assert caught.value.data["unknown"] == ["heigth"] and caught.value.data["nearest"] == "height"
    with pytest.raises(UnknownKeys, match=r"flap\.angel; did you mean flap\.angle\?"):
        v.resolve("flap.angel")
    with pytest.raises(UnknownKeys) as caught:
        v.resolve("zzz")
    assert "did you mean" not in str(caught.value) and caught.value.data["nearest"] is None


def test_a_thing_by_its_name_and_its_kind():
    v = hs.reference_boat()
    assert isinstance(v.thing("rake", hs.Joint), hs.Joint) and v.thing("rake", hs.Joint) is v.things()[2]
    assert v.thing("flap_port", hs.Flap) is v.part("front_foil", hs.Foil).flaps[0]
    assert v.thing("prop", hs.Propeller) is v.part("prop")
    with pytest.raises(InvalidDefinition, match="thing 'rake' is a Joint, not a Flap"):
        v.thing("rake", hs.Flap)
    with pytest.raises(UnknownKeys, match=r"has no thing rak; did you mean rake\?"):
        v.thing("rak")


def test_flaps_of_one_foil_share_one_hinge_and_may_touch():
    a = flap("a", eta=(0.0, 0.5))
    b = flap("b", eta=(0.5, 1.0))
    craft = small(foil=hs.Foil("foil", sections=SEC, flaps=(b, a)))
    assert craft.part("foil", hs.Foil).flaps == (b, a)
    c = flap("c", hinge=0.7, eta=(0.5, 1.0))
    with pytest.raises(InvalidDefinition, match="one hinge_x_over_c") as caught:
        small(foil=hs.Foil("foil", sections=SEC, flaps=(a, c)))
    assert caught.value.data["hinges"] == [0.75, 0.7]
    d = flap("d", eta=(0.2, 0.3))
    with pytest.raises(InvalidDefinition, match="overlap") as caught:
        small(foil=hs.Foil("foil", sections=SEC, flaps=(b, a, d)))
    assert "test_craft.py" in caught.value.message


def test_craft_refuses_a_bad_name_a_bad_part_bad_actuators_and_a_body_in_the_parts():
    foil = hs.Foil("foil", sections=SEC)
    with pytest.raises(InvalidDefinition, match="must not be empty"):
        hs.Craft("", [foil], body=BODY_PART)
    with pytest.raises(InvalidDefinition, match=r"parts\[0\] is Section, give a part"):
        hs.Craft("v", [SEC[0]], body=BODY_PART)  # type: ignore[list-item]
    with pytest.raises(InvalidDefinition, match="actuators is dict, give a list or a tuple"):
        hs.Craft("v", [foil], body=BODY_PART, actuators={})  # type: ignore[arg-type]
    with pytest.raises(InvalidDefinition, match=r"actuators\[0\] is Foil, give hs.FirstOrder"):
        hs.Craft("v", [foil], body=BODY_PART, actuators=[foil])  # type: ignore[list-item]
    other = hs.Body(mass_kg=1.0, cg_m=(0.0, 0.0, 0.0),
                    inertia_cg_kgm2=((1.0, 0.0, 0.0), (0.0, 1.0, 0.0), (0.0, 0.0, 1.0)))
    with pytest.raises(InvalidDefinition, match=r"parts\[1\] is the body; the body is not a part"):
        hs.Craft("v", [foil, other], body=BODY_PART)  # type: ignore[list-item]


def test_duplicate_names_error_carries_the_places_and_sites():
    twin = hs.PointMass("foil", 1.0, (0.0, 0.0, 0.0))
    foil = hs.Foil("foil", sections=SEC)
    with pytest.raises(DuplicateName) as caught:
        hs.Craft("v", [foil, twin], body=BODY_PART)
    assert caught.value.data["names"] == {"foil": [0, 1]}
    assert caught.value.data["sites"] == {"foil": [foil.declared_at, twin.declared_at]}


# Task 4 of stage 2: the list of parts asked by name, the body, the axes.


def test_a_part_by_its_name_and_its_kind():
    v = hs.reference_boat()
    foil = v.part("front_foil", hs.Foil)
    assert isinstance(foil, hs.Foil) and foil is v.part("front_foil") and foil is v.parts[0]
    assert v.part("prop", hs.Propeller) is v.parts[4]
    with pytest.raises(InvalidDefinition, match="part 'rudder' is a Strut, not a Foil") as caught:
        v.part("rudder", hs.Foil)
    assert caught.value.data["kind"] == "Strut" and caught.value.data["expected"] == "Foil"
    # A kind that is not a class of a part (a union, a text) is refused with the part kinds.
    with pytest.raises(InvalidDefinition, match="kind=.* is not a class of a part; give one of hs.Foil"):
        v.part("rudder", hs.LiftingPart)  # type: ignore[arg-type]
    with pytest.raises(InvalidDefinition, match="kind='Foil' is not a class of a part"):
        v.part("front_foil", "Foil")  # type: ignore[arg-type]


def test_a_name_that_is_not_a_part_lists_the_nearest_names():
    v = hs.reference_boat()
    with pytest.raises(UnknownKeys,
                       match=r"front_fol; did you mean front_foil or front_strut\?") as caught:
        v.part("front_fol")
    assert caught.value.data["close"] == ["front_foil", "front_strut"]
    assert caught.value.data["nearest"] == "front_foil"
    assert caught.value.data["known"] == list(v.part_names())
    with pytest.raises(UnknownKeys, match="has no part body"):
        v.part("body")  # the body is not a part


def test_the_parts_keep_the_order_of_the_list():
    v = hs.reference_boat()
    assert v.part_names() == ("front_foil", "front_strut", "elevator", "rudder", "prop")
    assert isinstance(v.parts, tuple)
    assert [str(c) for c in v.controls()] == ["flap_port_cmd", "flap_stbd_cmd", "rake_cmd",
                                              "yaw_cmd", "prop_cmd"]
    # The commands follow the list of the actuators, not the parts (ruling T9).
    again = hs.Craft("again", tuple(reversed(v.parts)), body=v.body, actuators=v.actuators)
    assert again.part_names() == tuple(reversed(v.part_names()))
    assert again.controls() == v.controls()
    # With no actuator, the commands follow the walk of the parts.
    free = hs.Craft("free", tuple(reversed(v.parts)), body=v.body)
    assert [str(c) for c in free.controls()] == ["prop_cmd", "rake_cmd", "yaw_cmd",
                                                 "flap_port_cmd", "flap_stbd_cmd"]


def test_no_part_has_the_name_of_the_body():
    with pytest.raises(DuplicateName, match="'body' is the name of the body"):
        hs.Craft("v", [hs.Foil("body", sections=SEC)], body=BODY_PART)


def test_a_body_from_radii_is_the_inertia_mass_r_r_bit_for_bit():
    # The MiniPOC numbers (`vessels/minipoc/define.py`): the inertia was `MASS_KG * r * r`.
    mass, radii = 71.1, (0.338 * 1.08, 0.195 * 2.0, 0.191 * 2.0)
    body = hs.Body(mass, (0.0, 0.0, 0.0), gyradius_m=radii)
    inertia = tuple(mass * r * r for r in radii)
    expected = ((inertia[0], 0.0, 0.0), (0.0, inertia[1], 0.0), (0.0, 0.0, inertia[2]))
    assert np.array(body.inertia_cg_kgm2).tobytes() == np.array(expected).tobytes()
    assert body == hs.Body(mass, (0.0, 0.0, 0.0), inertia_cg_kgm2=expected)
    assert hs.identity(hs.to_document(body)) == hs.identity(hs.to_document(
        hs.Body(mass, (0.0, 0.0, 0.0), inertia_cg_kgm2=expected)))
    # The saved MiniPOC holds these numbers: its body did not move by a bit.
    saved = json.loads((ROOT / "vessels" / "minipoc" / "project" / "craft.json").read_text())
    assert saved["body"]["inertia_cg_kgm2"] == [list(row) for row in expected]
    assert saved["body"]["mass_kg"] == mass


def test_a_body_takes_exactly_one_form_of_the_inertia():
    with pytest.raises(InvalidDefinition, match="exactly one of gyradius_m and inertia_cg_kgm2 "
                                                r"\(both given\)"):
        hs.Body(1.0, (0.0, 0.0, 0.0), gyradius_m=(1.0, 1.0, 1.0),
                inertia_cg_kgm2=((1.0, 0.0, 0.0), (0.0, 1.0, 0.0), (0.0, 0.0, 1.0)))
    with pytest.raises(InvalidDefinition, match=r"\(none given\)"):
        hs.Body(1.0, (0.0, 0.0, 0.0))
    with pytest.raises(InvalidDefinition, match="gyradius_m"):
        hs.Body(1.0, (0.0, 0.0, 0.0), gyradius_m=(1.0, -1.0, 1.0))
    with pytest.raises(InvalidDefinition, match="not symmetric"):
        hs.Body(1.0, (0.0, 0.0, 0.0), inertia_cg_kgm2=((1.0, 2.0, 0.0), (0.0, 1.0, 0.0),
                                                       (0.0, 0.0, 1.0)))
    with pytest.raises(InvalidDefinition, match="not positive definite"):
        hs.Body(1.0, (0.0, 0.0, 0.0), inertia_cg_kgm2=((1.0, 0.0, 0.0), (0.0, -1.0, 0.0),
                                                       (0.0, 0.0, 1.0)))
    body = hs.Body(1.0, (0.0, 0.0, 0.0), gyradius_m=(1.0, 2.0, 3.0))
    assert "test_craft.py" in body.declared_at


def test_body_axes_give_the_craft_back_with_no_copy_of_a_part():
    v = hs.reference_boat()
    again = hs.Craft("again", v.parts, body=v.body, axes=hs.Axes.BODY, actuators=v.actuators)
    assert again.axes == hs.Axes.BODY == ("+x", "+y", "+z")
    assert all(a is b for a, b in zip(again.parts, v.parts, strict=True))
    assert again.body is v.body
    assert again.id == hs.Craft("again", list(v.parts), body=v.body, actuators=v.actuators).id
    # A craft made again from the same name, parts, body and actuators has the same id.
    assert hs.Craft(v.name, v.parts, body=v.body, actuators=v.actuators).id == v.id


def test_other_axes_wait_for_a_later_task():
    foil = hs.Foil("foil", sections=SEC)
    with pytest.raises(InvalidDefinition, match="body axes only.*later task"):
        hs.Craft("v", [foil], body=BODY_PART, axes=hs.Axes("-x", "+y", "-z"))
    with pytest.raises(InvalidDefinition, match="axes is tuple, give hs.Axes"):
        hs.Craft("v", [foil], body=BODY_PART, axes=("+x", "+y", "+z"))  # type: ignore[arg-type]


def test_axes_are_three_signed_words_of_a_rotation():
    axes = hs.Axes("-x", "+y", "-z")
    assert axes == ("-x", "+y", "-z") and axes.forward == "-x" and axes.down == "-z"
    assert hs.Axes.BODY.starboard == "+y" and isinstance(hs.Axes.BODY, hs.Axes)
    with pytest.raises(InvalidDefinition, match="reflection") as caught:
        hs.Axes("+x", "+y", "-z")
    assert "test_craft.py" in str(caught.value)
    with pytest.raises(InvalidDefinition, match="two times"):
        hs.Axes("+x", "+x", "+z")
    with pytest.raises(InvalidDefinition, match="not one of"):
        hs.Axes("x", "+y", "+z")
    # No way past the check: the axes are not a named tuple (no `_make`, no `_replace`), and a
    # copy or a pickle calls the constructor with the three words.
    assert not hasattr(hs.Axes.BODY, "_replace") and not hasattr(hs.Axes, "_make")
    turned = hs.Axes("-x", "-y", "+z")
    assert copy.copy(turned) == turned and pickle.loads(pickle.dumps(turned)) == turned
    assert type(pickle.loads(pickle.dumps(turned))) is hs.Axes
    assert repr(turned) == "Axes(forward='-x', starboard='-y', down='+z')"
    # A wrench keeps its axes as `hs.Axes`.
    wrench = hs.Wrench((1.0, 0.0, 0.0), (0.0, 0.0, 0.0), (0.0, 0.0, 0.0))
    assert isinstance(wrench.axes, hs.Axes) and wrench.axes == hs.Axes.BODY
    assert isinstance(wrench.in_axes(("-x", "+y", "-z")).axes, hs.Axes)


def test_the_craft_document_has_the_parts_in_order_and_the_body_apart():
    v = hs.reference_boat()
    doc = hs.to_document(v)
    assert doc["type"] == "Craft" and doc["axes"] == ["+x", "+y", "+z"]
    assert doc["body"]["type"] == "Body" and "fields" not in doc and "frames" not in doc
    assert [a["name"] for a in doc["actuators"]] == ["flap_port", "flap_stbd", "rake", "yaw", "prop"]
    assert [part["name"] for part in doc["parts"]] == list(v.part_names())
    back = hs.from_document(doc)
    assert isinstance(back, hs.Craft) and back.id == v.id and hs.compare(v, back) == []
    # `axes` is required: a craft document with no axes is refused.
    del doc["axes"]
    with pytest.raises(hs.MissingKeys, match="axes"):
        hs.from_document(doc)
    assert back.part_names() == v.part_names() and back.body == v.body


def test_a_craft_document_of_the_old_form_is_refused():
    old = {"type": "Vessel", "format": 1, "name": "v", "fields": ["body"],
           "parts": [hs.to_document(BODY_PART)], "frames": {"type": "FrameTree", "joints": []}}
    with pytest.raises(InvalidDefinition, match="Vessel document is of the old form"):
        hs.from_document(old)
