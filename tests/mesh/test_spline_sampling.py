"""The sampling of a shape that is not typed (stage 3, Task 4; design 6.2, 6.3).

The loft of a spline part has its stations at the lattice lines, the corners, the breaks, the
tips and the own stations of the shape, and places that the mesh adds until the straight blend
of two neighbour loops is within `loft_tolerance` of the shape at their middle. A jump of the
surface (a corner of two section planes, a step of the airfoil) is held by a band of two loops.
A typed part adds no station. The mean surface that a declared end is measured against follows
the same rule. The place of an end on a spline part is a corner, a break or an own station within
5 % of the end chord, else the nearest station line. The strips of a spline part take one table
in a step run of the airfoil.
"""

from __future__ import annotations

import dataclasses

import numpy as np
import pytest
from foil_files import BODY, DATA, minipoc_craft
from numpy.typing import ArrayLike, NDArray

import hydrosandbox as hs
from hydrosandbox.definition.section_table import section_id
from hydrosandbox.importers.foil_file import SplineShape
from hydrosandbox.mesh.gates import normals
from hydrosandbox.mesh.junctions import (
    _nearest_eta,  # pyright: ignore[reportPrivateUsage]
    declared_junctions,
    grid_triangles,
    point_segment_distances,
    point_triangle_distances,
    surface_eta,
)
from hydrosandbox.mesh.lattice import KINK_RAD, SAME_ETA, hard_points
from hydrosandbox.mesh.loft import JUMP_ETA, LOFT_MOST, loft, loop_points, tolerance_eta
from hydrosandbox.mesh.mesh import loft_eta
from hydrosandbox.solver.drag_tables import strip_tables
from hydrosandbox.solver.layout import layout

SOLVE = hs.Solve(dt_s=0.005, reference_speed_ms=6.0, speed_range_ms=(4.5, 8.0))
STEPS = DATA / "aft_250915.foil"
X = np.linspace(0.0, 1.0, 17)  # the points of a station line (`junctions._CHORD_POINTS`)
TABLES = hs.read_section_tables(DATA.parent / "tables" / "boat")

# The loft stations of each part of the file MiniPOC at the default tolerance (1e-3; measured,
# Task 4 report): the typed MiniPOC of today has 21, 10, 37 and 13.
LOFT_STATIONS = {"front_foil": 23, "front_strut_port": 10, "front_strut_stbd": 10,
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
    # The loft (1313 stations at 1e-6, measured).
    with pytest.raises(hs.InvalidDefinition) as caught:
        loft_eta(shape, made.of(elevator), 1e-6)
    text = str(caught.value)
    assert "elevator_stbd" in text and f"the loft needs more than {LOFT_MOST} stations" in text
    assert "loft_tolerance 1e-06" in text and "the largest distance" in text and "at eta" in text
    data = caught.value.data
    assert data["field"] == "loft_tolerance"
    assert isinstance(data["count"], int) and data["count"] > LOFT_MOST
    assert data["distance_m"] > 1e-6 * shape.mean_chord_m
    # The mesh: the junction surface of the elevator is refused first (it is made before the
    # loft).
    with pytest.raises(hs.InvalidDefinition, match=(
            "foil 'elevator_stbd': the mean surface that a junction end is measured against "
            f"needs more than {LOFT_MOST} stations")):
        hs.mesh_unchecked(craft, SOLVE.with_(loft_tolerance=1e-6))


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
    # Ruling X4: a spline shape has no corner with a real tangent jump. Its corners are of
    # round-off size (MiniPOC: 6.6e-16 to 2.7e-15 rad on the wing, 1.7e-15 rad at the elevator
    # root; the laterals equal to 1e-15). Such a corner is no bend for the loft
    # (`_holds_bends`), no bend for the normals gate and no kink of the lattice; the break is a
    # loft station and a lattice hard point.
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
    made = hs.mesh_unchecked(craft, SOLVE)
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


def test_the_strips_of_a_spline_part_take_one_table_in_a_step_run():
    elevator, craft = _step_craft()
    shape = elevator.shape
    plan = SOLVE.with_(tables=_step_tables(shape), engine="reference")
    lay = layout(craft, hs.mesh_unchecked(craft, plan))
    tables = strip_tables(craft, lay, plan)[0]
    runs = shape.airfoils
    bounds = np.array([runs[0].eta_from, *(run.eta_to for run in runs)])
    run_of = np.searchsorted(bounds, lay.strip_eta, side="right") - 1
    assert plan.tables is not None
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
    assert made.junctions and all(j.other in ("front_foil", "elevator_port", "elevator_stbd")
                                  for j in made.junctions)

