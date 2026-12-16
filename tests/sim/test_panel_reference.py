"""The moving panel on the reference engine (SiFly design 8.4, reference engine): the lift and
the roll of the panel angles in captive cases, the moment of a panel about its pivot, the rate
term of the signed arm, and a free-flight march with a step of the panel commands.

The craft is the panel wing of `tests/panel_wing.py` (flat, chord 0.2 m, the quarter chord at
x = 0); the march adds a tail with no flap. The section table is the formula table of
`tests/baseline/crafts.py` (`_formula_table`: `tests/table_fixture.py` with no hinge). Unbounded
water (`free_surface="none"`). The march has the mark `reference_slow` (its time is in the test).
Body axes: +x forward, +y starboard, +z down."""

from __future__ import annotations

import dataclasses
from functools import cache

import numpy as np
import pytest
from panel_wing import AF, BODY, CHORD_M, PIVOT, SPEED_MS, panel_craft, panel_solve
from table_fixture import make_table

import hydrosandbox as hs
from hydrosandbox.health import Kind
from hydrosandbox.sim.advance import FlapLoad, StepTable
from hydrosandbox.sim.engines import ReferenceEngine
from hydrosandbox.sim.trim import context_of, flow_state_of
from hydrosandbox.sim.validity import (
    HINGE_BORROWED_CELL_KIND,
    HINGE_FLAP_OUTSIDE_KIND,
    HINGE_LIFT_OUTSIDE_KIND,
    HINGE_REYNOLDS_OUTSIDE_KIND,
)
from hydrosandbox.solver.hinge import (
    HINGE_EMPTY_CELLS_KIND,
    HINGE_FREE_SETTING_KIND,
    HINGE_GAP_NOT_CHECKED_KIND,
    HINGE_LIFT_GAP_KIND,
)
from hydrosandbox.solver.layout import layout
from hydrosandbox.solver.reference.kernels import solve_steady, straight_wake
from hydrosandbox.solver.reference.loads import loads, segment_middles
from hydrosandbox.solver.reference.step import StepInput, StepOutput, collocation_onset, step
from hydrosandbox.solver.reference.wake import StepWake

FL = hs.flight
PANEL_RAD = 0.05
RHO = 1025.0
VELOCITIES = (FL.surge, FL.sway, FL.heave, FL.roll_rate, FL.pitch_rate, FL.yaw_rate)
HINGE_KINDS = frozenset((
    HINGE_LIFT_OUTSIDE_KIND, HINGE_BORROWED_CELL_KIND, HINGE_FLAP_OUTSIDE_KIND,
    HINGE_REYNOLDS_OUTSIDE_KIND, HINGE_FREE_SETTING_KIND, HINGE_LIFT_GAP_KIND,
    HINGE_GAP_NOT_CHECKED_KIND, HINGE_EMPTY_CELLS_KIND))
"""The kinds of the health lines of the hinge value (`sim.validity`, `solver.hinge`)."""


def _formula_table() -> hs.SectionTable:
    """The formula table of `tests/baseline/crafts._formula_table` for the NACA 0012 of the wing."""
    return dataclasses.replace(make_table(hinge=None), section=hs.section_id(AF), name=AF.name)


def _solve() -> hs.Solve:
    return panel_solve().with_(tables=(_formula_table(),), free_surface="none",
                               engine="reference")


@cache
def _sim() -> tuple[hs.Craft, hs.Simulator]:
    craft = panel_craft()
    return craft, hs.build(craft, hs.mesh(craft, _solve()), _solve())


def _captive(p_rad: float, s_rad: float) -> hs.Result:
    craft, sim = _sim()
    angles = {craft.thing("panel_p", hs.MovingPanel).angle: p_rad,
              craft.thing("panel_s", hs.MovingPanel).angle: s_rad}
    return sim.captive(hs.Captive({FL.surge: SPEED_MS}, angles))


def test_a_positive_panel_angle_gives_more_lift():
    # A positive angle moves the trailing edges down: more lift up, a force toward -z.
    rest = _captive(0.0, 0.0).total_wrench_body[2]
    up = _captive(PANEL_RAD, PANEL_RAD).total_wrench_body[2]
    down = _captive(-PANEL_RAD, -PANEL_RAD).total_wrench_body[2]
    print(f"\nF_z: rest {rest:.6g} N, +{PANEL_RAD} rad {up:.6g} N, -{PANEL_RAD} rad {down:.6g} N")
    # Measured 2026-12-16: rest 4.8e-15 N, up -931.85 N, down +931.85 N.
    assert up < rest < down


def test_differential_panels_roll_the_craft():
    # Port panel up (+), starboard panel down (-): more lift on the port side (y < 0), so a
    # positive roll moment (y F_z with y < 0 and F_z < 0).
    one = _captive(PANEL_RAD, -PANEL_RAD).total_wrench_body
    other = _captive(-PANEL_RAD, PANEL_RAD).total_wrench_body
    lift = abs(_captive(PANEL_RAD, PANEL_RAD).total_wrench_body[2])
    print(f"\nM_x {one[3]:.6g} and {other[3]:.6g} N m; F_z {one[2]:.3e} and {other[2]:.3e} N")
    # Measured 2026-12-16: +537.91 and -537.91 N m.
    assert one[3] > 0.0 > other[3]
    np.testing.assert_allclose(other[3], -one[3], rtol=1e-9, atol=0.0)
    # The wing is symmetric about y = 0: the two cases have the same lift. Both are near 0, so
    # the band is relative to the lift of the two panels up (no source: the band of the brief).
    assert abs(one[2] - other[2]) <= 1e-9 * lift


def test_a_panel_angle_outside_its_travel_is_refused():
    # The travel of the panels (-20 to 20 deg) bounds a captive angle, as for a flap
    # (`Simulator._check_angles`; the travel comes from the command map).
    with pytest.raises(hs.InvalidDefinition, match="panel_p"):
        _captive(0.5, 0.0)


def _pivot_moment(lay, geo, out, row: int, ends) -> float:
    """The moment of the rings of the row `row` about the line through `ends` (2, 3), by hand:
    each ring force at its load points (the strip rule of `loads.flap_moments`: a leading
    segment to its ring, a chordwise segment between two strips half to each ring, the unsteady
    force at the collocation point), about the unit axis from `ends[0]` to `ends[1]`."""
    a = ends[0]
    e = (ends[1] - ends[0]) / np.linalg.norm(ends[1] - ends[0])
    own = lay.ring_flap == row
    shared = lay.seg_strip_other >= 0
    share = np.where(shared, 0.5, 1.0)
    plus = own[lay.seg_plus]
    minus = shared & own[np.maximum(lay.seg_minus, 0)]
    weight = share * (plus.astype(float) + minus.astype(float))
    middle = segment_middles(geo)
    segments = np.einsum("mx,x->m", np.cross(middle - a, out.segment_force_n), e)
    rings = np.einsum("rx,x->r", np.cross(geo.collocation - a, out.ring_unsteady_n), e)
    return float(weight @ segments + rings[own].sum())


def test_the_panel_moment_is_about_the_pivot():
    # A steady solve with `panel_p` at +0.05 rad; the moment of the rings of `panel_p` about
    # the pivot line, by hand, against `Loads.flap_moment_nm` of the panel.
    craft = panel_craft()
    mesh = hs.mesh_unchecked(craft, panel_solve())
    lay = layout(craft, mesh)
    panel = craft.thing("panel_p", hs.MovingPanel)
    row = lay.flap_signals.index(panel.angle)
    geo = lay.geometry({panel.angle: PANEL_RAD})
    onset = np.array([-SPEED_MS, 0.0, 0.0])

    def onset_at(points):
        return np.tile(onset, (len(points), 1))

    wake = StepWake(straight_wake(geo.corners[lay.te_ring][:, [3, 2]], onset / SPEED_MS, 1e4))
    gamma = solve_steady(geo, lay.te_ring, onset_at(geo.collocation), wake)
    out = loads(lay, geo, gamma, np.zeros_like(gamma), onset_at(segment_middles(geo)), wake,
                gamma[lay.te_ring], RHO)
    # The pivot line of the lattice, its axis +y (a positive angle turns the trailing edge down).
    ends = mesh.of(craft.part("wing", hs.Foil)).pivot[0]
    np.testing.assert_allclose((ends[1] - ends[0]) / np.linalg.norm(ends[1] - ends[0]),
                               [0.0, 1.0, 0.0], rtol=0.0, atol=1e-15)
    want = _pivot_moment(lay, geo, out, row, ends)
    print(f"\npanel_p moment about its pivot {want:.6g} N m")
    assert abs(want) > 1e-3
    np.testing.assert_allclose(out.flap_moment_nm[row], want, rtol=1e-9, atol=0.0)


def test_the_rate_term_changes_sign_ahead_of_the_pivot():
    # `panel_p` turns at 1 rad/s, no body motion: the onset gets `flap_arm_m` along the
    # kinematic normal; the arm is +|arm| behind the pivot and -|arm| ahead of it.
    craft = panel_craft()
    lay = layout(craft, hs.mesh_unchecked(craft, panel_solve()))
    panel = craft.thing("panel_p", hs.MovingPanel)
    row = lay.flap_signals.index(panel.angle)
    geo = lay.geometry({panel.angle: PANEL_RAD})
    rate = np.zeros(len(lay.flap_signals))
    rate[row] = 1.0
    zero = np.zeros_like(geo.collocation)
    added = collocation_onset(geo, zero, zero, np.append(rate, 0.0)[lay.ring_flap])
    along = np.sum(added * geo.normals_kinematic, axis=1)
    own = lay.ring_flap == row
    # The distance from the pivot line (the y axis: the quarter chord at x = 0, z = 0).
    size = np.hypot(geo.collocation[:, 0], geo.collocation[:, 2])
    # The chord fraction of a collocation point: the leading edge at x = PIVOT * CHORD_M.
    ahead = own & ((PIVOT * CHORD_M - geo.collocation[:, 0]) / CHORD_M < PIVOT)
    behind = own & ~ahead
    assert ahead.any() and behind.any()
    np.testing.assert_allclose(along[behind], size[behind], rtol=0.0, atol=1e-12)
    np.testing.assert_allclose(along[ahead], -size[ahead], rtol=0.0, atol=1e-12)
    assert np.all(added[~own] == 0.0)


def test_the_flap_rows_of_a_step_are_the_rows_of_the_layout():
    # A flap after two panels (`flapped_tail`): the things of the step are in the order of
    # `Layout.flap_signals`, so the index of the tail flap is its row of the flap values (2).
    craft = panel_craft(flapped_tail=True)
    solve = panel_solve().with_(free_surface="none", engine="reference")
    sim = hs.build(craft, hs.mesh_unchecked(craft, solve), solve)
    table = StepTable(context_of(sim.trim_problem(motion=hs.STRAIGHT)))
    assert table.flap_things == (craft.thing("panel_p", hs.MovingPanel),
                                 craft.thing("panel_s", hs.MovingPanel),
                                 craft.thing("tail_flap", hs.Flap))
    assert table.flaps == frozenset(sim.layout.flap_signals)


def _tail_craft() -> hs.Craft:
    """The panel wing with a tail of chord 0.2 m and span 1 m with no flap, 1 m aft: the pitch
    moment of the tail lets the trim solve the pitch and the panel command (a plain value of the
    test, no source)."""
    wing = panel_craft()
    x = PIVOT * CHORD_M - 1.0
    tail = hs.Foil("tail", sections=(hs.Section((x, -0.5, 0.0), CHORD_M, AF),
                                     hs.Section((x, 0.5, 0.0), CHORD_M, AF)))
    return hs.Craft("panel_tail", [*wing.parts, tail], body=BODY, axes=hs.Axes.BODY,
                    actuators=list(wing.actuators))


def test_the_load_of_a_panel_is_its_pivot_moment():
    # Ruling T3-a: `flap_load_of` takes a moving panel: `section_nm` None (no hinge table; SiFly
    # design F10, L14), `lattice_nm` the moment of all its rings about its pivot line. The
    # craft of the march with 2 rings along the chord (measured 2026-12-16: trim 33 s, state
    # 3 s). One step from the trim with both panel commands 0.02 rad above the trim value, so
    # the panels turn in the step (a rate, an unsteady force). The step again on a copy of the
    # flow state of the trim gives the loads of the step (the engine is deterministic).
    craft = _tail_craft()
    solve = panel_solve(2).with_(tables=(_formula_table(),), free_surface="none",
                                 engine="reference")
    mesh = hs.mesh_unchecked(craft, solve)
    sim = hs.build(craft, mesh, solve)
    assert sim.solve.tables is not None  # the solve has section tables
    port = craft.thing("panel_p", hs.MovingPanel)
    stbd = craft.thing("panel_s", hs.MovingPanel)
    trim = sim.trim_problem(motion=hs.STRAIGHT, ties={stbd.command: port.command}).solve(
        {FL.surge: SPEED_MS})
    engine = sim._engine  # pyright: ignore[reportPrivateUsage]
    assert isinstance(engine, ReferenceEngine)
    flow = engine.copy_state(flow_state_of(trim))
    state = sim.state(trim, held=VELOCITIES)
    value = trim.angles[port.angle] + 0.02
    out = sim.advance(state, sim.command(trim).with_(port.command, value)
                      .with_(stbd.command, value))
    assert out.stepped
    lay = sim.layout
    wired = {s: out[s] for s in (*lay.joint_signals, *lay.flap_signals)}
    made = step(engine._layout, engine._settings, flow,  # pyright: ignore[reportPrivateUsage]
                StepInput(trim.nu, wired, None, None, None))
    assert isinstance(made, StepOutput)
    pivot = mesh.of(craft.part("wing", hs.Foil)).pivot
    for k, panel in enumerate((port, stbd)):
        row = lay.flap_signals.index(panel.angle)
        load = out.flap_load_of(panel)
        assert isinstance(load, FlapLoad)
        assert load.section_nm is None
        assert load.lattice_nm == float(made.loads.flap_moment_nm[row])
        want = _pivot_moment(lay, made.geometry, made.loads, row, pivot[k])
        print(f"\n{panel.name}: lattice_nm {load.lattice_nm:.6g} N m, by hand {want:.6g} N m")
        assert abs(want) > 1e-3
        # The band of `test_the_panel_moment_is_about_the_pivot`.
        np.testing.assert_allclose(load.lattice_nm, want, rtol=1e-9, atol=0.0)
        # The panel as an equal copy gives the same load.
        assert out.flap_load_of(dataclasses.replace(panel)) == load
    # A panel row of the section values holds 0.0 (`solver.hinge.flap_section_moments`): the
    # panel still gives None, never that 0.0.
    held = out._step  # pyright: ignore[reportPrivateUsage]
    assert held is not None
    zeros = dataclasses.replace(out, _step=held._replace(
        flap_section_nm=np.zeros(len(lay.flap_signals))))
    assert zeros.flap_load_of(port).section_nm is None
    # A thing that is not a flap or a panel is refused, with the panels in the text.
    with pytest.raises(hs.UnknownKeys,
                       match="the craft has no flap; the panels are panel_p, panel_s"):
        out.flap_load_of(hs.MovingPanel("other", 0.25, sections=(0, 1), limits_deg=(-1.0, 1.0)))


@pytest.mark.reference_slow
def test_a_march_with_a_panel_step_is_finite():
    # Measured 2026-12-16: 218 s (trim 133 s, state 9 s, 200 steps 71 s): a long march of the
    # reference, so it is in the reference tier (`pixi run test-reference`). The order of the
    # flap rows of a step is in the default tier
    # (`test_the_flap_rows_of_a_step_are_the_rows_of_the_layout`).
    # The trim at 6 m/s (the starboard panel command tied to the port one), then 200 steps with
    # the body velocities held; the two panel commands step from the trim value to 0.1 rad at
    # step 20.
    craft = _tail_craft()
    sim = hs.build(craft, hs.mesh(craft, _solve()), _solve())
    port = craft.thing("panel_p", hs.MovingPanel)
    stbd = craft.thing("panel_s", hs.MovingPanel)
    problem = sim.trim_problem(motion=hs.STRAIGHT, ties={stbd.command: port.command})
    trim = problem.solve({FL.surge: SPEED_MS})
    start = trim.angles[port.angle]
    print(f"\ntrim: pitch {trim[FL.pitch]:.6g} rad, panel {start:.6g} rad")
    state = sim.state(trim, held=VELOCITIES)
    command = sim.command(trim)
    kinds: set[Kind] = set()
    out = None
    handles = (*VELOCITIES, port.angle, port.rate, stbd.angle, stbd.rate)
    for n in range(200):
        value = 0.1 if n >= 20 else start
        out = sim.advance(state, command.with_(port.command, value).with_(stbd.command, value))
        assert out.stepped, n
        kinds.update(line.kind for line in out.health_lines)
        for part in craft.lifting_parts():
            assert np.all(np.isfinite(out.loads.of(part).wrench_body)), (n, part.name)
        assert all(np.isfinite(out[h]) for h in handles), n
        assert all(np.isfinite(v) for v in out.held_wrench.values()), n
    assert out is not None
    print(f"panel angles at the end {out[port.angle]:.9g} {out[stbd.angle]:.9g} rad; "
          f"kinds {sorted(k.name for k in kinds)}")
    assert abs(out[port.angle] - 0.1) < 1e-3 and abs(out[stbd.angle] - 0.1) < 1e-3
    assert not kinds & HINGE_KINDS
