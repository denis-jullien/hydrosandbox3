"""The table maker `scripts/make_tables.py` (design 6.5) in the pixi environment `tables`.

Mark `tables`: deselected by default; run with `pixi run -e tables pytest -m tables
tests/solver/test_make_tables.py` (the task `pixi run -e tables test-tables`). This file does not
import NeuralFoil or aerosandbox when it is imported: the tests start the script with the
Python of the environment, and the tests of its functions load it in a fixture.

Measured before the test was written (stage 3, Task 6 report): two runs of the maker on one job
give bit-equal tables, and the tables of the MiniPOC of today come again bit for bit from the
inputs of the maker of today. So the band is 0: the made table has the digest of the file of
today, with one field changed by ruling M1 of the fix round: the tool text is now `TABLE_TOOL`
(it names the maker and the aerosandbox version too), the file of today has
"neuralfoil 0.3.3 xlarge".
"""

import dataclasses
import importlib.util
import os
import shlex
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest
from built_crafts import typed_minipoc

import hydrosandbox as hs
from hydrosandbox.definition.section_table import TABLE_TOOL
from hydrosandbox.solver.table_jobs import TableJob, kept_table, write_jobs
from hydrosandbox.store import Store

pytestmark = pytest.mark.tables

ROOT = Path(__file__).parents[2]
SCRIPT = ROOT / "scripts" / "make_tables.py"


@pytest.fixture(scope="module")
def make_tables():
    """The script as a module. It imports aerosandbox and NeuralFoil, so it is loaded here, in
    the environment `tables`, and not when this file is imported (the default environment
    collects this file too)."""
    pytest.importorskip("aerosandbox")
    pytest.importorskip("neuralfoil")
    sys.path.insert(0, str(SCRIPT.parent))
    spec = importlib.util.spec_from_file_location("make_tables", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module
TODAY = ROOT / "tests" / "data" / "crafts" / "minipoc_typed" / "tables"


def _job_of_today(name: str) -> TableJob:
    """The job of the MiniPOC airfoil `name` with the inputs of the maker of today
    (`make_section_tables.py`, deleted in Task 6): the chords of the sections that have the
    airfoil, the speed range of the solve and no rounding of the Reynolds range; the hinge and
    the union of the travels of the flaps of the parts with the airfoil."""
    craft, solve = typed_minipoc()
    chords, hinge, travel, airfoil = [], None, None, None
    for part in craft.lifting_parts():
        mine = [s for s in part.sections if s.airfoil.name == name]
        if not mine:
            continue
        airfoil = mine[0].airfoil
        chords += [s.chord_m for s in mine]
        for flap in getattr(part, "flaps", ()):
            low, high = flap.limits_rad
            hinge = flap.hinge_x_over_c
            travel = (low, high) if travel is None else (min(low, travel[0]),
                                                         max(high, travel[1]))
    assert airfoil is not None
    low_ms, high_ms = solve.speed_range_ms
    nu = solve.viscosity_m2s
    return TableJob(airfoil, hinge, travel,
                    (0.8 * low_ms * min(chords) / nu, 1.25 * high_ms * max(chords) / nu))


def _make(jobs_file: Path) -> None:
    subprocess.run([sys.executable, str(ROOT / "scripts" / "make_tables.py"), str(jobs_file)],
                   check=True, cwd=ROOT)


@pytest.mark.parametrize("name", ["StrutSec", "YAN_Minipoc_v6"])
def test_the_maker_makes_the_minipoc_table_of_today(tmp_path, name):
    job = _job_of_today(name)
    _make(write_jobs([job], tmp_path))
    made = kept_table(Store(tmp_path), job)
    today = next(t for t in hs.read_section_tables(TODAY) if t.name == name)
    assert made is not None
    assert made.tool == TABLE_TOOL and today.tool == "neuralfoil 0.3.3 xlarge"
    # All the other fields and all the arrays, bit for bit.
    assert dataclasses.replace(made, tool=today.tool, lift_ends=None).digest == today.digest
    # One row for each Reynolds node, from a wider sweep; the last row is at 9 million, above the
    # table, which ends below 1 million.
    assert made.lift_ends is not None
    sweeps = made.cl[:, np.abs(made.flap_rad).argmin()]
    assert made.lift_ends.shape == (2, made.re.size + 1, 2)
    assert np.all(made.lift_ends[:, -1, 0] > sweeps.max(axis=(1, 2)))
    if name == "StrutSec":  # no camber, and no flap: the table has the sweep of flap 0
        assert made.lift_ends[:, :-1, 0] == pytest.approx(sweeps.max(axis=-1), rel=1e-5)
        assert np.all(made.lift_ends[:, :-1, 1] <= sweeps.min(axis=-1) + 1e-5)
        assert made.lift_ends[..., 1] == pytest.approx(-made.lift_ends[..., 0], rel=1e-4)


def test_the_maker_makes_the_rounded_jobs_of_the_frozen_minipoc_and_the_build_takes_them(
        tmp_path):
    # The jobs of `hs.tables_needed` (the Reynolds ranges rounded on the grid): made, kept, read
    # back with the check of the whole table (ruling X9), and a build with tables="kept".
    craft, solve = typed_minipoc()
    store = Store(tmp_path)
    jobs = hs.tables_needed(craft, solve, store=store)
    assert len(jobs) == 4 and all(job.re_grid is not None for job in jobs)
    yan = next(job for job in jobs if job.airfoil.name == "YAN_Minipoc_v6")
    assert yan.re_range != _job_of_today("YAN_Minipoc_v6").re_range
    _make(write_jobs(jobs, tmp_path))
    for job in jobs:
        made = kept_table(Store(tmp_path), job)
        assert made is not None and made.tool == TABLE_TOOL
        assert (made.re[0], made.re[-1]) == pytest.approx(job.re_range, rel=1e-15)
    assert hs.tables_needed(craft, solve, store=Store(tmp_path)) == ()
    reference = solve.with_(engine="reference")
    sim = hs.build(craft, hs.mesh(craft, reference), reference.with_(tables="kept"),
                   store=Store(tmp_path))
    assert isinstance(sim.solve.tables, tuple) and len(sim.solve.tables) == 4
    assert sim._strip_tables is not None


def test_the_command_of_a_refusal_makes_the_tables_and_the_build_then_takes_them(tmp_path):
    craft = hs.reference_boat()
    # "none": a check of stages 2 and 3 in unbounded water (free-surface design D1).
    solve = hs.Solve(dt_s=0.005, reference_speed_ms=6.0, speed_range_ms=(4.0, 10.0),
                     engine="reference", tables="kept", free_surface="none")
    mesh = hs.mesh(craft, solve)
    with pytest.raises(hs.MissingKeys) as error:
        hs.build(craft, mesh, solve, store=Store(tmp_path))
    subprocess.run(shlex.split(str(error.value.data["command"])), check=True, cwd=tmp_path)
    assert hs.tables_needed(craft, solve, store=Store(tmp_path)) == ()
    sim = hs.build(craft, mesh, solve, store=Store(tmp_path))
    assert sim.solve.tables != "kept" and len(sim.solve.tables or ()) == 2
    result = sim.captive(hs.Captive({hs.flight.surge: 6.0}))
    assert result.total_wrench_body[0] < 0.0


@pytest.mark.gpu
def test_the_minipoc_craft_file_with_its_own_solve_end_to_end(tmp_path):
    # The shipped default solve of the craft file (tables="kept", the GPU engine) built end to
    # end, from an empty store (final review of stage 3, design review m9): the load, the jobs,
    # the maker, the mesh and the build with the store, one captive case.
    loaded = hs.load(ROOT / "vessels" / "minipoc" / "minipoc.py", params={})
    craft, solve = loaded.craft, loaded.solve
    assert solve is not None and solve.tables == "kept" and solve.engine == "warp"
    # "none": the check is of the tables path end to end, not of the free surface (design D1).
    solve = solve.with_(free_surface="none")
    jobs = hs.tables_needed(craft, solve, store=Store(tmp_path))
    assert [job.airfoil.name for job in jobs] == [
        "minipoc_aft_elev_v3_root_top", "YAN_Minipoc_v6", "RudderSec", "StrutSec"]
    _make(write_jobs(jobs, tmp_path))
    store = Store(tmp_path)
    assert hs.tables_needed(craft, solve, store=store) == ()
    sim = hs.build(craft, hs.mesh(craft, solve, store=store), solve, store=store)
    assert isinstance(sim.solve.tables, tuple) and len(sim.solve.tables) == 4
    result = sim.captive(hs.Captive({hs.flight.surge: 6.0}))
    drag = np.asarray(result.loads.of(craft.part("front_foil", hs.Foil)).strip_drag_n)
    # The section drag of each strip opposes the forward motion (+x forward): not zero, aft.
    assert drag.shape[-1] == 3 and np.all(drag[..., 0] < 0.0)


def test_the_script_fills_a_hole_between_two_points_and_counts_it(make_tables):
    alpha = np.array([0.0, 1.0, 2.0, 3.0, 4.0])
    values, count = make_tables.fill_holes(alpha, np.array([1.0, np.nan, 3.0, np.nan, np.nan]))
    assert np.array_equal(values, [1.0, 2.0, 3.0, np.nan, np.nan], equal_nan=True) and count == 1
    # A hole at the start stays, and the points are not on a uniform axis.
    values, count = make_tables.fill_holes(np.array([0.0, 1.0, 3.0, 4.0]),
                                           np.array([np.nan, 1.0, np.nan, 5.0]))
    assert np.allclose(values, [np.nan, 1.0, 11 / 3, 5.0], equal_nan=True) and count == 1
    values, count = make_tables.fill_holes(alpha, np.full(5, np.nan))
    assert np.isnan(values).all() and count == 0


def _fake_sweeps(make_tables, monkeypatch, converged,
                 version: object = "XFOIL Version 6.99"):
    """Make `hinge_sweep` give `converged(re)` converged points, the rest NaN, and the version
    text `version(re)` (or `version`). Give the list of the calls: "preload" for a build of the
    preload library, else the `xtr` value of a sweep."""
    calls: list[float | str] = []

    def sweep(coordinates, hinge, alpha, re, n_crit, xtr, **_kwargs):
        calls.append(xtr)
        count = converged(re)
        values = np.full(alpha.size, np.nan)
        values[:count] = 0.1
        text = version(re) if callable(version) else version
        return make_tables.xfoil_hinge.HingeSweep(*[values.copy() for _ in range(4)], text)

    monkeypatch.setattr(make_tables.xfoil_hinge, "hinge_sweep", sweep)
    monkeypatch.setattr(make_tables.xfoil_hinge, "preload_library",
                        lambda: calls.append("preload"))
    return calls


def test_a_sweep_with_too_few_points_is_an_empty_cell_that_the_table_counts(
        make_tables, monkeypatch):
    job = TableJob(hs.Airfoil.naca4("4412"), 0.75, (-0.1, 0.1), (3e5, 1e6))
    # Four converged points (the least is 5) at the highest Reynolds node: an empty cell.
    top = make_tables.table_re_axis(*job.re_range)[-1]
    calls = _fake_sweeps(make_tables, monkeypatch, lambda re: 4 if re == top else 20)
    table = make_tables.make_table(job)
    assert table.ch is not None and table.ch_cl is not None
    assert table.ch.shape == (table.flap_rad.size, table.re.size, table.alpha_deg.size)
    assert table.ch_empty == table.flap_rad.size
    assert np.isnan(table.ch[:, -1]).all() and np.isnan(table.ch_cl[:, -1]).all()
    assert np.isfinite(table.ch[:, 0, :20]).all()
    # The preload library is built one time, before the threads of the sweeps start.
    assert calls[0] == "preload" and calls.count("preload") == 1
    # Only the tripped setting is made: one sweep for each flap node and Reynolds node.
    sweeps = calls[1:]
    assert set(sweeps) == {job.trip_x_over_c} and len(sweeps) == table.ch[..., 0].size
    assert table.hinge_tool is not None and table.hinge_tool.endswith("tripped")


def test_a_table_with_no_value_at_the_flap_node_nearest_zero_fails_the_job(
        make_tables, monkeypatch):
    job = TableJob(hs.Airfoil.naca4("4412"), 0.75, (-0.1, 0.1), (3e5, 1e6))
    _fake_sweeps(make_tables, monkeypatch, lambda re: 0)
    with pytest.raises(SystemExit) as error:
        make_tables.make_table(job)
    text = str(error.value)
    assert "NACA 4412" in text and job.section in text and "flap node nearest 0" in text


def test_a_sweep_with_no_version_text_names_the_cell(make_tables, monkeypatch):
    job = TableJob(hs.Airfoil.naca4("4412"), 0.75, (-0.1, 0.1), (3e5, 1e6))
    top = make_tables.table_re_axis(*job.re_range)[-1]
    _fake_sweeps(make_tables, monkeypatch, lambda re: 20,
                 version=lambda re: "" if re == top else "XFOIL Version 6.99")
    with pytest.raises(SystemExit) as error:
        make_tables.make_table(job)
    text = str(error.value)
    assert "NACA 4412" in text and "no version text" in text and "did not start" in text
    assert f"Re {top:.4g}" in text


def test_a_job_with_no_hinge_needs_no_xfoil(tmp_path):
    job = TableJob(hs.Airfoil.naca4("0012"), None, None, (3e5, 1e6))
    jobs_file = write_jobs([job], tmp_path)
    # An empty PATH: no `xfoil` and no `cc`. The script gets the Python of this run by its path.
    subprocess.run([sys.executable, str(SCRIPT), str(jobs_file)], check=True, cwd=ROOT,
                   env={**os.environ, "PATH": ""})
    table = kept_table(Store(tmp_path), job)
    assert table is not None and table.ch is None and table.hinge_x_over_c is None
    # A file with a job with no hinge first and a job with a hinge: the run stops at the start,
    # names the programs, and makes no table (not even the first one).
    hinged = TableJob(hs.Airfoil.naca4("4412"), 0.75, (-0.1, 0.1), (3e5, 1e6))
    second = tmp_path / "second"
    second.mkdir()
    done = subprocess.run([sys.executable, str(SCRIPT), str(write_jobs([job, hinged], second))],
                          check=False, cwd=ROOT, env={**os.environ, "PATH": ""},
                          capture_output=True, text=True)
    assert done.returncode != 0 and "xfoil" in done.stderr and "cc" in done.stderr
    assert kept_table(Store(second), job) is None and kept_table(Store(second), hinged) is None
