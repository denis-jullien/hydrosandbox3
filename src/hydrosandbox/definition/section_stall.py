"""The highest lift of a section from its shape, and the correction of a lift table that stalls
too high (design `docs/superpowers/specs/2027-01-02-section-stall-correction-design.md`).

**Highest lift** (`highest_lift`): `roskam2004`, Part VI, section 8.1.1.5, eq. 8.3, a method of
the USAF DATCOM:

    cl_max = base(dy, x_t) + step(camber, x_c, dy) + step(x_t, dy) + step(Re, dy)

with `dy` the nose step (`nose_step`), `x_t` the place of the largest thickness and `x_c` the
place of the largest camber. The charts are Fig. 8.4 to 8.7, read by eye: the error of a read is
about 0.01 to 0.02. The steps for roughness (Fig. 8.8) and Mach number (Fig. 8.9) are left out:
the section is smooth and the flow is slow. Each chart is held at its ends:

- `dy` past the ends of a curve (about 1 to 5.3);
- a camber place before 15 % or past 50 % chord, a camber above the last curve;
- a Reynolds number below 3 million or above 25 million. The correction does not read it below 9
  million (next paragraph).

**Correction** (`corrected_sweeps`): the curve of the table is brought down about its zero-lift
angle `a0` by the factor `m = cl_max of the table / cl_max of eq. 8.3`, `m >= 1`, in two equal parts
`t = m^TURN_SHARE` and `b = m / t`:

    shifted(a0 + x) = cl(a0 + t x) / t
    cl_new(a0 + x)  = shifted * (1 - (1 - 1 / b) * shifted / top of shifted)

The first part brings the stall to an angle from zero lift that is `t` times smaller. The second
part bends the curve over: the loss grows with the lift, to `1 - 1 / b` at the top. So the slope at
zero lift stays, and the highest lift at 9 million or more is that of eq. 8.3. **Below a Reynolds
number of 9 million `m` is that of 9 million** (`HOLD_RE`, design
`docs/superpowers/specs/2027-01-02-highest-lift-low-re-design.md`): the tool is too high by nearly
the same factor at each Reynolds number from 0.7 to 9 million (`loftin1949`, 11 sections).

No paper has the factor below 9 million, the two parts or the form of the bend. They are our own
rules, from the comparison with measured lift curves (the same design, section 10;
`docs/validation/highest_lift.md`). The first part alone is the same as to scale the angle of the
separation curve `f(x)` of `cl = a x ((1 + sqrt f) / 2)^2` (`boutet2020` eq. 2.32): the slope and
the function of `f` cancel. `hosangadi2015` eq. 11 scales the angle of a separation curve in this
way, from the start of separation and for swept wings. To start at zero lift is a choice (first
design, ruling 5). The drag gets the shift of the first part.

**Past stall** (`past_stall`, design
`docs/superpowers/specs/2027-01-02-past-stall-tables-design.md`): the lift and the drag of a table
on an incidence axis that goes past 160 deg, with the fits of `leishman2006` eq. 7.109 and 7.113
and the flap of `ramsay1996`.
"""

from __future__ import annotations

import math
from collections.abc import Mapping
from dataclasses import dataclass, replace
from types import MappingProxyType
from typing import Final

import numpy as np
from numpy.typing import NDArray

from hydrosandbox.definition.airfoil import Airfoil

STALL_RULE_VERSION: Final = 5
"""The version of the rules of this module, a number raised by hand when a change can change a
corrected table. It is in the viscous id of a solve that reads corrected tables."""

HOLD_RE: Final = 9.0e6
"""Below this Reynolds number the scale `m` of the correction is that of this Reynolds number: the
base of the charts (`BASE`)."""

TURN_SHARE: Final = 0.5
"""The part of the correction that goes into the angle, as a power of the scale `m`; the rest bends
the curve over. Our own choice, from measured lift curves: 1 gives the stall of cambered sections
too early and too much lift before it, 0 gives the stall too late."""

CORRECTED_TOOL: Final = "scripts/make_tables.py"
"""The start of the tool text of a table that is corrected: a table of our maker. A table from a
test, or from another tool, is read as it is."""

NOSE_FROM, NOSE_TO = 0.0015, 0.06
"""The two places (x/c) of the nose step: 0.15 % and 6 % chord (`roskam2004` Fig. 8.3)."""

Curve = tuple[tuple[float, float], ...]

_NOSE: Curve = ((1.0, 0.80), (1.1, 0.815), (1.25, 0.86), (1.5, 0.985), (2.0, 1.20))
BASE: Final[Mapping[float, Curve]] = MappingProxyType({
    30.0: (*_NOSE, (2.25, 1.315), (2.5, 1.43), (2.75, 1.53), (3.0, 1.57), (3.25, 1.582),
           (3.5, 1.58), (4.0, 1.54), (4.25, 1.505), (4.5, 1.465), (5.15, 1.41)),
    35.0: (*_NOSE, (2.25, 1.315), (2.5, 1.42), (2.75, 1.48), (3.0, 1.505), (3.4, 1.52),
           (4.0, 1.485), (4.25, 1.45), (4.5, 1.41), (4.85, 1.365)),
    40.0: (*_NOSE, (2.3, 1.33), (2.5, 1.39), (2.75, 1.425), (3.0, 1.445), (3.4, 1.455),
           (4.0, 1.425), (4.25, 1.39), (4.5, 1.345)),
    45.0: (*_NOSE, (2.2, 1.275), (2.5, 1.335), (2.75, 1.348), (3.2, 1.35), (4.0, 1.335)),
})
"""Fig. 8.4: the base value against `dy`, by the place of the largest thickness (% chord). Re 9
million."""

_CAMBER_15_4: Curve = (
    (1.75, 0.30), (2.0, 0.395), (2.25, 0.365), (2.5, 0.305), (2.75, 0.225), (3.0, 0.16),
    (3.25, 0.12), (3.5, 0.105), (4.5, 0.095), (5.0, 0.05), (5.25, 0.02))
CAMBER: Final[Mapping[float, Mapping[float, Curve]]] = MappingProxyType({
    15.0: MappingProxyType({
        2.0: ((0.35, 0.0), (1.0, 0.12), (1.5, 0.225), (1.75, 0.30), (2.0, 0.325), (2.25, 0.295),
              (2.5, 0.235), (2.75, 0.17), (3.0, 0.12), (3.3, 0.075), (4.0, 0.07), (4.6, 0.055),
              (5.0, 0.035), (5.25, 0.01)),
        4.0: _CAMBER_15_4,
    }),
    30.0: MappingProxyType({
        2.0: ((1.6, 0.10), (2.0, 0.23), (2.35, 0.26), (2.75, 0.21), (3.0, 0.165), (3.5, 0.075),
              (3.8, 0.06), (4.5, 0.06), (5.0, 0.01), (5.25, -0.04)),
        4.0: ((1.6, 0.30), (2.1, 0.41), (2.5, 0.34), (2.75, 0.26), (3.0, 0.19), (3.5, 0.085),
              (3.8, 0.06), (4.5, 0.07), (5.0, 0.015), (5.25, -0.03)),
        6.0: ((1.6, 0.65), (2.0, 0.57), (2.5, 0.38), (3.0, 0.22), (3.5, 0.09), (3.8, 0.065),
              (4.5, 0.085), (5.0, 0.02), (5.25, -0.02)),
    }),
    40.0: MappingProxyType({
        2.0: ((1.6, 0.08), (2.0, 0.19), (2.35, 0.235), (2.75, 0.195), (3.0, 0.145), (3.5, 0.07),
              (4.5, 0.06), (5.0, 0.025), (5.25, 0.0)),
        4.0: ((1.6, 0.30), (2.2, 0.38), (2.5, 0.345), (3.0, 0.20), (3.5, 0.10), (3.8, 0.08),
              (4.5, 0.09), (5.0, 0.045), (5.25, 0.01)),
        6.0: ((1.6, 0.52), (2.0, 0.50), (2.5, 0.405), (3.0, 0.25), (3.5, 0.125), (3.8, 0.10),
              (4.5, 0.125), (5.0, 0.085), (5.25, 0.035)),
    }),
    50.0: MappingProxyType({
        2.0: ((1.6, 0.05), (2.0, 0.10), (2.7, 0.155), (3.25, 0.125), (3.8, 0.06), (4.5, 0.105),
              (5.25, 0.055)),
        4.0: ((1.6, 0.20), (2.35, 0.30), (3.0, 0.225), (3.8, 0.13), (4.5, 0.175), (5.25, 0.10)),
        6.0: ((1.6, 0.37), (2.35, 0.465), (2.75, 0.38), (3.0, 0.30), (3.8, 0.195), (4.5, 0.24),
              (5.25, 0.17)),
    }),
})
"""Fig. 8.5: the camber step against `dy`, by the place (% chord) and the size (% chord) of the
largest camber. Below the first size the step goes linearly to 0 at no camber. In Fig. 8.5a the
upper curve is that of 4 and 5 %."""

_THICKNESS: Curve = ((0.25, 0.16), (1.0, 0.19), (1.7, 0.20), (2.0, 0.17), (2.5, 0.10))
THICKNESS_PLACE: Final[Mapping[float, Curve]] = MappingProxyType({
    30.0: ((0.0, 0.0),),
    35.0: (*_THICKNESS, (3.0, 0.045), (3.5, -0.005), (4.0, -0.03), (4.5, -0.04)),
    40.0: (*_THICKNESS, (3.1, 0.03), (3.5, 0.02), (4.0, 0.04), (4.5, 0.02)),
    45.0: (*_THICKNESS, (2.7, 0.075), (3.0, 0.075), (3.5, 0.10), (4.0, 0.115), (4.5, 0.10)),
})
"""Fig. 8.6: the step for the place of the largest thickness (% chord) against `dy`. The chart
is for a section with its largest camber at 50 % chord (`THICKNESS_FROM_CAMBER_AT`). It has no
curve at 30 %: the step is 0 there, a choice."""

THICKNESS_FROM_CAMBER_AT: Final = 45.0
"""The step of Fig. 8.6 is used from this camber place (% chord), halfway between the curves for
40 and 50 % of Fig. 8.5. A choice."""

REYNOLDS: Final[Mapping[float, Curve]] = MappingProxyType({
    3e6: ((1.05, -0.10), (1.7, -0.145), (2.2, -0.115), (2.6, -0.095), (3.0, -0.12), (3.5, -0.20),
          (4.0, -0.245), (4.6, -0.26)),
    6e6: ((1.05, -0.03), (1.7, -0.085), (2.25, -0.055), (2.7, -0.025), (3.25, -0.055),
          (4.0, -0.11), (4.6, -0.13)),
    9e6: ((0.0, 0.0),),
    25e6: ((1.05, 0.13), (1.25, 0.14), (1.75, 0.10), (2.25, 0.015), (2.45, 0.005), (2.75, 0.055),
           (3.0, 0.11), (3.25, 0.15), (3.5, 0.175), (3.9, 0.19)),
})
"""Fig. 8.7: the Reynolds step against `dy`. Between two curves: linear in `log10` of the
Reynolds number (a choice). Below 3 million the curve of 3 million is held: to carry the slope on
gives 0.71 for the NACA 0020 at Re 0.29 million, where the test gives 1.05."""

NO_CAMBER_PCT: Final = 0.05
"""A camber below this (% chord) is no camber: the place of the largest camber has no meaning."""

FIT_DEG: Final = 3.0
"""The half window (deg) of the line that gives the zero-lift angle of a sweep with no zero."""


def corrected(tool: str) -> bool:
    """True when a table with the tool text `tool` is corrected (`CORRECTED_TOOL`)."""
    return tool.startswith(CORRECTED_TOOL)


@dataclass(frozen=True)
class StallShape:
    """What eq. 8.3 reads of a section, all in % chord.

    - `nose_step_pct`: `dy`. `thickness_at_pct`: the place of the largest thickness.
    - `camber_pct`: the largest camber, positive toward the upper side. `camber_at_pct`: its place.
    """

    nose_step_pct: float
    thickness_at_pct: float
    camber_pct: float
    camber_at_pct: float

    def turned_over(self) -> StallShape:
        """The section with its lower side up: what the negative lift sees."""
        return replace(self, camber_pct=-self.camber_pct)


def nose_step(airfoil: Airfoil) -> float:
    """`dy` (% chord): the ordinate of the thickness form at 6 % chord less that at 0.15 %. It is
    half of the full thickness, with no camber: Table 8.2 gives one value to sections that differ
    only in camber (63-009 and 63-209)."""
    near, far = airfoil.thickness([NOSE_FROM, NOSE_TO])
    return float(50.0 * (far - near))


def stall_shape(airfoil: Airfoil) -> StallShape:
    """The values of `airfoil` that eq. 8.3 reads."""
    x = np.linspace(0.0, 1.0, 2001) ** 2
    thickness, camber = airfoil.thickness(x), airfoil.camber(x)
    at = int(np.argmax(np.abs(camber)))
    return StallShape(
        nose_step_pct=nose_step(airfoil),
        thickness_at_pct=float(100.0 * x[int(np.argmax(thickness))]),
        camber_pct=float(100.0 * camber[at]),
        camber_at_pct=float(100.0 * x[at]),
    )


def _read(curve: Curve, dy: float) -> float:
    x, y = zip(*curve, strict=True)
    return float(np.interp(dy, x, y))


def _between(at: float, curves: Mapping[float, float]) -> float:
    keys = sorted(curves)
    return float(np.interp(at, keys, [curves[k] for k in keys]))


def highest_lift(shape: StallShape, re: float) -> float:
    """The highest lift coefficient of a smooth section at the Reynolds number `re`, toward its
    upper side (eq. 8.3). A camber toward the lower side gives no camber step: the charts have
    none, so this is a choice."""
    dy = shape.nose_step_pct
    value = _between(shape.thickness_at_pct, {k: _read(c, dy) for k, c in BASE.items()})
    if shape.camber_pct > NO_CAMBER_PCT:
        value += _between(shape.camber_at_pct, {
            place: _between(shape.camber_pct, {0.0: 0.0} | {k: _read(c, dy)
                                                          for k, c in sizes.items()})
            for place, sizes in CAMBER.items()})
        if shape.camber_at_pct >= THICKNESS_FROM_CAMBER_AT:
            value += _between(shape.thickness_at_pct,
                              {k: _read(c, dy) for k, c in THICKNESS_PLACE.items()})
    return value + _between(math.log10(re),
                            {math.log10(k): _read(c, dy) for k, c in REYNOLDS.items()})


def _zero_lift(alpha: NDArray[np.float64], cl: NDArray[np.float64]) -> float:
    """The zero-lift angle of one sweep: the zero nearest to incidence 0, or, in a sweep with no
    zero (a large flap angle), the zero of the line through the points within `FIT_DEG`."""
    i = np.flatnonzero((cl[:-1] <= 0.0) & (cl[1:] > 0.0))
    if i.size:
        zeros = alpha[i] - cl[i] * (alpha[i + 1] - alpha[i]) / (cl[i + 1] - cl[i])
        return float(zeros[int(np.argmin(np.abs(zeros)))])
    near = np.abs(alpha) <= math.radians(FIT_DEG) + 1e-9
    slope, offset = np.polyfit(alpha[near], cl[near], 1)
    return float(-offset / slope)


def corrected_sweeps(
    cl: NDArray[np.float64], cd: NDArray[np.float64], alpha_rad: NDArray[np.float64],
    re: NDArray[np.float64], flap_rad: NDArray[np.float64], shape: StallShape,
    ends: NDArray[np.float64],
) -> tuple[NDArray[np.float64], NDArray[np.float64]]:
    """The lift `cl` and the drag `cd` `(F, R, A)` of a table with its highest and its lowest lift
    brought to eq. 8.3 (module docstring). Each side has its own scale `m` for each Reynolds node:
    the upper side from `shape`, the lower side from `shape.turned_over()`. The scale comes from
    `ends (R + 1, 2)`: the highest and the lowest lift of the tool at flap 0, for each Reynolds node
    and then for `HOLD_RE`, from a sweep that goes past the stall on the two sides (the sweep of the
    table can end before it). Below `HOLD_RE` the last row gives the scale. It holds for each flap
    angle: no source (design, ruling 6). A side that is not above eq. 8.3 stays as it is. Past the
    end of the sweep the values of the end are held. The top of a side whose sweep ends before its
    stall is that of `ends`.

    The drag gets the shift of the lift, `cd_new(a0 + x) = cd(a0 + t x)`: the flow separates at a
    smaller incidence and its drag comes with it (no source; the past-stall design, section 2)."""
    lift, drag = np.array(cl, dtype=np.float64), np.array(cd, dtype=np.float64)
    for r, reynolds in enumerate(re):
        high, low = ends[-1] if reynolds < HOLD_RE else ends[r]
        at_re = max(float(reynolds), HOLD_RE)
        up = max(1.0, high / highest_lift(shape, at_re))
        down = max(1.0, -low / highest_lift(shape.turned_over(), at_re))
        for f in range(flap_rad.size):
            sweep = cl[f, r]
            zero = _zero_lift(alpha_rad, sweep)
            x = alpha_rad - zero
            for sign, scale, end, tool_top in ((1.0, up, -1, ends[r, 0]),
                                               (-1.0, down, 0, -ends[r, 1])):
                side = sign * x > 0.0
                if scale > 1.0 and side.any():
                    turn = scale**TURN_SHARE
                    bend = scale / turn
                    at = zero + turn * x[side]
                    shifted = np.interp(at, alpha_rad, sweep) / turn
                    top = (sign * sweep[side]).max()
                    if sign * sweep[end] >= top:  # no stall in the sweep
                        top = max(top, tool_top)
                    top /= turn
                    part = np.clip(sign * shifted / top, 0.0, 1.0) if top > 0.0 else 0.0
                    lift[f, r, side] = shifted * (1.0 - (1.0 - 1.0 / bend) * part)
                    drag[f, r, side] = np.interp(at, alpha_rad, cd[f, r])
    return lift, drag


PAST_STALL_END_DEG: Final = 160.0
"""The last incidence of the fits of `leishman2006` (eq. 7.109). Past it the value of the end is
held: the reverse flow has no rule here."""

SEPARATED_AT: Final = 1.4
"""The flow is fully separated at this times the incidence of the highest lift, the two from zero
lift. Our own fit to measured sections, no published rule: 1.40, 1.36, 1.43 and 1.46 on the NACA
0009, 0015, 4412 and 4418 (design, section 3)."""

LINE_LEAST_DEG: Final = 5.0
"""The line from stall to full separation is at least this long (a choice, no source: for a side
that stalls near zero lift)."""

FLAP_LIFT: Final = (5.1, 38.8)
"""`K` and the phase (deg) of `flap_lift`. Our own fit to the sealed flap of `ramsay1996` (S809,
flap of 36 % chord): one section. `K` is from the flap angles to 20 deg (incidence 24 and 27 deg),
the phase from the flap at -45 deg (incidence 24 to 120 deg). At -45 deg this `K` is too large: 3.2
fits there."""


def chord_turn(flap_rad: float, flap_chord: float) -> float:
    """The angle (rad) by which a flap turns the line from the nose to the trailing edge, positive
    for a flap toward the lower side. `flap_chord` is its part of the chord."""
    return math.atan2(flap_chord * math.sin(flap_rad),
                      1.0 - flap_chord + flap_chord * math.cos(flap_rad))


def separated_lift(alpha: NDArray[np.float64]) -> NDArray[np.float64]:
    """The lift coefficient of a section with separated flow at the incidence `alpha` (rad) of its
    chord: `leishman2006` eq. 7.109 with the mean `A` of its two sections."""
    return 1.175 * np.sin(2.0 * alpha)


def separated_drag(alpha: NDArray[np.float64]) -> NDArray[np.float64]:
    """The drag coefficient of the same flow: `leishman2006` eq. 7.113."""
    return 1.135 - 1.05 * np.cos(2.0 * alpha)


def flap_lift(alpha: NDArray[np.float64], turn: float) -> NDArray[np.float64]:
    """The lift that a flap adds in separated flow: `K sin(turn) cos 2(alpha - phase)`, with
    `turn` from `chord_turn` (`FLAP_LIFT`). The change of a fit of the form `sin 2 alpha` has this
    form, with a free size and phase. The use of `turn` for another flap chord is a choice."""
    size, phase = FLAP_LIFT
    return size * math.sin(turn) * np.cos(2.0 * (alpha - math.radians(phase)))


def past_stall(
    cl: NDArray[np.float64], cd: NDArray[np.float64], alpha_rad: NDArray[np.float64],
    flap_rad: NDArray[np.float64], flap_chord: float,
) -> tuple[NDArray[np.float64], NDArray[np.float64], NDArray[np.float64]]:
    """`(axis, cl, cd)`: the sweeps `(F, R, A)` of a table on an incidence axis (rad) that goes
    past `PAST_STALL_END_DEG` on the two sides, with the step and the nodes of `alpha_rad`
    (uniform). `flap_rad` `(F,)` is the flap axis and `flap_chord` the part of the chord behind
    the hinge (0 for a section with no flap).

    Each side of zero lift: the table up to its highest lift; then a straight line in lift and in
    drag to full separation (`SEPARATED_AT`, `LINE_LEAST_DEG`); then the separated flow, read by
    the incidence of the chord: `separated_lift` plus `flap_lift`, and `separated_drag` at the
    chord line that the flap has turned (`chord_turn`). The values of the table past its highest
    lift are not read."""
    step = float(alpha_rad[1] - alpha_rad[0])
    last = math.radians(PAST_STALL_END_DEG)
    below = max(0, math.ceil((alpha_rad[0] + last) / step))
    above = max(0, math.ceil((last - alpha_rad[-1]) / step))
    axis = alpha_rad[0] + step * np.arange(-below, alpha_rad.size + above)
    lift, drag = (np.zeros((*cl.shape[:2], axis.size)) for _ in range(2))
    for f, flap in enumerate(flap_rad):
        turn = chord_turn(float(flap), flap_chord)
        for r in range(cl.shape[1]):
            zero = _zero_lift(alpha_rad, cl[f, r])
            own = alpha_rad - zero
            lift[f, r] = np.interp(axis, alpha_rad, cl[f, r])
            drag[f, r] = np.interp(axis, alpha_rad, cd[f, r])
            for sign in (1.0, -1.0):  # the lower side is the section turned over
                rows = np.flatnonzero(sign * own > 0.0)
                stall, top, start = 0.0, 0.0, float(np.interp(zero, alpha_rad, cd[f, r]))
                if rows.size:
                    at = int(rows[np.argmax(sign * cl[f, r, rows])])
                    stall, top, start = sign * own[at], cl[f, r, at], cd[f, r, at]
                end = max(SEPARATED_AT * stall, stall + math.radians(LINE_LEAST_DEG))
                x = sign * (axis - zero)
                past = x > stall
                w = np.clip((x[past] - stall) / (end - stall), 0.0, 1.0)
                chord = np.minimum(np.maximum(sign * axis[past], end + sign * zero), last)
                far = separated_lift(chord) + flap_lift(chord, sign * turn)
                lift[f, r, past] = (1.0 - w) * top + w * sign * far
                drag[f, r, past] = (1.0 - w) * start + w * separated_drag(chord + sign * turn)
    return axis, lift, drag
