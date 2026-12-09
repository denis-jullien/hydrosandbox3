"""The tandem foils of configuration I of `morch1992` (via `walree1999` section 3.4): the test
crafts of check M2 of the free-surface design (section 8). `scripts/validate_free_surface.py`
(part `m2`) calls `tandem` (a function, not a craft file for `hs.load`: the spacing and the foil
angles change from case to case).

Axes: the body axes. x forward, y to starboard, z down, metres.

The numbers and their source (`morch1992` Tables 2.6.1 and 2.6.2, `walree1999` md line 2558; the
data file `tests/validation/data/morch1992_tandem.json`):
- Two equal rectangular foils, span 0.814 m (semispan 0.407 m), chord 0.100 m; the aft tip in the
  plane of the forward tip; the aft foil 2 deg, the forward foil 0 or 4 deg.
- The camber (NACA a = 0.8 mod mean line, f/c 0.025, theoretical zero lift -2.90 deg) is an
  equivalent incidence (`walree1999` section 5.1: valid for the lift of a linear method only): the
  section is NACA 0008 and each foil is turned by its angle plus 2.90 deg (the twist of its
  sections, about the leading edge). Cost if wrong: the lift ratios read the lift of the forward
  foil; an error of the zero-lift angle of 0.6 deg (the measured -3.5 deg) changes the lift of
  the forward foil by about 10 to 20 %.
- The three struts of the model are not in the craft (no source for the place of the
  balance; cost: the strut wakes and the strut waves are not in the ratios).
- The aft foil: leading edge at x = 0, quarter chord at x = -0.025 m; the forward foil
  `spacing_m` ahead. Both foils at z = 0: the depth is `-height` of the pose.
"""

import math

import hydrosandbox as hs

SPAN_M = 0.814
CHORD_M = 0.100
ZERO_LIFT_DEG = -2.90


def _foil(name: str, x_le: float, angle_deg: float) -> hs.Foil:
    twist = math.radians(angle_deg - ZERO_LIFT_DEG)
    section = hs.Airfoil.naca4("0008")
    return hs.Foil(name, sections=tuple(
        hs.Section((x_le, y, 0.0), CHORD_M, section, twist) for y in (-0.5 * SPAN_M, 0.5 * SPAN_M)))


def tandem(spacing_m: float | None, front_deg: float, aft_deg: float, speed_ms: float,
           chordwise: int = 4, strips: int = 16) -> tuple[hs.Craft, hs.Solve]:
    """The craft (the aft foil alone with `spacing_m` None) and its solve (lattice lift, no
    tables, `chordwise` rings and `strips` strips on each foil, a time step of one ring chord at
    `speed_ms`)."""
    parts = [_foil("aft", 0.0, aft_deg)]
    if spacing_m is not None:
        parts.append(_foil("front", spacing_m, front_deg))
    craft = hs.Craft("morch_tandem", axes=hs.Axes.BODY, parts=parts,
                     body=hs.Body(10.0, cg_m=(0.0, 0.0, 0.0), gyradius_m=(0.3, 0.3, 0.3)))
    solve = hs.Solve(dt_s=CHORD_M / (chordwise * speed_ms), reference_speed_ms=speed_ms,
                     speed_range_ms=(0.95 * speed_ms, 1.05 * speed_ms),
                     parts={p.name: hs.PartMesh(chordwise, least_strips=strips) for p in parts},
                     density_kgm3=1000.0, viscosity_m2s=1.0e-6, lift="lattice")
    return craft, solve
