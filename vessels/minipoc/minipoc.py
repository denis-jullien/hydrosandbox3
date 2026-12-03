"""The MiniPOC: a 2 m foiling catamaran, as one Python file. `hs.load` reads it:

    loaded = hs.load("vessels/minipoc/minipoc.py")   # loaded.craft, loaded.solve, loaded.params

Axes of this file: the axes of the CAD model and of the Gomboc project of the boat. x forward
from the transom, y to port, z up from the base line, metres. The origin is the origin of the
CAD model. The geometry comes from the two `.foil` files as they are.

The source of each number is in a comment:
- `Parameters.bic:N`, `FrontFoil2Flap.bic:N`, `AftFoil03.bic:N`, `Propeller01.bic:N`: line N of
  that file of the Gomboc project (`minipoc_sim`, folder `GombocRoot`).
- `physical.py:N`, `surfaces.py:N`: line N of `fcs_vessels/minipoc/` of the old plant
  (fcs-sandbox2, commit f465d47), as the `define.py` of before used them.
"""

import hydrosandbox as hs

AXES = hs.Axes(forward="+x", starboard="-y", down="-z")
FRONT = "assets/front_251017_v4.foil"
AFT = "assets/aft_251017_v5_5cm.foil"


def front_parts(file: hs.FoilFile, incidence_deg: float) -> tuple[hs.Foil, list[hs.Part]]:
    """The front foil and its two struts: the whole front file, both sides (ruling W2: the file
    is not symmetric)."""
    flaps = tuple(
        hs.Flap(f"flap_{side.lower()}", limits_deg=(-7, 15),     # FrontFoil2Flap.bic:92-93
                # The hinge: that of the file. The stops: FrontFoil2Flap.bic:8-9, 149-165,
                # from the inboard end of each element (ruling W10).
                span_m={f"WingIB{side}": (0, 0.327), f"WingOB{side}": (0, 0.182)})
        for side in ("Port", "Stbd"))
    wing = file.foil("front_foil", incidence_deg=incidence_deg, flaps=flaps,
                     elements=("WingOBPort", "WingIBPort", "WingIBStbd", "WingOBStbd"))
    return wing, [wing, file.strut("front_strut_port", "StrutPort", ends_on={"last": wing}),
                  file.strut("front_strut_stbd", "StrutStbd", ends_on={"last": wing})]


def aft_unit(side: str, y_m: float) -> tuple[list[hs.Part], hs.Joint, hs.Joint]:
    """A rudder with its elevator, on a yaw joint that carries a rake joint. The pivot is the
    origin of the aft file (XRud, YRud, ZRud: "rotation centre measured in Rhino",
    Parameters.bic:113-117). The two sides have one yaw axis: one command turns both rudders
    the same way."""
    file = hs.FoilFile(AFT, at_m=(0.084641, y_m, 0.066301))     # Parameters.bic:114, 117
    yaw = hs.Joint(f"yaw_{side}", at_m=file.at_m,
                   axis=(0.013361, 0.0, 0.154423),               # AftFoil03.bic:10
                   limits_deg=(-30, 30))                         # physical.py:56
    rake = hs.Joint(f"rake_{side}", parent=yaw, at_m=file.at_m,
                    axis=(0, -1, 0),                             # AftFoil03.bic:96
                    limits_deg=(-4, 10))                         # AftFoil03.bic:66
    elevator = file.foil(f"elevator_{side}", on=rake,
                         elements=("AftElevatorPort", "AftElevatorStbd"))
    return ([elevator,
             file.strut(f"rudder_{side}", "AftStrut", on=rake, ends_on={"last": elevator})],
            yaw, rake)


def drive(side: str, y_m: float) -> tuple[hs.Propeller, hs.Pod]:
    """A propeller with the pod that runs forward from it."""
    # K_T and K_Q = 10KQ / 10 (Propeller01.bic:92) from CFD; wake fraction 0 (physical.py:87).
    curve = hs.OpenWater.read("assets/minipoc_propeller_cfd_curves.csv", wake_fraction=0.0)
    prop = hs.Propeller(f"prop_{side}", position_m=(0.662, y_m, -0.29),  # Parameters.bic:121-123
                        diameter_m=0.1,                          # Propeller01.bic:83
                        open_water=curve, limits_revps=(0, 120))  # physical.py:88, assumed
    # The pod bulb (physical.py:110-111, there from the aft end): x from the nose, radius. The
    # nose is the propeller place plus the length of the pod (ruling W9).
    profile_m = ((0.0, 0.0063), (0.0314, 0.0229), (0.0629, 0.0273), (0.0943, 0.0275),
                 (0.1887, 0.0275), (0.283, 0.0275), (0.3145, 0.0268), (0.3459, 0.0208),
                 (0.3774, 0.0078))
    x, y, z = prop.position_m
    pod = hs.Pod(f"pod_{side}", nose_m=(x + profile_m[-1][0], y, z), stations=profile_m)
    return prop, pod


def craft(p: hs.Params) -> hs.Craft:
    """`p` gives the parameters: a name, a value and a range. In this stage the value is the
    value written here."""
    mass_kg = p.number("mass_kg", 55.54, low=45, high=75)       # Parameters.bic:17 BoatMass
    incidence_deg = p.number("incidence_deg", 2, low=-5, high=5)  # FrontFoil2Flap.bic:97

    front = hs.FoilFile(FRONT, at_m=(0.86759, 0.372125, 0.04861))  # Parameters.bic:109-111
    wing, parts = front_parts(front, incidence_deg)
    yaws: dict[str, hs.Joint] = {}
    rakes: dict[str, hs.Joint] = {}
    props: dict[str, hs.Propeller] = {}
    for side, sign in (("stbd", -1.0), ("port", 1.0)):
        unit, yaws[side], rakes[side] = aft_unit(side, sign * 0.381541)  # Parameters.bic:115
        props[side], pod = drive(side, sign * 0.249)            # Parameters.bic:122
        # The A121 radar, beam down: physical.py:119-120 gives body (0.9401, -0.145, -0.0669)
        # at the old body origin (0.85, 0, 0.135) of this file (physical.py:23-25), so here
        # (0.85 + x, -y, 0.135 - z).
        radar = hs.HeightRadar(f"radar_{side}", position_m=(1.7901, sign * 0.145, 0.2019))
        parts += [*unit, props[side], pod, radar]

    # What moves each flap, joint and propeller, and how fast: by object, apart from the
    # mechanism. The order of the servos and the shafts of the old plant: flaps, rakes, yaws,
    # propellers, port first.
    servos = [*wing.flaps, rakes["port"], rakes["stbd"], yaws["port"], yaws["stbd"]]
    actuators = [hs.FirstOrder(each.name, drives=each, time_constant_s=0.05)  # physical.py:47
                 for each in servos]
    actuators += [hs.FirstOrder(prop.name, drives=prop, time_constant_s=0.1)  # physical.py:91
                  for prop in (props["port"], props["stbd"])]

    return hs.Craft(
        "minipoc",
        axes=AXES,
        body=hs.Body(mass_kg=mass_kg, cg_m=(0.794, 0.0, 0.185),  # Parameters.bic:20-22 CGPos
                     gyradius_m=(0.338 * 1.08, 0.195 * 2.0, 0.191 * 2.0)),  # Parameters.bic:54-65
        parts=parts,
        actuators=actuators,
        references=[
            # The lifting surfaces of the CAD model, in millimetres, its origin 0.135 m above
            # the origin of this file (the CAD z datum, physical.py:25). The aft file is placed
            # two times, so each aft part has the element names of both sides: the starboard
            # shells are the second of each name.
            hs.Reference("assets/minipoc_surfaces_and_points.stp",
                         hs.Placement((0, 0, 0.135), unit="mm"),
                         match={"rudder_stbd": ("AftStrut#2",),
                                "elevator_stbd": ("AftElevatorPort#2", "AftElevatorStbd#2"),
                                "pod_port": (), "pod_stbd": ()}),
            # The hull, in metres, in the axes of this file (the hull test of
            # tests/vessels/test_minipoc_reference.py, its ruling W20).
            hs.Reference("assets/MINIPOC_2m_cut.stl", measure=False),
        ],
    )


def solve(p: hs.Params) -> hs.Solve:
    """The settings that this boat is solved with by default. Not a part of the craft."""
    return hs.Solve(dt_s=0.005,                    # as define.py of before, source not found
                    reference_speed_ms=6.0,        # physical.py:43, the design speed
                    speed_range_ms=(4.5, 8.0),     # surfaces.py:64-67, the speeds of use
                    tables="kept")                 # the drag tables of the store
