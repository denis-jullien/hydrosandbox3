"""The checks of ventilation against measurements: checks 4, 5, 7 (time step and strips) and 9 of
`docs/superpowers/specs/2026-12-26-ventilation-one-setting-design.md`, and the scores by group. The
results are in `docs/validation/ventilation.md`.

    OPENBLAS_NUM_THREADS=1 pixi run python scripts/validate_ventilation.py [part ...]

The solves are those of the reference engine with the wave table and the lift of thin-section
theory (`lift="lattice"`): the steady solve (`captive_solve`), and a march in `steps`.

- `scores`: the measured starts and returns by group and by source, with the limits of
  `sim.ventilation_limits` (the totals are in `tests/sim/test_ventilation_limits.py`).
- `loop`: measured start and return angles at one `Fn_h`, beside those of the rule.
- `struts`: the points of `tests/data/ventilation/strut_side_force.json`, all strips ventilated,
  with 20 and with 40 strips, and the two points that the file does not have (`JUMP`).
- `thick`: the 17.5 % strut of `wetzel1957`, for three chords, because its chord is not known.
- `fast`: a 12 % strut of `rothblum1969` at 45 kt, not used to choose the load law.
- `foils`: the 44 points of a foil with heel. The rule of a flight (`FlightAir.step`) gives the
  start; a solve with air on the upper half gives the lift, and one with air on the whole wing
  shows that the air of the tests stops at the strut. The wings: `hauville2024` (elliptic,
  949 mm), `bot2025` (IQFoil, 900 mm; here a straight wing with a linear taper, because its
  geometry is not published), both with the section NACA 2413 in place of H105, whose coordinates
  are not in the corpus, and `binns2008` (NACA 0012, linear taper 140 to 100 mm).
- `wet`: the measured wet loads of `tests/data/ventilation/wet_loads.json`, by `kind`, and the
  effect of the speed on one of them.
- `steps`: a march of one strut with air: half the time step, and two times the strips.
"""

import json
import math
import sys
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor
from dataclasses import replace
from functools import partial
from pathlib import Path
from types import SimpleNamespace
from typing import Any, NamedTuple

import numpy as np
from numpy.typing import NDArray

import hydrosandbox as hs
from hydrosandbox.sim.simulator import (
    captive_solve,
    largest_span_m,
    wave_setup,
)
from hydrosandbox.sim.ventilation import CHANGE_TRAVEL, FlightAir, change_shape
from hydrosandbox.sim.ventilation_limits import (
    START_MARGIN,
    STEEP_RAD,
    TIP_OUT,
    strut_return_froude,
    strut_start_angle,
)
from hydrosandbox.sim.water import Calm
from hydrosandbox.solver.surface import pose_of
from hydrosandbox.solver.ventilation import AirInput, StripFaces, strip_faces

G = 9.80665
DATA = Path(__file__).resolve().parents[1] / "tests/data/ventilation"
POINTS = DATA / "strut_side_force.json"
STEP = 1.25
"""The factor of a right start or return, as in `tests/sim/test_ventilation_limits.py`."""

JUMP = ("breslin1959 fig. 12c", "4412", 2.0, 2.0, [(22.6, 0.93), (22.6, 0.845)])
"""Two filled points of fig. 12c on the dashed line of the jump from wet to ventilated, by eye."""
THICK = [(9.2, 0.04), (10.3, 0.04), (12.4, 0.045), (14.5, 0.055), (16.5, 0.10), (18.5, 0.12)]
"""`wetzel1957` fig. 22b, ventilated: lenticular 17.5 %, 1.96 chords deep, 16 ft/s; by eye, 0.01."""
THICK_WET = {9.2: 0.36, 14.5: 0.52}
"""The wet load of the same strut in the same figure; by eye."""
FAST = [(1.0, -0.092), (3.0, -0.118), (7.0, -0.10), (10.8, -0.06)]
"""`rothblum1969` fig. 22, ventilated: biogive 12 %, 0.875 chords deep, 45 kt (`Fn_h` 10.1,
`sigma_v` 0.37); by eye, 0.01. No point of it was used to choose the load law."""
LOOPS = (("breslin1959", "NACA 4412", 1.0, 3.0), ("breslin1959", "NACA 4412", 2.0, 1.7),
         ("breslin1959", "NACA 4412", 2.0, 4.0), ("breslin1959", "arc 12 %", 1.0, 3.0),
         ("breslin1959", "arc 12 %", 2.0, 1.7), ("breslin1959", "arc 12 %", 2.0, 3.0),
         ("swales1974", "NACA 0012", 2.0, 2.0), ("swales1974", "blunt biogive", 2.0, 2.0),
         ("rothblum1977", "NACA 0012", 2.0, 3.0), ("rothblum1976", "NACA 16-012", 1.0, 11.9))
"""(source, section, h/c, Fn_h) of the rows of `loop`: chosen for a range of sources and speeds."""
SHAPES = {"NACA 4412": "4412", "arc 12 %": "arc 12", "semi-ogive 10 %": "arc 10",
          "NACA 0010-34": "0010", "blunt biogive": "0012", "NACA 16-012": "0012",
          "NACA 0012": "0012", "biogive 12 %": "arc 12"}
"""The section of the solve for a section of the data. The wet lattice reads only the mean line,
so each symmetric section gives the same wet load."""

# By eye from fig. 9 and (50 deg) fig. 8 of hauville2024 and fig. 6 of bot2025: (wing, heel deg,
# angle deg, h/c, measured C_L on the full wing, ventilated). The two rows of bot2025 at 30 deg,
# 6 deg and h/c 1.25 are two runs with a different result. binns2008 section 5.3: the tip 5 mm out.
FOILS = (
    *(("hauville2024", 28, 6, h, c, v) for h, c, v in (
        (2.0, 0.645, 0), (1.75, 0.62, 0), (1.5, 0.62, 0), (1.44, 0.345, 1), (1.375, 0.495, 1),
        (1.31, 0.33, 1), (1.25, 0.33, 1), (1.0, 0.325, 1), (0.75, 0.315, 1), (0.5, 0.30, 1))),
    *(("hauville2024", 28, 2, h, c, 0) for h, c in (
        (2.0, 0.385), (1.5, 0.355), (1.0, 0.30), (0.5, 0.225))),
    *(("bot2025", 0, 4, h, c, 0) for h, c in ((0.5, 0.405), (0.25, 0.335))),
    *(("bot2025", 20, 4, h, c, v) for h, c, v in (
        (1.25, 0.47, 0), (1.0, 0.42, 0), (0.875, 0.40, 0), (0.75, 0.22, 1))),
    *(("bot2025", 30, 6, h, c, v) for h, c, v in (
        (2.0, 0.625, 0), (1.5, 0.60, 0), (1.25, 0.335, 1), (1.0, 0.325, 1))),
    *(("bot2025", 30, 4, h, c, v) for h, c, v in (
        (2.0, 0.50, 0), (1.5, 0.477, 0), (1.25, 0.30, 1))),
    *(("bot2025", 30, 2, h, c, 0) for h, c in ((1.5, 0.295), (1.0, 0.24), (0.5, 0.18))),
    *(("bot2025", 60, 6, h, c, 0) for h, c in ((2.0, 0.57), (1.0, 0.44), (0.5, 0.37))),
    ("bot2025", 60, 2, 1.0, 0.21, 0),
    *(("hauville2024", 50, 6, h, c, 0) for h, c in (
        (2.0, 0.585), (1.5, 0.53), (1.0, 0.455), (0.5, 0.375))),
    *(("hauville2024", 50, 2, h, c, 0) for h, c in (
        (2.0, 0.32), (1.5, 0.29), (1.0, 0.245), (0.5, 0.195))),
    ("bot2025", 30, 6, 1.25, 0.57, 0),
    ("binns2008", 30, 14, (0.5 * 0.303 - 0.005) / 0.14, math.nan, 1))


def section(name: str) -> hs.Airfoil:
    if name[0].isdigit():
        return hs.Airfoil.naca4(name)
    thickness = {"arc 12": 0.12, "lens 17.5": 0.175}.get(name, 0.10)
    x = np.linspace(0.0, 1.0, 81)
    y = 2.0 * thickness * x * (1.0 - x)
    return hs.Airfoil.from_points(
        "arc", np.vstack([np.column_stack([x, y])[::-1], np.column_stack([x, -y])[1:]]))


def craft_of(part: Any) -> hs.Craft:
    return hs.Craft("check", axes=hs.Axes.BODY, parts=[part],
                    body=hs.Body(10.0, cg_m=(0.0, 0.0, 0.0), gyradius_m=(0.5, 0.5, 0.5)))


def solve_of(name: str, speed_ms: float, chord_m: float, strips: int) -> hs.Solve:
    return hs.Solve(dt_s=chord_m / (6.0 * speed_ms), reference_speed_ms=speed_ms,
                    speed_range_ms=(0.9 * speed_ms, 1.1 * speed_ms), step_ratio_limits=(0.1, 10.0),
                    parts={name: hs.PartMesh(6, least_strips=strips)}, engine="reference",
                    free_surface="wave", lift="lattice", density_kgm3=1000.0)


def points() -> list[tuple[str, str, float, float, list[tuple[float, float]]]]:
    """(figure, section, aspect, chord Froude number, [(angle, coefficient)]) of each series."""
    made = []
    for figure in json.loads(POINTS.read_text())["figures"]:
        axes = np.array(figure["axes"])
        affine = np.linalg.solve(np.column_stack([axes[:, :2], np.ones(3)]), axes[:, 2:])
        for one in figure["series"]:
            at = np.column_stack([one["points"], np.ones(len(one["points"]))]) @ affine
            made.append((figure["name"], figure["section"], figure["aspect"],
                         one["froude_chord"], [(float(a), float(c)) for a, c in at]))
    return made


def strut_craft(name: str, aspect: float, chord: float) -> hs.Craft:
    shape = section(name)
    return craft_of(hs.Strut("strut", (
        hs.Section((0.5 * chord, 0.0, -0.5 * chord), chord, shape),
        hs.Section((0.5 * chord, 0.0, aspect * chord), chord, shape))))


def strut(case: tuple[Any, ...], limited: bool = True) -> list[tuple[float, float]]:
    """The wet and the ventilated coefficient at each angle of one series. `limited` False: the law
    with no limit at 0 on a thick section. Angles of 0 or more, toward the upper side: a negative
    one is refused, because a cambered section has another load there."""
    _, name, aspect, froude, measured, strips = case
    if any(angle < 0.0 for angle, _ in measured):
        raise ValueError(f"strut: angles of 0 or more only, got {[a for a, _ in measured]} deg. "
                         "The larger load of the two slips is taken, so a negative angle would "
                         "get the load of the positive one.")
    chord, speed = 0.3, froude * math.sqrt(G * 0.3)
    craft = strut_craft(name, aspect, chord)
    solve = solve_of("strut", speed, chord, strips)
    lay = hs.build(craft, hs.mesh(craft, solve), solve).layout
    faces = strip_faces(craft, lay)
    if name == "flat face":
        zero = np.zeros_like(faces.lower_rad)
        faces = StripFaces(zero, zero, faces.flap, faces.thick)
    if not limited:
        faces = no_limit(faces)
    more: dict[str, Any] = {"span_m": largest_span_m(lay), "pose": pose_of(0.0, 0.0, 0.0),
                            "wave": wave_setup(lay, solve)}
    scale = 0.5 * solve.density_kgm3 * speed**2 * chord * aspect * chord
    upper = float(np.sign(np.mean(lay.normals[:, 1])))
    found = []
    for angle, _ in measured:
        beta = math.radians(angle)
        # The slip toward the upper side. The load itself does not tell the side: at a small angle
        # a cambered section has a load toward its upper side with each of the two slips.
        sides = [speed * np.array([math.cos(beta), sign * math.sin(beta), 0.0, 0.0, 0.0, 0.0])
                 for sign in (1.0, -1.0)]
        solved = [captive_solve(lay, solve, nu, {}, **more) for nu in sides]
        side = int(np.argmax([np.sum(one.gamma[lay.te_ring]) for one in solved]))
        nu, wet = sides[side], solved[side]
        air = captive_solve(lay, solve, nu, {}, air=AirInput(np.ones(len(lay.te_ring)), faces),
                            **more)
        found.append((upper * wet.loads.part_wrench[0][1] / scale,
                      upper * air.loads.part_wrench[0][1] / scale))
    return found


def no_limit(faces: StripFaces) -> StripFaces:
    """`faces` with no thick strip."""
    return StripFaces(faces.lower_rad, faces.upper_rad, faces.flap, np.zeros_like(faces.thick))


class Wing(NamedTuple):
    craft: hs.Craft
    area_m2: float
    span_m: float
    chord_m: float
    speed_ms: float


def wing(name: str) -> Wing:
    """The wing of a test. `chord_m`: the chord of its `h/c`."""
    chord, speed, code = (0.14, 4.0, "0012") if name == "binns2008" else (0.125, 7.0, "2413")
    if name == "hauville2024":
        span, area = 0.949, math.pi / 4.0 * 0.949 * chord
        share = np.sin(np.linspace(-0.47 * math.pi, 0.47 * math.pi, 21))
        sections = [(s, chord * math.sqrt(1.0 - s * s)) for s in share]
    else:
        span, area = (0.606, 0.606 * 0.12) if name == "binns2008" else (0.9, 0.08)
        tip = 2.0 * area / span - chord
        sections = [(-1.0, tip), (0.0, chord), (1.0, tip)]
    shape = hs.Airfoil.naca4(code)
    foil = hs.Foil("foil", tuple(hs.Section((0.5 * c, 0.5 * span * s, 0.0), c, shape)
                                 for s, c in sections))
    return Wing(craft_of(foil), area, span, chord, speed)


class Tip(NamedTuple):
    """`wet`, `air`, `free`: the lift coefficient wet, with air on the upper half, and with air and
    no limit at 0. `whole`, `whole_free`: the same two with air on the whole wing. `ratio`: the
    start ratio of the upper half. `starts`: air goes to it. `out`: the height of the tip above calm
    water, chords of the wing. `fitted`: the start with `TIP_OUT` in chords of the wing, as in the
    fit. `corner`: the height that `FlightAir` reads, that of the highest strip corner in the
    largest strip chord of the whole foil."""

    wet: float
    air: float
    free: float
    whole: float
    whole_free: float
    ratio: float
    starts: bool
    out: float
    fitted: bool
    corner: float


def foil(case: tuple[Any, ...]) -> Tip:
    name, heel_deg, angle, depth, _, _ = case
    craft, area, span, chord, speed = wing(name)
    solve = solve_of("foil", speed, chord, 40)
    mesh = hs.mesh(craft, solve)
    lay = hs.build(craft, mesh, solve).layout
    heel, alpha = math.radians(heel_deg), math.radians(angle)
    # Positive roll puts starboard down, so the port half goes up.
    pose = pose_of(-depth * chord, heel, 0.0)
    nu = speed * np.array([math.cos(alpha), 0.0, math.sin(alpha), 0.0, 0.0, 0.0])
    more: dict[str, Any] = {"span_m": largest_span_m(lay), "pose": pose,
                            "wave": wave_setup(lay, solve)}
    q = 0.5 * solve.density_kgm3 * speed**2

    def lift(solved: Any) -> float:
        force = solved.loads.part_wrench[0][:3]
        return float(force[0] * math.sin(alpha) - force[2] * math.cos(alpha)) / (q * area)

    wet = captive_solve(lay, solve, nu, {}, **more)
    # One step of the rule of a flight, with the loads of the wet solve as its last step.
    strips = len(lay.te_ring)
    drag = SimpleNamespace(strip_cl=2.0 * wet.gamma[lay.te_ring] / (speed * lay.strip_chord_m),
                           part_wrench=np.zeros((1, 6)), strip_speed_ms=np.full(strips, speed))
    last: Any = SimpleNamespace(drag=drag, part_wrench=wet.loads.part_wrench, air_margin=None,
                                strip_wet=None if wet.cut is None else wet.cut.strip_wet)
    rule = FlightAir(craft, mesh, lay, solve)
    state, _, _ = rule.step(replace(rule.start(), last=last), nu, {}, pose, None)
    half = "foil port half"
    faces = strip_faces(craft, lay)
    up = np.where(lay.strip_point[:, 1] < 0.0, 1.0, 0.0)
    air, free, whole, whole_free = (
        lift(captive_solve(lay, solve, nu, {}, air=AirInput(on, f), **more))
        for on in (up, np.ones_like(up)) for f in (faces, no_limit(faces)))
    unit = rule.units(state)[half]
    out = 0.5 * span * math.sin(heel) / chord - depth
    # Two points of bot2025 have their tip at 0.30: 1e-9 keeps them from the rounding.
    fitted = out > TIP_OUT + 1e-9 and heel < STEEP_RAD and unit.start_ratio > 1.0
    unit_at = rule.names.index(half)
    high = np.minimum.reduceat(rule._depths({}, pose)[0], rule._starts)[unit_at]
    return Tip(lift(wet), air, free, whole, whole_free, unit.start_ratio, unit.air > 0.0,
               out, fitted, float(-high / rule._largest_chord[unit_at]))


def struts(pool: ProcessPoolExecutor) -> None:
    series = points()
    first, second = (list(pool.map(strut, [(*one, strips) for one in series]))
                     for strips in (20, 40))
    print("\n| Test | U/sqrt(g c) | Points | rms error | Mean error | Largest | 40 strips: largest "
          "change |\n|" + "---|" * 7)
    every = []
    for (figure, _, _, froude, measured), found, fine in zip(series, first, second, strict=True):
        error = np.array([air - c for (_, air), (_, c) in zip(found, measured, strict=True)])
        change = max(abs(a[1] - b[1]) for a, b in zip(found, fine, strict=True))
        every += list(error)
        print(f"| {figure} | {froude:g} | {len(error)} | {np.sqrt(np.mean(error**2)):.3f} "
              f"| {error.mean():+.3f} | {np.abs(error).max():.3f} | {change:.4f} |")
    error = np.array(every)
    print(f"| **All** | | {len(error)} | {np.sqrt(np.mean(error**2)):.3f} | {error.mean():+.3f} "
          f"| {np.abs(error).max():.3f} | |")
    (_, air), _ = strut((*JUMP, 20))
    every += [air - c for _, c in JUMP[4]]
    error = np.array(every)
    print(f"\nThe two points of the jump: law {air:.3f}, tests {[c for _, c in JUMP[4]]}. "
          f"With them: {len(error)} points, rms {np.sqrt(np.mean(error**2)):.3f}, "
          f"mean {error.mean():+.3f}, largest {np.abs(error).max():.3f}.")


def thick(pool: ProcessPoolExecutor) -> None:
    speed = 16.0 * 0.3048
    print("\n| Chord, m | Angle, deg | Test | Model (0 or more) | Error | Law with no limit "
          "| Wet, model | Wet, test |\n|" + "---|" * 8)
    cases = [(chord, ("wetzel1957", "lens 17.5", 1.96, speed / math.sqrt(G * chord), THICK, 20))
             for chord in (0.0508, 0.1, 0.2)]
    limited, free = (list(pool.map(partial(strut, limited=on), [c for _, c in cases]))
                     for on in (True, False))
    for (chord, _), found, law in zip(cases, limited, free, strict=True):
        for (angle, c), (wet, air), (_, open_) in zip(THICK, found, law, strict=True):
            print(f"| {chord:g} | {angle} | {c:+.3f} | {air:+.3f} | {air - c:+.3f} | {open_:+.3f} "
                  f"| {wet:.3f} | {THICK_WET.get(angle, '-')} |")


def fast(pool: ProcessPoolExecutor) -> None:
    (found,) = pool.map(strut, [("", "arc 12", 0.875, 10.122 * math.sqrt(0.875), FAST, 20)])
    print("\n| Angle, deg | Test | Model | Error |\n|" + "---|" * 4)
    for (angle, c), (_, air) in zip(FAST, found, strict=True):
        print(f"| {angle:g} | {c:+.3f} | {air:+.3f} | {air - c:+.3f} |")


def foils(pool: ProcessPoolExecutor) -> None:
    print("\n| Wing | Heel, deg | Angle, deg | h/c | Tip above water, chords "
          "| Highest corner, chords of the rule | Wet C_L "
          "| Angle / limit | Rule of a flight | Chord of the wing | Test | C_L with air "
          "| The same, no limit at 0 | Air on the whole wing | C_L of the test |\n|" + "---|" * 15)
    right = fitted = 0
    errors: list[tuple[float, float, float, float]] = []
    for case, made in zip(FOILS, pool.map(foil, FOILS), strict=True):
        name, heel, angle, depth, measured, air = case
        right += made.starts == bool(air)
        fitted += made.fitted == bool(air)
        if air and not math.isnan(measured):
            errors.append((made.air - measured, made.free - measured, made.whole - measured,
                           made.whole_free - measured))
        rule, wide = (f"{'air' if on else 'wet'}{'' if on == bool(air) else ' **(wrong)**'}"
                      for on in (made.starts, made.fitted))
        test = "-" if math.isnan(measured) else f"{measured:.3f}"
        print(f"| {name} | {heel} | {angle} | {depth:.4g} | {made.out:+.2f} | {made.corner:+.3f} "
              f"| {made.wet:.3f} | {made.ratio:.2f} | {rule} | {wide} "
              f"| {'air' if air else 'wet'} | {made.air:.3f} | {made.free:.3f} "
              f"| {made.whole:.3f} | {test} |")
    print(f"\nRight: {right} of {len(FOILS)}; with the chord of the wing: {fitted}. "
          f"Never: {sum(not c[5] for c in FOILS)}.")
    texts = ("model", "no limit at 0", "whole wing", "whole wing, no limit at 0")
    for text, error in zip(texts, np.array(errors).T, strict=True):
        print(f"Lift with air, {text}: {len(error)} points, {int((abs(error) <= 0.06).sum())} "
              f"within 0.06, mean {error.mean():.3f}, rms {np.sqrt((error**2).mean()):.3f}, "
              f"errors {np.round(np.sort(error), 3).tolist()}")


def rows_of(event: str) -> list[tuple[dict[str, Any], NDArray[np.float64]]]:
    """The series of one event of `starts_returns.json`, with the columns of their rows."""
    series = json.loads((DATA / "starts_returns.json").read_text())["series"]
    return [(one, np.array(one["rows"]).T) for one in series if one["event"] == event]


def scores(_: ProcessPoolExecutor) -> None:
    def start(angle: Any, froude: Any, sigma_v: Any, load: Any, ratio: Any) -> Any:
        return ((np.radians(angle) > strut_start_angle(sigma_v))
                & (froude > START_MARGIN * strut_return_froude(load, ratio)))

    def judged(event: str, one: Any) -> Any:
        """Right, late and early of the rows of one series."""
        ratio, froude, sigma_v, angle, first, second = one
        if event == "start":
            before = start(angle / STEP, froude, sigma_v, first, ratio)
            after = start(angle * STEP, froude, sigma_v, second, ratio)
        else:
            before = froude * STEP < strut_return_froude(first, ratio)
            after = froude / STEP < strut_return_froude(second, ratio)
        return np.array([(~before & after).sum(), (~after).sum(), before.sum()])

    def table(event: str, held: str, by: str) -> None:
        counts: Any = defaultdict(lambda: np.zeros(5, dtype=int))
        for one, rows in rows_of(event):
            counts[one[by]][:3] += judged(event, rows)
        for one, (ratio, froude, sigma_v, angle, load) in rows_of(held):
            false = (start(angle, froude, sigma_v, load, ratio) if event == "start"
                     else froude < strut_return_froude(load, ratio))
            counts[one[by]][3:] += [false.sum(), false.size]
        print(f"\n| {event}, by {by} | Points | Right | Late | Early | Wrong of: {held} |\n|"
              + "---|" * 6)
        for name, (right, late, early, false, size) in [*sorted(counts.items()),
                                                        ("**All**", sum(counts.values()))]:
            print(f"| {name} | {right + late + early} | {right} | {late} | {early} "
                  f"| {false} of {size} |")

    table("start", "stayed wet", "group")
    table("start", "stayed wet", "source")
    table("return", "stayed ventilated", "source")


def loop(pool: ProcessPoolExecutor) -> None:
    """The median of the measured angles within 15 % of `Fn_h`, rough models and waves left out,
    beside the smallest angle that starts and the largest angle that returns by the rule."""
    angles = np.append(0.0, np.geomspace(0.05, 35.0, 60))
    cases = [("", SHAPES[section_], ratio, froude * math.sqrt(ratio), [(a, 0.0) for a in angles],
              20) for _, section_, ratio, froude in LOOPS]
    print("\n| Source, section | h/c | Fn_h | Start, deg (points) | Return, deg (points) "
          "| Return / start | Rule: start | Rule: return |\n|" + "---|" * 8)
    fine = np.append(0.0, np.geomspace(0.05, 35.0, 4000))
    for (source, name, ratio, froude), found in zip(LOOPS, pool.map(strut, cases), strict=True):
        middle, count = [], []
        sigma: list[float] = []
        for event in ("start", "return"):
            near: list[float] = []
            for one, (depth, speed, sigma_v, angle, *_) in rows_of(event):
                if (one["source"], one["section"]) != (source, name) or one["group"] in (
                        "rough model", "waves"):
                    continue
                here = (abs(depth - ratio) < 0.01) & (abs(speed / froude - 1.0) <= 0.15)
                near += angle[here].tolist()
                sigma += sigma_v[here].tolist()
            middle.append(float(np.median(near)) if near else math.nan)
            count.append(len(near))
        load = np.interp(fine, angles, [wet for wet, _ in found])
        back = strut_return_froude(load, ratio)
        limit = math.degrees(strut_start_angle(float(np.median(sigma))))
        starts = fine[(fine > limit) & (froude > START_MARGIN * back)]
        gone = fine[froude < back]
        print(f"| {source}, {name} | {ratio:g} | {froude:g} | {middle[0]:.1f} ({count[0]}) "
              f"| {middle[1]:.1f} ({count[1]}) | {middle[1] / middle[0]:.2f} "
              f"| {f'{starts[0]:.1f}' if starts.size else 'none'} "
              f"| {f'{gone[-1]:.1f}' if gone.size else 'below 0'} |")


def wet(pool: ProcessPoolExecutor) -> None:
    def line(name: str, load: Any, rows: Any) -> None:
        ratio, gap = load / rows[:, 3] - 1.0, load - rows[:, 3]
        print(f"| {name} | {len(rows)} | {ratio.mean():+.0%} | {ratio.min():+.0%} "
              f"| {ratio.max():+.0%} | {gap.mean():+.3f} | {gap.min():+.3f} | {gap.max():+.3f} |")

    held: Any = defaultdict(list)
    speeds: list[Any] = []
    series = json.loads((DATA / "wet_loads.json").read_text())["series"]
    for kind in ("compared", "cavitation", "small"):
        print(f"\n| {kind} | Points | Mean of model / test - 1 | Lowest | Highest "
              "| Mean of model - test | Lowest | Highest |\n|" + "---|" * 8)
        for one in (one for one in series if one["kind"] == kind):
            rows = np.array(one["rows"])
            cases = [("", SHAPES[one["section"]], ratio, froude * math.sqrt(ratio),
                      [(angle, load)], 20) for ratio, froude, angle, load in one["rows"]]
            found = np.array([made[0][0] for made in pool.map(strut, cases)])
            held[kind].append((found, rows))
            if one["figure"] == "figs 31 to 33" and kind == "compared":
                speeds = [(row, load) for row, load in zip(rows, found, strict=True)
                          if (row[0], row[2]) == (0.5, 15.0)]
            name = f"{one['source']} {one['figure']}, {one['section']}"
            if kind == "small":
                gap = found - rows[:, 3]
                print(f"| {name} | {len(rows)} | - | - | - | {gap.mean():+.3f} | {gap.min():+.3f} "
                      f"| {gap.max():+.3f} |")
                continue
            line(name, found, rows)
            for ratio in np.unique(rows[:, 0]):
                at = rows[:, 0] == ratio
                line(f"- {ratio:g} chords deep", found[at], rows[at])
        if kind != "small":
            name = "All" if kind == "compared" else "All, with compared"
            line(f"**{name}**", *(np.concatenate(part) for part in zip(
                *held["compared"], *held["cavitation"], strict=True)))

    print("\n| harwood2016, 0.5 chord deep, 15 deg: Fn_h | Test | Model | Return Fn_h, load of the "
          "test | Return Fn_h, load of the model |\n|" + "---|" * 5)
    for (ratio, froude, _, test), load in speeds:
        print(f"| {froude:g} | {test:.3f} | {load:.4f} | {strut_return_froude(test, ratio):.2f} "
              f"| {strut_return_froude(load, ratio):.2f} |")


def march(case: tuple[str, float, int], start: float = 5.0, end: float = 25.0
          ) -> tuple[Any, Any]:
    """The travel (chords) and the side force coefficient of a strut at 25 deg, 2 chords deep,
    `Fn_h` 4, in a march with the section tables of the reference boat: `start` chords wet, the
    change to air of a flight (`change_shape` over `CHANGE_TRAVEL` chords), to `end` chords."""
    name, share, strips = case
    chord, aspect = 0.1, 2.0
    speed = 4.0 * math.sqrt(G * aspect * chord)
    craft = strut_craft(name, aspect, chord)
    solve = solve_of("strut", speed, chord, strips)
    solve = solve.with_(dt_s=share * solve.dt_s, lift="factors",
                        tables=hs.read_section_tables(DATA.parent / "tables/boat"))
    sim = hs.build(craft, hs.mesh(craft, solve), solve)
    lay, engine = sim.layout, sim._engine
    slip, pose = math.radians(25.0), pose_of(0.0, 0.0, 0.0)
    for sign in (1.0, -1.0):  # the slip that puts the low pressure on the upper side
        nu = speed * np.array([math.cos(slip), sign * math.sin(slip), 0.0, 0.0, 0.0, 0.0])
        gamma = engine.captive(nu, {}, pose=pose).gamma
        if np.sum(gamma[lay.te_ring]) > 0.0:
            break
    state, faces = engine.new_state(gamma), strip_faces(craft, lay)
    step_travel = speed * solve.dt_s / chord
    travel = step_travel * np.arange(1.0, round(end / step_travel) + 1.0)
    found = []
    for done in travel:
        amount = float(change_shape(np.clip((done - start) / CHANGE_TRAVEL, 0.0, 1.0)))
        air = AirInput(np.full(len(lay.te_ring), amount), faces) if amount else None
        step = engine.finish(engine.start(state, nu, {}, Calm(pose), air=air))
        assert step.part_wrench is not None, step.health_lines
        found.append(abs(step.part_wrench[0][1])
                     / (0.5 * solve.density_kgm3 * speed**2 * aspect * chord**2))
    return travel, np.array(found)


def steps(pool: ProcessPoolExecutor) -> None:
    kinds = (("chord / (6 U)", 1.0, 20), ("half the time step", 0.5, 20),
             ("two times the strips", 1.0, 40))
    names = ("0012", "4412")
    made = list(pool.map(march, [(name, share, strips) for name in names
                                 for _, share, strips in kinds]))
    print("\n| Section | Case | Wet, at 5 chords | With air, at 25 chords | Change with air "
          "| Largest change in the march, of the wet load | At, chords | From 9 chords "
          "| Lowest load with air | Below the last load, of the wet load |\n|" + "---|" * 10)
    for k, name in enumerate(names):
        travel, base = made[len(kinds) * k]
        wet_load = float(np.interp(5.0, travel, base))
        for (text, _, _), (at, load) in zip(kinds, made[len(kinds) * k:], strict=False):
            change = np.abs(np.interp(travel, at, load) - base) / wet_load
            change[travel < 5.0] = 0.0
            most = int(change.argmax())
            low = load[at >= 5.0].min()
            dip = (load[-1] - low) / np.interp(5.0, at, load)
            print(f"| {name} | {text} | {np.interp(5.0, at, load):.4f} | {load[-1]:.4f} "
                  f"| {load[-1] / base[-1] - 1.0:+.2%} | {change[most]:.2%} | {travel[most]:.2f} "
                  f"| {change[travel >= 9.0].max():.2%} | {low:.4f} | {dip:.1%} |")


PARTS = {"scores": scores, "loop": loop, "struts": struts, "thick": thick, "fast": fast,
         "foils": foils, "wet": wet, "steps": steps}

if __name__ == "__main__":
    with ProcessPoolExecutor(6) as executor:
        for part in sys.argv[1:] or PARTS:
            PARTS[part](executor)
