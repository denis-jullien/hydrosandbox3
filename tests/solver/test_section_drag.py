"""The section drag of a strip in the reference engine (design 19.36, "The section drag of a
strip")."""

import dataclasses
import hashlib
from pathlib import Path

import numpy as np
import pytest
from helpers import AF, BODY_PART
from table_fixture import make_table

import hydrosandbox as hs
from hydrosandbox.sim.simulator import captive_solve, largest_span_m
from hydrosandbox.sim.water import Calm
from hydrosandbox.solver.drag_tables import StripDrag, read_strip_drag, strip_tables
from hydrosandbox.solver.layout import layout
from hydrosandbox.solver.reference.drag import section_drag
from hydrosandbox.solver.reference.march import MarchInput, march
from hydrosandbox.solver.reference.step import FlowSettings, onset_of_body

TABLES = Path(__file__).parents[1] / "data" / "tables"
RHO = 1025.0
CHORD_M = 0.1

PINNED_MARCH = "ea187ee72230306921c019761144f3389c1bc9afabaf9c1da7d330fa6c029fae"
"""The SHA-256 of the bytes of `part_wrench` of `_boat_march` with no tables, made at commit
51e3b58 (before the section drag): the lattice loads of the reference must not change."""

# `PINNED_MARCH` was made at 24 OpenBLAS threads (tests/conftest.py, RECORD_BLAS_THREADS). The
# whole module runs at that count: its module fixture `boat` is made in the setup of its first
# test.
pytestmark = pytest.mark.record_blas_threads


def _plate():
    """A flat rectangular foil (NACA 0012) of span 1 m and chord 0.1 m, 4 x 10 rings, no tip
    inset: `(vessel, layout)`."""
    foil = hs.Foil("plate", sections=(hs.Section((0.25 * CHORD_M, -0.5, 0.0), CHORD_M, AF),
                                      hs.Section((0.25 * CHORD_M, 0.5, 0.0), CHORD_M, AF)))
    vessel = hs.Craft("plate", [foil], body=BODY_PART)
    aspect = (1.0 / 10) / (CHORD_M / 4) * (1.0 + 1e-9)
    part_plan = hs.PartMesh(chordwise=4, max_ring_aspect=aspect, tip_inset=0.0, least_strips=1)
    # "none": a check of stages 2 and 3 in unbounded water (free-surface design D1).
    plan = hs.Solve(dt_s=CHORD_M / (4 * 6.0), reference_speed_ms=6.0, speed_range_ms=(4.0, 10.0),
                    parts={"plate": part_plan}, free_surface="none")
    return vessel, layout(vessel, hs.mesh_unchecked(vessel, plan))


def _with_tables(*tables: hs.SectionTable) -> hs.Solve:
    """The solve of `_plate` with the section tables `tables`: what `strip_tables` and
    `captive_solve` read of it (the transition, the viscosity, the core and the density)."""
    return hs.Solve(dt_s=CHORD_M / 24.0, reference_speed_ms=6.0, speed_range_ms=(4.0, 10.0),
                    tables=tables, free_surface="none")


def _table(cd=None):
    """The table of the fixture with no hinge, for NACA 0012; `cd(cl)` replaces its drag."""
    table = make_table(hinge=None)
    if cd is None:
        return table
    return dataclasses.replace(table, cd=cd(table.cl))


def _plate_solve(nu, cd=None):
    vessel, lay = _plate()
    solve = _with_tables(_table(cd))
    tables, _ = strip_tables(vessel, lay, solve)
    # No `lift`: the lift of the lattice (ruling R11 of the lift corrections). The tests of this
    # helper check the drag read itself, not the lift.
    solved = captive_solve(lay, solve, np.asarray(nu, dtype=float), {},
                           largest_span_m(lay), tables=tables)
    return lay, tables, solved


def _present(drag: StripDrag | None) -> StripDrag:
    assert isinstance(drag, StripDrag)
    return drag


def _incidence(alpha_deg, speed_ms=6.0):
    alpha = np.deg2rad(alpha_deg)
    return [speed_ms * np.cos(alpha), 0.0, speed_ms * np.sin(alpha), 0.0, 0.0, 0.0]


def _coefficient(lay, drag):
    """`cd` of each strip, from its force: `|dF| / (1/2 rho |V|^2 c w)`."""
    size = np.linalg.norm(drag.strip_drag_n, axis=1)
    return size / (0.5 * RHO * drag.strip_speed_ms**2 * lay.strip_chord_m * lay.strip_width_m)


def test_the_drag_of_a_rectangular_wing():
    nu = np.array([6.0, 0.0, 0.1, 0.0, 0.0, 0.0])
    _, _, solved = _plate_solve(nu, cd=lambda cl: np.full(cl.shape, 0.01))
    drag = _present(solved.drag)
    speed = float(np.linalg.norm(nu[:3]))
    want = 0.5 * RHO * speed**2 * CHORD_M * 0.01 * (-nu[:3] / speed)
    total = drag.strip_drag_n.sum(axis=0)
    np.testing.assert_allclose(total, want, rtol=1e-12, atol=0.0)
    np.testing.assert_allclose(drag.part_wrench[:, :3].sum(axis=0), want, rtol=1e-12)
    assert total[0] < 0.0
    assert drag.part_wrench.shape == (1, 6)


def test_each_strip_has_its_own_speed_in_a_yaw_rate():
    nu = np.array([6.0, 0.0, 0.0, 0.0, 0.0, 0.5])
    lay, _, solved = _plate_solve(nu)
    want = np.linalg.norm(nu[:3] + np.cross(nu[3:], lay.strip_point), axis=1)
    np.testing.assert_allclose(_present(solved.drag).strip_speed_ms, want, rtol=1e-14)
    assert np.ptp(want) > 0.4


def test_the_lift_coefficient_is_that_of_the_circulation():
    nu = np.array(_incidence(4.0))
    lay, tables, solved = _plate_solve(nu)
    drag = _present(solved.drag)
    want = 2.0 * solved.gamma[lay.te_ring] / (drag.strip_speed_ms * lay.strip_chord_m)
    np.testing.assert_allclose(drag.strip_cl, want, rtol=1e-14)
    assert (drag.strip_cl > 0.0).all()
    # A strip with no onset has no drag and no lift coefficient.
    still = section_drag(lay, lay.geometry(), solved.gamma, np.zeros((len(lay.te_ring), 3)),
                         tables, np.zeros(0), RHO)
    assert (still.strip_cl == 0.0).all() and (still.strip_drag_n == 0.0).all()
    assert (still.strip_speed_ms == 0.0).all() and (still.part_wrench == 0.0).all()


def test_the_drag_reads_the_table_by_the_lift():
    lay, tables, solved = _plate_solve(_incidence(6.0), cd=lambda cl: 0.01 + 0.01 * cl**2)
    drag = _present(solved.drag)
    cd = _coefficient(lay, drag)
    # The rule of the reading, at the lift of each strip.
    s = len(lay.te_ring)
    read = read_strip_drag(tables, drag.strip_cl, drag.strip_speed_ms, lay.strip_chord_m,
                           np.zeros(s))[0]
    np.testing.assert_allclose(cd, read, rtol=1e-12)
    # The formula of the table: the sweep is linear between nodes 0.05 apart in cl, and the
    # branch between 33 nodes over -1.6 to 1.2 (2.8 / 32 apart). So the parabola is high by
    # 0.01 (0.05^2 + 0.0875^2) / 4 = 2.54e-5 at most.
    np.testing.assert_allclose(cd, 0.01 + 0.01 * drag.strip_cl**2, rtol=0.0, atol=2.6e-5)
    assert np.ptp(cd) > 1e-4                      # the tips have less lift: less drag
    # The force is along the onset.
    onset = -np.asarray(_incidence(6.0))[:3]
    unit = drag.strip_drag_n / np.linalg.norm(drag.strip_drag_n, axis=1, keepdims=True)
    np.testing.assert_allclose(unit, np.tile(onset / np.linalg.norm(onset), (s, 1)),
                               rtol=0.0, atol=1e-15)


def test_a_lift_above_the_table_takes_the_end_value():
    lay, tables, solved = _plate_solve(_incidence(20.0))
    drag = _present(solved.drag)
    above = drag.strip_cl > 1.2                   # cl_high of the fixture table
    assert above.sum() >= 2
    s = len(lay.te_ring)
    end = read_strip_drag(tables, np.full(s, 1.2), drag.strip_speed_ms, lay.strip_chord_m,
                          np.zeros(s))[0]
    cd = _coefficient(lay, drag)
    np.testing.assert_allclose(cd[above], end[above], rtol=1e-12)
    assert np.isfinite(drag.strip_drag_n).all() and np.isfinite(drag.part_wrench).all()


def test_the_gust_is_in_the_onset_of_a_strip():
    vessel, lay = _plate()
    tables, _ = strip_tables(vessel, lay, _with_tables(_table()))
    # No `lift`: the lift of the lattice (ruling R11 of the lift corrections). This test checks
    # the speed of the onset of a strip with the gust, not the lift; the lattice is right here.
    settings = FlowSettings(dt_s=CHORD_M / 24.0, te_fraction=0.2, wake_length_m=2.0,
                            density_kgm3=RHO, wake_core=0.0, free_wake_m=None, tables=tables)
    nu = np.tile([6.0, 0.0, 0.0, 0.0, 0.0, 0.0], (2, 1))

    def gust(points, time_s):
        return np.tile([0.0, 0.0, -0.3 - time_s], (len(points), 1))

    out = march(lay, MarchInput(nu, ({}, {}), gust), settings)
    drag = _present(out.drag)
    for n, time_s in enumerate(out.time_s):
        want = np.linalg.norm([-6.0, 0.0, -0.3 - time_s])
        np.testing.assert_allclose(drag.strip_speed_ms[n], want, rtol=1e-14)
    # The water goes up (-z) through the plate: a positive incidence, a lift toward the upper
    # side.
    assert (drag.strip_cl > 0.0).all()


@pytest.fixture(scope="module")
def boat():
    vessel = hs.reference_boat()
    plan = hs.Solve(dt_s=0.005, reference_speed_ms=6.0, speed_range_ms=(4.0, 10.0), free_surface="none")
    mesh = hs.mesh(vessel, plan)
    plain = hs.build(vessel, mesh, dataclasses.replace(mesh.solve, engine="reference"))
    with_tables = hs.build(vessel, mesh, dataclasses.replace(
        mesh.solve, tables=hs.read_section_tables(TABLES / "boat"), engine="reference"))
    return vessel, plain, with_tables


def test_the_point_of_the_force_gives_the_moment(boat):
    vessel, _, sim = boat
    lay = sim.layout
    angles = {vessel.thing("rake", hs.Joint).angle: 0.05, vessel.thing("flap_port", hs.Flap).angle: 0.1}
    nu = np.array([6.0, 0.3, 0.2, 0.0, 0.0, 0.2])
    tables = sim._strip_tables
    # No `lift`: the lift of the lattice (ruling R11 of the lift corrections). This test checks
    # the point of the section drag and its read at `strip_cl`, not the lift. The simulator
    # passes its lift factors; the drag read at `strip_cl` is the same function with them.
    solved = captive_solve(lay, sim.solve, nu, angles, largest_span_m(lay), tables=tables)
    drag = _present(solved.drag)
    point = lay.geometry(angles).strip_point
    assert not np.allclose(point, lay.strip_point)    # the rake moves the aft parts
    parts = len(lay.part_names)
    moment = np.zeros((parts, 3))
    force = np.zeros((parts, 3))
    np.add.at(moment, lay.strip_part, np.cross(point, drag.strip_drag_n))
    np.add.at(force, lay.strip_part, drag.strip_drag_n)
    np.testing.assert_allclose(drag.part_wrench[:, 3:], moment, rtol=1e-12, atol=1e-15)
    np.testing.assert_allclose(drag.part_wrench[:, :3], force, rtol=1e-12, atol=1e-15)
    # The flap of a strip goes to the table: the strips of the port flap read 0.1 rad.
    flap = np.zeros(len(lay.te_ring))
    flap[lay.strip_flap == lay.flap_signals.index(vessel.thing("flap_port", hs.Flap).angle)] = 0.1
    assert (flap > 0.0).any()
    read = read_strip_drag(tables, drag.strip_cl, drag.strip_speed_ms, lay.strip_chord_m, flap)
    np.testing.assert_allclose(_coefficient(lay, drag), read[0], rtol=1e-12)


def _boat_march(sim, tables=None, steps=3):
    """The march of the reference boat at (6, 0, 0.1) m/s with the rake at 0.01 n rad at step n,
    no gust: `(march output, nu, angles)`."""
    settings = dataclasses.replace(sim._engine._settings, tables=tables)
    nu = np.tile([6.0, 0.0, 0.1, 0.0, 0.0, 0.0], (steps, 1))
    angles = tuple({sim.craft.thing("rake", hs.Joint).angle: 0.01 * n} for n in range(steps))
    return march(sim.layout, MarchInput(nu, angles, None), settings), nu, angles


def test_a_turning_joint_gives_the_strip_its_velocity(boat):
    _, _, sim = boat
    lay = sim.layout
    out, nu, angles = _boat_march(sim, sim._strip_tables)
    drag = _present(out.drag)
    steps, strips = nu.shape[0], len(lay.te_ring)
    assert drag.strip_drag_n.shape == (steps, strips, 3)
    assert drag.part_wrench.shape == (steps, len(lay.part_names), 6)
    assert drag.strip_cl.shape == drag.strip_speed_ms.shape == (steps, strips)
    elevator = lay.strip_part == lay.part_names.index("elevator")
    points = [lay.geometry(a).strip_point for a in angles]
    dt_s = sim.solve.dt_s
    for n in range(steps):
        body = onset_of_body(nu[n], points[n])
        joint = np.zeros_like(body) if n == 0 else (points[n] - points[n - 1]) / dt_s
        want = np.linalg.norm(body - joint, axis=1)
        np.testing.assert_allclose(drag.strip_speed_ms[n], want, rtol=1e-14)
        if n > 0:
            gap = np.abs(want - np.linalg.norm(body, axis=1))[elevator]
            assert gap.min() > 1e-3                 # the joint part is in the speed
    np.testing.assert_allclose(drag.strip_speed_ms[0], np.linalg.norm(
        onset_of_body(nu[0], points[0]), axis=1), rtol=1e-14)


def test_no_tables_no_drag_and_the_same_loads(boat):
    _, plain, sim = boat
    out, nu, angles = _boat_march(plain)
    assert out.drag is None
    digest = hashlib.sha256(np.ascontiguousarray(out.part_wrench).tobytes()).hexdigest()
    assert digest == PINNED_MARCH
    # With the tables the lattice loads are the same, bit for bit; the drag is in its own field.
    again, _, _ = _boat_march(plain, sim._strip_tables)
    assert again.part_wrench.tobytes() == out.part_wrench.tobytes()
    assert again.strip_force_n.tobytes() == out.strip_force_n.tobytes()
    lay = plain.layout
    assert captive_solve(lay, plain.solve, nu[0], angles[0], largest_span_m(lay)).drag is None
    # The reference engine of the simulator: drag with a viscous record only.
    for simulator, has in ((plain, False), (sim, True)):
        engine = simulator._engine
        state = engine.new_state()
        step = engine.step(state, nu[0], angles[0], Calm(None))
        captive = engine.captive(nu[0], angles[0], pose=None)
        run = engine.prescribed(nu, angles, None, None, poses=None, seas=None)
        for drag in (step.drag, captive.drag, run.drag):
            assert (drag is not None) is has
        if has:
            want = _present(_boat_march(sim, sim._strip_tables)[0].drag)
            assert _present(run.drag).strip_drag_n.tobytes() == want.strip_drag_n.tobytes()
            assert _present(step.drag).strip_drag_n.tobytes() == want.strip_drag_n[0].tobytes()
            assert _present(captive.drag).part_wrench.shape == (len(lay.part_names), 6)
