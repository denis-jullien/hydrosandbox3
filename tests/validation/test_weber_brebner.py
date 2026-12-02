"""The swept wing of Weber and Brebner (record item 16, design 19.7 "Records with no band"):
the planform against the source, the data file against the source lines, and the item in the
record file. No band: the test does not compare our values with the experiment."""

import json
import math

import numpy as np
import pytest

import hydrosandbox as hs
from scripts import validate_stage2a as script


def test_the_planform_is_the_one_of_the_example_of_the_source():
    # references/FLOWUnsteady/examples/wing/wing.jl: span 2.489 m (line 37), b / c 5 (line 38),
    # sweep 45 degrees (line 42), no taper, twist or dihedral. By hand: chord 2.489 / 5.
    vessel, _, area = script.weber_wing(8, 32, 5.0)
    sections = vessel.part("wing", hs.Foil).sections
    chord = 2.489 / 5.0
    assert [section.chord_m for section in sections] == pytest.approx([chord] * 3)
    y = np.array([section.le_m[1] for section in sections])
    assert y == pytest.approx([-1.2445, 0.0, 1.2445])
    quarter_x = np.array([section.le_m[0] + 0.25 * chord for section in sections])
    # Swept back by 45 degrees: the quarter-chord line goes aft by |y| tan(45) = |y|.
    assert quarter_x - quarter_x[1] == pytest.approx(-np.abs(y) * math.tan(math.radians(45.0)))
    assert area == pytest.approx(2.489 * chord)


def test_the_data_file_has_the_values_of_the_source_lines():
    # wing_postprocessing.jl lines 59 to 67 (Table 3) and 81 to 82 (Table 4B).
    data = json.loads(script.WEBER_FILE.read_text())
    assert data["angles_deg"] == [2.1, 4.2, 6.3, 8.4, 10.5]
    assert data["integrated"]["lift_coefficient"] == [0.121, 0.238, 0.350, 0.456, 0.559]
    assert data["integrated"]["drag_coefficient"] == [None, 0.005, 0.012, 0.022, 0.035]
    assert data["sectional"]["lift_coefficient"]["4.2"] == [
        0.235, 0.241, 0.248, 0.253, 0.251, 0.251, 0.251, 0.246, 0.192, 0.171]
    assert data["sectional"]["two_y_over_b"] == [
        0.0, 0.041, 0.082, 0.163, 0.245, 0.367, 0.510, 0.653, 0.898, 0.949]
    assert all(len(row) == 10 for row in data["sectional"]["lift_coefficient"].values())


def test_item_16_has_each_case_and_its_fields_in_the_record():
    # The meshes and the angles of the record; the strips only at 4.2 degrees on the two meshes
    # of aspect ratio 5.
    record = json.loads(script.RECORD_FILE.read_text())["weber_brebner"]
    assert set(record) == set(script.WEBER_MESHES)
    for mesh_key, by_angle in record.items():
        assert set(by_angle) == {"2.1", "4.2", "6.3", "8.4", "10.5"}
        for angle, values in by_angle.items():
            assert values["lift_coefficient"] > 0.0 and values["induced_drag_coefficient"] > 0.0
            has_strips = "strip_lift_coefficient" in values
            assert has_strips == (angle == "4.2" and mesh_key != "paper_8_32")
    strips = record["8_32"]["4.2"]
    assert len(strips["strip_lift_coefficient"]) == len(strips["strip_two_y_over_b"]) == 16


def test_the_page_has_the_section_of_item_16():
    text = script.RECORD_PAGE.read_text()
    assert "## 16. The swept wing of Weber and Brebner" in text
    assert "items 1 to 6 and 8 to 19" in text
    assert "no band, no pass or fail" in text
