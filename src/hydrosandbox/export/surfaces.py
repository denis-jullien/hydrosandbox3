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

import numpy as np
from numpy.typing import NDArray

from hydrosandbox._site import caller_site
from hydrosandbox.export.scene import PartScene, Scene, flap_turn, thing_angles
from hydrosandbox.solver.layout import Layout, read_only

__all__ = ["FaceCells", "MovingFaces", "face_cells", "moving_faces", "surface_motion"]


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

    - The cell of a face is the ring of its part whose quad (its four corners,
      `Layout.corners`), in the plane of the ring, holds the centroid of the face (the mean of
      its points). The plane of a ring goes through the mean of its corners with the normal of
      the ring (`Layout.normals`); the centroid and the corners are projected on it. When no
      quad holds the centroid (a face of a free tip outside the lattice, or a face ahead of the
      first ring nodes), the cell is the ring with the smallest distance in its plane from the
      projected centroid to its quad. When more than one quad holds the centroid (a face near
      a kink of the part, where the planes of two rings cross; or a centroid on the edge between
      two quads), the cell is the holding ring with the smallest distance from the centroid to
      its plane (`|(centroid - centre) . normal|`). The geometry decides, not the order of the
      layout; an exact tie goes to the ring that comes first. The strip of the face is
      `Layout.ring_strip` of that ring.
    - An end face (`PartScene.end_faces`, `PartScene.end_quads`) gets the strip of its ring by
      the same rule, and the ring -1.
    - A pod has no lattice: all its values are -1.

    The ring corners are the ring nodes of the lattice (`LatticeMesh.ring_nodes`: a quarter of
    a ring chord aft of the panel nodes). So a face just aft of a hinge node can have the ring
    ahead of the hinge as its cell; `moving_faces` reads the strip of a cell, not its ring.
    """
    lay = scene.layout
    found: dict[str, FaceCells] = {}
    for part in scene.parts:
        if part.lattice_corners is None:
            found[part.name] = FaceCells(*(read_only(np.full(len(faces), -1), np.int64)
                                           for faces in (part.loft_tris, part.loft_tris,
                                                         part.loft_quads, part.loft_quads)))
            continue
        cells: list[NDArray[np.int64]] = []
        for faces, ends in ((part.loft_tris, part.end_faces), (part.loft_quads, part.end_quads)):
            ring = _nearest_rings(part, faces, lay)
            strip = lay.ring_strip[ring]
            for end in ends:
                ring[list(end)] = -1
            cells += [read_only(strip, np.int64), read_only(ring, np.int64)]
        found[part.name] = FaceCells(*cells)
    return MappingProxyType(found)


def _nearest_rings(part: PartScene, faces: NDArray[np.int64], lay: Layout) -> NDArray[np.int64]:
    """The ring (index in the layout) of each face of `faces` of the lifting part `part`, end
    faces included (the rule of `face_cells`): of the rings whose quad holds the centroid in
    the plane of the ring, the one nearest to the centroid out of its plane; with none, the
    ring with the smallest distance in its plane to its quad. A new writable array."""
    rings = np.flatnonzero(lay.ring_part == lay.part_names.index(part.name))
    centroids = part.loft_points[faces].mean(axis=1)
    normals = lay.normals[rings]                                     # (r, 3)
    corners = lay.corners[rings]                                     # (r, 4, 3)
    centres = corners.mean(axis=1)
    # The corners projected on the plane of their ring.
    corners = corners - np.sum((corners - centres[:, None]) * normals[:, None], axis=2,
                               keepdims=True) * normals[:, None]
    starts = corners                                                 # (r, 4, 3): edge a -> b
    edges = np.roll(corners, -1, axis=1) - corners
    lengths = np.sum(edges * edges, axis=2)                          # (r, 4)
    # A zero edge gives NaN gaps, and argmin would take the first NaN with no message.
    assert np.all(lengths > 0.0), f"a ring of {part.name} has an edge of zero length"
    nearest = np.empty(len(faces), dtype=np.int64)
    # In blocks of faces, so that the (faces, rings, 4, 3) array stays small.
    for start in range(0, len(faces), 256):
        c = centroids[start:start + 256, None, :] - centres[None]    # (f, r, 3)
        out = np.sum(c * normals[None], axis=2)                      # (f, r) out of the plane
        c = c - out[..., None] * normals[None]
        c = c + centres[None]                                        # projected centroid
        to_point = c[:, :, None, :] - starts[None]                   # (f, r, 4, 3)
        side = np.sum(np.cross(edges[None], to_point) * normals[None, :, None, :], axis=3)
        holds = np.all(side >= 0.0, axis=2) | np.all(side <= 0.0, axis=2)
        t = np.clip(np.sum(to_point * edges[None], axis=3) / lengths[None], 0.0, 1.0)
        gap = np.linalg.norm(to_point - t[..., None] * edges[None], axis=3).min(axis=2)
        held = np.argmin(np.where(holds, np.abs(out), np.inf), axis=1)
        nearest[start:start + 256] = np.where(holds.any(axis=1), held, np.argmin(gap, axis=1))
    return rings[nearest]


def moving_faces(scene: Scene) -> Mapping[str, MovingFaces]:
    """The faces of the loft that turn with each flap and each moving panel of the craft of
    `scene`, by the key of `Poses.flaps` (`MovingFaces`).

    Rules (one rule for both kinds, through the cell of the face):

    - A face is a candidate of the flap or the panel of layout row `k` when the strip of its
      cell (`face_cells`; for an end face the strip of its ring before `face_cells` sets -1) is
      a strip of row `k`: a strip that has a ring with `Layout.ring_flap == k`.
    - A moving panel takes all its candidates, end faces included.
    - A flap takes a candidate when it is not an end face (`PartScene.end_faces`, `end_quads`)
      and lies aft of the hinge line: the scalar product of (centroid - nearest point of the
      hinge segment `hinge_a` to `hinge_b`) with the chord direction of the strip of the face is
      positive. The chord direction of a strip is from the middle of its two leading-edge nodes
      to the middle of its two trailing-edge nodes (`LatticeMesh.nodes[:, 0]` and `[:, -1]`, the
      panel nodes, not the ring nodes).

    A strip belongs to one row at most, so the faces of two pieces never overlap. A face that
    the hinge line crosses goes to the side of its centroid. The faces outboard of the span of
    a flap stay fixed, as in the simulator: there the strips have no ring of the flap. That
    step is the real end of the flap, not a tear. On the MiniPOC front foil the flaps end at
    y = -0.509125 and +0.508875 m (their `eta` range); the lattice tip strip outboard of them
    has no flap ring, the lattice ends about 15 mm inside the loft tip (y = -0.5329 m), and the
    loft faces of that tip inset have the tip strip as their cell.
    """
    lay = scene.layout
    signals = [str(signal) for signal in lay.flap_signals]
    found: dict[str, MovingFaces] = {}
    for part in scene.parts:
        if not part.flaps:
            continue
        index = lay.part_names.index(part.name)
        chord = _chord_directions(lay, index)
        first_strip = int(np.flatnonzero(lay.strip_part == index)[0])
        sides = []
        for faces, ends in ((part.loft_tris, part.end_faces), (part.loft_quads, part.end_quads)):
            ring = _nearest_rings(part, faces, lay)
            is_end = np.zeros(len(faces), dtype=bool)
            for end in ends:
                is_end[list(end)] = True
            sides.append((faces, ring, is_end))
        for k, flap in enumerate(part.flaps):
            number = signals.index(flap.signal)
            whole = bool(lay.flap_whole[number])
            row_strips = np.unique(lay.ring_strip[lay.ring_flap == number])
            chosen: list[NDArray[np.int64]] = []
            for faces, ring, is_end in sides:
                inside = np.isin(lay.ring_strip[ring], row_strips)
                if not whole:
                    centroids = part.loft_points[faces].mean(axis=1)
                    line = flap.hinge_b - flap.hinge_a
                    t = np.clip((centroids - flap.hinge_a) @ line / (line @ line), 0.0, 1.0)
                    foot = flap.hinge_a + t[:, None] * line
                    direction = chord[lay.ring_strip[ring] - first_strip]
                    inside &= np.sum((centroids - foot) * direction, axis=1) > 0.0
                    inside &= ~is_end
                chosen.append(read_only(np.flatnonzero(inside), np.int64))
            key = f"{part.name}.flaps[{k}]"
            found[key] = MovingFaces(key=key, part=part.name, signal=flap.signal,
                                     tris=chosen[0], quads=chosen[1],
                                     hinge_a=flap.hinge_a, hinge_b=flap.hinge_b)
    return MappingProxyType(found)


def _chord_directions(lay: Layout, index: int) -> NDArray[np.float64]:
    """The unit chord direction of each strip of the part `index` of `lay`, in the order of
    its strips: from the middle of the two leading-edge nodes to the middle of the two
    trailing-edge nodes of the strip (`LatticeMesh.nodes`). The strips of a part are one block
    of the layout in the span order of its nodes (`hydrosandbox.solver.layout`)."""
    nodes = lay.lattice_of(index).nodes
    strips = np.flatnonzero(lay.strip_part == index)
    assert len(strips) == len(nodes) - 1 and np.all(np.diff(strips) == 1), (
        "the strips of a part are one block in the order of its lattice nodes")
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
            rotation = read_only(turn.rotation, np.float64)
            position = read_only(turn.position_m - turn.rotation @ hinge, np.float64)
            found[f"{part.name}.flaps[{k}]"] = (rotation, position)
    return MappingProxyType(found)
