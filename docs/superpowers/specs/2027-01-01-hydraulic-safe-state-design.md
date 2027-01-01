# A hydraulic safe state for the POC

Date: 2027-01-01. State: **section 11 is the circuit of the build.** Sections 1 to 10 are the record of the
circuits before it; where they differ, section 11 is valid.

**The yaws are out of this design.** Denis, 2027-01-01: "yaw will have independent safety, so we can leave it out
for now". So V2 and R3 are not built, a yaw hard-over is not a case of the build, and the two parts stay below only
as a record of the trial (marked "yaw, not built"). The independent safety of the yaws is not known here.

## 1. Purpose

Denis, 2027-01-01: "find an hydrolics solution that ends up in known reasonable scenario for all hsc cases,
with the simplest schematic possible". The cases are those of the HSC Code (MSC.97(73)), annex 9, 4.3. The
measure is annex 3, table 1: 0.20 g for level 1, 0.35 g for level 2, measured horizontally.

**The safe state:** the two flaps go together to -9 deg (trailing edge up, less lift), the two rakes go to
-4 deg, and the engines stop. The yaws have their own safety (not in this design). The boat lands on its hulls.

## 2. Why this state

- **The water holds it.** The torque of each flap was toward less lift in each flight, from -9 kN m at a
  hard-over to more lift to -0.1 kN m when the boat is slow on its hulls. So no stored energy is necessary.
- The rake torque is mostly toward -4 deg, with short changes of sign. The check valve lets the rake move
  to -4 deg only, so it goes there in steps.
- **The yaw has no end position of its own.** Its torque pushes it outward up to 15 to 20 deg, and mostly back
  beyond that. So its own safety must hold it or stop it.
- One flap alone at -9 deg rolls the boat by up to 27 deg (`docs/validation/failures.md`). Two together
  change the roll by about 4 deg.

## 3. The circuit

```
pump, accumulator --[ V1 ]-- gallery --+--> inlet check (today) --> servo valve --> cylinder
                     |                 |                                              |
                     +-> tank          +<-- R1 <-- check C1 <-- flap: rod side -------+
                     (V1 off)          +<-- R2 <-- check C2 <-- rake: full-bore side -+

(yaw, not built)  yaw servo valve, return port --> R3 --[ V2 ]--> tank      (V2 off: closed)
```

| Part | Number | Function |
|---|---|---|
| V1, 3/2 valve with a spring | 1 | On: pump to the gallery. Off: gallery to the tank, pump and accumulator closed |
| (yaw, not built) V2, 2/2 valve with a spring | 1, for the two yaws | Off: closes their return. With the inlet check of today, the yaw cannot move |
| C1 + R1, C2 + R2: check valve and restrictor | 2 + 2 | Closed in normal flight. They open when the gallery has no pressure |
| (yaw, not built) R3, fixed orifice | 2 | Limits the speed of a yaw hard-over |

V1 is on one electrical safety circuit with the stop of the engines. Off is the safe state. Values of the bench: R1 1.5 mm,
R2 1.8 mm, R3 1.1 mm, V1 and V2 about 3 bar at 40 l/min and 100 rad/s. All are choices, no source.

**Why the servo valve does not matter.** With the valve closed or connected P to B, the oil of the flap leaves
through C1. With P to A it leaves through the servo valve. So its position with no power is not
necessary data. It was not found for the D636.

**The model of today does not do this.** When V1 alone is there, or the pressure is lost, the inlet
check valves keep the oil in: with the servo valves closed the flaps are at -1.9 deg after 2.8 s, and with the
loop alive they do not move.

## 4. Alternatives

| | Circuit | For | Against |
|---|---|---|---|
| **A (proposed)** | Section 3 | 1 solenoid valve for the flaps and the rakes, works with a stuck servo valve | The boat lands: no flight goes on after it |
| B | A bypass valve on each cylinder | Known from aircraft | 4 solenoid valves that must open together; a flap that opens alone rolls the boat |
| C | All rods locked | Nothing moves | A hard-over stays; a hold with no control is not a landing: a foil came out of the water after 4 s in the sea with the last commands held |
| D | Springs or an accumulator for each flap | Independent of the water | More parts, and the water already does it |

## 5. Bench (Hopsan, scratch copy)

Load against angle from the flights. Time from V1 off to 0.3 deg before the end.

| Case | Flap | Rake |
|---|---|---|
| Servo valves closed, flight load | 0.55 s | 0.98 s |
| All P to A | 0.17 s | 1.02 s |
| All P to B | 0.58 s | 0.52 s |
| Closed, smallest load of the first 4 s (1.4 and 1.7 kN m) | 1.12 s | 1.92 s |
| Flap hard over to more lift for 0.2 s (it gets to +8.2 deg) | 0.87 s, the other 0.57 s | 1.02 s |
| Yaw stuck open, either way, load to 3 kN m | the yaw stops in 0.1 s and holds to 0.1 deg for 2.6 s | |
| Load of a rake the wrong way, 2.8 kN m | | stays where it is |

- **Normal control:** a 4 deg step of a flap and a 2 deg step of a rake change by 0.01 deg at most. A yaw step of
  5 deg is up to 0.33 deg late because of R3; a 20 deg step takes about 0.1 s more.
- A make-up check valve from the tank to the other chamber changes the times by 0.06 s at most. It is left out.
- An opened servo valve moves a yaw by 10 deg in 0.2 s without R3, and by 5 to 6.5 deg with it.

## 6. Flights

HS, 25 kt, 30 t, straight, in the 8 deg/s turn, and in the 1 m sea. The rods follow the motions of the bench.
V1 goes off 0.2 s after a hard-over (choice), and at once for a loss of power. Engines off with V1.

| Failure | Largest horizontal acceleration | Hull touch after |
|---|---|---|
| Loss of power | 0.20 g | 0.7 to 1.0 s |
| One flap hard over to more lift | 0.23 g | 0.8 to 1.5 s |
| One flap hard over to less lift | 0.19 g | 0.6 to 0.9 s |
| One rake hard over high | 0.21 g | 0.7 to 0.9 s |
| One yaw hard over, R3 and V2 | **0.32 g** | 0.8 to 1.2 s |
| the same, V2 and no R3 | 0.43 g | |
| the same, R3 and no V2 | 0.47 g | |
| the same, none of the two | 0.53 g | |

One flight (turn, yaw hard over, R3 and no V2) has 0.62 g in one step: the error of the solver of
`docs/validation/failures.md`, section 5. It is not counted.

So both yaw parts are necessary for level 2, or another safety that holds a yaw as well (V2 stopped it after 0.1 s).
This is a requirement for the independent safety of the yaws: in the trial, a yaw that stays within about 12 deg is
in level 2, and one that goes to 20 deg is not. In the flights with V2 the yaw stopped after 0.05 s.

## 7. The cases of annex 9, 4.3

| Case | End |
|---|---|
| .1 total loss of propulsion | the controller flies until the boat is slow, then the hulls touch. No safe state necessary |
| .3, .4 one engine held or full | the boat flies on; the pilot decides |
| .5, .7 one control does not move | the boat flies on with the others. **Do not use the safe state with a jammed flap**: the other flap would go alone. The landing with a jam was not flown |
| .6, .8 full deflection of one flap or rake | safe state by the monitor. A yaw: its own safety |
| .9 total loss of electrical power | safe state with no monitor. The engines must stop or idle by their own circuit |
| loss of hydraulic pressure | the flaps and rakes go to their ends when the gallery is below the pressure of the load (about 117 bar at the trim). Not on the bench. A pressure switch opens the safety circuit |
| no or frozen INS | the hydraulics do not see it: the monitor must |

## 8. Limits and questions

- **The monitor is not designed.** It must find a hard-over in 0.2 s and not confuse it with a jam. Later is worse.
- **Return port (yaw, not built).** With R3 and V2 the return port of a yaw servo valve sees about 100 bar in a 5 deg step and up
  to 270 bar when it is stuck. The limit of the D636 for that port must be checked. If it is too low, R3 goes to
  another place.
- **Hidden failure.** V1 that does not open to the tank is not seen in flight: a test before each departure.
- A burst line, two failures, a jam and a failure together, and the slam load on the structure were not
  studied. The hull meets the water at about 13 m/s and sinks at 1 to 1.8 m/s.
- One speed, one sea, one seed, `lqi`. Line lengths, masses and the accumulator are placeholders. The flap
  tables have a stated uncertainty of 15 %. The gap of the flap is not known.
- The flights use the motions of the bench and not the two models together. The yaw load depends on the
  motion; the bench has one curve for calm water and one for the sea.

## 9. The build, after an approval

1. The sheets get V1, C1, C2, R1, R2 and the inputs of the failures; new export of the FMU, and its checks.
2. The plant gets the failures: safety valve to the tank, a servo valve of a flap or a rake stuck open, pump off.
3. The flights of section 6 (with no yaw case) again with the two models together, for `lqi` and `mpc`; record in
   `docs/validation/`.

Files of this trial: `~/claude-scratch/2027-01-01/safe-state/bench/` (`bench.py`, `cases.py`, `yaw5.py`,
`fly2.py`, `runs/`, `fl/`) and `~/claude-scratch/2027-01-01/flaps-low/`.

## 10. Addition, 2027-01-01: the yaws lock

Denis, after the first flights of the build: "the target is mpc, don't care about lqi results for this, lock yaw only for
now". And a way to steer by hand after the lock: the hand pump, for when the boat is slow on its hulls.

**Why.** With the two models together, the yaws became loose when the gallery had no pressure. A loose yaw has no end
position, and the plant gives it a false oscillation: the load changes one time in a step of 12.5 ms and the free rod
moves in it. At 6.25 ms it was not smaller.

```
yaw servo valve A, B --[ lock valve ]-- cylinder (each port)     pilot of the two locks: the gallery
                 T --[ restrictor 1.1 mm ]--> tank
hand pump --[ lever valve, leak-tight, closed ]-- between the lock valves and the cylinder   (not in the model)
```

V1 stays the only solenoid valve. This replaces V2 and R3 of section 3.

**The lock must be of the not vented type.** It opens when `phi (pX - pA) > pB - pA + pf` (X pilot, A the side of the
servo valve, B the cylinder). With a vented one, the 100 bar that the flowing oil makes on the side A keeps it open.
The balance of the vented type is in the Simscape reference of a pilot-operated check valve (`pA + phi pX - pB`).
That back pressure adds to the pilot pressure of a not vented one is in the Danfoss catalog of these valves. The
corpus (Watton 2009, 1.5) has the function and no equation.

**Bench** (stuck for 0.2 s, then V1; loads of calm water, of the sea, and 3 kN m outward):

| | Yaw when it stops | Return port |
|---|---|---|
| Lock only | 8 to 13 deg | 48 bar |
| Lock and restrictor | 4 to 7 deg | 233 bar |
| Lock and a restrictor in the inlet | 4 to 13 deg | 48 bar |

The yaw stops in 0.05 s and moves by about 0.1 deg in the next 2.7 s. A 5 deg step is up to 0.3 deg late with the
return restrictor; with the lock only it does not change.

**Flights with the motions of the bench, `mpc`**, one yaw stuck for 0.2 s, 8 flights each: 0.41 g at most with the lock only
(the inner yaw in the turn), 0.28 g with the restrictor. So the restrictor is necessary for level 2.

**The hand pump.** 55 to 65 cm3 for 10 deg of one yaw, about 100 bar at 3 kN m (the cylinder 44/19, lever 0.25 m). It
works with no electrical power, no pressure and a stuck servo valve. It is not for flight. It was not modelled.

## 11. The circuit of the build, 2027-01-01: the enable of the servo valves

Denis, 2027-01-01: "so the safety controller could just deactivate the d636 valve ?", "i would do without jammed spool
protection for our first fmea", "not ordered yet, so we are free", "would keep 10l for rakes". So V1, the check valves and
restrictors of the flaps and the rakes, and the lock valves of the yaws are not in the circuit. Each valve is ordered with a
spring position that is safe.

**Source of the valve data:** Moog, "D636/D637 series" catalogue, March 2010, ordering code. Position 6 is the spool
position without electrical supply: M, middle; F, P to B and A to T; D, P to A and B to T; F and D about 10 % open.

| Valve | Nominal flow | Code | Without the enable |
|---|---|---|---|
| 2 flaps | 20 l/min | D | -9 deg, trailing edge up, less lift |
| 2 rakes | 10 l/min | F | -4 deg |
| 2 yaws | 10 l/min | M | stays, slow drift |

The return restrictor of each yaw (1.1 mm, section 10) stays, with the leakage port Y of these valves to the tank.

**What the safety controller does.** One enable wire for each valve. It does not use the CANopen bus. It reads its own
angle sensors and the supply pressure, and it can stop the engines. The cut of the 24 V supply of the valves is the backup.

| What it finds | What it does |
|---|---|
| A flap or a rake does not follow | The four lift valves off, engines off. The yaws steer |
| A yaw does not follow | That yaw valve off. The flight goes on |
| Supply pressure below 200 bar | The six valves off, engines off |
| No electrical power | The same, with no action |

0.2 s for the detection and 200 bar are choices. 200 bar is the pre-charge of the accumulator in the model (a placeholder).
At that pressure the accumulator is almost empty, so a yaw with an active valve cannot hold its angle.

**Bench** (the FMU, loads of the trim):

- The flaps are at -9 deg after 1.3 s with the pump, and after 1.4 s with an empty accumulator. The water moves them.
- The rakes are at -4 deg after about 3 s with the pump and 6.5 s without it.
- A yaw drifts by 0.06 to 0.1 deg/s, and by 0.3 deg/s with 3 kN m.
- A flap driven to more lift for 0.2 s goes to 8.4 deg and is at -9 deg after 2.4 s. A yaw in the same case stops at 5 deg.
- With no pressure and no reaction, the flaps move by 0.7 deg in one minute. So the boat flies with no control and the
  crew does not see it at once: the action on the pressure is necessary.

- **With no pressure the yaws do not stay held (open).** The supply pressure keeps the two chambers of a yaw full through the
  leakage of its valve. With no pressure they empty, and the yaw gets a free play. Bench, a load that changes its sign
  one time a second: after 8 s, -0.6 to 1.0 deg with 1 kN m and -1.5 to 2.2 deg with 3 kN m; with pressure and
  3 kN m it stays between 0 and 0.7 deg. Flights, pump off and the six valves off below 200 bar, `mpc`: 0.20 g
  straight; in the turn and in the 1 m sea the yaws hold for about 4 s, then they go loose, up to 35 deg, with 1.4 and 1.5 g
  while the boat is still above 7.7 m/s. A part of this motion can be the false oscillation of section 10. So the circuit
  is not sufficient for a loss of the oil pressure.
- **Cost of the yaw restrictor.** From the end of its travel at 35 deg a yaw is back at 0 deg (0.1 deg) after 1.97 s; the shaped
  reference alone takes 1.70 s. From -35 deg it is 1.71 s. Two cases of
  `tests/vessels/test_poc_actuator_loop.py::test_the_rod_comes_back_from_a_reference_outside_the_travel` (yaw) fail for this
  reason. Their limit is not changed: Denis decides.

**To confirm with Moog before the order:** the enable version (proposal: L, motor without current, spool position on pin 11;
it needs the 11-pole connector) together with CANopen and these spring positions; that the valve does not start again by
itself when the enable comes back; the time of the spring to its position.

**Open items for the FMEA:** a jammed spool (one flap to less lift: hull touch after 0.9 to 1.8 s and up to 27 deg of roll,
`docs/validation/failures.md`); a broken hose of a yaw (the yaw is loose, so the valve should be on the cylinder); a wrong
angle sensor of the safety controller.

**The hand pump** of section 10 stays in the design, with its lever valve at the yaw cylinders. It is not in the model.
