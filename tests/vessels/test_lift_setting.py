"""Each solve of each craft file of `vessels/` has a stall limit in its lift
(docs/superpowers/specs/2027-01-01-stall-delay-design.md, section 4)."""

import re

import pytest

import hydrosandbox as hs
from vessels import projects

SOLVES = (("kitefoil", {}), ("minipoc", {}), ("minipoc", {"full_band": 1}), ("poc", {}),
          ("poc", {"full_band": 1}), ("sifly", {}), ("sifly", {"full_band": 1}), ("sifly", {"full_band": 2}))


@pytest.mark.parametrize(("name", "params"), SOLVES)
def test_the_lift_of_each_solve_of_a_craft_file_follows_the_section_table(name, params):
    solve = hs.load(projects.HERE / name / f"{name}.py", params=params).solve
    assert solve is not None
    assert solve.lift == "coupled" and solve.lift_passes == 2


def test_the_list_above_has_each_solve_of_each_craft_file():
    made = [name for name in projects.CRAFTS for _ in re.findall(
        r"= hs\.Solve\(|return hs\.Solve\(",
        (projects.HERE / name / f"{name}.py").read_text())]
    assert sorted(made) == sorted(name for name, _ in SOLVES)
