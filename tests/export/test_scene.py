# tests/export/test_scene.py
import dataclasses
import math
from pathlib import Path
from typing import NamedTuple

import numpy as np
import piece_craft
import pytest

import hydrosandbox as hs
from hydrosandbox.errors import GateFailed, InvalidDefinition, LooksLikeDegrees, UnknownKeys
from hydrosandbox.export.scene import (
    BodyScene,
    FlapPose,
    FlapScene,
    FrameScene,
    PartScene,
    PieceScene,
    PointMassScene,
    Poses,
    PropellerScene,
    RadarScene,
    Scene,
    display_plan,
    mass_totals,
    piece_scene,
    pose,
    scene,
)
from hydrosandbox.handles import Frame
from hydrosandbox.sim import body
from hydrosandbox.solver.layout import layout

ROOT = Path(__file__).resolve().parents[2]
TWIN = ROOT / "tests" / "craft" / "data" / "twin" / "twin.yaml"
GUIDE = ROOT / "tests" / "craft" / "data" / "guide"
MINIPOC = ROOT / "vessels" / "minipoc" / "minipoc.yaml"


def _plan(vessel, dt_s=0.005):
    return hs.MeshPlan.for_vessel(vessel, dt_s=dt_s, reference_speed_ms=6.0, speed_range_ms=(4.0, 10.0))


@pytest.fixture(scope="module")
def reference():
    boat = hs.reference_boat()
    return boat, hs.mesh(boat, _plan(boat))


def test_the_scene_of_the_reference_boat(reference):
    boat, mesh = reference
    s = scene(boat, mesh)
    assert isinstance(s, Scene) and all(isinstance(p, PartScene) for p in s.parts)
    assert [p.name for p in s.parts] == ["front_foil", "front_strut", "elevator", "rudder"]
    assert [p.kind for p in s.parts] == ["foil", "strut", "foil", "strut"]
    assert [p.frame for p in s.parts] == ["body", "body", "aft_yaw", "aft_yaw"]
    for part in s.parts:                                             # the arrays of the loft as they are
        loft = mesh.lofts[part.name]
        assert part.loft_points is loft.points and part.loft_quads is loft.quads and part.loft_tris is loft.tris
    np.testing.assert_array_equal(s.parts[0].loft_points, mesh.lofts[s.parts[0].name].points)
    assert s.plan_is_display is False
    assert not hasattr(s, "points")                                 # ruling W22: no formula names here
    assert "vessel" not in repr(s) and "layout" not in repr(s)


def test_each_loft_vertex_has_its_station_and_its_place_around(reference):
    boat, mesh = reference
    part = scene(boat, mesh).parts[0]                               # front_foil: closed trailing edges
    loft = mesh.lofts["front_foil"]
    stations = len(loft.loops) - 1
    assert len(part.outlines) == stations == 19
    np.testing.assert_array_equal(np.bincount(part.loft_station), np.diff(loft.loops))
    for j, outline in enumerate(part.outlines):
        np.testing.assert_array_equal(outline, part.loft_points[part.loft_station == j])
        around = part.loft_around[part.loft_station == j]
        assert around[0] == 0.0 and np.all(np.diff(around) > 0.0) and around[-1] < 1.0
        # 0.5 is the leading edge: the point of largest x of the loop (+x forward, no twist).
        assert around[np.argmax(outline[:, 0])] == 0.5
    # A part with an open trailing edge (3e-3 chord) ends its loop at 1: the lower trailing edge.
    x = 0.5 * (1.0 + np.cos(np.linspace(0.0, np.pi, 31)))           # 1 -> 0
    half = 0.06 * np.sqrt(x) * (1.0 - x) + 0.0015 * x
    xy = np.concatenate((np.stack((x, half), 1), np.stack((x[::-1][1:], -half[::-1][1:]), 1)))
    section = hs.Airfoil.from_points("open", xy)
    foil = hs.Foil("open", sections=(hs.Section((0.0, -0.3, 0.4), 0.1, section), hs.Section((0.0, 0.3, 0.4), 0.1, section)))
    vessel = _pod_boat(foil)
    made = hs.mesh_unchecked(vessel, _plan(vessel))
    open_part, loft = scene(vessel, made).parts[0], made.lofts["open"]
    assert np.all(np.diff(loft.loops) == 41)
    for j in range(len(loft.loops) - 1):
        around = open_part.loft_around[open_part.loft_station == j]
        assert (around[0], around[20], around[-1]) == (0.0, 0.5, 1.0)


def test_the_end_faces_close_the_two_ends_of_a_lifting_loft(reference):
    boat, mesh = reference
    for part in scene(boat, mesh).parts:
        last = part.loft_station.max()
        tris, quads = part.loft_station[part.loft_tris], part.loft_station[part.loft_quads]
        for end, station in zip((0, 1), (0, last), strict=True):
            assert len(part.end_faces[end]) > 0 and len(part.end_quads[end]) > 0
            assert np.all(tris[part.end_faces[end]] == station) and np.all(quads[part.end_quads[end]] == station)
        # All triangles are on an end; each quad that is not on an end joins two stations.
        assert len(part.end_faces[0]) + len(part.end_faces[1]) == len(part.loft_tris)
        on_end = np.zeros(len(part.loft_quads), dtype=bool)
        on_end[part.end_quads[0]] = on_end[part.end_quads[1]] = True
        band = quads[~on_end]
        assert np.all(band.max(axis=1) - band.min(axis=1) == 1)


def test_the_lattice_corners_and_the_flaps_come_from_the_layout(reference):
    boat, mesh = reference
    s, lay = scene(boat, mesh), layout(boat, mesh)
    for index, part in enumerate(s.parts):
        np.testing.assert_array_equal(part.lattice_corners, lay.corners[lay.ring_part == index])
    front = s.parts[0]
    assert all(isinstance(flap, FlapScene) for flap in front.flaps)
    assert [f.signal for f in front.flaps] == ["flap_port.angle", "flap_stbd.angle"]
    assert [f.eta for f in front.flaps] == [(0.0, 0.5), (0.5, 1.0)]
    lattice = mesh.lattices["front_foil"]
    for number, flap in enumerate(front.flaps):
        np.testing.assert_array_equal(flap.rings, np.flatnonzero(lattice.flap.reshape(-1) == number))
        np.testing.assert_array_equal(flap.hinge_a, lay.hinge_point[number])
        along = (flap.hinge_b - flap.hinge_a) / np.linalg.norm(flap.hinge_b - flap.hinge_a)
        assert abs(along @ lay.hinge_axis[number]) == pytest.approx(1.0, abs=1e-15)
        hinge_nodes = lattice.nodes[:, lattice.hinge_index]
        assert np.min(np.linalg.norm(hinge_nodes - flap.hinge_b, axis=1)) == 0.0
    assert [p.flaps for p in s.parts[1:]] == [(), (), ()]


def test_the_frames_and_the_propellers_of_the_scene(reference):
    boat, mesh = reference
    s = scene(boat, mesh)
    assert all(isinstance(f, FrameScene) for f in s.frames)
    body, rake, yaw = s.frames
    assert (body.name, body.parent, body.kind, body.axis, body.limits_rad, body.signal) == (
        "body", None, None, None, None, None)
    np.testing.assert_array_equal(body.pivot, np.zeros(3))
    assert (rake.name, rake.parent, rake.kind, rake.limits_rad, rake.signal) == (
        "aft_rake", "body", "revolute", (-0.26, 0.26), "rake.angle")
    assert (yaw.name, yaw.parent, yaw.kind, yaw.limits_rad, yaw.signal) == (
        "aft_yaw", "aft_rake", "revolute", (-0.35, 0.35), "yaw.angle")
    np.testing.assert_array_equal(rake.pivot, [-0.83, 0.0, 0.0])
    np.testing.assert_array_equal(yaw.pivot, [-0.83, 0.0, 0.0])
    np.testing.assert_array_equal(rake.axis, [0.0, 1.0, 0.0])
    np.testing.assert_array_equal(yaw.axis, [0.0, 0.0, 1.0])
    (prop,) = s.propellers
    assert isinstance(prop, PropellerScene)
    assert (prop.name, prop.diameter_m, prop.frame) == ("prop", 0.1, "body")
    np.testing.assert_array_equal(prop.centre_m, [0.0, 0.0, 0.0])
    np.testing.assert_array_equal(prop.axis, [1.0, 0.0, 0.0])


def test_the_pivot_and_the_axis_of_a_child_frame_are_in_body_axes_at_zero_angles():
    # A fixed frame turned 90 degrees about z, then a revolute joint about its own x axis.
    servo = hs.Servo("tilt", time_constant_s=0.05, limits_rad=(-0.2, 0.3))
    tree = hs.FrameTree()
    turned = tree.fixed("turned", at_m=(1.0, 0.0, 0.0), rotation=((0.0, -1.0, 0.0), (1.0, 0.0, 0.0), (0.0, 0.0, 1.0)))
    tree.revolute("tilt", parent=turned, at_m=(0.5, 0.0, 0.0), axis=(1.0, 0.0, 0.0), angle=servo.angle)

    class Parts(NamedTuple):
        body: hs.RigidBody
        tilt: hs.Servo

    vessel = hs.Vessel("tilt", Parts(_body(), servo), frames=tree)
    frames = {f.name: f for f in scene(vessel, hs.mesh(vessel, _plan(vessel))).frames}
    assert frames["turned"].kind == "fixed" and frames["turned"].axis is None and frames["turned"].signal is None
    np.testing.assert_allclose(frames["tilt"].pivot, [1.0, 0.5, 0.0], atol=1e-15)
    assert frames["tilt"].axis is not None
    np.testing.assert_allclose(frames["tilt"].axis, [0.0, 1.0, 0.0], atol=1e-15)
    assert frames["tilt"].limits_rad == (-0.2, 0.3)


def test_poses_are_the_motion_of_the_frame_tree(reference):
    boat, mesh = reference
    angles = {"rake.angle": 0.05, "yaw.angle": 0.1}
    p = pose(scene(boat, mesh), angles)
    assert isinstance(p, Poses)
    signals = {boat.parts.rake.angle: 0.05, boat.parts.yaw.angle: 0.1}
    assert list(p.frames) == ["body", "aft_rake", "aft_yaw"]
    for frame in boat.frames.frames():                              # aft_yaw is a child of aft_rake
        m = boat.frames.motion(frame, signals)
        np.testing.assert_array_equal(p.frames[frame.name][0], m.rotation)
        np.testing.assert_array_equal(p.frames[frame.name][1], m.position_m)
    # A signal that is not given is 0: aft_rake does not move.
    p = pose(scene(boat, mesh), {"yaw.angle": 0.1})
    np.testing.assert_array_equal(p.frames["aft_rake"][0], np.eye(3))
    m = boat.frames.motion(Frame("aft_yaw"), {boat.parts.rake.angle: 0.0, boat.parts.yaw.angle: 0.1})
    np.testing.assert_array_equal(p.frames["aft_yaw"][0], m.rotation)
    assert p.outside == ()


def test_the_turned_rings_of_a_flap_have_the_kinematic_normals(reference):
    boat, mesh = reference
    lay = layout(boat, mesh)
    beta = math.radians(5.0)
    p = pose(scene(boat, mesh), {"flap_port.angle": beta, "flap_stbd.angle": -beta})
    assert list(p.flaps) == ["front_foil.flaps[0]", "front_foil.flaps[1]"]
    kinematic = lay.geometry({boat.parts.flap_port.angle: beta, boat.parts.flap_stbd.angle: -beta}).normals_kinematic
    first = lay.part_names.index("front_foil")
    offset = int(np.flatnonzero(lay.ring_part == first)[0])
    for number, flap in enumerate(scene(boat, mesh).parts[0].flaps):
        turned = p.flaps[f"front_foil.flaps[{number}]"]
        assert isinstance(turned, FlapPose)
        rings = offset + flap.rings
        assert turned.corners.shape == (len(rings), 4, 3) and turned.normals.shape == (len(rings), 3)
        # Measured: 1.1e-16 (round-off; the core turns the normals with the exact Rodrigues form,
        # solver/layout.py, Layout.geometry). BOUND = 10 x the measured value.
        assert np.abs(turned.normals - kinematic[rings]).max() <= 1.1e-15
        # The corners turn as a rigid body about the hinge line: the distance to the line is kept.
        axis, hinge = lay.hinge_axis[number], lay.hinge_point[number]

        def distance(points, axis=axis, hinge=hinge):
            arm = points - hinge
            return np.linalg.norm(arm - (arm @ axis)[..., None] * axis, axis=-1)

        np.testing.assert_allclose(distance(turned.corners), distance(lay.corners[rings]), atol=1e-15)
    # The sign (definition/parts.py, "Flap sign"): a positive flap angle moves the trailing edge
    # toward the lower side. The front foil is listed from port to starboard, so its upper side
    # is up (-z): the aft corners (2 and 3) of the port flap go to +z, those of the starboard
    # flap (-5 deg) go to -z.
    port, stbd = p.flaps["front_foil.flaps[0]"], p.flaps["front_foil.flaps[1]"]
    rings0 = offset + scene(boat, mesh).parts[0].flaps[0].rings
    rings1 = offset + scene(boat, mesh).parts[0].flaps[1].rings
    assert np.all(port.corners[:, 2:, 2] > lay.corners[rings0][:, 2:, 2])
    assert np.all(stbd.corners[:, 2:, 2] < lay.corners[rings1][:, 2:, 2])
    # At zero the turned rings are the rings of the layout.
    zero = pose(scene(boat, mesh), {})
    np.testing.assert_allclose(zero.flaps["front_foil.flaps[0]"].corners, lay.corners[rings0], rtol=0, atol=1e-16)
    np.testing.assert_array_equal(zero.flaps["front_foil.flaps[0]"].normals, lay.normals[rings0])


def test_a_failed_gate_still_gives_a_scene(reference):
    boat, _ = reference
    plan = _plan(boat, dt_s=0.02)
    with pytest.raises(GateFailed):
        hs.mesh(boat, plan)
    unchecked = hs.mesh_unchecked(boat, plan)
    assert not unchecked.report.passed
    s = scene(boat, unchecked)
    assert [p.name for p in s.parts] == ["front_foil", "front_strut", "elevator", "rudder"]
    assert s.parts[0].loft_points is unchecked.lofts["front_foil"].points
    assert pose(s, {"yaw.angle": 0.1}).frames["aft_yaw"][0][0, 1] == pytest.approx(-math.sin(0.1))


def test_a_craft_with_no_mesh_key_uses_the_display_plan():
    craft = hs.craft.load(TWIN)
    assert craft.plan is None
    plan = display_plan(craft.vessel)
    assert (plan.dt_s, plan.reference_speed_ms, plan.speed_range_ms) == (0.005, 6.0, (4.0, 10.0))
    assert plan.id == _plan(craft.vessel).id
    made = hs.mesh_unchecked(craft.vessel, plan)
    assert scene(craft.vessel, made, plan_is_display=True).plan_is_display is True
    assert scene(craft.vessel, made).plan_is_display is False


def test_an_unknown_signal_is_an_error_with_the_nearest_name(reference):
    boat, mesh = reference
    with pytest.raises(UnknownKeys, match=r"yaw\.angel.*did you mean yaw\.angle\?") as error:
        pose(scene(boat, mesh), {"yaw.angel": 0.1})
    assert error.value.data["nearest"] == "yaw.angle"
    known = error.value.data["known"]
    assert isinstance(known, list) and "flap_port.angle" in known and "yaw.rate" not in known
    with pytest.raises(UnknownKeys, match="motor.speed"):           # a signal, not an angle
        pose(scene(boat, mesh), {"motor.speed": 1.0})
    with pytest.raises(InvalidDefinition, match="yaw.angle"):
        pose(scene(boat, mesh), {"yaw.angle": "0.1"})  # type: ignore[dict-item]


def test_an_angle_outside_the_servo_limits_is_shown_and_named(reference):
    boat, mesh = reference
    p = pose(scene(boat, mesh), {"yaw.angle": 0.5, "rake.angle": -0.26, "flap_stbd.angle": -0.4})
    assert p.outside == ("flap_stbd.angle", "yaw.angle")            # limits +-0.35, +-0.26 (at the limit)
    m = boat.frames.motion(Frame("aft_yaw"), {boat.parts.rake.angle: -0.26, boat.parts.yaw.angle: 0.5})
    np.testing.assert_array_equal(p.frames["aft_yaw"][0], m.rotation)
    with pytest.raises(LooksLikeDegrees):                            # the rule of the core
        pose(scene(boat, mesh), {"yaw.angle": 5.0})


@pytest.fixture(scope="module")
def cat_mass_craft():
    craft = hs.craft.load(GUIDE / "cat_mass.yaml")
    assert craft.plan is not None
    return craft, scene(craft.vessel, hs.mesh(craft.vessel, craft.plan))


@pytest.fixture(scope="module")
def cat_mass(cat_mass_craft):
    return cat_mass_craft[1]


def test_scene_has_the_body_the_point_masses_and_the_radars(cat_mass):
    s = cat_mass
    rigid = s.vessel.rigid_body()
    assert isinstance(s.body, BodyScene)
    assert s.body.mass_kg == pytest.approx(71.1 - 0.8)
    np.testing.assert_array_equal(s.body.cg_m, rigid.cg_m)
    np.testing.assert_array_equal(s.body.inertia_cg_kgm2, rigid.inertia_cg_kgm2)
    assert all(isinstance(item, PointMassScene) for item in s.point_masses)
    assert [m.name for m in s.point_masses] == ["rudder_mass_stbd", "rudder_mass_port"]
    assert [m.mass_kg for m in s.point_masses] == [0.4, 0.4]
    assert [m.frame for m in s.point_masses] == ["rake_stbd", "rake_port"]
    frames = {part.name: part.frame for part in s.parts}
    assert [m.frame for m in s.point_masses] == [frames["rudder_stbd"], frames["rudder_port"]]
    stbd, port = (m.position_m for m in s.point_masses)
    assert stbd[1] > 0.0
    np.testing.assert_allclose(port, stbd * np.array([1.0, -1.0, 1.0]), rtol=0.0, atol=1e-15)
    (radar,) = s.radars
    assert isinstance(radar, RadarScene)
    assert (radar.name, radar.frame) == ("radar", "body")
    np.testing.assert_array_equal(radar.position_m, [0.9, 0.0, -0.07])
    np.testing.assert_array_equal(radar.boresight, [0.0, 0.0, 1.0])
    arrays = [s.body.cg_m, s.body.inertia_cg_kgm2, *(m.position_m for m in s.point_masses),
              radar.position_m, radar.boresight]
    assert not any(array.flags.writeable for array in arrays)


class _RadarParts(NamedTuple):
    body: hs.RigidBody
    foil: hs.Foil
    radar: hs.HeightRadar


def test_a_boresight_of_the_scene_is_a_unit_vector(reference):
    boat, _ = reference
    foil = dataclasses.replace(boat.parts.front_foil, flaps=())     # no servo on this boat
    radar = hs.HeightRadar("radar", (0.0, 0.0, 0.0), boresight=(1.0, 0.0, 1.0))
    vessel = hs.Vessel("tilted", _RadarParts(_body(), foil, radar))
    s = scene(vessel, hs.mesh_unchecked(vessel, _plan(vessel)))
    np.testing.assert_allclose(s.radars[0].boresight, [np.sqrt(0.5), 0.0, np.sqrt(0.5)], rtol=0.0, atol=1e-15)


def test_mass_totals_of_the_sample_craft(cat_mass):
    totals = hs.export.mass_totals(cat_mass)
    assert isinstance(totals, body.MassTotals)
    assert totals.mass_kg == pytest.approx(71.1)
    assert totals.cg_m[1] == pytest.approx(0.0, abs=1e-12)        # symmetric craft
    vessel = cat_mass.vessel
    zero = {signal: 0.0 for signal in vessel.frames.joint_signals()}
    expected = body.totals_of(body.mass_matrix(vessel, zero))
    assert totals.mass_kg == expected.mass_kg
    for name in ("cg_m", "inertia_cg_kgm2", "axes", "principal_kgm2", "gyration_m"):
        np.testing.assert_array_equal(getattr(totals, name), getattr(expected, name))
    # The point masses are aft and low: the total centre of gravity is aft of and below the body one.
    assert totals.cg_m[0] < 0.0 and totals.cg_m[2] > 0.0


def test_mass_totals_of_a_craft_with_no_point_mass_is_the_body():
    craft = hs.craft.load(GUIDE / "cat.yaml")
    s = scene(craft.vessel, hs.mesh(craft.vessel, craft.plan))
    assert s.point_masses == () and s.radars == ()
    totals = mass_totals(s)
    rigid = craft.vessel.rigid_body()
    assert totals.mass_kg == rigid.mass_kg == s.body.mass_kg
    np.testing.assert_allclose(totals.cg_m, rigid.cg_m, rtol=0.0, atol=1e-15)
    np.testing.assert_allclose(totals.inertia_cg_kgm2, rigid.inertia_cg_kgm2, rtol=0.0, atol=1e-12)
    np.testing.assert_array_equal(totals.axes, np.eye(3))


def test_a_propeller_of_the_scene_names_its_shaft_signal():
    craft = hs.craft.load(MINIPOC)
    s = scene(craft.vessel, hs.mesh_unchecked(craft.vessel, craft.plan))
    assert [(p.name, p.signal) for p in s.propellers] == [
        ("prop_port", "shaft_port.speed"), ("prop_stbd", "shaft_stbd.speed")]
    assert s.point_masses == ()                                     # the MiniPOC has no point mass
    assert [r.name for r in s.radars] == ["radar_port", "radar_stbd"]


def test_mass_totals_moves_a_point_mass_with_its_frame(cat_mass):
    s = cat_mass
    angles = {"yaw_stbd.angle": 0.2, "yaw_port.angle": 0.2}
    moved = pose(s, angles)
    shift = np.zeros(3)
    for mass in s.point_masses:
        rotation, position = moved.frames[mass.frame]
        move = rotation @ mass.position_m + position - mass.position_m
        assert np.linalg.norm(move) > 0.01                          # the yaw moves the mass
        shift += mass.mass_kg * move
    rest, turned = mass_totals(s), mass_totals(s, angles)
    assert turned.mass_kg == rest.mass_kg
    np.testing.assert_allclose(turned.cg_m - rest.cg_m, shift / 71.1, rtol=0.0, atol=1e-15)
    assert np.linalg.norm(turned.cg_m - rest.cg_m) > 1e-5


def test_mass_totals_takes_the_angles_with_the_rules_of_pose(cat_mass):
    with pytest.raises(UnknownKeys, match=r"yaw_stbd\.angel.*did you mean yaw_stbd\.angle\?"):
        mass_totals(cat_mass, {"yaw_stbd.angel": 0.1})
    with pytest.raises(InvalidDefinition, match="yaw_stbd.angle"):
        mass_totals(cat_mass, {"yaw_stbd.angle": "0.1"})  # type: ignore[dict-item]
    with pytest.raises(LooksLikeDegrees):
        mass_totals(cat_mass, {"yaw_stbd.angle": 5.0})


def test_the_records_are_read_only(reference):
    boat, mesh = reference
    s = scene(boat, mesh)
    p = pose(scene(boat, mesh), {"flap_port.angle": 0.1})
    part = s.parts[0]
    arrays = [part.loft_station, part.loft_around, part.lattice_corners, *part.outlines, part.flaps[0].hinge_a,
              part.flaps[0].hinge_b, part.flaps[0].rings, part.flaps[0].trailing_edge, s.frames[1].pivot, s.frames[1].axis,
              s.propellers[0].centre_m, s.propellers[0].axis, *(a for pair in p.frames.values() for a in pair),
              p.flaps["front_foil.flaps[0]"].corners, p.flaps["front_foil.flaps[0]"].normals,
              p.flaps["front_foil.flaps[0]"].trailing_edge]
    assert not any(array.flags.writeable for array in arrays)
    with pytest.raises(TypeError):
        p.frames["x"] = (np.eye(3), np.zeros(3))  # type: ignore[index]
    with pytest.raises(AttributeError):
        s.plan_is_display = True  # type: ignore[misc]


def test_a_mesh_of_another_vessel_is_refused(reference):
    boat, mesh = reference
    other = _pod_boat(boat.parts.front_foil)
    with pytest.raises(InvalidDefinition, match="the mesh was made for the vessel"):
        scene(other, mesh)


def _body():
    return hs.RigidBody("body", mass_kg=10.0, cg_m=(0.0, 0.0, 0.0),
                        inertia_cg_kgm2=((1.0, 0.0, 0.0), (0.0, 1.0, 0.0), (0.0, 0.0, 1.0)))


class _PodParts(NamedTuple):
    body: hs.RigidBody
    foil: hs.Foil
    pod: hs.Pod


def _pod_boat(foil):
    foil = dataclasses.replace(foil, flaps=())                      # no servo on this boat
    pod = hs.Pod("pod", nose_m=(0.2, 0.0, 0.45), stations=((0.0, 0.0), (0.1, 0.03), (0.4, 0.03), (0.5, 0.0)))
    return hs.Vessel("pod_boat", _PodParts(_body(), foil, pod))


def test_a_pod_has_its_loft_and_no_lattice(reference):
    boat, _ = reference
    vessel = _pod_boat(boat.parts.front_foil)
    made = hs.mesh_unchecked(vessel, _plan(vessel))
    pod = scene(vessel, made).parts[1]
    loft = made.lofts["pod"]
    assert (pod.name, pod.kind, pod.frame, pod.lattice_corners, pod.outlines, pod.flaps) == (
        "pod", "pod", "body", None, (), ())
    assert pod.end_faces == (range(0), range(0)) and pod.end_quads == (range(0), range(0))
    rings = len(loft.loops) - 1
    assert rings == 2 and loft.loops[-1] == 80 and len(pod.loft_points) == 82
    np.testing.assert_array_equal(pod.loft_station, [0] * 40 + [1] * 40 + [0, 1])   # nose, then tail
    np.testing.assert_array_equal(pod.loft_around, np.concatenate((np.arange(40) / 40, np.arange(40) / 40, [0.0, 0.0])))


# Fix 1: the formulas of the doc texts, flaps on every copy, a flap with its joint.

REFERENCE_TOP = ROOT / "vessels" / "reference" / "reference.yaml"


def _rodrigues(axis, angle):
    k = np.array([[0.0, -axis[2], axis[1]], [axis[2], 0.0, -axis[0]], [-axis[1], axis[0], 0.0]])
    return np.eye(3) + math.sin(angle) * k + (1.0 - math.cos(angle)) * (k @ k)


def test_a_pivot_and_an_axis_move_with_the_pose_of_the_parent_frame():
    # The sentence of the FrameScene doc text: after a motion, the pivot is at
    # `R_parent @ pivot + p_parent` and the axis is `R_parent @ axis`.
    turn, tilt = (hs.Servo(n, time_constant_s=0.05, limits_rad=(-0.5, 0.5)) for n in ("turn", "tilt"))
    tree = hs.FrameTree()
    a = tree.revolute("a", at_m=(1.0, 0.0, 0.2), axis=(0.0, 0.0, 1.0), angle=turn.angle)
    b = tree.revolute("b", parent=a, at_m=(0.5, 0.1, 0.0), axis=(1.0, 0.0, 0.0), angle=tilt.angle)

    class Parts(NamedTuple):
        body: hs.RigidBody
        turn: hs.Servo
        tilt: hs.Servo

    vessel = hs.Vessel("chain", Parts(_body(), turn, tilt), frames=tree)
    s = scene(vessel, hs.mesh(vessel, _plan(vessel)))
    p = pose(s, {"turn.angle": 0.3, "tilt.angle": -0.2})
    angles = {turn.angle: 0.3, tilt.angle: -0.2}
    child = {f.name: f for f in s.frames}["b"]
    assert child.parent == "a" and child.axis is not None
    rotation, position = p.frames[child.parent]
    np.testing.assert_allclose(rotation @ child.pivot + position, tree.pose(b, angles).position_m, rtol=0, atol=1e-15)
    np.testing.assert_allclose(rotation @ child.axis, tree.pose(a, angles).rotation @ [1.0, 0.0, 0.0], rtol=0, atol=1e-15)
    own_rotation, own_position = p.frames["b"]                       # the frame's own pose: the same
    np.testing.assert_allclose(own_rotation @ child.pivot + own_position, rotation @ child.pivot + position, rtol=0, atol=1e-15)
    np.testing.assert_allclose(own_rotation @ child.axis, rotation @ child.axis, rtol=0, atol=1e-15)


def _flap_rows(s, part_name, number):
    lay = s.layout
    index = lay.part_names.index(part_name)
    offset = int(np.flatnonzero(lay.ring_part == index)[0])
    part = next(p for p in s.parts if p.name == part_name)
    return part, offset + part.flaps[number].rings


def test_the_flap_sign_on_a_reflected_copy_and_on_the_port_half_of_a_symmetric_foil():
    # definition/parts.py, "Flap sign": a positive flap angle moves the trailing edge toward the
    # lower side; these foils have their upper side up (-z), so the aft corners go to +z. The
    # reflected copy keeps the sign of its flap (craft/place.py, "A flap keeps its sign").
    craft = hs.craft.load(TWIN)
    twin = scene(craft.vessel, hs.mesh_unchecked(craft.vessel, display_plan(craft.vessel)))
    craft = hs.craft.load(REFERENCE_TOP)                            # front_foil: symmetric: true
    symmetric = scene(craft.vessel, hs.mesh(craft.vessel, craft.plan))  # type: ignore[arg-type]
    cases = [(twin, "elevator_stbd", 0, 1.0), (twin, "elevator_port", 0, -1.0),
             (symmetric, "front_foil", 0, -1.0)]                    # side: the sign of y
    for s, name, number, side in cases:
        part, rings = _flap_rows(s, name, number)
        signal = part.flaps[number].signal
        assert np.sign(s.layout.corners[rings][:, :, 1].mean()) == side
        for angle in (0.1, -0.1):
            turned = pose(s, {signal: angle}).flaps[f"{name}.flaps[{number}]"]
            dz = turned.corners[:, 2:, 2] - s.layout.corners[rings][:, 2:, 2]
            assert np.all(np.sign(dz) == np.sign(angle)), (name, angle)
            kinematic = s.layout.geometry({_signal(s, signal): angle}).normals_kinematic[rings]
            # Measured: 1.1e-16 on each copy (as on the reference boat). Bound: 10 x.
            assert np.abs(turned.normals - kinematic).max() <= 1.1e-15


def _signal(s, text):
    return next(p.angle for p in s.vessel.parts if isinstance(p, hs.Servo) and str(p.angle) == text)


def _on_polyline(points, line):
    """The distance of each point to the polyline `line` (k, 3)."""
    start, along = line[:-1], np.diff(line, axis=0)
    t = np.clip(np.einsum("pkj,kj->pk", points[:, None] - start, along) / np.sum(along * along, axis=1), 0.0, 1.0)
    return np.min(np.linalg.norm(points[:, None] - (start + t[..., None] * along), axis=-1), axis=1)


def test_the_trailing_edge_of_a_flap_turns_about_the_hinge_line(reference):
    # The nodes of FlapScene.trailing_edge are on the trailing edge of the loft (at each loft
    # station: the trailing-edge point of a closed trailing edge, the middle of the upper and the
    # lower trailing-edge point of an open one), not a quarter of a ring chord behind it. Each
    # node moves on a circle about the hinge line: by 2 d sin(angle / 2), with d its distance to
    # the line. A trailing-edge node of the same part outside the flap does not move.
    craft = hs.craft.load(TWIN)
    mesh = hs.mesh_unchecked(craft.vessel, display_plan(craft.vessel))
    s = scene(craft.vessel, mesh)
    part = next(p for p in s.parts if p.name == "elevator_stbd")
    flap = part.flaps[0]                                              # eta 0 to 0.4 of the span
    at_edge = (part.loft_around == 0.0) | (part.loft_around == 1.0)    # Loft.places: 0 and 1 at the edge
    edge = np.array([part.loft_points[at_edge & (part.loft_station == j)].mean(axis=0)
                     for j in range(len(part.outlines))])
    # Measured: 0.0 m. Bound: 1e-12 m (round-off of the loft and of the lattice).
    assert _on_polyline(flap.trailing_edge, edge).max() <= 1e-12
    start = edge[np.argmin(np.abs(edge[:, 1] - flap.trailing_edge[0, 1]))]
    assert abs(flap.trailing_edge[0, 1] - start[1]) < 0.01           # the flap starts at the first station
    assert flap.trailing_edge[-1, 1] < edge[:, 1].max() - 0.1        # and ends 0.1 m or more before the tip
    angle = 0.12
    turned = pose(s, {"flap_stbd.angle": angle}).flaps["elevator_stbd.flaps[0]"]
    axis = (flap.hinge_b - flap.hinge_a) / np.linalg.norm(flap.hinge_b - flap.hinge_a)
    arm = flap.trailing_edge - flap.hinge_a
    d = np.linalg.norm(arm - (arm @ axis)[:, None] * axis, axis=1)
    assert np.all(d > 0.01)
    moved = np.linalg.norm(turned.trailing_edge - flap.trailing_edge, axis=1)
    np.testing.assert_allclose(moved, 2.0 * d * math.sin(angle / 2.0), rtol=0, atol=1e-15)
    np.testing.assert_allclose(turned.trailing_edge, (flap.trailing_edge - flap.hinge_a) @ _rodrigues(axis, angle).T
                               + flap.hinge_a, rtol=0, atol=1e-15)
    # The aft corners of the last ring row are a quarter of a ring chord behind the trailing edge:
    # they move more than the trailing edge.
    chord = mesh.lattices["elevator_stbd"].flap.shape[1]
    last = flap.rings % chord == chord - 1
    assert part.lattice_corners is not None
    aft = np.linalg.norm(turned.corners[last][:, 2:] - part.lattice_corners[flap.rings[last]][:, 2:], axis=-1)
    assert aft.mean() > moved.mean() * 1.05
    # Outside the flap: the front foil of the reference boat has two flaps, port (y < 0) and
    # starboard (y > 0). With the starboard flap only, the port trailing edge does not move.
    boat, boat_mesh = reference
    front = scene(boat, boat_mesh).parts[0]
    port, stbd = front.flaps
    assert np.all(port.trailing_edge[:, 1] <= 0.0) and np.all(stbd.trailing_edge[:, 1] >= 0.0)
    p = pose(scene(boat, boat_mesh), {"flap_stbd.angle": angle})
    np.testing.assert_allclose(p.flaps["front_foil.flaps[0]"].trailing_edge, port.trailing_edge, rtol=0, atol=1e-16)
    assert np.all(np.linalg.norm(p.flaps["front_foil.flaps[1]"].trailing_edge - stbd.trailing_edge, axis=1) > 1e-4)


def test_a_flap_moved_with_the_joint_of_its_frame():
    # The flap of elevator_stbd turns about its hinge, and its frame yaw_stbd moves with rake_stbd
    # and yaw_stbd. FlapPose is in the frame of the part at zero angles: the frame pose then moves
    # it to the place of the simulator (Layout.geometry at the same angles).
    craft = hs.craft.load(TWIN)
    s = scene(craft.vessel, hs.mesh_unchecked(craft.vessel, display_plan(craft.vessel)))
    angles = {"flap_stbd.angle": 0.12, "rake_stbd.angle": 0.05, "yaw_stbd.angle": -0.1}
    p = pose(s, angles)
    part, rings = _flap_rows(s, "elevator_stbd", 0)
    rotation, position = p.frames[part.frame]
    turned = p.flaps["elevator_stbd.flaps[0]"]
    geometry = s.layout.geometry({_signal(s, k): v for k, v in angles.items()})
    # Measured: 2.2e-16 for the normals, 2.2e-16 m for the corners. Bound: 10 x the measured value.
    assert np.abs(turned.normals @ rotation.T - geometry.normals_kinematic[rings]).max() <= 2.2e-15
    number = list(s.layout.flap_signals).index(_signal(s, "flap_stbd.angle"))
    hinge = rotation @ s.layout.hinge_point[number] + position
    axis = rotation @ s.layout.hinge_axis[number]
    expected = (geometry.corners[rings] - hinge) @ _rodrigues(axis, 0.12).T + hinge
    assert np.abs(turned.corners @ rotation.T + position - expected).max() <= 2.2e-15


# The scene of a piece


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


def test_a_place_that_a_piece_writes_as_numbers_has_those_numbers(tmp_path):
    craft = hs.craft.load(piece_craft.write(tmp_path))
    s = scene(craft.vessel, hs.mesh_unchecked(craft.vessel, display_plan(craft.vessel)))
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
    assert dict(fin.final) == {"tab": "tab_stbd", "fin": "fin_stbd", "sensor": "sensor_stbd"}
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


def test_a_piece_that_the_craft_does_not_have_and_a_scene_of_another_craft_are_refused(cat_mass_craft):
    craft, s = cat_mass_craft
    with pytest.raises(InvalidDefinition, match=r"no piece 'aftt'; did you mean 'aft'\?.*front_strut, aft"):
        piece_scene(s, craft, "aftt")
    other = hs.craft.load(GUIDE / "cat.yaml")
    with pytest.raises(InvalidDefinition, match="the scene was made for the vessel"):
        piece_scene(s, other, "aft")
