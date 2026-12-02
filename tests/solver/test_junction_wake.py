"""The junction arrays of the layout and `junction_wake` (design 19.23, rule E, geometry only)."""

import numpy as np
import pytest
from helpers import lone_wing, small_reference_boat, tee

import hydrosandbox as hs
from hydrosandbox.definition.craft import frame_tree_of
from hydrosandbox.solver.layout import layout
from hydrosandbox.solver.reference.junction import junction_wake


def _tee(**options):
    """The layout of the T `tee(0.0, **options)`, 16/8 x 4, and its geometry at zero angles."""
    vessel, mesh = tee(0.0, foil_strips=16, strut_strips=8, **options)
    lay = layout(vessel, mesh)
    return lay, lay.geometry()


def _default_lead(lay, geo):
    return geo.corners[lay.te_ring][:, [3, 2]]


def _strips(lay, name):
    return np.flatnonzero(lay.strip_part == lay.part_names.index(name))


def _on_line(lay, line):
    """The `(strip, side)` pairs of the node line `line`."""
    return [(int(s), int(g)) for s, g in np.argwhere(lay.strip_line == line)]


def _aft(lay, geo, strip, side):
    return geo.corners[lay.te_ring[strip], 3 if side == 0 else 2]


def test_equal_chords_give_no_patch():
    lay, geo = _tee()
    wake = junction_wake(lay, geo)
    assert wake.patch_corners.shape == (0, 4, 3)
    assert wake.patch_strip.shape == wake.patch_edge.shape == (0,)
    assert wake.seg_index.shape == wake.seg_strip.shape == wake.seg_weight.shape == (0,)
    np.testing.assert_array_equal(wake.lead, _default_lead(lay, geo))


# (foil chord, strut x): the strut ends ahead of the foil. The first is the case of the brief
# (one path piece); the second has a foil ring corner behind the strut (three path pieces).
AHEAD = [(0.14, -0.01), (0.2, 0.0)]


@pytest.mark.parametrize(("foil_chord_m", "strut_x_m"), AHEAD)
def test_strut_ahead_patches_the_strut_foot(foil_chord_m, strut_x_m):
    lay, geo = _tee(foil_chord_m=foil_chord_m, strut_x_m=strut_x_m)
    wake = junction_wake(lay, geo)
    foot = int(_strips(lay, "strut")[-1])
    strut_line, foil_line = lay.junction_line[0]
    assert _on_line(lay, strut_line) == [(foot, 1)]
    np.testing.assert_array_equal(wake.patch_strip, np.full(len(wake.patch_strip), foot))
    np.testing.assert_array_equal(wake.patch_edge, np.full(len(wake.patch_strip), 1))
    foil_strip, foil_side = _on_line(lay, foil_line)[0]
    foil_aft = _aft(lay, geo, foil_strip, foil_side)
    np.testing.assert_array_equal(wake.lead[foot, 1], foil_aft)
    other = np.ones(wake.lead.shape[:2], dtype=bool)
    other[foot, 1] = False
    np.testing.assert_array_equal(wake.lead[other], _default_lead(lay, geo)[other])
    corners = wake.patch_corners
    np.testing.assert_array_equal(corners[:, 2], corners[:, 3])
    np.testing.assert_array_equal(corners[:-1, 2], corners[1:, 1])
    np.testing.assert_array_equal(corners[0, 1], _aft(lay, geo, foot, 1))
    np.testing.assert_array_equal(corners[-1, 2], foil_aft)
    np.testing.assert_array_equal(corners[:, 0], np.tile(_aft(lay, geo, foot, 0), (len(corners), 1)))
    assert np.all(lay.seg_chordwise[wake.seg_index])
    assert np.all(lay.seg_line[wake.seg_index] == foil_line)
    np.testing.assert_array_equal(wake.seg_strip, np.full(len(wake.seg_strip), foot))
    size = np.abs(wake.seg_weight)
    assert np.count_nonzero((size > 0.0) & (size < 1.0)) == 1
    np.testing.assert_array_equal(size[size >= 1.0], 1.0)


def test_strut_ahead_numbers_of_the_brief():
    # Foil ring corners on the line at 8.75, 43.75, 78.75, 113.75 mm behind the foil leading
    # edge, trailing-edge node at 140 mm; strut aft corner at 116.25 mm: one triangle, one
    # segment (113.75 to 140 mm).
    lay, geo = _tee(foil_chord_m=0.14, strut_x_m=-0.01)
    wake = junction_wake(lay, geo)
    assert len(wake.patch_strip) == 1
    assert len(wake.seg_index) == 1
    assert abs(wake.seg_weight[0]) == pytest.approx((140.0 - 116.25) / 26.25, rel=1e-12)


def test_strut_behind_patches_the_two_foil_strips():
    lay, geo = _tee(strut_chord_m=0.13)
    wake = junction_wake(lay, geo)
    strut_line, foil_line = lay.junction_line[0]
    pairs = _on_line(lay, foil_line)
    assert len(pairs) == 2
    assert sorted(set(wake.patch_strip.tolist())) == sorted(s for s, _ in pairs)
    foot = int(_strips(lay, "strut")[-1])
    strut_aft = _aft(lay, geo, foot, 1)
    for strip, side in pairs:
        np.testing.assert_array_equal(wake.lead[strip, side], strut_aft)
        rows = wake.patch_strip == strip
        np.testing.assert_array_equal(wake.patch_edge[rows], 1 if side == 1 else 3)
    np.testing.assert_array_equal(wake.lead[foot], _default_lead(lay, geo)[foot])
    assert len(wake.seg_index) > 0
    assert np.all(lay.seg_chordwise[wake.seg_index])
    assert np.all(lay.seg_line[wake.seg_index] == strut_line)
    assert set(wake.seg_strip.tolist()) == {s for s, _ in pairs}


@pytest.mark.parametrize(("foil_chord_m", "strut_x_m"), AHEAD)
def test_weights_cover_the_line_behind_the_strut(foil_chord_m, strut_x_m):
    lay, geo = _tee(foil_chord_m=foil_chord_m, strut_x_m=strut_x_m)
    wake = junction_wake(lay, geo)
    _, foil_line = lay.junction_line[0]
    foil_strip, foil_side = _on_line(lay, foil_line)[0]
    node = geo.te_nodes[foil_strip, foil_side]
    front = geo.corners[lay.te_ring[foil_strip], foil_side]
    t = (node - front) / np.linalg.norm(node - front)
    foot = int(_strips(lay, "strut")[-1])
    covered = np.dot(node - _aft(lay, geo, foot, 1), t)
    length = np.linalg.norm(geo.seg_end - geo.seg_start, axis=1)[wake.seg_index]
    assert np.sum(np.abs(wake.seg_weight) * length) == pytest.approx(covered, abs=1e-12)
    sense = np.sign((geo.seg_end - geo.seg_start)[wake.seg_index] @ t)
    assert len(set(np.sign(wake.seg_weight * sense).tolist())) == 1


def test_cambered_foil_gives_the_flat_patch():
    # The aft corner of the trailing-edge ring of the strut foot is a fraction of a millimetre
    # off the foil lattice (ruling R10): the projection along t gives the flat result. Measured:
    # the corner is 0.26 mm off the line of the last foil segment, which has a slope of 6.1 deg,
    # so the weight changes by 0.26 x sin(6.1 deg) / 26.4 mm = 1.05e-3 (-0.90582 to -0.90476).
    flat = junction_wake(*_tee(foil_chord_m=0.14, strut_x_m=-0.01))
    lay, geo = _tee(foil_chord_m=0.14, strut_x_m=-0.01, foil_airfoil="4412", strut_end_z_m=0.444)
    wake = junction_wake(lay, geo)
    assert len(wake.patch_strip) == len(flat.patch_strip)
    assert len(wake.seg_index) == len(flat.seg_index)
    np.testing.assert_allclose(wake.seg_weight, flat.seg_weight, atol=1.5e-3)


def test_layout_lines():
    vessel, mesh = tee(0.0, foil_strips=16, strut_strips=8)
    lay = layout(vessel, mesh)
    for name in lay.part_names:
        strips = _strips(lay, name)
        np.testing.assert_array_equal(lay.strip_line[strips[:-1], 1], lay.strip_line[strips[1:], 0])
        np.testing.assert_array_equal(lay.strip_line[strips, 1] - lay.strip_line[strips, 0], 1)
    # Node lines are counted over the parts in part order, n_span + 1 for each part.
    np.testing.assert_array_equal(np.unique(lay.strip_line), np.arange(17 + 9))
    np.testing.assert_array_equal(lay.seg_line == -1, ~lay.seg_chordwise)
    seg_strip_side = lay.strip_line[lay.seg_strip]
    chordwise = lay.seg_chordwise
    assert np.all((lay.seg_line[chordwise] == seg_strip_side[chordwise, 0])
                  | (lay.seg_line[chordwise] == seg_strip_side[chordwise, 1]))
    assert lay.part_names == ("foil", "strut")
    assert len(mesh.junctions) == 1
    np.testing.assert_array_equal(lay.junction_line, [[16 + 1 + 8, 8]])
    geo = lay.geometry()
    _, foil_line = lay.junction_line[0]
    strip, side = _on_line(lay, foil_line)[0]
    assert geo.te_nodes[strip, side, 1] == pytest.approx(0.0, abs=1e-12)


def test_l_junction_has_one_line_and_one_patch():
    # The strut at the foil tip (y 0.4 m): the end of each part is on the end line of the other.
    # The mesh keeps the two records; the layout keeps one row (ruling R14), so the patch is made
    # one time. The foil segment is on the last node line of the foil, where a chordwise segment
    # runs front to aft (on the middle line of the T: aft to front), so the weight has the other
    # sign and the same size.
    vessel, mesh = tee(0.0, foil_chord_m=0.14, strut_x_m=-0.01, strut_y_m=0.4,
                       foil_strips=16, strut_strips=8)
    assert len(mesh.junctions) == 2
    lay = layout(vessel, mesh)
    np.testing.assert_array_equal(lay.junction_line, [[16, 16 + 1 + 8]])
    wake = junction_wake(lay, lay.geometry())
    assert len(wake.patch_strip) == 1 and len(wake.seg_index) == 1
    np.testing.assert_array_equal(wake.patch_strip, [_strips(lay, "strut")[-1]])
    tee_wake = junction_wake(*_tee(foil_chord_m=0.14, strut_x_m=-0.01))
    assert wake.seg_weight[0] == pytest.approx(-tee_wake.seg_weight[0], abs=1e-12)


def test_l_junction_strut_behind_patches_one_foil_strip():
    vessel, mesh = tee(0.0, strut_chord_m=0.13, strut_y_m=0.4, foil_strips=16, strut_strips=8)
    lay = layout(vessel, mesh)
    assert len(lay.junction_line) == 1
    wake = junction_wake(lay, lay.geometry())
    last = int(_strips(lay, "foil")[-1])
    np.testing.assert_array_equal(wake.patch_strip, [last])
    np.testing.assert_array_equal(wake.seg_strip, [last])
    np.testing.assert_array_equal(wake.lead[last, 1], _aft(lay, lay.geometry(),
                                                           int(_strips(lay, "strut")[-1]), 1))


def test_no_junction():
    lay = layout(*lone_wing(8))
    assert lay.junction_line.shape == (0, 2)
    geo = lay.geometry()
    wake = junction_wake(lay, geo)
    assert len(wake.patch_strip) == 0 and len(wake.seg_index) == 0
    np.testing.assert_array_equal(wake.lead, _default_lead(lay, geo))


def test_joint_angle_moves_the_wake_with_its_group():
    # Reference boat: the rudder on the elevator (joint yaw), the front strut on the front
    # foil (body frame; the strut ends ahead, a patch). A joint angle moves each result with the
    # frame of its strip, and the weights stay.
    vessel, lay = small_reference_boat()
    angles = {vessel.thing("rake", hs.Joint).angle: 0.05, vessel.thing("yaw", hs.Joint).angle: -0.03}
    still = junction_wake(lay, lay.geometry())
    moved = junction_wake(lay, lay.geometry(angles))
    assert len(lay.junction_line) == 2
    assert len(still.patch_strip) > 0
    poses = [frame_tree_of(vessel).motion(frame, angles) for frame in lay.group_frames]
    strip_group = lay.ring_group[lay.te_ring]
    for strip in range(len(lay.te_ring)):
        pose = poses[strip_group[strip]]
        np.testing.assert_allclose(moved.lead[strip], pose.apply(still.lead[strip]), atol=1e-12)
    for k, strip in enumerate(still.patch_strip):
        pose = poses[strip_group[strip]]
        np.testing.assert_allclose(moved.patch_corners[k], pose.apply(still.patch_corners[k]),
                                   atol=1e-12)
    np.testing.assert_array_equal(moved.patch_strip, still.patch_strip)
    np.testing.assert_array_equal(moved.patch_edge, still.patch_edge)
    np.testing.assert_array_equal(moved.seg_index, still.seg_index)
    np.testing.assert_array_equal(moved.seg_strip, still.seg_strip)
    np.testing.assert_allclose(moved.seg_weight, still.seg_weight, atol=1e-12)
