"""The trim: stage 2 on one settled march, the fall back and the result (design 19.32).

The tests run the GPU engine (the default) on the reference boat and on the MiniPOC. They have
the marker `gpu`: with no CUDA device they fail, they do not skip (decision 13). One simulator of
each craft is shared by the tests of this module. A trim of the boat costs about 2 s.
"""

import dataclasses
import math
from typing import Any

import numpy as np
import pytest
from trim_craft import SPEED_MS, Counting, Craft, Fault, Solved, boat_craft, minipoc_craft, values
from trim_craft import solve as _solve

import hydrosandbox as hs
from hydrosandbox.sim import trim as trim_module
from hydrosandbox.sim.trim import TrimProblem, context_of, settle

pytestmark = pytest.mark.gpu

BOAT_PITCH_DEG = 1.167  # design 19.32: the probe, the weight only
BOAT_RAKE_DEG = -0.597
BOAT_THRUST_N = 13.7
ANGLE_BAND_DEG = 0.01
THRUST_BAND_N = 0.5
# Measured with the buoyancy as built (2026-11-27; see the task report).
BUOYANT_BOAT = (1.0756, -0.6540, 13.119)
MINIPOC = (-2.7056, 1.6328)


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


def _new_march_rows(solved: Solved) -> np.ndarray:
    """The six rows of a NEW state marched at the point of the trim until it is settled."""
    problem, result = solved.problem, solved.trim
    engine = context_of(problem).engine
    settled = settle(problem, engine.new_state(), result.nu, result.angles)
    return problem.residual(settled.wrench, values(result))


def _deg(value: float) -> float:
    return math.degrees(value)


def test_the_settled_trim_holds_in_a_new_march(
    boat: Craft, boat_solved: Solved, minipoc: Craft, minipoc_solved: Solved,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Design test 3. (a) The boat with no buoyancy has the values of the probe of 19.32;
    (b) the boat and the MiniPOC as built: the rows of a new march are in the tolerance."""
    pitch, rake = hs.flight.pitch, boat.rake
    # (b) with the buoyancy as built
    for craft, solved, expected in (
        (boat, boat_solved, BUOYANT_BOAT[:2]),
        (minipoc, minipoc_solved, MINIPOC),
    ):
        result = solved.trim
        rows = _new_march_rows(solved)
        solved_rows = [2, 4]
        assert np.all(np.abs(rows[solved_rows]) <= solved.problem.tolerance[solved_rows])
        print(
            f"{craft.vessel.name}: pitch {_deg(result[pitch]):.4f} rake "
            f"{_deg(result[craft.rake]):.4f} deg, thrust {result.thrust_needed_n:.3f} N, "
            f"steps {result.steps}, corrections {result.corrections}, fall back "
            f"{result.fall_back}, solve {solved.wall_s:.2f} s, rows {rows.tolist()}, "
            f"W {result.weight_n:.4f} N, B {result.buoyancy_n:.4f} N"
        )
        assert _deg(result[pitch]) == pytest.approx(expected[0], abs=ANGLE_BAND_DEG)
        assert _deg(result[craft.rake]) == pytest.approx(expected[1], abs=ANGLE_BAND_DEG)
    assert boat_solved.trim.thrust_needed_n == pytest.approx(BUOYANT_BOAT[2], abs=THRUST_BAND_N)
    # (a) with no buoyancy: the values of the probe of 19.32
    monkeypatch.setattr(trim_module, "volumes", lambda *args: ())
    bare = _solve(boat)
    rows = _new_march_rows(bare)
    assert np.all(np.abs(rows[[2, 4]]) <= bare.problem.tolerance[[2, 4]])
    print(
        f"no buoyancy: pitch {_deg(bare.trim[pitch]):.4f}, rake {_deg(bare.trim[rake]):.4f} deg, "
        f"thrust {bare.trim.thrust_needed_n:.3f} N, steps {bare.trim.steps}, corrections "
        f"{bare.trim.corrections}, fall back {bare.trim.fall_back}, solve {bare.wall_s:.2f} s, "
        f"rows {rows.tolist()}, stage 1 {_deg(bare.trim.straight_wake[pitch]):.4f} "
        f"{_deg(bare.trim.straight_wake[rake]):.4f}"
    )
    assert _deg(bare.trim[pitch]) == pytest.approx(BOAT_PITCH_DEG, abs=ANGLE_BAND_DEG)
    assert _deg(bare.trim[rake]) == pytest.approx(BOAT_RAKE_DEG, abs=ANGLE_BAND_DEG)
    assert bare.trim.thrust_needed_n == pytest.approx(BOAT_THRUST_N, abs=THRUST_BAND_N)


def test_the_fall_back_gives_the_same_trim(
    boat: Craft, boat_solved: Solved, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Design test 5: the Jacobian of stage 1 with the rake column times 3 does not make the largest row
    smaller by a factor of 2, so the fall back runs; it gives the same trim."""
    real = trim_module.stage_1

    def wrong(problem: Any, pins: Any, guess: Any) -> Any:
        one = real(problem, pins, guess)
        jacobian = one.jacobian.copy()
        jacobian[:, one.free.index(boat.rake)] *= 3.0
        return dataclasses.replace(one, jacobian=jacobian)

    monkeypatch.setattr(trim_module, "stage_1", wrong)
    wrong_trim = _solve(boat)
    good = boat_solved.trim
    print(f"fall back: {wrong_trim.trim.fall_back}, steps {wrong_trim.trim.steps}, "
          f"corrections {wrong_trim.trim.corrections}")
    assert wrong_trim.trim.fall_back is True
    for handle in (hs.flight.pitch, boat.rake):
        assert _deg(wrong_trim.trim[handle]) == pytest.approx(_deg(good[handle]), abs=1e-4)


def test_a_symmetric_trim_has_no_row_line(boat_solved: Solved) -> None:
    """The row `force_x` is the thrust needed: no health line names it. The boat is symmetric
    and its commands are pinned at 0: no line of the rows."""
    print(boat_solved.trim.health)
    assert not any("force_x" in line for line in boat_solved.trim.health)
    assert not any("not symmetric" in line for line in boat_solved.trim.health)


def test_a_correction_that_looks_like_degrees_fails_the_trim(
    boat: Craft, boat_solved: Solved, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A correction that sends a command to a value that looks like degrees gives `TrimFailed`
    with its data (the values, the rows, the history, a reason), not a bare `LooksLikeDegrees`."""
    real = trim_module.stage_1

    def huge(problem: Any, pins: Any, guess: Any) -> Any:
        one = real(problem, pins, guess)
        jacobian = one.jacobian.copy()
        jacobian[:, one.free.index(boat.rake)] *= 1e-6
        return dataclasses.replace(one, jacobian=jacobian)

    monkeypatch.setattr(trim_module, "stage_1", huge)
    with pytest.raises(hs.TrimFailed) as error:
        _solve(boat)
    data = error.value.data
    assert "degrees" in str(data["reason"])
    assert {"values", "rows", "history"} <= set(data)
    assert str(boat.rake) in data["values"]  # type: ignore[operator]


def test_the_health_lines(boat: Craft) -> None:
    """Design test 7: a servo with limits of 0.005 rad gives the line with the value and the
    limits; one flap at 0.02 rad and the other at 0 give the lines of the rows that are not
    solved."""
    p = boat.vessel.parts
    problem = boat.sim.trim_problem(motion=hs.STRAIGHT)
    pins = {**boat.pins, p.flap_port.command: 0.02}
    result = problem.solve(pins)
    text = "\n".join(result.health)
    print(text)
    for row in ("force_y", "moment_x", "moment_z"):
        assert f"{row} is" in text
    assert text.count("not symmetric") == 3
    assert "force_x" not in text  # the thrust needed is not a fault
    assert "outside its limits" not in text
    narrow = hs.reference_boat()
    object.__setattr__(narrow.parts.rake, "limits_rad", (-0.005, 0.005))
    craft = boat_craft(narrow)
    result = craft.sim.trim_problem(motion=hs.STRAIGHT).solve(craft.pins)
    rake = result[craft.rake]
    line = [x for x in result.health if "outside its limits" in x]
    assert len(line) == 1 and f"{rake:g}" in line[0] and "(-0.005, 0.005)" in line[0]
    assert abs(rake) > 0.005  # the command is not clipped


def test_a_craft_with_no_free_command(boat: Craft, boat_solved: Solved) -> None:
    """Review Focus 5: the unknowns are the pitch and the surge only; each command is pinned."""
    good = boat_solved.trim
    p = boat.vessel.parts
    pins = {
        hs.flight.pitch: good[hs.flight.pitch],
        p.flap_port.command: 0.0,
        p.flap_stbd.command: 0.0,
        p.yaw.command: 0.0,
    }
    problem = boat.sim.trim_problem(motion=hs.STRAIGHT)
    result = problem.solve(pins, {hs.flight.surge: 5.5})
    print(f"free surge: speed {result[hs.flight.speed]:.4f} m/s, steps {result.steps}")
    assert result[hs.flight.speed] == pytest.approx(SPEED_MS, abs=0.01)
    assert result.role(hs.flight.surge) == "solved"
    assert result.role(hs.flight.speed) == "derived"


def test_a_trim_that_cannot_settle_fails_with_the_ranges(
    boat_solved: Solved, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Review Focus 2: a tolerance 1e-6 times smaller: the march is not settled within the steps
    of 4 wake lengths. The test counts the steps that the engine makes: they are the limit."""
    problem, result = boat_solved.problem, boat_solved.trim
    monkeypatch.setattr(
        TrimProblem, "tolerance", property(lambda self: self._tolerance * 1e-6)  # pyright: ignore
    )
    context = context_of(problem)
    limit = math.ceil(
        4.0 * context.wake_length_m / (float(np.linalg.norm(result.nu[:3])) * context.dt_s)
    )
    counting = Counting(context.engine)
    counted = TrimProblem(dataclasses.replace(context, engine=counting), hs.STRAIGHT, problem.ties)
    with pytest.raises(hs.TrimFailed) as error:
        settle(counted, counting.new_state(), result.nu, result.angles)
    assert counting.steps == limit
    data = error.value.data
    assert set(data["ranges"]) == {"force_z", "moment_y"}  # type: ignore[arg-type]
    assert all(v >= 0.0 for v in data["ranges"].values())  # type: ignore[attr-defined]
    assert data["steps"] == limit and limit > 0


def test_a_fault_in_the_march_fails_the_trim(boat: Craft, boat_solved: Solved) -> None:
    """Review Focus 3: a step with no wrench fails the trim with the health line; no `Trim`."""
    problem = boat_solved.problem
    context = dataclasses.replace(context_of(problem), engine=Fault(context_of(problem).engine, 30))
    broken = TrimProblem(context, hs.STRAIGHT, boat.ties)
    with pytest.raises(hs.TrimFailed) as error:
        broken.solve(boat.pins)
    assert "a test line" in str(error.value)
    assert error.value.data["health"] == ["the engine had a fault: a test line"]


def test_the_result_names_each_role_and_prints(boat: Craft, boat_solved: Solved) -> None:
    result = boat_solved.trim
    p = boat.vessel.parts
    assert result.role(hs.flight.speed) == "pinned"
    assert result.role(hs.flight.pitch) == "solved"
    assert result.role(boat.rake) == "solved"
    assert result.role(p.flap_port.command) == "pinned"
    assert result.role(hs.flight.surge) == "derived"
    assert result.role(hs.flight.heave) == "derived"
    assert result[hs.flight.surge] == pytest.approx(SPEED_MS * math.cos(result[hs.flight.pitch]))
    with pytest.raises(hs.UnknownKeys):
        result[hs.flight.roll]
    text = str(result)
    for handle in result.values:
        assert str(handle) in text
    for row in hs.rows:
        assert f"row {row}" in text
    assert "conditioning" in text and "weakest unknown" in text
    assert result.made_by["simulator"] == boat.sim.id
    assert result.made_by["engine"] == "warp-fp32"
    assert set(result.buoyancy_of) <= set(boat.vessel.part_names())
    assert result.buoyancy_n == pytest.approx(sum(result.buoyancy_of.values()))
    assert result.weight_n == pytest.approx(boat_solved.problem.weight_n)
    assert len(result.health) == len(set(result.health))
