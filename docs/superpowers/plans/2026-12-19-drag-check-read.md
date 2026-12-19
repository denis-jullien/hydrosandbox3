# One-pass read of the drag check: implementation plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** `read_strip_drag` reads the two tables of every strip in one pass, with a result that is
bit-equal to the present read. Then the loop is measured again.

**Architecture:** There is one function in `solver/drag_tables.py`. The per-table loop over
`np.unique(strip_table[:, column])` becomes one pass over `(2, S)`. The axes, the counts and the
cells of each table are gathered per strip by `strip_table`, and the rule of `read_branch` is
applied element by element in the same node order. `read_branch` and `read_drag` do not change.

**Tech Stack:** Python 3.14, numpy, pytest; ROS 2 loop gate for the measurement.

**Spec:** `docs/superpowers/specs/2026-12-19-drag-check-read-design.md` (approach A, APPROVED).
The record of the measurement is `docs/validation/live_desk.md` section 6.

## Global Constraints

- The result of `read_strip_drag` must be bit-equal (`np.array_equal(..., equal_nan=True)`) to the
  present per-table rule for every input: the same physics, and no digest of any tier moves.
- The signature and the return value do not change: `read_strip_drag(tables, cl, speed_ms,
  chord_m, flap) -> (cd, cl_low, cl_high, log_re)`, each `(S,)` float64.
- A refactor deletes the old surface: the per-table loop body goes, and there is no second read
  function.
- Commits: one line, facts and numbers, no body, no co-author.
- Text in ASD-STE100. A number with no origin says "no source".
- Heavy jobs run under `systemd-run --user --scope -q -p MemoryMax=16G -p MemorySwapMax=0`, one at
  a time. Large files go to `~/claude-scratch/2026-12-19/`.
- Focused tests per step. The whole tier runs one time only, at the end.

## Review Focus

- A table with one flap node (`n_flap == 1`) next to a table with 6: the flap index must be 0
  and the weight 0 for the first, per strip. The present code sets `x = 0` per call.
- A table with one Reynolds node (`n_re == 1`), if one exists: `node_cell` gives both indices 0 and
  weight 0. The test covers it with a synthetic table.
- A strip whose two tables differ in `n_re` or `n_flap` (padded cells repeat the last cell): it
  must not read past `n_flap - 1` or `n_re - 1` of its own table.
- NaN lift in some strips: the drag is NaN there, `cl_low` and `cl_high` are finite, and there is
  no `IndexError`.
- The sums are added in the same order as now (`drag += weight * node` over the four nodes
  `(f0,r0), (f0,r1), (f1,r0), (f1,r1)`, then the mix). Another order breaks bit equality on
  real tables, even when a small test passes.

---

### Task 1: One-pass `read_strip_drag`, tests, loop measurement, record

**Files:**
- Modify: `src/hydrosandbox/solver/drag_tables.py` (`read_strip_drag`, about line 515)
- Test: `tests/solver/test_drag_tables.py` (new tests at the end)
- Modify: `docs/validation/live_desk.md` (section 6.4, new)
- Modify: `docs/superpowers/specs/2026-12-18-live-desk-design.md` (14.5 item 1 note: the result)

**Interfaces:**
- Consumes: `read_branch`, `node_cell`, `CL_NODES`, `StripTables` (all in `drag_tables.py`, unchanged).
- Produces: `read_strip_drag` with the same signature and the same values.

- [ ] **Step 1: Write the oracle and the tests**

Put the oracle in the test file. `_per_table_read(tables, cl, speed_ms, chord_m, flap)` is the
present body of `read_strip_drag`, copied as it is (the loop over `np.unique` and `read_branch`).
It is the reference rule.

Tests:
- `test_the_one_pass_read_is_the_per_table_rule_on_synthetic_tables`. Build a `StripTables`
  directly with 4 tables:
  - `n_flap` (1, 6, 1, 3) and `n_re` (7, 4, 1, 6), padded to `Fmax=6, Rmax=7`;
  - random `cl_low < cl_high` and random `cd`, `CL_NODES` wide;
  - 300 strips, with `strip_table` pairs that hold equal and unequal tables, and `strip_mix` that
    holds 0.0, 1.0 and values in (0, 1).
  Then make 500 input sets with `np.random.default_rng(0)`:
  - `cl` in (-1.5, 2.5) with 1 % NaN;
  - `speed_ms` in (-2, 25), which includes 0 and negative values;
  - `chord_m` in (0.02, 0.3);
  - `flap` in (-0.5, 0.5).
  Assert that each of the four arrays satisfies
  `np.array_equal(new, oracle, equal_nan=True)`, and that `cl_low` and `cl_high` are finite where
  `cl` is NaN.
- `test_the_one_pass_read_is_the_per_table_rule_on_the_kept_tables`: mark it `plant_run`, with
  the same skip rule as `tests/plant/test_run.py` (MiniPOC with `HS_STORE`; SiFly with
  `HS_STORE_SIFLY`, `HS_STORE` set to it while the run file loads).
  - Take `run.simulator._strip_tables` and the layout of the run.
  - Make 500 input sets as above, with `chord_m` from `lay.strip_chord_m`.
  - Assert bit equality as above.
  - Parametrize over the two run files.

- [ ] **Step 2: Run the tests on the present code**

Run: `pixi run pytest tests/solver/test_drag_tables.py -k one_pass -v`
Expected: PASS. The oracle is the present body, so these tests pin the rule before the change.

- [ ] **Step 3: Write `read_strip_drag` in one pass**

The rule is the one of `~/claude-scratch/2026-12-19/drag-read/one_read.py`, a prototype that is
bit-equal on 3163 MiniPOC input sets:
- Gather per strip from `tables.strip_table.T` (shape `(2, S)`).
- The flap position is 0 where `n_flap == 1`.
- The node cell per element: first index `min(floor(p), n - 2)`, second `first + 1`, weight
  `p - first`. Where `n == 1`, both indices are 0 and the weight is 0.
- Apply the four nodes in the order of `read_branch`.
- NaN lift gives NaN drag.
- Then `mixed = (1 - strip_mix) * out[0] + strip_mix * out[1]`.

Update the docstring: one pass over the two tables of each strip, the same rule as `read_drag`.
Delete the per-table loop.

- [ ] **Step 4: Run the focused tests**

Run, with `HS_STORE=~/claude-scratch/2026-12-15/ros-node/store` and
`HS_STORE_SIFLY=~/claude-scratch/2026-12-16/sifly/store`, under the memory limit:
`pixi run pytest tests/solver/test_drag_tables.py tests/solver/test_section_drag.py -v`
Expected: all pass, and the two `plant_run` cases run, not skipped.

- [ ] **Step 5: Measure the time and commit the code**

Measure the time of the dive reads: `one_read_check.py` with the new function in place of
`one_read`, or the `offline.py` of the scratch folder with no hook. Expected: about 0.19 ms per
read, and the mean step at 12.475 to 18.285 s near 2.8 ms (no source: 3.495 ms minus the 0.7 ms
saved).

```bash
git add src/hydrosandbox/solver/drag_tables.py tests/solver/test_drag_tables.py
git commit -m "read_strip_drag in one pass over (2, S): bit-equal to the per-table rule (synthetic + MiniPOC/SiFly kept tables), dive read <X> ms vs 0.88"
```

- [ ] **Step 6: Run the loop again**

8 runs of the loop with the change (`~/claude-scratch/2026-12-19/drag-read/runs.sh`, only the
`control` arm, labels `onepass_1` to `onepass_8`, in the folder `runs-onepass/`), one at a time,
with no page. Compare them with the 8 control runs and the 8 cut runs of record section 6.2: late
steps in the dive per run and in sum, mean step in the dive, and largest step in the dive.

- [ ] **Step 7: Write the record and commit**

- Add `live_desk.md` section 6.4 "The one-pass read" with the read time, the core-alone step and
  the loop table (three rows: control, cut, one-pass).
- Add one line under 14.5 item 1 of the live desk design: done, with the numbers.

```bash
git add docs/validation/live_desk.md docs/superpowers/specs/2026-12-18-live-desk-design.md
git commit -m "live desk record 6.4: one-pass drag read, dive late steps <N> in 8 runs (control 26, cut 1)"
```

- [ ] **Step 8: The whole tier, one time**

Run `lint`, `typecheck`, `test-all` and `test-reference`, one at a time, under the memory limit.
Expected: the same counts as on f2b1802c (`test-all` 4557 passed plus the new tests) and 0
changed digests.
