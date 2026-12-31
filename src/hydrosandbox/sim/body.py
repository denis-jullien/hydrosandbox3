"""The algebra of the rigid body of the flight (design 19.34). No engine, no solver.

Axes: +x forward, +y starboard, +z down. `nu = (u, v, w, p, q, r)` is the velocity of the body
origin and the rotation rate, in body axes. A wrench `(force, moment)` is about the body origin.
The momentum `(P, H)` is the linear momentum and the angular momentum about the body origin, in
body axes.

Sources:

- The mass matrix about the body origin: `fossen2011` Eq. 3.44.
- `C(nu) nu` from the momentum: `fossen2011` Eq. 3.46 (the terms `w x P` and `w x H + v x P`).
- A mass that moves on a joint: the momentum of the whole system in moving axes is
  `M nu + b` (`uicker2017` section 12.14).
- The attitude: the unit quaternion, scalar first, body to NED. The rotation is `fossen2011`
  Eq. 2.58. The made unit length is Algorithm 2.1.
- The step: scheme C of design 19.34. The two-sided form is `akcabay2014` Eq. 18 and
  `knudsen2024` section 2.3.
- The totals of the mass from the mass matrix (`totals_of`): `fossen2011` Eq. 3.44 read
  backwards, the parallel-axis theorem (`lewandowski2004` section 5), the principal axes and the
  radius of gyration (`uicker2017` section 12.3).

The module is plain NumPy. All values are fp64.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any, NamedTuple

import numpy as np
from numpy.typing import NDArray

from hydrosandbox._cross import cross
from hydrosandbox.definition.craft import Craft
from hydrosandbox.handles import Signal
from hydrosandbox.sim.statics import PointLoad, masses

_SERIES_ANGLE_RAD = 1e-3
"""Below this rotation angle the quaternion step uses the series of the sine and the cosine: the
writer's call. The series has no division by zero; at 1e-3 rad the first term that it leaves out
(`a^6 / 46080` of the cosine) is 2e-23, below the rounding of fp64."""

_PRODUCTS_TOL = 1e-12
"""An inertia whose products are all below this fraction of its largest moment has the body axes
as its principal axes (`totals_of`): the writer's call. It keeps the axes the same at each run
when two principal values are equal."""


class BodyStep(NamedTuple):
    """The result of `body_update`."""

    accel: NDArray[np.float64]
    """The acceleration `a_n`, shape (6,). It is 0 at a held index."""
    nu: NDArray[np.float64]
    """The velocity of the next step, `nu + dt a_n`, shape (6,)."""
    held_wrench: NDArray[np.float64]
    """What the holder must apply, shape (6,): `(M + K) a - rhs` in the held rows, 0 elsewhere."""


def _cross_matrix(r: NDArray[np.float64]) -> NDArray[np.float64]:
    """The matrix `S(r)` with `S(r) x = r x x`."""
    return np.array([[0.0, -r[2], r[1]], [r[2], 0.0, -r[0]], [-r[1], r[0], 0.0]])


def _point_matrix(
    mass_kg: float, at_m: NDArray[np.float64], inertia_cg: NDArray[np.float64]
) -> NDArray[np.float64]:
    """`fossen2011` Eq. 3.44 for a body at `at_m` with `inertia_cg` about its centre of gravity."""
    s = _cross_matrix(at_m)
    out = np.zeros((6, 6))
    out[:3, :3] = mass_kg * np.eye(3)
    out[:3, 3:] = -mass_kg * s
    out[3:, :3] = mass_kg * s
    out[3:, 3:] = inertia_cg - mass_kg * s @ s
    return out


def mass_matrix(craft: Craft, angles: Mapping[Signal, float]) -> NDArray[np.float64]:
    """The mass matrix about the body origin, shape (6, 6), with the masses of `craft` at the
    joint angles `angles` (`mass_matrix_of`)."""
    return mass_matrix_of(craft.body.inertia_cg_kgm2, masses(craft, angles))


def mass_matrix_of(
    inertia_cg: Any, loads: Sequence[PointLoad]
) -> NDArray[np.float64]:
    """The mass matrix about the body origin, shape (6, 6).

    `loads[0]` is the rigid body, with the inertia `inertia_cg` (3 x 3) about its centre of
    gravity. Each other load is a point mass with no inertia of its own, at its place. The
    matrices add.
    """
    out = _point_matrix(loads[0].value, loads[0].at_m, np.asarray(inertia_cg, dtype=np.float64))
    for load in loads[1:]:
        out += _point_matrix(load.value, load.at_m, np.zeros((3, 3)))
    return out


@dataclass(frozen=True, eq=False)
class MassTotals:
    """The totals of the mass of a craft, body axes (`totals_of`). The arrays are read-only.

    - `mass_kg`: the total mass.
    - `cg_m` (3,): the total centre of gravity.
    - `inertia_cg_kgm2` (3, 3): the inertia about `cg_m`. Its off-diagonal items are minus the
      products of inertia (`fossen2011` Eq. 3.44).
    - `axes` (3, 3): row `k` is the unit principal axis `k`. The rows are at right angles and
      right-handed.
    - `principal_kgm2` (3,): the principal moment about `axes[k]`.
    - `gyration_m` (3,): the radius of gyration about `axes[k]`, `sqrt(principal_kgm2 /
      mass_kg)`.
    """

    mass_kg: float
    cg_m: NDArray[np.float64]
    inertia_cg_kgm2: NDArray[np.float64]
    axes: NDArray[np.float64]
    principal_kgm2: NDArray[np.float64]
    gyration_m: NDArray[np.float64]


def cg_of(mass_matrix: NDArray[np.float64]) -> NDArray[np.float64]:
    """The centre of gravity (3,) from `mass_matrix`, the (6, 6) mass matrix about the body
    origin: `M[3:, :3]` is `m S(r_g)` (`fossen2011` Eq. 3.44), so `r_g` is the mean of each
    off-diagonal pair, divided by the mass `M[0, 0]`. `totals_of` uses it. It makes no eigen
    solve."""
    matrix = np.asarray(mass_matrix, dtype=np.float64)
    mass = float(matrix[0, 0])
    coupling = matrix[3:, :3]
    return np.array([
        coupling[2, 1] - coupling[1, 2],
        coupling[0, 2] - coupling[2, 0],
        coupling[1, 0] - coupling[0, 1],
    ]) / (2.0 * mass)


def totals_of(mass_matrix: NDArray[np.float64]) -> MassTotals:
    """The totals of the mass from `mass_matrix`, the (6, 6) mass matrix about the body origin
    (`mass_matrix`, `mass_matrix_of`). It reads the matrix only: no new physics.

    With `M` the matrix and `m` the mass:

    - `m` is `M[0, 0]`.
    - `M[3:, :3]` is `m S(r_g)` (`fossen2011` Eq. 3.44): the centre of gravity `r_g` is the mean
      of each off-diagonal pair, divided by `m`.
    - The inertia about the centre of gravity is `M[3:, 3:] + m S(r_g) S(r_g)`: Eq. 3.44 read
      backwards, the parallel-axis theorem (`lewandowski2004` section 5). The form is
      `fossen2011` Theorem 3.1, Eq. 3.34: `I_b = I_g - m S^2(r_g)`, so
      `I_g = I_b + m S(r_g) S(r_g)`.
    - The principal values and axes are the eigenvalues and the eigenvectors of that inertia
      (`numpy.linalg.eigh`); the radius of gyration about a principal axis through the centre of
      gravity is `k = sqrt(I / m)` (`uicker2017` section 12.3).

    The rule that makes the axes the same at each run (the writer's call): an inertia whose
    products are all below `1e-12` times its largest moment takes the body axes, with no eigen
    call. Else the axis with the largest part along x is `axes[0]`, then the axis with the largest
    part along y of the two left is `axes[1]`, and the last is `axes[2]`. Each axis has a
    positive part along its body axis. `axes[2]` is turned if the three are not right-handed.
    """
    matrix = np.asarray(mass_matrix, dtype=np.float64)
    mass = float(matrix[0, 0])
    cg = cg_of(matrix)
    s = _cross_matrix(cg)
    inertia = matrix[3:, 3:] + mass * s @ s
    products = inertia - np.diag(np.diag(inertia))
    if np.max(np.abs(products)) < _PRODUCTS_TOL * np.max(np.abs(np.diag(inertia))):
        axes = np.eye(3)
        principal = np.diag(inertia).copy()
    else:
        values, vectors = np.linalg.eigh(inertia)
        left = [0, 1, 2]
        rows: list[NDArray[np.float64]] = []
        order: list[int] = []
        for body_axis in range(3):
            pick = max(left, key=lambda j: abs(vectors[body_axis, j]))
            left.remove(pick)
            vector = vectors[:, pick]
            rows.append(vector if vector[body_axis] >= 0.0 else -vector)
            order.append(pick)
        axes = np.array(rows)
        if np.linalg.det(axes) < 0.0:
            axes[2] = -axes[2]
        principal = values[order]
    return MassTotals(
        mass_kg=mass,
        cg_m=_read_only(cg),
        inertia_cg_kgm2=_read_only(inertia),
        axes=_read_only(axes),
        principal_kgm2=_read_only(principal),
        gyration_m=_read_only(np.sqrt(principal / mass)),
    )


def _read_only(array: NDArray[np.float64]) -> NDArray[np.float64]:
    array.setflags(write=False)
    return array


def relative_momentum(
    craft: Craft,
    angles: Mapping[Signal, float],
    angles_before: Mapping[Signal, float] | None,
    dt_s: float,
) -> NDArray[np.float64]:
    """The momentum of the point masses against the body, `b`, shape (6,), with the point masses
    of `craft` at `angles` and at `angles_before` (`relative_momentum_of`). With
    `angles_before` None the result is zero."""
    if angles_before is None:
        return np.zeros(6)
    return relative_momentum_of(
        masses(craft, angles)[1:], masses(craft, angles_before)[1:], dt_s
    )


def relative_momentum_of(
    now: Sequence[PointLoad], before: Sequence[PointLoad], dt_s: float
) -> NDArray[np.float64]:
    """`b = (sum m_i u_i, sum m_i r_i x u_i)`, shape (6,). `r_i` is the place of point mass i in
    `now`. `u_i` is `(r_i - r_i_before) / dt_s`, with `r_i_before` its place in `before` (the
    same masses in the same order)."""
    out = np.zeros(6)
    for load, load_before in zip(now, before, strict=True):
        speed = (load.at_m - load_before.at_m) / dt_s
        out[:3] += load.value * speed
        out[3:] += load.value * cross(load.at_m, speed)
    return out


def rotating_axes_term(
    momentum: NDArray[np.float64], nu: NDArray[np.float64]
) -> NDArray[np.float64]:
    """The terms of the rotating axes, `(w x P, w x H + v x P)`, shape (6,).

    `momentum` is `(P, H)`. `nu` is `(v, w)`. With `momentum = M nu` this is `C(nu) nu` of
    `fossen2011` Eq. 3.46.
    """
    px, py, pz, hx, hy, hz = momentum.tolist()
    vx, vy, vz, wx, wy, wz = nu.tolist()
    # Plain arithmetic: `np.cross` of two 3-vectors makes the same products and differences, but
    # it is slower. This term is on the critical path of a step (after `finish`).
    return np.array([
        wy * pz - wz * py,
        wz * px - wx * pz,
        wx * py - wy * px,
        (wy * hz - wz * hy) + (vy * pz - vz * py),
        (wz * hx - wx * hz) + (vz * px - vx * pz),
        (wx * hy - wy * hx) + (vx * py - vy * px),
    ])


def rotation(q: NDArray[np.float64]) -> NDArray[np.float64]:
    """The rotation body to NED from the unit quaternion `q = (eta, e1, e2, e3)`, shape (3, 3).

    `fossen2011` Eq. 2.58.
    """
    eta, e1, e2, e3 = q
    return np.array(
        [
            [1 - 2 * (e2**2 + e3**2), 2 * (e1 * e2 - e3 * eta), 2 * (e1 * e3 + e2 * eta)],
            [2 * (e1 * e2 + e3 * eta), 1 - 2 * (e1**2 + e3**2), 2 * (e2 * e3 - e1 * eta)],
            [2 * (e1 * e3 - e2 * eta), 2 * (e2 * e3 + e1 * eta), 1 - 2 * (e1**2 + e2**2)],
        ]
    )


def roll_pitch(q: NDArray[np.float64]) -> tuple[float, float]:
    """The roll and the pitch in rad of the zyx Euler angles of `rotation(q)`.

    The matrix is `Rz(yaw) Ry(pitch) Rx(roll)` (`fossen2011` Eq. 2.18 with the yaw). So
    `R[2, 0] = -sin(pitch)` and `R[2, 1:] = cos(pitch) (sin(roll), cos(roll))`.
    """
    r = rotation(q)
    return float(np.arctan2(r[2, 1], r[2, 2])), float(np.arcsin(np.clip(-r[2, 0], -1.0, 1.0)))


def _product(a: NDArray[np.float64], b: NDArray[np.float64]) -> NDArray[np.float64]:
    """The quaternion product `a (x) b`, scalar first."""
    a0, a1, a2, a3 = a
    b0, b1, b2, b3 = b
    return np.array(
        [
            a0 * b0 - a1 * b1 - a2 * b2 - a3 * b3,
            a0 * b1 + a1 * b0 + a2 * b3 - a3 * b2,
            a0 * b2 - a1 * b3 + a2 * b0 + a3 * b1,
            a0 * b3 + a1 * b2 - a2 * b1 + a3 * b0,
        ]
    )


def quaternion(roll_rad: float, pitch_rad: float, yaw_rad: float = 0.0) -> NDArray[np.float64]:
    """The unit quaternion of the zyx Euler angles: `q_yaw (x) q_pitch (x) q_roll`, shape (4,)."""
    parts = [
        np.array([np.cos(angle / 2), *(np.sin(angle / 2) * axis)])
        for angle, axis in (
            (yaw_rad, np.array([0.0, 0.0, 1.0])),
            (pitch_rad, np.array([0.0, 1.0, 0.0])),
            (roll_rad, np.array([1.0, 0.0, 0.0])),
        )
    ]
    return _product(_product(parts[0], parts[1]), parts[2])


def attitude_step(
    q: NDArray[np.float64], omega: NDArray[np.float64], dt_s: float
) -> NDArray[np.float64]:
    """The attitude after `dt_s` at the constant body rate `omega` (rad/s, body axes).

    `q_new = q (x) dq` with `dq = (cos(a/2), sin(a/2) omega / |omega|)` and `a = |omega| dt_s`.
    The rate is in body axes, so `dq` multiplies on the right. This is exact for a constant rate.
    For a small `a` the series of the sine and the cosine is used: it has no division by zero.
    The result has unit length (`fossen2011` Algorithm 2.1).
    """
    angle = float(np.linalg.norm(omega)) * dt_s
    if angle < _SERIES_ANGLE_RAD:
        cos_half = 1.0 - angle**2 / 8.0 + angle**4 / 384.0
        scale = dt_s * (0.5 - angle**2 / 48.0 + angle**4 / 3840.0)
    else:
        cos_half = np.cos(angle / 2.0)
        scale = np.sin(angle / 2.0) * dt_s / angle
    out = _product(q, np.array([cos_half, *(scale * omega)]))
    return out / np.linalg.norm(out)


def pose_step(
    attitude_q: NDArray[np.float64], position_ned: NDArray[np.float64], nu: NDArray[np.float64],
    dt_s: float,
) -> tuple[NDArray[np.float64], NDArray[np.float64]]:
    """The attitude (4,) and the NED position of the body origin (3,) after `dt_s` at the body
    velocities `nu` (6,): the attitude of `attitude_step` at the rates `nu[3:]`, then the
    position moved by `dt_s` times the body velocity `nu[:3]` turned to NED with the new
    attitude (`fossen2011` Eq. 2.58). This is the one update of the pose of the free flight
    (`advance`) and of a prescribed march (`Simulator.prescribed`; free-surface design 6).

    A dry step of the free flight gives the new velocity: forward Euler for the velocity, backward
    Euler for the position, which is stable with no damping (`fossen2011` Eq. B.38, B.39). A step
    with a wet hull gives the mean velocity (`middle_update`). The position uses the attitude at
    the end of the step. No source for that; cost if wrong: an error of order `dt_s`."""
    attitude = attitude_step(attitude_q, nu[3:], dt_s)
    return attitude, position_ned + dt_s * rotation(attitude) @ nu[:3]


def body_update(
    *,
    mass: NDArray[np.float64],
    inertia: NDArray[np.float64],
    momentum_before: NDArray[np.float64],
    relative_now: NDArray[np.float64],
    nu: NDArray[np.float64],
    accel_before: NDArray[np.float64],
    wrench: NDArray[np.float64],
    held: Sequence[int],
    dt_s: float,
) -> BodyStep:
    """One body update, scheme C of design 19.34 (two-sided form: `akcabay2014` Eq. 18).

    `mass` is `M` of this step. `inertia` is `K`. `momentum_before` is `M_before nu + b_before`.
    `relative_now` is `b` of this step. `wrench` is the flow, the weight, the buoyancy and the
    outside wrench. `held` are the indices (0 to 5) of the velocities that keep their value.

    `c = rotating_axes_term(momentum_before, nu)` and
    `rhs = wrench - c + K a_before - (M nu + b - momentum_before) / dt_s`.
    Only the rows and the columns that are not held are solved: `(M + K) a = rhs`. A held index
    has the acceleration 0. The held wrench is `(M + K) a - rhs` in the held rows.
    """
    held = tuple(held)
    if any(index not in range(6) for index in held):
        raise ValueError(f"held indices must be in 0..5, got {held}")
    system = mass + inertia
    rhs = (
        wrench
        - rotating_axes_term(momentum_before, nu)
        + inertia @ accel_before
        - (mass @ nu + relative_now - momentum_before) / dt_s
    )
    if not held:
        accel = np.linalg.solve(system, rhs)
        return BodyStep(accel, nu + dt_s * accel, np.zeros(6))
    free = [index for index in range(6) if index not in held]
    accel = np.zeros(6)
    if free:
        accel[free] = np.linalg.solve(system[np.ix_(free, free)], rhs[free])
    held_wrench = np.zeros(6)
    held_wrench[list(held)] = (system @ accel - rhs)[list(held)]
    return BodyStep(accel, nu + dt_s * accel, held_wrench)


def middle_update(
    *,
    mass: NDArray[np.float64],
    inertia: NDArray[np.float64],
    momentum_before: NDArray[np.float64],
    relative_now: NDArray[np.float64],
    nu: NDArray[np.float64],
    accel_before: NDArray[np.float64],
    wrench: NDArray[np.float64],
    held: Sequence[int],
    dt_s: float,
) -> BodyStep:
    """`body_update` with the turning-axes term of the middle of the step: the mean momentum and
    the mean velocity of a first update (mid-step body design, 2026-12-31). The update of a step
    with a wet hull. Its pose moves with the mean of the two velocities.

    A touch at a high forward speed changes the pitch rate in one step, and `w x v` with it: with
    the term of the start the peak load has an error of up to 9 %. Not for a dry step: the load of
    the foils is that of the start, and the mean velocity then makes a motion with no damping
    grow. No source for the scheme; cost if wrong: an error of order `dt_s`, as `body_update`."""
    def update(load: NDArray[np.float64]) -> BodyStep:
        return body_update(
            mass=mass, inertia=inertia, momentum_before=momentum_before, relative_now=relative_now,
            nu=nu, accel_before=accel_before, wrench=load, held=held, dt_s=dt_s)

    end = update(wrench).nu
    momentum = 0.5 * (momentum_before + mass @ end + relative_now)
    return update(wrench + rotating_axes_term(momentum_before, nu)
                  - rotating_axes_term(momentum, 0.5 * (nu + end)))
