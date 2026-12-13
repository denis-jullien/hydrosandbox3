# Stage 5 decisions: the follow-up work (short design)

Date 2026-12-09. Status: APPROVED by Denis ("as proposed except the wave table range, widen"),
on the 15 items of design 19.39 "Waits for Denis".

## Intent

Close the open items of stage 5 so that the free surface serves the two goals of the stage:
accurate controller authority near the ride height, and an accurate flight envelope that
includes the take-off and low speed.

## Decisions

| Item of 19.39 | Decision |
|---|---|
| 1 W5 below `Fn_c` 2.2 | WIDEN the project table (option c). |
| 2 W3 wording | W3 compares the total free-surface drag (image + wave, Kutta-Joukowski) against `wu1953` D2 + D3 + D4 (record, no band, as before). |
| 4 dry set changes in a march | The Warp march makes the preconditioner again on a step whose solve misses `RESIDUAL_BAND`, and runs the step again (Denis 2026-12-09 in the build, decision D-a; it replaces the dry-set trigger, see How 2). |
| 5 no height state | Add the height as a state of the linear model, from a corpus source. |
| 6 prescribed "wave" from rest | Keep option (a): start from rest with `SEED_SKIPPED`. |
| 3, 7, 8, 10, 15 | Accepted as stated limits. |
| 12, 13, 14, the stated holders 5 to 8 | Accepted as built. |
| 9 | Closed by the final fix wave. |
| 11 Moth (M3) | Not a free-surface item; a separate look later. |

## How (the parts decided here)

1. **The wider table.** `U_LOW_MS` goes from 3.0 to 2.0 m/s (controller's call, no source:
   the table range is a numerical choice). Then `b_max` = k0(2.0)·`DY_MAX_M` ≈ 2.54 > 2.13,
   which the W5 wing needs at `Fn_c` 1.6, and the crafts get the wave part down to about 2 m/s.
   `a_max` and `z_max` grow by the same rule (`_grid_range`, `_z_max`). The P4 low speeds of the
   crafts drop. Estimate: 600 to 800 MB and about 45 min of build on 22 cores. If the node count
   gives more than 800 MB, stop and report before the build. W2 runs again with its band of 1e-3.
   The W5 row at 1.6 is checked again: if it passes, its strict xfail goes; if not, the miss is
   recorded with its new cause.
   **As built (decision D-b, Denis 2026-12-09).** The first table of 2.0 m/s (a density 24,
   315 MB, 29 min) MISSED W2: worst 1.84e-3 (seed 0) and 3.16e-3 (seed 1). Measured cause: the
   a axis (the outer sinh cells, a 0.72 to 1.94, turn the phase by 0.6 to 1.2 rad per cell);
   the kernel is not at fault (a quadrature 4 times tighter agrees to 2.6e-14). Denis: "speed
   axis x2, 626 MB": `FULL_DENSITY[0]` 24 -> 48, 31.32 M nodes, 626 MB (measured, not the
   estimate), key df5ad1921a02, built in 3498 s (58 min) on 22 workers. W2 passes: worst
   5.38e-4, 5.06e-4, 4.87e-4 (seeds 0 to 2). The W5 result is in design 19.40.
2. **The preconditioner on a change of the dry set (replaced by D-a in the build).**
   The Warp march compares the dry set of the
   step with the dry set of the preconditioner. On a change, it makes the preconditioner again,
   as `group_inverse(pose=...)` does at the start. First measure what reading the dry set costs
   on a normal step (a host sync). If it adds time to a step with no change, stop and report
   before the change: the S1 gate is already missed. The check is the residual of the crossing
   march: 1.0e-1 now, and inside `RESIDUAL_BAND` after the change.
   **Replaced in the build (decision D-a, Denis 2026-12-09): a rebuild on a missed band.** The
   dry-set trigger was measured and cannot meet the band: on the fast crossing, steps 10 and 11
   miss (up to 1.7e-3) before the dry set changes (the part is shallow, `SHALLOW_PART`); on the
   slow crossing 15 steps miss, worst 3.6e-2. So when the solve of a step misses
   `RESIDUAL_BAND`, the march makes the preconditioner again at the present pose and runs the
   step again, at most one time; if the step still misses, `RESIDUAL_LINE` stays. Result: the
   crossing worst 3.5e-6 (was 1.0e-1), 3 rebuilds of about 70 ms each. A normal step costs
   +0.007 ms (4.249 -> 4.256 ms, interleaved), inside the spread of 0.011 ms set before the
   change. *Amended by design 19.43 (2026-12-13):* the device makes the blocks again on a dry-set
   change and on a missed band; the host no longer makes `group_inverse` for a repair
   (`2026-12-12-preconditioner-on-device-design.md`). The numbers above are before 19.43.
3. **The height state.** The sources are `kim2004` (j_oceaneng_02_0042004, state z, θ, ż, θ̇),
   `chatzakis2004` (heave-pitch state-space), `steinert2026` (h, the height of the CG above
   water, as a state of a 6-DoF foiling model) and `bencatel2021` (ride height as the output).
   The height rate comes from the body velocities and the attitude, by the kinematic relation
   of the source used: cite its equation. The model gets `flight.height` as a state where the
   Jacobian has a height column, and `NO_HEIGHT_STATE` goes. `HEIGHT_STEP_M` (1 mm) stays a
   step with no source.
   **As built.** The height rate is the down row of `fossen2011` Eq. 2.20 / 2.23 at the body
   origin (no lever arm), with the sign of `flight.height` (positive up); `steinert2026` and
   `kim2004` support the state. The height is the ninth state, last; with `"none"` the model
   keeps its eight states and its bits.
4. **W3.** The record keeps its rows and states the total ratio first (today 0.982 at `Fn_c`
   1.6, 0.980 at 3.2 and 0.973 at 6.4); W3 stays "record, no band" (free-surface design 8). The
   spec text of W3 changes the same way, with KJ/D4 kept as a second line. The values on the
   new table are in design 19.40.

## Non-goals

- No change to `wave_kernel.py` (the table key changes by the grid only).
- No kernel fusion (the next piece of work, after this one).
- The Moth M3 look.

## Cost

One more ruled baseline change: the wave keys (new table), the keys of the linear model (height
state), and the record. It is made one time, in the last task.
