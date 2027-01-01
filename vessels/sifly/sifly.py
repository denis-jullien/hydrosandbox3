"""The SiFly: an eFoil board with one mast, a T main foil, a pod with a propeller and an
elevator with a fixed centre and two all-moving panels, as one Python file. `hs.load` reads it:

    loaded = hs.load("vessels/sifly/sifly.py")   # loaded.craft, loaded.solve, loaded.params

The board is a hull that the water can touch (`hs.Hull`; design
`docs/superpowers/specs/2026-12-24-sifly-take-off-design.md`). `hs.flight.height` is the height of
the board underside above calm water. `hs hull vessels/sifly/sifly.py` makes the tables of the
board; with no tables in the store, there is no board force.

Axes of this file: body axes (+x forward, +y starboard, +z down), metres. The origin is the
SiFly datum: the board underside on the centreline (the frame of fcs-sandbox2). The trim height
is 0.20 m (`P/definition.py:20`).

The geometry comes from the SiFly definition of fcs-sandbox2, commit e19fdcbf (branch ros-sim);
see `assets/SOURCES.md`. The source of each number is in a comment:
- `P/<file>:N`: line N of `packages/fcs-vessels/src/fcs_vessels/sifly/<file>` of that commit.
- "assumed": the source says that the value is not measured. "no origin": the source gives no
  origin for the value.
- "design N": section N of `docs/superpowers/specs/2026-12-16-sifly-craft-design.md`.

The parameter `elevator_way_a` (0 or 1) chooses the elevator. 0 (way C, the default): one foil
of 7 sections with two moving panels, `elevator_p` and `elevator_s`. 1 (way A): the S2
definition as it is, a fixed centre and two panel foils on the joints `elevator_p` and
`elevator_s`; the three foils are not joined, so a mesh gives 4 junction warnings. The two ways
have the same thing names, so the same signals and commands.

The saved project `vessels/sifly/project/` is written from this file, never by hand:
`pixi run python -m vessels.projects sifly` (`vessels/projects.py`).
"""

import math
from pathlib import Path

import hydrosandbox as hs

# assumed: P/cad/wings.py:64-66 (the owner identified the section; it is not measured).
E837_DAT = "assets/e837.dat"
N0016 = hs.Airfoil.naca4("0016")  # P/cad/wings.py:69-73: the scan t/c 0.164, rounded
N0018 = hs.Airfoil.naca4("0018")  # P/cad/wings.py:41-117 (the elevator)

# The main foil, port to starboard: (y, chord, x_le, z_le, twist_deg) of each station. The output
# of `clean_main_stations()` of P/cad/cleanup.py:221-225 on the scan (measured on the scan; the
# tip resample to 6 stations is a choice of the clean-up). The twist is about the leading edge,
# positive nose up. The digest of these literals is in assets/SOURCES.md.
MAIN_STATIONS = (
    (-0.3880222640991211, 0.03223955284291208, -0.2283743802642196, 0.7690728711225288,
     1.6910819461619655),
    (-0.3571722570954362, 0.06389008845777884, -0.1961731540452741, 0.7797362515305721,
     2.0582427855389924),
    (-0.32734578370249773, 0.09737301696642342, -0.16252888214019381, 0.7845985039410437,
     2.1156953595031256),
    (-0.31409979075029304, 0.11096655443975668, -0.14901462222494283, 0.7859729211187837,
     2.1150056906899897),
    (-0.3078255610883469, 0.11504839444286247, -0.14488817032625081, 0.7863802973067845,
     2.1148108630153493),
    (-0.3030955460944036, 0.11667103209578984, -0.14317319891689614, 0.7865636480603683,
     2.1147703038911847),
    (-0.24192792455993817, 0.12352343622510288, -0.13538226902665637, 0.7874977542992229,
     2.207170922225314),
    (0.0, 0.12352343622510288, -0.13538226902665637, 0.7874977542992229, 2.207170922225314),
    (0.24192792455993817, 0.12352343622510288, -0.13538226902665637, 0.7874977542992229,
     2.207170922225314),
    (0.3030955460944036, 0.11667103209578984, -0.14317319891689614, 0.7865636480603683,
     2.1147703038911847),
    (0.3078255610883469, 0.11504839444286247, -0.14488817032625081, 0.7863802973067845,
     2.1148108630153493),
    (0.31409979075029304, 0.11096655443975668, -0.14901462222494283, 0.7859729211187837,
     2.1150056906899897),
    (0.32734578370249773, 0.09737301696642342, -0.16252888214019381, 0.7845985039410437,
     2.1156953595031256),
    (0.3571722570954362, 0.06389008845777884, -0.1961731540452741, 0.7797362515305721,
     2.0582427855389924),
    (0.3880222640991211, 0.03223955284291208, -0.2283743802642196, 0.7690728711225288,
     1.6910819461619655),
)

# The mast, top to foot: (z_le, chord, x_le) at y = 0, twist 0. The output of
# `clean_mast_stations(root_z=POD_NOSE[2])` of P/cad/cleanup.py:235-250: 4 stations with one
# chord and one x_le (measured on the scan), so two sections give the same mast.
MAST_TOP = (0.01356572753906255, 0.12343152064928664, -0.3116639660927353)
# assumed: P/definition.py:174-178 (the foot depth: the mast carried to the pod axis).
MAST_FOOT = (0.7690561566472787, 0.12343152064928664, -0.3116639660927353)

# The pod nose: the aft end (P/definition.py:127) carried 0.4504 m along an axis 0.26 deg nose
# up (P/definition.py:129). The pod part runs straight along -x from its nose.
# no origin: P/definition.py:170-171
POD_NOSE = (-0.1658046373414247, 0.0, 0.7690561566472787)
# The pod stations as (distance from the nose, radius): POD_STATIONS and POD_RADII of S2 (from
# the aft end), turned to the nose.
# no origin: P/definition.py:131-165
POD_STATIONS = (
    (0.0, 0.0), (0.0158, 0.0094), (0.0384, 0.0137), (0.0611, 0.0164), (0.0837, 0.0203),
    (0.1064, 0.027), (0.129, 0.0283), (0.1516, 0.0327), (0.1856, 0.0353), (0.2309, 0.0362),
    (0.344, 0.0361), (0.4006, 0.0371), (0.4233, 0.037), (0.4459, 0.035), (0.4504, 0.0),
)

# The elevator (owner's CAD): the quarter-chord line of the panels, P/definition.py:71. Each
# section has its leading edge c/4 forward of this line, twist 0 (P/definition.py:82) and
# anhedral 0 (P/definition.py:90); no fin (P/definition.py:86).
ELEVATOR_QC_X, ELEVATOR_QC_Z = -0.7508, 0.8840
# Way C, port to starboard: (y, chord). The tips and the root: P/definition.py:73, 78. The
# panel root at 144.4 mm and the centre end at 142.5 mm: the owner's drawing (the S2 notes, "The
# elevator as drawn"); design 5.4.3.
ELEVATOR_ROWS = ((-0.30, 0.0897), (-0.1444, 0.1184), (-0.1425, 0.1487), (0.0, 0.1750),
                 (0.1425, 0.1487), (0.1444, 0.1184), (0.30, 0.0897))
ELEVATOR_CENTRE_Y = 0.1435  # way A: the ends of the centre and the joints, P/definition.py:75
PANEL_LIMITS_DEG = (-20.0, 20.0)  # assumed: P/definition.py:65 ("mechanical travel")
SERVO_TAU_S = 0.02  # assumed: P/definition.py:67 (the servo lag of fcs-sandbox)

# The motor and its drive (P/definition.py:104-121). The ramp is that of the MiniPOC there.
MOTOR_POWER_W = 5000.0  # the owner, 2026-11-05; assumed: taken at the shaft
# The largest torque: 1.5 x pole pairs x flux linkage (Wb) x largest motor current (A), 11.6 N m
# (P/definition.py:104-110: 3 pole pairs measured, 160 A the limit of the drive). Calculated, not
# measured.
MOTOR_TORQUE_NM = 1.5 * 3 * 0.0161 * 160.0
SHAFT_RAMP_REVPS2 = 100.0  # assumed: P/definition.py:121

# The propeller, measured on the scan (P/definition.py:93) and by the owner (D, Z:
# P/definition.py:96, 103).
SHAFT_AT_M = (-0.6587, 0.0, 0.7682)
SHAFT_DIAMETER_M = 0.140
BLADES = 3
PITCH_RATIO = 1.4  # assumed: P/definition.py:103 ("use 1.4 for now")
AREA_RATIO = 0.50  # assumed: P/definition.py:103 (estimated from the blade width)
# The open-water record: the B-series regression of lewandowski2004 Appendix B, p. 136, at
# PITCH_RATIO, AREA_RATIO and BLADES. Each term has s <= 3, so the series is a cubic in J; these
# are its coefficients of J^0 to J^3 (design 9.2). KT is 0 at J 1.5074.
# assumed: P/definition.py:98-103 (a B-series stands in for the real blades).
KT = (0.5463838888915197, -0.19396867941548812, -0.20235918896531194, 0.06008552672668481)
# assumed: P/definition.py:98-103 (as KT).
KQ = (0.11120640064936, -0.042383015753353605, -0.02640542023999999, 0.005269126194612795)
J_RANGE = (0.0, 1.50)  # from J 0 to the zero-thrust point; design 9.2
# no origin: the wake of the pod at the disc (the propeller is 42 mm aft of the pod tail).
WAKE_FRACTION = 0.0
SHAFT_LIMITS_REVPS = (0.0, 90.0)  # assumed: P/definition.py:113 ("chosen")
ESC_TAU_S = 0.1  # assumed: P/definition.py:120 (the MiniPOC value)

# The mass. The foils, the pod and the elevator have no mass of their own: all mass is in the
# platform values, as in S2.
PLATFORM_MASS_KG = 30.0  # assumed: P/definition.py:22 (the bare platform, no rider)
PLATFORM_CG_M = (-0.1515, 0.0, 0.13)  # P/definition.py:24, measured on the scan (a marker)
# no origin: P/definition.py:26 (about PLATFORM_CG_M).
PLATFORM_INERTIA_KGM2 = ((2.461, 0.0, 0.0), (0.0, 7.331, 0.0), (0.0, 0.0, 6.164))
BALLAST_KG = 7.0  # assumed: P/definition.py:30 (a design choice)
BALLAST_AT_M = (0.7, 0.0, -0.1471)  # assumed: P/definition.py:31 (-0.1271 - 0.02)

# The flat bottom of the board ends here, on the centreline (assets/SOURCES.md). Behind it a bevel
# goes up at 33 deg: the water leaves the edge (take-off design, section 4).
BOARD_STERN_X = -0.71

# The sensors. No SiFly sensor layout is documented (P/definition.py:51-55).
VN300_AT_M = (-0.1515, 0.0, -0.06355)  # assumed: P/definition.py:56 (-0.1271 / 2)
A121_LEFT_AT_M = (0.0, -0.15, 0.0)  # assumed: P/definition.py:57, the beam down (:58)
A121_RIGHT_AT_M = (0.0, 0.15, 0.0)  # assumed: P/definition.py:57, the mirror of the left


def main_foil() -> hs.Foil:
    """The main foil on the E837 section, port to starboard."""
    e837 = hs.Airfoil.from_dat(Path(__file__).resolve().parent / E837_DAT)
    return hs.Foil("main_foil", sections=tuple(
        hs.Section((x_le, y, z_le), chord, e837, math.radians(twist_deg))
        for y, chord, x_le, z_le, twist_deg in MAIN_STATIONS))


def mast() -> hs.Strut:
    """The mast, top to foot. It goes through the water surface at the trim height: as the
    struts of the MiniPOC and of the kitefoil, the solve has no setting of its own for it."""
    return hs.Strut("mast", sections=tuple(
        hs.Section((x_le, 0.0, z_le), chord, N0016) for z_le, chord, x_le in (MAST_TOP,
                                                                               MAST_FOOT)))


def elevator_section(y: float, chord: float) -> hs.Section:
    """A section of the elevator: its quarter chord on the line of the panels."""
    return hs.Section((ELEVATOR_QC_X + chord / 4, y, ELEVATOR_QC_Z), chord, N0018)


def elevator_c() -> hs.Foil:
    """Way C: one foil of 7 sections. The panels turn about their quarter chord. Each chord step
    at |y| 0.1425 to 0.1444 m is one strip 1.9 mm wide (design 5.4.3, open point O11)."""
    panels = (hs.MovingPanel("elevator_p", 0.25, sections=(0, 1), limits_deg=PANEL_LIMITS_DEG),
              hs.MovingPanel("elevator_s", 0.25, sections=(5, 6), limits_deg=PANEL_LIMITS_DEG))
    return hs.Foil("elevator", sections=tuple(elevator_section(y, chord)
                                              for y, chord in ELEVATOR_ROWS),
                   panels=panels)


def elevator_a() -> tuple[hs.Foil, hs.Foil, hs.Foil, hs.Joint, hs.Joint]:
    """Way A: the fixed centre, the two panel foils and their joints (P/definition.py:61-90)."""
    tip, root = ELEVATOR_ROWS[0][1], ELEVATOR_ROWS[1][1]
    centre_end, centre_root = ELEVATOR_ROWS[2][1], ELEVATOR_ROWS[3][1]
    joint_p, joint_s = (hs.Joint(name, at_m=(ELEVATOR_QC_X, sign * ELEVATOR_CENTRE_Y,
                                             ELEVATOR_QC_Z),
                                 axis=(0.0, 1.0, 0.0), limits_deg=PANEL_LIMITS_DEG)
                        for name, sign in (("elevator_p", -1.0), ("elevator_s", 1.0)))
    centre = hs.Foil("elevator_centre", sections=(
        elevator_section(-ELEVATOR_CENTRE_Y, centre_end), elevator_section(0.0, centre_root),
        elevator_section(ELEVATOR_CENTRE_Y, centre_end)))
    panel_p = hs.Foil("elevator_panel_p", on=joint_p, sections=(
        elevator_section(-0.30, tip), elevator_section(-ELEVATOR_CENTRE_Y, root)))
    panel_s = hs.Foil("elevator_panel_s", on=joint_s, sections=(
        elevator_section(ELEVATOR_CENTRE_Y, root), elevator_section(0.30, tip)))
    return centre, panel_p, panel_s, joint_p, joint_s


def shaft() -> hs.Propeller:
    """The propeller, with the B-series open-water record."""
    record = hs.OpenWater(kt=KT, kq=KQ, j_range=J_RANGE, wake_fraction=WAKE_FRACTION)
    return hs.Propeller("shaft", SHAFT_AT_M, SHAFT_DIAMETER_M, limits_revps=SHAFT_LIMITS_REVPS,
                        open_water=record, power_limit_w=MOTOR_POWER_W,
                        torque_limit_nm=MOTOR_TORQUE_NM)


def craft(p: hs.Params) -> hs.Craft:
    """`p` gives the parameter `elevator_way_a`: 0 (way C, the default) or 1 (way A)."""
    way_a = p.number("elevator_way_a", 0, low=0, high=1) == 1
    propeller = shaft()
    if way_a:
        centre, panel_p, panel_s, moves_p, moves_s = elevator_a()
        elevator: list[hs.Part] = [centre, panel_p, panel_s]
    else:
        welded = elevator_c()
        moves_p, moves_s = welded.panels
        elevator = [welded]
    return hs.Craft(
        "sifly",
        axes=hs.Axes.BODY,
        body=hs.Body(mass_kg=PLATFORM_MASS_KG, cg_m=PLATFORM_CG_M,
                     inertia_cg_kgm2=PLATFORM_INERTIA_KGM2),
        parts=[main_foil(), mast(), hs.Pod("pod", nose_m=POD_NOSE, stations=POD_STATIONS),
               *elevator, propeller,
               hs.PointMass("ballast", BALLAST_KG, BALLAST_AT_M),
               hs.HeightRadar("a121_left", A121_LEFT_AT_M),
               hs.HeightRadar("a121_right", A121_RIGHT_AT_M),
               hs.Vn300("vn300", VN300_AT_M)],
        # The board: a rough model of fcs-sandbox2, not measured (`assets/SOURCES.md`), in the
        # axes and at the origin of this file, metres: no placement.
        hulls=[hs.Hull("board", "assets/board_hull.stl", stern_edge_x_m=BOARD_STERN_X)],
        # The same points for the web desk (display only; no physics reads it).
        display=[hs.DisplayMesh("hull.glb", hs.Placement())],
        actuators=[hs.FirstOrder("servo_p", drives=moves_p, time_constant_s=SERVO_TAU_S),
                   hs.FirstOrder("servo_s", drives=moves_s, time_constant_s=SERVO_TAU_S),
                   hs.FirstOrder("esc", drives=propeller, time_constant_s=ESC_TAU_S,
                                 rate_limit=SHAFT_RAMP_REVPS2)],
    )


def solve(p: hs.Params) -> hs.Solve:
    """The settings that this craft is solved with by default. Not a part of the craft. `p`
    gives the parameter `full_band`: 0 (T1, the default), 1 (T2), design 5.9, or 2 (T0, the
    take-off from rest; take-off design, section 3). The density and the free surface are the
    defaults, as the MiniPOC."""
    band = p.number("full_band", 0, low=0, high=2)
    if band == 2:
        # T0: T1 with a wake that is long enough from 1 m/s, and the straight wake below it.
        # Slower than real time below about 4 m/s.
        return hs.Solve(
            dt_s=0.005,
            reference_speed_ms=6.0,
            speed_range_ms=(1.0, 11.2),
            step_ratio_limits=(0.15, 2.0),  # at 1 m/s the step is fine for the lattice: 0.150
            straight_wake_below_ms=1.0,     # no source; check T2 of the take-off design
            lift="coupled",  # the lift stalls with the section table
            tables="kept")
    if band == 1:
        # T2: 20 steps for each controller period of 50 ms.
        return hs.Solve(
            dt_s=0.0025,                    # no source; step_ratio gate, design section 5.9
            reference_speed_ms=8.0,         # no source; step_ratio gate, design section 5.9
            speed_range_ms=(4.2, 15.0),     # no source; step_ratio gate, design section 5.9
            lift="coupled",  # the lift stalls with the section table
            tables="kept",                  # the drag tables of the store
        ).with_part("main_foil", chordwise=6)  # the step_ratio gate at 4.2 m/s, design 5.9
    # T1: 10 steps for each controller period of 50 ms. Above 11.2 m/s the step health line
    # `speed_line` says so.
    return hs.Solve(
        dt_s=0.005,                         # no source; step_ratio gate, design section 5.9
        reference_speed_ms=6.0,             # no source; step_ratio gate, design section 5.9
        speed_range_ms=(4.0, 11.2),         # no source; step_ratio gate, design section 5.9
        lift="coupled",  # the lift stalls with the section table
        tables="kept")                      # the drag tables of the store
