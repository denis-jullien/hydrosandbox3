import numpy as np
import pytest
import warp as wp

from hydrosandbox.solver.device.arrays import device_layout, floats, ints, vec3s
from hydrosandbox.solver.device.compare import KERNEL_BAND, band_error
from hydrosandbox.solver.device.velocity import (
    CHUNKS,
    NO_POINT_CORE,
    launch_induced,
    launch_matrix,
    partial_sums,
)
from hydrosandbox.solver.reference import kernels
from hydrosandbox.solver.reference.kernels import (
    bound_core,
    induced_velocity,
    ring_velocity,
    segment_velocity,
)

from .cases import CRAFT, STATES, StepArrays, craft, reference_states, run_geometry

WELDED = ("boat", "minipoc", "t_ahead_4412", "t_behind_4412")
"""The craft with a segment middle of one part near a bound line of another part (a strut foot
on the node line of a foil): 4.2e-6 m (boat), 3.7e-4 m (MiniPOC), 1.4e-5 m and 6.3e-5 m (the
T shapes with the 4412 foil). With no core the velocity there is of the order of 1 / d."""

NO_CORE_FAILS = {
    # The band error of the no-core velocity at the middles, manoeuvre / stop (task 2).
    "boat": "1.9e-3 / 1.9e-3 (the foot 4.2e-6 m from the foil line)",
    "minipoc": "5.8e-5 / 4.1e-5 (3.7e-4 m)",
    "t_ahead_4412": "6.3e-4 / 6.4e-4 (1.4e-5 m)",
    "t_behind_4412": "7.9e-5 / 7.9e-5 (6.3e-5 m)",
}

NO_CORE_CRAFT = [
    pytest.param(name, marks=pytest.mark.xfail(strict=True, reason=(
        f"ruling P6: no kernel band for the no-core velocity at the middles of a craft with a "
        f"welded foot; band error {NO_CORE_FAILS[name]}, from the fp32 positions (the fp64 law "
        f"on the fp32 positions gives the same error); the loads use the junction core there "
        f"(test_the_velocity_with_a_point_radius)")))
    if name in WELDED else name
    for name in CRAFT
]


def run_matrix(gpu, name: str, case: StepArrays) -> np.ndarray:
    """The matrix of the bound rings on the device, from the device geometry of the step."""
    _, _, lay, _ = craft(name)
    geometry = run_geometry(gpu, name, case)
    dl = device_layout(lay, gpu)
    matrix = wp.zeros((dl.rings, dl.rings), dtype=wp.float32, device=gpu)
    launch_matrix(dl, geometry, matrix, gpu)
    return matrix.numpy()


def run_induced(gpu, points, point_part, corners, gamma, ring_part, *, core=None,
                point_core=None) -> np.ndarray:
    """`launch_induced` over all rings: the velocity (P, 3) at `points` (a device vec3 array
    or (P, 3) values) of the rings `corners` (Q, 4, 3) with `gamma` (Q,). `core` (Q, 4): the
    ring radii (None: 0); `point_core` (P,): the point radii (None: `NO_POINT_CORE`)."""
    if not isinstance(points, wp.array):
        points = vec3s(points, gpu)
    count = len(gamma)
    size = points.shape[0]
    core_m = np.zeros((count, 4)) if core is None else np.asarray(core)
    radius = np.full(size, NO_POINT_CORE) if point_core is None else np.asarray(point_core)
    out = wp.zeros(size, dtype=wp.vec3, device=gpu)
    launch_induced(points, ints(point_part, gpu), floats(radius, gpu), vec3s(corners, gpu),
                   floats(gamma, gpu), wp.array(np.asarray(core_m, dtype=np.float32),
                                                dtype=wp.vec4, device=gpu),
                   ints(ring_part, gpu), count, out, partial_sums(size, gpu), gpu)
    return out.numpy()


@pytest.mark.gpu
@pytest.mark.parametrize("name", CRAFT)
@pytest.mark.parametrize("state", STATES)
def test_the_matrix_is_the_twin_of_assemble(gpu, name, state):
    case = reference_states(name)[state]
    geometry = case.phase.geometry
    reference = kernels.assemble(geometry.collocation, geometry.normals, geometry.corners)
    device = run_matrix(gpu, name, case)
    assert np.all(np.isfinite(device))
    assert band_error(device, reference) <= KERNEL_BAND


@pytest.mark.gpu
@pytest.mark.parametrize("name", NO_CORE_CRAFT)
@pytest.mark.parametrize("state", STATES)
def test_the_velocity_of_the_bound_rings_at_the_segment_middles(gpu, name, state):
    # No core. Each middle is on the line of its own segment (two rings share it): the device
    # cuts that pair off as the reference does. On the `WELDED` craft the band fails (ruling
    # P6, the reason of the mark); the junction core of the loads is in the next tests.
    case = reference_states(name)[state]
    _, _, lay, _ = craft(name)
    geometry = run_geometry(gpu, name, case)
    reference = induced_velocity(case.middle, case.phase.geometry.corners, case.gamma)
    device = run_induced(gpu, geometry.seg_middle, lay.ring_part[lay.seg_plus],
                         geometry.corners.numpy(), case.gamma, lay.ring_part)
    assert np.all(np.isfinite(device))
    assert band_error(device, reference) <= KERNEL_BAND


@pytest.mark.gpu
@pytest.mark.parametrize("name", CRAFT)
@pytest.mark.parametrize("state", STATES)
def test_the_velocity_with_the_wake_core_at_the_points_of_the_other_parts(gpu, name, state):
    # The wake rings of the step with the radii of `march_wake_core`; the core acts only at the
    # points of a part that is not the part of the ring. Both kinds of point: the collocation
    # points and the segment middles.
    case = reference_states(name)[state]
    _, _, lay, _ = craft(name)
    wake = case.phase.wake
    assert wake.core_m is not None and wake.part is not None
    assert len(wake.corners) > 0
    wake_gamma = case.phase.row_gamma.reshape(-1)
    geometry = run_geometry(gpu, name, case)
    seg_part = lay.ring_part[lay.seg_plus]
    for points, reference_points, point_part in (
        (geometry.collocation, case.phase.geometry.collocation, lay.ring_part),
        (geometry.seg_middle, case.middle, seg_part),
    ):
        reference = induced_velocity(reference_points, wake.corners, wake_gamma,
                                     core_m=wake.core_m, point_part=point_part,
                                     ring_part=wake.part)
        device = run_induced(gpu, points, point_part, wake.corners, wake_gamma, wake.part,
                             core=wake.core_m)
        assert np.all(np.isfinite(device))
        assert band_error(device, reference) <= KERNEL_BAND


@pytest.mark.gpu
@pytest.mark.parametrize("name", CRAFT)
@pytest.mark.parametrize("state", STATES)
def test_the_velocity_with_a_point_radius(gpu, name, state):
    # The junction core of `loads`: the ring radii and the point radii of `bound_core`; the
    # radius of a pair is the smaller of the two, at the points of the other parts only.
    case = reference_states(name)[state]
    _, _, lay, settings = craft(name)
    geometry = case.phase.geometry
    ring_core, point_core = bound_core(
        geometry.corners, lay.ring_part, lay.te_ring, geometry.seg_start, geometry.seg_end,
        lay.seg_plus, lay.seg_minus, lay.seg_chordwise, settings.wake_core,
    )
    seg_part = lay.ring_part[lay.seg_plus]
    reference = induced_velocity(case.middle, geometry.corners, case.gamma, core_m=ring_core,
                                 point_part=seg_part, ring_part=lay.ring_part,
                                 point_core_m=point_core)
    device_geometry = run_geometry(gpu, name, case)
    device = run_induced(gpu, device_geometry.seg_middle, seg_part,
                         device_geometry.corners.numpy(), case.gamma, lay.ring_part,
                         core=ring_core, point_core=point_core)
    assert np.all(np.isfinite(device))
    assert band_error(device, reference) <= KERNEL_BAND
    if name in WELDED:
        # The point radii change the result: the test is not the test with no core.
        no_core = induced_velocity(case.middle, geometry.corners, case.gamma)
        assert band_error(no_core, reference) > KERNEL_BAND


@pytest.mark.gpu
def test_each_run_gives_the_same_bits(gpu):
    # The chunked sum (more rings than chunks, so each point sums several chunks): two runs into
    # the same arrays of partial sums and of results give the same bits; the second run writes
    # each value again (no sum on the last values).
    case = reference_states("boat")["manoeuvre"]
    _, _, lay, _ = craft("boat")
    wake = case.phase.wake
    assert wake.core_m is not None and wake.part is not None
    wake_gamma = case.phase.row_gamma.reshape(-1)
    count = len(wake_gamma)
    assert count > 4 * CHUNKS
    points = vec3s(case.phase.geometry.collocation, gpu)
    size = points.shape[0]
    arguments = (points, ints(lay.ring_part, gpu), floats(np.full(size, NO_POINT_CORE), gpu),
                 vec3s(wake.corners, gpu), floats(wake_gamma, gpu),
                 wp.array(np.asarray(wake.core_m, dtype=np.float32), dtype=wp.vec4, device=gpu),
                 ints(wake.part, gpu), count)
    out = wp.zeros(size, dtype=wp.vec3, device=gpu)
    partial = partial_sums(size, gpu)
    launch_induced(*arguments, out, partial, gpu)
    first = out.numpy().copy()
    assert np.any(first)
    launch_induced(*arguments, out, partial, gpu)
    assert np.array_equal(first, out.numpy())
    fresh = wp.zeros(size, dtype=wp.vec3, device=gpu)
    launch_induced(*arguments, fresh, partial_sums(size, gpu), gpu)
    assert np.array_equal(first, fresh.numpy())
    assert np.array_equal(run_matrix(gpu, "boat", case), run_matrix(gpu, "boat", case))


@pytest.mark.gpu
def test_a_ring_of_no_area_gives_no_velocity(gpu):
    a, b, c = np.array([0.1, -0.2, 0.3]), np.array([0.4, 0.2, 0.3]), np.array([0.55, 0.4, 0.3])
    # Ring 0: four equal corners. Ring 1: a collapsed triangle (corners 2 and 3 equal, corner 2
    # on the line of corners 0 and 1), as a patch triangle with no area.
    rings = np.array([[a, a, a, a], [a, b, c, c]])
    points = np.array([
        a,                       # at the corners of ring 0 and at a corner of ring 1
        0.5 * (a + b),           # on the line, between two corners
        a + 2.5 * (b - a),       # on the line, outside the triangle
        b,                       # at a corner
        [0.3, 0.5, -0.1],        # off the line
    ])
    parts = np.zeros(len(points), dtype=np.int32)
    for core in (None, np.full((2, 4), 0.05)):
        device = run_induced(gpu, points, parts, rings, np.ones(2), np.ones(2, dtype=np.int32),
                             core=core)
        assert np.all(np.isfinite(device))
        # On the line and at the corners the velocity is exactly 0, as in the reference.
        assert not np.any(device[:4])
        reference = ring_velocity(points, rings).sum(axis=1)
        assert not np.any(reference[:4])
        # Off the line the collinear segments cancel to fp32 round-off of one segment.
        one = segment_velocity(points[4:], a[None], b[None])[0, 0]
        assert np.max(np.abs(device[4])) <= KERNEL_BAND * np.max(np.abs(one))


@pytest.mark.gpu
def test_a_triangle_at_a_point_on_its_edge_line(gpu):
    # A patch triangle with an area (corners 2 and 3 equal) and points on the lines of its
    # edges, at its corners and off its plane: finite, and the value of the reference.
    a, b, c = np.array([0.1, -0.2, 0.3]), np.array([0.4, 0.2, 0.3]), np.array([0.2, 0.3, 0.35])
    rings = np.array([[a, b, c, c]])
    points = np.array([a, b, c, 0.5 * (a + b), 0.5 * (b + c), 0.3 * c + 0.7 * a,
                       a + 1.5 * (b - a), [0.25, 0.1, 0.1], [0.2, 0.1, 0.32]])
    parts = np.zeros(len(points), dtype=np.int32)
    device = run_induced(gpu, points, parts, rings, np.ones(1), np.ones(1, dtype=np.int32))
    reference = ring_velocity(points, rings).sum(axis=1)
    assert np.all(np.isfinite(device))
    assert band_error(device, reference) <= KERNEL_BAND
