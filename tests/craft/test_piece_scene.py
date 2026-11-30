"""The picture of a piece of a craft (`hs.craft.piece_scene`, `hs.export.PieceScene`).

The tests are here, beside the function: the craft knows which thing belongs to a piece. The
record `PieceScene` has no rule of its own.
"""

import dataclasses
from pathlib import Path

import numpy as np
import piece_craft
import pytest

import hydrosandbox as hs
from hydrosandbox.craft import piece_scene
from hydrosandbox.errors import InvalidDefinition
from hydrosandbox.export import (
    FlapScene,
    FrameScene,
    PartScene,
    PieceScene,
    PointMassScene,
    PropellerScene,
    RadarScene,
    display_plan,
    scene,
)

GUIDE = Path(__file__).resolve().parent / "data" / "guide"


@pytest.fixture(scope="module")
def cat_mass_craft():
    craft = hs.craft.load(GUIDE / "cat_mass.yaml")
    assert craft.plan is not None
    return craft, scene(craft.vessel, hs.mesh(craft.vessel, craft.plan))


@pytest.fixture(scope="module")
def small(tmp_path_factory):
    craft = hs.craft.load(piece_craft.write(tmp_path_factory.mktemp("pieces")))
    return craft, scene(craft.vessel, hs.mesh_unchecked(craft.vessel, display_plan(craft.vessel)))


def _names(piece):
    """Each name of a piece scene: of the things, of their frames, and the signals."""
    return [*(p.name for p in piece.parts), *(p.frame for p in piece.parts),
            *(f.signal for p in piece.parts for f in p.flaps), *(f.name for f in piece.frames),
            *(f.parent for f in piece.frames if f.parent is not None),
            *(f.signal for f in piece.frames if f.signal is not None),
            *(m.name for m in piece.point_masses), *(m.frame for m in piece.point_masses),
            *(r.name for r in piece.radars), *(r.frame for r in piece.radars),
            *(p.name for p in piece.propellers), *(p.frame for p in piece.propellers)]


def test_the_scene_of_a_piece_is_the_copy_as_written_moved_by_minus_the_offset(cat_mass_craft):
    craft, s = cat_mass_craft
    offset = np.array(craft.placements["aft"].offset_m)                 # (-0.765, 0.381541, 0.069)
    piece = piece_scene(s, craft, "aft")
    assert isinstance(piece, PieceScene)
    assert (piece.use, piece.offset_m, piece.frame) == ("aft", craft.placements["aft"].offset_m, "body")
    assert not any(hasattr(piece, name) for name in ("body", "vessel", "layout"))
    assert [p.name for p in piece.parts] == ["rudder", "elevator"]
    assert [p.frame for p in piece.parts] == ["rake", "rake"]
    assert dict(piece.final) == {"yaw": "yaw_stbd", "rake": "rake_stbd", "rudder": "rudder_stbd",
                                 "elevator": "elevator_stbd", "rudder_mass": "rudder_mass_stbd"}
    craft_parts = {p.name: p for p in s.parts}
    for part in piece.parts:
        stbd = craft_parts[f"{part.name}_stbd"]
        np.testing.assert_allclose(part.loft_points, stbd.loft_points - offset, rtol=0.0, atol=1e-12)
        assert part.lattice_corners is not None and stbd.lattice_corners is not None
        np.testing.assert_allclose(part.lattice_corners, stbd.lattice_corners - offset, rtol=0.0, atol=1e-12)
        for mine, theirs in zip(part.outlines, stbd.outlines, strict=True):
            np.testing.assert_allclose(mine, theirs - offset, rtol=0.0, atol=1e-12)
        assert part.loft_quads is stbd.loft_quads and part.end_faces == stbd.end_faces
    # The frames: body (the frame that carries the piece) at the origin of the piece, then yaw, rake.
    assert [(f.name, f.parent, f.kind) for f in piece.frames] == [
        ("body", None, None), ("yaw", "body", "revolute"), ("rake", "yaw", "revolute")]
    body, yaw, rake = piece.frames
    np.testing.assert_array_equal(body.pivot, [0.0, 0.0, 0.0])
    assert body.axis is None and body.signal is None
    # yaw: at_m is the point rudder.first.qc, in the axes of the piece.
    qc = hs.craft.points(craft)["rudder_stbd.first.qc"] - offset
    np.testing.assert_allclose(yaw.pivot, qc, rtol=0.0, atol=1e-12)
    # rake: at_m is [0.0, 0.0, 0.05], from the pivot of yaw.
    np.testing.assert_allclose(rake.pivot, yaw.pivot + [0.0, 0.0, 0.05], rtol=0.0, atol=1e-12)
    frames = {f.name: f for f in s.frames}
    np.testing.assert_allclose(yaw.pivot, frames["yaw_stbd"].pivot - offset, rtol=0.0, atol=1e-12)
    for frame in (yaw, rake):
        np.testing.assert_array_equal(frame.axis, frames[f"{frame.name}_stbd"].axis)
        assert frame.limits_rad == frames[f"{frame.name}_stbd"].limits_rad
    assert (yaw.signal, rake.signal) == ("yaw.angle", "rake.angle")
    # The point mass of aft_mass.yaml (it includes aft.yaml); the radar of the top file is not here.
    (mass,) = piece.point_masses
    craft_mass = next(m for m in s.point_masses if m.name == "rudder_mass_stbd")
    assert (mass.name, mass.frame, mass.mass_kg) == ("rudder_mass", "rake", 0.4)
    np.testing.assert_allclose(mass.position_m, craft_mass.position_m - offset, rtol=0.0, atol=1e-12)
    assert piece.radars == () and piece.propellers == ()
    # No thing of another piece or of the top file, and no port copy.
    names = _names(piece)
    assert not any(name.endswith(("_stbd", "_port")) for name in names)
    assert not any(name.startswith("front_") for name in names)


def test_a_place_that_a_piece_writes_as_numbers_has_those_numbers(small):
    craft, s = small
    aft = piece_scene(s, craft, "aft")
    assert [(f.name, f.parent) for f in aft.frames] == [("body", None), ("rake", "body")]
    np.testing.assert_allclose(aft.frames[1].pivot, [0.0, 0.0, 0.05], rtol=0.0, atol=1e-12)
    (ballast,) = aft.point_masses
    assert (ballast.name, ballast.frame) == ("ballast", "rake")
    np.testing.assert_allclose(ballast.position_m, [0.01, 0.02, 0.1], rtol=0.0, atol=1e-12)
    (rudder,) = aft.parts
    np.testing.assert_allclose(rudder.outlines[0].mean(axis=0)[1], 0.0, rtol=0.0, atol=1e-9)  # le_y_m 0
    # A piece on the frame rake_stbd of aft: in its scene that frame is the root `body`.
    fin = piece_scene(s, craft, "fin")
    assert fin.frame == "rake_stbd"
    assert [(f.name, f.parent, f.kind) for f in fin.frames] == [("body", None, None), ("tab", "body", "fixed")]
    np.testing.assert_allclose(fin.frames[1].pivot, [0.0, 0.0, 0.0], rtol=0.0, atol=1e-12)
    (foil,) = fin.parts
    assert (foil.name, foil.frame) == ("fin", "tab")
    (flap,) = foil.flaps
    stbd = next(p for p in s.parts if p.name == "fin_stbd")
    assert flap.signal == "trim.angle"
    np.testing.assert_allclose(flap.hinge_a, stbd.flaps[0].hinge_a - [-0.45, 0.35, 0.3], rtol=0.0, atol=1e-12)
    np.testing.assert_allclose(flap.hinge_b, stbd.flaps[0].hinge_b - [-0.45, 0.35, 0.3], rtol=0.0, atol=1e-12)
    np.testing.assert_allclose(flap.trailing_edge, stbd.flaps[0].trailing_edge - [-0.45, 0.35, 0.3],
                               rtol=0.0, atol=1e-12)
    np.testing.assert_array_equal(flap.rings, stbd.flaps[0].rings)
    (sensor,) = fin.radars
    assert (sensor.name, sensor.frame) == ("sensor", "body")
    np.testing.assert_allclose(sensor.position_m, [0.0, 0.05, 0.0], rtol=0.0, atol=1e-12)
    np.testing.assert_array_equal(sensor.boresight, [0.0, 0.0, 1.0])
    (prop,) = fin.propellers
    craft_prop = next(p for p in s.propellers if p.name == "prop_stbd")
    assert (prop.name, prop.frame, prop.signal) == ("prop", "body", "drive.speed")
    assert craft_prop.signal == "drive_stbd.speed"
    np.testing.assert_allclose(prop.centre_m, [-0.05, 0.06, 0.05], rtol=0.0, atol=1e-12)
    np.testing.assert_array_equal(prop.axis, craft_prop.axis)
    assert prop.diameter_m == craft_prop.diameter_m == 0.05
    assert dict(fin.final) == {"tab": "tab_stbd", "fin": "fin_stbd", "sensor": "sensor_stbd",
                               "prop": "prop_stbd"}
    # A piece with no mirror: one copy, its names as written.
    keel = piece_scene(s, craft, "keel")
    assert [f.name for f in keel.frames] == ["body"] and dict(keel.final) == {"keel": "keel"}
    (part,) = keel.parts
    whole = next(p for p in s.parts if p.name == "keel")
    np.testing.assert_allclose(part.loft_points, whole.loft_points - [0.2, 0.0, 0.0], rtol=0.0, atol=1e-12)
    for piece in (aft, fin, keel):
        assert not any(name.endswith(("_stbd", "_port")) for name in _names(piece))


def test_the_scene_of_a_piece_is_read_only(cat_mass_craft):
    craft, s = cat_mass_craft
    piece = piece_scene(s, craft, "aft")
    part, frame, mass = piece.parts[0], piece.frames[1], piece.point_masses[0]
    arrays = [part.loft_points, part.lattice_corners, *part.outlines, frame.pivot, mass.position_m]
    assert not any(array.flags.writeable for array in arrays)
    with pytest.raises(TypeError):
        piece.final["x"] = "y"  # type: ignore[index]
    with pytest.raises(dataclasses.FrozenInstanceError):
        piece.use = "x"  # type: ignore[misc]


def test_a_piece_with_only_values_and_a_servo_has_the_root_frame_and_nothing_else(small):
    craft, s = small
    vals = piece_scene(s, craft, "vals")
    assert (vals.use, vals.offset_m, vals.frame) == ("vals", (0.0, 0.0, 0.0), "body")
    assert [(f.name, f.parent, f.kind) for f in vals.frames] == [("body", None, None)]
    assert (vals.parts, vals.point_masses, vals.radars, vals.propellers) == ((), (), (), ())
    assert dict(vals.final) == {}


def test_a_piece_that_the_craft_does_not_have_and_a_scene_of_another_craft_are_refused(cat_mass_craft):
    craft, s = cat_mass_craft
    with pytest.raises(InvalidDefinition, match=r"no piece 'aftt'; did you mean 'aft'\?.*front_strut, aft") as error:
        piece_scene(s, craft, "aftt")
    assert error.value.data == {"use": "aftt", "nearest": "aft", "pieces": ["front_strut", "aft"]}
    other = hs.craft.load(GUIDE / "cat.yaml")
    with pytest.raises(InvalidDefinition, match="the scene was made for the vessel"):
        piece_scene(s, other, "aft")


def test_a_craft_with_no_piece_refuses_each_piece():
    craft = hs.craft.load(GUIDE / "smallest.yaml")
    s = scene(craft.vessel, hs.mesh_unchecked(craft.vessel, display_plan(craft.vessel)))
    with pytest.raises(InvalidDefinition, match="has no piece 'aft': it has no piece") as error:
        piece_scene(s, craft, "aft")
    assert error.value.data == {"use": "aft", "nearest": None, "pieces": []}


# Each field of the records of a scene, and what piece_scene does with it. A new field fails
# here: decide if it is a place (piece_scene moves it by minus the offset), a name (piece_scene
# gives the written name) or neither (kept), then write it in piece_scene and in this table.
MOVED, RENAMED, KEPT = "moved", "renamed", "kept"
FIELDS = {
    PartScene: {"name": RENAMED, "kind": KEPT, "frame": RENAMED, "loft_points": MOVED,
                "loft_quads": KEPT, "loft_tris": KEPT, "loft_station": KEPT, "loft_around": KEPT,
                "end_faces": KEPT, "end_quads": KEPT, "lattice_corners": MOVED, "outlines": MOVED,
                "flaps": "each flap: FlapScene"},
    FlapScene: {"signal": RENAMED, "hinge_a": MOVED, "hinge_b": MOVED, "eta": KEPT, "rings": KEPT,
                "trailing_edge": MOVED},
    FrameScene: {"name": RENAMED, "parent": RENAMED, "kind": KEPT, "pivot": MOVED, "axis": KEPT,
                 "limits_rad": KEPT, "signal": RENAMED},
    PointMassScene: {"name": RENAMED, "mass_kg": KEPT, "position_m": MOVED, "frame": RENAMED},
    RadarScene: {"name": RENAMED, "position_m": MOVED, "boresight": KEPT, "frame": RENAMED},
    PropellerScene: {"name": RENAMED, "centre_m": MOVED, "axis": KEPT, "diameter_m": KEPT,
                     "frame": RENAMED, "signal": RENAMED},
}


@pytest.mark.parametrize("record", list(FIELDS), ids=lambda record: record.__name__)
def test_each_field_of_a_record_has_a_rule_in_piece_scene(record):
    names = [field.name for field in dataclasses.fields(record)]
    assert names == list(FIELDS[record]), (
        f"the fields of {record.__name__} changed: decide for each new field if piece_scene "
        "moves it (a place), renames it (a name) or keeps it, then change piece_scene "
        "(hydrosandbox.craft.result) and FIELDS")


def test_piece_scene_follows_the_table_of_the_fields(small):
    craft, s = small
    fin, aft = piece_scene(s, craft, "fin"), piece_scene(s, craft, "aft")
    fin_stbd = next(p for p in s.parts if p.name == "fin_stbd")
    pairs = [(fin.parts[0], fin_stbd, fin), (fin.parts[0].flaps[0], fin_stbd.flaps[0], fin),
             (fin.frames[1], next(f for f in s.frames if f.name == "tab_stbd"), fin),
             (fin.radars[0], next(r for r in s.radars if r.name == "sensor_stbd"), fin),
             (fin.propellers[0], next(p for p in s.propellers if p.name == "prop_stbd"), fin),
             (aft.point_masses[0], next(m for m in s.point_masses if m.name == "ballast_stbd"), aft)]
    for mine, theirs, piece in pairs:
        offset = np.array(piece.offset_m)
        for name, rule in FIELDS[type(mine)].items():
            here, there = getattr(mine, name), getattr(theirs, name)
            if rule == MOVED and name == "outlines":
                for a, b in zip(here, there, strict=True):
                    np.testing.assert_allclose(a, b - offset, rtol=0.0, atol=1e-12)
            elif rule == MOVED:
                np.testing.assert_allclose(here, there - offset, rtol=0.0, atol=1e-12)
            elif rule == RENAMED and there is None:              # a frame with no joint
                assert here is None
            elif rule == RENAMED:
                assert here != there and not str(here).endswith(("_stbd", "_port")), name
            elif rule == KEPT:
                assert here is there or here == there or np.array_equal(here, there), name

