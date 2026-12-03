# tests/export/test_rhino_export.py
"""`hs.export.rhino`: the built craft as a Rhino file, in the axes and the unit of a CAD model
placed by an `hs.Placement`.
Each test reads the written file back with `hydrosandbox.rhino.open_file`."""

import numpy as np
import pytest
from built_crafts import typed_minipoc
from minipoc_reference import MINIPOC_CAD, lifting_surfaces, with_references

import hydrosandbox as hs
from hydrosandbox import rhino
from hydrosandbox.axes import has_mark, turn_of
from hydrosandbox.errors import InvalidDefinition
from hydrosandbox.export import rhino as built
from hydrosandbox.export.scene import scene

SITE = "test"


@pytest.fixture(scope="module")
def boat():
    vessel = hs.reference_boat()
    plan = hs.Solve(dt_s=0.005, reference_speed_ms=6.0, speed_range_ms=(4.0, 10.0))
    return vessel, hs.mesh(vessel, plan)


def _objects(path):
    opened = rhino.open_file(path, SITE)
    return opened, {item.name: item for item in opened.objects()}


def _points(item):
    """The points of a point object or a curve; it must have them."""
    found = item.points()
    assert found is not None, item.name
    return found


def _to_mm(points_body_m):
    """Body axes, metres, to the axes of the MiniPOC file, millimetres (by hand)."""
    p = np.asarray(points_body_m, dtype=float)
    return np.column_stack([(p[..., 0] + 0.85), -p[..., 1], -p[..., 2]]) * 1000.0


# Layers and names


def test_the_layers_and_the_names_of_the_reference_boat(boat, tmp_path):
    vessel, mesh = boat
    picture = scene(vessel, mesh)
    named = hs.export.points(vessel)
    path = built.write(vessel, mesh, tmp_path / "boat.3dm", points=named)
    opened = rhino.open_file(path, SITE)
    assert path == tmp_path / "boat.3dm"
    assert opened.unit == "m"
    assert opened.layers == (("built",), ("built", "front_foil"), ("built", "front_strut"),
                             ("built", "elevator"), ("built", "rudder"), ("built", "prop"),
                             ("built", "frames"))
    found: dict[tuple[str, ...], list[tuple[str, str]]] = {}
    for item in opened.objects():
        found.setdefault(item.layer, []).append((item.kind, item.name))
    for part in picture.parts:
        stations = len(part.outlines)
        assert stations in (10, 19)
        want = [("Mesh", f"{part.name} loft")]
        want += [("Curve", f"{part.name} station {k}") for k in range(1, stations + 1)]
        want += [("Point", name) for name in named if name.startswith(f"{part.name}.")]
        want += [("Curve", f"{part.name} flap {n} hinge") for n in range(1, len(part.flaps) + 1)]
        assert found[("built", part.name)] == want, part.name
    assert len(found[("built", "front_foil")]) == 1 + 19 + 6 + 2
    assert found[("built", "prop")] == [("Point", "prop centre"), ("Curve", "prop axis"),
                                        ("Curve", "prop disc")]
    assert found[("built", "frames")] == [
        ("Point", "body pivot"), ("Point", "rake pivot"), ("Curve", "rake axis"),
        ("Point", "yaw pivot"), ("Curve", "yaw axis")]
    assert set(found) == set(opened.layers) - {("built",)}
    colours = {item.layer: item.colour for item in opened.objects()}
    assert colours[("built", "frames")] == built.FRAMES_COLOUR
    parts = [colours[("built", name)] for name in ("front_foil", "front_strut", "elevator",
                                                   "rudder", "prop")]
    assert parts == list(built.LAYER_COLOURS[:5]) and len(set(parts)) == 5


def test_the_loft_is_one_mesh_of_its_quads_and_triangles_in_body_axes(boat, tmp_path):
    vessel, mesh = boat
    _, objects = _objects(built.write(vessel, mesh, tmp_path / "boat.3dm"))
    for name in ("front_foil", "rudder"):
        loft = mesh.lofts[name]
        item = objects[f"{name} loft"]
        assert item.stored_face_counts() == (len(loft.quads), len(loft.tris))
        stored = item.stored_mesh()
        assert stored is not None
        points, triangles = stored
        assert len(points) == len(loft.points) and len(triangles) == 2 * len(loft.quads) + len(
            loft.tris)
        np.testing.assert_array_equal(points, loft.points)  # body axes, metres, no axes given
    assert not any(name.endswith(".le") for name in objects)  # no points= gives no point


def test_a_named_point_is_at_its_place_on_the_layer_of_its_part(boat, tmp_path):
    vessel, mesh = boat
    named = hs.export.points(vessel)
    path = built.write(vessel, mesh, tmp_path / "boat.3dm",
                       points={"rudder.first.le": named["rudder.first.le"]})
    _, objects = _objects(path)
    point = objects["rudder.first.le"]
    assert (point.kind, point.layer) == ("Point", ("built", "rudder"))
    np.testing.assert_array_equal(_points(point), [named["rudder.first.le"]])
    assert not any(name.startswith("front_foil.") for name in objects)
    with pytest.raises(InvalidDefinition) as error:
        built.write(vessel, mesh, tmp_path / "bad.3dm", points={"keel.first.le": (0, 0, 0)})
    assert error.value.data["point"] == "keel.first.le" and "keel" in error.value.message
    assert not (tmp_path / "bad.3dm").exists()


# Axes and unit


def test_the_axes_and_the_unit_of_a_cad_model(boat, tmp_path):
    vessel, mesh = boat
    path = built.write(vessel, mesh, tmp_path / "cad.3dm", placement=MINIPOC_CAD,
                       points={"rudder.first.le": (0.0, 0.1, 0.2)})
    opened, objects = _objects(path)
    assert opened.unit == "mm"
    np.testing.assert_allclose(_points(objects["rudder.first.le"]), [[850.0, -100.0, -200.0]],
                               rtol=0, atol=1e-9)
    stored = objects["front_foil loft"].stored_mesh()
    assert stored is not None
    np.testing.assert_allclose(stored[0], _to_mm(mesh.lofts["front_foil"].points), rtol=0,
                               atol=1e-9)


def test_a_station_outline_is_a_closed_curve_of_the_ring_of_the_loft(boat, tmp_path):
    vessel, mesh = boat
    picture = scene(vessel, mesh)
    _, objects = _objects(built.write(vessel, mesh, tmp_path / "cad.3dm",
                                      placement=MINIPOC_CAD))
    part = picture.parts[0]
    for k in (1, 10, 19):
        ring = part.outlines[k - 1]
        np.testing.assert_array_equal(ring, part.loft_points[part.loft_station == k - 1])
        curve = objects[f"front_foil station {k}"]
        assert curve.kind == "Curve"
        np.testing.assert_allclose(_points(curve), _to_mm(np.vstack([ring, ring[:1]])), rtol=0,
                                   atol=1e-9)


def test_a_frame_pivot_and_the_direction_of_its_axis_line(boat, tmp_path):
    vessel, mesh = boat
    _, objects = _objects(built.write(vessel, mesh, tmp_path / "cad.3dm",
                                      placement=MINIPOC_CAD))
    np.testing.assert_allclose(_points(objects["yaw pivot"]), [[20.0, 0.0, 0.0]], rtol=0,
                               atol=1e-9)  # body x -0.83 m is 20 mm ahead of the transom
    np.testing.assert_allclose(_points(objects["body pivot"]), [[850.0, 0.0, 0.0]], rtol=0,
                               atol=1e-9)
    assert "body axis" not in objects                      # no joint: a pivot only
    length_mm = built.AXIS_LINE_LENGTH_M * 1000.0
    for frame, direction in (("yaw", (0.0, 0.0, -1.0)),        # body +z (down) is file -z
                             ("rake", (0.0, -1.0, 0.0))):  # body +y (starboard) is file -y
        start, end = _points(objects[f"{frame} axis"])
        np.testing.assert_allclose(start, [20.0, 0.0, 0.0], rtol=0, atol=1e-9)
        np.testing.assert_allclose(end - start, np.multiply(direction, length_mm), rtol=0,
                                   atol=1e-9)


def test_a_flap_hinge_line(boat, tmp_path):
    vessel, mesh = boat
    flaps = scene(vessel, mesh).parts[0].flaps
    _, objects = _objects(built.write(vessel, mesh, tmp_path / "cad.3dm",
                                      placement=MINIPOC_CAD))
    for n, flap in enumerate(flaps, start=1):
        line = objects[f"front_foil flap {n} hinge"]
        np.testing.assert_allclose(_points(line), _to_mm([flap.hinge_a, flap.hinge_b]), rtol=0,
                                   atol=1e-9)
    # The two flaps meet at the centre: the port flap from the port tip to y = 0.
    assert flaps[0].hinge_b[1] == pytest.approx(0.0, abs=1e-12) == flaps[1].hinge_a[1]


def test_the_document_text(boat, tmp_path):
    vessel, mesh = boat
    path = built.write(vessel, mesh, tmp_path / "cad.3dm", placement=MINIPOC_CAD,
                       text={"top_file": "reference.yaml", "made_by": "a test"})
    texts = dict(rhino.open_file(path, SITE).texts)
    # The ids of the layers that the file shows (Task 7): the parts, the frames, the propellers.
    ids = vessel.ids
    assert (texts["shape_id"], texts["mechanism_id"], texts["propulsion_id"]) == (
        ids.shape, ids.mechanism, ids.propulsion)
    assert "vessel_id" not in texts and ids.whole == "6188a161a53bdef4"
    assert texts["top_file"] == "reference.yaml"
    assert texts["made_by"] == "a test"                   # the caller replaces a key
    assert texts["unit"] == "mm"
    assert texts["axes"] == "file x forward, y port, z up; file origin at body (-0.85, 0, 0) m"
    plain = dict(rhino.open_file(built.write(vessel, mesh, tmp_path / "body.3dm"),
                                 SITE).texts)
    assert plain["made_by"] == f"hydrosandbox {hs.code_id()}"
    assert plain["axes"] == "body axes: x forward, y starboard, z down"
    assert plain["unit"] == "m" and "top_file" not in plain


def test_the_axes_in_words_name_each_file_axis_and_the_origin_to_a_micrometre():
    # Task 7: the text gives `at_m` of the placement (the origin of the file in body axes, in
    # metres) in the place of the body origin in the file. The texts of before, on the same
    # files: "body origin at file (33.46457, 0, 0) inch", "(0, 88, 0) mm", "(0.1, 0, 0.333333) m".
    inch = hs.Placement((-0.85, 0.0, 0.0), hs.Axes("+x", "-y", "-z"), "inch")
    assert built.axes_text(inch) == (
        "file x forward, y port, z up; file origin at body (-0.85, 0, 0) m")
    kitefoil = hs.Placement((0.0, -0.088, 0.0), hs.Axes("-x", "+y", "-z"), "mm")
    assert built.axes_text(kitefoil) == (
        "file x aft, y starboard, z up; file origin at body (0, -0.088, 0) m")
    # the map of before had the body origin at file (0.1, -4e-7, 1/3) m; at_m = -turn(axes, o)
    turned = hs.Placement((0.000_000_4, 1.0 / 3.0, 0.1), hs.Axes("+y", "-z", "-x"), "m")
    assert built.axes_text(turned) == (
        "file x up, y forward, z port; file origin at body (0, 0.333333, 0.1) m")
    assert built.axes_text(None) == "body axes: x forward, y starboard, z down"


def test_a_wrong_path_or_point_is_refused_before_a_file_is_written(boat, tmp_path):
    vessel, mesh = boat
    with pytest.raises(InvalidDefinition) as error:
        built.write(vessel, mesh, tmp_path / "boat.txt")
    assert error.value.data["argument"] == "path" and ".3dm" in error.value.message
    for value in ((0.0, float("nan"), 0.0), (1.0, 2.0), "abc", None):
        with pytest.raises(InvalidDefinition) as error:
            built.write(vessel, mesh, tmp_path / "boat.3dm",
                        points={"rudder.first.le": value})  # pyright: ignore[reportArgumentType]
        assert error.value.data == {"argument": "points", "point": "rudder.first.le"}
        assert "rudder.first.le" in error.value.message and "3 finite numbers" in error.value.message
    assert list(tmp_path.iterdir()) == []
    built.write(vessel, mesh, tmp_path / "BOAT.3DM")  # the suffix in any case


def test_the_propellers_of_the_minipoc(tmp_path):
    vessel, plan = typed_minipoc()
    mesh = hs.mesh(vessel, plan)
    first = lifting_surfaces()
    assert first.placement == MINIPOC_CAD and first.unit == "mm"
    path = built.write(vessel, mesh, tmp_path / "minipoc.3dm", placement=first.placement,
                       points=hs.export.points(vessel))
    opened, objects = _objects(path)
    assert ("built", "prop_port") in opened.layers and ("built", "prop_stbd") in opened.layers
    for propeller in scene(vessel, mesh).propellers:
        name, radius_mm = propeller.name, propeller.diameter_m * 500.0
        centre = _to_mm([propeller.centre_m])[0]
        np.testing.assert_allclose(_points(objects[f"{name} centre"]), [centre], atol=1e-9)
        start, end = _points(objects[f"{name} axis"])
        np.testing.assert_allclose(start, centre, atol=1e-9)
        np.testing.assert_allclose(end - start, [radius_mm, 0.0, 0.0], atol=1e-9)  # +x is +x
        disc = _points(objects[f"{name} disc"])
        assert len(disc) == built.DISC_POINTS + 1                # closed: the first point again
        np.testing.assert_array_equal(disc[0], disc[-1])
        np.testing.assert_allclose(np.linalg.norm(disc - centre, axis=1), radius_mm, rtol=1e-12)
        np.testing.assert_allclose(disc[:, 0], centre[0], atol=1e-9)  # the plane across +x
    assert _points(objects["prop_stbd centre"])[0][1] < 0.0       # starboard is file -y
    # The leading edge of section 0 of the front foil (ruling Z3: the port tip, file y +532 mm):
    # about 948 mm from the transom. The centre section has the same x and z: only y moved.
    le = _points(objects["front_foil.first.le"])[0]
    assert le[0] == pytest.approx(948.17, abs=0.01) and le[2] < 0.0  # the foils are below z 0


# The inverse of the placement


@pytest.mark.parametrize("placement", [
    MINIPOC_CAD,
    hs.Placement((-0.12, -0.004, 0.035), hs.Axes("-x", "+y", "-z"), "mm"),  # x aft, z up
], ids=["minipoc", "kitefoil"])
def test_file_to_body_of_body_to_file_is_the_identity(placement):
    body_m = np.array([[0.0, 0.0, 0.0], [0.1, 0.2, 0.3], [-1.5, 0.7, -0.2]])
    file_m = placement.to_file(body_m)
    np.testing.assert_allclose(placement.to_body(file_m), body_m, rtol=0, atol=1e-15)
    # by hand: file = turn^-1 (body - at_m), each file axis the body axis that names it
    turn = turn_of(tuple(placement.axes))
    moved = np.array([0.1, 0.2, 0.3]) - np.array(placement.at_m)
    expected = np.empty(3)
    for i, (j, minus) in enumerate(turn):
        expected[j] = -moved[i] if minus else moved[i]
    np.testing.assert_allclose(file_m[1], expected, rtol=0, atol=1e-15)


def _contents(path):
    """Each object of a written file (its kind, its layer and the bits of its points or of its
    stored mesh) and the texts: two files with equal contents show the same thing."""
    opened, objects = _objects(path)
    found = {}
    for name, item in objects.items():
        stored = item.stored_mesh()
        points = item.points() if stored is None else stored[0]
        assert points is not None, name
        found[name] = (item.kind, item.layer, np.asarray(points).view(np.uint64).tobytes(),
                       None if stored is None else stored[1].tobytes())
    return found, dict(opened.texts), opened.layers, opened.unit


def test_the_export_of_a_craft_in_other_axes_turns_a_placement_one_time(boat, tmp_path):
    # The one rule (review I1, ruling X11): a placement with the mark of the turn (a placement
    # of craft.references) is against the body axes and is used as it is; a placement with no
    # mark is against the axes of the craft file and is turned one time by craft.axes. The
    # reference boat with the MiniPOC references, written in the axes of the MiniPOC file (x
    # forward, y to port, z up), gives by both routes the file of the craft in body axes.
    vessel, mesh = boat
    axes = hs.Axes("+x", "-y", "-z")
    in_body = built.write(vessel, mesh, tmp_path / "body.3dm", placement=MINIPOC_CAD)
    # The same craft in body axes, with the axes of its file set to `axes` (a document of a
    # craft holds the parts and the references against the body axes, and the axes of the file
    # apart; the reader marks what the craft turned).
    turned = hs.from_document({**hs.to_document(with_references(vessel)), "axes": list(axes)})
    assert turned.axes == axes and turned.ids.shape == vessel.ids.shape
    held = turned.references[0].placement
    assert held == MINIPOC_CAD and has_mark(held.declared_at)
    # The placement as the craft file writes it: the STEP file in the axes of the craft file
    # (the default axes), its origin at (-0.85, 0, 0) of the craft file. The craft turns it to
    # the placement that it holds.
    written = hs.Placement((-0.85, 0.0, 0.0), unit="mm")
    assert written.turned(axes) == held and not has_mark(written.declared_at)
    by_reference = built.write(turned, mesh, tmp_path / "reference.3dm", placement=held)
    by_hand = built.write(turned, mesh, tmp_path / "hand.3dm", placement=written)
    expected = _contents(in_body)
    assert _contents(by_reference) == expected
    assert _contents(by_hand) == expected
    assert expected[1]["axes"] == ("file x forward, y port, z up; file origin at body "
                                   "(-0.85, 0, 0) m")
    # a turn of the marked placement two times would put the file at the wrong place: refused
    with pytest.raises(InvalidDefinition, match="would turn it a second time"):
        held.turned(axes)
