# The step time of the MiniPOC: under 4 ms

Design: `docs/superpowers/specs/2026-12-07-step-time-design.md` (approved by Denis on
2026-12-07). Branch `step-time`, base 8159653, final tree 9b9817d. The numbers are in
`step_time.json` and in the files that it names.

After 9b9817d, the fix wave of the final review changed `segments.py` and `advance.py`. A line
that is side 0 or side 1 of more than one strip of one part is now not merged (before: an
error at the Warp build). No real craft has such a line: the segment tables of the 16 crafts of
the baseline are the same arrays before and after. The fault rule of `advance` changed only in
the path of an error in the window of the step. So no bit and no step time of this record
changes.

## The results in short

1. **The gate holds.** The median of `sim.advance` of the MiniPOC craft file at 6 m/s is
   2.534, 2.536 and 2.541 ms in three runs on the final tree. The gate is 4 ms. Before, it was
   4.529 ms.
2. **The boat and the kitefoil are faster.** Boat: 1.997 to 1.296 - 1.298 ms (-35 %). Kitefoil:
   1.955 to 1.286 - 1.287 ms (-34 %). The limit was +5 %.
3. **The model did not change; the numerical result of a settle rule moves.** The evidence
   that K1 keeps the model: the sum by segment against the sum by ring
   (`tests/solver/device/test_segments.py`) differs by 1.3e-06 of the largest velocity at most,
   on a free march, a captive wake and a wake after a step with no shed. The other levers keep
   the bits. K1 changes the Warp results at the level of fp32 round-off: a Warp captive load by
   2.89e-07 at most (small_reference_boat); a flow march of 2000 steps from rest by
   about 1e-06 at most (the strips 2e-06), bounded (section "A march of a fixed step count"). In the boat
   flight with the controller (2000 steps) the roll and the pitch move by 5.1e-06 deg and
   3.3e-06 deg at most. The Warp trims, marches and Jacobians of the baseline change more (up
   to 5.3e-05 of their group, item 4). One step from one start state moves the key of the
   5.3e-05 by +1.45e-05 N m: one fp32 unit of the elevator loads in a difference of two moments
   of 90 N m. The baseline change of that key is -1.68e-05 N m, with the other sign, and its
   trim settles in 289 steps, not 290. So the settle rule gives the larger share of the baseline
   change. The trims and Jacobians go through a settle rule, and their step counts move by up to
   14 steps; the two shares are not measured apart. The bands against the reference engine pass, but
   `RUN_BAND` is 1e-4, so they do not show a change of 5.3e-05.
4. **The baseline.** A ruled change (route a) wrote 1142 frozen keys below `sim/warp` again, of 6
   crafts. The largest relative change is 5.3e-05 of its group (a joint load). No other key
   changed. The fix wave added the digest of each of the 6 crafts to the change section of
   `rulings.md`: a later edit of these keys fails `test_frozen_keys`.

## The run

`scripts/measure_step.py --store <kept tables> --out <file> --craft minipoc boat kitefoil
--speeds 6 4.5 8`: 1000 steps after 100 warm steps, from the trim, with the six body
velocities held, so that each step is at the trim flow. The MiniPOC is the craft file
`vessels/minipoc/minipoc.py` with its kept drag tables. The boat is the craft of
`tests/trim_craft.boat_craft` at 6 m/s; the kitefoil is `tests/data/crafts/kitefoil_typed` at
4 m/s. Machine: NVIDIA GeForce RTX 5060 Ti, Warp 1.19.0, 24 logical CPUs. Each run was under a
memory cap of 8 GB (`systemd-run --user --scope`), one run at a time.

- Before: `before.json`, commit 8159653 plus the script only (8e156f4), load average 1.63.
- After: `gate-run1.json`, `gate-run2.json`, `gate-run3.json`, commit 9b9817d, load average
  1.20, 1.20 and 1.20.

The files are in `~/claude-scratch/2026-12-07/step-time/`.

## Before and after (ms)

| Case | Before p50 | After p50 (3 runs) | Before p99 | After p99 (3 runs) |
|---|---|---|---|---|
| MiniPOC 6 m/s (gate) | 4.529 | 2.534 / 2.536 / 2.541 | 5.076 | 2.587 / 2.673 / 2.733 |
| MiniPOC 4.5 m/s | 4.910 | 3.041 / 3.045 / 3.043 | 5.531 | 3.106 / 3.162 / 3.163 |
| MiniPOC 8 m/s | 4.237 | 2.206 / 2.213 / 2.211 | 4.819 | 2.254 / 2.287 / 2.310 |
| Boat 6 m/s | 1.997 | 1.296 / 1.298 / 1.298 | 2.402 | 1.379 / 1.319 / 1.326 |
| Kitefoil 4 m/s | 1.955 | 1.286 / 1.286 / 1.287 | 2.114 | 1.351 / 1.317 / 1.313 |

The 99th percentile and the speeds 4.5 and 8 m/s are recorded, not gated.

## The split (ms, run 1)

The split pass times the parts of a step one after the other, with a synchronize after the
graph. "Graph" is the captured graph on the GPU. "Inputs" is the write of the inputs. "Other" is
the other host work. "Overlap" is the serial total minus the timed mean: the host work that now
runs while the GPU runs (H1). It is an upper estimate, because the split pass adds a synchronize
and timers.

| Case | Graph before | Graph after | Inputs before | Inputs after | Other before | Other after | Overlap after |
|---|---|---|---|---|---|---|---|
| MiniPOC 6 m/s | 3.358 | 2.063 | 0.289 | 0.099 | 1.031 | 0.865 | 0.492 |
| MiniPOC 4.5 m/s | 3.728 | 2.562 | 0.277 | 0.099 | 0.964 | 0.856 | 0.473 |
| MiniPOC 8 m/s | 3.075 | 1.739 | 0.274 | 0.098 | 0.963 | 0.847 | 0.475 |
| Boat 6 m/s | 1.407 | 1.061 | 0.227 | 0.070 | 0.399 | 0.304 | 0.135 |
| Kitefoil 4 m/s | 1.449 | 1.100 | 0.186 | 0.037 | 0.384 | 0.282 | 0.130 |

## The kept levers, in their order (p50, ms, two runs each)

The column "Commit" is the commit of the lever. Each lever was measured on its tree before
that commit, so the commit written in a measurement file is the commit before the lever (for
example, the files of H1 carry 3496203).

| Lever | Commit | MiniPOC 6 m/s | Boat | Kitefoil |
|---|---|---|---|---|
| Before | 8159653 (+ script) | 4.529 | 1.997 | 1.955 |
| K1: the wake sum by segment, exact (a "one line" flag for each sum, 32 points in a warp) | 1edc2fa | 3.921 / 3.941 | 1.921 / 1.936 | 1.837 |
| K2: live rows only | 056e669 | 3.663 / 3.665 | 1.786 / 1.784 | - |
| K3: active free nodes only (1267 of 12012 at 6 m/s) | 465f696 | 3.236 / 3.227 | 1.650 / 1.641 | - |
| H2: one pinned input buffer and one pinned output buffer | f516416 | 3.050 / 3.055 | 1.471 / 1.476 | - |
| H1: the step in two halves (`start`, `finish`), host work while the GPU runs | 346e555 | 2.597 / 2.606 | 1.352 / 1.357 | 1.332 / 1.332 |
| H3: cheaper host arithmetic (base of H3 on its day: 2.602 / 2.607, 1.356 / 1.356, 1.331 / 1.332) | 5c19ca9 | 2.530 / 2.530 | 1.296 / 1.295 | 1.285 / 1.283 |
| Gate, final tree | 9b9817d | 2.534 / 2.536 / 2.541 | 1.296 / 1.298 / 1.298 | 1.286 / 1.286 / 1.287 |

- K1 is judged against "32 points in a warp alone" (4.137 ms, ruling K1-R3): a gain of 0.20 ms
  against a spread of 0.02 ms.
- K2 at 8 m/s: 3.192 / 3.196 ms (4.237 before).
- K3 gains 0.43 ms; before K3 each inactive node wrote zeros into 128 partial sums in two sums.
- H2: the inputs go from 0.27 to 0.12 ms.
- H1: 0.474 / 0.467 ms of host work runs during the graph (by hand: the files of H1 have no
  `overlap_ms`; they carry the commit 3496203, the tree before the H1 commit).
- H3: `body.rotating_axes_term` with no `np.cross`, and `FrameTree.motion_arrays` makes the
  constants of each frame chain one time. A gain of 0.072 ms against a spread of 0.005 ms.
- The bits did not change with K2, K3, H2, H1 and H3 (20 MiniPOC steps, 440 arrays, each against
  the tree before; the "after" file of H2 was made on the tree just before its commit, which
  added type and text changes only). Only K1 changes the last bits.

## The variants of K1 that were dropped (p50, ms)

| Variant | MiniPOC 6 m/s | Boat | Why dropped |
|---|---|---|---|
| Full merge, not exact (no flag), 32 points in a warp | 3.777 / 3.791 | 1.872 / 1.874 | After a step with no shed, side 2 of row 0 and side 0 of row 1 are two lines: 4 band tests fail (force 0.136 against `RUN_BAND` 1e-4) |
| Trailing merge only, 32 points in a warp | 4.426 | 2.117 | Small gain; the boat is 6 % slower than before |
| 32 points in a warp alone (sum by ring, no K1) | 4.137 | 1.996 | The reference of K1; K1 on top of it is 0.20 ms faster |
| Full merge, launch order of `launch_induced` | 9.938 | 3.457 | The gathers of the table diverge in a warp: 2.2 times slower |
| Ring-major order, shared sides skipped by flags | 5.061 | 2.092 | Slower than before |
| Exact, v1: a separate flag array, two calls of `segment` in the loop | 4.034 / 4.029 | 1.958 / 1.964 | 0.1 ms slower than the flag packed in `pair` |
| Exact, v2: a separate flag array, one call of `segment` in the loop | 3.993 | 1.950 | Slower than the flag packed in `pair` (the kept form, also one call of `segment` in the loop) |

## The old and the new Warp engine

### The captive loads of each craft

A Warp captive solve of each of the 16 crafts of the baseline, at `NU` = (6.0, 0.3, 0.2, 0.02,
0.03, 0.04) (u, v, w m/s; p, q, r rad/s), no angles, on the base tree (8159653) and on the final
tree (9b9817d). The arrays: the total wrench and, for each part, `wrench_body`,
`strip_force_n`, `viscous_wrench_body` and `strip_drag_n`. The relative change is the largest
absolute change of an array divided by the largest absolute value of its old array. (The
captive keys of the baseline are solves of the reference engine, so they cannot show this.)

| Craft | Arrays | Arrays that differ | Largest relative change | In | Largest absolute change |
|---|---|---|---|---|---|
| reference_boat | 17 | 8 | 1.31e-07 | elevator/strip_force_n | 3.16e-06 |
| small_reference_boat | 17 | 9 | 2.89e-07 | elevator/wrench_body | 1.91e-06 |
| user_boat | 18 | 9 | 9.69e-08 | elevator/strip_force_n | 9.42e-06 |
| tee | 9 | 5 | 7.80e-08 | strut/strip_force_n | 1.91e-06 |
| tip_plates | 13 | 7 | 7.78e-08 | wing/strip_force_n | 9.54e-07 |
| two_masses | 9 | 5 | 4.22e-09 | rudder_stbd/strip_force_n | 1.19e-07 |
| twin_elevators | 17 | 9 | 1.18e-07 | rudder_port/strip_force_n | 2.74e-06 |
| saved_minipoc | 31 | 15 | 1.29e-07 | elevator_stbd/wrench_body | 8.58e-06 |
| saved_kitefoil | 14 | 7 | 3.67e-08 | stabiliser/strip_force_n | 9.54e-07 |
| file_minipoc_gomboc | 31 | 15 | 1.34e-07 | front_strut_port/strip_force_n | 8.80e-06 |
| file_kitefoil | 14 | 7 | 2.85e-08 | stabiliser/strip_force_n | 3.21e-06 |
| rectangular | 5 | 3 | 6.78e-09 | wing/strip_force_n | 2.38e-07 |
| elliptic | 5 | 3 | 1.86e-09 | wing/strip_force_n | 2.68e-07 |
| hard_part | 9 | 5 | 7.13e-08 | mast/strip_force_n | 1.53e-05 |
| mass_on_joint | 17 | 8 | 1.31e-07 | elevator/strip_force_n | 3.16e-06 |
| tilted_propeller | 5 | 3 | 3.70e-09 | mast/strip_force_n | 5.96e-08 |

The largest relative change of all: 2.89e-07 (small_reference_boat, `elevator/wrench_body`).
The units of the absolute change are N and N m. Each change of a captive load is at the level
of fp32 round-off. A captive solve has no settle rule and no march; for the march see the
section "A march of a fixed step count".

### The boat flight with the controller

`tests/sim/test_flight_control.py::test_the_flight_with_a_simple_controller` (2000 steps of
5 ms, a step of +0.5 deg of the pitch reference at 0.5 s and a roll-rate kick of 0.02 rad/s), on
the two trees. The series were taken by a pytest plugin that wraps `_fly`. Both runs pass.

| Quantity | Largest difference | At | Largest value in the flight |
|---|---|---|---|
| Roll | 5.07e-06 deg (8.85e-08 rad) | t = 0.350 s | 0.0839 deg |
| Pitch | 3.31e-06 deg (5.78e-08 rad) | t = 0.720 s | 1.4483 deg |

### A march of a fixed step count

The fix wave of the final review ran these marches on the base tree 8159653 (a temporary
detached worktree) and on the head 0f41ecd. Each run printed `hydrosandbox.__file__` to show
its tree. Scripts and npz files: `~/claude-scratch/2026-12-07/step-time/fixwave/`.

**The flow only, from rest** (`fixed_march.py`): the Warp engine with no body and no settle
rule; the flow state at rest, then 2000 steps at `NU` with no angles, the free wake on. The
change is the largest absolute change of the part wrench at step N divided by the largest old
value of all steps.

| Craft | N = 1 | N = 10 | N = 100 | N = 300 | N = 1000 | N = 2000 | All steps (wrench / strips) |
|---|---|---|---|---|---|---|---|
| user_boat | 0 | 1.1e-07 | 1.1e-07 | 2.8e-08 | 1.1e-07 | 1.1e-07 | 1.0e-06 / 2.0e-06 |
| file_minipoc_gomboc | 0 | 8.4e-08 | 3.3e-07 | 4.2e-07 | 5.0e-07 | 3.3e-07 | 1.1e-06 / 2.1e-06 |

The free wake feeds the change back into the flow, but it does not grow over 2000 steps.

- **The body, from one start state** (`body_march.py`): user_boat on Warp. The trim of the
  baseline case was made on the base tree (290 settle steps) and kept in a store that both trees
  read (one code id on both trees). The head tree read it back (0.0 s, the same 290 steps; the
  kept trim gives the same bits by `state_from_host`; 18 of the 20 start keys are equal, the
  other 2 are `K` and `Ma`), so no settle rule ran on the head tree. Then the march of the baseline (5 steps with the command step of
  the case), and 400 steps with the trim command held.
  - At the start, `K` and `Ma` (24 flow steps on each tree) change by 3.8e-06 and 1.0e-05 of
    their largest value.
  - After step 1 the part wrenches change by 3.2e-07 of the largest value (765 N).
  - The key of the 5.3e-05 of the baseline (`step1/joint_load/pitch/flow_nm`) changes by
    1.45e-05 N m (-0.315942 to -0.315928 N m): 4.6e-05 of its group. So one step gives a change of
    this size with no settle. The baseline change of this key is -1.68e-05 N m, with the other
    sign (its trim settles in 289 steps, not 290): there the settle rule gives the larger share. The pitch joint carries the elevator and the rudder, at
    x = -0.9 m. The joint moment is the elevator moment about the body origin (-90.148 N m)
    minus the moment of its force about the joint (0.9 m times -99.813 N: -89.832 N m). In
    step 1 the elevator force z and moment y change by 7.63e-06 each (one fp32 unit at 64 to
    128; relative 7.6e-08). That gives 7.63e-06 + 0.9 x 7.63e-06 = 1.45e-05 N m, the change of
    the key.
  - In the march with the command held the attitude (quaternion) changes by 1.3e-11 at step 1,
    6.7e-10 at step 10, 4.4e-08 at step 100 and 1.3e-06 at step 400; the attitude moves by
    7.0e-05 from its start in that time.
- **Not measured apart:** the share of the settle rule in the changes of the trims and of the
  Jacobians (their step counts move by up to 14 steps).

### The baseline (`tests/baseline/typed_crafts.json`)

The recorder ran three times (`pixi run python -m tests.baseline.record`, under the memory cap,
about 5 min each): on the base tree with `--add --dry-run` (all keys: changed 0, new 0, gone 0;
4882 keys below `sim` and `captive` compared, 0 differ), on the final tree with
`--change sim/warp --dry-run`, and then with `--change sim/warp` and the ruling (`rulings.md`,
section of 2026-12-08). Both runs wrote npz files of the keys below `sim` and `captive`, for the
numbers below.

- **Changed: 1142 keys, all below `sim/warp`, of 6 crafts** (file_minipoc_gomboc 24,
  mass_on_joint 189, reference_boat 24, saved_kitefoil 154, saved_minipoc 579, user_boat 172).
  Outside `sim/warp`: changed 0, new 0, gone 0. So no key of the reference engine, of the mesh or
  of the layout changed (H3 kept the bits).
- **The relative change of a key** is the largest absolute change divided by the largest old
  value of its group: the same craft and family, with the step, the part and the name of a
  scalar set to "any" (for example all part wrenches of all steps of one march). A change
  relative to the key itself is not useful for values near 0.

| Family | Keys | Largest relative change (of its group) | Key | Largest absolute change |
|---|---|---|---|---|
| `sim/warp/trim` | 120 | 1.3e-06 | mass_on_joint `straight_wake/command/rake` | 3.1e-04 N (`row/force_z`, a residual) |
| `sim/warp/jacobian` | 12 | 2.7e-05 (`matrix`) | saved_minipoc `matrix` | 0.089 (`matrix`, largest entry 3220) |
| `sim/warp/linear` | 12 | 2.0e-05 | user_boat `b` | 1.3e-03 (saved_minipoc `b`); eigenvalues (sorted) 1.3e-04 1/s |
| `sim/warp/advance` | 627 | 5.3e-05 | user_boat `step1/joint_load/pitch/flow_nm` | 3.7e-04 N (mass_on_joint `step2/loads/front_foil/wrench_body`) |
| `sim/warp/viscous` | 371 | 1.3e-05 | saved_minipoc `advance/step3/acceleration/heave` | 5.5e-04 N (saved_minipoc `advance/step3/loads/front_foil/wrench_body`) |

- **The trim values.** Pitch, joint angles, shaft speeds and body velocities of the six Warp trims
  change by 1.2e-08 rad at most (pitch), 3.5e-08 rad (rake), 2.4e-06 rev/s (shaft) and
  7.4e-08 m/s (heave).
- **Values near 0.** The lateral loads and motions of a symmetric craft and the residual rows of
  a converged trim can change by more than their own size. Examples: the yaw joint load of
  mass_on_joint after step 1 changes by 3.2e-07 N m (largest old value 9.7e-09 N m); the
  residual row `force_z` of its trim changes by 3.1e-04 N (old value 4.1e-04 N).
- **The spread of the Jacobian** (the matrix at the step `h` minus the matrix at `2 h`, a
  measure of the error of the finite difference) changes by up to 1.1 times its largest value
  (saved_minipoc: largest old value 0.093, largest change 0.10).
- **Integers.** The step counts of the settle rule move: the trims by -3 to +4 steps (of 279 to
  329), the Jacobians by -2 to -14 steps (of 4379 to 5992). A last-bit change moves the step
  where the settle test passes.
- The eigenvalues of the linear models, sorted, change by 1.3e-04 1/s at most; the largest is
  38.1 1/s. In the stored array of saved_minipoc two eigenvalues changed places (-20.0005 and
  -10.3917 1/s), so the digest compares them in a new order; the compare sorts them. The
  unstable poles stay (for example saved_minipoc +0.3032 and +0.6665 1/s).

## Scripts

In `~/claude-scratch/2026-12-07/step-time/t9/`: `captive_warp.py` (the Warp captive loads of one
tree), `flightdump.py` (the pytest plugin of the flight), `compare_small.py` (these two
compares), `compare_baseline.py` (the compare of the baseline records, relative to each key),
`grouped.py` (relative to the group), `lin.py` (trim, Jacobian and linear keys, eigenvalues
sorted), `top_changes.py` (the largest changes by key), `make_record.py` (`step_time.json`).
The npz records of the baseline are in `~/claude-scratch/2026-12-07/step-time/rec/`.

## Kernel joining (2026-12-10)

Design: `docs/superpowers/specs/2026-12-10-kernel-joining-design.md` (approved by Denis on
2026-12-10). Branch `kernel-joining`, base df1b94c (`main`), final src tree e66a931 (the src of the final commit). The gate
case S1 is the MiniPOC craft file at 6 m/s with `"wave"` (the full table, key df5ad1921a02),
`lift="factors"` and the ride height 0.15 m: `scripts/measure_step.py --craft minipoc --speeds 6
--lift factors --free-surface wave --height-m 0.15`. The boat and the kitefoil are the cases of
the section above (no free surface, `measure_step.py` default). The numbers are in the key
`kernel_joining` of `step_time.json`. The files are in `~/claude-scratch/2026-12-10/kernel-joining/`.

### The results in short

1. **The gate holds.** The S1 median is 3.438, 3.436 and 3.443 ms in three runs on the final
   tree (gate 4 ms). The base, in turn with it: 4.264, 4.273 and 4.282 ms (19.40: 4.274).
2. **The boat and the kitefoil are faster.** Boat 1.305, 1.305, 1.300 -> 0.915, 0.911, 0.914 ms
   (-30 %); kitefoil 1.293, 1.294, 1.290 -> 0.980, 0.979, 0.981 ms (-24 %). The limit was +5 %.
3. **Three levers are kept.** The solve in one kernel (A1, task 1), the totals in blocks of 32
   and with a shared tile (task 2), and the table read with a 16 B load and b innermost (C1, task
   3). Only A1 changes bits. No kernel was joined (task 2: each chain is under the spread).
4. **The premise of the design was wrong.** The design gave 633 us of "gaps between kernels"
   and put the joins there. The step is one captured graph. Of the 633 us, about 580 to 594 us
   is the time between two graphs: the host Python of the step (the end of one step and the start
   of the next) is on the critical path, and the GPU waits. Inside the graph the gaps are about
   31 us. So all joins together can remove at most about 16 us. The gain came from coalesced reads
   and from more threads at work, not from fewer launches.
5. **The baseline.** One ruled change: 1156 keys below `sim/warp` of 6 crafts, all from A1,
   each row in the band of 19.40 item 3 (table below). The settle count of one Jacobian march
   moves by 17 steps; Denis re-worded the row for this case on 2026-12-10.

### The S1 history (median p50, ms)

| Tree | S1 | Boat | Kitefoil | How |
|---|---|---|---|---|
| df1b94c (base, 19.40) | 4.274 | - | - | 19.40, interleaved on the day of stage 5 |
| df1b94c (base, task 1 A/B) | 4.261 | 1.304 | 1.297 | 3 pairs against A1 |
| A1 (8bea0fe, task 1) | 3.840 | 1.070 | 1.139 | 3 pairs against the base |
| 2a (33b8598) | 3.584 | 0.934 | 1.000 | 3 pairs against 462874c |
| 2b (76a005c, task 2) | 3.525 | 0.910 | 0.978 | 3 pairs against 2a |
| C1 (1dfd99b, task 3) | 3.436 | 0.907 | 0.976 | 3 pairs against bc9f628 |
| Gate, final tree e66a931 | 3.438 / 3.436 / 3.443 | 0.915 / 0.911 / 0.914 | 0.980 / 0.979 / 0.981 | 3 pairs against the base |

Each row is the median of its own A/B set. The gate row and its base are one set of 3 pairs
(`t5/ab_gate.sh`, `t5/ab/gate.log`, load average 0.97 to 2.88). The final tree has the src of
e66a931; the commit after it changes only tests and text.

### The split by kernel group (nsys node trace, 1000 S1 steps, us a step)

`t5/groups.py` on `before/nsys-base-2` (df1b94c) and `t5/nsys-final-1` (the final src tree).
"Span" is the time from the first kernel start to the last kernel end, divided by the step
count, so it holds the time between two graphs.

| Group | Before (df1b94c) | Launches | After (final) | Launches |
|---|---|---|---|---|
| Wake sums (`wake_chunks`) | 1943.3 | 6 | 1953.1 | 6 |
| Bi-CGSTAB solve (10 kernels; after: `solve_block`) | 522.0 | 53 | 103.6 | 1 |
| Velocity sums and totals (`induced_chunks`, `induced_total`, `image_total`) | 466.3 | 14 | 152.0 | 14 |
| Wave part (`wave_pairs`, `wave_middle`, `wave_right`) | 277.5 | 4 | 189.1 | 4 |
| Cut (`cut_parts`, `cut_fraction`, `cut_rows`) | 151.2 | 3 | 152.1 | 3 |
| Other kernels (57 names) | 281.7 | 67 | 282.7 | 67 |
| All kernels | 3642.0 | 147 | 2832.5 | 95 |
| Span | 4278.6 | | 3455.7 | |
| Gaps (span minus kernels) | 636.7 | | 623.2 | |

In the velocity group the totals go 353 -> 39 us (`induced_chunks` stays about 113 us); in the
wave group `wave_pairs` goes 227 -> 138 us. The gaps stay: about 590 us of them is the host time
between two graphs (task 2 trace: 594 us before `cut_parts`, the first kernel of a step), and
about 31 us is inside the graph. The trace shows the kernel time; the step time of
`measure_step.py` also holds the host time, so the two do not add to the same value.

### The levers

Each lever was measured with interleaved A/B runs of `scripts/measure_step.py` (3 pairs, p50),
against the tree before it. The spread is the largest range of one side. A lever is kept when it
gains more than its spread.

| Lever | Task, commit | S1 before -> after (ms) | Gain | Spread | Boat, kitefoil (ms) | Bits | Outcome |
|---|---|---|---|---|---|---|---|
| A1: the Bi-CGSTAB solve in one kernel (`solve_block`, one block of 1024 threads; 53 -> 1 launches, 147 -> 95 a step); solve kernel sum 522 -> 102 us (task 1 trace) | 1, 8bea0fe + 462874c | 4.261 -> 3.840 | -0.421 | 0.018 | 1.304 -> 1.070, 1.297 -> 1.139 | changes the order of the sums (circulation 4.0e-07 of its largest value) | kept |
| A2: coalesced matrix products | - | - | - | - | - | - | not built (A1 kept) |
| 2a: the ten totals (`induced_total`, `image_total`) in blocks of 32; 353 -> 96 us | 2, 33b8598 | 3.843 -> 3.584 | -0.259 | 0.023 | 1.065 -> 0.934, 1.138 -> 1.000 | same | kept |
| 2b: a total reads the 128 partial sums of a point with one warp into a shared tile, adds in the same order; 96 -> 39 us | 2, 76a005c | 3.581 -> 3.525 | -0.056 | 0.014 | 0.934 -> 0.910, 1.000 -> 0.978 | same | kept |
| A3: joined chains (9 launches less, bound 9 x 0.7 us) | 2 | - | about 0.006 (bound) | 0.014 to 0.023 | - | same | not built: under the spread |
| C1: the table read, f0..f3 with one 16 B load (vec4) and f4 from a second array, b innermost; `wave_pairs` 227.6 -> 138.0 us | 3, 1dfd99b | 3.523 -> 3.436 | -0.087 | 0.014 | 0.917 -> 0.907, 0.984 -> 0.976 (host time only: no wave in their step) | same | kept |
| C1 form 1 alone on top of form 2 | 3 | 3.469 -> 3.439 | -0.030 | 0.010 | - | same | kept (with form 2) |
| C1 form 2 alone on top of form 1 | 3 | 3.512 -> 3.433 | -0.079 | 0.011 | - | same | kept (with form 1) |
| C1 with `__ldg` (read-only path) | 3 | `wave_pairs` +15 us (form 1), +19 us (forms 1 and 2) | - | - | - | same | dropped |
| L1: `wake_chunks` in blocks of 128 | 4 (measure only) | 3.437 -> 3.391 | -0.046 | 0.017 | - | same | not built (B is measure only) |
| `wave_pairs` in blocks of 128 / register cap 128 | 4 (measure only) | +0.001 / +0.028 | - | 0.016 | - | same | rejected: not bound by occupancy |

The minors of the task 3 review (task 5, e66a931: a guard for a device that is not CUDA, the
layout check of `DeviceTable`, the slab copy) keep the bits: the 2026 key arrays of the six Warp
crafts are equal to those of 672de48, byte for byte.

**Cold build of the kernel variants.** Measured on the final tree and on the base, each with an
empty private Warp kernel cache (`WARP_CACHE_PATH` on the SSD, deleted after; `t5/cold.sh`, `t5/cold_probe.py`:
the S1 build and 10 steps, the Warp module log at DEBUG). The modules that compile: base 12, 2.78
s in total; final tree 14, 4.24 s in total (+1.46 s, one time for each kernel cache). The new
variants: `_surface_kernels` with blocks of 32 (`image_total`) 0.82 s, `_velocity_kernels` with
blocks of 32 (`induced_total`) 0.41 s; `_solve_kernels` is now built for blocks of 1024 only
(0.43 s; base 0.09 s for blocks of 256). The other modules take the same time. A second pair
of runs, each with a new empty cache, gave the same: base 12 modules 2.82 s, final 14 modules
4.26 s. The wall of a whole run was 6.6 to 7.8 s. The first two runs of the day had walls of 47
s (base) and 18 s (final) and printed no module times (the log level was not yet set): they hold
other one-time costs, for example the first read of the 626 MB table file; these are not
measured apart.

### What task 4 measured (no change of code)

The report: `~/claude-scratch/2026-12-10/kernel-joining/task4/report.md`.

- **The wake sum (`wake_chunks`, 1.95 ms of the S1 step).** One thread for each (chunk, point),
  22834 segments, of which 17059 are live in S1 at 6 m/s. About 33 G segment evaluations a
  second, linear in the live segments times the points. 53 registers, no spill, 67 % occupancy; a register cap of 40 (100
  % occupancy) gives -16 us (noise). A bound by hand (an estimate, with assumed peaks): about 8 %
  of the FP32 peak, about 10 % of the SFU peak, about 13 us of DRAM traffic a step. So it is not bound by memory or occupancy.
  The likely limit is the count of instructions of the IEEE divisions and square roots (fast
  math is 18.5 % faster): this is an inference, because `ncu` needs root on this machine
  (`RmProfilingAdminOnly 1`); the root command is in the task 4 report.
- **The levers of the wake sum (for a later design).**

| Lever | Estimate (S1) | Same bits |
|---|---|---|
| L1: blocks of 128 | -0.046 ms (measured) | yes |
| L2: one record for each segment in `wake_lines` | -0.2 to -0.4 ms (estimate) | yes |
| L3: shared tiles | 0 to -5 % | yes |
| L4: the real and the image sums in one launch | -60 to -70 us (estimate) | yes |
| L5: more chunks for small sums | about -70 us | no |
| L6: fast math (a reciprocal form was not measured) | -0.40 ms (one nsys run each, no A/B, no spread: -361 us in the kernel; 1152 of 2026 key arrays differ) | no (band not checked) |
| L7: register cap 40 | noise | yes |
| L1 + L2 + L4 | -0.3 to -0.5 ms (estimate) | yes |

- **The host window between two graphs** (`perf_counter_ns` marks, median of 1000 steps; from
  the return of the sync in `finish` to the next `capture_launch`): S1 593 us, boat 266 us,
  kitefoil 218 us. The largest S1 sections: `flap_section` 142, `write_inputs` 97, `Outputs` /
  `_StepLoads` 43, `write_wave_frame` 42, `actuator_step` 32, `body_step` 27, `capture_launch` 25,
  `drag_lines` 25, `pose_step` 23 us, the lines and copies of `finish` about 36 us.
  - The work that does not feed the next step could run while the GPU runs: `flap_section`,
    `drag_lines`, `Outputs` / `_StepLoads`, the lines and copies of `finish`, the viscous copy.
    S1 about 0.24 ms (3.44 -> about 3.20 ms, estimate), boat and kitefoil about 0.05 ms each.
  - The work that feeds the next step can only get faster, not overlap: about 0.31 ms on S1.
  - Host work that already runs while the GPU runs: 1.57 ms of a 2.87 ms graph on S1. If the
    graph gets about 1.3 ms faster (estimate: graph 2.87 ms minus overlapped host work 1.57 ms),
    this host work sets the step time.
- **`wave_pairs` occupancy** (140 registers, one block of 256 on each SM after C1): blocks of 128
  +3.9 us, a register cap of 128 +28.9 us, both +31.3 us. Rejected.

### The baseline (`tests/baseline/typed_crafts.json`)

The keys of the six Warp crafts were recorded on each tree with `keys/warp_keys.py` (2277 keys
below `sim/warp`; the base run is equal to the file of df1b94c, 0 keys differ). Tasks 2, 3 and
the minors of task 5 keep the bits: their 2026 key arrays are equal to those of task 1, byte for
byte. So the union of the changes against the base is the change of A1. `t5/band.py` puts each
changed key in one row of 19.40 item 3 (`t5/band-t5.txt`). The relative change is the largest
absolute change divided by the largest old value of its group (same craft and family, with the
step, the part and the scalar name set to "any"; the rule of 2026-12-07).

| Row of 19.40 item 3 | Keys | Largest change | Key | Band | Margin |
|---|---|---|---|---|---|
| Loads and flow | 1043 | 7.8e-05 of its group | user_boat `sim/warp/advance/step5/joint_load/pitch/total_nm` | 1e-4 | 0.78 |
| Jacobian and linear model (`jacobian/matrix`, `linear/a`, `linear/b`; relative to the largest entry of each matrix) | 12 | 6.2e-05 relative (matrix 3.2e-05) | reference_boat `sim/warp/linear/a` | 1e-4 | 0.62 |
| Eigenvalues (sorted) | 4 | 7.9e-04 1/s | saved_minipoc `sim/warp/linear/eigenvalues` | 1e-3 | 0.79 |
| Trim angles | 41 | 5.3e-08 rad | file_minipoc_gomboc `sim/warp/trim/straight_wake/command/rake_port` | 1e-5 | 0.01 |
| Values near zero (trim residual rows) | 42 | 5.0e-04 N | user_boat `sim/warp/trim/row/force_z` | 1e-3 | 0.50 |
| Settle count, trims | 6 | -1 to +1 steps | | 15 steps | in |
| Settle count, Jacobians | 4 | -22 to +2 steps in total; one march -17 | reference_boat `sim/warp/jacobian/steps` 5064 -> 5042 | re-worded row | in (see below) |
| No row: the Jacobian spread | 4 | 0.109 (0.78 of its largest value) | saved_minipoc `sim/warp/jacobian/spread` | - | - |

- **How the keys map to the rows.** `t5/band.py` puts the steps keys in the settle rows, the
  eigenvalues, `jacobian/matrix`, `linear/a` and `linear/b`, `jacobian/spread`, the trim
  residual rows and the trim angles (angles, pitch, the commands of angle things) in their rows.
  Each other key goes to "loads and flow" by default: the part loads and joint loads, and also
  the advance states (flight, attitude, position, acceleration, rates, added mass), the trim
  speeds, `nu`, the buoyancy and the other states. Each key of that row is in band on its own:
  at most 9.8e-05 of its own largest value, or (a value near zero) at most 2.0e-05 absolute;
  the largest absolute change of the row is 6.7e-04 N. So no key needed the near-zero row of
  1e-3.
- **No row: `trim/conditioning`** (7 keys: `sim/warp/trim/conditioning` of the six crafts and
  `sim/warp/viscous/trim/conditioning` of saved_minipoc) is a solver diagnostic (the conditioning
  of the trim correction), not a physical value. It changes by 1.2e-05 of its own value at most.
  No row of 19.40 item 3 names it, as for the Jacobian spread. `band.py` counted it in "loads and
  flow".
- **The settle count.** One Jacobian march of reference_boat stops at 108 steps, not 125. Its
  settle measure (the largest change of the window mean over the six rows, over its tolerance)
  has a local dip at step 108: 1.040 on the base, 0.941 on A1, so the march stops there. The
  start of the march is the settled trim, and that trim moved by one step (263 -> 264). The
  difference of the measure is about 0.1 from the first steps on and does not grow. Its Jacobian
  changes by 3.2e-05 and its trim angles by 1.8e-08 rad at most. Denis re-worded the settle row
  on 2026-12-10 ("accept, re-word the row"): a march that stops at another local dip of its
  settle measure is allowed when the Jacobian and the trim that it gives stay in their band.
- **The spread of the Jacobian** (the matrix at the step h minus the matrix at 2 h) has no row.
  It changes by 0.109 (saved_minipoc, largest old value 0.14; the largest Jacobian entry is about
  3200). On 2026-12-07 it changed by 0.10.
- **The change.** `pixi run python -m tests.baseline.record --change sim/warp --ruling ... --out
  REC.json` on the final tree: 1156 keys of 6 crafts changed below `sim/warp`, 0 changed, new or
  gone outside it (a dry run before gave the same counts and the same values as the key run). Its
  write with the prefix `sim/warp` alone broke `test_frozen_keys` (593 keys outside `sim/warp`):
  the digest of a change section covers all its prefixes, and the latest sections (2026-12-08
  lift and 2026-12-10 stage 5) hold `sim/warp`. So the write was reverted, and
  `tests/baseline/changes/apply_change.py` wrote the change from the same record with the
  prefixes of the change of stage 5 (`captive`, `sim/result`, `sim/trim`, `sim/advance`,
  `sim/warp`), which hold those of all earlier change sections. The keys changed are the same
  1156. The section of 2026-12-10 with the six digests is in `tests/baseline/rulings.md`.
  Guard: `pytest tests/baseline -m "not cad_slow and not reference_slow"`: 116 passed.
- `NONE_DIGESTS` of `tests/solver/device/test_image_twin.py` (it failed since 8bea0fe: A1 adds in
  another order) is written again with the same ruling: d6847f8300813470 and 1377c3ccf2cb970e.
- The accuracy checks of task 1 against the old solve: circulation 4.0e-07 of its largest value
  at most; the residual in `RESIDUAL_BAND`; the rebuild steps of the crossing marches do not
  change ([10, 12, 13]; [10, 12, 13, 27, 28, 32]; wave coupled [11, 13]). These lists are
  before 19.43 (the host repair of decision D-a). With the device repair of 19.43 they are [10];
  [10, 32]; [11].

### The free-surface record

The S1 part of `docs/validation/free_surface.json` was run again on this branch (commit dfabfb6,
a clean tree with the src of e66a931; `validate_free_surface.py --parts s1 --store ...`, the full
table; the page by `--page`). Medians (one run each, ms): "wave factors" 3.423 (stage 5: 4.279),
"none factors" 1.940 (2.538), "image factors" 3.179 (3.937), "wave coupled" 3.672 (5.367).
`S1_RULING` now says that S1 passes the 4 ms gate after kernel joining and that S2 was not run
again (it keeps its status of 2026-12-09). The strict expected failure of
`tests/validation/test_free_surface_record.py::test_s1_wave_step_time_gate` is removed: the test
passes.

### Scripts (`~/claude-scratch/2026-12-10/kernel-joining/`)

`run_one.sh` (one `measure_step.py` run of a tree), `t5/ab_gate.sh` (the gate pairs),
`nsys_one.sh` and `prof_s1.py` (the node trace of 1000 S1 steps), `split.py` (the solve split),
`t5/groups.py` (the groups above), `keys/warp_keys.py`, `keys/compare.py`, `keys/same_npz.py`,
`keys/settles.py`, `keys/settle_probe.py` (the keys and the settle marches), `t5/band.py` (the
rows), `t5/cold.sh` and `t5/cold_probe.py` (the cold build). Task 2: `t2/`; task 3: `t3/`; task
4: `task4/`.

## Fast math V1 (2026-12-11)

Denis chose V1 on 2026-12-11 ("v1"), after a measure-only study
(`~/claude-scratch/2026-12-10/fast-math/report.md`). Branch `kernel-joining`, base b6126d2.
Design entry: 19.42 of the simulator design. The numbers are in the key `fast_math_v1` of
`step_time.json`. The files are in `~/claude-scratch/2026-12-11/fast-math-v1/`.

### What changes

- One line: `wp.set_module_options({"fast_math": True})` in
  `src/hydrosandbox/solver/device/_velocity_kernels.py`. The module docstring tells what it does.
- The Warp option `fast_math` gives NVRTC `--use_fast_math`. This switches on flush to zero (FTZ)
  of fp32 denormals and the approximate fp32 division, reciprocal and square root. It does not
  change fmad: the Warp option `fuse_fp` (default on) puts `--fmad=true` already. It does not
  change f64.
- A `wp.func` takes the options of the module of the kernel that calls it. So the junction,
  surface and captive kernels, which inline `segment` and `ring`, stay IEEE.
- **PTX** (`ptx_dump.py` of the study, Warp 1.19.0, sm120; `ptx/counts.txt`). The counts are
  equal to those of the study V1:

| Module | IEEE (b6126d2) | V1 |
|---|---|---|
| `_velocity_kernels` | 640 `div.rn`, 18 `rcp.rn`, 124 `sqrt.rn` (f32); 0 lines with `.ftz` | 640 `div.approx.ftz`, 18 `rcp.approx.ftz`, 124 `sqrt.approx.ftz`; 4505 lines with `.ftz` |
| `_junction_kernels` | 609 `div.rn`, 25 `rcp.rn`, 118 `sqrt.rn`; 0 `.ftz` | the same |
| `_surface_kernels` | 593 `div.rn`, 19 `rcp.rn`, 106 `sqrt.rn` (f32), f64 forms; 0 `.ftz` | the same |
| `_captive_kernels` | 296 `div.rn`, 12 `rcp.rn`, 56 `sqrt.rn`; 0 `.ftz` | the same |
| the 8 other modules | IEEE, 0 `.ftz` | the same |

### Same bits as the study

The 2026 warp key arrays of the six Warp crafts (`keys/warp_keys.py` of kernel joining) are
equal byte for byte to those of the study V1 (`fast-math/keys/v11`), and `stored.json` is
byte-equal. Two runs of the study gave the same bits.

### Time (the study A/B)

4 arms, 1 warm round, then 8 rounds with the start arm rotated and reversed
(`fast-math/ab.sh`, `ab_sum.py`). Median p50 in ms; the spread is the larger range of the two arms.

| Case | b6126d2 | V1 | Gain | Spread | Gain / spread |
|---|---|---|---|---|---|
| S1 (MiniPOC, 6 m/s, wave, factors, 0.15 m) | 3.441 | 3.041 | -0.400 (-11.6 %); paired +0.387 to +0.413 | 0.019 | 21.1 |
| Boat 6 m/s | 0.915 | 0.829 | -0.086 (-9.3 %) | 0.010 | 8.6 |
| Kitefoil 4 m/s | 0.981 | 0.881 | -0.100 (-10.2 %) | 0.011 | 9.1 |

The S1 graph time goes 2.878 -> 2.486 ms; the host part does not change.

### The gate (final tree)

Three interleaved pairs of `scripts/measure_step.py` runs (p50, ms), b6126d2 (a detached
worktree) in turn with the final src tree 373b5fe (`ab_gate.sh`, `run_one.sh`, `ab/gate.log`;
load average 2.1 to 4.3):

| Case | b6126d2 | Final tree (V1) | Rule |
|---|---|---|---|
| S1 | 3.430, 3.446, 3.438 | 3.047, 3.041, 3.048 | under 4 ms: pass |
| Boat 6 m/s | 0.911, 0.909, 0.912 | 0.828, 0.827, 0.829 | not slower: pass |
| Kitefoil 4 m/s | 0.977, 0.978, 0.980 | 0.879, 0.880, 0.882 | not slower: pass |

S1 graph 2.867 to 2.873 -> 2.475 to 2.480 ms. These agree with the study A/B.

### The band (19.40 item 3)

`band.py` (a copy of the study `band.py`) on the keys of the final src tree against main df1b94c
(`kernel-joining/keys/base`) and against b6126d2 (`kernel-joining/keys/t5`). The output is equal
to the study files `band-v1-vs-base.txt` and `band-v1-vs-t5.txt`. Largest value of each row
(margin = value / band):

| Row of 19.40 item 3 | Band | Against main df1b94c | Against b6126d2 |
|---|---|---|---|
| Loads and flow (of the largest value of the group) | 1e-4 | 9.33e-05 (0.93), user_boat `sim/warp/advance/step5/joint_load/pitch/total_nm`; 1045 keys | 1.52e-05 (0.15), mass_on_joint `sim/warp/advance/step1/angle/rake`; 1044 keys |
| Jacobian and linear model (relative to the largest entry) | 1e-4 | 6.33e-05 (0.63), reference_boat `sim/warp/linear/a` | 1.84e-05 (0.18), reference_boat `sim/warp/linear/a` |
| Eigenvalues (sorted, abs) | 1e-3 1/s | 7.71e-04 (0.77), saved_minipoc | 1.93e-04 (0.19), user_boat |
| Trim angles (abs) | 1e-5 rad | 6.6e-08 (0.01), mass_on_joint `trim/command/rake` | 6.1e-08 (0.01) |
| Values near zero (trim residual rows, abs) | 1e-3 | 4.01e-04 N (0.40), user_boat `trim/row/force_z` | 1.39e-04 (0.14), mass_on_joint `trim/row/moment_y` |
| Settle count, trims | 15 steps | -1 to +1 steps | -2 to +1 steps |
| Settle count, Jacobians | re-worded row | -8 to +2 steps in total (reference_boat 5064 -> 5056) | reference_boat 5042 -> 5056: its one march goes back from 108 to 125 steps (the main value); mass_on_joint 5043 -> 5041 |
| No row: Jacobian spread | - | 0.80 of its largest value (saved_minipoc, 0.112) | 0.25 |
| Keys out of band | | 0 | 0 |
| Keys changed | | 1158 | 1152 |

Against main the row "loads and flow" uses 93 % of its band (kernel joining alone: 78 %). No
health-line key changes. The same 3 keys are not finite on all sides (`trim/thrust_needed_n` of
the MiniPOC crafts; NaN on IEEE too).

### The baseline (`tests/baseline/typed_crafts.json`)

One ruled change (route (a)), as for kernel joining: one `record.py --change sim/warp --dry-run
--out REC.json` run on c50561e (sim/warp: 1152 changed, 0 new, 0 gone; outside it 0, 0, 0), then
`tests/baseline/changes/apply_change.py` with the 5 prefixes of the change of stage 5 (`captive`,
`sim/result`, `sim/trim`, `sim/advance`, `sim/warp`), so that the digests cover the earlier
sections. Keys changed: saved_minipoc 579, mass_on_joint 191, user_boat 174, saved_kitefoil 154,
file_minipoc_gomboc 28, reference_boat 26 (1152). The section of 2026-12-11 in
`tests/baseline/rulings.md` holds a digest of each craft. Guard: `pytest tests/baseline -m "not
cad_slow and not reference_slow"`: 116 passed.

- `NONE_DIGESTS` of `tests/solver/device/test_image_twin.py` is written again with the same
  ruling: 12b36c0cc0b9ff7d (None) and 6aac5af6f002424d (0.0).
- The rank-ratio guard (the ratio of the singular values of the two boat flap columns, which are
  rank-deficient: fp32 noise): 4.719e-6 under V1 (b6126d2: 3.865e-6; 1.5675e-6 of 2026-11-27).
  Ruling A of Denis (2026-12-11): `test_the_rank_ratios_are_far_from_the_tolerance` checks
  `ratio < 0.1 * RANK_TOLERANCE` (1e-5), the form of 19.35 item 8. The ratio is 21 times below the
  tolerance. The 3 times allowance and the `RANK_RATIO` constant are deleted (19.42). The headroom
  to the guard (1e-5) is 2.1 times (4.719e-6); the ratio is fp32 noise that moved about 3 times
  over two changes (1.5675e-6, 3.865e-6, 4.719e-6).

### Robustness (the study)

- **Crossing marches, S2 and the moving-pose twin.** All tests pass. Worst S2 residual: b6126d2
  4.45e-7, V1 4.43e-7. The crossing residuals (3.4e-6 and 6.0e-6), the rebuild steps and the
  health lines do not change. These rebuild steps and residuals are before 19.43 (the host repair
  of decision D-a). 19.43 changes the rebuild steps and the residual of the march up and down
  (6.0e-6 -> 5.7e-6, measured in task 2 of its plan).
- **Free flights.** 1500 steps of MiniPOC S1 and of the boat at 6 m/s: 0 values that are not
  finite, the same health lines. Largest state difference: 2.2e-5 (MiniPOC); 9.7e-5 rad/s roll
  rate (boat).
- **Trim and linearize** on the 6 Warp crafts: no new value that is not finite.
- **Near-segment probe** (`fast-math/probe.json`, `probe.txt`):
  - cut-off sweep, 200,000 pairs: 0 cut or keep flips, largest relative change 5.7e-7;
  - core sweep, 200,000 pairs: largest relative change 5.9e-2, on values with cancellation (IEEE
    against fp64: 5.3e-2); against the local scale 1/(4 pi d): 7.2e-7;
  - general pairs, 400,000: median 1.9e-7, p99 6.5e-5 (IEEE 6.2e-5);
  - exact zeros stay zero.
- **The edge case.** A point less than about 1e-19 m from a segment end, with no core (its squared
  distance is a denormal in fp32): 0 under FTZ; IEEE gives inf, NaN or a value near 1e18. This
  cannot occur at fp32 positions near 1 m (numpy fp32 emulation; the device probe checked
  1e-20 m).

### The free-surface record

The S1 part of `docs/validation/free_surface.json` was run again on the clean commit 8b1d0e3
(src of 373b5fe; `validate_free_surface.py --parts s1 --store ...`, the full table; `src/` as
the commit). The page by `--page` (no change to the page written by the run). Medians (one run
each, ms): "wave factors" 3.036 (kernel joining: 3.423), "none factors" 1.742 (1.940), "image
factors" 2.807 (3.179), "wave coupled" 3.282 (3.672). `S1_RULING` now names fast math V1
(19.42) and says that S2 is run again with fast math (the study ran the S2 tests: study test
worst residual 4.43e-7 (base 4.45e-7)). The S2 record on clean d7c0171: record script heave
4.66e-07, roll 3.41e-07 (base 4.30e-07, 3.35e-07), 0 steps above 1e-5.

### Scripts (`~/claude-scratch/2026-12-11/fast-math-v1/`)

`ptx_dump.py` (copy of the study; counts in `ptx/counts.txt`), `band.py` (copy of the study),
`band-v1-vs-base.txt`, `band-v1-vs-t5.txt`, `keys/v1`, `rec.json` and `rec.log` (the baseline
record), `run_one.sh` and `ab_gate.sh` (the gate, `ab/`). The study tools are in
`~/claude-scratch/2026-12-10/fast-math/`.

## Step time 2 (2026-12-30)

Denis, 2026-12-30: "a, b and e" of the options for the step time (A: compile the slow Python parts;
B: a faster wake on the GPU with the same results; E: a prototype of another engine), and "i want to
keep ability to run on single gpu". Branch `step-time-2` from `main` 99f8c9ee.

### Before and after

One plant step (`Plant.step`), median and 99 % value of 200 steps in ms, each case alone on the
machine (Ryzen 9 5900X, RTX 5060 Ti, environment `ros`, Warp 1.20.1), main and branch one after the
other. Seas: `Sea.jonswap`, from 0 deg, seed 1.

| Case | Limit | main, median / 99 % | Branch, median / 99 % | Change |
|---|---|---|---|---|
| MiniPOC, calm | 5.0 | 3.41 / 3.45 | 2.24 / 2.28 | -34 % |
| MiniPOC, 0.1 m sea, 2.0 s | 5.0 | 3.92 / 3.97 | 2.64 / 2.69 | -33 % |
| MiniPOC, 0.3 m sea, 2.7 s, hulls in the water | 5.0 | 6.53 / 6.63 | 3.12 / 3.20 | -52 % |
| POC, calm | 12.5 | 5.26 / 5.29 | 3.20 / 3.22 | -39 % |
| POC, 1.0 m sea, 5 s | 12.5 | 5.74 / 5.88 | 3.54 / 3.64 | -38 % |
| POC, calm, loss of lift by cavitation on | 12.5 | 5.55 / 5.60 | 3.48 / 3.51 | -37 % |
| POC with hydraulics, calm | 12.5 | 7.17 / 7.37 | 4.94 / 5.09 | -31 % |
| POC with hydraulics, 1.0 m sea | 12.5 | 7.63 / 7.89 | 5.30 / 5.52 | -30 % |
| POC with hydraulics and six radars, calm | 12.5 | 7.54 / 7.70 | 5.19 / 5.39 | -31 % |
| POC with hydraulics and six radars, 1.0 m sea | 12.5 | 9.29 / 10.75 | 5.65 / 5.92 | -39 % |

The GPU part alone (the graphs run one by one): MiniPOC calm 2.61 to 1.46 ms, POC calm 4.62 to 2.57
ms (-44 %).

### The desk on the same GPU

`ros/scripts/desk_gate.py --desk vessels/minipoc/minipoc.py` (the MiniPOC plant in real time, calm
water, the bridge, Chrome with the page at quality medium and 60 frames a second), 40 s of sim time,
one GPU for the two. `main` is the package of `main` with the same nodes and the same page. The
screen of the machine was locked; the page drew 53 to 54 frames a second in each run, with no error.

| Run | Steps | Late steps | Mean step, ms | Largest step, ms | Sim s / wall s |
|---|---|---|---|---|---|
| main, page 1 | 8,083 | 7,330 | 4.79 | 14.1 | 40.4 / 43.4 |
| main, page 2 | 8,083 | 7,219 | 4.77 | 14.6 | 40.4 / 43.3 |
| Branch, page 1 | 8,166 | 668 | 3.18 | 96.6 | 40.9 / 41.0 |
| Branch, page 2 | 8,166 | 591 | 3.17 | 83.9 | 40.9 / 41.0 |
| main, no page (25 s) | 5,171 | 151 | 3.60 | 8.6 | 25.9 / 25.9 |
| Branch, no page (25 s) | 5,003 | 15 | 2.50 | 7.1 | 25.0 / 25.1 |

With the page, `main` does not keep real time (7 % slow); the branch does, with 7 to 8 % late steps.
**Open:** one step of 84 and 97 ms in the two page runs of the branch, at another sim time in each
(10.2 and 22.8 s), so it is not a step of the plant that is always slow. The runs with a page of
2026-12-18 have such steps too (45 and 57 ms, `live_desk.md` 4.2). The cause was not looked for.

### What changed on the GPU

1. `wake_lines` writes one record of two `vec4` for each wake segment (start corner and net
   circulation, end corner and core radius); `wake_chunks` reads only the records.
2. `load_vec4` and `inverse_sqrt`: two CUDA snippets, one load of 16 bytes in place of four of 4,
   and the reciprocal square root in one instruction. Warp has no form for them.
3. `segment_scaled`: one form of Biot-Savart with no division by `4 pi`; the sum is divided one time.
   Against fp64 on 2 million pairs its accuracy is that of the form before it.
4. The pairs that are not one line are in a loop of their own; at most 2048 threads along the points;
   blocks of 128 threads.
5. `row_distance` and `cut_fraction` run one thread for each strip; the first loop of `cut_parts`
   stops when the two answers are known.

### What changed on the host

1. `hydrosandbox/kernels.py` (before: `sensors/kernels.py`) has all the Numba kernels: also the sums
   of the sea (`sea_heights`, `sea_velocities`), the volume of a loft below the water
   (`clip_volume`) and the reading of an A212 radar (`nearest_water`). It is the one module that
   imports Numba; the others import it inside their functions.
2. `_cross.cross` in place of `np.cross` in the step: the same bits, 0.7 us in place of 14.6 us for
   two vectors.
3. `Plant.warm` makes a second throwaway step in a small sea when the run starts in calm water. With
   no such step the first step in a sea took 784 ms with an empty cache of Numba.

### The results

1232 keys of the baseline moved (`tests/baseline/rulings.md`, 2026-12-30), all in the band of 19.40
item 3: at most 0.29 of the limit of its row. 1152 are below `sim/warp`. The other 80 are values of
the CPU engine of `reference_boat`: 2e-15 at most, from the other order of the sum in `clip_volume`.
A height of the sea is now not the same bits as the formula in NumPy, but the same to 1e-12 m.

**One guard was sensitive to a round-off (accepted by Denis on 2026-12-30):**
`test_the_free_far_end_distances_stay_near_their_measured_values` (`free_wake_m=math.inf`, a setting
that is not the default; the stated limit of design 19.35). It read one sweep; its guard is 3 times the measured
distance from a cubic: 0.0199 N. The branch gives 0.0586 N, from one speed (6.10 m/s). The same
sweep with all the speeds moved by some millionths of a m/s, distance of the vertical force in N:

| Shift, 1e-6 m/s | 0 | +1 | -1 | +2 | -2 | +3 | -3 | +5 |
|---|---|---|---|---|---|---|---|---|
| main | 0.0065 | 0.0053 | 0.0066 | **0.0262** | 0.0072 | **0.0388** | 0.0078 | 0.0129 |
| Branch | **0.0586** | 0.0058 | 0.0066 | 0.0056 | 0.0079 | 0.0056 | **0.0301** | 0.0055 |

Bold: above the guard. So `main` is also above it with a change of the size of a round-off, at two of
the eight shifts, as the branch is; the largest value is on the branch. The other tests of that file
pass, and with `free_wake_m=None` the two agree (0.00029 and 0.00027 N). The guard keeps its value;
the test now reads the median of five sweeps (shifts 0, 1 and 2 millionths to each side).
Script: `far2.py`.

### The prototype of another engine (option E)

The six wake sums of one step, on the data of a real step, with no Warp:

| Engine | MiniPOC, ms | POC, ms |
|---|---|---|
| Warp, main | 1.24 | 2.19 |
| Warp, branch | 0.66 | 1.18 |
| C++ CUDA | 0.53 to 0.61 | 0.95 to 1.08 |
| Rust on the CPU, 12 cores, AVX2 (from its rate, 11 G pairs a second) | 6.6 | 12.6 |

So the language was not the cause of the slow sums; the form of the data was. A C++ engine would win
about 0.1 to 0.2 ms of a step now. The engine stays in Warp (as decided on 2026-11-26).

### What limits a step now

- MiniPOC in a sea with its hulls in the water: the host (3.1 ms; the GPU needs 1.6 ms of it). The
  two loads of the hulls were the largest part; they are compiled now (next section).
- POC with hydraulics: the model of the hydraulics takes about 1.4 ms: 250 inner steps of 50 us. It
  is compiled with `-O2` already.

### Scripts (`~/claude-scratch/2026-12-30/step2/`)

`bench.py` and `pair.sh` (the table), `desk.sh` and `dt.py` (the desk), `nsys.sh` (the split of the
kernels), `seg.py` (the accuracy of the segment), `keys.sh` and `cmpkeys.py` (the baseline),
`native/` (the C++ prototype), `firstsea.py`.

## The hull load (2026-12-30)

Denis, 2026-12-30: "can you optimize hull load ?". Branch `hull-load` from `main` 1d4a2bc9. The load
of a hull over one step (`HullStrips.load`) is one Numba kernel now (`kernels.hull_load`), with the
same equations; the height of the sea and the velocity of its surface come from one read
(`kernels.sea_surface`).

| Part, MiniPOC, 0.3 m sea, two wet hulls | main | Branch |
|---|---|---|
| One hull load, us | 503 | 24 |
| The immersion of one hull, us | 9.1 | 1.9 |
| All the hull work of a step, us | 1417 | 317 |

One plant step in ms (`bench.py`, 150 to 200 steps, alone on the machine, main and branch one after
the other):

| Case | main, median / 99 % | Branch, median / 99 % | Host work, main / branch |
|---|---|---|---|
| MiniPOC, 0.3 m sea, 2.7 s, hulls in the water | 3.06 / 3.18 | 2.63 / 2.74 | 3.06 / 1.93 |
| MiniPOC, calm, hulls dry | 2.24 / 2.28 | 2.23 / 2.27 | 1.29 / 1.25 |
| SiFly, 0.5 m sea, 3.5 s, hull in the water | 1.79 / 2.07 | 1.56 / 1.80 | 1.77 / 1.22 |
| SiFly, 0.8 m sea, 3.5 s, hull in the water | 1.82 / 3.29 | 1.56 / 2.58 | 1.79 / 1.21 |

The step now waits for the GPU again (0.67 ms, MiniPOC with wet hulls), so a faster host does not
make this step shorter.

**The results.** 8,000 loads of the two MiniPOC hulls (drawn heel, trim, speed, depth, sea and step;
with and without a dry stern and the wave drag; with and without the load before) differ from the
NumPy form by 4e-14 of the largest value at most. The height of the boat after 55 steps is the same
to 1e-9 m.

**The first touch.** The first load of a process has to load the kernel: 5.2 ms with a full cache of
Numba, 2.25 s with an empty one, at the moment of a landing. So `Plant.warm` also makes one
throwaway load of the hulls (`Simulator.warm_hulls`): the first touch then takes 0.15 ms, with a
full and with an empty cache.

Not timed: the take-off run files (their section tables are not in the stores of this machine's
scratch folder). Scripts: `hullt.py`, `hullcmp.py`, `firsttouch.py`, `pair2.sh`.

## The early loads (2026-12-30)

Denis, 2026-12-30: "can you continue finding optimisation ?". Branch `step-time-3` from `hull-load`.
The time line of a MiniPOC step (`tl.py`) showed the host and the GPU one after the other for a part
of the step: the host waited for the whole GPU step, and the GPU then waited for the host.

1. **Two graphs for one step** (`solver/device/step.py`, "the early finish"). The last part of a GPU
   step moves the free wake and writes the state. No load of the step reads it. It is a graph of its
   own now. `WarpEngine.finish` gives the loads when the first graph is done, and the host updates
   the body, reads the sensors and starts the next step while the GPU moves the wake.
2. **The hinge moments of the flaps** in Numba (`kernels.hinge_moments`): 141 -> 25 us a step, with
   the bits of the old form.
3. **The wave frame and the body update** with fewer small NumPy calls: 44 -> 13 us, 48 -> 32 us.

One plant step in ms (`bench.py`, 250 steps, alone on the machine, the two branches one after the
other):

| Case | `hull-load`, median / 99 % | `step-time-3`, median / 99 % | GPU work |
|---|---|---|---|
| MiniPOC, calm | 2.25 / 2.30 | 1.53 / 1.56 | 1.47 |
| MiniPOC, 0.1 m sea, 2.7 s | 2.64 / 2.67 | 1.92 / 1.95 | 1.60 |
| MiniPOC, 0.3 m sea, 2.7 s, hulls in the water | 2.64 / 2.74 | 1.91 / 2.01 | 1.62 |
| POC, calm | 3.19 / 3.24 | 2.56 / 2.59 | 2.56 |
| POC, 1 m sea, 5 s | 3.54 / 3.64 | 2.73 / 2.84 | 2.74 |
| POC with hydraulics, calm | 4.99 / 5.56 | 3.91 / 4.10 | 2.57 |
| POC with hydraulics and six radars, 1 m sea, 5 s | 5.62 / 5.92 | 4.58 / 4.90 | 2.74 |

The POC step with no hydraulics is now as long as its GPU work: only a faster GPU part makes it
shorter. With hydraulics the largest host part is the FMU (about 1.4 ms, not changed).

**The results.** The digests of a march (`NONE_DIGESTS`) did not change with the two graphs. The early
finish and the full one give the same bits in the loads and in the state
(`test_an_early_finish_gives_the_count_of_the_nodes_with_the_next_step`). The height of the boat after
the run is the same to 1e-9 m in the seven cases.

**What changes for a flight.** The host does not know the result of the wake phase when it takes the
loads. So the line "free wake nodes were above the plane" and the fault of a wake that is not finite
come one step later than before, and those of the last step of a flight do not come. After such a
fault the body has made one more step, with finite loads. `step`, `march`, a trim and the reference
engine are as before. Cost if wrong: a health line has the number of the next step.

Scripts: `tl.py`, `tl.sh` (the time line), `after.py` (the host parts), `pair.sh`.

**The tests.** The full run had 5246 passed and 2 failed. One failure was the list of the state items
in `test_kept_trim.py` (two new items, now named). The other,
`test_the_reference_arrays_are_those_of_the_step[stop-t_behind_flat]` (two calculations of the
reference engine must give the same bits), did not come back: 0 of 531 repeats in 12 processes, on
main and on the branch, and 7 runs of the test. The place of the arrays of its solve in memory does not
change the result. The branch does not change the code that it runs. The cause is not known.

## One long step in a flight (2026-12-30)

Two flights of 2026-12-30 with the desk page had one step of 84 and 97 ms, at another time in each.
The probable cause is a full pass of Python's garbage collector: it reads all the objects of the
process (339,000 in the plant node) and holds the interpreter for 58 to 146 ms.

- In a flight the count of new objects does not move. It stood at 1,781 to 1,837 for 38 s, and a pass
  starts at 2,000. So a small burst of objects starts a pass, at any time, and the pass can be a full
  one.
- **Not seen directly:** four more flights of 40 to 45 s (one with the code of the two flights) had
  no pass and no long step. So the cause is probable, not proved.

`hs_plant.entry.run_node` now makes one full pass before the spin and takes the objects of the start
out of the later passes (`gc.freeze`); they live as long as the node. A full pass that a test thread
started in a flight took 65.0 ms before the change and 0.13 ms after it. The start of a node is about
0.06 s longer. A test flight with no node (`Plant` in a script) does not have this change.

The page run with the early loads: 8,019 to 9,079 steps, 1.5 to 1.6 % late (7 to 8 % before), mean
step 2.06 ms.

Scripts: `gcsite/sitecustomize.py`, `deskgc.sh`, `clientgc.sh`, `gcflight.py`.

## The laptop with an RTX A2000 (2026-12-30)

Denis, 2026-12-30: a goal is that the simulator also works on a slower laptop with an A2000. Not
measured on the laptop since the changes of 2026-12-30. An **estimate** from its records of
2026-12-24 (`hull.md` 6 and 7.5: MiniPOC 9.6 ms, POC 14.7 ms) against the record machine before the
changes (3.41 and 5.26 ms): the laptop is 2.8 times slower. So now, with no page: MiniPOC calm about
4.3 ms (limit 5), POC calm about 7.2 ms (limit 12.5). The page alone takes 7.5 to 8.0 ms of that GPU
for a frame (`live_desk.md` 8.3), so 60 frames a second take almost half of it: with the page the
MiniPOC does not keep real time there by this estimate, and the POC is at its limit.

**The time step of the MiniPOC (measured on the record machine, no change of the craft file).** The
lattice of each step is that of the rule of `Solve.part`; 1 s of flight with the command of the trim
held, `Sea.jonswap` 0.3 m, 2.7 s, seed 1. The difference is that of the height from the flight at
2.5 ms, the largest at 0.25, 0.5, 0.75 and 1.0 s.

| Time step, ms | Rings | Step, calm / sea, ms | Share of real time, calm / sea | Difference of the height, mm | Rake of the trim, deg |
|---|---|---|---|---|---|
| 2.5 | 440 | 4.41 / 4.78 | 1.76 / 1.91 | - | 0.669 |
| 5 (now) | 224 | 1.51 / 1.89 | 0.30 / 0.38 | 2.6 | 0.741 |
| 6.25 | 188 | 1.36 / 1.81 | 0.22 / 0.29 | 2.9 | 0.971 |

At 8.33 and 10 ms the gate `step_ratio` of the elevators fails at 8 m/s (2.63 and 3.16, limit 2).

**The time step of the POC (measured on the record machine, no change of the craft file).** Denis,
2026-12-30: the main problem on the laptop is the POC. 1.5 s of flight at 25 kt with the command of
the trim held, `Sea.jonswap` 1.0 m, 5 s, seed 1. The counts are the chordwise rings of the front foil,
front struts, elevators and rudders. The difference is that from the flight at 6.25 ms, the largest at
each 0.25 s. "Full" is `plant_sensors.py` (hydraulics and six radars).

| Time step, ms | Counts | Rings | Step, ms | Share of real time | Height, mm | Pitch, deg | Full: step, ms / share |
|---|---|---|---|---|---|---|---|
| 6.25 | 9-9-4-6 | 584 | 7.82 | 1.25 | - | - | |
| 12.5 (now) | 6-6-3-4 | 364 | 2.71 | 0.217 | 4.8 | 0.047 | 4.57 / 0.365 |
| 12.5 | 5-5-3-3 | 314 | 2.52 | 0.201 | 5.1 | 0.045 | |
| 16.67 | 6-6-3-4 | 364 | 2.31 | 0.139 | 5.0 | 0.065 | 5.05 / 0.303 |
| 16.67 | 5-5-2-3 | 282 | 1.98 | 0.119 | 5.2 | 0.059 | 4.54 / 0.272 |
| 25 | 5-5-2-3 | 282 | 1.88 | 0.075 | 7.7 | 0.087 | |

At 16.67 ms with 5-5-2-3 one gate fails: `step_ratio` of the front foil at 35 kt, 2.067 (limit 2).
With 4 rings the ring behind the hinge is too long at 15 kt (0.446, limit 0.5). These flights had
wider limits. Not measured: 15 and 35 kt in flight, turns, a flight with a controller.
Decision of Denis, 2026-12-30: the time step of the POC stays 12.5 ms.

The GPU time of a step by kernel, us (`nsys.sh`): MiniPOC 1410, of it the wake sums 654 (the two
that move the free wake 398); POC 2510, of it 1174 (644).

Scripts: `dt/` (`dt.sh`, `run.py`, `dtset.py`), `nsys.sh`.


## The late steps of the POC in a crash (2026-12-30)

**What was seen.** In the crash flight of the POC with the page (6 s, the craft put at the water at
2 s with 25 deg of heel and 15 deg bow down), 34 to 39 of about 480 steps ended after their 12.5 ms.

**The cause.** The solver, not the page and not ROS. When a ring goes dry or wet, the device makes
the block of its rigid group in the preconditioner again (`precond` module, trigger 1). While a foil
crosses the surface this occurs in almost each step: 53 steps with a block made, 55 steps with the
line `foil_cuts_surface`. The largest POC block has 204 rings. Such a step took 8.3 ms, a usual step
2.3 ms; with the page on the same GPU many of them went above 12.5 ms.

**The change.** The same Gauss-Jordan elimination, in place (half of the values), and all threads
search the pivot (one thread before). The result has the same bits.

| | Before | After |
|---|---|---|
| Kernel, POC blocks (204, 80, 80 rings), ms | 5.10 | 2.73 |
| Kernel, MiniPOC blocks (128, 48, 48 rings), ms | 1.25 | 0.80 |
| POC step with a cut foil, no page, median of 55, ms | 8.26 | 5.77 |
| MiniPOC step with a cut foil, no page, median of 26, ms | 3.57 | 3.16 |
| POC crash with the page, late steps (2 flights each) | 34 and 39 of 481 and 490 | 1 and 1 of 482 and 481 |
| POC crash with the page, largest step (2 flights each), ms | 15.6 and 15.3 | 13.9 and 13.8 |

The height of the two crafts is equal at each step of the flights with no page (largest difference 0).

**The last late step.** A step whose residual is above 1e-5 runs a second time with all blocks made
again (trigger 2). In the crash this occurs one time, at 2.86 s, in each flight with the page. The
residual goes up before it: 3.7e-6 to 9.5e-6 in the six steps before. So a step with a residual above
0.2 of the band and no block made now makes the next step make all blocks (trigger 3). The factor is a
choice, from this table (flights with no page; 6 s in waves with the command of the trim held):

| Steps that run a second time | No trigger 3 | 0.5 of the band | 0.2 of the band | 0.1 of the band |
|---|---|---|---|---|
| POC crash, 4 s | 1 | 0 | 0 | 0 |
| MiniPOC landing, 5 s | 4 | 3 | 0 | 0 |
| POC, waves 1.0 m, 5 s | 3 | | 0 | |
| MiniPOC, waves 0.1 m, 2 s | 8 | | 2 | |

The cost is small: 30 steps with a block made in place of 29 (POC, waves), 61 in place of 60
(MiniPOC, waves). The mean step time does not go up.

| POC crash with the page, 2 flights each | No trigger 3 | Trigger 3 |
|---|---|---|
| Late steps | 1 and 1 | 0 and 0 |
| Steps that run a second time | 1 and 1 | 0 and 0 |
| Largest step, ms | 12.4 and 13.0 | 11.1 and 10.8 |

In one of the two flights with no trigger 3, the late step was a different one (2.45 s, 12.4 ms).
So the margin is small: a step that makes the large POC block takes up to 11 ms with the page.
Not measured: the laptop.

Scripts: `~/claude-scratch/2026-12-30/late/` (`steps.py`, `blocks.py`, `bench.py`, `resid.py`, `sea.py`).

## The far wake (2026-12-31)

Design: `docs/superpowers/specs/2026-12-31-far-wake-design.md`. The sums over the wake read the far
rows in groups (`Solve.wake_merge` 0.2), and the threads of a sum share the live rows equally (before:
all rows of the buffer, so the last threads had no work).

**The GPU work of one step** (kernel times of nsys, calm water, the RTX 5060 Ti), us:

| | MiniPOC, all | MiniPOC, wake sums | POC, all | POC, wake sums |
|---|---|---|---|---|
| Before | 1508 | 718 | 2733 | 1263 |
| Equal share of the live rows only | 1491 | 698 | 2686 | 1212 |
| And merged rows, 0.2 | 1201 | 382 | 2126 | 603 |

The three kernels that make the merged rows take 36 us. The share of 0.4 gives 1131 and 2011 us in
the trial form, 0.8 gives 1098 and 1968 us.

**The time of one plant step**, median of 300, ms (the branch and the main checkout in turn, two
times, alone on the machine; the second pass):

| | Before | After |
|---|---|---|
| POC, calm | 2.79 | 2.19 |
| POC, waves of 1.0 m | 2.96 | 2.51 |
| MiniPOC, calm | 1.69 | 1.57 |
| MiniPOC, waves of 0.3 m | 2.18 | 2.20 |

The MiniPOC in waves does not get faster on this machine: its host part (2.2 ms) is the longer part.
On a slower GPU the smaller GPU work counts. Not measured: the laptop.

**The error.** Largest difference to the same flight with each row, over the flight (the command of
the trim held, from the trim):

| Flight | Range of the height, mm | Height, mm | Pitch, deg | Roll, deg |
|---|---|---|---|---|
| POC, flap pulse of 0.05 rad, 3 s | 329 | 0.007 | 0.0000 | 0.0000 |
| POC, rudder step of 0.03 rad, 3 s | 19 | 0.001 | 0.0000 | 0.0000 |
| POC, waves of 1.0 m, 5 s | 405 | 0.023 | 0.0002 | 0.0000 |
| MiniPOC, flap pulse, 2 s | 203 | 0.49 | 0.022 | 0.025 |
| MiniPOC, rudder step, 2 s | 27 | 0.000 | 0.0000 | 0.0001 |
| MiniPOC, waves of 0.3 m, 4 s | 487 | 0.21 | 0.018 | 0.026 |

The time step makes a larger error: 2.6 mm for the MiniPOC and 4.8 mm for the POC (the tables of
"The laptop with an RTX A2000"). In the flap pulse of the MiniPOC the difference is below 0.001 mm
until the craft is 17 cm higher, and then goes up. The cause was not looked at.

**The settled loads** (`tests/validation/test_free_wake_craft.py`): the elevator load of the reference
boat is 72.9937 N with each row and with the merged rows. It is 0.0015 N off a cubic over the speed
range (0.0016 N before). The eigenvalues of the linear model of the boat move by 2.2e-4 1/s at most.

**Not kept.** The velocity at each second free node only, with linear interpolation between them: 60
to 120 us less, but the MiniPOC in calm water then differs by 3.8 mm after 2 s.

Scripts: `~/claude-scratch/2026-12-31/explore/wm/` (`tr.sh`, `bench.sh`, `acc2.sh`, `fly.py`).

## The start of a flight on a machine with other work (2026-12-31)

OpenBLAS (the BLAS of NumPy) starts one thread for each logical processor. When other programs use
some of them, its threads wait for each other in a loop. With 6 other programs on the 24 logical
processors of the record machine, the inverse of a matrix of 224 x 224 takes 680 ms with 24 threads,
and 1 ms with 1, 4, 6 or 12 threads. A captive case with the calm-water plane makes one inverse on
the host, and a trim makes some tens of them.

Now the build of a simulator and the inverse of a captive case use one BLAS thread
(`hydrosandbox._blas`). The result also does not depend on the count of processors any more. The sums
over the source panels of the pods are compiled (`kernels.panel_flow`, `kernels.panel_potential`):
the value is the same within 1.4e-14 for a largest value of 81, and the time is 0.03 s in place of
0.39 s for 800 points and 1152 panels.

The time from the start of Python to the second step of a flight, s:

| | 6 other programs, before | 6 other programs, after | Quiet machine, before | Quiet machine, after |
|---|---|---|---|---|
| SiFly (with a trim) | 30.3 | 6.9 | 3.3 | 2.7 |
| MiniPOC | 24.8 | 10.7 | 5.8 | 4.6 |
| POC | 25.5 | 11.8 | 6.9 | 5.9 |

In the last column 0.4 s is taken off: the worktree of the measurement had no compiled Python files.
The steps of a flight do not change: they use no threads of the BLAS (measured with 1, 4 and
24 threads). The first flight after an update compiles the
kernels of `hydrosandbox.kernels` again (17 s for the SiFly with 6 other programs).

Script: `~/claude-scratch/2026-12-31/explore/startbench.sh`.

## The solve stops when it is done (2026-12-31)

The solve of a step made 5 iterations each time. The source has a stop test (`kelley1995` Algorithm
3.6.3, step 2: an iteration starts only while `|r| > epsilon |b|`). It is now in the kernel, with
`epsilon` 2^-23, the spacing of the fp32 numbers at 1. The largest count stays 5.

The relative residual `|b - A x| / |b|` for a fixed count and with the stop test (300 steps in calm
water, 500 steps in waves, the command of the trim held):

| Count | MiniPOC calm, largest | MiniPOC 0.3 m, median / largest | POC calm, largest | POC 1.0 m, median / largest |
|---|---|---|---|---|
| 2 | 1.8e-07 | 2.8e-07 / 8.9e-06 | 1.8e-07 | 3.9e-07 / 3.3e-06 |
| 3 | 1.8e-07 | 2.1e-07 / 5.9e-06 | 1.8e-07 | 3.1e-07 / 4.6e-07 |
| 5 (before) | 1.8e-07 | 2.0e-07 / 4.2e-06 | 1.8e-07 | 3.1e-07 / 4.0e-07 |
| Stop test, at most 5 (now) | 1.7e-07 | 2.0e-07 / 4.1e-06 | 1.8e-07 | 3.1e-07 / 4.3e-07 |

| GPU time, us | MiniPOC, solve | MiniPOC, step | POC, solve | POC, step |
|---|---|---|---|---|
| 5 iterations | 108 | 1201 | 248 | 2121 |
| Stop test | about 35 | 1128 | 71 | 1949 |

A norm that is not finite does not stop the iterations: they carry the value into the circulation,
and the step gives its fault as before.

### The cut at the water runs in parallel

`cut_parts` had one thread for each part, so one thread did all rings and nodes of a strut. It now
has one block of 1024 threads and three stages with a barrier between them (as the solve): the tests
of each ring and node, the new place of each strut node, the mode of each part. The equations and the
order of each sum are the same.

| GPU time, us | MiniPOC, cut | MiniPOC, step | POC, cut | POC, step |
|---|---|---|---|---|
| One thread for each part | 93 | 1128 | 164 | 1949 |
| One block of threads | less than 13 | 1051 | less than 20 | 1791 |

### The three changes of this day together

Wall time of a step, ms, on a machine with no other work (RTX 5060 Ti, median of 300 steps, the
largest of two runs): `main` 94ea5c4d against the far wake, the stop test and the parallel cut.

| Case | `main` | Now | GPU part, `main` | GPU part, now |
|---|---|---|---|---|
| POC, calm | 2.79 | 1.86 | 2.80 | 1.86 |
| POC, waves of 1.0 m | 2.96 | 2.27 | 2.97 | 2.12 |
| MiniPOC, calm | 1.71 | 1.42 | 1.58 | 1.11 |
| MiniPOC, waves of 0.3 m | 2.23 | 2.19 | 1.72 | 1.32 |

The MiniPOC in waves waits for the host (2.2 ms), so the wall time does not change on this machine.
On a slower GPU the GPU part counts: not measured. Scripts:
`~/claude-scratch/2026-12-31/explore/iters.py`, `wm/tr2.sh`, `wm/bench2.sh`.

Eight flights with the controller (`scripts/boat_take_off.py`: take-off in calm water and in waves,
landing, crash; MiniPOC and POC, 18 s and 45 s) against `main` 94ea5c4d: the height differs by
0.035 mm at most, the speed by 0.1 mm/s, the pitch by 0.0005 degrees. The time of the last touch,
the deepest hull point and the largest acceleration are the same (crash: 0.66 g up for the MiniPOC,
1.37 g for the POC).

## The CPU part of the step (2026-12-31)

Many small calculations of the host are compiled now (`hydrosandbox.kernels`), with the same
equations: the side load of a pod (`pod_side`), the strut section at the water (`strut_waterline`),
the wet volume of a loft (`wet_loft`) and the fit of the plane of the sea (`plane_fit`). The hull
stations are at equal distances on a line, so the phase of each component of the sea goes on by one
angle from station to station (`sea_line`): the sea at the stations needs a sine and a cosine at
the first station and for the step only. The motion of each frame is made one time for a step.

Median time, ms, 300 steps, quiet machine (Ryzen 9 5900X, RTX 5060 Ti):

| | CPU part, before | CPU part, after | Step, before | Step, after |
|---|---|---|---|---|
| MiniPOC, calm water | 1.36 | 0.98 | 1.40 | 1.34 |
| MiniPOC, waves of 0.3 m | 2.17 | 1.60 | 2.17 | 1.76 |
| POC, calm water | 1.25 | 0.86 | 1.85 | 1.85 |
| POC, waves of 1.0 m | 1.63 | 1.18 | 2.26 | 2.13 |

In waves the CPU part is still the limit of the MiniPOC (GPU part 1.32 ms). The rest of the CPU
part is in many small parts. The first start after an update compiles the kernels: 16.8 s in place
of 15.6 s. The next starts do not change (4.3 s).

The values change by the rounding: 183 values of the baseline by at most 1.3e-12 of their size, and
eight flights with the controller by at most 0.0002 mm of height.

Script: `~/claude-scratch/2026-12-31/cpu/bench.sh`.

## One block of the preconditioner for each part (2027-01-01)

When a ring goes dry or wet, the device makes the blocks of the preconditioner again. Before, a block was
a rigid group: the front foil and its two struts are one block of 204 rings in the POC. Now each part has
its own block, and the device makes all of them side by side. Each block is made again when one ring of
the craft goes dry or wet, because such a ring also changes the matrix of the parts beside it. A march
step has at most 8 iterations of the solve (5 before). A captive case keeps its 5.

| | One block for each rigid group | One block for each part |
|---|---|---|
| POC, blocks (rings) | 204, 80, 80 | 108, 48, 48, 48, 48, 32, 32 |
| All blocks made, kernel, ms | 2.77 | 0.46 |
| All blocks made, 2 times the rings along the chord of the aft units, ms | 2.75 | 0.46 |
| All blocks made, 4 times these rings (1308 rings), ms | 44.9 | 10.8 |

The time of one step, ms (RTX 5060 Ti, two runs each, the command of the trim held; before / now):

| Flight | Usual step | Step with the blocks made | Longest step | Steps that ran again |
|---|---|---|---|---|
| POC, calm, 5 s | 1.79 / 1.80 | no such step | 1.82 / 1.84 | 0 / 0 |
| POC, waves of 1.0 m, 5 s | 2.19 / 2.32 | 5.61 / 3.44 | (the first hull touch: 17) | 0 / 1 |
| POC, crash, 4 s | 1.87 / 1.81 | 4.96 / 3.02 | 5.49 / 5.12 | 0 / 1 |
| MiniPOC, calm, 5 s | 1.31 / 1.34 | no such step | 1.36 / 1.41 | 0 / 0 |
| MiniPOC, waves of 0.3 m, 5 s | 1.70 / 1.80 | 3.00 / 2.51 | 4.99 / 2.82 | 1 / 0 |
| MiniPOC, landing, 5 s | 1.55 / 1.60 | 2.64 / 2.14 | 4.13 / 2.39 | 2 / 0 |

The height at the end is the same to 0.01 mm; in the landing of the MiniPOC it differs by 0.3 mm.

**The cost.** The smaller blocks need about one iteration more, and in waves the solve goes on at the level
of the fp32 rounding: 0.1 ms for a usual step. A stop at 2 or 4 times the tolerance gives back 0.05 ms at
most: not kept.

**The early band (trigger 3) helps less.** With more iterations the residual stays at the rounding level until
the blocks are too old. In the test march that crosses the surface at 3 m/s, step 11 runs again, and the residual
of step 10 is 4e-7.

**Not kept** (on 200 recorded steps of the POC crash, or in flight):

- at most 5 iterations with a block for each part: one step of the POC in waves ends outside the band (2.5e-5
  against 1e-5);
- only the block of the part with the changed ring: 5 steps of the POC crash and 11 of the MiniPOC in waves
  run again;
- the old blocks with 5 or 15 iterations: 41 and 15 misses in 199 steps;
- a change of the inverse for the changed rows and columns only: 1 miss, and the same count of iterations;
- one Newton-Schulz step of the old inverse in each step: 39 misses;
- 4, 8 or 16 loads in flight for each thread in the elimination: 2.56, 4.60 and 5.28 ms against 2.75 ms for
  the blocks of the rigid groups.

Not measured: the laptop. Scripts: `~/claude-scratch/2027-01-01/precond/` (`record.py`, `study.py`, `bench.py`,
`fly.py`, `fine.py`).

## The stall delay of each strip (2027-01-02)

One plant step in ms (`bench.py`, alone on the machine, main and branch one after the other, with the
kept section tables):

| Case | main, median / 99 % | Branch, median / 99 % |
|---|---|---|
| POC, calm | 2.369 / 2.427 | 2.379 / 2.407 |
| POC, 1 m sea, 4.5 s | 2.913 / 3.148 | 2.836 / 3.012 |
| MiniPOC, calm | 1.450 / 1.497 | 1.462 / 1.500 |
| MiniPOC, 1 m sea, 4.5 s | 1.809 / 1.923 | 1.807 / 1.927 |

The delay has no cost that this test can show: the state moves one time in a step, in one more kernel.
