"""The shape of a lifting part: the interface that each kind of shape gives.

A lifting part (a `Foil` or a `Strut`) holds one shape, `part.shape`. Each reader of the
geometry of a part asks its shape. Stage 1 has one kind, the typed shape
(`hydrosandbox.definition.typed_shape.TypedShape`): the sections that the person gives, with the
station rule. Stage 3 adds other kinds (a spline, a solid) in higher layers. They give the same
calls. Design section 6.1.
"""

from __future__ import annotations

import math
from abc import ABC, abstractmethod
from collections.abc import Sequence
from dataclasses import dataclass
from types import MappingProxyType
from typing import ClassVar, Literal

import numpy as np
from numpy.typing import ArrayLike, NDArray

from hydrosandbox._checks import check_real, refused
from hydrosandbox.definition.airfoil import Airfoil
from hydrosandbox.store import Store

BEND_LIMIT_RAD = 0.75 * math.pi
"""The largest angle between the lateral directions of two successive segments: 135 degrees.
A first setting of a mesh guard, not physics, with no source in the corpus. A larger bend makes
a mitre more than 2.6 times the section; a bend of 180 degrees folds the surface back on
itself. Each kind of shape has this limit: the typed shape refuses a larger bend, and the gate
`normals` uses it for the pairs of rings across a bend."""

CHORD_POINTS = MappingProxyType({"le": 0.0, "qc": 0.25, "te": 1.0})
"""The named points of a station, as a fraction of the chord on its chord line
(`Shape.chord_line`): the leading edge, the quarter chord and the trailing edge."""

SOLID_CUTS = ("tolerance", "lattice")
"""The values of `Sampling.solid_cuts` (`hs.Solve.solid_cuts`): the rule that chooses the cuts of
a solid shape (ruling W13 of the stage 3 plan)."""


@dataclass(frozen=True)
class Sampling:
    """The sampling settings of a solve (`hs.Solve.sampling`, ruling W13 of the stage 3 plan):
    what `Shape.sampled` takes. A value: it compares and hashes by value.

    - `loft_tolerance`: the tolerance of the loft stations that the mesh adds on a shape that is
      not typed, a fraction of the mean chord of the part.
    - `solid_cuts`: the rule that chooses the cuts of a solid shape, one of `SOLID_CUTS`.
    - `solid_tolerance`: the largest distance of the straight blend between two cuts of a solid
      from the solid, a fraction of the mean chord of the part.

    `hs.Solve` checks the values and gives this record. The text of each setting is in
    `hs.Solve`.
    """

    loft_tolerance: float
    solid_cuts: Literal["tolerance", "lattice"]
    solid_tolerance: float


@dataclass(frozen=True, eq=False)
class Corner:
    """A place where the part bends or where its leading-edge line turns.

    - `eta`: the place, a fraction of the length of the leading-edge line.
    - `where`: the text that names the place in an error, for example `"section 3"`.
    - `turn_rad`: the turn of the 3-D line through the leading edges at the place.
    - `lateral` (2, 3): the unit lateral direction before and after the place.
    - `mitre`: the mitre scale `sigma` of the station rule at the place.
    - `lateral_cos`: the cosine of the angle between the two lateral directions, clipped to
      [-1, 1].

    A kind can give a corner whose turn is only round-off. The typed shape gives one at each
    inner section that is not exactly straight: a turn of about 1e-8 rad, a mitre that is not
    exactly 1, or two lateral directions that differ in one bit. A reader applies its own limit
    (for example `KINK_RAD` of the lattice).

    A corner is a computed value: it compares and hashes by identity.
    """

    eta: float
    where: str
    turn_rad: float
    lateral: NDArray[np.float64]
    mitre: float
    lateral_cos: float


@dataclass(frozen=True, eq=False)
class Station:
    """The frame of a part at one `eta`, in body axes at zero joint angles.

    - `eta`: the place, a fraction of the length of the leading-edge line.
    - `le_m` (3,): the leading edge.
    - `chord_m`: the chord.
    - `twist_rad`: the twist.
    - `lateral` (3,): the unit lateral direction `m`, the normal of the section plane.
    - `chord` (3,): the unit chord direction before the mitre (`StationFrames.c`). At a bend
      with a twist it is not on the surface: `le_m + f * chord_m * chord` is a point of the
      surface only where the station has no mitre and no shear (an end, or a station with no
      bend). For a point of the surface use `Shape.chord_line` or `Shape.mean_surface`.

    Between two sections of a typed shape the station is a blend (ruling S3): the linear blend
    of the leading edge, the chord and the twist, with the lateral direction of the segment. At a
    section the lateral direction is the mitre direction `m` of the section, so it jumps there
    on a bent part.

    A station is a computed value: it compares and hashes by identity.
    """

    eta: float
    le_m: NDArray[np.float64]
    chord_m: float
    twist_rad: float
    lateral: NDArray[np.float64]
    chord: NDArray[np.float64]


@dataclass(frozen=True)
class Element:
    """One element of a shape (design 6.4): a named range of `eta`.

    - `name`: the name of the element. The one element of a typed shape has the name of its
      part.
    - `eta_from`, `eta_to`: the range, `eta_from < eta_to`. The elements of a shape follow each
      other along the span: the first starts at 0.0, the last ends at 1.0, and each next element
      starts where the one before it ends (at a `Break`).
    """

    name: str
    eta_from: float
    eta_to: float


@dataclass(frozen=True)
class Break:
    """The place where one element of a shape ends and the next starts (design 6.1, 6.4).

    - `eta`: the place, the `eta_to` of the element before and the `eta_from` of the element
      after.
    - `before`, `after`: the names of the two elements.

    The lattice has a ring edge at each break and the loft of the mesh a station there, so no
    strip crosses a break (design 6.2). The node line of the lattice at the break has the value
    of `Shape.node_surface` there: the element after the break, but for a spline part with a
    declared joint tolerance, the element before a break past the middle joint of the part
    (`hydrosandbox.importers.foil_file`). The loft reads `Shape.surface`: the element after.
    """

    eta: float
    before: str
    after: str


@dataclass(frozen=True)
class AirfoilRun:
    """A range of `eta` where the airfoil of a shape is one airfoil or a linear mix of two (design
    6.2; the drag tables read it).

    - `eta_from`, `eta_to`: the range, `eta_from < eta_to`.
    - `airfoil_from`, `airfoil_to`: the airfoil at `eta_from` and at `eta_to`.
    - `step`: False (the default): between the two ends the drag tables mix the tables of the
      two airfoils linearly in `eta` (a typed shape: from one section to the next, also when the
      two sections have one airfoil). True: the run has one airfoil, `airfoil_from`; a strip in
      it takes the table of `airfoil_from` only, with a mix of exactly 0 (ruling W14 of the stage
      3 plan: a mix of a table with itself is not exactly the table). For example a step of the
      section index of a spline shape.

    The runs of a shape follow each other along the span: the first starts at 0.0, the last ends
    at 1.0, and each next run starts exactly where the one before it ends (`checked_runs`).
    """

    eta_from: float
    eta_to: float
    airfoil_from: Airfoil
    airfoil_to: Airfoil
    step: bool = False


def checked_runs(owner: str, runs: Sequence[AirfoilRun], site: str) -> tuple[AirfoilRun, ...]:
    """`runs` (the `Shape.airfoils` of the part `owner`) as a tuple, checked: one run or more,
    each an `AirfoilRun` with `eta_from < eta_to`, the first from exactly 0.0, the last to
    exactly 1.0, and each run from exactly the `eta_to` of the run before it (no gap and no
    overlap; ruling W14 of the stage 3 plan). The checks compare values only: no arithmetic.
    A fault is refused (`InvalidDefinition`) with the part and the run."""
    items = tuple(runs)
    fault: str | None = None
    if not items:
        fault = "the shape gives no airfoil run"
    elif not all(isinstance(run, AirfoilRun) for run in items):  # pyright: ignore[reportUnnecessaryIsInstance]
        fault = "the shape gives an airfoil run that is not an AirfoilRun"
    elif items[0].eta_from != 0.0:
        fault = f"the first airfoil run starts at eta {items[0].eta_from!r}, not at 0.0"
    elif items[-1].eta_to != 1.0:
        fault = f"the last airfoil run ends at eta {items[-1].eta_to!r}, not at 1.0"
    else:
        for index, run in enumerate(items):
            if not run.eta_from < run.eta_to:
                fault = (f"the airfoil run {index} goes from eta {run.eta_from!r} to "
                         f"{run.eta_to!r}; give eta_from < eta_to")
                break
            if index and run.eta_from != items[index - 1].eta_to:
                fault = (f"the airfoil run {index} starts at eta {run.eta_from!r}, and the run "
                         f"before it ends at {items[index - 1].eta_to!r}: a gap or an overlap")
                break
    if fault is not None:
        raise refused(owner, f"{fault} (the drag tables read the runs)", site, field="airfoils")
    return items


class Shape(ABC):
    """The shape of a lifting part. Each kind of shape gives these calls, for any `eta` in
    [0, 1]. `eta` is the fraction of the arc length of the leading-edge line: 0 at the first
    end, 1 at the other end.

    - `owner`: the text that names the part in an error, `foil 'wing'` or `strut 'mast'`.
    - `declared_at`: the declaration site of the part.
    - `length_m`: the length of the leading-edge line.
    - `mean_chord_m`: the mean chord over the length of the leading-edge line.
    - `stations`: the `eta` of the own stations of the shape, in increasing order, 0.0 first and
      1.0 last. A reader that asks at an own station gets the exact value there. Read-only.
    - `corners`: each place where the part bends or where the leading-edge line turns, with the
      turn angle, the two lateral directions and the mitre scale. A kind can give a corner whose
      turn is only round-off (the typed shape gives one at each inner section that is not
      exactly straight). A reader applies its own limit.
    - `airfoils`: the runs of airfoils along the span (`AirfoilRun`), `eta` increasing, from
      0.0 to 1.0 with no gap. The drag tables read them.
    - `mean_surface(eta, x_over_c)`: the points of the mean surface `(e, x, 3)` and the upper
      vector `(e, 3)` at each `eta`.
    - `node_surface(eta, x_over_c)`: the mean surface that the lattice reads its node lines
      from: `mean_surface`, but at the `eta` of a break (or within `SAME_ETA` of it) a kind can
      give the value of the element before the break (the spline kind, at some joints of a part
      with a declared joint tolerance). Default: `mean_surface`.
    - `surface(eta, s)`: the points of the upper and of the lower surface, `(e, s, 3)` each (the
      loft). `s` is the chordwise parameter: 0 at the leading edge, 1 at the trailing edge.
    - `chord_line(eta, fraction)`: the point at `fraction` of the chord on the chord line at each
      `eta` `(e, 3)`: the surface at `y = 0`.
    - `station(eta)`: the frame at `eta`: leading edge, chord, twist, lateral direction and
      chord direction before the mitre. The chord direction is not on the surface at a bend with
      a twist: for a point of the surface use `chord_line` or `mean_surface`. Between two
      sections of a typed shape the station is a blend (`Station`).
    - `airfoil(eta)`: the airfoil at `eta`. A kind can refuse a place where it has no one
      airfoil.
    - `elements`: the elements of the shape, in order along the span (`Element`: a name and an
      `eta` range). They cover 0 to 1 with no gap. A result gives the loads of each element
      (design 6.4).
    - `breaks`: each place where one element ends and the next starts, with the two names
      (`Break`), `eta` increasing: one fewer than the elements. The lattice and the loft of the
      mesh hold each break (design 6.2).
    - `sampled(sampling)`: the shape that the mesh reads, for the sampling settings of a solve
      (ruling W13 of the stage 3 plan). `hs.mesh` asks it one time for each lifting part and
      keeps it (`Mesh.shape_of`); each reader that has a mesh reads that shape.
    - `ruled` (a class value): True when the surface between two neighbour own stations is the
      straight (ruled) blend of the two, point to point: the typed shape. The mesh then adds no
      station to the loft and to the surface that a junction end is measured against (design
      6.2; `hydrosandbox.mesh.loft.tolerance_eta`). False (the default): the mesh adds places by
      `hs.Solve.loft_tolerance`.
    - `build_notes`: texts that tell a fact of the shape that the build accepts and that a person
      must know: the spline kind gives one for each joint inside a declared tolerance and above
      the strict values (`hydrosandbox.importers.foil_file`). Not a warning and not a health
      line. `hs.mesh` (`Mesh.build_notes`) and `hs.describe` tell them. Default: none.

    A value of a geometry that is not correct (for example two sections with one leading edge)
    is refused by the first call that needs it, not when the shape is made.
    """

    ruled: ClassVar[bool] = False
    owner: str
    declared_at: str

    def __init__(self, owner: str, declared_at: str) -> None:
        self.owner = owner
        self.declared_at = declared_at

    @property
    @abstractmethod
    def length_m(self) -> float:
        """The length of the leading-edge line."""

    @property
    @abstractmethod
    def mean_chord_m(self) -> float:
        """The mean chord over the length of the leading-edge line."""

    @property
    @abstractmethod
    def stations(self) -> NDArray[np.float64]:
        """The `eta` of the own stations, 0.0 first, 1.0 last. Read-only."""

    @property
    @abstractmethod
    def corners(self) -> tuple[Corner, ...]:
        """Each place where the part bends or where the leading-edge line turns."""

    @property
    @abstractmethod
    def airfoils(self) -> tuple[AirfoilRun, ...]:
        """The runs of airfoils along the span, from 0.0 to 1.0 with no gap."""

    @property
    @abstractmethod
    def elements(self) -> tuple[Element, ...]:
        """The elements, in order along the span, from 0.0 to 1.0 with no gap."""

    @property
    @abstractmethod
    def breaks(self) -> tuple[Break, ...]:
        """Each place where one element ends and the next starts, `eta` increasing."""

    @abstractmethod
    def mean_surface(
        self, eta: ArrayLike, x_over_c: ArrayLike
    ) -> tuple[NDArray[np.float64], NDArray[np.float64]]:
        """The nodes of the mean surface `(e, x, 3)` and the upper vector `(e, 3)`."""

    def node_surface(
        self, eta: ArrayLike, x_over_c: ArrayLike
    ) -> tuple[NDArray[np.float64], NDArray[np.float64]]:
        """The mean surface that the lattice reads its node lines from: the nodes `(e, x, 3)`
        and the upper vector `(e, 3)`, as `mean_surface` gives them.

        The contract: at each `eta` this gives `mean_surface`. At the `eta` of a break, or within
        `SAME_ETA` of it (`hydrosandbox.mesh.lattice`: the lattice merges hard points nearer than
        that, so its node line of a break can be a flap end beside it), a kind can give the value
        of the element before or after the break at the break in place of `mean_surface`. The
        spline kind does this at some joints of a part with a declared joint tolerance (the rule
        of design 6.2 of the POC craft, `hydrosandbox.importers.foil_file`). This default gives
        `mean_surface`."""
        return self.mean_surface(eta, x_over_c)

    @abstractmethod
    def surface(
        self, eta: ArrayLike, s: ArrayLike
    ) -> tuple[NDArray[np.float64], NDArray[np.float64]]:
        """The upper and the lower surface, `(e, s, 3)` each."""

    @abstractmethod
    def chord_line(self, eta: ArrayLike, fraction: float) -> NDArray[np.float64]:
        """The point at `fraction` of the chord on the chord line at each `eta` `(e, 3)`."""

    @abstractmethod
    def station(self, eta: float) -> Station:
        """The frame at `eta`. `Station.chord` is the chord direction before the mitre: use
        `chord_line` for a point of the surface."""

    @abstractmethod
    def airfoil(self, eta: float) -> Airfoil:
        """The airfoil at `eta`."""

    def sampled(self, sampling: Sampling, *, store: Store | None = None) -> Shape:
        """The shape that the mesh reads, for these sampling settings (`hs.Solve.sampling`,
        ruling W13 of the stage 3 plan).

        This gives the shape itself: a typed shape and a spline shape are not costly to ask, and
        the added loft stations of a spline part come from the loft of the mesh (it has the
        solve). A kind that is costly to ask gives another shape that is not costly: a solid
        shape gives the straight blend of the cuts of the solid that `sampling` chooses
        (`solid_cuts`, `solid_tolerance`; stage 3, Task 8). The mesh asks it one time for each
        lifting part and keeps the result (`Mesh.shape_of`). The result must give the same
        `owner`, `declared_at`, `elements` and `breaks` as this shape.

        `store`: the store of the kept results that the caller gives (`hydrosandbox.store.Store`,
        `hs.mesh(..., store=...)`), or None. A costly kind keeps its samples in it (a solid shape:
        the read of its file and its cuts); this shape does not read it."""
        return self

    @property
    def build_notes(self) -> tuple[str, ...]:
        """The build notes of the shape (class docstring). This kind gives none."""
        return ()

    @property
    def source_distance_m(self) -> float | None:
        """The largest distance (m) from this shape to its source, measured one time when the
        shape was made, at places that the shape did not choose; None when the shape is its
        source. A typed shape, a spline shape and the exact shape of a solid give None. The blend
        of the cuts of a solid (`solid_cuts="tolerance"`) gives the distance from points of the
        blend to the surface of the solid: the mesh reports it as the gate `source_distance`
        (design 6.1). One-sided, a stated limit: a part of the source outside the shape at a thin
        trailing edge (a chord of the source longer than the shape's) shows only as the local
        half thickness (`hydrosandbox.cad.solid_file`)."""
        return None

    @property
    def source_distance_eta(self) -> float | None:
        """The `eta` of the place where `source_distance_m` is; None when that is None."""
        return None

    def _fractions(self, label: str, values: ArrayLike, site: str) -> NDArray[np.float64]:
        """`values` as a 1-D array of float64. Refuses an array that is not 1-D or that has a
        value outside [0, 1]."""
        array = np.asarray(values, dtype=np.float64)
        if array.ndim != 1 or not np.all((array >= 0.0) & (array <= 1.0)):
            raise refused(
                self.owner, f"{label} must be a 1-D array of values in [0, 1]", site, field=label
            )
        return array

    def _fraction(self, label: str, value: object, site: str) -> float:
        """`value` as one float in [0, 1]. Refuses a value that is not a real number or that is
        outside [0, 1]."""
        number = check_real(self.owner, label, value, site)
        if not 0.0 <= number <= 1.0:
            raise refused(
                self.owner, f"{label}={number:g} must be in [0, 1]", site, field=label, value=number
            )
        return number
