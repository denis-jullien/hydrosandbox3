"""The smallest craft: a body and one foil. The first craft of the guide `docs/write-a-craft.md`.
It is not a real boat: its numbers are plain values made for the guide.

Axes of this file: the body axes. x forward, y to starboard, z down, metres.
"""

import hydrosandbox as hs


def craft(p: hs.Params) -> hs.Craft:
    """The craft: a foil of two sections, from port to starboard, 0.5 m below the origin."""
    del p
    naca = hs.Airfoil.naca4("4412")
    wing = hs.Foil("wing", sections=(hs.Section((0.0, -0.4, 0.5), 0.12, naca),
                                     hs.Section((0.0, 0.4, 0.5), 0.12, naca)))
    return hs.Craft("smallest", axes=hs.Axes.BODY, parts=[wing],
                    body=hs.Body(20.0, cg_m=(0.0, 0.0, 0.0), gyradius_m=(0.3, 0.5, 0.5)))


def solve(p: hs.Params) -> hs.Solve:
    """The settings of the solve: a time step of 5 ms, 6 m/s, from 4 to 8 m/s."""
    del p
    return hs.Solve(dt_s=0.005, reference_speed_ms=6.0, speed_range_ms=(4.0, 8.0))
