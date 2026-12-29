"""The kept cavitation tables (`hydrosandbox.solver.cavitation_tables`; design 2026-12-28, section
17). The tables come from a formula, but for the test with the mark `tables`, which runs XFOIL
(`pixi run -e tables test-tables`)."""

from __future__ import annotations

import dataclasses
import importlib
from pathlib import Path
from typing import Any

import numpy as np
import pytest
from cavitation_fixture import formula_table, keep_formula_tables
from trim_craft import TABLES, boat_solve

import hydrosandbox as hs
from hydrosandbox.solver.cavitation_tables import (
    CAVITATION_TABLE_HOLES_KIND,
    KIND,
    LIMITS,
    by_lift,
    cavitation_key,
    keep_cavitation,
    kept_cavitation,
    read_limits,
    strip_cavitation,
)
from hydrosandbox.solver.drag_tables import read_strip_drag
from hydrosandbox.solver.layout import layout
from hydrosandbox.solver.table_jobs import TableJob, jobs_kind, read_jobs, table_jobs

ROOT = Path(__file__).parents[2]


@pytest.fixture(scope="module")
def boat():
    craft = hs.reference_boat()
    solve = boat_solve(free_surface="image", tables=hs.read_section_tables(TABLES / "boat"))
    lay = layout(craft, hs.mesh(craft, solve))
    return craft, lay, solve, table_jobs(craft, lay, solve)


def test_a_table_comes_back_as_it_was(boat, tmp_path):
    job = boat[3][0]
    table = formula_table(job, front_up=1.0, fall_low=0.4)
    keep_cavitation(hs.Store(tmp_path), job, table)
    back = kept_cavitation(hs.Store(tmp_path), job)
    assert back is not None and (back.section, back.name, back.tool) == (
        table.section, table.name, table.tool)
    for name in ("re", "flap_rad", "cl", "limits"):
        assert getattr(back, name).tobytes() == getattr(table, name).tobytes()
    assert cavitation_key(job) != job.key


def test_a_table_of_another_hinge_or_axis_is_refused(boat, tmp_path):
    job = next(job for job in boat[3] if job.hinge_x_over_c is not None)
    table = formula_table(job)
    for bad in (dataclasses.replace(table, hinge_x_over_c=0.5),
                dataclasses.replace(table, re=table.re * 1.01)):
        with pytest.raises(hs.InvalidDefinition, match="not that of the job"):
            keep_cavitation(hs.Store(tmp_path), job, bad)


def test_an_empty_cell_takes_the_nearest_flap_angle(boat, tmp_path):
    craft, lay, solve, jobs = boat
    job = next(job for job in jobs if job.flap_range_rad is not None)
    table = formula_table(job, front_up=1.0)
    limits, cl = table.limits.copy(), table.cl.copy()
    limits[0] = np.arange(table.flap_rad.size)[:, None, None]
    cl[0, 0] = np.nan  # no solution in the first cell
    holes = dataclasses.replace(table, cl=cl, limits=limits)
    values, low, high, empty = by_lift(holes)
    assert empty == [(0, 0)]
    assert np.all(values[0, 0, 0] == 1.0) and (low[0, 0], high[0, 0]) == (-1.0, 1.5)
    store = hs.Store(tmp_path)
    keep_formula_tables(store, craft, lay, solve)
    keep_cavitation(store, job, holes)
    _, notes = strip_cavitation(craft, lay, solve, store)
    assert [(n.kind, n.subject, n.number) for n in notes] == [
        (CAVITATION_TABLE_HOLES_KIND, (job.airfoil.name, job.section), 1)]


def test_each_strip_reads_the_limits_of_its_section(boat, tmp_path):
    craft, lay, solve, jobs = boat
    store = hs.Store(tmp_path)
    for k, job in enumerate(jobs):
        keep_cavitation(store, job, formula_table(job, **{
            name: 10.0 * k + n for n, name in enumerate(LIMITS)}))
    limits, notes = strip_cavitation(craft, lay, solve, store)
    assert not notes
    strips = len(lay.strip_part)
    found, low, high = read_limits(limits, np.full(strips, 0.3), np.full(strips, 6.0),
                                   lay.strip_chord_m, np.zeros(strips))
    for n, values in enumerate(found):
        assert np.allclose(values, 10.0 * _section_of(limits.tables) + n)
    assert np.allclose(low, -1.0) and np.allclose(high, 1.5)
    assert len(set(np.round(found[0]))) == len(jobs)


def test_one_pass_is_the_read_of_the_section_drag(boat, tmp_path):
    """Random cells, lifts, speeds and flap angles, also past the ends of each axis."""
    craft, lay, solve, jobs = boat
    store, rng = hs.Store(tmp_path), np.random.default_rng(1)
    for job in jobs:
        table = formula_table(job)
        ends = rng.uniform(0.6, 1.2, (*table.cl.shape[:2], 1))
        keep_cavitation(store, job, dataclasses.replace(
            table, cl=table.cl * ends, limits=rng.uniform(0.0, 3.0, table.limits.shape)))
    limits, _ = strip_cavitation(craft, lay, solve, store)
    strips = len(lay.strip_part)
    for _ in range(20):
        given = (rng.uniform(-1.6, 2.0, strips), rng.uniform(0.5, 30.0, strips), lay.strip_chord_m,
                 rng.uniform(-0.5, 0.5, strips))
        found, low, high = read_limits(limits, *given)
        for n, row in enumerate(found):
            one = dataclasses.replace(limits.tables, cd=limits.values[..., n])
            value, one_low, one_high, _ = read_strip_drag(one, *given)
            assert np.allclose(row, value, rtol=0.0, atol=1e-12)
            assert np.allclose(low, one_low) and np.allclose(high, one_high)


def _section_of(tables) -> np.ndarray:
    """The number of the section of each strip; a strip between two sections has a mix."""
    first, second = tables.strip_table[:, 0], tables.strip_table[:, 1]
    return (1.0 - tables.strip_mix) * first + tables.strip_mix * second


def test_missing_tables_are_refused_with_the_command_that_makes_them(boat, tmp_path):
    craft, lay, solve, jobs = boat
    store = hs.Store(tmp_path)
    keep_cavitation(store, jobs[0], formula_table(jobs[0]))
    with pytest.raises(hs.MissingKeys, match="cavitation tables") as caught:
        strip_cavitation(craft, lay, solve, store)
    data: Any = caught.value.data
    assert data["missing"] == [cavitation_key(job) for job in jobs[1:]]
    assert jobs_kind(data["jobs_file"]) == KIND and data["command"] in str(caught.value)
    folder, asked = read_jobs(data["jobs_file"])
    assert folder == tmp_path and [cavitation_key(j) for j in asked] == data["missing"]


@pytest.mark.parametrize("store", [None, hs.Store()])
def test_a_store_with_no_folder_is_refused(boat, store):
    craft, lay, solve, _ = boat
    with pytest.raises(hs.InvalidDefinition, match="store with a folder"):
        strip_cavitation(craft, lay, solve, store)


@pytest.mark.tables
def test_the_maker_gives_the_two_sides_of_a_symmetric_section_alike(tmp_path, monkeypatch):
    """XFOIL on a NACA 0012: `K_start` is the same for a lift up and down, `K_fall` of the lower side
    at a lift down is that of the upper side at the lift up, and the start is at the nose at a high
    lift. The zones of the side with the high pressure are not compared: the nose point, on the edge
    of the suction peak, is in both sides."""
    pytest.importorskip("aerosandbox")
    monkeypatch.syspath_prepend(str(ROOT / "cfd"))
    monkeypatch.syspath_prepend(str(ROOT / "scripts"))
    maker: Any = importlib.import_module("make_tables")
    job = TableJob(hs.Airfoil.naca4("0012"), None, None, (1.0e6, 1.5e6))
    store = hs.Store(tmp_path)
    keep_cavitation(store, job, maker.make_cavitation(job))
    table = kept_cavitation(store, job)
    assert table is not None
    values, low, high, empty = by_lift(table)
    assert not empty and low.max() < -0.8 and high.min() > 0.8
    lift = np.linspace(-0.7, 0.7, 15)
    grid = np.linspace(low[0, 0], high[0, 0], values.shape[-1])
    rows = np.array([np.interp(lift, grid, row[0, 0]) for row in values])
    start = rows[:4].max(axis=0)
    assert np.allclose(start, start[::-1], atol=0.02)
    assert np.allclose(rows[LIMITS.index("fall_up")], rows[LIMITS.index("fall_low")][::-1],
                       atol=0.02)
    assert start[-1] == rows[LIMITS.index("front_up"), -1] > 1.5
