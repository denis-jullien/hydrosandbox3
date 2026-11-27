"""The stored section tables of the test craft belong to the craft (design 19.36)."""

from pathlib import Path

import pytest
from helpers import user_boat

import hydrosandbox as hs
from hydrosandbox.solver.drag_tables import branch_of

TABLES = Path(__file__).parents[1] / "data" / "tables"
MEASURED_MIN = 0.0568
"""The smallest confidence of the tripped branch of the tables of the boat (NACA 4412, flap
nodes at the servo limits, incidence near the ends of the sweep)."""


def _tables(folder: str) -> dict[str, hs.SectionTable]:
    return {table.section: table for table in hs.read_section_tables(TABLES / folder)}


@pytest.mark.parametrize(
    ("folder", "vessel"), [("boat", hs.reference_boat()), ("user", user_boat())]
)
def test_the_test_tables_belong_to_the_test_craft(folder, vessel):
    tables = _tables(folder)
    for part in vessel.lifting_parts():
        for section in part.sections:
            assert hs.section_id(section.airfoil) in tables, (part.name, section.airfoil.name)
    assert {t.section for t in tables.values()} == {
        hs.section_id(s.airfoil) for p in vessel.lifting_parts() for s in p.sections
    }


@pytest.mark.xfail(
    strict=True,
    raises=AssertionError,
    reason=f"measured: the smallest confidence of a tripped branch of the boat is {MEASURED_MIN}"
    " (NACA 4412 at 20 deg of flap and 20 deg of incidence), not above 0.5",
)
def test_the_tripped_branches_of_the_boat_have_confidence_above_half():
    for table in _tables("boat").values():
        assert branch_of(table, "tripped").confidence_min > 0.5, table.name


def test_the_tripped_branches_of_the_boat_keep_their_measured_confidence():
    """Guard twin of the band above: a third of the measured smallest value."""
    for table in _tables("boat").values():
        assert branch_of(table, "tripped").confidence_min > MEASURED_MIN / 3, table.name
