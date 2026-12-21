"""The sampling of a shape that is not typed (stage 3, Task 4; design 6.2, 6.3).

The loft of a spline part has its stations at the lattice lines, the corners, the breaks, the
tips and the own stations of the shape, and places that the mesh adds until the straight blend
of two neighbour loops is within `loft_tolerance` of the shape at their middle. A jump of the
surface (a corner of two section planes, a step of the airfoil) is held by a band of two loops.
A typed part adds no station. Before the refinement, each interval wider than 1 / 8 of its element
is cut into equal steps (the seed, `SEED_STEPS`): the refinement checks the middle of an interval
only. The mean surface that a declared end is measured against follows the same rule. The place
of an end on a spline part is a corner, a break or an own station within 5 % of the end chord,
else the nearest station line. A step of the airfoil of a spline part is a hard point of the
lattice (ruling X7), so each strip takes one table of one step run.
"""

from __future__ import annotations

import dataclasses
import json
from functools import cached_property

import numpy as np
import pytest
from foil_files import AFT, BODY, DATA, ROOT, minipoc_craft
from made_source import RunsShape
from numpy.typing import ArrayLike, NDArray

import hydrosandbox as hs
from hydrosandbox.definition.section_table import section_id
from hydrosandbox.definition.shape import AirfoilRun
from hydrosandbox.importers.foil_file import SplineShape
from hydrosandbox.mesh import junctions as junctions_module
from hydrosandbox.mesh.gates import normals
from hydrosandbox.mesh.junctions import (
    _nearest_eta,  # pyright: ignore[reportPrivateUsage]
    declared_junctions,
    grid_triangles,
    point_segment_distances,
    point_triangle_distances,
    surface_eta,
)
from hydrosandbox.mesh.lattice import KINK_RAD, SAME_ETA, hard_points, lattice, step_places
from hydrosandbox.mesh.loft import (
    JUMP_ETA,
    LOFT_MOST,
    SEED_STEPS,
    loft,
    loop_points,
    tolerance_eta,
)
from hydrosandbox.mesh.mesh import loft_eta
from hydrosandbox.solver.drag_tables import strip_tables
from hydrosandbox.solver.layout import layout
from tests.importers.reversed_element import reversed_element

SOLVE = hs.Solve(dt_s=0.005, reference_speed_ms=6.0, speed_range_ms=(4.5, 8.0))
STEPS = DATA / "aft_250915.foil"
STRAIGHT = DATA / "straight_tapered.foil"
X = np.linspace(0.0, 1.0, 17)  # the points of a station line (`junctions._CHORD_POINTS`)
TABLES = hs.read_section_tables(DATA.parent / "tables" / "boat")

# The loft stations of each part of the file MiniPOC at the default tolerance (1e-3; measured,
# Task 4 report): the typed MiniPOC of today has 21, 10, 37 and 13. The front foil had 23 before
# the seed (Task 4 fix round 1, finding I1): its outer elements are 0.193 of the span, and its
# lattice lines are up to 0.0587 apart, more than 0.193 / 8, so the seed adds 20 stations. Its
# surface is the straight blend to 3.9e-16 m, so its loft volume does not move.
LOFT_STATIONS = {"front_foil": 43, "front_strut_port": 10, "front_strut_stbd": 10,
                 "elevator_stbd": 43, "rudder_stbd": 10, "elevator_port": 43, "rudder_port": 10}


@pytest.fixture(scope="module")
def minipoc():
    craft = minipoc_craft()
    return craft, hs.mesh(craft, SOLVE)


def _middle_distance(points, eta):
    """The largest distance of the straight blend of each two neighbour stations of `eta` from
    the points at their middle `eta` (the rule of the refinement), and that middle."""
    middle = 0.5 * (eta[:-1] + eta[1:])
    blend = 0.5 * (points(eta[:-1]) + points(eta[1:]))
    gap = np.max(np.linalg.norm(points(middle) - blend, axis=-1), axis=-1)
    return gap, middle


def _inside_distance(points, eta, count=7):
    """The largest distance of the straight blend of each two neighbour stations from the points
    at `count` places inside the interval (not only at the middle), over all intervals."""
    low, high = points(eta[:-1]), points(eta[1:])
    largest = 0.0
    for f in np.arange(1, count + 1) / (count + 1):
        inside = points(eta[:-1] + f * np.diff(eta))
        largest = max(largest, float(np.max(np.linalg.norm(
            inside - ((1.0 - f) * low + f * high), axis=-1))))
    return largest


def _surface_gap(points, eta, count=7):
    """The largest distance from the points at `count` places inside each interval of `eta` to
    the triangles (`grid_triangles`) between the points of its two stations."""
    largest = 0.0
    lines = points(eta)
    for k in range(eta.size - 1):
        triangles = grid_triangles(lines[k:k + 2])[0]
        inside = points(eta[k] + np.arange(1, count + 1) / (count + 1) * (eta[k + 1] - eta[k]))
        found = point_triangle_distances(inside.reshape(-1, 3), triangles)[1]
        largest = max(largest, float(np.max(np.min(found, axis=1))))
    return largest


# The loft


def test_a_typed_part_adds_no_loft_station_at_any_tolerance():
    craft = hs.reference_boat()
    assert hs.TypedShape.ruled and not SplineShape.ruled
    one, two = hs.mesh(craft, SOLVE), hs.mesh(craft, SOLVE.with_(loft_tolerance=1e-6))
    for part in craft.lifting_parts():
        shape = one.shape_of(part)
        eta = np.array([0.0, 0.5, 1.0])
        assert tolerance_eta(shape, eta, loop_points(shape, 40), 1e-6, surface="s") is eta
        np.testing.assert_array_equal(one.loft_of(part).points, two.loft_of(part).points)
        np.testing.assert_array_equal(one.loft_of(part).loops, two.loft_of(part).loops)


def test_the_loft_of_a_spline_part_holds_the_lattice_the_breaks_and_places_by_the_tolerance(
        minipoc):
    craft, made = minipoc
    tolerance = SOLVE.loft_tolerance
    for part in craft.lifting_parts():
        shape, lat = made.shape_of(part), made.of(part)
        eta = loft_eta(shape, lat, tolerance)
        assert made.loft_of(part).loops.size - 1 == eta.size == LOFT_STATIONS[part.name]
        assert eta[0] == 0.0 and eta[-1] == 1.0 and np.all(np.diff(eta) > SAME_ETA)
        for value in (*lat.eta, *shape.stations, *(item.eta for item in shape.breaks)):
            assert np.min(np.abs(eta - value)) <= SAME_ETA
        limit_m = tolerance * shape.mean_chord_m
        gap, _ = _middle_distance(loop_points(shape, 40), eta)
        assert np.max(gap) <= limit_m
        # Inside the intervals (7 places each, not only the middle): the largest distance is at
        # the middle, 0.93 of the limit on the elevators (measured, Task 4 report).
        assert _inside_distance(loop_points(shape, 40), eta) <= limit_m
        # The breaks of the MiniPOC files are continuous (a jump of about 1e-9 m): no band.
        for item in shape.breaks:
            assert not np.any((eta > item.eta - 2.0 * JUMP_ETA) & (eta < item.eta))


def test_a_coarser_tolerance_gives_fewer_loft_stations_of_the_same_set(minipoc):
    craft, made = minipoc
    elevator = craft.part("elevator_port", hs.Foil)
    shape, lat = made.shape_of(elevator), made.of(elevator)
    found = {tolerance: loft_eta(shape, lat, tolerance) for tolerance in (1e-2, 1e-3, 1e-4)}
    assert [found[t].size for t in (1e-2, 1e-3, 1e-4)] == [23, 43, 125]  # measured
    assert set(found[1e-2]) <= set(found[1e-3]) <= set(found[1e-4])
    coarse = hs.mesh(craft, SOLVE.with_(loft_tolerance=1e-2))
    assert coarse.loft_of(elevator).loops.size - 1 == 23
    assert coarse.solve.mesh_id != made.solve.mesh_id


def test_a_surface_that_needs_too_many_stations_is_refused_with_the_numbers(minipoc):
    craft, made = minipoc
    elevator = craft.part("elevator_stbd", hs.Foil)
    shape = made.shape_of(elevator)
    # The loft (1313 stations at 1e-6, measured): the refusal comes when the rule adds station
    # LOFT_MOST + 1.
    with pytest.raises(hs.InvalidDefinition) as caught:
        loft_eta(shape, made.of(elevator), 1e-6)
    text = str(caught.value)
    assert "elevator_stbd" in text
    assert f"the loft needs more than {LOFT_MOST} added stations" in text
    assert "loft_tolerance 1e-06" in text and "the largest distance" in text and "at eta" in text
    assert "give a larger loft_tolerance" in text
    data = caught.value.data
    assert data["field"] == "loft_tolerance"
    assert data["count"] == LOFT_MOST + 1 and data["most"] == LOFT_MOST
    assert data["distance_m"] > 1e-6 * shape.mean_chord_m
    # The mesh: the junction surface of the elevator is refused first (it is made before the
    # loft).
    with pytest.raises(hs.InvalidDefinition, match=(
            "foil 'elevator_stbd': the mean surface that a junction end is measured against "
            f"needs more than {LOFT_MOST} added stations")):
        hs.mesh_unchecked(craft, SOLVE.with_(loft_tolerance=1e-6))


def test_the_bound_counts_only_the_stations_that_the_rule_adds():
    # Finding M2: 1201 given stations on a straight element (more than LOFT_MOST) need no added
    # station, so they are not refused (they were before the fix round: "with 1201 stations").
    shape = hs.FoilFile(STRAIGHT, at_m=(0, 0, 0)).foil("w", "Wing").shape
    given = np.linspace(0.0, 1.0, 1201)
    found = tolerance_eta(shape, given, loop_points(shape, 40), 1e-3, surface="the loft")
    np.testing.assert_array_equal(found, given)


def test_a_station_outside_0_to_1_is_refused_and_the_tips_are_added():
    # Task 4 re-review: the merge adds the tips when the given stations do not hold them, and a
    # value outside [0, 1] is refused (it was kept with no error after the fix round of Task 4).
    shape = hs.FoilFile(STRAIGHT, at_m=(0, 0, 0)).foil("w", "Wing").shape
    found = tolerance_eta(shape, np.array([0.5]), loop_points(shape, 40), 1e-3, surface="the loft")
    assert found[0] == 0.0 and found[-1] == 1.0 and 0.5 in set(found)
    for value in (-1e-12, 1.0 + 1e-12, float("nan")):
        with pytest.raises(hs.InvalidDefinition, match=r"the station eta \S+ of the loft is not "
                                                        r"in \[0, 1\]"):
            tolerance_eta(shape, np.array([0.0, value, 1.0]), loop_points(shape, 40), 1e-3,
                          surface="the loft")


class _Jumped(SplineShape):
    """A spline shape with its surface moved by 1 mm along body z for `eta` of 0.3 and more: a
    jump that is not a break, a corner or a step of the airfoil."""

    def surface(self, eta: ArrayLike, s: ArrayLike) -> tuple[NDArray[np.float64],
                                                             NDArray[np.float64]]:
        upper, lower = super().surface(eta, s)
        move = np.where(np.asarray(eta) >= 0.3, 1e-3, 0.0)[:, None, None] * np.array([0, 0, 1])
        return upper + move, lower + move


def test_a_jump_of_the_surface_at_another_place_is_refused_with_the_place():
    exact = hs.FoilFile(DATA / "straight_tapered.foil", at_m=(0, 0, 0)).foil("w", "Wing").shape
    assert isinstance(exact, SplineShape)
    shape = _Jumped(exact.source, exact.owner, exact.declared_at)
    with pytest.raises(hs.InvalidDefinition,
                       match=r"the surface jumps at eta 0\.3, which is not a break"):
        tolerance_eta(shape, np.array([0.0, 1.0]), loop_points(shape, 40), 1e-3,
                      surface="the loft")


# Breaks and steps


def test_a_break_of_a_spline_part_is_a_station_and_a_hard_point_and_not_a_bend(minipoc):
    # Ruling X4 refuses a jump of the section at a joint of a spline shape (a jump of the
    # lateral direction or of the chord, a gap of the trailing edge). A turn of the 3-D
    # leading-edge line at a joint with equal lateral directions is legal (`curved.foil`, the
    # next test). The corners of the MiniPOC files are of round-off size (6.6e-16 to 2.7e-15 rad
    # on the wing, 1.7e-15 rad at the elevator root; the laterals equal to 1e-15). Such a corner
    # is no bend for the loft (`_holds_bends`), no bend for the normals gate and no kink of the
    # lattice; the break is a loft station and a lattice hard point.
    craft, made = minipoc
    for name in ("front_foil", "elevator_port"):
        part = craft.part(name, hs.Foil)
        shape, lat = made.shape_of(part), made.of(part)
        breaks = [item.eta for item in shape.breaks]
        for corner in shape.corners:
            assert corner.eta in breaks and corner.mitre == 1.0
            assert corner.turn_rad < 1e-14 < KINK_RAD
            assert corner.lateral_cos >= 1.0 - 1e-15
        assert set(breaks) <= set(hard_points(part, part.flaps, (), shape=shape))
        assert set(breaks) <= set(lat.eta)
        assert set(breaks) <= set(loft_eta(shape, lat, SOLVE.loft_tolerance))
        # The loft takes stations that leave out each break: no bend to hold.
        loft(part, eta=[0.0, 0.3, 0.7, 1.0], shape=shape)
        result = normals(part, lat, shape=shape)
        assert result.passed and "0 across a bend" in result.message


def test_a_turn_of_the_leading_edge_line_at_a_break_with_one_lateral_direction_is_no_bend():
    # `curved.foil`: the slopes of the sweep and the chord laws change at the break of "Inner"
    # and "Outer", so the leading-edge line turns there by 0.0353 rad (below KINK_RAD); the two
    # lateral directions are equal and the mitre is 1. The break is a loft station and a hard
    # point (as a break, not as a kink), and the corner is no bend for the loft and for the
    # normals gate.
    foil = hs.FoilFile(DATA / "curved.foil", at_m=(0, 0, 0)).foil("wing", ("Inner", "Outer"))
    made = hs.mesh(hs.Craft("curved", [foil], body=BODY), SOLVE)
    shape, lat = made.shape_of(foil), made.of(foil)
    (corner,) = shape.corners
    (item,) = shape.breaks
    assert corner.eta == item.eta and 0.035 < corner.turn_rad < 0.036 < KINK_RAD
    assert corner.mitre == 1.0
    assert np.max(np.abs(corner.lateral[1] - corner.lateral[0])) <= 1e-12
    assert item.eta in set(hard_points(foil, (), (), shape=shape))
    assert item.eta in set(lat.eta)
    assert item.eta in set(loft_eta(shape, lat, SOLVE.loft_tolerance))
    eta = [0.0, 0.3, 0.7, 1.0]
    assert min(abs(value - item.eta) for value in eta) > 0.01
    loft(foil, eta=eta, shape=shape)  # `_holds_bends` sees no bend
    result = normals(foil, lat, shape=shape)
    assert result.passed and "0 across a bend" in result.message


def _step_craft():
    elevator = hs.FoilFile(STEPS, at_m=(0.0, 0.0, 0.5)).foil(
        "elevator", ("AftElevatorPort", "AftElevatorStbd"))
    return elevator, hs.Craft("steps", [elevator], body=BODY)


def _step_tables(shape):
    """A table with no hinge for each airfoil of `shape`: the NACA 0012 table of the tests with
    the section id of the airfoil."""
    (strut_table,) = (table for table in TABLES if table.hinge_x_over_c is None)
    airfoils = {run.airfoil_from.name: run.airfoil_from for run in shape.airfoils}
    return tuple(dataclasses.replace(strut_table, section=section_id(airfoil), name=name)
                 for name, airfoil in airfoils.items())


def test_a_step_of_the_airfoil_is_a_band_of_the_loft_and_of_the_junction_surface():
    elevator, craft = _step_craft()
    made = hs.mesh(craft, SOLVE)  # each gate passes with the bands (`GateFailed` else)
    assert made.report.passed
    shape = made.shape_of(elevator)
    steps = [run.eta_to for run in shape.airfoils[:-1]]
    assert len(steps) == 2
    eta = loft_eta(shape, made.of(elevator), SOLVE.loft_tolerance)
    lines = surface_eta(shape, SOLVE.loft_tolerance)
    for step in steps:
        assert step - JUMP_ETA in set(eta) and step in set(eta)
        assert step - JUMP_ETA in set(lines) and step in set(lines)
        assert not np.any((eta > step - 2.0 * JUMP_ETA) & (eta < step - JUMP_ETA))
    # Each band is above the limit; every other interval is within it (the rule ends on both
    # sides of a band).
    limit_m = SOLVE.loft_tolerance * shape.mean_chord_m
    for found, points in ((eta, loop_points(shape, 40)),
                          (lines, lambda e: shape.mean_surface(e, X)[0])):
        gap, middle = _middle_distance(points, found)
        band = np.zeros(middle.size, dtype=bool)
        for step in steps:
            band |= (middle > step - JUMP_ETA) & (middle < step)
        assert band.sum() == 2 and np.all(gap[band] > limit_m) and np.all(gap[~band] <= limit_m)


def test_a_step_of_the_airfoil_is_a_hard_point_of_a_spline_part_and_of_no_typed_part():
    # Ruling X7. Before it the hard points of this elevator were 0, 0.5 and 1 only, and the
    # strips from eta 0.1364 to 0.1970 and from 0.8030 to 0.8636 crossed the two steps.
    elevator, craft = _step_craft()
    made = hs.mesh(craft, SOLVE)
    shape, lat = made.shape_of(elevator), made.of(elevator)
    steps = tuple(run.eta_to for run in shape.airfoils[:-1])
    assert len(steps) == 2 and step_places(shape) == steps
    assert hard_points(elevator, (), (), shape=shape) == (0.0, steps[0], 0.5, steps[1], 1.0)
    for step in steps:
        assert step in set(lat.eta)  # a ring edge exactly at the step
        assert not np.any((lat.eta[:-1] < step) & (lat.eta[1:] > step))  # no strip crosses it
    # A typed shape has no step place: its runs mix (`step=False`), and a ruled shape gives
    # none also when its runs are steps (`RunsShape` of the tests, edit "step").
    for part in hs.reference_boat().lifting_parts():
        assert step_places(part.shape) == ()
        stepped = RunsShape(part.sections, part.shape.owner, part.declared_at, name=part.name,
                            edit="step")
        assert all(run.step for run in stepped.airfoils) and step_places(stepped) == ()


def test_the_strips_of_a_spline_part_take_one_table_in_a_step_run():
    elevator, craft = _step_craft()
    shape = elevator.shape
    plan = SOLVE.with_(tables=_step_tables(shape), engine="reference")
    made = hs.mesh(craft, plan)
    lay = layout(craft, made)
    tables = strip_tables(craft, lay, plan)[0]
    runs = shape.airfoils
    bounds = np.array([runs[0].eta_from, *(run.eta_to for run in runs)])
    run_of = np.searchsorted(bounds, lay.strip_eta, side="right") - 1
    # Each strip is in one run: the run at its first edge is the run just inside its last edge
    # (the steps are ring edges, ruling X7).
    edges = made.of(elevator).eta
    first = np.searchsorted(bounds, edges[:-1], side="right") - 1
    last = np.searchsorted(bounds, edges[1:], side="left") - 1
    np.testing.assert_array_equal(first, last)
    np.testing.assert_array_equal(first, run_of)
    assert isinstance(plan.tables, tuple)
    by_name = {table.name: index for index, table in enumerate(plan.tables)}
    expected = np.array([by_name[runs[k].airfoil_from.name] for k in run_of])
    np.testing.assert_array_equal(tables.strip_table[:, 0], expected)
    np.testing.assert_array_equal(tables.strip_table[:, 1], expected)
    assert np.all(tables.strip_mix == 0.0)
    # Each run has strips, and the strips on the two sides of each step take other tables.
    assert set(run_of.tolist()) == {0, 1, 2}
    for k in (0, 1):
        before = tables.strip_table[run_of == k, 0]
        after = tables.strip_table[run_of == k + 1, 0]
        assert before[-1] != after[0]
    assert runs[0].airfoil_from.name != runs[1].airfoil_from.name


def test_a_step_that_the_short_end_rule_leaves_out_is_refused():
    # Ruling X7: a step of the airfoil follows the rule of a break. The short end segment rule
    # leaves out a hard point at eta 0.01 of this wing (7.5 mm from a free tip), so a strip would
    # cross the step: refused.
    foil = hs.FoilFile(STRAIGHT, at_m=(0, 0, 0)).foil("w", "Wing")
    craft = hs.Craft("straight", [foil], body=BODY)
    shape = _stepped(foil.shape, 0.01)
    with pytest.raises(hs.InvalidDefinition, match=(
            r"the step of the airfoil at eta 0\.01 is too near a free tip: the short end segment "
            "rule leaves it out")):
        lattice(foil, SOLVE.part(craft, "w"), shape=shape)


class _Stepped(SplineShape):
    """A spline shape with a step of the airfoil at `step` (two step runs: the airfoil of the
    file, then a NACA 0012) and its surface moved by 1 mm along body z from `step` on: the point
    at the step is of the run after it, as `SplineShape` gives it."""

    step = 0.5

    @property
    def airfoils(self) -> tuple[AirfoilRun, ...]:
        first = super().airfoils[0].airfoil_from
        other = hs.Airfoil.naca4("0012", 41)
        return (AirfoilRun(0.0, self.step, first, first, step=True),
                AirfoilRun(self.step, 1.0, other, other, step=True))

    def surface(self, eta: ArrayLike, s: ArrayLike) -> tuple[NDArray[np.float64],
                                                             NDArray[np.float64]]:
        upper, lower = super().surface(eta, s)
        values = np.asarray(eta, dtype=np.float64)
        move = np.where(values >= self.step, 1e-3, 0.0)[:, None, None] * np.array([0, 0, 1])
        return upper + move, lower + move


def _stepped(exact, step):
    shape = _Stepped(exact.source, exact.owner, exact.declared_at)
    shape.step = step
    return shape


def test_a_station_just_before_a_step_is_the_side_of_its_band():
    # Finding M1: a station 1.5e-6 before a step (less than 2 JUMP_ETA) is the side of the band.
    # Before the fix round the band was left out and the rule refused: "the surface jumps at eta
    # 0.187155, which is not a break, a corner or a step of the airfoil".
    elevator, craft = _step_craft()
    made = hs.mesh(craft, SOLVE)
    shape = made.shape_of(elevator)
    step = shape.airfoils[0].eta_to
    near = step - 1.5e-6
    given = np.unique(np.concatenate(([0.0, 1.0, near], made.of(elevator).eta, shape.stations)))
    found = tolerance_eta(shape, given, loop_points(shape, 40), SOLVE.loft_tolerance,
                          surface="the loft")
    at = int(np.searchsorted(found, step))
    assert found[at] == step and found[at - 1] == near
    assert step - JUMP_ETA not in set(found)


@pytest.mark.parametrize("offset", [-5e-10, 5e-10])
def test_a_step_nearer_than_same_eta_to_a_break_keeps_the_break(offset):
    # Finding M3: the merge keeps an own station, a break, a corner and a tip in favour of a
    # step. A step 5e-10 before or after the break 0.5 of the MiniPOC elevator: the break stays
    # exactly, and a band holds the jump on the side of the step (before the fix round the step
    # 5e-10 before the break was kept in place of the break).
    exact = hs.FoilFile(AFT, at_m=(0, 0, 0)).foil(
        "elevator", ("AftElevatorPort", "AftElevatorStbd")).shape
    (item,) = exact.breaks
    assert item.eta == 0.5
    shape = _stepped(exact, 0.5 + offset)
    found = tolerance_eta(shape, np.array([0.0, 0.5, 1.0]), loop_points(shape, 40), 1e-3,
                          surface="the loft")
    assert 0.5 in set(found) and 0.5 + offset not in set(found)
    side = 0.5 - JUMP_ETA if offset < 0 else 0.5 + JUMP_ETA
    assert side in set(found)
    lines = surface_eta(shape, 1e-3)
    assert set(shape.stations) <= set(lines)


def test_a_step_nearer_than_same_eta_to_a_tip_keeps_the_tip():
    # Finding M3: before the fix round a step 5e-10 below 1.0 gave the internal refusal "the
    # stations must hold 0.0 and 1.0".
    exact = hs.FoilFile(STRAIGHT, at_m=(0, 0, 0)).foil("w", "Wing").shape
    shape = _stepped(exact, 1.0 - 5e-10)
    found = tolerance_eta(shape, np.array([0.0, 1.0]), loop_points(shape, 40), 1e-3,
                          surface="the loft")
    assert found[0] == 0.0 and found[-1] == 1.0 and found[-2] == 1.0 - JUMP_ETA


# The seed (finding I1)


def test_an_s_shaped_element_gets_the_seed_and_its_junction_surface_is_within_the_tolerance():
    # `s_bend.foil`: one element whose (y, z) line is an S with z = 0 at the two ends and at the
    # middle (14.4 mm from the straight blend at t = 0.211 and 0.789). The middle station is the
    # straight blend of the two ends, so a rule that checks only the middle of the element sees
    # nothing. Before the seed the junction surface was the two end lines, 0.0144 m (72 x the
    # limit) from the mean surface; with the seed it is within the limit (0.97 of it, measured
    # at 2001 places).
    foil = hs.FoilFile(DATA / "s_bend.foil", at_m=(0, 0, 0)).foil("s", "S")
    shape = foil.shape
    tolerance = SOLVE.loft_tolerance
    limit_m = tolerance * shape.mean_chord_m

    def points(eta):
        return shape.mean_surface(eta, X)[0]

    ends = np.array([0.0, 1.0])
    assert _middle_distance(points, ends)[0][0] < 1e-12
    assert _surface_gap(points, ends, count=31) > 50.0 * limit_m
    lines = surface_eta(shape, tolerance)
    assert set(np.linspace(0.0, 1.0, SEED_STEPS + 1)) <= set(lines) and lines.size > 9
    assert _surface_gap(points, lines, count=31) <= limit_m
    # The loft of a part with one strip starts from the tips and two lattice lines only: the
    # seed cuts it too, and it is within the limit at 31 places in each interval.
    made = hs.mesh(hs.Craft("s", [foil], body=BODY),
                   SOLVE.with_part("s", least_strips=1, max_ring_aspect=1000.0))
    lat = made.of(foil)
    assert lat.eta.size == 2
    eta = loft_eta(shape, lat, tolerance)
    assert eta.size > 4 and np.max(np.diff(eta)) <= 1.0 / SEED_STEPS
    assert _inside_distance(loop_points(shape, 40), eta, count=31) <= limit_m


def test_a_straight_element_gets_the_seed_and_no_added_station():
    # `straight_tapered.foil`: a linear leading edge and chord and one airfoil, so the straight
    # blend is the surface to round-off. The junction surface is the two ends and the seed,
    # k / 8 (written by hand); the loft is the tips and the lattice lines (the lattice is finer
    # than 1 / 8 of the element: no seed). No station is added, also at a tolerance of 1e-6.
    foil = hs.FoilFile(STRAIGHT, at_m=(0, 0, 0)).foil("w", "Wing")
    made = hs.mesh(hs.Craft("straight", [foil], body=BODY), SOLVE)
    shape, lat = made.shape_of(foil), made.of(foil)
    assert np.max(np.diff(lat.eta)) < 1.0 / 8.0
    for tolerance in (1e-3, 1e-6):
        np.testing.assert_array_equal(
            surface_eta(shape, tolerance),
            [0.0, 0.125, 0.25, 0.375, 0.5, 0.625, 0.75, 0.875, 1.0])
        np.testing.assert_array_equal(loft_eta(shape, lat, tolerance),
                                      np.concatenate(([0.0], lat.eta, [1.0])))


# The junctions


def test_the_junction_surface_of_a_spline_part_is_within_the_tolerance_of_its_mean_surface(
        minipoc):
    craft, made = minipoc
    tolerance = SOLVE.loft_tolerance
    for part in craft.lifting_parts():
        shape = made.shape_of(part)
        lines = surface_eta(shape, tolerance)
        assert set(shape.stations) <= set(lines)
        limit_m = tolerance * shape.mean_chord_m
        def points(eta, shape=shape):
            return shape.mean_surface(eta, X)[0]
        gap, _ = _middle_distance(points, lines)
        assert np.max(gap) <= limit_m
        # The true mean surface at 7 places inside each interval to the triangles between its
        # two lines.
        assert _surface_gap(points, lines) <= limit_m
    elevator = made.shape_of(craft.part("elevator_port", hs.Foil))
    assert elevator.stations.size == 3 and surface_eta(elevator, tolerance).size > 3
    # A typed shape: its own stations, as today.
    for part in hs.reference_boat().lifting_parts():
        assert surface_eta(part.shape, tolerance) is part.shape.stations


def test_the_places_of_the_minipoc_junctions_on_the_spline_parts(minipoc):
    craft, made = minipoc
    ends = {item.part: item for item in declared_junctions(
        craft.lifting_parts(), shapes={p.name: made.shape_of(p) for p in craft.lifting_parts()},
        tolerance=SOLVE.loft_tolerance).ends}
    # The rudder stands on the joint of the two elevator elements: the break, exactly.
    for side in ("port", "stbd"):
        (item,) = made.shape_of(craft.part(f"elevator_{side}", hs.Foil)).breaks
        assert ends[f"rudder_{side}"].eta == item.eta == 0.5
    # A strut foot is near no corner, break or own station of the front foil: the place is the
    # nearest station line (the search), equal to the nearest of 20001 places to 1 / 20000.
    wing = made.shape_of(craft.part("front_foil", hs.Foil))
    grid = np.linspace(0.0, 1.0, 20001)
    lines = wing.mean_surface(grid, X)[0]
    for name in ("front_strut_port", "front_strut_stbd"):
        strut = made.shape_of(craft.part(name, hs.Strut))
        foot = strut.mean_surface([1.0], X)[0][0]
        far = np.array([np.min(point_segment_distances(foot, line[:-1], line[1:]))
                        for line in lines])
        place = ends[name].eta
        assert abs(place - grid[int(np.argmin(far))]) <= 1.0 / 20000.0
        # The search asks arrays of places only: the samples, then 7 calls of 65 places.
        sizes: list[int] = []
        ask = wing.mean_surface
        wing.mean_surface = (lambda eta, x, ask=ask, sizes=sizes:  # pyright: ignore
                             (sizes.append(np.size(eta)), ask(eta, x))[1])
        try:
            assert _nearest_eta(foot, wing, X) == place
        finally:
            del wing.mean_surface
        assert sizes[1:] == [65] * 7 and sizes[0] > 200
        assert min(abs(place - value) for value in wing.stations) > 0.05
    assert [round(ends[n].eta, 6) for n in ("front_strut_port", "front_strut_stbd")] == [
        0.265569, 0.734215]  # measured (Task 4 report)
    # Finding M6: the file MiniPOC has 4 junction records (the review wrote 6; the craft
    # declares 4 ends: the two strut feet and the two rudder feet), each welded on the node line
    # at its place.
    assert [(j.part, j.end, j.other) for j in made.junctions] == [
        ("front_strut_port", 1, "front_foil"), ("front_strut_stbd", 1, "front_foil"),
        ("rudder_stbd", 1, "elevator_stbd"), ("rudder_port", 1, "elevator_port")]
    for j in made.junctions:
        assert made.of(craft.part(j.other)).eta[j.line] == ends[j.part].eta



# A declared tolerance at the joints of a part (rule 2 of the POC craft design, 6.2)

POC_AFT = ROOT / "vessels" / "poc" / "assets" / "aft_260706.foil"


def test_the_lattice_has_one_node_line_at_a_permitted_joint():
    # `kinked.foil` turns by 8.84 degrees at its joint. With a declared angle the break is an own
    # station: the lattice has one node line there, and the loft holds the bend.
    wing = hs.FoilFile(DATA / "kinked.foil", at_m=(0.3, -0.1, 0.25)).foil(
        "wing", ("Inner", "Outer"), joint_angle_deg=9.0)
    made = hs.mesh_unchecked(hs.Craft("kinked", [wing], body=BODY), SOLVE)
    lat = made.of(wing)
    (item,) = wing.shape.breaks
    assert np.count_nonzero(np.abs(lat.eta - item.eta) <= SAME_ETA) == 1
    assert item.eta in lat.eta.tolist()
    assert np.isfinite(lat.nodes).all()
    # The corner is bent for the loft (`_holds_bends`): the loft has made a station there, else
    # `mesh_unchecked` refuses it.
    assert loft_eta(wing.shape, lat, SOLVE.loft_tolerance).tolist().count(item.eta) == 1
    (corner,) = wing.shape.corners
    assert corner.eta == item.eta
    (gate,) = [result for result in made.report.results if result.name == "normals"]
    assert gate.passed and "1 across a bend" in gate.message
    (note,) = wing.shape.build_notes
    assert made.build_notes == (f"wing: {note}",)


def test_the_real_elevator_meshes_with_its_declared_tolerances():
    # The POC aft file (Gomboc 4be11b2): the root of the elevator is at y -6.28e-6 m, so the two
    # halves are 1.26e-5 m apart and meet at 0.0304 degrees (design 4.1, item 3).
    file = hs.FoilFile(POC_AFT, at_m=(0, 0, 0))
    names = ("AftElevatorPort", "AftElevatorStbd")  # the reflection, then the element
    assert file.elements == ("AftStrut", "AftElevatorStbd", "AftElevatorPort")
    elevator = file.foil("elevator", names, joint_gap_m=2e-5, joint_angle_deg=0.05)
    made = hs.mesh_unchecked(hs.Craft("poc_aft", [elevator], body=BODY), SOLVE)
    assert np.isfinite(made.of(elevator).nodes).all()
    shape = elevator.shape
    assert isinstance(shape, SplineShape)
    (measure,) = shape.joint_measures
    assert measure.edge_gap_m == pytest.approx(1.26e-5, rel=0.02)
    assert measure.angle_deg == pytest.approx(0.0304, rel=0.02)
    assert measure.chord_gap_m <= 1e-9
    (note,) = made.build_notes
    assert note.startswith("elevator: the joint of the elements 'AftElevatorPort' and "
                           "'AftElevatorStbd'")
    assert f"build: {note}" in made.report.table().splitlines()
    assert made.report.document()["build_notes"] == [note]
    described = hs.describe(hs.Craft("poc_aft", [elevator], body=BODY), SOLVE)
    (row,) = described.document()["part_mesh"]
    assert row["build_notes"] == [note.removeprefix("elevator: ")]
    assert f"build note: {note}" in described.text().splitlines()
    with pytest.raises(hs.InvalidDefinition, match=r"'AftElevatorPort' and 'AftElevatorStbd' do "
                       r"not meet: the nearest ends of their leading edges are 1\.25673e-05 m "
                       r"apart, more than 1e-09 m"):
        _ = file.foil("elevator", names).shape.length_m


def test_a_mesh_with_no_build_note_has_no_note_line_and_no_key():
    made = hs.mesh_unchecked(hs.Craft("straight", [hs.FoilFile(STRAIGHT, at_m=(0.3, -0.1, 0.25))
                                                   .foil("wing", "Wing")], body=BODY), SOLVE)
    assert made.build_notes == ()
    assert "build_notes" not in made.report.document()
    assert not any(line.startswith("build: ") for line in made.report.table().splitlines())


# The node line of the lattice at a joint of a part with a declared tolerance (POC craft design
# 6.2, Denis 2026-12-21): the joint `j` of `n` elements takes the element before it when `2 j > n`.

POC_FRONT = ROOT / "vessels" / "poc" / "assets" / "260723_elliptic_front_C.foil"
POC_WING = ("WingOBPort", "WingIBPort", "WingIBStbd", "WingOBStbd")


def _poc_wing():
    """The front file and the wing of `vessels/poc/poc.py` (its place, incidence, flaps and
    `joint_gap_m`), with no strut: no snap moves a node line."""
    file = hs.FoilFile(POC_FRONT, at_m=(6.285, 5.5676387 / 2, 0.075))
    flaps = (hs.Flap("flap_port", limits_deg=(-9, 15), elements=("WingOBPort", "WingIBPort")),
             hs.Flap("flap_stbd", limits_deg=(-9, 15), elements=("WingIBStbd", "WingOBStbd")))
    wing = file.foil("front_foil", POC_WING, incidence_deg=2, flaps=flaps, joint_gap_m=1e-3)
    return file, wing


@pytest.fixture(scope="module")
def poc_wing():
    file, wing = _poc_wing()
    made = hs.mesh_unchecked(hs.Craft("poc_front", [wing], body=BODY), SOLVE)
    return file, wing, made.of(wing)


def _joint_rows(shape, lat):
    """The span node index of the node line at each break of `shape`, in the order of the span."""
    rows = []
    for item in shape.breaks:
        (row,) = np.flatnonzero(lat.eta == item.eta)
        rows.append(int(row))
    return rows


def _mirror_distance_m(lat, row, plane_row):
    """The largest distance from the node line `row` to the mirror of the node line at the span
    index of the mirror of `row`, about the plane `y` of the node line `plane_row`."""
    other = lat.nodes[lat.eta.size - 1 - row].copy()
    other[:, 1] = 2.0 * float(np.mean(lat.nodes[plane_row, :, 1])) - other[:, 1]
    return float(np.max(np.linalg.norm(lat.nodes[row] - other, axis=-1)))


def test_the_node_line_past_the_middle_joint_takes_the_element_before(poc_wing):
    file, wing, lat = poc_wing
    first, middle, last = _joint_rows(wing.shape, lat)
    # Joint 3 (2 j = 6 > 4): the value of the element WingIBStbd at its end at the joint, exactly
    # as a lone part of that element gives it (the element runs with the span: its end is at
    # eta 1 of the lone part).
    lone = file.foil("lone", ("WingIBStbd",), incidence_deg=2)
    assert np.array_equal(lat.nodes[last], lone.shape.mean_surface([1.0], lat.x_over_c)[0][0])
    # Joints 1 and 2 (2 j <= 4): the element after, as the shape gives it.
    shape_nodes = wing.shape.mean_surface(lat.eta, lat.x_over_c)[0]
    for row in (first, middle):
        assert np.array_equal(lat.nodes[row], shape_nodes[row])
    assert not np.array_equal(lat.nodes[last], shape_nodes[last])


def test_the_node_lines_at_the_two_outer_joints_of_the_poc_wing_are_a_mirror(poc_wing):
    _, wing, lat = poc_wing
    first, middle, last = _joint_rows(wing.shape, lat)
    chord = np.linalg.norm(lat.nodes[:, -1] - lat.nodes[:, 0], axis=-1)
    # Both lines have the chord of an inboard element: 1.8e-15 m apart (measured). The shape at
    # joint 3 has the chord of the outboard element, 0.52 mm shorter.
    assert abs(chord[first] - chord[last]) <= 1e-12
    shape_nodes = wing.shape.mean_surface([wing.shape.breaks[2].eta], lat.x_over_c)[0][0]
    shape_chord = float(np.linalg.norm(shape_nodes[-1] - shape_nodes[0]))
    assert abs(chord[first] - shape_chord) == pytest.approx(5.199e-4, rel=1e-3)
    # The two lines are a mirror about the middle joint within the mirror error of the file at
    # each other node line (5.60e-5 m, measured; 3.91e-4 m at the two joints before this rule).
    others = max(_mirror_distance_m(lat, row, middle) for row in range(lat.eta.size)
                 if row not in (first, last))
    assert others <= 6e-5
    assert _mirror_distance_m(lat, first, middle) <= others
    # The normals of the strips beside the two joints read the half-chord points of the same
    # rule: they are a mirror as the other strips (1.0e-6, measured; 2.8e-4 before this rule).
    flipped = lat.normals[::-1].copy()
    flipped[..., 1] *= -1.0
    gap = np.max(np.linalg.norm(lat.normals - flipped, axis=-1), axis=1)
    assert gap.max() <= 1e-5


def test_the_middle_joint_of_the_real_elevator_keeps_the_element_after():
    # 2 elements, joint 1 (2 j = n): the middle joint has no side of the middle.
    elevator = hs.FoilFile(POC_AFT, at_m=(0, 0, 0)).foil(
        "elevator", ("AftElevatorPort", "AftElevatorStbd"), joint_gap_m=2e-5,
        joint_angle_deg=0.05)
    lat = hs.mesh_unchecked(hs.Craft("poc_aft", [elevator], body=BODY), SOLVE).of(elevator)
    (row,) = _joint_rows(elevator.shape, lat)
    assert np.array_equal(lat.nodes[row],
                          elevator.shape.mean_surface(lat.eta, lat.x_over_c)[0][row])


def test_a_part_with_no_declared_tolerance_keeps_the_element_after_at_each_joint(minipoc):
    craft, made = minipoc
    wing = craft.part("front_foil")
    assert len(wing.shape.elements) == 4
    lat = lattice(wing, SOLVE.part(craft, "front_foil"), shape=made.shape_of(wing))
    shape_nodes = wing.shape.mean_surface(lat.eta, lat.x_over_c)[0]
    for row in _joint_rows(wing.shape, lat):
        assert np.array_equal(lat.nodes[row], shape_nodes[row])


def test_the_node_surface_of_a_typed_shape_is_its_mean_surface():
    part = hs.Foil("typed", sections=(hs.Section((0.0, -0.4, 0.45), 0.20, hs.Airfoil.naca4(
        "2412", 41), twist_rad=0.02), hs.Section((0.05, 0.3, 0.40), 0.12, hs.Airfoil.naca4(
            "2412", 41))))
    eta, x = np.linspace(0.0, 1.0, 9), np.linspace(0.0, 1.0, 5)
    nodes, upper = part.shape.node_surface(eta, x)
    expected_nodes, expected_upper = part.shape.mean_surface(eta, x)
    assert np.array_equal(nodes, expected_nodes) and np.array_equal(upper, expected_upper)


def test_a_bent_joint_past_the_middle_meshes_with_the_element_before(tmp_path):
    # `kinked.foil` has 2 elements. Its element Inner with its reflection (DuplicatedAndReflected,
    # made in the test) gives a part of 3 elements: a joint of 5.72 degrees at the root (joint 1,
    # 2 j = 2 <= 3) and the kink of 8.84 degrees (joint 2, 2 j = 4 > 3).
    document = json.loads((DATA / "kinked.foil").read_text())
    (inner,) = [item for item in document["Elements"] if item["Name"] == "Inner"]
    inner["DuplicatedAndReflected"] = True
    inner["DuplicatedAndReflectedName"] = "InnerMirror"
    path = tmp_path / "kinked_three.foil"
    path.write_text(json.dumps(document))
    file = hs.FoilFile(path, at_m=(0.3, -0.1, 0.25))
    wing = file.foil("wing", ("InnerMirror", "Inner", "Outer"), joint_angle_deg=9.0)
    made = hs.mesh_unchecked(hs.Craft("kinked", [wing], body=BODY), SOLVE)
    lat = made.of(wing)
    first, second = _joint_rows(wing.shape, lat)
    shape = wing.shape
    assert isinstance(shape, SplineShape)
    assert [round(m.angle_deg, 2) for m in shape.joint_measures] == [5.72, 8.84]
    # The loft holds the two bends, and the gate normals passes.
    stations = loft_eta(wing.shape, lat, SOLVE.loft_tolerance).tolist()
    assert all(stations.count(item.eta) == 1 for item in wing.shape.breaks)
    (gate,) = [result for result in made.report.results if result.name == "normals"]
    assert gate.passed and "2 across a bend" in gate.message
    # Joint 2: the element Inner at its end (Inner runs with the span: eta 1 of a lone part).
    lone = file.foil("lone", ("Inner",))
    assert np.array_equal(lat.nodes[second], lone.shape.mean_surface([1.0], lat.x_over_c)[0][0])
    shape_nodes = wing.shape.mean_surface(lat.eta, lat.x_over_c)[0]
    assert np.array_equal(lat.nodes[first], shape_nodes[first])
    assert not np.array_equal(lat.nodes[second], shape_nodes[second])


def test_the_place_at_a_joint_past_the_middle_measures_the_node_line(poc_wing, monkeypatch):
    # An end whose line is the node line of the lattice at joint 3 is on that candidate (0 m),
    # with a limit of 1e-9 m: the candidate line of the break is the node line, not the shape
    # (4.0e-6 m from it by the distance of the place, 0.39 mm at the trailing edge; measured).
    # The search of the nearest line must not be reached.
    _, wing, _ = poc_wing
    shape = wing.shape
    x = np.linspace(0.0, 1.0, 17)
    eta_lines = surface_eta(shape, SOLVE.loft_tolerance)
    lines = shape.mean_surface(eta_lines, x)[0]
    item = shape.breaks[2]
    points = shape.node_surface([item.eta], x)[0][0]

    def no_search(*_args: object) -> float:
        raise AssertionError("the place came from the search, not from a candidate")

    monkeypatch.setattr(junctions_module, "_nearest_eta", no_search)
    place = junctions_module._place  # pyright: ignore[reportPrivateUsage]
    assert place(points, 1e-9, shape, eta_lines, lines, x) == item.eta


@pytest.mark.parametrize(("joint", "shift"), [(3, 3e-10), (1, -3e-10)])
def test_a_hard_point_within_same_eta_of_a_joint_gets_the_node_line_of_the_joint(joint, shift):
    # A flap end by `eta=` 3e-10 beside a joint of the real POC wing: the merge of the hard
    # points keeps the flap end in place of the break (`SAME_ETA`), so the node line is at the
    # flap end. It is a row AT the joint: joint 3 (2 j = 6 > 4) takes the element WingIBStbd at
    # its end, joint 1 (2 j = 2 <= 4) the element after, at the joint exactly. Before the final
    # review, the row read `mean_surface` at the flap end: joint 3 + 3e-10 got the element after
    # and joint 1 - 3e-10 the element before (0.129 mm at the leading edge and 0.391 mm at the
    # trailing edge from the node line of the joint, measured).
    file = hs.FoilFile(POC_FRONT, at_m=(6.285, 5.5676387 / 2, 0.075))
    plain = file.foil("front_foil", POC_WING, incidence_deg=2, joint_gap_m=1e-3)
    exact = plain.shape.breaks[joint - 1].eta
    end = exact + shift
    place = (end, 1.0) if joint == 3 else (0.0, end)
    flap = hs.Flap("flap", 0.75, limits_deg=(-9, 15), eta=place)
    wing = file.foil("front_foil", POC_WING, incidence_deg=2, flaps=(flap,), joint_gap_m=1e-3)
    lat = hs.mesh_unchecked(hs.Craft("poc_front", [wing], body=BODY), SOLVE).of(wing)
    row = int(np.argmin(np.abs(lat.eta - exact)))
    # The node line is at the flap end, not at the break.
    assert 1e-10 < abs(float(lat.eta[row]) - exact) <= SAME_ETA
    if joint == 3:
        lone = file.foil("lone", ("WingIBStbd",), incidence_deg=2)
        expected = lone.shape.mean_surface([1.0], lat.x_over_c)[0][0]
    else:
        expected = wing.shape.mean_surface([exact], lat.x_over_c)[0][0]
    assert np.array_equal(lat.nodes[row], expected)


def test_the_node_line_past_the_middle_takes_a_reversed_element_before_at_its_t0_end(tmp_path):
    # The part of 3 elements of `test_a_bent_joint_past_the_middle_meshes_with_the_element_before`,
    # with the span parameter of Inner reversed in the file (`reversed_element`, no flag): Inner
    # (the element before joint 2, 2 j = 4 > 3) now runs against the span, so its end at the
    # joint is its `t0` end. The node line there is the node line of the part made from the file
    # as it is (the same shape, the ends of Inner exchanged), not the element after.
    document = json.loads((DATA / "kinked.foil").read_text())
    shapes = []
    for reverse in (False, True):
        data = reversed_element(document, "Inner") if reverse else json.loads(json.dumps(document))
        (inner,) = [item for item in data["Elements"] if item["Name"] == "Inner"]
        inner["DuplicatedAndReflected"] = True
        inner["DuplicatedAndReflectedName"] = "InnerMirror"
        path = tmp_path / f"kinked_three_{reverse}.foil"
        path.write_text(json.dumps(data))
        file = hs.FoilFile(path, at_m=(0.3, -0.1, 0.25))
        shape = file.foil("wing", ("InnerMirror", "Inner", "Outer"), joint_angle_deg=9.0).shape
        assert isinstance(shape, SplineShape)
        shapes.append(shape)
    plain, flipped = shapes
    # Inner runs with the span in the file as it is and against it in the copy.
    assert not plain._pieces[1].reversed  # pyright: ignore[reportPrivateUsage]
    assert flipped._pieces[1].reversed  # pyright: ignore[reportPrivateUsage]
    joint = flipped.breaks[1].eta
    assert joint == pytest.approx(plain.breaks[1].eta, abs=1e-12)
    nodes, upper = flipped.node_surface([joint], X)
    expected_nodes, expected_upper = plain.node_surface([plain.breaks[1].eta], X)
    np.testing.assert_allclose(nodes, expected_nodes, rtol=0.0, atol=1e-12)
    np.testing.assert_allclose(upper, expected_upper, rtol=0.0, atol=1e-12)
    # The kink of 8.84 degrees: the upper vector of the element after differs (the leading and
    # the trailing edges of the two elements meet).
    after = flipped.mean_surface([joint], X)[1]
    assert float(np.linalg.norm(upper[0] - after[0])) > 0.1


class _SteppedAtJoint(SplineShape):
    """A spline shape with a step of the airfoil at its last break: the run after it is a NACA
    4412. No file of the repository has a step of the airfoil at a break."""

    @cached_property
    def _runs(self) -> tuple[AirfoilRun, ...]:
        first = self._segments[0].airfoil
        other = hs.Airfoil.naca4("4412", 41)
        step = self.breaks[-1].eta
        return (AirfoilRun(0.0, step, first, first, step=True),
                AirfoilRun(step, 1.0, other, other, step=True))


def test_the_node_line_past_the_middle_takes_the_airfoil_of_the_element_before(tmp_path):
    # The part of 3 elements of the test above, with a step of the airfoil at joint 2: the node
    # line has the camber of the run before the joint (the run of Inner), the shape the camber of
    # the run after it.
    document = json.loads((DATA / "kinked.foil").read_text())
    (inner,) = [item for item in document["Elements"] if item["Name"] == "Inner"]
    inner["DuplicatedAndReflected"] = True
    inner["DuplicatedAndReflectedName"] = "InnerMirror"
    path = tmp_path / "kinked_three.foil"
    path.write_text(json.dumps(document))
    file = hs.FoilFile(path, at_m=(0.3, -0.1, 0.25))
    plain = file.foil("wing", ("InnerMirror", "Inner", "Outer"), joint_angle_deg=9.0).shape
    assert isinstance(plain, SplineShape)
    shape = _SteppedAtJoint(plain.source, plain.owner, plain.declared_at)
    joint = shape.breaks[-1].eta
    assert [run.eta_from for run in shape.airfoils] == [0.0, joint]
    lone = file.foil("lone", ("Inner",)).shape.mean_surface([1.0], X)
    nodes, upper = shape.node_surface([joint], X)
    assert np.array_equal(nodes, lone[0]) and np.array_equal(upper, lone[1])
    assert not np.array_equal(shape.mean_surface([joint], X)[0], lone[0])
