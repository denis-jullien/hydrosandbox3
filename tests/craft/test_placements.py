"""The placement of each piece of a craft (`Craft.placements`, `hs.craft.Placement`)."""

import dataclasses
from pathlib import Path

import piece_craft
import pytest

import hydrosandbox as hs

GUIDE = Path(__file__).resolve().parent / "data" / "guide"


@pytest.fixture(scope="module")
def small(tmp_path_factory):
    return hs.craft.load(piece_craft.write(tmp_path_factory.mktemp("pieces")))


def test_the_placement_of_the_mirrored_aft_unit_of_the_guide_catamaran():
    craft = hs.craft.load(GUIDE / "cat.yaml")
    assert list(craft.placements) == ["front_strut", "aft"]                 # the order of `use`
    aft = craft.placements["aft"]
    assert isinstance(aft, hs.craft.Placement)
    assert aft.use == "aft"
    # use.aft.at_m: [x_rudder_m, y_rudder_m, z_rudder_m], with y_rudder_m = beam_m / 2 - 0.088459.
    assert aft.offset_m == (-0.765, 0.94 / 2 - 0.088459, 0.069)
    assert aft.offset_m[1] == pytest.approx(0.381541, abs=1e-12)
    assert (aft.mirror, aft.copies, aft.frame) == (True, ("stbd", "port"), "body")
    assert aft.file == (GUIDE / "aft.yaml").resolve()
    # The frame `yaw` and the servo `yaw` have one written name and the same final names.
    assert dict(aft.written) == {"yaw": ("yaw_stbd", "yaw_port"), "rake": ("rake_stbd", "rake_port"),
                                 "rudder": ("rudder_stbd", "rudder_port"),
                                 "elevator": ("elevator_stbd", "elevator_port")}
    strut = craft.placements["front_strut"]
    assert strut.offset_m == (0.02, 0.94 / 2 - 0.098, 0.0)
    assert dict(strut.written) == {"front_strut": ("front_strut_stbd", "front_strut_port")}


def test_the_file_of_a_piece_whose_file_includes_another_is_the_file_that_use_names():
    craft = hs.craft.load(GUIDE / "cat_mass.yaml")
    aft = craft.placements["aft"]
    assert aft.file == (GUIDE / "aft_mass.yaml").resolve()                  # it includes aft.yaml
    assert aft.offset_m == hs.craft.load(GUIDE / "cat.yaml").placements["aft"].offset_m
    assert aft.written["rudder_mass"] == ("rudder_mass_stbd", "rudder_mass_port")
    assert aft.written["rudder"] == ("rudder_stbd", "rudder_port")


def test_a_craft_with_no_piece_has_no_placement():
    craft = hs.craft.load(GUIDE / "smallest.yaml")
    assert dict(craft.placements) == {}


def test_a_piece_with_no_mirror(small):
    keel = small.placements["keel"]
    assert (keel.offset_m, keel.mirror, keel.copies, keel.frame) == ((0.2, 0.0, 0.0), False, (), "body")
    assert dict(keel.written) == {"keel": ("keel",)}


def test_a_piece_on_the_starboard_frame_of_another_mirrored_piece(small):
    fin = small.placements["fin"]
    assert (fin.offset_m, fin.mirror, fin.copies) == ((-0.45, 0.35, 0.3), True, ("stbd", "port"))
    assert fin.frame == "rake_stbd"                                         # the copy as written
    assert dict(fin.written) == {"tab": ("tab_stbd", "tab_port"), "trim": ("trim_stbd", "trim_port"),
                                 "drive": ("drive_stbd", "drive_port"), "fin": ("fin_stbd", "fin_port"),
                                 "sensor": ("sensor_stbd", "sensor_port"), "prop": ("prop_stbd", "prop_port")}
    # The port copy is on the port twin of the frame.
    frames = small.vessel.frames
    assert frames.joint(hs.Frame("tab_stbd")).parent.name == "rake_stbd"
    assert frames.joint(hs.Frame("tab_port")).parent.name == "rake_port"
    aft = small.placements["aft"]
    assert aft.offset_m == (-0.5, 0.3, 0.1) and aft.frame == "body"
    assert dict(aft.written) == {"rake": ("rake_stbd", "rake_port"), "rudder": ("rudder_stbd", "rudder_port"),
                                 "ballast": ("ballast_stbd", "ballast_port")}


def test_the_placements_are_read_only(small):
    with pytest.raises(TypeError):
        small.placements["x"] = small.placements["aft"]  # type: ignore[index]
    with pytest.raises(TypeError):
        small.placements["aft"].written["x"] = ("x",)  # type: ignore[index]
    with pytest.raises(dataclasses.FrozenInstanceError):
        small.placements["aft"].frame = "rake_stbd"  # type: ignore[misc]


def test_an_at_m_that_cannot_be_worked_out_stops_the_load_also_for_a_piece_with_only_values(
        tmp_path):
    # P15 (the loader): `Craft.placements` reads the `at_m` of each piece, so a piece with no
    # part and no frame stops the load too, at the item of `at_m` that has the fault
    top = piece_craft.write(tmp_path)
    (tmp_path / "only.yaml").write_text("header:\n  format: 1\n\nvalues:\n  only_m: 0.3\n")
    good = top.read_text() + "  only:\n    file: only.yaml\n    at_m: [0, 0, 0]\n"
    top.write_text(good)
    assert hs.craft.load(top).placements["only"].offset_m == (0.0, 0.0, 0.0)
    top.write_text(good.replace("at_m: [0, 0, 0]", "at_m: [0, 1/0, 0]"))
    with pytest.raises(hs.InvalidCraft) as raised:
        hs.craft.load(top)
    (error,) = raised.value.data["errors"]
    assert (error["kind"], error["path"]) == ("Formula", ["use", "only", "at_m", 1])


def test_a_mirrored_piece_with_no_frame_and_no_part_at_y_0_loads(small):
    # The side check (y > 0 with `mirror: true`) is for a piece with a point: a piece with a part
    # at y = 0 is still refused (tests/craft/test_place.py
    # test_a_mirrored_piece_must_be_on_the_starboard_side).
    vals = small.placements["vals"]
    assert (vals.offset_m, vals.mirror, vals.copies, vals.frame) == (
        (0.0, 0.0, 0.0), True, ("stbd", "port"), "body")
    assert dict(vals.written) == {"spare": ("spare_stbd", "spare_port")}
