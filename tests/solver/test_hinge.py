"""The hinge branch of a section table and the moment of a flap about its hinge (host)."""

import dataclasses
import warnings

import numpy as np
import pytest
from helpers import AF, BODY_PART
from lattice_hinge import PANELS, lattice_slopes, lumped_vortex_slopes
from numpy.typing import ArrayLike
from table_fixture import FLAPS_RAD, RE, make_table

import hydrosandbox as hs
from hydrosandbox.errors import InvalidDefinition
from hydrosandbox.solver.drag_tables import StripDrag, node_cell, read_branch
from hydrosandbox.solver.hinge import (
    HINGE_CAUSES,
    FlapMoments,
    flap_section_moments,
    flap_tables,
    hinge_branch_of,
)
from hydrosandbox.solver.layout import layout
from hydrosandbox.solver.reference.cut import cut
from hydrosandbox.solver.surface import pose_of

CHORD_M = 0.1
RHO = 1025.0
ALPHA = np.arange(-16.0, 20.25, 0.5)
AF_TIP = hs.Airfoil.naca4("0015")
RE_MID = 5.5  # log10 of the middle Reynolds node of the fixture


def _arrays(scale=1.0, flaps=FLAPS_RAD, re=RE):
    """`ch = 0.03 ch_cl - 0.5 flap_rad` and `ch_cl = 0.1 alpha + 2 flap_rad`, each `(F, R, A)`."""
    flap = flaps[:, None, None] + np.zeros((1, len(re), 1))
    ch_cl = 0.1 * ALPHA[None, None, :] + 2.0 * flap
    return scale * (0.03 * ch_cl - 0.5 * flap), ch_cl


def _table(airfoil=AF, scale=1.0):
    ch, ch_cl = _arrays(scale)
    return make_table(hinge=0.75, airfoil=airfoil, alpha=ALPHA, ch=ch, ch_cl=ch_cl)


def _plate(tip=AF):
    """A foil of span 1 m and chord 0.1 m, one flap on the whole span, 10 strips: the craft, its
    layout and the solve with the tables of the sections."""
    sections = (hs.Section((0.25 * CHORD_M, -0.5, 0.0), CHORD_M, AF),
                hs.Section((0.25 * CHORD_M, 0.5, 0.0), CHORD_M, tip))
    flap = hs.Flap("flap", 0.75, limits_rad=(-0.2, 0.2))
    foil = hs.Foil("plate", sections=sections, flaps=(flap,))
    craft = hs.Craft("plate", [foil], body=BODY_PART)
    aspect = (1.0 / 10) / (CHORD_M / 4) * (1.0 + 1e-9)
    part_plan = hs.PartMesh(chordwise=4, max_ring_aspect=aspect, tip_inset=0.0, least_strips=1)
    plan = hs.Solve(dt_s=CHORD_M / 24.0, reference_speed_ms=6.0, speed_range_ms=(4.0, 10.0),
                    parts={"plate": part_plan},
                    tables=(_table(), _table(AF_TIP, 2.0)) if tip is not AF else (_table(),))
    return craft, layout(craft, hs.mesh_unchecked(craft, plan)), plan


def _drag(lay, cl, speed: ArrayLike = 6.0):  # speed: a number or an array of the shape of cl
    count = len(lay.strip_part)
    shape = np.shape(cl) if np.ndim(cl) else (count,)
    return StripDrag(np.zeros(shape + (3,)), np.zeros(shape[:-1] + (1, 6)),
                     np.broadcast_to(cl, shape).copy(), np.broadcast_to(speed, shape).copy())


def _moments(lay, tables, cl, flap, speed: ArrayLike = 6.0) -> FlapMoments:
    return flap_section_moments(lay, tables, _drag(lay, cl, speed), flap, RHO)


def test_the_branch_reads_the_table_at_its_points():
    table = _table()
    assert table.ch is not None and table.ch_cl is not None
    branch = hinge_branch_of(table)
    assert not branch.borrowed.any()
    for f in range(len(FLAPS_RAD)):
        for r in range(len(RE)):
            k = 10
            got, _, _ = read_branch(
                np.array([table.ch_cl[f, r, k]]), np.array([np.log10(RE[r])]),
                np.array([FLAPS_RAD[f]]), branch.log_re0, branch.dlog_re, branch.n_re,
                branch.flap0, branch.dflap, branch.n_flap, branch.cl_low, branch.cl_high,
                branch.ch)
            assert got[0] == pytest.approx(table.ch[f, r, k], abs=1e-12)


def test_the_branch_ends_at_the_points_that_have_a_value():
    ch, ch_cl = _arrays()
    ch[..., :3] = np.nan
    ch_cl[..., -2:] = np.nan
    want_ch_cl = _arrays()[1]
    table = make_table(hinge=0.75, alpha=ALPHA, ch=ch, ch_cl=ch_cl)
    branch = hinge_branch_of(table)
    np.testing.assert_array_equal(branch.cl_low, want_ch_cl[..., 3])
    np.testing.assert_array_equal(branch.cl_high, want_ch_cl[..., -3])
    assert not branch.borrowed.any()


def test_a_table_with_no_hinge_has_no_branch():
    with pytest.raises(InvalidDefinition):
        hinge_branch_of(make_table(hinge=None))


def test_a_table_with_no_cell_that_has_a_branch_is_refused():
    ch, ch_cl = _arrays()
    ch[:] = np.nan
    with pytest.raises(InvalidDefinition):
        hinge_branch_of(make_table(hinge=0.75, alpha=ALPHA, ch=ch, ch_cl=ch_cl))


def test_the_moment_of_a_flap_is_the_sum_of_its_strips():
    craft, lay, plan = _plate()
    tables = flap_tables(craft, lay, plan)
    assert tables is not None
    moments = _moments(lay, tables, 0.4, [0.1])
    strips = lay.strip_flap == 0
    assert strips.all()
    want = np.sum(0.5 * RHO * 36.0 * lay.strip_chord_m**2 * lay.strip_width_m
                  * (0.03 * 0.4 - 0.5 * 0.1) * lay.strip_hinge_cos)
    assert moments.flap_nm.shape == (1,)
    assert moments.flap_nm[0] == pytest.approx(want, rel=1e-12)
    assert moments.flap_nm[0] < 0.0
    assert moments.strip_ch == pytest.approx(0.03 * 0.4 - 0.05, rel=1e-12)
    assert not moments.outside.any()


def test_a_strip_between_two_sections_mixes_the_two_values():
    craft, lay, plan = _plate(tip=AF_TIP)
    tables = flap_tables(craft, lay, plan)
    assert tables is not None
    assert (tables.strip_table == [0, 1]).all()
    ch = 0.03 * 0.4 - 0.5 * 0.1
    tables = dataclasses.replace(tables, strip_mix=np.full(len(lay.strip_part), 0.25))
    moments = _moments(lay, tables, 0.4, [0.1])
    assert moments.strip_ch == pytest.approx(1.25 * ch, rel=1e-12)


def test_outside_the_branch_takes_the_end_value_and_says_so():
    craft, lay, plan = _plate()
    tables = flap_tables(craft, lay, plan)
    assert tables is not None
    count = len(lay.strip_part)
    high = np.arange(count) % 2 == 0
    cl = np.where(high, 3.0, 0.4)
    moments = _moments(lay, tables, cl, [0.1])
    # cl_high is 2.0 at flap node 0.0 and 2.4 at 0.2; ch there is 0.06 and -0.028.
    np.testing.assert_array_equal(moments.outside, high)
    np.testing.assert_array_equal(moments.causes, _only("lift", high))
    np.testing.assert_allclose(moments.strip_ch[high], 0.5 * (0.06 - 0.028), rtol=1e-12)
    np.testing.assert_allclose(moments.strip_ch[~high], 0.03 * 0.4 - 0.05, rtol=1e-12)
    over = _moments(lay, tables, 0.4, [0.5])
    assert over.outside.all()
    np.testing.assert_array_equal(over.causes, _only("flap", np.ones(count, dtype=bool)))
    np.testing.assert_allclose(over.strip_ch, 0.03 * 0.4 - 0.5 * 0.2, rtol=1e-12)
    nu = tables.viscosity_m2s
    fast = _moments(lay, tables, 0.4, [0.1], speed=10.0 ** 7.0 * nu / CHORD_M)
    assert fast.outside.all()
    np.testing.assert_array_equal(fast.causes, _only("reynolds", np.ones(count, dtype=bool)))


def _only(cause: str, strips) -> np.ndarray:
    """The array `FlapMoments.causes` with `cause` true at `strips` and nothing else."""
    causes = np.zeros((len(strips), len(HINGE_CAUSES)), dtype=bool)
    causes[:, HINGE_CAUSES.index(cause)] = strips
    return causes


def test_an_empty_cell_borrows_the_nearest_flap_cell_and_says_so():
    ch, ch_cl = _arrays()
    ch[2, 1] = np.nan
    ch_cl[2, 1] = np.nan
    table = make_table(hinge=0.75, alpha=ALPHA, ch=ch, ch_cl=ch_cl)
    branch = hinge_branch_of(table)
    want = np.zeros(branch.borrowed.shape, dtype=bool)
    want[2, 1] = True
    np.testing.assert_array_equal(branch.borrowed, want)
    np.testing.assert_array_equal(branch.ch[2, 1], branch.ch[1, 1])
    np.testing.assert_array_equal(branch.cl_low[2, 1], branch.cl_low[1, 1])
    np.testing.assert_array_equal(branch.cl_high[2, 1], branch.cl_high[1, 1])
    craft, lay, _ = _plate()
    plan = dataclasses.replace(_plate()[2], tables=(table,))
    tables = flap_tables(craft, lay, plan)
    assert tables is not None
    speed = 10.0 ** RE_MID * tables.viscosity_m2s / CHORD_M
    inside = _moments(lay, tables, 0.4, [0.2], speed=speed)
    assert inside.outside.all()
    np.testing.assert_array_equal(
        inside.causes, _only("borrowed", np.ones(len(lay.strip_part), dtype=bool)))
    elsewhere = _moments(lay, tables, 0.4, [-0.2], speed=speed)
    assert not elsewhere.outside.any()



def _tables_of(ch, ch_cl, alpha=ALPHA):
    craft, lay, plan = _plate()
    table = make_table(hinge=0.75, alpha=alpha, ch=ch, ch_cl=ch_cl)
    tables = flap_tables(craft, lay, dataclasses.replace(plan, tables=(table,)))
    assert tables is not None
    return lay, tables


SLOPE = np.array([0.02, 0.03, 0.05])  # `ch` by `ch_cl` of each flap node: no cell is like another


def _short_cell_tables():
    """The linear law of the file, with a slope for each flap node (`SLOPE`); flap node 2 has no
    value at the last 10 points of its sweep, so its lift range ends at 1.9 (the others at 2.0
    and 2.4 for the nodes 0 and 1)."""
    ch, ch_cl = _arrays()
    ch = SLOPE[:, None, None] * ch_cl - 0.5 * FLAPS_RAD[:, None, None]
    ch[2, :, -10:] = np.nan
    ch_cl[2, :, -10:] = np.nan
    return _tables_of(ch, ch_cl)


def test_a_cell_is_read_at_the_lift_of_the_strip():
    lay, tables = _short_cell_tables()
    speed = 10.0**RE_MID * tables.viscosity_m2s / CHORD_M
    moments = _moments(lay, tables, 0.4, [0.1], speed=speed)
    want = 0.5 * 0.03 * 0.4 + 0.5 * (0.05 * 0.4 - 0.1)
    np.testing.assert_allclose(moments.strip_ch, want, rtol=0.0, atol=1e-12)
    assert not moments.outside.any()


def test_a_lift_outside_one_cell_is_flagged():
    lay, tables = _short_cell_tables()
    speed = 10.0**RE_MID * tables.viscosity_m2s / CHORD_M
    moments = _moments(lay, tables, 1.95, [0.1], speed=speed)
    assert moments.outside.all()
    # Flap node 1 (0.0) at the lift 1.95; flap node 2 (0.2) at its end, 1.9.
    want = 0.5 * (0.03 * 1.95) + 0.5 * (0.05 * 1.9 - 0.5 * 0.2)
    np.testing.assert_allclose(moments.strip_ch, want, rtol=0.0, atol=1e-12)


def test_a_symmetric_table_gives_opposite_moments():
    alpha = np.arange(-16.0, 16.25, 0.5)
    flap = FLAPS_RAD[:, None, None] + np.zeros((1, len(RE), 1))
    ch_cl = 0.1 * alpha[None, None, :] + 2.0 * flap
    ch = np.array([0.05, 0.03, 0.05])[:, None, None] * ch_cl - 0.5 * flap
    ch[2, 0, -10:] = np.nan  # holes on one side of one cell
    ch_cl[2, 0, -10:] = np.nan
    lay, tables = _tables_of(ch, ch_cl, alpha)
    speed = 10.0**5.0 * tables.viscosity_m2s / CHORD_M
    up = _moments(lay, tables, 0.5, [0.1], speed=speed)
    down = _moments(lay, tables, -0.5, [-0.1], speed=speed)
    np.testing.assert_allclose(up.strip_ch, -down.strip_ch, rtol=1e-12)
    assert not up.outside.any() and not down.outside.any()
    assert up.flap_nm[0] == pytest.approx(-down.flap_nm[0], rel=1e-12)


def test_an_empty_row_of_a_reynolds_node_borrows_the_nearest_reynolds_node():
    ch, ch_cl = _arrays()
    ch[:, 2] = np.nan
    ch_cl[:, 2] = np.nan
    branch = hinge_branch_of(make_table(hinge=0.75, alpha=ALPHA, ch=ch, ch_cl=ch_cl))
    np.testing.assert_array_equal(branch.borrowed[:, 2], True)
    assert not branch.borrowed[:, :2].any()
    np.testing.assert_array_equal(branch.ch[:, 2], branch.ch[:, 1])


def test_a_strip_with_no_speed_has_no_moment():
    craft, lay, plan = _plate()
    tables = flap_tables(craft, lay, plan)
    assert tables is not None
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        moments = _moments(lay, tables, 0.0, [0.1], speed=0.0)
    assert moments.flap_nm[0] == 0.0
    assert not np.isnan(moments.strip_ch).any()
    assert not moments.outside.any()
    cl = np.full(len(lay.strip_part), np.nan)
    again = _moments(lay, tables, cl, [0.1], speed=0.0)
    assert again.flap_nm[0] == 0.0 and not np.isnan(again.strip_ch).any()
    assert not again.outside.any()
    speed = np.where(np.arange(len(cl)) == 0, 0.0, 6.0)
    mixed = _moments(lay, tables, np.where(speed == 0.0, np.nan, 0.4), [0.1], speed=speed)
    assert np.isfinite(mixed.flap_nm).all() and mixed.strip_ch[0] == 0.0 and mixed.flap_nm[0] < 0.0


def test_a_strip_with_a_speed_that_is_not_a_number_gives_a_moment_that_is_not_a_number():
    craft, lay, plan = _plate()
    tables = flap_tables(craft, lay, plan)
    assert tables is not None
    speed = np.where(np.arange(len(lay.strip_part)) == 3, np.nan, 6.0)
    moments = _moments(lay, tables, 0.4, [0.1], speed=speed)
    assert np.isnan(moments.flap_nm[0]) and np.isnan(moments.strip_ch[3])
    assert np.isfinite(np.delete(moments.strip_ch, 3)).all() and not moments.outside.any()
    np.testing.assert_array_equal(
        np.delete(moments.strip_ch, 3), np.delete(_moments(lay, tables, 0.4, [0.1]).strip_ch, 3))


def test_a_flap_angle_vector_of_the_wrong_size_is_refused():
    craft, lay, plan = _plate()
    tables = flap_tables(craft, lay, plan)
    assert tables is not None
    with pytest.raises(InvalidDefinition):
        _moments(lay, tables, 0.4, [0.1, 0.2])


def test_the_input_is_one_step():
    # The flap angles are (F,) and the strip arrays of `StripDrag` are (S,): no march form.
    craft, lay, plan = _plate()
    tables = flap_tables(craft, lay, plan)
    assert tables is not None
    count = len(lay.strip_part)
    with pytest.raises(InvalidDefinition, match="flap angles"):
        _moments(lay, tables, 0.4, [[0.1], [0.1]])
    with pytest.raises(InvalidDefinition, match="one step"):
        _moments(lay, tables, np.full((2, count), 0.4), [0.1])


def test_a_craft_with_no_flap_has_no_flap_tables():
    foil = hs.Foil("plate", sections=(hs.Section((0.0, -0.5, 0.0), CHORD_M, AF),
                                      hs.Section((0.0, 0.5, 0.0), CHORD_M, AF)))
    craft = hs.Craft("plate", [foil], body=BODY_PART)
    plan = hs.Solve(dt_s=CHORD_M / 24.0, reference_speed_ms=6.0, speed_range_ms=(4.0, 10.0),
                    tables=(make_table(hinge=None),))
    lay = layout(craft, hs.mesh_unchecked(craft, plan))
    assert flap_tables(craft, lay, plan) is None


# The check value of the lattice against the 2-D lumped-vortex solution (design check 4)

RATIOS_32 = (0.93966, 1.00236)
"""The ratios of the lattice to the 2-D value at 32 rings along the chord (incidence slope,
flap slope), measured 2026-12-06: a pin, not a band (check 4 has no band). The ratios at 4, 8
and 16 rings: 0.8182 and 1.1194, 0.9069 and 1.0632, 0.9327 and 1.0249. The incidence slope of
the wing of aspect ratio 20 is below the 2-D value (the induced flow); the flap slope comes to
the 2-D value as the rings get smaller."""


def test_the_lattice_value_against_thin_airfoil_theory():
    incidence_2d, flap_2d = lumped_vortex_slopes()
    print(f"\n2-D lumped vortex, {PANELS} panels: incidence slope {incidence_2d:.6f}, flap slope "
          f"{flap_2d:.6f} N m / m / rad")
    assert incidence_2d < 0.0 and flap_2d < 0.0
    ratios = {}
    for chordwise in (4, 8, 16, 32):
        incidence, flap = lattice_slopes(chordwise)
        ratios[chordwise] = (incidence / incidence_2d, flap / flap_2d)
        print(f"{chordwise:2d} rings: incidence {incidence:.6f} (ratio "
              f"{ratios[chordwise][0]:.4f}), flap {flap:.6f} (ratio {ratios[chordwise][1]:.4f})")
    assert ratios[32] == pytest.approx(RATIOS_32, rel=0.01)


# The function body of before the fast path (all strips, one read for each table of each column).
def _reference_read(tables, lay, cl, speed, flap):
    reynolds = speed * lay.strip_chord_m / tables.viscosity_m2s
    log_re = np.log10(np.maximum(reynolds, 1e-300))
    count = len(cl)
    out = np.zeros((2, 3, count))
    edge = np.zeros(count, dtype=bool)
    for column in range(2):
        weight = (1.0 - tables.strip_mix) if column == 0 else tables.strip_mix
        for table in np.unique(tables.strip_table[:, column]):
            rows = tables.strip_table[:, column] == table
            n_re, n_flap = int(tables.n_re[table]), int(tables.n_flap[table])
            log_re0, dlog_re = float(tables.log_re0[table]), float(tables.dlog_re[table])
            flap0, dflap = float(tables.flap0[table]), float(tables.dflap[table])
            out[column][:, rows] = np.stack(read_branch(
                cl[rows], log_re[rows], flap[rows], log_re0, dlog_re, n_re, flap0, dflap, n_flap,
                tables.cl_low[table], tables.cl_high[table], tables.ch[table],
            ))
            # The axes of this table, and the cells that the reading uses.
            x = np.clip((flap[rows] - flap0) / dflap, 0.0, n_flap - 1) if n_flap > 1 else (
                np.zeros(int(rows.sum())))
            y = np.clip((log_re[rows] - log_re0) / dlog_re, 0.0, n_re - 1)
            f0, f1, wf = node_cell(x, n_flap)
            r0, r1, wr = node_cell(y, n_re)
            used = np.zeros(int(rows.sum()), dtype=bool)
            for f, wf_node in ((f0, 1.0 - wf), (f1, wf)):
                for r, wr_node in ((r0, 1.0 - wr), (r1, wr)):
                    cell_cl = cl[rows]
                    low, high = tables.cl_low[table][f, r], tables.cl_high[table][f, r]
                    used |= (wf_node * wr_node > 0.0) & (
                        tables.borrowed[table][f, r] | (cell_cl < low) | (cell_cl > high)
                    )
            beyond = (
                (log_re[rows] < log_re0) | (log_re[rows] > log_re0 + dlog_re * (n_re - 1))
                | (flap[rows] < flap0) | (flap[rows] > flap0 + dflap * (n_flap - 1))
            )
            edge[rows] |= (used | beyond) & (weight[rows] > 0.0)
    value = ((1.0 - tables.strip_mix) * out[0] + tables.strip_mix * out[1])[0]
    return value, edge


def _reference_moments(lay, tables, drag, flap, density):
    flap = np.asarray(flap, dtype=np.float64)
    cl, speed = np.asarray(drag.strip_cl), np.abs(np.asarray(drag.strip_speed_ms))
    has, moving = lay.strip_flap >= 0, speed > 0.0
    cl = np.where(moving, cl, 0.0)
    value, outside = _reference_read(tables, lay, cl, speed, np.append(flap, 0.0)[lay.strip_flap])
    ch = np.where(has & moving, value, 0.0)
    moment = (0.5 * density * speed**2 * lay.strip_chord_m**2 * lay.strip_width_m * ch
              * lay.strip_hinge_cos)
    flap_nm = np.bincount(lay.strip_flap[has], weights=moment[has],
                          minlength=len(lay.flap_signals))
    return flap_nm, ch, outside & has & moving


def _two_flap_plate(tables, tip=AF_TIP):
    """The plate of two flaps (a left and a right one) with the section tables `tables`: the craft,
    its layout and its solve."""
    sections = (hs.Section((0.25 * CHORD_M, -0.5, 0.0), CHORD_M, AF),
                hs.Section((0.25 * CHORD_M, 0.5, 0.0), CHORD_M, tip))
    flaps = (hs.Flap("left", 0.75, limits_rad=(-0.2, 0.2), eta=(0.0, 0.45)),
             hs.Flap("right", 0.75, limits_rad=(-0.2, 0.2), eta=(0.55, 1.0)))
    craft = hs.Craft("plate", [hs.Foil("plate", sections=sections, flaps=flaps)], body=BODY_PART)
    aspect = (1.0 / 10) / (CHORD_M / 4) * (1.0 + 1e-9)
    part_plan = hs.PartMesh(chordwise=4, max_ring_aspect=aspect, tip_inset=0.0, least_strips=1)
    plan = hs.Solve(dt_s=CHORD_M / 24.0, reference_speed_ms=6.0, speed_range_ms=(4.0, 10.0),
                    parts={"plate": part_plan}, tables=tables)
    return craft, layout(craft, hs.mesh_unchecked(craft, plan)), plan


def _equal_to_reference(lay, tables, rng, steps=12):
    """Compare `flap_section_moments` with the old body for random steps (one step each, with
    a NaN lift at a strip with no speed and at a moving strip). The flag `outside` is the
    union of the causes."""
    count = len(lay.strip_part)
    drags, angles = [], []
    for k in range(steps):
        cl = rng.uniform(-3.0, 3.0, count)
        speed = rng.uniform(0.0, 12.0, count) * (rng.uniform(size=count) > 0.2)
        if k % 3 == 0:
            cl[np.flatnonzero(speed == 0.0)[:1]] = np.nan   # no speed
            cl[np.flatnonzero(speed > 0.0)[:1]] = np.nan    # a moving strip
        drags.append(StripDrag(np.zeros((count, 3)), np.zeros((1, 6)), cl, speed))
        angles.append(rng.uniform(-0.4, 0.4, 2))
        got = flap_section_moments(lay, tables, drags[-1], angles[-1], RHO)
        want = _reference_moments(lay, tables, drags[-1], angles[-1], RHO)
        for have, expected in zip(got[:3], want, strict=True):
            np.testing.assert_array_equal(have, expected)
        np.testing.assert_array_equal(got.causes.any(axis=1), got.outside)


def _holed_tables():
    """A table with a hole in the middle of the sweep of two cells, so that the second Reynolds
    node of flap node 0 and the first one of flap node 2 are empty and borrow."""
    ch, ch_cl = _arrays()
    ch[0, 1] = np.nan
    ch_cl[0, 1] = np.nan
    ch[2, 0] = np.nan
    ch_cl[2, 0] = np.nan
    return make_table(hinge=0.75, alpha=ALPHA, ch=ch, ch_cl=ch_cl)


def _small_axis_table(flaps, re):
    ch, ch_cl = _arrays(1.0, flaps, re)
    return make_table(hinge=0.75, alpha=ALPHA, flaps=flaps, re=re, ch=ch, ch_cl=ch_cl)


@pytest.mark.parametrize("name", ["mix", "same table", "borrowed", "one flap node",
                                  "one Reynolds node"])
def test_the_fast_path_equals_the_slow_reference_bit_for_bit(name):
    tip = AF_TIP
    if name == "mix":
        tables = (_table(), _table(AF_TIP, 2.0))
    elif name == "same table":
        tables, tip = (_table(),), AF
    elif name == "borrowed":
        tables, tip = (_holed_tables(),), AF
    elif name == "one flap node":
        tables, tip = (_small_axis_table(np.zeros(1), RE),), AF
    else:
        tables, tip = (_small_axis_table(FLAPS_RAD, np.array([1e6])),), AF
    craft, lay, plan = _two_flap_plate(tables, tip)
    flap_tables_of = flap_tables(craft, lay, plan)
    assert flap_tables_of is not None
    assert {0, 1, -1} <= set(lay.strip_flap.tolist())
    flapped = lay.strip_flap >= 0
    if name == "mix":
        assert flap_tables_of.strip_mix[flapped].min() > 0.0
    if name == "borrowed":
        assert flap_tables_of.borrowed.any()
    if name == "same table":
        pair = flap_tables_of.strip_table[flapped]
        assert (pair[:, 0] == pair[:, 1]).all()
    rng = np.random.default_rng(3)
    _equal_to_reference(lay, flap_tables_of, rng)
    if name == "mix":
        # A second layout of the same craft with the same `FlapTables`: a second prepared record.
        other = layout(craft, hs.mesh_unchecked(craft, plan))
        assert other is not lay
        _equal_to_reference(other, flap_tables_of, rng, steps=3)
        assert len(flap_tables_of._prepared) == 2


def test_an_axis_that_is_not_uniform_names_the_hinge_branch():
    table = make_table(hinge=0.75, re=np.array([1e5, 3e5, 2e6]))
    with pytest.raises(InvalidDefinition, match="^hinge branch: the axis re is not uniform"):
        hinge_branch_of(table)


def test_a_dry_strip_has_no_moment_and_a_laid_out_strip_its_width():
    """Free-surface design 5.3, zero form: the plate 10 mm above the calm-water plane is dry (each
    strip fraction 0) and its flap has a moment of 0, whatever c_l the strips hold. 10 mm below,
    the fractions are 1 and the moment keeps the bits of no cut. A fraction 0.5 on each strip
    (the laid-out width of a strut strip) gives half the moment."""
    craft, lay, plan = _plate()
    tables = flap_tables(craft, lay, plan)
    assert tables is not None
    geometry = lay.geometry()
    drag = _drag(lay, 0.3)
    flap = [0.1]
    rest = flap_section_moments(lay, tables, drag, flap, RHO)
    assert np.all(rest.flap_nm != 0.0)
    dry = cut(lay, geometry, pose_of(0.01, 0.0, 0.0)).strip_wet
    assert np.all(dry == 0.0)
    assert np.all(flap_section_moments(lay, tables, drag, flap, RHO, wet=dry).flap_nm == 0.0)
    wet = cut(lay, geometry, pose_of(-0.01, 0.0, 0.0)).strip_wet
    assert np.all(wet == 1.0)
    deep = flap_section_moments(lay, tables, drag, flap, RHO, wet=wet)
    assert np.array_equal(deep.flap_nm, rest.flap_nm)
    half = flap_section_moments(lay, tables, drag, flap, RHO, wet=np.full(len(dry), 0.5))
    np.testing.assert_allclose(half.flap_nm, 0.5 * rest.flap_nm, rtol=1e-15, atol=0.0)
