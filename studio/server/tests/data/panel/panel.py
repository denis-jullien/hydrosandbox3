"""The panel wing of `tests/panel_wing.py` (`panel_craft()`, `panel_solve()`) as a craft file, for
the tests of the server: a flat wing with two moving panels. Plain values of the tests, no
source."""

import hydrosandbox as hs

AF = hs.Airfoil.naca4("0012")


def craft(p):
    panel_p = hs.MovingPanel("panel_p", 0.25, sections=(0, 1), limits_deg=(-20.0, 20.0))
    panel_s = hs.MovingPanel("panel_s", 0.25, sections=(2, 3), limits_deg=(-20.0, 20.0))
    wing = hs.Foil("wing", sections=tuple(hs.Section((0.05, y, 0.0), 0.2, AF)
                                          for y in (-1.0, -0.4, 0.4, 1.0)),
                   panels=(panel_p, panel_s))
    body = hs.Body(mass_kg=70.0, cg_m=(0.0, 0.0, 0.0), gyradius_m=(0.5, 0.6, 0.7))
    return hs.Craft("panel_wing", [wing], body=body, axes=hs.Axes.BODY,
                    actuators=[hs.FirstOrder("servo_p", panel_p, 0.02),
                               hs.FirstOrder("servo_s", panel_s, 0.02)])


def solve(p):
    part = hs.PartMesh(chordwise=4, max_ring_aspect=2.0 * (1.0 + 1e-9), tip_inset=0.0,
                       least_strips=1)
    return hs.Solve(dt_s=0.2 / 24.0, reference_speed_ms=6.0,
                    speed_range_ms=(6.0 * (1.0 - 1e-6), 6.0 * (1.0 + 1e-6)),
                    parts={"wing": part}, engine="reference")
