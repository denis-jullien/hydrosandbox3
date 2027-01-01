"""The MiniPOC: a 2 m foiling catamaran, as one Python file. `hs.load` reads it:

    loaded = hs.load("vessels/minipoc/minipoc.py")   # loaded.craft, loaded.solve, loaded.params

Axes of this file: the axes of the Gomboc project of the boat. x forward from the transom, y to
port, z up from the base line, metres. The origin is the origin of the Gomboc project: the
transom, on the centre plane, on the base line (the origin of the hull model). The STEP model of
the foils has its origin 0.135 m higher. The geometry comes from the two `.foil` files as they
are.

The source of each number is in a comment:
- `Parameters.bic:N`, `FrontFoil2Flap.bic:N`, `AftFoil03.bic:N`, `Propeller01.bic:N`,
  `States.bic:N`: line N of that file of the Gomboc project (`minipoc_sim`, folder `GombocRoot`).
- `physical.py:N`, `surfaces.py:N`: line N of `fcs_vessels/minipoc/` of the old plant
  (fcs-sandbox2, commit f465d47). The earlier typed MiniPOC (`tests/data/crafts/minipoc_typed`)
  has these values too.
"""

import hydrosandbox as hs

AXES = hs.Axes(forward="+x", starboard="-y", down="-z")
FRONT = "assets/front_251017_v4.foil"
AFT = "assets/aft_251017_v5_5cm.foil"


def front_parts(file: hs.FoilFile, incidence_deg: float) -> tuple[hs.Foil, list[hs.Part]]:
    """The front foil and its two struts: the whole front file, both sides, as it is (the file
    is not symmetric)."""
    flaps = tuple(
        hs.Flap(f"flap_{side.lower()}", limits_deg=(-7, 15),     # FrontFoil2Flap.bic:92-93
                # The hinge: that of the file. The stops: FrontFoil2Flap.bic:8-9, 149-165,
                # from the inboard end of each element, along its leading edge.
                span_m={f"WingIB{side}": (0, 0.327), f"WingOB{side}": (0, 0.182)})
        for side in ("Port", "Stbd"))
    wing = file.foil("front_foil", incidence_deg=incidence_deg, flaps=flaps,
                     elements=("WingOBPort", "WingIBPort", "WingIBStbd", "WingOBStbd"))
    return wing, [wing, file.strut("front_strut_port", "StrutPort", ends_on={"last": wing}),
                  file.strut("front_strut_stbd", "StrutStbd", ends_on={"last": wing})]


def aft_unit(side: str, y_m: float) -> tuple[list[hs.Part], hs.Joint, hs.Joint]:
    """A rudder with its elevator, on a yaw joint that carries a rake joint. The pivot is the
    origin of the aft file (XRud, YRud, ZRud: "rotation centre measured in Rhino",
    Parameters.bic:113-117). The two sides have the same yaw axis, so equal yaw commands turn
    both rudders the same way. The yaw axis points up in these axes: a positive yaw angle turns
    the leading edges to port. The earlier typed MiniPOC had the axis down, so a yaw angle
    here is the negative of its yaw angle."""
    file = hs.FoilFile(AFT, at_m=(0.084641, y_m, 0.066301))     # Parameters.bic:114, 117
    yaw = hs.Joint(f"yaw_{side}", at_m=file.at_m,
                   axis=(0.013361, 0.0, 0.154423),               # AftFoil03.bic:10
                   # States.bic:39 (Helm -15 to 15). The old plant and the earlier typed
                   # MiniPOC have +-30 (physical.py:56, the servo scales the helm to +-30).
                   limits_deg=(-15, 15))
    rake = hs.Joint(f"rake_{side}", parent=yaw, at_m=file.at_m,
                    axis=(0, -1, 0),                             # AftFoil03.bic:96
                    limits_deg=(-4, 10))                         # AftFoil03.bic:66
    elevator = file.foil(f"elevator_{side}", on=rake,
                         elements=("AftElevatorPort", "AftElevatorStbd"))
    return ([elevator,
             file.strut(f"rudder_{side}", "AftStrut", on=rake, ends_on={"last": elevator},
                        # The real boat has a fairing at this joint (Denis, 2026-12-27). Its
                        # shape is not here; this only stops the air of the rudder.
                        faired_ends=("last",))],
            yaw, rake)


def drive(side: str, y_m: float) -> tuple[hs.Propeller, hs.Pod]:
    """A propeller with the pod that runs forward from it."""
    # K_T and K_Q = 10KQ / 10 (Propeller01.bic:92) from CFD. Wake fraction 0.09: Gomboc takes
    # Va = 0.91 U (Propeller01.bic:84). The old plant and the earlier typed MiniPOC have 0
    # (physical.py:87, "a pod in clean flow").
    curve = hs.OpenWater.read("assets/minipoc_propeller_cfd_curves.csv", wake_fraction=0.09)
    prop = hs.Propeller(f"prop_{side}", position_m=(0.662, y_m, -0.29),  # Parameters.bic:121-123
                        diameter_m=0.1,                          # Propeller01.bic:83
                        # Propeller01.bic:15: 7000 rpm, 116.7 rev/s. The old plant and the
                        # earlier typed MiniPOC have 120 rev/s (physical.py:88, "assumed").
                        open_water=curve, limits_revps=(0, 116.7))
    # The pod bulb (physical.py:110-111, there from the aft end): x from the nose, radius. The
    # nose is the propeller place plus the length of the pod, computed here.
    profile_m = ((0.0, 0.0063), (0.0314, 0.0229), (0.0629, 0.0273), (0.0943, 0.0275),
                 (0.1887, 0.0275), (0.283, 0.0275), (0.3145, 0.0268), (0.3459, 0.0208),
                 (0.3774, 0.0078))
    x, y, z = prop.position_m
    pod = hs.Pod(f"pod_{side}", nose_m=(x + profile_m[-1][0], y, z), stations=profile_m)
    return prop, pod


def craft(p: hs.Params) -> hs.Craft:
    """`p` gives the parameters: a name, a value and a range. The value is the value written
    here, or a value of `minipoc.params.json` or of `hs.load(..., params=)`."""
    mass_kg = p.number("mass_kg", 55.54, low=45, high=75)       # Parameters.bic:17 BoatMass
    incidence_deg = p.number("incidence_deg", 2, low=-5, high=5)  # FrontFoil2Flap.bic:97

    front = hs.FoilFile(FRONT, at_m=(0.86759, 0.372125, 0.04861))  # Parameters.bic:109-111
    wing, parts = front_parts(front, incidence_deg)
    moved: list[hs.Flap | hs.Joint] = [*wing.flaps]
    for side, sign in (("stbd", -1.0), ("port", 1.0)):
        unit, yaw, rake = aft_unit(side, sign * 0.381541)        # Parameters.bic:115
        # The A121 radar, beam down: physical.py:119-120 gives body (0.9401, -0.145, -0.0669)
        # at the old body origin (0.85, 0, 0.135) of this file (physical.py:23-25), so here
        # (0.85 + x, -y, 0.135 - z).
        radar = hs.HeightRadar(f"radar_{side}", position_m=(1.7901, sign * 0.145, 0.2019))
        parts += [*unit, *drive(side, sign * 0.249), radar]     # Parameters.bic:122
        moved += [yaw, rake]

    # What moves each joint, flap and propeller, and how fast: by object, apart from the
    # mechanism. A thing with no actuator follows its command at once.
    actuators = [hs.FirstOrder(each.name, drives=each, time_constant_s=0.05)  # physical.py:47
                 for each in moved]
    actuators += [hs.FirstOrder(part.name, drives=part, time_constant_s=0.1)  # physical.py:91
                  for part in parts if isinstance(part, hs.Propeller)]

    return hs.Craft(
        "minipoc",
        axes=AXES,
        body=hs.Body(mass_kg=mass_kg, cg_m=(0.794, 0.0, 0.185),  # Parameters.bic:20-22 CGPos
                     gyradius_m=(0.338 * 1.08, 0.195 * 2.0, 0.191 * 2.0)),  # Parameters.bic:54-65
        parts=parts,
        actuators=actuators,
        # The two hulls: one file, a demihull about its own centre plane, at half of CLBeam
        # (Parameters.bic:103) to each side. hull.glb has them there within 4 mm.
        hulls=[hs.Hull(f"hull_{side}", "assets/MINIPOC_2m_cut.stl", hs.Placement((0, y_m, 0)),
                       wave_drag=True)
               for side, y_m in (("stbd", -0.4), ("port", 0.4))],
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
            # The hull file where the project puts its origin (one demihull, on the centre
            # plane; the studio shows it), in metres, in the axes of this file (the hull test
            # of tests/vessels/test_minipoc_reference.py checks these axes).
            hs.Reference("assets/MINIPOC_2m_cut.stl", measure=False),
        ],
        # The hull that the web desk shows (display only; no physics reads it). `hull.glb` is
        # `static/models/minipoc.glb` of fcs-webgui at bd78d3b, 8.6 MB; its scene is x forward,
        # y to port, z up, in metres, origin at the stern (CameraRig.svelte:12-17 there), so the
        # placement is the identity. Placement: a measured fit (keel line within 1.3 mm at 10
        # stations, test_minipoc_hull_placement.py), no stated placement in any source; the glb
        # hull is fuller than the STL (top 0.463 against 0.409 m). Denis looks at it once.
        display=[hs.DisplayMesh("hull.glb", hs.Placement())],
    )


def solve(p: hs.Params) -> hs.Solve:
    """The settings that this boat is solved with by default. Not a part of the craft. `p` gives
    the parameter `full_band`: 0 (the default), or 1 for a take-off from rest."""
    if p.number("full_band", 0, low=0, high=1) == 1:
        # The wake is long enough from 1 m/s, and it is the straight wake below that speed
        # (docs/superpowers/specs/2026-12-25-hull-take-off-landing-design.md, section 3).
        return hs.Solve(
            dt_s=0.005,
            reference_speed_ms=6.0,
            speed_range_ms=(1.0, 8.0),
            step_ratio_limits=(0.1, 2.0),  # at 1 m/s the step is fine for the lattice
            straight_wake_below_ms=1.0,    # no source; the value of the SiFly
            lift="coupled",  # the lift stalls with the section table
            tables="kept")
    return hs.Solve(
        # 5 ms as the earlier typed MiniPOC. The step_ratio gate passes at 4.5 and 8 m/s
        # (largest 1.846 at 8 m/s, limit 2).
        dt_s=0.005,                    # no source; see the open item 'MiniPOC step above 4 ms'
        reference_speed_ms=6.0,        # physical.py:43, the design speed
        # The speeds of the side-slope trims of the old plant (SIDE_SLOPE_SPEEDS,
        # surfaces.py:64-67).
        speed_range_ms=(4.5, 8.0),
        lift="coupled",  # the lift stalls with the section table
        tables="kept")                 # the drag tables of the store
