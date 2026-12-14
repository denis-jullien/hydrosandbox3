"""The flight of the boat with a simple controller (design 19.34, tests 10; Review Focus 5).

The controller is the helper of `tests/flight_craft.py`: a pitch loop on the rake and a roll loop
on the two flaps in opposite senses, with the gains of the rule of the design. The trim and the
linear model of the boat are the session fixtures of `conftest.py`. All tests run on the GPU.
"""

import math
import time
from typing import NamedTuple

import numpy as np
import pytest
from flight_craft import (
    controller_gains,
    model_gains,
    pitch_and_roll_loops,
    pitch_step,
)
from trim_craft import Linear, TrimSetup

import hydrosandbox as hs
from hydrosandbox.health import HealthLine
from hydrosandbox.sim.actuators import COMMAND_LIMITED_KIND
from hydrosandbox.sim.advance import SPEED_OUTSIDE_RANGE_KIND
from hydrosandbox.sim.trim import TRIM_OUTSIDE_LIMITS_KIND

pytestmark = pytest.mark.gpu

F = hs.flight
STEPS = 2000
KICK_RAD_S = 0.02
# The prototype gains of the rule (pitch 5 rad/s, roll 6 rad/s, damping 0.7; inertia M + Ma).
PROTOTYPE = {"pitch": (0.3889, 0.1089, +1.0), "roll": (0.9363, 0.2185, -1.0)}


class Series(NamedTuple):
    """The values at the end of each step of a flight (arrays of length `steps`)."""

    time: np.ndarray
    roll: np.ndarray
    pitch: np.ndarray
    pitch_rate: np.ndarray
    surge: np.ndarray
    heave: np.ndarray
    down: np.ndarray
    rake: np.ndarray
    flap_port: np.ndarray
    flap_stbd: np.ndarray
    quaternion: np.ndarray  # the length of the attitude
    health: int  # the number of health lines of the whole flight
    advance_s: np.ndarray  # the wall time of each `advance`


def _fly(
    craft: TrimSetup,
    linear: Linear,
    *,
    kick: float = 0.0,
    held: tuple[hs.Quantity, ...] = (),
    sign: float = 1.0,
    stop_on_health: bool = False,
) -> Series:
    """`STEPS` steps from the trim with the controller; `sign` multiplies the roll loop. With
    `stop_on_health` the flight ends at the first step that has a health line."""
    sim, trim, p = craft.sim, linear.solved.trim, craft.craft
    gains = controller_gains(sim, trim, linear.jac)
    gains = gains._replace(roll=gains.roll._replace(sign=gains.roll.sign * sign))
    controller = pitch_and_roll_loops(
        gains, craft.craft, sim.command(trim), pitch_step(trim)
    )
    push = sim.thrust_of(trim)
    state = sim.state(trim, held=held)
    if kick:
        state[F.roll_rate] = kick
    rows: list[list[float]] = []
    health, wall = 0, []
    for _ in range(STEPS):
        command = controller(state)
        start = time.perf_counter()
        out = sim.advance(state, command, outside=push)
        wall.append(time.perf_counter() - start)
        health += len(out.health)
        rows.append([
            out.time_s, out[F.roll], out[F.pitch], out[F.pitch_rate], out[F.surge], out[F.heave],
            float(state.position_m[2]), out[p.thing("rake", hs.Joint).angle], out[p.thing("flap_port", hs.Flap).angle],
            out[p.thing("flap_stbd", hs.Flap).angle], float(np.linalg.norm(state.attitude)),
        ])
        assert not state.faulted
        if stop_on_health and out.health:
            break
    t, roll, pitch, rate, surge, heave, down, rake, port, stbd, length = np.array(rows).T
    return Series(
        t, roll, pitch, rate, surge, heave, down, rake, port, stbd, length, health, np.array(wall)
    )


def test_the_flight_with_a_simple_controller(boat: TrimSetup, boat_linear: Linear) -> None:
    """Design test 10: 10 s, a step of +0.5 deg of the pitch reference at 0.5 s and a kick of
    0.02 rad/s in roll rate. No fault, no health line, the roll and the pitch rate die out, the
    attitude keeps the length 1."""
    run = _fly(boat, boat_linear, kick=KICK_RAD_S)
    deg = math.degrees
    late4, late8 = run.time > 4.0, run.time > 8.0
    roll_max = deg(np.abs(run.roll).max())
    roll_late = deg(np.abs(run.roll[late4]).max())
    rate_late = float(np.abs(run.pitch_rate[late8]).max())
    length = float(np.abs(run.quaternion - 1.0).max())
    print(
        f"\nroll max {roll_max:.5f} deg at {run.time[np.abs(run.roll).argmax()]:.3f} s; roll after "
        f"4 s {roll_late:.7f} deg; pitch rate after 8 s {rate_late:.6f} rad/s; quaternion length "
        f"error {length:.2e}; pitch at 10 s {deg(run.pitch[-1]):.4f} deg, surge "
        f"{run.surge[-1]:.4f} m/s"
    )
    rake_limit, flap_limit = boat.craft.thing("rake", hs.Joint).limits_rad[1], boat.craft.thing("flap_port", hs.Flap).limits_rad[1]
    print(
        f"largest rake {deg(np.abs(run.rake).max()):.3f} deg (limit {deg(rake_limit):.1f}), "
        f"flap port {deg(np.abs(run.flap_port).max()):.3f} deg, flap stbd "
        f"{deg(np.abs(run.flap_stbd).max()):.3f} deg (limit {deg(flap_limit):.1f})"
    )
    for second in (0.4, 1, 2, 4, 6, 8, 10):
        k = round(second / 0.005) - 1
        print(
            f"  t {run.time[k]:.3f} s: roll {deg(run.roll[k]):.6f} deg, pitch "
            f"{deg(run.pitch[k]):.4f} deg, pitch rate {run.pitch_rate[k]:.6f} rad/s, surge "
            f"{run.surge[k]:.4f} m/s, heave {run.heave[k]:.5f} m/s, down {run.down[k]:.4f} m"
        )
    wall = run.advance_s
    print(f"advance p50 {np.percentile(wall, 50) * 1e3:.2f} ms, p99 "
          f"{np.percentile(wall, 99) * 1e3:.2f} ms over {len(wall)} steps")
    assert len(run.time) == STEPS and run.time[-1] == pytest.approx(10.0, abs=1e-9)
    assert run.health == 0
    assert roll_max < 0.3
    assert roll_late < 0.001
    assert rate_late < 0.001
    assert length < 1e-12
    assert np.abs(run.rake).max() < rake_limit and np.abs(run.flap_port).max() < flap_limit
    # The reference step is in the record: the pitch went up from the trim.
    assert run.pitch[-1] > boat_linear.solved.trim[F.pitch]


def test_a_wrong_sign_of_the_roll_loop_fails_the_flight(boat: TrimSetup, boat_linear: Linear) -> None:
    """The flight test sees a rule that is broken: with the sign of the roll loop changed, the
    roll grows until a servo reaches its limit (a health line) or the roll is above the band."""
    run = _fly(boat, boat_linear, kick=KICK_RAD_S, sign=-1.0, stop_on_health=True)
    roll_max = math.degrees(float(np.abs(run.roll).max()))
    print(f"\nwrong sign: {len(run.time)} steps, roll max {roll_max:.3f} deg, health lines {run.health}")
    assert run.health > 0 or roll_max > 0.3


def test_a_lost_flight_flies_on(boat: TrimSetup, boat_linear: Linear) -> None:
    """Section 6, rule 13 and ruling B10: the flight of the wrong sign flown on past its first
    health line, 600 steps. A loss of control is a case to simulate: no exception; each call
    gives an `Outputs`; a servo command outside its limits is limited with a health line (the
    controller asks for more than 1.6 rad from step 223: the final review saw the old record
    raise `LooksLikeDegrees` there). A real numerical fault is allowed: then the state is
    faulted and each later call gives the same line and makes no step. The speed leaves the
    speed range of the solve (measured: first at step 455, largest 13.5 m/s against 10
    m/s): each step outside it has the line of `advance.speed_line`."""
    sim, trim, p = boat.sim, boat_linear.solved.trim, boat.craft
    gains = controller_gains(sim, trim, boat_linear.jac)
    gains = gains._replace(roll=gains.roll._replace(sign=-gains.roll.sign))
    controller = pitch_and_roll_loops(gains, boat.craft, sim.command(trim), pitch_step(trim))
    push = sim.thrust_of(trim)
    state = sim.state(trim)
    state[F.roll_rate] = KICK_RAD_S
    first_limit = fault = first_speed = None
    low, high = sim.mesh.solve.speed_range_ms
    speed_max = 0.0
    roll_at: dict[int, float] = {}
    largest_command = roll_max = 0.0
    fault_lines: tuple[HealthLine, ...] = ()
    for n in range(1, 601):
        command = controller(state)
        largest_command = max(largest_command, abs(command[p.thing("flap_port", hs.Flap).command]))
        steps_before, speed_before = state.steps, state[F.speed]
        faulted_before = state.faulted
        out = sim.advance(state, command, outside=push)
        assert isinstance(out, hs.Outputs)
        kinds = {line.kind for line in out.health_lines}
        if fault is None and kinds & {COMMAND_LIMITED_KIND, TRIM_OUTSIDE_LIMITS_KIND}:
            first_limit = first_limit or n
        outside_range = not low <= speed_before <= high
        if not faulted_before:  # a faulted state makes no step and gives its fault line only
            assert (SPEED_OUTSIDE_RANGE_KIND in kinds) == outside_range, n
        if outside_range:
            first_speed = first_speed or n
        speed_max = max(speed_max, state[F.speed])
        if state.faulted:
            faults = tuple(line for line in out.health_lines if line.kind.fault)
            if fault is None:
                fault, fault_lines = n, faults
                assert out.stepped is False and state.steps == steps_before
            else:
                (again,) = faults  # the fault record of the state, at the step of the fault
                assert again in fault_lines and out.step == again.step == steps_before
                assert out.stepped is False and state.steps == steps_before
        else:
            assert out.stepped and state.steps == n
        roll_max = max(roll_max, abs(math.degrees(state[F.roll])))
        if n in (145, 223, 600):
            roll_at[n] = math.degrees(state[F.roll])
    print(
        f"\nlost flight: first limit line at step {first_limit}; roll at steps "
        + ", ".join(f"{k}: {v:.2f} deg" for k, v in roll_at.items())
        + f"; largest roll {roll_max:.2f} deg; largest flap command {largest_command:.3f} rad; "
        + f"fault at step {fault}"
        + f"; first speed line at step {first_speed}; largest speed {speed_max:.3f} m/s"
        + (f" ({'; '.join(line.text for line in fault_lines)})" if fault else "")
    )
    assert first_limit is not None
    assert largest_command > 1.6
    assert roll_max > 45.0
    assert speed_max > high and first_speed is not None


def test_the_lateral_plane_held_gives_the_same_pitch(boat: TrimSetup, boat_linear: Linear) -> None:
    free = _fly(boat, boat_linear)
    held = _fly(boat, boat_linear, held=(F.sway, F.roll_rate, F.yaw_rate))
    diff = math.degrees(float(np.abs(free.pitch - held.pitch).max()))
    print(f"\npitch, six free against lateral held: largest difference {diff:.7f} deg")
    assert free.health == 0 and held.health == 0
    assert diff < 0.001


def test_the_gains_follow_the_rule(
    boat: TrimSetup, boat_linear: Linear, boat_model: hs.LinearModel
) -> None:
    """Design test 10: `kp = I w^2 / |G|`, `kd = 2 z w I / |G|` within 2 % of the prototype;
    each loop with its sign is stable on the two-state model `d(rate)/dt = (G / I) u`."""
    sim, trim = boat.sim, boat_linear.solved.trim
    gains = controller_gains(sim, trim, boat_linear.jac)
    by_model = model_gains(boat_model, boat.craft)
    for name in ("pitch", "roll"):
        loop, other = getattr(gains, name), getattr(by_model, name)
        kp, kd, sign = PROTOTYPE[name]
        print(
            f"{name}: way (a) kp {loop.kp:.4f} kd {loop.kd:.4f} sign {loop.sign:+.0f} "
            f"(G/I {loop.authority:.3f}); way (b) kp {other.kp:.4f} kd {other.kd:.4f} sign "
            f"{other.sign:+.0f}; difference {100 * (other.kp / loop.kp - 1):+.2f} %; prototype "
            f"{kp} {kd} {sign:+.0f}"
        )
        assert loop.kp == pytest.approx(kp, rel=0.02)
        assert loop.kd == pytest.approx(kd, rel=0.02)
        assert loop.sign == sign and other.sign == sign
        # With `u = s (kp x + kd rate)` and `d(rate)/dt = (G / I) u`: the closed loop has
        # `x'' = -|G/I| kp x - |G/I| kd x'` when the sign is right.
        gain = loop.authority * loop.sign
        closed = np.array([[0.0, 1.0], [gain * loop.kp, gain * loop.kd]])
        values = np.asarray(np.linalg.eigvals(closed))
        assert np.all(np.real(values) < 0.0)
        wrong = np.array([[0.0, 1.0], [-gain * loop.kp, -gain * loop.kd]])
        assert np.any(np.real(np.linalg.eigvals(wrong)) > 0.0)
