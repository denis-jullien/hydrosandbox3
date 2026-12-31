# Failure events

Date: 2026-12-31. State: approved by Denis on 2026-12-31 and built on the branch
`failure-events`. The flights of section 6 are in `docs/validation/failures.md`.

## 1. Why

Section 11.2 of the simulator design asks for "failures as events: a servo that sticks, a loss of
thrust, a sensor that fails". The purpose is the motion of the craft and the reaction of the
controller that it has today. This work changes no controller.

Denis asked to look at the HSC rules (2026-12-31). They give the list of failures to examine and two
limits to judge them, so this design takes both from there.

## 2. Source: the HSC Code

International Code of Safety for High-Speed Craft, 2000, resolution MSC.97(73), IMO. The text was
read in the IMO file. The list and the limits below are the same in the consolidated edition of
2008 (MSIS 34, UK MCA). Later amendments were not looked for.

- **Annex 9, 4.3, "Failures to be examined"**: section 3 below. They are simulated "in the most
  critical craft manoeuvre where the failure will have maximum impact".
- **Annex 9, 4.2**: each examination gives the safe limits at the time of the failure, "beyond which
  the failure will result in degradation beyond safety level 2".
- **Annex 3, table 1**: maximum acceleration measured horizontally: level 1 (minor effect) 0.20 g,
  level 2 (major effect) 0.35 g.
- **5.3.2 and 16.4.2**: the effect of "an uncontrollable total deflection of any one control device".
- **Annex 4, 4.3**: the general failure modes: loss of function, rapid change to maximum or
  minimum output, uncontrolled output, and three of timing.
- **Annex 6, 2.2.1 and 2.3** (fully submerged foils): the stability is examined "by the use of
  verified computer simulations", also "under the influence of any malfunction".
- **16.2.1 to 16.2.4**: after one failure the craft stays within safe limits or goes to the
  displacement mode. An automatic safety control does this, unless redundancy gives equal safety.

Scope (1.3.4, 1.3.5): passenger craft, and cargo craft of 500 GT or more, on international voyages.
Pleasure craft not in trade are out. If the POC must comply is a question for its flag state or
class. Here the Code is a list of tests and a measure. A flight in the simulator is not a proof of
compliance: annex 9 asks for full-scale trials.

`walree1999` section 4.1 (in the corpus) gives the same purpose for hydrofoil craft. The Code itself
is not in the corpus: to add before a build (section 9, question 2).

## 3. The failures

A thing is a flap, a joint, a moving panel or a propeller of the craft.

| HSC annex 9, 4.3 | Failure in the simulator | First version |
|---|---|---|
| .1 total loss of propulsion power | each propeller `off` | yes |
| .2 loss of lift power | only for ACV and SES | does not apply |
| .3 failure of control of one propulsion system | one propeller `hold` (the speed stays) | yes |
| .4 full thrust on one system | one propeller `high`. Negative thrust: the crafts have no reverse | yes, positive only |
| .5 failure of control of one directional control | one yaw joint `hold` (the angle stays) | yes |
| .6 full deflection of one directional control | one yaw joint `low` or `high` | yes |
| .7 failure of control of trim control | one flap or rake `hold` | yes |
| .8 full deflection of one trim control element | one flap or rake `low` or `high` | yes |
| .9 total loss of electrical power | several failures at one time; which ones is not known (question 1) | by the user |
| annex 4, 4.3 .1, for a sensor | one sensor `silent`: no samples | yes |
| annex 4, 4.3 .3, for a sensor | one sensor `frozen`: the last value again, with new times | yes |

`frozen` is a choice: the Code names no sensor failure. A controller cannot find it from the age of
the sample.

## 4. Approaches

- **A. In the plant core (chosen as the proposal).** `Plant` already stands between the command and
  `Simulator.advance`, and between the samples and the reader. It changes the command of the failed
  thing and the samples of the failed sensor. `Simulator`, the solvers, the kept results and the
  ids do not change. A flight with no failure is the same bit for bit.
  A Python flight without `Plant` gives the changed command itself (`Command.with_`).
- **B. In `Simulator.advance`.** Each flight has it, but the hydraulic drive is in the plant, so the
  plant needs the rules too. Two places for one rule.
- **C. A ROS node between the controller and the plant.** No change in the core, but it adds a delay
  to each command and does not work in tests or scripts with no ROS. The angle would also not be
  held exactly with the hydraulics.

## 5. Rules

1. A failure starts at the first step at or after its time. It stays until the reset. There is no
   repair in flight: with the hydraulics a freed flap would jump to the rod of the model.
2. More than one failure can act at a time, one for each thing or sensor.
3. **`hold`**: the command is the value at the start of the failure. A first-order actuator then
   stays exactly there.
4. **`low`, `high`**: the command is the end of the travel, or the limit of the actuator. The thing
   goes there with the speed of its actuator.
5. **`off`** (propeller): the command is 0 rev/s, with the lag of the actuator (POC 1 s, assumed).
6. **With the hydraulics of the POC**: for `hold` the craft gets the held angle and not that of the
   model, and the reference of that rod is the held angle. The other five see the same supply. For
   `low` and `high` the reference is the end of the travel.
7. **`silent`**: the samples of the sensor do not leave the plant. The sensor model still runs, so
   the noise of the others is the same. **`frozen`**: each sample has the value, the status and the
   reason of the last one before the failure, and its own times. No sample before: refused.
8. `StepRecord.command` stays the command of the controller. The true angles are in `actuators`.
   The controller sees the true angle, as it does today.
9. Each step with a failure has one health line for each failure. It is not of a fault kind: the
   result is valid.
10. Refused with a reason: an unknown name, a mode that the thing does not have, a second failure of
    the same thing, a plant that is faulted.

Interface: `hs.plant.Failure(name, mode)`; `Run.failures`, pairs of a time and a failure, which come
back after a reset; `Plant.fail(name, mode)`, None or the reason of the refusal;
`StepRecord.failures`. ROS: a service `/fcs/plant/fail`, and a latched topic `/fcs/plant/failures`
with the names, the modes that each has, and the active ones. Desk: a chip "failure" beside "start
air" with the list, red while a failure acts. The drawing of the boat does not change.

## 6. What a flight reports

A script flies the list of section 3 for the POC with the controllers of today, and gives for each:

- the largest horizontal acceleration at the centre of gravity, in g, and its level in table 1;
- the largest change of roll, pitch and height, and the first touch of the hull with its time;
- the state at the end: foilborne, landed, or a fault of the solver.

Flights: straight at 25 kt, and in a turn, in calm water, with the failure at 10 s. Then the worst
ones in the 1 m sea. Each control is tested on one side only when the craft and the flight are
symmetric (straight, calm). The result is a report. It has no pass or fail for the boat.

The Code asks for a sensor with a response of 20 Hz or more and 5 times that in samples (100 Hz).
The POC step of 12.5 ms gives 80 Hz. So a short peak, for example at a hull touch, can be too low.

## 7. What is left out

- **The drag of a propeller that is not driven.** The model gives almost no force. From the POC
  record a propeller that turns freely (zero torque, J 1.41, a little past the end of the record at
  1.35) has a drag of about 1.0 kN at 25 kt; its thrust at the trim is 10.1 kN. So with `off` the boat
  slows down about 10 % too slowly. Sources for that state: `lewandowski2004` section 7.2 and
  `newman2018` section 2.8. A shaft that is **blocked** is another case: by `hoerner1965` eq. 20 its
  drag can be near the size of the trim thrust, but the blade area and the pitch are not known here.
- **A loss of hydraulic pressure.** One supply feeds the six actuators of the POC, so it is an
  important failure. The FMU has no input for it: the Hopsan sheets need a change and a new export.
  Own step.
- **A valve that sticks open.** It can move a rod faster than the M7 loop, which limits the speed
  (flap 17.8, rake 5.7, yaw 22.1 deg/s). So `low` and `high` can be too slow for that cause.
- A free flap, a slow drift, an offset of a sensor, a lost command. A stopped controller is already
  "command stale".
- The automatic safety control of 16.2.3. That is control work.

## 8. What the controllers of today can show

Read in the code before the flights (the flights: `docs/validation/failures.md`):

- `lqi` and `mpc` fly from the true state, so a sensor failure does nothing to them. Only
  `mpc_waves` reads the sensors.
- `mpc_waves` with a silent INS raises an error after 0.1 s, and the node then sends the last command
  again. So the boat flies on with constant commands.
- With silent radars the height follows the INS.
- No controller has a rule that lands the boat after a failure.

## 9. Questions for Denis

1. What do the flaps, rakes, yaws and engines of the POC do when the electrical power is lost?
2. May the Code go into marine-alexandria? The rule of the repository is that each threshold traces
   to a paper there.
3. After a stop of an engine, does the propeller turn freely or does the gear block it?

None stops the build of section 5.

## 10. Checks

- A held angle is equal to its start value in each step, with the first-order actuators and with
  the hydraulics. `low` and `high` end at the limit.
- A run with no failure: each record equal to that of the version before.
- `silent`: no sample of that sensor, the samples of the others equal. `frozen`: one value, new times.
- Reset: a failure of the user goes away, one of `Run.failures` comes back at its time.
- Each refusal of rule 10. The service, the topic and the chip.
- With one engine `off` the craft yaws toward the side of that engine (sign check).
