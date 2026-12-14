"""The health line of a part that moves trailing edge first (design 19.29): the wake of the
lattice leaves the trailing edge, so a strip whose trailing edge goes ahead of its leading edge
is outside the model. The simulator makes the line for the two engines; these tests use the
reference engine (no GPU)."""

import math
from functools import cache

import numpy as np
import pytest

import hydrosandbox as hs
from hydrosandbox.health import Group, at_step, grouped, texts
from hydrosandbox.sim.validity import (
    FLOW_FROM_TRAILING_EDGE,
    FLOW_FROM_TRAILING_EDGE_KIND,
    HINGE_BORROWED_CELL_KIND,
    HINGE_FLAP_OUTSIDE_KIND,
    HINGE_LIFT_OUTSIDE_KIND,
    HINGE_REYNOLDS_OUTSIDE_KIND,
    ChordCheck,
    HingeCheck,
    captive_line,
)
from hydrosandbox.solver.hinge import HINGE_CAUSES, FlapMoments

FL = hs.flight
SPEED_MS = 6.0
YAW_RAD = 0.35


def _boat():
    vessel = hs.reference_boat()
    # "none": a check of stages 2 and 3 in unbounded water (free-surface design D1).
    plan = hs.Solve(dt_s=0.005, reference_speed_ms=6.0, speed_range_ms=(4.0, 10.0),
                    engine="reference", free_surface="none")
    return vessel, hs.mesh(vessel, plan), plan


@cache
def _sim() -> hs.Simulator:
    vessel, mesh, config = _boat()
    return hs.build(vessel, mesh, config)


def _leeway(degrees: float) -> dict:
    """The boat at `SPEED_MS` with a leeway of `degrees` (sway to port)."""
    angle = math.radians(degrees)
    return {FL.surge: SPEED_MS * math.cos(angle), FL.sway: -SPEED_MS * math.sin(angle)}


def _nu(degrees: float) -> np.ndarray:
    angle = math.radians(degrees)
    return np.array([SPEED_MS * math.cos(angle), -SPEED_MS * math.sin(angle), 0, 0, 0, 0.0])


def _flow_lines(result: hs.Result) -> list[Group]:
    """The groups of `FLOW_FROM_TRAILING_EDGE_KIND` of `result`."""
    return [group for group in grouped(result.health_lines)
            if group.line.kind == FLOW_FROM_TRAILING_EDGE_KIND]


def _flow_text(group: Group) -> str:
    """The words of `FLOW_FROM_TRAILING_EDGE` with the parts of the subject of `group`."""
    return FLOW_FROM_TRAILING_EDGE.format(parts=", ".join(group.line.subject))


def test_a_straight_run_has_no_part_that_moves_trailing_edge_first():
    check = ChordCheck(_sim().layout)
    assert check.parts(np.array([SPEED_MS, 0, 0, 0, 0, 0.0]), {}) == ()
    assert check.parts(np.zeros(6), {}) == ()


def test_a_reverse_run_names_each_lifting_part_in_layout_order():
    sim = _sim()
    check = ChordCheck(sim.layout)
    assert check.parts(np.array([-1.0, 0, 0, 0, 0, 0.0]), {}) == sim.layout.part_names


@pytest.mark.parametrize(("leeway_deg", "yaw_rad", "flagged"), [
    (89.0, 0.0, False),
    (85.0, -YAW_RAD, False),
    (69.0, YAW_RAD, False),   # 89.05 degrees from the chord of the parts on the yaw joint
    (71.0, YAW_RAD, True),    # 91.05 degrees
    (85.0, YAW_RAD, True),
])
def test_the_joint_angle_counts_with_its_sign(leeway_deg, yaw_rad, flagged):
    vessel, _, _ = _boat()
    check = ChordCheck(_sim().layout)
    parts = check.parts(_nu(leeway_deg), {vessel.thing("yaw", hs.Joint).angle: yaw_rad})
    assert bool(parts) is flagged
    if flagged:
        # Only parts on the yaw joint: the forward parts meet the flow at the leeway itself.
        assert "front_foil" not in parts and "front_strut" not in parts


def test_a_yaw_rate_with_no_speed_moves_the_starboard_side_trailing_edge_first():
    # A pure yaw rate, bow to starboard (r > 0 about +z, down): a point at y > 0 goes astern
    # (velocity -r y along x), a point at y < 0 goes ahead.
    lay = _sim().layout
    flags = ChordCheck(lay).strips(np.array([0, 0, 0, 0, 0, 1.0]), {})
    y = lay.te_nodes.mean(axis=1)[:, 1]
    assert np.any(y > 0.05) and np.any(y < -0.05)
    assert np.all(flags[y > 0.05]) and not np.any(flags[y < -0.05])
    other = ChordCheck(lay).strips(np.array([0, 0, 0, 0, 0, -1.0]), {})
    assert np.all(other[y < -0.05]) and not np.any(other[y > 0.05])


def test_each_strip_agrees_with_the_moved_arrays_of_the_layout():
    # The same test from `Layout.geometry` (the arrays that the engines move): the chord from
    # the leading corners of the first ring of the strip to its trailing-edge nodes, and the
    # velocity of the trailing-edge middle, with joint angles, rates and all body velocities.
    vessel, _, _ = _boat()
    lay = _sim().layout
    check = ChordCheck(lay)
    first = np.array([np.flatnonzero((lay.ring_strip == s) & (lay.ring_chord_index == 0))[0]
                      for s in range(len(lay.te_ring))])
    random = np.random.default_rng(7)
    seen = set()
    for _ in range(40):
        nu = random.normal(size=6) * np.array([3.0, 3.0, 1.0, 0.5, 0.5, 2.0])
        angles = {vessel.thing("yaw", hs.Joint).angle: float(random.uniform(-0.35, 0.35)),
                  vessel.thing("rake", hs.Joint).angle: float(random.uniform(-0.2, 0.2))}
        moved = lay.geometry(angles)
        trailing = moved.te_nodes.mean(axis=1)
        chord = trailing - moved.corners[first, :2].mean(axis=1)
        expected = np.einsum("si,si->s", nu[:3] + np.cross(nu[3:], trailing), chord) > 0.0
        np.testing.assert_array_equal(check.strips(nu, angles), expected)
        seen.update(expected.tolist())
    assert seen == {True, False}


def test_a_march_keeps_no_poses_after_it():
    # One frame tree for each set of joint angles of a march, kept for that march only.
    vessel, _, _ = _boat()
    check = ChordCheck(_sim().layout)
    nu = np.tile(np.array([SPEED_MS, 0, 0, 0, 0, 0.0]), (5, 1))
    angles = [{vessel.thing("yaw", hs.Joint).angle: 0.01 * n} for n in range(5)]
    assert check.steps(nu, angles) == ((),) * 5
    assert not any(isinstance(value, dict) for value in vars(check).values())


def test_a_captive_case_past_90_degrees_has_the_line_and_names_the_parts():
    vessel, _, _ = _boat()
    result = _sim().captive(hs.Captive(_leeway(85.0), {vessel.thing("yaw", hs.Joint).angle: YAW_RAD}))
    (group,) = _flow_lines(result)
    assert {"rudder", "elevator"} <= set(group.line.subject)
    assert "front_foil" not in group.line.subject
    assert _flow_text(group) in result.health


def test_a_captive_case_inside_90_degrees_has_no_line():
    vessel, _, _ = _boat()
    sim = _sim()
    assert _flow_lines(sim.captive(hs.Captive(_leeway(89.0)))) == []
    other = hs.Captive(_leeway(85.0), {vessel.thing("yaw", hs.Joint).angle: -YAW_RAD})
    assert _flow_lines(sim.captive(other)) == []


def test_a_march_gives_one_line_for_each_run_of_steps():
    # The yaw joint steps from -0.35 rad to +0.35 rad between step 4 and step 5 of 8 at a
    # leeway of 85 degrees: the first steps are inside 90 degrees, the last steps are past it.
    vessel, _, config = _boat()
    steps = 8
    yaw = hs.Step(-YAW_RAD, YAW_RAD, 4.5 * config.dt_s)
    case = hs.Prescribed(_leeway(85.0), {vessel.thing("yaw", hs.Joint).angle: yaw},
                         duration_s=(steps - 1) * config.dt_s)
    result = _sim().prescribed(case)
    assert result.time_s is not None and len(result.time_s) == steps
    (group,) = _flow_lines(result)
    assert (group.first, group.last, group.count) == (5, 7, 3)
    assert {"rudder", "elevator"} <= set(group.line.subject)
    assert f"steps 5 to 7: {_flow_text(group)}" in result.health


def test_a_march_gives_one_line_for_each_set_of_parts():
    def march(steps: list[tuple[str, ...]]) -> tuple[str, ...]:
        """The texts of the lines of each step (as `Simulator.prescribed` gives them)."""
        return texts(line for step, parts in enumerate(steps)
                     for line in at_step(captive_line(parts), step))

    assert march([(), (), ()]) == ()
    # One line for each set of parts (design 19.46, change 1), with the steps of that set.
    assert march([(), ("a",), ("a",), (), ("a", "b"), ("a", "b"), ("a",)]) == (
        "3 steps from 1 to 6: flow from the trailing edge of a: outside the lattice model",
        "steps 4 to 5: flow from the trailing edge of a, b: outside the lattice model",
    )
    assert captive_line(()) == ()
    (line,) = captive_line(("a", "b"))
    assert line.text == "flow from the trailing edge of a, b: outside the lattice model"
    assert (line.kind, line.subject, line.origin) == (
        FLOW_FROM_TRAILING_EDGE_KIND, ("a", "b"), "run")


def test_a_reading_outside_the_hinge_branch_gives_one_line_for_each_cause():
    """`HingeCheck`: the strips of a flap that read the hinge value at the end of a cell or an
    axis, or from a borrowed cell, in one line for each part, flap and cause."""
    lay = _sim().layout
    check = HingeCheck(lay)
    strips = np.flatnonzero(lay.strip_flap == 0)
    assert len(strips) >= 2
    count = len(lay.strip_part)
    causes = np.zeros((count, len(HINGE_CAUSES)), dtype=bool)
    causes[strips[:2], HINGE_CAUSES.index("lift")] = True
    causes[strips[0], HINGE_CAUSES.index("borrowed")] = True
    causes[strips[1], HINGE_CAUSES.index("reynolds")] = True
    records = check.captive_lines(
        FlapMoments(np.zeros(len(lay.flap_signals)), np.zeros(count), causes.any(axis=1), causes))
    lines = [line.text for line in records]
    text = {line.kind: line.text for line in records}
    part = lay.part_names[int(lay.strip_part[strips[0]])]
    flap = lay.flap_signals[0].part
    rows = np.flatnonzero(lay.strip_part == lay.strip_part[strips[0]])
    local = [int(np.flatnonzero(rows == s)[0]) for s in strips[:2]]
    # One line of each cause, read by its kind (the order is not a contract, question 24).
    assert len(lines) == 3
    assert {line.kind: line.subject for line in records} == {
        HINGE_LIFT_OUTSIDE_KIND: (part, flap, str(local[0]), str(local[1])),
        HINGE_BORROWED_CELL_KIND: (part, flap, str(local[0])),
        HINGE_REYNOLDS_OUTSIDE_KIND: (part, flap, str(local[1]))}
    assert all(line.origin == "run" and line.number is None for line in records)
    assert text[HINGE_LIFT_OUTSIDE_KIND] == (
        f"{part}, flap {flap}, strips {local[0]}, {local[1]}: the lift coefficient is outside "
        "the range of a cell of the hinge table; the hinge value is the end value of that cell")
    assert text[HINGE_BORROWED_CELL_KIND] == (
        f"{part}, flap {flap}, strip {local[0]}: the reading uses a cell of the hinge table with "
        "no hinge value of its own; the cell holds the value of the nearest cell that has one")
    assert text[HINGE_REYNOLDS_OUTSIDE_KIND] == (
        f"{part}, flap {flap}, strip {local[1]}: the Reynolds number is outside the Reynolds axis "
        "of the hinge table; the hinge value is the value at the end node")
    causes[:] = False
    causes[strips[0], HINGE_CAUSES.index("flap")] = True
    (line,) = check.captive_lines(
        FlapMoments(np.zeros(len(lay.flap_signals)), np.zeros(count), causes.any(axis=1), causes))
    assert line.kind == HINGE_FLAP_OUTSIDE_KIND
    assert line.text == (
        f"{part}, flap {flap}, strip {local[0]}: the flap angle is outside the flap axis of the "
        "hinge table; the hinge value is the value at the end node")
    nothing = np.zeros((count, len(HINGE_CAUSES)), dtype=bool)
    assert check.captive_lines(FlapMoments(
        np.zeros(len(lay.flap_signals)), np.zeros(count), nothing.any(axis=1), nothing)) == ()
