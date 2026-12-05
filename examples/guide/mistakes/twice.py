"""A craft with two parts of one name, for the guide `docs/write-a-craft.md`.
This file has a mistake on purpose: section 15 of the guide.

Axes of this file: the body axes. x forward, y to starboard, z down, metres.
"""

import hydrosandbox as hs

NACA = hs.Airfoil.naca4("0012")


def craft(p: hs.Params) -> hs.Craft:
    """A front foil and an elevator. The elevator has the name of the front foil."""
    del p
    front = hs.Foil("wing", sections=(hs.Section((0.0, -0.4, 0.5), 0.12, NACA),
                                      hs.Section((0.0, 0.4, 0.5), 0.12, NACA)))
    elevator = hs.Foil("wing", sections=(hs.Section((-0.8, -0.2, 0.5), 0.07, NACA),
                                         hs.Section((-0.8, 0.2, 0.5), 0.07, NACA)))
    return hs.Craft("twice", axes=hs.Axes.BODY, parts=[front, elevator],
                    body=hs.Body(20.0, cg_m=(0.0, 0.0, 0.0), gyradius_m=(0.3, 0.5, 0.5)))


def solve(p: hs.Params) -> hs.Solve:
    """The settings of the solve: 5 ms, 6 m/s, from 4 to 8 m/s."""
    del p
    return hs.Solve(dt_s=0.005, reference_speed_ms=6.0, speed_range_ms=(4.0, 8.0))
