"""A craft whose params file gives a mass outside the range of the parameter (guide
`docs/write-a-craft.md`). This file has a mistake on purpose: section 15 of the guide.
The craft file is right; the set in use of `too_heavy.params.json` is not.

Axes of this file: the body axes. x forward, y to starboard, z down, metres.
"""

import hydrosandbox as hs

NACA = hs.Airfoil.naca4("0012")


def craft(p: hs.Params) -> hs.Craft:
    """One foil. `p` gives the mass of the body, from 15 to 30 kg."""
    mass_kg = p.number("mass_kg", 20.0, low=15.0, high=30.0)
    wing = hs.Foil("wing", sections=(hs.Section((0.0, -0.4, 0.5), 0.12, NACA),
                                     hs.Section((0.0, 0.4, 0.5), 0.12, NACA)))
    return hs.Craft("too_heavy", axes=hs.Axes.BODY, parts=[wing],
                    body=hs.Body(mass_kg, cg_m=(0.0, 0.0, 0.0), gyradius_m=(0.3, 0.5, 0.5)))
