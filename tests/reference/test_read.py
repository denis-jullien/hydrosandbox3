# tests/reference/test_read.py
"""A reference as triangles (design 7.3 of the studio workbench): `hs.reference.read`.

The STL tests write small files by hand. The STEP tests write small files with the kernel and
give names to their items in the text. No test fills the memory: a budget test asks for a fine
deflection of a small made shape and checks that the guard stops it first. The tests with the
marker `cad_slow` read the MiniPOC and the kitefoil STEP files: run them under a memory cap
(`systemd-run --user --scope -q -p MemoryMax=4G -p MemorySwapMax=0 ...`).
"""

import contextlib
import ctypes
import importlib
import os
import re
import shutil
import struct
import subprocess
import sys
import tracemalloc
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import numpy as np
import pytest

import hydrosandbox as hs
from hydrosandbox.cad import AxesMap, kernel
from hydrosandbox.cli import main
from hydrosandbox.errors import HsError, OverBudget
from hydrosandbox.reference import Reference, ReferenceSpec, read, reader, stl
from hydrosandbox.store import Store

ROOT = Path(__file__).resolve().parents[2]
MINIPOC = ROOT / "vessels" / "minipoc" / "minipoc.yaml"
MINIPOC_CAD = AxesMap(forward="+x", starboard="-y", down="-z", origin=(850.0, 0.0, 0.0))
KITEFOIL = ROOT / "vessels" / "kitefoil" / "assets" / "V05_final_view_003_clean2.STEP"
SAME = AxesMap(forward="+x", starboard="+y", down="+z", origin=(0.0, 0.0, 0.0))

ONE = [((850.0, -100.0, -200.0), (860.0, -100.0, -200.0), (850.0, -110.0, -200.0))]
TWO = [((0.0, 0.0, 0.0), (1.0, 0.0, 0.0), (0.0, 1.0, 0.0)),
       ((1.0, 0.0, 0.0), (1.0, 1.0, 0.0), (0.0, 1.0, 0.0))]   # share the edge (1,0,0)-(0,1,0)


def _spec(path, *, unit="m", axes=SAME, deflection_m=None, name="ref"):
    return ReferenceSpec(name, Path(path), unit, axes, True, {}, deflection_m)


def _text_stl(path, triangles, name="plate"):
    lines = [f"solid {name}".rstrip()]
    for triangle in triangles:
        lines += ["  facet normal 0 0 1", "    outer loop"]
        lines += [f"      vertex {x!r} {y!r} {z!r}" for x, y, z in triangle]
        lines += ["    endloop", "  endfacet"]
    lines.append(f"endsolid {name}".rstrip())
    path.write_text("\n".join(lines) + "\n")
    return path


def _binary_stl(path, triangles, header=b"made by hand", count=None):
    data = header.ljust(80, b" ")[:80] + struct.pack("<I", len(triangles) if count is None
                                                    else count)
    for triangle in triangles:
        data += struct.pack("<12fH", 0.0, 0.0, 1.0, *(v for p in triangle for v in p), 0)
    path.write_bytes(data)
    return path


def _of(ref, name):
    """The range of the triangles of the group `name` (a slice of `ref.triangles`)."""
    group = next(g for g in ref.groups if g.name == name)
    return slice(group.first, group.first + group.count)


# STL


def test_an_stl_in_millimetres_with_axes_lands_in_body_axes(tmp_path):
    # one triangle at file (850, -100, -200) mm, (860, -100, -200), (850, -110, -200); axes minipoc_cad
    ref = read(_spec(_text_stl(tmp_path / "t.stl", ONE), unit="mm", axes=MINIPOC_CAD))
    np.testing.assert_allclose(ref.points[0], [0.0, 0.1, 0.2], atol=1e-12)
    np.testing.assert_allclose(ref.points[ref.triangles[0]],
                               [[0.0, 0.1, 0.2], [0.01, 0.1, 0.2], [0.0, 0.11, 0.2]], atol=1e-12)
    assert isinstance(ref, Reference) and ref.name == "ref" and ref.deflection_m is None
    assert ref.points.dtype == np.float64 and ref.triangles.dtype == np.int64
    assert ref.group.dtype == np.int32 and ref.group.tolist() == [0]
    for array in (ref.points, ref.triangles, ref.group):
        assert not array.flags.writeable


def test_text_and_binary_stl_give_the_same_reference(tmp_path):
    text = read(_spec(_text_stl(tmp_path / "a.stl", TWO, name="hull top"), unit="mm"))
    # A binary STL can start with the word "solid": the size rule decides.
    binary = read(_spec(_binary_stl(tmp_path / "b.stl", TWO, header=b"solid hull top"),
                        unit="mm"))
    np.testing.assert_array_equal(text.points, binary.points)
    np.testing.assert_array_equal(text.triangles, binary.triangles)
    np.testing.assert_array_equal(text.group, binary.group)
    # One group: the solid name of a text STL, else the stem of the file.
    assert [(g.name, g.first, g.count) for g in text.groups] == [("hull top", 0, 2)]
    assert [(g.name, g.first, g.count) for g in binary.groups] == [("b", 0, 2)]
    group = text.groups[0]
    assert group.layer == () and group.colour is None and group.visible
    unnamed = tmp_path / "unnamed.stl"
    unnamed.write_text(_text_stl(tmp_path / "x.stl", TWO, name="").read_text())
    assert [g.name for g in read(_spec(unnamed)).groups] == ["unnamed"]


def test_welded_vertices(tmp_path):
    # 2 triangles that share an edge: 4 points
    for path in (_text_stl(tmp_path / "t.stl", TWO), _binary_stl(tmp_path / "b.stl", TWO)):
        ref = read(_spec(path))
        assert ref.points.shape == (4, 3) and ref.triangles.shape == (2, 3)
        shared = set(ref.triangles[0].tolist()) & set(ref.triangles[1].tolist())
        assert len(shared) == 2
        np.testing.assert_array_equal(ref.points[ref.triangles], np.array(TWO))
    # Equal values written in two forms are one point.
    path = tmp_path / "forms.stl"
    path.write_text(_text_stl(tmp_path / "t.stl", TWO).read_text().replace(
        "vertex 1.0 0.0 0.0", "vertex 1 0e0 0.000", 1))
    assert read(_spec(path)).points.shape == (4, 3)


def _cut_short(path):
    text = _text_stl(path, TWO).read_text()
    path.write_text(text[:text.rindex("endloop")])


def _no_triangle_text(path):
    path.write_text("solid empty\nendsolid empty\n")


def _no_triangle_binary(path):
    _binary_stl(path, [])


def _nan(path):
    _text_stl(path, [((0.0, 0.0, 0.0), (float("nan"), 0.0, 0.0), (0.0, 1.0, 0.0))])


def _wrong_size(path):
    _binary_stl(path, TWO, count=3)


@pytest.mark.parametrize(("make", "words"), [
    (_cut_short, "cut short"),
    (_no_triangle_text, "no triangle"),
    (_no_triangle_binary, "no triangle"),
    (_nan, "not a finite number"),
    (_wrong_size, "neither a text STL"),
], ids=["cut short", "no triangle (text)", "no triangle (binary)", "nan", "binary size"])
def test_a_wrong_stl_is_an_error_with_its_path(tmp_path, make, words):
    # cut short; no triangle; a NaN: HsError, data["file"]
    path = tmp_path / "wrong.stl"
    make(path)
    with pytest.raises(HsError) as error:
        read(_spec(path))
    assert error.value.data["file"] == str(path)
    assert str(path) in error.value.message and words in error.value.message


def test_a_text_stl_error_gives_its_line(tmp_path):
    path = _text_stl(tmp_path / "t.stl", TWO)
    path.write_text(path.read_text().replace("vertex 1.0 1.0 0.0", "vertex 1.0 one 0.0"))
    with pytest.raises(HsError) as error:
        read(_spec(path))
    assert error.value.data["line"] == 12 and "'one'" in error.value.message


@pytest.mark.parametrize("write", [_text_stl, _binary_stl], ids=["text", "binary"])
def test_over_the_budget_is_refused_before_arrays(tmp_path, monkeypatch, write):
    # budget=1 on a 2-triangle file: OverBudget, count == 2
    path = write(tmp_path / "t.stl", TWO)

    def no_arrays(*args, **kwargs):
        raise AssertionError("the arrays were made")

    monkeypatch.setattr(stl, "_text_vertices", no_arrays)
    monkeypatch.setattr(stl, "_binary_vertices", no_arrays)
    with pytest.raises(OverBudget) as error:
        read(_spec(path), budget=1)
    assert error.value.data == {"count": 2, "budget": 1, "file": str(path), "estimated": False}
    assert "budget" in error.value.message and "smaller" in error.value.message
    assert hs.OverBudget is OverBudget


def test_a_kept_reference_is_not_read_again(tmp_path, monkeypatch):
    path = _text_stl(tmp_path / "t.stl", ONE)
    spec = _spec(path, unit="mm", axes=MINIPOC_CAD)
    first = read(spec, store=Store(tmp_path / "kept"))
    assert len(list((tmp_path / "kept" / "reference").glob("*.npz"))) == 1

    def no_read(*args, **kwargs):
        raise AssertionError("the file was read again")

    monkeypatch.setattr(stl, "read", no_read)
    again = read(_spec(path, unit="mm", axes=MINIPOC_CAD, name="other"),
                 store=Store(tmp_path / "kept"))  # a new store: from the disk
    assert again.name == "other"
    np.testing.assert_array_equal(again.points, first.points)
    np.testing.assert_array_equal(again.triangles, first.triangles)
    np.testing.assert_array_equal(again.group, first.group)
    assert again.groups == first.groups and again.notes == first.notes
    assert again.points.dtype == np.float64 and again.group.dtype == np.int32
    assert not again.points.flags.writeable
    # Another budget or another axes map is another key: the file is read.
    with pytest.raises(AssertionError, match="read again"):
        read(spec, budget=10, store=Store(tmp_path / "kept"))
    with pytest.raises(AssertionError, match="read again"):
        read(_spec(path, unit="mm", axes=SAME), store=Store(tmp_path / "kept"))


def test_kept_gives_the_reference_of_a_read_with_no_read_of_the_file(tmp_path, monkeypatch):
    spec = _spec(_text_stl(tmp_path / "t.stl", TWO), unit="mm", axes=MINIPOC_CAD)
    store = Store(tmp_path / "kept")
    ref = read(spec, store=store)
    assert ref.key == hs.reference.key(spec, hs.reference.BUDGET)
    monkeypatch.setattr(stl, "read", lambda *args: pytest.fail("the file was read again"))
    again = hs.reference.kept("other", str(ref.key), Store(tmp_path / "kept"))  # from the disk
    assert again is not None and again.name == "other" and again.key == ref.key
    np.testing.assert_array_equal(again.points, ref.points)
    np.testing.assert_array_equal(again.triangles, ref.triangles)
    np.testing.assert_array_equal(again.group, ref.group)
    assert again.groups == ref.groups and again.notes == ref.notes
    assert again.deflection_m == ref.deflection_m
    assert hs.reference.kept("ref", "0123456789abcdef", store) is None


def test_a_changed_file_is_read_again(tmp_path):
    path = _text_stl(tmp_path / "t.stl", TWO)
    store = Store(tmp_path / "kept")
    first = read(_spec(path), store=store)
    moved = [tuple((x + 5.0, y, z) for x, y, z in triangle) for triangle in TWO]
    _text_stl(path, moved)
    second = read(_spec(path), store=store)
    np.testing.assert_allclose(second.points - first.points, [[5.0, 0.0, 0.0]] * 4)


def test_a_missing_file_a_3dm_and_another_kind_are_errors(tmp_path):
    with pytest.raises(HsError, match="no file") as error:
        read(_spec(tmp_path / "none.stl"))
    assert error.value.data["file"] == str(tmp_path / "none.stl")
    rhino = tmp_path / "boat.3dm"
    rhino.write_bytes(b"3D Geometry File Format")
    with pytest.raises(HsError, match="cannot read it") as error:
        read(_spec(rhino))
    assert error.value.data["file"] == str(rhino)
    other = tmp_path / "boat.obj"
    other.write_text("v 0 0 0\n")
    with pytest.raises(HsError, match=r"\.obj"):
        read(_spec(other))
    with pytest.raises(HsError, match="budget"):
        read(_spec(_text_stl(tmp_path / "t.stl", TWO)), budget=0)


def test_a_text_stl_in_capitals_is_read(tmp_path):
    path = tmp_path / "caps.stl"
    path.write_text(_text_stl(tmp_path / "t.stl", TWO, name="HULL").read_text().upper())
    ref = read(_spec(path))
    assert ref.points.shape == (4, 3) and [g.name for g in ref.groups] == ["HULL"]


def test_the_version_and_the_rules_of_the_kernel_are_in_the_key(tmp_path, monkeypatch):
    spec = _spec(_text_stl(tmp_path / "t.stl", TWO))
    first = reader.key(spec, reader.BUDGET)
    for module, name, value in ((reader, "VERSION", reader.VERSION + 1),
                                (kernel, "DEFLECTION_OF_SIZE", 1e-3),
                                (kernel, "ANGULAR_DEFLECTION_RAD", 0.2)):
        with monkeypatch.context() as patch:
            patch.setattr(module, name, value)
            assert reader.key(spec, reader.BUDGET) != first, name
    assert reader.key(spec, reader.BUDGET) == first


def _grid_triangles(count):
    """`count` triangles of a grid of 225 x 225 points (each inner point in 6 triangles)."""
    side = 225
    xs, ys = np.meshgrid(np.arange(side, dtype=np.float32), np.arange(side, dtype=np.float32),
                         indexing="ij")
    grid = np.stack([xs, ys, np.sin(0.1 * xs) * 0.01 * ys], axis=-1).astype(np.float32)
    a, b = grid[:-1, :-1].reshape(-1, 3), grid[1:, :-1].reshape(-1, 3)
    c, d = grid[1:, 1:].reshape(-1, 3), grid[:-1, 1:].reshape(-1, 3)
    return np.concatenate([np.stack([a, b, c], 1), np.stack([a, c, d], 1)])[:count]


@pytest.mark.parametrize("kind", ["binary", "text"])
def test_the_stl_readers_need_under_250_bytes_for_each_triangle(tmp_path, kind):
    # Measured 2026-11-29 with `read` (tracemalloc counts the numpy buffers): 120 B for each
    # triangle of a binary STL, 156 B of a text STL (the arrays of the result included).
    count = 100_000
    corners = _grid_triangles(count)
    path = tmp_path / f"{kind}.stl"
    if kind == "binary":
        records = np.zeros(count, dtype=stl._BINARY)
        records["corners"] = corners
        path.write_bytes(b"grid".ljust(80) + struct.pack("<I", count) + records.tobytes())
    else:
        rows = corners.astype(np.float64).reshape(count, 9)
        facet = ("facet normal 0 0 1\nouter loop\nvertex %r %r %r\nvertex %r %r %r\n"
                 "vertex %r %r %r\nendloop\nendfacet\n")
        path.write_text("solid grid\n" + "".join(facet % tuple(row) for row in rows.tolist())
                        + "endsolid grid\n")
    tracemalloc.start()
    try:
        base = tracemalloc.get_traced_memory()[0]
        ref = read(_spec(path, unit="mm"))
        peak = tracemalloc.get_traced_memory()[1] - base
    finally:
        tracemalloc.stop()
    assert len(ref.triangles) == count
    assert len(ref.points) == len(np.unique(corners.reshape(-1, 3), axis=0))
    assert peak / count < 250, f"{peak / count:.0f} B for each triangle"


# STEP files made by the kernel


@contextlib.contextmanager
def _quiet_stdout():
    """The STEP writer of OpenCASCADE prints its statistics to the C stdout: send file
    descriptor 1 to /dev/null, and flush the C buffer before it comes back (as tests/cad)."""
    sys.stdout.flush()
    saved = os.dup(1)
    with open(os.devnull, "wb") as null:
        os.dup2(null.fileno(), 1)
        try:
            yield
        finally:
            ctypes.CDLL(None).fflush(None)
            os.dup2(saved, 1)
            os.close(saved)


def _ocp() -> Any:
    pytest.importorskip("OCP")
    return SimpleNamespace(**{name: importlib.import_module(f"OCP.{name}") for name in (
        "BRep", "BRepBuilderAPI", "BRepPrimAPI", "IFSelect", "Interface", "STEPControl", "TopoDS",
        "gp")})


def _write_step(path, shapes, *, assembly=True):
    """Write the shapes as one compound in millimetres. `assembly=False`: one representation
    that lists the shapes as its items, in this order."""
    ocp = _ocp()
    builder = ocp.BRep.BRep_Builder()
    compound = ocp.TopoDS.TopoDS_Compound()
    builder.MakeCompound(compound)
    for shape in shapes:
        builder.Add(compound, shape)
    static = ocp.Interface.Interface_Static
    writer = ocp.STEPControl.STEPControl_Writer()
    static.SetCVal_s("write.step.unit", "MM")
    before = static.IVal_s("write.step.assembly")
    static.SetIVal_s("write.step.assembly", 2 if assembly else 0)
    try:
        with _quiet_stdout():
            assert writer.Transfer(compound, ocp.STEPControl.STEPControl_AsIs) == (
                ocp.IFSelect.IFSelect_RetDone)
            assert writer.Write(str(path)) == ocp.IFSelect.IFSelect_RetDone
    finally:
        static.SetIVal_s("write.step.assembly", before)
    return path


def _box(corner_mm, size_mm):
    ocp = _ocp()
    return ocp.BRepPrimAPI.BRepPrimAPI_MakeBox(ocp.gp.gp_Pnt(*corner_mm), *size_mm).Shape()


def _plate(z_mm):
    """An open shell of one face, 40 x 30 mm, at z = z_mm."""
    ocp = _ocp()
    polygon = ocp.BRepBuilderAPI.BRepBuilderAPI_MakePolygon(
        ocp.gp.gp_Pnt(0, 0, z_mm), ocp.gp.gp_Pnt(40, 0, z_mm), ocp.gp.gp_Pnt(40, 30, z_mm),
        ocp.gp.gp_Pnt(0, 30, z_mm), True)
    face = ocp.BRepBuilderAPI.BRepBuilderAPI_MakeFace(polygon.Wire(), True).Face()
    builder = ocp.BRep.BRep_Builder()
    shell = ocp.TopoDS.TopoDS_Shell()
    builder.MakeShell(shell)
    builder.Add(shell, face)
    return shell


@pytest.fixture(scope="module")
def small_steps(tmp_path_factory):
    """Two STEP files in millimetres of two plates (z = 100 and 200 mm), then a box solid
    (100 x 50 x 20 mm at the origin), in this order in the text: `named.stp` with the items
    named "Plate", "Plate" and "Block", `unnamed.stp` with the names of the writer (empty)."""
    folder = tmp_path_factory.mktemp("small")
    unnamed = _write_step(folder / "unnamed.stp",
                          [_plate(100.0), _plate(200.0), _box((0, 0, 0), (100.0, 50.0, 20.0))])
    text = unnamed.read_text()
    text = re.sub(r"SHELL_BASED_SURFACE_MODEL\(''", "SHELL_BASED_SURFACE_MODEL('Plate'", text)
    text = re.sub(r"MANIFOLD_SOLID_BREP\(''", "MANIFOLD_SOLID_BREP('Block'", text)
    assert text.index("'Plate'") < text.index("'Block'") and text.count("'Plate'") == 2
    named = folder / "named.stp"
    named.write_text(text)
    return SimpleNamespace(named=named, unnamed=unnamed)


def test_a_small_step_gives_named_groups_in_body_axes(small_steps):
    ref = read(_spec(small_steps.named, unit="mm", axes=MINIPOC_CAD, deflection_m=1e-3))
    assert [g.name for g in ref.groups] == ["Block", "Plate", "Plate#2"]
    assert ref.notes == () and ref.deflection_m == 1e-3
    assert [(g.count, g.faces, g.faces_with_no_triangles) for g in ref.groups] == [
        (12, 6, 0), (2, 1, 0), (2, 1, 0)]
    assert [g.first for g in ref.groups] == [0, 12, 14]
    assert ref.group.tolist() == [0] * 12 + [1] * 2 + [2] * 2
    # The order by geometry: file z up is body z down; file x 850 mm is body x 0.
    box = ref.points[np.unique(ref.triangles[_of(ref, "Block")])]
    np.testing.assert_allclose(box.min(axis=0), [-0.85, -0.05, -0.02], atol=1e-9)
    np.testing.assert_allclose(box.max(axis=0), [-0.75, 0.0, 0.0], atol=1e-9)
    for name, z_m in (("Plate", -0.1), ("Plate#2", -0.2)):
        plate = ref.points[np.unique(ref.triangles[_of(ref, name)])]
        np.testing.assert_allclose(plate[:, 2], z_m, atol=1e-9)


def test_shapes_with_no_name_get_shape_names_and_a_note(small_steps):
    ref = read(_spec(small_steps.unnamed, unit="mm", deflection_m=1e-3))
    assert [g.name for g in ref.groups] == ["shape_1", "shape_2", "shape_3"]
    assert ref.notes == ("3 of 3 shapes have no name in the file: shape_1, shape_2, shape_3",)


def test_the_names_come_from_the_kernel_not_from_the_order_of_the_ids(tmp_path):
    # Two solids in one representation; the text lists them as items in the opposite order of
    # their entity ids (as the kitefoil file does): the kernel follows the items.
    path = _write_step(tmp_path / "two.stp", [_box((0, 0, 0), (10.0, 10.0, 10.0)),
                                              _box((100, 0, 0), (10.0, 10.0, 10.0))],
                       assembly=False)
    text = path.read_text()
    solids = re.findall(r"#(\d+) = MANIFOLD_SOLID_BREP\(''", text)
    assert len(solids) == 2 and int(solids[0]) < int(solids[1])
    low, high = solids
    assert text.count(f"#{low},#{high})") == 1
    text = text.replace(f"#{low},#{high})", f"#{high},#{low})")
    text = text.replace(f"#{low} = MANIFOLD_SOLID_BREP(''", f"#{low} = MANIFOLD_SOLID_BREP('Near'")
    text = text.replace(f"#{high} = MANIFOLD_SOLID_BREP(''",
                        f"#{high} = MANIFOLD_SOLID_BREP('Far'")
    path.write_text(text)
    ref = read(_spec(path, unit="mm", deflection_m=1e-3))
    assert [g.name for g in ref.groups] == ["Far", "Near"]
    for name, x_m in (("Far", 0.1), ("Near", 0.0)):
        solid = ref.points[np.unique(ref.triangles[_of(ref, name)])]
        np.testing.assert_allclose(solid[:, 0].min(), x_m, atol=1e-9)


def test_the_default_deflection_comes_from_the_size_of_the_shapes(small_steps):
    # The box of the shapes: 100 x 50 x 200 mm, so 5e-4 * 0.2 m.
    ref = read(_spec(small_steps.named, unit="mm"))
    assert ref.deflection_m == pytest.approx(1e-4, rel=1e-4)
    made = kernel.triangles(str(small_steps.named), None, 0.1, 100, "test")
    assert made.deflection_m == ref.deflection_m and made.size_m == pytest.approx(0.2, rel=1e-4)


def test_a_deflection_far_under_the_size_is_a_unit_fault(small_steps):
    with pytest.raises(HsError, match="unit fault") as error:
        read(_spec(small_steps.named, unit="mm", deflection_m=1e-7))  # under 1e-6 * 0.2 m
    assert error.value.data["file"] == str(small_steps.named)
    assert error.value.data["deflection_m"] == 1e-7
    assert error.value.data["smallest_deflection_m"] == pytest.approx(2e-7, rel=1e-4)
    for wrong in (0.0, -1e-3, float("nan")):
        with pytest.raises(HsError, match="finite number over 0"):
            read(_spec(small_steps.named, unit="mm", deflection_m=wrong))


def test_a_step_over_the_budget_stops_at_the_first_shape_that_passes(small_steps):
    # At the default deflection or coarser, the real counts: 12 (Block), then 2 and 2.
    path = small_steps.named
    with pytest.raises(OverBudget) as error:
        read(_spec(path, unit="mm", deflection_m=1e-3), budget=13)
    assert error.value.data == {"count": 14, "budget": 13, "file": str(path),
                                "estimated": False, "deflection_m": 1e-3}
    with pytest.raises(OverBudget):
        kernel.triangles(str(path), 1e-3, 0.1, 11, "test")
    made = kernel.triangles(str(path), 1e-3, 0.1, 16, "test")
    assert [(s.name, len(s.triangles), s.faces) for s in made.shapes] == [
        ("Block", 12, 6), ("Plate", 2, 1), ("Plate", 2, 1)]


def test_faces_with_no_triangles_are_counted_and_noted(small_steps, monkeypatch):
    made = kernel.triangles(str(small_steps.named), 1e-3, 0.1, 100, "test")
    first = made.shapes[0]
    lacking = kernel.ShapeTriangles(first.name, first.points, first.triangles, 7, 1,
                                    first.deflection_m)
    monkeypatch.setattr(kernel, "triangles", lambda *args: kernel.FileTriangles(
        (lacking, *made.shapes[1:]), made.deflection_m, made.size_m))
    ref = read(_spec(small_steps.named, unit="mm", deflection_m=1e-3))
    assert (ref.groups[0].faces, ref.groups[0].faces_with_no_triangles) == (7, 1)
    assert ref.notes == ("group Block: 1 of 7 faces gave no triangles at a deflection of 1 mm",)


def test_geometry_with_no_end_is_refused():
    ocp = _ocp()
    plane = ocp.gp.gp_Pln(ocp.gp.gp_Pnt(0, 0, 0), ocp.gp.gp_Dir(0, 0, 1))
    face = ocp.BRepBuilderAPI.BRepBuilderAPI_MakeFace(plane).Face()  # its natural bounds
    with pytest.raises(HsError, match="no end") as error:
        kernel._size_m(kernel._ocp("test"), [face], ["Ground"], "plane.stp", "test")
    assert error.value.data["shape"] == 1 and error.value.data["name"] == "Ground"


@pytest.fixture(scope="module")
def sphere(tmp_path_factory):
    """A STEP file of one sphere of radius 100 mm: one face. Its default deflection is
    5e-4 * 0.2 m = 1e-4 m."""
    ocp = _ocp()
    shape = ocp.BRepPrimAPI.BRepPrimAPI_MakeSphere(100.0).Shape()
    return _write_step(tmp_path_factory.mktemp("sphere") / "sphere.stp", [shape])


SPHERE_AT_ONE_MICROMETRE = """\
import resource, sys, time
from pathlib import Path
from hydrosandbox.cad import AxesMap
from hydrosandbox.errors import OverBudget
from hydrosandbox.cad import kernel
from hydrosandbox.reference import ReferenceSpec, read
kernel._ocp("test")  # the libraries of the kernel are loaded before the measure
spec = ReferenceSpec("s", Path(sys.argv[1]), "mm", AxesMap("+x", "+y", "+z", (0, 0, 0)), True,
                     {}, 1e-6)
before = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
start = time.perf_counter()
data = {}
try:
    read(spec)
except OverBudget as error:
    data = error.data
grown = (resource.getrusage(resource.RUSAGE_SELF).ru_maxrss - before) / 1024
print(time.perf_counter() - start, grown, data["estimated"], data["count"], data["face_budget"],
      data["group"], data["finest_deflection_m"])
"""


def test_one_face_too_fine_is_refused_by_the_estimate_before_its_mesh(sphere):
    # The review of Task 6 read this file at 1e-6 m: the mesher went over a cap of 4 GB. The
    # guard makes it at 1e-4 m (about 10 000 triangles) and stops. In a new process, so that its
    # peak memory is its own.
    out = subprocess.run([sys.executable, "-c", SPHERE_AT_ONE_MICROMETRE, str(sphere)],
                         check=True, capture_output=True, text=True).stdout.split()
    seconds, grown_mb = float(out[0]), float(out[1])
    assert out[2] == "True" and out[4] == "500000" and out[5] == "shape_1", out
    assert 1_000_000 < int(out[3]) < 2_000_000       # 1.5 * about 10 000 * 100
    assert seconds < 5.0 and grown_mb < 200.0, (seconds, grown_mb)
    assert 2e-6 < float(out[6]) < 4e-6               # the finest deflection that the face allows


def test_the_estimate_allows_a_finer_sphere_and_is_above_its_count(sphere):
    coarse = read(_spec(sphere, unit="mm"))
    assert coarse.deflection_m == pytest.approx(1e-4, rel=1e-3)
    assert coarse.deflection_m is not None
    estimate = kernel.estimated_count(len(coarse.triangles), coarse.deflection_m, 3e-5)
    fine = read(_spec(sphere, unit="mm", deflection_m=3e-5))
    assert len(coarse.triangles) < len(fine.triangles) < estimate
    # The estimate of the file against a small budget: refused before the fine mesh, with the
    # finest deflection that this budget allows; that deflection is read.
    with pytest.raises(OverBudget, match="an estimate") as error:
        read(_spec(sphere, unit="mm", deflection_m=3e-5), budget=40_000)
    data = error.value.data
    assert data["estimated"] and data["count"] == round(estimate) and "face_budget" not in data
    finest = data["finest_deflection_m"]
    assert isinstance(finest, float) and 3e-5 < finest < 1e-4
    allowed = read(_spec(sphere, unit="mm", deflection_m=finest * 1.001), budget=40_000)
    assert len(allowed.triangles) <= 40_000


def _counting_mesher(monkeypatch):
    """Replace `kernel._mesh` with a wrapper that keeps each shape it makes, in order."""
    made: list[Any] = []
    original = kernel._mesh

    def mesh(ocp, shape, deflection_m, angular_rad):
        made.append(shape)
        return original(ocp, shape, deflection_m, angular_rad)

    monkeypatch.setattr(kernel, "_mesh", mesh)
    return made


def _has_triangles(shape):
    ocp = kernel._ocp("test")
    explorer = ocp.TopExp.TopExp_Explorer(shape, ocp.TopAbs.TopAbs_FACE)
    while explorer.More():
        face = ocp.TopoDS.TopoDS.Face(explorer.Current())
        if ocp.BRep.BRep_Tool.Triangulation_s(face, ocp.TopLoc.TopLoc_Location()) is not None:
            return True
        explorer.Next()
    return False


def test_the_estimate_pass_stops_at_the_first_shape_that_passes_the_budget(tmp_path,
                                                                           monkeypatch):
    # The re-review of fix 1 made 2000 spheres: all were made at the default before the
    # refusal (68 s, 789 MB). Here 40 spheres of radius 10 mm, 30 mm apart; each one has n
    # triangles at the default, and its estimate at 0.9 of the default is 1.5 n / 0.9.
    ocp = _ocp()
    spheres = [ocp.BRepPrimAPI.BRepPrimAPI_MakeSphere(ocp.gp.gp_Pnt(30.0 * k, 0.0, 0.0),
                                                      10.0).Shape() for k in range(40)]
    path = _write_step(tmp_path / "spheres.stp", spheres, assembly=False)
    default = read(_spec(path, unit="mm"))
    assert default.deflection_m is not None
    n = default.groups[0].count
    assert len(default.groups) == 40 and all(g.count == n for g in default.groups)
    made = _counting_mesher(monkeypatch)
    with pytest.raises(OverBudget) as error:
        read(_spec(path, unit="mm", deflection_m=0.9 * default.deflection_m),
             budget=round(4.5 * n))   # 1.67 n, 3.33 n, 5 n: the third shape passes
    assert len(made) == 3
    assert not any(_has_triangles(shape) for shape in made)  # each one cleaned
    data = error.value.data
    assert (data["complete"], data["shapes_counted"], data["shapes"]) == (False, 3, 40)
    assert "at least" in error.value.message and "not read to its end" in error.value.message
    finest = data["finest_deflection_m"]
    assert isinstance(finest, float) and finest > 0.9 * default.deflection_m


def test_a_shape_with_a_face_with_no_triangles_at_the_default_is_not_made_finer(
        small_steps, monkeypatch):
    # No face of a made file fails in the mesher, so the mesher is made to lose face 1 of the
    # box (the only solid) at the default deflection, 1e-4 m.
    original = kernel._mesh

    def lossy(ocp, shape, deflection_m, angular_rad):
        faces, count, empty = original(ocp, shape, deflection_m, angular_rad)
        if shape.ShapeType() == ocp.TopAbs.TopAbs_SOLID and deflection_m > 9e-5:
            face, mesh, location = faces[0]
            faces = [(face, None, location), *faces[1:]]
            return faces, count - mesh.NbTriangles(), empty + 1
        return faces, count, empty

    monkeypatch.setattr(kernel, "_mesh", lossy)
    made = kernel.triangles(str(small_steps.named), 1e-5, 0.1, 1000, "test")
    assert [(s.name, s.deflection_m, s.faces_with_no_triangles) for s in made.shapes] == [
        ("Block", pytest.approx(1e-4, rel=1e-3), 1), ("Plate", 1e-5, 0), ("Plate", 1e-5, 0)]
    ref = read(_spec(small_steps.named, unit="mm", deflection_m=1e-5))
    assert ref.groups[0].faces_with_no_triangles == 1
    assert ref.notes == (("group Block: 1 of 6 faces gave no triangles at a deflection of "
                          "0.1 mm (the default), so the group was made at that deflection, not "
                          "at 0.01 mm"),)


def test_shell_names_come_from_their_surface_model_by_identity(tmp_path):
    # Two plates, each a surface model of one shell, in one representation that lists them in
    # the opposite order of their ids. The shell entities are named 'NONE' (as some exporters
    # do): that name is never taken.
    path = _write_step(tmp_path / "plates.stp", [_plate(100.0), _plate(200.0)], assembly=False)
    text = path.read_text()
    models = re.findall(r"#(\d+) = SHELL_BASED_SURFACE_MODEL\(''", text)
    assert len(models) == 2 and int(models[0]) < int(models[1])
    low, high = models
    assert text.count(f"#{low},#{high})") == 1
    text = text.replace(f"#{low},#{high})", f"#{high},#{low})")
    text = text.replace(f"#{low} = SHELL_BASED_SURFACE_MODEL(''",
                        f"#{low} = SHELL_BASED_SURFACE_MODEL('Low'")
    text = text.replace(f"#{high} = SHELL_BASED_SURFACE_MODEL(''",
                        f"#{high} = SHELL_BASED_SURFACE_MODEL('High'")
    text = text.replace("OPEN_SHELL(''", "OPEN_SHELL('NONE'")
    path.write_text(text)
    ref = read(_spec(path, unit="mm", deflection_m=1e-3))
    assert [g.name for g in ref.groups] == ["High", "Low"] and ref.notes == ()
    for name, z_mm in (("High", 200.0), ("Low", 100.0)):
        plate = ref.points[np.unique(ref.triangles[_of(ref, name)])]
        np.testing.assert_allclose(plate[:, 2], z_mm / 1000.0, atol=1e-9)


def test_the_floor_message_gives_two_numbers_that_differ(sphere):
    # The size of the sphere is a little over 0.2 m, so its floor is a little over 2e-7 m.
    with pytest.raises(HsError, match="unit fault") as error:
        kernel.triangles(str(sphere), 2e-7, 0.1, 100, "test")
    found = re.search(r"the deflection (\S+) m of .* is under (\S+) m", error.value.message)
    assert found is not None and found[1] != found[2], error.value.message


# The MiniPOC and the kitefoil STEP files

MINIPOC_DEFAULT_M = 1.0245e-3
MINIPOC_COUNT = 839_416
MINIPOC_LARGEST_FACE = 53_874
"""Measured 2026-11-29 at the default deflection: the deflection, the count of the file and the
count of its largest face (the one face of StrutStbd)."""


def test_the_estimate_accepts_the_minipoc_at_a_quarter_millimetre():
    budget = reader.BUDGET
    assert kernel.estimated_count(MINIPOC_COUNT, MINIPOC_DEFAULT_M, 0.25e-3) < budget
    assert kernel.estimated_count(MINIPOC_LARGEST_FACE, MINIPOC_DEFAULT_M,
                                  0.25e-3) < kernel.FACE_BUDGET
    assert kernel.estimated_count(MINIPOC_COUNT, MINIPOC_DEFAULT_M, 0.2e-3) > budget


def _minipoc_spec(name):
    craft = hs.craft.load(MINIPOC, costly="kept")
    return next(spec for spec in craft.references if spec.name == name)


@pytest.mark.cad_slow
def test_the_minipoc_step():
    ref = read(_minipoc_spec("lifting_surfaces"))
    assert 500_000 <= len(ref.triangles) <= 1_500_000        # 839 416 measured; a unit fault fails this
    assert [g.name for g in ref.groups] == ["shell_1", "StrutPort", "StrutStbd", "WingIBPort", "WingIBStbd",
        "WingOBPort", "WingOBStbd", "AftElevatorStbd", "AftStrut", "AftElevatorPort", "AftStrut#2",
        "AftElevatorPort#2", "AftElevatorStbd#2"]
    wing = ref.points[np.unique(ref.triangles[_of(ref, "WingOBStbd")])]
    assert 0.32 < wing[:, 1].min() and wing[:, 1].max() < 0.54 and 0.41 < wing[:, 2].min() < 0.44   # starboard, below
    assert ref.deflection_m == pytest.approx(MINIPOC_DEFAULT_M, rel=1e-3)
    assert len(ref.triangles) == MINIPOC_COUNT
    assert ref.notes == () and all(g.faces_with_no_triangles == 0 for g in ref.groups)


@pytest.mark.cad_slow
def test_the_minipoc_step_at_a_quarter_millimetre():
    ref = read(replace(_minipoc_spec("lifting_surfaces"), deflection_m=0.25e-3))
    estimate = kernel.estimated_count(MINIPOC_COUNT, MINIPOC_DEFAULT_M, 0.25e-3)
    assert 1_000_000 <= len(ref.triangles) <= 1_200_000 < estimate


@pytest.mark.cad_slow
def test_the_kitefoil_names_are_in_the_order_of_the_kernel():
    # The text gives the ids in the order [2], [1], Sweep-Körper, [3]; the kernel gives the
    # shapes in the order of the items of the representation. The file writes the ö of the
    # sweep as \X2\00f6\X0\.
    ref = read(_spec(KITEFOIL, unit="mm"))
    assert [g.name for g in ref.groups] == [
        "Skin mit Leitprofilen[1]", "Skin mit Leitprofilen[2]", "Skin mit Leitprofilen[3]",
        "Sweep-Körper[1]"]




# Errors placed in the craft file (`hs.craft.reference`)

TWIN = ROOT / "tests" / "craft" / "data" / "twin"


def _craft(tmp_path, file, deflection_mm=None):
    """The twin test craft with one reference `ref` to `file` (millimetres, x forward, y to
    port, z up)."""
    folder = tmp_path / "twin"
    shutil.copytree(TWIN, folder)
    top = folder / "twin.yaml"
    extra = ("\naxes:\n  cad:\n    forward: +x\n    starboard: -y\n    down: -z\n"
             "    origin_m: [0.0, 0.0, 0.0]\n\nreferences:\n  ref:\n"
             f"    file: {file}\n    unit: mm\n    axes: cad\n")
    if deflection_mm is not None:
        extra += f"    deflection_mm: {deflection_mm}\n"
    top.write_text(top.read_text() + extra)
    return top


def _line_of(top, text):
    return top.read_text().splitlines().index(text) + 1


def _placed(top, name, **kwargs):
    with pytest.raises(HsError) as error:
        hs.craft.reference(hs.craft.load(top, costly="kept"), name, **kwargs)
    assert error.value.text is not None
    return error.value


def test_a_fault_of_the_file_is_placed_at_its_file_key(tmp_path):
    stl_path = _text_stl(tmp_path / "plate.stl", TWO)
    stl_path.write_text(stl_path.read_text().replace("endsolid plate\n", ""))
    top = _craft(tmp_path, stl_path)
    error = _placed(top, "ref")
    line = _line_of(top, f"    file: {stl_path}")
    assert (error.data["file"], error.data["line"]) == (str(top), line)
    assert error.data["path"] == ["references", "ref", "file"]
    assert error.data["reference_file"] == str(stl_path)
    assert error.message.startswith(f"{top}:{line}: references.ref.file: STL file {stl_path}: "
                                    "the file is cut short")
    with pytest.raises(HsError, match="no reference 'reff'; did you mean 'ref'"):
        hs.craft.reference(hs.craft.load(top, costly="kept"), "reff")


def test_a_unit_fault_of_the_deflection_is_placed_at_its_key_in_millimetres(tmp_path,
                                                                            small_steps):
    top = _craft(tmp_path, small_steps.named, deflection_mm="0.000001")
    error = _placed(top, "ref")
    line = _line_of(top, "    deflection_mm: 0.000001")
    assert (error.data["line"], error.data["path"]) == (line, ["references", "ref",
                                                                "deflection_mm"])
    # The box of OpenCascade is a little larger than 200 mm: 0.0002001, rounded up.
    assert re.fullmatch(
        rf"{re.escape(str(top))}:{line}: references\.ref\.deflection_mm: deflection_mm 1e-06: "
        r"under (0\.0002\d*) mm, 1e-06 of the size of the shapes of the file \(200(\.\d)? mm\): "
        r"a value that small is a unit fault\. The value is in millimetres: write \1 or more "
        r"\(with no deflection_mm the deflection is 0\.1 mm\)", error.message), error.message


def test_over_the_budget_is_placed_at_the_deflection_or_at_the_entry(tmp_path, sphere):
    top = _craft(tmp_path / "a", sphere, deflection_mm="0.001")
    error = _placed(top, "ref")
    assert isinstance(error, OverBudget)
    line = _line_of(top, "    deflection_mm: 0.001")
    assert (error.data["line"], error.data["path"]) == (line, ["references", "ref",
                                                                "deflection_mm"])
    finest_m = error.data["finest_deflection_m"]
    assert isinstance(finest_m, float)
    finest_mm = finest_m * 1000.0
    assert re.fullmatch(
        rf"{re.escape(str(top))}:{line}: references\.ref\.deflection_mm: deflection_mm 0\.001: "
        r"face 1 of the group shape_1 would have about \d+ triangles, more than the budget of "
        r"500000 for one face \(an estimate from the count at the default deflection, 0\.1 mm\)"
        r"\. Write deflection_mm: (0\.00\d+) or more", error.message)
    written = float(error.message.rsplit("deflection_mm: ", 1)[1].split()[0])
    assert finest_mm <= written < finest_mm * 1.001  # rounded up to 4 digits
    # With no deflection_mm: at the entry.
    top = _craft(tmp_path / "b", _text_stl(tmp_path / "two.stl", TWO))
    error = _placed(top, "ref", budget=1)
    assert isinstance(error, OverBudget)
    assert error.data["path"] == ["references", "ref"]
    assert error.data["line"] == _line_of(top, "  ref:")


def _not_called(*args, **kwargs):
    raise AssertionError("the reader opened a file that is over its size limit")


def test_a_step_or_a_rhino_file_over_its_size_is_refused_before_it_is_read(tmp_path, small_steps,
                                                                          monkeypatch):
    # The limit (a module constant) is made smaller than the file: OverBudget with the size, the
    # limit and what to do, placed at references.<name>.file; no reader is called.
    size_mb = small_steps.named.stat().st_size / 1e6
    monkeypatch.setattr(kernel, "LARGEST_STEP_FILE_MB", size_mb / 2.0)
    monkeypatch.setattr(kernel, "triangles", _not_called)
    top = _craft(tmp_path, small_steps.named)
    error = _placed(top, "ref")
    assert isinstance(error, OverBudget)
    line = _line_of(top, f"    file: {small_steps.named}")
    assert (error.data["line"], error.data["path"]) == (line, ["references", "ref", "file"])
    assert (error.data["size_mb"], error.data["largest_mb"]) == (size_mb, size_mb / 2.0)
    assert error.message == (
        f"{top}:{line}: references.ref.file: {small_steps.named}: the file is {size_mb:.4g} MB, "
        f"over the limit of {size_mb / 2.0:.4g} MB for a STEP file. Make the file smaller: "
        "export only the parts to compare")
    model = tmp_path / "model.3dm"
    model.write_bytes(bytes(1000))
    monkeypatch.setattr(reader, "LARGEST_RHINO_FILE_MB", 999 / 1e6)
    monkeypatch.setattr(reader.rhino_file, "read", _not_called)
    with pytest.raises(OverBudget, match="the file is 0.001 MB, over the limit of 0.000999 MB "
                                         "for a Rhino file"):
        read(_spec(model, unit="mm"))
    monkeypatch.setattr(reader, "LARGEST_RHINO_FILE_MB", 1000 / 1e6)   # at the limit: read
    with pytest.raises(AssertionError, match="the reader opened"):
        read(_spec(model, unit="mm"))
    assert (kernel.LARGEST_STEP_FILE_MB, reader.LARGEST_RHINO_FILE_MB) != (150.0, 500.0)
    monkeypatch.undo()
    assert (kernel.LARGEST_STEP_FILE_MB, reader.LARGEST_RHINO_FILE_MB) == (150.0, 500.0)


def test_hs_references_marks_a_group_with_faces_with_no_triangles(tmp_path, small_steps,
                                                                    monkeypatch, capsys):
    top = _craft(tmp_path, small_steps.named, deflection_mm="1")
    made = kernel.triangles(str(small_steps.named), 1e-3, 0.1, 100, "test")
    first = made.shapes[0]
    lacking = kernel.ShapeTriangles(first.name, first.points, first.triangles, 7, 1,
                                    first.deflection_m)
    monkeypatch.setattr(kernel, "triangles", lambda *args: kernel.FileTriangles(
        (lacking, *made.shapes[1:]), made.deflection_m, made.size_m))
    assert main(["references", str(top)]) == 0
    out = capsys.readouterr().out.splitlines()
    assert "    Block    12  (1 of 7 faces gave no triangles)" in out
    assert "    Plate    2" in out
    assert out[-1] == "  note: group Block: 1 of 7 faces gave no triangles at a deflection of 1 mm"
