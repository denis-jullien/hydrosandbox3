# tests/solver/device/test_solve.py
# pyright: reportInvalidTypeForm=false
# The kernels of the old solve (the oracle below) take their array types as calls.
import functools
import importlib
import importlib.util
import sys
from pathlib import Path

import numpy as np
import pytest
import warp as wp

from hydrosandbox.sim.simulator import STRAIGHT_WAKE_SPANS, largest_span_m
from hydrosandbox.solver.device._solve_kernels import (
    ALPHA,
    BETA,
    BLOCK,
    DONE,
    OMEGA,
    RHO,
    solve_block,
)
from hydrosandbox.solver.device.compare import KERNEL_BAND, RESIDUAL_BAND, band_error
from hydrosandbox.solver.device.solve import (
    ITERATIONS,
    TOLERANCE,
    Solver,
    launch_solve,
    make_solver,
    part_inverse,
    steady_inverse,
)

from .cases import CRAFT, craft, layout_and_settings, reference_states, rest_matrix
from .test_captive import CAPTIVE, angles_of, nu_of, steady_system

solve_kernels = importlib.import_module("hydrosandbox.solver.device._solve_kernels")
solve_module = importlib.import_module("hydrosandbox.solver.device.solve")

OLD_BAND = 1e-4
"""The one-kernel solve against the launches of before (kernel joining, lever A1): the band of
19.40 item 3 for the flow, 1e-4 of the largest value."""

# The oracle: the launches of the solve before kernel joining (main df1b94c,
# `solver/device/_solve_kernels.py`), 3 + 10 ITERATIONS launches. Each sum is in the order of
# the rows (a row in one thread; a scalar product in one thread).


@wp.kernel
def old_first_residual(
    matrix: wp.array2d(dtype=wp.float32),
    right: wp.array(dtype=wp.float32),
    start: wp.array(dtype=wp.float32),
    x: wp.array(dtype=wp.float32),
    r: wp.array(dtype=wp.float32),
    shadow: wp.array(dtype=wp.float32),
    p: wp.array(dtype=wp.float32),
    v: wp.array(dtype=wp.float32),
    scalars: wp.array(dtype=wp.float32),
):
    """Step 1: `x = start`, `r = b - A x`, the shadow vector `r0 = r`, `p = v = 0`,
    `rho = alpha = omega = 1`. `start` can be `x` (each thread writes the value it reads)."""
    i = wp.tid()
    total = wp.float32(0.0)
    for j in range(matrix.shape[1]):
        total = total + matrix[i, j] * start[j]
    residual = right[i] - total
    x[i] = start[i]
    r[i] = residual
    shadow[i] = residual
    p[i] = 0.0
    v[i] = 0.0
    if i == 0:
        scalars[RHO] = 1.0
        scalars[ALPHA] = 1.0
        scalars[OMEGA] = 1.0
        scalars[BETA] = 0.0


@wp.kernel
def old_product(
    matrix: wp.array2d(dtype=wp.float32),
    vector: wp.array(dtype=wp.float32),
    out: wp.array(dtype=wp.float32),
):
    """`out = matrix @ vector`."""
    i = wp.tid()
    total = wp.float32(0.0)
    for j in range(matrix.shape[1]):
        total = total + matrix[i, j] * vector[j]
    out[i] = total


@wp.kernel
def old_rho_beta(
    shadow: wp.array(dtype=wp.float32),
    r: wp.array(dtype=wp.float32),
    scalars: wp.array(dtype=wp.float32),
):
    """One thread. `rho_k = r0 . r`; step 2b: `beta = (rho_k / rho_k-1) (alpha / omega)`, 0
    when `rho_k-1` or `omega` is 0. Then `scalars[RHO] = rho_k`."""
    rho = wp.float32(0.0)
    for j in range(r.shape[0]):
        rho = rho + shadow[j] * r[j]
    last = scalars[RHO]
    omega = scalars[OMEGA]
    beta = wp.float32(0.0)
    if last != 0.0 and omega != 0.0:
        beta = (rho / last) * (scalars[ALPHA] / omega)
    scalars[BETA] = beta
    scalars[RHO] = rho


@wp.kernel
def old_direction(
    r: wp.array(dtype=wp.float32),
    v: wp.array(dtype=wp.float32),
    scalars: wp.array(dtype=wp.float32),
    p: wp.array(dtype=wp.float32),
):
    """Step 2c: `p = r + beta (p - omega v)`."""
    i = wp.tid()
    p[i] = r[i] + scalars[BETA] * (p[i] - scalars[OMEGA] * v[i])


@wp.kernel
def old_alpha_of(
    shadow: wp.array(dtype=wp.float32),
    v: wp.array(dtype=wp.float32),
    scalars: wp.array(dtype=wp.float32),
):
    """One thread. Step 2e: `alpha = rho / (r0 . v)`, 0 when `r0 . v` is 0."""
    total = wp.float32(0.0)
    for j in range(v.shape[0]):
        total = total + shadow[j] * v[j]
    alpha = wp.float32(0.0)
    if total != 0.0:
        alpha = scalars[RHO] / total
    scalars[ALPHA] = alpha


@wp.kernel
def old_half_step(
    r: wp.array(dtype=wp.float32),
    v: wp.array(dtype=wp.float32),
    scalars: wp.array(dtype=wp.float32),
    s: wp.array(dtype=wp.float32),
):
    """Step 2f: `s = r - alpha v`."""
    i = wp.tid()
    s[i] = r[i] - scalars[ALPHA] * v[i]


@wp.kernel
def old_omega_of(
    t: wp.array(dtype=wp.float32),
    s: wp.array(dtype=wp.float32),
    scalars: wp.array(dtype=wp.float32),
):
    """One thread. Step 2g: `omega = (t . s) / (t . t)`, 0 when `t . t` is 0. The two sums are
    made in the same loop, each in the order of the rows."""
    ts = wp.float32(0.0)
    tt = wp.float32(0.0)
    for j in range(t.shape[0]):
        ts = ts + t[j] * s[j]
        tt = tt + t[j] * t[j]
    omega = wp.float32(0.0)
    if tt != 0.0:
        omega = ts / tt
    scalars[OMEGA] = omega


@wp.kernel
def old_update(
    y: wp.array(dtype=wp.float32),
    z: wp.array(dtype=wp.float32),
    s: wp.array(dtype=wp.float32),
    t: wp.array(dtype=wp.float32),
    scalars: wp.array(dtype=wp.float32),
    x: wp.array(dtype=wp.float32),
    r: wp.array(dtype=wp.float32),
):
    """Steps 2h and 2i with the right preconditioner: `x = x + alpha y + omega z` (`y = M p`,
    `z = M s`), `r = s - omega t`."""
    i = wp.tid()
    omega = scalars[OMEGA]
    x[i] = x[i] + scalars[ALPHA] * y[i] + omega * z[i]
    r[i] = s[i] - omega * t[i]


@wp.kernel
def old_final_residual(
    matrix: wp.array2d(dtype=wp.float32),
    right: wp.array(dtype=wp.float32),
    x: wp.array(dtype=wp.float32),
    r: wp.array(dtype=wp.float32),
):
    """The true residual after the last iteration: `r = b - A x`."""
    i = wp.tid()
    total = wp.float32(0.0)
    for j in range(matrix.shape[1]):
        total = total + matrix[i, j] * x[j]
    r[i] = right[i] - total


@wp.kernel
def old_residual_norm(
    r: wp.array(dtype=wp.float32),
    right: wp.array(dtype=wp.float32),
    residual: wp.array(dtype=wp.float32),
):
    """One thread. `residual[0] = |r| / |b|` (2-norms), 0 when `|b|` is 0."""
    rr = wp.float32(0.0)
    bb = wp.float32(0.0)
    for j in range(r.shape[0]):
        rr = rr + r[j] * r[j]
        bb = bb + right[j] * right[j]
    value = wp.float32(0.0)
    if bb != 0.0:
        value = wp.sqrt(rr) / wp.sqrt(bb)
    residual[0] = value


def old_launch_solve(solver: Solver, matrix: wp.array, right: wp.array, start: wp.array,
                     device, iterations: int = ITERATIONS) -> None:
    """The `launch_solve` of before kernel joining, on the arrays of `solver`, with
    `iterations` iterations."""
    rings = solver.rings
    m, sc = solver.preconditioner, solver.scalars
    r, shadow, p, v = solver.r, solver.shadow, solver.p, solver.v
    y, s, z, t, x = solver.y, solver.s, solver.z, solver.t, solver.x
    wp.launch(old_first_residual, dim=rings, device=device, inputs=[matrix, right, start],
              outputs=[x, r, shadow, p, v, sc])
    for _ in range(iterations):
        wp.launch(old_rho_beta, dim=1, device=device, inputs=[shadow, r], outputs=[sc])
        wp.launch(old_direction, dim=rings, device=device, inputs=[r, v, sc], outputs=[p])
        wp.launch(old_product, dim=rings, device=device, inputs=[m, p], outputs=[y])
        wp.launch(old_product, dim=rings, device=device, inputs=[matrix, y], outputs=[v])
        wp.launch(old_alpha_of, dim=1, device=device, inputs=[shadow, v], outputs=[sc])
        wp.launch(old_half_step, dim=rings, device=device, inputs=[r, v, sc], outputs=[s])
        wp.launch(old_product, dim=rings, device=device, inputs=[m, s], outputs=[z])
        wp.launch(old_product, dim=rings, device=device, inputs=[matrix, z], outputs=[t])
        wp.launch(old_omega_of, dim=1, device=device, inputs=[t, s], outputs=[sc])
        wp.launch(old_update, dim=rings, device=device, inputs=[y, z, s, t, sc], outputs=[x, r])
    wp.launch(old_final_residual, dim=rings, device=device, inputs=[matrix, right, x],
              outputs=[r])
    wp.launch(old_residual_norm, dim=1, device=device, inputs=[r, right],
              outputs=[solver.residual])


@functools.cache
def preconditioner(name: str) -> np.ndarray:
    """`part_inverse` of the craft `name` at the reference speed of its solve."""
    _, mesh, lay, settings = craft(name)
    return part_inverse(lay, settings, mesh.solve.reference_speed_ms)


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


def test_the_part_inverse_is_block_diagonal_and_inverts_each_block():
    lay, settings = layout_and_settings("minipoc")
    m = part_inverse(lay, settings, 6.0)
    reference_matrix = rest_matrix(lay, settings, 6.0)
    assert len(lay.part_names) > len(lay.group_frames) == 3
    for g in range(len(lay.part_names)):
        own = lay.ring_part == g
        assert np.all(m[np.ix_(own, ~own)] == 0.0)
        assert np.allclose(m[np.ix_(own, own)] @ reference_matrix[np.ix_(own, own)],
                           np.eye(own.sum()), atol=1e-10)


def test_a_part_block_that_cannot_be_inverted_is_the_identity(monkeypatch):
    # Final fix wave, item 5: a block of the part inverse that `numpy.linalg.inv` refuses, or
    # whose inverse is not finite in fp32, is the identity (as the captive inverse); the other
    # blocks keep their bits. Part 1 of the MiniPOC gets a value that is not a number.
    from hydrosandbox.solver.device import solve

    lay, settings = layout_and_settings("minipoc")
    want = part_inverse(lay, settings, 6.0)
    real = solve.assemble
    blocks = [np.flatnonzero(lay.ring_part == g) for g in range(len(lay.part_names))]

    def broken(*args, **kwargs):
        matrix = real(*args, **kwargs)
        matrix[blocks[1][0], blocks[1][0]] = np.nan
        return matrix

    monkeypatch.setattr(solve, "assemble", broken)
    found = part_inverse(lay, settings, 6.0)
    assert np.array_equal(found[np.ix_(blocks[1], blocks[1])], np.eye(len(blocks[1])))
    for g in {*range(len(blocks))} - {1}:
        own = blocks[g]
        assert np.array_equal(found[np.ix_(own, own)], want[np.ix_(own, own)])
    assert solve.finite_inverse(np.zeros((2, 2))) is None
    assert solve.finite_inverse(np.diag([1e-300, 1.0])) is None     # 1e300 is not an fp32
    made = solve.finite_inverse(np.diag([2.0, 4.0]))
    assert made is not None and np.array_equal(made, np.diag([0.5, 0.25]))


def test_the_iteration_count_is_that_of_the_design():
    assert ITERATIONS == 8


def both_solves(gpu, preconditioner: np.ndarray, matrix: np.ndarray, right: np.ndarray,
                start: np.ndarray) -> tuple[Solver, Solver]:
    """The new solve and the old solve (`old_launch_solve`) of one fp64 system, each on a new
    solver with `preconditioner`: (new, old)."""
    new, old = make_solver(preconditioner, gpu), make_solver(preconditioner, gpu)
    device_matrix, device_right = device_floats(gpu, matrix), device_floats(gpu, right)
    device_start = device_floats(gpu, start)
    launch_solve(new, device_matrix, device_right, device_start, gpu)
    old_launch_solve(old, device_matrix, device_right, device_start, gpu)
    return new, old


def assert_in_the_band_of_the_old_solve(new: Solver, old: Solver, label: str) -> None:
    """The circulation in `OLD_BAND` of that of the old solve, and the residual in
    `RESIDUAL_BAND` where the old residual is in it. (After convergence the residual and the
    scalars of the last iteration are rounding values: they are not compared.)"""
    error = band_error(new.x, old.x.numpy())
    print(f"{label}: circulation {error:.1e} of the largest value; residual "
          f"{residual_of(new):.1e} (old {residual_of(old):.1e})")
    assert error <= OLD_BAND
    if residual_of(old) <= RESIDUAL_BAND:
        assert residual_of(new) <= RESIDUAL_BAND
    assert np.all(np.isfinite(new.scalars.numpy()))


@pytest.mark.gpu
@pytest.mark.parametrize("name", ["boat", "minipoc"])
@pytest.mark.parametrize("state", ["manoeuvre", "stop"])
def test_the_one_kernel_solve_is_in_the_band_of_the_old_solve(gpu, name, state):
    case = reference_states(name)[state]
    new, old = both_solves(gpu, preconditioner(name), case.matrix, case.right, case.last_gamma)
    assert residual_of(old) <= RESIDUAL_BAND
    assert_in_the_band_of_the_old_solve(new, old, f"{name} {state}")


@pytest.mark.gpu
@pytest.mark.parametrize("name", ["boat leeway 10 deg joints 15 deg", "minipoc"])
def test_the_captive_solve_from_zero_is_in_the_band_of_the_old_solve(gpu, name):
    # Review focus 2: the captive solve (from zero, `steady_inverse`) uses the same kernel.
    case = CAPTIVE[name]
    _, _, lay, settings = craft(case.craft)
    matrix, right = steady_system(lay, settings, nu_of(case), angles_of(case))
    inverse = steady_inverse(lay, settings, STRAIGHT_WAKE_SPANS * largest_span_m(lay))
    new, old = both_solves(gpu, inverse, matrix, right, np.zeros(right.shape[0]))
    assert_in_the_band_of_the_old_solve(new, old, f"captive {name}")


def size_system(rings: int) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """A system of `rings` rows with the form of a step (fp64): a matrix with a strong
    diagonal, the inverse of its blocks of 64 rows as the preconditioner, a right side and a
    start near the solution. (matrix, preconditioner, right, start)."""
    rng = np.random.default_rng(rings)
    matrix = rng.standard_normal((rings, rings)) / np.sqrt(rings) + 4.0 * np.eye(rings)
    inverse = np.zeros_like(matrix)
    for first in range(0, rings, 64):
        own = slice(first, min(first + 64, rings))
        inverse[own, own] = np.linalg.inv(matrix[own, own])
    gamma = rng.standard_normal(rings)
    return matrix, inverse, matrix @ gamma, gamma + 0.1 * rng.standard_normal(rings)


@pytest.mark.gpu
@pytest.mark.parametrize("rings", [1, 33, 195, 270, 312, 1100])
def test_a_system_of_each_size_is_in_the_band_of_the_old_solve(gpu, rings):
    # Review focus 4: the one block works for each R. 195 is the kitefoil, 312 the POC (the
    # largest craft of vessels/); 1100 is more rows than the threads of the block. With 1 and
    # 270 the lanes of a warp do not all make the same count of loops before their sum.
    matrix, inverse, right, start = size_system(rings)
    new, old = both_solves(gpu, inverse, matrix, right, start)
    assert_in_the_band_of_the_old_solve(new, old, f"R {rings}")
    again = make_solver(inverse, gpu)
    run_solve(gpu, again, matrix, right, start)
    assert np.array_equal(again.x.numpy(), new.x.numpy())
    assert np.array_equal(again.residual.numpy(), new.residual.numpy())


@pytest.mark.gpu
@pytest.mark.parametrize("name", ["boat", "minipoc"])
def test_a_start_that_is_the_circulation_of_the_solver_gives_the_bits_of_a_separate_start(
        gpu, name):
    # The march (`step.py`) and the captive run again (`captive.launch_captive_again`) give
    # `solver.x` as `start`: the product `A start` ends before the first write of `x`.
    case = reference_states(name)["manoeuvre"]
    separate, old = both_solves(gpu, preconditioner(name), case.matrix, case.right,
                                case.last_gamma)
    same = make_solver(preconditioner(name), gpu)
    same.x.assign(np.asarray(case.last_gamma, dtype=np.float32))
    launch_solve(same, device_floats(gpu, case.matrix), device_floats(gpu, case.right), same.x,
                 gpu)
    assert np.array_equal(same.x.numpy(), separate.x.numpy())
    assert np.array_equal(same.residual.numpy(), separate.residual.numpy())
    assert_in_the_band_of_the_old_solve(same, old, f"{name} start = x")


@pytest.mark.gpu
@pytest.mark.parametrize("name", ["boat", "minipoc"])
def test_one_iteration_of_the_kernel_is_the_twin_of_one_old_iteration(gpu, name):
    # After one iteration the scalars are not rounding values: rho, alpha, omega and beta, the
    # circulation and the residual vector (on the scale of b) are each in KERNEL_BAND of the old
    # launches. A fault
    # in one scalar (for example beta times 1.0001) is outside it.
    case = reference_states(name)["manoeuvre"]
    new, old = make_solver(preconditioner(name), gpu), make_solver(preconditioner(name), gpu)
    matrix, right = device_floats(gpu, case.matrix), device_floats(gpu, case.right)
    start = device_floats(gpu, case.last_gamma)
    wp.launch(solve_block, dim=BLOCK, block_dim=BLOCK, device=gpu,
              inputs=[matrix, new.preconditioner, right, start, 1, 0.0],
              outputs=[new.x, new.r, new.shadow, new.p, new.v, new.y, new.s, new.z, new.t,
                       new.scalars, new.residual])
    old_launch_solve(old, matrix, right, start, gpu, iterations=1)
    found, want = new.scalars.numpy(), old.scalars.numpy()
    errors = {name: abs(float(found[index]) - float(want[index])) / abs(float(want[index]))
              for name, index in (("rho", RHO), ("alpha", ALPHA), ("omega", OMEGA),
                                  ("beta", BETA))}
    errors["x"] = band_error(new.x, old.x.numpy())
    # r is b - A x after the last iteration: a small difference of large terms, so its rounding
    # is measured on the scale of b.
    errors["r"] = float(np.abs(new.r.numpy() - old.r.numpy()).max()
                        / np.abs(case.right).max())
    print(f"{name} one iteration: " + ", ".join(f"{k} {v:.1e}" for k, v in errors.items()))
    assert all(want[index] != 0.0 for index in (RHO, ALPHA, OMEGA, BETA))
    assert max(errors.values()) <= KERNEL_BAND, errors


@pytest.mark.gpu
def test_the_iterations_stop_at_the_tolerance(gpu):
    # Step 2 of the source: an iteration starts only when `|r| > TOLERANCE |b|`.
    case = reference_states("minipoc")["manoeuvre"]
    matrix, right = device_floats(gpu, case.matrix), device_floats(gpu, case.right)
    start = device_floats(gpu, case.last_gamma)
    size = np.linalg.norm(case.right)

    def after(limit: int) -> tuple[Solver, int]:
        solver = make_solver(preconditioner("minipoc"), gpu)
        wp.launch(solve_block, dim=BLOCK, block_dim=BLOCK, device=gpu,
                  inputs=[matrix, solver.preconditioner, right, start, limit, TOLERANCE],
                  outputs=[solver.x, solver.r, solver.shadow, solver.p, solver.v, solver.y,
                           solver.s, solver.z, solver.t, solver.scalars, solver.residual])
        return solver, int(solver.scalars.numpy()[DONE])

    full, count = after(20)
    print(f"{count} iterations, residual {residual_of(full):.1e}")
    assert 1 <= count < ITERATIONS
    assert residual_of(full) <= 1e-6
    # One iteration fewer has a residual that is too large.
    before, fewer = after(count - 1)
    assert fewer == count - 1
    assert np.linalg.norm(before.r.numpy()) > TOLERANCE * size


@pytest.mark.gpu
def test_a_start_that_solves_the_system_stays(gpu):
    solver = make_solver(np.eye(3), gpu)
    gamma = np.array([1.0, -2.0, 4.0])
    found = run_solve(gpu, solver, 2.0 * np.eye(3), 2.0 * gamma, gamma)
    assert np.array_equal(found, gamma.astype(np.float32))
    assert solver.scalars.numpy()[DONE] == 0.0
    assert residual_of(solver) == 0.0


@pytest.mark.gpu
@pytest.mark.parametrize("value", [np.nan, np.inf, 1e30])
def test_a_right_side_with_no_finite_norm_gives_no_finite_solution(gpu, value):
    # The square of 1e30 is not a fp32 number. The stop test must not keep the start as the
    # result: the step finds its fault in gamma.
    solver = make_solver(np.eye(3), gpu)
    found = run_solve(gpu, solver, 2.0 * np.eye(3), np.array([1.0, value, 1.0]), np.ones(3))
    assert not np.isfinite(found).all()


def test_a_device_that_is_not_cuda_is_refused():
    solver = make_solver(np.eye(2), "cpu")
    values = wp.zeros(2, dtype=wp.float32, device="cpu")
    with pytest.raises(ValueError, match="not a CUDA device"):
        launch_solve(solver, wp.zeros((2, 2), dtype=wp.float32, device="cpu"), values, values,
                     "cpu")


SLOW_WARPS = '''
@wp.func_native("""
#if defined(__CUDA_ARCH__)
if (threadIdx.x >= 32) for (volatile int i = 0; i < 2000; ++i);
#endif
""")
def slow_warps():
    ...


'''
STOP_TEST = "        if wp.isfinite(enough) and warp_dot(r, r, lane) <= enough:\n"


@pytest.mark.gpu
def test_a_slow_warp_at_the_stop_test_gives_the_same_solve(gpu, monkeypatch, tmp_path):
    # Each warp reads `r` for the stop test on its own. A warp that left the loop wrote `r` while a
    # slow warp read it: that one went on, and the barriers of the block did not fit (2027-01-02, a
    # residual of 0.09 to 0.8 in about 1 of 1e6 solves). Here each warp but the first is slow.
    case = reference_states("boat")["stop"]
    solver = solver_of(gpu, "boat")
    expected = run_solve(gpu, solver, case.matrix, case.right, case.last_gamma)
    assert solver.scalars.numpy()[DONE] < ITERATIONS         # the stop test ends the loop
    residual = residual_of(solver)

    source = Path(solve_kernels.__file__).read_text()
    assert source.count(STOP_TEST) == 1 and source.count("@wp.kernel") == 1
    path = tmp_path / "slow_solve_kernels.py"
    path.write_text(source.replace("@wp.kernel", SLOW_WARPS + "@wp.kernel")
                    .replace(STOP_TEST, "        slow_warps()\n" + STOP_TEST))
    spec = importlib.util.spec_from_file_location(path.stem, path)
    assert spec is not None and spec.loader is not None
    slow = importlib.util.module_from_spec(spec)
    monkeypatch.setitem(sys.modules, path.stem, slow)
    spec.loader.exec_module(slow)
    monkeypatch.setattr(solve_module, "solve_block", slow.solve_block)
    for _ in range(20):
        found = run_solve(gpu, solver, case.matrix, case.right, case.last_gamma)
        assert residual_of(solver) == residual
        assert np.array_equal(found, expected)
