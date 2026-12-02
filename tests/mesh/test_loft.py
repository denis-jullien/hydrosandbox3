# tests/mesh/test_loft.py
import numpy as np
import pytest
from helpers import BODY_PART, SERVO

import hydrosandbox as hs
from hydrosandbox.errors import InvalidDefinition
from hydrosandbox.mesh.lattice import lattice
from hydrosandbox.mesh.loft import loft

P = hs.reference_boat()

def test_strut_loft_is_closed_and_has_the_section_volume():
    L = loft(P.part("front_strut", hs.Strut), around=80)
    area = 0.6851 * 0.12 * 0.10 ** 2            # NACA 4-digit section area, 0.685 t c^2 (closed TE: a little less)
    assert 0.9 * area * 0.45 < L.volume_m3() < 1.02 * area * 0.45
    assert abs(L.min_thickness_m()) < 0.012 and L.min_thickness_m() > 0.0
    edges = {}
    for face in list(L.quads) + list(L.tris):
        for a, b in zip(face, np.roll(face, -1)):
            if a != b:
                edges[(min(a, b), max(a, b))] = edges.get((min(a, b), max(a, b)), 0) + 1
    assert set(edges.values()) == {2}           # watertight: each edge is shared by two faces

def test_pod_loft_volume():
    pod = hs.Pod("pod", nose_m=(0.1, 0.0, 0.45), stations=((0.0, 0.0), (0.05, 0.02), (0.30, 0.02), (0.35, 0.0)))
    exact = np.pi * 0.02 ** 2 * (0.25 + 2 * 0.05 / 3)
    assert abs(loft(pod, around=64).volume_m3() - exact) / exact < 0.01


# Tests added after the brief: the behaviours that the brief mandates and its tests do not cover.

POD = hs.Pod("pod", nose_m=(0.1, 0.0, 0.45), stations=((0.0, 0.0), (0.05, 0.02), (0.30, 0.02), (0.35, 0.0)))


def directed_edges(L):
    edges = []
    for face in list(L.quads) + list(L.tris):
        edges += [(int(a), int(b)) for a, b in zip(face, np.roll(face, -1)) if a != b]
    return edges


@pytest.mark.parametrize("part", [P.part("front_foil", hs.Foil), P.part("front_strut", hs.Strut), P.part("elevator", hs.Foil), P.part("rudder", hs.Strut), POD], ids=lambda p: p.name)
def test_faces_are_oriented_one_way_and_the_volume_is_positive(part):
    L = loft(part)
    edges = directed_edges(L)
    assert len(edges) == len(set(edges))                       # each directed edge once: one orientation
    assert {(b, a) for a, b in edges} == set(edges)            # closed: each edge also in the other direction
    assert L.volume_m3() > 0.0


def test_a_foil_listed_from_starboard_to_port_keeps_a_positive_volume():
    flipped = hs.Foil("f", sections=P.part("front_foil", hs.Foil).sections[::-1])
    assert np.isclose(loft(flipped).volume_m3(), loft(P.part("front_foil", hs.Foil)).volume_m3(), rtol=1e-9)


def test_reversed_faces_give_a_negative_volume_that_is_not_flipped():
    L = loft(P.part("front_strut", hs.Strut))
    back = type(L)(L.part, L.points, L.quads[:, ::-1], L.tris[:, ::-1], L.pairs, L.loops)
    assert np.isclose(back.volume_m3(), -L.volume_m3())


def test_loops_are_at_the_given_stations_and_follow_the_section():
    lat = lattice(P.part("front_foil", hs.Foil), hs.PartMesh(chordwise=4, tip_inset=0.0))
    L = loft(P.part("front_foil", hs.Foil), around=40, eta=lat.eta)
    loops = L.points.reshape(lat.eta.size, 40, 3)
    assert np.allclose(loops[:, 0], lat.nodes[:, -1], atol=1e-9)     # TE point of each loop on the TE of the lattice
    assert np.allclose(loft(P.part("front_foil", hs.Foil)).points.reshape(-1, 40, 3)[:, 0, 1], [-0.4, 0.0, 0.4])
    root = loops[int(np.argmin(np.abs(lat.eta - 0.5)))]
    upper, lower = root[20:0:-1], root[20:40]                         # k = 0 .. 19 from the LE: the same x on the two surfaces
    assert np.allclose(upper[:, 0], lower[:, 0]) and (upper[1:-1, 2] < lower[1:-1, 2]).all()   # upper side up (-z)
    thickness = 0.14 * P.part("front_foil", hs.Foil).sections[1].airfoil.thickness_ratio
    assert np.isclose(np.max(lower[:, 2] - upper[:, 2]), thickness, rtol=0.02)   # the 4412 at the root, 0.14 m chord


def test_min_thickness_is_measured_from_x_over_c_005_to_09():
    L = loft(P.part("front_strut", hs.Strut), around=80)
    af = P.part("front_strut", hs.Strut).sections[0].airfoil
    x = 0.5 * (1.0 - np.cos(np.pi * np.arange(41) / 40))              # the 41 x stations of the loft
    inside = x[(x >= 0.05) & (x <= 0.9)]
    assert inside.max() < 0.9 < x[(x > 0.9)].min()
    assert np.isclose(L.min_thickness_m(), 0.10 * af.thickness(inside).min(), rtol=1e-9)
    assert len(L.pairs) == 2 * inside.size                             # 2 stations, the upper and the lower point of each x


def test_pod_ends_with_a_radius_are_closed_by_flat_fans():
    can = hs.Pod("can", nose_m=(0.0, 0.0, 0.0), stations=((0.0, 0.02), (0.30, 0.02)))
    L = loft(can, around=64)
    exact = np.pi * 0.02 ** 2 * 0.30 * np.sinc(1.0 / 32)            # area of a 64-gon over the circle area
    assert np.isclose(L.volume_m3(), exact, rtol=1e-9) and len(L.tris) == 128
    assert np.isclose(L.min_thickness_m(), 0.04) and np.isclose(loft(POD).min_thickness_m(), 0.04)
    assert np.allclose(L.points[:, 0].min(), -0.30)                 # the axis goes from the nose along -x


def test_bad_arguments_are_refused_with_the_site():
    for around in (7, 6, 41, True):
        with pytest.raises(InvalidDefinition, match="around.*test_loft.py"):
            loft(P.part("front_strut", hs.Strut), around=around)
    for eta in ((0.0, 0.5), (0.0, 0.6, 0.4, 1.0), (0.1, 1.0)):
        with pytest.raises(InvalidDefinition, match="eta.*test_loft.py"):
            loft(P.part("front_strut", hs.Strut), eta=eta)
    with pytest.raises(InvalidDefinition, match="a pod takes no eta.*test_loft.py"):
        loft(POD, eta=(0.0, 1.0))
    with pytest.raises(TypeError, match="Foil, a Strut or a Pod"):
        loft(P.part("motor", hs.Shaft))  # pyright: ignore[reportArgumentType]


def test_loft_arrays_are_read_only():
    L = loft(POD)
    for array in (L.points, L.quads, L.tris, L.pairs):
        with pytest.raises(ValueError):
            array[0] = 0


# Added after the first report: each surface point one time, no face of zero area.

def open_te_airfoil():
    x = 0.5 * (1.0 - np.cos(np.linspace(0.0, np.pi, 61)))
    y = 0.6 * (0.2969 * np.sqrt(x) - 0.1260 * x - 0.3516 * x**2 + 0.2843 * x**3 - 0.1015 * x**4)
    loop = np.concatenate([np.stack([x[::-1], y[::-1]], 1), np.stack([x[1:], -y[1:]], 1)])
    return hs.Airfoil.from_points("open 0012", loop)                   # TE thickness 0.25 % of the chord


OPEN = open_te_airfoil()
CLOSED = hs.Airfoil.naca4("0012")


def sections(*airfoils):
    return tuple(hs.Section((0.0, y, 0.45), 0.10, af) for y, af in zip((-0.4, 0.0, 0.4), airfoils))


LOFTS = {
    "front_foil": lambda: loft(P.part("front_foil", hs.Foil)),
    "front_strut": lambda: loft(P.part("front_strut", hs.Strut), around=80),
    "elevator": lambda: loft(P.part("elevator", hs.Foil)),
    "rudder": lambda: loft(P.part("rudder", hs.Strut)),
    "pod": lambda: loft(POD),
    "open_te": lambda: loft(hs.Foil("f", sections=sections(OPEN, OPEN))),
    "open_and_closed_te": lambda: loft(hs.Foil("f", sections=sections(OPEN, CLOSED, OPEN))),
}


def face_triangles(L):
    q = L.quads
    return np.concatenate((L.tris, q[:, [0, 1, 2]], q[:, [0, 2, 3]]))


@pytest.mark.parametrize("name", list(LOFTS))
def test_each_point_is_held_one_time_and_no_face_has_zero_area(name):
    L = LOFTS[name]()
    gaps = np.linalg.norm(L.points[:, None] - L.points[None], axis=-1)
    np.fill_diagonal(gaps, np.inf)
    assert gaps.min() > 1e-9                                           # no two points at one position
    t = face_triangles(L)
    a, b, c = L.points[t[:, 0]], L.points[t[:, 1]], L.points[t[:, 2]]
    assert (0.5 * np.linalg.norm(np.cross(b - a, c - a), axis=1) > 1e-12).all()
    for face in list(L.quads) + list(L.tris):
        assert len(set(face.tolist())) == len(face)                    # no repeated index in a face
    edges = directed_edges(L)
    assert len(edges) == len(set(edges)) and {(b, a) for a, b in edges} == set(edges)
    assert L.volume_m3() > 0.0


def test_a_loop_has_around_points_with_a_closed_te_and_one_more_with_an_open_te():
    closed = loft(hs.Foil("f", sections=sections(CLOSED, CLOSED)), around=40)
    opened = loft(hs.Foil("f", sections=sections(OPEN, OPEN)), around=40)
    assert closed.points.shape[0] == 2 * 40 and opened.points.shape[0] == 2 * 41
    assert len(closed.tris) == 4 and len(opened.tris) == 2             # tip faces next to a shared point
    te = opened.points.reshape(2, 41, 3)[:, [0, 40]]                   # the two TE points of each loop
    assert np.allclose(np.abs(te[:, 0, 2] - te[:, 1, 2]), 0.10 * OPEN.thickness(1.0))


def test_open_te_volume_is_the_section_area_times_the_span():
    L = loft(hs.Foil("f", sections=sections(OPEN, OPEN)), around=160)
    x = np.linspace(0.0, 1.0, 20001)
    area = 0.10 ** 2 * np.sum(0.5 * (OPEN.thickness(x)[1:] + OPEN.thickness(x)[:-1]) * np.diff(x))
    assert np.isclose(L.volume_m3(), area * 0.4, rtol=2e-3)                 # two sections: y = -0.4 and 0.0


# Added in the fix wave: a face that folds on itself raises (deferred line 45).

def test_a_face_with_a_repeat_at_corners_that_are_not_adjacent_raises():
    import numpy as np

    from hydrosandbox.errors import InvalidGeometry
    from hydrosandbox.mesh.loft import _without_repeats
    quads, tris = _without_repeats("foil 'f'", np.array([[0, 1, 2, 3], [4, 5, 5, 6], [7, 7, 8, 8]]))
    assert quads.tolist() == [[0, 1, 2, 3]] and tris.tolist() == [[4, 5, 6]]
    with pytest.raises(InvalidGeometry, match=r"foil 'f': the loft face \[0, 1, 0, 2\] repeats a point"):
        _without_repeats("foil 'f'", np.array([[0, 1, 0, 2]]))


# Added in plan 1b task 1: between an open and a closed trailing edge the ruled loft is open.

def test_a_loop_between_an_open_and_a_closed_trailing_edge_is_open():
    eta = [0.0, 0.1, 0.4, 0.5, 0.6, 1.0]
    L = loft(hs.Foil("f", sections=sections(OPEN, CLOSED, OPEN)), around=40, eta=eta)
    assert L.points.shape[0] == 5 * 41 + 40                              # only the loop at eta 0.5 is closed
    te = L.points[2 * 41:3 * 41][[0, 40]]                                # eta 0.4: t = 0.8 from the open section
    assert np.isclose(abs(te[0, 2] - te[1, 2]), 0.2 * 0.10 * OPEN.thickness(1.0), rtol=1e-9)
    edges = directed_edges(L)
    assert len(edges) == len(set(edges)) and {(b, a) for a, b in edges} == set(edges)
    assert L.volume_m3() > 0.0


# Added in plan 1b, task 2: an eta given to loft holds each station where the part bends.

def test_an_eta_that_leaves_out_a_bend_station_is_refused():
    af = hs.Airfoil.naca4("0012")
    vee = hs.Foil("vee", sections=(hs.Section((0.0, -0.4, 0.30), 0.10, af), hs.Section((0.0, 0.0, 0.45), 0.10, af),
                                   hs.Section((0.0, 0.4, 0.30), 0.10, af)))
    with pytest.raises(InvalidDefinition, match=r"foil 'vee': eta must hold the station of each section where the part bends, and it leaves out 0\.5 \(section 1\).*test_loft.py") as caught:
        loft(vee, eta=(0.0, 0.25, 0.75, 1.0))
    assert caught.value.data["missing"] == [0.5]
    assert loft(vee, eta=(0.0, 0.25, 0.5, 0.75, 1.0)).points.shape[0] == 5 * 40
    flat = hs.Foil("flat", sections=(hs.Section((0.0, -0.4, 0.45), 0.10, af), hs.Section((0.0, 0.0, 0.45), 0.10, af),
                                     hs.Section((0.0, 0.4, 0.45), 0.10, af)))
    assert loft(flat, eta=(0.0, 0.3, 1.0)).points.shape[0] == 3 * 40     # a straight station needs no loop


def test_the_loft_of_a_mesh_keeps_the_tips_when_the_lattice_has_a_tip_inset():
    v = hs.reference_boat()
    plan = hs.Solve(dt_s=0.005, reference_speed_ms=6.0, speed_range_ms=(4.0, 10.0))
    made = hs.mesh_unchecked(v, plan)
    for part in v.lifting_parts():
        lat = made.of(part)
        # The free tip width is at the free ends only: a strut foot is a junction end (design 19.17).
        first, last = int(lat.eta[0] > 0.0), int(lat.eta[-1] < 1.0)
        assert (first, last) == ((1, 1) if isinstance(part, hs.Foil) else (1, 0)), part.name
        loops = made.loft_of(part).points.reshape(lat.eta.size + first + last, 40, 3)   # closed trailing edges
        sections = loft(part, around=40).points.reshape(-1, 40, 3)          # a loop at each section
        # The end loops are the loops of the first and the last section, leading-edge point (upper
        # k = 0, the smallest x of the airfoil) included.
        assert np.allclose(loops[[0, -1]], sections[[0, -1]], rtol=0.0, atol=1e-12), part.name
        inner = loops[first:first + lat.eta.size, 0]                          # the loops at the lattice stations
        # The loft keeps the definition: the snap of design 19.23 (rule F) moves the lattice only.
        defined = part.shape.mean_surface(lat.eta, lat.x_over_c)[0]
        assert np.allclose(inner, defined[:, -1], atol=1e-9)


def test_a_tip_inset_below_the_same_eta_limit_moves_the_end_stations_onto_the_tips():
    v = hs.reference_boat()
    part = v.part("front_foil", hs.Foil)
    plan = hs.Solve(dt_s=0.005, reference_speed_ms=6.0, speed_range_ms=(4.0, 10.0))
    made = hs.mesh_unchecked(v, plan.with_part(part.name, tip_inset=1e-12))
    lat = made.of(part)
    assert 0.0 < lat.eta[0] < 1e-9 and 0.0 < 1.0 - lat.eta[-1] < 1e-9
    loops = made.loft_of(part).points.reshape(-1, 40, 3)
    assert loops.shape[0] == lat.eta.size                                 # no band of zero width
    assert np.all(np.linalg.norm(np.diff(loops[:, 0], axis=0), axis=-1) > 1e-3)
    sections = loft(part, around=40).points.reshape(-1, 40, 3)
    assert np.allclose(loops[[0, -1]], sections[[0, -1]], rtol=0.0, atol=1e-12)


# Design 19.13, items 1 and 5: the sections of a bent part are not ring edges (strips go across
# the bends), and the loft of the mesh keeps each section station, the lattice stations and the
# two tips.

def test_a_bent_part_meshes_with_strips_across_its_bends_and_its_loft_has_each_section_station():
    af = hs.Airfoil.naca4("0012")
    y = np.linspace(-0.4, 0.4, 9)
    bent = hs.Foil("bent", sections=tuple(hs.Section((0.0, float(a), 0.45 + 0.3 * float(a) ** 2), 0.12, af)
                                          for a in y))           # 2 to 8 degrees at each inner station
    v = hs.Craft("bent", [bent, SERVO], body=BODY_PART)
    made = hs.mesh(v, hs.Solve(dt_s=0.005, reference_speed_ms=6.0, speed_range_ms=(4.0, 10.0)))
    lat = made.of(bent)
    stations = bent.shape.stations
    inner = stations[1:-1]
    crossed = [k for k, value in enumerate(inner) if np.any((lat.eta[:-1] < value - 1e-9) & (lat.eta[1:] > value + 1e-9))]
    assert len(crossed) >= len(inner) - 1                       # 16 strips: only the middle station is a ring edge
    eta = np.sort(np.concatenate((stations, lat.eta)))
    union = eta[np.concatenate(([True], np.diff(eta) > 1e-9))]   # the section stations, the lattice stations, the tips
    loops = made.loft_of(bent).points.reshape(-1, 40, 3)
    assert loops.shape[0] == union.size
    sections = loft(bent, around=40).points.reshape(-1, 40, 3)   # a loop at each section
    for k in range(len(bent.sections)):
        assert np.min(np.linalg.norm(loops[:, 0] - sections[k, 0], axis=-1)) < 1e-12, k


def test_the_centroid_of_a_loft_is_inside_its_points_and_is_the_pod_axis_mean():
    # A pod is a body of revolution about its axis: the centroid lies on the axis (y = 0, z = 0.45).
    L = loft(POD, around=64)
    c = L.centroid_m()
    assert c.shape == (3,)
    assert abs(c[1]) < 1e-12 and abs(c[2] - 0.45) < 1e-12
    assert L.points[:, 0].min() < c[0] < L.points[:, 0].max()


def test_the_loops_of_a_loft_follow_each_other_from_point_0():
    from hydrosandbox.mesh.loft import Loft
    points = np.zeros((10, 3))
    none2, none3, none4 = (np.zeros((0, n), dtype=np.int64) for n in (2, 3, 4))
    Loft("ok", points, none4, none3, none2, np.array([0, 4, 10]))
    Loft("pod ends", points, none4, none3, none2, np.array([0, 4, 8]))   # 2 points after the rings
    for bad in ([], [1, 10], [0, 5, 5, 10], [0, 6, 4, 10], [0, 11]):
        with pytest.raises(InvalidDefinition, match="loops"):
            Loft("bad", points, none4, none3, none2, np.array(bad, dtype=np.int64))
