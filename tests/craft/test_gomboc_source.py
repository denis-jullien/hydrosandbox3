# tests/craft/test_gomboc_source.py
"""Stations from a Gomboc `.foil` file, the first table and the import report (design 10).

The checks compare with the Python way of the same craft (`vessels/minipoc/define.py`, the
reader and the cut of `hydrosandbox.importers.gomboc`) or with arithmetic typed in the test.
"""

import dataclasses
import hashlib
import json
import math
import os
from itertools import pairwise
from pathlib import Path

import numpy as np
import pytest

import hydrosandbox as hs
from hydrosandbox.craft.sources import first_rows, propose
from hydrosandbox.errors import InvalidCraft, InvalidDefinition, LooksLikeDegrees
from hydrosandbox.importers.gomboc import (
    GombocPiece,
    GombocSurface,
    leading_edge_body,
    read_foil,
    surface_deviation,
)
from hydrosandbox.mesh.position import source_position
from vessels.minipoc.define import minipoc

ROOT = Path(__file__).resolve().parents[2]
DATA = Path(__file__).resolve().parent / "data"
ELEVATOR = DATA / "minipoc_elevator" / "elevator.yaml"
ASSETS = ROOT / "vessels" / "minipoc" / "assets"
AFT = ASSETS / "aft_251017_v5_5cm.foil"
FRONT = ASSETS / "front_251017_v4.foil"
CURVES = ASSETS / "minipoc_propeller_cfd_curves.csv"
PROJECT = ROOT / "vessels" / "minipoc" / "project"

HEAD = "header:\n  format: 1\n"
BODY = "body:\n  mass_kg: 70\n  cg_m: [0.0, 0.0, 0.0]\n  gyration_m: [0.5, 0.7, 0.7]\n"
X = np.array([1.0, 0.0, 0.0])


@pytest.fixture(scope="module")
def theirs():
    """The MiniPOC of `vessels/minipoc/define.py`."""
    return minipoc()


def _craft(folder: Path, text: str, **tables: str) -> Path:
    """Write a top file `craft.yaml` and its tables (`name="..."` gives `name.stations.csv`)."""
    for name, table in tables.items():
        (folder / f"{name}.stations.csv").write_text(table)
    top = folder / "craft.yaml"
    top.write_text(text)
    return top


def _source(name: str = "aft", file: Path = AFT, origin: str | None = None) -> str:
    axes = f", at_m: {origin}" if origin is not None else ""
    return f"sources:\n  {name}: {{file: {file}{axes}}}\n"


def _part(name: str = "wing", kind: str = "foil", source: str = "aft", extra: str = "") -> str:
    return (f"parts:\n  {name}:\n    kind: {kind}\n    from: {{source: {source}}}\n"
            f"    stations: {name}.stations.csv\n{extra}")


def _errors(error: pytest.ExceptionInfo[InvalidCraft]) -> list[dict[str, object]]:
    errors = error.value.data["errors"]
    assert isinstance(errors, list)
    return errors


def _edges(part: hs.Foil | hs.Strut) -> np.ndarray:
    return np.array([s.le_m for s in part.sections])


ROWS_T = "element,t\nAftElevatorStbd,0.0\nAftElevatorStbd,0.3\nAftElevatorStbd,0.7\nAftElevatorStbd,1.0\n"


# The elevator of the MiniPOC


def test_the_elevator_of_the_files_is_the_elevator_of_define_py(theirs):
    ours = hs.craft.load(ELEVATOR).vessel.parts.elevator_stbd
    theirs_part = theirs.parts.elevator_stbd
    assert len(ours.sections) == len(theirs_part.sections) == 21
    for a, b in zip(ours.sections, theirs_part.sections, strict=True):
        assert np.allclose(a.le_m, b.le_m, rtol=0, atol=1e-12)
        assert a.chord_m == pytest.approx(b.chord_m, abs=1e-12)
        assert a.twist_rad == pytest.approx(b.twist_rad, abs=1e-12)
        assert a.airfoil.name == b.airfoil.name
        assert a.airfoil == b.airfoil


def test_the_deviation_of_the_elevator_is_that_of_define_py():
    # The same definitions as the MiniPOC script: the gate `source_position` means one thing.
    craft = hs.craft.load(ELEVATOR)
    report = craft.import_report
    assert report is not None
    part = craft.vessel.parts.elevator_stbd
    ours = report.of(part)
    stored = hs.Project.load(PROJECT).import_report
    assert stored is not None
    theirs = stored.of(hs.Project.load(PROJECT).vessel.parts.elevator_stbd)
    assert ours is not None and theirs is not None
    for field in ("on_surface_max_m", "coverage_max_m", "mean_m", "p95_m", "uncovered_max_m",
                  "points"):
        assert getattr(ours, field) == pytest.approx(getattr(theirs, field), rel=0, abs=1e-15)
    assert ours.part_id == hs.identity(hs.to_document(part))
    assert ours.part == "elevator_stbd"
    assert source_position(part, ours).passed


def test_the_import_report_of_the_elevator(theirs):
    craft = hs.craft.load(ELEVATOR)
    report = craft.import_report
    assert report is not None
    (source,) = report.sources
    assert source.path == os.path.relpath(AFT, ELEVATOR.parent)
    assert source.sha256 == hashlib.sha256(AFT.read_bytes()).hexdigest()
    (deviation,) = report.deviations
    assert deviation.declared_at == craft.vessel.parts.elevator_stbd.declared_at
    assert "AftElevatorPort" in deviation.reference and "AftElevatorStbd" in deviation.reference
    assert report.notes == ()


# Places on the path


def test_a_row_placed_by_t_and_by_at_y_m_gives_the_same_station(tmp_path):
    origin = "[-0.765359, 0.381541, 0.068699]"
    by_t = hs.craft.load(_craft(tmp_path, HEAD + BODY + _source(origin=origin) + _part(),
                                wing=ROWS_T)).vessel.parts.wing
    ys = [repr(s.le_m[1]) for s in by_t.sections]
    rows = "element,at_y_m\n" + "".join(f"AftElevatorStbd,{y}\n" for y in ys)
    by_y = hs.craft.load(_craft(tmp_path, HEAD + BODY + _source(origin=origin) + _part(),
                                wing=rows)).vessel.parts.wing
    assert np.allclose(_edges(by_t), _edges(by_y), rtol=0, atol=1e-12)
    assert [s.chord_m for s in by_y.sections] == pytest.approx(
        [s.chord_m for s in by_t.sections], abs=1e-12)
    # The value of the laws: the leading edge of the reader at each t, moved by the origin.
    element = read_foil(AFT).element("AftElevatorStbd")
    edge = leading_edge_body(element.station([0.0, 0.3, 0.7, 1.0]), (-0.765359, 0.381541, 0.068699))
    assert np.allclose(_edges(by_t), edge, rtol=0, atol=1e-15)


def _folded(tmp_path: Path) -> Path:
    """The aft file with an elevator whose path goes out, back in, and out again in y."""
    data = json.loads(AFT.read_text())
    (element,) = [e for e in data["Elements"] if e["Name"] == "AftElevatorStbd"]
    element["Rondure"]["B"] = [[0.0, -0.3454], [-0.2, -0.3454], [0.05, -0.3454], [-0.1442, -0.3454]]
    path = tmp_path / "folded.foil"
    path.write_text(json.dumps(data))
    return path


def test_a_value_at_two_places_of_the_path_is_an_error(tmp_path):
    folded = _folded(tmp_path)
    element = read_foil(folded).element("AftElevatorStbd")
    y = leading_edge_body(element.station(np.linspace(0.0, 1.0, 1001)), (0.0, 0.0, 0.0))[:, 1]
    assert np.any(np.diff(y) < 0.0) and np.any(np.diff(y) > 0.0)  # the path turns back
    value = 0.5 * (y[0] + y[-1])  # reached three times: out, back, out
    value = float(value)
    rows = f"element,at_y_m\nAftElevatorStbd,0.0\nAftElevatorStbd,{value!r}\n"
    top = _craft(tmp_path, HEAD + BODY + _source(file=folded) + _part(), wing=rows)
    with pytest.raises(InvalidDefinition, match="two places") as error:
        hs.craft.load(top)
    data = error.value.data
    assert data["element"] == "AftElevatorStbd" and data["value"] == value
    assert (data["file"], data["row"], data["column_name"]) == (
        str(tmp_path / "wing.stations.csv"), 2, "at_y_m")
    assert data["line"] == 3


def test_a_value_that_the_element_does_not_reach_is_an_error(tmp_path):
    rows = "element,at_y_m\nAftElevatorStbd,0.0\nAftElevatorStbd,0.5\n"
    top = _craft(tmp_path, HEAD + BODY + _source() + _part(), wing=rows)
    with pytest.raises(InvalidDefinition, match="not reached") as error:
        hs.craft.load(top)
    assert (error.value.data["row"], error.value.data["column_name"]) == (2, "at_y_m")
    assert error.value.data["element"] == "AftElevatorStbd"


def test_two_elements_in_one_part(tmp_path):
    # The front foil of the MiniPOC file: the inboard and the outboard element of starboard. The
    # station where they meet (inboard t = 1, outboard t = 0) is listed one time.
    rows = ("element,t\nWingIBStbd,0.0\nWingIBStbd,0.5\nWingIBStbd,1.0\nWingOBStbd,0.5\n"
            "WingOBStbd,1.0\n")
    origin = (0.01759, -0.3719999999999999, 0.08639)
    top = _craft(tmp_path, HEAD + BODY + _source("front", FRONT, str(list(origin)))
                 + _part(source="front"), wing=rows)
    craft = hs.craft.load(top)
    wing = craft.vessel.parts.wing
    foil = read_foil(FRONT)
    inboard, outboard = foil.element("WingIBStbd"), foil.element("WingOBStbd")
    surface = GombocSurface("front", (GombocPiece(inboard, origin), GombocPiece(outboard, origin)),
                            1, foil.sections_of["WingIBStbd"][2])
    expected = np.concatenate([surface.cut_at_t(0, [0.0, 0.5, 1.0]).le_m,
                               surface.cut_at_t(1, [0.5, 1.0]).le_m])
    assert np.allclose(_edges(wing), expected, rtol=0, atol=1e-15)
    # The joint: the end of the inboard element is the start of the outboard element.
    assert np.allclose(surface.cut_at_t(1, [0.0]).le_m[0], wing.sections[2].le_m, atol=1e-12)
    assert wing.sections[0].le_m[1] == 0.0
    assert {s.airfoil.name for s in wing.sections} == {"YAN_Minipoc_v6"}
    assert len({id(s.airfoil) for s in wing.sections}) == 1
    report = craft.import_report
    assert report is not None
    deviation = report.of(wing)
    assert deviation is not None
    assert deviation.on_surface_max_m < 1e-9  # a prism over each element: no gap
    assert "WingIBStbd" in deviation.reference and "WingOBStbd" in deviation.reference


def test_a_symmetric_gomboc_foil_is_the_foil_with_both_elements(tmp_path):
    # The rows y >= 0 of the elevator element and its reflection: one part port to starboard.
    origin = "[-0.765359, 0.0, 0.068699]"
    half = "element,t\nAftElevatorStbd,0.0\nAftElevatorStbd,0.5\nAftElevatorStbd,1.0\n"
    both = ("element,t\nAftElevatorPort,1.0\nAftElevatorPort,0.5\nAftElevatorPort,0.0\n"
            "AftElevatorStbd,0.5\nAftElevatorStbd,1.0\n")
    one = hs.craft.load(_craft(tmp_path, HEAD + BODY + _source(origin=origin)
                               + _part(extra="    symmetric: true\n"), wing=half))
    two = hs.craft.load(_craft(tmp_path, HEAD + BODY + _source(origin=origin) + _part(),
                               wing=both))
    a, b = one.vessel.parts.wing, two.vessel.parts.wing
    assert len(a.sections) == 5
    assert np.allclose(_edges(a), _edges(b), rtol=0, atol=1e-15)
    assert [s.chord_m for s in a.sections] == pytest.approx([s.chord_m for s in b.sections])
    assert one.import_report is not None and two.import_report is not None
    da, db = one.import_report.of(a), two.import_report.of(b)
    assert da is not None and db is not None
    assert da.on_surface_max_m == pytest.approx(db.on_surface_max_m, abs=1e-12)
    assert da.coverage_max_m == pytest.approx(db.coverage_max_m, abs=1e-12)


def test_the_source_origin_moves_the_part(tmp_path):
    at_zero = hs.craft.load(_craft(tmp_path, HEAD + BODY + _source() + _part(), wing=ROWS_T))
    moved = hs.craft.load(_craft(tmp_path, HEAD + BODY + _source(origin="[1, 2, 3]") + _part(),
                                 wing=ROWS_T))
    a, b = at_zero.vessel.parts.wing, moved.vessel.parts.wing
    assert np.allclose(_edges(b) - _edges(a), np.tile([1.0, 2.0, 3.0], (4, 1)), rtol=0, atol=1e-12)
    assert [s.chord_m for s in a.sections] == [s.chord_m for s in b.sections]


# Replaced cells


def _quarter(element, t: float, origin=(0.0, 0.0, 0.0)) -> np.ndarray:
    """The quarter-chord point of the laws at t, in body axes: (sweep, -y, -z) + origin."""
    station = element.station([t])
    y, z = station.quarter_chord_yz[0]
    return np.array([station.sweep_m[0], -y, -z]) + np.array(origin)


def test_a_replaced_chord_keeps_the_quarter_chord_point(tmp_path):
    rows = ("element,t,chord_m,twist_deg\nAftElevatorStbd,0.0,,\nAftElevatorStbd,0.3,0.08,\n"
            "AftElevatorStbd,0.7,,3\nAftElevatorStbd,1.0,0.03,-2\n")
    wing = hs.craft.load(_craft(tmp_path, HEAD + BODY + _source() + _part(), wing=rows)
                         ).vessel.parts.wing
    element = read_foil(AFT).element("AftElevatorStbd")
    # Row 2: the chord only. The chord line stays along -x: le = q + chord / 4 x.
    assert wing.sections[1].chord_m == 0.08 and wing.sections[1].twist_rad == 0.0
    assert np.allclose(wing.sections[1].le_m, _quarter(element, 0.3) + 0.02 * X, atol=1e-15)
    # Rows 3 and 4: a twist about the lateral direction +y, nose up: c = (-cos a, 0, sin a) and
    # le = q - chord / 4 c.
    for row, t, chord, degrees in ((2, 0.7, None, 3.0), (3, 1.0, 0.03, -2.0)):
        a = math.radians(degrees)
        section = wing.sections[row]
        if chord is None:
            chord = float(element.station([t]).chord_m[0])
        assert section.chord_m == pytest.approx(chord, abs=1e-15)
        assert section.twist_rad == pytest.approx(a, abs=1e-15)
        c = np.array([-math.cos(a), 0.0, math.sin(a)])
        assert np.allclose(section.le_m, _quarter(element, t) - 0.25 * chord * c, atol=1e-15)
    # Row 1 is not replaced: the leading edge of the laws.
    first = leading_edge_body(element.station([0.0]), (0.0, 0.0, 0.0))[0]
    assert np.allclose(wing.sections[0].le_m, first, atol=1e-15)


def test_a_replaced_station_is_listed_and_left_out_of_the_distance(tmp_path):
    names = [f"AftElevatorStbd,{t}" for t in (0.0, 0.25, 0.5, 0.75, 1.0)]
    plain = "element,t,chord_m\n" + "".join(f"{n},\n" for n in names)
    changed = plain.replace("AftElevatorStbd,0.5,", "AftElevatorStbd,0.5,0.09")
    a = hs.craft.load(_craft(tmp_path, HEAD + BODY + _source() + _part(), wing=plain))
    b = hs.craft.load(_craft(tmp_path, HEAD + BODY + _source() + _part(), wing=changed))
    assert a.import_report is not None and b.import_report is not None
    part_a, part_b = a.vessel.parts.wing, b.vessel.parts.wing
    da, db = a.import_report.of(part_a), b.import_report.of(part_b)
    assert da is not None and db is not None
    # The two segments at row 3 are left out: fewer points, and the distance stays small.
    assert db.points < da.points
    assert db.on_surface_max_m <= da.on_surface_max_m + 1e-12
    # Measured with them, the change of chord is an import error of several millimetres.
    source = read_foil(AFT)
    element = source.element("AftElevatorStbd")
    surface = GombocSurface("wing", (GombocPiece(element, (0.0, 0.0, 0.0)),), 1,
                            source.sections_of["AftElevatorStbd"][2])
    whole = surface_deviation(part_b, surface, part_id=db.part_id, reference="all segments")
    assert whole.on_surface_max_m > 3 * db.on_surface_max_m
    # The rule: the two segments next to row 3 are left out, the two others are measured.
    rule = surface_deviation(part_b, surface, part_id=db.part_id, reference="rule",
                             kept=[True, False, False, True])
    assert dataclasses.replace(rule, reference=db.reference) == db
    # The note: the part, the row, what was replaced, the distance of the leading edge, the
    # change of chord and twist.
    (note,) = b.import_report.notes
    moved = np.linalg.norm(np.array(part_b.sections[2].le_m) - np.array(part_a.sections[2].le_m))
    change = 0.09 - part_a.sections[2].chord_m
    assert "wing" in note and "row 3" in note and "chord_m" in note
    assert f"{moved * 1e3:.3f} mm" in note
    assert f"{change * 1e3:+.3f} mm" in note and "twist +0" in note
    assert a.import_report.notes == ()


def test_a_replaced_section_is_the_section_of_the_cell(tmp_path):
    rows = ("element,t,section\nAftElevatorStbd,0.0,\nAftElevatorStbd,0.5,naca:0012\n"
            "AftElevatorStbd,1.0,\n")
    craft = hs.craft.load(_craft(tmp_path, HEAD + BODY + _source() + _part(), wing=rows))
    wing = craft.vessel.parts.wing
    assert [s.airfoil.name for s in wing.sections] == [
        "minipoc_aft_elev_v3_root_top", hs.Airfoil.naca4("0012").name,
        "minipoc_aft_elev_v3_root_top"]
    assert wing.sections[1].airfoil == hs.Airfoil.naca4("0012")
    # Each segment has a replaced row: no distance is measured, and a note says it.
    report = craft.import_report
    assert report is not None and report.deviations == ()
    gone, note = report.notes
    assert gone.startswith("wing: each segment has a row with a replaced cell")
    assert "row 2" in note and "section replaced" in note and "minipoc_aft_elev" in note


# Errors


def test_the_errors_of_a_gomboc_table_come_in_one_pass(tmp_path):
    rows = ("element,t\nAftElevatorStbb,0.0\nAftElevatorStbd,1.5\nAftElevatorStbd,-0.1\n"
            "AftElevatorStbd,1.0\n")
    two = "element,t,at_y_m\nAftElevatorStbd,0.0,\nAftElevatorStbd,1.0,\n"
    top = _craft(tmp_path, HEAD + BODY + _source() + _part()
                 + _part("fin", "strut").removeprefix("parts:\n"), wing=rows, fin=two)
    with pytest.raises(InvalidCraft) as error:
        hs.craft.load(top)
    found = [(e["kind"], e.get("row"), e.get("column_name"), e.get("nearest"))
             for e in _errors(error)]
    assert ("UnknownName", 1, "element", "AftElevatorStbd") in found
    assert ("OutOfRange", 2, "t", None) in found
    assert ("OutOfRange", 3, "t", None) in found
    assert ("Conflict", None, "at_y_m", None) in found
    assert len(found) == 4


def test_a_source_file_that_does_not_exist(tmp_path):
    top = _craft(tmp_path, HEAD + BODY + _source(file=tmp_path / "nowhere.foil") + _part(),
                 wing=ROWS_T)
    with pytest.raises(InvalidCraft, match="does not exist") as error:
        hs.craft.load(top)
    (entry,) = _errors(error)
    assert (entry["kind"], entry["path"]) == ("SourceNotFound", ["sources", "aft", "file"])


def test_a_gomboc_part_needs_a_table(tmp_path):
    top = _craft(tmp_path, HEAD + BODY + _source()
                 + "parts:\n  wing:\n    kind: foil\n    from: {source: aft}\n")
    with pytest.raises(InvalidCraft, match="hs stations") as error:
        hs.craft.load(top)
    (entry,) = _errors(error)
    assert (entry["kind"], entry["path"]) == ("MissingKey", ["parts", "wing"])


# Pieces and the mirror


@pytest.mark.parametrize("rows", ["", "\n", "AftElevatorStbd,0.0\n"])
def test_a_gomboc_table_with_fewer_than_two_rows_is_an_error_at_the_part(tmp_path, rows):
    # A table with its header and no row (or one row) is the error of the core for a part with
    # too few sections, at the key of the part, as for a table of typed stations.
    top = _craft(tmp_path, HEAD + BODY + _source() + _part(), wing="element,t\n" + rows)
    count = 1 if rows.strip() else 0
    with pytest.raises(InvalidDefinition, match=f"{count} section\\(s\\), give 2 or more") as error:
        hs.craft.load(top)
    assert error.value.data["file"] == str(top)
    assert error.value.data["path"] == ["parts", "wing"]


def test_a_gomboc_part_in_a_mirrored_piece_is_the_pair_of_define_py(tmp_path, theirs):
    # The piece is in its own axes: origin at the leg (y = YRud), the source origin and the
    # stations in those axes. The top file places it with the mirror.
    table = (DATA / "minipoc_elevator" / "elevator.stations.csv").read_text().splitlines()
    rows = [table[0]] + [f"{name},{float(y) - 0.381541!r}" for name, y in
                         (line.split(",") for line in table[1:])]
    (tmp_path / "elevator.stations.csv").write_text("\n".join(rows) + "\n")
    (tmp_path / "aft.yaml").write_text(
        HEAD + f"sources:\n  aft: {{file: {AFT}, at_m: [-0.765359, 0.0, "
        "0.068699]}\nparts:\n  elevator:\n    kind: foil\n    from: {source: aft}\n"
        "    stations: elevator.stations.csv\n")
    top = tmp_path / "craft.yaml"
    top.write_text(HEAD + BODY + "use:\n  aft:\n    file: aft.yaml\n    at_m: [0.0, 0.381541, "
                   "0.0]\n    mirror: true\n")
    craft = hs.craft.load(top)
    parts = craft.vessel.parts
    for side in ("stbd", "port"):
        ours, other = getattr(parts, f"elevator_{side}"), getattr(theirs.parts, f"elevator_{side}")
        assert np.allclose(_edges(ours), _edges(other), rtol=0, atol=1e-12), side
        assert [s.chord_m for s in ours.sections] == pytest.approx(
            [s.chord_m for s in other.sections], abs=1e-12)
    report = craft.import_report
    assert report is not None
    stbd, port = report.of(parts.elevator_stbd), report.of(parts.elevator_port)
    assert stbd is not None and port is not None
    assert port.part_id == hs.identity(hs.to_document(parts.elevator_port)) != stbd.part_id
    assert dataclasses.replace(port, part="elevator_stbd", part_id=stbd.part_id) == stbd
    assert len(report.sources) == 1


# The first table


def test_propose_uniform_cosine_shape():
    element = read_foil(AFT).element("AftElevatorStbd")
    for spacing in ("uniform", "cosine", "shape"):
        t = propose(element, 9, spacing)
        assert len(t) == 9 and t[0] == 0.0 and t[-1] == 1.0
        assert all(b > a for a, b in pairwise(t))
    uniform, cosine = propose(element, 9, "uniform"), propose(element, 9, "cosine")
    assert uniform == pytest.approx(np.linspace(0.0, 1.0, 9).tolist(), abs=1e-15)
    assert cosine[1] - cosine[0] < uniform[1] - uniform[0]
    assert cosine[-1] - cosine[-2] < uniform[-1] - uniform[-2]
    assert cosine[4] - cosine[3] > uniform[4] - uniform[3]
    # Shape: the steps are smaller where the chord law bends more. The bend of the chord law,
    # by its second difference on a fine grid:
    t = np.linspace(0.0, 1.0, 2001)
    bend = np.abs(np.diff(element.chord.at(t), 2))
    shape = np.array(propose(element, 9, "shape"))
    steps = np.diff(shape)
    middle = 0.5 * (shape[:-1] + shape[1:])
    at = np.interp(middle, t[1:-1], bend)
    assert steps[np.argmax(at)] < steps[np.argmin(at)]
    with pytest.raises(InvalidDefinition, match="count"):
        propose(element, 1, "uniform")
    with pytest.raises(InvalidDefinition, match="spacing"):
        propose(element, 5, "random")  # pyright: ignore[reportArgumentType]


def test_first_rows_list_the_joint_of_two_elements_one_time():
    foil = read_foil(AFT)
    rows = first_rows(foil, ["AftElevatorPort", "AftElevatorStbd"], 3, "uniform")
    assert rows == [("AftElevatorPort", 1.0), ("AftElevatorPort", 0.5), ("AftElevatorPort", 0.0),
                    ("AftElevatorStbd", 0.5), ("AftElevatorStbd", 1.0)]
    assert first_rows(foil, ["AftStrut"], 2, "cosine") == [("AftStrut", 0.0), ("AftStrut", 1.0)]
    with pytest.raises(InvalidDefinition, match="AftElevatorStbd"):
        first_rows(foil, ["AftElevatorStbb"], 3, "uniform")


# The propeller curve


SHAFT = "shafts:\n  motor: {time_constant_s: 0.1, limits_revps: [0, 120]}\n"
PROP = ("  prop:\n    kind: propeller\n    shaft: motor\n    diameter_m: 0.1\n"
        "    position_m: [0, 0, 0.3]\n    curve: {curve}\n")
PROPELLER = SHAFT + "parts:\n" + PROP


def test_a_propeller_curve_from_a_csv(tmp_path, theirs):
    top = _craft(tmp_path, HEAD + BODY + PROPELLER.replace("{curve}", str(CURVES)))
    craft = hs.craft.load(top)
    record = craft.vessel.parts.prop.open_water
    assert record == theirs.parts.prop_stbd.open_water
    # The Python way: columns J, KT, 10KQ of the file, K_Q = 10KQ / 10.
    points = np.loadtxt(CURVES, delimiter=",", skiprows=1)
    expected, residuals = hs.OpenWater.fit(points[:, 0], points[:, 1], points[:, 2] / 10.0)
    assert record == expected
    report = craft.import_report
    assert report is not None and report.deviations == ()
    assert [s.path for s in report.sources] == [os.path.relpath(CURVES, tmp_path)]
    (note,) = report.notes
    assert "prop" in note and f"{residuals[0]:.3g}" in note and f"{residuals[1]:.3g}" in note


def test_a_propeller_curve_with_kq_and_a_wake_fraction(tmp_path):
    (tmp_path / "prop.csv").write_text("J,KT,KQ\n0.2,0.42,0.084\n0.4,0.35,0.07\n0.6,0.27,0.055\n"
                                       "0.8,0.18,0.04\n1.0,0.08,0.02\n")
    top = _craft(tmp_path, HEAD + BODY + PROPELLER.replace("{curve}", "prop.csv")
                 + "    wake_fraction: 0.1\n")
    record = hs.craft.load(top).vessel.parts.prop.open_water
    j = [0.2, 0.4, 0.6, 0.8, 1.0]
    expected, _ = hs.OpenWater.fit(j, [0.42, 0.35, 0.27, 0.18, 0.08],
                                   [0.084, 0.07, 0.055, 0.04, 0.02], wake_fraction=0.1)
    assert record == expected and record is not None and record.wake_fraction == 0.1


def test_a_curve_with_no_kq_column_is_refused(tmp_path):
    (tmp_path / "prop.csv").write_text("J,KT,EtaO\n0.2,0.42,0.1\n0.4,0.35,0.2\n")
    top = _craft(tmp_path, HEAD + BODY + PROPELLER.replace("{curve}", "prop.csv"))
    with pytest.raises(InvalidCraft, match="KQ") as error:
        hs.craft.load(top)
    (entry,) = _errors(error)
    assert (entry["kind"], entry["file"]) == ("MissingKey", str(tmp_path / "prop.csv"))


def test_the_report_has_the_sha_of_each_source(tmp_path):
    (tmp_path / "front.foil").write_bytes(FRONT.read_bytes())
    text = (HEAD + BODY + SHAFT
            + f"sources:\n  aft: {{file: {AFT}}}\n  front: {{file: front.foil}}\n"
            + _part() + _part("fin", source="front").removeprefix("parts:\n")
            + PROP.replace("{curve}", str(CURVES)))
    fin = "element,t\nWingIBStbd,0.0\nWingIBStbd,1.0\n"
    craft = hs.craft.load(_craft(tmp_path, text, wing=ROWS_T, fin=fin))
    report = craft.import_report
    assert report is not None
    assert {s.path: s.sha256 for s in report.sources} == {
        os.path.relpath(AFT, tmp_path): hashlib.sha256(AFT.read_bytes()).hexdigest(),
        "front.foil": hashlib.sha256(FRONT.read_bytes()).hexdigest(),
        os.path.relpath(CURVES, tmp_path): hashlib.sha256(CURVES.read_bytes()).hexdigest(),
    }
    assert [d.part for d in report.deviations] == ["wing", "fin"]


def test_a_strut_listed_from_the_foot_to_the_top(tmp_path):
    # The rows can go toward the smaller span coordinate: the lateral direction follows the
    # rows (as the core), so a positive twist turns the other way about the quarter chord, and
    # the distance to the source is the same.
    found = {}
    for word, ts in (("down", (0.0, 0.25, 0.5, 0.75, 1.0)), ("up", (1.0, 0.75, 0.5, 0.25, 0.0))):
        rows = "element,t,twist_deg\n" + "".join(
            f"AftStrut,{t},{'2' if t == 0.5 else ''}\n" for t in ts)
        top = _craft(tmp_path, HEAD + BODY + _source() + _part("fin", "strut"), fin=rows)
        craft = hs.craft.load(top)
        assert craft.import_report is not None
        found[word] = (craft.vessel.parts.fin, craft.import_report.deviations[0])
    (down, d_down), (up, d_up) = found["down"], found["up"]
    # The rows with no replaced cell are the same stations, in the other order.
    assert np.array_equal(_edges(up)[[0, 1, 3, 4]], _edges(down)[[4, 3, 1, 0]])
    middle_down, middle_up = np.array(down.sections[2].le_m), np.array(up.sections[2].le_m)
    element = read_foil(AFT).element("AftStrut")
    source = leading_edge_body(element.station([0.5]), (0.0, 0.0, 0.0))[0]
    # m = +z (down the strut): the trailing edge goes to -y and the leading edge to +y; m = -z:
    # the other way. The quarter chord stays.
    assert middle_down[1] - source[1] > 1e-4 and middle_up[1] - source[1] < -1e-4
    assert middle_down[1] - source[1] == pytest.approx(source[1] - middle_up[1], abs=1e-15)
    for field in ("on_surface_max_m", "coverage_max_m", "uncovered_max_m", "points"):
        assert getattr(d_up, field) == pytest.approx(getattr(d_down, field), abs=1e-12)


def test_the_section_of_a_station_is_the_section_of_the_law(tmp_path):
    # An elevator whose SectionID law goes from 1 (ElevatorTipSec) to 2 along its span.
    data = json.loads(AFT.read_text())
    (element,) = [e for e in data["Elements"] if e["Name"] == "AftElevatorStbd"]
    element["SectionID"]["B"] = [1.0, 1.0, 1.0, 1.5, 2.0, 2.0, 2.0, 2.0, 2.0]
    changing = tmp_path / "changing.foil"
    changing.write_text(json.dumps(data))
    law = read_foil(changing).element("AftElevatorStbd").section_id
    assert law.at([0.0])[0] == 1.0 and law.at([1.0])[0] == 2.0 and 1.0 < law.at([0.5])[0] < 2.0
    source = _source(file=changing)
    # Two sections along one part: refused, with the row.
    top = _craft(tmp_path, HEAD + BODY + source + _part(),
                 wing="element,t\nAftElevatorStbd,0.0\nAftElevatorStbd,1.0\n")
    with pytest.raises(hs.InvalidGeometry, match="two sections") as error:
        hs.craft.load(top)
    assert (error.value.data["row"], error.value.data["column_name"]) == (2, "element")
    # A station where the law is between two sections: refused, unless its row gives one.
    top = _craft(tmp_path, HEAD + BODY + source + _part(),
                 wing="element,t\nAftElevatorStbd,0.0\nAftElevatorStbd,0.5\n")
    with pytest.raises(hs.InvalidGeometry, match="between two sections") as error:
        hs.craft.load(top)
    assert (error.value.data["row"], error.value.data["column_name"]) == (2, "t")
    top = _craft(tmp_path, HEAD + BODY + source + _part(),
                 wing="element,t,section\nAftElevatorStbd,0.0,\nAftElevatorStbd,0.5,naca:0012\n")
    wing = hs.craft.load(top).vessel.parts.wing
    assert wing.sections[0].airfoil.name == "ElevatorTipSec"



FRONT_FOIL = DATA / "minipoc_front_foil" / "front_foil.yaml"


def test_the_front_foil_of_the_files_is_the_front_foil_of_define_py(theirs):
    # `incidence_deg: 2` turns each station about its quarter chord and the source surface
    # with it. The part of define.py has two flaps that the files of this test do not give:
    # the sections and the distance to the source are compared, not the flaps.
    craft = hs.craft.load(FRONT_FOIL)
    ours, other = craft.vessel.parts.front_foil, theirs.parts.front_foil
    assert len(ours.sections) == len(other.sections) == 5
    for a, b in zip(ours.sections, other.sections, strict=True):
        assert np.allclose(a.le_m, b.le_m, rtol=0, atol=1e-12)
        assert a.chord_m == pytest.approx(b.chord_m, abs=1e-12)
        assert a.twist_rad == pytest.approx(b.twist_rad, abs=1e-12)
        assert a.twist_rad == pytest.approx(math.radians(2.0), abs=1e-15)
        assert a.airfoil == b.airfoil
    report = craft.import_report
    assert report is not None and report.notes == ()  # the incidence is no replaced cell
    found = report.of(ours)
    project = hs.Project.load(PROJECT)
    assert project.import_report is not None
    stored = project.import_report.of(project.vessel.parts.front_foil)
    assert found is not None and stored is not None
    for field in ("on_surface_max_m", "coverage_max_m", "mean_m", "p95_m", "uncovered_max_m",
                  "points"):
        assert getattr(found, field) == pytest.approx(getattr(stored, field), rel=0, abs=1e-12)
    assert "turned 2 degrees nose up" in found.reference
    assert source_position(ours, found).passed


def test_an_incidence_turns_the_stations_about_the_quarter_chord(tmp_path):
    rows = "element,t\nAftElevatorStbd,0.0\nAftElevatorStbd,0.5\nAftElevatorStbd,1.0\n"
    flat = hs.craft.load(_craft(tmp_path, HEAD + BODY + _source() + _part(), wing=rows))
    turned = hs.craft.load(_craft(
        tmp_path, HEAD + BODY + _source() + _part().replace(
            "from: {source: aft}", "from: {source: aft, incidence_rad: 0.05}"), wing=rows))
    a, b = flat.vessel.parts.wing, turned.vessel.parts.wing
    c = np.array([-math.cos(0.05), 0.0, math.sin(0.05)])
    for s, u in zip(a.sections, b.sections, strict=True):
        quarter = np.array(s.le_m) + 0.25 * s.chord_m * np.array([-1.0, 0.0, 0.0])
        assert np.allclose(u.le_m, quarter - 0.25 * u.chord_m * c, atol=1e-15)
        assert u.twist_rad == 0.05 and u.chord_m == s.chord_m
    assert turned.import_report is not None and turned.import_report.deviations


def test_an_element_with_a_twist_law_is_refused_at_its_cell(tmp_path):
    data = json.loads(AFT.read_text())
    (element,) = [e for e in data["Elements"] if e["Name"] == "AftElevatorStbd"]
    element["Twist"]["B"] = [0.0, 0.01, 0.02, 0.03]
    twisted = tmp_path / "twisted.foil"
    twisted.write_text(json.dumps(data))
    rows = ("element,t\nAftElevatorPort,1.0\nAftElevatorPort,0.0\nAftElevatorStbd,0.5\n"
            "AftElevatorStbd,1.0\n")
    top = _craft(tmp_path, HEAD + BODY + _source(file=twisted) + _part(), wing=rows)
    with pytest.raises(InvalidCraft, match="twist law") as error:
        hs.craft.load(top)
    (entry,) = _errors(error)
    assert (entry["kind"], entry["file"], entry["line"], entry["row"], entry["column_name"]) == (
        "TwistLaw", str(tmp_path / "wing.stations.csv"), 2, 1, "element")
    assert "twist_deg" in str(entry["message"]) and "incidence_deg" in str(entry["message"])


def test_a_symmetric_gomboc_foil_from_the_tip_names_its_column(tmp_path):
    rows = "element,t\nAftElevatorStbd,1.0\nAftElevatorStbd,0.0\n"
    top = _craft(tmp_path, HEAD + BODY + _source() + _part(extra="    symmetric: true\n"),
                 wing=rows)
    with pytest.raises(hs.InvalidGeometry, match="outward") as error:
        hs.craft.load(top)
    assert "placed by the column `t`" in error.value.message
    assert "le_y_m" not in error.value.message
    assert (error.value.data["row"], error.value.data["column_name"]) == (2, "t")


def test_the_place_of_a_foil_source_can_be_a_point(tmp_path):
    # `at_m` of a .foil source is a position of the file: three numbers, formulas or a point.
    text = (HEAD + BODY + "sources:\n  aft: {file: " + str(AFT) + ", at_m: fin.last.le}\n"
            + "parts:\n  fin:\n    kind: strut\n    stations: fin.stations.csv\n"
            + _part().removeprefix("parts:\n"))
    fin = ("le_x_m,le_y_m,le_z_m,chord_m,twist_deg,section\n0.1,0.5,0.0,0.1,0,naca:0012\n"
           "0.1,0.5,0.3,0.1,0,naca:0012\n")
    moved = hs.craft.load(_craft(tmp_path, text, wing=ROWS_T, fin=fin)).vessel.parts.wing
    at_zero = hs.craft.load(_craft(tmp_path, HEAD + BODY + _source() + _part(), wing=ROWS_T)
                            ).vessel.parts.wing
    assert np.allclose(_edges(moved) - _edges(at_zero), np.tile([0.1, 0.5, 0.3], (4, 1)),
                       atol=1e-12)


# Fix wave of the final review


@pytest.mark.parametrize("table", [
    "elemnt,t\nAftElevatorStbd,0.0\nAftElevatorStbd,1.0\n",  # a typo in the header
    "element;t\nAftElevatorStbd;0.0\nAftElevatorStbd;1.0\n",  # `;` as the separator
    ("le_x_m,le_y_m,le_z_m,chord_m,twist_deg,section\n0,0,0,0.1,0,naca:0012\n"
     "0,0.3,0,0.1,0,naca:0012\n"),  # a table of typed stations on a part with `from`
], ids=["typo", "semicolons", "typed"])
def test_a_gomboc_table_with_no_element_column_is_an_error_of_the_table(tmp_path, table):
    top = _craft(tmp_path, HEAD + BODY + _source() + _part(), wing=table)
    with pytest.raises(InvalidCraft) as error:
        hs.craft.load(top)
    entries = _errors(error)
    assert {(e["file"], e["line"]) for e in entries} == {(str(tmp_path / "wing.stations.csv"), 1)}
    assert any(e["kind"] == "MissingKey" and e["column_name"] == "element" for e in entries) or (
        any(e.get("nearest") == "element" for e in entries))
    semicolon = [e for e in entries if "separator of a table is a comma" in str(e["message"])]
    assert len(semicolon) == (1 if ";" in table else 0)


@pytest.mark.parametrize(("given", "words"), [
    ("incidence_rad: 2", "incidence_rad=2 looks like degrees"),
    ("incidence_deg: 200", "incidence_deg=200 is too large for an incidence in degrees"),
])
def test_an_incidence_that_looks_wrong_is_placed_at_its_key(tmp_path, given, words):
    top = _craft(tmp_path, HEAD + BODY + _source() + _part().replace(
        "from: {source: aft}", f"from: {{source: aft, {given}}}"),
        wing="element,t\nAftElevatorStbd,0.0\nAftElevatorStbd,1.0\n")
    with pytest.raises(LooksLikeDegrees, match=words) as error:
        hs.craft.load(top)
    data, key = error.value.data, given.split(":")[0]
    assert (data["file"], data["line"], data["path"]) == (str(top), 12, ["parts", "wing", "from", key])
    assert "declared at" not in error.value.message
    assert ("radians" in error.value.message) == (key == "incidence_rad")


def test_the_record_of_a_curve_has_the_line_of_the_curve_key(tmp_path):
    top = _craft(tmp_path, HEAD + BODY + PROPELLER.replace("{curve}", str(CURVES)))
    record = hs.craft.load(top).vessel.parts.prop.open_water
    line = top.read_text().splitlines().index(f"    curve: {CURVES}") + 1
    assert record is not None and record.declared_at == f"{top}:{line}"
