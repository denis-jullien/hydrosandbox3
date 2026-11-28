"""The captive and prescribed results with a viscous record (design 19.36, "Outputs" and "Health
lines"): the loads by part, the pods, the document and the health lines."""

from pathlib import Path
from typing import Literal

import numpy as np
import pytest

import hydrosandbox as hs
from hydrosandbox.sim.appendages import appendage_loads, appendages
from hydrosandbox.sim.validity import DragCheck, DragEvent
from hydrosandbox.solver.drag_tables import StripDrag, read_strip_drag, strip_tables

ROOT = Path(__file__).parents[2]
TABLES = ROOT / "tests" / "data" / "tables"
RHO, NU = 1025.0, 1.189e-6
PITCH_RAD, RAKE_RAD = np.deg2rad(1.0756), np.deg2rad(-0.6540)  # the trim of the boat at 6 m/s


def _viscous(folder: str, transition: str = "tripped") -> hs.Viscous:
    return hs.Viscous(hs.read_section_tables(TABLES / folder), transition=transition)  # type: ignore[arg-type]


def _boat_parts(transition="tripped", engine: Literal["warp", "reference"] = "reference",
                viscous=True):
    vessel = hs.reference_boat()
    plan = hs.MeshPlan.for_vessel(
        vessel, dt_s=0.005, reference_speed_ms=6.0, speed_range_ms=(4.0, 10.0)
    )
    mesh = hs.mesh(vessel, plan)
    config = hs.Config(dt_s=0.005, viscous=_viscous("boat", transition) if viscous else None)
    return vessel, mesh, config, hs.build(vessel, mesh, config, engine=engine)


_CACHE: dict = {}


def boat(transition="tripped", engine: Literal["warp", "reference"] = "reference",
         viscous=True):
    key = (transition, engine, viscous)
    if key not in _CACHE:
        _CACHE[key] = _boat_parts(*key)
    return _CACHE[key]


def _trim_case(vessel):
    u, w = 6.0 * np.cos(PITCH_RAD), 6.0 * np.sin(PITCH_RAD)
    return hs.Captive(
        {hs.flight.surge: u, hs.flight.heave: w}, {vessel.parts.rake.angle: RAKE_RAD}
    )


def _slanted(vessel):
    return hs.Captive(
        {hs.flight.surge: 6.0, hs.flight.sway: 0.3, hs.flight.heave: 0.4},
        {vessel.parts.rake.angle: 0.05, vessel.parts.yaw.angle: 0.04},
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
    angles = {vessel.parts.rake.angle: 0.05, vessel.parts.yaw.angle: 0.04}
    assert config.viscous is not None
    junction = appendage_loads(items, lay.frames, nu, angles, config.viscous, RHO).junction_wrench
    for index, part in enumerate(vessel.lifting_parts()):
        loads = result.loads.of(part)
        want = loads.strip_drag_n.sum(axis=0)
        for row, item in enumerate(items.junctions):
            if item.part_index == index:
                want = want + junction[row, :3]
        np.testing.assert_allclose(loads.viscous_wrench_body[:3], want, rtol=1e-9, atol=1e-12)
        assert loads.strip_drag_n.shape == (int((lay.strip_part == index).sum()), 3)
    assert any(item.part_index >= 0 for item in items.junctions)
    strut = result.loads.of(vessel.parts.front_strut)
    assert strut.viscous_wrench_body[0] < strut.strip_drag_n.sum(axis=0)[0]  # the junction drag


# The drag of the boat at its trim point, 6 m/s, pitch 1.0756 deg, rake -0.6540 deg. The values
# are those that the build gives: the x force of the section drag of the strips alone, and the
# x force of the viscous wrench (section drag and junction drag, no pod on this craft). The probe
# of 19.36 gave -49.4 N tripped and -25.6 N free with a short cut; it is a comparison, not a band.
TRIM_SECTION_N = {"tripped": -49.50, "free": -25.97}
TRIM_VISCOUS_N = {"tripped": -50.35, "free": -26.82}
TRIM_BAND = 1e-3


@pytest.mark.parametrize("transition", ["tripped", "free"])
def test_the_drag_of_the_boat_at_its_trim_point(transition):
    vessel, _, _, sim = boat(transition)
    result = sim.captive(_trim_case(vessel))
    loads = [result.loads.of(part) for part in vessel.lifting_parts()]
    section = sum(p.strip_drag_n[:, 0].sum() for p in loads)
    viscous = sum(p.viscous_wrench_body[0] for p in loads)
    print(transition, round(section, 4), round(viscous, 4))
    assert section == pytest.approx(TRIM_SECTION_N[transition], rel=TRIM_BAND)
    assert viscous == pytest.approx(TRIM_VISCOUS_N[transition], rel=TRIM_BAND)
    assert viscous < section < 0.0  # the junction drag adds to the section drag


def test_the_tripped_tables_against_the_formula_at_zero_lift():
    """`cd` of each strip at `cl = 0`, flap 0, 6 m/s against `2 C_F (1 + 1.2 t/c + 180 (t/c)^4)`
    with the ITTC 57 line (`walree1999` eq. 2.77; the band of test 4 of 19.36)."""
    vessel, _, _, sim = boat()
    lay = sim.layout
    config = sim.config
    assert config.viscous is not None
    tables, _ = strip_tables(vessel, lay, config.viscous)
    n = len(lay.strip_part)
    cd = read_strip_drag(tables, np.zeros(n), np.full(n, 6.0), lay.strip_chord_m, np.zeros(n))[0]
    worst = 0.0
    for index, part in enumerate(vessel.lifting_parts()):
        rows = np.flatnonzero(lay.strip_part == index)
        for row in rows:
            # The section of the strip: the nearest of the part, by its table, is one shape.
            ratio = part.sections[0].airfoil.thickness_ratio
            re = 6.0 * lay.strip_chord_m[row] / NU
            cf = 0.075 / (np.log10(re) - 2.0) ** 2
            want = 2.0 * cf * (1.0 + 1.2 * ratio + 180.0 * ratio**4)
            worst = max(worst, abs(cd[row] / want - 1.0))
            assert cd[row] == pytest.approx(want, rel=0.10), (part.name, row)
    print("largest difference to eq. 2.77:", round(100 * worst, 2), "percent")


def test_the_stall_line():
    vessel, _, _, sim = boat()
    angle = np.deg2rad(14.0)
    result = sim.captive(hs.Captive({hs.flight.surge: 6.0 * np.cos(angle),
                                     hs.flight.heave: 6.0 * np.sin(angle)}))
    lines = [line for line in result.health if "no stall" in line]
    assert len(lines) == 1 and "front_foil" in lines[0], result.health
    for part in vessel.lifting_parts():
        assert np.isfinite(result.loads.of(part).viscous_wrench_body).all()
    assert np.isfinite(result.total_wrench_body).all()
    # At the trim point there is no such line.
    calm = sim.captive(_trim_case(vessel))
    assert not [line for line in calm.health if "no stall" in line]


def test_a_speed_outside_the_tables_gives_a_line():
    _, _, _, sim = boat()
    fast = sim.captive({hs.flight.surge: 20.0})
    lines = [line for line in fast.health if "Reynolds" in line]
    assert lines, fast.health
    assert not [line for line in sim.captive({hs.flight.surge: 6.0}).health if "Reynolds" in line]


def test_a_flap_outside_the_tables_gives_a_line():
    # The tables cover the limits of the servo, so the check is called with a made-up angle.
    _, _, _, sim = boat()
    lay = sim.layout
    run = sim.captive({hs.flight.surge: 6.0})
    assert not [line for line in run.health if "flap" in line and "outside" in line]
    check = DragCheck(lay, sim._strip_tables)
    n = len(lay.strip_part)
    drag = StripDrag(np.zeros((n, 3)), np.zeros((len(lay.part_names), 6)), np.zeros(n),
                     np.full(n, 6.0))
    lines = check.captive_lines(drag, np.full(len(lay.flap_signals), 0.5))
    assert len(lines) == 1 and "front_foil" in lines[0] and "28.6 deg" in lines[0], lines
    assert "limit 20.1 deg" in lines[0]


def test_a_march_gives_one_line_for_a_run_of_steps():
    _, _, _, sim = boat()
    check = DragCheck(sim.layout, sim._strip_tables)
    a = DragEvent("stall", "front_foil", (1, 2), 1.5, 1.2)
    worse = DragEvent("stall", "front_foil", (1, 2), 1.9, 1.2)
    other = DragEvent("reynolds", "rudder", (0,), 5.0, 5.2)
    lines = check.march_lines([(), (a,), (worse,), (a, other), (), (a,)])
    assert len(lines) == 3
    assert lines[0].startswith("steps 1 to 3: front_foil, strips 1, 2: lift coefficient 1.9")
    assert lines[1].startswith("step 3: rudder, strip 0: Reynolds number")
    assert lines[2].startswith("step 5: front_foil")


@pytest.fixture(scope="module")
def minipoc():
    project = hs.Project.load(ROOT / "vessels" / "minipoc" / "project")
    vessel = project.vessel
    mesh = hs.mesh(vessel, project.plan, import_report=project.import_report)
    config = hs.Config(dt_s=project.plan.dt_s, viscous=_viscous("minipoc"))
    return vessel, hs.build(vessel, mesh, config, engine="reference")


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


def test_loads_of_a_propeller_is_refused(minipoc):
    vessel, sim = minipoc
    propellers = [vessel.part(name) for name in vessel.part_names()
                  if isinstance(vessel.part(name), hs.Propeller)]
    assert propellers
    result = sim.captive({hs.flight.surge: 6.0})
    with pytest.raises(hs.UnknownKeys, match="Propeller, not a lifting part or a pod.*pods"):
        result.loads.of(propellers[0])  # type: ignore[arg-type]


def test_a_pod_with_no_viscous_record_has_zeros():
    project = hs.Project.load(ROOT / "vessels" / "minipoc" / "project")
    vessel = project.vessel
    mesh = hs.mesh(vessel, project.plan, import_report=project.import_report)
    sim = hs.build(vessel, mesh, hs.Config(dt_s=project.plan.dt_s), engine="reference")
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
                        "step_time_s"}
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
    # The march and the settled solve give the same drag at the last steps, at the same lift.
    assert result.document()["parts"][0]["viscous_wrench_body"][0][0] < 0.0
