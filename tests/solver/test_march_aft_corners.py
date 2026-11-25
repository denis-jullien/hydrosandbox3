"""Rule D of design 19.23: the aft corners of the trailing-edge rings of the march are on their
node lines (`step.aft_corners`)."""

import numpy as np
import pytest
from helpers import wing_layout as _wing_layout

from hydrosandbox.solver.reference.kernels import WAKE_CORE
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
    aft = aft_corners(geo, lay.te_ring, SWAY_YAW, DT, FRACTION)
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
    np.testing.assert_array_equal(aft_corners(geo, lay.te_ring, nu, DT, FRACTION), geo.te_nodes)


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
