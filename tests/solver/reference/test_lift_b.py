"""Part B of the lift corrections in the reference engine (lift-corrections design 6.3, 6.4 C3).

The test tables are `linear_table` of the Task 3 tests with a knee: the lift is linear inside
the fit window (+-4 deg), so the viscous line is exact, and above `KNEE_DEG` the slope changes
(`_knee_table`). Part A then gives the line, and only part B gives the knee.
"""

from __future__ import annotations

import dataclasses
import math
import warnings

import numpy as np
import pytest

import hydrosandbox as hs
from hydrosandbox.errors import MissingKeys
from hydrosandbox.sim.engines import ReferenceEngine
from hydrosandbox.sim.simulator import captive_solve, largest_span_m
from hydrosandbox.sim.validity import SECTION_FLAP_KIND, DragCheck
from hydrosandbox.solver.drag_tables import StripDrag, strip_tables
from hydrosandbox.solver.layout import layout
from hydrosandbox.solver.lift_tables import (
    COUPLING_BAND,
    LIFT_COUPLING_RESIDUAL_KIND,
    _trilinear,
    coupling_line,
    coupling_pass,
    effective_incidence,
    lattice_cl,
    lift_branch_of,
    part_b_drag,
    read_cl,
    read_factors,
    strip_attached_incidence,
    strip_lift,
    strip_pitch_rate,
    table_cl,
)
from hydrosandbox.solver.reference.step import (
    CAPTIVE_SOLVES,
    FlowSettings,
    FlowState,
    StepInput,
    StepOutput,
    step,
)
from tests.solver.test_lift_tables import (
    ALPHA_DEG,
    NU,
    TWO_PI,
    _craft_and_layout,
    _solve_with,
    _table_for_airfoil,
    linear_table,
)

SPEED = 6.0
CHORD = 0.2
KNEE_DEG = 6.0
AIRFOIL = hs.Airfoil.naca4("0012")


def _nu(alpha_rad: float, speed: float = SPEED) -> np.ndarray:
    return np.array([speed * math.cos(alpha_rad), 0.0, speed * math.sin(alpha_rad), 0, 0, 0])


def _knee_table(a, alpha_0, after, tau=0.0, flap_at=None, knee_deg=KNEE_DEG):
    """A table with `cl = a x` for `x <= knee` and `a knee + after (x - knee)` above it, where
    `x = alpha - alpha_0 + tau flap` and `knee` is `knee_deg` (rad). Linear in the fit window
    when `knee_deg` is above the largest `x` of the window."""
    table = _table_for_airfoil(AIRFOIL, a, alpha_0, tau, flap_at)
    knee = math.radians(knee_deg)
    x = (np.radians(ALPHA_DEG)[None, :] - alpha_0 + tau * table.flap_rad[:, None])
    cl = np.where(x <= knee, a * x, a * knee + after * (x - knee))
    full = np.broadcast_to(cl[None, :, None, :], table.cl.shape).copy()
    return dataclasses.replace(table, cl=full)


def _wing(half_span, flap_at=None):
    return _craft_and_layout(AIRFOIL, 4, flap_at=flap_at, span=half_span)


def _records(craft, lay, table, **fields):
    solve = _solve_with((table,), **fields)
    tables = strip_tables(craft, lay, solve)[0]
    lift = strip_lift(craft, lay, solve, tables)[0]
    assert lift is not None
    return solve, tables, lift


def _captive(lay, solve, nu, tables, lift):
    return captive_solve(lay, solve, nu, {}, largest_span_m(lay), tables=tables, lift=lift)


def _settings(tables, lift):
    return FlowSettings(dt_s=0.005, te_fraction=0.25, wake_length_m=2.0, density_kgm3=1025.0,
                        wake_core=0.0, free_wake_m=None, tables=tables, lift=lift)


def _middle(lay):
    """The strip at the middle of the span (the strips run along y)."""
    y = lay.collocation[lay.te_ring, 1]
    return int(np.argmin(np.abs(y)))


def _log_re(speed):
    return math.log10(speed * CHORD / NU)


def test_lattice_cl_has_the_sign_of_the_table():
    """`lattice_cl` is positive for a lift toward the upper side, as the `cl` of a table: a flat
    foil at +4 deg gives a positive lift coefficient on each strip, near `2 pi alpha`."""
    craft, lay = _wing(4.0)
    solve, tables, _ = _records(craft, lay, _knee_table(TWO_PI, 0.0, TWO_PI))
    out = _captive(lay, solve, _nu(math.radians(4.0)), tables, None)
    cl = lattice_cl(out.gamma[lay.te_ring], np.full(len(lay.te_ring), SPEED), lay.strip_chord_m)
    assert np.all(cl > 0.0)
    assert cl[_middle(lay)] == pytest.approx(TWO_PI * math.radians(4.0), rel=0.1)
    assert out.drag is not None
    # The drag read takes the speed from the onset vector (1 ulp from SPEED).
    np.testing.assert_allclose(cl, out.drag.strip_cl, rtol=1e-14)


@pytest.mark.parametrize("flap_deg", [0.0, 5.0])
def test_one_pass_closes_a_2d_strip(flap_deg):
    """The alpha method of `kontogiannis2021` eq. 9 (`alpha_e` minus the summed correction
    `D`): a strip whose lattice gives the corrected 2-D line at the incidence `alpha` with the
    correction `D`, `cl_l = a_v (alpha + D - alpha_0v + tau_v delta)`, gets in one pass
    `cl_l + a_v d_alpha = cl_v(alpha)`. Without `- D` (design 6.3 step 2 as printed) the pass
    reads the table at `alpha + D` and the fixed point is the knee."""
    flap_at = 0.75 if flap_deg else None
    craft, lay = _wing(0.8, flap_at=flap_at)
    # Knee at 9 deg: above the window (x up to 4 + 1.7 + 2.5 deg), so the fit is exact.
    table = _knee_table(5.8, -0.03, 2.0, tau=0.5 if flap_at else 0.0, flap_at=flap_at,
                        knee_deg=9.0)
    _, _, lift = _records(craft, lay, table)
    count = len(lay.te_ring)
    speed, chord = np.full(count, SPEED), lay.strip_chord_m
    factors = read_factors(lift, speed, chord)
    flap = np.where(lay.strip_flap >= 0, math.radians(flap_deg), 0.0)
    tau_v = 0.5 if flap_at else 0.0
    alpha, correction = math.radians(12.0), np.full(count, 0.03)
    cl_l = 5.8 * (alpha + correction + 0.03 + tau_v * flap)
    d_alpha, difference = coupling_pass(lift, cl_l, speed, chord, flap, factors, correction)
    branch = lift_branch_of(table, "tripped")
    wanted = read_cl(branch, np.full(count, alpha), _log_re(SPEED), flap)
    np.testing.assert_allclose(cl_l + 5.8 * d_alpha, wanted, rtol=0.0, atol=1e-12)
    np.testing.assert_allclose(difference, wanted - cl_l, rtol=0.0, atol=1e-12)


def test_factors_slope_on_the_middle_strip():
    """C3, part A: with a linear table of slope `0.9 2 pi`, the lift slope of the middle strip
    of a foil of aspect ratio 40 (1 and 3 deg) is 0.9 times the slope of the lattice."""
    craft, lay = _wing(4.0)
    solve, tables, lift = _records(craft, lay, _table_for_airfoil(AIRFOIL, 0.9 * TWO_PI, 0.0,
                                                                  0.0))
    middle = _middle(lay)

    def slope(record):
        cl = []
        for alpha_deg in (1.0, 3.0):
            out = _captive(lay, solve, _nu(math.radians(alpha_deg)), tables, record)
            assert out.drag is not None
            cl.append(float(out.drag.strip_cl[middle]))
        return (cl[1] - cl[0]) / math.radians(2.0)

    ratio = slope(lift) / slope(None)
    print(f"\nC3 A: middle strip slope ratio {ratio:.6f} (f_s 0.9)")
    assert ratio == pytest.approx(0.9, rel=1e-3)


def test_converged_strip_lift_equals_the_table():
    """C3, part B: a foil of aspect ratio 40 at 9 deg, a table whose slope halves above 6 deg.
    The captive case with `lift="coupled"` (`CAPTIVE_SOLVES` solves): the middle strip lift is
    the table value at its effective incidence within `COUPLING_BAND`. Its effective incidence
    lies between that of part A alone (more lift, more induced incidence) and the geometric
    incidence: the coupling did not pull the lift to the knee."""
    craft, lay = _wing(4.0)
    table = _knee_table(TWO_PI, 0.0, 0.5 * TWO_PI)
    solve, tables, coupled = _records(craft, lay, table, lift="coupled")
    _, _, factors = _records(craft, lay, table, lift="factors")
    alpha = math.radians(9.0)
    middle = _middle(lay)
    out_b = _captive(lay, solve, _nu(alpha), tables, coupled)
    out_a = _captive(lay, solve, _nu(alpha), tables, factors)
    assert out_a.lift_residual == 0.0 and not out_a.lift_incidence.any()
    assert out_a.drag is not None and out_b.drag is not None
    cl_b = float(out_b.drag.strip_cl[middle])
    alpha_e = cl_b / TWO_PI - float(out_b.lift_incidence[middle])
    alpha_a = float(out_a.drag.strip_cl[middle]) / TWO_PI
    table_value = float(read_cl(lift_branch_of(table, "tripped"), alpha_e, _log_re(SPEED), 0.0))
    print(f"\nC3 B captive ({CAPTIVE_SOLVES} solves): residual {out_b.lift_residual:.3e}, "
          f"middle |cl - cl_v(alpha_e)| {abs(cl_b - table_value):.3e}, alpha_e "
          f"{math.degrees(alpha_e):.3f} deg (A alone {math.degrees(alpha_a):.3f} deg)")
    assert out_b.lift_residual <= COUPLING_BAND
    assert abs(cl_b - table_value) <= COUPLING_BAND
    assert alpha_a < alpha_e < alpha
    assert cl_b < float(out_a.drag.strip_cl[middle])


def test_march_reaches_the_band_at_two_passes():
    """C3 in a march at `lift_passes=2` (the default): each of 40 steps of the foil of aspect
    ratio 40 at 9 deg from rest has a residual in the band, and at the end the middle strip is
    past the knee (the test is not in the linear part). The residuals are printed (the record of
    K). Measured: largest 1.2e-3 (step 15), 9.6e-5 at step 40."""
    craft, lay = _wing(4.0)
    _, tables, lift = _records(craft, lay, _knee_table(TWO_PI, 0.0, 0.5 * TWO_PI),
                               lift="coupled")
    assert lift.passes == 2
    state, settings = FlowState.start(lay), _settings(tables, lift)
    residuals, out = [], None
    for _ in range(40):
        out = step(lay, settings, state, StepInput(_nu(math.radians(9.0)), {}))
        assert isinstance(out, StepOutput), out
        residuals.append(out.lift_residual)
        assert LIFT_COUPLING_RESIDUAL_KIND not in [line.kind for line in out.health_lines]
    print("\nC3 B march, K = 2: residuals " + ", ".join(f"{r:.2e}" for r in residuals[::5])
          + f"; largest {max(residuals):.2e}")
    assert max(residuals) <= COUPLING_BAND
    middle = _middle(lay)
    assert isinstance(out, StepOutput) and out.drag is not None
    alpha_e = float(out.drag.strip_cl[middle]) / TWO_PI - float(state.lift_incidence[middle])
    assert alpha_e > math.radians(KNEE_DEG)


def _coupled_wing(**fields):
    """A foil of aspect ratio 8 with a table that is flat above the knee (a hard case)."""
    craft, lay = _wing(0.8)
    solve, tables, lift = _records(craft, lay, _knee_table(TWO_PI, 0.0, 0.0), lift="coupled",
                                   **fields)
    return lay, solve, tables, lift


def test_lift_incidence_is_a_state():
    """The sum of the corrections is in the state: a copy and a host form round trip give it
    with the same bits, and a step of each gives the same bits as a step of the state."""
    lay, _, tables, lift = _coupled_wing()
    settings, nu = _settings(tables, lift), _nu(math.radians(9.0))
    state = FlowState.start(lay)
    assert not state.lift_incidence.any() and state.lift_incidence.shape == (len(lay.te_ring),)
    for _ in range(60):  # 18 half chords: the stall delay has let the flow separate
        assert isinstance(step(lay, settings, state, StepInput(nu, {})), StepOutput)
    # The flat table lowers the lift of the strips past the knee.
    assert state.lift_incidence.min() < -1e-3 and state.lift_incidence.max() <= 1e-12
    copy = state.copy()
    assert copy.lift_incidence is not state.lift_incidence
    np.testing.assert_array_equal(copy.lift_incidence, state.lift_incidence)
    arrays, record = state.host_form()
    back = FlowState.from_host_form(arrays, record)
    np.testing.assert_array_equal(back.lift_incidence, state.lift_incidence)
    assert state.stall_delay[:, 0].any()
    for other in (copy, back):
        np.testing.assert_array_equal(other.stall_delay, state.stall_delay)
    del arrays["stall_delay"]  # a state kept before the stall delay: a steady section
    assert not FlowState.from_host_form(arrays, record).stall_delay.any()
    outs = [step(lay, settings, s, StepInput(nu, {})) for s in (state, copy, back)]
    for out in outs:
        assert isinstance(out, StepOutput)
    for one, other in ((state, copy), (state, back)):
        np.testing.assert_array_equal(one.lift_incidence, other.lift_incidence)
        np.testing.assert_array_equal(one.gamma, other.gamma)


def test_old_host_form_is_refused_with_a_message():
    """Review focus 5: a host form of a state kept before part B (no `lift_incidence`) is
    refused with a message that names the array, not a `KeyError`."""
    lay, _, tables, lift = _coupled_wing()
    state = FlowState.start(lay)
    assert isinstance(step(lay, _settings(tables, lift), state,
                           StepInput(_nu(math.radians(2.0)), {})), StepOutput)
    arrays, record = state.host_form()
    old = {name: array for name, array in arrays.items() if name != "lift_incidence"}
    with pytest.raises(MissingKeys, match="saved state has no lift_incidence"):
        FlowState.from_host_form(old, record)


def test_zero_speed_and_reverse_flow_give_no_fault():
    """Review focus 4: a step with no speed (`nu` 0), then steps in reverse flow (`nu[0] < 0`),
    run the passes of part B with no fault and no warning: at speed 0 `cl_l` is 0 (no
    division), and the factors are read at the lowest node."""
    lay, _, tables, lift = _coupled_wing()
    state, settings = FlowState.start(lay), _settings(tables, lift)
    reverse = np.array([-1.0, 0.0, 0.1, 0.0, 0.0, 0.0])
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        for nu in (np.zeros(6), reverse, reverse):
            out = step(lay, settings, state, StepInput(nu, {}))
            assert isinstance(out, StepOutput), out
            assert np.isfinite(out.lift_residual) and np.all(np.isfinite(state.lift_incidence))


def test_residual_line_above_band():
    """A step and a captive case with a residual above the band give the line
    `lift coupling: residual <r> above 0.005 in cl`; a step in the band gives none.

    The hard case: a foil of aspect ratio 8 with a table that is flat above 6 deg. The march at
    one pass goes from 4 deg (in the linear part) to 30 deg in one step; some steps after the
    jump are above the band (the stall delay keeps a jump to 14 deg in the band). The captive case at 12 deg (`CAPTIVE_SOLVES` solves) ends at a
    residual of about 0.0099."""
    lay, solve, tables, lift = _coupled_wing(lift_passes=1)
    settings, state = _settings(tables, lift), FlowState.start(lay)
    for _ in range(40):
        assert isinstance(step(lay, settings, state, StepInput(_nu(math.radians(4.0)), {})),
                          StepOutput)
    above = 0
    for _ in range(10):
        out = step(lay, settings, state, StepInput(_nu(math.radians(30.0)), {}))
        assert isinstance(out, StepOutput), out
        said = [found for found in out.health_lines
                if found.kind == LIFT_COUPLING_RESIDUAL_KIND]
        if out.lift_residual > COUPLING_BAND:
            above += 1
            line = f"lift coupling: residual {out.lift_residual:.4f} above 0.005 in cl"
            assert said == [coupling_line(out.lift_residual)]
            assert coupling_line(out.lift_residual).text == line
            assert said[0].number == out.lift_residual - COUPLING_BAND
        else:
            assert said == []
    assert above > 0
    nu = _nu(math.radians(12.0))
    captive = captive_solve(lay, solve, nu, {}, largest_span_m(lay), tables=tables, lift=lift)
    print(f"\nhard case, captive: residual {captive.lift_residual:.4f}")
    assert captive.lift_residual > COUPLING_BAND
    run = ReferenceEngine(lay, solve, settings, largest_span_m(lay)).captive(nu, {}, pose=None)
    assert run.health_lines == (coupling_line(captive.lift_residual),)


def test_factors_setting_gives_no_residual_and_keeps_the_state():
    """`lift="factors"`: no pass of part B, residual 0.0, `lift_incidence` stays 0."""
    craft, lay = _wing(0.8)
    _, tables, lift = _records(craft, lay, _knee_table(TWO_PI, 0.0, 0.0), lift="factors")
    state = FlowState.start(lay)
    out = step(lay, _settings(tables, lift), state, StepInput(_nu(math.radians(12.0)), {}))
    assert isinstance(out, StepOutput)
    assert out.lift_residual == 0.0 and not state.lift_incidence.any()


def test_stall_line_of_lattice_and_factors_is_on_the_lift_coefficient():
    """With `"lattice"` and `"factors"` the outside-branch line of 19.36 is on the lift
    coefficient, as before part B."""
    craft, lay = _wing(0.8)
    _, tables, _ = _records(craft, lay, _knee_table(TWO_PI, 0.0, 0.0))
    count = len(lay.te_ring)
    drag = StripDrag(np.zeros((count, 3)), np.zeros((1, 6)), np.full(count, 50.0),
                     np.full(count, SPEED))
    lines = {mode: DragCheck(lay, tables, lift=mode).captive_lines(drag, np.zeros(0))
             for mode in ("lattice", "factors")}
    assert lines["factors"][0].text.endswith("the lift factors have no stall")
    assert lines["lattice"][0].text.endswith("the lift of the lattice has no stall")
    with pytest.raises(ValueError, match="coupled"):
        DragCheck(lay, tables, lift="coupled")


def _peak_wing():
    """A foil of aspect ratio 8 with a table whose lift peaks at 6 deg (the slope above the
    knee is -0.5 per rad), and its coupled solve and records."""
    craft, lay = _wing(0.8)
    table = _knee_table(TWO_PI, 0.0, -0.5)
    solve, tables, lift = _records(craft, lay, table, lift="coupled")
    return craft, lay, table, solve, tables, lift


def test_coupled_stall_line_is_on_the_effective_incidence():
    """R16: with `"coupled"` a strip whose effective incidence (with the summed corrections D)
    is past the incidence of the largest lift of its table gives the stall line, though its
    lift coefficient is inside the lift range of the table (B converged). Below the knee there
    is no line. The simulator (`engine="reference"`) gives the same line in its captive case.
    The speed is 2 m/s: the Reynolds number (3.4e5) is inside the axis of the table."""
    craft, lay, _, solve, tables, lift = _peak_wing()
    check = DragCheck(lay, tables, lift="coupled", coupling=lift)
    lines = {}
    for alpha_deg in (3.0, 12.0):
        out = _captive(lay, solve, _nu(math.radians(alpha_deg), 2.0), tables, lift)
        assert out.drag is not None
        lines[alpha_deg] = check.captive_lines(out.drag, np.zeros(0), out.lift_incidence)
        print(f"\n{alpha_deg:g} deg: residual {out.lift_residual:.2e}, cl max "
              f"{out.drag.strip_cl.max():.3f}, lines {lines[alpha_deg]}")
    # The lift coefficient stays in the lift range of the table (largest 2 pi 6 deg = 0.658),
    # so a test on the lift coefficient would give no line.
    assert out.drag.strip_cl.max() < TWO_PI * math.radians(KNEE_DEG)
    assert lines[3.0] == ()
    assert len(lines[12.0]) == 1
    line = lines[12.0][0].text
    assert line.startswith("wing, strips ")
    assert ("is past the stall incidence or the end of the section table, limit 6 deg"
            in line)
    # Spec 6.3: the line says what is checked (docs/validation/dynamic_stall.md) and what is not.
    assert line.endswith("the lift follows the table (lift coupling), checked on one "
                         "wing in steady flow up to stall, and past it with a stall delay on one "
                         "wing and one rudder in pitch; the drag is read at the same incidence")
    with pytest.raises(ValueError, match="lift_incidence"):
        check.captive_lines(out.drag, np.zeros(0))
    counts = hs.PartMesh(chordwise=4, max_ring_aspect=4.0, tip_inset=0.0, least_strips=4)
    built = solve.with_(engine="reference", parts={"wing": counts})
    sim = hs.build(craft, hs.mesh_unchecked(craft, built), built)
    nu = _nu(math.radians(12.0), 2.0)
    health = sim.captive({hs.flight.surge: float(nu[0]), hs.flight.heave: float(nu[2])}).health
    assert line in health


def test_table_cl_mixes_the_two_tables_of_a_strip():
    """`table_cl` on a strip between two sections is the `strip_mix` blend of `read_cl` of the
    two tables (the two tables have other knees and slopes)."""
    first, second = hs.Airfoil.naca4("0012"), hs.Airfoil.naca4("0009")
    foil = hs.Foil("wing", sections=(hs.Section((0.0, -1.0, 0.0), CHORD, first),
                                     hs.Section((0.0, 0.0, 0.0), CHORD, second),
                                     hs.Section((0.0, 1.0, 0.0), CHORD, first)))
    body = hs.Body(mass_kg=70.0, cg_m=(0.0, 0.0, 0.0),
                   inertia_cg_kgm2=((20.0, 0.0, 0.0), (0.0, 35.0, 0.0), (0.0, 0.0, 35.0)))
    craft = hs.Craft("wing", [foil], body=body)
    counts = hs.PartMesh(chordwise=4, max_ring_aspect=4.0, tip_inset=0.0, least_strips=8)
    lay = layout(craft, hs.mesh_unchecked(craft, _solve_with(None, parts={"wing": counts})))
    one = _knee_table(5.8, -0.02, 2.0)
    two = dataclasses.replace(_knee_table(6.5, 0.01, -1.0, knee_deg=8.0),
                              section=_table_for_airfoil(second, 1.0, 0.0, 0.0).section,
                              name="second")
    solve = _solve_with((one, two))
    found = strip_tables(craft, lay, solve)[0]
    lift = strip_lift(craft, lay, solve, found)[0]
    assert lift is not None
    mix = lift.strip_mix
    assert ((mix > 0.0) & (mix < 1.0)).any()
    count = mix.size
    alpha = np.linspace(-0.1, 0.3, count)
    log_re = np.full(count, _log_re(2.0))
    flap = np.zeros(count)
    branches = [lift_branch_of(table, "tripped") for table in (one, two)]
    reads = [read_cl(branches[t], alpha, log_re, flap) for t in range(2)]
    column = lift.strip_table
    wanted = ((1.0 - mix) * np.choose(column[:, 0], reads)
              + mix * np.choose(column[:, 1], reads))
    np.testing.assert_allclose(table_cl(lift, alpha, log_re, flap), wanted, rtol=0.0,
                               atol=1e-14)


def test_attached_nodes_are_made_once_and_give_the_limits_of_before():
    """R18: the limit incidences of the stall test of part B are made one time at build
    (`StripLift.attached_rad`); `strip_attached_incidence` reads them. On the stall cases of
    `test_coupled_stall_line_is_on_the_effective_incidence` (3 and 12 deg at 2 m/s) the node
    values are the `argmin` / `argmax` rule on the lift of each table, and the strip limits are
    the same bits as the read of before (the `_trilinear` read of the node values made at each
    call, mixed with `strip_mix`)."""
    _, lay, _, solve, tables, lift = _peak_wing()
    for t in range(len(lift.n_re)):
        n_flap, n_re, n_alpha = int(lift.n_flap[t]), int(lift.n_re[t]), int(lift.n_alpha[t])
        sweep = lift.cl[t, :n_flap, :n_re, :n_alpha]
        for side, pick in enumerate((np.argmin, np.argmax)):
            wanted = lift.alpha0_rad[t] + lift.dalpha_rad[t] * pick(sweep, axis=-1)
            np.testing.assert_array_equal(lift.attached_rad[t, :n_flap, :n_re, side], wanted)
    for alpha_deg in (3.0, 12.0):
        out = _captive(lay, solve, _nu(math.radians(alpha_deg), 2.0), tables, lift)
        assert out.drag is not None
        speed = np.asarray(out.drag.strip_speed_ms)
        log_re = np.log10(speed * lay.strip_chord_m / lift.viscosity_m2s)
        flap = np.zeros(len(lay.te_ring))
        low, high = strip_attached_incidence(lift, log_re, flap)
        # The read of before, written out: each table, each side, then the mix.
        values = np.zeros((2, 2, flap.size))
        for column in range(2):
            for strip in range(flap.size):
                t = int(lift.strip_table[strip, column])
                counts = (int(lift.n_flap[t]), int(lift.n_re[t]), 1)
                y = np.clip((log_re[strip:strip + 1] - lift.log_re0[t]) / lift.dlog_re[t], 0,
                            counts[1] - 1)
                z = np.clip((flap[strip:strip + 1] - lift.flap0_rad[t]) / lift.dflap_rad[t], 0,
                            counts[0] - 1)
                for side in range(2):
                    values[column, side, strip] = _trilinear(
                        lift.attached_rad[t, :, :, side:side + 1], np.zeros(1), y, z, counts)[0]
        mixed = (1.0 - lift.strip_mix) * values[0] + lift.strip_mix * values[1]
        np.testing.assert_array_equal(low, mixed[0])
        np.testing.assert_array_equal(high, mixed[1])
        np.testing.assert_allclose(high, math.radians(KNEE_DEG), rtol=1e-14)


# Ruling R22 of the lift-corrections plan: past the flap axis of a table, part B reads the
# table at the axis end and adds the linear flap term of the fit, `a_v tau_v (delta - delta_c)`.
FLAP_PAST_LINE = ("the lift of part B uses the linear flap efficiency of the fit past the "
                  "limit")


def _flap_table():
    """The linear table of `_table_for_airfoil` (`a` 5.8, `alpha_0` -0.03, `tau` 0.5; flap axis
    -10 to 10 deg) with a hinge value on each point (`ch = -0.1 cl`), so that a simulator can
    be built with it (the hinge branch needs two points of a cell with a hinge value)."""
    table = _table_for_airfoil(AIRFOIL, 5.8, -0.03, 0.5, flap_at=0.75)
    return dataclasses.replace(table, ch_cl=table.cl[0].copy(), ch=-0.1 * table.cl[0])


def _line_cl(a, alpha_0, tau, alpha, flap):
    """The analytic line `a (alpha - alpha_0 + tau flap)` of `linear_table` (no clamp)."""
    return a * (alpha - alpha_0 + tau * flap)


@pytest.mark.parametrize("flap_deg", [15.0, -15.0])
@pytest.mark.parametrize("correction_rad", [0.0, 0.03])
def test_one_pass_closes_a_2d_strip_past_the_flap_axis(flap_deg, correction_rad):
    """R22: a flap past the flap axis of the table (nodes -10 to 10 deg). A strip whose lattice
    gives the corrected 2-D line, `cl_l = a_v (alpha + D - alpha_0v + tau_v delta)`, gets in
    one pass the linear line of the table continued past the axis,
    `cl_l + a_v d_alpha = a_v (alpha - alpha_0v + tau_v delta)`. With `D` 0 the pass adds 0
    (the strip is closed). Before R22 the pass read the table at the axis end and pulled the
    lift back to the lift of 10 deg of flap."""
    craft, lay = _wing(0.8, flap_at=0.75)
    a, alpha_0, tau = 5.8, -0.03, 0.5
    table = _table_for_airfoil(AIRFOIL, a, alpha_0, tau, flap_at=0.75)
    _, _, lift = _records(craft, lay, table, lift="coupled")
    count = len(lay.te_ring)
    speed, chord = np.full(count, SPEED), lay.strip_chord_m
    factors = read_factors(lift, speed, chord)
    flapped = lay.strip_flap >= 0
    assert flapped.all()
    flap = np.where(flapped, math.radians(flap_deg), 0.0)
    alpha, correction = math.radians(4.0), np.full(count, correction_rad)
    cl_l = _line_cl(a, alpha_0, tau, alpha + correction, flap)
    d_alpha, difference = coupling_pass(lift, cl_l, speed, chord, flap, factors, correction)
    wanted = _line_cl(a, alpha_0, tau, alpha, flap)
    np.testing.assert_allclose(cl_l + a * d_alpha, wanted, rtol=0.0, atol=1e-12)
    np.testing.assert_allclose(difference, wanted - cl_l, rtol=0.0, atol=1e-12)
    if correction_rad == 0.0:
        np.testing.assert_allclose(d_alpha, 0.0, rtol=0.0, atol=1e-13)


FLAP_SLOPE_BAND = 0.02
"""R22 check 2: the largest relative difference of the central flap slope at an end of the flap
axis from the one-sided slope inside the axis, on the wing of `_axis_wing`. The table is linear
in the flap and its fit is exact, so with R22 the lift past the axis continues the line of the
table: the slopes differ only by the change of the 3-D lattice lift with the flap angle (no
table term). Before R22 the central slope at an end was half the inside slope (the table lift
did not change past the end). Stated before the measure; measured 2.4e-5 at 0 deg and
2.9e-4 at 20 deg (the print)."""


def _axis_wing():
    """The wing of aspect ratio 2 with a flap at 0.75 c and a linear table whose flap axis is
    0 to 20 deg (as the kitefoil stabiliser, `task9` probe of the plan): `(lay, solve, tables,
    lift, factors, signal)`."""
    craft, lay = _wing(0.8, flap_at=0.75)
    table = dataclasses.replace(
        linear_table(5.8, -0.03, 0.5, flap_deg=(0.0, 5.0, 10.0, 15.0, 20.0)),
        section=_table_for_airfoil(AIRFOIL, 1.0, 0.0, 0.0).section, name=AIRFOIL.name,
        hinge_x_over_c=0.75)
    solve, tables, lift = _records(craft, lay, table, lift="coupled")
    _, _, factors = _records(craft, lay, table, lift="factors")
    return lay, solve, tables, lift, factors, lay.flap_signals[0]


def test_coupled_flap_lift_is_continuous_at_the_axis_ends():
    """R22: the coupled captive case of `_axis_wing` at 2 deg. The lift (force z of the wing)
    is continuous at the two ends of the flap axis (0 and 20 deg), and the central flap slope
    there (step 0.1 deg, the step of the trim difference) is within `FLAP_SLOPE_BAND` of the
    one-sided slope inside the axis. Before R22 it was about half (task 9 probe: the kitefoil
    trim from zero failed at 4 and 5 m/s). Part A (factors) gives the same slopes."""
    lay, solve, tables, lift, factors, signal = _axis_wing()
    nu, h = _nu(math.radians(2.0)), math.radians(0.1)

    def fz(record, flap_rad):
        out = captive_solve(lay, solve, nu, {signal: flap_rad}, largest_span_m(lay),
                            tables=tables, lift=record)
        return float(out.loads.part_wrench[0, 2])

    for end, inward in ((0.0, 1.0), (math.radians(20.0), -1.0)):
        at = fz(lift, end)
        jump = abs(fz(lift, end - inward * 1e-9) - at)
        central = (fz(lift, end + h) - fz(lift, end - h)) / (2.0 * h)
        inside = inward * (fz(lift, end + inward * h) - at) / h
        factors_central = (fz(factors, end + h) - fz(factors, end - h)) / (2.0 * h)
        print(f"\nflap axis end {math.degrees(end):g} deg: Fz {at:.4f} N, jump at 1e-9 rad "
              f"{jump:.2e} N, slope central {central:.3f}, inside {inside:.3f}, factors "
              f"{factors_central:.3f} N/rad; difference {abs(central / inside - 1.0):.2e}")
        assert jump <= 1e-9 * abs(inside) * 10.0
        assert abs(central / inside - 1.0) <= FLAP_SLOPE_BAND
        assert abs(central / factors_central - 1.0) <= FLAP_SLOPE_BAND


def test_flap_line_names_part_b_in_coupled_mode():
    """R22 health: a flap past the flap axis of the table gives the line of 19.36 ("flap angle
    ... is outside the axis of the section table ... the drag takes its value at the limit");
    with `lift="coupled"` it also says that part B uses the linear flap efficiency of the fit
    past the limit. With `"lattice"` and `"factors"` the text is as before. The simulator
    (`engine="reference"`) gives the same line in its captive case."""
    craft, lay = _wing(0.8, flap_at=0.75)
    solve, tables, lift = _records(craft, lay, _flap_table(), lift="coupled")
    count = len(lay.te_ring)
    drag = StripDrag(np.zeros((count, 3)), np.zeros((1, 6)), np.full(count, 0.3),
                     np.full(count, SPEED))
    flap = np.array([math.radians(15.0)])
    lines = {mode: DragCheck(lay, tables, lift=mode,
                             coupling=lift if mode == "coupled" else None).captive_lines(
                                 drag, flap, np.zeros(count))
             for mode in ("lattice", "factors", "coupled")}
    flap_lines = {mode: [line.text for line in found if line.kind == SECTION_FLAP_KIND]
                  for mode, found in lines.items()}
    print(f"\nflap lines: {flap_lines}")
    old = "flap angle 15 deg is outside the axis of the section table, limit 10 deg; the drag " \
          "takes its value at the limit"
    for mode in ("lattice", "factors"):
        assert len(flap_lines[mode]) == 1 and flap_lines[mode][0].endswith(old)
    assert len(flap_lines["coupled"]) == 1
    assert flap_lines["coupled"][0].endswith(f"{old}; {FLAP_PAST_LINE}")
    built = solve.with_(engine="reference",
                        parts={"wing": hs.PartMesh(chordwise=4, max_ring_aspect=4.0,
                                                   tip_inset=0.0, least_strips=4)})
    sim = hs.build(craft, hs.mesh_unchecked(craft, built), built)
    nu = _nu(math.radians(2.0))
    result = sim.captive(hs.Captive({hs.flight.surge: float(nu[0]),
                                     hs.flight.heave: float(nu[2])},
                                    {lay.flap_signals[0]: math.radians(15.0)}))
    said = [line.text for line in result.health_lines if line.kind == SECTION_FLAP_KIND]
    assert len(said) == 1 and said[0].endswith(f"{old}; {FLAP_PAST_LINE}")


def _angle_drag_table():
    """The knee table with the drag `0.01 + alpha^2`: past the knee the drag goes on with the
    incidence, where the lift does not."""
    table = _knee_table(TWO_PI, 0.0, 0.0)
    cd = 0.01 + np.radians(ALPHA_DEG) ** 2
    return dataclasses.replace(table, cd=np.broadcast_to(cd, table.cd.shape).copy())


@pytest.mark.parametrize("alpha_deg", (3.0, 12.0))
def test_the_drag_of_part_b_is_read_at_the_incidence_of_the_strip(alpha_deg):
    """The drag of each strip is that of its effective incidence, below and past the knee."""
    craft, lay = _wing(20.0)
    solve, tables, lift = _records(craft, lay, _angle_drag_table(), lift="coupled")
    out = _captive(lay, solve, _nu(math.radians(alpha_deg)), tables, lift)
    factors = read_factors(lift, out.drag.strip_speed_ms, lay.strip_chord_m)
    alpha_e, _ = effective_incidence(lift, out.drag.strip_cl, out.drag.strip_speed_ms,
                                     lay.strip_chord_m, np.zeros(len(lay.te_ring)), factors,
                                     out.lift_incidence)
    force = np.linalg.norm(out.drag.strip_drag_n, axis=1)
    cd = force / (0.5 * 1025.0 * out.drag.strip_speed_ms**2 * lay.strip_chord_m
                  * lay.strip_width_m)
    cells = np.interp(alpha_e, np.radians(ALPHA_DEG), 0.01 + np.radians(ALPHA_DEG) ** 2)
    np.testing.assert_allclose(cd, cells, rtol=1e-9)
    if alpha_deg > KNEE_DEG:
        assert cd[_middle(lay)] > 0.01 + 2.0 * math.radians(KNEE_DEG) ** 2


def _flap_drag_table():
    """`_flap_table` with a drag of the linear lift angle, `0.01 + (alpha - alpha_0 + tau flap)^2`:
    a flap of 1 deg has the drag of 0.5 deg of incidence."""
    table = _flap_table()
    x = np.radians(ALPHA_DEG)[None, :] + 0.03 + 0.5 * table.flap_rad[:, None]
    cd = np.broadcast_to((0.01 + x**2)[None, :, None, :], table.cd.shape)
    return dataclasses.replace(table, cd=cd.copy())


@pytest.mark.parametrize("flap_deg", (5.0, 10.0, 15.0, -15.0))
def test_the_drag_past_the_flap_axis_goes_on_as_the_lift(flap_deg):
    """Past the flap axis (10 deg) the rest of the flap angle is an incidence `tau_v` times as
    large, the same linear term as the lift has there: the drag goes on, it does not stop."""
    craft, lay = _wing(0.8, flap_at=0.75)
    _, _, lift = _records(craft, lay, _flap_drag_table(), lift="coupled")
    count = len(lay.te_ring)
    speed, chord = np.full(count, SPEED), lay.strip_chord_m
    flap = np.where(lay.strip_flap >= 0, math.radians(flap_deg), 0.0)
    factors = read_factors(lift, speed, chord)
    x = math.radians(2.0) + 0.03 + 0.5 * flap
    cd = part_b_drag(lift, 5.8 * x, speed, chord, flap, factors, np.zeros(count))
    flapped = lay.strip_flap >= 0
    assert flapped.any()
    np.testing.assert_allclose(cd[flapped], 0.01 + x[flapped] ** 2, rtol=3e-3)


@pytest.mark.parametrize("deg", [9.0, 14.0])
def test_a_settled_march_past_stall_has_the_correction_of_the_captive_case(deg):
    lay, solve, tables, lift = _coupled_wing()
    settings, state, nu = _settings(tables, lift), FlowState.start(lay), _nu(math.radians(deg))
    for _ in range(120):
        assert isinstance(step(lay, settings, state, StepInput(nu, {})), StepOutput)
    captive = captive_solve(lay, solve, nu, {}, largest_span_m(lay), tables=tables, lift=lift)
    # The captive case stops after `CAPTIVE_SOLVES` solves with a residual of about 0.01 in cl.
    assert state.lift_incidence == pytest.approx(captive.lift_incidence, abs=4e-3)


def _pitching(lay, settings, rate_sign, steps=110):
    """The lift coefficient of the middle strip and the state, for a pitch from 0 to 12 deg."""
    state, got, mid = FlowState.start(lay), [], _middle(lay)
    rate = 0.004 * 2.0 * SPEED / CHORD  # a reduced pitch rate of 0.004
    for i in range(steps):
        alpha = rate_sign * min(rate * i * settings.dt_s, math.radians(12.0))
        nu = _nu(alpha)
        nu[4] = rate_sign * rate if abs(alpha) < math.radians(12.0) else 0.0
        out = step(lay, settings, state, StepInput(nu, {}))
        assert isinstance(out, StepOutput)
        got.append(lattice_cl(out.gamma[lay.te_ring], np.full(len(lay.te_ring), SPEED),
                              lay.strip_chord_m)[mid])
    return np.array(got), state


def test_a_fast_pitch_goes_past_the_highest_lift_of_the_table_and_comes_back():
    craft, lay = _wing(2.0)
    table = _knee_table(TWO_PI, 0.0, -2.0, knee_deg=8.0)
    # The lower side is the mirror of the upper side.
    size = np.abs(table.alpha_deg)
    upper = table.cl[0, 0, 0]
    table = dataclasses.replace(table, cl=np.broadcast_to(
        np.sign(table.alpha_deg) * np.interp(size, table.alpha_deg, upper), table.cl.shape).copy())
    _, tables, lift = _records(craft, lay, table, lift="coupled")
    settings = dataclasses.replace(_settings(tables, lift), dt_s=0.02)
    top = TWO_PI * math.radians(8.0)
    got, state = _pitching(lay, settings, 1.0)
    assert got.max() > 1.05 * top
    assert got[-1] < 1.0 * top
    other, _ = _pitching(lay, settings, -1.0)
    assert other == pytest.approx(-got, abs=1e-9)
    assert np.isfinite(state.stall_delay).all()


def test_the_pitch_rate_of_a_strip_is_that_of_the_body_and_of_a_panel():
    craft, lay = _wing(1.0)
    _, _, lift = _records(craft, lay, _knee_table(TWO_PI, 0.0, TWO_PI), lift="coupled")
    moved = lay.geometry({})
    got = strip_pitch_rate(lift, lay, moved, moved, np.array([5.0, 0, 0, 0.3, 0.7, 0.2]),
                           np.zeros(len(lay.flap_signals)), 0.01)
    assert got == pytest.approx(0.7, abs=1e-9)
    assert (lift.panel == -1).all()
