# tests/test_rhino.py
"""`hydrosandbox.rhino`: the one module that imports rhino3dm. Each test makes its file in
`tmp_path` with rhino3dm (`tests/rhino_files.py`) or with `rhino.new_file`."""

import importlib
import math
import uuid
from typing import Any

import numpy as np
import pytest

r: Any = importlib.import_module("rhino3dm")  # its stubs miss calls that it has
import rhino_files as rf

from hydrosandbox import rhino
from hydrosandbox.errors import InvalidDefinition, OverBudget

SITE = "test"


def _objects(path):
    return list(rhino.open_file(path, SITE).objects())


def _faces(path):
    return {item.name: list(item.faces()) for item in _objects(path)}


def _stored(item):
    """The stored mesh of an object or a face; it must have one."""
    arrays = item.stored_mesh()
    assert arrays is not None
    return arrays


def _sample_triangles(points, triangles, steps=8):
    """Points of each triangle on a barycentric grid with `steps` steps on a side."""
    weights = np.array([(i, j, steps - i - j) for i in range(steps + 1)
                        for j in range(steps + 1 - i)], dtype=float) / steps
    corners = points[triangles]                                   # (m, 3, 3)
    return np.einsum("kc,mcd->mkd", weights, corners).reshape(-1, 3)


# Whole surface


def test_a_whole_surface_and_trimmed_faces(tmp_path):
    made = rf.model()
    add = made.Objects.AddBrep
    add(rf.whole_brep(rf.quarter_cylinder()), rf.attributes("quarter"))
    add(rf.trimmed_disc(), rf.attributes("disc"))
    add(rf.rectangle_plane(), rf.attributes("rectangle"))
    add(r.Brep.CreateFromCylinder(r.Cylinder(r.Circle(30.0), 50.0), True, True),
        rf.attributes("can"))
    add(r.Brep.CreateFromSphere(r.Sphere(r.Point3d(0.0, 0.0, 0.0), 10.0)),
        rf.attributes("ball"))
    faces = _faces(rf.write(made, tmp_path / "faces.3dm"))
    whole = {name: [face.is_whole_surface for face in items] for name, items in faces.items()}
    assert whole == {"quarter": [True], "disc": [False], "rectangle": [True],
                     "can": [True, False, False], "ball": [True]}


def test_a_trimmed_face_is_not_evaluated(tmp_path):
    made = rf.model()
    made.Objects.AddBrep(rf.trimmed_disc(), rf.attributes("disc"))
    (face,) = _faces(rf.write(made, tmp_path / "disc.3dm"))["disc"]
    with pytest.raises(InvalidDefinition, match="not its whole surface"):
        face.evaluate(0.1, 1000)


# Evaluate


@pytest.mark.parametrize("deflection_mm", [1.0, 0.05])
def test_evaluate_gives_points_of_the_surface_within_the_deflection(tmp_path, deflection_mm):
    made = rf.model()
    made.Objects.AddBrep(rf.whole_brep(rf.quarter_cylinder(radius_mm=100.0, length_mm=200.0)), rf.attributes("q"))
    (face,) = _faces(rf.write(made, tmp_path / "q.3dm"))["q"]
    points, triangles = face.evaluate(deflection_mm, 500_000)
    radius_mm = np.hypot(points[:, 1], points[:, 2])
    assert np.abs(radius_mm - 100.0).max() < 1e-9                    # on the surface
    assert points[:, 0].min() == 0.0 and points[:, 0].max() == pytest.approx(200.0, abs=1e-12)
    assert points[:, 1].min() >= -1e-12 and points[:, 2].min() >= -1e-12
    inner = _sample_triangles(points, triangles)
    sag_mm = 100.0 - np.hypot(inner[:, 1], inner[:, 2])
    assert sag_mm.max() < deflection_mm                           # within the deflection
    assert sag_mm.max() > deflection_mm / 8                             # and not far finer
    assert triangles.dtype == np.int64 and triangles.shape[1] == 3
    # The grid: u (along x, straight) keeps its 2 first cells; v doubles.
    assert len(points) == 3 * (len(triangles) // 4 + 1)
    assert math.log2(len(triangles) // 4) % 1 == 0
    # The normals point out of the cylinder (the face is not reversed).
    a, b, c = (points[triangles[:, k]] for k in range(3))
    normals = np.cross(b - a, c - a)
    centre = (a + b + c) / 3.0
    outward = np.einsum("md,md->m", normals[:, 1:], centre[:, 1:])
    assert (outward > 0).all() or (outward < 0).all()


def test_evaluate_refuses_a_grid_over_the_largest_count_before_its_points(tmp_path,
                                                                           monkeypatch):
    made = rf.model()
    made.Objects.AddBrep(rf.whole_brep(rf.quarter_cylinder()), rf.attributes("q"))
    (face,) = _faces(rf.write(made, tmp_path / "q.3dm"))["q"]
    calls = []
    evaluate = rhino._surface_points

    def counted(surface, us, vs):
        calls.append((len(us), len(vs)))
        return evaluate(surface, us, vs)

    monkeypatch.setattr(rhino, "_surface_points", counted)
    # 2 x 2 cells (8 triangles), then 2 x 4 (16), then 2 x 8 (32) is over 20.
    with pytest.raises(OverBudget) as error:
        face.evaluate(0.05, 20)
    assert error.value.data == {"count": 32, "budget": 20, "face": 0, "cells": [2, 8]}
    # The points of the 2 x 8 grid were evaluated as the sag middles of the 2 x 4 grid; the sag
    # middles of the 2 x 8 grid are not, and its triangles are not made.
    assert max(v for _, v in calls) == 5
    assert sum(u * v for u, v in calls) == 9 + 6 + 6 + 4 + 10 + 12 + 8
    calls.clear()
    with pytest.raises(OverBudget) as error:                       # the first grid is over
        face.evaluate(0.05, 7)
    assert error.value.data["count"] == 8 and calls == []


def test_an_uneven_parameter_stays_within_the_deflection(tmp_path):
    made = rf.model()
    made.Objects.AddBrep(rf.whole_brep(rf.quarter_cylinder(bunch=10.0)), rf.attributes("q"))
    (face,) = _faces(rf.write(made, tmp_path / "q.3dm"))["q"]
    # The parameter is uneven: half of the v range covers far less than half of the arc.
    middle = face._face.PointAt(0.0, 0.5)
    assert abs(np.degrees(np.arctan2(middle.Z, middle.Y)) - 45.0) > 30.0
    for deflection_mm in (1.0, 0.1):
        points, triangles = face.evaluate(deflection_mm, 500_000)
        assert np.abs(np.hypot(points[:, 1], points[:, 2]) - 100.0).max() < 1e-9
        inner = _sample_triangles(points, triangles)
        sag_mm = 100.0 - np.hypot(inner[:, 1], inner[:, 2])
        assert 0.0 < sag_mm.max() < deflection_mm
        assert np.degrees(np.arctan2(points[:, 2], points[:, 1])).max() == pytest.approx(90.0)


def test_a_pole_gives_no_degenerate_triangle(tmp_path):
    made = rf.model()
    made.Objects.AddBrep(r.Brep.CreateFromSphere(r.Sphere(r.Point3d(0.0, 0.0, 0.0), 10.0)),
                         rf.attributes("ball"))
    (face,) = _faces(rf.write(made, tmp_path / "ball.3dm"))["ball"]
    points, triangles = face.evaluate(0.01, 500_000)
    assert np.abs(np.linalg.norm(points, axis=1) - 10.0).max() < 1e-9
    assert ((triangles[:, 0] != triangles[:, 1]) & (triangles[:, 1] != triangles[:, 2])
            & (triangles[:, 0] != triangles[:, 2])).all()
    a, b, c = (points[triangles[:, k]] for k in range(3))
    assert (np.linalg.norm(np.cross(b - a, c - a), axis=1) > 0.0).all()
    assert np.unique(triangles).size == len(points)               # no unused point
    for pole in (10.0, -10.0):
        assert np.count_nonzero(np.abs(points[:, 2] - pole) < 1e-9) == 1
    inner = _sample_triangles(points, triangles)
    sag_mm = 10.0 - np.linalg.norm(inner, axis=1)
    assert sag_mm.max() < 0.01


# Objects, layers, meshes


def test_a_mesh_object_with_quads_and_a_triangle(tmp_path):
    made = rf.model()
    hull = rf.layer(made, "hull")
    quads = rf.mesh([(0, 0, 0), (1, 0, 0), (1, 1, 0), (0, 1, 0), (2, 0, 0), (2, 1, 0),
                     (3, 0, 0)], [(0, 1, 2, 3), (1, 4, 5, 2), (4, 6, 5)])
    made.Objects.AddMesh(quads, rf.attributes("plate", hull))
    (item,) = _objects(rf.write(made, tmp_path / "plate.3dm"))
    assert (item.kind, item.name, item.layer, item.face_count) == ("Mesh", "plate", ("hull",), 0)
    assert item.stored_size() == (7, 5)
    assert list(item.faces()) == []
    points, triangles = _stored(item)
    assert triangles.shape == (5, 3) and triangles.dtype == np.int64
    a, b, c = (points[triangles[:, k]] for k in range(3))
    areas = np.cross(b - a, c - a)[:, 2] / 2.0
    assert areas.sum() == pytest.approx(2.5) and (areas > 0).all()  # two quads and a triangle
    np.testing.assert_array_equal(points[:4], [[0, 0, 0], [1, 0, 0], [1, 1, 0], [0, 1, 0]])


def test_layers_names_colours_and_visibility(tmp_path):
    made = rf.model()
    boat = rf.layer(made, "boat", colour=(200, 10, 10))
    hull = rf.layer(made, "hull", parent=boat, colour=(10, 20, 30))
    hidden = rf.layer(made, "hidden", visible=False)
    inner = rf.layer(made, "inner", parent=hidden)
    one = rf.mesh([(0, 0, 0), (1, 0, 0), (0, 1, 0)], [(0, 1, 2)])
    add = made.Objects.AddMesh
    add(one, rf.attributes("by layer", hull))
    add(one, rf.attributes("by object", hull, colour=(0, 255, 0)))
    add(one, rf.attributes("in a hidden parent", inner))
    add(one, rf.attributes("hidden object", boat, visible=False))
    add(one, rf.attributes("", boat))
    opened = rhino.open_file(rf.write(made, tmp_path / "layers.3dm"), SITE)
    assert opened.unit == "mm"
    assert opened.layers == (("boat",), ("boat", "hull"), ("hidden",), ("hidden", "inner"))
    found = [(o.name, o.layer, o.colour, o.visible, o.blocks) for o in opened.objects()]
    assert found == [
        ("by layer", ("boat", "hull"), (10, 20, 30), True, ()),
        ("by object", ("boat", "hull"), (0, 255, 0), True, ()),
        ("in a hidden parent", ("hidden", "inner"), (0, 0, 0), False, ()),
        ("hidden object", ("boat",), (200, 10, 10), False, ()),
        ("", ("boat",), (200, 10, 10), True, ()),
    ]


def test_a_block_instance_gives_its_objects_moved(tmp_path):
    made = rf.model()
    parts = rf.layer(made, "parts", colour=(1, 2, 3))
    rf.layer(made, "hidden", visible=False)
    triangle = rf.mesh([(0, 0, 0), (1, 0, 0), (0, 1, 0)], [(0, 1, 2)])
    bolt = made.InstanceDefinitions.Add("bolt", "", "", "", r.Point3d(0, 0, 0),
                                        (triangle, triangle),
                                        (rf.attributes("shaft"), rf.attributes("")))
    bolt_id = made.InstanceDefinitions[bolt].Id
    pair = made.InstanceDefinitions.Add(
        "pair", "", "", "", r.Point3d(0, 0, 0),
        (r.InstanceReference(bolt_id, r.Transform.Translation(0.0, 0.0, 0.0)),
         r.InstanceReference(bolt_id, r.Transform.Translation(0.0, 50.0, 0.0))),
        (rf.attributes("first"), rf.attributes("second")))
    made.Objects.AddInstanceObject(
        r.InstanceReference(bolt_id, r.Transform.Translation(100.0, 0.0, 0.0)),
        rf.attributes("one bolt", parts))
    made.Objects.AddInstanceObject(
        r.InstanceReference(made.InstanceDefinitions[pair].Id,
                            r.Transform.Translation(0.0, 0.0, 10.0)),
        rf.attributes("two bolts", 1))
    mirror = r.Transform.Mirror(r.Point3d(0.0, 0.0, 0.0), r.Vector3d(0.0, 0.0, 1.0))
    made.Objects.AddInstanceObject(r.InstanceReference(bolt_id, mirror),
                                   rf.attributes("mirrored", parts))
    found = _objects(rf.write(made, tmp_path / "blocks.3dm"))
    assert [(o.name, o.blocks, o.layer, o.visible) for o in found] == [
        ("shaft", ("bolt",), ("parts",), True), ("", ("bolt",), ("parts",), True),
        ("shaft", ("pair", "bolt"), ("hidden",), False), ("", ("pair", "bolt"), ("hidden",), False),
        ("shaft", ("pair", "bolt"), ("hidden",), False), ("", ("pair", "bolt"), ("hidden",), False),
        ("shaft", ("bolt",), ("parts",), True), ("", ("bolt",), ("parts",), True),
    ]
    corners = [_stored(o)[0] for o in found]
    np.testing.assert_allclose(corners[0], [[100, 0, 0], [101, 0, 0], [100, 1, 0]])
    np.testing.assert_allclose(corners[2], [[0, 0, 10], [1, 0, 10], [0, 1, 10]])
    np.testing.assert_allclose(corners[4], [[0, 50, 10], [1, 50, 10], [0, 51, 10]])
    box = found[4].box()
    assert box is not None
    np.testing.assert_allclose(box[0], [0, 50, 10])
    np.testing.assert_allclose(box[1], [1, 51, 10])
    # A mirror keeps the points of the plane z = 0 and turns the triangle over.
    np.testing.assert_allclose(corners[6], corners[0] - [100, 0, 0], atol=1e-12)
    np.testing.assert_array_equal(_stored(found[0])[1], [[0, 1, 2]])
    np.testing.assert_array_equal(_stored(found[6])[1], [[0, 2, 1]])
    # The member is on layer 0 (`parts`): its colour by layer is the colour of `parts`.
    assert found[0].colour == (1, 2, 3)


def test_a_turned_block_colours_from_parent_and_layer_and_a_hidden_object(tmp_path):
    made = rf.model()
    parts = rf.layer(made, "parts", colour=(1, 2, 3))
    triangle = rf.mesh([(0, 0, 0), (2, 0, 0), (0, 1, 0)], [(0, 1, 2)])
    member = rf.attributes("plate")
    member.ColorSource = r.ObjectColorSource.ColorFromParent
    plate = made.InstanceDefinitions.Add("plate", "", "", "", r.Point3d(0, 0, 0), (triangle,),
                                         (member,))
    quarter = r.Transform.Rotation(np.pi / 2.0, r.Vector3d(0.0, 0.0, 1.0),
                                   r.Point3d(0.0, 0.0, 0.0))
    turned = r.Transform.Multiply(r.Transform.Translation(10.0, 0.0, 0.0), quarter)  # turn, move
    made.Objects.AddInstanceObject(r.InstanceReference(made.InstanceDefinitions[plate].Id,
                                                       turned),
                                   rf.attributes("turned", parts, colour=(9, 8, 7)))
    by_layer = rf.attributes("by layer", parts)
    by_layer.ColorSource = r.ObjectColorSource.ColorFromLayer
    by_layer.ObjectColor = (50, 50, 50, 255)                      # not used: by layer
    made.Objects.AddMesh(triangle, by_layer)
    hidden = rf.attributes("hidden mode", parts)
    hidden.Mode = r.ObjectMode.Hidden
    made.Objects.AddMesh(triangle, hidden)
    found = _objects(rf.write(made, tmp_path / "turned.3dm"))
    assert [(o.name, o.blocks, o.colour, o.visible) for o in found] == [
        ("plate", ("plate",), (9, 8, 7), True),                   # the colour of its instance
        ("by layer", (), (1, 2, 3), True),
        ("hidden mode", (), (1, 2, 3), False),
    ]
    points, _ = _stored(found[0])
    np.testing.assert_allclose(points, [[10, 0, 0], [10, 2, 0], [9, 0, 0]], atol=1e-12)
    box = found[0].box()
    assert box is not None
    np.testing.assert_allclose(box[0], [9, 0, 0], atol=1e-12)    # the turned box of the plate
    np.testing.assert_allclose(box[1], [10, 2, 0], atol=1e-12)


def test_an_instance_with_no_definition_is_given_with_its_problem(tmp_path):
    made = rf.model()
    triangle = rf.mesh([(0, 0, 0), (1, 0, 0), (0, 1, 0)], [(0, 1, 2)])
    made.InstanceDefinitions.Add("bolt", "", "", "", r.Point3d(0, 0, 0), (triangle,),
                                 (rf.attributes("shaft"),))
    stray = r.InstanceReference(uuid.uuid4(), r.Transform.Translation(1.0, 0.0, 0.0))
    made.Objects.AddInstanceObject(stray, rf.attributes("stray"))
    found = _objects(rf.write(made, tmp_path / "stray.3dm"))
    assert [(o.kind, o.name, o.problem) for o in found] == [
        ("InstanceReference", "stray", "its block definition is not in the file")]


def test_an_extrusion_and_a_surface_object(tmp_path):
    made = rf.model()
    made.Objects.AddExtrusion(r.Extrusion.Create(r.Circle(20.0).ToNurbsCurve(), 30.0, True),
                              rf.attributes("tube"))
    made.Objects.AddSurface(rf.quarter_cylinder(), rf.attributes("skin"))
    path = rf.write(made, tmp_path / "kinds.3dm")
    tube, skin = _objects(path)
    assert (tube.kind, tube.face_count, tube.stored_size()) == ("Extrusion", 3, None)
    assert [face.is_whole_surface for face in tube.faces()] == [True, False, False]
    assert (skin.kind, skin.face_count, [f.is_whole_surface for f in skin.faces()]) == (
        "Surface", 1, [True])
    rf.add_stored_meshes(path, {"tube"})
    tube, _ = _objects(path)
    assert tube.stored_size() == (4, 2)
    points, triangles = _stored(tube)
    assert points.shape == (4, 3) and triangles.shape == (2, 3)


def test_the_stored_mesh_of_a_face(tmp_path):
    made = rf.model()
    made.Objects.AddBrep(rf.whole_brep(rf.quarter_cylinder()), rf.attributes("q"))
    path = rf.add_stored_meshes(rf.write(made, tmp_path / "q.3dm"), {"q"})
    (face,) = _faces(path)["q"]
    assert face.stored_size() == (4, 2)
    points, triangles = _stored(face)
    np.testing.assert_allclose(points, [[0, 100, 0], [200, 100, 0], [200, 0, 100],
                                        [0, 0, 100]], atol=1e-12)
    np.testing.assert_array_equal(triangles, [[0, 1, 2], [0, 2, 3]])


def test_the_unit_of_a_file_and_files_that_cannot_be_read(tmp_path):
    for unit, name in (("m", "m"), ("inch", "inch"), ("cm", "centimeters"), ("none", "")):
        path = rf.write(rf.model(unit), tmp_path / f"{unit}.3dm")
        assert rhino.open_file(path, SITE).unit == name
    with pytest.raises(InvalidDefinition, match="no file") as error:
        rhino.open_file(tmp_path / "missing.3dm", SITE)
    assert error.value.data == {"file": str(tmp_path / "missing.3dm")}
    bad = tmp_path / "bad.3dm"
    bad.write_bytes(b"3D Geometry File Format, cut short")
    with pytest.raises(InvalidDefinition, match="cannot read it") as error:
        rhino.open_file(bad, SITE)
    assert error.value.data == {"file": str(bad)}


def test_a_missing_library_names_the_package(monkeypatch):
    import builtins

    real = builtins.__import__

    def no_rhino3dm(name, *args, **kwargs):
        if name == "rhino3dm":
            raise ImportError("no module named rhino3dm")
        return real(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", no_rhino3dm)
    with pytest.raises(InvalidDefinition, match="rhino3dm") as error:
        rhino.open_file("any.3dm", "here")
    assert error.value.data["pixi_line"] == rhino.RHINO_PIXI_LINE
    assert error.value.data["site"] == "here"


# Write


def test_the_writer_round_trip(tmp_path):
    out = rhino.new_file("mm")
    out.layer(("built", "front_foil"), (200, 10, 10))
    out.add_mesh([[0, 0, 0], [10, 0, 0], [10, 5, 0], [0, 5, 0]], [[0, 1, 2], [0, 2, 3]],
                 name="front_foil loft", layer=("built", "front_foil"))
    out.add_curve([[0, 0, 0], [10, 0, 0], [10, 5, 0]], name="front_foil station 0",
                  layer=("built", "front_foil"), closed=True)
    out.add_point([1.0, 2.0, 3.0], name="front_foil.first.qc", layer=("built", "points"))
    out.add_line([0, 0, 0], [0, 0, 7.5], name="flap hinge", layer=("built", "frames"))
    out.set_text("hydrosandbox.vessel_id", "d805c2868bf965e9")
    path = out.write(tmp_path / "built.3dm")
    opened = rhino.open_file(path, SITE)
    assert opened.unit == "mm"
    assert opened.layers == (("built",), ("built", "front_foil"), ("built", "points"),
                             ("built", "frames"))
    found = list(opened.objects())
    assert [(o.kind, o.name, o.layer) for o in found] == [
        ("Mesh", "front_foil loft", ("built", "front_foil")),
        ("Curve", "front_foil station 0", ("built", "front_foil")),
        ("Point", "front_foil.first.qc", ("built", "points")),
        ("Curve", "flap hinge", ("built", "frames")),
    ]
    assert found[0].colour == (200, 10, 10)
    points, triangles = _stored(found[0])
    np.testing.assert_array_equal(points, [[0, 0, 0], [10, 0, 0], [10, 5, 0], [0, 5, 0]])
    np.testing.assert_array_equal(triangles, [[0, 1, 2], [0, 2, 3]])
    model = r.File3dm.Read(str(path))
    geometry = [item.Geometry for item in model.Objects]
    location = geometry[2].Location
    assert (location.X, location.Y, location.Z) == (1.0, 2.0, 3.0)
    station = geometry[1]
    assert station.IsClosed and station.PointCount == 4
    hinge = geometry[3]
    assert (hinge.PointAtEnd.Z, hinge.PointAtStart.Z) == (7.5, 0.0)
    assert model.Strings["hydrosandbox.vessel_id"] == "d805c2868bf965e9"


def test_the_writer_writes_quads_and_the_reader_gives_points_curves_and_texts(tmp_path):
    out = rhino.new_file("m")
    corners = [[0.123456789012345, 0, 0], [1, 0, 0], [1, 1, 0], [0, 1, 0], [2, 0, 0]]
    out.add_mesh(corners, [[1, 4, 2]], quads=[[0, 1, 2, 3]], name="plate", layer=("a",))
    out.add_curve([[0, 0, 0], [10, 0, 0], [10, 5, 0]], name="ring", layer=("a",), closed=True)
    out.add_line([0, 0, 0], [0, 0, 7.5], name="hinge", layer=("a",))
    out.add_point([1.0, 2.0, 3.0], name="le", layer=("a",))
    out.set_text("vessel_id", "d805c2868bf965e9")
    out.set_text("top_file", "boat.yaml")
    opened = rhino.open_file(out.write(tmp_path / "plate.3dm"), SITE)
    assert dict(opened.texts) == {"vessel_id": "d805c2868bf965e9", "top_file": "boat.yaml"}
    plate, ring, hinge, le = opened.objects()
    assert plate.stored_face_counts() == (1, 1)          # one quad and one triangle, as given
    assert plate.stored_size() == (5, 3)
    points, triangles = _stored(plate)
    np.testing.assert_array_equal(points, corners)       # double precision: no float32 round
    assert len(triangles) == 3 and plate.points() is None
    np.testing.assert_array_equal(ring.points(), [[0, 0, 0], [10, 0, 0], [10, 5, 0], [0, 0, 0]])
    np.testing.assert_array_equal(hinge.points(), [[0, 0, 0], [0, 0, 7.5]])
    np.testing.assert_array_equal(le.points(), [[1.0, 2.0, 3.0]])
    assert ring.stored_face_counts() is None
    with pytest.raises(InvalidDefinition) as error:
        out.add_mesh(corners, [[0, 1, 2]], quads=[[0, 1, 2, 5]], name="m", layer=("a",))
    assert error.value.data["argument"] == "quads"
    with pytest.raises(InvalidDefinition) as error:
        out.add_mesh(corners, [[0, 1, 2]], quads=[[0, 1, 2]], name="m", layer=("a",))
    assert error.value.data["argument"] == "quads"


def test_the_writer_refuses_wrong_values():
    with pytest.raises(InvalidDefinition, match="unit"):
        rhino.new_file("cm")
    out = rhino.new_file("m")
    three = [[0, 0, 0], [1, 0, 0], [0, 1, 0]]
    cases = [
        ("path", lambda: out.layer(("built::x",))),
        ("path", lambda: out.layer(())),
        ("path", lambda: out.layer("built")),                     # a text, not a path
        ("colour", lambda: out.layer(("a",), (0, 0, 300))),
        ("colour", lambda: out.layer(("a",), (0.5, 0, 0))),        # pyright: ignore[reportArgumentType]
        ("triangles", lambda: out.add_mesh(three, [[0, 1, 3]], name="m", layer=("a",))),
        ("triangles", lambda: out.add_mesh(three, [[0.0, 1.5, 2.0]], name="m", layer=("a",))),
        ("triangles", lambda: out.add_mesh(three, [[0, 1]], name="m", layer=("a",))),
        ("points", lambda: out.add_mesh([[0, 0]], [[0, 0, 0]], name="m", layer=("a",))),
        ("points", lambda: out.add_mesh([["x", 0, 0]], [[0, 0, 0]], name="m", layer=("a",))),
        ("name", lambda: out.add_mesh(three, [[0, 1, 2]], name=3, layer=("a",))),  # pyright: ignore[reportArgumentType]
        ("layer", lambda: out.add_mesh(three, [[0, 1, 2]], name="m", layer=())),
        ("layer", lambda: out.add_mesh(three, [[0, 1, 2]], name="m", layer=("a", 1))),  # pyright: ignore[reportArgumentType]
        ("points", lambda: out.add_curve([[0, 0, 0]], name="c", layer=("a",))),
        ("closed", lambda: out.add_curve(three, name="c", layer=("a",), closed=1)),  # pyright: ignore[reportArgumentType]
        ("point", lambda: out.add_point([0.0, math.nan, 0.0], name="p", layer=("a",))),
        ("point", lambda: out.add_point([0.0, 0.0], name="p", layer=("a",))),
        ("end", lambda: out.add_line([0, 0, 0], [0, 0, math.inf], name="l", layer=("a",))),
        ("key", lambda: out.set_text("", "v")),
        ("value", lambda: out.set_text("k", None)),                # pyright: ignore[reportArgumentType]
    ]
    for argument, call in cases:
        with pytest.raises(InvalidDefinition) as error:
            call()
        assert error.value.data["argument"] == argument, (argument, error.value.message)
        assert f"argument {argument}" in error.value.message
    # A refused call adds no object; a name may be empty (an object with no name).
    out.add_mesh(three, np.array([[0, 1, 2]], dtype=np.int32), name="", layer=("a",))
    assert [o.Attributes.Name for o in out._model.Objects] == [""]
