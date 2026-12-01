# tests/reference/test_distance.py
"""The distance of the built parts to a reference (design 7.4 of the studio workbench):
`hs.reference.distance`, `hs.reference.summary` (module `hydrosandbox.reference.measure`),
`hs.reference.distances` and `hs.craft.distances`.

The references of the point tests are made by hand (a `Reference` record). The craft tests use
copies of the catamaran of the guide (`tests/craft/data/guide/`), whose reference is a small
STL file. The tests of `hs.reference.distances` use the reference boat and an STL file of the
loft of one of its parts. No test here reads a STEP file
(`tests/vessels/test_minipoc_reference.py` does).
"""

import dataclasses
import importlib
import json
import math
import re
import shutil
from pathlib import Path

import numpy as np
import pytest

import hydrosandbox as hs
from hydrosandbox.errors import HsError, InvalidCraft, InvalidDefinition
from hydrosandbox.export import display_plan, scene
from hydrosandbox.mesh.loft import loft
from hydrosandbox.mesh.mesh import mesh_unchecked
from hydrosandbox.reference import (
    Distance,
    Group,
    PartSummary,
    Reference,
    distance,
    measure,
    summary,
)
from hydrosandbox.store import Store

ROOT = Path(__file__).resolve().parents[2]
GUIDE = ROOT / "tests" / "craft" / "data" / "guide"
FRONT_FOIL = ROOT / "tests" / "craft" / "data" / "minipoc_front_foil" / "front_foil.yaml"
MINIPOC = ROOT / "vessels" / "minipoc" / "minipoc.yaml"
PLANFORM = ("references:\n  planform:\n    file: planform.stl\n    unit: mm\n"
            "    axes: planform_cad\n")
"""The reference of the catamaran with no `match`: each part is measured against all groups."""
SQUARE = (np.array([[0.0, 0.0, 0.0], [1.0, 0.0, 0.0], [1.0, 1.0, 0.0], [0.0, 1.0, 0.0]]),
          np.array([[0, 1, 2], [0, 2, 3]]))
"""A square of 1 m in the plane z = 0, as two triangles."""


def _by_hand(*groups, name="ref", deflection_m=None):
    """A `Reference` made by hand: one group for each `(name, points, triangles)`."""
    points, triangles, made, group = [], [], [], []
    at_point = at_triangle = 0
    for k, (label, p, t) in enumerate(groups):
        points.append(np.asarray(p, dtype=np.float64))
        triangles.append(np.asarray(t, dtype=np.int64) + at_point)
        made.append(Group(label, (), None, True, at_triangle, len(t)))
        group.append(np.full(len(t), k, dtype=np.int32))
        at_point += len(p)
        at_triangle += len(t)
    return Reference(name, np.vstack(points), np.vstack(triangles), np.concatenate(group),
                     tuple(made), deflection_m, ())


def _moved(square, dz):
    return square[0] + np.array([0.0, 0.0, dz]), square[1]


def _skin(made):
    """The triangles of a loft: each quad as two triangles, then the triangles."""
    quads = made.quads
    return np.vstack([quads[:, [0, 1, 2]], quads[:, [0, 2, 3]], made.tris])


def _cat(tmp_path, references=None, files=()):
    """A copy of the catamaran of the guide at its place under `tmp_path`, with a link to
    `vessels/` (its aft piece reads a .foil file there); `references` replaces its
    `references` key."""
    folder = tmp_path / GUIDE.relative_to(ROOT)
    shutil.copytree(GUIDE, folder, ignore=shutil.ignore_patterns("build", "__pycache__"))
    (tmp_path / "vessels").symlink_to(ROOT / "vessels")
    top = folder / "cat.yaml"
    if references is not None:
        text = top.read_text()
        top.write_text(text[:text.index("references:")] + references)
    for name, text in files:
        (folder / name).write_text(text)
    return top


def _measured(top, **options):
    craft = hs.craft.load(top)
    plan = craft.plan if craft.plan is not None else display_plan(craft.vessel)
    made = mesh_unchecked(craft.vessel, plan, import_report=craft.import_report)
    return craft, made, hs.craft.distances(craft, made, **{"tolerance_m": 1e-3, **options})


def _plate_stl(name, z_mm, y_mm=(-600.0, 600.0)):
    """A text STL in the axes of the guide (x forward, y to port, z up; mm): a rectangle under
    the front foil of the catamaran at the height `z_mm`."""
    (x0, x1), (y0, y1) = (-150.0, 50.0), y_mm
    corners = [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]
    lines = [f"solid {name}"]
    for a, b, c in ((0, 1, 2), (0, 2, 3)):
        lines += ["  facet normal 0 0 1", "    outer loop"]
        lines += [f"      vertex {corners[k][0]} {corners[k][1]} {z_mm}" for k in (a, b, c)]
        lines += ["    endloop", "  endfacet"]
    lines.append(f"endsolid {name}")
    return "\n".join(lines) + "\n"


# The distance of points


def test_points_over_a_plane():
    ref = _by_hand(("plate", *SQUARE), deflection_m=2e-4)
    points = np.array([[0.2, 0.3, -0.003], [0.7, 0.6, -0.003], [0.5, 0.5, -0.003]])
    d = distance(points, ref, cap_m=0.05)
    assert d.distance_m == pytest.approx([0.003] * 3, abs=1e-15)
    assert d.group.dtype == np.int32 and d.group.tolist() == [0, 0, 0]
    assert d.groups == ("plate",)
    assert not d.no_counterpart.any()
    assert d.deflection_m == 2e-4 and d.cap_m == 0.05


def test_a_point_beyond_the_cap_has_no_counterpart():
    ref = _by_hand(("plate", *SQUARE))
    points = np.array([[0.5, 0.5, 0.01], [0.5, 0.5, 0.2], [0.5, 0.5, -0.02]])
    d = distance(points, ref, cap_m=0.05)
    assert d.no_counterpart.tolist() == [False, True, False]
    assert d.distance_m == pytest.approx([0.01, 0.2, 0.02], abs=1e-15)  # kept as measured
    s = summary("part", d, tolerance_m=0.015, against=("ref",), notes=())
    assert (s.points, s.no_counterpart, s.measured) == (2, 1, True)
    assert s.max_m == pytest.approx(0.02) and s.mean_m == pytest.approx(0.015)
    assert s.within == pytest.approx(0.5)
    assert s.p95_m == pytest.approx(np.percentile([0.01, 0.02], 95))
    with pytest.raises(InvalidDefinition, match="cap_m"):
        distance(points, ref, cap_m=0.0)


def test_groups_limit_the_search():
    ref = _by_hand(("near", *SQUARE), ("far", *_moved(SQUARE, 0.1)))
    points = np.array([[0.5, 0.5, -0.003]])
    every = distance(points, ref, cap_m=1.0)
    assert every.distance_m == pytest.approx([0.003]) and every.group.tolist() == [0]
    far = distance(points, ref, groups=["far"], cap_m=1.0)
    assert far.distance_m == pytest.approx([0.103]) and far.group.tolist() == [1]
    both = distance(points, ref, groups=("far", "near"), cap_m=1.0)
    assert both.distance_m == pytest.approx([0.003]) and both.group.tolist() == [0]
    assert far.groups == ("near", "far")  # `group` indexes the groups of the reference
    with pytest.raises(InvalidDefinition, match="'fra'.*'far'"):
        distance(points, ref, groups=["fra"], cap_m=1.0)


def test_a_foil_turned_two_degrees_about_its_quarter_chord():
    # A reference made from the loft of a rectangular foil (chord 0.1 m); the same loft turned
    # 2 degrees nose up about the quarter-chord line: the trailing-edge points are at
    # 0.075 * sin(2 deg) = 2.617 mm from the reference.
    naca = hs.Airfoil.naca4("0012")
    wing = hs.Foil("wing", sections=(hs.Section((0.0, -0.15, 0.3), 0.1, naca),
                                     hs.Section((0.0, 0.15, 0.3), 0.1, naca)))
    made = loft(wing, around=80, eta=np.linspace(0.0, 1.0, 7))
    ref = _by_hand(("wing", made.points, _skin(made)))
    angle = math.radians(2.0)
    qc = np.array([-0.025, 0.0, 0.3])                       # the quarter chord, at z = 0.3
    turn = np.array([[math.cos(angle), 0.0, math.sin(angle)], [0.0, 1.0, 0.0],
                     [-math.sin(angle), 0.0, math.cos(angle)]])  # +x to -z: nose up
    turned = (made.points - qc) @ turn.T + qc
    assert turned[np.argmax(made.points[:, 0]), 2] < 0.3      # the leading edge went up
    _, around = made.places()
    trailing_edge = (around == 0.0) | (around == 1.0)    # one point: a closed trailing edge
    assert trailing_edge.sum() == 7
    d = distance(turned, ref, cap_m=0.05)
    assert d.distance_m[trailing_edge].max() == pytest.approx(0.075 * math.sin(angle), rel=2e-2)
    assert distance(made.points, ref, cap_m=0.05).distance_m.max() < 1e-12


# The distance of the parts of a craft


def test_a_part_with_an_empty_match_is_not_measured(tmp_path):
    top = _cat(tmp_path, references=(
        "references:\n  planform:\n    file: planform.stl\n    unit: mm\n    axes: planform_cad\n"
        "    match:\n      front_foil: []\n"))
    _, made, found = _measured(top)
    assert set(found) == set(made.lofts)
    d, s = found["front_foil"]
    assert d is None and not s.measured and s.against == () and s.nearest == ()
    assert (s.points, s.mean_m, s.p95_m, s.max_m, s.within) == (0, None, None, None, None)
    assert s.notes == ("an empty match list in references.planform",)   # why
    # Ruling W25: a part that is not in match is measured against all groups, and the result
    # names the groups that hold its nearest triangles: here the planform of the front foil.
    d, s = found["front_strut_stbd"]
    assert d is not None and s.measured
    assert s.against == ("planform: front_foil_planform 100 %",)
    assert s.nearest == (("front_foil_planform", 1.0),)
    assert len(d.distance_m) == len(made.lofts["front_strut_stbd"].points)


def test_a_part_with_an_empty_list_in_one_reference_is_measured_against_the_other(tmp_path):
    references = (
        "references:\n"
        "  planform:\n    file: planform.stl\n    unit: mm\n    axes: planform_cad\n"
        "    match:\n      front_foil: []\n"
        "  lower:\n    file: lower.stl\n    unit: mm\n    axes: planform_cad\n")
    top = _cat(tmp_path, references, files=[("lower.stl", _plate_stl("lower", -405.0))])
    _, _, found = _measured(top)
    d, s = found["front_foil"]
    assert d is not None and s.measured and s.against == ("lower: lower 100 %",)


def test_a_match_name_that_the_reference_does_not_have(tmp_path):
    references = ("references:\n  planform:\n    file: planform.stl\n    unit: mm\n"
                  "    axes: planform_cad\n    match:\n      front_foil: [front_foil_planfrom]\n")
    top = _cat(tmp_path, references)
    line = top.read_text().splitlines().index("      front_foil: [front_foil_planfrom]") + 1
    with pytest.raises(InvalidCraft) as caught:
        _measured(top)
    errors = caught.value.data["errors"]
    assert isinstance(errors, list) and len(errors) == 1
    entry = errors[0]
    assert (entry["file"], entry["line"]) == (str(top), line)
    assert entry["path"] == ["references", "planform", "match", "front_foil"]
    assert entry["nearest"] == "front_foil_planform"
    assert "front_foil_planfrom" in entry["message"] and "front_foil_planform" in entry["message"]
    assert caught.value.text is not None


def test_two_references_the_smallest_distance_wins(tmp_path):
    # The plate "lower" is 3 mm under the leading edge of the front foil, on the port half
    # only (y_file > 0); the planform is at the height of the leading edge.
    references = (
        "references:\n"
        "  planform:\n    file: planform.stl\n    unit: mm\n    axes: planform_cad\n"
        "  lower:\n    file: lower.stl\n    unit: mm\n    axes: planform_cad\n")
    top = _cat(tmp_path, references,
               files=[("lower.stl", _plate_stl("lower", -403.0, y_mm=(0.0, 600.0)))])
    craft, made, found = _measured(top)
    d, s = found["front_foil"]
    assert d is not None
    points = made.lofts["front_foil"].points
    each = [distance(points, hs.craft.reference(craft, name), cap_m=d.cap_m)
            for name in ("planform", "lower")]
    smallest = np.minimum(each[0].distance_m, each[1].distance_m)
    assert np.array_equal(d.distance_m, smallest)
    lower = each[1].distance_m < each[0].distance_m
    assert lower.any() and (~lower).any()                    # each reference wins somewhere
    assert {d.groups[k] for k in d.group[lower]} == {"lower/lower"}
    assert {d.groups[k] for k in d.group[~lower]} == {"planform/front_foil_planform"}
    share = lower.mean()                                       # no point over the cap here
    assert not d.no_counterpart.any()
    assert s.against == (f"planform: front_foil_planform {(1 - share) * 100:.0f} %",
                         f"lower: lower {share * 100:.0f} %")
    assert dict(s.nearest) == pytest.approx({"planform/front_foil_planform": 1 - share,
                                             "lower/lower": share})


def test_the_default_cap_is_five_percent_of_the_lofts(tmp_path):
    _, made, found = _measured(_cat(tmp_path, PLANFORM))
    every = np.vstack([each.points for each in made.lofts.values()])
    longest = float((every.max(axis=0) - every.min(axis=0)).max())
    d, _ = found["front_foil"]
    assert d is not None and d.cap_m == pytest.approx(0.05 * longest, rel=1e-12)
    _, _, found = _measured(_cat(tmp_path / "b", PLANFORM), cap_m=0.002)
    d, s = found["front_foil"]
    assert d is not None and d.cap_m == 0.002 and s.no_counterpart > 0


def test_the_cap_does_not_apply_to_a_part_with_named_groups(tmp_path):
    # Ruling W26: in the guide craft, match names the group of the front foil.
    top = _cat(tmp_path)
    _, _, found = _measured(top)
    _, _, capped = _measured(top, cap_m=0.001)
    (d, s), (d_capped, s_capped) = found["front_foil"], capped["front_foil"]
    assert d is not None and d_capped is not None
    assert d.cap_m == d_capped.cap_m == math.inf
    assert s == s_capped and s.no_counterpart == 0 and s.points == len(d.distance_m)
    assert s.max_m is not None and s.max_m > 0.001                # points over 1 mm are in


def test_a_kept_distance_is_not_computed_again(tmp_path, monkeypatch):
    import igl

    calls = []
    original = igl.point_mesh_squared_distance

    def counted(*args):
        calls.append(len(args[0]))
        return original(*args)

    monkeypatch.setattr(igl, "point_mesh_squared_distance", counted)
    top = _cat(tmp_path, PLANFORM)
    craft = hs.craft.load(top)
    assert craft.plan is not None
    made = mesh_unchecked(craft.vessel, craft.plan)
    store = Store()
    first = hs.craft.distances(craft, made, tolerance_m=1e-3, store=store)
    assert calls
    count = len(calls)
    again = hs.craft.distances(craft, made, tolerance_m=1e-3, store=store)
    assert len(calls) == count                                # libigl is called zero times
    assert first.keys() == again.keys()
    for name, (d, s) in first.items():
        kept, summary_again = again[name]
        assert s == summary_again
        assert (d is None) == (kept is None) == (not s.measured)
        assert d is None or kept is None or np.array_equal(d.distance_m, kept.distance_m)
    hs.craft.distances(craft, made, tolerance_m=1e-3, cap_m=0.01, store=store)
    assert len(calls) > count                                  # another cap: computed again
    assert measure.KIND == "reference_distance"
    assert measure.KIND not in hs.store.ON_DISK


def test_the_order_of_the_group_names_does_not_make_a_second_key():
    points = np.zeros((2, 3))
    assert measure.key(points, [("k", ("B", "A"))], 0.05) == measure.key(
        points, [("k", ("A", "B"))], 0.05)
    assert measure.key(points, [("k", ("A",))], 0.05) != measure.key(
        points, [("k", ("A", "B"))], 0.05)


def test_the_notes_of_a_gomboc_part(tmp_path):
    plate = tmp_path / "plate.stl"
    plate.write_text(_plate_stl("plate", -100.0))
    keys = (f"\nreferences:\n  plate:\n    file: {plate}\n    unit: mm\n    axes: file_axes\n"
            "axes:\n  file_axes: {forward: +x, starboard: -y, down: -z, "
            "origin_m: [0.0, 0.0, 0.0]}\n")
    texts = {FRONT_FOIL: FRONT_FOIL.read_text() + keys}
    craft = hs.craft.load(FRONT_FOIL, texts=texts)
    made = mesh_unchecked(craft.vessel, display_plan(craft.vessel))
    _, s = hs.craft.distances(craft, made, tolerance_m=1e-3)["front_foil"]
    assert ("turned 2 degrees nose up about the quarter chord (from.incidence_deg)"
            in s.notes)
    assert not any("replaced" in note for note in s.notes)
    table = FRONT_FOIL.parent / "front_foil.stations.csv"
    rows = table.read_text().splitlines()
    texts[table] = "\n".join([rows[0] + ",chord_m", *(row + ",0.1" for row in rows[1:])]) + "\n"
    craft = hs.craft.load(FRONT_FOIL, texts=texts)
    made = mesh_unchecked(craft.vessel, display_plan(craft.vessel))
    _, s = hs.craft.distances(craft, made, tolerance_m=1e-3)["front_foil"]
    assert "3 rows with replaced cells (chord_m, twist or section in front_foil.stations.csv)" \
        in s.notes


def _hand_planform(*holes):
    """The planform of the catamaran (body axes, metres) as a `Reference` made by hand: six
    strips along y at the height of the leading edge, then a group with no triangle for each
    name of `holes` (2 of 2 faces gave no triangles)."""
    strips = []
    edges_m = np.linspace(-0.6, 0.6, 7)
    for k in range(6):
        corners = np.array([[0.05, edges_m[k], 0.4], [-0.15, edges_m[k], 0.4],
                            [-0.15, edges_m[k + 1], 0.4], [0.05, edges_m[k + 1], 0.4]])
        strips.append((f"strip_{k + 1}", corners, np.array([[0, 1, 2], [0, 2, 3]])))
    ref = _by_hand(*strips, *((hole, np.zeros((0, 3)), np.zeros((0, 3), dtype=np.int64))
                              for hole in holes), name="planform")
    groups = tuple(dataclasses.replace(group, faces=2, faces_with_no_triangles=2)
                   if group.name in holes else group for group in ref.groups)
    return dataclasses.replace(ref, groups=groups)


def test_against_names_at_most_four_groups_then_the_others(tmp_path):
    top = _cat(tmp_path, PLANFORM)
    craft = hs.craft.load(top)
    assert craft.plan is not None
    made = mesh_unchecked(craft.vessel, craft.plan)
    found = hs.craft.distances(craft, made, tolerance_m=1e-3,
                               references={"planform": _hand_planform()})
    _, s = found["front_foil"]
    assert len(s.nearest) == 6 and sum(share for _, share in s.nearest) == pytest.approx(1.0)
    assert [share for _, share in s.nearest] == sorted((share for _, share in s.nearest),
                                                       reverse=True)
    (text,) = s.against
    shown = [f"{name} {share * 100:.0f} %" for name, share in s.nearest[:4]]
    rest = sum(share for _, share in s.nearest[4:])
    assert text == f"planform: {', '.join(shown)}, others {rest * 100:.0f} %"
    assert re.fullmatch(r"planform: (strip_\d \d+ %, ){4}others \d+ %", text)


def test_a_matched_group_with_no_triangle_is_a_note_and_the_others_are_measured(tmp_path):
    # Review minor 3 and minor 8: through hs.craft.distances, with a reference made by hand.
    top = _cat(tmp_path, PLANFORM + "    match:\n      front_foil: [hole]\n")
    craft = hs.craft.load(top)
    assert craft.plan is not None
    made = mesh_unchecked(craft.vessel, craft.plan)
    found = hs.craft.distances(craft, made, tolerance_m=1e-3,
                               references={"planform": _hand_planform("hole")})
    d, s = found["front_foil"]
    assert d is None and not s.measured
    assert s.notes == (("references.planform: hole gave no triangles (each of their faces gave "
                        "none): the part is not measured against this reference"),)
    d, s = found["front_strut_stbd"]
    assert d is not None and s.measured
    assert ("planform: the group hole has 2 of 2 faces with no triangles: its surface is not "
            "complete") in s.notes


def test_the_notes_of_both_copies_of_a_mirrored_piece(tmp_path):
    _, _, found = _measured(_cat(tmp_path, PLANFORM))
    note = "1 row with replaced cells (chord_m, twist or section in rudder.stations.csv)"
    for side in ("stbd", "port"):
        _, s = found[f"rudder_{side}"]
        assert s.measured and note in s.notes
        _, s = found[f"elevator_{side}"]
        assert s.measured and not any("replaced" in each for each in s.notes)


def test_a_group_with_faces_that_gave_no_triangles_is_a_note():
    ref = _by_hand(("plate", *SQUARE))
    holed = dataclasses.replace(ref, groups=(dataclasses.replace(
        ref.groups[0], faces=3, faces_with_no_triangles=1),))
    importer = importlib.import_module("hydrosandbox.reference.distances")
    assert importer.lacking_notes("ref", holed, None) == (
        "ref: the group plate has 1 of 3 faces with no triangles: its surface is not complete",)
    assert importer.lacking_notes("ref", ref, None) == ()
    assert importer.lacking_notes("ref", holed, ("other",)) == ()


def test_the_records_are_read_only_and_hold_no_nan_for_a_part_that_is_not_measured():
    ref = _by_hand(("plate", *SQUARE))
    d = distance(np.array([[0.5, 0.5, -0.003]]), ref, cap_m=0.05)
    for array in (d.distance_m, d.group, d.no_counterpart):
        assert not array.flags.writeable
    with pytest.raises(dataclasses.FrozenInstanceError):
        d.cap_m = 1.0  # pyright: ignore[reportAttributeAccessIssue]
    s = summary("pod", None, tolerance_m=1e-3, against=(), notes=["a note"])
    assert isinstance(s, PartSummary) and not s.measured and s.notes == ("a note",)
    assert (s.mean_m, s.p95_m, s.max_m, s.within) == (None, None, None, None)
    json.dumps(dataclasses.asdict(s), allow_nan=False)        # no nan
    with pytest.raises(dataclasses.FrozenInstanceError):
        s.points = 3  # pyright: ignore[reportAttributeAccessIssue]
    far = distance(np.array([[0.5, 0.5, 1.0]]), ref, cap_m=0.05)
    s = summary("far", far, tolerance_m=1e-3, against=("ref",), notes=())
    assert s.measured and (s.points, s.no_counterpart) == (0, 1)
    assert (s.mean_m, s.p95_m, s.max_m, s.within) == (None, None, None, None)
    with pytest.raises(InvalidDefinition, match="tolerance_m"):
        summary("far", far, tolerance_m=-1.0, against=(), notes=())
    assert isinstance(d, Distance)


def test_points_that_are_not_finite_are_refused():
    ref = _by_hand(("plate", *SQUARE))
    with pytest.raises(HsError, match="finite"):
        distance(np.array([[0.5, math.nan, 0.0]]), ref, cap_m=0.05)
    with pytest.raises(HsError, match=r"\(n, 3\)"):
        distance(np.zeros((2, 2)), ref, cap_m=0.05)
    empty = distance(np.zeros((0, 3)), ref, cap_m=0.05)
    assert empty.distance_m.shape == (0,)


# The distance of the parts of a mesh (hs.reference.distances): built objects, no craft file


D_M = 0.004
"""The move of the reference along z in the tests of a moved reference, metres."""
IDENTITY = hs.cad.AxesMap("+x", "+y", "+z", (0.0, 0.0, 0.0))
"""The axes of an STL file written in body axes."""


@pytest.fixture(scope="module")
def boat_mesh():
    boat = hs.reference_boat()
    plan = hs.MeshPlan.for_vessel(boat, dt_s=0.005, reference_speed_ms=6.0,
                                  speed_range_ms=(4.0, 10.0))
    return hs.mesh(boat, plan)


def _loft_stl(path, made, name, dz_m=0.0):
    """A text STL of the loft `made` (body axes, metres), moved by `dz_m` along z. The values
    are written with `repr`, so that the read gives the same float64 values."""
    points = (made.points + np.array([0.0, 0.0, dz_m])).tolist()
    lines = [f"solid {name}"]
    for triangle in _skin(made):
        lines += ["  facet normal 0 0 0", "    outer loop"]
        lines += [f"      vertex {points[k][0]!r} {points[k][1]!r} {points[k][2]!r}"
                  for k in triangle]
        lines += ["    endloop", "  endfacet"]
    lines.append(f"endsolid {name}")
    path.write_text("\n".join(lines) + "\n")
    return path


def _spec(path, name="ref", match=None):
    return hs.reference.ReferenceSpec(name, path, "m", IDENTITY, True, match or {}, None)


def test_a_part_against_the_stl_of_its_own_loft(tmp_path, boat_mesh):
    stl = _loft_stl(tmp_path / "elevator.stl", boat_mesh.lofts["elevator"], "elevator")
    found = hs.reference.distances([_spec(stl)], boat_mesh, tolerance_m=1e-3)
    assert list(found) == list(boat_mesh.lofts)
    d, s = found["elevator"]
    assert d is not None and len(d.distance_m) == len(boat_mesh.lofts["elevator"].points)
    assert d.distance_m.max() < 1e-9
    assert s.measured and s.max_m is not None and s.max_m < 1e-9 and s.within == 1.0
    assert s.against == ("ref: elevator 100 %",) and s.notes == ()


def test_a_moved_reference_gives_the_move(tmp_path, boat_mesh):
    # Ruling R2: each distance is at most the move; the part is outside a tolerance of d / 100.
    stl = _loft_stl(tmp_path / "elevator.stl", boat_mesh.lofts["elevator"], "elevator", D_M)
    spec = _spec(stl, match={"elevator": ("elevator",)})
    d, s = hs.reference.distances([spec], boat_mesh, tolerance_m=D_M / 100)["elevator"]
    assert d is not None and d.cap_m == math.inf
    assert (d.distance_m <= D_M + 1e-9).all()
    assert d.distance_m.max() > 0.0
    assert s.max_m is not None and s.max_m > D_M / 100
    assert s.within is not None and s.within < 1.0
    assert s.against == ("ref: elevator",)


def test_a_match_part_that_the_mesh_does_not_have(tmp_path, boat_mesh):
    stl = _loft_stl(tmp_path / "elevator.stl", boat_mesh.lofts["elevator"], "elevator")
    spec = _spec(stl, match={"elevatr": ("elevator",), "front_foil": ()})
    with pytest.raises(hs.UnknownKeys, match="elevatr") as caught:
        hs.reference.distances([spec], boat_mesh, tolerance_m=1e-3)
    assert caught.value.data["unknown"] == ["elevatr"]
    assert caught.value.data["nearest"] == {"elevatr": "elevator"}


def test_a_match_group_that_the_reference_does_not_have(tmp_path, boat_mesh):
    # Ruling R4: a wrong group name is refused, with the nearest group name.
    stl = _loft_stl(tmp_path / "elevator.stl", boat_mesh.lofts["elevator"], "elevator")
    spec = _spec(stl, match={"elevator": ("elevatr",)})
    with pytest.raises(hs.UnknownKeys) as caught:
        hs.reference.distances([spec], boat_mesh, tolerance_m=1e-3)
    message = str(caught.value)
    assert "`ref`" in message and "elevator.stl" in message
    assert "`elevatr`" in message and "Did you mean `elevator`?" in message


def test_a_match_group_near_no_group_lists_the_groups(tmp_path, boat_mesh):
    stl = _loft_stl(tmp_path / "elevator.stl", boat_mesh.lofts["elevator"], "elevator")
    spec = _spec(stl, match={"rudder": ("xyzzy",)})
    with pytest.raises(hs.UnknownKeys) as caught:
        hs.reference.distances([spec], boat_mesh, tolerance_m=1e-3)
    message = str(caught.value)
    assert "`xyzzy`" in message and "Its groups: elevator." in message
    assert "Did you mean" not in message


def test_a_cap_below_the_move(tmp_path, boat_mesh):
    stl = _loft_stl(tmp_path / "elevator.stl", boat_mesh.lofts["elevator"], "elevator", D_M)
    cap_m = D_M / 2
    d, s = hs.reference.distances([_spec(stl)], boat_mesh, tolerance_m=1e-3,
                                  cap_m=cap_m)["elevator"]
    assert d is not None and d.cap_m == cap_m
    assert np.array_equal(d.no_counterpart, d.distance_m > cap_m)
    assert s.no_counterpart == int(np.count_nonzero(d.distance_m > cap_m)) > 0
    assert s.max_m is not None and s.max_m <= cap_m
    assert s.points + s.no_counterpart == len(d.distance_m)


def test_a_second_call_with_the_store_reads_no_file_again(tmp_path, boat_mesh, monkeypatch):
    # The file reader (`hydrosandbox.reference.stl.read`) and libigl are counted: `read` itself
    # is called each time, and it takes the triangles from the store.
    import igl

    files, measures = [], []
    stl_module = importlib.import_module("hydrosandbox.reference.stl")
    read_file, measure_points = stl_module.read, igl.point_mesh_squared_distance

    def counted_read(*args):
        files.append(args[0])
        return read_file(*args)

    def counted_measure(*args):
        measures.append(len(args[0]))
        return measure_points(*args)

    monkeypatch.setattr(stl_module, "read", counted_read)
    monkeypatch.setattr(igl, "point_mesh_squared_distance", counted_measure)
    stl = _loft_stl(tmp_path / "elevator.stl", boat_mesh.lofts["elevator"], "elevator", D_M)
    store = Store()
    first = hs.reference.distances([_spec(stl)], boat_mesh, tolerance_m=1e-3, store=store)
    assert len(files) == 1 and measures
    count = len(measures)
    again = hs.reference.distances([_spec(stl)], boat_mesh, tolerance_m=1e-3, store=store)
    assert len(files) == 1 and len(measures) == count
    assert first.keys() == again.keys()
    for name, (d, s) in first.items():
        kept, s_again = again[name]
        assert s == s_again and d is not None and kept is not None
        assert np.array_equal(d.distance_m, kept.distance_m)


def test_a_part_with_no_group_in_match_is_not_measured(tmp_path, boat_mesh):
    stl = _loft_stl(tmp_path / "elevator.stl", boat_mesh.lofts["elevator"], "elevator")
    spec = _spec(stl, match={"front_strut": ()})
    found = hs.reference.distances([spec], boat_mesh, tolerance_m=1e-3)
    d, s = found["front_strut"]
    assert d is None and not s.measured and s.against == () and s.nearest == ()
    assert (s.points, s.mean_m, s.p95_m, s.max_m, s.within) == (0, None, None, None, None)
    assert s.notes == ("an empty match list in references.ref",)
    d, s = found["rudder"]
    assert d is not None and s.measured


# Ruling W3: the points of a part are all vertices of its loft


def _end_faces_add_no_vertex(vessel, made):
    for part in scene(vessel, made).parts:
        quads = np.delete(part.loft_quads, [k for r in part.end_quads for k in r], axis=0)
        tris = np.delete(part.loft_tris, [k for r in part.end_faces for k in r], axis=0)
        used = np.union1d(quads.ravel(), tris.ravel())
        assert used.tolist() == list(range(len(part.loft_points))), part.name
        if part.kind != "pod":
            assert len(part.end_faces[0]) + len(part.end_quads[0]) > 0, part.name


def test_the_end_faces_of_a_loft_add_no_vertex_of_their_own():
    boat = hs.reference_boat()
    plan = hs.MeshPlan.for_vessel(boat, dt_s=0.005, reference_speed_ms=6.0,
                                  speed_range_ms=(4.0, 10.0))
    _end_faces_add_no_vertex(boat, hs.mesh(boat, plan))
    craft = hs.craft.load(MINIPOC)
    assert craft.plan is not None
    _end_faces_add_no_vertex(craft.vessel, mesh_unchecked(craft.vessel, craft.plan))


def test_a_missing_libigl_names_the_package_and_the_pixi_line(monkeypatch):
    # As for OCP and rhino3dm: InvalidDefinition with the pixi line and the pip extra.
    import builtins

    real = builtins.__import__

    def no_igl(name, *args, **kwargs):
        if name == "igl":
            raise ImportError("no module named igl")
        return real(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", no_igl)
    with pytest.raises(InvalidDefinition, match=r"pip install 'hydrosandbox\[distance\]'") as error:
        distance(np.zeros((1, 3)), _by_hand(("square", *SQUARE)), cap_m=1.0)
    assert error.value.data["package"] == "libigl"
    assert error.value.data["pixi_line"] == measure.IGL_PIXI_LINE
    assert any(line.startswith(measure.IGL_PIXI_LINE) for line in (ROOT / "pixi.toml").read_text().splitlines())
