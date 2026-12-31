"""Parts: the typed records of a craft.

Each part is a frozen dataclass. It checks its values at construction and records the line of
user code that declared it (`declared_at`). The mechanism is here too (design 7.2): a joint
(`Joint`) and a mount (`Mount`) are frames; a part is on one of them by `on=`. A thing that
moves owns its handles: a joint, a flap and a moving panel give `angle`, `rate` and `command`;
a propeller gives `speed` and `command`. An actuator (`FirstOrder`) is apart: it names the
things that it drives.

A part keeps each sequence as a tuple, so it is hashable and compares by value. A list given
by the caller becomes a tuple.

Part coordinates (the one rule for each located part): each point and each direction of a part
is in the axes of the craft file at zero joint angles. This applies to the sections of a `Foil`
and a `Strut`, `Pod.nose_m`, `PointMass.position_m`, `Propeller.position_m` and `axis`, and
`HeightRadar.position_m` and `boresight`. The `on` of a part does not place the part: it
names the chain of joints that MOVES the part. `FrameTree.motion(frame, angles)` gives the pose
that moves a point from its place at zero joint angles to its place at `angles`. A mount gives
no motion; it is a step in a chain of joints. The place and the axis of a joint, the place and
the rotation of a mount, and the centre of gravity and the inertia of the body are in the axes of
the craft file at zero joint angles too.

The axes of the craft file are the body axes (+x forward, +y starboard, +z down) unless
`hs.Craft(..., axes=hs.Axes(...))` names other axes. Then the craft turns each part, the body,
each joint and each mount to body axes (`hydrosandbox.definition.axes`), and it holds the turned
objects: `craft.part(name)`, `craft.parts` and `craft.body` are in body axes. The rules below are
for the turned part, in body axes. The axis of a pod is -x of the body in each file. A default
direction (`axis` of a propeller, `boresight` of a radar, when not given) is a body direction
(`BodyDirection`): the craft does not turn it.

Section order and section plane (the typed shape uses them,
`hydrosandbox.definition.typed_shape`): the sections go along the span, from the first section
to the last. The lateral direction `l` of a segment is the direction from one leading edge to
the next, with its x component removed. The lateral direction `m` of a section is `l` of its
segment at an end section, and the bisector of the two segments at a middle section. The
section plane holds the body x axis and is normal to `m`: the airfoil is the shape of the part
in this plane. Where the part bends, the two sides meet in a mitre. Between two sections the
surface is ruled. The chord direction `c` goes from the leading edge to the trailing edge. The
upper side of a section is `c x m`. List a foil from port to starboard to have its upper side
up.

Twist: `Section.twist_rad` turns the chord in the section plane, right-hand about `m`, through
the leading edge. A positive twist moves the trailing edge toward the lower side (`-(c x m)`).
For a foil listed from port to starboard, a positive twist is nose up.

Flap sign: a positive flap angle is right-hand about the lateral direction `m`. It moves the
trailing edge toward the lower side, as a positive twist does. No code of this stage uses the
sign. A positive angle of a moving panel (`MovingPanel`) has the same sign.
"""

from __future__ import annotations

import math
import os
from collections.abc import Callable, Iterable, Iterator, Mapping, Sequence
from dataclasses import KW_ONLY, dataclass, field
from functools import cached_property
from itertools import pairwise
from pathlib import Path
from typing import cast

import numpy as np
from numpy.typing import ArrayLike, NDArray

from hydrosandbox._checks import (
    check_angle,
    check_direction,
    check_items,
    check_name,
    check_positive,
    check_range,
    check_real,
    check_type,
    check_vec3,
    owner_text,
    refused,
)
from hydrosandbox._site import absolute_path, caller_folder, caller_site
from hydrosandbox.definition.airfoil import Airfoil
from hydrosandbox.definition.shape import Shape
from hydrosandbox.definition.source import ShapeSource
from hydrosandbox.definition.typed_shape import TypedShape
from hydrosandbox.errors import HsError, nearest
from hydrosandbox.handles import BODY, Control, Frame, Signal

Vec3 = tuple[float, float, float]
"""A vector of 3 components. In a located part: the axes of the craft file at zero joint angles
(see the module docstring, "Part coordinates")."""

Mat3 = tuple[Vec3, Vec3, Vec3]
"""A 3 x 3 matrix, by rows."""


class BodyDirection(tuple[float, float, float]):
    """A default direction of a part: a direction in body axes, also in a craft file in other
    axes. The craft does not turn it (`hydrosandbox.definition.axes`); it turns a direction that
    the person gives. It is equal to the plain tuple of its components, it hashes as that tuple,
    and its document is that tuple: a part with a default direction has the document and the
    identity of before.

    "Given" means a value that is not a `BodyDirection`. A default that a person copies from
    another part (`axis=other.axis`, where `other` has no `axis`) is the same `BodyDirection`
    object: it stays a default, a body direction, and it is not turned. A direction from a
    document is a plain tuple: it is given."""

    __slots__ = ()


FORWARD = BodyDirection((1.0, 0.0, 0.0))
"""Body forward (+x): the thrust direction of a propeller with no `axis`."""

DOWN = BodyDirection((0.0, 0.0, 1.0))
"""Body down (+z): the beam direction of a radar with no `boresight`."""

_SYMMETRY_TOL = 1e-9
"""Largest asymmetry of an inertia matrix, as a fraction of its largest term."""


def _set(record: object, name: str, value: object) -> None:
    object.__setattr__(record, name, value)


# The mechanism: joints, mounts and the actuators


_DEG = math.pi / 180.0
"""Radians in one degree: `limits_deg` becomes radians by `value * _DEG`, the expression of the
MiniPOC craft file (`DEG = math.pi / 180.0`), so that no limit moves by a bit (ruling T7)."""

_DEGREE_GUARD_RAD = 1.6
"""The largest size of a limit in radians: the guard of `hydrosandbox.units.angle_rad`."""

_ROTATION_TOL = 1e-9
"""Largest term of `R^T R - I` that a rotation matrix can have."""

IDENTITY: Mat3 = ((1.0, 0.0, 0.0), (0.0, 1.0, 0.0), (0.0, 0.0, 1.0))
"""The rotation that turns nothing."""


def rotation_error(matrix: NDArray[np.float64]) -> str | None:
    """Why `matrix` is not a proper rotation, or None if it is one."""
    if matrix.shape != (3, 3):
        return f"has the shape {matrix.shape}, give (3, 3)"
    if not np.all(np.isfinite(matrix)):
        return "has a term that is not finite"
    deviation = float(np.max(np.abs(matrix.T @ matrix - np.eye(3))))
    if deviation > _ROTATION_TOL:
        return f"is not orthonormal (largest term of R^T R - I is {deviation:g})"
    if np.linalg.det(matrix) < 0.0:
        return "has determinant -1: it is a reflection"
    return None


def _limits_rad(
    owner: str, limits_deg: object, limits_rad: object, site: str
) -> tuple[float, float]:
    """The travel in radians from exactly one of `limits_deg` and `limits_rad` (ruling T7).
    Degrees become radians by `value * _DEG`. Each limit must be at most 1.6 rad in size."""
    if (limits_deg is None) == (limits_rad is None):
        count = "both" if limits_deg is not None else "none"
        raise refused(
            owner, f"give exactly one of limits_deg and limits_rad ({count} given)", site,
            field="limits",
        )
    if limits_rad is not None:
        items = check_items(owner, "limits_rad", limits_rad, 2, site)
        limits = (
            check_angle(owner, "limits_rad", items[0], site),
            check_angle(owner, "limits_rad", items[1], site),
        )
        check_range(owner, "limits_rad", limits, site)
        return limits
    items = check_items(owner, "limits_deg", limits_deg, 2, site)
    degrees = (
        check_real(owner, "limits_deg", items[0], site),
        check_real(owner, "limits_deg", items[1], site),
    )
    check_range(owner, "limits_deg", degrees, site)
    limits = (degrees[0] * _DEG, degrees[1] * _DEG)
    if max(abs(limits[0]), abs(limits[1])) > _DEGREE_GUARD_RAD:
        raise refused(
            owner,
            f"limits_deg=({degrees[0]:g}, {degrees[1]:g}) is more than 1.6 rad in size; an "
            "angle of a joint, a flap or a moving panel is at most 1.6 rad",
            site,
            field="limits_deg",
        )
    return limits


def _frame_parent(owner: str, parent: object, site: str) -> None:
    if parent is not None and not isinstance(parent, Joint | Mount):
        raise refused(
            owner, f"parent is {type(parent).__name__}, give hs.Joint, hs.Mount or None", site,
            field="parent",
        )


@dataclass(frozen=True, init=False)
class Joint:
    """A revolute joint: a frame that turns about `axis` through `at_m` by its angle.

    `Joint(name, at_m, axis, *, limits_deg=None, limits_rad=None, parent=None)`:

    - `at_m` and `axis` are in the axes of the craft at zero joint angles, also for a joint
      with a parent (design 7.2). The craft computes the place in the parent.
    - The travel: give exactly one of `limits_deg` and `limits_rad` (ruling T7). The record
      keeps radians (`limits_rad`).
    - `parent`: the joint or the mount that carries this joint; None: the body.

    A part is on the joint by `on=joint`. The joint owns its signals: `angle` (rad, positive by
    the right-hand rule about `axis`), `rate` (rad/s) and its command `<name>_cmd`. In a craft
    file in other axes the craft turns `at_m` and `axis` with the rest: the angle is right-hand
    about the axis as written, and the motion is the same.
    """

    name: str
    at_m: Vec3
    axis: Vec3
    limits_rad: tuple[float, float]
    parent: Joint | Mount | None = None
    declared_at: str = field(default="", compare=False, repr=False)

    def __init__(
        self,
        name: str,
        at_m: Vec3,
        axis: Vec3,
        *,
        limits_deg: tuple[float, float] | None = None,
        limits_rad: tuple[float, float] | None = None,
        parent: Joint | Mount | None = None,
        declared_at: str | None = None,
    ) -> None:
        site = caller_site() if declared_at is None else declared_at
        check_name("joint", name, site)
        owner = owner_text("joint", name)
        _set(self, "name", name)
        _set(self, "at_m", check_vec3(owner, "at_m", at_m, site))
        _set(self, "axis", check_direction(owner, "axis", axis, site))
        _set(self, "limits_rad", _limits_rad(owner, limits_deg, limits_rad, site))
        _frame_parent(owner, parent, site)
        _set(self, "parent", parent)
        _set(self, "declared_at", site)

    @property
    def angle(self) -> Signal:
        """The joint angle, positive by the right-hand rule about `axis`."""
        return Signal(self.name, "angle", "rad")

    @property
    def rate(self) -> Signal:
        """The joint rate."""
        return Signal(self.name, "rate", "rad/s")

    @property
    def command(self) -> Control:
        """The command of the joint angle, `<name>_cmd` (ruling T5)."""
        return Control(f"{self.name}_cmd", "rad")


@dataclass(frozen=True)
class Mount:
    """A fixed frame: a place `at_m` and a constant `rotation` (ruling T2).

    `at_m` is in the axes of the craft at zero joint angles, as the place of a joint.
    `rotation` maps the axes of the mount to the axes of its parent (rows; None: no turn); in a
    craft file in other axes the craft turns it to `R Q R^T` (`hydrosandbox.definition.axes`). A
    part on a mount does not move with it: its points are in the axes of the craft. A joint on
    a turned mount has its axis in the axes of the craft; the craft turns it into the mount.
    """

    name: str
    at_m: Vec3
    rotation: Mat3 | None = None
    _: KW_ONLY
    parent: Joint | Mount | None = None
    declared_at: str = field(default_factory=caller_site, compare=False, repr=False)

    def __post_init__(self) -> None:
        site = self.declared_at
        check_name("mount", self.name, site)
        owner = owner_text("mount", self.name)
        _set(self, "at_m", check_vec3(owner, "at_m", self.at_m, site))
        if self.rotation is not None:
            rows = check_items(owner, "rotation", self.rotation, 3, site)
            matrix: Mat3 = (
                check_vec3(owner, "rotation", rows[0], site),
                check_vec3(owner, "rotation", rows[1], site),
                check_vec3(owner, "rotation", rows[2], site),
            )
            problem = rotation_error(np.array(matrix))
            if problem is not None:
                raise refused(owner, f"rotation {problem}", site, field="rotation",
                              rotation=matrix)
            _set(self, "rotation", matrix)
        _frame_parent(owner, self.parent, site)


@dataclass(frozen=True, init=False)
class FirstOrder:
    """A first-order actuator: it drives one thing or several (a joint, a flap, a moving panel, a
    propeller).

    `FirstOrder(name, drives, time_constant_s, *, limits=None, rate_limit=None)`:

    - `drives`: one thing, or a list of things with one unit (rad, or rev/s). The record keeps a
      tuple. The travels of several things must have a common range: one command drives them.
    - The command: the command of the thing when it drives one thing (`<thing>_cmd`); else one
      command `<name>_cmd` for all (ruling T5).
    - `limits`: None, or a limit of the command in the unit of the things (rad or rev/s). It
      must be inside the travel of each thing. In a time march the command is clipped to it,
      else to the travel of each thing (ruling T6).
    - The law: over a step the value goes from `v` to `c + (v - c) exp(-dt / tau)`, with `c`
      the clipped command (`hydrosandbox.sim.actuators.first_order`).
    - `rate_limit`: None, or the largest rate of the value, > 0, in the unit of the things per
      second (rad/s or rev/s^2): the ramp of a motor drive. The rate of the lag is clipped to it.
    """

    name: str
    drives: tuple[Thing, ...]
    time_constant_s: float
    limits: tuple[float, float] | None = None
    rate_limit: float | None = None
    declared_at: str = field(default="", compare=False, repr=False)

    def __init__(
        self,
        name: str,
        drives: Thing | Sequence[Thing],
        time_constant_s: float,
        *,
        limits: tuple[float, float] | None = None,
        rate_limit: float | None = None,
        declared_at: str | None = None,
    ) -> None:
        site = caller_site() if declared_at is None else declared_at
        check_name("actuator", name, site)
        owner = owner_text("actuator", name)
        given: tuple[object, ...] = (
            (drives,) if isinstance(drives, Joint | Flap | MovingPanel | Propeller)
            else check_items(owner, "drives", drives, None, site)
        )
        if not given:
            raise refused(owner, "drives is empty, give one thing or more", site,
                          field="drives")
        for thing in given:
            if not isinstance(thing, Joint | Flap | MovingPanel | Propeller):
                raise refused(
                    owner,
                    f"drives holds a {type(thing).__name__}, give hs.Joint, hs.Flap, "
                    "hs.MovingPanel or hs.Propeller",
                    site,
                    field="drives",
                )
        things = cast(tuple[Thing, ...], given)
        names = [thing.name for thing in things]
        twice = sorted({name for name in names if names.count(name) > 1})
        if twice:
            raise refused(owner, f"drives names {', '.join(twice)} two times", site,
                          field="drives")
        units = list(dict.fromkeys(unit_of(thing) for thing in things))
        if len(units) > 1:
            raise refused(
                owner,
                f"drives things with the units {' and '.join(units)}; one actuator drives "
                "things of one unit",
                site,
                field="drives",
            )
        if len(things) > 1:
            travels = [travel_of(thing) for thing in things]
            if not max(low for low, _ in travels) < min(high for _, high in travels):
                shown = " and ".join(
                    f"{thing.name} ({low:g}, {high:g}) {units[0]}"
                    for thing, (low, high) in zip(things, travels, strict=True)
                )
                raise refused(
                    owner,
                    f"the travels of {shown} have no common range; one command drives them",
                    site,
                    field="drives",
                    things=names,
                )
        _set(self, "name", name)
        _set(self, "drives", things)
        _set(self, "time_constant_s",
             check_positive(owner, "time_constant_s", time_constant_s, site))
        if limits is not None:
            items = check_items(owner, "limits", limits, 2, site)
            pair = (
                check_real(owner, "limits", items[0], site),
                check_real(owner, "limits", items[1], site),
            )
            check_range(owner, "limits", pair, site)
            for thing in things:
                low, high = travel_of(thing)
                if not low <= pair[0] < pair[1] <= high:
                    raise refused(
                        owner,
                        f"limits=({pair[0]:g}, {pair[1]:g}) {units[0]} is not inside the "
                        f"travel ({low:g}, {high:g}) {units[0]} of {thing.name}",
                        site,
                        field="limits",
                        thing=thing.name,
                    )
            limits = pair
        _set(self, "limits", limits)
        _set(self, "rate_limit", None if rate_limit is None
             else check_positive(owner, "rate_limit", rate_limit, site))
        _set(self, "declared_at", site)

    @property
    def unit(self) -> str:
        """The unit of the things and of the command: `"rad"` or `"rev/s"`."""
        return unit_of(self.drives[0])

    @property
    def command(self) -> Control:
        """The command: that of the thing for one thing, else `<name>_cmd` (ruling T5)."""
        if len(self.drives) == 1:
            return self.drives[0].command
        return Control(f"{self.name}_cmd", self.unit)


# Lifting surfaces


@dataclass(frozen=True)
class Section:
    """A foil or strut section: leading-edge point, chord, airfoil and twist.

    `le_m` is in the axes of the craft file at zero joint angles (module docstring, "Part
    coordinates"). The airfoil is the shape of the part in the section plane (after the turn of
    a craft in other axes): the plane that holds the body x axis and is normal to the lateral
    direction `m` of the section (module docstring, "Section order and section plane").
    `twist_rad` turns the chord in the section plane, right-hand about `m`, through the leading
    edge: a positive twist moves the trailing edge toward the lower side. At zero twist the chord
    direction is -x of the body.

    Between two sections the surface is ruled: a straight line joins each point of one section
    to the point at the same chordwise place on the next. So the airfoil of a part with two
    different airfoils changes from one to the other along the segment.
    """

    le_m: Vec3
    chord_m: float
    airfoil: Airfoil
    twist_rad: float = 0.0
    declared_at: str = field(default_factory=caller_site, compare=False, repr=False)

    def __post_init__(self) -> None:
        site = self.declared_at
        owner = "section"
        _set(self, "le_m", check_vec3(owner, "le_m", self.le_m, site))
        _set(self, "chord_m", check_positive(owner, "chord_m", self.chord_m, site))
        check_type(owner, "airfoil", self.airfoil, Airfoil, site)
        _set(self, "twist_rad", check_angle(owner, "twist_rad", self.twist_rad, site))


@dataclass(frozen=True, init=False)
class Flap:
    """A trailing-edge flap of a foil, with a name: a thing that turns.

    `Flap(name, hinge_x_over_c=None, *, limits_deg=None, limits_rad=None, eta=None,
    span_m=None, elements=None, lift_effect=1.0)`:

    - `hinge_x_over_c`: the hinge, a fraction of the chord in (0, 1). None: the hinge of the
      shape source of the foil (`ShapeSource.flap_hinge`). A foil with sections (a typed foil)
      refuses a flap with no hinge.
    - The place along the span: give one of `eta`, `span_m` and `elements`, not two. With none,
      the flap covers the whole span: `eta` is `(0.0, 1.0)`.
    - `eta = (from, to)`: fractions of the span length along the leading-edge line,
      `0 <= from < to <= 1`.
    - `span_m`: a mapping from an element name of the shape to `(from_m, to_m)`, the range in
      metres along the leading-edge line of that element, from its end that is nearer to the
      plane y = 0 of the craft axes (ruling W10). The shape source of the foil gives the `eta`
      range (`ShapeSource.flap_range`). The record keeps a tuple of `(name, (from_m, to_m))`,
      in the order of the names; `eta` is then None. A typed foil refuses a flap with `span_m`.
    - `elements`: one element name or a sequence of names. The flap covers the whole of each
      named element of the shape of the foil. The elements must be neighbours along the span (in
      any order of the names). The `eta` range is the range of the breaks of the part, so it is
      exact at each incidence, where a length in metres is not. The record keeps a tuple of the
      names, sorted by name (as `span_m`); `eta` is then None. A typed foil refuses a flap with
      `elements`.
    - The travel: give exactly one of `limits_deg` and `limits_rad` (ruling T7). The record
      keeps radians (`limits_rad`).
    - `lift_effect`: the lift effect of the flap against the smooth, sealed flap of the section
      tables, in (0, 1]. The tables have no hinge gap. An open gap makes the flap less effective
      (`phillips2004` section 1.7: "reduced by 20 percent" for a flap with no seal; `grumman1965`
      Table 3.3.1.5-I). The lift of the strips of the flap is the table lift at the flap angle
      times `lift_effect` (`solver.lift_tables.strip_lift`). The drag and the hinge moment keep
      the true angle, and `Solve.lift="lattice"` does not read this value. 1.0: a sealed flap.

    The flap keeps the values that the person gave. The readers ask the foil for the hinge and
    the `eta` range that they use (`flap_hinge`, `flap_range`): a flap is not copied with
    resolved values, because the craft finds a driven thing by its name and `==`.

    The flap owns its signals: `angle` (rad), `rate` (rad/s) and its command `<name>_cmd`. A
    positive flap angle is right-hand about the lateral direction `m` at the flap: it moves the
    trailing edge toward the lower side. No code of this stage uses the sign.
    """

    name: str
    hinge_x_over_c: float | None
    limits_rad: tuple[float, float]
    # The default (0.0, 1.0) is the default of the document: a flap on the whole span has the
    # identity of before (`hydrosandbox.project.document`).
    eta: tuple[float, float] | None = (0.0, 1.0)
    span_m: tuple[tuple[str, tuple[float, float]], ...] | None = None
    elements: tuple[str, ...] | None = None
    lift_effect: float = 1.0
    declared_at: str = field(default="", compare=False, repr=False)

    def __init__(
        self,
        name: str,
        hinge_x_over_c: float | None = None,
        *,
        limits_deg: tuple[float, float] | None = None,
        limits_rad: tuple[float, float] | None = None,
        eta: tuple[float, float] | None = None,
        span_m: Mapping[str, tuple[float, float]]
        | Iterable[tuple[str, tuple[float, float]]]
        | None = None,
        elements: str | Iterable[str] | None = None,
        lift_effect: float = 1.0,
        declared_at: str | None = None,
    ) -> None:
        site = caller_site() if declared_at is None else declared_at
        check_name("flap", name, site)
        owner = owner_text("flap", name)
        hinge: float | None = None
        if hinge_x_over_c is not None:
            hinge = check_real(owner, "hinge_x_over_c", hinge_x_over_c, site)
            if not 0.0 < hinge < 1.0:
                raise refused(
                    owner, f"hinge_x_over_c={hinge:g} must be in (0, 1)", site, value=hinge
                )
        given = [
            label
            for label, value in (("eta", eta), ("span_m", span_m), ("elements", elements))
            if value is not None
        ]
        if len(given) > 1:
            listed = f"{', '.join(given[:-1])} and {given[-1]}"
            both = "both" if len(given) == 2 else "all"
            raise refused(
                owner,
                f"{listed} are {both} given; give the place of the flap one time: eta (a "
                "fraction of the span), span_m (metres along the elements) or elements (whole "
                "elements)",
                site,
                field=given[0],
            )
        place: tuple[float, float] | None = None
        spans: tuple[tuple[str, tuple[float, float]], ...] | None = None
        names: tuple[str, ...] | None = None
        if span_m is not None:
            spans = _span_m(owner, span_m, site)
        elif elements is not None:
            names = _elements(owner, elements, site)
        else:
            place = check_eta(owner, (0.0, 1.0) if eta is None else eta, site)
        effect = check_real(owner, "lift_effect", lift_effect, site)
        if not 0.0 < effect <= 1.0:
            raise refused(owner, f"lift_effect={effect:g} must be in (0, 1]", site,
                          field="lift_effect", value=effect)
        _set(self, "name", name)
        _set(self, "hinge_x_over_c", hinge)
        _set(self, "limits_rad", _limits_rad(owner, limits_deg, limits_rad, site))
        _set(self, "eta", place)
        _set(self, "span_m", spans)
        _set(self, "elements", names)
        _set(self, "lift_effect", effect)
        _set(self, "declared_at", site)

    @property
    def angle(self) -> Signal:
        """The flap angle (module docstring, "Flap sign")."""
        return Signal(self.name, "angle", "rad")

    @property
    def rate(self) -> Signal:
        """The flap rate."""
        return Signal(self.name, "rate", "rad/s")

    @property
    def command(self) -> Control:
        """The command of the flap angle, `<name>_cmd` (ruling T5)."""
        return Control(f"{self.name}_cmd", "rad")


@dataclass(frozen=True, init=False)
class MovingPanel:
    """A moving panel of a foil, with a name: a span range of the foil that turns as one piece
    about a pivot line (an all-moving surface). It is a thing that turns.

    `MovingPanel(name, pivot_x_over_c=0.25, *, sections, limits_deg=None, limits_rad=None)`:

    - `pivot_x_over_c`: the pivot, a fraction of the chord in [0, 1]. The pivot line is the
      straight line through the points at this chord fraction of the first and the last section
      of the panel.
    - `sections = (i, j)`: the panel covers the foil from section `i` to section `j`, indices of
      `Foil.sections` with `0 <= i < j`. The foil refuses `j` past its last section. An index is
      exact; a fraction of the span is not, so the panel has no `eta`.
    - The travel: give exactly one of `limits_deg` and `limits_rad` (as `Flap`). The record
      keeps radians (`limits_rad`).

    A panel is not a flap: it has no hinge edge and no hinge table. A foil has flaps or panels,
    not both. Only a typed foil (a foil with sections) takes a panel.

    The panel owns its signals: `angle` (rad), `rate` (rad/s) and its command `<name>_cmd`. A
    positive panel angle is right-hand about the lateral direction `m` of the foil: it moves the
    trailing edge toward the lower side, as a positive flap angle does.
    """

    name: str
    pivot_x_over_c: float
    sections: tuple[int, int]
    limits_rad: tuple[float, float]
    declared_at: str = field(default="", compare=False, repr=False)

    def __init__(
        self,
        name: str,
        pivot_x_over_c: float = 0.25,
        *,
        sections: tuple[int, int],
        limits_deg: tuple[float, float] | None = None,
        limits_rad: tuple[float, float] | None = None,
        declared_at: str | None = None,
    ) -> None:
        site = caller_site() if declared_at is None else declared_at
        check_name("panel", name, site)
        owner = owner_text("panel", name)
        pivot = check_real(owner, "pivot_x_over_c", pivot_x_over_c, site)
        if not 0.0 <= pivot <= 1.0:
            raise refused(owner, f"pivot_x_over_c={pivot:g} must be in [0, 1]", site,
                          field="pivot_x_over_c", value=pivot)
        _set(self, "name", name)
        _set(self, "pivot_x_over_c", pivot)
        _set(self, "sections", _panel_sections(owner, sections, site))
        _set(self, "limits_rad", _limits_rad(owner, limits_deg, limits_rad, site))
        _set(self, "declared_at", site)

    @property
    def angle(self) -> Signal:
        """The panel angle (class docstring for the sign)."""
        return Signal(self.name, "angle", "rad")

    @property
    def rate(self) -> Signal:
        """The panel rate."""
        return Signal(self.name, "rate", "rad/s")

    @property
    def command(self) -> Control:
        """The command of the panel angle, `<name>_cmd` (as `Flap`)."""
        return Control(f"{self.name}_cmd", "rad")


def panel_range(panel: MovingPanel) -> tuple[int, int]:
    """The section range `(i, j)` of `panel`: indices of the sections of its foil. A reader out
    of `definition/` calls this function, not `.sections`: the guard
    `tests/definition/test_no_section_reader.py` reads each `.sections` as the sections of a
    lifting part (their geometry), which only the shape reads."""
    return panel.sections


def _panel_sections(owner: str, sections: object, site: str) -> tuple[int, int]:
    """`sections` of a panel as a pair `(i, j)` of integers with `0 <= i < j`. A `bool` and a
    float are refused: a section index is exact."""
    items = check_items(owner, "sections", sections, 2, site)
    for item in items:
        if isinstance(item, bool | np.bool_) or not isinstance(item, int | np.integer):
            raise refused(
                owner,
                f"sections holds {item!r}, a {type(item).__name__}; give two section indices "
                "(int)",
                site,
                field="sections",
            )
    first, last = int(cast(int, items[0])), int(cast(int, items[1]))
    if not 0 <= first < last:
        raise refused(owner, f"sections=({first}, {last}): give 0 <= i < j", site,
                      field="sections", sections=[first, last])
    return (first, last)


def _panel_rule(
    owner: str, panels: tuple[MovingPanel, ...], sections: int, flaps: int, typed: bool,
    site: str,
) -> None:
    """The panels of one foil: only on a typed foil, not with flaps, each in the sections of the
    foil, and no two that overlap (two panels can share one section: the end of one is the start
    of the next)."""
    if not panels:
        return
    if not typed:
        raise refused(
            owner,
            "a foil with a shape source takes no moving panel; give the foil by sections",
            site,
            field="panels",
        )
    if flaps:
        raise refused(owner, "the foil has flaps and moving panels; give one kind, not both",
                      site, field="panels")
    for panel in panels:
        if panel.sections[1] >= sections:
            raise refused(
                owner,
                f"the panel {panel.name!r} has sections={panel.sections}; the foil has "
                f"{sections} sections, give j <= {sections - 1}",
                site,
                field="panels",
                panel=panel.name,
            )
    ordered = sorted(panels, key=lambda panel: panel.sections[0])
    for first, second in pairwise(ordered):
        if second.sections[0] < first.sections[1]:
            raise refused(
                owner,
                f"the panels {first.name!r} at sections {first.sections} and {second.name!r} "
                f"at sections {second.sections} overlap",
                site,
                field="panels",
                panel_sites=[first.declared_at, second.declared_at],
            )


def check_eta(owner: str, eta: object, site: str) -> tuple[float, float]:
    """`eta` as a range `(from, to)` of floats with `0 <= from < to <= 1`."""
    items = check_items(owner, "eta", eta, 2, site)
    eta_from = check_real(owner, "eta", items[0], site)
    eta_to = check_real(owner, "eta", items[1], site)
    if not 0.0 <= eta_from < eta_to <= 1.0:
        raise refused(
            owner,
            f"eta=({eta_from:g}, {eta_to:g}): give 0 <= from < to <= 1",
            site,
            eta_from=eta_from,
            eta_to=eta_to,
        )
    return (eta_from, eta_to)


def _elements(owner: str, elements: object, site: str) -> tuple[str, ...]:
    """`elements` of a flap as a tuple of names, sorted by name. One text is one
    name. Refuses a value that is not a text or a sequence, no name, a name that is not a text
    and a name that comes two times."""
    given: object = (elements,) if isinstance(elements, str) else elements
    names = check_items(owner, "elements", given, None, site)
    if not names:
        raise refused(owner, "elements has no element; give one element name or more", site,
                      field="elements")
    found: list[str] = []
    for name in names:
        if not isinstance(name, str) or not name:
            raise refused(owner, f"elements: the element name {name!r} is not a text", site,
                          field="elements")
        if name in found:
            raise refused(owner, f"elements: the element {name!r} comes two times", site,
                          field="elements", element=name)
        found.append(name)
    return tuple(sorted(found))


def _span_m(
    owner: str, span_m: object, site: str
) -> tuple[tuple[str, tuple[float, float]], ...]:
    """`span_m` of a flap as a tuple of `(element name, (from_m, to_m))`, in the order of the
    names. Refuses a value that is not a mapping or pairs, no element, a name that is not a text
    or that comes two times, and a range that is not `0 <= from_m < to_m`."""
    given: object = span_m
    if isinstance(span_m, Mapping):
        given = tuple(cast(Mapping[object, object], span_m).items())
    pairs = check_items(owner, "span_m", given, None, site)
    if not pairs:
        raise refused(owner, "span_m has no element; give one element name or more", site,
                      field="span_m")
    found: dict[str, tuple[float, float]] = {}
    for pair in pairs:
        items = check_items(owner, "span_m", pair, 2, site)
        name = items[0]
        if not isinstance(name, str) or not name:
            raise refused(owner, f"span_m: the element name {name!r} is not a text", site,
                          field="span_m")
        if name in found:
            raise refused(owner, f"span_m: the element {name!r} comes two times", site,
                          field="span_m", element=name)
        ends = check_items(owner, f"span_m[{name!r}]", items[1], 2, site)
        start = check_real(owner, f"span_m[{name!r}]", ends[0], site)
        end = check_real(owner, f"span_m[{name!r}]", ends[1], site)
        if not 0.0 <= start < end:
            raise refused(
                owner,
                f"span_m[{name!r}]=({start:g}, {end:g}) m: give 0 <= from_m < to_m",
                site,
                field="span_m",
                element=name,
            )
        found[name] = (start, end)
    return tuple(sorted(found.items()))


def _sections(owner: str, sections: object, site: str) -> tuple[Section, ...]:
    items = check_items(owner, "sections", sections, None, site)
    if len(items) < 2:
        raise refused(owner, f"{len(items)} section(s), give 2 or more", site, count=len(items))
    for item in items:
        check_type(owner, "a section", item, Section, site)
    return tuple(item for item in items if isinstance(item, Section))


type FlapPlace = tuple[float, tuple[float, float]]
"""The hinge and the `eta` range of a flap on its foil, as the readers use them."""


def _flap_rule(
    owner: str, flaps: tuple[Flap, ...], places: tuple[FlapPlace, ...], site: str
) -> None:
    """The flaps of one foil share one `hinge_x_over_c` and do not overlap in `eta`. `places`
    gives the hinge and the `eta` range of each flap, in the order of `flaps`."""
    hinges = list(dict.fromkeys(hinge for hinge, _ in places))
    if len(hinges) > 1:
        shown = ", ".join(f"{hinge:g}" for hinge in hinges)
        raise refused(
            owner,
            f"the flaps have hinge_x_over_c {shown}; the flaps of a foil share one hinge_x_over_c",
            site,
            hinges=hinges,
        )
    ordered = sorted(zip(flaps, places, strict=True), key=lambda item: item[1][1][0])
    for (first, (_, one)), (second, (_, two)) in pairwise(ordered):
        if two[0] < one[1]:
            raise refused(
                owner,
                f"the flaps at eta ({one[0]:g}, {one[1]:g}) and "
                f"({two[0]:g}, {two[1]:g}) overlap",
                site,
                eta=[one, two],
                flap_sites=[first.declared_at, second.declared_at],
            )


def flap_range(part: Foil | Strut, flap: Flap) -> tuple[float, float]:
    """The `eta` range `(from, to)` of `flap` on the foil `part`: the `eta` of the flap, or for a
    flap given by `span_m` or `elements` the range that the shape of the foil gives. For a typed
    foil it is `flap.eta`, the same object. Each reader of the place of a flap calls this
    function (the lattice, the scene); the flap object is not copied (class `Flap`)."""
    foil = _foil_of(part, flap)
    return foil._flap_places[_flap_index(foil, flap)][1]


def flap_hinge(part: Foil | Strut, flap: Flap) -> float:
    """The hinge of `flap` on the foil `part`, a fraction of the chord: `flap.hinge_x_over_c`, or
    for a flap with no hinge the hinge that the shape source of the foil gives. For a typed foil
    it is `flap.hinge_x_over_c`, the same float. Each reader of the hinge of a flap calls this
    function (the lattice, the drag tables)."""
    foil = _foil_of(part, flap)
    return foil._flap_places[_flap_index(foil, flap)][0]


def _foil_of(part: Foil | Strut, flap: Flap) -> Foil:
    """`part` as a foil. Refuses a strut: a strut has no flap."""
    if isinstance(part, Foil):
        return part
    raise refused(
        owner_text("strut", part.name),
        f"the flap {flap.name!r} is not a flap of this strut: a strut has no flap",
        part.declared_at,
        flap=flap.name,
    )


def _flap_index(part: Foil, flap: Flap) -> int:
    """The index of `flap` in `part.flaps`: the same object first, else an equal flap. Refuses a
    flap that is not a flap of `part`."""
    for index, item in enumerate(part.flaps):
        if item is flap:
            return index
    for index, item in enumerate(part.flaps):
        if item == flap:
            return index
    raise refused(
        owner_text("foil", part.name),
        f"the flap {flap.name!r} is not a flap of this foil",
        part.declared_at,
        flap=flap.name,
    )


def _shape_fields(owner: str, sections: object, source: object, site: str) -> tuple[Section, ...]:
    """The sections of a lifting part: 2 or more for a typed part (no source), none for a part
    with a source. Refuses both and neither, and a source that is not a `ShapeSource`."""
    if source is None:
        if isinstance(sections, tuple | list) and not sections:
            raise refused(
                owner,
                "no sections and no source; give 2 or more sections (a typed part) or source= "
                "(a shape source)",
                site,
                field="sections",
            )
        return _sections(owner, sections, site)
    check_type(owner, "source", source, ShapeSource, site)
    items = check_items(owner, "sections", sections, None, site)
    if items:
        raise refused(
            owner,
            f"{len(items)} section(s) and a source are given; give sections (a typed part) or "
            "a source, not both",
            site,
            field="source",
        )
    return ()


def _source_shape(source: ShapeSource, owner: str, name: str, site: str) -> Shape:
    """The shape that `source` gives for the part `name`. Refuses a value that is not a
    `Shape`."""
    shape = source.shape(owner, name, site)
    if not isinstance(shape, Shape):  # pyright: ignore[reportUnnecessaryIsInstance]
        raise refused(
            owner,
            f"the shape source {source.kind!r} gives a {type(shape).__name__}, not a Shape",
            site,
            field="source",
        )
    return shape


def _typed_places(owner: str, flaps: tuple[Flap, ...], site: str) -> tuple[FlapPlace, ...]:
    """The hinge and the `eta` of each flap of a typed foil, the values of the flaps. Refuses a
    flap with no hinge, a flap given by `span_m` and a flap given by `elements`: a typed foil has
    no source to give them."""
    places: list[FlapPlace] = []
    for flap in flaps:
        if flap.hinge_x_over_c is None:
            raise refused(
                owner,
                f"the flap {flap.name!r} has no hinge_x_over_c; a foil with sections has no "
                "source to give the hinge: give hinge_x_over_c",
                site,
                field="flaps",
                flap=flap.name,
            )
        if flap.eta is None:
            by = "elements" if flap.elements is not None else "span_m"
            raise refused(
                owner,
                f"the flap {flap.name!r} is given by {by}; a foil with sections has no "
                "elements: give eta",
                site,
                field="flaps",
                flap=flap.name,
            )
        places.append((flap.hinge_x_over_c, flap.eta))
    return tuple(places)


def _asked[**P, T](owner: str, flap: Flap, call: Callable[P, T], *args: P.args,
                   **kwargs: P.kwargs) -> T:
    """`call(*args, **kwargs)`, a call of the shape source for `flap` of the foil `owner`. An
    error of the package that the source raises gets the foil and the flap before its message
    and the flap name in its data."""
    try:
        return call(*args, **kwargs)
    except HsError as error:
        raise type(error)(
            f"{owner}, the flap {flap.name!r}: {error.message}",
            data={**error.data, "flap": flap.name},
        ) from error


def _element_range(owner: str, flap: Flap, shape: Shape, site: str) -> tuple[float, float]:
    """The `eta` range of a flap given by `elements`: from the lowest start to the highest end of
    the named elements of `shape`. Refuses a name that is not an element of the shape (with the
    nearest name) and elements that are not neighbours along the span."""
    names = [element.name for element in shape.elements]
    found: list[int] = []
    assert flap.elements is not None  # the caller asks for a flap given by elements
    for name in flap.elements:
        if name not in names:
            near = nearest(name, names)
            hint = f"; did you mean {near}?" if near is not None else ""
            raise refused(
                f"{owner}, the flap {flap.name!r}",
                f"elements names the element {name!r}, which is not an element of the part "
                f"(elements: {', '.join(names)}){hint}",
                site,
                element=name,
                known=names,
                flap=flap.name,
            )
        found.append(names.index(name))
    found.sort()
    for before, after in pairwise(found):
        if after != before + 1:
            raise refused(
                f"{owner}, the flap {flap.name!r}",
                f"elements names {names[before]!r} and {names[after]!r}, which are not "
                "neighbours along the span; a flap is one range",
                site,
                elements=[names[before], names[after]],
                flap=flap.name,
            )
    chosen = [shape.elements[index] for index in found]
    return (chosen[0].eta_from, chosen[-1].eta_to)


def _source_places(part: Foil, source: ShapeSource, owner: str) -> tuple[FlapPlace, ...]:
    """The hinge and the `eta` range of each flap of the foil `part` with the source `source`:
    the values of the flap, else the values of the source. Each value of the source is checked,
    then the flap rule."""
    site = part.declared_at
    shape = part.shape
    places: list[FlapPlace] = []
    for flap in part.flaps:
        what = f"the flap {flap.name!r}"
        eta = flap.eta
        if eta is None and flap.elements is not None:
            eta = check_eta(
                f"{owner}, {what} (elements)", _element_range(owner, flap, shape, site), site
            )
        elif eta is None:
            spans = cast(tuple[tuple[str, tuple[float, float]], ...], flap.span_m)
            given = _asked(owner, flap, source.flap_range, shape, spans)
            eta = check_eta(f"{owner}, {what} (span_m)", given, site)
        hinge = flap.hinge_x_over_c
        if hinge is None:
            asked = _asked(owner, flap, source.flap_hinge, shape, eta)
            hinge = check_real(f"{owner}, {what}", "hinge_x_over_c", asked, site)
            if not 0.0 < hinge < 1.0:
                raise refused(
                    owner,
                    f"the source gives {what} the hinge_x_over_c {hinge:g}; it must be in (0, 1)",
                    site,
                    field="flaps",
                    flap=flap.name,
                )
        places.append((hinge, eta))
    found = tuple(places)
    _flap_rule(owner, part.flaps, found, site)
    return found


END_NAMES = ("first", "last")
"""The names of the two ends of a lifting part in `ends_on` (design 6.3): `"first"` is the end at
`eta` 0 (the first section), `"last"` the end at `eta` 1 (the last section)."""


class EndsOn(Mapping[str, "Foil | Strut"]):
    """The ends of a lifting part that stand on other lifting parts (`ends_on` of a `Foil` or a
    `Strut`, design 6.3): a read-only mapping from an end name (`END_NAMES`) to the part that the
    end stands on, in the order of `END_NAMES`. It compares as a mapping, it hashes (so the part
    stays hashable) and it goes through `pickle` and `copy`."""

    __slots__ = ("_items",)

    def __init__(self, items: Iterable[tuple[str, Foil | Strut]]) -> None:
        self._items: tuple[tuple[str, Foil | Strut], ...] = tuple(items)

    def __getitem__(self, end: str) -> Foil | Strut:
        for name, part in self._items:
            if name == end:
                return part
        raise KeyError(end)

    def __iter__(self) -> Iterator[str]:
        return (name for name, _ in self._items)

    def __len__(self) -> int:
        return len(self._items)

    def __hash__(self) -> int:
        return hash(self._items)

    def __eq__(self, other: object) -> bool:
        if isinstance(other, EndsOn):
            return self._items == other._items
        return super().__eq__(other)

    def __repr__(self) -> str:
        return "{" + ", ".join(f"{name!r}: {part.name!r}" for name, part in self._items) + "}"

    def __reduce__(self) -> tuple[type[EndsOn], tuple[tuple[tuple[str, Foil | Strut], ...]]]:
        return (EndsOn, (self._items,))


def _ends_on(owner: str, name: str, ends_on: object, site: str) -> EndsOn | None:
    """`ends_on` as an `EndsOn`, or None for None and for an empty mapping. Refuses a value that
    is not a mapping, an end name that is not in `END_NAMES`, a part that is not a `Foil` or a
    `Strut`, and an end on a part with the name of this part."""
    if ends_on is None:
        return None
    if not isinstance(ends_on, Mapping):
        raise refused(
            owner,
            f"ends_on is {type(ends_on).__name__}, give a mapping from an end ('first' or "
            "'last') to a Foil or a Strut, or None",
            site,
            field="ends_on",
        )
    given = cast(Mapping[object, object], ends_on)
    unknown = [str(end) for end in given if end not in END_NAMES]
    if unknown:
        raise refused(
            owner,
            f"ends_on has the end(s) {', '.join(repr(end) for end in unknown)}; an end is "
            "'first' (eta 0, the first section) or 'last' (eta 1, the last section)",
            site,
            field="ends_on",
            unknown=unknown,
            known=list(END_NAMES),
        )
    items: list[tuple[str, Foil | Strut]] = []
    for end in END_NAMES:
        if end not in given:
            continue
        other = given[end]
        if not isinstance(other, Foil | Strut):
            raise refused(
                owner,
                f"ends_on[{end!r}] is {type(other).__name__}, give the Foil or the Strut that "
                "the end stands on",
                site,
                field="ends_on",
                end=end,
            )
        if other.name == name:
            raise refused(
                owner,
                f"ends_on[{end!r}] is a part with the name of this part; an end stands on "
                "another part",
                site,
                field="ends_on",
                end=end,
            )
        items.append((end, other))
    return EndsOn(items) if items else None


def _end_gap_m(
    owner: str, end_gap_m: object, ends_on: EndsOn | None, site: str
) -> tuple[tuple[str, float], ...] | None:
    """`end_gap_m` as a tuple of `(end name, length in m)` in the order of `END_NAMES`, or None
    for None and for an empty mapping. It takes a mapping, or the tuple form of the record
    (`dataclasses.replace` makes the part again from its fields). Refuses a value that is not a
    mapping, an end that comes two times in the tuple form, an end name that is not in
    `END_NAMES`, a length that is not a finite number above 0, and an end that `ends_on` does not
    declare (rule 3 of the POC craft design, 6.3)."""
    if end_gap_m is None:
        return None
    given: object = end_gap_m
    if isinstance(end_gap_m, tuple) and all(
        isinstance(item, tuple) and len(cast(tuple[object, ...], item)) == 2
        for item in cast(tuple[object, ...], end_gap_m)
    ):
        pairs = cast(tuple[tuple[object, object], ...], end_gap_m)
        names = [end for end, _ in pairs]
        twice = next((end for end in names if names.count(end) > 1), None)
        if twice is not None:
            raise refused(
                owner,
                f"end_gap_m has the end {twice!r} {names.count(twice)} times; give each end one "
                "time",
                site,
                field="end_gap_m",
                end=str(twice),
            )
        given = dict(pairs)
    if not isinstance(given, Mapping):
        raise refused(
            owner,
            f"end_gap_m is {type(end_gap_m).__name__}, give a mapping from an end ('first' or "
            "'last') to a length in m, or None",
            site,
            field="end_gap_m",
        )
    lengths = cast(Mapping[object, object], given)
    unknown = [str(end) for end in lengths if end not in END_NAMES]
    if unknown:
        raise refused(
            owner,
            f"end_gap_m has the end(s) {', '.join(repr(end) for end in unknown)}; an end is "
            "'first' (eta 0, the first section) or 'last' (eta 1, the last section)",
            site,
            field="end_gap_m",
            unknown=unknown,
            known=list(END_NAMES),
        )
    free = [end for end in END_NAMES if end in lengths and (ends_on is None or end not in ends_on)]
    if free:
        raise refused(
            owner,
            f"end_gap_m has the end(s) {', '.join(repr(end) for end in free)}, which ends_on "
            "does not declare; give a length only for an end of ends_on",
            site,
            field="end_gap_m",
            ends=free,
        )
    items = tuple(
        (end, check_positive(owner, f"end_gap_m[{end!r}]", lengths[end], site))
        for end in END_NAMES
        if end in lengths
    )
    return items or None


def _faired_ends(owner: str, faired_ends: object, site: str) -> tuple[str, ...]:
    """`faired_ends` as a tuple of end names in the order of `END_NAMES`. Refuses a value that is
    not a tuple or a list, an end name that is not in `END_NAMES`, and an end that comes two
    times."""
    if not isinstance(faired_ends, (tuple, list)):
        raise refused(
            owner,
            f"faired_ends is {type(faired_ends).__name__}, give a tuple of ends, for example "
            "('last',)",
            site,
            field="faired_ends",
        )
    ends = cast(Sequence[object], faired_ends)
    unknown = [str(end) for end in ends if end not in END_NAMES]
    if unknown:
        raise refused(
            owner,
            f"faired_ends has the end(s) {', '.join(repr(end) for end in unknown)}; an end is "
            "'first' (eta 0, the first section) or 'last' (eta 1, the last section)",
            site,
            field="faired_ends",
            unknown=unknown,
            known=list(END_NAMES),
        )
    twice = next((end for end in ends if ends.count(end) > 1), None)
    if twice is not None:
        raise refused(
            owner,
            f"faired_ends has the end {twice!r} {ends.count(twice)} times; give each end one time",
            site,
            field="faired_ends",
            end=str(twice),
        )
    return tuple(end for end in END_NAMES if end in ends)


@dataclass(frozen=True)
class Foil:
    """A lifting foil: sections from port to starboard, and its flaps or its moving panels.

    `Foil(name, sections=(), *, source=None, flaps=(), panels=(), on=None, ends_on=None,
    end_gap_m=None)`: give
    exactly one of `sections` (a typed foil, 2 or more sections) and `source` (a `ShapeSource`: a
    shape that is not typed, ruling W6 of the stage 3 plan; `sections` is then empty). A flap of a
    typed foil gives its hinge and its `eta`. A flap of a foil with a source can take its hinge
    and its `eta` range from the source (`Flap`: `span_m`, `elements`); the flap rule below is
    then checked at the first ask of `flap_hinge` or `flap_range`. When each flap gives its
    hinge and its `eta`, the flap rule is checked when the foil is made, as for a typed foil.

    Coordinates: the axes of the craft file at zero joint angles; `on` moves the part (module
    docstring).
    The flaps share one `hinge_x_over_c` and do not overlap in `eta`. The moving panels
    (`MovingPanel`, SiFly design 8.2) are refused on a foil with a source and on a foil with
    flaps; the last section index of each is at most that of the foil, and two panels do not
    overlap (they can share one section). A foil can bend (a V
    foil, a winglet): at a bend the two sides meet in a mitre. The shape refuses a bend of more
    than 135 degrees (`hydrosandbox.definition.shape.BEND_LIMIT_RAD`).

    `ends_on` declares the junctions of the foil (design 6.3): a mapping from an end
    (`"first"`: the end at `eta` 0; `"last"`: the end at `eta` 1) to the `Foil` or the `Strut`
    that the end stands on, for example `ends_on={"last": front_foil}`. The mesh finds the place
    on the other part (`hydrosandbox.mesh.junctions`). An empty mapping is None.

    `end_gap_m` states a length for a declared end (rule 3 of the POC craft design, 6.3): a
    mapping from an end of `ends_on` to a length in m, for example `end_gap_m={"last": 0.16}`.
    The mesh continues that end straight along its span, with the section of the end, until it
    meets the mean surface of the other part, within the stated length. An end that passes
    through the other part is cut back to its mean surface in the same way (the nearest crossing
    in either sense). The length replaces the limit of 0.05 x the end chord for two things only:
    how far the end can be from the other part, and how far the snap can move it along its span.
    The place on the other part and the weld of the snap keep the limit of 0.05 x the end chord,
    measured from the continued end. An end with no entry keeps the rule
    of before. The record keeps a tuple of `(end, length)` in the order of the ends; an empty
    mapping is None. An entry for an end that `ends_on` does not declare is refused.

    One declaration makes a junction (ruling T22): when the place of a declared end is an end of
    the other part (an L junction, or two foils whose ends meet), that end of the other part is
    joined too, with no second declaration and no warning. A declaration from both sides is a
    loop: Python cannot make it (a part must exist before another part can hold it), and a
    document with it is refused.

    The craft checks only that each declared part is one of its parts. The geometry is checked
    when the lattices are made (`hs.mesh`, `hs.mesh_unchecked`, and `hs.describe` with a
    solve), not when the part or the craft is made: a declared end
    that is farther than 0.05 x its end chord from the other part (with `end_gap_m`: whose line
    along the span does not meet the other part within the stated length) is refused there, and
    so is a break of the shape that the short end rule of the lattice leaves out.
    """

    name: str
    sections: tuple[Section, ...] = ()
    _: KW_ONLY
    source: ShapeSource | None = None
    flaps: tuple[Flap, ...] = ()
    panels: tuple[MovingPanel, ...] = ()
    on: Joint | Mount | None = None
    ends_on: Mapping[str, Foil | Strut] | None = None
    end_gap_m: Mapping[str, float] | tuple[tuple[str, float], ...] | None = None
    declared_at: str = field(default_factory=caller_site, compare=False, repr=False)

    def __post_init__(self) -> None:
        site = self.declared_at
        check_name("foil", self.name, site)
        owner = owner_text("foil", self.name)
        _set(self, "sections", _shape_fields(owner, self.sections, self.source, site))
        items = check_items(owner, "flaps", self.flaps, None, site)
        for flap in items:
            check_type(owner, "a flap", flap, Flap, site)
        flaps = tuple(flap for flap in items if isinstance(flap, Flap))
        given_panels = check_items(owner, "panels", self.panels, None, site)
        for panel in given_panels:
            check_type(owner, "a panel", panel, MovingPanel, site)
        panels = tuple(panel for panel in given_panels if isinstance(panel, MovingPanel))
        _panel_rule(owner, panels, len(self.sections), len(flaps), self.source is None, site)
        _set(self, "panels", panels)
        if self.source is None:
            _flap_rule(owner, flaps, _typed_places(owner, flaps, site), site)
        else:
            # The flaps that give their hinge and their eta need nothing of the source: the flap
            # rule is checked now on them, as for a typed foil. The rule on all the flaps waits
            # for the first ask of a flap that asks the source.
            given = tuple(f for f in flaps if f.hinge_x_over_c is not None and f.eta is not None)
            places = tuple(cast(FlapPlace, (flap.hinge_x_over_c, flap.eta)) for flap in given)
            _flap_rule(owner, given, places, site)
        _set(self, "flaps", flaps)
        check_on(owner, self.on, site)
        ends_on = _ends_on(owner, self.name, self.ends_on, site)
        _set(self, "ends_on", ends_on)
        _set(self, "end_gap_m", _end_gap_m(owner, self.end_gap_m, ends_on, site))

    @cached_property
    def shape(self) -> Shape:
        """The shape of the foil: the typed shape of its sections, or the shape that its source
        gives (`ShapeSource.shape`). It is made at the first ask and kept. It is not a field:
        `==`, the hash, `repr` and the document do not read it."""
        owner = owner_text("foil", self.name)
        if self.source is None:
            return TypedShape(self.sections, owner, self.declared_at, name=self.name)
        return _source_shape(self.source, owner, self.name, self.declared_at)

    @cached_property
    def _flap_places(self) -> tuple[FlapPlace, ...]:
        """The hinge and the `eta` range of each flap (`flap_hinge`, `flap_range`), kept at the
        first ask. A typed foil gives the values of its flaps, the same objects. A foil with a
        source asks the source for each hinge and range that a flap does not give, and checks the
        flap rule on the result."""
        owner = owner_text("foil", self.name)
        if self.source is None:
            return _typed_places(owner, self.flaps, self.declared_at)
        return _source_places(self, self.source, owner)


@dataclass(frozen=True)
class Strut:
    """A strut: a lifting surface with no flap, sections from root to tip.

    `Strut(name, sections=(), *, source=None, on=None, ends_on=None, end_gap_m=None,
    faired_ends=())`: give exactly one of `sections` and `source`, as for a `Foil`.

    Coordinates: the axes of the craft file at zero joint angles; `on` moves the part (module
    docstring).
    `ends_on` declares the junctions of the strut, as for a `Foil`: for example
    `ends_on={"last": front_foil}` for a strut whose last section stands on the front foil.
    One declaration makes a junction: when the place is an end of the other part (an L
    junction), that end is joined too, with no second declaration and no warning (ruling T22;
    `Foil`). `end_gap_m` states a length for a declared end, as for a `Foil`: for example
    `end_gap_m={"last": 0.16}` for a strut whose last section is continued by up to 0.16 m to
    the front foil. The geometry of a declaration is checked when the mesh is made, not when
    the strut or the craft is made (`Foil`).
    `faired_ends` states the ends with a fairing or a bulb at the joint with the foil: for example
    `faired_ends=("last",)`. It has one effect, with `Solve.ventilation="on"`: the air of the strut
    does not go to the foil at its lower end (`hydrosandbox.sim.ventilation`). It adds no shape, no
    drag and no lift. An end needs no `ends_on` for it.
    """

    name: str
    sections: tuple[Section, ...] = ()
    _: KW_ONLY
    source: ShapeSource | None = None
    on: Joint | Mount | None = None
    ends_on: Mapping[str, Foil | Strut] | None = None
    end_gap_m: Mapping[str, float] | tuple[tuple[str, float], ...] | None = None
    faired_ends: tuple[str, ...] = ()
    declared_at: str = field(default_factory=caller_site, compare=False, repr=False)

    def __post_init__(self) -> None:
        site = self.declared_at
        check_name("strut", self.name, site)
        owner = owner_text("strut", self.name)
        _set(self, "sections", _shape_fields(owner, self.sections, self.source, site))
        check_on(owner, self.on, site)
        ends_on = _ends_on(owner, self.name, self.ends_on, site)
        _set(self, "ends_on", ends_on)
        _set(self, "end_gap_m", _end_gap_m(owner, self.end_gap_m, ends_on, site))
        _set(self, "faired_ends", _faired_ends(owner, self.faired_ends, site))

    @cached_property
    def shape(self) -> Shape:
        """The shape of the strut: the typed shape of its sections, or the shape that its source
        gives (`ShapeSource.shape`). It is made at the first ask and kept. It is not a field:
        `==`, the hash, `repr` and the document do not read it."""
        owner = owner_text("strut", self.name)
        if self.source is None:
            return TypedShape(self.sections, owner, self.declared_at, name=self.name)
        return _source_shape(self.source, owner, self.name, self.declared_at)


# Bodies of revolution and thrust


@dataclass(frozen=True)
class Pod:
    """A body of revolution. Its axis goes from the nose along -x of the body.

    A station is `(x_from_nose_m, radius_m)`. Only the first and the last station can have
    radius 0.

    Coordinates: the axes of the craft file at zero joint angles; `on` moves the part (module
    docstring).
    """

    name: str
    nose_m: Vec3
    stations: tuple[tuple[float, float], ...]
    on: Joint | Mount | None = None
    declared_at: str = field(default_factory=caller_site, compare=False, repr=False)

    def __post_init__(self) -> None:
        site = self.declared_at
        check_name("pod", self.name, site)
        owner = owner_text("pod", self.name)
        _set(self, "nose_m", check_vec3(owner, "nose_m", self.nose_m, site))
        stations: list[tuple[float, float]] = []
        for k, item in enumerate(check_items(owner, "stations", self.stations, None, site)):
            label = f"stations[{k}]"
            pair = check_items(owner, label, item, 2, site)
            x = check_real(owner, label, pair[0], site)
            radius = check_real(owner, label, pair[1], site)
            if radius < 0.0:
                raise refused(owner, f"{label}: radius {radius:g} < 0", site, index=k)
            if stations and not x > stations[-1][0]:
                raise refused(owner, f"{label}: x {x:g} does not increase", site, index=k)
            stations.append((x, radius))
        if len(stations) < 2:
            raise refused(
                owner, f"{len(stations)} station(s), give 2 or more", site, count=len(stations)
            )
        for k, (x, radius) in enumerate(stations[1:-1], start=1):
            if radius == 0.0:
                raise refused(
                    owner,
                    f"stations[{k}]: radius 0 at x {x:g} inside the pod; only the first and the "
                    "last station can have radius 0",
                    site,
                    index=k,
                )
        _set(self, "stations", tuple(stations))
        check_on(owner, self.on, site)


def _table(owner: str, path: str | os.PathLike[str], folder: str | None, site: str
           ) -> tuple[list[str], NDArray[np.float64], str]:
    """The header, the rows and the path as written of a text file of comma-separated numbers with
    one header line. A relative path is from `folder`."""
    if not isinstance(path, str | os.PathLike) or not os.fspath(path):
        raise refused(owner, f"path={path!r} is not a path", site, field="path")
    written = os.fspath(path)
    located = absolute_path(written, folder)
    if not Path(located).is_file():
        raise refused(owner, f"there is no file at {written!r} ({located})", site,
                      field="path", path=written, located=located)
    with open(located) as text:
        header = [name.strip() for name in text.readline().strip().split(",")]
        try:
            rows = np.loadtxt(text, delimiter=",", ndmin=2)
        except ValueError as error:
            raise refused(owner, f"{written}: a row is not a list of numbers ({error})",
                          site, field="path", path=written) from None
    if rows.shape[1] != len(header):
        raise refused(owner, f"{written}: {rows.shape[1]} values in a row, {len(header)} "
                      "names in the header", site, field="path", path=written)
    return header, rows, written


@dataclass(frozen=True)
class OpenWater:
    """The open-water record of a propeller (design 19.36).

    - `kt`, `kq`: the coefficients of `K_T(J)` and `K_Q(J)`, cubics in `J`, from `J^0` to `J^3`
      (`lewandowski2004` gives the two as cubic functions of `J`).
    - `j_range`: the range of `J` of the data, `low < high` and `low >= 0`. Outside it the
      coefficients keep their end value.
    - `wake_fraction`: `w` of `U_a = (1 - w) U` (`faltinsen2005` section 2.10.3), `0 <= w < 1`.
      The default is 0.
    """

    kt: tuple[float, float, float, float]
    kq: tuple[float, float, float, float]
    j_range: tuple[float, float]
    wake_fraction: float = 0.0
    declared_at: str = field(default_factory=caller_site, compare=False, repr=False)

    def __post_init__(self) -> None:
        site, owner = self.declared_at, "OpenWater"
        for label in ("kt", "kq"):
            items = check_items(owner, label, getattr(self, label), 4, site)
            _set(self, label, tuple(check_real(owner, label, item, site) for item in items))
        low, high = check_items(owner, "j_range", self.j_range, 2, site)
        j_range = (
            check_real(owner, "j_range", low, site),
            check_real(owner, "j_range", high, site),
        )
        check_range(owner, "j_range", j_range, site)
        if j_range[0] < 0.0:
            raise refused(
                owner, f"j_range low {j_range[0]:g} must be >= 0", site, field="j_range"
            )
        _set(self, "j_range", j_range)
        wake = check_real(owner, "wake_fraction", self.wake_fraction, site)
        if not 0.0 <= wake < 1.0:
            raise refused(
                owner,
                f"wake_fraction={wake:g} must be >= 0 and < 1",
                site,
                field="wake_fraction",
                value=wake,
            )
        _set(self, "wake_fraction", wake)

    @classmethod
    def fit(
        cls, j: ArrayLike, kt: ArrayLike, kq: ArrayLike, *, wake_fraction: float = 0.0
    ) -> tuple[OpenWater, tuple[float, float]]:
        """The record of an open-water curve given as points, and the residuals of the fit.

        `K_T(J)` and `K_Q(J)` are cubics in `J` (`lewandowski2004`), fitted to all the points by
        least squares (`numpy.polyfit`, degree 3). `j`, `kt` and `kq` are 1-D, of one length,
        with 4 points or more, finite. `j_range` is the range of `j`. The residual of a curve is
        the largest distance between the cubic and the points, divided by the largest absolute
        value of the points: `(residual_kt, residual_kq)`.
        """
        site, owner = caller_site(), "OpenWater.fit"
        columns: list[NDArray[np.float64]] = []
        for label, values in (("j", j), ("kt", kt), ("kq", kq)):
            array = np.asarray(values, dtype=np.float64)
            if array.ndim != 1 or array.size < 4 or not np.isfinite(array).all():
                raise refused(
                    owner,
                    f"{label} of shape {array.shape} must be 1-D, finite, with 4 or more points",
                    site,
                    field=label,
                )
            columns.append(array)
        x, kt_points, kq_points = columns
        if not x.size == kt_points.size == kq_points.size:
            raise refused(
                owner,
                f"j, kt and kq have {x.size}, {kt_points.size} and {kq_points.size} points; "
                "give one length",
                site,
                field="kq",
            )
        kt_fit = np.polyfit(x, kt_points, 3)[::-1]
        kq_fit = np.polyfit(x, kq_points, 3)[::-1]
        record = cls(
            kt=cast(tuple[float, float, float, float], tuple(float(c) for c in kt_fit)),
            kq=cast(tuple[float, float, float, float], tuple(float(c) for c in kq_fit)),
            j_range=(float(x.min()), float(x.max())),
            wake_fraction=wake_fraction,
            declared_at=site,
        )
        residuals = tuple(
            float(np.abs(np.polyval(coefficients[::-1], x) - points).max() / np.abs(points).max())
            for coefficients, points in ((record.kt, kt_points), (record.kq, kq_points))
        )
        return record, (residuals[0], residuals[1])

    @classmethod
    def read(cls, path: str | os.PathLike[str], *, wake_fraction: float = 0.0) -> OpenWater:
        """The record of the open-water curve in the file `path`: a text file of comma-separated
        values with one header line. The columns `J` and `KT` are read, and `KQ` or else `10KQ`
        (`K_Q = 10KQ / 10`); other columns are not read. The record is `OpenWater.fit` of these
        points (cubics in `J`); the residuals of the fit are not given.

        A relative path is from the folder of the Python file that calls `read` (so a craft
        file can write `"assets/curves.csv"`), as for `hs.FoilFile` and `hs.Reference`; a call
        with no file takes the current folder. The record does not keep the path."""
        site, owner = caller_site(), "OpenWater.read"
        header, rows, written = _table(owner, path, caller_folder(), site)
        column = "KQ" if "KQ" in header else "10KQ"
        missing = [name for name in ("J", "KT", column) if name not in header]
        if missing:
            raise refused(owner, f"{written}: columns {header}, no column "
                          f"{', '.join(missing)}; give J, KT and KQ or 10KQ", site,
                          field="path", path=written, columns=header)
        kq = rows[:, header.index(column)]
        if column == "10KQ":
            kq = kq / 10.0
        record, _ = cls.fit(rows[:, header.index("J")], rows[:, header.index("KT")], kq,
                            wake_fraction=wake_fraction)
        return record


@dataclass(frozen=True)
class TorqueCurve:
    """The largest torque of a motor against its speed, both at the shaft of the propeller.

    - `speed_revps`: the speeds of the points, rev/s: 2 points or more, `>= 0`, each larger than the
      one before.
    - `torque_nm`: the largest torque at each point, N m, `> 0`.

    Between two points the torque is linear in the speed. Outside the points it keeps the end value.
    """

    speed_revps: tuple[float, ...]
    torque_nm: tuple[float, ...]
    declared_at: str = field(default_factory=caller_site, compare=False, repr=False)

    def __post_init__(self) -> None:
        site, owner = self.declared_at, "TorqueCurve"
        columns: list[tuple[float, ...]] = []
        for label in ("speed_revps", "torque_nm"):
            values = getattr(self, label)
            array = np.asarray(values, dtype=np.float64)
            if array.ndim != 1 or array.size < 2 or not np.isfinite(array).all():
                raise refused(
                    owner,
                    f"{label} of shape {array.shape} must be 1-D, finite, with 2 or more points",
                    site,
                    field=label,
                )
            columns.append(tuple(float(value) for value in array))
            _set(self, label, columns[-1])
        speeds, torques = columns
        if len(speeds) != len(torques):
            raise refused(owner, f"speed_revps and torque_nm have {len(speeds)} and {len(torques)} "
                          "points; give one length", site, field="torque_nm")
        if speeds[0] < 0.0 or min(np.diff(speeds)) <= 0.0:
            raise refused(owner, "speed_revps must be >= 0 and rise from point to point", site,
                          field="speed_revps")
        if min(torques) <= 0.0:
            raise refused(owner, f"the smallest torque {min(torques):g} N m must be > 0", site,
                          field="torque_nm")

    @classmethod
    def read(cls, path: str | os.PathLike[str], *, gear_ratio: float = 1.0,
             efficiency: float = 1.0) -> TorqueCurve:
        """The curve of the motor in the file `path`, moved to the shaft of the propeller. The file
        is a text file of comma-separated values with one header line. The columns `RPM` (speed of
        the motor, rev/min) and `TORQUE_NM` (its largest torque, N m) are read.

        `gear_ratio` is the speed of the motor over the speed of the propeller, and `efficiency` the
        part of the power that the gears and the shaft pass on, more than 0 and 1 at most. At the
        propeller the speed is `RPM / 60 / gear_ratio` and the torque
        `gear_ratio * efficiency * TORQUE_NM` (the balance of `lewandowski2004` eq. 3.96, with the
        friction as a part of the engine torque).

        A relative path is from the folder of the Python file that calls `read`, as for
        `OpenWater.read`. The record does not keep the path, the ratio or the efficiency."""
        site, owner = caller_site(), "TorqueCurve.read"
        ratio = check_positive(owner, "gear_ratio", gear_ratio, site)
        part = check_positive(owner, "efficiency", efficiency, site)
        if part > 1.0:
            raise refused(owner, f"efficiency={part:g} must be 1 or less", site,
                          field="efficiency", value=part)
        header, rows, written = _table(owner, path, caller_folder(), site)
        missing = [name for name in ("RPM", "TORQUE_NM") if name not in header]
        if missing:
            raise refused(owner, f"{written}: columns {header}, no column "
                          f"{', '.join(missing)}; give RPM and TORQUE_NM", site,
                          field="path", path=written, columns=header)
        rpm, torque = rows[:, header.index("RPM")], rows[:, header.index("TORQUE_NM")]
        return cls(tuple(rpm / 60.0 / ratio), tuple(ratio * part * torque), declared_at=site)


def _rises(record: OpenWater, power: int) -> bool:
    """True when `n^power K_Q(U_a / (n D))` rises with the speed `n` at each `J` of `j_range` where
    `K_Q > 0`: the torque for `power` 2, the shaft power for 3. The slope has the sign of
    `power K_Q - J K_Q'`, a cubic. It is read at 1001 points."""
    j = np.linspace(*record.j_range, 1001)
    kq = sum(a * j**k for k, a in enumerate(record.kq))
    slope = sum((power - k) * a * j**k for k, a in enumerate(record.kq))
    return bool(np.all((slope > 0.0) | (kq <= 0.0)))


@dataclass(frozen=True)
class Propeller:
    """A propeller: a part and a thing that spins. `axis` is the thrust direction.

    `Propeller(name, position_m, diameter_m, *, limits_revps, axis=(1, 0, 0), on=None,
    open_water=None, power_limit_w=None, torque_limit_nm=None, torque_curve=None)`. `limits_revps`
    is the travel of its speed (rev/s), low < high. The propeller owns its signal `speed` (rev/s)
    and its command `<name>_cmd`. With no `axis` the thrust is along body +x (forward) in each
    craft file (`FORWARD`); a given `axis` is in the axes of the craft file.

    `open_water` is the record of its thrust curve (`OpenWater`). With None the propeller has no
    thrust and no torque in the simulator.

    `power_limit_w` and `torque_limit_nm` are the largest power (W) and the largest torque (N m)
    that the motor gives at the shaft (None: no limit). They need `open_water`: when the speed of
    its actuator asks for more, the propeller turns at the speed where the first of the two is at
    its limit (`hydrosandbox.sim.propulsion`).

    `torque_curve` is the largest torque of the motor against the speed (`TorqueCurve`), in place of
    these two numbers. It needs `open_water` too. The propeller turns at the lowest speed where the
    torque that it needs passes the curve: a motor that runs up from rest stops there.

    Coordinates: the axes of the craft file at zero joint angles; `on` moves the part (module
    docstring).
    """

    name: str
    position_m: Vec3
    diameter_m: float
    _: KW_ONLY
    limits_revps: tuple[float, float]
    axis: Vec3 = FORWARD
    on: Joint | Mount | None = None
    open_water: OpenWater | None = None
    power_limit_w: float | None = None
    torque_limit_nm: float | None = None
    torque_curve: TorqueCurve | None = None
    declared_at: str = field(default_factory=caller_site, compare=False, repr=False)

    def __post_init__(self) -> None:
        site = self.declared_at
        check_name("propeller", self.name, site)
        owner = owner_text("propeller", self.name)
        _set(self, "position_m", check_vec3(owner, "position_m", self.position_m, site))
        _set(self, "diameter_m", check_positive(owner, "diameter_m", self.diameter_m, site))
        items = check_items(owner, "limits_revps", self.limits_revps, 2, site)
        limits = (
            check_real(owner, "limits_revps", items[0], site),
            check_real(owner, "limits_revps", items[1], site),
        )
        check_range(owner, "limits_revps", limits, site)
        _set(self, "limits_revps", limits)
        if not isinstance(self.axis, BodyDirection):  # a default stays a body direction
            _set(self, "axis", check_direction(owner, "axis", self.axis, site))
        check_on(owner, self.on, site)
        if self.open_water is not None:
            check_type(owner, "open_water", self.open_water, OpenWater, site)
        if self.torque_curve is not None:
            check_type(owner, "torque_curve", self.torque_curve, TorqueCurve, site)
            if self.open_water is None:
                raise refused(owner, "torque_curve needs the torque curve of open_water", site,
                              field="torque_curve")
            if self.power_limit_w is not None or self.torque_limit_nm is not None:
                raise refused(owner, "give torque_curve, or power_limit_w and torque_limit_nm, not "
                              "both", site, field="torque_curve")
        for label, what, power in (("power_limit_w", "power", 3), ("torque_limit_nm", "torque", 2)):
            value = getattr(self, label)
            if value is None:
                continue
            _set(self, label, check_positive(owner, label, value, site))
            if self.open_water is None:
                raise refused(owner, f"{label} needs the torque curve of open_water", site,
                              field=label)
            if not _rises(self.open_water, power):
                raise refused(
                    owner,
                    f"the {what} of the kq of open_water does not rise with the speed at each J of "
                    f"j_range, so more than one speed can have the {what} {label}",
                    site,
                    field=label,
                )

    @property
    def speed(self) -> Signal:
        """The speed of the propeller."""
        return Signal(self.name, "speed", "rev/s")

    @property
    def command(self) -> Control:
        """The command of the speed, `<name>_cmd` (ruling T5)."""
        return Control(f"{self.name}_cmd", "rev/s")


# Mass


BODY_NAME = "body"
"""The name of the body of a craft where a name is necessary: the first load of
`sim.statics.masses`, the owner of a refusal of `Body`. No part of a craft can have this name."""


@dataclass(frozen=True, init=False)
class Body:
    """The rigid body of a craft: its mass, its centre of gravity and its inertia about the
    centre of gravity. It is not a part: give it to `hs.Craft(..., body=...)`.

    `Body(mass_kg, cg_m, gyradius_m=None, inertia_cg_kgm2=None)`: give exactly one of the two
    last. With `gyradius_m` (the radius of gyration about each body axis, m) the inertia is the
    diagonal `mass_kg * r * r` of each axis, in this order of the operations. The inertia must be
    symmetric and positive definite. The record keeps the inertia, not the radii: a body from
    radii and a body from the same inertia are equal, and they have one document.

    `cg_m`, the inertia and the radii are in the axes of the craft file (module docstring, "Part
    coordinates"). A craft in other axes turns the body (`R I R^T`,
    `hydrosandbox.definition.axes`): the turn of the inertia of a body from radii is the inertia
    of the body from the radii in the order of the body axes, bit for bit.
    """

    mass_kg: float
    cg_m: Vec3
    inertia_cg_kgm2: Mat3
    declared_at: str = field(default="", compare=False, repr=False)

    def __init__(
        self,
        mass_kg: float,
        cg_m: Vec3,
        gyradius_m: Vec3 | None = None,
        inertia_cg_kgm2: Mat3 | None = None,
        *,
        declared_at: str | None = None,
    ) -> None:
        site = caller_site() if declared_at is None else declared_at
        owner = BODY_NAME
        mass = check_positive(owner, "mass_kg", mass_kg, site)
        _set(self, "mass_kg", mass)
        _set(self, "cg_m", check_vec3(owner, "cg_m", cg_m, site))
        _set(self, "declared_at", site)
        if (gyradius_m is None) == (inertia_cg_kgm2 is None):
            count = "both" if gyradius_m is not None else "none"
            raise refused(
                owner,
                f"give exactly one of gyradius_m and inertia_cg_kgm2 ({count} given)",
                site,
                field="inertia_cg_kgm2",
            )
        if gyradius_m is not None:
            r = check_vec3(owner, "gyradius_m", gyradius_m, site)
            for radius in r:
                check_positive(owner, "gyradius_m", radius, site)
            given: object = (
                (mass * r[0] * r[0], 0.0, 0.0),
                (0.0, mass * r[1] * r[1], 0.0),
                (0.0, 0.0, mass * r[2] * r[2]),
            )
        else:
            given = inertia_cg_kgm2
        rows = check_items(owner, "inertia_cg_kgm2", given, 3, site)
        inertia: Mat3 = (
            check_vec3(owner, "inertia_cg_kgm2", rows[0], site),
            check_vec3(owner, "inertia_cg_kgm2", rows[1], site),
            check_vec3(owner, "inertia_cg_kgm2", rows[2], site),
        )
        matrix = np.array(inertia, dtype=float)
        asymmetry = float(np.max(np.abs(matrix - matrix.T)))
        if asymmetry > _SYMMETRY_TOL * float(np.max(np.abs(matrix))):
            raise refused(
                owner,
                f"inertia_cg_kgm2 is not symmetric (largest difference {asymmetry:g})",
                site,
                inertia=inertia,
            )
        smallest = float(np.min(np.linalg.eigvalsh(matrix)))
        if not smallest > 0.0:
            raise refused(
                owner,
                f"inertia_cg_kgm2 is not positive definite (smallest eigenvalue {smallest:g})",
                site,
                inertia=inertia,
            )
        _set(self, "inertia_cg_kgm2", inertia)


@dataclass(frozen=True)
class PointMass:
    """A point mass: a payload or a ballast, moved by a frame.

    Coordinates: the axes of the craft file at zero joint angles; `on` moves the part (module
    docstring).
    """

    name: str
    mass_kg: float
    position_m: Vec3
    on: Joint | Mount | None = None
    declared_at: str = field(default_factory=caller_site, compare=False, repr=False)

    def __post_init__(self) -> None:
        site = self.declared_at
        check_name("point mass", self.name, site)
        owner = owner_text("point mass", self.name)
        _set(self, "mass_kg", check_positive(owner, "mass_kg", self.mass_kg, site))
        _set(self, "position_m", check_vec3(owner, "position_m", self.position_m, site))
        check_on(owner, self.on, site)


# Sensors


@dataclass(frozen=True)
class HeightRadar:
    """A height radar. `boresight` is the beam direction. With no `boresight` the beam is along
    body +z (down) in each craft file (`DOWN`); a given `boresight` is in the axes of the craft
    file.

    Coordinates: the axes of the craft file at zero joint angles; `on` moves the part (module
    docstring).
    """

    name: str
    position_m: Vec3
    boresight: Vec3 = DOWN
    on: Joint | Mount | None = None
    declared_at: str = field(default_factory=caller_site, compare=False, repr=False)

    def __post_init__(self) -> None:
        site = self.declared_at
        check_name("height radar", self.name, site)
        owner = owner_text("height radar", self.name)
        _set(self, "position_m", check_vec3(owner, "position_m", self.position_m, site))
        if not isinstance(self.boresight, BodyDirection):  # a default stays a body direction
            _set(self, "boresight", check_direction(owner, "boresight", self.boresight, site))
        check_on(owner, self.on, site)


@dataclass(frozen=True)
class Vn300:
    """A VN-300 inertial unit: a place and the two axes of its case. It has geometry only; the
    noise, the rate and the faults are in the sensor model that reads it (`hs.Vn300Model`).

    `x_axis` and `z_axis` are the directions of the case axes x and z, and they must be at a
    right angle. With no axes the case axes are the body axes (forward, down in each craft file:
    `FORWARD`, `DOWN`); a given axis is in the axes of the craft file.

    Coordinates: the axes of the craft file at zero joint angles; `on` moves the part (module
    docstring).
    """

    name: str
    position_m: Vec3
    x_axis: Vec3 = FORWARD
    z_axis: Vec3 = DOWN
    on: Joint | Mount | None = None
    declared_at: str = field(default_factory=caller_site, compare=False, repr=False)

    def __post_init__(self) -> None:
        site = self.declared_at
        check_name("VN-300", self.name, site)
        owner = owner_text("VN-300", self.name)
        _set(self, "position_m", check_vec3(owner, "position_m", self.position_m, site))
        for label in ("x_axis", "z_axis"):
            value = getattr(self, label)
            if not isinstance(value, BodyDirection):  # a default stays a body direction
                _set(self, label, check_direction(owner, label, value, site))
        x, z = self.x_axis, self.z_axis
        cosine = sum(a * b for a, b in zip(x, z, strict=True)) / (math.hypot(*x) * math.hypot(*z))
        if abs(cosine) > _RIGHT_ANGLE_TOLERANCE:
            raise refused(
                owner,
                f"x_axis={tuple(x)!r} and z_axis={tuple(z)!r} are not at a right angle, give two "
                "axes with a zero dot product",
                site,
                field="z_axis",
            )
        check_on(owner, self.on, site)


_RIGHT_ANGLE_TOLERANCE = 1e-9
"""The largest cosine of the angle between the two axes of a `Vn300` that counts as a right
angle. No source: a setting."""

LiftingPart = Foil | Strut
"""A part with a shape (its sections or its source): the mesh puts vortex rings on it."""

Part = Foil | Strut | Pod | Propeller | PointMass | HeightRadar | Vn300
"""Any part of a craft. The body (`Body`), the joints, the mounts and the actuators are not
parts."""

Thing = Joint | Flap | MovingPanel | Propeller
"""A thing that moves: it owns its signals and its command (design 7.2)."""

def unit_of(thing: Thing) -> str:
    """The unit of the signal and of the command of `thing`: `"rad"` or `"rev/s"`."""
    return "rev/s" if isinstance(thing, Propeller) else "rad"


def travel_of(thing: Thing) -> tuple[float, float]:
    """The travel of `thing`: `limits_rad` of a joint, a flap or a moving panel, `limits_revps` of
    a propeller."""
    return thing.limits_revps if isinstance(thing, Propeller) else thing.limits_rad


def frame_of(part: Part) -> Frame:
    """The frame that moves `part` (inside the package): the frame of the joint or the mount of
    `part.on`, named as it; `BODY` for a part with `on=None`."""
    return BODY if part.on is None else Frame(part.on.name)


def check_on(owner: str, on: object, site: str) -> None:
    """Refuse an `on` that is not a joint, a mount or None (a part,
    inside the package)."""
    if on is not None and not isinstance(on, Joint | Mount):
        raise refused(
            owner, f"on is {type(on).__name__}, give hs.Joint, hs.Mount or None", site,
            field="on",
        )
