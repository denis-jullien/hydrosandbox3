# Kernel joining: implementation plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** The S1 median step (MiniPOC craft file, 6 m/s, `"wave"`, `lift="factors"`) under 4 ms
(today 4.274 ms), with results inside the band of 19.40 item 3.

**Architecture:** Levers on the Warp step graph, each measured alone and kept only if it gains more
than its spread: the Bi-CGSTAB solve in one kernel (A1, or coalesced products A2), joined chains of
small kernels (A3), a same-bits table read (C1); a measure-only profile of the wake sum (B1); then
the gate, the record and one ruled baseline change.

**Tech Stack:** Python 3.14, NVIDIA Warp 1.19 (fp32, captured CUDA graph), nsys, pytest (pixi).

**Spec:** `docs/superpowers/specs/2026-12-10-kernel-joining-design.md` (approved 2026-12-10).

## Global Constraints

- Band (19.40 item 3): loads and flow 1e-4 of the largest value of the group; Jacobian 1e-4
  relative; eigenvalues 1e-3 absolute; trim angles 1e-5 rad; settle count 15 steps; values near
  zero 1e-3 absolute. Outside the band: stop and report to Denis. No band or row is made wider.
- The twin bands (Warp against reference), the record tests and `RESIDUAL_BAND` (1e-5) do not change.
- No change of the model, of `ITERATIONS` (5), of any tolerance, or of the reference engine.
- A fixed order in each sum: two runs of the same case give the same bits.
- One captured graph a step; no allocation and no host read of a device value inside it.
- Measurement: interleaved A/B with `scripts/measure_step.py` (and nsys node trace for the split),
  the spread given. A lever that does not gain more than its spread is reverted, and its numbers go
  in the record.
- Baseline: tasks 1 to 4 list the keys they change (by prefix, with a count) and do not update;
  task 5 makes one ruled change (route (a), digest per craft, largest change of each group).
- Heavy jobs one at a time under `systemd-run --user --scope -q -p MemoryMax=16G -p MemorySwapMax=0`;
  leave 1 GB of GPU memory free. Focused tests per task, each under about 10 s; whole tiers once at
  the end. Commits: one line with facts and numbers, no trailer lines. Text: ASD-STE100.

## Review Focus

1. A solve whose denominators are 0 (right side 0, preconditioner 0): no NaN, the start kept, as today.
2. The captive solve (from zero, `steady_inverse`) and the march solve share the new kernel: both in band.
3. The crossing march of `test_cut_twin.py`: every step still in `RESIDUAL_BAND`; any change of the
   rebuild steps (today 10 12 13 27 28 32) is recorded.
4. Crafts of other sizes (boat, kitefoil, POC: ring counts other than the MiniPOC): the one-block
   kernel works for each, or refuses with a clear message at build.
5. Two runs give the same bits; the graph still captures.

---

### Task 1: The solve in one kernel (A1; A2 if A1 is not kept)

**Files:** `src/hydrosandbox/solver/device/solve.py` (`launch_solve`), `_solve_kernels.py`;
tests `tests/solver/device/test_solve.py`.

- [ ] **Step 1: Measure before** (S1 median, three interleaved runs; nsys split of the solve) on the
  base commit. Save to `~/claude-scratch/2026-12-10/kernel-joining/before/`.
- [ ] **Step 2: Tests.** `test_the_one_kernel_solve_is_in_the_band_of_the_old_solve` (the old
  launches kept in the test module as the oracle: circulation 1e-4 of the largest value, residual
  in `RESIDUAL_BAND` on the boat and MiniPOC states of `test_solve.py`); the tests of Review Focus
  1, 2, 4, 5.
- [ ] **Step 3: Implement** the one-block solve (`launch_tiled` and tile operations, or a plain
  block kernel with block barriers): same algorithm, same zero rules, same `ITERATIONS`.
- [ ] **Step 4: Measure after** (interleaved A/B). If the gain is not above the spread, revert and
  build A2 (one warp or tile to each row of `product`) the same way.
- [ ] **Step 5: Run** `test_solve.py`, `test_captive.py`, `test_step.py`, `test_cut_twin.py`,
  `test_wave_twin.py`; list the changed baseline keys.
- [ ] **Step 6: Commit** `kernel joining 1: solve in one kernel (<launches> -> <n> launches); S1 <before> -> <after> ms (spread <s>); circulation max rel <e>`

### Task 2: Joined chains (A3)

**Files:** `src/hydrosandbox/solver/device/` (the kernels of the chains the builder picks).

- [ ] **Step 1: List the chains** from the nsys trace of the task 1 tree: kernels in sequence with
  the same launch size and no read across threads; and totals (`induced_total`, `image_total`)
  that can join their consumer. Give each chain its kernel time and the gaps it would remove.
- [ ] **Step 2:** For the largest chains (most gap removed first), join, test the bits or band,
  measure interleaved; keep or revert each one.
- [ ] **Step 3: Run** the device twin and step tests; list the changed baseline keys.
- [ ] **Step 4: Commit** one commit per kept chain: `kernel joining 2<x>: <chain> joined (<n> launches less); S1 <a> -> <b> ms`

### Task 3: The table read (C1)

**Files:** `src/hydrosandbox/solver/device/surface.py` (`device_table`), `_surface_kernels.py`.

- [ ] **Step 1:** Prototype the 16 B load of four of the five values (the fifth from a second array).
  Same table values; the reads of `wave_pairs` must give the same bits (test).
- [ ] **Step 2:** Measure interleaved; keep only if S1 gains more than the spread. If not, try the
  b-innermost layout the same way.
- [ ] **Step 3: Commit** or record the revert: `kernel joining 3: table read <form>; wave_pairs <a> -> <b> us; same bits`

### Task 4: The profile of the wake sum (B1, measure only)

**Files:** none in `src/`; scripts and output in `~/claude-scratch/2026-12-10/kernel-joining/wake/`.

- [ ] **Step 1:** Time `wake_chunks` against the counts (segments, points, live rows) at 4.5, 6 and
  8 m/s; read the registers and occupancy from the compiled kernel; make a bound by hand (bytes and
  operations per pair). If `ncu` is needed, STOP and ask (an install on the machine).
- [ ] **Step 2:** Write the findings (cause, and the levers a later design could take, with an
  estimate each). No code change.

### Task 5: Gate, record and the baseline change

**Files:** `docs/validation/step_time.md` and `.json`, `tests/baseline/` (one ruled change),
`docs/superpowers/specs/2026-12-10-kernel-joining-design.md` (Results),
`docs/superpowers/specs/2026-11-19-simulator-design.md` (19.40 S1 line or a new short entry).

- [ ] **Step 1:** The gate: three runs of the S1 median on the final tree; boat and kitefoil not more
  than 5 % slower. If the gate is missed, record it as a miss with the numbers.
- [ ] **Step 2:** The record section: split before and after, the gain of each lever (kept and
  reverted), the findings of task 4.
- [ ] **Step 3:** One ruled baseline change (route (a)), a digest per craft, the largest change of
  each group, each inside the band.
- [ ] **Step 4:** The Results block of the design and the design entry.
- [ ] **Step 5: Commit** `kernel joining 5: S1 <a>/<b>/<c> ms (gate 4 ms <PASS|MISS>); baseline <n> keys, max rel <e>`
