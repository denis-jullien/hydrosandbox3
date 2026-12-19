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
