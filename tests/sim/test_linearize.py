"""`linearize`: the derivatives of the six rows at a trim (design 19.32).

The tests run the GPU engine (the default) on the reference boat and on the MiniPOC (marker
`gpu`). Flow columns: central differences of settled marches on copies of the settled state, at
`h` and `2 h`. The roll and pitch columns: the weight and the buoyancy in closed form.
"""

import dataclasses
import math
import time
from typing import NamedTuple

import numpy as np
import pytest
from trim_craft import Craft, Fault, Solved, boat_craft, minipoc_craft
from trim_craft import solve as _solve

import hydrosandbox as hs
from hydrosandbox.sim.statics import buoyancy_wrench, masses, volumes, weight_wrench
from hydrosandbox.sim.trim import TrimProblem, context_of, flow_state_of, settle

pytestmark = pytest.mark.gpu

FLAG = 1e-3  # 0.1 % of the largest entry of a row (design 19.32; no source)


class Linear(NamedTuple):
    solved: Solved
    jac: hs.Jacobian
    wall_s: float


def _linearize(craft: Craft, solved: Solved) -> Linear:
    start = time.perf_counter()
    jac = craft.sim.linearize(solved.trim)
    return Linear(solved, jac, time.perf_counter() - start)


@pytest.fixture(scope="module")
def boat() -> Craft:
    return boat_craft()


@pytest.fixture(scope="module")
def minipoc() -> Craft:
    return minipoc_craft()


@pytest.fixture(scope="module")
def boat_solved(boat: Craft) -> Solved:
    return _solve(boat)


@pytest.fixture(scope="module")
def minipoc_solved(minipoc: Craft) -> Solved:
    return _solve(minipoc)


@pytest.fixture(scope="module")
def boat_linear(boat: Craft, boat_solved: Solved) -> Linear:
    return _linearize(boat, boat_solved)


@pytest.fixture(scope="module")
def minipoc_linear(minipoc: Craft, minipoc_solved: Solved) -> Linear:
    return _linearize(minipoc, minipoc_solved)


def _column(jac: hs.Jacobian, handle: hs.Handle) -> np.ndarray:
    return np.asarray(jac.matrix[:, jac.columns.index(handle)])


def _statics(craft: Craft, solved: Solved, roll: float, pitch: float) -> np.ndarray:
    context = context_of(solved.problem)
    angles = solved.trim.angles
    return weight_wrench(masses(craft.vessel, angles), roll, pitch) + buoyancy_wrench(
        volumes(craft.vessel, context.mesh, angles), roll, pitch, context.density_kgm3
    )


def test_the_weight_columns_in_closed_form(boat: Craft, boat_linear: Linear) -> None:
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


def _report(name: str, craft: Craft, linear: Linear) -> None:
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


WAITS = "waits for Denis: a steady turn rate curves the wake (19.32); measured {}"
BOAT_MEASURED = {"force_y": 2.151e-3, "moment_x": 1.948e-3, "moment_z": 2.290e-3}
MINIPOC_MEASURED = {"moment_x": 1.942e-3}
"""The largest spread ratio of the rows of the lateral set (measured 2026-11-27, GPU, default
lattice). Each is above the flag 1e-3, in the columns `roll_rate` and `yaw_rate`. The rows of the
longitudinal set (`force_x`, `force_z`, `moment_y`) are all below 4.4e-5 on the boat and the
MiniPOC (see the guard)."""


@pytest.mark.parametrize(
    ("name", "measured", "entries"),
    [("boat", BOAT_MEASURED, 6), ("minipoc", MINIPOC_MEASURED, 1)],
)
def test_the_spread_has_a_guard(
    name: str,
    measured: dict[str, float],
    entries: int,
    boat_linear: Linear,
    minipoc_linear: Linear,
    boat: Craft,
    minipoc: Craft,
) -> None:
    """The guard twin of `test_each_spread_is_small`: the spread of each row is at or below 3
    times the measured ratio (a row that is not in `measured`: at or below the flag). The
    entries in `health` are the entries above the flag, and only those."""
    linear, craft = (boat_linear, boat) if name == "boat" else (minipoc_linear, minipoc)
    _report(name, craft, linear)
    jac = linear.jac
    for row, ratio in zip(jac.rows, _ratios(jac), strict=True):
        assert ratio <= 3.0 * measured.get(str(row), FLAG), f"row {row}"
    above = int(np.sum(np.abs(jac.spread) > FLAG * np.max(np.abs(jac.matrix), axis=1)[:, None]))
    assert above == entries
    assert len([line for line in jac.health if "spread of" in line]) == entries
    assert all(line.startswith("the spread of ") for line in jac.health)


@pytest.mark.xfail(strict=True, raises=AssertionError, reason=WAITS.format(BOAT_MEASURED))
def test_each_spread_is_small_boat(boat_linear: Linear) -> None:
    """Design test 8, the boat: each entry has a spread at or below 0.1 % of the largest entry
    of its row, and `health` is empty. Not met: the entries over the roll rate and the yaw rate in
    the rows of the lateral set (the guard has the values)."""
    _check_small(boat_linear.jac)


@pytest.mark.xfail(strict=True, raises=AssertionError, reason=WAITS.format(MINIPOC_MEASURED))
def test_each_spread_is_small_minipoc(minipoc_linear: Linear) -> None:
    """Design test 8, the MiniPOC. Not met: moment_x over the yaw rate (the guard has the
    value)."""
    _check_small(minipoc_linear.jac)


def _check_small(jac: hs.Jacobian) -> None:
    for i in range(len(jac.rows)):
        largest = np.max(np.abs(jac.matrix[i]))
        assert np.all(np.abs(jac.spread[i]) <= FLAG * largest), f"row {jac.rows[i]}"
    assert jac.health == ()


def test_the_matrix_has_the_handles(boat: Craft, boat_linear: Linear) -> None:
    jac = boat_linear.jac
    p = boat.vessel.parts
    f = hs.flight
    head = (f.surge, f.sway, f.heave, f.roll_rate, f.pitch_rate, f.yaw_rate, f.roll, f.pitch)
    assert jac.columns[:8] == head
    servos = [
        c for c in boat.vessel.controls() if c not in boat_linear.solved.problem.shaft_commands
    ]
    assert jac.columns[8:] == tuple(servos)
    assert p.rake.command in jac.columns
    assert jac.rows == tuple(hs.rows)
    assert jac.matrix.shape == (6, len(jac.columns)) == jac.spread.shape
    assert jac.of(hs.rows.force_z, f.heave) == jac.matrix[2, 2]
    assert (
        jac.spread_of(hs.rows.moment_y, p.rake.command)
        == jac.spread[4, jac.columns.index(p.rake.command)]
    )
    with pytest.raises(hs.UnknownKeys):
        jac.of(hs.rows.force_z, hs.Control("nothing_cmd", "rad"))
    assert jac.made_by["simulator"] == boat.sim.id
    assert jac.steps > 0


def test_a_column_agrees_with_a_difference_by_hand(
    boat: Craft, boat_solved: Solved, boat_linear: Linear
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
    boat: Craft, boat_solved: Solved, boat_linear: Linear
) -> None:
    """The rake column is the flow part (a difference by hand with `settle`) plus the central
    difference of the weight and buoyancy wrench over the rake at the same step: 1e-9 of the
    weight. The sizes of the two parts of `force_z` and `moment_y` are printed."""
    trim, problem = boat_solved.trim, boat_solved.problem
    context = context_of(problem)
    step = math.radians(0.1)
    signal = boat.vessel.parts.rake.angle
    flow, statics = [], []
    for sign in (1.0, -1.0):
        angles = dict(trim.angles)
        angles[signal] += sign * step
        flow.append(
            settle(problem, context.engine.copy_state(flow_state_of(trim)), trim.nu, angles).wrench
        )
        statics.append(
            weight_wrench(masses(boat.vessel, angles), 0.0, trim[hs.flight.pitch])
            + buoyancy_wrench(
                volumes(boat.vessel, context.mesh, angles),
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


def test_a_trim_of_another_simulator_is_refused(boat: Craft, boat_solved: Solved) -> None:
    """Review Focus 4: the error names the two identities. No march is made."""
    narrow = hs.reference_boat()
    object.__setattr__(narrow.parts.rake, "limits_rad", (-0.005, 0.005))
    other = boat_craft(narrow).sim
    assert other.id != boat.sim.id
    with pytest.raises(hs.InvalidDefinition) as error:
        other.linearize(boat_solved.trim)
    assert boat.sim.id in str(error.value) and other.id in str(error.value)


def test_a_fault_in_a_march_of_linearize(boat: Craft, boat_solved: Solved) -> None:
    """Review Focus 3: a step with no wrench fails `linearize` with the health line of the
    engine. No `Jacobian` is made."""
    trim, problem = boat_solved.trim, boat_solved.problem
    context = dataclasses.replace(context_of(problem), engine=Fault(context_of(problem).engine, 30))
    broken = dataclasses.replace(trim, _problem=TrimProblem(context, hs.STRAIGHT, boat.ties))
    with pytest.raises(hs.TrimFailed) as error:
        boat.sim.linearize(broken)
    assert "a test line" in str(error.value)
    assert error.value.data["health"] == ["the engine had a fault: a test line"]
