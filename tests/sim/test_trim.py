"""The trim: stage 2 on one settled march, the fall back and the result (design 19.32).

The tests run the GPU engine (the default) on the reference boat and on the MiniPOC. They have
the marker `gpu`: with no CUDA device they fail, they do not skip (decision 13). One simulator of
each craft is shared by the tests of this module. A trim of the boat costs about 2 s.
"""

import dataclasses
import math
import re
from typing import Any

import numpy as np
import pytest
from flight_craft import with_parts
from trim_craft import (
    SPEED_MS,
    Counting,
    Fault,
    Solved,
    TrimSetup,
    boat_craft,
    minipoc_craft,
    propelled_boat,
    values,
)
from trim_craft import solve as _solve

import hydrosandbox as hs
from hydrosandbox.sim import trim as trim_module
from hydrosandbox.sim.simulator import TRIM_IDS
from hydrosandbox.sim.trim import (
    ROW_ORDER,
    TRIM_HEIGHT_PINNED_KIND,
    TRIM_NOT_SYMMETRIC_KIND,
    TRIM_OUTSIDE_LIMITS_KIND,
    TrimProblem,
    context_of,
    settle,
)

pytestmark = pytest.mark.gpu

BOAT_PITCH_DEG = 1.167  # design 19.32: the probe, the weight only
BOAT_RAKE_DEG = -0.597
BOAT_THRUST_N = 13.7
ANGLE_BAND_DEG = 0.01
THRUST_BAND_N = 0.5
# Measured with the buoyancy as built (2026-11-27; see the task report).
BUOYANT_BOAT = (1.0756, -0.6540, 13.119)
# The MiniPOC with its open-water record and no viscous record (Task 11 of the plan
# `2026-11-27-force-balance`): pitch, rake (deg), shaft speed (rev/s). With the stand-in thrust
# it was (-2.7056, 1.6328). The two thrusts (3.91 N each) act 0.425 m below the origin: a
# nose-up moment of 3.32 N m. The 2x2 Jacobian of the old trim (force_z, moment_y over pitch
# and rake) gives a move of -0.0221 deg and +0.1129 deg for that moment; the trim moves by
# -0.0221 deg and +0.1130 deg.
MINIPOC = (-2.7278, 1.7458, 40.48)
SHAFT_BAND_REVPS = 0.02  # the band of `tests/sim/test_trim_force_x.py`


@pytest.fixture(scope="module")
def boat() -> TrimSetup:
    return boat_craft()


@pytest.fixture(scope="module")
def minipoc() -> TrimSetup:
    return minipoc_craft()


@pytest.fixture(scope="module")
def boat_solved(boat: TrimSetup) -> Solved:
    return _solve(boat)


@pytest.fixture(scope="module")
def minipoc_solved(minipoc: TrimSetup) -> Solved:
    return _solve(minipoc)


def _new_march_rows(solved: Solved) -> np.ndarray:
    """The six rows of a NEW state marched at the point of the trim until it is settled."""
    problem, result = solved.problem, solved.trim
    engine = context_of(problem).engine
    settled = settle(problem, engine.new_state(), result.nu, result.angles)
    return problem.residual(settled.wrench, values(result))


def result_has_buoyancy(result: hs.Trim, part: Any) -> bool:
    try:
        result.buoyancy_of(part)
    except hs.UnknownKeys:
        return False
    return True


def _deg(value: float) -> float:
    return math.degrees(value)


def test_the_settled_trim_holds_in_a_new_march(
    boat: TrimSetup, boat_solved: Solved, minipoc: TrimSetup, minipoc_solved: Solved,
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
        solved_rows = [ROW_ORDER.index(row) for row in solved.problem.solved_rows]
        assert solved_rows == ([0, 2, 4] if craft is minipoc else [2, 4])
        assert np.all(np.abs(rows[solved_rows]) <= solved.problem.tolerance[solved_rows])
        print(
            f"{craft.craft.name}: pitch {_deg(result[pitch]):.4f} rake "
            f"{_deg(result[craft.rake]):.4f} deg, thrust {result.thrust_needed_n:.3f} N, "
            f"steps {result.steps}, corrections {result.corrections}, fall back "
            f"{result.fall_back}, solve {solved.wall_s:.2f} s, rows {rows.tolist()}, "
            f"W {result.weight_n:.4f} N, B {result.buoyancy_n:.4f} N"
        )
        assert _deg(result[pitch]) == pytest.approx(expected[0], abs=ANGLE_BAND_DEG)
        assert _deg(result[craft.rake]) == pytest.approx(expected[1], abs=ANGLE_BAND_DEG)
    shaft = minipoc.craft.part("prop_port", hs.Propeller).command
    assert minipoc_solved.trim[shaft] == pytest.approx(MINIPOC[2], abs=SHAFT_BAND_REVPS)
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


def test_two_rows_with_no_record(boat: TrimSetup, boat_solved: Solved) -> None:
    """Design 19.36: a vessel with no open-water record keeps the two rows of today, the shaft
    command is not an unknown, the thrust needed is the stand-in thrust and the shaft speed of
    the trim is 0. The values of `BUOYANT_BOAT` do not change (also
    `test_the_settled_trim_holds_in_a_new_march`)."""
    problem, result = boat_solved.problem, boat_solved.trim
    motor = boat.craft.part("prop", hs.Propeller)
    assert problem.solved_rows == (hs.rows.force_z, hs.rows.moment_y)
    assert motor.command not in problem.candidates
    assert result.speeds == {motor.speed: 0.0}
    assert boat.sim.command(result)[motor.command] == 0.0
    assert boat.sim.thrust_of(result) == {hs.rows.force_x: result.thrust_needed_n}
    assert _deg(result[hs.flight.pitch]) == pytest.approx(BUOYANT_BOAT[0], abs=ANGLE_BAND_DEG)
    assert _deg(result[boat.rake]) == pytest.approx(BUOYANT_BOAT[1], abs=ANGLE_BAND_DEG)
    assert result.thrust_needed_n == pytest.approx(BUOYANT_BOAT[2], abs=THRUST_BAND_N)


def test_the_fall_back_gives_the_same_trim(
    boat: TrimSetup, boat_solved: Solved, monkeypatch: pytest.MonkeyPatch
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
    lines = boat_solved.trim.health_lines
    print(boat_solved.trim.health)
    assert not [line for line in lines if "force_x" in line.subject]
    assert not [line for line in lines if line.kind == TRIM_NOT_SYMMETRIC_KIND]


def test_a_correction_that_looks_like_degrees_fails_the_trim(
    boat: TrimSetup, boat_solved: Solved, monkeypatch: pytest.MonkeyPatch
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
    assert str(data["reason"]).startswith("the trim diverged: the iterate has ")  # item 12
    assert {"values", "rows", "history"} <= set(data)
    assert str(boat.rake) in data["values"]  # type: ignore[operator]


def test_the_health_lines(boat: TrimSetup) -> None:
    """Design test 7: a servo with limits of 0.005 rad gives the line with the value and the
    limits; one flap at 0.02 rad and the other at 0 give the lines of the rows that are not
    solved."""
    problem = boat.sim.trim_problem(motion=hs.STRAIGHT)
    pins = {**boat.pins, boat.craft.thing("flap_port", hs.Flap).command: 0.02}
    result = problem.solve(pins)
    print("\n".join(result.health))
    # The thrust needed is not a fault: no line names `force_x`.
    assert not [line for line in result.health_lines if "force_x" in line.subject]
    assert TRIM_OUTSIDE_LIMITS_KIND not in {line.kind for line in result.health_lines}
    # Row A70 of design 19.46: one line for each row that is not symmetric; the subject is the
    # row, the number the distance past the tolerance.
    rows = [line for line in result.health_lines if line.kind == TRIM_NOT_SYMMETRIC_KIND]
    assert sorted(line.subject for line in rows) == [("force_y",), ("moment_x",), ("moment_z",)]
    for line in rows:
        row = getattr(hs.rows, line.subject[0])
        left, tol = result.row_left(row), result.tolerance_of(row)
        assert line.number == abs(left) - tol
        # The words typed here are the guard of the words of the row (no gate case makes it).
        assert line.text == (f"{row} is {left:g}, above its tolerance {tol:g}: the craft or its "
                             "commands are not symmetric; this motion cannot trim it")
    # The reference boat with the travel of the rake joint 0.005 rad (in its document: the rake
    # joint is the parent of the yaw joint that carries the elevator and the rudder).
    doc = hs.to_document(hs.reference_boat())
    for part in doc["parts"]:
        if part.get("on") is not None:
            part["on"]["parent"]["limits_rad"] = [-0.005, 0.005]
    narrow = hs.from_document(doc)
    assert narrow.thing("rake", hs.Joint).limits_rad == (-0.005, 0.005)
    craft = boat_craft(narrow)
    result = craft.sim.trim_problem(motion=hs.STRAIGHT).solve(craft.pins)
    rake = result[craft.rake]
    # Row A68: one line; the subject is the thing, the number the distance past the limit. The
    # value and the limits are in the words only (decision 2).
    (limit,) = [x for x in result.health_lines if x.kind == TRIM_OUTSIDE_LIMITS_KIND]
    # The words typed here are the guard of the words of the row; the value is in the words only.
    assert limit.text == (f"the command of rake is {rake:g} rad, outside its limits (-0.005, "
                          "0.005) rad; the trim does not clip it")
    assert abs(rake) > 0.005  # the command is not clipped
    assert limit.subject == ("rake",) and limit.number == pytest.approx(abs(rake) - 0.005)


def test_a_trim_with_a_propeller_speed_outside_its_limits_gives_its_line() -> None:
    """The propelled boat (an open-water record, no tables) with the travel of its propeller
    speed 0 to 40 rev/s: the trim solves the shaft speed (44.6 rev/s, measured) and gives the
    line with the value and the limits; it does not clip the speed."""
    boat = propelled_boat()
    prop = dataclasses.replace(boat.part("prop", hs.Propeller), limits_revps=(0.0, 40.0))
    craft = boat_craft(with_parts(boat, prop=prop))
    result = craft.sim.trim_problem(motion=hs.STRAIGHT).solve(craft.pins)
    speed = result.speeds[prop.speed]
    # Row A69: one line of the kind of row A68, the subject the propeller. The value and the
    # limits are in the words only (decision 2).
    (limit,) = [x for x in result.health_lines if x.kind == TRIM_OUTSIDE_LIMITS_KIND]
    # The words typed here are the guard of the words of the row (no gate case makes it).
    assert limit.text == (f"the command of {prop.name} is {speed:g} rev/s, outside its limits "
                          "(0, 40) rev/s; the trim does not clip it")
    assert speed > 40.0  # the speed is not clipped
    assert limit.subject == (prop.name,) and limit.number == pytest.approx(speed - 40.0)


def test_a_free_surge_with_the_rake_free(boat: TrimSetup, boat_solved: Solved) -> None:
    """The pitch is pinned at its trim value; the unknowns are the rake and the surge."""
    good = boat_solved.trim
    pins = {
        hs.flight.pitch: good[hs.flight.pitch],
        boat.craft.thing("flap_port", hs.Flap).command: 0.0,
        boat.craft.thing("flap_stbd", hs.Flap).command: 0.0,
        boat.craft.thing("yaw", hs.Joint).command: 0.0,
    }
    problem = boat.sim.trim_problem(motion=hs.STRAIGHT)
    result = problem.solve(pins, {hs.flight.surge: 5.5})
    print(f"free surge: speed {result[hs.flight.speed]:.4f} m/s, steps {result.steps}")
    assert result[hs.flight.speed] == pytest.approx(SPEED_MS, abs=0.01)
    assert result.role(hs.flight.surge) == "solved"
    assert result.role(hs.flight.speed) == "derived"


def test_a_craft_with_no_free_command(boat: TrimSetup, boat_solved: Solved) -> None:
    """Review Focus 5: each command is pinned at its trim value; the unknowns are the pitch and
    the surge (guess 5.5 m/s and the pitch of the trim). The speed is not pinned."""
    good = boat_solved.trim
    pins = {
        boat.rake: good[boat.rake],
        boat.craft.thing("flap_port", hs.Flap).command: 0.0,
        boat.craft.thing("flap_stbd", hs.Flap).command: 0.0,
        boat.craft.thing("yaw", hs.Joint).command: 0.0,
    }
    problem = boat.sim.trim_problem(motion=hs.STRAIGHT)
    result = problem.solve(pins, {hs.flight.surge: 5.5, hs.flight.pitch: good[hs.flight.pitch]})
    print(f"no free command: speed {result[hs.flight.speed]:.4f} m/s, pitch "
          f"{_deg(result[hs.flight.pitch]):.4f} deg, steps {result.steps}")
    assert result[hs.flight.speed] == pytest.approx(SPEED_MS, abs=0.01)
    assert _deg(result[hs.flight.pitch]) == pytest.approx(BUOYANT_BOAT[0], abs=ANGLE_BAND_DEG)
    assert result.role(hs.flight.pitch) == "solved" and result.role(hs.flight.surge) == "solved"
    assert result.role(boat.rake) == "pinned"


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
    assert set(data["ranges"]) == {str(row) for row in hs.rows}  # type: ignore[arg-type]
    assert all(v >= 0.0 for v in data["ranges"].values())  # type: ignore[attr-defined]
    assert data["steps"] == limit and limit > 0


def test_a_fault_in_the_march_fails_the_trim(boat: TrimSetup, boat_solved: Solved) -> None:
    """Review Focus 3: a step with no wrench fails the trim with the health line; no `Trim`."""
    problem = boat_solved.problem
    context = dataclasses.replace(context_of(problem), engine=Fault(context_of(problem).engine, 30))
    broken = TrimProblem(context, hs.STRAIGHT, boat.ties)
    with pytest.raises(hs.TrimFailed) as error:
        broken.solve(boat.pins)
    assert "a test line" in str(error.value)
    assert error.value.data["health"] == ["the engine had a fault: a test line"]


def test_the_result_names_each_role_and_prints(boat: TrimSetup, boat_solved: Solved) -> None:
    result = boat_solved.trim
    assert result.role(hs.flight.speed) == "pinned"
    assert result.role(hs.flight.pitch) == "solved"
    assert result.role(boat.rake) == "solved"
    assert result.role(boat.craft.thing("flap_port", hs.Flap).command) == "pinned"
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
    assert re.search(r"^pitch: \S+ rad \(solved\)$", text, re.MULTILINE)
    assert re.search(r"^speed: \S+ m/s \(pinned\)$", text, re.MULTILINE)
    assert re.search(r"^row force_z: \S+ N \(tolerance \S+ N\)$", text, re.MULTILINE)
    assert re.search(r"^row moment_y: \S+ N m \(tolerance \S+ N m\)$", text, re.MULTILINE)
    assert "conditioning" in text and "weakest unknown" in text
    # Ruling Y2 of stage 4: the ids of TRIM_IDS in order, no simulator id, the platform.
    assert tuple(result.made_by) == TRIM_IDS and "simulator" not in result.made_by
    assert result.made_by["platform"] == boat.sim.platform
    assert result.made_by["engine"] == "warp-fp32"
    # Task 7 (design 6.7): the layers of the craft that a trim reads: all but actuation, sensors.
    ids = boat.craft.ids
    assert {key: result.made_by[key] for key in ("shape", "mechanism", "mass", "propulsion")} == {
        "shape": ids.shape, "mechanism": ids.mechanism, "mass": ids.mass,
        "propulsion": ids.propulsion}
    assert not {"actuation", "sensors", "vessel"} & set(result.made_by)
    assert result.made_by["code"] == hs.code_id() and "version" not in result.made_by
    lofted = [part for part in boat.craft.parts if result_has_buoyancy(result, part)]
    assert lofted
    assert result.buoyancy_n == pytest.approx(sum(result.buoyancy_of(part) for part in lofted))
    assert result.weight_n == pytest.approx(boat_solved.problem.weight_n)
    assert len(result.health) == len(set(result.health))


def test_a_row_and_a_part_are_read_by_handle(boat: TrimSetup, boat_solved: Solved) -> None:
    """`row_left`, `tolerance_of` and `buoyancy_of` take handles and parts (ruling T9). A part
    that has no buoyancy (a servo) gives `UnknownKeys`, as `LoadsView.of` does for a part that has
    no loads; so does a text and a handle that is not a row."""
    result, problem = boat_solved.trim, boat_solved.problem
    for index, row in enumerate(hs.rows):
        assert result.tolerance_of(row) == problem.tolerance[index]
        assert abs(result.row_left(row)) < 100.0
    for row in (hs.rows.force_z, hs.rows.moment_y):
        assert abs(result.row_left(row)) <= result.tolerance_of(row)
    with pytest.raises(hs.UnknownKeys) as error:
        result.row_left(hs.flight.pitch)  # type: ignore[arg-type]
    assert error.value.data["keys"] == [str(hs.flight.pitch)]
    with pytest.raises(hs.UnknownKeys) as error:
        result.tolerance_of(hs.Quantity("nothing", unit="N"))
    assert error.value.data["keys"] == ["nothing"]
    assert result.buoyancy_of(boat.craft.part("front_foil", hs.Foil)) > 0.0
    with pytest.raises(hs.UnknownKeys) as error:
        result.buoyancy_of(boat.craft.thing("rake", hs.Joint))  # a servo: no loft
    assert error.value.data["keys"] == [boat.craft.thing("rake", hs.Joint).name]
    with pytest.raises(hs.UnknownKeys):
        result.buoyancy_of("front_foil")  # type: ignore[arg-type]
    for name in ("rows_left", "tolerance"):
        assert not hasattr(result, name)


def test_buoyancy_of_refuses_a_thing_with_the_name_of_a_part(monkeypatch) -> None:
    """A craft has a foil `elevator` with a flap `elevator`: the flap is not the foil, so it
    has no buoyancy. No solve: the lookup of `Trim.buoyancy_of` on a stand-in trim of this craft
    (re-review of the fix round of Task 8)."""
    af = hs.Airfoil.naca4("0012")
    flap = hs.Flap("elevator", 0.75, limits_rad=(-0.2, 0.2))
    foil = hs.Foil("elevator", sections=(hs.Section((-0.8, -0.3, 0.6), 0.08, af),
                                         hs.Section((-0.8, 0.3, 0.6), 0.08, af)), flaps=(flap,))
    craft = hs.Craft("c", [foil], body=hs.Body(70.0, (0.0, 0.0, 0.0), gyradius_m=(0.5, 0.8, 0.8)))
    monkeypatch.setattr(trim_module, "context_of", lambda problem: problem)
    stand_in = type("StandIn", (), {"_problem": type("Context", (), {"craft": craft})(),
                                    "_buoyancy_of": {"elevator": 12.5}})()
    assert hs.Trim.buoyancy_of(stand_in, craft.part("elevator")) == 12.5  # pyright: ignore[reportArgumentType]
    assert hs.Trim.buoyancy_of(stand_in, foil) == 12.5  # pyright: ignore[reportArgumentType]
    with pytest.raises(hs.UnknownKeys, match="not the part 'elevator' of the craft"):
        hs.Trim.buoyancy_of(stand_in, craft.thing("elevator", hs.Flap))  # pyright: ignore[reportArgumentType]


def test_the_arrays_of_a_trim_are_read_only_copies(boat_solved: Solved) -> None:
    """A write on the result raises, and the tolerance of the problem does not change (I3)."""
    result, problem = boat_solved.trim, boat_solved.problem
    before = problem.tolerance
    for array in (result.nu, result.weight_at_m, result._rows_left, result._tolerance):  # pyright: ignore
        assert not array.flags.writeable
        with pytest.raises(ValueError):
            array[0] = 1.0
    assert not np.shares_memory(result._tolerance, problem._tolerance)  # pyright: ignore
    assert np.array_equal(problem.tolerance, before)
    assert np.array_equal(problem._tolerance, before)  # pyright: ignore


def test_the_roles_no_effect_and_derived(boat: TrimSetup, minipoc_solved: Solved) -> None:
    """A pinned height and a pinned shaft command have the role "no effect"; the height has the
    health line "no effect in unbounded water". A tied command has the role "derived"."""
    pins = {**boat.pins, hs.flight.height: 0.4, boat.craft.part("prop", hs.Propeller).command: 0.3}
    result = boat.sim.trim_problem(motion=hs.STRAIGHT).solve(pins)
    assert result.role(hs.flight.height) == "no effect"
    assert result.role(boat.craft.part("prop", hs.Propeller).command) == "no effect"
    assert result.speeds == {boat.craft.part("prop", hs.Propeller).speed: 0.3}  # the pinned value (19.34: `sim.command`)
    assert "height is pinned: no effect in unbounded water" in result.health
    assert [line.subject for line in result.health_lines
            if line.kind == TRIM_HEIGHT_PINNED_KIND] == [("height",)]  # row A71
    tied = minipoc_solved.trim
    q = tied.role  # the MiniPOC ties its starboard commands to the port ones
    for handle, target in minipoc_solved.problem.ties.items():
        assert q(handle) == "derived" and tied[handle] == tied[target]


def test_a_pitch_in_degrees_names_its_handle(boat: TrimSetup) -> None:
    """A pitch pinned or guessed at 5 gives `LooksLikeDegrees` that names `pitch`, at once."""
    problem = boat.sim.trim_problem(motion=hs.STRAIGHT)
    pinned = {boat.craft.thing("flap_port", hs.Flap).command: 0.0, boat.craft.thing("flap_stbd", hs.Flap).command: 0.0, boat.craft.thing("yaw", hs.Joint).command: 0.0}
    with pytest.raises(hs.LooksLikeDegrees) as error:
        problem.solve({**pinned, hs.flight.pitch: 5.0}, {hs.flight.surge: 5.5})
    assert error.value.data["keys"] == [str(hs.flight.pitch)]
    with pytest.raises(hs.LooksLikeDegrees) as error:
        problem.solve(boat.pins, {hs.flight.pitch: 5.0})
    assert error.value.data["keys"] == [str(hs.flight.pitch)]


def test_a_speed_or_a_surge_at_or_below_zero_is_refused(boat: TrimSetup) -> None:
    """A pinned speed, a pinned surge or a guess of the surge at or below 0 gives `IllPosedTrim`
    with its handle, before any solve."""
    problem = boat.sim.trim_problem(motion=hs.STRAIGHT)
    pinned = {boat.craft.thing("flap_port", hs.Flap).command: 0.0, boat.craft.thing("flap_stbd", hs.Flap).command: 0.0, boat.craft.thing("yaw", hs.Joint).command: 0.0}
    for speed in (0.0, -6.0):
        with pytest.raises(hs.IllPosedTrim) as error:
            problem.solve({**boat.pins, hs.flight.speed: speed})
        assert error.value.data["keys"] == [str(hs.flight.speed)]
    with pytest.raises(hs.IllPosedTrim) as error:
        problem.solve({**pinned, hs.flight.pitch: 0.02}, {hs.flight.surge: 0.0})
    assert error.value.data["keys"] == [str(hs.flight.surge)]
    with pytest.raises(hs.IllPosedTrim) as error:
        problem.solve({**pinned, hs.flight.surge: -1.0, boat.craft.thing("rake", hs.Joint).command: 0.0})
    assert error.value.data["keys"] == [str(hs.flight.surge)]


def test_a_singular_fall_back_jacobian_fails_the_trim(
    boat: TrimSetup, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A fall back Jacobian that is singular gives `TrimFailed` with its data, not `LinAlgError`.
    The factor is huge so that the fall back runs after the first correction."""
    monkeypatch.setattr(trim_module, "FALL_BACK_FACTOR", 1e9)
    monkeypatch.setattr(
        trim_module, "settled_jacobian", lambda *args: (np.zeros((2, 2)), 0, ())
    )
    with pytest.raises(hs.TrimFailed) as error:
        _solve(boat)
    assert "singular" in str(error.value)
    assert {"values", "rows", "history"} <= set(error.value.data)


def _flaps_free_problem(boat: TrimSetup) -> tuple[TrimProblem, dict[hs.Handle, float]]:
    problem = boat.sim.trim_problem(motion=hs.STRAIGHT)
    pins = {
        hs.flight.speed: SPEED_MS,
        hs.flight.pitch: 0.02,
        boat.craft.thing("rake", hs.Joint).command: 0.0,
        boat.craft.thing("yaw", hs.Joint).command: 0.0,
    }
    return problem, pins


def test_two_flaps_free_are_rank_deficient_on_the_fp32_engine(boat: TrimSetup) -> None:
    """Design test 6 on the default engine: the two flap commands free with no tie (the speed, the
    pitch and each other command pinned) give `RankDeficient` that names the two commands, as on
    the reference engine (`tests/sim/test_trim_problem.py`). With the tolerance 1e-9 of before
    this case ended in `TrimFailed` on the fp32 engine (the ratio is 1.57e-6); Denis chose 1e-4
    on 2026-11-27 (design 19.35, probe 2)."""
    problem, pins = _flaps_free_problem(boat)
    with pytest.raises(hs.RankDeficient) as rank:
        problem.solve(pins)
    for name in ("flap_port_cmd", "flap_stbd_cmd"):
        assert name in str(rank.value) and name in str(rank.value.data["undetermined"])


def test_the_rank_ratios_are_far_from_the_tolerance(boat: TrimSetup, boat_solved: Solved) -> None:
    """The margins of the rank tolerance on the fp32 engine (design 19.35 item 8, probe 2): the
    ratio of the singular values of the two flap columns (rank-deficient: fp32 noise) is more than
    a decade below the tolerance. The 3 times allowance for noise is dropped (Denis, ruling A of
    2026-12-11). Measured: 4.719e-6 with fast math V1 (21 times below the tolerance), 3.865e-6
    before it, 1.5675e-6 on 2026-11-27. The ratio of the sound trim of the boat (measured 0.213)
    is more than two decades above the tolerance."""
    problem, pins = _flaps_free_problem(boat)
    free = (boat.craft.thing("flap_port", hs.Flap).command, boat.craft.thing("flap_stbd", hs.Flap).command)
    at = {**pins, free[0]: 0.0, free[1]: 0.0}
    jacobian = trim_module.straight_jacobian(problem, at, free)
    scaled = trim_module._scaled(problem, jacobian, at, free, [2, 4])  # pyright: ignore
    sigma = np.linalg.svd(scaled, compute_uv=False)
    ratio = float(sigma[-1] / sigma[0])
    print(f"singular values {sigma.tolist()}, ratio {ratio:.4e}")
    assert ratio < 0.1 * trim_module.RANK_TOLERANCE
    print(f"conditioning of the sound trim {boat_solved.trim.conditioning:.4f}")
    assert boat_solved.trim.conditioning > 100.0 * trim_module.RANK_TOLERANCE
