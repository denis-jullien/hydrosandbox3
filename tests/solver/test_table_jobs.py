"""The drag tables as a kept step (design 6.5; ruling W8 of the stage 3 plan): the key of a table,
`hs.tables_needed`, the store kind `drag_table`, and a solve with `tables="kept"`. No test here
runs NeuralFoil: it is in the pixi environment `tables` only (`test_make_tables.py`). A small
fake maker (`_fake_table`) makes formula tables (`table_fixture.make_table`) on the axes that the
maker gives for a job, so that the check of a kept table (ruling X9) accepts them."""

import copy
import dataclasses
import importlib
import json
import math
import shlex
import shutil
from pathlib import Path
from typing import Any, cast

import numpy as np
import pytest
from built_crafts import typed_kitefoil, typed_minipoc
from flight_craft import with_parts
from helpers import USER_PLAN, user_boat
from table_fixture import make_table

import hydrosandbox as hs
from hydrosandbox.definition.section_table import (
    HINGE_MAKER_VERSION,
    HINGE_TOOL,
    SETTINGS,
    TABLE_ALPHA_DEG,
    TABLE_FLAP_STEP_DEG,
    TABLE_FREE_XTR,
    TABLE_MAKER_VERSION,
    TABLE_MODEL,
    TABLE_N_CRIT,
    TABLE_RE_RATIO,
    TABLE_TOOL,
    TABLE_TRIP,
    table_flap_axis,
    table_re_axis,
)
from hydrosandbox.project.document import from_document, to_document
from hydrosandbox.solver.drag_tables import strip_tables
from hydrosandbox.solver.layout import layout
from hydrosandbox.solver.table_jobs import (
    ENDS_KIND,
    KIND,
    RE_GRID_STEPS,
    TableJob,
    grid_re_range,
    job_document,
    job_from_document,
    keep_ends,
    keep_table,
    kept_ends,
    kept_sweeps,
    kept_table,
    kept_with_no_ends,
    re_grid,
    read_jobs,
    table_jobs,
    write_jobs,
)
from hydrosandbox.store import Store

DATA = Path(__file__).parents[1] / "data"
BOAT_TABLES = DATA / "tables" / "boat"
NACA0012 = hs.Airfoil.naca4("0012")
NACA4412 = hs.Airfoil.naca4("4412")


@pytest.fixture
def folder(tmp_path):
    """The folder of an empty store of the test."""
    return tmp_path / "store"


def _boat():
    craft = hs.reference_boat()
    # "none": a check of stages 2 and 3 in unbounded water (free-surface design D1).
    return craft, hs.Solve(dt_s=0.005, reference_speed_ms=6.0, speed_range_ms=(4.0, 10.0),
                           engine="reference", free_surface="none")


def _user():
    return user_boat(), hs.Solve(**USER_PLAN, free_surface="none")


CRAFTS = {
    "boat": (_boat, DATA / "tables" / "boat"),
    "user": (_user, DATA / "tables" / "user"),
    "minipoc": (typed_minipoc, DATA / "crafts" / "minipoc_typed" / "tables"),
    "kitefoil": (typed_kitefoil, DATA / "crafts" / "kitefoil_typed" / "tables"),
}


def _jobs(name):
    craft, solve = CRAFTS[name][0]()
    lay = layout(craft, hs.mesh_unchecked(craft, solve))
    return craft, solve, lay, table_jobs(craft, lay, solve)


GRID = (72, 82)


def _job(**changes):
    fields: dict[str, Any] = {"airfoil": NACA4412, "hinge_x_over_c": 0.75,
                              "flap_range_rad": (-0.35, 0.35), "re_range": grid_re_range(GRID),
                              "re_grid": GRID}
    return TableJob(**(fields | changes))


def _on_grid(grid):
    return {"re_range": grid_re_range(grid), "re_grid": grid}


def _fake_table(job):
    """The fake maker: the formula table of `table_fixture` on the axes that the maker gives
    for `job` (`TABLE_ALPHA_DEG`, `table_re_axis`, `table_flap_axis` or the one flap value 0),
    with the hinge, the transition settings and the airfoil (its name too) of the job and the
    tool text `TABLE_TOOL`."""
    flaps = (np.zeros(1) if job.flap_range_rad is None
             else table_flap_axis(job.flap_range_rad))
    return make_table(hinge=job.hinge_x_over_c, re=table_re_axis(*job.re_range),
                      airfoil=job.airfoil, alpha=TABLE_ALPHA_DEG, flaps=flaps, tool=TABLE_TOOL,
                      n_crit=job.n_crit, trip_x_over_c=job.trip_x_over_c,
                      hinge_tool=f"{HINGE_TOOL}, XFOIL Version 6.99",
                      lift_ends=np.broadcast_to(
                          [1.3, -1.6], (2, table_re_axis(*job.re_range).size + 1, 2)))


def _make_kept(craft, solve, store):
    """Make with the fake maker each table of `craft` and `solve` that `store` does not keep,
    and keep it. Give the jobs and the made tables, in the order of the jobs."""
    jobs = hs.tables_needed(craft, solve, store=store)
    tables = tuple(_fake_table(job) for job in jobs)
    for job, table in zip(jobs, tables, strict=True):
        keep_table(store, job, table)
    return jobs, tables


# The key.


def test_the_key_changes_with_each_input_and_not_with_the_parts():
    base = _job()
    others = [
        _job(airfoil=hs.Airfoil.naca4("4415")),
        _job(airfoil=dataclasses.replace(NACA4412, name="renamed")),  # same points: same key
        _job(hinge_x_over_c=0.7),
        _job(flap_range_rad=(-0.35, 0.30)),
        _job(hinge_x_over_c=None, flap_range_rad=None),
        _job(**_on_grid((72, 83))),
        _job(**_on_grid((71, 82))),
        _job(re_grid=None),  # the same floats, not on the grid: the key holds the floats
        _job(n_crit=7.0),
        _job(trip_x_over_c=0.1),
        _job(maker_version=TABLE_MAKER_VERSION + 1),
    ]
    keys = [job.key for job in others]
    assert keys[1] == base.key  # the key holds the points of the airfoil, not its name
    del keys[1]
    assert base.key not in keys and len(set(keys)) == len(keys)
    assert _job(parts=("a", "b")).key == base.key
    assert len(base.key) == 16 and base.section == hs.section_id(NACA4412)


def test_the_key_of_a_job_with_no_hinge_does_not_change():
    # Pinned from the tree before the hinge value (a table with no hinge keeps its key).
    grid = re_grid(1e5, 1e6)
    job = TableJob(NACA0012, None, None, grid_re_range(grid), re_grid=grid)
    assert job.key == "d74643ac10ff1212"
    assert job.hinge_version is None and "hinge_version" not in job_document(job)
    with pytest.raises(hs.InvalidDefinition, match="no hinge_version"):
        _job(hinge_x_over_c=None, flap_range_rad=None, hinge_version=1)


def test_the_key_of_a_job_with_a_hinge_has_the_hinge_version():
    grid = re_grid(1e5, 1e6)
    job = TableJob(NACA4412, 0.7, (-0.2, 0.2), grid_re_range(grid), re_grid=grid)
    assert job.hinge_version == HINGE_MAKER_VERSION == 1
    assert job.key == "3f909b4d3fbd2669"
    assert job.key != "9632f32fa8486df4"  # the key of the job before the hinge value
    assert _job(hinge_version=HINGE_MAKER_VERSION + 1).key != _job().key
    assert job_document(job)["hinge_version"] == 1
    assert job_from_document(job_document(job), "test") == job
    old = {k: v for k, v in job_document(job).items() if k != "hinge_version"}
    with pytest.raises(hs.InvalidDefinition, match="old form.*write the jobs file again"):
        job_from_document(old, "test")


def test_a_job_has_a_hinge_and_a_flap_range_or_neither():
    with pytest.raises(hs.InvalidDefinition, match="hinge and a flap range"):
        _job(flap_range_rad=None)
    with pytest.raises(hs.InvalidDefinition, match="hinge and a flap range"):
        _job(hinge_x_over_c=None)
    with pytest.raises(hs.InvalidDefinition, match="low < high"):
        _job(re_range=(2.0e5, 1.0e5), re_grid=None)
    # The grid lines must give the ends of the range.
    with pytest.raises(hs.InvalidDefinition, match="re_grid must be two integers"):
        _job(re_range=(1.0e5, 1.0e6))
    with pytest.raises(hs.InvalidDefinition, match="re_grid must be two integers"):
        _job(re_range=(2.0 ** 18, 2.0 ** 20.5), re_grid=(72.0, 82.0))


def test_the_reynolds_range_is_rounded_outward_on_the_grid_of_factor_two_to_the_quarter():
    # 4 log2(1e5) = 66.44: down to k = 66, 2 ** 16.5; 4 log2(1e6) = 79.73: up to k = 80, 2 ** 20.
    assert RE_GRID_STEPS == 4
    assert re_grid(1.0e5, 1.0e6) == (66, 80)
    assert grid_re_range((66, 80)) == (2.0 ** 16.5, 2.0 ** 20)
    assert grid_re_range((66, 80)) == pytest.approx((92681.900, 1048576.0))
    assert re_grid(1.0e5 * 1.01, 1.0e6 * 0.99) == (66, 80)  # inside the cells: no change
    # Each grid line from Re 1e3 to 1.3e8 (k 40 to 107; most are not whole powers of 2), and a
    # value a hair (relative 1e-9) above and below it. The hair moves 4 log2 by 5.8e-9, about
    # 4e5 times the error of log2 here (4 x one ulp of log2 = 1.4e-14 for log2 below 32). So
    # the rounding of the hair is stable, and a value on a line stays on it.
    hair = 1e-9
    for k in range(40, 108):
        line = 2.0 ** (k / 4)
        assert re_grid(line, line) == (k, k)  # a grid line stays
        assert re_grid(line * (1 + hair), line * (1 - hair)) == (k, k)  # inside: to the line
        assert re_grid(line * (1 - hair), line * (1 + hair)) == (k - 1, k + 1)  # outward


def test_a_small_change_of_a_speed_keeps_the_keys_and_a_change_across_a_grid_line_does_not():
    craft, solve, lay, jobs = _jobs("minipoc")
    nu = solve.viscosity_m2s
    low_ms, high_ms = solve.speed_range_ms
    # The raw high end of each job, before the rounding: 1.25 U_high c_max / nu.
    room = min(job.re_range[1] / (1.25 * high_ms * max(_chords(lay, job, craft)) / nu)
               for job in jobs)
    assert room > 1.0
    inside = table_jobs(craft, lay, solve.with_(speed_range_ms=(low_ms, high_ms * (1 + (room - 1)
                                                                                    / 2))))
    assert [job.key for job in inside] == [job.key for job in jobs]
    across = table_jobs(craft, lay, solve.with_(speed_range_ms=(low_ms, high_ms * room * 1.001)))
    assert [job.key for job in across] != [job.key for job in jobs]
    assert any(a.re_range[1] == pytest.approx(j.re_range[1] * 2.0 ** 0.25, rel=1e-14)
               for a, j in zip(across, jobs, strict=True))


def _chords(lay, job, craft):
    names = [part.name for part in craft.lifting_parts()]
    rows = np.isin(lay.strip_part, [names.index(name) for name in job.parts])
    return lay.strip_chord_m[rows]


def test_a_small_change_of_a_strip_chord_keeps_the_key_and_a_change_across_a_grid_line_does_not():
    # The NACA 4412 table of the reference boat: the front foil alone reads it.
    craft, solve, lay, jobs = _jobs("boat")
    foil = next(job for job in jobs if job.hinge_x_over_c is not None)
    chords = np.array(lay.strip_chord_m)
    names = [part.name for part in craft.lifting_parts()]
    rows = np.flatnonzero(lay.strip_part == names.index("front_foil"))
    widest = rows[np.argmax(chords[rows])]
    raw_high = 1.25 * solve.speed_range_ms[1] * chords[widest] / solve.viscosity_m2s
    room = foil.re_range[1] / raw_high
    assert room > 1.0

    def key_with(factor):
        changed = chords.copy()
        changed[widest] *= factor
        other = copy.copy(lay)  # a layout with one other strip chord
        object.__setattr__(other, "strip_chord_m", changed)
        made = table_jobs(craft, other, solve)
        return next(job for job in made if job.hinge_x_over_c is not None)

    assert key_with(1 + (room - 1) / 2).key == foil.key
    across = key_with(room * 1.001)
    assert across.key != foil.key
    assert across.re_range[1] == pytest.approx(foil.re_range[1] * 2.0 ** 0.25, rel=1e-14)


def test_the_maker_rules_are_pinned():
    assert TABLE_MAKER_VERSION == 1
    assert TABLE_ALPHA_DEG[0] == -16.0 and TABLE_ALPHA_DEG[-1] == 20.0
    assert TABLE_ALPHA_DEG.size == 73 and np.all(np.diff(TABLE_ALPHA_DEG) == 0.5)
    assert (TABLE_RE_RATIO, TABLE_FLAP_STEP_DEG, TABLE_N_CRIT, TABLE_TRIP, TABLE_MODEL) == (
        1.5, 5.0, 9.0, 0.05, "xlarge")
    # The free setting first, at xtr 1.0 (the literal of the maker before, review N5 of Task 6).
    assert SETTINGS == ("free", "tripped") and TABLE_FREE_XTR == 1.0
    # The maker and the two versions of pixi.lock (NeuralFoil 0.3.3, aerosandbox 4.2.10).
    assert TABLE_TOOL == "scripts/make_tables.py, neuralfoil 0.3.3 xlarge, aerosandbox 4.2.10"
    # The axes of the tables of today come again from their ends (the rules moved from the
    # maker of today into the package).
    for table in hs.read_section_tables(CRAFTS["minipoc"][1]):
        assert np.array_equal(table.alpha_deg, TABLE_ALPHA_DEG)
        if table.hinge_x_over_c is not None:
            ends = (float(table.flap_rad[0]), float(table.flap_rad[-1]))
            assert np.array_equal(table_flap_axis(ends), table.flap_rad)
        assert np.allclose(table_re_axis(float(table.re[0]), float(table.re[-1])), table.re,
                           rtol=1e-14, atol=0.0)


# hs.tables_needed: the jobs of a craft and a solve.


def test_tables_needed_of_the_reference_boat_and_of_the_frozen_minipoc(folder):
    boat, boat_solve = _boat()
    jobs = hs.tables_needed(boat, boat_solve, store=Store(folder))
    assert [(job.airfoil.name, job.hinge_x_over_c, job.parts) for job in jobs] == [
        ("NACA 0012", None, ("front_strut", "elevator", "rudder")),
        ("NACA 4412", 0.75, ("front_foil",)),
    ]
    assert jobs[1].flap_range_rad == (-0.35, 0.35) and jobs[0].flap_range_rad is None
    minipoc, solve = typed_minipoc()
    jobs = hs.tables_needed(minipoc, solve, store=Store(folder))
    assert sorted((job.airfoil.name, job.hinge_x_over_c, job.parts) for job in jobs) == [
        ("RudderSec", None, ("rudder_port", "rudder_stbd")),
        ("StrutSec", None, ("front_strut_port", "front_strut_stbd")),
        ("YAN_Minipoc_v6", 0.618, ("front_foil",)),
        ("minipoc_aft_elev_v3_root_top", None, ("elevator_port", "elevator_stbd")),
    ]
    for job in jobs:
        assert job.re_grid is not None and job.re_range == grid_re_range(job.re_grid)
        for end, k in zip(job.re_range, job.re_grid, strict=True):
            assert RE_GRID_STEPS * math.log2(end) == k  # on the grid


@pytest.mark.parametrize("name", list(CRAFTS))
def test_the_jobs_are_the_tables_that_the_lookup_of_today_reads(name):
    # The rule of the jobs takes, for each strip, the table that `_table_for` takes from the
    # tables of today (ruling F11): the same (section, hinge) pairs and the same flap ends.
    # boat 2, user 2, minipoc 4; the kitefoil reads 34 of its 40 tables (6 are read by no strip).
    craft, solve, lay, jobs = _jobs(name)
    tables = hs.read_section_tables(CRAFTS[name][1])
    made, _ = strip_tables(craft, lay, solve.with_(tables=tables))
    read = [tables[i] for i in np.unique(made.strip_table)]
    assert {(t.section, t.hinge_x_over_c) for t in read} == {
        (job.section, job.hinge_x_over_c) for job in jobs}
    assert len(jobs) == {"boat": 2, "user": 2, "minipoc": 4, "kitefoil": 34}[name]
    index = {(t.section, t.hinge_x_over_c): i for i, t in enumerate(tables)}
    step = 2.0 ** (1 / RE_GRID_STEPS)
    for job in jobs:
        number = index[(job.section, job.hinge_x_over_c)]
        table = tables[number]
        if job.flap_range_rad is not None:
            assert job.flap_range_rad == (float(table.flap_rad[0]), float(table.flap_rad[-1]))
        # The range is the range of the strips that read the table, with the margins, rounded
        # outward to the next grid line: 0.8 U_low c_min / nu and 1.25 U_high c_max / nu.
        chords = lay.strip_chord_m[np.any(made.strip_table == number, axis=1)]
        low = 0.8 * solve.speed_range_ms[0] * chords.min() / solve.viscosity_m2s
        high = 1.25 * solve.speed_range_ms[1] * chords.max() / solve.viscosity_m2s
        assert job.re_range[0] <= low < job.re_range[0] * step
        assert job.re_range[1] / step < high <= job.re_range[1]


# Two hinge places of one airfoil (M2 of the review of Task 6).


def _elevator_on_4412(flap=None):
    """The reference boat with the elevator on NACA 4412, the airfoil of the flapped front foil
    (hinge 0.75); with `flap`, the elevator has that flap."""
    base = hs.reference_boat()
    elevator = base.part("elevator", hs.Foil)
    sections = tuple(dataclasses.replace(s, airfoil=NACA4412) for s in elevator.sections)
    flaps = () if flap is None else (flap,)
    return with_parts(base, name="shared_section",
                      elevator=dataclasses.replace(elevator, sections=sections, flaps=flaps))


def test_two_flapped_parts_with_one_airfoil_and_two_hinge_places_are_refused(folder):
    craft = _elevator_on_4412(hs.Flap("elevator_flap", 0.6, limits_rad=(-0.2, 0.2)))
    _, solve = _boat()
    with pytest.raises(hs.InvalidDefinition) as error:
        hs.tables_needed(craft, solve, store=Store(folder))
    text = str(error.value)
    print("\n" + text)
    assert "two hinge places" in text and "one hinge place" in text
    assert "NACA 4412" in text and "0.75" in text and "0.6" in text
    assert "front_foil" in text and "elevator" in text
    with pytest.raises(hs.InvalidDefinition, match="two hinge places"):
        hs.build(craft, hs.mesh(craft, solve), solve.with_(tables="kept"), store=Store(folder))


def test_a_part_with_no_flap_on_the_airfoil_of_a_flapped_part_reads_its_hinged_table(folder):
    # Ruling F11: one table of NACA 4412 with the hinge of the front foil; the elevator (no flap)
    # reads it at flap angle 0.
    craft = _elevator_on_4412()
    _, solve = _boat()
    store = Store(folder)
    jobs, _ = _make_kept(craft, solve, store)
    assert [(job.airfoil.name, job.hinge_x_over_c, job.flap_range_rad, job.parts)
            for job in jobs] == [
        ("NACA 0012", None, None, ("front_strut", "rudder")),
        ("NACA 4412", 0.75, (-0.35, 0.35), ("front_foil", "elevator")),
    ]
    sim = hs.build(craft, hs.mesh(craft, solve), solve.with_(tables="kept"), store=store)
    tables = sim._strip_tables
    assert tables is not None and isinstance(sim.solve.tables, tuple)
    lay = sim.layout
    for job in jobs:
        number = next(i for i, t in enumerate(sim.solve.tables) if t.section == job.section)
        for name in job.parts:
            rows = lay.strip_part == lay.part_names.index(name)
            assert (tables.strip_table[rows] == number).all()


# The store kind and the solve with tables="kept".


def test_a_kept_solve_with_a_missing_table_is_refused_with_the_jobs_and_the_command(folder):
    craft, solve = _boat()
    mesh = hs.mesh(craft, solve)
    store = Store(folder)
    with pytest.raises(hs.MissingKeys) as error:
        hs.build(craft, mesh, solve.with_(tables="kept"), store=store)
    text = str(error.value)
    data = cast(dict[str, Any], error.value.data)
    assert "2 of the 2 tables" in text and str(folder) in text
    for job in hs.tables_needed(craft, solve, store=store):
        assert job.airfoil.name in text and job.key in text and str(job) in text
    path = Path(data["jobs_file"])
    assert path.parent == folder / "jobs" and path.is_file()
    assert data["command"] in text
    assert "-e tables make-tables" in data["command"] and str(path) in data["command"]
    # The boat has a flap, so one job has a hinge: the text names the programs of XFOIL.
    assert any(job.hinge_x_over_c is not None for job in hs.tables_needed(craft, solve, store=store))
    assert "also needs the programs `xfoil` and `cc`" in text
    got, jobs = read_jobs(path)
    assert got == folder and jobs == hs.tables_needed(craft, solve, store=store)
    # One table kept: the other is refused alone.
    keep_table(store, jobs[0], _fake_table(jobs[0]))
    with pytest.raises(hs.MissingKeys, match="1 of the 2 tables") as error:
        hs.build(craft, mesh, solve.with_(tables="kept"), store=store)
    assert jobs[1].key in str(error.value) and jobs[0].key not in str(error.value)


def test_a_kept_solve_needs_a_store_with_a_folder():
    craft, solve = _boat()
    mesh = hs.mesh(craft, solve)
    for store in (None, Store()):
        with pytest.raises(hs.InvalidDefinition, match="no store with a folder"):
            hs.build(craft, mesh, solve.with_(tables="kept"), store=store)
    with pytest.raises(hs.InvalidDefinition, match="store is str"):
        hs.build(craft, mesh, solve.with_(tables="kept"), store=cast(Any, "folder"))
    with pytest.raises(hs.InvalidDefinition, match="tables_needed: store is NoneType"):
        hs.tables_needed(craft, solve, store=cast(Any, None))


def test_a_kept_solve_refuses_a_store_that_keeps_the_tables_in_memory_only(tmp_path):
    # Review N1 of Task 6: the maker writes the tables to the folder, and a store that keeps
    # drag_table in memory only would not read them: each build would refuse again.
    craft, solve = _boat()
    store = Store(tmp_path, on_disk=("reference",))
    assert store.on_disk == frozenset({"reference"}) and KIND in Store(tmp_path).on_disk
    with pytest.raises(hs.InvalidDefinition, match="keeps the kinds .* in memory only"):
        hs.build(craft, hs.mesh(craft, solve), solve.with_(tables="kept"), store=store)
    assert not (tmp_path / "jobs").exists()


def test_a_relative_store_folder_is_made_absolute(tmp_path, monkeypatch):
    # M3: the jobs file and the command of a refusal name the same folder from any working
    # folder.
    root = tmp_path.resolve()
    monkeypatch.chdir(root)
    store = Store(Path("relative") / "store")
    assert store.folder == root / "relative" / "store"
    (root / "elsewhere").mkdir()
    monkeypatch.chdir(root / "elsewhere")
    craft, solve = _boat()
    with pytest.raises(hs.MissingKeys) as error:
        hs.build(craft, hs.mesh(craft, solve), solve.with_(tables="kept"), store=store)
    data = cast(dict[str, Any], error.value.data)
    path = Path(data["jobs_file"])
    assert path.parent == root / "relative" / "store" / "jobs" and path.is_file()
    assert read_jobs(path)[0] == root / "relative" / "store"
    assert Path(data["store"]) == root / "relative" / "store"
    assert shlex.split(data["command"])[-1] == str(path)
    assert not (root / "elsewhere" / "relative").exists()


def test_a_kept_table_is_read_and_gives_the_strip_drag_of_the_same_table_by_hand(folder):
    # The kept route and the route by hand with the same table objects: bit-equal strip drag.
    craft, solve = _boat()
    store = Store(folder)
    jobs, made = _make_kept(craft, solve, store)
    assert hs.tables_needed(craft, solve, store=store) == ()
    # The kept file is a table file: it reads by hand too, with the digest of the made
    # table with no `lift_ends` (they are kept on their own).
    for job, table in zip(jobs, made, strict=True):
        file = folder / KIND / f"{job.key}.npz"
        kept = kept_table(Store(folder), job)
        assert kept is not None and kept.digest == table.digest
        assert hs.SectionTable.read(file).digest == dataclasses.replace(
            table, lift_ends=None).digest
    mesh = hs.mesh(craft, solve)
    by_hand = hs.build(craft, mesh, solve.with_(tables=made))
    kept = hs.build(craft, mesh, solve.with_(tables="kept"), store=Store(folder))
    assert kept.solve.viscous_id == by_hand.solve.viscous_id and kept.id == by_hand.id
    case = hs.Captive(
        {hs.flight.surge: 6.0, hs.flight.sway: 0.3, hs.flight.heave: 0.4},
        {craft.thing("rake", hs.Joint).angle: 0.05, craft.thing("yaw", hs.Joint).angle: 0.04},
    )
    first, second = kept.captive(case), by_hand.captive(case)
    assert np.array_equal(first.total_wrench_body, second.total_wrench_body)
    for part in craft.lifting_parts():
        a, b = first.loads.of(part), second.loads.of(part)
        assert np.array_equal(a.strip_drag_n, b.strip_drag_n)
        assert np.array_equal(a.viscous_wrench_body, b.viscous_wrench_body)
        assert np.abs(a.strip_drag_n).max() > 0.0


def _renamed(craft, names):
    """`craft` with each airfoil of its lifting parts renamed (`names`: old name to new name);
    the points stay."""
    changed = {
        part.name: dataclasses.replace(part, sections=tuple(
            dataclasses.replace(s, airfoil=dataclasses.replace(s.airfoil, name=names[s.airfoil.name]))
            for s in part.sections))
        for part in craft.lifting_parts()
    }
    return with_parts(craft, name=f"{craft.name}_renamed", **changed)


def test_a_kept_table_takes_the_name_of_the_airfoil_of_the_craft(tmp_path):
    # I2: two crafts whose airfoils have the same points and two names share one kept file;
    # each gets the viscous id of the same tables given by hand under its own names, and a
    # warm and a cold store give the same id.
    first, solve = _boat()
    second = _renamed(first, {"NACA 0012": "symmetric b", "NACA 4412": "cambered b"})
    warm = Store(tmp_path / "warm")
    jobs_first, _ = _make_kept(first, solve, warm)  # the first craft makes the tables
    assert hs.tables_needed(second, solve, store=warm) == ()  # the second shares the kept files
    ids = {}
    for craft in (first, second):
        mesh = hs.mesh(craft, solve)
        jobs = table_jobs(craft, layout(craft, mesh), solve)
        assert [job.key for job in jobs] == [job.key for job in jobs_first]
        kept = hs.build(craft, mesh, solve.with_(tables="kept"), store=warm)
        assert isinstance(kept.solve.tables, tuple)
        assert [t.name for t in kept.solve.tables] == [job.airfoil.name for job in jobs]
        by_hand = hs.build(craft, mesh, solve.with_(tables=tuple(_fake_table(j) for j in jobs)))
        assert kept.solve.viscous_id == by_hand.solve.viscous_id and kept.id == by_hand.id
        ids[craft.name] = kept.solve.viscous_id
    assert ids[first.name] != ids[second.name]  # the names are in the digests
    # The file keeps the name of the craft that made it first.
    file_table = kept_table(warm, jobs_first[1])
    assert file_table is not None and file_table.name == "NACA 4412"
    # A cold store: the second craft makes the tables itself.
    cold = Store(tmp_path / "cold")
    _make_kept(second, solve, cold)
    mesh = hs.mesh(second, solve)
    assert hs.build(second, mesh, solve.with_(tables="kept"), store=cold).solve.viscous_id == (
        ids[second.name])


def _kept_boat(folder):
    """A store in `folder` with the fake tables of the boat; its jobs (NACA 0012 with no hinge,
    NACA 4412 with the hinge 0.75)."""
    craft, solve = _boat()
    jobs, _ = _make_kept(craft, solve, Store(folder))
    return jobs


def test_a_kept_file_whose_content_does_not_match_its_key_is_refused(tmp_path):
    craft, solve = _boat()
    # The table of NACA 0012 under the key of the NACA 4412 job.
    folder = tmp_path / "section"
    unhinged, hinged = _kept_boat(folder)
    shutil.copy(folder / KIND / f"{unhinged.key}.npz", folder / KIND / f"{hinged.key}.npz")
    with pytest.raises(hs.InvalidDefinition, match="does not match its key") as error:
        kept_table(Store(folder), hinged)
    assert "the section is" in str(error.value)
    with pytest.raises(hs.InvalidDefinition, match="does not match its key"):
        hs.tables_needed(craft, solve, store=Store(folder))
    with pytest.raises(hs.InvalidDefinition, match="does not match its key"):
        hs.build(craft, hs.mesh(craft, solve), solve.with_(tables="kept"), store=Store(folder))
    # The two files of another key: the record is of that key.
    for suffix in (".npz", ".json"):
        shutil.copy(folder / KIND / f"{unhinged.key}{suffix}", folder / KIND / f"{hinged.key}{suffix}")
    with pytest.raises(hs.InvalidDefinition, match="the record is of the key"):
        kept_table(Store(folder), hinged)
    # A record whose key is not made from its fields.
    record = json.loads((folder / KIND / f"{unhinged.key}.json").read_text())
    record["re_grid"][1] += 1  # another grid line and its range: the key is not of them
    record["re_range"] = list(grid_re_range(tuple(record["re_grid"])))
    (folder / KIND / f"{unhinged.key}.json").write_text(json.dumps(record))
    with pytest.raises(hs.InvalidDefinition, match="are not those of its fields"):
        kept_table(Store(folder), unhinged)
    # I1: the table of the same airfoil made on another Reynolds range, under the key.
    folder = tmp_path / "reynolds"
    _, hinged = _kept_boat(folder)
    assert hinged.re_grid is not None
    wider = dataclasses.replace(hinged, **_on_grid((hinged.re_grid[0] - 1, hinged.re_grid[1])))
    other = Store(tmp_path / "other")
    keep_table(other, wider, _fake_table(wider))
    shutil.copy(tmp_path / "other" / KIND / f"{wider.key}.npz", folder / KIND / f"{hinged.key}.npz")
    with pytest.raises(hs.InvalidDefinition, match="does not match its key") as error:
        kept_table(Store(folder), hinged)
    print("\n" + str(error.value))
    assert "the Reynolds axis re" in str(error.value)


def _nudged(axis, at):
    """`axis` with the value `at` moved up by one ulp."""
    out = np.array(axis)
    out[at] = np.nextafter(out[at], np.inf)
    return out


@pytest.mark.parametrize(("change", "words"), [
    (lambda t: dataclasses.replace(t, section=hs.section_id(NACA0012)), "the section is"),
    (lambda t: dataclasses.replace(t, hinge_x_over_c=0.75 + 1e-12), "the hinge is"),
    (lambda t: dataclasses.replace(t, n_crit=7.0), "n_crit 7"),
    (lambda t: dataclasses.replace(t, trip_x_over_c=0.1), "trip 0.1"),
    (lambda t: dataclasses.replace(t, tool="neuralfoil 0.3.3 xlarge"), "the tool is"),
    (lambda t: dataclasses.replace(t, hinge_tool="other"), "the hinge tool is"),
    (lambda t: dataclasses.replace(t, alpha_deg=t.alpha_deg + 0.25), "the incidence axis"),
    (lambda t: dataclasses.replace(t, re=_nudged(t.re, 1)), "the Reynolds axis re: value 1"),
    (lambda t: dataclasses.replace(
        t, re=t.re[:-1], lift_ends=None,
        **{k: getattr(t, k)[:, :, :-1] for k in ("cl", "cd", "cm", "confidence")},
        **{k: getattr(t, k)[:, :-1] for k in ("ch", "ch_cl")}),
     "the Reynolds axis re: "),
    (lambda t: dataclasses.replace(t, flap_rad=_nudged(t.flap_rad, 2)), "the flap axis flap_rad"),
])
def test_keep_table_compares_the_whole_table_with_its_job(folder, change, words):
    # Ruling X9: each input of the content is compared, exactly; the message names it.
    job = _job(parts=("front_foil",))
    table = _fake_table(job)
    store = Store(folder)
    with pytest.raises(hs.InvalidDefinition, match="drag table of NACA 4412") as error:
        keep_table(store, job, change(table))
    assert words in str(error.value)
    assert store.get(KIND, job.key) is None
    # The name is not compared (it is not in the key); the table of the job is kept.
    keep_table(store, job, dataclasses.replace(table, name="other name"))
    assert kept_table(Store(folder), job) is not None


def test_a_table_kept_before_the_lift_at_9_million_is_missing_and_is_not_made_again(folder):
    craft, solve = _boat()
    store = Store(folder)
    jobs, made = _make_kept(craft, solve, store)
    for path in (folder / ENDS_KIND).iterdir():
        path.unlink()
    store = Store(folder)
    assert hs.tables_needed(craft, solve, store=store) == jobs
    for job, table in zip(jobs, made, strict=True):
        sweeps = kept_sweeps(store, job)
        assert kept_table(store, job) is None and sweeps is not None
        assert sweeps.lift_ends is None
        assert sweeps.digest == dataclasses.replace(table, lift_ends=None).digest
    with pytest.raises(hs.MissingKeys, match="2 of them are kept") as error:
        hs.build(craft, hs.mesh(craft, solve), solve.with_(tables="kept"), store=store)
    assert "xfoil" not in str(error.value)  # the hinge value is kept
    # The maker asks for all of them in one run, for each craft of the store; a file that is not a
    # table of its key is passed over.
    (folder / KIND / ("0" * 16 + ".json")).write_text("{}", encoding="utf-8")
    assert {job.key for job in kept_with_no_ends(store)} == {job.key for job in jobs}
    for job, table in zip(jobs, made, strict=True):
        assert table.lift_ends is not None
        keep_ends(store, job, table.lift_ends)
    assert kept_with_no_ends(store) == ()
    assert hs.tables_needed(craft, solve, store=Store(folder)) == ()


def test_the_highest_lift_is_kept_for_each_table(folder):
    """One row for each Reynolds node, then that of 9 million; it is in the digest of the table."""
    first, second = _job(), _job(**_on_grid((60, 70)))
    table = _fake_table(first)
    store = Store(folder)
    keep_table(store, first, table)
    assert np.array_equal(kept_ends(store, first), table.lift_ends)
    assert kept_ends(store, second) is None
    assert kept_ends(store, _job(airfoil=NACA0012)) is None
    other = dataclasses.replace(table, lift_ends=table.lift_ends + 0.1)
    assert len({table.digest, other.digest, dataclasses.replace(table, lift_ends=None).digest}) == 3
    for value in (-2.0, np.nan):
        bad = np.array(table.lift_ends)
        bad[0, 1, 0] = value
        with pytest.raises(hs.InvalidDefinition, match="highest, then the lowest"):
            dataclasses.replace(table, lift_ends=bad)


def test_a_table_with_no_hinge_must_have_the_one_flap_value_0(folder):
    job = _job(hinge_x_over_c=None, flap_range_rad=None)
    table = _fake_table(job)
    with pytest.raises(hs.InvalidDefinition, match="the flap axis flap_rad: value 0 is 0.1"):
        keep_table(Store(folder), job, dataclasses.replace(table, flap_rad=np.array([0.1])))


def test_a_table_of_today_is_not_the_table_of_a_rounded_key(folder):
    # The boat table of today: the tool text of stage 2 and a narrower Reynolds range (the raw
    # range of the maker of today) than the rounded range of the key.
    craft, solve = _boat()
    hinged = hs.tables_needed(craft, solve, store=Store(folder))[1]
    today = next(t for t in hs.read_section_tables(BOAT_TABLES) if t.hinge_x_over_c == 0.75)
    with pytest.raises(hs.InvalidDefinition, match="the tool is"):
        keep_table(Store(folder), hinged, today)
    with pytest.raises(hs.InvalidDefinition, match="the Reynolds axis re"):
        keep_table(Store(folder), hinged, dataclasses.replace(today, tool=TABLE_TOOL))


def test_keep_table_refuses_a_table_of_another_job(folder):
    _, hinged = _kept_boat(folder)
    other = dataclasses.replace(hinged, hinge_x_over_c=0.7)
    table = kept_table(Store(folder), hinged)
    assert table is not None
    with pytest.raises(hs.InvalidDefinition, match="the hinge is 0.75"):
        keep_table(Store(folder), other, table)


def test_a_job_file_reads_back_and_a_changed_job_is_refused(tmp_path, monkeypatch):
    jobs = (_job(parts=("front_foil",)), _job(hinge_x_over_c=None, flap_range_rad=None),
            _job(re_grid=None))
    path = write_jobs(jobs, tmp_path)
    assert read_jobs(path) == (tmp_path, jobs)
    # A relative folder is written in full (review N6 of Task 6): the maker runs elsewhere.
    monkeypatch.chdir(tmp_path)
    relative = write_jobs(jobs, Path("rel"))
    assert relative == tmp_path / "rel" / relative.relative_to(tmp_path / "rel")
    assert read_jobs(relative) == (tmp_path / "rel", jobs)
    for job in jobs:
        assert job_from_document(job_document(job), "here") == job
    doc = json.loads(path.read_text())
    doc["jobs"][0]["hinge_x_over_c"] = 0.7
    path.write_text(json.dumps(doc))
    with pytest.raises(hs.InvalidDefinition, match="are not those of its fields"):
        read_jobs(path)


def test_the_viscous_id_holds_the_stall_rule_only_with_the_coupled_lift(monkeypatch):
    """`lift="coupled"` reads the lift and the drag of each table by the rules of `section_stall`.
    Part A does not, so a new version of the rules leaves its ids."""
    _, solve = _boat()
    ours, other = (tuple(dataclasses.replace(table, tool=tool)
                         for table in hs.read_section_tables(BOAT_TABLES))
                   for tool in (TABLE_TOOL, "a wind tunnel"))
    solves = {(lift, name): solve.with_(tables=tables, lift=lift)
              for lift in ("coupled", "factors")
              for name, tables in (("kept", "kept"), ("ours", ours), ("other", other))}
    before = {key: one.viscous_id for key, one in solves.items()}
    monkeypatch.setattr(importlib.import_module("hydrosandbox.mesh.solve"), "STALL_RULE_VERSION", 99)
    after = {key: one.with_().viscous_id for key, one in solves.items()}
    assert {key for key in solves if before[key] != after[key]} == {
        ("coupled", "kept"), ("coupled", "ours"), ("coupled", "other")}


def test_a_kept_solve_has_its_own_viscous_id_and_its_document_reads_back():
    _, solve = _boat()
    kept = solve.with_(tables="kept")
    hand = solve.with_(tables=hs.read_section_tables(BOAT_TABLES))
    assert len({solve.viscous_id, kept.viscous_id, hand.viscous_id}) == 3
    assert kept.mesh_id == solve.mesh_id and kept.flow_id == solve.flow_id
    assert to_document(kept)["tables"] == "kept"
    again = from_document(to_document(kept))
    assert isinstance(again, hs.Solve) and again.tables == "kept"
    assert again.viscous_id == kept.viscous_id
    assert "tables: kept" in str(kept)
    with pytest.raises(hs.InvalidDefinition, match='"kept" or None'):
        solve.with_(tables="made")


def test_strip_tables_refuses_a_solve_that_is_not_resolved():
    craft, solve, lay, _ = _jobs("boat")
    with pytest.raises(hs.InvalidDefinition, match="tables='kept'"):
        strip_tables(craft, lay, solve.with_(tables="kept"))
