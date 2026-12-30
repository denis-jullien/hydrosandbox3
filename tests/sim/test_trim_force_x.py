"""The trim with the drag terms and the row of the force along x (design 19.36, "The trim";
design 19.32).

A vessel with a propeller that has an `OpenWater` record has three solved rows: `force_x`,
`force_z` and `moment_y`; the shaft command is an unknown. The propelled boat of
`tests/trim_craft.py` is the reference boat with the cubics of Task 6 on its propeller and the
tables of `tests/data/tables/boat`. The tests run the GPU engine (marker `gpu`).

The thrust and the drag terms at a trim point are made again here by other paths than the trim:
`propeller_loads`, `appendage_loads`, the statics of `sim.statics` and a march of a copy of the
settled flow state.
"""

import dataclasses
import math
from typing import Any

import numpy as np
import pytest
from trim_craft import (
    SPEED_MS,
    Solved,
    TrimSetup,
    boat_craft,
    boat_solve,
    minipoc_craft,
    propelled_boat_craft,
    twin_boat,
)
from trim_craft import solve as _solve

import hydrosandbox as hs
from hydrosandbox.definition.craft import frame_tree_of
from hydrosandbox.health import HealthLine, Kind
from hydrosandbox.sim.appendages import appendage_loads, appendages
from hydrosandbox.sim.propulsion import propeller_items, propeller_loads
from hydrosandbox.sim.statics import buoyancy_wrench, masses, volumes, weight_wrench
from hydrosandbox.sim.trim import WINDOW, TrimProblem, context_of, flow_state_of
from hydrosandbox.sim.validity import SECTION_FLAP_KIND, SECTION_REYNOLDS_KIND, SECTION_STALL_KIND
from hydrosandbox.sim.water import Calm

pytestmark = pytest.mark.gpu

ANGLE_BAND_DEG = 0.01
SHAFT_BAND_REVPS = 0.02
# Measured on the GPU engine: pitch (deg), rake command (deg), shaft speed (rev/s). Since
# 2026-12-08 with the lift factors (the default `lift="factors"`, decision D1 of the lift
# corrections; the record `docs/validation/stage2a.json`, item 17). With the lift of the lattice
# (2026-11-28; the report of Task 8 of the plan `2026-11-27-force-balance`) they were
# (1.2285, -1.2191, 60.73) tripped and (1.1587, -0.9599, 54.10) free.
TRIPPED = (1.7499, -1.6141, 60.68)
FREE = (0.9612, -0.8188, 54.12)
# The MiniPOC with its tables and its open-water record, measured as above: pitch (deg), rake
# command (deg), shaft speed (rev/s). With the lift of the lattice (Task 11): (-2.7504, 1.9626,
# 56.06) tripped and (-2.7435, 1.8998, 52.50) free. The probe of design 19.36 (no junction term):
# 55.3 rev/s tripped, 51.9 rev/s free.
# Since 2026-12-30 with the moment, the side force and the flow of the pods (pods design). Before:
# (-2.1109, 1.5504, 55.99) tripped and (-2.7068, 1.7117, 52.50) free.
MINIPOC_TRIPPED = (-1.7684, 1.2800, 56.58)
MINIPOC_FREE = (-2.2895, 1.3692, 53.29)
# The boat with the tripped tables and no open-water record: the thrust needed (N), measured as
# above. The comparison: 13.12 N (the lattice) + 49.50 N (the section drag of Task 7 at the trim
# point of today) + 0.85 N (the two junctions) = 63.47 N. The build gives 0.44 N (0.70 %) more:
# the section drag acts about 0.45 m below the body origin, so its moment (about -22 N m, nose
# down) moves the trim point (pitch 1.0756 to 1.2285 deg, rake -0.6540 to -1.2191 deg). There
# the lattice and the statics need 13.50 N and the section drag is 49.57 N. Those values are of
# the lift of the lattice (63.91 N). Since 2026-12-08 with the lift factors (decision D1 of the
# lift corrections) the build gives 63.72 N at pitch 1.7499 deg, rake -1.6141 deg; the
# comparison stays that of the lattice.
VISCOUS_THRUST_N = 63.72
THRUST_BAND_N = 0.05
COMPARISON_N = 13.12 + 49.50 + 0.85
# The stall case: the two flaps at the lower limit of their servo (-20 deg) and the speed pinned
# at 3.5 m/s. At 6 m/s and at 4 m/s the trim holds the lift coefficient of the foil below the
# branch of its table also with the flaps at -0.35 rad (measured): there is no stall line.
STALL_FLAP_RAD = -0.35
STALL_SPEED_MS = 3.5
SECTION_KINDS = (SECTION_STALL_KIND, SECTION_REYNOLDS_KIND, SECTION_FLAP_KIND)
"""The kinds of the lines of the section tables (`DragCheck`)."""


@pytest.fixture(scope="module")
def tripped() -> TrimSetup:
    return propelled_boat_craft()


@pytest.fixture(scope="module")
def free() -> TrimSetup:
    return propelled_boat_craft(transition="free")


@pytest.fixture(scope="module")
def tripped_solved(tripped: TrimSetup) -> Solved:
    return _solve(tripped)


@pytest.fixture(scope="module")
def free_solved(free: TrimSetup) -> Solved:
    return _solve(free)


def _terms(craft: TrimSetup, solved: Solved) -> dict[str, np.ndarray]:
    """The wrench terms (6,) at the point of the trim, each by its own path: the lattice and
    the section drag as the mean of `WINDOW` steps of a copy of the settled flow state, the
    junctions and the pods (`appendage_loads`), the propellers (`propeller_loads`) and the
    statics (`sim.statics`)."""
    trim, problem = solved.trim, solved.problem
    context = context_of(problem)
    sim, vessel = craft.sim, craft.craft
    lay = sim.layout
    state = context.engine.copy_state(flow_state_of(trim))
    wired = {s: v for s, v in trim.angles.items() if s in problem.wired}
    lattice, section = [], []
    for _ in range(WINDOW):
        out = context.engine.step(state, trim.nu, wired, Calm(None))
        assert out.drag is not None  # the solve has section tables
        lattice.append(np.asarray(out.part_wrench, dtype=np.float64).sum(axis=0))
        section.append(np.asarray(out.drag.part_wrench, dtype=np.float64).sum(axis=0))
    joints = {s: float(trim.angles.get(s, 0.0)) for s in lay.joint_signals}
    record = sim.solve
    assert record.tables is not None
    loads = appendage_loads(
        appendages(vessel, sim.mesh, lay), lay.frames, trim.nu, joints, record, 1025.0
    )
    props, _ = propeller_loads(propeller_items(vessel), frame_tree_of(vessel), trim.nu, dict(trim.angles), trim.speeds, 1025.0)
    pitch = trim[hs.flight.pitch]
    statics = weight_wrench(masses(vessel, trim.angles), 0.0, pitch) + buoyancy_wrench(
        volumes(vessel, sim.mesh, trim.angles), 0.0, pitch, 1025.0
    )
    return {
        "lattice": np.mean(lattice, axis=0),
        "section": np.mean(section, axis=0),
        "junction": loads.junction_wrench.sum(axis=0),
        "pod": loads.pod_wrench.sum(axis=0),
        "propeller": sum((load.wrench_body for load in props), np.zeros(6)),
        "statics": statics,
        "thrust": np.array([sum(load.thrust_n for load in props)]),
    }


def test_three_rows_with_an_open_water_record(tripped: TrimSetup) -> None:
    """The record gives the row `force_x`; the shaft command is the last candidate."""
    problem = tripped.sim.trim_problem(motion=hs.STRAIGHT)
    assert problem.solved_rows == (hs.rows.force_x, hs.rows.force_z, hs.rows.moment_y)
    assert problem.candidates == (
        hs.flight.pitch,
        hs.flight.surge,
        tripped.craft.thing("flap_port", hs.Flap).command,
        tripped.craft.thing("flap_stbd", hs.Flap).command,
        tripped.craft.thing("rake", hs.Joint).command,
        tripped.craft.thing("yaw", hs.Joint).command,
        tripped.craft.part("prop", hs.Propeller).command,
    )


@pytest.mark.parametrize("setting", ["tripped", "free"])
def test_the_trim_of_the_propelled_boat(setting: str, request: pytest.FixtureRequest) -> None:
    """The speed is pinned at 6 m/s: the pitch, the rake and the shaft speed are solved. The
    thrust of the propeller at the trim point is the drag of the craft there."""
    craft: TrimSetup = request.getfixturevalue(setting)
    solved: Solved = request.getfixturevalue(f"{setting}_solved")
    trim, sim = solved.trim, craft.sim
    motor = craft.craft.part("prop", hs.Propeller)
    for row in (hs.rows.force_x, hs.rows.force_z, hs.rows.moment_y):
        assert abs(trim.row_left(row)) <= trim.tolerance_of(row)
    shaft = trim[motor.command]
    assert trim.role(motor.command) == "solved"
    assert trim.speeds == {motor.speed: shaft}
    low, high = motor.limits_revps
    assert low < shaft <= high and shaft > 0.0
    assert math.isnan(trim.thrust_needed_n)
    assert sim.thrust_of(trim) == {}
    assert sim.command(trim)[motor.command] == shaft
    terms = _terms(craft, solved)
    drag = -sum(terms[k][0] for k in ("lattice", "section", "junction", "pod", "statics"))
    thrust = float(terms["thrust"][0])
    tolerance = trim.tolerance_of(hs.rows.force_x)
    print(
        f"{setting}: pitch {math.degrees(trim[hs.flight.pitch]):.4f} deg, rake "
        f"{math.degrees(trim[craft.rake]):.4f} deg, shaft {shaft:.4f} rev/s, thrust "
        f"{thrust:.4f} N, drag {drag:.4f} N (lattice {-terms['lattice'][0]:.4f}, section "
        f"{-terms['section'][0]:.4f}, junction {-terms['junction'][0]:.4f}, pod "
        f"{-terms['pod'][0]:.4f}, statics {-terms['statics'][0]:.4f}) N, thrust - drag "
        f"{thrust - drag:.3g} N (tolerance {tolerance:.3g} N), rows left "
        f"{[trim.row_left(r) for r in hs.rows]}, steps {trim.steps}, corrections "
        f"{trim.corrections}, fall back {trim.fall_back}, solve {solved.wall_s:.2f} s, "
        f"conditioning {trim.conditioning:.4g} ({trim.weakest}), stage 1 "
        f"{ {str(h): v for h, v in trim.straight_wake.items()} }"
    )
    np.testing.assert_allclose(terms["propeller"][0], thrust, rtol=1e-12)
    # The drag of the craft in body axes: the terms along x of the flow, the appendages and the
    # statics (at the pitch of the trim, the weight and the lattice force have a part along x).
    assert abs(thrust - drag) <= tolerance
    expected = TRIPPED if setting == "tripped" else FREE
    assert math.degrees(trim[hs.flight.pitch]) == pytest.approx(expected[0], abs=ANGLE_BAND_DEG)
    assert math.degrees(trim[craft.rake]) == pytest.approx(expected[1], abs=ANGLE_BAND_DEG)
    assert shaft == pytest.approx(expected[2], abs=SHAFT_BAND_REVPS)


def test_the_free_setting_needs_a_lower_shaft_speed(
    tripped_solved: Solved, free_solved: Solved, tripped: TrimSetup
) -> None:
    """The free tables give less section drag: the shaft turns slower."""
    motor = tripped.craft.part("prop", hs.Propeller)
    assert free_solved.trim[motor.command] < tripped_solved.trim[motor.command]


def test_the_shaft_pinned_and_the_surge_free_gives_the_speed_back(
    tripped: TrimSetup, tripped_solved: Solved
) -> None:
    """The shaft is pinned at the value of the trim at 6 m/s and the surge is free (guess
    5.5 m/s): the trim finds 6 m/s again."""
    shaft = tripped_solved.trim[tripped.craft.part("prop", hs.Propeller).command]
    pins = {
        tripped.craft.thing("flap_port", hs.Flap).command: 0.0,
        tripped.craft.thing("flap_stbd", hs.Flap).command: 0.0,
        tripped.craft.thing("yaw", hs.Joint).command: 0.0,
        tripped.craft.part("prop", hs.Propeller).command: shaft,
    }
    problem = tripped.sim.trim_problem(motion=hs.STRAIGHT)
    result = problem.solve(pins, {hs.flight.surge: 5.5})
    print(
        f"shaft pinned at {shaft:.4f} rev/s: speed {result[hs.flight.speed]:.6f} m/s, pitch "
        f"{math.degrees(result[hs.flight.pitch]):.4f} deg, steps {result.steps}"
    )
    assert result[hs.flight.speed] == pytest.approx(SPEED_MS, abs=1e-3)
    assert result.role(tripped.craft.part("prop", hs.Propeller).command) == "pinned"
    assert result.role(hs.flight.surge) == "solved"
    assert result.role(hs.flight.speed) == "derived"
    assert result.speeds == {tripped.craft.part("prop", hs.Propeller).speed: shaft}


# The MiniPOC with its data (Task 11 of the plan `2026-11-27-force-balance`)


@pytest.fixture(scope="module")
def minipoc_tripped() -> TrimSetup:
    return minipoc_craft(transition="tripped")


@pytest.fixture(scope="module")
def minipoc_free() -> TrimSetup:
    return minipoc_craft(transition="free")


@pytest.fixture(scope="module")
def minipoc_tripped_solved(minipoc_tripped: TrimSetup) -> Solved:
    return _solve(minipoc_tripped)


@pytest.fixture(scope="module")
def minipoc_free_solved(minipoc_free: TrimSetup) -> Solved:
    return _solve(minipoc_free)


@pytest.mark.parametrize("setting", ["minipoc_tripped", "minipoc_free"])
def test_the_trim_of_the_minipoc_with_the_drag(setting: str, request: pytest.FixtureRequest) -> None:
    """The MiniPOC with its tables and the open-water record of its propellers, the speed pinned
    at 6 m/s, the two shafts tied: the row `force_x` is inside its tolerance and the shaft speed
    is inside 45 to 65 rev/s (the band of the plan; the probe of design 19.36 gave 51.9 rev/s
    free and 55.3 rev/s tripped with no junction term)."""
    craft: TrimSetup = request.getfixturevalue(setting)
    solved: Solved = request.getfixturevalue(f"{setting}_solved")
    trim = solved.trim
    assert trim[hs.flight.speed] == SPEED_MS
    for row in (hs.rows.force_x, hs.rows.force_z, hs.rows.moment_y):
        assert abs(trim.row_left(row)) <= trim.tolerance_of(row)
    shaft = trim[craft.craft.part("prop_port", hs.Propeller).command]
    assert trim.role(craft.craft.part("prop_port", hs.Propeller).command) == "solved"
    assert trim[craft.craft.part("prop_stbd", hs.Propeller).command] == shaft
    assert trim.speeds == {craft.craft.part("prop_port", hs.Propeller).speed: shaft, craft.craft.part("prop_stbd", hs.Propeller).speed: shaft}
    terms = _terms(craft, solved)
    drag = -sum(terms[k][0] for k in ("lattice", "section", "junction", "pod", "statics"))
    thrust = float(terms["thrust"][0])
    props, _ = propeller_loads(propeller_items(craft.craft), frame_tree_of(craft.craft), trim.nu, dict(trim.angles), trim.speeds, 1025.0)
    print(
        f"{setting}: pitch {math.degrees(trim[hs.flight.pitch]):.4f} deg, rake "
        f"{math.degrees(trim[craft.rake]):.4f} deg, shaft {shaft:.4f} rev/s, thrust "
        f"{thrust:.4f} N, drag {drag:.4f} N (lattice {-terms['lattice'][0]:.4f}, section "
        f"{-terms['section'][0]:.4f}, junction {-terms['junction'][0]:.4f}, pod "
        f"{-terms['pod'][0]:.4f}, statics {-terms['statics'][0]:.4f}) N; each propeller: "
        f"{[(round(x.thrust_n, 4), round(x.power_w, 2), round(x.advance_ratio, 4)) for x in props]}"
        f" (thrust N, shaft power W, J); thrust - drag {thrust - drag:.3g} N (tolerance "
        f"{trim.tolerance_of(hs.rows.force_x):.3g} N), rows left "
        f"{[trim.row_left(r) for r in hs.rows]}, steps {trim.steps}, solve {solved.wall_s:.2f} s, "
        f"health {list(trim.health)}"
    )
    assert abs(thrust - drag) <= trim.tolerance_of(hs.rows.force_x)
    assert 45.0 <= shaft <= 65.0
    expected = MINIPOC_TRIPPED if setting == "minipoc_tripped" else MINIPOC_FREE
    assert math.degrees(trim[hs.flight.pitch]) == pytest.approx(expected[0], abs=ANGLE_BAND_DEG)
    assert math.degrees(trim[craft.rake]) == pytest.approx(expected[1], abs=ANGLE_BAND_DEG)
    assert shaft == pytest.approx(expected[2], abs=SHAFT_BAND_REVPS)


def test_the_minipoc_with_its_shafts_pinned_and_the_surge_free_gives_the_speed_back(
    minipoc_tripped: TrimSetup, minipoc_tripped_solved: Solved
) -> None:
    """Design test 6 on the MiniPOC: the two shafts pinned at the value of the tripped trim at
    6 m/s and the surge free (guess 5.5 m/s): the trim finds 6 m/s again."""
    shaft = minipoc_tripped_solved.trim[minipoc_tripped.craft.part("prop_port", hs.Propeller).command]
    pins = {
        minipoc_tripped.craft.thing("flap_port", hs.Flap).command: 0.0,
        minipoc_tripped.craft.thing("yaw_port", hs.Joint).command: 0.0,
        minipoc_tripped.craft.part("prop_port", hs.Propeller).command: shaft,
    }
    problem = minipoc_tripped.sim.trim_problem(motion=hs.STRAIGHT, ties=minipoc_tripped.ties)
    result = problem.solve(pins, {hs.flight.surge: 5.5})
    print(
        f"shafts pinned at {shaft:.4f} rev/s: speed {result[hs.flight.speed]:.6f} m/s, pitch "
        f"{math.degrees(result[hs.flight.pitch]):.4f} deg, steps {result.steps}"
    )
    assert result[hs.flight.speed] == pytest.approx(SPEED_MS, abs=1e-3)
    assert result.role(minipoc_tripped.craft.part("prop_port", hs.Propeller).command) == "pinned"
    assert result.role(hs.flight.surge) == "solved"


def test_a_wrong_count_is_refused(tripped: TrimSetup) -> None:
    """The speed and the shaft pinned: 2 free unknowns for 3 rows."""
    problem = tripped.sim.trim_problem(motion=hs.STRAIGHT)
    with pytest.raises(hs.IllPosedTrim) as error:
        problem.solve({**tripped.pins, tripped.craft.part("prop", hs.Propeller).command: 60.0})
    assert error.value.data["rows"] == ["force_x", "force_z", "moment_y"]
    assert error.value.data["free"] == [str(hs.flight.pitch), str(tripped.craft.thing("rake", hs.Joint).command)]
    for row in ("force_x", "force_z", "moment_y"):
        assert row in str(error.value)


def test_a_tie_of_two_shafts() -> None:
    """Two propellers: with the second shaft tied to the first the trim solves and the two
    shafts have one speed; with no tie there are 4 free unknowns for 3 rows."""
    craft = propelled_boat_craft(craft=twin_boat())
    problem = craft.sim.trim_problem(motion=hs.STRAIGHT)
    with pytest.raises(hs.IllPosedTrim) as error:
        problem.solve(craft.pins)
    assert str(craft.craft.part("prop_2", hs.Propeller).command) in error.value.data["free"]  # type: ignore[operator]
    tied = craft.sim.trim_problem(
        motion=hs.STRAIGHT, ties={craft.craft.part("prop_2", hs.Propeller).command: craft.craft.part("prop", hs.Propeller).command}
    )
    assert tied.candidates[-1] == craft.craft.part("prop", hs.Propeller).command
    trim = tied.solve(craft.pins)
    shaft = trim[craft.craft.part("prop", hs.Propeller).command]
    print(f"two shafts: {shaft:.4f} rev/s, steps {trim.steps}")
    assert trim.role(craft.craft.part("prop_2", hs.Propeller).command) == "derived"
    assert trim[craft.craft.part("prop_2", hs.Propeller).command] == shaft
    assert trim.speeds == {craft.craft.part("prop", hs.Propeller).speed: shaft, craft.craft.part("prop_2", hs.Propeller).speed: shaft}
    assert abs(trim.row_left(hs.rows.force_x)) <= trim.tolerance_of(hs.rows.force_x)
    command = craft.sim.command(trim)
    assert command[craft.craft.part("prop", hs.Propeller).command] == command[craft.craft.part("prop_2", hs.Propeller).command] == shaft


def test_a_tie_of_a_shaft_to_a_servo_is_refused(tripped: TrimSetup) -> None:
    for ties in ({tripped.craft.part("prop", hs.Propeller).command: tripped.craft.thing("rake", hs.Joint).command}, {tripped.craft.thing("rake", hs.Joint).command: tripped.craft.part("prop", hs.Propeller).command}):
        with pytest.raises(hs.IllPosedTrim) as error:
            tripped.sim.trim_problem(motion=hs.STRAIGHT, ties=ties)
        keys = error.value.data["keys"]
        assert isinstance(keys, list)
        assert set(keys) == {str(tripped.craft.part("prop", hs.Propeller).command), str(tripped.craft.thing("rake", hs.Joint).command)}


def test_the_boat_with_the_viscous_record_and_no_propeller_needs_more_thrust() -> None:
    """The boat with the tripped tables and no open-water record: two rows; the thrust needed
    has the section drag and the junction drag in it (the boat has no pod)."""
    craft = boat_craft(settings=boat_solve("tripped"))
    solved = _solve(craft)
    trim = solved.trim
    assert solved.problem.solved_rows == (hs.rows.force_z, hs.rows.moment_y)
    print(
        f"viscous boat: thrust needed {trim.thrust_needed_n:.4f} N, comparison "
        f"{COMPARISON_N:.2f} N, difference {trim.thrust_needed_n - COMPARISON_N:+.4f} N "
        f"({trim.thrust_needed_n / COMPARISON_N - 1.0:+.3%}), pitch "
        f"{math.degrees(trim[hs.flight.pitch]):.4f} deg, rake "
        f"{math.degrees(trim[craft.rake]):.4f} deg, steps {trim.steps}, solve "
        f"{solved.wall_s:.2f} s"
    )
    assert craft.sim.thrust_of(trim) == {hs.rows.force_x: trim.thrust_needed_n}
    assert trim.thrust_needed_n == pytest.approx(VISCOUS_THRUST_N, abs=THRUST_BAND_N)


def test_the_stall_line_is_in_the_health_of_a_trim(
    tripped: TrimSetup, tripped_solved: Solved
) -> None:
    """The two flaps pinned at a large angle and a low speed: strips of the front foil are outside
    the branch of their table at the final point, and the trim has the stall line. The line
    names the strips that one more step of the settled flow state at the final point gives to
    `DragCheck` (through `TrimContext.drag_lines`). A clean trim has no line of the tables."""
    pins: dict[hs.Handle, Any] = {
        **tripped.pins,
        hs.flight.speed: STALL_SPEED_MS,
        tripped.craft.thing("flap_port", hs.Flap).command: STALL_FLAP_RAD,
        tripped.craft.thing("flap_stbd", hs.Flap).command: STALL_FLAP_RAD,
    }
    problem = tripped.sim.trim_problem(motion=hs.STRAIGHT)
    trim = problem.solve(pins)
    lines = [line for line in trim.health_lines if line.kind == SECTION_STALL_KIND]
    print(lines)
    # The subject is the part, then its strips: two strips or more (the words "strips").
    assert len(lines) == 1 and lines[0].subject[0] == "front_foil" and len(lines[0].subject) >= 3
    context = context_of(problem)
    state = context.engine.copy_state(flow_state_of(trim))
    wired = {s: v for s, v in trim.angles.items() if s in problem.wired}
    out = context.engine.step(state, trim.nu, wired, Calm(None))
    assert out.drag is not None  # the solve has section tables
    again = [line for line in context.drag_lines(out.drag, trim.angles, out.lift_incidence, out.lift_stall)
             if line.kind == SECTION_STALL_KIND]
    assert [line.subject for line in again] == [lines[0].subject]
    assert not [line for line in tripped_solved.trim.health_lines if line.kind in SECTION_KINDS]


def test_the_table_lines_are_those_of_the_final_march(tripped: TrimSetup) -> None:
    """Each march of stage 2 checks its last step; the trim keeps the lines of the last march
    only (the final point), not those of the marches before a correction."""
    problem = tripped.sim.trim_problem(motion=hs.STRAIGHT)
    context = context_of(problem)
    calls: list[int] = []
    table_kind = Kind("a_test_table_line")

    def counted(drag: Any, angles: Any, incidence: Any, stall: Any) -> tuple[HealthLine, ...]:
        calls.append(1)
        return (table_kind.line(f"table line {len(calls)}"),)

    marked = TrimProblem(dataclasses.replace(context, drag_lines=counted), hs.STRAIGHT, None)
    trim = marked.solve(tripped.pins)
    seen = [line.text for line in trim.health_lines if line.kind == table_kind]
    print(len(calls), trim.corrections, seen)
    assert trim.corrections >= 1 and len(calls) == trim.corrections + 1
    assert seen == [f"table line {len(calls)}"]

