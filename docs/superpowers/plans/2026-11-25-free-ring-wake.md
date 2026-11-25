# Free Ring Wake Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** The wake nodes of a march move with the local induced velocity, so the wake sheet of a front foil is at the correct height when it reaches an aft foil, on the fp64 reference and on the Warp engine.

**Architecture:** A seventh phase `wake_free` after `loads` in `reference.step.step`: the velocity at each free wake node (bound rings, wake rings, patch triangles of the step, with cores), then `node += dt * v`, written to the state with the other results of the step. The Warp twin adds the same phase to the captured step graph, with a node array of fixed size and a mask of the free nodes. A new setting `free_wake_m` (None: the wake of today, bit for bit) goes from `hs.Lattice` to `FlowSettings`.

**Tech Stack:** Python 3.14, NumPy (reference, fp64), Warp 1.19 (device, fp32), pytest, pixi.

**Spec:** `docs/superpowers/specs/2026-11-19-simulator-design.md`, section 19.31 "The free ring wake" (approved 2026-11-25). The rule numbers below (rule 1 to rule 8, test 1 to test 9) are those of that section. Prototype (read-only, not in the repository): `~/claude-scratch/2026-11-25/free-wake-proto/fw.py` and `~/claude-scratch/2026-11-25/free-wake-design/` (`diag2.py` rule "same", `wing.py`, `naca_compare.py`, `naca-data.md`).

## Global Constraints

- Body axes: +x forward, +y starboard, +z down. A wake goes to -x. "Aftmost" is the smallest x.
- No new physics. Each rule of this plan is a rule of section 19.31. If the code needs a rule that 19.31 does not give, stop and report it; do not make one.
- Bands are hard: `KERNEL_BAND` 2e-5, `RESIDUAL_BAND` 1e-5, `RUN_BAND` 1e-4 (`solver/device/compare.py`), and the bands of tests 1 to 6 below. A band that fails is not tuned: the test becomes a strict expected failure with the measured value in its reason, and the task report lists it for Denis.
- `free_wake_m=None` gives the results of today, bit for bit, on the two engines. No stored value of 19.30 may change with None.
- The reference has no loop over rings, segments or points (`reference/__init__.py`). A function of the reference is the twin of the device kernel of the same job.
- The device: no allocation in a step, no launch size or launch argument that reads a device value (one captured graph, design 19.27 decision 4). Look up each Warp call in the installed package or in an existing kernel of `solver/device/`; do not write Warp API from memory.
- Refused inputs raise `InvalidDefinition` through `hydrosandbox._checks.refused` with the owner, the field, the value and the site, as `check_wake_core` does.
- Comments, docstrings and documents: Simplified Technical English (short sentences, one word for one thing). A rule with no source says "no source".
- Commits: one line, a short subject and then the load-bearing facts and numbers. No co-author line. Stage by path (`git add <files>`), never `git add -A` or `-a`. Never stage `.trail/`. Do not run `trail note`.
- Scratch and logs: `~/claude-scratch/<date>/free-wake/` (not `/tmp`, not the repository). Delete what is not a result.
- One GPU (RTX 5060 Ti 16 GB), shared: read `memory.free` from `nvidia-smi` before a GPU run, leave 1 GB, hold no VRAM while idle. A pool of reference processes sets `OMP_NUM_THREADS=1` and `OPENBLAS_NUM_THREADS=1`.
- Test commands: `pixi run test` (default), `pixi run test-validation`, `pixi run test-oracle`, `pixi run typecheck`, `pixi run lint`. While the reference changes, each default run computes the stored results again (about 220 s); this is expected.

## Review Focus

1. A step that sheds no row (the first step, `nu[0] <= 0`): the start corners still move (rule 6), and the next shed row is closed on the row behind it. Tests: Task 3, tests 6 and 7.
2. A node within fp32 round-off of the free limit: it can be free on one engine and not on the other. Expected: the run band still holds; if it does not, the difference is reported with the node. Test: Task 6, the free runs.
3. Two node lines of two parts that start at one place (a junction): equal bits before the move give equal bits after it, on each engine. Tests: Task 3 test 5, Task 6 test 4.
4. `wake_core=0` with the free wake: no core at all, legal, finite on a lone wing. Test: Task 3 test 10.
5. A wake node that is not finite: the step is a fault, the state keeps the last valid wake, the text is the same on the two engines. Tests: Task 3 test 8, Task 5 test 6, Task 6 test 6.

## File Structure

| File | Job |
|---|---|
| `src/hydrosandbox/solver/reference/free_wake.py` (new) | The node list, the cores at a node, the node velocity, the free mask, the phase `wake_free`. |
| `src/hydrosandbox/solver/reference/step.py` | `FlowSettings.free_wake_m`, `check_free_wake`, the phase in `step`, the fault text. |
| `src/hydrosandbox/solver/device/_free_kernels.py` (new), `free.py` (new) | The kernels and the typed launches of the phase on the device. |
| `src/hydrosandbox/solver/device/_velocity_kernels.py`, `velocity.py` | `launch_induced(..., active=None)`. |
| `src/hydrosandbox/solver/device/_step_kernels.py`, `step.py` | Fault 3, the phase in the graph, the commit of the moved start corners. |
| `src/hydrosandbox/sim/config.py`, `sim/simulator.py`, `project/document.py` | `hs.Lattice(free_wake_m=0.0)` and its document. |
| `tests/solver/test_free_wake.py` (new) | The reference tests. |
| `tests/solver/device/test_free.py` (new), `cases.py`, `runs.py`, `test_step.py` | The device tests and the stored free runs. |
| `tests/validation/free_wake_wing.py`, `data/naca_651_648.json`, `test_free_wake_wing.py` (new) | Tests 1 to 3 (NACA 651 and 648). |
| `tests/validation/free_wake_craft.py`, `test_free_wake_craft.py` (new) | Tests 5 and 6, the 800 steps. |
| `scripts/validate_stage2a.py`, `docs/validation/`, `README.md`, the design section | Record item 15, the user text, the results. |

---

### Task 1: The setting `FlowSettings.free_wake_m`

**Files:**
- Modify: `src/hydrosandbox/solver/reference/step.py` (`FlowSettings`, new `check_free_wake`)
- Modify: `src/hydrosandbox/sim/simulator.py:380` (gives `free_wake_m=None`; Task 7 gives the value of the configuration)
- Modify: each call `FlowSettings(` in `tests/` and `scripts/` (`grep -rn "FlowSettings(" src tests scripts`): add `free_wake_m=None`
- Test: `tests/solver/test_step.py`

**Interfaces:**
- Produces: `check_free_wake(owner: str, value: object, site: str) -> float | None`; the field `FlowSettings.free_wake_m: float | None`, after `wake_core`, with no default.

- [ ] **Step 1: Write the failing tests** in `tests/solver/test_step.py`

```python
@pytest.mark.parametrize("value, kept", [(None, None), (0, 0.0), (0.4, 0.4), (math.inf, math.inf)])
def test_free_wake_m_is_none_a_length_or_infinity(value, kept):
    settings = dataclasses.replace(SETTINGS, free_wake_m=value)
    assert settings.free_wake_m == kept
    assert kept is None or isinstance(settings.free_wake_m, float)


@pytest.mark.parametrize("bad", [-0.1, -math.inf, math.nan, True, "1"])
def test_a_free_wake_m_that_is_not_a_length_is_refused(bad):
    with pytest.raises(hs.InvalidDefinition) as error:
        dataclasses.replace(SETTINGS, free_wake_m=bad)
    assert error.value.data["field"] == "free_wake_m"
```

- [ ] **Step 2: Run them.** `pixi run pytest -q tests/solver/test_step.py -k free_wake_m`. Expected: FAIL, `FlowSettings` has no `free_wake_m`.

- [ ] **Step 3: Implement.** `check_free_wake` beside `check_wake_core`: None gives None; a real number (not a `bool`, `_checks.is_real`) of 0 or more, finite or `math.inf`, gives a float; each other value is refused with the text `free_wake_m=<value> is not None, 0 or a length in m, or math.inf (design 19.31, rule 3)`. `FlowSettings.__post_init__` stores the checked value. The docstring of `FlowSettings` gets the line of rule 3 (what None, 0, a length and infinity give, and "the place of the limit has no source"). Add `free_wake_m=None` to each caller.

- [ ] **Step 4: Run.** `pixi run pytest -q tests/solver tests/sim` and `pixi run typecheck`. Expected: PASS, and the line "reference results" of the run reports no mismatch.

- [ ] **Step 5: Commit** (`step.py`, `simulator.py`, the test files and the script that changed).

---

### Task 2: The reference functions of a wake node

**Files:**
- Create: `src/hydrosandbox/solver/reference/free_wake.py`
- Test: `tests/solver/test_free_wake.py`

**Interfaces:**
- Consumes: `kernels.induced_velocity(points, corners, gamma, *, core_m, point_part, ring_part)`, `StepWake` (`corners`, `core_m`, `part`, `junction`, `patch_core_m`, `patch_part`), `Layout.strip_line` (S, 2), `Layout.te_ring`, `Layout.ring_part`.
- Produces (all in `free_wake.py`; K rows, S strips, L node lines, R rings, W = K * S wake rings):
  - `node_lines(strip_line) -> tuple[NDArray[np.int64], NDArray[np.int64]]`: `(line_strip, line_side)`, each (L,).
  - `wake_nodes(strip_line, rows, lead) -> NDArray[np.float64]`: (N, 3).
  - `moved_wake(strip_line, rows, lead, shift) -> tuple[NDArray[np.float64], NDArray[np.float64]]`: new `rows` (K, S, 4, 3) and `lead` (S, 2, 3).
  - `bound_node_core(corners, factor) -> NDArray[np.float64]`: (R, 4).
  - `node_wake_core(wake_core_m, bound_core_m, te_ring) -> NDArray[np.float64]`: (W, 4).
  - `node_velocity(points, layout, geometry, gamma, wake, wake_gamma, wake_core) -> NDArray[np.float64]`: (N, 3).
  - `free_nodes(points, te_nodes, free_wake_m) -> NDArray[np.bool_]`: (N,).

**The rules** (19.31, rules 3 to 5; the prototype is `fw.py` with the rule "same" of `diag2.py`):

- The node list (rule 5). `line_strip[l]`, `line_side[l]`: the first strip side of node line `l` in the order `s * 2 + g` of `strip_line.reshape(-1)`. A wake node `(j, l)`, j = 0 to K, exists when K >= 1: its place is `rows[j, line_strip[l], line_side[l]]` for j < K (side 0 is corner 0, side 1 is corner 1), and `rows[K - 1, line_strip[l], 3 - line_side[l]]` for j = K (side 0 is corner 3, side 1 is corner 2). A lead node `l` exists always: `lead[line_strip[l], line_side[l]]`. Index in the list: wake node `(j, l)` at `j * L + l`; lead node `l` at `C * L + l` with `C = K + 1` when K >= 1, else 0. So N = (C + 1) * L.
- `moved_wake` adds `shift` to the corners of each node: `rows[k, s, 0] += shift[(k, line[s, 0])]`, `rows[k, s, 1] += shift[(k, line[s, 1])]`, `rows[k, s, 2] += shift[(k + 1, line[s, 1])]`, `rows[k, s, 3] += shift[(k + 1, line[s, 0])]`, `lead[s, g] += shift[lead node line[s, g]]`, with `line = strip_line`. It makes new arrays.
- `bound_node_core` (rule 4, second item): segments 0 and 2 (spanwise) get `0.5 * factor * chord`, with `chord` the mean of `|c3 - c0|` and `|c2 - c1|`; segments 1 and 3 (chordwise) get `0.5 * factor * width`, with `width` the mean of `|c1 - c0|` and `|c2 - c3|`.
- `node_wake_core` (rule 4, third item): a copy of `wake_core_m` in which segment 0 of the first S rings (row 0) is `bound_core_m[te_ring, 2]`. With W = 0 it gives the empty array.
- `node_velocity`: the sum, in this order, of the velocity of the wake rings (`wake.corners`, `wake_gamma`), of the patch triangles (`wake.junction.patch_corners` with the circulation `gamma[te_ring[wake.junction.patch_strip]]`; none when `wake.junction` is None or has no triangle) and of the bound rings (`geometry.corners`, `gamma`). With `wake_core > 0`: the wake rings have `node_wake_core(wake.core_m, bound, te_ring)` with `ring_part=wake.part`; the patch has `wake.patch_core_m` with `wake.patch_part`; the bound rings have `bound = bound_node_core(geometry.corners, wake_core)` with `layout.ring_part`; each call gets `point_part=np.full(N, -1)` (no ring has the part -1, so each pair has its core: rule 4, "no rule of the other part"). With `wake_core == 0`: the three calls with no core argument. One evaluation for each distinct place: `np.unique(points, axis=0, return_inverse=True)`, then the values go back by the inverse index (rule 5: equal bits give equal bits).
- `free_nodes` (rule 3): `points[:, 0] >= te_nodes[..., 0].min() - free_wake_m`.

- [ ] **Step 1: Write the failing tests** in `tests/solver/test_free_wake.py` (a two-strip `helpers.plate` for the hand cases; `helpers.small_reference_boat()` marched 6 steps with `free_wake_m=None` for a state with a junction)

```python
def test_bound_node_core_is_half_the_factor_times_the_size_across_the_segment():
    ring = np.array([[[0.0, 0.0, 0.0], [0.0, 0.5, 0.0], [-0.2, 0.5, 0.0], [-0.2, 0.0, 0.0]]])
    np.testing.assert_allclose(bound_node_core(ring, 1.0), [[0.1, 0.25, 0.1, 0.25]])
    np.testing.assert_allclose(bound_node_core(ring, 0.5), [[0.05, 0.125, 0.05, 0.125]])


def test_the_leading_segment_of_the_newest_row_gets_the_radius_of_the_aft_bound_segment():
    wake_core_m = np.full((6, 4), 0.01)              # 2 rows of 3 strips
    bound = np.arange(40.0).reshape(10, 4)
    te_ring = np.array([3, 6, 9])
    out = node_wake_core(wake_core_m, bound, te_ring)
    np.testing.assert_array_equal(out[:3, 0], bound[te_ring, 2])
    np.testing.assert_array_equal(out[3:], wake_core_m[3:])
    np.testing.assert_array_equal(out[:3, 1:], wake_core_m[:3, 1:])
    assert not np.shares_memory(out, wake_core_m)


def test_the_node_list_has_each_node_one_time_and_moved_wake_moves_each_corner_of_a_node():
    # rows (2, 2, 4, 3) of a plate of 2 strips: L = 3, N = (3 + 1) * 3 = 12.
    points = wake_nodes(strip_line, rows, lead)
    assert points.shape == (12, 3)
    shift = np.zeros((12, 3)); shift[1 * 3 + 1] = (0.0, 0.0, 0.01)   # wake node (1, middle line)
    new_rows, new_lead = moved_wake(strip_line, rows, lead, shift)
    moved = np.argwhere(np.any(new_rows != rows, axis=-1))
    assert {tuple(i) for i in moved} == {(1, 0, 1), (1, 1, 0), (0, 0, 2), (0, 1, 3)}
    np.testing.assert_array_equal(new_lead, lead)
    back_rows, back_lead = moved_wake(strip_line, rows, lead, np.zeros((12, 3)))
    assert back_rows.tobytes() == rows.tobytes() and back_lead.tobytes() == lead.tobytes()


def test_with_no_row_the_node_list_is_the_start_corners():
    assert wake_nodes(strip_line, rows[:0], lead).shape == (3, 3)


def test_the_node_velocity_with_no_core_is_the_sum_of_the_three_ring_sets():
    # state of small_reference_boat, wake_core 0: equal to wake + patch + bound of
    # kernels.induced_velocity with no core, rtol 1e-12.


def test_the_cores_act_at_each_node_and_change_the_velocity_near_a_segment():
    # wake_core 1: at a point 1 mm from the middle of a bound segment, the speed is below that
    # of wake_core 0; at a point 1 m away the two agree to 1e-9 relative.


def test_two_equal_places_get_the_same_bits():
    points = np.concatenate((nodes, nodes[::-1]))
    v = node_velocity(points, lay, geometry, gamma, wake, wake_gamma, 1.0)
    assert v[: len(nodes)].tobytes() == v[len(nodes):][::-1].tobytes()


def test_a_node_is_free_up_to_the_aftmost_trailing_edge_node_minus_the_length():
    te = np.array([[[-0.1, -1.0, 0.0], [-0.1, 0.0, 0.0]], [[-0.9, 0.0, 0.0], [-0.9, 1.0, 0.0]]])
    x = np.array([[0.0, 0, 0], [-0.9, 0, 0], [-0.9001, 0, 0], [-1.3, 0, 0], [-5.0, 0, 0]])
    assert free_nodes(x, te, 0.0).tolist() == [True, True, False, False, False]
    assert free_nodes(x, te, 0.4).tolist() == [True, True, True, True, False]
    assert free_nodes(x, te, math.inf).tolist() == [True] * 5
```

- [ ] **Step 2: Run them.** `pixi run pytest -q tests/solver/test_free_wake.py`. Expected: FAIL, no module `free_wake`.

- [ ] **Step 3: Implement the seven functions** with the rules above. The module docstring gives the rules with their sources as 19.31 does (rule 4: `katz1991` §14.1, `walree1999` §5.2, `alvarez2024a` §II.B; the radius of the bound core and the place of the limit: no source).

- [ ] **Step 4: Run.** `pixi run pytest -q tests/solver/test_free_wake.py`, `pixi run typecheck`, `pixi run lint`. Expected: PASS.

- [ ] **Step 5: Commit.**

---

### Task 3: The phase `wake_free` in the reference step

**Files:**
- Modify: `src/hydrosandbox/solver/reference/free_wake.py` (add `wake_free`, `WAKE_FAULT`)
- Modify: `src/hydrosandbox/solver/reference/step.py` (`step`, the module docstring "seven phases", `FlowState`, `StepOutput`, `StepFault` texts)
- Modify: `src/hydrosandbox/solver/reference/__init__.py` (the phase table, the exports), `reference/march.py` (docstring of `MarchOutput.wake_corners`)
- Test: `tests/solver/test_free_wake.py`

**Interfaces:**
- Consumes: Task 1, Task 2.
- Produces:
  - `WAKE_FAULT = "fault, not a number in the wake"`.
  - `wake_free(layout, settings, geometry, gamma, wake, rows, row_gamma, lead) -> tuple[NDArray[np.float64], NDArray[np.float64]]`: the moved `rows` and `lead` (rule 1): `points = wake_nodes(...)`, `free = free_nodes(points, geometry.te_nodes, settings.free_wake_m)`, the velocity at the free points only, `shift = dt_s * v` (0 for a node that is not free), `moved_wake(...)`. `geometry` is the geometry of the step with the aft corners; `gamma` the circulation of the step.
  - `step`: after the check of the loads, when `settings.free_wake_m is not None`, `rows, lead = wake_free(...)` inside `np.errstate(over="ignore", invalid="ignore")`; rows or lead that are not finite give `StepFault(time_s, (*health, WAKE_FAULT))` and no write of the state. The state gets the moved `rows` and `lead` (read-only). `StepOutput.wake` stays the wake that the solve used. With None, `step` does not call `wake_free`.

- [ ] **Step 1: Write the failing tests** in `tests/solver/test_free_wake.py`. `BOAT = helpers.small_reference_boat()` and a lone `helpers.plate(6.0, 0.1, 4, 8)`; a helper `run(lay, free_wake_m, steps, nu=...)` that returns the list of `(output, rows after, lead after)` of each step. Mark a test that takes more than about 1 s `@pytest.mark.reference_slow` and keep a short twin (3 to 4 steps) in the default suite.

  1. `test_with_none_the_state_holds_the_wake_that_the_solve_used`: boat, None, 6 steps: at each step `state.wake_rows.reshape(-1, 4, 3)` has the bytes of `output.wake.corners`, and `state.lead` those of `output.wake.junction.lead`.
  2. `test_a_lone_wing_with_a_straight_trailing_edge_has_no_free_node_at_0`: plate, 8 steps: the part wrenches and the wake rows of `free_wake_m=0.0` have the bytes of those of None.
  3. `test_at_0_the_nodes_ahead_of_the_aftmost_trailing_edge_move_and_the_others_do_not`: boat, 0.0, 12 steps: with `limit = output.geometry.te_nodes[..., 0].min()`, each corner of `output.wake.corners` with x < limit has the same bytes in the state, and at least one corner with x >= limit has not.
  4. `test_with_infinity_each_node_moves_by_dt_times_its_velocity`: boat, `math.inf`, 6 steps: the state rows equal `moved_wake(strip_line, rows, lead, dt * node_velocity(wake_nodes(...), ...))` computed by the test from the output of the last step, byte for byte.
  5. `test_corners_with_equal_bits_before_the_move_have_equal_bits_after_it`: boat (it has a junction) and `helpers.tee(0.0, ...)`, `math.inf`, 8 steps: group the corners of `output.wake.corners` and of the lead by `np.unique(axis=0, return_inverse=True)`; in the state, each group has one distinct value.
  6. `test_the_start_corners_move_also_when_no_row_is_shed`: boat, `math.inf`: after the first step (no row) `state.lead` is not `output.wake.junction.lead` and equals `lead + dt * v(lead)`; the same at a step with `nu[0] = 0` after 4 forward steps.
  7. `test_a_new_row_is_closed_on_the_row_behind_it`: boat, `math.inf`, 6 forward steps: in the state, `rows[0][:, 3]` has the bytes of `rows[1][:, 0]` and `rows[0][:, 2]` those of `rows[1][:, 1]`.
  8. `test_a_wake_node_that_is_not_finite_is_a_fault_and_the_state_keeps_its_values`: `monkeypatch.setattr(free_wake, "node_velocity", lambda *a, **k: np.full((len(a[0]), 3), np.nan))`; the step gives a `StepFault` whose last text is `"fault, not a number in the wake"`; `steps_done`, `wake_rows`, `lead` and `gamma` of the state are the same objects as before the step.
  9. `test_a_march_in_two_parts_equals_one_march_with_the_free_wake`: boat, 0.0, `march` of 10 steps against 4 + 6 steps from the returned state: `part_wrench`, `gamma` and `wake_corners` byte for byte.
  10. `test_wake_core_0_with_the_free_wake_is_finite_on_a_lone_wing`: plate at 5 deg, `wake_core=0.0`, `math.inf`, 12 steps: each output is a `StepOutput` with finite loads and finite wake rows.

- [ ] **Step 2: Run them.** `pixi run pytest -q tests/solver/test_free_wake.py -m "reference_slow or not reference_slow"`. Expected: tests 1 and 2 PASS (nothing moves yet), the others FAIL.

- [ ] **Step 3: Implement `wake_free` and the phase in `step`.** Update the docstrings: the module docstring of `step.py` (seven phases; the sentence "The wake moves with the onset of the body motion only" now holds for `free_wake_m=None`), `FlowState.wake_rows` and `lead` ("after the free move of the last step done"), `StepOutput.wake` ("the wake that the solve of the step used"), the fault list of `step`, the phase table of `reference/__init__.py` (a row `wake_free`), `MarchOutput.wake_corners` in `march.py`.

- [ ] **Step 4: Run.** `pixi run pytest -q tests/solver tests/sim -m "reference_slow or not reference_slow"`, `pixi run typecheck`, `pixi run lint`. Expected: PASS.

- [ ] **Step 5: The proof of test 4, made one time.** The 24 stored values of 19.30 from before any edit of the reference are in `~/claude-scratch/2026-11-25/free-wake-plan/store-before/` (source of commit 9ad47c5). Run `pixi run test` (it computes the 24 values again). Then a script in the scratch directory (not in the repository): for each file name of `store-before`, read the value of the two files (the first line is `<key> <sha256>`, the rest is a pickle; `tests/oracle.py::_write`) and call `oracle.difference(old, new, name)`. Expected: 24 times None. Put the output in the task report. A difference is a defect of this task: find it and repair it.

- [ ] **Step 6: Commit.**

---

### Task 4: Tests 1 to 3 against NACA Reports 651 and 648 (validation tier, reference)

**Files:**
- Create: `tests/validation/data/naca_651_648.json`, `tests/validation/free_wake_wing.py`, `tests/validation/test_free_wake_wing.py`

**Interfaces:**
- Consumes: `hs.build(..., engine="reference")` is not used here: the wing is marched with `reference.march.march` and `FlowSettings(free_wake_m=math.inf)`, as `wing.py` of the prototype does with its own loop.
- Produces: `free_wake_wing.wing_run(chordwise: int = 4) -> WingRun` (kept for the session with `functools.cache`), with `cl`, `sheet` (the centre line: x in semispans behind the quarter-chord point, h in semispans below the trailing edge), `peak` (x, the largest downwash angle in deg in the plane of symmetry), `on_sheet` (the downwash angle on the centre line).

**The wing and the procedure** (19.31, "Tests and bands"; the code to port is `one()` of `~/claude-scratch/2026-11-25/free-wake-design/wing.py`, the comparison is `naca_compare.py`):

- `helpers.plate(6.0, 0.1, 4, 24, 6.0)`: a flat rectangular foil, aspect ratio 6, chord 0.1 m, 4 x 24 rings. 6 m/s, 10 deg, `dt = c / (4 U)`, `wake_length_m = 20 c`, 140 steps (35 chords), `te_fraction` 0.2, `wake_core` 1.0, density 1025, `free_wake_m=math.inf`.
- Wind axes at the last step: `s` along the relative flow (aft), `n` normal to it in the plane of symmetry, positive in the direction of the downwash. The downwash angle is `atan2(v . n, U + v . s)`, with `v` the velocity of the bound rings, the wake rings and a straight extension of the last wake row (`kernels.straight_wake(rows[-1][:, [3, 2]], s, 1.0e4)` with the circulation of the last row), with no core.
- The largest downwash at a station: the largest value on the line `quarter chord + x s + zeta n`, zeta from -1.5 to 1.5 chords in 121 points, measured from the level of the trailing edge.
- The values for another lift coefficient are in proportion: `value * C_L / cl of the run`.
- The data file holds the numbers of the reports as `naca_compare.py` has them (`f18`: x, the lifting line of the authors, measured; `f20`: the measured wake centre with its angle of attack; `r648`: Fig. 1), each list with its figure and the reading uncertainty of `naca-data.md` (~/claude-scratch/2026-11-25/free-wake-design/). x is in semispans behind the quarter-chord point; z of Fig. 20 is positive up from the quarter-chord point; `h = -0.25 sin(alpha) - z` in semispans (`measured_h` of `naca_compare.py`).

- [ ] **Step 1: Write the data file and the tests** (`pytestmark = pytest.mark.validation_slow`)

```python
def test_1_the_largest_downwash_is_within_half_a_degree_of_naca_651_fig_18():
    run, worst = wing_run(), 0.0
    for series in DATA["fig_18"]:                       # five lift coefficients
        for x, _authors, measured in series["points"]:
            if 0.6 <= x <= 1.6:                         # 29 points
                model = np.interp(x, run.peak[:, 0], run.peak[:, 1]) / run.cl * series["cl"]
                worst = max(worst, abs(model - measured))
    assert worst <= 0.5, worst                          # prototype: 0.47


def test_2_the_sheet_sinks_at_the_rate_of_naca_651_fig_20():
    run = wing_run()
    h = lambda x: np.interp(x, run.sheet[:, 0], run.sheet[:, 1]) / run.cl * 100.0
    model = h(1.62) - h(0.62)                           # percent of the semispan for C_L = 1
    measured = sinking(DATA["fig_20"], 1.09, 0.25)      # (h(1.62) - h(0.62)) of C_L 1.09 minus 0.25, over 0.84
    assert measured == pytest.approx(9.8, abs=0.05)
    assert abs(model / measured - 1.0) <= 0.10, model   # prototype: 9.3, -5 %


def test_3_the_sheet_follows_its_downwash_from_half_a_chord_behind_the_trailing_edge():
    # slope of the centre line (central differences of h over x, in chords) over tan(on_sheet)
    # at each node from 0.5 chord behind the trailing edge: all inside 0.95 to 1.05
    # (prototype: 1.03 to 2 chords, 1.01 behind).
```

  Records with no band (each prints one line with `print`, and Task 8 puts it in record item 15): the height of the model sheet minus the measured wake centre at x = 0.62, 1.02, 1.62 (prototype: 1.4 to 2.1 percent of the semispan too low); the slope ratio in the first half chord (1.10); the lift coefficient (0.7489); the change of the height at 3 chords with `wing_run(chordwise=8)` (half the time step; 2.3 %). The run with 8 chordwise rings takes 12 to 30 minutes: it is in its own test, `test_record_half_the_time_step`.

- [ ] **Step 2: Run.** `pixi run pytest -q --oracle live -m validation_slow tests/validation/test_free_wake_wing.py -s 2>&1 | tee ~/claude-scratch/<date>/free-wake/wing.log`. The run with 4 chordwise rings takes 3 to 15 minutes. Expected: PASS. The implementation differs from the prototype in three places (the limit of rule 3 by x, the bound core in the form "same", the start corners of the first step): the values can move in the last digit. Report the five values of test 1, the value of test 2 and the range of test 3. A value outside its band: Global Constraints.

- [ ] **Step 3: Commit.**

---

### Task 5: The device kernels and launches of the phase

**Files:**
- Create: `src/hydrosandbox/solver/device/_free_kernels.py`, `src/hydrosandbox/solver/device/free.py`
- Modify: `src/hydrosandbox/solver/device/_velocity_kernels.py` (`induced_chunks`), `velocity.py` (`launch_induced`)
- Modify: `src/hydrosandbox/solver/device/_step_kernels.py` (new kernel `find_wake_fault`)
- Test: `tests/solver/device/test_free.py`, `tests/solver/device/test_velocity.py`

**Interfaces:**
- Consumes: `launch_induced`, `partial_sums`, `NO_POINT_CORE` (`velocity.py`); `launch_patch_velocity(dl, form, patch, points, point_part, gamma, out, device)` (`junction.py`, it adds to `out`); `WakeBuffer` (`corners` (K * S, 4), `gamma`, `core`, `part`, `live`); `StepGeometry` (`corners`, `te_nodes`); `StepPatch` (`lead`); `StepInputs.scalars[0]` is `dt_s`; the functions of Task 2 as the oracle.
- Produces:
  - `launch_induced(..., own_ring=None, own_side=None, active: wp.array | None = None)`: `active` (P,) int32 or None. A point with `active[i] == 0` gets the velocity 0 and its threads do no sum. With None (the kernel then gets a NULL array, as `own_ring`), each point is active and the bits are those of today.
  - `free.FreeWake` (frozen dataclass, arrays made at build; N = (K + 2) * L with K the capacity): `strip_line` (S, 2) int32, `line_strip`, `line_side` (L,) int32, `points` (N,) vec3, `active` (N,) int32, `point_part` (N,) int32 all -1, `point_core` (N,) fp32 all `NO_POINT_CORE`, `velocity` (N,) vec3 (the wake and the patch), `bound_velocity` (N,) vec3, `partial` (N, `CHUNKS`) vec3, `bound_core` (R,) vec4, `wake_core` (K * S,) vec4, `limit` (1,) fp32, `lead` (S, 2) vec3, `lines: int`, `nodes: int`.
  - `free.free_wake(layout: Layout, dl: DeviceLayout, capacity: int, device: Any) -> FreeWake`.
  - `free.launch_free(dl: DeviceLayout, form: PatchForm, free: FreeWake, inputs: StepInputs, geometry: StepGeometry, patch: StepPatch, wake: WakeBuffer, gamma: wp.array, free_wake_m: float, wake_core: float, device: Any) -> None`: moves the corners of `wake` in place and writes `free.lead`.
  - `free.launch_wake_fault(free: FreeWake, wake: WakeBuffer, fault: wp.array, device: Any) -> None`: `fault[0]` becomes 3 when it is 0 and a corner of a live row or a value of `free.lead` is not finite.

**The node array on the device.** Node `(j, l)`, j = 0 to K (the capacity), at `j * L + l`; lead node `l` at `(K + 1) * L + l`. With `live = wake.live[0]`: a wake node exists when `live >= 1` and `j <= live`; its place is that of Task 2 with `live` for the row count. A lead node exists always. A node that does not exist has the point 0 and `active` 0.

**The launches of `launch_free`, in this order** (each kernel in `_free_kernels.py`, one docstring line "the twin of `free_wake.<function>`"):

1. `free_limit`, one thread: `limit[0] = min over geometry.te_nodes of x, minus free_wake_m` (`math.inf` gives -inf: each node is free).
2. `node_points`, one thread for each node: the place from `wake.corners` or `patch.lead`, and `active` (the node exists and its x is not below `limit[0]`).
3. `bound_radii`, one thread for each bound ring: `bound_node_core` with `wake_core` into `free.bound_core`. `wake_node_radii`, one thread for each wake ring: `node_wake_core` into `free.wake_core` (`wake.core`, and for a ring of row 0 with `live >= 1`, component 0 from `free.bound_core[te_ring[s]][2]`).
4. `launch_induced(free.points, free.point_part, free.point_core, wake.corners, wake.gamma, free.wake_core, wake.part, K * S, free.velocity, free.partial, device, active=free.active)`; then `launch_patch_velocity(dl, form, patch, free.points, free.point_part, gamma, free.velocity, device)`; then `launch_induced(free.points, free.point_part, free.point_core, geometry.corners, gamma, free.bound_core, dl.ring_part, dl.rings, free.bound_velocity, free.partial, device, active=free.active)`.
5. `displace`, one thread for each wake ring (k, s) with k < live: each corner whose node is active gets `corner + dt_s * (velocity[node] + bound_velocity[node])` (the node of each corner as in `moved_wake`). `displace_lead`, one thread for each strip: `free.lead[s, g] = patch.lead[s, g] + dt_s * (...)` for an active lead node, else `patch.lead[s, g]`. A kernel reads the velocity of an active node only.

With `wake_core == 0` the two radius arrays hold zeros (no core). The patch has its own radii (`patch.core`).

- [ ] **Step 1: Write the failing tests.** In `tests/solver/device/test_velocity.py`:

```python
@pytest.mark.gpu
def test_a_point_that_is_not_active_gets_no_velocity_and_the_others_keep_their_bits(gpu):
    # the wake rings of the boat state "manoeuvre" at 40 points; active = [1, 0, 1, 0, ...]:
    # out[active == 0] is exactly 0; out[active == 1] has the bytes of the launch with active=None.
```

  In `tests/solver/device/test_free.py` (all `@pytest.mark.gpu`; the reference state is `cases.reference_states(name)["manoeuvre"]` for `name` in `("boat", "minipoc", "t_ahead_4412")`: put its wake rows in a `WakeBuffer` with `cases.wake_of`, its geometry and patch on the device with `cases.run_geometry` and `cases.run_patch`, its circulation with `arrays.floats`; `band_error` of `compare.py`):

  1. `test_the_node_points_are_those_of_the_reference`: `free.points` of the existing nodes equals `np.float32(wake_nodes(strip_line, rows, lead))` exactly; `active` equals `free_nodes(...)` for `free_wake_m` 0.0, 0.4 and `math.inf` (but for a node whose x is within 1e-6 m of the limit).
  2. `test_the_radii_at_a_node_are_those_of_the_reference`: `free.bound_core` and `free.wake_core` (the live rings) against `bound_node_core` and `node_wake_core`: `band_error <= KERNEL_BAND`.
  3. `test_the_node_velocity_is_in_the_kernel_band`: `free.velocity + free.bound_velocity` at the active nodes against `node_velocity` of the reference at the same nodes, `free_wake_m=math.inf`: `band_error <= KERNEL_BAND` (design 19.31, test 8).
  4. `test_the_moved_corners_are_those_of_the_reference`: after `launch_free`, the live corners of `wake` and `free.lead` against `wake_free` of the reference: the largest difference over `dt_s` is within `KERNEL_BAND` times the largest node speed, plus the fp32 spacing of a coordinate over `dt_s` (`np.spacing(np.float32(abs(coordinates).max())) / dt_s`).
  5. `test_a_node_that_is_not_free_keeps_its_bits`: `free_wake_m=0.0`: each corner of a node with `active` 0 has the bytes that it had before the launch.
  6. `test_a_wake_corner_that_is_not_finite_sets_fault_3_and_keeps_an_earlier_fault`: one NaN in a live corner: `fault` 0 becomes 3, `fault` 1 stays 1; a NaN in a row that is not live gives no fault; a NaN in `free.lead` gives 3.

- [ ] **Step 2: Run them.** `pixi run pytest -q tests/solver/device/test_free.py tests/solver/device/test_velocity.py`. Expected: FAIL (no module `free`, no argument `active`).

- [ ] **Step 3: Implement** `active` in `induced_chunks` and `launch_induced` (the shape check of `active` as for `point_part`), `_free_kernels.py`, `free.py` (with the shape checks of the other launch functions) and `find_wake_fault`. `induced_chunks` reads `active` only when the array is not NULL, as it does for `own_ring`.

- [ ] **Step 4: Run.** The two test files, then `pixi run pytest -q tests/solver/device`, `pixi run typecheck`, `pixi run lint`. Expected: PASS, and no test of `tests/solver/device` changes its result (the launches with `active=None` give the bits of today).

- [ ] **Step 5: Commit.**

---

### Task 6: The phase in the device step graph, and the free marches on the two engines

**Files:**
- Modify: `src/hydrosandbox/solver/device/step.py` (`DeviceEngine.__init__`, `_launch`, `FAULTS`, the docstrings of the module, of `DeviceFields` and of `_StateArrays`)
- Modify: `tests/solver/device/cases.py` (`craft("kitefoil")`), `tests/solver/device/runs.py` (`Run.free_wake_m`, `settings_of`, new runs), `tests/oracle.py` (`KEY_PATHS` gets `vessels/kitefoil/project`)
- Test: `tests/solver/device/test_step.py`, `tests/validation/test_device_runs.py`

**Interfaces:**
- Consumes: Task 5; `reference.free_wake.WAKE_FAULT`.
- Produces: a `DeviceEngine` whose step has the phase when `settings.free_wake_m is not None`: after `find_fault`, `launch_free(...)` on the work buffer `self._wake` with `solver.x`, then `launch_wake_fault`, then `pack`, then `commit` with `free.lead` in place of `patch.lead`. With None the launches are those of today and no array of the phase is made. `FAULTS = ("gamma", "the loads", "the wake")`. `Run(..., free_wake_m: float | None = None)`; `cases.craft` knows `"kitefoil"` (`hs.Project.load(ROOT / "vessels" / "kitefoil" / "project")`, as the MiniPOC).

**New runs** in `RUNS` (the reference march of each is kept in the store; 40 steps or less):

| Name | Craft | Steps | Motion | `free_wake_m` |
|---|---|---|---|---|
| `boat free` | boat | 40 | surge 6.0, sway 0.5, heave 0.2 | 0.0 |
| `boat free all` | boat | 20 | surge 6.0, sway 0.5, heave 0.2 | `math.inf` |
| `boat free stop and go` | boat | 40 | the laws of `boat stop and go` | 0.0 |
| `minipoc free` | minipoc | 40 | the motion of `minipoc` | 0.0 |
| `kitefoil free` | kitefoil | 40 | surge `6 cos(2 deg)`, heave `6 sin(2 deg)` | 0.0 |

`_plain` of the store takes a text, a number or None as an argument: the runs are named, so `math.inf` is not an argument of a stored function.

- [ ] **Step 1: Write the failing tests** in `tests/solver/device/test_step.py` (all `@pytest.mark.gpu`; `FREE_RUNS` are the five names)

  1. `test_a_free_march_on_the_device_is_in_the_run_band_of_the_reference` (parametrized over `FREE_RUNS`): `runs.check_run_band(name)`.
  2. `test_a_free_march_on_the_device_has_the_steps_and_the_health_of_the_reference`: the existing check of `runs.py` for the steps, the residual band and the health, for each free run.
  3. `test_the_free_wake_moves_the_wake_on_the_device`: `boat free`: the wake corners of the device fields differ from those of the device march of the same motion with `free_wake_m=None` by more than 1 mm at one corner at least, and agree with the reference `wake_corners` of the free run within 1e-4 m (the row count can differ by one: the cut in fp32, carried item 12).
  4. `test_the_rings_stay_joined_on_the_device`: `boat free all` and `t_ahead_4412` with `math.inf` for 20 steps: in `engine.state_values(state)`, for each live row k: corner 1 of strip s has the bytes of corner 0 of strip s + 1 where the two sides have one node line (`layout.strip_line`); corners 3 and 2 of row k have the bytes of corners 0 and 1 of row k + 1; corners 0 and 1 of row 0 have the bytes of `lead`.
  5. `test_the_graph_gives_the_bits_of_the_launches_with_no_graph_with_the_free_wake`, `test_two_free_marches_give_the_same_bits`, `test_a_free_march_in_two_parts_equals_one_march`: the existing three tests of this file, with the settings of `boat free`.
  6. `test_the_text_of_a_wake_fault_is_that_of_the_reference`: `step_health(..., fault=3)[-1] == free_wake.WAKE_FAULT`.
  7. `test_with_none_no_array_of_the_free_wake_is_made`: an engine with the settings of `cases.craft("boat")` has no `FreeWake` record (the attribute is None).

  In `tests/validation/test_device_runs.py`: the free runs at their own step counts are in the default suite already; add nothing there but for `boat free` at 200 steps (`validation_slow`, run band).

- [ ] **Step 2: Run them.** Expected: FAIL (`Run` has no `free_wake_m`; then the band fails because the device wake does not move).

- [ ] **Step 3: Implement** the phase in `DeviceEngine` and the docstrings: the module docstring of `step.py` (a step 9 "the free wake", the fault order `gamma`, the loads, the wake), `DeviceFields.wake_corners` ("with a free wake: the rows after the move of the last valid step, as `MarchOutput.wake_corners`"), `_StateArrays` ("`wake.core` holds the radii of the wake that the solve of the step used").

- [ ] **Step 4: Run.** `pixi run test`. Expected: PASS. Report for each free run the force and the moment error of `runs.run_errors` over `RUN_BAND`, and the step time of the boat and of the MiniPOC with the free wake (`DeviceEngine.march`, p50 over the steps, with `free_wake_m` 0.0 and None). The MiniPOC and the kitefoil are the hard cases of test 8: a run outside the band is handled as the Global Constraints say, with the step at which it leaves the band.

- [ ] **Step 5: Commit.**

---

### Task 7: `hs.Lattice(free_wake_m=0.0)`, the document, and the tests of the default

**Files:**
- Modify: `src/hydrosandbox/sim/config.py` (`Lattice`), `src/hydrosandbox/sim/simulator.py:380`, `src/hydrosandbox/project/document.py`, `src/hydrosandbox/case/result.py` (docstring of `Fields.wake_corners`)
- Modify: `scripts/validate_stage2a.py` (each configuration of record items 1 to 14 gets `free_wake_m=None`)
- Modify: the tests that the default changes (rule below), `README.md`, `docs/interface.md` (made by `python scripts/interface_summary.py`)
- Test: `tests/sim/test_simulator.py`, `tests/sim/test_engine.py`

**Interfaces:**
- Consumes: Tasks 1 to 6.
- Produces: `hs.Lattice(te_fraction=0.2, wake_length_m=None, wake_core=1.0, free_wake_m=0.0)`, checked by `check_free_wake` with the owner `Lattice`; the simulator gives `model.free_wake_m` to `FlowSettings`.

**Decisions of this plan (the writer's calls, in the task report for Denis):**
- In a document, `free_wake_m` is a number, `null` (None) or the text `"inf"` (JSON has no infinity). A document with no `free_wake_m` (written before this change) reads as the default 0.0, with no message, as `wake_core` did.
- The identity of a configuration leaves out a field at its default (`document._canonical`). So the identity of a default configuration does not change, and its march results on a craft with two foils do. The README says this.
- Record items 1 to 14 of `scripts/validate_stage2a.py` are the record of the wake of 19.25: their configurations take `free_wake_m=None`, so the record file, the page and the README numbers of these items do not change. Task 8 adds the free wake as item 15.

**The rule for a test that the default changes** (19.31, "Which engine runs which test"): run the default suite and the validation tier; for each test that fails or that becomes slow because it marches the reference on a craft with more than one lifting part:
- a test of a stored case of 19.30, of an engine band of 19.27, of a health line, of the interface, or of a record item 1 to 14 tests another thing: its configuration gets `hs.Lattice(..., free_wake_m=None)` and its values stay;
- a band of 19.7 or 19.11 (`tests/validation/test_unsteady_bands.py`, `test_steady_bands.py`, `test_analytic.py`: Wagner, Theodorsen, Sears, the lone wings) keeps the default and must hold as it is (test 7). A failure there is reported, not changed.
The task report lists each test that got `free_wake_m=None`, with one reason each.

- [ ] **Step 1: Write the failing tests** in `tests/sim/test_simulator.py` and `tests/sim/test_engine.py`

```python
def test_lattice_free_wake_m_is_0_by_default_and_refuses_a_value_that_is_not_a_length():
    assert hs.Lattice().free_wake_m == 0.0
    assert hs.Lattice(free_wake_m=None).free_wake_m is None
    assert hs.Lattice(free_wake_m=math.inf).free_wake_m == math.inf
    with pytest.raises(hs.InvalidDefinition, match="free_wake_m"):
        hs.Lattice(free_wake_m=-1.0)


@pytest.mark.parametrize("value", [0.0, 0.4, math.inf, None])
def test_free_wake_m_goes_through_a_document(value):
    config = hs.Config(dt_s=0.005, model=hs.Lattice(free_wake_m=value))
    text = json.dumps(hs.to_document(config), allow_nan=False)
    assert hs.from_document(json.loads(text)) == config


def test_a_document_with_no_free_wake_m_reads_as_the_default():
    doc = hs.to_document(hs.Config(dt_s=0.005))
    del doc["model"]["free_wake_m"]
    assert hs.from_document(doc).model.free_wake_m == 0.0


def test_two_configurations_that_differ_in_free_wake_m_only_have_different_identities():
    # None against the default, on the reference boat (as the test of wake_core).


def test_prescribed_gives_free_wake_m_to_the_march(monkeypatch):
    # as test_prescribed_gives_the_wake_core_of_the_configuration_to_the_march: the settings
    # that `march` gets have the free_wake_m of the configuration (0.4).


def test_a_captive_case_does_not_change_with_free_wake_m():
    # reference boat, reference engine: the part wrenches of a captive case with
    # free_wake_m=None and with the default have the same bytes (rule 7).
```

  In `tests/sim/test_engine.py` (`@pytest.mark.gpu`): `test_a_default_build_marches_the_free_wake_on_the_two_engines`: the reference boat, default configuration, `hs.Prescribed({FL.surge: 6.0}, duration_s=19 * 0.005)`: the two engines agree in the run band, and the elevator Fz of the last step is not that of `free_wake_m=None` (more than 1e-3 N apart). The reference value comes from a stored function.

- [ ] **Step 2: Run them.** Expected: FAIL (`Lattice` has no `free_wake_m`).

- [ ] **Step 3: Implement.** The docstring of `Lattice.free_wake_m`: what the free wake is (the wake nodes move with the induced velocity, `katz1991` §13.12), the four values, the default and why (the full effect on an aft foil with the free nodes up to its trailing edge; 19.31, rule 3; the place of the limit has no source), and "a captive case keeps a straight wake". `document.py`: the encode and the decode of `"inf"` for this field.

- [ ] **Step 4: Apply the rule for the tests of the default.** `pixi run test`, then `pixi run test-validation` (about 15 minutes more with Task 4). Give `free_wake_m=None` where the rule says. `python scripts/interface_summary.py`.

- [ ] **Step 5: Write the README text.** A section "The free wake" after the wake core section: what moves, the setting and its four values, the default, the numbers of 19.31 that the tests of this plan reproduce (leave the place for the record numbers of Task 8), the limits (the load of an aft foil in a tip roll-up is not settled; the time scheme is of first order; a captive case keeps a straight wake; the gust does not move the wake), the sentence on the identity, and "the numbers of the sections above are those of record items 1 to 14, made with `free_wake_m=None`". Correct the README sentences that say that the wake does not move.

- [ ] **Step 6: The proof of test 4, a second time.** `pixi run test` twice (the second run reads the store), then the script of Task 3, step 5, against `store-before`. Expected: None for each of the 24 values that still exist under their file name. A stored function whose arguments or name changed in Tasks 6 and 7 is listed, with its reason.

- [ ] **Step 7: Run all.** `pixi run test`, `pixi run test-validation`, `pixi run test-oracle`, `pixi run typecheck`, `pixi run lint`. Expected: PASS (the strict expected failures of before, plus those of this plan, each on the list for Denis).

- [ ] **Step 8: Commit.**

---

### Task 8: The craft tests on the GPU engine, the records, the results in the design

**Files:**
- Create: `tests/validation/free_wake_craft.py`, `tests/validation/test_free_wake_craft.py`
- Modify: `scripts/validate_stage2a.py` (record item 15), `tests/validation/data/stage2a_reference.json` and `docs/validation/stage2a.md`, `stage2a.json` (made by `pixi run validate-2a`), `tests/validation/test_record_page.py` or `test_engines.py` (the tests of item 15, as those of item 14)
- Modify: `README.md` (the numbers), `docs/superpowers/specs/2026-11-19-simulator-design.md` (a block "Results of the run" at the end of 19.31)

**Interfaces:**
- Consumes: `hs.build(vessel, mesh, config)` (the GPU engine) with `hs.Lattice(free_wake_m=...)`; `hs.Prescribed`.
- Produces: `free_wake_craft.boat(elevator_dy_m: float = 0.0, strips: int = 1)`: `(vessel, mesh)` of the reference boat with the elevator and the rudder moved by `elevator_dy_m` along y, and `strips` times the default strip count of each lifting part (port `boat()`, `layout()` and `scale()` of `~/claude-scratch/2026-11-25/free-wake-proto/boat.py`; the values are those of `hs.reference_boat()`: a test checks that `boat()` gives the lattice of `hs.reference_boat()` node for node). `free_wake_craft.settled(sim, nu, steps) -> NDArray`: the mean part wrenches of the last 20 steps of a straight march.

- [ ] **Step 1: Write the tests** (`pytestmark = [pytest.mark.validation_slow, pytest.mark.gpu]`; the reference boat at 6 m/s, no incidence, `dt_s` 0.005)

```python
def test_5_the_elevator_load_does_not_change_with_a_longer_free_wake():
    fz = {m: settled(sim_of(free_wake_m=m), STRAIGHT, 300)[ELEVATOR, 2] for m in (0.0, 0.4, math.inf)}
    assert max(fz.values()) - min(fz.values()) <= 1e-3 * abs(fz[0.0]), fz      # prototype 0.03 %


def test_5_twice_the_strips_changes_the_elevator_load_by_less_than_half_a_percent():
    coarse, fine = (settled(sim_of(strips=n), STRAIGHT, 300)[ELEVATOR, 2] for n in (1, 2))
    assert abs(fine / coarse - 1.0) <= 5e-3, (coarse, fine)                    # prototype 0.1 %


def test_5_800_steps_have_no_drift_and_no_health_line():
    result = sim_of().prescribed(hs.Prescribed({FL.surge: 6.0}, duration_s=799 * 0.005))
    fz = elevator_fz(result)[-100:]
    trend = np.polyfit(np.arange(100), fz, 1)[0] * 100
    assert abs(trend) <= 0.01, trend                    # N in 100 steps; prototype 0.0000 N
    assert result.health == ()


def test_6_the_sway_effect_on_the_elevator_is_a_line_of_the_side_shift():
    # dy = -60 to +60 mm in steps of 10 mm (13 values); for each, 200 steps at sway 0.5 m/s and
    # at sway 0: effect(dy) = Fz(sway 0.5) - Fz(sway 0) of the elevator (settled). The largest
    # distance of the 13 values from their least-squares line is under 2 N (prototype 1.2 N).
```

  The 0.01 N of the 800 steps is a number of this plan (19.31 says "no drift"; the prototype gave 0.0000 N in fp64; 0.01 N is the run band on 72.8 N). It is numerical, with no source; the test says so in a comment.

- [ ] **Step 2: Run.** `nvidia-smi --query-gpu=memory.free --format=csv`, then `pixi run pytest -q --oracle live -m "validation_slow and gpu" tests/validation/test_free_wake_craft.py`. Expected: PASS. Report each measured value beside its prototype value. A band that fails: Global Constraints.

- [ ] **Step 3: Record item 15** in `scripts/validate_stage2a.py`, in the form of item 14 (read how item 14 makes its cases, its JSON and its page section, and how `tests/validation/test_engines.py` reads it). The item holds, with no pass value but for the tests of this plan: the table of 19.31 "What the prototype measured" made again on the GPU engine with the default (boat: the sheet height below the elevator, elevator Fz and front foil Fz with None and with the default, mesh x2; kitefoil: stabiliser Fz and the sheet height; MiniPOC: elevator Fz of each side and the sheet height, with the sentence "not settled, design 19.31"); the two heave cases (20 mm at 2 Hz, 10 mm at 6 Hz: amplitude, phase and step-to-step roughness of the elevator Fz, None against the default); the largest node speed of each craft; the step time of the boat and the MiniPOC with None, 0.0 and `math.inf` (p50, against the budget of 4 ms of 19.1; not a pass value); the values of tests 1 to 3 and their records from the log of Task 4; the values of tests 5 and 6. Run `pixi run validate-2a` and check that items 1 to 14 of the record file do not change (`git diff --stat` shows the new item only).

- [ ] **Step 4: Write the results.** `README.md`: the numbers of the section "The free wake". The design: a block "**Results of the run (date).**" at the end of 19.31, with the measured value of each test and band, each record, each strict expected failure with its value, each test that got `free_wake_m=None` (the list of Task 7), and what the run found that 19.31 did not say. No rule of 19.31 is edited.

- [ ] **Step 5: Run all.** `pixi run test`, `pixi run test-validation`, `pixi run test-oracle`, `pixi run typecheck`, `pixi run lint`. Expected: PASS.

- [ ] **Step 6: Commit.**

---

## After the last task

The whole-branch review, then `superpowers:finishing-a-development-branch`. The merge is the decision of Denis. The list for Denis: each strict expected failure of this plan, the three writer's calls of Task 7, the 0.01 N of Task 8, and the open items of 19.31 (the MiniPOC elevators, the captive solve, the first-order time scheme).
