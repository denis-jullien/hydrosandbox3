"""The references of the MiniPOC as Python records, for the tests. The values are copies of the
keys `axes` and `references` of `vessels/minipoc/minipoc.yaml` at commit 6f546ba (ruling R1 of
stage 0; stage 0 deletes that file). Body axes: +x forward, +y starboard, +z down.
"""

from pathlib import Path

from hydrosandbox.cad import AxesMap
from hydrosandbox.reference import ReferenceSpec

ASSETS = Path(__file__).resolve().parents[1] / "vessels" / "minipoc" / "assets"

MINIPOC_CAD = AxesMap(forward="+x", starboard="-y", down="-z", origin=(850.0, 0.0, 0.0))
"""The axes of the MiniPOC STEP file (`axes.minipoc_cad`): x forward from the transom, y to
port, z up. The origin is in millimetres, the unit of the file: the body origin is at file
(850, 0, 0) mm (the YAML gives it in metres, `origin_m: [0.85, 0.0, 0.0]`)."""

GOMBOC_ROOT = AxesMap(forward="+x", starboard="-y", down="-z", origin=(0.85, 0.0, 0.135))
"""The axes of the STL hull (`axes.gomboc_root`), in metres: x forward from the transom, y to
port, z up from the base line. The body origin is at file (x_ref_lcb_m, 0, z_datum_m)."""


def lifting_surfaces() -> ReferenceSpec:
    """The STEP file of the lifting surfaces (`references.lifting_surfaces`). `match` gives the
    groups of each part; the second shell of one name is `<name>#2`. The file has no pod."""
    return ReferenceSpec(
        "lifting_surfaces", ASSETS / "minipoc_surfaces_and_points.stp", "mm", MINIPOC_CAD, True,
        {"front_foil": ("WingIBPort", "WingIBStbd", "WingOBPort", "WingOBStbd"),
         "front_strut_stbd": ("StrutStbd",),
         "front_strut_port": ("StrutPort",),
         "rudder_port": ("AftStrut",),
         "rudder_stbd": ("AftStrut#2",),
         "elevator_port": ("AftElevatorStbd", "AftElevatorPort"),  # each unit has both halves
         "elevator_stbd": ("AftElevatorPort#2", "AftElevatorStbd#2"),
         "pod_port": (),
         "pod_stbd": ()},
        None)


def hull() -> ReferenceSpec:
    """The STL hull (`references.hull`): not measured (`measure` False)."""
    return ReferenceSpec("hull", ASSETS / "MINIPOC_2m_cut.stl", "m", GOMBOC_ROOT, False, {}, None)
