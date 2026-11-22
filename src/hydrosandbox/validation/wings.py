"""The test wings of the validation: one foil on a body, made through the public definition
records, with the mesh plan of each wing.

Each function returns `(vessel, plan)`. The caller chooses `hs.mesh` (the gates must pass) or
`hs.mesh_unchecked` (the 2-D stand-in of a very large aspect ratio with one strip cannot pass
the ring aspect gate).

The layout of a wing (`walree1999` §2.5, after Hough 1976; design 19.11, item 1a): `spanwise`
strips of one width `w = b / (spanwise + 2 tip_inset)` (in y) over the span `b` between the two
ends; the outermost ring edge is `tip_inset * w` inside each end (the free tip width of the
source, 0.25 by default; 0 gives strips of one width up to the ends).

The plan of a wing:

- `max_ring_aspect` is the strip width (along the leading edge, as the mesher measures it) over
  the mean ring chord, plus 1e-9 for round-off, so the mesher makes `spanwise` strips;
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
from hydrosandbox.mesh.plan import TIP_INSET, MeshPlan, PartPlan, mean_chord_m, segment_lengths_m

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
"""The ends of the elliptic wing, as a fraction of the half span (the chord is zero at the
tip)."""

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
    tip_inset: float = TIP_INSET,
) -> tuple[Vessel[WingParts], MeshPlan]:
    """A rectangular wing in the plane z = 0, with its mesh plan.

    Sections of chord `chord_m` at the two tips, y = -+ b / 2 with `b = aspect_ratio *
    chord_m`, and at y = 0 when `sweep_rad` is not 0. The mesher makes `spanwise` strips of one
    width with the free tip width `tip_inset` (module docstring), so the lattice has
    `chordwise` by `spanwise` rings. The quarter-chord line goes through the body origin; a
    sweep moves it aft by `|y| tan(sweep_rad)` (a swept wing needs an even `spanwise`, so that
    a ring edge is at the section y = 0). The section is the parabolic camber
    line `z_c / c = 4 f (x/c) (1 - x/c)`, `f = camber_ratio`, toward the upper side (-z), in a
    1 % thick shape. `flap_chord_ratio` adds a flap on the full span with its hinge at
    `x/c = 1 - flap_chord_ratio`, turned by the angle of the servo `flap`.
    """
    if sweep_rad != 0.0 and spanwise % 2:
        raise InvalidDefinition(
            f"rectangular wing: sweep_rad={sweep_rad:g} needs an even spanwise count, not "
            f"{spanwise}, so that a ring edge is at y = 0",
            data={"spanwise": spanwise, "sweep_rad": sweep_rad},
        )
    half_span_m = 0.5 * aspect_ratio * chord_m
    y = np.array([-half_span_m, half_span_m] if sweep_rad == 0.0
                 else [-half_span_m, 0.0, half_span_m])
    chords = np.full_like(y, chord_m)
    quarter_x = -np.abs(y) * math.tan(sweep_rad)
    airfoil = _cambered(camber_ratio)
    flaps = () if flap_chord_ratio is None else (1.0 - flap_chord_ratio,)
    vessel = _vessel("rectangular", y, chords, quarter_x, airfoil, flaps)
    # The two halves of a swept wing have the same length: one strip width on the whole span.
    width_m = float(np.sum(segment_lengths_m(vessel.parts.wing))) / (spanwise + 2.0 * tip_inset)
    return vessel, _plan(vessel.parts.wing, width_m, chordwise, tip_inset, chord_m, speed_ms)


def elliptic(
    *,
    aspect_ratio: float,
    root_chord_m: float,
    chordwise: int,
    spanwise: int,
    speed_ms: float,
    tip_inset: float = TIP_INSET,
) -> tuple[Vessel[WingParts], MeshPlan]:
    """An elliptic wing in the plane z = 0 with a straight quarter-chord line on the body y
    axis, uncambered (the 1 % thick section of `rectangular`), with its mesh plan.

    The chord is `root_chord_m * sqrt(1 - (2 y / b)^2)` with the span
    `b = aspect_ratio * pi * root_chord_m / 4` (the area of the ellipse is `pi c_root b / 4`).
    The ends of the wing are at -+ 0.995 of the half span (the chord is zero at the tip). The
    sections give the chord, so there is one section at each ring edge: `spanwise + 1` sections
    at y = `(k - spanwise / 2) w`, `k = 0 .. spanwise`, with `w = 0.995 b / (spanwise + 2
    tip_inset)`, each with the chord of the ellipse at its y. The part plan has `tip_inset` 0:
    the builder makes the free tip width itself. Thus the defined part is shorter than the wing
    by `tip_inset * w + 0.005 b / 2` at each end (the free tip width plus 0.005 of the half
    span), so its free tip width from the true tip is more than `tip_inset` strips (0.33 at
    `tip_inset` 0.25, 32 strips); the coefficients use the area of the full ellipse. (With a
    section at each end, the mesher would make the chord of the outermost ring edge by linear
    interpolation between two sections, which is not the ellipse.) The time step
    `dt_s = c_m / (chordwise * U)` uses the mean chord `c_m = pi c_root / 4` of the ellipse
    (`walree1999` eq. 5.2 uses the mean chord).
    """
    # The part plan gets 0 (below), so make the check of `PartPlan` on the argument here.
    PartPlan(chordwise=chordwise, tip_inset=tip_inset)
    span_m = aspect_ratio * math.pi * root_chord_m / 4.0
    width_m = _ELLIPTIC_END * span_m / (spanwise + 2.0 * tip_inset)
    y = (np.arange(spanwise + 1) - 0.5 * spanwise) * width_m
    chords = root_chord_m * np.sqrt(1.0 - (2.0 * y / span_m) ** 2)
    vessel = _vessel("elliptic", y, chords, np.zeros_like(y), _cambered(0.0), ())
    # One strip for each pair of sections: the widest strip along the leading edge (it is not
    # straight: the leading edge is at x = c / 4).
    widest_m = float(np.max(segment_lengths_m(vessel.parts.wing)))
    return vessel, _plan(vessel.parts.wing, widest_m, chordwise, 0.0,
                         math.pi * root_chord_m / 4.0, speed_ms)


def _vessel(
    name: str,
    y: np.ndarray,
    chords: np.ndarray,
    quarter_x: np.ndarray,
    airfoil: Airfoil,
    hinges: tuple[float, ...],
) -> Vessel[WingParts]:
    """The vessel of a wing with a section at each `y`."""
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
    return Vessel(name, WingParts(body, wing, servo))


def _plan(
    wing: Foil,
    width_m: float,
    chordwise: int,
    tip_inset: float,
    step_chord_m: float,
    speed_ms: float,
) -> MeshPlan:
    """The mesh plan of a wing: `max_ring_aspect` is the strip width `width_m` (along the
    leading edge) over the mean ring chord of the part; `step_chord_m` is the chord `c` of
    `dt_s = c / (N U)`."""
    aspect = width_m * chordwise / mean_chord_m(wing) * (1.0 + _ASPECT_MARGIN)
    part_plan = PartPlan(chordwise=chordwise, max_ring_aspect=aspect, tip_inset=tip_inset)
    return MeshPlan(
        dt_s=step_chord_m / (chordwise * speed_ms),
        reference_speed_ms=speed_ms,
        speed_range_ms=(speed_ms * (1.0 - _SPEED_SPREAD), speed_ms * (1.0 + _SPEED_SPREAD)),
        plans=(("wing", part_plan),),
    )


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
