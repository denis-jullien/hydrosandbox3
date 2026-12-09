"""The tails of NACA Report 688 (`silverstein1940`) for check 3 of the flap hinge load: the crafts,
the measured hinge-moment points and the captive solve that gives the two computed values.

The source (read in the page images of the corpus entry, 2026-12-06):

- `C_he = H_e / (q c_e^2 b_e)`: `H_e` the elevator hinge moment, `c_e^2` the mean of the
  squares of the elevator chord, `b_e` the elevator span (list of symbols). `delta_e` is positive
  down. The curves have a negative slope and `C_he` is below 0 at incidence 10 deg and elevator
  0 deg, so the sign is that of `FlapLoad`: positive in the direction of a positive flap angle.
- Table I: span `b`, tail area `S_t`, elevator area `S_e`, mean chords, the balance, the test
  speed `V` and the Reynolds number `R`. `R` is on the mean chord of the tail:
  `V c_t / R` is 1.46e-5 m2/s for each tail.
- Table II: the section ordinates (thickness in percent of the chord at 12 stations).

The tails that the craft can describe have no balance. Tail 2 (offset-hinge balance, Table I
`S_b/S_e` 0.25; also end plates) and tail 8 (horn balance, `S_b/S_e` 0.14) are left out.

Each tail is a rectangular foil (a stated approximation of its plan form, `Tail.plan_form`):
span `b`, chord `S_t / b`, a flap on the whole span with the chord ratio `S_e / S_t`. So the
areas of the tail and of the elevator are those of Table I. The cut-out at the root of the
elevator (for the rudder) and the gap between the stabilizer and the elevator are not in the
craft. The section: a smooth fit of the Table II ordinates (`thickness_fit`).

The air: the test speed of Table I, the kinematic viscosity that gives the Reynolds number of
Table I on the chord of the craft, and the density 1.225 kg/m3 (the report does not give it;
`C_he` does not depend on it).

The solve: the steady captive solve of the reference engine (`simulator.captive_solve`) with the
section tables of `data/flap_hinge/tail<N>` (tripped setting) and their lift tables (the lift
factors of the default `lift="factors"`, as in the simulator; since 2026-12-08), at the
incidence and the flap angle of each point. The tunnel holds the tail at a fixed incidence; a
flight step cannot. The two values are `flap_section_moments` (the section value of
`FlapLoad.section_nm`) and `Loads.flap_moment_nm` (the lattice value of `FlapLoad.lattice_nm`).
Each is made a coefficient with the elevator of the craft: `C_he = M / (q c_e^2 b)`, `c_e` the
flap chord, `b` the span.
"""

from __future__ import annotations

import functools
import math
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

import numpy as np
from numpy.typing import NDArray

import hydrosandbox as hs
from hydrosandbox.mesh.solve import TIP_INSET
from hydrosandbox.sim.simulator import captive_solve, largest_span_m
from hydrosandbox.solver.drag_tables import StripTables, strip_tables
from hydrosandbox.solver.hinge import FlapTables, flap_section_moments, flap_tables
from hydrosandbox.solver.layout import Layout, layout
from hydrosandbox.solver.lift_tables import StripLift, strip_lift

DATA = Path(__file__).parent / "data" / "flap_hinge"
INCH_M = 0.0254
FOOT_M = 0.3048
DENSITY_KGM3 = 1.225
"""Air. The report does not give the density; `C_he` does not depend on it."""
FLAP_LIMIT_DEG = 24.0
"""The travel of the flap: the largest elevator angle of the points that this check reads."""
CHORDWISE = 16
"""Rings along the chord (check 4 of the plan: the lattice flap slope is 1.12 of the 2-D value
at 4 rings, 1.02 at 16, 1.00 at 32)."""
SPANWISE = 24
SLOPE_DEG = (-8.0, -6.0, -4.0, -2.0, 0.0, 2.0, 4.0, 6.0, 8.0)
"""The elevator angles of the slope: a straight line by least squares (the main number)."""
CURVE_DEG = (-24.0, -20.0, -16.0, -12.0, *SLOPE_DEG, 12.0, 16.0, 20.0, 24.0)
"""The elevator angles of the whole curve."""
BODY = hs.Body(mass_kg=1.0, cg_m=(0.0, 0.0, 0.0),
               inertia_cg_kgm2=((1.0, 0.0, 0.0), (0.0, 1.0, 0.0), (0.0, 0.0, 1.0)))
STATIONS = (0.0, 5.0, 10.0, 20.0, 30.0, 40.0, 50.0, 60.0, 70.0, 80.0, 90.0, 100.0)
"""The stations of Table II, percent of the chord."""


@dataclass(frozen=True)
class Tail:
    """One tail of the report: the values of Table I and Table II, and the measured points.

    - `span_in`, `area_in2`, `elevator_area_in2`: `b`, `S_t`, `S_e` of Table I.
    - `elevator_chord_sq_in2`: the mean of the squares of the elevator chord of Table I (for the
      sensitivity of `C_he` to the stand-in).
    - `speed_fps`, `reynolds`: the test speed and the Reynolds number of Table I.
    - `section`: the name of the section of Table II; `thickness_pct`: its 12 ordinates.
    - `plan_form`: the real plan form (from the drawing of Table I).
    - `figure`: the figure of the hinge-moment curves; `measured`: `{incidence deg: {elevator
      deg: C_he}}`, read in that figure (`MEASURED_NOTE`).
    """

    number: int
    span_in: float
    area_in2: float
    elevator_area_in2: float
    elevator_chord_sq_in2: float
    speed_fps: float
    reynolds: float
    section: str
    thickness_pct: tuple[float, ...]
    plan_form: str
    figure: int
    measured: dict[float, dict[float, float]]

    @property
    def chord_m(self) -> float:
        """The chord of the craft: `S_t / b`."""
        return self.area_in2 / self.span_in * INCH_M

    @property
    def flap_ratio(self) -> float:
        """The flap chord over the chord: `S_e / S_t`."""
        return self.elevator_area_in2 / self.area_in2

    @property
    def span_m(self) -> float:
        return self.span_in * INCH_M

    @property
    def speed_ms(self) -> float:
        return self.speed_fps * FOOT_M

    @property
    def viscosity_m2s(self) -> float:
        """The kinematic viscosity that gives `reynolds` on the chord of the craft."""
        return self.speed_ms * self.chord_m / self.reynolds

    @property
    def table_scale(self) -> float:
        """`(c_e^2 b)` of the craft over `(c_e^2 b_e)` of Table I, with `b_e = b`: multiply a
        computed `C_he` by this to use the normalisation of Table I. `b_e = S_e / c_e` of Table I
        is `b` within about 1 % (tail 13: 34 / 1.94 = 17.5 in against 17.7 in)."""
        craft_ce = self.flap_ratio * self.chord_m / INCH_M
        return craft_ce**2 / self.elevator_chord_sq_in2


MEASURED_NOTE = (
    "Read from the page images of the corpus PDF at 220 dpi. The gridlines of each panel give "
    "the scale (2 deg and 0.04 for each grid step, about 43 px); the scan is turned by up to "
    "0.5 deg, so the row of C_he = 0 is a line through its place at the left and the right "
    "edge. At each angle: the crossings of the curves with the pixel columns within 0.3 deg "
    "that do not touch a gridline, moved along a common slope and taken as one cluster for "
    "each curve, top to bottom. Each point was drawn again on the image and checked by eye. "
    "Reading uncertainty about +-0.003 (the width of a line). A point on a gridline cannot be "
    "read this way and is not used."
)

TAILS: dict[int, Tail] = {
    4: Tail(
        number=4, span_in=23.6, area_in2=181.0, elevator_area_in2=68.0,
        elevator_chord_sq_in2=9.0, speed_fps=110.0, reynolds=448_000.0,
        section="tail sections 4, 5 and 6 of Table II (7.74 %)",
        thickness_pct=(0.0, 3.01, 4.76, 6.92, 7.74, 7.74, 7.06, 6.10, 4.84, 3.30, 1.79, 0.30),
        plan_form=("elliptic leading and trailing edges, a straight hinge line, root chord 11.1 "
                   "in (7.3 in stabilizer, 3.8 in elevator), a cut-out at the root of the "
                   "elevator"),
        figure=33,
        measured={
            0.0: {-24.0: 0.2229, -20.0: 0.1712, -16.0: 0.1095, -12.0: 0.0727, -8.0: 0.0468,
                  -6.0: 0.0337, -4.0: 0.0216, -2.0: 0.0102, 2.0: -0.0112, 4.0: -0.0222,
                  6.0: -0.0359, 8.0: -0.0492, 12.0: -0.0799, 16.0: -0.1134, 20.0: -0.1547,
                  24.0: -0.2051},
            10.0: {-24.0: 0.1849, -20.0: 0.134, -16.0: 0.0867, -12.0: 0.0582, -8.0: 0.0338,
                   -6.0: 0.0218, -4.0: 0.0100, 0.0: -0.0126, 2.0: -0.0264, 4.0: -0.0409,
                   6.0: -0.0557, 8.0: -0.0707, 12.0: -0.1017, 16.0: -0.1391, 20.0: -0.1797,
                   24.0: -0.2193},
        },
    ),
    11: Tail(
        number=11, span_in=17.7, area_in2=87.0, elevator_area_in2=35.0,
        elevator_chord_sq_in2=4.5, speed_fps=98.4, reynolds=255_000.0,
        section="Goettingen 409 of Table II (12.7 %)",
        thickness_pct=(0.0, 6.90, 9.40, 11.70, 12.70, 12.70, 11.70, 10.30, 8.40, 6.00, 3.00, 0.0),
        plan_form=("a rectangle with round tips (radius 2.7 in), chord 5.4 in (3.2 in "
                   "stabilizer, 2.2 in elevator), a cut-out at the root of the elevator"),
        figure=40,
        measured={
            0.0: {-20.0: 0.1776, -16.0: 0.1488, -12.0: 0.116, -8.0: 0.0796, -6.0: 0.0596,
                  -4.0: 0.0389, -2.0: 0.0178, 0.0: -0.0039, 2.0: -0.0244, 4.0: -0.0436,
                  6.0: -0.0627, 8.0: -0.0814, 12.0: -0.1171, 16.0: -0.1478},
            10.0: {-20.0: 0.129, -16.0: 0.1058, -12.0: 0.0771, -8.0: 0.0411, -6.0: 0.0214,
                   -4.0: 0.001, -2.0: -0.021, 0.0: -0.0419, 2.0: -0.0624, 4.0: -0.0824,
                   6.0: -0.1015, 8.0: -0.1201, 12.0: -0.1549, 16.0: -0.1868},
        },
    ),
    13: Tail(
        number=13, span_in=17.7, area_in2=103.0, elevator_area_in2=34.0,
        elevator_chord_sq_in2=4.1, speed_fps=110.0, reynolds=340_500.0,
        section="tail sections 13 and 14 of Table II (8.08 %)",
        thickness_pct=(0.0, 4.68, 6.10, 7.56, 8.08, 8.00, 7.48, 6.60, 5.42, 3.98, 2.30, 0.40),
        plan_form=("a rectangle, chord 5.9 in (3.8 in stabilizer, 2.1 in elevator), a cut-out "
                   "2.0 in wide at the root of the elevator"),
        figure=42,
        measured={
            0.0: {-20.0: 0.2125, -16.0: 0.186, -12.0: 0.138, -8.0: 0.0856, -6.0: 0.0635,
                  -4.0: 0.0437, -2.0: 0.0237, 0.0: 0.0039, 2.0: -0.0181, 4.0: -0.0398,
                  6.0: -0.0604, 8.0: -0.0793, 12.0: -0.1143, 16.0: -0.1502, 20.0: -0.1845},
            10.0: {-20.0: 0.169, -16.0: 0.1309, -12.0: 0.0873, -8.0: 0.0403, -6.0: 0.0167,
                   -4.0: -0.004, -2.0: -0.0236, 0.0: -0.0432, 2.0: -0.0619, 4.0: -0.0805,
                   6.0: -0.0984, 8.0: -0.1165, 12.0: -0.1508, 16.0: -0.1835, 20.0: -0.2137},
        },
    ),
    14: Tail(
        number=14, span_in=17.7, area_in2=100.0, elevator_area_in2=50.0,
        elevator_chord_sq_in2=8.8, speed_fps=110.0, reynolds=331_500.0,
        section="tail sections 13 and 14 of Table II (8.08 %)",
        thickness_pct=(0.0, 4.68, 6.10, 7.56, 8.08, 8.00, 7.48, 6.60, 5.42, 3.98, 2.30, 0.40),
        plan_form=("a rectangle, chord 5.9 in (2.9 in stabilizer, 3.0 in elevator), a cut-out "
                   "2.9 in wide at the root of the elevator"),
        figure=43,
        measured={
            0.0: {-24.0: 0.2895, -20.0: 0.2394, -16.0: 0.1687, -12.0: 0.1186, -8.0: 0.0724,
                  -6.0: 0.0516, -4.0: 0.0321, -2.0: 0.013, 0.0: -0.0056, 2.0: -0.0248,
                  4.0: -0.0464, 6.0: -0.0691, 8.0: -0.0941, 12.0: -0.1545, 16.0: -0.2334},
            10.0: {-24.0: 0.213, -20.0: 0.1567, -16.0: 0.1049, -12.0: 0.0616, -8.0: 0.0229,
                   -6.0: 0.0034, -4.0: -0.0161, -2.0: -0.0363, 0.0: -0.0585, 2.0: -0.0812,
                   4.0: -0.1069, 6.0: -0.1355, 8.0: -0.1652, 12.0: -0.2183, 16.0: -0.2601},
        },
    ),
}


def thickness_fit(thickness_pct: tuple[float, ...]) -> NDArray[np.float64]:
    """The five factors `a` of `t(x) = a0 sqrt(x) + a1 x + a2 x^2 + a3 x^3 + a4 x^4` (the form of
    the NACA four-digit thickness, `phillips2004` problem 1.12, with free factors), by least
    squares through the ordinates of Table II, with `t(1)` equal to the ordinate at 100 % (a free
    fit gives a thickness below 0 near the trailing edge of the Goettingen 409). `t` and `x` are
    fractions of the chord. A smooth fit through 12 points is a call of this check: the report
    gives no other points."""
    x = np.array(STATIONS) / 100.0
    t = np.array(thickness_pct) / 100.0
    # a4 = t(1) - (a0 + a1 + a2 + a3): four free factors.
    basis = np.column_stack([np.sqrt(x) - x**4, x - x**4, x**2 - x**4, x**3 - x**4])
    free, *_ = np.linalg.lstsq(basis, t - t[-1] * x**4, rcond=None)
    return np.append(free, t[-1] - free.sum())


def thickness_of(factors: NDArray[np.float64], x: NDArray[np.float64]) -> NDArray[np.float64]:
    return factors @ np.vstack([np.sqrt(x), x, x**2, x**3, x**4])


def trailing_edge_angle_deg(tail: Tail) -> tuple[float, float]:
    """`(at the edge, over the last 20 %)`: the angle between the two surfaces at x = 1 of the
    fit, and the mean angle between the ordinates at 80 % and 100 % of Table II."""
    factors = thickness_fit(tail.thickness_pct)
    slope = factors @ np.array([0.5, 1.0, 2.0, 3.0, 4.0])
    mean = (tail.thickness_pct[9] - tail.thickness_pct[11]) / 100.0 / 0.2
    return 2.0 * math.degrees(math.atan(0.5 * abs(slope))), 2.0 * math.degrees(math.atan(0.5 * mean))


def airfoil(tail: Tail) -> hs.Airfoil:
    """The symmetric section of `thickness_fit`, 81 cosine-spaced stations on each side."""
    x = 0.5 * (1.0 - np.cos(np.linspace(0.0, np.pi, 81)))
    half = 0.5 * thickness_of(thickness_fit(tail.thickness_pct), x)
    half[0] = 0.0
    upper = tuple((float(a), float(b)) for a, b in zip(x, half, strict=True))
    lower = tuple((float(a), float(-b)) for a, b in zip(x, half, strict=True))
    return hs.Airfoil(f"TR 688 tail {tail.number}", upper, lower)


def craft(tail: Tail, tables: tuple[hs.SectionTable, ...] | Literal["kept"] | None = None
          ) -> tuple[hs.Craft, hs.Solve]:
    """The rectangular foil of `tail` (module docstring) and its solve: `CHORDWISE` by `SPANWISE`
    rings, the step `c / (N U)`, the air of the tail, the tripped setting and `tables`."""
    chord, half = tail.chord_m, 0.5 * tail.span_m
    section = airfoil(tail)
    flap = hs.Flap("elevator", 1.0 - tail.flap_ratio, limits_deg=(-FLAP_LIMIT_DEG, FLAP_LIMIT_DEG))
    foil = hs.Foil("tail", sections=(hs.Section((0.25 * chord, -half, 0.0), chord, section),
                                     hs.Section((0.25 * chord, half, 0.0), chord, section)),
                   flaps=(flap,))
    body = hs.Craft(f"tr688_tail{tail.number}", [foil], body=BODY,
                    actuators=[hs.FirstOrder("elevator", flap, 0.05)])
    width = tail.span_m / (SPANWISE + 2.0 * TIP_INSET)
    aspect = width * CHORDWISE / chord * (1.0 + 1e-9)
    part = hs.PartMesh(chordwise=CHORDWISE, max_ring_aspect=aspect, least_strips=1)
    speed = tail.speed_ms
    # "none": a check of stages 2 and 3 in unbounded water (free-surface design D1).
    solve = hs.Solve(dt_s=chord / (CHORDWISE * speed), reference_speed_ms=speed,
                     speed_range_ms=(speed * (1.0 - 1e-6), speed * (1.0 + 1e-6)),
                     parts={"tail": part}, density_kgm3=DENSITY_KGM3,
                     viscosity_m2s=tail.viscosity_m2s, transition="tripped", tables=tables,
                     engine="reference", free_surface="none")
    return body, solve


NO_TABLE: dict[int, str] = {
    4: ("the section of Table II has a sharp nose (3.01 % thick at 5 % of the chord); XFOIL fails "
        "at most points, and the table of the script has 17 of 33 cells empty and 2094 of 2409 "
        "hinge values as holes; at -8 to +8 deg only 2 of 9 (incidence 0) and 0 of 9 (incidence "
        "10) readings are inside the hinge branch"),
}
"""The tails with no section table: the reason. Their table is not kept; they have the lattice
value only."""


def tables_of(tail: Tail) -> tuple[hs.SectionTable, ...] | None:
    """The section tables of `tail`, made by `scripts/make_tables.py` (`data/flap_hinge`), or None
    for a tail of `NO_TABLE`."""
    if tail.number in NO_TABLE:
        return None
    return tuple(hs.read_section_tables(DATA / f"tail{tail.number}"))


@dataclass(frozen=True)
class Point:
    """The two computed values of one point as `C_he` of the craft, and the flag `outside`
    (a strip read outside its hinge branch, or from a borrowed cell: `FlapMoments.outside`).
    `section` is None and `outside` False for a tail with no section table."""

    section: float | None
    lattice: float
    outside: bool


@dataclass(frozen=True)
class _Setup:
    """The layout, the solve, the tables of the strips, the lift tables of the strips and the
    tables of the flap (each None with no section table), and the span of one tail."""

    lay: Layout
    solve: hs.Solve
    strips: StripTables | None
    lift: StripLift | None
    flaps: FlapTables | None
    span_m: float


@functools.cache
def _setup(number: int) -> _Setup:
    """The setup of tail `number` (one time for each tail). The lift tables are those that the
    simulator makes (`strip_lift`, the lift of `solve.lift`, default `"factors"`): the check is
    of the hinge load that the simulator gives (ruling R11 of the lift corrections)."""
    tail = TAILS[number]
    tables = tables_of(tail)
    body, solve = craft(tail, tables)
    lay = layout(body, hs.mesh(body, solve))
    if tables is None:
        return _Setup(lay, solve, None, None, None, largest_span_m(lay))
    strips, _ = strip_tables(body, lay, solve)
    lift, _ = strip_lift(body, lay, solve, strips)
    flaps = flap_tables(body, lay, solve)
    assert flaps is not None
    return _Setup(lay, solve, strips, lift, flaps, largest_span_m(lay))


def point(number: int, alpha_deg: float, delta_deg: float) -> Point:
    """The captive solve of tail `number` at the incidence `alpha_deg` and the elevator angle
    `delta_deg`: the body moves forward at the test speed, the onset comes from below at a
    positive incidence (body axes forward, starboard, down)."""
    tail = TAILS[number]
    setup = _setup(number)
    lay, solve, flaps = setup.lay, setup.solve, setup.flaps
    alpha, delta = math.radians(alpha_deg), math.radians(delta_deg)
    speed = tail.speed_ms
    nu = np.array([speed * math.cos(alpha), 0.0, speed * math.sin(alpha), 0.0, 0.0, 0.0])
    angles = {lay.flap_signals[0]: delta}
    result = captive_solve(lay, solve, nu, angles, setup.span_m, tables=setup.strips,
                           lift=setup.lift)
    scale = 0.5 * solve.density_kgm3 * speed**2 * (tail.flap_ratio * tail.chord_m) ** 2 * tail.span_m
    lattice = float(result.loads.flap_moment_nm[0]) / scale
    if flaps is None:
        return Point(None, lattice, False)
    assert result.drag is not None
    moments = flap_section_moments(lay, flaps, result.drag, [delta], solve.density_kgm3)
    return Point(float(moments.flap_nm[0]) / scale, lattice, bool(moments.outside.any()))


def line(values: dict[float, float], angles: tuple[float, ...] = SLOPE_DEG
         ) -> tuple[float, float]:
    """`(slope per degree, value at 0 deg)` of the least-squares line of `C_he` against the
    elevator angle over the angles of `angles` that `values` has."""
    x = np.array([d for d in angles if d in values])
    y = np.array([values[d] for d in x])
    k, b = np.polyfit(x, y, 1)
    return float(k), float(b)


@dataclass(frozen=True)
class Matched:
    """A computed and a measured value of one kind, from lines over the same elevator angles:
    `computed`, `measured` and `window` (the angles)."""

    computed: float
    measured: float
    window: tuple[float, ...]

    @property
    def ratio(self) -> float:
        return self.computed / self.measured


@dataclass(frozen=True)
class Summary:
    """The main numbers of one tail, each a `C_he` of the craft (per degree for a slope).

    The kinds: "section" (the section value of all points), "unmarked" (the section value of the
    points with no flag `outside`; none with fewer than `LEAST_UNMARKED` such points) and
    "lattice". A tail of `NO_TABLE` has "lattice" only.

    - `slope[kind][alpha]`: the slope over the points of the kind in `SLOPE_DEG` at the
      incidence `alpha` (0 or 10 deg); `slope["measured"]` over the measured points.
    - `ratio[kind][alpha]`: the slope of the kind against the measured slope, each over the
      angles that the kind and the measurement both have (`Matched`).
    - `offset[kind]`: the value at 0 deg of the line at 10 deg less that at 0 deg (the change of
      `C_he` with the incidence), computed and measured over the angles that the kind and the
      measurement have at both incidences (`Matched`).
    - `outside[alpha]`: the count of the points of `SLOPE_DEG` whose section reading was outside
      the hinge branch or from a borrowed cell.
    """

    slope: dict[str, dict[float, float]]
    ratio: dict[str, dict[float, Matched]]
    offset: dict[str, Matched]
    outside: dict[float, int]


INCIDENCES_DEG = (0.0, 10.0)
LEAST_UNMARKED = 3
"""The least count of unmarked points for the slope of the unmarked points."""


def summary(number: int) -> Summary:
    """The main numbers of tail `number` (`Summary`): 2 x 9 captive solves."""
    tail = TAILS[number]
    series: dict[str, dict[float, dict[float, float]]] = {}
    outside: dict[float, int] = {}
    for alpha in INCIDENCES_DEG:
        points = {d: point(number, alpha, d) for d in SLOPE_DEG}
        found = {"lattice": {d: p.lattice for d, p in points.items()}}
        if number not in NO_TABLE:
            found["section"] = {d: p.section for d, p in points.items() if p.section is not None}
            unmarked = {d: p.section for d, p in points.items()
                        if p.section is not None and not p.outside}
            if len(unmarked) >= LEAST_UNMARKED:
                found["unmarked"] = unmarked
        for kind, values in found.items():
            series.setdefault(kind, {})[alpha] = values
        outside[alpha] = sum(p.outside for p in points.values())
    measured = tail.measured
    slope = {"measured": {a: line(measured[a])[0] for a in INCIDENCES_DEG}}
    ratio: dict[str, dict[float, Matched]] = {}
    offset: dict[str, Matched] = {}
    for kind, by_alpha in series.items():
        slope[kind] = {a: line(values)[0] for a, values in by_alpha.items()}
        ratio[kind] = {}
        for a, values in by_alpha.items():
            window = tuple(d for d in SLOPE_DEG if d in values and d in measured[a])
            ratio[kind][a] = Matched(line(values, window)[0], line(measured[a], window)[0], window)
        if set(by_alpha) == set(INCIDENCES_DEG):
            window = tuple(d for d in SLOPE_DEG
                           if all(d in by_alpha[a] and d in measured[a] for a in INCIDENCES_DEG))
            if len(window) >= LEAST_UNMARKED:
                computed, measured_change = (
                    line(source[10.0], window)[1] - line(source[0.0], window)[1]
                    for source in (by_alpha, measured))
                offset[kind] = Matched(computed, measured_change, window)
    return Summary(slope, ratio, offset, outside)


def _span(window: tuple[float, ...]) -> str:
    """The angles of a window as a text: `-8..+8` for a full run of 2 deg steps, else a list."""
    full = tuple(d for d in SLOPE_DEG if window[0] <= d <= window[-1])
    text = f"{window[0]:+g}..{window[-1]:+g}"
    if full != window:
        missing = ", ".join(f"{d:+g}" for d in full if d not in window)
        text += f" less {missing}"
    return text


def _cell(s: Summary, kind: str, alpha: float) -> str:
    matched = s.ratio.get(kind, {}).get(alpha)
    if matched is None:
        return "none"
    return f"{matched.ratio:.2f} ({_span(matched.window)})"


def main() -> None:
    """Print the tables of the record `docs/validation/flap_hinge.md` (check 3)."""
    found = {n: summary(n) for n in TAILS}
    print("| Tail | Incidence | Measured slope | Section, all points | Section, unmarked points "
          "| Lattice | Marked |")
    print("|---|---|---|---|---|---|---|")
    for n, s in found.items():
        for alpha in INCIDENCES_DEG:
            marked = "-" if n in NO_TABLE else f"{s.outside[alpha]} of {len(SLOPE_DEG)}"
            print(f"| {n} | {alpha:g} | {s.slope['measured'][alpha]:.5f} | "
                  f"{_cell(s, 'section', alpha)} | {_cell(s, 'unmarked', alpha)} | "
                  f"{_cell(s, 'lattice', alpha)} | {marked} |")
    print()
    print("| Tail | Kind | Window | Measured change | Computed change | Ratio |")
    print("|---|---|---|---|---|---|")
    for n, s in found.items():
        for kind in ("section", "unmarked", "lattice"):
            if kind in s.offset:
                m = s.offset[kind]
                print(f"| {n} | {kind} | {_span(m.window)} | {m.measured:.4f} | {m.computed:.4f} "
                      f"| {m.ratio:.2f} |")
    print()
    print("| Tail | Table I scale |")
    print("|---|---|")
    for n in found:
        print(f"| {n} | {TAILS[n].table_scale:.3f} |")
    for n, tail in TAILS.items():
        print()
        print(f"Tail {n} (figure {tail.figure}): C_he against the elevator angle; * = the section "
              "reading was outside the hinge branch or from a borrowed cell.")
        print()
        print("| Elevator, deg | Measured 0 | Section 0 | Lattice 0 | Measured 10 | Section 10 "
              "| Lattice 10 |")
        print("|---|---|---|---|---|---|---|")
        for d in CURVE_DEG:
            cells = []
            for alpha in INCIDENCES_DEG:
                p = point(n, alpha, d)
                m = tail.measured[alpha].get(d)
                section = "-" if p.section is None else f"{p.section:.4f}{' *' if p.outside else ''}"
                cells += ["-" if m is None else f"{m:.4f}", section, f"{p.lattice:.4f}"]
            print(f"| {d:g} | " + " | ".join(cells) + " |")


if __name__ == "__main__":
    main()
