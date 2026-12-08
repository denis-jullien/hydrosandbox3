"""The lift branch and the viscous line fit (lift-corrections design 6.1)."""

from __future__ import annotations

import math
from typing import Any

import numpy as np
import pytest

from hydrosandbox.definition.section_table import SectionTable
from hydrosandbox.errors import InvalidDefinition
from hydrosandbox.solver.lift_tables import (
    fit_viscous_line,
    lift_branch_of,
    read_cl,
)

ALPHA_DEG = np.arange(-16.0, 20.5, 0.5)
RE = np.array([1e5, 2e5, 4e5])


def linear_branch(a, alpha_0, tau, flap_deg=(-10.0, -5.0, 0.0, 5.0, 10.0), setting="tripped"):
    """A real `SectionTable` with `cl = a (alpha - alpha_0 + tau flap)`; its branch."""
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
    table = SectionTable(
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
    return lift_branch_of(table, setting)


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
