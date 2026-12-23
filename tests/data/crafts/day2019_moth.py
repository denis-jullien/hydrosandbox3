"""The Moth T-foil (Bladerider main foil) of `day2019`: the test craft of check M3 of the
free-surface design (section 8). `scripts/validate_free_surface.py` (part `m3`) loads it with
`hs.load`. It is not a boat: it is for captive cases only.

Axes of this file: the body axes. x forward, y to starboard, z down, metres.

The numbers and their source (`day2019` Table 1; the data file
`tests/validation/data/day2019_moth.json` keeps the same values):
- Horizontal foil: span 0.988 m, root chord 0.125 m (extrapolated in the paper), chord 0.045 m at
  90 % of the half span, mean chord 0.095 m, flap 35 % of the chord (hinge at 0.65 chord) over
  the whole span.
- Section of the horizontal foil: the drawing of the paper (Fig. 2), `section_xy` of the data file.
  Its largest camber is 3.2 % at 67 % of the chord; its t/c is 12.8 %.
- Vertical foil (the strut): span 1.0 m, chord 0.118 m at the foil and 0.1135 m at the top.
- Estimates with no source (cost if wrong: an error of the lift area of the size of the
  planform error; check M3 is a record and compares the ratios shallow / deep):
  - the planform between the stations: chords 0.125, 0.1133, 0.045 and 0.030 m at 0, 50, 90 and
    100 % of the half span, linear between them; the 0.1133 m at 50 % makes the mean chord 0.095 m
    with the tip chord 0.030 m (estimate);
  - no sweep: the quarter-chord line of the foil is straight along y; no dihedral; no twist;
  - the strut: NACA 0015 for "NACA 66012 scaled to 14.5 %"; its leading edge line over the
    leading edge of the root of the foil.
- The body origin is the quarter-chord point of the root of the foil. The immersion of
  `day2019` is taken as the depth of that point (`-height` of the pose at pitch 0).
- The body is not of the model: a captive case does not read it. Its numbers are plain values.
"""

import json
from pathlib import Path

import hydrosandbox as hs

DATA = Path(__file__).resolve().parents[2] / "validation" / "data" / "day2019_moth.json"
HALF_SPAN_M = 0.494
STATIONS = ((0.0, 0.125), (0.5, 0.1133), (0.9, 0.045), (1.0, 0.030))
"""(fraction of the half span, chord m)."""
STRUT_SPAN_M = 1.0
STRUT_CHORDS_M = (0.1135, 0.118)
"""(top, at the foil)."""
HINGE = 0.65
MEAN_CHORD_M = 0.095


def craft(p: hs.Params) -> hs.Craft:
    """The foil (7 sections, quarter-chord line on x = 0), its flap, and the strut that ends on
    the foil."""
    del p
    points = json.loads(DATA.read_text())["section_xy"]
    section = hs.Airfoil.from_points("Bladerider drawn", points)
    strut_section = hs.Airfoil.naca4("0015")
    sections = []
    for side in (-1.0, 1.0):
        for eta, chord in (STATIONS if side > 0 else tuple(reversed(STATIONS))):
            if side < 0 and eta == 0.0:
                continue
            sections.append(hs.Section((0.25 * chord, side * eta * HALF_SPAN_M, 0.0), chord, section))
    sections.sort(key=lambda s: s.le_m[1])
    foil = hs.Foil("foil", sections=tuple(sections),
                   flaps=(hs.Flap("flap", HINGE, limits_deg=(-15, 15)),))
    x_le = 0.25 * STATIONS[0][1]
    strut = hs.Strut("strut", sections=(
        hs.Section((x_le, 0.0, -STRUT_SPAN_M), STRUT_CHORDS_M[0], strut_section),
        hs.Section((x_le, 0.0, 0.0), STRUT_CHORDS_M[1], strut_section)), ends_on={"last": foil})
    return hs.Craft("day2019_moth", axes=hs.Axes.BODY, parts=[foil, strut],
                    body=hs.Body(10.0, cg_m=(0.0, 0.0, 0.0), gyradius_m=(0.3, 0.3, 0.3)))


def solve(p: hs.Params) -> hs.Solve:
    """The solve at 4 m/s, fresh water (no source: `day2019` does not give the water; the lift
    area does not read the density). The lattice lift (no section table). Part `m3` sets the
    reference speed, the time step and the free surface for each case. The step-ratio gate is
    wide (0.2 to 5): the tip chord is a quarter of the root chord, and a captive case does not
    read the time step."""
    del p
    speed = 4.0
    return hs.Solve(
        dt_s=MEAN_CHORD_M / (4 * speed), reference_speed_ms=speed,
        speed_range_ms=(0.95 * speed, 1.05 * speed), step_ratio_limits=(0.2, 5.0),
        parts={"foil": hs.PartMesh(4, least_strips=24), "strut": hs.PartMesh(4, least_strips=16)},
        density_kgm3=1000.0, viscosity_m2s=1.0e-6, lift="lattice")
