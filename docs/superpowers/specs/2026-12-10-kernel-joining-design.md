# Step time: kernel joining (short design)

Date 2026-12-10. Status: APPROVED by Denis ("yes", 2026-12-10), after his "yes" to approach A with a measure-only look at the
wake sum (B) and the table read (C). Built on the branch `kernel-joining`: see "Results".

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
- (settle row re-worded by Denis on 2026-12-10, "accept, re-word the row"; 19.41) A march that stops
  at another local dip of its settle measure is allowed when the Jacobian and the trim it gives stay
  in their band. Example: reference_boat `sim/warp/jacobian/steps` 5064 -> 5042; march 46 stops at
  108 steps, not 125; the cause is that the trim start moved 263 -> 264 steps; its Jacobian changes
  by 3.2e-05 and its trim by 1.8e-08 rad.
  The same text is in 19.40 item 3.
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

## Results (2026-12-10, branch `kernel-joining`)

The record: `docs/validation/step_time.md` (section "Kernel joining") and `step_time.json` (key
`kernel_joining`). Design entry: 19.41 of the simulator design.

- **The gate holds.** S1 (the MiniPOC craft file, 6 m/s, `"wave"`, `lift="factors"`, 0.15 m): 3.438,
  3.436 and 3.443 ms in three runs on the final tree, interleaved with the base df1b94c (4.264,
  4.273 and 4.282 ms). The gate is 4 ms; 19.40 gave 4.274 ms. Boat 1.300 to 1.305 -> 0.911 to 0.915
  ms, kitefoil 1.290 to 1.294 -> 0.979 to 0.981 ms (limit +5 %).
- **S1 by task.** Base 4.261 (task 1 A/B); task 1 3.840; task 2 3.525; task 3 3.436 ms.
- **Kept.** A1, the solve in one kernel: 53 -> 1 launches, 147 -> 95 a step, the solve kernel sum
  522 -> 102 us (task 1 trace), S1 -0.42 ms. It changes the order of the sums of the solve (the only
  lever that changes bits). A3 became a better read, not a join (task 2, ruled by the controller):
  the ten totals in blocks of 32, then one warp a point with a shared tile, 353 -> 39 us, S1 -0.32
  ms, same bits. C1, the table read with one 16 B load of four values and b innermost: `wave_pairs`
  228 -> 138 us, S1 -0.09 ms, same bits. A2 was not built (A1 was kept).
- **Not built.** The joins of A3: 9 launches less at about 0.7 us each, about 6 us in total,
  under the spread (14 to 23 us). B1 is a measurement only (next item).
- **B1, the wake sum (task 4, no code change).** `wake_chunks` is 1.95 ms of the S1 step. About
  33 G segment evaluations a second; 53 registers, 67 % occupancy. An estimate (a bound by hand
  with assumed peaks): about 8 % of the FP32 peak, 10 % of the SFU peak and 13 us of DRAM
  traffic a step. So it is not bound by memory
  or occupancy; the likely limit is the instructions of the IEEE divisions and square roots (an
  inference: `ncu` needs root). The host window between two graphs: S1 593 us, boat 266 us,
  kitefoil 218 us; about 0.24 ms of the S1 window does not feed the next step. `wave_pairs`
  with blocks of 128 or a register cap of 128 is slower: rejected.
- **The premise of the design was wrong.** The design put 633 us of "gaps between kernels" in
  the step and planned joins to remove them. The step is one captured graph of 99 nodes. About
  580 to 594 us of the 633 us is the time between two graphs: the host Python of the end of one
  step and the start of the next runs while the GPU waits. Inside the graph the gaps are about
  31 us. So joins cannot gain much here. The gain of this work came from coalesced reads and
  from more threads at work (A1, the totals, C1), not from fewer launches. After this work the
  gaps of the graph span are still 623 us a step (nsys, final tree).
- **Accuracy.** Only A1 changes results. Circulation 4.0e-07 of its largest value at most
  against the old solve; the residual stays in `RESIDUAL_BAND`; the rebuild steps of the
  crossing marches do not change ([10, 12, 13], [10, 12, 13, 27, 28, 32], [11, 13]). The twin
  bands did not change.
- **The baseline.** One ruled change (route (a): one `record.py --change sim/warp` run, written by
  `tests/baseline/changes/apply_change.py` with the prefixes of the change of stage 5, so that the
  digests cover the prefixes of the earlier sections; section of 2026-12-10 in
  `tests/baseline/rulings.md`, with a digest of each craft; guard 116 passed): 1156 keys below
  `sim/warp` of 6 crafts; outside `sim/warp` 0 changed, 0 new, 0 gone. Each row of 19.40 item 3, the
  largest change (margin = change / band): loads and flow 7.8e-05 of its group (0.78); Jacobian and
  linear model (`jacobian/matrix`, `linear/a`, `linear/b`) 6.2e-05 relative to the largest entry of
  the matrix (0.62); eigenvalues 7.9e-04 1/s (0.79); trim angles 5.3e-08 rad (0.01); values near
  zero 5.0e-04 N (0.50). Settle counts: trims -1 to +1 steps; Jacobians -22 to +2 steps in total,
  one march of reference_boat 125 -> 108 steps (the re-worded row, above). No row: the Jacobian
  spread changes by 0.109 (0.78 of its largest value), and `trim/conditioning` (7 keys, a solver
  diagnostic) by 1.2e-05 relative. Each other key goes to "loads and flow" by default (the advance
  states, the trim speeds, `nu` and the other states too): each is in band on its own key, at most
  9.8e-05 relative or at most 2.0e-05 absolute (the largest absolute change of the row is 6.7e-04
  N). `NONE_DIGESTS` of `tests/solver/device/test_image_twin.py` gets the digests of the new sum
  order with the same ruling.
- **The minors of the task 3 review** (e66a931, same bits): `device_table` refuses a device
  that is not CUDA; `DeviceTable` checks its layout (vec4 and fp32, one entry a node, contiguous,
  a 16 B start); the slab goes straight into the two host arrays (one to two slabs of 16 MB on
  the host, not about three).
- **Cold build.** With an empty Warp kernel cache the S1 build compiles 14 modules in 4.24 s
  (base: 12 modules, 2.78 s). The new variants: `_surface_kernels` and `_velocity_kernels` with
  blocks of 32 (0.82 s and 0.41 s), `_solve_kernels` with blocks of 1024 (0.43 s; base 0.09 s).
  A second pair of runs with new empty caches gave the same (2.82 s and 4.26 s).

**Decisions for Denis.**

1. **The next step-time design.** Two parts, both with the same bits:
   - the host work that does not feed the next step (`flap_section`, `drag_lines`, `Outputs`,
     the lines and copies of `finish`) runs while the GPU runs: about -0.24 ms on S1 (3.44 ->
     about 3.20 ms; estimate from the task 4 marks), about -0.05 ms on the boat and the
     kitefoil;
   - the wake-sum levers L1 (blocks of 128, -0.046 ms measured), L2 (one record for each
     segment) and L4 (the real and the image sums in one launch): about -0.3 to -0.5 ms
     together (estimate).
   Note: when the graph gets about 1.3 ms faster (estimate: graph 2.87 ms minus overlapped host work 1.57 ms), the host work that already
   overlaps the graph (1.57 ms) sets the step time.
2. **`ncu` as root.** The counters of `wake_chunks` and `wave_pairs` need root on this machine
   (`RmProfilingAdminOnly 1`). The command is in `~/claude-scratch/2026-12-10/kernel-joining/
   task4/report.md`. It replaces the bound by hand of B1 with measured counters.
3. **Fast math in the wake sum (L6). Taken, V1, Denis 2026-12-11.** -0.40 ms on S1 (one nsys
   run each, no A/B, no spread; a reciprocal form was not measured), but NOT the same bits: 1152
   of 2026 key arrays differ. It needs an A/B and a band check (19.40 item 3) before it can be
   kept. Outcome: a measure-only study (`~/claude-scratch/2026-12-10/fast-math/report.md`) did
   the A/B and the band check of three variants; Denis chose V1 ("v1"): `fast_math` on
   `_velocity_kernels` only. S1 3.441 -> 3.041 ms (21 times the spread); 1152 keys below
   `sim/warp` change in one ruled change (2026-12-11), each row in band (against main
   df1b94c: loads and flow 0.93 of the band). Design entry 19.42; record
   `docs/validation/step_time.md`, section "Fast math V1".
4. **The free-surface record (done on this branch, for his information).** Its S1 part was run again
   (commit dfabfb6, src of e66a931): "wave factors" 3.423 ms (stage 5: 4.279), "none factors" 1.940,
   "image factors" 3.179, "wave coupled" 3.672. `S1_RULING` now says that S1 passes after kernel
   joining. S2 was run again at 62872e6 (heave 4.30e-07, roll 3.35e-07); it was run again with fast
   math at 334a8c3 (19.42); the strict expected failure of `test_s1_wave_step_time_gate` is removed.
