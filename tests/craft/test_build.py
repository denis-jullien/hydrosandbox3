# tests/craft/test_build.py
import math
from pathlib import Path

import numpy as np
import pytest

import hydrosandbox as hs
from hydrosandbox.errors import (
    InvalidCraft,
    InvalidDefinition,
    InvalidGeometry,
    LooksLikeDegrees,
)

ROOT = Path(__file__).resolve().parents[2]
REFERENCE = ROOT / "vessels/reference/reference.yaml"

HEAD = "header:\n  format: 1\n"
BODY = "body:\n  mass_kg: 70\n  cg_m: [0.0, 0.0, 0.0]\n  gyration_m: [0.5, 0.7, 0.7]\n"
COLUMNS = "le_x_m,le_y_m,le_z_m,chord_m,twist_deg,section\n"
RUDDER = COLUMNS + "-0.85,0.0,0.0,0.08,0,naca:0012\n-0.85,0.0,0.45,0.08,0,naca:0012\n"
STRUT = "parts:\n  rudder:\n    kind: strut\n    stations: rudder.stations.csv\n"


def _craft(folder: Path, text: str, **tables: str) -> Path:
    """Write a top file `craft.yaml` and its tables (`name_stations="..."` gives the file
    `name.stations.csv`). Return the path of the top file."""
    for name, table in tables.items():
        (folder / name.replace("_stations", ".stations.csv")).write_text(table)
    top = folder / "craft.yaml"
    top.write_text(text)
    return top


def _errors(error: pytest.ExceptionInfo[InvalidCraft]) -> list[dict[str, object]]:
    errors = error.value.data["errors"]
    assert isinstance(errors, list)
    return errors


def _line(path: Path, text: str) -> int:
    """The line (from 1) of the first line of the file that is `text` after its indent."""
    lines = [line.split("#")[0].strip() for line in path.read_text().splitlines()]
    return lines.index(text) + 1


# The reference boat


def test_the_reference_boat_of_the_files_is_the_reference_boat():
    craft = hs.craft.load(REFERENCE)
    assert craft.vessel.id == hs.reference_boat().id
    assert hs.compare(craft.vessel, hs.reference_boat()) == []  # `compare` gives a list
    assert craft.vessel.fields() == hs.reference_boat().fields()
    assert craft.vessel.name == "reference"  # the stem of the top file (V8)
    assert craft.plan is None and craft.import_report is None
    assert craft.top == REFERENCE
    assert craft.description["parts"]["prop"]["shaft"] == "motor"
    assert craft.overrides == ()


def test_the_name_key_gives_the_name_of_the_vessel(tmp_path):
    top = _craft(tmp_path, HEAD + "name: my_boat\n" + BODY)
    assert hs.craft.load(top).vessel.name == "my_boat"


def test_each_object_has_the_line_of_its_key():
    craft = hs.craft.load(REFERENCE)
    parts = craft.vessel.parts

    def site(key: str) -> str:
        return f"{REFERENCE}:{_line(REFERENCE, key)}"

    assert parts.rudder.declared_at == site("rudder:")
    assert parts.rudder.declared_at.endswith(f"reference.yaml:{_line(REFERENCE, 'rudder:')}")
    assert parts.body.declared_at == site("body:")
    assert parts.rake.declared_at == site("rake: {time_constant_s: 0.05, limits_rad: [-0.26, 0.26]}")
    assert parts.motor.declared_at == site("motor: {time_constant_s: 0.1, limits_revps: [0, 100]}")
    assert parts.prop.declared_at == site("prop:")
    flap = parts.front_foil.flaps[1]
    assert flap.declared_at == site(
        "flap_stbd: {servo: flap_stbd, hinge_x_over_c: 0.75, eta: [0.5, 1.0]}")
    frames = craft.vessel.frames
    assert frames.declared_at(hs.Frame("aft_yaw")) == site("aft_yaw:")
    table = REFERENCE.parent / "rudder.stations.csv"
    assert [s.declared_at for s in parts.rudder.sections] == [f"{table}:2", f"{table}:3"]
    # A reflected station has the line of the row that it reflects.
    table = REFERENCE.parent / "front_foil.stations.csv"
    assert [s.declared_at for s in parts.front_foil.sections] == [
        f"{table}:3", f"{table}:2", f"{table}:3"]
    assert craft.origin(("parts", "rudder")).line == _line(REFERENCE, "rudder:")


def test_a_symmetric_foil_runs_from_port_to_starboard():
    craft = hs.craft.load(REFERENCE)
    foil = craft.vessel.parts.front_foil
    assert [s.le_m[1] for s in foil.sections] == [-0.40, 0.0, 0.40]
    assert [s.chord_m for s in foil.sections] == [0.10, 0.14, 0.10]
    assert [s.le_m[1] for s in craft.vessel.parts.elevator.sections] == [-0.22, 0.0, 0.22]
    # One airfoil object for each section text of the craft.
    assert len({id(s.airfoil) for s in foil.sections}) == 1


def test_a_symmetric_foil_with_a_first_row_off_the_centre_plane(tmp_path):
    table = COLUMNS + "0.0,0.1,0.45,0.14,0,naca:4412\n0.0,0.4,0.45,0.10,0,naca:4412\n"
    top = _craft(tmp_path, HEAD + BODY + "parts:\n  wing:\n    kind: foil\n    symmetric: true\n"
                 "    stations: wing.stations.csv\n", wing_stations=table)
    foil = hs.craft.load(top).vessel.parts.wing
    assert [s.le_m[1] for s in foil.sections] == [-0.4, -0.1, 0.1, 0.4]


@pytest.mark.parametrize(("rows", "word"), [
    ("0.0,-0.1,0.45,0.14,0,naca:4412\n0.0,0.4,0.45,0.10,0,naca:4412\n", "y >= 0"),
    ("0.0,0.4,0.45,0.14,0,naca:4412\n0.0,0.0,0.45,0.10,0,naca:4412\n", "outward"),
])
def test_a_symmetric_foil_refuses_rows_that_do_not_go_outward(tmp_path, rows, word):
    top = _craft(tmp_path, HEAD + BODY + "parts:\n  wing:\n    kind: foil\n    symmetric: true\n"
                 "    stations: wing.stations.csv\n", wing_stations=COLUMNS + rows)
    with pytest.raises(InvalidGeometry, match=word) as error:
        hs.craft.load(top)
    assert error.value.data["file"] == str(tmp_path / "wing.stations.csv")
    assert error.value.data["column_name"] == "le_y_m"
    assert error.value.message.startswith(f"{tmp_path / 'wing.stations.csv'}:")


# The upper side


FOIL = "parts:\n  wing:\n    kind: foil\n    stations: wing.stations.csv\n"
STARBOARD_TO_PORT = COLUMNS + "0.0,0.4,0.45,0.1,0,naca:4412\n0.0,-0.4,0.45,0.1,0,naca:4412\n"


def test_rows_in_the_wrong_order_are_refused_with_the_advice_to_reverse_them(tmp_path):
    top = _craft(tmp_path, HEAD + BODY + FOIL, wing_stations=STARBOARD_TO_PORT)
    with pytest.raises(InvalidGeometry, match="reverse the order of the rows") as error:
        hs.craft.load(top)
    data = error.value.data
    assert data["kind"] == "UpperSide"
    assert data["file"] == str(top) and data["line"] == _line(top, "wing:")
    assert data["upper"] == "up" and data["rows_give"] == "down"
    assert error.value.message.startswith(f"{top}:{_line(top, 'wing:')}: ")
    # With `upper: down` the same rows are a foil with its upper side down.
    top.write_text(top.read_text() + "    upper: down\n")
    assert [s.le_m[1] for s in hs.craft.load(top).vessel.parts.wing.sections] == [0.4, -0.4]


def test_a_strut_has_no_default_upper_side(tmp_path):
    bottom_up = COLUMNS + "-0.85,0.0,0.45,0.08,0,naca:0012\n-0.85,0.0,0.0,0.08,0,naca:0012\n"
    top = _craft(tmp_path, HEAD + BODY + STRUT, rudder_stations=bottom_up)
    assert len(hs.craft.load(top).vessel.parts.rudder.sections) == 2
    # Top to foot, the upper side is starboard; foot to top, it is port.
    top.write_text(top.read_text() + "    upper: starboard\n")
    with pytest.raises(InvalidGeometry, match="reverse") as error:
        hs.craft.load(top)
    assert error.value.data["rows_give"] == "port"
    (tmp_path / "rudder.stations.csv").write_text(RUDDER)
    assert hs.craft.load(top).vessel.parts.rudder.sections[0].le_m == (-0.85, 0.0, 0.0)


# Values, cells and the body


def test_gyration_gives_the_inertia(tmp_path):
    top = _craft(tmp_path, HEAD + "values:\n  mass_kg: 30000\nbody:\n  mass_kg: mass_kg\n"
                 "  cg_m: [0.0, 0.0, 0.0]\n  gyration_m: [2.738, 2.925, 2.865]\n")
    body = hs.craft.load(top).vessel.parts.body
    assert body.mass_kg == 30000.0
    k = (2.738, 2.925, 2.865)
    assert body.inertia_cg_kgm2 == (
        (30000 * k[0] ** 2, 0.0, 0.0), (0.0, 30000 * k[1] ** 2, 0.0), (0.0, 0.0, 30000 * k[2] ** 2))


def test_twist_deg_and_twist_rad_columns(tmp_path):
    rows = "0.0,0.0,0.0,0.1,{a},naca:0012\n0.0,0.0,0.4,0.1,{b},naca:0012\n"
    top = _craft(tmp_path, HEAD + BODY + STRUT,
                 rudder_stations=COLUMNS + rows.format(a=2, b="-1.5"))
    sections = hs.craft.load(top).vessel.parts.rudder.sections
    assert [s.twist_rad for s in sections] == [math.radians(2), math.radians(-1.5)]
    (tmp_path / "rudder.stations.csv").write_text(
        COLUMNS.replace("twist_deg", "twist_rad") + rows.format(a=0.03, b="-0.01"))
    sections = hs.craft.load(top).vessel.parts.rudder.sections
    assert [s.twist_rad for s in sections] == [0.03, -0.01]
    (tmp_path / "rudder.stations.csv").write_text(
        "le_x_m,le_y_m,le_z_m,chord_m,section\n0,0,0,0.1,naca:0012\n0,0,0.4,0.1,naca:0012\n")
    assert [s.twist_rad for s in hs.craft.load(top).vessel.parts.rudder.sections] == [0.0, 0.0]


def test_a_formula_in_a_table_cell(tmp_path):
    rows = ("0.0,0.0,0.0,0.1,0,naca:0012\n"
            '0.0,beam_m / 2 - 0.237,0.4,"min(0.1, beam_m)",0,naca:0012\n')
    top = _craft(tmp_path, HEAD + "values:\n  beam_m: 6.057625\n" + BODY + STRUT,
                 rudder_stations=COLUMNS + rows)
    section = hs.craft.load(top).vessel.parts.rudder.sections[1]
    assert section.le_m == (0.0, 6.057625 / 2 - 0.237, 0.4)
    assert section.chord_m == 0.1


def test_a_decimal_comma_names_the_row_and_the_column(tmp_path):
    rows = '0.0,0.0,0.0,0.1,0,naca:0012\n0.0,0.0,0.4,"0,1",0,naca:0012\n'
    top = _craft(tmp_path, HEAD + BODY + STRUT, rudder_stations=COLUMNS + rows)
    with pytest.raises(InvalidCraft, match="decimal point") as error:
        hs.craft.load(top)
    (entry,) = _errors(error)
    assert entry["file"] == str(tmp_path / "rudder.stations.csv")
    assert (entry["line"], entry["column"]) == (3, 13)
    assert (entry["row"], entry["column_name"]) == (2, "chord_m")
    assert "0.1" in str(entry["message"])


def test_a_section_from_a_dat_file_is_relative_to_the_table(tmp_path):
    (tmp_path / "tables").mkdir()
    naca = hs.Airfoil.naca4("0012")
    loop = [*reversed(naca.upper), *naca.lower[1:]]
    (tmp_path / "tables" / "mine.dat").write_text(
        "mine\n" + "".join(f"{x!r} {y!r}\n" for x, y in loop))
    rows = "0.0,0.0,0.0,0.1,0,mine.dat\n0.0,0.0,0.4,0.1,0,mine.dat\n"
    top = _craft(tmp_path, HEAD + BODY + STRUT.replace("rudder.stations", "tables/rudder.stations"))
    (tmp_path / "tables" / "rudder.stations.csv").write_text(COLUMNS + rows)
    sections = hs.craft.load(top).vessel.parts.rudder.sections
    assert sections[0].airfoil == hs.Airfoil.from_dat(tmp_path / "tables" / "mine.dat")
    assert sections[0].airfoil is sections[1].airfoil


# Points and positions


def test_a_point_places_a_frame(tmp_path):
    top = _craft(tmp_path, HEAD + BODY + "servos:\n  rake: {time_constant_s: 0.05, "
                 "limits_deg: [-4, 6]}\nframes:\n  aft:\n    at_m: rudder.first.le\n"
                 "    joint: {axis: [0, 1, 0], servo: rake}\n" + STRUT + "    frame: aft\n",
                 rudder_stations=RUDDER)
    vessel = hs.craft.load(top).vessel
    joint = vessel.frames.joint(hs.Frame("aft"))
    assert joint is not None
    assert joint.at_m == (-0.85, 0.0, 0.0)
    assert vessel.parts.rudder.frame == hs.Frame("aft")
    assert vessel.parts.rake.limits_rad == (math.radians(-4), math.radians(6))


def test_a_coordinate_of_a_point_in_a_formula(tmp_path):
    top = _craft(tmp_path, HEAD + "values:\n  y_m: 0.25\n  x_m: rudder.last.te.x\n" + BODY
                 + "frames:\n  aft:\n    at_m: [rudder.first.le.x, y_m, x_m - 1]\n" + STRUT,
                 rudder_stations=RUDDER)
    joint = hs.craft.load(top).vessel.frames.joint(hs.Frame("aft"))
    assert joint is not None
    assert joint.at_m == (-0.85, 0.25, -0.85 - 0.08 - 1)
    assert joint.angle is None  # a frame with no joint is fixed, with no rotation (V9)
    assert np.array_equal(np.array(joint.rotation), np.eye(3))


def test_a_frame_whose_parent_is_written_after_it(tmp_path):
    top = _craft(tmp_path, HEAD + BODY + "frames:\n  low:\n    parent: high\n"
                 "    at_m: [0, 0, 1]\n  high:\n    at_m: [1, 0, 0]\n")
    frames = hs.craft.load(top).vessel.frames
    assert frames.frames() == (hs.BODY, hs.Frame("high"), hs.Frame("low"))
    assert frames.parent(hs.Frame("low")) == hs.Frame("high")


def _joint_at(frames: hs.FrameTree, name: str) -> tuple[float, float, float]:
    joint = frames.joint(hs.Frame(name))
    assert joint is not None
    return joint.at_m


def _origin(frames: hs.FrameTree, name: str) -> tuple[float, ...]:
    """The place of the origin of a frame in body axes at zero joint angles."""
    return tuple(float(v) for v in frames.pose(hs.Frame(name)).apply([0.0, 0.0, 0.0]))


def test_three_numbers_place_a_frame_in_its_parent(tmp_path):
    top = _craft(tmp_path, HEAD + BODY + "frames:\n  base:\n    at_m: [1, 2, 3]\n"
                 "  arm:\n    parent: base\n    at_m: [0.5, 0, 0]\n")
    frames = hs.craft.load(top).vessel.frames
    assert _joint_at(frames, "base") == (1.0, 2.0, 3.0)
    assert _joint_at(frames, "arm") == (0.5, 0.0, 0.0)
    assert _origin(frames, "arm") == (1.5, 2.0, 3.0)


@pytest.mark.parametrize("at_m", ["rudder.first.le", "{in: body, at_m: [1.5, 2, 3]}"])
def test_a_point_or_a_map_places_a_frame_in_body_axes(tmp_path, at_m):
    # The body place (1.5, 2, 3) under a parent at (1, 2, 3) gives the joint (0.5, 0, 0).
    rows = COLUMNS + "1.5,2.0,3.0,0.08,0,naca:0012\n1.5,2.0,3.45,0.08,0,naca:0012\n"
    top = _craft(tmp_path, HEAD + BODY + "frames:\n  base:\n    at_m: [1, 2, 3]\n"
                 f"  arm:\n    parent: base\n    at_m: {at_m}\n" + STRUT,
                 rudder_stations=rows)
    frames = hs.craft.load(top).vessel.frames
    assert _joint_at(frames, "arm") == (0.5, 0.0, 0.0)
    assert _origin(frames, "arm") == (1.5, 2.0, 3.0)


def test_a_chain_of_three_frames(tmp_path):
    top = _craft(tmp_path, HEAD + BODY + "frames:\n  c:\n    parent: b\n    at_m: [0.5, 0.5, 1]\n"
                 "  a:\n    at_m: [-1, 0, 0]\n  b:\n    parent: a\n    at_m: [0, 0, 0.25]\n")
    frames = hs.craft.load(top).vessel.frames
    assert frames.frames() == (hs.BODY, hs.Frame("a"), hs.Frame("b"), hs.Frame("c"))
    assert _joint_at(frames, "a") == (-1.0, 0.0, 0.0)
    assert _joint_at(frames, "b") == (0.0, 0.0, 0.25)
    assert _joint_at(frames, "c") == (0.5, 0.5, 1.0)
    assert _origin(frames, "c") == (-1.0 + 0.5, 0.5, 0.25 + 1.0)


def test_a_point_under_a_chain_places_the_frame_in_body_axes(tmp_path):
    # The parent `foot` is at the body place (-0.85, 0, 0.45) through `aft`; a point gives the
    # body place of `tip`, and the tree gets it in `foot`.
    top = _craft(tmp_path, HEAD + BODY + "servos:\n  rake: {time_constant_s: 0.05, "
                 "limits_deg: [-4, 6]}\nframes:\n  aft:\n    at_m: rudder.first.le\n"
                 "    joint: {axis: [0, 1, 0], servo: rake}\n  foot:\n    parent: aft\n"
                 "    at_m: [0, 0, 0.45]\n  tip:\n    parent: foot\n    at_m: rudder.last.te\n"
                 + STRUT + "    frame: foot\n", rudder_stations=RUDDER)
    frames = hs.craft.load(top).vessel.frames
    assert _joint_at(frames, "aft") == (-0.85, 0.0, 0.0)
    assert _joint_at(frames, "foot") == (0.0, 0.0, 0.45)
    assert _joint_at(frames, "tip") == pytest.approx((-0.08, 0.0, 0.0), abs=1e-15)


@pytest.mark.parametrize(("text", "chain"), [
    ("  a:\n    parent: b\n    at_m: [0, 0, 1]\n  b:\n    parent: a\n    at_m: [1, 0, 0]\n",
     "a -> b -> a"),
    (("  a:\n    parent: c\n    at_m: [0, 0, 1]\n  b:\n    parent: a\n    at_m: [1, 0, 0]\n"
     "  c:\n    parent: b\n    at_m: [1, 0, 0]\n"), "a -> c -> b -> a"),
    ("  a:\n    parent: a\n    at_m: [0, 0, 1]\n", "a -> a"),
])
def test_frames_that_are_their_own_parents_are_a_loop(tmp_path, text, chain):
    top = _craft(tmp_path, HEAD + BODY + "frames:\n" + text)
    with pytest.raises(InvalidCraft, match=chain) as error:
        hs.craft.load(top)
    assert [e["kind"] for e in _errors(error)] == ["Loop"]


def test_a_part_placed_by_a_point_of_itself_is_a_loop(tmp_path):
    rows = COLUMNS + "x_m,0.0,0.0,0.08,0,naca:0012\n-0.85,0.0,0.45,0.08,0,naca:0012\n"
    top = _craft(tmp_path, HEAD + "values:\n  x_m: rudder.last.le.x\n" + BODY + STRUT,
                 rudder_stations=rows)
    with pytest.raises(InvalidCraft, match="point of itself") as error:
        hs.craft.load(top)
    (entry,) = _errors(error)
    assert entry["kind"] == "Loop"
    assert (entry["file"], entry["row"], entry["column_name"]) == (
        str(tmp_path / "rudder.stations.csv"), 1, "le_x_m")
    # The same through a cell that reads its own part.
    (tmp_path / "rudder.stations.csv").write_text(rows.replace("x_m,0.0", "rudder.at(1).te.x,0.0"))
    with pytest.raises(InvalidCraft, match="point of itself"):
        hs.craft.load(top)


def test_an_error_of_the_core_names_the_line_of_the_file(tmp_path):
    rows = COLUMNS + "-0.85,0.0,0.0,0.08,0,naca:0012\n-0.85,0.0,0.45,-1,0,naca:0012\n"
    top = _craft(tmp_path, HEAD + BODY + STRUT, rudder_stations=rows)
    with pytest.raises(InvalidDefinition, match="chord_m") as error:
        hs.craft.load(top)
    data = error.value.data
    table = str(tmp_path / "rudder.stations.csv")
    assert (data["file"], data["line"], data["row"], data["column_name"]) == (
        table, 3, 2, "chord_m")
    assert error.value.message.startswith(f"{table}:3: ")
    assert data["field"] == "chord_m"  # the data of the core stays
    assert data["path"] == []  # as an error entry of a cell


def test_a_twist_in_degrees_in_a_rad_column_names_the_column(tmp_path):
    rows = "le_x_m,le_y_m,le_z_m,chord_m,twist_rad,section\n" + (
        "-0.85,0.0,0.0,0.08,0,naca:0012\n-0.85,0.0,0.45,0.08,5,naca:0012\n")
    top = _craft(tmp_path, HEAD + BODY + STRUT, rudder_stations=rows)
    with pytest.raises(LooksLikeDegrees, match="give radians") as error:
        hs.craft.load(top)
    data = error.value.data
    assert (data["row"], data["column_name"], data["line"], data["column"]) == (
        2, "twist_rad", 3, 21)


def test_a_twist_too_large_in_a_degree_column(tmp_path):
    rows = COLUMNS + "-0.85,0.0,0.0,0.08,0,naca:0012\n-0.85,0.0,0.45,0.08,400,naca:0012\n"
    top = _craft(tmp_path, HEAD + BODY + STRUT, rudder_stations=rows)
    with pytest.raises(LooksLikeDegrees, match="twist_deg=400 is too large for a twist in "
                       "degrees") as error:
        hs.craft.load(top)
    assert "radians" not in error.value.message
    assert (error.value.data["row"], error.value.data["column_name"]) == (2, "twist_deg")


def test_an_error_of_the_station_rule_names_the_foil(tmp_path):
    rows = COLUMNS + "0.0,0.0,0.45,0.1,0,naca:4412\n0.0,0.0,0.45,0.1,0,naca:4412\n"
    top = _craft(tmp_path, HEAD + BODY + FOIL, wing_stations=rows)
    with pytest.raises(InvalidGeometry, match="foil 'wing': sections 0 and 1 have the same") as e:
        hs.craft.load(top)
    assert "rows" not in e.value.message
    assert e.value.data["line"] == _line(top, "wing:")


def test_the_origins_of_a_craft_are_read_only():
    craft = hs.craft.load(REFERENCE)
    with pytest.raises(TypeError):
        craft.origins[("x",)] = craft.origin(("body",))  # type: ignore[index]


def test_an_error_of_the_core_in_a_key(tmp_path):
    top = _craft(tmp_path, HEAD + BODY + "servos:\n  rake: {time_constant_s: 0.05, "
                 "limits_rad: [0.3, -0.3]}\n")
    with pytest.raises(InvalidDefinition, match="low < high") as error:
        hs.craft.load(top)
    assert (error.value.data["file"], error.value.data["line"]) == (str(top), _line(
        top, "rake: {time_constant_s: 0.05, limits_rad: [0.3, -0.3]}"))


def test_a_position_in_the_axes_of_a_source(tmp_path):
    top = _craft(tmp_path, HEAD + "axes:\n  poc_sim: {forward: +x, starboard: -y, down: -z, "
                 "origin_m: [6.495, 0, 1.72875]}\nbody:\n  mass_kg: 70\n"
                 "  cg_m: {in: poc_sim, at_m: [6.495, 0.0, 1.72875]}\n"
                 "  gyration_m: [0.5, 0.7, 0.7]\nparts:\n  ballast:\n    kind: point_mass\n"
                 "    mass_kg: 5\n    position_m: {in: poc_sim, at_m: [7.495, 1.0, 0.72875]}\n"
                 "  nose:\n    kind: point_mass\n    mass_kg: 1\n"
                 "    position_m: {in: body, at_m: [1, 2, 3]}\n")
    parts = hs.craft.load(top).vessel.parts
    assert parts.body.cg_m == (0.0, 0.0, 0.0)
    assert parts.ballast.position_m == pytest.approx((1.0, -1.0, 1.0), abs=1e-12)
    assert parts.nose.position_m == (1.0, 2.0, 3.0)


def test_a_pod_from_a_table(tmp_path):
    top = _craft(tmp_path, HEAD + BODY + "parts:\n  torpedo:\n    kind: pod\n"
                 "    nose_m: [0.2, 0.0, 0.45]\n    stations: torpedo.stations.csv\n",
                 torpedo_stations="x_m,radius_m\n0,0\n0.1,0.03\n0.5,0.03\n0.6,0\n")
    pod = hs.craft.load(top).vessel.parts.torpedo
    assert pod == hs.Pod("torpedo", nose_m=(0.2, 0.0, 0.45),
                         stations=((0.0, 0.0), (0.1, 0.03), (0.5, 0.03), (0.6, 0.0)))
    assert pod.declared_at == f"{top}:{_line(top, 'torpedo:')}"


def test_an_error_of_a_pod_names_its_row(tmp_path):
    top = _craft(tmp_path, HEAD + BODY + "parts:\n  torpedo:\n    kind: pod\n"
                 "    nose_m: [0.2, 0.0, 0.45]\n    stations: torpedo.stations.csv\n",
                 torpedo_stations="x_m,radius_m\n0,0\n0.1,0.03\n0.1,0.03\n0.6,0\n")
    with pytest.raises(InvalidDefinition, match="does not increase") as error:
        hs.craft.load(top)
    assert (error.value.data["row"], error.value.data["line"]) == (3, 4)


def test_a_point_mass_and_a_radar(tmp_path):
    top = _craft(tmp_path, HEAD + BODY + "frames:\n  mast:\n    at_m: [0, 0, -1]\n"
                 "parts:\n  pilot:\n    kind: point_mass\n    mass_kg: 80\n"
                 "    position_m: [-0.5, 0.0, -0.8]\n  height:\n    kind: radar\n"
                 "    frame: mast\n    position_m: [1.0, 0.0, -0.2]\n"
                 "    boresight: [0.1, 0, 1]\n  height2:\n    kind: radar\n"
                 "    position_m: [1.0, 0.0, -0.2]\n")
    vessel = hs.craft.load(top).vessel
    assert vessel.parts.pilot == hs.PointMass("pilot", mass_kg=80.0, position_m=(-0.5, 0.0, -0.8))
    assert vessel.parts.height == hs.HeightRadar(
        "height", position_m=(1.0, 0.0, -0.2), boresight=(0.1, 0.0, 1.0), frame=hs.Frame("mast"))
    assert vessel.parts.height2.boresight == (0.0, 0.0, 1.0)
    assert vessel.fields() == ("body", "pilot", "height", "height2")


def test_the_order_of_the_fields(tmp_path):
    top = _craft(tmp_path, HEAD + BODY + "servos:\n  s1: {time_constant_s: 0.05, "
                 "limits_rad: [-0.3, 0.3]}\nshafts:\n  motor: {time_constant_s: 0.1, "
                 "limits_revps: [0, 100]}\nparts:\n  pilot:\n    kind: point_mass\n"
                 "    mass_kg: 80\n    position_m: [0, 0, 0]\n  prop:\n    kind: propeller\n"
                 "    shaft: motor\n    diameter_m: 0.2\n    position_m: [0, 0, 0.5]\n"
                 "    axis: [1, 0, 0.1]\n" + STRUT[len("parts:\n"):],
                 rudder_stations=RUDDER)
    vessel = hs.craft.load(top).vessel
    assert vessel.fields() == ("body", "rudder", "s1", "motor", "pilot", "prop")
    assert vessel.parts.prop.axis == (1.0, 0.0, 0.1)
    assert vessel.parts.prop.shaft_speed == vessel.parts.motor.speed


# Errors of the text


def test_all_errors_of_the_text_in_one_pass(tmp_path):
    rows = COLUMNS + "-0.85,0.0,0.0,0.08,0,naca:0012\n-0.85,0.0,0.45,nope_m,0,naca:12\n"
    top = _craft(tmp_path, HEAD + "values:\n  a: b + 1\n  b: a * 2\n" + BODY
                 + "  colour: red\n" + STRUT, rudder_stations=rows.replace("twist_deg", "twist"))
    with pytest.raises(InvalidCraft) as error:
        hs.craft.load(top)
    kinds = sorted(str(e["kind"]) for e in _errors(error))
    assert kinds == ["Loop", "Section", "Unit", "UnknownKey", "UnknownName"]
    entries = _errors(error)
    assert [(e["file"], e["line"]) for e in entries] == sorted(
        (str(e["file"]), int(str(e["line"]))) for e in entries)
    loop = next(e for e in entries if e["kind"] == "Loop")
    assert "a -> b -> a" in str(loop["message"]) or "b -> a -> b" in str(loop["message"])


def test_a_table_that_does_not_exist(tmp_path):
    top = _craft(tmp_path, HEAD + BODY + STRUT)
    with pytest.raises(InvalidCraft, match="cannot read the file") as error:
        hs.craft.load(top)
    assert _errors(error)[0]["file"] == str(tmp_path / "rudder.stations.csv")


def test_a_section_file_that_does_not_exist(tmp_path):
    rows = COLUMNS + "0.0,0.0,0.0,0.1,0,naca:0012\n0.0,0.0,0.4,0.1,0,none.dat\n"
    top = _craft(tmp_path, HEAD + BODY + STRUT, rudder_stations=rows)
    with pytest.raises(InvalidCraft, match="none.dat") as error:
        hs.craft.load(top)
    (entry,) = _errors(error)
    assert (entry["kind"], entry["row"], entry["column_name"]) == ("Section", 2, "section")


def test_an_empty_twist_cell_is_refused(tmp_path):
    rows = COLUMNS + "0.0,0.0,0.0,0.1,,naca:0012\n0.0,0.0,0.4,0.1,0,naca:0012\n"
    top = _craft(tmp_path, HEAD + BODY + STRUT, rudder_stations=rows)
    with pytest.raises(InvalidCraft, match="twist_deg") as error:
        hs.craft.load(top)
    assert [(e["kind"], e["row"]) for e in _errors(error)] == [("MissingKey", 1)]


def test_two_things_with_one_name(tmp_path):
    top = _craft(tmp_path, HEAD + BODY + "servos:\n  rudder: {time_constant_s: 0.05, "
                 "limits_rad: [-0.3, 0.3]}\n" + STRUT, rudder_stations=RUDDER)
    with pytest.raises(InvalidCraft, match=r"the name of a servo \(.*craft.yaml:8\) and of a part") as error:
        hs.craft.load(top)
    assert [e["kind"] for e in _errors(error)] == ["DuplicateName"]


def test_a_part_cut_from_a_solid_is_not_built_yet(tmp_path):
    # The STEP form of `from` comes with a later task; the .foil form and `curve` are built
    # (tests/craft/test_gomboc_source.py).
    text = ("sources:\n  kite: {file: kite.step, unit: mm, axes: {forward: +x, starboard: +y, "
            "down: +z, origin_m: [0, 0, 0]}}\n"
            "parts:\n  wing:\n    kind: foil\n    lateral: +y\n    upper: up\n"
            "    stations: wing.stations.csv\n"
            "    from: {source: kite, solid: {bbox_min_m: [0, -1, 0], bbox_max_m: [1, 1, 0.1], "
            "volume_m3: 0.01, faces: 12}}\n")
    top = _craft(tmp_path, HEAD + BODY + text)
    with pytest.raises(InvalidCraft, match="`from` with `solid`") as error:
        hs.craft.load(top)
    (entry,) = _errors(error)
    assert entry["kind"] == "NotBuiltYet"
    assert entry["line"] == _line(top, "from: {source: kite, solid: {bbox_min_m: [0, -1, 0], "
                                  "bbox_max_m: [1, 1, 0.1], volume_m3: 0.01, faces: 12}}")


def test_the_key_check_runs_first(tmp_path):
    top = _craft(tmp_path, HEAD + BODY + "parts:\n  rudder:\n    kind: strut\n"
                 "    stations: rudder.stations.csv\n    frame: nowhere\n",
                 rudder_stations=RUDDER)
    with pytest.raises(InvalidCraft, match="nowhere") as error:
        hs.craft.load(top)
    assert [e["kind"] for e in _errors(error)] == ["UnknownName"]


def test_a_name_that_is_a_word_of_python(tmp_path):
    top = _craft(tmp_path, HEAD + BODY + "parts:\n  pass:\n    kind: point_mass\n"
                 "    mass_kg: 1\n    position_m: [0, 0, 0]\n")
    with pytest.raises(InvalidCraft, match="word of Python") as error:
        hs.craft.load(top)
    assert [(e["kind"], e["line"]) for e in _errors(error)] == [("ReservedName", 8)]


def test_a_formula_error_in_a_key_names_the_key(tmp_path):
    top = _craft(tmp_path, HEAD + "values:\n  zero: 0\n" + BODY.replace(
        "cg_m: [0.0, 0.0, 0.0]", "cg_m: [0.0, 1 / zero, 0.0]"))
    with pytest.raises(InvalidCraft, match="Division by zero") as error:
        hs.craft.load(top)
    (entry,) = _errors(error)
    assert (entry["kind"], entry["path"], entry["line"]) == ("Formula", ["body", "cg_m", 1], 7)


def test_the_mesh_key_gives_no_plan_yet(tmp_path):
    top = _craft(tmp_path, HEAD + BODY + "mesh:\n  dt_s: 0.005\n  reference_speed_ms: 6\n"
                 "  speed_range_ms: [4, 10]\n")
    assert hs.craft.load(top).plan is None  # ruling V1: the plan comes with a later task
