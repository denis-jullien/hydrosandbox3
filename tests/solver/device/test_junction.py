# tests/solver/device/test_junction.py
import numpy as np
import pytest
import warp as wp
from helpers import wing_layout

from hydrosandbox.solver.device.arrays import device_layout, floats, ints
from hydrosandbox.solver.device.compare import KERNEL_BAND, band_error
from hydrosandbox.solver.device.geometry import (
    launch_geometry,
    step_geometry,
    step_inputs,
    write_inputs,
)
from hydrosandbox.solver.device.junction import (
    GAP_ROUND_OFF,
    launch_patch,
    launch_patch_columns,
    launch_patch_velocity,
    patch_form,
    patch_tables,
    step_patch,
)
from hydrosandbox.solver.device.velocity import launch_matrix
from hydrosandbox.solver.reference.junction import junction_wake
from hydrosandbox.solver.reference.kernels import (
    add_patch,
    assemble,
    induced_velocity,
    patch_core,
)
from hydrosandbox.solver.reference.loads import _from_patch  # ruling P3
from hydrosandbox.solver.reference.step import FlowSettings
from hydrosandbox.solver.reference.wake import StepWake

from .cases import (
    CRAFT,
    NO_CORE_GUARD,
    STATES,
    craft,
    form_values,
    layout_and_settings,
    phase_one,
    reference_states,
    rest_geometry,
    rows_of,
    run_patch,
    run_wake,
    step_geometry_of,
)

SHRINK_STATES = 150
"""The random states of each craft in the test of the claim of decision 7."""

NO_CORE_FAILS = {
    # The band error of the no-core velocity of the patch at the middles (task 4). The path
    # piece from the aft corner of the patched strip side is off the line of the other part
    # (the aft corner moves along its own node line, rule D; ruling R10), and a middle of the
    # other part is that far from it: with no core the velocity is of the order of 1 / d.
    ("boat", "manoeuvre"): (8.8e-5, "a middle of the foil 2.3e-4 m from the path of the strut"),
    ("minipoc", "manoeuvre"): (3.4e-4, ("a middle of the rudder 7.9e-5 m from the path of the "
                                        "elevator")),
}


def no_core_reason(name: str, state: str) -> str:
    """The reason of the strict expected failure of the no-core case `(name, state)`."""
    error, where = NO_CORE_FAILS[name, state]
    return (
        f"ruling P6: no kernel band for the no-core velocity at the middles of a craft with a "
        f"welded junction; band error {error:.1e} ({where}), from the fp32 positions (the fp64 "
        f"law with the same sine cut-off on the fp32 positions gives the same error, the kernel "
        f"2.3e-6); the loads use the patch core there "
        f"(test_the_velocity_of_the_patch_at_the_segment_middles)")


NO_CORE_CASES = [
    pytest.param(name, state, marks=pytest.mark.xfail(
        strict=True, raises=AssertionError, reason=no_core_reason(name, state)))
    if (name, state) in NO_CORE_FAILS else pytest.param(name, state)
    for name in CRAFT for state in STATES
]
"""Each craft and state. The `NO_CORE_FAILS` cases are strict expected failures of the kernel
band, for an `AssertionError` only (a setup error, such as no CUDA device, stays an error)."""


def has_no_area(corners: np.ndarray) -> np.ndarray:
    """(P,) True for each triangle (P, 4, 3) whose two path corners are the same point: corner 2
    (= corner 3) is equal to corner 0 or to corner 1, bit for bit."""
    return (np.all(corners[:, 2] == corners[:, 0], axis=-1)
            | np.all(corners[:, 2] == corners[:, 1], axis=-1))


def device_matrix(gpu, run) -> np.ndarray:
    """The matrix with the patch on the device: `launch_matrix`, then `launch_patch_columns`."""
    matrix = wp.zeros((run.dl.rings, run.dl.rings), dtype=wp.float32, device=gpu)
    launch_matrix(run.dl, run.geometry, matrix, gpu)
    launch_patch_columns(run.dl, run.form, run.geometry, run.patch, matrix, gpu)
    return matrix.numpy()


def middle_velocity(gpu, name: str, run, gamma, start=None) -> np.ndarray:
    """`launch_patch_velocity` at the device segment middles of `run`, added to `start` (M, 3)
    (None: zeros), with the bound circulation `gamma` (R,)."""
    lay, _ = layout_and_settings(name)
    count = run.dl.segments
    base = np.zeros((count, 3)) if start is None else start
    out = wp.array(np.asarray(base, dtype=np.float32), dtype=wp.vec3, device=gpu)
    launch_patch_velocity(run.dl, run.form, run.patch, run.geometry.seg_middle,
                          ints(lay.ring_part[lay.seg_plus], gpu), floats(gamma, gpu), out, gpu)
    return out.numpy()


def by_segment_and_strip(lay, seg_index, seg_strip, weights) -> np.ndarray:
    """The sum of the weights of each (bound segment, patched strip): (M, S)."""
    total = np.zeros((len(lay.seg_plus), len(lay.te_ring)))
    np.add.at(total, (np.asarray(seg_index), np.asarray(seg_strip)), np.asarray(weights))
    return total


def reference_wake(lay, geometry, junction, wake_core: float) -> StepWake:
    """A `StepWake` with no wake ring and the patch of `junction` at `geometry`, with the patch
    core of `wake_core` (`march_wake`)."""
    core = patch_core(junction, geometry.te_nodes, wake_core) if wake_core > 0.0 else None
    part = lay.strip_part[junction.patch_strip] if wake_core > 0.0 else None
    return StepWake(np.zeros((0, 4, 3)), junction=junction, patch_core_m=core, patch_part=part)


@pytest.mark.gpu
@pytest.mark.parametrize("name", CRAFT)
def test_the_form_holds_the_patch_of_no_forward_motion(gpu, name):
    lay, _ = layout_and_settings(name)
    rest = junction_wake(lay, rest_geometry(lay))
    form = patch_form(lay, gpu)
    assert form.triangles == len(rest.patch_strip)
    assert form.weights == len(rest.seg_index)
    assert form.lines == len(lay.junction_line)
    assert form.tri_strip.numpy().tolist() == rest.patch_strip.tolist()
    assert form.seg_index.numpy().tolist() == rest.seg_index.tolist()
    assert form.seg_strip.numpy().tolist() == rest.seg_strip.tolist()


@pytest.mark.gpu
def test_the_form_of_the_boat_and_of_the_minipoc(gpu):
    counts = {name: (form.triangles, form.weights) for name, form in (
        (name, patch_form(layout_and_settings(name)[0], gpu))
        for name in ("boat", "minipoc", "t_equal", "t_ahead_flat", "t_behind_flat"))}
    assert counts["boat"] == (2, 2)                 # measured, design 19.27 (builder check)
    assert counts["minipoc"] == (20, 16)
    assert counts["t_equal"] == (0, 0)              # equal aft corners: no patch
    assert counts["t_ahead_flat"] == (4, 4)         # the two foil strips at the strut
    assert counts["t_behind_flat"] == (2, 2)        # the end strip of the strut


@pytest.mark.parametrize("name", CRAFT)
def test_the_values_of_the_form_at_rest_are_those_of_junction_wake(name):
    # fp64, no GPU: the rule of the device kernels at the geometry of the form gives the
    # reference bit for bit (each point is a copy of the same value).
    lay, _ = layout_and_settings(name)
    geometry = rest_geometry(lay)
    tables = patch_tables(lay)
    found = form_values(lay, tables, geometry)
    rest = junction_wake(lay, geometry)
    assert not found.flipped
    assert np.array_equal(found.lead, rest.lead)
    assert np.array_equal(found.corners, rest.patch_corners)
    assert np.array_equal(tables.tri_strip, rest.patch_strip)
    assert np.array_equal(np.where(tables.tri_side == 1, 1, 3), rest.patch_edge)
    assert np.allclose(found.weights, rest.seg_weight, rtol=0.0, atol=1e-12)
    assert not has_no_area(found.corners).any()


def shrink_states(lay, count: int, seed: int):
    """`count` random `(nu, angles)`: surge 0 to 12 m/s (1 in 8 at 0 or below), sway +-1 m/s,
    heave +-0.5 m/s, rates +-0.6 rad/s, joint and flap angles +-10 degrees."""
    rng = np.random.default_rng(seed)
    for k in range(count):
        surge = -1.0 if k % 8 == 0 else (0.0 if k % 8 == 1 else rng.uniform(0.05, 12.0))
        nu = np.array([surge, rng.uniform(-1.0, 1.0), rng.uniform(-0.5, 0.5),
                       *rng.uniform(-0.6, 0.6, 3)])
        angles = {signal: float(rng.uniform(-1.0, 1.0) * np.deg2rad(10.0))
                  for signal in (*lay.joint_signals, *lay.flap_signals)}
        yield nu, angles


@pytest.mark.parametrize("name", CRAFT)
def test_the_form_holds_each_patch_of_junction_wake(name):
    # Decision 7 in fp64, no GPU: at each state the triangles of `junction_wake` are the
    # triangles of the form that have an area (same strip, same side, same points, same order),
    # and its weighted segments are the weighted segments of the form with a weight that is not
    # 0. The other triangles of the form have two equal path points.
    lay, settings = layout_and_settings(name)
    tables = patch_tables(lay)
    seen = []
    for nu, angles in shrink_states(lay, SHRINK_STATES, seed=7):
        geometry = step_geometry_of(lay, settings, nu, angles)
        reference = junction_wake(lay, geometry)
        found = form_values(lay, tables, geometry)
        state = f"nu {np.round(nu, 3).tolist()} angles {angles}"
        assert not found.flipped, state
        assert np.array_equal(found.lead, reference.lead), state
        area = ~has_no_area(found.corners)
        assert np.array_equal(found.corners[area], reference.patch_corners), state
        assert np.array_equal(tables.tri_strip[area], reference.patch_strip), state
        assert np.array_equal(np.where(tables.tri_side[area] == 1, 1, 3),
                              reference.patch_edge), state
        weighted = found.weights != 0.0
        assert np.array_equal(tables.seg_index[weighted], reference.seg_index), state
        assert np.array_equal(tables.seg_strip[weighted], reference.seg_strip), state
        assert np.allclose(found.weights[weighted], reference.seg_weight, rtol=0.0,
                           atol=1e-12), state
        seen.append(len(reference.patch_strip))
    # The states make the patch shrink (fewer triangles than the form) where the form has one.
    if len(tables.tri_strip):
        assert min(seen) < len(tables.tri_strip) == max(seen)


@pytest.mark.gpu
@pytest.mark.parametrize("name", CRAFT)
@pytest.mark.parametrize("state", STATES)
def test_the_start_corners_are_those_of_the_reference(gpu, name, state):
    case = reference_states(name)[state]
    lead = run_patch(gpu, name, case).patch.lead
    assert np.all(np.isfinite(lead.numpy()))
    assert band_error(lead, case.phase.junction.lead) <= KERNEL_BAND


@pytest.mark.gpu
@pytest.mark.parametrize("name", CRAFT)
def test_no_forward_motion_gives_the_largest_form(gpu, name):
    # Review focus 2: with `nu[0] = 0` each triangle of the form has an area, as in the
    # reference (the form is its patch).
    case = reference_states(name)["stop"]
    assert case.nu[0] == 0.0
    run = run_patch(gpu, name, case)
    assert len(case.phase.junction.patch_strip) == run.form.triangles
    assert not has_no_area(run.patch.corners.numpy()).any()
    assert band_error(run.patch.corners.numpy(), case.phase.junction.patch_corners) <= KERNEL_BAND


@pytest.mark.gpu
@pytest.mark.parametrize("name", CRAFT)
@pytest.mark.parametrize("state", STATES)
def test_the_matrix_with_the_patch_is_the_twin_of_add_patch(gpu, name, state):
    case = reference_states(name)[state]
    found = device_matrix(gpu, run_patch(gpu, name, case))
    assert np.all(np.isfinite(found))
    assert band_error(found, case.matrix) <= KERNEL_BAND       # assemble + add_patch
    if case.phase.wake.patched:
        # The patch is in it: the band is far below the size of the patch columns.
        geometry = case.phase.geometry
        bound = assemble(geometry.collocation, geometry.normals, geometry.corners)
        assert np.max(np.abs(case.matrix - bound)) > 100 * KERNEL_BAND * np.max(np.abs(bound))


@pytest.mark.gpu
@pytest.mark.parametrize("name", CRAFT)
@pytest.mark.parametrize("state", STATES)
def test_the_velocity_of_the_patch_at_the_segment_middles(gpu, name, state):
    case = reference_states(name)[state]
    lay, _ = layout_and_settings(name)
    junction, wake = case.phase.junction, case.phase.wake
    if wake.patched:
        reference = _from_patch(lay, case.middle, case.gamma, junction, wake)
    else:
        reference = np.zeros_like(case.middle)
    found = middle_velocity(gpu, name, run_patch(gpu, name, case), case.gamma)
    assert np.all(np.isfinite(found))
    assert band_error(found, reference) <= KERNEL_BAND


def patch_with_no_core(gpu, name: str, state: str) -> tuple[np.ndarray, float]:
    """The velocity of the patch with no core at the segment middles on the device (M, 3) and
    its band error against the reference (`wake_core` 0; the simulator gives the health line of
    `junction_without_core`)."""
    case = reference_states(name)[state]
    lay, _ = layout_and_settings(name)
    junction = case.phase.junction
    reference = induced_velocity(case.middle, junction.patch_corners,
                                 case.gamma[lay.te_ring[junction.patch_strip]])
    found = middle_velocity(gpu, name, run_patch(gpu, name, case, wake_core=0.0), case.gamma)
    return found, band_error(found, reference)


@pytest.mark.gpu
@pytest.mark.parametrize(("name", "state"), NO_CORE_CASES)
def test_the_velocity_of_the_patch_with_no_core(gpu, name, state):
    # The cases of `NO_CORE_FAILS` fail the band (ruling P13, the reason of the mark); the next
    # test holds them near their known error.
    _, error = patch_with_no_core(gpu, name, state)
    assert error <= KERNEL_BAND


@pytest.mark.gpu
@pytest.mark.parametrize(("name", "state"), [(name, state) for name in CRAFT for state in STATES])
def test_the_no_core_patch_velocity_is_finite_and_near_its_known_error(gpu, name, state):
    # Ruling P28: the cases of the expected failure above are finite and their band error is at
    # most `NO_CORE_GUARD` times the error in the reason of the mark; the other cases are in the
    # kernel band.
    found, error = patch_with_no_core(gpu, name, state)
    assert np.all(np.isfinite(found))
    known = NO_CORE_FAILS.get((name, state))
    assert error <= (KERNEL_BAND if known is None else NO_CORE_GUARD * known[0]), error


@pytest.mark.gpu
def test_the_patch_velocity_is_added_to_the_points(gpu):
    case = reference_states("minipoc")["manoeuvre"]
    run = run_patch(gpu, "minipoc", case)
    alone = middle_velocity(gpu, "minipoc", run, case.gamma)
    start = np.random.default_rng(3).normal(size=alone.shape).astype(np.float32)
    added = middle_velocity(gpu, "minipoc", run, case.gamma, start=start)
    assert np.array_equal(added, start + alone)
    assert np.max(np.abs(alone)) > 0.0


@pytest.mark.gpu
@pytest.mark.parametrize("name", CRAFT)
@pytest.mark.parametrize("state", STATES)
def test_the_weights_sum_to_those_of_the_reference_on_each_segment(gpu, name, state):
    case = reference_states(name)[state]
    lay, _ = layout_and_settings(name)
    run = run_patch(gpu, name, case)
    junction = case.phase.junction
    tables = run.form.tables
    weights = run.patch.seg_weight.numpy()
    assert weights.shape == (run.form.weights,)
    found = by_segment_and_strip(lay, tables.seg_index, tables.seg_strip, weights)
    reference = by_segment_and_strip(lay, junction.seg_index, junction.seg_strip,
                                     junction.seg_weight)
    assert band_error(found, reference) <= KERNEL_BAND
    # What the loads add to the net circulation of each segment.
    gamma_of_strip = case.gamma[lay.te_ring]
    assert band_error(found @ gamma_of_strip, reference @ gamma_of_strip) <= KERNEL_BAND


@pytest.mark.gpu
def test_a_triangle_that_a_speed_leaves_out_has_no_area(gpu):
    # The boat at 6 m/s straight ahead: the reference has 1 triangle, the form 2.
    lay, settings = layout_and_settings("boat")
    nu = np.array([6.0, 0.0, 0.0, 0.0, 0.0, 0.0])
    geometry = step_geometry_of(lay, settings, nu, {})
    junction = junction_wake(lay, geometry)
    assert len(junction.patch_strip) == 1
    dl, _, device_geometry = phase_one(gpu, "boat", nu, {}, {}, 0.0, True)
    form = patch_form(lay, gpu)
    patch = step_patch(dl, form, gpu)
    launch_patch(dl, form, device_geometry, settings.wake_core, patch, gpu)
    corners = patch.corners.numpy()
    assert form.triangles == 2
    assert has_no_area(corners).tolist() == [True, False]
    assert band_error(corners[1:], junction.patch_corners) <= KERNEL_BAND
    # The triangle with no area gives exactly no velocity, and the matrix is the twin.
    reference = assemble(geometry.collocation, geometry.normals, geometry.corners)
    add_patch(reference, geometry, lay.te_ring,
              reference_wake(lay, geometry, junction, settings.wake_core),
              point_part=lay.ring_part)
    matrix = wp.zeros((dl.rings, dl.rings), dtype=wp.float32, device=gpu)
    launch_matrix(dl, device_geometry, matrix, gpu)
    launch_patch_columns(dl, form, device_geometry, patch, matrix, gpu)
    assert band_error(matrix, reference) <= KERNEL_BAND
    assert band_error(patch.lead, junction.lead) <= KERNEL_BAND


@pytest.mark.gpu
@pytest.mark.parametrize("name", CRAFT)
@pytest.mark.parametrize("state", STATES)
def test_the_sign_flag_is_zero_on_the_band_cases(gpu, name, state):
    case = reference_states(name)[state]
    assert int(run_patch(gpu, name, case).patch.sign_flag.numpy()[0]) == 0


def flag_with_aft(gpu, run, aft: np.ndarray) -> int:
    """`launch_patch` again with the aft corners `aft` (S, 2, 3) in the geometry of `run`."""
    run.geometry.aft.assign(np.asarray(aft, dtype=np.float32))
    launch_patch(run.dl, run.form, run.geometry, 1.0, run.patch, gpu)
    return int(run.patch.sign_flag.numpy()[0])


@pytest.mark.gpu
def test_a_gap_with_the_other_sign_sets_the_flag(gpu):
    # T with the strut behind the foil (`t_ahead_flat`): the aft corner of the strut end (A,
    # strip 47 side 1) is 0.03 m behind those of the foil (B) at the build; the foil strips
    # 15 and 16 have the patch. Put the foil aft corners 0.01 m behind the strut end.
    case = reference_states("t_ahead_flat")["stop"]
    run = run_patch(gpu, "t_ahead_flat", case)
    tables = run.form.tables
    assert tables.line_sign.tolist() == [1]
    strip_a, side_a, strip_b, side_b = tables.line_sides[0]
    assert (strip_b, side_b) == (15, 1)
    geometry = case.phase.geometry
    t = geometry.te_nodes[15, 1] - geometry.corners[craft("t_ahead_flat")[2].te_ring[15], 1]
    t /= np.linalg.norm(t)                              # aft along the line
    aft = run.geometry.aft.numpy().astype(np.float64)
    for strip, side in ((15, 1), (16, 0)):
        aft[strip, side] = aft[strip_a, side_a] + 0.01 * t
    assert flag_with_aft(gpu, run, aft) == 1
    # The common point is the aft corner farthest aft (the own one): no triangle has an area,
    # and the start corners of the foil strips are their own aft corners.
    assert has_no_area(run.patch.corners.numpy()).all()
    lead = run.patch.lead.numpy()
    assert np.array_equal(lead[15, 1], aft[15, 1].astype(np.float32))
    assert np.array_equal(lead[16, 0], aft[16, 0].astype(np.float32))


@pytest.mark.gpu
def test_round_off_of_a_gap_does_not_set_the_flag(gpu):
    # The T with equal chords: one junction line with no patch (gap 0 at the build). A move
    # of a few fp32 units of the aft corner of the strut end does not set the flag; a move of
    # 0.1 mm does (the reference then makes a patch that the form does not have).
    case = reference_states("t_equal")["manoeuvre"]
    run = run_patch(gpu, "t_equal", case)
    assert run.form.triangles == 0 and run.form.weights == 0 and run.form.lines == 1
    strip_a, side_a, _, _ = run.form.tables.line_sides[0]
    base = run.geometry.aft.numpy()
    corner = base[strip_a, side_a]
    size = float(np.linalg.norm(corner))
    for units in (1, 4):
        aft = base.copy()
        aft[strip_a, side_a, 0] = corner[0] - units * np.spacing(np.float32(size))
        assert flag_with_aft(gpu, run, aft) == 0
    assert 4 * np.spacing(np.float32(size)) < GAP_ROUND_OFF * 2 * size
    aft = base.astype(np.float64)
    aft[strip_a, side_a, 0] -= 1e-4
    assert flag_with_aft(gpu, run, aft) == 1


@pytest.mark.gpu
def test_a_layout_with_no_junction_has_no_patch(gpu):
    lay = wing_layout(6.0, 0.1, 4, 12)
    assert len(lay.junction_line) == 0
    dl = device_layout(lay, gpu)
    form = patch_form(lay, gpu)
    assert (form.lines, form.triangles, form.weights) == (0, 0, 0)
    patch = step_patch(dl, form, gpu)
    geometry = run_patch_geometry(gpu, lay)
    launch_patch(dl, form, geometry, 1.0, patch, gpu)
    assert np.array_equal(patch.lead.numpy(), geometry.aft.numpy())
    assert int(patch.sign_flag.numpy()[0]) == 0
    matrix = wp.array(np.ones((dl.rings, dl.rings), dtype=np.float32), device=gpu)
    launch_patch_columns(dl, form, geometry, patch, matrix, gpu)
    assert np.all(matrix.numpy() == 1.0)
    out = wp.array(np.ones((dl.segments, 3), dtype=np.float32), dtype=wp.vec3, device=gpu)
    launch_patch_velocity(dl, form, patch, geometry.seg_middle,
                          ints(lay.ring_part[lay.seg_plus], gpu),
                          floats(np.ones(dl.rings), gpu), out, gpu)
    assert np.all(out.numpy() == 1.0)


def run_patch_geometry(gpu, lay):
    """The device geometry of `lay` at 6 m/s straight ahead, first step."""
    dl = device_layout(lay, gpu)
    inputs = step_inputs(dl, gpu)
    settings = FlowSettings(dt_s=0.005, te_fraction=0.2, wake_length_m=1.0,
                            density_kgm3=1025.0, wake_core=1.0, free_wake_m=None)
    write_inputs(inputs, lay, np.array([6.0, 0, 0, 0, 0, 0]), {}, {}, settings, 0.0, True)
    out = step_geometry(dl, gpu)
    launch_geometry(dl, inputs, out, gpu)
    return out


@pytest.mark.gpu
@pytest.mark.parametrize("name", ("boat", "minipoc", "t_ahead_4412"))
def test_the_newest_wake_row_starts_at_the_device_start_corners(gpu, name):
    # The patch, then the wake phase of task 3 with the start corners of the patch.
    case = reference_states(name)["manoeuvre"]
    wake = run_wake(gpu, name, case, patch=True).wake
    live = int(wake.live.numpy()[0])
    assert live == len(case.phase.rows)
    assert band_error(rows_of(wake, live)[:1], case.phase.rows[:1]) <= KERNEL_BAND
    assert band_error(rows_of(wake, live), case.phase.rows) <= KERNEL_BAND


@pytest.mark.gpu
def test_each_run_gives_the_same_bits(gpu):
    case = reference_states("minipoc")["manoeuvre"]
    run = run_patch(gpu, "minipoc", case)
    first = (run.patch.lead.numpy(), run.patch.corners.numpy(), run.patch.core.numpy(),
             run.patch.seg_weight.numpy(), device_matrix(gpu, run),
             middle_velocity(gpu, "minipoc", run, case.gamma))
    launch_patch(run.dl, run.form, run.geometry, 1.0, run.patch, gpu)
    second = (run.patch.lead.numpy(), run.patch.corners.numpy(), run.patch.core.numpy(),
              run.patch.seg_weight.numpy(), device_matrix(gpu, run),
              middle_velocity(gpu, "minipoc", run, case.gamma))
    for a, b in zip(first, second, strict=True):
        assert np.array_equal(a, b)


@pytest.mark.gpu
def test_the_launches_capture_in_one_graph(gpu):
    # Ruling P1: no allocation, no read of a device value and no host branch on one.
    case = reference_states("minipoc")["manoeuvre"]
    lay, _ = layout_and_settings("minipoc")
    run = run_patch(gpu, "minipoc", case)
    expected = (run.patch.corners.numpy(), device_matrix(gpu, run),
                middle_velocity(gpu, "minipoc", run, case.gamma))
    run.patch.corners.zero_()
    matrix = wp.zeros((run.dl.rings, run.dl.rings), dtype=wp.float32, device=gpu)
    out = wp.zeros(run.dl.segments, dtype=wp.vec3, device=gpu)
    point_part = ints(lay.ring_part[lay.seg_plus], gpu)
    gamma = floats(case.gamma, gpu)
    with wp.ScopedCapture(device=gpu) as capture:
        launch_patch(run.dl, run.form, run.geometry, 1.0, run.patch, gpu)
        launch_matrix(run.dl, run.geometry, matrix, gpu)
        launch_patch_columns(run.dl, run.form, run.geometry, run.patch, matrix, gpu)
        launch_patch_velocity(run.dl, run.form, run.patch, run.geometry.seg_middle, point_part,
                              gamma, out, gpu)
    assert capture.graph is not None
    wp.capture_launch(capture.graph)
    wp.synchronize_device(gpu)
    assert np.array_equal(run.patch.corners.numpy(), expected[0])
    assert np.array_equal(matrix.numpy(), expected[1])
    assert np.array_equal(out.numpy(), expected[2])


def test_the_craft_of_the_tests_have_the_junctions_of_the_form():
    # No GPU: the sign of each line at the build (the T shapes: one line each).
    signs = {name: patch_tables(layout_and_settings(name)[0]).line_sign.tolist()
             for name in CRAFT}
    assert signs == {
        "boat": [-1, 0], "minipoc": [1, 1, 1, 1], "t_equal": [0], "t_ahead_flat": [1],
        "t_ahead_4412": [1], "t_behind_flat": [-1], "t_behind_4412": [-1],
    }
    assert craft("boat")[2].junction_line.shape == (2, 2)
