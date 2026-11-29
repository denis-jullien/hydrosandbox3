# tests/reference/test_rhino_reference.py
"""A Rhino file (`.3dm`) as a reference (design 7.3 of the studio workbench): `hs.reference.read`
through `hydrosandbox.reference.rhino`. Each test makes its file in `tmp_path` with rhino3dm
(`tests/rhino_files.py`); no test reads a large file."""

import importlib
import shutil
from pathlib import Path
from typing import Any

import numpy as np
import pytest

r: Any = importlib.import_module("rhino3dm")  # its stubs miss calls that it has
import rhino_files as rf

import hydrosandbox as hs
from hydrosandbox import rhino
from hydrosandbox.cad import AxesMap
from hydrosandbox.cli import main
from hydrosandbox.errors import HsError, OverBudget, UnitMismatch
from hydrosandbox.reference import ReferenceSpec, read, reader, stl
from hydrosandbox.reference import rhino as rhino_reference
from hydrosandbox.store import Store

ROOT = Path(__file__).resolve().parents[2]
BODY_AS_FILE = AxesMap(forward="+x", starboard="+y", down="+z", origin=(0.0, 0.0, 0.0))
TRIANGLE = [(0, 0, 0), (1, 0, 0), (0, 1, 0)]


def _spec(path, *, unit="mm", axes=BODY_AS_FILE, deflection_mm=None, match=None, name="ref"):
    deflection_m = None if deflection_mm is None else deflection_mm * 1e-3
    return ReferenceSpec(name, Path(path), unit, axes, True, match or {}, deflection_m)


def _of(ref, name):
    group = next(g for g in ref.groups if g.name == name)
    return slice(group.first, group.first + group.count)


def _largest_sag(ref, *, radius_m, steps=8):
    """The largest distance (m), inside the triangles, from the cylinder of axis x and
    `radius_m`."""
    weights = np.array([(i, j, steps - i - j) for i in range(steps + 1)
                        for j in range(steps + 1 - i)], dtype=float) / steps
    inner = np.einsum("kc,mcd->mkd", weights, ref.points[ref.triangles]).reshape(-1, 3)
    return float(np.abs(radius_m - np.hypot(inner[:, 1], inner[:, 2])).max())


def _cylinder_file(path, *, name="skin", layer_name="wing", stored=False):
    made = rf.model()
    wing = rf.layer(made, layer_name)
    made.Objects.AddBrep(rf.whole_brep(rf.quarter_cylinder(radius_mm=100.0, length_mm=200.0)),
                         rf.attributes(name, wing))
    rf.write(made, path)
    return rf.add_stored_meshes(path, {name}) if stored else path


def test_a_whole_surface_with_no_stored_mesh_is_evaluated(tmp_path):
    # a quarter cylinder of radius 100 mm, length 200 mm, as one NURBS surface, no mesh, layer
    # "wing"
    path = _cylinder_file(tmp_path / "wing.3dm")
    ref = read(_spec(path, unit="mm", axes=BODY_AS_FILE, deflection_mm=0.05))
    r_m = np.hypot(ref.points[:, 1], ref.points[:, 2])
    assert np.abs(r_m - 0.100).max() < 1e-9                       # the points are on the surface
    assert _largest_sag(ref, radius_m=0.100) < 0.05e-3              # the triangles are within it
    assert ref.groups[0].layer == ("wing",)
    assert ref.groups[0].name == "skin" and ref.groups[0].faces == 1
    assert ref.groups[0].faces_with_no_triangles == 0
    assert ref.deflection_m == pytest.approx(0.05e-3)
    assert any("1 faces were made into" in note and "0.05 mm" in note for note in ref.notes)
    assert ref.points[:, 0].max() == pytest.approx(0.2)


def test_the_default_deflection_comes_from_the_size_of_the_objects(tmp_path):
    path = _cylinder_file(tmp_path / "wing.3dm")
    ref = read(_spec(path))
    # The box of the surface is 200 x 100 x 100 mm: 5e-4 of 200 mm is 0.1 mm.
    assert ref.deflection_m == pytest.approx(0.1e-3)
    assert 0.1e-3 / 8 < _largest_sag(ref, radius_m=0.100) < 0.1e-3  # one step finer is /4


def test_a_mesh_object_is_read_with_its_name_and_layer(tmp_path):
    made = rf.model("m")
    hull = rf.layer(made, "hull", colour=(10, 20, 30))
    plate = rf.mesh([(0, 0, 0), (2, 0, 0), (2, 1, 0), (0, 1, 0)], [(0, 1, 2, 3)])
    made.Objects.AddMesh(plate, rf.attributes("deck", hull))
    path = rf.write(made, tmp_path / "deck.3dm")
    axes = AxesMap(forward="+x", starboard="-y", down="-z", origin=(1.0, 0.0, 0.0))
    ref = read(_spec(path, unit="m", axes=axes))
    (group,) = ref.groups
    assert (group.name, group.layer, group.colour, group.visible) == (
        "deck", ("hull",), (10, 20, 30), True)
    assert (group.first, group.count, group.faces, group.faces_with_no_triangles) == (0, 2, 0, 0)
    np.testing.assert_allclose(ref.points, [[-1, 0, 0], [1, 0, 0], [1, -1, 0], [-1, -1, 0]],
                               atol=1e-15)
    np.testing.assert_array_equal(ref.triangles, [[0, 1, 2], [0, 2, 3]])
    assert ref.deflection_m is None and ref.notes == ()


def test_a_hidden_layer_gives_groups_that_are_not_visible(tmp_path):
    made = rf.model()
    boat = rf.layer(made, "boat")
    off = rf.layer(made, "off", parent=boat, visible=False)
    shown = rf.layer(made, "shown", parent=boat)
    triangle = rf.mesh(TRIANGLE, [(0, 1, 2)])
    made.Objects.AddMesh(triangle, rf.attributes("a", off))
    made.Objects.AddMesh(triangle, rf.attributes("b", shown))
    made.Objects.AddMesh(triangle, rf.attributes("c", shown, visible=False))
    path = rf.write(made, tmp_path / "layers.3dm")
    ref = read(_spec(path))
    assert [(g.name, g.layer, g.visible) for g in ref.groups] == [
        ("a", ("boat", "off"), False), ("b", ("boat", "shown"), True),
        ("c", ("boat", "shown"), False)]
    assert len(ref.triangles) == 3                                 # hidden objects are read too


def test_a_trimmed_face_with_no_mesh_is_a_note(tmp_path):
    made = rf.model()
    made.Objects.AddBrep(rf.trimmed_disc(), rf.attributes("lid"))
    made.Objects.AddMesh(rf.mesh(TRIANGLE, [(0, 1, 2)]), rf.attributes("tag"))
    path = rf.write(made, tmp_path / "lid.3dm")
    ref = read(_spec(path))
    assert [(g.name, g.count, g.faces, g.faces_with_no_triangles) for g in ref.groups] == [
        ("lid", 0, 1, 1), ("tag", 1, 0, 0)]
    assert [note for note in ref.notes if "lid" in note] == [
        ("group lid: 1 of 1 faces are trimmed and the file has no mesh for them: they give no "
         "triangles")]
    assert ref.deflection_m is None
    # With a stored mesh, the trimmed face has triangles and no note.
    rf.add_stored_meshes(path, {"lid"})
    ref = read(_spec(path))
    lid = ref.groups[0]
    assert (lid.name, lid.count, lid.faces_with_no_triangles) == ("lid", 2, 0)
    assert not any("lid" in note for note in ref.notes)
    # A mesh with no face gives an empty group and a note.
    made = rf.model()
    made.Objects.AddMesh(rf.mesh(TRIANGLE, []), rf.attributes("nothing"))
    made.Objects.AddMesh(rf.mesh(TRIANGLE, [(0, 1, 2)]), rf.attributes("tag"))
    ref = read(_spec(rf.write(made, tmp_path / "nothing.3dm")))
    assert [(g.name, g.count) for g in ref.groups] == [("nothing", 0), ("tag", 1)]
    assert ref.notes == ("group nothing: the Mesh has no triangle in the file",)
    # A file with no triangle at all is an error.
    made = rf.model()
    made.Objects.AddBrep(rf.trimmed_disc(), rf.attributes("lid"))
    with pytest.raises(HsError, match="no triangle"):
        read(_spec(rf.write(made, tmp_path / "empty.3dm")))


def test_the_budget_holds_for_a_rhino_file(tmp_path, monkeypatch):
    made = rf.model()
    top = rf.layer(made, "top")
    low = rf.layer(made, "low", visible=False)
    grid = rf.mesh([(x, y, 0) for y in range(3) for x in range(3)],
                   [(0, 1, 4, 3), (1, 2, 5, 4), (3, 4, 7, 6), (4, 5, 8, 7)])   # 8 triangles
    made.Objects.AddMesh(grid, rf.attributes("first", top))
    made.Objects.AddMesh(grid, rf.attributes("second", low))
    made.Objects.AddMesh(grid, rf.attributes("third", low))
    path = rf.write(made, tmp_path / "grids.3dm")

    def no_arrays(*args, **kwargs):
        raise AssertionError("the arrays were made")

    monkeypatch.setattr(rhino.RhinoObject, "stored_mesh", no_arrays)
    monkeypatch.setattr(rhino.RhinoFace, "stored_mesh", no_arrays)
    with pytest.raises(OverBudget) as error:
        read(_spec(path), budget=10)
    data = error.value.data
    assert (data["count"], data["budget"], data["group"], data["total"]) == (16, 10, "second", 24)
    assert data["layers"] == {"top": 8, "low": 16} and data["hidden_layers"] == ["low"]
    message = error.value.message
    assert "pass the budget of 10 triangles at the group second (16 triangles to there)" in message
    assert "each top layer of the whole file, hidden layers too" in message
    assert "low 16 (hidden); top 8 (all: 24)" in message and "smaller" in message
    monkeypatch.undo()
    assert len(read(_spec(path), budget=24).triangles) == 24


def test_an_evaluated_face_is_refused_before_its_points(tmp_path, monkeypatch):
    path = _cylinder_file(tmp_path / "wing.3dm")
    calls = []
    evaluate = rhino._surface_points

    def counted(surface, us, vs):
        calls.append(len(us) * len(vs))
        return evaluate(surface, us, vs)

    monkeypatch.setattr(rhino, "_surface_points", counted)
    # 2 x 4 cells (16 triangles) pass; 2 x 8 (32) is over 20 and its triangles are not made.
    with pytest.raises(OverBudget) as error:
        read(_spec(path, deflection_mm=0.05), budget=20)
    data = error.value.data
    assert (data["count"], data["budget"], data["limit"], data["group"]) == (32, 20, 20, "skin")
    assert data["grid_deflection_m"] == pytest.approx(0.05e-3)
    assert "face 0 of the group skin" in error.value.message
    assert "rest of the budget" in error.value.message
    # The points of the 2 x 8 grid were evaluated as the sag middles of the 2 x 4 grid (10, 12,
    # 8); the sag middles of the 2 x 8 grid are not.
    assert calls == [9, 6, 6, 4, 10, 12, 8]
    # The face limit of the reader (kernel.FACE_BUDGET) is the limit when it is the smaller.
    monkeypatch.setattr(reader.kernel, "FACE_BUDGET", 12)
    with pytest.raises(OverBudget) as error:
        read(_spec(path, deflection_mm=0.05))
    assert (error.value.data["count"], error.value.data["limit"]) == (16, 12)
    assert "budget of 12 for one face" in error.value.message


def test_the_unit_of_the_file_must_be_the_unit_of_the_spec(tmp_path):
    path = _cylinder_file(tmp_path / "wing.3dm")
    with pytest.raises(UnitMismatch) as error:
        read(_spec(path, unit="m"))
    assert error.value.data == {"file": str(path), "file_unit": "mm", "unit": "m",
                                "factor": 1000.0}
    assert error.value.message.endswith(
        "the unit of its model is mm, but the reference gives unit: m (each distance would be "
        "1000 times too large): write unit: mm")
    inch = rf.write(rf.model("inch"), tmp_path / "inch.3dm")
    with pytest.raises(UnitMismatch) as error:
        read(_spec(inch, unit="mm"))
    assert "(each distance would be 25.4 times too small): write unit: inch" in (
        error.value.message)
    assert error.value.data["factor"] == pytest.approx(1.0 / 25.4)
    centimetres = rf.write(rf.model("cm"), tmp_path / "cm.3dm")
    with pytest.raises(UnitMismatch) as error:
        read(_spec(centimetres))
    assert error.value.message.endswith(
        "the unit of its model is centimeters; a reference takes the unit mm, m, inch: save the "
        "model in one of them in Rhino")
    assert "factor" not in error.value.data
    made = rf.model("none")
    made.Objects.AddMesh(rf.mesh(TRIANGLE, [(0, 1, 2)]), rf.attributes("t"))
    ref = read(_spec(rf.write(made, tmp_path / "none.3dm"), unit="inch"))
    assert ref.notes[0] == "the file gives no unit: it is read in the unit of the reference, inch"
    np.testing.assert_allclose(ref.points[1], [0.0254, 0.0, 0.0])


def test_an_extrusion_uses_its_stored_mesh_else_its_faces(tmp_path):
    made = rf.model()
    made.Objects.AddExtrusion(r.Extrusion.Create(r.Circle(20.0).ToNurbsCurve(), 30.0, True),
                              rf.attributes("strut"))
    path = rf.write(made, tmp_path / "strut.3dm")
    ref = read(_spec(path, deflection_mm=0.05))
    (group,) = ref.groups
    assert (group.faces, group.faces_with_no_triangles) == (3, 2)  # the wall; not the two caps
    radius_m = np.hypot(ref.points[:, 0], ref.points[:, 1])
    assert np.abs(radius_m - 0.020).max() < 1e-9
    assert ref.points[:, 2].min() == pytest.approx(0.0) and ref.points[:, 2].max() == (
        pytest.approx(0.030))
    rf.add_stored_meshes(path, {"strut"})
    ref = read(_spec(path, deflection_mm=0.05))
    assert (len(ref.triangles), ref.groups[0].faces_with_no_triangles) == (2, 0)
    # In `match`: its faces again, not its stored mesh.
    ref = read(_spec(path, deflection_mm=0.05, match={"front_strut": ("strut",)}))
    assert len(ref.triangles) > 2 and ref.groups[0].faces_with_no_triangles == 2
    assert ref.groups[0].faces_evaluated == 1
    assert ref.notes[0] == (
        "group strut is in match: its whole faces are made from their exact surface; its 2 "
        "trimmed faces (the caps) give no triangles, because the stored mesh of the extrusion is "
        "not used (it cannot be split by face)")


def test_names_of_objects_with_no_name_and_repeated_names(tmp_path):
    made = rf.model()
    hull = rf.layer(made, "hull")
    deck = rf.layer(made, "deck", parent=hull)
    triangle = rf.mesh(TRIANGLE, [(0, 1, 2)])
    for name, where in (("", hull), ("wing", hull), ("", deck), ("wing", deck), ("", hull),
                        ("hull_1", deck)):
        made.Objects.AddMesh(triangle, rf.attributes(name, where))
    ref = read(_spec(rf.write(made, tmp_path / "names.3dm")))
    assert [g.name for g in ref.groups] == ["hull_1", "wing", "deck_1", "wing#2", "hull_2",
                                            "hull_1#2"]
    assert ref.notes == (("3 of 6 objects have no name in the file; their groups have the name "
                          "of their block or of their layer: hull_1, deck_1, hull_2"),)


def test_a_face_of_a_match_group_is_evaluated_even_with_a_stored_mesh(tmp_path):
    made = rf.model()
    for name in ("wing", "strut"):
        made.Objects.AddBrep(rf.whole_brep(rf.quarter_cylinder(radius_mm=100.0, length_mm=200.0)),
                             rf.attributes(name))
    path = rf.add_stored_meshes(rf.write(made, tmp_path / "two.3dm"), {"wing", "strut"})
    plain = read(_spec(path, deflection_mm=0.05))
    assert [g.count for g in plain.groups] == [2, 2]                # the coarse stored meshes
    assert plain.deflection_m is None
    ref = read(_spec(path, deflection_mm=0.05, match={"front_foil": ("wing",)}))
    wing, strut = ref.groups
    assert wing.count > 2 and strut.count == 2
    inner = ref.points[ref.triangles[_of(ref, "wing")]].reshape(-1, 3)
    assert np.abs(np.hypot(inner[:, 1], inner[:, 2]) - 0.100).max() < 1e-9
    assert ref.deflection_m == pytest.approx(0.05e-3)


def test_a_block_instance_is_read_with_its_transform(tmp_path):
    made = rf.model()
    parts = rf.layer(made, "parts")
    triangle = rf.mesh(TRIANGLE, [(0, 1, 2)])
    bolt = made.InstanceDefinitions.Add("bolt", "", "", "", r.Point3d(0, 0, 0), (triangle,),
                                        (rf.attributes(""),))
    for x in (100.0, 200.0):
        made.Objects.AddInstanceObject(
            r.InstanceReference(made.InstanceDefinitions[bolt].Id,
                                r.Transform.Translation(x, 0.0, 0.0)),
            rf.attributes("", parts))
    made.Objects.AddCurve(r.LineCurve(r.Point3d(0, 0, 0), r.Point3d(1, 0, 0)),
                          rf.attributes("axis"))
    made.Objects.AddPoint(r.Point3d(0, 0, 0), rf.attributes("datum"))
    ref = read(_spec(rf.write(made, tmp_path / "bolts.3dm")))
    assert [(g.name, g.layer, g.count) for g in ref.groups] == [
        ("bolt", ("parts",), 1), ("bolt#2", ("parts",), 1)]
    np.testing.assert_allclose(ref.points[ref.triangles[1]], [[0.2, 0, 0], [0.201, 0, 0],
                                                              [0.2, 0.001, 0]])
    assert ref.notes[-1] == "objects that are not a mesh or a surface are not read: 1 Curve, " \
                            "1 Point"


def test_a_rhino_reference_is_kept_and_not_read_again(tmp_path, monkeypatch):
    path = _cylinder_file(tmp_path / "wing.3dm")
    first = read(_spec(path, deflection_mm=0.5), store=Store(tmp_path / "kept"))

    def no_read(*args, **kwargs):
        raise AssertionError("the file was read again")

    monkeypatch.setattr(rhino_reference, "open_file", no_read)
    again = read(_spec(path, deflection_mm=0.5, name="other"), store=Store(tmp_path / "kept"))
    np.testing.assert_array_equal(again.points, first.points)
    np.testing.assert_array_equal(again.triangles, first.triangles)
    assert again.groups == first.groups and again.notes == first.notes
    assert again.groups[0].layer == ("wing",) and again.deflection_m == pytest.approx(0.5e-3)
    with pytest.raises(AssertionError, match="read again"):        # another deflection
        read(_spec(path, deflection_mm=0.25), store=Store(tmp_path / "kept"))


def test_a_unit_mismatch_is_placed_at_the_unit_key(tmp_path):
    folder = tmp_path / "twin"
    shutil.copytree(ROOT / "tests" / "craft" / "data" / "twin", folder)
    path = _cylinder_file(tmp_path / "wing.3dm")
    top = folder / "twin.yaml"
    top.write_text(top.read_text() + "\naxes:\n  cad:\n    forward: +x\n    starboard: +y\n"
                   "    down: +z\n    origin_m: [0.0, 0.0, 0.0]\n\nreferences:\n  ref:\n"
                   f"    file: {path}\n    unit: m\n    axes: cad\n")
    craft = hs.craft.load(top, costly="kept")
    with pytest.raises(UnitMismatch) as error:
        hs.craft.reference(craft, "ref")
    line = top.read_text().splitlines().index("    unit: m") + 1
    assert (error.value.data["line"], error.value.data["path"]) == (line, ["references", "ref",
                                                                           "unit"])
    assert error.value.message.startswith(f"{top}:{line}: references.ref.unit: Rhino file ")


def test_a_change_of_the_match_groups_reads_a_rhino_file_again(tmp_path, monkeypatch):
    # The groups that `match` names choose the faces made from their exact surface: they are in
    # the key of a Rhino file; the names of the parts are not.
    path = _cylinder_file(tmp_path / "wing.3dm", stored=True)
    opened = []
    real = rhino_reference.open_file

    def counted(*args, **kwargs):
        opened.append(args[0])
        return real(*args, **kwargs)

    monkeypatch.setattr(rhino_reference, "open_file", counted)
    store = Store(tmp_path / "kept")
    matched = {"front_foil": ("skin",)}
    plain = read(_spec(path, deflection_mm=0.05), store=store)
    assert (len(plain.triangles), plain.groups[0].faces_evaluated, len(opened)) == (2, 0, 1)
    fine = read(_spec(path, deflection_mm=0.05, match=matched), store=store)
    assert (len(fine.triangles), fine.groups[0].faces_evaluated, len(opened)) == (128, 1, 2)
    again = read(_spec(path, deflection_mm=0.05), store=Store(tmp_path / "kept"))
    assert (len(again.triangles), len(opened)) == (2, 2)          # from the store, not stale
    again = read(_spec(path, deflection_mm=0.05, match=matched), store=Store(tmp_path / "kept"))
    assert (len(again.triangles), len(opened)) == (128, 2)
    # Another part matched to the same group, or an empty list beside it: the same key.
    other = {"rudder": ("skin",), "pod": ()}
    again = read(_spec(path, deflection_mm=0.05, match=other), store=store)
    assert (len(again.triangles), len(opened)) == (128, 2)
    assert reader.key(_spec(path, match=matched), 10) == reader.key(_spec(path, match=other), 10)
    assert reader.key(_spec(path, match=matched), 10) != reader.key(_spec(path), 10)


def test_match_is_not_in_the_key_of_an_stl(tmp_path, monkeypatch):
    path = tmp_path / "plate.stl"
    path.write_text("solid plate\n  facet normal 0 0 1\n    outer loop\n"
                    "      vertex 0 0 0\n      vertex 1 0 0\n      vertex 0 1 0\n"
                    "    endloop\n  endfacet\nendsolid plate\n")
    store = Store(tmp_path / "kept")
    first = read(_spec(path), store=store)

    def no_read(*args, **kwargs):
        raise AssertionError("the file was read again")

    monkeypatch.setattr(stl, "read", no_read)
    again = read(_spec(path, match={"front_foil": ("plate",)}), store=store)
    np.testing.assert_array_equal(again.points, first.points)


def test_hs_references_and_hs_distance_say_which_faces_are_evaluated(tmp_path, capsys):
    folder = tmp_path / "twin"
    shutil.copytree(ROOT / "tests" / "craft" / "data" / "twin", folder)
    made = rf.model()
    made.Objects.AddBrep(rf.whole_brep(rf.quarter_cylinder()), rf.attributes("skin"))
    made.Objects.AddBrep(rf.whole_brep(rf.quarter_cylinder()), rf.attributes("other"))
    made.Objects.AddMesh(rf.mesh(TRIANGLE, [(0, 1, 2)]), rf.attributes("tag"))
    path = rf.add_stored_meshes(rf.write(made, tmp_path / "wing.3dm"), {"skin", "other"})
    top = folder / "twin.yaml"
    base = top.read_text() + ("\naxes:\n  cad:\n    forward: +x\n    starboard: +y\n"
                              "    down: +z\n    origin_m: [0.0, 0.0, 0.0]\n\nreferences:\n"
                              f"  ref:\n    file: {path}\n    unit: mm\n    axes: cad\n"
                              "    deflection_mm: 0.05\n")
    top.write_text(base)
    assert main(["references", str(top)]) == 0
    out = capsys.readouterr().out
    assert ("  deflection: none: the meshes stored in the file for 2 faces and 1 mesh objects"
            in out.splitlines())
    top.write_text(base + "    match:\n      front_foil: [skin]\n")
    assert main(["references", str(top)]) == 0
    out = capsys.readouterr().out
    assert ("  deflection: 0.05 mm for 1 faces made from their exact surface; the meshes stored "
            "in the file for 1 faces and 1 mesh objects" in out.splitlines())
    assert main(["distance", str(top)]) == 0
    out = capsys.readouterr().out
    assert ("  ref: 1 faces within 0.05 mm of the CAD surface (deflection); for the other faces "
            "the meshes that the file stored: their distance to the surface is not known"
            in out.splitlines())
