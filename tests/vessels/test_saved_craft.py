"""The example `examples/saved_craft.py`: it loads the saved craft of `vessels/` and prints the
description and the gate table of each. The kitefoil cuts its STEP file (about 75 s): its test has
the mark `cad_slow`."""

import re

import pytest

from examples import saved_craft
from hydrosandbox.store import Store

LIFTING = {"minipoc": 7, "kitefoil": 3}
PARTS = {"minipoc": 13, "kitefoil": 4}


@pytest.mark.parametrize("name", ["minipoc", pytest.param("kitefoil", marks=pytest.mark.cad_slow)])
def test_example_prints_the_description_and_the_gates_of_a_saved_craft(
    capsys: pytest.CaptureFixture[str], tmp_path, name
):
    saved_craft.main([saved_craft.VESSELS / name / "project"], store=Store(tmp_path))
    out = capsys.readouterr().out
    assert out.startswith(f"craft: {name}") and f"parts ({PARTS[name]}):" in out
    assert "import report" not in out
    rows = re.findall(r"^(\w+) +(\w+) +(pass|FAIL) ", out, re.MULTILINE)
    assert rows and all(result == "pass" for _, _, result in rows)
    assert len({part for gate, part, _ in rows if gate == "step_ratio"}) == LIFTING[name]
    # the gate of the distance of the blend to the solid: on the solid parts only
    assert len([row for row in rows if row[0] == "source_distance"]) == (
        LIFTING[name] if name == "kitefoil" else 0)


def test_the_example_shows_both_projects():
    assert [folder.parent.name for folder in saved_craft.PROJECTS] == ["minipoc", "kitefoil"]
