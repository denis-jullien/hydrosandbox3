# pyright: reportInvalidTypeForm=false
# A Warp kernel takes its array types as calls (`wp.array(dtype=wp.float32)`), which the type
# check does not accept in an annotation. This rule is off in the kernel files of the device
# package only; `solve.py` holds the typed launch functions.
"""The Warp kernel of the solve of the step (`solve`): Bi-CGSTAB (`kelley1995` Algorithm
3.6.3) with a right preconditioner (design 19.27, decision 5), in one kernel with one thread
block (kernel joining, lever A1, design 2026-12-10). fp32.

`solve_block` runs the whole solve: the first residual, the iterations, and the final residual
with its norm. Launch it with `dim = block_dim = BLOCK`: all threads are in one block, and a
block barrier (`block_sync`, the CUDA `__syncthreads`) is between two stages. Each thread
gets to each barrier the same number of times (no barrier is in a branch).

- A matrix-vector product: each warp (32 threads) takes `PRODUCT_ROWS` rows at a time. Lane `l`
  sums the columns `l`, `l + 32`, `l + 64`, ... of each row in their order, with
  `PRODUCT_COLUMNS` column loads in flight. Then a fixed butterfly of shuffles (`lane_sum`)
  adds the 32 lane sums. The reads of a warp are coalesced.
- A scalar product: each warp makes the full sum, in the same order (lane-strided sums, then
  `lane_sum`). So all threads have the same bits of each scalar, with no shared memory and no
  barrier for the sum.
- A vector update: thread `i` writes the rows `i`, `i + BLOCK`, ...

So each sum has a fixed order, and each run gives the same bits. The order is not that of the
kernels of before (the sum of a row in one thread): the values change in their last bits.

A column or a row past the last is read as the last (an index in the array), and a select puts
0 in place of its term: no branch, so the loads of a lane stay in flight together.

The iterations stop when `|r| <= tolerance |b|` (the test of the source), before an iteration. All
threads have the same bits of `|r|` and `|b|`, so all of them leave the loop together, and each
barrier still gets all threads. A barrier after the loop keeps `r` as it is until each warp has read
it for the test (without it about 1 of 1e6 solves was wrong, 2027-01-02).

The scalars of the iteration are in the registers of each thread. At the end thread 0 writes
them to `scalars` (5,) fp32: `RHO`, `ALPHA`, `OMEGA`, `BETA`, and `DONE`, the count of
iterations. A denominator of zero gives a scalar of zero (the breakdowns of steps
2b and 2e of the source): the branch is in the kernel, not on the host.
"""

import warp as wp

RHO = wp.constant(0)
ALPHA = wp.constant(1)
OMEGA = wp.constant(2)
BETA = wp.constant(3)
DONE = wp.constant(4)

BLOCK = 1024
"""The threads of the one block of `solve_block` (the CUDA limit). Measured on the RTX 5060 Ti with
a test kernel of 20 products of this form (R 195, 224, 312): 1024 threads are 1.05 to 1.24 times
faster than 512."""
LANES = wp.constant(32)
"""The threads of a CUDA warp."""
PRODUCT_COLUMNS = wp.constant(8)
"""The column loads in flight of one lane in a product or a scalar product (the loop over
them is unrolled)."""
PRODUCT_ROWS = 4
"""The rows of one warp at a time in a product (the four components of a `vec4`)."""


# The barrier of the block (CUDA `__syncthreads`): after it, each thread of the block sees the
# writes to global memory that the threads of the block made before it.
@wp.func_native("""
#if defined(__CUDA_ARCH__)
__syncthreads();
#endif
""")
def block_sync():
    ...


# The index of the thread in its block. `solve_block` has one block, so this is the index of the
# thread in the launch (as `wp.tid()`, with the type `int`).
@wp.func_native("""
#if defined(__CUDA_ARCH__)
return (int)threadIdx.x;
#else
return 0;
#endif
""")
def block_thread() -> int:
    ...


# The sum of `value` over the 32 lanes of the warp, in a fixed butterfly. Each lane gets the same
# bits (the two lanes of a pair add the same two values). All 32 lanes must call it together.
@wp.func_native("""
#if defined(__CUDA_ARCH__)
float total = value;
total += __shfl_xor_sync(0xffffffffu, total, 16);
total += __shfl_xor_sync(0xffffffffu, total, 8);
total += __shfl_xor_sync(0xffffffffu, total, 4);
total += __shfl_xor_sync(0xffffffffu, total, 2);
total += __shfl_xor_sync(0xffffffffu, total, 1);
return total;
#else
return value;
#endif
""")
def lane_sum(value: wp.float32) -> wp.float32:
    ...


@wp.func
def block_product(
    matrix: wp.array2d(dtype=wp.float32),
    vector: wp.array(dtype=wp.float32),
    out: wp.array(dtype=wp.float32),
    tid: int,
):
    """`out = matrix @ vector`, by all threads of the block, for a square `matrix` (R, R): the
    count of columns is `matrix.shape[0]`. Put a barrier after it, before a read of `out`."""
    rows = matrix.shape[0]
    last = rows - 1
    lane = tid % LANES
    warps = BLOCK // LANES
    for base in range((tid // LANES) * PRODUCT_ROWS, rows, warps * PRODUCT_ROWS):
        q1 = wp.min(base + 1, last)
        q2 = wp.min(base + 2, last)
        q3 = wp.min(base + 3, last)
        total = wp.vec4(0.0)
        for start in range(lane, rows, LANES * PRODUCT_COLUMNS):
            for u in range(PRODUCT_COLUMNS):
                j = start + LANES * u
                k = wp.min(j, last)
                term = wp.vec4(matrix[base, k], matrix[q1, k], matrix[q2, k],
                               matrix[q3, k]) * vector[k]
                total = total + wp.where(j <= last, term, wp.vec4(0.0))
        s0 = lane_sum(total[0])
        s1 = lane_sum(total[1])
        s2 = lane_sum(total[2])
        s3 = lane_sum(total[3])
        if lane == 0:
            out[base] = s0
            if base + 1 <= last:
                out[q1] = s1
            if base + 2 <= last:
                out[q2] = s2
            if base + 3 <= last:
                out[q3] = s3


@wp.func
def warp_dot(a: wp.array(dtype=wp.float32), b: wp.array(dtype=wp.float32), lane: int):
    """`a . b` in one warp, with the same bits in each lane and in each warp."""
    count = a.shape[0]
    last = count - 1
    total = wp.float32(0.0)
    for start in range(lane, count, LANES * PRODUCT_COLUMNS):
        for u in range(PRODUCT_COLUMNS):
            j = start + LANES * u
            k = wp.min(j, last)
            total = total + wp.where(j <= last, a[k] * b[k], 0.0)
    return lane_sum(total)


@wp.func
def warp_dots(a: wp.array(dtype=wp.float32), b: wp.array(dtype=wp.float32), lane: int):
    """`(a . b, a . a)` in one warp: the two sums in the same loop, each as `warp_dot`."""
    count = a.shape[0]
    last = count - 1
    ab = wp.float32(0.0)
    aa = wp.float32(0.0)
    for start in range(lane, count, LANES * PRODUCT_COLUMNS):
        for u in range(PRODUCT_COLUMNS):
            j = start + LANES * u
            k = wp.min(j, last)
            use = j <= last
            ab = ab + wp.where(use, a[k] * b[k], 0.0)
            aa = aa + wp.where(use, a[k] * a[k], 0.0)
    return lane_sum(ab), lane_sum(aa)


@wp.kernel(launch_bounds=BLOCK)
def solve_block(
    matrix: wp.array2d(dtype=wp.float32),
    preconditioner: wp.array2d(dtype=wp.float32),
    right: wp.array(dtype=wp.float32),
    start: wp.array(dtype=wp.float32),
    iterations: int,
    tolerance: wp.float32,
    x: wp.array(dtype=wp.float32),
    r: wp.array(dtype=wp.float32),
    shadow: wp.array(dtype=wp.float32),
    p: wp.array(dtype=wp.float32),
    v: wp.array(dtype=wp.float32),
    y: wp.array(dtype=wp.float32),
    s: wp.array(dtype=wp.float32),
    z: wp.array(dtype=wp.float32),
    t: wp.array(dtype=wp.float32),
    scalars: wp.array(dtype=wp.float32),
    residual: wp.array(dtype=wp.float32),
):
    """The whole solve (the steps are in the docstring of `solve`). `start` can be `x`: the
    product `A start` ends at a barrier before the first write of `x`."""
    tid = block_thread()
    lane = tid % LANES
    rows = r.shape[0]

    # Step 1: x = start, r = b - A x, r0 = r, p = v = 0, rho = alpha = omega = 1.
    block_product(matrix, start, r, tid)
    block_sync()
    for i in range(tid, rows, BLOCK):
        value = right[i] - r[i]
        r[i] = value
        shadow[i] = value
        x[i] = start[i]
        p[i] = 0.0
        v[i] = 0.0
    block_sync()
    rho = wp.float32(1.0)
    alpha = wp.float32(1.0)
    omega = wp.float32(1.0)
    beta = wp.float32(0.0)
    done = wp.int32(0)
    bb = warp_dot(right, right, lane)
    enough = tolerance * tolerance * bb

    for _ in range(iterations):
        # Step 2a: stop when |r| <= tolerance |b|. A value that is not finite does not stop the
        # iterations: they carry it into `x`, and the step gives its fault.
        if wp.isfinite(enough) and warp_dot(r, r, lane) <= enough:
            break
        done = done + 1
        # Step 2b: rho_k = r0 . r; beta = (rho_k / rho_k-1) (alpha / omega), 0 when rho_k-1
        # or omega is 0.
        rho_k = warp_dot(shadow, r, lane)
        beta = wp.float32(0.0)
        if rho != 0.0 and omega != 0.0:
            beta = (rho_k / rho) * (alpha / omega)
        rho = rho_k
        # Step 2c: p = r + beta (p - omega v).
        for i in range(tid, rows, BLOCK):
            p[i] = r[i] + beta * (p[i] - omega * v[i])
        block_sync()
        # Step 2d: y = M p, v = A y.
        block_product(preconditioner, p, y, tid)
        block_sync()
        block_product(matrix, y, v, tid)
        block_sync()
        # Step 2e: alpha = rho / (r0 . v), 0 when r0 . v is 0.
        denominator = warp_dot(shadow, v, lane)
        alpha = wp.float32(0.0)
        if denominator != 0.0:
            alpha = rho / denominator
        # Step 2f: s = r - alpha v.
        for i in range(tid, rows, BLOCK):
            s[i] = r[i] - alpha * v[i]
        block_sync()
        # Step 2g: z = M s, t = A z; omega = (t . s) / (t . t), 0 when t . t is 0.
        block_product(preconditioner, s, z, tid)
        block_sync()
        block_product(matrix, z, t, tid)
        block_sync()
        ts, tt = warp_dots(t, s, lane)
        omega = wp.float32(0.0)
        if tt != 0.0:
            omega = ts / tt
        # Steps 2h and 2i: x = x + alpha y + omega z, r = s - omega t.
        for i in range(tid, rows, BLOCK):
            x[i] = x[i] + alpha * y[i] + omega * z[i]
            r[i] = s[i] - omega * t[i]
        block_sync()

    # Step 3: r = b - A x; residual = |r| / |b| (2-norms), 0 when |b| is 0. The barrier first: a
    # warp that left the loop at the stop test must not write `r` while another warp reads it there.
    block_sync()
    block_product(matrix, x, r, tid)
    block_sync()
    for i in range(tid, rows, BLOCK):
        r[i] = right[i] - r[i]
    block_sync()
    rr = warp_dot(r, r, lane)
    if tid == 0:
        value = wp.float32(0.0)
        if bb != 0.0:
            value = wp.sqrt(rr) / wp.sqrt(bb)
        residual[0] = value
        scalars[RHO] = rho
        scalars[ALPHA] = alpha
        scalars[OMEGA] = omega
        scalars[BETA] = beta
        scalars[DONE] = float(done)
