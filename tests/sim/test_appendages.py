"""The junction drag and the pod drag of the host (design 19.36). Each expected value is made in
the test by another path than the code: the formulas written out, the stations summed by hand,
the pose of a frame by `FrameTree.motion`."""

import dataclasses
from pathlib import Path
from typing import Literal

import numpy as np
import pytest

import hydrosandbox as hs
from hydrosandbox.sim.appendages import (
    appendage_loads,
    appendages,
    friction_free,
    friction_tripped,
    junction_coefficient,
)
from hydrosandbox.solver.layout import layout

ROOT = Path(__file__).parents[2]
RHO, NU = 1025.0, 1.189e-6
FORWARD = np.array([6.0, 0.0, 0.0, 0.0, 0.0, 0.0])


def _made(vessel, mesh_plan=None):
    plan = mesh_plan or hs.MeshPlan.for_vessel(
        vessel, dt_s=0.005, reference_speed_ms=6.0, speed_range_ms=(4.0, 10.0)
    )
    mesh = hs.mesh(vessel, plan)
    return vessel, appendages(vessel, mesh, layout(vessel, mesh))


@pytest.fixture(scope="module")
def boat():
    return _made(hs.reference_boat())


@pytest.fixture(scope="module")
def minipoc():
    project = hs.Project.load(ROOT / "vessels" / "minipoc" / "project")
    vessel = project.vessel
    mesh = hs.mesh(vessel, project.plan, import_report=project.import_report)
    return vessel, appendages(vessel, mesh, layout(vessel, mesh))


@pytest.fixture(scope="module")
def kitefoil():
    project = hs.Project.load(ROOT / "vessels" / "kitefoil" / "project")
    vessel = project.vessel
    mesh = hs.mesh(vessel, project.plan, import_report=project.import_report)
    return vessel, appendages(vessel, mesh, layout(vessel, mesh))


def _zero_angles(vessel):
    return {signal: 0.0 for signal in vessel.frames.joint_signals()}


def _viscous(transition: Literal["tripped", "free"] = "tripped"):
    return hs.Viscous((), transition=transition, viscosity_m2s=NU)


def test_friction_lines():
    assert friction_tripped(1.904e6) == pytest.approx(0.00409, abs=5e-6)
    assert friction_free(1.904e6) == pytest.approx(0.00321, abs=5e-6)


def test_the_junction_coefficient():
    assert junction_coefficient(0.18) == pytest.approx(0.5008, abs=1e-4)
    assert junction_coefficient(0.12) == pytest.approx(0.1948, abs=1e-4)
    assert junction_coefficient(0.05) == 0.0


def _hand_pod_area(pod):
    area = 0.0
    for (x0, r0), (x1, r1) in zip(pod.stations[:-1], pod.stations[1:], strict=True):
        area += np.pi * (r0 + r1) * np.hypot(x1 - x0, r1 - r0)
    return area


def test_the_pod_drag_of_the_minipoc(minipoc):
    vessel, items = minipoc
    assert len(items.pods) == 2
    item = items.pods[0]
    assert item.wetted_m2 == pytest.approx(0.0595, rel=2e-3)
    assert item.wetted_m2 == pytest.approx(_hand_pod_area(item.pod), rel=1e-12)
    assert item.length_m == pytest.approx(0.3774, abs=5e-5)
    assert item.diameter_m == pytest.approx(0.055, abs=5e-5)
    angles = _zero_angles(vessel)
    tripped = appendage_loads(items, vessel.frames, FORWARD, angles, _viscous(), RHO)
    free = appendage_loads(items, vessel.frames, FORWARD, angles, _viscous("free"), RHO)
    force = tripped.pod_wrench[0, :3]
    assert force[0] == pytest.approx(-4.97, rel=0.01)
    assert force[1] == pytest.approx(0.0, abs=1e-9) and force[2] == pytest.approx(0.0, abs=1e-9)
    ratio = free.pod_wrench[0, 0] / tripped.pod_wrench[0, 0]
    assert ratio == pytest.approx(0.00321 / 0.00409, rel=2e-3)


def _end_section(part, end):
    section = part.sections[0 if end == 0 else -1]
    return section.airfoil.thickness_ratio * section.chord_m, section.airfoil.thickness_ratio


def test_the_junctions_of_the_minipoc_and_the_boat(boat, minipoc):
    for (vessel, items), count in ((minipoc, 4), (boat, 2)):
        assert len(items.junctions) == count
        loads = appendage_loads(
            items, vessel.frames, FORWARD, _zero_angles(vessel), _viscous(), RHO
        )
        for row, item in enumerate(items.junctions):
            thickness, ratio = _end_section(item.part, 1)
            want = 0.5 * RHO * 6.0**2 * thickness**2 * max(17.0 * ratio**2 - 0.05, 0.0)
            assert item.thickness_m == pytest.approx(thickness, rel=1e-12)
            assert loads.junction_wrench[row, 0] == pytest.approx(-want, rel=1e-9)
        assert loads.total[0] == pytest.approx(
            loads.junction_wrench[:, 0].sum() + loads.pod_wrench[:, 0].sum()
        )
    assert {item.part.name for item in minipoc[1].junctions} == {
        "front_strut_port",
        "front_strut_stbd",
        "rudder_port",
        "rudder_stbd",
    }


def test_a_junction_on_a_rake_frame_moves_with_it(minipoc):
    vessel, items = minipoc
    index = next(i for i, item in enumerate(items.junctions) if item.part.name == "rudder_port")
    item = items.junctions[index]
    signal = vessel.frames.joint_signal(item.part.frame)
    assert signal is not None
    angles = _zero_angles(vessel)
    angles[signal] = 0.15
    loads = appendage_loads(items, vessel.frames, FORWARD, angles, _viscous(), RHO)
    pose = vessel.frames.motion(item.part.frame, angles)
    point = pose.rotation @ item.point_m + pose.position_m
    assert not np.allclose(point, item.point_m)
    force = loads.junction_wrench[index, :3]
    onset = -(FORWARD[:3])
    assert force @ onset > 0.0 and np.allclose(np.cross(force, onset), 0.0, atol=1e-9)
    assert loads.junction_wrench[index, 3:] == pytest.approx(np.cross(point, force), abs=1e-9)
    # The item at zero angles gives another arm.
    flat = appendage_loads(items, vessel.frames, FORWARD, _zero_angles(vessel), _viscous(), RHO)
    assert not np.allclose(flat.junction_wrench[index, 3:], loads.junction_wrench[index, 3:])


def test_the_kitefoil_has_no_junction_and_one_pod(kitefoil):
    vessel, items = kitefoil
    assert items.junctions == () and len(items.pods) == 1
    nu = np.array([4.0, 0.0, 0.0, 0.0, 0.0, 0.0])
    loads = appendage_loads(items, vessel.frames, nu, _zero_angles(vessel), _viscous(), RHO)
    assert loads.junction_wrench.shape == (0, 6)
    assert loads.pod_wrench[0, 0] < 0.0


def test_no_motion_gives_no_force(minipoc):
    vessel, items = minipoc
    loads = appendage_loads(
        items, vessel.frames, np.zeros(6), _zero_angles(vessel), _viscous(), RHO
    )
    assert not loads.total.any()


def test_a_thin_strut_gives_a_note_and_no_term():
    base = hs.reference_boat()
    strut = base.parts.front_strut
    thin = hs.Airfoil.naca4("0004")
    sections = tuple(dataclasses.replace(s, airfoil=thin) for s in strut.sections)
    vessel = hs.Vessel(
        "thin",
        base.parts._replace(front_strut=dataclasses.replace(strut, sections=sections)),
        frames=base.frames,
    )
    vessel, items = _made(vessel)
    row = next(i for i, item in enumerate(items.junctions) if item.part.name == "front_strut")
    assert items.junctions[row].coefficient == 0.0
    assert any("front_strut" in note and "0.054" in note for note in items.notes)
    loads = appendage_loads(items, vessel.frames, FORWARD, _zero_angles(vessel), _viscous(), RHO)
    assert not loads.junction_wrench[row].any()
    assert loads.junction_wrench[1 - row, 0] < 0.0
