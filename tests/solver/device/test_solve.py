# tests/solver/device/test_solve.py
import functools

import numpy as np
import pytest
import warp as wp

from hydrosandbox.solver.device.compare import KERNEL_BAND, RESIDUAL_BAND, band_error
from hydrosandbox.solver.device.solve import (
    ITERATIONS,
    Solver,
    group_inverse,
    launch_solve,
    make_solver,
)

from .cases import CRAFT, craft, harsh_run, layout_and_settings, reference_states, rest_matrix


@functools.cache
def preconditioner(name: str) -> np.ndarray:
    """`group_inverse` of the craft `name` at the reference speed of its mesh plan."""
    _, mesh, lay, settings = craft(name)
    return group_inverse(lay, settings, mesh.plan.reference_speed_ms)


def solver_of(gpu, name: str) -> Solver:
    """A new solver of the craft `name` with the group inverse at the reference speed."""
    return make_solver(preconditioner(name), gpu)


def device_floats(gpu, values: np.ndarray) -> wp.array:
    """A new fp32 device array (1 or 2 axes) of the fp64 `values` (cast last)."""
    return wp.array(np.asarray(values, dtype=np.float32), dtype=wp.float32, device=gpu)


def run_solve(gpu, solver: Solver, matrix: np.ndarray, right: np.ndarray,
              start: np.ndarray) -> np.ndarray:
    """`launch_solve` of the fp64 system `matrix`, `right` from `start`, cast to fp32 and sent
    to the device; the circulation `solver.x` (R,) fp32."""
    launch_solve(solver, device_floats(gpu, matrix), device_floats(gpu, right),
                 device_floats(gpu, start), gpu)
    return solver.x.numpy()


def residual_of(solver: Solver) -> float:
    return float(solver.residual.numpy()[0])


@pytest.mark.gpu
@pytest.mark.parametrize("name", CRAFT)
@pytest.mark.parametrize("state", ["manoeuvre", "stop"])
def test_the_solve_gives_the_circulation_of_the_reference(gpu, name, state):
    case = reference_states(name)[state]
    solver = solver_of(gpu, name)
    gamma = run_solve(gpu, solver, case.matrix, case.right, case.last_gamma)
    assert band_error(gamma, case.gamma) <= KERNEL_BAND
    assert residual_of(solver) <= RESIDUAL_BAND


@pytest.mark.gpu
@pytest.mark.parametrize("name", ["boat", "minipoc"])
def test_the_solve_holds_the_band_over_the_harsh_run(gpu, name):
    # Each step starts from the circulation of the step before on the device (`solver.x`: the
    # warm start of a march).
    systems = harsh_run(name)
    solver = solver_of(gpu, name)
    rings = solver.rings
    matrix = wp.zeros((rings, rings), dtype=wp.float32, device=gpu)
    right = wp.zeros(rings, dtype=wp.float32, device=gpu)
    errors, residuals = [], []
    for system in systems:
        matrix.assign(np.asarray(system.matrix, dtype=np.float32))
        right.assign(np.asarray(system.right, dtype=np.float32))
        launch_solve(solver, matrix, right, solver.x, gpu)
        errors.append(band_error(solver.x, system.gamma))
        residuals.append(residual_of(solver))
    worst_error, worst_residual = int(np.argmax(errors)), int(np.argmax(residuals))
    assert errors[worst_error] <= KERNEL_BAND, (worst_error, errors[worst_error])
    assert residuals[worst_residual] <= RESIDUAL_BAND, (worst_residual, residuals[worst_residual])
    # The run has the stop of design 19.27 (nu[0] = 0 after 10 m/s and 6 m/s).
    assert any(s.surge == 0.0 for s in systems[90:96])


@pytest.mark.gpu
def test_two_runs_give_the_same_bits(gpu):
    case = reference_states("minipoc")["stop"]
    solver = solver_of(gpu, "minipoc")
    first = run_solve(gpu, solver, case.matrix, case.right, case.last_gamma)
    first_residual = solver.residual.numpy()
    second = run_solve(gpu, solver, case.matrix, case.right, case.last_gamma)
    assert np.array_equal(first, second)
    assert np.array_equal(first_residual, solver.residual.numpy())


@pytest.mark.gpu
def test_the_launches_capture_in_one_graph(gpu):
    # Ruling P1: no allocation, no read of a device value and no host branch on one.
    case = reference_states("boat")["stop"]
    solver = solver_of(gpu, "boat")
    matrix, right = device_floats(gpu, case.matrix), device_floats(gpu, case.right)
    start = device_floats(gpu, case.last_gamma)
    launch_solve(solver, matrix, right, start, gpu)
    expected = (solver.x.numpy(), solver.residual.numpy())
    solver.x.zero_()
    solver.residual.zero_()
    with wp.ScopedCapture(device=gpu) as capture:
        launch_solve(solver, matrix, right, start, gpu)
    assert capture.graph is not None
    wp.capture_launch(capture.graph)
    wp.synchronize_device(gpu)
    assert np.array_equal(solver.x.numpy(), expected[0])
    assert np.array_equal(solver.residual.numpy(), expected[1])


@pytest.mark.gpu
def test_a_right_side_of_zero_gives_zero_and_no_nan(gpu):
    # All denominators of the iteration are 0: each scalar is 0 by the guards in the kernels.
    case = reference_states("boat")["manoeuvre"]
    solver = solver_of(gpu, "boat")
    rings = solver.rings
    x = run_solve(gpu, solver, case.matrix, np.zeros(rings), np.zeros(rings))
    assert np.all(x == 0.0)
    assert residual_of(solver) == 0.0
    assert np.all(np.isfinite(solver.scalars.numpy()))
    for work in (solver.r, solver.shadow, solver.p, solver.v, solver.y, solver.s, solver.z,
                 solver.t):
        assert np.all(np.isfinite(work.numpy()))


@pytest.mark.gpu
def test_a_preconditioner_of_zero_keeps_the_start_and_gives_its_residual(gpu):
    # With M = 0: y, v, z and t are 0, so alpha and omega are 0 (zero denominators) and x stays
    # the start; the residual is that of the start, |b - A x0| / |b|.
    case = reference_states("minipoc")["manoeuvre"]
    rings = case.right.shape[0]
    solver = make_solver(np.zeros((rings, rings)), gpu)
    start = np.asarray(case.last_gamma, dtype=np.float32)
    x = run_solve(gpu, solver, case.matrix, case.right, start)
    assert np.array_equal(x, start)
    matrix = np.asarray(case.matrix, dtype=np.float32).astype(np.float64)
    right = np.asarray(case.right, dtype=np.float32).astype(np.float64)
    expected = np.linalg.norm(right - matrix @ start) / np.linalg.norm(right)
    assert expected > 1e-3  # the start is not the solution
    assert abs(residual_of(solver) - expected) <= 1e-5 * expected


def test_the_group_inverse_is_block_diagonal_and_inverts_each_block():
    lay, settings = layout_and_settings("minipoc")
    m = group_inverse(lay, settings, 6.0)
    reference_matrix = rest_matrix(lay, settings, 6.0)
    assert len(lay.group_frames) == 3
    for g in range(len(lay.group_frames)):
        own = lay.ring_group == g
        assert np.all(m[np.ix_(own, ~own)] == 0.0)
        assert np.allclose(m[np.ix_(own, own)] @ reference_matrix[np.ix_(own, own)],
                           np.eye(own.sum()), atol=1e-10)


def test_the_group_inverse_of_one_group_is_the_inverse_of_the_matrix():
    lay, settings = layout_and_settings("t_ahead_4412")
    assert len(lay.group_frames) == 1
    m = group_inverse(lay, settings, 6.0)
    assert np.allclose(m @ rest_matrix(lay, settings, 6.0), np.eye(len(lay.ring_part)),
                       atol=1e-10)


def test_the_iteration_count_is_that_of_the_design():
    assert ITERATIONS == 5
