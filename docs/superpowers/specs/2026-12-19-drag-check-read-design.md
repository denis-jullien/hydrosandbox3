# The host read of the drag check in one pass (short design)

Date: 2026-12-19. Status: APPROVED by Denis 2026-12-19 ("ok" to approach A).
Source: open point 1 of `2026-12-18-live-desk-design.md` section 14.5, and the measurement in
`docs/validation/live_desk.md` section 6.

## Intent

Make the late steps of the MiniPOC loop in the dive fewer. When the Reynolds number of a strip
leaves the axis of its drag table, `DragCheck._events` (`sim/validity.py`) reads the drag of all
strips on the host (`read_strip_drag`, `solver/drag_tables.py`). That read costs about 1 ms in
each of these steps. The measurement (record section 6) shows that this cost gives most of the
ordinary late steps in the dive. With the read removed for a test, there were 26 late steps
against 1 in 8 runs per arm.

## What the measurement found about the cost

- The cost is not the count of strips. In the dive, 1 to 60 of the 84 MiniPOC strips are outside
  (mean 47). A read of the outside strips only gives the same values bit for bit and takes the
  same time (0.85 ms against 0.86 ms).
- The cost is fixed overhead per call. `read_strip_drag` calls `read_branch` one time for each
  table in each of the two table columns of a strip (MiniPOC: 4 tables, so 8 calls). Each call
  is about 40 small numpy operations.
- A scratch prototype reads the two tables of every strip in one pass over `(2, S)`, with the
  values of each table gathered per strip. It is bit-equal to the present read on 3163 input
  sets: the 1163 reads of the dive and 2000 random sets across and outside the axes, with NaN
  lift. All are on the MiniPOC tables only. It takes 0.19 ms against 0.88 ms (median on the dive inputs). The prototype is
  `~/claude-scratch/2026-12-19/drag-read/one_read.py`.

## Approaches

- **A. One-pass read (recommended).** `read_strip_drag` reads all strips and both table columns
  in one pass. Its result stays the same bit for bit, so the health lines, their text and the
  reference engine (`solver/reference/drag.py` uses the same function at each step) do not
  change, and no digest moves. Expected gain: about 0.7 of the 1.05 ms. The other 0.3 ms are the
  rest of `_events`. Cost if wrong: the loop gain is less than the cut arm of the measurement
  (the cut arm removed all 1.05 ms).
- **B. Keep the events while the outside strips do not change.** The values and the limits in
  the text get old. Rejected: the health lines would not be exact.
- **C. The Warp graph gives the lift range and `log_re` of each strip.** Then the Warp engine
  does no host read, the same way as the stall test of the coupled lift (ruling R18). This
  removes the full 1 ms on Warp only, and it is a change to the device kernels and their keys.
  Not now: it is the next step if A does not give enough margin.

## The change (A)

| What | Where |
|---|---|
| `read_strip_drag` in one pass over `(2, S)`: per-strip axes and counts gathered from `StripTables` by `strip_table`, the rule of `read_branch` applied element by element, the mix by `strip_mix` as now | `solver/drag_tables.py` |
| `read_branch` and `read_drag` stay as they are (the hinge reader and the builders use them) | |
| A test: the new read against a per-table `read_branch` loop (the present rule) is bit-equal for the tables of MiniPOC, SiFly and the kitefoil, at inputs across and outside each axis, at a single-node flap axis, and at NaN lift | `tests/` beside the drag table tests |
| The loop again: 8 runs with the change, same gate, same window, against the 8 control runs of record section 6 | record section 6 |

## Constraints

As the live desk design: no change of physics (the read is the same rule, bit for bit); body FSD;
refactors delete the old surface; one-line commits; ASD-STE100; the whole tier one time at the
end.

## Left to the builder

The form of the gather (fancy indexing or `np.take`). The loop order of the four nodes stays as
in `read_branch`, so that the sums are added in the same order.
