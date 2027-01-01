"""The cut of the lifting parts at the calm-water plane in the reference engine (free-surface
design 5.3, as amended on 2026-12-08: the wetted-span layout of the struts).

Sources:
- `walree1999`: the non-linear simulation varies the wetted length of the surface-piercing parts
  with the submergence (the lattice detail is not given); §4.5: only the submerged parts are
  considered.
- `young2003` §4.1: the zero form: the panels above the surface and the panels that the surface
  cuts get phi and dphi/dn = 0, with no new panels.
- `navalhydro1990` (Newman and Xu): with the negative image the spanwise lift is zero at the
  surface (its slope is not).

The depth of a point is `surface.depth` (positive in the water); a point is above the plane when
its depth is below 0. The cut reads each part on the uncut geometry of the step.

1. A part with no ring corner at depth > 0 is dry: each of its rings is dry.
2. A strut (`Layout.strut_parts`): its panel nodes are the nodes of its lattice
   (`Layout.lattice_of`, `LatticeMesh.nodes`) moved with the rigid motion that takes the rest
   corners of the part (`Layout.corners`) to its corners in the geometry (three corners give the
   two frames). The ring nodes of a snapped junction end are not a function of the panel nodes
   (`junctions.snap_joined_ends`), so the panel nodes do not come from the corners (a back-solve
   put the root-strip collocation of the MiniPOC front strut 7.6e-4 m off). No source
   (geometry). Cost if wrong: none for a rigid part; a part that bends between its corners is
   not modelled. An end line
   is in the water when each of its panel nodes and each of its ring nodes (the root line as it
   is: at a junction these are the snapped nodes) has depth > 0 (ruling of fix round 4 of task
   5: the root-line decision reads the snapped corners, so no root ring node of a laid-out strut
   is above the plane). The panel nodes are in the test too: the waterline of a station is
   found from its root panel node up, so that node must be in the water; on the MiniPOC front
   strut the snapped corners of stations 1 and 2 are 1.25 mm deeper than the quarter-chord
   shift of the panel nodes, so a root panel node can be above the plane with the snapped
   corner in the water. With a panel node above the
   plane and one end line in the water (the root; at a strut-foil junction it is the junction
   end; no source for the choice of the root, cost if wrong: a strut laid out from the wrong
   end), the strut gets the wetted-span layout (SOURCE `walree1999`, the wetted length varies
   with the submergence; the lattice detail has no source):
   - Along each chordwise station j (a column of panel nodes) the waterline `eta_w(j)` is the
     first place from the root where the depth changes sign. The depth is linear between two
     node lines on the piecewise-bilinear lattice surface, so the place is exact. A column with
     no such place has `eta_w(j)` at its top end.
   - The node line at `eta` (the node-line parameter `LatticeMesh.eta`) goes
     to `eta' = eta_root + (eta - eta_root) (eta_w(j) - eta_root) / (eta_top - eta_root)`. So
     the strut keeps its strip count and the relative spacing of its rest lattice, and the top
     node line lies on the plane. The new node is the point of the column at `eta'`, linear in
     `eta` between two node lines of the uncut geometry.
   - From the new nodes, the rules of the rest layout (`lattice`, `layout.layout`): the ring
     nodes and the collocation points, the corners, the trailing-edge nodes, the bound segments,
     the strip points and the panel areas. The root node line keeps the bits of the uncut
     geometry: the junction and its patch do not move.
   - The ring nodes of the root line are snapped (`junctions.snap_joined_ends`): they are not
     the quarter-chord shift of the root panel nodes (MiniPOC front strut: up to 1.25 mm along
     the span). So the ring nodes are laid out between the snapped root corner and the waterline
     (ruling (i) of fix round 3 of task 5): ring node (i, j) is the quarter-chord shift of the
     new node plus `c(i, j)` times the snap offset of station j (the snapped root ring node less
     the quarter-chord shift of the root panel node of the geometry). `w(eta')` is 1 on the root
     line, 0 from the next node line on, linear in `eta` between (the snap of the uncut ring
     nodes); `s` is the relative spacing of the rest lattice (0 on the root line, 1 on the top
     line); `c = w(eta') - s w(eta'_top)`. With the waterline in the root strip, `c = 1 - s`:
     the ring nodes of each station are on the line from the snapped root corner to the top
     ring node, with the relative spacing of the rest lattice. With `eta' = eta`, `c` is 0 off
     the root line (the uncut geometry); on the top line `c` is 0 (the plane). The trailing-edge
     nodes, the strip points and the panel areas do not move. No source for `c` (geometry).
   - The collocation point of a ring is the middle of its four new corners plus the offset of
     the uncut point from the middle of its uncut corners times the wet part of its column (the
     mean over the two stations of `(eta_w - eta_root) / (eta_top - eta_root)`). So it keeps its
     place in its ring, and it is the uncut point when the plane does not cut. SOURCE `katz1991`
     §12.3: the collocation point is at the centre of its panel (the scaling has no source,
     geometry). Before 2027-01-01 the point was the three-quarter-chord point of the new panel
     with its part of the snap. With a bend of the root line in the first panel that point moves
     from the middle of its ring by a length that does not fall with the strip width: on the POC
     front strut with 5 mm of wet span the points of three strips were out of their rings (place
     1.08 to 1.27 across the ring, 0.5 is the middle), the circulation was 48 m2/s and the strut
     force 1.14 MN for one step. The numbers below are of the rule before. Cost if wrong:
     MiniPOC front strut at pitch 2 degrees: the laid geometry moves up to 1.16 mm (corners) and
     1.22 mm (collocation points) against the layout from the lattice grid, and the strut force
     changes (0.104 against 0.104 N at a wet span of about 10 mm, 0.41 against 0.080 N at 3 mm,
     0.017 against 2.2 N at 1 mm, where the layout from the grid folded the root ring row).
     Method of the next numbers (measured, 2026-12-08): reference captive solve of the MiniPOC
     (`_captive` and `_root_pose` of `tests/solver/device/test_cut_twin.py`: U 6 m/s, pitch 2
     degrees, roll 0, "image"), strut force from `part_wrench` of `front_strut_port`, the grid
     layout by zero snap weights. The axis is the depth of the shallowest node of the root line
     of that strut (about its wet span). At 20, 10, 7, 5, 4, 3, 2 and 1 mm and 0.1 and 0.02 mm,
     the strut |F| is 0.499, 0.104, 0.133, 0.403, 0.263, 0.405, 0.187, 0.017, 0.021 and 0.019 N
     (the grid layout: 0.512, 0.104, 0.021, 0.043, 0.062, 0.080, 0.100, 2.247, 0.080 and 0.076
     N). A sweep in 0.1 mm steps from 5.5 to 3.5 mm shows a smooth swing of the strut Fz: -0.28
     N at 5.5 mm, -0.42 N at 4.7 mm, 0 between 4.2 and 4.1 mm, +0.48 N at 3.6 mm (largest strut
     |gamma| 0.0022 to 0.0098), so |F| goes to 0.48 N near the junction (the grid layout: Fz
     -0.03 to -0.06 N, smooth): the moved collocation point of the root strip is then 0.05 to
     0.06 mm from a bound segment of the front foil at the junction (0.44 to 0.51 mm with the
     grid layout). At the ride pose of the device twins the strut force
     changes by 4.6e-3 N of 17.8 N.
   - The normal of a new ring: the uncut normals of the rings of its chordwise row (the normals
     of the mean surface, `lattice`), linear in `eta` between the middles of two strips (the
     same value beyond the middle of an end strip), at the `eta'` of its collocation point, made
     unit. So with `eta' = eta` each ring keeps its normal. No source (geometry). Cost if
     wrong: the normal of a strut with twist or a curved span between two strip middles, an
     incidence error of the order of the change of the normal across one strip. The rule of
     `lattice` on the new nodes (a bilinear surface) is not used: on the MiniPOC front strut it
     differs from the uncut normals by up to 5.1e-3 rad, a jump when the strut top meets the
     plane.
   - The strip chord and the section mix of each strip stay those of the rest strip
     (`Layout.strip_chord_m`, the drag and lift tables): a stated limit, no source (ruling R7).
     Cost if wrong: on a tapered strut or a strut with more than one section (the kitefoil
     mast), the section drag, the lift tables and `c_l` read the chord and the section of the
     rest strip, not those at the laid-out place.
   A strut with a panel node above the plane and with its two end lines in the water, or with no
   end line in the water, gets the zero form of rule 3 and the health line `STRUT_CUTS_SURFACE`
   when a ring is dry (the text has no source). When the plane reaches the root line, the strut
   goes from the layout to the zero form (each ring dry): the force jumps. No source; cost if
   wrong: a jump of the strut force at the root line (on the kitefoil mast 3.3e-4 N at a wet
   span of 0.1 mm; on the MiniPOC the front foil is then at the plane, rule 8; level MiniPOC
   front strut: 0.177 N at a largest wet span of 6.5e-4 m, where the floor of rule 9 on the
   root ring nodes switches first). A strut with each
   panel node in the water is not cut, also when a corner of its last ring (a quarter panel
   behind the trailing edge) is above the plane (no source; cost if wrong: that corner is the
   start of the wake, not a lifting surface).
3. A part that is not a strut (a foil) with a ring corner above the plane: the zero form of
   `young2003` §4.1: each ring with a corner at depth < 0 is dry and no corner moves. The health
   line `FOIL_CUTS_SURFACE`: ventilation is not modelled (stage 8); a flight with a ventilation
   rule gives the line with its own text (`sim.ventilation.surface_lines`). The force jumps when
   a ring edge crosses the plane: a stated limit of this case, which is outside the model.
4. A dry ring gets an identity row, a zero column and a zero right side in the matrix
   (`dry_rows`), so it has the circulation 0 and the matrix keeps its size. The trailing-edge
   ring of a dry strip sheds wake rings of circulation 0. There is no area or thickness cut-off
   (the wet-span floor of rule 9 is the only floor).
5. `Cut.ring_wet`: the panel area of each ring at the step over `Layout.area_m2` (0 for a dry
   ring, 1 for a ring that is not cut). `Cut.strip_wet`: the same for the strip, the sum over
   its rings.
6. The velocity of a point of the lattice from the motion of the joints: `wet_geometry` puts the
   same parameters `(eta', j)` of a cut on another uncut geometry (the last step,
   `FlowState.moved`, which stays uncut); the difference over the time step is the velocity of
   that lattice point.
7. The new wake row of a laid-out strut starts at its new trailing-edge nodes; the older rows
   stay where they are (no source; a small kink in the wake when the waterline moves).
8. SOURCE `walree1999` chapter 4 ("Choice of computational method"): the linearization is
   permissible down to a submergence to chord ratio of h/c = 0.25, at least for steady flow at
   high Froude numbers. A part that is not a strut with a collocation point at a depth below
   0.25 of its mean chord (the strip chords weighted with the strip widths,
   `Layout.strip_chord_m`, `Layout.strip_width_m`) gives the health line `SHALLOW_PART`. A
   health line only: the solve does not change.
9. The wet span of a laid-out strut at a chordwise station is the length along the station from
   the root node to the waterline (`strut_wet_span`). A strut whose largest wet span is below
   `WET_SPAN_FLOOR` (1e-3) times its smallest rest strip width takes the zero form: each of its
   rings is dry (ruling R10). This is a numerical rule of conditioning, not physics: below about
   1e-5 m of wet span the laid-out solve is near-singular (kitefoil mast: circulation 2.3e3 at
   3e-6 m, 1.9e9 at 1e-6 m; rings about 1e-7 m wide and 0.025 m long next to their image; cause
   not examined). No source; it tunes no band of physics. Cost if wrong: a jump of the force at
   the switch equal to the force of the strut at that wet span (measured in the test file:
   kitefoil mast and MiniPOC front strut). In that state the foil at a strut-foil junction is
   also shallower than 0.25 chord, so `SHALLOW_PART` is on (rule 8). The same floor applies to
   each station (ruling of fix round 5 of task 5): a strut with a ring node of its root line
   (the snapped node at a junction) less deep than the floor also takes the zero form (each
   ring dry). Without it, at the switch of R3 a snapped root corner can be within round-off of
   the plane (5.6e-17 m on the MiniPOC front strut, level): the rings of that station have no
   height and lie on the plane with their images, and the craft force was 4.2e4 N. The same
   numerical rule of conditioning; no source, it tunes no band of physics. Cost if wrong: the
   switch of R3 moves by about the floor (MiniPOC front strut: 4.4e-5 m), with the jump of the
   strut force at the switch.

`cut` is a function of the uncut geometry of a step and the pose. The reference engine applies
it in phase `geometry` of a step, before phase `wake_advance` (`step.step`), and in the captive
solve (`simulator.captive_solve`), only when `free_surface` is not `"none"`.
"""

from __future__ import annotations

import dataclasses
from collections.abc import Sequence
from typing import NamedTuple

import numpy as np
from numpy.typing import NDArray

from hydrosandbox.health import HealthLine, Kind
from hydrosandbox.mesh.lattice import rings_and_collocation
from hydrosandbox.solver.layout import Geometry, Layout, read_only, side_segments
from hydrosandbox.solver.surface import Pose, depth

__all__ = [
    "FOIL_CUTS_SURFACE",
    "FOIL_CUTS_SURFACE_KIND",
    "PART_SHALLOW_KIND",
    "SHALLOW_PART",
    "STRUT_CUTS_SURFACE",
    "STRUT_CUTS_SURFACE_KIND",
    "WET_SPAN_FLOOR",
    "Cut",
    "Span",
    "cut",
    "cut_lines",
    "dry_rows",
    "strut_wet_span",
    "wet_geometry",
]

SHALLOW_PART = (
    "{names} is shallower than 0.25 chord: outside the linear free-surface model (walree1999)"
)
"""The health line of a step or a captive case in which a lifting part that is not a strut has a
collocation point at a depth below 0.25 of its mean chord (rule 8 of the module docstring).
`names`: the part names, joined by ", "."""
PART_SHALLOW_KIND = Kind("part_shallow")
"""The kind of `SHALLOW_PART`; the subject is the part names."""

FOIL_CUTS_SURFACE = "lifting foil {names} cuts the surface: ventilation is not modelled (stage 8)"
"""The health line of a step or a captive case in which a lifting part that is not a strut has a
dry ring (design 5.3, rule 3 of the module docstring). `names`: the part names, joined by
", "."""
FOIL_CUTS_SURFACE_KIND = Kind("foil_cuts_surface")
"""The kind of `FOIL_CUTS_SURFACE`; the subject is the part names."""

STRUT_CUTS_SURFACE = (
    "strut {names} cuts the surface with no single end in the water: its rings above the plane "
    "are left out (design 5.3)"
)
"""The health line of a step or a captive case in which a strut gets the zero form (rule 2 of the
module docstring) and has a dry ring. `names`: the part names, joined by ", ". The text has no
source (cost if wrong: none for the flow)."""
STRUT_CUTS_SURFACE_KIND = Kind("strut_cuts_surface")
"""The kind of `STRUT_CUTS_SURFACE`; the subject is the strut names."""


def cut_lines(foils_cut: Sequence[str], struts_cut: Sequence[str], shallow: Sequence[str]
              ) -> tuple[HealthLine, ...]:
    """The health lines of a cut (`Cut.foils_cut`, `Cut.struts_cut`, `Cut.shallow`, or the
    names that the Warp engine reads from its flags), in this order: `FOIL_CUTS_SURFACE`,
    `STRUT_CUTS_SURFACE`, `SHALLOW_PART`. A line comes only when it has a name. Its subject is
    the names in the order given, and the text joins them with ", ". No number."""
    lines = []
    for kind, template, names in ((FOIL_CUTS_SURFACE_KIND, FOIL_CUTS_SURFACE, foils_cut),
                                  (STRUT_CUTS_SURFACE_KIND, STRUT_CUTS_SURFACE, struts_cut),
                                  (PART_SHALLOW_KIND, SHALLOW_PART, shallow)):
        if names:
            lines.append(kind.line(template.format(names=", ".join(names)),
                                   subject=tuple(names)))
    return tuple(lines)


WET_SPAN_FLOOR = 1e-3
"""The least wet span of a laid-out strut over its smallest rest strip width (rule 9 of the module
docstring). A numerical rule of conditioning, no source (ruling R10)."""

SHALLOW_CHORDS = 0.25
"""The least submergence to chord ratio of the linear model (`walree1999` chapter 4; rule 8 of
the module docstring)."""


class Span(NamedTuple):
    """The wetted-span layout of one strut (rule 2 of the module docstring).

    - `part`: the index of the strut in `Layout.part_names`.
    - `root`: the index of the root node line, 0 or `n_span`.
    - `eta` (n_span + 1, n_chord + 1): the parameter `eta'` of each new panel node, node line by
      chordwise station. Read-only.
    """

    part: int
    root: int
    eta: NDArray[np.float64]


class Cut(NamedTuple):
    """The cut of the lifting parts at the calm-water plane at one step (module docstring). R
    rings, S strips.

    - `dry` (R,): True for a dry ring (rules 1 to 3).
    - `corners` (R, 4, 3), `collocation` (R, 3): those of `wet_geometry` at the geometry of the
      cut (a dry ring keeps its corners).
    - `strip_wet` (S,): the panel area of each strip over its rest area (rule 5).
    - `foils_cut`: the names of the parts that are not struts with a dry ring, in the order of
      `Layout.part_names`.
    - `struts_cut`: the names of the struts in the zero form with a dry ring.
    - `ring_wet` (R,): the panel area of each ring over its rest area (rule 5).
    - `spans`: the wetted-span layout of each strut that the plane crosses.
    - `shallow`: the names of the parts that are not struts with a collocation point at a depth
      below 0.25 of their mean chord (rule 8).

    The arrays are read-only.
    """

    dry: NDArray[np.bool_]
    corners: NDArray[np.float64]
    collocation: NDArray[np.float64]
    strip_wet: NDArray[np.float64]
    foils_cut: tuple[str, ...]
    struts_cut: tuple[str, ...]
    ring_wet: NDArray[np.float64]
    spans: tuple[Span, ...]
    shallow: tuple[str, ...]


class _Part(NamedTuple):
    """The places of one part in the flat arrays of a `Layout`."""

    rings: slice
    strips: slice
    n_span: int
    n_chord: int


def _part(layout: Layout, index: int) -> _Part:
    rings = np.flatnonzero(layout.ring_part == index)
    strips = np.flatnonzero(layout.strip_part == index)
    n_chord = int(layout.ring_chord_index[rings].max()) + 1
    return _Part(slice(int(rings[0]), int(rings[-1]) + 1),
                 slice(int(strips[0]), int(strips[-1]) + 1), len(strips), n_chord)


def _ring_grid(corners: NDArray[np.float64], part: _Part) -> NDArray[np.float64]:
    """The ring nodes (n_span + 1, n_chord + 1, 3) of `part` from the corners (R, 4, 3)."""
    n_span, n_chord = part.n_span, part.n_chord
    rows = corners[part.rings].reshape(n_span, n_chord, 4, 3)
    ring = np.empty((n_span + 1, n_chord + 1, 3))
    ring[:-1, :-1] = rows[:, :, 0]
    ring[-1, :-1] = rows[-1, :, 1]
    ring[:-1, -1] = rows[:, -1, 3]
    ring[-1, -1] = rows[-1, -1, 2]
    return ring


def _frame(ring: NDArray[np.float64]) -> NDArray[np.float64]:
    """An orthonormal frame (3, 3), the axes in columns, of three corners of a ring grid: the
    first corner to the corner at the other end of the span, and the first corner to the last
    corner of its chord."""
    first = ring[-1, 0] - ring[0, 0]
    first = first / np.linalg.norm(first)
    second = ring[0, -1] - ring[0, 0]
    second = second - (second @ first) * first
    second = second / np.linalg.norm(second)
    return np.stack((first, second, np.cross(first, second)), axis=1)


def _grids(
    layout: Layout, geometry: Geometry, index: int, part: _Part
) -> tuple[NDArray[np.float64], NDArray[np.float64]]:
    """The ring nodes and the panel nodes (n_span + 1, n_chord + 1, 3) of the part `index` at
    `geometry` (rule 2 of the module docstring)."""
    rest = _ring_grid(layout.corners, part)
    ring = _ring_grid(geometry.corners, part)
    turn = _frame(ring) @ _frame(rest).T
    nodes = np.asarray(layout.lattice_of(index).nodes) @ turn.T + (ring[0, 0] - turn @ rest[0, 0])
    return ring, nodes


def _span(
    eta: NDArray[np.float64], nodes: NDArray[np.float64], node_depth: NDArray[np.float64],
    root: int,
) -> tuple[NDArray[np.float64], NDArray[np.float64]]:
    """The parameter `eta'` (n_span + 1, n_chord + 1) of each new panel node from the node-line
    parameter `eta` (n_span + 1,), the uncut panel nodes, their depth and the root line (rule 2
    of the module docstring), and the wet span (n_chord + 1,) of each chordwise station, m: the
    length along the station from the root node to the waterline (rule 9)."""
    order = np.arange(len(eta)) if root == 0 else np.arange(len(eta))[::-1]
    e = eta[order]
    d = node_depth[order]
    above = d < 0.0
    crossed = np.any(above, axis=0)
    # The first node above the plane from the root (not the root: its line is in the water).
    after = np.maximum(np.argmax(above, axis=0), 1)
    columns = np.arange(d.shape[1])
    d0, d1 = d[after - 1, columns], d[after, columns]
    e0, e1 = e[after - 1], e[after]
    fraction = d0 / np.where(crossed, d0 - d1, 1.0)
    waterline = np.where(crossed, e0 + fraction * (e1 - e0), e[-1])
    ratio = (waterline - e[0]) / (e[-1] - e[0])
    side = np.linalg.norm(np.diff(nodes[order], axis=0), axis=-1)
    before = np.concatenate((np.zeros((1, side.shape[1])), np.cumsum(side, axis=0)))
    wet = np.where(crossed, before[after - 1, columns] + fraction * side[after - 1, columns],
                   before[-1])
    return eta[root] + (eta[:, None] - eta[root]) * ratio[None, :], wet


def _wet_ends(ring_depth: NDArray[np.float64], node_depth: NDArray[np.float64]) -> list[bool]:
    """For each end line (0, then n_span) of a strut: True when each of its ring nodes and each of
    its panel nodes has depth > 0 (rule 2 of the module docstring), from the depths
    (n_span + 1, n_chord + 1) of the ring nodes and of the panel nodes."""
    return [bool(np.all(ring_depth[line] > 0.0) and np.all(node_depth[line] > 0.0))
            for line in (0, len(node_depth) - 1)]


def strut_wet_span(layout: Layout, geometry: Geometry, index: int, pose: Pose) -> float:
    """The largest wet span over the chordwise stations of the strut `layout.part_names[index]`
    at `geometry` and `pose`, m (rule 9 of the module docstring): the length along each station
    from the root node to the waterline. 0.0 when no end line of the strut is in the water or
    when both are; the whole length of the longest station when no panel node is above the
    plane."""
    part = _part(layout, index)
    ring, nodes = _grids(layout, geometry, index, part)
    node_depth = depth(pose, nodes)
    ends = _wet_ends(depth(pose, ring), node_depth)
    if ends[0] == ends[1]:
        return 0.0
    root = 0 if ends[0] else part.n_span
    return float(np.max(_span(np.asarray(layout.lattice_of(index).eta), nodes, node_depth,
                              root)[1]))


def _snap_weights(
    eta: NDArray[np.float64], laid: NDArray[np.float64], root: int
) -> NDArray[np.float64]:
    """The weights (n_span + 1, n_chord + 1) of the snap offset of the root ring line on the
    ring nodes of a laid-out strut (rule 2 of the module docstring), from the node-line parameter
    `eta` (n_span + 1,) and the parameter `eta'` `laid` of the new panel nodes. `w(eta')` is 1 on
    the root line, 0 from the next node line on, linear between: the weight of the uncut ring
    nodes. The weight is `w(eta') - s w(eta'_top)`, with `s` the relative spacing of the rest
    lattice (0 on the root line, 1 on the top line)."""
    after = root - 1 if root == len(eta) - 1 else root + 1
    top = len(eta) - 1 - root
    w = np.clip((laid - eta[after]) / (eta[root] - eta[after]), 0.0, 1.0)
    s = (eta - eta[root]) / (eta[top] - eta[root])
    return w - s[:, None] * w[top][None, :]


def _wet_ratio(eta: NDArray[np.float64], laid: NDArray[np.float64], root: int
               ) -> NDArray[np.float64]:
    """The wet part (n_chord,) of each panel column of a laid-out strut: the mean over its two
    stations of `(eta'_top - eta_root) / (eta_top - eta_root)` (rule 2 of the module docstring),
    1 for a column that the plane does not cross."""
    top = len(eta) - 1 - root
    ratio = (laid[top] - eta[root]) / (eta[top] - eta[root])
    return 0.5 * (ratio[:-1] + ratio[1:])


class _Relaid(NamedTuple):
    """The rows of one laid-out strut (`_relaid`)."""

    corners: NDArray[np.float64]
    collocation: NDArray[np.float64]
    normals: NDArray[np.float64]
    te_nodes: NDArray[np.float64]
    strip_point: NDArray[np.float64]
    area: NDArray[np.float64]
    side_start: NDArray[np.float64]
    side_end: NDArray[np.float64]


def _relaid(layout: Layout, geometry: Geometry, span: Span) -> _Relaid:
    """The rows of the strut `span.part` at `geometry` with the wetted-span layout `span` (rule 2
    of the module docstring); `area` holds the panel areas, `side_start` and `side_end` the
    chordwise bound segments in the order of `Layout.seg_start`."""
    part = _part(layout, span.part)
    ring_old, nodes_old = _grids(layout, geometry, span.part, part)
    eta = np.asarray(layout.lattice_of(span.part).eta)
    k = np.clip(np.searchsorted(eta, span.eta, side="right") - 1, 0, len(eta) - 2)
    f = ((span.eta - eta[k]) / (eta[k + 1] - eta[k]))[..., None]
    columns = np.arange(nodes_old.shape[1])[None, :]
    nodes = (1.0 - f) * nodes_old[k, columns] + f * nodes_old[k + 1, columns]
    nodes[span.root] = nodes_old[span.root]
    ring, _ = rings_and_collocation(nodes)
    # The snap of the root ring line (rule 2): the part of the offset of the junction that each
    # ring node gets.
    snap = ring_old[span.root] - rings_and_collocation(nodes_old)[0][span.root]
    ring += _snap_weights(eta, span.eta, span.root)[..., None] * snap
    ring[span.root] = ring_old[span.root]
    corners = np.stack((ring[:-1, :-1], ring[1:, :-1], ring[1:, 1:], ring[:-1, 1:]), axis=2)
    # The place of each collocation point in its ring (rule 2): the uncut offset from the middle
    # of the four corners, made smaller with the wet part of the column.
    uncut_offset = (geometry.collocation[part.rings]
                    - geometry.corners[part.rings].mean(axis=1)).reshape(
                        part.n_span, part.n_chord, 3)
    ratio = _wet_ratio(eta, span.eta, span.root)
    collocation = corners.mean(axis=2) + ratio[None, :, None] * uncut_offset

    # The eta' of each collocation point: the middle of the 3/4-chord line of its panel.
    quarter = 0.25 * span.eta[:, :-1] + 0.75 * span.eta[:, 1:]
    at = 0.5 * (quarter[:-1] + quarter[1:])
    middle = 0.5 * (eta[:-1] + eta[1:])
    uncut = geometry.normals[part.rings].reshape(part.n_span, part.n_chord, 3)
    normals = np.empty_like(uncut)
    for j in range(part.n_chord):
        for x in range(3):
            normals[:, j, x] = np.interp(at[:, j], middle, uncut[:, j, x])
    normals = normals.reshape(-1, 3)
    normals /= np.linalg.norm(normals, axis=-1, keepdims=True)

    area = 0.5 * np.linalg.norm(np.cross(nodes[1:, 1:] - nodes[:-1, :-1],
                                         nodes[1:, :-1] - nodes[:-1, 1:]), axis=-1)
    front = 0.5 * (nodes[:-1, 0] + nodes[1:, 0])
    back = 0.5 * (nodes[:-1, -1] + nodes[1:, -1])
    start, end, _, _ = side_segments(nodes, ring, part.rings.start)
    return _Relaid(
        corners=corners.reshape(-1, 4, 3),
        collocation=collocation.reshape(-1, 3),
        normals=normals,
        te_nodes=np.stack((nodes[:-1, -1], nodes[1:, -1]), axis=1),
        strip_point=front + 0.25 * (back - front),
        area=area.reshape(-1),
        side_start=start,
        side_end=end,
    )


def _laid_out(
    layout: Layout, geometry: Geometry, spans: tuple[Span, ...]
) -> tuple[Geometry, list[NDArray[np.float64]]]:
    """`wet_geometry` with the spans `spans`, and the panel areas of each span."""
    if not spans:
        return geometry, []
    names = ("corners", "collocation", "normals", "normals_kinematic", "te_nodes", "seg_start",
             "seg_end", "strip_point")
    arrays = {name: np.array(getattr(geometry, name), dtype=np.float64) for name in names}
    areas = []
    for span in spans:
        part = _part(layout, span.part)
        new = _relaid(layout, geometry, span)
        areas.append(new.area)
        arrays["corners"][part.rings] = new.corners
        arrays["collocation"][part.rings] = new.collocation
        arrays["normals"][part.rings] = new.normals
        arrays["normals_kinematic"][part.rings] = new.normals
        arrays["te_nodes"][part.strips] = new.te_nodes
        arrays["strip_point"][part.strips] = new.strip_point
        arrays["seg_start"][part.rings] = new.corners[:, 0]
        arrays["seg_end"][part.rings] = new.corners[:, 1]
        side = np.flatnonzero(layout.seg_chordwise
                              & (layout.ring_part[layout.seg_plus] == span.part))
        arrays["seg_start"][side] = new.side_start
        arrays["seg_end"][side] = new.side_end
    laid = dataclasses.replace(
        geometry, **{name: read_only(value, np.float64) for name, value in arrays.items()})
    return laid, areas


def wet_geometry(layout: Layout, geometry: Geometry, made: Cut) -> Geometry:
    """`geometry` (an uncut geometry) with the wetted-span layout of the cut `made` (rules 2 and 6
    of the module docstring): the corners, the collocation points, the normals, the
    trailing-edge nodes, the bound segments and the strip points of each laid-out strut. The
    other rows keep their bits; a cut with no laid-out strut gives `geometry`. A strut has no
    flap, so its kinematic normals are its normals and its flap arms stay 0."""
    return _laid_out(layout, geometry, made.spans)[0]


def cut(layout: Layout, geometry: Geometry, pose: Pose) -> Cut:
    """The cut of the lifting parts of `layout` at `geometry` (the uncut geometry of a step,
    before the aft corners of the wake phase) by the calm-water plane of `pose` (module
    docstring)."""
    corner_depth = depth(pose, geometry.corners)
    dry = np.zeros(len(layout.ring_part), dtype=np.bool_)
    spans: list[Span] = []
    foils: list[str] = []
    struts: list[str] = []
    for index, name in enumerate(layout.part_names):
        part = _part(layout, index)
        part_depth = corner_depth[part.rings]
        strut = layout.strut_parts[index]
        if not np.any(part_depth > 0.0):
            dry[part.rings] = True
            if not strut:
                foils.append(name)
            continue
        above = np.any(part_depth < 0.0, axis=1)
        if strut:
            ring, nodes = _grids(layout, geometry, index, part)
            node_depth = depth(pose, nodes)
            if not np.any(node_depth < 0.0):
                continue
            ends = _wet_ends(depth(pose, ring), node_depth)
            if ends[0] != ends[1]:
                root = 0 if ends[0] else part.n_span
                eta, wet = _span(np.asarray(layout.lattice_of(index).eta), nodes, node_depth,
                                 root)
                floor = WET_SPAN_FLOOR * float(np.min(layout.strip_width_m[part.strips]))
                root_depth = float(np.min(depth(pose, ring[root])))
                if float(np.max(wet)) < floor or root_depth < floor:
                    dry[part.rings] = True
                    continue
                spans.append(Span(index, root, read_only(eta, np.float64)))
                continue
        if np.any(above):
            dry[part.rings] = above
            (struts if strut else foils).append(name)

    laid, areas = _laid_out(layout, geometry, tuple(spans))
    ring_wet = np.where(dry, 0.0, 1.0)
    for span, area in zip(spans, areas, strict=True):
        rows = _part(layout, span.part).rings
        ring_wet[rows] = area / layout.area_m2[rows]
    strips = len(layout.te_ring)
    weighted = np.bincount(layout.ring_strip, weights=layout.area_m2 * ring_wet,
                           minlength=strips)
    strip_wet = weighted / np.bincount(layout.ring_strip, weights=layout.area_m2,
                                       minlength=strips)
    collocation_depth = depth(pose, laid.collocation)
    shallow = []
    for index, name in enumerate(layout.part_names):
        if layout.strut_parts[index]:
            continue
        strips_of = layout.strip_part == index
        chord = np.average(layout.strip_chord_m[strips_of],
                           weights=layout.strip_width_m[strips_of])
        if np.any(collocation_depth[layout.ring_part == index] < SHALLOW_CHORDS * chord):
            shallow.append(name)
    return Cut(
        dry=read_only(dry, np.bool_),
        corners=laid.corners,
        collocation=laid.collocation,
        strip_wet=read_only(strip_wet, np.float64),
        foils_cut=tuple(foils),
        struts_cut=tuple(struts),
        ring_wet=read_only(ring_wet, np.float64),
        spans=tuple(spans),
        shallow=tuple(shallow),
    )


def dry_rows(matrix: NDArray[np.float64], dry: NDArray[np.bool_]) -> None:
    """Make the rows and the columns of the dry rings of `matrix` (R, R) in place an identity
    row and a zero column (design 5.3): with a zero right side the circulation of a dry ring is
    0 and it gives no velocity."""
    if not np.any(dry):
        return
    matrix[dry, :] = 0.0
    matrix[:, dry] = 0.0
    index = np.flatnonzero(dry)
    matrix[index, index] = 1.0
