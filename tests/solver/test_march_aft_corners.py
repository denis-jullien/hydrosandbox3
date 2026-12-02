"""Rule D of design 19.23: the aft corners of the trailing-edge rings of the march are on their
node lines (`step.aft_corners`)."""

import numpy as np
import pytest
from helpers import small_reference_boat
from helpers import wing_layout as _wing_layout

import hydrosandbox as hs
from hydrosandbox.mesh.solve import WAKE_CORE
from hydrosandbox.solver.reference.march import MarchInput, march
from hydrosandbox.solver.reference.step import FlowSettings, aft_corners, onset_of_body

DT = 0.005
FRACTION = 0.25
SWAY_YAW = np.array([6.0, 0.5, 0.2, 0.0, 0.0, 0.3])


def test_aft_corner_is_on_its_node_line():
    # A sway and a yaw rate move the path of the trailing edge sideways. The aft corner stays on
    # the line from the front corner of the ring to the trailing-edge node, at te_fraction of
    # the part of the path along that line.
    lay = _wing_layout(6.0, 0.1, 4, 12)
    geo = lay.geometry()
    aft = aft_corners(geo, lay.te_ring, SWAY_YAW, DT, FRACTION, np.zeros_like(geo.te_nodes))
    assert aft.shape == geo.te_nodes.shape
    for s, ring in enumerate(lay.te_ring):
        for g in (0, 1):
            node, front = geo.te_nodes[s, g], geo.corners[ring, g]
            t = (node - front) / np.linalg.norm(node - front)
            onset = onset_of_body(SWAY_YAW, node)
            assert np.linalg.norm(np.cross(aft[s, g] - node, node - front)) < 1e-15
            assert np.linalg.norm(aft[s, g] - node) == pytest.approx(
                FRACTION * DT * np.dot(onset, t), rel=1e-12)


def test_aft_corner_is_the_node_when_the_path_is_backward():
    # The path along the side of the panel is negative: the aft corner is the node (not ahead).
    lay = _wing_layout(6.0, 0.1, 4, 12)
    geo = lay.geometry()
    nu = np.array([-1.0, 0.0, 0.0, 0.0, 0.0, 0.0])
    np.testing.assert_array_equal(aft_corners(geo, lay.te_ring, nu, DT, FRACTION, np.zeros_like(geo.te_nodes)), geo.te_nodes)


def test_march_keeps_bound_segments():
    # With the aft corners on the node lines, the chordwise bound segments of the last row are
    # on the sides of their rings as made: the march does not move them.
    lay = _wing_layout(6.0, 0.1, 4, 12)
    nu = np.array([[6.0, 0.5, 0.2, 0.0, 0.0, 0.0]])
    out = march(lay, MarchInput(nu, ({},), None),
                FlowSettings(dt_s=DT, te_fraction=FRACTION, wake_length_m=3.0, density_kgm3=1025.0,
                             wake_core=WAKE_CORE, free_wake_m=None))
    still = lay.geometry()
    np.testing.assert_array_equal(out.geometry.seg_start, still.seg_start)
    np.testing.assert_array_equal(out.geometry.seg_end, still.seg_end)


def test_aft_corner_follows_the_velocity_of_the_node_from_its_joint():
    # Design 19.34: the water goes against the node with `onset_of_body - node_velocity`. The
    # rake joint of the reference boat turns by 0.002 rad in a step (0.4 rad/s at DT 5 ms).
    vessel, lay = small_reference_boat()
    rake = vessel.thing("rake", hs.Joint).angle
    last, moved = lay.geometry({rake: 0.1}), lay.geometry({rake: 0.102})
    velocity = (moved.te_nodes - last.te_nodes) / DT
    nu = np.array([6.0, 0.0, 0.0, 0.0, 0.0, 0.0])
    with_joint = aft_corners(moved, lay.te_ring, nu, DT, FRACTION, velocity)
    body_only = aft_corners(moved, lay.te_ring, nu, DT, FRACTION, np.zeros_like(velocity))
    moving = np.linalg.norm(velocity, axis=-1) > 0.0
    assert moving.any() and not moving.all()
    for s, ring in enumerate(lay.te_ring):
        for g in (0, 1):
            node, front = moved.te_nodes[s, g], moved.corners[ring, g]
            t = (node - front) / np.linalg.norm(node - front)
            path = DT * (onset_of_body(nu, node) - velocity[s, g])
            expected = node + FRACTION * max(np.dot(path, t), 0.0) * t
            np.testing.assert_allclose(with_joint[s, g], expected, rtol=0.0, atol=1e-12)
    change = np.abs(with_joint - body_only)
    assert change[moving].max() > 1e-5          # the joint rate changes the aft corners
    np.testing.assert_array_equal(with_joint[~moving], body_only[~moving])


def test_a_node_that_moves_down_gets_a_path_that_goes_up():
    # The node moves toward +z (down) by its joint: the water goes toward -z against the node,
    # so the path along the node line changes by the projection of -dt * v on `t`.
    lay = _wing_layout(6.0, 0.1, 4, 12)
    geo = lay.geometry()
    nu = np.array([6.0, 0.0, 0.0, 0.0, 0.0, 0.0])
    velocity = np.zeros_like(geo.te_nodes)
    velocity[..., 0], velocity[..., 2] = 0.3, 0.4
    with_joint = aft_corners(geo, lay.te_ring, nu, DT, FRACTION, velocity)
    body_only = aft_corners(geo, lay.te_ring, nu, DT, FRACTION, np.zeros_like(velocity))
    for s, ring in enumerate(lay.te_ring):
        for g in (0, 1):
            node, front = geo.te_nodes[s, g], geo.corners[ring, g]
            t = (node - front) / np.linalg.norm(node - front)
            shift = (with_joint[s, g] - body_only[s, g])
            assert np.dot(shift, t) == pytest.approx(-FRACTION * DT * np.dot(velocity[s, g], t),
                                                 abs=1e-13)
