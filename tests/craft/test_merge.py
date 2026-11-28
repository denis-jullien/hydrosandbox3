# tests/craft/test_merge.py
from pathlib import Path

import pytest

from hydrosandbox.craft.files import load_description
from hydrosandbox.errors import InvalidCraft

HEAD = "header:\n  format: 1\n"


def _write(folder: Path, name: str, text: str) -> Path:
    path = folder / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
    return path


def _errors(error: InvalidCraft) -> list[dict[str, object]]:
    errors = error.data["errors"]
    assert isinstance(errors, list)
    return errors


def test_the_including_file_wins_and_maps_merge(tmp_path):
    _write(tmp_path, "base.yaml", HEAD + "values:\n  beam_m: 6.0\n  mass_kg: 30000\n")
    top = _write(tmp_path, "top.yaml",
                 "header:\n  format: 1\n  includes: [base.yaml]\nvalues:\n  beam_m: 4.0\n")
    d = load_description(top)
    assert d.data["values"] == {"beam_m": 4.0, "mass_kg": 30000}
    assert "header" not in d.data
    assert d.origin(("values", "beam_m")).file.endswith("top.yaml")
    assert d.origin(("values", "mass_kg")).file.endswith("base.yaml")
    assert [o.path for o in d.overrides] == [("values", "beam_m")]
    assert d.overrides[0].loser.file.endswith("base.yaml")
    assert d.overrides[0].winner.file.endswith("top.yaml")
    assert [p.name for p in d.files] == ["base.yaml", "top.yaml"]
    assert d.folder_of(("values", "mass_kg")) == tmp_path.resolve()


def test_a_later_include_wins_over_an_earlier_one(tmp_path):
    _write(tmp_path, "a.yaml", HEAD + "values: {x: 1, y: 1}\n")
    _write(tmp_path, "b.yaml", HEAD + "values: {x: 2}\n")
    top = _write(tmp_path, "top.yaml", "header:\n  format: 1\n  includes: [a.yaml, b.yaml]\n")
    d = load_description(top)
    assert d.data["values"] == {"x": 2, "y": 1}
    assert d.origin(("values", "x")).file.endswith("b.yaml")
    assert d.overrides[0].loser.file.endswith("a.yaml")


def test_a_list_replaces_a_list_whole(tmp_path):
    _write(tmp_path, "base.yaml", HEAD + "l: [1, 2, 3]\n")
    top = _write(tmp_path, "top.yaml",
                 "header:\n  format: 1\n  includes: [base.yaml]\nl: [9]\n")
    d = load_description(top)
    assert d.data["l"] == [9]
    assert d.origin(("l", 0)).file.endswith("top.yaml")
    assert ("l", 1) not in d.origins
    assert [o.path for o in d.overrides] == [("l",)]


def test_null_removes_a_key(tmp_path):
    _write(tmp_path, "base.yaml", HEAD + "values: {a: 1, b: {c: 2}}\n")
    top = _write(tmp_path, "top.yaml",
                 "header:\n  format: 1\n  includes: [base.yaml]\nvalues:\n  a:\n  b:\n")
    d = load_description(top)
    assert d.data["values"] == {}
    assert ("values", "b", "c") not in d.origins
    assert [o.path for o in d.overrides] == [("values", "a"), ("values", "b")]
    assert d.overrides[0].winner.file.endswith("top.yaml")


def test_a_null_with_nothing_to_remove_is_an_error(tmp_path):
    top = _write(tmp_path, "top.yaml", HEAD + "values:\n  a:\n  b: 1\n")
    with pytest.raises(InvalidCraft) as raised:
        load_description(top)
    [error] = _errors(raised.value)
    assert error["kind"] == "NullRemovesNothing"
    assert error["line"] == 4
    assert error["path"] == ["values", "a"]
    assert str(error["message"]).startswith("values.a: the key has no value. Write its value")
    # A `null` written as a value keeps the rule of the null.
    top.write_text(HEAD + "values:\n  a: null\n  b: 1\n")
    with pytest.raises(InvalidCraft) as raised:
        load_description(top)
    [error] = _errors(raised.value)
    assert str(error["message"]).startswith("values.a: a null removes a key of an included file")


def test_a_map_key_with_nothing_under_it_says_to_write_its_content(tmp_path):
    top = _write(tmp_path, "top.yaml", HEAD + "body:\n# the body is not written yet\n")
    with pytest.raises(InvalidCraft) as raised:
        load_description(top)
    [error] = _errors(raised.value)
    assert (error["kind"], error["line"], error["path"]) == ("NullRemovesNothing", 3, ["body"])
    assert "body: the key has no value" in str(error["message"])
    assert "its content under it, indented" in str(error["message"])


def test_an_empty_value_in_a_file_with_no_includes_is_refused(tmp_path):
    top = _write(tmp_path, "top.yaml", HEAD + "frame:\n")
    with pytest.raises(InvalidCraft) as raised:
        load_description(top)
    [error] = _errors(raised.value)
    assert error["kind"] == "NullRemovesNothing"
    assert error["line"] == 3


def test_a_null_inside_a_new_map_is_refused(tmp_path):
    _write(tmp_path, "base.yaml", HEAD + "values: {a: 1}\n")
    top = _write(tmp_path, "top.yaml", "header:\n  format: 1\n  includes: [base.yaml]\n"
                 "new_map:\n  k:\n")
    with pytest.raises(InvalidCraft) as raised:
        load_description(top)
    [error] = _errors(raised.value)
    assert error["kind"] == "NullRemovesNothing"
    assert error["line"] == 5
    assert error["path"] == ["new_map", "k"]


def _pair(tmp_path, base, over):
    _write(tmp_path, "base.yaml", HEAD + base)
    top = _write(tmp_path, "top.yaml",
                 "header:\n  format: 1\n  includes: [base.yaml]\n" + over)
    return load_description(top)


def test_a_list_replaced_by_a_text(tmp_path):
    d = _pair(tmp_path, "at_m: [1, 2, 3]\n", "at_m: rudder.first.le\n")
    assert d.data["at_m"] == "rudder.first.le"
    assert ("at_m", 0) not in d.origins
    [o] = d.overrides
    assert o.path == ("at_m",)
    assert o.winner.file.endswith("top.yaml")
    assert o.loser.file.endswith("base.yaml")
    assert o.loser.line == 3


def test_a_list_replaced_by_a_map(tmp_path):
    d = _pair(tmp_path, "cg_m: [0, 0, 0]\n",
              "cg_m: {in: poc_sim, at_m: [6.495, 0.0, 1.72875]}\n")
    assert d.data["cg_m"] == {"in": "poc_sim", "at_m": [6.495, 0.0, 1.72875]}
    assert ("cg_m", 0) not in d.origins
    assert d.origin(("cg_m", "in")).file.endswith("top.yaml")
    assert d.origin(("cg_m", "at_m", 2)).file.endswith("top.yaml")
    [o] = d.overrides
    assert o.path == ("cg_m",)
    assert o.loser.file.endswith("base.yaml")


def test_a_map_replaced_by_a_list(tmp_path):
    d = _pair(tmp_path, "cg_m: {in: a, at_m: [1, 2, 3]}\n", "cg_m: [0, 0, 0]\n")
    assert d.data["cg_m"] == [0, 0, 0]
    assert not [k for k in d.origins if k[:1] == ("cg_m",) and k[1:2] == ("in",)]
    assert ("cg_m", "at_m") not in d.origins
    assert ("cg_m", "at_m", 0) not in d.origins
    assert d.origin(("cg_m", 1)).file.endswith("top.yaml")
    [o] = d.overrides
    assert o.path == ("cg_m",)
    assert o.winner.file.endswith("top.yaml")
    assert o.loser.file.endswith("base.yaml")


def test_two_maps_of_the_same_key_still_merge(tmp_path):
    d = _pair(tmp_path, "cg_m: {in: a, at_m: [1, 2, 3]}\n", "cg_m: {at_m: [4, 5, 6]}\n")
    assert d.data["cg_m"] == {"in": "a", "at_m": [4, 5, 6]}
    assert [o.path for o in d.overrides] == [("cg_m", "at_m")]
    assert d.origin(("cg_m", "in")).file.endswith("base.yaml")


def test_a_file_included_two_times_is_read_one_time(tmp_path):
    _write(tmp_path, "base.yaml", HEAD + "values: {x: 1}\n")
    _write(tmp_path, "sub/mid.yaml",
           "header:\n  format: 1\n  includes: ['../base.yaml']\nvalues: {y: 2}\n")
    top = _write(tmp_path, "top.yaml",
                 "header:\n  format: 1\n  includes: [base.yaml, sub/mid.yaml, sub/../base.yaml]\n")
    d = load_description(top)
    assert [p.name for p in d.files] == ["base.yaml", "mid.yaml", "top.yaml"]
    assert d.data["values"] == {"x": 1, "y": 2}
    assert d.overrides == ()


def test_a_loop_of_includes_names_the_chain(tmp_path):
    _write(tmp_path, "a.yaml", "header:\n  format: 1\n  includes: [b.yaml]\n")
    _write(tmp_path, "b.yaml", "header:\n  format: 1\n  includes: [a.yaml]\n")
    with pytest.raises(InvalidCraft) as raised:
        load_description(tmp_path / "a.yaml")
    [error] = _errors(raised.value)
    assert error["kind"] == "IncludeLoop"
    assert "a.yaml -> b.yaml -> a.yaml" in str(error["message"])
    assert str(error["file"]).endswith("b.yaml")
    assert error["line"] == 3


def test_an_include_that_does_not_exist_names_the_line_of_the_include(tmp_path):
    top = _write(tmp_path, "top.yaml",
                 "header:\n  format: 1\n  includes:\n    - base.yaml\n    - nope.yaml\n")
    _write(tmp_path, "base.yaml", HEAD)
    with pytest.raises(InvalidCraft) as raised:
        load_description(top)
    [error] = _errors(raised.value)
    assert error["kind"] == "IncludeNotFound"
    assert str(error["file"]).endswith("top.yaml")
    assert error["line"] == 5
    assert "nope.yaml" in str(error["message"])


def test_a_format_that_is_not_1_is_refused(tmp_path):
    top = _write(tmp_path, "top.yaml", "header:\n  format: 2\n")
    with pytest.raises(InvalidCraft) as raised:
        load_description(top)
    [error] = _errors(raised.value)
    assert error["kind"] == "FormatNotSupported"
    assert error["line"] == 2
    assert "format: 1" in str(error["message"])


def test_a_file_with_no_header_is_refused(tmp_path):
    top = _write(tmp_path, "top.yaml", "values: {a: 1}\n")
    with pytest.raises(InvalidCraft) as raised:
        load_description(top)
    [error] = _errors(raised.value)
    assert error["kind"] == "HeaderMissing"
    assert "format: 1" in str(error["message"])


def test_an_included_file_needs_a_header_too(tmp_path):
    _write(tmp_path, "base.yaml", "values: {a: 1}\n")
    top = _write(tmp_path, "top.yaml", "header:\n  format: 1\n  includes: [base.yaml]\n")
    with pytest.raises(InvalidCraft) as raised:
        load_description(top)
    assert str(_errors(raised.value)[0]["file"]).endswith("base.yaml")


def test_a_map_that_exists_in_two_files_has_the_origin_of_the_later_one(tmp_path):
    _write(tmp_path, "base.yaml", HEAD + "values: {a: 1}\n")
    top = _write(tmp_path, "top.yaml",
                 "header:\n  format: 1\n  includes: [base.yaml]\nvalues:\n  b: 2\n")
    d = load_description(top)
    assert d.origin(("values",)).file.endswith("top.yaml")
    assert d.origin(("values", "a")).file.endswith("base.yaml")
    assert d.overrides == ()
    with pytest.raises(KeyError):
        d.origin(("values", "zzz"))


def test_an_unknown_header_key_is_refused_with_the_nearest(tmp_path):
    top = _write(tmp_path, "top.yaml", "header:\n  format: 1\n  include: [a.yaml]\n")
    with pytest.raises(InvalidCraft) as raised:
        load_description(top)
    [error] = _errors(raised.value)
    assert error["kind"] == "HeaderKeyUnknown"
    assert error["line"] == 3
    assert error["nearest"] == "includes"
    assert "`format` and `includes`" in str(error["message"])


def test_an_unknown_header_key_with_nothing_close_has_no_nearest(tmp_path):
    top = _write(tmp_path, "top.yaml", "header:\n  format: 1\n  zzzzzz: 1\n")
    with pytest.raises(InvalidCraft) as raised:
        load_description(top)
    [error] = _errors(raised.value)
    assert error["kind"] == "HeaderKeyUnknown"
    assert "nearest" not in error


def test_three_levels_of_includes_give_the_overrides_in_order(tmp_path):
    inc = "header:\n  format: 1\n  includes: [{}]\nx: {}\n"
    _write(tmp_path, "c.yaml", HEAD + "x: 1\n")
    _write(tmp_path, "a.yaml", inc.format("c.yaml", 2))
    _write(tmp_path, "b.yaml", HEAD + "x: 3\n")
    top = _write(tmp_path, "top.yaml", inc.format("a.yaml, b.yaml", 4))
    d = load_description(top)
    assert d.data["x"] == 4
    assert [p.name for p in d.files] == ["c.yaml", "a.yaml", "b.yaml", "top.yaml"]
    pairs = [(Path(o.loser.file).name, Path(o.winner.file).name) for o in d.overrides]
    assert pairs == [("c.yaml", "a.yaml"), ("a.yaml", "b.yaml"), ("b.yaml", "top.yaml")]


def test_a_diamond_is_not_a_loop_and_has_one_override(tmp_path):
    _write(tmp_path, "shared.yaml", HEAD + "x: 1\n")
    _write(tmp_path, "a.yaml", "header:\n  format: 1\n  includes: [shared.yaml]\nx: 2\n")
    _write(tmp_path, "b.yaml", "header:\n  format: 1\n  includes: [shared.yaml]\n")
    top = _write(tmp_path, "top.yaml", "header:\n  format: 1\n  includes: [a.yaml, b.yaml]\n")
    d = load_description(top)
    assert d.data["x"] == 2
    assert [p.name for p in d.files] == ["shared.yaml", "a.yaml", "b.yaml", "top.yaml"]
    [o] = d.overrides
    assert Path(o.loser.file).name == "shared.yaml"
    assert Path(o.winner.file).name == "a.yaml"


def test_folder_of_is_the_folder_of_the_included_file(tmp_path):
    _write(tmp_path, "sub/base.yaml", HEAD + "table: t.csv\n")
    top = _write(tmp_path, "top.yaml", "header:\n  format: 1\n  includes: [sub/base.yaml]\n"
                 "other: 1\n")
    d = load_description(top)
    assert d.folder_of(("table",)) == (tmp_path / "sub").resolve()
    assert d.folder_of(("other",)) == tmp_path.resolve()


def test_includes_as_one_text_is_refused(tmp_path):
    top = _write(tmp_path, "top.yaml", "header:\n  format: 1\n  includes: base.yaml\n")
    with pytest.raises(InvalidCraft) as raised:
        load_description(top)
    [error] = _errors(raised.value)
    assert error["kind"] == "IncludesNotList"
    assert error["line"] == 3


def test_an_include_item_that_is_not_text_is_refused(tmp_path):
    top = _write(tmp_path, "top.yaml", "header:\n  format: 1\n  includes:\n    - 5\n")
    with pytest.raises(InvalidCraft) as raised:
        load_description(top)
    [error] = _errors(raised.value)
    assert error["kind"] == "IncludeNotText"
    assert error["line"] == 4


def test_an_include_that_names_a_folder_is_refused(tmp_path):
    (tmp_path / "folder").mkdir()
    top = _write(tmp_path, "top.yaml", "header:\n  format: 1\n  includes: [folder]\n")
    with pytest.raises(InvalidCraft) as raised:
        load_description(top)
    [error] = _errors(raised.value)
    assert error["kind"] == "IncludeNotFound"
    assert error["line"] == 3


def test_an_empty_include_list_is_fine(tmp_path):
    top = _write(tmp_path, "top.yaml", "header:\n  format: 1\n  includes: []\nx: 1\n")
    d = load_description(top)
    assert d.data == {"x": 1}
    assert [p.name for p in d.files] == ["top.yaml"]
