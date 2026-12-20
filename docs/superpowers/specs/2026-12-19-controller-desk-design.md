# The controller desk (live desk slice 4): a controller at the plant topics

Date: 2026-12-19. Status: APPROVED by Denis 2026-12-19 ("yes").
It replaces sections 7.3 and 7.7 of `2026-12-18-live-desk-design.md` for slice 4 (D7, D11, D12,
D13 stay). Facts: `~/claude-scratch/2026-12-19/desk-controller/io-mapping.md` (field by field,
with file and line; read from the code, not from a run).

Short names: FS2 = fcs-sandbox2; "the full node" = FS2 `fcs_<vessel>_controller`
(`fcs_apps/ros/controller.py`); "the contract node" = FS2 `fcs_sifly_contract`
(`fcs_apps/ros/contract.py`); "the stand-in" = the HS M7 stand-in node.

## 1. Intent

Denis, 2026-12-19: "I don't care about mimicking firmware. What I really want is an easy way to
interface various controllers for development (likely pycontrol) and eventually for HIL." Not
all controllers are MPC: LQI and PID too. HS replaces only the simulator part of FS2 (fcs-sim);
the controllers stay in FS2 (`fcs_apps`, `fcs_vessels`, over pycontrol).

So: the FS2 full node flies the HS plant. A new controller is a new strategy in an FS2
composition, written as today, with no ROS code and no HS code. The desk page shows it and
drives it as fcs-webgui did: setpoints and tuning on ROS parameters, the diagram and the values
of each tick in the Controller and Inspector panes.

## 2. Goals, non-goals, anti-goals

Goals:
1. The SiFly flies in closed loop on the HS plant with the full node, in real time and in
   lockstep, with the strategies `tracking` (MPC) and `lqi`.
2. From the desk page: change a setpoint, drive by keyboard or gamepad, change a tuning knob,
   and see the effect; the Controller and Inspector panes show the live document and steps.
3. A second kind of controller (LQI) goes through the same path with no change of the node.

Non-goals (each is a later step):
- The state from the HS sensors (an estimator in the loop). The first version takes the true
  state (decision of Denis, 2026-12-19).
- The new content of document version 9 in the panes (decision: "not for now").
- A MiniPOC or POC controller. Hardware in the loop. A fallback when the controller is silent.
- Any change of the contract node, the stand-in, `MpcState` or `MpcSetpoint`: that path is
  parked as it is, as the likely door for hardware in the loop.
- A push or a merge in FS2.

Anti-goals:
- A second copy of controller logic in HS.
- A message that fits one kind of controller (the fault of `TrackingSetpoint`).
- The page publishes a topic: it writes parameters only.

## 3. Approaches

- **A. The full node speaks the HS plant topics directly (chosen by Denis, "ok A").** One class
  in `fcs_apps` holds the rules of the HS plant for every strategy. Shortest chain; no trim
  fallback when the controller is silent (stated limit).
- B. The stand-in stays between them, with named messages. Keeps the fallback in HS; costs a
  new message, a change of the stand-in and one more node for every controller. Not chosen.
- C. A controller host node in HS with "controller files". Rejected: its reason was a tie to
  FS2, and the controller code stays in FS2.
- The plant side of the node: HS topics only on the branch (decision of Denis, "yes"). The
  fcs-sim topics (`fcs/sample`, `fcs/actuator_commands`) go from the full node on the branch;
  the merge of the branch is the change from fcs-sim to HS.

## 4. The design

### 4.1 FS2, branch `hs3-contract` (local, in `~/claude-scratch/2026-12-17/controller/fcs-sandbox2`)

1. **The plant link** (new, one rule class with no ROS and a thin ROS part, as the contract
   adapter is built). It:
   - reads `/fcs/plant/run` (latched: `dt_s`, `controller_period_s`, `control_names`, `mode`),
     `/fcs/plant/truth` and `/fcs/actuators/state`; pairs the truth and the actuator state of
     one step (same epoch and stamp);
   - gives the node one tick at each controller instant: a step that is a multiple of
     `controller_period_s / dt_s` (step 0 too);
   - makes the model state from the true state, with the rule of the contract adapter (north
     and east 0, the quaternion made unit, the actuator states by name) in fp64, and the
     applied command from `PlantTruth.command_names` and `command_values`;
   - writes `/fcs/actuators/command` (`hs_interfaces/ActuatorCommand`): `epoch` of the tick,
     `sequence` that grows in the epoch, `answers_step` = the step of the tick, `stamp` = the
     stamp of the truth, the names of `control_names`;
   - maps the names by one table for each vessel (SiFly: `elevator_P` to `elevator_p_cmd` and
     `elevator_p.angle`, `elevator_S` likewise, `shaft` to `shaft_cmd` and `shaft.speed`); a
     name of the plant with no entry refuses the start with that name;
   - follows a reset by the epoch; when the pair (epoch, stamp) goes back (a new plant
     process), it starts again and forgets the old epochs.
2. **A tick always gets an answer.** When the strategy gives no command (it raised, a value is
   not finite), the node sends its last command of the epoch again with the new `answers_step`;
   with no last command, the trim command of the composition. So a lockstep plant never waits
   with no end, and the plant starts (it waits at step 0 for a first command). The step message
   still carries `no_command` with the reason.
3. **The full node** keeps its strategies, setpoint parameters with ranges, `tuning.*`
   parameters, the latched document and one `ControllerStep` for each tick. Its `receive` takes
   a tick of the plant link in place of a `PlantSample`. Stamps: the stamp of the truth.
4. **Strategies with the applied command.** The plant gives the applied command, so the SiFly
   strategies that HS flies take `u` with the three applied values, with no `throttle_rom`
   wrapper (today `tracking` and `lqi` have the wrapper, `sifly.py:318-327`; only
   `tracking_contract` has the applied form). My call: `tracking` and `lqi` change to the
   applied form, the name `tracking_contract` goes, and the contract node reads `tracking` (a
   change of one name in it, no more). A strategy with no applied form is refused at the start
   by name. The interval of the tick goes only to a strategy whose `step` takes it
   (`TrackingStrategy` does; `LqiStrategy` takes `applied` and no interval). If `lqi` needs
   more than this to take the applied `u`, that work is in the scope of the slice.
   Note 2026-12-20: built as R2 (9.2), accepted by Denis: `tracking` and `lqi` keep their
   `build`, and a plan has a second member `Plan.applied`, the build for the applied
   command, because the change of `build` broke each in-process fcs-sim SiFly flight. The
   name `tracking_contract` is gone as written.
5. `RadarAdapter` (`compositions/radar.py`) stays in the tree, unused by the node: it is the
   base of the later sensor step. My call.

### 4.2 HS

1. `loop.launch.py`: the argument `controller` gets a third value. `trim` (default) and `none`
   start the stand-in as today; `direct` starts the plant only, for a controller that writes
   `/fcs/actuators/command` itself. My call: one argument, not a second one. The README gives
   the two commands: the loop, and the FS2 node from `FCS_SANDBOX2`.
2. `build-ros` also builds the FS2 message package `fcs_interfaces` (a new variable for its
   path, as `FCS_INTERFACES_SRC` gives `product_interfaces`), so the bridge of the desk knows
   `ControllerStep`.
3. `sifly_loop_gate.py` gets the direct loop (no stand-in, the full node) beside the contract
   loop, with the same measures.

### 4.3 The desk page (`desk/web`)

1. The viewer reads document version 9: the parser and the types accept the new fields
   (`digests`, `controller.checks`, `requires`, `solver`, `recovery`, `cost_scaling`, the trim
   `role`, the breakdown `closure`, `null` values, units). `VERSION = 9`. The fixtures are
   made again at version 9. The panes show what they showed at version 4.
2. Setpoints, manual input and tuning stay on the parameters of the node that matches
   `fcs_*_controller`, as copied from fcs-webgui. The note "slice 4 replaces this write with the
   topic" (`desk/web/src/lib/vessel/controllerParams.ts:112`) goes. The limits of the manual input come from the
   parameter descriptors; with no controller the manual input is off and the page says why (D7).
3. The panes read `/fcs/controller/document` and `/fcs/controller/step` live.

### 4.4 Text

Live desk design 7.3 and 7.7 get a dated note that points here; the parity rows "Setpoints" and
"Manual input" go from CHANGED to SAME. `TrackingSetpoint` and `/fcs/controller/setpoint` stay
for the contract node only.

## 5. Tests and gates

- FS2, with no ROS: the rule class of the plant link (pairing, controller instants, the answer
  of a failed tick, the first command, a reset, a new plant process, an unknown name).
- Lockstep, calm water, 60 s, `tracking`: in flight (the bands of the contract record: height
  ±0.05 m, pitch ±1 deg); two runs bit-equal on the truth.
- Lockstep, a strategy that raises at one tick: the plant goes on.
- Real time, calm water, 3 runs of 60 s, `tracking`: in flight; late steps and the largest
  interval between two commands in the record. The count starts at the first accepted command
  (the plant waits at step 0 while the MPC is built).
- `lqi`: the same lockstep run. The result is recorded; if the LQI does not hold flight on the
  HS plant, that is a finding for Denis, not a fault of this slice.
- Page: the parser tests at version 9; a live look with the browser tools (the diagram with
  tick values, a height setpoint change seen in the flight, one tuning knob set, the manual
  input armed with its limits). Record: `docs/validation/live_desk.md` section 7.

## 6. Stated limits

- No fallback: when the controller stops, the plant flies its last command, with the note
  "command stale" after 0.2 s of sim time.
- The controller sees the true state: no sensor noise, no estimator.
- Two environments (HS and FS2) on one zenoh router; the start of the MPC takes 17 to 104 s
  (controller record).
- `hs_m7_standin: mode` is not in `/diagnostics` in the direct loop.

## 7. Constraints

As the live desk design: body FSD in the core, ROS axes at the edge; numbers with an origin or
"no source"; refactors delete the old surface; one-line commits with no co-author; ASD-STE100;
each started process ends; the whole tier one time at the end. FS2: work only on the local
branch in the scratch worktree; nothing is pushed; the main checkout of Denis is read only.

## 8. Left to the builder

The names of the new class and files in `fcs_apps`; the name of the path variable of
`fcs_interfaces`; how the fixtures at version 9 are made (the pycontrol toy documents and the
two SiFly ones); the form of the sequence number; how a test makes a strategy raise. Repeats
of one (epoch, step) on the truth topic (the plant repeats step 0) give one tick only.

## 9. Built (2026-12-19)

Branches: HS `controller-desk` (base f174bd0b), FS2 `hs3-contract` (base 5ffccafe, local, not
pushed). Record: `docs/validation/live_desk.md` section 7. Run outputs:
`~/claude-scratch/2026-12-19/controller-desk/runs/` and `.../look/`.
The whole tiers ran one time on HS 62a5d306 (`tier/head.txt`) and FS2 871f0890. The HS commits
after it (3c277240, one wrapped docstring line; 857a9439; the fix wave of the final review,
2026-12-20) got focused checks only.

### 9.1 Results

| Gate (section 5) | Result |
| --- | --- |
| Lockstep, 60 s, `tracking`, two runs | in flight: height 0.199226 to 0.200000 m (largest offset 0.00077 m), pitch 1.35253 to 1.35648 deg (0.0039 deg from its mean, 0.0040 deg from the trim); 1301 ticks and 1301 commands, each from `plan`; the 13001 true states and the 1301 commands bit equal in the two runs |
| Lockstep, `lqi` | in flight: height within 1e-6 m of 0.2 m, pitch 1.35385 deg; the LQI holds the SiFly on the HS plant |
| Lockstep, a strategy that raises at step 4000 | the plant went on to step 13000; that tick has `no_command` and the last command again; truth bit equal to the run with no raise up to step 4000, 3.0e-6 m apart after it |
| Real time, 60 s, `tracking`, three runs | in flight; 0 late steps of 12,092 to 12,095; each of the 1201 instants answered; largest interval between two commands 53.8, 56.2, 55.7 ms (the first one); 562, 573, 587 of 1200 intervals above 50 ms (median 49.99 ms, 47.52 to 52.35 ms after the first one: a small spread, not a delay); the limit of the direct loop is the plant's `command_timeout_s`, 0.2 s by default (`plant/core.py:129`), and 0 intervals are above 100 ms (the stand-in limit, not in this loop); answers after step 0 at most 7.6 ms |
| Page | parser at version 9 (task 5); live look: the Controller pane with tick values, height 0.2 to 0.25 m seen in the flight, `tuning.observer.time_constant` set to 2, manual input armed (speed 6.298 m/s written, limits 4 to 15 m/s and ±1.571 rad/s from the descriptors) |
| Start | "ready" 16.1 to 16.4 s (`tracking`, kept cache), 6.7 s (`lqi`); the launch to the first step 2.6 to 2.9 s; the plant started in each of 10 starts, one command for step 0 each time |

### 9.2 Rulings of this run

From the ledger (tasks 1 to 6):
- R1 (task 1): `Facts.control_names` are HS control names; `Command.values` map back to FS2
  names. Tick x keeps "down" only (north and east 0). A record with a missing key or a value
  that is not finite gives no tick. A truth with a smaller (epoch, stamp) clears the link state;
  the actuator record of that same instant is kept.
- R2 (task 2): `Plan.applied`, a second build of a plan for the applied command, in place of a
  change of the `build` of `tracking` and `lqi`. Section 4.1 item 4 as written broke each
  in-process fcs-sim SiFly flight through `RadarAdapter`. The user-facing result is the same
  (`tracking` and `lqi` at the HS plant, `tracking_contract` gone, one change in the contract
  node). Cost if wrong: one more member on `Plan`. This differs from the text of 4.1 item 4.
- R3 (task 3): the node sends its command again on a repeated answered step only while that
  command went out with no subscription matched (`get_subscription_count() == 0`).
  Note 2026-12-20: this rule is gone (command order design item 5): the node sends its last
  command again on each repeat of the step that it answered last.
- R4 (task 3): the FS2 simulator ROS surface that cannot run with this node is not deleted
  (README note); open point 1 below.
- R5 (task 3): a later `PlantRun` keeps the link (a reset or a pause also sends it); different
  facts give an error and need a restart of the node.
- R6 (task 4): `controller:=direct` is a third value of the one argument; `build-ros` builds
  `fcs_interfaces` from `FCS_APPS_INTERFACES_SRC`.
- R7 (task 5): the viewer reads version 9 strictly; a failed analysis carries `error` and `kind`.
- R8 (task 6): no code change for the manual input with no controller (the copied code already
  refuses); a pin test.

Task 7:
- R9: the direct gates read `PlantTruth`, `ActuatorCommand` and `ControllerStep`; "ready" of the
  node is its latched document. Items 2 to 5 of the contract rule and the stand-in modes are not
  taken (no stand-in, no node status on `/diagnostics`).
- R10: the node gets the setpoint of the trim as parameters at start (`speed` = the trim surge
  5.99833 m/s, as the contract loop), not its default 6.0 m/s.
- R11: the pitch verdict uses the band of `sifly_loop.md` (1 deg of the mean of the span); the
  offset from the trim pitch is in the JSON beside it. Both pass in each run.
- R12: the raise is a test entry point in the FS2 test tree (`tests/ros/raise_once.py`, wraps
  `strategy.step`); the production node has no fault switch.
- R13: the real time probe keeps the true states at the controller instants only.
- R14: `--cache-dir` goes to the node in every gate of the script (before: `start` only).
- R15: fault of this slice found in the live look and fixed (4b2857fb): the side bar had no card
  for `fcs_<vessel>_controller` (slice 1 dropped the groups of fcs-webgui; the live desk design
  gives them back in slice 4), so the page could not set a setpoint or a knob.

### 9.3 Stated limits

- No fallback: when the controller stops, the plant flies its last command ("command stale"
  after 0.2 s of sim time).
- The controller sees the true state: no sensor noise, no estimator.
- Two environments (HS and FS2) on one zenoh router; "ready" of the MPC 16 to 104 s (kept cache
  or a build).
- `hs_m7_standin: mode` is not in `/diagnostics` in the direct loop; the node has no status
  there.
- Calm water only for the direct loop; no sea runs; no page during the real time gates.
- Note 2026-12-20 (command order design, record 7.5): the next item is no longer true. A
  command has no sequence, and a new node is accepted with no reset in the two modes.
- A new controller node while the plant runs is not accepted by itself (flown 2026-12-20, record
  7.4): in real time the plant refuses its commands (`OLD_SEQUENCE`) until its sequence passes
  the last one of the old node (19.95 to 20.05 s after an old node that flew 20 s); in lockstep
  the new node gets no record and sends 0 commands. The new node writes no warning. A call of
  `/fcs/plant/reset` after the node is ready recovers each mode (first command accepted 0.02 to
  0.03 s after the answer). A plant with another run file needs a new node. The READMEs give
  these restart rules (HS `ros/README.md`, FS2 `packages/fcs-apps/ros/README.md`).
- After an HS merge, the README command of the direct loop, `ros/scripts/sifly_loop_gate.py
  --loop direct` and record 7 need the FS2 branch `hs3-contract`, which is local and not
  pushed. `controller:=direct` and the page work with any controller.

### 9.4 Open points for Denis

1. The FS2 simulator ROS surface that no longer runs with this node (console scripts
   `reference`, `minipoc`, `poc`, `poc_hull`, `minipoc_hull`; pixi tasks `ros-controller`,
   `ros-view`, `ros-check`; `view.launch.py`, `check_loop.py`, `run_check.sh`, `view_check.py`;
   README sections): delete it, or keep it until the merge of the branch?
   Decided by Denis 2026-12-20: delete it on `hs3-contract`.
2. Done 2026-12-20 (final review I2): the default of `FCS_APPS_INTERFACES_SRC` is now the FS2
   checkout `${FCS_SANDBOX2:-/home/denis/chGit/fcs-sandbox2}`, not the scratch worktree. One
   `build-ros` (5 packages; the stale `fcs_interfaces` build folder removed first) and
   `test_controller_step_is_in_the_environment` (1 passed); `git status --short` of the checkout
   is the same before and after. Limit: HS builds the messages from the branch of that checkout
   (`ros-sim` on 2026-12-20) and the node runs from `hs3-contract`; they agree only while
   `fcs_interfaces` is the same on the two (`diff -rq` prints nothing on 2026-12-20).
3. R2 (`Plan.applied`) differs from the text of 4.1 item 4. Accepted by Denis 2026-12-20
   (the note in 4.1 item 4).
4. The copy of the first command (R3): the plant started in 15 of 15 starts (5 of them with no
   other subscriber, so with the rule active); a lost first command was never seen, so a start
   saved by the copy is not shown. The copy is off whenever another node subscribes to
   `/fcs/actuators/command` (the desk page and the gate probe do): the count is of all
   subscriptions, not of the plant.
   Note 2026-12-20: closed by the command order design (item 5, record 7.5): the copy does
   not read the subscriptions now, so it is also active with the desk open.
5. Done 2026-12-20 (decided by Denis): the Target card with no field picked shows the height
   setpoint of the controller node. Before:
   The Stats pane shows TARGET "-" with the controller up (it does not read the height setpoint
   of the node).
6. Deferred minors of the ledger: task 1 (a wrong-length vector gives no tick with no error; two
   blank lines in the test file; the `feed` helper hides the tick order); task 2 (the
   `hs.trim` test recomputes the expression of the code; `applied=tracking_mpc` checked by
   identity only; comment style); task 3 (the unknown-strategy message lists
   `composition.strategies`; the `plan.applied is None` branch has no own test; the refusal after
   `super().__init__` leaves the node; stale `fcs/sample` text in `tests/ros/test_parameters.py:34`;
   `inspect.signature` on each tick; `test_controller_boundary.py` (slow) not run before the
   whole tier; `test_poc_hull_thrust.py` deleted); task 4 (the launch docstring usage line lacks
   `direct`; README "or ... or"; the helper `_launch_node_names` returns executables); task 6
   (a long header line in `controllerParams.ts:5`; the old body of 7.3 and the slice 1 review
   note of the live desk design still name the setpoint topic).
7. The form of the command sequence (final review I1; added 2026-12-20, not changed).
   Note 2026-12-20: decided by Denis ("do we really need to count sequence?"): the sequence is
   removed (`2026-12-20-command-order-design.md`, record 7.5). The text below is the state
   before.
   Today the
   link counts the sequence from 0 for each epoch (`plant_link.py`, `PlantLink.command`). The
   restart flights (`runs/restart_*`) show the cost: after a restart of the node in real time
   the plant refuses each command for as long as the old node flew (19.95 to 20.05 s after 20 s
   of flight; in that run the craft was at 0.1714 to 0.2000 m in the 46.8 s on the held
   command, `restart_rt_noreset/held_height.txt`), and in lockstep the
   loop stops until a reset. The review proposes a sequence from the step of the tick (for
   example `step // every`, the same number for a copy), as the contract controller does from
   `t_ns`. Then a new node takes a real time plant with no reset; lockstep still needs the reset,
   so the README rules stay. It changes one rule of the plan and the test
   `test_the_command_fields`. Decide before a second controller uses this seam.
