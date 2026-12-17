# The gates of the ROS plant node (stage 7)

Design: `docs/superpowers/specs/2026-12-15-ros-node-design.md`, section 11 ("Built"). Branch
`ros-node`, base `main` 7c3f5e9b. The measured commits: the gates of task 10 ran on 7420b547
(the digest again on 05c88dff, a change of the gate script only); the fix wave after the final
review measured on 434ccc01 (before its changes) and on 28c42ab2 (after; the results are in
`~/claude-scratch/2026-12-15/ros-node/gate/fix/`); the second fix wave (2026-12-16, the warm
step) measured on 93c74f63 and d47fe7be (`gate/fix2/`, section 4, "The warm step"). Each section
names its commit. The scripts are `scripts/plant_gate.py` (the core with no ROS)
and `ros/scripts/loop_gate.py` (the three processes of `loop.launch.py`). This page is written by
hand from their JSON results in `~/claude-scratch/2026-12-15/ros-node/gate/` (not in the
repository). Each number is measured on one machine, unless the text says otherwise.

- Machine: NVIDIA GeForce RTX 5060 Ti, driver 595.99.02, one GPU that other sessions share. The
  default environment has Warp 1.19.0 and Python 3.14.10; the environment `ros` has Warp 1.20.1
  and Python 3.14.11 (ruling P10, `ros/README.md`).
- The run: `vessels/minipoc/plant.py` (the MiniPOC on Warp, lift "factors", free surface "wave",
  6 m/s, trim height 0.15 m, step 5 ms, two A121 at 380 Hz and a VN-300 at 400 Hz), the store of
  `HS_STORE=~/claude-scratch/2026-12-15/ros-node/store`. Up to d47fe7be the run file gave the
  controller period 50 ms; from afd4913e (ruling P18, 2026-12-16) it takes the default of `Run`,
  20 ms. The numbers of this page are of the run file of their commit: a gate with no
  `--period` is at 50 ms.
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
    pixi run python scripts/plant_gate.py digest|time|fade|reset|flight|first-step --out <file>
systemd-run --user --scope -q -p MemoryMax=12G -p MemorySwapMax=0 \
    pixi run -e ros python scripts/plant_gate.py time|fade|reset|flight|load --out <file>
pixi run python scripts/plant_gate.py compare <default flight> <ros flight>
systemd-run --user --scope -q -p MemoryMax=12G -p MemorySwapMax=0 \
    pixi run -e ros python ros/scripts/loop_gate.py realtime|lockstep|start|first-step \
    --folder <gate folder> ...
```

## Verdicts

| Gate | Verdict |
| --- | --- |
| Digest (section 1) | pass: 0 of 480 differ in each sea (7420b547, 05c88dff and 28c42ab2) |
| Lockstep, gate c (section 5) | pass: truth and samples bit equal in 2 gate runs |
| Real time in calm water, gate a (section 4) | no pass rule; the craft is in flight only for the first 7.1 s of the 60 s |
| Real time in the gate sea and during a fade, gate b (section 4; 7420b547, not run again) | FAILED: real time is not kept during a fade (725 to 745 of about 990 steps late in the fade window, 234 to 251 of about 1000 in the 5 s after it); the steady gate sea in flight was not measured (outside the two windows 85 to 204 of about 10,190 late, of a craft under water: lower bounds). Denis accepted "goal 4 not met, stated" on 2026-12-16 |
| The slow first step of the node (section 4) | cause found: the first step of the plant process (about 160 ms), not of a reset. Removed by the warm step (ruling P19, d47fe7be): the first real step of the node 4.06 to 4.29 ms in 5 of 6 runs and 8.31 ms in 1, against 166 to 181 ms in 3 runs with no warm step; the core 3.83 to 3.89 ms against 152 to 165 ms |
| The two environments, gate d (section 6) | no pass rule; not bit equal (3.1e-7 m in 2 s) |
| The start, gate e (section 7) | no pass rule; part of the cause found |
| The core time and the fade cost (sections 2, 3) | no target; the core cost +231 to +254 us per step on 7420b547, +1 to +44 us on 28c42ab2; the free step during a fade 5.12 ms on 7420b547, 4.90 ms on 28c42ab2 (just below 5 ms; the node adds about 0.19 ms) |

## 1. The digest: the core changes no bit (brief step 1, design 7)

Commit 7420b547 (again on 05c88dff; the fix wave on 28c42ab2, below).

480 steps through `Plant` (realtime, the command of the trim) against 480 calls of `sim.advance`
with the command of the trim, from the same trim. The plant gets one command, stamped 0.0, so
from step 41 (0.2 s, `command_timeout_s`) its steps are in the "command stale" path: the step
still uses the held command, so the digest compares the same command. The digest of a step: the position, the
attitude, the six body velocities, the angle of each joint and flap and the speed of each
propeller, and each sample with its times, value, status and reason (all floats as hex).

| Case | Steps | Steps that differ | Faults |
| --- | --- | --- | --- |
| calm | 480 | 0 | 0 |
| `jonswap225` | 480 | 0 | 0 |
| `gate450` | 480 | 0 | 0 |
| control: calm, `sim.advance` with the first control of the command + 1e-12 | 480 | 480 | 0 |

The control gives no sample on either side (`()`), so it proves that the truth half of the digest
sees a change of 1e-12; it does not prove the sample half.

The fix wave (28c42ab2, after the direct read of `State.__getitem__`, section 2): the digest gate
again gives 0 of 480 in each sea and 480 of 480 for the control. Both sides of the digest read
the state through `state[...]`, so a wrong read could give 0 of 480 too; two more checks cover
it: the test `test_each_read_of_a_state_gives_the_value_of_its_whole_table`
(`tests/sim/test_state.py`: each handle gives the same float as the whole table, after 5 steps)
and the flight of gate d (section 6) in each environment, bit equal before (task 10) and after
(truth and samples; `gate/fix/flight_compare_*_before_after.json`).

The closed loop through the three nodes equals the core alone bit for bit (1 s, lockstep;
`ros/tests/test_loop.py`, `test_a_flight_through_the_three_nodes_equals_the_core_alone`, in
`test-ros`).

## 2. The time of the core (brief step 2)

Commit 7420b547 (the fix wave: 434ccc01 and 28c42ab2, at the end of this section).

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

These timed steps come after 50 warm steps, so they are in the "command stale" path (section 1);
the node in flight gets a fresh command at each step. The comparison "node against core" of
section 4 mixes the two paths (the path changes no physics; the cost of the status check is the
same).

There is no target in the design for this number. Cause, from one profile (cProfile, 300 calm
steps): `Plant._made` reads 14 values of the state through `State.__getitem__` (6 velocities and
8 joint, flap and propeller values), and each read built the whole value table of the state
again (`State._values`: roll and pitch from the quaternion, the speed, the signals).

The fix wave: `State.__getitem__` reads a signal or a body velocity at once, with no table (the
same floats; any other handle goes through the table as before). The same gate, the same day,
before (434ccc01) and after (28c42ab2), in each environment (`gate/fix/time*_before.json`,
`time*_after.json`):

| Environment, case | Before: `Plant.step` / `sim.advance`, us | Added | After: `Plant.step` / `sim.advance`, us | Added |
| --- | --- | --- | --- | --- |
| default, calm | 3484.9 / 3244.3 | +241 | 3269.9 / 3244.7 | +25 |
| default, `jonswap225` | 3934.7 / 3664.7 | +270 | 3671.0 / 3627.3 | +44 |
| default, `gate450` | 4318.4 / 4076.9 | +241 | 4102.7 / 4066.0 | +37 |
| `ros`, calm | 3503.1 / 3260.5 | +243 | 3294.2 / 3266.4 | +28 |
| `ros`, `jonswap225` | 3939.5 / 3691.6 | +248 | 3681.9 / 3681.2 | +1 |
| `ros`, `gate450` | 4340.1 / 4104.2 | +236 | 4149.4 / 4128.7 | +21 |

Medians of 3 rounds. The +1 us of `ros` `jonswap225` has one slow round of `sim.advance`
(3799 us; the other two 3648 and 3681 us). So the core now adds 0.0 to 0.9 % of the 5 ms period.

## 3. The cost of a step during a sea fade (design 5.1)

Commit 7420b547, before the read fix of section 2 (the free `Plant.step` numbers hold the old
core cost of about 0.24 ms; the held numbers do not use `Plant`).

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

The fix wave ran this gate again after the read fix of section 2 (28c42ab2; `gate/fix/fade_after.json`,
`fade_ros_after.json`): free `Plant.step` 4087.0 us with `gate450` and 4895.3 us during the fade
(+808 us); `ros` 4101.1 and 4917.2 us (+816 us); held: `gate450` 4038.8, one joined table 4687.1
(+648), the fade 4901.2 (+862), `Fade.at` 104.9 us. So the core step during the fade is now 0.08
to 0.10 ms below the 5 ms period; in the node the publication (about 0.19 ms) and the command
callbacks come on top, so a fade step in the node still does not fit in 5 ms. The realtime run of
section 4 was not made again.

## 4. Real time: three processes (gates a and b)

The runs of task 10 (7420b547, before the read fix of section 2). `ros2 launch hs_plant
loop.launch.py mode:=realtime realtime_factor:=1.0` with a run file of the gate folder that loads
`vessels/minipoc/plant.py` and changes only the controller period or the sea. When the three
nodes are up the gate calls `/fcs/plant/reset`, then measures 60 s of sim time of that epoch
(else the start race: the plant steps on the fallback before the controller is up). (The fix
wave changed the gate: it waits for a step of the plant before the reset; see "The slow first
step" below.)
The numbers come from the status "timing" of the plant on `/diagnostics`: the step is the wall
time of `Plant.step` in the node, the publication that of all the messages of the step; "late" is
a step that ends after the end of its timer period. The stand-in modes come from its status
"mode". The height comes from `/fcs/mpc/state` (`x[2]`); "in flight" is the time before the down
position leaves the trim value by more than 0.05 m (no source: a gate setting). In these runs the
gate subscribed to no topic of the plant other than `/diagnostics`. 3 runs of each case, one at a
time.

Each run (the steps of the epoch, about 12,100):

| Case | Run | Late steps | Mean step, ms | Mean publication, ms | Largest step, ms (first step / the rest) | Largest publication, ms | Wall s for the sim s | In flight until, s | Stand-in |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| calm, period 50 ms | 1 | 21 | 3.307 | 0.190 | 163.3 / 5.58 | 0.531 | 60.68 / 60.52 | 7.1 | out of fallback at step 40; fallback again at step 8791 (44.0 s), out at step 8830 |
| calm, period 50 ms | 2 | 2 | 3.319 | 0.191 | 160.9 / 4.38 | 0.721 | 60.67 / 60.51 | 7.1 | out at step 40, no fallback again |
| calm, period 50 ms | 3 | 8 | 3.311 | 0.192 | 4.955 (no slow first step) | 0.479 | 60.52 / 60.52 | 7.1 | out at step 40, no fallback again |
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

(The in-flight means of runs 1 and 2 hold the slow first step: 160 ms / 1400 = 0.11 ms. The clean
in-flight values are those of run 3: 3.54 to 3.55 ms.)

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
- The slow first step of the measured epoch: 161 to 170 ms in 7 of the 9 runs (runs 1 and 2 of
  the calm cases, the three runs of the sea case); not seen in run 3 of the two calm cases (there
  the wall time is equal to the sim time, 60.52 s). It is the first step of the plant PROCESS,
  not a cost of the reset (the final review of the branch, I1; the record of task 10 said "the
  cause was not found" and put it on the reset). See "The slow first step" below.
- The stand-in at the period 50 ms (equal to the stale limit, the warning of design 9.4): it left
  the fallback at step 40 (the 5th setpoint) in each run, and in 1 of the 3 calm runs it went to
  the fallback again (at 43.96 s; out again 39 steps later, after 5 fresh setpoints). At 20 ms it
  left the fallback at step 16 and did not go back in 3 runs.
  Note 2026-12-17: the stale limit of these runs (50 ms, `STALE_S`) and the warning of design
  9.4 are deleted; the limit is now `Run.stale_periods` x the controller period (default 2
  periods: 100 ms at 50 ms); see the controller design
  `docs/superpowers/specs/2026-12-16-controller-node-design.md` 17.
- The open loop: with the command of the trim and no feedback the craft leaves its trim height
  after 7.1 s in calm water (in each run) and dives; in the gate sea the height leaves the band at
  once (0.3 s: the waves move the craft by more than 0.05 m). After that the step is of a craft
  under water: 3.27 ms against 3.54 to 3.55 ms in flight (run 3; the means of runs 1 and 2,
  3.65 to 3.67 ms, hold the slow first step).
- The gate sea (gate b). One run holds the steady gate sea and the fade; the brief asked for
  the two cases apart (design 11.4, call 18). The whole run has 1065, 1078, 1171 late steps of
  about 12,180 (the sim time falls behind by 0.25 to 0.35 s). Most of them are in two windows:
  the fade window (20 to 25 s) has 745, 725, 733 of 994, 986, 991, and the window after it (25 to
  30 s) 235, 251, 234 of about 1000: 980, 976, 967 in about 10 s. Outside these two windows only
  85, 102, 204 of 10,187, 10,189, 10,188 steps are late, and before the fade (15 to 20 s) 0, 6, 2
  of 1004.
- During the fade window the step is 4.37 to 4.39 ms against 3.89 to 3.90 ms before (+0.48 to
  +0.50 ms): the step, the publication and the callbacks of the node do not fit in 5 ms. Real
  time is not kept during a fade between two seas of 450 components. The windows are
  approximate: the gate sees the sim time through the 1 Hz `/diagnostics`, so the fade starts
  between 20 s and about 21 s, and the "during" window can hold up to 1 s with no fade (its mean
  is a lower bound). The "after" window can hold at most about 1 s of the fade (about 200
  steps), so its 234 to 251 late steps are not all of the fade; its step is 4.00 to 4.02 ms
  against 3.89 to 3.90 ms before the fade. That cause was not measured.
- The craft of gate b is under water. It leaves the band at 0.3 s; the core flight with the same
  sea and command and no ROS (`gate/probe_flight.log`) is +0.3 m at 3 s, +50 m at 10 s, +73 m
  at 15 s and +76 m at 20 s. Under water a step costs less than in flight (calm: 3.27 ms against
  3.54 to 3.55 ms), and the node step with the steady sea (3.89 ms) is below the core step near
  the surface (4.33 ms in `ros`, section 2). So all counts of gate b are lower bounds, and no
  realtime number exists for a craft in flight in the gate sea. The answer for design 5.1 is the
  core number of section 3 (+0.82 ms, +0.83 ms in `ros`).

### The slow first step (fix wave)

The cause, measured in the core alone with no ROS (`gate/fix/first_step.py`, the script of the
final review; `gate/fix/first_step_before.log`, on 434ccc01): the first `Plant.step` of a new
process takes 156.2 ms (default environment) and 163.4 ms (`ros`), then 3.9, 3.6, 3.5 ms;
`Plant.reset` takes 78.1 and 79.9 ms, and the first step after it 3.9 and 4.0 ms. The gate called
`/fcs/plant/reset` as soon as the three node names existed and the controller subscribed; a node
name exists before the `load_run` of that node ends, so in 7 runs the plant had made no step
before the reset, and the first step of the process was in the measured epoch. (In
`plant_gate.py reset` each reset comes after 50 warm steps, so that gate could not see it.)

The fix wave changed the gate: it subscribes to `/fcs/plant/truth` until a `PlantTruth` with
`step > 0` arrives, deletes that subscription, then calls the reset. 3 runs of 20 s, calm, period
50 ms, on 28c42ab2 (after the read fix; the store had no kept trim of this code at run 1, so its
start took 39.8 s):

| Run | Late steps of the epoch | Mean step + publication, ms | Largest step, ms | In flight (to 7.1 s): late of steps, mean step ms | Wall s for the sim s |
| --- | --- | --- | --- | --- | --- |
| 1 | 5 of 4065 | 3.278 + 0.195 | 4.958 | 0 of 1400, 3.337 | 20.33 / 20.32 |
| 2 | 6 of 4065 | 3.267 + 0.194 | 4.866 | 0 of 1400, 3.333 | 20.32 / 20.32 |
| 3 | 2 of 4065 | 3.272 + 0.191 | 5.014 | 0 of 1400, 3.339 | 20.32 / 20.32 |

No slow first step in any of the 3 runs: the inference of the final review holds. Each plant
process is late by about 160 ms one time, at its first step; a reset costs about 78 ms and a
normal step. In flight the node step is now 3.33 to 3.34 ms against 3.54 to 3.55 ms in the runs
of task 10 (the read fix of section 2). (Since d47fe7be the warm step removes that one slow
step: below.)

### The warm step (second fix wave, 2026-12-16)

Ruling P19 (Denis, 2026-12-16): at the end of its start the plant node calls `Plant.warm()`. It
makes one `sim.advance` on a copy of the state (`State.copy`: its own flow state and its own
sensor state) with the command of the trim and the sea of step 1, and keeps nothing of it. The
results are in `~/claude-scratch/2026-12-15/ros-node/gate/fix2/`.

The run does not change (fresh processes, one per flight; `flights.sh`, `flights.log`,
`compare_*_warm.json`): `plant_gate.py flight` (the closed loop of the core, lockstep, 400 steps)
with and with no `--warm`, in calm water and in `gate450`, in each environment, on d47fe7be
(run file at 50 ms): truth and samples bit equal in the 4 pairs (each with 800 VN-300 samples and
760 samples of each radar, also ACQUIRING, COASTING and INVALID in `gate450`). The flights with no
warm step are also bit equal to the flights of the fix wave (28c42ab2) in each environment
(`compare_*_fix_vs_fix2_nowarm.json`). The tests `tests/plant/test_core.py` (the typed MiniPOC
with a VN-300 in the sea A, and the run file of the MiniPOC with its two radars) assert the same
in one process, and that `warm` makes one call of `advance` and changes no record.

The first real step of a process, the core alone (`plant_gate.py first-step [--warm]`, 3
processes each, `first_step.sh`, `first_step.log`; on 93c74f63 the same numbers with the script of
the fix wave, `first_step_before.log`: 152.1 to 152.3 ms default, 159.8 to 162.5 ms `ros`):

| Environment | No warm step: first steps, ms | Warm step: `warm` ms | Warm step: first steps, ms |
| --- | --- | --- | --- |
| default | 151.8 to 152.3, then 3.61 to 3.64, 3.27 to 3.33 | 152.0 to 154.1 | 3.83 to 3.84, then 3.25 to 3.31 |
| `ros` | 159.5 to 165.1, then 3.59 to 3.70, 3.29 to 3.31 | 160.6 to 162.7 | 3.85 to 3.89, then 3.33 to 3.38 |

The first real step of the plant node (`loop_gate.py first-step`: the three processes in real
time, factor 1, no reset; `worst_step_ms` of the first `/diagnostics` timing after step 1, which
holds step 1 only on d47fe7be; from a2224c86 the rate limit of `/diagnostics` can hold that
message up to 0.1 s, so it can hold more steps; run file at 50 ms; `node_first_step.sh`,
`node_first_step.log`, `first-step_*.json`). With no warm step: the node file of 93c74f63 put back for the 3 runs only.

| Node | Runs | First real step, ms | Largest step to step 200, ms | Late steps to step about 222 | Warm step in the log, ms |
| --- | --- | --- | --- | --- | --- |
| no warm step (93c74f63) | 3 | 166.4, 167.8, 180.6 | the same | 3, 4, 3 | - |
| warm step (d47fe7be) | 6 | 4.06, 8.31, 4.14, 4.16, 4.29, 4.29 | 4.77, 8.31, 4.14, 4.16, 4.29, 4.44 | 5, 4, 0, 0, 1, 0 | 223.5, 196.4, 262.1, 164.4, 253.7, 356.7 |

So the time of the first real step (the step only, with no publication) is below the 5 ms
period in 5 of 6 node runs; the late flag of step 1 was not read. Run 2 had a first step of
8.31 ms (its
cause was not measured; the other two processes start at the same time). In the node the warm
step takes 164 to 357 ms of the start (the other two processes load their run files at the same
time), against 152 to 163 ms in the core alone. A reset still costs about 78 ms (a new state of
the trim), and its first step about 4 ms.

## 5. Lockstep: two runs are bit equal (gate c, design 7)

Commit 7420b547.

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

Commit 7420b547. The fix wave flew it again on 28c42ab2 in each environment: bit equal to the
flight of 7420b547 of the same environment (truth and samples).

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

Commit 7420b547.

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
