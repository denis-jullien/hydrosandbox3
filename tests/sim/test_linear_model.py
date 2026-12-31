"""`sim.linear_model`: the matrices A and B of the small motions about a trim (design 19.34,
"The linear model"; tests 8 and 9 of "Tests and bands").

The tests run the GPU engine on the reference boat, on the MiniPOC and on the propelled boat
(marker `gpu`). The Jacobian of each craft comes from the session fixtures of `conftest.py`:
`linearize` runs one time for each craft. The model of a craft is made from that Jacobian by the
function of the module; one test makes it through `Simulator.linear_model` and compares.
"""

import math
import time
from typing import Any

import numpy as np
import pytest
from trim_craft import Linear, Solved, TrimSetup, boat_craft

import hydrosandbox as hs
from hydrosandbox.sim import body, linear

pytestmark = pytest.mark.gpu

F = hs.flight
KICK_MS = 0.05
VERTICAL = (0, 2, 4, 7)  # surge, heave, pitch rate, pitch
LATERAL = (1, 3, 5, 6)  # sway, roll rate, yaw rate, roll


def cast_any(value: Any) -> Any:
    return value


def _expm(matrix: np.ndarray) -> np.ndarray:
    """The matrix exponential by its series: the norm of `a dt` is small, 30 terms are enough."""
    out, term = np.eye(len(matrix)), np.eye(len(matrix))
    for k in range(1, 31):
        term = term @ matrix / k
        out = out + term
    return out


def _pick(name: str, request: pytest.FixtureRequest) -> tuple[TrimSetup, hs.Trim, hs.LinearModel]:
    craft = request.getfixturevalue(name)
    solved = request.getfixturevalue(f"{name}_solved")
    return craft, solved.trim, request.getfixturevalue(f"{name}_model")


def _flight(
    craft: TrimSetup, trim: hs.Trim, kick: dict[hs.Quantity, float], steps: int
) -> tuple[np.ndarray, np.ndarray]:
    """The times (steps,) and the differences from the trim (steps, 8) of the states of a flight
    of `steps` steps from the trim with `kick` added, commands held, the stand-in thrust."""
    sim = craft.sim
    command, push = sim.command(trim), sim.thrust_of(trim)
    state = sim.state(trim)
    for handle, value in kick.items():
        state[handle] = state[handle] + value
    ref = np.array([*trim.nu, 0.0, trim[F.pitch]])
    times, rows = [], []
    for _ in range(steps):
        out = sim.advance(state, command, outside=push)
        assert not out.health
        times.append(out.time_s)
        rows.append(np.array([out[h] for h in linear.STATES]) - ref)
    return np.array(times), np.array(rows)


def _linear_answer(model: hs.LinearModel, dt_s: float, x0: np.ndarray, steps: int) -> np.ndarray:
    phi = _expm(np.asarray(model.a) * dt_s)
    out, x = [], x0
    for _ in range(steps):
        x = phi @ x
        out.append(x)
    return np.array(out)


# Test 8: the kick against the linear model


@pytest.mark.parametrize("name", ["boat", "minipoc"])
def test_the_kick_against_the_linear_model(name: str, request: pytest.FixtureRequest) -> None:
    craft, trim, model = _pick(name, request)
    dt = 0.005
    kick = np.zeros(8)
    kick[2] = KICK_MS
    times, march = _flight(craft, trim, {F.heave: KICK_MS}, 400)
    answer = _linear_answer(model, dt, kick, 400)
    assert np.allclose(times, dt * np.arange(1, 401), rtol=0, atol=1e-12)
    late = times >= 0.5 - 1e-9
    diff = np.abs(march - answer)
    heave, rate, pitch = (float(diff[late, k].max()) for k in (2, 4, 7))
    early = diff[~late, 4]
    print(
        f"{name}: 0.5 to 2 s: heave {heave:.5f} m/s, pitch rate {rate:.5f} rad/s, pitch "
        f"{pitch:.5f} rad; before 0.5 s the largest pitch rate difference {early.max():.5f} "
        f"rad/s at {times[~late][early.argmax()]:.3f} s"
    )
    assert heave < 0.001
    assert rate < 0.002
    assert pitch < 0.0006


# Test 9: the roll growth


def test_the_roll_growth_against_the_linear_model(
    boat: TrimSetup, boat_solved: Solved, boat_model: hs.LinearModel
) -> None:
    times, march = _flight(boat, boat_solved.trim, {F.roll_rate: 1e-4}, 1200)
    size = np.abs(march[:, 6])
    window = (size >= 1e-4) & (size <= 1e-2)
    if size.max() > 1e-2:
        window[np.argmax(size > 1e-2) :] = False
    assert window.sum() >= 10, f"the roll has {window.sum()} samples between 1e-4 and 1e-2 rad"
    slope = float(np.polyfit(times[window], np.log(size[window]), 1)[0])
    largest = float(np.max(np.asarray(boat_model.eigenvalues).real))
    print(
        f"roll growth {slope:.4f} 1/s against the eigenvalue {largest:.4f} 1/s "
        f"(ratio {slope / largest:.4f}); fit window {times[window][0]:.3f} to "
        f"{times[window][-1]:.3f} s, {int(window.sum())} samples; roll at 6 s {size[-1]:.5f} rad"
    )
    assert abs(slope - largest) < 0.1 * largest


# The two planes


def test_the_two_planes_do_not_couple(boat_model: hs.LinearModel) -> None:
    a = np.asarray(boat_model.a)
    cross = np.concatenate(
        (a[np.ix_(VERTICAL, LATERAL)].ravel(), a[np.ix_(LATERAL, VERTICAL)].ravel())
    )
    ratio = float(np.abs(cross).max() / np.abs(a).max())
    blocks = np.concatenate(
        (
            np.linalg.eigvals(a[np.ix_(VERTICAL, VERTICAL)]),
            np.linalg.eigvals(a[np.ix_(LATERAL, LATERAL)]),
        )
    )
    both = np.sort_complex(np.asarray(boat_model.eigenvalues))
    gap = float(np.abs(np.sort_complex(blocks.astype(np.complex128)) - both).max())
    print(f"coupling entry over the largest entry {ratio:.3g}; eigenvalue gap {gap:.3g} 1/s")
    assert ratio < 1e-3
    assert gap < 1e-6


# The kinematic rows and the command columns


@pytest.mark.parametrize("name", ["boat", "minipoc"])
def test_the_kinematic_rows_and_the_command_columns(
    name: str, request: pytest.FixtureRequest
) -> None:
    craft, trim, model = _pick(name, request)
    jac = request.getfixturevalue(f"{name}_linear").jac
    a, b = np.asarray(model.a), np.asarray(model.b)
    expected = np.zeros((2, 8))
    expected[0, 3], expected[0, 5], expected[1, 4] = 1.0, math.tan(trim[F.pitch]), 1.0
    assert np.array_equal(a[6:], expected)
    assert np.all(b[6:] == 0.0)
    mass = body.mass_matrix(craft.craft, trim.angles)
    left = np.linalg.inv(mass + craft.sim.state(trim).mass_added.matrix)
    columns = np.asarray(jac.matrix)[:, 8:]
    assert np.abs(b[:6] - left @ columns).max() < 1e-12 * np.abs(left @ columns).max()
    # The velocity block, with the derivative of C(nu) nu taken by hand (step 1e-3).
    nu = np.asarray(trim.nu)
    d = np.zeros((6, 6))
    for j in range(6):
        step = np.zeros(6)
        step[j] = 1e-3
        d[:, j] = (
            body.rotating_axes_term(mass @ (nu + step), nu + step)
            - body.rotating_axes_term(mass @ (nu - step), nu - step)
        ) / 2e-3
    block = left @ (np.asarray(jac.matrix)[:, :6] - d)
    assert np.abs(a[:6, :6] - block).max() < 1e-9 * np.abs(block).max()
    attitude = left @ np.asarray(jac.matrix)[:, 6:8]
    assert np.abs(a[:6, 6:] - attitude).max() < 1e-12 * np.abs(attitude).max()


@pytest.mark.parametrize("name", ["boat", "minipoc"])
def test_the_inputs_and_the_handles(name: str, request: pytest.FixtureRequest) -> None:
    craft, _, model = _pick(name, request)
    turned = [thing for thing in craft.craft.things() if not isinstance(thing, hs.Propeller)]
    by_command = {s.command: s.angle for s in turned}
    expected = tuple(by_command[c] for c in craft.craft.controls() if c in by_command)
    assert len(expected) == len(turned)
    # Then the speed of each propeller with an `OpenWater` record (design 19.36): the two
    # propellers of the MiniPOC; the boat has no record.
    shafts = tuple(
        thing.speed
        for thing in craft.craft.things()
        if isinstance(thing, hs.Propeller) and thing.open_water is not None
    )
    assert len(shafts) == (2 if name == "minipoc" else 0)
    assert model.inputs == expected + shafts
    assert model.states == (
        F.surge, F.sway, F.heave, F.roll_rate, F.pitch_rate, F.yaw_rate, F.roll, F.pitch,
    )
    a, b = np.asarray(model.a), np.asarray(model.b)
    assert a.shape == (8, 8) and b.shape == (8, len(model.inputs))
    assert not a.flags.writeable and not b.flags.writeable
    assert not np.asarray(model.eigenvalues).flags.writeable
    assert model.a_of(F.heave, F.pitch_rate) == a[2, 4]
    assert model.b_of(F.pitch_rate, model.inputs[0]) == b[4, 0]
    with pytest.raises(hs.UnknownKeys) as error:
        model.a_of(F.heave, F.speed)
    assert str(F.speed) in str(error.value)
    with pytest.raises(hs.UnknownKeys) as error:
        model.b_of(F.heave, cast_any(F.pitch))
    assert str(F.pitch) in str(error.value)
    assert np.allclose(
        np.sort_complex(np.asarray(model.eigenvalues, dtype=np.complex128)),
        np.sort_complex(np.linalg.eigvals(a).astype(np.complex128)),
    )


def test_the_eigenvalues_of_the_design_table(
    boat_model: hs.LinearModel, minipoc_model: hs.LinearModel
) -> None:
    boat_eig = np.sort_complex(np.asarray(boat_model.eigenvalues, dtype=np.complex128))
    poc = np.asarray(minipoc_model.eigenvalues)
    print("boat", np.round(boat_eig, 4))
    print("minipoc", np.round(np.sort_complex(poc.astype(np.complex128)), 4))
    real = sorted(float(e.real) for e in boat_eig)
    table = [-20.83, -19.47, -8.42, -8.18, -3.61, -0.0032, -0.0032, 1.460]
    assert np.allclose(real, sorted(table), atol=0.006)
    assert abs(float(poc.real.max()) - 0.666) < 0.006
    # The design table has the slowest pair (-0.030 +- 0.543i) and the unstable pole of the
    # MiniPOC with the stand-in thrust. With the open-water record (design 19.36; Task 11 of
    # the plan `2026-11-27-force-balance`) the thrust falls with the surge (-25.7 N s/m) and acts
    # 0.425 m below the origin (moment_y over surge -10.9 N s): the pair is two real poles,
    # -0.743 and +0.303 1/s. The old Jacobian with the propeller slopes added gives -0.701 and
    # +0.261; the rest comes from the move of the trim (the lattice holds the moment of the
    # thrust line). A regression pin of this build, not a table value.
    assert np.all(poc.imag == 0.0)
    slow = sorted(float(e.real) for e in poc if abs(e.real) < 5.0)
    assert len(slow) == 3 and np.allclose(slow[:2], [-0.743, 0.303], atol=0.002)
    # These five fast poles are a regression pin of this build (task-7 report: -38.07, -24.09,
    # -19.58, -18.39, -10.39 with the stand-in thrust), not a table value.
    fast = sorted(float(e.real) for e in poc if e.real < -5.0)
    assert np.allclose(fast, [-38.14, -24.07, -20.00, -18.45, -10.39], atol=0.006)


def test_the_two_tied_flap_columns_are_not_a_copy(
    minipoc: TrimSetup, minipoc_model: hs.LinearModel
) -> None:
    # The two flaps of the MiniPOC are tied in the trim but each has its own column of `b`:
    # a column copied from the other would give the same roll-rate entry, not the opposite one.
    port = minipoc_model.b_of(F.roll_rate, minipoc.craft.thing("flap_port", hs.Flap).angle)
    stbd = minipoc_model.b_of(F.roll_rate, minipoc.craft.thing("flap_stbd", hs.Flap).angle)
    print(f"roll-rate entry of b: port {port:.3f}, starboard {stbd:.3f} rad/s2 per rad")
    assert port * stbd < 0.0
    assert abs(port + stbd) < 0.01 * abs(port)


def test_the_public_call_gives_the_same_model(
    boat: TrimSetup, boat_solved: Solved, boat_model: hs.LinearModel, boat_linear: Linear
) -> None:
    start = time.perf_counter()
    model = boat.sim.linear_model(boat_solved.trim)
    print(f"linear_model of the boat: {time.perf_counter() - start:.1f} s")
    assert np.allclose(model.a, boat_model.a, rtol=1e-9, atol=1e-9)
    assert np.allclose(model.b, boat_model.b, rtol=1e-9, atol=1e-9)
    assert model.inputs == boat_model.inputs
    assert dict(model.made_by) == dict(boat_solved.trim.made_by)
    # The health lines of the Jacobian that the model was made from (empty on this craft).
    assert model.health == boat_model.health == boat_linear.jac.health == ()


def test_a_trim_of_another_simulator_is_refused(boat: TrimSetup, boat_solved: Solved) -> None:
    other = boat_craft(_narrow_boat()).sim
    assert other.id != boat.sim.id
    with pytest.raises(hs.InvalidDefinition, match="simulator") as error:
        other.linear_model(boat_solved.trim)
    # Ruling Y2 of stage 4: a trim holds no simulator id; the error names each id that differs
    # with its two values.
    assert error.value.data["differ"] == ["mechanism"]
    assert boat_solved.trim.made_by["mechanism"] in str(error.value)
    assert other.craft.ids.mechanism in str(error.value)


# The shaft input (design 19.36, "`linearize` and the linear model")

# The eigenvalues of the boat of today (no viscous record, no open-water record, the stand-in
# thrust), measured on the GPU engine before Task 9 of the plan `2026-11-27-force-balance`
# (2026-11-28). Re-pinned 2026-12-10 for kernel joining (the one-kernel solve, design 19.41, the
# ruled baseline change). The largest move is 6.0e-4 (-19.47056 became -19.47116). It is inside
# the eigenvalue row of 19.40 item 3 (1e-3 absolute). TODAY_BAND is not changed. Re-pinned
# 2026-12-31 for the merged far wake (`Solve.wake_merge` 0.2); the largest move is 2.2e-4.
TODAY_BOAT = (
    -20.83237, -19.47094, -8.41987, -8.18452, -3.61285,
    complex(-0.00322, -1.08895), complex(-0.00322, 1.08895), 1.45979,
)
TODAY_BAND = 1e-4
# The eigenvalues of the propelled boat (tripped tables, open-water record), measured on the GPU
# engine. A declared record of this build, not a band of the design. Re-pinned 2026-12-08 for the
# lift factors (decision D1 of the lift corrections, `Solve.lift="factors"` is the default). With
# `lift="lattice"` the poles are the old pins within 6e-5: -20.96815, -19.72653, -8.46782,
# -8.26653, -3.63030, -0.24282 +- 1.06278j, 1.45916 (Task 9, 2026-11-28). The speed mode is the
# pair -0.2436 +- 1.0877j (its eigenvector is mostly the surge, with the heave and the pitch): the
# boat of today has -0.0032 +- 1.089j.
PROPELLED = (
    -19.97345, -19.31822, -8.38205, -8.10882, -3.53956,
    complex(-0.24355, -1.08765), complex(-0.24355, 1.08765), 1.48334,
)
PROPELLED_BAND = 0.006


def test_the_linear_model_has_a_shaft_input_and_a_speed_mode(
    propelled: TrimSetup, propelled_solved: Solved, propelled_model: hs.LinearModel,
    propelled_linear: Linear,
) -> None:
    """The propelled boat: the speed of the shaft is the last input; `b` of the surge over it is
    the thrust slope over `M + Ma`; the surge has a speed mode (`a` of the surge over the surge
    is below 0)."""
    vessel, trim = propelled.craft, propelled_solved.trim
    motor = vessel.part("prop", hs.Propeller)
    angles = tuple(t.angle for t in vessel.things() if not isinstance(t, hs.Propeller))
    assert propelled_model.inputs == (*angles, motor.speed)
    mass = body.mass_matrix(vessel, trim.angles)
    left = np.linalg.inv(mass + propelled.sim.state(trim).mass_added.matrix)
    jac = propelled_linear.jac
    column = np.asarray(jac.matrix)[:, jac.columns.index(motor.command)]
    assert propelled_model.b_of(F.surge, motor.speed) == pytest.approx(
        float(left[0] @ column), rel=1e-12
    )
    assert propelled_model.b_of(F.surge, motor.speed) > 0.0
    speed_mode = propelled_model.a_of(F.surge, F.surge)
    eigenvalues = np.sort_complex(np.asarray(propelled_model.eigenvalues, dtype=np.complex128))
    print(f"a of surge over surge {speed_mode:.5f} 1/s; eigenvalues {np.round(eigenvalues, 5)}")
    assert speed_mode < 0.0
    assert np.allclose(eigenvalues, np.sort_complex(np.array(PROPELLED)), atol=PROPELLED_BAND)


def test_the_models_of_today_do_not_change(boat: TrimSetup, boat_model: hs.LinearModel) -> None:
    """The boat of today has the servo angles as inputs only and the eigenvalues of before."""
    assert boat.craft.part("prop", hs.Propeller).speed not in boat_model.inputs
    assert np.asarray(boat_model.b).shape == (8, 4)
    eigenvalues = np.sort_complex(np.asarray(boat_model.eigenvalues, dtype=np.complex128))
    assert np.allclose(eigenvalues, np.sort_complex(np.array(TODAY_BOAT)), atol=TODAY_BAND)


def _narrow_boat() -> hs.Craft:
    """The reference boat with the travel of the rake joint 0.005 rad, made by its document (the
    rake joint is the parent of the yaw joint that carries the elevator and the rudder): the
    route of `tests/sim/test_trim.py`. A joint is not changed after the craft is made."""
    doc = hs.to_document(hs.reference_boat())
    for part in doc["parts"]:
        if part.get("on") is not None:
            part["on"]["parent"]["limits_rad"] = [-0.005, 0.005]
    narrow = hs.from_document(doc)
    assert narrow.thing("rake", hs.Joint).limits_rad == (-0.005, 0.005)
    return narrow
