"""The load of a ventilated strip (ventilation design section 3).

Air on one side of a section gives that side the pressure of the air. Then only the wet face
makes force. For a strip with air on its upper side (`air` above 0):

    cl_a = (pi/2) (alpha_e + alpha_f) + sigma_c,    sigma_c = 2 g z / U^2
    cl_t = min(cl_wet, cl_a)

and mirrored for air on the lower side (`air` below 0). On a section thicker than `THICK`
`cl_a` does not go below 0 toward the side of the air (`cl_a = max(cl_a, 0)` in the form
above): the load with air does not change its sign.

- `(pi/2) alpha + 2 g z / U^2`: `kozlowska2020` eq. 3. `z` is the depth of the strip below the
  plane of the step, `U` its speed.
- `alpha_f`: the angle that the shape of the wet face adds, by the equivalence of Tulin and
  Burkart (`newman2018` eq. 181-182): the lift of the ventilated section is the moment
  coefficient about the leading edge of a wetted thin section whose slope at `xi` is the slope
  of the wet face at `x = xi^2` (`face_angle`).
- No source: the sum of `alpha_f` and `sigma_c`, and the `min` (a strip whose wet load is the
  smaller one stays wet, so the depth of the cavity is a result). Check: 38 measured points of
  ventilated struts (`docs/validation/ventilation.md`).
- The limit at 0: the reversed force is measured on sections of 12 %. It has one test on a
  thicker section only (`wetzel1957` fig. 22b, 17.5 %, 9 to 18 degrees): measured +0.04 to
  +0.12, the law gives -0.09 to +0.06, with the limit 0 to +0.06. Below 9 degrees there is no
  test: there it is a choice.

The two engines use the arrays of `StripFaces`. This module has no engine code.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Final, NamedTuple

import numpy as np
from numpy.typing import ArrayLike, NDArray

from hydrosandbox.definition.airfoil import Airfoil
from hydrosandbox.definition.craft import Craft
from hydrosandbox.definition.parts import Foil, flap_hinge
from hydrosandbox.solver.drag_tables import strip_runs
from hydrosandbox.solver.layout import Layout
from hydrosandbox.solver.lift_tables import StripFactors, StripLift, strip_potential, table_target
from hydrosandbox.solver.wave_table import G_MS2

FACE_POINTS: Final = 4000
"""The count of points of the integrals of `face_angle` (midpoint rule in the angle)."""

AIR_PASSES: Final = 3
"""The passes of the coupling in one march step with ventilated strips. A numerical choice: one
pass closes about half of the difference, and the correction goes on from step to step."""

THICK: Final = 0.12
"""The largest thickness over chord of the sections for which the reversed force of a
ventilated strut is measured (`breslin1959`, `waid1968`; module docstring)."""

THICK_ABOVE: Final = THICK + 1e-3
"""A section is thick when its thickness over chord is above this: `THICK` and a margin for the
error of the points of a 12 % section (choice)."""


def _moment_angle(slope: NDArray[np.float64], theta: NDArray[np.float64]) -> float:
    """The angle `alpha_f` of a wet face with the slope `slope` at `x = xi^2`,
    `xi = (1 - cos theta) / 2`: `C_m,LE = -(pi/2) (A0 + A1 - A2/2)` of thin-section theory
    (`katz1991` 5.3), as an angle: `A0 + A1 - A2/2` with no incidence."""
    def mean(k: int) -> float:
        return float(np.mean(slope * np.cos(k * theta)))

    return -mean(0) + 2.0 * mean(1) - mean(2)


def _angles() -> tuple[NDArray[np.float64], NDArray[np.float64]]:
    theta = (np.arange(FACE_POINTS) + 0.5) * math.pi / FACE_POINTS
    return theta, (0.5 * (1.0 - np.cos(theta))) ** 2


def face_angle(airfoil: Airfoil, side: str) -> float:
    """`alpha_f` (rad) of the wet face `side` (`"lower"`: air on the upper side; `"upper"`: air
    on the lower side). Below 0 for a convex face: the face pulls the section away from the
    air. 0 for a flat face on the chord line.

    The slope of the surface is the difference quotient over `x = u^2` with `u` uniform, so the
    round nose (slope as `1/sqrt(x)`) has enough points; the integral of such a slope is
    finite."""
    theta, x = _angles()
    edge = np.linspace(0.0, 1.0, 241) ** 2
    sign = 1.0 if side == "lower" else -1.0
    y = sign * airfoil.surface(edge, "lower" if side == "lower" else "upper")
    middle = 0.5 * (edge[1:] + edge[:-1])
    return _moment_angle(np.interp(x, middle, np.diff(y) / np.diff(edge)), theta)


def face_flap(hinge_x_over_c: float) -> float:
    """`d alpha_f / d delta` of a flap with its hinge at `hinge_x_over_c`: the wet face behind
    the hinge turns by `delta` (small angles). 1 for a hinge at the leading edge."""
    theta, x = _angles()
    return _moment_angle(np.where(x > hinge_x_over_c, -1.0, 0.0), theta)


@dataclass(frozen=True, eq=False)
class StripFaces:
    """The wet faces of the strips of a layout, (S,) each, read-only.

    - `lower_rad`, `upper_rad`: `face_angle` of the lower and of the upper face. A strip between
      two airfoils mixes the two linearly, as its section tables (`drag_tables.strip_runs`).
    - `flap`: `face_flap` of the flap of the strip, 0 with no flap.
    - `thick`: the section of the strip is thicker than `THICK` (`strip_thickness`).
    """

    lower_rad: NDArray[np.float64]
    upper_rad: NDArray[np.float64]
    flap: NDArray[np.float64]
    thick: NDArray[np.bool_]

    def __post_init__(self) -> None:
        for name, kind in (("lower_rad", np.float64), ("upper_rad", np.float64),
                           ("flap", np.float64), ("thick", np.bool_)):
            array = np.array(getattr(self, name), dtype=kind)
            array.setflags(write=False)
            object.__setattr__(self, name, array)


def strip_thickness(lay: Layout) -> NDArray[np.float64]:
    """The largest thickness over chord (S,) of the section of each strip. A strip between two
    airfoils mixes the two linearly."""
    x = np.linspace(0.0, 1.0, 101)
    out = np.zeros(len(lay.strip_part))
    known: dict[Airfoil, float] = {}
    for p in range(len(lay.part_names)):
        for s, run, mix in strip_runs(lay, p):
            for airfoil in (run.airfoil_from, run.airfoil_to):
                if airfoil not in known:
                    known[airfoil] = float(np.max(airfoil.thickness(x)))
            out[s] = (1.0 - mix) * known[run.airfoil_from] + mix * known[run.airfoil_to]
    return out


def strip_faces(craft: Craft, lay: Layout) -> StripFaces:
    """The wet faces of the strips of `lay`, from the airfoils of the shapes that the mesh
    read."""
    count = len(lay.strip_part)
    lower, upper, flap = np.zeros(count), np.zeros(count), np.zeros(count)
    hinges: list[float | None] = []
    parts = craft.lifting_parts()
    for part in parts:
        if isinstance(part, Foil):
            hinges += [flap_hinge(part, item) for item in part.flaps]
            hinges += [None] * len(part.panels)
    known: dict[Airfoil, tuple[float, float]] = {}

    def angles(airfoil: Airfoil) -> tuple[float, float]:
        if airfoil not in known:
            known[airfoil] = (face_angle(airfoil, "lower"), face_angle(airfoil, "upper"))
        return known[airfoil]

    for p in range(len(parts)):
        for s, run, mix in strip_runs(lay, p):
            a, b = angles(run.airfoil_from), angles(run.airfoil_to)
            lower[s], upper[s] = ((1.0 - mix) * a[k] + mix * b[k] for k in (0, 1))
            row = int(lay.strip_flap[s])
            hinge = hinges[row] if row >= 0 else None
            flap[s] = 0.0 if hinge is None else face_flap(hinge)
    return StripFaces(lower, upper, flap, strip_thickness(lay) > THICK_ABOVE)


def cavity_number(depth_m: ArrayLike, speed_ms: ArrayLike) -> NDArray[np.float64]:
    """`sigma_c = 2 g z / U^2` (S,) of an air cavity at the pressure of the atmosphere
    (`young2017` eq. 13), at the depth `depth_m` (below 0: 0) and the speed `speed_ms`. 0 at the
    speed 0 (such a strip has no load)."""
    z = np.maximum(np.asarray(depth_m, dtype=np.float64), 0.0)
    speed = np.asarray(speed_ms, dtype=np.float64)
    return np.divide(2.0 * G_MS2 * z, speed * speed, out=np.zeros_like(z),
                     where=speed > 0.0)


def ventilated_cl(
    cl_wet: ArrayLike, alpha_e: ArrayLike, flap_rad: ArrayLike, sigma: ArrayLike,
    air: ArrayLike, faces: StripFaces,
) -> tuple[NDArray[np.float64], NDArray[np.float64]]:
    """The lift coefficient (S,) of strips with the air state `air` (module docstring), and the
    margin (S,): the wet lift minus the lift of the full cavity, toward the side of the air. Above
    0 the strip is in the cavity.

    On a strip with `faces.thick` the lift of the full cavity is 0 or more toward the side of the
    air. The limit at 0 has one test only (`wetzel1957` fig. 22b, 17.5 %) and is a choice below
    9 degrees.

    - `cl_wet`: the wet lift coefficient at the effective incidence `alpha_e` (rad).
    - `flap_rad`: the flap angle of the strip. `sigma`: `cavity_number`.
    - `air`: from -1 to 1. The sign is the side with the air (above 0: the upper side), the size
      is the part of the change that is done: 0 gives `cl_wet` exactly.
    """
    wet = np.asarray(cl_wet, dtype=np.float64)
    amount = np.asarray(air, dtype=np.float64)
    side = np.where(amount < 0.0, -1.0, 1.0)
    face = np.where(amount < 0.0, faces.upper_rad, faces.lower_rad)
    alpha = np.asarray(alpha_e, dtype=np.float64) + faces.flap * np.asarray(flap_rad)
    cavity = 0.5 * math.pi * (side * alpha + face) + np.asarray(sigma, dtype=np.float64)
    cavity = np.where(faces.thick, np.maximum(cavity, 0.0), cavity)
    target = side * np.minimum(side * wet, cavity)
    return (np.where(amount == 0.0, wet, wet + np.abs(amount) * (target - wet)),
            side * wet - cavity)


@dataclass(frozen=True, eq=False)
class AirInput:
    """What a solve needs of the strips that do not have their wet lift: `air` (S,), the state of
    `ventilated_cl`, and the wet faces `faces`.

    `keep` (S,), above 0 to 1: on a strip with `air` 0 the lift is this part of the wet lift at the
    effective incidence (`sim.cavitation_loss`); it is not read on a strip with air. None: 1 on
    each strip."""

    air: NDArray[np.float64]
    faces: StripFaces
    keep: NDArray[np.float64] | None = None

    @property
    def free(self) -> NDArray[np.bool_]:
        """The strips that have their wet lift (S,)."""
        free = self.air == 0.0
        return free if self.keep is None else free & (self.keep == 1.0)


@dataclass(frozen=True, eq=False)
class WetLine:
    """The wet lift line of each strip (S,): the potential zero-lift angle `alpha_0p` and flap
    efficiency `tau_p` (`lift_tables.strip_potential`). With `lift` the factors of part A
    change the line (`read_factors`); with no section tables they are 1, 1 and 0
    (`unit_factors`)."""

    alpha_0p: NDArray[np.float64]
    tau_p: NDArray[np.float64]


def wet_line(lay: Layout, lift: StripLift | None) -> WetLine:
    """The `WetLine` of `lay`: of the lift record, or made here with no record."""
    if lift is not None:
        return WetLine(lift.alpha_0p, lift.tau_p)
    return WetLine(*strip_potential(lay))


def unit_factors(count: int) -> StripFactors:
    """The factors of a lattice with no lift correction: the slope is 2 pi and the zero-lift
    angle is that of the lattice."""
    one = np.ones(count)
    return StripFactors(f_s=one, f_d=one, incidence_rad=np.zeros(count),
                        clamped=np.zeros(count, dtype=np.bool_))


class AirPass(NamedTuple):
    """The result of `air_pass`, (S,) each: the correction `d_alpha` (rad), the difference
    `cl_t - cl_l` and the margin of `ventilated_cl`."""

    d_alpha: NDArray[np.float64]
    difference: NDArray[np.float64]
    margin: NDArray[np.float64]


def air_pass(
    line: WetLine, factors: StripFactors, cl_l: NDArray[np.float64],
    speed_ms: NDArray[np.float64], chord_m: NDArray[np.float64], flap_rad: NDArray[np.float64],
    incidence_rad: NDArray[np.float64], depth_m: NDArray[np.float64], given: AirInput,
    coupled: StripLift | None, delay: NDArray[np.float64] | None = None,
) -> AirPass:
    """One pass of the coupling with ventilated strips (`AirPass`), as
    `lift_tables.coupling_pass`, for each lift mode.

    The effective incidence is that of `lift_tables.effective_incidence`. The wet lift at it is
    the line of the strip (`a_v (alpha_e - alpha_0v + tau_v delta)`), or with `coupled` (the
    record of part B) the read of its tables, with the state `delay` of the stall delay.
    `ventilated_cl` gives the target. The method is that of part B (`kontogiannis2021` eq. 8 and
    9). A wet strip with no `coupled` goes back to a correction of exactly 0: then the lattice has
    its line already."""
    slope = 2.0 * math.pi * factors.f_s
    flapped = ~np.isnan(line.tau_p)
    tau_delta = np.where(flapped, factors.f_d * np.where(flapped, line.tau_p, 0.0) * flap_rad, 0.0)
    alpha_0v = line.alpha_0p - factors.incidence_rad
    alpha_e = cl_l / slope + alpha_0v - tau_delta - incidence_rad
    if coupled is None:
        wet = slope * (alpha_e - alpha_0v + tau_delta)
    else:
        wet = table_target(coupled, alpha_e, speed_ms, chord_m, flap_rad, factors, delay)
    target, margin = ventilated_cl(wet, alpha_e, flap_rad, cavity_number(depth_m, speed_ms),
                                   given.air, given.faces)
    if given.keep is not None:
        target = np.where(given.air == 0.0, given.keep * wet, target)
    difference = target - cl_l
    d_alpha = difference / slope
    if coupled is None:
        free = given.free
        d_alpha = np.where(free, -incidence_rad, d_alpha)
        difference = np.where(free, 0.0, difference)
    return AirPass(d_alpha, difference, margin)
