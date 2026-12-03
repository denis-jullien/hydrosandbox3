"""The test craft as functions `() -> (craft, solve)`, for `scripts/make_section_tables.py`
(`--craft table_craft:boat`). The script imports this file; this file imports no table tool."""

from built_crafts import typed_kitefoil, typed_minipoc
from helpers import USER_PLAN, user_boat

import hydrosandbox as hs


def boat():
    """The reference boat with the solve of `tests/trim_craft.boat_craft`."""
    craft = hs.reference_boat()
    return craft, hs.Solve(dt_s=0.005, reference_speed_ms=6.0, speed_range_ms=(4.0, 10.0))


def user():
    """The user boat of `tests/helpers.py`, with its solve."""
    return user_boat(), hs.Solve(**USER_PLAN)


def minipoc():
    """The frozen typed MiniPOC (`built_crafts.typed_minipoc`). Its tables are in
    `tests/data/crafts/minipoc_typed/tables` (made with `--out vessels/minipoc/project/tables`
    before the copy)."""
    return typed_minipoc()


def kitefoil():
    """The frozen typed kitefoil (`built_crafts.typed_kitefoil`). Its tables are in
    `tests/data/crafts/kitefoil_typed/tables` (made with `--out vessels/kitefoil/project/tables
    --speed-max 10` before the copy)."""
    return typed_kitefoil()
