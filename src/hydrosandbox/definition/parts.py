"""Parts: the typed records of a craft.

Each part is a frozen dataclass. It checks its values at construction and records the line of
user code that declared it (`declared_at`). A part makes the handles of what it owns: a servo
gives `angle`, `rate` and `command`; a shaft gives `speed` and `command`.

A part keeps each sequence as a tuple, so it is hashable and compares by value. A list given
by the caller becomes a tuple.

Section order (the mesh uses it): the span direction `s` goes from the first section to the
last. The chord direction `c` goes from the leading edge to the trailing edge. The upper side
of a section is `c x s`. List a foil from port to starboard to have its upper side up.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass, field

import numpy as np

from hydrosandbox._site import caller_site
from hydrosandbox.definition.airfoil import Airfoil
from hydrosandbox.errors import InvalidDefinition, LooksLikeDegrees, UnitMismatch
from hydrosandbox.handles import BODY, Control, Frame, Signal
from hydrosandbox.units import angle_rad

Vec3 = tuple[float, float, float]
"""A vector of 3 components in the axes of a frame."""

Mat3 = tuple[Vec3, Vec3, Vec3]
"""A 3 x 3 matrix, by rows."""

_SYMMETRY_TOL = 1e-9
"""Largest asymmetry of an inertia matrix, as a fraction of its largest term."""


# Checks. Each one raises with the part, the field, the value and the declaration site.


def _refused(owner: str, problem: str, site: str, **data: object) -> InvalidDefinition:
    return InvalidDefinition(
        f"{owner}: {problem}, declared at {site}", data={"owner": owner, **data, "site": site}
    )


def _owner(kind: str, name: str) -> str:
    return f"{kind} {name!r}"


def _name(kind: str, name: object, site: str) -> None:
    if not isinstance(name, str) or not name or "." in name:
        raise _refused(
            kind, f"name {name!r} must not be empty and must not contain '.'", site, name=name
        )


def _real(owner: str, label: str, value: object, site: str) -> float:
    try:
        number = float(value)  # pyright: ignore[reportArgumentType]
    except TypeError, ValueError:
        number = math.nan
    if not math.isfinite(number):
        raise _refused(owner, f"{label}={value!r} is not a finite number", site, field=label)
    return number


def _positive(owner: str, label: str, value: object, site: str) -> float:
    number = _real(owner, label, value, site)
    if not number > 0.0:
        raise _refused(owner, f"{label}={number:g} must be > 0", site, field=label, value=number)
    return number


def _angle(owner: str, label: str, value: object, site: str) -> float:
    number = _real(owner, label, value, site)
    try:
        return angle_rad(number, label)
    except LooksLikeDegrees as error:
        raise LooksLikeDegrees(
            f"{owner}: {error.message}, declared at {site}",
            data={"owner": owner, **error.data, "site": site},
        ) from None


def _vec3(owner: str, label: str, value: object, site: str) -> Vec3:
    items = _items(owner, label, value, 3, site)
    return (
        _real(owner, label, items[0], site),
        _real(owner, label, items[1], site),
        _real(owner, label, items[2], site),
    )


def _direction(owner: str, label: str, value: object, site: str) -> Vec3:
    vector = _vec3(owner, label, value, site)
    if math.hypot(*vector) == 0.0:
        raise _refused(owner, f"{label} is the zero vector", site, field=label)
    return vector


def _items(
    owner: str, label: str, value: object, size: int | None, site: str
) -> tuple[object, ...]:
    if isinstance(value, str) or not isinstance(value, Sequence | np.ndarray):
        raise _refused(owner, f"{label}={value!r} is not a sequence", site, field=label)
    items = tuple(value)  # pyright: ignore[reportUnknownArgumentType]
    if size is not None and len(items) != size:
        raise _refused(
            owner, f"{label} has {len(items)} items, give {size}", site, field=label, size=size
        )
    return items


def _range(owner: str, label: str, values: tuple[float, float], site: str) -> None:
    low, high = values
    if not low < high:
        raise _refused(
            owner, f"{label}=({low:g}, {high:g}) must have low < high", site, field=label
        )


def _of_type(owner: str, label: str, value: object, kind: type, site: str) -> None:
    if not isinstance(value, kind):
        raise _refused(
            owner,
            f"{label} is {type(value).__name__}, give {kind.__name__}",
            site,
            field=label,
        )


def _wired(reader: str, signal: object, expected: str, site: str) -> None:
    if not isinstance(signal, Signal):
        raise _refused(
            reader, f"the input is {type(signal).__name__}, give a Signal", site, field="input"
        )
    if signal.unit != expected:
        given = signal.unit if signal.unit is not None else "no unit"
        raise UnitMismatch(
            f"{reader} reads {signal} in {given}, and expects {expected}, declared at {site}",
            data={
                "reader": reader,
                "signal": str(signal),
                "given": signal.unit,
                "expected": expected,
                "site": site,
            },
        )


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
        _name("servo", self.name, site)
        owner = _owner("servo", self.name)
        time_constant = _positive(owner, "time_constant_s", self.time_constant_s, site)
        _set(self, "time_constant_s", time_constant)
        items = _items(owner, "limits_rad", self.limits_rad, 2, site)
        limits = (
            _angle(owner, "limits_rad", items[0], site),
            _angle(owner, "limits_rad", items[1], site),
        )
        _range(owner, "limits_rad", limits, site)
        _set(self, "limits_rad", limits)

    @property
    def angle(self) -> Signal:
        """The servo angle, positive by the right-hand rule about the axis it turns."""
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
        _name("shaft", self.name, site)
        owner = _owner("shaft", self.name)
        time_constant = _positive(owner, "time_constant_s", self.time_constant_s, site)
        _set(self, "time_constant_s", time_constant)
        items = _items(owner, "limits_revps", self.limits_revps, 2, site)
        limits = (
            _real(owner, "limits_revps", items[0], site),
            _real(owner, "limits_revps", items[1], site),
        )
        _range(owner, "limits_revps", limits, site)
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
    """A foil or strut section: leading-edge point, chord, airfoil and twist."""

    le_m: Vec3
    chord_m: float
    airfoil: Airfoil
    twist_rad: float = 0.0
    declared_at: str = field(default_factory=caller_site, compare=False, repr=False)

    def __post_init__(self) -> None:
        site = self.declared_at
        owner = "section"
        _set(self, "le_m", _vec3(owner, "le_m", self.le_m, site))
        _set(self, "chord_m", _positive(owner, "chord_m", self.chord_m, site))
        _of_type(owner, "airfoil", self.airfoil, Airfoil, site)
        _set(self, "twist_rad", _angle(owner, "twist_rad", self.twist_rad, site))


@dataclass(frozen=True)
class Flap:
    """A trailing-edge flap, turned by a servo angle.

    `eta_from` and `eta_to` are fractions of the span length along the sections.
    """

    angle: Signal
    hinge_x_over_c: float
    eta_from: float = 0.0
    eta_to: float = 1.0
    declared_at: str = field(default_factory=caller_site, compare=False, repr=False)

    def __post_init__(self) -> None:
        site = self.declared_at
        owner = "flap"
        _wired(owner, self.angle, "rad", site)
        hinge = _real(owner, "hinge_x_over_c", self.hinge_x_over_c, site)
        if not 0.0 < hinge < 1.0:
            raise _refused(owner, f"hinge_x_over_c={hinge:g} must be in (0, 1)", site, value=hinge)
        eta_from = _real(owner, "eta_from", self.eta_from, site)
        eta_to = _real(owner, "eta_to", self.eta_to, site)
        if not 0.0 <= eta_from < eta_to <= 1.0:
            raise _refused(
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
    items = _items(owner, "sections", sections, None, site)
    if len(items) < 2:
        raise _refused(owner, f"{len(items)} section(s), give 2 or more", site, count=len(items))
    for item in items:
        _of_type(owner, "a section", item, Section, site)
    return tuple(item for item in items if isinstance(item, Section))


@dataclass(frozen=True)
class Foil:
    """A lifting foil: sections from port to starboard, and its flaps."""

    name: str
    sections: tuple[Section, ...]
    flaps: tuple[Flap, ...] = ()
    frame: Frame = BODY
    declared_at: str = field(default_factory=caller_site, compare=False, repr=False)

    def __post_init__(self) -> None:
        site = self.declared_at
        _name("foil", self.name, site)
        owner = _owner("foil", self.name)
        _set(self, "sections", _sections(owner, self.sections, site))
        flaps = _items(owner, "flaps", self.flaps, None, site)
        for flap in flaps:
            _of_type(owner, "a flap", flap, Flap, site)
        _set(self, "flaps", flaps)
        _of_type(owner, "frame", self.frame, Frame, site)


@dataclass(frozen=True)
class Strut:
    """A strut: a lifting surface with no flap, sections from root to tip."""

    name: str
    sections: tuple[Section, ...]
    frame: Frame = BODY
    declared_at: str = field(default_factory=caller_site, compare=False, repr=False)

    def __post_init__(self) -> None:
        site = self.declared_at
        _name("strut", self.name, site)
        owner = _owner("strut", self.name)
        _set(self, "sections", _sections(owner, self.sections, site))
        _of_type(owner, "frame", self.frame, Frame, site)


# Bodies of revolution and thrust


@dataclass(frozen=True)
class Pod:
    """A body of revolution. Its axis goes from the nose along -x of the frame.

    A station is `(x_from_nose_m, radius_m)`.
    """

    name: str
    nose_m: Vec3
    stations: tuple[tuple[float, float], ...]
    frame: Frame = BODY
    declared_at: str = field(default_factory=caller_site, compare=False, repr=False)

    def __post_init__(self) -> None:
        site = self.declared_at
        _name("pod", self.name, site)
        owner = _owner("pod", self.name)
        _set(self, "nose_m", _vec3(owner, "nose_m", self.nose_m, site))
        stations: list[tuple[float, float]] = []
        for k, item in enumerate(_items(owner, "stations", self.stations, None, site)):
            label = f"stations[{k}]"
            pair = _items(owner, label, item, 2, site)
            x = _real(owner, label, pair[0], site)
            radius = _real(owner, label, pair[1], site)
            if radius < 0.0:
                raise _refused(owner, f"{label}: radius {radius:g} < 0", site, index=k)
            if stations and not x > stations[-1][0]:
                raise _refused(owner, f"{label}: x {x:g} does not increase", site, index=k)
            stations.append((x, radius))
        if len(stations) < 2:
            raise _refused(
                owner, f"{len(stations)} station(s), give 2 or more", site, count=len(stations)
            )
        _set(self, "stations", tuple(stations))
        _of_type(owner, "frame", self.frame, Frame, site)


@dataclass(frozen=True)
class Propeller:
    """A propeller driven by a shaft speed. `axis` is the thrust direction."""

    name: str
    shaft_speed: Signal
    diameter_m: float
    position_m: Vec3
    axis: Vec3 = (1.0, 0.0, 0.0)
    frame: Frame = BODY
    declared_at: str = field(default_factory=caller_site, compare=False, repr=False)

    def __post_init__(self) -> None:
        site = self.declared_at
        _name("propeller", self.name, site)
        owner = _owner("propeller", self.name)
        _wired(owner, self.shaft_speed, "rev/s", site)
        _set(self, "diameter_m", _positive(owner, "diameter_m", self.diameter_m, site))
        _set(self, "position_m", _vec3(owner, "position_m", self.position_m, site))
        _set(self, "axis", _direction(owner, "axis", self.axis, site))
        _of_type(owner, "frame", self.frame, Frame, site)


# Mass


@dataclass(frozen=True)
class RigidBody:
    """The rigid body of the craft: mass, centre of gravity and inertia about it, body axes."""

    name: str
    mass_kg: float
    cg_m: Vec3
    inertia_cg_kgm2: Mat3
    declared_at: str = field(default_factory=caller_site, compare=False, repr=False)

    def __post_init__(self) -> None:
        site = self.declared_at
        _name("rigid body", self.name, site)
        owner = _owner("rigid body", self.name)
        _set(self, "mass_kg", _positive(owner, "mass_kg", self.mass_kg, site))
        _set(self, "cg_m", _vec3(owner, "cg_m", self.cg_m, site))
        rows = _items(owner, "inertia_cg_kgm2", self.inertia_cg_kgm2, 3, site)
        inertia: Mat3 = (
            _vec3(owner, "inertia_cg_kgm2", rows[0], site),
            _vec3(owner, "inertia_cg_kgm2", rows[1], site),
            _vec3(owner, "inertia_cg_kgm2", rows[2], site),
        )
        matrix = np.array(inertia, dtype=float)
        asymmetry = float(np.max(np.abs(matrix - matrix.T)))
        if asymmetry > _SYMMETRY_TOL * float(np.max(np.abs(matrix))):
            raise _refused(
                owner,
                f"inertia_cg_kgm2 is not symmetric (largest difference {asymmetry:g})",
                site,
                inertia=inertia,
            )
        smallest = float(np.min(np.linalg.eigvalsh(matrix)))
        if not smallest > 0.0:
            raise _refused(
                owner,
                f"inertia_cg_kgm2 is not positive definite (smallest eigenvalue {smallest:g})",
                site,
                inertia=inertia,
            )
        _set(self, "inertia_cg_kgm2", inertia)


@dataclass(frozen=True)
class PointMass:
    """A point mass: a payload or a ballast, attached to a frame."""

    name: str
    mass_kg: float
    position_m: Vec3
    frame: Frame = BODY
    declared_at: str = field(default_factory=caller_site, compare=False, repr=False)

    def __post_init__(self) -> None:
        site = self.declared_at
        _name("point mass", self.name, site)
        owner = _owner("point mass", self.name)
        _set(self, "mass_kg", _positive(owner, "mass_kg", self.mass_kg, site))
        _set(self, "position_m", _vec3(owner, "position_m", self.position_m, site))
        _of_type(owner, "frame", self.frame, Frame, site)


# Sensors


@dataclass(frozen=True)
class HeightRadar:
    """A height radar. `boresight` is the beam direction; the default is down."""

    name: str
    position_m: Vec3
    boresight: Vec3 = (0.0, 0.0, 1.0)
    frame: Frame = BODY
    declared_at: str = field(default_factory=caller_site, compare=False, repr=False)

    def __post_init__(self) -> None:
        site = self.declared_at
        _name("height radar", self.name, site)
        owner = _owner("height radar", self.name)
        _set(self, "position_m", _vec3(owner, "position_m", self.position_m, site))
        _set(self, "boresight", _direction(owner, "boresight", self.boresight, site))
        _of_type(owner, "frame", self.frame, Frame, site)


LiftingPart = Foil | Strut
"""A part with sections: the mesh puts vortex rings on it."""

Part = Servo | Shaft | Foil | Strut | Pod | Propeller | RigidBody | PointMass | HeightRadar
"""Any part of a craft."""
