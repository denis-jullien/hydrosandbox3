"""The scene of a craft for the web desk (live desk design 6.1 and 6.2): `hs_scene.build` makes
it from a craft file with the core, `hs_scene.convert` makes the ROS messages.

The crafts: the MiniPOC (`vessels/minipoc/minipoc.py`: two flaps on the front foil, the
elevators and rudders on the rake joints), the SiFly (`vessels/sifly/sifly.py`: the elevator
with two moving panels) and a small craft (`data/small/small.py`, a copy of the craft of the
studio server tests: a flap on a foil on the joint `rake`, so a surface on a frame that turns).
The meshes need no store: the drag tables are not read here.
"""

from __future__ import annotations

import math
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest
from hs_scene.build import NOT_A_THING, NOT_FINITE, Posed, SceneData, build, display_matrix
from hs_scene.build import frame_poses as poses_of

import hydrosandbox as hs

ROOT = Path(__file__).resolve().parents[2]
MINIPOC = ROOT / "vessels" / "minipoc" / "minipoc.py"
SIFLY = ROOT / "vessels" / "sifly" / "sifly.py"
SMALL = Path(__file__).resolve().parent / "data" / "small" / "small.py"

# The SiFly mesh and the small mesh give junction warnings (a free strut end near a foil); the
# test configuration turns them into errors (pyproject.toml). They are not what these tests check.
pytestmark = pytest.mark.filterwarnings("ignore::hydrosandbox.errors.JunctionWarning")


@pytest.fixture(scope="module")
def minipoc() -> SceneData:
    return build(MINIPOC)


@pytest.fixture(scope="module")
def sifly() -> SceneData:
    return build(SIFLY)


@pytest.fixture(scope="module")
def small() -> SceneData:
    return build(SMALL)


def _rodrigues(axis: np.ndarray, angle: float) -> np.ndarray:
    k = np.array([[0.0, -axis[2], axis[1]], [axis[2], 0.0, -axis[0]], [-axis[1], axis[0], 0.0]])
    return np.eye(3) + math.sin(angle) * k + (1.0 - math.cos(angle)) * (k @ k)


def test_build_minipoc_has_every_frame_and_each_flap_surface(minipoc):
    frames = {f.name: f for f in minipoc.frames}
    assert list(frames) == ["body", "yaw_stbd", "rake_stbd", "yaw_port", "rake_port",
                            "front_foil.flaps[0]", "front_foil.flaps[1]"]
    assert (frames["body"].parent, frames["body"].kind, frames["body"].signal) == ("", "body", "")
    assert (frames["rake_stbd"].parent, frames["rake_stbd"].kind,
            frames["rake_stbd"].signal) == ("yaw_stbd", "joint", "rake_stbd")
    for k, side in enumerate(("port", "stbd")):
        surface = frames[f"front_foil.flaps[{k}]"]
        assert (surface.parent, surface.kind, surface.signal) == ("body", "surface",
                                                                 f"flap_{side}")
        assert np.linalg.norm(surface.axis) == pytest.approx(1.0, abs=1e-12)
        assert surface.lower_rad == pytest.approx(math.radians(-7.0))
        assert surface.upper_rad == pytest.approx(math.radians(15.0))
    # the signal of each frame and surface that moves is a thing name of /joint_states
    things = {thing.name for thing in hs.load(MINIPOC).craft.things()}
    assert {f.signal for f in minipoc.frames if f.signal} <= things
    scene = minipoc.scene
    assert minipoc.mesh_id == hs.load(MINIPOC).solve.mesh_id  # type: ignore[union-attr]
    assert (minipoc.shape_id, minipoc.mechanism_id) == (scene.craft.ids.shape,
                                                        scene.craft.ids.mechanism)
    # one mesh for each part, one more for each flap, each on its frame
    assert [(m.part, m.frame) for m in minipoc.meshes] == [
        *((p.name, p.frame) for p in scene.parts),
        ("front_foil", "front_foil.flaps[0]"), ("front_foil", "front_foil.flaps[1]")]
    assert minipoc.craft_file == str(MINIPOC) and minipoc.craft_name == "minipoc"
    # the display mesh: hull.glb in body axes, its file axes +x, -y, -z
    (display,) = minipoc.displays
    assert display.uri == "file://" + str(MINIPOC.parent / "hull.glb")
    assert display.frame == "body"
    np.testing.assert_array_equal(display.matrix.reshape(4, 4), np.diag([1.0, -1.0, -1.0, 1.0]))


def test_build_sifly_has_the_two_elevator_panels_as_surfaces(sifly):
    surfaces = [f for f in sifly.frames if f.kind == "surface"]
    assert [(f.name, f.parent, f.signal) for f in surfaces] == [
        ("elevator.flaps[0]", "body", "elevator_p"), ("elevator.flaps[1]", "body", "elevator_s")]
    for surface in surfaces:
        assert (surface.lower_rad, surface.upper_rad) == pytest.approx(
            (math.radians(-20.0), math.radians(20.0)))
    moving = {m.frame: m for m in sifly.meshes if m.frame in ("elevator.flaps[0]",
                                                              "elevator.flaps[1]")}
    assert set(moving) == {"elevator.flaps[0]", "elevator.flaps[1]"}
    # a moving panel takes the faces of its strips: each triangle of its mesh has a strip of it
    lay = sifly.scene.layout
    for k, mesh in enumerate(moving.values()):
        row = [str(s) for s in lay.flap_signals].index(f"elevator_{'ps'[k]}.angle")
        assert set(mesh.strip.tolist()) <= set(lay.ring_strip[lay.ring_flap == row].tolist())
    assert sifly.frames[0].name == "body" and len(sifly.frames) == 3
    assert [r.name for r in sifly.radars] == ["a121_left", "a121_right"]
    (shaft,) = sifly.propellers
    assert shaft.name == "shaft" and shaft.frame == "body"
    (board,) = sifly.displays  # the board of the craft file, in the body axes
    assert board.uri.endswith("/vessels/sifly/hull.glb") and board.frame == "body"
    assert np.asarray(board.matrix).ravel().tolist() == np.eye(4).ravel().tolist()


def test_build_triangle_cells_match_face_cells(minipoc, small):
    for data in (minipoc, small):
        scene = data.scene
        cells = hs.export.face_cells(scene)
        moving = hs.export.moving_faces(scene)
        for part in scene.parts:
            meshes = [m for m in data.meshes if m.part == part.name]
            # all faces, each one time: the triangles plus two triangles for each quad
            assert sum(len(m.strip) for m in meshes) == (len(part.loft_tris)
                                                         + 2 * len(part.loft_quads))
            fixed = meshes[0]
            assert fixed.frame == part.frame and fixed.kind == part.kind
            turned_tris = np.concatenate([moving[k].tris for k in moving
                                          if moving[k].part == part.name] or [np.empty(0, int)])
            turned_quads = np.concatenate([moving[k].quads for k in moving
                                           if moving[k].part == part.name] or [np.empty(0, int)])
            tris = np.setdiff1d(np.arange(len(part.loft_tris)), turned_tris)
            quads = np.setdiff1d(np.arange(len(part.loft_quads)), turned_quads)
            c = cells[part.name]
            want_strip = np.concatenate([c.tri_strip[tris], np.repeat(c.quad_strip[quads], 2)])
            want_ring = np.concatenate([c.tri_ring[tris], np.repeat(c.quad_ring[quads], 2)])
            np.testing.assert_array_equal(fixed.strip, want_strip)
            np.testing.assert_array_equal(fixed.ring, want_ring)
            # the triangles have the points of the loft faces: a quad a b c d gives a b c, a c d
            points = fixed.points.reshape(-1, 3)
            triangles = fixed.triangles.reshape(-1, 3)
            corners = np.concatenate([part.loft_points[part.loft_tris[tris]],
                                      part.loft_points[part.loft_quads[quads][:, [0, 1, 2]]],
                                      part.loft_points[part.loft_quads[quads][:, [0, 2, 3]]]])
            order = np.concatenate([np.arange(len(tris)),
                                    len(tris) + 2 * np.arange(len(quads)),
                                    len(tris) + 2 * np.arange(len(quads)) + 1])
            np.testing.assert_array_equal(points[triangles][order], corners.astype(np.float32))
            assert fixed.points.dtype == np.float32 and fixed.triangles.dtype == np.uint32
            assert fixed.strip.dtype == np.int32 and fixed.ring.dtype == np.int32
    # the lattice is the layout of the core
    lay = minipoc.scene.layout
    np.testing.assert_array_equal(minipoc.lattice.ring_corners,
                                  lay.corners.astype(np.float32).ravel())
    np.testing.assert_array_equal(minipoc.lattice.ring_strip, lay.ring_strip)
    np.testing.assert_array_equal(minipoc.lattice.ring_part, lay.ring_part)
    assert minipoc.lattice.part_names == tuple(lay.part_names)
    np.testing.assert_array_equal(minipoc.lattice.strip_points,
                                  lay.strip_point.astype(np.float32).ravel())
    np.testing.assert_array_equal(minipoc.lattice.strip_ends,
                                  lay.strip_ends.astype(np.float32).ravel())
    frames = dict(zip(minipoc.lattice.part_names, minipoc.lattice.part_frames, strict=True))
    assert frames["front_foil"] == "body" and frames["elevator_port"] == frames["rudder_port"]
    for mesh in minipoc.meshes:  # the frame of the mesh of the part (its flaps have their own)
        if mesh.part in frames and ".flaps[" not in mesh.frame:
            assert mesh.frame == frames[mesh.part]


def test_build_controls_map_control_to_thing_and_kind(sifly, minipoc):
    # The control names of /fcs/actuators/command are the controls of the craft
    # (`craft.controls()`, the names that `hs.plant.gate` checks), not the actuator names
    # (`servo_p`, `esc`).
    assert [(c.control, c.thing, c.kind) for c in sifly.controls] == [
        ("elevator_p_cmd", "elevator_p", "angle_rad"),
        ("elevator_s_cmd", "elevator_s", "angle_rad"),
        ("shaft_cmd", "shaft", "shaft_speed_revps")]
    kinds = {c.control: c.kind for c in minipoc.controls}
    assert len(kinds) == 8
    assert kinds["prop_port_cmd"] == "shaft_speed_revps" and kinds["yaw_stbd_cmd"] == "angle_rad"


def test_a_control_unit_that_the_scene_has_no_kind_for_is_an_invalid_definition(monkeypatch):
    # The scene node catches `HsError` and gives one line (scene_node.main); a KeyError gave a
    # traceback (final review Minor 2).
    import hs_scene.build as module

    class Described:
        def document(self):
            return {"controls": [{"name": "trim_cmd", "unit": "m", "drives": ["trim"]}]}

    monkeypatch.setattr(module.hs, "describe", lambda craft: Described())
    with pytest.raises(hs.InvalidDefinition, match="trim_cmd.*'m'"):
        module._controls(None)  # pyright: ignore[reportArgumentType]  (a fake describe reads no craft)


def test_frame_poses_equal_frame_motion_for_frames(minipoc, small):
    for data, angles in ((minipoc, {"yaw_stbd": 0.1, "rake_stbd": -0.05, "rake_port": 0.12,
                                    "flap_port": 0.2}),
                         (small, {"rake": 0.07, "flap": -0.15})):
        poses = poses_of(data, angles)
        core = hs.export.frame_motion(data.scene.craft,
                                      {f"{name}.angle": v for name, v in angles.items()})
        assert set(poses) == {f.name for f in data.frames}
        for name, (rotation, position) in core.items():
            np.testing.assert_allclose(poses[name][0], rotation, atol=1e-12, rtol=0)
            np.testing.assert_allclose(poses[name][1], position, atol=1e-12, rtol=0)


def test_frame_poses_of_a_surface_move_its_trailing_edge_as_pose(small, sifly):
    # The small craft: the flap is on the wing, on the joint `rake`: the pose of the surface is
    # the turn of the flap (`surface_motion`) and then the motion of the frame `rake`.
    for data, angles in ((small, {"rake": 0.07, "flap": -0.15}),
                         (sifly, {"elevator_p": 0.2, "elevator_s": -0.1})):
        poses = poses_of(data, angles)
        core = hs.export.pose(data.scene, {f"{name}.angle": v for name, v in angles.items()})
        frames = {f.name: f for f in data.frames}
        for part in data.scene.parts:
            r_f, p_f = core.frames[part.frame]
            for k, flap in enumerate(part.flaps):
                key = f"{part.name}.flaps[{k}]"
                rotation, position = poses[key]
                moved = flap.trailing_edge @ rotation.T + position
                want = core.flaps[key].trailing_edge @ r_f.T + p_f
                np.testing.assert_allclose(moved, want, atol=1e-12, rtol=0)
                # the pivot and the axis of the surface give the same turn (Rodrigues)
                surface = frames[key]
                turn = _rodrigues(surface.axis, angles[surface.signal])
                local = (flap.trailing_edge - surface.pivot) @ turn.T + surface.pivot
                np.testing.assert_allclose(local @ r_f.T + p_f, want, atol=1e-12, rtol=0)
                np.testing.assert_allclose(surface.pivot, flap.hinge_a, atol=0)


def test_build_imports_no_warp_and_no_rclpy():
    code = (f"import sys, warnings; warnings.simplefilter('ignore'); "
            f"from hs_scene.build import build; build({str(SIFLY)!r}); build({str(MINIPOC)!r}); "
            f"print(sorted(n for n in ('warp', 'rclpy', 'hydrosandbox.solver.device') "
            f"if n in sys.modules))")
    found = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True,
                           check=True, timeout=300)
    assert found.stdout.strip() == "[]"


def test_scene_msg_round_trip_lengths(minipoc, sifly):
    from builtin_interfaces.msg import Time
    from hs_scene.convert import scene_msg, transforms

    for data in (minipoc, sifly):
        message = scene_msg(data)
        assert (message.craft_name, message.mesh_id, message.shape_id) == (
            data.craft_name, data.mesh_id, data.shape_id)
        assert [f.name for f in message.frames] == [f.name for f in data.frames]
        assert len(message.meshes) == len(data.meshes)
        for mesh in message.meshes:
            n, m = len(mesh.points) // 3, len(mesh.strip)
            assert len(mesh.points) == 3 * n and len(mesh.triangles) == 3 * m
            assert len(mesh.ring) == m and max(mesh.triangles) < n
        rings = len(message.lattice.ring_strip)
        assert len(message.lattice.ring_corners) == 12 * rings
        assert len(message.lattice.ring_part) == rings
        assert len(message.lattice.strip_points) == 3 * len(data.scene.layout.strip_part)
        assert len(message.lattice.strip_ends) == 6 * len(data.scene.layout.strip_part)
        assert len(message.lattice.part_frames) == len(message.lattice.part_names)
        assert [(c.control, c.thing, c.kind) for c in message.controls] == [
            (c.control, c.thing, c.kind) for c in data.controls]
        assert len(message.radars) == len(data.radars)
        assert len(message.propellers) == len(data.propellers)
        assert len(message.displays) == len(data.displays)
    poses = poses_of(minipoc, {"rake_port": 0.1, "flap_stbd": 0.2})
    sent = transforms(poses, Time(sec=3, nanosec=5))
    assert [t.child_frame_id for t in sent] == [f"hs/{name}" for name in poses]
    assert {t.header.frame_id for t in sent} == {"base_link_fsd"}
    assert {(t.header.stamp.sec, t.header.stamp.nanosec) for t in sent} == {(3, 5)}
    for t, (rotation, position) in zip(sent, poses.values(), strict=True):
        q = t.transform.rotation
        w, x, y, z = q.w, q.x, q.y, q.z
        back = np.array([
            [1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
            [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
            [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)]])
        np.testing.assert_allclose(back, rotation, atol=1e-12)
        v = t.transform.translation
        np.testing.assert_allclose([v.x, v.y, v.z], position, atol=0)


def test_display_matrix_is_the_placement_with_its_unit():
    placement = hs.Placement(at_m=(0.5, -0.2, 0.1), axes=hs.Axes("-y", "+z", "-x"), unit="mm")
    matrix = display_matrix(placement).reshape(4, 4)
    file = np.array([[0.0, 0.0, 0.0], [100.0, 20.0, -3.0], [-7.0, 0.5, 40.0]])  # mm
    body = file @ matrix[:3, :3].T + matrix[:3, 3]
    np.testing.assert_allclose(body, placement.to_body(file * 1e-3), atol=1e-15)
    np.testing.assert_array_equal(matrix[3], [0.0, 0.0, 0.0, 1.0])


def test_a_craft_file_with_no_solve_is_refused(tmp_path):
    text = SMALL.read_text().split("def solve(")[0]
    (tmp_path / "hull.stl").write_bytes((SMALL.parent / "hull.stl").read_bytes())
    file = tmp_path / "nosolve.py"
    file.write_text(text)
    with pytest.raises(hs.InvalidDefinition, match="no solve"):
        build(file)


# The posing by the names of /joint_states (from the tap of the studio live layer, design 6.1:
# the code keeps its tests). A name that the craft does not have, a value that is not finite
# and a value that the core refuses are not posed; the other angles still are.


def test_posed_gives_frame_poses_and_says_what_is_outside(small):
    posed = Posed(small)
    poses, outside = posed.pose({"rake": 0.1, "flap": 0.1})
    want = poses_of(small, {"rake": 0.1, "flap": 0.1})
    assert list(poses) == list(want)
    for name, (rotation, position) in want.items():
        np.testing.assert_array_equal(poses[name][0], rotation)
        np.testing.assert_array_equal(poses[name][1], position)
    assert outside == ["rake"]  # small.py: rake travel -5 to 5 deg, flap -10 to 10 deg
    assert posed.pose({"rake": 0.05, "flap": -0.2})[1] == ["flap"]
    assert posed.pose({})[1] == []


def test_the_rake_joint_turns_about_its_axis_through_its_point(small):
    # small.py: the joint "rake" at (0, 0, 0.3) about +y. A turn by a about +y:
    # R = [[cos a, 0, sin a], [0, 1, 0], [-sin a, 0, cos a]], p = c - R c.
    a = 0.05
    poses, _ = Posed(small).pose({"rake": a})
    turn = np.array([[math.cos(a), 0.0, math.sin(a)], [0.0, 1.0, 0.0],
                     [-math.sin(a), 0.0, math.cos(a)]])
    centre = np.array([0.0, 0.0, 0.3])
    np.testing.assert_allclose(poses["rake"][0], turn, atol=1e-15)
    np.testing.assert_allclose(poses["rake"][1], centre - turn @ centre, atol=1e-15)
    np.testing.assert_array_equal(poses["body"][0], np.eye(3))


def test_a_name_that_the_craft_does_not_have_is_dropped_and_said(small):
    posed = Posed(small)
    poses, _ = posed.pose({"rake": 0.05, "imu_mount": 0.2, "prop": 30.0})
    assert poses["rake"][0][0, 2] == pytest.approx(math.sin(0.05), abs=1e-15)
    assert posed.dropped == {"imu_mount": NOT_A_THING, "prop": NOT_A_THING}


def test_an_angle_that_the_core_refuses_is_dropped_and_the_others_still_pose(small):
    posed = Posed(small)
    poses, _ = posed.pose({"rake": 0.05, "flap": 2.0})
    assert poses["rake"][0][0, 2] == pytest.approx(math.sin(0.05), abs=1e-15)
    assert "flap" in posed.dropped and "degrees" in posed.dropped["flap"]
    np.testing.assert_array_equal(poses["wing.flaps[0]"][0], poses["rake"][0])
    poses, _ = posed.pose({"rake": math.nan})
    np.testing.assert_array_equal(poses["rake"][0], np.eye(3))
    assert posed.dropped["rake"] == NOT_FINITE


def test_a_name_that_the_core_does_not_know_never_escapes(small, monkeypatch):
    """The thing names of the scene are the angle signals of the core by construction, so no
    real craft has such a name. This proves the guard with a set of names that is wider than
    that of the core."""
    posed = Posed(small)
    monkeypatch.setattr(posed, "_names", posed._names | {"ghost"})
    poses, outside = posed.pose({"ghost": 0.1, "rake": 0.05})
    assert poses["rake"][0][0, 2] == pytest.approx(math.sin(0.05), abs=1e-15)
    assert outside == []
    assert "ghost" in posed.dropped["ghost"]


def test_a_dropped_name_goes_when_its_angle_is_good_again(small):
    posed = Posed(small)
    posed.pose({"rake": math.nan, "flap": 2.0})
    assert set(posed.dropped) == {"rake", "flap"}
    posed.pose({"rake": 0.01, "flap": 2.0})
    assert set(posed.dropped) == {"flap"}


@pytest.mark.parametrize(("axis", "angle"), [
    ((1.0, 0.0, 0.0), 3.1), ((0.0, 1.0, 0.0), 3.1), ((0.0, 0.0, 1.0), 3.1),  # x, y, z largest
    ((0.3, -0.5, 0.8), 0.7), ((0.0, 0.0, 1.0), 0.0)])  # w largest
def test_each_branch_of_the_quaternion_gives_the_rotation_back(axis, angle):
    from builtin_interfaces.msg import Time
    from hs_scene.convert import transforms

    unit = np.asarray(axis) / np.linalg.norm(axis)
    rotation = _rodrigues(unit, angle)
    (sent,) = transforms({"a": (rotation, np.zeros(3))}, Time())
    q = sent.transform.rotation
    w, x, y, z = q.w, q.x, q.y, q.z
    assert w >= 0.0 and w * w + x * x + y * y + z * z == pytest.approx(1.0, abs=1e-15)
    back = np.array([
        [1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
        [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
        [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)]])
    np.testing.assert_allclose(back, rotation, atol=1e-14)
