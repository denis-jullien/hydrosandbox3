# tests/project/test_project.py
import hydrosandbox as hs


def test_project_folder_round_trip(tmp_path):
    v = hs.reference_boat()
    plan = hs.Solve(dt_s=0.005, reference_speed_ms=6.0, speed_range_ms=(4.0, 10.0))
    # At 6 the trailing ring behind the hinge is 0.015 m: step ratio 3.3 at 10 m/s, above the limit.
    project = hs.Project(v, plan.with_part("front_foil", chordwise=5))
    (tmp_path / "notes.txt").write_text("kept")  # a file of another name stays
    project.save(tmp_path)
    assert {p.name for p in tmp_path.iterdir()} == {"craft.json", "solve.json", "notes.txt"}
    assert (tmp_path / "notes.txt").read_text() == "kept"
    back = hs.Project.load(tmp_path)
    assert back.id == project.id and back.solve.part(back.craft, "front_foil").chordwise == 5
    m = hs.mesh(back.craft, back.solve)
    assert m.made_by == {"shape": v.ids.shape, "mesh": back.solve.mesh_id, "code": hs.code_id()}


# Tests added after the brief: each ruling of task 11.

import json
from pathlib import Path

import pytest

from hydrosandbox.errors import InvalidDefinition, MissingKeys
from hydrosandbox.project.document import identity, to_document


def _project():
    craft = hs.reference_boat()
    solve = hs.Solve(dt_s=0.005, reference_speed_ms=6.0, speed_range_ms=(4.0, 10.0))
    return hs.Project(craft, solve)


def test_save_makes_the_folder_and_writes_sorted_documents(tmp_path):
    project = _project()
    folder = tmp_path / "a" / "b"
    project.save(str(folder))
    for name, obj in (("craft.json", project.craft), ("solve.json", project.solve)):
        text = (folder / name).read_text()
        assert text == json.dumps(to_document(obj), indent=1, sort_keys=True) + "\n"
    assert json.loads((folder / "craft.json").read_text())["format"] == 1
    project.save(folder)  # an existing folder is used as it is
    assert hs.Project.load(str(folder)).id == project.id


def test_project_id_is_the_identity_of_the_craft_id_and_the_three_solve_ids():
    project = _project()
    solve = project.solve
    assert project.id == identity({"craft": project.craft.id, "mesh": solve.mesh_id,
                                   "flow": solve.flow_id, "viscous": solve.viscous_id})
    assert len(project.id) == 16
    other = hs.Project(project.craft, project.solve.with_part("rudder", chordwise=2))
    assert other.id != project.id and other.craft.id == project.craft.id


def test_mesh_carries_the_shape_id_and_made_by():
    # Task 7 (design 6.6): a mesh records the shape id of its craft, the mesh id and the code id.
    project = _project()
    m = hs.mesh(project.craft, project.solve)
    assert m.shape_id == project.craft.ids.shape and m.code_id == hs.code_id()
    assert m.made_by == {"shape": project.craft.ids.shape, "mesh": project.solve.mesh_id,
                         "code": hs.code_id()}
    assert hs.mesh_unchecked(project.craft, project.solve).shape_id == project.craft.ids.shape


def test_load_refuses_a_folder_with_a_missing_file(tmp_path):
    with pytest.raises(MissingKeys, match="craft.json, solve.json") as caught:
        hs.Project.load(tmp_path / "nowhere")
    assert caught.value.data == {"folder": str(tmp_path / "nowhere"),
                                 "missing": ["craft.json", "solve.json"]}
    _project().save(tmp_path)
    (tmp_path / "solve.json").unlink()
    with pytest.raises(MissingKeys, match="solve.json") as caught:
        hs.Project.load(tmp_path)
    assert caught.value.data["missing"] == ["solve.json"]
    assert "form of before" not in caught.value.message


def test_load_of_an_old_folder_says_that_it_has_the_old_form(tmp_path):
    # A folder of before `hs.Solve`: `mesh_plan.json` and no `solve.json`.
    _project().save(tmp_path)
    (tmp_path / "solve.json").rename(tmp_path / "mesh_plan.json")
    with pytest.raises(MissingKeys, match="solve.json is missing") as caught:
        hs.Project.load(tmp_path)
    text = caught.value.message
    assert "form of before `hs.Solve` (mesh_plan.json)" in text and "craft file" in text


def test_load_of_a_folder_of_before_the_craft_says_that_it_has_the_old_form(tmp_path):
    # A folder of before `hs.Craft`: `vessel.json` and no `craft.json`.
    _project().save(tmp_path)
    (tmp_path / "craft.json").rename(tmp_path / "vessel.json")
    with pytest.raises(MissingKeys, match="craft.json is missing") as caught:
        hs.Project.load(tmp_path)
    text = caught.value.message
    assert "the form of before `hs.Craft` (vessel.json)" in text and "craft file" in text
    assert caught.value.data["missing"] == ["craft.json"]


def test_load_of_a_craft_file_with_frames_says_that_it_has_the_old_form(tmp_path):
    # A `craft.json` of before `hs.Joint` (Task 5): actuators as parts and a frame tree.
    _project().save(tmp_path)
    path = tmp_path / "craft.json"
    doc = json.loads(path.read_text())
    doc["frames"] = {"type": "FrameTree", "format": 1, "joints": []}
    path.write_text(json.dumps(doc))
    with pytest.raises(InvalidDefinition, match='craft document with "frames" is of the old form'
                       ) as caught:
        hs.Project.load(tmp_path)
    text = caught.value.message
    assert text.startswith(f"{path}:") and "craft file" in text
    assert caught.value.data["file"] == str(path)


def test_project_refuses_a_solve_with_tables_and_keeps_the_good_folder(tmp_path):
    from table_fixture import make_table

    project = _project()
    project.save(tmp_path)
    before = {path.name: path.read_bytes() for path in tmp_path.iterdir()}
    with pytest.raises(InvalidDefinition, match="the solve has section tables") as caught:
        hs.Project(project.craft, project.solve.with_(tables=(make_table(),))).save(tmp_path)
    text = caught.value.message
    assert "read_section_tables" in text and "project.solve.with_(tables=...)" in text
    assert "test_project.py" in text
    assert {path.name: path.read_bytes() for path in tmp_path.iterdir()} == before
    assert hs.Project.load(tmp_path).id == project.id


def test_load_refuses_a_solve_that_does_not_match_the_vessel(tmp_path):
    project = _project()
    hs.Project(project.craft, project.solve.with_part("front_foil", chordwise=5)).save(tmp_path)
    path = tmp_path / "solve.json"
    doc = json.loads(path.read_text())
    doc["parts"][0][0] = "front_foyl"
    path.write_text(json.dumps(doc))
    with pytest.raises(InvalidDefinition, match="front_foyl, not a lifting part") as caught:
        hs.Project.load(tmp_path)
    assert caught.value.data["extra"] == ["front_foyl"]
    assert caught.value.data["folder"] == str(tmp_path)


def test_project_refuses_a_solve_that_does_not_match_the_vessel():
    v = hs.reference_boat()
    plan = hs.Solve(dt_s=0.005, reference_speed_ms=6.0, speed_range_ms=(4.0, 10.0),
                    parts={"foil": hs.PartMesh(chordwise=4)})
    with pytest.raises(InvalidDefinition,
                       match=r"part meshes for foil, not a lifting part.*test_project\.py:") as caught:
        hs.Project(v, plan)
    assert caught.value.data["extra"] == ["foil"]
    # A lifting part with no counts is not a fault: it gets the counts of the rule.
    hs.Project(v, hs.Solve(dt_s=0.005, reference_speed_ms=6.0, speed_range_ms=(4.0, 10.0)))
    with pytest.raises(InvalidDefinition, match="solve is str, give a Solve"):
        hs.Project(v, "plan")  # type: ignore[arg-type]


def test_load_names_the_file_of_a_bad_document(tmp_path):
    _project().save(tmp_path)
    path = tmp_path / "craft.json"
    doc = json.loads(path.read_text())
    doc["body"]["mass_kg"] = -1.0
    path.write_text(json.dumps(doc))
    with pytest.raises(InvalidDefinition, match=r"craft\.json: body: body: mass_kg") as caught:
        hs.Project.load(tmp_path)
    assert caught.value.data["file"] == str(path) and caught.value.data["path"] == "body"
    path.write_text("{\n  \"type\": \n")
    with pytest.raises(InvalidDefinition, match=r"craft\.json:3: not JSON") as caught:
        hs.Project.load(tmp_path)
    assert caught.value.data["line"] == 3
    path.write_text((tmp_path / "solve.json").read_text())
    with pytest.raises(InvalidDefinition, match="a Solve document, give a Craft document"):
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


def test_load_needs_the_format_of_the_solve_file(tmp_path):
    _project().save(tmp_path)
    path = tmp_path / "solve.json"
    doc = json.loads(path.read_text())
    assert doc["format"] == 1
    path.write_text(json.dumps({**doc, "format": 2}))
    with pytest.raises(InvalidDefinition, match=r"solve\.json: document: solve document format 2") as caught:
        hs.Project.load(tmp_path)
    assert caught.value.data["file"] == str(path) and caught.value.data["expected"] == 1
    del doc["format"]
    path.write_text(json.dumps(doc))
    with pytest.raises(MissingKeys, match=r"solve\.json: document: missing field\(s\) format"):
        hs.Project.load(tmp_path)


def test_load_names_a_file_that_is_not_utf8(tmp_path):
    for name in ("craft.json", "solve.json"):
        folder = tmp_path / name.removesuffix(".json")
        _project().save(folder)
        path = folder / name
        path.write_bytes(b"\xff\xfe")
        with pytest.raises(InvalidDefinition, match=rf"{name.replace('.', r'\.')}: not UTF-8") as caught:
            hs.Project.load(folder)
        assert caught.value.data["file"] == str(path)


# Added in the fix wave: a small document fuzz (review recommendation). One wrong value in each
# field shape of the reference vessel document (the four wrong values in turn) gives an HsError
# through Project.load, or loads; never another exception.

def _shapes(node, path=(), shape=()):
    """(path, shape) of each field: the shape names a list item by the type of its record, so
    the sections of a foil and the joints of the tree are reached. A list of values (airfoil
    points, a vector) gives its first item only."""
    if isinstance(node, dict):
        for key, value in node.items():
            if key != "declared_at":
                yield (*path, key), (*shape, key)
                yield from _shapes(value, (*path, key), (*shape, key))
    elif isinstance(node, list):
        for index, item in enumerate(node if node and isinstance(node[0], dict) else node[:1]):
            kind = item.get("type", "#") if isinstance(item, dict) else "#"
            yield (*path, index), (*shape, kind)
            yield from _shapes(item, (*path, index), (*shape, kind))


def test_a_wrong_value_in_any_field_gives_an_hs_error_and_no_other_exception(tmp_path):
    import json

    from hydrosandbox.errors import HsError
    v = hs.reference_boat()
    plan = hs.Solve(dt_s=0.005, reference_speed_ms=6.0, speed_range_ms=(4.0, 10.0))
    hs.Project(v, plan).save(tmp_path)
    base = json.loads((tmp_path / "craft.json").read_text())
    paths = list({shape: path for path, shape in _shapes(base)}.values())
    wrong = [None, True, "x", {"type": "Frame", "name": "body"}]
    refused = 0
    for k, path in enumerate(paths):
        doc = json.loads(json.dumps(base))
        node = doc
        for key in path[:-1]:
            node = node[key]
        node[path[-1]] = wrong[k % len(wrong)]
        (tmp_path / "craft.json").write_text(json.dumps(doc))
        try:
            hs.Project.load(tmp_path)
        except HsError:
            refused += 1
    assert len(paths) > 100 and refused > 0.9 * len(paths)


# Stage 3, Task 2: the new fields (the shape source of a part, `span_m` of a flap, the sampling
# settings of a solve) are left out of a document at their default value. So each saved craft of
# today is byte-equal after a load and a save (ruling W6 of the stage 3 plan).

_SAVED = ("tests/data/crafts/minipoc_typed", "tests/data/crafts/kitefoil_typed",
          "vessels/minipoc/project", "vessels/kitefoil/project")


@pytest.mark.parametrize("folder", _SAVED)
def test_a_saved_craft_of_today_is_byte_equal_after_a_load_and_a_save(folder, tmp_path):
    saved = Path(__file__).resolve().parents[2] / folder
    # A save stands beside the outside files of its craft (`Project.save`): the assets of a
    # craft file are linked beside the new project folder.
    assets = saved.parent / "assets"
    if assets.is_dir():
        (tmp_path / "assets").symlink_to(assets)
    hs.Project.load(saved).save(tmp_path / "project")
    for name in ("craft.json", "solve.json"):
        assert (tmp_path / "project" / name).read_bytes() == (saved / name).read_bytes(), name


def test_the_hint_of_a_missing_file_names_the_folder_also_for_a_path_with_dot_dot():
    # Review N5 of the Task 9b re-review: "../shared/wing.step" gave "read from a folder".
    from hydrosandbox._site import files_from_hint

    assert "was read from /a/b. A saved project" in files_from_hint(
        "assets/wing.step", "/a/b/assets/wing.step")
    assert "was read from a folder 1 level(s) below /a. A saved" in files_from_hint(
        "../shared/wing.step", "/a/shared/wing.step")
    assert "was read from a folder 2 level(s) below /a. A saved" in files_from_hint(
        "../../x.step", "/a/x.step")
    assert "was read from a folder. A saved" in files_from_hint("a/../b.step", "/q/b.step")
    assert files_from_hint("/abs/x.step", "/abs/x.step") == ""
