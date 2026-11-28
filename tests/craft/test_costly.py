# tests/craft/test_costly.py
"""Costly steps and kept results (design 7.7): `hs.craft.load(path, texts, store, costly)`,
`hs.craft.measure`, `hydrosandbox.craft.steps`.

The Gomboc distance is tested on the starboard elevator of the MiniPOC (one part, about 1 s for
each load that measures). The cut of a STEP solid: `NeedsKept` on the wing of the kitefoil (no
cut: the error comes before the CAD kernel opens the file), and the kept cut on the small STEP
file of `tests/cad` (a cut of a few seconds).
"""

import dataclasses
import hashlib
import importlib
import json
import math
import os
import shutil
import subprocess
import sys
from pathlib import Path
from types import MappingProxyType

import numpy as np
import pytest
from cad.conftest import (
    AXES,
    CHORD,
    _prism,
    _section_wire,
    _write,
    ocp,
    section_points,
    to_cad_mm,
)

import hydrosandbox as hs
from hydrosandbox.cad import open_step
from hydrosandbox.craft import steps
from hydrosandbox.errors import HsError, InvalidDefinition, NeedsKept
from hydrosandbox.store import Store

ROOT = Path(__file__).resolve().parents[2]
DATA = Path(__file__).resolve().parent / "data"
ELEVATOR = DATA / "minipoc_elevator" / "elevator.yaml"
MINIPOC = ROOT / "vessels" / "minipoc" / "minipoc.yaml"
WING = DATA / "kitefoil_wing" / "wing.yaml"
AFT = ROOT / "vessels" / "minipoc" / "assets" / "aft_251017_v5_5cm.foil"
KINDS = ("gomboc_distance", "step_cut")


def _count(monkeypatch, target):
    """Count the calls of the function at the dotted path `target` (it still runs)."""
    module, _, name = target.rpartition(".")
    owner = importlib.import_module(module)
    function = getattr(owner, name)
    calls = []

    def counted(*args, **kwargs):
        calls.append(name)
        return function(*args, **kwargs)

    monkeypatch.setattr(owner, name, counted)
    return lambda: len(calls)


def _report(craft):
    assert craft.import_report is not None
    return hs.to_document(craft.import_report)


@pytest.fixture(scope="module")
def computed():
    """The elevator loaded as before this design: no store, `costly="compute"`."""
    return hs.craft.load(ELEVATOR)


# The Gomboc distance


def test_a_second_load_with_a_store_measures_nothing(tmp_path, monkeypatch, computed):
    store = Store(tmp_path, on_disk=KINDS)
    first = hs.craft.load(ELEVATOR, store=store)
    assert _report(first) == _report(computed)  # a store changes no result
    assert len(list((tmp_path / "gomboc_distance").glob("*.json"))) == 1
    calls = _count(monkeypatch, "hydrosandbox.craft.steps.gomboc_distance")
    second = hs.craft.load(ELEVATOR, store=store)
    assert calls() == 0 and _report(second) == _report(first)
    # A new store on the same folder reads the kept file.
    third = hs.craft.load(ELEVATOR, store=Store(tmp_path, on_disk=KINDS))
    assert calls() == 0 and _report(third) == _report(first)


def test_kept_with_an_empty_store_gives_the_picture_and_waits(tmp_path, monkeypatch, computed):
    calls = _count(monkeypatch, "hydrosandbox.craft.steps.gomboc_distance")
    craft = hs.craft.load(ELEVATOR, store=Store(tmp_path), costly="kept")
    assert calls() == 0
    assert craft.import_report is None and [w.part for w in craft.waiting] == ["elevator_stbd"]
    assert craft.vessel.id == computed.vessel.id
    (waiting,) = craft.waiting
    assert waiting.kind == "gomboc_distance"
    assert json.loads(json.dumps(dict(waiting.job))) == waiting.job  # JSON data
    with pytest.raises(TypeError):
        waiting.job["axis"] = 2  # type: ignore[index]
    # The place of the source file key, where an error of the step goes.
    assert dict(waiting.place) == {"file": str(ELEVATOR), "line": _line(ELEVATOR, "file:"),
                                   "column": 5, "path": ["sources", "aft", "file"]}
    # A craft whose measures wait is not written: its project would have no import report.
    with pytest.raises(HsError, match="measure"):
        craft.write()


def test_measure_gives_the_report_of_compute(tmp_path, computed):
    store = Store(tmp_path)
    craft = hs.craft.load(ELEVATOR, store=store, costly="kept")
    measured = hs.craft.measure(craft, store)
    assert _report(measured) == _report(computed)
    assert measured.waiting == () and measured.vessel is craft.vessel
    assert craft.import_report is None  # the craft that was given does not change
    assert hs.craft.measure(measured, store) is measured  # nothing waits
    # The result is kept: the next picture has the report.
    again = hs.craft.load(ELEVATOR, store=store, costly="kept")
    assert again.waiting == () and _report(again) == _report(computed)


def _line(path: Path, start: str) -> int:
    """The line (from 1) of the first line of the file that starts with `start` after its
    indent."""
    return next(k for k, line in enumerate(path.read_text().splitlines(), start=1)
                if line.strip().startswith(start))


def _copy(folder: Path) -> Path:
    """The elevator craft and its `.foil` file in `folder`; the top file."""
    folder.mkdir()
    shutil.copy(AFT, folder / "aft.foil")
    shutil.copy(ELEVATOR.parent / "elevator.stations.csv", folder)
    text = ELEVATOR.read_text().replace("../../../../vessels/minipoc/assets/aft_251017_v5_5cm.foil",
                                        "aft.foil")
    assert "file: aft.foil" in text
    top = folder / "elevator.yaml"
    top.write_text(text)
    return top


def test_a_changed_source_file_is_measured_again(tmp_path, monkeypatch):
    top = _copy(tmp_path / "craft")
    store = Store(tmp_path / "kept")
    first = hs.craft.load(top, store=store)
    calls = _count(monkeypatch, "hydrosandbox.craft.steps.gomboc_distance")
    assert hs.craft.load(top, store=store, costly="kept").waiting == ()
    before = hs.craft.load(top, store=Store(), costly="kept").waiting[0].key

    # One byte more at the end of the JSON file: the same geometry, other bytes.
    foil = tmp_path / "craft" / "aft.foil"
    foil.write_bytes(foil.read_bytes() + b"\n")
    waiting = hs.craft.load(top, store=store, costly="kept").waiting
    assert [w.part for w in waiting] == ["elevator_stbd"] and waiting[0].key != before
    assert calls() == 0
    second = hs.craft.load(top, store=store)
    assert calls() == 1
    assert first.import_report is not None and second.import_report is not None
    assert first.import_report.sources[0].sha256 != second.import_report.sources[0].sha256
    assert first.import_report.deviations == second.import_report.deviations


def test_a_step_runs_from_its_job_alone(tmp_path):
    store = Store(tmp_path / "kept")
    craft = hs.craft.load(ELEVATOR, store=store, costly="kept")
    (waiting,) = craft.waiting
    job = tmp_path / "job.json"
    job.write_text(json.dumps(dict(waiting.job)))
    out = tmp_path / "out"
    # Another process with only the job: as a worker runs it.
    code = ("import json, sys, numpy as np\n"
            "from hydrosandbox.craft import steps\n"
            "job = json.loads(open(sys.argv[1]).read())\n"
            "arrays, record = steps.run(sys.argv[2], job)\n"
            "np.savez(sys.argv[3] + '.npz', **arrays)\n"
            "open(sys.argv[3] + '.json', 'w').write(json.dumps(record))\n")
    subprocess.run([sys.executable, "-c", code, str(job), waiting.kind, str(out)], check=True,
                   cwd=tmp_path)
    with np.load(f"{out}.npz") as data:
        arrays = {name: data[name] for name in data.files}
    record = json.loads(Path(f"{out}.json").read_text())

    hs.craft.measure(craft, store)
    kept = store.get(waiting.kind, waiting.key)
    assert kept is not None
    assert record == kept.record
    assert arrays.keys() == kept.arrays.keys()
    assert all(np.array_equal(arrays[name], kept.arrays[name]) for name in arrays)
    assert record["deviation"]["part"] == "elevator_stbd"


def test_a_step_refuses_an_unknown_kind_and_a_malformed_job(tmp_path):
    with pytest.raises(HsError, match="gomboc_distance"):
        steps.run("mesh", {})
    craft = hs.craft.load(_copy(tmp_path / "craft"), store=Store(), costly="kept")
    (waiting,) = craft.waiting

    def refused(change, field):
        job = json.loads(json.dumps(dict(waiting.job)))
        change(job)
        with pytest.raises(InvalidDefinition) as caught:
            steps.run(waiting.kind, job)
        assert caught.value.data == {"kind": "gomboc_distance", "field": field}
        assert json.loads(json.dumps(caught.value.document()))["data"]["field"] == field

    refused(lambda job: job.pop("axis"), "axis")
    refused(lambda job: job["source"].pop("sha256"), "source.sha256")
    refused(lambda job: job.update(values=["a"] * len(job["values"])), "values")
    refused(lambda job: job["pieces"][0].update(origin_m=[0.0, 1.0]), "pieces.0.origin_m")
    refused(lambda job: job["section"].update(index=99), "section.index")
    refused(lambda job: job["section"].update(element="Nothing"), "section.element")
    with pytest.raises(InvalidDefinition) as caught:
        steps.run("step_cut", {"source": {}})
    assert caught.value.data == {"kind": "step_cut", "field": "source.name"}
    with pytest.raises(InvalidDefinition) as caught:
        steps.run("gomboc_distance", [])  # type: ignore[arg-type]
    assert caught.value.data == {"kind": "gomboc_distance", "field": "job"}


def test_a_source_file_that_changed_after_the_load_stops_measure(tmp_path):
    top = _copy(tmp_path / "craft")
    store = Store(tmp_path / "kept")
    craft = hs.craft.load(top, store=store, costly="kept")
    foil = tmp_path / "craft" / "aft.foil"
    assert craft.waiting[0].job["source"]["sha256"] == hashlib.sha256(
        foil.read_bytes()).hexdigest()
    foil.write_bytes(foil.read_bytes() + b" ")
    with pytest.raises(HsError, match="changed since the craft was loaded") as caught:
        hs.craft.measure(craft, store)
    error = caught.value
    assert "Load the craft again" in error.message
    assert (error.data["file"], error.data["line"], error.data["path"]) == (
        str(top), _line(top, "file:"), ["sources", "aft", "file"])
    assert error.data["source_file"] == str(foil) and error.text is craft.text
    assert error.message.startswith(f"{top}:{_line(top, 'file:')}: ")
    assert store.get("gomboc_distance", craft.waiting[0].key) is None


def test_a_step_error_in_measure_is_placed_at_the_source(tmp_path):
    top = _copy(tmp_path / "craft")
    craft = hs.craft.load(top, store=Store(), costly="kept")
    (tmp_path / "craft" / "aft.foil").unlink()
    with pytest.raises(HsError, match="no file") as caught:
        hs.craft.measure(craft, Store())
    error = caught.value
    assert (error.data["file"], error.data["line"], error.data["column"]) == (
        str(top), _line(top, "file:"), 5)
    assert error.data["path"] == ["sources", "aft", "file"] and error.text is craft.text
    # Waiting measures that come from no load cannot be put in a report.
    made = dataclasses.replace(craft, waiting=tuple(craft.waiting))
    with pytest.raises(HsError, match="Load the craft again"):
        hs.craft.measure(made, Store())


def test_a_comment_and_a_touch_keep_the_gomboc_key(tmp_path):
    top = _copy(tmp_path / "craft")
    (before,) = hs.craft.load(top, store=Store(), costly="kept").waiting
    top.write_text("# a comment\n" + top.read_text())
    (commented,) = hs.craft.load(top, store=Store(), costly="kept").waiting
    assert commented.key == before.key
    assert commented.place["line"] == before.place["line"] + 1
    foil = tmp_path / "craft" / "aft.foil"
    stat = foil.stat()
    os.utime(foil, ns=(stat.st_atime_ns + 10**9, stat.st_mtime_ns + 10**9))
    (touched,) = hs.craft.load(top, store=Store(), costly="kept").waiting
    assert touched.key == before.key


def test_a_new_version_of_a_step_changes_its_key(tmp_path, monkeypatch):
    (waiting,) = hs.craft.load(ELEVATOR, store=Store(), costly="kept").waiting
    with pytest.raises(NeedsKept) as caught:
        hs.craft.load(WING, store=Store(), costly="kept")
    cut = caught.value.data["job"]
    assert isinstance(cut, dict)
    assert steps.gomboc_key(waiting.job) == waiting.key
    assert steps.step_key(cut) == caught.value.data["key"]
    monkeypatch.setattr(steps, "VERSIONS", MappingProxyType({"gomboc_distance": 2,
                                                             "step_cut": 1}))
    assert steps.gomboc_key(waiting.job) != waiting.key
    assert steps.step_key(cut) == caught.value.data["key"]
    monkeypatch.setattr(steps, "VERSIONS", MappingProxyType({"gomboc_distance": 1,
                                                             "step_cut": 2}))
    assert steps.gomboc_key(waiting.job) == waiting.key
    assert steps.step_key(cut) != caught.value.data["key"]


# The MiniPOC: four distances for seven parts


@pytest.fixture(scope="module")
def minipoc(tmp_path_factory):
    """The MiniPOC loaded with `costly="compute"` and a store on the disk (all four distances
    kept), with the count of the reads of the `.foil` files by the load and by the steps."""
    folder = tmp_path_factory.mktemp("minipoc_kept")
    reads = {"load": 0, "steps": 0}
    with pytest.MonkeyPatch.context() as patch:
        for module, name in (("hydrosandbox.craft.files", "load"),
                             ("hydrosandbox.craft.steps", "steps")):
            owner = importlib.import_module(module)
            function = owner.read_foil

            def counted(*args, _name=name, _function=function, **kwargs):
                reads[_name] += 1
                return _function(*args, **kwargs)

            patch.setattr(owner, "read_foil", counted)
        craft = hs.craft.load(MINIPOC, store=Store(folder))
    return folder, craft, reads


def test_a_load_reads_each_foil_file_one_time(minipoc):
    _, craft, reads = minipoc
    assert craft.import_report is not None
    assert len([s for s in craft.import_report.sources if s.path.endswith(".foil")]) == 2
    assert reads == {"load": 2, "steps": 0}


def test_a_store_with_some_results_waits_for_the_others(tmp_path, monkeypatch, minipoc):
    folder, computed, _ = minipoc
    kept = tmp_path / "kept"
    shutil.copytree(folder, kept)
    keys = {w.part: w.key for w in hs.craft.load(MINIPOC, store=Store(), costly="kept").waiting}
    assert len(set(keys.values())) == 4
    for file in (kept / "gomboc_distance").glob(f"{keys['front_foil']}.*"):
        file.unlink()
    store = Store(kept)
    craft = hs.craft.load(MINIPOC, store=store, costly="kept")
    assert [w.part for w in craft.waiting] == ["front_foil"]
    calls = _count(monkeypatch, "hydrosandbox.craft.steps.gomboc_distance")
    measured = hs.craft.measure(craft, store)
    assert calls() == 1 and _report(measured) == _report(computed)


def test_an_overlay_with_kept_waits_for_the_changed_part(minipoc):
    folder, computed, _ = minipoc
    text = MINIPOC.read_text()
    assert text.count("incidence_deg: 2") == 1
    texts = {MINIPOC: text.replace("incidence_deg: 2", "incidence_deg: 3")}
    craft = hs.craft.load(MINIPOC, texts, store=Store(folder), costly="kept")
    assert [w.part for w in craft.waiting] == ["front_foil"]
    full = hs.craft.load(MINIPOC, store=Store(folder), costly="kept")
    assert full.waiting == () and _report(full) == _report(computed)
    assert craft.waiting[0].key != hs.craft.load(MINIPOC, store=Store(),
                                                 costly="kept").waiting[0].key
    # The picture has the new incidence.
    twists = [s.twist_rad for s in craft.vessel.parts.front_foil.sections]
    assert twists == pytest.approx([math.radians(3.0)] * len(twists), rel=0, abs=1e-12)
    assert [s.twist_rad for s in computed.vessel.parts.front_foil.sections] == pytest.approx(
        [math.radians(2.0)] * len(twists), rel=0, abs=1e-12)


def test_costly_is_compute_or_kept():
    with pytest.raises(HsError, match="costly"):
        hs.craft.load(ELEVATOR, costly="later")  # type: ignore[arg-type]


# The cut of a STEP solid


def test_kept_needs_the_cut_of_a_step_solid(tmp_path, monkeypatch):
    # No marker: NeedsKept comes before the CAD kernel opens the file (the key reads the bytes of
    # the file for its SHA-256, with no kernel).
    cuts = _count(monkeypatch, "hydrosandbox.craft.sources.cut_step")
    with pytest.raises(NeedsKept) as caught:
        hs.craft.load(WING, store=Store(tmp_path), costly="kept")
    assert cuts() == 0
    error = caught.value
    assert error.data["kind"] == "step_cut" and isinstance(error.data["key"], str)
    job = error.data["job"]
    assert isinstance(job, dict) and json.loads(json.dumps(job)) == job
    assert [part["name"] for part in job["parts"]] == ["front_wing"]
    assert "front_wing" in error.message and "kitefoil" in error.message
    assert error.data["file"] == str(WING) and error.text is not None
    assert hs.NeedsKept is NeedsKept


HEAD = "header:\n  format: 1\n"
BODY = "body:\n  mass_kg: 70\n  cg_m: [0.0, 0.0, 0.0]\n  gyration_m: [0.5, 0.7, 0.7]\n"
CAD_AXES = "{forward: +x, starboard: -y, down: -z, origin_m: [0.0, 0.2, 0.0]}"


def _small_wing(folder: Path) -> Path:
    """A craft of one foil cut from the extruded NACA 0012 of tests/cad (chord 0.1, body y from
    -0.2 to 0.2), in a small STEP file; the top file."""
    if ocp is None:
        pytest.skip("the CAD kernel is not installed: no module 'OCP'")
    folder.mkdir()
    step = folder / "wing.step"
    _write(step, _prism(_section_wire(to_cad_mm(section_points((0.0, 0.2, 0.0), CHORD, 0.0)))))
    with open_step(step, unit="mm", axes=AXES) as session:
        (row,) = session.solids()
    (folder / "wing.stations.csv").write_text("station_m\n-0.15\n0.0\n0.15\n")
    low = ", ".join(repr(v) for v in row.bbox_min_m)
    high = ", ".join(repr(v) for v in row.bbox_max_m)
    top = folder / "craft.yaml"
    top.write_text(HEAD + BODY + f"sources:\n  cad: {{file: wing.step, unit: mm, axes: {CAD_AXES}}}\n"
                   "parts:\n  wing:\n    kind: foil\n    from:\n      source: cad\n"
                   f"      solid:\n        bbox_min_m: [{low}]\n        bbox_max_m: [{high}]\n"
                   f"        volume_m3: {row.volume_m3!r}\n        faces: {row.faces}\n"
                   "    lateral: +y\n    upper: up\n    stations: wing.stations.csv\n")
    return top


def test_a_kept_cut_gives_the_craft_of_compute(tmp_path, monkeypatch):
    top = _small_wing(tmp_path / "craft")
    computed = hs.craft.load(top)
    store = Store(tmp_path / "kept")
    with pytest.raises(NeedsKept) as caught:
        hs.craft.load(top, store=store, costly="kept")
    data = caught.value.data
    assert data["kind"] == "step_cut"
    arrays, record = steps.run("step_cut", json.loads(json.dumps(data["job"])))
    store.put("step_cut", str(data["key"]), arrays, record)

    cuts = _count(monkeypatch, "hydrosandbox.craft.sources.cut_step")
    kept = hs.craft.load(top, store=Store(tmp_path / "kept"), costly="kept")
    assert cuts() == 0 and kept.waiting == ()
    assert kept.vessel.id == computed.vessel.id
    assert kept.binding == computed.binding
    assert _report(kept) == _report(computed)
    assert kept.vessel.parts.wing.declared_at == computed.vessel.parts.wing.declared_at

    # Two lines more at the top: the same key, and the parts get the places of these files.
    top.write_text("# a comment\n# another\n" + top.read_text())
    moved = hs.craft.load(top, store=store, costly="kept")
    assert cuts() == 0
    site = f"{top}:{int(computed.vessel.parts.wing.declared_at.rpartition(':')[2]) + 2}"
    assert moved.vessel.parts.wing.declared_at == site
    assert {s.declared_at for s in moved.vessel.parts.wing.sections} == {site}
    assert moved.binding is not None and moved.binding.parts[0].declared_at == site
    assert moved.vessel.id == computed.vessel.id


def test_a_second_load_with_a_store_cuts_nothing(tmp_path, monkeypatch):
    top = _small_wing(tmp_path / "craft")
    store = Store(tmp_path / "kept")
    cuts = _count(monkeypatch, "hydrosandbox.craft.sources.cut_step")
    first = hs.craft.load(top, store=store)
    second = hs.craft.load(top, store=store)
    assert cuts() == 1
    assert second.vessel.id == first.vessel.id and _report(second) == _report(first)
    assert second.binding == first.binding
