"""The MiniPOC made from its two Gomboc `.foil` files (stage 3, Task 3): the parts at the places of
the sketch, in the axes of the Gomboc frame (x forward, y to port, z up). The tests of the spline
kind and of the mesh read it (`minipoc_parts`, `minipoc_craft`).
"""

from __future__ import annotations

from pathlib import Path

import hydrosandbox as hs

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "tests" / "data" / "foil"
ASSETS = ROOT / "vessels" / "minipoc" / "assets"
FRONT = ASSETS / "front_251017_v4.foil"
AFT = ASSETS / "aft_251017_v5_5cm.foil"
WING = ("WingOBPort", "WingIBPort", "WingIBStbd", "WingOBStbd")
BODY = hs.Body(70.0, (0.0, 0.0, 0.3),
               inertia_cg_kgm2=((1.0, 0.0, 0.0), (0.0, 1.0, 0.0), (0.0, 0.0, 1.0)))
GOMBOC_AXES = hs.Axes("+x", "-y", "-z")


def minipoc_parts() -> list[hs.Part]:
    """The parts of the MiniPOC from its two files, at the places of the sketch (Gomboc axes):
    the front file as one foil of its four wing elements and its two struts, the aft file as an
    elevator and a rudder on each side."""
    front = hs.FoilFile(FRONT, at_m=(0.86759, 0.372125, 0.04861))
    flaps = tuple(hs.Flap(f"flap_{side.lower()}", limits_deg=(-7, 15),
                          span_m={f"WingIB{side}": (0, 0.327), f"WingOB{side}": (0, 0.182)})
                  for side in ("Port", "Stbd"))
    wing = front.foil("front_foil", WING, incidence_deg=2.0, flaps=flaps)
    parts: list[hs.Part] = [wing,
                            front.strut("front_strut_port", "StrutPort", ends_on={"last": wing}),
                            front.strut("front_strut_stbd", "StrutStbd", ends_on={"last": wing})]
    for side, sign in (("stbd", -1.0), ("port", 1.0)):
        aft = hs.FoilFile(AFT, at_m=(0.084641, sign * 0.381541, 0.066301))
        elevator = aft.foil(f"elevator_{side}", ("AftElevatorPort", "AftElevatorStbd"))
        parts += [elevator, aft.strut(f"rudder_{side}", "AftStrut", ends_on={"last": elevator})]
    return parts


def minipoc_craft() -> hs.Craft:
    """The craft of `minipoc_parts` (the body of the tests, Gomboc axes)."""
    return hs.Craft("minipoc_files", minipoc_parts(), body=BODY, axes=GOMBOC_AXES)
