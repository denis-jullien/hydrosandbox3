"""Cases: what a run holds and what moves. Small frozen records that convert to documents.

- `Captive`: body velocities and joint and flap angles that are held. One steady solve.
- `Prescribed`: the body velocities and the angles as laws in time (`hydrosandbox.case.laws`),
  for a duration; optional a frozen sinusoidal gust (`SineGust`). A time march.

The motion keys are the six body velocity quantities of `hs.flight`: `surge`, `sway`, `heave`
(m/s) and `roll_rate`, `pitch_rate`, `yaw_rate` (rad/s). A quantity that is not given is 0.
A height or an attitude quantity in the motion is refused. A case takes the height and the
attitude with the keyword `pose=` (free-surface design 6, plan ruling P5): the keys
`flight.height`, `flight.roll` and `flight.pitch`, numbers. For a `Prescribed` case it is the
pose at the start of the march. The simulator reads the pose with `Solve.free_surface` not
`"none"`; with `"none"` the pose has no effect (a health line says so).
The angle keys are signals; the simulator checks them against its craft (the joint signals of
the frame tree and the flap angle signals, inside the travel `limits_rad` of the joint or the
flap that owns each one).

Stored form (the form of the document): `motion`, `angles` and `pose` are tuples of
`(key, value)` pairs, the motion in the order of the body velocities, the pose in the order of
`POSE_KEYS` and the angles in the order of their text. So two cases with the same keys in a
different order are equal and have one identity.
"""

from __future__ import annotations

import math
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any, cast

import numpy as np
from numpy.typing import ArrayLike, NDArray

from hydrosandbox._checks import (
    check_angle,
    check_direction,
    check_positive,
    check_real,
    check_type,
    check_vec3,
    refused,
)
from hydrosandbox._site import caller_site
from hydrosandbox.case.laws import LAWS, Law, is_zero
from hydrosandbox.definition.parts import Vec3
from hydrosandbox.errors import InvalidDefinition, nearest
from hydrosandbox.flight import flight
from hydrosandbox.handles import Quantity, Signal
from hydrosandbox.sea.sea import Sea

BODY_VELOCITIES: tuple[Quantity, ...] = (
    flight.surge,
    flight.sway,
    flight.heave,
    flight.roll_rate,
    flight.pitch_rate,
    flight.yaw_rate,
)
"""The motion keys of a case, in the order of `nu` (u, v, w, p, q, r)."""

RATES: tuple[Quantity, ...] = BODY_VELOCITIES[3:]
"""The rotation rates of the body."""

_POSE = ("height", "down", "position", "pitch", "roll", "q")
"""Quantities of the position and the attitude: not body velocities, so not motion keys."""

POSE_KEYS: tuple[Quantity, ...] = (flight.height, flight.roll, flight.pitch)
"""The keys of the pose of a case (plan ruling P5), in the stored order: the height of the body
origin above calm water (m, positive up), the roll and the pitch (rad)."""


@dataclass(frozen=True)
class SineGust:
    """A frozen sinusoidal gust: water velocity amplitude_ms * cos(2 pi (X . along) /
    wavelength_m + phase_rad), X in axes fixed to the water that are the body axes at t = 0.

    `along` is a direction; the gust uses it as a unit vector.
    """

    amplitude_ms: Vec3
    wavelength_m: float
    along: Vec3 = (1.0, 0.0, 0.0)
    phase_rad: float = 0.0
    declared_at: str = field(default_factory=caller_site, compare=False, repr=False)

    def __post_init__(self) -> None:
        site, owner = self.declared_at, "SineGust"
        object.__setattr__(
            self, "amplitude_ms", check_vec3(owner, "amplitude_ms", self.amplitude_ms, site)
        )
        object.__setattr__(
            self, "wavelength_m", check_positive(owner, "wavelength_m", self.wavelength_m, site)
        )
        object.__setattr__(self, "along", check_direction(owner, "along", self.along, site))
        object.__setattr__(self, "phase_rad", check_real(owner, "phase_rad", self.phase_rad, site))

    def velocity_ms(self, points_m: ArrayLike) -> NDArray[np.float64]:
        """The water velocity (P, 3) at the points `points_m` (P, 3) of the water axes."""
        points = np.asarray(points_m, dtype=np.float64).reshape(-1, 3)
        unit = np.array(self.along) / math.hypot(*self.along)
        wave = np.cos(2.0 * np.pi * (points @ unit) / self.wavelength_m + self.phase_rad)
        return wave[:, None] * np.array(self.amplitude_ms)[None, :]


def _pairs(owner: str, label: str, given: object, site: str) -> dict[Any, Any]:
    """`given` as a dictionary; a mapping or a sequence of (key, value) pairs."""
    try:
        return dict(cast(Mapping[Any, Any], given))
    except (TypeError, ValueError):
        raise refused(
            owner, f"{label} is a {type(given).__name__}, give a mapping", site, field=label
        ) from None


def _value(owner: str, label: str, value: object, laws: bool, site: str) -> Law | float:
    """A float, or with `laws` a law record."""
    if laws and isinstance(value, LAWS):
        return value  # pyright: ignore[reportReturnType]
    if laws and not isinstance(value, int | float | np.floating | np.integer):
        raise refused(
            owner,
            f"{label}={value!r} is a {type(value).__name__}, give a number or a law (Hold, "
            "Sine, Step, Samples)",
            site,
            field=label,
        )
    return check_real(owner, label, value, site)


def _motion(owner: str, given: object, laws: bool, site: str) -> tuple[tuple[Quantity, Any], ...]:
    """The motion pairs in the order of `BODY_VELOCITIES`. All wrong keys in one error. A
    height or an attitude key gets a reason that names the keyword `pose=`."""
    items = _pairs(owner, "motion", given, site)
    wrong = [key for key in items if not (isinstance(key, Quantity) and key in BODY_VELOCITIES)]
    if wrong:
        names = [key.name if isinstance(key, Quantity) else str(key) for key in wrong]
        known = [q.name for q in BODY_VELOCITIES]
        near = [nearest(name, known) for name in names]
        reason = ""
        if any(name in _POSE for name in names):
            reason = (
                "Height and attitude are not motion keys: give them with the keyword pose= "
                "(hs.flight.height, hs.flight.roll, hs.flight.pitch). "
            )
        others = [
            f"give hs.flight.{hint}, not {key!r}" if hint is not None else f"not {key!r}"
            for key, hint in zip(wrong, near, strict=True)
            if not isinstance(key, Quantity)
        ]
        if others:
            reason += f"A motion key is a handle of hs.flight, not a text: {'; '.join(others)}. "
        raise InvalidDefinition(
            f"{owner}: motion key(s) {', '.join(names)} are not body velocities. {reason}Give "
            "the body velocities (hs.flight.surge, sway, heave) and the rates (roll_rate, "
            f"pitch_rate, yaw_rate), declared at {site}",
            data={
                "owner": owner,
                "keys": names,
                "nearest": near,
                "known": known,
                "site": site,
            },
        )
    return tuple(
        (key, _value(owner, f"motion[{key.name}]", items[key], laws, site))
        for key in BODY_VELOCITIES
        if key in items
    )


def _pose(owner: str, given: object, site: str) -> tuple[tuple[Quantity, float], ...]:
    """The pose pairs in the order of `POSE_KEYS` (None: no pose). A key that is not in
    `POSE_KEYS` is refused with the others in one error; the height is a real number, the roll
    and the pitch are angles in rad."""
    items = {} if given is None else _pairs(owner, "pose", given, site)
    wrong = [key for key in items if not (isinstance(key, Quantity) and key in POSE_KEYS)]
    if wrong:
        names = [key.name if isinstance(key, Quantity) else str(key) for key in wrong]
        raise refused(
            owner,
            f"pose key(s) {', '.join(names)} are not pose keys; the pose takes hs.flight.height "
            "(m, positive up), hs.flight.roll and hs.flight.pitch (rad)",
            site,
            field="pose",
            keys=names,
        )

    def value(key: Quantity) -> float:
        label = f"pose[{key.name}]"
        if key == flight.height:
            return check_real(owner, label, items[key], site)
        return check_angle(owner, label, items[key], site)

    return tuple((key, value(key)) for key in POSE_KEYS if key in items)


def _angles(owner: str, given: object, laws: bool, site: str) -> tuple[tuple[Signal, Any], ...]:
    """The angle pairs in the order of the signal text. All keys that are not signals in one
    error."""
    items = {} if given is None else _pairs(owner, "angles", given, site)
    wrong = [str(key) for key in items if not isinstance(key, Signal)]
    if wrong:
        raise refused(
            owner,
            f"angle key(s) {', '.join(wrong)} are not signals; give the angle signals of joints "
            "and flaps (joint.angle, flap.angle)",
            site,
            keys=wrong,
        )

    def value(key: Signal) -> Law | float:
        label = f"angles[{key}]"
        checked = _value(owner, label, items[key], laws, site)
        return checked if isinstance(checked, LAWS) else check_angle(owner, label, checked, site)

    return tuple((key, value(key)) for key in sorted(items, key=str))


SEA_REFUSAL = (
    "a sea changes with time, and a captive case (a trim) is a steady solve; use "
    "hs.Prescribed(..., sea=...)"
)
"""The refusal of a sea in a steady case (sea design 6.3)."""


@dataclass(frozen=True, init=False)
class Captive:
    """Body velocities and joint angles that are held. `motion` maps flight quantities
    (surge, sway, heave, roll_rate, pitch_rate, yaw_rate) to values; a quantity that is not
    given is 0. `angles` maps joint and flap angle signals to values.

    `pose` maps `flight.height` (m, positive up), `flight.roll` and `flight.pitch` (rad) to
    numbers (plan ruling P5; free-surface design 6): the height and the attitude of the body
    against calm water. A roll or a pitch that is not given is 0. With `Solve.free_surface` not
    `"none"`, `Simulator.captive` needs the height, and it refuses a vertical velocity in the
    earth frame (decision D3: give the incidence with the pitch). With `"none"` the pose has no
    effect.

    `sea` is a keyword only to refuse a value that is not None: a sea changes with time, and a
    captive case is a steady solve (use `Prescribed`).

    A captive case needs a forward speed (`surge > 0`): the straight wake goes along the onset
    flow. The constructor also takes the stored form (module docstring).
    """

    motion: tuple[tuple[Quantity, float], ...]
    angles: tuple[tuple[Signal, float], ...] = ()
    pose: tuple[tuple[Quantity, float], ...] = ()
    declared_at: str = field(default="", compare=False, repr=False)

    def __init__(
        self,
        motion: Mapping[Quantity, float],
        angles: Mapping[Signal, float] | None = None,
        *,
        pose: Mapping[Quantity, float] | None = None,
        sea: Sea | None = None,
        declared_at: str | None = None,
    ) -> None:
        site = caller_site() if declared_at is None else declared_at
        owner = "Captive"
        # The sea is refused first: a captive case takes no sea with any motion, so the fix is
        # another case (`Prescribed`), not a change of the motion that the surge check reads.
        if sea is not None:
            raise refused(owner, SEA_REFUSAL, site, field="sea")
        pairs = _motion(owner, motion, False, site)
        surge = float(dict(pairs).get(flight.surge, 0.0))
        if not surge > 0.0:
            raise refused(
                owner,
                f"surge={surge:g} m/s; a captive case needs a forward speed (surge > 0): the "
                "straight wake goes along the onset flow",
                site,
                field="surge",
                value=surge,
            )
        object.__setattr__(self, "motion", pairs)
        object.__setattr__(self, "angles", _angles(owner, angles, False, site))
        object.__setattr__(self, "pose", _pose(owner, pose, site))
        object.__setattr__(self, "declared_at", site)


@dataclass(frozen=True, init=False)
class Prescribed:
    """Body velocities and joint and flap angles as laws in time, for `duration_s`.

    `motion` maps the body velocity quantities to laws or numbers (a number holds); a quantity
    that is not given is 0. `angles` maps joint and flap angle signals to laws or numbers.
    `gust`: a frozen sinusoidal gust, or None; it needs a motion with no rotation (each rate 0
    at all times), because its water axes are the body axes at t = 0 moved by the body velocity.

    `sea`: a `hs.Sea` (incident waves), or None. A case takes a gust or a sea, not both. A rate
    is allowed with a sea: the sea rows are made at each step. `heading_deg`: the compass
    direction of the body x axis at the start of the march (the yaw from north, positive to the
    east, in [-360, 360]); it has an effect only with a sea. Both are left out of the document
    at their defaults.

    `pose` maps `flight.height` (m, positive up), `flight.roll` and `flight.pitch` (rad) to
    numbers, as for `Captive` (plan ruling P5; free-surface design 6): the pose at the start of
    the march. The simulator moves it at each step with the velocity laws (`body.pose_step`).
    With `Solve.free_surface` not `"none"`, `Simulator.prescribed` needs the height; with
    `"none"` the pose has no effect. The constructor also takes the stored form (module
    docstring).
    """

    motion: tuple[tuple[Quantity, Law | float], ...]
    duration_s: float
    angles: tuple[tuple[Signal, Law | float], ...] = ()
    gust: SineGust | None = None
    pose: tuple[tuple[Quantity, float], ...] = ()
    sea: Sea | None = None
    heading_deg: float = 0.0
    declared_at: str = field(default="", compare=False, repr=False)

    def __init__(
        self,
        motion: Mapping[Quantity, Law | float],
        angles: Mapping[Signal, Law | float] | None = None,
        *,
        duration_s: float,
        gust: SineGust | None = None,
        sea: Sea | None = None,
        heading_deg: float = 0.0,
        pose: Mapping[Quantity, float] | None = None,
        declared_at: str | None = None,
    ) -> None:
        site = caller_site() if declared_at is None else declared_at
        owner = "Prescribed"
        pairs = _motion(owner, motion, True, site)
        duration = check_positive(owner, "duration_s", duration_s, site)
        if gust is not None:
            check_type(owner, "gust", gust, SineGust, site)
            turning = [key.name for key, law in pairs if key in RATES and not is_zero(law)]
            if turning:
                raise refused(
                    owner,
                    f"rate(s) {', '.join(turning)} with a gust: a gust needs a motion with no "
                    "rotation",
                    site,
                    keys=turning,
                )
        if sea is not None:
            check_type(owner, "sea", sea, Sea, site)
            if gust is not None:
                raise refused(owner, "a case takes a gust or a sea, not both", site, field="sea")
        heading = check_real(owner, "heading_deg", heading_deg, site)
        if not -360.0 <= heading <= 360.0:
            raise refused(
                owner,
                f"heading_deg={heading:g} is outside [-360, 360]",
                site,
                field="heading_deg",
                value=heading,
            )
        if sea is None and heading != 0.0:
            raise refused(
                owner,
                f"heading_deg={heading:g} with no sea; heading_deg has an effect only with a sea",
                site,
                field="heading_deg",
                value=heading,
            )
        object.__setattr__(self, "motion", pairs)
        object.__setattr__(self, "duration_s", duration)
        object.__setattr__(self, "angles", _angles(owner, angles, True, site))
        object.__setattr__(self, "gust", gust)
        object.__setattr__(self, "sea", sea)
        object.__setattr__(self, "heading_deg", heading)
        object.__setattr__(self, "pose", _pose(owner, pose, site))
        object.__setattr__(self, "declared_at", site)
