"""The test craft as functions `() -> (vessel, mesh plan)`, for `scripts/make_section_tables.py`
(`--craft table_craft:boat`). The script imports this file; this file imports no table tool."""

from pathlib import Path

from helpers import USER_PLAN, user_boat

import hydrosandbox as hs

ROOT = Path(__file__).parents[1]


def boat():
    """The reference boat with the plan of `tests/trim_craft.boat_craft`."""
    vessel = hs.reference_boat()
    plan = hs.MeshPlan.for_vessel(
        vessel, dt_s=0.005, reference_speed_ms=6.0, speed_range_ms=(4.0, 10.0)
    )
    return vessel, plan


def user():
    """The user boat of `tests/helpers.py`, with its plan."""
    vessel = user_boat()
    return vessel, hs.MeshPlan.for_vessel(vessel, **USER_PLAN)


def minipoc():
    """The saved MiniPOC project (`--out vessels/minipoc/project/tables`)."""
    project = hs.Project.load(ROOT / "vessels" / "minipoc" / "project")
    return project.vessel, project.plan


def kitefoil():
    """The saved kitefoil project (`--out vessels/kitefoil/project/tables --speed-max 10`)."""
    project = hs.Project.load(ROOT / "vessels" / "kitefoil" / "project")
    return project.vessel, project.plan
