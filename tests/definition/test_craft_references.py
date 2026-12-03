"""`hs.Reference` and `hs.Craft(references=...)` (design 7.3; stage 3, Task 7).

A reference is an outside file to measure the built parts against: its path, its placement
(`hs.Placement`, written against the axes of the craft file, ruling X11), `measure`, `match` and
`deflection_m`. Its name is the stem of its path. A craft holds its references with each
placement turned against the body axes; its document leaves the key `"references"` out when there
is no reference, and its references layer holds them (no path). No test here reads the triangles
of a file.
"""

import pickle
import shutil

import numpy as np
import pytest
from built_crafts import ROOT, typed_minipoc
from helpers import BODY_PART

import hydrosandbox as hs
from hydrosandbox.axes import TURNED_MARK, has_mark

ASSETS = ROOT / "vessels" / "minipoc" / "assets"
HULL = ASSETS / "MINIPOC_2m_cut.stl"
STEP = ASSETS / "minipoc_surfaces_and_points.stp"
AF = hs.Airfoil.naca4("0012")
FILE_AXES = hs.Axes("+x", "-y", "-z")  # x forward, y to port, z up
"""The axes of the craft file of the MiniPOC sketch (`AXES` of the approved craft file)."""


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
    # with no placement: a file in metres, in the axes and at the origin of the craft file
    plain = hs.Reference(HULL, measure=False)
    assert plain.placement == hs.Placement() and plain.unit == "m"
    assert plain.placement.declared_at == plain.declared_at  # the site of the reference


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
    assert "located" not in written and "_located" not in written
    assert ref.located == str(STEP.resolve())
    back = hs.from_document(doc)
    assert back.references == craft.references and back.id == craft.id
    assert back.ids == craft.ids
    # a reference of a document reads no file: a path that does not exist is kept as written
    gone = {**written, "path": str(tmp_path / "gone" / "model.stp")}
    other = hs.from_document({**doc, "references": [gone]})
    assert other.references[0].name == "model" and other.references[0].sha256 == ref.sha256
    assert other.references[0].located == ""
    # where the file was read is no key of a document
    with pytest.raises(hs.UnknownKeys, match="located"):
        hs.from_document({**doc, "references": [{**written, "located": str(STEP)}]})
    # one file in two folders: one references id (the path is in the whole id only)
    for folder in ("a", "b"):
        (tmp_path / folder).mkdir()
        shutil.copyfile(STEP, tmp_path / folder / STEP.name)
    first, second = (hs.Craft("boat", [_wing()], body=BODY_PART, references=[
        hs.Reference(tmp_path / folder / STEP.name, placement)]) for folder in ("a", "b"))
    assert first.references[0].located != second.references[0].located
    assert first.ids.references == second.ids.references and first.id != second.id


def test_a_craft_in_other_axes_turns_each_placement_against_the_body_axes():
    # Ruling X11: the placement is written against the axes of the craft file. The craft file is
    # in x forward, y to port, z up; the file has the same axes (the default), its origin at
    # (-0.85, 0.1, 0.135) of the craft file. The craft composes the axes (identity, then the
    # axes of the craft file) and turns at_m: axes FILE_AXES, at_m body (-0.85, -0.1, -0.135).
    placement = hs.Placement((-0.85, 0.1, 0.135), hs.Axes.BODY, "m")
    ref = hs.Reference(HULL, placement, measure=False)
    craft = hs.Craft("boat", [_wing(FILE_AXES)], body=BODY_PART, axes=FILE_AXES,
                     references=[ref])
    (held,) = craft.references
    assert held.placement.at_m == (-0.85, -0.1, -0.135)
    assert held.placement.axes == FILE_AXES and held.sha256 == ref.sha256
    assert held.declared_at.endswith(TURNED_MARK)
    assert held.placement.declared_at.endswith(TURNED_MARK) and not has_mark(ref.declared_at)
    # one boat in two axes: the same references layer
    in_body = hs.Craft("boat", [_wing()], body=BODY_PART, references=[
        hs.Reference(HULL, hs.Placement((-0.85, -0.1, -0.135), FILE_AXES, "m"), measure=False)])
    assert craft.ids.references == in_body.ids.references
    assert craft.ids.shape == in_body.ids.shape
    # the reference of the craft is in body axes already: a second turn is refused
    with pytest.raises(hs.InvalidDefinition, match="the reference 'MINIPOC_2m_cut'"):
        hs.Craft("boat", [_wing(FILE_AXES)], body=BODY_PART, axes=FILE_AXES,
                 references=craft.references)
    # so is a new reference made on the turned placement (review I1), and the placement itself
    with pytest.raises(hs.InvalidDefinition,
                       match="the placement of the reference 'MINIPOC_2m_cut'"):
        hs.Craft("boat", [_wing(FILE_AXES)], body=BODY_PART, axes=FILE_AXES,
                 references=[hs.Reference(HULL, held.placement, measure=False)])
    with pytest.raises(hs.InvalidDefinition, match="would turn it a second time"):
        held.placement.turned(FILE_AXES)
    # the document of the craft in other axes gives the craft again, with the mark on the
    # reference and on its placement
    back = hs.from_document(hs.to_document(craft))
    assert back.references == craft.references and back.ids == craft.ids
    assert back.references[0].declared_at.endswith(TURNED_MARK)
    assert back.references[0].placement.declared_at.endswith(TURNED_MARK)
    with pytest.raises(hs.InvalidDefinition, match="would turn it a second time"):
        back.references[0].placement.turned(FILE_AXES)


def _body_bits(placement, points_m):
    """The bits of the body points of `points_m` (file metres) by `placement`: an equal compare of
    them sees the sign of a zero."""
    return placement.to_body(np.asarray(points_m, dtype=np.float64)).view(np.uint64)


def test_the_placements_of_the_minipoc_sketch_worked_by_hand():
    # The craft file of the MiniPOC sketch: AXES = hs.Axes(forward="+x", starboard="-y",
    # down="-z") (x forward, y to port, z up). Body = turn(AXES, turn(axes, unit_m p) + at_m).
    # (a) A file in the axes of the craft file (the default), in metres, its origin at
    # (0, 0, 0.135) of the craft file (the sketch writes the STEP file so). Craft file point
    # (x, y, z + 0.135); body (x, 0 - y, 0 - (z + 0.135)), each zero +0.0.
    sketch = hs.Craft("boat", [_wing(FILE_AXES)], body=BODY_PART, axes=FILE_AXES, references=[
        hs.Reference(HULL, hs.Placement((0.0, 0.0, 0.135)), measure=False)])
    (a,) = sketch.references
    assert a.placement.axes == hs.Axes("+x", "-y", "-z") and a.placement.unit == "m"
    assert a.placement.at_m == (0.0, 0.0, -0.135)
    assert np.signbit(a.placement.at_m).tolist() == [False, False, True]
    file_m = [(0.25, 0.5, 0.0), (0.0, 0.0, 0.25), (-0.0, -0.0, -0.125)]
    hand = [(0.25, -0.5, -0.135), (0.0, 0.0, -(0.25 + 0.135)), (0.0, 0.0, -(-0.125 + 0.135))]
    np.testing.assert_array_equal(_body_bits(a.placement, file_m),
                                  np.array(hand, dtype=np.float64).view(np.uint64))
    assert not np.signbit(a.placement.to_body(file_m)[1:, :2]).any()  # +0.0, not -0.0
    # (b) A file with x aft, y to starboard, z up, in mm (as the kitefoil STEP file): against the
    # craft file, x is -x of the craft file, y is -y, z is +z: axes ("-x", "-y", "+z"). Its
    # origin is at (1.25, -0.5, 0.25) of the craft file (1.25 m forward, 0.5 m to starboard,
    # 0.25 m up). File (500, 250, -125) mm is (0.5, 0.25, -0.125) m; craft file
    # (0 - 0.5 + 1.25, 0 - 0.25 - 0.5, -0.125 + 0.25) = (0.75, -0.75, 0.125); body
    # (0.75, 0.75, -0.125). The composed axes are the kitefoil axes ("-x", "+y", "-z"), and
    # at_m is body (1.25, 0.5, -0.25).
    aft = hs.Craft("boat", [_wing(FILE_AXES)], body=BODY_PART, axes=FILE_AXES, references=[
        hs.Reference(STEP, hs.Placement((1.25, -0.5, 0.25), hs.Axes("-x", "-y", "+z"), "mm"))])
    (b,) = aft.references
    assert b.placement.axes == hs.Axes("-x", "+y", "-z") and b.placement.unit == "mm"
    assert b.placement.at_m == (1.25, 0.5, -0.25)
    file_mm = np.array([[500.0, 250.0, -125.0], [0.0, 0.0, 0.0]])
    assert (file_mm * 1e-3).tolist() == [[0.5, 0.25, -0.125], [0.0, 0.0, 0.0]]
    np.testing.assert_array_equal(
        _body_bits(b.placement, file_mm * 1e-3),
        np.array([(0.75, 0.75, -0.125), (1.25, 0.5, -0.25)], dtype=np.float64).view(np.uint64))
    # (b') The same with a swap of axes: x aft, y up, z to port (against the craft file x is -x,
    # y is +z, z is +y). Composed: body x = -file x, body y = -file z, body z = -file y.
    swapped = hs.Placement((1.25, -0.5, 0.25), hs.Axes("-x", "+z", "+y")).turned(FILE_AXES)
    assert swapped.axes == hs.Axes("-x", "-z", "-y")
    # file (0.5, 0.25, -0.125): craft file (-0.5 + 1.25, -0.125 - 0.5, 0.25 + 0.25) =
    # (0.75, -0.625, 0.5); body (0.75, 0.625, -0.5)
    np.testing.assert_array_equal(_body_bits(swapped, [0.5, 0.25, -0.125]),
                                  np.array([0.75, 0.625, -0.5]).view(np.uint64))
