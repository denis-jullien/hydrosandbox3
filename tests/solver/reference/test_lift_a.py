"""Part A of the lift corrections in the reference engine (lift-corrections design 6.2, 6.4).

The test craft is a rectangular foil of aspect ratio 8 (chord 0.2 m, span 1.6 m, 4 chordwise
rings) with one linear section table (`linear_table` of the Task 3 tests).
"""

from __future__ import annotations

import importlib
import math

import numpy as np
import pytest

import hydrosandbox as hs
from hydrosandbox.sim import simulator
from hydrosandbox.sim.simulator import captive_solve, largest_span_m
from hydrosandbox.solver.drag_tables import strip_tables
from hydrosandbox.solver.lift_tables import StripFactors, strip_lift, strip_potential
from hydrosandbox.solver.reference.kernels import ring_lift, solve_steady
from hydrosandbox.solver.reference.step import (
    FlowSettings,
    FlowState,
    StepInput,
    StepOutput,
    collocation_onset,
    onset_of_body,
    step,
)
from tests.solver.test_lift_tables import (
    TWO_PI,
    _craft_and_layout,
    _solve_with,
    _table_for_airfoil,
    parabola_airfoil,
)

step_module = importlib.import_module("hydrosandbox.solver.reference.step")
"""The module (`hydrosandbox.solver.reference` gives the function `step` under the same name)."""

SPEED = 6.0
HALF_SPAN = 0.8  # chord 0.2 m: aspect ratio 8


def _nu(alpha_rad: float) -> np.ndarray:
    return np.array([SPEED * math.cos(alpha_rad), 0.0, SPEED * math.sin(alpha_rad), 0, 0, 0])


def _wing(airfoil, flap_at=None):
    return _craft_and_layout(airfoil, 4, flap_at=flap_at, span=HALF_SPAN)


def _records(craft, lay, table, **fields):
    """`(solve, tables, lift)` of the one table `table`."""
    solve = _solve_with((table,), **fields)
    tables = strip_tables(craft, lay, solve)[0]
    return solve, tables, strip_lift(craft, lay, solve, tables)[0]


def _captive(lay, solve, nu, angles, tables, lift):
    return captive_solve(lay, solve, nu, angles, largest_span_m(lay), tables=tables, lift=lift)


def _close(actual, wanted, rtol):
    """Equal within `rtol` of the largest value of `wanted`."""
    scale = float(np.max(np.abs(wanted)))
    np.testing.assert_allclose(actual, wanted, rtol=0.0, atol=rtol * scale)


def _settings(tables, lift):
    return FlowSettings(dt_s=0.005, te_fraction=0.25, wake_length_m=2.0, density_kgm3=1025.0,
                        wake_core=0.0, free_wake_m=None, tables=tables, lift=lift)


def _march(lay, settings, nu, angles_of_steps):
    state = FlowState.start(lay)
    gammas = []
    for angles in angles_of_steps:
        out = step(lay, settings, state, StepInput(nu, angles))
        assert isinstance(out, StepOutput), out
        gammas.append(out.gamma)
    return gammas


def _cambered_flap_wing():
    """The cambered foil with a 25 % flap and a table equal to its own lattice line."""
    airfoil = parabola_airfoil(0.04)
    craft, lay = _wing(airfoil, flap_at=0.75)
    alpha_0p, tau_p = strip_potential(lay)
    table = _table_for_airfoil(airfoil, TWO_PI, float(alpha_0p[0]), float(tau_p[0]), 0.75)
    return craft, lay, table


def test_unit_factors_give_the_lattice_result():
    """C1: a table equal to the lattice line (f_s = f_d = 1, alpha_0v = alpha_0p) gives the
    circulation of the lattice within 1e-12 of its largest value: captive and a march with a
    flap that moves."""
    craft, lay, table = _cambered_flap_wing()
    solve, tables, lift = _records(craft, lay, table)
    assert lift is not None
    signal = lay.flap_signals[0]
    nu, angles = _nu(math.radians(3.0)), {signal: math.radians(4.0)}
    with_a = _captive(lay, solve, nu, angles, tables, lift)
    lattice = _captive(lay, solve, nu, angles, tables, None)
    _close(with_a.gamma, lattice.gamma, 1e-12)
    flaps = [{signal: math.radians(a)} for a in (0.0, 2.0, 5.0, 4.0)]
    marched = _march(lay, _settings(tables, lift), nu, flaps)
    plain = _march(lay, _settings(tables, None), nu, flaps)
    for got, want in zip(marched, plain, strict=True):
        _close(got, want, 1e-12)


@pytest.mark.parametrize("alpha_deg", [1.0, 4.0, 8.0])
def test_slope_factor_scales_the_lift(alpha_deg):
    """C2 (ruling R7): f_d = 1, incidence 0, f_s = 0.9 on all strips, steady captive case.

    The circulation and the strip lift coefficient (`strip_cl`, from the circulation) are
    0.9 times those of the lattice within 1e-12: the system is linear and the wake is in the
    matrix.

    The lift force is not exactly 0.9 times: the loads add the velocity that the bound rings and
    the wake rings induce at the segment middles, and that part of the force is quadratic in
    gamma (`lift = f Lin + f^2 Quad`). Measured `lift ratio - 0.9`: 1.26e-6 at 1 deg, 2.02e-5 at
    4 deg, 8.08e-5 at 8 deg (it grows as alpha squared; with f_s = 0.8 the model gives 3.6e-5,
    measured 3.59e-5 at 4 deg). The force check is `abs(ratio - f_s) < 1e-4`.
    """
    airfoil = hs.Airfoil.naca4("0012")
    craft, lay = _wing(airfoil)
    alpha_0p, _ = strip_potential(lay)
    table = _table_for_airfoil(airfoil, 0.9 * TWO_PI, float(alpha_0p[0]), 0.0)
    solve, tables, lift = _records(craft, lay, table)
    alpha = math.radians(alpha_deg)
    nu = _nu(alpha)
    with_a = _captive(lay, solve, nu, {}, tables, lift)
    lattice = _captive(lay, solve, nu, {}, tables, None)
    _close(with_a.gamma, 0.9 * lattice.gamma, 1e-12)
    assert with_a.drag is not None and lattice.drag is not None
    _close(with_a.drag.strip_cl, 0.9 * lattice.drag.strip_cl, 1e-12)
    # The lift: the force at right angles to the onset, in the plane of x and z.
    up = np.array([math.sin(alpha), 0.0, -math.cos(alpha)])
    ratio = float(with_a.loads.part_wrench[0, :3] @ up) / float(
        lattice.loads.part_wrench[0, :3] @ up)
    print(f"\nC2 at {alpha_deg:g} deg: lift ratio - 0.9 = {ratio - 0.9:.3e}")
    assert abs(ratio - 0.9) < 1e-4


def test_a_table_moves_the_zero_lift_angle_to_alpha_0v():
    """The camber term through a real table (ruling R8): flat foil (alpha_0p = 0), table with
    slope 2 pi and alpha_0v = -0.02 rad. At the incidence -0.02 rad (onset speed 6 m/s) the
    strips have no lift: the circulation is 0 at round-off, against that of the lattice at the
    same onset. Measured: 5.8e-16.

    The added incidence is `+speed * incidence_rad` toward the upper side (the side of
    `normals`). Spec 6.2 prints a minus in front of `|onset| (alpha_0p - alpha_0v)`: that is
    for another sign convention of the normal velocity. Its meaning, "moves the zero-lift angle
    of the strip from alpha_0p to alpha_0v", is what this test pins. With the minus the
    circulation would be 2 times that of the lattice."""
    airfoil = hs.Airfoil.naca4("0012")
    craft, lay = _wing(airfoil)
    table = _table_for_airfoil(airfoil, TWO_PI, -0.02, 0.0)
    solve, tables, lift = _records(craft, lay, table)
    heave = -SPEED * 0.02
    nu = np.array([math.sqrt(SPEED**2 - heave**2), 0.0, heave, 0.0, 0.0, 0.0])
    with_a = _captive(lay, solve, nu, {}, tables, lift)
    lattice = _captive(lay, solve, nu, {}, tables, None)
    ratio = float(np.max(np.abs(with_a.gamma)) / np.max(np.abs(lattice.gamma)))
    print(f"\nmax |gamma| at alpha_0v over the lattice: {ratio:.3e}")
    assert ratio < 1e-12


def test_added_incidence_equals_a_turn_of_the_onset():
    """An added incidence of 0.01 rad is a rise of the strip incidence (this fixes its sign).

    Flat foil (NACA 0012), onset along the chord, one wake for the two solves. A turn of the
    onset by `d` in the plane of the chord and the normal gives the normal velocity
    `U sin(d)` at each ring; the added incidence gives `U d`. The system is linear, so the
    circulation of the turn is `sin(d) / d` times that of the added incidence.

    Why not the full lattice at alpha + d (ruling R9): the turned onset also turns the straight
    wake (and the direction of the lift), and `U sin(d)` is not `U d` (`d^2 / 6` = 1.7e-5).
    Measured: 1.1e-5 on gamma, 1.55e-5 on the lift. That value is printed here, with no band.
    """
    airfoil = hs.Airfoil.naca4("0012")
    _, lay = _wing(airfoil)
    solve = _solve_with(None)
    d = 0.01
    nu = _nu(0.0)
    base = _captive(lay, solve, nu, {}, None, None)
    geometry, wake = base.geometry, base.wake
    count = len(lay.te_ring)
    factors = StripFactors(np.ones(count), np.ones(count), np.full(count, d),
                           np.zeros(count, dtype=bool))
    ring = ring_lift(lay, geometry, factors, np.full(count, SPEED), np.zeros(0))
    onset = onset_of_body(nu, geometry.collocation)
    added = solve_steady(geometry, lay.te_ring, onset, wake, point_part=lay.ring_part, lift=ring)
    # The turn that raises the incidence: the onset gets a part toward the upper side (-z).
    turned_nu = _nu(d)
    turned = solve_steady(geometry, lay.te_ring, onset_of_body(turned_nu, geometry.collocation),
                          wake, point_part=lay.ring_part)
    _close(added * math.sin(d) / d, turned, 1e-12)
    assert np.sum(added) > 0.0  # a rise of incidence gives lift (+gamma)
    # The full lattice at alpha + d (the wake and the loads turn too): recorded, no band.
    full = _captive(lay, solve, turned_nu, {}, None, None)
    print(f"\nlattice at alpha + d against the added incidence, gamma: "
          f"{float(np.max(np.abs(full.gamma - added)) / np.max(np.abs(full.gamma))):.3e}")


def test_flap_factor_equals_a_smaller_flap():
    """f_d = 0.6 at a flap angle of 10 deg gives the circulation of the lattice at 6 deg."""
    airfoil = hs.Airfoil.naca4("0012")
    _, lay = _wing(airfoil, flap_at=0.75)
    solve = _solve_with(None)
    signal = lay.flap_signals[0]
    nu = _nu(math.radians(2.0))
    six = _captive(lay, solve, nu, {signal: math.radians(6.0)}, None, None)
    ten = lay.geometry({signal: math.radians(10.0)})
    count = len(lay.te_ring)
    factors = StripFactors(np.ones(count), np.full(count, 0.6), np.zeros(count),
                           np.zeros(count, dtype=bool))
    ring = ring_lift(lay, ten, factors, np.full(count, SPEED), np.array([math.radians(10.0)]))
    gamma = solve_steady(ten, lay.te_ring, onset_of_body(nu, ten.collocation), six.wake,
                         point_part=lay.ring_part, lift=ring)
    _close(gamma, six.gamma, 1e-12)
    flapped = lay.ring_flap >= 0
    np.testing.assert_allclose(ring.normals_kinematic[flapped],
                               six.geometry.normals_kinematic[flapped], atol=1e-14)
    np.testing.assert_array_equal(ring.normals_kinematic[~flapped],
                                  ten.normals_kinematic[~flapped])


def test_flap_rate_term_is_scaled_by_f_d():
    """A march with f_d = 0.6 and the flap 0, 5, 10 deg gives the circulation of the lattice
    with the flap 0, 3, 6 deg: the flap rate is scaled by f_d too (step 2 and 3 have a rate)."""
    airfoil = hs.Airfoil.naca4("0012")
    craft, lay = _wing(airfoil, flap_at=0.75)
    alpha_0p, tau_p = strip_potential(lay)
    table = _table_for_airfoil(airfoil, TWO_PI, float(alpha_0p[0]), 0.6 * float(tau_p[0]), 0.75)
    _, tables, lift = _records(craft, lay, table)
    signal = lay.flap_signals[0]
    nu = _nu(math.radians(2.0))
    with_a = _march(lay, _settings(tables, lift), nu,
                    [{signal: math.radians(a)} for a in (0.0, 5.0, 10.0)])
    smaller = _march(lay, _settings(tables, None), nu,
                     [{signal: math.radians(a)} for a in (0.0, 3.0, 6.0)])
    for got, want in zip(with_a, smaller, strict=True):
        _close(got, want, 1e-12)


def test_collocation_onset_scales_the_flap_rate_by_f_d():
    """The flap rate term of `collocation_onset` with a `RingLift`: `f_d` times the rate, along
    the turned normals of the `RingLift`."""
    airfoil = hs.Airfoil.naca4("0012")
    _, lay = _wing(airfoil, flap_at=0.75)
    signal = lay.flap_signals[0]
    ten = lay.geometry({signal: math.radians(10.0)})
    six = lay.geometry({signal: math.radians(6.0)})
    count = len(lay.te_ring)
    factors = StripFactors(np.ones(count), np.full(count, 0.6), np.zeros(count),
                           np.zeros(count, dtype=bool))
    ring = ring_lift(lay, ten, factors, np.full(count, SPEED), np.array([math.radians(10.0)]))
    zero = np.zeros_like(ten.collocation)
    rate = np.where(lay.ring_flap >= 0, 2.0, 0.0)
    np.testing.assert_allclose(collocation_onset(ten, zero, zero, rate, lift=ring),
                               collocation_onset(six, zero, zero, 0.6 * rate), atol=1e-14)


def _refuse(*_args, **_kwargs):
    raise AssertionError("lift code called with no lift record")


def test_no_tables_calls_no_lift_code(monkeypatch):
    """With `tables=None` (and so no lift record) no function of part A is called: the
    captive solve and the march are those of before."""
    monkeypatch.setattr(step_module, "ring_lift", _refuse)
    monkeypatch.setattr(step_module, "read_factors", _refuse)
    monkeypatch.setattr(simulator, "ring_lift", _refuse)
    monkeypatch.setattr(simulator, "read_factors", _refuse)
    _, lay, _ = _cambered_flap_wing()
    signal = lay.flap_signals[0]
    nu, angles = _nu(math.radians(3.0)), {signal: math.radians(4.0)}
    solved = _captive(lay, _solve_with(None), nu, angles, None, None)
    assert np.all(np.isfinite(solved.gamma))
    marched = _march(lay, _settings(None, None), nu, [angles, angles])
    assert np.all(np.isfinite(marched[-1]))


def test_lattice_setting_calls_no_lift_code(monkeypatch):
    """`lift="lattice"` with tables: no lift record and no function of part A is called."""
    monkeypatch.setattr(step_module, "ring_lift", _refuse)
    monkeypatch.setattr(simulator, "ring_lift", _refuse)
    craft, lay, table = _cambered_flap_wing()
    solve, tables, lift = _records(craft, lay, table, lift="lattice")
    assert lift is None
    nu = _nu(math.radians(3.0))
    assert np.all(np.isfinite(_captive(lay, solve, nu, {}, tables, lift).gamma))
    assert np.all(np.isfinite(_march(lay, _settings(tables, lift), nu, [{}, {}])[-1]))


def test_the_simulator_gives_part_a_to_the_reference_engine():
    """`hs.build` with tables, `engine="reference"`: `lift="factors"` gives the captive solve
    with the lift record, `lift="lattice"` the one with none. f_s = 0.9 on all strips."""
    airfoil = hs.Airfoil.naca4("0012")
    craft, lay = _wing(airfoil)
    alpha_0p, _ = strip_potential(lay)
    table = _table_for_airfoil(airfoil, 0.9 * TWO_PI, float(alpha_0p[0]), 0.0)
    counts = hs.PartMesh(chordwise=4, max_ring_aspect=4.0, tip_inset=0.0, least_strips=4)
    nu = _nu(math.radians(4.0))
    case = {hs.flight.surge: float(nu[0]), hs.flight.heave: float(nu[2])}
    force = {}
    for mode in ("factors", "lattice"):
        solve = _solve_with((table,), lift=mode, engine="reference", parts={"wing": counts})
        sim = hs.build(craft, hs.mesh_unchecked(craft, solve), solve)
        force[mode] = sim.captive(case).loads.of(craft.lifting_parts()[0]).wrench_body
        tables = strip_tables(craft, lay, solve)[0]
        direct = _captive(lay, solve, nu, {}, tables, strip_lift(craft, lay, solve, tables)[0])
        np.testing.assert_allclose(force[mode][:3], direct.loads.part_wrench[0, :3], rtol=1e-12)
    assert force["factors"][2] == pytest.approx(0.9 * force["lattice"][2], rel=1e-3)
