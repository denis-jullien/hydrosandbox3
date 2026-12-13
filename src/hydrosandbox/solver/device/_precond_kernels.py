# pyright: reportInvalidTypeForm=false
# A Warp kernel takes its array types as calls (`wp.array(dtype=wp.float32)`), which the type
# check does not accept in an annotation. This rule is off in the kernel files of the device
# package only; `precond.py` holds the typed launch function.
"""The Warp kernel that makes the own blocks of the solve preconditioner again from the device
matrix of the step (see the `precond` module docstring). fp32.

`invert_blocks`: one thread block of `PRECOND_BLOCK` threads for each rigid group g. The block
makes its group again when `force[0] != 0`, or when `dry[r] != made_dry[r]` for a ring r of g.
Else it writes only `out[slot + g] = 0.0` and returns.

The inverse of the block `matrix[rings of g, rings of g]` is made by Gauss-Jordan elimination
with a row pivot on the augmented block `[A | I]`, in a scratch in global memory, with a block
barrier between the stages (`_solve_kernels.block_sync`, the CUDA `__syncthreads`).
Sources: `norton1999` section 5.5 names the method (block inverse as preconditioner) and gives
no steps. `ascher1998` section 3.4 gives the row pivot for the LU decomposition. The steps of
this kernel are a designer choice, checked against `numpy.linalg.inv` in the tests.

A pivot that is 0 or not finite, or an inverse value that is not finite, gives the identity
block (the rule of `solve.finite_inverse`; no source). A block made again copies the dry flags
of its group to `made_dry` and writes `out[slot + g]`: 1.0 (made), 2.0 (made as the identity).
No entry outside the own blocks of `preconditioner` is written.
"""

import warp as wp

from hydrosandbox.solver.device._solve_kernels import block_sync, block_thread

PRECOND_BLOCK = wp.constant(1024)
"""The threads of the block of each group (the CUDA limit). Measured in the study: 512 threads
take 1.6 times the time of 1024 threads, 256 threads take 2.9 times."""


@wp.kernel(launch_bounds=1024)
def invert_blocks(
    matrix: wp.array2d(dtype=wp.float32),
    dry: wp.array(dtype=wp.int32),
    index: wp.array(dtype=wp.int32),
    offsets: wp.array(dtype=wp.int32),
    sizes: wp.array(dtype=wp.int32),
    force: wp.array(dtype=wp.int32),
    slot: int,
    work: wp.array3d(dtype=wp.float32),
    column: wp.array2d(dtype=wp.float32),
    pivot: wp.array(dtype=wp.int32),
    want: wp.array(dtype=wp.int32),
    bad: wp.array(dtype=wp.int32),
    made_dry: wp.array(dtype=wp.int32),
    preconditioner: wp.array2d(dtype=wp.float32),
    out: wp.array(dtype=wp.float32),
):
    g = wp.tid() // PRECOND_BLOCK
    t = block_thread()
    n = sizes[g]
    o = offsets[g]
    # The rule of the group: one value for all threads of the block after the barrier.
    if t == 0:
        want[g] = force[0]
        bad[g] = 0
    block_sync()
    for i in range(t, n, PRECOND_BLOCK):
        r = index[o + i]
        if dry[r] != made_dry[r]:
            want[g] = 1
    block_sync()
    if want[g] == 0:
        if t == 0:
            out[slot + g] = 0.0
        return
    n2 = 2 * n
    for e in range(t, n * n2, PRECOND_BLOCK):
        i = e // n2
        j = e - i * n2
        v = wp.float32(0.0)
        if j < n:
            v = matrix[index[o + i], index[o + j]]
        elif j - n == i:
            v = wp.float32(1.0)
        work[g, i, j] = v
    block_sync()
    for c in range(n):
        if t == 0:
            best = wp.float32(wp.abs(work[g, c, c]))
            p = c
            for r in range(c + 1, n):
                a = wp.float32(wp.abs(work[g, r, c]))
                if a > best:
                    best = a
                    p = r
            pivot[g] = p
            if not (best > 0.0) or not wp.isfinite(best):
                bad[g] = 1
        block_sync()
        p = pivot[g]
        if p != c:
            for j in range(t, n2, PRECOND_BLOCK):
                a = work[g, c, j]
                work[g, c, j] = work[g, p, j]
                work[g, p, j] = a
        block_sync()
        for r in range(t, n, PRECOND_BLOCK):
            column[g, r] = work[g, r, c]
        block_sync()
        head = column[g, c]
        inv = wp.float32(0.0)
        if head != 0.0 and wp.isfinite(head):
            inv = wp.float32(1.0) / head
        for j in range(t, n2, PRECOND_BLOCK):
            work[g, c, j] = work[g, c, j] * inv
        block_sync()
        for e in range(t, n * n2, PRECOND_BLOCK):
            r = e // n2
            j = e - r * n2
            if r != c:
                work[g, r, j] = work[g, r, j] - column[g, r] * work[g, c, j]
        block_sync()
    # The guard: a value of the inverse that is not finite gives the identity.
    for e in range(t, n * n, PRECOND_BLOCK):
        i = e // n
        j = e - i * n
        if not wp.isfinite(work[g, i, n + j]):
            bad[g] = 1
    block_sync()
    use_identity = bad[g] != 0
    for e in range(t, n * n, PRECOND_BLOCK):
        i = e // n
        j = e - i * n
        v = work[g, i, n + j]
        if use_identity:
            v = wp.float32(0.0)
            if i == j:
                v = wp.float32(1.0)
        preconditioner[index[o + i], index[o + j]] = v
    for i in range(t, n, PRECOND_BLOCK):
        r = index[o + i]
        made_dry[r] = dry[r]
    if t == 0:
        value = wp.float32(1.0)
        if use_identity:
            value = wp.float32(2.0)
        out[slot + g] = value
