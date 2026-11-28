# tests/craft/test_files.py
import subprocess
import sys
from pathlib import Path

import pytest

from hydrosandbox.craft.files import Origin, Table, read_table, read_yaml
from hydrosandbox.errors import InvalidCraft

DATA = Path(__file__).parent / "data"


def _errors(error: InvalidCraft) -> list[dict[str, object]]:
    errors = error.data["errors"]
    assert isinstance(errors, list)
    return errors


def test_yaml_1_2_types_and_origins(tmp_path):
    f = tmp_path / "a.yaml"
    f.write_text("values:\n  beam_m: 6.057625\n  flag: no\n  big: 1e3\n  y: beam_m / 2 - 0.167312\n")
    data, origins = read_yaml(f)
    assert data["values"] == {"beam_m": 6.057625, "flag": "no", "big": 1000.0,
                              "y": "beam_m / 2 - 0.167312"}
    assert origins[("values", "y")] == Origin(str(f), 5, 3)
    assert origins[("values", "y")].text() == f"{f}:5"
    assert origins[("values",)] == Origin(str(f), 1, 1)


def test_the_data_is_plain_python_and_list_items_have_origins(tmp_path):
    f = tmp_path / "a.yaml"
    f.write_text("header:\n  includes:\n    - one.yaml\n    - two.yaml\nnothing:\nok: true\n")
    data, origins = read_yaml(f)
    assert type(data) is dict
    assert type(data["header"]) is dict
    assert type(data["header"]["includes"]) is list
    assert data["header"]["includes"] == ["one.yaml", "two.yaml"]
    assert data["nothing"] is None
    assert data["ok"] is True
    assert origins[("header", "includes", 1)] == Origin(str(f), 4, 7)
    assert origins[("header", "includes")] == Origin(str(f), 2, 3)


def test_a_key_typed_two_times_is_refused_with_its_line(tmp_path):
    f = tmp_path / "a.yaml"
    f.write_text("values:\n  a: 1\n  a: 2\n")
    with pytest.raises(InvalidCraft) as caught:
        read_yaml(f)
    error = _errors(caught.value)[0]
    assert error["file"] == str(f)
    assert error["line"] == 3
    assert f"{f}:3:" in caught.value.message


def test_anchors_and_merge_keys_work_inside_one_file(tmp_path):
    f = tmp_path / "a.yaml"
    f.write_text("base: &base\n  chord_m: 0.1\n  span_m: 1.0\nwing:\n  <<: *base\n  span_m: 2.0\n")
    data, _ = read_yaml(f)
    assert data["wing"] == {"chord_m": 0.1, "span_m": 2.0}
    assert type(data["wing"]) is dict


def test_a_file_that_is_not_a_map_is_refused(tmp_path):
    f = tmp_path / "a.yaml"
    f.write_text("- 1\n- 2\n")
    with pytest.raises(InvalidCraft) as caught:
        read_yaml(f)
    assert f"{f}:1:" in caught.value.message
    assert "map" in caught.value.message


def test_a_file_that_does_not_exist_or_does_not_parse_is_refused(tmp_path):
    with pytest.raises(InvalidCraft, match="missing.yaml"):
        read_yaml(tmp_path / "missing.yaml")
    f = tmp_path / "bad.yaml"
    f.write_text("a: [1, 2\nb: 3\n")
    with pytest.raises(InvalidCraft) as caught:
        read_yaml(f)
    assert _errors(caught.value)[0]["file"] == str(f)
    assert _errors(caught.value)[0]["line"] == 2


def test_the_error_lists_each_error_on_one_line():
    errors = [
        {"kind": "A", "message": "first", "file": "x.yaml", "line": 2, "column": 1, "path": ["a"]},
        {"kind": "B", "message": "second", "file": "y.yaml", "line": 7, "column": 3, "path": []},
    ]
    error = InvalidCraft.from_errors(errors)
    assert error.message.splitlines() == ["x.yaml:2: first", "y.yaml:7: second"]
    assert error.data["errors"] == errors
    assert error.kind == "InvalidCraft"


def test_table_cells_are_text_with_row_and_column(tmp_path):
    f = tmp_path / "t.csv"
    f.write_text("station,chord_m,twist_deg\n0,0.10,1\n1,0.08,\n")
    table = read_table(f)
    assert table.columns == ("station", "chord_m", "twist_deg")
    assert table.rows == ({"station": "0", "chord_m": "0.10", "twist_deg": "1"},
                          {"station": "1", "chord_m": "0.08", "twist_deg": ""})
    # Row 2 is the second data row; line 1 is the header.
    assert table.origin(2, "chord_m") == Origin(str(f), 3, 3)
    assert table.origin(1, "station") == Origin(str(f), 2, 1)


def test_table_of_a_spreadsheet(tmp_path):
    f = tmp_path / "t.csv"
    f.write_bytes(b'\xef\xbb\xbfname,note\r\nroot,"a, b"\r\ntip,x\r\n,\r\n\r\n')
    table = read_table(f)
    assert table.columns == ("name", "note")
    assert table.rows == ({"name": "root", "note": "a, b"}, {"name": "tip", "note": "x"})


def test_table_fixture_file_is_read():
    table = read_table(DATA / "stations.csv")
    assert table.columns[0] == "station"
    assert len(table.rows) == 3


def test_table_with_two_columns_of_one_name_is_refused(tmp_path):
    f = tmp_path / "t.csv"
    f.write_text("a,b,a\n1,2,3\n")
    with pytest.raises(InvalidCraft) as caught:
        read_table(f)
    assert f"{f}:1:" in caught.value.message
    assert "a" in caught.value.message


def test_table_that_is_empty_or_has_a_short_row_is_refused(tmp_path):
    f = tmp_path / "t.csv"
    f.write_text("")
    with pytest.raises(InvalidCraft, match="t.csv"):
        read_table(f)
    f.write_text("a,b\n1,2,3\n")
    with pytest.raises(InvalidCraft) as caught:
        read_table(f)
    assert f"{f}:2:" in caught.value.message


def test_import_hydrosandbox_does_not_import_ruamel():
    code = ("import sys, hydrosandbox, hydrosandbox.craft\n"
            "assert 'ruamel' not in sys.modules, 'ruamel imported'\n")
    subprocess.run([sys.executable, "-c", code], check=True)


def test_an_anchored_or_aliased_boolean_stays_a_bool(tmp_path):
    f = tmp_path / "a.yaml"
    f.write_text("a: &x true\nb: *x\nc: &y false\nd: *y\n")
    data, _ = read_yaml(f)
    assert [type(data[k]) for k in "abcd"] == [bool] * 4
    assert [data[k] for k in "abcd"] == [True, True, False, False]


def test_a_key_from_a_merge_key_has_the_origin_of_the_map_that_merges(tmp_path):
    f = tmp_path / "a.yaml"
    f.write_text("base: &base\n  chord_m: 0.1\nwing:\n  <<: *base\n  span_m: 2.0\n")
    _, origins = read_yaml(f)
    assert origins[("wing", "span_m")] == Origin(str(f), 5, 3)
    assert origins[("wing", "chord_m")] == Origin(str(f), 3, 1)


def test_a_custom_tag_is_refused_and_a_core_tag_is_read(tmp_path):
    f = tmp_path / "a.yaml"
    f.write_text("a: 1\nb: !foo 3\n")
    with pytest.raises(InvalidCraft) as caught:
        read_yaml(f)
    assert f"{f}:2:" in caught.value.message
    assert "!foo" in caught.value.message
    g = tmp_path / "g.yaml"
    g.write_text("a: !foo {k: 1}\n")
    with pytest.raises(InvalidCraft, match=":1:"):
        read_yaml(g)
    ok = tmp_path / "ok.yaml"
    ok.write_text("a: !!str 5\nb: !!float 2\n")
    data, _ = read_yaml(ok)
    assert data == {"a": "5", "b": 2.0}
    assert type(data["b"]) is float


def test_a_core_tag_that_does_not_fit_its_value_is_an_error_of_the_file(tmp_path):
    f = tmp_path / "a.yaml"
    f.write_text("values:\n  beam_m: !!int x\n")
    with pytest.raises(InvalidCraft, match="!!int") as caught:
        read_yaml(f)
    errors = caught.value.data["errors"]
    assert isinstance(errors, list)
    (entry,) = errors
    assert (entry["kind"], entry["file"]) == ("TagNotAllowed", str(f))


def test_a_cell_with_a_line_break_is_refused_with_its_row(tmp_path):
    f = tmp_path / "t.csv"
    f.write_text('a,b\n1,2\n"x\ny",z\n')
    with pytest.raises(InvalidCraft) as caught:
        read_table(f)
    assert f"{f}:3:" in caught.value.message
    assert "row 2" in caught.value.message
    assert "one line" in caught.value.message


def test_a_cell_with_a_form_feed_keeps_the_origins_of_the_cells_after_it(tmp_path):
    f = tmp_path / "t.csv"
    f.write_text("a,b\nx\x0cy,z\nk,m\n")
    table = read_table(f)
    assert table.rows[0] == {"a": "x\x0cy", "b": "z"}
    assert table.origin(1, "b") == Origin(str(f), 2, 5)
    assert table.origin(2, "a") == Origin(str(f), 3, 1)


def test_a_table_cannot_be_made_with_no_origins(tmp_path):
    with pytest.raises(TypeError):
        Table(tmp_path / "t.csv", ("a",), ({"a": "1"},))  # type: ignore[call-arg]  # pyright: ignore
