"""The kept tables of a hull and `hs hull`, on a box with small grids."""

import itertools
import json

import numpy as np
import pytest

import hydrosandbox as hs
from hydrosandbox import cli
from hydrosandbox.hull import kept
from hydrosandbox.hull.forces import Fluid
from hydrosandbox.store import Store

L, B, T = 2.0, 0.4, 0.3
CRAFT = """import hydrosandbox as hs
def craft(p):
    wing = hs.Foil("wing", sections=[hs.Section((0.0, y, 0.0), chord_m=0.1,
                   airfoil=hs.Airfoil.naca4("0012")) for y in (-0.5, 0.5)])
    return hs.Craft("box", [wing], axes=hs.Axes("+x", "-y", "-z"),
                    body=hs.Body(mass_kg=50.0, cg_m=(0, 0, 0), gyradius_m=(0.3, 0.3, 0.3)),
                    hulls=[hs.Hull(n, "box.stl", hs.Placement((0, y, 0), unit="mm"))
                           for n, y in (("a", 0.4), ("b", -0.4))])
"""


@pytest.fixture(autouse=True)
def small(monkeypatch):
    monkeypatch.setattr(kept, "STATIONS", 2)
    monkeypatch.setattr(kept, "HEEL_DEG", (-10.0, 0.0, 10.0))
    monkeypatch.setattr(kept, "IMMERSIONS", 4)


def _box(path, *, inward: bool = False) -> None:
    """A box as a text STL in millimetres: x 0 to L, y -B/2 to B/2, z 0 to T (z up)."""
    lines = ["solid box"]
    for axis, end in itertools.product(range(3), (0.0, 1.0)):
        u, v = (axis + 1) % 3, (axis + 2) % 3
        q = np.zeros((4, 3))
        q[:, axis] = end
        q[1:3, u] = 1.0
        q[2:, v] = 1.0
        if (end == 0.0) != inward:
            q = q[::-1]
        p = (q * (L, B, T) - (0.0, B / 2, 0.0)) * 1e3
        for corner in ((0, 1, 2), (0, 2, 3)):
            lines += ["facet normal 0 0 0", "outer loop",
                      *(f"vertex {a:.9g} {b:.9g} {c:.9g}" for a, b, c in p[list(corner)]),
                      "endloop", "endfacet"]
    path.write_text("\n".join([*lines, "endsolid box"]))


def test_two_hulls_of_one_file_share_the_tables_and_a_place_is_not_in_them(tmp_path):
    _box(tmp_path / "box.stl")
    place = hs.Placement((0.0, 0.4, 0.0), hs.Axes("+x", "-y", "-z"), "mm")
    hull = hs.Hull("a", tmp_path / "box.stl", place)
    other = hs.Hull("b", tmp_path / "box.stl", hs.Placement((9.0, 0.0, 0.0), place.axes, "mm"))
    store = Store(tmp_path / "kept")
    assert kept.kept_tables(hull, store) is None
    made = kept.make_tables(hull, store)
    np.testing.assert_allclose(made.x_m, [0.5, 1.5])
    np.testing.assert_allclose(made.area_m2[:, 1, -1], B * made.immersion_m[-1].clip(max=T))
    read = kept.kept_tables(other, Store(tmp_path / "kept"))
    assert read is not None and read.length_m == made.length_m
    np.testing.assert_array_equal(read.added_m, made.added_m)
    metres = hs.Hull("c", tmp_path / "box.stl", hs.Placement((0.0, 0.0, 0.0), place.axes))
    assert kept.tables_key(metres) != kept.tables_key(hull)


def test_a_hull_with_wave_drag_is_ready_only_with_its_wave_tables(tmp_path, monkeypatch):
    for name, value in (("DEPTHS", 3), ("FROUDE", (0.0, 0.5, 1.0)), ("SLOPE", (0.0, 0.1))):
        monkeypatch.setattr(kept.wave, name, value)
    _box(tmp_path / "box.stl")
    place = hs.Placement((0.0, 0.4, 0.0), hs.Axes("+x", "-y", "-z"), "mm")
    hull = hs.Hull("a", tmp_path / "box.stl", place, wave_drag=True)
    store, fluid = Store(tmp_path / "kept"), Fluid(1000.0, 1e-6, 9.81)
    tables = kept.make_tables(hull, store)
    assert kept.tables_key(hull) == kept.tables_key(hs.Hull("b", tmp_path / "box.stl", place))
    assert kept.kept_strips(hull, store, fluid) is None
    made = kept.make_wave(hull, tables, store)
    assert kept.kept_strips(hull, store, fluid) is None
    waves = kept.make_radiation(hull, 0.0, tables, store)
    ready = kept.kept_strips(hull, Store(tmp_path / "kept"), fluid)
    assert ready is not None and ready.has_wave and ready.radiation is not None
    np.testing.assert_array_equal(ready.radiation.felt_m2, waves.felt_m2)
    assert ready.radiation.beam_m == waves.beam_m
    read = kept.kept_wave(hull, Store(tmp_path / "kept"))
    assert read is not None and read.added(2.0, 0.0, 0.1) == made.added(2.0, 0.0, 0.1)


def test_a_hull_is_one_of_a_pair_only_with_its_mirror(tmp_path):
    _box(tmp_path / "box.stl")

    def hull(y: float, x: float = 0.0, wave_drag: bool = True) -> hs.Hull:
        place = hs.Placement((x, y, 0.0), hs.Axes("+x", "-y", "-z"), "mm")
        return hs.Hull("a", tmp_path / "box.stl", place, wave_drag=wave_drag)

    right = hull(0.4)
    assert kept.apart_m(right, (right, hull(-0.4))) == 0.4
    assert kept.apart_m(hull(-0.4), (right, hull(-0.4))) == 0.4
    for other in (hull(-0.5), hull(-0.4, x=0.1), hull(-0.4, wave_drag=False)):
        assert kept.apart_m(right, (right, other)) == 0.0
    middle = hull(0.0)
    assert kept.apart_m(middle, (middle,)) == 0.0
    assert kept.radiation_key(right, 0.4) != kept.radiation_key(right, 0.0)


def test_a_stern_edge_has_its_own_tables(tmp_path):
    _box(tmp_path / "box.stl")
    place = hs.Placement((5.0, 0.0, 0.0), hs.Axes("+x", "-y", "-z"), "mm")
    whole = hs.Hull("a", tmp_path / "box.stl", place)
    edge = hs.Hull("a", tmp_path / "box.stl", place, stern_edge_x_m=1.0)
    assert kept.tables_key(edge) != kept.tables_key(whole)
    np.testing.assert_allclose(kept.make_tables(edge).x_m, [1.25, 1.75])  # from the file origin
    with pytest.raises(hs.InvalidDefinition, match="not on the mesh"):
        kept.make_tables(hs.Hull("a", tmp_path / "box.stl", place, stern_edge_x_m=5.0))


def test_an_inward_mesh_and_a_changed_file_are_refused(tmp_path):
    _box(tmp_path / "box.stl", inward=True)
    hull = hs.Hull("a", tmp_path / "box.stl")
    with pytest.raises(hs.InvalidDefinition, match="outward"):
        kept.make_tables(hull)
    _box(tmp_path / "box.stl")
    with pytest.raises(hs.InvalidDefinition, match="changed after"):
        kept.make_tables(hull)


def test_the_command_makes_the_tables_one_time(tmp_path, capsys):
    _box(tmp_path / "box.stl")
    (tmp_path / "boat.py").write_text(CRAFT)
    args = ["hull", str(tmp_path / "boat.py"), "--workers", "1", "--kept", str(tmp_path / "k")]
    assert cli.main([*args, "--json"]) == 0
    first, second = json.loads(capsys.readouterr().out)["hulls"]
    assert (first["read"], second["read"]) == (False, True) and first["key"] == second["key"]
    assert first["volume_m3"] == pytest.approx(L * B * T)
    assert cli.main(args) == 0
    assert "read from the store" in capsys.readouterr().out
