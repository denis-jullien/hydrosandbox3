# tests/definition/test_craft.py
import json
from pathlib import Path

import numpy as np
import pytest
from helpers import BODY_PART, SEC, SERVO, small

import hydrosandbox as hs
from hydrosandbox.errors import DuplicateName, InvalidDefinition, UnknownKeys

ROOT = Path(__file__).resolve().parents[2]


def test_craft_lists_its_handles_and_resolves_text():
    v = small()
    assert v.part_names() == ("foil", "flap")
    assert v.controls() == (SERVO.command,) and SERVO.angle in v.signals()
    assert v.resolve("flap_cmd") == SERVO.command and v.resolve("flap.angle") == SERVO.angle
    assert v.resolve("height") == hs.flight.height
    with pytest.raises(UnknownKeys, match=r"flap_cdm; did you mean flap_cmd\?"):
        v.resolve("flap_cdm")
    assert v.frames.frozen

def test_all_wiring_faults_come_in_one_error():
    other = hs.Servo("ghost", time_constant_s=0.05, limits_rad=(-0.1, 0.1))
    foil = hs.Foil("foil", sections=SEC, flaps=(hs.Flap(other.angle, hinge_x_over_c=0.75),),
                   frame=hs.Frame("nowhere"))
    with pytest.raises(UnknownKeys) as caught:
        small(foil=foil)
    text = str(caught.value)
    assert "ghost.angle" in text and "nowhere" in text and "test_craft.py" in text   # the foil was declared here
    assert len(caught.value.data["unknown"]) == 2      # type: ignore[arg-type]

def test_duplicate_names_and_a_missing_body():
    twin = hs.Servo("foil", time_constant_s=0.05, limits_rad=(-0.1, 0.1))
    with pytest.raises(DuplicateName, match="2 parts claim the part name 'foil'"):
        hs.Craft("v", [hs.Foil("foil", sections=SEC), twin], body=BODY_PART)
    with pytest.raises(TypeError, match="body"):
        hs.Craft("v", [hs.Foil("foil", sections=SEC)])  # type: ignore[call-arg]
    with pytest.raises(InvalidDefinition, match="body is NoneType, give Body"):
        hs.Craft("v", [hs.Foil("foil", sections=SEC)], body=None)  # type: ignore[arg-type]
    with pytest.raises(InvalidDefinition, match="parts is dict, give a list or a tuple"):
        hs.Craft("v", {"foil": hs.Foil("foil", sections=SEC)}, body=BODY_PART)  # type: ignore[arg-type]

def test_overlapping_flaps_are_refused():
    a = hs.Flap(SERVO.angle, hinge_x_over_c=0.75, eta_from=0.0, eta_to=0.6)
    b = hs.Flap(SERVO.angle, hinge_x_over_c=0.75, eta_from=0.5, eta_to=1.0)
    with pytest.raises(InvalidDefinition, match="overlap"):
        small(foil=hs.Foil("foil", sections=SEC, flaps=(a, b)))


# Tests added after the brief: the behaviours that the brief mandates and its tests do not cover.

MOTOR = hs.Shaft("motor", time_constant_s=0.1, limits_revps=(0.0, 50.0))


def driven(prop=None, frames=None, strut_frame=hs.BODY):
    prop = prop or hs.Propeller("prop", MOTOR.speed, diameter_m=0.2, position_m=(-0.5, 0.0, 0.6))
    strut = hs.Strut("strut", sections=SEC, frame=strut_frame)
    return hs.Craft("driven", [SERVO, MOTOR, prop, strut], body=BODY_PART, frames=frames)


def test_craft_reads_its_parts():
    v = driven()
    assert v.name == "driven" and v.part("prop").name == "prop"
    assert v.controls() == (SERVO.command, MOTOR.command)
    assert v.signals() == (SERVO.angle, SERVO.rate, MOTOR.speed)
    assert v.body is BODY_PART and v.lifting_parts() == (v.part("strut"),)
    assert v.part("motor") is MOTOR
    assert v.resolve("motor.speed") == MOTOR.speed and v.resolve("motor_cmd") == MOTOR.command
    with pytest.raises(UnknownKeys, match=r"motr; did you mean motor\?") as caught:
        v.part("motr")
    assert caught.value.data["unknown"] == ["motr"]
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


def test_wiring_faults_of_a_propeller_a_joint_and_a_frame_in_one_error():
    ghost = hs.Servo("rudder_rake", time_constant_s=0.05, limits_rad=(-0.1, 0.1))
    tree = hs.FrameTree()
    tree.revolute("aft", at_m=(-0.8, 0.0, 0.0), axis=(0.0, 1.0, 0.0), angle=ghost.angle)
    joint_site = tree.declared_at(hs.Frame("aft"))
    prop = hs.Propeller("prop", hs.Shaft("motr", time_constant_s=0.1,
                                         limits_revps=(0.0, 50.0)).speed,
                        diameter_m=0.2, position_m=(-0.5, 0.0, 0.6))
    with pytest.raises(UnknownKeys) as caught:
        driven(prop=prop, frames=tree, strut_frame=hs.Frame("aftt"))
    error = caught.value
    assert f"motr.speed; did you mean motor.speed? (declared at {prop.declared_at})" in error.message
    assert "aftt; did you mean aft? (declared at " in error.message
    assert f"rudder_rake.angle (declared at {joint_site})" in error.message
    assert error.data["unknown"] == ["motr.speed", "aftt", "rudder_rake.angle"]
    assert error.data["nearest"] == ["motor.speed", "aft", None]
    assert error.data["sites"] == [prop.declared_at, error.data["sites"][1], joint_site]  # type: ignore[index]
    assert "test_craft.py" in error.data["sites"][1]  # type: ignore[index]
    assert not tree.frozen        # a refused craft does not freeze the tree


def test_a_given_frame_tree_is_kept_and_frozen():
    tree = hs.FrameTree()
    tree.revolute("aft", at_m=(-0.8, 0.0, 0.0), axis=(0.0, 1.0, 0.0), angle=SERVO.angle)
    v = driven(frames=tree, strut_frame=hs.Frame("aft"))
    assert v.frames is tree and tree.frozen
    with pytest.raises(InvalidDefinition, match="frozen"):
        tree.fixed("late", at_m=(0.0, 0.0, 0.0))


def test_flaps_of_one_foil_share_one_hinge_and_may_touch():
    a = hs.Flap(SERVO.angle, hinge_x_over_c=0.75, eta_from=0.0, eta_to=0.5)
    b = hs.Flap(SERVO.angle, hinge_x_over_c=0.75, eta_from=0.5, eta_to=1.0)
    craft = small(foil=hs.Foil("foil", sections=SEC, flaps=(b, a)))
    assert craft.part("foil", hs.Foil).flaps == (b, a)
    c = hs.Flap(SERVO.angle, hinge_x_over_c=0.7, eta_from=0.5, eta_to=1.0)
    with pytest.raises(InvalidDefinition, match="one hinge_x_over_c") as caught:
        small(foil=hs.Foil("foil", sections=SEC, flaps=(a, c)))
    assert caught.value.data["hinges"] == [0.75, 0.7]
    d = hs.Flap(SERVO.angle, hinge_x_over_c=0.75, eta_from=0.2, eta_to=0.3)
    with pytest.raises(InvalidDefinition, match="overlap") as caught:
        small(foil=hs.Foil("foil", sections=SEC, flaps=(b, a, d)))
    assert "test_craft.py" in caught.value.message


def test_craft_refuses_a_bad_name_a_bad_part_a_bad_tree_and_a_body_in_the_parts():
    with pytest.raises(InvalidDefinition, match="must not be empty"):
        hs.Craft("", [hs.Foil("foil", sections=SEC), SERVO], body=BODY_PART)
    with pytest.raises(InvalidDefinition, match=r"parts\[0\] is Section, give a part"):
        hs.Craft("v", [SEC[0]], body=BODY_PART)  # type: ignore[list-item]
    with pytest.raises(InvalidDefinition, match="frames is dict, give FrameTree"):
        small(frames={})
    other = hs.Body(mass_kg=1.0, cg_m=(0.0, 0.0, 0.0),
                    inertia_cg_kgm2=((1.0, 0.0, 0.0), (0.0, 1.0, 0.0), (0.0, 0.0, 1.0)))
    with pytest.raises(InvalidDefinition, match=r"parts\[1\] is the body; the body is not a part"):
        hs.Craft("v", [SERVO, other], body=BODY_PART)  # type: ignore[list-item]


def test_duplicate_names_error_carries_the_places_and_sites():
    twin = hs.Servo("foil", time_constant_s=0.05, limits_rad=(-0.1, 0.1))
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
    assert v.part("motor", hs.Shaft) is v.part("motor")
    with pytest.raises(InvalidDefinition, match="part 'rudder' is a Strut, not a Foil") as caught:
        v.part("rudder", hs.Foil)
    assert caught.value.data["kind"] == "Strut" and caught.value.data["expected"] == "Foil"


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
    assert v.part_names() == ("front_foil", "front_strut", "elevator", "rudder", "flap_port",
                              "flap_stbd", "rake", "yaw", "motor", "prop")
    assert isinstance(v.parts, tuple)
    assert [str(c) for c in v.controls()] == ["flap_port_cmd", "flap_stbd_cmd", "rake_cmd",
                                              "yaw_cmd", "motor_cmd"]
    again = hs.Craft("again", tuple(reversed(v.parts)), body=v.body, frames=v.frames)
    assert again.part_names() == tuple(reversed(v.part_names()))
    assert [str(c) for c in again.controls()] == ["motor_cmd", "yaw_cmd", "rake_cmd",
                                                  "flap_stbd_cmd", "flap_port_cmd"]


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
    again = hs.Craft("again", v.parts, body=v.body, axes=hs.Axes.BODY, frames=v.frames)
    assert again.axes == hs.Axes.BODY == ("+x", "+y", "+z")
    assert all(a is b for a, b in zip(again.parts, v.parts, strict=True))
    assert again.body is v.body
    assert again.id == hs.Craft("again", list(v.parts), body=v.body, frames=v.frames).id


def test_other_axes_and_actuators_wait_for_a_later_task():
    with pytest.raises(InvalidDefinition, match="body axes only.*later task"):
        hs.Craft("v", [SERVO], body=BODY_PART, axes=hs.Axes("-x", "+y", "-z"))
    with pytest.raises(InvalidDefinition, match="axes is tuple, give hs.Axes"):
        hs.Craft("v", [SERVO], body=BODY_PART, axes=("+x", "+y", "+z"))  # type: ignore[arg-type]
    with pytest.raises(InvalidDefinition, match="give no actuator"):
        hs.Craft("v", [SERVO], body=BODY_PART, actuators=[SERVO])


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
    # A wrench keeps its axes as `hs.Axes`.
    wrench = hs.Wrench((1.0, 0.0, 0.0), (0.0, 0.0, 0.0), (0.0, 0.0, 0.0))
    assert isinstance(wrench.axes, hs.Axes) and wrench.axes == hs.Axes.BODY
    assert isinstance(wrench.in_axes(("-x", "+y", "-z")).axes, hs.Axes)


def test_the_craft_document_has_the_parts_in_order_and_the_body_apart():
    v = hs.reference_boat()
    doc = hs.to_document(v)
    assert doc["type"] == "Craft" and doc["axes"] == ["+x", "+y", "+z"]
    assert doc["body"]["type"] == "Body" and "fields" not in doc
    assert [part["name"] for part in doc["parts"]] == list(v.part_names())
    back = hs.from_document(doc)
    assert isinstance(back, hs.Craft) and back.id == v.id and hs.compare(v, back) == []
    assert back.part_names() == v.part_names() and back.body == v.body


def test_a_craft_document_of_the_old_form_is_refused():
    old = {"type": "Vessel", "format": 1, "name": "v", "fields": ["body"],
           "parts": [hs.to_document(BODY_PART)], "frames": {"type": "FrameTree", "joints": []}}
    with pytest.raises(InvalidDefinition, match="Vessel document is of the old form"):
        hs.from_document(old)
