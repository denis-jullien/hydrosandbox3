"""Parts: the typed records of a craft.

Each part is a frozen dataclass. It checks its values at construction and records the line of
user code that declared it (`declared_at`). The mechanism is here too (design 7.2): a joint
(`Joint`) and a mount (`Mount`) are frames; a part is on one of them by `on=`. A thing that
moves owns its handles: a joint and a flap give `angle`, `rate` and `command`; a propeller
gives `speed` and `command`. An actuator (`FirstOrder`) is apart: it names the things that it
drives.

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
sign.
"""

from __future__ import annotations

import math
from collections.abc import Iterable, Iterator, Mapping, Sequence
from dataclasses import KW_ONLY, dataclass, field
from functools import cached_property
from itertools import pairwise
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
from hydrosandbox._site import caller_site
from hydrosandbox.definition.airfoil import Airfoil
from hydrosandbox.definition.shape import Shape
from hydrosandbox.definition.typed_shape import TypedShape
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
    identity of before."""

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
            "angle of a joint or a flap is at most 1.6 rad",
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
    """A first-order actuator: it drives one thing or several (a joint, a flap, a propeller).

    `FirstOrder(name, drives, time_constant_s, *, limits=None)`:

    - `drives`: one thing, or a list of things with one unit (rad, or rev/s). The record keeps a
      tuple. The travels of several things must have a common range: one command drives them.
    - The command: the command of the thing when it drives one thing (`<thing>_cmd`); else one
      command `<name>_cmd` for all (ruling T5).
    - `limits`: None, or a limit of the command in the unit of the things (rad or rev/s). It
      must be inside the travel of each thing. In a time march the command is clipped to it,
      else to the travel of each thing (ruling T6).
    - The law: over a step the value goes from `v` to `c + (v - c) exp(-dt / tau)`, with `c`
      the clipped command (`hydrosandbox.sim.actuators.first_order`).
    """

    name: str
    drives: tuple[Thing, ...]
    time_constant_s: float
    limits: tuple[float, float] | None = None
    declared_at: str = field(default="", compare=False, repr=False)

    def __init__(
        self,
        name: str,
        drives: Thing | Sequence[Thing],
        time_constant_s: float,
        *,
        limits: tuple[float, float] | None = None,
        declared_at: str | None = None,
    ) -> None:
        site = caller_site() if declared_at is None else declared_at
        check_name("actuator", name, site)
        owner = owner_text("actuator", name)
        given: tuple[object, ...] = (
            (drives,) if isinstance(drives, Joint | Flap | Propeller)
            else check_items(owner, "drives", drives, None, site)
        )
        if not given:
            raise refused(owner, "drives is empty, give one thing or more", site,
                          field="drives")
        for thing in given:
            if not isinstance(thing, Joint | Flap | Propeller):
                raise refused(
                    owner,
                    f"drives holds a {type(thing).__name__}, give hs.Joint, hs.Flap or "
                    "hs.Propeller",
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

    `Flap(name, hinge_x_over_c, *, limits_deg=None, limits_rad=None, eta=(0.0, 1.0))`:

    - `eta = (from, to)`: fractions of the span length along the sections,
      `0 <= from < to <= 1`.
    - The travel: give exactly one of `limits_deg` and `limits_rad` (ruling T7). The record
      keeps radians (`limits_rad`).

    The flap owns its signals: `angle` (rad), `rate` (rad/s) and its command `<name>_cmd`. A
    positive flap angle is right-hand about the lateral direction `m` at the flap: it moves the
    trailing edge toward the lower side. No code of this stage uses the sign.
    """

    name: str
    hinge_x_over_c: float
    limits_rad: tuple[float, float]
    eta: tuple[float, float] = (0.0, 1.0)
    declared_at: str = field(default="", compare=False, repr=False)

    def __init__(
        self,
        name: str,
        hinge_x_over_c: float,
        *,
        limits_deg: tuple[float, float] | None = None,
        limits_rad: tuple[float, float] | None = None,
        eta: tuple[float, float] = (0.0, 1.0),
        declared_at: str | None = None,
    ) -> None:
        site = caller_site() if declared_at is None else declared_at
        check_name("flap", name, site)
        owner = owner_text("flap", name)
        hinge = check_real(owner, "hinge_x_over_c", hinge_x_over_c, site)
        if not 0.0 < hinge < 1.0:
            raise refused(owner, f"hinge_x_over_c={hinge:g} must be in (0, 1)", site, value=hinge)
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
        _set(self, "name", name)
        _set(self, "hinge_x_over_c", hinge)
        _set(self, "limits_rad", _limits_rad(owner, limits_deg, limits_rad, site))
        _set(self, "eta", (eta_from, eta_to))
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


def _sections(owner: str, sections: object, site: str) -> tuple[Section, ...]:
    items = check_items(owner, "sections", sections, None, site)
    if len(items) < 2:
        raise refused(owner, f"{len(items)} section(s), give 2 or more", site, count=len(items))
    for item in items:
        check_type(owner, "a section", item, Section, site)
    return tuple(item for item in items if isinstance(item, Section))


def _flap_rule(owner: str, flaps: tuple[Flap, ...], site: str) -> None:
    """The flaps of one foil share one `hinge_x_over_c` and do not overlap in `eta`."""
    hinges = list(dict.fromkeys(flap.hinge_x_over_c for flap in flaps))
    if len(hinges) > 1:
        shown = ", ".join(f"{hinge:g}" for hinge in hinges)
        raise refused(
            owner,
            f"the flaps have hinge_x_over_c {shown}; the flaps of a foil share one hinge_x_over_c",
            site,
            hinges=hinges,
        )
    ordered = sorted(flaps, key=lambda flap: flap.eta[0])
    for first, second in pairwise(ordered):
        if second.eta[0] < first.eta[1]:
            raise refused(
                owner,
                f"the flaps at eta ({first.eta[0]:g}, {first.eta[1]:g}) and "
                f"({second.eta[0]:g}, {second.eta[1]:g}) overlap",
                site,
                eta=[first.eta, second.eta],
                flap_sites=[first.declared_at, second.declared_at],
            )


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


@dataclass(frozen=True)
class Foil:
    """A lifting foil: sections from port to starboard, and its flaps.

    Coordinates: the axes of the craft file at zero joint angles; `on` moves the part (module
    docstring).
    The flaps share one `hinge_x_over_c` and do not overlap in `eta`. A foil can bend (a V
    foil, a winglet): at a bend the two sides meet in a mitre. The shape refuses a bend of more
    than 135 degrees (`hydrosandbox.definition.shape.BEND_LIMIT_RAD`).

    `ends_on` declares the junctions of the foil (design 6.3): a mapping from an end
    (`"first"`: the end at `eta` 0; `"last"`: the end at `eta` 1) to the `Foil` or the `Strut`
    that the end stands on, for example `ends_on={"last": front_foil}`. The mesh finds the place
    on the other part (`hydrosandbox.mesh.junctions`). An empty mapping is None.

    One declaration makes a junction (ruling T22): when the place of a declared end is an end of
    the other part (an L junction, or two foils whose ends meet), that end of the other part is
    joined too, with no second declaration and no warning. A declaration from both sides is a
    loop: Python cannot make it (a part must exist before another part can hold it), and a
    document with it is refused.

    The craft checks only that each declared part is one of its parts. The geometry is checked
    when the lattices are made (`hs.mesh`, `hs.mesh_unchecked`, and `hs.describe` with a
    solve), not when the part or the craft is made: a declared end
    that is farther than 0.05 x its end chord from the other part is refused there, and so is a
    break of the shape that the short end rule of the lattice leaves out.
    """

    name: str
    sections: tuple[Section, ...]
    flaps: tuple[Flap, ...] = ()
    on: Joint | Mount | None = None
    ends_on: Mapping[str, Foil | Strut] | None = None
    declared_at: str = field(default_factory=caller_site, compare=False, repr=False)

    def __post_init__(self) -> None:
        site = self.declared_at
        check_name("foil", self.name, site)
        owner = owner_text("foil", self.name)
        _set(self, "sections", _sections(owner, self.sections, site))
        items = check_items(owner, "flaps", self.flaps, None, site)
        for flap in items:
            check_type(owner, "a flap", flap, Flap, site)
        flaps = tuple(flap for flap in items if isinstance(flap, Flap))
        _flap_rule(owner, flaps, site)
        _set(self, "flaps", flaps)
        check_on(owner, self.on, site)
        _set(self, "ends_on", _ends_on(owner, self.name, self.ends_on, site))

    @cached_property
    def shape(self) -> Shape:
        """The shape of the foil: the typed shape of its sections. It is made at the first ask
        and kept. It is not a field: `==`, the hash, `repr` and the document do not read it."""
        return TypedShape(
            self.sections, owner_text("foil", self.name), self.declared_at, name=self.name
        )


@dataclass(frozen=True)
class Strut:
    """A strut: a lifting surface with no flap, sections from root to tip.

    Coordinates: the axes of the craft file at zero joint angles; `on` moves the part (module
    docstring).
    `ends_on` declares the junctions of the strut, as for a `Foil`: for example
    `ends_on={"last": front_foil}` for a strut whose last section stands on the front foil.
    One declaration makes a junction: when the place is an end of the other part (an L
    junction), that end is joined too, with no second declaration and no warning (ruling T22;
    `Foil`). The geometry of a declaration is checked when the mesh is made, not when the strut
    or the craft is made (`Foil`).
    """

    name: str
    sections: tuple[Section, ...]
    on: Joint | Mount | None = None
    ends_on: Mapping[str, Foil | Strut] | None = None
    declared_at: str = field(default_factory=caller_site, compare=False, repr=False)

    def __post_init__(self) -> None:
        site = self.declared_at
        check_name("strut", self.name, site)
        owner = owner_text("strut", self.name)
        _set(self, "sections", _sections(owner, self.sections, site))
        check_on(owner, self.on, site)
        _set(self, "ends_on", _ends_on(owner, self.name, self.ends_on, site))

    @cached_property
    def shape(self) -> Shape:
        """The shape of the strut: the typed shape of its sections. It is made at the first ask
        and kept. It is not a field: `==`, the hash, `repr` and the document do not read it."""
        return TypedShape(
            self.sections, owner_text("strut", self.name), self.declared_at, name=self.name
        )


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


@dataclass(frozen=True)
class Propeller:
    """A propeller: a part and a thing that spins. `axis` is the thrust direction.

    `Propeller(name, position_m, diameter_m, *, limits_revps, axis=(1, 0, 0), on=None,
    open_water=None)`. `limits_revps` is the travel of its speed (rev/s), low < high. The
    propeller owns its signal `speed` (rev/s) and its command `<name>_cmd`. With no `axis` the
    thrust is along body +x (forward) in each craft file (`FORWARD`); a given `axis` is in the
    axes of the craft file.

    `open_water` is the record of its thrust curve (`OpenWater`). With None the propeller has no
    thrust and no torque in the simulator.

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
    coordinates"). A craft in other axes turns the body; a body from radii is made again from its
    radii in the order of the body axes (`radii_of`, `hydrosandbox.definition.axes`).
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
        _set(self, "_radii_m", None)
        if gyradius_m is not None:
            r = check_vec3(owner, "gyradius_m", gyradius_m, site)
            for radius in r:
                check_positive(owner, "gyradius_m", radius, site)
            _set(self, "_radii_m", r)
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


def radii_of(body: Body) -> Vec3 | None:
    """The radii of gyration that `body` was made from, or None for a body from an inertia
    (inside the package). They are not a field: `==`, the hash, `repr` and the document do not
    read them. A body from a document, from `dataclasses.replace` or from a pickle of before has
    none."""
    return cast(Vec3 | None, body.__dict__.get("_radii_m"))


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


LiftingPart = Foil | Strut
"""A part with sections: the mesh puts vortex rings on it."""

Part = Foil | Strut | Pod | Propeller | PointMass | HeightRadar
"""Any part of a craft. The body (`Body`), the joints, the mounts and the actuators are not
parts."""

Thing = Joint | Flap | Propeller
"""A thing that moves: it owns its signals and its command (design 7.2)."""

def unit_of(thing: Thing) -> str:
    """The unit of the signal and of the command of `thing`: `"rad"` or `"rev/s"`."""
    return "rev/s" if isinstance(thing, Propeller) else "rad"


def travel_of(thing: Thing) -> tuple[float, float]:
    """The travel of `thing`: `limits_rad` of a joint or a flap, `limits_revps` of a
    propeller."""
    return thing.limits_revps if isinstance(thing, Propeller) else thing.limits_rad


def frame_of(part: Part) -> Frame:
    """The frame that moves `part` (inside the package): the frame of the joint or the mount of
    `part.on`, named as it; `BODY` for a part with `on=None`."""
    return BODY if part.on is None else Frame(part.on.name)


def check_on(owner: str, on: object, site: str) -> None:
    """Refuse an `on` that is not a joint, a mount or None (a part, and a CAD binding of a part,
    inside the package)."""
    if on is not None and not isinstance(on, Joint | Mount):
        raise refused(
            owner, f"on is {type(on).__name__}, give hs.Joint, hs.Mount or None", site,
            field="on",
        )
