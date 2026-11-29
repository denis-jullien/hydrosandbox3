# tests/craft/test_points.py
import math
from pathlib import Path

import numpy as np
import pytest

import hydrosandbox as hs
from hydrosandbox.craft.files import read_table
from hydrosandbox.craft.formula import FormulaError, Values
from hydrosandbox.craft.geometry import Rows, point, sections_of_table, symmetric, upper_side
from hydrosandbox.errors import InvalidGeometry
from hydrosandbox.mesh.stations import mean_surface

NACA = hs.Airfoil.naca4("0012")

# A strut from the top to the foot: chord 0.2 at the top, 0.1 at the foot; length 1.
STRUT = hs.Strut("rudder", sections=(
    hs.Section((0.0, 0.0, 0.0), 0.2, NACA),
    hs.Section((0.1, 0.0, 1.0), 0.1, NACA),
))
# A foil from port to starboard, with a twist of 10 degrees at the starboard tip.
FOIL = hs.Foil("wing", sections=(
    hs.Section((0.0, -1.0, 0.5), 1.0, NACA),
    hs.Section((0.0, 1.0, 0.5), 1.0, NACA, math.radians(10.0)),
))
PARTS = {"rudder": STRUT, "wing": FOIL}


def test_first_and_last_follow_the_rows():
    assert np.array_equal(point(PARTS, "rudder.first.le"), [0.0, 0.0, 0.0])
    assert np.array_equal(point(PARTS, "rudder.first.te"), [-0.2, 0.0, 0.0])
    assert np.array_equal(point(PARTS, "rudder.first.qc"), [-0.05, 0.0, 0.0])
    assert np.array_equal(point(PARTS, "rudder.last.le"), [0.1, 0.0, 1.0])
    assert np.allclose(point(PARTS, "rudder.last.te"), [0.1 - 0.1, 0.0, 1.0], atol=1e-15)


def test_one_coordinate_of_a_point():
    assert point(PARTS, "rudder.last.le.z") == 1.0
    assert point(PARTS, "rudder.first.te.x") == -0.2


def test_at_eta_is_the_fraction_of_the_length_along_the_leading_edges():
    # Three stations: the first segment is 1 m long, the second 3 m. eta 0.25 is the middle
    # station; eta 0.625 is the middle of the second segment.
    part = hs.Strut("s", sections=(
        hs.Section((0.0, 0.0, 0.0), 0.4, NACA),
        hs.Section((0.0, 0.0, 1.0), 0.2, NACA),
        hs.Section((0.0, 0.0, 4.0), 0.2, NACA),
    ))
    parts = {"s": part}
    assert np.allclose(point(parts, "s.at(0.25).le"), [0.0, 0.0, 1.0])
    assert np.allclose(point(parts, "s.at(0.125).te"), [-0.3, 0.0, 0.5])
    assert np.allclose(point(parts, "s.at(0.625).le"), [0.0, 0.0, 2.5])
    assert np.allclose(point(parts, "s.at(0.0).qc"), point(parts, "s.first.qc"))
    assert np.allclose(point(parts, "s.at(1.0).te"), point(parts, "s.last.te"))


def test_the_trailing_edge_follows_the_twist():
    # A positive twist moves the trailing edge toward the lower side: for a foil listed from
    # port to starboard, down (+z). The chord turns about the leading edge.
    angle = math.radians(10.0)
    expected = np.array([0.0, 1.0, 0.5]) + np.array([-math.cos(angle), 0.0, math.sin(angle)])
    assert np.allclose(point(PARTS, "wing.last.te"), expected, atol=1e-15)
    assert np.allclose(point(PARTS, "wing.last.qc"),
                       [0.0, 1.0, 0.5] + 0.25 * (expected - [0.0, 1.0, 0.5]), atol=1e-15)


@pytest.mark.parametrize(("name", "words"), [
    ("keel.first.le", "no foil or strut"),
    ("rudder.at(1.5).le", "from 0 to 1"),
    ("rudder.first.le.x.y", "not a point"),
    ("rudder.middle.le", "not a point"),
    ("rudder.first.le.w", "not a point"),
])
def test_a_wrong_point_is_a_formula_error(name, words):
    with pytest.raises(FormulaError, match=words):
        point(PARTS, name)


def test_the_upper_side_is_the_largest_component_of_c_x_m():
    assert upper_side(FOIL) == "up"
    assert upper_side(hs.Foil("wing", tuple(reversed(FOIL.sections)))) == "down"
    assert upper_side(STRUT) == "starboard"
    assert upper_side(hs.Strut("rudder", tuple(reversed(STRUT.sections)))) == "port"


def test_an_error_of_the_station_rule_names_the_part():
    part = hs.Foil("wing", (hs.Section((0.0, 0.0, 0.5), 0.1, NACA),
                            hs.Section((0.0, 0.0, 0.5), 0.1, NACA)))
    with pytest.raises(InvalidGeometry, match="foil 'wing': sections 0 and 1 have the same"):
        upper_side(part)


def test_the_symmetric_rule_reflects_the_rows_and_keeps_one_centre_section():
    rows = (hs.Section((0.0, 0.0, 0.45), 0.14, NACA, 0.01),
            hs.Section((-0.05, 0.4, 0.45), 0.10, NACA, 0.02))
    full = symmetric(rows)
    assert [s.le_m for s in full] == [(-0.05, -0.4, 0.45), (0.0, 0.0, 0.45), (-0.05, 0.4, 0.45)]
    assert [s.twist_rad for s in full] == [0.02, 0.01, 0.02]  # a twist does not change
    assert upper_side(hs.Foil("wing", full)) == "up"


def test_the_symmetric_rule_refuses_a_row_at_negative_y():
    rows = (hs.Section((0.0, -0.1, 0.45), 0.14, NACA), hs.Section((0.0, 0.4, 0.45), 0.1, NACA))
    with pytest.raises(InvalidGeometry, match="y >= 0") as error:
        symmetric(rows)
    assert error.value.data["row"] == 1


def test_sections_of_a_table(tmp_path: Path):
    path = tmp_path / "s.stations.csv"
    path.write_text("le_x_m,le_y_m,le_z_m,chord_m,twist_deg,section\n"
                    "0,0,0,chord_m,1,naca:0012\n0,half_m,0,0.1,0,naca:0012\n")
    values = Values({"chord_m": 0.2, "half_m": "1 / 2"})
    sections = sections_of_table(read_table(path), values, tmp_path)
    assert sections == (hs.Section((0.0, 0.0, 0.0), 0.2, NACA, math.radians(1.0)),
                        hs.Section((0.0, 0.5, 0.0), 0.1, NACA))
    assert [s.declared_at for s in sections] == [f"{path}:2", f"{path}:3"]
    assert sections[0].airfoil is sections[1].airfoil


def test_the_points_of_a_symmetric_foil_are_on_the_built_part():
    # 10 degrees of dihedral, 3 degrees of twist at the centre, chord 0.2. The rows as written
    # are the starboard half; on the built part the centre station is a mitre.
    dihedral = math.radians(10.0)
    rows = (hs.Section((0.0, 0.0, 0.0), 0.2, NACA, math.radians(3.0)),
            hs.Section((0.0, math.cos(dihedral), -math.sin(dihedral)), 0.2, NACA))
    part = hs.Foil("wing", symmetric(rows))
    parts = {"wing": Rows(part, 1, 2)}
    te = point(parts, "wing.first.te")
    assert abs(te[1]) < 1e-15  # on the centre plane
    nodes, _ = mean_surface(part, np.array([0.5]), np.array([0.0, 1.0]))  # eta 0.5: the centre
    assert np.allclose(te, nodes[0, 1], atol=1e-15)  # NACA 0012: the chord line is the camber
    assert np.allclose(point(parts, "wing.first.le"), nodes[0, 0], atol=1e-15)
    assert np.array_equal(point(parts, "wing.last.le"), [0.0, math.cos(dihedral),
                                                         -math.sin(dihedral)])
    # at(eta) goes along the rows as written: eta 0.5 is half way out on the starboard half.
    assert np.allclose(point(parts, "wing.at(0.5).le"), 0.5 * np.array(rows[1].le_m))


# Fix 1 of the scene task (ruling W22): hs.craft.points gives each point as a formula names it.

TWIN = Path(__file__).parent / "data" / "twin"
PROBES = """
frames:
  probe_port: {at_m: rudder_port.first.le}
  probe_stbd: {at_m: rudder_stbd.first.le}
  probe_port_te: {at_m: elevator_port.last.te}
  probe_front: {at_m: front_foil.first.qc}
"""


def test_the_points_of_a_craft_are_those_of_its_formulas(tmp_path: Path):
    import shutil

    from hydrosandbox.handles import Frame
    folder = tmp_path / "twin"
    shutil.copytree(TWIN, folder, ignore=shutil.ignore_patterns("build", "__pycache__"))
    top = folder / "twin.yaml"
    top.write_text(top.read_text() + PROBES)
    craft = hs.craft.load(top)
    points = hs.craft.points(craft)
    names = [part.name for part in craft.vessel.lifting_parts()]
    assert list(points) == [f"{n}.{w}.{e}" for n in names for w in ("first", "last") for e in ("le", "qc", "te")]
    for probe, name in (("probe_port", "rudder_port.first.le"), ("probe_stbd", "rudder_stbd.first.le"),
                        ("probe_port_te", "elevator_port.last.te"), ("probe_front", "front_foil.first.qc")):
        np.testing.assert_array_equal(points[name], craft.vessel.frames.pose(Frame(probe)).position_m)
    # The reflected copy has its sections in reverse order, so `first` is the top of the rudder
    # (z 0.05), not the first section of the part (its foot, z 0.45).
    assert points["rudder_port.first.le"][2] == pytest.approx(0.05)
    rudder, foil = craft.vessel.part("rudder_port"), craft.vessel.part("front_foil")
    assert isinstance(rudder, hs.Strut) and isinstance(foil, hs.Foil)
    assert rudder.sections[0].le_m[2] == pytest.approx(0.45)
    # A symmetric foil: `first` is the first row as written, the centre section (y 0).
    assert points["front_foil.first.qc"][1] == 0.0
    assert foil.sections[0].le_m[1] < 0.0
    assert not any(value.flags.writeable for value in points.values())
    with pytest.raises(TypeError):
        points["x"] = np.zeros(3)  # type: ignore[index]
