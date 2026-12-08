"""The lift branch and the viscous line fit (lift-corrections design 6.1)."""

from __future__ import annotations

import dataclasses
import math
from typing import Any

import numpy as np
import pytest

import hydrosandbox as hs
from hydrosandbox.definition.section_table import SectionTable
from hydrosandbox.errors import InvalidDefinition
from hydrosandbox.solver.drag_tables import section_id, strip_tables
from hydrosandbox.solver.layout import layout
from hydrosandbox.solver.lift_tables import (
    fit_viscous_line,
    lift_branch_of,
    read_cl,
    strip_potential,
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


def test_fit_gives_back_a_linear_table():
    branch = linear_branch(a=5.8, alpha_0=-0.035, tau=0.55)
    line = fit_viscous_line(branch, full_confidence(branch), "linear")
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
    line = fit_viscous_line(spoiled, full_confidence(spoiled), "linear")
    assert np.allclose(line.a_v, 5.8, rtol=1e-12)
    assert np.allclose(line.alpha_0v, -0.035, atol=1e-12)
    assert np.allclose(line.tau_v, 0.55, rtol=1e-12)


def test_low_confidence_in_the_window_gives_a_note():
    branch = linear_branch(a=5.8, alpha_0=-0.035, tau=0.55)
    conf = full_confidence(branch)
    i = int(np.argmin(np.abs(ALPHA_DEG - 2.0)))
    conf[3, 1, i] = 0.4  # flap +5 deg, Re node 2e5, alpha 2 deg
    conf[0, 1, i] = 0.1  # flap -10 deg: outside the window, no note
    line = fit_viscous_line(branch, conf, "linear")
    assert len(line.notes) == 1
    note = line.notes[0]
    for word in ("linear", "2e+05", "2 deg", "5 deg", "0.4"):
        assert word in note


def test_slope_of_zero_or_less_is_refused():
    branch = linear_branch(a=0.0, alpha_0=0.0, tau=0.5)
    with pytest.raises(InvalidDefinition, match="a_v"):
        fit_viscous_line(branch, full_confidence(branch), "flat")


def test_flap_efficiency_of_zero_or_less_is_refused():
    branch = linear_branch(a=5.8, alpha_0=0.0, tau=-0.2)
    with pytest.raises(InvalidDefinition, match="tau_v"):
        fit_viscous_line(branch, full_confidence(branch), "wrong flap")


def test_one_flap_node_gives_nan_tau():
    branch = linear_branch(a=5.8, alpha_0=-0.02, tau=0.0, flap_deg=(0.0,))
    line = fit_viscous_line(branch, full_confidence(branch), "no flap")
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
    """katz1991 eq. 5.85: a parabolic arc of camber 0.04 has alpha_0 = -2 * 0.04 = -0.08.

    katz1991 11.1.1 (vortex at the quarter point, collocation at the three-quarter point) and
    walree1999: one element is exact for a parabolic arc.
    """
    alpha_0p, _ = strip_potential(parabolic_layout(camber=0.04, chord_rings=1))
    assert np.allclose(alpha_0p, -0.08, rtol=1e-9)


def test_parabolic_camber_is_the_same_for_more_rings():
    """katz1991 eq. 5.85: the zero-lift angle of the arc does not depend on the ring count."""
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
