# The command has no sequence: design

Date: 2026-12-20. Status: APPROVED by Denis 2026-12-20 ("ok").

Source: open point 9.4 item 7 of `2026-12-19-controller-desk-design.md` and the question of
Denis, 2026-12-20: "do we really need to count sequence?"

## 1. Intent

A controller author must be able to stop a controller, change it, and start it again, with no
other step. Today the command message `hs_interfaces/ActuatorCommand` has a counter (`sequence`)
that the controller must keep, and that counter is the cause of the refusal after a restart
(record `docs/validation/live_desk.md` 7.4: 19.95 to 20.05 s of refused commands in real time
after a node that flew 20 s; no end in lockstep).

## 2. Facts (read from the code, 2026-12-20, `main` a0b29155)

1. The gate of the plant (`src/hydrosandbox/plant/gate.py`, `checked`) refuses a command when:
   the epoch is not the present epoch; the sequence is not larger than the last accepted one;
   the names are wrong; a value is not finite; the stamp is older than `command_timeout_s`.
2. The sequence has no other use in the plant. `Plant.offer` keeps it only for the next check.
3. In lockstep the plant goes on when `answers_step` of the accepted command is the step of the
   controller instant (`core.py`, `_waits_for`). The sequence has no part in this rule.
4. There are two publishers of `ActuatorCommand`:
   - The FS2 node (`plant_link.py`): one command for each tick; `answers_step` = the step of the
     tick; `sequence` from 0 in each epoch.
   - The stand-in (`plant/standin.py`, `StandIn.command`): one command after each plant step and
     after each setpoint; `sequence` from 0, +1 for each call; `answers_step` = the step of the
     newest state that a setpoint answered, or -1 when there is none. So many commands of the
     stand-in have the same `answers_step`.
   The desk page reads the topic; it does not publish on it.
5. The topic is reliable, depth 1, on the two sides. With one publisher the transport keeps the
   order.
6. In lockstep the plant sends the record of a step one time, except at step 0: while it waits
   at step 0 it sends that record again at each tick of its timer (`plant_node.py`, `_on_tick`,
   `_waits_at_step_0`). A new node at a later step gets no record (7.4: 0 records in 81.5 s).
7. The FS2 simulator loop (`fcs_apps/ros/contracts.py`, `simulator.py`) has its own gate and its
   own `sequence`, on `fcs_interfaces` messages. It is not a part of this design.

## 3. What the sequence protects against

- A command that arrives two times: no harm, the values are the same.
- A command that arrives out of order: the transport does not do it with one publisher (fact 5).
- A command of an old epoch: the epoch check does it.
- A command that is too old: the stamp check does it.
- Two publishers at one time: the sequence does not protect. The plant accepts the one with
  the larger count and refuses the other with a warning, by chance of the two counts.

So the sequence catches no fault that the other checks do not catch.

## 4. Goals

- G1. A new controller node in real time is accepted on its first command, with no reset.
- G2. A new controller node in lockstep gets the tick that the plant waits for, with no reset.
- G3. A controller keeps no number between two commands.

Non-goals: a change of the firmware contract messages (`MpcState`, `MpcSetpoint`; the stand-in
keeps its own `seq` for them, inside); protection against two controllers at one time; a change
of the FS2 simulator loop.

## 5. Approaches

A. **Delete the sequence, no other order rule (recommended).** The field goes out of the
   message, the gate, the core, the stand-in and the FS2 link. The gate keeps the epoch, names,
   finite and age checks. Smallest surface; G1 and G3 follow. Cost: a second publisher by
   mistake is no longer refused part of the time; the warning line that showed it goes. A count
   of the publishers of the topic in `/diagnostics` can show that case better (not in this
   design).

B. **Delete the sequence, order by `answers_step`** (refuse a command whose `answers_step` is
   smaller than the last accepted one; -1 has no order check). Keeps an order check with no
   state on the controller side. Cost: one more rule in the gate with a special value, for a
   fault that the transport does not make (section 3).

C. **Keep the field, make it from the step** (the proposal of the final review). The FS2 link
   changes only. Cost: the redundant field stays, and each new controller must know the rule.

D. **Keep all, reset by hand** (today).

## 6. Design (approach A)

1. `hs_interfaces/ActuatorCommand`: remove `uint32 sequence`. The message is: stamp, epoch,
   `answers_step`, names, values.
2. `plant/gate.py`: remove `CommandMessage.sequence`, `Refusal.OLD_SEQUENCE`, the parameter
   `last_sequence`. `plant/core.py`: remove `_last_sequence`. `plant/standin.py`: remove the
   command counter (the `seq` of its states stays). `hs_plant/convert.py`, `plant_node.py`
   (the refusal line), the gates `loop_gate.py` and `sifly_loop_gate.py` (`sequence_grows_by_1`,
   `first_sequence`, the compare key): moved in the same change. No old surface stays.
3. FS2 branch `hs3-contract`: `plant_link.py` removes `Command.sequence` and the count by
   epoch; `ros/controller.py` removes the field of the message.
4. Lockstep (G2): the plant node sends the present record again at each tick of its timer while
   it waits for the answer of a step, at each step and not only at step 0 (the rule of fact 6
   made general; no new number). The link of the FS2 node gives no second tick for a step that
   it has answered, so a node that is alive is not changed. A new node gets the record, makes
   its first tick and answers. The state of the plant does not change while it waits, so the
   truth of a run stays bit equal.
   Note 2026-12-20: built with a wall timer of 1.0 s at a step above 0, not at each tick
   (section 9, ruling 1). Accepted by Denis 2026-12-20.
5. The copy of the first command of the FS2 node (controller desk 9.4 item 4) changes: the
   node sends its last command again when it gets a repeat of a step that it has answered, in
   each case. The rule "only while no subscription matched" goes, so the rule also works with
   the desk open. A lost command, at step 0 or later, is then sent again at the next repeat.
6. Text: the restart rules of the two READMEs, the design blocks that name the sequence
   (ROS node design 5.2/5.3, controller desk 9.3 and 9.4 item 7) get a dated note. Old records
   stay as history.

## 7. Tests and gates

- Unit: the gate accepts two commands in any count order (the field is gone); the plant node
  repeats a waiting record at a step above 0; the link gives one tick for a repeated step.
- Flights (the scripts of `runs/restart_*` of 2026-12-20): stop and start the node in real
  time: the first command of the new node is accepted. The same in lockstep: the run goes on
  with no reset.
- Guard: lockstep `tracking` two runs bit equal, and the truth bit equal to run A of
  2026-12-19 (13001 states). The contract loop `first-loop` passes its 5 items.
- Whole tiers one time at the end.

## 8. Stated limits

- The strategy of a new node starts from the state of the flight at that instant (its observer
  and its warm start are new). The craft held 0.1714 to 0.2000 m on the held command in the
  restart run of 2026-12-20; what the new strategy does from there is to be seen in the flight
  of section 7. No source for a bound.
- Two publishers at one time are not refused.
- A repeat can arrive while the answer of the node is on its way; the node then sends the same
  command a second time. The plant accepts it; the values and `answers_step` are the same.

## 9. Built (2026-12-20)

Branch `command-order` of hydrosandbox3 and branch `hs3-contract` of FS2 (local). Executed in
one session (plan `2026-12-20-command-order.md`), one fresh review at the end. The results of
the flights are in record 7.5 of `docs/validation/live_desk.md`.

Results against the goals:

- A new node in real time: its first command is accepted (0.00 s after it, 2 runs; before:
  19.95 to 20.05 s of refused commands).
- A new node in lockstep: the run goes on from the step of the wait with no reset (first
  command 0.87 and 0.89 s after the node was ready, 2 runs; before: 0 commands).
- The guards: lockstep 2 runs bit equal and equal to run A of 2026-12-19 (13001 states); real
  time 0 late steps of 12094; the contract loop `first-loop` passes its 5 items
  (`wire_contract_2`, agreement `6a8a5449: 15 passed`; the first run `wire_contract` had no
  `--agreement` and wrote "fail" for item 5).

Rulings (decisions made in the build that differ from this text or the plan):

1. Design 6 item 4 says "at each tick of its timer". Built: at a step above 0 the repeat comes
   on the wall timer of 1.0 s (`POSE_REPEAT_S`, the timer of the pause pose) and only when the
   plant waited at the same step at the timer call before. Reason: a repeat at each 5 ms tick
   makes a copy of the record and of the command at most controller instants of a normal run.
   With this rule a run whose answers come in less than about 1 s has no copy. Cost: a new
   lockstep node waits 1 to 2 s of wall time. Step 0 keeps its repeat at each tick (10 command
   copies at step 0 in the guard run, while the node made its first solve). The value 1.0 s has
   no source of its own.
2. The plan test "a repeat of an older step gets no command" (FS2) is not written: for the link
   a record with an older stamp is a new plant process (it forgets and ticks), by the rule that
   was there. This holds for one plant publisher.
3. The plan test "a real time plant sends no repeat while it steps" is not written: it timed
   out as written and an older test covers the single record for each step. The real time
   result file has no count of record copies.
4. A paused lockstep plant that waits above step 0 also sends the record each second (the
   review, M1). The state does not change; left as it is.
5. From the code, not tested (the review found it by reading): a new plant process when the
   last answer of the node was (epoch 0, step 0): the key of the
   record does not go back, so the node sends its old command of step 0 again and the plant
   goes on (before: the plant waited with no end). An edge of the key rule that was there; left
   as it is.

The final review (report `~/claude-scratch/2026-12-20/command-order/review/final-review.md`):
0 critical, 5 important, 11 minor; no fault found in the gate, the plant repeat or the node
resend. Fixed: two script callers of `CommandMessage` (`scripts/plant_gate.py`,
`scripts/sifly_report.py`), `docs/interface.md` made again, this block, the contract gate run
again with its agreement result, the tier steps below, the text faults of record 7.5 and two
dated notes.

The tiers (logs `~/claude-scratch/2026-12-20/command-order/tier/`; the whole run started on
HS e44d38db and FS2 f4e28572 with the texts of task 4 not yet committed; the text commits 6a8a5449
and 6970f937 and two docstring wraps landed while it ran; the code was the same; it ran before
the fixes of the review):

| Tier | Result |
| --- | --- |
| FS2 `test apps` | 496 passed, 11 skipped (CPU); 9 passed (GPU) |
| FS2 boundary test (`-m slow`) | 1 passed |
| FS2 `test_contract_export.py` | 7 passed |
| `pixi run lint` | passed |
| `pixi run typecheck` | 2 errors (the two script callers); after the fix 0 errors |
| `typecheck-ros` | 0 errors |
| `test-ros` | 147 passed, 1 failed; the 1 test passes with the right store (below) |
| `test-desk` | 1213 passed |
| `lint-desk` | 501 warning lines, the same count as on `main` (2026-12-19) |
| `test-all` | 4582 passed, 3 failed, 1 skipped, 24 xfailed (13 min 36 s); the 3 pass with the right store (below) |
| The 4 failures | All are MiniPOC tests that read `HS_STORE`. The tier script set `HS_STORE` to the SiFly store (a fault of the script, not of the change). Run again with the MiniPOC store: `tests/plant/test_core.py`, `test_run.py`, `tests/solver/test_drag_tables.py` 81 passed; `ros/tests/test_scene_node.py` 19 passed |
| `tests/plant/test_sifly_agreement.py` | 15 passed |

Not run again after the fixes of the review (2 script lines, texts): the whole tiers. Run
again: lint, typecheck, `tests/test_readme.py` with the plant tests (83 passed, 3 skipped).

Open points:

1. The stand-in loop: a new stand-in process and a controller that starts at a later step are
   from the code only (`ros/README.md`), not flown.
2. A copy of a command at a step above 0 (a node that takes more than about 1 s for an answer
   in lockstep) is harmless from the code (`Plant.offer`); no test and no flight shows it.
3. Minor points of the review (note 2026-12-20: Denis asked for them; the docstrings, the
   step lists of the test and the README sentence are done; the lists of
   `test_plant_node.py` were the cause of a test that failed one time on `main`: they failed
   when the plant waited more than the 1.0 s of the repeat). As found by the review: two old docstring lines in `plant_node.py`
   (M2); three tests whose name says more than they catch, and no test for the epoch part of
   the resend rule (M5); a small flake risk in two exact step lists of `test_plant_node.py`
   (M8); one README sentence (M9).
4. The two branches must merge together. After the merge the FS2 overlay of `hs_interfaces`
   must be built again from `main` (the FS2 README does not say so yet).
5. Two nodes at one time are not refused (stated limit of section 8).
