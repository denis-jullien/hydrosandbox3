# tests/craft/test_text.py
"""The text pass as a result (`hs.craft.read`), the overlays (`texts`), the spans, the origin of
each number and the names of the built craft (design 7.6 of the studio workbench)."""

import shutil
from pathlib import Path

import pytest

import hydrosandbox as hs
from hydrosandbox.craft.files import Reader
from hydrosandbox.craft.keys import KEYS, Fields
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
    assert text.span(("values", "x_aft_m")) == Span(base, 4, 12, 4, 16)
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
    assert text.span(("values", "beam_m")) == Span(top, 7, 11, 7, 15)
    assert text.span(("values", "y_rudder_m")) == Span(top, 8, 15, 8, 32)
    assert text.span(("body", "cg_m", 1)) == Span(top, 12, 15, 12, 18)


KINDS = (
    "a: 'it''s'   # quoted\n"  # 1
    'b: "x # y"\n'  # 2
    "c: [1, 2,   # a list over two lines\n"  # 3
    "    3]   # end\n"  # 4
    "d:\n"  # 5
    "  e: 5\n"  # 6
    "f: |\n"  # 7
    "  text\n"  # 8
    "  more\n"  # 9
    "\n"  # 10
    "g:   # no value\n"  # 11
    "h: {i: 1}\n"  # 12
    "j:\n"  # 13
    "  - k: 1\n"  # 14
    "    m: 2   # c\n"  # 15
    "w: beam_m / 2\n"  # 16
    "  - 0.09   # a formula wrapped over two lines\n"  # 17
    "q: \"a\n"  # 18
    "  b\"\n")  # 19
"""A YAML text with each kind of value, and its line numbers."""


def _kinds(f: Path) -> None:
    spans = Reader().yaml(f)[2]
    assert spans[("a",)] == Span(f, 1, 4, 1, 11)  # the quotes are in, the comment is out
    assert spans[("b",)] == Span(f, 2, 4, 2, 11)
    assert spans[("c",)] == Span(f, 3, 4, 4, 7)  # the whole list, over two lines
    assert spans[("c", 0)] == Span(f, 3, 5, 3, 6)
    assert spans[("c", 1)] == Span(f, 3, 8, 3, 9)
    assert spans[("c", 2)] == Span(f, 4, 5, 4, 6)
    assert spans[("d",)] == Span(f, 5, 1, 5, 2)  # a map under its key: the key
    assert spans[("d", "e")] == Span(f, 6, 6, 6, 7)
    assert spans[("f",)] == Span(f, 7, 4, 9, 7)  # a block text: to its last line with text
    assert spans[("g",)] == Span(f, 11, 1, 11, 2)  # no value: the key
    assert spans[("h",)] == Span(f, 12, 4, 12, 10)
    assert spans[("h", "i")] == Span(f, 12, 8, 12, 9)
    assert spans[("j", 0)] == Span(f, 14, 5, 15, 9)  # a map after a `-`: to its last value
    assert spans[("w",)] == Span(f, 16, 4, 17, 9)  # a wrapped formula: both lines
    assert spans[("q",)] == Span(f, 18, 4, 19, 5)


def test_the_span_of_each_kind_of_value(tmp_path):
    f = tmp_path / "f.yaml"
    f.write_text(KINDS)
    _kinds(f)


def test_the_spans_with_crlf_line_ends_and_with_a_bom_are_the_same(tmp_path):
    f = tmp_path / "f.yaml"
    f.write_bytes(KINDS.replace("\n", "\r\n").encode())
    _kinds(f)
    f.write_bytes(b"\xef\xbb\xbf" + KINDS.encode())
    _kinds(f)
    _, _, spans = Reader({f: "\ufeff" + KINDS}).yaml(f)  # an overlay with a BOM
    assert spans[("w",)] == Span(f, 16, 4, 17, 9)


def test_a_column_counts_characters_not_bytes_nor_utf16_units(tmp_path):
    f = tmp_path / "f.yaml"
    line = 'h: {"\U0001f600\u00e9": 1, b: 2}'  # an emoji (two UTF-16 units) and an e acute
    f.write_text(line + "\n", encoding="utf-8")
    spans = Reader().yaml(f)[2]
    column = line.index(": 2") + 3  # Python counts code points
    before = line[:column - 1]
    assert (column, len(before.encode("utf-16-le")) // 2 + 1, len(before.encode()) + 1) == (
        17, 18, 21)  # characters, UTF-16 units, bytes
    assert spans[("h", "b")] == Span(f, 1, column, 1, column + 1)


def test_a_cell_span_and_a_table_in_the_text():
    text = hs.craft.read(TWIN)
    folder = TWIN.parent
    rudder = folder / "rudder.stations.csv"
    assert set(text.tables) == {folder / f"{n}.stations.csv"
                                for n in ("front_foil", "rudder", "elevator")}
    assert text.tables[rudder].rows[1]["le_z_m"] == "0.45"
    assert text.cell(rudder, 2, "le_z_m") == Span(rudder, 3, 11, 3, 15)
    assert text.cell(rudder, 2, "section") == Span(rudder, 3, 23, 3, 32)
    assert text.span(("parts", "rudder", "stations", 2, "le_z_m"), piece="aft") == Span(
        rudder, 3, 11, 3, 15)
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
    line = _line(SMALL, "f:")
    assert text.span((*flap, "eta", 1)) == text.span(flap) == Span(top, line, 10, line, 45)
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
    assert text.span((*part, "stations", 1, "chord_m")) == Span(table, 2, 1, 2, len(row) + 1)
    assert text.origin_of((*part, "from", "incidence_deg")) == ValueOrigin("default", (), 0.0)
    line = _line(ELEVATOR.read_text(), "from:")
    assert text.span((*part, "from", "incidence_deg")) == Span(ELEVATOR, line, 11, line, 24)


def test_an_empty_gomboc_cell_takes_the_source_and_has_an_empty_span():
    table = ELEVATOR.parent / "elevator.stations.csv"
    rows = table.read_text().splitlines()
    given = "\n".join([rows[0] + ",chord_m", rows[1] + ",", rows[2] + ",0.05",
                       *(row + "," for row in rows[3:])]) + "\n"
    text = hs.craft.read(ELEVATOR, texts={table: given})
    assert text.errors == ()
    cell = ("parts", "elevator_stbd", "stations", 1, "chord_m")
    assert text.origin_of(cell) == ValueOrigin("source")
    column = len(rows[1]) + 2  # after the comma
    assert text.span(cell) == text.cell(table, 1, "chord_m") == Span(table, 2, column, 2, column)
    assert text.origin_of((*cell[:3], 2, "chord_m")) == ValueOrigin("typed", (), 0.05)


def _with_defaults(text: str, piece: bool) -> tuple[str, int]:
    """`text` with each default of the key table written out where it applies, and the number
    of keys written."""
    import io

    from ruamel.yaml import YAML

    yaml = YAML()
    data = yaml.load(text)
    added = 0

    def applies(name: str, node: dict) -> bool:
        if name == "mirror_command":
            return piece  # the top file has no reflected copy
        if name == "at_m":  # of a source: a .foil file only
            return str(node.get("file", "")).endswith(".foil")
        if name == "incidence":
            return "solid" not in node
        if name == "wake_fraction":
            return "curve" in node
        return True

    def fill(node: dict, fields: Fields) -> None:
        nonlocal added
        kind = str(node.get("kind"))
        names = fields.by_kind[kind] if kind in fields.by_kind else tuple(fields.keys)
        for name in names:
            key = fields.keys[name]
            written = [f"{name}_{u}" for u in ("deg", "rad")] if key.angle else [name]
            given = [k for k in written if k in node]
            if not given and key.default is not None and applies(name, node):
                default = key.default
                node[written[-1]] = list(default) if isinstance(default, tuple) else default
                added += 1
            for each in given:
                child = node[each]
                if not isinstance(child, dict):
                    continue
                if key.kind == "named" and key.item is not None and key.item.fields is not None:
                    for item in child.values():
                        if isinstance(item, dict):
                            fill(item, key.item.fields)
                elif key.kind == "map" and key.fields is not None:
                    fill(child, key.fields)

    fill(data, KEYS)
    out = io.StringIO()
    yaml.dump(data, out)
    return out.getvalue(), added


@pytest.mark.parametrize("top", [TWIN, DATA.parents[2] / "vessels" / "minipoc" / "minipoc.yaml"],
                         ids=["twin", "minipoc"])
def test_each_default_written_out_gives_the_same_vessel(top):
    text = hs.craft.read(top)
    pieces = {f for d in text.pieces.values() for f in d.files}
    texts: dict[Path, str] = {}
    added = 0
    for file in (f for f in text.files if f.suffix == ".yaml"):
        texts[file], count = _with_defaults(file.read_text(), file in pieces)
        added += count
    assert added >= 4
    craft = hs.craft.load(top, texts=texts)
    assert craft.text.errors == ()
    assert craft.vessel.id == hs.craft.load(top).vessel.id


def _patched(fields: Fields, path: tuple[str, ...], default: object) -> Fields:
    """`fields` with the default of the key at `path` (key names, items skipped) replaced."""
    import dataclasses

    key = fields.keys[path[0]]
    if len(path) == 1:
        new = dataclasses.replace(key, default=default)
    elif key.kind == "named":
        assert key.item is not None and key.item.fields is not None
        new = dataclasses.replace(key, item=dataclasses.replace(
            key.item, fields=_patched(key.item.fields, path[1:], default)))
    else:
        assert key.fields is not None
        new = dataclasses.replace(key, fields=_patched(key.fields, path[1:], default))
    return dataclasses.replace(fields, keys={**fields.keys, path[0]: new})


def test_the_build_reads_the_defaults_of_the_key_table(tmp_path, monkeypatch):
    from hydrosandbox.craft import keys

    top = _small(tmp_path)
    flap = hs.craft.load(top).vessel.parts.wing.flaps[0]
    assert (flap.eta_from, flap.eta_to) == (0.0, 1.0)
    monkeypatch.setattr(keys, "KEYS", _patched(KEYS, ("parts", "flaps", "eta"), (0.0, 0.5)))
    flap = hs.craft.load(top).vessel.parts.wing.flaps[0]
    assert (flap.eta_from, flap.eta_to) == (0.0, 0.5)
    assert hs.craft.read(top).origin_of(("parts", "wing", "flaps", "f", "eta", 1)).result == 0.5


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
    assert craft.frame_names["rake_stbd"].kind == "frame"
    assert set(craft.names) == set(craft.vessel.parts._fields) - {"body"}
    assert set(craft.frame_names) == {f"{n}_{s}" for n in ("rake", "yaw") for s in ("stbd", "port")}


def test_an_error_of_load_can_be_pickled_with_no_text(tmp_path):
    import pickle

    top = _twin(tmp_path)
    table = top.parent / "elevator.stations.csv"
    lines = table.read_text().splitlines()
    faults = [{top: top.read_text() + "colour: red\n"},
              {table: "\n".join([lines[0], *reversed(lines[1:])]) + "\n"}]
    for texts in faults:
        with pytest.raises(hs.HsError) as error:
            hs.craft.load(top, texts=texts)
        assert error.value.text is not None
        again = pickle.loads(pickle.dumps(error.value))
        assert type(again) is type(error.value) and again.text is None
        assert again.document() == error.value.document()
