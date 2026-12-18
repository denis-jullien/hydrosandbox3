"""A small craft for the tests of the scene (a copy of the craft of the studio server tests),
in body axes: +x forward, +y starboard, +z down, metres. One of each kind of thing, and one free
strut end near the wing (the junction warning of the mesh)."""

import math

import hydrosandbox as hs

NACA = hs.Airfoil.naca4("0012")


def craft(p: hs.Params) -> hs.Craft:
    mass_kg = p.number("mass_kg", 12.0, low=8, high=20)
    twist_deg = p.number("twist_deg", 0.0, low=-3, high=3)

    rake = hs.Joint("rake", (0.0, 0.0, 0.3), (0.0, 1.0, 0.0), limits_deg=(-5.0, 5.0))
    flap = hs.Flap("flap", 0.75, limits_deg=(-10.0, 10.0), eta=(0.6, 1.0))
    wing = hs.Foil(
        "wing",
        sections=(hs.Section((0.06, -0.5, 0.6), 0.12, NACA),
                  hs.Section((0.06, 0.0, 0.6), 0.12, NACA, math.radians(twist_deg)),
                  hs.Section((0.06, 0.5, 0.6), 0.12, NACA)),
        flaps=(flap,), on=rake)
    strut = hs.Strut("strut", sections=(hs.Section((0.04, 0.0, 0.0), 0.08, NACA),
                                        hs.Section((0.04, 0.0, 0.6), 0.08, NACA)),
                     on=rake, ends_on={"last": wing})
    # Its last end is 1 mm above the wing and is not declared: a free tip near the wing.
    stay = hs.Strut("stay", sections=(hs.Section((0.03, 0.3, 0.2), 0.06, NACA),
                                      hs.Section((0.03, 0.3, 0.599), 0.06, NACA)), on=rake)
    pod = hs.Pod("pod", nose_m=(0.25, 0.0, 0.7),
                 stations=((0.0, 0.01), (0.1, 0.03), (0.3, 0.03), (0.4, 0.005)))
    prop = hs.Propeller("prop", (-0.16, 0.0, 0.7), 0.08, limits_revps=(0.0, 80.0))
    ballast = hs.PointMass("ballast", 2.0, (0.1, 0.0, -0.2))
    radar = hs.HeightRadar("radar", (0.5, 0.0, -0.1))
    return hs.Craft(
        "small",
        [wing, strut, stay, pod, prop, ballast, radar],
        axes=hs.Axes.BODY,
        body=hs.Body(mass_kg, (0.0, 0.0, -0.1), gyradius_m=(0.3, 0.5, 0.5)),
        actuators=[hs.FirstOrder("rake", rake, 0.05)],
        references=[hs.Reference("hull.stl", measure=False)])


def solve(p: hs.Params) -> hs.Solve:
    return hs.Solve(dt_s=0.005, reference_speed_ms=6.0, speed_range_ms=(4.0, 10.0))
