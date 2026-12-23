"""The cases of the comparison pages (`docs/validation/compare`): one input for HS and for the
lifting line (LL) of fcs-sandbox2.

`scripts/compare_hs.py` and `scripts/compare_ll.py` read the same `Case`: the craft (the geometry
of the lifting parts), the reference area and the list of conditions. So a difference between the
two codes is not a difference of input. This module imports the core of hydrosandbox only (numpy
and the standard library), so the Python of fcs-sandbox2 can import it.

Each condition is steady: the body moves level at `speed_ms`, with the incidence `alpha_deg` (the
pitch) and the heel `roll_deg`, the body origin `depth_m` below calm water (None: no free
surface). The numbers and their sources are in the data files of `tests/validation/data`.
"""

import importlib.util
import json
import math
import sys
from collections.abc import Callable
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
for _folder in (ROOT / "src", ROOT / "tests"):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))

import functools
import itertools

import hydrosandbox as hs

DATA = ROOT / "tests" / "validation" / "data"
CRAFTS = ROOT / "tests" / "data" / "crafts"
COMPARE = ROOT / "docs" / "validation" / "compare"
G = 9.81
FPS = 0.3048
INCH = 0.0254
KRAMER_ALPHA_DEG = (-2.0, 0.0, 2.0)
DAY_DEPTHS_M = (0.457, 0.100)
BEAVER_ALPHA_DEG = (-6.0, -4.0, -2.0, 0.0, 2.0, 4.0, 6.0)
BEAVER_FLAP_DEG = (-10.0, -5.0, 0.0, 5.0, 10.0, 15.0)
JACOBS_ALPHA_DEG = (-8.0, -6.0, -4.0, -2.0, 0.0, 2.0, 4.0, 6.0, 8.0)


@dataclass(frozen=True)
class Condition:
    speed_ms: float
    alpha_deg: float = 0.0
    depth_m: float | None = None
    roll_deg: float = 0.0
    flap_deg: float = 0.0


@dataclass(frozen=True)
class Case:
    """`chordwise` and `strips` are the HS mesh of each foil. `chord_m` gives the Reynolds number
    of the LL polar and the HS time step (one ring chord of travel)."""

    craft: hs.Craft
    area_m2: float
    chord_m: float
    viscosity_m2s: float
    conditions: tuple[Condition, ...]
    density_kgm3: float = 1000.0
    chordwise: int = 6
    strips: int = 40


def data(name: str) -> dict[str, Any]:
    return json.loads((DATA / f"{name}.json").read_text())


def craft_module(name: str) -> Any:
    spec = importlib.util.spec_from_file_location(name, CRAFTS / f"{name}.py")
    if spec is None or spec.loader is None:
        raise ImportError(name)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _wing(name: str, sections: list[hs.Section]) -> hs.Craft:
    """A craft of one foil; its body is not read by a captive case."""
    return hs.Craft(name, axes=hs.Axes.BODY, parts=[hs.Foil("wing", sections=tuple(sections))],
                    body=hs.Body(10.0, cg_m=(0.0, 0.0, 0.0), gyradius_m=(0.5, 0.5, 0.5)))


def _section(name: str, d: dict[str, Any]) -> hs.Airfoil:
    return hs.Airfoil.from_points(name, d["section_xy"])


def _wadlin(name: str, d: dict[str, Any], viscosity: float, speeds_fps: tuple[float, ...],
            depths_c: tuple[float, ...]) -> Case:
    """The section of Table I (the craft file of the foil of aspect ratio 10); the quarter-chord
    line goes through the body origin."""
    module = craft_module("wadlin_ar10")
    chord, span = d["model"]["chord_m"], d["model"]["span_m"]
    section = module.airfoil()
    craft = _wing(name, [hs.Section((0.25 * chord, y, 0.0), chord, section)
                         for y in (-0.5 * span, 0.5 * span)])
    return Case(craft, chord * span, chord, viscosity, tuple(
        Condition(fps * FPS, alpha, depth * chord) for fps in speeds_fps for depth in depths_c
        for alpha in (-3.0, -2.0, -1.0, 0.0, 1.0, 2.0, 3.0, 4.0)),
        density_kgm3=data("wadlin1955_ar10")["model"]["density_kgm3"])


def wadlin_ar4() -> Case:
    """Tank no. 2 at 70 F, as in `wadlin_ar4.py`."""
    d = data("wadlin1955_ar4")
    return _wadlin("wadlin_ar4", d, 1.15e-5 * FPS**2, (15.0, 20.0, 25.0, 30.0, 35.0),
                   tuple(d["depths_c"]))


def wadlin_ar10() -> Case:
    """From 7 fps: at 5 fps this span is outside the wave table of LL (`DEFAULT_GRID`)."""
    d = data("wadlin1955_ar10")
    return _wadlin("wadlin_ar10", d, d["model"]["viscosity_m2s"]["tank_1_44F"],
                   (7.0, 9.0, 11.0, 13.0, 15.0, 17.0, 20.0, 22.0, 25.0, 30.0, 35.0, 40.0),
                   (0.84, 3.84))


def day2019() -> Case:
    """The craft of check M3 with the section that the paper draws (its Fig. 2), not NACA 3413.
    The coefficients are on 1 m2, so `cl` is the lift area of the paper."""
    module, d = craft_module("day2019_moth"), data("day2019_moth")
    plain = hs.load(str(CRAFTS / "day2019_moth.py")).craft
    section = hs.Airfoil.from_points("Bladerider drawn", d["section_xy"])
    foil, strut = plain.parts
    assert isinstance(foil, hs.Foil) and isinstance(strut, hs.Strut)
    foil = replace(foil, sections=tuple(replace(s, airfoil=section) for s in foil.sections))
    craft = hs.Craft("day2019", axes=hs.Axes.BODY, body=plain.body,
                     parts=[foil, replace(strut, ends_on={"last": foil})])
    deep = DAY_DEPTHS_M[0]
    points = [(speed, 0.0, flap, depth) for speed in (3.0, 3.5, 4.0, 4.5) for flap in (0.0, 6.0)
              for depth in DAY_DEPTHS_M]
    points += [(speed, alpha, 0.0, deep) for speed in (3.5, 4.5)
               for alpha in (1.0, 2.0, 3.0, 4.0, 5.0, 6.0)]
    points += [(speed, alpha, flap, deep) for speed in (4.0, 4.5) for alpha in (0.0, 2.0, 4.0, 6.0)
               for flap in (-6.0, -3.0, 0.0, 3.0, 6.0)]
    return Case(craft, 1.0, module.MEAN_CHORD_M, 1.0e-6, tuple(
        Condition(speed, alpha, depth, flap_deg=flap)
        for speed, alpha, flap, depth in dict.fromkeys(points)), chordwise=8, strips=32)


def martinezbarbera2025() -> Case:
    """The typed kitefoil at each tank row; the depth is that of the body origin."""
    import built_crafts

    deep, shallow = data("martinezbarbera2025_deep"), data("martinezbarbera2025_shallow")
    chord = deep["mean_chord_m"]
    rows = [(r["speed_ms"], r["alpha_deg"], deep["submergence_h_over_c"]) for r in deep["rows"]]
    rows += [(r["speed_ms"], r["alpha_deg"], r["h_c"]) for r in shallow["rows"]]
    return Case(built_crafts.typed_project("kitefoil").craft, deep["reference_area_m2"], chord,
                deep["water"]["viscosity_m2s"], tuple(
                    Condition(speed, alpha, h_c * chord) for speed, alpha, h_c in rows))


def morch1992(spacing_m: float | None, front_deg: float) -> Case:
    module = craft_module("morch_tandem")
    d = data("morch1992_tandem")
    craft, _ = module.tandem(spacing_m, front_deg, 2.0, 3.45)
    return Case(craft, module.SPAN_M * module.CHORD_M, module.CHORD_M, 1.0e-6, tuple(
        Condition(p["speed_ms"], 0.0, p["h_m"]) for p in d["panels"].values()),
        chordwise=4, strips=16)


def wilson1983_calm() -> Case:
    d = data("wilson1983_calm")
    chord, span = d["chord_m"], d["span_m"]
    speed = d["chord_froude"] * math.sqrt(G * chord)
    section = _section("NACA 64A010", d)
    craft = _wing("wilson1983", [hs.Section((0.25 * chord, y, 0.0), chord, section)
                                 for y in (-0.5 * span, 0.5 * span)])
    return Case(craft, chord * span, chord, speed * chord / d["reynolds"], tuple(
        Condition(speed, alpha, d["depth_c"] * chord) for alpha in (0.0, 2.0, 4.0, 5.0)))


def jacobs1936() -> Case:
    """At the effective Reynolds number of the tunnel; the speed is free (coefficients only)."""
    d = data("jacobs1936_23012")
    chord, span, speed = d["chord_m"], d["span_m"], 10.0
    section = _naca23012()
    craft = _wing("jacobs1936", [hs.Section((0.25 * chord, y, 0.0), chord, section)
                                 for y in (-0.5 * span, 0.5 * span)])
    return Case(craft, chord * span, chord, speed * chord / d["reynolds_effective"], tuple(
        Condition(speed, alpha) for alpha in JACOBS_ALPHA_DEG))


def _naca23012(stations: int = 81) -> hs.Airfoil:
    """NACA 23012 from its definition (`jacobs1936` is NACA Report 530; the mean line 230:
    m = 0.2025, k1 = 15.957, and the 4-digit thickness law, open trailing edge)."""
    m, k1, t = 0.2025, 15.957, 0.12
    upper, lower = [], []
    for i in range(stations):
        x = 0.5 * (1.0 - math.cos(math.pi * i / (stations - 1)))
        if x < m:
            y = k1 / 6.0 * (x**3 - 3.0 * m * x**2 + m**2 * (3.0 - m) * x)
            slope = k1 / 6.0 * (3.0 * x**2 - 6.0 * m * x + m**2 * (3.0 - m))
        else:
            y, slope = k1 * m**3 / 6.0 * (1.0 - x), -k1 * m**3 / 6.0
        half = 5.0 * t * (0.2969 * math.sqrt(x) - 0.1260 * x - 0.3516 * x**2 + 0.2843 * x**3
                          - 0.1015 * x**4)
        a = math.atan(slope)
        upper.append((x - half * math.sin(a), y + half * math.cos(a)))
        lower.append((x + half * math.sin(a), y - half * math.cos(a)))
    return hs.Airfoil.from_points("NACA 23012", [*reversed(upper), *lower[1:]])


def weber1951() -> Case:
    """The wing of `weber_brebner.json`: 45 deg of sweep, constant chord, RAE 101."""
    d = data("weber_brebner")
    g = d["geometry"]
    span, speed = g["span_m"], 10.0
    chord = span / g["aspect_ratio"]
    section = _section("RAE 101 12 %", data("rae101_section"))
    aft = math.tan(math.radians(g["sweep_deg"]))
    craft = _wing("weber1951", [hs.Section((0.25 * chord - abs(y) * aft, y, 0.0), chord, section)
                                for y in (-0.5 * span, 0.0, 0.5 * span)])
    return Case(craft, chord * span, chord, speed * chord / 1.7e6, tuple(
        Condition(speed, alpha) for alpha in d["angles_deg"]), chordwise=8, strips=32)


def kramer2018() -> Case:
    d = data("kramer2018_free_surface")
    mean, taper = d["mean_chord_m"], d["taper"]
    root = 2.0 * mean / (1.0 + taper)
    span = d["aspect_ratio"] * mean
    section = _section("LS(1)-0417", d)
    craft = _wing("kramer2018", [hs.Section((0.25 * c, y, 0.0), c, section) for y, c in (
        (-0.5 * span, taper * root), (0.0, root), (0.5 * span, taper * root))])
    points = []
    for row in d["cases"]:
        depth = row["depth_c"] * mean
        speed = row["froude_h"] * math.sqrt(G * depth)
        points += [Condition(speed, a, h) for h in (depth, None) for a in KRAMER_ALPHA_DEG]
    return Case(craft, mean * span, mean, d["viscosity_m2s"], tuple(points))


def perali2024() -> Case:
    """The body origin is the leading edge at mid-span (the point of `h`). The anhedral is a
    parabola with the tip at the angle of Table 1, and the twist is linear: the paper does not
    give the two curves (cost: the comparison takes the ratio to the deepest case)."""
    d = data("perali2024_front_wing")
    chord, half = d["chord_m"], 0.5 * d["span_m"]
    drop = half * math.tan(math.radians(d["anhedral_deg"]))
    section = _section("H105", d)
    right = [(p["eta"], -p["le_c0"] * chord, p["chord_c0"] * chord) for p in d["planform"]]
    points = [(-eta, x, c) for eta, x, c in right] + right[-2::-1]
    craft = _wing("perali2024", [hs.Section(
        (x, eta * half, drop * eta**2), c, section,
        math.radians(d["rake_deg"] + abs(eta) * d["twist_deg"])) for eta, x, c in points])
    area = sum(0.5 * (a[2] + b[2]) * (b[0] - a[0]) * half
               for a, b in itertools.pairwise(points))
    speed = d["chord_froude"] * math.sqrt(G * chord)
    return Case(craft, area, chord, d["viscosity_m2s"], tuple(
        Condition(speed, 0.0, h * chord, roll_deg=d["heel_deg"]) for h in d["depth_c"]))


def beaver2009(foil: str) -> Case:
    """One T-foil of `beaver2009`, without its strut (no lift at zero sideslip). The zero of the
    pitch angle of the test is not known, so the conditions are a grid of incidence, flap and
    depth: the page finds the pitch shift and reads the grid between its points. The body origin
    is the quarter chord of the root (the point of the depth). One hinge for the whole flap, from
    its area fraction (the hinge line of the drawing is straight, and the chord is not constant).
    The coefficients are on the printed area."""
    d = data("beaver2009_tfoils")
    f = d["foils"][foil]
    half, planform = 0.5 * f["span_in"] * INCH, f["planform"]
    section = _section(f"{foil} drawn", f)
    x0 = 0.25 * planform[0]["chord_in"] * INCH
    right = [hs.Section((x0 - p["le_aft_in"] * INCH, p["eta"] * half, 0.0),
                        p["chord_in"] * INCH, section) for p in planform]
    left = [hs.Section((s.le_m[0], -s.le_m[1], 0.0), s.chord_m, section) for s in right[:0:-1]]
    flapped = "flap_area_fraction" in f
    flaps = (hs.Flap("flap", 1.0 - f["flap_area_fraction"], limits_deg=(-15, 15)),
             ) if flapped else ()
    craft = hs.Craft(f"beaver2009_{foil}", axes=hs.Axes.BODY,
                     parts=[hs.Foil("wing", sections=(*left, *right), flaps=flaps)],
                     body=hs.Body(10.0, cg_m=(0.0, 0.0, 0.0), gyradius_m=(0.5, 0.5, 0.5)))
    area = f["area_in2"] * INCH**2
    points = [(a, h, 18.0) for h in (BEAVER_FLAP_DEG if flapped else (0.0,))
              for a in BEAVER_ALPHA_DEG]
    points += [(a, h, depth) for depth in (6.0, 12.0, 24.0)
               for h in ((-5.0, 0.0) if flapped else (0.0,)) for a in BEAVER_ALPHA_DEG[2:]]
    return Case(craft, area, area / (2.0 * half), f["viscosity_m2s"], tuple(
        Condition(20.05 * FPS, a, depth * INCH, flap_deg=h) for a, h, depth in points),
        density_kgm3=d["density_kgm3"], chordwise=8, strips=32)


BEAVER_FOILS = ("vendor2_rudder", "hungry_beaver_daggerboard", "vendor2_daggerboard")
CASES: dict[str, Callable[[], Case]] = {
    "wadlin1955_ar4": wadlin_ar4, "wadlin1955_ar10": wadlin_ar10, "day2019": day2019,
    "martinezbarbera2025": martinezbarbera2025, "wilson1983_calm": wilson1983_calm,
    "jacobs1936": jacobs1936, "weber1951": weber1951, "kramer2018": kramer2018,
    "perali2024": perali2024,
    **{f"beaver2009_{foil}": functools.partial(beaver2009, foil) for foil in BEAVER_FOILS},
}
"""The cases of one craft. `morch1992` has one craft for each spacing and front angle: the LL
runner makes them; the HS values are check M2 of `free_surface.json`."""


def speeds(case: Case) -> list[float]:
    return sorted({c.speed_ms for c in case.conditions})
