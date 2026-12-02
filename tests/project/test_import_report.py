# tests/project/test_import_report.py
# The import report as a document, in a project folder, and at the `hs` command.
import dataclasses
import json

import numpy as np
import pytest

import hydrosandbox as hs
from hydrosandbox.cli import main
from hydrosandbox.errors import DuplicateName, InvalidDefinition, UnknownKeys
from hydrosandbox.mesh.loft import loft
from hydrosandbox.mesh.position import distance_to_triangles, loft_triangles
from hydrosandbox.project.document import from_document, identity, part_shape_id, to_document

PLAN = {"dt_s": 0.005, "reference_speed_ms": 6.0, "speed_range_ms": (4.0, 10.0)}
SHA = "ab" * 32


def _deviation(foil, **change):
    surface = loft(foil)
    gap = distance_to_triangles(surface.points, loft_triangles(surface))
    deviation = hs.PartDeviation(
        foil.name,
        part_shape_id(foil),
        on_surface_max_m=float(gap.max()),
        coverage_max_m=float(gap.max()),
        mean_m=float(gap.mean()),
        p95_m=float(np.percentile(gap, 95.0)),
        points=int(gap.size),
        reference="loft of the part",
    )
    return dataclasses.replace(deviation, **change)


def _report(v, **change):
    return hs.ImportReport(
        "cad",
        (hs.SourceFile("wing.step", SHA), hs.SourceFile("mast.step", "cd" * 32)),
        (_deviation(v.part("front_foil", hs.Foil), **change),),
        notes=("the fuselage is not imported",),
    )


def _project(**change):
    v = hs.reference_boat()
    return hs.Project(v, hs.Solve(**PLAN), _report(v, **change))


def test_the_document_round_trip():
    report = _report(hs.reference_boat())
    doc = to_document(report)
    assert doc["type"] == "ImportReport" and doc["format"] == 1
    assert json.loads(json.dumps(doc)) == doc
    back = from_document(doc)
    assert back == report and isinstance(back.sources, tuple) and isinstance(back.notes, tuple)
    assert identity(to_document(back)) == identity(doc)
    no_notes = {key: value for key, value in doc.items() if key != "notes"}
    assert from_document(no_notes).notes == ()  # a field with a default is optional on read
    assert from_document({**doc, "notes": []}) == dataclasses.replace(report, notes=())


def test_of_gives_the_deviation_of_a_part_or_none():
    v = hs.reference_boat()
    report = _report(v)
    assert report.of(v.part("front_foil", hs.Foil)) is report.deviations[0]
    assert report.of(v.part("elevator", hs.Foil)) is None


def test_save_and_load_with_a_report(tmp_path):
    project = _project()
    project.save(tmp_path)
    names = {p.name for p in tmp_path.iterdir()}
    assert names == {"craft.json", "solve.json", "import_report.json"}
    text = (tmp_path / "import_report.json").read_text()
    assert text == json.dumps(to_document(project.import_report), indent=1, sort_keys=True) + "\n"
    assert json.loads(text)["format"] == 1
    back = hs.Project.load(tmp_path)
    assert back.import_report == project.import_report and back.id == project.id


def test_save_and_load_without_a_report(tmp_path):
    with_report = _project()
    without = hs.Project(with_report.craft, with_report.solve)
    assert without.import_report is None and without.id == with_report.id  # the report is not in the id
    without.save(tmp_path / "a")
    assert {p.name for p in (tmp_path / "a").iterdir()} == {"craft.json", "solve.json"}
    assert hs.Project.load(tmp_path / "a").import_report is None


def test_save_without_a_report_removes_the_report_of_an_earlier_save(tmp_path):
    project = _project()
    project.save(tmp_path)
    (tmp_path / "notes.txt").write_text("keep")
    hs.Project(project.craft, project.solve).save(tmp_path)
    assert {p.name for p in tmp_path.iterdir()} == {"craft.json", "solve.json", "notes.txt"}
    assert hs.Project.load(tmp_path).import_report is None


def test_a_report_file_with_another_format_is_refused_with_the_file_name(tmp_path):
    _project().save(tmp_path)
    path = tmp_path / "import_report.json"
    doc = json.loads(path.read_text())
    path.write_text(json.dumps({**doc, "format": 2}))
    with pytest.raises(InvalidDefinition, match="import_report.json") as caught:
        hs.Project.load(tmp_path)
    assert "format 2" in caught.value.message and caught.value.data["file"] == str(path)
    path.write_text(json.dumps({key: value for key, value in doc.items() if key != "format"}))
    with pytest.raises(hs.MissingKeys, match="import_report.json"):
        hs.Project.load(tmp_path)


def test_a_report_file_with_an_unknown_field_is_refused_with_the_file_name(tmp_path):
    _project().save(tmp_path)
    path = tmp_path / "import_report.json"
    doc = json.loads(path.read_text())
    path.write_text(json.dumps({**doc, "sauces": []}))
    with pytest.raises(UnknownKeys, match="import_report.json") as caught:
        hs.Project.load(tmp_path)
    assert caught.value.data["unknown"] == ["sauces"] and caught.value.data["nearest"] == ["sources"]
    doc["deviations"][0]["on_surface_m"] = 0.0
    path.write_text(json.dumps(doc))
    with pytest.raises(UnknownKeys, match=r"import_report.json: deviations\[0\]"):
        hs.Project.load(tmp_path)


def test_a_report_file_that_is_not_a_report_is_refused(tmp_path):
    project = _project()
    project.save(tmp_path)
    (tmp_path / "import_report.json").write_text(json.dumps(to_document(project.solve)))
    with pytest.raises(InvalidDefinition, match="give a ImportReport document"):
        hs.Project.load(tmp_path)


def test_the_project_refuses_a_report_that_is_not_an_import_report():
    project = _project()
    with pytest.raises(InvalidDefinition, match="give an ImportReport"):
        hs.Project(project.craft, project.solve, to_document(project.import_report))  # type: ignore[arg-type]


def test_the_records_check_their_values():
    good = _report(hs.reference_boat())
    deviation = good.deviations[0]
    with pytest.raises(InvalidDefinition, match="sha256"):
        hs.SourceFile("wing.step", "abc")
    with pytest.raises(InvalidDefinition, match="path"):
        hs.SourceFile("", SHA)
    with pytest.raises(InvalidDefinition, match="on_surface_max_m"):
        dataclasses.replace(deviation, on_surface_max_m=-1e-3)
    with pytest.raises(InvalidDefinition, match="coverage_max_m"):
        dataclasses.replace(deviation, coverage_max_m=float("nan"))
    with pytest.raises(InvalidDefinition, match="points"):
        dataclasses.replace(deviation, points=0)
    with pytest.raises(InvalidDefinition, match="points"):
        dataclasses.replace(deviation, points=True)
    counted = dataclasses.replace(deviation, points=np.int64(7)).points
    assert counted == 7 and type(counted) is int
    with pytest.raises(InvalidDefinition, match="part_id"):
        dataclasses.replace(deviation, part_id="front_foil")
    with pytest.raises(InvalidDefinition, match="kind"):
        dataclasses.replace(good, kind="")
    with pytest.raises(InvalidDefinition, match="sources"):
        dataclasses.replace(good, sources=("wing.step",))
    with pytest.raises(InvalidDefinition, match="notes"):
        dataclasses.replace(good, notes=(3,))
    with pytest.raises(DuplicateName, match="front_foil") as caught:
        hs.ImportReport("cad", good.sources, (deviation, deviation))
    assert "test_import_report.py" in str(caught.value.data["site"])


def test_hs_check_on_a_project_with_a_failing_report(tmp_path, capsys):
    _project(on_surface_max_m=0.003).save(tmp_path)
    assert main(["check", str(tmp_path)]) == 1
    out = capsys.readouterr().out
    assert "source_position front_foil: front_foil is 3 mm from its source" in out
    assert main(["--json", "check", str(tmp_path)]) == 1
    doc = json.loads(capsys.readouterr().out)
    (row,) = [r for r in doc["results"] if r["name"] == "source_position"]
    assert row["part"] == "front_foil" and row["passed"] is False
    assert row["value"] == pytest.approx(0.003 / 0.12)
    assert main(["--json", "mesh", str(tmp_path), "--out", str(tmp_path / "vtk")]) == 1
    assert json.loads(capsys.readouterr().out)["error"]["kind"] == "GateFailed"
    assert not (tmp_path / "vtk").exists()


def test_hs_check_on_a_project_with_a_passing_report(tmp_path, capsys):
    _project().save(tmp_path)
    assert main(["--json", "check", str(tmp_path)]) == 0
    doc = json.loads(capsys.readouterr().out)
    assert [r["part"] for r in doc["results"] if r["name"] == "source_position"] == ["front_foil"]


def test_hs_check_on_a_report_that_names_a_missing_part(tmp_path, capsys):
    _project(part="front_fiol").save(tmp_path)
    assert main(["--json", "check", str(tmp_path)]) == 2
    error = json.loads(capsys.readouterr().out)["error"]
    assert error["kind"] == "InvalidDefinition" and error["data"]["unknown"] == ["front_fiol"]


def test_hs_new_reference_does_not_remove_a_report(tmp_path, capsys):
    (tmp_path / "import_report.json").write_text("{}")
    assert main(["new-reference", str(tmp_path)]) == 2
    assert "import_report.json" in capsys.readouterr().err
    assert (tmp_path / "import_report.json").read_text() == "{}"


def test_describe_shows_the_report(tmp_path, capsys):
    project = _project(on_surface_max_m=0.003)
    doc = hs.describe(project.craft, project.solve, project.import_report).document()
    shown = doc["import_report"]
    assert shown["kind"] == "cad"
    assert shown["sources"] == [
        {"path": "wing.step", "sha256": SHA},
        {"path": "mast.step", "sha256": "cd" * 32},
    ]
    assert shown["notes"] == ["the fuselage is not imported"]
    (row,) = shown["parts"]
    assert row["part"] == "front_foil" and row["on_surface_max_mm"] == pytest.approx(3.0)
    assert row["coverage_max_mm"] < 1e-9 and row["limit_mm"] == pytest.approx(1.2)
    assert hs.describe(project.craft, project.solve).document()["import_report"] is None
    assert "import report" not in hs.describe(project.craft, project.solve).text()
    text = hs.describe(project.craft, project.solve, project.import_report).text()
    assert "import report: cad" in text and "wing.step" in text and SHA in text
    assert "the fuselage is not imported" in text
    lines = text.splitlines()
    after = lines[lines.index("import report: cad") :]
    row_text = next(line.split() for line in after if line.strip().startswith("front_foil"))
    assert row_text[0] == "front_foil" and row_text[1] == "3" and row_text[3] == "1.2"
    project.save(tmp_path)
    assert main(["--json", "describe", str(tmp_path)]) == 0
    assert json.loads(capsys.readouterr().out)["import_report"]["kind"] == "cad"
    assert main(["describe", str(tmp_path)]) == 0
    assert "import report: cad" in capsys.readouterr().out


# Added in the fix wave of stage 1b.


def test_describe_shows_the_uncovered_distance_and_the_parts_that_the_report_does_not_name():
    project = _project(uncovered_max_m=0.004)
    shown = hs.describe(project.craft, project.solve, project.import_report).document()
    (row,) = shown["import_report"]["parts"]
    assert row["uncovered_max_mm"] == pytest.approx(4.0)
    assert shown["import_report"]["not_named"] == ["front_strut", "elevator", "rudder"]
    text = hs.describe(project.craft, project.solve, project.import_report).text()
    lines = text.splitlines()
    after = lines[lines.index("import report: cad") :]
    row_text = next(line.split() for line in after if line.strip().startswith("front_foil"))
    assert row_text[0] == "front_foil" and row_text[4] == "4"
    assert any("uncovered" in line and "not judged" in line for line in after)
    assert (
        "lifting parts that the report does not name (no source_position gate): "
        "front_strut, elevator, rudder" in text
    )


def test_a_deviation_document_without_the_uncovered_distance_loads_with_zero():
    report = _report(hs.reference_boat(), uncovered_max_m=0.0)
    doc = to_document(report)
    assert doc["deviations"][0]["uncovered_max_m"] == 0.0
    del doc["deviations"][0]["uncovered_max_m"]
    back = from_document(doc)
    assert back.deviations[0].uncovered_max_m == 0.0 and back == report
    assert identity(doc) == identity(to_document(report))
