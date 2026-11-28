# tests/craft/test_costly.py
"""Costly steps and kept results (design 7.7): `hs.craft.load(path, texts, store, costly)`,
`hs.craft.measure`, `hydrosandbox.craft.steps`.

The Gomboc distance is tested on the starboard elevator of the MiniPOC (one part, about 1 s for
each load that measures). The cut of a STEP solid: `NeedsKept` on the wing of the kitefoil (no
cut: the error comes before the CAD kernel opens the file), and the kept cut on the small STEP
file of `tests/cad` (a cut of a few seconds).
"""

import hashlib
import importlib
import json
import shutil
import subprocess
import sys
from pathlib import Path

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
from hydrosandbox.errors import HsError, NeedsKept
from hydrosandbox.store import Store

ROOT = Path(__file__).resolve().parents[2]
DATA = Path(__file__).resolve().parent / "data"
ELEVATOR = DATA / "minipoc_elevator" / "elevator.yaml"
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
    assert json.loads(json.dumps(waiting.job)) == waiting.job  # JSON data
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
    job.write_text(json.dumps(waiting.job))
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


def test_a_step_refuses_an_unknown_kind_and_a_changed_file(tmp_path):
    with pytest.raises(HsError, match="gomboc_distance"):
        steps.run("mesh", {})
    craft = hs.craft.load(_copy(tmp_path / "craft"), store=Store(), costly="kept")
    (waiting,) = craft.waiting
    # The job at a path whose file has other bytes (and that no load of this process holds):
    # the step reads the disk and refuses.
    foil = tmp_path / "craft" / "aft.foil"
    assert waiting.job["source"]["sha256"] == hashlib.sha256(foil.read_bytes()).hexdigest()
    other = tmp_path / "other.foil"
    other.write_bytes(foil.read_bytes() + b" ")
    job = json.loads(json.dumps(waiting.job))
    job["source"]["path"] = str(other)
    with pytest.raises(HsError, match="changed"):
        steps.run(waiting.kind, job)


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
