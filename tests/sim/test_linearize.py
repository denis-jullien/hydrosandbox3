"""`linearize`: the derivatives of the six rows at a trim (design 19.32).

The tests run the GPU engine (the default) on the reference boat, on the MiniPOC and on the
propelled boat (the tripped tables and an open-water record; design 19.36) (marker `gpu`).
Flow columns: central differences of settled marches on copies of the settled state, at `h`
and `2 h`, with the junction, pod and propeller terms at each point. The roll and pitch
columns: the weight and the buoyancy in closed form with `free_surface="none"`; with a free
surface the roll, pitch and height columns are differences of the whole wrench (flow, terms,
weight and the buoyancy below the calm plane; stage 5 plan tasks 6 and 7). A shaft column: the
propeller term only.
"""

import dataclasses
import math
from typing import Literal, cast

import numpy as np
import pytest
from trim_craft import (
    TABLES,
    Fault,
    Linear,
    Solved,
    TrimSetup,
    boat_craft,
    boat_solve,
    coarse_boat_solve,
)

import hydrosandbox as hs
from hydrosandbox.definition.craft import frame_tree_of
from hydrosandbox.sim import body
from hydrosandbox.sim.advance import make_state
from hydrosandbox.sim.kept import linear_arrays, linear_from
from hydrosandbox.sim.linear import STATES, linear_model
from hydrosandbox.sim.linearize import (
    HEIGHT_STEP_M,
    JACOBIAN_SPREAD_KIND,
    VELOCITIES,
    _statics_columns,
)
from hydrosandbox.sim.propulsion import propeller_items, propeller_loads
from hydrosandbox.sim.statics import buoyancy_wrench, masses, volumes, weight_wrench
from hydrosandbox.sim.trim import (
    ROW_ORDER,
    TrimProblem,
    context_of,
    flow_state_of,
    settle,
    settled_jacobian,
    with_terms,
)
from hydrosandbox.sim.water import Calm
from hydrosandbox.solver.surface import pose_of

pytestmark = pytest.mark.gpu

FLAG = 1e-3  # 0.1 % of the largest entry of a row (design 19.32; no source)


def _column(jac: hs.Jacobian, handle: hs.Handle) -> np.ndarray:
    return np.asarray(jac.matrix[:, jac.columns.index(handle)])


def _statics(craft: TrimSetup, solved: Solved, roll: float, pitch: float) -> np.ndarray:
    context = context_of(solved.problem)
    angles = solved.trim.angles
    return weight_wrench(masses(craft.craft, angles), roll, pitch) + buoyancy_wrench(
        volumes(craft.craft, context.mesh, angles), roll, pitch, context.density_kgm3
    )


def test_the_weight_columns_in_closed_form(boat: TrimSetup, boat_linear: Linear) -> None:
    """The roll and pitch columns against central differences of the weight and the buoyancy
    wrench with a step of 1e-6 rad: 1e-8 relative to the weight."""
    solved, jac = boat_linear.solved, boat_linear.jac
    pitch = solved.trim[hs.flight.pitch]
    step = 1e-6
    weight = solved.trim.weight_n
    for handle, at_plus, at_minus in (
        (hs.flight.roll, (step, pitch), (-step, pitch)),
        (hs.flight.pitch, (0.0, pitch + step), (0.0, pitch - step)),
    ):
        by_hand = (_statics(boat, solved, *at_plus) - _statics(boat, solved, *at_minus)) / (
            2.0 * step
        )
        column = _column(jac, handle)
        assert np.max(np.abs(column - by_hand)) <= 1e-8 * weight
        assert np.all(jac.spread[:, jac.columns.index(handle)] == 0.0)
    assert np.max(np.abs(_column(jac, hs.flight.pitch))) > 1.0  # not a zero column


def _report(name: str, craft: TrimSetup, linear: Linear) -> None:
    jac = linear.jac
    print(f"\n{name}: steps {jac.steps}, wall {linear.wall_s:.1f} s, health {list(jac.health)}")
    print("columns:", [str(c) for c in jac.columns])
    for i, row in enumerate(jac.rows):
        largest = np.max(np.abs(jac.matrix[i]))
        print(f"{row}: {np.array2string(jac.matrix[i], precision=5, max_line_width=250)}")
        print(f"  spread {np.array2string(jac.spread[i], precision=3, max_line_width=250)}")
        print(f"  largest spread ratio {np.max(np.abs(jac.spread[i])) / largest:.3e}")


def _ratios(jac: hs.Jacobian) -> np.ndarray:
    """The largest spread of each row over the largest entry of the row (6,)."""
    return np.max(np.abs(jac.spread), axis=1) / np.max(np.abs(jac.matrix), axis=1)


@pytest.mark.parametrize("name", ["boat", "minipoc"])
def test_each_spread_is_small(
    name: str, boat_linear: Linear, minipoc_linear: Linear, boat: TrimSetup, minipoc: TrimSetup
) -> None:
    """Design test 8: each entry has a spread at or below 0.1 % of the largest entry of its row,
    and `health` is empty. The march of each column is settled in the six rows (ruling T7). The
    largest spread ratio of each row is printed."""
    linear, craft = (boat_linear, boat) if name == "boat" else (minipoc_linear, minipoc)
    _report(name, craft, linear)
    jac = linear.jac
    for i in range(len(jac.rows)):
        largest = np.max(np.abs(jac.matrix[i]))
        assert np.all(np.abs(jac.spread[i]) <= FLAG * largest), f"row {jac.rows[i]}"
    assert jac.health == ()


def test_a_spread_above_the_flag_gives_its_line() -> None:
    """The boat with the tripped tables and its two flap commands pinned at 6.8345 deg, 0.15 deg
    above the node 6.6845 deg of the flap axis of its NACA 4412 table. The step `h` of a flap
    column is 0.1 deg: at `h` the two ends stay above the node, at `2 h` one end is below it.
    Measured: the spread of `force_x` over each flap command is about 1.0, above 0.1 % of the
    largest entry of the row (0.67)."""
    craft = boat_craft(settings=boat_solve("tripped"))
    flap = math.radians(6.68450761 + 0.15)
    pins = {**craft.pins, craft.craft.thing("flap_port", hs.Flap).command: flap,
            craft.craft.thing("flap_stbd", hs.Flap).command: flap}
    trim = craft.sim.trim_problem(motion=hs.STRAIGHT).solve(pins)
    jac = craft.sim.linearize(trim)
    # Row A72 of design 19.46: the subject is the row and the column, the number the distance
    # of the spread past 0.1 % of the largest entry of the row.
    spread = [line for line in jac.health_lines if line.kind == JACOBIAN_SPREAD_KIND]
    assert spread
    for line in spread:
        i = [str(row) for row in jac.rows].index(line.subject[0])
        j = [str(column) for column in jac.columns].index(line.subject[1])
        largest = float(np.max(np.abs(jac.matrix[i])))
        assert line.number == abs(float(jac.spread[i, j])) - FLAG * largest
        # The values are in the words only (decision 2 of design 19.46). The words typed here are
        # the guard of the words of the row (no gate case makes it); the value at 2 h is not typed.
        assert line.text.startswith(
            f"the spread of {line.subject[0]} over {line.subject[1]} is {jac.spread[i, j]:.4g} "
            f"(value {jac.matrix[i, j]:.6g} at h, ")
        assert line.text.endswith(
            f" at 2 h), above 0.1 % of the largest entry of the row, {largest:.6g}")


def test_a_lateral_column_agrees_with_a_long_march(
    boat: TrimSetup, boat_solved: Solved, boat_linear: Linear
) -> None:
    """The yaw rate column of the boat (rows `force_y`, `moment_x`, `moment_z`) against central
    differences of fixed marches of 400 steps from copies of the settled state (the mean of the
    last 20 steps), at the step `h`: within 0.1 % of the largest entry of the row. Before ruling
    T7 the march of `linearize` stopped at step 40 and the entries were 0.69 to 1.27 % off."""
    trim, problem = boat_solved.trim, boat_solved.problem
    context = context_of(problem)
    engine = context.engine
    speed = float(np.linalg.norm(trim.nu[:3]))
    size = speed * math.tan(math.radians(0.1)) / context.span_m
    wired = {s: v for s, v in trim.angles.items() if s in problem.wired}
    means = []
    for sign in (1.0, -1.0):
        nu = trim.nu.copy()
        nu[5] += sign * size
        state = engine.copy_state(flow_state_of(trim))
        sums = [
            np.asarray(engine.step(state, nu, wired, Calm(None)).part_wrench).sum(axis=0) for _ in range(400)
        ]
        means.append(np.mean(sums[-20:], axis=0))
    long_march = (means[0] - means[1]) / (2.0 * size)
    column = _column(boat_linear.jac, hs.flight.yaw_rate)
    for row in (hs.rows.force_y, hs.rows.moment_x, hs.rows.moment_z):
        i = boat_linear.jac.rows.index(row)
        largest = np.max(np.abs(boat_linear.jac.matrix[i]))
        print(f"{row}: linearize {column[i]:.6g}, 400 steps {long_march[i]:.6g}")
        assert abs(column[i] - long_march[i]) <= FLAG * largest, f"row {row}"


def test_the_matrix_has_the_handles(boat: TrimSetup, boat_linear: Linear) -> None:
    jac = boat_linear.jac
    f = hs.flight
    head = (f.surge, f.sway, f.heave, f.roll_rate, f.pitch_rate, f.yaw_rate, f.roll, f.pitch)
    assert jac.columns[:8] == head
    servos = [
        c for c in boat.craft.controls() if c not in boat_linear.solved.problem.speed_commands
    ]
    assert jac.columns[8:] == tuple(servos)
    assert boat.craft.thing("rake", hs.Joint).command in jac.columns
    assert jac.rows == tuple(hs.rows)
    assert jac.matrix.shape == (6, len(jac.columns)) == jac.spread.shape
    assert jac.of(hs.rows.force_z, f.heave) == jac.matrix[2, 2]
    assert (
        jac.spread_of(hs.rows.moment_y, boat.craft.thing("rake", hs.Joint).command)
        == jac.spread[4, jac.columns.index(boat.craft.thing("rake", hs.Joint).command)]
    )
    with pytest.raises(hs.UnknownKeys):
        jac.of(hs.rows.force_z, hs.Control("nothing_cmd", "rad"))
    # Ruling Y2 of stage 4: the ids of the trim, no simulator id.
    assert dict(jac.made_by) == dict(boat_linear.solved.trim.made_by)
    assert "simulator" not in jac.made_by
    assert jac.steps > 0


def test_a_column_agrees_with_a_difference_by_hand(
    boat: TrimSetup, boat_solved: Solved, boat_linear: Linear
) -> None:
    """The heave column of the boat against a central difference made here with the seam (two
    copies of the state, `settle`): 1e-9 relative."""
    trim, problem = boat_solved.trim, boat_solved.problem
    engine = context_of(problem).engine
    speed = float(np.linalg.norm(trim.nu[:3]))
    step = speed * math.tan(math.radians(0.1))
    wrench = []
    for sign in (1.0, -1.0):
        nu = trim.nu.copy()
        nu[2] += sign * step
        wrench.append(
            settle(problem, engine.copy_state(flow_state_of(trim)), nu, trim.angles).wrench
        )
    by_hand = (wrench[0] - wrench[1]) / (2.0 * step)
    column = _column(boat_linear.jac, hs.flight.heave)
    assert np.max(np.abs(column - by_hand)) <= 1e-9 * np.max(np.abs(by_hand))


def test_a_command_column_holds_the_flow_and_the_statics_part(
    boat: TrimSetup, boat_solved: Solved, boat_linear: Linear
) -> None:
    """The rake column is the flow part (a difference by hand with `settle`) plus the central
    difference of the weight and buoyancy wrench over the rake at the same step: 1e-9 of the
    weight. The sizes of the two parts of `force_z` and `moment_y` are printed."""
    trim, problem = boat_solved.trim, boat_solved.problem
    context = context_of(problem)
    step = math.radians(0.1)
    signal = boat.craft.thing("rake", hs.Joint).angle
    flow, statics = [], []
    for sign in (1.0, -1.0):
        angles = dict(trim.angles)
        angles[signal] += sign * step
        flow.append(
            settle(problem, context.engine.copy_state(flow_state_of(trim)), trim.nu, angles).wrench
        )
        statics.append(
            weight_wrench(masses(boat.craft, angles), 0.0, trim[hs.flight.pitch])
            + buoyancy_wrench(
                volumes(boat.craft, context.mesh, angles),
                0.0,
                trim[hs.flight.pitch],
                context.density_kgm3,
            )
        )
    flow_part = (flow[0] - flow[1]) / (2.0 * step)
    statics_part = (statics[0] - statics[1]) / (2.0 * step)
    column = _column(boat_linear.jac, boat.rake)
    assert np.max(np.abs(column - flow_part - statics_part)) <= 1e-9 * trim.weight_n
    for index, row in ((2, "force_z"), (4, "moment_y")):
        print(
            f"rake column, {row}: flow {flow_part[index]:.6g}, statics {statics_part[index]:.6g} "
            f"({100.0 * statics_part[index] / flow_part[index]:.4f} % of the flow part)"
        )
    assert np.any(statics_part != 0.0)


def test_a_trim_of_another_simulator_is_refused(boat: TrimSetup, boat_solved: Solved) -> None:
    """Review Focus 4: the error names the two identities. No march is made. Ruling Y2 of stage
    4: a trim holds no simulator id; the error names each id that differs with its two values."""
    other = boat_craft(_narrow_boat()).sim
    assert other.id != boat.sim.id
    with pytest.raises(hs.InvalidDefinition, match="simulator") as error:
        other.linearize(boat_solved.trim)
    differ = cast(list[str], error.value.data["differ"])
    own = cast(dict[str, str], error.value.data["simulator"])
    assert differ == ["mechanism"] and own["mechanism"] == other.craft.ids.mechanism
    assert boat_solved.trim.made_by["mechanism"] in str(error.value)
    assert other.craft.ids.mechanism in str(error.value)


def test_a_fault_in_a_march_of_linearize(boat: TrimSetup, boat_solved: Solved) -> None:
    """Review Focus 3: a step with no wrench fails `linearize` with the health line of the
    engine. No `Jacobian` is made."""
    trim, problem = boat_solved.trim, boat_solved.problem
    context = dataclasses.replace(context_of(problem), engine=Fault(context_of(problem).engine, 30))
    broken = dataclasses.replace(trim, _problem=TrimProblem(context, hs.STRAIGHT, boat.ties))
    with pytest.raises(hs.TrimFailed) as error:
        boat.sim.linearize(broken)
    assert "a test line" in str(error.value)
    assert error.value.data["health"] == ["the engine had a fault: a test line"]
    assert error.value.data["column"] == "surge" and "column surge" in str(error.value)


# The terms of design 19.36: the section drag, the junction and pod drag, the propeller


SURGE_STEP_MS = 0.05  # the step of the captive difference of the surge row (the brief of Task 9)
SURGE_BAND = 0.05  # 5 % (the brief of Task 9)
SPEED_STEP_REVPS = 0.5  # the step of a speed command (a call of the plan `2026-11-27-force-balance`)


def _head() -> tuple[hs.Handle, ...]:
    f = hs.flight
    return (f.surge, f.sway, f.heave, f.roll_rate, f.pitch_rate, f.yaw_rate, f.roll, f.pitch)


def _thrust_wrench(craft: TrimSetup, solved: Solved, nu: np.ndarray, revps: float) -> np.ndarray:
    """The sum of the propeller wrenches (6,) at `nu` and the shaft speed `revps` of the motor,
    the servo angles of the trim."""
    motor = craft.craft.part("prop", hs.Propeller)
    speeds = {**solved.trim.speeds, motor.speed: revps}
    density = context_of(solved.problem).density_kgm3
    loads, _ = propeller_loads(propeller_items(craft.craft), frame_tree_of(craft.craft), nu, dict(solved.trim.angles), speeds, density)
    return sum((load.wrench_body for load in loads), np.zeros(6))


def test_the_jacobian_has_a_shaft_column(propelled: TrimSetup, propelled_linear: Linear) -> None:
    """The propelled boat: the shaft command of its motor is the last column, after the servo
    commands. More shaft speed gives more thrust."""
    jac = propelled_linear.jac
    motor = propelled.craft.part("prop", hs.Propeller)
    servos = [c for c in propelled.craft.controls() if c != motor.command]
    assert jac.columns == (*_head(), *servos, motor.command)
    assert jac.matrix.shape == (6, len(jac.columns)) == jac.spread.shape
    assert jac.of(hs.rows.force_x, motor.command) > 0.0
    _report("propelled boat", propelled, propelled_linear)


def test_no_shaft_column_with_no_record(boat: TrimSetup, boat_linear: Linear) -> None:
    """The boat of today (no open-water record): no shaft column; the motor command is not a
    column."""
    jac = boat_linear.jac
    motor = boat.craft.part("prop", hs.Propeller)
    servos = [c for c in boat.craft.controls() if c != motor.command]
    assert jac.columns == (*_head(), *servos)
    with pytest.raises(hs.UnknownKeys):
        jac.of(hs.rows.force_x, motor.command)


def test_the_surge_row_has_the_slope_of_the_drag_and_the_thrust(
    propelled: TrimSetup, propelled_solved: Solved, propelled_linear: Linear
) -> None:
    """`force_x` over the surge against a central difference of two captive results (a straight
    wake; the lattice, the section drag and the junction drag) plus the propeller wrench, at
    `u +- 0.05 m/s` with the other values of the trim: within 5 %. The wake part of this row is
    small, so the straight wake is a good comparison."""
    trim, sim = propelled_solved.trim, propelled.sim
    totals = []
    for sign in (1.0, -1.0):
        nu = np.array(trim.nu, dtype=np.float64)
        nu[0] += sign * SURGE_STEP_MS
        case = hs.Captive({hs.flight.surge: nu[0], hs.flight.heave: nu[2]}, dict(trim.angles))
        result = sim.captive(case)
        n = trim.speeds[propelled.craft.part("prop", hs.Propeller).speed]
        totals.append(
            np.asarray(result.total_wrench_body) + _thrust_wrench(propelled, propelled_solved, nu, n)
        )
    captive = float((totals[0][0] - totals[1][0]) / (2.0 * SURGE_STEP_MS))
    entry = propelled_linear.jac.of(hs.rows.force_x, hs.flight.surge)
    spread = propelled_linear.jac.spread_of(hs.rows.force_x, hs.flight.surge)
    print(
        f"force_x over surge: linearize {entry:.6g} (spread {spread:.3g}), captive {captive:.6g} "
        f"N s/m, difference {100.0 * (entry - captive) / captive:+.3f} %"
    )
    assert entry < 0.0
    assert abs(entry - captive) <= SURGE_BAND * abs(captive)


def test_the_shaft_column_is_the_slope_of_the_thrust(
    propelled: TrimSetup, propelled_solved: Solved, propelled_linear: Linear
) -> None:
    """The shaft column against the central difference of `propeller_loads` at `n +- 0.5` rev/s:
    1e-6 relative. The propeller has the axis (1, 0, 0), so the column is that of a force along
    x on the thrust line: `moment_y = z force_x`, `moment_z = -y force_x`, the other rows 0."""
    trim, jac = propelled_solved.trim, propelled_linear.jac
    prop = propelled.craft.part("prop", hs.Propeller)
    n = trim.speeds[prop.speed]
    by_hand = (
        _thrust_wrench(propelled, propelled_solved, trim.nu, n + SPEED_STEP_REVPS)
        - _thrust_wrench(propelled, propelled_solved, trim.nu, n - SPEED_STEP_REVPS)
    ) / (2.0 * SPEED_STEP_REVPS)
    column = _column(jac, prop.command)
    slope = jac.of(hs.rows.force_x, prop.command)
    print(
        f"shaft column at {n:.4f} rev/s: {np.array2string(column, precision=6)}; spread "
        f"{np.array2string(jac.spread[:, jac.columns.index(prop.command)], precision=3)}"
    )
    assert slope == pytest.approx(by_hand[0], rel=1e-6)
    assert np.max(np.abs(column - by_hand)) <= 1e-6 * abs(by_hand[0])
    _, y, z = prop.position_m
    line = np.array([slope, 0.0, 0.0, 0.0, z * slope, -y * slope])
    assert np.max(np.abs(column - line)) <= 1e-9 * abs(slope)
    assert jac.of(hs.rows.moment_y, prop.command) == pytest.approx(z * slope, abs=1e-9 * slope)


def test_the_shaft_columns_of_the_minipoc_have_the_moment_of_the_thrust_line(
    minipoc: TrimSetup, minipoc_linear: Linear
) -> None:
    """The MiniPOC (open-water record, no viscous record): its hubs are not at the body origin
    (x -0.188, y +-0.249, z 0.425 m; frame `body`). The thrust is along +x at the hub, so the
    moment of a shaft column is `r x (force_x, 0, 0)` (`numpy.cross`): `moment_y` is the
    `force_x` entry times the lever z of the hub (a thrust below the origin gives a nose-up
    moment), and `moment_z` is the `force_x` entry times the lever y with the sign of the cross
    product. The rows `force_y`, `force_z` and `moment_x` are 0."""
    jac = minipoc_linear.jac
    for prop in (minipoc.craft.part("prop_port", hs.Propeller), minipoc.craft.part("prop_stbd", hs.Propeller)):
        assert prop.on is None
        column = _column(jac, prop.command)
        slope = jac.of(hs.rows.force_x, prop.command)
        moment = np.cross(np.asarray(prop.position_m), np.array([slope, 0.0, 0.0]))
        print(f"{prop.name}: column {np.array2string(column, precision=6)}, r x F {moment}")
        assert slope > 0.0
        assert jac.of(hs.rows.moment_y, prop.command) == pytest.approx(
            moment[1], abs=1e-9 * slope
        )
        assert jac.of(hs.rows.moment_z, prop.command) == pytest.approx(
            moment[2], abs=1e-9 * slope
        )
        assert np.max(np.abs(column[[1, 2, 3]])) <= 1e-9 * slope
    port = jac.of(hs.rows.moment_z, minipoc.craft.part("prop_port", hs.Propeller).command)
    stbd = jac.of(hs.rows.moment_z, minipoc.craft.part("prop_stbd", hs.Propeller).command)
    assert port > 0.0 > stbd and port == pytest.approx(-stbd, rel=1e-9)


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


# The pose columns with a free surface (free-surface design 6; stage 5 plan tasks 6 and 7). The
# coarse boat of `trim_craft.coarse_boat_solve` with the tripped section tables of the boat, at
# a height of 0.30 m: the foils are under calm water (the front foil about 0.15 m deep,
# SHALLOW_PART off) and the struts pass the plane (the cut, the clipped buoyancy and the strut
# drag at the waterline).

SURFACE_HEIGHT_M = 0.30


def _surface_linear(free_surface: Literal["none", "image"]) -> Linear:
    settings = dataclasses.replace(coarse_boat_solve(free_surface),
                                   tables=hs.read_section_tables(TABLES / "boat"),
                                   transition="tripped")
    craft = boat_craft(settings=settings)
    solved = _solve(craft, height_m=SURFACE_HEIGHT_M)
    return _linearize(craft, solved)


def _solve(craft: TrimSetup, height_m: float) -> Solved:
    problem = craft.sim.trim_problem(motion=hs.STRAIGHT, ties=craft.ties)
    return Solved(problem, problem.solve({**craft.pins, hs.flight.height: height_m}), 0.0)


def _linearize(craft: TrimSetup, solved: Solved) -> Linear:
    return Linear(solved, craft.sim.linearize(solved.trim), 0.0)


@pytest.fixture(scope="module")
def image_linear() -> Linear:
    return _surface_linear("image")


@pytest.fixture(scope="module")
def none_linear() -> Linear:
    return _surface_linear("none")


def _whole(solved: Solved, nu: np.ndarray, height: float, roll: float, pitch: float
           ) -> tuple[np.ndarray, np.ndarray]:
    """The whole wrench (6,) at the body velocities `nu`, the angles of the trim and the pose
    (`height`, `roll`, `pitch`), and its statics part: `settle` on a copy of the state of the
    trim, the terms of `with_terms` at the pose (the strut drag at the waterline), the weight
    and the buoyancy of the lofts below the calm plane (`statics.volumes` with the pose)."""
    trim, problem = solved.trim, solved.problem
    context = context_of(problem)
    pose = pose_of(height, roll, pitch)
    settled = settle(problem, context.engine.copy_state(flow_state_of(trim)), nu, trim.angles,
                     pose)
    flow = with_terms(problem, settled.wrench, nu, trim.angles, trim.speeds, pose)
    statics = weight_wrench(masses(context.craft, trim.angles), roll, pitch) + buoyancy_wrench(
        volumes(context.craft, context.mesh, trim.angles, pose), roll, pitch,
        context.density_kgm3)
    return flow + statics, statics


def _close(column: np.ndarray, by_hand: np.ndarray) -> bool:
    return bool(np.max(np.abs(column - by_hand)) <= 1e-6 * np.max(np.abs(by_hand)))


def test_linearize_pose_columns_include_the_clipped_buoyancy(image_linear: Linear) -> None:
    """With "image" the Jacobian has the column `flight.height` after roll and pitch. The
    height, roll and pitch columns equal the central difference of the whole wrench (flow and
    terms by settled marches, plan ruling P6: not refused; weight and buoyancy with the clip at
    the plane) at the pose of the trim with the column moved by its step: 1e-6 relative. The
    closed form of `_statics_columns` is not in these columns: the clipped buoyancy changes with
    the height (dFz/dh of the statics is `rho g A_w`, A_w the waterplane area of the two
    struts) and the statics part of the pitch column differs from the closed form."""
    solved, jac = image_linear.solved, image_linear.jac
    trim = solved.trim
    assert jac.columns[:9] == (*VELOCITIES, hs.flight.roll, hs.flight.pitch, hs.flight.height)
    pitch, angle = trim[hs.flight.pitch], math.radians(0.1)
    moves = (
        (hs.flight.height, HEIGHT_STEP_M, lambda s: (SURFACE_HEIGHT_M + s, 0.0, pitch)),
        (hs.flight.roll, angle, lambda s: (SURFACE_HEIGHT_M, s, pitch)),
        (hs.flight.pitch, angle, lambda s: (SURFACE_HEIGHT_M, 0.0, pitch + s)),
    )
    closed = _statics_columns(trim)
    statics_parts = {}
    for handle, step, moved in moves:
        plus, minus = (_whole(solved, trim.nu, *moved(sign * step)) for sign in (1.0, -1.0))
        by_hand = (plus[0] - minus[0]) / (2.0 * step)
        statics_parts[handle] = (plus[1] - minus[1]) / (2.0 * step)
        assert _close(_column(jac, handle), by_hand), handle
        print(f"{handle.name}: column {_column(jac, handle).round(4).tolist()}, statics part "
              f"{statics_parts[handle].round(4).tolist()}")
    # The clip: the buoyancy rises as the craft goes down (dFz/dh > 0, a restoring force), and
    # the closed form (each part wet in full) is not the statics part of the pitch column.
    assert statics_parts[hs.flight.height][2] > 0.0
    assert not np.allclose(statics_parts[hs.flight.pitch], closed[:, 1], rtol=1e-6, atol=0.0)
    print(f"closed form of the pitch column (wet in full): {closed[:, 1].round(4).tolist()}")
    # A velocity column marches at the pose of the trim, with the terms at that pose.
    speed = float(np.linalg.norm(trim.nu[:3]))
    h = speed * math.tan(math.radians(0.1))
    wrench = []
    for sign in (1.0, -1.0):
        nu = trim.nu.copy()
        nu[2] += sign * h
        whole, statics = _whole(solved, nu, SURFACE_HEIGHT_M, 0.0, pitch)
        wrench.append(whole - statics)
    assert _close(_column(jac, hs.flight.heave), (wrench[0] - wrench[1]) / (2.0 * h))


def test_linearize_none_unchanged(none_linear: Linear) -> None:
    """With "none" the Jacobian is that of today (the baseline keys of `tests/baseline` hold
    it): no height column, and the roll and pitch columns are the closed form only (no march, a
    spread of 0)."""
    jac = none_linear.jac
    assert hs.flight.height not in jac.columns
    assert jac.columns[:8] == (*VELOCITIES, hs.flight.roll, hs.flight.pitch)
    closed = _statics_columns(none_linear.solved.trim)
    assert np.array_equal(np.asarray(jac.matrix)[:, 6:8], closed)
    assert np.all(np.asarray(jac.spread)[:, 6:8] == 0.0)


def _without_height(jac: hs.Jacobian) -> hs.Jacobian:
    """`jac` with no height column."""
    keep = [j for j, column in enumerate(jac.columns) if column != hs.flight.height]
    return dataclasses.replace(jac, columns=tuple(jac.columns[j] for j in keep),
                               matrix=np.asarray(jac.matrix)[:, keep],
                               spread=np.asarray(jac.spread)[:, keep])


def _height_rate(nu: np.ndarray, roll: float, pitch: float) -> float:
    """The height rate of the body origin: minus the down part of the body velocity turned to
    NED (`fossen2011` Eq. 2.20; the down row of the rotation is `pose_of(...).down`)."""
    return -float(pose_of(0.0, roll, pitch).down @ nu[:3])


def test_the_height_state_rate_is_the_kinematic_relation(image_linear: Linear) -> None:
    """With a free surface the height is the ninth and last state. Its row is the derivative of
    the height rate `fossen2011` Eq. 2.23 at the trim: the central difference (step 1e-6) of
    the height rate over each state, against the row. Closed forms at the level trim: a pure
    heave gives `-cos(pitch)` and a pure pitch gives the speed U. The height column of `a` is
    the height column of the Jacobian over `(M + Ma)`; the roll and pitch rows have 0 in it."""
    solved, jac = image_linear.solved, image_linear.jac
    trim = solved.trim
    model = linear_model(trim, jac)
    assert model.states == (*STATES, hs.flight.height)
    assert np.asarray(model.a).shape == (9, 9) and np.asarray(model.b).shape[0] == 9
    nu, pitch = np.asarray(trim.nu, dtype=np.float64), trim[hs.flight.pitch]
    step = 1e-6
    by_hand = np.zeros(9)
    for k in (0, 1, 2):
        moved = [nu.copy(), nu.copy()]
        moved[0][k] += step
        moved[1][k] -= step
        by_hand[k] = (_height_rate(moved[0], 0.0, pitch) - _height_rate(moved[1], 0.0, pitch)) / (
            2.0 * step)
    by_hand[6] = (_height_rate(nu, step, pitch) - _height_rate(nu, -step, pitch)) / (2.0 * step)
    by_hand[7] = (_height_rate(nu, 0.0, pitch + step) - _height_rate(nu, 0.0, pitch - step)) / (
        2.0 * step)
    row = np.asarray(model.a)[8]
    print(f"height row {row.tolist()}, by hand {by_hand.tolist()}")
    assert np.allclose(row, by_hand, rtol=0.0, atol=1e-7)
    # The level trim (decision D3): no vertical earth velocity, so a pure pitch gives U.
    speed = float(np.linalg.norm(nu[:3]))
    assert abs(_height_rate(nu, 0.0, pitch)) < 1e-9 * speed
    assert model.a_of(hs.flight.height, hs.flight.heave) == -math.cos(pitch)
    assert math.isclose(model.a_of(hs.flight.height, hs.flight.pitch), speed, rel_tol=1e-12)
    # The height column: J_h over (M + Ma), the mass and the added mass of the trim.
    mass = body.mass_matrix(context_of(solved.problem).craft, trim.angles)
    added = make_state(trim, ()).mass_added.matrix
    a = np.asarray(model.a)
    assert np.array_equal(a[:6, 8], np.linalg.inv(mass + added) @ _column(jac, hs.flight.height))
    assert np.all(a[6:8, 8] == 0.0) and a[8, 8] == 0.0
    # The kept model reads back with nine states.
    back = linear_from(*linear_arrays(model), trim)
    assert back.states == model.states
    assert np.array_equal(back.a, model.a) and np.array_equal(back.b, model.b)
    assert back.a_of(hs.flight.height, hs.flight.pitch) == model.a_of(hs.flight.height,
                                                                     hs.flight.pitch)


def test_none_has_no_height_state(none_linear: Linear, image_linear: Linear) -> None:
    """With "none" the model is that of before: no height column in the Jacobian, so eight
    states (`STATES`), `a` (8, 8) and `b` with eight rows (the bits are the baseline keys of
    `tests/baseline`). With a free surface the first eight rows and columns of `a` and the
    first eight rows of `b` are those of the model made from the same Jacobian with no height
    column, bit for bit: the height adds one row and one column only."""
    none = linear_model(none_linear.solved.trim, none_linear.jac)
    assert none.states == STATES
    assert np.asarray(none.a).shape == (8, 8) and np.asarray(none.b).shape[0] == 8
    assert none.health == none_linear.jac.health
    solved, jac = image_linear.solved, image_linear.jac
    model = linear_model(solved.trim, jac)
    other = linear_model(solved.trim, _without_height(jac))
    assert other.states == STATES and model.inputs == other.inputs
    assert hs.flight.height not in model.inputs
    assert np.array_equal(np.asarray(model.a)[:8, :8], other.a)
    assert np.array_equal(np.asarray(model.b)[:8], other.b)
    assert np.all(np.asarray(model.b)[8] == 0.0)
    assert model.health == jac.health


def _height_mode(model: hs.LinearModel) -> tuple[complex, float]:
    """The eigenvalue whose unit eigenvector has the largest share of the height state, and
    that share."""
    values, vectors = np.linalg.eig(np.asarray(model.a))
    vectors = vectors / np.linalg.norm(vectors, axis=0)
    share = np.abs(vectors[model.states.index(hs.flight.height)]) ** 2
    k = int(np.argmax(share))
    return complex(values[k]), float(share[k])


def test_height_state_gives_nine_finite_eigenvalues(image_linear: Linear) -> None:
    """A record, not a band (stage 5 decisions, task 2). The coarse boat with "image" at
    0.30 m (`image_linear`; the free-surface MiniPOC takes 24 s in `linearize`, above the 10 s
    of a test: its eigenvalues are in design 19.40). The eigenvalues of the model with the
    height state are finite and there are nine. The test prints them, the eigenvalues of the
    model with no height column, and the eigenvalue whose eigenvector has the largest share of
    the height. That eigenvalue is not a stability label: the share mixes m, m/s and rad (on
    the MiniPOC with "wave" it picks -1.73, not the unstable root +1.17). The test does not
    check stability."""
    solved, jac = image_linear.solved, image_linear.jac
    model = linear_model(solved.trim, jac)
    before = linear_model(solved.trim, _without_height(jac))
    values = np.asarray(model.eigenvalues)
    assert values.shape == (9,) and np.all(np.isfinite(values))
    mode, share = _height_mode(model)
    print(f"eigenvalues with the height: {np.sort_complex(values).round(4).tolist()}")
    print(f"eigenvalues with no height: "
          f"{np.sort_complex(np.asarray(before.eigenvalues)).round(4).tolist()}")
    print(f"eigenvalue with the largest height share {mode:.4f} (share {share:.3f})")


def test_the_fall_back_jacobian_moves_the_pose_with_the_pitch(image_linear: Linear) -> None:
    """The fall-back Jacobian of the trim (`settled_jacobian`): a moved pitch moves the pose of
    the march too (`TrimProblem.pose` of the moved values), so the pitch column has the flow of
    the image at the moved attitude."""
    solved = image_linear.solved
    trim, problem = solved.trim, solved.problem
    values = {h: v for h, v in trim.values.items() if trim.role(h) in ("pinned", "solved")}
    state = flow_state_of(trim)
    out, steps, _ = settled_jacobian(problem, state, values, (hs.flight.pitch,))
    assert steps > 0
    step = math.radians(0.1)
    rows = []
    engine = context_of(problem).engine
    for sign in (1.0, -1.0):
        moved = {**values, hs.flight.pitch: values[hs.flight.pitch] + sign * step}
        nu, angles, _ = problem.point(moved)
        pose = problem.pose(moved)
        assert pose is not None and pose.down[0] == pytest.approx(-math.sin(moved[hs.flight.pitch]))
        settled = settle(problem, engine.copy_state(state), nu, angles, pose)
        rows.append(problem.residual(settled.wrench, moved))
    solved_rows = [ROW_ORDER.index(row) for row in problem.solved_rows]
    by_hand = ((rows[0] - rows[1]) / (2.0 * step))[solved_rows]
    assert _close(out[:, 0], by_hand)
