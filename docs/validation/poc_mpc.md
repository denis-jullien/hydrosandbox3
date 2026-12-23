# The MPC of the POC on the HS plant

Design: `docs/superpowers/specs/2026-12-23-poc-actuator-loop-design.md`, section 5. Plan: `docs/superpowers/plans/2026-12-23-poc-mpc.md`, Task 3. Date: 2026-12-23.
This record has the solve time beside the plant and the first flights with the lag boat. The flights with the hydraulics are not in it.

## Summary

All is for the model of the boat in HS, in calm water, at 25 kt and a flight height of 1.0 m. The flight controls are six lags of 0.1 s (vessel `poc`).

- **The five flights pass the rule of the plan:** each ends in the air, each is calm, and the MPC accepted its plan in each of the 1301 steps of each flight. No weight was changed.
- **Solve time beside the plant, real time, on this computer:** mean 13.2 ms, 99 % 17.9 ms, largest 18.7 ms in straight flight. With a turn of 6 deg/s: 14.9, 18.1 and 19.1 ms. The period is 50 ms. The plant had no late step. **This is not the target computer.** The value for the target is 50 ms (Denis, 2026-12-23).
- **Each command acts from its tick on.** The plant used the new command in the first step after the tick, in 1200 of 1200 ticks.
- **Where the MPC is worse than `lqi`:** it is slower in each step (speed: 7.8 s to 90 %, `lqi` 2.8 s). In the turn it goes 49 mm below the set height (`lqi` 22 mm). It keeps a steady error in the turn: 4.4 mm too low, and 0.13 deg/s too fast.
- **Where it is better:** less overshoot, less pitch, and it stays at the speed limits of the hydraulics (at most 0.7 % above). `lqi` asks for up to 17 times these limits, and commands the rake and the yaw to their ends.
- The steady error in the turn comes from a side force that the model does not have. The observer has no sway axis, so it cannot find it (section 3.4).

## 1. What was flown

| Name | Sets | Plant |
|---|---|---|
| `hold` | none | lockstep, 65 s |
| `height` | height +0.2 m at 20 s | lockstep, 65 s |
| `speed` | speed +2 kt (1.0289 m/s) at 20 s | lockstep, 65 s |
| `kick` | turn rate 2 deg/s at 20 s, 0 at 21 s | lockstep, 65 s |
| `turn6` | turn rate 6 deg/s at 20 s, 0 at 40 s | lockstep, 65 s; two times with `mpc` |
| `rt` | none | real time, 60 s, `mpc` |
| `rt_turn6` | as `turn6` | real time, 60 s, `mpc` |

- `mpc`: period 0.05 s, 20 stages. Each command goes out one period (0.05 s) late, with a prediction of the state. The speed limits of the servos (17.8, 5.7 and 22.1 deg/s) are soft limits of the plan.
- `lqi`: not changed. Its command has no added delay, and it does not know the speed limits.
- Plant step 12.5 ms, 4 steps in one period, for the two strategies.
- The lag boat has no hydraulics, so it has no junction pressure and no pump flow. It also has no speed limit.
- Commits: HS `6d7e03ad`, FS2 `b85493e0`.

`<W>` is `~/claude-scratch/2026-12-23/poc-mpc`, `<S>` is `~/claude-scratch/2026-12-23/merge-origin/store`. One flight at a time, and no other work on the computer:

```
<W>/tmp/fly.sh poc mpc|lqi hold|height|speed|kick|turn6|rt - <S> <out folder>
pixi run -e ros python <W>/tmp/flight.py <out folder>/<flight> ...      # the numbers of the lockstep flights
pixi run -e ros python <W>/tmp/realtime.py <out folder>                 # the numbers of the real-time flight
```

`fly.sh` starts the gate `ros/scripts/vessel_loop_gate.py` and also keeps each step message and the actuator angles. `test_flight.py` checks `flight.py` on made-up flights with known numbers. The files are in `<W>/runs/`: `rt_mpc`, `rt_mpc_turn6`, `lag_mpc`, `lag_mpc_again`, `lag_lqi`, and the table `lag_table.txt`.

## 2. Solve time beside the plant

Computer: 24 threads, RTX 5060 Ti. Before `rt`: load average 0.11, GPU load 0 %, 1104 MiB of the GPU in use (the desktop, an editor, an idle search server). Before `rt_turn6`: load average 0.83, from the work just before it.

| Real time, 60 s, 1200 ticks after the first | `rt` | `rt_turn6` |
|---|---|---|
| Solve time with the prediction: mean / 99 % / largest, ms | 13.2 / 17.9 / 18.7 | 14.9 / 18.1 / 19.1 |
| Solve time without the prediction, ms | 7.9 / 10.8 / 11.4 | 8.7 / 10.9 / 12.3 |
| The prediction alone, ms | 5.2 / 7.3 / 7.5 | 6.2 / 7.6 / 8.1 |
| Plans not accepted | 0 | 0 |
| Steps that the observer skipped | 1 (the first) | 1 (the first) |
| Command after its true state, at the probe: mean / largest, ms | 0.45 / 1.74 | 0.43 / 3.09 |
| Ticks whose command acts in the first plant step after the tick | 1200 of 1200 | 1200 of 1200 |
| Late plant steps | 0 of 4858 | 0 of 4856 |
| Plant step: mean / slowest, ms (limit 12.5) | 5.39 / 6.00 | 5.49 / 5.98 |
| GPU memory of the plant | 808 MiB | 808 MiB |

- The solve time has the prediction, the observer, the solver and its checks. It does not have the update of the steady-state target and of the reference governor.
- The first command of the epoch came 35 and 37 ms after its state. The controller starts its solver in that tick. The plant waits for this command, so nothing is late.
- The prediction is about 40 % of the solve time. It is a CasADi function that is not compiled.
- **In lockstep, one tick is much longer.** In five of the six `mpc` flights the tick at 5.6 s took 43 to 46 ms. About 31 ms of it are in the phase `prepare`, which else takes below 1 ms. The largest time of the second `turn6` is 20.2 ms. The real-time flights do not have such a tick. The cause is not known. On a slower computer such a tick can be longer than the period.

## 3. The lag boat

### 3.1 The judgement

The rule: the flight ends in the air, `hold` is calm, and at most 1 % of the steps have no accepted plan. Calm: the rms change of each command in one period is below 0.05 deg, and it does not grow.

| `mpc` | In the air at 65 s | Largest rms change of a command in one period, deg | Grows | Plans not accepted | Judgement |
|---|---|---|---|---|---|
| `hold` | yes | 0.000027 (5 to 65 s) | no | 0 of 1301 | passes |
| `height` | yes | 0.000054 | no | 0 of 1301 | passes |
| `speed` | yes | 0.00018 | no | 0 of 1301 | passes |
| `kick` | yes | 0.000055 | no | 0 of 1301 | passes |
| `turn6` | yes | 0.000061 | no | 0 of 1301 | passes |

- For the flights with sets, the windows are 5 to 20 s, and from 10 s after each set on (not after the set at 20 s of `kick`).
- A growth counts only above 0.001 deg (a choice). Below it, the numbers are rounding and small corrections of the target.
- The gate gives "holds False" for `height`: the set height is outside its band. `lqi` gets the same.
- The rule passed, so the flight with `late=False` was not made.

### 3.2 `mpc` against `lqi`, at the same plant step

Bold is the worse value, where the difference has a meaning.

| | `mpc` | `lqi` |
|---|---|---|
| `hold`: largest rms change of a command, deg | 0.000027 | 0.00000086 |
| `hold`: largest height error in the first 5 s, mm | **3.6** | 0.001 |
| `hold`: largest height error after 5 s, mm | 0.27 | below 0.001 |
| `height`: 90 % of the step after, s | **1.08** | 0.65 |
| `height`: overshoot, mm | 17 | **44** |
| `height`: last time outside 5 % of the step, s | 1.86 | **2.73** |
| `height`: pitch, lowest to highest, deg | -0.04 to 0.34 | **-0.14 to 0.89** |
| `speed`: 90 % of the step after, s | **7.76** | 2.76 |
| `speed`: overshoot, m/s | 0.019 | **0.150** |
| `speed`: last time outside 5 % of the step, s | **8.65** | 7.84 |
| `speed`: height error, lowest to highest, mm | -2.7 to 0.0 | -2.1 to 0.6 |
| `kick`: largest roll, deg | 2.13 | 2.73 |
| `kick`: largest turn rate, deg/s (2 asked for 1 s) | 1.72 | 2.04 |
| `kick`: last time that the roll is above 5 % of its peak, s after the set at 20 s | 3.70 | 3.40 |
| `kick`: height error, lowest to highest, mm | **-3.7** to 0.5 | -1.1 to 1.7 |
| `turn6`: turn rate, 90 % after, start / end, s | **1.51 / 1.61** | 0.16 / 0.16 |
| `turn6`: overshoot of the turn rate, start / end, deg/s | 0.00 / 0.00 | **0.28 / 0.06** |
| `turn6`: roll, 90 % after, start / end, s | **1.38 / 1.39** | 0.84 / 0.89 |
| `turn6`: overshoot of the roll, start / end, deg | 0.45 / 0.41 | **0.71** / 0.45 |
| `turn6`: largest roll, deg | 7.41 | 8.17 |
| `turn6`: height error, lowest to highest, mm | **-49.0** to 4.6 | -21.8 to 4.8 |
| `turn6`: pitch, lowest to highest, deg | -0.21 to 0.14 | **-1.06** to 0.00 |
| `turn6`, steady (35 to 40 s): height error, mm | **-4.4** | 0.0 |
| `turn6`, steady: turn rate, deg/s (6.000 asked) | **6.129** | 5.984 |
| `turn6`, steady: roll / pitch, deg | 6.96 / -0.063 | 7.46 / -0.025 |

- The slow speed step: the reference of the speed is at its end 1.5 s after the set. The shaft command then stays at 25.0 to 25.2 rev/s and falls to its own steady reference of 24.4 rev/s, and the speed comes slowly after it. Inference: the weights hold the shaft near its reference. No weight was changed to test this.
- The 3.6 mm at the start: the observer of the MPC starts at zero and must first find the error of the model at the trim (1.27 kN in heave, -2.9 kN m in pitch). `lqi` starts from the command that flies.
- Overshoot and largest values of the MPC are with its delay of 0.05 s.
- On its own model the MPC had 4.7 % overshoot in the height step (Task 2). On the HS plant it has 8.6 %.

### 3.3 The surfaces

Port and starboard together, from 5 s on. The speed that a command asks for is (command - angle) / 0.1 s at the start of a period. "At the limit" is the time in periods where this is at or above 0.99 times the speed limit of the hydraulics (17.8, 5.7 and 22.1 deg/s; the larger side). "Asked" is the largest value over the limit. The lag boat does not have this limit, so above 1 is what the hydraulic boat could not follow. "Largest rate" is the mean over one plant step.

| | `mpc`: flap | rake | yaw | `lqi`: flap | rake | yaw |
|---|---|---|---|---|---|---|
| `height`: angle, deg | 1.09 to 3.69 | 0.40 to 1.44 | -0.01 to 0.01 | 1.03 to 6.37 | -1.06 to 2.41 | -0.06 to 0.06 |
| `height`: largest rate, deg/s | 16.8 | 3.7 | 0.06 | 121 | 33.6 | 0.96 |
| `height`: at the limit, s | 0.10 | 0 | 0 | 0.20 | 0.55 | 0 |
| `height`: asked, times the limit | 1.01 | 0.70 | 0.00 | 7.3 | 6.3 | 0.05 |
| `speed`: angle, deg | -0.17 to 1.23 | -0.07 to 0.44 | -0.09 to 0.09 | -0.29 to 1.22 | -0.14 to 0.90 | -0.22 to 0.22 |
| `kick`: angle, deg | 0.22 to 2.09 | -0.90 to 1.59 | -1.36 to 2.23 | -0.89 to 3.34 | -1.93 to 2.65 | -4.02 to 4.74 |
| `kick`: largest rate, deg/s | 5.4 | 5.4 | 20.8 | 33.9 | 39.8 | 126 |
| `kick`: at the limit, s | 0 | 0.45 | 0.05 | 0.15 | 0.40 | 0.15 |
| `kick`: asked, times the limit | 0.32 | 1.01 | 1.00 | 2.0 | 7.4 | 6.1 |
| `turn6`: angle, deg | -1.66 to 3.36 | -2.62 to 2.51 | -4.49 to 7.00 | -4.83 to 7.79 | -3.52 to 7.63 | -12.4 to 13.8 |
| `turn6`: largest rate, deg/s | 14.9 | 5.4 | 20.9 | 106 | 89.9 | 351 |
| `turn6`: at the limit, s | 0 | 1.10 | 0.60 | 0.65 | 1.35 | 0.35 |
| `turn6`: asked, times the limit | 0.89 | 1.01 | 1.01 | 6.3 | 16.8 | 16.9 |
| `turn6`: command at an end of the travel, s | 0 | 0 | 0 | 0.05 | 0.30 | 0.10 |

In the turn the MPC holds the rakes at their speed limit for about as long as `lqi`, but it does not ask for more. In `hold` no surface moves more than 0.007 deg after 5 s. In `speed` no rate is above 1.1 deg/s. No surface angle is at an end of its travel in any flight.

**The 10 Hz part of the lateral commands** (flap difference, rake difference, yaws together; largest of the three, largest in the 0.5 s after the time), deg:

| After the last set | 0 s | 1 s | 2 s | 3 s | 5 s | 10 s | 15 s |
|---|---|---|---|---|---|---|---|
| `kick`, `mpc` | 0.014 | 0.0000082 | 0.000045 | 0.000011 | 0.0000021 | 0.0000002 | 0.0000001 |
| `kick`, `lqi` | 0.0081 | 0.0000093 | 0.0000011 | 0.0000003 | 0.0000001 | 0.0000002 | 0.0000001 |
| `turn6`, `mpc` | 0.025 | 0.000085 | 0.00030 | 0.00030 | 0.00018 | 0.0000095 | 0.0000004 |
| `turn6`, `lqi` | 0.024 | 0.000060 | 0.0000008 | 0.0000004 | 0.0000004 | 0.0000002 | 0.0000002 |

- There is no 10 Hz oscillation that stays or grows. The first second has the move itself in it.
- The values of `lqi` fall with a time constant of 0.3 s (`turn6`) and 0.6 s (`kick`).
- The values of `mpc` do not fall evenly. About each second the MPC gets a new steady-state target, and each new target gives a small kink in the commands. The kinks become smaller with the slow end of the move. A fit gives 2.0 s (`kick`) and 2.1 s (`turn6`): this is the time of the slow end of the move, not of a 10 Hz mode. The decay time of a lateral mode at 10 Hz is not known for `mpc`.

### 3.4 The steady error in the turn

At 35 to 40 s of `turn6`, steady (standard deviation 0.002 mm and 0.00005 deg/s):

| | Asked | HS, `mpc` |
|---|---|---|
| Height | 0 | -4.36 mm |
| Turn rate | 6.000 deg/s | 6.129 deg/s |
| Sway at the controller point | 0 | 0.088 m/s |
| Roll | no set value | 6.964 deg |
| Pitch | 0 | -0.063 deg |

After the turn and in the straight flights there is no such error: height within 0.001 mm, roll and pitch within 0.00003 deg in the last 5 s.

**The forces of the model at the flown state.** HS is steady at 39.5 s, so the net force there is zero. The model with the estimate of its observer has a net force of -4.5 kN in sway (6 N in surge, 15 N in heave). So the model lacks a side force of 4.5 kN in this turn. The observer has no sway axis and cannot find it. In the straight flights this value is below 1 N.

**The test on the model.** The MPC flew its own model in the same turn, and the missing forces were added from 6 s after the start of the turn on (`<W>/task3/sway.py`, result `sway.txt`):

| Added to the model | Height error | Turn rate | Sway | Roll |
|---|---|---|---|---|
| Nothing | 0.00 mm | 6.000 deg/s | 0.000 m/s | 7.18 deg |
| All but sway | 0.00 mm | 6.000 deg/s | 0.000 m/s | 7.39 deg |
| Sway only | -4.06 mm | 6.123 deg/s | 0.077 m/s | 6.74 deg |
| All | -4.13 mm | 6.122 deg/s | 0.077 m/s | 6.96 deg |
| HS plant | -4.36 mm | 6.129 deg/s | 0.088 m/s | 6.96 deg |

So the sway force that the observer does not have gives almost all of the steady error. Two ways to remove it are a sway axis of the observer and a better side force in the model. This record does not choose one.

### 3.5 Two flights of `turn6`

Two `mpc` flights are not bit equal, because the target runs in a second thread. The largest difference at one time in the 65 s: height 0.003 mm, roll 0.0004 deg, pitch 0.00005 deg, turn rate 0.0004 deg/s; commands 0.009 deg (flap, rake), 0.002 deg (yaw) and 0.012 rev/s (shaft). The `turn6` numbers of section 3.2 are the same in the two flights to the digits given.

## 4. Limits

- The true state goes to the controller. There is no noise, no sea and no wind.
- One speed, one height and one direction of turn. The steps are those of section 1.
- The solve time is that of one computer with no other work.
- `lqi` and `mpc` are not compared at the same delay: only the `mpc` command is 0.05 s late.
- The lag boat has no hydraulics. That the plans keep the speed limits here does not show how the MPC flies the hydraulic boat.
