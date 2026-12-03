# tests/cad/test_kernel.py
# The CAD session on files that the kernel wrote (tests/cad/conftest.py): exact known answers.
import dataclasses
import json
import math
import subprocess
import sys

import numpy as np
import pytest

import hydrosandbox as hs
from cad.conftest import (
    AXES,
    BODY_RADIUS,
    CHORD,
    DIHEDRAL,
    HOLE_AXIS,
    HOLE_RADIUS,
    IDENTITY,
    NACA,
    SPAN,
    SPHERE_GAP,
    SPHERE_RADIUS,
    STRUT_AXIS,
    STRUT_RADIUS,
    TORUS_CENTRE,
    TWISTED,
    V_CHORD,
    V_HALF,
    ocp,
    section_points,
)
from hydrosandbox.cad import open_step, section_of
from hydrosandbox.cli import main
from hydrosandbox.errors import InvalidDefinition, InvalidGeometry, UnknownKeys

UP = (0.0, 0.0, -1.0)  # body axes: the upper side of the test foils


def naca0012_dense(n=20001):
    """The NACA 0012 surface of the loop (closed trailing edge, -0.1036), upper then lower, as a
    dense polyline in unit-chord axes."""
    x = 0.5 * (1.0 - np.cos(np.linspace(0.0, np.pi, n)))
    y = 0.6 * (0.2969 * np.sqrt(x) - 0.1260 * x - 0.3516 * x**2 + 0.2843 * x**3 - 0.1036 * x**4)
    return np.vstack([np.column_stack([x, y])[::-1], np.column_stack([x, -y])[1:]])


def distance_to_polyline(points, line):
    """The distance of each 2-D point to a polyline (segment projection)."""
    a, b = line[:-1], line[1:]
    ab = b - a
    length2 = np.sum(ab * ab, axis=1)
    out = np.empty(len(points))
    for k, p in enumerate(points):
        t = np.clip(np.sum((p - a) * ab, axis=1) / length2, 0.0, 1.0)
        out[k] = np.min(np.linalg.norm(a + t[:, None] * ab - p, axis=1))
    return out


def chord_twist_le(points):
    """Chord, twist and leading edge of a section given as points in a plane normal to body y,
    by the rule of the session: the two farthest points; the forward one is the leading edge;
    the twist is positive when the trailing edge is below (toward +z, the lower side)."""
    d = np.linalg.norm(points[:, None, :] - points[None, :, :], axis=2)
    i, j = np.unravel_index(np.argmax(d), d.shape)
    le, te = (points[i], points[j]) if points[i][0] > points[j][0] else (points[j], points[i])
    return float(d[i, j]), math.atan2(te[2] - le[2], le[0] - te[0]), le


def test_solid_table(step_files):
    with open_step(step_files["extruded"], AXES) as session:
        table = session.solids()
    assert len(table) == 1
    solid = table[0]
    assert solid.index == 0
    assert solid.extent_m == pytest.approx((0.1, 0.4, 0.012), abs=1e-4)
    assert solid.bbox_min_m == pytest.approx((-0.1, -0.2, -0.006), abs=1e-4)
    assert solid.volume_m3 == pytest.approx(0.685 * 0.12 * 0.1**2 * 0.4, rel=0.01)
    assert solid.faces == 4  # upper, lower, two end caps
    assert solid.matches(solid)
    assert not solid.matches(hs.cad.SolidInfo(0, (-0.101, -0.202, -0.00606),
                                              (0.0, 0.202, 0.00606), solid.volume_m3 * 1.03, 4))


def test_a_cut_gives_the_section(step_files):
    with open_step(step_files["extruded"], AXES) as session:
        cut = session.cut(0, (0.0, 0.0, 0.0), (0.0, 1.0, 0.0), upper=UP)
        on_faces = session.distance_m(0, cut.loop_m[::5])
    assert on_faces.max() < 1e-6  # on the section curve of the CAD faces (measured 4.8e-8 m)
    # sharp: xy ends at its first point again; loop_m has each point one time
    assert cut.loop_m.shape[1] == 3 and cut.xy.shape == (len(cut.loop_m) + 1, 2)
    assert cut.xy[-1] == pytest.approx(cut.xy[0], abs=1e-15)
    assert np.linalg.norm(np.diff(cut.loop_m, axis=0), axis=1).min() > 0.0
    assert np.linalg.norm(cut.loop_m[-1] - cut.loop_m[0]) > 0.0
    assert 150 <= len(cut.loop_m) <= 200
    assert np.allclose(cut.loop_m[:, 1], 0.0, atol=1e-9)  # in the plane
    assert cut.chord_m == pytest.approx(CHORD, abs=1e-6)
    assert cut.twist_rad == pytest.approx(0.0, abs=1e-6)
    assert cut.leading_edge_m == pytest.approx((0.0, 0.0, 0.0), abs=1e-6)
    assert cut.trailing_edge_m == pytest.approx((-0.1, 0.0, 0.0), abs=1e-6)
    assert cut.te_gap == pytest.approx(0.0, abs=1e-9)  # sharp: the loop ends where it starts
    assert cut.plane_normal == pytest.approx((0.0, 1.0, 0.0))
    # the shape: every point within 1e-5 chord of the NACA 0012 surface
    assert distance_to_polyline(cut.xy, naca0012_dense()).max() < 1e-5
    # order: trailing edge, upper side (y > 0), leading edge, lower side, trailing edge
    i_le = int(np.argmin(cut.xy[:, 0]))
    assert cut.xy[0] == pytest.approx((1.0, 0.0), abs=1e-6)
    assert np.all(cut.xy[1:i_le, 1] > 0.0) and np.all(cut.xy[i_le + 1:-1, 1] < 0.0)
    # more points at the leading edge than at mid chord
    step = np.linalg.norm(np.diff(cut.xy, axis=0), axis=1)
    assert step[i_le - 2:i_le + 2].max() < 0.5 * np.median(step)
    # the record is read-only, and the shape makes an airfoil
    assert not cut.loop_m.flags.writeable and not cut.xy.flags.writeable
    airfoil = hs.Airfoil.from_points("cut", cut.xy)
    assert airfoil.thickness_ratio == pytest.approx(0.12, abs=1e-4)


def rebuilt(cut, u0=UP):
    """The loop of a cut made again from `Airfoil.from_points(cut.xy)`, the leading edge, the
    chord and the twist by the station rule with no bend: E + ch [a (-X) + b u0], with
    a = x cos tw + y sin tw, b = y cos tw - x sin tw. For a cut normal to body y."""
    airfoil = hs.Airfoil.from_points("cut", cut.xy)
    xy = np.vstack([np.array(airfoil.upper)[::-1], np.array(airfoil.lower)[1:]])
    tw = cut.twist_rad
    a = xy[:, 0] * math.cos(tw) + xy[:, 1] * math.sin(tw)
    b = xy[:, 1] * math.cos(tw) - xy[:, 0] * math.sin(tw)
    back = np.array([-1.0, 0.0, 0.0])
    points = np.asarray(cut.leading_edge_m) + cut.chord_m * (
        a[:, None] * back + b[:, None] * np.asarray(u0))
    return points[: len(cut.loop_m)]


def test_a_blunt_trailing_edge_keeps_its_corners(step_files):
    base = 2 * 0.6 * (0.2969 - 0.1260 - 0.3516 + 0.2843 - 0.1015)  # over the chord: 0.00252
    with open_step(step_files["blunt"], AXES) as session:
        cut = session.cut(0, (0.0, 0.1, 0.0), (0.0, 1.0, 0.0), upper=UP)
    # the two corners are the ends of the loop, the upper one first; the base is not in it
    corners = np.array([[-CHORD, 0.1, -0.5 * base * CHORD], [-CHORD, 0.1, 0.5 * base * CHORD]])
    assert cut.loop_m[0] == pytest.approx(corners[0], abs=1e-9)
    assert cut.loop_m[-1] == pytest.approx(corners[1], abs=1e-9)
    assert cut.xy.shape == (len(cut.loop_m), 2)
    assert cut.te_gap == pytest.approx(base, rel=1e-6)
    assert np.all(cut.loop_m[1:-1, 0] > -CHORD + 1e-6)
    # the trailing edge is the middle of the base: chord, twist and corners follow
    assert cut.trailing_edge_m == pytest.approx((-CHORD, 0.1, 0.0), abs=1e-9)
    assert cut.leading_edge_m == pytest.approx((0.0, 0.1, 0.0), abs=1e-9)
    assert cut.chord_m == pytest.approx(CHORD, abs=1e-9)
    assert cut.twist_rad == pytest.approx(0.0, abs=1e-9)
    assert cut.xy[0] == pytest.approx((1.0, 0.5 * base), abs=1e-9)
    assert cut.xy[-1] == pytest.approx((1.0, -0.5 * base), abs=1e-9)
    airfoil = hs.Airfoil.from_points("blunt", cut.xy)
    assert airfoil.thickness_ratio == pytest.approx(0.12, abs=1e-3)
    # the round trip: Airfoil.from_points placed by the station rule gives the loop back
    assert np.abs(rebuilt(cut) - cut.loop_m).max() < 1e-9


def test_a_rounded_base_keeps_the_farthest_pair(step_files):
    # a half circle through the two corners is no straight base: the trailing edge is the aft
    # point of the farthest pair, on the arc, and the loop starts and ends there
    radius = 0.6 * (0.2969 - 0.1260 - 0.3516 + 0.2843 - 0.1015) * CHORD  # 0.126 mm
    with open_step(step_files["rounded"], AXES) as session:
        cut = session.cut(0, (0.0, 0.1, 0.0), (0.0, 1.0, 0.0), upper=UP)
    assert cut.te_gap == 0.0
    assert cut.chord_m == pytest.approx(CHORD + radius, abs=1e-6)
    assert cut.trailing_edge_m == pytest.approx((-CHORD - radius, 0.1, 0.0), abs=1e-6)
    assert cut.twist_rad == pytest.approx(0.0, abs=1e-5)
    assert np.abs(rebuilt(cut) - cut.loop_m).max() < 1e-9


def test_a_cambered_cut_comes_back(step_files):
    with open_step(step_files["cambered"], AXES) as session:
        cut = session.cut(0, (0.0, -0.05, 0.0), (0.0, 1.0, 0.0), upper=UP)
    # the shape: NACA 4406. (A point-by-point check against the 101-point loop is not exact:
    # its farthest point on the thin nose is up to one point spacing, 1.4e-3 chord, off.)
    airfoil = hs.Airfoil.from_points("cut", cut.xy)
    x = np.linspace(0.0, 1.0, 201)
    assert airfoil.camber(x).max() == pytest.approx(0.04, abs=1e-3)
    assert airfoil.thickness_ratio == pytest.approx(0.06, abs=1e-3)
    assert cut.chord_m == pytest.approx(CHORD, abs=1e-5)
    assert np.abs(rebuilt(cut) - cut.loop_m).max() < 1e-9


@pytest.mark.parametrize("code", ["2412", "4406", "6406", "6403", "9403"])
def test_the_upper_side_comes_first_in_both_loop_directions(code):
    # the kernel gives the loop in either direction: the cut must not depend on it
    from hydrosandbox.cad.session import _section

    a = hs.Airfoil.naca4(code, n=400)
    selig = np.vstack([np.array(a.upper)[::-1], np.array(a.lower)[1:-1]])
    for negative in (False, True):
        xy = selig * (1.0, -1.0) if negative else selig  # negative camber: the side toward UP
        for way in (1, -1):
            loop = np.roll(xy[::way], 37, axis=0)
            points = np.column_stack([-CHORD * loop[:, 0], np.zeros(len(loop)),
                                      -CHORD * loop[:, 1]])
            cut = _section(points, [], ((0.0, 0.0, 0.0), (0.0, 1.0, 0.0)), np.array(UP), 200,
                           "probe", "plane", {"site": "test"})
            i_le = int(np.argmin(cut.xy[:, 0]))
            assert cut.xy[1:i_le, 1].mean() > cut.xy[i_le + 1:-1, 1].mean(), (negative, way)
            hs.Airfoil.from_points("cut", cut.xy)  # Selig order, upper first
            assert np.abs(rebuilt(cut) - cut.loop_m).max() < 1e-9


@pytest.mark.parametrize("y", [0.075, 0.2])
def test_a_cut_of_the_twisted_foil(step_files, y):
    k = 0 if y < TWISTED[1][0][1] else 1
    t = (y - TWISTED[k][0][1]) / (TWISTED[k + 1][0][1] - TWISTED[k][0][1])
    loft = (1.0 - t) * section_points(*TWISTED[k]) + t * section_points(*TWISTED[k + 1])
    chord, twist, le = chord_twist_le(loft)
    with open_step(step_files["twisted"], AXES) as session:
        cut = session.cut(0, (0.0, y, 0.0), (0.0, 1.0, 0.0), upper=UP)
    assert cut.chord_m == pytest.approx(chord, abs=1e-4)
    assert cut.twist_rad == pytest.approx(twist, abs=1e-4)
    assert cut.leading_edge_m == pytest.approx(tuple(le), abs=1e-4)
    # the twist of the station rule (0.04 rad at the root, 0 at y = 0.15, -0.05 at the tip): the
    # chord line of the straight-line loft is the sum of the two chord vectors, (1 - t) and t
    w = [(1.0 - t) * TWISTED[k][1], t * TWISTED[k + 1][1]]
    tw = [TWISTED[k][2], TWISTED[k + 1][2]]
    expected = math.atan2(w[0] * math.sin(tw[0]) + w[1] * math.sin(tw[1]),
                          w[0] * math.cos(tw[0]) + w[1] * math.cos(tw[1]))
    assert cut.twist_rad == pytest.approx(expected, abs=1e-4)
    # the normal turned over gives the same section: `upper` sets the side, not the normal
    with open_step(step_files["twisted"], AXES) as session:
        turned = session.cut(0, (0.0, y, 0.0), (0.0, -1.0, 0.0), upper=UP)
    assert turned.twist_rad == pytest.approx(cut.twist_rad, abs=1e-9)
    assert np.allclose(turned.xy[[0, -1]], cut.xy[[0, -1]], atol=1e-9)


def test_distance(step_files):
    # points on the upper and lower surface at mid span, moved 1 mm out along the normal
    x = np.array([0.1, 0.3, 0.5, 0.8])
    dy = 0.6 * (0.2969 * 0.5 / np.sqrt(x) - 0.126 - 2 * 0.3516 * x + 3 * 0.2843 * x**2
                - 4 * 0.1036 * x**3)
    yt = 0.6 * (0.2969 * np.sqrt(x) - 0.126 * x - 0.3516 * x**2 + 0.2843 * x**3 - 0.1036 * x**4)
    points = []
    for side in (1.0, -1.0):
        normal = np.column_stack([-dy, np.full_like(x, side)])  # (x/c, y/c), outward
        normal /= np.linalg.norm(normal, axis=1)[:, None]
        xy = np.column_stack([x, side * yt]) * CHORD + 0.001 * normal
        # body: x = -x/c ch, z = -y/c ch (the upper side is -z)
        points += [(-a, 0.03, -b) for a, b in xy]
    inside = (-0.3 * CHORD, -0.05, 0.0)  # on the chord line, inside the foil
    with open_step(step_files["extruded"], AXES) as session:
        outside = session.distance_m(0, points)
        middle = session.distance_m(0, inside)
    assert outside.shape == (8,)
    assert outside == pytest.approx(0.001, abs=1e-6)
    expected = distance_to_polyline(np.array([[0.3, 0.0]]), naca0012_dense())[0] * CHORD
    assert expected > 0.005
    assert middle == pytest.approx([expected], abs=1e-6)


class _NotDone:
    """A stand-in for BRepExtrema_DistShapeShape whose computation is not done."""

    def __init__(self, *args):
        pass

    def IsDone(self):
        return False


def _fails(*args):
    raise RuntimeError("Standard_Failure (forced by the test)")


def test_a_failed_distance_raises(step_files, monkeypatch):
    # The kernel calls BRepExtrema_DistShapeShape when no projection on the face and on its
    # edges is found: make the projections fail, and the last candidate not done.
    with open_step(step_files["extruded"], AXES) as session:
        monkeypatch.setattr(ocp.GeomAPI, "GeomAPI_ProjectPointOnSurf", _fails)
        monkeypatch.setattr(ocp.GeomAPI, "GeomAPI_ProjectPointOnCurve", _fails)
        monkeypatch.setattr(ocp.BRepExtrema, "BRepExtrema_DistShapeShape", _NotDone)
        with pytest.raises(InvalidGeometry) as error:
            session.distance_m(0, [(0.0, 0.0, 0.0), (-0.05, 0.01, 0.0)])
    assert error.value.data["solid"] == 0
    assert error.value.data["point_m"] == (0.0, 0.0, 0.0)
    assert isinstance(error.value.data["face"], int)
    assert "face" in error.value.message and "solid 0" in error.value.message


def test_a_point_on_an_edge_of_the_faces_is_on_the_surface(step_files):
    # The tip of the twisted foil is a flat cap: its outline is an edge of the cap and of the
    # side faces. The middle of each segment of the outline is within 1e-5 m of it. The
    # distance of OpenCASCADE alone (BRepExtrema_DistShapeShape) gave the distance to the
    # leading-edge vertex for some of them: up to 0.8 mm with the kernel of stage 1b (Task 7),
    # up to 0.29 mm with OCP 8.0.1 (2026-11-21).
    with open_step(step_files["twisted"], AXES) as session:
        cut = session.cut(0, (0.0, 0.3, 0.0), (0.0, 1.0, 0.0), upper=UP)
        middle = 0.5 * (cut.loop_m + np.roll(cut.loop_m, -1, axis=0))
        found = session.distance_m(0, middle)
    assert found.max() < 1e-5


def _to_body_edge(point, axis_xy, radius, side):
    """The distance of a point (m) to the edge where a round cylinder along z (axis at
    `axis_xy`, `radius`) meets the round body (y^2 + z^2 = BODY_RADIUS^2), on the side of z
    with the sign `side`: the smallest distance to 2e6 + 1 points of the curve (a step of
    3.8e-8 m along it, so the value is high by 2e-8 m or less)."""
    theta = np.linspace(0.0, 2.0 * math.pi, 2_000_001)
    y = axis_xy[1] + radius * np.sin(theta)
    curve = np.column_stack([axis_xy[0] + radius * np.cos(theta), y,
                             side * np.sqrt(BODY_RADIUS**2 - y**2)])
    return float(np.min(np.linalg.norm(curve - np.asarray(point), axis=1)))


def test_the_distance_on_trimmed_analytic_faces(step_files):
    # On a sphere or a cylinder the projection of a point has two solutions, a near one and a
    # far one. At each point below, the near solution on each of the two faces next to the
    # point is outside the trimmed face (in the part that the other solid removed), and the far
    # one is inside it (20 mm or more away). The nearest point of the solid is on the edge where
    # the two faces meet. Commit f358cc6 did not try the edges there: it gave the far solution
    # (99.92 mm, 80.0 mm, 23.81 mm, 24.00 mm, 21.87 mm in the order below).
    #
    # Two spheres: the edge is the circle of radius 0.04 m in the plane x = 0.03 m, centre on
    # the x axis. (0.03, 0, 0.0399) is 0.1 mm from it, inside the solid. (0.03, 0, 0), the
    # centre of the circle, is 40 mm from it and from each trimmed sphere (the nearest point of
    # a sphere with x <= 0.03 m is on the circle).
    with open_step(step_files["spheres"], IDENTITY) as session:
        assert len(session.solids()) == 1
        found = session.distance_m(0, [(0.03, 0.0, 0.0399), (0.03, 0.0, 0.0)])
    assert found == pytest.approx([1e-4, 0.04], abs=1e-9)
    # The round body with a strut and with a hole: the edge is where the two cylinders meet.
    strut_point = (0.141550, 0.005748, 0.029319)
    with open_step(step_files["body_strut"], IDENTITY) as session:
        found = session.distance_m(0, strut_point)
    expected = _to_body_edge(strut_point, STRUT_AXIS, STRUT_RADIUS, 1.0)
    assert expected == pytest.approx(2.41e-4, abs=1e-6)
    assert found == pytest.approx([expected], abs=5e-8)
    hole_points = ((0.152392, 0.019756, -0.022955), (0.145659, 0.016861, 0.024353))
    with open_step(step_files["body_hole"], IDENTITY) as session:
        found = session.distance_m(0, hole_points)
    expected = [_to_body_edge(hole_points[0], HOLE_AXIS, HOLE_RADIUS, -1.0),
                _to_body_edge(hole_points[1], HOLE_AXIS, HOLE_RADIUS, 1.0)]
    assert expected == pytest.approx([3.76e-4, 2.310e-3], abs=1e-6)
    assert found == pytest.approx(expected, abs=5e-8)


def test_surface_points_are_on_the_surface(step_files):
    spacing = 0.01
    with open_step(step_files["extruded"], AXES) as session:
        points = session.surface_points(0, spacing)
        sample = points[:: max(1, len(points) // 40)]
        distance = session.distance_m(0, sample)
    assert points.shape[1] == 3
    # area of the foil: two sides of about 2.03 chord by the span, two end caps
    area = 2.0 * 1.0 * CHORD * SPAN
    assert 0.5 * area / spacing**2 < len(points) < 5.0 * area / spacing**2
    assert distance.max() < 1e-6
    assert points.min(axis=0) == pytest.approx((-0.1, -0.2, -0.006), abs=1e-4)
    assert points.max(axis=0) == pytest.approx((0.0, 0.2, 0.006), abs=1e-4)


def _on_sphere(count):
    """`count` points of a Fibonacci lattice on the unit sphere: about equal areas."""
    k = np.arange(count) + 0.5
    z = 1.0 - 2.0 * k / count
    angle = math.pi * (1.0 + math.sqrt(5.0)) * k
    r = np.sqrt(1.0 - z * z)
    return np.column_stack([r * np.cos(angle), r * np.sin(angle), z])


def test_surface_points_follow_their_rule_on_trimmed_faces(step_files):
    # The two joined spheres: two trimmed faces that meet on a circle (radius 0.04 m in the
    # plane x = 0.03 m), area 2 (4 pi R^2 - 2 pi R h) with h = 0.02 m.
    spacing = 0.005
    with open_step(step_files["spheres"], IDENTITY) as session:
        points = session.surface_points(0, spacing)
    plane = 0.5 * SPHERE_GAP
    centre = np.array([SPHERE_GAP, 0.0, 0.0])
    # Each point is on a trimmed face: on the first sphere with x <= 0.03 m, or on the second
    # with x >= 0.03 m. The margin 1e-6 m: an edge that the boolean operation made is a curve
    # within its tolerance of the faces (6.6e-7 m measured on the seam of a sphere).
    first = np.abs(np.linalg.norm(points, axis=1) - SPHERE_RADIUS) < 1e-6
    second = np.abs(np.linalg.norm(points - centre, axis=1) - SPHERE_RADIUS) < 1e-6
    assert np.all((first & (points[:, 0] <= plane + 1e-6))
                  | (second & (points[:, 0] >= plane - 1e-6)))
    assert first.any() and second.any()
    # The count: the area over spacing^2 is the count of a square grid; the grid in the
    # parameters of a sphere has more points near its poles.
    area = 2.0 * (4.0 * math.pi * SPHERE_RADIUS**2 - 2.0 * math.pi * SPHERE_RADIUS * 0.02)
    assert area / spacing**2 < len(points) < 3.0 * area / spacing**2
    # Cover: a dense sample of the trimmed faces made here from the geometry (not from the
    # kernel). No point of it is farther from the set than 0.71 spacing. Why 0.71: two
    # neighbour points of a face grid are spacing or less apart, so a point of a cell is within
    # half a diagonal of the cell, 0.707 spacing, of a corner; at a trimmed border, the cut
    # cells are filled by the points of the edge, spacing or less apart. Measured 0.687, 0.696
    # and 0.699 at spacings of 10, 5 and 3 mm.
    unit = _on_sphere(40000) * SPHERE_RADIUS
    turn = np.linspace(0.0, 2.0 * math.pi, 2000, endpoint=False)
    ring = math.sqrt(SPHERE_RADIUS**2 - plane**2)
    dense = np.vstack([unit[unit[:, 0] <= plane], (unit + centre)[(unit + centre)[:, 0] >= plane],
                       np.column_stack([np.full_like(turn, plane), ring * np.cos(turn),
                                        ring * np.sin(turn)])])
    worst = 0.0
    for start in range(0, len(dense), 1000):
        q = dense[start:start + 1000]
        square = (q * q).sum(1)[:, None] - 2.0 * q @ points.T + (points * points).sum(1)[None, :]
        worst = max(worst, float(np.sqrt(np.maximum(square.min(axis=1), 0.0)).max()))
    assert worst <= 0.71 * spacing


def test_wrong_unit_is_refused(step_files):
    with pytest.raises(InvalidDefinition) as error:
        open_step(step_files["inch"], AXES)
    assert "inch" in error.value.message and "'mm'" in error.value.message
    assert error.value.data["file_unit"] == "inch" and error.value.data["unit"] == "mm"
    with pytest.raises(InvalidDefinition) as error:
        open_step(step_files["extruded"], dataclasses.replace(AXES, unit="m"))
    assert "'mm'" in error.value.message and "'m'" in error.value.message
    with pytest.raises(InvalidDefinition) as error:
        open_step(step_files["no_unit"], AXES)
    assert "no length unit" in error.value.message
    assert "GLOBAL_UNIT_ASSIGNED_CONTEXT" in error.value.message  # the statements found
    with pytest.raises(InvalidDefinition) as error:
        open_step(step_files["mixed"], AXES)
    assert error.value.data["file_units"] == ["inch", "mm"]
    assert "CONVERSION_BASED_UNIT('INCH'" in error.value.message
    with pytest.raises(InvalidDefinition, match="'cm'"):
        open_step(step_files["extruded"], dataclasses.replace(AXES, unit="cm"))
    with pytest.raises(InvalidDefinition, match="give hs.Placement"):
        open_step(step_files["extruded"], "mm")  # pyright: ignore[reportArgumentType]
    with pytest.raises(InvalidDefinition, match="no file"):
        open_step(step_files["extruded"].with_name("missing.step"), AXES)
    with open_step(step_files["inch"], dataclasses.replace(AXES, unit="inch")) as session:
        # the kernel reads the declared unit: 25.4 times the size in mm
        assert session.solids()[0].extent_m[1] == pytest.approx(0.4 * 25.4, rel=1e-6)
    with pytest.raises(InvalidDefinition) as error:
        open_step(step_files["metre"], AXES)
    assert error.value.data["file_unit"] == "m"
    # the axes map of before had the body origin at file (0, 200, 0) in metres: at_m (0, 200, 0)
    metre_axes = hs.Placement((0.0, 200.0, 0.0), hs.Axes("+x", "-y", "-z"), "m")
    with open_step(step_files["metre"], metre_axes) as session:
        # the same numbers read as metres: 1000 times the size in mm, and the cut follows
        assert session.solids()[0].extent_m == pytest.approx((100.0, 400.0, 12.0), rel=1e-3)
        cut = session.cut(0, (0.0, 0.0, 0.0), (0.0, 1.0, 0.0), upper=UP)
        assert cut.chord_m == pytest.approx(1000.0 * CHORD, rel=1e-9)


def test_a_cut_past_the_tip_and_an_unknown_solid(step_files):
    with open_step(step_files["extruded"], AXES) as session:
        with pytest.raises(InvalidGeometry) as error:
            session.cut(0, (0.0, 0.25, 0.0), (0.0, 1.0, 0.0), upper=UP)
        assert "solid 0" in error.value.message and "0.25" in error.value.message
        assert error.value.data["solid"] == 0
        assert error.value.data["plane_point_m"] == (0.0, 0.25, 0.0)
        with pytest.raises(UnknownKeys) as error:
            session.cut(5, (0.0, 0.0, 0.0), (0.0, 1.0, 0.0), upper=UP)
        assert error.value.data["known"] == [0]
        with pytest.raises(UnknownKeys):
            session.distance_m(5, (0.0, 0.0, 0.0))
        # a cut across the span: the chord line is along y, 90 degrees from x
        with pytest.raises(InvalidGeometry, match="45"):
            session.cut(0, (-0.05, 0.0, 0.0), (1.0, 0.0, 0.0), upper=UP)
        # values of the wrong kind
        with pytest.raises(InvalidDefinition, match="samples"):
            session.cut(0, (0.0, 0.0, 0.0), (0.0, 1.0, 0.0), upper=UP, samples=4)
        with pytest.raises(InvalidDefinition, match="points_m"):
            session.distance_m(0, [[0.0, 0.0]])
        with pytest.raises(InvalidDefinition, match="spacing_m"):
            session.surface_points(0, 0.0)
        # `upper` almost in the plane of -X and the normal chooses no side
        with pytest.raises(InvalidDefinition, match="chooses no side"):
            session.cut(0, (0.0, 0.0, 0.0), (0.0, 1.0, 0.0), upper=(-1.0, 1.0, 1e-7))
        # `upper` along the plane normal chooses no side
        with pytest.raises(InvalidDefinition, match="upper"):
            session.cut(0, (0.0, 0.0, 0.0), (0.0, 1.0, 0.0), upper=(0.0, 1.0, 0.0))
    # a plane through the box of the solid that misses the solid: the kernel gives no loop.
    # Over the twisted foil x + y is at most 0.25 (the tip leading edge); the box reaches 0.3.
    with (open_step(step_files["twisted"], AXES) as session,
          pytest.raises(InvalidGeometry, match="misses the solid") as error):
        session.cut(0, (-0.01, 0.29, 0.0), (1.0, 1.0, 0.0), upper=UP)
    assert error.value.data["loops"] == 0


def test_a_cut_with_two_loops_is_refused(step_files):
    with (open_step(step_files["torus"], AXES) as session,
          pytest.raises(InvalidGeometry) as error):
        session.cut(0, TORUS_CENTRE, (0.0, 1.0, 0.0), upper=UP)
    assert error.value.data["loops"] == 2 and "2 loops" in error.value.message


def test_two_sessions_at_one_time_work(step_files):
    # each session has its own model of the kernel: both work, in any order of calls
    with (open_step(step_files["extruded"], AXES) as first,
          open_step(step_files["pair"], AXES) as second):
        assert len(first.solids()) == 1 and len(second.solids()) == 2
        cut = first.cut(0, (0.0, 0.0, 0.0), (0.0, 1.0, 0.0), upper=UP)
        assert len(second.solids()) == 2
        assert first.distance_m(0, cut.loop_m[::20]).max() < 1e-6
        assert cut.chord_m == pytest.approx(CHORD, abs=1e-6)
        rear = next(row.index for row in second.solids() if row.extent_m[1] < 0.5)
        other = second.cut(rear, (0.0, 0.0, 0.0), (0.0, 1.0, 0.0), upper=UP)
        assert other.chord_m == pytest.approx(CHORD, abs=1e-6)
        first.close()
        assert len(second.solids()) == 2  # closing one does not close the other
        with pytest.raises(InvalidDefinition, match="closed"):
            first.solids()
    # closed also when the body raised
    with pytest.raises(UnknownKeys), open_step(step_files["extruded"], AXES) as s:
        s.solids()
        s.cut(3, (0.0, 0.0, 0.0), (0.0, 1.0, 0.0), upper=UP)
    with open_step(step_files["twisted"], AXES) as session:
        assert len(session.solids()) == 1


def test_a_closed_session_is_refused(step_files):
    session = open_step(step_files["extruded"], AXES)
    assert session.source.sha256 == hs.SourceFile(
        str(step_files["extruded"]), session.source.sha256).sha256
    assert len(session.source.sha256) == 64
    session.close()
    session.close()  # a second close does nothing
    for call in (
        session.solids,
        lambda: session.cut(0, (0.0, 0.0, 0.0), (0.0, 1.0, 0.0), upper=UP),
        lambda: session.distance_m(0, (0.0, 0.0, 0.0)),
        lambda: session.surface_points(0, 0.01),
    ):
        with pytest.raises(InvalidDefinition, match="closed"):
            call()


def test_importing_hydrosandbox_does_not_import_ocp(step_files):
    code = ("import sys, hydrosandbox, hydrosandbox.cad\n"
            "assert 'OCP' not in sys.modules, 'OCP imported'\n")
    subprocess.run([sys.executable, "-c", code], check=True)
    # with no OCP: the error names the package and the pixi line
    code = (
        "import sys\n"
        "sys.modules['OCP'] = None\n"
        "import hydrosandbox as hs\n"
        "from hydrosandbox.errors import InvalidDefinition\n"
        "placement = hs.Placement((0.0, 0.2, 0.0), hs.Axes('+x', '-y', '-z'), 'mm')\n"
        "try:\n"
        f"    hs.cad.open_step({str(step_files['extruded'])!r}, placement)\n"
        "except InvalidDefinition as error:\n"
        "    print(error.message)\n"
    )
    out = subprocess.run([sys.executable, "-c", code], check=True, capture_output=True,
                         text=True).stdout
    assert "'OCP'" in out and 'cadquery-ocp-novtk = ">=8.0.1,<9"' in out
    assert "[pypi-dependencies]" in out


def test_no_output_on_the_terminal(step_files, capfd):
    capfd.readouterr()
    with open_step(step_files["extruded"], AXES) as session:
        session.solids()
        session.cut(0, (0.0, 0.0, 0.0), (0.0, 1.0, 0.0), upper=UP)
        session.distance_m(0, (0.0, 0.0, 0.0))
        session.surface_points(0, 0.02)
    out, err = capfd.readouterr()
    assert out == "" and err == ""


def test_naca_fixture_is_the_naca_loop():
    # the 201-point loop of the fixture is the NACA 0012 of hs.Airfoil
    points = section_points((0.0, 0.0, 0.0), 1.0, 0.0)
    assert points.shape == (201, 3)
    assert points[0] == pytest.approx(points[-1])
    assert NACA.thickness_ratio == pytest.approx(0.12, abs=1e-3)


# Moved from tests/cad/test_binding.py (the binding was deleted in stage 3, Task 9).


def test_section_of_a_loop_is_the_cut(step_files):
    with open_step(step_files["twisted"], AXES) as session:
        cut = session.cut(0, (0.0, 0.1, 0.0), (0.0, 1.0, 0.0), upper=(0.0, 0.0, -1.0))
        loop = session.section_loop(0, (0.0, 0.1, 0.0), (0.0, 1.0, 0.0))
        # a loop across the span has no chord line along x, but it is a loop
        across = session.section_loop(0, (-0.05, 0.0, 0.0), (1.0, 0.0, 0.0))
    again = section_of(loop, upper=(0.0, 0.0, -1.0))
    assert np.array_equal(again.loop_m, cut.loop_m) and again.twist_rad == cut.twist_rad
    assert len(loop.loop_m) > 10 * len(cut.loop_m) and not loop.loop_m.flags.writeable
    assert set(loop.joints) <= set(range(len(loop.loop_m)))
    assert np.ptp(across.loop_m[:, 1]) > 0.1


def test_hs_cad_solids(step_files, capsys):
    path = str(step_files["pair"])
    code = main(["cad", "solids", path, "--unit", "mm", "--axes", "+x,-y,-z",
                 "--at-m", "0,0.2,0", "--json"])
    out = json.loads(capsys.readouterr().out)
    assert code == 0 and out["unit"] == "mm" and len(out["solids"]) == 2
    front = out["solids"][0]
    assert front["index"] == 0 and front["faces"] > 0 and front["volume_m3"] > 0.0
    # the tips lean 20 degrees: their thickness reaches past y = +-0.3 by about 4 mm
    assert front["extent_m"][:2] == pytest.approx((V_CHORD, 2 * V_HALF), abs=0.01)
    assert front["extent_m"][2] > V_HALF * math.tan(DIHEDRAL)
    assert front["bbox_min_m"][1] == pytest.approx(-V_HALF, abs=0.01)
    # a value that starts with "-" after its option, as a separate argument
    code = main(["cad", "solids", path, "--unit", "mm", "--axes", "-x,-y,+z", "--at-m",
                 "-0.01,0.2,0", "--json"])
    turned = json.loads(capsys.readouterr().out)
    assert code == 0 and turned["axes"] == ["-x", "-y", "+z"]
    assert turned["at_m"] == [-0.01, 0.2, 0.0]
    # the default placement: CAD axes are body axes, at 0
    code = main(["cad", "solids", path, "--unit", "mm"])
    text = capsys.readouterr().out
    assert code == 0 and "volume" in text and len(text.strip().splitlines()) == 3
    # wrong unit, no file, a reflection, a bad axes text: exit 2, one line, no traceback
    for args in (["--unit", "m"], ["--unit", "mm", "--axes", "+x,+y,-z"],
                 ["--unit", "mm", "--axes", "x,y"], ["--unit", "mm", "--at-m", "0,1"],
                 ["--unit", "cm"]):
        assert main(["cad", "solids", path, *args]) == 2
        captured = capsys.readouterr()
        assert captured.out == "" and len(captured.err.strip().splitlines()) == 1
        assert "Traceback" not in captured.err
    assert main(["cad", "solids", path + ".none", "--unit", "mm"]) == 2
    assert "no file" in capsys.readouterr().err
