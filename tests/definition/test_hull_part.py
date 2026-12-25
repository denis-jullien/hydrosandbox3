"""`hs.Hull` and `hs.Craft(hulls=...)` (hull contact design, 3): a hull changes the layer `hull`
and the whole id only, and a craft with no hull keeps the document of before."""

from pathlib import Path

import pytest

import hydrosandbox as hs
from hydrosandbox.project.document import from_document, to_document

STL = Path(__file__).resolve().parents[2] / "vessels/minipoc/assets/MINIPOC_2m_cut.stl"
BODY = hs.Body(mass_kg=50.0, cg_m=(0.0, 0.0, 0.0), gyradius_m=(0.3, 0.3, 0.3))
WING = hs.Foil("wing", sections=[
    hs.Section((0.0, y, 0.0), chord_m=0.1, airfoil=hs.Airfoil.naca4("0012")) for y in (-0.5, 0.5)])


def _craft(*hulls: hs.Hull, axes: hs.Axes = hs.Axes.BODY) -> hs.Craft:
    return hs.Craft("boat", [WING], body=BODY, axes=axes, hulls=hulls)


def test_a_hull_is_in_its_layer_and_the_whole_id_only():
    plain, wet = _craft(), _craft(hs.Hull("hull", STL))
    assert plain.hulls == () and "hulls" not in to_document(plain)
    assert {n for n in plain.ids._fields if getattr(plain.ids, n) != getattr(wet.ids, n)} == {
        "hull", "whole"}
    moved = _craft(hs.Hull("hull", STL, hs.Placement((0.0, 0.4, 0.0))))
    assert moved.ids.hull != wet.ids.hull


def test_a_hull_of_a_file_in_other_axes_is_turned_once_and_comes_back_from_its_document():
    up = hs.Axes("+x", "-y", "-z")
    craft = _craft(hs.Hull("port", STL, hs.Placement((0.1, 0.4, 0.2))), axes=up)
    (hull,) = craft.hulls
    assert hull.placement.at_m == (0.1, -0.4, -0.2) and hull.placement.axes == up
    again = from_document(to_document(craft), files_from="/nowhere")
    assert again.ids == craft.ids and again.hulls == craft.hulls
    assert craft.with_parts(hs.HeightRadar("radar", (0.0, 0.0, 0.0))).hulls == craft.hulls
    with pytest.raises(hs.InvalidDefinition, match="the hull 'port'"):
        _craft(hull, axes=up)


def test_a_stern_edge_is_in_the_hull_layer_and_a_hull_without_keeps_its_document():
    plain, edge = _craft(hs.Hull("hull", STL)), _craft(hs.Hull("hull", STL, stern_edge_x_m=0.1))
    assert "stern_edge_x_m" not in to_document(plain)["hulls"][0]
    assert edge.ids.hull != plain.ids.hull and edge.ids.shape == plain.ids.shape
    assert from_document(to_document(edge), files_from="/nowhere").hulls == edge.hulls
    with pytest.raises(hs.InvalidDefinition, match="stern_edge_x_m"):
        hs.Hull("hull", STL, stern_edge_x_m=float("nan"))


def test_a_hull_refuses_a_wrong_file_and_a_craft_two_of_one_name(tmp_path):
    with pytest.raises(hs.InvalidDefinition, match=r"must end with \.stl"):
        hs.Hull("hull", "hull.glb")
    with pytest.raises(hs.InvalidDefinition, match="remove the hull"):
        hs.Hull("hull", tmp_path / "none.stl")
    with pytest.raises(hs.DuplicateName, match="two hulls"):
        _craft(hs.Hull("a", STL), hs.Hull("a", STL))
    with pytest.raises(hs.InvalidDefinition, match="give hs.Hull"):
        _craft(hs.Reference(STL))  # pyright: ignore[reportArgumentType]


def test_the_wave_drag_is_in_the_hull_layer_and_not_with_a_stern_edge():
    plain, waves = _craft(hs.Hull("hull", STL)), _craft(hs.Hull("hull", STL, wave_drag=True))
    assert "wave_drag" not in to_document(plain)["hulls"][0]
    assert waves.ids.hull != plain.ids.hull and waves.ids.shape == plain.ids.shape
    assert from_document(to_document(waves), files_from="/nowhere").hulls == waves.hulls
    with pytest.raises(hs.InvalidDefinition, match="planing surface"):
        hs.Hull("hull", STL, wave_drag=True, stern_edge_x_m=0.1)
