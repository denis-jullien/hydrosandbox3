"""The stored section tables of the test craft belong to the craft (design 19.36)."""

from pathlib import Path

import numpy as np
import pytest
from helpers import user_boat

import hydrosandbox as hs
from hydrosandbox.solver.drag_tables import branch_of

TABLES = Path(__file__).parents[1] / "data" / "tables"
PINNED_NEAR_ZERO = 0.751
"""The smallest confidence of the tripped branch of the tables of the boat, in the cells of the
flap node nearest 0 (NACA 4412, Reynolds node 5). A confidence is the number of the tool, not an
error bound; the corners of the table (flap at its limit, incidence at an end of the sweep) are
not part of this value."""
TOLERANCE = 0.02
"""A regenerated table may move the value by this much."""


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


def test_the_tripped_branches_of_the_boat_are_confident_near_zero_flap():
    near_zero = []
    for table in _tables("boat").values():
        branch = branch_of(table, "tripped")
        near_zero.append(branch.confidence[int(np.argmin(abs(table.flap_rad)))].min())
    assert min(near_zero) == pytest.approx(PINNED_NEAR_ZERO, abs=TOLERANCE)
    assert min(near_zero) > 0.5
