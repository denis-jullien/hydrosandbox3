# pyright: reportInvalidTypeForm=false
# A Warp kernel takes its array types as calls (`wp.array(dtype=wp.float32)`), which the type
# check does not accept in an annotation. This rule is off in the kernel files of the device
# package only; `solve.py` holds the typed launch functions.
"""The Warp kernels of the solve of the step (`solve`): Bi-CGSTAB (`kelley1995` Algorithm
3.6.3) with a right preconditioner (design 19.27, decision 5). fp32.

A vector kernel has one thread for each row. A matrix-vector product sums the columns of its
row in their order. A scalar product is a kernel of one thread that sums the rows in their
order. So each sum has a fixed order, and each run gives the same bits.

`scalars` (4,) fp32 holds the scalars of the iteration: `RHO`, `ALPHA`, `OMEGA`, `BETA`. A
denominator of zero gives a scalar of zero (the breakdowns of steps 2b and 2e of the source):
the branch is in the kernel, not on the host.
"""

import warp as wp

RHO = wp.constant(0)
ALPHA = wp.constant(1)
OMEGA = wp.constant(2)
BETA = wp.constant(3)


@wp.kernel
def first_residual(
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
def product(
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
def rho_beta(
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
def direction(
    r: wp.array(dtype=wp.float32),
    v: wp.array(dtype=wp.float32),
    scalars: wp.array(dtype=wp.float32),
    p: wp.array(dtype=wp.float32),
):
    """Step 2c: `p = r + beta (p - omega v)`."""
    i = wp.tid()
    p[i] = r[i] + scalars[BETA] * (p[i] - scalars[OMEGA] * v[i])


@wp.kernel
def alpha_of(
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
def half_step(
    r: wp.array(dtype=wp.float32),
    v: wp.array(dtype=wp.float32),
    scalars: wp.array(dtype=wp.float32),
    s: wp.array(dtype=wp.float32),
):
    """Step 2f: `s = r - alpha v`."""
    i = wp.tid()
    s[i] = r[i] - scalars[ALPHA] * v[i]


@wp.kernel
def omega_of(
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
def update(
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
def final_residual(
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
def residual_norm(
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
