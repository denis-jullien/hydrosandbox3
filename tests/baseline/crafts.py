"""The typed crafts of the baseline, each with its solve (stage 1 of the craft in Python; the
mesh plan before Task 3 of stage 2).

Each craft is made by the helper of the existing tests where one is there. `crafts()` gives a
function for each craft name; the function gives `(vessel, plan)`. `import_report(name, vessel)`
gives the import report of a saved craft or of `defined_minipoc` (the mesh gives it to the gate
`source_position`), and
`tables(name)` gives the section tables of a craft that has them, else None.

The inputs of the simulator keys (stage 2, Task 1), each by the neutral names of
`tests/baseline/adapter.py` (the old servo or shaft name): `TRIMS` (the trim problems),
`WARP_TRIMS`, `WARP_LINEAR` and `WARP_MARCHES` (the keys on the Warp engine), `MOVED` (the
joint and flap angles of the captive solve `captive/moved` and of the cases `moved`),
`STATICS` (the joint angles of the static loads), `APPENDAGE_CASES` (the junction and pod
loads), `ACTUATED` (one step of the actuators) and `PROPELLED` (the propellers at a set
speed).

This module reaches the plan and the saved project through `adapter`.

`defined_kitefoil` is the kitefoil of `vessels/kitefoil/define.py`: it opens the STEP file and
cuts each part through the CAD binding (about 70 s). Its test has the mark `cad_slow`
(`CAD_CRAFTS`), so the default tier does not run it.

This module calls no function of the station rule (`hydrosandbox.definition.typed_shape`;
`mesh/stations.py` before stage 1) and no span function of `mesh/solve.py`: the craft
`hard_part` is made from coordinates.
Body axes: +x forward, +y starboard, +z down.
"""

from __future__ import annotations

import dataclasses
import functools
import math
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import NamedTuple

import numpy as np

import hydrosandbox as hs
from hydrosandbox.validation.wings import elliptic, rectangular
from tests.baseline import adapter
from tests.baseline.adapter import TrimCase
from tests.built_crafts import twin_elevators, two_masses
from tests.flight_craft import mass_on_joint
from tests.helpers import BODY_PART, USER_PLAN, tee, tip_plates, user_boat
from tests.table_fixture import make_table
from vessels.kitefoil import define as kitefoil_define
from vessels.minipoc import define as minipoc_define

ROOT = Path(__file__).resolve().parents[2]
TEST_TABLES = ROOT / "tests" / "data" / "tables"

type Craft = adapter.Made

CAD_CRAFTS = ("defined_kitefoil",)
"""The crafts that open a STEP file. Their tests have the mark `cad_slow`."""


def _rule_solve(vessel: adapter.Craft) -> adapter.Plan:
    """The solve with dt 5 ms, 6 m/s and the range 4 to 10 m/s, the counts of the rule of
    `hs.Solve.part` (the mesh plan of the rule before Task 3)."""
    return adapter.plan_for(vessel, dt_s=0.005, reference_speed_ms=6.0,
                            speed_range_ms=(4.0, 10.0))


def reference_boat() -> Craft:
    vessel = hs.reference_boat()
    return vessel, _rule_solve(vessel)


def small_reference_boat() -> Craft:
    """The craft and the plan of `helpers.small_reference_boat`. The helper gives the layout and
    not the plan, so these lines are a copy of its plan lines."""
    vessel = hs.reference_boat()
    plan = _rule_solve(vessel)
    plan = adapter.plan_with(plan, vessel, "front_foil", least_strips=4)
    plan = adapter.plan_with(plan, vessel, "elevator", least_strips=4)
    return vessel, plan


def user() -> Craft:
    vessel = user_boat()
    return vessel, adapter.plan_for(vessel, **USER_PLAN)


def tee_craft() -> Craft:
    """The flat T with no gap, `tee(0.0)`: the solve is the solve of its mesh."""
    vessel, made = tee(0.0)
    return vessel, made.solve


def tip_plates_craft() -> Craft:
    """The wing between two tip plates, `tip_plates(16, 8)`: the solve is the solve of its
    mesh."""
    vessel, made = tip_plates(16, 8)
    return vessel, made.solve


def saved_kitefoil() -> Craft:
    return adapter.saved_craft("kitefoil")


def saved_minipoc() -> Craft:
    """The saved MiniPOC project (`vessels/minipoc/project`) and its solve."""
    return adapter.saved_craft("minipoc")


def defined_minipoc() -> Craft:
    vessel = minipoc_define.minipoc()
    return vessel, minipoc_define.solve()


@functools.cache
def _kitefoil_project() -> hs.Project:
    """The project of `vessels/kitefoil/define.py` (`project()`: the vessel, its solve, its
    import report and its CAD binding), made one time in a process. It opens the STEP file:
    about 2 s for the file and the binding, 29 s for the cuts, 36 s for the import report."""
    return kitefoil_define.project()


def defined_kitefoil() -> Craft:
    return adapter.project_craft(_kitefoil_project())


def rectangular_wing() -> Craft:
    """The swept rectangular wing of `tests/validation/test_wings.py` (aspect ratio 6, 8 by 8
    rings, sweep 45 degrees: a kink at the root)."""
    return rectangular(aspect_ratio=6.0, chord_m=0.1, chordwise=8, spanwise=8, speed_ms=6.0,
                       sweep_rad=np.pi / 4)


def elliptic_wing() -> Craft:
    """The elliptic wing of `tests/validation/test_wings.py` (aspect ratio 20, 8 by 8 rings)."""
    return elliptic(aspect_ratio=20.0, root_chord_m=0.1, chordwise=8, spanwise=8, speed_ms=6.0)


class HardParts(NamedTuple):
    body: hs.RigidBody
    wing: hs.Foil
    mast: hs.Strut


HARD_BEND_RAD = math.radians(40.0)
"""The turn of the leading-edge line of the foil of `hard_part` at its section 2."""
HARD_SECOND_BEND_RAD = math.radians(10.0)
"""A smaller turn at section 3: below `KINK_RAD`, but the mitre is not 1 there."""
HARD_SWEEP_RAD = math.radians(10.0)
NACA4412 = hs.Airfoil.naca4("4412")
NACA0012 = hs.Airfoil.naca4("0012")


def _unit(vector: np.ndarray) -> np.ndarray:
    return vector / np.linalg.norm(vector)


def _turned(direction: np.ndarray, toward: np.ndarray, angle_rad: float) -> np.ndarray:
    """`direction` turned by `angle_rad` in the plane of `direction` and `toward`."""
    normal = _unit(toward - np.dot(toward, direction) * direction)
    return math.cos(angle_rad) * direction + math.sin(angle_rad) * normal


def hard_part() -> Craft:
    """One foil of 5 sections and one strut. The foil goes from the port tip (section 0) to the
    starboard tip (section 4). Sections 0 to 2 are on one straight line, swept by 10 degrees. At
    section 2 the line turns by 40 degrees (down and aft), at section 3 by 10 degrees more. The
    chord tapers to the two tips, the twist is different at each section, sections 0 to 2 are
    NACA 4412 and sections 3 and 4 are NACA 0012. The strut goes from z = 0 down to section 1 of
    the foil (an inner section): same leading edge, same chord, NACA 0012."""
    root = np.array([0.0, 0.0, 0.5])
    inboard = np.array([math.sin(HARD_SWEEP_RAD), math.cos(HARD_SWEEP_RAD), 0.0])
    outboard = _turned(inboard, np.array([-0.5, 0.0, 1.0]), HARD_BEND_RAD)
    tip = _turned(outboard, np.array([0.0, 1.0, 0.0]), HARD_SECOND_BEND_RAD)
    edges = (root - 0.4 * inboard, root - 0.2 * inboard, root, root + 0.2 * outboard,
             root + 0.2 * outboard + 0.2 * tip)
    chords = (0.10, 0.12, 0.14, 0.11, 0.08)
    twists = (0.01, 0.03, 0.05, 0.02, -0.01)
    airfoils = (NACA4412, NACA4412, NACA4412, NACA0012, NACA0012)
    wing = hs.Foil("wing", sections=tuple(
        hs.Section((float(e[0]), float(e[1]), float(e[2])), chord, airfoil, twist_rad=twist)
        for e, chord, twist, airfoil in zip(edges, chords, twists, airfoils, strict=True)))
    foot = edges[1]
    mast = hs.Strut("mast", sections=(
        hs.Section((float(foot[0]) + 0.02, float(foot[1]), 0.0), chords[1], NACA0012),
        hs.Section((float(foot[0]), float(foot[1]), float(foot[2])), chords[1], NACA0012)))
    vessel = hs.Vessel("hard_part", HardParts(BODY_PART, wing, mast))
    return vessel, _rule_solve(vessel)


def mass_on_joint_craft() -> Craft:
    """The reference boat with a point mass of 1.5 kg on the frame `aft_rake`, 0.3 m aft of the
    rake joint (`tests/flight_craft.mass_on_joint`): its joint load has a weight and an inertia
    term."""
    vessel, _ = mass_on_joint()
    return vessel, _rule_solve(vessel)


class TiltedParts(NamedTuple):
    body: hs.RigidBody
    mast: hs.Strut
    tilt: hs.Servo
    motor: hs.Shaft
    prop: hs.Propeller


KT = (0.503559, -0.42431, 0.125257, -0.039024)
KQ = (0.099406, -0.08904, 0.051152, -0.020949)
"""The open-water cubics of `tests/sim/test_propulsion.py`."""


def tilted_propeller() -> Craft:
    """A propeller with an open-water record on a revolute frame (`tilt`, axis y, pivot at
    (-0.1, 0, 0.4), the servo `tilt`), with the thrust axis (0.8, 0, -0.6) (not +x), driven by
    the shaft `motor`; a strut `mast` on the body (NACA 0012, from z = 0 to 0.4). The frame of
    the propeller of `tests/sim/test_propulsion.py` (`test_the_frame_moves_the_hub_and_the_axis`)
    with a lifting part, so that the craft meshes."""
    tilt = hs.Servo("tilt", time_constant_s=0.05, limits_rad=(-0.5, 0.5))
    motor = hs.Shaft("motor", time_constant_s=0.1, limits_revps=(0.0, 100.0))
    frames = hs.FrameTree()
    pod = frames.revolute("tilt", at_m=(-0.1, 0.0, 0.4), axis=(0.0, 1.0, 0.0), angle=tilt.angle)
    mast = hs.Strut("mast", sections=(hs.Section((0.0, 0.0, 0.0), 0.08, NACA0012),
                                      hs.Section((0.0, 0.0, 0.4), 0.08, NACA0012)))
    prop = hs.Propeller("prop", shaft_speed=motor.speed, diameter_m=0.1,
                        position_m=(-0.188, 0.249, 0.425), axis=(0.8, 0.0, -0.6), frame=pod,
                        open_water=hs.OpenWater(kt=KT, kq=KQ, j_range=(0.2, 1.6)))
    vessel = hs.Vessel("tilted_propeller", TiltedParts(BODY_PART, mast, tilt, motor, prop),
                       frames=frames)
    return vessel, _rule_solve(vessel)


def crafts() -> dict[str, Callable[[], Craft]]:
    """The function that makes each craft and its plan, by craft name."""
    return {
        "reference_boat": reference_boat,
        "small_reference_boat": small_reference_boat,
        "user_boat": user,
        "tee": tee_craft,
        "tip_plates": tip_plates_craft,
        "two_masses": two_masses,
        "twin_elevators": twin_elevators,
        "saved_minipoc": saved_minipoc,
        "saved_kitefoil": saved_kitefoil,
        "defined_minipoc": defined_minipoc,
        "defined_kitefoil": defined_kitefoil,
        "rectangular": rectangular_wing,
        "elliptic": elliptic_wing,
        "hard_part": hard_part,
        "mass_on_joint": mass_on_joint_craft,
        "tilted_propeller": tilted_propeller,
    }


def import_report(name: str, vessel: adapter.Craft) -> hs.ImportReport | None:
    """The import report of the craft `name`, which the mesh gets; else None. A saved craft
    gives the report of its project, as the tests give it to the mesh. `defined_minipoc` makes
    its report from `vessel` (`vessels.minipoc.define.import_report`: the deviation of each
    lifting part from the Gomboc surfaces, about 3 s). `defined_kitefoil` gives the report of
    its project, which `kitefoil_define.project()` made with `vessel` (the deviation of each
    lifting part from the CAD surface: `hydrosandbox.cad.binding.deviation`)."""
    if name == "defined_minipoc":
        return minipoc_define.import_report(vessel)
    if name == "defined_kitefoil":
        project = _kitefoil_project()
        if vessel is not adapter.project_craft(project)[0]:
            raise ValueError("crafts: the report of defined_kitefoil is for the vessel of its project")
        return adapter.project_report(project)
    folder = {"saved_minipoc": "minipoc", "saved_kitefoil": "kitefoil"}.get(name)
    return None if folder is None else adapter.saved_report(folder)


def _formula_table(airfoil: hs.Airfoil) -> hs.SectionTable:
    """The formula table of `tests/table_fixture.py` for `airfoil`, with no hinge."""
    table = make_table(hinge=None)
    return dataclasses.replace(table, section=hs.section_id(airfoil), name=airfoil.name)


def tables(name: str) -> tuple[hs.SectionTable, ...] | None:
    """The section tables of the craft `name`, or None for a craft with no tables: the tables of
    the saved project for the two saved crafts, the tables of `tests/data/tables` for the
    reference boat and the user boat, and formula tables for `hard_part` (two airfoils on one
    foil: the strips between sections 2 and 3 mix two tables)."""
    if name in ("saved_minipoc", "saved_kitefoil"):
        return adapter.saved_tables("minipoc" if name == "saved_minipoc" else "kitefoil")
    if name in ("reference_boat", "user_boat"):
        return hs.read_section_tables(TEST_TABLES / ("boat" if name == "reference_boat" else "user"))
    if name == "hard_part":
        return (_formula_table(NACA4412), _formula_table(NACA0012))
    return None


TRIMS: dict[str, TrimCase] = {
    "reference_boat": TrimCase(6.0, {"flap_port": 0.0, "flap_stbd": 0.0, "yaw": 0.0}, {},
                               ("rake", 0.02)),
    "user_boat": TrimCase(6.0, {"flap_port": 0.0, "flap_stbd": 0.0}, {}, ("pitch", 0.02)),
    "mass_on_joint": TrimCase(6.0, {"flap_port": 0.0, "flap_stbd": 0.0, "yaw": 0.0}, {},
                              ("rake", 0.02)),
}
"""The trim problem and the command step of each craft with reference-engine flight keys
(`sim/trim`, `sim/advance`), by neutral names: `reference_boat` and `mass_on_joint` have the
problem of `tests/trim_craft.boat_craft` (6 m/s; the flaps and the yaw pinned at 0; the pitch
and the rake solved). No test trims `user_boat`: its problem is the same form (6 m/s; the flaps
pinned at 0; the pitch and the servo `pitch` solved). The command step of the time march adds
0.02 rad to the rake or to the servo `pitch`. Measured reference-engine trims: `reference_boat`
150 s, `user_boat` 156 s, peak memory below 90 MB. The Jacobian, the linear model and the
MiniPOC trim are on Warp (`WARP_TRIMS`): on the reference engine one `linearize` of the
reference boat took 2351 s and one MiniPOC trim more than 200 s."""

WARP_TRIMS: dict[str, TrimCase] = {
    "reference_boat": TRIMS["reference_boat"],
    "saved_minipoc": TrimCase(6.0, {"flap_port": 0.0, "yaw_port": 0.0},
                              {"flap_stbd": "flap_port", "yaw_stbd": "yaw_port",
                               "rake_stbd": "rake_port", "shaft_stbd": "shaft_port"}),
    "user_boat": TRIMS["user_boat"],
}
"""The trim problem of each craft with Warp keys (`sim/warp/...`, `adapter.WARP`): the problem
of `tests/trim_craft.minipoc_craft` for `saved_minipoc` (6 m/s, the reference speed of its plan;
the port flap and yaw pinned at 0; the starboard commands tied to the port commands, the shafts
too; the pitch, `rake_port` and `shaft_port` solved), the problems of `TRIMS` for the reference
boat and the user boat, with no viscous record."""

WARP_LINEAR = ("reference_boat", "saved_minipoc", "user_boat")
"""The crafts of `WARP_TRIMS` with the Jacobian and the linear model of the Warp trim. The
MiniPOC has shafts that drive propellers with an open-water record: a shaft column and the
propeller speed as a linear input."""


class March(NamedTuple):
    """A time march from the Warp trim: the count of steps, the steps after which the joint
    loads are recorded, and the commands set at the start (by neutral name; the others keep the
    command of the trim)."""

    steps: int
    joint_load_steps: tuple[int, ...]
    commands: Mapping[str, float]


WARP_MARCHES: dict[str, March] = {
    "saved_minipoc": March(3, (1, 3), {"flap_port": 0.5, "rake_port": -0.2,
                                       "shaft_port": 150.0}),
}
"""The time march of each craft below `sim/warp/advance`: the MiniPOC with the command of
`flap_port` above its travel (0.5 rad, upper limit 15 deg), of `rake_port` below its travel
(-0.2 rad, lower limit -4 deg) and of `shaft_port` above its limit (150 rev/s, limit 120):
the clip of ruling T6, the propellers in the state, the joint loads of the four joints."""

MOVED: dict[str, dict[str, float]] = {
    "reference_boat": {"flap_port": 0.1, "flap_stbd": -0.07, "rake": 0.04, "yaw": 0.03},
    "small_reference_boat": {"flap_port": 0.1, "flap_stbd": -0.07, "rake": 0.04, "yaw": 0.03},
    "mass_on_joint": {"flap_port": 0.1, "flap_stbd": -0.07, "rake": 0.04, "yaw": 0.03},
    "user_boat": {"pitch": 0.1, "flap_port": 0.05, "flap_stbd": -0.03},
    "two_masses": {"yaw_stbd": 0.1, "yaw_port": -0.05, "rake_stbd": 0.2, "rake_port": -0.15},
    "twin_elevators": {"flap_stbd": 0.1, "flap_port": -0.08, "yaw_stbd": 0.05,
                       "yaw_port": -0.03, "rake_stbd": 0.08, "rake_port": -0.06},
    "saved_minipoc": {"rake_port": 0.05, "rake_stbd": -0.04, "yaw_port": 0.03,
                      "yaw_stbd": -0.02, "flap_port": 0.1, "flap_stbd": -0.06},
    "defined_minipoc": {"rake_port": 0.05, "rake_stbd": -0.04, "yaw_port": 0.03,
                        "yaw_stbd": -0.02, "flap_port": 0.1, "flap_stbd": -0.06},
    "saved_kitefoil": {"elevator": 0.1},
    "defined_kitefoil": {"elevator": 0.1},
    "rectangular": {"flap": 0.1},
    "elliptic": {"flap": 0.1},
    "tilted_propeller": {"tilt": 0.3},
}
"""For each craft with a joint or a flap (a servo of today), a non-zero angle (rad) of each
turned thing by neutral name, inside its limits, a different value on each side: the captive
solve `captive/moved`, the appendage loads `sim/appendage_loads/moved` and the new cases
`moved` of `STATICS`. The recorder refuses a craft with a turned thing that is not here or
that has the angle 0."""

STATICS: dict[str, dict[str, tuple[dict[str, float], float, float]]] = {
    "reference_boat": {
        "rest": ({}, 0.0, 0.0),
        "moved": (MOVED["reference_boat"], 0.02, 0.05),
    },
    "defined_minipoc": {
        "rest": ({}, 0.0, 0.0),
        "moved": (MOVED["defined_minipoc"], 0.02, 0.05),
    },
    "twin_elevators": {
        "rest": ({}, 0.0, 0.0),
        "moved": (MOVED["twin_elevators"], 0.02, 0.05),
    },
    "saved_minipoc": {
        "rest": ({}, 0.0, 0.0),
        "moved": ({"rake_port": 0.05, "rake_stbd": -0.04, "yaw_port": 0.03, "yaw_stbd": -0.02,
                   "flap_port": 0.1}, 0.02, 0.05),
    },
    "two_masses": {
        "rest": ({}, 0.0, 0.0),
        "moved": ({"yaw_stbd": 0.1, "yaw_port": -0.05, "rake_stbd": 0.2, "rake_port": -0.15},
                  0.02, 0.05),
    },
    "user_boat": {
        "rest": ({}, 0.0, 0.0),
        "moved": ({"pitch": 0.1, "flap_port": 0.05}, 0.02, 0.05),
    },
}
"""For each craft, the cases of the static loads: the joint angles by neutral name (0 for
another), the roll and the pitch in rad. The cases of `reference_boat`, `defined_minipoc`
(the inertia from radii, ruling T8) and `twin_elevators` (the child rake joint 0.05 m below
its yaw joint) take the angles of `MOVED`."""

APPENDAGE_CASES: dict[str, tuple[str, ...]] = {
    "reference_boat": ("rest",),
    "user_boat": ("rest", "moved"),
    "saved_minipoc": ("rest", "moved"),
}
"""For each craft with section tables, the cases of the junction and pod loads at the body
velocity `record.NU` (`sim/appendage_loads/<case>`): `rest` at zero angles, `moved` at the
angles of `MOVED`. The user boat has its pod on the fixed, turned frame `fuselage` and its
junction on the frame `tail`; the MiniPOC has junctions on its rake frames."""

ACTUATED: dict[str, tuple[dict[str, float], dict[str, float], dict[str, float]]] = {
    "saved_minipoc": (
        {"flap_port": 0.5, "flap_stbd": -0.05, "rake_port": -0.2, "rake_stbd": 0.1,
         "yaw_port": 0.2, "yaw_stbd": -0.1, "shaft_port": 150.0, "shaft_stbd": 40.0},
        {"flap_port": 0.1, "rake_port": 0.05, "yaw_stbd": -0.1},
        {"shaft_port": 30.0, "shaft_stbd": 30.0},
    ),
}
"""For each craft, one step of the actuators: the commands, the angles before the step and the
speeds before the step, by neutral name. The commands of `flap_port`, `rake_port` and
`shaft_port` are outside their limits."""

PROPELLED: dict[str, tuple[dict[str, float], dict[str, float]]] = {
    "saved_minipoc": ({"rake_port": 0.05, "rake_stbd": -0.04, "yaw_port": 0.03,
                       "yaw_stbd": -0.02}, {"shaft_port": 30.0, "shaft_stbd": 25.0}),
    "tilted_propeller": ({"tilt": 0.3}, {"motor": 60.0}),
}
"""For each craft with an open-water record, the joint angles and the shaft speeds (rev/s) by
neutral name of the propeller loads, at the body velocity `record.NU`. The propeller of
`tilted_propeller` is on a revolute frame at 0.3 rad: the frame moves its hub and its axis."""
