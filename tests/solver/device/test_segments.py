# tests/solver/device/test_segments.py
"""The wake sum by segment (lever K1 of design 2026-12-07-step-time): the segment table of
`segments.wake_segments` and the launch `velocity.launch_wake_induced` against the sum by ring
(`velocity.launch_induced`).

A wake line that two rings share is one segment with the circulation `gamma[a] - gamma[b]`, but
only when its two sides are one line in the values of the sum (same corners, radius and part;
the form `pair` of `wake_lines`, ruling K1-R1). After a step with no shed (a stop, a reverse) a
row is not on the line of the next row, and the sum takes the two sides.
`test_the_two_sides_of_a_merged_pair_have_one_radius` checks, on a forward march and on a
captive straight wake, that the radius rule of the core gives the two sides of a line one radius
(ruling P4); the flag makes this hold by construction in the sum."""

from __future__ import annotations

import dataclasses
from dataclasses import dataclass
from typing import Any

import numpy as np
import pytest
import warp as wp

import hydrosandbox as hs
from hydrosandbox.solver.device._free_kernels import node_points
from hydrosandbox.solver.device.arrays import device_layout, floats, vec3s
from hydrosandbox.solver.device.compare import KERNEL_BAND, band_error
from hydrosandbox.solver.device.free import launch_active_list
from hydrosandbox.solver.device.segments import segment_table, wake_segments
from hydrosandbox.solver.device.velocity import (
    launch_induced,
    launch_wake_induced,
    partial_sums,
)
from hydrosandbox.solver.device.wake import WakeBuffer, launch_straight_wake, wake_buffer

from .cases import craft
from .runs import Run, engine_of, march_arrays, run_of, settings_of
from .test_wake import STOP_REVERSE_MOTION

TWO_PARTS_LINE = np.array([[0, 1], [1, 2], [3, 4], [5, 6], [7, 8], [9, 10]])
"""Two parts of three strips: strips 0 and 1 (part 0) share line 1; no other line is shared."""
TWO_PARTS_PART = np.array([0, 0, 0, 1, 1, 1])

SUM_BAND = 1e-5
"""The largest difference of the sum by segment and the sum by ring, relative to the largest
velocity (fp32 rounding of `(gamma_a - gamma_b) v` against `gamma_a v - gamma_b v`)."""

MERGE_SIDE = {1: 3, 2: 0}
"""The side of ring b of a merged segment, by the side of ring a."""


def sides_of(table: dict[str, np.ndarray]) -> list[tuple[int, int]]:
    """Each (ring, side) of the table: side a of ring a, and side b of ring b for a merge."""
    found = [(int(a), int(s)) for a, s in zip(table["ring_a"], table["side_a"], strict=True)]
    found += [(int(b), MERGE_SIDE[int(s)])
              for b, s in zip(table["ring_b"], table["side_a"], strict=True) if b >= 0]
    return found


def test_each_ring_side_is_in_exactly_one_segment():
    rows, strips = 4, len(TWO_PARTS_PART)
    table = segment_table(TWO_PARTS_LINE, TWO_PARTS_PART, rows)
    found = sides_of(table)
    assert sorted(found) == [(ring, side) for ring in range(rows * strips) for side in range(4)]
    # One merged trailing line in each row, and each row after the first shares its segment 0.
    assert len(table["ring_a"]) == 4 * rows * strips - rows - (rows - 1) * strips
    assert np.all(np.diff(table["row"]) >= 0)
    assert np.array_equal(table["row"], table["ring_a"] // strips)
    counts = np.bincount(table["row"], minlength=rows)
    assert np.array_equal(table["row_end"], np.cumsum(counts))


def test_a_line_of_two_parts_stays_two_segments():
    table = segment_table(np.array([[0, 1], [1, 2]]), np.array([0, 1]), 1)
    assert len(table["ring_a"]) == 8
    assert np.all(table["ring_b"] == -1)
    assert sorted(sides_of(table)) == [(r, k) for r in range(2) for k in range(4)]


@pytest.mark.parametrize(("lines", "single"), [
    # Line 1 is side 1 of strip 0 and side 0 of strips 1 and 2; line 5 is one pair (3, 4).
    ([[0, 1], [1, 2], [1, 3], [4, 5], [5, 6]], (3, 4)),
    # Line 1 is side 1 of strips 0 and 1 and side 0 of strip 2; line 5 is one pair (3, 4).
    ([[0, 1], [2, 1], [1, 3], [4, 5], [5, 6]], (3, 4)),
], ids=["two sides 0", "two sides 1"])
def test_a_line_of_three_strip_sides_of_one_part_is_not_merged(lines, single):
    """Final review of the step time branch, Minor 3: such a line is not refused and not
    merged (its sides stay segments of their own rings); a line of one pair still merges."""
    rows, parts = 3, np.zeros(5, dtype=np.int64)
    table = segment_table(np.array(lines), parts, rows)
    found = sides_of(table)
    assert sorted(found) == [(ring, side) for ring in range(rows * 5) for side in range(4)]
    trailing = [(int(a) % 5, int(b) % 5) for a, side, b in
                zip(table["ring_a"], table["side_a"], table["ring_b"], strict=True)
                if side == 1 and b >= 0]
    assert trailing == [single] * rows


def merged_ends(corners: np.ndarray, table: dict[str, np.ndarray]) -> tuple[np.ndarray, ...]:
    """The two ends of side a of ring a and of side b of ring b of each merged segment."""
    merged = table["ring_b"] >= 0
    a, side, b = table["ring_a"][merged], table["side_a"][merged], table["ring_b"][merged]
    other = np.array([MERGE_SIDE[int(s)] for s in side], dtype=np.int64)
    return (corners[a, side], corners[a, (side + 1) % 4], corners[b, other],
            corners[b, (other + 1) % 4])


def test_a_merged_segment_is_one_line_in_opposite_directions(gpu):
    _, _, lay, settings = craft("boat")
    dl = device_layout(lay, gpu)
    wake = wake_buffer(dl, 1, gpu)
    nu = np.array([6.0, 0.4, 0.3, 0.0, 0.0, 0.0], dtype=np.float32)
    launch_straight_wake(dl, vec3s(lay.te_nodes, gpu), wp.array(nu, dtype=wp.float32,
                                                                 device=gpu),
                         3.0, settings.wake_core, wake, gpu)
    table = segment_table(lay.strip_line, lay.strip_part, 1)
    start_a, end_a, start_b, end_b = merged_ends(wake.corners.numpy(), table)
    assert len(start_a) == len(lay.strip_part) - len(lay.part_names)
    assert np.array_equal(start_a, end_b)
    assert np.array_equal(end_a, start_b)


@dataclass(frozen=True, eq=False)
class MarchWake:
    """The arrays of the last step of the march "minipoc free" (copies, made in the fixture),
    and the points of three kinds with their parts, radii and the list of the active nodes."""

    wake: WakeBuffer
    free_core: Any
    segments: Any
    points: dict[str, tuple[Any, Any, Any, Any, Any]]
    captive: WakeBuffer
    captive_segments: Any


def clone_buffer(wake: WakeBuffer) -> WakeBuffer:
    return WakeBuffer(wp.clone(wake.corners), wp.clone(wake.gamma), wp.clone(wake.core),
                      wp.clone(wake.part), wp.clone(wake.live), wp.clone(wake.flags),
                      wake.capacity, wake.strips)


@dataclass(frozen=True, eq=False)
class ActiveList:
    """The active flags of the free nodes and their list (`free.launch_active_list`)."""

    active: Any
    index: Any
    count: Any

    def listed(self) -> np.ndarray:
        """True at the nodes of the list."""
        found = np.zeros(self.active.shape[0], dtype=bool)
        found[self.index.numpy()[: int(self.count.numpy()[0])]] = True
        return found


Points = dict[str, tuple[Any, Any, Any, Any, Any]]


def work_points(engine: Any, gpu) -> tuple[WakeBuffer, Points]:
    """Copies of the work arrays of the last step of `engine` (a craft with the free wake): the
    wake buffer, and the points of three kinds with their parts, radii, the wake radii of the
    sum and the list of the active nodes (`ActiveList`): the collocation points, the segment
    middles, and the free nodes at the corners of the last step (`node_points` again on the moved
    corners, with the limit of the step, then `launch_active_list`)."""
    dl, free, geometry, tables = engine._dl, engine._free, engine._geometry, engine._loads.tables
    assert free is not None
    wake = clone_buffer(engine._wake)
    nodes = free.nodes
    node_place = wp.zeros(nodes, dtype=wp.vec3, device=gpu)
    weight = wp.zeros(nodes, dtype=wp.float32, device=gpu)
    active = wp.zeros(nodes, dtype=wp.int32, device=gpu)
    wp.launch(node_points, dim=nodes, device=gpu,
              inputs=[wake.corners, wake.live, free.lead, free.line_strip, free.line_side,
                      free.limit],
              outputs=[node_place, weight, active])
    index, count = wp.zeros_like(active), wp.zeros(1, dtype=wp.int32, device=gpu)
    launch_active_list(active, wp.zeros_like(free.active_start), index, count, gpu)
    points = {
        "collocation": (wp.clone(geometry.collocation), wp.clone(dl.ring_part),
                        wp.clone(engine._scratch.point_core), wake.core, None),
        "middle": (wp.clone(geometry.seg_middle), wp.clone(tables.point_part),
                   wp.clone(tables.no_point_core), wake.core, None),
        "node": (node_place, wp.clone(free.point_part), wp.clone(free.point_core),
                 wp.clone(free.wake_core), ActiveList(active, index, count)),
    }
    return wake, points


@pytest.fixture(scope="module")
def march_wake(gpu) -> MarchWake:
    """The march "minipoc free" (40 steps, free wake), then the copies of `work_points`. Then a
    captive case."""
    run = run_of("minipoc free")
    engine = engine_of(run.craft, settings_of(run))
    arrays = march_arrays(run)
    engine.march(arrays.nu, arrays.angles, run.gust, arrays.shift)
    wake, points = work_points(engine, gpu)
    segments = engine._segments
    nu = np.array([6.0, 0.3, 0.2, 0.0, 0.0, 0.0])
    engine.captive(nu, {})
    captive = clone_buffer(engine._captive.wake)
    return MarchWake(wake, points["node"][3], segments, points, captive,
                     engine._captive.segments)


def out_of(item: tuple[Any, ...], gpu) -> Any:
    """The output array of a sum at the points of `item`: 0, or nan with a list of the active
    nodes (the sum does not write a node that is not in the list)."""
    out = wp.zeros(item[0].shape[0], dtype=wp.vec3, device=gpu)
    if item[4] is not None:
        out.fill_(wp.vec3(np.nan, np.nan, np.nan))
    return out


def summed(item: tuple[Any, ...]) -> np.ndarray:
    """True at the points of `item` that a sum writes: each point, or the nodes of the list."""
    if item[4] is None:
        return np.ones(item[0].shape[0], dtype=bool)
    return item[4].listed()


def list_of(item: tuple[Any, ...]) -> dict[str, Any]:
    nodes = item[4]
    if nodes is None:
        return {}
    return {"active_index": nodes.index, "active_count": nodes.count}


def by_ring(item: tuple[Any, ...], wake: WakeBuffer, gpu) -> np.ndarray:
    points, part, radius, core, _ = item
    out = out_of(item, gpu)
    launch_induced(points, part, radius, wake.corners, wake.gamma, core, wake.part,
                   wake.corners.shape[0], out, partial_sums(points.shape[0], gpu), gpu,
                   **list_of(item))
    return out.numpy()


def by_segment(item: tuple[Any, ...], wake: WakeBuffer, segments: Any, gpu) -> np.ndarray:
    points, part, radius, core, _ = item
    out = out_of(item, gpu)
    launch_wake_induced(points, part, radius, wake, core, segments, out,
                        partial_sums(points.shape[0], gpu), gpu, **list_of(item))
    return out.numpy()


@pytest.mark.parametrize("kind", ["collocation", "middle", "node"])
def test_the_sum_by_segment_equals_the_sum_by_ring(gpu, march_wake, kind):
    item = march_wake.points[kind]
    ring = by_ring(item, march_wake.wake, gpu)
    seg = by_segment(item, march_wake.wake, march_wake.segments, gpu)
    on = summed(item)
    scale = float(np.abs(ring[on]).max())
    assert scale > 0.0
    difference = float(np.abs(seg[on] - ring[on]).max()) / scale
    print(f"{kind}: max relative difference {difference:.3e} (scale {scale:.4g} m/s)")
    assert difference < SUM_BAND, difference
    if item[4] is not None:
        # The list is the active nodes; a node that is not in it is not written (nan stays).
        assert np.array_equal(on, item[4].active.numpy() == 1)
        assert (~on).any() and np.all(np.isnan(seg[~on]))


def test_the_captive_sum_by_segment_equals_the_sum_by_ring(gpu, march_wake):
    item = march_wake.points["collocation"][:3] + (march_wake.captive.core, None)
    ring = by_ring(item, march_wake.captive, gpu)
    seg = by_segment(item, march_wake.captive, march_wake.captive_segments, gpu)
    difference = float(np.abs(seg - ring).max()) / float(np.abs(ring).max())
    assert difference < SUM_BAND, difference


def test_two_launches_give_the_same_bits(gpu, march_wake):
    item = march_wake.points["node"]
    first = by_segment(item, march_wake.wake, march_wake.segments, gpu)
    second = by_segment(item, march_wake.wake, march_wake.segments, gpu)
    assert np.array_equal(first.view(np.uint32), second.view(np.uint32))


def merged_pairs(segments: Any) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    a, side, b = segments.ring_a.numpy(), segments.side_a.numpy(), segments.ring_b.numpy()
    merged = b >= 0
    a, side, b = a[merged], side[merged], b[merged]
    other = np.where(side == 1, 3, 0)
    return a, side, b, other


@pytest.mark.parametrize("which", ["march", "captive"])
def test_the_two_sides_of_a_merged_pair_have_one_radius(march_wake, which):
    """Ruling P4: on the two sides of each merged pair of live rings, the radii of the march
    (`wake.core`), the radii at a free node (march only) and the parts are equal, and the corners
    are one line in opposite directions (same bits). A pair of the last live row (side 2) and a
    row that is not live is not equal in radius (the radius of the last row is its own length,
    the ring that is not live has 0); that ring has circulation 0 and corners 0, so its side gives
    0 in the sum by ring and the sum by segment uses the radius of ring a, as before."""
    wake, segments = ((march_wake.wake, march_wake.segments) if which == "march"
                      else (march_wake.captive, march_wake.captive_segments))
    a, side, b, other = merged_pairs(segments)
    strips, live = wake.strips, int(wake.live.numpy()[0])
    assert live >= 1
    both = b // strips < live  # ring b is in the row of ring a or in the next row
    cores = [wake.core.numpy()] + ([march_wake.free_core.numpy()] if which == "march" else [])
    part, corners, gamma = wake.part.numpy(), wake.corners.numpy(), wake.gamma.numpy()
    la, ls, lb, lo = a[both], side[both], b[both], other[both]
    assert len(la) > 0
    for core in cores:
        assert np.array_equal(core[la, ls], core[lb, lo])
    assert np.array_equal(part[la], part[lb])
    assert np.array_equal(corners[la, ls], corners[lb, (lo + 1) % 4])
    assert np.array_equal(corners[la, (ls + 1) % 4], corners[lb, lo])
    dead = b[~both]
    assert np.all(gamma[dead] == 0.0) and np.all(corners[dead] == 0.0)
    boundary = int(np.sum(~both & (a // strips < live)))
    print(f"{which}: {len(la)} pairs of live rings, {boundary} pairs of a live ring a and a "
          f"ring b not live, {len(dead) - boundary} pairs of two rings not live")


def test_the_segment_count_of_the_engine(march_wake):
    """M = (K + 1) S + K L, with L the count of node lines (no line is shared by two parts)."""
    segments = march_wake.segments
    _, _, lay, _ = craft("minipoc")
    rows, strips = segments.row_end.shape[0], len(lay.strip_part)
    lines = len(np.unique(np.asarray(lay.strip_line)))
    assert segments.count == (rows + 1) * strips + rows * lines
    assert segments.count == int(segments.row_end.numpy()[-1])
    print(f"M {segments.count} for {4 * rows * strips} ring sides (K {rows}, S {strips})")


def test_wake_segments_refuses_a_buffer_of_other_rows(gpu):
    _, _, lay, _ = craft("boat")
    dl = device_layout(lay, gpu)
    wake = wake_buffer(dl, 2, gpu)
    segments = wake_segments(lay.strip_line, lay.strip_part, 3, gpu)
    out = wp.zeros(dl.rings, dtype=wp.vec3, device=gpu)
    with pytest.raises(ValueError, match="rows"):
        launch_wake_induced(dl.collocation, dl.ring_part, floats(np.zeros(dl.rings), gpu), wake,
                            wake.core, segments, out, partial_sums(dl.rings, gpu), gpu)


STOP_REVERSE = Run("boat", 60, STOP_REVERSE_MOTION, wake_length_m=0.5, free_wake_m=0.0)
"""The stop and the reverse of `test_wake.py` (a cut wake), with the free wake."""


def sum_errors(run: Run, gpu) -> dict[str, float]:
    """March `run` one step at a time; after each step, the largest difference of the sum by
    segment and the sum by ring for each kind of point, relative to the largest velocity of
    that step. Gives the largest value over the steps for each kind."""
    engine = engine_of(run.craft, settings_of(run))
    arrays = march_arrays(run)
    state = engine.new_state()
    found = {kind: 0.0 for kind in ("collocation", "middle", "node")}
    for n in range(run.steps):
        engine.march(arrays.nu[n:n + 1], arrays.angles[n:n + 1], run.gust,
                     arrays.shift[n:n + 1], state=state)
        wake, points = work_points(engine, gpu)
        for kind, item in points.items():
            on = summed(item)
            ring = by_ring(item, wake, gpu)[on]
            seg = by_segment(item, wake, engine._segments, gpu)[on]
            scale = float(np.abs(ring).max()) if on.any() else 0.0
            if scale > 0.0:
                found[kind] = max(found[kind], float(np.abs(seg - ring).max()) / scale)
    return found


@pytest.mark.parametrize("name", ["boat free stop and go", "stop and reverse"])
def test_the_sum_by_segment_equals_the_sum_by_ring_after_a_step_with_no_shed(gpu, name):
    """A step with no shed (a stop, a reverse) keeps a row that is not on the line of the next
    shed row (ruling K1-R1): the sum takes the two sides of such a pair."""
    run = STOP_REVERSE if name == "stop and reverse" else run_of(name)
    found = sum_errors(run, gpu)
    print(f"{name}: " + ", ".join(f"{kind} {value:.3e}" for kind, value in found.items()))
    for kind, value in found.items():
        assert value < SUM_BAND, (kind, value)


def line_flags(engine: Any, gpu) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray, int]:
    """The flags "one line" of a sum at the collocation points of the last step of `engine`,
    with the merged pairs (`merged_pairs`) and the count of live rows."""
    wake, points = work_points(engine, gpu)
    by_segment(points["collocation"], wake, engine._segments, gpu)
    segments = engine._segments
    merged = segments.ring_b.numpy() >= 0
    line = (segments.pair.numpy()[merged] >= 0).astype(np.int32)
    a, side, b, _ = merged_pairs(segments)
    return line, a, side, b, int(wake.live.numpy()[0])


def test_the_flag_is_0_for_a_row_after_a_step_with_no_shed_and_1_on_a_forward_march(gpu):
    run = run_of("boat free stop and go")
    engine = engine_of(run.craft, settings_of(run))
    arrays = march_arrays(run)
    restart = 21  # steps 0 to 20: forward, stop (`STOP_AND_GO`); step 21 sheds again
    assert arrays.nu[restart - 1, 0] == 0.0 and arrays.nu[restart, 0] > 0.0
    engine.march(arrays.nu[:restart + 1], arrays.angles[:restart + 1], run.gust,
                 arrays.shift[:restart + 1])
    line, a, side, b, live = line_flags(engine, gpu)
    strips = engine._wake.strips
    row_a, row_b = a // strips, b // strips
    gap = (side == 2) & (row_a == 0)
    assert live >= 2 and gap.sum() == strips
    assert np.all(line[gap] == 0)
    assert np.all(line[(side == 1) & (row_a < live)] == 1)
    # A live ring a and a ring b that is not live (corners 0): not one line. Two rings that
    # are not live have the same corners 0 and may be one line; they give 0 either way.
    assert np.all(line[(row_a < live) & (row_b >= live)] == 0)

    forward = run_of("minipoc free")
    engine = engine_of(forward.craft, settings_of(forward))
    arrays = march_arrays(forward)
    engine.march(arrays.nu, arrays.angles, forward.gust, arrays.shift)
    line, a, side, b, live = line_flags(engine, gpu)
    strips = engine._wake.strips
    both = b // strips < live
    assert both.sum() > 0
    assert np.all(line[both] == 1)
    assert np.all(line[~both & (a // strips < live)] == 0)


def bits(values: np.ndarray) -> np.ndarray:
    return values.view(np.uint32)


def full_sum_buffer(wake: WakeBuffer, gpu) -> WakeBuffer:
    """A copy of `wake` that says all rows are live: the sum bound is then all M segments."""
    live = wp.array(np.array([wake.capacity], dtype=np.int32), dtype=wp.int32, device=gpu)
    return dataclasses.replace(clone_buffer(wake), live=live)


def assert_live_bound_is_the_full_sum(wake: WakeBuffer, segments: Any, points: Points, gpu,
                               label: str) -> int:
    """The sum over the live rows is the sum over all segments in the kernel band. A row that is
    not live has circulation 0 and adds 0; the chunks of the two sums differ (their size is that of
    the live rows), so the last bits can differ."""
    live = int(wake.live.numpy()[0])
    full = full_sum_buffer(wake, gpu)
    for kind, item in points.items():
        bound = by_segment(item, wake, segments, gpu)
        every = by_segment(item, full, segments, gpu)
        # The work array has places with no active point: not a number in each sum.
        there = np.isfinite(every).all(axis=1)
        assert np.array_equal(there, np.isfinite(bound).all(axis=1)), (label, kind)
        assert kind == "node" or there.all(), (label, kind)
        if there.any():
            assert band_error(bound[there], every[there]) <= KERNEL_BAND, (label, kind)
    print(f"{label}: {live} live rows of {wake.capacity}")
    return live


def march_to(name: str, steps: int | None, gpu, **changes: Any) -> tuple[Any, WakeBuffer, Points]:
    run = dataclasses.replace(run_of(name), **changes)
    engine = engine_of(run.craft, settings_of(run))
    arrays = march_arrays(run)
    count = run.steps if steps is None else steps
    engine.march(arrays.nu[:count], arrays.angles[:count], run.gust, arrays.shift[:count])
    wake, points = work_points(engine, gpu)
    return engine, wake, points


def test_live_rows_only_gives_the_full_sum(gpu):
    """The bound `j < row_end[live - 1]` of the sum (lever K2) does not change the sum: with no
    live row, with some live rows, with a full buffer, and after a step with no shed (the rows
    have a gap), at the three kinds of point."""
    # No live row: a new buffer.
    _, _, lay, _ = craft("boat")
    dl = device_layout(lay, gpu)
    empty = wake_buffer(dl, 3, gpu)
    segments = wake_segments(lay.strip_line, lay.strip_part, 3, gpu)
    item = (dl.collocation, dl.ring_part, floats(np.zeros(dl.rings), gpu), empty.core, None)
    assert int(empty.live.numpy()[0]) == 0
    assert np.all(by_segment(item, empty, segments, gpu) == 0.0)
    # Some live rows.
    engine, wake, points = march_to("minipoc free", None, gpu)
    live = assert_live_bound_is_the_full_sum(wake, engine._segments, points, gpu, "some")
    assert 0 < live < wake.capacity
    # A full buffer: a short wake, a slow march (the buffer has rows for the slowest speed).
    slow = {hs.flight.surge: 3.0, hs.flight.heave: 0.1}
    engine, wake, points = march_to("minipoc free", None, gpu, wake_length_m=0.3, motion=slow)
    live = assert_live_bound_is_the_full_sum(wake, engine._segments, points, gpu, "full")
    assert live == wake.capacity
    # Rows with a gap after a step with no shed: at least one pair is not one line, so the case
    # goes through the two-sides path.
    engine, wake, points = march_to("boat free stop and go", 21, gpu)
    line, *_ = line_flags(engine, gpu)
    assert np.any(line == 0)
    assert_live_bound_is_the_full_sum(wake, engine._segments, points, gpu, "stop and go")


def test_two_launches_give_the_same_bits_when_a_pair_is_not_one_line(gpu):
    """The two-sides path (a row that a step with no shed kept) is a fixed order too."""
    engine, wake, points = march_to("boat free stop and go", 21, gpu)
    line, *_ = line_flags(engine, gpu)
    assert np.any(line == 0)
    for item in points.values():
        first = by_segment(item, wake, engine._segments, gpu)
        second = by_segment(item, wake, engine._segments, gpu)
        assert np.array_equal(bits(first), bits(second))
