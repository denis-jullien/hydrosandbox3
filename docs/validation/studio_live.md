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
