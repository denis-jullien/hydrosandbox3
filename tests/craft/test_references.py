# tests/craft/test_references.py
"""The top key `references` (design 7.2 of the studio workbench): a CAD or mesh file of the
whole craft that a workbench shows and measures against. No part is made from it.

The text pass checks the key, the extension of the file and that the file exists; it does not
read the file. The tests use the twin test craft (`tests/craft/data/twin/`) and empty files
with the right extensions.
"""

import shutil
from pathlib import Path
from typing import Any

import numpy as np
import pytest

import hydrosandbox as hs
from hydrosandbox.cad import AxesMap
from hydrosandbox.errors import InvalidCraft
from hydrosandbox.reference import ReferenceSpec

DATA = Path(__file__).resolve().parent / "data" / "twin"
MINIPOC = Path(__file__).resolve().parents[2] / "vessels" / "minipoc" / "minipoc.yaml"

AXES = """
axes:
  cad:                              # x forward from the transom, y to port, z up
    forward: +x
    starboard: -y
    down: -z
    origin_m: [0.85, 0.0, 0.0]
"""

REFERENCES = """
references:
  surfaces:
    file: cad/boat.stp
    unit: mm
    axes: cad
    deflection_mm: 0.5
    match:
      rudder_port: [AftStrut]
      elevator_stbd: [AftElevatorPort#2, AftElevatorStbd#2]
      front_foil: []
  hull:
    file: cad/hull.STL
    unit: mm
    axes: cad
    measure: false
"""


def _twin(tmp_path: Path, extra: str = AXES + REFERENCES, piece: str = "") -> Path:
    """A copy of the twin craft with `extra` at the end of the top file and `piece` at the end
    of the piece, and the two empty reference files."""
    folder = tmp_path / "twin"
    shutil.copytree(DATA, folder)
    (folder / "cad").mkdir()
    (folder / "cad" / "boat.stp").write_text("")
    (folder / "cad" / "hull.STL").write_text("")
    top = folder / "twin.yaml"
    top.write_text(top.read_text() + extra)
    aft = folder / "aft.yaml"
    aft.write_text(aft.read_text() + piece)
    return top


def _errors(top: Path) -> list[dict[str, Any]]:
    with pytest.raises(InvalidCraft) as error:
        hs.craft.load(top)
    assert error.value.text is not None
    assert list(error.value.text.errors) == error.value.data["errors"]
    found = error.value.data["errors"]
    assert isinstance(found, list)
    return found


def _line(path: Path, text: str) -> int:
    """The line (from 1) of the first line of the file that is `text` after its indent."""
    lines = [line.split("#")[0].strip() for line in path.read_text().splitlines()]
    return lines.index(text) + 1


# The axes maps of the top file

UNUSED_MIRROR = """
axes:
  mirrored:                         # nothing uses it: a mirror image (+z is up, not down)
    forward: +x
    starboard: +y
    down: -z
    origin_m: [0.0, 0.0, 0.0]
"""


def test_an_axes_map_that_nothing_uses_and_that_is_a_mirror_is_an_error_of_the_text(tmp_path):
    top = _twin(tmp_path, UNUSED_MIRROR)
    (error,) = _errors(top)
    assert (error["kind"], error["file"], error["line"], error["path"]) == (
        "NotARotation", str(top), _line(top, "mirrored:"), ["axes", "mirrored"])
    assert error["message"] == ("axes.mirrored: (+x, +y, -z) is a reflection, not a rotation "
                                "(determinant -1, give +1). Change the sign of one axis.")
    # An inline map of a STEP source is checked by the same rule.
    folder = top.parent
    top.write_text(top.read_text().replace(UNUSED_MIRROR, "") + (
        "sources:\n  boat:\n    file: cad/boat.stp\n    unit: mm\n    axes: {forward: +x, "
        "starboard: +x, down: +z, origin_m: [0, 0, 0]}\n"))
    (error,) = _errors(folder / "twin.yaml")
    assert (error["kind"], error["path"]) == ("NotARotation", ["sources", "boat", "axes"])
    assert "not a rotation: a CAD axis is used two times" in error["message"]


def test_an_axes_map_that_nothing_uses_keeps_the_vessel_id_and_is_in_craft_axes(tmp_path):
    plain = hs.craft.load(_twin(tmp_path / "a", ""))
    craft = hs.craft.load(_twin(tmp_path / "b", AXES))
    assert craft.vessel.id == plain.vessel.id
    assert dict(plain.axes) == {}
    assert dict(craft.axes) == {"cad": AxesMap("+x", "-y", "-z", (0.85, 0.0, 0.0))}
    with pytest.raises(TypeError):
        craft.axes["other"] = AxesMap("+x", "+y", "+z", (0.0, 0.0, 0.0))  # pyright: ignore[reportIndexIssue]


# The record


def test_a_craft_with_references_keeps_them_in_the_order_of_the_file(tmp_path):
    top = _twin(tmp_path)
    craft = hs.craft.load(top)
    assert [r.name for r in craft.references] == ["surfaces", "hull"]
    surfaces, hull = craft.references
    assert isinstance(surfaces, ReferenceSpec)
    assert surfaces.file == (top.parent / "cad" / "boat.stp").resolve()
    assert surfaces.file.is_absolute()
    assert surfaces.unit == "mm"
    # The axes record of a STEP source: the origin in the unit of the file.
    assert surfaces.axes == AxesMap("+x", "-y", "-z", (850.0, 0.0, 0.0))
    assert surfaces.measure is True
    assert dict(surfaces.match) == {"rudder_port": ("AftStrut",),
                                    "elevator_stbd": ("AftElevatorPort#2", "AftElevatorStbd#2"),
                                    "front_foil": ()}
    assert surfaces.deflection_m == pytest.approx(0.0005, rel=1e-15)
    assert hull.file == (top.parent / "cad" / "hull.STL").resolve()
    assert hull.measure is False
    assert dict(hull.match) == {}
    assert hull.deflection_m is None


def test_the_match_of_a_reference_is_read_only(tmp_path):
    surfaces = hs.craft.load(_twin(tmp_path)).references[0]
    with pytest.raises(TypeError):
        surfaces.match["front_foil"] = ("Wing",)  # type: ignore[index]
    groups: dict[str, Any] = {"a": ["G"]}  # a list from a file becomes a tuple
    record = ReferenceSpec("r", Path("/r.stl"), "m", AxesMap("+x", "+y", "+z", (0, 0, 0)), True,
                           groups, None)
    assert record.match["a"] == ("G",)
    with pytest.raises(TypeError):
        record.match["b"] = ()  # type: ignore[index]


def test_a_craft_with_no_references_has_none(tmp_path):
    assert hs.craft.load(_twin(tmp_path, extra="")).references == ()


def test_the_vessel_does_not_depend_on_the_references(tmp_path):
    with_key = hs.craft.load(_twin(tmp_path / "a"))
    without = hs.craft.load(_twin(tmp_path / "b", extra=""))
    assert with_key.references and not without.references
    assert with_key.vessel.id == without.vessel.id


def test_the_origin_of_a_reference_value(tmp_path):
    text = hs.craft.read(_twin(tmp_path))
    assert text.errors == ()
    surfaces = ("references", "surfaces")
    assert text.origin_of((*surfaces, "measure")) == hs.craft.ValueOrigin("default")
    assert text.origin_of(("references", "hull", "measure")) == hs.craft.ValueOrigin("typed")
    assert text.origin_of((*surfaces, "deflection_mm")) == hs.craft.ValueOrigin("typed", (), 0.5)
    span = text.span((*surfaces, "match", "rudder_port"))
    assert span.line == _line(text.top, "rudder_port: [AftStrut]")


def test_a_reference_can_name_the_body_axes_and_a_formula(tmp_path):
    extra = ("references:\n  plain:\n    file: cad/boat.stp\n    unit: m\n    axes: body\n"
             "    deflection_mm: beam_m / 1200\n")
    (plain,) = hs.craft.load(_twin(tmp_path, extra=extra)).references
    assert plain.axes == AxesMap("+x", "+y", "+z", (0.0, 0.0, 0.0))
    assert plain.deflection_m == pytest.approx(1e-6, rel=1e-12)  # beam_m is 1.2


# The errors of the text pass


def test_a_reference_file_that_does_not_exist(tmp_path):
    top = _twin(tmp_path, extra=AXES + REFERENCES.replace("cad/boat.stp", "cad/nowhere.step"))
    (entry,) = _errors(top)
    assert (entry["kind"], entry["path"], entry["file"], entry["line"]) == (
        "SourceNotFound", ["references", "surfaces", "file"], str(top),
        _line(top, "file: cad/nowhere.step"))
    assert "nowhere.step" in entry["message"] and "does not exist" in entry["message"]


@pytest.mark.parametrize("name", ["boat.STEP", "boat.Stp", "boat.3DM", "boat.stl"])
def test_the_four_extensions_in_any_case_are_valid(tmp_path, name):
    top = _twin(tmp_path, extra=AXES + REFERENCES.replace("cad/boat.stp", f"cad/{name}"))
    (top.parent / "cad" / name).write_text("")
    assert [r.file.name for r in hs.craft.load(top).references] == [name, "hull.STL"]


@pytest.mark.parametrize("name", ["boat.iges", "boat.obj", "boat"])
def test_another_extension_lists_the_four(tmp_path, name):
    top = _twin(tmp_path, extra=AXES + REFERENCES.replace("cad/boat.stp", f"cad/{name}"))
    (top.parent / "cad" / name).write_text("")
    (entry,) = _errors(top)
    assert (entry["kind"], entry["path"], entry["file"], entry["line"]) == (
        "WrongKind", ["references", "surfaces", "file"], str(top),
        _line(top, f"file: cad/{name}"))
    for suffix in (".stp", ".step", ".stl", ".3dm"):
        assert suffix in entry["message"]


def test_a_match_name_that_no_part_has_gives_the_nearest_name(tmp_path):
    top = _twin(tmp_path, extra=AXES + REFERENCES.replace("rudder_port:", "rudder_prt:"))
    (entry,) = _errors(top)
    assert (entry["kind"], entry["path"], entry["file"], entry["line"], entry["nearest"]) == (
        "UnknownName", ["references", "surfaces", "match", "rudder_prt"], str(top),
        _line(top, "rudder_prt: [AftStrut]"), "rudder_port")


def test_a_match_name_is_a_final_name(tmp_path):
    # `rudder` is the name as written in the piece: the craft has rudder_stbd and rudder_port.
    top = _twin(tmp_path, extra=AXES + REFERENCES.replace("rudder_port:", "rudder:"))
    (entry,) = _errors(top)
    assert (entry["kind"], entry["path"]) == (
        "UnknownName", ["references", "surfaces", "match", "rudder"])
    assert entry["nearest"] in ("rudder_port", "rudder_stbd")
    assert entry["message"].endswith(
        "no part has the name `rudder`. The mirrored piece makes two copies of it: `rudder_stbd` "
        "and `rudder_port`. Name each copy that you mean.")


def test_a_match_name_of_a_part_that_is_not_a_foil_a_strut_or_a_pod(tmp_path):
    # A point mass of the mirrored piece: its final name is ballast_stbd.
    top = _twin(tmp_path, extra=AXES + REFERENCES.replace(
        "front_foil: []", "front_foil: []\n      ballast_stbd: []"),
        piece="  ballast: {kind: point_mass, mass_kg: 5, position_m: [0, 0, 0]}\n")
    (entry,) = _errors(top)
    assert (entry["kind"], entry["path"], entry["line"]) == (
        "WrongKind", ["references", "surfaces", "match", "ballast_stbd"],
        _line(top, "ballast_stbd: []"))
    assert "foil, a strut or a pod" in entry["message"]
    assert entry["nearest"] == "elevator_stbd"  # the nearest name of a foil, a strut or a pod


def test_references_in_a_piece_is_refused(tmp_path):
    top = _twin(tmp_path, extra="", piece="references:\n  hull: {file: cad/hull.STL, unit: mm, "
                "axes: body}\n")
    piece = top.parent / "aft.yaml"
    (entry,) = _errors(top)
    assert (entry["kind"], entry["path"], entry["file"], entry["line"]) == (
        "UnknownKey", ["references"], str(piece), _line(piece, "references:"))
    assert "top file" in entry["message"]


def test_a_reference_cannot_have_the_name_of_a_key_of_its_entry(tmp_path):
    extra = AXES + "references:\n  file: cad/boat.stp\n"
    top = _twin(tmp_path, extra=extra)
    (entry,) = _errors(top)
    assert (entry["kind"], entry["path"], entry["line"]) == (
        "UnknownKey", ["references", "file"], _line(top, "file: cad/boat.stp"))


@pytest.mark.parametrize(("old", "new", "kind", "path"), [
    ("    unit: mm\n    axes: cad\n    deflection_mm", "    axes: cad\n    deflection_mm",
     "MissingKey", ["references", "surfaces"]),
    ("    axes: cad\n    deflection_mm", "    deflection_mm", "MissingKey",
     ["references", "surfaces"]),
    ("unit: mm\n    axes: cad\n    deflection", "unit: cm\n    axes: cad\n    deflection",
     "WrongKind", ["references", "surfaces", "unit"]),
    ("axes: cad\n    deflection", "axes: kad\n    deflection", "UnknownName",
     ["references", "surfaces", "axes"]),
    ("deflection_mm: 0.5", "deflection_mm: 0", "OutOfRange",
     ["references", "surfaces", "deflection_mm"]),
    ("measure: false", "measure: no thanks", "WrongKind", ["references", "hull", "measure"]),
    ("rudder_port: [AftStrut]", "rudder_port: AftStrut", "WrongKind",
     ["references", "surfaces", "match", "rudder_port"]),
    ("rudder_port: [AftStrut]", "rudder_port: [AftStrut, 3]", "WrongKind",
     ["references", "surfaces", "match", "rudder_port"]),
    ("    deflection_mm: 0.5", "    colour: red", "UnknownKey",
     ["references", "surfaces", "colour"]),
])
def test_the_keys_of_a_reference(tmp_path, old, new, kind, path):
    text = AXES + REFERENCES
    assert old in text
    top = _twin(tmp_path, extra=text.replace(old, new, 1))
    found = [(e["kind"], e["path"]) for e in _errors(top)]
    assert found == [(kind, path)]


# The MiniPOC


def test_the_references_of_the_minipoc():
    craft = hs.craft.load(MINIPOC)
    assert craft.vessel.id == "5dd83142eda9162e"
    surfaces, hull = craft.references
    assets = MINIPOC.parent / "assets"
    assert (surfaces.name, surfaces.file, surfaces.measure) == (
        "lifting_surfaces", (assets / "minipoc_surfaces_and_points.stp").resolve(), True)
    assert (hull.name, hull.file, hull.measure) == (
        "hull", (assets / "MINIPOC_2m_cut.stl").resolve(), False)
    assert (surfaces.unit, hull.unit) == ("mm", "m")  # ruling W20: the STL hull is in metres
    assert hull.axes == AxesMap("+x", "-y", "-z", (0.85, 0.0, 0.135))  # x_ref_lcb_m, z_datum_m
    # x_file = (x_body + 0.85) * 1000, y_file = -y_body * 1000, z_file = -z_body * 1000.
    body = np.array([[0.0, 0.0, 0.0], [0.1, 0.2, 0.3]])
    file_m = np.array([[0.85, 0.0, 0.0], [0.95, -0.2, -0.3]])
    np.testing.assert_allclose(surfaces.axes.to_cad(body, unit="mm"), file_m, atol=1e-15)
    np.testing.assert_allclose(surfaces.axes.to_body(file_m, unit="mm"), body, atol=1e-15)
    assert dict(surfaces.match) == {
        "front_foil": ("WingIBPort", "WingIBStbd", "WingOBPort", "WingOBStbd"),
        "front_strut_stbd": ("StrutStbd",), "front_strut_port": ("StrutPort",),
        "rudder_port": ("AftStrut",), "rudder_stbd": ("AftStrut#2",),
        "elevator_port": ("AftElevatorStbd", "AftElevatorPort"),
        "elevator_stbd": ("AftElevatorPort#2", "AftElevatorStbd#2"),
        "pod_port": (), "pod_stbd": ()}
    # Each foil, strut and pod of the vessel is in the match.
    shaped = {p.name for p in craft.vessel.parts if isinstance(p, hs.Foil | hs.Strut | hs.Pod)}
    assert set(surfaces.match) == shaped
    # The axes maps of the top file, by name, with the origin in metres as the file gives it.
    assert dict(craft.axes) == {"minipoc_cad": AxesMap("+x", "-y", "-z", (0.85, 0.0, 0.0)),
                                "gomboc_root": AxesMap("+x", "-y", "-z", (0.85, 0.0, 0.135))}
    assert craft.axes["minipoc_cad"].in_unit("m", "mm") == surfaces.axes
