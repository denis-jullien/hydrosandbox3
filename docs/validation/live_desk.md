# The checks of the live desk (slice 1)

Design: `docs/superpowers/specs/2026-12-18-live-desk-design.md`. Plan:
`docs/superpowers/plans/2026-12-18-live-desk-slice1.md`. Branch `live-desk`, base `main`
1b8c9843. This record holds the results of the checks and measurements of the plan. Each section
names its commands. The raw data, the logs and the analysis tools are in
`~/claude-scratch/2026-12-18/live-desk/` (not in the repository). Machine: one Linux computer,
pixi 0.81.0. The environment `ros` has Python 3.14.11 and Warp 1.20.1.

## 1. The late-step bursts of the MiniPOC loop with no page (Task 1)

Design 4 and 12 (open point 13): late steps came in bursts at 10 to 20 s of sim time, also with
no page. The studio live record (`docs/validation/studio_live.md`, sections 2.2, 5.1 and 5.5) has
runs with no page with 0, 3, 4, 6 and 320 late steps in 60 s; most late steps of each run are in
the window 10 to 20 s; run C2 (no page) had 319 late steps in that window and its largest step
was 8.84 ms. This section looks for the cause. It measures only: no change of the plant.

A late step: the definition of the plant node and of `ros/scripts/loop_gate.py`. A step is late
when the step and the publication of its messages end after the end of its timer period (5 ms)
(`hs_plant/plant_node.py:216-235`, `_step_and_publish`).

### 1.1 The events of the MiniPOC trim loop between 5 s and 25 s

The loop: `ros/src/hs_plant/launch/loop.launch.py` (the plant node, the M7 stand-in and the trim
controller, each in its own process), `vessels/minipoc/plant.py` (calm water: the run file gives
no sea), the gate `realtime` of `loop_gate.py`: `/fcs/plant/reset` after the first step of the
plant (`loop_gate.py:362-365`), then 60 s of sim time of epoch 1. "Sim time" below is the time of
epoch 1.

Events of the code (each can occur one time in the window, or not at all):

| Event | Where | In the window? |
| --- | --- | --- |
| Load of the drag tables and of the trim from the store | `vessels/minipoc/plant.py` (`hs.build(..., store=...)`, `trim_problem(...).solve`), in `load_run` of each node (`plant_node.py:144`) | No: before the timer starts |
| Warp kernel build or module load | the warm step `plant_node.py:190-194` (`Plant.warm`, `plant/core.py:223-231`), before the timer | No: the warm step took 188 to 193 ms in runs 2 to 5 and 4844 ms in run 1 (the first run on the new environment), each before the epoch. The launch logs have no Warp line after it. The largest step of each epoch is 4.38 to 5.87 ms (1.2), far below one build |
| Fade of the sea | `plant/core.py:150` (a fade that is done before the start), `core.py:233-239` (a reset keeps the sea, with no fade) | No: calm water, no `/fcs/sea` message in this gate (no `--change-at`) |
| The plant waits for the first command; the stand-in leaves the fallback | `plant/core.py:10`; `trim_controller.py:32-35`; the status `hs_m7_standin: mode` | No: "setpoints used" from 0.11 s of sim time in each run |
| The controller | `trim_controller.py:83-92`: the same `u` (the trim) for each state | No event |
| `/diagnostics` of the plant | `plant_node.py:213-214` (each 1 s of wall time, `diagnostics.py:7-8`), `plant_node.py:262-265` (at a change of the health kinds or notes, at most 10 per s, `diagnostics.py:10-13`) | Yes: more messages at the changes of the health kinds (below) |
| Python garbage collection | No call of `gc` in `src/hydrosandbox` on the plant path (the only call is `project/sensitivity.py:582`) or in `ros/src`. The thresholds of the environment are the defaults (2000, 10, 10) | Not known: a collection can occur at any step; the probe has no hook in the plant to see it |
| Log files | The plant node writes "warm step" one time (`plant_node.py:194`) and "command refused" at most one time per s (`plant_node.py:285-287`); the launch has no log rotation | No: the five launch logs have only the start lines (zenoh configuration warnings) and the warm step; 0 lines "command refused" |
| The engine makes the preconditioner again (`solver/surface.py:43-48`, `PRECONDITIONER_MADE_AGAIN_KIND`) | the device step, on a missed band | No: 0 statuses `hs_plant: preconditioner_made_again` in the five runs |

Events of the state of the craft (from the statuses on `/diagnostics` and from `/fcs/mpc/state`
of the five runs of 1.2; the times are the stamps of the messages, so each time is within one
message of the event; they are the same in the five runs to 0.005 s):

| Sim time, s | Event |
| --- | --- |
| 6.77 to 8.17 | Radar kinds `radar_coasting`, `radar_out_of_range`; from 8.17 s to the end `radar_housing_under_water` |
| 7.08 | The craft leaves the band of the trim (down position more than 0.05 m from the trim; `in_band_until_s` of the gate). The trim controller has no feedback |
| 7.75 | `wake_on_plane` (one message) |
| 11.17 to 18.82 | `speed_outside_range`: the surge speed is above 8 m/s, the end of the speed range of the solve. Largest 14.7 m/s at 15.32 s |
| 11.88 to 18.30 | `propeller_advance_ratio` |
| 12.48 to 17.66 | `section_reynolds`: the Reynolds number of strips of the front strut and the front foil is outside the axis of their drag table |
| 13.00 to the end | `wave_table_end`: reads of the wave table outside its range |
| 13.12 to 17.13 | `hinge_reynolds_outside` |
| 20 | The craft is 69.6 m down (NED down position of the body origin); at 60 s 97.2 m, at 6.70 m/s |

### 1.2 Five runs with the probe

Script: `ros/scripts/burst_probe.py` (its docstring has the full method). One run is the gate
`realtime` of `loop_gate.py` (`gate_realtime`; MiniPOC run file, `controller:=trim`, the default
of the launch file; no sea; 60 s of sim time of epoch 1), with windows of 10 s of sim time. Beside
the gate the probe records `nvidia-smi` each 100 ms (SM and memory clocks, power, temperature,
P-state, GPU use), and at 10 Hz `/proc/pressure/cpu` and `/proc/pressure/io`, the
`scaling_cur_freq` of each CPU, the context switches and the CPU time of the plant node process,
and at 1 Hz the five processes of the machine with the most CPU time. It adds no hook to the
plant. All times are on `time.monotonic`.

Command of one run:

```sh
HS_STORE=~/claude-scratch/2026-12-15/ros-node/store \
  systemd-run --user --scope -q -p MemoryMax=16G -p MemorySwapMax=0 \
  pixi run -e ros python ros/scripts/burst_probe.py --folder <folder> --label <label>
```

Five runs, one at a time, 2026-12-18 14:19 to 14:26, on 1b8c9843 with `burst_probe.py` added. No
page, no tap, no other task of the plan. The desktop, Zed, the Chrome of the person and other
sessions ran on the machine. Raw data: `~/claude-scratch/2026-12-18/live-desk/burst/r1` to `r5`
(`burst_<label>.json`, `realtime_<label>.json`, the launch log). In each run the three loop
processes held 776 MiB of GPU memory each.

Limits of the method:

- The plant gives no wall time for each step. The resolution is one `/diagnostics` message of the
  plant: one each 1 s of wall time, and about one each 0.1 s while its health kinds change. The
  late steps are placed in the interval between two messages.
- The context switches come from `/proc/<pid>/status`: those of the main thread of the plant
  process only (the thread that makes the steps; `rclpy.spin` with one thread).
- The probe ran in each run (no run without it): its cost is in each run. In the gate process it
  reads `/proc` each 1 s.

| Run | Load before (1, 5, 15 min) | GPU free before, MiB | Steps | Late steps | Mean step, ms | Mean publication, ms | Largest step, ms | Largest publication, ms | Sim s / wall s |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| r1 | 3.00, 1.65, 1.17 | 11213 | 12,100 | 6 | 3.090 | 0.199 | 5.87 | 0.460 | 60.51 / 60.51 |
| r2 | 1.17, 1.43, 1.14 | 11213 | 12,101 | 1 | 3.086 | 0.196 | 4.38 | 0.551 | 60.51 / 60.51 |
| r3 | 2.81, 2.10, 1.41 | 11213 | 12,098 | 2 | 3.095 | 0.198 | 4.67 | 0.636 | 60.49 / 60.50 |
| r4 | 3.92, 2.93, 1.78 | 11165 | 12,100 | 10 | 3.098 | 0.194 | 5.13 | 0.511 | 60.51 / 60.51 |
| r5 | 2.62, 2.88, 1.85 | 11165 | 12,101 | 3 | 3.102 | 0.198 | 4.87 | 0.720 | 60.51 / 60.51 |

Late steps and mean step, ms, in windows of 10 s of sim time:

| Window, s | r1 | r2 | r3 | r4 | r5 |
| --- | --- | --- | --- | --- | --- |
| 0 to 10 | 2, 3.304 | 1, 3.299 | 2, 3.300 | 0, 3.326 | 0, 3.330 |
| 10 to 20 | 4, 3.230 | 0, 3.226 | 0, 3.215 | 8, 3.264 | 3, 3.244 |
| 20 to 30 | 0, 3.007 | 0, 3.043 | 0, 3.006 | 0, 3.005 | 0, 3.025 |
| 30 to 40 | 0, 2.992 | 0, 2.998 | 0, 3.016 | 1, 3.000 | 0, 3.038 |
| 40 to 50 | 0, 2.999 | 0, 2.988 | 0, 3.039 | 0, 2.997 | 0, 3.004 |
| 50 to 60 | 0, 3.028 | 0, 2.985 | 0, 3.015 | 1, 3.018 | 0, 2.999 |

The intervals with late steps (the sim time of the message at the end of the interval; late
steps, steps in the interval, largest step, mean step):

| Run | Intervals |
| --- | --- |
| r1 | 0.11 s: 2 of 21, 5.87 ms, 3.429 ms; 14.12 s: 3 of 201, 5.23 ms, 3.629 ms; 17.14 s: 1 of 201, 4.71 ms, 3.540 ms |
| r2 | 3.13 s: 1 of 201, 4.31 ms, 3.314 ms |
| r3 | 1.12 s: 2 of 201, 4.67 ms, 3.325 ms |
| r4 | 14.12 s: 5 of 201, 5.13 ms, 3.661 ms; 16.13 s: 2 of 201, 4.71 ms, 3.518 ms; 17.66 s: 1 of 107, 4.25 ms, 3.655 ms; 38.41 s: 1 of 201, 4.88 ms, 3.014 ms; 57.49 s: 1 of 201, 3.34 ms, 3.043 ms |
| r5 | 15.13 s: 2 of 201, 4.87 ms, 3.533 ms; 17.66 s: 1 of 105, 4.62 ms, 3.622 ms |

No run had a burst of the size of the studio live record (37 or 320): the five runs have 1 to 10
late steps. 15 of the 22 late steps are between 13.1 and 17.7 s of sim time (r1, r4, r5), 5 are
in the first 3.2 s, 2 are later than 30 s.

The mean step in intervals of 1 s of sim time has the same form in the five runs (the full table
is `burst/step_profile.txt`): 3.27 to 3.36 ms from 0 to 9 s; 2.79 to 2.87 ms at 11 to 12 s;
3.44 to 3.66 ms at 13 to 18 s (the highest of the epoch); 2.65 to 2.71 ms at 19 to 20 s; 2.97 to
3.09 ms from 21 to 60 s. Why the mean step at 0 to 9 s (3.27 to 3.36 ms, also in the core alone,
below) is higher than at 21 to 60 s is not explained: no drag events occur there.

#### The step of the core alone

The same run file, the plant core with no ROS (`Plant`, the command of the trim, one `offer`,
`warm`, then `step` 6000 times: 30 s of sim time), in one process of the environment `ros`. Two
runs: the wall time of each step (`perf_counter_ns`), and the same with wrappers that time
`DragCheck._events` and `HingeCheck._events` of `sim/validity.py` in that process only (the
files of the plant did not change). Tools: `burst/tools/offline_profile.py`,
`burst/tools/offline_checks.py`; output `burst/offline_time.txt`, `burst/offline_checks.txt`,
and a cProfile of the steps of 13 to 18 s and of 25 to 30 s in `burst/offline_profile.txt`.

| Sim time, s | Mean step, ms | `DragCheck._events`, ms per step | `HingeCheck._events`, ms per step | Steps with drag events |
| --- | --- | --- | --- | --- |
| 0 to 7 | 3.28 to 3.32 | 0.022 | 0.002 | 0 |
| 11.0 to 12.0 | 2.65 to 2.71 | 0.022 | 0.002 | 0 |
| 12.5 to 17.5 (each 0.5 s) | 3.41 to 3.63 | 1.038 to 1.082 | 0.04 to 0.13 | 100 of 100 |
| 18.5 to 19.5 | 2.54 to 2.71 | 0.022 | 0.002 | 0 |
| 20 to 30 | 2.98 (mean) | 0.022 | 0.002 | 0 |

- The steps with drag events are 1163 steps from 12.475 s to 18.285 s: the same steps as the
  health kind `section_reynolds` (each step with one has the other). Their mean step is
  3.501 ms, with 1.050 ms in `DragCheck._events` and 0.099 ms in `HingeCheck._events`.
- `speed_outside_range` starts at 11.0 s and ends at 19.3 s: at 11.0 to 12.0 s and at 18.5 to
  19.5 s it is present and the step is 2.54 to 2.71 ms, the lowest of the run. `wave_table_end`
  stays from 13 s to the end, where the step is 2.98 ms. So these two kinds do not line up with
  the high step; `section_reynolds` does.
- The core alone gives the same form as the steps of the plant node (3.41 to 3.63 ms at 13 to
  18 s against 3.44 to 3.66 ms): the higher step is in `Plant.step`, not in ROS.
- The tail of the core alone (the largest step of each 1 s, `burst/offline_time.txt`): 3.47 to
  3.67 ms at 12 to 18 s; 3.30 to 3.84 ms at 0 to 9 s; 2.98 to 3.19 ms at 20 to 30 s. No step of
  the core alone is above 3.9 ms, so 0 steps of the core alone reach the 5 ms of a late step,
  inside and outside 12.475 to 18.285 s. The host path moves the whole step up by about 0.5 ms;
  it does not make a wider tail in the core alone. So the link between the host path and the
  late steps is shown through the mean step and the margin only (1.3); each late step needs a
  delay that is not in the step of the core alone.

The chain (from a stack of the first step with drag events): `Plant.step`
(`plant/core.py:217`) → `advance` (`sim/advance.py:1485`, `drag_lines`) →
`Simulator._trim_drag_lines` (`sim/simulator.py:1477`) → `DragCheck.captive_lines`
(`sim/validity.py:411`) → `DragCheck._events`. In `_events` the short test
(`validity.py:324-329`) returns at once when each strip is inside the ranges of its table. When
a strip is outside (here the Reynolds number), it reads the drag of all strips on the host in
fp64 (`read_strip_drag`, `solver/drag_tables.py:515`; 8000 calls of `read_branch`,
`drag_tables.py:191`, in 1000 steps) and makes the events (`validity.py:330-353`). The cProfile puts
`read_strip_drag` first in the steps of 13 to 18 s; it is not in the steps of 25 to 30 s.

#### The probe in each late interval

The resolution of the probe: one sample each 100 ms (`/proc`, CPU frequency, `nvidia-smi`) and
one list of processes each 1 s. A late step needs about 1.3 ms more in one period of 5 ms (1.3).
So a delay shorter than about 100 ms that acts on one step (one preemption, one clock change
between two samples) is not seen and is not excluded. One involuntary switch of about 1.3 ms
can make one step late. The tables below show what the samples show at this resolution only.

The probe values in each interval with late steps (from one timing message of the plant to the
next: about 1 s, or 0.1 to 0.5 s while the health kinds change; the counters use the samples
in the interval and the sample before and after it) against the 10 s of wall time before the
interval (`burst/late_intervals.md`, tool `burst/tools/late_intervals.py`). For the intervals
at 1.11 s (r3) and 3.12 s (r2) the probe has less than 10 s of data before them; for the
interval at 0.11 s (r1) the 10 s before hold the start of the loop processes. So these three
have no reference.

| Run | Interval end, sim s | Late | Part | SM clock min / mean, MHz | P-state | GPU use, % | CPU pressure "some", % | IO pressure "some", % | Plant switches voluntary / involuntary per s | CPU of the plant min / mean, MHz | Other process at 0.3 core or more |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| r1 | 0.11 | 2 | interval 0.10 s | 2602 / 2602 | P1 | 0.0 | 0.28 | 0.49 | 290 / 50 | 4740 / 4755 | none |
| r1 | 14.12 | 3 | interval 1.00 s | 2700 / 2719 | P1 | 31.9 | 0.20 | 0.15 | 285 / 12 | 3823 / 4642 | none |
| | | | 10 s before | 2790 / 2791 | P1 | 46.4 | 0.24 | 0.15 | 400 / 30 | 1731 / 4566 | none |
| r1 | 17.14 | 1 | interval 1.01 s | 2700 / 2700 | P1 | 29.1 | 0.10 | 0.03 | 318 / 17 | 3801 / 4614 | none |
| | | | 10 s before | 2700 / 2766 | P1 | 40.5 | 0.28 | 0.12 | 373 / 27 | 1731 / 4534 | none |
| r2 | 3.12 | 1 | interval 1.00 s | 2790 / 2790 | P1 | 49.0 | 0.26 | 0.11 | 363 / 49 | 4700 / 4742 | none |
| r3 | 1.11 | 2 | interval 1.00 s | 2655 / 2727 | P1 | 34.3 | 0.29 | 0.12 | 399 / 10 | 1731 / 4334 | none |
| r4 | 14.12 | 5 | interval 1.01 s | 2700 / 2723 | P1 | 32.1 | 0.22 | 0.08 | 250 / 27 | 3799 / 4498 | none |
| | | | 10 s before | 2782 / 2785 | P1 | 46.8 | 0.20 | 0.13 | 332 / 29 | 3400 / 4561 | claude 0.37 |
| r4 | 16.12 | 2 | interval 1.00 s | 2692 / 2694 | P1 | 28.4 | 0.24 | 0.12 | 255 / 38 | 3780 / 4662 | none |
| | | | 10 s before | 2700 / 2771 | P1 | 43.0 | 0.21 | 0.10 | 317 / 28 | 3406 / 4548 | claude 0.37 |
| r4 | 17.66 | 1 | interval 0.53 s | 2692 / 2697 | P1 | 30.7 | 0.22 | 0.24 | 280 / 60 | 3644 / 4546 | chrome 0.39 |
| | | | 10 s before | 2692 / 2753 | P1 | 38.8 | 0.20 | 0.10 | 303 / 29 | 3406 / 4580 | chrome 0.39 |
| r4 | 38.41 | 1 | interval 1.00 s | 2790 / 2790 | P1 | 44.0 | 0.16 | 0.07 | 316 / 32 | 3387 / 4562 | none |
| | | | 10 s before | 2790 / 2790 | P1 | 44.0 | 0.32 | 0.09 | 350 / 18 | 1731 / 4571 | none |
| r4 | 57.49 | 1 | interval 1.01 s | 2782 / 2788 | P1 | 44.0 | 0.25 | 0.32 | 349 / 38 | 1731 / 4267 | none |
| | | | 10 s before | 2790 / 2790 | P1 | 44.0 | 0.26 | 0.10 | 352 / 18 | 3587 / 4660 | none |
| r5 | 15.12 | 2 | interval 1.00 s | 2700 / 2700 | P1 | 30.2 | 0.39 | 0.04 | 378 / 20 | 3820 / 4666 | none |
| | | | 10 s before | 2700 / 2780 | P1 | 44.8 | 0.32 | 0.15 | 370 / 53 | 3740 / 4686 | chrome 0.45 |
| r5 | 17.66 | 1 | interval 0.52 s | 2700 / 2700 | P1 | 30.3 | 0.24 | 0.14 | 343 / 20 | 4709 / 4724 | none |
| | | | 10 s before | 2692 / 2754 | P1 | 38.5 | 0.29 | 0.14 | 377 / 43 | 3740 / 4705 | chrome 0.45 |

The memory clock was 14551 MHz in each sample of each interval and each "10 s before".

In each late interval against the 10 s before it, at the resolution of the probe:

- GPU: no P-state change (P1). The SM clock is up to 90 MHz lower in the intervals at 14 to
  18 s; the same drop is in r2 and r3 at that sim time with no late step (the table of windows
  below), so it comes with the state of the craft.
- CPU pressure 0.10 to 0.39 % (before: 0.20 to 0.32 %), IO pressure 0.03 to 0.49 % (before:
  0.09 to 0.15 %; the 0.49 % is r1 0.11 s, an interval with no 10 s before it): no rise of CPU
  pressure; IO pressure is higher in two intervals with a 10 s before (r4 17.66 s and 57.49 s:
  0.24 and 0.32 %), and below in others.
- Involuntary switches of the plant: 10 to 60 per s in the intervals, 18 to 53 per s before.
  Higher than before in r4 16.12 s, 17.66 s, 38.41 s and 57.49 s; lower in r1 and r5. The
  count does not separate the late intervals.
- CPU frequency of the plant: a sample at 1.73 GHz in two intervals (r3 1.11 s, r4 57.49 s),
  and also in three of the "10 s before": two of these have no late step (the 10 s before
  r1 14.12 s and before r4 38.41 s); the third (the 10 s before r1 17.14 s) holds the r1
  14.12 s interval (3 late steps).
- Another process at 0.3 core or more: only in r4 17.66 s (the Chrome of the person, 0.39 core,
  also in the 10 s before).

Probe means in three windows of sim time of each run, to compare the runs with and with no late
steps at the same state (`burst/same_window.txt`; the wall times of
the windows come from the arrival of the timing messages). Runs r2 and r3 have 0 late steps in
12.5 to 18 s; r1, r4, r5 have 4, 8, 3.

| Run, window s | Late | SM clock, MHz | GPU use, % | Power, W | CPU pressure "some", % | IO pressure "some", % | Plant CPU, cores | Plant voluntary / involuntary switches per s | Frequency of the CPU of the plant, MHz (min..mean) | Other process above 0.3 core |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| r1, 3 to 8 | 0 | 2790 | 49.6 | 64.0 | 0.22 | 0.17 | 0.87 | 414 / 25 | 3800..4684 | none |
| r1, 12.5 to 18 | 4 | 2716 | 30.7 | 40.0 | 0.26 | 0.11 | 0.91 | 316 / 19 | 3550..4638 | none |
| r1, 25 to 30 | 0 | 2790 | 43.8 | 58.4 | 0.25 | 0.04 | 0.81 | 352 / 39 | 1731..4467 | none |
| r2, 3 to 8 | 1 | 2790 | 49.4 | 65.3 | 0.24 | 0.53 | 0.87 | 350 / 27 | 3800..4670 | none |
| r2, 12.5 to 18 | 0 | 2710 | 30.5 | 40.2 | 0.12 | 0.07 | 0.90 | 341 / 16 | 3575..4662 | none |
| r2, 25 to 30 | 0 | 2790 | 44.0 | 58.7 | 0.26 | 0.09 | 0.81 | 394 / 33 | 3732..4603 | none |
| r3, 3 to 8 | 0 | 2790 | 49.3 | 66.8 | 0.25 | 0.08 | 0.87 | 385 / 23 | 1731..4433 | none |
| r3, 12.5 to 18 | 0 | 2714 | 30.7 | 41.3 | 0.25 | 0.10 | 0.91 | 360 / 31 | 1731..4433 | none |
| r3, 25 to 30 | 0 | 2790 | 43.9 | 59.8 | 0.23 | 0.13 | 0.81 | 354 / 41 | 1731..4282 | none |
| r4, 3 to 8 | 0 | 2782 | 50.0 | 67.4 | 0.23 | 0.18 | 0.87 | 341 / 32 | 3400..4507 | claude |
| r4, 12.5 to 18 | 8 | 2712 | 30.7 | 41.6 | 0.20 | 0.10 | 0.92 | 270 / 33 | 3644..4584 | chrome (0.39 core) |
| r4, 25 to 30 | 0 | 2790 | 44.0 | 60.4 | 0.27 | 0.12 | 0.80 | 356 / 23 | 3731..4692 | none |
| r5, 3 to 8 | 0 | 2784 | 49.9 | 67.6 | 0.43 | 0.15 | 0.87 | 349 / 43 | 3740..4663 | none |
| r5, 12.5 to 18 | 3 | 2714 | 30.4 | 41.8 | 0.26 | 0.08 | 0.91 | 368 / 18 | 1731..4648 | none |
| r5, 25 to 30 | 0 | 2790 | 43.7 | 60.5 | 0.28 | 0.08 | 0.81 | 328 / 12 | 4250..4725 | none |

The memory clock was 14551 MHz and the P-state P1 in each sample of the five runs. The GPU
temperature was 50 to 61 °C.

What lines up and what does not:

- In 12.5 to 18 s of each run, also of r2 and r3 (0 late steps there): the SM clock is about
  80 MHz lower, the GPU use falls from about 49 % to 30 %, the power from about 65 W to 41 W, and
  the plant uses 0.90 to 0.92 cores (0.87 at 3 to 8 s). This is the same in the runs with and
  with no late steps, so it comes with the state of the craft (more host work for each step,
  less GPU work), and it is not a cause of the late steps.
- CPU pressure and IO pressure: 0.12 to 0.43 % and 0.04 to 0.53 % in each window; the windows
  with late steps are in the same range as those with none.
- The frequency of the CPU of the plant: its mean is 4.43 to 4.69 GHz in each window; a sample
  at 1.73 GHz is also in windows with no late step (r3, r1 25 to 30 s).
- The involuntary switches of the plant in the windows with late steps (18 to 33 per s) are in
  the range of the other windows (12 to 43 per s).
- Another process: none above 0.3 core in r1 and r5 at 12.5 to 18 s. In r4 the Chrome of the
  person used up to 0.39 core in that window (8 late steps, the most of the five). One run does
  not show a link.

### 1.3 The cause

Two parts.

1. Why the late steps fall at 10 to 20 s: FOUND. With the trim controller the craft leaves the
   band of the trim at 7.08 s, goes down and speeds up to 14.7 m/s (15.32 s). From 12.475 s to
   18.285 s the Reynolds number of strips of the front strut and the front foil is outside the
   axis of their drag table. In each of these steps `DragCheck._events`
   (`sim/validity.py:281`) leaves its short test (`validity.py:324-329`) and reads the drag of
   all strips on the host (`read_strip_drag`, `solver/drag_tables.py:515`): 1.05 ms per step
   against 0.022 ms. The step of the core is then 3.41 to 3.63 ms (2.98 ms at 20 to 30 s), and
   the plant node gives the same numbers. The run is the same in each start (calm water, the
   same command, the same statuses at the same times in the five runs), so this window is at the
   same sim time in each run of the record. 15 of the 22 late steps of the five runs are in it.
2. Why some runs have a burst (37 late steps in record 2.2, 320 in C2 of record 5.5) and others
   1 to 10: NOT FOUND. No run here had a burst. For the small counts:
   - The logs and the statuses exclude a Warp build, a sea fade, a log line and a
     preconditioner made again.
   - At the resolution of the probe (samples each 100 ms, the list of processes each 1 s), the
     late intervals show no P-state or memory clock change, no rise of CPU pressure, no other
     process at 0.3 core or more (one exception, r4 17.66 s, the Chrome of the person at
     0.39 core, also before it), and no separation by CPU frequency. The involuntary switches
     are mixed: higher than before in 4 of the 5 r4 intervals with a 10 s before, lower in r1
     and r5; not a consistent separation.
     A delay shorter than about 100 ms on one step (one preemption, one short clock change) is
     not excluded: one such delay of about 1.3 ms makes one step late.

   The five runs do not show a burst, so they exclude nothing for one. C2 had a largest
   publication of 3.02 ms and 60.80 s of wall time for 60.48 s of sim time; here the mean
   publication in the window is 0.19 to 0.21 ms (largest 0.46 to 0.72 ms in a run), so the
   longer step alone does not give C2.

A hypothesis, not measured: in the window the step and the publication take about 3.7 ms of the
5 ms period (about 3.2 ms after 20 s), so a delay from outside the plant of about 1.3 ms makes a
step late there, against about 1.8 ms after 20 s. Run A of the studio live record (5.5; Chrome
on the CPU, 11.7 cores) had 889 of its 1006 late steps in 10 to 20 s; that agrees with it.

Not measured: the wall time of each step (the plant has no such message); Python garbage
collection in the plant process; a run with a burst under the probe.

## 2. `foxglove_bridge` in the environment `ros` (Task 2)

Package: `ros-lyrical-foxglove-bridge = "3.6.*"` (robostack-lyrical), solved to 3.6.0 build
hb0f4dca_30. The plan said "3.5.*" only because fcs-sandbox2 pins 3.5.0; the design needs no
version (ruling of the controller). Method: `pixi list -e ros --json` before and after
`pixi install -e ros`, compared by name, version and build.

| Solve | Added | Moved (version or build) |
| --- | --- | --- |
| 3.5.* (3.5.0 build _27) | 12 | 152 (3 versions: libzenohc 1.10.2 to 1.10.1, zenoh-rust-abi, ros2-distro-mutex 0.22.0 to 0.21.0; the others build _30/_31/_35 to _27/_28): HARD STOP 1, reverted |
| 3.6.* (3.6.0 build _30) | 12 | 0 |

Added packages (3.6.*): rapidjson 1.1.0.post20250205, ros-lyrical-foxglove-bridge 3.6.0,
ros2-foxglove-bridge 3.6.0, ros2-libstatistics-collector 2.1.2, ros2-rclcpp 32.0.3,
ros2-rclcpp-components 32.0.3, ros2-resource-retriever 3.9.3, ros2-rosbag2-cpp 0.33.4,
ros2-rosbag2-storage 0.33.4, ros2-rosx-introspection 2.3.0, ros2-statistics-msgs 2.4.5,
ros2-yaml-cpp-vendor 9.2.1. Each of the 320 packages present before keeps its version and build.
In the lock one provenance tag of `pytest-rerunfailures` changed (`source=compressed-mapping` to
`source=hash-mapping`); its version and build did not. Environment size: 2.9 G to 3.0 G (320 to 332 packages).

Protocol: the bridge 3.6 accepts only the websocket subprotocol `foxglove.sdk.v1` (a client with
`foxglove.websocket.v1` gets HTTP 400 "Missing expected sec-websocket-protocol header"). The page
of the desk must offer `foxglove.sdk.v1`.

Check: `pixi run -e ros pytest -q ros/tests/test_bridge.py`: 1 passed (the bridge advertises
`/tf` with `tf2_msgs/msg/TFMessage`).

## 3. Gate 1: fcs-webgui bd78d3b beside the MiniPOC loop (Task 3)

Design 9, gate 1: the page of fcs-webgui as it is, beside the HS loop, before the copy. A spike:
the numbers only. The rule of the plan (HARD STOP 2) is applied in 3.5; it is not ruled here.

### 3.1 The page and the method

The page: `git -C /home/denis/chGit/fcs-webgui archive bd78d3b` in scratch, `npm ci` (262
packages, 4.3 s, patch-package applied its 3 patches; npm audit gives 17 vulnerabilities),
`npm run build` (vite 7.2.4, 33.9 s, no warning; client output 20 MB, the largest chunk
3.0 MB), `npm run preview -- --port 4173 --strictPort --host 127.0.0.1`. The same preview server
served the four page runs. The extracted tree was deleted after the runs.

Script: `ros/scripts/desk_gate.py` (its docstring has the full method). One run: a zenoh
router, `foxglove_bridge` 3.6.0 on port 8865 (also in the runs without the page), then (with
the page) Chrome 159 headed on `http://127.0.0.1:4173/?port=8865` with a new profile, then the
gate `realtime` of `loop_gate.py` (MiniPOC run file, `controller:=trim`, factor 1, the reset
after the first step, 60 s of sim time of epoch 1) with windows of 10 s of sim time. Before the
page loads, a script of the page sets `fcs-viewer-quality` and `fcs-viewer-fps` in localStorage
(the keys of `renderQuality.ts` and `frameCap.ts` of bd78d3b); each run reads both back. The
page opens with its default layout (3-D viewer, stats and plots). The loop starts 5 s (no
source) after the viewer draws in each of 3 whole seconds.

Chrome: the flags of the studio live gate (GPU, WebGPU, the three flags that keep a covered
window awake), viewport 1280 x 800 at device pixel ratio 1, driven through the DevTools
protocol from Python. Focus emulation is on: without it, Chrome gave the page one animation
frame and then no more on this desktop (KDE on Wayland); Playwright, which the studio live gate
used, sets it for each page.

Gate 1 was measured with the flag `--enable-features=Vulkan` too. With that flag this Chrome
shows no 2-D canvas and no WebGL canvas (the plots and the attitude visualizer are empty), only
the WebGPU canvas. Ruling R-T12c removes the flag from `GPU_FLAGS`; Task 14 measures without it.

Frames: the script counts, for each second of wall time, the animation frames and the animation
frames in which the page called `GPUCanvasContext.getCurrentTexture` ("drawn frames": the
viewer drew to its canvas). The frame cap of the page acts inside `setAnimationLoop`, so only
the drawn frames show the cap. The rates use the whole seconds of the epoch less 1 s at each
end.

Command of one run (raw data `~/claude-scratch/2026-12-18/live-desk/gate1/`, runner
`gate1/run_set.sh`, log `gate1/run_set.log`, tables `gate1/tables.md`, screenshots before each
loop in `~/claude-scratch/2026-12-18/live-desk/shots/`):

```sh
HS_STORE=~/claude-scratch/2026-12-15/ros-node/store \
  systemd-run --user --scope -q -p MemoryMax=16G -p MemorySwapMax=0 \
  pixi run -e ros python ros/scripts/desk_gate.py --folder <folder> --label <label> \
  (--without | --page-url http://127.0.0.1:4173/ --quality <q> --fps-cap <c>)
```

Seven runs, one at a time, 2026-12-18 14:57 to 15:07, in one session, with no change of the
script between them: without 1, 2, 3; low, medium, high at cap 60; low at cap 30. After each
run no process of the run was left. The desktop, Zed, the Chrome of the person (545 MiB of GPU
memory) and other sessions ran on the machine.

The page in each page run: WebGPU adapter `nvidia`, architecture `blackwell`, not a fallback;
WebGL2 renderer "ANGLE (NVIDIA Corporation, NVIDIA GeForce RTX 5060 Ti/PCIe/SSE2, OpenGL ES
3.2)"; window 1280 x 800 at 1; visible at the end; no sky failure; 0 page errors. The viewer
drew the sky and the sea, and "Waiting for /robot_description..." (no boat). The websocket to
the bridge opened with the subprotocol `foxglove.sdk.v1` (the page offers
`foxglove.websocket.v1` and `foxglove.sdk.v1`).

### 3.2 The plant

The numbers come from the status "timing" of the plant (window `whole` of epoch 1). A step is
late when the step and its publication end after the end of its timer period (5 ms).

| Run | Load before (1, 5, 15 min) | GPU free before, MiB | Steps | Late steps | Mean step, ms | Mean publication, ms | Largest step, ms | Largest publication, ms | Sim s / wall s |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| without 1 | 5.60, 2.77, 1.60 | 10929 | 12,099 | 22 | 3.098 | 0.197 | 5.08 | 0.542 | 60.50 / 60.50 |
| without 2 | 2.22, 2.39, 1.56 | 10929 | 12,099 | 2 | 3.096 | 0.197 | 4.79 | 0.613 | 60.50 / 60.50 |
| without 3 | 1.46, 2.15, 1.54 | 10929 | 12,103 | 1 | 3.093 | 0.200 | 4.69 | 0.452 | 60.52 / 60.52 |
| low, cap 60 | 3.68, 3.12, 1.96 | 10929 | 12,087 | 1200 | 3.626 | 0.273 | 309.20 | 1.683 | 60.44 / 60.84 |
| medium, cap 60 | 2.91, 3.02, 2.02 | 10919 | 12,047 | 3255 | 3.772 | 0.271 | 86.19 | 1.387 | 60.23 / 60.52 |
| high, cap 60 | 3.82, 3.53, 2.31 | 10909 | 12,041 | 5460 | 3.964 | 0.285 | 86.30 | 1.471 | 60.20 / 60.58 |
| low, cap 30 | 3.61, 3.92, 2.60 | 10899 | 12,093 | 824 | 3.478 | 0.281 | 12.75 | 1.228 | 60.47 / 60.47 |

Late steps and mean step, ms, in windows of 10 s of sim time:

| Window, s | without 1 | without 2 | without 3 | low, 60 | medium, 60 | high, 60 | low, 30 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 0 to 10 | 0, 3.306 | 0, 3.323 | 0, 3.314 | 311, 3.814 | 769, 4.002 | 1090, 4.180 | 208, 3.711 |
| 10 to 20 | 22, 3.249 | 2, 3.250 | 1, 3.245 | 222, 3.808 | 589, 3.803 | 786, 3.943 | 239, 3.569 |
| 20 to 30 | 0, 2.997 | 0, 3.006 | 0, 3.009 | 178, 3.534 | 523, 3.711 | 875, 3.908 | 91, 3.375 |
| 30 to 40 | 0, 3.014 | 0, 2.989 | 0, 2.998 | 159, 3.533 | 453, 3.696 | 833, 3.889 | 72, 3.392 |
| 40 to 50 | 0, 3.040 | 0, 2.993 | 0, 2.995 | 118, 3.518 | 416, 3.651 | 844, 3.882 | 79, 3.406 |
| 50 to 60 | 0, 3.011 | 0, 3.037 | 0, 3.019 | 195, 3.567 | 453, 3.791 | 928, 3.999 | 119, 3.434 |

- Without the page: 22, 2, 1 late steps, each in 10 to 20 s of sim time: the window of
  section 1.3 (`DragCheck._events` on the host at 12.5 to 18.3 s). The 22 of without 1 are more
  than the 1 to 10 of the five runs of section 1.2; the load before it was 5.60 (1 min), the
  highest of the set.
- With the page: late steps in each window of 10 s, also at 20 to 60 s, where the runs without
  the page have 0. The mean step in the whole epoch, against the mean of the three runs without
  (3.096 ms): low 60 +0.530 ms, medium 60 +0.676 ms, high 60 +0.868 ms, low 30 +0.382 ms. The
  mean publication: +0.074 to +0.087 ms.
- Low at cap 60 had one step of 309.20 ms (at 16.8 s of sim time) and wall time 0.40 s more
  than sim time; medium and high had steps of 86 ms. Low at cap 30: largest step 12.75 ms.
- The late steps go up with the tier at cap 60 (1200, 3255, 5460) and down with the cap at the
  low tier (1200 at 60, 824 at 30).

### 3.3 The page and the GPU

| Run | Settings read back | Drawn after, s | Animation frames per s, mean (min..max) | Drawn frames per s, mean (min..max) | Card used in epoch, MiB | Chrome GPU process of the run, MiB | Messages to the page (MB) |
| --- | --- | --- | --- | --- | --- | --- | --- |
| without 1, 2, 3 | - | - | - | - | 7265 | - | - |
| low, 60 | low, 60 | 4.1 | 56.1 (52..62) | 55.8 (51..57) | 7737..7787 | 408 | 148,092 (25.4) |
| medium, 60 | medium, 60 | 7.2 | 56.5 (55..67) | 56.1 (54..57) | 7892..7906 | 518 | 147,673 (25.4) |
| high, 60 | high, 60 | 5.1 | 56.4 (53..73) | 56.0 (52..57) | 8038..8052 | 654 | 148,111 (25.4) |
| low, 30 | low, 30 | 4.1 | 56.4 (55..69) | 30.0 (30..30) | 7764..7791 | 382 | 148,770 (25.5) |

- The card memory used before each run: 4922 to 4952 MiB; after each page run 10 MiB more than
  before it (0 after the runs without the page). In the epoch the page adds 472 to 787 MiB to the 7265 MiB of the runs without it
  (low 60: +522 at most, medium +641, high +787, low 30 +526).
- At cap 60 the viewer drew 55.8 to 56.1 frames per s (the animation frames are 56.1 to 56.5
  per s; studio live 5.3 had 55.1 to 55.3). At cap 30 it drew 30.0 per s in each second: the
  cap of the saved settings acted.
- The page subscribed to each of the 16 topics that the bridge advertised: `/clock`,
  `/diagnostics`, `/fcs/actuators/command`, `/fcs/actuators/state`, `/fcs/mpc/setpoint`,
  `/fcs/mpc/state`, `/fcs/plant/run`, `/fcs/plant/truth`, `/fcs/sea`, `/fcs/sensors/imu`,
  `/fcs/sensors/radar_port`, `/fcs/sensors/radar_stbd`, `/joint_states`, `/parameter_events`,
  `/rosout`, `/tf` ("every topic streams while it is open", `+page.svelte` of bd78d3b). About
  148,000 messages and 25.4 MB in each page run, from the open of the page to its end (the
  count includes the start of the loop before the epoch). So with the
  page the bridge also serializes and sends each message of the plant; without the page it has
  no subscriber.

### 3.4 Split runs: the bridge traffic and the render

Three more runs, approved by Denis after 3.5 fired, to split the cost of the page. The same
loop, script and rules; one at a time, 2026-12-18 16:09 to 16:13, in a second session (the
page built again from the archive of bd78d3b, as in 3.1, and deleted after). New options of
`desk_gate.py`: `--client-only` and `--topics`.

This session had no runs without the page. The values without the page (22 late steps, mean
step 3.096 ms) come from the first session of 3.2; S1 is the only run of this session with no
page. The two sessions differ: load before 0.86 to 2.55 (1 min) against 1.46 to 5.60, and the
Chrome of the person held 474 MiB of GPU memory against 545 MiB.

- S1, "bridge, no draw" (`--client-only`): no Chrome. A websocket client in the gate process
  offers `foxglove.sdk.v1`, subscribes to each channel that the bridge advertises (as the page
  does) and reads and drops each message.
- S2, "draw, little traffic" (`--quality low --fps-cap 60 --topics /tf /clock`): the page at low,
  cap 60; the bridge advertises only `/tf` and `/clock` (its parameter `topic_whitelist`, a list
  of ECMAScript regular expressions; the name is in the library of foxglove_bridge 3.6.0; the
  script gives `['^/tf$','^/clock$']`). The bridge also advertises its own topic
  `/foxglove_bridge/sysinfo`.
- S3: the split request of the controller, approved by Denis, asked for low at cap 15, and gave
  low at cap 30 with the topics of S2 as the alternative if the page does not accept 15. The
  page does not accept 15: `frameCap.ts` of bd78d3b has `FRAME_CAPS = [30, 60, 0]`, and
  `parseFrameCap` gives the default 60 for each other value. So S3 is that alternative.

| Run | Load before (1, 5, 15 min) | GPU free before, MiB | Steps | Late steps | Mean step, ms | Mean publication, ms | Largest step, ms | Largest publication, ms | Sim s / wall s |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| S1, client, all topics | 0.86, 0.56, 0.43 | 10959 | 12,099 | 0 | 3.106 | 0.247 | 4.46 | 0.659 | 60.50 / 60.50 |
| S2, low, cap 60, `/tf` `/clock` | 1.17, 0.75, 0.51 | 10959 | 12,050 | 1071 | 3.567 | 0.243 | 102.38 | 1.167 | 60.25 / 60.48 |
| S3, low, cap 30, `/tf` `/clock` | 2.55, 1.54, 0.83 | 10949 | 12,089 | 517 | 3.450 | 0.237 | 292.93 | 1.046 | 60.45 / 60.78 |

Late steps and mean step, ms, in windows of 10 s of sim time:

| Window, s | S1 | S2 | S3 |
| --- | --- | --- | --- |
| 0 to 10 | 0, 3.317 | 284, 3.788 | 138, 3.666 |
| 10 to 20 | 0, 3.243 | 288, 3.641 | 145, 3.690 |
| 20 to 30 | 0, 3.021 | 115, 3.460 | 76, 3.344 |
| 30 to 40 | 0, 3.004 | 139, 3.501 | 57, 3.332 |
| 40 to 50 | 0, 3.027 | 123, 3.476 | 24, 3.332 |
| 50 to 60 | 0, 3.046 | 120, 3.566 | 69, 3.358 |

| Run | Messages to the client or page (MB) | Topics subscribed | Drawn frames per s, mean (min..max) | Card used in epoch, MiB | Chrome GPU process of the run, MiB |
| --- | --- | --- | --- | --- | --- |
| S1 | 149,518 (25.6) | 17 (the 16 of 3.3 and `/foxglove_bridge/sysinfo`) | - | 7235 | - |
| S2 | 24,248 (1.9) | 2 (`/tf`, `/clock`) | 56.5 (56..57) | 7705..7731 | 386 |
| S3 | 24,289 (1.9) | 2 (`/tf`, `/clock`) | 30.0 (29..31) | 7712..7747 | 389 |

In S2 and S3 the page read back its settings (low, 60; low, 30), the renderer and the adapter are
those of 3.1, 0 page errors, no sky failure.

What the split shows (one run each; the mean step against 3.096 ms, the mean of the three runs
without the page of 3.2, the first session):

- The traffic with no render (S1, 25.6 MB, the traffic of the page runs): 0 late steps, mean step
  +0.010 ms, mean publication +0.050 ms (0.247 against 0.197 ms).
- The render with 1.9 MB of traffic: low cap 60 1071 late steps (1200 with all topics in 3.2),
  mean step +0.471 ms (+0.530); low cap 30 517 late steps (824), mean step +0.354 ms (+0.382).
- Largest steps of 102 ms (S2) and 293 ms (S3), as the 309 ms and 86 ms steps of 3.2.
- Against 22, the largest count without the page in 3.2: S2 1071 and S3 517.

### 3.5 HARD STOP 2

The rule (plan, hard stop 2): "at the lowest quality tier, the plant with the page open has more
late steps in 60 s than the largest count of the three runs without the page of the same
session".

- The largest count of the three runs without the page: 22 (without 1).
- The lowest tier (low), cap 60: 1200 late steps. 1200 > 22: the rule FIRES.
- The lowest tier (low), cap 30: 824 late steps. 824 > 22: the rule FIRES.

Both runs at the lowest tier give the same result. Design 9: "If no tier keeps it, stop and ask
Denis". No tier of this set has fewer late steps than 22. This record did not rule; the
controller reported to Denis.

The ruling of Denis (2026-12-18): "2, as is . the build is very intentional". The late steps
with the page are a stated limit. The render stack of fcs-webgui stays as it is; no light tier.

The stated limit (MiniPOC trim loop, 60 s of sim time, one run each; the mean step against
3.096 ms, the mean of the three runs without the page in 3.2; the rows of 3.4 are of the second
session, which had no runs without the page):

| Page | Late steps in 60 s | Mean step increase, ms |
| --- | --- | --- |
| low, cap 60, all topics (3.2) | 1200 | +0.530 |
| medium, cap 60, all topics (3.2) | 3255 | +0.676 |
| high, cap 60, all topics (3.2) | 5460 | +0.868 |
| low, cap 30, all topics (3.2) | 824 | +0.382 |
| low, cap 60, `/tf` `/clock` (3.4, S2) | 1071 | +0.471 |
| low, cap 30, `/tf` `/clock` (3.4, S3) | 517 | +0.354 |
| none: the bridge with a client and no render (3.4, S1) | 0 | +0.010 |

Runs that need each step on time are done with no page open (a consequence written by the
controller, not ruled by Denis). The bridge alone (S1) added +0.010 ms to the mean step and 0
late steps.

### 3.6 What this gate does not cover, and what it does not separate

- A lower limit only (design 9, gate 1): no boat (no `/robot_description`: the page shows
  "Waiting for /robot_description..."), no `/fcs/waves`, calm sea; the wake lift, the spray and
  the hull effects do not run. The same measure runs again at the end of slice 2 with the boat
  effects on.
- At device pixel ratio 1 the three tiers have the same `dpr` (the `maxDpr` of low is 1): they
  differ in the shadow map, the refraction, the antialias and the features of each tier
  (`renderQuality.ts`, `renderFeatures.ts`). A screen with a larger ratio is not measured.
- The cost of the page in 3.2 has three parts: the render of Chrome on the shared GPU, the CPU
  of Chrome, and the bridge that serializes the 16 topics for the page (without the page the
  bridge has no subscriber). Section 3.4 splits the bridge from the render with three more runs;
  the CPU of Chrome and its GPU work are not split.
- One run for each tier and cap; the scatter of the page runs is not measured. The runs without
  the page had 1 to 22 late steps here (0 to 10 in section 1.2).
- The split runs of 3.4 are compared with the runs without the page of the first session: the
  second session had none (3.4).
- The wall time of each step is not measured (as in section 1); the 309 ms step of low 60 has no
  cause in this record.
- Among the five largest steps of each run (`largest_steps` of the gate: the sim time of the
  timing message after the step, within about 1 s), those of the page runs come at the same sim
  times in different runs (the largest single step of a run can be elsewhere: low 60 309 ms at
  16.8 s, S3 293 ms at 18.8 s): 36.30
  to 36.38 s (low 60, medium 60, high 60, low 30, S2), 50.31 to 50.44 s (low 60, high 60, low
  30, S2, S3), 53.22 to 53.44 s (each of the six page runs); the runs with no page (without 1 to
  3, S1) have their largest steps at 12.99 to 17.66 s. No cause is claimed.
- One viewport (1280 x 800), the default layout of the page (viewer, stats, plots), one output
  of the desktop (not recorded).

## 4. Gate 1 again: the desk copy with the boat (Task 14)

A record only. Denis ruled on gate 1 (3.5): the late steps with the page are a stated limit, the
render stack stays, no light tier. So this section has no pass rule and no proposal.

### 4.1 The page and the method

The page: `desk/web` at the commit of this record, built with `pixi run -e desk build-desk`
before the runs (no source file was newer than the build: `hs desk` did not build it again),
served by `hs desk` (`hydrosandbox_studio.desk`). Script: `ros/scripts/desk_gate.py --desk
<craft file>` (its docstring has the method). In place of its own bridge the gate starts `hs desk
<craft file> --no-open` (in the environment `ros`, as `pixi run -e studio hs desk` but with the
`hs` of the environment `ros`; both have `hydrosandbox_studio`): the scene node `hs_scene`,
`foxglove_bridge` on 8865 at 127.0.0.1 and the page server. The gate waits until the scene node
logs its scene (2.2 to 2.4 s after the start for the MiniPOC, 1.6 s for the SiFly), then opens
the page on the address that `hs desk` prints. The runs "without" start `hs desk` too (scene node
and bridge) and no Chrome: so, against section 3, the runs without the page now have the scene
node, and the difference with and without the page is the page alone.

The rest is as 3.1: Chrome 159 headed, a new profile, 1280 x 800 at device pixel ratio 1, focus
emulation, the saved settings of the viewer set before the load and read back, the loop starts
5 s after the viewer draws, the gate `realtime` of `loop_gate.py` (MiniPOC run file,
`controller:=trim`, factor 1, the reset after the first step, 60 s of sim time of epoch 1),
windows of 10 s. New in the script: the run is void when the viewer shows "Waiting for
/fcs/scene" or "Building vessel" before the loop or at the end (no run was void for it); a
second screenshot at the end of the epoch; the messages of each subscription of the page in each
second (the binary frames of op 1 of the foxglove protocol, counted at the socket).

Two differences to gate 1 (section 3). They are the causes read from the changes; no run
separates them (no run with the boat and the flag, or with no boat and no flag), so the part of
each is not measured. A third change, in 4.3: the page subscribes on use (10 topics, not 16).

- The boat, the plots and the attitude widget now draw: the copy builds the craft from
  `/fcs/scene` and the HS topic names give rows to the plots and the cards. Gate 1 drew no boat
  ("Waiting for /robot_description...").
- The Chrome flags have no `--enable-features=Vulkan` (ruling R-T12c). With that flag (gate 1)
  this Chrome showed no 2-D canvas and no WebGL canvas: the plots and the attitude visualizer of
  gate 1 did not draw.

The 60 s epoch of the MiniPOC trim loop has about 7 s of flight: the craft leaves its band at
7.08 s in each run (`in_band_until_s` of each result, as `docs/validation/plant_node.md`), then
dives. The plant steps on to 60 s; the page shows the dive.

First attempt (2026-12-18 22:44 to 22:53, folder `gate1b/attempt1/`): 2 of the 3 page runs (low
and high) ended with "no MpcState of step 0 of the measured epoch arrived at the probe". Cause:
`loop_gate.gate_realtime` took the count of the states after the reset call, and the probe
spins while it waits for the answer, so the state at t_ns 0 of the new epoch was counted before.
`loop_gate.py` now takes the count before the reset call (the first state at t_ns 0 after it is
the start of the epoch). The whole set of six ran again with this script; the first attempt is
not in the tables.

Command of one run (raw data `~/claude-scratch/2026-12-18/live-desk/gate1b/`, runner
`gate1b/run_set.sh`, log `gate1b/run_set.log`, table script `gate1b/tables.py`, screenshots
`~/claude-scratch/2026-12-18/live-desk/shots/desk_gate_<label>.png` and `..._end.png`):

```sh
HS_STORE=~/claude-scratch/2026-12-15/ros-node/store \
  systemd-run --user --scope -q -p MemoryMax=16G -p MemorySwapMax=0 \
  pixi run -e ros python ros/scripts/desk_gate.py --folder <folder> --label <label> \
  --desk vessels/minipoc/minipoc.py (--without | --quality <q> --fps-cap 60)
```

Six MiniPOC runs, one at a time, 2026-12-18 22:54 to 23:02, in one session, with no change of
the script between them: without 1, 2, 3; low, medium, high at cap 60. After each run no process
of the run was left. The desktop, Zed, the Chrome of the person and other sessions ran on the
machine. In each page run: WebGPU adapter `nvidia`, architecture `blackwell`, not a fallback;
WebGL2 renderer "ANGLE (NVIDIA Corporation, NVIDIA GeForce RTX 5060 Ti/PCIe/SSE2, OpenGL ES
3.2)"; the boat drawn before the loop and at the end; 0 page errors; the websocket with
`foxglove.sdk.v1`.

### 4.2 The plant (MiniPOC)

| Run | Load before (1, 5, 15 min) | GPU free before, MiB | Steps | Late steps | Mean step, ms | Mean publication, ms | Largest step, ms | Largest publication, ms | Sim s / wall s |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| without 1 | 3.12, 3.60, 3.05 | 10589 | 12,102 | 3 | 3.105 | 0.205 | 4.92 | 0.502 | 60.52 / 60.52 |
| without 2 | 2.23, 3.40, 3.03 | 10589 | 12,100 | 8 | 3.100 | 0.200 | 4.94 | 0.664 | 60.51 / 60.51 |
| without 3 | 3.61, 4.07, 3.33 | 10589 | 12,098 | 5 | 3.098 | 0.206 | 4.79 | 0.617 | 60.50 / 60.50 |
| low, cap 60 | 3.44, 4.29, 3.50 | 10589 | 12,083 | 1828 | 3.682 | 0.283 | 13.93 | 1.371 | 60.42 / 60.49 |
| medium, cap 60 | 3.08, 3.97, 3.46 | 10579 | 12,038 | 4727 | 3.924 | 0.286 | 44.81 | 1.536 | 60.19 / 60.77 |
| high, cap 60 | 3.58, 4.19, 3.60 | 10569 | 12,025 | 6703 | 4.085 | 0.293 | 57.07 | 1.649 | 60.13 / 60.92 |

Late steps and mean step, ms, in windows of 10 s of sim time:

| Window, s | without 1 | without 2 | without 3 | low, 60 | medium, 60 | high, 60 |
| --- | --- | --- | --- | --- | --- | --- |
| 0 to 10 | 0, 3.318 | 0, 3.314 | 1, 3.329 | 536, 3.953 | 1475, 4.349 | 1609, 4.511 |
| 10 to 20 | 3, 3.257 | 8, 3.244 | 4, 3.241 | 546, 3.798 | 788, 3.900 | 992, 3.996 |
| 20 to 30 | 0, 3.015 | 0, 3.009 | 0, 3.027 | 168, 3.561 | 559, 3.789 | 1002, 4.003 |
| 30 to 40 | 0, 3.018 | 0, 3.010 | 0, 3.033 | 157, 3.579 | 622, 3.825 | 975, 4.025 |
| 40 to 50 | 0, 3.020 | 0, 3.040 | 0, 3.001 | 173, 3.598 | 593, 3.798 | 1011, 3.990 |
| 50 to 60 | 0, 3.026 | 0, 3.011 | 0, 2.988 | 229, 3.628 | 613, 3.919 | 992, 4.021 |

- Without the page (scene node and bridge up): 3, 8, 5 late steps; 15 of the 16 are in 10 to
  20 s (the window of section 1.3), 1 in 0 to 10 s; mean step 3.098 to 3.105 ms (mean 3.101).
- The mean step against 3.101 ms: low +0.581 ms, medium +0.823 ms, high +0.984 ms (gate 1, 3.2,
  against its 3.096 ms: +0.530, +0.676, +0.868). The mean publication: +0.078 to +0.088 ms
  (gate 1: +0.074 to +0.087).
- Late steps with the page: low 1828, medium 4727, high 6703 (gate 1: 1200, 3255, 5460). The
  0 to 10 s window has the most late steps in each page run (536, 1475, 1609).
- Largest steps: 13.93 ms (low, at 53.4 s), 44.81 ms (medium, at 53.2 s), 57.07 ms (high, at
  36.2 s); the runs without the page 4.79 to 4.94 ms. The page runs have large steps at 36.2 to
  36.3 s, 50.2 to 50.4 s and 53.2 to 53.4 s of sim time, as in gate 1 (3.6). No cause is claimed.
  The step of 309.20 ms of gate 1 low (3.2) did not come again: the largest step of low here is
  13.93 ms.
- Wall time over sim time: 0.07 s (low) to 0.79 s (high) more than sim time.

### 4.3 The page and the GPU (MiniPOC)

| Run | Settings read back | Drawn after, s | Animation frames per s, mean (min..max) | Drawn frames per s, mean (min..max) | Card used in epoch, MiB | Chrome GPU process of the run, MiB | Messages to the page (MB) |
| --- | --- | --- | --- | --- | --- | --- | --- |
| without 1, 2, 3 | - | - | - | - | 7605 | - | - |
| low, 60 | low, 60 | 6.0 | 55.0 (53..69) | 54.0 (53..56) | 8084..8114 | 432 | 120,524 (31.4) |
| medium, 60 | medium, 60 | 6.3 | 55.1 (53..66) | 53.8 (52..57) | 8239..8263 | 576 | 120,581 (31.4) |
| high, 60 | high, 60 | 5.5 | 56.0 (53..87) | 54.1 (53..58) | 8384..8405 | 703 | 120,649 (31.4) |

- In the epoch the page adds 479 to 800 MiB to the 7605 MiB of the runs without it (low +509 at
  most, medium +658, high +800; gate 1: +522, +641, +787). The card used before each run: 5262 to
  5282 MiB; after each page run 10 MiB more than before it.
- The viewer drew 53.8 to 54.1 frames per s at cap 60 (gate 1: 55.8 to 56.1).
- The page subscribed to 10 of the topics that the bridge advertised: `/diagnostics`,
  `/fcs/actuators/command`, `/fcs/actuators/state`, `/fcs/plant/run`, `/fcs/scene`,
  `/fcs/sensors/imu`, `/fcs/sensors/radar_port`, `/fcs/sensors/radar_stbd`, `/joint_states`,
  `/tf` (gate 1: each of 16 topics; the copy subscribes on use, 6.3). About 120,500 messages and
  31.4 MB in each page run (gate 1: 148,000 and 25.4 MB): fewer messages, but `/fcs/scene` (the
  shape of the craft) and the hull mesh are in the bytes.

### 4.4 The store rates of the page (record only)

The `set` calls per s of three stores of the page, in the epoch (seconds of wall time less 1 s
at each end). They are the messages per s of their topics, counted at the socket of the page:
each store calls `set` one time for each message (`vessel/vn300.ts:23`,
`vessel/linkOverlays.ts:184`, `vessel/actuatorCommands.ts:52`; `ros/topics.ts` `watchTopics`
calls the handler one time for each message, with no thinning). The `actuators` store is a
`derived` of the two actuator topics: it runs for each message of either.

| Run | `vn300` | `radarReadings` (two radars) | `actuators` (command + state) |
| --- | --- | --- | --- |
| MiniPOC low, 60 | 370.0 | 718.7 (360.1 + 358.6) | 449.4 (249.7 + 199.7) |
| MiniPOC medium, 60 | 376.8 | 709.9 | 446.1 |
| MiniPOC high, 60 | 372.0 | 714.6 | 444.4 |
| SiFly low, 60 | 371.8 | 721.7 (357.5 + 364.1) | 420.0 (220.0 + 200.0) |

So the three stores get about 1500 `set` calls per s, against the 200 to 400 per s of each
topic that Task 11 named. The other topics at the socket (MiniPOC low): `/tf` 249.7 per s (the
plant 200 and the scene node 50), `/joint_states` 199.8, `/diagnostics` 3.2. The cost of these
calls in the page is not measured.

### 4.5 The SiFly with the FS2 contract controller

The FS2 worktree `~/claude-scratch/2026-12-17/controller/fcs-sandbox2` is on the branch
`hs3-contract` (read only). `desk_gate.py --desk vessels/sifly/sifly.py --sifly` runs
`sifly_loop_gate.gate_realtime` (the controller node `fcs_sifly_contract` as that gate starts
it, the setpoint of the trim, `loop.launch.py mode:=realtime controller:=none`, calm water,
60 s after the reset) in place of the MiniPOC loop, with `HS_STORE` the SiFly store and
`FCS_SANDBOX2` that worktree. Four runs, 2026-12-18 23:02 to 23:10, one at a time. The first two
runs were meant as "without" and "low": a fault of the shell of the runner gave no option to
the script, so both ran with the defaults (medium, cap 60); they are kept as medium runs a and b.
Then one run without the page and one at low, cap 60.

| Run | Load before (1, 5, 15 min) | Steps | Late steps | Mean step, ms | Mean publication, ms | Largest step, ms | Sim s / wall s | In flight | Drawn frames per s | Card used in epoch, MiB |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| without | 2.40, 3.40, 3.46 | 12,070 | 0 | 1.836 | 0.216 | 2.56 | 60.40 / 60.36 | yes | - | 6874 |
| low, 60 | 1.19, 2.74, 3.22 | 12,060 | 2 | 2.115 | 0.287 | 5.83 | 60.35 / 60.30 | yes | 54.1 (53..59) | 7341..7358 |
| medium, 60, a | 2.74, 3.83, 3.54 | 12,051 | 73 | 2.343 | 0.293 | 35.74 | 60.28 / 60.30 | yes | 54.1 (53..58) | 7456..7480 |
| medium, 60, b | 2.92, 3.75, 3.56 | 12,060 | 38 | 2.319 | 0.283 | 35.15 | 60.33 / 60.32 | yes | 54.3 (53..57) | 7464..7490 |

- In flight in each run (the rule of `sifly_loop_gate`: no touch, no plant fault, the whole
  epoch). The stand-in left the fallback at step 41 in each run and did not go back.
- The mean step against the run without: low +0.279 ms, medium +0.507 and +0.483 ms. Late
  steps: 0 without; 2 at low; 73 and 38 at medium (in each window of 10 s).
- The answers of the controller: the largest interval between two fresh setpoints at the gate
  was 82.4 ms (without), 91.1 ms (low), 109.2 ms (medium a, at state 979: 1 interval above the
  stale limit of 100 ms) and 87.7 ms (medium b); the stand-in did not go to the fallback in any
  run. Record 6 of `docs/validation/sifly_loop.md` (no page): 81.6 to 98.6 ms.
- The page: 121,000 messages and 15.1 MB in each page run; the store rates are in 4.4.

### 4.6 What this run does not cover

- One run for each tier; the scatter of the page runs is not measured. The session differs from
  the sessions of section 3 (load, other processes).
- No sea (calm), no `/fcs/view/*` topics (slice 2): the wake lift, the spray from the loads and
  the hull effects of slice 2 do not run. The spray and the trail of WG draw from the pose
  (seen in the shots).
- The MiniPOC dives after 7.08 s: most of the epoch shows a craft under the water, upside down.
- The wall time of each step is not measured.

## 5. Parity check of the rows of slice 1 (Task 14)

By hand on 2026-12-18 23:10 to 23:20, with a scratch script that drives the page through the
DevTools protocol (`~/claude-scratch/2026-12-18/live-desk/parity/parity.py`; the `Chrome` class
and `desk_side` of `desk_gate.py`, viewport 1600 x 1000) and a ROS node that publishes
`/joint_states` and reads `/tf` and `/fcs/plant/run`. Screenshots and the text of the page at
each shot: `~/claude-scratch/2026-12-18/live-desk/shots/` (folders `parity/`, `parity-loop/`,
`parity-sifly/`, and the gate shots `desk_gate_*.png` of section 4). The steps:

1. A bridge alone (no scene node) and the page served as `hs desk` serves it: shot `parity/01`.
2. `hs desk vessels/minipoc/minipoc.py`, no plant: shots `parity/02` to `04`; `/joint_states`
   from the script, all 0, then flap_port 0.26, flap_stbd -0.12, yaw 0.26 and rake 0.17 rad.
3. `hs desk` of the MiniPOC with the MiniPOC trim loop: the reset by the service, shots at 3.7 s
   (`parity-loop/10`), 5.6 s (`11`, the Diagnostics pane from the Panels menu), then the reset
   chip of the viewer and shots 2.5 s and 5.8 s after it (`12`, `14`, the Sensors and Actuators
   panes from the Panels menu). Each shot is within 6 s of a reset (the craft in flight).
4. `hs desk vessels/sifly/sifly.py`, no plant: `/joint_states` elevator_p 0.3 and elevator_s
   -0.3 rad (`parity-sifly/20` to `22`); and the SiFly gate runs of 4.5 with the controller
   (shots `desk_gate_sifly_*`).
5. The moving surfaces near the camera (follow-up of Task 14, 2026-12-18 23:30 to 23:50; script
   `parity/flaps.py`): `hs desk` of each craft, no plant; the script publishes at 100 per s a
   still pose `map` to `base_link` (1 m above the calm sea) and `/joint_states`, both with a sim
   stamp that goes up with the wall time. Angles (for sight only, no source): MiniPOC flaps +10
   then -7 deg (-7 deg is the lower flap limit of `minipoc.py`), yaw (rudder) +10 then -10 deg;
   SiFly elevator_p and elevator_s +8 then -8 deg. The camera: 20 wheel steps in and a drag of
   120 px up (view v0, from below the water surface), then a drag of 250 px to the side (v1).
   Shots `parity-flaps-<craft>-<view>-<a|b>.png` (a: the positive set, b: the negative set).

The rows of design section 8 with slice 1: 18 rows with "1", and the row "Controller pane,
Inspector pane" with "1 / 4" (its slice 1 part: an opened or dropped file). Total 19.

| Row of design 8 | Seen | What was seen, or why not |
| --- | --- | --- |
| Dock, presets, saved layout, dev flags, help | seen in part | the dock with its panes; panes opened from the Panels menu (Diagnostics, Sensors, Actuators); `?port=` of `hs desk`. Presets, `?layout`, `?wakeprof` and help (H, ?) not tried |
| Plots of any topic, editor, windows, zoom | seen in part | rows on the HS `stamp` clock in each plot; the page subscribed to 10 of the advertised topics only (4.3); the time axis starts again at a reset. Editor and zoom not tried |
| Default plots and stat cards | seen working | "Height · Range · Speed" (Height, Range radar_port, Range radar_stbd, Speed imu), "Pitch · Roll · Yaw rate", "Angle" (the six joints and flaps), "Shaft"; Stats card speed 6.01 m/s, height 0.15 m, pitch -2.80 deg at 3.7 s (`parity-loop/10`) |
| Connection chip | seen in part | "Connected", "System: ONLINE" in each shot. PARTIAL and OFFLINE not made |
| Map anchor and the re-anchor | not seen | no step moved the craft 15 km or onto land; the anchor was not read |
| Attitude widget | seen working | draws the meshes of the scene: the MiniPOC with its hull, the SiFly foils and mast (`parity-loop/10`, `parity-sifly/22`) |
| 3-D viewer, sky, sea, render, settings, frame cap | seen in part | sky and calm sea in each shot; the tiers low, medium, high and the cap 60 read back and drawn (4.3). Terrain, seabed and underwater not looked at |
| Camera rig | seen in part | the default view keeps the craft in the picture (gate shots at the end of the epoch). Orbit and zoom by hand seen in step 5 (a drag and the wheel); on board not tried |
| Boat and its articulation (frames) | seen in part | step 5: the MiniPOC rudders turn about the rudder stock between yaw +10 and -10 deg (`parity-flaps-minipoc-v1-a`, `-b`: the rudder foil changes its direction; hulls, struts and pods stay). On `/tf`: yaw 0.26 rad gives 14.90 deg, yaw and rake 0.26 + 0.17 rad give 17.78 deg (both below `base_link_fsd`). Rake turns only on `/tf`: not driven in step 5, not seen in the picture. With no body pose on `/tf` the page holds the oldest set of each frame (Task 10 report, concern 5), so the turns of step 2 did not show |
| Flaps and moving panels turn | seen working | step 5: the MiniPOC flap faces along the trailing edge of the front foil turn between +10 and -7 deg (the flap face seen from below changes width: `parity-flaps-minipoc-v0-a`, `-b`, `-v1-a`, `-b`); the SiFly outer elevator panels turn between +8 and -8 deg (`parity-flaps-sifly-v0-a`, `-b`, `-v1-a`, `-b`). The rest of each foil, the strut and the mast stay. That the turn axis is the hinge line is seen only as "the leading edge of the face stays on the foil"; not measured. `/tf`: MiniPOC `front_foil.flaps[0]` 14.90 deg for 0.26 rad, `flaps[1]` 6.88 deg for -0.12 rad; SiFly `elevator.flaps[0]` and `[1]` 17.19 deg for 0.3 and -0.3 rad |
| Propellers | seen working | fixed flat discs (design row 8, CHANGED: `ScenePropeller`, `scene.ts:228-239`): the dark discs at the ends of the pods in `parity-flaps-minipoc-v0-a` and `-v1-a` and `parity-flaps-sifly-v0-a`. They do not turn (as the design gives). At the default camera distance they are too small to see |
| Hull | seen working | `hull.glb` drawn on the MiniPOC through the `assets` capability of the bridge of `hs desk` (`parity/02`, `parity-loop/10`). With a bridge with no allowlist (step 1 bridge) the page drew the craft with no hull and the warning "Display mesh not loaded: hull.glb: Failed to retrieve asset ..." (ruling R-T10; `parity-try1/04`) |
| Flight card | seen working | h 0.150 m, θ -2.8 deg, φ 0.3 deg, v 6.01 m/s, ψ rate 0.5 deg/s at 3.4 s of sim time (`parity-loop/10`); SiFly h 0.200, v 5.95 (gate shot) |
| Sensors pane, range cones | seen in part | seen: the range plots and the cones; not seen: the content of the Sensors pane (it opened as a tab beside the Diagnostics pane; its content is not in a shot). The range plots of both MiniPOC radars and both SiFly A121; green cones below the SiFly in flight (`desk_gate_sifly_low60_end.png`); `PlantRun` gave `radar_names` and half angle 0.4625 rad for each MiniPOC radar |
| Actuators pane, strip, ticks, propeller bars | seen working | the strip with a command tick and a state bar for each thing (rake 2.8 deg, props 51 rev/s; SiFly elevator -3.8 deg, shaft 37 rev/s); the Actuators pane (δ of each joint and flap) in `parity-loop/14`. With the script's `/joint_states` the SiFly strip showed 17.2 and -17.2 deg |
| Sim reset chip | seen working | the chip "reset" of the viewer: `PlantRun.epoch` 1 to 2, the plots start again at 0 s (`parity-loop/12`) |
| Connection states over the viewer | seen working | "Waiting for /fcs/scene…" with the bridge and no scene node (`parity/01`); the craft drawn 2 s after the scene node started |
| Diagnostics of the plant | seen working | the chip "5 warnings" in the toolbar (`parity-loop/11`; "6 warnings" in the later `parity-loop/14`); the Diagnostics pane with the WARN rows `hs_plant: drag_table...` (`parity-loop/11`) |
| Controller pane, Inspector pane (from a file) | not seen | no document file was opened or dropped |

Of 19 rows: seen working 10; seen in part 7 (the row names parts that were not tried or not
seen: dock, plots, connection chip, 3-D viewer, camera rig, articulation, Sensors pane); not seen 2
(map anchor, the Controller and Inspector panes).

Seen once more, not a row: in two tries, when the script published `/joint_states` with stamps 1 s
and 2 s before the plant started (step 2, then step 3 in the same page), the Flight card and the
plots stayed empty for 20 s after the reset (the script stopped). In a page with no such
messages before the plant (`parity-loop`), the Flight card had values at once.

The cause (measured in the follow-up, script `parity/flaps.py ahead`, folders `shots/ahead-*`):
neither the pose ring (`poseTracker.applyTf`, `poseTracker.ts:198-201`, takes only `map` to
`base_link`) nor a drop of messages. The page got the plant's messages (in 5 s: `/tf` 1245,
`/fcs/sensors/imu` 1838), but the Flight card showed "—" in all rows, VN-300 rows too. The page
threw `RangeError: Invalid array length` in uPlot's axis `splits`, called from
`chart.batch` in `quietly` (`desk/web/src/lib/components/Chart.svelte:183-196`). With no plant,
the exception came 1.2 s after the second foreign message, and the Flight card stayed empty. With
the same sequence and no foreign messages (control run), the Flight card had values (h 0.136 m,
θ -3.1 deg, v 6.01 m/s).
The path read in the code: the first foreign message starts the warm-up of the row clock, the
second (stamp 2 s) takes the clock (`stores/telemetryRows.ts:61-68`) and gives one row;
`plotView.follow` then sets the range to [2, 2] (`workspace/plotView.ts:33-35`: `min` = `time[0]`
= `max`), and `chart.setScale('x', {min: 2, max: 2})` gives uPlot a zero-width x axis. After the
exception no store change reached the page (the exception is in a Svelte effect with no error
boundary). The [2, 2] range is read from the code, not measured in the page. Any first plot data
with one row can do this: a plant gives two rows or more in the first frame, so the loop runs did
not show it.

## Size of the desk environment (2026-12-19)

The environment `desk` has `no-default-feature = true`: it holds Node.js only, not the Python core.
`du -sh .pixi/envs/desk`: 1.9G before, 178M after. `pixi.lock` moves only the `desk` environment
(and drops the orphan ruff 0.17.8 entry that only it used). `install-desk`, `build-desk`,
`test-desk` (1208 passed) and `check-desk` (1 baseline error, `Ranger.svelte:61`) pass.

## 6. The host read of the drag check in the dive (design 14.5 item 1, 2026-12-19)

Question: do the late steps in the dive come from the host read of `DragCheck._events`
(section 1.3)? Main f2b1802c, no change to the repository. A hook on `PYTHONPATH`
(`sitecustomize.py`) wraps `read_strip_drag` as `sim/validity.py` sees it, in each process that
loads it. There are two arms:
- control: the read passes through.
- cut: the first result is kept and given again, so there is no host read after the first call.

The decision rule was written before the runs:
- The read matters if control has 8 late steps or more in the dive in sum, and cut has at most
  one third of control.
- Else item 1 closes as "keep".

Raw data, the hook and the tools are in `~/claude-scratch/2026-12-19/drag-read/`.

### 6.1 The core alone

The run file of the MiniPOC with the command of the trim, 30 s, 6000 steps (`offline.py`):
- The truth of every step is bit-equal in the two arms.
- The health kinds of every step are equal in the two arms. There are 1163 steps with
  `section_reynolds` in each arm.
- The mean step at 12.475 to 18.285 s: 3.495 ms (control), 2.492 ms (cut).
- The largest step in that window: 4.06 ms (control), 3.57 ms (cut).

So the cut arm changes the cost of the step only.

### 6.2 The loop

The setup: the gate `realtime` of `loop_gate.py` (MiniPOC, 60 s, no page), called through
`loop_run.py`. That wrapper adds windows of 1 s, the dive window 12.4 to 18.4 s and the count of
`/diagnostics` arrays of the plant. There were 16 runs, one at a time, with the arms in turns, 8
of each, under the memory limit of 16 G. The load before each run (1 min) was 1.18 to 2.86. The
free GPU memory before each run was 10426 to 10431 MiB.

The checks:
- In each run, the hook in the plant process got 1163 calls. Control made 1163 real reads and
  cut made 1.
- Each run sent 9 `/diagnostics` arrays of the plant in the dive, in the two arms.

| Arm | Late steps in the dive, per run | Sum, dive | Sum, whole run | Mean step in the dive, ms | Largest step in the dive, ms (median, max) |
| --- | --- | --- | --- | --- | --- |
| control | 0, 0, 2, 17, 3, 1, 0, 3 | 26 | 42 | 3.463 | 4.66, 4.94 |
| cut | 0, 0, 0, 0, 1, 0, 0, 0 | 1 | 4 | 2.591 | 3.65, 4.14 |

- The rule is met: 26 late steps against 1. So the host read gives most of the ordinary late
  steps in the dive.
- Most of the late steps outside the dive are in the first 3 s of the epoch, where the hook does
  nothing (control_1 had 8 at 0 to 1 s). The difference there between the arms is not explained
  by the hook.
- Limit: no burst of the size of 37 or 320 late steps came in the 16 runs. This measurement
  does not give the cause of those bursts.

### 6.3 Where the cost of the read is

These checks are on the core alone, with the inputs of the 1163 reads of the dive (`subset_probe.py`,
`one_read_check.py`).
- 1 to 60 of the 84 strips are outside the short test (mean 47). There is no coupled lift and no
  stall test from the graph.
- A read of the outside strips only is bit-equal on those strips. It takes 0.85 ms against
  0.86 ms (medians), so the count of strips is not the cost.
- `read_strip_drag` calls `read_branch` for each table of each column (4 tables, so 8 calls), and
  each call is about 40 small numpy operations.
- A read of the two columns of all strips in one pass (`one_read.py`, scratch) is bit-equal on
  3163 input sets of the MiniPOC tables. It takes 0.19 ms against 0.88 ms (medians).

The design of the change: `docs/superpowers/specs/2026-12-19-drag-check-read-design.md`.

### 6.4 The one-pass read

The change: `read_strip_drag` reads the two tables of all strips in one pass (branch `drag-read`).
It is bit-equal to the rule before: `tests/solver/test_drag_tables.py` checks it on synthetic
tables and on the kept tables of the MiniPOC and the SiFly.

The core alone (`offline.py`, the control hook):
- The truth of each step and the health kinds of each step are the same as in 6.1 (the same
  hashes).
- The read takes 0.213 ms per call (1163 calls), against 0.94 ms before.
- The mean step at 12.475 to 18.285 s: 2.759 ms (3.495 ms before, 2.492 ms in the cut arm).
- The largest step in that window: 3.04 ms (4.06 ms before).

The loop: 8 runs with the gate and the windows of 6.2, one at a time, with no page, and with the
control hook (the read passes through). The load before each run (1 min) was 1.46 to 4.20. The
free GPU memory before each run was 10428 to 10431 MiB. Each run sent 9 `/diagnostics` arrays of
the plant in the dive.

| Arm | Late steps in the dive, per run | Sum, dive | Sum, whole run | Mean step in the dive, ms | Largest step in the dive, ms (median, max) |
| --- | --- | --- | --- | --- | --- |
| control (6.2) | 0, 0, 2, 17, 3, 1, 0, 3 | 26 | 42 | 3.463 | 4.66, 4.94 |
| cut (6.2) | 0, 0, 0, 0, 1, 0, 0, 0 | 1 | 4 | 2.591 | 3.65, 4.14 |
| one-pass | 1, 0, 0, 0, 0, 0, 0, 0 | 1 | 1 | 2.792 | 3.47, 4.89 |

- The one-pass read gives the same count of late steps in the dive as the cut arm (1 against 26
  with the read before).
- Limit: these 8 runs came after the 16 runs of 6.2, not in turns with them.
- Limit: no burst of 37 or 320 late steps came. The cause of those bursts is still open.

## 7. The direct loop: the FS2 full node on the plant (controller desk task 7, 2026-12-19)

The setup:
- HS: branch `controller-desk`, gate script of 2b3e65d9 (`ros/scripts/sifly_loop_gate.py
  --loop direct`; the runs used this code before its docstring and README text were written).
- FS2: worktree `~/claude-scratch/2026-12-17/controller/fcs-sandbox2`, branch `hs3-contract`:
  the node of a1930eef and the test entry point of 871f0890 (`tests/ros/raise_once.py`).
- The run file `vessels/sifly/plant.py` (5 ms step, controller period 50 ms, stale limit 2
  periods = 100 ms, trim height 0.20 m, trim pitch 1.35253 deg). Store
  `~/claude-scratch/2026-12-16/sifly/store` (`HS_STORE`). Calm water.
- The node: `ros2 run fcs_controller_node sifly` with the parameters `strategy`, `height` 0.2,
  `speed` 5.9983283423714875 (the trim surge, as the setpoint of the contract loop,
  `sifly_loop.md` 5.1) and `turn_rate` 0. The MPC cache is the default `cache_dir` of the node in
  the FS2 worktree (the kept cache of `sifly_loop.md` 5 and 6): "ready" (the document of the
  node at the gate) after 16.1 to 16.4 s for `tracking`, 6.7 s for `lqi`. No build.
- One run at a time, each from the HS worktree, under `systemd-run --user --scope -p
  MemoryMax=16G -p MemorySwapMax=0`. The scripts and the outputs are in
  `~/claude-scratch/2026-12-19/controller-desk/runs/` (`lockstep.sh`, `realtime.sh`,
  `rt_summary.py`; one folder for each label with the JSON, the logs of the node and of the
  launch, and for real time the raw messages). Each number below comes from the JSON of its
  label in that folder.
- Bands (from `sifly_loop.md` 5.3): height within 0.05 m of the trim height (`BAND_M`, no
  source); pitch within 1 deg of its mean (`PITCH_BAND_DEG`, no source). The brief of the task
  says "pitch within 1 deg of the trim": the JSON gives that offset too, and the verdict uses the
  rule of `sifly_loop.md`. Each run passes both.

```
FCS_SANDBOX2=~/claude-scratch/2026-12-17/controller/fcs-sandbox2 \
HS_STORE=~/claude-scratch/2026-12-16/sifly/store \
  systemd-run --user --scope -q -p MemoryMax=16G -p MemorySwapMax=0 \
  pixi run -e ros python ros/scripts/sifly_loop_gate.py first-loop --loop direct \
  --settle 5 --seconds 60 --strategy <tracking|lqi> [--raise-at-step 4000] \
  --folder <runs>/<label> --label <label>
# the same prefix, then:
  ... sifly_loop_gate.py realtime --loop direct --strategy tracking --seconds 60 \
  --folder <runs>/<label> --label <label>
pixi run -e ros python ros/scripts/sifly_loop_gate.py compare <a.json> <b.json> --folder <folder>
```

### 7.1 Lockstep, 65 s (5 s settle + 60 s)

The measured span is the controller instants from 5 s to 65 s (1201 states, none missing).

| Label | Strategy | Height, m (min, max) | Largest height offset, m | Pitch, deg (min, max, mean) | Pitch offset from mean / from trim, deg | Ticks / commands of epoch 1 | Wall s per sim s |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `lock_tracking_A` | tracking | 0.199226, 0.200000 | 0.00077 | 1.35253, 1.35648, 1.35262 | 0.0039 / 0.0040 | 1301 / 1301 | 0.501 |
| `lock_tracking_B` | tracking | 0.199226, 0.200000 | 0.00077 | 1.35253, 1.35648, 1.35262 | 0.0039 / 0.0040 | 1301 / 1301 | 0.501 |
| `lock_lqi` | lqi | 0.200000, 0.200001 | 0.000001 | 1.35385, 1.35386, 1.35385 | 0.0000 / 0.0013 | 1301 / 1301 | 0.404 |
| `lock_raise` | tracking, raise at step 4000 | 0.199226, 0.200000 | 0.00077 | 1.35253, 1.35648, 1.35262 | 0.0039 / 0.0040 | 1301 / 1301 | 0.503 |

- Each run: `holds` true; each of the 13001 steps of epoch 1 has its true state; each of the
  1301 instants has one tick and one command (0 copies); the sequence grows by 1 from 0.
- `tracking`: each tick from the source `plan` with status 0, 0 not accepted; `solve_time` of
  the ticks 3.3 to 6.7 ms, median 4.46 ms (A) and 4.50 ms (B). The heights and the pitches are
  the numbers of the contract loop (`sifly_loop.md` 5.3: 0.199226 to 0.200000 m, 0.00077 m;
  1.35253 to 1.35648 deg).
- The same run two times (`compare_tracking/compare_AB.json`): the 13001 true states are bit
  equal, and the 1301 commands are bit equal.
- `lqi` holds flight on the HS plant: height within 1e-6 m of 0.2 m in the span. Each tick has
  the source "" (the LQI has no MPC result) and status 0.
- The raise (`lock_raise`): the tick of step 4000 (20 s) has `no_command` = "tracking raised
  RuntimeError('the test entry point raises at this tick')"; its command has the values of the
  command of step 3990 (the command before it); no other tick has `no_command`; the
  plant went on to step 13000. The log of the node has 1 ERROR line and 1 WARN line, both for
  this tick. Against run A (`compare_raise/compare_A_raise.json`): the true states are bit equal
  up to step 4000 and differ from step 4001; the largest difference is 3.0e-6 m of position.
- The start: the launch to the first step of epoch 0 took 2.61 to 2.75 s. One command answered
  step 0 in each run (no copy). The plant sent the record of step 0 12 times (`tracking`) or 1
  time (`lqi`) while it waited. The launch log of each gate run (lockstep and real time, 9 logs)
  has 1 line "command refused (old epoch)": an answer of epoch 0 (sequence 2 or 3) that came after
  the reset of the gate.

### 7.2 Real time, 60 s, `tracking`

The gate resets the plant after a step of epoch 0 after step 20. In epoch 1 the plant waits at
step 0 for the first command, so the counts start at the first accepted command.

| Label | Load (1 min) before | Steps | Late steps | Step + publication, ms (mean) | Largest step / publication, ms | Height, m (epoch: min, max) | Height, m (5 to 60 s) | Largest interval between two commands, ms (at step) | Intervals above 100 ms |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `rt_tracking_1` | 1.09 | 12,095 | 0 | 1.860 + 0.221 | 2.72 / 0.52 | 0.1804, 0.2001 | 0.1992, 0.2000 | 53.8 (10) | 0 |
| `rt_tracking_2` | 1.39 | 12,092 | 0 | 1.865 + 0.231 | 2.86 / 0.51 | 0.1804, 0.2001 | 0.1992, 0.2000 | 56.2 (10) | 0 |
| `rt_tracking_3` | 1.25 | 12,092 | 0 | 1.867 + 0.228 | 2.79 / 0.59 | 0.1804, 0.2001 | 0.1992, 0.2000 | 55.7 (10) | 0 |

- In flight in each run (the rule of `sifly_loop_gate`: the end by sim time, no touch, no state
  missing, no plant fault); in the 0.05 m band for the whole epoch. Pitch in 5 to 60 s 1.3525 to
  1.3565 deg.
- Each of the 1201 instants has one command and one tick; 0 instants with no command. Each tick
  from `plan`, status 0; `solve_time` largest 6.59, 7.02, 6.72 ms, median 4.63 to 4.67 ms.
- The answer of an instant (its command minus its true state, at the gate): step 0 (the new
  start of the strategy) 57.5, 55.6, 59.8 ms; after step 0 the largest 7.6, 7.5, 7.5 ms, median
  5.26 to 5.29 ms; 0 answers after step 0 are above one period (50 ms). The contract loop had
  81.6 to 98.6 ms (`sifly_loop.md` 6.1 gate a): its path has the stand-in between the plant and
  the node.
- The intervals between two commands (1200 in each run; added 2026-12-20, review M4): 562, 573
  and 587 are above one period (50 ms). This is not a delay: the intervals are 50 ms with a small
  spread, median 49.986, 49.985 and 49.993 ms, smallest 47.52 to 48.29 ms, and after the first
  interval the largest is 52.24, 52.35 and 51.83 ms. So about one half fall a little above 50 ms.
  The largest interval is the first one (step 10, after the slow answer of step 0): 53.8, 56.2
  and 55.7 ms. Numbers from `runs/m4_intervals.out` (`m4_intervals.py`, the rule of the gate on
  the raw messages; the counts are those of the JSON of each run).
- The limit that applies in the direct loop (added 2026-12-20, review M5) is the
  `command_timeout_s` of the plant, 0.2 s by default (`src/hydrosandbox/plant/core.py:129`): an
  accepted command older than it gives the note "command stale", and a command whose stamp is
  older than it when it arrives is refused (`TOO_OLD`, `plant/gate.py`). The column "Intervals
  above 100 ms" counts against the stale limit of the stand-in (`stale_periods` 2), which is not
  in this loop. The largest interval, 56.2 ms, is below the two limits.
- The height minimum 0.1804 m is at 0.65 s (step 130): the start of the strategy from the trim
  state at a new epoch. The lockstep runs have it too (0.1807 m in 0 to 5 s, before the span).
- The notes of the plant: "waits for the first command" at 0 s, then "no note" at 0.1 s; no
  "command stale". The health lines are 4 warnings, the same kinds in each run
  (`viscous_setting`, `drag_table_open_sweep`, `wave_part_unsteady`, `radar_acquiring`); no fault.
- CPU (from the reset to the end, 1.00 = one CPU): the plant 0.50, the node 0.19, the gate 0.09.
  Free GPU memory 9685 MiB before and after each run.

### 7.3 The live look (the desk page)

The setup: a zenoh router on port 17448, `hs desk vessels/sifly/sifly.py --no-open`, the page in
Chrome (chrome-devtools tools), then the node (`tracking`), then `loop.launch.py
controller:=direct` in real time. The script is
`~/claude-scratch/2026-12-19/controller-desk/look/live.sh`, the logs and the shots are in that
folder (`look-01` to `look-04`).

- The plant started with the page open: the page subscribes to `/fcs/actuators/command`
  (`ActuatorStrip`) before the plant starts. Step 603 at the first read; 0 lines "command
  refused" in the plant log of the session; 0 ERROR and 0 WARN lines of the node.
- The Controller pane drew the live document (`sifly/tracking`, id `582066a299e10f1c`) with the
  values of each tick (`live`, source `plan`, solve 4 to 5 ms, "0 fallbacks"): `look-01`.
- Fault found: the side bar showed no controller node, so the page could not set `height` or a
  `tuning.*` knob. Slice 1 (8098dd87) had replaced the `fcs_*_controller` groups of fcs-webgui
  with the fixed list `config/nodes.ts`; the row "Parameter sidebar: controllers" of the live
  desk design puts them back in slice 4, and no task of this plan did it. Fix 4b2857fb: the side
  bar adds a card for each `fcs_<vessel>_controller` that the bridge lists (test first). The look
  below is on the page after the fix.
- The page was opened again 3 min after the node started: the latched document came to this late
  page through the bridge (`look-04`), and the steps came at once.
- Height setpoint: 0.2 to 0.25 m in the controller card. `ros2 param get /fcs_sifly_controller
  height`: 0.25. The flight went to 0.25 m (h 0.250 in the flight card; the plots step at about
  189 s; the elevators and the shaft move and settle): `look-02`.
- Knob: `tuning.observer.time_constant` 1 to 2 s. `ros2 param get`: 2.0; the node log "Tuned
  observer.time_constant = 2"; the `tuning` of a live `ControllerStep`: 2.0.
- Manual input: armed (the flight card shows ARMED); three key taps of `ArrowUp` wrote `speed`
  6.298 m/s (`ros2 param get`), and the boat flew 6.31 m/s: `look-03`. The limits are the
  ranges of the parameter descriptors, shown in the card: speed 4 to 15 m/s, turn rate ±1.571
  rad/s (±90.01 deg/s); `manualInput.limitsOf` reads them.
- Console of the page: 0 errors, 1 warning (TilesRenderer version).
- Not seen: the Stats pane shows TARGET "-" with the controller node up (it does not read the
  height setpoint of the node).
- The `lqi` node (added 2026-12-20, final review, no page): its latched document and 20 of its
  `ControllerStep` messages were kept from a lockstep direct loop
  (`runs/probe_e/`). The strict parser reads the document, and `decodeStep` decodes the steps
  against it (fixtures `sifly-lqi.json`, `sifly-lqi-steps.json`, test in
  `src/lib/inspect/parse.test.ts`). The document is of kind `craft` with no `controller` block
  (pycontrol gives the kind of the composition). The steps have empty `command_names`,
  `command`, `checks` and `tuning`: the LQI has no `Result` (`step_fields`, FS2
  `compositions/inspection.py:129`), so the steps carry no live command values (read from the
  code; the pane was not looked at).
  Limit of the check: the step fixture holds the fields as `rosidl_runtime_py` gives them, not
  the decode of the bridge, and `decodeStep` does not refuse unknown keys. The page was not
  opened with this node.

### 7.4 What these runs do not show

- The copy of the first command (FS2 node, a1930eef) is sent only while no subscription of
  `/fcs/actuators/command` has matched. The gate probe and the desk page subscribe to that topic,
  so with them the copy cannot happen; in those 10 starts (9 gate runs, 1 look) the plant started
  each time. Five more lockstep `lqi` starts with no other subscriber of that topic (the rule
  active; `look/starts.sh`: 3 with the node first, 2 with the plant first; the step read from
  `/fcs/plant/truth` only): the plant passed step 0 in each (step 561 to 985 at the read), 0 lines
  "command refused" in the plant logs, 0 ERROR or WARN lines of the node (logs
  `look/logs/start_*`). A lost first command was not seen, so a copy that saves a start is still
  not shown.
- One strategy raise at one tick; a strategy that raises at each tick was not flown (stated
  limit: no fallback, the plant flies the last command).
- Correction 2026-12-20 (final review I1): a stopped node and a new node are now flown. Each
  run: router, plant (`controller:=direct`), node 1 (`tracking`) flies 20 s, node 1 stops, 5 s,
  node 2 (`tracking`) starts. Script `runs/restart.sh`, probe `runs/restart_probe.py` (every
  `PlantTruth` and `ActuatorCommand`), summary `runs/restart_summary.py`; each folder has
  `result.txt` and the logs. The runs of the first set (`*_v1`) have no height in the probe.

  | Run | Mode, reset | Node 1: last sequence | Node 2 before a reset | After the reset |
  | --- | --- | --- | --- | --- |
  | `restart_rt_noreset` | real time, none | 399 | 20 lines "command refused (old sequence)" (sequence 0 to 391); first command accepted 19.95 s after its first command, at sequence 400; height 0.1714 to 0.2000 m in the 46.8 s on the held command (`held_height.txt`) | - |
  | `restart_rt_noreset_v1` | real time, none | 400 | accepted after 20.00 s, at sequence 401 | - |
  | `restart_rt_reset_cli_failed_v1` | real time, none (the reset call failed: no `ros2 service` in the HS environment) | 401 | accepted after 20.05 s, at sequence 402 | - |
  | `restart_rt_reset` | real time, at once when node 2 is ready | 400 | 1 line "command refused (old sequence)", `command_active` 0 in 3305 records | answer "epoch 1: the plant waits at step 0 for a command"; first command accepted 0.03 s after the answer; height 0.1804 to 0.2020 m, last 0.2000 m; `command_active` 5997 of 6117 records |
  | `restart_rt_reset_v1` | real time, at once | 401 | as above | accepted 0.03 s after the answer |
  | `restart_lock` | lockstep, 60 s after node 2 is ready | 795 | the plant waits at step 7960: 0 records, 0 commands of node 2, 0 refused lines in 81.5 s | first command accepted 0.02 s after the answer; 12000 steps in 30 s; height 0.1807 to 0.2001 m |
  | `restart_lock_v1` | lockstep, 60 s after | 930 | waits at step 9310: 0 records, 0 commands, 0 refused lines | accepted 0.02 s after the answer |

  - The log of node 2 has the start lines only ("Starting", "Controller document", "Plant link
    made") until its stop: no line says that the plant refuses or waits.
  - In real time, before the new node was accepted, the plant held the last command of node 1
    (`command_active` 0 in each record).
  - `ros2 service call /fcs/plant/reset std_srvs/srv/Trigger` from the FS2 environment also
    resets the plant (`runs/reset_cli_fs2/call.log`).
  - Not flown: a plant with another run file under a running node (the node keeps its link,
    from the code), a new plant process under a running node (`PlantLink` test only).
- The whole tiers ran one time on HS 62a5d306 (`tier/head.txt`) and FS2 871f0890. The HS commits
  after it (3c277240, one wrapped docstring line; 857a9439; the fix wave of 2026-12-20) got
  focused checks only.
- Calm water only; no sea runs of the direct loop. No desk page during the real time gates.

### 7.5 A command with no sequence (command order design, 2026-12-20)

`ActuatorCommand` has no `sequence` and the gate of the plant has no order rule. A lockstep plant
that waits at a step above 0 sends the record of that step again each second; the FS2 node sends
its last command again on a repeat of the step that it answered last. Trees: hydrosandbox3
branch `command-order`, FS2 branch `hs3-contract` at f4e28572 and later (texts only). Folder
`~/claude-scratch/2026-12-20/command-order/runs/`. Machine: 24 CPUs, load 1.2 to 1.7, GPU free
9788 MiB. The rows of the table in 7.4 are the state before this change.

The restart with no reset (the script, the probe and the summary of 7.4; node 1 flies 20 s,
stops, 5 s, node 2 starts, 30 s more; `tracking`; each folder has `result.txt`):

| Run | Mode | Node 2: first command after "ready" | Accepted after that command | Its `answers_step` | Lines "command refused" | Height with node 2 (m) |
| --- | --- | --- | --- | --- | --- | --- |
| `restart_rt_1` | real time | 0.08 s | 0.00 s | 9380 | 0 | 0.1807 to 0.2045, last 0.2000 |
| `restart_rt_2` | real time | -0.05 s (before the log line) | 0.00 s | 9300 | 0 | 0.1809 to 0.2020, last 0.2000 |
| `restart_lock_1` | lockstep | 0.89 s | 0.01 s | 8020 (the step of the wait) | 0 | 0.1807 to 0.2001, last 0.2000 |
| `restart_lock_2` | lockstep | 0.87 s | 0.01 s | 7990 (the step of the wait) | 0 | 0.1807 to 0.2001, last 0.2000 |

- Before the change (7.4): real time 19.95 to 20.05 s of refused commands; lockstep 0 commands
  until a reset.
- In lockstep the plant made 5 records at the step of the wait in the 5 s with no node (the
  repeats), and the step count went on from that step with node 2 (11592 and 11593 steps to the
  end of the run).
- In real time the plant was on the held command of node 1 from the stop of node 1 to the first
  command of node 2 (26.8 and 26.5 s, of which 16.7 and 16.5 s are the start of node 2): height
  0.2000 m in the 5 s with no node. The low value with node 2 (0.1807 m) is like that of node 1
  from the trim (0.1804 m): the new strategy starts new.

The guards:

| Check | Result |
| --- | --- |
| Lockstep `tracking`, 65 s, 2 runs (`lock_tracking_A`, `lock_tracking_B`, `compare_tracking`) | The 2 runs are bit equal. The digests of the 13001 true states are equal to those of run A of 2026-12-19 (7.1); the 1301 command values are equal; height largest offset 0.0007743 m; 0.5027 (A) and 0.5004 (B) s of wall time per sim second. The compare with run A of 2026-12-19 has no result file: it was made from the two kept files (the final review made it again) |
| The copies in that run | 10 commands more than steps answered, all at step 0: the plant sends the record of step 0 again at each timer tick while the node makes its first solve, and the node answers each repeat with the same command. The plant accepts each; the run does not change (the bit equal result above). No copy at a later step |
| Real time `tracking`, 60 s (`rt_tracking_1`) | 0 late steps of 12094; mean step 1.85 ms, worst 3.0 ms; largest command interval 55.6 ms; height 0.1804 to 0.2001 m in the epoch; verdict pass |
| The line "command refused" | 1 line in the launch log of each of the 3 direct guard runs (0 in `wire_contract`), "(old epoch)": the command in flight at the reset that the gate script makes after the settle. 0 lines in the 4 restart runs |
| The contract loop `first-loop` (`wire_contract`) | Items 1 to 4 pass (5 s settle, 10 s). Item 5 only repeats a result that the caller gives on the command line (`--agreement`); none was given, so the gate wrote "fail" for it. The agreement test itself is in the FS2 tier (block "Built" of the command order design) |

Not shown: a new stand-in process and a controller that starts at a later step in the loop with
the stand-in (from the code only, `ros/README.md`); two nodes at one time; a command lost at a
step above 0 in real time (the next command of the node replaces it 50 ms later); a count of record copies in real time (the result file has none; from the code a real time plant sends no repeat while it steps).

## 8. The sea and the foil waves of the page (plan 2026-12-23, desk water)

**Before.** The page showed calm water when the run file had a sea, because it had no topic with
the sea of the plant. **Now** the plant gives its component table on `/fcs/plant/sea` and the page
adds the same components at the same sim time. The lift forces of the strips
(`/fcs/view/loads`, each 0.050 s) make the foil waves.

Machine: laptop i9-12900H, RTX A2000 8 GB (40 W). **These times are not the record.** The record
machine (RTX 5060 Ti) must fly them again. Page: quality medium, viewer 1002 x 712.

Method of the measures with a boat: the plant node flies 60 steps, then holds the state and moves
the boat straight ahead at 6 m/s. For the step times it also makes one full solver step from the
held state for each published step. The plant alone sinks in some seconds, and the loop with the
FS2 node did not end in 5 minutes on this laptop, thus neither gave a steady view. The scripts
were not kept in the repository.

### 8.1 Height of the sea (M1): passed

450 components, live page, 1600 points up to 20 m from the boat, 5 times: the largest difference
from `Sea.height_m` is 0.001 mm on the GPU and below 1e-8 mm on the CPU. The limit was 5 mm.

### 8.2 Foil waves against the HS free surface (M2): reported, no band

One foil, uniform circulation in HS, same lift, depth and span. HS: the elevation on z = 0 from
the wave part (`segment_wave_velocity`; `walree1999` eq. 2.31, U phi_x + g zeta = 0; the image
cancels the vortex on z = 0). Page: its CPU reference (`wake/reference.ts`, one band, cell 0.2 m),
not the live GPU field. Range: 1 to 10 m behind the foil, at 0, 1 and 2 m from the centre line.

| Speed, m/s | Depth, m | Span, m | Lift, N | Page / HS amplitude | RMS difference | Trough at y = 0, HS / page |
|---|---|---|---|---|---|---|
| 3.5 | 0.4 | 1.2 | 650 | 0.92 to 0.99 | 11 to 14 % | 1.4 / 1.4 m |
| 6 | 0.4 | 1.2 | 650 | 0.96 to 0.99 | 8 to 9 % | 2.4 / 2.4 m |
| 6 | 0.2 | 1.2 | 650 | 0.96 to 0.97 | 9 to 12 % | 2.4 / 2.6 m |
| 12 | 0.8 | 3.0 | 5000 | 0.92 to 0.97 | 4 to 10 % | 7.4 / 7.6 m |

The first trough of the MiniPOC case (6 m/s, 0.4 m) is 19 mm deep in HS and 18 mm in the page.
The page has a Gaussian width for each strip and damping. The waves of struts and spray are visual
and have no comparison.

### 8.3 Cost (M3, M4)

Step time of the plant and frame rate of the page, both on the same GPU, page limit 60 frames/s:

| Sea | Page | Mean step, ms | Frames/s |
|---|---|---|---|
| calm | none | 9.3 | |
| 450 components | none | 10.5 | |
| calm | `main` ff99aa3d | 15.8 to 16.3 | 60 |
| calm | this work | 16.3 to 16.9 | 58 to 60 |
| 225 components | this work | 22.0 | 48 |
| 450 components | `main` (draws calm water) | 19.1 | 60 |
| 450 components | this work | 25.7 | 41 |

The step is above its 5 ms in all cases on this laptop, also with no page. In calm water the new
page costs nothing that this method can show. A sea of 450 components adds approximately 7 ms to
a step and takes the page to 41 frames/s.

Page alone (no solver, no frame limit): calm 7.5 to 8.0 ms for a frame, 450 components 16.0 and
16.2 ms. The first version took 20 to 39 ms. Three changes with the same picture made it less: the
components are in a uniform array (was a texture), the phase of each component is made one time a
frame on the CPU, and the pressure and wash passes add the sea only below the hull.

Publication of one step (plant alone in the gate): 0.29 ms with no reader, 0.33 ms with the page.

### 8.4 Two GPUs in one laptop

With the default flags of the gate, Chrome composites on the Intel GPU and WebGPU uses the NVIDIA
GPU. The viewer is then blank ("WebGPU Device Lost"), also with the page of `main`. It draws with:

```sh
export __NV_PRIME_RENDER_OFFLOAD=1 __GLX_VENDOR_LIBRARY_NAME=nvidia __VK_LAYER_NV_optimus=NVIDIA_only
google-chrome --ozone-platform=x11 --use-angle=vulkan --enable-features=Vulkan --enable-unsafe-webgpu --ignore-gpu-blocklist
```

For `desk_gate.py`, put the flags in `HS_CHROME_FLAGS`. These flags give no WebGL2 context, thus
the attitude visualizer is empty and the gate writes "void: software or no renderer".

### 8.5 A cheaper page with the same picture (2026-12-30)

RTX 5060 Ti, page at medium quality, viewer 898 x 930, the MiniPOC in flight for 12 s, GPU
timestamps of each WebGPU pass. The values are the GPU time of a frame in ms, the mean over the
frames. One run for each cell.

| Pass | 450 components, before | after | calm, before | after |
| --- | --- | --- | --- | --- |
| scene with the water | 1.82 | 0.42 | 0.39 | 0.39 |
| grid of the sea | none | 0.13 | none | none |
| the two wake bands, first pass | 0.37 | 0.29 | | |
| all passes | 4.27 | 2.80 | 2.63 | 2.69 |

The calm water has no gain: the sum of the components was the cost, and a calm sea has none.
The time of the spray changes with the flight (how long the struts are in the water).

- **Grid of the sea** (`waves/grid.ts`). One compute pass a frame puts the height of the sea on 256,
  512 or 1024 nodes a side around the vessel. The water, the wake and the spray read it with a cubic
  B-spline. Against the sum of all components: height within 0.1 % of Hs, slopes within 1 % (rms). A wave
  shorter than 3.7 cells is not on the grid (at 1024 nodes: 0.62 m) and is summed as before, and so is
  a sea with less than 16 components. 3.7 and 16 are choices, with no source.
- **Wake.** The transforms of the strut band had two complex lanes and one was empty. Now they have one.
- **Spray repair.** The spray oscillated at 30 frames/s and exploded after a very short frame. Causes: the
  surface tension used the time of the whole frame, the density correction had no limit in a short
  sub-step, new rows were placed for a different frame time than the particles before them, and the
  artificial pressure was too large. `desk/scripts/spray_bench.py`, rms of the sideways speed (a free
  flight has 0.07 m/s): before 0.20 m/s at 60 frames/s, 0.50 at 30, and single particles to 5.9 with one
  very short frame in ten; after 0.08 to 0.10 at the six patterns of frame time, single particles to
  0.5. The width of the sheet at 30 frames/s: 64 mm before, 5 mm after. **This changes the picture: the
  spray is narrower.**

Not measured: the laptop, and the POC with the page.

### 8.6 The hull waves from the load of the plant (2026-12-30)

Design: `docs/superpowers/specs/2026-12-30-desk-hull-waves-design.md`. The plant gives the page the part of
the hull load that the static pressure does not have. Six checks:

| check | limit | result |
| --- | --- | --- |
| 1. the stations add up to the vertical force of the hull | 1e-9 | passed (test) |
| 2. the load of the hull does not change | equal bits | passed: 4500 poses and 18 falls. A full flight was not compared bit for bit |
| 3. upward impulse over 1 s, 7 landings | 5 % | passed: 0.4 % at most. The first 0.1 s has 67 to 91 % |
| 4. dry hulls: the same kernels run | none | no new kernel; the message is empty (test). Not timed |
| 5. wet: GPU a frame; plant a step | 0.2 ms; 0.05 ms | passed: 2.08 to 2.24 ms (median, MiniPOC, 2 runs each); values 0.03 ms and load 0.004 ms a step. One message each 2 to 4 steps is not in this value |
| 6. hardest POC crash (2.5 m/s down, 15 deg bow down, 25 deg heel) | finite | passed: no error in the page; the new part alone, on the CPU reference of the waves: largest slope 2.4, height 1.4 m |

The largest slope is far above that of a real wave (linear water does not break). The CPU check has no static
pressure of the hull, so it does not give the slope of the full wave.

**What the picture shows.** MiniPOC take-off, touch and a forced fall of 1 m/s: almost no visible change.
POC crash: less white water along the hull after the impact, because the load is then below the static pressure
(47 kN at most). The foils brake a fall: the MiniPOC touches at 0.2 to 0.5 m/s without a forced fall.
The POC with the page on the RTX 5060 Ti: 57 frames/s, a step of 3.8 ms (mean; limit 12.5).

### 8.7 The sea controls (2026-12-30)

The node `hs_sea` (design 7.4; `ros/README.md`, "The sea node") starts with the desk. Its card in the side
bar sets the sea. A MiniPOC flew at its trim for 50 s with no controller, and a script used the card in the
real page:

| Action in the card | Result |
| --- | --- |
| nothing | nothing goes out: the plant keeps the sea of its run file |
| `regular`, 0.15 m | sent after 0.5 s, in use 0.15 s later |
| `spectrum`, 0.2 m, and a swell of 0.1 m (450 waves) | sent after 0.6 s, in use 0.15 s later |
| another direction 2 s later | sent after 0.5 s: 901 waves in the fade |
| another period 1.2 s later | waits 3.9 s for the end of the fade, then sent |
| `calm` | sent after 0.5 s |

The plant refused no sea and the page gave no error.

**Time.** The node does not change the late steps. The MiniPOC with the page at medium quality, 30 s in the sea
`gate450`, one run each: 426 late steps of about 6000 with the node and 440 without it. These late steps
are from the sea and the page. The plant step has 5 ms.

### 8.8 The force arrows and the elevator loads (2026-12-30)

`/fcs/view/loads` has the force and the moment of each part and of each strip in the frame of the part.
The page draws one arrow for each part (key F) and fills the panel "elevator loads" from it. A script
used both in the real page, with the plant alone, in calm water:

| Craft | Force for 1 m of arrow | Fz of the elevators in the panel | Late steps | Time to publish, mean |
| --- | --- | --- | --- | --- |
| SiFly | 500 N | 121 N (one elevator) | 4 | 0.34 ms |
| MiniPOC (with no controller it falls to the water) | 800 N | -34 N and -39 N | 60 | 0.35 ms |
| POC | 50 000 N | -3667 N and -3669 N | 0 | 0.32 ms |

The page gave no error and the panel refused no sample. The analysis file of the MiniPOC has 32 strips and
six components for each strip.

**Scale.** A choice, with no source: 500 N for 1 m on the SiFly, as in fcs-webgui. The force for 1 m goes as the
square of the size of the craft and the body of the arrow goes as the size.

**Time.** MiniPOC with the page at medium quality, 30 s in the sea `gate450`: 476 and 453 late steps with
this change. Section 8.7 has 426 and 440 before it, one run each. The time to publish is the same
(0.31 and 0.34 ms, 0.32 before). The runs do not show if the small difference is real. With the panel open, a
larger window and a near view: 503. In the page a sample of 84 strips takes about 1.9 ms, 20 times each
second (50 with a wet hull), also with the panel closed.

### 8.9 The hinge and joint loads (2026-12-30)

The pane Actuators shows the load of each joint and flap about its axis, from `/fcs/view/hinges`. The plant
sends the topic only while the pane is open or a plot uses it. A script opened the pane in the real page, with
the plant alone:

| Craft, water | Load of a flap or elevator, port and starboard | Lattice value | Load of a rake, port and starboard | Late steps |
| --- | --- | --- | --- | --- |
| POC, calm | -6240 and -6240 N m | -7378 and -7378 | -4309 and -4309 N m | 0 in 20 s |
| MiniPOC, sea `gate450` | -3.7 and -3.7 N m | -4.5 and -4.3 | -2.9 and -2.5 N m | 448 in 25 s |
| SiFly, calm | no section value | -0.17 and -0.17 | no rake | 0 in 18 s |

The page gave no error. The mean time to publish all topics of a step is 0.34 to 0.37 ms with the pane open
(0.31 to 0.35 ms in section 8.8, with the pane closed).

**Limits.** The load of a flap is for a sealed hinge gap, and the gaps of the POC and the MiniPOC are open. It
has no friction and no part from the rate of the flap. The desk shows no torque limit: the project has no limit of
the servos.

### 8.10 The load paint and the plot "Fz by part" (2026-12-30)

Key G paints each strip of the foils with its force per metre of span, then with its lift coefficient. A colour
key shows the range. The plot "Fz by part" is a default plot and reads `/fcs/view/parts`. A script pressed the
button in the real page, with the plant alone in calm water. The page gave no error.

| Craft | Range, force | Range, lift coefficient | Fz of the front or main foil | Fz of an elevator |
| --- | --- | --- | --- | --- |
| MiniPOC | 1 kN/m | -0.5 to 0.5 | -446 N | -37 and -33 N |
| POC | 50 kN/m | -1 to 1 | -280.5 kN | -3.66 kN (each) |
| SiFly | 1 kN/m | -0.5 to 0.5 | -436 N | +121 N (one part) |

The MiniPOC in the sea `gate450`, 30 s, with the same build and with or without the plot:

| | Late steps | Mean publish time |
| --- | --- | --- |
| Without the plot | 506 and 477 | 0.345 and 0.337 ms |
| With the plot | 498 and 498 | 0.366 and 0.366 ms |

The plot adds approximately 0.025 ms for each step and shows no more late steps.

**Choices.** The range is 1, 2 or 5 times a power of ten. It goes up at once and down below 0.4 of itself. These
rules and the colours have no source. **Limits.** The sign of a lift coefficient is that of the normal of the
strip, so on a strut it gives a side and not "up". The load paint hides the air of the ventilation while it is on.
The circulation by ring came later (8.11).

### 8.11 The vortex rings and the circulation (2026-12-30)

Key B draws the rings of the foils and of the wake from `/fcs/view/flow`, with the net strength of each line. The
third state of key G paints the circulation of each ring. A script pressed the buttons in the real page. The page
gave no error, and the main foil and the elevator of the SiFly have opposite colours, as their lifts have.

The cost with the page, sea `gate450`, 35 s for each flight (the SiFly in calm water). The flights with the layer
also have the paint of the circulation in their last seconds.

| Craft | Layer | Late steps | Mean publish time | Mean step | Frames per second |
| --- | --- | --- | --- | --- | --- |
| MiniPOC | on | 764, 878, 804 | 0.428, 0.457, 0.435 ms | 3.04, 3.10, 3.05 ms | 52.0, 51.9, 52.1 |
| MiniPOC | off | 739, 724, 724 | 0.375, 0.364, 0.357 ms | 3.07, 3.07, 3.06 ms | 53.2, 53.0, 53.2 |
| POC (plant alone) | on | 2, 0 | 0.613, 0.611 ms | 3.78, 3.42 ms | 51.8, 52.5 |
| POC (plant alone) | off | 0, 0 | 0.380, 0.381 ms | 3.37, 3.38 ms | 53.5, 53.4 |
| SiFly | on | 3 | 0.402 ms | 1.57 ms | 52.7 |

The layer adds approximately 0.07 ms (MiniPOC) and 0.23 ms (POC) to the mean publish time. The MiniPOC has
approximately 12 % more late steps with it. One of the two POC flights had a longer mean step; the second did
not show it, and the cause is not known. With the layer and the paint off, the plant copies nothing. The page needs a
median of 0.8 ms (MiniPOC) and 1.1 ms (POC) for each message to make the lines, measured in Node.js.

**Choices.** The colours, the 0.001 limit of a wake line and the line widths come from the desk of FS2 and have no
source. **Limits.** At low speed the wake is straight and there are no rings to draw. The message is one step
older than the other topics of the desk. The SiFly has no flight without the layer in this table. The A2000 laptop
is not measured.
