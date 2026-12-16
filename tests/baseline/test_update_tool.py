"""The update tool of the baseline (`tests/baseline/update.py`) and the command line of the
recorder (`tests/baseline/record.py`, with a stub record), on a small made-up file."""

import difflib
import hashlib
import json
from pathlib import Path

import pytest

from tests.baseline import record
from tests.baseline.update import FROZEN, apply, digest, frozen, merge, ruled_sections, under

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


def test_a_star_matches_exactly_one_segment():
    assert under("describe/parts/id", ["describe/*/id"])
    assert under("import/deviation/front_foil/part_id", ["import/deviation/*/part_id"])
    assert not under("describe/parts/3/id", ["describe/*/id"])
    assert not under("describe/id", ["describe/*/id"])
    assert not under("describe/parts/name", ["describe/*/id"])


def test_update_with_a_star_writes_again_one_segment_only(tmp_path, capsys):
    record_ = {"boat": {"describe/parts/id": "a", "describe/parts/3/id": "b", "ids/plan": "c"}}
    path = _file(tmp_path, record_)
    found = {"boat": {"describe/parts/id": "x", "describe/parts/3/id": "y", "ids/plan": "c"}}
    assert apply(path, found, prefixes=["describe/*/id"]) == 1
    assert "  value changed: boat: describe/parts/3/id\n" in capsys.readouterr().out
    found["boat"]["describe/parts/3/id"] = "b"
    assert apply(path, found, prefixes=["describe/*/id"]) == 0
    assert json.loads(path.read_text())["boat"]["describe/parts/id"] == "x"


@pytest.mark.parametrize("prefix", [
    *FROZEN, "sim/trim", "mesh/gate", "mesh/gate/*", "mesh/*/source_position",
    "*/gate/source_position", "*", "*/id", "plan/part", "tables/strip_table", "bends/wing",
    "mesh/gate/source_position", "mesh/gate/source_position/front_foil/value",
])
def test_update_refuses_a_prefix_of_a_frozen_family(tmp_path, capsys, prefix):
    path = _file(tmp_path)
    before = path.read_text()
    assert frozen(prefix)
    assert apply(path, _found(ids__plan="bbb"), prefixes=["ids", prefix]) == 1
    assert path.read_text() == before
    assert "frozen family" in capsys.readouterr().out


@pytest.mark.parametrize("prefix", [
    "ids", "ids/plan", "describe", "describe/parts", "describe/*/id",
])
def test_update_takes_a_prefix_of_a_free_family(prefix):
    assert not frozen(prefix)


def test_update_keeps_the_lines_of_the_untouched_keys(tmp_path):
    path = _file(tmp_path)
    old_lines = path.read_text().splitlines()
    assert apply(path, _found(ids__plan="bbb"), prefixes=["ids"]) == 0
    new_lines = path.read_text().splitlines()
    removed = [line for line in difflib.ndiff(old_lines, new_lines) if line.startswith("- ")]
    assert removed == ['-   "ids/plan": "aaa",']
    assert len(new_lines) == len(old_lines)


def test_merge_refuses_a_recorded_key_below_a_skipped_prefix():
    with pytest.raises(ValueError, match="skipped"):
        merge(OLD, _found(sim__trim__steps=3), prefixes=None, skipped=["sim/trim"])


def _stub(monkeypatch, tmp_path, contents):
    """`record.main` on the made-up file `contents`, with the one craft `boat` and a record
    that gives `OLD["boat"]` and, with `flight`, nothing more. Gives the path and the list of the
    `flight` arguments of the calls."""
    path = _file(tmp_path, contents)
    calls = []

    def record_of(name, flight=True):
        calls.append(flight)
        return dict(OLD["boat"])

    monkeypatch.setattr(record, "JSON_PATH", path)
    monkeypatch.setattr(record, "crafts", lambda: {"boat": None})
    monkeypatch.setattr(record, "record_of", record_of)
    return path, calls


def test_no_flight_skips_the_slow_keys_of_the_file(tmp_path, monkeypatch):
    contents = {"boat": {"sim/trim/steps": 12, "sim/warp/trim/steps": 9, **OLD["boat"]}}
    path, calls = _stub(monkeypatch, tmp_path, contents)
    before = path.read_text()
    assert record.main(["--add", "--no-flight", "--craft", "boat"]) == 0
    assert calls == [False]
    assert json.loads(path.read_text()) == contents
    assert path.read_text() == before
    # With the slow keys: the stub does not give them, so they are gone and the run fails.
    assert record.main(["--add", "--craft", "boat"]) == 1
    assert calls == [False, True]


def test_dry_run_with_no_mode_is_refused(tmp_path, monkeypatch, capsys):
    _stub(monkeypatch, tmp_path, OLD)
    with pytest.raises(SystemExit) as stop:
        record.main(["--dry-run"])
    assert stop.value.code == 2
    assert "--dry-run needs --add, --update, --remove or --change" in capsys.readouterr().err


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


def test_update_never_deletes_a_key_outside_the_prefixes(tmp_path, capsys):
    path = _file(tmp_path)
    found = {"boat": {key: value for key, value in OLD["boat"].items()
                      if key != "describe/parts_of"}}
    assert apply(path, found, prefixes=["describe/parts_of/x", "ids"]) == 1
    assert json.loads(path.read_text()) == OLD
    assert "  key gone: boat: describe/parts_of\n" in capsys.readouterr().out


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
    found = _found(ids__plan="bbb", describe__new=1)
    assert apply(path, found, prefixes=["ids", "describe/new"], dry_run=True) == 0
    assert path.read_text() == before
    out = capsys.readouterr().out
    assert "  ids: changed 1, new 0, gone 0" in out
    assert "  describe/new: changed 0, new 1, gone 0" in out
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


def test_ruled_sections_read_the_kind():
    text = ("## 2026-12-02: wing\n\n- prefixes: `sim`\n- keys removed: 1\n- ruling: a\n\n"
            "## 2026-12-08: boat, wing\n\n- kind: change\n- prefixes: `sim/warp`\n"
            "- keys changed: 2\n- ruling: b\n")
    remove, change = ruled_sections(text)
    assert (remove.kind, remove.crafts, remove.digests) == ("remove", ("wing",), ())
    assert (change.kind, change.crafts, change.prefixes) == (
        "change", ("boat", "wing"), ("sim/warp",))
    assert change.digests == ()                # a section with no digest line


def test_ruled_sections_read_the_digests():
    hex_a, hex_b = "a" * 64, "0123456789abcdef" * 4
    text = ("## 2026-12-08: boat, wing\n\n- kind: change\n- prefixes: `sim/warp`\n"
            f"- keys changed: 2\n- digest boat: {hex_a}\n- digest wing: {hex_b}\n"
            "- digest bad: 1234\n- ruling: b\n")
    change, = ruled_sections(text)
    assert change.digests == (("boat", hex_a), ("wing", hex_b))
    assert (change.digest_of("boat"), change.digest_of("bad")) == (hex_a, None)


def test_the_digest_holds_the_type_and_only_the_keys_below_the_prefixes():
    values = {"sim/warp/a": 1, "sim/warp/b": "x", "sim/other": 2.0}
    same = digest(values, ["sim/warp"])
    assert same == digest({"sim/warp/b": "x", "sim/warp/a": 1}, ["sim/warp"])   # sorted
    assert same == digest({**values, "sim/other": 3.0, "ids/x": "y"}, ["sim/warp"])
    for other in ({"sim/warp/a": 1.0}, {"sim/warp/a": True}, {"sim/warp/a": "1"},
                  {"sim/warp/c": None}):
        assert digest({**values, **other}, ["sim/warp"]) != same, other


# The remove mode (ruling T19 of stage 2, Task 5).

WING = {"ids/plan": "ccc", "mesh/count": 1, "sim/order/commands/0": "command/flap",
        "sim/limits/flap/0": "-0.35", "sim/limits/flap/1": "0.35",
        "captive/moved/gamma": "abc"}
RULING = "T19: a validation wing with no flap has no command"


def _with_wing(tmp_path):
    """A file with `OLD["boat"]` and the wing `WING`; the record of a run with the wing keys of
    `sim` and `captive/moved` gone."""
    path = _file(tmp_path, {"boat": OLD["boat"], "wing": WING})
    kept = {key: value for key, value in WING.items() if not key.startswith(("sim", "captive"))}
    return path, {"boat": dict(OLD["boat"]), "wing": kept}


def test_remove_deletes_the_keys_of_one_craft_and_writes_the_ruling(tmp_path, capsys):
    path, found = _with_wing(tmp_path)
    remove = ("wing", ["sim/order", "sim/limits/flap", "captive/moved"])
    assert apply(path, found, prefixes=[], remove=remove, ruling=RULING, today="2026-12-02") == 0
    assert json.loads(path.read_text()) == {"boat": OLD["boat"],
                                            "wing": {"ids/plan": "ccc", "mesh/count": 1}}
    assert "removed from wing: 4 keys" in capsys.readouterr().out
    assert (tmp_path / "rulings.md").read_text().endswith(
        "\n## 2026-12-02: wing\n\n- prefixes: `sim/order`, `sim/limits/flap`, `captive/moved`\n"
        "- keys removed: 4\n- ruling: T19: a validation wing with no flap has no command\n")
    # The section that the tool writes parses back to its craft, prefixes and ruling (review of
    # Task 12, m-5): the writer and the reader of rulings.md hold together.
    section, = ruled_sections((tmp_path / "rulings.md").read_text())
    assert (section.crafts, section.prefixes, section.ruling) == (
        ("wing",), ("sim/order", "sim/limits/flap", "captive/moved"),
        "- ruling: T19: a validation wing with no flap has no command")


@pytest.mark.parametrize("changes", [
    {"boat": {**OLD["boat"], "mesh/count": 4}},                  # a value of another craft
    {"wing": {"ids/plan": "ddd", "mesh/count": 1}},              # a free key of the craft
    {"wing": {"ids/plan": "ccc", "mesh/count": 1, "sim/limits/flap/0": "-0.4"}},  # below remove
])
def test_remove_fails_on_any_other_difference_and_writes_nothing(tmp_path, capsys, changes):
    path, found = _with_wing(tmp_path)
    before = path.read_text()
    found.update(changes)
    remove = ("wing", ["sim", "captive/moved"])
    assert apply(path, found, prefixes=[], remove=remove, ruling=RULING) == 1
    assert path.read_text() == before and not (tmp_path / "rulings.md").exists()
    assert "faults; nothing written" in capsys.readouterr().out


def test_remove_fails_when_the_run_still_gives_a_key(tmp_path, capsys):
    path, found = _with_wing(tmp_path)
    found["wing"]["sim/limits/flap/1"] = "0.35"
    assert apply(path, found, prefixes=[], remove=("wing", ["sim"]), ruling=RULING) == 1
    assert "key kept (the run still gives it): wing: sim/limits/flap/1" in capsys.readouterr().out


@pytest.mark.parametrize("ruling", [None, "", "  "])
def test_remove_with_no_ruling_is_refused(tmp_path, capsys, ruling):
    path, found = _with_wing(tmp_path)
    before = path.read_text()
    assert apply(path, found, prefixes=[], remove=("wing", ["sim"]), ruling=ruling) == 1
    assert path.read_text() == before
    assert "needs the text of its ruling" in capsys.readouterr().out


def test_remove_refuses_a_prefix_that_matches_no_key(tmp_path, capsys):
    path, found = _with_wing(tmp_path)
    remove = ("wing", ["sim", "captive/plain"])
    assert apply(path, found, prefixes=[], remove=remove, ruling=RULING) == 1
    assert "the remove prefixes captive/plain match no key of wing" in capsys.readouterr().out


def test_remove_goes_with_an_update_of_free_prefixes(tmp_path):
    path, found = _with_wing(tmp_path)
    found["wing"]["ids/plan"] = "ddd"
    remove = ("wing", ["sim", "captive/moved"])
    assert apply(path, found, prefixes=["ids"], remove=remove, ruling=RULING) == 0
    assert json.loads(path.read_text())["wing"] == {"ids/plan": "ddd", "mesh/count": 1}


@pytest.mark.parametrize(("remove_prefix", "skipped"), [
    ("sim", ["sim/trim"]),             # the remove prefix is above a skipped prefix
    ("sim/trim/pitch", ["sim/trim"]),  # the remove prefix is below a skipped prefix
    ("sim/trim", ["sim/trim"]),        # the same prefix
])
def test_remove_refuses_a_prefix_below_or_above_a_skipped_prefix(
        tmp_path, capsys, remove_prefix, skipped):
    """A run with `--no-flight` does not record the keys below its skipped prefixes: a remove
    that covers them would keep some keys and write a wrong count."""
    path, found = _with_wing(tmp_path)
    before = path.read_text()
    remove = ("wing", [remove_prefix])
    assert apply(path, found, prefixes=[], skipped=skipped, remove=remove, ruling=RULING) == 1
    assert path.read_text() == before and not (tmp_path / "rulings.md").exists()
    assert "below or above a skipped prefix" in capsys.readouterr().out


def test_remove_deletes_a_craft_that_the_list_no_longer_has(tmp_path, capsys):
    # Stage 3, Task 9 (ruling W4): a craft whose source is deleted cannot be recorded; with the
    # names of the list (`known`) its keys go with no compare, and with no key left it goes from
    # the file. The other crafts of the run are compared as before.
    path, found = _with_wing(tmp_path)
    del found["wing"]
    assert apply(path, found, prefixes=[], remove=("wing", ["*"]), ruling=RULING,
                 known=("boat",), today="2026-12-03") == 0
    assert json.loads(path.read_text()) == {"boat": OLD["boat"]}
    assert "removed from wing: 6 keys" in capsys.readouterr().out
    assert "- keys removed: 6\n" in (tmp_path / "rulings.md").read_text()
    # a part of the keys: the craft stays with the others
    path, found = _with_wing(tmp_path)
    del found["wing"]
    assert apply(path, found, prefixes=[], remove=("wing", ["sim"]), ruling=RULING,
                 known=("boat",)) == 0
    assert json.loads(path.read_text())["wing"] == {
        key: value for key, value in WING.items() if not key.startswith("sim")}


def test_remove_of_a_craft_that_is_not_recorded_is_refused_while_the_list_has_it(tmp_path,
                                                                                capsys):
    path, found = _with_wing(tmp_path)
    before = path.read_text()
    del found["wing"]
    for known in (None, ("boat", "wing")):
        assert apply(path, found, prefixes=[], remove=("wing", ["*"]), ruling=RULING,
                     known=known) == 1
        assert "the run did not record wing" in capsys.readouterr().out
    assert path.read_text() == before
    # another craft of the run that differs is still a fault
    found["boat"] = {**OLD["boat"], "mesh/count": 4}
    assert apply(path, found, prefixes=[], remove=("wing", ["*"]), ruling=RULING,
                 known=("boat",)) == 1
    assert path.read_text() == before
    capsys.readouterr()
    # a misspelt craft (not in the list, not in the file) is refused: its prefixes match no key
    _, found = _with_wing(tmp_path)
    assert apply(path, found, prefixes=[], remove=("wnig", ["*"]), ruling=RULING,
                 known=("boat", "wing")) == 1
    assert "match no key" in capsys.readouterr().out
    assert path.read_text() == before and not (tmp_path / "rulings.md").exists()



# The rulings of the file of today (final wave of stage 3, final review of the gate M2). The tool
# writes a section of `rulings.md` for each `--remove`, and `--remove` needs a ruling
# (`test_remove_with_no_ruling_is_refused`); `--update` refuses a frozen prefix
# (`test_update_refuses_a_prefix_of_a_frozen_family`). The test below reads the sections back:
# a removed group cannot come back into the file of today with no word.

HERE = Path(__file__).parent
RE_KEYED = {("tilted_propeller", "sim/actuator_limits"): "keyed again by neutral names"}
"""A remove whose keys came back by `--add` under the same prefix, with the words of its
ruling: F3 of stage 2 removed 8 keys and put 8 back, 6 with the same names (the final review of
the gate, stage 3)."""


def test_each_ruled_remove_matches_no_key_of_the_baseline_of_today():
    baseline = json.loads((HERE / "typed_crafts.json").read_text())
    text = (HERE / "rulings.md").read_text()
    sections = ruled_sections(text)
    # A parse check in place of a count: one section for each heading, and each section gives a
    # craft, a prefix and its ruling line.
    headings = [line[3:] for line in text.splitlines() if line.startswith("## ")]
    assert [section.heading for section in sections] == headings and headings
    for section in sections:
        assert section.crafts and section.prefixes, section
        assert len(section.ruling) > len("- ruling: "), section
    # An add section: each of its prefixes matches a key of each of its crafts today.
    for section in sections:
        if section.kind == "add":
            for craft in section.crafts:
                assert all(any(under(key, [prefix]) for key in baseline[craft])
                           for prefix in section.prefixes), (craft, section.heading)
    removes = [(craft, prefix, section.ruling) for section in sections
               if section.kind == "remove" for craft in section.crafts for prefix in section.prefixes]
    for craft, prefix, ruling in removes:
        if prefix == "*":
            assert craft not in baseline, (craft, ruling)  # a whole craft went
        elif (craft, prefix) in RE_KEYED:
            assert RE_KEYED[craft, prefix] in ruling
            assert any(under(key, [prefix]) for key in baseline[craft])
        else:
            back = [key for key in baseline.get(craft, {}) if under(key, [prefix])]
            assert back == [], (craft, prefix, ruling)


# The change mode (the ruled change of a frozen key, route a of the step time design).

WARP = {"ids/plan": "aaa", "sim/warp/a": 1.0, "sim/warp/b": 2.0, "sim/other": 3.0}


def _warp(tmp_path):
    return _file(tmp_path, {"boat": WARP, "wing": {"sim/warp/a": 5.0}})


def test_change_writes_the_new_values_below_the_prefix_and_the_ruling(tmp_path, capsys):
    path = _warp(tmp_path)
    found = {"boat": {**WARP, "sim/warp/a": 1.0000001}, "wing": {"sim/warp/a": 5.0}}
    assert apply(path, found, prefixes=[], change=("sim/warp",), ruling="K1",
                 today="2026-12-08") == 0
    assert json.loads(path.read_text()) == found
    assert "changed: 1 keys of boat" in capsys.readouterr().out
    text = (tmp_path / "rulings.md").read_text()
    # The digest of the craft after the change (final review of the step time branch,
    # Important 1): the sorted lines `key=value` below the prefix, the value as JSON text.
    lines = "sim/warp/a=1.0000001\nsim/warp/b=2.0"
    mark = hashlib.sha256(lines.encode()).hexdigest()
    assert mark == digest(found["boat"], ["sim/warp"])
    assert text.endswith("\n## 2026-12-08: boat\n\n- kind: change\n- prefixes: `sim/warp`\n"
                         f"- keys changed: 1\n- digest boat: {mark}\n- ruling: K1\n")
    section, = ruled_sections(text)
    assert (section.kind, section.crafts, section.prefixes, section.ruling, section.digests) == (
        "change", ("boat",), ("sim/warp",), "- ruling: K1", (("boat", mark),))


def test_change_writes_one_digest_for_each_craft_that_changed(tmp_path):
    path = _warp(tmp_path)
    found = {"boat": {**WARP, "sim/warp/b": 2.5}, "wing": {"sim/warp/a": 5.5}}
    assert apply(path, found, prefixes=[], change=("sim/warp",), ruling="K1") == 0
    section, = ruled_sections((tmp_path / "rulings.md").read_text())
    written = json.loads(path.read_text())
    assert section.digests == tuple((craft, digest(written[craft], ["sim/warp"]))
                                    for craft in ("boat", "wing"))
    assert section.digest_of("boat") != section.digest_of("wing")
    assert section.digest_of("other") is None


@pytest.mark.parametrize("fault", ["new", "gone"])
def test_change_fails_on_a_new_or_gone_key_below_the_prefix_and_writes_nothing(
        tmp_path, capsys, fault):
    path = _warp(tmp_path)
    before = path.read_text()
    boat = {**WARP, "sim/warp/a": 1.5}
    if fault == "new":
        boat["sim/warp/c"] = 1.0
    else:
        del boat["sim/warp/b"]
    assert apply(path, {"boat": boat}, prefixes=[], change=("sim/warp",), ruling="K1") == 1
    assert path.read_text() == before and not (tmp_path / "rulings.md").exists()
    assert f"key {fault} (a change keeps the names): boat: sim/warp/" in capsys.readouterr().out


@pytest.mark.parametrize("outside", [
    {"sim/other": 3.5}, {"ids/plan": "bbb"}, {"mesh/n": 1}, {"sim/other": None}])
def test_change_fails_on_a_difference_outside_the_prefix_and_writes_nothing(
        tmp_path, capsys, outside):
    path = _warp(tmp_path)
    before = path.read_text()
    boat = {**WARP, "sim/warp/a": 1.5, **outside}
    boat = {key: value for key, value in boat.items() if value is not None}
    assert apply(path, {"boat": boat}, prefixes=[], change=("sim/warp",), ruling="K1") == 1
    assert path.read_text() == before and not (tmp_path / "rulings.md").exists()
    assert "faults; nothing written" in capsys.readouterr().out


@pytest.mark.parametrize("ruling", [None, "", "  "])
def test_change_with_no_ruling_is_refused(tmp_path, capsys, ruling):
    path = _warp(tmp_path)
    before = path.read_text()
    found = {"boat": {**WARP, "sim/warp/a": 1.5}}
    assert apply(path, found, prefixes=[], change=("sim/warp",), ruling=ruling) == 1
    assert path.read_text() == before and not (tmp_path / "rulings.md").exists()
    assert "needs the text of its ruling" in capsys.readouterr().out


def test_change_with_no_changed_key_is_refused(tmp_path, capsys):
    path = _warp(tmp_path)
    assert apply(path, {"boat": dict(WARP)}, prefixes=[], change=("sim/warp",), ruling="K1") == 1
    assert not (tmp_path / "rulings.md").exists()
    assert "no key below sim/warp changes" in capsys.readouterr().out


def test_change_cannot_be_used_with_update_or_remove_or_a_skipped_prefix(tmp_path):
    path = _warp(tmp_path)
    found = {"boat": {**WARP, "sim/warp/a": 1.5}}
    assert apply(path, found, prefixes=["ids"], change=("sim/warp",), ruling="K1") == 1
    assert apply(path, found, prefixes=[], change=("sim/warp",), ruling="K1",
                 remove=("boat", ["sim/other"])) == 1
    assert apply(path, found, prefixes=[], change=("sim/warp",), ruling="K1",
                 skipped=["sim/warp/b"]) == 1
    assert json.loads(path.read_text())["boat"]["sim/warp/a"] == 1.0


def test_the_command_line_takes_change_with_a_ruling_only():
    with pytest.raises(SystemExit):
        record.main(["--change", "sim/warp"])
    with pytest.raises(SystemExit):
        record.main(["--change", "sim/warp", "--add", "--ruling", "K1"])


def test_change_refuses_the_add_mode_and_writes_nothing(tmp_path, capsys):
    path = _warp(tmp_path)
    before = path.read_text()
    found = {"boat": {**WARP, "sim/warp/a": 1.5, "sim/warp/c": 1.0}}
    assert apply(path, found, prefixes=None, change=("sim/warp",), ruling="K1") == 1
    assert path.read_text() == before and not (tmp_path / "rulings.md").exists()
    assert "a change cannot be used with --add" in capsys.readouterr().out


def test_ruled_sections_read_an_add_section():
    text = ("## 2026-12-16: boat, wing\n\n- kind: add\n- prefixes: `mesh/lattice/*/pivot`\n"
            "- keys added: 3\n- ruling: c\n")
    (added,) = ruled_sections(text)
    assert (added.kind, added.crafts, added.prefixes, added.digests) == (
        "add", ("boat", "wing"), ("mesh/lattice/*/pivot",), ())


def test_ruled_sections_refuse_an_unknown_kind():
    text = "## 2026-12-08: boat\n\n- kind: chnage\n- prefixes: `sim`\n- ruling: b\n"
    with pytest.raises(ValueError, match="2026-12-08: boat.*chnage"):
        ruled_sections(text)
