# pyright: reportInvalidTypeForm=false
# A Warp kernel takes its array types as calls (`wp.array(dtype=wp.float32)`), which the type
# check does not accept in an annotation. This rule is off in the kernel files of the device
# package only; `precond.py` holds the typed launch function.
"""The Warp kernel that makes the own blocks of the solve preconditioner again from the device
matrix of the step (see the `precond` module docstring). fp32.

`any_dry_change`: sets `every[0]` to 1 when `dry[r] != made_dry[r]` for a ring r of the craft.
`invert_blocks`: one thread block of `PRECOND_BLOCK` threads for each part g. Each block makes its
part again when `every[0] != 0`. Else it writes only `out[slot + g] = 0.0` and returns.

The inverse of the block `matrix[rings of g, rings of g]` is made by Gauss-Jordan elimination
with a row pivot, in place in a scratch in global memory (n x n: column c of the inverse goes
where column c of the block becomes a unit column), with a block barrier between the stages
(`_solve_kernels.block_sync`, the CUDA `__syncthreads`). All threads search the pivot of a
column: the largest absolute value, and of equal values the first row. The columns go back in
the reverse order of the row swaps. The operations are those of the elimination on `[A | I]`
less the products with 0 and 1, so the result has the same bits (measured 2026-12-30 on blocks
of 48, 80, 128 and 204 rings). The seven blocks of the POC (32 to 108 rings) take 0.46 ms. With 4,
8 or 16 loads of a thread in flight in the elimination: 0.52 to 0.83 ms, not kept (2027-01-01).
Sources: `norton1999` section 5.5 names the Gauss-Jordan method and gives no steps. `ascher1998`
section 3.4 gives the row pivot for the LU decomposition. The steps of this kernel are a designer
choice, checked against `numpy.linalg.inv` in the tests.

A pivot that is 0 or not finite, or an inverse value that is not finite, gives the identity
block (the rule of `solve.finite_inverse`; no source). A block made again copies the dry flags
of its part to `made_dry` and writes `out[slot + g]`: 1.0 (made), 2.0 (made as the identity).
No entry outside the own blocks of `preconditioner` is written.
"""

import warp as wp

from hydrosandbox.solver.device._solve_kernels import block_sync, block_thread

PRECOND_BLOCK = wp.constant(1024)
"""The threads of the block of each part (the CUDA limit). Measured in the study: 512 threads
take 1.6 times the time of 1024 threads, 256 threads take 2.9 times."""


@wp.kernel
def any_dry_change(
    dry: wp.array(dtype=wp.int32),
    made_dry: wp.array(dtype=wp.int32),
    every: wp.array(dtype=wp.int32),
):
    """Set `every[0]` when the dry flag of a ring is not that of the blocks (module docstring)."""
    r = wp.tid()
    if dry[r] != made_dry[r]:
        every[0] = 1


@wp.kernel(launch_bounds=1024)
def invert_blocks(
    matrix: wp.array2d(dtype=wp.float32),
    dry: wp.array(dtype=wp.int32),
    index: wp.array(dtype=wp.int32),
    offsets: wp.array(dtype=wp.int32),
    sizes: wp.array(dtype=wp.int32),
    every: wp.array(dtype=wp.int32),
    slot: int,
    work: wp.array3d(dtype=wp.float32),
    column: wp.array2d(dtype=wp.float32),
    pivot: wp.array2d(dtype=wp.int32),
    peak: wp.array2d(dtype=wp.float32),
    bad: wp.array(dtype=wp.int32),
    made_dry: wp.array(dtype=wp.int32),
    preconditioner: wp.array2d(dtype=wp.float32),
    out: wp.array(dtype=wp.float32),
):
    g = wp.tid() // PRECOND_BLOCK
    t = block_thread()
    n = sizes[g]
    o = offsets[g]
    # One value for all threads: this launch does not write `every`.
    if every[0] == 0:
        if t == 0:
            out[slot + g] = 0.0
        return
    if t == 0:
        bad[g] = 0
    for i in range(t, n, PRECOND_BLOCK):
        peak[g, i] = wp.float32(-1.0)
        pivot[g, i] = n
    for e in range(t, n * n, PRECOND_BLOCK):
        i = e // n
        j = e - i * n
        work[g, i, j] = matrix[index[o + i], index[o + j]]
    block_sync()
    for c in range(n):
        for r in range(t, n, PRECOND_BLOCK):
            if r >= c:
                wp.atomic_max(peak, g, c, wp.abs(work[g, r, c]))
        block_sync()
        for r in range(t, n, PRECOND_BLOCK):
            if r >= c and wp.abs(work[g, r, c]) == peak[g, c]:
                wp.atomic_min(pivot, g, c, r)
        block_sync()
        # No row has the largest value when it is not a number: no swap, and the block is bad.
        p = pivot[g, c]
        if t == 0 and (not (peak[g, c] > 0.0) or not wp.isfinite(peak[g, c])):
            bad[g] = 1
        if p < n and p != c:
            for j in range(t, n, PRECOND_BLOCK):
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
        for j in range(t, n, PRECOND_BLOCK):
            if j == c:
                work[g, c, j] = inv
            else:
                work[g, c, j] = work[g, c, j] * inv
        block_sync()
        for e in range(t, n * n, PRECOND_BLOCK):
            r = e // n
            j = e - r * n
            if r != c:
                if j == c:
                    work[g, r, j] = -column[g, r] * work[g, c, j]
                else:
                    work[g, r, j] = work[g, r, j] - column[g, r] * work[g, c, j]
        block_sync()
    for q in range(n):
        c = n - 1 - q
        p = pivot[g, c]
        if p < n and p != c:
            for i in range(t, n, PRECOND_BLOCK):
                a = work[g, i, c]
                work[g, i, c] = work[g, i, p]
                work[g, i, p] = a
            block_sync()
    # The guard: a value of the inverse that is not finite gives the identity.
    for e in range(t, n * n, PRECOND_BLOCK):
        i = e // n
        j = e - i * n
        if not wp.isfinite(work[g, i, j]):
            bad[g] = 1
    block_sync()
    use_identity = bad[g] != 0
    for e in range(t, n * n, PRECOND_BLOCK):
        i = e // n
        j = e - i * n
        v = work[g, i, j]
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
