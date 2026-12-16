# tests/panel_wing.py  (shared by the tests of the moving panel)
"""A small typed wing with two moving panels, for the tests of `hs.MovingPanel`.

The wing "wing" is flat, with no twist: NACA 0012, chord 0.2 m, four sections at y = -1.0,
-0.4, 0.4 and 1.0 m, z = 0, the quarter chord at x = 0. The panel "panel_p" covers sections 0 to
1 and the panel "panel_s" sections 2 to 3. Each panel turns about its quarter chord and has a
travel of -20 to 20 degrees. The values are plain values for the tests, with no source.

- `flapped_tail=True`: a second foil "tail", 1 m aft of the wing, with one flap "tail_flap" on
  its whole span. The wing is the first part, so its panels come before the flap of the tail.
- `on_joint=True`: the wing is on the joint "tilt" about +y, at the quarter chord of the wing.

`panel_solve` gives the settings of `tests/lattice_hinge.flap_wing`: `chordwise` rings along
the chord, no tip inset, strips of at most 0.1 m, the step of one ring at `SPEED_MS`.

`tail_craft` is the panel wing with a tail with no flap (the craft of the marches), and
`formula_table` the section table of the NACA 0012 of the wing with no hinge.
"""

from __future__ import annotations

import dataclasses

from table_fixture import make_table

import hydrosandbox as hs

CHORD_M = 0.2
SPEED_MS = 6.0
PIVOT = 0.25
STRIP_M = 0.1
"""The largest strip width of `panel_solve`, m. No source: a setting of the tests."""

AF = hs.Airfoil.naca4("0012")
BODY = hs.Body(mass_kg=70.0, cg_m=(0.0, 0.0, 0.0),
               inertia_cg_kgm2=((20.0, 0.0, 0.0), (0.0, 35.0, 0.0), (0.0, 0.0, 35.0)))
WING_Y_M = (-1.0, -0.4, 0.4, 1.0)
LIMITS_DEG = (-20.0, 20.0)


def _section(x_m: float, y_m: float) -> hs.Section:
    return hs.Section((x_m, y_m, 0.0), CHORD_M, AF)


def panel_craft(*, flapped_tail: bool = False, on_joint: bool = False) -> hs.Craft:
    """The panel wing (module docstring), with a flapped tail and on a joint when asked."""
    tilt = (hs.Joint("tilt", (0.0, 0.0, 0.0), (0.0, 1.0, 0.0), limits_rad=(-0.35, 0.35))
            if on_joint else None)
    panel_p = hs.MovingPanel("panel_p", PIVOT, sections=(0, 1), limits_deg=LIMITS_DEG)
    panel_s = hs.MovingPanel("panel_s", PIVOT, sections=(2, 3), limits_deg=LIMITS_DEG)
    wing = hs.Foil("wing", sections=tuple(_section(PIVOT * CHORD_M, y) for y in WING_Y_M),
                   panels=(panel_p, panel_s), on=tilt)
    parts: list[hs.Part] = [wing]
    if flapped_tail:
        flap = hs.Flap("tail_flap", 0.7, limits_rad=(-0.35, 0.35))
        x = PIVOT * CHORD_M - 1.0
        parts.append(hs.Foil("tail", sections=(_section(x, -0.5), _section(x, 0.5)),
                             flaps=(flap,)))
    return hs.Craft("panel_wing", parts, body=BODY, axes=hs.Axes.BODY,
                    actuators=[hs.FirstOrder("servo_p", panel_p, 0.02),
                               hs.FirstOrder("servo_s", panel_s, 0.02)])


def panel_solve(chordwise: int = 4) -> hs.Solve:
    """The solve of the panel wing (module docstring): the `PartMesh` of the wing only. The tail
    of `flapped_tail=True` takes the default `PartMesh`."""
    aspect = STRIP_M / (CHORD_M / chordwise) * (1.0 + 1e-9)
    part = hs.PartMesh(chordwise=chordwise, max_ring_aspect=aspect, tip_inset=0.0,
                       least_strips=1)
    return hs.Solve(dt_s=CHORD_M / (chordwise * SPEED_MS), reference_speed_ms=SPEED_MS,
                    speed_range_ms=(SPEED_MS * (1.0 - 1e-6), SPEED_MS * (1.0 + 1e-6)),
                    parts={"wing": part})


def tail_craft() -> hs.Craft:
    """The panel wing with a tail of chord 0.2 m and span 1 m with no flap, 1 m aft: the pitch
    moment of the tail lets the trim solve the pitch and the panel command (a plain value of the
    test, no source)."""
    wing = panel_craft()
    x = PIVOT * CHORD_M - 1.0
    tail = hs.Foil("tail", sections=(hs.Section((x, -0.5, 0.0), CHORD_M, AF),
                                     hs.Section((x, 0.5, 0.0), CHORD_M, AF)))
    return hs.Craft("panel_tail", [*wing.parts, tail], body=BODY, axes=hs.Axes.BODY,
                    actuators=list(wing.actuators))


def formula_table() -> hs.SectionTable:
    """The formula table of `tests/baseline/crafts._formula_table` for the NACA 0012 of the wing
    (`tests/table_fixture.py` with no hinge)."""
    return dataclasses.replace(make_table(hinge=None), section=hs.section_id(AF), name=AF.name)
