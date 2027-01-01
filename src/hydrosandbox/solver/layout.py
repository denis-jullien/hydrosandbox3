"""Layout: the flat arrays of the lifting parts of a craft, and their moved copy.

`layout` puts the vortex lattices of all lifting parts (`hs.LatticeMesh`, one for each part) in
flat arrays: one row for each ring, strip and flap. The parts are in the order of
`Craft.lifting_parts()`. In a part, the rings are stored strip by strip, the leading edge
first. The arrays are in body axes at zero joint angles, as the lattices are.

Corner order of a ring (`katz1991` §12.3, Eq. 12.16): the `LatticeMesh.ring_nodes`
`[i, j] -> [i + 1, j] -> [i + 1, j + 1] -> [i, j + 1]`, span index `i`, chord index `j`. The
leading segment is first. The right-hand normal of this loop is `-normals`: it is the reverse
of the ring winding of `LatticeMesh`. A positive circulation `gamma` in this order gives lift
toward the upper side of a part that moves forward (`hs.CONVENTIONS.gamma_sign`).

Bound segments (`Layout.seg_*`, for the loads): the leading segment of each ring, then the
chordwise segments on the node lines of each part (`n_span + 1` lines, `n_chord` segments on
each). The net circulation of a segment is `gamma[seg_plus] - gamma[seg_minus]` (0 for
`seg_minus == -1`): `walree1999` eq. 4.64 for a leading segment. A segment runs in the loop
direction of its ring `seg_plus` (corner order above): a leading segment from corner 0 to corner
1, a chordwise segment from the aft end to the front end (corner 3 to corner 0), but on the last
node line of a part, where the `+` ring is on the other side, from the front end to the aft end
(corner 1 to corner 2). The chordwise segment of the last row ends at the trailing-edge node,
not at the aft corner: the aft segment of a trailing-edge ring is the newest shed vortex
(`katz1991` §13.12) and is not a bound segment.

Node lines (`Layout.strip_line`, `seg_line`, `junction_line`, for the junctions of design 19.23,
rule E): the span node lines of all parts in part order, `n_span + 1` for each part. Line `i` of
a part is the node row `LatticeMesh.nodes[i]`.

`Layout.geometry` moves each rigid group (the parts on one frame) with
`FrameTree.motion(frame, angles)`. A flap angle turns the normals of the rings behind the hinge
in the kinematic boundary condition only (design 9.1; `walree1999` §5.3): the corners, the
collocation points and the normals of the matrix do not move.

A moving panel (`MovingPanel`, SiFly design 8.1 and 8.3) is a flap row of the arrays with two
differences: all rings of its strips turn, and its hinge line is its pivot line
(`LatticeMesh.pivot`), not a ring edge. `flap_whole` marks its row. A ring of a panel ahead of
the pivot has a negative arm (`ring_arm_sign`): a positive panel angle moves it toward the upper
side. No source for this rate term ahead of the pivot: it is the kinematics of a rigid turn
(SiFly design 8.5; the corpus tests cover trailing-edge flaps only).
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import InitVar, dataclass, field

import numpy as np
from numpy.typing import ArrayLike, NDArray

from hydrosandbox.definition.craft import Craft, frame_tree_of
from hydrosandbox.definition.frames import FrameTree
from hydrosandbox.definition.parts import Flap, Foil, MovingPanel, Strut, frame_of
from hydrosandbox.definition.shape import Shape
from hydrosandbox.handles import Frame, Signal
from hydrosandbox.mesh.lattice import LatticeMesh
from hydrosandbox.mesh.mesh import Mesh
from hydrosandbox.units import angle_rad


def read_only[T: np.generic](values: ArrayLike, dtype: type[T]) -> NDArray[T]:
    """A read-only copy of `values` with `dtype`. The arrays of the solver records use it."""
    array = np.array(values, dtype=dtype)
    array.setflags(write=False)
    return array


@dataclass(frozen=True, eq=False)
class Geometry:
    """The moved arrays at one set of joint and flap angles. Same shapes as in `Layout`.

    - `corners` (R, 4, 3), `collocation` (R, 3), `te_nodes` (S, 2, 3): moved by the joints.
    - `normals` (R, 3): the surface normals, moved by the joints. The matrix uses them.
    - `normals_kinematic` (R, 3): `normals` turned by the flap angle about the hinge axis for a
      ring behind a hinge and for each ring of a moving panel; equal to `normals` for the other
      rings.
    - `flap_arm_m` (R,): `Layout.ring_arm_sign` times the distance of the collocation point from
      its hinge line (the pivot line of a panel), 0 for a ring with no flap. So it is negative
      for a ring of a panel ahead of the pivot, and it is never negative for a craft with no
      panel.
    - `seg_start`, `seg_end` (M, 3): the bound segments, moved by the joints.
    - `strip_point` (S, 3): `Layout.strip_point` moved by the joints with the rigid group of the
      strip.
    - `hinge_point`, `hinge_axis` (F, 3): `Layout.hinge_point` and `Layout.hinge_axis` moved by
      the joints with the rigid group of the rings of each flap (the hinge at the pose). The
      flap angle does not move them.

    A geometry is a computed value: it compares and hashes by identity.
    """

    corners: NDArray[np.float64]
    collocation: NDArray[np.float64]
    normals: NDArray[np.float64]
    normals_kinematic: NDArray[np.float64]
    te_nodes: NDArray[np.float64]
    flap_arm_m: NDArray[np.float64]
    seg_start: NDArray[np.float64]
    seg_end: NDArray[np.float64]
    strip_point: NDArray[np.float64]
    hinge_point: NDArray[np.float64]
    hinge_axis: NDArray[np.float64]


@dataclass(frozen=True, eq=False)
class Layout:
    """Flat arrays of the lifting parts of a craft, body axes at zero joint angles.

    R rings, S strips, T trailing-edge rings (T == S), G rigid groups (one for each frame that
    holds a lifting part), F flaps and moving panels (a row of the flap arrays for each).

    - `part_names`: in the order of `craft.lifting_parts()`.
    - `ring_part`, `ring_strip`, `ring_group` (R,): index in `part_names`, of the strip, in
      `group_frames`. `ring_chord_index` (R,): 0 at the leading edge. `ring_flap` (R,): index
      in `flap_signals`, or -1. `ring_arm_sign` (R,): -1.0 for a ring of a moving panel whose
      collocation point is ahead of the pivot (its chord fraction, read from
      `LatticeMesh.x_over_c`, is less than `MovingPanel.pivot_x_over_c`); 1.0 for each other
      ring, also for a ring of a flap and a ring with no flap. It is a value of the lattice, not
      of the pose: a ring and its pivot are in one rigid group.
    - `corners` (R, 4, 3): `[i, j], [i + 1, j], [i + 1, j + 1], [i, j + 1]` of
      `LatticeMesh.ring_nodes`: the leading corners at span index i and i + 1, then the aft
      corners at i + 1 and i (the order of `katz1991` §12.3). Right-hand normal: `-normals`.
    - `collocation` (R, 3); `normals` (R, 3), unit, toward the upper side.
    - `area_m2` (R,): the area of the panel, from `LatticeMesh.nodes`.
    - `te_ring` (S,): the last chordwise ring of each strip. `te_nodes` (S, 2, 3): the
      trailing-edge nodes of the panels of each strip, at span index i and i + 1.
    - `strip_part` (S,). `strip_chord_m` (S,): the mean of the two chords (leading-edge node
      to trailing-edge node) at the ends of the strip. `strip_width_m` (S,): the area of the
      strip divided by `strip_chord_m`.
    - `strip_point` (S, 3): the quarter chord of the strip at the middle of its width, at zero
      joint angles: the point on the line from the middle of the two leading-edge nodes of the
      strip to the middle of its two trailing-edge nodes, at 0.25 of that line. The section drag
      of the strip acts there (design 19.36). `strip_flap` (S,): the flap of the strip
      (`ring_flap` of `te_ring`: the last ring is behind the hinge), or -1; -1 also for a strip
      of a moving panel: the section tables read it as a strip with no flap (SiFly design 8.4).
      `strip_ends` (S, 2, 3): the quarter chord of each strip at its two node lines, at span
      index i and i + 1, at zero joint angles; their mean is `strip_point`.
      `strip_hinge_cos` (S,): for a strip of a flap, the scalar product of the unit direction
      between its two hinge nodes (from span index i to i + 1) and `hinge_axis` of its flap; 0.0
      for a strip with no flap. The strip direction is oriented like `hinge_axis` (the sign of
      the whole hinge line against the axis), so it is 1 for a straight hinge line in each span
      direction, and the cosine of the angle to the flap axis for a strip across a break.
      `strip_eta` (S,): the place of the middle of the strip along the span of its part, 0 to 1
      (the mean of the two `LatticeMesh.eta` at the ends of the strip).
    - `group_frames` (G,); `flap_signals` (F,): the angle signal of each flap and of each
      moving panel, in part order; in a part, the flaps in the order of `Foil.flaps`, then the
      panels in the order of `Foil.panels`. `flap_whole` (F,): True for the row of a moving
      panel.
    - `hinge_point` (F, 3): a point of the hinge line (of a panel: the first end of its pivot
      line). `hinge_axis` (F, 3): unit; a positive angle about it (right-hand rule) moves the
      trailing edge toward the lower side.
    - `seg_start`, `seg_end` (M, 3): the bound segments (module docstring), M = R + the sum
      over the parts of `(n_span + 1) * n_chord`. `seg_plus` (M,): the ring whose `gamma`
      counts with +; the segment runs in its loop direction. `seg_minus` (M,): the ring whose
      `gamma` counts with -, or -1. `seg_strip`, `seg_group` (M,): the strip and the group of
      `seg_plus`. `seg_strip_other` (M,): for a chordwise segment between two neighbour strips,
      the strip of `seg_minus`; -1 for a leading segment and for a segment at a tip. Strip
      rule: a segment with `seg_strip_other == -1` gives all its force to `seg_strip`; the
      other segments give half of it to `seg_strip` and half to `seg_strip_other`.
      `seg_chordwise` (M,): True for a chordwise segment, False for a leading segment.
    - `strip_line` (S, 2): the node line (module docstring) of side 0 (span index i) and of side
      1 (i + 1) of each strip. `seg_line` (M,): the node line of a chordwise segment, -1 for a
      leading segment.
    - `junction_line` (J, 2): for each record of `Mesh.junctions`, in its order, the node line
      of the junction end of part A and the node line of part B that the end is on. There is
      one row for each unordered pair of node lines: the first record of the pair gives it (an
      L junction, where the end of each part is on the end line of the other, has two records
      and one row; ruling R14). So `junction_wake` sees one junction for one line.
    - `joint_signals`: the joint signals of the frame tree. `frames`: the frame tree.
    - `shape_of(index)`: the shape of the part `part_names[index]` that the lattice was made
      from (`Mesh.shape_of`, ruling W13 of the stage 3 plan). `layout` gives the shapes of the
      mesh (the init value `part_shapes`, one for each part name); they are not a field, so they
      are in no array and in no comparison. The drag tables read the airfoils there.
    - `strut_parts` (P,): True for a part that is a `Strut`, in the order of `part_names`
      (the init value `part_struts`; not a field, as `part_shapes`). The cut at the calm-water
      plane reads it (`reference.cut`, free-surface design 5.3).
    - `lattice_of(index)`: the lattice (`LatticeMesh`, the mesh after the foot snap) of the
      part `part_names[index]` (the init value `part_lattices`; not a field, as `part_shapes`).
      The wetted-span layout of a strut reads its panel nodes and its `eta` (`reference.cut`,
      free-surface design 5.3).

    The arrays are read-only. A layout is a computed value: it compares and hashes by identity.
    """

    part_names: tuple[str, ...]
    ring_part: NDArray[np.int64]
    ring_strip: NDArray[np.int64]
    ring_chord_index: NDArray[np.int64]
    ring_group: NDArray[np.int64]
    ring_flap: NDArray[np.int64]
    ring_arm_sign: NDArray[np.float64]
    corners: NDArray[np.float64]
    collocation: NDArray[np.float64]
    normals: NDArray[np.float64]
    area_m2: NDArray[np.float64]
    te_ring: NDArray[np.int64]
    te_nodes: NDArray[np.float64]
    strip_part: NDArray[np.int64]
    strip_width_m: NDArray[np.float64]
    strip_chord_m: NDArray[np.float64]
    strip_point: NDArray[np.float64]
    strip_ends: NDArray[np.float64]
    strip_flap: NDArray[np.int64]
    strip_hinge_cos: NDArray[np.float64]
    strip_eta: NDArray[np.float64]
    group_frames: tuple[Frame, ...]
    flap_signals: tuple[Signal, ...]
    flap_whole: NDArray[np.bool_]
    hinge_point: NDArray[np.float64]
    hinge_axis: NDArray[np.float64]
    seg_start: NDArray[np.float64]
    seg_end: NDArray[np.float64]
    seg_plus: NDArray[np.int64]
    seg_minus: NDArray[np.int64]
    seg_strip: NDArray[np.int64]
    seg_strip_other: NDArray[np.int64]
    seg_group: NDArray[np.int64]
    seg_chordwise: NDArray[np.bool_]
    strip_line: NDArray[np.int64]
    seg_line: NDArray[np.int64]
    junction_line: NDArray[np.int64]
    joint_signals: tuple[Signal, ...]
    frames: FrameTree = field(repr=False)
    part_shapes: InitVar[tuple[Shape, ...]]
    part_struts: InitVar[tuple[bool, ...]]
    part_lattices: InitVar[tuple[LatticeMesh, ...]]

    def __post_init__(self, part_shapes: tuple[Shape, ...], part_struts: tuple[bool, ...],
                      part_lattices: tuple[LatticeMesh, ...]) -> None:
        shapes = tuple(part_shapes)
        if len(shapes) != len(self.part_names):
            raise ValueError(
                f"layout: {len(shapes)} shape(s) for {len(self.part_names)} part(s); give one "
                "shape for each part name"
            )
        object.__setattr__(self, "_part_shapes", shapes)
        struts = tuple(bool(item) for item in part_struts)
        if len(struts) != len(self.part_names):
            raise ValueError(
                f"layout: {len(struts)} strut flag(s) for {len(self.part_names)} part(s); give "
                "one flag for each part name"
            )
        object.__setattr__(self, "_part_struts", struts)
        lattices = tuple(part_lattices)
        if len(lattices) != len(self.part_names):
            raise ValueError(
                f"layout: {len(lattices)} lattice(s) for {len(self.part_names)} part(s); give "
                "one lattice for each part name"
            )
        object.__setattr__(self, "_part_lattices", lattices)

    @property
    def strut_parts(self) -> tuple[bool, ...]:
        """True for each part that is a `Strut`, in the order of `part_names`."""
        struts: tuple[bool, ...] = self._part_struts  # pyright: ignore[reportAttributeAccessIssue]
        return struts

    def lattice_of(self, index: int) -> LatticeMesh:
        """The lattice of the part `part_names[index]` (`Mesh.of`)."""
        lattices: tuple[LatticeMesh, ...] = (
            self._part_lattices  # pyright: ignore[reportAttributeAccessIssue]
        )
        return lattices[index]

    def shape_of(self, index: int) -> Shape:
        """The shape of the part `part_names[index]` that the lattice was made from
        (`Mesh.shape_of`)."""
        shapes: tuple[Shape, ...] = self._part_shapes  # pyright: ignore[reportAttributeAccessIssue]
        return shapes[index]

    def geometry(self, angles: Mapping[Signal, float] | None = None) -> Geometry:
        """The arrays moved to `angles` (joint and flap angles, rad). A missing angle is 0.

        Each group moves with `frames.motion(frame, angles)`, one pose for all its rows.
        """
        given: Mapping[Signal, float] = {} if angles is None else angles
        joints = None if angles is None else {s: given.get(s, 0.0) for s in self.joint_signals}
        poses = [self.frames.motion(frame, joints) for frame in self.group_frames]
        rotation = np.array([pose.rotation for pose in poses]).reshape(-1, 3, 3)
        position = np.array([pose.position_m for pose in poses]).reshape(-1, 3)

        turn = rotation[self.ring_group]
        shift = position[self.ring_group]
        corners = np.einsum("rij,rkj->rki", turn, self.corners) + shift[:, None, :]
        collocation = np.einsum("rij,rj->ri", turn, self.collocation) + shift
        normals = np.einsum("rij,rj->ri", turn, self.normals)
        strip_group = self.ring_group[self.te_ring]
        seg_turn = rotation[self.seg_group]
        seg_shift = position[self.seg_group]
        seg_start = np.einsum("mij,mj->mi", seg_turn, self.seg_start) + seg_shift
        seg_end = np.einsum("mij,mj->mi", seg_turn, self.seg_end) + seg_shift
        te_nodes = (
            np.einsum("sij,skj->ski", rotation[strip_group], self.te_nodes)
            + position[strip_group][:, None, :]
        )

        strip_point = (
            np.einsum("sij,sj->si", rotation[strip_group], self.strip_point)
            + position[strip_group]
        )

        # One zero row after the flap rows: the index -1 of a ring with no flap reads it.
        beta = np.array(
            [angle_rad(float(given.get(s, 0.0)), str(s)) for s in self.flap_signals] + [0.0]
        )[self.ring_flap][:, None]
        axis = np.einsum(
            "rij,rj->ri", turn, np.vstack((self.hinge_axis, np.zeros((1, 3))))[self.ring_flap]
        )
        point = (
            np.einsum(
                "rij,rj->ri", turn, np.vstack((self.hinge_point, np.zeros((1, 3))))[self.ring_flap]
            )
            + shift
        )
        # Rodrigues: n cos(b) + (k x n) sin(b) + k (k . n) (1 - cos(b)); b = 0 gives n.
        kinematic = (
            normals * np.cos(beta)
            + np.cross(axis, normals) * np.sin(beta)
            + axis * np.sum(axis * normals, axis=1, keepdims=True) * (1.0 - np.cos(beta))
        )
        arm = collocation - point
        arm -= np.sum(arm * axis, axis=1, keepdims=True) * axis
        # The sign is 1.0 for each ring of a craft with no panel: the same bits as `|arm|`.
        flap_arm = self.ring_arm_sign * np.where(self.ring_flap >= 0, np.linalg.norm(arm, axis=1),
                                                 0.0)

        # The hinge of each flap at the pose: the rings of one flap are of one rigid group.
        flap_group = self.ring_group[
            [int(np.flatnonzero(self.ring_flap == f)[0]) for f in range(len(self.flap_signals))]
        ]
        hinge_point = (
            np.einsum("fij,fj->fi", rotation[flap_group], self.hinge_point)
            + position[flap_group]
        )
        hinge_axis = np.einsum("fij,fj->fi", rotation[flap_group], self.hinge_axis)

        return Geometry(
            corners=read_only(corners, np.float64),
            collocation=read_only(collocation, np.float64),
            normals=read_only(normals, np.float64),
            normals_kinematic=read_only(kinematic, np.float64),
            te_nodes=read_only(te_nodes, np.float64),
            flap_arm_m=read_only(flap_arm, np.float64),
            seg_start=read_only(seg_start, np.float64),
            seg_end=read_only(seg_end, np.float64),
            strip_point=read_only(strip_point, np.float64),
            hinge_point=read_only(hinge_point.reshape(-1, 3), np.float64),
            hinge_axis=read_only(hinge_axis.reshape(-1, 3), np.float64),
        )


def layout(craft: Craft, mesh: Mesh) -> Layout:
    """Put the lattices of `mesh` for the lifting parts of `craft` in flat arrays."""
    parts = craft.lifting_parts()
    group_frames = tuple(dict.fromkeys(frame_of(part) for part in parts))
    ints: dict[str, list[NDArray[np.int64]]] = {
        name: []
        for name in (
            "part", "strip", "chord", "group", "flap", "te_ring", "strip_part", "side_plus",
            "side_minus", "strip_line", "side_line",
        )
    }
    floats: dict[str, list[NDArray[np.float64]]] = {
        name: []
        for name in (
            "corners", "collocation", "normals", "area", "te_nodes", "width", "chord",
            "side_start", "side_end", "point", "ends", "eta", "hinge_cos",
            "arm_sign",
        )
    }
    flap_signals: list[Signal] = []
    flap_whole: list[bool] = []
    hinges: list[tuple[NDArray[np.float64], NDArray[np.float64]]] = []
    rings = strips = lines = 0
    first_line: dict[str, int] = {}
    span_count: dict[str, int] = {}

    for index, part in enumerate(parts):
        lattice = mesh.of(part)
        n_span, n_chord = lattice.collocation.shape[:2]
        nodes, ring = lattice.nodes, lattice.ring_nodes
        corners = np.stack((ring[:-1, :-1], ring[1:, :-1], ring[1:, 1:], ring[:-1, 1:]), axis=2)
        first = nodes[1:, 1:] - nodes[:-1, :-1]
        second = nodes[1:, :-1] - nodes[:-1, 1:]
        area = 0.5 * np.linalg.norm(np.cross(first, second), axis=-1)
        chord = np.linalg.norm(nodes[:, -1] - nodes[:, 0], axis=-1)
        strip_chord = 0.5 * (chord[:-1] + chord[1:])

        ints["part"].append(np.full(n_span * n_chord, index, dtype=np.int64))
        ints["strip"].append(strips + np.repeat(np.arange(n_span, dtype=np.int64), n_chord))
        ints["chord"].append(np.tile(np.arange(n_chord, dtype=np.int64), n_span))
        group = group_frames.index(frame_of(part))
        ints["group"].append(np.full(n_span * n_chord, group, dtype=np.int64))
        # The lattice numbers the flaps of the part, then its panels (`LatticeMesh.flap`): the
        # order of their rows in `flap_signals`.
        flap = np.where(lattice.flap >= 0, lattice.flap + len(flap_signals), -1)
        ints["flap"].append(flap.reshape(-1))
        ints["te_ring"].append(rings + np.arange(n_span, dtype=np.int64) * n_chord + n_chord - 1)
        ints["strip_part"].append(np.full(n_span, index, dtype=np.int64))
        span_lines = lines + np.arange(n_span + 1, dtype=np.int64)
        ints["strip_line"].append(np.stack((span_lines[:-1], span_lines[1:]), axis=1))
        ints["side_line"].append(np.repeat(span_lines, n_chord))
        floats["corners"].append(corners.reshape(-1, 4, 3))
        floats["collocation"].append(lattice.collocation.reshape(-1, 3))
        floats["normals"].append(lattice.normals.reshape(-1, 3))
        floats["area"].append(area.reshape(-1))
        floats["te_nodes"].append(np.stack((nodes[:-1, -1], nodes[1:, -1]), axis=1))
        floats["width"].append(area.sum(axis=1) / strip_chord)
        floats["chord"].append(strip_chord)
        # The quarter chord at the middle of the width: from the middle of the two leading-edge
        # nodes to the middle of the two trailing-edge nodes of the strip.
        front = 0.5 * (nodes[:-1, 0] + nodes[1:, 0])
        back = 0.5 * (nodes[:-1, -1] + nodes[1:, -1])
        floats["point"].append(front + 0.25 * (back - front))
        quarter = nodes[:, 0] + 0.25 * (nodes[:, -1] - nodes[:, 0])
        floats["ends"].append(np.stack((quarter[:-1], quarter[1:]), axis=1))
        floats["eta"].append(0.5 * (lattice.eta[:-1] + lattice.eta[1:]))
        side = side_segments(nodes, ring, rings)
        for name, values in zip(("side_start", "side_end"), side[:2], strict=True):
            floats[name].append(values)
        for name, values in zip(("side_plus", "side_minus"), side[2:], strict=True):
            ints[name].append(values)

        flaps: tuple[Flap, ...] = part.flaps if isinstance(part, Foil) else ()
        panels: tuple[MovingPanel, ...] = part.panels if isinstance(part, Foil) else ()
        hinge_cos = np.zeros(n_span)
        for number, item in enumerate(flaps):
            flap_signals.append(item.angle)
            flap_whole.append(False)
            hinges.append(_hinge(lattice, number))
            rows = np.flatnonzero(lattice.flap[:, -1] == number)
            line = lattice.nodes[:, lattice.hinge_index]
            along = line[rows + 1] - line[rows]
            # The axis can run against the span index (`_hinge`): orient the strips like it.
            axis = hinges[-1][1]
            sign = 1.0 if float((line[rows[-1] + 1] - line[rows[0]]) @ axis) >= 0.0 else -1.0
            hinge_cos[rows] = sign * ((along / np.linalg.norm(along, axis=1)[:, None]) @ axis)
        floats["hinge_cos"].append(hinge_cos)
        # The chord fraction of each collocation point: the three-quarter-chord line of each
        # panel (`mesh.lattice.rings_and_collocation`).
        fraction = lattice.x_over_c[:-1] + 0.75 * np.diff(lattice.x_over_c)
        arm_sign = np.ones((n_span, n_chord))
        for index_in_part, item in enumerate(panels):
            number = len(flaps) + index_in_part
            flap_signals.append(item.angle)
            flap_whole.append(True)
            hinges.append(_pivot_hinge(lattice, number, index_in_part))
            arm_sign[(lattice.flap == number) & (fraction < item.pivot_x_over_c)] = -1.0
        floats["arm_sign"].append(arm_sign.reshape(-1))
        first_line[part.name] = lines
        span_count[part.name] = n_span
        rings += n_span * n_chord
        strips += n_span
        lines += n_span + 1

    def joined_ints(name: str, shape: tuple[int, ...] = (0,)) -> NDArray[np.int64]:
        return read_only(np.concatenate(ints[name] or [np.zeros(shape)]), np.int64)

    def joined(name: str, shape: tuple[int, ...]) -> NDArray[np.float64]:
        return read_only(np.concatenate(floats[name] or [np.zeros(shape)]), np.float64)

    corners_all = joined("corners", (0, 4, 3))
    ring_flap = joined_ints("flap")
    te_ring = joined_ints("te_ring")
    whole = read_only(np.array(flap_whole, dtype=np.bool_), np.bool_)
    # The strip of a moving panel has no flap for the section tables (SiFly design 8.4). One
    # False after the rows: the index -1 of a strip with no flap reads it.
    strip_flap = np.where(np.append(whole, False)[ring_flap[te_ring]], -1, ring_flap[te_ring])
    ring_strip = joined_ints("strip")
    ring_group = joined_ints("group")
    ring_index = np.arange(len(corners_all), dtype=np.int64)
    first_row = joined_ints("chord") == 0
    seg_plus = np.concatenate((ring_index, joined_ints("side_plus")))
    seg_minus = np.concatenate((np.where(first_row, -1, ring_index - 1), joined_ints("side_minus")))
    chordwise = np.arange(len(seg_minus)) >= len(ring_index)
    # A chordwise segment with a `-` ring is between two neighbour strips.
    between = chordwise & (seg_minus >= 0)
    # One row for each unordered pair of node lines: at an L junction the end of each part is on
    # the end line of the other, and the mesh gives two records for one line (ruling R14).
    junction_line: list[tuple[int, int]] = []
    for item in mesh.junctions:
        pair = (
            first_line[item.part] + item.end * span_count[item.part],
            first_line[item.other] + item.line,
        )
        if pair not in junction_line and pair[::-1] not in junction_line:
            junction_line.append(pair)
    return Layout(
        part_names=tuple(part.name for part in parts),
        ring_part=joined_ints("part"),
        ring_strip=ring_strip,
        ring_chord_index=joined_ints("chord"),
        ring_group=ring_group,
        ring_flap=ring_flap,
        ring_arm_sign=joined("arm_sign", (0,)),
        corners=corners_all,
        collocation=joined("collocation", (0, 3)),
        normals=joined("normals", (0, 3)),
        area_m2=joined("area", (0,)),
        te_ring=te_ring,
        te_nodes=joined("te_nodes", (0, 2, 3)),
        strip_part=joined_ints("strip_part"),
        strip_width_m=joined("width", (0,)),
        strip_chord_m=joined("chord", (0,)),
        strip_point=joined("point", (0, 3)),
        strip_ends=joined("ends", (0, 2, 3)),
        strip_flap=read_only(strip_flap, np.int64),
        strip_hinge_cos=joined("hinge_cos", (0,)),
        strip_eta=joined("eta", (0,)),
        group_frames=group_frames,
        flap_signals=tuple(flap_signals),
        flap_whole=whole,
        hinge_point=read_only(np.array([p for p, _ in hinges]).reshape(-1, 3), np.float64),
        hinge_axis=read_only(np.array([a for _, a in hinges]).reshape(-1, 3), np.float64),
        seg_start=read_only(np.concatenate((corners_all[:, 0], joined("side_start", (0, 3)))),
                             np.float64),
        seg_end=read_only(np.concatenate((corners_all[:, 1], joined("side_end", (0, 3)))),
                           np.float64),
        seg_plus=read_only(seg_plus, np.int64),
        seg_minus=read_only(seg_minus, np.int64),
        seg_strip=read_only(ring_strip[seg_plus], np.int64),
        seg_strip_other=read_only(
            np.where(between, ring_strip[np.maximum(seg_minus, 0)], -1), np.int64
        ),
        seg_group=read_only(ring_group[seg_plus], np.int64),
        seg_chordwise=read_only(chordwise, np.bool_),
        strip_line=joined_ints("strip_line", (0, 2)),
        seg_line=read_only(
            np.concatenate((np.full(len(ring_index), -1), joined_ints("side_line"))), np.int64
        ),
        junction_line=read_only(np.array(junction_line).reshape(-1, 2), np.int64),
        joint_signals=frame_tree_of(craft).joint_signals(),
        frames=frame_tree_of(craft),
        part_shapes=tuple(mesh.shape_of(part) for part in parts),
        part_struts=tuple(isinstance(part, Strut) for part in parts),
        part_lattices=tuple(mesh.of(part) for part in parts),
    )


def _hinge(lattice: LatticeMesh, number: int) -> tuple[NDArray[np.float64], NDArray[np.float64]]:
    """The hinge point and the unit hinge axis of flap `number` of `lattice`.

    The hinge line goes through the hinge nodes `nodes[i, hinge_index]` at the two ends of the
    strips of the flap. Its direction has the sign for which a positive angle about it moves
    the trailing edge toward the lower side: the axis is on the side of `normal x aft` (aft: from
    the hinge to the collocation points behind it).
    """
    behind = lattice.flap == number
    strips = np.flatnonzero(behind.any(axis=1))
    point = lattice.nodes[strips[0], lattice.hinge_index]
    axis = lattice.nodes[strips[-1] + 1, lattice.hinge_index] - point
    axis /= np.linalg.norm(axis)
    aft = lattice.collocation[behind] - point
    if float(np.sum(np.cross(lattice.normals[behind], aft) @ axis)) < 0.0:
        axis = -axis
    return point, axis


def _pivot_hinge(
    lattice: LatticeMesh, number: int, panel: int
) -> tuple[NDArray[np.float64], NDArray[np.float64]]:
    """The hinge point and the unit hinge axis of the moving panel `panel` (its index in
    `Foil.panels`) of `lattice`, whose rings have the mark `number` (`LatticeMesh.flap`).

    The hinge line is the pivot line `LatticeMesh.pivot[panel]`; the point is its first end. The
    axis has the sign for which a positive angle about it moves the trailing edge toward the
    lower side (SiFly design 8.3): it is on the side of `normal x aft`, with aft from the
    point to the middle of the trailing-edge nodes of each strip of the panel and the normal of
    its last ring. The trailing edge is aft of the pivot; a ring ahead of the pivot would give
    the wrong sign.
    """
    strips = np.flatnonzero((lattice.flap == number).any(axis=1))
    point = lattice.pivot[panel, 0].copy()
    axis = lattice.pivot[panel, 1] - point
    axis /= np.linalg.norm(axis)
    edge = 0.5 * (lattice.nodes[strips, -1] + lattice.nodes[strips + 1, -1])
    aft = edge - point
    if float(np.sum(np.cross(lattice.normals[strips, -1], aft) @ axis)) < 0.0:
        axis = -axis
    return point, axis


def side_segments(
    nodes: NDArray[np.float64], ring: NDArray[np.float64], first: int
) -> tuple[NDArray[np.float64], NDArray[np.float64], NDArray[np.int64], NDArray[np.int64]]:
    """The chordwise bound segments of one part: start, end (L, 3), plus, minus (L,), with
    L = (n_span + 1) * n_chord, node line by node line. `first` is the index of the first ring
    of the part. On a line i < n_span the segment runs aft to front (corner 3 to corner 0 of
    ring [i, j]: `+`), and ring [i - 1, j] counts with `-`. On the line n_span it runs front to
    aft (corner 1 to corner 2 of ring [n_span - 1, j]: `+`). The segment of the last row ends at
    the trailing-edge node `nodes[i, -1]`."""
    n_span, n_chord = ring.shape[0] - 1, ring.shape[1] - 1
    front = ring[:, :-1]
    aft = ring[:, 1:].copy()
    aft[:, -1] = nodes[:, -1]
    line = np.arange(n_span + 1, dtype=np.int64)[:, None]
    chord = np.arange(n_chord, dtype=np.int64)[None, :]
    inner = (line < n_span)[..., None]
    start = np.where(inner, aft, front).reshape(-1, 3)
    end = np.where(inner, front, aft).reshape(-1, 3)
    plus = first + np.minimum(line, n_span - 1) * n_chord + chord
    minus = np.where((line > 0) & (line < n_span), first + (line - 1) * n_chord + chord, -1)
    return start, end, plus.reshape(-1), minus.reshape(-1)


def own_segments(layout: Layout) -> tuple[NDArray[np.int64], NDArray[np.int64]]:
    """The ring segments on which each bound segment lies, in fp64 on the layout: `(ring, side)`,
    two arrays (M, 2). Ruling P9: the point of a bound segment gets no velocity from its own
    segment; the reference says it as a rule ("the rings that share it give no velocity from
    it", `loads.loads`); the index is the exact form of the rule. Both engines skip the own
    segments by this index (`kernels.induced_velocity`, `skip`).

    The rule of `kernels.bound_core`: segment k of ring `seg_plus[m]` is the ring segment whose
    line is nearest to the middle of segment m; a bound segment with `seg_minus[m] >= 0` is
    also segment (k + 2) mod 4 of ring `seg_minus[m]`. With `seg_minus[m]` -1, column 1 is -1
    and -1. Joints do not change the indices."""
    ring = np.asarray(layout.corners, dtype=np.float64).reshape(-1, 4, 3)
    plus = np.asarray(layout.seg_plus, dtype=np.int64)
    minus = np.asarray(layout.seg_minus, dtype=np.int64)
    side = ring[:, [1, 2, 3, 0]] - ring
    middle = 0.5 * (np.asarray(layout.seg_start) + np.asarray(layout.seg_end))
    to_middle = middle[:, None, :] - ring[plus]
    along = np.sum(to_middle * side[plus], axis=-1)
    length_2 = np.sum(side[plus] ** 2, axis=-1)
    t = np.clip(np.divide(along, length_2, out=np.zeros_like(along), where=length_2 > 0.0),
                0.0, 1.0)
    gap = np.linalg.norm(to_middle - t[..., None] * side[plus], axis=-1)
    k = np.argmin(gap, axis=1)
    shared = minus >= 0
    own_ring = np.stack((plus, np.where(shared, minus, -1)), axis=1)
    own_side = np.stack((k, np.where(shared, (k + 2) % 4, -1)), axis=1)
    return own_ring, own_side


def own_image_segments(layout: Layout) -> tuple[NDArray[np.int64], NDArray[np.int64]]:
    """The ring segments whose image gives no velocity at the point of each bound segment:
    `(ring, side)`, two arrays (M, 2), those of `own_segments` for a chordwise segment of a strut
    and -1 for each other segment (rule "The own image of a strut segment" of
    `reference.loads`)."""
    ring, side = own_segments(layout)
    strut = np.asarray(layout.strut_parts, dtype=bool)[layout.ring_part[layout.seg_plus]]
    skip = (strut & np.asarray(layout.seg_chordwise, dtype=bool))[:, None]
    return np.where(skip, ring, -1), np.where(skip, side, -1)
