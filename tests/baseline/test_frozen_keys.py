"""Each frozen key of the baseline at the end of stage 4 is in the baseline of today with its
value, or is gone under a prefix that `rulings.md` ruled out.

The baseline at commit `FROZEN_AT` (`git show FROZEN_AT:tests/baseline/typed_crafts.json`) is the
record that the close of stage 4 met. A frozen key (a key of a family of `FROZEN`) must not change
and must not go, but by a remove with a ruling (`tests/baseline/update.py`, `--remove`). Its value
must not change, but by a change with a ruling (`--change`, a section with `- kind: change`) whose
digest of the craft is that of the file of today (`update.digest`). The test skips, with the
reason, when `git` or the commit is not there (an archive of the source).
"""

import json
import shutil
import subprocess
from collections.abc import Mapping
from pathlib import Path

import pytest

from tests.baseline.update import Ruled, digest, frozen, ruled_sections, under

HERE = Path(__file__).parent
FROZEN_AT = "c51749a"
"""The head of stage 4: the last commit that changed the baseline is before it."""


def lost_keys(old: Mapping[str, Mapping[str, object]], new: Mapping[str, Mapping[str, object]],
              sections: list[Ruled]) -> list[str]:
    """Each frozen key of `old` that `new` does not hold with the same value: `"<craft>: <key>"`.

    A remove section excuses a key that is gone (a prefix `*` removes the whole craft). It does
    not excuse a changed value: a key that `new` still holds must have its old value, also below
    a removed prefix. A changed value of a craft is excused by the latest change section that
    names the craft and has a prefix above the key, and only when the digest of that section for
    the craft (`update.digest`) is the digest of the keys of `new` of the craft below its
    prefixes. A change section with no digest for the craft excuses nothing. A change section
    does not excuse a key that is gone."""
    lost: list[str] = []
    for craft, keys in old.items():
        ruled = [prefix for section in sections if craft in section.crafts
                 and section.kind == "remove" for prefix in section.prefixes]
        now = new.get(craft, {})
        # Each change section of the craft, latest first, with True when its digest of the craft
        # is that of `now`.
        changes = [(section.prefixes, section.digest_of(craft) == digest(now, section.prefixes))
                   for section in reversed(sections)
                   if craft in section.crafts and section.kind == "change"]

        def excused(key: str, changes: list[tuple[tuple[str, ...], bool]] = changes) -> bool:
            return next((holds for prefixes, holds in changes if under(key, prefixes)), False)

        for key, value in keys.items():
            if not frozen(key):
                continue
            if key not in now:
                if "*" not in ruled and not under(key, ruled):
                    lost.append(f"{craft}: {key}")
            elif (type(now[key]), now[key]) != (type(value), value) and not excused(key):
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


def _change(new: Mapping[str, Mapping[str, object]], *crafts: str, prefix: str = "sim/warp",
            day: str = "2026-12-08") -> str:
    """The text of a change section of `crafts` below `prefix`, with the digest of each craft in
    `new` (as `update.apply` writes it)."""
    marks = "".join(f"- digest {craft}: {digest(new[craft], [prefix])}\n" for craft in crafts)
    return (f"## {day}: {', '.join(crafts)}\n\n- kind: change\n- prefixes: `{prefix}`\n"
            f"- keys changed: 1\n{marks}- ruling: a test\n\n")


def test_an_add_section_excuses_no_key():
    old = {"boat": {"mesh/a": "1", "mesh/b": "2"}}
    rulings = ruled_sections("# Rulings\n\n## 2026-12-16: boat\n\n- kind: add\n"
                             "- prefixes: `mesh`\n- keys added: 1\n- ruling: a test\n")
    assert lost_keys(old, {"boat": {"mesh/a": "9"}}, rulings) == ["boat: mesh/a", "boat: mesh/b"]


def test_a_change_section_excuses_a_changed_value():
    old = {"boat": {"sim/warp/a": 1.0, "sim/other": 2.0}, "wing": {"sim/warp/a": 3.0}}
    new = {"boat": {"sim/warp/a": 1.5, "sim/other": 2.0}, "wing": {"sim/warp/a": 3.0}}
    rulings = ruled_sections("# Rulings\n\n" + _change(new, "boat"))
    assert [section.kind for section in rulings] == ["change"]
    assert lost_keys(old, new, rulings) == []
    assert lost_keys(old, new, []) == ["boat: sim/warp/a"]
    other = {"boat": {"sim/warp/a": 1.5, "sim/other": 2.5}, "wing": {"sim/warp/a": 3.5}}
    assert lost_keys(old, other, rulings) == ["boat: sim/other", "wing: sim/warp/a"]


def test_a_later_edit_of_a_changed_value_is_not_excused():
    """Final review of the step time branch, Important 1: the change section holds the digest of
    the craft after the change, so an edit after it (by hand or by a run with no ruling) is
    found, also of a key that the change did not change."""
    old = {"boat": {"sim/warp/a": 1.0, "sim/warp/b": 2.0, "ids/x": "y"}}
    new = {"boat": {"sim/warp/a": 1.5, "sim/warp/b": 2.0, "ids/x": "y"}}
    rulings = ruled_sections("# Rulings\n\n" + _change(new, "boat"))
    assert lost_keys(old, new, rulings) == []
    assert lost_keys(old, {"boat": {**new["boat"], "ids/x": "z"}}, rulings) == []  # a free key
    edited = {"boat": {**new["boat"], "sim/warp/a": 1.6}}
    assert lost_keys(old, edited, rulings) == ["boat: sim/warp/a"]
    both = {"boat": {**new["boat"], "sim/warp/b": 2.1}}
    assert lost_keys(old, both, rulings) == ["boat: sim/warp/a", "boat: sim/warp/b"]
    typed = {"boat": {**new["boat"], "sim/warp/a": "1.5"}}   # the type is part of the value
    assert lost_keys(old, typed, rulings) == ["boat: sim/warp/a"]


def test_a_change_section_with_no_digest_excuses_nothing():
    old = {"boat": {"sim/warp/a": 1.0}, "wing": {"sim/warp/a": 3.0}}
    new = {"boat": {"sim/warp/a": 1.5}, "wing": {"sim/warp/a": 3.5}}
    bare = ruled_sections("# Rulings\n\n## 2026-12-08: boat\n\n- kind: change\n"
                          "- prefixes: `sim/warp`\n- keys changed: 1\n- ruling: a test\n")
    assert bare[0].digests == ()
    assert lost_keys(old, new, bare) == ["boat: sim/warp/a", "wing: sim/warp/a"]
    # A section that names two crafts and has the digest of one excuses that one only.
    one = _change(new, "boat").replace("## 2026-12-08: boat", "## 2026-12-08: boat, wing")
    assert lost_keys(old, new, ruled_sections(one)) == ["wing: sim/warp/a"]


def test_the_latest_change_section_of_a_key_decides():
    old = {"boat": {"sim/warp/a": 1.0}}
    first = {"boat": {"sim/warp/a": 1.5}}
    second = {"boat": {"sim/warp/a": 1.7}}
    rulings = ruled_sections("# Rulings\n\n" + _change(first, "boat")
                             + _change(second, "boat", day="2026-12-09"))
    assert lost_keys(old, second, rulings) == []
    assert lost_keys(old, first, rulings) == ["boat: sim/warp/a"]   # an older digest is not enough


def test_a_change_section_does_not_excuse_a_gone_key():
    old = {"boat": {"sim/warp/a": 1.0}}
    rulings = ruled_sections("# Rulings\n\n" + _change({"boat": {"sim/warp/a": 1.5}}, "boat"))
    assert lost_keys(old, {"boat": {}}, rulings) == ["boat: sim/warp/a"]
    assert lost_keys(old, {}, rulings) == ["boat: sim/warp/a"]


def test_each_change_section_of_rulings_md_has_the_digests_of_the_file_of_today():
    """The real `rulings.md`: each change section gives one digest for each craft that it names,
    and the latest change of a craft has the digest of `typed_crafts.json` of today. This also
    covers a craft that the baseline of stage 4 does not have (file_minipoc_gomboc), which
    `lost_keys` does not read. It needs no git."""
    new = json.loads((HERE / "typed_crafts.json").read_text())
    changes = [section for section in ruled_sections((HERE / "rulings.md").read_text())
               if section.kind == "change"]
    assert changes
    for section in changes:
        assert sorted(dict(section.digests)) == sorted(section.crafts), section.heading
    latest = {craft: section for section in changes for craft in section.crafts}
    for craft, section in latest.items():
        assert section.digest_of(craft) == digest(new[craft], section.prefixes), craft
