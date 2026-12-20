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
