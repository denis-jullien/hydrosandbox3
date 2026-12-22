"""The spline kind (stage 3, Task 3): a part made from the laws of the elements of a Gomboc
`.foil` file (`hs.FoilFile`, `hydrosandbox.importers.foil_file`).

The two gate tests of design section 11 are the first two tests. The made files of
`tests/data/foil/` (`straight_tapered.foil`, `curved.foil`, and `kinked.foil`, `chord_jump.foil`
that ruling X4 refuses) are small JSON files that the reader of today reads; `aft_250915.foil`
is a copy of the file of the Gomboc project whose elevator has a section index that changes
along the element.
"""

from __future__ import annotations

import copy as copy_module
import itertools
import json
import pickle
import shutil
from typing import cast

import numpy as np
import pytest
from foil_files import AFT, BODY, DATA, FRONT, GOMBOC_AXES, ROOT, WING, minipoc_parts

import hydrosandbox as hs
from hydrosandbox.definition.parts import flap_hinge, flap_range
from hydrosandbox.definition.shape import checked_runs
from hydrosandbox.definition.source import is_turned, source_document
from hydrosandbox.importers.foil_file import (
    JOINT_M,
    SAME_LATERAL,
    FoilSource,
    SplineShape,
    parse_count,
)
from hydrosandbox.importers.gomboc import read_foil
from hydrosandbox.mesh import loft as loft_module
from hydrosandbox.mesh.lattice import lattice
from hydrosandbox.mesh.loft import loft
from hydrosandbox.project.document import from_document, to_document
from tests.importers.gomboc_surface import (
    GombocCut,
    GombocPiece,
    GombocSurface,
    spline_at,
    station,
)
from tests.importers.reversed_element import reversed_element

STRAIGHT = DATA / "straight_tapered.foil"
CURVED = DATA / "curved.foil"
KINKED = DATA / "kinked.foil"
CHORD_JUMP = DATA / "chord_jump.foil"
STEPS = DATA / "aft_250915.foil"
AT_M = (0.3, -0.1, 0.25)


def body_point(file_point, at_m=AT_M, mirror=False):
    """A point of the file (x forward, y to port, z up) in body axes."""
    x, y, z = file_point
    return np.array([x, y if mirror else -y, -z]) + np.asarray(at_m)


def reader_point(element, t, at_m=AT_M):
    """The leading edge, the quarter-chord point and the chord of the reader at `t`."""
    stations = station(element, [t])
    y, z = stations.quarter_chord_yz[0]
    sweep, chord = float(stations.sweep_m[0]), float(stations.chord_m[0])
    return (body_point((sweep + 0.25 * chord, y, z), at_m), body_point((sweep, y, z), at_m),
            chord)


def spline(part: hs.Foil | hs.Strut) -> SplineShape:
    """The spline shape of `part`."""
    shape = part.shape
    assert isinstance(shape, SplineShape)
    return shape


def counts(chordwise=6):
    return hs.PartMesh(chordwise)


# The two gate tests of design section 11


def test_a_straight_tapered_wing_gives_the_lattice_nodes_of_the_typed_part():
    # Gate (1): a straight, tapered wing with no twist and one airfoil, against the typed part
    # with a section at each end (the leading edge, the chord and the airfoil of each end).
    wing = hs.FoilFile(STRAIGHT, at_m=AT_M).foil("wing", "Wing")
    shape = wing.shape
    ends = [shape.station(eta) for eta in (0.0, 1.0)]
    airfoil = shape.airfoil(0.0)
    typed = hs.Foil("wing", sections=tuple(
        hs.Section(tuple(end.le_m), end.chord_m, airfoil) for end in ends))
    for chordwise in (4, 6):
        spline_lattice = lattice(wing, counts(chordwise))
        typed_lattice = lattice(typed, counts(chordwise))
        np.testing.assert_array_equal(spline_lattice.eta, typed_lattice.eta)
        error = np.abs(spline_lattice.nodes - typed_lattice.nodes).max()
        assert error <= 1e-12, error
    # The ends of the typed part are the laws of the reader at t = 0 and t = 1.
    element = read_foil(STRAIGHT).element("Wing")
    for end, t in zip(ends, (0.0, 1.0), strict=True):
        edge, _, chord = reader_point(element, t)
        assert np.abs(end.le_m - edge).max() <= 1e-15 and abs(end.chord_m - chord) <= 1e-16
    assert shape.mean_chord_m == pytest.approx(typed.shape.mean_chord_m, abs=1e-15)
    assert shape.length_m == pytest.approx(typed.shape.length_m, abs=1e-15)


def _t_of_point(element, point, at_m=AT_M):
    """The `t` of the element of the reader whose leading edge is nearest to `point`: the root of
    `(LE(t) - point) . LE'(t)` by bisection (the tangent by a central difference; at the root the
    value is 0 whatever the tangent), and the distance there."""
    def gap(t):
        return reader_point(element, t, at_m)[0] - point

    def value(t):
        step = 1e-6
        low, high = max(t - step, 0.0), min(t + step, 1.0)
        tangent = reader_point(element, high, at_m)[0] - reader_point(element, low, at_m)[0]
        return float(gap(t) @ tangent)

    grid = np.linspace(0.0, 1.0, 201)
    k = int(np.argmin([np.linalg.norm(gap(t)) for t in grid]))
    low, high = grid[max(k - 1, 0)], grid[min(k + 1, 200)]
    if value(low) * value(high) > 0.0:  # the nearest point is an end of the element
        t = grid[k]
        return t, float(np.linalg.norm(gap(t)))
    for _ in range(80):
        middle = 0.5 * (low + high)
        if value(low) * value(middle) <= 0.0:
            high = middle
        else:
            low = middle
    t = 0.5 * (low + high)
    return t, float(np.linalg.norm(gap(t)))


def test_the_chord_and_the_quarter_chord_point_of_each_lattice_line_are_those_of_the_laws():
    # Gate (2): a curved quarter-chord line (two knot pieces) and a curved chord law, and a
    # second element that runs against the span. NACA 0012: the lattice line at x/c 0 and 1 is
    # the chord line, so its chord and its quarter-chord point come from its two end nodes.
    wing = hs.FoilFile(CURVED, at_m=AT_M).foil("wing", ("Inner", "Outer"))
    nodes = lattice(wing, counts(8)).nodes
    foil = read_foil(CURVED)
    worst = 0.0
    for row in nodes:
        edge, trailing = row[0], row[-1]
        chord = float(np.linalg.norm(trailing - edge))
        quarter = edge + 0.25 * (trailing - edge)
        found = [(_t_of_point(foil.element(name), edge), name) for name in ("Inner", "Outer")]
        (t, distance), name = min(found, key=lambda item: item[0][1])
        assert distance <= 1e-12
        _, reader_quarter, reader_chord = reader_point(foil.element(name), t)
        worst = max(worst, abs(chord - reader_chord),
                    float(np.abs(quarter - reader_quarter).max()))
    assert worst <= 1e-12, worst


# The span measure


def _exact_lateral(element, t):
    """The unit lateral direction of the reader laws at each `t`, in body axes, toward a larger
    body y (as `GombocSurface` for a foil): the (y, z) derivative of the cubic through four
    reader points of the rondure in the knot piece that holds `t`. Inside one knot piece the
    rondure is a cubic, so this derivative is exact to round-off, at the ends too. A fifth
    reader point, at the middle of the piece, checks that the cubic is the curve (measured
    1.8e-15 m at most on the test files and the MiniPOC files; bound 1e-14 m). (The central
    difference of `GombocSurface` has an error of up to 3.5e-10 inside an element and 4e-7 at
    an end of `curved.foil`, where it is one-sided: measured.)"""
    t = np.atleast_1d(np.asarray(t, dtype=np.float64))
    breaks = element.rondure.breaks
    piece = np.clip(np.searchsorted(breaks, t, side="right") - 1, 0, breaks.size - 2)
    tangent = np.empty((t.size, 2))
    u = np.linspace(0.0, 1.0, 4)
    for k in np.unique(piece):
        a, b = float(breaks[k]), float(breaks[k + 1])
        yz = station(element, a + (b - a) * u).quarter_chord_yz
        fit = np.polynomial.polynomial.polyfit(u, yz, 3)
        fifth = station(element, a + (b - a) * 0.5).quarter_chord_yz[0]
        assert np.abs(np.polynomial.polynomial.polyval(0.5, fit) - fifth).max() <= 1e-14
        derivative = np.polynomial.polynomial.polyder(fit)
        here = piece == k
        tangent[here] = np.polynomial.polynomial.polyval((t[here] - a) / (b - a), derivative).T
    lateral = np.column_stack((np.zeros(t.size), -tangent))  # file (y, z) -> body (-y, -z)
    lateral /= np.linalg.norm(lateral, axis=1, keepdims=True)
    return lateral * np.sign(lateral[:, 1])[:, None]


def _reader_section(foil, name, t, incidence_rad, at_m=AT_M):
    """The sections of the reader at each `t` of the element `name`: the leading edge and the
    chord of the laws (`GombocSurface.cut_at_t` with no incidence: no lateral direction in
    them), the exact lateral direction (`_exact_lateral`), turned by the incidence by the rule of
    the reader (`GombocCut.with_values`: about the quarter-chord point, right-hand about the
    lateral direction)."""
    element = foil.element(name)
    flat = GombocSurface(name, (GombocPiece(element, at_m, False),), 1, foil.sections_of[name][0])
    cut = flat.cut_at_t(0, t)
    size = cut.chord_m.size
    exact = GombocCut(cut.le_m, cut.chord_m, np.zeros(size), _exact_lateral(element, t))
    return exact.with_values(cut.chord_m, np.full(size, incidence_rad))


def _breaks(element):
    """The union of the breaks of the rondure, the chord and the sweep laws of an element: the
    leading-edge line is smooth between two of them."""
    return np.unique(np.concatenate((element.rondure.breaks, element.chord.breaks,
                                     element.sweep.breaks)))


_ROMBERG_STEPS = (128, 256, 512)


def _romberg_length(edge, breaks, t_to):
    """The length of the curve `edge(t)` from `t = 0` to each `t_to`, independent of the arc
    length of the spline kind: on each smooth piece (between two breaks), the polyline sums with
    128, 256 and 512 equal steps of `t`, extrapolated two times by Richardson (Romberg). On a
    smooth piece the polyline sum with step h has the error c2 h^2 + c4 h^4 + ..., so the
    extrapolation has an error of order h^6: round-off here (2e-16 m or less on `curved.foil`,
    measured)."""
    lengths = []
    for end in np.atleast_1d(t_to):
        cuts = np.unique(np.concatenate(([0.0, end], breaks[(breaks > 0.0) & (breaks < end)])))
        total = 0.0
        for a, b in itertools.pairwise(cuts):
            sums = [float(np.linalg.norm(np.diff(edge(np.linspace(a, b, n + 1)), axis=0),
                                         axis=1).sum()) for n in _ROMBERG_STEPS]
            first = [(4.0 * fine - coarse) / 3.0 for coarse, fine in itertools.pairwise(sums)]
            total += (16.0 * first[1] - first[0]) / 15.0
        lengths.append(total)
    return np.array(lengths)


@pytest.mark.parametrize("incidence_deg", [0.0, 2.0])
def test_eta_is_the_fraction_of_the_arc_length_of_the_leading_edge_line(incidence_deg):
    # The arc length of the leading-edge line of the part against an independent integration of
    # the leading edges of the reader (`_romberg_length`), with no incidence and with 2 degrees
    # (on a curved element the incidence adds the term (c / 4) sin(a) du0/dt to dE/dt).
    names = ("Inner", "Outer")
    shape = spline(hs.FoilFile(CURVED, at_m=AT_M).foil("wing", names,
                                                       incidence_deg=incidence_deg))
    foil = read_foil(CURVED)
    a = np.radians(incidence_deg)

    def edge_of(name):
        return lambda t: _reader_section(foil, name, t, a).le_m

    sample = np.linspace(0.0, 1.0, 33)
    arcs = [_romberg_length(edge_of(name), _breaks(foil.element(name)), sample)
            for name in names]
    lengths = [float(arc[-1]) for arc in arcs]
    total = sum(lengths)
    assert abs(shape.length_m - total) <= 1e-13
    for element, length in zip(shape.elements, lengths, strict=True):
        assert abs((element.eta_to - element.eta_from) * shape.length_m - length) <= 1e-13
    worst = 0.0
    start = 0.0
    for index, (arc, length, backward) in enumerate(zip(arcs, lengths, (False, True),
                                                        strict=True)):
        expected = start + (length - arc if backward else arc) / total
        worst = max(worst, float(np.abs(shape.eta_of(index, sample) - expected).max()))
        start += length / total
    assert worst * total <= 1e-13, worst  # metres along the leading-edge line
    # The inverse gives the same place back.
    eta = np.linspace(0.0, 1.0, 101)
    index, t = shape.place(eta)
    back = np.concatenate([shape.eta_of(int(k), [tk]) for k, tk in zip(index, t, strict=True)])
    assert np.abs(back - eta).max() <= 1e-15


def test_an_element_that_runs_against_the_span_is_reversed():
    file = hs.FoilFile(CURVED, at_m=AT_M)
    foil = read_foil(CURVED)
    inner, outer = foil.element("Inner"), foil.element("Outer")
    one = file.foil("one", ("Inner", "Outer")).shape
    two = file.foil("two", ("Outer", "Inner")).shape
    # Inner t 0 -> 1, then Outer t 1 -> 0 (its t 1 is at the end of Inner).
    np.testing.assert_allclose(one.station(0.0).le_m, reader_point(inner, 0.0)[0], atol=1e-15)
    np.testing.assert_allclose(one.station(1.0).le_m, reader_point(outer, 0.0)[0], atol=1e-15)
    # Outer t 0 -> 1, then Inner t 1 -> 0.
    np.testing.assert_allclose(two.station(0.0).le_m, reader_point(outer, 0.0)[0], atol=1e-15)
    np.testing.assert_allclose(two.station(1.0).le_m, reader_point(inner, 0.0)[0], atol=1e-15)
    assert one.length_m == pytest.approx(two.length_m, abs=1e-15)
    eta = np.linspace(0.0, 1.0, 21)
    np.testing.assert_allclose(one.chord_line(eta, 0.25), two.chord_line(1.0 - eta, 0.25),
                               atol=1e-14)
    # The leading edge has no gap at the break.
    (item,) = one.breaks
    before = one.chord_line([np.nextafter(item.eta, 0.0)], 0.0)[0]
    assert np.linalg.norm(before - one.station(item.eta).le_m) <= 1e-12


def test_two_elements_that_do_not_meet_are_refused_with_the_distance():
    wing = hs.FoilFile(CURVED, at_m=AT_M).foil("wing", ("Inner", "Apart"))
    with pytest.raises(hs.InvalidDefinition, match=r"'Inner' and 'Apart' do not meet: the "
                       r"nearest ends of their leading edges are 1\.\d+ m apart") as error:
        _ = wing.shape.length_m
    assert float(error.value.data["distance_m"]) > 1.0  # pyright: ignore[reportArgumentType]


def test_a_trailing_edge_gap_in_the_band_of_the_two_other_checks_is_refused(tmp_path):
    # Each of the leading-edge gap and the chord difference can pass below JOINT_M, and the
    # trailing-edge gap is their sum along x: it can be up to about 2 x JOINT_M (Task 3
    # re-review). "Outer" moves forward by 0.9e-9 m (each control of its sweep law) and its chord
    # is 0.9e-9 m shorter: the leading edges are 0.675e-9 m apart (x = sweep + chord / 4), the
    # chords 0.9e-9 m, and the trailing edges 1.575e-9 m.
    data = json.loads(CURVED.read_text())
    outer = next(item for item in data["Elements"] if item["Name"] == "Outer")
    outer["Sweep"]["B"] = [value + 0.9e-9 for value in outer["Sweep"]["B"]]
    outer["Chord"]["B"] = [value - 0.9e-9 for value in outer["Chord"]["B"]]
    path = tmp_path / "band.foil"
    path.write_text(json.dumps(data))
    wing = hs.FoilFile(path, at_m=AT_M).foil("wing", ("Inner", "Outer"))
    with pytest.raises(hs.InvalidDefinition, match=r"the trailing edges are 1\.5\de-09 m apart") as error:
        _ = wing.shape.length_m
    assert error.value.data["distance_m"] == pytest.approx(1.575e-9, abs=1e-15)


@pytest.mark.parametrize(("gap_m", "refused"), [(1.01 * JOINT_M, True), (0.99 * JOINT_M, False)])
def test_a_gap_just_above_joint_m_is_refused_and_a_gap_just_below_is_accepted(
    tmp_path, gap_m, refused
):
    # "Outer" moves forward by `gap_m` (each control of its sweep law): its lateral directions
    # and its chords do not change, and its leading edges and trailing edges move by `gap_m`.
    data = json.loads(CURVED.read_text())
    outer = next(item for item in data["Elements"] if item["Name"] == "Outer")
    outer["Sweep"]["B"] = [value + gap_m for value in outer["Sweep"]["B"]]
    path = tmp_path / "moved.foil"
    path.write_text(json.dumps(data))
    wing = hs.FoilFile(path, at_m=AT_M).foil("wing", ("Inner", "Outer"))
    if refused:
        with pytest.raises(hs.InvalidDefinition, match=r"'Inner' and 'Outer' do not meet: the "
                           r"nearest ends of their leading edges are 1\.01e-09 m apart") as error:
            _ = wing.shape.length_m
        assert error.value.data["distance_m"] == pytest.approx(gap_m, abs=1e-15)
        return
    shape = wing.shape
    (item,) = shape.breaks
    before = shape.chord_line([np.nextafter(item.eta, 0.0)], 0.0)[0]
    assert np.linalg.norm(before - shape.station(item.eta).le_m) == pytest.approx(gap_m,
                                                                                abs=1e-15)


@pytest.mark.parametrize("incidence_deg", [0.0, 2.0])
@pytest.mark.parametrize(("path", "text", "jump"), [
    (KINKED, (r"the lateral direction \(the \(y, z\) tangent of the quarter-chord line\) turns "
              r"by 8\.84181 degrees \(0\.154 rad; largest component difference 0\.126, more "
              r"than 1e-12\): the elements meet at an angle"), "lateral"),
    (CHORD_JUMP, r"the chord jumps from 0\.1 m to 0\.12 m \(by 0\.02 m, more than 1e-09 m\)",
     "chord"),
])
def test_a_joint_where_the_shape_is_not_continuous_is_refused(path, text, jump, incidence_deg):
    # Ruling X4. "kinked.foil": the (y, z) tangent turns by 8.84 degrees at the break (a kink of
    # the dihedral); its leading edges meet with no incidence. "chord_jump.foil": the chord
    # jumps from 0.1 m to 0.12 m; the leading edges of the file meet (the sweep is -0.065 m on
    # "Outer"). Before ruling X4 the spline kind accepted both with no incidence.
    wing = hs.FoilFile(path, at_m=AT_M).foil("wing", ("Inner", "Outer"),
                                             incidence_deg=incidence_deg)
    with pytest.raises(hs.InvalidDefinition, match=(
        r"foil 'wing': the shape is not continuous at the joint of the elements 'Inner' and "
        r"'Outer': " + text + r"\. No rule joins two elements that meet at an angle or with a "
        r"jump of the section \(no file of Gomboc .*cut the file into two parts \(each a part of "
        r"the craft, with a declared junction\), or change the file")) as error:
        _ = wing.shape.length_m
    assert error.value.data["jump"] == jump
    assert error.value.data["elements"] == ["Inner", "Outer"]
    with pytest.raises(hs.InvalidDefinition, match="the shape is not continuous"):
        _ = wing.shape.corners


def test_same_lateral_is_the_value_of_the_straight_test_of_the_loft():
    # The loft has no bend where two lateral directions differ by `_STRAIGHT` or less; ruling X4
    # refuses a joint above the same value.
    assert SAME_LATERAL == loft_module._STRAIGHT  # pyright: ignore[reportPrivateUsage]


# A declared tolerance at the joints (rule 2 of the POC craft design, 6.2)

JUMP_M = 0.02
"""The chord jump of `chord_jump.foil` at its joint (0.1 m to 0.12 m: the refusal data
`chord_m` of the test above)."""
KINK_DEG = 8.84181
"""The kink of `kinked.foil` at its joint, in degrees (0.154 rad: the refusal text and the data
`angle_rad` of the test above)."""


def test_the_default_source_document_has_three_keys():
    source = hs.FoilFile(STRAIGHT, at_m=AT_M).foil("wing", "Wing").source
    assert isinstance(source, FoilSource)
    assert set(source.values()) == {"elements", "at_m", "incidence_deg"}


def test_a_declared_gap_lets_the_chord_jump_through_with_a_note():
    wing = hs.FoilFile(CHORD_JUMP, at_m=AT_M).foil("wing", ("Inner", "Outer"),
                                                   joint_gap_m=1.01 * JUMP_M)
    (measure,) = spline(wing).joint_measures
    assert (measure.before, measure.after) == ("Inner", "Outer")
    assert measure.chord_gap_m == pytest.approx(JUMP_M, rel=1e-9)
    assert measure.angle_deg <= 1e-12
    (note,) = wing.shape.build_notes
    assert "'Inner'" in note and "'Outer'" in note and "joint_gap_m" in note
    assert "0.02 m" in note  # the measured chord difference


def test_a_gap_below_the_measured_jump_is_refused_with_the_value_and_the_argument():
    wing = hs.FoilFile(CHORD_JUMP, at_m=AT_M).foil("wing", ("Inner", "Outer"),
                                                   joint_gap_m=0.99 * JUMP_M)
    with pytest.raises(hs.InvalidDefinition, match=r"the chord jumps from 0\.1 m to 0\.12 m \(by "
                       r"0\.02 m, more than joint_gap_m=0\.0198 m\)") as error:
        _ = wing.shape.length_m
    assert error.value.data["jump"] == "chord"


def test_a_declared_angle_lets_the_kink_through_and_the_break_takes_the_element_after():
    file = hs.FoilFile(KINKED, at_m=AT_M)
    wing = file.foil("wing", ("Inner", "Outer"), joint_angle_deg=1.01 * KINK_DEG)
    outer = file.foil("outer", "Outer")
    (measure,) = spline(wing).joint_measures
    assert measure.angle_deg == pytest.approx(KINK_DEG, rel=1e-6)
    eta = wing.shape.breaks[0].eta
    # A part of one element runs from `t = 0` to `t = 1`; in the wing "Outer" can run against
    # the span. So the end of the lone part at the joint is at `eta` 0.0 or 1.0: the one end whose
    # leading edge is the leading edge of the wing at the break. Its lateral direction there has
    # the sign of the order of the span.
    at = wing.shape.station(eta)
    (end_eta,) = [value for value in (0.0, 1.0)
                  if np.array_equal(outer.shape.station(value).le_m, at.le_m)]
    reversed_ = end_eta == 1.0
    end = outer.shape.station(end_eta)
    assert at.chord_m == end.chord_m
    assert np.array_equal(at.lateral, -end.lateral if reversed_ else end.lateral)
    # Just before the break the wing has the lateral direction of "Inner": the kink is there.
    before = wing.shape.station(float(np.nextafter(eta, 0.0))).lateral
    angle = np.degrees(np.arccos(np.clip(before @ at.lateral, -1.0, 1.0)))
    assert angle == pytest.approx(KINK_DEG, rel=1e-4)
    (note,) = wing.shape.build_notes
    assert "joint_angle_deg" in note and "8.84" in note


def test_an_angle_below_the_measured_kink_is_refused_with_the_value_and_the_argument():
    wing = hs.FoilFile(KINKED, at_m=AT_M).foil("wing", ("Inner", "Outer"),
                                               joint_angle_deg=0.99 * KINK_DEG)
    with pytest.raises(hs.InvalidDefinition, match=r"the lateral direction \(the \(y, z\) tangent "
                       r"of the quarter-chord line\) turns by 8\.84181 degrees \(0\.154 rad\), "
                       r"more than joint_angle_deg=8\.75339: the elements meet at an "
                       r"angle") as error:
        _ = wing.shape.length_m
    assert error.value.data["jump"] == "lateral"
    assert error.value.data["angle_rad"] == pytest.approx(np.radians(KINK_DEG), rel=1e-6)


def test_a_permitted_angle_with_an_incidence_moves_the_leading_edges_and_needs_a_gap():
    # With an incidence the leading edges of the two sections are `(c / 4) sin(a)` times the
    # turn of the upper side apart: the joint then needs `joint_gap_m` too.
    file = hs.FoilFile(KINKED, at_m=AT_M)
    wing = file.foil("wing", ("Inner", "Outer"), incidence_deg=2.0,
                     joint_angle_deg=1.01 * KINK_DEG)
    with pytest.raises(hs.InvalidDefinition, match=(
            r"'Inner' and 'Outer' do not meet: the nearest ends of their leading edges are "
            r"(?P<gap>[0-9.e-]+) m apart, more than joint_gap_m=1e-09 m; give the elements in the "
            r"order of the span, each next to the one before it; when the order is right, the "
            r"joint needs joint_gap_m=(?P=gap) m or more \(with joint_angle_deg and an incidence "
            r"the two leading edges move apart\)")) as error:
        _ = wing.shape.length_m
    assert float(cast(float, error.value.data["distance_m"])) > 1e-9
    wider = file.foil("wing", ("Inner", "Outer"), incidence_deg=2.0,
                      joint_angle_deg=1.01 * KINK_DEG, joint_gap_m=1e-3)
    (measure,) = spline(wider).joint_measures
    chord = wider.shape.station(wider.shape.breaks[0].eta).chord_m
    expected = 0.25 * chord * np.sin(np.radians(2.0)) * 2.0 * np.sin(np.radians(KINK_DEG) / 2)
    assert measure.edge_gap_m == pytest.approx(expected, rel=1e-4)


def test_a_joint_inside_the_strict_values_gives_no_note():
    wing = hs.FoilFile(FRONT, at_m=AT_M).foil("front_foil", WING, incidence_deg=2.0)
    assert wing.shape.build_notes == ()
    assert len(spline(wing).joint_measures) == 3
    # A declared tolerance with joints inside the strict values gives no note either.
    wide = hs.FoilFile(FRONT, at_m=AT_M).foil("front_foil", WING, joint_gap_m=1e-3,
                                              joint_angle_deg=0.1)
    assert wide.shape.build_notes == ()
    # A typed shape has no build note.
    assert hs.reference_boat().part("front_foil", hs.Foil).shape.build_notes == ()


@pytest.mark.parametrize(("keyword", "value", "text"), [
    ("joint_gap_m", 0.0, r"joint_gap_m=0 must be > 0"),
    ("joint_gap_m", float("nan"), r"joint_gap_m=nan is not a finite number"),
    ("joint_angle_deg", -0.1, r"joint_angle_deg=-0\.1 must be >= 0"),
    ("joint_angle_deg", float("inf"), r"joint_angle_deg=inf is not a finite number"),
])
def test_a_tolerance_that_is_not_a_finite_positive_number_is_refused(keyword, value, text):
    file = hs.FoilFile(CHORD_JUMP, at_m=AT_M)
    with pytest.raises(hs.InvalidDefinition, match=text):
        file.foil("wing", ("Inner", "Outer"), **{keyword: value})
    with pytest.raises(hs.InvalidDefinition, match=text):
        file.strut("mast", ("Inner", "Outer"), **{keyword: value})


# Lateral directions and corners


def test_a_straight_element_gives_one_lateral_direction_and_the_elevator_root_no_bend():
    shape = hs.FoilFile(STRAIGHT, at_m=AT_M).foil("wing", "Wing").shape
    laterals = np.array([shape.station(float(eta)).lateral for eta in np.linspace(0, 1, 101)])
    assert np.abs(laterals - laterals[0]).max() <= 1e-15
    np.testing.assert_array_equal(laterals[0], [0.0, 1.0, 0.0])
    # The MiniPOC elevator: AftElevatorPort runs against the span; the 3-D leading-edge line has
    # no turn at the root above round-off, and the two lateral directions are equal.
    elevator = hs.FoilFile(AFT, at_m=AT_M).foil("elevator", ("AftElevatorPort", "AftElevatorStbd"))
    (corner,) = elevator.shape.corners
    assert corner.where == "the break of 'AftElevatorPort' and 'AftElevatorStbd'"
    assert corner.turn_rad <= 1e-14 and corner.mitre == 1.0
    np.testing.assert_array_equal(corner.lateral[0], corner.lateral[1])
    assert corner.lateral_cos >= 1.0 - 1e-15
    loft(elevator, eta=np.linspace(0.0, 1.0, 9))  # no bend for the loft


def test_a_corner_is_where_the_leading_edge_line_turns_at_a_break_with_one_lateral_direction():
    # In `curved.foil` the slopes of the sweep and the chord laws change at the break: the
    # leading-edge line turns by 0.0353 rad there, in the plane of x and the lateral direction.
    # The two lateral directions are equal (ruling X4), so the surface is continuous.
    shape = hs.FoilFile(CURVED, at_m=AT_M).foil("wing", ("Inner", "Outer")).shape
    (corner,) = shape.corners
    (item,) = shape.breaks
    assert corner.eta == item.eta and corner.where == "the break of 'Inner' and 'Outer'"
    foil = read_foil(CURVED)
    step = 1e-7
    before = reader_point(foil.element("Inner"), 1.0)[0] - reader_point(
        foil.element("Inner"), 1.0 - step)[0]
    after = reader_point(foil.element("Outer"), 1.0 - step)[0] - reader_point(
        foil.element("Outer"), 1.0)[0]
    cos = before @ after / np.linalg.norm(before) / np.linalg.norm(after)
    assert corner.turn_rad == pytest.approx(np.arccos(cos), abs=1e-6)
    lateral = corner.lateral
    assert np.abs(lateral[0] - lateral[1]).max() <= SAME_LATERAL
    assert corner.lateral_cos == pytest.approx(float(lateral[0] @ lateral[1]), abs=1e-16)
    assert corner.mitre == 1.0
    assert corner.turn_rad == pytest.approx(0.0353087, abs=1e-7)  # measured 0.035308680678570695
    # The straight wing of one element has no corner.
    assert hs.FoilFile(STRAIGHT, at_m=AT_M).foil("w", "Wing").shape.corners == ()


def test_the_frame_on_a_curved_element_at_an_incidence_is_the_frame_of_the_reader():
    # The lateral direction, the leading edge, the trailing edge and the upper side of each
    # element of `curved.foil` (curved quarter-chord line with dihedral, curved chord, sweep;
    # "Outer" runs against the span) at 2 degrees of incidence, at its two ends and inside it.
    names = ("Inner", "Outer")
    a = np.radians(2.0)
    shape = spline(hs.FoilFile(CURVED, at_m=AT_M).foil("wing", names, incidence_deg=2.0))
    foil = read_foil(CURVED)
    pieces = tuple(GombocPiece(foil.element(name), AT_M, False) for name in names)
    surface = GombocSurface("wing", pieces, 1, foil.sections_of["Inner"][0], a)
    (item,) = shape.breaks
    eta = np.concatenate((np.linspace(0.0, item.eta, 8), [np.nextafter(item.eta, 0.0)],
                          np.linspace(item.eta, 1.0, 8)))
    index, t = shape.place(eta)
    # The two ends of each element are in the places.
    for k, ends in ((0, (0.0, 1.0)), (1, (1.0, 0.0))):
        on = t[index == k]
        assert on[0] == ends[0] and on[-1] == pytest.approx(ends[1], abs=1e-15)
    xy = np.array([[0.0, 0.0], [1.0, 0.0], [0.0, 1.0]])
    for k, name in enumerate(names):
        here = index == k
        lateral = np.array([shape.station(float(value)).lateral for value in eta[here]])
        edge, trailing = shape.chord_line(eta[here], 0.0), shape.chord_line(eta[here], 1.0)
        upper = shape.mean_surface(eta[here], [0.0])[1]
        # Each place, the ends too: the laws of the reader with the exact lateral direction,
        # turned by the rule of the reader.
        exact = _reader_section(foil, name, t[here], a)
        points = exact.points(xy)
        reader_upper = (points[:, 2] - points[:, 0]) / exact.chord_m[:, None]
        assert np.abs(lateral - exact.lateral).max() <= 1e-12
        assert np.abs(edge - points[:, 0]).max() <= 1e-12
        assert np.abs(trailing - points[:, 1]).max() <= 1e-12
        assert np.abs(upper - reader_upper).max() <= 1e-12
        # Inside the element: the cut of today (`GombocSurface.cut_at_t`, lateral direction by a
        # central difference of step 1e-6 in t). The leading and the trailing edges agree to
        # 6.3e-13 m (measured); the lateral direction to the round-off of the central
        # difference (3.5e-10, measured).
        inside = (t[here] > 1e-5) & (t[here] < 1.0 - 1e-5)
        cut = surface.cut_at_t(k, t[here][inside])
        today = cut.points(xy[:2])
        assert np.abs(edge[inside] - today[:, 0]).max() <= 1e-12
        assert np.abs(trailing[inside] - today[:, 1]).max() <= 1e-12
        assert np.abs(lateral[inside] - cut.lateral).max() <= 1e-9


def test_the_lateral_direction_does_not_change_with_the_incidence():
    # Ruling X5: the lateral direction is the (y, z) tangent of the quarter-chord line of the
    # file, as the reader of today. The made tapered wing: chord 0.2 -> 0.125 m over 0.75 m in y.
    turned = spline(hs.FoilFile(STRAIGHT, at_m=AT_M).foil("wing", "Wing", incidence_deg=2.0))
    flat = spline(hs.FoilFile(STRAIGHT, at_m=AT_M).foil("wing", "Wing"))
    for value in np.linspace(0.0, 1.0, 11):
        lateral = turned.station(float(value)).lateral
        np.testing.assert_array_equal(lateral, flat.station(float(value)).lateral)
        np.testing.assert_array_equal(lateral, [0.0, 1.0, 0.0])
    # The (y, z) tangent of the turned leading-edge line is another direction: the two differ by
    # atan(0.25 |dc/ds| sin(a)) = 8.7e-4 rad (dc/ds = 0.1).
    edge = turned.chord_line([0.25, 0.75], 0.0)
    step = edge[1] - edge[0]
    angle = float(np.arctan2(abs(step[2]), step[1]))
    assert angle == pytest.approx(np.arctan(0.25 * 0.1 * np.sin(np.radians(2.0))), rel=1e-9)


def test_the_elements_the_breaks_and_the_own_stations_of_the_minipoc_front_foil():
    shape = hs.FoilFile(FRONT, at_m=AT_M).foil("front_foil", WING).shape
    lengths = (0.20577, 0.327, 0.327, 0.205)
    assert shape.length_m == pytest.approx(sum(lengths), abs=1e-12)
    bounds = np.concatenate(([0.0], np.cumsum(lengths) / sum(lengths)))
    for element, name, low, high in zip(shape.elements, WING, bounds[:-1], bounds[1:],
                                        strict=True):
        assert element.name == name
        assert element.eta_from == pytest.approx(low, abs=1e-12)
        assert element.eta_to == pytest.approx(high, abs=1e-12)
    assert shape.elements[0].eta_from == 0.0 and shape.elements[-1].eta_to == 1.0
    assert [(b.before, b.after) for b in shape.breaks] == list(itertools.pairwise(WING))
    np.testing.assert_array_equal(shape.stations,
                                  [0.0, *(b.eta for b in shape.breaks), 1.0])
    assert shape.mean_chord_m == pytest.approx(0.10596, abs=1e-15)


# Airfoils and hinges


def test_the_airfoil_changes_in_steps_at_the_rounded_section_index():
    file = hs.FoilFile(STEPS, at_m=AT_M)
    shape = spline(file.foil("elevator", ("AftElevatorPort", "AftElevatorStbd")))
    runs = checked_runs(shape.owner, shape.airfoils, shape.declared_at)
    assert [run.airfoil_from.name for run in runs] == ["ElevatorTipSec", "ElevatorSec",
                                                       "ElevatorTipSec"]
    assert all(run.step and run.airfoil_to == run.airfoil_from for run in runs)
    element = read_foil(STEPS).element("AftElevatorStbd")
    # At each step the rounded section index of the reader changes.
    for boundary in (runs[0].eta_to, runs[1].eta_to):
        _index, t = shape.place([boundary - 1e-9, boundary + 1e-9])
        ids = [int(station(element, [tk]).section_id[0]) for tk in t]
        assert sorted(ids) == [0, 1]
        _, (t_step,) = shape.place([boundary])
        assert spline_at(element.section_id, [t_step])[0] == pytest.approx(0.5, abs=1e-12)
    # The two steps are mirror places of the reflection: the elevator is symmetric.
    assert runs[0].eta_to == pytest.approx(1.0 - runs[1].eta_to, abs=1e-12)
    assert shape.airfoil(0.5).name == "ElevatorSec"
    assert shape.airfoil(runs[1].eta_to).name == "ElevatorTipSec"  # the run after the step


def test_the_hinge_of_a_flap_is_the_hinge_of_the_section_of_the_file():
    front = hs.FoilFile(FRONT, at_m=AT_M)
    flap = hs.Flap("flap", limits_deg=(-7, 15), eta=(0.1, 0.5))
    foil = front.foil("front_foil", WING, flaps=(flap,))
    assert flap_hinge(foil, flap) == 0.5948  # YAN_Minipoc_v6, HingePosition (0.5948, 0.0217)
    steps = hs.FoilFile(STEPS, at_m=AT_M)
    inner = hs.Flap("inner", limits_deg=(-7, 15), eta=(0.4, 0.6))
    elevator = steps.foil("elevator", ("AftElevatorPort", "AftElevatorStbd"), flaps=(inner,))
    assert flap_hinge(elevator, inner) == 0.5
    whole = hs.Flap("whole", limits_deg=(-7, 15))
    elevator = steps.foil("elevator", ("AftElevatorPort", "AftElevatorStbd"), flaps=(whole,))
    with pytest.raises(hs.InvalidDefinition, match=r"foil 'elevator', the flap 'whole': the "
                       r"section 'ElevatorTipSec' of the element 'AftElevatorPort' has no hinge"):
        flap_hinge(elevator, whole)


def test_flap_range_by_w10_on_the_minipoc_front_foil_with_the_stops_of_the_sketch():
    flaps = tuple(hs.Flap(f"flap_{side.lower()}", limits_deg=(-7, 15),
                          span_m={f"WingIB{side}": (0, 0.327), f"WingOB{side}": (0, 0.182)})
                  for side in ("Port", "Stbd"))
    front = hs.FoilFile(FRONT, at_m=(0.86759, 0.372125, 0.04861))
    craft = hs.Craft("front", [front.foil("front_foil", WING, incidence_deg=2.0, flaps=flaps)],
                     body=BODY, axes=GOMBOC_AXES)
    foil = craft.part("front_foil", hs.Foil)
    shape = foil.shape
    length = shape.length_m
    port, stbd = (flap_range(foil, flap) for flap in foil.flaps)
    joint = shape.breaks[1].eta  # WingIBPort / WingIBStbd: the end nearer to y = 0
    assert port[1] == joint and stbd[0] == joint
    assert port[0] == pytest.approx(shape.breaks[0].eta - 0.182 / length, abs=1e-15)
    assert stbd[1] == pytest.approx(shape.breaks[2].eta + 0.182 / length, abs=1e-15)
    # The lengths of the elements: 0.20577, 0.327, 0.327, 0.205 m.
    assert (port[0], port[1], stbd[0], stbd[1]) == pytest.approx(
        (0.02377 / 1.06477, 0.53277 / 1.06477, 0.53277 / 1.06477, 1.04177 / 1.06477), abs=1e-12)
    assert all(flap_hinge(foil, flap) == 0.5948 for flap in foil.flaps)
    # Today's typed MiniPOC (the frozen craft): (0.0216165, 0.5) and (0.5, 0.9783835) on its
    # symmetric half span; the file is not symmetric (ruling W2).
    typed = json.loads((ROOT / "tests/data/crafts/minipoc_typed/craft.json").read_text())
    text = json.dumps(typed)
    assert "0.021616541353383534" in text and "0.9783834586466165" in text


@pytest.mark.parametrize(("span_m", "text"), [
    ({"WingIBPorts": (0, 0.1)}, "not an element of the part"),
    ({"WingOBPort": (0, 0.1), "WingIBStbd": (0, 0.1)}, "not neighbours"),
    ({"WingIBPort": (0, 0.4)}, "goes beyond the element: its leading-edge line is 0.327"),
    ({"WingIBPort": (0, 0.2), "WingOBPort": (0, 0.1)}, "do not join"),
])
def test_flap_range_refuses_an_unknown_element_a_gap_and_a_range_outside_an_element(span_m, text):
    flap = hs.Flap("flap", limits_deg=(-7, 15), span_m=span_m)
    # The centre of the file at y = 0 of the body (Gomboc yFoil 0.372125).
    foil = hs.FoilFile(FRONT, at_m=(0.3, -0.372125, 0.25)).foil("front_foil", WING, flaps=(flap,))
    with pytest.raises(hs.InvalidDefinition, match=f"foil 'front_foil', the flap 'flap': .*{text}"):
        flap_range(foil, flap)


def test_a_flap_range_from_the_first_end_of_an_element_with_both_ends_at_one_distance():
    # The rudder AftStrut lies in the plane y = AT_M[1]: both ends at one distance from y = 0,
    # so span_m is from its first end (the top).
    flap = hs.Flap("tab", 0.7, limits_deg=(-7, 15), span_m={"AftStrut": (0.0, 0.1)})
    rudder = hs.FoilFile(AFT, at_m=AT_M).foil("rudder", "AftStrut", flaps=(flap,))
    low, high = flap_range(rudder, flap)
    assert low == 0.0 and high == pytest.approx(0.1 / rudder.shape.length_m, abs=1e-15)


# The incidence and the twist law


def test_the_incidence_turns_each_section_about_its_quarter_chord_point_as_the_cut_of_today():
    # Today's rule: `GombocSurface` turns each section about its quarter-chord point by the
    # incidence (vessels/minipoc/define.py: 2 degrees). The same leading and trailing edges, to
    # the round-off of today's lateral direction: a central difference of step 1e-6 in t, which
    # moved the turned points by up to 1.2e-13 m (straight) and 8.5e-13 m (MiniPOC) (measured).
    for path, names, tolerance in ((STRAIGHT, ("Wing",), 2e-12), (FRONT, WING, 2e-12)):
        foil = read_foil(path)
        shape = spline(hs.FoilFile(path, at_m=AT_M).foil("wing", names, incidence_deg=2.0))
        flat = spline(hs.FoilFile(path, at_m=AT_M).foil("wing", names))
        pieces = tuple(GombocPiece(foil.element(name), AT_M, False) for name in names)
        section = foil.sections_of[names[0]][0]
        surface = GombocSurface("wing", pieces, 1, section, np.radians(2.0))
        eta = np.linspace(0.02, 0.98, 25)
        edge, trailing = shape.chord_line(eta, 0.0), shape.chord_line(eta, 1.0)
        cut = surface.cut(edge[:, 1]).points(np.array([[0.0, 0.0], [1.0, 0.0]]))
        assert np.abs(cut[:, 0] - edge).max() <= tolerance
        assert np.abs(cut[:, 1] - trailing).max() <= tolerance
        # The quarter-chord points stay; the twist of each station is the incidence.
        _, t = shape.place(eta)
        _index, t_flat = flat.place(eta)
        np.testing.assert_allclose(t, t_flat, atol=1e-12)
        np.testing.assert_allclose(shape.chord_line(eta, 0.25), flat.chord_line(eta, 0.25),
                                   atol=1e-15)
        station = shape.station(0.5)
        assert station.twist_rad == np.radians(2.0)
        # A positive incidence moves the trailing edge toward the lower side (body +z).
        assert station.chord[2] > 0.0
    with pytest.raises(hs.InvalidDefinition, match="a strut has no incidence"):
        _ = hs.Strut("mast", source=FoilSource(
            "x.foil", read_foil(STRAIGHT).source.sha256, ("Wing",), AT_M, 2.0)).shape


def test_a_twist_law_that_is_not_zero_is_refused(tmp_path):
    data = json.loads(STRAIGHT.read_text())
    data["Elements"][0]["Twist"]["B"] = [0.0, 0.01, 0.01, 0.0]
    path = tmp_path / "twisted.foil"
    path.write_text(json.dumps(data))
    with pytest.raises(hs.InvalidDefinition, match=r"foil 'wing': the element 'Wing' has a twist "
                       r"law that is not zero .*set the twist law of the element to zero in "
                       r"the file, or make the part typed"):
        hs.FoilFile(path, at_m=AT_M).foil("wing", "Wing")


# The read, the document, the ids and the turn


def test_a_second_read_of_the_same_bytes_is_not_a_second_parse(tmp_path):
    copy = tmp_path / "copy.foil"
    shutil.copyfile(STEPS, copy)
    first = hs.FoilFile(STEPS, at_m=AT_M)
    count = parse_count()
    second = hs.FoilFile(copy, at_m=(0.0, 0.0, 0.0))
    assert parse_count() == count and second.sha256 == first.sha256
    assert second.elements == ("AftStrut", "AftElevatorStbd", "AftElevatorPort")


def test_a_relative_path_is_from_the_folder_of_the_python_file_that_calls():
    file = hs.FoilFile("../data/foil/straight_tapered.foil", at_m=AT_M)
    assert file.path == "../data/foil/straight_tapered.foil"
    part = file.foil("wing", "Wing")
    assert part.source is not None
    assert source_document(part.source)["path"] == "../data/foil/straight_tapered.foil"
    assert part.shape.length_m > 0.0
    with pytest.raises(hs.InvalidDefinition, match="there is no file"):
        hs.FoilFile("data/foil/straight_tapered.foil", at_m=AT_M)


def _craft(path, name="c", axes=hs.Axes.BODY, at_m=AT_M):
    file = hs.FoilFile(path, at_m=at_m)
    flap = hs.Flap("flap", limits_deg=(-7, 15), span_m={"WingIBStbd": (0.0, 0.327)})
    wing = file.foil("front_foil", WING, incidence_deg=2.0, flaps=(flap,))
    strut = file.strut("strut", "StrutStbd", ends_on={"last": wing})
    return hs.Craft(name, [wing, strut], body=BODY, axes=axes)


def test_the_document_of_a_spline_part_comes_back_equal_and_its_shape_id_holds_the_hash(tmp_path):
    craft = _craft(FRONT)
    wing = craft.part("front_foil", hs.Foil)
    assert wing.source is not None
    assert source_document(wing.source) == {
        "kind": "foil_file", "path": str(FRONT), "sha256": read_foil(FRONT).source.sha256,
        "elements": list(WING), "at_m": list(AT_M), "incidence_deg": 2.0}
    back = from_document(to_document(craft))
    assert back.parts == craft.parts and back.ids == craft.ids
    assert back.part("front_foil", hs.Foil).source == wing.source
    # The same bytes at another path: the same shape id, another whole id.
    moved = tmp_path / "moved.foil"
    shutil.copyfile(FRONT, moved)
    other = _craft(moved)
    assert other.ids.shape == craft.ids.shape and other.ids != craft.ids
    assert hs.part_shape_id(other.part("front_foil")) == hs.part_shape_id(wing)
    # One byte more: another hash, another shape id.
    changed = tmp_path / "changed.foil"
    changed.write_bytes(FRONT.read_bytes() + b"\n")
    third = _craft(changed)
    assert hs.part_shape_id(third.part("front_foil")) != hs.part_shape_id(wing)
    assert third.ids.shape != craft.ids.shape


def test_from_document_refuses_a_wrong_key_with_an_error_of_the_package():
    sha = read_foil(FRONT).source.sha256
    with pytest.raises(hs.HsError, match="unknown key"):
        FoilSource.from_document("x.foil", sha, {"elements": ["Wing"], "at_m": [0, 0, 0],
                                                 "incidence_deg": 0.0, "laws": []})
    made = FoilSource.from_document("x.foil", sha, {"elements": ["Wing"], "at_m": [0, 1, 2],
                                                    "incidence_deg": 0})
    assert made == FoilSource("x.foil", sha, ("Wing",), (0.0, 1.0, 2.0), 0.0)


def test_a_craft_written_with_y_to_port_and_z_up_turns_at_m_and_gives_the_body_shape():
    gomboc_at = (0.86759, 0.372125, 0.04861)
    body_at = (0.86759, -0.372125, -0.04861)
    in_gomboc = _craft(FRONT, axes=GOMBOC_AXES, at_m=gomboc_at)
    in_body = _craft(FRONT, at_m=body_at)
    turned = in_gomboc.part("front_foil", hs.Foil).source
    assert isinstance(turned, FoilSource) and is_turned(turned)
    assert turned.at_m == body_at
    assert turned == in_body.part("front_foil", hs.Foil).source
    eta = np.linspace(0.0, 1.0, 11)
    for name, kind in (("front_foil", hs.Foil), ("strut", hs.Strut)):
        one, two = in_gomboc.part(name, kind).shape, in_body.part(name, kind).shape
        np.testing.assert_array_equal(one.mean_surface(eta, [0.0, 1.0])[0],
                                      two.mean_surface(eta, [0.0, 1.0])[0])
    # The front foil of the file at the place of Gomboc: the centre of the two halves is at body
    # y -0.000125 (yFoil 0.372125 against the file joint 0.372).
    shape = in_gomboc.part("front_foil", hs.Foil).shape
    joint = shape.station(shape.breaks[1].eta)
    assert joint.le_m[1] == pytest.approx(-0.000125, abs=1e-12)
    with pytest.raises(hs.InvalidDefinition, match="already in body axes"):
        hs.Craft("again", [hs.Foil("w", source=turned)], body=BODY, axes=GOMBOC_AXES)


def test_a_spline_part_goes_through_pickle_and_its_shape_is_made_again():
    wing = _craft(FRONT).part("front_foil", hs.Foil)
    eta = np.linspace(0.0, 1.0, 7)
    nodes = wing.shape.mean_surface(eta, [0.0, 0.5, 1.0])[0]
    copied = pickle.loads(pickle.dumps(wing))
    assert copied == wing and hash(copied) == hash(wing)
    np.testing.assert_array_equal(copied.shape.mean_surface(eta, [0.0, 0.5, 1.0])[0], nodes)


def test_the_parts_refuse_an_unknown_element_and_a_name_given_two_times():
    file = hs.FoilFile(FRONT, at_m=AT_M)
    with pytest.raises(hs.UnknownKeys, match="has no element 'WingIBPrt'; did you mean WingIBPort"):
        file.foil("w", ("WingIBPrt",))
    with pytest.raises(hs.InvalidDefinition, match="comes two times"):
        file.strut("s", ("StrutStbd", "StrutStbd"))


# The flag `IsSectionFlipped` (rule 1 of the POC craft design, 6.1). In the part ("Inner",
# "Outer") of `curved.foil`, "Outer" runs against the span; in the part ("Outer", "Inner"),
# "Inner" does (`test_an_element_that_runs_against_the_span_is_reversed`). The copy of
# `reversed_element` has the same shape as the element of the file, with its ends exchanged.


def _made(tmp_path, document, flagged=(), name="made.foil"):
    """`document` written to `tmp_path / name`, with `IsSectionFlipped` true on the elements
    `flagged`. Give each file of one test its own `name`."""
    data = json.loads(json.dumps(document))
    for element in data["Elements"]:
        if element["Name"] in flagged:
            element["IsSectionFlipped"] = True
    path = tmp_path / name
    path.write_text(json.dumps(data))
    return path


def _reversed(shape: hs.Shape) -> list[bool]:
    return [bool(piece.reversed) for piece in cast(SplineShape, shape)._pieces]  # pyright: ignore[reportPrivateUsage]


def _assert_same_shape(one: hs.Shape, two: hs.Shape) -> None:
    assert one.length_m == pytest.approx(two.length_m, abs=1e-12)
    for eta in np.linspace(0.0, 1.0, 41):
        a, b = one.station(float(eta)), two.station(float(eta))
        np.testing.assert_allclose(a.le_m, b.le_m, rtol=0.0, atol=1e-12)
        np.testing.assert_allclose(a.lateral, b.lateral, rtol=0.0, atol=1e-12)
        np.testing.assert_allclose(a.chord, b.chord, rtol=0.0, atol=1e-12)
        assert a.chord_m == pytest.approx(b.chord_m, abs=1e-12)
        assert a.twist_rad == pytest.approx(b.twist_rad, abs=1e-12)


def _flag_refusal(path, elements) -> hs.InvalidDefinition:
    wing = hs.FoilFile(path, at_m=AT_M).foil("wing", elements)
    with pytest.raises(hs.InvalidDefinition) as caught:
        _ = wing.shape.length_m
    assert ("HS accepts the flag only on an element that runs against the span order of a part "
            "of 2 or more elements, not on a reflection: give the elements in an order of the "
            "span in which each flagged element that is not a reflection runs against it (list a "
            "foil from port to starboard to have its upper side up)") in caught.value.message
    return caught.value


def test_a_flagged_element_that_runs_against_the_span_is_accepted(tmp_path):
    # The middle element of the file ("Outer") with its span reversed and the flag true: in the
    # part ("Outer", "Inner") it runs against the span. The flag changes nothing in the shape.
    copy = reversed_element(json.loads(CURVED.read_text()), "Outer")
    path = _made(tmp_path, copy, flagged=("Outer",))
    flagged = hs.FoilFile(path, at_m=AT_M).foil("wing", ("Outer", "Inner")).shape
    assert _reversed(flagged) == [True, True]
    _assert_same_shape(flagged, hs.FoilFile(CURVED, at_m=AT_M).foil("wing", ("Outer", "Inner")).shape)
    # The file as it is, with the flag on "Outer": it runs against the span in ("Inner", "Outer").
    path = _made(tmp_path, json.loads(CURVED.read_text()), flagged=("Outer",), name="as_is.foil")
    flagged = hs.FoilFile(path, at_m=AT_M).foil("wing", ("Inner", "Outer")).shape
    assert _reversed(flagged) == [False, True]
    _assert_same_shape(flagged, hs.FoilFile(CURVED, at_m=AT_M).foil("wing", ("Inner", "Outer")).shape)


def test_a_flagged_element_that_runs_with_the_span_is_refused(tmp_path):
    # The same made file as the first case above, in the other order: "Outer" runs with the span.
    copy = reversed_element(json.loads(CURVED.read_text()), "Outer")
    error = _flag_refusal(_made(tmp_path, copy, flagged=("Outer",)), ("Inner", "Outer"))
    assert error.data["flipped"] == "with the span" and error.data["element"] == "Outer"
    assert "'Outer' has IsSectionFlipped true and runs with the span order of the part" in (
        error.message)


def test_a_flagged_element_in_a_part_of_one_element_is_refused(tmp_path):
    path = _made(tmp_path, json.loads(CURVED.read_text()), flagged=("Inner",))
    error = _flag_refusal(path, ("Inner",))
    assert error.data["flipped"] == "one element" and error.data["element"] == "Inner"
    assert "a part of one element always runs with its span" in error.message
    # The other elements of the file are not changed by the flag of "Inner".
    _ = hs.FoilFile(path, at_m=AT_M).foil("outer", ("Outer",)).shape.length_m


def test_a_flagged_reflection_is_refused(tmp_path):
    # "Inner" and "Outer" have their reflections; "OuterR" runs against the span in the part
    # ("InnerR", "OuterR"), so only the reflection is the cause of the refusal.
    data = json.loads(CURVED.read_text())
    for element in data["Elements"][:2]:
        element["DuplicatedAndReflected"] = True
        element["DuplicatedAndReflectedName"] = element["Name"] + "R"
    plain = _made(tmp_path, data, name="plain.foil")
    assert _reversed(hs.FoilFile(plain, at_m=AT_M).foil("w", ("InnerR", "OuterR")).shape) == [
        False, True]
    error = _flag_refusal(_made(tmp_path, data, flagged=("Outer",)), ("InnerR", "OuterR"))
    assert error.data["flipped"] == "reflection" and error.data["element"] == "OuterR"
    assert "'OuterR' (the reflection of 'Outer'" in error.message


def test_a_reversed_element_with_no_flag_is_accepted_as_before(tmp_path):
    # The copy of `reversed_element` with the flag false: "Outer" now runs with the span in
    # ("Inner", "Outer"), and the shape is the shape of the file.
    document = json.loads(CURVED.read_text())
    kept = copy_module.deepcopy(document)
    copy = reversed_element(document, "Outer")
    assert document == kept  # the helper does not change its input
    assert copy != document  # and the copy differs from it
    path = _made(tmp_path, copy)
    for order, directions in ((("Inner", "Outer"), [False, False]),
                              (("Outer", "Inner"), [True, True])):
        shape = hs.FoilFile(path, at_m=AT_M).foil("wing", order).shape
        assert _reversed(shape) == directions
        _assert_same_shape(shape, hs.FoilFile(CURVED, at_m=AT_M).foil("wing", order).shape)


# The real files: a mesh


def test_the_minipoc_from_its_two_files_meshes_with_finite_nodes():
    craft = hs.Craft("minipoc_files", minipoc_parts(), body=BODY, axes=GOMBOC_AXES)
    solve = hs.Solve(dt_s=0.005, reference_speed_ms=6.0, speed_range_ms=(4.5, 8.0))
    made = hs.mesh_unchecked(craft, solve)
    for part in craft.lifting_parts():
        assert np.isfinite(made.of(part).nodes).all()
        assert np.isfinite(made.loft_of(part).points).all()
    assert made.report.passed  # 56 gate results, measured (Task 3 report)


FRONT_C = ROOT / "vessels/poc/assets/260723_elliptic_front_C.foil"
"""The POC front file C (Gomboc 4be11b2): `WingOBPort` has `IsSectionFlipped` true and runs from
the junction to the tip, against the span order of the wing."""
WING_C = ("WingOBPort", "WingIBPort", "WingIBStbd", "WingOBStbd")


def test_the_real_front_file_loads():
    wing = hs.FoilFile(FRONT_C, at_m=(0, 0, 0)).foil("wing", WING_C, joint_gap_m=1e-3)
    assert [e.name for e in wing.shape.elements] == list(WING_C)
    assert _reversed(wing.shape)[0] is True
    notes = wing.shape.build_notes
    # 2 notes, measured: the two joints of an inboard and an outboard element are above the
    # strict values (the chord jumps by 0.52 mm, the leading edges are 0.129 mm apart). The joint
    # of the two inboard elements is inside the strict values (1.3e-15 m).
    assert len(notes) == 2
    assert any("WingOBPort" in note and "WingIBPort" in note for note in notes)
    assert any("WingIBStbd" in note and "WingOBStbd" in note for note in notes)


def test_the_lattice_of_the_flagged_wing_equals_the_lattice_of_a_span_reversed_copy(tmp_path):
    copy = tmp_path / "front_c_reversed.foil"
    copy.write_text(json.dumps(reversed_element(json.loads(FRONT_C.read_text()), "WingOBPort")))
    solve = hs.Solve(dt_s=0.01, reference_speed_ms=12.0, speed_range_ms=(8.0, 18.0))
    nodes = []
    for path, directions in ((FRONT_C, [True, False, False, False]),
                             (copy, [False, False, False, False])):
        wing = hs.FoilFile(path, at_m=(0, 0, 0)).foil("wing", WING_C, joint_gap_m=1e-3)
        # The two wings run on different orientations of `WingOBPort`: the real file has it
        # against the span, the copy with the span.
        assert _reversed(wing.shape) == directions
        craft = hs.Craft("front_c", [wing], body=BODY, axes=GOMBOC_AXES)
        nodes.append(hs.mesh_unchecked(craft, solve).of(wing).nodes)
    assert np.abs(nodes[0] - nodes[1]).max() <= 1e-9  # m; measured: 7.8e-16 m (19 x 8 nodes)


@pytest.mark.parametrize("incidence_deg", [-5.0, 0.0, 5.0])
def test_the_flap_range_by_elements_is_the_breaks_at_each_incidence(incidence_deg):
    port = hs.Flap("flap_port", limits_deg=(-9, 15), elements=("WingOBPort", "WingIBPort"))
    stbd = hs.Flap("flap_stbd", limits_deg=(-9, 15), elements=("WingIBStbd", "WingOBStbd"))
    wing = hs.FoilFile(FRONT_C, at_m=(0, 0, 0)).foil(
        "wing", WING_C, incidence_deg=incidence_deg, joint_gap_m=1e-3, flaps=[port, stbd])
    middle = wing.shape.breaks[1].eta
    assert flap_range(wing, port) == (0.0, middle)
    assert flap_range(wing, stbd) == (middle, 1.0)
    assert flap_hinge(wing, port) == flap_hinge(wing, stbd)  # the flap rule passed: no overlap


def test_a_flap_over_one_element_has_the_range_of_that_element():
    flap = hs.Flap("flap", 0.7, limits_deg=(-9, 15), elements="Inner")
    wing = hs.FoilFile(CURVED, at_m=AT_M).foil("wing", ("Inner", "Outer"), flaps=[flap])
    inner = wing.shape.elements[0]
    assert flap_range(wing, flap) == (inner.eta_from, inner.eta_to)
    # the order of the names does not matter, and both elements are the whole span
    both = hs.Flap("flap", 0.7, limits_deg=(-9, 15), elements=("Outer", "Inner"))
    whole = hs.FoilFile(CURVED, at_m=AT_M).foil("wing", ("Inner", "Outer"), flaps=[both])
    assert flap_range(whole, both) == (0.0, 1.0)


def test_elements_that_are_not_neighbours_are_refused():
    flap = hs.Flap("flap", limits_deg=(-9, 15), elements=("WingOBPort", "WingIBStbd"))
    wing = hs.FoilFile(FRONT_C, at_m=(0, 0, 0)).foil("wing", WING_C, joint_gap_m=1e-3,
                                                      flaps=[flap])
    with pytest.raises(hs.InvalidDefinition, match=r"foil 'wing', the flap 'flap': elements "
                       r"names 'WingOBPort' and 'WingIBStbd', which are not neighbours"):
        flap_range(wing, flap)


def test_an_unknown_element_of_a_flap_is_refused_with_the_nearest_name():
    flap = hs.Flap("flap", 0.7, limits_deg=(-9, 15), elements=("Inner", "Outers"))
    wing = hs.FoilFile(CURVED, at_m=AT_M).foil("wing", ("Inner", "Outer"), flaps=[flap])
    with pytest.raises(hs.InvalidDefinition, match=r"foil 'wing', the flap 'flap': elements "
                       r"names the element 'Outers', which is not an element of the part .*did "
                       r"you mean Outer\?"):
        flap_range(wing, flap)


def test_a_flap_by_elements_and_a_flap_by_eta_that_overlap_are_refused():
    one = hs.Flap("one", 0.7, limits_deg=(-9, 15), elements="Inner")
    two = hs.Flap("two", 0.7, limits_deg=(-9, 15), eta=(0.0, 1.0))
    wing = hs.FoilFile(CURVED, at_m=AT_M).foil("wing", ("Inner", "Outer"), flaps=[one, two])
    with pytest.raises(hs.InvalidDefinition, match="overlap"):
        flap_range(wing, one)
