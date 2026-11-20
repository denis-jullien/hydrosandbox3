# tests/definition/test_vessel.py
from typing import NamedTuple

import pytest
from helpers import BODY_PART, SEC, SERVO, Small, small

import hydrosandbox as hs
from hydrosandbox.errors import DuplicateName, InvalidDefinition, UnknownKeys


def test_vessel_lists_its_handles_and_resolves_text():
    v = small()
    assert v.fields() == ("body", "foil", "flap") and v.part_names() == ("body", "foil", "flap")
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
    assert "ghost.angle" in text and "nowhere" in text and "test_vessel.py" in text   # the foil was declared here
    assert len(caught.value.data["unknown"]) == 2      # type: ignore[arg-type]

def test_duplicate_names_and_missing_body():
    twin = hs.Servo("foil", time_constant_s=0.05, limits_rad=(-0.1, 0.1))
    with pytest.raises(DuplicateName, match="2 parts claim the part name 'foil'"):
        hs.Vessel("v", Small(BODY_PART, hs.Foil("foil", sections=SEC), twin))
    class NoBody(NamedTuple):
        foil: hs.Foil
    with pytest.raises(InvalidDefinition, match="one RigidBody"):
        hs.Vessel("v", NoBody(hs.Foil("foil", sections=SEC)))
    with pytest.raises(TypeError, match="NamedTuple"):
        hs.Vessel("v", (BODY_PART,))     # type: ignore[arg-type]

def test_overlapping_flaps_are_refused():
    a = hs.Flap(SERVO.angle, hinge_x_over_c=0.75, eta_from=0.0, eta_to=0.6)
    b = hs.Flap(SERVO.angle, hinge_x_over_c=0.75, eta_from=0.5, eta_to=1.0)
    with pytest.raises(InvalidDefinition, match="overlap"):
        small(foil=hs.Foil("foil", sections=SEC, flaps=(a, b)))


# Tests added after the brief: the behaviours that the brief mandates and its tests do not cover.

MOTOR = hs.Shaft("motor", time_constant_s=0.1, limits_revps=(0.0, 50.0))


class Driven(NamedTuple):
    body: hs.RigidBody
    flap: hs.Servo
    motor: hs.Shaft
    prop: hs.Propeller
    strut: hs.Strut


def driven(prop=None, frames=None, strut_frame=hs.BODY):
    prop = prop or hs.Propeller("prop", MOTOR.speed, diameter_m=0.2, position_m=(-0.5, 0.0, 0.6))
    strut = hs.Strut("strut", sections=SEC, frame=strut_frame)
    return hs.Vessel("driven", Driven(BODY_PART, SERVO, MOTOR, prop, strut), frames=frames)


def test_vessel_reads_its_parts():
    v = driven()
    assert v.name == "driven" and v.parts.prop.name == "prop"
    assert v.controls() == (SERVO.command, MOTOR.command)
    assert v.signals() == (SERVO.angle, SERVO.rate, MOTOR.speed)
    assert v.rigid_body() is BODY_PART and v.lifting_parts() == (v.parts.strut,)
    assert v.part("motor") is MOTOR
    assert v.resolve("motor.speed") == MOTOR.speed and v.resolve("motor_cmd") == MOTOR.command
    with pytest.raises(UnknownKeys, match=r"motr; did you mean motor\?") as caught:
        v.part("motr")
    assert caught.value.data["unknown"] == ["motr"]
    assert small().lifting_parts() == (small().parts.foil,)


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
    assert "test_vessel.py" in error.data["sites"][1]  # type: ignore[index]
    assert not tree.frozen        # a refused vessel does not freeze the tree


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
    assert small(foil=hs.Foil("foil", sections=SEC, flaps=(b, a))).parts.foil.flaps == (b, a)
    c = hs.Flap(SERVO.angle, hinge_x_over_c=0.7, eta_from=0.5, eta_to=1.0)
    with pytest.raises(InvalidDefinition, match="one hinge_x_over_c") as caught:
        small(foil=hs.Foil("foil", sections=SEC, flaps=(a, c)))
    assert caught.value.data["hinges"] == [0.75, 0.7]
    d = hs.Flap(SERVO.angle, hinge_x_over_c=0.75, eta_from=0.2, eta_to=0.3)
    with pytest.raises(InvalidDefinition, match="overlap") as caught:
        small(foil=hs.Foil("foil", sections=SEC, flaps=(b, a, d)))
    assert "test_vessel.py" in caught.value.message


def test_vessel_refuses_a_bad_name_a_bad_part_a_bad_tree_and_two_bodies():
    with pytest.raises(InvalidDefinition, match="must not be empty"):
        hs.Vessel("", Small(BODY_PART, hs.Foil("foil", sections=SEC), SERVO))

    class WithSection(NamedTuple):
        body: hs.RigidBody
        section: hs.Section

    with pytest.raises(InvalidDefinition, match="field section is Section, give a part"):
        hs.Vessel("v", WithSection(BODY_PART, SEC[0]))
    with pytest.raises(InvalidDefinition, match="frames is dict, give FrameTree"):
        small(frames={})

    class TwoBodies(NamedTuple):
        body: hs.RigidBody
        other: hs.RigidBody

    other = hs.RigidBody("other", mass_kg=1.0, cg_m=(0.0, 0.0, 0.0),
                         inertia_cg_kgm2=((1.0, 0.0, 0.0), (0.0, 1.0, 0.0), (0.0, 0.0, 1.0)))
    with pytest.raises(InvalidDefinition, match="2 RigidBody parts, give one RigidBody"):
        hs.Vessel("v", TwoBodies(BODY_PART, other))


def test_duplicate_names_error_carries_the_fields_and_sites():
    twin = hs.Servo("foil", time_constant_s=0.05, limits_rad=(-0.1, 0.1))
    foil = hs.Foil("foil", sections=SEC)
    with pytest.raises(DuplicateName) as caught:
        hs.Vessel("v", Small(BODY_PART, foil, twin))
    assert caught.value.data["names"] == {"foil": ["foil", "flap"]}
    assert caught.value.data["sites"] == {"foil": [foil.declared_at, twin.declared_at]}
