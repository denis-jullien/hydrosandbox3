"""The lift branch and the viscous line fit (lift-corrections design 6.1)."""

from __future__ import annotations

import dataclasses
import math
from typing import Any

import numpy as np
import pytest

import hydrosandbox as hs
from hydrosandbox.definition.section_stall import highest_lift, stall_shape
from hydrosandbox.definition.section_table import TABLE_TOOL, SectionTable
from hydrosandbox.errors import InvalidDefinition
from hydrosandbox.solver.drag_tables import section_id, strip_tables
from hydrosandbox.solver.layout import layout
from hydrosandbox.solver.lift_tables import (
    LIFT_FIT_LOW_CONFIDENCE_KIND,
    fit_viscous_line,
    lift_branch_of,
    read_cl,
    read_factors,
    strip_lift,
    strip_potential,
    table_cd,
    table_cl,
)

ALPHA_DEG = np.arange(-16.0, 20.5, 0.5)
RE = np.array([1e5, 2e5, 4e5])


def linear_branch(a, alpha_0, tau, flap_deg=(-10.0, -5.0, 0.0, 5.0, 10.0), setting="tripped"):
    """The branch of `linear_table`."""
    return lift_branch_of(linear_table(a, alpha_0, tau, flap_deg), setting)


def linear_table(a, alpha_0, tau, flap_deg=(-10.0, -5.0, 0.0, 5.0, 10.0)):
    """A real `SectionTable` with `cl = a (alpha - alpha_0 + tau flap)`."""
    flap = np.radians(np.asarray(flap_deg, dtype=float))
    alpha = np.radians(ALPHA_DEG)
    cl = a * (alpha[None, None, :] - alpha_0 + tau * flap[:, None, None])
    cl = np.broadcast_to(cl, (flap.size, RE.size, alpha.size))
    shape = (2, flap.size, RE.size, alpha.size)
    full = np.broadcast_to(cl, shape).copy()
    hinge: dict[str, Any] = {}
    if flap.size > 1:
        hinge = {
            "ch": np.zeros(shape[1:]),
            "ch_cl": np.zeros(shape[1:]),
            "hinge_tool": "test",
            "ch_filled": 0,
            "ch_empty": 0,
            "ch_cl_gap": 0.0,
        }
    return SectionTable(
        section="s",
        name="linear",
        hinge_x_over_c=None if flap.size == 1 else 0.7,
        tool="test",
        n_crit=9.0,
        trip_x_over_c=0.05,
        alpha_deg=ALPHA_DEG,
        re=RE,
        flap_rad=flap,
        cl=full,
        cd=np.zeros(shape),
        cm=np.zeros(shape),
        confidence=np.ones(shape),
        **hinge,
    )


def full_confidence(branch):
    return np.ones(branch.cl.shape)


SECTION = ("a test table", "0123456789abcdef")
"""The name and the id of the section table of a fit of these tests: the start of the subject
of a note."""


def test_fit_gives_back_a_linear_table():
    branch = linear_branch(a=5.8, alpha_0=-0.035, tau=0.55)
    line = fit_viscous_line(branch, full_confidence(branch), "linear", section=SECTION)
    assert np.allclose(line.a_v, 5.8, rtol=1e-12)
    assert np.allclose(line.alpha_0v, -0.035, atol=1e-12)
    assert np.allclose(line.tau_v, 0.55, rtol=1e-12)
    assert line.notes == ()


def test_fit_uses_only_the_window():
    branch = linear_branch(a=5.8, alpha_0=-0.035, tau=0.55)
    cl = np.array(branch.cl)
    alpha = np.radians(ALPHA_DEG)
    flap = np.radians([-10.0, -5.0, 0.0, 5.0, 10.0])
    outside = (np.abs(alpha)[None, :] > math.radians(4.0) + 1e-9) | (
        np.abs(flap)[:, None] > math.radians(5.0) + 1e-9
    )
    cl = np.where(outside[:, None, :], 99.0, cl)
    spoiled = type(branch)(**{**branch.__dict__, "cl": cl})
    line = fit_viscous_line(spoiled, full_confidence(spoiled), "linear", section=SECTION)
    assert np.allclose(line.a_v, 5.8, rtol=1e-12)
    assert np.allclose(line.alpha_0v, -0.035, atol=1e-12)
    assert np.allclose(line.tau_v, 0.55, rtol=1e-12)


def test_low_confidence_in_the_window_gives_a_note():
    branch = linear_branch(a=5.8, alpha_0=-0.035, tau=0.55)
    conf = full_confidence(branch)
    i = int(np.argmin(np.abs(ALPHA_DEG - 2.0)))
    conf[3, 1, i] = 0.4  # flap +5 deg, Re node 2e5, alpha 2 deg
    conf[0, 1, i] = 0.1  # flap -10 deg: outside the window, no note
    line = fit_viscous_line(branch, conf, "linear", section=SECTION)
    assert len(line.notes) == 1
    note = line.notes[0]
    assert note.kind == LIFT_FIT_LOW_CONFIDENCE_KIND and note.number is None
    assert note.subject == (*SECTION, "2e+05", "2", "5")  # the section, then the cell
    for word in ("linear", "2e+05", "2 deg", "5 deg", "0.4"):
        assert word in note.text


def test_slope_of_zero_or_less_is_refused():
    branch = linear_branch(a=0.0, alpha_0=0.0, tau=0.5)
    with pytest.raises(InvalidDefinition, match="a_v"):
        fit_viscous_line(branch, full_confidence(branch), "flat", section=SECTION)


def test_flap_efficiency_of_zero_or_less_is_refused():
    branch = linear_branch(a=5.8, alpha_0=0.0, tau=-0.2)
    with pytest.raises(InvalidDefinition, match="tau_v"):
        fit_viscous_line(branch, full_confidence(branch), "wrong flap", section=SECTION)


def test_one_flap_node_gives_nan_tau():
    branch = linear_branch(a=5.8, alpha_0=-0.02, tau=0.0, flap_deg=(0.0,))
    line = fit_viscous_line(branch, full_confidence(branch), "no flap", section=SECTION)
    assert np.allclose(line.a_v, 5.8, rtol=1e-12)
    assert np.allclose(line.alpha_0v, -0.02, atol=1e-12)
    assert np.all(np.isnan(line.tau_v))


def test_read_cl_is_exact_on_nodes_and_clamped_outside():
    branch = linear_branch(a=5.8, alpha_0=-0.035, tau=0.55)
    assert not branch.cl.flags.writeable
    a = np.radians(ALPHA_DEG[[10, 30, 50]])
    got = read_cl(branch, a, np.log10(RE[1]), np.radians(5.0))
    assert np.allclose(got, branch.cl[3, 1, [10, 30, 50]], rtol=1e-13)
    # between nodes (linear table: exact), then clamped at 20 deg, and at the Re and flap ends
    mid = read_cl(branch, np.radians(1.25), np.log10(3e5), np.radians(2.5))
    assert np.allclose(mid, 5.8 * (np.radians(1.25) + 0.035 + 0.55 * np.radians(2.5)), rtol=1e-12)
    high = read_cl(branch, np.radians(30.0), np.log10(RE[0]), np.radians(5.0))
    assert np.allclose(high, branch.cl[3, 0, -1], rtol=1e-13)
    ends = read_cl(branch, 0.0, np.log10(1e9), np.radians(40.0))
    assert np.allclose(ends, branch.cl[4, 2, int(np.argmin(np.abs(ALPHA_DEG)))], rtol=1e-13)
    assert np.isnan(read_cl(branch, np.nan, np.log10(RE[0]), 0.0))


# The 2-D potential values of a strip (lift-corrections design 6.1, "potential values").

def _craft_layout(airfoil, chord_rings, flap_at=None, span=1.0):
    """The layout of a rectangular foil of chord 0.2 m with `chord_rings` chordwise rings."""
    return _craft_and_layout(airfoil, chord_rings, flap_at, span)[1]


def _craft_and_layout(airfoil, chord_rings, flap_at=None, span=1.0):
    flaps = () if flap_at is None else (hs.Flap("flap", flap_at, limits_rad=(-0.3, 0.3)),)
    foil = hs.Foil(
        "wing",
        sections=tuple(hs.Section((0.0, y, 0.0), 0.2, airfoil) for y in (-span, span)),
        flaps=flaps,
    )
    body = hs.Body(mass_kg=70.0, cg_m=(0.0, 0.0, 0.0),
                   inertia_cg_kgm2=((20.0, 0.0, 0.0), (0.0, 35.0, 0.0), (0.0, 0.0, 35.0)))
    craft = hs.Craft("wing", [foil], body=body)
    counts = hs.PartMesh(chordwise=chord_rings, max_ring_aspect=4.0, tip_inset=0.0,
                         least_strips=4)
    plan = hs.Solve(dt_s=0.005, reference_speed_ms=6.0, speed_range_ms=(4.0, 10.0),
                    parts={"wing": counts})
    return craft, layout(craft, hs.mesh_unchecked(craft, plan))


def flat_rectangle_layout(chord_rings=4):
    return _craft_layout(hs.Airfoil.naca4("0012"), chord_rings)


def parabolic_layout(camber, chord_rings):
    """A thin section whose mean surface is the parabola `y = 4 camber x (1 - x)` (x over c)."""
    x = 0.5 * (1.0 - np.cos(np.linspace(0.0, np.pi, 81)))
    mean = 4.0 * camber * x * (1.0 - x)
    half = 0.005 * 4.0 * x * (1.0 - x) + 1e-4 * x * (1.0 - x)
    loop = np.vstack((np.column_stack((x[::-1], mean[::-1] + half[::-1])),
                      np.column_stack((x[1:], mean[1:] - half[1:]))))
    return _craft_layout(hs.Airfoil.from_points("parabola", loop), chord_rings)


def thin_airfoil_flap_efficiency(k):
    # katz1991 eq. 5.92: tau = (1 - theta_k / pi) + sin(theta_k) / pi. The hinge is at x = k c
    # with x = c / 2 (1 - cos(theta)) (eq. 5.45), so cos(theta_k) = 1 - 2 k. (The text after
    # eq. 5.90 prints 2 k - 1: a sign fault of the corpus; eq. 5.91 needs 1 - 2 k.)
    theta = math.acos(1.0 - 2.0 * k)
    return (1.0 - theta / math.pi) + math.sin(theta) / math.pi


def test_flat_strip_has_zero_lift_angle_zero():
    """katz1991 11.1.1: a flat camber line (NACA 0012) gives zero circulation at zero incidence."""
    alpha_0p, _ = strip_potential(flat_rectangle_layout())
    assert np.allclose(alpha_0p, 0.0, atol=1e-12)


def test_parabolic_camber_one_ring_is_exact():
    """katz1991 eq. 5.87: a parabolic arc of camber 0.04 has alpha_0 = -2 * 0.04 = -0.08.

    katz1991 11.1.1 (vortex at the quarter point, collocation at the three-quarter point) and
    walree1999: one element is exact for a parabolic arc.
    """
    alpha_0p, _ = strip_potential(parabolic_layout(camber=0.04, chord_rings=1))
    assert np.allclose(alpha_0p, -0.08, rtol=1e-9)


def test_parabolic_camber_is_the_same_for_more_rings():
    """katz1991 eq. 5.87: the zero-lift angle of the arc does not depend on the ring count."""
    for rings in (2, 4):
        alpha_0p, _ = strip_potential(parabolic_layout(camber=0.04, chord_rings=rings))
        assert np.allclose(alpha_0p, -0.08, rtol=2e-3), rings


def test_flap_efficiency_goes_to_thin_airfoil_value():
    """katz1991 eq. 5.92: the 25 % flap has tau = 0.609 (hinge at k = 0.75).

    4, 8 and 16 chordwise rings: tau_p moves to this value. The errors, measured: 0.0621,
    0.0329 and 0.0168. The 16-ring error is below the 4-ring error and below 0.02.
    """
    want = thin_airfoil_flap_efficiency(0.75)
    assert want == pytest.approx(0.609, abs=1e-3)
    errors = []
    for rings in (4, 8, 16):
        _, tau_p = strip_potential(_craft_layout(hs.Airfoil.naca4("0012"), rings, flap_at=0.75))
        assert np.allclose(tau_p, tau_p[0])
        errors.append(abs(tau_p[0] - want))
    assert errors[0] > errors[1] > errors[2]
    assert errors[2] < 0.02


def test_flap_efficiency_has_the_sign_of_a_down_flap():
    """A positive flap angle (trailing edge to the lower side) gives lift: alpha_0 falls."""
    _, tau_p = strip_potential(_craft_layout(hs.Airfoil.naca4("0012"), 4, flap_at=0.75))
    assert (tau_p > 0.0).all()


def test_strip_with_no_flap_has_nan_tau():
    _, tau_p = strip_potential(flat_rectangle_layout())
    assert np.isnan(tau_p).all()


def test_table_with_one_flap_node_is_refused_on_a_part_with_flap_rings():
    """Review focus 3: a section table with no flap (one flap node, no hinge) does not match a
    strip of a part with a flap. The table match refuses it at build and names the hinge."""
    airfoil = hs.Airfoil.naca4("0012")
    craft, lay = _craft_and_layout(airfoil, 4, flap_at=0.75)
    table = linear_table(2 * math.pi, 0.0, 0.0, flap_deg=(0.0,))
    table = dataclasses.replace(table, section=section_id(airfoil))
    solve = hs.Solve(dt_s=0.005, reference_speed_ms=6.0, speed_range_ms=(4.0, 10.0),
                     tables=(table,))
    with pytest.raises(hs.MissingKeys, match="needs a section table with the hinge 0.75"):
        strip_tables(craft, lay, solve)


# The strip lift record and its read (lift-corrections design 6.1, 6.2).

NU = 1.189e-6
TWO_PI = 2.0 * math.pi


def parabola_airfoil(camber):
    x = 0.5 * (1.0 - np.cos(np.linspace(0.0, np.pi, 81)))
    mean = 4.0 * camber * x * (1.0 - x)
    half = 0.005 * 4.0 * x * (1.0 - x) + 1e-4 * x * (1.0 - x)
    loop = np.vstack((np.column_stack((x[::-1], mean[::-1] + half[::-1])),
                      np.column_stack((x[1:], mean[1:] - half[1:]))))
    return hs.Airfoil.from_points(f"parabola{camber:g}", loop)


def _solve_with(tables, **fields):
    # "none": the lift checks are in unbounded water, their oracle the lattice of stage 3 (D1).
    fields = {"free_surface": "none", **fields}
    return hs.Solve(dt_s=0.005, reference_speed_ms=6.0, speed_range_ms=(4.0, 10.0),
                    tables=tables, **fields)


def _table_for_airfoil(airfoil, a, alpha_0, tau, flap_at=None):
    flap = (0.0,) if flap_at is None else (-10.0, -5.0, 0.0, 5.0, 10.0)
    table = linear_table(a, alpha_0, tau, flap_deg=flap)
    return dataclasses.replace(table, section=section_id(airfoil), name=airfoil.name,
                               hinge_x_over_c=flap_at)


def _lift_of(craft, lay, tables, **fields):
    """`(lift, notes)`; `lift` is None for `lift="lattice"`."""
    solve = _solve_with(tables, **fields)
    return strip_lift(craft, lay, solve, strip_tables(craft, lay, solve)[0])


def _lift_record(craft, lay, tables, **fields):
    lift, notes = _lift_of(craft, lay, tables, **fields)
    assert lift is not None
    return lift, notes


def test_a_kept_solve_is_refused_until_kept_solve_gives_its_tables():
    """`tables="kept"` is a setting: `table_jobs.kept_solve` must run first (`hs.build` runs
    it). `strip_tables` and `strip_lift` refuse it and say so."""
    airfoil = hs.Airfoil.naca4("0012")
    craft, lay = _craft_and_layout(airfoil, 4)
    found, _ = strip_tables(craft, lay, _solve_with((_table_for_airfoil(airfoil, TWO_PI, 0.0,
                                                                         0.0),)))
    kept = _solve_with("kept")
    for refuse in (lambda: strip_tables(craft, lay, kept),
                   lambda: strip_lift(craft, lay, kept, found)):
        with pytest.raises(InvalidDefinition, match="kept_solve") as caught:
            refuse()
        assert caught.value.data["field"] == "tables"


def test_lattice_mode_gives_no_record():
    airfoil = hs.Airfoil.naca4("0012")
    craft, lay = _craft_and_layout(airfoil, 4)
    table = _table_for_airfoil(airfoil, TWO_PI, 0.0, 0.0)
    lift, notes = _lift_of(craft, lay, (table,), lift="lattice")
    assert lift is None and notes == ()


def test_factors_of_a_table_equal_to_the_lattice_are_one():
    airfoil = parabola_airfoil(0.04)
    craft, lay = _craft_and_layout(airfoil, 4, flap_at=0.75)
    alpha_0p, tau_p = strip_potential(lay)
    table = _table_for_airfoil(airfoil, TWO_PI, float(alpha_0p[0]), float(tau_p[0]), 0.75)
    lift, notes = _lift_record(craft, lay, (table,))
    assert lift.mode == "coupled" and lift.passes == 2 and notes == ()  # the default
    count = alpha_0p.size
    f = read_factors(lift, np.full(count, 1.189), np.full(count, 0.2))
    assert np.allclose(f.f_s, 1, rtol=1e-12) and np.allclose(f.f_d, 1, rtol=1e-12)
    assert np.allclose(f.incidence_rad, 0, atol=1e-12)
    assert not f.clamped.any()


def test_factors_read_the_viscous_values_against_the_lattice():
    airfoil = hs.Airfoil.naca4("0012")
    craft, lay = _craft_and_layout(airfoil, 4, flap_at=0.75)
    _, tau_p = strip_potential(lay)
    table = _table_for_airfoil(airfoil, 5.0, -0.02, 0.5, 0.75)
    lift, _ = _lift_record(craft, lay, (table,), lift="coupled", lift_passes=3)
    assert lift.mode == "coupled" and lift.passes == 3
    f = read_factors(lift, np.full(tau_p.size, 1.189), np.full(tau_p.size, 0.2))
    assert np.allclose(f.f_s, 5.0 / TWO_PI, rtol=1e-12)
    assert np.allclose(f.f_d, 0.5 / tau_p, rtol=1e-12)
    # alpha_0p = 0 for the symmetric section; alpha_0v = -0.02; the lattice sits above the table.
    assert np.allclose(f.incidence_rad, 0.0 - (-0.02), rtol=1e-9)


def test_factors_are_linear_in_log_reynolds_number():
    airfoil = hs.Airfoil.naca4("0012")
    craft, lay = _craft_and_layout(airfoil, 4)
    table = _table_for_airfoil(airfoil, TWO_PI, 0.0, 0.0)
    scale = np.array([1.0, 1.1, 1.2])
    table = dataclasses.replace(table, cl=table.cl * scale[None, None, :, None])
    lift, _ = _lift_record(craft, lay, (table,))
    count = lay.strip_part.size
    # Re = 2.8284e5 is the middle of 2e5 and 4e5 in log Re (chord 0.2 m).
    speed = 2e5 * math.sqrt(2.0) * NU / 0.2
    f = read_factors(lift, np.full(count, speed), np.full(count, 0.2))
    assert np.allclose(f.f_s, 1.15, rtol=1e-9) and not f.clamped.any()
    node = read_factors(lift, np.full(count, 1e5 * NU / 0.2), np.full(count, 0.2))
    assert np.allclose(node.f_s, 1.0, rtol=1e-12) and not node.clamped.any()


def test_mixed_strip_mixes_the_fit_values():
    """Review focus 1: a strip between two sections takes the linear mix of their fits; a strip
    with no flap has f_d 1."""
    first, second = hs.Airfoil.naca4("0012"), hs.Airfoil.naca4("0009")
    foil = hs.Foil("wing", sections=(hs.Section((0.0, -1.0, 0.0), 0.2, first),
                                     hs.Section((0.0, 0.0, 0.0), 0.2, second),
                                     hs.Section((0.0, 1.0, 0.0), 0.2, first)))
    body = hs.Body(mass_kg=70.0, cg_m=(0.0, 0.0, 0.0),
                   inertia_cg_kgm2=((20.0, 0.0, 0.0), (0.0, 35.0, 0.0), (0.0, 0.0, 35.0)))
    craft = hs.Craft("wing", [foil], body=body)
    counts = hs.PartMesh(chordwise=4, max_ring_aspect=4.0, tip_inset=0.0, least_strips=8)
    plan = hs.Solve(dt_s=0.005, reference_speed_ms=6.0, speed_range_ms=(4.0, 10.0),
                    parts={"wing": counts})
    lay = layout(craft, hs.mesh_unchecked(craft, plan))
    tables = (_table_for_airfoil(first, 5.0, -0.02, 0.0), _table_for_airfoil(second, 6.5, 0.01, 0.0))
    solve = _solve_with(tables)
    found, _ = strip_tables(craft, lay, solve)
    lift, _ = strip_lift(craft, lay, solve, found)
    assert lift is not None
    mix = lift.strip_mix
    assert ((mix > 0.0) & (mix < 1.0)).any()
    f = read_factors(lift, np.full(mix.size, 1.189), np.full(mix.size, 0.2))
    one, two = lift.strip_table[:, 0], lift.strip_table[:, 1]
    a_v = (1.0 - mix) * lift.a_v[one, 0] + mix * lift.a_v[two, 0]
    alpha_0v = (1.0 - mix) * lift.alpha_0v[one, 0] + mix * lift.alpha_0v[two, 0]
    assert np.allclose(f.f_s, a_v / TWO_PI, rtol=1e-12)
    assert np.allclose(f.incidence_rad, lift.alpha_0p - alpha_0v, rtol=1e-12)
    # The fitted slopes of the two tables (the table data are exact lines).
    assert np.allclose(lift.a_v[0], 5.0, rtol=1e-9) and np.allclose(lift.a_v[1], 6.5, rtol=1e-9)
    half = mix == 0.5
    assert half.any()
    assert np.allclose(f.f_s[half] * TWO_PI, 0.5 * (5.0 + 6.5), rtol=1e-9)
    assert np.isnan(lift.tau_p).all() and np.allclose(f.f_d, 1.0)


def test_a_nan_flap_efficiency_of_one_table_takes_the_other_one():
    airfoil = hs.Airfoil.naca4("0012")
    craft, lay = _craft_and_layout(airfoil, 4, flap_at=0.75)
    table = _table_for_airfoil(airfoil, TWO_PI, 0.0, 0.5, 0.75)
    lift, _ = _lift_record(craft, lay, (table,))
    count = lift.strip_mix.size
    # Table 1 is a copy of table 0 with no flap efficiency; every strip mixes the two.
    lift = dataclasses.replace(
        lift,
        a_v=np.vstack((lift.a_v, lift.a_v)),
        alpha_0v=np.vstack((lift.alpha_0v, lift.alpha_0v)),
        tau_v=np.vstack((lift.tau_v, np.full_like(lift.tau_v, np.nan))),
        log_re0=np.repeat(lift.log_re0, 2), dlog_re=np.repeat(lift.dlog_re, 2),
        n_re=np.repeat(lift.n_re, 2),
        strip_table=np.stack([np.zeros(count, dtype=np.int64), np.ones(count, dtype=np.int64)],
                             axis=1),
        strip_mix=np.full(count, 0.5))
    f = read_factors(lift, np.full(count, 1.189), np.full(count, 0.2))
    assert np.allclose(f.f_d, 0.5 / lift.tau_p, rtol=1e-12)


def test_speed_out_of_the_axis_is_clamped_and_flagged():
    """Review focus 2: a strip speed out of the Reynolds axis reads the end node and is flagged."""
    airfoil = hs.Airfoil.naca4("0012")
    craft, lay = _craft_and_layout(airfoil, 4)
    table = _table_for_airfoil(airfoil, 5.0, 0.0, 0.0)
    lift, _ = _lift_record(craft, lay, (table,))
    count = lay.strip_part.size
    chord = np.full(count, 0.2)
    for speed in (0.0, -0.01, 0.01, 6.0):
        f = read_factors(lift, np.full(count, speed), chord)
        assert f.clamped.all(), speed
        assert np.isfinite(f.f_s).all() and np.allclose(f.f_s, 5.0 / TWO_PI)
    assert not read_factors(lift, np.full(count, 1.189), chord).clamped.any()


def test_the_record_arrays_are_read_only():
    airfoil = hs.Airfoil.naca4("0012")
    craft, lay = _craft_and_layout(airfoil, 4, flap_at=0.75)
    lift, _ = _lift_record(craft, lay, (_table_for_airfoil(airfoil, TWO_PI, 0.0, 0.5, 0.75),))
    for name in ("cl", "a_v", "alpha_0v", "tau_v", "strip_table", "strip_mix", "alpha_0p",
                 "tau_p", "log_re0", "n_re"):
        assert not getattr(lift, name).flags.writeable, name
    assert lift.cl.shape == (1, 5, 3, ALPHA_DEG.size) and lift.a_v.shape == (1, 3)


def test_low_confidence_in_the_window_is_a_build_note():
    airfoil = hs.Airfoil.naca4("0012")
    craft, lay = _craft_and_layout(airfoil, 4)
    table = _table_for_airfoil(airfoil, TWO_PI, 0.0, 0.0)
    confidence = table.confidence.copy()
    confidence[1, 0, 1, 32] = 0.1
    low = dataclasses.replace(table, confidence=confidence)
    _, notes = _lift_record(craft, lay, (low,))
    assert len(notes) == 1
    (note,) = notes
    assert note.kind == LIFT_FIT_LOW_CONFIDENCE_KIND
    assert note.subject[:2] == (low.name, low.section)  # the section, as for a drag table
    assert note.text.startswith(f"lift fit: section {low.name!r} ({low.section}): ")
    assert "confidence" in note.text and "0012" in note.text


# The lift effect of a flap (`Flap.lift_effect`).


def _craft_with_effect(airfoil, effect):
    """The craft of `_craft_and_layout` with a flap of the lift effect `effect`, its layout."""
    craft, _ = _craft_and_layout(airfoil, 4, flap_at=0.75)
    foil = craft.parts[0]
    flap = dataclasses.replace(foil.flaps[0], lift_effect=effect)
    changed = hs.Craft("wing", [dataclasses.replace(foil, flaps=(flap,))], body=craft.body)
    plan = hs.Solve(dt_s=0.005, reference_speed_ms=6.0, speed_range_ms=(4.0, 10.0),
                    parts={foil.name: hs.PartMesh(chordwise=4, max_ring_aspect=4.0,
                                                  tip_inset=0.0, least_strips=8)})
    return changed, layout(changed, hs.mesh_unchecked(changed, plan))


def test_a_full_lift_effect_gives_the_same_record():
    """The default 1 adds no table row: every array is the array of before."""
    airfoil = hs.Airfoil.naca4("0012")
    table = _table_for_airfoil(airfoil, 5.0, -0.02, 0.5, 0.75)
    craft, lay = _craft_with_effect(airfoil, 1.0)
    lift, _ = _lift_record(craft, lay, (table,))
    assert lift.cl.shape[0] == 1 and (lift.strip_table == 0).all()
    assert lift.dflap_rad[0] == pytest.approx(math.radians(5.0), rel=1e-12)


def test_the_lift_effect_scales_the_flap_angle_of_the_lift_table():
    """A flap at 10 deg with the lift effect 0.8 gives the lift of the full flap at 8 deg, in
    part A (`f_d`) and in the table read of part B; the lift at flap 0 does not change."""
    airfoil = hs.Airfoil.naca4("0012")
    table = _table_for_airfoil(airfoil, 5.0, -0.02, 0.5, 0.75)
    full = _lift_record(*_craft_with_effect(airfoil, 1.0), (table,))[0]
    part = _lift_record(*_craft_with_effect(airfoil, 0.8), (table,))[0]
    count = full.strip_mix.size
    speed, chord = np.full(count, 1.189), np.full(count, 0.2)
    one, two = read_factors(full, speed, chord), read_factors(part, speed, chord)
    assert np.allclose(two.f_d, 0.8 * one.f_d, rtol=1e-12)
    assert np.allclose(two.f_s, one.f_s, rtol=1e-12)
    assert np.allclose(two.incidence_rad, one.incidence_rad, atol=1e-14)
    alpha, log_re = np.full(count, 0.03), np.full(count, math.log10(2e5))
    for flap_deg in (-10.0, 0.0, 3.0, 10.0):
        got = table_cl(part, alpha, log_re, np.full(count, math.radians(flap_deg)))
        want = table_cl(full, alpha, log_re, np.full(count, math.radians(0.8 * flap_deg)))
        assert np.allclose(got, want, rtol=1e-12)


@pytest.mark.parametrize("effect", (0.0, -0.5, 1.01, math.nan))
def test_a_lift_effect_out_of_range_is_refused(effect):
    with pytest.raises(InvalidDefinition, match="lift_effect"):
        hs.Flap("flap", 0.75, limits_deg=(-10.0, 10.0), lift_effect=effect)


def _stalled_table(airfoil, tool, hinge=None):
    """A table of `airfoil` with a stall at 2.2 in the sweep, on the two sides, by `tool`."""
    table = _table_for_airfoil(airfoil, TWO_PI, 0.0, 0.5, flap_at=hinge)
    cl = 2.2 * np.sin(np.clip(5.0 * table.cl / 2.2, -2.4, 2.4))
    return dataclasses.replace(table, cl=cl, tool=tool, 
                               lift_ends=np.broadcast_to([2.2, -2.2], (2, table.re.size + 1, 2)))


def test_part_b_reads_the_corrected_lift_of_a_table_of_our_maker():
    """The highest lift of each Reynolds node (all below 9 million) is that of `highest_lift` at 9
    million: the sweep at 9 million has the same highest lift, 2.2. The line of the attached
    lift (part A) stays that of the table."""
    airfoil = hs.Airfoil.naca4("0012")
    craft, lay = _craft_and_layout(airfoil, 4)
    ours, other = (_stalled_table(airfoil, tool) for tool in (TABLE_TOOL, "a wind tunnel"))
    lift, _ = _lift_record(craft, lay, (ours,), lift="coupled")
    raw, _ = _lift_record(craft, lay, (other,), lift="coupled")
    goal = highest_lift(stall_shape(airfoil), 9e6)
    alpha = np.degrees(lift.alpha0_rad[0] + lift.dalpha_rad[0] * np.arange(lift.n_alpha[0]))
    near = np.abs(alpha) < 19.0
    assert np.allclose(lift.cl[0, 0][:, near].max(axis=-1), goal, rtol=5e-3)
    assert np.allclose(lift.cl[0, 0][:, near].min(axis=-1), np.negative(goal), rtol=5e-3)
    assert np.array_equal(raw.cl[0, 0, :, :raw.n_alpha[0]], other.cl[1, 0])
    assert np.array_equal(raw.cd[0, 0, :, :raw.n_alpha[0]], other.cd[1, 0])
    assert np.all(lift.attached_rad[0, 0, :, 1] < raw.attached_rad[0, 0, :, 1])
    for name in ("a_v", "alpha_0v", "tau_v"):
        assert np.array_equal(getattr(lift, name), getattr(raw, name), equal_nan=True)


def test_part_b_refuses_a_table_of_our_maker_with_no_lift_at_9_million():
    airfoil = hs.Airfoil.naca4("0012")
    craft, lay = _craft_and_layout(airfoil, 4)
    table = dataclasses.replace(_stalled_table(airfoil, TABLE_TOOL), lift_ends=None)
    with pytest.raises(InvalidDefinition, match="lift_ends"):
        _lift_record(craft, lay, (table,), lift="coupled")
    _lift_record(craft, lay, (table,), lift="factors")


def test_part_a_reads_the_table_as_it_is():
    airfoil = hs.Airfoil.naca4("0012")
    craft, lay = _craft_and_layout(airfoil, 4)
    table = _stalled_table(airfoil, TABLE_TOOL)
    lift, _ = _lift_record(craft, lay, (table,), lift="factors")
    assert np.array_equal(lift.cl[0, 0], table.cl[1, 0])


def test_part_b_has_the_wide_curves_of_a_table_of_our_maker():
    """Lift and drag at 90 deg are the fits of `leishman2006`; the limit of the stall test stays
    the incidence of the highest lift before the second peak at 45 deg."""
    airfoil = hs.Airfoil.naca4("0012")
    craft, lay = _craft_and_layout(airfoil, 4)
    lift, _ = _lift_record(craft, lay, (_stalled_table(airfoil, TABLE_TOOL),), lift="coupled")
    count = lift.strip_mix.size
    side, log_re = np.full(count, math.pi / 2), np.full(count, math.log10(RE[0]))
    flap = np.zeros(count)
    assert table_cd(lift, side, log_re, flap) == pytest.approx(2.185, abs=2e-3)
    assert table_cl(lift, side, log_re, flap) == pytest.approx(0.0, abs=2e-2)
    assert np.degrees(lift.attached_rad[0, 0, :, 1]).max() < 20.0


def test_part_b_gives_the_hinge_of_the_table_to_the_separated_flow():
    """A flap of 25 % chord at 10 deg turns the chord by 2.5 deg: at 45 deg the drag is
    `1.05 sin 5 deg` more."""
    airfoil = hs.Airfoil.naca4("0012")
    craft, lay = _craft_and_layout(airfoil, 4, flap_at=0.75)
    lift, _ = _lift_record(craft, lay, (_stalled_table(airfoil, TABLE_TOOL, 0.75),), lift="coupled")
    count = lift.strip_mix.size
    side, log_re = np.full(count, math.pi / 4), np.full(count, math.log10(RE[0]))
    flat, bent = (table_cd(lift, side, log_re, np.full(count, math.radians(d)))
                  for d in (0.0, 10.0))
    assert bent - flat == pytest.approx(0.0911, abs=2e-3)
