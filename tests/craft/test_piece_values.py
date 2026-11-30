"""The values of a piece (`hs.craft.piece_values`)."""

from pathlib import Path

import piece_craft
import pytest

import hydrosandbox as hs
from hydrosandbox.errors import InvalidDefinition

GUIDE = Path(__file__).resolve().parent / "data" / "guide"


@pytest.fixture(scope="module")
def small(tmp_path_factory):
    return hs.craft.load(piece_craft.write(tmp_path_factory.mktemp("pieces")))


def test_the_values_of_the_pieces_of_the_guide_catamaran():
    craft = hs.craft.load(GUIDE / "cat.yaml")
    # aft.yaml and its tables write no value and read none: x_rudder_m, y_rudder_m and
    # z_rudder_m are read by use.aft.at_m only.
    assert hs.craft.piece_values(craft, "aft") == ()
    # The cell le_z_m of row 2 of front_strut.stations.csv is `z_foil_m`.
    assert hs.craft.piece_values(craft, "front_strut") == ("z_foil_m",)


def test_the_values_that_a_piece_writes_and_reads_in_the_order_of_the_merged_values(small):
    # Merged order: tip_z_m, spare_m (aft), extra_m (vals), then beam_m, y_aft_m, x_aft_m,
    # depth_m, base_m, ballast_kg, drop_m, lift_m (top). tip_z_m: written by aft and replaced by
    # the top file, one time. spare_m: written, not read. depth_m: a cell of rudder.stations.csv
    # reads it. base_m: read through depth_m. ballast_kg: the key mass_kg of ballast. drop_m: an
    # item of the list at_m of rake.
    assert hs.craft.piece_values(small, "aft") == (
        "tip_z_m", "spare_m", "depth_m", "base_m", "ballast_kg", "drop_m")
    for name in ("beam_m", "y_aft_m", "x_aft_m"):                         # use.aft.at_m only
        assert name not in hs.craft.piece_values(small, "aft")
    assert hs.craft.piece_values(small, "fin") == ()
    assert hs.craft.piece_values(small, "keel") == ()


def test_the_values_follow_the_formula_in_effect(small):
    # vals.yaml writes `extra_m: x_aft_m`; the top file replaces it with `extra_m: lift_m + 0.2`.
    assert small.description["values"]["extra_m"] == "lift_m + 0.2"
    assert small.pieces["vals"].data["values"]["extra_m"] == "x_aft_m"
    assert hs.craft.piece_values(small, "vals") == ("extra_m", "lift_m")


def test_a_use_that_the_craft_does_not_have_is_refused(small):
    with pytest.raises(InvalidDefinition, match=r"no piece 'af'; did you mean 'aft'\?.*aft, fin, keel, vals"):
        hs.craft.piece_values(small, "af")
    smallest = hs.craft.load(GUIDE / "smallest.yaml")
    with pytest.raises(InvalidDefinition, match="it has no piece"):
        hs.craft.piece_values(smallest, "aft")
