# Step time: kernel joining (short design)

Date 2026-12-10. Status: written after Denis's "yes" to approach A with a measure-only look at the
wake sum (B) and the table read (C). Waits for his approval of this text.

## Intent

The S1 gate of stage 5: the median step of the MiniPOC craft file at 6 m/s with `"wave"` and
`lift="factors"` (`scripts/measure_step.py`) under 4 ms. Today 4.274 ms (19.40). The step must lose
about 0.27 ms. Results may change inside the band of 19.40 item 3 (Denis 2026-12-10).

## What was measured (nsys, node trace of the graph, 1000 steps; `~/claude-scratch/2026-12-10/table-time/`)

| part | us a step | share | launches a step |
|---|---|---|---|
| `wake_chunks` (wake sums) | 1943 | 45 % | 6 |
| the Bi-CGSTAB solve (`product` 388, `first`/`final_residual` 39, `rho_beta`, `alpha_of`, `omega_of` 78, the vector updates) | about 520 | 12 % | 53 (3 + 10 x 5) |
| `induced_total`, `image_total`, `induced_chunks` (velocity sums and their totals) | 466 | 11 % | 14 |
| `wave_pairs`, `wave_middle`, `wave_right` | 277 | 6 % | 4 |
| the cut (`cut_parts`, `cut_fraction`, `cut_rows`) | 151 | 4 % | 3 |
| 60 small kernels (each under 10 us) | 254 | 6 % | 92 |
| gaps between kernels (graph span 4274 minus kernel sum 3641) | 633 | 15 % | |

147 launches a step. Two facts from the code (`solver/device/_solve_kernels.py`):

- `product` gives one thread to each row of the matrix. The 32 threads of a warp read 32 rows,
  so each read of a warp touches 32 cache lines (not coalesced). It runs 20 times a step.
- `rho_beta`, `alpha_of` and `omega_of` make a scalar product in one thread over all rings.

## Approaches (Denis chose A, with B and C as measurements)

- **A. Fewer launches and better reads in the chain of small kernels** (chosen). Removes gaps and
  launch cost; the order of some sums changes (inside the band).
- **B. The wake sum** (45 %). Joining does not change it. Measure only in this work: why it is slow
  (memory, arithmetic, occupancy). A change to it is a later design.
- **C. The table read** (`wave_pairs`, +14.4 us from the a density 48). Try only the forms that keep
  the bits (one 16 B load of four values, or another axis order); keep one only if it gains.
- Not chosen: fewer solver iterations or a looser tolerance (a change of the results beyond the
  band); a graded a axis (new table values, a separate item with W2).

## The design

Each lever is a separate step with its own measurement (interleaved A/B, the spread given). A
lever that does not make the S1 median faster by more than its spread is not kept.

- **A1. The solve in one kernel.** The whole Bi-CGSTAB solve of a step (`launch_solve`: the first
  residual, 5 iterations, the final residual and its norm) in one kernel with one thread block,
  with block-wide sums and a block barrier between the stages (Warp `launch_tiled` and tile
  operations, or the builder's equal form). The algorithm, the iteration count and the zero
  denominator rules stay; the order of the sums changes. Estimate (not measured): 0.4 to 0.6 ms
  less (53 launches and their gaps go; the matrix of about 440 x 440 fp32, 0.77 MB, stays in L2).
  The captive solve uses the same kernel.
- **A2. Coalesced matrix products** if A1 is not kept: one warp (or tile) to each row, so that a
  warp reads one row in order. Estimate: most of the 388 us of `product`.
- **A3. Joined chains.** From the trace, the chains of small kernels with the same launch size and
  no dependency across threads (each thread reads only what it or an earlier kernel of the same
  thread wrote) become one kernel. The totals (`induced_total`, `image_total`) join their
  consumer where the consumer has the same launch size. The builder lists the chains first, with
  their time and the gaps between them, and picks the largest.
- **B1. A profile of `wake_chunks`.** Measure only: the time against the count of ring segments
  and of points, the occupancy and the registers (from the compiled kernel), and a bound by hand
  (bytes and operations). Nsight Compute (`ncu`) is not installed; nsys has no counters for one
  kernel. If the builder needs `ncu`, it asks first (an install on the machine).
- **C1. The table read.** A prototype of the 16 B load (four of the five values; the fifth from a
  second array) and of the b-innermost layout, both with the same values. Kept only if the S1
  median gains more than its spread and the bits of the table reads stay the same.

### Accuracy

- The band of 19.40 item 3 for each kept lever: loads and flow 1e-4 of the largest value of the
  group; Jacobian 1e-4 relative; eigenvalues 1e-3 absolute; trim angles 1e-5 rad; settle count
  15 steps; values near zero 1e-3 absolute. A lever outside the band stops and goes to Denis; no
  row is made wider.
- The twin bands (Warp against the reference engine) and the record tests do not change.
- `RESIDUAL_BAND` (1e-5) and the rebuild rule of D-a: the residual of the solve must stay in the
  band as today (the crossing march of `test_cut_twin.py`: worst 6e-6, rebuilds at 10 12 13 27 28
  32). A change of the rebuild steps is recorded.
- One ruled baseline change at the end, with a digest per craft and the largest change of each
  group (route (a) of 2026-12-07).

### Gate and record

- Gate: the S1 median under 4 ms, three runs on the final tree. The boat and the kitefoil not more
  than 5 % slower (the rule of 2026-12-07).
- Record: `docs/validation/step_time.md` gets a section with the split before and after (nsys,
  node trace), the gain of each lever, and the measurements of B1.

## Constraints

- Warp 1.19, fp32, one captured graph a step, no allocation in the graph, a fixed order in each
  sum (two runs give the same bits).
- The reference engine does not change. No change of the model, the iteration count or a tolerance.
- Focused tests per step; the whole tiers one time on the final tree; no new test above about 10 s.
- One shared GPU: leave 1 GB free.

## Left to the builder

- The form of the one-block solve (tile operations or a plain block kernel), and the block size.
- Which chains of A3, from the trace.
- The order of the levers after A1.

## Not in this design

- A change of the wake sum (B is a measurement only).
- A graded a axis of the wave table.
- The 99th percentile and low speeds as gates.
