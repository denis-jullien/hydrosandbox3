# The MPC of the POC on the HS plant

Design: `docs/superpowers/specs/2026-12-23-poc-actuator-loop-design.md`, sections 5 and 10. Plan: `docs/superpowers/plans/2026-12-23-poc-mpc.md`, Tasks 3 to 9. Dates: 2026-12-23 (lag boat), 2026-12-24 (all else). Numbers in brackets are sections.

## Summary

`mpc` flies the POC on the HS plant with the hydraulics, in lockstep and in real time: calm water, 25 kt, 1.0 m, each command one period (0.05 s) late. Against `lqi`, on the hydraulics with the rake gains of today, `kv` 4 and `kpf` 1e-12 (4.4):

| | `mpc` | `lqi` |
|---|---|---|
| **Better:** calm flights, of 5 | 5, no plan refused | 4 (10 Hz cycle in `speed`) |
| Overshoot: height step, mm / speed step, m/s | 16 / 0.02 | 61 / 0.15 |
| Largest pitch: height step / turn of 6 deg/s, deg | 0.34 / 0.21 | 1.19 / 0.74 |
| Largest speed asked of a surface, times its limit | 1.05 | 17 |
| **Worse:** 90 % of the height / speed / turn step, s | 1.04 / 7.7 / 1.44 | 0.71 / 2.8 / 0.50 |
| Lowest height in the turn / after it / in `kick`, mm | -25 / -50 / -3.8 | -12 / -14 / -0.9 |
| Largest pitch: `speed` / `kick`, deg | 0.15 / 0.05 | 0.04 / 0.01 |
| Error in the steady turn, mm / deg/s; in `hold`, mm | -4.5 / +0.13; -0.15 | 0.0 / -0.02; 0.00 |

On the lag boat all five flights of both are calm (3).

- **Real time on this computer** (2): no late plant step and no lost command. The solve takes 16.7 ms (mean); its largest value is 22.3 ms in the two plain flights and 47.2 ms in the flights with a clock in the node. The whole tick takes 17.8 ms (mean), 48.4 ms (largest) of 50 ms. In lockstep one solve was above the period: 51.0 ms, with 65 % of the flap lift, before the clean-up (6.6).
  These numbers are of the rake pair `kv` 5, `kpf` 1.5e-12, before the clean-up below. With the pair of today and the clean-up, 300 s: solve 16.8 ms (mean), 22.0 ms (largest), no late plant step, no lost command (2.3).
- **The long tick** was a full garbage collection of Python, 32 ms. The controller program now cleans up one time before the flight (FS2 `d045e461`): no full collection in 300 s, longest tick 24.1 and not 49.0 ms. Two ticks, at 158.80 and 158.85 s, are left out of the 24.1: they have no valid measured length (2.3).
- **The first tick is longer than the period in a new program:** 70 to 81 ms, with the start of the solver and the first target. After a reset with the same setpoint it takes 45 to 51 ms. The HS plant waits for the first command. After the worst first tick about 36 to 41 ms of the next 50 are used, so on a slower computer the second command can be late (2.3).
- **Settings:** the rake has the chosen gains, `kv` 4 and `kpf` 1e-12 (Denis, 2026-12-24): no cycle at any angle on the bench. The margin of `kv` is 1.88 to 2.00 on the full travel. That of `kpf` is 2.5 to 3.0 from -3.6 deg up, but only 1.0 to 1.5 with the end at -4.0 deg (4.1). In flight they are as good as `kv` 5 with `kpf` 1.5e-12, and `lqi` in `speed` has the same cycle (4.4). Measured with the old pair 5 / 1.5e-12 only: the real-time flights of 2.1 and 2.2, `servo_rate` 5 (5.4) and the weaker flap (6), but for two flights `hold` (1). The search (5) has no hydraulics. The weights and the lag of the MPC stay after a search of 36 settings (5), so `lqi` keeps its gains.
- **Weaker flap**, 80 and 65 % of the lift: no new failure, one flight each, limit not found. `mpc` starts 19 and 39 mm low; `lqi` is given the steady command, so this does not compare them. Drag, `cm` and hinge moment stay those of a sealed flap (6).

### Open points for Denis

1. `servo_rate` 5 (now 10): 38 and not 50 mm low after the turn, but 21 % more mean height error (5.4). Flown in waves and with a push on 2026-12-25: better in 2 of 4 cases, worse in 1; keep 10 (`poc_mpc_sea.md` 2.4).
2. The side force of 4.5 kN that the model lacks in the turn: a sway axis of the observer, or a better model (3.4).
3. Yaw `kv` 10 (now 11): more margin, step time 0.5 ms below its limit (4.2).
4. `lqi` in `speed` is not calm on the hydraulics; cause not proved (4.4, 6.5).
5. The time of the tick on the target computer: not measured. The limit is 50 ms.
6. When a solve raises an error after the late command of its tick went out, fcs-webgui and the desk of this repository show "no command" for that tick, which is false. It did not occur in the real-time flights (2.1).
7. A POC node with no `strategy:=` flies `mpc` (1).
8. The flap lift that the open gaps cost: about 0.89 by extrapolation, +-10 %; not measured (6.1).
9. The MiniPOC with `lqi` and a weaker flap: not flown (6.7).
10. At the next export of the FMU: the text of `kpf` in the rake sheet must also name the cycle at -4.0 deg with 1.5e-12. An edit now breaks the hash of the FMU; the README of the sheets has it.

Decided and done on 2026-12-24: the rake pair, `kv` 4 with `kpf` 1e-12 (4.1, 4.4), and the clean-up in `main` of the controller program (2.3).

A fault found in the review of the branch: after a reset of the plant `mpc` kept the target and the clock of the old flight. Corrected in FS2 `d2321a56` and `b23ef2cf`. All `mpc` flights of this record but the four check flights were made before. Their first target was right; the second came 0.15 to 0.2 s early. Flown again, the start dips with the weaker flap are the same within 0.1 mm (1).

## 1. What was flown

| Name | Sets | Plant |
|---|---|---|
| `hold` | none | lockstep, 65 s |
| `height` | height +0.2 m at 20 s | lockstep, 65 s |
| `speed` | speed +2 kt (1.0289 m/s) at 20 s | lockstep, 65 s |
| `kick` | turn rate 2 deg/s at 20 s, 0 at 21 s | lockstep, 65 s |
| `turn6` | turn rate 6 deg/s at 20 s, 0 at 40 s | lockstep, 65 s; two times with `mpc` |
| `rt` | none | real time, 60 s, `mpc`, on the two vessels |
| `rt_turn6` | as `turn6` | real time, 60 s, `mpc`, on the two vessels |

- `mpc`: period 0.05 s, 20 stages. Each command goes out one period (0.05 s) late, with a prediction of the state. The speed limits of the servos (17.8, 5.7 and 22.1 deg/s) are soft limits of the plan.
- A POC node that is started with no `strategy:=` flies `mpc`, the default of its composition.
- `lqi`: not changed. Its command has no added delay, and it does not know the speed limits. That this branch gives the same bits as before was shown for one step of the strategy, from two states (the trim and one away from it), and not for a flight.
- Plant step 12.5 ms, 4 steps in one period, for the two strategies.
- **The reset, a fault that is corrected.** `MpcStrategy.start` (FS2 `compositions/strategies.py`) did not clear the target of the steady state, nor the clock that says when the next one is due. So a new flight in the same program began with the target of the old one, for up to 1 s. Calculated in the review, not flown: a flap target of 1.85 deg and not 1.15 after a flight with 65 % of the flap lift. FS2 `d2321a56` makes a new target driver at each start. `b23ef2cf` keeps the first target for a start with the same setpoint and the same parameters, so such a start does not solve it again. `c262048e` corrects the README of the FS2 nodes.
  - **What it did to the flights here.** The gate resets the plant one time before each flight, after 0.06 s (lockstep) or 0.15 s (real time) at the same setpoint. 56 recordings of `mpc` were made with the fault: 40 in lockstep, 14 in real time, and 2 trials that this record does not use. The first target of each was the right one. The second target came early, by 3 ticks (0.15 s) in the flights compared below, and by 3 or 4 ticks in all, as the clock of the old flight went on. The sets come at 20 s.
  - **Flown again with the correction**, FS2 `b23ef2cf`, `hold`, the rake pair 4 / 1e-12:

    | Flap lift | Rake pair of the old flight | Lowest height at the start, old / corrected, mm | Last time more than 1 mm off, old / corrected, s | Second target at tick, old / corrected | Largest difference of a surface command, first 90 ticks, deg |
    |---|---|---|---|---|---|
    | 1 | 4 / 1e-12 | -3.68 / -3.68 | 3.39 / 3.39 | 18 / 21 | 0.001 |
    | 0.8 | 5 / 1.5e-12 | -19.30 / -19.30 | 4.49 / 4.48 | 18 / 21 | 0.009 |
    | 0.65 | 5 / 1.5e-12 | -38.88 / -38.82 | 7.12 / 7.01 | 18 / 21 | 0.021 |

    With 0.8 and 0.65 the rake pair changed too, so these differences are of both. The second target moves the reference of the flap by 0.03, 0.17 and 0.32 deg, but the command follows it only a little. No plan was refused, and each flight is calm. The other flights were not made again.
  - **Real time, 60 s, FS2 `b23ef2cf`:** 0 of 4841 plant steps late, 1201 of 1201 commands, no plan refused, largest solve 21.6 ms. The second command came 50.7 ms after the first one.
- Two vessels. The lag boat (`poc`): the flight controls are six lags of 0.1 s, with no speed limit and no hydraulics. The hydraulic boat (`poc_hydraulic`): the FMU of the hydraulics in their place.
- Commits of the lag boat flights: HS `6d7e03ad`, FS2 `b85493e0`. The other sections name their own.

`<W>` is `~/claude-scratch/2026-12-23/poc-mpc`, `<S>` is `~/claude-scratch/2026-12-23/merge-origin/store`. One flight at a time, and no other work on the computer:

```
<W>/tmp/fly.sh poc mpc|lqi hold|height|speed|kick|turn6|rt - <S> <out folder>
<W>/tmp/fly.sh poc mpc rt - <S> <W>/runs/rt_mpc_turn6 --set turn_rate=0.104719755@20 --set turn_rate=0@40      # rt_turn6
pixi run -e ros python <W>/tmp/flight.py <out folder>/<flight> ...      # the numbers of the lockstep flights
pixi run -e ros python <W>/tmp/realtime.py <out folder>                 # the numbers of the real-time flight
```

`fly.sh` starts the gate `ros/scripts/vessel_loop_gate.py` and also keeps each step message and the actuator angles. `test_flight.py` checks `flight.py` on made-up flights with known numbers. The files are in `<W>/runs/`: `rt_mpc`, `rt_mpc_turn6`, `lag_mpc`, `lag_mpc_again`, `lag_lqi`, and the table `lag_table.txt`.

## 2. Real time and the time of a tick

Computer: 24 threads, RTX 5060 Ti. This is not the target computer. No other work, but the desktop. Load average before the flights: 0.11 (`rt`) and 0.83 (`rt_turn6`) on the lag boat, 2.04 and 2.46 on the hydraulics (work just before). Before the real-time flights with the clock (2.2, 2.3): 0.64 to 2.85. GPU load 0 %, 1.1 GB in use.

### 2.1 The solve and the commands

60 s, 1200 ticks after the first. Lag boat: 2026-12-23, HS `6d7e03ad`. Hydraulics: 2026-12-24, HS `06d6a6e6`, FS2 `c0f987f4`, FMU `0b0bd0c2` (`kv` 5, `kpf` 1.5e-12). Sections 2.1 and 2.2 were not flown again with the rake pair of today; 2.3 has one flight with it.

| | Lag boat, `rt` | Lag boat, `rt_turn6` | Hydraulics, `rt` | Hydraulics, `rt_turn6` |
|---|---|---|---|---|
| Solve time with the prediction: mean / 99 % / largest, ms | 13.2 / 17.9 / 18.7 | 14.9 / 18.1 / 19.1 | 16.7 / 18.7 / 22.3 | 16.7 / 18.5 / 21.6 |
| Without the prediction, ms | 7.9 / 10.8 / 11.4 | 8.7 / 10.9 / 12.3 | 9.7 / 11.2 / 14.3 | 9.6 / 11.0 / 14.0 |
| The prediction alone, ms | 5.2 / 7.3 / 7.5 | 6.2 / 7.6 / 8.1 | 7.1 / 8.0 / 8.6 | 7.1 / 7.9 / 8.7 |
| Plans not accepted | 0 | 0 | 0 | 0 |
| Steps that the observer skipped | 1 (the first) | 1 (the first) | 1 (the first) | 1 (the first) |
| Command after its true state, at the probe: mean / largest, ms | 0.45 / 1.74 | 0.43 / 3.09 | 0.43 / 1.85 | 0.42 / 1.74 |
| Ticks with no command | 0 | 0 | 0 | 0 |
| Ticks whose command acts in the first plant step after the tick | 1200 of 1200 | 1200 of 1200 | 1200 of 1200 | 1200 of 1200 |
| Late plant steps | 0 of 4858 | 0 of 4856 | 0 of 4852 | 0 of 4847 |
| Plant step: mean / slowest, ms (limit 12.5) | 5.39 / 6.00 | 5.49 / 5.98 | 7.67 / 9.21 | 7.78 / 9.49 |
| GPU memory of the plant, MiB | 808 | 808 | 808 | 808 |

- The first command of the epoch came 35 to 39 ms after its state: the controller starts its solver in that tick. The plant waits for this command, so nothing is late.
- These flights have no clock in the node, and no solve of them is long. The three flights with the clock and the default collector (2.2) have one long solve each: 47.2, 46.8 and 47.2 ms, with means of 16.7 to 16.8 ms.
- When a solve raises after its command was sent, the field `no_command` of the step message has a text although the command went out. fcs-webgui then shows "no command", and so does the desk of this repository (`desk/web/src/lib/inspect`: `ControllerPanel.svelte`, `BlockNode.svelte`, `blockRows.ts`, `stepStore.ts`). This is false. It did not occur in these flights, and the two were not changed.
- The prediction is about 40 % of the solve time. It is a CasADi function that is not compiled.

**Against lockstep** (hydraulics, the same cases of section 4.4, up to 60 s):

| | `hold`, real time | lockstep | `turn6`, real time | lockstep |
|---|---|---|---|---|
| Largest rms change of a command in one period, deg | 0.000025 | 0.000025 | 0.000068 | 0.000066 |
| Calm | yes | yes | yes | yes |
| Lowest height error, mm | -3.7 | -3.7 | -49.7 | -49.7 |
| Pitch, deg | -0.05 to 0.00 | -0.05 to 0.00 | -0.21 to 0.15 | -0.21 to 0.15 |
| Largest difference of a command at one time, deg | 0.0006 | | 0.0010 | |

The windows of `turn6` are 5 to 20, 30 to 40 and 50 to 60 s. The lockstep value in section 4.4 (0.000058) has the last window up to 65 s.

### 2.2 The whole tick

The solve time does not have the reading of the records, the target update, the reference governor and the step message. So the FS2 node was flown with a clock around each part (`<W>/tmp/node_tick.py`; no file of FS2 is changed). Hydraulics with the old rake pair (`kv` 5, `kpf` 1.5e-12), before the clean-up of 2.3, ms, the first tick not counted:

| Mean / 99 % / largest | Real time, `hold` | Real time, `turn6` | Real time, straight, 300 s | Lockstep, `turn6` |
|---|---|---|---|---|
| Record in the node to the command out | 0.19 / 0.27 / 0.33 | 0.19 / 0.27 / 0.32 | 0.19 / 0.27 / 0.36 | 0.19 / 0.28 / 0.30 |
| Record sent by the plant to the command out | 0.61 / 1.04 / 1.59 | 0.59 / 1.03 / 2.50 | 0.58 / 1.38 / 1.68 | 0.49 / 0.96 / 17.5 |
| **Record in the node to the end of the tick** | **17.8 / 19.5 / 48.4** | **17.9 / 19.7 / 47.9** | **17.9 / 19.8 / 48.3** | **19.0 / 20.9 / 47.2** |
| Record sent by the plant to the end of the tick | 18.2 / 20.2 / 48.6 | 18.3 / 20.1 / 48.4 | 18.3 / 20.3 / 49.0 | 19.3 / 21.3 / 47.8 |
| Second longest tick | 20.9 | 23.3 | 23.9 | 21.8 |
| Prediction | 7.1 / 8.0 / 8.7 | 7.1 / 8.0 / 8.5 | 7.1 / 8.2 / 9.0 | 7.8 / 8.4 / 9.0 |
| Step of the MPC (observer, solver, checks) | 9.6 / 10.8 / 40.2 | 9.7 / 11.1 / 39.7 | 9.7 / 11.1 / 40.1 | 10.1 / 11.6 / 38.2 |
| Update of the target / governor, mean | 0.02 / 0.02 | 0.02 / 0.02 | 0.02 / 0.02 | 0.02 / 0.02 |
| Step message, mean / largest | 0.52 / 1.91 | 0.52 / 1.92 | 0.53 / 1.73 | 0.54 / 1.95 |

- "Record in the node" is the start of the Python callback. It leaves out the transport, the wait in the queue and the decoding of the message: 0.4 ms (mean) in real time. The rows "sent by the plant" have them.
- **The whole tick is 1.1 ms longer than the solve.** After the first tick no tick was above 50 ms. No plant step was late and no command was lost.
- The first tick of these flights takes 45 to 51 ms, with the start of the solver; the plant waits for its command. This is after the reset of the gate. In a new program it takes 70 to 81 ms (2.3).
- The target is solved in a second thread, about one time each second, in 23 to 25 ms (mean). A tick with this solve beside it is about 1 ms longer.
- The command goes out before the solve, so the length of a tick acts on the next command only, and only when the tick is longer than the period.

### 2.3 The long tick

**Cause: one full garbage collection of Python** (generation 2, about 155 000 objects). It takes 30 to 32 ms and stops all of the node. It was recorded with `gc.callbacks`.

- In each of the four flights of 2.2 there is one full collection, and it is in the longest tick: 12 to 13 ms after its start, in the step of the MPC. Without it the tick has its normal length.
- Python starts it by a count of new objects, not by the time. With the clock it came at 4.80 s in lockstep and at 4.75 s in each of the three real-time flights. Without the clock 13 of the 32 lockstep `mpc` flights of this record have a long solve, each at 5.60 s and in the same phase (`prepare`, 30 to 33 ms). Inference: this is the same collection.
- **Tests**, on the hydraulics, by a wrapper around the node. "Collect" is one `gc.collect()` when the node is ready, before the flight; "freeze" is this and then `gc.freeze()`.

| Flight | Collector | Full collections, ms | Longest tick, ms |
|---|---|---|---|
| Real time, 300 s | default | 1, at 4.8 s: 32.4 | 48.3 |
| Real time, 300 s | collect | none | 21.6 |
| Real time, 300 s | collect and freeze | none | 25.2 |
| Real time, 60 s, forced after the ticks at 30 and 55 s | collect | 26.7 and 26.3 | 21.6 |
| Real time, 60 s, forced after the ticks at 30 and 55 s | collect and freeze | 0.3 and 0.2 | 22.1 |
| Lockstep, 65 s | default | 1, at 4.8 s: 30.3 | 47.2 |
| Lockstep, 65 s | off | none | 21.6 |

- **What is proven:**
  - The long tick is the full collection. With one collection before the flight there is none in 300 s. `gc.freeze()` is not the cause of this: collect alone gives the same.
  - What freeze does: it makes a full collection about 100 times shorter, 0.3 ms and not 27, because 154 000 objects of the start are no longer looked at.
- **What is not shown:** when a full collection comes again by itself. In 300 s there were 32 collections of generation 1, and Python needs more than 10. It also needs that the new objects are more than a quarter of the old ones (rule of the Python documentation), and here almost none stay. So a later one is not excluded. Two shorter flights with freeze (60 s real time, 65 s lockstep) also had none, but they are too short to show it.
- Not the cause: the thread of the target. It did not run in any of the long ticks.
- In the flights where no solve is long (the four of 2.1 and 19 in lockstep), the collection was not seen, because only the solve time was recorded there. In the four of 2.1 it delayed no command: the largest delay is 3.1 ms.
- **What it can do.** In lockstep the record after the long tick waited, and its command went out after 17.5 ms and not 0.5. In real time this occurs when the node is busy for more than 50 ms: in the flight with a forced collection of 26.3 ms (and the counting of the objects) after a tick, the next command was 8.0 ms late; no plant step was late. Estimate: together with the longest normal tick (25.2 ms) it is 58 ms. If the collection starts just before a command, that command is up to 32 ms late and acts in the third plant step after the tick, not in the first. The time on the target was not measured; a slower computer needs longer.
- **Built in on 2026-12-24** (FS2 `d045e461`, decided by Denis): `gc.collect()` and `gc.freeze()` in `main` of the node (`ros/controller.py`), in the factory that `run_node` gets, after the constructor returns. Not in the constructor: freeze acts on the whole process, and the ROS tests make many nodes in one process. The collector stays on.

**The flight with the clean-up in the program.** Real time, straight, 300 s, the rake pair of today (FMU `aa510528`), HS `921a5e71`, FS2 `d045e461`, the plain program `ros2 run fcs_controller_node poc`, no clock and no wrapper. The two flights before have the pair `kv` 5, `kpf` 1.5e-12:

| Real time, 300 s | default | clean-up by the wrapper | **clean-up in the program** |
|---|---|---|---|
| Full collections in the flight | 1, 32.4 ms | 0 | **0** |
| Collections of generation 1 in the flight / longest, ms | 32 / 1.19 | 32 / 0.47 | 32 / 0.45 |
| Solve time: mean / 99 % / largest, ms | 16.8 / 18.5 / 47.2 | 16.7 / 18.4 / 23.7 | 16.8 / 18.6 / 22.0 |
| How the tick was measured | clock in the node | clock in the node | arrivals at the probe, without 2 ticks (below) |
| Record sent by the plant to the end of the tick: mean / 99 % / largest, ms | 18.3 / 20.3 / 49.0 | 18.3 / 20.1 / 25.9 | 18.4 / 20.7 / 24.1 |
| The first tick, not in the row above, ms | 50.6 | 47.8 | 49.2 |
| Command after its true state, at the probe: mean / largest, ms | 0.43 / 3.33 | 0.43 / 2.56 | 0.44 / 3.25 |
| Commands that act in the first plant step after the tick | 6000 of 6000 | 6000 of 6000 | 6000 of 6000 |
| Late plant steps / ticks with no command / plans not accepted | 0 / 0 / 0 | 0 / 0 / 0 | 0 of 24065 / 0 / 0 |

- **How the collections were counted.** The program was started without a change. After its node was built, 0.6 s before the first plant step, the flight script (its parent process) ran a small script in it with `sys.remote_exec` of Python 3.14. This script added one function to `gc.callbacks`, which writes a line for each collection of generation 1 or 2, and wrote `gc.get_stats()` then and at the end. So the count of Python itself is there too: one full collection up to the hook, the `gc.collect()` of `main`, and still one at the end of the flight. The function acts only in a collection; its cost was not measured.
- 154 135 objects are frozen. **The solver instance that `strategy.start` makes later is not frozen.** It made no full collection in the flight: at the end only 545 objects are in generation 2. The one full collection after the start came when the program closed (302.4 s, after the last plant step); it took 0.5 ms with this instance in it.
- Not shown: that no full collection comes in a longer flight. Inference: if one comes, it takes about 0.5 ms.
- **The end of the tick was measured from outside:** the arrival of the step message at the probe less the arrival of the record there. The mean is 18.4 ms, as with the clock (18.3).
- **Two ticks have no valid measured length and are not in the row:** those at 158.80 and 158.85 s, which read 80.1 and -0.5 ms. The probe took no message for 68 ms there; the records of the plant came late to it in the same moment. What stopped it is not known. Three things say that the node was not long there:
  - All four real-time flights of 300 s have this gap, 64 to 68 ms, at the same sample (158.81 s). In the three older ones the clock in the node was on, and it gives 17.5 to 20.2 ms for these two ticks.
  - The solves of the two ticks took 16.7 and 17.1 ms.
  - Their commands acted in the first plant step after the tick.
- **The first tick has two times**, and the clean-up changes neither. The solver starts in it. The HS plant waits for its command, so nothing is late here.
  - **After a reset with the same setpoint: 45 to 51 ms** (the clock in the node, 11 flights; 49.2 at the probe in the flight above). The first target is there already. This is the case of all flights of the gate.
  - **In a new program: 70 to 81 ms** (the same clock, the first tick before the reset in the same 11 flights). The first target is solved in it. From the code, a reset with another setpoint takes as long; it was not flown.
  - The command goes out before the target is solved, 34 to 40 ms after the start of the tick. In the worst case about 36 to 41 ms of the next 50 are then used (calculated from the times before the correction). So on a slower computer the second command can be late. The second command of a new program was not measured.

### 2.4 The solve time in lockstep

With the prediction, 1301 ticks, mean / 99 % / largest, ms. The values above 40 are the long tick of 2.3.

| | `hold` | `height` | `speed` | `kick` | `turn6` |
|---|---|---|---|---|---|
| Lag boat | 13.5 / 17.0 / 44.2 | 13.8 / 17.5 / 43.1 | 14.0 / 17.1 / 43.5 | 13.8 / 17.8 / 45.8 | 15.1 / 18.4 / 45.3 |
| Hydraulics, new rake gains (`kv` 5, `kpf` 1.5e-12) | 17.4 / 18.6 / 20.0 | 17.5 / 19.1 / 19.8 | 17.4 / 18.6 / 19.5 | 17.4 / 18.9 / 24.1 | 17.5 / 19.0 / 47.4 |
| Hydraulics, chosen rake gains (`kv` 4, `kpf` 1e-12), with the clean-up of 2.3 | 17.9 / 20.2 / 21.4 | 17.5 / 18.9 / 20.8 | 17.6 / 19.1 / 20.2 | 18.2 / 20.7 / 23.0 | 17.5 / 19.1 / 20.5 |

- With the clean-up no solve of the five flights is longer than 23.0 ms. In `hold` and `kick` the mean is 0.5 and 0.8 ms longer than before; the cause was not looked for, and in the 300 s in real time it is not there (2.3).
- The second `turn6` on the lag boat: 15.1 / 18.4 / 20.2.
- The largest of all flights is 51.0 ms, above the period: `turn6` with 65 % of the flap lift (section 6).
- With the hydraulics the solve is 2 to 4 ms longer. The cause is not known.

### 2.5 Files

`<W>/runs/`: `rt_hyd_mpc`, `rt_hyd_mpc_turn6` (2.1); `tick_rt`, `tick_rt_turn6`, `tick_rt_300s`, `tick_default` (2.2); `tick_rt_300s_collect`, `tick_rt_300s_freeze`, `tick_rt_forced_collect`, `tick_rt_forced_freeze`, `tick_off`, `tick_rt_freeze`, `tick_freeze` (2.3); `rt_kv4_300s` (the clean-up in the program: `gc_rt.jsonl`, `table.txt`) and `rt_kv4_trial` (the same for 60 s). How: `<W>/task9/b/rt/` (`fly.sh`, `fly.py`, `hook.py`), `rt300.py` and `stall.py` in `<W>/task9/b/`. Tables: `<W>/task8/tick.txt`, `full.txt` and `compare.txt`.

```
<W>/tmp/fly.sh poc_hydraulic mpc rt - <S> <out folder> [--set turn_rate=0.104719755@20 --set turn_rate=0@40]
[FORCE=2400,4400] <W>/tmp/fly_tick.sh default|collect|freeze|off rt|turn6 <out folder> [--seconds 300]      # with the clock
python3 <W>/tmp/tick.py <out folder>/tick_<flight>.npz
```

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
- "Calm" is for the commands of the six surfaces only. The rms change of a shaft command in one period is 0.000016 rev/s in `hold`, 5 to 65 s, and smaller in the second half than in the first.
- A growth counts only above 0.001 deg (a choice). Below it, the numbers are rounding and small corrections of the target.
- The gate gives "holds False" for `height`: the set height is outside its band. `lqi` gets the same.
- The rule passed, so the flight with `late=False` was not made.

### 3.2 `mpc` against `lqi`, at the same plant step

Bold is the worse value, where the difference has a meaning.

| | `mpc` | `lqi` |
|---|---|---|
| `hold`: largest rms change of a command, deg | 0.000027 | 0.00000086 |
| `hold`: largest height error in the first 5 s, mm (`lqi` is given the trim of the plant, section 6.1) | **3.6** | 0.001 |
| `hold`: largest height error after 5 s, mm | 0.27 | below 0.001 |
| `height`: 90 % of the step after, s | **1.08** | 0.65 |
| `height`: overshoot, mm | 17 | **44** |
| `height`: last time outside 5 % of the step, s | 1.86 | **2.73** |
| `height`: pitch, lowest to highest, deg | -0.04 to 0.34 | **-0.14 to 0.89** |
| `speed`: 90 % of the step after, s | **7.76** | 2.76 |
| `speed`: overshoot, m/s | 0.019 | **0.150** |
| `speed`: last time outside 5 % of the step, s | **8.65** | 7.84 |
| `speed`: pitch, lowest to highest, deg | **-0.01 to 0.15** | -0.02 to 0.05 |
| `speed`: height error, lowest to highest, mm | -2.7 to 0.0 | -2.1 to 0.6 |
| `kick`: largest roll, deg | 2.13 | 2.73 |
| `kick`: largest turn rate, deg/s (2 asked for 1 s) | 1.72 | 2.04 |
| `kick`: last time that the roll is above 5 % of its peak, s after the set at 20 s | 3.70 | 3.40 |
| `kick`: pitch, lowest to highest, deg | -0.01 to 0.04 | -0.01 to 0.02 |
| `kick`: height error, lowest to highest, mm | **-3.7** to 0.5 | -1.1 to 1.7 |
| `turn6`: turn rate, 90 % of the set value after, start / end, s | **1.43 / 1.61** | 0.18 / 0.16 |
| `turn6`: turn rate, largest value past the set value, start / end, deg/s | 0.13 (it stays there) / 0.00 | **0.26 / 0.06** |
| `turn6`: roll, 90 % after, start / end, s | **1.38 / 1.39** | 0.84 / 0.89 |
| `turn6`: overshoot of the roll, start / end, deg | 0.45 / 0.41 | **0.71** / 0.45 |
| `turn6`: largest roll, deg | 7.41 | 8.17 |
| `turn6`, start (20 to 40 s): height error, lowest to highest, mm | **-24.0** (21.19 s) to 0.0 | -17.8 (21.38 s) to 4.8 |
| `turn6`, end (40 to 65 s): height error, lowest to highest, mm | **-49.0** (41.04 s) to 4.6 | -21.8 (41.08 s) to 0.6 |
| `turn6`: pitch, lowest to highest, deg | -0.21 to 0.14 | **-1.06** to 0.00 |
| `turn6`, steady (35 to 40 s): height error, mm | **-4.4** | 0.0 |
| `turn6`, steady: turn rate, deg/s (6.000 asked) | **6.129** | 5.984 |
| `turn6`, steady: roll / pitch, deg | 6.96 / -0.063 | 7.46 / -0.025 |

- The roll in `turn6` has no set value, so its times and overshoot are relative to the steady value of each strategy. The turn rate is relative to the set value.
- The slow speed step: the reference of the speed is at its end 1.5 s after the set. The shaft command then stays at 25.0 to 25.2 rev/s and falls to its own steady reference of 24.4 rev/s, and the speed comes slowly after it. Inference: the weights hold the shaft near its reference. No weight was changed to test this.
- The 3.6 mm at the start: the observer of the MPC starts at zero and must first find the error of the model at the trim (1.27 kN in heave, -2.9 kN m in pitch). `lqi` is given the command that flies (section 6.1), so this row does not compare how the two find an error of the model.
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

**The 10 Hz part of the lateral commands** (flap difference, rake difference, yaws together; largest of the three), deg. One value uses 19 samples, 0.9 s, and the table gives the largest value that starts in the 0.5 s after the time. So each number reads the commands of about 1.4 s after the time:

| After the last set | 0 s | 1 s | 2 s | 3 s | 5 s | 10 s | 15 s |
|---|---|---|---|---|---|---|---|
| `kick`, `mpc` | 0.014 | 0.0000082 | 0.000045 | 0.000011 | 0.0000021 | 0.0000002 | 0.0000001 |
| `kick`, `lqi` | 0.0081 | 0.0000093 | 0.0000011 | 0.0000003 | 0.0000001 | 0.0000002 | 0.0000001 |
| `turn6`, `mpc` | 0.025 | 0.000085 | 0.00030 | 0.00030 | 0.00018 | 0.0000095 | 0.0000004 |
| `turn6`, `lqi` | 0.024 | 0.000060 | 0.0000008 | 0.0000004 | 0.0000004 | 0.0000002 | 0.0000002 |

- There is no 10 Hz oscillation that stays or grows. The first column has the move itself in it.
- The values of `lqi` fall with a time constant of 0.3 s (`turn6`) and 0.6 s (`kick`).
- The values of `mpc` do not fall evenly. About each second the MPC gets a new steady-state target, and each new target gives a small kink in the commands. The kinks become smaller with the slow end of the move. A fit gives 2.0 s (`kick`) and 2.1 s (`turn6`): this is the time of the slow end of the move, not of a 10 Hz mode. The decay time of a lateral mode at 10 Hz is not known for `mpc`.

### 3.4 The steady error in the turn

At 35 to 40 s of `turn6`, on the lag boat, steady (`mpc`: standard deviation 0.002 mm and 0.00005 deg/s):

| | Asked | HS, `mpc` | HS, `lqi` |
|---|---|---|---|
| Height, from the set value | 0 | -4.36 mm | 0.00 mm |
| Turn rate | 6.000 deg/s | 6.129 deg/s | 5.984 deg/s |
| Pitch | 0 | -0.063 deg | -0.025 deg |
| Roll | no set value | 6.964 deg | 7.464 deg |
| Sway at the controller point | no set value | 0.088 m/s | 0.090 m/s |

The sway is not an error of the MPC: `lqi` has the same. The errors are those of the height, the turn rate and the pitch. 
After the turn and in the straight flights there is no such error: height within 0.001 mm, roll and pitch within 0.00003 deg in the last 5 s.

**The forces of the model at the flown state.** They are in the step message of the tick at 39.5 s (`runs/lag_mpc/extra_turn6.json`): the sum of its `part_*` fields, the estimate included, and `coriolis`. HS is steady at 39.5 s, so the net force there is zero. The model with the estimate of its observer has a net force of -4.5 kN in sway (6 N in surge, 15 N in heave). So the model lacks a side force of 4.5 kN in this turn. The observer has no sway axis and cannot find it. In the straight flights this value is below 1 N.

**The test on the model.** The MPC flew its own model in the same turn, and the missing forces were added from 6 s after the start of the turn on (`<W>/task3/sway.py`, result `sway.txt`):

| Added to the model | Height error | Turn rate | Sway | Roll |
|---|---|---|---|---|
| Nothing | 0.00 mm | 6.000 deg/s | 0.000 m/s | 7.18 deg |
| All but sway | 0.00 mm | 6.000 deg/s | 0.000 m/s | 7.39 deg |
| Sway only | -4.06 mm | 6.123 deg/s | 0.077 m/s | 6.74 deg |
| All | -4.13 mm | 6.122 deg/s | 0.077 m/s | 6.96 deg |
| HS plant | -4.36 mm | 6.129 deg/s | 0.088 m/s | 6.96 deg |

So the sway force that the observer does not have gives almost all of the steady error in height and turn rate. The model test gives 87 % of the sway of HS. Two possible ways to remove the error, not tested: a sway axis of the observer, or a better side force in the model.

### 3.5 Two flights of `turn6`

Two `mpc` flights are not bit equal, because the target runs in a second thread. The largest difference at one time in the 65 s: height 0.003 mm, roll 0.0004 deg, pitch 0.00005 deg, turn rate 0.0004 deg/s; commands 0.009 deg (flap, rake), 0.002 deg (yaw) and 0.012 rev/s (shaft). The `turn6` numbers of section 3.2 are the same in the two flights to the digits given.

## 4. The hydraulics

Date: 2026-12-24. Vessel `poc_hydraulic`, lockstep; real time is in section 2. Commits: HS `dedd04aa` (old gains, `mpc`) and `ea9b8302` (new gains), FS2 `c0f987f4`; HS `921a5e71` (chosen gains), FS2 `d045e461`.

| Name of the FMU | SHA-256 starts with | Rake `kv`, 1/s | Rake `kpf`, m/Pa | Patch of the memory leak |
|---|---|---|---|---|
| before | `8ba84a0f` | 7 | 3e-12 | no |
| leak patch only | `614ba0ec` | 7 | 3e-12 | yes |
| new | `0b0bd0c2` | 5 | 1.5e-12 | yes |
| chosen, in the repository now (commit `921a5e71`) | `aa510528` | 4 | 1e-12 | yes |

"New" is the pair 5 with 1.5e-12 in all of this record, and "chosen" the pair 4 with 1e-12, the pair of today.

### 4.1 The rake gains

The bench: the FMU alone, 40 pairs of `kpf` (1 to 3e-12) and `kv` (4 to 14). Each pair has 216 holds of 80 s: 18 angles from -4 to 10 deg, with one at each 0.1 deg from -4.0 to -3.0, six loads (0, trim, +-7 and +-25 kN m) and two starts. A cycle is a ripple of the rod force above 20 N that lasts more than 2 s, or is there at the end. The margin is the first tested value with a cycle at -3.6 deg or above, over the value. So it is an upper bound. The lower bound is the last tested value with no cycle there, over the value. The true margin is between the two.

**A change of the rule.** The plan asked for 85 to 115 ms to 63 % at the steps of 0.5 and of 2 deg. At 2 deg no gain can do this: 63 % of 2 deg at the speed limit of 5.7 deg/s takes 221 ms. So the band holds at 0.5 deg only. At 2 deg the time must be within 5 % of that before, 220 ms (a choice).

| `kpf`, 1e-12 | `kv` | 63 % at 0.5 deg, ms | at 2 deg, ms | Margin `kv` from -3.6 deg up, lower to upper bound | Margin `kpf` from -3.6 deg up, lower to upper bound | Cycles in 80 s |
|---|---|---|---|---|---|---|
| 3 (before) | 7 | 100.5 to 101.2 | 220.6 to 221.2 | below 1 | below 1 | -4.0 to -3.6 deg, 39.4 to 10.4 kN; 10 deg, 10.1 kN |
| **1.5 (new)** | **5** | 100.7 to 101.8 | 221.0 to 221.7 | 1.80 to 2.00 | 1.67 to 2.00 | -4.0 deg only, 20.5 kN at 187 Hz |
| 1.5 | 4 | 101.0 to 102.3 | 221.3 to 222.1 | 2.25 to 2.50 | 1.67 to 2.00 | -4.0 deg only, 21.6 kN |
| **1 (chosen)** | **4** | 100.9 to 102.2 | 221.2 to 222.0 | 1.88 to 2.00 | 2.50 to 3.00 | none at any angle |
| 1 | 5 | 100.5 to 101.7 | 220.9 to 221.6 | 1.50 to 1.60 | 2.50 to 3.00 | none at any angle |

- With the upper bounds, three pairs have the largest smaller margin, 2.00. This tie comes partly from the steps of the grid: with the lower bounds the smaller margin is 1.67 for the new pair and 1.88 for `kpf` 1e-12 with `kv` 4. The tie rule was set before the results: take the pair nearest to that before. This gives `kpf` 1.5e-12 and `kv` 5.
- **Denis chose `kpf` 1e-12 with `kv` 4 on 2026-12-24.** It has no cycle at -4.0 deg either. Its price is a larger error under load, below.
  - Margin of `kv`: 1.88 to 2.00, on the full travel.
  - Margin of `kpf`: 2.50 to 3.00 from -3.6 deg up. **With the end of the travel, -4.0 deg, it is only 1.0 to 1.5.** At `kv` 4 the cycles near this end are: with 1.5e-12 at -4.0 deg (21.6 kN); with 2e-12 from -4.0 to -3.8 deg (up to 30.7 kN); with 2.5e-12 from -4.0 to -3.7 deg (up to 36.4 kN). No value between 1e-12 and 1.5e-12 was tested.
- The first cycle with this pair: `kv` 8 (46 Hz at 0.43 deg with +25 kN m, load on from the start), none at 7.5. For `kpf`, from -3.6 deg up: 3e-12 (160 Hz at -3.6 deg), none at 2.5e-12; on the full travel: 1.5e-12 (187 Hz at -4.0 deg).
- `kv` 4 is the end of the tested range. A lower value was not tested.
- The exported FMU is bit equal to that of the bench with the same pair (1601 steps, 41 values), for the new and for the chosen pair. For the chosen pair the holds from -4.0 to -3.6 deg, the steps and the error at 0.43 deg were run again with the exported FMU: equal to the bench.
- The reference of `check.py` (short-sea replay) is changed two times: 12 of its 19 signals moved with the new gains, and 10 with the chosen ones. With the old gains and the leak patch none did.

**The load stiffness of the rake.** The angle error of the port rake at rest, with the load of the two rakes, in 0.001 deg (at 0.43 deg, start `unloaded`, mean of the 10th second). The last two rows are a load that comes in 1 ms: the largest error.

| Load | before: 7, 3e-12 | new: 5, 1.5e-12 | chosen: 4, 1e-12 |
|---|---|---|---|
| 0 | 1.09 | 1.52 | 1.90 |
| trim, -4.3 kN m | -0.25 | -0.35 | -0.44 |
| +7 / -7 kN m | 2.90 / -1.07 | 4.06 / -1.50 | 5.07 / -1.87 |
| +25 / -25 kN m | 4.57 / -4.69 | 6.40 / -6.56 | 8.00 / -8.20 |
| trim load comes on | -19.1 | -16.2 | -15.7 |
| +25 / -25 kN m comes on | 153 / -104 | 152 / -101 | 152 / -100 |

- The error at rest goes with 1 / `kv`. New: 1.4 times that before (7 / 5), at most 0.007 deg. Chosen: 1.75 times that before (7 / 4), at most 0.0083 deg. At -3 and 6 deg it is the same within 0.0001 deg.
- A second price of the chosen pair: the plant lets the drive settle for 2 s at the start. From 0 to 8 deg, far from the trim, the rake is then still 0.023 deg from its reference (new: 0.008), and 0.005 deg at 2.25 s. The limit of the test for this start is now 0.03 deg for the rake (before 0.02).
- A third price: with all six surfaces moving against their loads (rake 25 kN m) the rake is slower, 3.3 deg/s at 250 bar (new: 3.4) and 4.0 deg/s at 280 bar (new: 4.2).
- With an empty chamber (6 deg, +25 kN m, load on from the start) it is 0.017 deg (before), 0.024 (new) and 0.030 (chosen) after 10 s.

### 4.2 The yaw: an offer, not taken

From `poc_actuator_loop.md`, section 5.5, `kpf` 3e-12. No new run was made.

| Yaw `kv`, 1/s | 63 % at 0.5 deg, zero load, ms (limit 85) | `kv` margin | `kpf` margin |
|---|---|---|---|
| 11 (today) | 85.2 / 87.8 | 1.55 | 1.33 |
| 10 (offer) | 84.5 / 87.5 | 1.70 | 1.33 |

`kv` 10 gives more margin and is 0.5 ms below the lower limit of the time. The limit is a choice. The decision is with Denis; the yaw keeps 11.

### 4.3 The memory leak of the FMU

The wrapper that Hopsan writes did not free its model. The export now patches it (`vessels/poc/hydraulics/README.md`).

| | `8ba84a0f` | with the patch |
|---|---|---|
| Growth for each start and close, 200 starts, MB (`0b0bd0c2` for the patch) | 2.71 | 0.001 |
| Growth in one run of 1200 s with no restart, MB | 0.00 | 0.00 |
| Outputs, 20 s with moving references and loads (1601 steps, 41 values) | | bit equal |

100 rounds with two or three drives alive had no crash, and the drive that stayed open was bit equal to a drive alone.

### 4.4 The flights

The five flights of section 1, in lockstep. "Before", "new" and "chosen" are the FMU. The rule is that of section 3.1.

| Largest rms change of a command in one period, deg | `mpc`, before | `mpc`, new | `mpc`, chosen | `lqi`, new | `lqi`, chosen |
|---|---|---|---|---|---|
| `hold` | 0.000025, passes | 0.000024, passes | 0.000022, passes | 0.00052, calm | 0.00052, calm |
| `height` | 0.000050, passes | 0.000047, passes | 0.000044, passes | 0.0010, calm | 0.0010, calm |
| `speed` | 0.00017, passes | 0.00017, passes | 0.00017, passes | 0.0058, **grows: not calm** | 0.0055, **grows: not calm** |
| `kick` | 0.000050, passes | 0.000047, passes | 0.000044, passes | 0.0010, calm | 0.0010, calm |
| `turn6` | 0.000058, passes | 0.000058, passes | 0.000059, passes | 0.0010, calm | 0.0010, calm |

- Each of the 25 flights is in the air at 65 s. The MPC accepted its plan in each of the 1301 steps of each of its 15 flights. This says nothing about other sets or longer flights.
- As on the lag boat, the gate gives "holds False" for `height`, also for `lqi`.
- **`lqi` in `speed`: a 10 Hz cycle.** After the step to 27 kt the 10 Hz part of the lateral commands grows from 0.00002 deg (25 s) by about 0.33 1/s (1.7 % for each period), and stays at 0.0036 deg from 45 s to the end. The boat does not show it: height within 0.0001 mm and turn rate within 0.0003 deg/s (standard deviation in the last 5 s).
  - **The chosen gains do not take it away.** It grows at the same rate (0.33 1/s) to the same 0.0036 deg. It starts from a smaller value (0.000006 deg at 25 s), so it is there about 3 s later, from about 49 s on.
  - **The new gains are not the cause.** A flight with the leak patch only (old gains) has the same: 0.31 1/s, and 0.0035 deg.
  - The flight of 2026-12-23 with the old gains does not have it: 0.0000005 deg at 61 s (`poc_actuator_loop.md`, made again from its file). Its plant step was 10 ms, and it is now 12.5 ms. Inference, not tested: the longer step takes the rest of the margin of the lateral mode. The step alone is not enough: `lqi` on the lag boat flies `speed` calm at the same 12.5 ms (0.00000003 deg at the end). Other changes between the two flights are not excluded.
  - At 25 kt the same part dies out, but more slowly than on 2026-12-23: 0.00072 deg at 5 s with the old gains and 0.00075 with the new ones; on 2026-12-23: 0.00009. In `hold` it is below 0.000002 deg from 21 s on.
  - `mpc` stays below 0.000002 deg in `speed` and `hold`.

Bold is the worse value of `mpc` and `lqi` on the hydraulics, where the difference has a meaning.

|  | Lag boat, `mpc` | Hydraulics, `mpc`, before | Hydraulics, `mpc`, new | **Hydraulics, `mpc`, chosen** | **Hydraulics, `lqi`, chosen** | Hydraulics, `lqi`, new | Lag boat, `lqi` |
|---|---|---|---|---|---|---|---|
| Largest height error in the first 5 s, mm (`lqi` is given the trim of the plant, section 6.1) | 3.55 | 3.68 | 3.68 | **3.68** | 0.06 | 0.06 | 0.001 |
| `hold`: height error at the end, mm | 0.000 | -0.152 | -0.152 | **-0.153** | 0.000 | 0.000 | 0.000 |
| `height`: 90 % after, s | 1.08 | 1.04 | 1.04 | **1.04** | 0.71 | 0.71 | 0.65 |
| `height`: overshoot, mm | 17.3 | 15.7 | 15.7 | 15.7 | **61.4** | 61.3 | 43.8 |
| `height`: pitch, deg | -0.04 to 0.34 | -0.04 to 0.34 | -0.04 to 0.34 | -0.04 to 0.34 | **-0.22 to 1.19** | -0.22 to 1.19 | -0.14 to 0.89 |
| `speed`: 90 % after, s | 7.76 | 7.71 | 7.71 | **7.71** | 2.76 | 2.76 | 2.76 |
| `speed`: overshoot, m/s | 0.019 | 0.020 | 0.020 | 0.020 | **0.150** | 0.150 | 0.150 |
| `speed`: largest pitch, deg | 0.148 | 0.147 | 0.146 | **0.146** | 0.044 | 0.044 | 0.047 |
| `kick`: largest roll, deg | 2.13 | 2.11 | 2.11 | 2.11 | **2.76** | 2.76 | 2.73 |
| `kick`: lowest height error, mm | -3.7 | -3.8 | -3.8 | **-3.8** | -0.9 | -0.9 | -1.1 |
| `turn6`: turn rate, 90 % after, start / end, s | 1.43 / 1.61 | 1.39 / 1.60 | 1.39 / 1.60 | **1.44 / 1.65** | 0.50 / 0.50 | 0.50 / 0.50 | 0.18 / 0.16 |
| `turn6`: turn rate past the set value, start / end, deg/s | 0.13 / 0.00 | 0.13 / 0.00 | 0.13 / 0.00 | 0.13 / 0.00 | **0.57 / 0.23** | 0.57 / 0.23 | 0.26 / 0.06 |
| `turn6`: overshoot of the roll, start / end, deg | 0.45 / 0.41 | 0.43 / 0.38 | 0.43 / 0.38 | 0.43 / 0.38 | **1.08 / 0.72** | 1.08 / 0.72 | 0.71 / 0.45 |
| `turn6`: lowest height, start / end, mm | -24.0 / -49.0 | -24.6 / -49.7 | -24.6 / -49.7 | **-24.6 / -49.7** | -12.4 / -14.4 | -12.3 / -14.4 | -17.8 / -21.8 |
| `turn6`: pitch, deg | -0.21 to 0.14 | -0.21 to 0.15 | -0.21 to 0.15 | -0.21 to 0.15 | **-0.74 to 0.10** | -0.74 to 0.10 | -1.06 to 0.00 |
| `turn6`, 35 to 40 s: height error, mm | -4.4 | -4.5 | -4.5 | **-4.5** | 0.0 | 0.0 | 0.0 |
| `turn6`, 35 to 40 s: turn rate, deg/s (6.000 asked) | 6.129 | 6.129 | 6.129 | **6.129** | 5.983 | 5.983 | 5.984 |

**The gains change nothing that matters in the flights:** with `mpc` the numbers of the three pairs differ by less than 0.1 mm in height and 0.002 deg in pitch. With `lqi` the chosen pair differs from the new one by at most 0.2 mm (overshoot of `height`) and 0.005 deg of pitch.

- **`turn6` with `mpc`, chosen: the turn rate is one period (0.05 s) later, and this is not the gain.** The target is solved in a second thread, and its first command goes out 0.15 or 0.20 s after the set. The two values occur with the new pair too (0.20 s after the set at 40 s in the flight with the clock, 2.3) and on the lag boat. Moved by one period, the commands of the two flights agree within 0.015 deg from 20.5 to 26 s.

**Constant errors of `mpc` that the lag boat does not have.** The hydraulic boat keeps small constant errors in straight flight: 0.15 mm too low, 0.0006 deg of roll and 0.0006 deg/s of turn rate. In `hold` the flaps stay 0.004 deg and the yaws 0.003 deg from their commands (the rakes 0.0003). Inference: this small error makes them. `lqi` has none of the three. `lqi` overshoots more on the hydraulics than on the lag boat, in each step but `speed`.

**The surfaces.** `mpc` puts less load on the hydraulics:

| New FMU (`kv` 5, `kpf` 1.5e-12) | `mpc`: flap / rake / yaw | `lqi`: flap / rake / yaw |
|---|---|---|
| `height`: angle, deg | 1.09 to 3.71 / 0.38 to 1.46 / -0.01 to 0.01 | 0.63 to 5.52 / -0.69 to 2.71 / -0.07 to 0.07 |
| `kick`: angle, deg | 0.20 to 2.08 / -0.91 to 1.59 / -1.34 to 2.26 | -0.60 to 3.08 / -1.24 to 2.07 / -3.02 to 4.28 |
| `turn6`: angle, deg | -1.68 to 3.40 / -2.62 to 2.51 / -4.52 to 7.03 | -2.53 to 5.60 / -2.67 to 4.69 / -6.91 to 10.03 |
| `height`: at the speed limit, s | 0 / 0 / 0 | 0.36 / 1.06 / 0 |
| `kick`: at the speed limit, s | 0 / 0 / 0 | 0.14 / 0.60 / 0.38 |
| `turn6`: at the speed limit, s | 0 / 0 / 0 | 0.49 / 1.73 / 0.91 |
| `turn6`: largest speed asked, times the limit | 0.89 / 1.05 / 1.04 | 6.3 / 16.8 / 16.9 |
| `turn6`: command at an end of the travel, s | 0 / 0 / 0 | 0.05 / 0.75 / 0.10 |

- "At the speed limit" is here the time in which the shaped reference in the actuator has at least 0.99 times its largest speed, calculated from the commands. This is not the measure of section 3.3. The largest speed of the shaped reference of `mpc` is 0.97 times the limit (rake, `kick`).
- `mpc` asks for up to 1.05 times a speed limit on the hydraulics (rake, `turn6`), and up to 1.007 times on the lag boat. "Asked" is (command - angle) / 0.1 s, as in section 3.3.
- No surface angle is at an end of its travel. The lowest rake angle is -2.7 deg, so no flight came near the cycle at -4.0 deg of the new pair, or near the old one at -3.6 deg.
- With the chosen pair the values of this table are the same within 0.03 deg and 0.02 s, and the largest speed asked by `mpc` is 1.05 times the limit too. The lowest junction pressures of the next table are the same within 0.3 bar, and the pump flows within 0.01 l/min.

| New FMU (`kv` 5, `kpf` 1.5e-12) | `hold` | `height` | `speed` | `kick` | `turn6` |
|---|---|---|---|---|---|
| Lowest junction pressure, bar, `mpc` / `lqi` | 249.6 / 249.6 | 225.9 / 208.3 | 249.4 / 248.5 | 213.5 / 200.4 | 208.3 / 197.5 |
| Largest pump flow, l/min, `mpc` / `lqi` | 3.0 / 3.0 | 25.0 / 26.7 | 3.1 / 4.2 | 26.6 / 26.6 | 26.6 / 26.7 |

- The pump is near its largest flow (26.7 l/min) in `kick` and `turn6` with the two strategies.

### 4.5 Files

The chosen pair: `<W>/task9/` (the logs of the export and the checks, `compare_bench.log`), the flights `<W>/runs/hyd_mpc_kv4` and `hyd_lqi_kv4`, the tables `hyd_kv4_table.txt` and `hyd_kv4_compare.txt`, and `<W>/task9/b/rows.py`. The others: `<W>/task4/bench/` and `<W>/task4/table.py` (the 40 pairs), `<W>/task4/stiffness.txt`, `<W>/task4/leak/` (growth: `growth_8ba84a0f.log` and `growth_0b0bd0c2.log`; long run, equal outputs, AddressSanitizer), `<W>/runs/hyd_mpc_base`, `hyd_mpc_new`, `hyd_lqi_new`, `hyd_lqi_oldgains` (the flights), and the tables `<W>/runs/hyd_base_table.txt`, `hyd_new_table.txt` and `hyd_compare.txt`. The 10 Hz part over the time: `<W>/task4/lateral.py`. A flight:

```
<W>/tmp/fly.sh poc_hydraulic mpc|lqi hold|height|speed|kick|turn6 <file.fmu> <S> <out folder>
```

## 5. The search for other settings, and flights with one of them

The question: does a shorter lag of the loop, or another weight, make the MPC better? **Decision, 2026-12-24: today's values stay** (`T` 0.1 s, `command` 5 deg, `servo_rate` 10 deg/s).

### 5.1 What was searched

`scripts/poc_mpc_search.py`. No hydraulics and no HS plant: the MPC flies its own model.

| Variable | Values |
|---|---|
| `T`, the lag of the servos in the model of the MPC, s | 0.1, 0.07, 0.05, 0.03 |
| `command`: what counts as a large distance of a command from its target, deg | 2.5, 5, 10 |
| `servo_rate`: what counts as a large speed of a servo, deg/s | 5, 10, 20 |
| Real lag of the plant, over `T` | 0.5, 1, 2 |

- 36 settings, 3 real lags, 4 flights (`height`, `speed`, `kick`, `turn6`, 65 s): 432 flights.
- The plant is the model of the MPC with the real lag and a hard speed limit of the servos. The command is one period late.
- The steady-state target arrives one period after it was asked for. In the first model flights it took two periods. This is optimistic, and equal for all settings.
- Check: today's setting at real lag 1 agrees with the first model flights, moved by one period: the height differs by at most 0.002 mm (`height`) and 0.7 mm (`turn6`).

**The rule**, written before the results. A setting is good when each flight ends in the air and its lateral commands die out, at the three real lags. Its error is the mean height error of `height` and `turn6` (20 to 65 s) at the worst real lag. It takes the place of today's when it is at least 10 % better. Settings within 10 % of the best are equal (a choice), and the one with the smallest sum of the angle speeds is taken.

### 5.2 The results

Today's setting and the best five by the rule. The error is at the real lags 0.5 / 1 / 2 times `T`; the worst is 2 for all 36. The last three columns are at real lag 2.

| `T`, `command`, `servo_rate` | Error, mm | Sum of the angle speeds, deg/s (largest of the three lags) | `turn6`: lowest height, in the turn / in the 5 s after, mm | 90 % of `height` / `speed` / turn in, s | Overshoot of `height`, % |
|---|---|---|---|---|---|
| 0.1, 5, 10 (today) | 2.185 / 2.309 / 2.903 | 0.811 | -32.9 / -57.6 | 1.00 / 7.54 / 1.31 | 14.2 |
| 0.03, 2.5, 20 (the rule takes it) | 2.445 / 2.472 / 2.567 | 0.742 | -31.5 / -58.1 | 1.00 / 7.54 / 1.49 | 4.7 |
| 0.03, 5, 20 | 2.403 / 2.444 / 2.587 | 0.862 | -31.5 / -65.7 | 0.95 / 7.54 / 1.34 | 7.5 |
| 0.05, 2.5, 20 | 2.319 / 2.368 / 2.588 | 0.770 | -34.1 / -61.7 | 0.96 / 7.54 / 1.41 | 6.9 |
| 0.03, 10, 20 | 2.400 / 2.447 / 2.608 | 0.939 | -32.2 / -67.6 | 0.94 / 7.55 / 1.29 | 8.6 |
| 0.07, 2.5, 20 | 2.264 / 2.321 / 2.634 | 0.802 | -35.5 / -63.4 | 0.95 / 7.55 / 1.38 | 8.6 |

- **Edges:** the setting that the rule takes is at the end of the range in all three variables. The range was not extended.
- The speed step does not change: 7.54 to 7.61 s to 90 % in all flights.
- With `T` 0.1 s the best is `command` 2.5, `servo_rate` 20: 2.714 mm, 6.5 % better than today's, so below the 10 %.

**Why the setting of the rule is not taken:**

- It is 11.6 % better at real lag 2, but 7 % worse at 1 and 12 % worse at 0.5.
- The real lag is relative to `T`, so the rule compares different actuators: two times `T` is 0.2 s for today's and 0.06 s for `T` 0.03 s.
- At the same real lag in seconds, with today's weights, the longer `T` in the model is better: at 0.05 s, `T` 0.1 has 2.185 mm and `T` 0.05 has 2.417 mm; at 0.1 s, 2.309 and 2.721 mm. So the search shows no gain from a shorter `T` in the model. A faster real loop helps a little: with `T` 0.1 s in the model, a real lag of 0.05 s gives 2.185 mm and 0.1 s gives 2.309 mm (5 %).
- It does not make the dip after `turn6` smaller.
- It needs an FMU with a loop of 0.03 s, which does not exist.

### 5.3 What the search cannot judge

- **"36 of 36 good" is no evidence of stability.** 338 of the 432 flights pass the check of the 10 Hz part only because it is below the floor of 0.00001 deg. The check can fail: with today's setting and a real lag of 1 s (10 times `T`), `turn6` does not die out (10 Hz part 0.0083 deg, change of a command in one period 0.35 deg, height error 168 mm). With 2 s the hull is also in the water. But `kick` at 1 s still counts as good, with a height error of 13.5 mm: the check reads the lateral commands only.
- **It has no hydraulics and no error of the model** but the lag and the speed limit. So it has no constant errors, and a difference of some millimetres in the mean error is not a result for the boat. Section 5.4 shows this.

### 5.4 Flights with `servo_rate` 5 on the hydraulics

In the search `servo_rate` 5 made the dip after `turn6` smaller, so it was flown: `mpc`, `poc_hydraulic`, the FMU `0b0bd0c2` (`kv` 5, `kpf` 1.5e-12), the five flights, one time each. It was not flown with the rake pair of today. The setting was read back from the solver in flight. The columns `mpc` 10 and `lqi` are the flights of section 4.4 with the new gains.

| | `mpc` 10 (today) | `mpc` 5 | `lqi` |
|---|---|---|---|
| Calm flights / plans not accepted | 5 of 5 / 0 | 5 of 5 / 0 | 4 of 5 / - |
| `turn6`: lowest height, in the turn / in the 5 s after, mm | -24.6 / -49.7 | -21.8 / -37.9 | -12.3 / -14.4 |
| Mean height error, 20 to 65 s, `height` / `turn6`, mm | 3.43 / 3.48 | 4.32 / 4.05 | 3.87 / 1.09 |
| `hold`: height error at the end, mm | -0.15 | -0.33 | 0.00 |
| Largest height error in the first 5 s, mm (`lqi` is given the trim of the plant, section 6.1) | 3.7 | 5.5 | 0.06 |
| `turn6`, 35 to 40 s: height error, mm / turn rate, deg/s | -4.5 / 6.129 | -6.1 / 6.168 | 0.0 / 5.983 |
| 90 % of `height` / `speed` / turn in / turn out, s | 1.04 / 7.71 / 1.39 / 1.60 | 1.26 / 7.79 / 1.49 / 1.70 | 0.71 / 2.76 / 0.50 / 0.50 |
| Overshoot, the same order, % | 7.9 / 1.9 / 2.2 / 0 | 7.6 / 1.9 / 2.8 / 0 | 30.6 / 14.6 / 9.6 / 3.9 |
| Largest pitch, `height` / `turn6`, deg | 0.34 / 0.21 | 0.30 / 0.22 | 1.19 / 0.74 |
| Largest roll, `kick` / `turn6`, deg | 2.11 / 7.39 | 1.88 / 7.46 | 2.76 / 8.54 |
| Largest speed asked, times the limit, flap / rake / yaw | 1.02 / 1.05 / 1.04 | 0.69 / 1.05 / 1.04 | 7.3 / 16.8 / 16.9 |
| Largest pump flow, `height` / `kick` / `turn6`, l/min | 25.0 / 26.6 / 26.6 | 10.9 / 18.6 / 26.6 | 26.7 / 26.6 / 26.7 |
| Lowest junction pressure, the same order, bar | 226 / 214 / 208 | 242 / 226 / 209 | 208 / 200 / 198 |

- The solve time does not change: in `turn6` 17.5 ms (mean) and 19.3 ms (99 %). The largest, 48.8 ms in `hold`, is the long tick of section 2.3.
- The mean height error of `height` and `turn6` together is 21 % larger, and the dip after the turn is 11.8 mm smaller. It stays 2.6 times that of `lqi`.
- **Against the search** at real lag 1: the times of the steps agree within 0.07 s for `height` and the turn in. The dip after the turn was to be 15.9 mm smaller; it is 11.8 mm. The mean error of `turn6` was to be 11 % smaller; it is 17 % larger. The flights have constant errors that the search does not have.

**An option:** `servo_rate` 5 is a change of one weight and needs no new FMU. It is worth its price only if the dip after a turn is more important than the height error in general and the speed of the steps.

### 5.5 Files

`<W>/task5/`: `table.txt` (all 36 settings), `details.txt` (the best five at each real lag), `search/` (each flight: numbers and series), `bad/` (the flights with a real lag of 5, 10 and 20 times `T`, `extra.py`), `check_task2.txt`, `compare_sr5.txt` (all numbers of section 5.4), `node_sr5.py` and `fly_sr5.sh` (how `servo_rate` 5 was set). The flights with `servo_rate` 5 are in `<W>/runs/hyd_mpc_sr5`. Search: 20 min on 12 processes, largest memory 8.9 GB.

```
FCS_SANDBOX2=<FS2 checkout> pixi run python scripts/poc_mpc_search.py run --out <folder> --workers 12
pixi run python scripts/poc_mpc_search.py table --out <folder>
<W>/task5/fly_sr5.sh hold height speed kick turn6
```

Commits: HS `3fb28480` and `e77f1571` (the search), `0e87152b` (its checks; today's `turn6` flown again gives equal numbers), FS2 `c0f987f4`.

The search needs FS2 `d2321a56` or later since then: the correction of the reset (section 1) makes a new target driver at each start, and the script puts its executor in after it. With FS2 `b23ef2cf` the 12 flights of today's setting are bit equal to those of the search (`<W>/task9/d/same.txt`).

## 6. A weaker flap

Date: 2026-12-24. The question: how much flap lift can the boat lose before the controllers stop to be good? The controllers do not change and do not know of the loss. Only the plant has the weaker flap.

**Result:** on the POC there is no new failure down to a factor of 0.65, the lowest that was flown, in calm water, one flight each. The limit was not found. `mpc` passes the rule in all its flights. `lqi` in `speed` is open at 1 and 0.8 (section 6.5).

### 6.1 The method, and what it does not change

`scripts/weak_flap_store.py` makes the section tables of the plant again: `cl(flap) = cl(0) + factor (cl(flap) - cl(0))` at each setting, Reynolds number and incidence. In the HS solver the lift slope of the flap of the front foil falls by the same factor:

| Factor | POC, 25 kt, N/rad | Ratio | MiniPOC, 6 m/s, N/rad | Ratio |
|---|---|---|---|---|
| 1 | 1.729e6 | 1 | 7162 | 1 |
| 0.8 | 1.383e6 | 0.800 | 5730 | 0.800 |
| 0.65 | 1.124e6 | 0.650 | 4656 | 0.650 |

- **Not changed: the tables of the drag, of the moment `cm` and of the hinge moment of the flap.** They stay those of a sealed flap at each node. A real gap changes them too. The hinge moment that the solver reads does change: it reads it by the lift, and the lift at one incidence and flap angle is another one. Main foil, incidence 0, factor 0.65: about 3 % smaller at 5 deg, 45 % larger at -9 deg (`runs/hinge.txt`). This is an effect of the method, not of a gap. So these flights say nothing about the drag of the gap or about the load of the flap actuators with a gap.
- The plant starts from a new trim with the weaker flap. **What the controllers get of this trim is not the same** (`runs/first.txt`, `hold`, port flap, factor 0.65; the plant starts at 1.886 deg):
  - `lqi` gets the steady correction. Its first commands are 1.887, 1.895 and 1.889 deg. The controller node gives the command of the plant at the first tick to the strategy (FS2 `ros/controller.py:333`, from `compositions/plant_link.py:247`). `LqiStrategy.start` (`compositions/strategies.py:146`) gives it to the law, which sets its integrators to it (pycontrol `control/lqi.py:310`).
  - `mpc` does not. It sends the command of the plant one time, as its late command (`strategies.py:419`), and then its own: 1.886, 1.311, 1.293 deg. Its observer starts at zero (pycontrol `control/mpc/live.py:62`) and must find the missing lift.
  - `tracking` (MiniPOC) does not. It drops the command of the plant (pycontrol `control/mpc/tracking/controller.py:113`), and its observer starts at zero too. Its first command is -4.291 deg, the plant starts at -6.529 deg.
- **Where the real boat is:** the plan took 80 to 85 %. This is an estimate from the Toll table in `grumman1965` (Table 3.3.1.5-1), not a measurement. The table gives the flap effectiveness d(alpha)/d(delta), not the lift of the flap. Open gap over sealed gap is the ratio of the lift only if the gap does not change the lift slope with incidence. From -10 to 10 deg it is 0.82 at a flap chord of 0.15, 0.86 at 0.20, 0.88 at 0.25 and 0.89 at 0.30, the last row with a gap. The flap chord of the POC is 0.35 to 0.36, so the value for it is an extrapolation: about 0.89. The source gives a nominal accuracy of +-10 %. So 0.80 to 0.85 is not excluded. The gap of the boat was not measured.

### 6.2 The flights of the POC

`poc_hydraulic`, FMU `0b0bd0c2` (`kv` 5, `kpf` 1.5e-12), the five flights of section 1, one time each: 15 with `mpc`, 15 with `lqi`. With the rake pair of today only `hold` with `mpc` was flown at 0.8 and 0.65 (section 1); the table has the old flights.

- The flights with factor 1 are those of section 4.4 with the new gains. Check, flown again with a store of factor 1: `lqi` `speed` is bit equal (5201 true states, 1301 commands). `mpc` `turn6` is equal up to 32.1 s, and then within 0.17 mm in position: two `mpc` flights are not bit equal, because the target has its own thread.
- Each log has the factor, the hash of the tables and the trim.

The rule is that of section 3.1. "Calm" is that of the plan.

| | `mpc` 1 | `mpc` 0.8 | `mpc` 0.65 | `lqi` 1 | `lqi` 0.8 | `lqi` 0.65 |
|---|---|---|---|---|---|---|
| In the air at 65 s | 5 of 5 | 5 of 5 | 5 of 5 | 5 of 5 | 5 of 5 | 5 of 5 |
| Calm | 5 of 5 | 5 of 5 | 5 of 5 | 4 of 5 (`speed`) | 5 of 5, `speed` only by the floor (6.5) | 5 of 5 |
| Plans not accepted | 0 | 0 | 0 | - | - | - |
| Largest height error in the first 5 s, mm (`lqi` is given the trim of the plant) | 3.7 | 19.3 | 38.9 | 0.06 | 0.06 | 0.05 |
| `hold`, 60 to 65 s: height error, mm | -0.15 | -0.15 | -0.15 | 0.00 | 0.00 | 0.00 |
| `height`: 90 % after, s | 1.04 | 1.18 | 1.36 | 0.71 | 0.75 | 0.79 |
| `height`: overshoot, mm | 15.7 | 14.6 | 16.1 | 61.3 | 63.1 | 64.8 |
| `height`: last time outside 5 % of the step, s | 1.80 | 2.25 | 3.88 | 2.95 | 3.00 | 3.09 |
| `height`: mean height error, 20 to 65 s, mm | 3.43 | 4.01 | 4.84 | 3.87 | 4.10 | 4.31 |
| `speed`: 90 % after, s | 7.71 | 7.63 | 7.49 | 2.76 | 2.78 | 2.79 |
| `speed`: height error, lowest / highest, mm | -3.2 / -0.1 | -0.7 / 4.2 | -0.5 / 14.2 | -2.3 / 0.5 | -1.3 / 3.3 | -0.6 / 9.1 |
| `kick`: largest roll, deg | 2.11 | 2.12 | 2.13 | 2.76 | 2.75 | 2.75 |
| `turn6`: lowest height, in the turn / in the 5 s after, mm | -24.6 / -49.7 | -24.9 / -46.1 | -24.8 / -42.1 | -12.3 / -14.4 | -17.3 / -14.5 | -23.8 / -15.1 |
| `turn6`, 35 to 40 s: height error, mm | -4.5 | -4.6 | -4.6 | 0.00 | 0.05 | 0.12 |
| `turn6`: mean height error, 20 to 65 s, mm (3.48 in section 5.4, without the sample at 20 s) | 3.47 | 3.95 | 4.49 | 1.09 | 1.19 | 1.46 |
| `turn6`: turn rate, 90 % after, start / end, s | 1.39 / 1.60 | 1.56 / 1.76 | 1.70 / 1.93 | 0.50 / 0.50 | 0.49 / 0.49 | 0.48 / 0.48 |
| `turn6`: overshoot of the roll, start / end, deg | 0.43 / 0.38 | 0.58 / 0.53 | 0.73 / 0.68 | 1.08 / 0.72 | 1.08 / 0.68 | 1.07 / 0.63 |
| Largest pitch from 5 s on, `height` / `speed` / `turn6`, deg | 0.34 / 0.15 / 0.21 | 0.22 / 0.21 / 0.16 | 0.22 / 0.30 / 0.14 | 1.19 / 0.04 / 0.74 | 1.11 / 0.04 / 0.74 | 1.03 / 0.06 / 0.77 |

**What gets worse with `mpc`:**

- **The start.** The boat goes 19.3 mm down (at 1.25 s) and 38.9 mm down (at 1.46 s). It is again within 1 mm after 4.5 and 7.1 s (3.4 s with the full flap). These flights have the rake pair 5 / 1.5e-12 and the start before the correction of section 1. Flown again with the correction and the pair 4 / 1e-12: 19.3 and 38.8 mm, within 1 mm after 4.5 and 7.0 s.
- At 0.65 the steps of the height and of the turn are 0.3 s slower, the height step swings longer, and the roll overshoots 0.3 deg more.
- The dip after the turn gets smaller, 49.7 to 42.1 mm. The cause was not looked for.

**What gets worse with `lqi`:** the dip in the turn, 12.3 to 23.8 mm, and the height error in `speed`. Its small error at the start does not show that it can find the missing lift, because it is given the steady correction (section 6.1).

What `lqi` finds itself is the change of the correction after a step (`runs/speed_end.txt`). In `turn6` at 0.65 the flap is at 1.89 deg before the turn and at 3.30 deg in it (1.22 and 2.19 deg with the full flap), so it adds 0.44 deg more, and the mean height error at 35 to 40 s is 0.12 mm. The full correction from zero, as `mpc` must find it, was not flown with `lqi`.

### 6.3 The travel and the speed that are left

The flap travel is -9 to 15 deg. The smallest distance to each end, in the whole flight, deg, lower end / upper end:

| | `mpc` 1 | `mpc` 0.8 | `mpc` 0.65 | `lqi` 1 | `lqi` 0.8 | `lqi` 0.65 |
|---|---|---|---|---|---|---|
| Flap angle in `hold` | 10.2 / 13.7 | 10.3 / 13.2 | 10.4 / 12.4 | 10.2 / 13.8 | 10.5 / 13.5 | 10.9 / 13.1 |
| Flap angle in `height` | 10.1 / 11.3 | 10.3 / 10.8 | 10.4 / 10.3 | 9.6 / 9.5 | 10.1 / 9.1 | 10.6 / 8.4 |
| Flap angle in `speed` | 8.8 / 13.7 | 8.8 / 13.2 | 8.7 / 12.4 | 8.7 / 13.8 | 8.7 / 13.5 | 8.6 / 13.1 |
| Flap angle in `kick` | 9.2 / 12.9 | 9.4 / 12.5 | 9.7 / 12.1 | 8.4 / 11.9 | 8.6 / 11.5 | 8.7 / 11.0 |
| Flap angle in `turn6` | 7.3 / 11.6 | 7.4 / 11.1 | 7.6 / 10.5 | 6.5 / 9.4 | 6.4 / 8.7 | 6.4 / 7.9 |
| Flap command, smallest of the five flights | 7.1 / 11.1 | 7.2 / 10.7 | 7.5 / 10.2 | 0.0 / 0.8 | 0.5 / 0.5 | 1.1 / 0.2 |
| Rake angle in `turn6` (travel -4 to 10) | 1.4 / 7.5 | 1.2 / 7.3 | 0.9 / 7.2 | 1.3 / 5.3 | 0.9 / 5.3 | 0.7 / 5.1 |
| `turn6`: at the speed limit, flap / rake / yaw, s | 0 / 0 / 0 | 0 / 0 / 0 | 0 / 0 / 0 | 0.49 / 1.73 / 0.91 | 0.50 / 2.00 / 0.88 | 0.54 / 2.12 / 0.88 |
| `turn6`: command at an end, flap / rake / yaw, s | 0 / 0 / 0 | 0 / 0 / 0 | 0 / 0 / 0 | 0.05 / 0.75 / 0.10 | 0 / 0.85 / 0.10 | 0 / 0.95 / 0.10 |

- No surface angle is at an end of its travel. The flap angle of `mpc` keeps at least 7.3 deg to each end, that of `lqi` 6.4 deg. So in these flights the travel of the flap is not what limits.
- The rake goes nearer to its lower end in `turn6`: -3.06 deg with `mpc` and -3.32 deg with `lqi` at 0.65. With these gains (`kv` 5, `kpf` 1.5e-12) the model has a cycle at -4.0 deg; with those of today it has none (section 4.1).

### 6.4 What the observer finds

The mean of 15 to 20 s, straight flight. Heave is positive down, so a positive value is missing lift.

| | 1 | 0.8 | 0.65 |
|---|---|---|---|
| Flap angle, deg | 1.219 | 1.528 | 1.883 |
| Factor times flap angle, deg | 1.219 | 1.222 | 1.224 |
| Observer, heave, N | 1367 | 9368 | 18538 |
| More than with factor 1, N | - | 8001 | 17171 |
| Missing lift, (1 - factor) x slope of section 6.1 x flap angle, N | 0 | 9219 | 19891 |
| Observer over missing lift | - | 0.87 | 0.86 |
| Observer, pitch, N m | -2933 | -8107 | -13985 |

- The boat needs the same lift, so the flap goes to 1/factor of its angle. This also shows that the plant had the weaker flap.
- The observer finds 86 to 87 % of the missing lift of the front foil. The two are not the same quantity: the observer sees the whole boat through its own model. Its heave grows by 25.9 kN for each deg that the flap goes further, and the slope of section 6.1 is 30.2 kN/deg. The cause of the difference was not looked for.
- The estimate leaves the constant height error as it was: -0.15 mm at each factor.
- The limit of the observer in heave is 73.6 kN (FS2). The largest value in these flights is 27.0 kN (`height`, 0.65).

### 6.5 The lateral mode

- **`mpc`:** no 10 Hz cycle at any factor: below 0.000001 deg at the end of each flight.
- **`lqi` in `speed`:** the 10 Hz cycle of section 4.4 is there with the full flap, so it is not an effect of the weaker flap. It gets smaller:

| Factor | 10 Hz part at the end, deg | Growth, 45 to 64 s, 1/s |
|---|---|---|
| 1 | 0.0036 | 0.00: it stays |
| 0.8 | 0.00006 | 0.10: it still grows |
| 0.65 | 0.00000006 | dies out |

  At 1 the flight is not calm. At 0.8 it counts as calm only because the change is below the floor of 0.001 deg, a choice of the script that the rule of the plan does not have. It still grows at 65 s, so a longer flight can have the cycle. `lqi` in `speed` is open at 1 and 0.8.
- In `hold` with `lqi` the 10 Hz part of the start dies out faster: the time constant is 20, 3.7 and 2.5 s. Inference: less flap lift is less gain in the loop.

### 6.6 The solve time

Mean 17.5 to 17.9 ms in the ten flights with 0.8 and 0.65. One tick is above the period of 50 ms: 51.0 ms in `turn6` at 0.65. It is the long tick of section 2.3, which also made 47 to 49 ms in six other `mpc` flights of this section (one of them with factor 1).

### 6.7 The MiniPOC: a mild test

`tracking`, the lag plant, 65 s, 6 m/s, controller point at 0.20 m. `height` is +0.05 m and `speed` is +1 m/s at 20 s, as in `minipoc_loop.md`. With factor 1 the flight `hold` is bit equal to one with the normal tables.

| Factor | 1 | 0.8 | 0.65 |
|---|---|---|---|
| In the air / calm, of 3 flights | 3 / 3 | 3 / 3 | 3 / 3 |
| Plans not accepted, `hold` / `height` / `speed`, of 1301 | 0 / 1 / 1 | 0 / 1 / 1 | 0 / 1 / 1 |
| Flap angle at the start, deg (end of the travel -7) | -4.25 | -5.31 | -6.53 |
| Largest height error in the first 5 s, mm | 2.2 | 11.7 | 23.3 |
| `height`: 90 % after, s / overshoot, mm | 0.44 / 2.2 | 0.49 / 1.2 | 0.57 / 3.0 |
| `speed`: height error, lowest / highest, mm | -12.1 / 1.7 | -8.1 / 1.1 | -4.8 / 4.6 |

- The error at the start is that of a controller which must find the missing lift: `tracking` is not given the trim of the plant (section 6.1). Compare it with `mpc`, not with `lqi`.
- `tracking` is good at each factor. **But it is a mild test:** `tracking` pulls the flap to 0 and carries the boat with the pitch (-2.9 deg). In steady flight at 6 m/s the flap is within 0.01 deg of 0, and at flap 0 the factor changes nothing. Only the start and the steps use the flap, at most 2.5 deg from 5 s on.
- **Open: the MiniPOC with `lqi`.** It holds pitch 0, so it needs the flap of the trim: -6.53 of -7 deg at 0.65. It was not flown with a weaker flap.

### 6.8 Limits

- Calm water, 25 to 27 kt, one height, one direction of turn, one flight for each case. No waves: there the flap works more.
- The factor is the same for all flap angles, up and down, and for the two sides. A real gap can have another effect at large angles.
- A factor below 0.65 was not flown.
- The start does not compare `mpc` and `lqi` (section 6.1). Not flown: `lqi` from a wrong first command.

### 6.9 `lqi` keeps its gains

`T` stays 0.1 s (section 5), so the gains of `lqi` do not change (Task 7 of the plan).

### 6.10 Files

`<W>/weak-flap/`: `stores/` (the tables with `weak_flap.json`), `runs/poc_*` and `runs/mini_*` (the flights; `*.proof` and the logs name the factor), `runs/poc_table.txt`, `runs/more.txt` and `runs/mini_table.txt` (all numbers), `runs/bits_poc.txt`, `slopes.txt`. The two flights of section 1 with the corrected start: `<W>/runs/weak_b23ef2cf` (`dips.txt`), the check flights `<W>/runs/final_b23ef2cf`, the scripts `<W>/task9/d/`. Commits: HS `8eff6529`, FS2 `c0f987f4`.

```
pixi run python scripts/weak_flap_store.py --store <S> --out <new store> --factor 0.8
<W>/weak-flap/fly_poc.sh mpc|lqi 1|0.8|0.65 hold|height|speed|kick|turn6
<W>/weak-flap/fly_mini.sh hold|height|speed <store> <out folder>
```

## 7. Limits

- The true state goes to the controller. There is no noise, no sea and no wind.
- One speed (and the step of 2 kt), one height (and the step of 0.2 m) and one direction of turn. Most flights were made one time.
- The times of section 2 are those of one computer with no other work. The time of the tick on the target was not measured.
- `lqi` and `mpc` are not compared at the same delay: only the `mpc` command is 0.05 s late.
- The hydraulics are a model with placeholder values. The gains fit this model and not the boat.
