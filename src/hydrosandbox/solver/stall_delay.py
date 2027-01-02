"""The stall delay of a strip: the separation of the flow follows the incidence with a lag (host,
fp64; design `docs/superpowers/specs/2027-01-01-stall-delay-design.md`, section 8).

The equations are those of `dossantos2021a` (eq. 5 to 9, 12, 17, 27 and 30), with the constants of
its NACA 0012 at Mach 0.110 (Table A.3, Reynolds number 1.5 million). The steady separation comes
from the section curve of the strip, so a steady strip has the lift of its table (`hansen2004`
eq. 15 to 22). Times are in half chords travelled, `ds = 2 V dt / c`.

No source for the use of these constants on other sections, or in water. Own choices: the incidence
rises or falls by the size of the lagged incidence (the paper uses the sign of the pitch rate; a
foil in waves has no pitch), and the end of the stalled state (`END_BAND`). Left out, with no loss
in the trial of the design: the vortex lift (eq. 39) and the light-stall term (eq. 16)."""

from __future__ import annotations

import math
from collections.abc import Callable
from typing import NamedTuple

import numpy as np
from numpy.typing import NDArray

ANGLE_LAG = 4.0
"""`T_a` (half chords): the lag of the incidence (`dossantos2021a` Table A.3)."""

SEPARATION_LAG = 3.0
"""`T_f0` (half chords): the lag of the separation."""

RATE_LIMIT = 0.010
"""`r0`: the reduced pitch rate `|rate| c / (2 V)` that gives all of `RAISE_RAD`."""

RAISE_RAD = math.radians(3.7)
"""`alpha_ds0 - alpha_ss`: the largest rise of the stall angle."""

RETURN_RAD = (math.radians(2.0), math.radians(1.5))
"""`delta alpha_0`, `delta alpha_1`: how far below the steady angle the flow attaches again."""

RATE_SUPPRESSION = 3.0
"""`gamma_SS` of eq. 8."""

END_BAND = 0.02
"""The stalled state ends when the two targets of the separation differ by less (own choice)."""

STILL_RATE = 0.1 * RATE_LIMIT
"""Below this change of the lagged incidence (rad in a half chord) the two offsets go to 0 in
proportion, so a strip at a constant incidence has the lift of its table, also in a steady turn
with a constant pitch rate (own choice; the trim and the march must agree). No source. Cost if
wrong: a very slow rise or fall has less delay than it should."""

LINE_END_RAD = math.radians(30.0)
"""The attached lift line stops here (own choice): a strip that goes to a large incidence in one
step, as in a crash landing, has no attached lift of `a x` at 60 deg. The pitching tests of the
design go to 25 deg."""

SMALL_RAD = math.radians(1.0)
"""Nearer to zero lift than this, the flow is attached: `cl / (a x)` has no meaning there."""

INCIDENCE, SEPARATION, SLOW_RATE, RATE, STALLED, STARTED = range(6)
"""The columns of the state (S, 6): the lagged incidence from zero lift `x'` (rad), the separation
`f` (1 attached, 0 separated), `R'`, `R_t`, 1 after stall, 1 after the first step."""


class SectionCells(NamedTuple):
    """The steady separation of N section curves of A incidence nodes: `separation` (N, A);
    `gain` (N, A), the attached less the separated lift, `a x - cl_s`, with `x` not past
    `LINE_END_RAD` in the attached lift; `zero_rad` (N,)."""

    separation: NDArray[np.float64]
    gain: NDArray[np.float64]
    zero_rad: NDArray[np.float64]


class SectionRead(NamedTuple):
    """What `advance` reads of the section of each strip: the zero-lift angle (S,), the steady stall
    angle from zero lift on the lower and on the upper side (S, 2), and the steady separation at
    an incidence (S,)."""

    zero_rad: NDArray[np.float64]
    stall_rad: NDArray[np.float64]
    separation: Callable[[NDArray[np.float64]], NDArray[np.float64]]


def section_cells(
    cl: NDArray[np.float64], alpha_rad: NDArray[np.float64], slope: NDArray[np.float64],
    limits_rad: NDArray[np.float64],
) -> SectionCells:
    """The cells of the curves `cl` (N, A) at the incidences `alpha_rad` (A,), with the attached
    slope `slope` (N,) per rad and the stall incidences `limits_rad` (N, 2).

    `f = (2 sqrt(cl / (a x)) - 1)^2` (`hansen2004` eq. 15), 0 where the lift is below a quarter of
    the attached lift. The separated lift is `(cl - a x f) / (1 - f)`, and `cl / 2` for `f = 1`
    (eq. 18 and 19). The zero-lift angle is the one between the two stall angles."""
    count = len(cl)
    zero = np.zeros(count)
    for n in range(count):
        inside = np.flatnonzero((alpha_rad >= limits_rad[n, 0]) & (alpha_rad <= limits_rad[n, 1]))
        up = inside[:-1][(cl[n, inside[:-1]] < 0.0) & (cl[n, inside[1:]] >= 0.0)]
        if up.size:
            i = int(up[np.argmin(np.abs(alpha_rad[up]))])
            zero[n] = alpha_rad[i] - cl[n, i] * (alpha_rad[i + 1] - alpha_rad[i]) / (
                cl[n, i + 1] - cl[n, i])
        else:
            zero[n] = alpha_rad[inside[np.argmin(np.abs(cl[n, inside]))]]
    x = alpha_rad - zero[:, None]
    attached = slope[:, None] * x
    near = np.abs(x) < SMALL_RAD
    ratio = np.where(near, 1.0, np.clip(cl / np.where(near, 1.0, attached), 0.0, 1.0))
    f = np.maximum(2.0 * np.sqrt(ratio) - 1.0, 0.0) ** 2
    full = f > 0.99
    separated = np.where(full, 0.5 * cl, (cl - attached * f) / np.where(full, 1.0, 1.0 - f))
    line = slope[:, None] * np.clip(x, -LINE_END_RAD, LINE_END_RAD)
    return SectionCells(f, line - separated, zero)


def start(strips: int) -> NDArray[np.float64]:
    """The state (S, 6) before the first step."""
    return np.zeros((strips, 6))


def advance(
    state: NDArray[np.float64], alpha_rad: NDArray[np.float64], read: SectionRead,
    rate: NDArray[np.float64], ds: NDArray[np.float64],
) -> NDArray[np.float64]:
    """The state after one step, a new array. `alpha_rad` (S,): the incidence of each strip in this
    step. `rate` (S,): its reduced pitch rate `rate c / (2 V)`. `ds` (S,): the half chords of the
    step. At the first step the strip is steady."""
    new = np.array(state)
    x = alpha_rad - read.zero_rad
    old = state[:, INCIDENCE]
    lagged = x + (old - x) * np.exp(-ds / ANGLE_LAG)
    share = np.abs(rate) / RATE_LIMIT
    capped = np.minimum(share, 1.0)
    slow = capped + (state[:, SLOW_RATE] - capped) * np.exp(-ds / (3.0 * ANGLE_LAG))
    quick = capped + (state[:, RATE] - capped) * np.exp(
        -ds * (4.0 - RATE_SUPPRESSION * slow**2) / ANGLE_LAG)
    side = np.where(lagged < 0.0, -1.0, 1.0)
    size = np.abs(lagged)
    moved = ds > 0.0
    speed = np.where(moved, (size - np.abs(old)) / np.where(moved, ds, 1.0), 0.0)
    move = np.clip(speed / STILL_RATE, -1.0, 1.0)  # 1 rises, -1 falls, 0 constant
    rises = move >= 0.0
    stall = np.where(lagged < 0.0, read.stall_rad[:, 0], read.stall_rad[:, 1])
    past = size >= stall + RAISE_RAD * np.where(share >= 1.0, 1.0, quick)
    stalled = ((state[:, STALLED] != 0.0) & (lagged * old >= 0.0)) | past
    back = np.where(stalled, RETURN_RAD[0] + RETURN_RAD[1] * share, 0.0)

    def at(angle: NDArray[np.float64]) -> NDArray[np.float64]:
        return read.separation(read.zero_rad + side * angle)

    target = at(np.maximum(size - RAISE_RAD * quick * np.maximum(move, 0.0)
                           + back * np.maximum(-move, 0.0), 0.0))
    lag = SEPARATION_LAG * np.where(
        rises | ~stalled, 1.0, 1.0 + np.maximum(slow, 1e-4) ** -0.25 - capped**0.25)
    separation = target + (state[:, SEPARATION] - target) * np.exp(-ds / lag)
    stalled &= rises | past | (np.abs(at(size + back) - at(size)) >= END_BAND)
    first = state[:, STARTED] == 0.0
    new[:, INCIDENCE] = np.where(first, x, lagged)
    new[:, SEPARATION] = np.where(first, read.separation(alpha_rad), separation)
    new[:, SLOW_RATE] = np.where(first, 0.0, slow)
    new[:, RATE] = np.where(first, 0.0, quick)
    new[:, STALLED] = np.where(first, 0.0, stalled)
    new[:, STARTED] = 1.0
    return new


def lift_change(
    state: NDArray[np.float64], separation: NDArray[np.float64], gain: NDArray[np.float64],
) -> NDArray[np.float64]:
    """What the delay adds to the lift of the table (S,): `(f - f_steady)(a x - cl_s)`, with the
    steady `separation` and the `gain` of `SectionCells` at the incidence of the strip."""
    return (state[:, SEPARATION] - separation) * gain


def drag_change(
    state: NDArray[np.float64], separation: NDArray[np.float64], cd: NDArray[np.float64],
    cd_zero: NDArray[np.float64],
) -> NDArray[np.float64]:
    """What the delay adds to the drag of the table (S,): `hansen2004` eq. 26, with `cd` the drag of
    the table and `cd_zero` that at zero lift. The induced term of eq. 24 is in the lattice."""
    def part(f: NDArray[np.float64]) -> NDArray[np.float64]:
        return (0.5 * (1.0 - np.sqrt(f))) ** 2
    return (cd - cd_zero) * (part(state[:, SEPARATION]) - part(separation))
