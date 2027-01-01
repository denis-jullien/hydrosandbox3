"""The solve of the linear system `A gamma = b` of one step on the device (design 19.27,
decision 5): Bi-CGSTAB (`kelley1995` §3.6, Algorithm 3.6.3) with at most `ITERATIONS`
iterations, to the relative residual `TOLERANCE`, from the circulation of the last step, with a
right preconditioner `M`
(`part_inverse`, made at build; with the image of the calm-water plane, made again at the
first step of a state at its pose, plan ruling P8 of stage 5; in a march the device makes the
blocks again on a dry-set change and on a missed band, `precond` and the `step` module
docstring). The kernels are in `_solve_kernels`.

A captive case (decision 11) uses the same solver, from zero, with another preconditioner:
`steady_inverse`, the inverse of the whole steady matrix (the straight wake in the columns of the
trailing-edge rings) at zero joint angles for a straight run, made at build.

The iteration, with the right preconditioner (the source iterates on `A M`; the unknown here is
the circulation itself):

1. `x = x0`, `r = b - A x`, `r0 = r`, `rho = alpha = omega = 1`, `p = v = 0`.
2. While `|r| > TOLERANCE |b|`, at most `ITERATIONS` times: `rho_k = r0 . r`;
   `beta = (rho_k / rho_k-1) (alpha / omega)`;
   `p = r + beta (p - omega v)`; `y = M p`, `v = A y`; `alpha = rho_k / (r0 . v)`;
   `s = r - alpha v`; `z = M s`, `t = A z`; `omega = (t . s) / (t . t)`;
   `x = x + alpha y + omega z`; `r = s - omega t`.
3. `residual = |b - A x| / |b|` (2-norms, one more product), 0 when `|b|` is 0.

Step 2 makes `rho_k` as the product `r0 . r`; the source makes it as `-omega r0 . t` at the end
of the iteration before. The two are equal in exact arithmetic (`r0 . s = 0` by the choice of
`alpha`); in fp32 `r0 . s` is not 0, and the form of the source gives a larger error (the boat
on the harsh run of 19.27, 5 iterations, fp32: 1.2e-5 against 5.0e-7; plan
2026-11-24-stage2b-warp-engine, task 5 report). The direct product is the form that the design
measured (`warp-recon/gpu_candidates.py`). Each iteration has four scalar products, as in the
source.

A denominator of zero (`rho_k-1` or `omega` in `beta`, `r0 . v` in `alpha`, `t . t` in `omega`)
gives a scalar of zero, by a branch in the kernel; the iteration then adds no value that is not
finite. Each sum has a fixed order, so a run gives the same bits again. `launch_solve` reads no
device value and makes no allocation: it can be in a captured graph.

The whole solve is one launch of one thread block (`_solve_kernels.solve_block`; kernel joining,
lever A1, design 2026-12-10): the 53 launches of before (3 + 10 `ITERATIONS`) were 522 us of
the S1 step (nsys). The order of the sums is not that of the launches of before; the result is
in the band of 19.40 item 3. The block works for each R (the loops of a thread go over the rows
in steps of the block): one streaming multiprocessor does the solve, so its time increases as
R squared.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

import numpy as np
import warp as wp
from numpy.typing import NDArray

from hydrosandbox._blas import blas_on_one_thread
from hydrosandbox.handles import Signal
from hydrosandbox.solver.device._solve_kernels import BLOCK, solve_block
from hydrosandbox.solver.layout import Layout
from hydrosandbox.solver.reference.cut import cut, dry_rows, wet_geometry
from hydrosandbox.solver.reference.image import image_matrix
from hydrosandbox.solver.reference.junction import junction_wake
from hydrosandbox.solver.reference.kernels import (
    add_patch,
    assemble,
    image_targets,
    ring_velocity,
)
from hydrosandbox.solver.reference.step import (
    FlowSettings,
    FlowState,
    march_wake,
    straight_step_wake,
)
from hydrosandbox.solver.surface import Pose

ITERATIONS = 8
"""The largest count of Bi-CGSTAB iterations of a march step. 5 before (design 19.27, decision 5):
with one block for each part, a step of the POC in waves of 1 m then left the band (2.5e-5 against
1e-5); with 8 the largest residual is 1.0e-6 (2027-01-01). The iterations stop before, at
`TOLERANCE`."""

CAPTIVE_ITERATIONS = 5
"""The largest count of iterations of one run of the solve of a captive case (design 19.27,
decision 5). Its preconditioner is the inverse of the whole steady matrix."""

TOLERANCE = 2.0**-23
"""The iterations stop when `|r| <= TOLERANCE |b|`, the stop test of `kelley1995` Algorithm 3.6.3.
The number is the spacing of the fp32 numbers at 1 (a choice): a smaller residual of the iteration
is not in `b - A x`, whose own rounding is 1e-7 to 4e-7 of `|b|`."""

SCALARS = 5
"""`Solver.scalars`: rho, alpha, omega, beta and the count of iterations (`_solve_kernels.RHO` to
`DONE`)."""


def part_inverse(layout: Layout, settings: FlowSettings, speed_ms: float, *,
                  angles: Mapping[Signal, float] | None = None, pose: Pose | None = None
                  ) -> NDArray[np.float64]:
    """The preconditioner of the solve (design 19.27, decision 5), on the host in fp64: (R, R),
    zero outside the own block of each part (`layout.ring_part`); each block is the
    inverse of that block of the matrix with the patch (`assemble`, `add_patch`) of the first
    step at zero joint angles for `nu = (speed_ms, 0, 0, 0, 0, 0)` (the aft corners and the
    patch of `march_wake`). Give the reference speed of the solve. The own block of a part
    does not change when the part moves as a whole.

    With `pose` (the image of the calm-water plane, plan ruling P8 of stage 5): the matrix of
    the first step at the joint and flap angles `angles` (None: zero) and at `pose`, as
    `reference.step.step` makes it: the cut at the plane (`reference.cut`: the wet geometry and
    the dry rows) and the image of the bound rings and of the patch. With the image the own block
    of a part changes when the part moves against the plane, so the engine makes it at the
    pose of the first step of a state and keeps it (the S2 check measures the miss: 7.0e-7 with
    it, 1.25e-5 with the inverse of unbounded water). In a march the device makes the blocks
    again from the matrix of the step on a dry-set change and on a missed band (`precond`,
    `step` module docstring); this function is not called for that. With no pose `angles` must
    be None: the result is that of the build, bit for bit.

    A block that `finite_inverse` cannot make (a matrix that is not finite or is singular, or an
    inverse that is not finite in fp32) is the identity: no raise at build or in a march step,
    and the residual line of the step says how far the solve is (final fix wave of stage 5,
    item 5; the fall-back of `step._case_inverse`, no source)."""
    if pose is None and angles is not None:
        raise ValueError("part_inverse: angles are read only with a pose")
    nu = np.array([speed_ms, 0.0, 0.0, 0.0, 0.0, 0.0])
    moved = layout.geometry({} if angles is None else angles)
    made = None if pose is None else cut(layout, moved, pose)
    if made is not None:
        moved = wet_geometry(layout, moved, made)
    phase = march_wake(layout, settings, FlowState.start(layout), moved, nu)
    geometry = phase.geometry
    matrix = assemble(geometry.collocation, geometry.normals, geometry.corners)
    if pose is not None:
        matrix += image_matrix(pose, geometry.collocation, geometry.normals, geometry.corners)
    add_patch(matrix, geometry, layout.te_ring, phase.wake, point_part=layout.ring_part)
    if settings.pods is not None:
        matrix += settings.pods.matrix(
            geometry.normals, settings.pods.wet(layout, angles or {}, pose))
    if pose is not None and made is not None:
        add_patch(matrix, image_targets(pose, geometry), layout.te_ring, phase.wake,
                  point_part=layout.ring_part)
        dry_rows(matrix, made.dry)
    inverse = np.zeros_like(matrix)
    for part in range(len(layout.part_names)):
        own = np.flatnonzero(layout.ring_part == part)
        block = finite_inverse(matrix[np.ix_(own, own)])
        inverse[np.ix_(own, own)] = np.eye(len(own)) if block is None else block
    return inverse


@blas_on_one_thread
def finite_inverse(matrix: NDArray[np.float64]) -> NDArray[np.float64] | None:
    """The fp64 inverse of `matrix` (`numpy.linalg.inv`), or None when the matrix is not finite,
    when `numpy.linalg.inv` refuses it, or when the inverse is not finite after a cast to fp32.
    The fall-back of the caller is the identity (`part_inverse` for a block,
    `step._case_inverse` for a captive case). No source: with the identity the solve of that
    block is not preconditioned, and the residual line (`step.RESIDUAL_LINE`) says how far the
    solve is. Cost if wrong: the loads of a step with such a block are those of a solve that did
    not converge, and only the health line says so; a march step never raises for it."""
    values = np.asarray(matrix, dtype=np.float64)
    if not np.all(np.isfinite(values)):
        return None
    try:
        inverse = np.linalg.inv(values)
    except np.linalg.LinAlgError:
        return None
    with np.errstate(over="ignore"):   # an fp32 overflow is the test below
        cast = inverse.astype(np.float32)
    return inverse if np.all(np.isfinite(cast)) else None


def steady_inverse(layout: Layout, settings: FlowSettings, length_m: float
                   ) -> NDArray[np.float64]:
    """The preconditioner of a captive case (design 19.27, decision 11), on the host in fp64:
    (R, R), the inverse of the whole steady matrix of `kernels.solve_steady` as
    `captive_solve` makes it at zero joint angles for `nu = (1, 0, 0, 0, 0, 0)`. The matrix:
    the bound rings (`assemble`), plus the velocity of the straight wake ring of each strip
    (`straight_step_wake`, `length_m` long, the wake core of `settings.wake_core` at the points
    of another part) along the normals, added to the column of its trailing-edge ring, plus the
    patch (`add_patch`). The geometry is `Layout.geometry` (the aft corners of the layout). The
    direction of the wake, not the speed, sets this matrix. `length_m`: the length of the
    straight wake of `Simulator.captive` (`STRAIGHT_WAKE_SPANS` times `largest_span_m`; the
    solver does not import the simulator)."""
    nu = np.array([1.0, 0.0, 0.0, 0.0, 0.0, 0.0])
    geometry = layout.geometry({})
    junction = junction_wake(layout, geometry)
    wake = straight_step_wake(layout, geometry, junction, nu, length_m, settings.wake_core)
    matrix = assemble(geometry.collocation, geometry.normals, geometry.corners)
    velocity = ring_velocity(geometry.collocation, wake.corners, core_m=wake.core_m,
                             point_part=None if wake.core_m is None else layout.ring_part,
                             ring_part=wake.part)
    np.add.at(matrix.T, layout.te_ring, np.einsum("ksx,kx->ks", velocity, geometry.normals).T)
    add_patch(matrix, geometry, layout.te_ring, wake, point_part=layout.ring_part)
    pods = settings.pods
    if pods is not None:
        wet = pods.wet(layout, {}, None)
        matrix += pods.matrix(geometry.normals, wet)
        np.add.at(matrix.T, layout.te_ring,
                  pods.matrix_of_water(geometry.normals, wet, pods.unit_water(wake)).T)
    return np.linalg.inv(matrix)


@dataclass(frozen=True, eq=False)
class Solver:
    """The device arrays of the solve of R rings (`make_solver`), fp32.

    - `preconditioner` (R, R): `M`, the right preconditioner.
    - `x` (R,): the circulation, written by each `launch_solve`.
    - `residual` (1,): `|b - A x| / |b|` after the last iteration (0 when `|b|` is 0).
    - `r`, `shadow`, `p`, `v`, `y`, `s`, `z`, `t` (R,): the work vectors of the iteration
      (`shadow` is `r0`); after `launch_solve`, `r` holds `b - A x`.
    - `scalars` (`SCALARS`,): rho, alpha, omega, beta of the last iteration, and the count of
      iterations.
    - `rings`: R.
    """

    preconditioner: wp.array
    x: wp.array
    residual: wp.array
    r: wp.array
    shadow: wp.array
    p: wp.array
    v: wp.array
    y: wp.array
    s: wp.array
    z: wp.array
    t: wp.array
    scalars: wp.array
    rings: int


def make_solver(preconditioner: NDArray[np.float64], device: Any) -> Solver:
    """A new solver with the right preconditioner `preconditioner` (R, R) fp64 (cast to fp32
    last) and zeros in all other arrays. Make it at build: `launch_solve` makes no array."""
    values = np.asarray(preconditioner, dtype=np.float64)
    if values.ndim != 2 or values.shape[0] != values.shape[1] or values.shape[0] < 1:
        raise ValueError(f"make_solver: the preconditioner has the shape {values.shape}, not "
                         "(R, R)")
    rings = values.shape[0]

    def vector() -> wp.array:
        return wp.zeros(rings, dtype=wp.float32, device=device)

    return Solver(
        preconditioner=wp.array(values.astype(np.float32), dtype=wp.float32, device=device),
        x=vector(), residual=wp.zeros(1, dtype=wp.float32, device=device), r=vector(),
        shadow=vector(), p=vector(), v=vector(), y=vector(), s=vector(), z=vector(), t=vector(),
        scalars=wp.zeros(SCALARS, dtype=wp.float32, device=device), rings=rings,
    )


def launch_solve(solver: Solver, matrix: wp.array, right: wp.array, start: wp.array,
                 device: Any, iterations: int = ITERATIONS) -> None:
    """Bi-CGSTAB (`kelley1995` §3.6), right preconditioner `solver.preconditioner`,
    at most `iterations` iterations from `start` (R,) fp32 to `TOLERANCE`,
    on `matrix` (R, R) fp32 (with the patch
    columns) and the right side `right` (R,) fp32. Writes `solver.x` and `solver.residual`
    (the iteration is in the module docstring). `start` can be `solver.x` (the circulation of
    the last solve). One launch of one block of `BLOCK` threads; no launch size or argument
    reads a device value. `ValueError` on a shape that does not fit, and on a device that is
    not a CUDA device (the barrier and the lane sum of the kernel are CUDA only)."""
    if not wp.get_device(device).is_cuda:
        raise ValueError(f"launch_solve: the device {device!r} is not a CUDA device")
    rings = solver.rings
    if matrix.shape != (rings, rings):
        raise ValueError(f"launch_solve: matrix has the shape {matrix.shape}, not "
                         f"{(rings, rings)}")
    for name, array in (("right", right), ("start", start)):
        if array.shape != (rings,):
            raise ValueError(f"launch_solve: {name} has the shape {array.shape}, not "
                             f"{(rings,)}")
    wp.launch(solve_block, dim=BLOCK, block_dim=BLOCK, device=device,
              inputs=[matrix, solver.preconditioner, right, start, iterations, TOLERANCE],
              outputs=[solver.x, solver.r, solver.shadow, solver.p, solver.v, solver.y,
                       solver.s, solver.z, solver.t, solver.scalars, solver.residual])
