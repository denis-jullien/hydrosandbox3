"""The kitefoil: a front wing, a stabiliser, a mast and a fuselage, from one STEP file. `hs.load`
reads it:

    loaded = hs.load("vessels/kitefoil/kitefoil.py")   # loaded.craft, loaded.solve, loaded.params

Axes of this file: the axes of the CAD model (`assets/V05_final_view_003_clean2.STEP`, see
`assets/SOURCES.md`), in metres: x aft, y to starboard, z up. The origin is the origin of the CAD
model. The craft is symmetric about the plane y = 0.088 m of these axes, not about y = 0. Which
side is starboard cannot be seen on a symmetric craft: +y of the file is starboard, as in the
earlier projects. (The earlier typed kitefoil, `tests/data/crafts/kitefoil_typed`, had its
origin at the point (0, 0.088, 0) of these axes, body axes, and 40 stations cut by hand.)

The front wing, the stabiliser and the mast are cut from the solids of the STEP file
(`hs.SolidFile`): the solve chooses the cuts (`hs.Solve(solid_tolerance=...)`). A first mesh
opens the file one time and cuts the solids 217 times (about one minute: the first build of the
record `docs/validation/stage3.md`); give a store to `hs.mesh` to keep the cuts. Loading this
file does no CAD work (it reads the bytes of the STEP file one time for their SHA-256). The
fuselage is a pod by numbers.

The source of each number is in a comment:
- `contributors.py:N`, `eom.py:N`, `servo.py:N`: line N of `src/hydrosandbox/dynamics/<file>` of
  the earlier project hydrosandbox2 (commit 5e6663e), which simulated this craft; `kitefoil.py:N`
  is its `src/hydrosandbox/definition/kitefoil.py`, `free_surface.py:N` its
  `src/hydrosandbox/validation/free_surface.py`. "assumed" marks a value that hydrosandbox2 calls
  estimated or unmeasured.
- "the solid table": `hs cad solids vessels/kitefoil/assets/V05_final_view_003_clean2.STEP
  --unit mm --axes -x,+y,-z` (body axes, metres; body z is -z of this file).
- "the typed kitefoil": `tests/data/crafts/kitefoil_typed/craft.json`, the kitefoil of
  `vessels/kitefoil/define.py` at commit 8f7404a (deleted since).

After a change of the STEP file, measure the numbers that come from it again (the solids, the
`span_m` of the elevator, the `inset_m` of the mast): `pixi run python
scripts/measure_kitefoil.py [STORE_FOLDER]` prints each with the number of this file
(`tests/vessels/test_measure_kitefoil.py` checks that they agree). The numbers of the body and
the stations of the fuselage are data of earlier projects (hydrosandbox2, and the CAD binding
of the typed kitefoil): no tool of the package makes them again.

The saved project `vessels/kitefoil/project/` is written from this file, never by hand:
`pixi run python -m vessels.projects kitefoil` (`vessels/projects.py`).
"""

import numpy as np

import hydrosandbox as hs

AXES = hs.Axes(forward="-x", starboard="+y", down="-z")  # x aft, y to starboard, z up
STEP = "assets/V05_final_view_003_clean2.STEP"

# The body: the four solids at one bulk density (eom.py:1984-2013, `kitefoil_rigid_bodies`).
# The volumes, the centres and the second moments are those of this file, in its axes, metres.
# They are data of hydrosandbox2: no tool of this package measures them again (`hs cad solids`
# and scripts/measure_kitefoil.py give the volumes only).
BULK_DENSITY_KGM3 = 1500.0  # contributors.py:1562, assumed ("ESTIMATED", contributors.py:1558)
VOLUMES_M3 = {  # contributors.py:1532-1537, measured
    "front_wing": 3.9339445345166167e-04,
    "stabilizer": 8.142291342642688e-05,
    "fuselage": 2.476180134255225e-04,
    "mast": 1.398449166063986e-03,
}
CENTRES_M = {  # contributors.py:1547-1556, measured centres of volume
    "front_wing": (-1.0806117538087835e-02, 8.799499741529455e-02, -1.1917189692714335e-02),
    "stabilizer": (4.917599450847008e-01, 8.800922787341899e-02, -2.346196679157098e-02),
    "fuselage": (1.9236382549940392e-01, 8.800267523193722e-02, -3.153315915447494e-03),
    "mast": (1.365309387706906e-01, 8.800084417520201e-02, 6.051480340861535e-01),
}
SECOND_MOMENTS_M5 = {  # eom.py:1894-1915, measured, about each centre of volume
    "front_wing": ((7.7161379578e-06, 1.9472463314e-10, 1.9066659182e-08),
                   (1.9472463314e-10, 2.5786475397e-07, -9.2114723881e-11),
                   (1.9066659182e-08, -9.2114723881e-11, 7.9400058150e-06)),
    "stabilizer": ((4.4517492269e-07, -2.8979602514e-11, 3.0707570760e-10),
                   (-2.8979602514e-11, 2.2077595885e-08, 1.2899113699e-11),
                   (3.0707570760e-10, 1.2899113699e-11, 4.6661281911e-07)),
    "fuselage": ((2.2490818377e-08, 4.0344000570e-11, 8.7273344341e-09),
                 (4.0344000570e-11, 5.6187401125e-06, 5.0786896497e-12),
                 (8.7273344341e-09, 5.0786896497e-12, 5.6156854286e-06)),
    "mast": ((9.5546842461e-05, -1.2668068287e-10, -5.6893612366e-06),
             (-1.2668068287e-10, 9.8066488469e-05, -3.7945998813e-10),
             (-5.6893612366e-06, -3.7945998813e-10, 3.0199460645e-06)),
}


def body() -> hs.Body:
    """The rigid body (eom.py:1984-2013): the mass of each solid is its volume times the bulk
    density; the centre of gravity is the centre of the masses; the inertia is the sum of the
    second moment of each solid times the density and of its parallel-axis term about the centre
    of gravity. In the axes of this file: the craft turns it to body axes. Results: 3.18133 kg,
    centre of gravity (0.129358, 0.0880003, 0.395538) m. The typed kitefoil has the same body in
    body axes at its origin: (x, y, z) here is its (-x, y - 0.088, -z)."""
    names = tuple(VOLUMES_M3)
    masses = np.array([BULK_DENSITY_KGM3 * VOLUMES_M3[name] for name in names])
    centres = np.array([CENTRES_M[name] for name in names])
    mass = float(masses.sum())
    cg = masses @ centres / mass
    inertia = np.zeros((3, 3))
    for k, name in enumerate(names):
        d = centres[k] - cg
        inertia += BULK_DENSITY_KGM3 * np.array(SECOND_MOMENTS_M5[name])
        inertia += masses[k] * (float(d @ d) * np.eye(3) - np.outer(d, d))
    rows = [(float(row[0]), float(row[1]), float(row[2])) for row in inertia]
    return hs.Body(mass_kg=mass, cg_m=(float(cg[0]), float(cg[1]), float(cg[2])),
                   inertia_cg_kgm2=(rows[0], rows[1], rows[2]))


# The fuselage (`Skin mit Leitprofilen[3]` of the STEP file) is not a body of revolution: its aft
# part is a keyhole with a keel down to the stabiliser. It is a pod with the radius of the circle
# of equal area of the cut at each station, the numbers of the typed kitefoil (its CAD binding cut
# the solid normal to x), rounded to 0.1 micrometre. That binding is deleted: no tool of this
# package makes these stations again. Its nose: the typed nose (0.0568324, 1.4e-6, 0.0076285)
# m, here (-x, y + 0.088, -z). x from the nose (aft), radius:
FUSELAGE_NOSE_M = (-0.0568324, 0.0880014, -0.0076285)
FUSELAGE_STATIONS_M = (
    (0.0, 0.0), (0.001, 0.0040555), (0.003, 0.0044615), (0.006, 0.0050563),
    (0.01, 0.0058228), (0.02, 0.0076073), (0.04, 0.0106165), (0.06, 0.0128955),
    (0.08, 0.0144548), (0.1, 0.0153058), (0.12, 0.0155073), (0.14, 0.0154627),
    (0.16, 0.0152647), (0.18, 0.0149359), (0.2, 0.0144225), (0.22, 0.0137325),
    (0.24, 0.0128348), (0.26, 0.0118294), (0.28, 0.0110143), (0.3, 0.0104828),
    (0.32, 0.0102313), (0.34, 0.0101484), (0.36, 0.0101507), (0.38, 0.0101539),
    (0.4, 0.0101474), (0.42, 0.0100675), (0.44, 0.0098218), (0.46, 0.0094102),
    (0.48, 0.0094365), (0.5, 0.0101367), (0.52, 0.0105379), (0.54, 0.0096074),
    (0.56, 0.007739), (0.58, 0.0048154), (0.5918336, 0.0),
)


def craft(p: hs.Params) -> hs.Craft:
    """The kitefoil. It asks for no parameter (`p`)."""
    del p
    file = hs.SolidFile(STEP, hs.Placement(unit="mm"))  # the CAD model: these axes, millimetres
    wing = file.foil("front_wing", "Skin mit Leitprofilen[1]")
    # The elevator: a flap of the stabiliser, hinge at 0.65 chord (kitefoil.py:91-99, "65%
    # chord"), from 0.08471 m to port to 0.08471 m to starboard of the plane of symmetry
    # (kitefoil.py:109-112: `node_1` and `node_2` at 0.08471 m and 0.25413 m from the port
    # station, which is 0.005 of the span inside the port tip). `span_m` is along the
    # leading-edge line of the stabiliser from its end nearer to the plane y = 0, the port end.
    # Measured one time on the shape, with no CAD work at each load: `eta_at(y) * length_m` at
    # y = 0.088 - 0.08471 and 0.088 + 0.08471 (the leading-edge line is 0.36844 m long; the
    # port end is at y -0.0814 m, the starboard end at 0.2574 m), rounded to 1e-10 m
    # (scripts/measure_kitefoil.py). The `eta` and the length come from the first set of cuts
    # of the solid (`FIRST_CUTS`, `END_INSET` of hydrosandbox.cad.solid_file): a change of
    # these rules moves the elevator; measure again.
    # The travel: 0 to 20 degrees, the interval of the added-mass schedule of hydrosandbox2
    # (servo.py:350-354, 373-376), not a measured stop. A positive angle moves the trailing edge
    # down in both projects.
    elevator = hs.Flap("elevator", 0.65, limits_deg=(0, 20),
                       span_m={"stabiliser": (0.0987778646, 0.2696556083)})
    stabiliser = file.foil("stabiliser", "Skin mit Leitprofilen[2]", flaps=(elevator,))
    # The mast ends in a board plate (z above 0.9000 m) and its foot is a flat face inside the
    # fuselage (z 0.0025 m). Its end cuts are 0.5 mm inside these faces (z 0.8995 and 0.0030 m,
    # as the typed kitefoil): the distances from the ends of its box (file z 0.0024990 to
    # 0.9086245 m, in the axes of this file; the solid table, in body axes, gives z -0.9086245
    # to -0.0024990 m), the top first (scripts/measure_kitefoil.py).
    mast = file.strut("mast", "Sweep-Körper[1]", inset_m=(0.9086245 - 0.8995, 0.0030 - 0.0024990))
    fuselage = hs.Pod("fuselage", nose_m=FUSELAGE_NOSE_M, stations=FUSELAGE_STATIONS_M)
    return hs.Craft(
        "kitefoil",
        axes=AXES,
        body=body(),
        parts=[wing, stabiliser, mast, fuselage],
        # servo.py:353, `lag_s = 0.020`: assumed (servo.py:357-364, "UNMEASURED").
        actuators=[hs.FirstOrder("elevator", drives=elevator, time_constant_s=0.020)],
    )


def solve(p: hs.Params) -> hs.Solve:
    """The settings that this craft is solved with by default. Not a part of the craft."""
    del p
    return hs.Solve(
        # 5 ms: a first setting of the mesh, no source (the typed kitefoil). It gives 4, 3 and 7
        # chordwise rings (wing, stabiliser, mast; the rule of `hs.Solve.part`).
        dt_s=0.005,
        # The towing-tank runs of this design are at 3.5 and 4.0 m/s; the carriage tops out at
        # 4 m/s (martinezbarbera2025 Table B2, free_surface.py:446-460).
        reference_speed_ms=4.0,
        speed_range_ms=(3.0, 5.0),     # a round range about the tank speeds (the typed kitefoil)
        lift="coupled",  # the lift stalls with the section table
        tables="kept")                 # the drag tables of the store
