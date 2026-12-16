"""The mechanism of a craft (stage 2, Task 5; design 7.2): joints, mounts, named flaps,
propellers and actuators; the command map; the order of the commands and of the frames (ruling
T9); the place of a joint under a parent; the travel in degrees or radians (T7); the clip (T6);
a thing with no actuator; an actuator on several things. Each expected value is written out.
Body axes: +x forward, +y starboard, +z down."""

import math

import pytest
from helpers import BODY_PART, SEC

import hydrosandbox as hs
from hydrosandbox.definition.craft import command_map_of, frame_tree_of, laws_of
from hydrosandbox.definition.parts import frame_of
from hydrosandbox.handles import BODY, Frame
from hydrosandbox.project.document import from_document, identity, to_document
from hydrosandbox.sim.actuators import Command, actuator_step

AF = hs.Airfoil.naca4("0012")
TURN = ((1.0, 0.0, 0.0), (0.0, 0.0, -1.0), (0.0, 1.0, 0.0))
"""The rotation of the mount `fuselage` of the user boat (`tests/helpers.py`)."""


def _strut(name, x, y, on=None):
    return hs.Strut(name, sections=(hs.Section((x, y, 0.0), 0.08, AF),
                                    hs.Section((x, y, 0.4), 0.08, AF)), on=on)


def _flaps():
    return (hs.Flap("flap_a", 0.75, limits_rad=(-0.2, 0.2), eta=(0.0, 0.5)),
            hs.Flap("flap_b", 0.75, limits_rad=(-0.3, 0.3), eta=(0.5, 1.0)))


def _ordered():
    """Two yaw joints, each with a child rake joint at its place; a rudder on each rake joint;
    a foil with two flaps; a pod on a turned mount; a propeller. Actuators on the yaws, the rakes
    and `flap_b`, in the order yaw_s, yaw_p, rake_s, rake_p, flap_b; `flap_a` and the propeller
    have no actuator."""
    yaw_s = hs.Joint("yaw_s", (-0.8, 0.3, 0.0), (0.0, 0.0, 1.0), limits_rad=(-0.35, 0.35))
    yaw_p = hs.Joint("yaw_p", (-0.8, -0.3, 0.0), (0.0, 0.0, -1.0), limits_rad=(-0.35, 0.35))
    rake_s = hs.Joint("rake_s", (-0.8, 0.3, 0.0), (0.0, 1.0, 0.0), limits_rad=(-0.3, 0.3),
                      parent=yaw_s)
    rake_p = hs.Joint("rake_p", (-0.8, -0.3, 0.0), (0.0, 1.0, 0.0), limits_rad=(-0.3, 0.3),
                      parent=yaw_p)
    flap_a, flap_b = _flaps()
    mount = hs.Mount("pod_mount", (0.0, 0.0, 0.5), TURN)
    prop = hs.Propeller("prop", (-0.3, 0.0, 0.3), 0.1, limits_revps=(0.0, 100.0))
    parts = [
        _strut("rudder_s", -0.8, 0.3, on=rake_s),
        _strut("rudder_p", -0.8, -0.3, on=rake_p),
        hs.Foil("foil", sections=SEC, flaps=(flap_a, flap_b)),
        hs.Pod("pod", (0.1, 0.0, 0.5), ((0.0, 0.0), (0.05, 0.02), (0.2, 0.0)), on=mount),
        prop,
    ]
    actuators = [hs.FirstOrder(thing.name, thing, 0.05)
                 for thing in (yaw_s, yaw_p, rake_s, rake_p, flap_b)]
    return hs.Craft("ordered", parts, body=BODY_PART, actuators=actuators)


# Limits in degrees or in radians (ruling T7)


def test_limits_deg_become_radians_with_the_expression_of_the_minipoc():
    """`value * (pi / 180)`: the MiniPOC rake (-4, 10) deg, flap (-7, 15) deg, yaw (-30, 30)
    deg, the values that its saved project holds."""
    rake = hs.Joint("rake", (0.0, 0.0, 0.0), (0.0, 1.0, 0.0), limits_deg=(-4.0, 10.0))
    flap = hs.Flap("flap", 0.7, limits_deg=(-7.0, 15.0))
    yaw = hs.Joint("yaw", (0.0, 0.0, 0.0), (0.0, 0.0, 1.0), limits_deg=(-30.0, 30.0))
    assert rake.limits_rad == (-0.06981317007977318, 0.17453292519943295)
    assert flap.limits_rad == (-0.12217304763960307, 0.2617993877991494)
    assert yaw.limits_rad == (-0.5235987755982988, 0.5235987755982988)


def test_limits_rad_are_kept_as_given():
    joint = hs.Joint("rake", (0.0, 0.0, 0.0), (0.0, 1.0, 0.0), limits_rad=(-0.26, 0.26))
    assert joint.limits_rad == (-0.26, 0.26)
    assert hs.Flap("f", 0.75, limits_rad=(-0.35, 0.35)).limits_rad == (-0.35, 0.35)


@pytest.mark.parametrize("given, words", [
    ({}, "give exactly one of limits_deg and limits_rad (none given)"),
    ({"limits_deg": (-5.0, 5.0), "limits_rad": (-0.1, 0.1)},
     "give exactly one of limits_deg and limits_rad (both given)"),
    ({"limits_deg": (-100.0, 10.0)}, "is more than 1.6 rad in size"),
    ({"limits_rad": (0.2, 0.1)}, "must have low < high"),
])
def test_a_travel_must_be_given_one_time_in_range(given, words):
    with pytest.raises(hs.InvalidDefinition, match=words.replace("(", r"\(").replace(")", r"\)")):
        hs.Joint("j", (0.0, 0.0, 0.0), (0.0, 1.0, 0.0), **given)
    with pytest.raises(hs.InvalidDefinition, match=words.replace("(", r"\(").replace(")", r"\)")):
        hs.Flap("f", 0.75, **given)


def test_a_limit_in_radians_that_looks_like_degrees_is_refused():
    with pytest.raises(hs.LooksLikeDegrees):
        hs.Joint("j", (0.0, 0.0, 0.0), (0.0, 1.0, 0.0), limits_rad=(-10.0, 10.0))


# The command names (ruling T5)


def test_each_thing_owns_its_signals_and_its_command():
    joint = hs.Joint("rake", (0.0, 0.0, 0.0), (0.0, 1.0, 0.0), limits_rad=(-0.2, 0.2))
    flap = hs.Flap("flap_port", 0.75, limits_rad=(-0.2, 0.2))
    prop = hs.Propeller("prop_port", (0.0, 0.0, 0.3), 0.1, limits_revps=(0.0, 120.0))
    assert (str(joint.angle), str(joint.rate), str(joint.command)) == (
        "rake.angle", "rake.rate", "rake_cmd")
    assert (joint.angle.unit, joint.rate.unit, joint.command.unit) == ("rad", "rad/s", "rad")
    assert (str(flap.angle), str(flap.rate), str(flap.command)) == (
        "flap_port.angle", "flap_port.rate", "flap_port_cmd")
    assert (str(prop.speed), str(prop.command), prop.speed.unit) == (
        "prop_port.speed", "prop_port_cmd", "rev/s")


def test_an_actuator_of_one_thing_gives_the_command_of_the_thing():
    prop = hs.Propeller("prop_port", (0.0, 0.0, 0.3), 0.1, limits_revps=(0.0, 120.0))
    assert hs.FirstOrder("shaft_port", prop, 0.1).command == hs.Control("prop_port_cmd")
    assert hs.FirstOrder("x", [prop], 0.1).command == hs.Control("prop_port_cmd")


def test_an_actuator_of_several_things_gives_one_command_of_its_own_name():
    flap_a, flap_b = _flaps()
    both = hs.FirstOrder("flaps", [flap_a, flap_b], 0.05)
    assert both.drives == (flap_a, flap_b)
    assert both.command == hs.Control("flaps_cmd") and both.command.unit == "rad"


# The order of the commands and of the frames (ruling T9)


def test_the_commands_are_the_actuators_in_their_order_then_the_things_with_none():
    craft = _ordered()
    assert [str(c) for c in craft.controls()] == [
        "yaw_s_cmd", "yaw_p_cmd", "rake_s_cmd", "rake_p_cmd", "flap_b_cmd", "flap_a_cmd",
        "prop_cmd",
    ]
    assert [[t.name for t in entry.things] for entry in command_map_of(craft)] == [
        ["yaw_s"], ["yaw_p"], ["rake_s"], ["rake_p"], ["flap_b"], ["flap_a"], ["prop"]]
    assert [entry.travels for entry in command_map_of(craft)] == [
        ((-0.35, 0.35),), ((-0.35, 0.35),), ((-0.3, 0.3),), ((-0.3, 0.3),), ((-0.3, 0.3),),
        ((-0.2, 0.2),), ((0.0, 100.0),)]
    assert [str(s) for s in craft.signals()] == [
        "yaw_s.angle", "yaw_s.rate", "yaw_p.angle", "yaw_p.rate", "rake_s.angle", "rake_s.rate",
        "rake_p.angle", "rake_p.rate", "flap_b.angle", "flap_b.rate", "flap_a.angle",
        "flap_a.rate", "prop.speed",
    ]


def test_the_frames_follow_the_commands_then_the_walk_of_the_parts():
    """For each command, the chain of its joint, root first; then the mount that is left. The
    joint signals follow the frames: the order of the joint signals of `two_masses` before Task
    5 (yaw_stbd, yaw_port, rake_stbd, rake_port), not the walk (yaw_s, rake_s, ...)."""
    craft = _ordered()
    assert [str(f) for f in frame_tree_of(craft).frames()] == [
        "body", "yaw_s", "yaw_p", "rake_s", "rake_p", "pod_mount"]
    assert [m.name for m in craft.mechanism] == ["yaw_s", "yaw_p", "rake_s", "rake_p", "pod_mount"]
    assert [str(s) for s in frame_tree_of(craft).joint_signals()] == [
        "yaw_s.angle", "yaw_p.angle", "rake_s.angle", "rake_p.angle"]
    assert frame_tree_of(craft).parent(Frame("rake_p")) == Frame("yaw_p")


def test_a_part_with_on_none_is_on_the_body_frame():
    craft = _ordered()
    assert frame_of(craft.part("foil", hs.Foil)) == BODY
    assert frame_of(craft.part("rudder_s", hs.Strut)) == Frame("rake_s")
    assert frame_of(craft.part("pod", hs.Pod)) == Frame("pod_mount")


# The place of a joint under a parent (design 7.2)


def test_a_child_joint_at_the_place_of_its_parent_has_the_place_zero_in_it():
    """`at_m` is in the axes of the craft; in the parent the place is exactly (+0.0, +0.0,
    +0.0), also where the place of the parent has a negative zero."""
    yaw = hs.Joint("yaw", (-0.8, -0.0, 0.0), (0.0, 0.0, 1.0), limits_rad=(-0.3, 0.3))
    rake = hs.Joint("rake", (-0.8, -0.0, 0.0), (0.0, 1.0, 0.0), limits_rad=(-0.3, 0.3),
                    parent=yaw)
    craft = hs.Craft("c", [_strut("rudder", -0.8, 0.0, on=rake)], body=BODY_PART)
    record = frame_tree_of(craft).joint(Frame("rake"))
    assert record is not None and record.parent == Frame("yaw")
    assert record.at_m == (0.0, 0.0, 0.0)
    assert [math.copysign(1.0, value) for value in record.at_m] == [1.0, 1.0, 1.0]
    yaw_record = frame_tree_of(craft).joint(Frame("yaw"))
    assert yaw_record is not None and math.copysign(1.0, yaw_record.at_m[1]) == -1.0


def test_a_child_joint_at_minus_zero_under_a_parent_at_plus_zero_has_the_place_plus_zero():
    """A mirrored side can write a child at `-1 * 0.0 = -0.0` under a parent at `0.0`: the same
    place, so the place in the parent is (+0.0, +0.0, +0.0), each bit."""
    yaw = hs.Joint("yaw", (-0.8, 0.0, 0.0), (0.0, 0.0, 1.0), limits_rad=(-0.3, 0.3))
    rake = hs.Joint("rake", (-0.8, -0.0, -0.0), (0.0, 1.0, 0.0), limits_rad=(-0.3, 0.3),
                    parent=yaw)
    craft = hs.Craft("c", [_strut("rudder", -0.8, 0.0, on=rake)], body=BODY_PART)
    record = frame_tree_of(craft).joint(Frame("rake"))
    assert record is not None and record.at_m == (0.0, 0.0, 0.0)
    assert [math.copysign(1.0, value) for value in record.at_m] == [1.0, 1.0, 1.0]


def test_a_child_joint_below_its_parent_has_the_difference_of_the_places():
    """The rake joint of `twin_elevators`: 0.05 m below its yaw joint."""
    yaw = hs.Joint("yaw", (-0.8, 0.6, 0.0), (0.0, 0.0, 1.0), limits_rad=(-0.35, 0.35))
    rake = hs.Joint("rake", (-0.8, 0.6, 0.05), (0.0, 1.0, 0.0), limits_rad=(-0.17, 0.17),
                    parent=yaw)
    craft = hs.Craft("c", [_strut("rudder", -0.79, 0.6, on=rake)], body=BODY_PART)
    record = frame_tree_of(craft).joint(Frame("rake"))
    assert record is not None and record.at_m == (0.0, 0.0, 0.05) and record.axis == (0.0, 1.0, 0.0)
    assert frame_tree_of(craft).pose(Frame("rake")).position_m.tolist() == [-0.8, 0.6, 0.05]


# A mount (ruling T2)


def test_a_turned_mount_carries_a_pod_and_does_not_move_it():
    """The mount `fuselage` of the user boat: the record keeps the place and the rotation; a
    part on it does not move at any joint angle."""
    mount = hs.Mount("fuselage", (0.0, 0.0, 0.6), TURN)
    pod = hs.Pod("nacelle", (0.12, 0.0, 0.62), ((0.0, 0.0), (0.04, 0.025), (0.32, 0.0)),
                 on=mount)
    craft = hs.Craft("c", [pod], body=BODY_PART)
    record = frame_tree_of(craft).joint(Frame("fuselage"))
    assert record is not None and record.kind == "mount"
    assert record.at_m == (0.0, 0.0, 0.6) and record.rotation == TURN
    moved = frame_tree_of(craft).motion(Frame("fuselage"), {})
    assert moved.rotation.tolist() == [[1.0, 0.0, 0.0], [0.0, 1.0, 0.0], [0.0, 0.0, 1.0]]
    assert moved.position_m.tolist() == [0.0, 0.0, 0.0]


def test_a_joint_on_a_turned_mount_is_given_in_the_axes_of_the_craft():
    """The place and the axis go into the mount by the transpose of its rotation:
    R^T ((0.25, 0.5, 0.75) - (0, 0, 0.5)) = (0.25, 0.25, -0.5) and R^T (0, 1, 0) = (0, 0, -1).
    The pose at rest gives them back in the axes of the craft."""
    mount = hs.Mount("fuselage", (0.0, 0.0, 0.5), TURN)
    hinge = hs.Joint("hinge", (0.25, 0.5, 0.75), (0.0, 1.0, 0.0), limits_rad=(-0.2, 0.2),
                     parent=mount)
    craft = hs.Craft("c", [_strut("fin", 0.25, 0.5, on=hinge)], body=BODY_PART)
    record = frame_tree_of(craft).joint(Frame("hinge"))
    assert record is not None and record.parent == Frame("fuselage")
    assert record.at_m == (0.25, 0.25, -0.5) and record.axis == (0.0, 0.0, -1.0)
    rest = frame_tree_of(craft).pose(Frame("hinge"))
    assert rest.position_m.tolist() == [0.25, 0.5, 0.75]
    assert (rest.rotation @ [0.0, 0.0, -1.0]).tolist() == [0.0, 1.0, 0.0]


def test_a_mount_refuses_a_rotation_that_is_a_reflection():
    with pytest.raises(hs.InvalidDefinition, match="reflection"):
        hs.Mount("m", (0.0, 0.0, 0.0), ((-1.0, 0.0, 0.0), (0.0, 1.0, 0.0), (0.0, 0.0, 1.0)))


# Refusals when the craft is made (Review Focus 4)


def test_a_limit_of_an_actuator_outside_the_travel_is_refused():
    flap_a, flap_b = _flaps()
    with pytest.raises(hs.InvalidDefinition, match=r"limits=\(-0.25, 0.25\) rad is not inside "
                       r"the travel \(-0.2, 0.2\) rad of flap_a"):
        hs.FirstOrder("flaps", [flap_a, flap_b], 0.05, limits=(-0.25, 0.25))
    assert hs.FirstOrder("flaps", [flap_a, flap_b], 0.05, limits=(-0.1, 0.2)).limits == (-0.1, 0.2)


def test_two_actuators_on_one_thing_are_refused():
    flap_a, flap_b = _flaps()
    foil = hs.Foil("foil", sections=SEC, flaps=(flap_a, flap_b))
    with pytest.raises(hs.InvalidDefinition, match="the actuators 'a' and 'both' both drive flap_a"):
        hs.Craft("c", [foil], body=BODY_PART, actuators=[
            hs.FirstOrder("a", flap_a, 0.05), hs.FirstOrder("both", [flap_a, flap_b], 0.05)])


def test_a_thing_in_no_part_of_the_craft_is_refused():
    flap_a, flap_b = _flaps()
    joint = hs.Joint("tilt", (0.0, 0.0, 0.0), (0.0, 1.0, 0.0), limits_rad=(-0.2, 0.2))
    prop = hs.Propeller("prop", (0.0, 0.0, 0.3), 0.1, limits_revps=(0.0, 100.0))
    foil = hs.Foil("foil", sections=SEC, flaps=(flap_a,))
    for thing in (flap_b, joint, prop):
        with pytest.raises(hs.UnknownKeys, match=f"an actuator drives {thing.name}.*which is in "
                           "no part of the craft and on no on= chain"):
            hs.Craft("c", [foil], body=BODY_PART, actuators=[hs.FirstOrder("x", thing, 0.05)])


def test_things_with_two_units_under_one_actuator_are_refused():
    flap_a, _ = _flaps()
    prop = hs.Propeller("prop", (0.0, 0.0, 0.3), 0.1, limits_revps=(0.0, 100.0))
    with pytest.raises(hs.InvalidDefinition, match="drives things with the units rad and rev/s"):
        hs.FirstOrder("x", [flap_a, prop], 0.05)


def test_two_different_joints_with_one_name_are_refused():
    one = hs.Joint("j", (0.0, 0.0, 0.0), (0.0, 1.0, 0.0), limits_rad=(-0.2, 0.2))
    two = hs.Joint("j", (0.1, 0.0, 0.0), (0.0, 1.0, 0.0), limits_rad=(-0.2, 0.2))
    with pytest.raises(hs.DuplicateName, match="two different frame"):
        hs.Craft("c", [_strut("a", 0.0, 0.0, on=one), _strut("b", 0.1, 0.0, on=two)],
                 body=BODY_PART)


def test_two_commands_with_one_name_are_refused():
    flap_a, flap_b = _flaps()
    flap_c = hs.Flap("flap_c", 0.75, limits_rad=(-0.3, 0.3), eta=(0.0, 0.2))
    foil = hs.Foil("foil", sections=SEC, flaps=(flap_c, flap_b))
    other = hs.Foil("other", sections=tuple(
        hs.Section((s.le_m[0], s.le_m[1], 0.6), s.chord_m, AF) for s in SEC), flaps=(flap_a,))
    with pytest.raises(hs.DuplicateName, match="flap_a_cmd"):
        hs.Craft("c", [foil, other], body=BODY_PART,
                 actuators=[hs.FirstOrder("flap_a", [flap_b, flap_c], 0.05)])


def test_an_actuator_on_things_with_no_common_travel_is_refused():
    """One command cannot be inside two travels that do not overlap (field `drives`)."""
    low = hs.Flap("low", 0.75, limits_rad=(-0.3, -0.1), eta=(0.0, 0.5))
    high = hs.Flap("high", 0.75, limits_rad=(0.1, 0.3), eta=(0.5, 1.0))
    with pytest.raises(hs.InvalidDefinition, match=r"the travels of low \(-0.3, -0.1\) rad and "
                       r"high \(0.1, 0.3\) rad have no common range") as caught:
        hs.FirstOrder("pair", [low, high], 0.05)
    assert caught.value.data["field"] == "drives" and caught.value.data["things"] == ["low", "high"]
    # Travels that only touch have no common range either: one command at 0.1 is the one value.
    touch = hs.Flap("touch", 0.75, limits_rad=(-0.1, 0.1), eta=(0.5, 1.0))
    with pytest.raises(hs.InvalidDefinition, match="no common range"):
        hs.FirstOrder("pair", [touch, high], 0.05)


def test_an_actuator_on_propellers_with_no_common_speed_range_is_refused():
    slow = hs.Propeller("slow", (0.0, 0.1, 0.3), 0.1, limits_revps=(0.0, 50.0))
    fast = hs.Propeller("fast", (0.0, -0.1, 0.3), 0.1, limits_revps=(60.0, 100.0))
    with pytest.raises(hs.InvalidDefinition, match=r"the travels of slow \(0, 50\) rev/s and "
                       r"fast \(60, 100\) rev/s have no common range") as caught:
        hs.FirstOrder("pair", [slow, fast], 0.1)
    assert caught.value.data["field"] == "drives"
    both = hs.FirstOrder("pair", [slow, hs.Propeller("mid", (0.0, 0.2, 0.3), 0.1,
                                                     limits_revps=(40.0, 100.0))], 0.1)
    assert both.command == hs.Control("pair_cmd", "rev/s")


@pytest.mark.parametrize("make", [
    lambda: hs.Joint("body", (-0.8, 0.0, 0.0), (0.0, 1.0, 0.0), limits_rad=(-0.2, 0.2)),
    lambda: hs.Mount("body", (-0.8, 0.0, 0.0)),
])
def test_a_joint_or_a_mount_named_body_is_refused(make):
    """Ruling T18: `body` is the name of the body. The error names the frame, its site and the
    part on its chain."""
    frame = make()
    with pytest.raises(hs.DuplicateName, match=r"'body' has the name of the body; give it "
                       r"another name \(declared at .*test_mechanism.py.*on the chain of the part "
                       r"'rudder'\)"):
        hs.Craft("c", [_strut("rudder", -0.8, 0.0, on=frame)], body=BODY_PART)


def test_a_flap_belongs_to_one_foil():
    """One flap (equal records) on two foils is refused: one actuator of several things drives
    the flaps of two foils."""
    flap = hs.Flap("f", 0.75, limits_rad=(-0.3, 0.3))
    other = tuple(hs.Section((s.le_m[0], s.le_m[1], 0.6), s.chord_m, AF) for s in SEC)
    with pytest.raises(hs.DuplicateName, match="the flap 'f' is on the foils 'a' and 'b'"):
        hs.Craft("c", [hs.Foil("a", sections=SEC, flaps=(flap,)),
                       hs.Foil("b", sections=other, flaps=(flap,))], body=BODY_PART)
    # Two flaps with one name and other values on two foils: also refused.
    with pytest.raises(hs.DuplicateName, match="two different frames or things have the name 'f'"):
        hs.Craft("c", [hs.Foil("a", sections=SEC, flaps=(flap,)),
                       hs.Foil("b", sections=other,
                               flaps=(hs.Flap("f", 0.7, limits_rad=(-0.3, 0.3)),))],
                 body=BODY_PART)


@pytest.mark.parametrize(("frame", "thing_name", "kinds"), [
    (hs.Mount("m", (-0.8, 0.0, 0.0)), "m", "a mount .* and a flap"),
    (hs.Joint("m", (-0.8, 0.0, 0.0), (0.0, 1.0, 0.0), limits_rad=(-0.2, 0.2)), "m",
     "a joint .* and a flap"),
])
def test_a_frame_and_a_thing_have_one_name_space(frame, thing_name, kinds):
    foil = hs.Foil("foil", sections=SEC, flaps=(hs.Flap(thing_name, 0.75, limits_rad=(-0.3, 0.3)),))
    with pytest.raises(hs.DuplicateName, match=f"two different frames or things have the name "
                       f"'m' \\({kinds}"):
        hs.Craft("c", [_strut("s", -0.8, 0.0, on=frame), foil], body=BODY_PART)
    # A joint and a propeller with one name.
    joint = hs.Joint("p", (-0.8, 0.0, 0.0), (0.0, 1.0, 0.0), limits_rad=(-0.2, 0.2))
    prop = hs.Propeller("p", (0.0, 0.0, 0.3), 0.1, limits_revps=(0.0, 100.0))
    with pytest.raises(hs.DuplicateName, match="a joint .* and a propeller"):
        hs.Craft("c", [_strut("s", -0.8, 0.0, on=joint), prop], body=BODY_PART)


def test_an_actuator_on_another_thing_with_the_name_of_a_thing_of_the_craft_is_refused():
    flap_a, _ = _flaps()
    foil = hs.Foil("foil", sections=SEC, flaps=(flap_a,))
    copy = hs.Flap("flap_a", 0.75, limits_rad=(-0.1, 0.1), eta=(0.0, 0.5))
    with pytest.raises(hs.InvalidDefinition, match="another thing with this name is in the craft"):
        hs.Craft("c", [foil], body=BODY_PART, actuators=[hs.FirstOrder("x", copy, 0.05)])


def test_an_actuator_on_another_thing_and_a_missing_drive_come_in_one_error():
    # Leftover of the review of Task 5 (craft.py): the two faults, not the first only.
    flap_a, _ = _flaps()
    foil = hs.Foil("foil", sections=SEC, flaps=(flap_a,))
    copy = hs.Flap("flap_a", 0.75, limits_rad=(-0.1, 0.1), eta=(0.0, 0.5))
    far = hs.Joint("tilt", (0.0, 0.0, 0.0), (0.0, 1.0, 0.0), limits_rad=(-0.2, 0.2))
    with pytest.raises(hs.InvalidDefinition) as caught:
        hs.Craft("c", [foil], body=BODY_PART, actuators=[
            hs.FirstOrder("x", copy, 0.05), hs.FirstOrder("y", far, 0.05)])
    text = str(caught.value)
    assert "the actuator 'x' drives flap_a" in text
    assert "another thing with this name is in the craft" in text
    assert "an actuator drives tilt, which is in no part of the craft" in text
    assert caught.value.data["things"] == ["flap_a"] and caught.value.data["unknown"] == ["tilt"]
    assert caught.value.data["nearest"] == [None]


def test_two_actuators_with_one_name_are_refused():
    # Review M6 of the final review: each other name space of the craft is unique. Each actuator
    # drives one other thing, so the commands (<thing>_cmd) do not clash.
    yaw = hs.Joint("yaw", (-0.8, 0.0, 0.0), (0.0, 0.0, 1.0), limits_rad=(-0.2, 0.2))
    rake = hs.Joint("rake", (-0.8, 0.0, 0.1), (0.0, 1.0, 0.0), limits_rad=(-0.2, 0.2), parent=yaw)
    first, second = hs.FirstOrder("drive", yaw, 0.05), hs.FirstOrder("drive", rake, 0.05)
    with pytest.raises(hs.DuplicateName, match="two actuators have the name 'drive'") as caught:
        hs.Craft("c", [_strut("rudder", -0.8, 0.0, on=rake)], body=BODY_PART,
                 actuators=[first, second])
    assert caught.value.data["names"] == ["drive"]
    assert caught.value.data["sites"] == [first.declared_at, second.declared_at]


def test_a_joint_named_body_on_the_chains_of_two_parts_gives_one_line():
    # Leftover of the review of Task 5 (craft.py): one line, not one line for each part.
    joint = hs.Joint("body", (-0.8, 0.0, 0.0), (0.0, 1.0, 0.0), limits_rad=(-0.2, 0.2))
    with pytest.raises(hs.DuplicateName) as caught:
        hs.Craft("c", [_strut("rudder", -0.8, 0.0, on=joint), _strut("fin", -0.8, 0.3, on=joint)],
                 body=BODY_PART)
    assert caught.value.data["clashes"] == [(
        f"the joint 'body' has the name of the body; give it another name (declared at "
        f"{joint.declared_at}, on the chain of the part 'rudder')")]


def test_all_missing_drives_come_in_one_error_with_the_nearest_names_and_the_site():
    flap_a, _ = _flaps()
    foil = hs.Foil("foil", sections=SEC, flaps=(flap_a,))
    near = hs.Flap("flap_aa", 0.75, limits_rad=(-0.2, 0.2))
    far = hs.Joint("tilt", (0.0, 0.0, 0.0), (0.0, 1.0, 0.0), limits_rad=(-0.2, 0.2))
    with pytest.raises(hs.UnknownKeys) as caught:
        hs.Craft("c", [foil], body=BODY_PART, actuators=[  # the craft of the missing drives
            hs.FirstOrder("one", near, 0.05), hs.FirstOrder("two", far, 0.05)])
    data = caught.value.data
    assert data["unknown"] == ["flap_aa", "tilt"] and data["nearest"] == ["flap_a", None]
    assert data["known"] == ["flap_a"] and str(data["site"]).endswith(
        f"test_mechanism.py:{_line_of('# the craft of the missing drives')}")
    assert "flap_aa (did you mean flap_a?), tilt, which is in no part" in str(caught.value)


def _line_of(marker):
    with open(__file__) as source:
        lines = source.read().splitlines()
    return next(i for i, line in enumerate(lines, 1) if marker in line and "_line_of" not in line)


def test_a_thing_by_a_kind_that_is_not_a_class_of_a_thing_is_refused():
    craft = _ordered()
    with pytest.raises(hs.InvalidDefinition, match="kind=.* is not a class of a thing; give one "
                       "of hs.Joint, hs.Flap, hs.MovingPanel, hs.Propeller"):
        craft.thing("yaw_s", hs.Joint | hs.Flap)  # type: ignore[arg-type]
    with pytest.raises(hs.InvalidDefinition, match="kind='Joint' is not a class of a thing"):
        craft.thing("yaw_s", "Joint")  # type: ignore[arg-type]


def test_the_laws_follow_the_command_map():
    """`laws_of(craft)`: the actuator of each entry of the command map, None for a thing with no
    actuator (`flap_a` and the propeller of `_ordered`)."""
    craft = _ordered()
    assert [str(entry.command) for entry in command_map_of(craft)] == [
        "yaw_s_cmd", "yaw_p_cmd", "rake_s_cmd", "rake_p_cmd", "flap_b_cmd", "flap_a_cmd",
        "prop_cmd"]
    assert [None if law is None else law.name for law in laws_of(craft)] == [
        "yaw_s", "yaw_p", "rake_s", "rake_p", "flap_b", None, None]


# One step of the actuators: the clip (ruling T6), no actuator, several things


def _texts(step):
    """The texts of the health lines of an actuator step."""
    return tuple(line.text for line in step.health_lines)


def _step(craft, commands, angles=None, speeds=None, dt=0.05):
    command = Command({c: commands.get(str(c), 0.0) for c in craft.controls()}, {})
    before_angles = {s: 0.0 for s in craft.signals() if s.name == "angle"}
    before_angles.update(angles or {})
    before_speeds = {s: 0.0 for s in craft.signals() if s.name == "speed"}
    before_speeds.update(speeds or {})
    return actuator_step(craft, command, before_angles, before_speeds, dt)


def test_a_thing_with_no_actuator_takes_the_clipped_command_at_once():
    """State = the command clipped to the travel; rate = (new - old) / dt."""
    joint = hs.Joint("tilt", (0.0, 0.0, 0.0), (0.0, 1.0, 0.0), limits_rad=(-0.3, 0.3))
    prop = hs.Propeller("prop", (0.0, 0.0, 0.3), 0.1, limits_revps=(0.0, 100.0))
    craft = hs.Craft("c", [_strut("s", 0.0, 0.0, on=joint), prop], body=BODY_PART)
    step = _step(craft, {"tilt_cmd": 0.2, "prop_cmd": 40.0}, {joint.angle: 0.1}, dt=0.25)
    assert step.angles[joint.angle] == 0.2 and step.rates[joint.rate] == 0.4
    assert step.speeds[prop.speed] == 40.0 and step.health_lines == ()
    clipped = _step(craft, {"tilt_cmd": 0.5, "prop_cmd": 150.0}, dt=0.25)
    assert clipped.angles[joint.angle] == 0.3 and clipped.speeds[prop.speed] == 100.0
    assert _texts(clipped) == (
        "the command tilt_cmd is 0.5 rad, outside its limits (-0.3, 0.3) rad; it is limited",
        "the command prop_cmd is 150 rev/s, outside its limits (0, 100) rev/s; it is limited",
    )


def test_the_command_is_clipped_to_the_limit_of_the_actuator_then_lagged():
    """Limit (-0.1, 0.1) inside the travel (-0.3, 0.3); tau = dt = 0.05 s: from 0 the angle goes
    to 0.1 (1 - exp(-1)) = 0.06321205588285577."""
    joint = hs.Joint("tilt", (0.0, 0.0, 0.0), (0.0, 1.0, 0.0), limits_rad=(-0.3, 0.3))
    craft = hs.Craft("c", [_strut("s", 0.0, 0.0, on=joint)], body=BODY_PART,
                     actuators=[hs.FirstOrder("servo", joint, 0.05, limits=(-0.1, 0.1))])
    step = _step(craft, {"tilt_cmd": 0.5})
    assert step.angles[joint.angle] == pytest.approx(0.06321205588285577, rel=1e-15, abs=0)
    assert _texts(step) == (
        "the command tilt_cmd is 0.5 rad, outside its limits (-0.1, 0.1) rad; it is limited",)


def test_an_actuator_on_several_things_clips_the_command_to_each_travel():
    """One command 0.25 rad for `flap_a` (travel +-0.2) and `flap_b` (travel +-0.3), tau = dt:
    from 0, 0.2 (1 - exp(-1)) = 0.12642411176571153 and 0.25 (1 - exp(-1)) =
    0.15803013970713942."""
    flap_a, flap_b = _flaps()
    craft = hs.Craft("c", [hs.Foil("foil", sections=SEC, flaps=(flap_a, flap_b))],
                     body=BODY_PART, actuators=[hs.FirstOrder("flaps", [flap_a, flap_b], 0.05)])
    assert [str(c) for c in craft.controls()] == ["flaps_cmd"]
    step = _step(craft, {"flaps_cmd": 0.25})
    assert step.angles[flap_a.angle] == pytest.approx(0.12642411176571153, rel=1e-15, abs=0)
    assert step.angles[flap_b.angle] == pytest.approx(0.15803013970713942, rel=1e-15, abs=0)
    assert _texts(step) == (
        "the command flaps_cmd is 0.25 rad, outside its limits (-0.2, 0.2) rad; it is limited",)


def test_a_shared_command_over_two_travels_clips_each_thing_to_its_own_travel():
    """One command 0.35 rad above both travels (+-0.2 and +-0.3), tau = dt: each flap goes to
    its own upper limit times (1 - exp(-1)), 0.2 (1 - exp(-1)) = 0.12642411176571153 and
    0.3 (1 - exp(-1)) = 0.1896361676485673, with one health line for the command: the line of
    the travel that the command passes the most (change 9 of design 19.46)."""
    flap_a, flap_b = _flaps()
    craft = hs.Craft("c", [hs.Foil("foil", sections=SEC, flaps=(flap_a, flap_b))],
                     body=BODY_PART, actuators=[hs.FirstOrder("flaps", [flap_a, flap_b], 0.05)])
    step = _step(craft, {"flaps_cmd": 0.35})
    assert step.angles[flap_a.angle] == pytest.approx(0.12642411176571153, rel=1e-15, abs=0)
    assert step.angles[flap_b.angle] == pytest.approx(0.1896361676485673, rel=1e-15, abs=0)
    assert _texts(step) == (
        "the command flaps_cmd is 0.35 rad, outside its limits (-0.2, 0.2) rad; it is limited",)
    (line,) = step.health_lines
    assert line.subject == ("flaps_cmd",) and line.number == pytest.approx(0.15, abs=1e-15)


# The document


def test_the_document_holds_the_mechanism_and_reads_back():
    """Joints, a turned mount, a flap with no actuator and an actuator of several things with a
    limit: the document reads back to one with the same identity and the same command map."""
    craft = _ordered()
    joint = hs.Joint("tilt", (0.25, 0.5, 0.75), (0.0, 1.0, 0.0), limits_deg=(-10.0, 10.0),
                     parent=hs.Mount("fuselage", (0.0, 0.0, 0.5), TURN))
    both = hs.Craft("both", [*craft.parts, _strut("fin", 0.25, 0.5, on=joint),
                             hs.Foil("tail", sections=tuple(
                                 hs.Section((s.le_m[0] - 1.0, s.le_m[1], 0.6), s.chord_m, AF)
                                 for s in SEC), flaps=(hs.Flap("t_a", 0.75, limits_rad=(-0.2, 0.2)),
                                                       ))],
                    body=BODY_PART, actuators=[*craft.actuators, hs.FirstOrder(
                        "pair", [joint, craft.thing("flap_a", hs.Flap)], 0.05,
                        limits=(-0.1, 0.1))])
    doc = to_document(both)
    assert doc["actuators"][-1] == {"type": "FirstOrder", "name": "pair",
                                    "drives": ["tilt", "flap_a"], "time_constant_s": 0.05,
                                    "limits": [-0.1, 0.1],
                                    "declared_at": both.actuators[-1].declared_at}
    assert "frames" not in doc and doc["parts"][5]["on"]["parent"]["type"] == "Mount"
    back = from_document(doc)
    assert identity(to_document(back)) == identity(doc) == both.id
    assert [(str(e.command), [t.name for t in e.things], e.travels)
            for e in command_map_of(back)] == [
        (str(e.command), [t.name for t in e.things], e.travels) for e in command_map_of(both)]
    assert [str(f) for f in frame_tree_of(back).frames()] == [str(f) for f in frame_tree_of(both).frames()]


def test_an_actuator_document_needs_its_limits():
    """`limits` is required (also at null): a document with no `limits` cannot have a second
    identity. The identity keeps `"limits": null` (the ids of today)."""
    doc = to_document(_ordered())
    assert doc["actuators"][0]["limits"] is None
    del doc["actuators"][0]["limits"]
    with pytest.raises(hs.MissingKeys, match="limits"):
        from_document(doc)


@pytest.mark.parametrize("kind", ["Servo", "Shaft", "FrameTree", "RigidBody", "Vessel"])
def test_a_document_of_an_old_type_names_the_old_form(kind):
    with pytest.raises(hs.InvalidDefinition, match=f"a {kind} document is of the old form, before"):
        from_document({"type": kind, "name": "rake"})


def test_a_craft_document_with_frames_is_of_the_old_form():
    doc = to_document(_ordered())
    doc["frames"] = {"type": "FrameTree", "joints": []}
    with pytest.raises(hs.InvalidDefinition, match='a craft document with "frames" is of the old form'):
        from_document(doc)
