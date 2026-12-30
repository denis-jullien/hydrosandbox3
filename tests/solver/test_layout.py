# tests/solver/test_layout.py
import numpy as np
import pytest

import hydrosandbox as hs
from hydrosandbox.definition.craft import frame_tree_of
from hydrosandbox.definition.parts import frame_of
from hydrosandbox.solver.layout import layout
from hydrosandbox.solver.reference.kernels import ring_velocity, segment_velocity


def _reference():
    vessel = hs.reference_boat()
    plan = hs.Solve(dt_s=0.005, reference_speed_ms=6.0, speed_range_ms=(4.0, 10.0))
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
    angles = {vessel.thing("rake", hs.Joint).angle: 0.05, vessel.thing("yaw", hs.Joint).angle: -0.03}
    geo = lay.geometry(angles)
    part = vessel.part("elevator", hs.Foil)
    pose = frame_tree_of(vessel).motion(frame_of(part), angles)
    rows = lay.ring_part == lay.part_names.index(part.name)
    np.testing.assert_allclose(geo.collocation[rows], pose.apply(lay.collocation[rows]), atol=1e-12)
    np.testing.assert_allclose(geo.corners[rows], pose.apply(lay.corners[rows]), atol=1e-12)
    strips = lay.strip_part == lay.part_names.index(part.name)
    np.testing.assert_allclose(geo.te_nodes[strips], pose.apply(lay.te_nodes[strips]), atol=1e-12)
    np.testing.assert_allclose(np.linalg.norm(geo.normals, axis=1), 1.0, atol=1e-12)


def test_positive_flap_angle_turns_the_kinematic_normal_toward_the_stern():
    # CONVENTIONS: a positive flap angle moves the trailing edge toward the lower side (+z for a
    # level foil). The flap surface then runs from the hinge aft and down, and its upper normal
    # (-z at zero angle) leans aft: (-sin(beta), 0, -cos(beta)) for a level foil.
    vessel, mesh = _reference()
    lay = layout(vessel, mesh)
    geo = lay.geometry({vessel.thing("flap_port", hs.Flap).angle: 0.1})
    rows = lay.ring_flap == lay.flap_signals.index(vessel.thing("flap_port", hs.Flap).angle)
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


def test_index_arrays_of_the_reference_boat_agree_with_the_lattices():
    vessel, mesh = _reference()
    lay = layout(vessel, mesh)
    strips = len(lay.te_ring)
    np.testing.assert_array_equal(lay.ring_strip[lay.te_ring], np.arange(strips))
    for index, part in enumerate(vessel.lifting_parts()):
        lattice = mesh.of(part)
        n_chord = lattice.collocation.shape[1]
        own = lay.strip_part == index
        np.testing.assert_array_equal(lay.ring_chord_index[lay.te_ring[own]], n_chord - 1)
        ends = np.stack((lattice.nodes[:-1, -1], lattice.nodes[1:, -1]), axis=1)
        np.testing.assert_array_equal(lay.te_nodes[own], ends)
    ring_sum = np.bincount(lay.ring_strip, weights=lay.area_m2, minlength=strips)
    np.testing.assert_allclose(lay.strip_width_m * lay.strip_chord_m, ring_sum, rtol=1e-12)
    assert len(lay.hinge_axis) == 2 and np.all(lay.hinge_axis[:, 1] > 0.0)


def test_segment_table_of_the_reference_boat():
    # Bound segments: the leading segment of each ring, and the chordwise segments on each of
    # the n_span + 1 node lines of a part. The chordwise segment of the last row ends at the
    # trailing-edge node; the aft segment of a trailing-edge ring is not in the table.
    vessel, mesh = _reference()
    lay = layout(vessel, mesh)
    rings = len(lay.corners)
    chordwise = sum((mesh.of(p).collocation.shape[0] + 1) * mesh.of(p).collocation.shape[1]
                    for p in vessel.lifting_parts())
    assert lay.seg_start.shape == lay.seg_end.shape == (rings + chordwise, 3)
    first = lay.ring_chord_index == 0
    np.testing.assert_array_equal(lay.seg_plus[:rings], np.arange(rings))
    np.testing.assert_array_equal(lay.seg_minus[:rings], np.where(first, -1, np.arange(rings) - 1))
    np.testing.assert_array_equal(lay.seg_start[:rings], lay.corners[:, 0])
    np.testing.assert_array_equal(lay.seg_end[:rings], lay.corners[:, 1])
    # each segment takes the strip and the group of its + ring
    np.testing.assert_array_equal(lay.seg_strip, lay.ring_strip[lay.seg_plus])
    np.testing.assert_array_equal(lay.seg_group, lay.ring_group[lay.seg_plus])
    # a chordwise segment of the last row has one end at a trailing-edge node of its strip
    side = np.arange(len(lay.seg_plus)) >= rings
    last = side & np.isin(lay.seg_plus, lay.te_ring)
    te = lay.te_nodes[lay.seg_strip[last]]
    at_start = np.all(lay.seg_start[last][:, None] == te, axis=-1).any(axis=1)
    at_end = np.all(lay.seg_end[last][:, None] == te, axis=-1).any(axis=1)
    assert np.all(at_start ^ at_end)
    # the two tips of a part have one ring, a line between two strips has two
    assert np.sum(side & (lay.seg_minus < 0)) == sum(
        2 * mesh.of(p).collocation.shape[1] for p in vessel.lifting_parts())
    # strip split: a segment between two strips names the strip of its - ring as the other one
    between = side & (lay.seg_minus >= 0)
    np.testing.assert_array_equal(lay.seg_strip_other[~between], -1)
    np.testing.assert_array_equal(lay.seg_strip_other[between], lay.ring_strip[lay.seg_minus[between]])
    np.testing.assert_array_equal(lay.seg_strip_other[between], lay.seg_strip[between] - 1)


def test_geometry_moves_the_segments_with_their_group():
    vessel, mesh = _reference()
    lay = layout(vessel, mesh)
    angles = {vessel.thing("rake", hs.Joint).angle: 0.05, vessel.thing("yaw", hs.Joint).angle: -0.03, vessel.thing("flap_port", hs.Flap).angle: 0.1}
    geo = lay.geometry(angles)
    for group, frame in enumerate(lay.group_frames):
        pose = frame_tree_of(vessel).motion(frame, angles)
        rows = lay.seg_group == group
        np.testing.assert_allclose(geo.seg_start[rows], pose.apply(lay.seg_start[rows]), atol=1e-12)
        np.testing.assert_allclose(geo.seg_end[rows], pose.apply(lay.seg_end[rows]), atol=1e-12)


def test_bound_segments_and_shed_pieces_are_the_ring_system():
    # With gamma = 1 on all rings, only the first-row leading segments and the tip lines have a
    # net circulation. For any gamma, the bound segments (net circulation, direction of the
    # table) plus the pieces that are not bound (the aft segment of each trailing-edge ring and
    # the two pieces of its side segments behind the trailing-edge nodes) induce the velocity
    # of the rings: the identity is exact (Biot-Savart is linear in the circulation and additive
    # along a line). A segment with the wrong direction or the wrong + / - ring breaks it.
    lay = layout(*_reference())
    rings = len(lay.corners)
    side = np.arange(len(lay.seg_plus)) >= rings

    def net(gamma):
        return gamma[lay.seg_plus] - np.where(lay.seg_minus >= 0, gamma[lay.seg_minus], 0.0)

    flat = net(np.ones(rings))
    edge = np.concatenate((lay.ring_chord_index == 0, np.zeros(side.sum(), bool))) | (
        side & (lay.seg_minus < 0))
    np.testing.assert_array_equal(flat != 0.0, edge)
    np.testing.assert_array_equal(flat[edge], 1.0)

    gamma = np.random.default_rng(7).uniform(-1.0, 1.0, rings)
    points = lay.collocation + 0.01 * lay.normals
    rings_v = np.einsum("pqx,q->px", ring_velocity(points, lay.corners), gamma)
    bound = np.einsum("pmx,m->px", segment_velocity(points, lay.seg_start, lay.seg_end), net(gamma))
    te = lay.corners[lay.te_ring]
    starts = np.concatenate((te[:, 2], lay.te_nodes[:, 1], te[:, 3]))
    ends = np.concatenate((te[:, 3], te[:, 2], lay.te_nodes[:, 0]))
    shed = np.einsum("pmx,m->px", segment_velocity(points, starts, ends), np.tile(gamma[lay.te_ring], 3))
    np.testing.assert_allclose(bound + shed, rings_v, rtol=1e-9, atol=1e-11 * np.abs(rings_v).max())


def test_seg_chordwise_marks_the_chordwise_segments():
    vessel, mesh = _reference()
    lay = layout(vessel, mesh)
    rings = len(lay.ring_part)
    assert lay.seg_chordwise.dtype == np.bool_ and not lay.seg_chordwise.flags.writeable
    assert not lay.seg_chordwise[:rings].any() and lay.seg_chordwise[rings:].all()
    chordwise = sum((mesh.of(p).collocation.shape[0] + 1) * mesh.of(p).collocation.shape[1]
                    for p in vessel.lifting_parts())
    assert int(lay.seg_chordwise.sum()) == chordwise


def test_strip_point_is_the_quarter_chord_at_the_middle():
    from helpers import AF, BODY_PART

    foil = hs.Foil("plate", sections=(hs.Section((0.05, -0.6, 0.0), 0.2, AF),
                                      hs.Section((0.05, 0.6, 0.0), 0.2, AF)))
    vessel = hs.Craft("plate", [foil], body=BODY_PART)
    part_plan = hs.PartMesh(chordwise=4, max_ring_aspect=1.2 / 6 / 0.05 * (1 + 1e-9),
                            tip_inset=0.0, least_strips=1)
    plan = hs.Solve(dt_s=0.2 / (4 * 6.0), reference_speed_ms=6.0, speed_range_ms=(5.999, 6.001),
                    parts={"plate": part_plan})
    mesh = hs.mesh_unchecked(vessel, plan)
    lay = layout(vessel, mesh)
    lattice = mesh.of(foil)
    assert lay.strip_point.shape == (6, 3)
    np.testing.assert_allclose(lay.strip_point[:, 0], lattice.nodes[:-1, 0, 0] - 0.05, atol=1e-12)
    np.testing.assert_allclose(lay.strip_point[:, 0], 0.0, atol=1e-12)
    np.testing.assert_allclose(lay.strip_point[:, 1],
                               0.5 * (lattice.nodes[:-1, 0, 1] + lattice.nodes[1:, 0, 1]))
    np.testing.assert_allclose(lay.strip_point[:, 2], 0.0, atol=1e-12)
    # the two ends of the strips are the quarter chord at the node lines, in the order of the span
    assert lay.strip_ends.shape == (6, 2, 3)
    np.testing.assert_allclose(lay.strip_ends.mean(axis=1), lay.strip_point, atol=1e-15)
    np.testing.assert_allclose(lay.strip_ends[:, 0, 1], lattice.nodes[:-1, 0, 1], atol=1e-15)
    np.testing.assert_allclose(lay.strip_ends[:, 1, 1], lattice.nodes[1:, 0, 1], atol=1e-15)
    assert (lay.strip_flap == -1).all()
    np.testing.assert_allclose(lay.strip_eta, 0.5 * (lattice.eta[:-1] + lattice.eta[1:]))
    assert not lay.strip_point.flags.writeable and not lay.strip_eta.flags.writeable


def test_strip_flap_is_the_flap_of_the_trailing_edge_ring():
    vessel, mesh = _reference()
    lay = layout(vessel, mesh)
    np.testing.assert_array_equal(lay.strip_flap, lay.ring_flap[lay.te_ring])
    assert (lay.strip_flap >= 0).any() and (lay.strip_flap == -1).any()


def test_strip_point_moves_with_its_joint():
    vessel, mesh = _reference()
    lay = layout(vessel, mesh)
    angles = {vessel.thing("rake", hs.Joint).angle: 0.05, vessel.thing("yaw", hs.Joint).angle: -0.03}
    geo = lay.geometry(angles)
    strips = lay.strip_part == lay.part_names.index(vessel.part("elevator", hs.Foil).name)
    pose = frame_tree_of(vessel).motion(frame_of(vessel.part("elevator", hs.Foil)), angles)
    np.testing.assert_allclose(geo.strip_point[strips], pose.apply(lay.strip_point[strips]),
                               atol=1e-12)
    assert not np.allclose(geo.strip_point[strips], lay.strip_point[strips])
    for part in vessel.lifting_parts():  # each part moves with its own frame
        rows = lay.strip_part == lay.part_names.index(part.name)
        pose = frame_tree_of(vessel).motion(frame_of(part), angles)
        np.testing.assert_allclose(geo.strip_point[rows], pose.apply(lay.strip_point[rows]),
                                   atol=1e-12)
    np.testing.assert_allclose(lay.geometry().strip_point, lay.strip_point, atol=1e-12)


def _hinge_cosines(lay, mesh, vessel):
    """The cosine of each strip with a flap, from the hinge nodes of the mesh."""
    out = np.zeros(len(lay.strip_part))
    for index, part in enumerate(vessel.lifting_parts()):
        lattice = mesh.of(part)
        rows = np.flatnonzero(lay.strip_part == index)
        for local, row in enumerate(rows):
            if lay.strip_flap[row] < 0:
                continue
            side = lattice.nodes[local + 1, lattice.hinge_index] - lattice.nodes[local, lattice.hinge_index]
            out[row] = side @ lay.hinge_axis[lay.strip_flap[row]] / np.linalg.norm(side)
    return out


def test_the_hinge_cosine_is_one_for_a_straight_hinge():
    vessel, mesh = _reference()
    lay = layout(vessel, mesh)
    has = lay.strip_flap >= 0
    assert has.any() and (~has).any()
    np.testing.assert_allclose(lay.strip_hinge_cos[has], 1.0, atol=1e-12)
    assert (lay.strip_hinge_cos[~has] == 0.0).all()
    assert not lay.strip_hinge_cos.flags.writeable


def test_the_hinge_cosine_of_a_flap_across_a_break():
    af = hs.Airfoil.naca4("0012")
    sections = (hs.Section((0.0, -1.0, 0.3), 0.1, af), hs.Section((0.0, 0.0, 0.0), 0.1, af),
                hs.Section((0.0, 1.0, 0.3), 0.1, af))
    foil = hs.Foil("wing", sections=sections,
                   flaps=(hs.Flap("flap", 0.75, limits_rad=(-0.3, 0.3)),))
    body = hs.Body(mass_kg=70.0, cg_m=(0.0, 0.0, 0.0),
                   inertia_cg_kgm2=((20.0, 0.0, 0.0), (0.0, 35.0, 0.0), (0.0, 0.0, 35.0)))
    vessel = hs.Craft("wing", [foil], body=body)
    plan = hs.Solve(dt_s=0.005, reference_speed_ms=6.0, speed_range_ms=(4.0, 10.0))
    mesh = hs.mesh_unchecked(vessel, plan)
    lay = layout(vessel, mesh)
    want = _hinge_cosines(lay, mesh, vessel)
    np.testing.assert_allclose(lay.strip_hinge_cos, want, atol=1e-14)
    assert (lay.strip_hinge_cos > 0.0).all() and (lay.strip_hinge_cos < 1.0).all()


def _wing(sections, name="wing"):
    af = hs.Airfoil.naca4("0012")
    foil = hs.Foil(name, sections=tuple(hs.Section(p, 0.1, af) for p in sections),
                   flaps=(hs.Flap("flap", 0.75, limits_rad=(-0.3, 0.3)),))
    body = hs.Body(mass_kg=70.0, cg_m=(0.0, 0.0, 0.0),
                   inertia_cg_kgm2=((20.0, 0.0, 0.0), (0.0, 35.0, 0.0), (0.0, 0.0, 35.0)))
    vessel = hs.Craft(name, [foil], body=body)
    plan = hs.Solve(dt_s=0.005, reference_speed_ms=6.0, speed_range_ms=(4.0, 10.0))
    return layout(vessel, hs.mesh_unchecked(vessel, plan))


def test_the_hinge_cosine_is_one_for_a_span_index_in_each_direction():
    ends = [(0.0, -1.0, 0.0), (0.0, 1.0, 0.0)]
    for sections in (ends, ends[::-1]):
        lay = _wing(sections)
        np.testing.assert_allclose(lay.strip_hinge_cos, 1.0, atol=1e-12)


def test_the_hinge_cosine_of_a_kinked_line_is_in_0_1_for_each_span_direction():
    kinked = [(0.0, -1.0, 0.3), (0.0, 0.0, 0.0), (0.0, 1.0, 0.3)]
    for sections in (kinked, kinked[::-1]):
        lay = _wing(sections)
        assert (lay.strip_hinge_cos > 0.0).all() and (lay.strip_hinge_cos < 1.0).all()


def test_the_hinge_cosine_is_one_when_the_hinge_axis_is_flipped(monkeypatch):
    import hydrosandbox.solver.layout as layout_module

    ends = [(0.0, -1.0, 0.0), (0.0, 1.0, 0.0)]
    plain = _wing(ends)
    real = layout_module._hinge

    def flipped(lattice, number):
        point, axis = real(lattice, number)
        return point, -axis

    monkeypatch.setattr(layout_module, "_hinge", flipped)
    lay = _wing(ends)
    np.testing.assert_allclose(lay.hinge_axis, -plain.hinge_axis, rtol=1e-12)
    np.testing.assert_allclose(lay.strip_hinge_cos, 1.0, rtol=1e-12)
