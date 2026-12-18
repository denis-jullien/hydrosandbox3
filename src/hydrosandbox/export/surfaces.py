"""The moving surfaces of a craft and the cell of each loft face, for display (live desk design
6.2).

A flap and a moving panel turn in `pose` on the lattice only (the rings and the trailing edge);
the drawn loft does not turn. This module gives the faces of the loft that turn with each flap
and each moving panel, the turn itself, and the strip and the ring of each loft face. It is
geometry only: no load and no result of the simulator changes.

- `moving_faces(scene)`: for each flap and each moving panel, the faces of the loft of its part
  that turn with it (`MovingFaces`).
- `surface_motion(scene, angles)`: the turn of each flap and each moving panel, the same turn
  that `pose` applies to the rings (one function of `hydrosandbox.export.scene` does both).
- `face_cells(scene)`: the strip and the ring of the layout of each loft face (`FaceCells`).

The keys of `moving_faces` and `surface_motion` are the keys of `Poses.flaps`:
`"<part>.flaps[<k>]"`, with `k` the index in `PartScene.flaps` (the flaps of the foil, then its
moving panels). All points are in body axes (+x forward, +y starboard, +z down) at zero joint
angles, in the frame of the part. The records are frozen; their arrays are read-only and the
mappings are read-only.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from types import MappingProxyType
from typing import Any

import numpy as np
from numpy.typing import NDArray

from hydrosandbox._site import caller_site
from hydrosandbox.export.scene import PartScene, Scene, flap_turn, thing_angles
from hydrosandbox.solver.layout import Layout

__all__ = ["FaceCells", "MovingFaces", "face_cells", "moving_faces", "surface_motion"]


def _read_only(values: object, dtype: type = np.int64) -> NDArray[Any]:
    array = np.array(values, dtype=dtype)
    array.setflags(write=False)
    return array


@dataclass(frozen=True, eq=False)
class MovingFaces:
    """The faces of the loft of a part that turn with one flap or one moving panel.

    - `key`: `"<part>.flaps[<k>]"`, the key of `Poses.flaps`. `part`: the name of the part.
      `signal`: the name of the angle signal of the flap or the panel (`FlapScene.signal`).
    - `tris` (t,), `quads` (q,): indices in `PartScene.loft_tris` and `PartScene.loft_quads` of
      the part `part`, in increasing order.
    - `hinge_a`, `hinge_b` (3,): the two ends of the hinge line (`FlapScene.hinge_a`,
      `hinge_b`); for a moving panel, the two ends of its pivot line.

    After a motion, with `rotation, position = surface_motion(scene, angles)[key]`, the points of
    these faces move to `points @ rotation.T + position`, and then with the frame of the part as
    the other points of the part.
    """

    key: str
    part: str
    signal: str
    tris: NDArray[np.int64]
    quads: NDArray[np.int64]
    hinge_a: NDArray[np.float64]
    hinge_b: NDArray[np.float64]


@dataclass(frozen=True, eq=False)
class FaceCells:
    """The cell of the layout of each loft face of a part (`face_cells`).

    - `tri_strip`, `tri_ring` (k,): for each face of `PartScene.loft_tris`, the strip (index in
      `0..S-1` of the layout) and the ring (index in `0..R-1` of the layout), or -1 for none.
    - `quad_strip`, `quad_ring` (m,): the same for each face of `PartScene.loft_quads`.
    """

    tri_strip: NDArray[np.int64]
    tri_ring: NDArray[np.int64]
    quad_strip: NDArray[np.int64]
    quad_ring: NDArray[np.int64]


def face_cells(scene: Scene) -> Mapping[str, FaceCells]:
    """The strip and the ring of the layout of each loft face, by part name (`FaceCells`).

    Rules:

    - The cell of a face is the ring of its part whose centre (the mean of its four corners,
      `Layout.corners`) is nearest to the centroid of the face (the mean of its points). The
      distance is measured in the plane of the ring: the part of (centroid - centre) along the
      normal of the ring (`Layout.normals`) is removed. The strip of the face is
      `Layout.ring_strip` of that ring.
    - An end face (`PartScene.end_faces`, `PartScene.end_quads`) gets the strip of its nearest
      ring by the same rule, and the ring -1.
    - A pod has no lattice: all its values are -1.

    The ring corners are the ring nodes of the lattice (`LatticeMesh.ring_nodes`: a quarter of
    a ring chord aft of the panel nodes), so a face at the leading edge goes to the first ring
    and a face at the trailing edge to the last ring of its strip.
    """
    lay = scene.layout
    found: dict[str, FaceCells] = {}
    for part in scene.parts:
        if part.lattice_corners is None:
            found[part.name] = FaceCells(*(_read_only(np.full(len(faces), -1))
                                           for faces in (part.loft_tris, part.loft_tris,
                                                         part.loft_quads, part.loft_quads)))
            continue
        rings = np.flatnonzero(lay.ring_part == lay.part_names.index(part.name))
        tri_strip, tri_ring = _cells(part, part.loft_tris, part.end_faces, rings, lay)
        quad_strip, quad_ring = _cells(part, part.loft_quads, part.end_quads, rings, lay)
        found[part.name] = FaceCells(tri_strip, tri_ring, quad_strip, quad_ring)
    return MappingProxyType(found)


def _cells(part: PartScene, faces: NDArray[np.int64], ends: tuple[range, range],
           rings: NDArray[np.int64], lay: Layout) -> tuple[NDArray[np.int64], NDArray[np.int64]]:
    """The strip and the ring of each face of `faces` of `part` (`face_cells`); `rings`: the
    rings of the part in the layout."""
    centroids = part.loft_points[faces].mean(axis=1)
    centres = lay.corners[rings].mean(axis=1)
    normals = lay.normals[rings]
    nearest = np.empty(len(faces), dtype=np.int64)
    # In blocks of faces, so that the (faces, rings, 3) array stays small.
    for start in range(0, len(faces), 512):
        offset = centroids[start:start + 512, None, :] - centres[None, :, :]
        along = np.sum(offset * normals[None, :, :], axis=2, keepdims=True)
        in_plane = np.linalg.norm(offset - along * normals[None, :, :], axis=2)
        nearest[start:start + 512] = np.argmin(in_plane, axis=1)
    ring = rings[nearest]
    strip = lay.ring_strip[ring].astype(np.int64)
    for end in ends:
        ring[list(end)] = -1
    return _read_only(strip), _read_only(ring)


def moving_faces(scene: Scene) -> Mapping[str, MovingFaces]:
    """The faces of the loft that turn with each flap and each moving panel of the craft of
    `scene`, by the key of `Poses.flaps` (`MovingFaces`).

    Rules:

    - A face belongs to a flap when its centroid (the mean of its points) projects on the hinge
      line (`hinge_a` to `hinge_b`) between the two ends, the ends included, and lies aft of the
      hinge line: the scalar product of (centroid - nearest point of the hinge line) with the
      chord direction of the strip of the face is positive. The strip of a face is the strip of
      `face_cells`. The chord direction of a strip is from the middle of its two leading-edge
      nodes to the middle of its two trailing-edge nodes (`LatticeMesh.nodes[:, 0]` and
      `[:, -1]`, the panel nodes, not the ring nodes). End faces (`PartScene.end_faces`,
      `end_quads`) never belong to a flap.
    - A face belongs to a moving panel when its centroid projects on its pivot line between the
      two ends, the ends included. End faces are included.
    - A face that two pieces of one part would both take (a centroid exactly on the common end
      of two hinge lines) goes to the first piece in the order of `PartScene.flaps` only.

    A face that the hinge line crosses goes to the side of its centroid. A flap over two
    elements of a part has one hinge line; faces beyond the ends of the hinge line (the tip
    inset of the lattice) stay fixed.
    """
    lay = scene.layout
    cells = face_cells(scene)
    signals = [str(signal) for signal in lay.flap_signals]
    found: dict[str, MovingFaces] = {}
    for part in scene.parts:
        if not part.flaps:
            continue
        index = lay.part_names.index(part.name)
        chord = _chord_directions(lay, index)
        first_strip = int(np.flatnonzero(lay.strip_part == index)[0])
        cell = cells[part.name]
        taken = {"tris": np.zeros(len(part.loft_tris), dtype=bool),
                 "quads": np.zeros(len(part.loft_quads), dtype=bool)}
        for k, flap in enumerate(part.flaps):
            whole = bool(lay.flap_whole[signals.index(flap.signal)])
            chosen = {}
            for name, faces, strips, ends in (
                    ("tris", part.loft_tris, cell.tri_strip, part.end_faces),
                    ("quads", part.loft_quads, cell.quad_strip, part.end_quads)):
                centroids = part.loft_points[faces].mean(axis=1)
                line = flap.hinge_b - flap.hinge_a
                t = (centroids - flap.hinge_a) @ line / (line @ line)
                inside = (t >= 0.0) & (t <= 1.0)
                if not whole:
                    foot = flap.hinge_a + np.clip(t, 0.0, 1.0)[:, None] * line
                    aft = np.sum((centroids - foot) * chord[strips - first_strip], axis=1) > 0.0
                    inside &= aft
                    for end in ends:
                        inside[list(end)] = False
                inside &= ~taken[name]
                taken[name] |= inside
                chosen[name] = _read_only(np.flatnonzero(inside))
            key = f"{part.name}.flaps[{k}]"
            found[key] = MovingFaces(key=key, part=part.name, signal=flap.signal,
                                     tris=chosen["tris"], quads=chosen["quads"],
                                     hinge_a=flap.hinge_a, hinge_b=flap.hinge_b)
    return MappingProxyType(found)


def _chord_directions(lay: Layout, index: int) -> NDArray[np.float64]:
    """The unit chord direction of each strip of the part `index` of `lay`, in the order of
    its strips: from the middle of the two leading-edge nodes to the middle of the two
    trailing-edge nodes of the strip (`LatticeMesh.nodes`)."""
    nodes = lay.lattice_of(index).nodes
    leading = 0.5 * (nodes[:-1, 0] + nodes[1:, 0])
    trailing = 0.5 * (nodes[:-1, -1] + nodes[1:, -1])
    chord = trailing - leading
    return chord / np.linalg.norm(chord, axis=1, keepdims=True)


def surface_motion(
    scene: Scene, angles: Mapping[str, float]
) -> Mapping[str, tuple[NDArray[np.float64], NDArray[np.float64]]]:
    """The turn of each flap and each moving panel of the craft of `scene` for the angles
    `angles`, by the key of `Poses.flaps`: the rotation `R` (3, 3) and the position `p` (3,).

    In the frame of the part at zero joint angles, a point `x0` of the surface moves to
    `R @ x0 + p`; then the frame of the part moves it (`Poses.frames`). It is the turn that
    `pose` applies to the rings and the trailing edge: about the hinge line of the layout
    (`Layout.hinge_point`, `Layout.hinge_axis`) by the angle of the signal, with the rotation of
    a revolute joint on that line (`FrameJoint.pose`); one function gives the turn to both. For
    a moving panel, the line is its pivot line and the angle is the panel angle.

    `angles` follows the rules of `pose`: a signal that is not given is 0, an unknown name
    raises `UnknownKeys` with the nearest name, a value above 1.6 rad raises `LooksLikeDegrees`.
    The mapping and the arrays are read-only.
    """
    site = caller_site()
    craft, lay = scene.craft, scene.layout
    values = thing_angles(craft, angles, "surface_motion", site)
    signals = [str(signal) for signal in lay.flap_signals]
    found: dict[str, tuple[NDArray[np.float64], NDArray[np.float64]]] = {}
    for part in scene.parts:
        for k, flap in enumerate(part.flaps):
            number = signals.index(flap.signal)
            signal = lay.flap_signals[number]
            hinge, turn = flap_turn(lay, number, values[signal], site)
            # turn.apply(x0 - hinge) = R @ x0 + (turn.position_m - R @ hinge).
            rotation = _read_only(turn.rotation, np.float64)
            position = _read_only(turn.position_m - turn.rotation @ hinge, np.float64)
            found[f"{part.name}.flaps[{k}]"] = (rotation, position)
    return MappingProxyType(found)
