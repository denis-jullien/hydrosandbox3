# tests/definition/test_typed_shape.py
"""The typed shape: its contract on each lifting part of each typed craft of the baseline, and on
parts made here (stage 1 of the craft in Python, Tasks 2 and 4). The values of the station rule
are in `tests/definition/test_station_rule.py` and `tests/baseline`; the comparison tests of
Task 2 with the functions of stage 0 went with those functions (Task 4)."""

import dataclasses
import functools
import inspect
import math
import pickle
import re
from copy import deepcopy

import numpy as np
import pytest

import hydrosandbox as hs
from hydrosandbox.definition.shape import AirfoilRun
from hydrosandbox.definition.typed_shape import TypedShape, typed_shape
from hydrosandbox.errors import HsError, InvalidDefinition, InvalidGeometry
from hydrosandbox.mesh.gates import _SAME_DIRECTION
from hydrosandbox.mesh.loft import _STRAIGHT
from tests.baseline.crafts import CAD_CRAFTS, FILE_CRAFTS, crafts
from tests.baseline.record import FRAME_ARRAYS

SAVED = ("saved_minipoc", "saved_kitefoil", *CAD_CRAFTS)
"""Slow to load (the frozen typed MiniPOC and kitefoil). A craft of `CAD_CRAFTS` opens a STEP
file (about 100 s): its test in `tests/baseline` has the mark `cad_slow`."""
NAMES = [name for name in crafts() if name not in SAVED and name not in FILE_CRAFTS]
"""The typed crafts of the baseline: the crafts of the craft files (`FILE_CRAFTS`) are not
typed."""

X = np.linspace(0, 1, 9)
"""The `x` of the recorder of Task 1 (`shape_arrays`); its `eta` is made in each test."""
S = 0.5 * (1 - np.cos(np.linspace(0, np.pi, 21)))
N4412 = hs.Airfoil.naca4("4412")
N0012 = hs.Airfoil.naca4("0012")


@functools.cache
def lifting(name):
    vessel, _ = crafts()[name]()
    return vessel.lifting_parts()


def same(new, old):
    """Bit for bit: the same dtype, shape and bytes (stricter than `np.array_equal`, which does
    not see the sign of a zero)."""
    new, old = np.asarray(new), np.asarray(old)
    assert new.dtype == old.dtype and new.shape == old.shape, (new.dtype, new.shape, old.dtype, old.shape)
    assert new.tobytes() == old.tobytes()


def raised(call):
    """The `HsError` that `call` raises."""
    with pytest.raises(HsError) as caught:
        call()
    return caught.value


def same_error(new, old):
    assert type(new) is type(old)
    assert str(new) == str(old)
    assert new.data == old.data


def foil(name, edges, chords=(0.1, 0.1, 0.1), airfoils=None):
    airfoils = airfoils or (N0012,) * len(edges)
    return hs.Foil(name, sections=tuple(
        hs.Section(edge, chord, airfoil) for edge, chord, airfoil in zip(edges, chords, airfoils, strict=True)))


# Each lifting part of each typed craft


@pytest.mark.parametrize("name", NAMES)
def test_the_span_measure_is_kept_and_read_only(name):
    for part in lifting(name):
        shape = part.shape
        assert isinstance(shape, hs.Shape) and isinstance(shape, hs.TypedShape)
        assert shape.owner == f"{'foil' if isinstance(part, hs.Foil) else 'strut'} {part.name!r}"
        assert shape.declared_at == part.declared_at
        assert shape.stations is shape.stations and not shape.stations.flags.writeable
        assert shape.stations[0] == 0.0 and shape.stations[-1] == 1.0
        assert type(shape.length_m) is float and type(shape.mean_chord_m) is float
        frames = typed_shape(part).frames
        assert typed_shape(part) is part.shape and frames is typed_shape(part).frames
        for array in FRAME_ARRAYS:
            assert not getattr(frames, array).flags.writeable


@pytest.mark.parametrize("name", NAMES)
def test_the_station_at_a_section_is_the_row_of_the_frames(name):
    for part in lifting(name):
        shape, frames = part.shape, typed_shape(part).frames
        chord = frames.c()
        n = len(part.sections)
        asked = [(float(shape.stations[k]), k) for k in range(n)] + [(0.0, 0), (1.0, n - 1)]
        for eta, k in asked:
            station = shape.station(eta)
            assert station.eta == eta
            same(station.le_m, frames.edge[k])
            same(np.float64(station.chord_m), frames.chord_m[k])
            same(np.float64(station.twist_rad), frames.twist_rad[k])
            same(station.lateral, frames.m[k])
            same(station.chord, chord[k])


def _holds_bends_today(part):
    """The stations that `loft._holds_bends` marks: its rule before Task 3, on the frames of the
    shape. This checks the rows that each corner reads (`k` and `k - 1 : k + 1`); the baseline
    holds the values (`bends/*`)."""
    frames = typed_shape(part).frames
    turn = np.max(np.abs(np.diff(frames.lateral, axis=0)), axis=1, initial=0.0)
    bent = np.abs(frames.sigma - 1.0) > _STRAIGHT
    bent[1:-1] |= turn > _STRAIGHT
    return [int(k) for k in np.flatnonzero(bent)]


def _normals_cosines_today(part):
    """The `cosines` of `gates.normals`: its rule before Task 3, on the frames of the shape.
    This checks the row that each corner reads (`k - 1`); the baseline holds the values
    (`mesh/gate/normals/*`)."""
    lateral = typed_shape(part).frames.lateral
    return np.clip(np.sum(lateral[1:] * lateral[:-1], axis=1), -1.0, 1.0)


def _normals_today(part):
    """The stations that `gates.normals` marks as bent: its rule before Task 3, on the frames of
    the shape. This checks the rows that each corner reads; the baseline holds the values
    (`mesh/gate/normals/*`)."""
    cosines = _normals_cosines_today(part)
    return [int(k) for k in np.flatnonzero(cosines < 1.0 - _SAME_DIRECTION) + 1]


def _turns_today(part):
    """`np.arccos(cosines)` of `lattice._kinks`: its lines, as they were before Task 3, with the
    segment lengths of `segment_lengths_m` of stage 0 from the leading edges."""
    edges = np.array([section.le_m for section in part.sections], dtype=np.float64)
    lengths = np.linalg.norm(np.diff(edges, axis=0), axis=1)
    along = np.diff(edges, axis=0) / lengths[:, None]
    cosines = np.clip(np.sum(along[:-1] * along[1:], axis=1), -1.0, 1.0)
    return np.arccos(cosines)


@pytest.mark.parametrize("name", NAMES)
def test_the_corners_give_the_kinks_and_the_bends_of_stage_0(name):
    found = 0
    for part in lifting(name):
        shape = part.shape
        corners = shape.corners
        assert shape.corners is corners  # kept
        stations = list(shape.stations)
        index = {corner.eta: stations.index(corner.eta) for corner in corners}
        for corner in corners:
            k = index[corner.eta]
            assert 0 < k < len(part.sections) - 1 and corner.where == f"section {k}"
            assert corner.lateral.shape == (2, 3)
        holds = sorted(index[c.eta] for c in corners
                       if abs(c.mitre - 1.0) > _STRAIGHT or np.max(np.abs(np.diff(c.lateral, axis=0))) > _STRAIGHT)
        assert holds == _holds_bends_today(part)
        normals = sorted(index[c.eta] for c in corners if c.lateral_cos < 1.0 - _SAME_DIRECTION)
        assert normals == _normals_today(part)
        found += len(holds)
        # Each value of each corner is the value of stage 0, bit for bit; each inner section with no
        # corner has no turn, a mitre of 1 and two equal lateral directions (the rule of the table).
        frames, turns, cosines = typed_shape(part).frames, _turns_today(part), _normals_cosines_today(part)
        at = {index[c.eta]: c for c in corners}
        for k in range(1, len(part.sections) - 1):
            if k in at:
                corner = at[k]
                same(np.float64(corner.turn_rad), turns[k - 1])
                same(np.float64(corner.mitre), frames.sigma[k])
                same(corner.lateral, frames.lateral[k - 1 : k + 1])
                same(np.float64(corner.lateral_cos), cosines[k - 1])
            else:
                assert turns[k - 1] == 0.0 and frames.sigma[k] == 1.0
                assert frames.lateral[k - 1].tobytes() == frames.lateral[k].tobytes()
    if name == "hard_part":
        # Written out, not from the frames: the foil bends at sections 2 (40 degrees) and 3
        # (10 degrees), and the mast is straight (the measure of Task 1).
        assert found == 2
        wing, mast = lifting(name)
        stations = list(wing.shape.stations)
        assert [stations.index(c.eta) for c in wing.shape.corners] == [2, 3]
        assert [c.where for c in wing.shape.corners] == ["section 2", "section 3"]
        assert [math.degrees(c.turn_rad) for c in wing.shape.corners] == pytest.approx([40.0, 10.0])
        assert _holds_bends_today(wing) == [2, 3]
        assert _normals_today(wing) == [2, 3]
        assert mast.shape.corners == ()


@pytest.mark.parametrize("name", NAMES)
def test_the_airfoils_are_the_sections_at_their_stations(name):
    for part in lifting(name):
        shape = part.shape
        # One run for each pair of neighbour sections: the linear mix of the drag tables.
        assert shape.airfoils == tuple(
            AirfoilRun(float(shape.stations[k]), float(shape.stations[k + 1]),
                       part.sections[k].airfoil, part.sections[k + 1].airfoil)
            for k in range(len(part.sections) - 1))
        assert all(type(run.eta_from) is float and type(run.eta_to) is float for run in shape.airfoils)
        assert all(run.airfoil_from is part.sections[k].airfoil and run.airfoil_to is part.sections[k + 1].airfoil
                   for k, run in enumerate(shape.airfoils))
        for k, section in enumerate(part.sections):
            assert shape.airfoil(shape.stations[k]) is section.airfoil
        assert shape.airfoil(0.0) is part.sections[0].airfoil
        assert shape.airfoil(1.0) is part.sections[-1].airfoil


# Parts made here


def test_a_geometry_error_is_raised_by_the_first_call_that_needs_it():
    # Review Focus 1, ruling S7: making the part and reading `part.shape` raise nothing.
    twice = foil("twice", ((0.0, -0.3, 0.0), (0.0, -0.3, 0.0), (0.0, 0.3, 0.0)))
    along_x = foil("along_x", ((0.0, -0.3, 0.0), (0.2, -0.3, 0.0), (0.2, 0.3, 0.0)))
    a = math.radians(150.0)
    folded = foil("folded", ((0.0, -0.3, 0.0), (0.0, 0.0, 0.0), (0.0, 0.3 * math.cos(a), 0.3 * math.sin(a))))
    for part in (twice, along_x, folded):
        assert isinstance(part.shape, TypedShape)
    error = raised(lambda: twice.shape.stations)
    site = twice.declared_at
    assert isinstance(error, InvalidGeometry)
    assert str(error) == f"foil 'twice': sections 0 and 1 have the same leading edge, declared at {site}"
    assert error.data == {"owner": "foil 'twice'", "segment": 0, "site": site}
    same_error(raised(lambda: twice.shape.stations), error)  # an error is not kept
    # On `twice` each call that needs the lengths raises the error of the lengths.
    for call in (lambda: twice.shape.mean_chord_m, lambda: twice.shape.length_m,
                 lambda: twice.shape.airfoils, lambda: twice.shape.airfoil(0.0),
                 lambda: twice.shape.corners, lambda: twice.shape.station(0.0),
                 lambda: typed_shape(twice).frames, lambda: twice.shape.chord_line(np.array([0.0]), 0.0)):
        same_error(raised(call), error)
    expected = (
        (along_x, (r"foil 'along_x': sections 0 and 1: the segment between them is along x \(lateral "
                  r"length 0 m of 0\.2 m\), so it has no lateral direction"),
         {"owner": "foil 'along_x'", "segment": 0, "lateral_m": 0.0, "length_m": 0.2}),
        (folded, (r"foil 'folded': section 1: the part bends by 150 degrees between sections 0, 1 and "
                 r"2, more than the bend limit of 135 degrees"),
         {"owner": "foil 'folded'", "section": 1, "bend_rad": pytest.approx(math.radians(150.0), abs=1e-12),
          "limit_rad": 0.75 * math.pi}),
    )
    for part, pattern, data in expected:
        error = raised(lambda part=part: typed_shape(part).frames)
        assert isinstance(error, InvalidDefinition)
        assert re.match(pattern, str(error)) and str(error).endswith(f", declared at {part.declared_at}")
        assert error.data == {**data, "site": part.declared_at}
        # The calls that need the frames raise the error of the frames.
        for call in (lambda part=part: part.shape.corners, lambda part=part: part.shape.station(0.0),
                     lambda part=part: part.shape.mean_surface(np.array([0.0]), X),
                     lambda part=part: part.shape.surface(np.array([0.0]), S),
                     lambda part=part: part.shape.chord_line(np.array([0.0]), 0.0)):
            same_error(raised(call), error)
    # The calls that need only the lengths give their values (ruling S7). `along_x`: segments of
    # 0.2 m and 0.6 m; `folded`: two segments of 0.3 m. Each chord is 0.1 m.
    for part, stations, length_m in ((along_x, [0.0, 0.25, 1.0], 0.8), (folded, [0.0, 0.5, 1.0], 0.6)):
        shape = part.shape
        np.testing.assert_allclose(shape.stations, stations, rtol=0.0, atol=1e-15)
        assert shape.stations[0] == 0.0 and shape.stations[-1] == 1.0
        assert shape.length_m == pytest.approx(length_m, rel=0.0, abs=1e-15)
        assert shape.mean_chord_m == pytest.approx(0.1, rel=0.0, abs=1e-15)
        assert shape.airfoils == tuple(AirfoilRun(float(shape.stations[k]), float(shape.stations[k + 1]), N0012, N0012)
                                       for k in range(len(shape.stations) - 1))
        assert shape.airfoil(0.0) is part.sections[0].airfoil


def test_an_eta_outside_0_1_is_refused_with_the_site_of_the_call():
    part = foil("wing", ((0.0, -0.3, 0.0), (0.0, 0.0, 0.0), (0.0, 0.3, 0.0)))
    frame = inspect.currentframe()
    assert frame is not None
    line = frame.f_lineno + 1
    new = raised(lambda: part.shape.mean_surface(np.array([0.5, 1.2]), X))
    site = f"{__file__}:{line}"
    assert isinstance(new, InvalidDefinition)
    assert str(new) == f"foil 'wing': eta must be a 1-D array of values in [0, 1], declared at {site}"
    assert new.data == {"owner": "foil 'wing'", "field": "eta", "site": site}
    with pytest.raises(InvalidDefinition, match=r"s must be .*test_typed_shape.py"):
        part.shape.surface(np.array([0.5]), np.array([-0.1]))
    with pytest.raises(InvalidDefinition, match=r"eta=1.5 must be in \[0, 1\].*test_typed_shape.py") as caught:
        part.shape.station(1.5)
    assert caught.value.data["field"] == "eta" and caught.value.data["value"] == 1.5


def test_at_a_section_the_chord_line_and_the_station_keep_a_negative_zero():
    # Review Focus 3: at t = 1 the blend 0.0 * (+0.0) + 1.0 * (-0.0) gives +0.0. The row of the
    # section keeps -0.0, as `station_points` of stage 0 did. The strut is vertical with no twist:
    # the chord direction is -X (with -0.0 in y and z), so the point at `fraction` of the chord
    # is the leading edge moved by -0.1 x fraction along x.
    part = hs.Strut("mast", sections=(hs.Section((0.0, 0.0, 0.0), 0.1, N0012),
                                      hs.Section((0.0, -0.0, 0.3), 0.1, N0012)))
    shape = part.shape
    for fraction in (0.0, 0.25, 1.0):
        expected = np.array([[0.0 - 0.1 * fraction, 0.0, 0.0], [0.0 - 0.1 * fraction, -0.0, 0.3]])
        assert np.signbit(expected[-1, 1])  # the case is real
        same(shape.chord_line(shape.stations, fraction), expected)
        same(shape.chord_line(np.array([1.0, 0.0]), fraction), expected[::-1])
    assert np.signbit(shape.station(1.0).le_m[1])
    same(shape.station(1.0).le_m, np.array([0.0, -0.0, 0.3]))


def test_between_two_sections_the_station_is_the_linear_blend():
    # Ruling S3.
    part = foil("straight", ((0.0, -0.2, 0.0), (0.0, 0.2, 0.0)), chords=(0.2, 0.1))
    station = part.shape.station(0.5)
    same(station.le_m, np.array([0.0, 0.0, 0.0]))
    assert abs(station.chord_m - 0.15) <= 1e-15
    assert station.twist_rad == 0.0
    same(station.lateral, typed_shape(part).frames.lateral[0])
    np.testing.assert_allclose(station.lateral, [0.0, 1.0, 0.0], rtol=0.0, atol=0.0)
    np.testing.assert_allclose(station.chord, [-1.0, 0.0, 0.0], rtol=0.0, atol=1e-15)
    # The chord line between two sections is the blend of the points of the two sections.
    points = part.shape.chord_line(np.array([0.0, 0.5, 1.0]), 1.0)
    np.testing.assert_allclose(points[1], 0.5 * (points[0] + points[2]), rtol=0.0, atol=1e-15)


def test_the_airfoil_between_two_different_airfoils_is_refused():
    # Ruling S4.
    mixed = foil("mixed", ((0.0, -0.2, 0.0), (0.0, 0.2, 0.0)), chords=(0.1, 0.1), airfoils=(N4412, N0012))
    with pytest.raises(InvalidDefinition, match=r"foil 'mixed': .*sections 0 and 1.*'NACA 4412'.*'NACA 0012'.*test_typed_shape.py"):
        mixed.shape.airfoil(0.5)
    one = foil("one", ((0.0, -0.2, 0.0), (0.0, 0.2, 0.0)), chords=(0.1, 0.1),
               airfoils=(hs.Airfoil.naca4("0012"), hs.Airfoil.naca4("0012")))
    assert one.shape.airfoil(0.5) == one.sections[0].airfoil


def test_the_kept_shape_is_not_part_of_the_part_value():
    # Review Focus 4: `part.shape` is not a field.
    vessel, _ = crafts()["hard_part"]()
    for part in vessel.lifting_parts():
        document = hs.to_document(part)
        identity, text, number = hs.identity(document), repr(part), hash(part)
        shape = part.shape
        assert part.shape is shape  # kept
        assert "shape" not in [field.name for field in dataclasses.fields(part)]
        assert part == dataclasses.replace(part)
        assert "shape" not in vars(dataclasses.replace(part))
        assert hs.to_document(part) == document and "shape" not in document
        assert hs.identity(hs.to_document(part)) == identity
        assert repr(part) == text and hash(part) == number
        # Ask the kept values first, so that the copy goes through `TypedShape.__getstate__`.
        frames, corners = typed_shape(part).frames, shape.corners
        assert {"frames", "_stations", "_corners"} <= set(vars(shape))
        for copy in (pickle.loads(pickle.dumps(part)), deepcopy(part)):
            assert copy == part
            kept = typed_shape(copy)
            assert kept is not shape and kept.sections == typed_shape(part).sections
            assert not {"frames", "_lengths", "_stations", "_corners"} & set(vars(kept))  # not copied
            assert not kept.stations.flags.writeable  # a copy computes its values again
            same(kept.stations, shape.stations)
            for array in FRAME_ARRAYS:
                assert not getattr(kept.frames, array).flags.writeable
                same(getattr(kept.frames, array), getattr(frames, array))
            assert len(kept.corners) == len(corners)
            for new, old in zip(kept.corners, corners, strict=True):
                assert (new.eta, new.where) == (old.eta, old.where)
                assert not new.lateral.flags.writeable
                same(new.lateral, old.lateral)
                same(np.array([new.turn_rad, new.mitre, new.lateral_cos]),
                     np.array([old.turn_rad, old.mitre, old.lateral_cos]))


def test_typed_shape_refuses_an_object_that_is_not_a_foil_or_a_strut():
    with pytest.raises(TypeError, match="give a Foil or a Strut"):
        typed_shape(hs.reference_boat().body)  # pyright: ignore[reportArgumentType]
    with pytest.raises(TypeError):
        typed_shape("wing")  # pyright: ignore[reportArgumentType]
