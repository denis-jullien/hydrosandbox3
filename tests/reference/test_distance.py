# tests/reference/test_distance.py
"""The distance of the built parts to a reference (design 7.4 of the studio workbench):
`hs.reference.distance`, `hs.reference.summary` (module `hydrosandbox.reference.measure`)
and `hs.reference.distances`.

The references of the point tests are made by hand (a `ReferenceMesh` record). The tests of
`hs.reference.distances` use the reference boat and an STL file of the loft of one of its
parts. No test here reads a STEP file (`tests/vessels/test_minipoc_reference.py` does).
"""

import dataclasses
import importlib
import json
import math
import re
from pathlib import Path

import numpy as np
import pytest
from built_crafts import typed_minipoc

import hydrosandbox as hs
from hydrosandbox.errors import HsError, InvalidDefinition
from hydrosandbox.export import scene
from hydrosandbox.mesh.loft import loft
from hydrosandbox.reference import (
    Distance,
    Group,
    PartSummary,
    ReferenceMesh,
    distance,
    measure,
    summary,
)
from hydrosandbox.reference.distances import CAP_OF_SIZE, NEAREST_SHOWN
from hydrosandbox.store import Store

ROOT = Path(__file__).resolve().parents[2]
SQUARE = (np.array([[0.0, 0.0, 0.0], [1.0, 0.0, 0.0], [1.0, 1.0, 0.0], [0.0, 1.0, 0.0]]),
          np.array([[0, 1, 2], [0, 2, 3]]))
"""A square of 1 m in the plane z = 0, as two triangles."""


def _by_hand(*groups, name="ref", deflection_m=None):
    """A `ReferenceMesh` made by hand: one group for each `(name, points, triangles)`."""
    points, triangles, made, group = [], [], [], []
    at_point = at_triangle = 0
    for k, (label, p, t) in enumerate(groups):
        points.append(np.asarray(p, dtype=np.float64))
        triangles.append(np.asarray(t, dtype=np.int64) + at_point)
        made.append(Group(label, (), None, True, at_triangle, len(t)))
        group.append(np.full(len(t), k, dtype=np.int32))
        at_point += len(p)
        at_triangle += len(t)
    return ReferenceMesh(name, np.vstack(points), np.vstack(triangles), np.concatenate(group),
                     tuple(made), deflection_m, ())


def _moved(square, dz):
    return square[0] + np.array([0.0, 0.0, dz]), square[1]


def _skin(made):
    """The triangles of a loft: each quad as two triangles, then the triangles."""
    quads = made.quads
    return np.vstack([quads[:, [0, 1, 2]], quads[:, [0, 2, 3]], made.tris])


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


def test_the_order_of_the_group_names_does_not_make_a_second_key():
    points = np.zeros((2, 3))
    assert measure.key(points, [("k", ("B", "A"))], 0.05) == measure.key(
        points, [("k", ("A", "B"))], 0.05)
    assert measure.key(points, [("k", ("A",))], 0.05) != measure.key(
        points, [("k", ("A", "B"))], 0.05)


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
IDENTITY = hs.Placement((0.0, 0.0, 0.0), hs.Axes.BODY, "m")
"""The placement of an STL file written in body axes and metres."""


@pytest.fixture(scope="module")
def boat_mesh():
    boat = hs.reference_boat()
    plan = hs.Solve(dt_s=0.005, reference_speed_ms=6.0, speed_range_ms=(4.0, 10.0))
    return hs.mesh(boat, plan)


def _loft_stl(path, made, name, dz_m=0.0, keep=None):
    """A text STL of the loft `made` (body axes, metres), moved by `dz_m` along z; with `keep`
    (a mask of the triangles of `_skin(made)`), only those triangles. The values are written
    with `repr`, so that the read gives the same float64 values."""
    points = (made.points + np.array([0.0, 0.0, dz_m])).tolist()
    triangles = _skin(made) if keep is None else _skin(made)[keep]
    lines = [f"solid {name}"]
    for triangle in triangles:
        lines += ["  facet normal 0 0 0", "    outer loop"]
        lines += [f"      vertex {points[k][0]!r} {points[k][1]!r} {points[k][2]!r}"
                  for k in triangle]
        lines += ["    endloop", "  endfacet"]
    lines.append(f"endsolid {name}")
    path.write_text("\n".join(lines) + "\n")
    return path


def _spec(path, name="ref", match=None):
    """An `hs.Reference` named `name` in body axes. The name of a reference is the stem of its
    file: the file `path` is moved to `<name><suffix>` in its folder. A missing file is made
    empty: the test gives the triangles by hand (`references=`), or it tests a check that comes
    before a read."""
    path = Path(path)
    named = path.with_name(f"{name}{path.suffix}")
    if path.is_file():
        path.replace(named)
    elif not named.is_file():
        named.write_bytes(b"")
    return hs.Reference(named, IDENTITY, match=match)


def test_a_part_against_the_stl_of_its_own_loft(tmp_path, boat_mesh):
    stl = _loft_stl(tmp_path / "elevator.stl", boat_mesh.lofts["elevator"], "elevator")
    found = hs.reference.distances([_spec(stl)], boat_mesh, tolerance_m=1e-3)
    assert list(found) == list(boat_mesh.lofts)
    d, s = found["elevator"]
    assert d is not None and len(d.distance_m) == len(boat_mesh.lofts["elevator"].points)
    assert d.distance_m.max() < 1e-9
    assert s.measured and s.max_m is not None and s.max_m < 1e-9 and s.within == 1.0
    assert s.against == ("ref: elevator 100 %",) and s.notes == ()


def test_with_a_craft_a_group_with_the_name_of_an_element_is_matched_to_its_part(tmp_path,
                                                                                boat_mesh):
    # Design 7.3 (stage 3, Task 7): with a craft, a group of the file whose name is the name of an
    # element of a part is matched to that part (the one element of a typed part has the name of
    # the part); `match` gives the rest. A list of references has no parts: all groups.
    stl = _loft_stl(tmp_path / "elevator.stl", boat_mesh.lofts["elevator"], "elevator")
    spec = _spec(stl)
    boat = hs.reference_boat()
    craft = hs.Craft(boat.name, boat.parts, body=boat.body, actuators=boat.actuators,
                     references=[spec])
    found = hs.reference.distances(craft, boat_mesh, tolerance_m=1e-3)
    d, s = found["elevator"]
    assert d is not None and d.cap_m == math.inf and s.against == ("ref: elevator",)
    d, s = found["rudder"]  # no group has the name of its element: all groups, with the cap
    assert d is not None and d.cap_m == _default_cap(boat_mesh)
    d, s = hs.reference.distances([spec], boat_mesh, tolerance_m=1e-3)["elevator"]
    assert d is not None and d.cap_m == _default_cap(boat_mesh)
    assert s.against == ("ref: elevator 100 %",)
    # `match` comes first: an empty list for the part is "not measured"
    matched = _spec(tmp_path / "ref.stl", match={"elevator": ()})
    craft = hs.Craft(boat.name, boat.parts, body=boat.body, actuators=boat.actuators,
                     references=[matched])
    d, s = hs.reference.distances(craft, boat_mesh, tolerance_m=1e-3)["elevator"]
    assert d is None and not s.measured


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


def test_two_references_of_one_name_are_refused_before_a_file_is_read(tmp_path, boat_mesh):
    # The references are kept by their name: with two of one name, the second file would
    # replace the first with no message. The files are empty: the check comes before a read of
    # the triangles.
    specs = [_spec(tmp_path / "a.stl", name="ref"), _spec(tmp_path / "b.stl", name="ref"),
             _spec(tmp_path / "c.stl", name="other")]
    with pytest.raises(hs.DuplicateName, match="ref") as caught:
        hs.reference.distances(specs, boat_mesh, tolerance_m=1e-3)
    assert caught.value.data["duplicates"] == ["ref"]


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
    assert "`ref`" in message and "ref.stl" in message  # the file of the reference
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
    # The file reader (`hydrosandbox.stl.read`) and libigl are counted: `read` itself
    # is called each time, and it takes the triangles from the store.
    import igl

    files, measures = [], []
    reader_module = importlib.import_module("hydrosandbox.reference.reader")
    read_file, measure_points = reader_module.read_stl, igl.point_mesh_squared_distance

    def counted_read(*args):
        files.append(args[0])
        return read_file(*args)

    def counted_measure(*args):
        measures.append(len(args[0]))
        return measure_points(*args)

    monkeypatch.setattr(reader_module, "read_stl", counted_read)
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


# Ruling R6 of stage 0: the behaviours of `hs.reference.distances` that only the tests through
# the YAML loader had (commit 6f546ba), on the reference boat.


def _default_cap(made):
    """The default cap of `distances`: `CAP_OF_SIZE` of the longest side of the box of all
    lofts of the mesh `made`."""
    every = np.vstack([each.points for each in made.lofts.values()])
    return CAP_OF_SIZE * float((every.max(axis=0) - every.min(axis=0)).max())


def _strips(made, count, name="strips"):
    """The loft `made` as a `ReferenceMesh` made by hand with `count` groups `strip_1` ...: the
    triangles of `_skin(made)` in the order of the y of their centre, cut in `count` parts of
    about the same size. Each group holds the points of the loft."""
    triangles = _skin(made)
    order = np.argsort(made.points[triangles].mean(axis=1)[:, 1], kind="stable")
    return _by_hand(*((f"strip_{k + 1}", made.points, triangles[part])
                      for k, part in enumerate(np.array_split(order, count))), name=name)


def test_two_references_the_smallest_distance_wins(tmp_path, boat_mesh):
    # `level` holds the starboard half of the elevator at its place, `moved` all of it moved by
    # D_M: a starboard point is on `level` (0 m) and a port point farther than D_M from the
    # centre plane is nearer to `moved` (at most D_M) than to `level` (more than D_M).
    elevator = boat_mesh.lofts["elevator"]
    starboard = (elevator.points[_skin(elevator)][:, :, 1] >= 0.0).all(axis=1)
    level = _spec(_loft_stl(tmp_path / "level.stl", elevator, "elevator_stbd", keep=starboard),
                  name="level")
    moved = _spec(_loft_stl(tmp_path / "moved.stl", elevator, "elevator", D_M), name="moved")
    d, s = hs.reference.distances([level, moved], boat_mesh, tolerance_m=1e-3)["elevator"]
    assert d is not None and d.cap_m == _default_cap(boat_mesh) > D_M
    each = [distance(elevator.points, hs.reference.read(spec), cap_m=d.cap_m).distance_m
            for spec in (level, moved)]
    assert np.array_equal(d.distance_m, np.minimum(each[0], each[1]))
    on_level = each[0] <= each[1]                   # a tie goes to the first reference
    assert on_level.any() and (~on_level).any()     # each reference wins somewhere
    assert (on_level[elevator.points[:, 1] >= 0.0]).all()
    assert (~on_level[elevator.points[:, 1] < -D_M]).all()
    assert d.groups == ("level/elevator_stbd", "moved/elevator")
    assert {d.groups[k] for k in d.group[on_level]} == {"level/elevator_stbd"}
    assert {d.groups[k] for k in d.group[~on_level]} == {"moved/elevator"}
    assert not d.no_counterpart.any()               # each distance is at most D_M, under the cap
    share = float(on_level.mean())
    assert s.against == (f"level: elevator_stbd {share * 100:.0f} %",
                         f"moved: elevator {(1 - share) * 100:.0f} %")
    assert dict(s.nearest) == pytest.approx({"level/elevator_stbd": share,
                                             "moved/elevator": 1 - share})


def test_the_default_cap_is_a_share_of_the_size_of_the_lofts(tmp_path, boat_mesh):
    elevator = boat_mesh.lofts["elevator"]
    cap_m = _default_cap(boat_mesh)
    assert D_M < cap_m
    near = _spec(_loft_stl(tmp_path / "near.stl", elevator, "elevator", D_M))
    d, s = hs.reference.distances([near], boat_mesh, tolerance_m=1e-3)["elevator"]
    assert d is not None and d.cap_m == pytest.approx(cap_m, rel=1e-12)
    assert not d.no_counterpart.any() and s.points == len(elevator.points)
    # Moved by its own height and two caps, the loft is farther than two caps from each point.
    height_m = float(np.ptp(elevator.points[:, 2]))
    far = _spec(_loft_stl(tmp_path / "far.stl", elevator, "elevator", height_m + 2 * cap_m))
    d, s = hs.reference.distances([far], boat_mesh, tolerance_m=1e-3)["elevator"]
    assert d is not None and d.cap_m == pytest.approx(cap_m, rel=1e-12)
    assert (d.distance_m >= 2 * cap_m - 1e-9).all()
    assert np.array_equal(d.no_counterpart, d.distance_m > d.cap_m) and d.no_counterpart.all()
    assert (s.points, s.no_counterpart) == (0, len(elevator.points))
    assert (s.mean_m, s.p95_m, s.max_m, s.within) == (None, None, None, None)
    assert s.against == ("ref: no point within the cap",) and s.nearest == ()


@pytest.mark.parametrize("count", [NEAREST_SHOWN, NEAREST_SHOWN + 2])
def test_against_names_at_most_the_groups_shown_then_the_others(tmp_path, boat_mesh, count):
    elevator = boat_mesh.lofts["elevator"]
    strips = _strips(elevator, count)
    found = hs.reference.distances([_spec(tmp_path / "strips.stl", name="strips")], boat_mesh,
                                   tolerance_m=1e-3,
                                   reference_meshes={"strips": strips})
    _, s = found["elevator"]
    assert len(s.nearest) == count                  # each strip holds nearest triangles
    assert sum(share for _, share in s.nearest) == pytest.approx(1.0)
    assert [share for _, share in s.nearest] == sorted((share for _, share in s.nearest),
                                                       reverse=True)
    (text,) = s.against
    shown = [f"{name} {share * 100:.0f} %" for name, share in s.nearest[:NEAREST_SHOWN]]
    if count <= NEAREST_SHOWN:
        assert text == f"strips: {', '.join(shown)}"
        assert "others" not in text
    else:
        rest = sum(share for _, share in s.nearest[NEAREST_SHOWN:])
        assert text == f"strips: {', '.join(shown)}, others {rest * 100:.0f} %"
        assert re.fullmatch(rf"strips: (strip_\d \d+ %, ){{{NEAREST_SHOWN}}}others \d+ %", text)


def test_a_matched_group_with_no_triangle_is_a_note_and_the_others_are_measured(tmp_path,
                                                                                boat_mesh):
    elevator = boat_mesh.lofts["elevator"]
    made = _by_hand(("elevator", elevator.points, _skin(elevator)),
                    ("hole", np.zeros((0, 3)), np.zeros((0, 3), dtype=np.int64)))
    groups = tuple(dataclasses.replace(group, faces=2, faces_with_no_triangles=2)
                   if group.name == "hole" else group for group in made.groups)
    made = dataclasses.replace(made, groups=groups)
    spec = _spec(tmp_path / "ref.stl", match={"elevator": ("hole",)})
    found = hs.reference.distances([spec], boat_mesh, tolerance_m=1e-3,
                                    reference_meshes={"ref": made})
    d, s = found["elevator"]
    assert d is None and not s.measured and s.against == () and s.nearest == ()
    assert (s.points, s.mean_m, s.p95_m, s.max_m, s.within) == (0, None, None, None, None)
    assert s.notes == (("references.ref: hole gave no triangles (each of their faces gave "
                        "none): the part is not measured against this reference"),)
    d, s = found["rudder"]
    assert d is not None and s.measured
    assert ("ref: the group hole has 2 of 2 faces with no triangles: its surface is not "
            "complete") in s.notes


# Fix round 1 of stage 0 (ruling R7): two more behaviours of the tests of commit 6f546ba.


def test_a_part_with_an_empty_list_in_one_reference_is_measured_against_the_other(tmp_path,
                                                                                    boat_mesh):
    elevator = boat_mesh.lofts["elevator"]
    first = _spec(_loft_stl(tmp_path / "first.stl", elevator, "elevator"), name="first",
                  match={"elevator": ()})
    second = _spec(_loft_stl(tmp_path / "second.stl", elevator, "elevator", D_M), name="second")
    found = hs.reference.distances([first, second], boat_mesh, tolerance_m=1e-3)
    d, s = found["elevator"]
    assert d is not None and s.measured
    alone = distance(elevator.points, hs.reference.read(second), cap_m=d.cap_m)
    assert np.array_equal(d.distance_m, alone.distance_m) and d.groups == ("elevator",)
    assert s.against == ("second: elevator 100 %",)
    assert "an empty match list in references.first" not in s.notes
    assert s.points == len(elevator.points)            # each distance is at most D_M < the cap
    d, s = found["rudder"]                              # not in match: against both references
    assert d is not None and s.measured and [text.split(":")[0] for text in s.against] == [
        "first", "second"]


def test_a_kept_distance_with_another_cap_is_computed_again(tmp_path, boat_mesh, monkeypatch):
    import igl

    calls = []
    original = igl.point_mesh_squared_distance

    def counted(*args):
        calls.append(len(args[0]))
        return original(*args)

    monkeypatch.setattr(igl, "point_mesh_squared_distance", counted)
    stl = _loft_stl(tmp_path / "elevator.stl", boat_mesh.lofts["elevator"], "elevator", D_M)
    store = Store()
    first = hs.reference.distances([_spec(stl)], boat_mesh, tolerance_m=1e-3, store=store)
    assert calls
    count = len(calls)
    hs.reference.distances([_spec(stl)], boat_mesh, tolerance_m=1e-3, cap_m=D_M / 2,
                           store=store)
    assert len(calls) > count                                  # another cap: computed again
    count = len(calls)
    again = hs.reference.distances([_spec(stl)], boat_mesh, tolerance_m=1e-3, store=store)
    assert len(calls) == count                                 # the first cap: kept
    assert first.keys() == again.keys()
    for name, (d, s) in first.items():
        kept, s_again = again[name]
        assert s == s_again and d is not None and kept is not None
        assert np.array_equal(d.distance_m, kept.distance_m)
    assert measure.KIND == "reference_distance"
    assert measure.KIND in hs.store.ON_DISK                    # I.32: on disk with a folder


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
    plan = hs.Solve(dt_s=0.005, reference_speed_ms=6.0, speed_range_ms=(4.0, 10.0))
    _end_faces_add_no_vertex(boat, hs.mesh(boat, plan))
    # The frozen typed MiniPOC has pods, which the reference boat does not have.
    vessel, plan = typed_minipoc()
    assert any(isinstance(part, hs.Pod) for part in vessel.parts)
    _end_faces_add_no_vertex(vessel, hs.mesh_unchecked(vessel, plan))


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
