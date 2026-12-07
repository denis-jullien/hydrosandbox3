"""The three Gomboc values of the MiniPOC craft file (decision B1 of the design
2026-12-07-craft-decisions). The sources are in the comments of `vessels/minipoc/minipoc.py`:
`States.bic:39` (Helm -15 to 15), `Propeller01.bic:15` (7000 rpm) and `Propeller01.bic:84`
(Va = 0.91 U)."""

import math
from pathlib import Path

import hydrosandbox as hs

MINIPOC = Path(__file__).resolve().parents[2] / "vessels" / "minipoc" / "minipoc.py"
DEG = math.pi / 180.0


def test_the_minipoc_takes_the_gomboc_values():
    craft = hs.load(MINIPOC, params={}).craft
    for side in ("port", "stbd"):
        # The record keeps radians (`hs.Joint`).
        assert craft.thing(f"yaw_{side}", hs.Joint).limits_rad == (-15 * DEG, 15 * DEG)
        prop = craft.thing(f"prop_{side}", hs.Propeller)
        assert prop.limits_revps == (0.0, 116.7)
        assert prop.open_water is not None and prop.open_water.wake_fraction == 0.09
