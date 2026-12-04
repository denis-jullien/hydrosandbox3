"""Each frozen key of the baseline at the end of stage 3 is in the baseline of today, with its
value, or under a prefix that `rulings.md` ruled out.

The baseline at commit `FROZEN_AT` (`git show FROZEN_AT:tests/baseline/typed_crafts.json`) is the
record that the gate of stage 3 met. A frozen key (a key of a family of `FROZEN`) must not change
and must not go, but by a remove with a ruling (`tests/baseline/update.py`, `--remove`). The test
skips, with the reason, when `git` or the commit is not there (an archive of the source).
"""

import json
import shutil
import subprocess
from collections.abc import Mapping
from pathlib import Path

import pytest

from tests.baseline.update import Ruled, frozen, ruled_sections, under

HERE = Path(__file__).parent
FROZEN_AT = "c6dc007"
"""The commit of the results of stage 3: the baseline that its gate met."""


def lost_keys(old: Mapping[str, Mapping[str, object]], new: Mapping[str, Mapping[str, object]],
              sections: list[Ruled]) -> list[str]:
    """Each frozen key of `old` that `new` does not hold with the same value and that no section
    of the rulings removed (a prefix `*` removes the whole craft): `"<craft>: <key>"`."""
    lost: list[str] = []
    for craft, keys in old.items():
        ruled = [prefix for section in sections if craft in section.crafts
                 for prefix in section.prefixes]
        if "*" in ruled:
            continue
        now = new.get(craft, {})
        for key, value in keys.items():
            if not frozen(key) or under(key, ruled):
                continue
            if key not in now or (type(now[key]), now[key]) != (type(value), value):
                lost.append(f"{craft}: {key}")
    return lost


def _old_baseline() -> dict[str, dict[str, object]]:
    git = shutil.which("git")
    if git is None:
        pytest.skip("no git: the baseline of the commit of stage 3 cannot be read")
    found = subprocess.run([git, "show", f"{FROZEN_AT}:tests/baseline/typed_crafts.json"],
                           cwd=HERE, capture_output=True, text=True, check=False, timeout=60)
    if found.returncode != 0:
        pytest.skip(f"the commit {FROZEN_AT} is not in this repository: {found.stderr.strip()}")
    return json.loads(found.stdout)


def test_each_frozen_key_of_stage_3_is_kept_or_ruled_out():
    old = _old_baseline()
    new = json.loads((HERE / "typed_crafts.json").read_text())
    sections = ruled_sections((HERE / "rulings.md").read_text())
    assert sum(1 for keys in old.values() for key in keys if frozen(key)) > 1000
    assert lost_keys(old, new, sections) == []


def test_the_check_finds_a_frozen_key_that_went_with_no_ruling():
    old = {"boat": {"sim/a": "1", "sim/b/c": "2", "ids/whole": "x"},
           "gone": {"mesh/n": "3"}}
    rulings = ruled_sections("# Rulings\n\n## 2026-12-04: gone\n\n- prefixes: `*`\n"
                             "- keys removed: 1\n- ruling: a test\n\n"
                             "## 2026-12-04: boat\n\n- prefixes: `sim/b`\n- keys removed: 1\n"
                             "- ruling: a test\n")
    same = {"boat": {"sim/a": "1", "sim/b/c": "2", "ids/whole": "y"}}
    assert lost_keys(old, same, rulings) == []               # a free key may change
    removed = {"boat": {"sim/a": "1"}}
    assert lost_keys(old, removed, rulings) == []            # under a ruled prefix
    assert lost_keys(old, removed, []) == ["boat: sim/b/c", "gone: mesh/n"]
    assert lost_keys(old, {"boat": {"sim/b/c": "2"}}, rulings) == ["boat: sim/a"]
    assert lost_keys(old, {"boat": {"sim/a": 1, "sim/b/c": "2"}}, rulings) == ["boat: sim/a"]
