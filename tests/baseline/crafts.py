"""The typed crafts of the baseline, each with its solve (stage 1 of the craft in Python; the
mesh plan before Task 3 of stage 2).

Each craft is made by the helper of the existing tests where one is there. `crafts()` gives a
function for each craft name; the function gives `(craft, solve)`. `tables(name)` gives the section tables of a craft that has them, else None.

The inputs of the simulator keys (stage 2, Task 1), each by the neutral names of
`tests/baseline/adapter.py` (the old servo or shaft name): `TRIMS` (the trim problems on the
reference engine), `WARP_TRIMS`, `WARP_LINEAR`,
`WARP_MARCHES` and `WARP_VISCOUS` (the keys on the Warp engine), `RESULT_CASES` (the cases
through the simulator; stage 3), `MOVED` (the
joint and flap angles of the captive solve `captive/moved` and of the cases `moved`),
`STATICS` (the joint angles of the static loads), `APPENDAGE_CASES` (the junction and pod
loads), `ACTUATED` (one step of the actuators), `ACTUATOR_LIMITS` (one step of the actuators
with limits of their own) and `PROPELLED` (the propellers at a set speed).

This module reaches the plan and the saved project through `adapter`.

The crafts `defined_minipoc` and `defined_kitefoil` (the crafts of the two `define.py` of
`vessels/`) were removed in stage 3, Task 9, with their source (ruling W4; `rulings.md`).

`file_minipoc_gomboc` and `file_kitefoil` are the craft files of `vessels/` (`hs.load`; stage 3,
Task 9), with the solve of the file and no drag tables (ruling X25). `file_sifly` is the SiFly
craft file `vessels/sifly/sifly.py` (way C, T1), loaded in the same way (ruling PR10 of the SiFly
craft plan): it is the one craft of the baseline with moving panels. `file_kitefoil` cuts the solids of
its STEP file (about 100 s for its keys): it is in `CAD_CRAFTS` (its test has the mark
`cad_slow`, so the default tier does not run it), and its mesh gets a store in a
new temporary folder (`store`).

This module calls no function of the station rule (`hydrosandbox.definition.typed_shape`;
`mesh/stations.py` before stage 1) and no span function of `mesh/solve.py`: the craft
`hard_part` is made from coordinates.
Body axes: +x forward, +y starboard, +z down.
"""

from __future__ import annotations

import dataclasses
import math
import tempfile
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import NamedTuple

import numpy as np

import hydrosandbox as hs
from hydrosandbox.cad import solid_file
from hydrosandbox.store import Store
from hydrosandbox.validation.wings import elliptic, rectangular
from tests.baseline import adapter
from tests.baseline.adapter import TrimCase
from tests.built_crafts import twin_elevators, two_masses
from tests.flight_craft import mass_on_joint
from tests.helpers import BODY_PART, USER_PLAN, tee, tip_plates, user_boat
from tests.table_fixture import make_table

ROOT = Path(__file__).resolve().parents[2]
TEST_TABLES = ROOT / "tests" / "data" / "tables"

type Made = adapter.Made

CAD_CRAFTS = ("file_kitefoil",)
"""The crafts that open a STEP file. Their tests have the mark `cad_slow`."""

FILE_CRAFTS = ("file_minipoc_gomboc", "file_kitefoil")
"""The crafts of the craft files of `vessels/` (`hs.load`; stage 3, Task 9) whose parts are not
typed (a `.foil` file, a STEP file). `file_sifly` is not here: its parts are typed sections."""


def _rule_solve(craft: adapter.Craft) -> adapter.Plan:
    """The solve with dt 5 ms, 6 m/s and the range 4 to 10 m/s, the counts of the rule of
    `hs.Solve.part` (the mesh plan of the rule before Task 3)."""
    return adapter.plan_for(craft, dt_s=0.005, reference_speed_ms=6.0,
                            speed_range_ms=(4.0, 10.0))


def reference_boat() -> Made:
    craft = hs.reference_boat()
    return craft, _rule_solve(craft)


def small_reference_boat() -> Made:
    """The craft and the plan of `helpers.small_reference_boat`. The helper gives the layout and
    not the plan, so these lines are a copy of its plan lines."""
    craft = hs.reference_boat()
    solve = _rule_solve(craft)
    solve = adapter.plan_with(solve, craft, "front_foil", least_strips=4)
    solve = adapter.plan_with(solve, craft, "elevator", least_strips=4)
    return craft, solve


def user() -> Made:
    craft = user_boat()
    return craft, adapter.plan_for(craft, **USER_PLAN)


def tee_craft() -> Made:
    """The flat T with no gap, `tee(0.0)`: the solve is the solve of its mesh."""
    craft, made = tee(0.0)
    return craft, made.solve


def tip_plates_craft() -> Made:
    """The wing between two tip plates, `tip_plates(16, 8)`: the solve is the solve of its
    mesh."""
    craft, made = tip_plates(16, 8)
    return craft, made.solve


def saved_kitefoil() -> Made:
    """The frozen typed kitefoil (`tests/data/crafts/kitefoil_typed`, the copy of
    `vessels/kitefoil/project` at commit 8f7404a; ruling W1 of stage 3) and its solve."""
    return adapter.saved_craft("kitefoil")


def saved_minipoc() -> Made:
    """The frozen typed MiniPOC (`tests/data/crafts/minipoc_typed`, the copy of
    `vessels/minipoc/project` at commit 8f7404a; ruling W1 of stage 3) and its solve."""
    return adapter.saved_craft("minipoc")


def _loaded(path: str) -> Made:
    """The craft of the craft file `path` (from the root of the repository) and its solve with no
    drag tables (ruling X25 of the stage 3 plan: the kept tables need the `tables` environment,
    which the default tests do not have). The values written in the craft file: `params={}`
    reads no params file (`hs.load`), so a params file beside the craft file moves no key."""
    loaded = hs.load(ROOT / path, params={})
    if loaded.solve is None:
        raise ValueError(f"crafts: the craft file {path} has no solve")
    return loaded.craft, loaded.solve.with_(tables=None)


def file_minipoc_gomboc() -> Made:
    """The MiniPOC craft file `vessels/minipoc/minipoc.py` (its parts from two `.foil` files).
    Its name was `file_minipoc` before the three Gomboc values of B1 (2026-12-07, ruling R2 in
    `rulings.md`): the old craft was removed whole and this craft was added new."""
    return _loaded("vessels/minipoc/minipoc.py")


def file_sifly() -> Made:
    """The SiFly craft file `vessels/sifly/sifly.py` (way C: the welded elevator with the moving
    panels `elevator_p` and `elevator_s`; T1, `dt_s` 5 ms). No drag tables and no store (ruling
    PR10 of the SiFly craft plan); the kept tables of the SiFly are not in the repository."""
    return _loaded("vessels/sifly/sifly.py")


def file_kitefoil() -> Made:
    """The kitefoil craft file `vessels/kitefoil/kitefoil.py` (its lifting parts cut from the
    solids of its STEP file; a first build takes about 70 s, docs/validation/stage3.md). The
    memory of the kept cuts of the process is emptied first: a cut near the seam of the
    stabiliser can depend on the cuts made before it in one session
    (`hydrosandbox.cad.solid_file`, rule K0), so each record starts from an empty memory and an
    empty store (`store`)."""
    solid_file.forget()
    craft, solve = _loaded("vessels/kitefoil/kitefoil.py")
    return craft, solve.with_(free_surface="none")  # `NO_HEIGHT`


_STORES: dict[str, tempfile.TemporaryDirectory[str]] = {}
"""The temporary folder of the store of each craft of `CAD_CRAFTS` in this process."""


def store(name: str) -> Store | None:
    """The store of the kept results of the craft `name` that the mesh of the recorder gets: for
    `file_kitefoil` a store in a new temporary folder (one in a process; removed at the end of
    the process), so that no key depends on cuts kept by an earlier run; else None."""
    if name != "file_kitefoil":
        return None
    if name not in _STORES:
        _STORES[name] = tempfile.TemporaryDirectory(prefix="hs_baseline_store_")
    return Store(Path(_STORES[name].name))


def rectangular_wing() -> Made:
    """The swept rectangular wing of `tests/validation/test_wings.py` (aspect ratio 6, 8 by 8
    rings, sweep 45 degrees: a kink at the root)."""
    return rectangular(aspect_ratio=6.0, chord_m=0.1, chordwise=8, spanwise=8, speed_ms=6.0,
                       sweep_rad=np.pi / 4)


def elliptic_wing() -> Made:
    """The elliptic wing of `tests/validation/test_wings.py` (aspect ratio 20, 8 by 8 rings)."""
    return elliptic(aspect_ratio=20.0, root_chord_m=0.1, chordwise=8, spanwise=8, speed_ms=6.0)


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


def hard_part() -> Made:
    """One foil of 5 sections and one strut. The foil goes from the port tip (section 0) to the
    starboard tip (section 4). Sections 0 to 2 are on one straight line, swept by 10 degrees. At
    section 2 the line turns by 40 degrees (down and aft), at section 3 by 10 degrees more. The
    chord tapers to the two tips, the twist is different at each section, sections 0 to 2 are
    NACA 4412 and sections 3 and 4 are NACA 0012. The strut goes from z = 0 down to section 1 of
    the foil (an inner section): same leading edge, same chord, NACA 0012. Its last end is
    declared on the foil (`ends_on`)."""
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
        hs.Section((float(foot[0]), float(foot[1]), float(foot[2])), chords[1], NACA0012)),
        ends_on={"last": wing})
    craft = hs.Craft("hard_part", [wing, mast], body=BODY_PART)
    return craft, _rule_solve(craft).with_(free_surface="none")  # `NO_HEIGHT`


def mass_on_joint_craft() -> Made:
    """The reference boat with a point mass of 1.5 kg on the joint `rake`, 0.3 m aft of the
    rake joint (`tests/flight_craft.mass_on_joint`): its joint load has a weight and an inertia
    term."""
    craft, _ = mass_on_joint()
    return craft, _rule_solve(craft)


KT = (0.503559, -0.42431, 0.125257, -0.039024)
KQ = (0.099406, -0.08904, 0.051152, -0.020949)
"""The open-water cubics of `tests/sim/test_propulsion.py`."""


def tilted_propeller() -> Made:
    """A propeller with an open-water record on the joint `tilt` (axis y, pivot at
    (-0.1, 0, 0.4)), with the thrust axis (0.8, 0, -0.6) (not +x), with the actuator `prop`
    (the shaft `motor` before Task 5, neutral name `motor`); a strut `mast` on the body (NACA 0012, from z = 0 to 0.4). The frame of
    the propeller of `tests/sim/test_propulsion.py` (`test_the_frame_moves_the_hub_and_the_axis`)
    with a lifting part, so that the craft meshes."""
    tilt = hs.Joint("tilt", (-0.1, 0.0, 0.4), (0.0, 1.0, 0.0), limits_rad=(-0.5, 0.5))
    mast = hs.Strut("mast", sections=(hs.Section((0.0, 0.0, 0.0), 0.08, NACA0012),
                                      hs.Section((0.0, 0.0, 0.4), 0.08, NACA0012)))
    prop = hs.Propeller("prop", (-0.188, 0.249, 0.425), 0.1, limits_revps=(0.0, 100.0),
                        axis=(0.8, 0.0, -0.6), on=tilt,
                        open_water=hs.OpenWater(kt=KT, kq=KQ, j_range=(0.2, 1.6)))
    actuators = [hs.FirstOrder("tilt", tilt, 0.05), hs.FirstOrder("prop", prop, 0.1)]
    craft = hs.Craft("tilted_propeller", [mast, prop], body=BODY_PART, actuators=actuators)
    return craft, _rule_solve(craft).with_(free_surface="none")  # `NO_HEIGHT`


HEIGHTS: dict[str, float] = {
    "reference_boat": 0.30,
    "small_reference_boat": 0.30,
    "mass_on_joint": 0.30,
    "user_boat": 0.45,
    "file_minipoc_gomboc": 0.15,
    "file_sifly": 0.20,
}
"""The height of the body origin above calm water (m) of each craft whose solve has a free
surface (the default "wave" of `hs.Solve`, decision D1 of the free-surface design): the captive
solves, the cases through the simulator and the trims of the craft take it. Only the SiFly height
has a source; the others are ride heights of the tests (cost if wrong: other baseline values, no
physics).
- The reference boat (and its two copies `small_reference_boat` and `mass_on_joint`): 0.30 m,
  the height of the free-surface tests and record (`BOAT_HEIGHT_M` of
  `scripts/validate_free_surface.py`, `SURFACE_HEIGHT_M` of `tests/sim/test_linearize.py`): the
  foils (body z 0.45 m) 0.15 m deep, the struts through the plane.
- The user boat: 0.45 m, so that its foils (body z 0.6 m) are 0.15 m deep, as those of the
  reference boat.
- The MiniPOC craft file: 0.15 m, the ride height of check S1 (task 11; `MINIPOC_HEIGHT_M` of
  the same script).
- The SiFly craft file: 0.20 m, the trim height of the S2 definition (`P/definition.py:20`, SiFly
  design 5.12; `HEIGHT_M` of `vessels/sifly/plant.py`). This one height has a source.
A captive case takes its incidence as pitch (`adapter.level_pitch`)."""

NO_HEIGHT = ("hard_part", "tilted_propeller", "file_kitefoil")
"""The crafts with a default solve that set `free_surface="none"`: no source and no test gives
them a ride height (`hard_part` is a bent part made from coordinates, `tilted_propeller` a
propeller frame on one strut, the kitefoil has no ride height in a test or a record). The test
crafts `tee`, `tip_plates`, `two_masses` and `twin_elevators` set "none" in their helpers (the
checks of stages 2 and 3 in unbounded water), the validation wings `rectangular` and `elliptic`
in `hydrosandbox.validation.wings`, and the documents of the two saved crafts have no
`free_surface` field, which reads as "none" (carry C4 of the free-surface plan)."""


def crafts() -> dict[str, Callable[[], Made]]:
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
        "file_minipoc_gomboc": file_minipoc_gomboc,
        "file_kitefoil": file_kitefoil,
        "file_sifly": file_sifly,
        "rectangular": rectangular_wing,
        "elliptic": elliptic_wing,
        "hard_part": hard_part,
        "mass_on_joint": mass_on_joint_craft,
        "tilted_propeller": tilted_propeller,
    }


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
                               ("rake", 0.02), HEIGHTS["reference_boat"]),
}
"""The trim problem and the command step of each craft with reference-engine flight keys
(`sim/trim`, `sim/advance`), by neutral names: `reference_boat` has the problem of
`tests/trim_craft.boat_craft` (6 m/s; the flaps and the yaw pinned at 0; the pitch and the rake
solved). The command step of the time march adds 0.02 rad to the rake. Measured reference-engine
trim: 150 s, peak memory below 90 MB. The Jacobian, the linear model and the MiniPOC trim are on
Warp (`WARP_TRIMS`): on the reference engine one `linearize` of the reference boat took 2351 s
and one MiniPOC trim more than 200 s.

The reference-engine flight keys of `user_boat` and `mass_on_joint` and the reference-engine
viscous flight keys of `reference_boat` (`sim/viscous`) were removed on 2026-12-04 (the owner's
decision, the test diet; `rulings.md`): the reference engine keeps the flight of the reference
boat. The two crafts keep a Warp flight (`WARP_TRIMS`, `WARP_LINEAR`, `WARP_MARCHES`: the
march of their removed keys on Warp). The viscous flight is on Warp (`WARP_VISCOUS`)."""

USER_BOAT_TRIM = TrimCase(6.0, {"flap_port": 0.0, "flap_stbd": 0.0}, {}, ("pitch", 0.02),
                          HEIGHTS["user_boat"])
"""The trim problem of `user_boat` on Warp (no other test trims it): 6 m/s; the flaps pinned at
0; the pitch and the joint `pitch` solved."""

MASS_ON_JOINT_TRIM = TrimCase(6.0, {"flap_port": 0.0, "flap_stbd": 0.0, "yaw": 0.0}, {},
                              ("rake", 0.02), HEIGHTS["mass_on_joint"])
"""The trim problem of `mass_on_joint` on Warp: the problem of its reference-engine trim before
2026-12-04 (the problem of `tests/trim_craft.boat_craft`: 6 m/s; the flaps and the yaw pinned
at 0; the pitch and the rake solved)."""

MINIPOC_TRIM = TrimCase(6.0, {"flap_port": 0.0, "yaw_port": 0.0},
                        {"flap_stbd": "flap_port", "yaw_stbd": "yaw_port",
                         "rake_stbd": "rake_port", "shaft_stbd": "shaft_port"})
"""The trim problem of `tests/trim_craft.minipoc_craft` for `saved_minipoc` (6 m/s, the
reference speed of its plan; the port flap and yaw pinned at 0; the starboard commands tied to
the port commands, the shafts too; the pitch, `rake_port` and `shaft_port` solved)."""

WARP_TRIMS: dict[str, TrimCase] = {
    "reference_boat": TRIMS["reference_boat"],
    "saved_minipoc": MINIPOC_TRIM,
    "user_boat": USER_BOAT_TRIM,
    "mass_on_joint": MASS_ON_JOINT_TRIM,
    "saved_kitefoil": TrimCase(4.0, {}, {}),
    "file_minipoc_gomboc": MINIPOC_TRIM._replace(height_m=HEIGHTS["file_minipoc_gomboc"]),
}
"""The trim problem of each craft with Warp keys (`sim/warp/...`, `adapter.WARP`): `MINIPOC_TRIM`
for `saved_minipoc`, the problem of `TRIMS` for the reference boat and `USER_BOAT_TRIM` for the
user boat, with no viscous record. `mass_on_joint` (added 2026-12-04, when its reference-engine
flight keys were removed): `MASS_ON_JOINT_TRIM`, no viscous record. `saved_kitefoil` (stage 3, Task 1): 4 m/s, the reference speed of its plan; the
pitch and the command of its one flap `elevator` solved; no viscous record. The crafts
`two_masses` and `twin_elevators` have no straight trim: `two_masses` lifts on two vertical
struts only (rank 1 for 2 unknowns, `RankDeficient`), and `twin_elevators` has its two lifting
foils at x = -0.8 m with the centre of gravity at x = 0, so the lift cannot balance the weight
and the pitch moment at one time (`TrimFailed`, the pitch went to 24 rad; measured 2026-12-03,
the yaw joints pinned at 0, the port commands tied to the starboard commands)."""

WARP_VISCOUS: dict[str, TrimCase] = {
    "saved_minipoc": MINIPOC_TRIM._replace(step=("rake_port", 0.02)),
}
"""The trim problem and the command step of each craft with Warp viscous flight keys
(`sim/warp/viscous/trim`, `sim/warp/viscous/advance`; stage 3, Task 1): the frozen MiniPOC with
its section tables in the setting "tripped" (`MINIPOC_TRIPPED` of `tests/sim/test_trim_force_x.py`
is this trim), then 5 steps with 0.02 rad added to the command of `rake_port`."""

WARP_LINEAR = ("reference_boat", "saved_minipoc", "user_boat", "mass_on_joint")
"""The crafts of `WARP_TRIMS` with the Jacobian and the linear model of the Warp trim. The
MiniPOC has shafts that drive propellers with an open-water record: a shaft column and the
propeller speed as a linear input."""


class March(NamedTuple):
    """A time march from the Warp trim: the count of steps, the steps after which the joint
    loads are recorded, the commands set at the start (by neutral name; the others keep the
    command of the trim), and a command step (`step`: a neutral name and an angle added to the
    command of the trim; None: no step)."""

    steps: int
    joint_load_steps: tuple[int, ...]
    commands: Mapping[str, float]
    step: tuple[str, float] | None = None


WARP_MARCHES: dict[str, March] = {
    "saved_minipoc": March(3, (1, 3), {"flap_port": 0.5, "rake_port": -0.2,
                                       "shaft_port": 150.0}),
    "saved_kitefoil": March(5, (1, 5), {"elevator": 0.3}),
    "user_boat": March(5, (1, 5), {}, USER_BOAT_TRIM.step),
    "mass_on_joint": March(5, (1, 5), {}, MASS_ON_JOINT_TRIM.step),
}
"""The time march of each craft below `sim/warp/advance`: the MiniPOC with the command of
`flap_port` above its travel (0.5 rad, upper limit 15 deg), of `rake_port` below its travel
(-0.2 rad, lower limit -4 deg) and of `shaft_port` above its limit (150 rev/s, limit 120):
the clip of ruling T6, the propellers in the state, the joint loads of the four joints. The
kitefoil (stage 3, Task 1): 5 steps with the command of `elevator` set to 0.3 rad (the trim
gives about 0.296 rad; the travel is 0 to 0.349 rad); it has no joint, so no joint load.
`user_boat` and `mass_on_joint`: the march of their reference-engine flight keys that were
removed on 2026-12-04, on Warp: 5 steps with 0.02 rad added to the command of the trim of the
joint `pitch` (`user_boat`) or `rake` (`mass_on_joint`), the joint loads after steps 1 and 5.
The march starts from the Warp trim, not from the reference-engine trim."""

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
    "file_minipoc_gomboc": {"rake_port": 0.05, "rake_stbd": -0.04, "yaw_port": 0.03,
                     "yaw_stbd": -0.02, "flap_port": 0.1, "flap_stbd": -0.06},
    "saved_kitefoil": {"elevator": 0.1},
    "file_kitefoil": {"elevator": 0.1},
    "file_sifly": {"elevator_p": 0.1, "elevator_s": -0.07},
    "tilted_propeller": {"tilt": 0.3},
}
"""For each craft with a joint or a flap, a non-zero angle (rad) of each
turned thing by neutral name, inside its limits, a different value on each side: the captive
solve `captive/moved`, the appendage loads `sim/appendage_loads/moved` and the new cases
`moved` of `STATICS`. The recorder refuses a craft with a turned thing that is not here or
that has the angle 0. The validation wings `rectangular` and `elliptic` have no flap, so no
turned thing and no entry here (ruling T19: before Task 5 a servo `flap` that drove nothing had
the angle 0.1 rad here)."""

RESULT_CASES: dict[str, tuple[dict[str, float], int]] = {
    "reference_boat": (MOVED["reference_boat"], 5),
    "saved_minipoc": (MOVED["saved_minipoc"], 5),
    "two_masses": (MOVED["two_masses"], 5),
    "twin_elevators": (MOVED["twin_elevators"], 5),
}
"""The cases through the simulator (`sim/result/...`; stage 3, Task 1), on the reference engine
with the section tables of the craft (`tables`; none for `two_masses` and `twin_elevators`):
the joint and flap angles by neutral name (those of `MOVED`) and the count of steps of the
prescribed case, at the held body velocity `record.NU`. `two_masses` (point masses on joints:
`cg_m`) and `twin_elevators` (a part flap on a foil on nested joints: the wrench about the
centre of gravity) have no trim, so this is their only path through `Result` (fix round 1 of
Task 1, ruling X1)."""

STATICS: dict[str, dict[str, tuple[dict[str, float], float, float]]] = {
    "reference_boat": {
        "rest": ({}, 0.0, 0.0),
        "moved": (MOVED["reference_boat"], 0.02, 0.05),
    },
    "file_minipoc_gomboc": {
        "rest": ({}, 0.0, 0.0),
        "moved": (MOVED["file_minipoc_gomboc"], 0.02, 0.05),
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
another), the roll and the pitch in rad. The cases of `reference_boat`, `file_minipoc_gomboc`
(the inertia from radii, ruling T8; `defined_minipoc` before stage 3, Task 9) and
`twin_elevators` (the child rake joint 0.05 m below
its yaw joint) take the angles of `MOVED`."""

APPENDAGE_CASES: dict[str, tuple[str, ...]] = {
    "reference_boat": ("rest",),
    "user_boat": ("rest", "moved"),
    "saved_minipoc": ("rest", "moved"),
}
"""For each craft with section tables, the cases of the junction and pod loads at the body
velocity `record.NU` (`sim/appendage_loads/<case>`): `rest` at zero angles, `moved` at the
angles of `MOVED`. The user boat has its pod on the turned mount `fuselage` and its
junction on the joint `pitch`; the MiniPOC has junctions on its rake joints."""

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

ACTUATOR_LIMITS: dict[str, tuple[dict[str, tuple[float, float]], dict[str, float],
                                  dict[str, float], dict[str, float]]] = {
    "tilted_propeller": (
        {"tilt": (-0.2, 0.3), "motor": (10.0, 60.0)},
        {"tilt": 0.45, "motor": 90.0},
        {"tilt": 0.1},
        {"motor": 30.0},
    ),
}
"""For each craft, one step of the actuators with limits of their own (ruling T6: the command
is clipped to the limits of the actuator when it has them): the limits of the actuator of each
moved thing (inside the travel: `tilt` -0.5 to 0.5 rad, the propeller 0 to 100 rev/s), then the
commands, the angles before the step and the speeds before the step, all by neutral name (ruling
F3 of stage 2: the limits were by actuator name, `prop` for the actuator of `motor`, before
stage 3). Each command is above the
limit of its actuator and inside the travel, so the clip to the actuator limit and the clip to
the travel give different values. The craft is `with_actuator_limits(craft, limits)`."""


def with_actuator_limits(craft: hs.Craft, limits: dict[str, tuple[float, float]]) -> hs.Craft:
    """`craft` with each actuator made again with the limits of `limits` (by the neutral name of
    the moved thing of the actuator, `adapter.actuator_names`; an actuator whose thing is not
    named keeps no limits; a name that is not a moved thing is refused). The parts and the body
    are those of `craft` (body axes)."""
    names = adapter.actuator_names(craft)
    unknown = sorted(set(limits) - set(names.values()))
    if unknown:
        raise KeyError(f"crafts: {', '.join(unknown)} of {craft.name} are not moved things")
    actuators = [hs.FirstOrder(act.name, list(act.drives), act.time_constant_s,
                               limits=limits.get(names[act.name]), rate_limit=act.rate_limit)
                 for act in craft.actuators]
    return hs.Craft(craft.name, list(craft.parts), body=craft.body, actuators=actuators)


PROPELLED: dict[str, tuple[dict[str, float], dict[str, float]]] = {
    "saved_minipoc": ({"rake_port": 0.05, "rake_stbd": -0.04, "yaw_port": 0.03,
                       "yaw_stbd": -0.02}, {"shaft_port": 30.0, "shaft_stbd": 25.0}),
    "tilted_propeller": ({"tilt": 0.3}, {"motor": 60.0}),
}
"""For each craft with an open-water record, the joint angles and the shaft speeds (rev/s) by
neutral name of the propeller loads, at the body velocity `record.NU`. The propeller of
`tilted_propeller` is on a revolute frame at 0.3 rad: the frame moves its hub and its axis."""
