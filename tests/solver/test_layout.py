# tests/solver/test_layout.py
import numpy as np
import pytest

import hydrosandbox as hs
from hydrosandbox.solver.layout import layout


def _reference():
    vessel = hs.reference_boat()
    plan = hs.MeshPlan.for_vessel(vessel, dt_s=0.005, reference_speed_ms=6.0,
                                  speed_range_ms=(4.0, 10.0))
    return vessel, hs.mesh(vessel, plan)


def test_layout_counts_and_order_of_the_reference_boat():
    vessel, mesh = _reference()          # hs.reference_boat(), plan dt 5 ms, 6 m/s, range (4, 10)
    lay = layout(vessel, mesh)
    rings = sum(mesh.of(p).collocation.shape[0] * mesh.of(p).collocation.shape[1]
                for p in vessel.lifting_parts())
    assert lay.corners.shape == (rings, 4, 3)
    assert lay.part_names == tuple(p.name for p in vessel.lifting_parts())
    assert lay.te_ring.shape == lay.strip_width_m.shape
    first = mesh.of(vessel.lifting_parts()[0])
    np.testing.assert_allclose(lay.collocation[: first.collocation[0].shape[0]], first.collocation[0])


def test_corner_order_gives_the_upper_normal_with_a_minus_sign():
    # katz1991 §12.3 order: the right-hand normal of the corner loop is -normals
    lay = layout(*_reference())
    a, b, c, d = (lay.corners[:, k] for k in range(4))
    loop = np.cross(c - a, d - b)
    assert np.all(np.sum(loop * lay.normals, axis=1) < 0.0)


def test_geometry_moves_a_group_as_the_frame_tree_does():
    vessel, mesh = _reference()
    lay = layout(vessel, mesh)
    p = vessel.parts
    angles = {p.rake.angle: 0.05, p.yaw.angle: -0.03}
    geo = lay.geometry(angles)
    part = p.elevator
    pose = vessel.frames.motion(part.frame, angles)
    rows = lay.ring_part == lay.part_names.index(part.name)
    np.testing.assert_allclose(geo.collocation[rows], pose.apply(lay.collocation[rows]), atol=1e-12)
    np.testing.assert_allclose(np.linalg.norm(geo.normals, axis=1), 1.0, atol=1e-12)


def test_positive_flap_angle_turns_the_kinematic_normal_toward_the_stern():
    # CONVENTIONS: a positive flap angle moves the trailing edge toward the lower side (+z for a
    # level foil). The flap surface then runs from the hinge aft and down, and its upper normal
    # (-z at zero angle) leans aft: (-sin(beta), 0, -cos(beta)) for a level foil.
    vessel, mesh = _reference()
    lay = layout(vessel, mesh)
    geo = lay.geometry({vessel.parts.flap_port.angle: 0.1})
    rows = lay.ring_flap == lay.flap_signals.index(vessel.parts.flap_port.angle)
    assert rows.any()
    turned = geo.normals_kinematic[rows] - geo.normals[rows]
    assert np.all(turned[:, 0] < 0.0)
    np.testing.assert_allclose(geo.normals_kinematic[~rows], geo.normals[~rows])
    np.testing.assert_allclose(geo.normals[rows], lay.geometry().normals[rows])  # matrix normals stay
    # The rings of the starboard flap are in ~rows and have an arm: test the rings with no flap.
    assert np.all(geo.flap_arm_m[rows] > 0.0) and np.all(geo.flap_arm_m[lay.ring_flap < 0] == 0.0)


def test_areas_sum_to_the_lattice_area():
    vessel, mesh = _reference()
    lay = layout(vessel, mesh)
    for index, part in enumerate(vessel.lifting_parts()):
        nodes = mesh.of(part).nodes
        d1 = nodes[1:, 1:] - nodes[:-1, :-1]
        d2 = nodes[1:, :-1] - nodes[:-1, 1:]
        want = 0.5 * np.linalg.norm(np.cross(d1, d2), axis=-1).sum()
        assert lay.area_m2[lay.ring_part == index].sum() == pytest.approx(want, rel=1e-12)
