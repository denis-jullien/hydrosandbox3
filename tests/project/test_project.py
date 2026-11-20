# tests/project/test_project.py
import hydrosandbox as hs


def test_project_folder_round_trip(tmp_path):
    v = hs.reference_boat()
    plan = hs.MeshPlan.for_vessel(v, dt_s=0.005, reference_speed_ms=6.0, speed_range_ms=(4.0, 10.0))
    # At 6 the trailing ring behind the hinge is 0.015 m: step ratio 3.3 at 10 m/s, above the limit.
    project = hs.Project(v, plan.with_(v.parts.front_foil, chordwise=5))
    project.save(tmp_path)
    assert {p.name for p in tmp_path.iterdir()} == {"vessel.json", "mesh_plan.json"}
    back = hs.Project.load(tmp_path)
    assert back.id == project.id and back.plan.of(back.vessel.parts.front_foil).chordwise == 5
    m = hs.mesh(back.vessel, back.plan)
    assert m.made_by == {"vessel": v.id, "plan": back.plan.id, "code": hs.__version__}


# Tests added after the brief: each ruling of task 11.

import json

import pytest

from hydrosandbox.errors import InvalidDefinition, MissingKeys
from hydrosandbox.project.document import identity, to_document


def _project():
    v = hs.reference_boat()
    plan = hs.MeshPlan.for_vessel(v, dt_s=0.005, reference_speed_ms=6.0, speed_range_ms=(4.0, 10.0))
    return hs.Project(v, plan)


def test_save_makes_the_folder_and_writes_sorted_documents(tmp_path):
    project = _project()
    folder = tmp_path / "a" / "b"
    project.save(str(folder))
    for name, obj in (("vessel.json", project.vessel), ("mesh_plan.json", project.plan)):
        text = (folder / name).read_text()
        assert text == json.dumps(to_document(obj), indent=1, sort_keys=True) + "\n"
    assert json.loads((folder / "vessel.json").read_text())["format"] == 1
    project.save(folder)  # an existing folder is used as it is
    assert hs.Project.load(str(folder)).id == project.id


def test_project_id_is_the_identity_of_the_two_ids():
    project = _project()
    assert project.id == identity({"vessel": project.vessel.id, "plan": project.plan.id})
    assert len(project.id) == 16
    other = hs.Project(project.vessel, project.plan.with_(project.vessel.parts.rudder, chordwise=2))
    assert other.id != project.id and other.vessel.id == project.vessel.id


def test_mesh_carries_the_vessel_id_and_made_by():
    project = _project()
    m = hs.mesh(project.vessel, project.plan)
    assert m.vessel_id == project.vessel.id
    assert m.made_by == {"vessel": project.vessel.id, "plan": project.plan.id, "code": hs.__version__}
    assert hs.mesh_unchecked(project.vessel, project.plan).vessel_id == project.vessel.id


def test_load_refuses_a_folder_with_a_missing_file(tmp_path):
    with pytest.raises(MissingKeys, match="vessel.json, mesh_plan.json") as caught:
        hs.Project.load(tmp_path / "nowhere")
    assert caught.value.data == {"folder": str(tmp_path / "nowhere"),
                                 "missing": ["vessel.json", "mesh_plan.json"]}
    _project().save(tmp_path)
    (tmp_path / "mesh_plan.json").unlink()
    with pytest.raises(MissingKeys, match="mesh_plan.json") as caught:
        hs.Project.load(tmp_path)
    assert caught.value.data["missing"] == ["mesh_plan.json"]


def test_load_refuses_a_plan_that_does_not_match_the_vessel(tmp_path):
    _project().save(tmp_path)
    path = tmp_path / "mesh_plan.json"
    doc = json.loads(path.read_text())
    doc["plans"][0][0] = "front_foyl"
    path.write_text(json.dumps(doc))
    with pytest.raises(InvalidDefinition, match="front_foyl, not a lifting part") as caught:
        hs.Project.load(tmp_path)
    assert caught.value.data["extra"] == ["front_foyl"] and caught.value.data["missing"] == ["front_foil"]
    assert caught.value.data["folder"] == str(tmp_path) and "no plan for the lifting part(s) front_foil" in str(caught.value)


def test_project_refuses_a_plan_that_does_not_match_the_vessel():
    from helpers import small

    v = hs.reference_boat()
    plan = hs.MeshPlan.for_vessel(small(), dt_s=0.005, reference_speed_ms=6.0, speed_range_ms=(4.0, 10.0))
    with pytest.raises(InvalidDefinition, match=r"plans for foil, not a lifting part.*test_project\.py:") as caught:
        hs.Project(v, plan)
    assert caught.value.data["missing"] == ["front_foil", "front_strut", "elevator", "rudder"]
    with pytest.raises(InvalidDefinition, match="plan is str, give a MeshPlan"):
        hs.Project(v, "plan")  # type: ignore[arg-type]


def test_load_names_the_file_of_a_bad_document(tmp_path):
    _project().save(tmp_path)
    path = tmp_path / "vessel.json"
    doc = json.loads(path.read_text())
    doc["parts"][0]["mass_kg"] = -1.0
    path.write_text(json.dumps(doc))
    with pytest.raises(InvalidDefinition, match=r"vessel\.json: parts\[body\]: rigid body") as caught:
        hs.Project.load(tmp_path)
    assert caught.value.data["file"] == str(path) and caught.value.data["path"] == "parts[body]"
    path.write_text("{\n  \"type\": \n")
    with pytest.raises(InvalidDefinition, match=r"vessel\.json:3: not JSON") as caught:
        hs.Project.load(tmp_path)
    assert caught.value.data["line"] == 3
    path.write_text((tmp_path / "mesh_plan.json").read_text())
    with pytest.raises(InvalidDefinition, match="a MeshPlan document, give a Vessel document"):
        hs.Project.load(tmp_path)


def test_save_refuses_a_file_in_place_of_a_folder(tmp_path):
    afile = tmp_path / "a_file"
    afile.write_text("")
    with pytest.raises(InvalidDefinition, match="is not a folder"):
        _project().save(afile)


def test_project_and_compare_are_public():
    import hydrosandbox.project as package
    from hydrosandbox.project.document import compare
    from hydrosandbox.project.project import Project

    assert hs.Project is Project and hs.compare is compare
    assert "Project" in hs.__all__ and "compare" in hs.__all__
    assert hs.project is package  # pyright: ignore[reportAttributeAccessIssue]  # a subpackage


def test_load_needs_the_format_of_the_plan_file(tmp_path):
    _project().save(tmp_path)
    path = tmp_path / "mesh_plan.json"
    doc = json.loads(path.read_text())
    assert doc["format"] == 1
    path.write_text(json.dumps({**doc, "format": 2}))
    with pytest.raises(InvalidDefinition, match=r"mesh_plan\.json: document: mesh plan document format 2") as caught:
        hs.Project.load(tmp_path)
    assert caught.value.data["file"] == str(path) and caught.value.data["expected"] == 1
    del doc["format"]
    path.write_text(json.dumps(doc))
    with pytest.raises(MissingKeys, match=r"mesh_plan\.json: document: missing field\(s\) format"):
        hs.Project.load(tmp_path)


def test_load_names_a_file_that_is_not_utf8(tmp_path):
    for name in ("vessel.json", "mesh_plan.json"):
        folder = tmp_path / name.removesuffix(".json")
        _project().save(folder)
        path = folder / name
        path.write_bytes(b"\xff\xfe")
        with pytest.raises(InvalidDefinition, match=rf"{name.replace('.', r'\.')}: not UTF-8") as caught:
            hs.Project.load(folder)
        assert caught.value.data["file"] == str(path)
