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
- CPU pressure 0.10 to 0.39 % (before: 0.20 to 0.32 %), IO pressure 0.03 to 0.32 % (before:
  0.09 to 0.15 %): no rise of CPU pressure; IO pressure is higher in two intervals (r4 17.66 s
  and 57.49 s: 0.24 and 0.32 %), and below in others.
- Involuntary switches of the plant: 10 to 60 per s in the intervals, 18 to 53 per s before.
  Higher than before in r4 16.12 s, 17.66 s, 38.41 s and 57.49 s; lower in r1 and r5. The
  count does not separate the late intervals.
- CPU frequency of the plant: a sample at 1.73 GHz in two intervals (r3 1.11 s, r4 57.49 s),
  and also in three of the "10 s before" with no late step.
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
     0.39 core, also before it), and no separation by involuntary switches or CPU frequency.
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
