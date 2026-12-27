# Near-surface tip ventilation and its display: Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A foil tip just under the surface can get air (by a measured law, or started by the user), and the desk shows it.

**Architecture:** The law is two pure functions in `sim/ventilation_limits.py`, used by the rule `FlightAir`. A start by the user is an input of one step (`hs.StartAir`), checked before anything is written. The plant puts the units in `StepRecord`; the node sends them in a new message and takes the start in a new service. The desk reads one store for the colour, the label and the button.

**Tech Stack:** Python, NumPy, pytest, pixi; ROS 2 (rclpy, zenoh); Svelte 5, three.js TSL, vitest.

**Spec:** `docs/superpowers/specs/2026-12-27-near-surface-tip-ventilation-design.md`

## Global Constraints

- Branch `tip-ventilation`, worktree `~/claude-scratch/2026-12-27/tip-ventilation/worktree`. Commit there; never merge, never push.
- Commit messages: one line with facts and numbers; no body, no co-author or session lines.
- Text in ASD-STE100 Simplified Technical English. Each constant has its source, or the words "fit" or "no source (choice)".
- `"off"` stays the default. Flights with `"off"`, and flights with `"on"` with no tip near the surface above 9 deg and no `start_air`, have the same forces, each bit, as `main` 79c7d6a1.
- The present ROS messages do not change. `fcs-poc-software`, fcs-webgui and the checkouts under `~/chGit` are read only.
- Never commit `.trail/learnings/`. Do not touch `CLAUDE.md` and `.gitignore`. No change to the render effects of the desk.
- Heavy jobs: `systemd-run --user --scope -q -p MemoryMax=16G -p MemorySwapMax=0 -p RuntimeMaxSec=<limit> choom -n 0 -- ...`. If a job hits the limit, stop and report; do not raise it. One GPU process at a time; leave 1 GB of the GPU free. Results go in `~/claude-scratch/2026-12-27/tip-ventilation/`.
- Run only the test files that a task touches. The full tier runs one time, in task 7.

## Rulings of the plan

- **R1. No lift, no vortex.** The number of step 1 is 0 when the load is not toward the low-pressure side, also with the tip out of the water. With lift and the tip at or above the surface it is infinite.
- **R2. The chord in step 1 is the mean chord of the unit**, as in `Fr_c`. The depths of section 3 of the design (0.1, 0.6 and 1.0 cm) use it.
- **R3. The depth is that of the free tip**, not the highest point of the unit. The two differ for the low half of a banked foil and for a foil with its root above its tips.
- **R4. Above `TIP_OUT` out of the water only the present limit applies.** So below `Fr_c` 4 (2.8 m/s for the MiniPOC elevator) a tip at the surface starts at a smaller angle than one far out of it. Using the larger of the two limits would lose 2 of the 53 correct points (`ramsen1957`). The page says it.
- **R5. `ventilation:=on` builds the simulator again and solves the trim again**, because the flow id of a trim contains the setting. The start is slower; the task measures by how much.

## Review Focus

1. A banked foil, or one with its root above its tips: the wrong half must not start (task 2).
2. A start asked at step 0, in the straight wake, on a unit with air, or two times before a step: a reason comes back, and the plant does not stop with an error (tasks 3 and 4).
3. A desk opened late, or while the plant is paused: the colour, the label and its time are correct at once and stay (tasks 5 and 6).
4. A reset with air on a foil: the colour and the label go away (tasks 4 and 6).
5. A tip that goes in and out of the limit in waves: one warning for each time, and no change of the forces (task 2).

---

### Task 1: The law and its scores

**Files:**
- Modify: `src/hydrosandbox/sim/ventilation_limits.py`
- Create: `tests/data/ventilation/near_tips.json`
- Test: `tests/sim/test_ventilation_limits.py`

**Interfaces:**
- Produces: `VORTEX_DEPTH: Final = 0.1` (fit, `ashworthbriggs2018`), `COVER_RAD: Final = math.radians(9.0)` (fit), `vortex_reach(froude_c: Values, load: Values, depth_ratio: Values) -> Values`.

- [ ] **Step 1: Make the data file.** The shape is that of `foil_tips.json`: `about`, `columns`, `series`. The columns are `froude_c, depth_chords, load, angle_deg, ventilated`. The rows are the 25 points of `../law/two.py` and the 34 tests of `../law/thesis.py` (8 deg, all 0). `about` names what is read by eye and what is estimated. There are 59 rows.
- [ ] **Step 2: Write the failing tests**

```python
def test_the_near_tip_law_has_53_of_59_points():
    rows = _near_rows()          # (59, 5) from near_tips.json
    starts = (vortex_reach(rows[:, 0], rows[:, 2], rows[:, 1]) > 1.0) & (
        np.radians(rows[:, 3]) > COVER_RAD)
    assert len(rows) == 59 and int((starts == (rows[:, 4] > 0)).sum()) == 53
    assert not starts[rows[:, 4] == 0].any()     # no early start on the 45 wet T-foil points


def test_the_number_of_step_1_by_hand():
    assert vortex_reach(10.0, 0.2, 0.1) == pytest.approx(2.0)
    assert vortex_reach(10.0, 0.2, 0.0) == math.inf and vortex_reach(10.0, 0.2, -0.2) == math.inf
    assert vortex_reach(10.0, 0.0, -0.2) == 0.0 and vortex_reach(10.0, -0.2, 0.1) == 0.0
```

- [ ] **Step 3: Run them**, `pixi run pytest -q tests/sim/test_ventilation_limits.py`. Expected: FAIL, no name `vortex_reach`.
- [ ] **Step 4: Write `vortex_reach`**: `VORTEX_DEPTH froude_c load / depth_ratio`, with the cases of R1, for floats and arrays, with no numpy warning. Add the start of a near tip to the module docstring.
- [ ] **Step 5: Run the file again.** Expected: PASS.
- [ ] **Step 6: Commit.**

### Task 2: The rule for a tip near the surface

**Files:**
- Modify: `src/hydrosandbox/sim/ventilation.py`, `src/hydrosandbox/sim/advance.py` (docstring of `Outputs.ventilation`)
- Test: `tests/sim/test_ventilation.py`

**Interfaces:**
- Consumes: task 1.
- Produces: `UnitAir.reach: float` (the number of step 1; 0 for a strut and a middle part), `AirState.reach` and `AirState.near` (arrays, U), `VENTILATION_NEAR_KIND = Kind("ventilation_near")`.

The rule for each foil half with a tip: `near = reach > 1`, where `reach` has the load toward the low-pressure side and the depth of the free tip (R2, R3). The half also starts when it is `near`, is not above `TIP_OUT`, has a heel below `STEEP_RAD` and an angle above `COVER_RAD`. Its start limit, and so `start_ratio`, is then `COVER_RAD`, and its path is `"surface"`. The present rule stays for a tip above `TIP_OUT`. A unit that becomes near and has no air gets one line of `VENTILATION_NEAR_KIND`; the next line comes only after it was not near.

- [ ] **Step 1: Write the failing tests** with `_Flight`, `_rule(())` and `_height` of the file (`FROUDE_C` is 6.06, so with a load of 0.5 the limit depth is 0.303 chord):

```python
def test_a_tip_under_the_water_starts_above_9_deg_when_air_can_reach_its_vortex():
    for deep, alpha, load, starts, near in (
            (0.25, 10.0, 0.5, True, True), (0.25, 8.5, 0.5, False, True),
            (0.36, 10.0, 0.5, False, False), (0.25, 10.0, 0.0, False, False),
            (-0.2, 10.0, 0.5, True, True), (-0.2, 8.5, 0.5, False, True)):
        flight = _Flight(_rule(()))
        lines = flight.step(roll_deg=10.0, height_m=_height(flight.rule, 10.0, -deep),
                            alpha_deg=alpha, foil_port_half=load, foil_starboard_half=load)[1]
        kinds = [kind for kind, _ in _kinds(lines)]
        assert (VENTILATION_STARTED_KIND in kinds) == starts, (deep, alpha, load)
        assert (flight.of("foil port half").reach > 1.0) == near
        assert flight.of("foil starboard half").reach < 1.0
        if starts:
            assert flight.of("foil port half").start_ratio == pytest.approx(alpha / 9.0)
            assert flight.of("foil port half").path == "surface"
```

  - `test_the_number_of_step_1_has_the_depth_of_the_free_tip`: a foil with its root 0.1 m above its two tips, roll 0, the root 0.1 chord under the water, 10 deg, load 0.5: no unit starts and each `reach` is below 1. The same foil turned over (tips 0.1 m above the root, tips 0.1 chord under): the two halves start.
  - `test_the_warning_comes_one_time_for_each_approach`: 8.5 deg, depths 0.36, 0.25, 0.25, 0.36, 0.25 chord: the counts of near lines are 0, 1, 0, 0, 1, and there is no `AirInput`.
  - `test_a_steep_near_tip_does_not_start`: roll 50 deg, 0.1 chord under, 20 deg, load 0.5: no start, and the near line comes.
  - `test_a_near_start_returns_by_the_present_rule`: start as in the first row; at 0.25 chord the air ends below `TIP_BACK_DEG`; in a second flight at 10 deg it stays at 1.9 chords and ends at 2.1.
- [ ] **Step 2: Run the file.** Expected: the new tests FAIL, the old ones pass.
- [ ] **Step 3: Write the rule.** `_make_points` also gives the corner points of the free end of each unit (none for a strut and a middle part; two ends for a foil of one unit: use the higher one). The fast exit of `step` for a flight with no air also returns the near lines. Change the sentence of the module docstring "A tip vortex brings no air", and the docstrings of `UnitAir` and `AirState`.
- [ ] **Step 4: Run** `tests/sim/test_ventilation.py` and `tests/sim/test_ventilation_limits.py`. Expected: PASS, with no change to an old test.
- [ ] **Step 5: Compare with `main` 79c7d6a1**: a flight of 200 steps of the MiniPOC at its trim with `"off"` and one with `"on"`. The bytes of all `strip_force_n` are the same. Write the hashes in the report.
- [ ] **Step 6: Commit.**

### Task 3: Air started by the user, in the simulator

**Files:**
- Modify: `src/hydrosandbox/sim/ventilation.py`, `src/hydrosandbox/sim/advance.py`, `src/hydrosandbox/sim/simulator.py`, `src/hydrosandbox/__init__.py`
- Test: `tests/sim/test_ventilation.py`

**Interfaces:**
- Produces:
  - `hs.StartAir(unit: str, side: Literal["upper", "lower"] | None = None)`, a frozen dataclass; None is the low-pressure side of the step. Another `side` gives `InvalidDefinition` that names the two sides.
  - `FlightAir.step(..., start: StartAir | None = None)`.
  - `Simulator.air_refusal(state: State, start: StartAir) -> str | None`: the reason, or None.
  - `Simulator.advance(..., start_air: StartAir | None = None)`: raises `InvalidDefinition` with that reason before anything is written.
  - `Simulator.air_units -> tuple[str, ...]` and `Simulator.strip_unit -> NDArray[np.int64]` (S,), empty with `"off"`.
  - `UnitAir.by_user: bool` and `AirState.user`: true from the start by the user until the air is 0.

The refusal texts (each starts with the unit, or the setting):
`ventilation is off: build with hs.Solve(ventilation="on")`; `there is no unit 'x'; the units are ...`; `<unit> has air`; `the flight has made no step: start the air after the first step`; `the straight wake of a low speed has no air`.

The start puts `on`, the side and the origin "surface" in the state before the present return rule runs. So a unit that cannot keep the air gets a start line and an end line in the same step. The start line is of `VENTILATION_STARTED_KIND` with the text `<unit>: air goes to its upper side: started by the user`.

- [ ] **Step 1: Write the failing tests** (the first four with `_Flight`, which gets a keyword `start`):
  - `test_the_user_starts_air_on_one_unit_only`: 0.25 chord under, 5 deg, load 0.3: one start line that contains "started by the user"; the port half has `air > 0`, `by_user` True; the other half has 0 and False. After `CHANGE_STEPS + 2` steps the port half has `air == 1.0`.
  - `test_air_of_the_user_that_cannot_stay_ends_in_the_same_step`: at 3 chords of depth, and at an angle of `TIP_BACK_DEG - 0.2`: each gives one start line and one end line, in this order.
  - `test_the_user_selects_the_side`: `side="lower"` at 5 deg gives a start and an end in one step; `side="upper"` and None give the same state.
  - `test_the_user_starts_air_on_a_strut`: the strut gets air, and its foil keeps the water in that step (no automatic path).
  - `test_each_refusal_names_its_cause_and_writes_nothing`: with a real simulator (`_flown` recipe), each of the five causes; the position, the attitude and the step count of the state are the same after the error.
  - `test_advance_starts_the_air_at_the_given_step`: 20 steps, `start_air` at step 10: the line has step 10 and the forces of steps 0 to 9 are bit-equal to a flight with no start.
- [ ] **Step 2: Run the file.** Expected: the new tests FAIL.
- [ ] **Step 3: Write the code.** `hs.StartAir` goes in `__all__`.
- [ ] **Step 4: Run the file.** Expected: PASS. Run `pixi run typecheck` and `pixi run lint`: no error.
- [ ] **Step 5: Commit.**

### Task 4: The plant core and the setting at the start

**Files:**
- Modify: `src/hydrosandbox/plant/core.py`, `src/hydrosandbox/plant/run.py`, `src/hydrosandbox/plant/__init__.py`, `src/hydrosandbox/sim/simulator.py`
- Test: `tests/plant/test_core.py`, `tests/plant/test_run.py`

**Interfaces:**
- Consumes: task 3.
- Produces:
  - `Plant.start_air(unit: str, side: str | None) -> str | None`: None when accepted, else the reason. It is applied at the next step.
  - `Plant.air_units: tuple[str, ...]`, `Plant.strip_unit: NDArray[np.int64]`, `Plant.ventilation_on: bool`.
  - `StepRecord.ventilation: Mapping[str, UnitAir]` (empty at step 0 and with `"off"`) and `StepRecord.air_since_s: Mapping[str, float]` (the sim time of the start, for each unit with air).
  - `with_ventilation(run: Run, setting: str) -> Run`, exported from `hydrosandbox.plant`: the same run when the setting is that of the run; else R5, with the same mesh, store, sensors, hull choice, motion, ties and pins.

- [ ] **Step 1: Write the failing tests**
  - `test_the_plant_starts_air_at_the_next_step`: the record of the next step has the unit in `air_since_s` with its time and `by_user`; the forces before it do not change.
  - `test_the_plant_refuses_a_start_with_the_reason`: `"off"`, a wrong unit, a wrong side, step 0, a faulted plant, and a second request before the step ("a start of air waits for the next step"). `step()` then works as before.
  - `test_a_start_that_becomes_impossible_before_its_step_is_a_note`: with `air_refusal` made to give a reason at the step, the step is made and the record has the note `start of air refused: <reason>`.
  - `test_a_reset_takes_the_air_and_a_waiting_start_away`.
  - `test_with_ventilation_keeps_the_mesh_and_the_trim`: from the run file of the MiniPOC: `mesh_id` is the same, and the trim has the same angles, speeds and pitch, each bit. `with_ventilation(run, "off") is run`.
- [ ] **Step 2: Run the two files.** Expected: the new tests FAIL.
- [ ] **Step 3: Write the code.** `warm()` never uses a waiting start. If the trims are not the same in each bit, stop and find the cause; do not loosen the test.
- [ ] **Step 4: Run the two files.** Expected: PASS. Write the time of `with_ventilation` for the MiniPOC in the report.
- [ ] **Step 5: Commit.**

### Task 5: The message, the service and the launch argument

**Files:**
- Create: `ros/src/hs_interfaces/msg/PlantVentilation.msg`, `ros/src/hs_interfaces/srv/StartAir.srv`
- Modify: `ros/src/hs_interfaces/CMakeLists.txt`, `ros/src/hs_plant/hs_plant/convert.py`, `ros/src/hs_plant/hs_plant/plant_node.py`, `ros/src/hs_plant/launch/loop.launch.py`, `ros/README.md`
- Test: `ros/tests/test_convert.py`, `ros/tests/test_plant_node.py`, `ros/tests/test_messages.py`

**Interfaces:**
- Consumes: task 4.
- Produces, with a comment on each field:

```
# PlantVentilation.msg
builtin_interfaces/Time stamp
uint32 epoch
bool on                         # the setting of the run
string[] units                  # U names; the arrays below have this order
float32[] air                   # -1 to 1; above 0: the upper side
float32[] reach                 # step 1: above 1, air can reach the tip vortex; can be infinite
float32[] start_ratio
float32[] stay_ratio
string[] path                   # "surface", "strut" or ""
bool[] by_user
float32[] air_age_s             # s since the start; 0 with no air
int32[] strip_unit              # S: index in units, in the strip order of SceneLattice

# StartAir.srv
string unit
string side                     # "upper", "lower", or "": the low-pressure side
---
bool success
string message
```

  Topic `/fcs/plant/ventilation` with the QoS `_LATCHED`; service `/fcs/plant/start_air`; node parameter and launch argument `ventilation` (`""` the default, `on`, `off`; another value is a `StartFailure`).

The node sends the message: at the start, after a reset, and when the set of units with air changes; with a reader, also each `VIEW_PERIOD_S` of sim time; and at each `POSE_REPEAT_S` while the plant is paused or waits. With `"off"` it has `on` false and empty arrays.

- [ ] **Step 1: Write the failing tests**
  - `test_the_ventilation_message_has_the_units_and_the_strips`: at step 0 the units are there with zeros; `strip_unit` has one index for each strip; `air_age_s` is the time of the record minus the start.
  - `test_the_ventilation_goes_out_each_50_ms_with_a_reader_and_only_on_a_change_without`.
  - `test_a_late_reader_and_a_paused_plant_have_the_ventilation`: a subscriber made during a pause gets a message, and a second one after `POSE_REPEAT_S`.
  - `test_the_service_starts_air_and_gives_the_reason_of_a_refusal`.
  - `test_the_parameter_ventilation_wins_over_the_run_file`: `on` gives `on` true with the run file of the test (off); `yes` stops the node with the reason.
- [ ] **Step 2: Run** `pixi run test-ros` for the three files. Expected: the new tests FAIL.
- [ ] **Step 3: Write the code.**
- [ ] **Step 4: Run the three files, then** `pixi run -e ros typecheck-ros`. Expected: PASS, no error.
- [ ] **Step 5: Commit.**

### Task 6: The colour, the label and the button of the desk

**Files:**
- Create: `desk/web/src/lib/vessel/ventilation.ts`, `desk/web/src/lib/workspace/AirChip.svelte`, `desk/web/src/lib/sim/components/hud/StartAir.svelte`, `desk/web/src/lib/ros/plantCall.ts`, and a test file for each
- Modify: `desk/web/src/lib/vessel/paint.ts`, `desk/web/src/lib/vessel/Robot.svelte`, `desk/web/src/lib/workspace/WorkspaceToolbar.svelte`, `desk/web/src/lib/sim/components/hud/ViewerToolbar.svelte`, `desk/web/src/lib/sim/stores/simReset.ts`, `desk/web/src/lib/ros/testing/fakeBridge.ts` (it keeps the request of a call)

**Interfaces:**
- Consumes: the message and the service of task 5.
- Produces:
  - `ventilation: Readable<Ventilation | null>`: null before a message, after a disconnect, and `STALE_AFTER_MS` (`diagnostics.ts`) after the last message.
  - `airRgba(v: Ventilation): Uint8Array`: one RGBA for each strip. The alpha is the share of the colour over the base colour: wet 0; near 255 with amber `#facc15`; air `255 |air|` with white `#f8fafc`; air on a near unit goes from amber to white by `|air|` with alpha 255.
  - `airLabels(v: Ventilation): { text: string; warn: boolean }[]`.
  - `createPlantCall(service: string, timeoutMs: number)`: the availability, the one call at a time and the timeout of `simReset`, which now uses it. `simReset` does not change for its users.

`paint.ts`: the texture mode mixes the base colour with the texel by the alpha of the texel. The load overlay has alpha 255, so it stays as it is. `Robot.svelte` uses `airRgba` only when `overlaySignal` is null.

The label texts: `AIR  <unit>, upper side  1.2 s`; `AIR  <unit>, started by user  1.2 s`; `NEAR AIR  <unit> tip` (amber); `ventilation off`. One line for each unit.

The button "start air" is beside the reset. It opens a list of the units, each with "low-pressure side", "upper" and "lower". It is there only when the bridge has the service. With `on` false it is disabled, with the title "ventilation is off: start the plant with ventilation:=on". The reply of a refusal stays on it as that of the reset does.

- [ ] **Step 1: Write the failing tests**
  - `airRgba` for each row of the table of the design, an air of -0.5 (alpha 128), and an infinite `reach`.
  - `airLabels` for each of the four texts, two units with air, and a unit near and with air (only AIR).
  - The store: null after `STALE_AFTER_MS`, after a disconnect; a message of a new epoch replaces the air.
  - `AirChip`: no message gives no element.
  - `StartAir`: the request `{ unit: 'foil port half', side: '' }` goes to `/fcs/plant/start_air`; a refusal shows its reason; no service gives no button; `on` false disables it.
  - The load overlay has priority: with `overlaySignal` set, a ventilation message does not change the colours.
- [ ] **Step 2: Run** `pixi run -e desk test-desk`. Expected: the new tests FAIL, the others pass.
- [ ] **Step 3: Write the code.**
- [ ] **Step 4: Run** `test-desk`, `check-desk`, `lint-desk` and `build-desk`. Expected: PASS, no error.
- [ ] **Step 5: Commit.**

### Task 7: The MiniPOC event, the live run and the page

**Files:**
- Modify: `scripts/ventilation_flights.py`, `docs/validation/ventilation.md`, `README.md` (section of the ventilation), `ros/README.md`, `desk/web/README.md`, the status line of the design
- Test: the full tier

**Interfaces:**
- Consumes: all tasks.
- Produces: the case `tip` of `scripts/ventilation_flights.py`, with `--ballast` (`x = 0.769 m`, 57.54 kg; else the present craft) and `--rudder`.

- [ ] **Step 1: Write the case `tip`.** MiniPOC with `lqi` at 7.5 m/s, calm water, `"on"`; a turn with a roll command of 0.45 of the ideal bank [choice]; a height that puts the outer elevator tip at the surface. In the turn, `StartAir` on the outer elevator, and with `--rudder` also on its rudder. After 2 s [choice] the turn command goes to 0 and the speed command to 6 m/s. It writes the air, the angle, the roll, the turn rate and the height.
- [ ] **Step 2: Fly the four flights** (each ballast, with and without the rudder), two at a time at most, with the memory and time limits. Do not change a number to get the event. If the start needs a state that the controller cannot fly, write that as the result.
- [ ] **Step 3: Measure the step time alone** (nothing else on the GPU): the MiniPOC in calm water and in the sea of the page, `"on"` with no air and with air, with the method of section 5 of the page. Compare with 5 ms.
- [ ] **Step 4: One live run** of the MiniPOC with `ventilation:=on`, `lqi` and the desk open: start the air with the button. Take pictures of wet, amber and white, and of the label, for the MiniPOC and the POC, and look at them: amber must be clearly different from the orange flaps. Keep the late steps and the worst step of `/diagnostics`. Stop each program that you started.
- [ ] **Step 5: Write the page**: the law and its scores (section 3 of the design), the limits (few points; calm water; R4; no start predicted at a small angle), the four flights with what agrees and what does not with the event that Denis reported (start at 7 to 8 m/s, stop at about 6 m/s and only after the turn), the step time, and that the load condition of that day is not known. The README gets `hs.StartAir`, `reach` and the launch argument.
- [ ] **Step 6: Run the full checks one time**: `pixi run test-all`, `pixi run test-ros`, `pixi run -e desk test-desk`, `pixi run typecheck`, `pixi run lint`. Expected: all pass. Report each failure by name.
- [ ] **Step 7: Commit.** Do not merge and do not push. Report the numbers to Denis.
