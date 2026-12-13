# The preconditioner made again on the device

Date: 2026-12-12. Status: approved by Denis on 2026-12-13 (decisions D1 and D2 of section 7).
The build is on the branch `precond-device`. Not on `main` yet.

This design changes one rule of the Warp engine: how the preconditioner of the solve is made
again in a march. It amends design 19.27 decision 5 and the stage 5 decision "rebuild on a
missed band" (`2026-11-19-simulator-design.md`, block "Decision D-a"). It closes point 1 of
"Open, for Denis" in section 14 of the sea design (`2026-12-11-sea-design.md`).

## 1. Why

Denis, 2026-12-12: "the goal is real-time, with wave". Today a march in a sea does not hold real
time. With the sea of the gate case (450 components) 31 of 1000 steps run again with a new
preconditioner that the host makes in 72 ms. The worst step is 151 ms and the march is 1.5 s
behind real time at its worst (MiniPOC, body held, measured).

He asked which way fits stage 8 best (foils that leave the water). There a ring that goes dry
or wet is the usual case. So the repair must be cheap on each such step.

## 2. What the study measured

Records: `~/claude-scratch/2026-12-12/rebuild-study/report.md` (part 1) and
`~/claude-scratch/2026-12-12/precond-plan/prototype-report.md` (part 2, a prototype in the real
graph; branch `precond-prototype`, not for `main`).

- The preconditioner is the block Jacobi of 19.27 decision 5: the inverse of the own block of
  each rigid group. The MiniPOC has 224 rings in blocks of 128, 48 and 48.
- A solve misses `RESIDUAL_BAND` when a ring went dry or wet since the preconditioner was made.
  It does not miss because the plane moved: with each foil deeper than 30 mm, a preconditioner
  made 236 mm and 180 mrad away holds. 66 of 78 misses had a change of the dry set.
- These ways fail (measured): more iterations with the old preconditioner (30 iterations leave
  5 of 31 misses), a preconditioner made ahead at a predicted pose, a preconditioner with no
  pose.
- The inverse of the own blocks of the matrix that the device made for the step gives 0 misses
  with the 5 iterations of today.

## 3. The rule

Only with the cut (`free_surface` not `"none"`). A craft with `"none"` gets no new launch and
keeps each bit.

1. **One kernel makes the blocks again on the device.** Input: the matrix of the step after
   its last change (`launch_dry_matrix`). Output: the own block of each group that it makes
   again, in `Solver.preconditioner`. Method: Gauss-Jordan on the block with the identity
   beside it, with a row pivot, fp32, one thread block for each rigid group. A block that it
   cannot invert (a pivot that is 0 or not finite, or a result that is not finite) becomes the
   identity: the rule of `solve.finite_inverse`.
2. **Trigger 1, in the step: the dry set of a group changed.** The engine keeps, with the
   preconditioner, the dry flags at which it was made. Before the solve the kernel compares
   them with the dry flags of the step, group by group. A group with a difference gets its
   block again. A group with no difference is not touched: the kernel returns at once and the
   bits of the step are those of today.
3. **Trigger 2, the repair: the solve missed the band.** The hold on a missed band stays (the
   gate, `hold_on_band`, at most one more run of the step). The second run sets a force flag:
   the kernel makes each block again from the matrix of the step. The host no longer makes
   `group_inverse` for a repair.
4. **The first step of a state does not change.** It makes `group_inverse` on the host, as
   today. So a march that has no dry-set change and no miss keeps each bit.
5. **The state.** The preconditioner, the dry set at which it was made and the place
   (`preconditioned_at`) travel together: in a copy, in the host form, and when the engine
   changes from one state to another. A step with a fault changes nothing of the state. An old
   host form with a preconditioner and no dry set gets the dry set of the host cut at its
   `preconditioned_at`.
6. **Health.** `PRECONDITIONER_LINE` is given for a step that ran again, as today. A block
   made again in the step (trigger 1) gives no line: it is the usual work of a step near the
   surface. The step output holds the count of blocks made again.

Sources (read in the corpus, 2026-12-12). The block Jacobi form is 19.27 decision 5 (not
changed). `norton1999` section 5.5 names the method ("The Gauss-Jordan algorithm which finds
the inverse") and shows the matrix with a right side beside it (eq. 5.18); it does not give the
steps. `ascher1998` section 3.4 gives the row pivot for the LU decomposition ("partial pivoting
must be applied", "permuting rows of A to enhance stability"); the same pivot is used here. So
the steps of the kernel are a designer choice with no source in the corpus; they are checked
against the fp64 inverse of `numpy.linalg.inv` (section 4). The trigger "the dry set changed"
and the count of one repair run have no source: designer choices, with the measured numbers of
section 4. Cost if wrong: a step keeps `RESIDUAL_LINE`, as today.

## 4. Measured with the prototype

MiniPOC, 6 m/s, body held at 0.15 m, wave planes, 1000 steps of 5 ms, 3 runs. This case is
harsh: the plane moves from -0.01 to 0.30 m, so the foils leave the water.

The basis of each time here is `engine.step` (the device step alone). The gate of 4 ms (check
S1) is on the basis of `sim.advance` with the host work of the sea in series: add about 0.38 ms
and about 0.40 ms (estimate, from the numbers of sea design section 14). On that basis the
median step with the sea of 450 components is about 3.8 ms, a step that runs again is about
8.3 ms, and a step where the block of 128 rings is made again is about 5.0 to 5.3 ms (all
estimates). The march then wins back about 1.2 ms in each usual step, not 2 ms.

| case | steps that ran again | worst step (ms) | largest lag behind real time |
|---|---|---|---|
| sea of 450 components, today | 31 | 151 | 1529 ms |
| the same, this design | 10 | 7.5 | 2.5 ms |
| the same sea, 2 times the height, today | 114 | 186 | 8209 ms |
| the same, this design | 21 | 8.2 | 3.2 ms |
| sea of 675 components, today | 54 | 170 | 2999 ms |
| the same, this design | 15 | 7.6 | 2.6 ms |
| calm water, heave of 120 mm at 1 Hz, today | 10 | 131 | 126 ms |
| the same, this design | 10 | 6.9 | 1.9 ms |
| coupled lift (part B), sea of 450, today | 6 | 106 | 161 ms |
| the same, this design | 2 | 7.8 | 2.8 ms |
| kitefoil (one block of 195 rings), today | 90 | 157 | 3200 ms |
| the same, this design | 1 | 7.2 | 4.9 ms |

- No step is left outside `RESIDUAL_BAND` in any case. The identity rule did not fire.
- The median step does not change (2.98 ms in the sea of 450 components). A step where the
  kernel has nothing to do costs 0.021 ms more (range 0.016 to 0.023, 3 runs).
- A step where the block of 128 rings is made again takes 4.2 to 4.5 ms: above the gate of
  4 ms, below the step of 5 ms. In the sea of 2 times the height there are 67 such steps in
  1000. The kernel with all three blocks takes 1.18 ms; the kitefoil block takes 4.27 ms.
- The fp32 inverse against the fp64 inverse of the same blocks: median 8.9e-9, worst 4.9e-7
  (relative, 191 blocks of one run).
- The read of the new preconditioner back to the host: 0.078 ms (median), only on these steps.
- 6 iterations in place of 5 take away 2 to 3 of the steps that run again. Not worth a change
  of each Warp result. Not in this design.
- The trigger "each step" removes each step that runs again, but each step then takes 4.1 to
  4.4 ms. Not in this design.

## 5. What changes for a stored result

One whole `pixi run test-all` on the prototype: 3967 passed, 8 failed.

- **No stored value that this pass reads moved.** The six Warp flights of the typed-craft
  baseline pass digest for digest; the reference store is not touched.
- Not run on the prototype: the tier `test-reference` (by hand, it compares the device runs
  with a live reference) and the sea record (`docs/validation/sea.json`: its part P2 is a Warp
  run; each of its 40 entries has 0 steps that ran again, so only a dry-set change can move
  it). The plan runs P2 again (17 s) and compares.
- 7 failures are tests of the old rule (the lists of steps that run again, the tests "a step
  that ran again leaves no trace", the test of a repair that cannot fix a miss). The plan
  writes the new rule for each one; it does not only delete them.
- 1 failure was a fault of the prototype (a writable module value), fixed there.

What does change: a Warp march where a ring goes dry or wet, or where a step runs again. Its
residual stays in `RESIDUAL_BAND` (measured). The size of the change of its loads is not
measured for the device kernel; part 1 of the study measured at most 9e-6 (relative, on the
circulation) for the host form of the same inverse, so this is an estimate. The plan measures
it. A march with each foil deep keeps its bits.

## 6. Stated limits

- No measured way gives each step under 4 ms. This design gives a median step that does not
  change, steps of 4.2 to 4.5 ms where the large block is made again, and steps of 7 to 8 ms
  where a step runs again (2 to 21 in 1000 steps in the harsh cases).
- A craft with a larger rigid group pays more: the kernel time grows with the cube of the
  block size (195 rings: 4.27 ms).
- A faster kernel (shared memory, blocks in registers) is an estimate only (0.2 to 0.5 ms). It
  is not in this design.
- Not measured: the POC craft, the kitefoil with section tables and the wave part, a free
  flight in a sea (plan C of the sea design measures it in its check S2), runs longer than
  1000 steps.

## 7. Decisions for Denis

**D1. The acceptance band for real time (a designer band; the check S2 of plan C reads it).**
My proposal, for the gate case (MiniPOC, the sea of 450 components, step of 5 ms):

- the median step is under the gate of 4 ms (as today);
- no step is above 2 steps of time (10 ms);
- the march is never more than 2 steps (10 ms) behind real time.

Against it: 2.98 ms, 7.5 ms and 2.5 ms measured with the prototype on the basis of
`engine.step`, body held. On the basis of the gate (`sim.advance`, host sea work in series):
about 3.8 ms, 8.3 ms and 3.3 ms for one step that runs again, more when two come close
(estimates). The verdict comes from the check S2 of plan C (a free flight in a sea), not from
this design. The other choice, "each step under 4 ms", is not reached by any measured way.

**D2. The rule on the path with no sea.** This design puts the rule on each march with the
cut, with or without a sea (a take-off and a touch-down pass the surface in calm water too:
the calm heave case goes from 131 ms to 6.9 ms). The cost is section 5: no stored value of
today moves. The other choice is the sea graph only.

**Answers of Denis (2026-12-13): "1 ok, 2 ok, 3 ok subagent".**

- D1: the band is approved as proposed (median step under 4 ms; no step above 10 ms; never
  more than 10 ms behind real time). The verdict stays with the check S2 of plan C.
- D2: the rule is on each march with the cut, with or without a sea.
- The build is subagent-driven, from the plan
  `docs/superpowers/plans/2026-12-12-preconditioner-on-device.md`.
