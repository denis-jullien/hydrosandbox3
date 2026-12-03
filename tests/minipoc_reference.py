"""The references of the MiniPOC as `hs.Reference` records, for the tests. The values are copies
of the keys `axes` and `references` of `vessels/minipoc/minipoc.yaml` at commit 6f546ba (ruling R1
of stage 0; stage 0 deletes that file), written as placements (stage 3, Task 7). Body axes: +x
forward, +y starboard, +z down; the body origin of the typed MiniPOC (Gomboc x 0.85 m from the
transom).

The typed MiniPOC is a craft in body axes, so the axes of its craft file are the body axes, and
a placement gives the body point `turn(axes, unit_m * p) + at_m`. The axes map of before gave
`R (unit_m * p - unit_m * o)` with `o` the body origin in the file; so `at_m = -turn(axes,
unit_m * o)` (a zero is written +0.0).
"""

from pathlib import Path

import hydrosandbox as hs

ASSETS = Path(__file__).resolve().parents[1] / "vessels" / "minipoc" / "assets"

FILE_AXES = hs.Axes("+x", "-y", "-z")
"""The axes of the MiniPOC files: x forward from the transom, y to port, z up."""

MINIPOC_CAD = hs.Placement((-0.85, 0.0, 0.0), FILE_AXES, "mm")
"""The placement of the MiniPOC STEP file (`axes.minipoc_cad`), in millimetres. Before: the body
origin at file (850, 0, 0) mm; 850 * 1e-3 == 0.85, so at_m = -(0.85, -0.0, -0.0) =
(-0.85, 0, 0)."""

GOMBOC_ROOT = hs.Placement((-0.85, 0.0, 0.135), FILE_AXES, "m")
"""The placement of the STL hull (`axes.gomboc_root`), in metres: z up from the base line.
Before: the body origin at file (x_ref_lcb_m, 0, z_datum_m) = (0.85, 0, 0.135) m; so at_m =
-turn(axes, (0.85, 0, 0.135)) = -(0.85, -0.0, -0.135) = (-0.85, 0, 0.135): the base line is 0.135 m
below the body origin."""


def lifting_surfaces() -> hs.Reference:
    """The STEP file of the lifting surfaces (`references.lifting_surfaces`; its name is now the
    stem of the file, `minipoc_surfaces_and_points`). `match` gives the groups of each part; the
    second shell of one name is `<name>#2`. The file has no pod."""
    return hs.Reference(
        ASSETS / "minipoc_surfaces_and_points.stp", MINIPOC_CAD,
        match={"front_foil": ("WingIBPort", "WingIBStbd", "WingOBPort", "WingOBStbd"),
               "front_strut_stbd": ("StrutStbd",),
               "front_strut_port": ("StrutPort",),
               "rudder_port": ("AftStrut",),
               "rudder_stbd": ("AftStrut#2",),
               "elevator_port": ("AftElevatorStbd", "AftElevatorPort"),  # each unit has both
               "elevator_stbd": ("AftElevatorPort#2", "AftElevatorStbd#2"),
               "pod_port": (),
               "pod_stbd": ()})


def hull() -> hs.Reference:
    """The STL hull (`references.hull`; its name is now `MINIPOC_2m_cut`): not measured."""
    return hs.Reference(ASSETS / "MINIPOC_2m_cut.stl", GOMBOC_ROOT, measure=False)


def with_references(craft: hs.Craft) -> hs.Craft:
    """`craft` (in body axes) with the two references of the MiniPOC."""
    return hs.Craft(craft.name, craft.parts, body=craft.body, actuators=craft.actuators,
                    references=(lifting_surfaces(), hull()))
