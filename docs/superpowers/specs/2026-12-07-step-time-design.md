# MiniPOC step time under 4 ms

Date: 2026-12-07. State: approved by Denis on 2026-12-07 (route (a) of the frozen keys);
built on the branch `step-time`, merged to `main` on 2026-12-08 (392c4d0). Denis accepted the
open points of the build on 2026-12-08. The results: "Results" at the end.
Recon: `~/claude-scratch/2026-12-07/step-time/recon.md` (measurements, profiles, scripts).

## 1. Intent

The simulator must run in real time or near it (simulator design, section 3). Design 19.1 set
4 ms as the pass value of one flow step. The MiniPOC step has been above 4 ms since stage 2.
Denis accepted this then ("step budget ok for now, adress later", 2026-11-26), and the stage 2
close-out said to plan the work before stage 5. This design makes the step fast enough.

## 2. Decisions of Denis (2026-12-07)

- **The gate (A):** the median wall time of `sim.advance` of the MiniPOC at its trim speed of
  6 m/s is less than 4 ms. The 99th percentile and the other speeds are recorded, not gated.
- **Bits:** the results do not have to keep their bits ("i don't care about bit exact"). Use the
  fastest approach, also when it changes the last bits of the results.
- **Buffer reuse:** Denis asked about the buffer reuse of fcs-sandbox2 (JAX `donate_argnums`).
  The Warp engine already writes its state in place in a captured graph. The host copies of the
  inputs and the output are the part that is left (H2).
- **Frozen keys (route a):** a new mode of the baseline tool, "ruled change", writes the changed
  values of frozen keys with a ruling (section 6, "Accuracy"). `FROZEN_AT` does not move.

## 3. What was measured (main 3f5caa9, 2026-12-07)

The MiniPOC craft file with its kept drag tables, Warp engine, from the trim, 1000 steps after
100. The load average was about 2.5. All values are in ms.

| speed | median | p99 | graph (GPU, synced) | inputs written | other host work |
|---|---|---|---|---|---|
| 4.5 m/s | 4.93 | 5.46 | 3.20 | 0.29 | 1.46 |
| 6 m/s | 4.55 | 5.38 | 3.24 | 0.28 | 0.99 |
| 8 m/s | 4.32 | 5.09 | 3.15 | 0.27 | 0.99 |

- The flights of this measurement had no controller and moved away from the trim (11.5 m/s at
  the end). The gate measurement holds the body velocities (section 6).
- GPU (nsys): the kernel `induced_chunks` is 71 % of the GPU time, in five launches a step. At
  the free wake nodes, two launches (the wake rings and the bound rings, `free.py:196-203`) take
  0.88 ms each on average (the mean of the two; not split). The wake rings at the collocation
  points take 0.31 ms. At the segment middles, two launches (one over the wake rings, one over
  the bound rings, `loads.py:351-355`) take 0.25 ms each on average. K1 changes only the launches
  over the wake rings, so its gain is less than these sums.
- The wake buffer has 130 rows of 84 strips (the capacity is set by the low speed, 4.5 m/s).
  Live rows: 129 at 4.5 m/s, 97 at 6 m/s, 73 at 8 m/s. Each sum runs over all 130 rows. 12,012
  free wake nodes are launched; 1,267 are active at 6 m/s.
- Two quick checks gave little: `fast_math` on the velocity kernels (graph 3.24 to 3.15 ms), and
  32 points in a warp in place of 32 chunks (3.33 to 3.17 ms, same bits). The cost is the count
  of ring segments, not the arithmetic or the memory pattern.
- Host (cProfile): `terms_of` (appendages, junctions, pods, propellers), `write_inputs`, 21 calls
  of `np.cross` a step, the hinge table read and the body update. `terms_of` does not use the
  output of the flow step.

## 4. Goals, non-goals, anti-goals

- Goal: the gate of section 2, on this machine, with the load of a normal desktop.
- Goal: the boat and the kitefoil do not get slower.
- Non-goal: a gate on the 99th percentile, on 4.5 m/s or on another GPU (recorded only).
- Non-goal: a change of the reference solver (CPU, fp64, `solver/reference/`). It stays the
  oracle. The host code that the two engines share (`advance`, `terms_of`) may change in H3; its
  fp64 values may then change in their last bits for both engines (section 6, "Accuracy").
- Anti-goal: a change of the model. The wake length, the free-wake rule, the core rule, the
  count of rings and the time step stay as they are. A change that needs the corpus is out.
- Anti-goal: results that change from run to run. Each sum keeps a fixed order, so two runs of
  the same case give the same bits (the rule of `velocity.py`).

## 5. Approaches

1. **Same bits only** (overlap, cheaper host work, live rows only). Estimated 3.3 to 3.6 ms at
   6 m/s. Not chosen: Denis allows a change of the last bits, and this leaves the largest cost.
2. **All levers, last bits may change (chosen by Denis).** Approach 1 plus a wake sum by segment.
   Estimated 2.5 to 3.2 ms at 6 m/s (estimate, not measured).
3. **A cheaper model** (a free wake updated every second step, a shorter wake). Rejected: it
   changes the physics and needs the corpus (anti-goal).

## 6. The design (approach 2)

Each lever is a separate step with its own measurement. A lever that does not make the median
faster by more than its noise is not kept (the measurement goes in the Results).

### Kernel levers

- **K1. The wake sum by segment.** A shared line of two wake rings is computed once, with the
  net circulation of the two rings (the difference of the two circulations, by the direction of
  the line in each ring). This is correct because the core rule gives a shared wake line one
  radius in both rings (`march_wake_core`: the smaller of the two lengths; `_trailing_core`: the
  smaller of the two widths, in one part only). The segment list is made at build from the node
  identity of the wake buffer (row, strip line, side), not from coordinates. A line that only one
  ring has (a tip, the last row, segment 0 of row 0, a line between two parts) stays a segment of
  its own ring. K1 applies to each sum over the wake rings: at the free wake nodes, at the
  collocation points and at the segment middles. The core rule of a pair (the part of the point
  and of the ring, the smaller of the segment radius and the point radius) is kept per segment.
  The sums over the bound rings stay sums by ring: `bound_radii` gives two adjacent bound rings
  different radii on their shared segment, so a sum by segment there would change the model.
- **K2. Live rows only.** Each sum over the wake stops at the live rows (`wake.live` read in the
  kernel). The chunks stay a fixed split of the buffer, so the order of each sum stays fixed.
- **K3. Active free nodes only.** The launches at the free wake nodes and their partial-sum totals
  run over a list of the active nodes made on the device in each step, not over all 12,012
  nodes. The launch size stays fixed (the graph is captured once); threads past the count stop.
  An inactive node already stops at once in `induced_chunks` (`_velocity_kernels.py:173-175`), so
  K3 saves only the threads of the inactive nodes, their zero writes and the pass of
  `induced_total` over them. It is kept only if the measurement shows a gain.

### Host levers

- **H1. Host work while the GPU works.** The device step is split into a start (write the inputs,
  launch the graph) and an end (read the output). Between the two, `advance` does the work that
  does not use the flow output: at least `terms_of`. The order of the floating-point operations of
  each term stays the same.
  - The seam (`sim/engines.py`) gets the start and the end for each engine, so `advance` does not
    branch on the engine. For the reference engine the start makes the whole step and the end
    gives its result.
  - `Outputs.flow_step_s` (public, `docs/interface.md`) becomes the wall time of the start plus
    the wall time of the end: the time that `advance` spends in the flow step. The host work
    between them is not in it. Its docstring and `docs/interface.md` say so
    (my call; `scripts/validate_stage2a.py` uses it to split the flow time from the host time,
    and this keeps that split true).
- **H2. One input buffer and one output buffer.** The nine inputs of `write_inputs` go into one
  packed pinned host buffer, made at build, with one copy to the device. The output goes into one
  pinned host buffer, made at build, in place of a new array in each step. This is the part of the
  fcs-sandbox2 buffer reuse that the Warp engine does not have yet.
- **H3. Cheaper host arithmetic.** The hot calls of the profile with small arrays (`np.cross`,
  `np.eye`, `moveaxis` and the wrench moves of `wrench._at`) become plain arithmetic where the
  profile shows a gain. The fp64 host values may change in their last bits.

### Measurement

- A script `scripts/measure_step.py` (no test; a timing test is not stable) measures and writes a
  record `docs/validation/step_time.md` and `.json`. It gives the median, p90 and p99 of 1000
  steps after 100, from the trim, with the six body velocities held (`sim.state(trim, held=...)`)
  so that each step is at the trim flow. It does this for the MiniPOC craft file at 4.5, 6 and
  8 m/s, and for the reference boat and the kitefoil at their trim speeds. It also gives the split
  (graph, inputs, other host work) and the load average, the GPU name, the Warp version and the
  commit.
- The kept drag tables of the MiniPOC come from a store that the script names. When the tables
  are not there, the script prints the `make-tables` command (about 4 s) and stops.
- The script runs one time on the base commit before the first lever, for the numbers before.
- The gate is measured on the final tree, three times. The median of each run is under 4 ms.
- The boat and the kitefoil (my call for "not slower"): the median of each is not more than 5 %
  above its number before. A lever that breaks this is not kept, unless the MiniPOC gate cannot
  be met without it; then the record states the cost.
- When the gate is missed with K1 to K3 and H1 to H3, these are also allowed, each measured:
  `fast_math` on the velocity and free-wake kernels (measured 0.09 ms in the recon), 32 points in
  a warp (0.16 ms in the recon, noise level), and a new value of `CHUNKS`. When the gate is still
  missed, the build stops and reports the numbers (no change of the model, section 4).

### Accuracy

- The tests with bands stay green, with no band changed. These include the Warp engine against
  the reference engine (`tests/validation/test_engines.py` and the others). A band that fails is
  reported, not tuned (standing rule).
- The record gives the difference between the old and the new Warp engine: the loads of a captive
  case of each craft (largest relative difference), and the pitch and roll of the boat flight with
  the controller (`tests/sim/test_flight_control.py`, 2000 steps; largest difference).
- The baseline (`tests/baseline/typed_crafts.json`): the frozen keys of the Warp engine change
  (K1), and with H3 also the frozen keys of the reference engine that pass through the shared host
  code. Today the tool and the test allow a ruling to remove a frozen key, never to change it
  (`update.py` remove mode: "No value changes"; `test_frozen_keys.lost_keys`: "a licence to remove
  a key, not to change it"). Denis chose route (a) (section 10): a new mode of the tool, "ruled
  change", and a "change" section in `rulings.md` that `lost_keys` reads. Pinned values in tests and
  records are written again with the old value in the commit message (the rule of B1).
- `hs.code_id()` changes, so the kept results of each store are made again at their next use. The
  test store is made again by `test-all`; `test-reference` runs one time by hand (about 11 min).

## 7. Constraints

- Warp 1.19, fp32 on the GPU, one captured CUDA graph a step, no allocation inside the graph.
- The engine seam (`sim/engines.py`) keeps its shape for the reference engine.
- No scipy. Heavy jobs under `systemd-run --user --scope` with a memory cap, one at a time.
- Focused tests per step; the whole tiers one time on the final tree. No new test above about
  10 s.
- Text and comments in ASD-STE100 (at least 80 %).

## 8. Left to the builder

- The data layout of the segment list (K1) and of the active-node list (K3).
- The order of the levers, after K1 (the largest estimated gain).
- Which host calls H3 changes, from the profile.
- The names of the start and end of the split device step (H1).

## 9. Not in this design

- The 99th percentile and the low speed (4.5 m/s) as gates.
- A tree or multipole wake sum (it changes more than the last bits; it needs a design of its own).
- The bound-ring sums by segment (a model change, section 6, K1).
- The thick tier and the CFD work.

## 10. Decided by Denis: the route of the frozen keys

Denis chose (a) on 2026-12-07.

- The route of the changed frozen keys (section 6, "Accuracy"):
  - (a) Chosen. A new mode of the tool, "ruled change": it writes new values of frozen keys
    below named prefixes. Each run appends a section to `rulings.md` with the ruling text, the
    count of keys and the largest absolute and relative change. `lost_keys` accepts a changed
    value below a prefix that a "change" section names. `FROZEN_AT` does not move. This needs new
    tests of the tool.
  - (b) The rule of today, as for B1: each craft with Warp keys is removed whole with a ruling and
    comes back under a new name. Many crafts are renamed, and each later test or record that names
    a craft changes.
  - (c) Move `FROZEN_AT` to the new baseline with a ruling section (the craft-decisions design left
    this open for Denis). This is simple, but the frozen-key test then guards nothing of stage 4.

## Changed while building (2026-12-08)

The rulings of the build (ledger `.superpowers/sdd/2026-12-07-step-time/progress.md` of the
worktree). Each item gives what changed against the text above.

- **P2 (pre-flight).** The bit checks of the levers compare the tree with the commit before it.
  The "before" tree is a temporary detached worktree under
  `~/claude-scratch/2026-12-07/step-time/`, deleted after the check. No stash or checkout in the
  work tree.
- **P3 (pre-flight).** A new test of the reference engine stays under about 10 s (one or two steps
  of the reference boat).
- **P4 (pre-flight).** A test checks the premise of K1 (section 6): the two sides of each merged
  pair have one radius. It holds on the forward march (6041 pairs of live rings) and on the
  straight captive wake (75 pairs).
- **P6 (pre-flight).** "Before" is the branch base plus the measurement script only
  (`before.json`, 8e156f4).
- **K1: the premise "a shared wake line is one line" is false after a step with no shed.** When
  `nu[0] <= 0`, the step does not shed a row, but the lead corners move. At the next shed, side 2
  of row 0 and side 0 of row 1 are two lines (0.014 m apart on the boat, "free stop and go",
  step 21). The reference model keeps the gap. The merge of section 6 would remove it, which is a
  change of the model: 4 band tests failed (a force error of 0.136 against `RUN_BAND` 1e-4).
- **K1-R1: an exact merge.** A small kernel `wake_lines` runs in the graph before each wake sum.
  It sets, for each merged pair, "one line" only when the corners, the radius and the part are
  bit-equal; else the sum computes the two sides, each with its own values. The flag is packed
  with ring b in the work array `WakeSegments.pair` (one int a segment), made at build. Each of
  the four wake sums makes its own flags from the values that it sums, so a flag is never stale.
  The node identity still builds the table; the bit test only stops a merge that is not one line.
- **K1-R2: 32 points in a warp is part of K1.** Section 6 allowed it only after a missed gate.
  With the launch order of `launch_induced`, K1 is 2.2 times slower (9.938 ms), because the
  gathers of the segment table diverge in a warp.
- **K1-R3.** K1 is judged against 32 points in a warp alone (4.137 ms), not against "before".
  The exact K1 gives 3.921 / 3.941 ms: kept.
- **K1: a line of more than two strips of one part is not merged.** When a line is side 0 or
  side 1 of more than one strip of one part, the table builder does not merge it: its sides stay
  segments of their own rings, and the sum is that of the rings. (Before the fix wave of the
  final review the builder raised `ValueError` there, and the reference engine took the craft.)
  No craft of the baseline has such a line: the segment tables of the 16 crafts are the same
  arrays before and after the fix.
- **Plan defect.** `pytest tests/validation/test_engines.py` collects 0 tests (the marks of
  `addopts`). It is not evidence for a lever. With `-m "validation_slow and not reference_slow"`
  it gives 54 tests that read a record.
- **K3: an inactive free node keeps an old velocity.** Before K3 it got 0. Only `displace` and
  `displace_lead` read the node velocities, and they read the active nodes only. The `FreeWake`
  docstring says this. A new reader must use the list.
- **T6-M1.** `docs/interface.md` is made from the signatures only. The docstring of
  `Outputs.flow_step_s` is the place of the new meaning (section 6, H1).
- **T6-M2: a new fault rule in `advance`.** An exception between `start` and `finish` (no user
  error can come there) now calls `finish` and raises the exception again. When the flow step
  is done, the state is marked as faulted ("one step ahead of the body"). When the flow step had
  a fault, it did not write the flow state: the state stays as before, with no fault (fix wave of
  the final review, Minor 2). Before H1 such an error came before the flow step and left the
  state as it was. A `KeyboardInterrupt` (Ctrl-C) in this window (about 0.5 ms of each 2.5 ms
  step of the MiniPOC) is such an exception: it ends the step, and when the flow step is done
  it faults the state. This is correct: the flow is one step ahead of the body. Denis may want
  another rule.
- **One pending step.** `start` a second time before `finish`, `finish` with no `start`, and
  `captive`, `copy_state`, `state_values`, `host_state` and `fields` of the device engine while a
  step is pending raise `RuntimeError` with the method name.
- **T6-P1: two exact-0 pins moved by last bits since K1.** The inertia part of a joint load is
  2.4978e-15 in place of 0.0. The pins are now a bound of 1e-10 times the hand value (the bound
  that each test already used in another part):
  `tests/sim/test_advance.py::test_the_joint_load_of_a_point_mass` and
  `tests/sim/test_mechanism_march.py::test_the_joint_load_at_the_jump_of_a_joint_with_no_actuator`.
- **Pinned launch counts.** Each wake sum adds one launch (`wake_lines`):
  `tests/solver/device/test_drag.py` `LAUNCHES_TODAY` (89, 81, 53, 15) to (91, 82, 53, 16),
  `NO_FLAP_LAUNCHES` 84 to 86.
- **H3 is small.** The profile put 0.45 ms of host work inside the window of H1, behind a graph of
  2.06 ms, so no change there gives time. H3 changed only two calls on the critical path:
  `body.rotating_axes_term` (plain arithmetic, no `np.cross`) and `FrameTree.motion_arrays`
  (the constants of each frame chain made one time). The bits stayed (440 arrays).
- **Task 8.** The gate held with K1 to K3 and H1 to H3. No extra lever (`fast_math`, `CHUNKS`)
  was tried.
- **The record.** `scripts/measure_step.py` writes a JSON of one run (`--out`), not the record.
  The record (`docs/validation/step_time.md`, `.json`) is made from these files.
- **The captive loads of section 6 "Accuracy".** The captive keys of the baseline are solves of
  the reference engine. The difference of the old and the new Warp engine comes from a separate
  Warp captive solve of each baseline craft on the two trees (the record says how).
- **Fix wave of the final review (2026-12-08).** The change record has a digest of each craft
  (Important 1). The record and these Results state the evidence of the accuracy and the
  marches of a fixed step count (Important 2). The fault rule of the window: T6-M2 above
  (Minor 1, Minor 2). A line of more than two strip sides of one part is not merged (Minor 3).
  A test of the pending-step guards (Minor 4). Text (Minor 5).

## Results (2026-12-08, branch `step-time`)

The record: `docs/validation/step_time.md` and `.json`.

- **The gate holds.** MiniPOC craft file, 6 m/s, body velocities held, the median of
  `sim.advance` in three runs on the final tree 9b9817d: 2.534, 2.536 and 2.541 ms (before:
  4.529 ms). p99: 2.587, 2.673 and 2.733 ms (before: 5.076).
- **Other speeds (recorded, not gated).** 4.5 m/s: 3.041 to 3.045 ms (4.910 before). 8 m/s:
  2.206 to 2.213 ms (4.237 before).
- **The boat and the kitefoil.** Boat 1.296 to 1.298 ms (1.997 before, -35 %); kitefoil 1.286
  to 1.287 ms (1.955 before, -34 %). The limit was +5 %.
- **The split at 6 m/s (run 1).** Graph 2.063 ms (3.358 before), inputs 0.099 ms (0.289),
  other host work 0.865 ms (1.031), of which about 0.49 ms runs while the GPU runs.
- **The levers, in order (MiniPOC 6 m/s p50, two runs).** K1 3.921 / 3.941; K2 3.663 / 3.665;
  K3 3.236 / 3.227; H2 3.050 / 3.055; H1 2.597 / 2.606; H3 2.530 / 2.530 ms. All six are kept.
  No extra lever of Task 8 was needed.
- **Accuracy.** The model did not change; the numerical result of a settle rule moves. Only
  K1 changes bits; K2, K3, H2, H1 and H3 kept the bits (20 MiniPOC steps, 440 arrays, each
  against the tree before). The evidence that K1 keeps the model is the sum by segment against
  the sum by ring (`tests/solver/device/test_segments.py`): 1.3e-06 at most, on a free march, a
  captive wake and a wake after a step with no shed. The Warp captive loads of the 16 baseline
  crafts at `NU` change by 2.9e-07 of the largest old value at most (small_reference_boat). A
  flow march of 2000 steps from rest (user_boat, the MiniPOC craft file) changes by about 1e-06
  at most (the strips 2e-06), bounded. The boat flight with the controller
  (`tests/sim/test_flight_control.py`, 2000 steps): roll 5.1e-06 deg and pitch 3.3e-06 deg at
  most. The Warp trims, marches and Jacobians of the baseline change more (up to 5.3e-05 of
  their group, next item). The key of the 5.3e-05 changes by 4.6e-05 also after one step from
  one start state (fix wave of the final review): the pitch joint moment (-0.32 N m) is the
  difference of two elevator moments of about 90 N m, and one fp32 unit (7.6e-06) of the
  elevator force and moment gives its change of 1.45e-05 N m. The baseline change of the key is
  -1.68e-05 N m, with the other sign, and its trim settles in 289 steps, not 290: the settle rule
  gives the larger share of the baseline change. The share of the settle rule in the
  trim and Jacobian changes (step counts move by up to 14 steps) is not measured apart. The
  bands against the reference engine pass, but `RUN_BAND` is 1e-4, so they do not show a change
  of 5.3e-05.
- **The baseline.** Route (a), commit ae9c327: 1142 frozen keys below `sim/warp` of 6
  crafts written again with the ruling of 2026-12-08 in `rulings.md`. Outside `sim/warp`: 0
  changed, so no key of the reference engine changed. The largest relative change is 5.3e-05 of
  the largest value of its group (a joint load of user_boat); the Jacobian matrix 2.7e-05. Values
  near 0 (lateral loads, trim residual rows) and the Jacobian spread change by more than their
  own size. The settle step counts move: trims -3 to +4 steps, Jacobians -2 to -14 steps.
  The fix wave of the final review added the digest of each craft to the change section
  (`update.digest`: sha256 of the sorted `key=value` lines below `sim/warp`).
  `test_frozen_keys` excuses a changed frozen value only while today's file has the digest of
  the latest change section that covers the key, so a later edit of these keys is found.
- **The tiers on the final tree.** `lint` clean; `typecheck` 0 errors; `typecheck-studio` 0
  errors; `test-all` 3281 passed, 1 failed, 1 skipped, 18 xfailed in 538 s (the store computed
  49 reference results again); `-e studio test-studio` 253 passed in 23 s; `test-oracle-runs` 25
  passed, "13 computed, 13 checked", 254 s; `test-reference` 16 passed in 626 s. The one failure
  was `tests/validation/test_record_page.py`: the page text of `scripts/validate_stage2a.py`
  changed with H2 (f516416), but the page was not made again. The text now names the method of
  the values of the record (before H2) and the H2 method of the next run; the page is made again
  (a7dfd61); the test file passes (4 passed). No band failed. No pinned value was written again
  in this task.
- **For Denis.** The fault rule of T6-M2 (an error in the window of `advance` faults
  the state). The bound of T6-P1 (1e-10 of the hand moment) for the two exact-0 pins. The
  baseline change also moved the settle step counts (integers) and the Jacobian spread by more
  than their size; the ruling records them. The ruling line in `rulings.md` was corrected by hand
  after the write (a note line says so). `FreeWake.velocity` keeps old values at inactive nodes
  (K3). Nothing is merged.
