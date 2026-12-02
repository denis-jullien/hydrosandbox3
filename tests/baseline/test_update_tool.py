"""The update tool of the baseline (`tests/baseline/update.py`), on a small made-up file."""

import difflib
import json

import pytest

from tests.baseline.update import apply, under

OLD = {
    "boat": {
        "ids/plan": "aaa",
        "describe/parts/0/name": "foil",
        "describe/parts/1/name": "strut",
        "describe/parts_of": "x",
        "mesh/count": 3,
    },
    "wing": {"ids/plan": "ccc", "mesh/count": 1},
}


def _file(tmp_path, record=None):
    path = tmp_path / "base.json"
    path.write_text(json.dumps(OLD if record is None else record, indent=1) + "\n")
    return path


def _removed(old_lines, new_lines):
    """The count of lines of `old_lines` that a line diff removes (as `git diff --numstat`)."""
    return sum(1 for line in difflib.ndiff(old_lines, new_lines) if line.startswith("- "))


def _found(**changes):
    """The record of a run: `OLD["boat"]` with `changes` (a value None deletes the key)."""
    boat = dict(OLD["boat"])
    for key, value in changes.items():
        key = key.replace("__", "/")
        if value is None:
            del boat[key]
        else:
            boat[key] = value
    return {"boat": boat}


def test_a_prefix_matches_whole_path_segments():
    assert under("describe/parts/0/name", ["describe/parts"])
    assert under("describe/parts", ["describe/parts/"])
    assert not under("describe/parts_of", ["describe/parts"])
    assert not under("ids/plan", ["describe", "mesh"])


def test_update_writes_again_the_keys_below_a_prefix_only(tmp_path, capsys):
    path = _file(tmp_path)
    found = _found(ids__plan="bbb", describe__parts__1__name=None,
                   describe__parts__2__name="pod")
    assert apply(path, found, prefixes=["ids", "describe/parts"]) == 0
    written = json.loads(path.read_text())
    assert written["boat"] == {"describe/parts/2/name": "pod", "ids/plan": "bbb",
                               "describe/parts/0/name": "foil", "describe/parts_of": "x",
                               "mesh/count": 3}
    assert list(written["boat"])[1] == "ids/plan"  # a key written again keeps its place
    assert written["wing"] == OLD["wing"]  # a craft that the run did not record
    out = capsys.readouterr().out
    assert "  ids: changed 1, new 0, gone 0" in out
    assert "  describe/parts: changed 0, new 1, gone 1" in out
    assert "  outside the prefixes: changed 0, new 0, gone 0" in out


@pytest.mark.parametrize(("changes", "fault"), [
    ({"mesh__count": 4}, "value changed: boat: mesh/count"),
    ({"mesh__count": 3.0}, "value changed: boat: mesh/count"),
    ({"mesh__new": 1}, "key new: boat: mesh/new"),
    ({"mesh__count": None}, "key gone: boat: mesh/count"),
    ({"describe__parts_of": "y"}, "value changed: boat: describe/parts_of"),
])
def test_update_fails_with_the_path_of_a_key_outside_the_prefixes(tmp_path, capsys, changes,
                                                                   fault):
    path = _file(tmp_path)
    before = path.read_text()
    found = _found(ids__plan="bbb", **changes)
    assert apply(path, found, prefixes=["ids", "describe/parts"]) == 1
    assert path.read_text() == before
    out = capsys.readouterr().out
    assert "1 faults; nothing written:" in out
    assert f"  {fault}\n" in out


def test_update_never_deletes_a_key_outside_the_prefixes(tmp_path):
    path = _file(tmp_path)
    found = {"boat": {key: value for key, value in OLD["boat"].items() if key != "mesh/count"}}
    assert apply(path, found, prefixes=["mesh/count/x", "ids"]) == 1
    assert json.loads(path.read_text()) == OLD


def test_add_writes_the_new_keys_in_front_and_no_old_line_changes(tmp_path):
    path = _file(tmp_path)
    old_lines = path.read_text().splitlines()
    found = _found(sim__trim__pitch="0.1", sim__trim__steps=12)
    assert apply(path, found, prefixes=None) == 0
    written = json.loads(path.read_text())
    assert list(written["boat"])[:2] == ["sim/trim/pitch", "sim/trim/steps"]
    assert {key: written["boat"][key] for key in OLD["boat"]} == OLD["boat"]
    new_lines = path.read_text().splitlines()
    assert _removed(old_lines, new_lines) == 0


@pytest.mark.parametrize(("changes", "fault"), [
    ({"mesh__count": 4}, "value changed: boat: mesh/count"),
    ({"mesh__count": True}, "value changed: boat: mesh/count"),
    ({"mesh__count": None}, "key gone: boat: mesh/count"),
])
def test_add_fails_when_an_old_key_differs_or_is_gone(tmp_path, capsys, changes, fault):
    path = _file(tmp_path)
    before = path.read_text()
    assert apply(path, _found(sim__new=1, **changes), prefixes=None) == 1
    assert path.read_text() == before
    assert f"  {fault}\n" in capsys.readouterr().out


def test_dry_run_gives_the_counts_and_writes_nothing(tmp_path, capsys):
    path = _file(tmp_path)
    before = path.read_text()
    found = _found(ids__plan="bbb", sim__new=1)
    assert apply(path, found, prefixes=["ids", "sim"], dry_run=True) == 0
    assert path.read_text() == before
    out = capsys.readouterr().out
    assert "  ids: changed 1, new 0, gone 0" in out
    assert "  sim: changed 0, new 1, gone 0" in out
    assert "dry run: nothing written" in out


def test_a_skipped_key_is_not_compared_and_does_not_change(tmp_path):
    record = {"boat": {"sim/trim/steps": 12, **OLD["boat"]}, "wing": OLD["wing"]}
    path = _file(tmp_path, record)
    assert apply(path, _found(ids__plan="bbb"), prefixes=["ids"], skipped=["sim/trim"]) == 0
    written = json.loads(path.read_text())
    assert written["boat"]["sim/trim/steps"] == 12
    assert written["boat"]["ids/plan"] == "bbb"


def test_add_writes_a_new_craft_in_front_and_no_old_line_changes(tmp_path):
    path = _file(tmp_path)
    old_lines = path.read_text().splitlines()
    found = {**_found(), "plate": {"ids/plan": "ddd"}}
    assert apply(path, found, prefixes=None) == 0
    written = json.loads(path.read_text())
    assert list(written) == ["plate", "boat", "wing"]
    new_lines = path.read_text().splitlines()
    assert _removed(old_lines, new_lines) == 0
