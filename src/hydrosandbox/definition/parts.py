"""Parts: the typed records of a craft.

Each part is a frozen dataclass. It checks its values at construction and records the line of
user code that declared it (`declared_at`). A part makes the handles of what it owns: a servo
gives `angle`, `rate` and `command`; a shaft gives `speed` and `command`.

A part keeps each sequence as a tuple, so it is hashable and compares by value. A list given
by the caller becomes a tuple.

Part coordinates (the one rule for each located part): each point and each direction of a part
is in body axes at zero joint angles. This applies to the sections of a `Foil` and a `Strut`,
`Pod.nose_m` and the pod axis, `PointMass.position_m`, `Propeller.position_m` and `axis`, and
`HeightRadar.position_m` and `boresight`. The `frame` of a part does not place the part: it
names the chain of joints that MOVES the part. `FrameTree.motion(frame, angles)` gives the pose
that moves a point from its place at zero joint angles to its place at `angles`. A `fixed`
frame gives no motion; it is a step in a chain of joints.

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

from dataclasses import dataclass, field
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
    check_wired,
    owner_text,
    refused,
)
from hydrosandbox._site import caller_site
from hydrosandbox.definition.airfoil import Airfoil
from hydrosandbox.definition.shape import Shape
from hydrosandbox.definition.typed_shape import TypedShape
from hydrosandbox.handles import BODY, Control, Frame, Signal

Vec3 = tuple[float, float, float]
"""A vector of 3 components. In a located part: body axes at zero joint angles (see the
module docstring, "Part coordinates")."""

Mat3 = tuple[Vec3, Vec3, Vec3]
"""A 3 x 3 matrix, by rows."""

_SYMMETRY_TOL = 1e-9
"""Largest asymmetry of an inertia matrix, as a fraction of its largest term."""


def _set(record: object, name: str, value: object) -> None:
    object.__setattr__(record, name, value)


# Actuators


@dataclass(frozen=True)
class Servo:
    """A first-order servo that turns a surface or a joint. Its control is `<name>_cmd`."""

    name: str
    time_constant_s: float
    limits_rad: tuple[float, float]
    declared_at: str = field(default_factory=caller_site, compare=False, repr=False)

    def __post_init__(self) -> None:
        site = self.declared_at
        check_name("servo", self.name, site)
        owner = owner_text("servo", self.name)
        time_constant = check_positive(owner, "time_constant_s", self.time_constant_s, site)
        _set(self, "time_constant_s", time_constant)
        items = check_items(owner, "limits_rad", self.limits_rad, 2, site)
        limits = (
            check_angle(owner, "limits_rad", items[0], site),
            check_angle(owner, "limits_rad", items[1], site),
        )
        check_range(owner, "limits_rad", limits, site)
        _set(self, "limits_rad", limits)

    @property
    def angle(self) -> Signal:
        """The servo angle, positive by the right-hand rule about the axis it turns: the axis of
        a revolute joint, or for a flap the lateral direction `m` at the flap (a positive
        flap angle moves the trailing edge toward the lower side). No code of this stage uses the
        flap sign."""
        return Signal(self.name, "angle", "rad")

    @property
    def rate(self) -> Signal:
        """The servo angular rate."""
        return Signal(self.name, "rate", "rad/s")

    @property
    def command(self) -> Control:
        """The commanded angle: the servo control, `<name>_cmd`."""
        return Control(f"{self.name}_cmd", "rad")


@dataclass(frozen=True)
class Shaft:
    """A first-order shaft drive, for a propeller. Its control is `<name>_cmd`."""

    name: str
    time_constant_s: float
    limits_revps: tuple[float, float]
    declared_at: str = field(default_factory=caller_site, compare=False, repr=False)

    def __post_init__(self) -> None:
        site = self.declared_at
        check_name("shaft", self.name, site)
        owner = owner_text("shaft", self.name)
        time_constant = check_positive(owner, "time_constant_s", self.time_constant_s, site)
        _set(self, "time_constant_s", time_constant)
        items = check_items(owner, "limits_revps", self.limits_revps, 2, site)
        limits = (
            check_real(owner, "limits_revps", items[0], site),
            check_real(owner, "limits_revps", items[1], site),
        )
        check_range(owner, "limits_revps", limits, site)
        _set(self, "limits_revps", limits)

    @property
    def speed(self) -> Signal:
        """The shaft speed."""
        return Signal(self.name, "speed", "rev/s")

    @property
    def command(self) -> Control:
        """The commanded speed: the shaft control, `<name>_cmd`."""
        return Control(f"{self.name}_cmd", "rev/s")


# Lifting surfaces


@dataclass(frozen=True)
class Section:
    """A foil or strut section: leading-edge point, chord, airfoil and twist.

    `le_m` is in body axes at zero joint angles (module docstring, "Part coordinates"). The
    airfoil is the shape of the part in the section plane: the plane that holds the body x axis
    and is normal to the lateral direction `m` of the section (module docstring, "Section
    order and section plane"). `twist_rad` turns the chord in the section plane, right-hand
    about `m`, through the leading edge: a positive twist moves the trailing edge toward the
    lower side. At zero twist the chord direction is -x of the body.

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


@dataclass(frozen=True)
class Flap:
    """A trailing-edge flap, turned by a servo angle.

    `eta_from` and `eta_to` are fractions of the span length along the sections. A positive
    flap angle is right-hand about the lateral direction `m` at the flap: it moves the trailing
    edge toward the lower side. No code of this stage uses the sign.
    """

    angle: Signal
    hinge_x_over_c: float
    eta_from: float = 0.0
    eta_to: float = 1.0
    declared_at: str = field(default_factory=caller_site, compare=False, repr=False)

    def __post_init__(self) -> None:
        site = self.declared_at
        owner = "flap"
        check_wired(owner, self.angle, "rad", site)
        hinge = check_real(owner, "hinge_x_over_c", self.hinge_x_over_c, site)
        if not 0.0 < hinge < 1.0:
            raise refused(owner, f"hinge_x_over_c={hinge:g} must be in (0, 1)", site, value=hinge)
        eta_from = check_real(owner, "eta_from", self.eta_from, site)
        eta_to = check_real(owner, "eta_to", self.eta_to, site)
        if not 0.0 <= eta_from < eta_to <= 1.0:
            raise refused(
                owner,
                f"eta_from={eta_from:g}, eta_to={eta_to:g}: give 0 <= eta_from < eta_to <= 1",
                site,
                eta_from=eta_from,
                eta_to=eta_to,
            )
        _set(self, "hinge_x_over_c", hinge)
        _set(self, "eta_from", eta_from)
        _set(self, "eta_to", eta_to)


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
    ordered = sorted(flaps, key=lambda flap: flap.eta_from)
    for first, second in pairwise(ordered):
        if second.eta_from < first.eta_to:
            raise refused(
                owner,
                f"the flaps at eta ({first.eta_from:g}, {first.eta_to:g}) and "
                f"({second.eta_from:g}, {second.eta_to:g}) overlap",
                site,
                eta=[(first.eta_from, first.eta_to), (second.eta_from, second.eta_to)],
                flap_sites=[first.declared_at, second.declared_at],
            )


@dataclass(frozen=True)
class Foil:
    """A lifting foil: sections from port to starboard, and its flaps.

    Coordinates: body axes at zero joint angles; `frame` moves the part (module docstring).
    The flaps share one `hinge_x_over_c` and do not overlap in `eta`. A foil can bend (a V
    foil, a winglet): at a bend the two sides meet in a mitre. The shape refuses a bend of more
    than 135 degrees (`hydrosandbox.definition.shape.BEND_LIMIT_RAD`).
    """

    name: str
    sections: tuple[Section, ...]
    flaps: tuple[Flap, ...] = ()
    frame: Frame = BODY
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
        check_type(owner, "frame", self.frame, Frame, site)

    @cached_property
    def shape(self) -> Shape:
        """The shape of the foil: the typed shape of its sections. It is made at the first ask
        and kept. It is not a field: `==`, the hash, `repr` and the document do not read it."""
        return TypedShape(self.sections, owner_text("foil", self.name), self.declared_at)


@dataclass(frozen=True)
class Strut:
    """A strut: a lifting surface with no flap, sections from root to tip.

    Coordinates: body axes at zero joint angles; `frame` moves the part (module docstring).
    """

    name: str
    sections: tuple[Section, ...]
    frame: Frame = BODY
    declared_at: str = field(default_factory=caller_site, compare=False, repr=False)

    def __post_init__(self) -> None:
        site = self.declared_at
        check_name("strut", self.name, site)
        owner = owner_text("strut", self.name)
        _set(self, "sections", _sections(owner, self.sections, site))
        check_type(owner, "frame", self.frame, Frame, site)

    @cached_property
    def shape(self) -> Shape:
        """The shape of the strut: the typed shape of its sections. It is made at the first ask
        and kept. It is not a field: `==`, the hash, `repr` and the document do not read it."""
        return TypedShape(self.sections, owner_text("strut", self.name), self.declared_at)


# Bodies of revolution and thrust


@dataclass(frozen=True)
class Pod:
    """A body of revolution. Its axis goes from the nose along -x of the body.

    A station is `(x_from_nose_m, radius_m)`. Only the first and the last station can have
    radius 0.

    Coordinates: body axes at zero joint angles; `frame` moves the part (module docstring).
    """

    name: str
    nose_m: Vec3
    stations: tuple[tuple[float, float], ...]
    frame: Frame = BODY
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
        check_type(owner, "frame", self.frame, Frame, site)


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
    """A propeller driven by a shaft speed. `axis` is the thrust direction.

    `open_water` is the record of its thrust curve (`OpenWater`). With None the propeller has no
    thrust and no torque in the simulator.

    Coordinates: body axes at zero joint angles; `frame` moves the part (module docstring).
    """

    name: str
    shaft_speed: Signal
    diameter_m: float
    position_m: Vec3
    axis: Vec3 = (1.0, 0.0, 0.0)
    frame: Frame = BODY
    open_water: OpenWater | None = None
    declared_at: str = field(default_factory=caller_site, compare=False, repr=False)

    def __post_init__(self) -> None:
        site = self.declared_at
        check_name("propeller", self.name, site)
        owner = owner_text("propeller", self.name)
        check_wired(owner, self.shaft_speed, "rev/s", site)
        _set(self, "diameter_m", check_positive(owner, "diameter_m", self.diameter_m, site))
        _set(self, "position_m", check_vec3(owner, "position_m", self.position_m, site))
        _set(self, "axis", check_direction(owner, "axis", self.axis, site))
        check_type(owner, "frame", self.frame, Frame, site)
        if self.open_water is not None:
            check_type(owner, "open_water", self.open_water, OpenWater, site)


# Mass


BODY_NAME = "body"
"""The name of the body of a craft where a name is necessary: the first load of
`sim.statics.masses`, the owner of a refusal of `Body`. No part of a craft can have this name."""


@dataclass(frozen=True, init=False)
class Body:
    """The rigid body of a craft: its mass, its centre of gravity and its inertia about the
    centre of gravity, in body axes. It is not a part: give it to `hs.Craft(..., body=...)`.

    `Body(mass_kg, cg_m, gyradius_m=None, inertia_cg_kgm2=None)`: give exactly one of the two
    last. With `gyradius_m` (the radius of gyration about each body axis, m) the inertia is the
    diagonal `mass_kg * r * r` of each axis, in this order of the operations. The inertia must be
    symmetric and positive definite. The record keeps the inertia, not the radii: a body from
    radii and a body from the same inertia are equal, and they have one document.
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

    Coordinates: body axes at zero joint angles; `frame` moves the part (module docstring).
    """

    name: str
    mass_kg: float
    position_m: Vec3
    frame: Frame = BODY
    declared_at: str = field(default_factory=caller_site, compare=False, repr=False)

    def __post_init__(self) -> None:
        site = self.declared_at
        check_name("point mass", self.name, site)
        owner = owner_text("point mass", self.name)
        _set(self, "mass_kg", check_positive(owner, "mass_kg", self.mass_kg, site))
        _set(self, "position_m", check_vec3(owner, "position_m", self.position_m, site))
        check_type(owner, "frame", self.frame, Frame, site)


# Sensors


@dataclass(frozen=True)
class HeightRadar:
    """A height radar. `boresight` is the beam direction; the default is down.

    Coordinates: body axes at zero joint angles; `frame` moves the part (module docstring).
    """

    name: str
    position_m: Vec3
    boresight: Vec3 = (0.0, 0.0, 1.0)
    frame: Frame = BODY
    declared_at: str = field(default_factory=caller_site, compare=False, repr=False)

    def __post_init__(self) -> None:
        site = self.declared_at
        check_name("height radar", self.name, site)
        owner = owner_text("height radar", self.name)
        _set(self, "position_m", check_vec3(owner, "position_m", self.position_m, site))
        _set(self, "boresight", check_direction(owner, "boresight", self.boresight, site))
        check_type(owner, "frame", self.frame, Frame, site)


LiftingPart = Foil | Strut
"""A part with sections: the mesh puts vortex rings on it."""

Part = Servo | Shaft | Foil | Strut | Pod | Propeller | PointMass | HeightRadar
"""Any part of a craft. The body (`Body`) is not a part."""
