"""The boat of the guide `docs/write-a-craft.md`: a small foiling boat with a front foil on two
struts, and an aft unit (a rudder, an elevator and a propeller) that turns and rakes. It is not
a real boat: its masses, spans and sections are plain values made for the guide.

Axes of this file: the body axes. x forward, y to starboard, z down, metres. The origin is the
body origin.
"""

import hydrosandbox as hs

NACA = hs.Airfoil.naca4("0012")


def craft(p: hs.Params) -> hs.Craft:
    """The boat. `p` gives one parameter: the mass of the body."""
    mass_kg = p.number("mass_kg", 30.0, low=25.0, high=40.0)

    # The front foil, from port to starboard, with a flap on its whole span.
    flap = hs.Flap("flap", 0.75, limits_deg=(-10, 10))  # the hinge at 75 % of the chord
    front_foil = hs.Foil("front_foil", flaps=(flap,),
                         sections=(hs.Section((0.05, -0.5, 0.6), 0.12, NACA),
                                   hs.Section((0.05, 0.5, 0.6), 0.12, NACA)))
    # The starboard strut stands on the front foil. The port strut is its reflection.
    strut_stbd = hs.Strut("strut_stbd", ends_on={"last": front_foil},
                          sections=(hs.Section((0.06, 0.3, 0.0), 0.08, NACA),
                                    hs.Section((0.06, 0.3, 0.6), 0.08, NACA)))
    strut_port = hs.reflected(strut_stbd, name="strut_port")

    # The aft unit: a yaw joint that carries a rake joint. The rudder, the elevator and the
    # propeller are on the rake joint.
    yaw = hs.Joint("yaw", at_m=(-0.8, 0.0, 0.0), axis=(0.0, 0.0, 1.0), limits_deg=(-20, 20))
    rake = hs.Joint("rake", at_m=(-0.8, 0.0, 0.05), axis=(0.0, 1.0, 0.0), limits_deg=(-5, 5),
                    parent=yaw)
    elevator = hs.Foil("elevator", on=rake,
                       sections=(hs.Section((-0.82, -0.25, 0.6), 0.07, NACA),
                                 hs.Section((-0.82, 0.25, 0.6), 0.07, NACA)))
    rudder = hs.Strut("rudder", on=rake, ends_on={"last": elevator},
                      sections=(hs.Section((-0.8, 0.0, 0.05), 0.06, NACA),
                                hs.Section((-0.8, 0.0, 0.6), 0.06, NACA)))
    prop = hs.Propeller("prop", position_m=(-0.8, 0.0, 0.5), diameter_m=0.1,
                        limits_revps=(0, 80), on=rake)

    # A battery on a fixed tray.
    tray = hs.Mount("tray", at_m=(0.2, 0.0, -0.1))
    battery = hs.PointMass("battery", 4.0, position_m=(0.2, 0.0, -0.1), on=tray)

    return hs.Craft(
        "boat",
        axes=hs.Axes.BODY,
        body=hs.Body(mass_kg, cg_m=(-0.1, 0.0, -0.2), gyradius_m=(0.3, 0.6, 0.6)),
        parts=[front_foil, strut_stbd, strut_port, elevator, rudder, prop, battery],
        # The yaw joint and the flap move with a first-order lag. The rake joint and the
        # propeller have no actuator: each follows its command at once.
        actuators=[hs.FirstOrder("helm", drives=yaw, time_constant_s=0.05),
                   hs.FirstOrder("flap_drive", drives=flap, time_constant_s=0.05)],
    )


def solve(p: hs.Params) -> hs.Solve:
    """The settings that the boat is solved with: a time step of 5 ms, 6 m/s, from 4 to 8 m/s.
    No drag tables (`tables=None`): the trim has no section drag. The engine is the default, the
    GPU."""
    del p
    return hs.Solve(dt_s=0.005, reference_speed_ms=6.0, speed_range_ms=(4.0, 8.0), tables=None)
