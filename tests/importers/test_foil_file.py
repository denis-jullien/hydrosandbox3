"""The spline kind (stage 3, Task 3): a part made from the laws of the elements of a Gomboc
`.foil` file (`hs.FoilFile`, `hydrosandbox.importers.foil_file`).

The two gate tests of design section 11 are the first two tests. The made files of
`tests/data/foil/` (`straight_tapered.foil`, `curved.foil`) are small JSON files that the reader
of today reads; `aft_250915.foil` is a copy of the file of the Gomboc project whose elevator has
a section index that changes along the element.
"""

from __future__ import annotations

import itertools
import json
import pickle
import shutil
from pathlib import Path

import numpy as np
import pytest

import hydrosandbox as hs
from hydrosandbox.definition.parts import flap_hinge, flap_range
from hydrosandbox.definition.shape import checked_runs
from hydrosandbox.definition.source import is_turned, source_document
from hydrosandbox.importers.foil_file import FoilSource, SplineShape, parse_count
from hydrosandbox.importers.gomboc import GombocPiece, GombocSurface, read_foil
from hydrosandbox.mesh.lattice import lattice
from hydrosandbox.mesh.loft import loft
from hydrosandbox.project.document import from_document, to_document

ROOT = Path(__file__).resolve().parents[2]
DATA = ROOT / "tests" / "data" / "foil"
STRAIGHT = DATA / "straight_tapered.foil"
CURVED = DATA / "curved.foil"
STEPS = DATA / "aft_250915.foil"
ASSETS = ROOT / "vessels" / "minipoc" / "assets"
FRONT = ASSETS / "front_251017_v4.foil"
AFT = ASSETS / "aft_251017_v5_5cm.foil"
WING = ("WingOBPort", "WingIBPort", "WingIBStbd", "WingOBStbd")
AT_M = (0.3, -0.1, 0.25)
BODY = hs.Body(70.0, (0.0, 0.0, 0.3),
               inertia_cg_kgm2=((1.0, 0.0, 0.0), (0.0, 1.0, 0.0), (0.0, 0.0, 1.0)))
GOMBOC_AXES = hs.Axes("+x", "-y", "-z")


def body_point(file_point, at_m=AT_M, mirror=False):
    """A point of the file (x forward, y to port, z up) in body axes."""
    x, y, z = file_point
    return np.array([x, y if mirror else -y, -z]) + np.asarray(at_m)


def reader_point(element, t, at_m=AT_M):
    """The leading edge, the quarter-chord point and the chord of the reader at `t`."""
    stations = element.station([t])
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


def _polyline_eta(foil, names, at_m=AT_M, samples=4097):
    """The fraction of the arc length along the leading edges of the reader (a sum of 4097
    samples of each element), in the order of the span (`reversed` names run t 1 -> 0)."""
    lengths, lines = [], []
    for name, backward in names:
        t = np.linspace(0.0, 1.0, samples)
        stations = foil.element(name).station(t)
        x = stations.sweep_m + 0.25 * stations.chord_m
        points = np.column_stack((x, -stations.quarter_chord_yz[:, 0],
                                  -stations.quarter_chord_yz[:, 1])) + np.asarray(at_m)
        steps = np.linalg.norm(np.diff(points, axis=0), axis=1)
        arc = np.concatenate(([0.0], np.cumsum(steps)))
        lines.append((t, arc, backward))
        lengths.append(arc[-1])
    return lines, lengths


def test_eta_is_the_fraction_of_the_arc_length_of_the_leading_edge_line():
    wing = hs.FoilFile(CURVED, at_m=AT_M).foil("wing", ("Inner", "Outer"))
    shape = wing.shape
    assert isinstance(shape, SplineShape)
    lines, lengths = _polyline_eta(read_foil(CURVED), [("Inner", False), ("Outer", True)])
    total = sum(lengths)
    assert shape.length_m == pytest.approx(total, rel=1e-7)
    worst = 0.0
    start = 0.0
    for index, ((t, arc, backward), length) in enumerate(zip(lines, lengths, strict=True)):
        sample = np.linspace(0.0, 1.0, 33)
        expected = start + (length - np.interp(sample, t, arc) if backward
                            else np.interp(sample, t, arc)) / total
        worst = max(worst, float(np.abs(shape.eta_of(index, sample) - expected).max()))
        start += length / total
    assert worst <= 1e-7, worst  # the error of the sum of 4097 samples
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


def test_a_corner_is_where_two_elements_meet_with_a_jump_of_the_tangent():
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
    assert corner.lateral_cos == pytest.approx(float(lateral[0] @ lateral[1]), abs=1e-16)
    assert corner.mitre == 1.0 and corner.turn_rad > 0.1
    # The straight wing of one element has no corner.
    assert hs.FoilFile(STRAIGHT, at_m=AT_M).foil("w", "Wing").shape.corners == ()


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
        ids = [int(element.station([tk]).section_id[0]) for tk in t]
        assert sorted(ids) == [0, 1]
        _, (t_step,) = shape.place([boundary])
        assert element.section_id.at([t_step])[0] == pytest.approx(0.5, abs=1e-12)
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
                       r"law that is not zero .*ruling W11"):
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


# The real files: a mesh


def minipoc_parts():
    """The parts of the MiniPOC from its two files, at the places of the sketch (Gomboc axes):
    the front file as one foil of its four wing elements and its two struts, the aft file as an
    elevator and a rudder on each side."""
    front = hs.FoilFile(FRONT, at_m=(0.86759, 0.372125, 0.04861))
    flaps = tuple(hs.Flap(f"flap_{side.lower()}", limits_deg=(-7, 15),
                          span_m={f"WingIB{side}": (0, 0.327), f"WingOB{side}": (0, 0.182)})
                  for side in ("Port", "Stbd"))
    wing = front.foil("front_foil", WING, incidence_deg=2.0, flaps=flaps)
    parts: list[hs.Part] = [wing,
                            front.strut("front_strut_port", "StrutPort", ends_on={"last": wing}),
                            front.strut("front_strut_stbd", "StrutStbd", ends_on={"last": wing})]
    for side, sign in (("stbd", -1.0), ("port", 1.0)):
        aft = hs.FoilFile(AFT, at_m=(0.084641, sign * 0.381541, 0.066301))
        elevator = aft.foil(f"elevator_{side}", ("AftElevatorPort", "AftElevatorStbd"))
        parts += [elevator, aft.strut(f"rudder_{side}", "AftStrut", ends_on={"last": elevator})]
    return parts


def test_the_minipoc_from_its_two_files_meshes_with_finite_nodes():
    craft = hs.Craft("minipoc_files", minipoc_parts(), body=BODY, axes=GOMBOC_AXES)
    solve = hs.Solve(dt_s=0.005, reference_speed_ms=6.0, speed_range_ms=(4.5, 8.0))
    made = hs.mesh_unchecked(craft, solve)
    for part in craft.lifting_parts():
        assert np.isfinite(made.of(part).nodes).all()
        assert np.isfinite(made.loft_of(part).points).all()
    assert made.report.passed  # 56 gate results, measured (Task 3 report)
