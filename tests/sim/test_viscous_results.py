"""The captive and prescribed results with a viscous record (design 19.36, "Outputs" and "Health
lines"): the loads by part, the pods, the document and the health lines."""

import dataclasses
from pathlib import Path
from typing import Any, Literal

import numpy as np
import pytest
from built_crafts import typed_project, typed_tables

import hydrosandbox as hs
from hydrosandbox.health import Group, Kind, at_step, grouped, texts
from hydrosandbox.sim.appendages import appendage_loads, appendages
from hydrosandbox.sim.validity import (
    SECTION_FLAP_KIND,
    SECTION_REYNOLDS_KIND,
    SECTION_STALL_KIND,
    DragCheck,
    DragEvent,
)
from hydrosandbox.solver.drag_tables import StripDrag, read_strip_drag, strip_tables
from hydrosandbox.solver.layout import layout

ROOT = Path(__file__).parents[2]
TABLES = ROOT / "tests" / "data" / "tables"
RHO, NU = 1025.0, 1.189e-6
PITCH_RAD, RAKE_RAD = np.deg2rad(1.0756), np.deg2rad(-0.6540)  # the trim of the boat at 6 m/s


def _groups(result: hs.Result, kind: Kind) -> list[Group]:
    """The groups of the health lines of `result` of the kind `kind`."""
    return [group for group in grouped(result.health_lines) if group.line.kind == kind]


def _viscous(folder: str, transition: Literal["tripped", "free"] = "tripped") -> dict[str, Any]:
    """The fields of `hs.Solve` of the tables of `folder` in the setting `transition`."""
    return {"tables": hs.read_section_tables(TABLES / folder), "transition": transition}


def _boat_parts(transition: Literal["tripped", "free"] = "tripped",
                engine: Literal["warp", "reference"] = "reference", viscous=True):
    vessel = hs.reference_boat()
    # "none": a check of stages 2 and 3 in unbounded water (free-surface design D1).
    # "factors": the pins of this file are of part A; `test_lift_b.py` has the checks of part B.
    plan = hs.Solve(dt_s=0.005, reference_speed_ms=6.0, speed_range_ms=(4.0, 10.0),
                    free_surface="none", lift="factors")
    mesh = hs.mesh(vessel, plan)
    fields = _viscous("boat", transition) if viscous else {}
    config = dataclasses.replace(plan, engine=engine, **fields)
    return vessel, mesh, config, hs.build(vessel, mesh, config)


_CACHE: dict = {}


def boat(transition: Literal["tripped", "free"] = "tripped",
         engine: Literal["warp", "reference"] = "reference", viscous=True):
    key = (transition, engine, viscous)
    if key not in _CACHE:
        _CACHE[key] = _boat_parts(*key)
    return _CACHE[key]


def _trim_case(vessel):
    u, w = 6.0 * np.cos(PITCH_RAD), 6.0 * np.sin(PITCH_RAD)
    return hs.Captive(
        {hs.flight.surge: u, hs.flight.heave: w}, {vessel.thing("rake", hs.Joint).angle: RAKE_RAD}
    )


def _slanted(vessel):
    return hs.Captive(
        {hs.flight.surge: 6.0, hs.flight.sway: 0.3, hs.flight.heave: 0.4},
        {vessel.thing("rake", hs.Joint).angle: 0.05, vessel.thing("yaw", hs.Joint).angle: 0.04},
    )


@pytest.mark.parametrize("engine", ["reference", "warp"])
def test_the_total_is_the_sum_of_the_parts_and_the_pods(engine):
    vessel, _, _, sim = boat(engine=engine)
    result = sim.captive(_slanted(vessel))
    parts = [result.loads.of(part) for part in vessel.lifting_parts()]
    want = sum(p.wrench_body + p.viscous_wrench_body for p in parts)
    np.testing.assert_allclose(result.total_wrench_body, want, rtol=1e-12, atol=1e-12)
    assert all(np.abs(p.viscous_wrench_body).max() > 0.0 for p in parts)
    assert result.total_wrench_body[0] < sum(p.wrench_body[0] for p in parts)


def test_the_strips_add_to_the_part():
    vessel, mesh, config, sim = boat()
    case = _slanted(vessel)
    result = sim.captive(case)
    lay = sim.layout
    items = appendages(vessel, mesh, lay)
    nu = np.array([6.0, 0.3, 0.4, 0.0, 0.0, 0.0])
    angles = {vessel.thing("rake", hs.Joint).angle: 0.05, vessel.thing("yaw", hs.Joint).angle: 0.04}
    assert config.tables is not None
    junction = appendage_loads(items, lay.frames, nu, angles, config, RHO).junction_wrench
    for index, part in enumerate(vessel.lifting_parts()):
        loads = result.loads.of(part)
        want = loads.strip_drag_n.sum(axis=0)
        for row, item in enumerate(items.junctions):
            if item.part_index == index:
                want = want + junction[row, :3]
        np.testing.assert_allclose(loads.viscous_wrench_body[:3], want, rtol=1e-9, atol=1e-12)
        assert loads.strip_drag_n.shape == (int((lay.strip_part == index).sum()), 3)
    strut = result.loads.of(vessel.part("front_strut", hs.Strut))
    assert strut.viscous_wrench_body[0] < strut.strip_drag_n.sum(axis=0)[0]  # the junction drag


# The drag of the boat at its trim point, 6 m/s, pitch 1.0756 deg, rake -0.6540 deg. The values
# are those that the build gives: the x force of the section drag of the strips alone, and the
# x force of the viscous wrench (section drag and junction drag, no pod on this craft). The probe
# of 19.36 gave -49.4 N tripped and -25.6 N free with a short cut; it is a comparison, not a band.
# Since 2026-12-08 the lift has the lift factors (`lift="factors"`, decision D1 of
# the lift corrections), so the drag is read at the corrected lift coefficient. With the lift of
# the lattice the values were -49.50 and -50.35 N tripped, -25.97 and -26.82 N free.
TRIM_SECTION_N = {"tripped": -49.32, "free": -25.92}
TRIM_VISCOUS_N = {"tripped": -50.17, "free": -26.77}
TRIM_BAND = 1e-3


@pytest.mark.parametrize("transition", ["tripped", "free"])
def test_the_drag_of_the_boat_at_its_trim_point(transition):
    vessel, _, _, sim = boat(transition)
    result = sim.captive(_trim_case(vessel))
    loads = [result.loads.of(part) for part in vessel.lifting_parts()]
    section = sum(p.strip_drag_n[:, 0].sum() for p in loads)
    viscous = sum(p.viscous_wrench_body[0] for p in loads)
    assert section == pytest.approx(TRIM_SECTION_N[transition], rel=TRIM_BAND)
    assert viscous == pytest.approx(TRIM_VISCOUS_N[transition], rel=TRIM_BAND)
    assert viscous < section < 0.0  # the junction drag adds to the section drag


# The measured range of `cd / formula - 1` over the strips of each craft (Task 12 of the plan
# `2026-11-27-force-balance`): a regression pin of this build inside the band of the design.
FORMULA_RANGE = {"boat": (-0.0210, 0.0270), "minipoc": (-0.0390, 0.0510),
                 "kitefoil": (-0.0552, -0.0363)}
FORMULA_BAND = 0.10  # test 4 of design 19.36
FORMULA_PIN = 0.001


def _saved_craft(name: str):
    """The vessel, the layout and the solve of a frozen typed craft (`minipoc`, `kitefoil`;
    `built_crafts.typed_project`) with its tables in the tripped setting, and the reference
    speed of the solve."""
    project = typed_project(name)
    mesh = hs.mesh(project.craft, project.solve)
    tables = typed_tables(name)
    return (project.craft, layout(project.craft, mesh),
            dataclasses.replace(project.solve, tables=tables), project.solve.reference_speed_ms)


@pytest.mark.parametrize("name", ["boat", "minipoc", "kitefoil"])
def test_the_tripped_tables_against_the_formula_at_zero_lift(name):
    """`cd` of each strip at `cl = 0`, flap 0, at the reference speed of the craft (boat and
    MiniPOC 6 m/s, kitefoil 4 m/s) against `2 C_F (1 + 1.2 t/c + 180 (t/c)^4)` with the ITTC 57
    line (`walree1999` eq. 2.77; the band of test 4 of 19.36: 10 %). `t/c` of a strip is linear
    in `eta` between the sections of its part, as the tables of the strip mix. Measured: boat
    -2.1 % to +2.7 %, MiniPOC -3.9 % to +5.1 %, kitefoil -5.5 % to -3.6 %."""
    if name == "boat":
        vessel, _, _, sim = boat()
        lay, viscous, speed = sim.layout, sim.solve, 6.0
        assert viscous.tables is not None
    else:
        vessel, lay, viscous, speed = _saved_craft(name)
    tables, _ = strip_tables(vessel, lay, viscous)
    n = len(lay.strip_part)
    cd = read_strip_drag(tables, np.zeros(n), np.full(n, speed), lay.strip_chord_m,
                         np.zeros(n))[0]
    errors = []
    for index, part in enumerate(vessel.lifting_parts()):
        rows = np.flatnonzero(lay.strip_part == index)
        thickness = [section.airfoil.thickness_ratio for section in part.sections]
        ratio = np.interp(lay.strip_eta[rows], part.shape.stations, thickness)
        re = speed * lay.strip_chord_m[rows] / NU
        cf = 0.075 / (np.log10(re) - 2.0) ** 2
        want = 2.0 * cf * (1.0 + 1.2 * ratio + 180.0 * ratio**4)
        error = cd[rows] / want - 1.0
        print(f"{name} {part.name}: {error.min():+.4f} to {error.max():+.4f}")
        assert np.all(np.abs(error) < FORMULA_BAND), part.name
        errors.append(error)
    low, high = float(np.min(np.concatenate(errors))), float(np.max(np.concatenate(errors)))
    assert (low, high) == pytest.approx(FORMULA_RANGE[name], abs=FORMULA_PIN)


STALL_DEG = 16.0
"""The incidence of the stall-line case. With `lift="factors"` the largest strip
lift coefficient of the front foil is 1.60 at 16 deg (table limit 1.5), and the elevator stays
inside its range up to 18 deg. The line first fires at 15 deg (1.52). With the lift of the lattice
the case was 14 deg (1.55); the factors lower the lift there to 1.45 (no line)."""


def test_the_stall_line():
    """The health line of the drag read past the lift range of the table, with the
    lift factors. One line, on the front foil only."""
    vessel, _, _, sim = boat()
    angle = np.deg2rad(STALL_DEG)
    result = sim.captive(hs.Captive({hs.flight.surge: 6.0 * np.cos(angle),
                                     hs.flight.heave: 6.0 * np.sin(angle)}))
    stall = _groups(result, SECTION_STALL_KIND)
    assert len(stall) == 1 and stall[0].line.subject[0] == "front_foil", result.health
    assert "no stall" in stall[0].line.text
    for part in vessel.lifting_parts():
        assert np.isfinite(result.loads.of(part).viscous_wrench_body).all()
    assert np.isfinite(result.total_wrench_body).all()
    # At the trim point there is no such line.
    calm = sim.captive(_trim_case(vessel))
    assert not _groups(calm, SECTION_STALL_KIND)


def test_a_speed_outside_the_tables_gives_a_line():
    _, _, _, sim = boat()
    fast = sim.captive({hs.flight.surge: 20.0})
    assert _groups(fast, SECTION_REYNOLDS_KIND), fast.health
    assert not _groups(sim.captive({hs.flight.surge: 6.0}), SECTION_REYNOLDS_KIND)


def test_a_flap_outside_the_tables_gives_a_line():
    # The tables cover the limits of the servo, so the check is called with a made-up angle.
    _, _, _, sim = boat()
    lay = sim.layout
    run = sim.captive({hs.flight.surge: 6.0})
    assert not _groups(run, SECTION_FLAP_KIND)
    check = DragCheck(lay, sim._strip_tables, lift=sim.solve.lift)
    n = len(lay.strip_part)
    drag = StripDrag(np.zeros((n, 3)), np.zeros((len(lay.part_names), 6)), np.zeros(n),
                     np.full(n, 6.0))
    lines = check.captive_lines(drag, np.full(len(lay.flap_signals), 0.5))
    assert len(lines) == 1, lines
    (line,) = lines
    assert line.kind == SECTION_FLAP_KIND and line.subject[0] == "front_foil"
    assert "28.6 deg" in line.text and "limit 20.1 deg" in line.text
    # The number: the distance past the limit, in rad (the limit in the text has 3 digits).
    assert line.number == pytest.approx(0.5 - np.deg2rad(20.1), abs=1e-3)


def test_a_march_gives_one_line_for_a_run_of_steps():
    _, _, _, sim = boat()
    check = DragCheck(sim.layout, sim._strip_tables, lift=sim.solve.lift)
    a = DragEvent("stall", "front_foil", (1, 2), 1.5, 1.2)
    worse = DragEvent("stall", "front_foil", (1, 2), 1.9, 1.2)
    other = DragEvent("reynolds", "rudder", (0,), 5.0, 5.2)
    steps = [(), (a,), (worse,), (a, other), (), (a,)]
    # The lines of each step with their step, as `Simulator.prescribed` gives them.
    made = [line for step, events in enumerate(steps)
            for line in at_step((check._line(event) for event in events), step)]
    assert made[0].subject == ("front_foil", "1", "2") and made[0].number == pytest.approx(0.3)
    lines = texts(made)
    # One line for each condition (design 19.46, change 1): the worst value of its steps. The
    # text of each group, read by its kind (`texts` gives the text of each group of `grouped`, in
    # its order); the step words and the values are in the words only.
    assert len(lines) == 2
    text = {group.line.kind: line for group, line in zip(grouped(made), lines, strict=True)}
    assert text[SECTION_STALL_KIND].startswith(
        "4 steps from 1 to 5, worst at step 2: front_foil, strips 1, 2: lift coefficient 1.9")
    assert text[SECTION_REYNOLDS_KIND].startswith("step 3: rudder, strip 0: Reynolds number")


def test_the_lines_name_the_lift_factors():
    """Ruling R1 of the lift corrections: no new line. With the lift factors (part A) the
    stall line says that the factors have no stall, and the Reynolds line that the factors
    take their value at the limit too. With `lift="lattice"` the lines are those of 19.36."""
    _, _, _, sim = boat()
    stall = DragEvent("stall", "front_foil", (1,), 1.5, 1.2)
    slow = DragEvent("reynolds", "rudder", (0,), 5.0, 5.2)
    factors = [DragCheck(sim.layout, sim._strip_tables, lift="factors")._line(event).text
               for event in (stall, slow)]
    lattice = [DragCheck(sim.layout, sim._strip_tables, lift="lattice")._line(event).text
               for event in (stall, slow)]
    assert factors[0].endswith("the drag takes its value at the limit; the lift factors have "
                               "no stall"), factors
    assert factors[1].endswith("the drag and the lift factors take their value at the limit")
    assert lattice[0].endswith("the lift of the lattice has no stall"), lattice
    assert lattice[1].endswith("; the drag takes its value at the limit")


def test_the_short_test_of_the_drag_check_gives_the_same_events():
    """The short test of `DragCheck` (a step with no event does not read the tables) gives the
    events of the full check: 600 steps of random lift coefficients, speeds and flap angles:
    near the trim, across the limits of the tables, and near the trim with three strips within
    0.01 of an end of their inner range of the lift coefficient."""
    _, _, _, sim = boat()
    lay = sim.layout
    check = DragCheck(lay, sim._strip_tables, lift=sim.solve.lift)
    full = DragCheck(lay, sim._strip_tables, lift=sim.solve.lift)
    full._cl_floor = np.full(len(lay.strip_part), np.inf)  # the short test never passes
    n, flaps = len(lay.strip_part), len(lay.flap_signals)
    rng = np.random.default_rng(10)
    short = with_events = 0
    ends = np.stack((check._cl_floor, check._cl_ceiling))
    for k in range(600):
        wide = k % 3 == 1
        cl = rng.uniform(-0.6, 2.0, n) if wide else rng.uniform(0.0, 0.6, n)
        speed = rng.uniform(0.0, 14.0, n) if wide else rng.uniform(5.5, 6.5, n)
        if wide:
            speed[rng.random(n) < 0.1] = 0.0
        if k % 3 == 2:
            near = rng.choice(n, 3, replace=False)
            cl[near] = ends[rng.integers(0, 2, 3), near] + rng.uniform(-0.01, 0.01, 3)
        flap = rng.uniform(-0.4, 0.4, flaps) if wide else rng.uniform(-0.1, 0.1, flaps)
        drag = StripDrag(np.zeros((n, 3)), np.zeros((len(lay.part_names), 6)), cl, speed)
        events = check._events(drag, flap)
        assert events == full._events(drag, flap), k
        short += not events
        with_events += bool(events)
    print(f"steps with no event {short}, with events {with_events}")
    assert short >= 300 and with_events >= 150


@pytest.fixture(scope="module")
def minipoc():
    project = typed_project("minipoc")
    vessel = project.craft
    mesh = hs.mesh(vessel, project.solve)
    config = dataclasses.replace(project.solve, tables=typed_tables("minipoc"), engine="reference")
    return vessel, hs.build(vessel, mesh, config)


def test_loads_of_a_pod(minipoc):
    vessel, sim = minipoc
    pods = [vessel.part(name) for name in vessel.part_names()
            if isinstance(vessel.part(name), hs.Pod)]
    assert pods
    result = sim.captive({hs.flight.surge: 6.0})
    total = result.total_wrench_body.copy()
    for pod in pods:
        loads = result.loads.of(pod)
        assert loads.part == pod and loads.wrench_body.shape == (6,)
        assert loads.wrench_body[0] < 0.0
        total -= loads.wrench_body
    lifting = sum(
        result.loads.of(part).wrench_body + result.loads.of(part).viscous_wrench_body
        for part in vessel.lifting_parts()
    )
    np.testing.assert_allclose(total, lifting, rtol=1e-12, atol=1e-12)
    doc = result.document()
    assert [pod["name"] for pod in doc["pods"]] == [pod.name for pod in pods]


def test_a_viscous_result_with_pods_goes_through_pickle_and_deepcopy(minipoc):
    # The leftover M5 of the review of Task 9: a result with pod loads and section tables goes
    # through a pickle and a copy with the same bits. A copy is never == its source (`Result` is
    # eq=False): compare the loads.
    import copy
    import pickle

    vessel, sim = minipoc
    result = sim.captive({hs.flight.surge: 6.0})
    pods = [part for part in vessel.parts if isinstance(part, hs.Pod)]
    assert pods and result._viscous
    for back in (pickle.loads(pickle.dumps(result)), copy.deepcopy(result)):
        assert back != result and back._viscous
        assert back.total_wrench_body.tobytes() == result.total_wrench_body.tobytes()
        for pod in pods:
            assert back.loads.of(pod).wrench_body.tobytes() == (
                result.loads.of(pod).wrench_body.tobytes())
        for part in vessel.lifting_parts():
            got, want = back.loads.of(part), result.loads.of(part)
            assert got.viscous_wrench_body.tobytes() == want.viscous_wrench_body.tobytes()
            assert back.wrench(part).as_array().tobytes() == (
                result.wrench(part).as_array().tobytes())
        assert back.document() == result.document()


def test_loads_of_a_propeller_is_refused(minipoc):
    vessel, sim = minipoc
    propellers = [vessel.part(name) for name in vessel.part_names()
                  if isinstance(vessel.part(name), hs.Propeller)]
    assert propellers
    result = sim.captive({hs.flight.surge: 6.0})
    with pytest.raises(hs.UnknownKeys, match="Propeller, not a lifting part or a pod.*pods"):
        result.loads.of(propellers[0])  # type: ignore[arg-type]


def test_a_pod_with_no_viscous_record_has_zeros():
    project = typed_project("minipoc")
    vessel = project.craft
    mesh = hs.mesh(vessel, project.solve)
    sim = hs.build(vessel, mesh, dataclasses.replace(mesh.solve, engine="reference"))
    result = sim.captive({hs.flight.surge: 6.0})
    pod = next(part for part in map(vessel.part, vessel.part_names()) if isinstance(part, hs.Pod))
    np.testing.assert_array_equal(result.loads.of(pod).wrench_body, np.zeros(6))
    part = next(iter(vessel.lifting_parts()))
    np.testing.assert_array_equal(result.loads.of(part).viscous_wrench_body, np.zeros(6))
    assert result.loads.of(part).strip_drag_n.shape[-1] == 3
    assert not result.loads.of(part).strip_drag_n.any()


def test_the_document_with_no_viscous_record_is_that_of_today():
    _vessel, _, _, sim = boat(viscous=False)
    doc = sim.captive({hs.flight.surge: 6.0}).document()
    assert set(doc) == {"type", "made_by", "time_s", "total_wrench_body", "parts", "health",
                        "health_lines", "step_time_s"}
    for part in doc["parts"]:
        assert set(part) == {"name", "wrench_body", "strip_force_n"}


def test_the_document_with_the_record_has_the_new_keys():
    _vessel, _, _, sim = boat()
    doc = sim.captive({hs.flight.surge: 6.0}).document()
    for part in doc["parts"]:
        assert {"viscous_wrench_body", "strip_drag_n"} <= set(part)
        assert len(part["viscous_wrench_body"]) == 6
    assert doc["pods"] == []
    hs.identity(doc)


def test_a_prescribed_run_has_the_drag_at_each_step():
    vessel, _, _, sim = boat()
    result = sim.prescribed(hs.Prescribed({hs.flight.surge: 6.0}, duration_s=0.05))
    steps = len(result.time_s)  # type: ignore[arg-type]
    assert steps == 11
    parts = [result.loads.of(part) for part in vessel.lifting_parts()]
    for loads in parts:
        assert loads.viscous_wrench_body.shape == (steps, 6)
        assert loads.strip_drag_n.shape[0] == steps and loads.strip_drag_n.shape[-1] == 3
        assert (loads.strip_drag_n[:, :, 0] <= 0.0).all()
    want = sum(p.wrench_body + p.viscous_wrench_body for p in parts)
    np.testing.assert_allclose(result.total_wrench_body, want, rtol=1e-12, atol=1e-10)
    doc = result.document()
    assert np.shape(doc["parts"][0]["viscous_wrench_body"]) == (steps, 6)


HEAVE_STEP_S = 0.02
HEAVE_MS = 3.0  # about 27 degrees of incidence at 6 m/s: past the lift range of the tables
YAW_RAD = 0.1


@pytest.fixture(scope="module")
def minipoc_march(minipoc):
    """A march of the MiniPOC with a heave step and a yaw step at 0.02 s: the motion and the
    joint angles change in time. 13 steps of 5 ms."""
    vessel, sim = minipoc
    case = hs.Prescribed(
        {hs.flight.surge: 6.0, hs.flight.heave: hs.Step(0.0, HEAVE_MS, at_s=HEAVE_STEP_S)},
        {vessel.thing("yaw_port", hs.Joint).angle: hs.Step(0.0, YAW_RAD, at_s=HEAVE_STEP_S)},
        duration_s=0.06,
    )
    return case, sim.prescribed(case)


def _the_step(vessel, sim, k):
    """The body velocities and the joint angles of the step `k` of the march, made in the test."""
    late = k * 0.005 >= HEAVE_STEP_S
    nu = np.array([6.0, 0.0, HEAVE_MS if late else 0.0, 0.0, 0.0, 0.0])
    angles = {signal: 0.0 for signal in sim.layout.joint_signals}
    angles[vessel.thing("yaw_port", hs.Joint).angle] = YAW_RAD if late else 0.0
    return nu, angles


def test_a_march_with_pods_has_the_appendage_loads_of_each_step(minipoc, minipoc_march):
    vessel, sim = minipoc
    _, result = minipoc_march
    lay, config = sim.layout, sim.solve
    assert config.tables is not None
    items = appendages(vessel, sim.mesh, lay)
    assert items.junctions and items.pods
    pods = [part for part in map(vessel.part, vessel.part_names()) if isinstance(part, hs.Pod)]
    steps = (1, 10)
    seen = []
    for k in steps:
        nu, angles = _the_step(vessel, sim, k)
        want = appendage_loads(items, lay.frames, nu, angles, config, RHO)
        for row, pod in enumerate(pods):
            np.testing.assert_allclose(
                result.loads.of(pod).wrench_body[k], want.pod_wrench[row], rtol=1e-12, atol=1e-12
            )
        for index, part in enumerate(vessel.lifting_parts()):
            rows = [r for r, item in enumerate(items.junctions) if item.part_index == index]
            loads = result.loads.of(part)
            junction = want.junction_wrench[rows].sum(axis=0) if rows else np.zeros(6)
            section = loads.strip_drag_n[k].sum(axis=0)
            np.testing.assert_allclose(
                loads.viscous_wrench_body[k, :3], section + junction[:3], rtol=1e-9, atol=1e-10
            )
        seen.append(want)
    # The motion changes, so the loads of the two steps differ.
    assert not np.allclose(seen[0].pod_wrench, seen[1].pod_wrench, rtol=1e-3)
    assert not np.allclose(seen[0].junction_wrench, seen[1].junction_wrench, rtol=1e-3)


def test_a_march_has_a_section_drag_that_follows_the_motion(minipoc, minipoc_march):
    vessel, _ = minipoc
    _, result = minipoc_march
    pods = [part for part in map(vessel.part, vessel.part_names()) if isinstance(part, hs.Pod)]
    parts = [result.loads.of(part) for part in vessel.lifting_parts()]
    early = np.sum([p.strip_drag_n[1].sum(axis=0) for p in parts], axis=0)
    late = np.sum([p.strip_drag_n[10].sum(axis=0) for p in parts], axis=0)
    assert not np.allclose(early, late, rtol=1e-2)
    assert early[0] < 0.0 and late[0] < 0.0
    want = sum(p.wrench_body + p.viscous_wrench_body for p in parts)
    want = want + sum(result.loads.of(pod).wrench_body for pod in pods)
    np.testing.assert_allclose(result.total_wrench_body, want, rtol=1e-12, atol=1e-10)
    for pod in pods:
        assert result.loads.of(pod).wrench_body.shape == (len(result.time_s), 6)  # type: ignore[arg-type]


def test_a_march_past_the_table_limit_gives_one_line_for_the_run(minipoc, minipoc_march):
    """The lift range of the tables is passed in the late steps only: the line names the steps."""
    _, result = minipoc_march
    groups = _groups(result, SECTION_STALL_KIND)
    assert groups
    runs = [(group.first, group.last) for group in groups
            if group.line.subject[0] == "elevator_port" and group.count > 1]
    assert len(runs) == 1, result.health
    first, last = runs[0]
    assert first is not None and last is not None
    assert first >= int(HEAVE_STEP_S / 0.005) and last == len(result.time_s) - 1  # type: ignore[arg-type]
    assert last > first
    # No stall line before the heave step.
    assert all(group.first is not None and group.first > 3 for group in groups)
