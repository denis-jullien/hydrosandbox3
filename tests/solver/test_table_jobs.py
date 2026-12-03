"""The drag tables as a kept step (design 6.5; ruling W8 of the stage 3 plan): the key of a table,
`hs.tables_needed`, the store kind `drag_table`, and a solve with `tables="kept"`. No test here
makes a table: NeuralFoil is in the pixi environment `tables` only (`test_make_tables.py`)."""

import copy
import dataclasses
import json
import math
import shutil
from pathlib import Path
from typing import Any, cast

import numpy as np
import pytest
from built_crafts import typed_kitefoil, typed_minipoc
from helpers import USER_PLAN, user_boat

import hydrosandbox as hs
from hydrosandbox.definition.section_table import (
    TABLE_ALPHA_DEG,
    TABLE_FLAP_STEP_DEG,
    TABLE_MAKER_VERSION,
    TABLE_MODEL,
    TABLE_N_CRIT,
    TABLE_RE_RATIO,
    TABLE_TRIP,
    table_flap_axis,
    table_re_axis,
)
from hydrosandbox.project.document import from_document, to_document
from hydrosandbox.solver.drag_tables import strip_tables
from hydrosandbox.solver.layout import layout
from hydrosandbox.solver.table_jobs import (
    KIND,
    RE_GRID_STEPS,
    TableJob,
    job_document,
    job_from_document,
    keep_table,
    kept_table,
    re_grid_range,
    read_jobs,
    table_jobs,
    write_jobs,
)
from hydrosandbox.store import FOLDER_VARIABLE, Store, default_folder

DATA = Path(__file__).parents[1] / "data"
BOAT_TABLES = DATA / "tables" / "boat"
NACA0012 = hs.Airfoil.naca4("0012")
NACA4412 = hs.Airfoil.naca4("4412")


@pytest.fixture(autouse=True)
def store(tmp_path, monkeypatch):
    """Each test has an empty store folder of its own (never the store of the user)."""
    folder = tmp_path / "store"
    monkeypatch.setenv(FOLDER_VARIABLE, str(folder))
    return folder


def _boat():
    craft = hs.reference_boat()
    return craft, hs.Solve(dt_s=0.005, reference_speed_ms=6.0, speed_range_ms=(4.0, 10.0),
                           engine="reference")


def _user():
    return user_boat(), hs.Solve(**USER_PLAN)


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


def _job(**changes):
    fields: dict[str, Any] = {"airfoil": NACA4412, "hinge_x_over_c": 0.75,
                              "flap_range_rad": (-0.35, 0.35), "re_range": (2.0 ** 18, 2.0 ** 20.5)}
    return TableJob(**(fields | changes))


# The key.


def test_the_key_changes_with_each_input_and_not_with_the_parts():
    base = _job()
    others = [
        _job(airfoil=hs.Airfoil.naca4("4415")),
        _job(airfoil=dataclasses.replace(NACA4412, name="renamed")),  # same points: same key
        _job(hinge_x_over_c=0.7),
        _job(flap_range_rad=(-0.35, 0.30)),
        _job(hinge_x_over_c=None, flap_range_rad=None),
        _job(re_range=(2.0 ** 18, 2.0 ** 20.75)),
        _job(re_range=(2.0 ** 17.75, 2.0 ** 20.5)),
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


def test_a_job_has_a_hinge_and_a_flap_range_or_neither():
    with pytest.raises(hs.InvalidDefinition, match="hinge and a flap range"):
        _job(flap_range_rad=None)
    with pytest.raises(hs.InvalidDefinition, match="hinge and a flap range"):
        _job(hinge_x_over_c=None)
    with pytest.raises(hs.InvalidDefinition, match="low < high"):
        _job(re_range=(2.0e5, 1.0e5))


def test_the_reynolds_range_is_rounded_outward_on_the_grid_of_factor_two_to_the_quarter():
    # 4 log2(1e5) = 66.44: down to k = 66, 2 ** 16.5; 4 log2(1e6) = 79.73: up to k = 80, 2 ** 20.
    assert RE_GRID_STEPS == 4
    assert re_grid_range(1.0e5, 1.0e6) == (2.0 ** 16.5, 2.0 ** 20)
    assert re_grid_range(1.0e5, 1.0e6) == pytest.approx((92681.900, 1048576.0))
    assert re_grid_range(2.0 ** 16, 2.0 ** 20) == (2.0 ** 16, 2.0 ** 20)  # a grid line stays
    low, high = re_grid_range(1.0e5 * 1.01, 1.0e6 * 0.99)
    assert (low, high) == (2.0 ** 16.5, 2.0 ** 20)  # inside the cells: no change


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


def test_tables_needed_of_the_reference_boat_and_of_the_frozen_minipoc():
    boat, boat_solve = _boat()
    jobs = hs.tables_needed(boat, boat_solve)
    assert [(job.airfoil.name, job.hinge_x_over_c, job.parts) for job in jobs] == [
        ("NACA 0012", None, ("front_strut", "elevator", "rudder")),
        ("NACA 4412", 0.75, ("front_foil",)),
    ]
    assert jobs[1].flap_range_rad == (-0.35, 0.35) and jobs[0].flap_range_rad is None
    minipoc, solve = typed_minipoc()
    jobs = hs.tables_needed(minipoc, solve)
    assert sorted((job.airfoil.name, job.hinge_x_over_c, job.parts) for job in jobs) == [
        ("RudderSec", None, ("rudder_port", "rudder_stbd")),
        ("StrutSec", None, ("front_strut_port", "front_strut_stbd")),
        ("YAN_Minipoc_v6", 0.618, ("front_foil",)),
        ("minipoc_aft_elev_v3_root_top", None, ("elevator_port", "elevator_stbd")),
    ]
    for job in jobs:
        low, high = job.re_range
        for end in (low, high):
            k = RE_GRID_STEPS * math.log2(end)
            assert k == round(k)  # on the grid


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


# The store kind and the solve with tables="kept".


def _kept_boat_tables(folder):
    """Keep the boat tables of today in the store `folder` under the keys of the jobs."""
    craft, solve = _boat()
    by_pair = {(t.section, t.hinge_x_over_c): t for t in hs.read_section_tables(BOAT_TABLES)}
    store = Store(folder)
    jobs = hs.tables_needed(craft, solve)
    for job in jobs:
        keep_table(store, job, by_pair[(job.section, job.hinge_x_over_c)])
    return jobs


def test_a_kept_solve_with_a_missing_table_is_refused_with_the_jobs_and_the_command(store):
    craft, solve = _boat()
    mesh = hs.mesh(craft, solve)
    with pytest.raises(hs.MissingKeys) as error:
        hs.build(craft, mesh, solve.with_(tables="kept"))
    text = str(error.value)
    data = cast(dict[str, Any], error.value.data)
    assert "2 of the 2 tables" in text and str(store) in text
    for job in hs.tables_needed(craft, solve):
        assert job.airfoil.name in text and job.key in text and str(job) in text
    path = Path(data["jobs_file"])
    assert path.parent == store / "jobs" and path.is_file()
    assert data["command"] in text
    assert "-e tables make-tables" in data["command"] and str(path) in data["command"]
    folder, jobs = read_jobs(path)
    assert folder == store and jobs == hs.tables_needed(craft, solve)
    # One table kept: the other is refused alone.
    keep_table(Store(store), jobs[0], next(t for t in hs.read_section_tables(BOAT_TABLES)
                                           if t.section == jobs[0].section))
    with pytest.raises(hs.MissingKeys, match="1 of the 2 tables") as error:
        hs.build(craft, mesh, solve.with_(tables="kept"))
    assert jobs[1].key in str(error.value) and jobs[0].key not in str(error.value)


def test_a_kept_table_is_read_and_gives_the_strip_drag_of_the_same_table_by_hand(store):
    craft, solve = _boat()
    jobs = _kept_boat_tables(store)
    assert hs.tables_needed(craft, solve) == ()
    # The kept file is a table file of today: it reads by hand too.
    for job in jobs:
        file = store / KIND / f"{job.key}.npz"
        kept = kept_table(Store(store), job)
        assert kept is not None and hs.SectionTable.read(file).digest == kept.digest
    mesh = hs.mesh(craft, solve)
    by_hand = hs.build(craft, mesh, solve.with_(tables=hs.read_section_tables(BOAT_TABLES)))
    kept = hs.build(craft, mesh, solve.with_(tables="kept"))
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


def test_a_kept_file_whose_content_does_not_match_its_key_is_refused(store):
    craft, solve = _boat()
    jobs = _kept_boat_tables(store)
    unhinged, hinged = jobs
    # The table of NACA 0012 under the key of the NACA 4412 job.
    shutil.copy(store / KIND / f"{unhinged.key}.npz", store / KIND / f"{hinged.key}.npz")
    with pytest.raises(hs.InvalidDefinition, match="does not match its key") as error:
        kept_table(Store(store), hinged)
    assert "the section is" in str(error.value)
    with pytest.raises(hs.InvalidDefinition, match="does not match its key"):
        hs.tables_needed(craft, solve)
    # The two files of another key: the record is of that key.
    for suffix in (".npz", ".json"):
        shutil.copy(store / KIND / f"{unhinged.key}{suffix}", store / KIND / f"{hinged.key}{suffix}")
    with pytest.raises(hs.InvalidDefinition, match="the record is of the key"):
        kept_table(Store(store), hinged)
    # A record whose key is not made from its fields.
    record = json.loads((store / KIND / f"{unhinged.key}.json").read_text())
    record["re_range"][1] *= 2.0
    (store / KIND / f"{unhinged.key}.json").write_text(json.dumps(record))
    with pytest.raises(hs.InvalidDefinition, match="are not those of its fields"):
        kept_table(Store(store), unhinged)


def test_keep_table_refuses_a_table_of_another_job(store):
    _, hinged = _kept_boat_tables(store)
    other = dataclasses.replace(hinged, hinge_x_over_c=0.7)
    table = kept_table(Store(store), hinged)
    assert table is not None
    with pytest.raises(hs.InvalidDefinition, match="the hinge is 0.75"):
        keep_table(Store(store), other, table)


def test_a_job_file_reads_back_and_a_changed_job_is_refused(tmp_path):
    jobs = (_job(parts=("front_foil",)), _job(hinge_x_over_c=None, flap_range_rad=None))
    path = write_jobs(jobs, tmp_path)
    assert read_jobs(path) == (tmp_path, jobs)
    assert job_from_document(job_document(jobs[0]), "here") == jobs[0]
    doc = json.loads(path.read_text())
    doc["jobs"][0]["hinge_x_over_c"] = 0.7
    path.write_text(json.dumps(doc))
    with pytest.raises(hs.InvalidDefinition, match="are not those of its fields"):
        read_jobs(path)


def test_the_store_folder_is_the_variable_or_the_cache(monkeypatch, tmp_path):
    monkeypatch.setenv(FOLDER_VARIABLE, str(tmp_path / "given"))
    assert default_folder() == tmp_path / "given"
    monkeypatch.delenv(FOLDER_VARIABLE)
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache"))
    assert default_folder() == tmp_path / "cache" / "hydrosandbox"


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
