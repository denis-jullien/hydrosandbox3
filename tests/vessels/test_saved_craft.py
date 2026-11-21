"""The example `examples/saved_craft.py`: it loads the two saved craft of `vessels/` and prints the
description and the gate table of each, with no CAD kernel."""

import re

import pytest

from examples import saved_craft


def test_example_prints_the_description_and_the_gates_of_each_saved_craft(
    capsys: pytest.CaptureFixture[str],
):
    saved_craft.main()
    out = capsys.readouterr().out
    minipoc, kitefoil = out.split("vessel: kitefoil")
    assert minipoc.startswith("vessel: minipoc")
    assert "parts (22):" in minipoc and "import report: gomboc" in minipoc
    assert "parts (6):" in kitefoil and "import report: cad" in kitefoil
    for text, lifting in ((minipoc, 7), (kitefoil, 3)):
        rows = re.findall(r"^(\w+) +(\w+) +(pass|FAIL) ", text, re.MULTILINE)
        assert rows and all(result == "pass" for _, _, result in rows)
        assert len([row for row in rows if row[0] == "source_position"]) == lifting
        assert len({part for name, part, _ in rows if name == "step_ratio"}) == lifting
