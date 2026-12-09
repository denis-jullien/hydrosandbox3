"""Crafts built in Python for the tests: small crafts made from typed sections, and the frozen
typed MiniPOC and kitefoil. The small crafts are not real crafts and they are not copies of a
YAML craft. Body axes: +x forward, +y starboard, +z down.

The frozen typed crafts (ruling W1 of stage 3) are copies of `vessels/minipoc/project` and
`vessels/kitefoil/project` at commit 8f7404a: `tests/data/crafts/minipoc_typed/` and
`tests/data/crafts/kitefoil_typed/` (the craft, the solve, the section tables and the import
report). The CAD binding of the kitefoil (`cad_binding.json`) was dropped in stage 3, Task 7: it
held the deleted `AxesMap`, and no test read it. A test that needs the typed MiniPOC or kitefoil for a
number that must not move reads them through `typed_project`, `typed_tables`, `typed_minipoc`
and `typed_kitefoil`. The folders under `vessels/` are written again from the craft files in
stage 3; these copies do not change.

This file is a key path of the stamp of the stored test results (`tests/oracle.py`
`KEY_PATHS`): each edit of it makes all the stored results again on the next run.

The port copy of a mirrored part is the mirror image of the starboard copy in the plane y = 0
(`hydrosandbox.definition.reflection.reflect`): each leading edge gets y -> -y and the sections
go in the opposite order, so the upper side stays up. The eta range of a flap names the mirrored
place: (1 - to, 1 - from). The axis of a mirrored joint is `reflected_axis(axis, False)`,
(-ax, ay, -az): equal angles give mirror-image motions.
"""

from pathlib import Path

import hydrosandbox as hs
from hydrosandbox.definition.reflection import reflect, reflected_axis

ROOT = Path(__file__).resolve().parents[1]

NACA0012 = hs.Airfoil.naca4("0012")
NACA4412 = hs.Airfoil.naca4("4412")


def _body() -> hs.Body:
    return hs.Body(mass_kg=70.0, cg_m=(0.0, 0.0, 0.0),
                   inertia_cg_kgm2=((15.0, 0.0, 0.0), (0.0, 30.0, 0.0), (0.0, 0.0, 32.0)))


def _plan(craft: hs.Craft) -> hs.Solve:
    del craft  # the counts of the rule come when the mesh asks for them
    # "none": a check of stages 2 and 3 in unbounded water (free-surface design D1).
    return hs.Solve(dt_s=0.005, reference_speed_ms=6.0, speed_range_ms=(4.0, 10.0),
                    free_surface="none")


YAW_AXIS = (0.0, 0.0, 1.0)
"""The axis of a starboard yaw joint: z."""
RAKE_AXIS = (0.0, 1.0, 0.0)
"""The axis of a starboard rake joint: y."""


def two_masses() -> tuple[hs.Craft, hs.Solve]:
    """Two rudders, each on a rake joint (`rake_stbd`, `rake_port`, axis y, pivots at
    (-0.8, +-0.3, 0)). The parent of each rake joint is a yaw joint (`yaw_stbd` axis z,
    `yaw_port` axis -z) at the same pivot. A point mass of 0.5 kg on each rake joint, half way
    down its rudder at the trailing edge: aft of and below the centre of gravity of the body. A
    height radar on the body and a propeller. The actuators in the order of the servos and the
    shaft before Task 5: yaw_stbd, yaw_port, rake_stbd, rake_port, prop (the shaft `motor`)."""
    yaw_stbd = hs.Joint("yaw_stbd", (-0.8, 0.3, 0.0), YAW_AXIS, limits_rad=(-0.35, 0.35))
    yaw_port = hs.Joint("yaw_port", (-0.8, -0.3, 0.0), reflected_axis(YAW_AXIS, False),
                        limits_rad=(-0.35, 0.35))
    stbd = hs.Joint("rake_stbd", (-0.8, 0.3, 0.0), RAKE_AXIS, limits_rad=(-0.3, 0.3),
                    parent=yaw_stbd)
    port = hs.Joint("rake_port", (-0.8, -0.3, 0.0), reflected_axis(RAKE_AXIS, False),
                    limits_rad=(-0.3, 0.3), parent=yaw_port)
    sections = (hs.Section((-0.8, 0.3, 0.0), 0.08, NACA0012),     # from the top to the foot
                hs.Section((-0.8, 0.3, 0.4), 0.08, NACA0012))
    prop = hs.Propeller("prop", (-0.3, 0.0, 0.3), 0.1, limits_revps=(0.0, 100.0))
    parts = [
        hs.Strut("rudder_stbd", sections=sections, on=stbd),
        hs.Strut("rudder_port", sections=reflect(sections), on=port),
        hs.PointMass("rudder_mass_stbd", 0.5, (-0.88, 0.3, 0.2), on=stbd),
        hs.PointMass("rudder_mass_port", 0.5, (-0.88, -0.3, 0.2), on=port),
        hs.HeightRadar("radar", (0.5, 0.0, -0.05)),
        prop,
    ]
    actuators = [
        hs.FirstOrder("yaw_stbd", yaw_stbd, 0.05),
        hs.FirstOrder("yaw_port", yaw_port, 0.05),
        hs.FirstOrder("rake_stbd", stbd, 0.05),
        hs.FirstOrder("rake_port", port, 0.05),
        hs.FirstOrder("prop", prop, 0.1),
    ]
    craft = hs.Craft("two_masses", parts, body=_body(), actuators=actuators)
    return craft, _plan(craft)


def twin_elevators() -> tuple[hs.Craft, hs.Solve]:
    """An aft foil set under each hull: a rudder and an elevator (NACA 4412, tapered and
    twisted) on the joint `rake_<side>` (axis y), a child of the joint `yaw_<side>` (axis z on
    starboard, -z on port, pivots at (-0.8, +-0.6, 0)); the rake joint is 0.05 m below its yaw
    joint, at (-0.8, +-0.6, 0.05). The elevator has one flap (hinge at 0.75 chord, eta 0 to 0.4
    on starboard, from its inboard end) with its actuator. The rudder foot stands on the middle
    section of the elevator: declared by `ends_on` (the last end of the starboard rudder; the
    first end of the port rudder, whose sections `reflect` lists in the other order).

    The solve fails the gate `step_ratio` on the two elevators (U dt / trailing ring chord above 2
    at 10 m/s), so `hs.mesh` raises `GateFailed`: a test meshes it with `hs.mesh_unchecked`."""
    yaw_stbd = hs.Joint("yaw_stbd", (-0.8, 0.6, 0.0), YAW_AXIS, limits_rad=(-0.35, 0.35))
    yaw_port = hs.Joint("yaw_port", (-0.8, -0.6, 0.0), reflected_axis(YAW_AXIS, False),
                        limits_rad=(-0.35, 0.35))
    rake_stbd = hs.Joint("rake_stbd", (-0.8, 0.6, 0.05), RAKE_AXIS, limits_rad=(-0.17, 0.17),
                         parent=yaw_stbd)
    rake_port = hs.Joint("rake_port", (-0.8, -0.6, 0.05), reflected_axis(RAKE_AXIS, False),
                         limits_rad=(-0.17, 0.17), parent=yaw_port)
    flap_stbd = hs.Flap("flap_stbd", 0.75, limits_rad=(-0.26, 0.26), eta=(0.0, 0.4))
    flap_port = hs.Flap("flap_port", 0.75, limits_rad=(-0.26, 0.26), eta=(0.6, 1.0))
    rudder = (hs.Section((-0.79, 0.6, 0.05), 0.07, NACA0012),    # from the top to the foot
              hs.Section((-0.79, 0.6, 0.45), 0.07, NACA0012))
    elevator = (hs.Section((-0.80, 0.42, 0.45), 0.06, NACA4412, twist_rad=0.03),  # port to stbd
                hs.Section((-0.79, 0.6, 0.45), 0.08, NACA4412, twist_rad=0.02),
                hs.Section((-0.80, 0.84, 0.45), 0.06, NACA4412, twist_rad=0.01))
    elevator_stbd = hs.Foil("elevator_stbd", sections=elevator, on=rake_stbd,
                            flaps=(flap_stbd,))
    elevator_port = hs.Foil("elevator_port", sections=reflect(elevator), on=rake_port,
                            flaps=(flap_port,))
    parts = [
        hs.Strut("rudder_stbd", sections=rudder, on=rake_stbd,
                 ends_on={"last": elevator_stbd}),
        elevator_stbd,
        hs.Strut("rudder_port", sections=reflect(rudder), on=rake_port,
                 ends_on={"first": elevator_port}),
        elevator_port,
    ]
    actuators = [hs.FirstOrder(thing.name, thing, 0.05) for thing in (
        flap_stbd, flap_port, yaw_stbd, yaw_port, rake_stbd, rake_port)]
    craft = hs.Craft("twin_elevators", parts, body=_body(), actuators=actuators)
    return craft, _plan(craft)


TYPED = ROOT / "tests" / "data" / "crafts"
"""The folder of the frozen typed crafts (module docstring)."""

TYPED_NAMES = ("minipoc", "kitefoil")
"""The names of the frozen typed crafts: the folder of each is `TYPED / f"{name}_typed"`."""


def typed_folder(name: str) -> Path:
    """The project folder of the frozen typed craft `name` (`"minipoc"` or `"kitefoil"`)."""
    if name not in TYPED_NAMES:
        raise KeyError(f"built_crafts: no frozen typed craft {name!r}; give one of {TYPED_NAMES}")
    return TYPED / f"{name}_typed"


def typed_project(name: str) -> hs.Project:
    """The project of the frozen typed craft `name`: the craft, the solve and the import report
    (no CAD binding). Each call loads the files again."""
    return hs.Project.load(typed_folder(name))


def typed_tables(name: str) -> tuple[hs.SectionTable, ...]:
    """The section tables of the frozen typed craft `name` (`tables/` of its folder)."""
    return hs.read_section_tables(typed_folder(name) / "tables")


def typed_minipoc() -> tuple[hs.Craft, hs.Solve]:
    """The frozen typed MiniPOC and its solve."""
    project = typed_project("minipoc")
    return project.craft, project.solve


def typed_kitefoil() -> tuple[hs.Craft, hs.Solve]:
    """The frozen typed kitefoil and its solve."""
    project = typed_project("kitefoil")
    return project.craft, project.solve
