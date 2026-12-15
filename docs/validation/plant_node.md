# The gates of the ROS plant node (stage 7)

Design: `docs/superpowers/specs/2026-12-15-ros-node-design.md`, section 11 ("Built"). Branch
`ros-node`, base `main` 7c3f5e9b. The scripts are `scripts/plant_gate.py` (the core with no ROS)
and `ros/scripts/loop_gate.py` (the three processes of `loop.launch.py`). This page is written by
hand from their JSON results in `~/claude-scratch/2026-12-15/ros-node/gate/` (not in the
repository). Each number is measured on one machine, unless the text says otherwise.

- Machine: NVIDIA GeForce RTX 5060 Ti, driver 595.99.02, one GPU that other sessions share. The
  default environment has Warp 1.19.0 and Python 3.14.10; the environment `ros` has Warp 1.20.1
  and Python 3.14.11 (ruling P10, `ros/README.md`).
- The run: `vessels/minipoc/plant.py` (the MiniPOC on Warp, lift "factors", free surface "wave",
  6 m/s, trim height 0.15 m, step 5 ms, two A121 at 380 Hz and a VN-300 at 400 Hz), the store of
  `HS_STORE=~/claude-scratch/2026-12-15/ros-node/store`.
- The seas (no source for a sea of the plant; the seas of earlier gates, so that the numbers
  compare): `jonswap225` is `Sea.jonswap(0.3 m, 3 s, from 0 deg, seed 1)`, 225 components (the
  sea of the sensors time gate); `gate450` is the gate sea of the sea design, a wind sea (0.2 m,
  2.5 s, from 0 deg) and a swell (0.1 m, 4 s, from 40 deg), seed 1, 450 components;
  `other450` is the same systems with seed 2. A fade from `gate450` to `other450` has 900
  components, below `SEA_ROWS` (1024).
- Memory cap of each run: `systemd-run --user --scope -p MemoryMax=12G -p MemorySwapMax=0`. One
  heavy job at a time.

Commands (from the worktree, `HS_STORE` set):

```
systemd-run --user --scope -q -p MemoryMax=12G -p MemorySwapMax=0 \
    pixi run python scripts/plant_gate.py digest|time|fade|reset|flight --out <file>
systemd-run --user --scope -q -p MemoryMax=12G -p MemorySwapMax=0 \
    pixi run -e ros python scripts/plant_gate.py time|fade|reset|flight|load --out <file>
pixi run python scripts/plant_gate.py compare <default flight> <ros flight>
systemd-run --user --scope -q -p MemoryMax=12G -p MemorySwapMax=0 \
    pixi run -e ros python ros/scripts/loop_gate.py realtime|lockstep|start --folder <gate folder> ...
```

## Verdicts

| Gate | Verdict |
| --- | --- |
| Digest (section 1) | pass: 0 of 480 differ in each sea |
| Lockstep, gate c (section 5) | pass: truth and samples bit equal in 2 gate runs |
| Real time in calm water, gate a (section 4) | no pass rule; the craft is in flight only for the first 7.1 s of the 60 s |
| Real time in the gate sea and during a fade, gate b (section 4) | FAILED: 1065 to 1171 late steps in 60 s; 725 to 745 of about 990 steps late in the fade window |
| The two environments, gate d (section 6) | no pass rule; not bit equal (3.1e-7 m in 2 s) |
| The start, gate e (section 7) | no pass rule; part of the cause found |
| The core time and the fade cost (sections 2, 3) | no target; the free step during a fade is above 5 ms |

## 1. The digest: the core changes no bit (brief step 1, design 7)

480 steps through `Plant` (realtime, the command of the trim) against 480 calls of `sim.advance`
with the command of the trim, from the same trim. The digest of a step: the position, the
attitude, the six body velocities, the angle of each joint and flap and the speed of each
propeller, and each sample with its times, value, status and reason (all floats as hex).

| Case | Steps | Steps that differ | Faults |
| --- | --- | --- | --- |
| calm | 480 | 0 | 0 |
| `jonswap225` | 480 | 0 | 0 |
| `gate450` | 480 | 0 | 0 |
| control: calm, `sim.advance` with the first control of the command + 1e-12 | 480 | 480 | 0 |

The closed loop through the three nodes equals the core alone bit for bit (1 s, lockstep;
`ros/tests/test_loop.py`, `test_a_flight_through_the_three_nodes_equals_the_core_alone`, in
`test-ros`).

## 2. The time of the core (brief step 2)

Environment: the table below is the default environment (Warp 1.19.0). The same gate in the
environment `ros` (Warp 1.20.1, the environment of the nodes): `Plant.step` 3495.4 against
`sim.advance` 3263.5 us calm (+232 us), 3936.0 against 3682.5 us `jonswap225` (+254 us), 4328.0
against 4089.3 us `gate450` (+239 us).

The wall time of one `Plant.step()` and of one `sim.advance` alone: the same free flight from the
trim (the plant cannot hold the body), 50 warm steps, then 480 timed steps; the median of each
round; 3 rounds in one process, the cases in turn (the method of the sensors time gate). The
craft is near its trim in these 2.65 s (calm: the height moves by less than 1 mm).

| Case | `Plant.step` median, us (3 rounds) | `sim.advance` median, us (3 rounds) | Added by the core | Of the 5 ms period |
| --- | --- | --- | --- | --- |
| calm | 3467.3 (3458.1 to 3471.6) | 3232.3 (3231.0 to 3237.5) | +235 us | 4.7 % |
| `jonswap225` | 3845.6 (3841.7 to 3873.8) | 3614.2 (3603.0 to 3617.5) | +231 us | 4.6 % |
| `gate450` | 4284.4 (4276.0 to 4286.2) | 4050.0 (4046.4 to 4055.2) | +234 us | 4.7 % |

There is no target in the design for this number. Cause, from one profile (cProfile, 300 calm
steps): `Plant._made` reads 14 values of the state through `State.__getitem__` (6 velocities and
8 joint, flap and propeller values), and each read builds the whole value table of the state
again (`State._values`: roll and pitch from the quaternion, the speed, the signals). A fix that
reads the table one time per record is small; not made (a measured task).

## 3. The cost of a step during a sea fade (design 5.1)

Environment: the table below is the default environment. In `ros`: held `gate450` 4088.1 us, one
joined table 4724.6 (+636), the fade 4948.9 (+861), `Fade.at` 104.3; free `Plant.step` 4331.5
against 5166.4 us during the fade (+835 us).

During a fade the sea of a step is one `Sea.from_table` of the two scaled tables (`Fade.at`), a
new table of 900 components at each step. Held: the six body velocities held (`sim.state(trim,
held=...)`, the method of `sea_step_time.md`), `sim.advance`; free: `Plant.step` of the run with
`gate450`, without and with a fade to `other450` that starts at time 0, over the same steps. 50
warm steps, 480 timed steps, 3 rounds; median and range of the 3 medians.

| Case | Median, us | Range, us | Against `gate450` alone |
| --- | --- | --- | --- |
| held, `gate450` | 4050.3 | 12.6 | |
| held, one joined table of 900 components (the same object at each step) | 4682.6 | 14.1 | +632 us |
| held, the fade (a new table of 900 components at each step) | 4904.0 | 9.4 | +854 us |
| `Fade.at` alone (makes the table) | 103.3 | 4.5 | |
| free `Plant.step`, `gate450` | 4301.1 | 16.8 | |
| free `Plant.step`, fade `gate450` to `other450` | 5120.3 | 38.0 | +819 us (+19 %) |

So a step during a fade costs about two seas: +632 us for the 450 more components, +222 us for a
new table at each step (of it 103 us to make the table). During a fade between two seas of 450
components the core step is 5.12 ms, above the 5 ms period: real time is not kept during such a
fade (section 4 gives the late steps).

## 4. Real time: three processes (gates a and b)

`ros2 launch hs_plant loop.launch.py mode:=realtime realtime_factor:=1.0` with a run file of the
gate folder that loads `vessels/minipoc/plant.py` and changes only the controller period or the
sea. When the three nodes are up the gate calls `/fcs/plant/reset`, then measures 60 s of sim time
of that epoch (else the start race: the plant steps on the fallback before the controller is up).
The numbers come from the status "timing" of the plant on `/diagnostics`: the step is the wall
time of `Plant.step` in the node, the publication that of all the messages of the step; "late" is
a step that ends after the end of its timer period. The stand-in modes come from its status
"mode". The height comes from `/fcs/mpc/state` (`x[2]`); "in flight" is the time before the down
position leaves the trim value by more than 0.05 m (no source: a gate setting). The gate
subscribes to no topic of the plant. 3 runs of each case, one at a time.

Each run (the steps of the epoch, about 12,100):

| Case | Run | Late steps | Mean step, ms | Mean publication, ms | Largest step, ms (first step / the rest) | Largest publication, ms | Wall s for the sim s | In flight until, s | Stand-in |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| calm, period 50 ms | 1 | 21 | 3.307 | 0.190 | 163.3 / 5.58 | 0.531 | 60.68 / 60.52 | 7.1 | out of fallback at step 40; fallback again at step 8791 (44.0 s), out at step 8830 |
| calm, period 50 ms | 2 | 2 | 3.319 | 0.191 | 160.9 / 4.38 | 0.721 | 60.67 / 60.51 | 7.1 | out at step 40, no fallback again |
| calm, period 50 ms | 3 | 8 | 3.311 | 0.192 | 4.86 (no slow first step) | 0.479 | 60.52 / 60.52 | 7.1 | out at step 40, no fallback again |
| calm, period 20 ms | 1 | 12 | 3.312 | 0.198 | 164.1 / 4.62 | 0.515 | 60.66 / 60.51 | 7.08 | out at step 16, no fallback again |
| calm, period 20 ms | 2 | 6 | 3.316 | 0.198 | 162.2 / 4.53 | 0.540 | 60.67 / 60.51 | 7.08 | out at step 16, no fallback again |
| calm, period 20 ms | 3 | 13 | 3.303 | 0.189 | 4.9 (no slow first step) | 0.463 | 60.52 / 60.52 | 7.08 | out at step 16, no fallback again |
| `gate450`, fade at 20 s, 50 ms | 1 | 1065 | 3.969 | 0.191 | 162.9 / 5.24 | 0.536 | 61.17 / 60.91 | 0.3 | out at step 40, no fallback again |
| `gate450`, fade at 20 s, 50 ms | 2 | 1078 | 3.962 | 0.198 | 168.0 / 6.03 | 0.646 | 61.23 / 60.88 | 0.3 | out at step 40, no fallback again |
| `gate450`, fade at 20 s, 50 ms | 3 | 1171 | 3.978 | 0.190 | 170.0 / 5.52 | 0.458 | 61.15 / 60.90 | 0.3 | out at step 40, no fallback again |

In flight and after (calm; the mean step of the steps before and after the height left the band):

| Case | Run | In flight: steps, late, mean step ms | After: steps, late, mean step ms |
| --- | --- | --- | --- |
| calm, 50 ms | 1, 2, 3 | 1400, 5 / 2 / 1, 3.647 / 3.660 / 3.552 | 10,704, 16 / 0 / 7, 3.263 / 3.275 / 3.279 |
| calm, 20 ms | 1, 2, 3 | 1400, 7 / 4 / 0, 3.666 / 3.650 / 3.540 | 10,701, 5 / 2 / 13, 3.266 / 3.272 / 3.272 |

(The in-flight means of runs 1 and 2 hold the slow first step: 160 ms / 1400 = 0.11 ms.)

The sea change (the windows of 5 s of sim time before, during and after the fade from `gate450`
to `other450`; the craft is under water by then):

| Run | Before (15 to 20 s): late of steps, step + publication ms | During (20 to 25 s) | After (25 to 30 s) |
| --- | --- | --- | --- |
| 1 | 0 of 1004, 3.887 + 0.188 | 745 of 994, 4.369 + 0.189 | 235 of 1001, 4.024 + 0.196 |
| 2 | 6 of 1004, 3.888 + 0.201 | 725 of 986, 4.389 + 0.198 | 251 of 1002, 4.001 + 0.190 |
| 3 | 2 of 1004, 3.897 + 0.189 | 733 of 991, 4.387 + 0.187 | 234 of 1001, 4.018 + 0.189 |

What the tables say:

- The overhead of the node, against the core in the same environment `ros` (section 2). In
  flight (run 3, no slow first step) `Plant.step` in the node is 3.54 to 3.55 ms against 3.50 ms
  in the core alone (+0.05 ms, with the other two processes on the machine), and the publication
  adds 0.19 ms per step (0.19 to 0.20 ms in each case). Against `sim.advance` alone (3.26 ms in
  `ros`) the node adds about 0.48 ms per step in flight. The time of the other callbacks of the
  node (the commands, two per step) is not in these numbers.
- Calm water, real time: 2 to 21 late steps of about 12,100 at 50 ms, 6 to 13 at 20 ms. The sim
  time falls behind the wall time by 0 to 0.16 s in 60 s.
- The first step after the reset took 161 to 170 ms in 7 of the 9 runs (runs 1 and 2 of the calm
  cases, the three runs of the sea case). It was not seen in run 3 of the two calm cases; there
  the wall time is equal to the sim time (60.52 s), which agrees with a fast first step. In the
  core alone (`plant_gate.py reset`, 5 resets) the first step after a reset is 3.7 to 4.4 ms and
  `Plant.reset` itself 77 to 79 ms, in the default environment and in `ros` alike. So it comes
  from the node or the loop, not from the environment; the cause was not found.
- The stand-in at the period 50 ms (equal to the stale limit, the warning of design 9.4): it left
  the fallback at step 40 (the 5th setpoint) in each run, and in 1 of the 3 calm runs it went to
  the fallback again (at 43.96 s; out again 39 steps later, after 5 fresh setpoints). At 20 ms it
  left the fallback at step 16 and did not go back in 3 runs.
- The open loop: with the command of the trim and no feedback the craft leaves its trim height
  after 7.1 s in calm water (in each run) and dives; in the gate sea the height leaves the band at
  once (0.3 s: the waves move the craft by more than 0.05 m). After that the step is of a craft
  under water: 3.27 ms against 3.55 to 3.65 ms in flight.
- The gate sea: 1065 to 1171 late steps of about 12,180 in 60 s; the sim time falls behind by
  0.25 to 0.35 s. During the fade window the step is 4.37 to 4.39 ms against 3.89 to 3.90 ms
  before (+0.48 to +0.50 ms), and 725 to 745 of about 990 steps are late: the step, the
  publication and the callbacks of the node do not fit in 5 ms. Real time is not kept during a
  fade between two seas of 450 components. The windows are approximate: the gate sees the sim
  time through the 1 Hz `/diagnostics`, so the fade starts between 20 s and about 21 s. The
  "during" window can hold up to 1 s with no fade (its mean is a lower bound), and the "after"
  window up to 1 s of the fade (that agrees with its 234 to 251 late steps). The answer for design
  5.1 is the core number of section 3 (+0.82 ms, +0.83 ms in `ros`); here the craft is under
  water.

## 5. Lockstep: two runs are bit equal (gate c, design 7)

`ros2 launch hs_plant loop.launch.py mode:=lockstep` with `vessels/minipoc/plant.py`: 10 s of sim
time (2000 steps) in epoch 0, `/fcs/plant/reset`, 10 s in epoch 1. The gate keeps `/fcs/plant/truth`
(reliable) and the three sensor topics (best effort, depth 50,000 at the gate). The truth of each
step and the samples up to one step before the end, as serialized messages (epoch set to 0).
Two runs of the gate.

| Gate run | Truth: steps, missing, bit equal | `radar_port` samples, bit equal | `radar_stbd` | `imu` | Sim s per wall s (epoch 0, epoch 1) |
| --- | --- | --- | --- | --- | --- |
| 1 | 2000, 0, yes | 3798 and 3798, yes | 3798 and 3798, yes | 3999 and 3999, yes | 1.296, 1.299 |
| 2 | 2000, 0, yes | 3798 and 3798, yes | 3798 and 3798, yes | 3999 and 3999, yes | 1.301, 1.311 |

No sample was lost across the processes (380 Hz and 400 Hz over 9.995 s). The sim time per wall
time is from the arrival at the gate of step 1 to that of step 2000.

## 6. The two environments (gate d, ruling P10)

The closed loop of the core with no ROS (`Plant` in lockstep, `StandIn`, the answer of the trim
controller in float32), 400 steps (2 s), in the default environment and in the environment `ros`.
No pass rule: a number for Denis.

- Bit equal: no, for the true state and for the samples. The true state differs from step 1.
- The largest difference in the 400 steps: position 3.1e-7 m, quaternion 4.3e-8, body velocity
  2.2e-7 m/s, body rate 2.1e-7 rad/s.
- The samples: the counts and the statuses are equal (each environment: 800 VN-300 OK; each radar
  39 ACQUIRING and 721 MEASURED), and the times are bit equal. The largest difference of a value:
  radar distance 1.3e-6 m, amplitude 7.2e-7; VN-300 quaternion 4.3e-8, angular rate 2.1e-7 rad/s,
  velocity 6.3e-7 m/s, acceleration 1.6e-5 m/s^2.
- The versions: Warp 1.19.0 and 1.20.1, Python 3.14.10 and 3.14.11; numpy 2.5.5 and numba 0.68.1
  in both. Which difference moves the bits was not measured.

## 7. The start of the three processes (gate e)

From `ros2 launch` (lockstep) to the first step of the plant; and one `load_run` alone in one
process (environment `ros`).

| Case | One `load_run`, s | Launch to the first step, s |
| --- | --- | --- |
| warm (the store and the Warp kernel cache of this code and Warp version) | 2.3, 2.4 | 5.4, 6.2 |
| no kernel in the Warp kernel cache (an empty `WARP_CACHE_PATH`) | 7.7 | 11.2 |
| no kept trim in the store (a store with the drag tables only) | 3.9 | 38.3 |
| the two | | 44.4 |

The cause of a long first start, found with these measurements:

- The key of a kept trim holds the code id (the SHA-256 of all `.py` files of
  `src/hydrosandbox`) and the platform with the Warp version. So the store has no kept trim at
  the first start in the environment `ros` (Warp 1.20.1; the kept trims of the default
  environment are of Warp 1.19.0) and after each change of the source of the package. Then each
  of the three processes solves the same trim at the same time on the GPU: +32 s against +1.5 s
  for one process alone. Why the three trims together take 20 times longer was not measured.
- The Warp kernel cache is per Warp version. With no kernel there, each process compiles the
  kernels: +5 s.
- The first start of 2026-12-15 (103 s, task 9) had the two causes: the kept trim of Warp 1.20.1
  in the store was written at 16:16:41, 1.4 s before the end of that start, and the Warp 1.20.1
  kernel folders of the kept tables, the free surface and the sea were made during that start
  (16:15:29 to 16:15:59). The rest of the 103 s (44 s today) was not found.
