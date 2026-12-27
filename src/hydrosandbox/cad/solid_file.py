"""The solid kind of shape: a lifting part cut from a solid of a STEP file (design 6.1; stage 3,
Task 8).

`hs.SolidFile(path, placement)` names a STEP file and its placement (`hs.Placement`).
`file.foil(name, solid, ...)` and `file.strut(name, solid, ...)` give a `hs.Foil` and a
`hs.Strut` with a shape source of kind `"solid_file"` (`SolidSource`). `solid` is the name of the
solid in the file (the name of its entity, `hydrosandbox.cad.kernel`, "Names of the shapes"); a
solid with no name is `"shape_<k>"`, with `k` its place in the file from 1 (the rule of the
reader of references). The names are checked at the first ask of the shape, not when the part is
made: the open of a file takes seconds (2.1 s for the kitefoil file).

The span axis. The cut planes are normal to one body axis, as the first pass of the CAD binding of
stage 2 (deleted in stage 3, Task 9): a foil goes along body +y (from port to starboard; its upper
side is -z), a strut along body +z (from its top down to its foot; its upper side is +y)
(`RULE_UPPER`). A solid whose box is longer along the other lateral body axis is refused. The
two end cuts are `inset_m` inside the two ends of the box of the solid along the span axis
(default: `END_INSET` of the extent at each end: a plane through a rounded tip cuts nothing).

The exact shape (`SolidShape`, `ruled` False):

- The first set: `FIRST_CUTS` cuts at equal steps of the span coordinate from the first end cut
  to the last (the seed steps of the loft, `hydrosandbox.mesh.loft.SEED_STEPS`, plus one).
- A cut is the section of the solid by the plane normal to the span axis (`CadSession.cut`): its
  leading edge, chord, twist and airfoil, by the rules of the session.
- `eta` is the fraction of the arc length of the line through the leading edges of the first set
  (a polyline). The span coordinate of an `eta` is linear in `eta` between two cuts of the first
  set. So `eta` is one measure for each reader: the cut at an `eta` is the cut at that span
  coordinate.
- `station(eta)` and each surface call cut the solid at each asked `eta` (a kept cut). The section
  plane of each station is normal to the span axis; the section points are the station rule of a
  section with no bend: `E + c [a (-X) + b u0]`, `u0 = (-X) x m`, with `m` the span axis
  (`hydrosandbox.definition.typed_shape`).
- `length_m`, `mean_chord_m` (the trapezoid rule on the first set), `stations` (the first set),
  `airfoils` (the airfoil of each cut of the first set, the linear mix between two), `elements`
  (one element with the name of the part) and `breaks` (none) need the first set only. So the
  readers with no mesh (`hs.describe`, the export, the flap readers, the element loads) cut at
  most the first set.
- `corners` is empty: no source gives a rule to find a corner of the planform from cuts (the
  turns of the polyline of the first set are not corners of the solid). A limit.
- The seam rule (ruling X17 of the fix round of Task 8). A plane within a few micrometres of a
  seam of the solid (a face edge across the span, for example where two halves meet) can give a
  loop that is not an airfoil. A cut at a place that the code chose (the first set, a middle of
  the tolerance rule) that is not an airfoil is made again at `c + d`, then at `c - d`
  (`SEAM_STEP`); when both fail too, it is refused with the place. The same retry takes the
  refusal of the session "a loop that is not closed" at a chosen place, the other kind that a
  seam gives (ruling X22). No other refusal of the session at the asked place is tried again: a
  plane that finds no loop (an end cut outside the solid: a retry could hide a wrong inset), two
  loops, a chord line more than 45 degrees from x. The key of the kept cut holds the asked place;
  its record holds the place that was cut, and the shape and the blend use that place (its
  `eta`; in the first set, the span coordinate of the plane). A cut at a place that a reader
  asks (a lattice line of `solid_cuts="lattice"`, `station(eta)`) is not moved: a cut there that
  is not an airfoil is refused with the place and the reason. The airfoil check runs before a
  cut is kept: a cut that is not an airfoil is never kept. Then the round-nose check
  (`ROUND_NOSE_AT`): a cut that is thinner at 0.05 of the chord than at 0.95 (its round, thick
  end is aft) is refused and not kept, also a cut read from a store. The likely cause is a
  placement whose forward axis points aft; a section that is truly thicker aft (a wedge, a blunt
  base) is refused too, with no way out (a stated limit).
- The seam rule cuts the middle of each interval that the tolerance rule measures, also when
  the interval is accepted. A seam that refuses the three tries at such a middle fails the build
  (a note: `d` is about 1e-4 m and the intervals are centimetres; three states of the kitefoil
  meet no such seam).
- Rule K0 near a seam: within about 5e-6 m of a seam the answer of the kernel at one place
  depends on the cuts made before it in the session (measured on the kitefoil stabiliser), so
  one key of a chosen cut can hold the cut at `c` or at `c + d` (or `c - d`) by the history of
  the session. The move `d` is about 1e-4 m, far inside the tolerance. Away from a seam a kept
  cut was the same, bit for bit, in a new and in a used session.
- A stated limit (M13 of the re-review): at a middle of the rule that the seam rule moved, the
  station of the blend is at the `eta` of the plane that was cut; the exact shape maps that `eta`
  back to a span coordinate that can differ from the plane by round-off and makes its own cut
  there, so the exact shape there is the blend station within round-off, not bit for bit.

The sampled shape (`SolidShape.sampled`, ruling W13 of the stage 3 plan):

- `solid_cuts="tolerance"` (the default): the blend (`SolidBlend`, `ruled` True). The blend is
  the straight blend of the chosen cuts, point to point and linear in `eta` (the typed rule with
  no mitre and no shear: every section plane is normal to the span axis). At each station the
  blend is the cut, bit for bit. It keeps the `eta` of the exact shape.
- The rule that chooses the cuts (rulings X16 and X22 of the fix rounds of Task 8) starts from
  the first set. The limit is `solid_tolerance` times the mean chord of the first set; the rule
  accepts at `RULE_SEEN` (0.75) times the limit. Each round cuts the middle of each pending
  interval of two neighbour cuts (a kept cut of a chosen place: the seam rule applies) and
  measures two things:
  - the surface distance: the largest exact distance (the kernel, `CadSession.distance_m`) from
    a point of the blend to the surface of the solid at three places of the interval
    (`RULE_PLACES`: the quarter, the middle and the three-quarter of its `eta`), 42 points a
    place (21 cosine-spaced `s` a side). It is one-sided: from the blend to the solid. A blend
    point outside the solid is seen at its distance; a blend point inside the solid is seen at
    its distance to the nearest surface, so a part of the solid outside the blend at the thin
    trailing edge (a chord of the solid that is longer than the blend's) is seen only as the
    local half thickness.
  - the edge distance: the distance of the leading-edge point and of the trailing-edge point of
    the middle cut from the two ends of the chord line of the blend at the same `eta` (the
    straight blend of the leading edges and of the trailing edges of the two neighbours). It
    sees a change of the chord in both directions, in full at the middle; a kink of the chord
    law at the fraction `f` of the interval is seen at `1 / (2 max(f, 1 - f))` of its size.
  The interval is accepted when both are within `RULE_SEEN` x the limit; else the middle cut is
  a station and the two halves are measured again (the cuts are kept and not made again). More
  than `CUTS_MOST` added cuts, or an interval narrower than `NARROWEST` still above, is refused
  with the place.
- The margin `RULE_SEEN` (0.75, a bound of the method, not physics). One kink of the solid
  inside an interval makes a hat of the miss of the blend: the miss falls linearly from its top
  at the kink (the fraction `f` of the interval) to 0 at each end: at the place `g` it is `g / f`
  of the top for `g <= f` and `(1 - g) / (1 - f)` for `g >= f`. The largest of the three places
  (`g` = 1/4, 1/2, 3/4) is at least 0.75 of the top (0.75 at `f` = 1/3 and 2/3, and as `f` goes
  to 0 or 1). So an interval
  whose surface distance is within 0.75 x the limit has one kink within the limit, and that
  kink passes the gate.
- What the rule promises: at the three places of each interval of the chosen cuts the blend is
  within 0.75 x the limit from the solid, and at the middle of each interval the two chord ends
  of the blend are within 0.75 x the limit of the cut. What it does not promise: two kinks in one
  interval; a feature between its places; a part of the solid outside the blend at the trailing
  edge away from the middle (the edge distance sees a chord kink between 1/3 and 2/3 of the
  interval at 0.75 or more of its size, nearer an end at 0.5 or more). So a chord of the solid
  that is longer than the blend's at the trailing edge, with its kink nearer a cut than 1/3 of
  the interval, can pass the rule with an edge miss up to 1.5 x the limit, and the gate does not
  see it.
- The gate (design 6.1, the gate `source_distance` of the mesh): when the blend is made, the
  largest exact distance from the blend to the solid at `GATE_PLACES` equal steps of `eta`, 42
  points a place, and the `eta` where it is, are measured one time and kept in the record of the
  blend (`SolidBlend.source_distance_m`, `source_distance_eta`). The mesh reports it against the
  whole limit (`solid_tolerance` times the mean chord of the first set). A stated limit: it is
  one-sided, as the surface distance of the rule. It cannot see a part of the solid outside the
  blend at the trailing edge (a chord of the solid longer than the blend's shows as the local
  half thickness), and a feature of the solid narrower than one step of the gate (1/199 of the
  span) can be missed. A failure of the gate means a feature outside the model of the margin:
  two kinks in one interval, a feature between the places of the rule, a seam.
- The cut planes: a stated choice (ruling X18 of the fix round of Task 8), a deviation from the
  words "a solid of a STEP file with its binding" of design 6.1 and from the inventory of stage
  3 (C.4: the two-pass cut of the binding). The GEOMETRY of each cut and of the blend is in
  planes normal to the span axis: one rule, no iteration, and the gate measures the blend against
  the solid. The two-pass cut of the binding (the plane of the station rule, one repeat, the
  guard `LE_MOVE` 1e-4 of the chord) does not settle on the cuts that the rule chooses on the
  kitefoil: the leading edge still moves by 1.97e-4 of the chord at the wing tip (station 36 of
  37) and 1.99e-4 at the stabiliser tip (station 0 of 25); on the first set of 9 it settles.
- A plane normal to the span axis cuts a part whose leading-edge line turns away from that axis
  (a tip that bends down) at a slant: the airfoil of that cut is thicker (by about 1 / cos of
  the slant) than the section that a strip of the model reads. So the AIRFOIL that the drag
  readers read (`SolidBlend.airfoils`, `SolidBlend.airfoil`) is the strip section of each
  station of the blend (ruling X18): the loop of one more cut, by the plane through the leading
  edge of the station normal to the lateral direction `m_k` of the station rule of the stations
  of the blend (the direction that the blend itself uses between the neighbour stations), read
  by the inverse of the station rule of the CAD binding (the height divided by `sigma_k`, the
  shear `kappa_k` taken out), one pass, no repeat. The frames and the inverse are the code of
  `_frames` and `_inverse` of the CAD binding of stage 2: `station_frames` of the typed shape,
  and `_inverse` of this module (a copy; the binding is deleted in stage 3, Task 9). Only its
  unit-chord points are taken; the leading edge, the chord, the twist and the loop of the
  surface stay those of the cut normal to the span axis. Each is a kept cut (key part
  `"strip"`). The plane of a strip section turns with the neighbour stations, so another set of
  cuts (another `solid_tolerance`, rule or `BLEND_VERSION`) gives other strip airfoils and so
  other drag tables (measured: 8.1e-5 in thickness ratio at the stabiliser tip of the kitefoil
  between the fix rounds 1 and 2 of Task 8). The exact shape (`solid_cuts="lattice"`) has no
  strip sections: its `airfoils` are the cuts of the first set, normal to the span axis (a
  stated limit of `"lattice"`).
- `solid_cuts="lattice"`: the exact shape itself (ruling X3), which cuts at each `eta` that a
  reader asks: the lattice lines, the places of the junction search and of the loft. Good only
  for a solid that cuts fast (`hs.Solve`).

Kept results (design 6.7, rule K0). All the geometry of the cuts is in the turned frame of the
file: the axes of the placement against the body axes, with no move (`at_m` 0). The keys hold no
`at_m`, so a move of the placement makes no new cut; `at_m` is added to each point that a shape
gives. A turn of the placement makes new cuts (the reading of a section uses body -X). Each key
holds `CUT_VERSION` (a version by hand) and the SHA-256 of the file.

- the read (kind `"solid_read"`): the names and the solid table (box, volume, faces); key: the
  SHA-256, the axes, the unit;
- a cut (kind `"solid_cut"`): the points, the leading and the trailing edge, the chord, the
  twist and the place that was cut (`"cut_m"`); key: the SHA-256, the solid name, the axes, the
  unit, the span axis, the asked span coordinate of the plane in the turned frame, the samples of
  a cut, `DENSE_POINTS`, `SEAM_STEP`;
- a strip section (kind `"solid_cut"`): the unit-chord points of its airfoil; key: the SHA-256,
  the solid name, the axes, the unit, `"strip"`, the leading edge of the station in the turned
  frame, `m_k`, `u0_k`, `sigma_k`, `kappa_k`, the samples of a cut, `DENSE_POINTS`,
  `_LE_PASSES`;
- a blend (kind `"solid_blend"`): the chosen span coordinates and their `eta` (each cut is kept
  apart), the rule distance, the gate distance and the count of the added cuts; key: that of a
  cut with no coordinate, `BLEND_VERSION`, the two end cuts, `FIRST_CUTS` and `solid_tolerance`
  (the resolved sampling), and `CUTS_MOST`, `NARROWEST`, `_S_STEPS`, `RULE_PLACES`,
  `GATE_PLACES`.

They are kept in the memory of the process (`KEPT_FILES` files, each with all its results) and,
when the caller gives a store (`hs.mesh(..., store=...)`, `Shape.sampled`), in the store
(`hydrosandbox.store.ON_DISK` holds the three kinds). A second mesh in one process cuts nothing;
a second process with a store of the same folder does not open the file. The kernel session is
opened at the first result that is not kept; the memory of the process keeps it open (one file
at a time: the file opened last), so the parts of one file share one open (M6 of the fix round
of Task 8); no shape holds it, and `forget` closes it. A cut near a seam of a solid can depend on
the cuts made before it in one session (measured on the kitefoil stabiliser within 5e-6 m of its
seam; cause not shown); a cut farther from a seam was the same, bit for bit, in a new and in a
used session.
"""

from __future__ import annotations

import dataclasses
import itertools
import math
import os
from collections import OrderedDict
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from functools import cached_property
from pathlib import Path
from types import MappingProxyType
from typing import Any, ClassVar, Self

import numpy as np
from numpy.typing import ArrayLike, NDArray

from hydrosandbox._checks import check_real, owner_text, refused
from hydrosandbox._site import absolute_path, caller_folder, caller_site, files_from_hint
from hydrosandbox.axes import Axes, axes_of, has_mark
from hydrosandbox.cad.session import (
    DENSE_POINTS,
    CadSession,
    SectionLoop,
    SolidInfo,
    open_step,
    section_of,
)
from hydrosandbox.definition.airfoil import Airfoil
from hydrosandbox.definition.parts import Flap, Foil, Joint, Mount, Strut
from hydrosandbox.definition.shape import (
    AirfoilRun,
    Break,
    Corner,
    Element,
    Sampling,
    Shape,
    Station,
)
from hydrosandbox.definition.source import ShapeSource
from hydrosandbox.definition.typed_shape import StationFrames, station_frames
from hydrosandbox.errors import InvalidDefinition, InvalidGeometry, UnknownKeys, nearest
from hydrosandbox.mesh.loft import SEED_STEPS
from hydrosandbox.placement import Placement
from hydrosandbox.store import Kept, Store, file_hash, key_of

__all__ = ["BLEND_VERSION", "CUTS_MOST", "CUT_VERSION", "END_INSET", "FIRST_CUTS",
           "GATE_PLACES", "KEPT_FILES", "NARROWEST", "RULE_PLACES", "RULE_SEEN", "SEAM_STEP",
           "SolidBlend",
           "SolidFile", "SolidShape", "SolidSource", "forget", "kernel_counts"]

CUT_VERSION = 2
"""The version by hand of the maker of a cut and a first set (design 6.6): it is in the key of
each kept result of this module. Raise it when a change of the code changes a kept cut, also a
change of the rules of `CadSession.cut` and `hydrosandbox.cad.session.section_of` (another module:
no key holds their code), and of the frames and the inverse of the station rule that the strip
sections read (`station_frames` of the typed shape, `_inverse`). The
version of the kernel (OCP) is in no key, as for the reference reads. 2: the airfoil check before
the keep, the seam rule (`SEAM_STEP`), `cut_m` in the record, the strip sections."""

SEAM_STEP = 3e-4
"""The seam rule (ruling X17 of the fix round of Task 8), as a fraction of the extent of the box of
the solid along the span axis: a cut at a place that the code chose (the first set, a middle of
the tolerance rule) that is not an airfoil is made again at `c + d`, then at `c - d`, with
`d = SEAM_STEP x extent`. Measured on the kitefoil stabiliser (extent 0.342 m; its two halves
meet at a seam on the plane of symmetry): a cut 1.4e-6 m from the seam is not an airfoil; in a
session that made other cuts, cuts from 4e-6 m on one side to 5e-6 m on the other fail; 1e-5 m
from the default middle cut passes in each state seen. `d` is 1.03e-4 m there: 10 times the
smallest offset that passes. The same retry takes the refusal "a loop that is not closed" (ruling
X22: the other kind that the seam gives). Within about 5e-6 m of a seam a chosen cut is a
function of its key only up to the move `d` (module docstring, rule K0). A first setting of a
robustness rule of the kernel use, not physics."""

BLEND_VERSION = 2
"""The version by hand of the maker of a blend: the tolerance rule and the gate measure (design
6.6). Only the key of a blend holds it, so a raise makes the blends again and keeps the cuts. 2:
the edge distance at the middle, the margin `RULE_SEEN`, the `eta` of the gate distance."""

END_INSET = 0.005
"""The default distance of each end cut inside its end of the box of the solid, as a fraction of
the extent of the box along the span axis. The value of the CAD binding of the kitefoil of
stage 2 (`END_STATION_INSET` of its deleted `define.py`, from `WING_STATION_INSET` of
hydrosandbox2): a plane through a rounded tip cuts nothing. A first setting, not physics."""

ROUND_NOSE_AT = (0.05, 0.95)
"""The two chord fractions of the round-nose check of a cut (`SolidShape._cut`): the thickness
at the first must not be below the thickness at the second. The trailing edge of a cut is its aft
end by body x, so a placement whose forward axis points aft gives airfoils that are thick at the
trailing edge. A wedge section (thick aft) is refused by the same rule. A placement that turns
the craft upside down is not found: the shape cannot tell it (a stabiliser can be inverted on
purpose). The constant and the check of the CAD binding of stage 2 (`ROUND_NOSE_AT` of its
deleted `cad/binding.py`, step 5), moved: first setting of a guard, not physics."""

FIRST_CUTS = SEED_STEPS + 1
"""The cuts of the first set: the seed steps of the loft (`SEED_STEPS`, Task 4: the rule checks
the middle of each interval only, so the intervals start narrow) plus one."""

CUTS_MOST = 200
"""The most cuts that the tolerance rule adds to the first set of one part. A guard on the time
(a cut of the kitefoil takes 57 to 133 ms), not physics."""

NARROWEST = 1e-6
"""An interval of `eta` narrower than this that is still above the limit is a jump of the solid:
the tolerance rule refuses it with the place (as `hydrosandbox.mesh.loft.JUMP_ETA`)."""

KEPT_FILES = 16
"""The files whose results the memory of the process keeps; each file keeps all its results. A
stated deviation from design 6.7 ("at most 16 keys for each kind"): one part needs more keys of
one kind than that (the kitefoil front wing keeps 110 cuts: the first set, the middle of each
interval that the rule measured, the strip sections), so 16 keys for each kind would drop the
cuts of a part while the part is made, and a second mesh of a new craft object in one process
would cut again. A kept cut or strip section is about 4 kB (200 points); the kitefoil file keeps
216 of them and 3 blends (about 0.9 MB), and one part keeps at most about `FIRST_CUTS` + 3 x
(`FIRST_CUTS` + `CUTS_MOST`) cuts (each added cut: a station, a strip section and the middles of
its two halves). The cuts that a shape object holds
(`SolidShape._cuts`) and the keys of one file in the memory are not bounded by count: in
`"lattice"` they grow with each place that a reader asks, and each `solid_tolerance` and each
axes adds its own keys."""

SAMPLES = 200
"""The points of a cut (`CadSession.cut`, its default)."""

_S_STEPS = 20
"""The chordwise steps of each side where the tolerance rule and the gate measure the blend:
cosine-spaced `s` from 0 (the leading edge) to 1 (the trailing edge), 21 places a side, 42
points a place."""

RULE_PLACES = (0.25, 0.5, 0.75)
"""The places inside an interval of two neighbour cuts (fractions of its `eta`) where the
tolerance rule measures the distance of the blend to the solid (ruling X16 of the fix round of
Task 8)."""

RULE_SEEN = 0.75
"""The rule accepts an interval when its measured distances are within this fraction of the limit
(ruling X22): the smallest fraction of one kink between the three `RULE_PLACES` that they see
(module docstring). A bound of the method, not physics. The gate keeps the whole limit."""

GATE_PLACES = 200
"""The places of the gate measure: equal steps of `eta` from 0 to 1 (the set of the measure of the
kitefoil of Task 8). They are not the places of the rule (`RULE_PLACES` of each interval); the two
sets share the two ends, where the blend is the cut."""


def _cosine_s() -> NDArray[np.float64]:
    s = 0.5 * (1.0 - np.cos(np.pi * np.arange(_S_STEPS + 1) / _S_STEPS))
    s[-1] = 1.0
    s.setflags(write=False)
    return s


_S = _cosine_s()

_SAME_DISTANCE_M = 1e-9
"""Two ends of the leading-edge line at one distance from the plane y = 0 (ruling W10)."""

_SAME_COORDINATE_M = 1e-12
"""A body coordinate outside an end cut by less than this (m) is at the end cut (`eta_at`): the
round-off of the move by `at_m`."""

_SPAN_M = 1e-9
"""A flap range `span_m` that ends beyond the end of the part by less than this (m) ends at the
end. Round-off only."""

READ_KIND = "solid_read"
CUT_KIND = "solid_cut"
BLEND_KIND = "solid_blend"

_X = np.array([1.0, 0.0, 0.0])
_X.setflags(write=False)

_SPAN_OF_KIND = MappingProxyType({"foil": "+y", "strut": "+z"})
"""The span axis of each kind of part (module docstring)."""

LATERAL_AXES = MappingProxyType({"+y": (0.0, 1.0, 0.0), "+z": (0.0, 0.0, 1.0)})
"""The unit vector of each span axis: the lateral direction `m` of each cut."""

RULE_UPPER = MappingProxyType({"+y": (0.0, 0.0, -1.0), "+z": (0.0, 1.0, 0.0)})
"""The upper side `u0 = (-X) x m` of a section with no twist, for each span axis (the station
rule, `hydrosandbox.definition.typed_shape`; the same as `RULE_UPPER` of the CAD binding of
stage 2)."""

_AXIS_INDEX = MappingProxyType({"+y": 1, "+z": 2})


def _read_only(values: ArrayLike) -> NDArray[np.float64]:
    array = np.array(values, dtype=np.float64)
    array.setflags(write=False)
    return array


def _vec3(values: NDArray[np.float64]) -> tuple[float, float, float]:
    return (float(values[0]), float(values[1]), float(values[2]))


def _seam_kind(error: InvalidGeometry | InvalidDefinition) -> bool:
    """True for a refusal of the session that a seam of the solid gives (ruling X22, I4): "a
    loop that is not closed" (`hydrosandbox.cad.session._chain`, its data holds `"vertex"`).
    Not a plane that finds no loop (`loops` 0: it could hide a wrong inset), two loops, or a
    chord line more than 45 degrees from x (a wrong placement)."""
    return isinstance(error, InvalidGeometry) and "vertex" in error.data


# The strip sections (ruling X18 of the fix round of Task 8). The function below is the code of
# `_inverse` of the CAD binding of stage 2 (one pass; the binding is deleted in stage 3, Task 9).
# The frames come from `station_frames` of the typed shape (ruling X22).

_LE_PASSES = 4
"""The most passes of the leading-edge search of `_inverse`. Two are enough; more means a fault
(the rule of the CAD binding of stage 2)."""


def _inverse(loop: SectionLoop, frames: StationFrames, k: int, name: str) -> Airfoil:
    """The airfoil of station k whose station curve is the loop: the inverse of the station rule
    (the CAD binding of stage 2, module docstring). A point of the loop has `alpha` along -X and
    `beta` along `u0_k` from a point `R` of the loop; `beta' = beta / sigma_k`, `alpha' = alpha -
    kappa_k beta'`; `section_of` of the changed loop gives the unit-chord points. `R` is the
    leading edge of the changed loop (found in two passes)."""
    points = loop.loop_m
    back = np.array([-1.0, 0.0, 0.0])
    u0, sigma, kappa = frames.u0[k], float(frames.sigma[k]), float(frames.kappa[k])
    cut = section_of(loop, upper=_vec3(u0), samples=SAMPLES)
    start = np.array(cut.leading_edge_m)
    edge = start
    for _ in range(_LE_PASSES):
        beta = (points - edge) @ u0 / sigma
        alpha = (points - edge) @ back - kappa * beta
        changed = edge + alpha[:, None] * back + beta[:, None] * u0
        plain = section_of(SectionLoop(_vec3(edge), _vec3(frames.m[k]), changed, loop.joints),
                           upper=_vec3(u0), samples=SAMPLES)
        i = int(np.argmin(np.linalg.norm(changed - np.array(plain.leading_edge_m), axis=1)))
        if np.array_equal(points[i], edge):
            return Airfoil.from_points(name, plain.xy)
        edge = points[i]
    raise InvalidGeometry(
        f"the leading edge of the section does not settle after {_LE_PASSES} passes (from "
        f"{_vec3(start)} to {_vec3(edge)})",
        data={"start_m": _vec3(start), "last_m": _vec3(edge)},
    )


# The memory of the process and the counts of the kernel calls


class _Memory:
    """The kept results of the process, by file (the SHA-256) and by kind and key, for at most
    `KEPT_FILES` files (the file asked last is kept), the open kernel session of one file (the
    file opened last: the parts of one file share one open, M6 of the fix round of Task 8), and
    the counts of the kernel work (`kernel_counts`). The one object of the module that changes:
    the memory of design 6.7, as the read of a `.foil` file is kept in the cache of
    `hydrosandbox.importers.foil_file`."""

    def __init__(self) -> None:
        self.files: OrderedDict[str, dict[tuple[str, str], Kept]] = OrderedDict()
        self.counts = {"open": 0, "read": 0, "cut": 0, "blend": 0}
        self.session: tuple[tuple[str, tuple[str, ...], str], CadSession] | None = None

    def open_session(self, key: tuple[str, tuple[str, ...], str]) -> CadSession | None:
        """The open session of the file and frame `key` (SHA-256, axes, unit), or None."""
        if self.session is not None and self.session[0] == key:
            return self.session[1]
        return None

    def keep_session(self, key: tuple[str, tuple[str, ...], str], session: CadSession) -> None:
        """Keep `session` open for the next call; close the session that it replaces."""
        self.close_session()
        self.session = (key, session)

    def close_session(self) -> None:
        if self.session is not None:
            self.session[1].close()
            self.session = None

    def get(self, sha256: str, kind: str, key: str) -> Kept | None:
        group = self.files.get(sha256)
        if group is None:
            return None
        self.files.move_to_end(sha256)
        return group.get((kind, key))

    def put(self, sha256: str, kind: str, key: str, kept: Kept) -> None:
        group = self.files.setdefault(sha256, {})
        self.files.move_to_end(sha256)
        group[(kind, key)] = kept
        while len(self.files) > KEPT_FILES:
            self.files.popitem(last=False)


_MEMORY = _Memory()


def kernel_counts() -> dict[str, int]:
    """The kernel work of this module in this process: the files opened (`"open"`), the reads of
    the solid table (`"read"`), the cuts of the solid by a plane (`"cut"`: the cuts normal to
    the span axis, the tries of the seam rule and the strip sections), and the blends whose cuts
    the tolerance rule chose (`"blend"`: no kernel work of its own). A kept result adds
    nothing."""
    return dict(_MEMORY.counts)


def forget() -> None:
    """Forget the kept results of the memory of the process (a store keeps its own) and close
    its open kernel session."""
    _MEMORY.files.clear()
    _MEMORY.close_session()


class _Keeper:
    """The memory of the process and the store of the caller (or None), for one file."""

    def __init__(self, sha256: str, store: Store | None) -> None:
        self.sha256 = sha256
        self.store = store

    def get(self, kind: str, key: str) -> Kept | None:
        """The kept result: from the memory, else from the store. A result of the memory that
        the store does not keep is put in the store too."""
        kept = _MEMORY.get(self.sha256, kind, key)
        if kept is None:
            if self.store is not None:
                kept = self.store.get(kind, key)
                if kept is not None:
                    _MEMORY.put(self.sha256, kind, key, kept)
            return kept
        if self.store is not None and self.store.get(kind, key) is None:
            self.store.put(kind, key, kept.arrays, kept.record)
        return kept

    def put(self, kind: str, key: str, arrays: Mapping[str, NDArray[Any]],
            record: Mapping[str, Any]) -> Kept:
        """Keep a result in the memory and in the store."""
        kept = (Store() if self.store is None else self.store).put(kind, key, arrays, record)
        _MEMORY.put(self.sha256, kind, key, kept)
        return kept


# The source


def _inset(owner: str, value: object, site: str) -> tuple[float, float] | None:
    if value is None:
        return None
    if isinstance(value, str) or not isinstance(value, Sequence) or len(value) != 2:
        raise refused(owner, f"inset_m={value!r}: give two distances in metres (the end at eta "
                      "0, the end at eta 1) or None", site, field="inset_m")
    items = tuple(check_real(owner, "inset_m", item, site) for item in value)
    if any(item < 0.0 for item in items):
        raise refused(owner, f"inset_m={items}: a distance below 0", site, field="inset_m")
    return (items[0], items[1])


@dataclass(frozen=True)
class SolidSource(ShapeSource, kind="solid_file"):
    """The shape source of a part cut from a solid of a STEP file (ruling W6).

    - `path`, `sha256`: the path of the file as the craft file wrote it, the SHA-256 of its bytes.
    - `solid`: the name of the solid in the file (module docstring).
    - `at_m`, `axes`, `unit`: the placement of the file (`placement`).
    - `inset_m`: the distances of the two end cuts inside the ends of the box of the solid along
      the span axis (m), in the order of `eta`: the end at `eta` 0 first (the low end of the body
      span axis: port for a foil, the top for a strut), then the end at `eta` 1, whatever the
      axes of the craft file. None: `END_INSET` of the extent at each end.
    - `located`: where the bytes were read (an absolute path). Not in equality, the hash, the
      document or an id. A source from a document gets it from the folder that
      `hs.Project.load` gives (`files_from`); with no folder it is empty: `path` from the
      current folder.
    - `declared_at`: the declaration site (`ShapeSource`).

    `placement` is the placement made from the three fields with the site of the source, so it
    has the mark of the turn when the source has it: a source that a craft in other axes turned
    (`to_body_axes` turns the placement one time, `Placement.turned`), and a source that the
    reader of a craft document in other axes marked, hold a placement against the body axes. A
    source with no mark (a craft in body axes) holds the placement as the craft file wrote it,
    which is then against the body axes too.

    The document holds `path`, `sha256` and the values `solid`, `at_m`, `axes`, `unit`, and
    `inset_m` when it is given.
    """

    path: str
    sha256: str
    solid: str
    at_m: tuple[float, float, float] = (0.0, 0.0, 0.0)
    axes: Axes = Axes.BODY
    unit: str = "m"
    inset_m: tuple[float, float] | None = None
    located: str = field(default="", compare=False, repr=False)
    declared_at: str = field(default_factory=caller_site, compare=False, repr=False,
                             kw_only=True)

    def __post_init__(self) -> None:
        site = self.declared_at
        owner = "the STEP solid source"
        if not isinstance(self.path, str) or not self.path:
            raise refused(owner, f"path={self.path!r} is not a path", site, field="path")
        if not isinstance(self.sha256, str) or len(self.sha256) != 64 or any(
                ch not in "0123456789abcdef" for ch in self.sha256):
            raise refused(owner, f"sha256={self.sha256!r} is not 64 hex digits", site,
                          field="sha256")
        if not isinstance(self.solid, str) or not self.solid:
            raise refused(owner, f"solid={self.solid!r} is not the name of a solid", site,
                          field="solid")
        made = Placement(self.at_m, self.axes, self.unit, declared_at=site)
        object.__setattr__(self, "at_m", made.at_m)
        object.__setattr__(self, "axes", made.axes)
        object.__setattr__(self, "inset_m", _inset(owner, self.inset_m, site))
        if not isinstance(self.located, str):
            raise refused(owner, f"located={self.located!r} is not a path", site,
                          field="located")

    @property
    def placement(self) -> Placement:
        """The placement of the file, with the site of this source (class docstring)."""
        return Placement(self.at_m, self.axes, self.unit, declared_at=self.declared_at)

    def values(self) -> Mapping[str, Any]:
        """The solid, the placement and the inset, as plain data."""
        values: dict[str, Any] = {"solid": self.solid, "at_m": list(self.at_m),
                                  "axes": list(self.axes), "unit": self.unit}
        if self.inset_m is not None:
            values["inset_m"] = list(self.inset_m)
        return values

    @classmethod
    def from_document(cls, path: str, sha256: str, values: Mapping[str, Any]) -> Self:
        """The source of a document. Refuses an unknown key and a missing one."""
        known = ("solid", "at_m", "axes", "unit", "inset_m")
        unknown = sorted(key for key in values if key not in known)
        missing = [key for key in known[:4] if key not in values]
        if unknown or missing:
            raise InvalidDefinition(
                f"the STEP solid source document has the unknown key(s) {unknown} and lacks "
                f"{missing}; its keys are {', '.join(known)} (inset_m when given)",
                data={"unknown": unknown, "missing": missing},
            )
        at_m, words, inset = values["at_m"], values["axes"], values.get("inset_m")
        return cls(path, sha256, values["solid"],
                   tuple(at_m) if isinstance(at_m, list) else at_m,
                   axes_of(tuple(words)) if isinstance(words, list | tuple) else words,
                   values["unit"], tuple(inset) if isinstance(inset, list) else inset)

    def shape(self, owner: str, name: str, declared_at: str) -> Shape:
        """The exact shape of the part (`SolidShape`). The span axis comes from the kind of the
        part: a foil along body +y, a strut along body +z (module docstring)."""
        kind = owner.split(" ", 1)[0]
        if kind not in _SPAN_OF_KIND:
            raise refused(owner, "a STEP solid source makes a foil or a strut", declared_at,
                          field="source")
        return SolidShape(self, owner, name, declared_at, _SPAN_OF_KIND[kind])

    def to_body_axes(self, axes: Axes) -> SolidSource:
        """This source with its placement turned from the axes of the craft file `axes` to the
        body axes, one time (`Placement.turned`)."""
        turned = self.placement.turned(axes)
        return dataclasses.replace(self, at_m=turned.at_m, axes=turned.axes)

    def flap_hinge(self, shape: Shape, eta: tuple[float, float]) -> float:
        """Refused: a solid has no hinge (give `hinge_x_over_c`)."""
        raise InvalidDefinition(
            "it has no hinge_x_over_c; a solid has no hinge to give: give hinge_x_over_c",
            data={"field": "flaps"},
        )

    def flap_range(
        self, shape: Shape, span_m: tuple[tuple[str, tuple[float, float]], ...]
    ) -> tuple[float, float]:
        """The `eta` range of `span_m` (`SolidShape.span_range`, ruling W10)."""
        if not isinstance(shape, SolidShape):
            raise InvalidDefinition(
                f"the STEP solid source got a shape of kind {type(shape).__name__}",
                data={"kind": type(shape).__name__})
        return shape.span_range(span_m)

    def file(self) -> str:
        """The absolute path of the file (`located`, else `path` from the current folder)."""
        return self.located or absolute_path(self.path, None)


# The file


class SolidFile:
    """A STEP file with solids, placed on a craft: `hs.SolidFile(path, placement)`.

    - `path`: the path of the file. A relative path is from the folder of the Python file that
      calls `hs.SolidFile` (as `hs.FoilFile`); the document holds the path as it is written.
    - `placement`: where the file is (`hs.Placement`, against the axes of the craft file; None:
      `hs.Placement()`). A placement with the mark of a turn is refused.

    Making it reads the bytes for their SHA-256 and does no kernel work: the names of the solids
    are checked at the first ask of a shape (module docstring). `foil` and `strut` give the
    parts.
    """

    def __init__(self, path: str | os.PathLike[str], placement: Placement | None = None) -> None:
        site = caller_site()
        owner = "hs.SolidFile"
        if not isinstance(path, str | os.PathLike) or not os.fspath(path):
            raise refused(owner, f"path={path!r} is not a path", site, field="path")
        written = os.fspath(path)
        located = absolute_path(written, caller_folder())
        if not Path(located).is_file():
            raise refused(owner, f"there is no file at {written!r} ({located})", site,
                          path=written, located=located)
        if placement is None:
            placement = Placement(declared_at=site)
        if not isinstance(placement, Placement):  # pyright: ignore[reportUnnecessaryIsInstance]
            raise refused(owner, f"placement is {type(placement).__name__}, give hs.Placement",
                          site, field="placement")
        if has_mark(placement.declared_at):
            raise refused(owner, "the placement is against the body axes already (a turned "
                          "placement); give the placement as the craft file writes it", site,
                          field="placement")
        self._path = written
        self._located = located
        self._placement = placement
        self._sha256 = file_hash(Path(located))
        self.declared_at = site

    @property
    def path(self) -> str:
        """The path as it is written."""
        return self._path

    @property
    def placement(self) -> Placement:
        """The placement of the file."""
        return self._placement

    @property
    def sha256(self) -> str:
        """The SHA-256 of the bytes of the file."""
        return self._sha256

    def __repr__(self) -> str:
        return f"SolidFile({self._path!r}, {self._placement})"

    def foil(
        self,
        name: str,
        solid: str,
        *,
        flaps: Sequence[Flap] = (),
        on: Joint | Mount | None = None,
        ends_on: Mapping[str, Foil | Strut] | None = None,
        end_gap_m: Mapping[str, float] | None = None,
        inset_m: tuple[float, float] | None = None,
    ) -> Foil:
        """A foil cut from the solid `solid`, along body +y (from port to starboard). A flap must
        give its hinge (`hinge_x_over_c`): a solid has no hinge. `inset_m`: the distances (m) of
        the two end cuts inside the ends of the box of the solid, in the order of `eta`: the
        port end (body y low) first, then the starboard end, also in a craft file whose axes
        put starboard the other way (module docstring). `ends_on` and `end_gap_m`: as for
        `hs.Foil`."""
        site = caller_site()
        owner = owner_text("foil", str(name))
        for flap in flaps:
            if isinstance(flap, Flap) and flap.hinge_x_over_c is None:
                raise refused(owner, f"the flap {flap.name!r} has no hinge_x_over_c; a solid has "
                              "no hinge to give: give hinge_x_over_c", site, field="flaps",
                              flap=flap.name)
        source = self._source(owner, solid, inset_m, site)
        return Foil(name, source=source, flaps=tuple(flaps), on=on, ends_on=ends_on,
                    end_gap_m=end_gap_m, declared_at=site)

    def strut(
        self,
        name: str,
        solid: str,
        *,
        on: Joint | Mount | None = None,
        ends_on: Mapping[str, Foil | Strut] | None = None,
        end_gap_m: Mapping[str, float] | None = None,
        faired_ends: tuple[str, ...] = (),
        inset_m: tuple[float, float] | None = None,
    ) -> Strut:
        """A strut cut from the solid `solid`, along body +z (from its top down to its foot).
        `inset_m`: the distances (m) of the two end cuts inside the ends of the box of the
        solid, in the order of `eta`: the top end (body z low) first, then the foot end.
        `ends_on`, `end_gap_m` and `faired_ends`: as for `hs.Strut`."""
        site = caller_site()
        source = self._source(owner_text("strut", str(name)), solid, inset_m, site)
        return Strut(name, source=source, on=on, ends_on=ends_on, end_gap_m=end_gap_m,
                     faired_ends=faired_ends, declared_at=site)

    def _source(self, owner: str, solid: object, inset_m: object, site: str) -> SolidSource:
        if not isinstance(solid, str) or not solid:
            raise refused(owner, f"solid={solid!r}: give the name of a solid of the file", site,
                          field="solid")
        place = self._placement
        return SolidSource(self._path, self._sha256, solid, place.at_m, place.axes, place.unit,
                           _inset(owner, inset_m, site), located=self._located,
                           declared_at=site)


# The cuts


@dataclass(frozen=True, eq=False)
class _Cut:
    """A cut in the turned frame (module docstring): the span coordinate `c` of the plane that
    was cut (the place asked, or the place of the seam rule: `SEAM_STEP`), the leading edge and
    the trailing edge (3,), the chord, the twist, the airfoil, and the arrays and the record of
    the kept result (to keep it again)."""

    c: float
    le: NDArray[np.float64]
    te: NDArray[np.float64]
    chord_m: float
    twist_rad: float
    airfoil: Airfoil
    arrays: dict[str, NDArray[Any]]
    record: dict[str, Any]


@dataclass(frozen=True, eq=False)
class _First:
    """The first set: the span coordinates of the planes that were cut, the span coordinates that
    the first set asked (the keys of the kept cuts; they differ where the seam rule moved a cut),
    their `eta`, their cuts, the length of the line through the leading edges and the mean
    chord."""

    c: NDArray[np.float64]
    asked: NDArray[np.float64]
    eta: NDArray[np.float64]
    cuts: tuple[_Cut, ...]
    length_m: float
    mean_chord_m: float


class _Cutter:
    """The keeper of the kept results (the memory and the store of the caller) and the kernel
    session of a shape: the session of the file in the turned frame is opened at the first
    result that is not kept, and the memory keeps it open for the next call (one file at a time;
    `forget` closes it)."""

    def __init__(self, shape: SolidShape, store: Store | None) -> None:
        self.shape = shape
        self.keeper = _Keeper(shape.source.sha256, store)

    def session(self) -> CadSession:
        shape = self.shape
        source = shape.source
        key = (source.sha256, tuple(source.axes), source.unit)
        session = _MEMORY.open_session(key)
        if session is None:
            frame = Placement((0.0, 0.0, 0.0), source.axes, source.unit,
                              declared_at=shape.declared_at)
            file = source.file()
            if not Path(file).is_file():
                raise refused(shape.owner, f"the STEP file {source.path}: there is no file at "
                              f"{file}{files_from_hint(source.path, file)}", shape.declared_at,
                              field="source", path=source.path, located=file)
            session = open_step(file, frame, declared_at=shape.declared_at)
            _MEMORY.counts["open"] += 1
            if session.source.sha256 != source.sha256:
                session.close()
                raise refused(shape.owner, f"the STEP file {source.path} changed: the SHA-256 "
                              f"of its bytes is {session.source.sha256}, not {source.sha256}",
                              shape.declared_at, field="source")
            _MEMORY.keep_session(key, session)
        return session


class SolidShape(Shape):
    """The exact shape of a part cut from a solid (module docstring).

    Making it computes nothing. The first set is made at the first ask of a member that needs it
    and kept; each cut is kept (module docstring). A geometry error (a name that is not a solid
    of the file, a cut with no loop or with two, a solid along the wrong axis, a cut whose round
    end is aft: `ROUND_NOSE_AT`) is raised by the first call that needs it, with the declaration
    site of the part.

    `sampled` gives the blend (`"tolerance"`) or this shape (`"lattice"`). The extra members:
    `span_axis`, `coordinate_at(eta)` and `eta_at(coordinate_m)` (the body coordinate of the cut
    plane along the span axis, and back), `span_range` (the flap readers).
    """

    ruled: ClassVar[bool] = False

    def __init__(self, source: SolidSource, owner: str, name: str, declared_at: str,
                 span: str, *, store: Store | None = None) -> None:
        super().__init__(owner, declared_at)
        self.source = source
        self.name = name
        self.span_axis = span
        self._store = store
        self._cuts: dict[float, _Cut] = {}
        self._blends: dict[float, tuple[SolidBlend, Kept]] = {}

    def __getstate__(self) -> dict[str, object]:
        """The state for `pickle` and `copy`: the source, the owner, the name, the site, the
        span axis and the first set when it is made (plain arrays and airfoils). No kernel
        session and no store."""
        state: dict[str, object] = {"source": self.source, "owner": self.owner, "name": self.name,
                                    "declared_at": self.declared_at, "span_axis": self.span_axis}
        if "_first" in self.__dict__:
            state["_first"] = self.__dict__["_first"]
        return state

    def __setstate__(self, state: dict[str, object]) -> None:
        vars(self).update(state)
        self._store = None
        self._cuts = {}
        self._blends = {}

    def __repr__(self) -> str:
        return f"SolidShape({self.owner}, {self.source.solid!r})"

    # The frame of the cuts

    @property
    def _axis(self) -> NDArray[np.float64]:
        return np.array(LATERAL_AXES[self.span_axis], dtype=np.float64)

    @property
    def _upper(self) -> NDArray[np.float64]:
        return np.array(RULE_UPPER[self.span_axis], dtype=np.float64)

    @property
    def _at_m(self) -> NDArray[np.float64]:
        return np.array(self.source.at_m, dtype=np.float64)

    def _frame_key(self) -> list[Any]:
        source = self.source
        return [CUT_VERSION, source.sha256, list(source.axes), source.unit]

    def _cutter(self, store: Store | None = None) -> _Cutter:
        return _Cutter(self, store if store is not None else self._store)

    def _read(self, cutter: _Cutter) -> Kept:
        key = key_of(READ_KIND, *self._frame_key())
        kept = cutter.keeper.get(READ_KIND, key)
        if kept is None:
            session = cutter.session()
            rows = [[*row.bbox_min_m, *row.bbox_max_m, row.volume_m3, row.faces]
                    for row in session.solids()]
            _MEMORY.counts["read"] += 1
            kept = cutter.keeper.put(READ_KIND, key, {},
                                     {"names": list(session.solid_names()), "rows": rows})
        return kept

    def _row(self, cutter: _Cutter) -> SolidInfo:
        """The row of the solid of this part in the solid table, in the turned frame."""
        record = self._read(cutter).record
        names = [name or f"shape_{k + 1}" for k, name in enumerate(record["names"])]
        wanted = self.source.solid
        found = [k for k, name in enumerate(names) if name == wanted]
        if not found:
            near = nearest(wanted, names)
            hint = f"; did you mean {near}?" if near is not None else ""
            raise UnknownKeys(
                f"{self.owner}: the file {self.source.path} has no solid {wanted!r}{hint} "
                f"(solids: {', '.join(map(repr, names))}), declared at {self.declared_at}",
                data={"owner": self.owner, "unknown": [wanted], "nearest": near,
                      "known": names, "site": self.declared_at},
            )
        if len(found) > 1:
            raise refused(self.owner, f"the file {self.source.path} has {len(found)} solids "
                          f"named {wanted!r} (places {[k + 1 for k in found]}): a name must "
                          "name one solid", self.declared_at, field="solid")
        k = found[0]
        row = [float(value) for value in record["rows"][k]]
        return SolidInfo(k, (row[0], row[1], row[2]), (row[3], row[4], row[5]), row[6],
                         int(row[7]), declared_at=self.declared_at)

    def _ends(self, row: SolidInfo) -> tuple[float, float]:
        """The span coordinates of the two end cuts in the turned frame. Refuses a solid whose box
        is longer along the other lateral axis, and end cuts that do not leave a span."""
        i = _AXIS_INDEX[self.span_axis]
        extent = row.extent_m
        other = 3 - i
        if extent[i] < extent[other]:
            raise refused(
                self.owner,
                f"the box of the solid {self.source.solid!r} is {extent[i]:.4g} m along body "
                f"{'yz'[i - 1]} and {extent[other]:.4g} m along body {'yz'[other - 1]}: a "
                f"{self.owner.split(' ')[0]} goes along body {self.span_axis} (a foil along +y, "
                "a strut along +z); check the placement",
                self.declared_at, field="source", extent_m=list(extent))
        inset = self.source.inset_m
        if inset is None:
            inset = (END_INSET * extent[i], END_INSET * extent[i])
        start, end = row.bbox_min_m[i] + inset[0], row.bbox_max_m[i] - inset[1]
        if not start < end:
            raise refused(self.owner, f"inset_m={inset} leaves no span of the solid (extent "
                          f"{extent[i]:.6g} m)", self.declared_at, field="inset_m")
        return start, end

    def _cut_key(self, c: float) -> str:
        return key_of(CUT_KIND, *self._frame_key(), self.source.solid, self.span_axis, float(c),
                      SAMPLES, DENSE_POINTS, SEAM_STEP)

    def _cut(self, cutter: _Cutter, c: float, name: str, *, chosen: bool = False,
             middle: bool = False) -> _Cut:
        """The kept cut asked at the span coordinate `c` (turned frame), else a new one.

        `chosen`: the code chose the place (the first set, a middle of the tolerance rule). A cut
        there that is not an airfoil is made again at `c + d`, then at `c - d` (`SEAM_STEP`);
        `middle`: a middle of the tolerance rule (its refusal gives the advice of a smaller
        `solid_tolerance`, which moves the middles and not the first set);
        the key holds the asked place, the record the place that was cut (`"cut_m"`). A place
        that a reader asked (`chosen` False: a lattice line, `station(eta)`) is not moved: a cut
        that is not an airfoil there is refused with the place and the reason, and so is a kept
        cut whose plane the seam rule moved."""
        known = self._cuts.get(c)
        key = self._cut_key(c)
        kept = cutter.keeper.get(CUT_KIND, key)
        if known is not None:
            if kept is None:  # the memory let it go: keep it again
                cutter.keeper.put(CUT_KIND, key, known.arrays, known.record)
        else:
            if kept is None:
                kept = self._made_cut(cutter, c, name, chosen, key, middle=middle)
            cut_m = float(kept.record["cut_m"])
            airfoil = Airfoil.from_points(name, kept.arrays["xy"])  # checked before the keep
            self._round_nose(airfoil, cut_m)  # also a cut of a store of before the check
            known = _Cut(cut_m, _read_only(kept.arrays["le"]), _read_only(kept.arrays["te"]),
                         float(kept.record["chord_m"]), float(kept.record["twist_rad"]), airfoil,
                         dict(kept.arrays), dict(kept.record))
            self._cuts[c] = known
        if known.c != c and not chosen:
            raise self._not_airfoil(c, f"the seam rule cut it at {self._body(known.c):.9g} m",
                                    chosen=False)
        return known

    def _body(self, c: float) -> float:
        """The body coordinate along the span axis of the plane at `c` (turned frame)."""
        return float(c) + self.source.at_m[_AXIS_INDEX[self.span_axis]]

    def _not_airfoil(self, c: float, why: str, *, chosen: bool, middle: bool = False,
                     data: Mapping[str, Any] | None = None) -> InvalidGeometry:
        """The refusal of a cut that is not an airfoil (`_cut`). Only a middle of the tolerance
        rule (`middle`) gets the advice of other settings: they move the middles, not the cuts of
        the first set."""
        where = self._body(c)
        if chosen:
            hint = ("the seam rule tried the places that SEAM_STEP gives too. A plane within a "
                    "few micrometres of a seam of the solid (a face edge across the span, for "
                    "example where two halves meet) can give such a loop. Look at the solid at "
                    "this place" + ("; a smaller solid_tolerance or solid_cuts=\"lattice\" cuts "
                                    "at other places" if middle else ""))
        else:
            hint = ("a place that a reader asks (a lattice line of solid_cuts=\"lattice\", "
                    "station(eta)) is not moved: the line is at its eta. A plane within a few "
                    "micrometres of a seam of the solid can give such a loop. Look at the solid "
                    "at this place; solid_cuts=\"tolerance\" moves its cuts off a seam")
        return InvalidGeometry(
            f"{self.owner}: the cut of the solid {self.source.solid!r} at body "
            f"{self.span_axis[1]} = {where:.9g} m is not an airfoil ({why}). {hint}",
            data={**(data or {}), "part": self.name, "coordinate_m": where})

    def _round_nose(self, airfoil: Airfoil, c: float) -> None:
        """Refuse the airfoil of the cut at `c` (turned frame) when it is thinner at
        `ROUND_NOSE_AT[0]` of the chord than at `ROUND_NOSE_AT[1]`: its round, thick end is aft.
        The data holds no `"vertex"`, so the seam rule does not take this refusal
        (`_seam_kind`)."""
        fore, aft = (float(v) for v in airfoil.thickness(np.array(ROUND_NOSE_AT)))
        if fore >= aft:
            return
        source = self.source
        axes = source.axes
        where = self._body(c)
        raise InvalidGeometry(
            f"{self.owner}: the cut of the solid {source.solid!r} of {source.path} at body "
            f"{self.span_axis[1]} = {where:.9g} m is thinner at {ROUND_NOSE_AT[0]:g} of the chord "
            f"({fore:.4g} of the chord) than at {ROUND_NOSE_AT[1]:g} ({aft:.4g}): its round, "
            "thick end is aft. The likely cause is the forward axis of the placement of the "
            f"file (against the body axes: forward={axes.forward!r}, starboard="
            f"{axes.starboard!r}, down={axes.down!r}): it points aft. Check the axes of the "
            "hs.Placement of the hs.SolidFile (and the axes= of the craft): give the axis of the "
            f"file that points forward. Declared at {self.declared_at}",
            data={"part": self.name, "solid": source.solid, "coordinate_m": where,
                  "thickness_fore": fore, "thickness_aft": aft,
                  "chord_fractions": list(ROUND_NOSE_AT),
                  "axes": {"forward": axes.forward, "starboard": axes.starboard,
                           "down": axes.down, "at_m": list(source.at_m)},
                  "site": self.declared_at})

    def _made_cut(self, cutter: _Cutter, c: float, name: str, chosen: bool, key: str, *,
                  middle: bool = False) -> Kept:
        """Cut the solid at `c`, and for a chosen place at `c + d`, then `c - d` when the cut is
        not an airfoil or the session refuses it as "a loop that is not closed" (`_seam_kind`;
        `_cut`); keep the first cut that is an airfoil. Each other refusal of the session at the
        asked place (no loop, two loops, a chord line more than 45 degrees from x) is not tried
        again."""
        row = self._row(cutter)
        session = cutter.session()
        axis = self._axis
        step = SEAM_STEP * row.extent_m[_AXIS_INDEX[self.span_axis]]
        places = (c, c + step, c - step) if chosen else (c,)
        reasons: list[str] = []
        data: dict[str, Any] = {}
        for place in places:
            point = (float(place * axis[0]), float(place * axis[1]), float(place * axis[2]))
            try:
                made = session.cut(row.index, point, tuple(axis), upper=tuple(self._upper),
                                   samples=SAMPLES)
            except (InvalidGeometry, InvalidDefinition) as error:
                _MEMORY.counts["cut"] += 1
                if place == c and not (chosen and _seam_kind(error)):
                    raise type(error)(
                        f"{self.owner}: the cut of the solid {self.source.solid!r} at "
                        f"{self.span_axis} {c:.9g} m (turned frame of the file): {error.message}",
                        data={**error.data, "part": self.name, "coordinate_m": float(c)},
                    ) from None
                reasons.append(f"at {self._body(place):.9g} m: {error.message}")
                continue
            _MEMORY.counts["cut"] += 1
            try:
                airfoil = Airfoil.from_points(name, made.xy)
            except InvalidGeometry as error:
                reasons.append(f"at {self._body(place):.9g} m: {error.message}")
                data = dict(error.data)
                continue
            self._round_nose(airfoil, float(place))  # a refusal, not a retry: not kept
            return cutter.keeper.put(
                CUT_KIND, key,
                {"xy": made.xy, "le": np.array(made.leading_edge_m),
                 "te": np.array(made.trailing_edge_m)},
                {"chord_m": made.chord_m, "twist_rad": made.twist_rad, "te_gap": made.te_gap,
                 "cut_m": float(place)})
        raise self._not_airfoil(c, "; ".join(reasons), chosen=chosen, middle=middle,
                                data=data)

    # The first set

    @cached_property
    def _first(self) -> _First:
        return self._first_set(self._cutter())

    def _first_set(self, cutter: _Cutter) -> _First:
        if "_first" in self.__dict__:
            if cutter.keeper.store is not None:  # the store keeps them too
                for c in self.__dict__["_first"].asked:
                    cutter.keeper.get(CUT_KIND, self._cut_key(float(c)))
                cutter.keeper.get(READ_KIND, key_of(READ_KIND, *self._frame_key()))
            return self.__dict__["_first"]
        start, end = self._ends(self._row(cutter))
        steps = np.arange(FIRST_CUTS) / (FIRST_CUTS - 1)
        asked = start + steps * (end - start)
        asked[0], asked[-1] = start, end
        cuts = tuple(self._cut(cutter, float(value), f"{self.name} first {k}", chosen=True)
                     for k, value in enumerate(asked))
        c = np.array([cut.c for cut in cuts])
        edges = np.array([cut.le for cut in cuts])
        lengths = np.linalg.norm(np.diff(edges, axis=0), axis=1)
        total = float(np.sum(lengths))
        eta = np.concatenate(([0.0], np.cumsum(lengths) / total))
        eta[-1] = 1.0
        if not (np.all(np.diff(eta) > 0.0) and np.all(np.diff(c) > 0.0)):
            raise refused(self.owner, "two cuts of the first set have one leading edge, or the "
                          "seam rule moved a cut past its neighbour", self.declared_at,
                          field="source")
        chords = np.array([cut.chord_m for cut in cuts])
        mean = float(np.sum(np.diff(eta) * 0.5 * (chords[:-1] + chords[1:])))
        first = _First(_read_only(c), _read_only(asked), _read_only(eta), cuts, total, mean)
        vars(self)["_first"] = first
        return first

    def _c_of(self, eta: NDArray[np.float64]) -> NDArray[np.float64]:
        first = self._first
        return np.interp(eta, first.eta, first.c)

    def _at(self, eta: NDArray[np.float64], cutter: _Cutter | None = None) -> list[_Cut]:
        """The cut at each `eta` (kept or new): the cuts of the first set at its stations. With
        no `cutter`, one cutter for the first set and the cuts."""
        if cutter is None:
            cutter = self._cutter()
        first = self._first_set(cutter)
        c = self._c_of(eta)
        index = np.searchsorted(first.eta, eta)
        found: list[_Cut] = []
        missing = [k for k, value in enumerate(eta)
                   if not (index[k] < first.eta.size and first.eta[index[k]] == value)]
        made: dict[float, _Cut] = {}
        for k in missing:
            value = float(c[k])
            if value not in made:
                made[value] = self._cut(cutter, value, f"{self.name} eta {eta[k]:.6f}")
        for k, value in enumerate(eta):
            if index[k] < first.eta.size and first.eta[index[k]] == value:
                found.append(first.cuts[int(index[k])])
            else:
                found.append(made[float(c[k])])
        return found

    # The members of a shape

    @property
    def length_m(self) -> float:
        """The length of the line through the leading edges of the first set."""
        return self._first.length_m

    @property
    def mean_chord_m(self) -> float:
        """The mean chord over `eta`: the trapezoid rule on the cuts of the first set."""
        return self._first.mean_chord_m

    @property
    def stations(self) -> NDArray[np.float64]:
        """The `eta` of the first set. Read-only."""
        return self._first.eta

    @property
    def corners(self) -> tuple[Corner, ...]:
        """None: no rule finds a corner of the solid from its cuts (module docstring)."""
        return ()

    @property
    def airfoils(self) -> tuple[AirfoilRun, ...]:
        """One run for each pair of neighbour cuts of the first set, with their airfoils (the
        linear mix of the drag tables between two cuts)."""
        first = self._first
        return tuple(AirfoilRun(float(first.eta[k]), float(first.eta[k + 1]),
                                first.cuts[k].airfoil, first.cuts[k + 1].airfoil)
                     for k in range(first.eta.size - 1))

    @property
    def elements(self) -> tuple[Element, ...]:
        """One element with the name of the part (a solid has no element names, design 6.4)."""
        return (Element(self.name, 0.0, 1.0),)

    @property
    def breaks(self) -> tuple[Break, ...]:
        """None: one element."""
        return ()

    def _geometry(self, cuts: Sequence[_Cut]) -> tuple[
        NDArray[np.float64], NDArray[np.float64], NDArray[np.float64]
    ]:
        le = np.array([cut.le for cut in cuts]) + self._at_m
        return (le, np.array([cut.chord_m for cut in cuts]),
                np.array([cut.twist_rad for cut in cuts]))

    def _points(self, le: NDArray[np.float64], chord: NDArray[np.float64],
                twist: NDArray[np.float64], x: NDArray[np.float64],
                y: NDArray[np.float64]) -> NDArray[np.float64]:
        """`E + c [a (-X) + b u0]` (e, p, 3), `a = x cos + y sin`, `b = y cos - x sin`."""
        cos, sin = np.cos(twist)[:, None], np.sin(twist)[:, None]
        a = x * cos + y * sin
        b = y * cos - x * sin
        shape = a[:, :, None] * -_X + b[:, :, None] * self._upper
        return le[:, None, :] + chord[:, None, None] * shape

    def mean_surface(
        self, eta: ArrayLike, x_over_c: ArrayLike
    ) -> tuple[NDArray[np.float64], NDArray[np.float64]]:
        """The nodes of the mean surface `(e, x, 3)` of the cut at each `eta` and the upper vector
        `sin(tw) (-X) + cos(tw) u0` `(e, 3)`."""
        site = caller_site()
        values = self._fractions("eta", eta, site)
        x = self._fractions("x_over_c", x_over_c, site)
        cuts = self._at(values)
        le, chord, twist = self._geometry(cuts)
        camber = np.array([cut.airfoil.camber(x) for cut in cuts]).reshape(values.size, x.size)
        nodes = self._points(le, chord, twist, np.broadcast_to(x, camber.shape), camber)
        upper = np.sin(twist)[:, None] * -_X + np.cos(twist)[:, None] * self._upper
        return nodes, upper

    def surface(
        self, eta: ArrayLike, s: ArrayLike
    ) -> tuple[NDArray[np.float64], NDArray[np.float64]]:
        """The upper and the lower surface `(e, s, 3)` of the cut at each `eta`, at
        `x = x_le + s (1 - x_le)` of its airfoil (as the typed shape)."""
        site = caller_site()
        values = self._fractions("eta", eta, site)
        fraction = self._fractions("s", s, site)
        return self._surfaces(self._at(values), fraction)

    def _surfaces(self, cuts: Sequence[_Cut], fraction: NDArray[np.float64]) -> tuple[
        NDArray[np.float64], NDArray[np.float64]
    ]:
        le, chord, twist = self._geometry(cuts)
        x = np.array([fraction + cut.airfoil.upper[0][0] * (1.0 - fraction) for cut in cuts])
        x = x.reshape(len(cuts), fraction.size)
        upper = np.array([cut.airfoil.surface(x[k], "upper") for k, cut in enumerate(cuts)])
        lower = np.array([cut.airfoil.surface(x[k], "lower") for k, cut in enumerate(cuts)])
        return (self._points(le, chord, twist, x, upper.reshape(x.shape)),
                self._points(le, chord, twist, x, lower.reshape(x.shape)))

    def chord_line(self, eta: ArrayLike, fraction: float) -> NDArray[np.float64]:
        """`E + fraction c d` at each `eta` `(e, 3)`, with `d` the chord direction of the cut."""
        values = self._fractions("eta", eta, caller_site())
        le, chord, twist = self._geometry(self._at(values))
        return self._points(le, chord, twist, np.full((values.size, 1), float(fraction)),
                            np.zeros((values.size, 1)))[:, 0]

    def station(self, eta: float) -> Station:
        """The frame of the cut at `eta`: the leading edge, the chord, the twist, the span axis
        as the lateral direction, and the chord direction `-X cos(tw) - u0 sin(tw)`."""
        value = self._fraction("eta", eta, caller_site())
        le, chord, twist = self._geometry(self._at(np.array([value])))
        tw = float(twist[0])
        return Station(eta=value, le_m=_read_only(le[0]), chord_m=float(chord[0]),
                       twist_rad=tw, lateral=_read_only(self._axis),
                       chord=_read_only(-_X * math.cos(tw) - self._upper * math.sin(tw)))

    def airfoil(self, eta: float) -> Airfoil:
        """The airfoil of the cut at `eta`."""
        value = self._fraction("eta", eta, caller_site())
        return self._at(np.array([value]))[0].airfoil

    # The span coordinate

    def _first_with(self, store: Store | None) -> _First:
        """The first set, kept in `store` too when it is given."""
        if store is None:
            return self._first
        return self._first_set(self._cutter(store))

    def coordinate_at(self, eta: float, *, store: Store | None = None) -> float:
        """The body coordinate along the span axis of the cut plane at `eta`. `store`: the store
        of the kept results for the first set (as `hs.mesh`), or None."""
        value = self._fraction("eta", eta, caller_site())
        first = self._first_with(store)
        i = _AXIS_INDEX[self.span_axis]
        return float(np.interp(value, first.eta, first.c)) + self.source.at_m[i]

    def eta_at(self, coordinate_m: float, *, store: Store | None = None) -> float:
        """The `eta` of the cut plane at the body coordinate `coordinate_m` along the span axis
        (for example the body y of the end of a flap of a foil). Refuses a place outside the two
        end cuts. It needs the first set: `store` keeps it (a craft file that gives the `eta` of
        a flap by this call opens the file in each new process with no store).

        The axes: the shape of a part that is not yet in a craft is in the axes of the craft
        file (`hs.Craft` turns the part), so there `coordinate_m` is along the axis of the file
        and `eta` runs along it: in a file whose y is body -y, that `eta` is the mirror of the
        `eta` of the turned part. Give the flap of a solid part by `span_m`, or call this on the
        part of the craft (`craft.part(name)`)."""
        site = caller_site()
        value = check_real(self.owner, "coordinate_m", coordinate_m, site)
        first = self._first_with(store)
        c = value - self.source.at_m[_AXIS_INDEX[self.span_axis]]
        if first.c[0] - _SAME_COORDINATE_M <= c <= first.c[-1] + _SAME_COORDINATE_M:
            c = min(max(c, float(first.c[0])), float(first.c[-1]))  # round-off of `at_m`
        else:
            raise refused(self.owner, f"coordinate_m={value:g} is not between the end cuts "
                          f"({first.c[0] + value - c:.6g} to {first.c[-1] + value - c:.6g} m "
                          f"along body {self.span_axis})", site, field="coordinate_m")
        return float(np.interp(c, first.c, first.eta))

    def span_range(self, span_m: tuple[tuple[str, tuple[float, float]], ...]) -> tuple[
        float, float
    ]:
        """The `eta` range of a flap given by `span_m` (ruling W10): metres along the leading-edge
        line of the one element (the name of the part), from its end that is nearer to the plane
        y = 0 (for two ends at one distance, from its first end)."""
        names = [self.name]
        if len(span_m) != 1 or span_m[0][0] != self.name:
            given = [name for name, _ in span_m]
            raise InvalidDefinition(
                f"span_m names {given}; a part cut from a solid has one element, {self.name!r}",
                data={"elements": given, "known": names})
        start_m, end_m = span_m[0][1]
        length = self.length_m
        if end_m > length + _SPAN_M:
            raise InvalidDefinition(
                f"span_m[{self.name!r}]=({start_m:g}, {end_m:g}) m goes beyond the part: its "
                f"leading-edge line is {length:.9g} m long",
                data={"element": self.name, "length_m": length})
        ends = self.chord_line(np.array([0.0, 1.0]), 0.0)
        near_first = abs(abs(ends[0, 1]) - abs(ends[1, 1])) <= _SAME_DISTANCE_M or (
            abs(ends[0, 1]) < abs(ends[1, 1]))

        def at(metres: float) -> float:
            if metres <= 0.0:
                return 0.0 if near_first else 1.0
            if metres >= length - _SPAN_M:
                return 1.0 if near_first else 0.0
            return metres / length if near_first else 1.0 - metres / length

        one, two = at(start_m), at(end_m)
        return (min(one, two), max(one, two))

    # The sampled shape

    def sampled(self, sampling: Sampling, *, store: Store | None = None) -> Shape:
        """The shape that the mesh reads (module docstring): the blend for `solid_cuts=
        "tolerance"`, this shape for `"lattice"`. `store` (a `hydrosandbox.store.Store` or None)
        keeps the read, the cuts and the blend; for `"lattice"` with a store the result is a
        twin of this shape (the same source, owner, name and site) that keeps its cuts there."""
        if store is not None and not isinstance(store, Store):
            raise refused(self.owner, f"store is {type(store).__name__}, give a "
                          "hydrosandbox.store.Store or None", self.declared_at, field="store")
        if sampling.solid_cuts == "lattice":
            if store is None or store is self._store:
                return self
            twin = SolidShape(self.source, self.owner, self.name, self.declared_at,
                              self.span_axis, store=store)
            twin._cuts = self._cuts
            if "_first" in self.__dict__:
                vars(twin)["_first"] = self.__dict__["_first"]
            twin._first_set(twin._cutter())  # the read and the first set go in the store
            return twin
        tolerance = float(sampling.solid_tolerance)
        cutter = self._cutter(store)
        first = self._first_set(cutter)
        key = self._blend_key(cutter, tolerance)
        kept = cutter.keeper.get(BLEND_KIND, key)
        known = self._blends.get(tolerance)
        if known is not None:
            if kept is None:  # the memory let it go: keep it again
                cutter.keeper.put(BLEND_KIND, key, known[1].arrays, known[1].record)
            if cutter.keeper.store is not None:  # the store keeps its cuts too (M1)
                self._blend_of(cutter, known[1], first, known[0])
            return known[0]
        if kept is None:
            kept = self._made_blend(cutter, first, tolerance, key)
        blend = self._blend_of(cutter, kept, first)
        self._blends[tolerance] = (blend, kept)
        return blend

    def _blend_key(self, cutter: _Cutter, tolerance: float) -> str:
        start, end = self._ends(self._row(cutter))
        return key_of(BLEND_KIND, *self._frame_key(), BLEND_VERSION, self.source.solid,
                      self.span_axis, SAMPLES, DENSE_POINTS, start, end, FIRST_CUTS,
                      {"solid_tolerance": tolerance}, CUTS_MOST, NARROWEST, _S_STEPS,
                      list(RULE_PLACES), RULE_SEEN, GATE_PLACES)

    def _made_blend(self, cutter: _Cutter, first: _First, tolerance: float, key: str) -> Kept:
        """Choose the cuts (`_chosen`), measure the gate distance of their blend and its `eta`
        (`_gate`) and keep the span coordinates and the `eta` of the cuts, the two rule
        distances, the gate distance, its `eta` and the count of the added cuts (each cut is
        kept apart)."""
        chosen, worst, edge, added = self._chosen(cutter, first, tolerance)
        etas = np.array([eta for eta, _, _ in chosen], dtype=np.float64)
        asked = np.array([c for _, c, _ in chosen], dtype=np.float64)
        cuts = [cut for _, _, cut in chosen]
        distance, where = self._gate(cutter, self._assemble(cuts, etas, worst, edge, 0.0, 0.0,
                                                            added))
        _MEMORY.counts["blend"] += 1
        return cutter.keeper.put(BLEND_KIND, key, {"c": asked, "eta": etas},
                                 {"rule_distance_m": worst, "rule_edge_m": edge,
                                  "distance_m": distance, "distance_eta": where,
                                  "added": added})

    def _turned_points(self, cuts: Sequence[_Cut]) -> NDArray[np.float64]:
        """The upper and the lower surface of each cut at the `s` of `_S` (n, 42, 3), in the
        turned frame of the file (the frame of the session: no `at_m`)."""
        upper, lower = self._surfaces(cuts, _S)
        return np.concatenate((upper, lower), axis=1) - self._at_m

    def _chosen(self, cutter: _Cutter, first: _First, tolerance: float) -> tuple[
        list[tuple[float, float, _Cut]], float, float, int
    ]:
        """The cuts of the tolerance rule (module docstring) as `(eta, asked coordinate, cut)` in
        the order of `eta`, the largest surface distance and the largest edge distance of an
        interval that passed, and the count of the added cuts.

        Each round cuts the middle of each pending interval (`chosen`: the seam rule applies; a
        middle that it moved is at the `eta` of the plane that was cut). The interval passes
        when the distance of the blend to the solid at `RULE_PLACES` and the distance of the
        leading-edge and the trailing-edge point of the middle cut from the two ends of the
        blend's chord line at that `eta` are each within `RULE_SEEN` x the limit. Else the
        middle cut is a station and the two halves are pending."""
        limit_m = tolerance * first.mean_chord_m
        accept_m = RULE_SEEN * limit_m
        index = self._row(cutter).index
        order = [float(value) for value in first.eta]
        known = dict(zip(order, self._turned_points(first.cuts), strict=True))
        stations = {eta: (float(c), cut) for eta, c, cut in zip(
            order, first.asked.tolist(), first.cuts, strict=True)}
        places = np.array(RULE_PLACES)[None, :, None, None]
        pending = list(itertools.pairwise(order))
        added, worst, edge_worst = 0, 0.0, 0.0
        while pending:
            middles: list[tuple[float, float, _Cut]] = []  # (eta of the plane, asked c, cut)
            asked = self._c_of(np.array([0.5 * (a + b) for a, b in pending]))
            for (a, b), c in zip(pending, asked.tolist(), strict=True):
                value = 0.5 * (a + b)
                cut = self._cut(cutter, c, f"{self.name} eta {value:.6f}", chosen=True,
                                middle=True)
                if cut.c != c:  # moved by the seam rule: the place is where the plane is
                    value = float(np.interp(cut.c, first.c, first.eta))
                    if not a < value < b:
                        raise self._not_airfoil(
                            c, f"the seam rule cut it at {self._body(cut.c):.9g} m, out of its "
                            f"interval (eta {a:.9g} to {b:.9g})", chosen=True, middle=True)
                middles.append((value, c, cut))
            ends = np.array([[known[a], known[b]] for a, b in pending])  # (n, 2, 42, 3)
            blend = (1.0 - places) * ends[:, :1] + places * ends[:, 1:]  # (n, 3, 42, 3)
            gaps = cutter.session().distance_m(index, blend.reshape(-1, 3))
            gaps = gaps.reshape(len(pending), -1).max(axis=1)
            split: list[tuple[float, float]] = []
            for (a, b), gap, (value, c, cut) in zip(pending, gaps.tolist(), middles, strict=True):
                w = (value - a) / (b - a)
                one, two = stations[a][1], stations[b][1]
                edge = max(float(np.linalg.norm(cut.le - ((1.0 - w) * one.le + w * two.le))),
                           float(np.linalg.norm(cut.te - ((1.0 - w) * one.te + w * two.te))))
                if gap <= accept_m and edge <= accept_m:
                    worst, edge_worst = max(worst, gap), max(edge_worst, edge)
                    continue
                miss = max(gap, edge)
                if b - a < NARROWEST:
                    raise refused(
                        self.owner,
                        f"the solid jumps at eta {value:.6g}: in an interval narrower than "
                        f"{NARROWEST:g} the straight blend of two cuts is still {miss:.3g} m from "
                        f"the solid (surface {gap:.3g} m, edges {edge:.3g} m), more than "
                        f"{RULE_SEEN:g} x solid_tolerance {tolerance:g} x the mean chord "
                        f"({accept_m:.3g} m). Look at the solid there: when the jump is not a "
                        "part of the lifting part (a plate, a fairing), give inset_m so that the "
                        "part ends before it (inset_m says where the part ends on the solid); "
                        "else a larger solid_tolerance",
                        self.declared_at, field="solid_tolerance", eta=value, distance_m=miss)
                added += 1
                if added > CUTS_MOST:
                    raise refused(
                        self.owner,
                        f"the tolerance rule needs more than {CUTS_MOST} added cuts to be within "
                        f"{RULE_SEEN:g} x solid_tolerance {tolerance:g} x the mean chord "
                        f"({accept_m:.3g} m); the distance left at eta {value:.6g} is {miss:.3g} "
                        "m; give a larger solid_tolerance",
                        self.declared_at, field="solid_tolerance", eta=value, distance_m=miss,
                        count=added)
                known[value] = self._turned_points([cut])[0]
                stations[value] = (c, cut)
                split += [(a, value), (value, b)]
            pending = split
        return [(eta, *stations[eta]) for eta in sorted(stations)], worst, edge_worst, added

    def _gate(self, cutter: _Cutter, blend: SolidBlend) -> tuple[float, float]:
        """The largest distance (m) from the blend to the solid at `GATE_PLACES` equal steps of
        `eta`, 42 points a place (the gate of design 6.1), and the `eta` where it is."""
        eta = np.linspace(0.0, 1.0, GATE_PLACES)
        upper, lower = blend.surface(eta, _S)
        points = np.concatenate((upper, lower), axis=1).reshape(-1, 3) - self._at_m
        distance = cutter.session().distance_m(self._row(cutter).index, points)
        largest = distance.reshape(GATE_PLACES, -1).max(axis=1)
        k = int(np.argmax(largest))
        return float(largest[k]), float(eta[k])

    def _assemble(self, cuts: Sequence[_Cut], eta: NDArray[np.float64], rule_distance_m: float,
                  rule_edge_m: float, distance_m: float, distance_eta: float, added: int,
                  strips: tuple[Airfoil, ...] | None = None) -> SolidBlend:
        """The blend of the cuts at their `eta`, with the strip airfoils `strips` (None: the
        airfoils of the cuts, for the gate measure only). The airfoil of the cut of station `k`
        is named `"<part> cut <k>"`: the name does not depend on which call made the cut."""
        le, chord, twist = self._geometry(cuts)
        airfoils = tuple(Airfoil(f"{self.name} cut {k}", cut.airfoil.upper, cut.airfoil.lower)
                         for k, cut in enumerate(cuts))
        return SolidBlend(self, _read_only(eta), le, chord, twist, airfoils,
                          airfoils if strips is None else strips, rule_distance_m, rule_edge_m,
                          distance_m, distance_eta, added)

    def _strips(self, cutter: _Cutter, cuts: Sequence[_Cut],
                known: tuple[Airfoil, ...] | None = None) -> tuple[Airfoil, ...]:
        """The airfoil of the strip model at each station of the blend (ruling X18 of the fix
        round of Task 8; module docstring): the loop of the plane through the leading edge of the
        cut normal to the lateral direction `m_k` of the station rule of the stations (`_frames`),
        read by the inverse of the station rule (`_inverse`: the height divided by `sigma_k`, the
        shear `kappa_k` taken out), one pass, no repeat. Only the unit-chord points are taken.
        Each is a kept cut (kind `"solid_cut"`, key part `"strip"`). The airfoil of station `k`
        is named `"<part> <k>"`.

        A strip cut has no seam rule: its plane is fixed by the station (through the leading edge
        of the cut, normal to `m_k`), and a move would change the section that the drag tables
        read. On a part with a seam across the span a turned plane can cross the seam inside the
        section. A failure there is refused with the station and the plane (loud, not a wrong
        number); a strip airfoil that the kernel gives near a seam is not checked against a
        neighbour (not safe against a wrong loop that is still an airfoil; none seen on the
        kitefoil or the made solids)."""
        row = self._row(cutter)
        try:
            frames = station_frames(np.array([cut.le for cut in cuts]),
                                    kind=self.owner.split(" ", 1)[0], name=self.name,
                                    declared_at=self.declared_at)
        except (InvalidGeometry, InvalidDefinition) as error:
            raise type(error)(
                f"{self.owner}: the station rule refuses the leading edges of the stations of "
                f"the blend (the planes of the strip sections; \"section k\" below is station "
                f"k of the blend): {error.message}",
                data={**error.data, "part": self.name},
            ) from None
        found: list[Airfoil] = []
        for k, cut in enumerate(cuts):
            edge, normal, up = (_vec3(cut.le), _vec3(frames.m[k]), _vec3(frames.u0[k]))
            key = key_of(CUT_KIND, *self._frame_key(), self.source.solid, "strip", list(edge),
                         list(normal), list(up), float(frames.sigma[k]), float(frames.kappa[k]),
                         SAMPLES, DENSE_POINTS, _LE_PASSES)
            kept = cutter.keeper.get(CUT_KIND, key)
            if kept is None and known is not None:  # made before: keep it again (M1)
                kept = cutter.keeper.put(CUT_KIND, key, {"upper": np.array(known[k].upper),
                                                         "lower": np.array(known[k].lower)}, {})
            if kept is None:
                session = cutter.session()
                try:
                    loop = session.section_loop(row.index, edge, normal, samples=SAMPLES)
                    _MEMORY.counts["cut"] += 1
                    airfoil = _inverse(loop, frames, k, f"{self.name} {k}")
                except (InvalidGeometry, InvalidDefinition) as error:
                    where = self._body(cut.c)
                    raise type(error)(
                        f"{self.owner}: the strip section of station {k} (the cut at body "
                        f"{self.span_axis[1]} = {where:.9g} m; the plane through its leading edge "
                        f"normal to {normal}, turned frame of the file): {error.message}",
                        data={**error.data, "part": self.name, "station": k,
                              "coordinate_m": where},
                    ) from None
                kept = cutter.keeper.put(CUT_KIND, key, {"upper": np.array(airfoil.upper),
                                                         "lower": np.array(airfoil.lower)}, {})
            upper, lower = (tuple((float(x), float(y)) for x, y in kept.arrays[side])
                            for side in ("upper", "lower"))
            found.append(Airfoil(f"{self.name} {k}", upper, lower))
        return tuple(found)

    def _blend_of(self, cutter: _Cutter, kept: Kept, first: _First,
                  known: SolidBlend | None = None) -> SolidBlend:
        """The blend of the kept chosen cuts (the record holds the asked coordinates: the keys of
        the cuts, and the `eta` of the planes that were cut). Each cut and strip section that the
        memory or the store lacks is kept again; with `known` (the blend made before, on this
        shape) a strip section that is not kept is kept from it, not made again."""
        c, eta = kept.arrays["c"], kept.arrays["eta"]
        cuts = [self._cut(cutter, float(value), f"{self.name} eta {eta[k]:.6f}", chosen=True)
                for k, value in enumerate(c)]
        record = kept.record
        return self._assemble(cuts, eta, float(record["rule_distance_m"]),
                              float(record["rule_edge_m"]), float(record["distance_m"]),
                              float(record["distance_eta"]), int(record["added"]),
                              self._strips(cutter, cuts, None if known is None else
                                           known.strip_airfoils))


class SolidBlend(Shape):
    """The straight blend of the cuts of a solid that the tolerance rule chose (module
    docstring): a ruled shape whose stations are the kept cuts, at their `eta` of the exact
    shape.

    - At a station each call gives the cut there, bit for bit (a point `E + c [a (-X) + b u0]`
      of the exact shape; at a rule middle that the seam rule moved, within round-off: module
      docstring). Between two stations each point is the straight blend, linear in
      `eta`, of the two points with the same chordwise place (`x_over_c` or `s`): the rule of the
      typed shape with no mitre and no shear (`hydrosandbox.definition.typed_shape`), because
      every section plane is normal to the span axis. `station` gives the linear blend of the
      leading edge, the chord and the twist, with the span axis as the lateral direction.
    - `owner`, `declared_at`, `elements`, `breaks` and `length_m` are those of the exact shape.
      `mean_chord_m` is the trapezoid rule on the stations (the rule of the exact shape on more
      cuts).
    - `corners`: as the typed shape, one at each inner station where the line through the
      leading edges turns (the two lateral directions are the span axis, the mitre 1).
    - Two airfoils at each station (ruling X18 of the fix round of Task 8). The airfoil of the
      cut (`"<part> cut <k>"`, in the plane normal to the span axis) gives the geometry: the
      surface, the mean surface, the chord line. The strip airfoil (`"<part> <k>"`, the section
      in the plane normal to the lateral direction of the station rule of the stations; module
      docstring) is what the drag readers read: `airfoils` (one run for each pair of neighbour
      stations, the linear mix of the drag tables) and `airfoil(eta)` (the junction drag reads
      its thickness). Where the leading-edge line does not turn away from the span axis the two
      are one airfoil within the noise of the cut.
    - `rule_distance_m`: the largest surface distance (from the blend to the solid) at the
      places of an interval that the rule measured and passed; `rule_edge_m`: the largest edge
      distance (the chord ends of the blend against the middle cut) of an interval that passed;
      `added`: the count of the cuts that the rule added to the first set.
    - `source_distance_m`, `source_distance_eta`: the gate measure (design 6.1): the largest
      distance from the blend to the solid at `GATE_PLACES` equal steps of `eta` (one-sided: a
      stated limit, module docstring) and its `eta`, measured one time when the blend was made
      and kept with it.
    """

    ruled: ClassVar[bool] = True

    def __init__(self, exact: SolidShape, eta: NDArray[np.float64], le: NDArray[np.float64],
                 chord: NDArray[np.float64], twist: NDArray[np.float64],
                 airfoils: tuple[Airfoil, ...], strips: tuple[Airfoil, ...],
                 rule_distance_m: float, rule_edge_m: float, distance_m: float,
                 distance_eta: float, added: int) -> None:
        super().__init__(exact.owner, exact.declared_at)
        self.name = exact.name
        self.span_axis = exact.span_axis
        self._length_m = exact.length_m
        self._eta = eta
        self._le = _read_only(le)
        self._chord = _read_only(chord)
        self._twist = _read_only(twist)
        self._airfoils = airfoils
        self._strips = strips
        self._axis = _read_only(LATERAL_AXES[exact.span_axis])
        self._upper = _read_only(RULE_UPPER[exact.span_axis])
        self.rule_distance_m = rule_distance_m
        self.rule_edge_m = rule_edge_m
        self._distance_m = distance_m
        self._distance_eta = distance_eta
        self.added = added

    def __repr__(self) -> str:
        return f"SolidBlend({self.owner}, {self._eta.size} cuts)"

    @property
    def strip_airfoils(self) -> tuple[Airfoil, ...]:
        """The strip airfoil of each station (class docstring)."""
        return self._strips

    @property
    def source_distance_m(self) -> float:
        """The gate measure: the largest distance from the blend to the solid at `GATE_PLACES`
        equal steps of `eta`, one-sided (class docstring)."""
        return self._distance_m

    @property
    def source_distance_eta(self) -> float:
        """The `eta` of the gate place where `source_distance_m` is."""
        return self._distance_eta

    @property
    def length_m(self) -> float:
        """The length of the leading-edge line of the exact shape (its `eta` measure)."""
        return self._length_m

    @property
    def mean_chord_m(self) -> float:
        """The mean chord over `eta`: the trapezoid rule on the stations."""
        return float(np.sum(np.diff(self._eta) * 0.5 * (self._chord[:-1] + self._chord[1:])))

    @property
    def stations(self) -> NDArray[np.float64]:
        """The `eta` of the chosen cuts. Read-only."""
        return self._eta

    @cached_property
    def _corners(self) -> tuple[Corner, ...]:
        along = np.diff(self._le, axis=0)
        along /= np.linalg.norm(along, axis=1, keepdims=True)
        lateral = _read_only(np.stack((self._axis, self._axis)))
        found: list[Corner] = []
        for k in range(1, self._eta.size - 1):
            cos = float(np.clip(np.dot(along[k - 1], along[k]), -1.0, 1.0))
            turn = math.acos(cos)
            if turn != 0.0:
                found.append(Corner(float(self._eta[k]), f"cut {k}", turn, lateral, 1.0, 1.0))
        return tuple(found)

    @property
    def corners(self) -> tuple[Corner, ...]:
        """One corner at each inner station where the leading-edge line turns (class
        docstring)."""
        return self._corners

    @cached_property
    def _runs(self) -> tuple[AirfoilRun, ...]:
        eta, airfoils = self._eta, self._strips
        return tuple(AirfoilRun(float(eta[k]), float(eta[k + 1]), airfoils[k], airfoils[k + 1])
                     for k in range(eta.size - 1))

    @property
    def airfoils(self) -> tuple[AirfoilRun, ...]:
        """One run for each pair of neighbour stations (the linear mix between two), with the
        strip airfoils (class docstring)."""
        return self._runs

    @property
    def elements(self) -> tuple[Element, ...]:
        """One element with the name of the part, as the exact shape."""
        return (Element(self.name, 0.0, 1.0),)

    @property
    def breaks(self) -> tuple[Break, ...]:
        """None, as the exact shape."""
        return ()

    def _segments(self, eta: NDArray[np.float64]) -> tuple[NDArray[np.intp], NDArray[np.float64]]:
        """The segment of each `eta` and the fraction `t` of `eta` between its two stations."""
        stations = self._eta
        segment = np.clip(np.searchsorted(stations, eta, side="right") - 1, 0, stations.size - 2)
        t = (eta - stations[segment]) / (stations[segment + 1] - stations[segment])
        return segment, t

    def _curves(self, x: NDArray[np.float64], y: NDArray[np.float64]) -> NDArray[np.float64]:
        """The station curves `E + c [a (-X) + b u0]` (n, p, 3); `x`, `y` are (n, p)."""
        cos, sin = np.cos(self._twist)[:, None], np.sin(self._twist)[:, None]
        a = x * cos + y * sin
        b = y * cos - x * sin
        shape = a[:, :, None] * -_X + b[:, :, None] * self._upper
        return self._le[:, None, :] + self._chord[:, None, None] * shape

    def _blend(self, curves: NDArray[np.float64], eta: NDArray[np.float64]) -> NDArray[np.float64]:
        segment, t = self._segments(eta)
        weight = t[:, None, None]
        return (1.0 - weight) * curves[segment] + weight * curves[segment + 1]

    def mean_surface(
        self, eta: ArrayLike, x_over_c: ArrayLike
    ) -> tuple[NDArray[np.float64], NDArray[np.float64]]:
        """The blend of the mean lines of the stations `(e, x, 3)` and the blend of their upper
        vectors `sin(tw) (-X) + cos(tw) u0` `(e, 3)`."""
        site = caller_site()
        values = self._fractions("eta", eta, site)
        x = self._fractions("x_over_c", x_over_c, site)
        camber = np.array([airfoil.camber(x) for airfoil in self._airfoils])
        curves = self._curves(np.broadcast_to(x, camber.shape), camber)
        rise = np.sin(self._twist)[:, None] * -_X + np.cos(self._twist)[:, None] * self._upper
        segment, t = self._segments(values)
        upper = (1.0 - t)[:, None] * rise[segment] + t[:, None] * rise[segment + 1]
        return self._blend(curves, values), upper

    def surface(
        self, eta: ArrayLike, s: ArrayLike
    ) -> tuple[NDArray[np.float64], NDArray[np.float64]]:
        """The blend of the upper and of the lower surface of the stations `(e, s, 3)` each, at
        `x = x_le + s (1 - x_le)` of each airfoil."""
        site = caller_site()
        values = self._fractions("eta", eta, site)
        fraction = self._fractions("s", s, site)
        x = np.array([fraction + airfoil.upper[0][0] * (1.0 - fraction)
                      for airfoil in self._airfoils])
        found: list[NDArray[np.float64]] = []
        for side in ("upper", "lower"):
            y = np.array([airfoil.surface(x[k], side) for k, airfoil in enumerate(self._airfoils)])
            found.append(self._blend(self._curves(x, y), values))
        return found[0], found[1]

    def chord_line(self, eta: ArrayLike, fraction: float) -> NDArray[np.float64]:
        """The blend of the points at `fraction` of the chord of the stations `(e, 3)`."""
        values = self._fractions("eta", eta, caller_site())
        size = self._eta.size
        points = self._curves(np.full((size, 1), float(fraction)), np.zeros((size, 1)))
        return self._blend(points, values)[:, 0]

    def station(self, eta: float) -> Station:
        """The linear blend of the leading edge, the chord and the twist at `eta` (the station
        itself at a station), with the span axis as the lateral direction."""
        value = self._fraction("eta", eta, caller_site())
        segment, t = self._segments(np.array([value]))
        k, w = int(segment[0]), float(t[0])
        le = (1.0 - w) * self._le[k] + w * self._le[k + 1]
        twist = (1.0 - w) * float(self._twist[k]) + w * float(self._twist[k + 1])
        chord = (1.0 - w) * float(self._chord[k]) + w * float(self._chord[k + 1])
        return Station(eta=value, le_m=_read_only(le), chord_m=chord, twist_rad=twist,
                       lateral=self._axis,
                       chord=_read_only(-_X * math.cos(twist) - self._upper * math.sin(twist)))

    def airfoil(self, eta: float) -> Airfoil:
        """The strip airfoil of the station at `eta` (class docstring); between two stations it
        is refused (their airfoils differ: the surface there is a blend of points; read
        `airfoils`)."""
        site = caller_site()
        value = self._fraction("eta", eta, site)
        index = int(np.searchsorted(self._eta, value))
        if index < self._eta.size and self._eta[index] == value:
            return self._strips[index]
        raise refused(self.owner, f"eta={value:g} is between two cuts: the surface there is a "
                      "blend of points, not one airfoil; read the airfoils of the cuts "
                      "(`airfoils`)", site, field="eta")

    def sampled(self, sampling: Sampling, *, store: Store | None = None) -> Shape:
        """This blend."""
        return self
