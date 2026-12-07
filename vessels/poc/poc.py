"""The POC front foil: a craft with the front foil only. `hs.load` reads it:

    loaded = hs.load("vessels/poc/poc.py")   # loaded.craft, loaded.solve, loaded.params

This craft is for the 2-D RANS checks of the flap hinge moment (`hydrosandbox-cfd`). It has the
two front wings and nothing else: no struts, no aft foil, no hull (Denis, 2026-12-06).

Axes of this file: the axes of the Gomboc project of the boat, as in `vessels/minipoc/minipoc.py`.
x forward from the transom, y to port, z up from the base line, metres. The geometry comes from
the `.foil` file as it is.

Which foil file: the beam version B of the Gomboc project (`VPP/Configurations/BeamVersion/M.bic`
:5 and :32, pattern `26061*front_B.foil`) reads `260617_lowermain_front_B.foil`. The default
configuration of the project reads the beam version C (`boatspec_configs.js:61`, `:69`); Denis
chose this file. The beam B numbers are used below.

The source of each number is in a comment. `Parameters.bic:N`, `FrontFoil2Flap.bic:N`,
`APTargets.bic:N`, `TO_20kt.bic:N`, `boatspec_configs.js:N`: line N of that file of the Gomboc
project of the POC (`poc_sim`, folder `GombocRoot`).
"""

import hydrosandbox as hs

AXES = hs.Axes(forward="+x", starboard="-y", down="-z")
FRONT = "assets/260617_lowermain_front_B.foil"
KNOT_MS = 1852.0 / 3600.0
"""One knot in m/s (the Gomboc project writes `*1852/3600`, `TO_20kt.bic`, `Constant.bic:7`)."""
BEAM_B_M = 5.057625
"""The centreline beam of the version B (`boatspec_configs.js:72`)."""


LE_LENGTH_M = {"WingIBPort": 1.44486, "WingOBPort": 1.86814,
               "WingIBStbd": 1.441821, "WingOBStbd": 1.874179}
"""The length of the leading-edge line of each wing element in the `.foil` file, m (read from
the loader: the largest span that it accepts, six digits). The file is not symmetric."""


def craft(p: hs.Params) -> hs.Craft:
    """`p` gives the parameters: a name, a value and a range. The value is the value written
    here, or a value of `poc.params.json` or of `hs.load(..., params=)`."""
    incidence_deg = p.number("incidence_deg", 2, low=-5, high=5)  # FrontFoil2Flap.bic:98

    # The flap covers the whole of the four elements, one flap for each side. In the Gomboc file
    # the two angles of each element are equal (`PortWingFlapVec`, `StbdWingFlapVec`,
    # FrontFoil2Flap.bic:95-96), so the flap angle is the same on the whole element, whatever the
    # stops are. The stops are [0, 1.365] m (OB) and [0, 2.4525] m (IB) (FrontFoil2Flap.bic:8-9,
    # 150-165; the IB value is marked "TODO"). They are not the flap span: the IB stop is longer
    # than the element and the OB stop is shorter than it. So the flap span here is the leading-
    # edge length of each element in the `.foil` file (`LE_LENGTH_M`). The hinge is that of the
    # file.
    flaps = tuple(
        hs.Flap(f"flap_{side.lower()}", limits_deg=(-10, 15),     # FrontFoil2Flap.bic:93-94
                span_m={name: (0, LE_LENGTH_M[name])
                        for name in (f"WingIB{side}", f"WingOB{side}")})
        for side in ("Port", "Stbd"))
    # The port strut reference point of the front foil: Parameters.bic:108-110. The y value is
    # half of the beam B, less 0.237 m (Parameters.bic:109).
    file = hs.FoilFile(FRONT, at_m=(6.285, BEAM_B_M / 2 - 0.237, 0.075))
    front = file.foil("front_foil", incidence_deg=incidence_deg, flaps=flaps,
                      elements=("WingOBPort", "WingIBPort", "WingIBStbd", "WingOBStbd"))

    return hs.Craft(
        "poc",
        axes=AXES,
        # A placeholder body: the craft has the front foil only, so it has no mass, no centre of
        # gravity and no inertia of the boat. The values are those of the tail crafts of
        # `tests/validation/flap_hinge_tails.py`. Do not read a flight result from this craft.
        body=hs.Body(mass_kg=1.0, cg_m=(0.0, 0.0, 0.0),
                     inertia_cg_kgm2=((1.0, 0.0, 0.0), (0.0, 1.0, 0.0), (0.0, 0.0, 1.0))),
        parts=[front],
        actuators=[hs.FirstOrder(flap.name, drives=flap, time_constant_s=0.05)
                   for flap in front.flaps],      # no source found: as `vessels/minipoc/minipoc.py`
    )


def solve(p: hs.Params) -> hs.Solve:
    """The settings that this boat is solved with by default. Not a part of the craft."""
    return hs.Solve(
        # No source found: the step of `vessels/minipoc/minipoc.py`. This craft is for the section
        # tables; a flight solve of it is not meant.
        dt_s=0.005,
        reference_speed_ms=20 * KNOT_MS,    # SOG start value 20 kt, TO_20kt.bic:17
        # The target speed of the project: SOG from 4 to 35 kt (APTargets.bic:30; TO_20kt.bic:17
        # gives 0 to 35 kt).
        speed_range_ms=(4 * KNOT_MS, 35 * KNOT_MS),
        tables="kept")                 # the drag tables of the store
