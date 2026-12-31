# tests/solver/device/test_free.py
"""The phase `wake_free` on the device (design 19.31, task 5 of plan 2026-11-25-free-ring-wake):
the kernels of `free` one by one against the reference functions of `free_wake`, on the state
"manoeuvre" of three craft. The stored reference states have `free_wake_m` None; the tests give
the reference functions an explicit `free_wake_m`."""

import dataclasses
import math
from dataclasses import dataclass
from typing import Any

import numpy as np
import pytest
import warp as wp

from hydrosandbox.solver.device.arrays import floats, ints
from hydrosandbox.solver.device.compare import KERNEL_BAND, band_error
from hydrosandbox.solver.device.free import FreeWake, free_wake, launch_free, launch_wake_fault
from hydrosandbox.solver.device.junction import launch_patch_velocity
from hydrosandbox.solver.device.segments import WakeSegments, wake_segments
from hydrosandbox.solver.device.velocity import launch_induced, launch_wake_induced, partial_sums
from hydrosandbox.solver.layout import Layout
from hydrosandbox.solver.reference.free_wake import (
    bound_node_core,
    node_lines,
    node_velocity,
    node_wake_core,
    node_weights,
    wake_free,
    wake_nodes,
)
from hydrosandbox.solver.reference.step import FlowSettings

from .cases import (
    NO_CORE_GUARD,
    PatchRun,
    StepArrays,
    capacity_of,
    craft,
    reference_states,
    rows_of,
    run_patch,
    wake_of,
)

NAMES = ("boat", "minipoc", "t_ahead_4412")
"""The craft of the tests: the boat (a junction of a strut and a foil), the MiniPOC and a T
shape with a cambered foil."""

LIMIT_MARGIN_M = 1e-6
"""Test 1: a node whose x is this near the limit of the free nodes is not compared (the fp32
places of the device against the fp64 places of the reference)."""


@dataclass(frozen=True, eq=False)
class FreeRun:
    """One state "manoeuvre" on the device for the phase `wake_free`: the patch run of the step
    (geometry, form, patch), the wake rows of the reference in a buffer (with the radii of the
    reference), the circulation and the free-wake arrays. `rows` (fp32 corners, K * S, 4) and
    `lead`: the values before a launch (`reset` writes them again)."""

    name: str
    lay: Layout
    settings: FlowSettings
    case: StepArrays
    run: PatchRun
    wake: Any
    segments: WakeSegments
    gamma: Any
    free: FreeWake
    rows: np.ndarray
    lead: np.ndarray

    @property
    def live(self) -> int:
        return len(self.case.phase.rows)

    def set_surge(self, surge: float) -> None:
        """Write `nu[0]` of the step: into the pinned host inputs (`StepInputs.values`, `nu`
        first), then the copy to the device, as `launch_geometry` does. The other inputs keep the
        values of `write_inputs`. (A write into the device view `inputs.nu` would be lost at the
        next `launch_geometry`.)"""
        inputs = self.run.inputs
        inputs.values[0] = surge
        wp.copy(inputs.packed, inputs.host)

    def reset(self) -> None:
        """The wake corners and the start corners of before the launch."""
        self.wake.corners.assign(self.rows)
        self.run.patch.lead.assign(self.lead)

    def launch(self, gpu, free_wake_m: float) -> None:
        """`reset`, then `launch_free` with `free_wake_m`."""
        self.reset()
        launch_free(self.run.dl, self.run.form, self.free, self.run.inputs, self.run.geometry,
                    self.run.patch, self.wake, self.wake, self.segments, self.gamma, free_wake_m,
                    self.settings.wake_core, gpu)

    def existing(self) -> np.ndarray:
        """The device indices of the nodes that exist, in the order of the reference node list
        (`wake_nodes`): the wake nodes (j <= live), then the lead nodes."""
        lines, capacity = self.free.lines, self.wake.capacity
        wake = np.arange((self.live + 1) * lines) if self.live else np.arange(0)
        return np.concatenate((wake, (capacity + 1) * lines + np.arange(lines)))

    @property
    def row_m(self) -> float:
        """`nu[0] * dt_s` of the step: the length of one wake row (the ramp has two)."""
        return float(self.run.inputs.nu.numpy()[0]) * self.settings.dt_s

    def reference_points(self) -> np.ndarray:
        phase = self.case.phase
        return wake_nodes(self.lay.strip_line, phase.rows, phase.junction.lead)

    def reference_velocity(self, points: np.ndarray) -> np.ndarray:
        phase = self.case.phase
        return node_velocity(points, self.lay, phase.geometry, self.case.gamma, phase.wake,
                             phase.row_gamma.reshape(-1), self.settings.wake_core)


def free_run(gpu, name: str, wake_core: float | None = None) -> FreeRun:
    """The state "manoeuvre" of the craft `name` on the device, before `launch_free`, with the
    settings of `craft` (`wake_core` None) or with that `wake_core` (the patch of the step and
    `launch_free` use it; the wake rows keep the radii of the reference state).

    The wake rows are the fp32 values of the reference rows, but for corners 0 and 1 of row 0:
    these are the start corners of the device patch (`StepPatch.lead`), as `wake.launch_wake`
    writes them. A patch triangle has its corners on the same device values (`launch_patch`),
    so a node at a corner of a triangle is at that corner, as in the reference. (The fp32 of
    the reference start corners is up to 9 ulp from the device start corners: a node 1e-8 m
    from the end of a patch segment with no core gets a velocity of the order of 1e5 m/s.)"""
    case = reference_states(name)["manoeuvre"]
    _, _, lay, settings = craft(name)
    if wake_core is not None:
        settings = dataclasses.replace(settings, wake_core=wake_core)
    run = run_patch(gpu, name, case, wake_core=wake_core)
    capacity = capacity_of(name)
    phase = case.phase
    wake = wake_of(gpu, lay, phase.rows, phase.row_gamma, capacity)
    strips = wake.strips
    rows = wake.corners.numpy().copy()
    lead = run.patch.lead.numpy().copy()
    if len(phase.rows):
        rows[:strips, :2] = lead
        wake.corners.assign(rows)
    assert phase.wake.core_m is not None
    core = np.zeros((wake.corners.shape[0], 4))
    core[: len(phase.wake.core_m)] = phase.wake.core_m
    wake.core.assign(np.asarray(core, dtype=np.float32))
    free = free_wake(lay, run.dl, capacity, gpu)
    segments = wake_segments(lay.strip_line, lay.strip_part, capacity, gpu)
    return FreeRun(name=name, lay=lay, settings=settings, case=case, run=run, wake=wake,
                   segments=segments, gamma=floats(case.gamma, gpu), free=free, rows=rows,
                   lead=lead)


def reference_weights(found: FreeRun, free_wake_m: float) -> tuple[np.ndarray, np.ndarray]:
    """After a launch: the weights of the reference (`node_weights`) at the fp32 points of the
    device, for the nodes that exist (the order of `FreeRun.existing`), with the device
    trailing-edge nodes; and the mask of the nodes that are within `LIMIT_MARGIN_M` of the limit
    or of the end of the ramp (the fp32 places of the device against the fp64 values)."""
    te_nodes = found.run.geometry.te_nodes.numpy().astype(np.float64)
    x = found.free.points.numpy()[found.existing()].astype(np.float64)
    weight = node_weights(x, te_nodes, free_wake_m, found.row_m)
    limit = float(te_nodes[..., 0].min()) - free_wake_m
    high = limit + 2.0 * found.row_m
    near = (np.abs(x[:, 0] - limit) <= LIMIT_MARGIN_M) | (np.abs(x[:, 0] - high) <= LIMIT_MARGIN_M)
    return weight, near


def corner_nodes(strip_line: np.ndarray, live: int, lines: int) -> np.ndarray:
    """The node (live, S, 4) of each corner of the live rows (the rule of `moved_wake`)."""
    row = np.arange(live)[:, None, None] + np.array([0, 0, 1, 1])
    return row * lines + strip_line[:, [0, 1, 1, 0]][None]


def as_bits(values: np.ndarray) -> np.ndarray:
    return np.ascontiguousarray(values, dtype=np.float32).view(np.uint32)


@pytest.mark.gpu
@pytest.mark.parametrize("name", NAMES)
def test_the_node_points_are_those_of_the_reference(gpu, name):
    found = free_run(gpu, name)
    free, lines = found.free, found.free.lines
    line_strip, line_side = node_lines(found.lay.strip_line)
    assert lines == len(line_strip)
    existing = found.existing()
    others = np.setdiff1d(np.arange(free.nodes), existing)
    reference = found.reference_points()
    assert found.live >= 2
    # The nodes on the start corners: the nodes (0, l) and the lead nodes. The other nodes:
    # (j, l) for j = 1 to live.
    start = np.concatenate((np.arange(lines), np.arange(len(existing) - lines, len(existing))))
    other = np.arange(lines, len(existing) - lines)
    for free_wake_m in (0.0, 0.4, math.inf):
        found.launch(gpu, free_wake_m)
        points = free.points.numpy()
        # The other nodes come from the fp32 wake corners: the fp32 values of the reference.
        assert np.array_equal(points[existing[other]], np.float32(reference[other]))
        # The start nodes come from the start corners of the device patch (ruling R1).
        lead = found.run.patch.lead.numpy()[line_strip, line_side]
        assert np.array_equal(points[existing[start]], np.concatenate((lead, lead)))
        assert band_error(points[existing[start]], reference[start]) <= KERNEL_BAND
        # A node that does not exist has the point 0 and is not active.
        active = free.active.numpy()
        assert not np.any(points[others])
        assert not np.any(active[others])
        # A node is active when its weight is above 0 (amendment 2).
        weight, near = reference_weights(found, free_wake_m)
        assert np.array_equal(active[existing][~near] == 1, weight[~near] > 0.0), free_wake_m
        assert set(np.unique(active)) <= {0, 1}


@pytest.mark.gpu
@pytest.mark.parametrize("name", NAMES)
def test_the_device_weight_is_the_weight_of_the_reference(gpu, name):
    # Amendment 2, test C3: bit-equal where the reference gives 0 or 1, in the kernel band
    # between them; `active` is `weight > 0`; a node that does not exist has the weight 0.
    found = free_run(gpu, name)
    free = found.free
    existing = found.existing()
    others = np.setdiff1d(np.arange(free.nodes), existing)
    for free_wake_m in (0.0, 0.4, math.inf):
        found.launch(gpu, free_wake_m)
        weight, near = reference_weights(found, free_wake_m)
        device = free.weight.numpy()
        assert device.dtype == np.float32
        assert np.all(np.isfinite(device)), free_wake_m
        assert not np.any(device[others]), free_wake_m
        far = ~near
        edge = (weight == 0.0) | (weight == 1.0)
        both = far & edge
        assert np.array_equal(as_bits(device[existing][both]), as_bits(weight[both])), free_wake_m
        ramp = far & ~edge
        if free_wake_m != math.inf:
            # The state has a node with a weight between 0 and 1 (ahead of the limit).
            assert np.any(ramp), ("the state has no node in the ramp", free_wake_m)
            assert band_error(device[existing][ramp], weight[ramp]) <= KERNEL_BAND, free_wake_m
        else:
            assert np.all(as_bits(device[existing]) == as_bits(np.ones(len(existing))))
        assert np.array_equal(free.active.numpy() == 1, device > 0.0), free_wake_m


@pytest.mark.gpu
@pytest.mark.parametrize("free_wake_m", [0.0, 0.4])
def test_a_node_at_the_limit_has_the_weight_0_and_a_node_at_the_end_of_the_ramp_the_weight_1(
        gpu, free_wake_m):
    # Review focus 1: the comparisons come first. The nodes of row 1 are put at the fp32 limit
    # `x_lim`, at `x_lim + L` (the fp32 values of the kernel), and at the next fp32 value above
    # and below each.
    found = free_run(gpu, "boat")
    free, strips = found.free, found.wake.strips
    assert found.live >= 2
    found.reset()
    te_x = found.run.geometry.te_nodes.numpy()[..., 0].min()
    low = np.float32(te_x - np.float32(free_wake_m))
    length = np.float32(2.0) * found.run.inputs.nu.numpy()[0] * found.run.inputs.scalars.numpy()[0]
    high = np.float32(low + length)
    wanted = [low, np.nextafter(low, np.float32(-1e9)), np.nextafter(low, np.float32(1e9)),
              high, np.nextafter(high, np.float32(-1e9)), np.nextafter(high, np.float32(1e9))]
    corners = found.wake.corners.numpy().copy()
    line_strip, line_side = node_lines(found.lay.strip_line)
    for line, x in enumerate(wanted):                     # node (1, line)
        corners[strips + line_strip[line], line_side[line], 0] = x
    found.wake.corners.assign(corners)
    launch_free(found.run.dl, found.run.form, free, found.run.inputs, found.run.geometry,
                found.run.patch, found.wake, found.wake, found.segments, found.gamma,
                free_wake_m,
                found.settings.wake_core, gpu)
    weight = free.weight.numpy()
    got = [float(weight[free.lines + line]) for line in range(len(wanted))]
    assert got[0] == 0.0 and got[1] == 0.0, got                 # `low` and the value below it
    assert got[3] == 1.0 and got[5] == 1.0, got                 # `high` and the value above it
    assert 0.0 < got[2] < 1.0 and 0.0 < got[4] <= 1.0, got
    assert got[2] < 1e-3 and got[4] > 1.0 - 1e-3, got


@pytest.mark.gpu
@pytest.mark.parametrize("free_wake_m", [0.0, 0.4])
def test_a_node_with_x_nan_has_the_weight_0_and_is_not_active(gpu, free_wake_m):
    # As on the reference (`node_weights`): a state with a nan place is a fault on the two
    # engines; the weight of that node is 0, not the 1.0 that a clamp of nan would give.
    found = free_run(gpu, "boat")
    free, strips = found.free, found.wake.strips
    assert found.live >= 2
    found.reset()
    corners = found.wake.corners.numpy().copy()
    line_strip, line_side = node_lines(found.lay.strip_line)
    corners[strips + line_strip[0], line_side[0], 0] = np.nan          # node (1, 0)
    found.wake.corners.assign(corners)
    launch_free(found.run.dl, found.run.form, free, found.run.inputs, found.run.geometry,
                found.run.patch, found.wake, found.wake, found.segments, found.gamma,
                free_wake_m,
                found.settings.wake_core, gpu)
    node = free.lines
    assert np.isnan(free.points.numpy()[node, 0])
    assert free.weight.numpy()[node] == 0.0
    assert free.active.numpy()[node] == 0


@pytest.mark.gpu
def test_a_small_forward_speed_gives_finite_weights(gpu):
    # Amendment 2, review focus 3: with `nu[0]` 1e-30 the ramp length is 1e-32 in fp32 and the
    # limit plus the length is the limit: each weight is 0 or 1 and finite.
    found = free_run(gpu, "boat")
    found.set_surge(1e-30)
    for free_wake_m in (0.0, 0.4, math.inf):
        found.launch(gpu, free_wake_m)
        weight = found.free.weight.numpy()
        assert np.all(np.isfinite(weight)), free_wake_m
        assert np.all((weight == 0.0) | (weight == 1.0)), free_wake_m
        assert np.any(weight == 1.0), free_wake_m
        assert np.all(np.isfinite(found.wake.corners.numpy())), free_wake_m


@pytest.mark.gpu
@pytest.mark.parametrize("name", NAMES)
def test_a_corner_in_the_ramp_moves_by_its_weight(gpu, name):
    # Amendment 2: a corner whose node has a weight between 0 and 1 moves by `weight * dt_s *
    # (velocity + bound velocity)`: the move of the reference (`wake_free`) at the kernel band.
    found = free_run(gpu, name)
    phase, settings = found.case.phase, found.settings
    existing, live, lines = found.existing(), found.live, found.free.lines
    dt_s = settings.dt_s
    speed = float(np.abs(found.reference_velocity(found.reference_points())).max())
    nodes = corner_nodes(found.lay.strip_line, live, lines)
    before = found.rows.reshape(found.wake.capacity, found.wake.strips, 4, 3)[:live]
    for free_wake_m in (0.0, 0.4):
        found.launch(gpu, free_wake_m)
        weight, _ = reference_weights(found, free_wake_m)
        by_node = np.zeros(found.free.nodes)
        by_node[existing] = weight
        ramp_row = (by_node[nodes] > 0.0) & (by_node[nodes] < 1.0)
        assert np.any(ramp_row), (name, free_wake_m)
        free_settings = dataclasses.replace(settings, free_wake_m=free_wake_m)
        rows, lead, _ = wake_free(found.lay, free_settings, phase.geometry, found.case.gamma,
                                  phase.wake, phase.rows, phase.row_gamma, phase.junction.lead,
                                  found.row_m)
        spacing = float(np.spacing(np.float32(max(float(np.abs(rows).max()),
                                                   float(np.abs(lead).max())))))
        tolerance = KERNEL_BAND * speed + spacing / dt_s
        difference = np.abs(rows_of(found.wake, live) - rows).max(axis=-1) / dt_s
        assert difference.max() <= tolerance, (free_wake_m, difference.max(), tolerance)
        assert np.abs(found.free.lead.numpy() - lead).max() / dt_s <= tolerance, free_wake_m
        # The test can fail: a ramp corner moves by more than the tolerance.
        moved = np.abs(rows - before).max(axis=-1) / dt_s
        assert moved[ramp_row].max() > 10.0 * tolerance, (free_wake_m, moved[ramp_row].max())


@pytest.mark.gpu
@pytest.mark.parametrize("name", NAMES)
def test_the_radii_at_a_node_are_those_of_the_reference(gpu, name):
    found = free_run(gpu, name)
    rings = found.live * found.wake.strips
    # Radii in the rows that are not live: `wake_node_radii` copies them (no ring reads them).
    held = found.wake.core.numpy().copy()
    held[rings:] = 0.25 + np.arange(held[rings:].size, dtype=np.float32).reshape(-1, 4)
    found.wake.core.assign(held)
    found.launch(gpu, math.inf)
    phase, factor = found.case.phase, found.settings.wake_core
    assert phase.wake.core_m is not None
    bound = bound_node_core(phase.geometry.corners, factor)
    error = band_error(found.free.bound_core.numpy(), bound)
    assert error <= KERNEL_BAND, error
    expected = node_wake_core(phase.wake.core_m, bound, found.lay.te_ring)
    wake_core = found.free.wake_core.numpy()
    error = band_error(wake_core[:rings], expected)
    assert error <= KERNEL_BAND, error
    # The rings that are not live get the radii of the buffer, bit for bit.
    assert np.array_equal(as_bits(wake_core[rings:]), as_bits(held[rings:]))


@pytest.mark.gpu
@pytest.mark.parametrize("name", NAMES)
def test_the_node_velocity_is_in_the_kernel_band(gpu, name):
    # Design 19.31, test 8: the wake rings, the patch triangles and the bound rings at each node
    # (`free_wake_m` infinity: each node that exists is active).
    found = free_run(gpu, name)
    found.launch(gpu, math.inf)
    existing = found.existing()
    free = found.free
    assert np.all(free.active.numpy()[existing] == 1)
    velocity = (free.velocity.numpy() + free.bound_velocity.numpy())[existing]
    reference = found.reference_velocity(found.reference_points())
    assert np.all(np.isfinite(velocity))
    error = band_error(velocity, reference)
    assert error <= KERNEL_BAND, error


NO_CORE_MINIPOC = 2.72e-5
"""The band error of the node velocity of the MiniPOC with `wake_core` 0 (task 6 of plan
2026-11-25-free-ring-wake; measured again in the fix of its final review: 2.7223e-5)."""

NO_CORE_NAMES = ("t_ahead_4412", "minipoc")
"""The craft of the tests with no core: the T shape with a cambered foil and the MiniPOC."""

NO_CORE_FAILS = {"minipoc": NO_CORE_MINIPOC}
"""The band error of the node velocity with no core that is outside the kernel band. The
MiniPOC has a welded junction: with no core it is not a supported state (ruling of Denis,
2026-11-27), so it has no band, only the guard of
`test_the_node_velocity_with_no_core_is_finite_and_near_its_known_error`."""


def no_core_velocity(gpu, name: str) -> tuple[np.ndarray, float]:
    """The node velocity of the craft `name` on the device with `wake_core` 0 and each node
    free, and its band error against `node_velocity(..., wake_core=0.0)`. Each radius is 0 (the
    wake rings, the bound rings and the patch triangles)."""
    found = free_run(gpu, name, wake_core=0.0)
    found.launch(gpu, math.inf)
    free = found.free
    assert not np.any(free.bound_core.numpy())
    assert not np.any(free.wake_core.numpy())
    assert not np.any(found.run.patch.core.numpy())
    existing = found.existing()
    assert np.all(free.active.numpy()[existing] == 1)
    velocity = (free.velocity.numpy() + free.bound_velocity.numpy())[existing]
    reference = found.reference_velocity(found.reference_points())
    return velocity, band_error(velocity, reference)


@pytest.mark.gpu
@pytest.mark.parametrize("name", [name for name in NO_CORE_NAMES if name not in NO_CORE_FAILS])
def test_the_node_velocity_with_no_core_is_in_the_kernel_band(gpu, name):
    # The MiniPOC is not in the band (`NO_CORE_FAILS`); the next test holds it near its known
    # error.
    velocity, error = no_core_velocity(gpu, name)
    assert np.all(np.isfinite(velocity))
    assert error <= KERNEL_BAND, error


@pytest.mark.gpu
@pytest.mark.parametrize("name", NO_CORE_NAMES)
def test_the_node_velocity_with_no_core_is_finite_and_near_its_known_error(gpu, name):
    # The case of `NO_CORE_FAILS` is finite and its band error is at most `NO_CORE_GUARD` times
    # its known error; the other craft are in the kernel band.
    velocity, error = no_core_velocity(gpu, name)
    assert np.all(np.isfinite(velocity))
    known = NO_CORE_FAILS.get(name)
    assert error <= (KERNEL_BAND if known is None else NO_CORE_GUARD * known), error


@pytest.mark.gpu
@pytest.mark.parametrize("name", NAMES)
def test_the_moved_corners_are_those_of_the_reference(gpu, name):
    found = free_run(gpu, name)
    found.launch(gpu, math.inf)
    phase, settings = found.case.phase, found.settings
    free_settings = dataclasses.replace(settings, free_wake_m=math.inf)
    rows, lead, _ = wake_free(found.lay, free_settings, phase.geometry, found.case.gamma,
                              phase.wake, phase.rows, phase.row_gamma, phase.junction.lead,
                              found.row_m)
    dt_s = settings.dt_s
    speed = float(np.abs(found.reference_velocity(found.reference_points())).max())
    coordinate = max(float(np.abs(rows).max()) if len(rows) else 0.0, float(np.abs(lead).max()))
    spacing = float(np.spacing(np.float32(coordinate)))
    difference = max(
        float(np.abs(rows_of(found.wake, found.live) - rows).max()) if len(rows) else 0.0,
        float(np.abs(found.free.lead.numpy() - lead).max()),
    )
    assert difference / dt_s <= KERNEL_BAND * speed + spacing / dt_s, (
        difference / dt_s / speed, spacing / dt_s / speed)


@pytest.mark.gpu
@pytest.mark.parametrize("name", NAMES)
def test_a_node_that_is_not_free_keeps_its_bits(gpu, name):
    found = free_run(gpu, name)
    found.launch(gpu, 0.0)
    free, live, lines = found.free, found.live, found.free.lines
    active = free.active.numpy()
    strips, capacity = found.wake.strips, found.wake.capacity
    before = found.rows.reshape(capacity, strips, 4, 3)
    after = found.wake.corners.numpy().reshape(capacity, strips, 4, 3)
    node = corner_nodes(found.lay.strip_line, live, lines)
    kept = active[node] == 0
    assert np.any(kept)
    assert np.array_equal(as_bits(after[:live][kept]), as_bits(before[:live][kept]))
    # The rows that are not live do not change.
    assert np.array_equal(as_bits(after[live:]), as_bits(before[live:]))
    lead_node = (capacity + 1) * lines + found.lay.strip_line
    lead_kept = active[lead_node] == 0
    assert np.array_equal(as_bits(free.lead.numpy()[lead_kept]), as_bits(found.lead[lead_kept]))
    # The other corners move (the kernel writes the active nodes).
    moved = ~kept
    if np.any(moved):
        assert not np.array_equal(after[:live][moved], before[:live][moved])


@pytest.mark.gpu
@pytest.mark.parametrize("name", NAMES)
def test_corners_with_equal_bits_before_the_move_have_equal_bits_after_it(gpu, name):
    # Design 19.31, rule 5 (the reference test of the same name in
    # `tests/solver/test_free_wake.py`): the corners of one node get one displacement, also
    # where two node lines of two parts start at one place (a junction). The corners of the
    # live rows and the start corners, as bits.
    found = free_run(gpu, name)
    strips, live, capacity = found.wake.strips, found.live, found.wake.capacity
    line = np.asarray(found.lay.strip_line)
    # The node line of each corner: corners 0 to 3 of a ring are on the strip sides 0, 1, 1, 0.
    corner_line = np.concatenate((
        np.broadcast_to(line[:, [0, 1, 1, 0]], (live, strips, 4)).reshape(-1), line.reshape(-1)))
    before = np.concatenate((
        as_bits(found.rows).reshape(capacity, strips, 4, 3)[:live].reshape(-1, 3),
        as_bits(found.lead).reshape(-1, 3)))
    _, group = np.unique(before, axis=0, return_inverse=True)
    group = group.reshape(-1)
    assert len(np.unique(group)) < len(group)                    # some corners share a node
    # Some groups have corners of two node lines or more (a junction).
    lines_of_group = np.bincount(np.unique(np.stack((group, corner_line), axis=1), axis=0)[:, 0])
    assert np.any(lines_of_group > 1)
    for free_wake_m in (0.0, math.inf):
        found.launch(gpu, free_wake_m)
        after = np.concatenate((
            as_bits(found.wake.corners.numpy()).reshape(capacity, strips, 4, 3)[:live]
            .reshape(-1, 3),
            as_bits(found.free.lead.numpy()).reshape(-1, 3)))
        assert not np.array_equal(after, before), free_wake_m          # the nodes moved
        if free_wake_m == 0.0:
            weight = found.free.weight.numpy()
            assert np.any((weight > 0.0) & (weight < 1.0))            # a node is in the ramp
        _, after_group = np.unique(after, axis=0, return_inverse=True)
        after_group = after_group.reshape(-1)
        # Each group of before has one value after the move.
        first = np.full(group.max() + 1, -1)
        first[group] = after_group
        assert np.array_equal(first[group], after_group), free_wake_m


@pytest.mark.gpu
def test_a_wake_corner_that_is_not_finite_sets_fault_3_and_keeps_an_earlier_fault(gpu):
    found = free_run(gpu, "boat")
    found.launch(gpu, math.inf)
    free, wake = found.free, found.wake
    strips, live = wake.strips, found.live
    assert 0 < live < wake.capacity

    def fault_after(start: int) -> int:
        fault = ints([start], gpu)
        launch_wake_fault(free, wake, fault, gpu)
        return int(fault.numpy()[0])

    moved = wake.corners.numpy().copy()
    assert fault_after(0) == 0
    broken = moved.copy()
    broken[(live - 1) * strips + 3, 2] = np.nan       # the last live row
    wake.corners.assign(broken)
    assert fault_after(0) == 3
    assert fault_after(1) == 1
    broken = moved.copy()
    broken[live * strips + 1, 0] = np.nan              # the first row that is not live
    wake.corners.assign(broken)
    assert fault_after(0) == 0
    wake.corners.assign(moved)
    lead = free.lead.numpy().copy()
    lead[2, 1, 0] = np.inf
    free.lead.assign(lead)
    assert fault_after(0) == 3
    assert fault_after(2) == 2
    lead[2, 1, 0] = 0.0
    free.lead.assign(lead)
    assert fault_after(0) == 0


@pytest.mark.gpu
def test_launch_free_refuses_a_free_wake_of_another_ring_count(gpu):
    found = free_run(gpu, "boat")
    run = found.run
    other = dataclasses.replace(
        found.free, bound_core=wp.zeros(run.dl.rings + 1, dtype=wp.vec4, device=gpu))
    with pytest.raises(ValueError, match="bound rings"):
        launch_free(run.dl, run.form, other, run.inputs, run.geometry, run.patch, found.wake,
                    found.wake, found.segments, found.gamma, 0.0, found.settings.wake_core, gpu)


@pytest.mark.gpu
@pytest.mark.parametrize("free_wake_m", [0.0, math.inf])
@pytest.mark.parametrize("surge", [0.0, -0.0, -1.0])
def test_no_corner_changes_when_the_step_has_no_forward_motion(gpu, surge, free_wake_m):
    # Rule 9 (design 19.31, amendment 1): with `nu[0] <= 0` the step has no source, so no node
    # is active and each corner keeps its bits.
    found = free_run(gpu, "boat")
    found.set_surge(surge)
    found.launch(gpu, free_wake_m)
    assert not np.any(found.free.active.numpy())
    assert not np.any(found.free.weight.numpy())
    assert np.array_equal(as_bits(found.wake.corners.numpy()), as_bits(found.rows))
    assert np.array_equal(as_bits(found.free.lead.numpy()), as_bits(found.lead))


@pytest.mark.gpu
def test_the_limit_with_forward_motion_is_the_limit_of_before(gpu):
    found = free_run(gpu, "boat")
    found.set_surge(6.0)
    te_nodes = found.run.geometry.te_nodes.numpy()
    for free_wake_m in (0.0, 0.4):
        found.launch(gpu, free_wake_m)
        assert found.free.limit.numpy()[0] == np.float32(te_nodes[..., 0].min()
                                                         - np.float32(free_wake_m))


def sums_at_each_node(found: FreeRun, gpu) -> tuple[np.ndarray, np.ndarray]:
    """After a launch: the three sums of `launch_free` with no list of active nodes (each node
    is summed), on the wake corners and start corners of before the move (`reset`): the wake
    rings plus the patch triangles, and the bound rings."""
    found.reset()
    free, run, size = found.free, found.run, found.free.nodes
    wake = wp.zeros(size, dtype=wp.vec3, device=gpu)
    launch_wake_induced(free.points, free.point_part, free.point_core, found.wake,
                        free.wake_core, found.segments, wake, partial_sums(size, gpu), gpu)
    launch_patch_velocity(run.dl, run.form, run.patch, free.points, free.point_part,
                          found.gamma, wake, gpu)
    bound = wp.zeros(size, dtype=wp.vec3, device=gpu)
    launch_induced(free.points, free.point_part, free.point_core, run.geometry.corners,
                   found.gamma, free.bound_core, run.dl.ring_part, run.dl.rings, bound,
                   partial_sums(size, gpu), gpu)
    return wake.numpy(), bound.numpy()


@pytest.mark.gpu
def test_active_list_gives_the_bits_of_the_launch_with_active(gpu):
    # Lever K3 of design 2026-12-07-step-time: the launches at the free nodes work only for the
    # nodes of the list `active_index` (node order, `active_count` of them). At a node of the
    # list each sum has the bits of the sum at each node; a node that is not in the list is not
    # written. Each node, some nodes (a smaller list after a larger one), no node (rule 9).
    found = free_run(gpu, "minipoc")
    free = found.free
    existing = found.existing()
    nan = wp.vec3(math.nan, math.nan, math.nan)
    cases = [(math.inf, 6.0), (0.4, 6.0), (0.0, 6.0), (0.0, 0.0)]
    counts = []
    for free_wake_m, surge in cases:
        found.set_surge(surge)
        free.velocity.fill_(nan)
        free.bound_velocity.fill_(nan)
        found.launch(gpu, free_wake_m)
        active = free.active.numpy()
        listed = np.flatnonzero(active)
        count = int(free.active_count.numpy()[0])
        counts.append(count)
        assert count == len(listed), (free_wake_m, surge)
        assert np.array_equal(free.active_index.numpy()[:count], listed)
        on = active == 1
        if free_wake_m == math.inf:
            assert np.all(on[existing])
        elif surge > 0.0:
            assert 0 < count < len(existing), free_wake_m
        else:
            assert count == 0
        velocity, bound = free.velocity.numpy(), free.bound_velocity.numpy()
        assert np.all(np.isnan(velocity[~on])) and np.all(np.isnan(bound[~on]))
        wake_each, bound_each = sums_at_each_node(found, gpu)
        assert np.array_equal(as_bits(velocity[on]), as_bits(wake_each[on]))
        assert np.array_equal(as_bits(bound[on]), as_bits(bound_each[on]))
    # The second list is shorter than the first, so places after its count hold nodes of the
    # first list: the check of the nodes that are not written reads such places.
    assert counts[1] < counts[0], counts
