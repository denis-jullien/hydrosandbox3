# The checks of the live desk of the studio (slice 1)

Design: `docs/superpowers/specs/2026-12-16-studio-live-design.md`. Plan:
`docs/superpowers/plans/2026-12-17-studio-live-slice1.md`. Branch `studio-live`, base `main`
eb18b849. This record holds the results of the checks and measurements of the plan. Each section
names its commit and its commands. The probe scripts and their full output are in
`~/claude-scratch/2026-12-17/studio-live/task1/` (not in the repository). Machine: one Linux
computer, pixi 0.81.0. The environment `ros` has Python 3.14.11 and Warp 1.20.1.

## 1. The checks before the build

The design could not make these checks (design 6.2, "What I could not check"; 6.4, "Not tried";
15, item 1). Each check ran on 29587647 (eb18b849 plus the change of `pixi.toml` and
`pixi.lock` below). The worktree had no installed environment before the checks.

### 1.1 The solve of the feature split

The change (design 6.2, "The environment change"): a new feature `studio-server` holds
starlette, uvicorn, websockets and the editable `hydrosandbox-studio`; the feature `studio` keeps
nodejs 24, httpx2 and the tasks. `[environments]`: `studio = ["studio", "studio-server"]`,
`ros = ["ros", "studio-server"]`.

Command: `pixi lock` (it writes `pixi.lock` and installs nothing). Then
`pixi install --frozen -e ros` and `pixi install --frozen -e studio`.

Result: the solve passes (0.3 s). pixi adds 8 PyPI packages to `ros` and changes no other
environment. pixi kept the versions of the lock and added to them: a solve from no lock was not
tried. A person who pulls the commit gets this lock, so that solve is not necessary.

### 1.2 The lock before and after

Command: a script that reads the two lock files and compares, for each environment, the name,
the version and the build of each package (`lockdiff.py` in the scratch folder).

| Environment | Packages before | Packages after | Added | Removed | Version or build changed |
| --- | --- | --- | --- | --- | --- |
| `default` | 50 | 50 | 0 | 0 | 0 |
| `ros` | 312 | 320 | 8 | 0 | 0 |
| `studio` | 67 | 67 | 0 | 0 | 0 |
| `crosscheck` | 92 | 92 | 0 | 0 | 0 |
| `tables` | 75 | 75 | 0 | 0 | 0 |
| `cfd` | 267 | 267 | 0 | 0 | 0 |

The 8 packages that `ros` gets, all from PyPI: anyio 4.16.0, click 8.5.1, h11 0.16.0,
hydrosandbox-studio (editable, `./studio/server`), idna 3.22, starlette 1.10.0, uvicorn 0.55.0,
websockets 17.4 (the wheel `cp314-cp314-manylinux1_x86_64.manylinux_2_28_x86_64.manylinux_2_5_x86_64`,
the same file as in `studio`). Each has the version of the environment `studio`, except idna:
`ros` gets 3.22 and `studio` keeps 3.20 (pixi solves each environment apart; idna is new
in `ros`). No version moved: the hard stop of the plan does not
apply.

Size of `.pixi/envs/ros` (`du -s` of the one folder alone, MiB on the disk / MiB apparent):

| Where | Disk | Apparent | Apparent, `__pycache__` excluded |
| --- | --- | --- | --- |
| Before: the main checkout (lock of eb18b849; 490 `__pycache__` folders) | 2915 | 2779 | 2709 |
| After: the worktree (lock of 29587647; 346 `__pycache__` folders) | 2907 | 2771 | 2711 |

With the `__pycache__` folders excluded, the environment is 2 MiB larger after the change. The 8
new packages take 2.7 MiB (apparent) in `site-packages`. The plan gives "1.9 GB" for the main
checkout: that is the value of `du` when the call reads another environment first. pixi makes
the files of an environment as hard links to its cache, and `du` counts a file with hard links
one time per call. So measure each environment in a call of its own. Each environment of the
worktree, alone, on the disk: `ros` 2918 MiB, `studio` 1858 MiB, `default` 1764 MiB (most files
are the same hard links).

### 1.3 The imports and `hs.load` in the environment `ros`

Commands: `pixi run -e ros build-ros` (the colcon overlay; 3 packages in 12.9 s), then
`env -u HS_STORE pixi run -e ros python -B check3_ros_imports.py`.

| Check | Result |
| --- | --- |
| `import websockets` | 17.4, from `.pixi/envs/ros` |
| `import hydrosandbox_studio.protocol`, `hydrosandbox_studio.registry` | pass, from `studio/server` (editable) |
| `from rosidl_runtime_py.utilities import get_message`; `get_message("hs_interfaces/msg/PlantTruth")` | pass: `hs_interfaces.msg._plant_truth.PlantTruth` |
| `from rosidl_runtime_py import message_to_ordereddict` on `PlantTruth()` | pass: 10 keys (`stamp`, `epoch`, `step`, `command_active`, `position_ned_m`, `quaternion_wxyz`, `velocity_body_ms`, `rate_body_rads`, `command_names`, `command_values`) |
| `hs.load("vessels/minipoc/minipoc.py")`, no `HS_STORE` | pass |
| `hs.load("vessels/sifly/sifly.py")`, no `HS_STORE` | pass |
| `"warp" in sys.modules` after the two loads | False |
| modules of `hydrosandbox.solver.device` in `sys.modules` | none |

### 1.4 The nested start of the tap

Command: `pixi run -e studio python -B check4_nested.py`. From the process of `studio`, the
script starts with `subprocess.run(..., start_new_session=True)` the command line of design 6.4:

```
<PIXI_EXE> run --manifest-path <PIXI_PROJECT_MANIFEST> --frozen --no-install -e ros <child>
```

`ros2 run hs_studio tap` does not exist yet, so the children are `python -c` (it prints
`sys.prefix` and the variables), `ros2 --help`, and `python -c` with
`get_message("hs_interfaces/msg/PlantTruth")` (the colcon overlay is sourced). Each runs two
times: with the cleaned environment of 6.4 and with the environment of the `studio` process as
it is.

In the process of `studio`, pixi 0.81.0 sets `PIXI_EXE` and `PIXI_PROJECT_MANIFEST` (the two
first checks of 6.4 find them). The cleaning of 6.4 removes `CONDA_PREFIX`,
`PIXI_ENVIRONMENT_NAME`, `PIXI_IN_SHELL`, `PIXI_PROMPT` (the process of `studio` has no
`PYTHONPATH`, `PYTHONHOME` or `VIRTUAL_ENV`) and the `PATH` entry `.pixi/envs/studio/bin`. It
keeps `CONDA_DEFAULT_ENV`, `CONDA_SHLVL`, `PIXI_ENVIRONMENT_PLATFORMS`, `PIXI_EXE` and
`PIXI_PROJECT_*`.

| Child | Cleaned | Not cleaned |
| --- | --- | --- |
| `python -c`: `sys.prefix` | `<worktree>/.pixi/envs/ros`, exit 0, 0.35 s | `<worktree>/.pixi/envs/ros`, exit 0, 0.35 s |
| `ros2 --help` | exit 0, 0.63 s | exit 0, 0.58 s |
| `get_message(".../PlantTruth")` | pass, exit 0, 0.48 s | pass, exit 0, 0.49 s |
| first `PATH` entries of the child | `.pixi/envs/ros/bin`, then the `PATH` of the person | `.pixi/envs/ros/bin`, then `.pixi/envs/studio/bin` |
| `CONDA_PREFIX`, `PIXI_ENVIRONMENT_NAME` of the child | `.pixi/envs/ros`, `ros` | `.pixi/envs/ros`, `ros` |
| `AMENT_PREFIX_PATH`, `COLCON_PREFIX_PATH`, `PYTHONPATH` | set to `.cache/ros/install` (the overlay) | the same |

Result: in the two cases the child runs in `.pixi/envs/ros` and finds `ros2` and the overlay.
pixi puts the variables of the parent environment aside as `CONDA_ENV_SHLVL_2_*` and sets
`CONDA_SHLVL=2`. With no cleaning, `.pixi/envs/studio/bin` stays in the `PATH` of the child as
the second entry: a command that `.pixi/envs/ros/bin` does not have is then found in `studio`
(for example `node`: `.pixi/envs/studio/bin/node` exists, `.pixi/envs/ros/bin/node` does not). The cleaning of 6.4 removes that entry. So the cleaning is not necessary for `python`
and `ros2`, but it keeps the `PATH` of the child free of `studio`.

`--frozen --no-install` (pixi 0.81.0; `--as-is` is the same as the two flags):

- With `ros` installed and the lock up to date: pixi starts the child at once (0.35 s to the
  end of a `python -c`). It does not solve and does not install.
- With no `.pixi/envs/ros` (the folder moved aside for the probe, then put back): pixi does not
  install. It prints `python: command not found` and the list of the tasks, and ends with exit
  code 127. pixi gives no message that names the missing environment, so the check "the
  environment `ros` is installed" of 6.4 is necessary for a clear line.

### 1.5 The ids of the craft of each run file

Command: `env -u HS_STORE pixi run -e ros python -B check5_ids.py` (and the same in `-e studio`).
A run file builds a simulator when it is imported and needs `HS_STORE` for it, so the script
builds the craft as the lines of the run file do: MiniPOC
`hs.load("vessels/minipoc/minipoc.py", params={}).craft.with_parts(hs.Vn300("imu", (1.7901,
0.0, -0.3)))` (`vessels/minipoc/plant.py`, lines 82 and 94); SiFly
`hs.load("vessels/sifly/sifly.py", params={}).craft` (`vessels/sifly/plant.py`, line 84). It
compares the ids with those of `hs.load(file).craft` (no `params`: the call of the studio
worker).

| Craft | `shape` | `mechanism` | `mass`, `propulsion`, `actuation`, `references` | `sensors` | `whole` |
| --- | --- | --- | --- | --- | --- |
| MiniPOC | equal (750cc3a264c9e937) | equal (9659f03745dcbea2) | equal | differ (fbf46d44d7559c1e / f66e5d82ef9b66ec) | differ (69eacb4b60d68ed0 / 8399cad407345e55) |
| SiFly | equal (8368614a54c0bdf0) | equal (68b6e344bea0030a) | equal | equal | equal |

The MiniPOC run file adds the VN-300 part, so `sensors` and `whole` differ, as design 7.1
says. The environments `ros` and `studio` give the same ids.

`params={}` (run files) against no `params` (studio): no craft file has a params file today
(`hs.load(file).set_name` is None for the two), so the two calls give the same values and the
same ids. If a params file with a set in use comes beside a craft file, the run file still takes
the values written in the craft file and the studio takes the values of the set: the `shape` id
can then differ, and the tap shows `match: "other"` for a plant of the same craft file.

### 1.6 The tests after the change

| Command | Result |
| --- | --- |
| `pixi run test-studio -k "registry or protocol"` | 11 passed |
| `pixi run lint` | all checks passed |
| `pixi run pytest -q tests/test_import_boundary.py -m "not gpu"` | 17 passed |

`tests/test_import_boundary.py` does not change: no rule names a pixi feature. `studio/server`
still may import no name of `FORBIDDEN` (no `rclpy`), and `ros/` may import `rclpy`.

## 2. The cost of the tap on the plant (open point 8)

Design 15, open point 8: the tap reads the plant with best-effort readers; does the tap make the
plant slower under `rmw_zenoh`? No pass mark exists: this section gives the numbers only. Two
sets of six runs. Set 2 (24f63268) is the set to read; set 1 (5eed9c64) had two faults of
method, given below. Script `ros/scripts/tap_gate.py` (its docstring has the full method). The
result files and the logs are in `~/claude-scratch/2026-12-17/studio-live/measure/runs2/` (set
2) and `measure/runs/` (set 1), not in the repository; the runners are `measure/run_six_2.sh`
and `measure/run_six.sh`.

Command of one run:

```sh
HS_STORE=~/claude-scratch/2026-12-15/ros-node/store \
  systemd-run --user --scope -q -p MemoryMax=16G -p MemorySwapMax=0 \
  pixi run -e ros python ros/scripts/tap_gate.py --folder <folder> --label <label> [--tap]
```

What one run does:

- The gate `realtime` of `ros/scripts/loop_gate.py` with no change: its own zenoh router,
  `loop.launch.py` with `vessels/minipoc/plant.py` (calm water, controller period 20 ms of the
  run file), `mode:=realtime`, factor 1, the trim controller; after the first step,
  `/fcs/plant/reset`; then 60 s of sim time of epoch 1.
- "With the tap" adds, before the loop starts: a studio server of `vessels/minipoc/minipoc.py`
  (a process of the environment `ros`, `python -m hydrosandbox_studio --no-open --no-kept`),
  one page client that reads each message (a thread of the gate process), and the tap
  (`ros2 run hs_studio tap -p craft:=... -p port:=...`). Set 2 then waits for the link of the
  tap, for the first `picture` of the worker with the state `complete`, and 5 s more (no
  source), so the first picture of the craft is not in the measured epoch. The craft file of
  the tap is the craft of the run file, so the match is `same` and the tap poses the frames of
  the craft.
- "Without the tap": no server, no page, no tap.
- The order: without 1, with 1, without 2, with 2, without 3, with 3, one at a time.

What is measured: the status "timing" of the plant on `/diagnostics`
(`hs_plant/convert.py`, `diagnostics_of`; the plant sends it at a change of its notes or
health, and at least one time per second). Its values `steps`, `late_steps`, `step_total_s` and
`publish_total_s` are counts and sums from the start of the plant process; the gate takes the
difference between the first message after the reset and the last message of the epoch (the
window `whole` of `loop_gate._realtime_result`), so the means are over the steps of the epoch
only. "Step" is the wall time of `Plant.step` in the node; "publication" is the wall time of the
publication of all the messages of one step; a step is late when it ends after the end of its
timer period. The largest step and publication are the largest `worst_step_ms` and
`worst_publish_ms` of the messages of the epoch.

The machine: AMD Ryzen 9 5900X (12 cores, 24 threads), NVIDIA GeForce RTX 5060 Ti, Linux
7.0.0-44. The desktop and other sessions ran on it. `uptime` before each run gives the load
averages (1, 5, 15 min). GPU memory free before each run: 10843 MiB (set 2), 10827 MiB (set 1).
In each run the three loop processes held 776 MiB each; the tap and the worker of the studio
held no GPU memory (no process of theirs in `nvidia-smi`).

### 2.1 Set 2 (24f63268)

| Run | Load before (1, 5, 15 min) | Steps | Late steps | Mean step, ms | Mean publication, ms | Largest step, ms | Largest publication, ms | Sim s / wall s |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| without 1 | 0.83, 2.06, 2.49 | 12,099 | 2 | 3.080 | 0.193 | 4.74 | 0.512 | 60.50 / 60.50 |
| with 1 | 2.87, 2.75, 2.72 | 12,096 | 2 | 3.105 | 0.210 | 4.69 | 2.274 | 60.48 / 60.49 |
| without 2 | 3.61, 3.18, 2.89 | 12,098 | 1 | 3.082 | 0.199 | 4.64 | 0.542 | 60.49 / 60.50 |
| with 2 | 2.17, 2.84, 2.79 | 12,101 | 2 | 3.099 | 0.204 | 4.85 | 0.730 | 60.51 / 60.51 |
| without 3 | 1.45, 2.44, 2.65 | 12,097 | 5 | 3.088 | 0.203 | 4.84 | 0.529 | 60.49 / 60.49 |
| with 3 | 2.92, 2.96, 2.83 | 12,093 | 3 | 3.099 | 0.207 | 4.78 | 0.509 | 60.47 / 60.47 |

What the tap did (the page messages from the reset to the end of the epoch):

| Run | `live_pose` (per wall s) | `live_samples` | `live_run` | `live_diagnostics` | Match | Tap: messages sent, dropped by the link | Tap exit code |
| --- | --- | --- | --- | --- | --- | --- | --- |
| with 1 | 2722 (45.0) | 543 | 544 | 134 | same | 3961, 1 | 0 |
| with 2 | 2717 (44.9) | 547 | 548 | 134 | same | 3961, 1 | 0 |
| with 3 | 2714 (44.9) | 543 | 543 | 134 | same | 3951, 1 | 0 |

No message of the worker came in the epochs of set 2. The one dropped message of each run is
the first `live_link` ("no plant"): the tap sends it at its start, before the link to the server
is up. The tap sends it again at the `session` message of the link.

What set 2 says:

- Late steps, without against with: 2 against 2, 1 against 2, 5 against 3. In total 8 without
  and 7 with. One pair has more with the tap, one has the same count, one has fewer. The runs
  without the tap have 1 to 5 late steps.
- The mean publication is higher with the tap in each pair: +0.017, +0.005, +0.004 ms per step.
  The ranges do not overlap: 0.193 to 0.203 ms without, 0.204 to 0.210 ms with. The plant has
  one more subscriber on `/fcs/plant/truth`, `/fcs/actuators/state`, `/diagnostics` and
  `/fcs/plant/run` with the tap.
- The mean step is higher with the tap in each pair: +0.025, +0.017, +0.011 ms (+0.81 %,
  +0.55 %, +0.36 %). The ranges do not overlap: 3.080 to 3.088 ms without, 3.099 to 3.105 ms
  with. The tap and
  the studio server use the CPU of the same machine; which part of this is the tap is not
  measured.
- The sim time and the wall time of the epoch differ by 0.01 s or less in each run (60.47 to
  60.51 s of sim time).
- The page got 44.9 to 45.0 poses per wall second (design 6.3: at most 50; why it is 45 and not
  50 is not measured) and 543 to 547 sample batches in about 60.5 s (about 9 per second).

### 2.2 Set 1 (5eed9c64), with two faults of method

The same runs before the wait for the picture of the worker. Its two faults: (1) in each "with"
run the first picture of the MiniPOC craft (the worker of the studio: `picture`, `source`,
`job`, `reference` on the page) was made inside the measured epoch, so its CPU load is in the
"with" numbers; (2) the load before "without 1" was 16.8 (from the test runs before it) and
before "with 1" 6.0, so pair 1 does not have a similar load.

| Run | Load before (1, 5, 15 min) | Steps | Late steps | Mean step, ms | Mean publication, ms | Largest step, ms | Largest publication, ms | Sim s / wall s |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| without 1 | 16.84, 6.44, 2.93 | 12,101 | 2 | 3.078 | 0.191 | 5.07 | 0.494 | 60.51 / 60.51 |
| with 1 | 6.01, 5.33, 2.80 | 12,101 | 37 | 3.108 | 0.208 | 7.21 | 0.546 | 60.51 / 60.51 |
| without 2 | 5.28, 5.60, 3.10 | 12,101 | 8 | 3.085 | 0.196 | 5.14 | 0.485 | 60.51 / 60.51 |
| with 2 | 3.80, 5.35, 3.20 | 12,095 | 3 | 3.104 | 0.209 | 5.73 | 0.862 | 60.48 / 60.48 |
| without 3 | 2.34, 4.58, 3.09 | 12,101 | 2 | 3.087 | 0.191 | 4.82 | 0.436 | 60.51 / 60.51 |
| with 3 | 1.58, 3.93, 2.96 | 12,097 | 1 | 3.097 | 0.206 | 5.10 | 0.599 | 60.49 / 60.49 |

The page got 2720 to 2724 `live_pose` (45.0 per wall s) in each "with" epoch; the tap sent
3960 to 3965 messages, 1 dropped; exit code 0. The 37 late steps of "with 1" are in one run;
that run has the largest step of the twelve (7.21 ms at 14.1 s of sim time). The runs of set 2
have 1 to 5 late steps each.

The first picture of the worker was inside each of the three "with" epochs of set 1, but only
one of them has 37 late steps. So the picture is not shown as their cause. A picture of the
worker while a plant runs in real time is normal use (the person edits the craft file while
the loop runs): its effect on the late steps of the plant is an open point for the owner, not
measured here.

### 2.3 What is not measured

- A reliable reader of `/fcs/plant/truth` and `/fcs/actuators/state` in the tap (open point 8
  compares the two). The "with" runs had the readers of `PlantSource`: best effort for these two
  topics, reliable for `/diagnostics` and `/fcs/plant/run`.
- The part of the step time that is the tap, apart from the studio server and its worker.
- The pose of the page in a browser (frames per second, the time from a step to the screen):
  the page client here reads the websocket only. That is the gate of slice 1 (design 13).
- The loop in lockstep, the SiFly, and a sea.
- The craft in flight: the MiniPOC with the trim controller leaves the band of the trim at
  7.08 s of each run (as in `docs/validation/plant_node.md`, section 4); the 60 s hold a craft
  in flight for 7 s and then a craft that is not in flight.
- The server in the environment `studio`, as `hs studio --live` runs it (here it ran in `ros`).

## 3. One real start of `hs studio --live` (Task 9)

Design 6.4. One run by hand on a553ae78, with the MiniPOC loop. GPU memory free before the
run: 10835 MiB. The probe script and its output (`events.json`, `hs_studio.stderr`, `loop.log`,
`router.log`) are in `~/claude-scratch/2026-12-17/studio-live/task9/real/`, not in the
repository. Command:

```sh
systemd-run --user --scope -q -p MemoryMax=16G -p MemorySwapMax=0 \
  pixi run -e studio python ~/claude-scratch/2026-12-17/studio-live/task9/real/real_start.py
```

What the script does, in this order (the times count from the start of `hs studio`):

1. It starts `pixi run -e studio hs studio --live vessels/minipoc/minipoc.py --no-open` in a
   new session (the script itself is a process of the environment `studio`, so this `pixi run`
   is nested). The run folder is the default one (`$XDG_RUNTIME_DIR/hydrosandbox`).
2. It reads the log of the tap each 20 ms for the line "the tap is linked" (the tap writes it
   when it sends its `open`).
3. It opens one page client (`websockets.sync.client`, role `page`) that keeps each
   `live_link` and `live_run` and counts `live_pose` and `live_samples`.
4. 12 s later: the zenoh router on its default port
   (`pixi run -e ros ros2 run rmw_zenoh_cpp rmw_zenohd`), then 2 s later the loop
   (`pixi run -e ros ros2 launch hs_plant loop.launch.py run:=vessels/minipoc/plant.py`, the
   trim controller, realtime, with the MiniPOC `HS_STORE`). The two get the environment of the
   script less the variables of `studio` (`tap_start.child_env`).
5. 5 s after the first `running`: SIGINT to the loop and to the router; 3 s later, SIGINT to the
   process group of `hs studio` (as Ctrl-C in its terminal: the group of `pixi`, `hs studio`
   and the server; the tap is in a session of its own and does not get it).
6. `pgrep -af "rmw_zenohd|hs_plant|hs_studio|tap_node|hydrosandbox_studio"` before the start,
   before the Ctrl-C, at once after the end of `hs studio`, and 6 s later.

| Time, s | What |
| --- | --- |
| 0.49 | stdout: `hs studio: http://127.0.0.1:46533` |
| 0.55 | stderr: `hs studio: the tap starts (log: /run/user/1000/hydrosandbox/tap-215981.log)` (215981: the process id of the server) |
| 1.93 | the log of the tap has "the tap is linked to the studio server of minipoc.py on the port 46533" |
| 1.95 | the page gets `session` and `craft` |
| 1.99 | the first `live_link` of the page: `no plant`, no note (the tap was linked before the page opened, so the page did not see the note "The tap starts (log: ...)"; `test_hs_studio.py` shows that note) |
| 13.9 | the router starts; 15.9: the loop starts |
| 50.6 | the first `live_run`: match `same`, epoch 0, mode `realtime` |
| 50.9 | `live_link` `running` |
| 50.9 to 56.0 | 241 `live_pose`, 49 `live_samples`, 51 `live_run` (each with match `same`) |
| 56.3 | the loop and the router end (exit code 0 each) |
| 56.9 | `live_link` `no plant` |
| 59.5 | Ctrl-C (SIGINT to the group of `hs studio`) |
| 59.9 | `hs studio` ends, exit code 0, 0.46 s after the Ctrl-C |

The processes:

- Before the start: none (one `hydrosandbox_studio.lsp` process of the main checkout runs; it is
  not of this run and is left out).
- Before the Ctrl-C: the server (`python -m hydrosandbox_studio vessels/minipoc/minipoc.py
  --port 0 --no-open --kept-default ... --live`), and the tap group: `pixi run --manifest-path
  <worktree>/pixi.toml --frozen --no-install -e ros ros2 run hs_studio tap --ros-args -p
  craft:=<worktree>/vessels/minipoc/minipoc.py -p port:=46533 -p follow:=true`, the `ros2 run`
  Python, and the Python of the tap (`.cache/ros/install/hs_studio/lib/hs_studio/tap`).
- At once after the end of `hs studio`, and 6 s later: none.

The last lines of the log of the tap: "the tap link to the studio server of minipoc.py
ended", then `[ros2run]: Received signal:  Terminated` (two times; why two times is not
checked: `ros2 run` is in the group that gets the SIGTERM, and `pixi` may also send it on),
then "the tap ends: 363 messages sent, 1 of them dropped by the link; 0 faults in callbacks, 0
in ticks". So the
SIGTERM of the stop of the server ended the tap: `follow` would end it only 5 s after the end
of the link, and `hs studio` ended 0.46 s after the Ctrl-C with no process left. The log file
has the mode 0600 (1811 bytes); it stays in the run folder after the end.

Not shown by this run: the 34.7 s from the start of the loop to the first `live_run` is the
start of the plant (not measured here). The page got a `live_run` about each 0.1 s while the
plant ran (51 in 5.4 s).

### 3.1 Run 2: a page from the start, with no plant

The first run opened the page after the link of the tap, so the page did not see the state
before the link. Run 2 (the same commit, GPU 10835 MiB free) starts `hs studio --live` as in
run 1, opens the page at once after the address line, reads for 15 s with no router and no
loop, then sends the Ctrl-C. Script `real_start_2.py` and `events_2.json` in the same scratch
folder.

| Time, s | What the page and the processes show |
| --- | --- |
| 0.48 | stdout: the address (port 43347) |
| 0.51 | the page sends its `open` |
| 0.74 | `session` |
| 0.78 | `live_link` `no tap`, note "The tap starts (log: /run/user/1000/hydrosandbox/tap-222531.log)"; `live_tree` |
| 1.00 | `craft` |
| 1.92 | `live_link` `no tap` with no note (the tap linked: `Live.open_tap` clears the note), then `live_link` `no plant` (`since_s` 1.44), `live_tree` |
| 15.97 | Ctrl-C (SIGINT to the group of `hs studio`); 4 processes match the `pgrep` pattern (the server, `pixi`, `ros2 run`, the tap) |
| 16.43 | `hs studio` ends, exit code 0, 0.46 s after the Ctrl-C |
| 16.47 and 22.51 | `pgrep`: no process |

The log of the tap ends with `[ros2run]: Received signal:  Terminated` (two times) and "the tap
ends: 2 messages sent, 1 of them dropped by the link". With no router, the tap stays in the
state `no plant`.


## 4. The record of a real tap stream (Task 10)

Design 13 (the record of a tap stream), ruling L6 (the MiniPOC loop, `controller:=trim`). One run
on d1f1bf0d. GPU memory free before the run: 10835 MiB. The driver is
`ros/scripts/record_live_run.py` (its docstring gives what it needs, starts and stops). The run
was made with its first copy in `~/claude-scratch/2026-12-17/studio-live/task10/record_live.py`;
the checked-in driver has the same steps, waits and commands, with types, names and constants
added, and it was not run after the move (only `--help`, lint and the type check). The output of
the run (`events.json`: each message of the page with its wall time; `facts.json`; `loop.log`,
`tap.log`, `server.log`) is in `~/claude-scratch/2026-12-17/studio-live/record/run1/`, not in
the repository. The tap record is `record/run1/tap/` (`session.json` and 1114 frame files).
Command:

```sh
HS_STORE=~/claude-scratch/2026-12-15/ros-node/store \
systemd-run --user --scope -q -p MemoryMax=16G -p MemorySwapMax=0 \
  pixi run -e ros python ros/scripts/record_live_run.py \
  --folder ~/claude-scratch/2026-12-17/studio-live/record/run1
pixi run -e studio python scripts/record_live_stream.py cut \
  ~/claude-scratch/2026-12-17/studio-live/record/run1/tap
pixi run -e studio python scripts/record_live_stream.py page
```

What the driver does, in this order (the way of `ros/scripts/tap_gate.py`; each wait is on a
message of the page, not on a fixed time, except the four waits of 1 s and 2 s below):

1. A zenoh router on a free port (`loop_gate.router`).
2. A studio server of `vessels/minipoc/minipoc.py` (`python -m hydrosandbox_studio --no-open
   --no-kept`, free port; not `hs studio --live`, because that start gives the tap no `record`
   parameter) and one page client (`websockets.sync.client`, role `page`; a thread reads each
   message).
3. The tap by hand, in a new process group: `ros2 run hs_studio tap --ros-args -p
   craft:=<craft file> -p port:=<port> -p record:=<folder>/tap`. A wait for `no plant` on the
   page and for the complete picture of the worker, then 2 s. So the tap is linked before the
   plant starts.
4. `ros2 launch hs_plant loop.launch.py run:=vessels/minipoc/plant.py mode:=realtime
   realtime_factor:=1.0 controller:=trim`. A wait for `running`, then for 3 s of sim time (the
   `time_s` of the poses of the page).
5. The page sends `{"type": "live_command", "id": 1, "action": "pause", "steps": null}`; a wait
   for the reply and `paused`; 1 s. Then id 2 `step` with `steps` 4; the reply; 1 s. Then id 3
   `resume`; the reply and `running`; 2 s of sim time. Then id 4 `reset`; the reply, epoch 1 and
   `running`; 2 s of sim time of epoch 1.
6. SIGSTOP to the plant process (`pgrep -g <launch group> -f "lib/hs_plant/plant "`). A wait for
   `stale`, then 2.2 s.
7. SIGTERM to the process group of the tap (a normal end: the tap writes `session.json`), then
   SIGCONT to the plant, SIGINT to the launch, the end of the page, SIGTERM to the server, the
   end of the router.

Why SIGSTOP and not the end of the plant process: the state `no plant` has precedence over
`stale` (design 8.2), and section 3 saw `no plant` 0.6 s after the loop and the router ended
together. An end of the plant process alone (with the router still there) was not tried. A
stopped process keeps its publisher on the graph and sends no message, so the tap gives
`stale`. The M7 stand-in and the trim
controller go on; their statuses on `/diagnostics` do not keep the plant from `stale` (only a
status `hs_plant: ...` is a message of the plant).

The timeline (wall time from the start of the driver; the newest pose of the page at that time):

| Wall time, s | What the page got | Pose: epoch, step, sim time |
| --- | --- | --- |
| 0.50 | `live_link` `no tap` (the page opens before the tap) | - |
| 0.72 | `live_link` `no plant` (the tap is linked) | - |
| 9.1 | the loop starts (7.11 s: no plant and the complete picture, then 2 s) | - |
| 14.71 | `waiting`, note "waits for the first truth" | - |
| 14.93 | `waiting`, note "waits for the first command" | - |
| 14.94 | `running` | 0, 0, 0.000 s |
| 17.97 | the page sends `pause` (id 1) | 0, 604, 3.020 s |
| 18.02 | `paused`; reply "paused" | 0, 608, 3.040 s; the pose of the pause is step 609, 3.045 s |
| 19.03 | the page sends `step` 4 (id 2) | 0, 609, 3.045 s |
| 19.05 | reply "4 of 4 steps" | 0, 610, 3.050 s (the next pose: 613, 3.065 s) |
| 20.05 | the page sends `resume` (id 3) | 0, 613, 3.065 s |
| 20.06 | `waiting`, note "resumed, no step yet"; reply "running"; then `running` | 0, 613, 3.065 s |
| 22.08 | the page sends `reset` (id 4) | 0, 1017, 5.085 s |
| 22.17 | `waiting`, note "waits for the first command"; reply "epoch 1: the plant waits at step 0 for a command"; then `running` | 1, 0, 0.000 s |
| 24.23 | SIGSTOP to the plant | 1, 412, 2.060 s |
| 27.24, 28.24, 29.24 | `stale`, notes "no message for 3 s", "4 s", "5 s" | 1, 412, 2.060 s |
| 29.47 | `live_link` `no tap` (the tap ended by SIGTERM, exit code 0) | - |

The page got each message that the tap sent: 326 poses, 68 batches, 71 `live_run`. The log of
the tap ends with "the tap ends: 509 messages sent, 1 of them dropped by the link; 0 faults in
callbacks, 0 in ticks" (the record holds the 508 that the link sent). After the run: no process
of the run (`pgrep -af "rmw_zenohd|hs_plant|hs_studio|hydrosandbox_studio"` shows only the
`hydrosandbox_studio.lsp` of the main checkout, which is not of this run).

No state `faulted` came. The plant faults only when a step is not made (a fault health line,
`hydrosandbox.plant.core`); the flight of the trim controller leaves its band at 7.08 s of sim
time (section 2.3), and this run stopped each epoch before that (5.085 s and 2.060 s). A flight
that leaves its band is not a fault. So the record has no `faulted`; the hand-written stream
`studio/server/tests/data/live/small_stream.json` has it at its end (a status
`hs_plant: not_a_number` of level error with the text of `FAULT_LINE` of
`hydrosandbox.solver.reference.step`, "fault, not a number in gamma", then `live_link`
`faulted` with that line as its note).

### 4.1 The cut

`pixi run -e studio python scripts/record_live_stream.py cut <folder>/tap` writes the server form
`studio/server/tests/data/live/minipoc.json`. The rule (`kept`): each message that is not a
`live_pose` stays; each pose outside the state running stays (waiting, paused, the poses of the
step, stale); in each stretch of the state running (from a `live_link` `running` to the next
`live_link`) the first pose, the last pose and each 4th pose from the first stay
(`POSE_EVERY` 4, no source: about 10 poses for each second of sim time). The content of a kept
message does not change. One effect of the rule at the reset: the pose of step 0 of epoch 1 came
before the `live_link` `waiting` of epoch 1, so it is the last pose of the running stretch of
epoch 0 and the pose before it is not kept. In the record, the last pose of epoch 0 is step 1012
at 5.060 s, not the pose of the reset command (step 1017, 5.085 s, in the table above).

| Type | Before: messages | Before: bytes | After: messages | After: bytes |
| --- | --- | --- | --- | --- |
| `live_diagnostics` | 27 | 20420 | 27 | 20420 |
| `live_link` | 12 | 1093 | 12 | 1093 |
| `live_pose` | 326 | 565648 | 88 | 152399 |
| `live_reply` | 4 | 429 | 4 | 429 |
| `live_run` | 71 | 153063 | 71 | 153063 |
| `live_samples` | 68 | 120876 | 68 | 120876 |
| all | 508 | 861529 | 270 | 448280 |

The bytes are the JSON text of the message (indent 1) and its frames. The two forms with no cut
would be 922152 bytes (server form) and 1160561 bytes (page record), 2.08 MB together, also below
3 MB; the cut makes them 496051 and 703707 bytes, 1199758 bytes together (`du -cb` of the
checked-in files).

### 4.2 The two forms

- The server form `studio/server/tests/data/live/minipoc.json`: the form of `small_stream.json`
  (each item `{"message", "frames"}`, the numbers of each frame in its dtype), one item on each
  line. The test `test_live_session.py::test_the_recorded_stream_of_a_real_tap_passes_each_check`
  plays it.
- The page record `studio/web/src/lib/testing/live_minipoc/` (`session.json`, 400 frame files,
  `README.md`): `pixi run -e studio python scripts/record_live_stream.py page`. The script
  plays the server form through `hydrosandbox_studio.live.Live` with one page queue, the page
  open before the tap links, and a clock of 0 (so `t_s` and `since_s` are 0, as `t_s` of the
  records `small` and `minipoc`). Each message of the tap goes in when the queue of the page is
  empty, so the page gets each message. Before each `live_reply` the page sends the command of
  that reply (the server ids 1 to 4 are those of the run). After the stream the tap link ends
  (`Live.close_tap`, as the SIGTERM of step 7). The record holds the live messages only: play
  it after the record `minipoc`, which ends with the `live_link` `no tap` and the `live_tree`
  of a page that opened with no tap.
- The page form against the real page of the run, compared one time by hand (the probe
  `~/claude-scratch/2026-12-17/studio-live/task10/compare_real_page.py`, not in the
  repository): the same script played the uncut tap record, and the live messages
  that the real page got after its first `no tap` and tree (`events.json`) were compared by
  type, state, note, epoch, id, action, message, paused, step and `time_s`. 535 of the real page
  and 536 of the replay: the same order and the same fields, except one `live_tree` (the tree of
  `waiting` of epoch 1) that the real page did not get. The tap sent `live_link` `waiting`, the
  reply and `live_link` `running` close together, and the queue of the real page replaced the
  tree that waited with the newer one (latest wins, 12.5). The replay empties the queue after
  each message, so it gets each tree.
- What the page record cannot test: `t_s` and `since_s` are 0 (the design uses `since_s` as a
  field of the protocol only; the text of `stale` comes from the note of the tap), so a test of
  an elapsed time needs a fixture of its own; and the page record shows no "latest wins" and no
  `dropped` above 0, so a test of a page that loses a message to a newer one needs a fixture of
  its own.
- The `run_file` of each `live_run` in the two forms is the absolute path of the run file on the
  machine of the recording (`/home/.../worktree/vessels/minipoc/plant.py`, 142 times in the
  page record). It is a text of the record: no test may depend on its value or on that path.
- The steps (a step starts at a new state of the link, at the first message of a new epoch, and
  at the first pose of the command step while paused; `STEP_NAMES` of the script,
  `LIVE_MINIPOC_STEPS` of `record.ts`): no plant, waiting, running, paused, step 4, resumed,
  running again, reset, waiting in epoch 1, running in epoch 1, stale, no tap.
- `test_records.py::test_the_record_live_minipoc_is_the_tap_stream_of_the_server_tests_through_the_server_now`
  makes the page record again from the server form and compares it byte for byte; `page
  --check` does the same from the command line.

## 5. The gate of slice 1: the page in a real browser (Task 14)

Design 13 (the paragraph "A gate of slice 1"), ruling L6. No pass mark: this section gives the
numbers only. The MiniPOC loop with `controller:=trim` in real time, and the page open in Chrome
on the GPU. Seven runs on 699fd4b7, one at a time (and four more in a search for the cause, 5.5). The scripts: `ros/scripts/page_gate.py` (its
docstring has the full method) and `studio/web/scripts/live_gate.mjs` (the browser side). The
result files, the browser records and the logs are in
`~/claude-scratch/2026-12-17/studio-live/gate/minipoc/` (not in the repository); the runner is
`gate/run_set.sh`, its logs `gate/run_set.log` and `gate/run_set3.log`.

The tree of the runs: pairs 1 and 2 and the latency run ran with `page_gate.py`,
`live_gate.mjs` and the parameter `craft` of `tap_gate.tapped` not committed yet. Then the
windows of 10 s of sim time (`page_gate.windows`, the argument `windows` of `tap_gate.gate`)
were added, and pair 3 ran. The commit of this section holds the scripts of pair 3. The page
was the build of 30fbd41e (`npm --prefix studio/web run build`; no source of the page changed
after it).

Command of one run:

```sh
HS_STORE=~/claude-scratch/2026-12-15/ros-node/store \
  systemd-run --user --scope -q -p MemoryMax=16G -p MemorySwapMax=0 \
  pixi run -e ros python ros/scripts/page_gate.py --folder <folder> --label <label> \
  [--page] [--truth]
```

What one run does:

- "Without": the gate `realtime` of the loop, as in section 2 (its own zenoh router,
  `vessels/minipoc/plant.py`, `mode:=realtime`, factor 1, the trim controller, the reset after
  the first step, then 60 s of sim time of epoch 1). No server, no tap, no browser.
- "With" (`--page`): before the loop starts, the "with the tap" part of section 2 (a studio
  server of `vessels/minipoc/minipoc.py` in the environment `ros`, a page client that reads each
  message and draws nothing, the tap, the waits for the link and for the first complete
  picture). Then Chrome opens the page: `/usr/bin/google-chrome` 159 through Playwright, headed
  in a window of 1280 x 800 (device pixel ratio 1) on the Wayland desktop, with the flags
  `--enable-gpu --ignore-gpu-blocklist --use-angle=gl --enable-unsafe-webgpu
  --enable-features=Vulkan` and three flags that keep the animation frames of a covered window
  (`--disable-background-timer-throttling --disable-backgrounding-occluded-windows
  --disable-renderer-backgrounding`). The script waits until the view draws the parts of the
  craft, then 5 s (no source), then starts the loop. So two pages were open: the drawing page
  in Chrome and the reading client of section 2.
- The latency run (`--page --truth`): "with", and one more reader of `/fcs/plant/truth` in the
  gate process (best effort, depth 100). It has one more subscriber of the plant than "with",
  so it is not in a pair.
- The order: without 1, with 1, without 2, with 2, latency, without 3, with 3.

The renderer (the same in the four runs with Chrome): the page chose its back end `webgpu`
(`__studio.backend`) with the adapter `nvidia`, architecture `blackwell`, not a fallback
adapter. A new WebGL2 context of the same page gives the renderer "ANGLE (NVIDIA Corporation,
NVIDIA GeForce RTX 5060 Ti/PCIe/SSE2, OpenGL ES 3.2)". The script stops if the renderer is a
software rasteriser (`renderer.mjs`, `refuseSoftware`). 0 page errors in each run.

The machine: as in section 2 (AMD Ryzen 9 5900X, 12 cores, 24 threads; NVIDIA GeForce RTX
5060 Ti, 16 GB; Linux 7.0.0-44; KDE on Wayland). The desktop, Zed, a Chrome of the person (569
MiB of GPU memory) and the search server of the corpus (202 MiB) ran on it. The desktop has
three outputs: 1920 x 1080 at 60 Hz, 1920 x 1080 at 60 Hz, 5120 x 1440 at 120 Hz. The output
that showed the Chrome window was not recorded. Nobody looked at the window during the runs.

### 5.1 The plant (late steps, step and publication)

The numbers come from the status "timing" of the plant, as in section 2 (window `whole` of
epoch 1). A step is late when it ends after the end of its timer period (5 ms).

| Run | Load before (1, 5, 15 min) | GPU free before, MiB | Steps | Late steps | Mean step, ms | Mean publication, ms | Largest step, ms | Largest publication, ms | Sim s / wall s |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| without 1 | 1.34, 1.44, 1.64 | 10816 | 12,099 | 4 | 3.099 | 0.194 | 4.92 | 0.496 | 60.50 / 60.50 |
| with 1 | 1.88, 1.61, 1.68 | 10816 | 12,097 | 22 | 3.257 | 0.221 | 5.20 | 0.532 | 60.48 / 60.49 |
| without 2 | 2.72, 2.24, 1.92 | 10810 | 12,101 | 3 | 3.082 | 0.199 | 4.95 | 0.700 | 60.51 / 60.51 |
| with 2 | 1.71, 2.07, 1.89 | 10810 | 12,097 | 31 | 3.270 | 0.228 | 5.16 | 0.585 | 60.48 / 60.49 |
| latency | 2.39, 2.43, 2.05 | 10804 | 12,074 | 36 | 3.259 | 0.231 | 5.59 | 1.380 | 60.47 / 60.47 |
| without 3 | 1.01, 1.88, 1.90 | 10798 | 12,101 | 0 | 3.089 | 0.197 | 4.61 | 0.762 | 60.51 / 60.50 |
| with 3 | 1.23, 1.79, 1.87 | 10798 | 12,092 | 43 | 3.269 | 0.223 | 6.13 | 1.327 | 60.46 / 60.46 |

Pair 3 in windows of 10 s of sim time (only pair 3 has them):

| Window, s | without 3: steps, late, mean step ms, largest ms | with 3: steps, late, mean step ms, largest ms | Mean step, with less without, ms |
| --- | --- | --- | --- |
| 0 to 10 | 1855, 0, 3.302, 3.93 | 1856, 17, 3.500, 4.88 | +0.198 |
| 10 to 20 | 2010, 0, 3.260, 4.61 | 2009, 19, 3.414, 5.15 | +0.154 |
| 20 to 30 | 2008, 0, 3.032, 3.56 | 2006, 4, 3.216, 4.40 | +0.184 |
| 30 to 40 | 2010, 0, 2.982, 3.47 | 2008, 1, 3.183, 4.51 | +0.201 |
| 40 to 50 | 2008, 0, 2.986, 3.46 | 2006, 0, 3.156, 4.43 | +0.170 |
| 50 to 60 | 2009, 0, 2.996, 3.64 | 2006, 2, 3.170, 6.14 | +0.174 |

What the plant numbers say:

- Late steps without the page: 4, 3, 0 (section 2, set 2: 1 to 5 without the tap, 2 to 3
  with the tap and the reading client). With the page: 22, 31, 43, and 36 in the latency run.
  Each run with the page has 5.5 to 10.8 times the largest count of these three runs without
  it. The hard stop of the plan (plan line 42) is: "the plant becomes slower with the tap by
  more than the spread of the measure (Task 8 states the numbers; no pass mark exists, so
  report and go on unless the late steps rise from 0 to a steady count)". Task 14 applied it to
  the tap with the drawing page and stopped the gate here: the SiFly set did not run. Section
  5.5 has four more runs: a run with no page and no tap (C2) had 320 late steps, so the scatter
  of the runs without the page is wider than these three runs show.
- In pair 3, 36 of the 43 late steps are in the first 20 s of the epoch; 0 to 4 per window of
  10 s after it. The mean step is 0.15 to 0.20 ms higher with the page in each window. The
  runs without the page have a higher mean step in the first 20 s too (3.26 to 3.30 ms against
  2.98 to 3.03 ms). Only one pair has windows; whether the late steps of pairs 1 and 2 are in
  their first 20 s too is not known.
- The mean step is higher with the page in each pair: +0.158, +0.188, +0.180 ms (+5.1 %,
  +6.1 %, +5.8 %). Section 2 (the tap and the reading client, no browser): +0.011 to +0.025 ms.
- The mean publication is higher with the page in each pair: +0.027, +0.029, +0.026 ms per
  step (section 2: +0.004 to +0.017 ms).
- In window 0 to 10 s of "with 3", 17 steps are late and the largest step is 4.88 ms: a step
  that is late is not only a step longer than 5 ms (the publication and the start of the step
  after its timer are in the period too). Which part makes each late step is not measured.
- The sim time and the wall time of the epoch differ by 0.01 s or less in each run.
- The cause of the extra time (the CPU of Chrome, the GPU shared by Chrome and the Warp step of
  the plant, the studio server) is not measured.

### 5.2 The time from a step to the drawn frame (the latency run)

Method (no protocol field added):

- Start: the wall time (`time.time()`) of the arrival of each `/fcs/plant/truth` record at the
  reader of the gate process, by (epoch, step). This is not the end of the plant step: the time
  from the step to its publication and to the reader is not in the number.
- End: the page hook `__studio.posed` (`+page.svelte`, an `afterDraw` hook): after each draw of
  the view, when the (epoch, step) of the applied pose changes, it keeps
  `performance.now()`. `live_gate.mjs` reads it at each animation frame. The end is the end of
  the draw call of the frame in the page, not the time the frame shows on the screen.
- The page clock: `performance.timeOrigin + performance.now()`. Its offset against
  `time.time()` of the gate process: the gate asks the page for its clock and takes the page
  clock less the middle of the ask and the answer. At the end of the run: +0.34 ms with a round
  trip of 1.39 ms (the other runs with Chrome: +0.12 to +0.29 ms, round trip 1.5 to 1.7 ms).
  At the start (just after the first draw): +140 ms with a round trip of 282 ms, so it is a
  bound of ±141 ms only. The offset that applies to the numbers below is the offset at the end
  (+0.34 ms, round trip 1.39 ms): the +140 ms at the start is a busy page (the answer waited
  for the page), not an offset of the clocks. The latency is not corrected for the offset.
- Only the poses that the tap sent (about 45 per wall s of 200 steps per s, section 2) and that
  the view drew are in the number: 2714 drawn of 2731 that came to the page in epoch 1.
- The arrival of the `live_pose` text at the page: a wrapper of `WebSocket` (an init script of
  `live_gate.mjs`) keeps `performance.now()` at the start of each `live_pose` message. The
  wrapper parses each `live_pose` text a second time (`JSON.parse`, for its epoch and step), on
  the thread of the page: that work is in the times below and not in a page with no gate.

| Time, ms (epoch 1, latency run) | Count | Median | p95 | Min | Max |
| --- | --- | --- | --- | --- | --- |
| Truth at the reader to the end of the draw | 2714 | 12.82 | 21.53 | 2.80 | 27.78 |
| Truth at the reader to `live_pose` at the page | 2731 | 2.43 | 3.60 | -0.76 | 283.64 |
| `live_pose` at the page to the end of the draw | 2714 | 10.30 | 18.90 | 0.60 | 24.00 |

The minimum of -0.76 ms is the noise of the two clocks and of the reader (about 1 ms). The
pose with 283.64 ms to the page was not drawn (the largest time to the draw is 27.78 ms).

### 5.3 Frames

A window of 30 s that starts 10 s after the first drawn pose of epoch 1 (no source for the
10 s). "Animation frames": the `requestAnimationFrame` callbacks of `live_gate.mjs`. "View
frames": the change of `__studio.frames` (a frame that the view drew). "New poses drawn": the
changes of `__studio.posed`.

| Run | Window, s | Animation frames (per s) | Frame gap median / p95 / max, ms | View frames | New poses drawn (per s) | Poses at the page / drawn (epoch 1) |
| --- | --- | --- | --- | --- | --- | --- |
| with 1 | 29.98 | 1654 (55.1) | 18.1 / 20.2 / 24.7 | 1344 | 1344 (44.8) | 2727 / 2710 |
| with 2 | 29.98 | 1659 (55.3) | 18.0 / 20.4 / 25.1 | 1332 | 1332 (44.4) | 2714 / 2688 |
| latency | 29.97 | 1654 (55.2) | 18.1 / 20.4 / 24.8 | 1345 | 1346 (44.9) | 2731 / 2714 |
| with 3 | 29.97 | 1658 (55.3) | 18.0 / 20.4 / 24.5 | 1343 | 1344 (44.8) | 2726 / 2687 |

- The animation frames come at 55.1 to 55.3 per s (median gap 18.0 to 18.1 ms); the outputs of
  the desktop run at 60 Hz and 120 Hz. Why the gap is 18 ms is not measured.
- The view draws a frame for each new pose and not between them: the view frames and the new
  poses drawn are the same count (to 1).
- 17 to 39 poses of each epoch came to the page and were not drawn (a newer pose came before
  the next draw).

### 5.4 GPU memory

`nvidia-smi --query-gpu=memory.used,memory.free` and `--query-compute-apps=pid,used_memory`
each 5 s (no source) in each run.

| | Card memory used, MiB | Processes of the run in `--query-compute-apps` |
| --- | --- | --- |
| Before each run (nothing of the run) | 5035 to 5053 | none |
| The loop alone (without 1, 2, 3) | 7372 to 7396 | 3 loop processes, 774 to 776 MiB each |
| The loop and the page (with 1, 2, 3, latency) | 7603 to 7631 | the same 3, and the GPU process of the Chrome of the run, 147 to 177 MiB |
| After each run | 5035 to 5059 | none |

The card holds about 230 MiB more with the page; the Chrome GPU process shows 147 to 177 MiB of
it. The tap and the studio server hold no GPU memory (no process of theirs in the list).

### 5.5 A search for the cause of the late steps: four more runs

Asked after 5.1, for the cause only: no change of the page or the plant. Four runs of 60 s
(A, C1, B, C2; a first B stopped before its loop) with `page_gate.py` (windows of 10 s on), one at a time, on 6821c9e7 with two options of the
scripts added for these runs (`--browser-gpu software` and `--hidden` of `page_gate.py`; `gpu`
and `hidden` of `live_gate.mjs`). The page was built again from the same sources. Runner
`gate/run_cause.sh`, logs `gate/run_cause.log` and `gate/run_cause2.log`.

- A, "with, CPU draw" (`--page --browser-gpu software`): the same as "with", but Chrome has
  no GPU (`--disable-gpu --enable-unsafe-swiftshader`, no WebGPU flags). The page chose its
  back end `webgl2` (no WebGPU adapter). Renderer: "ANGLE (Google, Vulkan 1.3.0 (SwiftShader
  Device (Subzero) (0x0000C0DE)), SwiftShader driver)". No process of this Chrome was in the
  GPU list; the card held 7414 MiB, as with the loop alone.
- B, "with, page hidden" (`--page --hidden`): the same as "with" (Chrome on the GPU, back end
  `webgpu`, the renderer given at the start of section 5), but with no flags that keep a covered window awake. After
  the first draw a blank tab came in front of the page; the page still said `visible`
  (`document.visibilityState`), so the script minimised the window (`Browser.setWindowBounds`,
  `minimized`). The page then still said `visible`, but Chrome gave it about one animation
  frame per second (gap 1016.5 to 1016.7 ms): the view drew 29 frames in the window of 30 s
  (44.4 to 44.9 per s in the "with" runs of 5.3), and 59 of the 2713 poses that came to the
  page in epoch 1. Why the page says `visible` is not checked. The page still got each message
  of the tap (2713 poses, the samples and the diagnostics).
- C, "without" again, last.
- The first B stopped before its loop (a fault of `live_gate.mjs`: Playwright opens no
  second tab in the page of `browser.newPage`; the script now makes a browser context, and B
  ran again). A "without" ran after that first B; it is given as C1.
  The B that ran is the second one; the C after it is C2, the last run.
- The order: A, (B stopped), C1, B, C2. Before B the runner waited for a load average
  (1 min) below 2.

| Run | Load before (1, 5, 15 min) | GPU free before, MiB | Steps | Late steps | Mean step, ms | Mean publication, ms | Largest step, ms | Largest publication, ms | Sim s / wall s |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| A, CPU draw | 0.65, 2.16, 2.28 | 10792 | 12,096 | 1006 | 3.474 | 0.282 | 8.53 | 2.927 | 60.48 / 60.95 |
| C1, without | 5.63, 4.24, 3.06 | 10786 | 12,098 | 6 | 3.106 | 0.200 | 4.78 | 0.513 | 60.49 / 60.50 |
| B, page hidden | 1.82, 3.37, 2.86 | 10786 | 12,096 | 9 | 3.121 | 0.219 | 5.41 | 0.636 | 60.48 / 60.49 |
| C2, without (last) | 1.75, 3.03, 2.80 | 10780 | 12,095 | 320 | 3.193 | 0.233 | 8.84 | 3.017 | 60.48 / 60.80 |

Late steps and mean step, ms, in windows of 10 s of sim time (with 3 and without 3 of 5.1 for
comparison):

| Window, s | A, CPU draw | B, page hidden | C1, without | C2, without | with 3 | without 3 |
| --- | --- | --- | --- | --- | --- | --- |
| 0 to 10 | 87, 3.751 | 0, 3.325 | 0, 3.324 | 0, 3.315 | 17, 3.500 | 0, 3.302 |
| 10 to 20 | 889, 3.912 | 9, 3.270 | 6, 3.259 | 319, 3.517 | 19, 3.414 | 0, 3.260 |
| 20 to 30 | 5, 3.300 | 0, 3.037 | 0, 3.053 | 0, 3.119 | 4, 3.216 | 0, 3.032 |
| 30 to 40 | 1, 3.298 | 0, 3.034 | 0, 3.029 | 1, 3.098 | 1, 3.183 | 0, 2.982 |
| 40 to 50 | 14, 3.317 | 0, 3.044 | 0, 3.000 | 0, 3.094 | 0, 3.156 | 0, 2.986 |
| 50 to 60 | 9, 3.308 | 0, 3.037 | 0, 2.997 | 0, 3.042 | 2, 3.170 | 0, 2.996 |

The CPU time of Chrome (its systemd scope, from the start of Chrome to its end, about 73 to
76 s of wall time; `journalctl --user`):

| Run | Chrome CPU time | Mean cores |
| --- | --- | --- |
| with 1, with 2, latency, with 3 (GPU, drawn) | 22.6 to 23.7 s | 0.31 to 0.32 |
| A, CPU draw | 879.9 s | 11.7 |
| B, page hidden | 7.3 s | 0.10 |

In A the page drew 1.6 animation frames per second (gap about 640 ms), 95 poses of 2740.

What the runs show:

- A: with Chrome off the GPU, the late steps did not go: 1006, against 22 to 43 for "with".
  In A, Chrome used about 11.7 cores (the machine has 24 threads), about 38 times the CPU of
  the drawing Chrome on the GPU. So a load on the CPU alone can make late steps; A does not
  show whether the late steps of "with" come from the CPU or from the GPU, because its CPU load
  is far from that of "with".
- B: with the tap, the server, the reading client and the page (which got and read each
  message) but about one view frame per second, the plant had 9 late steps, all in 10 to 20 s.
  The mean step from 20 to 60 s is 3.034 to 3.044 ms (C1: 2.997 to 3.053; "with 3": 3.156 to
  3.216). Chrome used 0.10 core in B and 0.31 to 0.32 in "with". B does not separate the draw
  on the GPU from the CPU work that comes with each draw (three.js, the frame of the page).
- C2, the last reference, has 320 late steps: 319 in the window 10 to 20 s (largest step
  8.84 ms; the epoch took 60.80 s of wall time for 60.48 s of sim time). The other windows of
  C2 have 0 to 1. The system journal shows no job of this session in that time (anacron at
  09:30:42 ran 0 jobs); what ran on the machine then is not known. C1 has 6. The runs without
  the page of this session have 0, 3, 4, 6 and 320 late steps.
- In each run, the window 10 to 20 s has the most late steps when there are some (A, B, C1,
  C2, with 3). Why this window is not measured.

### 5.6 The tap and the reading client in the runs with Chrome

The tap sent 3954 to 3984 messages in each run, 1 dropped by the link (the first `live_link`,
as in section 2), exit code 0, 0 faults. The reading client got 2717 to 2740 `live_pose` in each
run.

### 5.7 What is not measured

- The SiFly set with the controller of fcs-sandbox2: the hard stop of 5.1 came first.
- The cause of the late steps (they came with the page and, in C2, with no page and no tap)
  and of the extra step time with the page: 5.5 gives four more runs. The part of the CPU of
  Chrome and the part of the GPU shared by Chrome and the plant are not separated.
- The windows of 10 s for pairs 1 and 2.
- A run with Chrome and without the reading client, or with the tap and without Chrome, in
  this set (the tap and the reading client alone are section 2, on another load).
- The time from the plant step to the arrival of its record at a reader, and from the end of
  the draw to the screen (the compositor, the output). The output that showed the window.
- The poses that the page got and did not draw (they are not in the latency).
- Chrome headless, the back end WebGL2 (`?gl=webgl2`), another browser, a window of another
  size, a sea, lockstep.
- A look at the window by a person (the parts moved, the Flight card drew): not done in these
  runs; the e2e tests of `live.spec.ts` check the page on records.
