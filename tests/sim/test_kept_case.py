"""The kept result of a prescribed case (stage 4, Task 5; rulings Y14, Y16, Y18).

A simulator with a store (`hs.build(..., store=)`) keeps the result of each prescribed case under
the ids of the result and the document of the case at full precision (`sim.kept.case_key`), as
arrays and a plain record (`case.result.result_arrays`). A second `sim.prescribed` of the same
case reads it back with no march (`result_from`): the parts of its loads are the parts of the
craft that asks. A captive result is not kept.

The crafts, all on the reference engine:

- S of `tests/k0.py` with its section tables (one element for each part; no pod);
- the MiniPOC of its two `.foil` files (`tests/foil_files.py`, Gomboc axes): a front foil of 4
  elements and two elevators of 2 elements, so the strips of each element are read back;
- the typed MiniPOC with its section tables (`tests/built_crafts.py`): two pods with drag.
"""

import dataclasses
import json
import pickle
import time
from collections.abc import Callable, Mapping
from functools import cache
from pathlib import Path
from typing import Any, NamedTuple, cast

import numpy as np
import pytest
from built_crafts import typed_project, typed_tables
from foil_files import minipoc_craft, minipoc_parts
from k0 import CountingStore, small_craft, small_solve

import hydrosandbox as hs
from hydrosandbox.case.result import (
    ElementStrips,
    Fields,
    PartLoads,
    PartStrips,
    PodLoads,
    SeaRecord,
)
from hydrosandbox.project.document import to_document
from hydrosandbox.sim.kept import CASE_KIND, case_key
from hydrosandbox.store import Store

FL = hs.flight
STEPS = 5
NU = {FL.surge: 6.0, FL.heave: 0.2, FL.roll_rate: 0.1}


class Subject(NamedTuple):
    craft: hs.Craft
    mesh: hs.Mesh
    solve: hs.Solve
    angles: Callable[[hs.Craft], dict[hs.Signal, Any]]


def _small(folder: Path) -> Subject:
    folder.mkdir(parents=True, exist_ok=True)
    craft = small_craft(folder)
    solve = small_solve("reference")
    return Subject(craft, hs.mesh(craft, solve), solve,
                   lambda c: {c.thing("rake", hs.Joint).angle: hs.Sine(0.0, 0.02, 5.0)})


def _files() -> Subject:
    craft = minipoc_craft()
    # "none": a check of stages 2 and 3 in unbounded water (free-surface design D1).
    solve = hs.Solve(dt_s=0.005, reference_speed_ms=6.0, speed_range_ms=(4.5, 8.0),
                     engine="reference", free_surface="none")
    return Subject(craft, hs.mesh(craft, solve), solve,
                   lambda c: {c.thing("flap_port", hs.Flap).angle: 0.02})


def _typed() -> Subject:
    project = typed_project("minipoc")
    craft, solve = project.craft, project.solve
    assert solve is not None
    solve = solve.with_(tables=typed_tables("minipoc"), engine="reference")
    return Subject(craft, hs.mesh(craft, solve), solve, lambda c: {})


@cache
def _subject(name: str, folder: str) -> Subject:
    return {"s": lambda: _small(Path(folder)), "files": _files, "typed": _typed}[name]()


def _case(subject: Subject, surge: float = 6.0) -> hs.Prescribed:
    return hs.Prescribed({**NU, FL.surge: surge}, subject.angles(subject.craft),
                         duration_s=(STEPS - 1) * subject.solve.dt_s)


# The comparison of two results.


KEPT: dict[type, set[str]] = {
    hs.Result: {"time_s", "total_wrench_body", "_part_loads", "health_lines", "step_time_s",
                "made_by", "fields", "sea", "_pod_loads", "_viscous", "_cg_m"},
    PartLoads: {"wrench_body", "strip_force_n", "viscous_wrench_body", "strip_drag_n",
                "_strips"},
    PodLoads: {"wrench_body"},
    Fields: {"corners", "gamma", "ring_part", "part_names", "wake_corners", "wake_gamma"},
    PartStrips: {"moment_nm", "drag_moment_nm", "rows", "elements"},
    ElementStrips: {"name", "eta_from", "eta_to", "strips"},
    SeaRecord: {"height_m", "plane_miss_m"},
}
"""The items of each class of a result that `result_arrays` keeps."""

NOT_KEPT: dict[type, dict[str, str]] = {
    hs.Result: {"_cg_resolve": "the function of cg_m: cg_m is made at the keep and kept",
                "_craft": "the craft of the simulator that asks"},
    PartLoads: {"part": "the lifting part of the craft that asks, by its name"},
    PodLoads: {"part": "the pod of the craft that asks, by its name"},
}
"""The items of each class of a result that are not kept, with the reason."""


def _items(kind: type) -> set[str]:
    if dataclasses.is_dataclass(kind):
        return {item.name for item in dataclasses.fields(kind)}
    return set(cast(Any, kind)._fields)


def test_each_item_of_a_result_is_kept_or_named() -> None:
    # A new item of a class of a result fails here until it is kept (and in `_form`) or named
    # in `NOT_KEPT` (the drift guard of the review of Task 4, m1).
    for kind, kept in KEPT.items():
        named = set(NOT_KEPT.get(kind, {}))
        assert kept.isdisjoint(named), kind
        assert _items(kind) == kept | named, (kind, _items(kind) ^ (kept | named))


def _form(value: object, private: bool = False) -> object:
    """A form of `value` that compares the bits of each number, the order of each mapping and
    the identity of each part and craft. The writeable flag of an array is compared but for a
    private array of strips (`private`): the simulator gives its own writable index arrays to
    `PartStrips.rows`; a result read back has read-only ones. No reader sees the flag."""
    if isinstance(value, np.ndarray):
        flag = None if private else value.flags.writeable
        return ("array", str(value.dtype), value.shape, value.tobytes(), flag)
    if isinstance(value, float):
        return ("float", np.float64(value).tobytes())
    if isinstance(value, hs.Part | hs.Craft):
        return ("object", id(value))
    if isinstance(value, Mapping):
        items = cast(Mapping[object, object], value).items()
        return ("map", [(k, _form(v, private)) for k, v in items])
    kind = type(value)
    if kind in KEPT:
        inside = private or kind in (PartStrips, ElementStrips)
        return (kind.__name__, [(name, _form(getattr(value, name), inside))
                                for name in sorted(KEPT[kind] | set(NOT_KEPT.get(kind, {})))
                                if name not in ("_cg_m", "_cg_resolve", "step_time_s")])
    if isinstance(value, tuple | list):
        return ("list", [_form(v, private) for v in cast(tuple[object, ...], value)])
    return value


def _differ(one: object, two: object, at: str = "") -> list[str]:
    """The places where the two forms (`_form`) differ."""
    if isinstance(one, tuple | list) and isinstance(two, tuple | list) and len(one) == len(two):
        items = zip(cast(tuple[object, ...], one), cast(tuple[object, ...], two), strict=True)
        return [p for i, (a, b) in enumerate(items) for p in _differ(a, b, f"{at}/{i}")]
    return [] if one == two else [at]


def assert_same_result(one: hs.Result, two: hs.Result) -> None:
    """Each item of the two results is equal (`_form`), and `cg_m`; not `step_time_s`."""
    forms = _form(one), _form(two)
    assert forms[0] == forms[1], _differ(*forms)[:5]
    assert _form(one.cg_m) == _form(two.cg_m)


def _same(one: object, two: object, what: object) -> None:
    forms = _form(one), _form(two)
    assert forms[0] == forms[1], (what, _differ(*forms)[:5])


def assert_same_loads(one: hs.Result, two: hs.Result, craft: hs.Craft) -> None:
    """The loads of each part and pod (`loads.of`) and of each element of each lifting part
    (`loads.element`) are equal by bits, with the parts of `craft`, and the wrench of each about
    the centre of gravity."""
    for part in craft.parts:
        if isinstance(part, hs.Foil | hs.Strut):
            _same(one.loads.of(part), two.loads.of(part), part.name)
            strips = two.loads.of(part)._strips  # pyright: ignore[reportPrivateUsage]
            assert strips is not None
            for element in strips.elements:
                _same(one.loads.element(part, element.name),
                      two.loads.element(part, element.name), (part.name, element.name))
        elif isinstance(part, hs.Pod):
            _same(one.loads.of(part), two.loads.of(part), part.name)
        if isinstance(part, hs.Foil | hs.Strut | hs.Pod):
            one_cg, two_cg = one.wrench(part, about="cg"), two.wrench(part, about="cg")
            _same((one_cg.force_n, one_cg.moment_nm, one_cg.about_m),
                  (two_cg.force_n, two_cg.moment_nm, two_cg.about_m), part.name)


class Made(NamedTuple):
    first: hs.Result
    second: hs.Result
    disk: hs.Result
    cold: hs.Result
    store: CountingStore
    case: hs.Prescribed
    sim: hs.Simulator
    times: dict[str, float]


def _made(subject: Subject, folder: Path, monkeypatch: pytest.MonkeyPatch) -> Made:
    """A result made with a store (`first`), read back from the memory of that store
    (`second`, the engine is not called), read back from the disk by a new store on the folder
    (`disk`), and made by a simulator with no store (`cold`)."""
    craft, mesh, solve, _ = subject
    store = CountingStore(folder)
    sim = hs.build(craft, mesh, solve, store=store)
    case = _case(subject)
    times: dict[str, float] = {}
    start = time.perf_counter()
    first = sim.prescribed(case)
    times["new"] = time.perf_counter() - start
    assert store.counts[CASE_KIND] == 1
    with monkeypatch.context() as patch:
        patch.setattr(sim._engine, "prescribed", _no_march)  # pyright: ignore[reportPrivateUsage]
        start = time.perf_counter()
        second = sim.prescribed(case)
        times["memory"] = time.perf_counter() - start
        other = hs.build(craft, mesh, solve, store=Store(folder))
        patch.setattr(other._engine, "prescribed", _no_march)  # pyright: ignore[reportPrivateUsage]
        start = time.perf_counter()
        disk = other.prescribed(case)
        times["disk"] = time.perf_counter() - start
    assert store.counts[CASE_KIND] == 1
    cold = hs.build(craft, mesh, solve).prescribed(case)
    return Made(first, second, disk, cold, store, case, sim, times)


def _no_march(*args: object, **kwargs: object) -> None:
    raise AssertionError("a kept result makes no march")


@pytest.mark.parametrize("name", ["s", "files", "typed"])
def test_a_prescribed_result_is_made_one_time_and_read_back_with_the_same_bits(
    name: str, tmp_path: Path, tmp_path_factory: pytest.TempPathFactory,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    subject = _subject(name, str(tmp_path_factory.getbasetemp() / "s_craft"))
    made = _made(subject, tmp_path, monkeypatch)
    key = case_key(made.first.made_by, to_document(made.case))
    size = sum((tmp_path / CASE_KIND / f"{key}{end}").stat().st_size for end in (".npz", ".json"))
    print(f"{name}: new {made.times['new'] * 1e3:.1f} ms, read from memory "
          f"{made.times['memory'] * 1e3:.2f} ms, from disk {made.times['disk'] * 1e3:.2f} ms; "
          f"{size} bytes on disk")
    for back in (made.second, made.disk):
        assert back is not made.first
        assert_same_result(back, made.first)
        assert back.step_time_s == made.first.step_time_s    # the wall time of the run
        assert_same_loads(back, made.first, subject.craft)
        assert dict(back.made_by) == dict(made.first.made_by)
        assert back.health == made.first.health
    # The result of a simulator with no store: each item but the wall time.
    assert_same_result(made.disk, made.cold)
    assert_same_loads(made.disk, made.cold, subject.craft)
    # The parts of a run share one array of strip moments, also when read back.
    for back in (made.first, made.disk):
        arrays = [back.loads.of(p)._strips.moment_nm  # pyright: ignore[reportPrivateUsage, reportOptionalMemberAccess]
                  for p in subject.craft.lifting_parts()]
        assert all(array is arrays[0] for array in arrays)
    # A result read back pickles (the parts of a copy are equal, not the same objects).
    copied = pickle.loads(pickle.dumps(made.disk))
    assert copied.document() == made.disk.document()
    assert _form(copied.cg_m) == _form(made.disk.cg_m)
    if name == "s":
        assert made.disk._viscous  # pyright: ignore[reportPrivateUsage]
    elif name == "files":
        counts = {p.name: len(made.disk.loads.of(p)._strips.elements)  # pyright: ignore[reportPrivateUsage, reportOptionalMemberAccess]
                  for p in subject.craft.lifting_parts()}
        assert counts["front_foil"] == 4 and counts["elevator_port"] == 2, counts
        # The part as the craft file writes it (Gomboc axes) is a key too (`Craft.own`).
        for part in minipoc_parts():
            if isinstance(part, hs.Foil | hs.Strut):
                assert _form(made.disk.loads.of(part)) == _form(
                    made.first.loads.of(part)), part.name
    else:
        assert made.disk._viscous and made.disk._pod_loads  # pyright: ignore[reportPrivateUsage]
        pods = [p for p in subject.craft.parts if isinstance(p, hs.Pod)]
        assert pods and all(np.any(made.disk.loads.of(p).wrench_body != 0.0) for p in pods)


def test_a_case_below_the_9th_digit_is_a_miss_and_a_case_of_another_line_is_a_hit(
    tmp_path: Path, tmp_path_factory: pytest.TempPathFactory
) -> None:
    subject = _subject("s", str(tmp_path_factory.getbasetemp() / "s_craft"))
    store = CountingStore(tmp_path)
    sim = hs.build(subject.craft, subject.mesh, subject.solve, store=store)
    one = sim.prescribed(_case(subject))
    near = _case(subject, 6.0 + 1e-12)
    two = sim.prescribed(near)
    # One identity of the case (9 digits), two keys (the document at full precision).
    assert one.made_by["case"] == two.made_by["case"]
    assert case_key(one.made_by, to_document(_case(subject))) != case_key(
        two.made_by, to_document(near))
    assert store.counts[CASE_KIND] == 2
    # The same case declared at another line, its law too: one key.
    rake = subject.craft.thing("rake", hs.Joint).angle
    other = hs.Prescribed({**NU, FL.surge: 6.0}, {rake: hs.Sine(0.0, 0.02, 5.0)},
                          duration_s=(STEPS - 1) * subject.solve.dt_s)
    assert other.declared_at != _case(subject).declared_at
    assert to_document(other) != to_document(_case(subject))
    sim.prescribed(other)
    assert store.counts[CASE_KIND] == 2


def test_a_captive_result_is_not_kept(
    tmp_path: Path, tmp_path_factory: pytest.TempPathFactory
) -> None:
    subject = _subject("s", str(tmp_path_factory.getbasetemp() / "s_craft"))
    store = CountingStore(tmp_path)
    sim = hs.build(subject.craft, subject.mesh, subject.solve, store=store)
    sim.captive({FL.surge: 6.0})
    sim.captive({FL.surge: 6.0})
    assert store.counts[CASE_KIND] == 0 and store.records(CASE_KIND) == ()
    assert not (tmp_path / CASE_KIND).exists()


def test_the_entry_names_the_craft_and_the_case_and_the_record_has_no_float(
    tmp_path: Path, tmp_path_factory: pytest.TempPathFactory
) -> None:
    subject = _subject("s", str(tmp_path_factory.getbasetemp() / "s_craft"))
    sim = hs.build(subject.craft, subject.mesh, subject.solve, store=Store(tmp_path))
    case = _case(subject)
    result = sim.prescribed(case)
    (entry,) = Store(tmp_path).records(CASE_KIND)
    assert entry.key == case_key(result.made_by, to_document(case))
    assert entry.craft == subject.craft.name and dict(entry.made_by) == dict(result.made_by)
    assert entry.label == f"prescribed 0.02 s, case {result.made_by['case'][:8]}"
    kept = json.loads((tmp_path / CASE_KIND / f"{entry.key}.json").read_text())
    kept.pop("entry")
    assert not _floats(kept), _floats(kept)            # step_time_s is in the arrays


def _floats(value: object, at: str = "") -> list[str]:
    """The places of the floats in the JSON data `value`."""
    if isinstance(value, float):
        return [at]
    if isinstance(value, dict):
        items = cast(dict[str, object], value).items()
        return [place for k, v in items for place in _floats(v, f"{at}/{k}")]
    if isinstance(value, list):
        return [p for i, v in enumerate(cast(list[object], value)) for p in _floats(v, f"{at}/{i}")]
    return []


def test_a_simulator_under_the_code_id_no_source_keeps_no_case_result(
    tmp_path: Path, tmp_path_factory: pytest.TempPathFactory, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Ruling Y16: under the code id "no-source" the store keeps nothing, so the second call of
    # the same case marches again.
    from hydrosandbox import store as store_module
    from hydrosandbox._version import NO_SOURCE
    from hydrosandbox.sim import simulator

    monkeypatch.setattr(simulator, "code_id", lambda: NO_SOURCE)
    monkeypatch.setattr(store_module, "code_id", lambda: NO_SOURCE)
    subject = _subject("s", str(tmp_path_factory.getbasetemp() / "s_craft"))
    store = CountingStore(tmp_path)
    sim = hs.build(subject.craft, subject.mesh, subject.solve, store=store)
    marches: list[int] = []
    real = sim._engine.prescribed  # pyright: ignore[reportPrivateUsage]

    def counted(*args: Any, **kwargs: Any) -> Any:
        marches.append(1)
        return real(*args, **kwargs)

    monkeypatch.setattr(sim._engine, "prescribed", counted)  # pyright: ignore[reportPrivateUsage]
    for count in (1, 2):
        result = sim.prescribed(_case(subject))
        assert result.made_by["code"] == NO_SOURCE
        assert len(marches) == count and store.counts[CASE_KIND] == count
    assert not (tmp_path / CASE_KIND).exists() or not any((tmp_path / CASE_KIND).iterdir())
    assert store.records(CASE_KIND) == ()


def test_a_kept_file_that_does_not_give_a_whole_result_is_not_kept(monkeypatch: pytest.MonkeyPatch,
                                                                  ) -> None:
    # Reviews of Tasks 4 (m6) and 5 (m7): a kept file of the right form with a missing field
    # gives None (a miss, the result is made again), not a raw KeyError. No simulator: the
    # three readers get a store that holds an empty record under their keys.
    from types import SimpleNamespace

    from hydrosandbox.sim import kept

    made_by = {"code": "c0de", "mesh": "m"}
    store = Store()
    craft = hs.reference_boat()
    case = hs.TrimCase({FL.surge: 6.0})
    trim = SimpleNamespace(made_by=made_by, case=case)
    entry = {"craft": "boat", "label": "broken", "made_by": made_by}
    empty: dict[str, Any] = {}
    store.put(kept.CASE_KIND, kept.case_key(made_by, {"duration_s": 0.1}), empty, empty, **entry)
    store.put(kept.TRIM_KIND, kept.trim_key(made_by, case), empty, empty, **entry)
    store.put(kept.LINEAR_KIND, kept.trim_key(made_by, case), empty, empty, **entry)
    problem = cast(Any, SimpleNamespace(ties=(), candidates=()))
    monkeypatch.setattr(kept, "problem_of", lambda _: problem)
    monkeypatch.setattr(kept, "context_of", lambda _: SimpleNamespace(
        store=store, made_by=made_by, craft=craft, engine=None))
    for read in (lambda: kept.result_from({}, {}, craft),      # each reader alone raises
                 lambda: kept.trim_from({}, {}, problem, case),
                 lambda: kept.linear_from({}, {}, cast(Any, trim))):
        with pytest.raises(KeyError):
            read()
    assert kept.kept_case(store, made_by, {"duration_s": 0.1}, craft) is None
    assert kept.kept_trim(problem, case) is None
    assert kept.kept_linear(store, cast(Any, trim)) is None
