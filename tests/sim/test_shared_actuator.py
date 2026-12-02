"""One actuator on several things (stage 2, Task 5; design 7.2, ruling T5): the reference boat
with one actuator `flaps` on its two flaps, on the GPU engine (marker `gpu`).

The trim unknowns and the columns of the Jacobian and of the linear model are keyed by the
command `flaps_cmd`; the angles of the trim are keyed by the signal of each flap; the input of
the column of `flaps_cmd` in the linear model is the pair of the two flap angles. The column of
the pair is compared with the sum of the two flap columns of the reference boat (the derivative
of a sum of two small moves): no physics is new."""

import numpy as np
import pytest
from trim_craft import Linear, TrimSetup, boat_craft, linearize, solve

import hydrosandbox as hs

pytestmark = pytest.mark.gpu


def _shared() -> hs.Craft:
    boat = hs.reference_boat()
    port, stbd = boat.thing("flap_port", hs.Flap), boat.thing("flap_stbd", hs.Flap)
    actuators = [hs.FirstOrder("flaps", [port, stbd], 0.05),
                 *(a for a in boat.actuators if a.name not in ("flap_port", "flap_stbd"))]
    return hs.Craft("shared", list(boat.parts), body=boat.body, actuators=actuators)


@pytest.fixture(scope="module")
def shared() -> TrimSetup:
    craft = boat_craft(_shared())
    flaps = hs.Control("flaps_cmd")
    pins = {hs.flight.speed: craft.pins[hs.flight.speed], flaps: 0.0,
            craft.vessel.thing("yaw").command: 0.0}
    return craft._replace(pins=pins)


@pytest.fixture(scope="module")
def shared_linear(shared: TrimSetup) -> Linear:
    return linearize(shared, solve(shared))


def test_one_command_for_the_two_flaps(shared: TrimSetup) -> None:
    craft = shared.vessel
    assert [str(c) for c in craft.controls()] == ["flaps_cmd", "rake_cmd", "yaw_cmd", "prop_cmd"]
    problem = shared.sim.trim_problem(motion=hs.STRAIGHT)
    assert [str(h) for h in problem.candidates] == [
        "pitch", "surge", "flaps_cmd", "rake_cmd", "yaw_cmd"]


def test_the_trim_gives_the_angle_of_each_flap_and_one_command(
    shared: TrimSetup, shared_linear: Linear, boat_solved
) -> None:
    trim = shared_linear.solved.trim
    port, stbd = (shared.vessel.thing(name) for name in ("flap_port", "flap_stbd"))
    assert trim.angles[port.angle] == 0.0 and trim.angles[stbd.angle] == 0.0
    assert shared.sim.command(trim)[hs.Control("flaps_cmd")] == 0.0
    # The free unknowns are the pitch and the rake, as in the reference boat: the same trim.
    assert trim[hs.flight.pitch] == boat_solved.trim[hs.flight.pitch]


def test_the_column_of_the_pair_is_the_sum_of_the_two_flap_columns(
    shared_linear: Linear, boat_linear: Linear
) -> None:
    """Central differences of the same marches: the column of `flaps_cmd` against the sum of the
    columns of `flap_port_cmd` and `flap_stbd_cmd`, within 1 % of the largest entry of each
    row (the second-order terms of the two moves together)."""
    jac, one = shared_linear.jac, boat_linear.jac
    assert [str(c) for c in jac.columns[8:]] == ["flaps_cmd", "rake_cmd", "yaw_cmd"]
    pair = jac.matrix[:, jac.columns.index(hs.Control("flaps_cmd"))]
    both = (one.matrix[:, one.columns.index(hs.Control("flap_port_cmd"))]
            + one.matrix[:, one.columns.index(hs.Control("flap_stbd_cmd"))])
    scale = np.max(np.abs(one.matrix), axis=1)
    assert np.all(np.abs(pair - both) <= 0.01 * scale)


def test_the_input_of_the_pair_lists_the_two_flap_angles(
    shared: TrimSetup, shared_linear: Linear
) -> None:
    model = shared.sim.linear_model(shared_linear.solved.trim)
    port, stbd = (shared.vessel.thing(name) for name in ("flap_port", "flap_stbd"))
    rake, yaw = (shared.vessel.thing(name) for name in ("rake", "yaw"))
    assert model.inputs == ((port.angle, stbd.angle), rake.angle, yaw.angle)
    row = hs.flight.pitch_rate
    assert model.b_of(row, port.angle) == model.b_of(row, (port.angle, stbd.angle))
    assert model.b_of(row, stbd.angle) == float(model.b[4, 0])
    # A tuple that is not an input: the error gives the tuple as a text of signals.
    with pytest.raises(hs.UnknownKeys, match=r"\(yaw\.angle, rake\.angle\)"):
        model.b_of(row, (yaw.angle, rake.angle))


def test_a_step_moves_the_two_flaps_by_one_command(shared: TrimSetup, shared_linear: Linear) -> None:
    sim, trim = shared.sim, shared_linear.solved.trim
    state = sim.state(trim)
    command = sim.command(trim).with_(hs.Control("flaps_cmd"), 0.1)
    rake = shared.vessel.thing("rake", hs.Joint)
    start = trim.angles[rake.angle]
    command = command.with_(rake.command, start + 0.02)
    out = sim.advance(state, command)
    port, stbd = (shared.vessel.thing(name) for name in ("flap_port", "flap_stbd"))
    # 0.1 (1 - exp(-0.005 / 0.05)), the first-order step of each flap from 0.
    assert out[port.angle] == out[stbd.angle] == pytest.approx(0.009516258196404032, rel=1e-15,
                                                               abs=0)
    # The rate of a flap and of a joint is in the outputs (ruling T3): (new - old) / dt of the
    # lag, 0.009516258196404032 / 0.005 for a flap from 0, and 0.02 (1 - exp(-0.1)) / 0.005 =
    # 0.38065032785616193 rad/s for the rake from its trim angle.
    assert out[port.rate] == out[stbd.rate] == pytest.approx(1.9032516392808063, rel=1e-15,
                                                             abs=0)
    assert out[port.rate] == (out[port.angle] - 0.0) / 0.005
    assert out[rake.rate] == (out[rake.angle] - start) / 0.005
    assert out[rake.rate] == pytest.approx(0.38065032785616193, rel=1e-12, abs=0)
    assert out[shared.vessel.thing("yaw", hs.Joint).rate] == 0.0


def test_a_shared_command_that_is_not_zero_moves_the_two_flaps(shared: TrimSetup) -> None:
    """The trim with `flaps_cmd` pinned at 0.02 rad: each flap of the command has the angle 0.02
    (a fan-out that is broken gives 0 or one flap only)."""
    flaps = hs.Control("flaps_cmd")
    problem = shared.sim.trim_problem(motion=hs.STRAIGHT)
    trim = problem.solve({**shared.pins, flaps: 0.02})
    port, stbd = (shared.vessel.thing(name) for name in ("flap_port", "flap_stbd"))
    assert trim.angles[port.angle] == trim.angles[stbd.angle] == 0.02
    assert trim[flaps] == 0.02 and shared.sim.command(trim)[flaps] == 0.02
