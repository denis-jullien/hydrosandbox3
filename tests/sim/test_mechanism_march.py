"""The mechanism in the trim and the time march (stage 2, Task 5 fix round; design 7.2, rulings
T5, T6, T9): a joint with no actuator under a point mass, a speed command over two propellers,
a limit of an actuator inside the travel that the trim command passes, and a list of actuators
with a propeller between two joints. Each expected value is written out or comes from a closed
form in the test. Body axes: +x forward, +y starboard, +z down."""

import numpy as np
import pytest
from flight_craft import ARM_M, MASS_KG, mass_on_joint
from trim_craft import boat_craft, propelled_boat, propelled_boat_craft, twin_boat

import hydrosandbox as hs
from hydrosandbox.definition.craft import command_map_of, frame_tree_of, laws_of
from hydrosandbox.handles import Frame
from hydrosandbox.sim.actuators import COMMAND_LIMITED_KIND
from hydrosandbox.sim.linearize import _commands, _speed_entries
from hydrosandbox.sim.trim import TRIM_OUTSIDE_LIMITS_KIND, _common, _limit_subject

VELOCITIES = (hs.flight.surge, hs.flight.sway, hs.flight.heave,
              hs.flight.roll_rate, hs.flight.pitch_rate, hs.flight.yaw_rate)


def _without(craft: hs.Craft, *names: str, name: str, add: tuple[hs.FirstOrder, ...] = ()
             ) -> hs.Craft:
    """`craft` with the actuators `names` taken out and the actuators `add` put last."""
    kept = [a for a in craft.actuators if a.name not in names]
    return hs.Craft(name, list(craft.parts), body=craft.body, actuators=[*kept, *add])


@pytest.mark.gpu
def test_the_joint_load_at_the_jump_of_a_joint_with_no_actuator() -> None:
    """The craft of `mass_on_joint` with no actuator on the rake: the rake takes its command at
    once (design 7.2), so a step of 0.1 rad of the command moves the point mass in one step.
    The inertia part of the joint load against minus the mass times the second difference of
    its place over the steps (the body velocities held, the body axes do not turn): the formula
    of `tests/sim/test_advance.py::test_the_joint_load_of_a_point_mass`."""
    boat, _ = mass_on_joint()
    craft = _without(boat, "rake", name="mass_no_rake_actuator")
    assert [None if law is None else law.name for law in laws_of(craft)][-1] is None
    setup = boat_craft(craft=craft)
    sim = setup.sim
    trim = sim.trim_problem(motion=hs.STRAIGHT).solve(setup.pins)
    rake = craft.thing("rake", hs.Joint)
    record = frame_tree_of(craft).joint(Frame("rake"))
    assert record is not None and record.axis is not None
    place, axis = np.array(record.at_m), np.array(record.axis)
    dt = sim.solve.dt_s

    def mass_place(angle: float) -> np.ndarray:
        return place + ARM_M * np.array([-np.cos(angle), 0.0, np.sin(angle)])

    state = sim.state(trim, held=VELOCITIES)
    command = sim.command(trim)
    start = trim.angles[rake.angle]
    places = [mass_place(start), mass_place(start)]
    got, hand = [], []
    for n in range(14):
        value = start + (0.1 if n >= 10 else 0.0)
        out = sim.advance(state, command.with_(rake.command, value), outside=sim.thrust_of(trim))
        assert out[rake.angle] == value  # at once: the command, no lag
        if n == 10:
            assert out[rake.rate] == (value - start) / dt  # the jump in one step
        places.append(mass_place(out[rake.angle]))
        accel = (places[-1] - 2 * places[-2] + places[-3]) / dt**2
        hand.append(float(np.cross(places[-1] - place, -MASS_KG * accel) @ axis))
        got.append(out.joint_load_of(rake).inertia_nm)
    got_array, hand_array = np.array(got), np.array(hand)
    print(f"\ninertia at the jump {got[10]:.6f} N m, by hand {hand[10]:.6f} N m")
    # Before the jump the part is 1e-15 or less, not exactly 0: last bits of the flow (since K1).
    quiet = np.max(np.abs(got_array[:10]))
    print(f"largest inertia part before the jump {quiet:.4e} N m")
    assert quiet < 1e-10 * np.max(np.abs(hand_array)) and abs(hand[10]) > 100.0  # the jump has a size
    assert np.max(np.abs(got_array - hand_array)) < 1e-10 * np.max(np.abs(hand_array))
    # The mass aft of the joint jumps down: minus the mass times that acceleration is a force up
    # aft of the joint, a negative moment about +y (as in the test of the lag).
    assert got[10] < 0.0


@pytest.mark.gpu
def test_a_speed_command_over_two_propellers() -> None:
    """The twin boat with one actuator `props` on its two propellers (each with its open-water
    record): one speed unknown `props_cmd`; each propeller has the speed of the command."""
    twin = twin_boat()
    props = hs.FirstOrder("props", [twin.thing("prop", hs.Propeller),
                                    twin.thing("prop_2", hs.Propeller)], 0.1)
    craft = _without(twin, "prop", "prop_2", name="twin_shared", add=(props,))
    assert [str(c) for c in craft.controls()] == [
        "flap_port_cmd", "flap_stbd_cmd", "rake_cmd", "yaw_cmd", "props_cmd"]
    setup = propelled_boat_craft(craft=craft)
    problem = setup.sim.trim_problem(motion=hs.STRAIGHT)
    command = hs.Control("props_cmd")
    assert problem.speed_unknowns == (command,)
    assert [str(h) for h in problem.candidates] == [
        "pitch", "surge", "flap_port_cmd", "flap_stbd_cmd", "rake_cmd", "yaw_cmd", "props_cmd"]
    trim = problem.solve(setup.pins)
    prop, prop_2 = craft.thing("prop", hs.Propeller), craft.thing("prop_2", hs.Propeller)
    speed = trim.speeds[prop.speed]
    print(f"\nshared speed {speed:.6f} rev/s, pitch {trim[hs.flight.pitch]:.6f} rad")
    assert 0.0 < speed < 100.0 and trim.speeds[prop_2.speed] == speed
    assert trim[command] == speed and setup.sim.command(trim)[command] == speed
    assert abs(trim.row_left(hs.rows.force_x)) <= trim.tolerance_of(hs.rows.force_x)
    # The common range of the travels: one travel as it is, else the largest low and the
    # smallest high.
    assert _common(((0.0, 100.0),)) == (0.0, 100.0)
    assert _common(((0.0, 100.0), (10.0, 80.0))) == (10.0, 80.0)


@pytest.mark.gpu
def test_a_limit_of_an_actuator_that_the_trim_command_passes() -> None:
    """The flap actuators of the reference boat with the limits (-0.01, 0.01) rad, inside the
    travel (-0.35, 0.35); the flap commands pinned at 0.02 rad. The trim reads the travel: no
    limit line. The first step of the march clips the command to 0.01: from 0.02 the flap goes
    to 0.01 + (0.02 - 0.01) exp(-0.005 / 0.05) = 0.019048374180359595 rad, with the line."""
    boat = hs.reference_boat()
    limited = [hs.FirstOrder(a.name, a.drives, a.time_constant_s, limits=(-0.01, 0.01))
               for a in boat.actuators if a.name in ("flap_port", "flap_stbd")]
    craft = _without(boat, "flap_port", "flap_stbd", name="limited", add=tuple(limited))
    setup = boat_craft(craft=craft)
    sim = setup.sim
    port, stbd = craft.thing("flap_port", hs.Flap), craft.thing("flap_stbd", hs.Flap)
    pins = {**setup.pins, port.command: 0.02, stbd.command: 0.02}
    trim = sim.trim_problem(motion=hs.STRAIGHT).solve(pins)
    assert not [line for line in trim.health_lines
                if line.kind in (TRIM_OUTSIDE_LIMITS_KIND, COMMAND_LIMITED_KIND)]
    assert trim.angles[port.angle] == 0.02 and sim.command(trim)[port.command] == 0.02
    out = sim.advance(sim.state(trim), sim.command(trim), outside=sim.thrust_of(trim))
    for flap in (port, stbd):
        assert out[flap.angle] == pytest.approx(0.019048374180359595, rel=1e-15, abs=0)
        assert out[flap.rate] == (out[flap.angle] - 0.02) / 0.005
        assert (f"the command {flap.command} is 0.02 rad, outside its limits (-0.01, 0.01) rad; "
                "it is limited") in out.health


def test_a_list_of_actuators_with_a_propeller_between_two_joints() -> None:
    """The propelled boat with the actuators rake, prop, yaw, flap_port, flap_stbd. The commands
    (`controls()`) follow the list. The trim unknowns and the columns of the Jacobian are the
    commands of the angles in that order, then the commands of the speeds (the documented
    order of `TrimProblem.candidates` and of `linearize`)."""
    boat = propelled_boat()
    by_name = {a.name: a for a in boat.actuators}
    order = ("rake", "prop", "yaw", "flap_port", "flap_stbd")
    craft = hs.Craft("mixed", list(boat.parts), body=boat.body,
                     actuators=[by_name[name] for name in order])
    assert [str(c) for c in craft.controls()] == [
        "rake_cmd", "prop_cmd", "yaw_cmd", "flap_port_cmd", "flap_stbd_cmd"]
    setup = propelled_boat_craft(viscous=False, engine="reference", craft=craft)
    problem = setup.sim.trim_problem(motion=hs.STRAIGHT)
    assert [str(h) for h in problem.candidates] == [
        "pitch", "surge", "rake_cmd", "yaw_cmd", "flap_port_cmd", "flap_stbd_cmd", "prop_cmd"]
    columns = [str(e.command) for e in _commands(craft)] + [str(e.command) for e in _speed_entries(problem)]
    assert columns == ["rake_cmd", "yaw_cmd", "flap_port_cmd", "flap_stbd_cmd", "prop_cmd"]


def test_the_limit_line_of_the_trim_names_the_command_of_several_things() -> None:
    """One thing: "the command of <thing>" (the text of before). Several things: the value of
    the thing and its command."""
    boat = hs.reference_boat()
    port, stbd = boat.thing("flap_port", hs.Flap), boat.thing("flap_stbd", hs.Flap)
    craft = _without(boat, "flap_port", "flap_stbd", name="shared",
                     add=(hs.FirstOrder("flaps", [port, stbd], 0.05),))
    entries = {str(e.command): e for e in command_map_of(craft)}
    assert _limit_subject(entries["rake_cmd"], "rake") == "the command of rake"
    assert (_limit_subject(entries["flaps_cmd"], "flap_stbd")
            == "the value of flap_stbd (command flaps_cmd)")
