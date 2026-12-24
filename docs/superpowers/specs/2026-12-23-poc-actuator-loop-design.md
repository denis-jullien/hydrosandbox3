# The actuator loop of the POC hydraulics

Date: 2026-12-23. State: approved by Denis on 2026-12-23, with the MPC as the target of
the tuning (section 5). Two plans: the loop first (sections 4 and 6), then the MPC (section 5).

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
3. The MPC of FS2 flies the POC and uses the faster actuators (Denis, 2026-12-23): section 5.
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

This section is the design as approved. The loop that was built differs in some points: section 10, "As built".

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
- **Clip of the reference** (addition of 2026-12-23, after the bench): `ref` is first clipped to the travel of the rod, 0 to `stroke`.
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

## 5. The MPC uses the faster actuators (second plan)

Why the MPC and not `lqi`:

- The servo of pycontrol has a `rate_limit`, and the MPC takes it as a soft constraint of its plan
  (`components/servo.py`, `MpcSpec`). `lqi` has no such limit. The rakes need it: 11 to 15 deg/s calculated.
- The MPC plans 1 s ahead. It is the default strategy of the FS2 POC.

What stays true: the MPC model has the same assumed lag of 0.1 s, so it needs the loop of section 4 too. Its
limit is one fixed speed for each surface; it does not see a fall of the supply pressure.

What is there today: the weights of the MPC and of `lqi` are "first values" that no flight changed. The
fastest modes of the boat, heave and pitch, have time constants of 0.12 to 0.23 s, so an actuator
of 0.1 s is about as slow as the boat. The MPC has not flown the POC on the HS plant, and the node refuses it there:
`MpcStrategy` does not pass `interval`, and the node does not call `strategy.close()` (POC loop design,
section 3). Its solve time beside the plant is not measured.

The order:

1. The MPC flies the POC on the lag boat, then with the hydraulics, `T` = 0.1 s.
2. The MPC gets the speed limit of each surface: `v_max` of section 6.
3. The search on the MPC: `T` of 0.1, 0.07, 0.05 and 0.03 s, the period of 0.05 and 0.02 s (multiples of the plant
   step of 10 ms), and the weights of the commands and of the servo rates. First on the model of the MPC, with a real
   lag of 0.5 to 2 times the lag of the design; then the best two or three in flight. A setting that keeps the
   pump near its maximum is not better.
4. `lqi` gets new gains for the chosen `T`, no other tuning, and stays as the backup.

FS2 changes on `hs3-contract` only, and it is not pushed without the word of Denis. pycontrol does not
change. `SERVO_TAU` is also in the flap-rate part of the FS2 boat model (`rom.py:259`); the plan checks what
that use means before the number changes. The larger profit is probably in waves, and this project does
not measure it.

### Changes of 2026-12-23

These rows replace what the text above says.

| Section 5 says | Now | Why |
|---|---|---|
| Periods of 0.05 and 0.02 s | 0.05 s only | Denis, 2026-12-23: the solve time on the target is up to 0.05 s |
| No delay | Each MPC command comes one full period (0.05 s) late | The same fact. One full period is the worst case, and it does not change from step to step |
| Plant step of 10 ms | 12.5 ms, 4 steps in one period | `main` since 102d7a6f |
| Not there | A test with a weaker flap: 100, 80 and 65 % of the flap lift | Denis, 2026-12-23: the hinge gaps are open, and the section tables are for a sealed flap |
| Not there | New gains for the rake, and a yaw `kv` of 10 as an offer | Denis, 2026-12-23: the rake goes with the MPC work |

The method for the delay is in the corpus: predict the state at the time when the solution is ready, with the
commands that are already given, and solve from there (`diehl2024` section 15.4, "Delay compensation by
prediction"; `gruene2017` section 7.6).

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

## 8. Decisions (approved 2026-12-23)

1. The load correction with the set pressure (section 3, B), and not only two fixed gains.
2. The first-order reference with `T` = 0.1 s first, then the search of section 5 on the MPC.
3. "Calm" is below 0.05 deg rms for each command.

## 9. Sources

- Watton 2009, *Fundamentals of Fluid Power Control*, section 4.8, eq. 4.61 and 4.66: speed of a
  single-rod cylinder, extending and retracting, with a load.
- Rydberg 2008, *Feedbacks in Electro-Hydraulic Servo Systems*, section 2 (dynamic pressure feedback) and
  the controller with a feedforward gain `G_ff(s)`.
- No source: `T`, `V_min`, the corner of the low-pass, the limit of "calm". They are design choices or
  results of the bench tests.

## 10. Results

Date: 2026-12-23. The record is `docs/validation/poc_actuator_loop.md`. All values are for this model.

**As built.** This block takes the place of the equations of section 4. `A1` is the full bore, `A2` the rod side.

```
ref_speed  = clip((clip(ref, 0, stroke) - ref_shaped) / t_ref, -v_max, v_max)
ref_shaped = integral of ref_speed, from e0
speed_cmd  = kff ref_speed + kv (ref_shaped - x)
load_est   = LP(pA A1 - pB A2)                                  low-pass, corner w_load
v_ext_full = q_nom sqrt(max(ps_design A1 - pt_design A2 - load_est, n_min ps_design A2) / (dp_land (A1^3 + A2^3)))
v_ret_full = q_nom sqrt(max(ps_design A2 - pt_design A1 + load_est, n_min ps_design A2) / (dp_land (A1^3 + A2^3)))
v_full     = v_ext_full if speed_cmd >= 0, else v_ret_full
xv         = xv_max speed_cmd / v_full - kpf HP(pA - pB)        high-pass, corner w_dpf
```

The differences from section 4:

- The lower limit is on the net force in the root (`n_min ps_design A2`), and not on the speed (`V_min`).
- `kv` and `kpf` are not as before: the bench gave new values (table below).
- The feedforward has a gain `kff`, with the value 1.
- `ref_shaped` starts at `e0`, the rod at 0 deg, and not at the measured rod position. In the model the rod starts there too.
- Not all runs at 1 ms: the whole loop runs at the internal step of the model (50 us in the plant and on the bench), and only `xv` is held at 1 kHz. Then come the latency of 0.2 ms and the valve.

What this means for the firmware: `vessels/poc/hydraulics/README.md`, "For the M7".

Values found (first plan):

| Parameter | Flap | Rake | Yaw |
|---|---|---|---|
| `T`, s | 0.1 | 0.1 | 0.1 |
| `kv`, 1/s | 27 | 7 | 11 |
| `kpf`, m/Pa | 1e-12 | 3e-12 | 3e-12 |
| `v_max`, deg/s at 0 deg | 17.8 | 5.7 | 22.1 |
| Corner of the low-pass, Hz | 20 | 20 | 20 |
| Limit of the net force, in place of `V_min` (`n_min`) | 0.1 | 0.1 | 0.1 |

- **Goal 1 is met:** `lqi`, not changed, flies the POC with the hydraulics, and the commands are calm in each flight flown: straight flight, a height step, a speed step, and turns of 2 and 6 deg/s (calm water, 25 kt). The oscillation of today is lateral (roll and yaw), and only the turns move the boat in roll and yaw (roll up to 2.95 and 8.55 deg); they were flown in one direction and in lockstep. In straight flight the rms change in one period is 0.000033 deg or less (today up to 1.37 deg, limit 0.05), and it does not grow. The junction pressure is 249.6 bar (today 108, mean),
  the pump flow 2.98 l/min (today 25.6, mean).
- The oscillation came from the actuator loop of the FMU with `lqi`: only that loop changed. That its speed is the cause is supported, but not proved, because more than the speed changed.
- After the turns the 10 Hz part of the lateral mode decays with a time constant of 0.3 to 0.5 s, about as with the lags, and none stays. With today's loop it stays, and at 6 deg/s the boat falls to the water.
- After the start, from 0.0004 deg, the same mode decays with 2.8 s only. The cause is not known, and the margin of the mode was not measured. The search of a smaller `T` (section 5) must test the lateral mode, from rest and in a turn.
- Turn of 6 deg/s, start: turn rate to 90 % in 0.50 s and 1.09 deg overshoot in roll (lags 0.12 s and 0.71 deg). The rakes are on `v_max` for up to 27 % of the first 5 s.
- Height step of 0.2 m: 0.71 s to 90 % and 0.062 m overshoot (today 1.32 s and 0.099 m, lags 0.65 s and 0.044 m). The flap and the rake are at `v_max` in it; `lqi` does not know this limit.
- Real time, boat at trim only: 0 late steps in 60 s, slowest step 8.97 of 10 ms.
- Open: cycles near the ends of the travel of the rake and the yaw (record, section 3). The flights did not go there: lowest rake angle -2.69 deg, in the turn of 6 deg/s; but `lqi` commands the ends for a short time in that turn.

### Results of the MPC (second plan)

Date: 2026-12-24. The record is `docs/validation/poc_mpc.md`; the numbers in brackets are its sections. All values are for this model: calm water, 25 kt, the hydraulics with the rake gains `kv` 4 and `kpf` 1e-12, if not said otherwise. Each MPC command goes out one period (0.05 s) late.

**As built:** the rake has `kv` 4 and `kpf` 1e-12, in place of 7 and 3e-12 in the table above. Denis chose this pair on 2026-12-24, in place of 5 with 1.5e-12: no cycle at any angle on the bench, for 1.25 times the error at rest under load (4.1). In the five flights the two pairs give the same results (4.4). The weaker flap (but for two flights `hold`) and `servo_rate` 5 were flown with 5 and 1.5e-12 only. All else stays: `T` 0.1 s, the weights of the MPC, the gains of `lqi`.

| Step of section 5 | Result |
|---|---|
| 1. The MPC flies the lag boat, then the hydraulics | It passes the five flights on both, with 0 of 1301 plans refused in each (3.1, 4.4) |
| 2. It gets the speed limits | It asks for at most 1.05 times a limit; `lqi` for up to 17 times (4.4) |
| 3. The search | 36 settings on the model; today's stay. The search has no hydraulics and is no evidence of stability (5) |
| 4. New gains of `lqi` for the chosen `T` | Not necessary: `T` stays (6.9) |
| A weaker flap, 80 and 65 % | No new failure, one flight each; the limit was not found (6) |

| | `mpc` | `lqi` |
|---|---|---|
| Calm flights, of 5 | 5 | 4 (`speed` has a 10 Hz cycle of 0.0036 deg) |
| Height step of 0.2 m: 90 % after, s / overshoot, mm | 1.04 / 15.7 | 0.71 / 61.4 |
| Speed step of 2 kt: 90 % after, s / overshoot, m/s | 7.71 / 0.020 | 2.76 / 0.150 |
| Turn of 6 deg/s: turn rate, 90 % after, s / overshoot of the roll, deg | 1.44 / 0.43 (1.39 with the pair before: the start of the target, not the gain) | 0.50 / 1.08 |
| The same turn: lowest height in it / after it, mm | -24.6 / -49.7 | -12.4 / -14.4 |
| The same turn, steady: height error, mm / turn rate, deg/s | -4.5 / 6.129 | 0.0 / 5.983 |

- **Real time on this computer**, 60 s straight and 60 s with the turn: 0 late steps, 0 lost commands. Whole tick 17.8 ms (mean), 19.5 ms (99 %), 48.4 ms (largest) of 50 ms (2.2). These are of the rake pair 5 / 1.5e-12, before the clean-up below. The target computer was not measured.
- The largest value is one tick with a full garbage collection of Python, 32 ms. One `gc.collect()` before the flight takes it away for the 300 s flown; `gc.freeze()` makes a later full collection 0.3 ms long and not 27 (2.3). The two are now in `main` of the node (FS2 `d045e461`). With them and the rake pair of today, 300 s in real time have no full collection, a largest solve of 22.0 ms (before: 47.2) and a longest tick of 24.1 ms (before: 49.0), without two ticks that have no valid measured length. The first tick takes 45 to 51 ms after a reset with the same setpoint, and 70 to 81 ms in a new program, above the period: the solver starts in it, and the plant waits (2.3).
- **A fault after a reset of the plant is corrected** (FS2 `d2321a56` and `b23ef2cf`): `mpc` kept the target and the clock of the old flight. The flights here were made before; their second target came 0.15 to 0.2 s early. Flown again, the start dips with 80 and 65 % of the flap lift are 19.3 and 38.8 mm (before: 19.3 and 38.9) (1).
- **Open** (list in the summary of the record): `servo_rate` 5, the side force that the model lacks in a turn, yaw `kv` 10, `lqi` in `speed`, the time of the tick on the target, the "no command" text in fcs-webgui and in the desk, `mpc` as the default of a POC node, the flap lift that the open gaps cost, the MiniPOC with `lqi` and a weaker flap, the text of `kpf` in the rake sheet at the next export.
