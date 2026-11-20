# tests/mesh/test_loft.py
import numpy as np
import pytest

import hydrosandbox as hs
from hydrosandbox.errors import InvalidDefinition
from hydrosandbox.mesh.lattice import lattice
from hydrosandbox.mesh.loft import loft

P = hs.reference_boat().parts

def test_strut_loft_is_closed_and_has_the_section_volume():
    L = loft(P.front_strut, around=80)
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


@pytest.mark.parametrize("part", [P.front_foil, P.front_strut, P.elevator, P.rudder, POD], ids=lambda p: p.name)
def test_faces_are_oriented_one_way_and_the_volume_is_positive(part):
    L = loft(part)
    edges = directed_edges(L)
    assert len(edges) == len(set(edges))                       # each directed edge once: one orientation
    assert {(b, a) for a, b in edges} == set(edges)            # closed: each edge also in the other direction
    assert L.volume_m3() > 0.0


def test_a_foil_listed_from_starboard_to_port_keeps_a_positive_volume():
    flipped = hs.Foil("f", sections=P.front_foil.sections[::-1])
    assert np.isclose(loft(flipped).volume_m3(), loft(P.front_foil).volume_m3(), rtol=1e-9)


def test_reversed_faces_give_a_negative_volume_that_is_not_flipped():
    L = loft(P.front_strut)
    back = type(L)(L.part, L.points, L.quads[:, ::-1], L.tris[:, ::-1], L.pairs)
    assert np.isclose(back.volume_m3(), -L.volume_m3())


def test_loops_are_at_the_given_stations_and_follow_the_section():
    lat = lattice(P.front_foil, hs.PartPlan(chordwise=4))
    L = loft(P.front_foil, around=40, eta=lat.eta)
    loops = L.points.reshape(lat.eta.size, 40, 3)
    assert np.allclose(loops[:, 0], lat.nodes[:, -1], atol=1e-9)     # TE point of each loop on the TE of the lattice
    assert np.allclose(loft(P.front_foil).points.reshape(-1, 40, 3)[:, 0, 1], [-0.4, 0.0, 0.4])
    root = loops[int(np.argmin(np.abs(lat.eta - 0.5)))]
    upper, lower = root[19::-1], root[20:]                            # from the LE: the same x on the two surfaces
    assert np.allclose(upper[:, 0], lower[:, 0]) and (upper[1:-1, 2] < lower[1:-1, 2]).all()   # upper side up (-z)
    thickness = 0.14 * P.front_foil.sections[1].airfoil.thickness_ratio
    assert np.isclose(np.max(lower[:, 2] - upper[:, 2]), thickness, rtol=0.02)   # the 4412 at the root, 0.14 m chord


def test_min_thickness_is_measured_from_x_over_c_005_to_09():
    L = loft(P.front_strut, around=80)
    af = P.front_strut.sections[0].airfoil
    x = np.linspace(0.05, 0.9, 200)
    assert np.isclose(L.min_thickness_m(), 0.10 * af.thickness(0.9), rtol=0.05)
    assert L.min_thickness_m() >= 0.10 * af.thickness(x).min() * 0.95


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
            loft(P.front_strut, around=around)
    for eta in ((0.0, 0.5), (0.0, 0.6, 0.4, 1.0), (0.1, 1.0)):
        with pytest.raises(InvalidDefinition, match="eta.*test_loft.py"):
            loft(P.front_strut, eta=eta)
    with pytest.raises(InvalidDefinition, match="a pod takes no eta.*test_loft.py"):
        loft(POD, eta=(0.0, 1.0))
    with pytest.raises(TypeError, match="Foil, a Strut or a Pod"):
        loft(P.motor)  # pyright: ignore[reportArgumentType]


def test_loft_arrays_are_read_only():
    L = loft(POD)
    for array in (L.points, L.quads, L.tris, L.pairs):
        with pytest.raises(ValueError):
            array[0] = 0
