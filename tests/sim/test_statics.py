# tests/sim/test_statics.py
"""The weight and the buoyancy wrench (design 19.32, `fossen2011` section 4.1)."""
from functools import cache

import numpy as np
import pytest

import hydrosandbox as hs
from hydrosandbox.definition.craft import frame_tree_of
from hydrosandbox.definition.parts import frame_of
from hydrosandbox.sim import statics
from hydrosandbox.sim.statics import PointLoad


@cache
def _reference_mesh():
    vessel = hs.reference_boat()
    plan = hs.Solve(dt_s=0.005, reference_speed_ms=6.0, speed_range_ms=(4.0, 10.0))
    return vessel, hs.mesh(vessel, plan)


def test_weight_and_buoyancy_against_fossen_4_6_by_hand():
    # fossen2011 Eq. 4.6 is the restoring vector g(eta). It is on the left side of the equation
    # of motion, so it is MINUS the wrench of the weight and the buoyancy. The expression below
    # is Eq. 4.6 with the book's sign; the wrench is its negative. The PDF of the book has a
    # minus before the first term of row 4; the markdown of the corpus lost it (OCR).
    m, v, rho, g = 70.0, 0.004, 1025.0, statics.G_MS2
    r_g = np.array([0.1, 0.02, -0.3])
    r_b = np.array([-0.2, 0.0, 0.4])
    phi, theta = 0.05, -0.03
    w, b = m * g, rho * g * v
    (xg, yg, zg), (xb, yb, zb) = r_g, r_b
    c, s = np.cos, np.sin
    restoring = np.array([
        (w - b) * s(theta),
        -(w - b) * c(theta) * s(phi),
        -(w - b) * c(theta) * c(phi),
        -(yg * w - yb * b) * c(theta) * c(phi) + (zg * w - zb * b) * c(theta) * s(phi),
        (zg * w - zb * b) * s(theta) + (xg * w - xb * b) * c(theta) * c(phi),
        -(xg * w - xb * b) * c(theta) * s(phi) - (yg * w - yb * b) * s(theta),
    ])
    wrench = statics.weight_wrench((PointLoad("m", m, r_g),), phi, theta) + statics.buoyancy_wrench(
        (PointLoad("v", v, r_b),), phi, theta, rho
    )
    np.testing.assert_allclose(wrench, -restoring, rtol=1e-12, atol=1e-12 * w)


def test_the_attitude_is_the_body_to_ned_rotation_with_yaw_0():
    r = statics.attitude(0.05, -0.03)
    np.testing.assert_allclose(r @ r.T, np.eye(3), atol=1e-15)
    # The third row of R_b^n (fossen2011 Eq. 2.18, yaw 0): -sin(theta), cos(theta) sin(phi), cos(theta) cos(phi).
    np.testing.assert_allclose(r[2], [np.sin(0.03), np.cos(0.03) * np.sin(0.05), np.cos(0.03) * np.cos(0.05)], rtol=1e-14)
    assert statics.attitude(0.0, 0.0).tolist() == np.eye(3).tolist()


def test_the_centroid_of_a_box_and_of_a_moved_box():
    corner = np.array([5.0, 6.0, 7.0])
    points = corner + np.array([[x, y, z] for x in (0.0, 1.0) for y in (0.0, 2.0) for z in (0.0, 3.0)])
    index = {tuple(p): i for i, p in enumerate(points - corner)}

    def quad(*corners):
        return [index[c] for c in corners]

    # Faces with the normal out of the box (right-hand rule).
    quads = [
        quad((0, 0, 0), (0, 0, 3), (0, 2, 3), (0, 2, 0)),   # x = 0, normal -x
        quad((1, 0, 0), (1, 2, 0), (1, 2, 3), (1, 0, 3)),   # x = 1
        quad((0, 0, 0), (1, 0, 0), (1, 0, 3), (0, 0, 3)),   # y = 0
        quad((0, 2, 0), (0, 2, 3), (1, 2, 3), (1, 2, 0)),   # y = 2
        quad((0, 0, 0), (0, 2, 0), (1, 2, 0), (1, 0, 0)),   # z = 0
        quad((0, 0, 3), (1, 0, 3), (1, 2, 3), (0, 2, 3)),   # z = 3
    ]
    from hydrosandbox.mesh.loft import Loft
    box = Loft("box", points, np.array(quads), np.empty((0, 3), dtype=np.int64), np.empty((0, 2), dtype=np.int64), np.array([0, len(points)]))
    assert box.volume_m3() == pytest.approx(6.0, rel=1e-12)
    np.testing.assert_allclose(box.centroid_m(), [5.5, 7.0, 8.5], rtol=1e-12)

    tetra = np.array([[0.0, 0.0, 0.0], [2.0, 0.0, 0.0], [0.0, 3.0, 0.0], [0.0, 0.0, 4.0]]) + [1.0, -2.0, 0.5]
    faces = np.array([[0, 2, 1], [0, 1, 3], [0, 3, 2], [1, 2, 3]])
    tet = Loft("tet", tetra, np.empty((0, 4), dtype=np.int64), faces, np.empty((0, 2), dtype=np.int64), np.array([0, 4]))
    assert tet.volume_m3() == pytest.approx(4.0, rel=1e-12)
    np.testing.assert_allclose(tet.centroid_m(), tetra.mean(axis=0), rtol=1e-12)


def test_a_point_mass_and_a_part_follow_their_frame():
    vessel, mesh = _reference_mesh()
    rake = vessel.thing("rake", hs.Joint).angle
    angles = {rake: 0.1, vessel.thing("yaw", hs.Joint).angle: 0.0}
    zero = {rake: 0.0, vessel.thing("yaw", hs.Joint).angle: 0.0}
    frame = frame_of(vessel.part("elevator", hs.Foil))
    assert statics.volumes(vessel, mesh, angles)[0].name != ""
    at0 = {load.name: load.at_m for load in statics.volumes(vessel, mesh, zero)}
    at1 = {load.name: load.at_m for load in statics.volumes(vessel, mesh, angles)}
    motion = frame_tree_of(vessel).motion(frame, angles)
    np.testing.assert_allclose(at1["elevator"], motion.rotation @ at0["elevator"] + motion.position_m, rtol=0, atol=1e-14)
    assert not np.allclose(at1["elevator"], at0["elevator"])
    for name in ("front_foil", "front_strut"):          # on BODY: no motion
        np.testing.assert_array_equal(at1[name], at0[name])
    # A point mass on the rake joint, and one on BODY.
    rake = hs.Joint("rake", (-0.83, 0.0, 0.0), (0.0, 1.0, 0.0), limits_rad=(-0.26, 0.26))
    joint = rake.angle
    body = vessel.body
    parts = [
        hs.PointMass("ballast", 3.0, (-0.9, 0.0, 0.1), on=rake),
        hs.PointMass("deck", 2.0, (0.2, 0.1, -0.1)),
    ]
    boat = hs.Craft("loaded", parts, body=body, actuators=[hs.FirstOrder("rake", rake, 0.05)])
    frames, aft = frame_tree_of(boat), frame_of(parts[0])
    loads = {m.name: m for m in statics.masses(boat, {joint: 0.1})}
    first = loads["body"]  # the load of the body has the fixed name "body"
    assert first.value == body.mass_kg
    np.testing.assert_array_equal(first.at_m, body.cg_m)
    moved = frames.motion(aft, {joint: 0.1})
    np.testing.assert_allclose(loads["ballast"].at_m, moved.rotation @ np.array([-0.9, 0.0, 0.1]) + moved.position_m, atol=1e-15)
    np.testing.assert_array_equal(loads["deck"].at_m, [0.2, 0.1, -0.1])
    assert next(iter(loads)) == "body"
    assert sum(m.value for m in loads.values()) == body.mass_kg + 5.0


def test_a_part_with_no_loft_has_no_buoyancy():
    vessel, mesh = _reference_mesh()
    zero = {vessel.thing("rake", hs.Joint).angle: 0.0, vessel.thing("yaw", hs.Joint).angle: 0.0}
    loads = statics.volumes(vessel, mesh, zero)
    names = [load.name for load in loads]
    assert set(names) == set(mesh.lofts)
    assert len(names) == len(set(names))
    assert {p.name for p in vessel.parts} >= set(names)
    assert "body" not in names and "prop" not in names
    for load in loads:
        assert load.value == mesh.lofts[load.name].volume_m3() > 0.0
