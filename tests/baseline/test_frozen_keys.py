"""Each frozen key of the baseline at the end of stage 4 is in the baseline of today with its
value, or is gone under a prefix that `rulings.md` ruled out.

The baseline at commit `FROZEN_AT` (`git show FROZEN_AT:tests/baseline/typed_crafts.json`) is the
record that the close of stage 4 met. A frozen key (a key of a family of `FROZEN`) must not change
and must not go, but by a remove with a ruling (`tests/baseline/update.py`, `--remove`). Its value
must not change, but by a change with a ruling (`--change`, a section with `- kind: change`). The test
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
FROZEN_AT = "c51749a"
"""The head of stage 4: the last commit that changed the baseline is before it."""


def lost_keys(old: Mapping[str, Mapping[str, object]], new: Mapping[str, Mapping[str, object]],
              sections: list[Ruled]) -> list[str]:
    """Each frozen key of `old` that `new` does not hold with the same value: `"<craft>: <key>"`.

    A remove section excuses a key that is gone (a prefix `*` removes the whole craft). It does
    not excuse a changed value: a key that `new` still holds must have its old value, also below
    a removed prefix. A change section excuses a changed value of a craft that it names, below
    one of its prefixes. It does not excuse a key that is gone."""
    lost: list[str] = []
    for craft, keys in old.items():
        ruled = [prefix for section in sections if craft in section.crafts
                 and section.kind == "remove" for prefix in section.prefixes]
        changed = [prefix for section in sections if craft in section.crafts
                   and section.kind == "change" for prefix in section.prefixes]
        now = new.get(craft, {})
        for key, value in keys.items():
            if not frozen(key):
                continue
            if key not in now:
                if "*" not in ruled and not under(key, ruled):
                    lost.append(f"{craft}: {key}")
            elif (type(now[key]), now[key]) != (type(value), value) and not under(key, changed):
                lost.append(f"{craft}: {key}")
    return lost


def _old_baseline() -> dict[str, dict[str, object]]:
    git = shutil.which("git")
    if git is None:
        pytest.skip("no git: the baseline of the commit of stage 4 cannot be read")
    found = subprocess.run([git, "show", f"{FROZEN_AT}:tests/baseline/typed_crafts.json"],
                           cwd=HERE, capture_output=True, text=True, check=False, timeout=60)
    if found.returncode != 0:
        pytest.skip(f"the commit {FROZEN_AT} is not in this repository: {found.stderr.strip()}")
    return json.loads(found.stdout)


def test_each_frozen_key_of_stage_4_is_kept_or_ruled_out():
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
    changed = {"boat": {"sim/a": "1", "sim/b/c": "9"}}
    assert lost_keys(old, changed, rulings) == ["boat: sim/b/c"]   # a ruled key that stays
    assert lost_keys(old, {**changed, "gone": {"mesh/n": "4"}}, rulings) == [
        "boat: sim/b/c", "gone: mesh/n"]                    # also below `*`


def test_a_change_section_excuses_a_changed_value():
    old = {"boat": {"sim/warp/a": 1.0, "sim/other": 2.0}, "wing": {"sim/warp/a": 3.0}}
    rulings = ruled_sections("# Rulings\n\n## 2026-12-08: boat\n\n- kind: change\n"
                             "- prefixes: `sim/warp`\n- keys changed: 1\n- ruling: a test\n")
    assert [section.kind for section in rulings] == ["change"]
    new = {"boat": {"sim/warp/a": 1.5, "sim/other": 2.0}, "wing": {"sim/warp/a": 3.0}}
    assert lost_keys(old, new, rulings) == []
    assert lost_keys(old, new, []) == ["boat: sim/warp/a"]
    other = {"boat": {"sim/warp/a": 1.5, "sim/other": 2.5}, "wing": {"sim/warp/a": 3.5}}
    assert lost_keys(old, other, rulings) == ["boat: sim/other", "wing: sim/warp/a"]


def test_a_change_section_does_not_excuse_a_gone_key():
    old = {"boat": {"sim/warp/a": 1.0}}
    rulings = ruled_sections("# Rulings\n\n## 2026-12-08: boat\n\n- kind: change\n"
                             "- prefixes: `sim/warp`\n- keys changed: 1\n- ruling: a test\n")
    assert lost_keys(old, {"boat": {}}, rulings) == ["boat: sim/warp/a"]
    assert lost_keys(old, {}, rulings) == ["boat: sim/warp/a"]
