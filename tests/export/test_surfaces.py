# tests/export/test_surfaces.py
"""The moving surfaces and the cell of each loft face (`hs.export.moving_faces`,
`surface_motion`, `face_cells`; live desk design 6.2), on the MiniPOC and the SiFly craft
files."""

from pathlib import Path

import numpy as np
import pytest

import hydrosandbox as hs
from hydrosandbox.errors import LooksLikeDegrees, UnknownKeys
from hydrosandbox.export.scene import pose, scene
from hydrosandbox.export.surfaces import (
    FaceCells,
    MovingFaces,
    face_cells,
    moving_faces,
    surface_motion,
)

ROOT = Path(__file__).resolve().parents[2]


def _scene(path: Path) -> hs.export.Scene:
    """The scene of a craft file, with the mesh of its solve. The drag tables are not read by
    the mesh; they are set to None so that no store is necessary (as `_plain` of
    `tests/vessels/test_sifly_file.py`)."""
    loaded = hs.load(path, params={})
    assert loaded.solve is not None
    return scene(loaded.craft, hs.mesh(loaded.craft, loaded.solve.with_(tables=None)))


@pytest.fixture(scope="module")
def minipoc():
    return _scene(ROOT / "vessels" / "minipoc" / "minipoc.py")


@pytest.fixture(scope="module")
def sifly():
    return _scene(ROOT / "vessels" / "sifly" / "sifly.py")


def _part(s, name):
    return next(part for part in s.parts if part.name == name)


def _ends(part):
    tris = {i for r in part.end_faces for i in r}
    quads = {i for r in part.end_quads for i in r}
    return tris, quads


def test_the_keys_are_those_of_pose(minipoc, sifly):
    for s, keys in ((minipoc, ["front_foil.flaps[0]", "front_foil.flaps[1]"]),
                    (sifly, ["elevator.flaps[0]", "elevator.flaps[1]"])):
        faces = moving_faces(s)
        assert list(faces) == keys == list(pose(s, {}).flaps)
        assert list(surface_motion(s, {})) == keys
        for key, item in faces.items():
            assert isinstance(item, MovingFaces) and item.key == key
            part, k = item.part, int(key.split("[")[1].rstrip("]"))
            flap = _part(s, part).flaps[k]
            assert item.signal == flap.signal
            np.testing.assert_array_equal(item.hinge_a, flap.hinge_a)
            np.testing.assert_array_equal(item.hinge_b, flap.hinge_b)
            assert not item.tris.flags.writeable and not item.quads.flags.writeable


def test_the_membership_line_is_the_turn_line(minipoc, sifly):
    # The faces are found on hinge_a to hinge_b; the turn is about Layout.hinge_point and
    # Layout.hinge_axis. For these crafts the two lines are one line.
    for s in (minipoc, sifly):
        lay = s.layout
        for item in moving_faces(s).values():
            number = [str(signal) for signal in lay.flap_signals].index(item.signal)
            np.testing.assert_allclose(lay.hinge_point[number], item.hinge_a, atol=1e-12)
            line = item.hinge_b - item.hinge_a
            np.testing.assert_allclose(np.cross(lay.hinge_axis[number], line / np.linalg.norm(line)),
                                       0.0, atol=1e-12)


def test_surface_motion_turns_the_trailing_edge_as_pose_does(minipoc, sifly):
    for s in (minipoc, sifly):
        for key, item in moving_faces(s).items():
            angles = {item.signal: 0.2}
            rotation, position = surface_motion(s, angles)[key]
            assert rotation.shape == (3, 3) and position.shape == (3,)
            part, k = item.part, int(key.split("[")[1].rstrip("]"))
            edge = _part(s, part).flaps[k].trailing_edge
            np.testing.assert_allclose(edge @ rotation.T + position,
                                       pose(s, angles).flaps[key].trailing_edge, rtol=0, atol=1e-12)
            # The hinge line does not move.
            np.testing.assert_allclose(rotation @ item.hinge_a + position, item.hinge_a, atol=1e-12)
            np.testing.assert_allclose(rotation @ item.hinge_b + position, item.hinge_b, atol=1e-12)


def test_surface_motion_is_identity_at_zero(minipoc, sifly):
    for s in (minipoc, sifly):
        for rotation, position in surface_motion(s, {}).values():
            np.testing.assert_allclose(rotation, np.eye(3), rtol=0, atol=1e-15)
            np.testing.assert_allclose(position, 0.0, rtol=0, atol=1e-15)


def test_surface_motion_follows_the_rules_of_pose(minipoc):
    with pytest.raises(UnknownKeys):
        surface_motion(minipoc, {"flap_prot.angle": 0.1})
    with pytest.raises(LooksLikeDegrees):
        surface_motion(minipoc, {"flap_port.angle": 10.0})


def test_moving_faces_of_the_minipoc_flaps_are_aft_of_the_hinge(minipoc):
    part = _part(minipoc, "front_foil")
    end_tris, end_quads = _ends(part)
    cells = face_cells(minipoc)["front_foil"]
    width = float(minipoc.layout.strip_width_m[minipoc.layout.strip_part
                                               == minipoc.layout.part_names.index("front_foil")].max())
    taken_tris: set[int] = set()
    taken_quads: set[int] = set()
    for item in moving_faces(minipoc).values():
        assert item.part == "front_foil" and item.tris.size + item.quads.size > 0
        line = item.hinge_b - item.hinge_a
        unit = line / np.linalg.norm(line)
        for faces, index in ((part.loft_tris, item.tris), (part.loft_quads, item.quads)):
            if index.size == 0:                                     # the MiniPOC tris are its two end faces
                continue
            vertices = part.loft_points[faces[index]].reshape(-1, 3)
            along = (vertices - item.hinge_a) @ unit
            assert along.min() >= -width and along.max() <= np.linalg.norm(line) + width
        assert not set(item.tris.tolist()) & end_tris
        assert not set(item.quads.tolist()) & end_quads
        # Aft of the hinge: the face centroid is behind the hinge line along the chord
        # direction of its strip (here +x forward, so a smaller x).
        centroids = part.loft_points[part.loft_quads[item.quads]].mean(axis=1)
        assert np.all(centroids[:, 0] < item.hinge_a[0])
        assert np.all(cells.quad_strip[item.quads] >= 0)
        assert not set(item.tris.tolist()) & taken_tris and not set(item.quads.tolist()) & taken_quads
        taken_tris |= set(item.tris.tolist())
        taken_quads |= set(item.quads.tolist())
    # Some faces stay fixed: those ahead of the hinge, the ends and the tip insets.
    assert len(taken_quads) < len(part.loft_quads)


def test_moving_faces_of_the_sifly_elevator_panels_cover_their_strips(sifly):
    part = _part(sifly, "elevator")
    lay = sifly.layout
    faces = moving_faces(sifly)
    first, last = faces["elevator.flaps[0]"], faces["elevator.flaps[1]"]
    assert not set(first.tris.tolist()) & set(last.tris.tolist())
    assert not set(first.quads.tolist()) & set(last.quads.tolist())
    # The end faces at the two tips turn with their panel.
    assert set(part.end_faces[0]) <= set(first.tris.tolist())
    assert set(part.end_quads[0]) <= set(first.quads.tolist())
    assert set(part.end_faces[1]) <= set(last.tris.tolist())
    assert set(part.end_quads[1]) <= set(last.quads.tolist())
    # Each face of a strip of a panel turns; each other face stays fixed. The moving and the
    # fixed faces together are all the faces.
    cells = face_cells(sifly)["elevator"]
    for item in (first, last):
        number = [str(signal) for signal in lay.flap_signals].index(item.signal)
        strips = set(np.unique(lay.ring_strip[lay.ring_flap == number]).tolist())
        on_strips = np.flatnonzero(np.isin(cells.quad_strip, list(strips)))
        assert set(on_strips.tolist()) == set(item.quads.tolist())
    moving = set(first.quads.tolist()) | set(last.quads.tolist())
    fixed = set(range(len(part.loft_quads))) - moving
    assert moving | fixed == set(range(len(part.loft_quads))) and fixed


def test_face_cells_strip_of_each_ring_centre_face(minipoc):
    lay = minipoc.layout
    cells = face_cells(minipoc)
    for part in minipoc.parts:
        if part.kind == "pod":
            continue
        index = lay.part_names.index(part.name)
        cell = cells[part.name]
        assert isinstance(cell, FaceCells)
        assert cell.quad_ring.shape == cell.quad_strip.shape == (len(part.loft_quads),)
        assert cell.tri_ring.shape == cell.tri_strip.shape == (len(part.loft_tris),)
        _, end_quads = _ends(part)
        inside = np.array([q not in end_quads for q in range(len(part.loft_quads))])
        centroids = part.loft_points[part.loft_quads].mean(axis=1)
        for ring in np.flatnonzero(lay.ring_part == index):
            centre = lay.corners[ring].mean(axis=0)
            distance = np.where(inside, np.linalg.norm(centroids - centre, axis=1), np.inf)
            nearest = int(np.argmin(distance))
            assert cell.quad_ring[nearest] == ring, (part.name, ring)
            assert cell.quad_strip[nearest] == lay.ring_strip[ring]
        rings = cell.quad_ring[inside]
        assert np.all(lay.ring_part[rings] == index)
        np.testing.assert_array_equal(cell.quad_strip[inside], lay.ring_strip[rings])


def test_face_cells_end_faces_have_no_ring(minipoc, sifly):
    for s in (minipoc, sifly):
        lay = s.layout
        for part in s.parts:
            if part.kind == "pod":
                continue
            cell = face_cells(s)[part.name]
            strips = set(np.flatnonzero(lay.strip_part == lay.part_names.index(part.name)).tolist())
            for ends, ring, strip in ((part.end_faces, cell.tri_ring, cell.tri_strip),
                                      (part.end_quads, cell.quad_ring, cell.quad_strip)):
                for r in ends:
                    for face in r:
                        assert ring[face] == -1 and int(strip[face]) in strips
            # The first end gets the first strip of the part, the last end the last strip.
            assert cell.quad_strip[part.end_quads[0][0]] == min(strips)
            assert cell.quad_strip[part.end_quads[1][0]] == max(strips)


def test_face_cells_of_a_pod_are_minus_one(minipoc, sifly):
    for s in (minipoc, sifly):
        pods = [part for part in s.parts if part.kind == "pod"]
        assert pods
        for part in pods:
            cell = face_cells(s)[part.name]
            for values, faces in ((cell.tri_strip, part.loft_tris), (cell.tri_ring, part.loft_tris),
                                  (cell.quad_strip, part.loft_quads), (cell.quad_ring, part.loft_quads)):
                assert values.shape == (len(faces),) and np.all(values == -1)
                assert not values.flags.writeable
