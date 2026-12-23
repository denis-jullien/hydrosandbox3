# The actuator loop of the POC hydraulics

Date: 2026-12-23. State: waits for the approval of Denis.

Names: HS is this repository. FS2 is fcs-sandbox2, branch `hs3-contract`. "The sheets" are the
Hopsan files of `vessels/poc/hydraulics/models/`. "The FMU" is the model exported from them. The M7
is the processor on the boat that will run this loop.

## 1. Intent

Each actuator gets a loop that can run on the M7, with two additions to the loop of today: a
feedforward of the speed, and a valve gain for each direction of motion. The response of the actuator
to a command is then a number that we choose. The `lqi` controller is designed on the same number.

Why: `lqi` assumes a lag of 0.1 s. The sheets follow small steps in 11 to 34 ms, and the loop of `lqi`
oscillates (`docs/validation/poc_hydraulics.md`, section 1).

Goals:

1. The POC flies at 25 kt and 1.0 m with `lqi` and the hydraulics, and the commands are calm.
2. The rod follows its shaped reference in the two directions, with the loads of the flight.
3. `lqi` is tuned to use the faster actuators (Denis, 2026-12-23): section 5.
4. The loop uses only signals that the M7 has: the rod position and the pressures pA and pB at the
   valve ports. There is no supply or return pressure sensor (Denis, 2026-12-23).

Not in this project: the loop as M7 code outside the FMU (it needs an exchange of 1 ms, and the
slowest step is 9.0 of 10 ms today), a sea, faults, new values for the placeholders of the sheets.

A failure, even if the flights pass: a loop that uses a signal that the M7 does not have; a value of
the model reported as a property of the boat; a calm flight judged from the height and the pitch only.

## 2. Facts

- The loop of today, at 1 kHz with a latency of 0.2 ms: `xv = kp (ref - x) - kpf HP(pA - pB)`. `kv`
  is 70 1/s (flap) and 60 1/s (rake, yaw). HP is a high-pass of 2 Hz. It gives damping only (dynamic
  pressure feedback; Rydberg 2008, section 2).
- `kp` uses the mean of the two piston areas, no load, 250 bar.
- `lqi` sends a new command each 50 ms, as a step.
- Lag boats without the FMU: 0.1 s and 0.05 s are calm, 0.02 s loses the boat.
- The steady speed of a single-rod cylinder for a valve opening `s` (0 to 1) is in Watton 2009,
  eq. 4.61 (extend) and 4.66 (retract). With the rated flow of the sheets, the return pressure `pt`
  added to the force balance, and `F` positive when it retracts:

```
v_ext = s q_nom sqrt((ps A1 - pt A2 - F) / (dp_land (A1^3 + A2^3)))
v_ret = s q_nom sqrt((ps A2 - pt A1 + F) / (dp_land (A1^3 + A2^3)))
```

Speeds at full opening from these equations, with `ps` 250 bar and `pt` 4 bar. They have no line
drops. They are calculated, not measured. Loads: the trim loads of the record, 6239, 4310 and 90 N m.

| Surface | No load, extend / retract, deg/s | Load moves with the rod / against it, deg/s |
|---|---|---|
| Flap | 64.8 / 60.8 | 77 (extend) / 44 (retract) |
| Rake | 13.7 / 12.3 | 14.5 or 13.2 / 12.9 or 11.4 (the two load directions) |
| Yaw | 53.8 / 48.3 | about the same |

So the piston areas give 6 % (flap) and 11 % (rake, yaw). The load gives much more on the flap.

## 3. Approaches

The gain for each direction:

| | What | For | Against |
|---|---|---|---|
| A | A fixed gain for each direction, from the areas | No pressure needed | Corrects 6 %; the flap at trim has 77 against 44 deg/s |
| B (recommended) | The equations above, with `F` from pA and pB, and the set pressure for `ps` | Corrects area and load; uses only the sensors of the boat | Wrong when the supply pressure falls: the real speed is then lower than calculated |
| C | The flow through the return land, from the pressure of that chamber | Sees a fall of the supply | Between motions the pressure at rest does not give the pressure in motion |

With B, the position loop corrects what the equations do not know.

The shape of the reference:

| | What | For | Against |
|---|---|---|---|
| A | A second-order filter (my first proposal) | No jump of the speed | Six more states in the model of `lqi` |
| B (recommended) | A first-order lag with time `T` and a speed limit | It is the model that FS2 has already; only one number to share | The speed jumps at each command; the valve needs some milliseconds to follow |

## 4. Design

At each tick of 1 ms, for each actuator, on the M7:

```
v_r  = clip((ref - x_r) / T, -v_max, +v_max)       speed of the shaped reference
x_r  = x_r + v_r dt                                shaped reference
v_c  = v_r + kv (x_r - x)                          speed that the valve must give
F_e  = LP(pA A1 - pB A2)                           load estimate, low-pass
V    = v_ext/s or v_ret/s with F_e, by the sign of v_c; not less than V_min
s    = v_c / V - (kpf / xv_max) HP(pA - pB)        valve opening
```

- **Feedforward** is the term `v_r`. The reference filter gives it, so nothing is differentiated.
- **No integral term.** So there is no wind-up when the valve is fully open. A steady error from the
  leakage stays; the tests measure it.
- **The pressure damping stays** as it is, with its gain.
- **`V_min`** prevents a division by a small number when the load is near the stall load.
- **Start:** `x_r` starts at the rod position. The inputs of the FMU are set before its initialisation,
  as today.
- **Where:** in the three actuator sheets, with standard Hopsan blocks. `T`, `v_max`, `kv`, `kpf` and
  the corner of the low-pass are named sheet parameters. `scaffold.py` gets the same change, because it
  generates the sheets. The FMU keeps its inputs and outputs, so the plant code does not change.

Values:

| Parameter | First value | Reason |
|---|---|---|
| `T` | 0.1 s | The value that `lqi` has now. FS2 does not change, so the flight changes only the hydraulics and tests the cause of the oscillation |
| `kv`, `kpf` | As today | Tuned again only if the bench tests of section 6 fail |
| `v_max` | From the bench tests | See below |
| Corner of the low-pass, `V_min` | From the bench tests | No source |

`v_max` must be a speed that the actuator can hold at the loads of the flight when all six move. The
rake shows the need: a step of 2 deg with `T` = 0.1 s asks for 20 deg/s, and the calculated maximum is
11 to 15 deg/s. `lqi` does not know this limit; that is the later step of a rate limit in the controller.

## 5. Tuning of `lqi` for faster actuators

What is there today (FS2 `poc/control.py`):

- The gains are computed from the model with `SERVO_TAU` = 0.1 s and a period of 0.05 s. The model has the
  servo angle as a state, so another `T` gives other gains with no other change.
- The weights are "first values". No flight changed them.
- The fastest modes of the boat, heave and pitch, have time constants of 0.12 to 0.23 s. So an actuator of
  0.1 s is about as slow as the boat, and a faster one can help.
- The period of 0.05 s limits the gain: with `T` much below it, the wait for the next command is the
  longest delay. So the period is in the search too.

The search, in this order:

1. **Base:** `T` = 0.1 s, `lqi` not changed. It must be calm before the search starts.
2. **On the linear model** (no flight): `T` of 0.1, 0.07, 0.05 and 0.03 s; period of 0.05 and 0.02 s (multiples
   of the plant step of 10 ms); and one factor on the weights of the commands, from today's value to
   less costly commands. For each: the height step, the response to a vertical force, the largest actuator speed,
   and the stability when the real lag is 0.5 to 2 times the lag of the design.
3. **Drop** each setting that asks for more than `v_max`, or that loses the stability in that range.
4. **In flight:** the best two or three, with the hydraulics, and the runs of section 6. The oil flow counts:
   a setting that keeps the pump near its maximum is not better.

The result is one setting and a table that shows what each step gave. FS2 changes on
`hs3-contract` only, and it is not pushed without the word of Denis. pycontrol does not change.
`SERVO_TAU` is also in the flap-rate part of the FS2 boat model (`rom.py:259`); the plan checks what that use
means before the number changes.

The calm-water runs show the step and the effort. The larger profit is probably in waves, and this
project does not measure it.

## 6. Tests

**On the bench** (the FMU alone, 1 ms exchange), each surface, two directions, no load, the trim load
and the loads of the margin study:

1. Small steps (0.1, 0.5 and 2 deg): the time to 63 % is compared with `T`, extend and retract
   compared with each other.
2. A ramp below `v_max`: the following error with and without the feedforward.
3. All six in motion at the same time: gives `v_max`.
4. Load step with a constant reference: the largest error and the steady error.
5. Hold with constant loads for 5 s: the size of the oscillation, against 0.022 deg at 82 Hz for the rakes
   today.
6. Supply at 150 bar with the calculation at 250 bar: the loop stays stable.

**In flight** (the gate runs of the record): lockstep, real time, height step +0.2 m, speed step +2 kt.
The measures of section 1 of the record are made again: the rms change of the commands in one period,
the junction pressure and the pump flow. The commands of the lag flight change by 0.000001 deg, but the
real hydraulics have their own small motion, so a zero is not expected. **Calm** means: rms change of
each command below 0.05 deg in one period, and no growth between 5 s and 65 s. The number 0.05 is my
choice; it is about 2 times the oscillation of the rakes.

The lag flights must stay bit equal. `check.py` and `validate_fmu.py` run after the export, and the
reference of `check.py` is updated because the response changes on purpose. The whole tiers run one
time, at the end.

## 7. Limits

- The areas, the valve data and the levers come from the design review and the catalog. The line
  lengths, the masses, the accumulator and the pump regulator are placeholders. So the tuned gains are
  for this model, and need a step test on the real cylinders.
- `pt` = 4 bar is the value of the sheets. No sensor measures it.
- pA and pB are at the valve, not in the cylinder. During fast motion the pressure drop of the lines
  goes into `F_e`.
- The sheets have no noise and no resolution for the position and the pressures.
- If the supply pressure falls much, the rod does not follow its shaped reference. Without a supply
  sensor the M7 sees this only as a position error.

## 8. Decisions for Denis

1. The load correction with the set pressure (section 3, B), and not only two fixed gains.
2. The first-order reference with `T` = 0.1 s first, then the search of section 5 (`T`, period, weight of the commands).
3. "Calm" is below 0.05 deg rms for each command.

## 9. Sources

- Watton 2009, *Fundamentals of Fluid Power Control*, section 4.8, eq. 4.61 and 4.66: speed of a
  single-rod cylinder, extending and retracting, with a load.
- Rydberg 2008, *Feedbacks in Electro-Hydraulic Servo Systems*, section 2 (dynamic pressure feedback) and
  the controller with a feedforward gain `G_ff(s)`.
- No source: `T`, `V_min`, the corner of the low-pass, the limit of "calm". They are design choices or
  results of the bench tests.
