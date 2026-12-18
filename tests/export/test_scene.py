# tests/export/test_scene.py
import dataclasses
import math
from pathlib import Path

import numpy as np
import pytest
from built_crafts import twin_elevators, two_masses, typed_minipoc
from panel_wing import panel_craft, panel_solve

import hydrosandbox as hs
from hydrosandbox.definition.craft import frame_tree_of
from hydrosandbox.errors import GateFailed, InvalidDefinition, LooksLikeDegrees, UnknownKeys
from hydrosandbox.export.scene import (
    BodyScene,
    FlapPose,
    FlapScene,
    FrameScene,
    PartScene,
    PointMassScene,
    Poses,
    PropellerScene,
    RadarScene,
    Scene,
    display_solve,
    mass_totals,
    pose,
    scene,
)
from hydrosandbox.handles import Frame
from hydrosandbox.sim import body
from hydrosandbox.solver.layout import layout


def _plan(vessel, dt_s=0.005):
    return hs.Solve(dt_s=dt_s, reference_speed_ms=6.0, speed_range_ms=(4.0, 10.0))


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
    assert [p.frame for p in s.parts] == ["body", "body", "yaw", "yaw"]
    for part in s.parts:                                             # the arrays of the loft as they are
        loft = mesh.lofts[part.name]
        assert part.loft_points is loft.points and part.loft_quads is loft.quads and part.loft_tris is loft.tris
    np.testing.assert_array_equal(s.parts[0].loft_points, mesh.lofts[s.parts[0].name].points)
    assert s.solve_is_display is False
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
        "rake", "body", "joint", (-0.26, 0.26), "rake.angle")
    assert (yaw.name, yaw.parent, yaw.kind, yaw.limits_rad, yaw.signal) == (
        "yaw", "rake", "joint", (-0.35, 0.35), "yaw.angle")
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
    # A mount turned 90 degrees about z, then a joint about its own x axis: 0.5 m along x of
    # the mount, given in body axes as (1, 0.5, 0) with the axis (0, 1, 0).
    turned = hs.Mount("turned", (1.0, 0.0, 0.0), ((0.0, -1.0, 0.0), (1.0, 0.0, 0.0), (0.0, 0.0, 1.0)))
    tilt = hs.Joint("tilt", (1.0, 0.5, 0.0), (0.0, 1.0, 0.0), limits_rad=(-0.2, 0.3), parent=turned)
    weight = hs.PointMass("weight", 0.1, (1.0, 0.5, 0.0), on=tilt)
    vessel = hs.Craft("tilt", [weight], body=_body(), actuators=[hs.FirstOrder("tilt", tilt, 0.05)])
    frames = {f.name: f for f in scene(vessel, hs.mesh(vessel, _plan(vessel))).frames}
    assert frames["turned"].kind == "mount" and frames["turned"].axis is None and frames["turned"].signal is None
    np.testing.assert_allclose(frames["tilt"].pivot, [1.0, 0.5, 0.0], atol=1e-15)
    assert frames["tilt"].axis is not None
    np.testing.assert_allclose(frames["tilt"].axis, [0.0, 1.0, 0.0], atol=1e-15)
    assert frames["tilt"].limits_rad == (-0.2, 0.3)


def test_poses_are_the_motion_of_the_frame_tree(reference):
    boat, mesh = reference
    angles = {"rake.angle": 0.05, "yaw.angle": 0.1}
    p = pose(scene(boat, mesh), angles)
    assert isinstance(p, Poses)
    signals = {boat.thing("rake", hs.Joint).angle: 0.05, boat.thing("yaw", hs.Joint).angle: 0.1}
    assert list(p.frames) == ["body", "rake", "yaw"]
    for frame in frame_tree_of(boat).frames():                              # yaw is a child of rake
        m = frame_tree_of(boat).motion(frame, signals)
        np.testing.assert_array_equal(p.frames[frame.name][0], m.rotation)
        np.testing.assert_array_equal(p.frames[frame.name][1], m.position_m)
    # A signal that is not given is 0: rake does not move.
    p = pose(scene(boat, mesh), {"yaw.angle": 0.1})
    np.testing.assert_array_equal(p.frames["rake"][0], np.eye(3))
    m = frame_tree_of(boat).motion(Frame("yaw"), {boat.thing("rake", hs.Joint).angle: 0.0, boat.thing("yaw", hs.Joint).angle: 0.1})
    np.testing.assert_array_equal(p.frames["yaw"][0], m.rotation)
    assert p.outside == ()


def test_the_turned_rings_of_a_flap_have_the_kinematic_normals(reference):
    boat, mesh = reference
    lay = layout(boat, mesh)
    beta = math.radians(5.0)
    p = pose(scene(boat, mesh), {"flap_port.angle": beta, "flap_stbd.angle": -beta})
    assert list(p.flaps) == ["front_foil.flaps[0]", "front_foil.flaps[1]"]
    kinematic = lay.geometry({boat.thing("flap_port", hs.Flap).angle: beta, boat.thing("flap_stbd", hs.Flap).angle: -beta}).normals_kinematic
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
    assert pose(s, {"yaw.angle": 0.1}).frames["yaw"][0][0, 1] == pytest.approx(-math.sin(0.1))


def test_a_vessel_with_no_solve_uses_the_display_solve():
    vessel = hs.reference_boat()
    solve = display_solve()
    assert (solve.dt_s, solve.reference_speed_ms, solve.speed_range_ms) == (0.005, 6.0, (4.0, 10.0))
    assert solve.mesh_id == _plan(vessel).mesh_id
    made = hs.mesh_unchecked(vessel, solve)
    assert scene(vessel, made, solve_is_display=True).solve_is_display is True
    assert scene(vessel, made).solve_is_display is False


def test_an_unknown_signal_is_an_error_with_the_nearest_name(reference):
    boat, mesh = reference
    with pytest.raises(UnknownKeys, match=r"yaw\.angel.*did you mean yaw\.angle\?") as error:
        pose(scene(boat, mesh), {"yaw.angel": 0.1})
    assert error.value.data["nearest"] == "yaw.angle"
    known = error.value.data["known"]
    assert isinstance(known, list) and "flap_port.angle" in known and "yaw.rate" not in known
    with pytest.raises(UnknownKeys, match="prop.speed"):            # a signal, not an angle
        pose(scene(boat, mesh), {"prop.speed": 1.0})
    with pytest.raises(InvalidDefinition, match="yaw.angle"):
        pose(scene(boat, mesh), {"yaw.angle": "0.1"})  # type: ignore[dict-item]


def test_an_angle_outside_the_travel_is_shown_and_named(reference):
    boat, mesh = reference
    p = pose(scene(boat, mesh), {"yaw.angle": 0.5, "rake.angle": -0.26, "flap_stbd.angle": -0.4})
    assert p.outside == ("flap_stbd.angle", "yaw.angle")            # limits +-0.35, +-0.26 (at the limit)
    m = frame_tree_of(boat).motion(Frame("yaw"), {boat.thing("rake", hs.Joint).angle: -0.26, boat.thing("yaw", hs.Joint).angle: 0.5})
    np.testing.assert_array_equal(p.frames["yaw"][0], m.rotation)
    with pytest.raises(LooksLikeDegrees):                            # the rule of the core
        pose(scene(boat, mesh), {"yaw.angle": 5.0})


@pytest.fixture(scope="module")
def masses():
    vessel, plan = two_masses()
    return scene(vessel, hs.mesh(vessel, plan))


def _total_mass_kg(s):
    """The mass of the whole craft from its definition: the rigid body and the point masses."""
    return s.craft.body.mass_kg + s.craft.part("rudder_mass_stbd", hs.PointMass).mass_kg + s.craft.part("rudder_mass_port", hs.PointMass).mass_kg


def test_scene_has_the_body_the_point_masses_and_the_radars(masses):
    s = masses
    rigid = s.craft.body
    assert isinstance(s.body, BodyScene)
    assert s.body.mass_kg == s.craft.body.mass_kg                     # the point masses are not in it
    np.testing.assert_array_equal(s.body.cg_m, rigid.cg_m)
    np.testing.assert_array_equal(s.body.inertia_cg_kgm2, rigid.inertia_cg_kgm2)
    assert all(isinstance(item, PointMassScene) for item in s.point_masses)
    assert [m.name for m in s.point_masses] == ["rudder_mass_stbd", "rudder_mass_port"]
    assert [m.mass_kg for m in s.point_masses] == [s.craft.part("rudder_mass_stbd", hs.PointMass).mass_kg, s.craft.part("rudder_mass_port", hs.PointMass).mass_kg]
    assert [m.frame for m in s.point_masses] == ["rake_stbd", "rake_port"]
    frames = {part.name: part.frame for part in s.parts}
    assert [m.frame for m in s.point_masses] == [frames["rudder_stbd"], frames["rudder_port"]]
    stbd, port = (m.position_m for m in s.point_masses)
    assert stbd[1] > 0.0
    np.testing.assert_allclose(port, stbd * np.array([1.0, -1.0, 1.0]), rtol=0.0, atol=1e-15)
    (radar,) = s.radars
    assert isinstance(radar, RadarScene)
    assert (radar.name, radar.frame) == ("radar", "body")
    np.testing.assert_array_equal(radar.position_m, s.craft.part("radar", hs.HeightRadar).position_m)
    np.testing.assert_array_equal(radar.boresight, [0.0, 0.0, 1.0])
    arrays = [s.body.cg_m, s.body.inertia_cg_kgm2, *(m.position_m for m in s.point_masses),
              radar.position_m, radar.boresight]
    assert not any(array.flags.writeable for array in arrays)


def test_a_boresight_of_the_scene_is_a_unit_vector(reference):
    boat, _ = reference
    foil = dataclasses.replace(boat.part("front_foil", hs.Foil), flaps=())     # no flap on this boat
    radar = hs.HeightRadar("radar", (0.0, 0.0, 0.0), boresight=(1.0, 0.0, 1.0))
    vessel = hs.Craft("tilted", [foil, radar], body=_body())
    s = scene(vessel, hs.mesh_unchecked(vessel, _plan(vessel)))
    np.testing.assert_allclose(s.radars[0].boresight, [np.sqrt(0.5), 0.0, np.sqrt(0.5)], rtol=0.0, atol=1e-15)


def test_mass_totals_of_a_craft_with_two_point_masses(masses):
    totals = hs.export.mass_totals(masses)
    assert isinstance(totals, body.MassTotals)
    assert totals.mass_kg == pytest.approx(_total_mass_kg(masses))
    assert totals.cg_m[1] == pytest.approx(0.0, abs=1e-12)        # symmetric craft
    vessel = masses.craft
    zero = {signal: 0.0 for signal in frame_tree_of(vessel).joint_signals()}
    expected = body.totals_of(body.mass_matrix(vessel, zero))
    assert totals.mass_kg == expected.mass_kg
    for name in ("cg_m", "inertia_cg_kgm2", "axes", "principal_kgm2", "gyration_m"):
        np.testing.assert_array_equal(getattr(totals, name), getattr(expected, name))
    # The point masses are aft and low: the total centre of gravity is aft of and below the body one.
    assert totals.cg_m[0] < 0.0 and totals.cg_m[2] > 0.0


def test_mass_totals_of_a_craft_with_no_point_mass_is_the_body(reference):
    boat, mesh = reference
    s = scene(boat, mesh)
    assert s.point_masses == () and s.radars == ()
    totals = mass_totals(s)
    rigid = boat.body
    assert totals.mass_kg == rigid.mass_kg == s.body.mass_kg
    np.testing.assert_allclose(totals.cg_m, rigid.cg_m, rtol=0.0, atol=1e-15)
    np.testing.assert_allclose(totals.inertia_cg_kgm2, rigid.inertia_cg_kgm2, rtol=0.0, atol=1e-12)
    np.testing.assert_array_equal(totals.axes, np.eye(3))


def test_a_propeller_of_the_scene_names_its_speed_signal():
    vessel, plan = typed_minipoc()
    s = scene(vessel, hs.mesh_unchecked(vessel, plan))
    assert [(p.name, p.signal) for p in s.propellers] == [
        ("prop_port", "prop_port.speed"), ("prop_stbd", "prop_stbd.speed")]
    assert s.point_masses == ()                                     # the MiniPOC has no point mass
    assert [r.name for r in s.radars] == ["radar_port", "radar_stbd"]


def test_mass_totals_moves_a_point_mass_with_its_frame(masses):
    # Only the yaw joints turn. Each point mass is on a rake frame, a child of a yaw frame: it
    # moves with the pose of the parent frame. The expected move comes from the definition: a
    # turn of `angle` about the axis of the yaw joint through its pivot (the parent of the yaw
    # frame is the body, so its `at_m` is in body axes).
    s = masses
    frames, parts = frame_tree_of(s.craft), s.craft
    angle = 0.2
    angles = {"yaw_stbd.angle": angle, "yaw_port.angle": angle}
    moved = pose(s, angles)
    shift = np.zeros(3)
    for mass, side in zip(s.point_masses, ("stbd", "port"), strict=True):
        yaw = Frame(f"yaw_{side}")
        assert frames.parent(Frame(mass.frame)) == yaw
        joint = frames.joint(yaw)
        assert joint is not None and joint.axis is not None and joint.parent == Frame("body")
        at = np.array(parts.part(f"rudder_mass_{side}", hs.PointMass).position_m)
        pivot = np.array(joint.at_m)
        move = _rodrigues(np.array(joint.axis), angle) @ (at - pivot) + pivot - at
        assert np.linalg.norm(move) > 0.01                          # the yaw moves the mass
        rotation, position = moved.frames[mass.frame]
        np.testing.assert_allclose(rotation @ mass.position_m + position - mass.position_m, move, rtol=0.0, atol=1e-15)
        shift += mass.mass_kg * move
    rest, turned = mass_totals(s), mass_totals(s, angles)
    assert turned.mass_kg == rest.mass_kg
    np.testing.assert_allclose(turned.cg_m - rest.cg_m, shift / _total_mass_kg(s), rtol=0.0, atol=1e-15)
    assert np.linalg.norm(turned.cg_m - rest.cg_m) > 1e-5


def test_mass_totals_takes_the_angles_with_the_rules_of_pose(masses):
    with pytest.raises(UnknownKeys, match=r"rake_stbd\.angel.*did you mean rake_stbd\.angle\?"):
        mass_totals(masses, {"rake_stbd.angel": 0.1})
    with pytest.raises(InvalidDefinition, match="rake_stbd.angle"):
        mass_totals(masses, {"rake_stbd.angle": "0.1"})  # type: ignore[dict-item]
    with pytest.raises(LooksLikeDegrees):
        mass_totals(masses, {"rake_stbd.angle": 5.0})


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
        s.solve_is_display = True  # type: ignore[misc]


def test_a_mesh_of_another_shape_is_refused(reference):
    boat, mesh = reference
    other = _pod_boat(boat.part("front_foil", hs.Foil))
    with pytest.raises(InvalidDefinition, match="the shape layer differs") as error:
        scene(other, mesh)
    assert error.value.data["layer"] == "shape"
    # Task 7: a craft with the shape of the mesh and another mass has a scene of that mesh.
    heavier = hs.Craft(boat.name, boat.parts, body=hs.Body(boat.body.mass_kg + 1.0, boat.body.cg_m,
                       inertia_cg_kgm2=boat.body.inertia_cg_kgm2), actuators=boat.actuators)
    assert scene(heavier, mesh).body.mass_kg == boat.body.mass_kg + 1.0


def _body():
    return hs.Body(mass_kg=10.0, cg_m=(0.0, 0.0, 0.0),
                   inertia_cg_kgm2=((1.0, 0.0, 0.0), (0.0, 1.0, 0.0), (0.0, 0.0, 1.0)))


def _pod_boat(foil):
    foil = dataclasses.replace(foil, flaps=())                      # no flap on this boat
    pod = hs.Pod("pod", nose_m=(0.2, 0.0, 0.45), stations=((0.0, 0.0), (0.1, 0.03), (0.4, 0.03), (0.5, 0.0)))
    return hs.Craft("pod_boat", [foil, pod], body=_body())


def test_a_pod_has_its_loft_and_no_lattice(reference):
    boat, _ = reference
    vessel = _pod_boat(boat.part("front_foil", hs.Foil))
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


@pytest.fixture(scope="module")
def twin():
    vessel, plan = twin_elevators()
    mesh = hs.mesh_unchecked(vessel, plan)
    return scene(vessel, mesh), mesh


def _rodrigues(axis, angle):
    k = np.array([[0.0, -axis[2], axis[1]], [axis[2], 0.0, -axis[0]], [-axis[1], axis[0], 0.0]])
    return np.eye(3) + math.sin(angle) * k + (1.0 - math.cos(angle)) * (k @ k)


def test_a_pivot_and_an_axis_move_with_the_pose_of_the_parent_frame():
    # The sentence of the FrameScene doc text: after a motion, the pivot is at
    # `R_parent @ pivot + p_parent` and the axis is `R_parent @ axis`.
    # The joint `tilt` is (0.5, 0.1, 0) from `turn`: in body axes (1.5, 0.1, 0.2).
    turn = hs.Joint("turn", (1.0, 0.0, 0.2), (0.0, 0.0, 1.0), limits_rad=(-0.5, 0.5))
    tilt = hs.Joint("tilt", (1.5, 0.1, 0.2), (1.0, 0.0, 0.0), limits_rad=(-0.5, 0.5), parent=turn)
    weight = hs.PointMass("weight", 0.1, (1.5, 0.1, 0.2), on=tilt)
    vessel = hs.Craft("chain", [weight], body=_body(),
                      actuators=[hs.FirstOrder(j.name, j, 0.05) for j in (turn, tilt)])
    tree, a, b = frame_tree_of(vessel), Frame("turn"), Frame("tilt")
    s = scene(vessel, hs.mesh(vessel, _plan(vessel)))
    p = pose(s, {"turn.angle": 0.3, "tilt.angle": -0.2})
    angles = {turn.angle: 0.3, tilt.angle: -0.2}
    child = {f.name: f for f in s.frames}["tilt"]
    assert child.parent == "turn" and child.axis is not None
    rotation, position = p.frames[child.parent]
    np.testing.assert_allclose(rotation @ child.pivot + position, tree.pose(b, angles).position_m, rtol=0, atol=1e-15)
    np.testing.assert_allclose(rotation @ child.axis, tree.pose(a, angles).rotation @ [1.0, 0.0, 0.0], rtol=0, atol=1e-15)
    own_rotation, own_position = p.frames["tilt"]                       # the frame's own pose: the same
    np.testing.assert_allclose(own_rotation @ child.pivot + own_position, rotation @ child.pivot + position, rtol=0, atol=1e-15)
    np.testing.assert_allclose(own_rotation @ child.axis, rotation @ child.axis, rtol=0, atol=1e-15)


def _flap_rows(s, part_name, number):
    lay = s.layout
    index = lay.part_names.index(part_name)
    offset = int(np.flatnonzero(lay.ring_part == index)[0])
    part = next(p for p in s.parts if p.name == part_name)
    return part, offset + part.flaps[number].rings


def test_the_flap_sign_on_a_reflected_copy_and_on_the_port_half_of_a_symmetric_foil(twin, reference):
    # definition/parts.py, "Flap sign": a positive flap angle moves the trailing edge toward the
    # lower side; these foils have their upper side up (-z), so the aft corners go to +z. The
    # mirror image (elevator_port: y -> -y, the sections in the opposite order) has a flap of the
    # same sign. The front foil of the reference boat is symmetric in y.
    mirrored, _ = twin
    symmetric = scene(*reference)
    cases = [(mirrored, "elevator_stbd", 0, 1.0), (mirrored, "elevator_port", 0, -1.0),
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
    return next(p.angle for p in s.craft.things() if not isinstance(p, hs.Propeller) and str(p.angle) == text)


def _on_polyline(points, line):
    """The distance of each point to the polyline `line` (k, 3)."""
    start, along = line[:-1], np.diff(line, axis=0)
    t = np.clip(np.einsum("pkj,kj->pk", points[:, None] - start, along) / np.sum(along * along, axis=1), 0.0, 1.0)
    return np.min(np.linalg.norm(points[:, None] - (start + t[..., None] * along), axis=-1), axis=1)


def test_the_trailing_edge_of_a_flap_turns_about_the_hinge_line(twin, reference):
    # The nodes of FlapScene.trailing_edge are on the trailing edge of the loft (at each loft
    # station: the trailing-edge point of a closed trailing edge, the middle of the upper and the
    # lower trailing-edge point of an open one), not a quarter of a ring chord behind it. Each
    # node moves on a circle about the hinge line: by 2 d sin(angle / 2), with d its distance to
    # the line. A trailing-edge node of the same part outside the flap does not move.
    s, mesh = twin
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


def test_a_flap_moved_with_the_joint_of_its_frame(twin):
    # The flap of elevator_stbd turns about its hinge, and its frame rake_stbd moves with rake_stbd
    # and its parent yaw_stbd. FlapPose is in the frame of the part at zero angles: the frame pose
    # then moves it to the place of the simulator (Layout.geometry at the same angles).
    s, _ = twin
    angles = {"flap_stbd.angle": 0.12, "rake_stbd.angle": 0.05, "yaw_stbd.angle": -0.1}
    p = pose(s, angles)
    part, rings = _flap_rows(s, "elevator_stbd", 0)
    rotation, position = p.frames[part.frame]
    turned = p.flaps["elevator_stbd.flaps[0]"]
    geometry = s.layout.geometry({_signal(s, k): v for k, v in angles.items()})
    # Measured: 1.1e-16 for the normals, 1.1e-16 m for the corners (2.2e-16 on the YAML twin of
    # before). Bound: 10 x the value of the YAML twin.
    assert np.abs(turned.normals @ rotation.T - geometry.normals_kinematic[rings]).max() <= 2.2e-15
    number = list(s.layout.flap_signals).index(_signal(s, "flap_stbd.angle"))
    hinge = rotation @ s.layout.hinge_point[number] + position
    axis = rotation @ s.layout.hinge_axis[number]
    expected = (geometry.corners[rings] - hinge) @ _rodrigues(axis, 0.12).T + hinge
    assert np.abs(turned.corners @ rotation.T + position - expected).max() <= 2.2e-15


def test_the_pose_of_a_flap_after_a_moving_panel_reads_the_row_of_the_flap():
    # `panel_craft(flapped_tail=True)`: the two panels of the wing have the rows 0 and 1 of the
    # flap arrays, the tail flap the row 2. The pose of the tail flap turns the rings of row 2
    # about the hinge of row 2. The panels of the wing are its pieces 0 and 1
    # (`tests/export/test_panel_scene.py`).
    craft = panel_craft(flapped_tail=True)
    mesh = hs.mesh_unchecked(craft, panel_solve())
    lay = layout(craft, mesh)
    flap = craft.thing("tail_flap", hs.Flap)
    row = lay.flap_signals.index(flap.angle)
    assert row == 2
    beta = 0.1
    p = pose(scene(craft, mesh), {"tail_flap.angle": beta})
    assert list(p.flaps) == ["wing.flaps[0]", "wing.flaps[1]", "tail.flaps[0]"]
    turned = p.flaps["tail.flaps[0]"]
    rings = np.flatnonzero(lay.ring_flap == row)
    assert np.all(lay.ring_part[rings] == lay.part_names.index("tail"))
    assert turned.corners.shape == (len(rings), 4, 3)
    kinematic = lay.geometry({flap.angle: beta}).normals_kinematic
    # The bound of `test_the_turned_rings_of_a_flap_have_the_kinematic_normals`.
    assert np.abs(turned.normals - kinematic[rings]).max() <= 1.1e-15
    axis, hinge = lay.hinge_axis[row], lay.hinge_point[row]
    arm = turned.corners - hinge
    rest = lay.corners[rings] - hinge
    np.testing.assert_allclose(np.linalg.norm(arm - (arm @ axis)[..., None] * axis, axis=-1),
                               np.linalg.norm(rest - (rest @ axis)[..., None] * axis, axis=-1),
                               atol=1e-15)


MINIPOC = Path(__file__).resolve().parents[2] / "vessels" / "minipoc" / "minipoc.py"


def _frame_craft(name):
    if name == "minipoc":
        return hs.load(MINIPOC, params={}).craft
    return twin_elevators()[0]


def _by_tree(craft, angles):
    """The frames by the frame tree directly (not by `_frame_poses`): the check is independent."""
    tree = frame_tree_of(craft)
    joints = {signal: angles.get(str(signal), 0.0) for signal in tree.joint_signals()}
    return {f.name: tree.motion(f, joints) for f in tree.frames()}


@pytest.mark.parametrize("name, angle_sets", [
    ("minipoc", [{"yaw_stbd.angle": 0.05, "rake_stbd.angle": -0.1},
                 {"yaw_port.angle": 0.2, "rake_port.angle": 0.07, "rake_stbd.angle": 0.03}]),
    ("twin", [{"yaw_stbd.angle": 0.05, "rake_stbd.angle": -0.1},
              {"yaw_port.angle": -0.2, "rake_port.angle": 0.07}]),
])
def test_frame_motion_equals_the_frame_tree_and_the_frames_of_pose(name, angle_sets):
    """The MiniPOC and the twin-elevator craft each have a chain of two joints (a yaw joint, then
    a rake joint below it) on each side and the frame `body` with no joint."""
    from hydrosandbox.export.scene import frame_motion
    craft = _frame_craft(name)
    for angles in angle_sets:
        moved = frame_motion(craft, angles)
        expected = _by_tree(craft, angles)
        assert list(moved) == list(expected)
        for frame, (rotation, position) in moved.items():
            np.testing.assert_array_equal(rotation, expected[frame].rotation)
            np.testing.assert_array_equal(position, expected[frame].position_m)
            assert not rotation.flags.writeable and not position.flags.writeable
        assert any(not np.array_equal(r, np.eye(3)) for r, _ in moved.values())
    with pytest.raises(TypeError):
        moved["body"] = (np.eye(3), np.zeros(3))  # type: ignore[index]


def test_frame_motion_equals_the_frames_of_pose(reference):
    from hydrosandbox.export.scene import frame_motion
    boat, mesh = reference
    s = scene(boat, mesh)
    for angles in ({"rake.angle": 0.05, "yaw.angle": 0.1}, {"yaw.angle": -0.2}):
        moved, poses = frame_motion(boat, angles), pose(s, angles).frames
        assert list(moved) == list(poses)
        for name, (rotation, position) in moved.items():
            np.testing.assert_array_equal(rotation, poses[name][0])
            np.testing.assert_array_equal(position, poses[name][1])


def test_frame_motion_of_one_joint_is_the_rodrigues_turn_about_its_axis():
    """Hand-computed: yaw_stbd (the starboard joint) turns about z (down) by 0.05 rad about its
    pivot `a`; its child rake_stbd follows with the same turn; `body` and the port frames do not
    move."""
    from hydrosandbox.export.scene import frame_motion
    craft = twin_elevators()[0]
    c, s_ = math.cos(0.05), math.sin(0.05)
    turn = np.array([[c, -s_, 0.0], [s_, c, 0.0], [0.0, 0.0, 1.0]])
    pivot = np.array([-0.8, 0.6, 0.0])
    moved = frame_motion(craft, {"yaw_stbd.angle": 0.05})
    for frame in ("yaw_stbd", "rake_stbd"):
        np.testing.assert_allclose(moved[frame][0], turn, atol=1e-15)
        np.testing.assert_allclose(moved[frame][1], pivot - turn @ pivot, atol=1e-15)
    for frame in ("body", "yaw_port", "rake_port"):
        np.testing.assert_array_equal(moved[frame][0], np.eye(3))
        np.testing.assert_array_equal(moved[frame][1], np.zeros(3))


def test_frame_motion_accepts_a_flap_angle_and_moves_no_frame():
    from hydrosandbox.export.scene import frame_motion
    craft = twin_elevators()[0]
    moved = frame_motion(craft, {"flap_stbd.angle": 0.1})
    for rotation, position in moved.values():
        np.testing.assert_array_equal(rotation, np.eye(3))
        np.testing.assert_array_equal(position, np.zeros(3))


def test_frame_motion_at_no_angle_is_the_identity_for_the_body_frame(reference):
    from hydrosandbox.export.scene import frame_motion
    boat, _ = reference
    for angles in ({}, {"yaw.angle": 0.1}):
        rotation, position = frame_motion(boat, angles)["body"]
        np.testing.assert_array_equal(rotation, np.eye(3))
        np.testing.assert_array_equal(position, np.zeros(3))


def test_frame_motion_refuses_an_unknown_angle_name(reference):
    from hydrosandbox.export.scene import frame_motion
    boat, mesh = reference
    with pytest.raises(UnknownKeys, match=r"frame_motion.*yaw\.angel.*did you mean yaw\.angle\?"):
        frame_motion(boat, {"yaw.angel": 0.1})
    with pytest.raises(UnknownKeys, match=r"^pose of craft"):
        pose(scene(boat, mesh), {"yaw.angel": 0.1})
    with pytest.raises(LooksLikeDegrees):
        frame_motion(boat, {"yaw.angle": 20.0})


def test_outside_names_the_angles_outside_their_travel_with_no_mesh(reference):
    from hydrosandbox.export.scene import outside
    boat, mesh = reference
    angles = {"yaw.angle": 0.5, "rake.angle": -0.26, "flap_stbd.angle": -0.4}
    assert outside(boat, angles) == ("flap_stbd.angle", "yaw.angle")  # the order of the things
    assert outside(boat, angles) == pose(scene(boat, mesh), angles).outside  # one rule
    assert outside(boat, {}) == ()
    assert hs.export.outside is outside


def test_outside_has_the_angle_rules_of_frame_motion_with_its_own_name(reference):
    from hydrosandbox.export.scene import outside
    boat, _ = reference
    with pytest.raises(UnknownKeys, match=r"^outside of craft .*yaw\.angel.*did you mean yaw\.angle\?"):
        outside(boat, {"yaw.angel": 0.1})
    with pytest.raises(UnknownKeys, match="prop.speed"):  # a signal, not an angle
        outside(boat, {"prop.speed": 1.0})
    with pytest.raises(LooksLikeDegrees):
        outside(boat, {"yaw.angle": 20.0})
