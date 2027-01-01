"""The POC: a 15 m foiling catamaran of 30 t, as one Python file. `hs.load` reads it:

    loaded = hs.load("vessels/poc/poc.py")   # loaded.craft, loaded.solve, loaded.params

The craft: the front foil with two flaps and its two struts, two aft units (a rudder with its
elevator, on a yaw joint that carries a rake joint), two propellers, two pods and two hulls. The
beam version is C (the default value of the Gomboc project, `beam_versions.json:2`). Design:
`docs/superpowers/specs/2026-12-21-poc-craft-design.md` section 6.5.

Axes of this file: the axes of the Gomboc project of the boat, as in `vessels/minipoc/minipoc.py`.
x forward from the transom, y to port, z up from the base line, metres. The origin is on the
centre plane. The geometry comes from the two `.foil` files as they are (byte copies, see
`assets/SOURCES.md`).

The source of each number is in a comment. `Parameters.bic:N`, `FrontFoil2Flap.bic:N`,
`AftFoil03.bic:N`, `Propeller01.bic:N`, `States.bic:N`, `HeightControl.bic:N`, `L.bic:N`: line N
of that file of the Gomboc project of the POC (`poc_sim`, folder `GombocRoot`, clone head
4be11b2; `L.bic` is `VPP/Configurations/BeamVersion/L.bic`). `Qn` and `Pn`: the answers and the
decisions of Denis of 2026-12-21 in sections 3 and 6.5 of the design.
"""

import hydrosandbox as hs

AXES = hs.Axes(forward="+x", starboard="-y", down="-z")
FRONT = "assets/260723_elliptic_front_C.foil"
AFT = "assets/aft_260706.foil"
HULL = "assets/poc_demihull.stl"
HULL_Y_M = 3.0288125
"""Half of CLBeam (Parameters.bic, 6.057625 m): the centre plane of each hull. An inference
(`assets/SOURCES.md`)."""
KNOT_MS = 1852.0 / 3600.0
"""One knot in m/s (1852 m in one nautical mile, 3600 s in one hour)."""

PIVOT_OFFSET_M = (-0.092, 0.0, 0.09)
"""`rRotC` of the aft unit (`AftFoil03.bic:7`): the pivot of the yaw and rake joints from the
origin of the aft file. Decision P1 of Denis, 2026-12-21: the pivot is the aft file origin plus
`rRotC`; the parts of the aft file stay at the aft file origin."""


def front_parts(file: hs.FoilFile, incidence_deg: float) -> tuple[hs.Foil, list[hs.Part]]:
    """The front foil and its two struts, from the front file as it is. The file is symmetric
    about the joint of its two inboard elements (measured on the shapes: the struts to 0.000 mm,
    the wing leading edge to 0.057 mm). Its place puts that joint on the centre plane (Q4),
    8.0 mm to starboard of its place in the Gomboc frame (yFoil 2.7918125 m)."""
    # One flap angle for each side drives the inboard and the outboard element together
    # (FrontFoil2Flap.bic:95-96, 149-166), so each flap covers its two whole elements. The hinge:
    # that of the file. The limits: the controller clamp (HeightControl.bic:40-43); the state of
    # the starboard flap has -10 (FrontFoil2Flap.bic:94).
    flaps = (hs.Flap("flap_port", limits_deg=(-9, 15), elements=("WingOBPort", "WingIBPort")),
             hs.Flap("flap_stbd", limits_deg=(-9, 15), elements=("WingIBStbd", "WingOBStbd")))
    wing = file.foil("front_foil", incidence_deg=incidence_deg, flaps=flaps,
                     elements=("WingOBPort", "WingIBPort", "WingIBStbd", "WingOBStbd"),
                     # The joints of the inboard and the outboard elements: chords differ by
                     # 0.52 mm, trailing edges 0.391 mm and leading edges 0.129 mm apart
                     # (measured, the build note of the mesh); the next round value above.
                     joint_gap_m=1e-3)
    # The end of each strut is 0.126 m (lateral) and 0.138 m (vertical) from the wing in the
    # file; the part between is inside the torpedo. 0.21 m reaches each end-row node that is
    # over the wing from -5 to 5 degrees of incidence (measured: 0.2011 m at 5 degrees;
    # Denis 2026-12-21).
    struts = [file.strut(f"front_strut_{side.lower()}", f"Strut{side}",
                         ends_on={"last": wing}, end_gap_m={"last": 0.21})
              for side in ("Port", "Stbd")]
    return wing, [wing, *struts]


def aft_unit(side: str, y_m: float) -> tuple[list[hs.Part], hs.Joint, hs.Joint]:
    """A rudder with its elevator, on a yaw joint that carries a rake joint, both at the pivot
    (the aft file origin plus `PIVOT_OFFSET_M`). The two sides have the same yaw axis, so equal
    yaw commands turn both rudders the same way."""
    file = hs.FoilFile(AFT, at_m=(0.563, y_m, 0.472))   # XRud, ZRud: Parameters.bic:120, 123
    x, y, z = file.at_m
    dx, dy, dz = PIVOT_OFFSET_M
    pivot = (x + dx, y + dy, z + dz)
    yaw = hs.Joint(f"yaw_{side}", at_m=pivot,
                   axis=(0.0, 0.0, 0.983),                   # AftFoil03.bic:10
                   limits_deg=(-35, 35))                     # Helm, States.bic:42
    rake = hs.Joint(f"rake_{side}", parent=yaw, at_m=pivot,
                    axis=(0, -1, 0),                         # AftFoil03.bic:103
                    limits_deg=(-4, 10))                     # AftFoil03.bic:73
    # The elevator is one element of the file, used with its reflection (DuplicatedAndReflected).
    # The two halves meet with a gap of 1.26e-5 m and a turn of 0.0304 degrees (measured, the
    # build note of the mesh); the next round values above.
    elevator = file.foil(f"elevator_{side}", on=rake,
                         elements=("AftElevatorPort", "AftElevatorStbd"),
                         joint_gap_m=2e-5, joint_angle_deg=0.05)
    # The mesh needs 0.0498 m along the span to join the rudder foot to the elevator (the length
    # that the refusal would name, measured at each incidence on 2026-12-22); in the boat the pod
    # fills this space (Denis 2026-12-21). 0.06 m: the next round value above 0.0498 m.
    rudder = file.strut(f"rudder_{side}", "AftStrut", on=rake,
                        ends_on={"last": elevator}, end_gap_m={"last": 0.06})
    return [elevator, rudder], yaw, rake


POD_STATIONS_M = (
    (0.0, 0.000226779046), (0.098839930218, 0.115020598322), (0.197679860436, 0.151970098011),
    (0.296519790655, 0.170142778645), (0.395359720873, 0.180612290791),
    (0.494199651091, 0.186719563769), (0.593039581309, 0.189385070998),
    (0.691879511527, 0.189728557279), (0.790719441746, 0.189728557279),
    (0.889559371964, 0.189728557279), (0.988399302182, 0.189728557279),
    (1.0872392324, 0.189728557279), (1.186079162618, 0.189728557279),
    (1.284919092837, 0.189728557279), (1.383759023055, 0.189728557279),
    (1.482598953273, 0.189728557279), (1.581438883491, 0.189728557279),
    (1.680278813709, 0.186875314104), (1.779118743928, 0.1823456305),
    (1.877958674146, 0.169850128394), (1.976798604364, 0.153622281563),
    (2.075638534582, 0.127487664), (2.174478464800, 0.093945726894),
    (2.273318395019, 0.055085299146))
"""The torpedo (`Propeller01.bic:56-86`, `assets/torpedo_260513_hydrostatics.stl`): x from the
nose, radius of the circle with the area of the cut, m. The output of
`scripts/poc_pod_stations.py` on the STL (24 stations: a choice, no source)."""


def drive(side: str, y_m: float) -> tuple[hs.Propeller, hs.Pod]:
    """A propeller with the torpedo that runs forward from it."""
    # K_T and K_Q = 10KQ / 10 from CFD (propCFD.pz.csv, converted, see assets/SOURCES.md). Wake
    # fraction 0.02: Gomboc takes Va = 0.98 U (Propeller01.bic:95).
    curve = hs.OpenWater.read("assets/poc_propeller_cfd_curves.csv", wake_fraction=0.02)
    # The largest torque of one engine at the propeller (6LY440_MaxTorque.pz.csv, converted, see
    # assets/SOURCES.md): gear ratio 2.0 and efficiency 0.83 (Propeller01.bic:16, 119).
    engine = hs.TorqueCurve.read("assets/poc_engine_max_torque.csv", gear_ratio=2.0,
                                 efficiency=0.83)
    # The frame of the propeller and the torpedo: (XProp + XTorpedo, YProp, ZProp),
    # Parameters.bic:127-130, Propeller01.bic:43-47. The axis is +x (a translation only).
    prop = hs.Propeller(f"prop_{side}", position_m=(5.371, y_m, -1.926735),
                        diameter_m=0.55,                         # Propeller01.bic:94
                        # 3500 rpm of the engine at 100 % throttle, gear ratio 2.0: 1750 rpm,
                        # 29.17 rev/s (Propeller01.bic:13-28).
                        open_water=curve, limits_revps=(0, 29.17), torque_curve=engine)
    # The nose is the largest x of the STL in the frame (2.41372 m), so x 7.78472 m; the design
    # writes 7.785 (section 6.5, 1 mm steps).
    pod = hs.Pod(f"pod_{side}", nose_m=(7.785, y_m, -1.926735), stations=POD_STATIONS_M)
    return prop, pod


def craft(p: hs.Params) -> hs.Craft:
    """`p` gives the parameters: a name, a value and a range. The value is the value written
    here, or a value of `poc.params.json` or of `hs.load(..., params=)`."""
    # BoatMass, Parameters.bic:21; the range of the beam version C, L.bic:22.
    mass_kg = p.number("mass_kg", 30000, low=16000, high=30000)
    incidence_deg = p.number("incidence_deg", 2, low=-5, high=5)  # FrontFoil2Flap.bic:98

    # xFoil and zFoil: Parameters.bic:115, 117. y: half of the strut spacing of the file, so the
    # joint of the two inboard elements is on the centre plane (Q4). The spacing: the rondure
    # root of StrutStbd is at -5.5676387352479955 (260723_elliptic_front_C.foil:163, element at
    # :149), that of StrutPort at 0. The Gomboc frame has yFoil = CLBeam / 2 - 0.237 =
    # 2.7918125 m (Parameters.bic:116, L.bic:11).
    front = hs.FoilFile(FRONT, at_m=(6.285, 5.5676387 / 2, 0.075))
    wing, parts = front_parts(front, incidence_deg)
    moved: list[hs.Flap | hs.Joint] = [*wing.flaps]
    for side, sign in (("stbd", -1.0), ("port", 1.0)):
        # YRud = CLBeam / 2 - 0.167312 (L.bic:9; Parameters.bic:121 has 0.167).
        unit, yaw, rake = aft_unit(side, sign * 2.8615005)
        parts += [*unit, *drive(side, sign * 1.8666055)]        # YProp, Parameters.bic:128
        moved += [yaw, rake]

    # What moves each joint, flap and propeller, and how fast. The lags are the values of the
    # FS2 POC model, "assumed" there (Q6); no source in the Gomboc project, which has rate
    # limits and per-step blends in place of lags.
    actuators = [hs.FirstOrder(each.name, drives=each, time_constant_s=0.1) for each in moved]
    actuators += [hs.FirstOrder(part.name, drives=part, time_constant_s=1.0)
                  for part in parts if isinstance(part, hs.Propeller)]

    return hs.Craft(
        "poc",
        axes=AXES,
        # CGPos: Parameters.bic:26-28 (z = 0.9911744048 + 0.15, Parameters.bic:3-5). Gyradii
        # (Parameters.bic:60-61, 66-71): roll 0.338 x BOA 8.1, pitch 0.195 x LOA 15, yaw
        # 0.191 x LOA 15 m (LOA and BOA are "estimated" there); I = m r r
        # (Parameters.bic:84-92).
        body=hs.Body(mass_kg, (6.518, 0.0, 1.1411744),
                     gyradius_m=(0.338 * 8.1, 0.195 * 15.0, 0.191 * 15.0)),
        parts=parts,
        actuators=actuators,
        # The two hulls that the water can touch (POC hull contact design, 2026-12-24): one file,
        # a demihull about its own centre plane, at the lateral place of hull.glb below.
        hulls=[hs.Hull(f"hull_{side}", HULL, hs.Placement((0, y_m, 0)), wave_drag=True)
               for side, y_m in (("stbd", -HULL_Y_M), ("port", HULL_Y_M))],
        # The two hulls that the web desk shows (display only; no physics reads it): two copies
        # of the hull STL of the Gomboc project at y +-3.0288125 m, in the axes of this file
        # (assets/SOURCES.md; the lateral place is an inference).
        display=[hs.DisplayMesh("hull.glb", hs.Placement())],
    )


def solve(p: hs.Params) -> hs.Solve:
    """The settings that this boat is solved with by default. Not a part of the craft. `p` gives
    the parameter `full_band`: 0 (the default), or 1 for a take-off from rest."""
    if p.number("full_band", 0, low=0, high=1) == 1:
        # The wake is long enough from 2 m/s, and it is the straight wake below that speed
        # (docs/superpowers/specs/2026-12-25-hull-take-off-landing-design.md, section 3).
        settings = hs.Solve(
            dt_s=0.0125,
            reference_speed_ms=25 * KNOT_MS,
            speed_range_ms=(2.0, 35 * KNOT_MS),
            step_ratio_limits=(0.1, 3.5),  # at 2 m/s the step is fine for the lattice; 3.5: below
            straight_wake_below_ms=2.0,    # no source: 1 m/s of the MiniPOC on the scale of the POC
            lift="coupled",  # the lift stalls with the section table
            tables="kept")
    else:
        settings = hs.Solve(
            # 12.5 ms: 4 steps in one period (0.05 s) of the FS2 controller. The band is 15 to 35 kt
            # (Q5). 35 kt: the largest SOG target (APTargets.bic:31).
            dt_s=0.0125,
            # The first flight of the POC is at 25 kt and 1.0 m (decision 5 of Denis, 2026-12-20).
            reference_speed_ms=25 * KNOT_MS,
            speed_range_ms=(15 * KNOT_MS, 35 * KNOT_MS),
            step_ratio_limits=(0.5, 3.5),        # 3.5: below
            lift="coupled",  # the lift stalls with the section table
            tables="kept")                       # the drag tables of the store
    # The chordwise counts that the rule of `Solve.part` gives at 10 ms. At 12.5 ms the rule gives
    # longer rings, and the step_ratio gate of the elevators fails at 15 kt (0.4986, limit 0.5).
    # With these counts each gate passes from 15 to 35 kt.
    # Rudders: 8, two times the count of the rule. With 4 the yaw damping is 30 to 32 % too high at
    # 35 kt, with 8 it is 11 to 12 % too high (1 and 3 Hz, against 16 rings at 3.1 ms). The
    # trailing rings are short: U dt / ring chord is 3.41 at 35 kt, above the default limit of 2.
    # The limit 3.5 has no source. It is a measured one: at 35 kt a step 4 times shorter changes
    # the yaw damping by 2 % and the load by 7 % at most (docs/validation/poc_loop.md, section 12).
    for name, count in (("front_foil", 6), ("front_strut_port", 6), ("front_strut_stbd", 6),
                        ("elevator_port", 3), ("elevator_stbd", 3),
                        ("rudder_port", 8), ("rudder_stbd", 8)):
        settings = settings.with_part(name, chordwise=count)
    # 11 strips: with 8 rings on the chord and the 10 strips of the rule, ring_aspect is 4.07 (limit
    # 4.04).
    for name in ("rudder_port", "rudder_stbd"):
        settings = settings.with_part(name, least_strips=11)
    return settings
