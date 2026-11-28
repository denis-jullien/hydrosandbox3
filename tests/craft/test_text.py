# tests/craft/test_text.py
"""The text pass as a result (`hs.craft.read`), the overlays (`texts`), the spans, the origin of
each number and the names of the built craft (design 7.6 of the studio workbench)."""

import shutil
from pathlib import Path

import pytest

import hydrosandbox as hs
from hydrosandbox.craft.files import Reader
from hydrosandbox.craft.keys import KEYS, Fields, Key
from hydrosandbox.craft.result import Text
from hydrosandbox.errors import InvalidCraft, InvalidGeometry

DATA = Path(__file__).resolve().parent / "data"
TWIN = DATA / "twin" / "twin.yaml"
ELEVATOR = DATA / "minipoc_elevator" / "elevator.yaml"
Span = hs.craft.Span
ValueOrigin = hs.craft.ValueOrigin

SMALL = """\
header:
  format: 1

# A small craft for the tests of the text.

values:
  beam_m: 0.80   # comment
  y_rudder_m: beam_m / 2 - 0.09

body:
  mass_kg: 80
  cg_m: [0.0, 0.0, 0.0]
  gyration_m: [0.5, 0.8, 0.8]

servos:
  flap: {time_constant_s: 0.05, limits_deg: [-15, 15]}

parts:
  wing:
    kind: foil
    stations: wing.stations.csv
    flaps:
      f: {servo: flap, hinge_x_over_c: 0.75}
"""
WING = """\
le_x_m,le_y_m,le_z_m,chord_m,twist_deg,section
0.0,-0.4,0.5,0.1,0,naca:0012
0.0,y_rudder_m,0.5,0.1,0,naca:0012
"""


def _small(folder: Path, text: str = SMALL) -> Path:
    top = folder / "small.yaml"
    top.write_text(text)
    (folder / "wing.stations.csv").write_text(WING)
    return top


def _twin(folder: Path) -> Path:
    """A copy of the twin craft in `folder`; its top file."""
    shutil.copytree(TWIN.parent, folder / "twin")
    return folder / "twin" / "twin.yaml"


def _line(text: str, start: str) -> int:
    """The line (from 1) of the first line of `text` that starts with `start` after its indent."""
    return next(k for k, line in enumerate(text.splitlines(), 1) if line.lstrip().startswith(start))


# Overlays


def test_a_load_with_texts_equals_the_load_of_the_same_text_on_disk(tmp_path):
    top = _twin(tmp_path)
    table = top.parent / "front_foil.stations.csv"
    before = hs.craft.load(top).vessel.id
    changed = top.read_text().replace("beam_m: 1.2", "beam_m: 1.4")
    changed_table = table.read_text().replace("0.05,0.5,0.45,0.10", "0.05,0.5,0.45,0.12")
    assert changed != top.read_text() and changed_table != table.read_text()
    craft = hs.craft.load(top, texts={top: changed, table: changed_table})
    assert craft.vessel.id != before  # the texts are used, not the disk
    assert hs.craft.load(top).vessel.id == before  # the disk did not change
    top.write_text(changed)
    table.write_text(changed_table)
    on_disk = hs.craft.load(top)
    assert craft.vessel.id == on_disk.vessel.id
    assert craft.text.span(("values", "beam_m")) == on_disk.text.span(("values", "beam_m"))
    assert craft.text.files == on_disk.text.files


def test_a_path_of_texts_is_compared_after_resolve_and_one_not_read_is_ignored(tmp_path):
    top = _twin(tmp_path)
    changed = top.read_text().replace("beam_m: 1.2", "beam_m: 1.4")
    roundabout = top.parent / ".." / "twin" / "twin.yaml"
    text = hs.craft.read(top, texts={roundabout: changed, tmp_path / "other.yaml": "a: [\n"})
    assert text.origin_of(("values", "beam_m")).result == 1.4
    assert text.errors == ()
    assert tmp_path / "other.yaml" not in text.files


def test_texts_for_an_included_file_and_for_a_piece(tmp_path):
    top = _twin(tmp_path)
    folder = top.parent
    top.write_text(top.read_text().replace("  format: 1\n", "  format: 1\n  includes: [base.yaml]\n", 1)
                   .replace("  x_aft_m: -0.9\n", ""))
    base, piece = folder / "base.yaml", folder / "aft.yaml"
    base_text = "header:\n  format: 1\nvalues:\n  x_aft_m: -1.0\n"  # base.yaml is not on the disk
    piece_text = piece.read_text().replace("hinge_x_over_c: 0.75", "hinge_x_over_c: 0.7")
    craft = hs.craft.load(top, texts={base: base_text, piece: piece_text})
    text = craft.text
    assert text.origin_of(("values", "x_aft_m")) == ValueOrigin("typed", (), -1.0)
    assert text.span(("values", "x_aft_m")) == Span(base, 4, 12, 16)
    assert text.pieces["aft"].data["parts"]["elevator"]["flaps"]["flap"]["hinge_x_over_c"] == 0.7
    assert craft.vessel.parts.elevator_port.flaps[0].hinge_x_over_c == 0.7
    assert craft.vessel.parts.rudder_stbd.sections[0].le_m[0] == pytest.approx(-1.0 - 0.02)
    tables = [folder / f"{name}.stations.csv" for name in ("front_foil", "rudder", "elevator")]
    assert text.files == (top, base, piece, *tables)
    with pytest.raises(InvalidCraft, match="base.yaml"):
        hs.craft.load(top)  # with no texts, the include is not there


# The text pass as a result


def test_a_text_with_faults_is_read(tmp_path):
    top = _small(tmp_path, SMALL + "colour: red\n")
    text = hs.craft.read(top)
    assert [e["kind"] for e in text.errors] == ["UnknownKey"]
    assert text.errors[0]["line"] == SMALL.count("\n") + 1
    assert text.description.data["values"]["beam_m"] == 0.80
    assert set(text.tables) == {(tmp_path / "wing.stations.csv").resolve()}
    with pytest.raises(InvalidCraft) as error:
        hs.craft.load(top)
    assert error.value.text.errors == text.errors
    assert error.value.data["errors"] == list(text.errors)


def test_a_text_that_is_not_yaml_is_read_and_a_top_file_that_cannot_be_read_raises(tmp_path):
    top = _small(tmp_path)
    text = hs.craft.read(top, texts={top: "header:\n  format: [1\n"})
    assert [e["kind"] for e in text.errors] == ["YamlSyntax"]
    assert text.description.data == {} and text.pieces == {} and text.files == (top,)
    with pytest.raises(InvalidCraft) as error:
        hs.craft.load(top, texts={top: "header:\n  format: [1\n"})
    assert error.value.text.errors == text.errors
    with pytest.raises(InvalidCraft) as missing:
        hs.craft.read(tmp_path / "missing.yaml")
    listed = missing.value.data["errors"]
    assert isinstance(listed, list) and [e["kind"] for e in listed] == ["FileNotReadable"]


def test_a_geometry_error_carries_the_text(tmp_path):
    top = _twin(tmp_path)
    table = top.parent / "elevator.stations.csv"
    lines = table.read_text().splitlines()
    reversed_rows = "\n".join([lines[0], *reversed(lines[1:])]) + "\n"  # upper side down
    with pytest.raises(InvalidGeometry) as error:
        hs.craft.load(top, texts={table: reversed_rows})
    text = error.value.text
    assert isinstance(text, Text) and text.errors == ()
    span = text.span(("parts", "elevator"), piece="aft")
    assert (str(span.file), span.line, span.column) == (error.value.data["file"],
                                                        error.value.data["line"],
                                                        error.value.data["column"])
    assert span.end_column == span.column + len("elevator")


# Spans


def test_a_span_covers_the_value(tmp_path):
    top = _small(tmp_path)
    text = hs.craft.read(top)
    assert _line(SMALL, "beam_m") == 7
    assert text.span(("values", "beam_m")) == Span(top, 7, 11, 15)
    assert text.span(("values", "y_rudder_m")) == Span(top, 8, 15, 32)
    assert text.span(("body", "cg_m", 1)) == Span(top, 12, 15, 18)


def test_the_span_of_each_kind_of_value(tmp_path):
    f = tmp_path / "f.yaml"
    f.write_text(
        "a: 'it''s'   # quoted\n"  # 1
        'b: "x # y"\n'  # 2
        "c: [1, 2,   # a list over two lines\n"  # 3
        "    3]\n"  # 4
        "d:\n"  # 5
        "  e: 5\n"  # 6
        "f: |\n"  # 7
        "  text\n"  # 8
        "g:   # no value\n"  # 9
        "h: {i: 1}\n"  # 10
        "j:\n"  # 11
        "  - k: 1\n"  # 12
        "    m: 2\n")  # 13
    _, _, spans = Reader().yaml(f)
    assert spans[("a",)] == Span(f, 1, 4, 11)  # the quotes are in, the comment is out
    assert spans[("b",)] == Span(f, 2, 4, 11)
    assert spans[("c",)] == Span(f, 3, 4, 10)  # over two lines: the first line, no comment
    assert spans[("c", 2)] == Span(f, 4, 5, 6)
    assert spans[("d",)] == Span(f, 5, 1, 2)  # a map under its key: the key
    assert spans[("d", "e")] == Span(f, 6, 6, 7)
    assert spans[("f",)] == Span(f, 7, 4, 5)  # a block text: its first line
    assert spans[("g",)] == Span(f, 9, 1, 2)  # no value: the key
    assert spans[("h",)] == Span(f, 10, 4, 10)
    assert spans[("h", "i")] == Span(f, 10, 8, 9)
    assert spans[("j", 0)] == Span(f, 12, 5, 9)  # a map in a list: its first line


def test_a_cell_span_and_a_table_in_the_text():
    text = hs.craft.read(TWIN)
    folder = TWIN.parent
    rudder = folder / "rudder.stations.csv"
    assert set(text.tables) == {folder / f"{n}.stations.csv"
                                for n in ("front_foil", "rudder", "elevator")}
    assert text.tables[rudder].rows[1]["le_z_m"] == "0.45"
    assert text.cell(rudder, 2, "le_z_m") == Span(rudder, 3, 11, 15)
    assert text.cell(rudder, 2, "section") == Span(rudder, 3, 23, 32)
    assert text.span(("parts", "rudder", "stations", 2, "le_z_m"), piece="aft") == Span(
        rudder, 3, 11, 15)
    with pytest.raises(KeyError):
        text.cell(rudder, 3, "le_z_m")


# The origin of each number


def test_the_origin_of_a_number(tmp_path):
    top = _small(tmp_path)
    text = hs.craft.read(top)
    assert text.origin_of(("values", "beam_m")) == ValueOrigin("typed", (), 0.80)
    o = text.origin_of(("values", "y_rudder_m"))  # beam_m / 2 - 0.09
    assert (o.kind, o.names, o.result) == ("formula", ("beam_m",), pytest.approx(0.31))
    wing = tmp_path / "wing.stations.csv"
    cell = ("parts", "wing", "stations", 2, "le_y_m")
    assert text.origin_of(cell).kind == "formula"
    assert text.origin_of(cell).result == pytest.approx(0.31)
    assert text.origin_of(("parts", "wing", "stations", 1, "le_y_m")) == ValueOrigin(
        "typed", (), -0.4)
    assert text.origin_of(("parts", "wing", "stations", 1, "section")) == ValueOrigin("typed")
    assert text.span(cell) == text.cell(wing, 2, "le_y_m")
    with pytest.raises(KeyError):
        text.origin_of(("values", "no_such_value"))


def test_the_origin_of_a_formula_that_reads_a_point():
    text = hs.craft.read(TWIN)
    o = text.origin_of(("parts", "elevator", "stations", 1, "le_z_m"), piece="aft")
    assert o == ValueOrigin("formula", ("rudder.last.le.z",), None)
    assert text.origin_of(("use", "aft", "at_m", 1)) == ValueOrigin("formula", ("beam_m",), 0.6)


def test_a_default_has_the_span_of_its_nearest_parent(tmp_path):
    top = _small(tmp_path)
    text = hs.craft.read(top)
    flap = ("parts", "wing", "flaps", "f")
    assert text.origin_of((*flap, "eta", 1)) == ValueOrigin("default", (), 1.0)
    assert text.span((*flap, "eta", 1)) == text.span(flap) == Span(
        top, _line(SMALL, "f:"), 10, 45)
    assert text.origin_of(("parts", "wing", "frame")) == ValueOrigin("default")
    with pytest.raises(KeyError):
        text.origin_of(("parts", "wing", "wake_fraction"))  # not a key of a foil
    with pytest.raises(KeyError):
        text.span(("parts", "wing", "wake_fraction"))


def test_a_number_from_a_source_and_a_default_of_a_gomboc_part():
    text = hs.craft.read(ELEVATOR)
    assert text.errors == ()
    part = ("parts", "elevator_stbd")
    table = ELEVATOR.parent / "elevator.stations.csv"
    assert text.origin_of((*part, "stations", 1, "chord_m")) == ValueOrigin("source")
    assert text.origin_of((*part, "stations", 1, "twist_deg")) == ValueOrigin("source")
    assert text.origin_of((*part, "stations", 1, "at_y_m")).result == pytest.approx(0.237341)
    row = table.read_text().splitlines()[1]
    assert text.span((*part, "stations", 1, "chord_m")) == Span(table, 2, 1, len(row) + 1)
    assert text.origin_of((*part, "from", "incidence_deg")) == ValueOrigin("default", (), 0.0)
    line = _line(ELEVATOR.read_text(), "from:")
    assert text.span((*part, "from", "incidence_deg")) == Span(ELEVATOR, line, 11, 24)


def _keys(fields: Fields) -> list[Key]:
    found: list[Key] = []
    for key in fields.keys.values():
        found.append(key)
        for inner in (key.fields, key.item.fields if key.item else None):
            if inner is not None:
                found += _keys(inner)
    return found


def test_each_default_of_the_key_table_is_in_its_doc_text():
    keys = _keys(KEYS)
    with_default = [k for k in keys if k.default is not None]
    assert len(with_default) == 10
    assert all("default" in k.doc for k in with_default)
    told = [k for k in keys if "The default is" in k.doc and k is not KEYS.keys["name"]]
    assert all(k.default is not None for k in told)


# The names of the built craft


def test_the_names_of_a_mirrored_piece():
    craft = hs.craft.load(TWIN)
    made = craft.names["rudder_port"]
    assert (made.kind, made.key, made.piece, made.copy) == ("part", ("parts", "rudder"), "aft", "port")
    assert made.file.name == "aft.yaml"
    top = craft.names["front_foil"]
    assert (top.kind, top.key, top.file, top.piece, top.copy) == (
        "part", ("parts", "front_foil"), TWIN, None, None)
    assert craft.names["rake_stbd"] == hs.craft.Made("servo", ("servos", "rake"),
                                                     TWIN.parent / "aft.yaml", "aft", "stbd")
    assert craft.frames["rake_stbd"].kind == "frame"
    assert set(craft.names) == set(craft.vessel.parts._fields) - {"body"}
    assert set(craft.frames) == {f"{n}_{s}" for n in ("rake", "yaw") for s in ("stbd", "port")}
