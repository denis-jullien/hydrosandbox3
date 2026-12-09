"""The rectangular hydrofoil of aspect ratio 4 of `wadlin1955` (NACA Report 1232): the test craft
of check M1 of the free-surface design (section 8). `scripts/validate_free_surface.py` (part `m1`)
loads it with `hs.load`. It is not a boat: it is for captive cases only.

Axes of this file: the body axes. x forward, y to starboard, z down, metres.

The numbers and their source (`wadlin1955`, DESCRIPTION OF MODELS; the data file
`tests/validation/data/wadlin1955_ar4.json` keeps the same values):
- The chord is 8 inches (0.2032 m) and the span is 32 inches (0.8128 m, Fig. 3 "Hydrofoil
  (8.00 X 32.00)"). Rectangular, no twist.
- The section is NACA 64A412 of Table I, the same as the foil of aspect ratio 10: this file
  takes the airfoil of `wadlin_ar10.py`.
- The sting, the fairing and the strut of the model are not in the craft: the report takes
  their tares out of its data (APPARATUS AND PROCEDURE).
- The quarter-chord point is the body origin. The depth of `wadlin1955` is the depth of the
  quarter-chord point on the chord line, so the depth is `-height` of the pose at each pitch.
- The body is not of the model: a captive case does not read it. Its numbers are plain values.
"""

import importlib.util
from pathlib import Path

import hydrosandbox as hs

_SPEC = importlib.util.spec_from_file_location("wadlin_ar10", Path(__file__).with_name("wadlin_ar10.py"))
assert _SPEC is not None and _SPEC.loader is not None
_AR10 = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(_AR10)

CHORD_M = _AR10.CHORD_M
SPAN_M = 4.0 * CHORD_M
CHORDWISE = 6
"""Rings along the chord: the count of `wadlin_ar10.py`. No source (see there)."""
LEAST_STRIPS = 24
"""Strips along the span. No source: about 1.5 times the 16 of `walree1999` section 5.1 for an
aspect ratio of 6. Cost if wrong: a slope error of the size of the mesh change; the slope ratio
of check M1 takes most of it out."""


def craft(p: hs.Params) -> hs.Craft:
    """The foil: two sections, leading edge 0.25 chord ahead of the quarter-chord point (the
    body origin)."""
    del p
    section = _AR10.airfoil()
    x_le = 0.25 * CHORD_M
    foil = hs.Foil("hydrofoil", sections=(
        hs.Section((x_le, -0.5 * SPAN_M, 0.0), CHORD_M, section),
        hs.Section((x_le, 0.5 * SPAN_M, 0.0), CHORD_M, section)))
    return hs.Craft("wadlin_ar4", axes=hs.Axes.BODY, parts=[foil],
                    body=hs.Body(10.0, cg_m=(0.0, 0.0, 0.0), gyradius_m=(0.3, 0.1, 0.3)))


def solve(p: hs.Params) -> hs.Solve:
    """The solve at 25 fps (7.62 m/s, the middle speed of Fig. 15(e)) with the water of tank
    no. 2 at 70 F (wadlin1955: rho 1.966 slugs/cu ft, nu 1.15e-5 ft2/s). The lattice lift (no
    section table: check M1 compares slope ratios). Part `m1` sets the reference speed, the time
    step and the free surface for each case."""
    del p
    speed = 25.0 * 0.3048
    return hs.Solve(
        dt_s=CHORD_M / (CHORDWISE * speed), reference_speed_ms=speed,
        speed_range_ms=(0.95 * speed, 1.05 * speed),
        parts={"hydrofoil": hs.PartMesh(CHORDWISE, least_strips=LEAST_STRIPS)},
        density_kgm3=1.966 * 515.378818, viscosity_m2s=1.15e-5 * 0.3048 ** 2, lift="lattice")
