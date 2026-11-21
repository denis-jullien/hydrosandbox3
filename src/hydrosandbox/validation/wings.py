"""The test wings of the validation: one foil on a body, made through the public definition
records, with the mesh plan of each wing.

Each function returns `(vessel, plan)`. The caller chooses `hs.mesh` (the gates must pass) or
`hs.mesh_unchecked` (the 2-D stand-in of a very large aspect ratio with one strip cannot pass
the ring aspect gate).

The plan of a wing:

- one strip for each pair of adjacent sections (`max_ring_aspect` is the widest strip over the
  mean ring chord, plus 1e-9 for round-off) and no tip cosine;
- `dt_s = c / (chordwise * U)` with `c` the mean chord: `walree1999` eq. 5.2;
- `speed_range_ms = U * (1 -+ 1e-6)`, the smallest range around `U` that `MeshPlan` accepts
  (it refuses a range with equal ends).

The body and the servo are declarations that a vessel needs. The flow solver of stage 2a does
not use the mass, the inertia or the time constant; the case checks a flap angle against
`limits_rad`.
"""

from __future__ import annotations

import math
from typing import NamedTuple

import numpy as np

from hydrosandbox.definition.airfoil import Airfoil
from hydrosandbox.definition.parts import Flap, Foil, RigidBody, Section, Servo
from hydrosandbox.definition.vessel import Vessel
from hydrosandbox.errors import InvalidDefinition
from hydrosandbox.mesh.plan import MeshPlan, PartPlan

_THICKNESS_RATIO = 0.01
"""The largest thickness over chord of the section around the camber line. The lattice uses
only the mean line; the thickness makes a valid `Airfoil` and loft."""

_SECTION_POINTS = 81
"""Points on each surface of the section, cosine spaced (the count of `Airfoil.naca4`)."""

_SPEED_SPREAD = 1e-6
"""The half width of the speed range, as a fraction of the speed."""

_ASPECT_MARGIN = 1e-9
"""The round-off margin on `max_ring_aspect`."""

_ELLIPTIC_END = 0.995
"""The end sections of the elliptic wing, as a fraction of the half span (the chord is zero at
the tip)."""

_SERVO_LIMITS_RAD = (-0.35, 0.35)
_SERVO_TIME_CONSTANT_S = 0.05
"""The servo of the flap (the values of `tests/helpers.py`): the vessel needs a servo; the solver
of stage 2a does not use its time constant, and a case checks a flap angle against the limits."""


class WingParts(NamedTuple):
    """The parts of a test wing. The flap servo turns a flap of the wing only when the wing
    function has a `flap_chord_ratio`."""

    body: RigidBody
    wing: Foil
    flap: Servo


def rectangular(
    *,
    aspect_ratio: float,
    chord_m: float,
    chordwise: int,
    spanwise: int,
    speed_ms: float,
    sweep_rad: float = 0.0,
    camber_ratio: float = 0.0,
    flap_chord_ratio: float | None = None,
) -> tuple[Vessel[WingParts], MeshPlan]:
    """A rectangular wing in the plane z = 0, with its mesh plan.

    `spanwise + 1` sections of equal spacing along body y, centred on the origin, each of chord
    `chord_m`, so the lattice has `chordwise` by `spanwise` rings. The quarter-chord line goes
    through the body origin; a sweep moves it aft by `|y| tan(sweep_rad)` (a swept wing needs
    an even `spanwise`, so that a section is at y = 0). The section is the parabolic camber
    line `z_c / c = 4 f (x/c) (1 - x/c)`, `f = camber_ratio`, toward the upper side (-z), in a
    1 % thick shape. `flap_chord_ratio` adds a flap on the full span with its hinge at
    `x/c = 1 - flap_chord_ratio`, turned by the angle of the servo `flap`.
    """
    if sweep_rad != 0.0 and spanwise % 2:
        raise InvalidDefinition(
            f"rectangular wing: sweep_rad={sweep_rad:g} needs an even spanwise count, not "
            f"{spanwise}, so that a section is at y = 0",
            data={"spanwise": spanwise, "sweep_rad": sweep_rad},
        )
    y = np.linspace(-0.5, 0.5, spanwise + 1) * aspect_ratio * chord_m
    chords = np.full_like(y, chord_m)
    quarter_x = -np.abs(y) * math.tan(sweep_rad)
    airfoil = _cambered(camber_ratio)
    flaps = () if flap_chord_ratio is None else (1.0 - flap_chord_ratio,)
    return _wing("rectangular", y, chords, quarter_x, airfoil, flaps, chordwise, chord_m,
                 speed_ms)


def elliptic(
    *, aspect_ratio: float, root_chord_m: float, chordwise: int, spanwise: int, speed_ms: float
) -> tuple[Vessel[WingParts], MeshPlan]:
    """An elliptic wing in the plane z = 0 with a straight quarter-chord line on the body y
    axis, uncambered (the 1 % thick section of `rectangular`), with its mesh plan.

    The chord is `root_chord_m * sqrt(1 - (2 y / b)^2)` with the span
    `b = aspect_ratio * pi * root_chord_m / 4` (the area of the ellipse is `pi c_root b / 4`).
    `spanwise + 1` sections uniform in y from -0.995 to 0.995 of the half span (no cosine
    spacing). The time step `dt_s = c_m / (chordwise * U)` uses the mean chord
    `c_m = pi c_root / 4` of the ellipse (`walree1999` eq. 5.2 uses the mean chord).
    """
    span_m = aspect_ratio * math.pi * root_chord_m / 4.0
    eta = np.linspace(-_ELLIPTIC_END, _ELLIPTIC_END, spanwise + 1)
    chords = root_chord_m * np.sqrt(1.0 - eta**2)
    mean_chord_m = math.pi * root_chord_m / 4.0
    return _wing("elliptic", 0.5 * span_m * eta, chords, np.zeros_like(eta), _cambered(0.0), (),
                 chordwise, mean_chord_m, speed_ms)


def _wing(
    name: str,
    y: np.ndarray,
    chords: np.ndarray,
    quarter_x: np.ndarray,
    airfoil: Airfoil,
    hinges: tuple[float, ...],
    chordwise: int,
    mean_chord_m: float,
    speed_ms: float,
) -> tuple[Vessel[WingParts], MeshPlan]:
    servo = Servo("flap", time_constant_s=_SERVO_TIME_CONSTANT_S, limits_rad=_SERVO_LIMITS_RAD)
    sections = tuple(
        Section((float(x + 0.25 * c), float(yy), 0.0), float(c), airfoil)
        for x, yy, c in zip(quarter_x, y, chords, strict=True)
    )
    flaps = tuple(Flap(servo.angle, hinge_x_over_c=hinge) for hinge in hinges)
    wing = Foil("wing", sections=sections, flaps=flaps)
    # The vessel needs a rigid body; the solver of stage 2a does not use its mass or inertia.
    body = RigidBody("body", mass_kg=1.0, cg_m=(0.0, 0.0, 0.0),
                     inertia_cg_kgm2=((1.0, 0.0, 0.0), (0.0, 1.0, 0.0), (0.0, 0.0, 1.0)))
    vessel = Vessel(name, WingParts(body, wing, servo))

    # The rule of the mesh plan: the mean chord over the span length, the chord linear between
    # two sections; the strip width is the distance between two leading edges.
    edges = np.array([section.le_m for section in sections])
    widths = np.linalg.norm(np.diff(edges, axis=0), axis=1)
    plan_chord = float(np.sum(widths * 0.5 * (chords[:-1] + chords[1:])) / np.sum(widths))
    aspect = float(np.max(widths)) * chordwise / plan_chord * (1.0 + _ASPECT_MARGIN)
    part_plan = PartPlan(chordwise=chordwise, max_ring_aspect=aspect, tip_cosine=False)
    plan = MeshPlan(
        dt_s=mean_chord_m / (chordwise * speed_ms),
        reference_speed_ms=speed_ms,
        speed_range_ms=(speed_ms * (1.0 - _SPEED_SPREAD), speed_ms * (1.0 + _SPEED_SPREAD)),
        plans=(("wing", part_plan),),
    )
    return vessel, plan


def _cambered(camber_ratio: float) -> Airfoil:
    """The parabolic camber line `4 f x (1 - x)` with the thickness `4 t x (1 - x)` around it
    (`t` = 0.01), as a point loop. The nose is not round, so the leading edge of the loop is
    the point (0, 0) and the chord line does not turn."""
    x = 0.5 * (1.0 - np.cos(np.linspace(0.0, math.pi, _SECTION_POINTS)))
    shape = 4.0 * x * (1.0 - x)
    mean, half = camber_ratio * shape, 0.5 * _THICKNESS_RATIO * shape
    upper = np.column_stack((x, mean + half))
    lower = np.column_stack((x, mean - half))
    loop = np.vstack((upper[::-1], lower[1:]))
    return Airfoil.from_points(f"parabolic f/c {camber_ratio:g}", loop)
