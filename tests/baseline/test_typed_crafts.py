"""Each typed craft gives the values of the baseline, digest for digest (stage 1 of the craft in
Python). The baseline is `typed_crafts.json`, written by `python -m tests.baseline.record
--write` on commit e12ed36. A key that differs is a fault of the change, not of the baseline:
do not write the file again. The test of a craft of `CAD_CRAFTS` opens a STEP file: it has the
mark `cad_slow` (`pixi run test-cad`). The keys of `defined_kitefoil` were added later, by the
same recorder on the code of stage 0 (commit 89da688, before any reader asked the shape)."""

import json

import pytest

from tests.baseline.crafts import CAD_CRAFTS, crafts
from tests.baseline.record import JSON_PATH, arrays, stored

BASELINE: dict[str, dict[str, object]] = json.loads(JSON_PATH.read_text())

SHOWN = 10
"""The most keys that a failure text gives."""


def test_the_baseline_has_each_craft():
    assert sorted(BASELINE) == sorted(crafts())


@pytest.mark.parametrize("name", [
    pytest.param(name, marks=pytest.mark.cad_slow) if name in CAD_CRAFTS else name
    for name in crafts()
])
def test_the_craft_gives_the_values_of_the_baseline(name):
    if name in CAD_CRAFTS:
        pytest.importorskip("OCP")
    found = {key: stored(value) for key, value in arrays(name).items()}
    want = BASELINE[name]
    more = sorted(set(found) - set(want))
    less = sorted(set(want) - set(found))
    # The type is part of the value: in Python `True == 1`, so an int in the place of a bool
    # fails too.
    changed = sorted(key for key in set(found) & set(want)
                     if (type(found[key]), found[key]) != (type(want[key]), want[key]))
    faults = ([f"key more: {key}" for key in more] + [f"key less: {key}" for key in less]
              + [f"value changed: {key}" for key in changed])
    assert not faults, (f"{name}: {len(more)} keys more, {len(less)} keys less, "
                        f"{len(changed)} values changed:\n  " + "\n  ".join(faults[:SHOWN]))
