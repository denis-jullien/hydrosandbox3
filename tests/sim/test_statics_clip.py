# tests/sim/test_statics_clip.py
"""The buoyancy of the loft below the calm-water plane (free-surface design 5.4; `newman2018`
§6.16; stage 5 plan task 7): the clip of a loft by the plane (`mesh.loft.wet_volume`), the wet
volumes of a craft (`statics.volumes(..., pose)`) and the flight step that reads them."""
from functools import cache
from typing import Any

import numpy as np
import pytest

import hydrosandbox as hs
from hydrosandbox.definition.craft import frame_tree_of
from hydrosandbox.definition.parts import frame_of
from hydrosandbox.mesh.loft import Loft, wet_volume
from hydrosandbox.sim import statics
from hydrosandbox.solver.surface import Pose, pose_of

_NONE = np.empty((0, 3), dtype=np.int64)


def _box() -> Loft:
    """The box 1 x 2 x 3 m with a corner at (5, 6, 7) (the box of `test_statics.py`)."""
    corner = np.array([5.0, 6.0, 7.0])
    points = corner + np.array(
        [[x, y, z] for x in (0.0, 1.0) for y in (0.0, 2.0) for z in (0.0, 3.0)])
    index = {tuple(p): i for i, p in enumerate(points - corner)}

    def quad(*corners):
        return [index[c] for c in corners]

    quads = [
        quad((0, 0, 0), (0, 0, 3), (0, 2, 3), (0, 2, 0)),
        quad((1, 0, 0), (1, 2, 0), (1, 2, 3), (1, 0, 3)),
        quad((0, 0, 0), (1, 0, 0), (1, 0, 3), (0, 0, 3)),
        quad((0, 2, 0), (0, 2, 3), (1, 2, 3), (1, 2, 0)),
        quad((0, 0, 0), (0, 2, 0), (1, 2, 0), (1, 0, 0)),
        quad((0, 0, 3), (1, 0, 3), (1, 2, 3), (0, 2, 3)),
    ]
    return Loft("box", points, np.array(quads), _NONE, _NONE[:, :2], np.array([0, len(points)]))


@cache
def _boat():
    vessel = hs.reference_boat()
    # "none": a check of stages 2 and 3 in unbounded water (free-surface design D1).
    plan = hs.Solve(dt_s=0.005, reference_speed_ms=6.0, speed_range_ms=(4.0, 10.0), free_surface="none")
    return vessel, hs.mesh(vessel, plan)


def _zero(vessel: Any) -> dict:
    return {vessel.thing("rake", hs.Joint).angle: 0.0, vessel.thing("yaw", hs.Joint).angle: 0.0}


def test_box_loft_half_wet():
    """A loft of constant section, the plane at the middle of its span: the volume is 0.5 of the
    full volume and the centroid is at the middle of the wet half, within 1e-9. Three spans: the
    box along z (level plane), the box along x (pitch 90 deg: down = -x), and the front strut of
    the reference boat (a straight strut of one section, a prism of its loop)."""
    box = _box()
    volume, centroid = wet_volume(box, Pose(-8.5, np.array([0.0, 0.0, 1.0])))
    assert volume == pytest.approx(3.0, rel=1e-9)
    np.testing.assert_allclose(centroid, [5.5, 7.0, 9.25], rtol=0, atol=1e-9)
    # down = -x: depth = z0 - x, in the water for x < 5.5 with z0 = 5.5
    volume, centroid = wet_volume(box, Pose(5.5, np.array([-1.0, 0.0, 0.0])))
    assert volume == pytest.approx(3.0, rel=1e-9)
    np.testing.assert_allclose(centroid, [5.25, 7.0, 8.5], rtol=0, atol=1e-9)

    _, mesh = _boat()
    strut = mesh.lofts["front_strut"]
    full, middle = strut.volume_m3(), strut.centroid_m()
    top, bottom = float(strut.points[:, 2].min()), float(strut.points[:, 2].max())
    half = 0.5 * (top + bottom)
    volume, centroid = wet_volume(strut, Pose(-half, np.array([0.0, 0.0, 1.0])))
    assert volume == pytest.approx(0.5 * full, rel=1e-9)
    np.testing.assert_allclose(centroid[:2], middle[:2], rtol=0, atol=1e-9)
    assert centroid[2] == pytest.approx(0.5 * (half + bottom), rel=0, abs=1e-9)


def test_roll_changes_the_wet_volume_of_a_strut():
    """The front strut of the reference boat with the plane across its span: a roll moves the
    plane on the strut, so the wet volume changes. A prism cut by a plane that does not cross
    its end faces has the volume `A L`, with `A` its section area and `L` the wet length of the
    line through the centroids of its sections: the value by hand (1e-9 relative)."""
    _, mesh = _boat()
    strut = mesh.lofts["front_strut"]
    top, bottom = float(strut.points[:, 2].min()), float(strut.points[:, 2].max())
    area = strut.volume_m3() / (bottom - top)
    xc, yc, _ = strut.centroid_m()
    height = -0.25  # the body origin 0.25 m above the plane
    wet = []
    for roll in (0.0, 0.1, -0.1):
        pose = pose_of(-height, roll, 0.0)
        volume, _ = wet_volume(strut, pose)
        # depth = z0 + down . x = 0 on the centroid line at z_w
        z_w = -(pose.z0_m + pose.down[0] * xc + pose.down[1] * yc) / pose.down[2]
        assert volume == pytest.approx(area * (bottom - z_w), rel=1e-9), roll
        wet.append(volume)
    assert wet[1] != wet[0] and wet[2] != wet[0]
    print(f"front strut wet volume: roll 0 {wet[0]:.6e}, +0.1 {wet[1]:.6e}, -0.1 {wet[2]:.6e} m3")


def test_the_clip_is_continuous_across_a_loop_of_the_loft():
    """The plane 1e-9 m above and below a loop of points of the front strut: the wet volume
    changes by about `A` times 2e-9 m (no jump at a point of the loft)."""
    _, mesh = _boat()
    strut = mesh.lofts["front_strut"]
    loop = strut.points[strut.loops[1]:strut.loops[2]]
    level = float(loop[:, 2].mean())
    top, bottom = float(strut.points[:, 2].min()), float(strut.points[:, 2].max())
    area = strut.volume_m3() / (bottom - top)
    near = [wet_volume(strut, Pose(-(level + s), np.array([0.0, 0.0, 1.0])))[0]
            for s in (-1e-9, 0.0, 1e-9)]
    assert abs(near[0] - near[2]) <= area * 2e-9 * (1.0 + 1e-3) + 1e-18
    assert near[0] >= near[1] >= near[2]


def test_none_buoyancy_unchanged():
    """`volumes` with no pose is the rule of design 19.32 (each part wet in full); a pose with
    each part in the water gives the same volumes at the same places (to the rounding); a pose with the craft above the water gives no
    volume."""
    vessel, mesh = _boat()
    angles = {vessel.thing("rake", hs.Joint).angle: 0.05, vessel.thing("yaw", hs.Joint).angle: 0.02}
    before = statics.volumes(vessel, mesh, angles)
    for load in before:
        assert load.value == mesh.lofts[load.name].volume_m3()
    deep = statics.volumes(vessel, mesh, angles, pose_of(-2.0, 0.03, 0.02))
    assert [load.name for load in deep] == [load.name for load in before]
    for a, b in zip(deep, before, strict=True):
        assert a.value == b.value
        np.testing.assert_allclose(a.at_m, b.at_m, rtol=0.0, atol=1e-15)
    dry = statics.volumes(vessel, mesh, angles, pose_of(2.0, 0.0, 0.0))
    assert all(load.value == 0.0 for load in dry)
    for loft in mesh.lofts.values():
        volume, centroid = wet_volume(loft, pose_of(-2.0, 0.0, 0.0))
        assert volume == loft.volume_m3()
        assert np.array_equal(centroid, loft.centroid_m())


def test_a_part_on_a_turned_frame_is_clipped_in_its_place():
    """The rudder is on the rake and the yaw joints: at turned joints its wet volume is the
    clip of its loft moved by its frame (a loft of the moved points), and the centroid is in
    body axes. The plane crosses the rudder (0.30 m height, pitch 0.02 rad, roll 0.05 rad)."""
    vessel, mesh = _boat()
    angles = {vessel.thing("rake", hs.Joint).angle: 0.08, vessel.thing("yaw", hs.Joint).angle: 0.1}
    pose = pose_of(0.30, 0.05, 0.02)
    loads = {load.name: load for load in statics.volumes(vessel, mesh, angles, pose)}
    rest = mesh.lofts["rudder"]
    motion = frame_tree_of(vessel).motion(frame_of(vessel.part("rudder", hs.Strut)), angles)
    moved = Loft("rudder", rest.points @ motion.rotation.T + motion.position_m, rest.quads,
                 rest.tris, rest.pairs, rest.loops)
    volume, centroid = wet_volume(moved, pose)
    assert 0.0 < volume < rest.volume_m3()
    assert loads["rudder"].value == pytest.approx(volume, rel=1e-12)
    np.testing.assert_allclose(loads["rudder"].at_m, centroid, rtol=0, atol=1e-12)
    assert loads["front_foil"].value == mesh.lofts["front_foil"].volume_m3()


def test_the_buoyancy_of_a_wet_strut_falls_with_the_height():
    """The buoyancy force of the craft (`buoyancy_wrench` of the wet volumes) over the height:
    dFz/dh is `rho g A_w`, with `A_w` the waterplane area of the struts the plane crosses (the
    two prisms of the reference boat: area = volume over span), at roll and pitch 0 (1e-9
    relative)."""
    vessel, mesh = _boat()
    zero, rho, h = _zero(vessel), 1025.0, 1e-4
    force = []
    for height in (0.30 + h, 0.30 - h):
        loads = statics.volumes(vessel, mesh, zero, pose_of(height, 0.0, 0.0))
        force.append(statics.buoyancy_wrench(loads, 0.0, 0.0, rho)[2])
    area = 0.0
    for name in ("front_strut", "rudder"):
        loft = mesh.lofts[name]
        area += loft.volume_m3() / float(np.ptp(loft.points[:, 2]))
    assert (force[0] - force[1]) / (2.0 * h) == pytest.approx(rho * statics.G_MS2 * area,
                                                               rel=1e-9)


@pytest.mark.gpu
def test_a_flight_step_has_the_buoyancy_below_the_plane():
    """`advance` with "image" (the coarse boat of `trim_craft.coarse_boat_solve` on the Warp
    engine, trimmed at 0.30 m: the struts pass the plane): the acceleration of the first step is
    that of the scheme with the buoyancy of the lofts below the plane at the pose of the state
    (`statics.volumes` with the pose), not that of the lofts wet in full; the joint load
    of the rake joint has the clipped buoyancy of the rudder and the elevator."""
    from trim_craft import boat_craft, coarse_boat_solve

    from hydrosandbox.sim import body
    from hydrosandbox.sim.trim import ROW_ORDER

    boat = boat_craft(engine="warp", settings=coarse_boat_solve("image"))
    sim, craft = boat.sim, boat.craft
    problem = sim.trim_problem(motion=hs.STRAIGHT)
    trim = problem.solve({**boat.pins, hs.flight.height: 0.30})
    state = sim.state(trim)
    command, push = sim.command(trim), sim.thrust_of(trim)
    out = sim.advance(state, command, outside=push)
    angles, pitch, rho = dict(trim.angles), trim[hs.flight.pitch], sim.solve.density_kgm3
    pose = pose_of(0.30, 0.0, pitch)
    flow = sum(out.loads.of(part).wrench_body for part in craft.lifting_parts())
    weight = statics.weight_wrench(statics.masses(craft, angles), 0.0, pitch)
    push_row = np.array([push.get(row, 0.0) for row in ROW_ORDER])
    mass = body.mass_matrix(craft, angles)
    accel = []
    for loads in (statics.volumes(craft, sim.mesh, angles, pose),
                  statics.volumes(craft, sim.mesh, angles)):
        wrench = flow + weight + statics.buoyancy_wrench(loads, 0.0, pitch, rho) + push_row
        hand = body.body_update(
            mass=mass, inertia=state.step_inertia.matrix, momentum_before=mass @ trim.nu,
            relative_now=np.zeros(6), nu=trim.nu, accel_before=np.zeros(6), wrench=wrench,
            held=(), dt_s=sim.solve.dt_s)
        accel.append(hand.accel)
    got = np.array([out.acceleration_of(q) for q in (
        hs.flight.surge, hs.flight.sway, hs.flight.heave, hs.flight.roll_rate,
        hs.flight.pitch_rate, hs.flight.yaw_rate)])
    # At the trim the acceleration is near 0 (1e-6), so the scale is the change of the
    # acceleration by the clip (the buoyancy of the dry part of the struts).
    clip = np.max(np.abs(accel[0] - accel[1]))
    assert clip > 1e-3
    assert np.max(np.abs(got - accel[0])) < 1e-9 * clip
    print(f"first step: the clip changes the acceleration by {clip:.4g} (m/s2 or rad/s2)")
    # The joint load of the rake joint: the clipped volumes of the parts on its frame.
    # The rake joint has the body as its parent: its place and axis do not move (test_advance).
    rake = craft.thing("rake", hs.Joint)
    tree = frame_tree_of(craft)
    joint = tree.joint(next(f for f in tree.frames() if f.name == "rake"))
    assert joint is not None and joint.axis is not None
    place, axis = np.array(joint.at_m), np.array(joint.axis)
    down = statics.attitude(0.0, pitch).T @ np.array([0.0, 0.0, 1.0])
    terms = [float(np.cross(load.at_m - place, -rho * statics.G_MS2 * load.value * down) @ axis)
             for load in statics.volumes(craft, sim.mesh, angles, pose)
             if load.name in ("elevator", "rudder")]
    load = out.joint_load_of(rake)
    assert load.buoyancy_nm == pytest.approx(sum(terms), rel=0, abs=1e-12 * max(map(abs, terms)))
