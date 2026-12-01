# tests/craft/test_step_source.py
"""Stations from a solid of a STEP file (design 10, "Stations from a CAD solid").

The checks compare with the Python way of the same part: `hs.cad.apply` on a binding made by
hand, the saved project of `vessels/kitefoil/define.py`. The small STEP files are written by the
kernel with the helpers of `tests/cad/conftest.py`. The test of the kitefoil wing opens the
STEP file of the kitefoil and has the marker `cad_slow` (`pixi run test-cad`).
"""

import dataclasses
import hashlib
import os
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest
from cad.conftest import (
    AXES,
    CHORD,
    POD_LENGTH,
    POD_NOSE,
    POD_RADII,
    _point,
    _prism,
    _section_wire,
    _write,
    ocp,
    section_points,
    to_cad_mm,
)

import hydrosandbox as hs
import hydrosandbox.craft.sources as craft_sources
from hydrosandbox.cad import Binding, LiftingBinding, PodBinding, SolidInfo, apply, open_step
from hydrosandbox.definition.reflection import reflect
from hydrosandbox.errors import HsError, InvalidCraft

ROOT = Path(__file__).resolve().parents[2]
DATA = Path(__file__).resolve().parent / "data"
WING = DATA / "kitefoil_wing" / "wing.yaml"
KITEFOIL = ROOT / "vessels" / "kitefoil" / "project"
ELEVATOR = DATA / "minipoc_elevator" / "elevator.yaml"

HEAD = "header:\n  format: 1\n"
BODY = "body:\n  mass_kg: 70\n  cg_m: [0.0, 0.0, 0.0]\n  gyration_m: [0.5, 0.7, 0.7]\n"
# The axes of the files of tests/cad: x forward, y port, z up, origin (0, 200, 0) mm.
CAD_AXES = "{forward: +x, starboard: -y, down: -z, origin_m: [0.0, 0.2, 0.0]}"
WING_STATIONS = (-0.15, 0.0, 0.15)  # body y; the foil goes from y = -0.2 to 0.2
POD_STATIONS = (0.05, 0.1, 0.2)     # along -x from the nose; the cone is 0.3 long


def _errors(error: pytest.ExceptionInfo[InvalidCraft]) -> list[dict[str, object]]:
    errors = error.value.data["errors"]
    assert isinstance(errors, list)
    return errors


def _line(path: Path, text: str) -> int:
    """The line (from 1) of the first line of the file that is `text` after its indent."""
    lines = [line.split("#")[0].strip() for line in path.read_text().splitlines()]
    return lines.index(text) + 1


@pytest.fixture(scope="module")
def cad_files(tmp_path_factory):
    """Two STEP files in mm, in the axes of tests/cad: `wing.step`, the extruded NACA 0012 of
    tests/cad (chord 0.1, body y from -0.2 to 0.2); `wing_pod.step`, the same foil and the cone
    of tests/cad (nose at POD_NOSE, along -x). And the solid rows of each file in body axes,
    as `hs cad solids` prints them."""
    if ocp is None:
        pytest.skip("the CAD kernel is not installed: no module 'OCP'")
    folder = tmp_path_factory.mktemp("step_source")
    foil = _prism(_section_wire(to_cad_mm(section_points((0.0, 0.2, 0.0), CHORD, 0.0))))
    axis = ocp.gp.gp_Ax2(_point(to_cad_mm(np.array([POD_NOSE]))[0]),
                         ocp.gp.gp_Dir(-1.0, 0.0, 0.0))
    cone = ocp.BRepPrimAPI.BRepPrimAPI_MakeCone(axis, POD_RADII[0] * 1000.0,
                                               POD_RADII[1] * 1000.0, POD_LENGTH * 1000.0).Shape()
    files = {"wing": folder / "wing.step", "wing_pod": folder / "wing_pod.step"}
    _write(files["wing"], foil)
    _write(files["wing_pod"], foil, cone)
    rows = {}
    for name, path in files.items():
        with open_step(path, unit="mm", axes=AXES) as session:
            rows[name] = session.solids()
    return files, rows


def _solid(row: SolidInfo, indent: str = "      ") -> str:
    """The `solid` key of a part: the row as `hs cad solids` prints it, with no index."""
    low = ", ".join(repr(v) for v in row.bbox_min_m)
    high = ", ".join(repr(v) for v in row.bbox_max_m)
    return (f"{indent}solid:\n{indent}  bbox_min_m: [{low}]\n{indent}  bbox_max_m: [{high}]\n"
            f"{indent}  volume_m3: {row.volume_m3!r}\n{indent}  faces: {row.faces}\n")


def _wing(row: SolidInfo, source: str = "cad", extra: str = "") -> str:
    return ("  wing:\n    kind: foil\n    from:\n      source: " + source + "\n" + _solid(row)
            + "    lateral: +y\n    upper: up\n    stations: wing.stations.csv\n" + extra)


def _pod(row: SolidInfo, source: str = "cad") -> str:
    return ("  pod:\n    kind: pod\n    from:\n      source: " + source + "\n" + _solid(row)
            + "    stations: pod.stations.csv\n")


def _step_source(file: Path, name: str = "cad") -> str:
    return f"sources:\n  {name}: {{file: {file}, unit: mm, axes: {CAD_AXES}}}\n"


def _tables(folder: Path, wing: tuple[float, ...] = WING_STATIONS) -> None:
    (folder / "wing.stations.csv").write_text("station_m\n" + "".join(f"{v!r}\n" for v in wing))
    (folder / "pod.stations.csv").write_text(
        "station_m\n" + "".join(f"{v!r}\n" for v in POD_STATIONS))


def _theirs(path: Path, *parts: LiftingBinding | PodBinding) -> tuple[Binding, hs.cad.BoundParts]:
    """The binding of `parts` made by hand and its parts, as `vessels/kitefoil/define.py` does."""
    sha = hashlib.sha256(path.read_bytes()).hexdigest()
    binding = Binding(hs.SourceFile(str(path), sha), "mm", AXES, parts)
    with open_step(path, unit="mm", axes=AXES) as session:
        return binding, apply(binding, session)


def _cut(bound: hs.cad.BoundParts, name: str) -> hs.Foil | hs.Strut:
    part = bound.parts[name]
    assert isinstance(part, hs.Foil | hs.Strut)
    return part


def _same_sections(ours: tuple[hs.Section, ...], theirs: tuple[hs.Section, ...]) -> None:
    assert len(ours) == len(theirs)
    for a, b in zip(ours, theirs, strict=True):
        assert np.allclose(a.le_m, b.le_m, rtol=0, atol=1e-12)
        assert a.chord_m == pytest.approx(b.chord_m, rel=0, abs=1e-12)
        assert a.twist_rad == pytest.approx(b.twist_rad, rel=0, abs=1e-12)
        assert a.airfoil.name == b.airfoil.name
        assert a.airfoil == b.airfoil


# The kitefoil wing (the test of the brief)


@pytest.mark.cad_slow  # opens the STEP file of the kitefoil and cuts the wing (about 25 s)
def test_the_wing_of_the_files_is_the_wing_of_the_binding():
    craft = hs.craft.load(WING)
    saved = hs.Project.load(KITEFOIL)
    ours, theirs = craft.vessel.parts.front_wing, saved.vessel.parts.front_wing
    assert len(ours.sections) == len(theirs.sections) == 19
    for a, b in zip(ours.sections, theirs.sections, strict=True):
        assert np.allclose(a.le_m, b.le_m, rtol=0, atol=1e-9)
        assert a.chord_m == pytest.approx(b.chord_m, rel=0, abs=1e-9)
        assert a.twist_rad == pytest.approx(b.twist_rad, rel=0, abs=1e-9)
        assert np.allclose(a.airfoil.upper, b.airfoil.upper, rtol=0, atol=1e-9)
        assert np.allclose(a.airfoil.lower, b.airfoil.lower, rtol=0, atol=1e-9)
    # The binding of the files is the wing of the saved binding (with the path from the top
    # file); the distance to the CAD surface is that of the saved import report.
    assert saved.binding is not None and craft.binding is not None
    step = ROOT / saved.binding.source.path
    assert craft.binding.source == hs.SourceFile(os.path.relpath(step, WING.parent),
                                                 saved.binding.source.sha256)
    assert (craft.binding.unit, craft.binding.axes) == (saved.binding.unit, saved.binding.axes)
    assert craft.binding.parts == (saved.binding.parts[0],)
    report, stored = craft.import_report, saved.import_report
    assert report is not None and stored is not None
    assert report.sources == (craft.binding.source,)
    ours_deviation, theirs_deviation = report.of(ours), stored.of(theirs)
    assert ours_deviation is not None and theirs_deviation is not None
    assert ours_deviation.part_id == hs.identity(hs.to_document(ours))
    for name in ("on_surface_max_m", "coverage_max_m", "mean_m", "p95_m", "uncovered_max_m"):
        assert getattr(ours_deviation, name) == pytest.approx(getattr(theirs_deviation, name),
                                                              rel=0, abs=1e-12), name
    assert ours_deviation.points == theirs_deviation.points


# Small STEP files


def test_a_foil_and_a_pod_of_one_source_are_those_of_the_binding(tmp_path, cad_files,
                                                                 monkeypatch):
    files, rows = cad_files
    foil_row, cone_row = rows["wing_pod"]
    _tables(tmp_path)
    top = tmp_path / "craft.yaml"
    top.write_text(HEAD + BODY + _step_source(files["wing_pod"]) + "parts:\n" + _wing(foil_row)
                   + _pod(cone_row))
    calls = {"open_step": 0, "apply": 0}

    def counted(name, function):
        def call(*args, **kwargs):
            calls[name] += 1
            return function(*args, **kwargs)
        return call

    monkeypatch.setattr(craft_sources, "open_step", counted("open_step", craft_sources.open_step))
    monkeypatch.setattr(craft_sources, "apply", counted("apply", craft_sources.apply))
    craft = hs.craft.load(top)
    assert calls == {"open_step": 1, "apply": 1}  # one binding for the source

    binding, theirs = _theirs(
        files["wing_pod"],
        LiftingBinding("wing", "foil", foil_row, WING_STATIONS, "+y", "-z"),
        PodBinding("pod", cone_row, POD_STATIONS))
    parts = craft.vessel.parts
    _same_sections(parts.wing.sections, _cut(theirs, "wing").sections)
    pod = theirs.parts["pod"]
    assert isinstance(pod, hs.Pod)
    assert (parts.pod.nose_m, parts.pod.stations) == (pod.nose_m, pod.stations)
    assert parts.wing.declared_at == f"{top}:{_line(top, 'wing:')}"
    assert parts.pod.declared_at == f"{top}:{_line(top, 'pod:')}"

    # One binding: the file by its path from the top file, the unit, the axes, the two parts.
    assert craft.binding == dataclasses.replace(binding, source=hs.SourceFile(
        os.path.relpath(files["wing_pod"], tmp_path), binding.source.sha256))
    report = craft.import_report
    assert report is not None and craft.binding is not None
    assert report.sources == (craft.binding.source,)
    (deviation,) = report.deviations  # a pod has no distance to the CAD surface
    assert deviation.part == "wing"
    assert deviation.part_id == hs.identity(hs.to_document(parts.wing))
    assert deviation.declared_at == parts.wing.declared_at
    assert deviation.on_surface_max_m < 1e-4 * CHORD  # the loft is on the extruded foil
    assert [note.startswith("pod:") for note in report.notes] == [True]


def test_a_part_in_a_mirrored_piece_is_cut_one_time(tmp_path, cad_files, monkeypatch):
    files, rows = cad_files
    (row,) = rows["wing"]
    _tables(tmp_path)
    # The piece is in its own axes: the axes map puts the foil at y = -0.2 to 0.2 of the piece.
    (tmp_path / "piece.yaml").write_text(HEAD + _step_source(files["wing"]) + "parts:\n"
                                         + _wing(row))
    top = tmp_path / "craft.yaml"
    top.write_text(HEAD + BODY + "use:\n  side:\n    file: piece.yaml\n    at_m: [0.1, 0.5, 0.2]\n"
                   "    mirror: true\n")
    calls = []
    monkeypatch.setattr(craft_sources, "apply",
                        lambda *args: calls.append(1) or apply(*args))
    craft = hs.craft.load(top)
    assert len(calls) == 1

    _, theirs = _theirs(files["wing"], LiftingBinding("wing", "foil", row, WING_STATIONS, "+y",
                                                      "-z"))
    placed = tuple(hs.Section((s.le_m[0] + 0.1, s.le_m[1] + 0.5, s.le_m[2] + 0.2), s.chord_m,
                              s.airfoil, s.twist_rad) for s in _cut(theirs, "wing").sections)
    parts = craft.vessel.parts
    _same_sections(parts.wing_stbd.sections, placed)
    _same_sections(parts.wing_port.sections, reflect(placed))
    report = craft.import_report
    assert report is not None and len(report.sources) == 1
    stbd, port = report.of(parts.wing_stbd), report.of(parts.wing_port)
    assert stbd is not None and port is not None
    assert port.part_id == hs.identity(hs.to_document(parts.wing_port)) != stbd.part_id
    assert dataclasses.replace(port, part="wing_stbd", part_id=stbd.part_id,
                               declared_at=stbd.declared_at) == stbd
    # The binding is in the axes of the piece, with the names as written.
    assert craft.binding is not None
    assert [part.name for part in craft.binding.parts] == ["wing"]


def test_a_named_axes_map_and_two_sources(tmp_path, cad_files):
    files, rows = cad_files
    _tables(tmp_path)
    top = tmp_path / "craft.yaml"
    top.write_text(HEAD + BODY + f"axes:\n  cad_axes: {CAD_AXES}\n"
                   f"sources:\n  one: {{file: {files['wing']}, unit: mm, axes: cad_axes}}\n"
                   f"  two: {{file: {files['wing_pod']}, unit: mm, axes: cad_axes}}\n"
                   "parts:\n" + _wing(rows["wing"][0], "one") + _pod(rows["wing_pod"][1], "two"))
    craft = hs.craft.load(top)
    _, theirs = _theirs(files["wing"], LiftingBinding("wing", "foil", rows["wing"][0],
                                                      WING_STATIONS, "+y", "-z"))
    _same_sections(craft.vessel.parts.wing.sections, _cut(theirs, "wing").sections)
    assert craft.binding is None  # two STEP sources: no one binding
    report = craft.import_report
    assert report is not None
    assert [source.path for source in report.sources] == [
        os.path.relpath(files[name], tmp_path) for name in ("wing", "wing_pod")]


# Errors


def test_a_solid_that_is_not_in_the_file_is_refused_with_the_table_of_solids(tmp_path,
                                                                             cad_files):
    files, rows = cad_files
    (row,) = rows["wing"]
    _tables(tmp_path)
    other = dataclasses.replace(row, volume_m3=2.0 * row.volume_m3)
    top = tmp_path / "craft.yaml"
    top.write_text(HEAD + BODY + _step_source(files["wing"]) + "parts:\n" + _wing(other))
    with pytest.raises(hs.UnknownKeys, match="the solids of the file") as error:
        hs.craft.load(top)
    data = error.value.data
    assert (data["file"], data["line"]) == (str(top), _line(top, "solid:"))
    assert data["path"] == ["parts", "wing", "from", "solid"]
    assert data["table"] == [row.as_row()]
    assert str(error.value).startswith(f"{top}:{_line(top, 'solid:')}: ")


def test_a_step_source_needs_a_unit_and_axes(tmp_path):
    # The text pass: the file is not opened.
    _tables(tmp_path)
    row = SolidInfo(0, (-0.1, -0.2, -0.01), (0.0, 0.2, 0.01), 4e-4, 4)
    top = tmp_path / "craft.yaml"
    top.write_text(HEAD + BODY + "sources:\n  cad: {file: wing.step}\n  other: {file: x.stp, "
                   "unit: mm}\nparts:\n" + _wing(row) + _wing(row, "other").replace(
                       "  wing:", "  tail:").replace("wing.stations", "tail.stations"))
    (tmp_path / "tail.stations.csv").write_text("station_m\n0.0\n0.1\n")
    with pytest.raises(InvalidCraft) as error:
        hs.craft.load(top)
    found = [(e["kind"], e["path"], e["line"]) for e in _errors(error)
             if e["kind"] == "MissingKey"]
    cad, other = _line(top, "cad: {file: wing.step}"), _line(top, "other: {file: x.stp, unit: mm}")
    assert found == [("MissingKey", ["sources", "cad"], cad),
                     ("MissingKey", ["sources", "cad"], cad),
                     ("MissingKey", ["sources", "other"], other)]
    messages = [str(e["message"]) for e in _errors(error) if e["kind"] == "MissingKey"]
    assert ["`unit`" in m for m in messages] == [True, False, False]
    assert ["`axes`" in m for m in messages] == [False, True, True]


def test_a_part_cut_from_a_solid_needs_upper_and_stations(tmp_path):
    row = SolidInfo(0, (-0.1, -0.2, -0.01), (0.0, 0.2, 0.01), 4e-4, 4)
    top = tmp_path / "craft.yaml"
    top.write_text(HEAD + BODY + _step_source(tmp_path / "wing.step") + "parts:\n"
                   + _wing(row).replace("    upper: up\n", "").replace(
                       "    stations: wing.stations.csv\n", ""))
    with pytest.raises(InvalidCraft) as error:
        hs.craft.load(top)
    found = [(e["kind"], e["path"], e["message"]) for e in _errors(error)]
    assert [(kind, path) for kind, path, _ in found] == [
        ("SourceNotFound", ["sources", "cad", "file"]), ("MissingKey", ["parts", "wing"]),
        ("MissingKey", ["parts", "wing"])]
    assert "`upper`" in str(found[1][2]) and "`stations`" in str(found[2][2])


def test_a_symmetric_foil_cut_from_a_solid_is_refused(tmp_path):
    row = SolidInfo(0, (-0.1, -0.2, -0.01), (0.0, 0.2, 0.01), 4e-4, 4)
    _tables(tmp_path)
    (tmp_path / "wing.step").write_text("not read")
    top = tmp_path / "craft.yaml"
    top.write_text(HEAD + BODY + _step_source(tmp_path / "wing.step") + "parts:\n"
                   + _wing(row, extra="    symmetric: true\n"))
    with pytest.raises(InvalidCraft) as error:
        hs.craft.load(top)
    (entry,) = _errors(error)
    assert (entry["kind"], entry["path"]) == ("UnknownKey", ["parts", "wing", "symmetric"])


def test_an_upper_side_that_the_stations_do_not_give_is_refused(tmp_path, cad_files):
    files, rows = cad_files
    _tables(tmp_path)
    top = tmp_path / "craft.yaml"
    top.write_text(HEAD + BODY + _step_source(files["wing"]) + "parts:\n"
                   + _wing(rows["wing"][0]).replace("upper: up", "upper: down"))
    with pytest.raises(hs.InvalidGeometry, match="upper: up") as error:
        hs.craft.load(top)
    data = error.value.data
    assert (data["kind"], data["line"]) == ("UpperSide", _line(top, "upper: down"))
    assert data["path"] == ["parts", "wing", "upper"]
    assert "`lateral: -y`" in str(error.value)  # the other way to keep `upper: down`


def test_an_error_of_the_cut_names_the_row_of_the_station(tmp_path, cad_files):
    files, rows = cad_files
    _tables(tmp_path, wing=(-0.15, 0.0, 0.25))  # 0.25 is outside the foil (y up to 0.2)
    top = tmp_path / "craft.yaml"
    top.write_text(HEAD + BODY + _step_source(files["wing"]) + "parts:\n" + _wing(rows["wing"][0]))
    with pytest.raises(HsError, match="misses the solid") as error:
        hs.craft.load(top)
    data = error.value.data
    table = tmp_path / "wing.stations.csv"
    assert (data["file"], data["line"], data["row"], data["column_name"]) == (
        str(table), 4, 3, "station_m")
    assert str(error.value).startswith(f"{table}:4:")


def test_a_step_file_with_another_unit_names_the_unit_key(tmp_path, cad_files):
    files, rows = cad_files
    _tables(tmp_path)
    top = tmp_path / "craft.yaml"
    top.write_text(HEAD + BODY + _step_source(files["wing"]).replace("unit: mm", "unit: m")
                   + "parts:\n" + _wing(rows["wing"][0]))
    with pytest.raises(HsError, match="declares the unit 'mm'") as error:
        hs.craft.load(top)
    assert error.value.data["path"] == ["sources", "cad", "unit"]
    assert error.value.data["line"] == 8  # the line of the source `cad`


def test_a_step_source_over_its_size_is_refused_at_its_file_key(tmp_path, cad_files, monkeypatch):
    # The limit of a STEP file is the one of a STEP reference (kernel.LARGEST_STEP_FILE_MB),
    # checked before the file is read.
    from hydrosandbox.cad import kernel
    from hydrosandbox.errors import OverBudget

    files, rows = cad_files
    _tables(tmp_path)
    top = tmp_path / "craft.yaml"
    top.write_text(HEAD + BODY + _step_source(files["wing"]) + "parts:\n" + _wing(rows["wing"][0]))
    size_mb = files["wing"].stat().st_size / 1e6
    monkeypatch.setattr(kernel, "LARGEST_STEP_FILE_MB", size_mb / 2.0)
    monkeypatch.setattr(kernel, "load", lambda *args: pytest.fail("the kernel read the file"))
    with pytest.raises(OverBudget, match=f"over the limit of {size_mb / 2.0:.4g} MB for a STEP "
                                         "file. Make the file smaller: export only the solids "
                                         "that the craft cuts") as error:
        hs.craft.load(top)
    assert error.value.data["path"] == ["sources", "cad", "file"]
    assert error.value.data["line"] == 8  # the line of the source `cad`


# The CAD kernel stays out


def test_a_craft_with_no_step_source_does_not_import_the_cad_kernel():
    code = ("import sys, hydrosandbox as hs\n"
            f"craft = hs.craft.load({str(ELEVATOR)!r})\n"
            "assert craft.binding is None\n"
            "assert 'OCP' not in sys.modules, 'OCP imported'\n")
    subprocess.run([sys.executable, "-c", code], check=True)
