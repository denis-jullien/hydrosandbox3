"""The solve of the linear system `A gamma = b` of one step on the device (design 19.27,
decision 5): Bi-CGSTAB (`kelley1995` §3.6, Algorithm 3.6.3) with a fixed count of
`ITERATIONS` iterations from the circulation of the last step, with a right preconditioner `M`
(`group_inverse`, made at build). The kernels are in `_solve_kernels`.

A captive case (decision 11) uses the same solver, from zero, with another preconditioner:
`steady_inverse`, the inverse of the whole steady matrix (the straight wake in the columns of the
trailing-edge rings) at zero joint angles for a straight run, made at build.

The iteration, with the right preconditioner (the source iterates on `A M`; the unknown here is
the circulation itself):

1. `x = x0`, `r = b - A x`, `r0 = r`, `rho = alpha = omega = 1`, `p = v = 0`.
2. `ITERATIONS` times: `rho_k = r0 . r`; `beta = (rho_k / rho_k-1) (alpha / omega)`;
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
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import numpy as np
import warp as wp
from numpy.typing import NDArray

from hydrosandbox.solver.device._solve_kernels import (
    alpha_of,
    direction,
    final_residual,
    first_residual,
    half_step,
    omega_of,
    product,
    residual_norm,
    rho_beta,
    update,
)
from hydrosandbox.solver.layout import Layout
from hydrosandbox.solver.reference.junction import junction_wake
from hydrosandbox.solver.reference.kernels import add_patch, assemble, ring_velocity
from hydrosandbox.solver.reference.step import (
    FlowSettings,
    FlowState,
    march_wake,
    straight_step_wake,
)

ITERATIONS = 5
"""The fixed count of Bi-CGSTAB iterations of a step (design 19.27, decision 5)."""

SCALARS = 4
"""`Solver.scalars`: rho, alpha, omega, beta (`_solve_kernels.RHO` to `BETA`)."""


def group_inverse(layout: Layout, settings: FlowSettings, speed_ms: float
                  ) -> NDArray[np.float64]:
    """The preconditioner of the solve (design 19.27, decision 5), on the host in fp64: (R, R),
    zero outside the own block of each rigid group (`layout.ring_group`); each block is the
    inverse of that block of the matrix with the patch (`assemble`, `add_patch`) of the first
    step at zero joint angles for `nu = (speed_ms, 0, 0, 0, 0, 0)` (the aft corners and the
    patch of `march_wake`). Give the reference speed of the mesh plan. The own block of a group
    does not change when the group moves as a whole."""
    nu = np.array([speed_ms, 0.0, 0.0, 0.0, 0.0, 0.0])
    phase = march_wake(layout, settings, FlowState.start(layout), layout.geometry({}), nu)
    geometry = phase.geometry
    matrix = assemble(geometry.collocation, geometry.normals, geometry.corners)
    add_patch(matrix, geometry, layout.te_ring, phase.wake, point_part=layout.ring_part)
    inverse = np.zeros_like(matrix)
    for group in range(len(layout.group_frames)):
        own = np.flatnonzero(layout.ring_group == group)
        inverse[np.ix_(own, own)] = np.linalg.inv(matrix[np.ix_(own, own)])
    return inverse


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
    return np.linalg.inv(matrix)


@dataclass(frozen=True, eq=False)
class Solver:
    """The device arrays of the solve of R rings (`make_solver`), fp32.

    - `preconditioner` (R, R): `M`, the right preconditioner.
    - `x` (R,): the circulation, written by each `launch_solve`.
    - `residual` (1,): `|b - A x| / |b|` after the last iteration (0 when `|b|` is 0).
    - `r`, `shadow`, `p`, `v`, `y`, `s`, `z`, `t` (R,): the work vectors of the iteration
      (`shadow` is `r0`); after `launch_solve`, `r` holds `b - A x`.
    - `scalars` (`SCALARS`,): rho, alpha, omega, beta of the last iteration.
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
                 device: Any) -> None:
    """Bi-CGSTAB (`kelley1995` §3.6), right preconditioner `solver.preconditioner`,
    `ITERATIONS` iterations from `start` (R,) fp32, on `matrix` (R, R) fp32 (with the patch
    columns) and the right side `right` (R,) fp32. Writes `solver.x` and `solver.residual`
    (the iteration is in the module docstring). `start` can be `solver.x` (the circulation of
    the last solve). 3 + 10 `ITERATIONS` launches; no launch size or argument reads a device
    value. `ValueError` on a shape that does not fit."""
    rings = solver.rings
    if matrix.shape != (rings, rings):
        raise ValueError(f"launch_solve: matrix has the shape {matrix.shape}, not "
                         f"{(rings, rings)}")
    for name, array in (("right", right), ("start", start)):
        if array.shape != (rings,):
            raise ValueError(f"launch_solve: {name} has the shape {array.shape}, not "
                             f"{(rings,)}")
    m, sc = solver.preconditioner, solver.scalars
    r, shadow, p, v = solver.r, solver.shadow, solver.p, solver.v
    y, s, z, t, x = solver.y, solver.s, solver.z, solver.t, solver.x
    wp.launch(first_residual, dim=rings, device=device, inputs=[matrix, right, start],
              outputs=[x, r, shadow, p, v, sc])
    for _ in range(ITERATIONS):
        wp.launch(rho_beta, dim=1, device=device, inputs=[shadow, r], outputs=[sc])
        wp.launch(direction, dim=rings, device=device, inputs=[r, v, sc], outputs=[p])
        wp.launch(product, dim=rings, device=device, inputs=[m, p], outputs=[y])
        wp.launch(product, dim=rings, device=device, inputs=[matrix, y], outputs=[v])
        wp.launch(alpha_of, dim=1, device=device, inputs=[shadow, v], outputs=[sc])
        wp.launch(half_step, dim=rings, device=device, inputs=[r, v, sc], outputs=[s])
        wp.launch(product, dim=rings, device=device, inputs=[m, s], outputs=[z])
        wp.launch(product, dim=rings, device=device, inputs=[matrix, z], outputs=[t])
        wp.launch(omega_of, dim=1, device=device, inputs=[t, s], outputs=[sc])
        wp.launch(update, dim=rings, device=device, inputs=[y, z, s, t, sc], outputs=[x, r])
    wp.launch(final_residual, dim=rings, device=device, inputs=[matrix, right, x], outputs=[r])
    wp.launch(residual_norm, dim=1, device=device, inputs=[r, right], outputs=[solver.residual])
