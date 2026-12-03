"""`hs.Reference` and `hs.Craft(references=...)` (design 7.3; stage 3, Task 7).

A reference is an outside file to measure the built parts against: its path, its placement
(`hs.Placement`), `measure`, `match` and `deflection_m`. Its name is the stem of its path. A
craft holds its references with `at_m` of each placement in body axes; its document leaves the
key `"references"` out when there is no reference, and its references layer holds them (no
path). No test here reads the triangles of a file.
"""

import pickle

import pytest
from built_crafts import ROOT, typed_minipoc
from helpers import BODY_PART

import hydrosandbox as hs
from hydrosandbox.definition.axes import TURNED_MARK

ASSETS = ROOT / "vessels" / "minipoc" / "assets"
HULL = ASSETS / "MINIPOC_2m_cut.stl"
STEP = ASSETS / "minipoc_surfaces_and_points.stp"
AF = hs.Airfoil.naca4("0012")
FILE_AXES = hs.Axes("+x", "-y", "-z")  # x forward, y to port, z up


def _wing(axes_of_file=hs.Axes.BODY):
    """A foil from port to starboard, its sections written in `axes_of_file` (the body axes, or
    x forward, y to port, z up)."""
    if axes_of_file == hs.Axes.BODY:
        sections = (hs.Section((0.0, -0.4, 0.6), 0.1, AF), hs.Section((0.0, 0.4, 0.6), 0.1, AF))
    else:
        sections = (hs.Section((0.0, 0.4, -0.6), 0.1, AF), hs.Section((0.0, -0.4, -0.6), 0.1, AF))
    return hs.Foil("wing", sections=sections)


def test_a_reference_reads_its_file_one_time_and_has_the_stem_of_its_path_as_name():
    import hashlib

    placement = hs.Placement((-0.85, 0.0, 0.135), FILE_AXES, "m")
    ref = hs.Reference(HULL, placement, measure=False)
    assert ref.name == "MINIPOC_2m_cut" and ref.path == str(HULL) and not ref.measure
    assert ref.sha256 == hashlib.sha256(HULL.read_bytes()).hexdigest()
    assert ref.match == () and ref.deflection_m is None and ref.unit == "m"
    matched = hs.Reference(STEP, placement, match={"wing": ["WingIBPort", "WingIBPort#2"]})
    assert matched.match == (("wing", ("WingIBPort", "WingIBPort#2")),)
    assert matched.groups_of("wing") == ("WingIBPort", "WingIBPort#2")
    assert matched.groups_of("tail") is None
    # a relative path is from the folder of the Python file that makes the reference
    near = hs.Reference("../../vessels/minipoc/assets/MINIPOC_2m_cut.stl", placement)
    assert near.path == "../../vessels/minipoc/assets/MINIPOC_2m_cut.stl"
    assert near.file == HULL.resolve() and near == hs.Reference(
        "../../vessels/minipoc/assets/MINIPOC_2m_cut.stl", placement)
    assert pickle.loads(pickle.dumps(matched)) == matched


def test_a_reference_refuses_a_wrong_value(tmp_path):
    placement = hs.Placement((0.0, 0.0, 0.0))
    for kwargs, text in (({"measure": 1}, "measure"),
                         ({"match": {"wing": "WingIBPort"}}, "match item"),
                         ({"match": [("wing", ()), ("wing", ())]}, "two times"),
                         ({"deflection_m": 0.0}, "deflection_m")):
        with pytest.raises(hs.InvalidDefinition, match=text):
            hs.Reference(HULL, placement, **kwargs)  # pyright: ignore[reportArgumentType]
    with pytest.raises(hs.InvalidDefinition, match="no file"):
        hs.Reference(tmp_path / "none.stl", placement)
    with pytest.raises(hs.InvalidDefinition, match="give Placement"):
        hs.Reference(HULL, "mm")  # pyright: ignore[reportArgumentType]
    with pytest.raises(hs.InvalidDefinition, match="64 hex digits"):
        hs.Reference(HULL, placement, sha256="abc")


def test_a_craft_holds_its_references_and_refuses_two_of_one_name(tmp_path):
    placement = hs.Placement((-0.85, 0.0, 0.135), FILE_AXES, "m")
    hull = hs.Reference(HULL, placement, measure=False)
    craft = hs.Craft("boat", [_wing()], body=BODY_PART, references=[hull])
    assert craft.references == (hull,) and craft.references[0] is hull  # body axes: no copy
    copy = tmp_path / "MINIPOC_2m_cut.stl"
    copy.write_bytes(HULL.read_bytes())
    with pytest.raises(hs.DuplicateName, match="MINIPOC_2m_cut") as caught:
        hs.Craft("boat", [_wing()], body=BODY_PART,
                 references=[hull, hs.Reference(copy, placement)])
    assert caught.value.data["duplicates"] == ["MINIPOC_2m_cut"]
    with pytest.raises(hs.InvalidDefinition, match="give hs.Reference"):
        hs.Craft("boat", [_wing()], body=BODY_PART, references=[str(HULL)])  # pyright: ignore[reportArgumentType]


def test_the_document_leaves_the_references_out_when_there_is_none():
    craft = hs.Craft("boat", [_wing()], body=BODY_PART)
    assert "references" not in hs.to_document(craft)
    # the frozen typed MiniPOC of today: its id does not move (the baseline holds it)
    vessel, _ = typed_minipoc()
    assert vessel.references == () and "references" not in hs.to_document(vessel)


def test_a_craft_document_with_a_reference_goes_round(tmp_path):
    placement = hs.Placement((-0.85, 0.0, 0.0), FILE_AXES, "mm")
    ref = hs.Reference(STEP, placement, match={"wing": ("WingIBPort",)}, deflection_m=1e-3)
    craft = hs.Craft("boat", [_wing()], body=BODY_PART, references=[ref])
    doc = hs.to_document(craft)
    (written,) = doc["references"]
    assert written["type"] == "Reference" and written["path"] == str(STEP)
    assert written["placement"]["at_m"] == [-0.85, 0.0, 0.0]
    assert written["placement"]["axes"] == ["+x", "-y", "-z"]
    assert written["match"] == [["wing", ["WingIBPort"]]] and written["sha256"] == ref.sha256
    assert "_located" not in written
    back = hs.from_document(doc)
    assert back.references == craft.references and back.id == craft.id
    assert back.ids == craft.ids
    # a reference of a document reads no file: a path that does not exist is kept as written
    gone = {**written, "path": str(tmp_path / "gone" / "model.stp")}
    other = hs.from_document({**doc, "references": [gone]})
    assert other.references[0].name == "model" and other.references[0].sha256 == ref.sha256


def test_a_craft_in_other_axes_turns_at_m_of_each_placement():
    # The craft file is in x forward, y to port, z up. The reference is at (-0.85, 0.1, 0.135)
    # in those axes: body (-0.85, -0.1, -0.135). The axes of the file do not change.
    placement = hs.Placement((-0.85, 0.1, 0.135), FILE_AXES, "m")
    ref = hs.Reference(HULL, placement, measure=False)
    craft = hs.Craft("boat", [_wing(FILE_AXES)], body=BODY_PART, axes=FILE_AXES,
                     references=[ref])
    (held,) = craft.references
    assert held.placement.at_m == (-0.85, -0.1, -0.135)
    assert held.placement.axes == FILE_AXES and held.sha256 == ref.sha256
    assert held.declared_at.endswith(TURNED_MARK)
    # one boat in two axes: the same references layer
    in_body = hs.Craft("boat", [_wing()], body=BODY_PART, references=[
        hs.Reference(HULL, hs.Placement((-0.85, -0.1, -0.135), FILE_AXES, "m"), measure=False)])
    assert craft.ids.references == in_body.ids.references
    assert craft.ids.shape == in_body.ids.shape
    # the reference of the craft is in body axes already: a second turn is refused
    with pytest.raises(hs.InvalidDefinition, match="the reference 'MINIPOC_2m_cut'"):
        hs.Craft("boat", [_wing(FILE_AXES)], body=BODY_PART, axes=FILE_AXES,
                 references=craft.references)
    # the document of the craft in other axes gives the craft again, with the mark
    back = hs.from_document(hs.to_document(craft))
    assert back.references == craft.references and back.ids == craft.ids
    assert back.references[0].declared_at.endswith(TURNED_MARK)
