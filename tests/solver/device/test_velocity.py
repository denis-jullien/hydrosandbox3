import numpy as np
import pytest
import warp as wp

from hydrosandbox.solver.device._surface_kernels import reflect_of
from hydrosandbox.solver.device._velocity_kernels import FOUR_PI, listed_point, segment_scaled
from hydrosandbox.solver.device.arrays import device_layout, floats, ints, vec3s
from hydrosandbox.solver.device.compare import KERNEL_BAND, band_error
from hydrosandbox.solver.device.velocity import (
    CHUNKS,
    NO_POINT_CORE,
    TOTAL_BLOCKS,
    launch_induced,
    launch_matrix,
    partial_sums,
)
from hydrosandbox.solver.layout import own_segments
from hydrosandbox.solver.reference import kernels
from hydrosandbox.solver.reference.kernels import (
    bound_core,
    induced_velocity,
    ring_velocity,
    segment_velocity,
)

from .cases import (
    CRAFT,
    NO_CORE_GUARD,
    STATES,
    StepArrays,
    craft,
    reference_states,
    run_geometry,
)

WELDED = ("boat", "minipoc", "t_ahead_4412", "t_behind_4412")
"""The craft with a segment middle of one part near a bound line of another part (a strut foot
on the node line of a foil): 4.2e-6 m (boat), 3.7e-4 m (MiniPOC), 1.4e-5 m and 6.3e-5 m (the
T shapes with the 4412 foil). With no core the velocity there is of the order of 1 / d."""

NO_CORE_FAILS = {
    # The band error of the no-core velocity at the middles (task 2), and the distance of the
    # foot from the foil line. With no core a craft with a welded junction is not a supported
    # state (ruling of Denis, 2026-11-27): no band, only the guard of
    # `test_the_no_core_velocity_at_the_middles_is_finite_and_near_its_known_error`.
    ("boat", "manoeuvre"): (1.9e-3, "4.2e-6 m"),
    ("boat", "stop"): (1.9e-3, "4.2e-6 m"),
    ("minipoc", "manoeuvre"): (5.8e-5, "3.7e-4 m"),
    ("minipoc", "stop"): (4.1e-5, "3.7e-4 m"),
    ("t_ahead_4412", "manoeuvre"): (6.3e-4, "1.4e-5 m"),
    ("t_ahead_4412", "stop"): (6.4e-4, "1.4e-5 m"),
    ("t_behind_4412", "manoeuvre"): (7.9e-5, "6.3e-5 m"),
    ("t_behind_4412", "stop"): (7.9e-5, "6.3e-5 m"),
}


def run_matrix(gpu, name: str, case: StepArrays) -> np.ndarray:
    """The matrix of the bound rings on the device, from the device geometry of the step."""
    _, _, lay, _ = craft(name)
    geometry = run_geometry(gpu, name, case)
    dl = device_layout(lay, gpu)
    matrix = wp.zeros((dl.rings, dl.rings), dtype=wp.float32, device=gpu)
    launch_matrix(dl, geometry, matrix, gpu)
    return matrix.numpy()


def run_induced(gpu, points, point_part, corners, gamma, ring_part, *, core=None,
                point_core=None, own=None, listed=None) -> np.ndarray:
    """`launch_induced` over all rings: the velocity (P, 3) at `points` (a device vec3 array
    or (P, 3) values) of the rings `corners` (Q, 4, 3) with `gamma` (Q,). `core` (Q, 4): the
    ring radii (None: 0); `point_core` (P,): the point radii (None: `NO_POINT_CORE`); `own`:
    None, or `(own_ring, own_side)` (P, 2) of the points, device arrays or values; `listed`:
    None (each point), or `(index, count)`, the list of the points to sum (P,) and its count
    (`active_index`, `active_count`); the output starts at nan, so a point that is not in the
    list stays nan."""
    if not isinstance(points, wp.array):
        points = vec3s(points, gpu)
    count = len(gamma)
    size = points.shape[0]
    core_m = np.zeros((count, 4)) if core is None else np.asarray(core)
    radius = np.full(size, NO_POINT_CORE) if point_core is None else np.asarray(point_core)
    own_ring = own_side = None
    if own is not None:
        own_ring, own_side = (value if isinstance(value, wp.array) else ints(value, gpu)
                              for value in own)
    out = wp.zeros(size, dtype=wp.vec3, device=gpu)
    index = count_of = None
    if listed is not None:
        out.fill_(wp.vec3(np.nan, np.nan, np.nan))
        index, count_of = ints(listed[0], gpu), ints([listed[1]], gpu)
    launch_induced(points, ints(point_part, gpu), floats(radius, gpu), vec3s(corners, gpu),
                   floats(gamma, gpu), wp.array(np.asarray(core_m, dtype=np.float32),
                                                dtype=wp.vec4, device=gpu),
                   ints(ring_part, gpu), count, out, partial_sums(size, gpu), gpu,
                   own_ring=own_ring, own_side=own_side,
                   active_index=index, active_count=count_of)
    return out.numpy()


def own_of(name: str) -> tuple:
    """`(own_ring, own_side)` (M, 2) of the segment middles of the craft `name` (ruling P9)."""
    _, _, lay, _ = craft(name)
    return own_segments(lay)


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


def bound_rings_at_the_middles(gpu, name: str, state: str) -> tuple[np.ndarray, float]:
    """The velocity of the bound rings at the segment middles with no core on the device (M, 3)
    and its band error against the reference. Each middle is on the line of its own segment (two
    rings share it): the device leaves those two ring segments out by their index (ruling P9),
    the reference cuts them off."""
    case = reference_states(name)[state]
    _, _, lay, _ = craft(name)
    geometry = run_geometry(gpu, name, case)
    reference = induced_velocity(case.middle, case.phase.geometry.corners, case.gamma)
    device = run_induced(gpu, geometry.seg_middle, lay.ring_part[lay.seg_plus],
                         geometry.corners.numpy(), case.gamma, lay.ring_part, own=own_of(name))
    return device, band_error(device, reference)


@pytest.mark.gpu
@pytest.mark.parametrize(("name", "state"), [(name, state) for name in CRAFT for state in STATES
                                             if (name, state) not in NO_CORE_FAILS])
def test_the_velocity_of_the_bound_rings_at_the_segment_middles(gpu, name, state):
    # No core: the kernel band. The `WELDED` craft are not in it (ruling P6); the next test
    # holds them near their known error. The junction core of the loads is in the tests that
    # follow.
    _, error = bound_rings_at_the_middles(gpu, name, state)
    assert error <= KERNEL_BAND


@pytest.mark.gpu
@pytest.mark.parametrize("name", CRAFT)
@pytest.mark.parametrize("state", STATES)
def test_the_no_core_velocity_at_the_middles_is_finite_and_near_its_known_error(gpu, name,
                                                                                 state):
    # Ruling P28: the cases of `NO_CORE_FAILS` are finite and their band error is at most
    # `NO_CORE_GUARD` times their known error; the other cases are in the kernel band.
    device, error = bound_rings_at_the_middles(gpu, name, state)
    assert np.all(np.isfinite(device))
    known = NO_CORE_FAILS.get((name, state))
    assert error <= (KERNEL_BAND if known is None else NO_CORE_GUARD * known[0]), error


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
                         core=ring_core, point_core=point_core, own=own_of(name))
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
def test_a_point_that_is_not_in_the_list_is_not_written_and_the_others_keep_their_bits(gpu):
    # The wake rings of the boat state "manoeuvre" with their radii at 40 collocation points;
    # the list holds the points 0, 2, 4, ... (lever K3 of design 2026-12-07-step-time), and
    # after its count the odd points (values of an earlier list that the kernels must not read).
    # A point that is not in the list is not written; a point of the list gets the bits of the
    # launch with no list.
    case = reference_states("boat")["manoeuvre"]
    _, _, lay, _ = craft("boat")
    wake = case.phase.wake
    assert wake.core_m is not None and wake.part is not None
    wake_gamma = case.phase.row_gamma.reshape(-1)
    points = case.phase.geometry.collocation[:40]
    parts = lay.ring_part[:40]
    active = np.arange(40) % 2 == 0
    every = run_induced(gpu, points, parts, wake.corners, wake_gamma, wake.part,
                        core=wake.core_m)
    index = np.concatenate((np.flatnonzero(active), np.flatnonzero(~active)))
    some = run_induced(gpu, points, parts, wake.corners, wake_gamma, wake.part,
                       core=wake.core_m, listed=(index, int(active.sum())))
    assert np.all(np.any(every != 0.0, axis=1))
    assert np.all(np.isnan(some[~active]))
    assert np.array_equal(some[active].view(np.uint32), every[active].view(np.uint32))


@wp.kernel
def old_induced_total(partial: wp.array2d(dtype=wp.vec3),  # pyright: ignore[reportInvalidTypeForm]
                      index: wp.array(dtype=wp.int32),  # pyright: ignore[reportInvalidTypeForm]
                      index_count: wp.array(dtype=wp.int32),  # pyright: ignore[reportInvalidTypeForm]
                      velocity: wp.array(dtype=wp.vec3)):  # pyright: ignore[reportInvalidTypeForm]
    """The oracle: the total of 462874c (one thread for each point, blocks of 256)."""
    # The stubs of Warp 1.19 do not type `wp.tid()` by its count (one int here).
    i = listed_point(wp.tid(), index, index_count)  # pyright: ignore[reportArgumentType]
    if i < 0:
        return
    total = wp.vec3(0.0)
    for c in range(partial.shape[1]):
        total += partial[i, c]
    velocity[i] = total


@wp.kernel
def old_image_total(partial: wp.array2d(dtype=wp.vec3),  # pyright: ignore[reportInvalidTypeForm]
                    index: wp.array(dtype=wp.int32),  # pyright: ignore[reportInvalidTypeForm]
                    index_count: wp.array(dtype=wp.int32),  # pyright: ignore[reportInvalidTypeForm]
                    surface: wp.array(dtype=wp.float32),  # pyright: ignore[reportInvalidTypeForm]
                    velocity: wp.array(dtype=wp.vec3)):  # pyright: ignore[reportInvalidTypeForm]
    """The oracle: the image total of 462874c."""
    # The stubs of Warp 1.19 do not type `wp.tid()` by its count (one int here).
    i = listed_point(wp.tid(), index, index_count)  # pyright: ignore[reportArgumentType]
    if i < 0:
        return
    total = wp.vec3(0.0)
    for c in range(partial.shape[1]):
        total += partial[i, c]
    velocity[i] = velocity[i] - reflect_of(surface, total)


def boat_wake_sum(gpu) -> tuple:
    """The arguments of `launch_induced` for the wake rings of the boat state "manoeuvre" with
    their radii at the collocation points (more rings than chunks)."""
    case = reference_states("boat")["manoeuvre"]
    _, _, lay, _ = craft("boat")
    wake = case.phase.wake
    assert wake.core_m is not None and wake.part is not None
    wake_gamma = case.phase.row_gamma.reshape(-1)
    points = vec3s(case.phase.geometry.collocation, gpu)
    size = points.shape[0]
    return (points, ints(lay.ring_part, gpu), floats(np.full(size, NO_POINT_CORE), gpu),
            vec3s(wake.corners, gpu), floats(wake_gamma, gpu),
            wp.array(np.asarray(wake.core_m, dtype=np.float32), dtype=wp.vec4, device=gpu),
            ints(wake.part, gpu), len(wake_gamma))


def many_points_sum(gpu, size: int) -> tuple:
    """The arguments of `launch_induced` for 300 random rings at `size` random points: more
    points than `TOTAL_BLOCKS`, so a block of the total works for more than one point."""
    rng = np.random.default_rng(size)
    rings = 300
    corners = rng.uniform(-1.0, 1.0, (rings, 4, 3))
    return (vec3s(rng.uniform(-1.5, 1.5, (size, 3)), gpu), ints(np.zeros(size, np.int32), gpu),
            floats(np.full(size, NO_POINT_CORE), gpu), vec3s(corners, gpu),
            floats(rng.standard_normal(rings), gpu),
            wp.array(np.full((rings, 4), 0.01, np.float32), dtype=wp.vec4, device=gpu),
            ints(np.ones(rings, np.int32), gpu), rings)


@pytest.mark.gpu
@pytest.mark.parametrize("points", ["boat", 3000])
def test_the_total_gives_the_bits_of_the_total_of_one_thread_for_each_point(gpu, points):
    # The totals load the partial sums of a point in one block and add them in the order of
    # the chunks (kernel joining task 2). The oracle is the total of 462874c, on the partial
    # sums that `launch_induced` left: with each point, with a list of points (a part of the
    # points, in a mixed order), and with the image. The bits must be the same.
    arguments = boat_wake_sum(gpu) if points == "boat" else many_points_sum(gpu, points)
    size = arguments[0].shape[0]
    assert (size > TOTAL_BLOCKS) == (points != "boat")
    rng = np.random.default_rng(7)
    listed = rng.permutation(np.flatnonzero(rng.random(size) < 0.6)).astype(np.int32)
    index = ints(np.concatenate((listed, np.zeros(size - len(listed), np.int32))), gpu)
    count = ints([len(listed)], gpu)
    down = rng.standard_normal(3)
    pose = floats(np.concatenate(([0.3], down / np.linalg.norm(down))), gpu)
    start = rng.standard_normal((size, 3))
    for image in (None, pose):
        for active_index, active_count in ((None, None), (index, count)):
            found = vec3s(start, gpu)
            partial = partial_sums(size, gpu)
            launch_induced(*arguments, out=found, partial=partial, device=gpu,
                           active_index=active_index, active_count=active_count, image=image)
            oracle = vec3s(start, gpu)
            if image is None:
                wp.launch(old_induced_total, dim=size, device=gpu,
                          inputs=[partial, active_index, active_count], outputs=[oracle])
            else:
                wp.launch(old_image_total, dim=size, device=gpu,
                          inputs=[partial, active_index, active_count, image],
                          outputs=[oracle])
            written = found.numpy() != start.astype(np.float32)
            if active_index is not None:
                assert not written[np.setdiff1d(np.arange(size), listed)].any()
            assert written[listed if active_index is not None else slice(None)].any(axis=1).all()
            assert found.numpy().tobytes() == oracle.numpy().tobytes()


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


@wp.kernel
def one_segment(
    p: wp.array(dtype=wp.vec3),  # pyright: ignore[reportInvalidTypeForm]
    a: wp.array(dtype=wp.vec3),  # pyright: ignore[reportInvalidTypeForm]
    b: wp.array(dtype=wp.vec3),  # pyright: ignore[reportInvalidTypeForm]
    out: wp.array(dtype=wp.vec3),  # pyright: ignore[reportInvalidTypeForm]
):
    i = wp.tid()
    out[i] = segment_scaled(p[i], a[i], b[i], 0.0) / FOUR_PI


@pytest.mark.gpu
@pytest.mark.parametrize("length_m", [0.005, 0.03, 0.3])
@pytest.mark.parametrize("kink_rad", [3e-4, 1e-3])
def test_a_point_near_the_extension_of_a_segment(gpu, length_m, kink_rad):
    # The middle of the next segment on a node line with a small kink: the foot of the point is
    # on the extension of the segment, and r1 / |r1| and r2 / |r2| are almost equal. The inputs
    # are fp32 values for the two laws, so the test is of the arithmetic of `segment_scaled`.
    rng = np.random.default_rng(7)
    count = 64
    origin = rng.uniform(-0.5, 0.5, (count, 3))
    e = rng.normal(size=(count, 3))
    e /= np.linalg.norm(e, axis=1)[:, None]
    q = rng.normal(size=(count, 3))
    q -= np.sum(q * e, axis=1)[:, None] * e
    q /= np.linalg.norm(q, axis=1)[:, None]
    a = origin
    b = origin + length_m * e
    p = b + 0.5 * length_m * (np.cos(kink_rad) * e + np.sin(kink_rad) * q)
    a, b, p = (x.astype(np.float32).astype(np.float64) for x in (a, b, p))
    out = wp.zeros(count, dtype=wp.vec3, device=gpu)
    wp.launch(one_segment, dim=count, device=gpu,
              inputs=[vec3s(p, gpu), vec3s(a, gpu), vec3s(b, gpu)], outputs=[out])
    device = out.numpy()
    reference = np.array([segment_velocity(p[i:i + 1], a[i:i + 1], b[i:i + 1])[0, 0]
                          for i in range(count)])
    assert np.all(np.any(device != 0.0, axis=1))  # above the cut-off: the pairs are kept
    # The band on the scale of the segment, 1 / (4 pi L): the value at a distance L. The true
    # values here are 3e-4 to 1e-3 of it; their fp32 cross product `r1 x r2` of two near
    # parallel vectors has a relative error of about 1e-7 / sine, which no form removes.
    scale = 1.0 / (4.0 * np.pi * length_m)
    assert np.max(np.abs(device - reference)) <= KERNEL_BAND * scale


@pytest.mark.parametrize("name", CRAFT)
def test_the_own_segments_of_a_bound_segment_are_on_its_line(name):
    # Ruling P9, in fp64 on the layout: the two ring segments of the table are on the line of
    # bound segment m (the distance of its middle is round-off, its foot between the ends), and
    # no other segment of those two rings is.
    _, _, lay, _ = craft(name)
    own_ring, own_side = own_segments(lay)
    middle = 0.5 * (lay.seg_start + lay.seg_end)
    length = np.linalg.norm(lay.seg_end - lay.seg_start, axis=1)
    assert np.array_equal(own_ring[:, 0], lay.seg_plus)
    assert np.array_equal(own_ring[:, 1], np.where(lay.seg_minus >= 0, lay.seg_minus, -1))
    assert np.array_equal(own_side[:, 1] < 0, lay.seg_minus < 0)
    for n in range(2):
        rows = np.flatnonzero(own_ring[:, n] >= 0)
        ring = lay.corners[own_ring[rows, n]]
        for k in range(4):
            a, b = ring[:, k], ring[:, (k + 1) % 4]
            r0 = b - a
            r1 = middle[rows] - a
            distance = np.linalg.norm(np.cross(r1, r0), axis=1) / np.linalg.norm(r0, axis=1)
            t = np.sum(r1 * r0, axis=1) / np.sum(r0 * r0, axis=1)
            mine = own_side[rows, n] == k
            assert np.all(distance[mine] <= 1e-12 * length[rows][mine]), (n, k)
            assert np.all((t[mine] > 0.0) & (t[mine] < 1.0)), (n, k)
            assert np.all(distance[~mine] > 1e-3 * length[rows][~mine]), (n, k)


@pytest.mark.gpu
def test_the_own_segment_of_a_point_far_from_the_origin(gpu):
    # Ruling P9 (the probe B of the review): 64 pairs of rings at |x| = 4 m that share a segment
    # of 3 mm, and the fp32 middle of each shared segment as a point. The fp32 middle is off the
    # line by its round-off (a sine up to about 3.5 ulp(4 m) / 3 mm = 2.8e-4, above
    # CUTOFF_SINE). The reference at the exact middle cuts the shared segment off; on the
    # device, the own indices leave it out. The oracle is the reference law at the fp32 middle
    # with the two own segments left out by their index.
    rng = np.random.default_rng(11)
    pairs, length_m = 64, 0.003
    centre = rng.normal(size=(pairs, 3))
    centre *= 4.0 / np.linalg.norm(centre, axis=1)[:, None]
    e = rng.normal(size=(pairs, 3))
    e /= np.linalg.norm(e, axis=1)[:, None]
    q = rng.normal(size=(pairs, 3))
    q -= np.sum(q * e, axis=1)[:, None] * e
    q /= np.linalg.norm(q, axis=1)[:, None]
    a, b = centre, centre + length_m * e
    width = length_m * q
    # Ring 2 m: segment 0 runs a -> b; ring 2 m + 1: segment 0 runs b -> a (the shared line).
    rings = np.empty((2 * pairs, 4, 3))
    rings[0::2] = np.stack((a, b, b + width, a + width), axis=1)
    rings[1::2] = np.stack((b, a, a - width, b - width), axis=1)
    rings = rings.astype(np.float32).astype(np.float64)
    gamma = np.tile([1.0, 0.4], pairs)
    a32, b32 = rings[0::2, 0].astype(np.float32), rings[0::2, 1].astype(np.float32)
    middle = ((a32 + b32) * np.float32(0.5)).astype(np.float64)
    exact = 0.5 * (rings[0::2, 0] + rings[0::2, 1])
    # The reference cuts the shared segment off at its exact middle.
    assert not np.any(segment_velocity(exact, rings[0::2, 0], rings[0::2, 1])[
        np.arange(pairs), np.arange(pairs)])
    own_ring = np.stack((2 * np.arange(pairs), 2 * np.arange(pairs) + 1), axis=1)
    own_side = np.zeros((pairs, 2), dtype=np.int64)
    # The oracle: each ring segment at each point, the own segments left out, summed.
    terms = segment_velocity(middle, rings.reshape(-1, 3),
                             np.roll(rings, -1, axis=1).reshape(-1, 3)).reshape(
        pairs, 2 * pairs, 4, 3)
    for n in range(2):
        terms[np.arange(pairs), own_ring[:, n], own_side[:, n]] = 0.0
    oracle = np.einsum("pqkx,q->px", terms, gamma)
    parts = np.zeros(pairs, dtype=np.int32)
    ring_parts = np.zeros(2 * pairs, dtype=np.int32)
    with_own = run_induced(gpu, middle, parts, rings, gamma, ring_parts,
                           own=(own_ring, own_side))
    without = run_induced(gpu, middle, parts, rings, gamma, ring_parts)
    assert np.all(np.isfinite(with_own))
    assert band_error(with_own, oracle) <= KERNEL_BAND
    # Without the own indices the sine guard keeps some of the shared segments: the mechanism
    # of the test.
    assert band_error(without, oracle) > KERNEL_BAND
