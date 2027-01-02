"""`hs.status`: the kept results of a craft, each current or out of date with the ids that
changed (design 6.7; stage 4 of the craft in Python, Task 8).

Most tests make the entries of the store by hand (`Store.put`, `Store.hold`) with the ids of now
or with one id changed, on the craft S of `tests/k0.py` and its solve on the reference engine (no
GPU, no solve). The ids of now are made here from their sources (`craft.ids`, the ids of the
solve, `ENGINES`, `platform_of`, `hs.code_id`), not by the module under test. One GPU test makes
real results (a mesh, a trim and a prescribed case of S on Warp) and proves that the makers write
the ids that `hs.status` compares.
"""

import json
from collections.abc import Iterator, Mapping
from pathlib import Path

import numpy as np
import pytest
from k0 import STEPS, Subject, boat_trim, small_craft, small_edits, small_solve
from table_fixture import make_table

import hydrosandbox as hs
import hydrosandbox._version
import hydrosandbox.store
from hydrosandbox.definition.section_table import (
    HINGE_TOOL,
    TABLE_ALPHA_DEG,
    TABLE_TOOL,
    table_flap_axis,
    table_re_axis,
)
from hydrosandbox.errors import NoDevice
from hydrosandbox.mesh.mesh import MESH_IDS
from hydrosandbox.mesh.solve import ENGINES
from hydrosandbox.project import status as status_module
from hydrosandbox.sim.engines import ReferenceEngine, WarpEngine, platform_of
from hydrosandbox.sim.kept import CASE_KIND, LINEAR_KIND, TRIM_KIND, trim_key
from hydrosandbox.sim.simulator import RESULT_IDS, TRIM_IDS, Simulator
from hydrosandbox.solver import table_jobs
from hydrosandbox.solver.table_jobs import jobs_path, keep_table, make_command
from hydrosandbox.store import Store, key_of
from tests.baseline import adapter, record

TRIM_LABEL = "straight: speed=6, flap_port_cmd=0"
LINEAR_LABEL = f"linear model of {TRIM_LABEL}"
CASE_LABEL = "prescribed 0.02 s, case 0123abcd"
CASE_ID = "0123abcd0123abcd"
LABELS = {"mesh": "mesh", TRIM_KIND: TRIM_LABEL, LINEAR_KIND: LINEAR_LABEL,
          CASE_KIND: CASE_LABEL}
KINDS = ("mesh", TRIM_KIND, LINEAR_KIND, CASE_KIND)


# Helpers.


@pytest.fixture
def clock(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """The time of each entry: one second after the time of the entry before."""
    seconds = iter(range(60))
    monkeypatch.setattr(hydrosandbox.store, "_now",
                        lambda: f"2026-12-04T10:00:{next(seconds):02d}Z")
    yield


@pytest.fixture
def base(tmp_path: Path) -> Subject:
    """S and its solve on the reference engine (section tables given by hand)."""
    return Subject(small_craft(tmp_path), small_solve("reference"))


def ids_now(subject: Subject, device: str | None = None) -> dict[str, str]:
    """The ids that a maker of today gives to `subject`, made from their sources."""
    craft, solve = subject
    ids = craft.ids
    return {"shape": ids.shape, "mechanism": ids.mechanism, "mass": ids.mass,
            "propulsion": ids.propulsion, "mesh": solve.mesh_id, "flow": solve.flow_id,
            "viscous": solve.viscous_id, "engine": ENGINES[solve.engine],
            "platform": platform_of(solve.engine, device), "code": hs.code_id()}


def made_by(kind: str, ids: Mapping[str, str]) -> dict[str, str]:
    """The `made_by` of a result of `kind` with the ids `ids` (the names of the makers)."""
    if kind == "mesh":
        return {name: ids[name] for name in ("shape", "mesh", "code")}
    if kind == CASE_KIND:
        return {**{name: ids[name] for name in RESULT_IDS if name != "case"}, "case": CASE_ID}
    return {name: ids[name] for name in TRIM_IDS}


def keep(store: Store, kind: str, ids: Mapping[str, str], *, craft: str = "small",
         label: str | None = None, extra: str = "") -> str:
    """Keep an empty result of `kind` with its entry by hand; give its key."""
    by = made_by(kind, ids)
    label = LABELS[kind] if label is None else label
    key = key_of(kind, by, label, craft, extra)
    if kind == "mesh":
        store.hold(kind, key, object(), craft=craft, label=label, made_by=by)
    else:
        store.put(kind, key, {}, {}, craft=craft, label=label, made_by=by)
    return key


def keep_all(store: Store, ids: Mapping[str, str], craft: str = "small") -> dict[str, str]:
    """One result of each kind with the ids `ids`; their keys by kind."""
    return {kind: keep(store, kind, ids, craft=craft) for kind in KINDS}


def edit(base: Subject, name: str) -> Subject:
    """`base` with the edit `name` of the list of S (`k0.small_edits`)."""
    return next(each for each in small_edits(base) if each.name.startswith(name)).edited(base)


def by_kind(state: hs.Status) -> dict[str, hs.StatusLine]:
    lines = {line.kind: line for line in state.lines}
    assert len(lines) == len(state.lines)
    return lines


# The state of each line.


def test_each_kept_result_with_the_ids_of_now_is_current(base, tmp_path, clock):
    store = Store(tmp_path / "kept")
    keys = keep_all(store, ids_now(base))
    state = hs.status(*base, store=store)
    assert isinstance(state, hs.Status) and state.craft == "small"
    assert state.store == str(tmp_path / "kept") and state.tables_missing == ()
    assert state.code == hs.code_id()
    assert state.lines == (
        hs.StatusLine("mesh", "mesh", keys["mesh"], "current", (), 0, "2026-12-04T10:00:00Z"),
        hs.StatusLine(TRIM_KIND, TRIM_LABEL, keys[TRIM_KIND], "current", (), 0,
                      "2026-12-04T10:00:01Z"),
        hs.StatusLine(LINEAR_KIND, LINEAR_LABEL, keys[LINEAR_KIND], "current", (), 0,
                      "2026-12-04T10:00:02Z"),
        hs.StatusLine(CASE_KIND, CASE_LABEL, keys[CASE_KIND], "current", (), 0,
                      "2026-12-04T10:00:03Z"))


@pytest.mark.parametrize(("name", "mesh", "others"), [
    ("body mass", (), ("mass",)),
    ("front foil twist", ("shape",), ("shape",)),
    ("dt_s", ("solve mesh",), ("solve mesh", "solve flow")),
    ("time constant", (), ()),
    ("radar place", (), ()),
    ("travel of rake", (), ("mechanism",)),
    ("propeller diameter", (), ("propulsion",)),
    ("density_kgm3", (), ("solve flow",)),
    ("viscosity_m2s", (), ("solve viscous",)),
])
def test_an_edit_names_the_ids_that_changed(base, tmp_path, clock, name, mesh, others):
    store = Store(tmp_path / "kept")
    keep_all(store, ids_now(base))
    lines = by_kind(hs.status(*edit(base, name), store=store))
    assert lines["mesh"].changed == mesh
    assert lines["mesh"].state == ("out of date" if mesh else "current")
    for kind in (TRIM_KIND, LINEAR_KIND, CASE_KIND):
        assert lines[kind].changed == others, kind
        assert lines[kind].state == ("out of date" if others else "current"), kind


def test_a_new_code_id_puts_each_line_out_of_date_with_code(base, tmp_path, clock, monkeypatch):
    store = Store(tmp_path / "kept")
    keep_all(store, ids_now(base))
    monkeypatch.setattr(hydrosandbox._version, "_CODE_ID", "0123456789abcdef")
    state = hs.status(*base, store=store)
    assert [line.changed for line in state.lines] == [("code",)] * 4
    assert state.code == "0123456789abcdef"


def test_another_platform_puts_the_solver_results_out_of_date(base, tmp_path, clock):
    store = Store(tmp_path / "kept")
    keep_all(store, {**ids_now(base), "platform": "NVIDIA another GPU, driver 1, Warp 1.0"})
    lines = by_kind(hs.status(*base, store=store))
    assert lines["mesh"].state == "current"
    for kind in (TRIM_KIND, LINEAR_KIND, CASE_KIND):
        assert (lines[kind].state, lines[kind].changed) == ("out of date", ("platform",))


def test_another_engine_names_the_engine_the_flow_and_the_platform(base, tmp_path, clock):
    store = Store(tmp_path / "kept")
    warp = base.solve.with_(engine="warp")
    keep_all(store, {**ids_now(base), "flow": warp.flow_id, "engine": ENGINES["warp"],
                     "platform": "NVIDIA a GPU, driver 1, Warp 1.0"})
    lines = by_kind(hs.status(*base, store=store))
    assert lines[TRIM_KIND].changed == ("solve flow", "engine", "platform")


def test_an_id_that_is_missing_or_extra_is_a_change(base, tmp_path, clock):
    store = Store(tmp_path / "kept")
    ids = ids_now(base)
    no_platform = {name: value for name, value in made_by(TRIM_KIND, ids).items()
                   if name != "platform"}
    store.put(TRIM_KIND, "a" * 16, {}, {}, craft="small", label="one", made_by=no_platform)
    store.put(TRIM_KIND, "b" * 16, {}, {}, craft="small", label="two",
              made_by={**made_by(TRIM_KIND, ids), "actuation": "x"})
    lines = {line.label: line for line in hs.status(*base, store=store).lines}
    assert lines["one"].changed == ("platform",) and lines["two"].changed == ("actuation",)


def test_the_names_of_status_are_the_ids_of_the_makers():
    # A new id of a maker must fail here, not raise a KeyError in a status.
    assert set(status_module._NAMES) == {*MESH_IDS, *TRIM_IDS, *RESULT_IDS} - {"case"}
    assert status_module._IDS == {"mesh": MESH_IDS, TRIM_KIND: TRIM_IDS, LINEAR_KIND: TRIM_IDS,
                                  CASE_KIND: tuple(n for n in RESULT_IDS if n != "case")}


def test_with_no_cuda_device_the_results_with_a_platform_are_out_of_date(base, tmp_path, clock,
                                                                         monkeypatch):
    warp = Subject(base.craft, base.solve.with_(engine="warp"))
    store = Store(tmp_path / "kept")
    keep_all(store, {**ids_now(base), "mesh": warp.solve.mesh_id, "flow": warp.solve.flow_id,
                     "viscous": warp.solve.viscous_id, "engine": ENGINES["warp"],
                     "platform": "NVIDIA a GPU, driver 1, Warp 1.0"})
    message = 'the GPU engine needs a CUDA device and "cuda:0" is not one (CUDA devices: none)'

    def no_device(engine: str, device: str | None = None) -> str:
        raise NoDevice(message)

    monkeypatch.setattr(status_module, "platform_of", no_device)
    state = hs.status(*warp, store=store)
    lines = by_kind(state)
    assert lines["mesh"].state == "current"
    for kind in (TRIM_KIND, LINEAR_KIND, CASE_KIND):
        assert (lines[kind].state, lines[kind].changed) == ("out of date", ("platform",)), kind
    assert state.no_device == message and state.document()["no_device"] == message
    assert state.text().splitlines()[-1] == (
        "this machine has no device for the engine warp: each result that holds a platform is "
        f"out of date (platform). {message}")
    monkeypatch.undo()
    assert hs.status(*base, store=store).no_device is None


def test_a_given_platform_text_is_used_and_no_device_is_read(base, tmp_path, clock,
                                                              monkeypatch):
    warp = Subject(base.craft, base.solve.with_(engine="warp"))
    store = Store(tmp_path / "kept")
    keep(store, TRIM_KIND, {**ids_now(base), "mesh": warp.solve.mesh_id,
                            "flow": warp.solve.flow_id, "viscous": warp.solve.viscous_id,
                            "engine": ENGINES["warp"], "platform": "P"})

    def no_call(engine: str, device: str | None = None) -> str:
        raise AssertionError("platform_of is not called when the platform text is given")

    monkeypatch.setattr(status_module, "platform_of", no_call)
    state = hs.status(*warp, store=store, platform="P")
    assert [(line.state, line.changed) for line in state.lines] == [("current", ())]
    assert state.no_device is None
    other = hs.status(*warp, store=store, platform="another text")
    assert [line.changed for line in other.lines] == [("platform",)]


def test_a_platform_text_with_the_reference_engine_is_refused(base):
    with pytest.raises(hs.InvalidDefinition, match="platform"):
        hs.status(*base, store=Store(), platform="P")
    with pytest.raises(hs.InvalidDefinition, match="platform"):
        hs.status(base.craft, base.solve.with_(engine="warp"), store=Store(),
                  platform=3)  # type: ignore[arg-type]


def test_a_given_no_device_message_reads_no_device(base, tmp_path, clock, monkeypatch):
    warp = Subject(base.craft, base.solve.with_(engine="warp"))
    store = Store(tmp_path / "kept")
    keep(store, TRIM_KIND, {**ids_now(base), "mesh": warp.solve.mesh_id,
                            "flow": warp.solve.flow_id, "viscous": warp.solve.viscous_id,
                            "engine": ENGINES["warp"], "platform": "P"})

    def no_call(engine: str, device: str | None = None) -> str:
        raise AssertionError("platform_of is not called when no_device is given")

    monkeypatch.setattr(status_module, "platform_of", no_call)
    state = hs.status(*warp, store=store, no_device="m")
    assert [(line.state, line.changed) for line in state.lines] == [("out of date",
                                                                      ("platform",))]
    assert state.no_device == "m" and state.document()["no_device"] == "m"


def test_no_device_is_refused_with_a_platform_a_device_or_the_reference_engine(base):
    warp = Subject(base.craft, base.solve.with_(engine="warp"))
    with pytest.raises(hs.InvalidDefinition, match="no_device"):
        hs.status(*warp, store=Store(), no_device="m", platform="P")
    with pytest.raises(hs.InvalidDefinition, match="no_device"):
        hs.status(*warp, store=Store(), no_device="m", device="cuda:0")
    with pytest.raises(hs.InvalidDefinition, match="no_device"):
        hs.status(*base, store=Store(), no_device="m")
    with pytest.raises(hs.InvalidDefinition, match="no_device"):
        hs.status(*warp, store=Store(), no_device=3)  # type: ignore[arg-type]


# The entry that a line shows.


def test_a_result_made_after_an_edit_is_shown_with_one_older(base, tmp_path, clock):
    store = Store(tmp_path / "kept")
    before = keep(store, TRIM_KIND, ids_now(base))
    edited = edit(base, "body mass")
    after = keep(store, TRIM_KIND, ids_now(edited))
    (line,) = hs.status(*edited, store=store).lines
    assert (line.key, line.state, line.changed, line.older) == (after, "current", (), 1)
    assert line.made_at == "2026-12-04T10:00:01Z"
    # The undo: the newest entry is out of date, an older one is current; the line shows it.
    (line,) = hs.status(*base, store=store).lines
    assert (line.key, line.state, line.changed, line.older) == (before, "current", (), 1)
    assert line.made_at == "2026-12-04T10:00:00Z"
    # An edit that no entry matches: the newest entry, out of date.
    other = edit(base, "propeller diameter")
    (line,) = hs.status(*other, store=store).lines
    assert (line.key, line.changed, line.older) == (after, ("mass", "propulsion"), 1)


def test_a_current_entry_wins_in_one_second_in_each_key_order(base, tmp_path, monkeypatch):
    monkeypatch.setattr(hydrosandbox.store, "_now", lambda: "2026-12-04T10:00:00Z")
    edited = edit(base, "body mass")
    for name in ("a", "b"):  # the stale entry first in key order, then last
        store = Store(tmp_path / name)
        stale = made_by(TRIM_KIND, ids_now(base))
        fresh = made_by(TRIM_KIND, ids_now(edited))
        first, second = ("0" * 16, "f" * 16) if name == "a" else ("f" * 16, "0" * 16)
        store.put(TRIM_KIND, first, {}, {}, craft="small", label=TRIM_LABEL, made_by=stale)
        store.put(TRIM_KIND, second, {}, {}, craft="small", label=TRIM_LABEL, made_by=fresh)
        (line,) = hs.status(*edited, store=store).lines
        assert (line.key, line.state, line.older) == (second, "current", 1)


def test_two_cases_below_the_9th_digit_are_one_label_and_one_line(base, tmp_path, clock):
    store = Store(tmp_path / "kept")
    ids = ids_now(base)
    one = keep(store, CASE_KIND, ids, extra="duration 0.02")
    two = keep(store, CASE_KIND, ids, extra="duration 0.0200000000001")
    (line,) = hs.status(*base, store=store).lines
    assert one != two and (line.key, line.state, line.older) == (two, "current", 1)


def test_an_entry_of_another_craft_name_is_not_listed(base, tmp_path, clock):
    store = Store(tmp_path / "kept")
    keep(store, TRIM_KIND, ids_now(base), craft="other")
    keep(store, "mesh", ids_now(base), craft="other")
    assert hs.status(*base, store=store).lines == ()


def test_with_no_source_the_status_says_that_nothing_can_be_kept(base, tmp_path, clock,
                                                                  monkeypatch):
    store = Store(tmp_path / "kept")
    keep_all(store, ids_now(base))
    monkeypatch.setattr(hydrosandbox._version, "_CODE_ID", "no-source")
    state = hs.status(*base, store=store)
    assert state.lines == () and state.code == "no-source"
    assert state.text().splitlines() == [
        f"kept results of the craft 'small' in the store {tmp_path / 'kept'}: none",
        ("  no kept result can exist with this install: the package has no readable source "
        "(code id no-source), so nothing is kept and nothing is read")]
    assert state.document()["code"] == "no-source"


# The kept drag tables.


def _boat_kept() -> Subject:
    # "none": a check of stages 2 and 3 in unbounded water (free-surface design D1).
    return Subject(hs.reference_boat(), hs.Solve(dt_s=0.005, reference_speed_ms=6.0,
                                                 speed_range_ms=(4.0, 10.0), engine="reference",
                                                 tables="kept", free_surface="none"))


def _fake_table(job: hs.TableJob) -> hs.SectionTable:
    """The fake maker of `tests/solver/test_table_jobs.py`: the formula table on the axes of the
    maker for `job`."""
    flaps = (np.zeros(1) if job.flap_range_rad is None
             else table_flap_axis(job.flap_range_rad))
    return make_table(hinge=job.hinge_x_over_c, re=table_re_axis(*job.re_range),
                      airfoil=job.airfoil, alpha=TABLE_ALPHA_DEG, flaps=flaps, tool=TABLE_TOOL,
                      n_crit=job.n_crit, trip_x_over_c=job.trip_x_over_c,
                      hinge_tool=f"{HINGE_TOOL}, XFOIL Version 6.99",
                      lift_ends=np.broadcast_to(
                          [1.3, -1.6], (2, table_re_axis(*job.re_range).size + 1, 2)))


def test_a_missing_drag_table_is_listed_and_puts_the_viscous_results_out_of_date(tmp_path,
                                                                                clock):
    subject = _boat_kept()
    store = Store(tmp_path / "kept")
    keep_all(store, ids_now(subject), subject.craft.name)
    state = hs.status(*subject, store=store)
    jobs = hs.tables_needed(*subject, store=Store(tmp_path / "kept"))
    assert len(jobs) == 2 and state.tables_missing == jobs
    lines = by_kind(state)
    assert lines["mesh"].state == "current"
    for kind in (TRIM_KIND, LINEAR_KIND, CASE_KIND):
        assert lines[kind].changed == ("solve viscous",)
    assert not (tmp_path / "kept" / "jobs").exists()  # no jobs file
    text = state.text().splitlines()
    assert text[-5] == ("2 drag tables are not in the store; each result that reads the viscous "
                        "settings is out of date (solve viscous):")
    assert text[-4:-2] == [f"  - {job}" for job in jobs]
    path = jobs_path(jobs, tmp_path / "kept")
    assert text[-2] == ("to make them: in Python, hs.build(craft, hs.mesh(craft, solve, "
                        "store=store), solve, store=store) with this store refuses and writes the "
                        f"jobs file {path}; then run:")
    assert text[-1] == f"  {make_command(path)}"
    # A build writes this jobs file, and its refusal gives the same command.
    with pytest.raises(hs.MissingKeys) as refused:
        hs.build(subject.craft, hs.mesh(*subject, store=store), subject.solve,
                 store=store)
    assert path.is_file() and make_command(path) in refused.value.message
    assert [item["key"] for item in state.document()["tables_missing"]] == [j.key for j in jobs]


def test_with_each_drag_table_kept_the_viscous_id_is_that_of_the_build(tmp_path, clock):
    subject = _boat_kept()
    store = Store(tmp_path / "kept")
    jobs = hs.tables_needed(*subject, store=store)
    for job in jobs:
        keep_table(store, job, _fake_table(job))
    by_hand = subject.solve.with_(tables=tuple(_fake_table(job) for job in jobs))
    keep_all(store, {**ids_now(subject), "viscous": by_hand.viscous_id}, subject.craft.name)
    state = hs.status(*subject, store=Store(tmp_path / "kept"))
    assert state.tables_missing == ()
    assert [line.state for line in state.lines] == ["current"] * 3  # no mesh in a new store
    assert by_hand.viscous_id != subject.solve.viscous_id


def test_the_text_of_missing_tables_needs_no_store_folder(tmp_path):
    # A Status is a public type: a person can make one with no store folder and a missing job.
    job = hs.tables_needed(*_boat_kept(), store=Store(tmp_path / "kept"))[0]
    text = hs.Status("c", None, (), (job,), hs.code_id(), None).text()
    assert f"  - {job}" in text.splitlines()
    assert "give a store with a folder (hs.Store(folder), or --kept FOLDER) to make them" in text


def test_a_store_that_cannot_hold_the_tables_is_refused_as_the_build_refuses_it(tmp_path, clock):
    # Review of Task 8, M5: a store with no folder (or that keeps the tables in memory only)
    # and a kept result that reads the viscous settings: status refuses, as hs.build does. The
    # message of a store with no folder names hs.status and what to give.
    subject = _boat_kept()
    no_folder = (r"hs\.status: .* but the store has no folder: .* Give a store with a folder: "
                 r"hs\.status\(craft, solve, store=hs\.store\.Store\(folder\)\)")
    for store, words in ((Store(), no_folder),
                         (Store(tmp_path / "kept", on_disk=()),
                          "keeps the kinds .* in memory only")):
        keep_all(store, ids_now(subject), subject.craft.name)
        with pytest.raises(hs.InvalidDefinition, match=words):
            hs.status(*subject, store=store)
    assert not (tmp_path / "kept").exists()


def test_a_real_build_with_the_kept_tables_makes_a_current_result(tmp_path):
    # Review of Task 8, M7: the viscous id of status with tables="kept" is that of a real build
    # (the fake kept tables, the reference engine, a prescribed case of 2 steps).
    subject = _boat_kept()
    craft, solve = subject
    store = Store(tmp_path / "kept")
    for job in hs.tables_needed(craft, solve, store=store):
        keep_table(store, job, _fake_table(job))
    sim = hs.build(craft, hs.mesh(craft, solve, store=store), solve, store=store)
    result = sim.prescribed(hs.Prescribed({hs.flight.surge: 6.0}, duration_s=2 * solve.dt_s))
    state = hs.status(craft, solve, store=Store(tmp_path / "kept"))
    lines = by_kind(state)
    assert lines[CASE_KIND].state == "current" and state.tables_missing == ()
    assert lines[CASE_KIND].key == next(e.key for e in Store(tmp_path / "kept").records(CASE_KIND))
    assert result.made_by["viscous"] == sim.solve.viscous_id != solve.viscous_id


def test_with_no_kept_viscous_id_status_makes_no_mesh_and_lists_no_table(tmp_path, clock,
                                                                       monkeypatch):
    subject = _boat_kept()
    store = Store(tmp_path / "kept")
    keep(store, "mesh", ids_now(subject), craft=subject.craft.name)
    calls: list[str] = []
    for module in (status_module, table_jobs):
        made = module.mesh_unchecked

        def counted(*args: object, made=made, **kwargs: object) -> object:
            calls.append("mesh")
            return made(*args, **kwargs)

        monkeypatch.setattr(module, "mesh_unchecked", counted)
    state = hs.status(*subject, store=store)
    assert calls == [] and state.tables_missing == ()
    assert [(line.kind, line.state) for line in state.lines] == [("mesh", "current")]


# What a status does not do.


def test_status_runs_no_gate_no_build_and_no_step(base, tmp_path, clock, monkeypatch):
    store = Store(tmp_path / "kept")
    keep_all(store, ids_now(base))
    calls: list[str] = []

    def counted(name: str):
        def call(*args: object, **kwargs: object) -> object:
            calls.append(name)
            raise AssertionError(name)
        return call

    monkeypatch.setattr(status_module, "mesh_unchecked", counted("mesh"))
    monkeypatch.setattr(table_jobs, "mesh_unchecked", counted("mesh of the tables"))
    monkeypatch.setattr(Simulator, "__init__", counted("build"))
    for engine in (ReferenceEngine, WarpEngine):
        for method in ("step", "start", "captive", "prescribed"):
            monkeypatch.setattr(engine, method, counted(f"{engine.__name__}.{method}"))
    state = hs.status(*base, store=store)
    assert calls == [] and [line.state for line in state.lines] == ["current"] * 4
    assert sorted(path.name for path in (tmp_path / "kept").iterdir()) == [CASE_KIND,
                                                                           LINEAR_KIND, TRIM_KIND]


def test_status_refuses_a_store_and_a_device_that_are_wrong(base):
    with pytest.raises(hs.InvalidDefinition, match="store is str, give Store"):
        hs.status(*base, store="kept")  # type: ignore[arg-type]
    with pytest.raises(hs.InvalidDefinition, match="the engine \"reference\" has no device"):
        hs.status(*base, store=Store(), device="cuda:0")


# The text and the document.


def test_the_text_and_the_document(base, tmp_path, clock):
    store = Store(tmp_path / "kept")
    keep_all(store, ids_now(base))
    keep(store, TRIM_KIND, ids_now(edit(base, "body mass")))
    state = hs.status(*edit(base, "body mass"), store=store)
    assert state.text().splitlines() == [
        (f"kept results of the craft 'small' in the store {tmp_path / 'kept'}: 4 (current 2, "
        "out of date 2)"),
        "  state              kind          made (UTC)           label",
        "  current            mesh          2026-12-04 10:00:00  mesh",
        f"  current            trim          2026-12-04 10:00:04  {TRIM_LABEL} (1 older)",
        f"  out of date: mass  linear model  2026-12-04 10:00:02  {LINEAR_LABEL}",
        f"  out of date: mass  case result   2026-12-04 10:00:03  {CASE_LABEL}"]
    document = state.document()
    assert json.loads(json.dumps(document)) == document
    assert document == {
        "craft": "small", "store": str(tmp_path / "kept"), "code": hs.code_id(),
        "no_device": None, "lines": [line.document() for line in state.lines],
        "tables_missing": []}
    assert document["lines"][3] == {
        "kind": CASE_KIND, "label": CASE_LABEL, "key": state.lines[3].key,
        "state": "out of date", "changed": ["mass"], "older": 0,
        "made_at": "2026-12-04T10:00:03Z"}
    long = "straight: speed=6, " + ", ".join(f"pin_{k}=0" for k in range(12))
    keep(store, TRIM_KIND, ids_now(base), label=long)
    state = hs.status(*base, store=store)
    row = next(row for row in state.text().splitlines() if "pin_0=0" in row)
    assert row.endswith(f"  {long[:57]}...") and len(long) > 60
    assert long in [line.label for line in state.lines]
    assert long in [line["label"] for line in state.document()["lines"]]
    empty = hs.status(*base, store=Store())
    assert empty.store is None and empty.text() == (
        "kept results of the craft 'small' in a store in memory: none")


# Real results.


@pytest.mark.gpu
def test_the_ids_of_real_results_are_the_ids_of_now(tmp_path):
    subject = Subject(small_craft(tmp_path), small_solve("warp"))
    craft, solve = subject
    store = Store(tmp_path / "kept")
    sim = hs.build(craft, hs.mesh(craft, solve, store=store), solve, store=store)
    adapter.prescribed_result(sim, craft, record.NU, {}, STEPS)
    pins, ties = boat_trim(craft)
    trim = sim.trim_problem(motion=hs.STRAIGHT, ties=ties).solve(pins)
    # The linear model takes 14 s: its entry is made by hand, with the key and made_by of its
    # trim (sim.kept.keep_linear).
    store.put(LINEAR_KIND, trim_key(trim.made_by, trim.case), {}, {}, craft=craft.name,
              label=f"linear model of {trim.case.label}", made_by=dict(trim.made_by))
    state = hs.status(craft, solve, store=store)
    assert [line.kind for line in state.lines] == list(KINDS)
    assert [line.state for line in state.lines] == ["current"] * 4
    assert dict(trim.made_by) == made_by(TRIM_KIND, ids_now(subject))
    lines = by_kind(hs.status(*edit(subject, "body mass"), store=store))
    assert lines["mesh"].state == "current"
    for kind in (TRIM_KIND, LINEAR_KIND, CASE_KIND):
        assert (lines[kind].state, lines[kind].changed) == ("out of date", ("mass",)), kind
