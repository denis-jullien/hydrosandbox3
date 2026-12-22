"""The gates of a named vessel with the real controller of fcs-sandbox2 (ROS controller design
6.3, 8.3 and 9; plan `2026-12-17-controller-node.md`, Tasks 9 and 10; MiniPOC loop design 5.5,
plan `2026-12-20-minipoc-loop.md`, Task 9). Before Task 9 the gate was for the SiFly only.

    FCS_SANDBOX2=<FS2 checkout> HS_STORE=<store of the vessel> \
        systemd-run --user --scope -q -p MemoryMax=16G -p MemorySwapMax=0 \
        pixi run -e ros python ros/scripts/vessel_loop_gate.py first-loop --vessel sifly \
        --folder <folder> --agreement "<commit>: <count> passed" [--label L] [--settle 5] \
        [--seconds 60]
    (the same prefix) ... vessel_loop_gate.py realtime --vessel sifly --folder <folder> \
        [--label L] [--seconds 60] [--sea gate450] [--change-at 20]
    (the same prefix) ... vessel_loop_gate.py start --vessel sifly --folder <folder> [--label L] \
        [--cache-dir <empty folder>]
    pixi run -e ros python ros/scripts/vessel_loop_gate.py compare <a.json> <b.json> \
        --vessel <vessel> --folder <folder>
    pixi run -e ros python ros/scripts/vessel_loop_gate.py realtime-again <raw.json> \
        --vessel <vessel> --folder <folder>
    (the same prefix) ... vessel_loop_gate.py first-loop --vessel sifly|minipoc|poc --loop direct \
        --folder <folder> [--strategy tracking|lqi] [--raise-at-step N] [--set NAME=VALUE@T] \
        [--label L] [--settle 5] [--seconds 60]
    (the same prefix) ... vessel_loop_gate.py realtime --vessel sifly|minipoc|poc --loop direct \
        --folder <folder> [--strategy tracking|lqi] [--set NAME=VALUE@T] [--label L] \
        [--seconds 60] [--sea gate450] [--change-at 20]

The vessel (`--vessel`, necessary; `VESSELS`). Each vessel has its run file (the default of
`--run`), the console script and the name of its FS2 full node (the direct loop), and, if it has
one, the console script of its contract node and the name of its status (the contract loop). The
SiFly has the two loops and the FS2 test entry point `RAISE_ENTRY`. The MiniPOC has the direct
loop only and no test entry point. The POC has the direct loop only, no test entry point and
the strategy `lqi` only. Each vessel names its strategies (`Vessel.strategies`); with no
`--strategy` the direct loop flies the first (`tracking` for the SiFly and the MiniPOC, `lqi` for
the POC), and the parser refuses a strategy that the vessel does not name. The parser refuses `--loop contract` for a gate that flies a
vessel with no contract node, and `--raise-at-step` for a vessel with no test entry point.

The height of the controller. The height setpoint and the height band are at the controller
point of the run file (`Run.controller_point_m`, in body axes from the body origin; the origin of
the model of the controller), not at the body origin. The gate reads the point from the run file
only (`_facts`). `point_height_m` gives the height above calm water of the point from a true
state: `-(down + (R r)[2])`, with R the rotation body to NED of the quaternion and r the point.
For a point at the body origin (the SiFly) it gives `-down` with no other arithmetic, so the
heights of the SiFly have the bits of the gate before this change. The trim height of the point
(`height_m` of the facts) comes from the trim height of the body origin and the trim roll and
pitch through the same function. The results also give the height of the body origin
(`origin_height_m`; for the MiniPOC this is the HS body origin (transom, base line), not the
lowest point of the hull when the pitch is not 0). The touch of the water stays on the body
origin (the body origin at or below the calm water level): with the bow down, the bow of the
MiniPOC touches the water first, and this rule does not see it. The contract loop takes a point
at the body origin only (its `MpcState` is the state of the model of the contract node at the
body origin; the SiFly).

The sets (`--set NAME=VALUE@T`, repeatable, the direct loop only): at sim time T of epoch 1 (the
stamp of the last true state of epoch 1 at the probe) the gate sends the request
`rcl_interfaces/srv/SetParameters` with the double parameter NAME = VALUE to the service
`/<name of the full node>/set_parameters` (the service of `ros2 param set`). The node reads its
setpoint parameters (`height`, `speed`, `turn_rate`) at each tick. The result keeps each set
(`sets`): the time T, the sim time and the wall time after the reset of the send, and the
answer of the node (`successful`, `reason`), or `answered` false. A stated limit: the request
and the ticks of the node go on different paths, so the tick that first uses the new value is
not fixed; in lockstep two flights with a set can differ after T.

The verdict (`verdict`). The last lines of a flown gate and of `realtime-again` give the
verdict: `holds` (first-loop: the band, the pitch and the whole epoch) or `in_flight`
(realtime), and, for the direct loop, `sets_done` (true only when each set was sent, answered
and successful; true with no set). `sets_done` does not change `holds` or `in_flight`: they keep
their meaning. Before the verdict line, one line for each set that is not done: the set, then
"refused: <reason of the node>", "no answer" or "not sent (T after the end of the run)". When
`sets_done` is false the exit code is 1: the flight did not have the step that the command asked
for. Else the exit code is 0 (also when `holds` is false: read the verdict).

The contract loop (`--loop contract`, the default; the SiFly only). The gate runs the plant and
the M7 stand-in of hydrosandbox3 (`loop.launch.py controller:=none`) with the contract node of
fcs-sandbox2 (FS2), `fcs_sifly_contract`. It needs the FS2 checkout
with the branch `hs3-contract` and its `ros` environment (`FCS_SANDBOX2`, default
`/home/denis/chGit/fcs-sandbox2`, the path of the design), so it is not in `test-ros`. It runs one
heavy job at a time. The folder of the results must be outside the repository: the result holds
the observer estimates of the controller, which are values of the reduced model (design 7; the
local record `~/claude-scratch/sifly-controller-model/`). The values of the reduced model are
under the key `model_values` of the JSON only; the summary that the gate prints leaves them out.

The gate `first-loop` (design 8.3), in this order:

1. The trim of the run file (default: the run of the vessel, it needs `HS_STORE`), read in a new
   process of this environment (`_facts`; the gate process imports no `hydrosandbox`, so it holds
   no GPU memory).
2. A zenoh router on a free port (`loop_gate.router`).
3. The setpoint on `/fcs/controller/setpoint` (`hs_interfaces/TrackingSetpoint`, RELIABLE, depth
   1, transient local; design 5.4): the values of the trim of the run file, `height_m` = the trim
   height of the controller point, `turn_rate_rads` = 0 (the trim is straight flight),
   `surge_ms` = the surge of the trim (U cos(trim pitch); decision of the owner 2026-12-17,
   design 8.3 corrected). The publisher stays for the whole run.
4. The controller node as a subprocess in a new process group, in the folder `FCS_SANDBOX2` (the
   default `cache_dir` of the node is below the folder of the process):
   `pixi run --manifest-path $FCS_SANDBOX2/pixi.toml --locked -e ros ros2 run
   fcs_controller_node sifly_contract`. Its environment is that of a login shell with no pixi
   activation (`env -i HOME USER bash -l`), with `RMW_IMPLEMENTATION=rmw_zenoh_cpp`, the
   `ZENOH_CONFIG_OVERRIDE` of the router, `JAX_PLATFORMS=cpu`, `OPENBLAS_NUM_THREADS=1` and
   `OMP_NUM_THREADS=1` added (design 6.3 and 8.3). The variables of this process that the login
   shell does not have, or has with another value (the variables of the HS pixi activation and
   others), are removed; their names are in the log and in the JSON.
5. The wait for the status `fcs_sifly_contract: mpc` with the message `ready` on `/diagnostics`
   (at most `READY_LIMIT_S`), then for the log line `setpoint {...}` of the node with the values
   of step 3 (the only proof that the node took the setpoint: `/diagnostics` has no key of the
   setpoint, and a refused setpoint is a WARN line).
6. `ros2 launch hs_plant loop.launch.py run:=<run> mode:=lockstep controller:=none`
   (`loop_gate.launched`).
7. The wait for a `PlantTruth` of epoch 0 with a step after the first controller instant (step >
   the steps of one period). So the node answered the state at 50 ms, and the state at `t_ns` 0
   of the next epoch is a new start of the strategy for the node in each run (a state with the
   `t_ns` of the last one is a copy, with no new start: `ContractAdapter.arrive`).
8. `/fcs/plant/reset`, then `--settle` + `--seconds` of sim time of epoch 1 (lockstep: the plant
   waits at each controller instant for the answer).

The messages of epoch 1: `PlantTruth` and `ActuatorCommand` by their field `epoch`; `MpcState` and
`MpcSetpoint` (no epoch field) from the first message with `t_ns` 0 after the reset; the status
`hs_m7_standin: mode` by its key `epoch`; the status of the node by its key `last.state_seq`
(its stamp is wall time; each message gives the counts since the message before, so message i
holds the steps of the states after `last.state_seq` of message i - 1 up to its own). The plant
sends the record of a step again while it waits, so the stand-in sends a state again and the node
answers it again: the first message of each step or `t_ns` counts, the copies are counted apart.

The five items of the success rule of design 8.3, each with its numbers and the verdict:

1. For the `--seconds` after `--settle` (the states with `settle <= t <= settle + seconds`): the
   height `-x[2]` of `MpcState` within `BAND_M` (0.05 m, `loop_gate.BAND_M`, no source) of the
   height setpoint, and the pitch of `x[3:7]` within `PITCH_BAND_DEG` (1 deg, no source) of its
   mean over these states.
2. The stand-in leaves the fallback at the `RECOVER_COUNT`-th (5th) answer and does not go back:
   the first `ActuatorCommand` of epoch 1 that is not the fallback command (the values of the
   first command of the epoch, the command of the trim, as `loop_gate` finds it) answers the state
   of step `(RECOVER_COUNT - 1) * period steps`; after it no command has the fallback values; each
   status `hs_m7_standin: mode` of epoch 1 after the first "setpoints used" is "setpoints used".
3. Each `MpcSetpoint` of epoch 1 (each copy also) has `status` 0; no state refused
   (`states.refused` of the node is 0 in each message of epoch 1); no message of the node of epoch
   1 at level ERROR; no ERROR line in the log of the node (all of the run: stricter).
4. No observer estimate at `RATIO_LIMIT` (0.99, no source) of its limit or more in the
   `--seconds`. A stated limit: the node gives the ratios once each second of wall time (sampled,
   not each step), and the text of a WARN gives only the last reason of the window. So the gate
   uses the sampled ratios of the messages with `last.state_seq` in the measured span and each
   WARN text that names an axis. A WARN of another reason in the span can hide an axis: the
   verdict is then "undecided" with the count of such windows (also a window at ERROR, and a
   sampled ratio that is missing or NaN). The level OK of each window in the span shows that no
   step had a ratio at the limit (the node sets WARN for the window of such a step), if the
   windows hold each step of the span (`_coverage`: the windows reach from before the span to
   its end, the steps of each window are the change of `steps.total`, and they are not fewer
   than the answers of the span) and the log of the node has no ERROR line (`_stepped` of the
   node logs an ERROR and skips the ratio test of that step). Else "undecided". No ratio in the
   messages: the item fails.
5. The agreement test of design 7 ran with the model file and passed: the gate does not run it;
   `--agreement` gives the result (for example `5ebd971a: 15 passed`). With no `--agreement` the
   item fails.

Recorded, no pass rule: the counts of the MPC sources (plan, last plan, terminal controller) in
the measured span and in epoch 1; the largest `solve_time_us`; the wall time per sim second (from
the arrival of step 1 of epoch 1 to that of the last step); the height and the pitch in each 5 s
of epoch 1 (min, max, mean); the GPU memory and the cgroup of each process. The JSON keeps each
state, each setpoint and each true state of epoch 1 (each field), and the SHA-256 of the fields of
each true state and each setpoint, each float as its exact bits (`_digest`; not of the serialized
message: its CDR padding bytes have no fixed value). The digest of a setpoint leaves out
`solve_time_us` (wall time).

The gate `compare` (design 8.3, the same run two times): the true states and the setpoints of two
results of `first-loop`, bit equal or not; if not, the first step that differs and the largest
difference of each field. No pass rule.

The gate `reevaluate` computes items 3 and 4 again from a kept result of `first-loop` and the
log of the node beside it, with no flight (for a result of an older version of these rules).

A stated limit of the stop: SIGINT and SIGTERM to the gate stop each process (the context
managers); SIGKILL to the gate leaves the node (its own session) and the plant running in the
scope of `systemd-run` until they stop.

The gate `realtime` (design 9, gates a and b): steps 1 to 5 above (the run file of the gate
folder: `loop_gate.run_file`, the run file with the sea `--sea` of `scripts/plant_gate.py`), then
`loop.launch.py mode:=realtime realtime_factor:=1.0 controller:=none`, the wait for a
`PlantTruth` of epoch 0 after step 2 x the steps of one period (so the first step of the plant
process is not in the measured epoch, as `loop_gate.gate_realtime`, and epoch 0 has states with
`t_ns` > 0), `/fcs/plant/reset`, then `--seconds` of sim time of epoch 1 (design 5.6). With
`--change-at T`: at sim time T the gate publishes the sea `other450` on `/fcs/sea` (the plant
fades to it in `loop_gate.FADE_S`). The wait ends at `--seconds` of sim time, at a fault of the
plant (a status at ERROR), after `STALL_S` with no new sim time, or when the node or the launch
stops (`ended_by`). The raw file is written in each case; after an early end the analysis can
raise (no state of epoch 1, no timing status), and then only the raw file exists. `in_flight` is
true only for a whole epoch (the end by sim time, no state missing, no plant fault), false on a
touch of the water, else "unknown". The gate keeps only `/diagnostics`,
`/fcs/mpc/state` and `/fcs/mpc/setpoint` in the measured epoch (no topic of the plant other than
`/diagnostics`, as `loop_gate.gate_realtime`). Epoch 1 of the states and setpoints starts at the
first message with `t_ns` 0 after one with `t_ns` > 0 (`_epoch1_start`: the executor of the
probe runs one callback at a time, so a count of messages at the reset can hold messages of epoch
1 or leave out messages of epoch 0). Measured:

- the steps of the plant (`loop_gate._realtime_result`, the status "timing" of the plant, from
  the first message after the reset to the end of the wait): late steps, the mean and largest
  step and publication time, in the whole epoch, in the band (0.05 m of the trim height), in
  flight (to the first state with the body origin at or below the calm water level: the
  "touch"), after the touch, and before, during, after the fade;
- the answers of the controller: for each state, the arrival at the probe of the first setpoint
  of that state minus the arrival of the state (the probe runs its callbacks one at a time, so a
  backlog of the probe makes this time larger or smaller: a measure at the probe, not at the
  stand-in), the count above one period and above the stale limit, the largest interval between
  two fresh setpoints at the probe; `solve_time_us` of the node (its own clock); the stand-in
  modes (the stand-in decides what is stale, by its sim time);
- the height and the pitch of the states (min, max, mean), the health statuses of the plant, the
  sources of the MPC, items 3 and 4 of design 8.3 for the span from `--settle` (item 4: the
  verdict and the axis names only in the summary);
- the CPU time of each process of the loop (`_cpu`: the plant, the stand-in, the controller, the
  router, the gate) from the reset to the end of the wait, the load average and the free GPU
  memory before and after.

The raw messages go to `realtime_<label>.raw.json` before the analysis; `realtime-again` makes
the analysis again from that file, with no flight.

The gate `start` (design 9, gate e): steps 1 to 5 (with `--cache-dir DIR`, the node gets
`--ros-args -p cache_dir:=DIR`: an empty folder makes the node build the solver and the terminal
set), then `loop.launch.py mode:=lockstep controller:=none`. Measured: from the start of the node
to "ready" at the probe; from `ros2 launch` to the first step of the plant (the measure of
`loop_gate.gate_start`); from `ros2 launch` and from the start of the node to the first status
"setpoints used" of the stand-in. The trim facts of step 1 load the run file first, so the store
has the kept trim and the Warp kernel cache has the kernels: the HS side is warm (the "warm" row
of `loop_gate.gate_start`).

The direct loop (`--loop direct`; controller desk design 4.2 item 3 and 5): no stand-in and no
contract node. `loop.launch.py controller:=direct` starts the plant node only, and the FS2 full
node of the vessel (`fcs_sifly_controller`: `ros2 run fcs_controller_node sifly`;
`fcs_minipoc_controller`: `ros2 run fcs_controller_node minipoc`; `node_command`) reads the plant
topics and writes `/fcs/actuators/command` itself. The node gets the strategy `--strategy` and the
setpoint of the trim of the run file as parameters (`height` = the trim height of the controller
point, `speed` = the trim surge, `turn_rate` 0). Its "ready" is its latched document on
`/fcs/controller/document` (it sends it after the build of the strategy, before it subscribes to
the plant). The node has no status on
`/diagnostics`, so items 2 to 5 of design 8.3 and the stand-in modes are not taken. The measures
come from `PlantTruth`, `ActuatorCommand` and `ControllerStep` (each has its epoch):

- `first-loop --loop direct` (lockstep): the node, its document, the launch, the first step of
  epoch 0 (the time from the launch: the plant waits at step 0 for the first command), the copies
  of the command of step 0 and the lines "command refused" of the plant, the reset after step
  `period + 1`, then `--settle` + `--seconds` of epoch 1. Measured: height and pitch at the
  controller instants of the span (`_flight`: height of the controller point within `BAND_M` of
  its trim height, pitch within `PITCH_BAND_DEG` of its mean, the verdict; the offset from the trim
  pitch and the height of the body origin beside it), the sets (`--set`), the
  instants with no command or no tick, the ticks with `no_command`, the sources and statuses of
  the ticks, `solve_time`, the copies. `holds`: the flight passes, each step has its truth, each
  instant has its command and its tick, and no tick has `no_command`. With `--raise-at-step N`
  the node is the FS2 test entry point `RAISE_ENTRY` (its strategy raises at the first tick of
  step N): `holds` asks then that the tick of step N has `no_command`, that its command has the
  values of the command before it, that the plant reaches the last step, and that no other tick
  has `no_command`. The JSON keeps each true state and each command of epoch 1 (`series`,
  `digests`; `compare` reads both kinds).
- `realtime --loop direct`: as the gate `realtime` (the node first, the launch at factor 1, a
  step of epoch 0 after 2 periods, the reset, `--seconds` of sim time, the same ends). The probe
  keeps the true states at the controller instants only. `_direct_realtime_result` gives the
  late steps of the plant from the reset (the plant waits at step 0 of epoch 1 for the first
  command, so its counts start at the first accepted command), the intervals between two fresh
  commands at the probe from the first command (largest, above one period, above the stale
  limit), the answer of each instant (the arrival of its command minus that of its true state),
  the ticks, the health of the plant, height and pitch, the sets, and "in flight"
  (`in_flight_of`). The band of the late steps (`loop_gate._realtime_result`) is on the height of
  the controller point; the touch is on the body origin.
"""

from __future__ import annotations

import argparse
import ast
import dataclasses
import hashlib
import itertools
import json
import math
import os
import re
import shutil
import signal
import subprocess
import sys
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from loop_gate import (
    BAND_M,
    DEEP_DEPTH,
    DEPTH,
    FADE_S,
    SERVICE_WAIT_S,
    START_DEPTH,
    START_LIMIT_S,
    STOP_S,
    Probe,
    _changes,
    _in_new_process,
    _pitch_rad,
    _realtime_result,
    _seconds,
    _values,
    launched,
    plant_time,
    router,
    run_file,
    sea_message,
)

ROOT = Path(__file__).resolve().parents[2]
FCS_SANDBOX2 = Path("/home/denis/chGit/fcs-sandbox2")
"""The default of the variable `FCS_SANDBOX2`: the FS2 checkout of the design (6.3)."""
MODE_NAME = "hs_m7_standin: mode"  # the status of the stand-in (hs_plant/standin_node.py)
SETTLE_S = 5.0  # design 8.3 item 1: 5 observer time constants of 1 s (8.2)
SECONDS = 60.0  # design 8.3 item 1: the length of the realtime gates of the ROS design (11.2 a)
PITCH_BAND_DEG = 1.0  # design 8.3 item 1: the pitch within 1 deg of its mean (no source)
RATIO_LIMIT = 0.99  # design 8.3 item 4, 5.3 item 10: an estimate at 0.99 of its limit (no source)
SUMMARY_S = 5.0  # the window of the height and pitch summary of the record (no source)
STALL_S = 5.0  # realtime: the end of the wait with no new sim time in this wall time (no source)
READY_LIMIT_S = 600.0
"""The longest wait for "ready" of the node (no source: above the build of a terminal set, about
4 min (design 5.6); measured 17 s with a kept terminal set and 96 s with a build, plan Task 6)."""
ERROR = 2  # `diagnostic_msgs/DiagnosticStatus.ERROR`
WARN = 1  # `diagnostic_msgs/DiagnosticStatus.WARN`
SOURCES = ("plan", "last_plan", "terminal")  # the keys `steps.<source>` of the node (FS2 README)
SETPOINT_LINE = re.compile(r"\]: setpoint (\{[^}]*\})")
"""The log line of the node when it takes a setpoint (`fcs_apps.ros.contract._on_tracking`)."""
HIDDEN = ("model_values", "series", "digests", "processes", "environment", "gpu")
"""The keys of a result that the printed summary leaves out (model values, long lists)."""
RATIO_WARN = re.compile(r"the [A-Z] estimate is at ")
"""The start of the WARN text of an estimate at its limit (`fcs_apps.ros.contract.Window`)."""
CONTROLLER = {"contract": "controller:=none", "direct": "controller:=direct"}
"""The argument `controller` of `loop.launch.py` for each loop: the contract loop has the
stand-in, the direct loop has the plant node only (controller desk design 4.2 item 1)."""
RAISE_ENTRY = Path("packages/fcs-apps/tests/ros/raise_once.py")
"""The test entry point of the FS2 test tree (from the root of `FCS_SANDBOX2`): the full node,
whose strategy raises at the first tick of one step (`--raise-at-step`)."""
DOCUMENT_TOPIC = "/fcs/controller/document"  # latched: the full node sends it after its build
STEP_TOPIC = "/fcs/controller/step"  # one `fcs_interfaces/ControllerStep` for each tick


@dataclasses.dataclass(frozen=True)
class Vessel:
    """A vessel of the gate (module docstring, "The vessel").

    - `run`: the default run file (`--run`).
    - `direct_script`, `direct_name`: the console script of `fcs_controller_node` and the node
      name of the FS2 full node (the direct loop).
    - `contract_script`, `status_name`: the console script of the FS2 contract node and the name
      of its status on `/diagnostics` (design 5.3 item 10); None: no contract loop.
    - `raise_entry`: True when the FS2 test entry point `RAISE_ENTRY` flies this vessel.
    - `strategies`: the strategies of the FS2 full node that the gate flies for this vessel; the
      first is the default of `--strategy` in the direct loop."""

    run: Path
    direct_script: str
    direct_name: str
    contract_script: str | None
    status_name: str | None
    raise_entry: bool
    strategies: tuple[str, ...]


VESSELS: dict[str, Vessel] = {
    "sifly": Vessel(ROOT / "vessels/sifly/plant.py", "sifly", "fcs_sifly_controller",
                    "sifly_contract", "fcs_sifly_contract: mpc", True,
                    strategies=("tracking", "lqi")),
    "minipoc": Vessel(ROOT / "vessels/minipoc/plant.py", "minipoc", "fcs_minipoc_controller",
                      None, None, False, strategies=("tracking", "lqi")),
    "poc": Vessel(ROOT / "vessels/poc/plant.py", "poc", "fcs_poc_controller",
                  None, None, False, strategies=("lqi",)),
}
"""The vessels of `--vessel` (the FS2 names: `fcs_apps.ros.controller`, the console scripts of
`fcs_controller_node`; `raise_once.py` flies the SiFly only; the POC has no tracking strategy)."""
FLOWN = ("first-loop", "realtime", "start")
"""The gates that fly (the others read kept files)."""


def point_height_m(position_ned_m: Any, quaternion_wxyz: Any, point_m: Any) -> float:
    """The height above calm water of the body point `point_m` (forward, starboard, down from the
    body origin), for the NED position of the body origin and the body-to-NED quaternion:
    `-(down + (R r)[2])`. The last row of R is `(2(xz - wy), 2(yz + wx), 1 - 2(x^2 + y^2))` for
    the unit quaternion (w, x, y, z) (`fossen2011` Eq. 2.58; the quaternion is made unit first,
    as the FS2 plant link). For a point at the body origin: `-down` with no other arithmetic
    (the bits of the SiFly heights do not change)."""
    rx, ry, rz = (float(v) for v in point_m)
    if rx == 0.0 and ry == 0.0 and rz == 0.0:
        return -float(position_ned_m[2])
    w, x, y, z = (float(v) for v in quaternion_wxyz)
    norm = math.sqrt(w * w + x * x + y * y + z * z)
    w, x, y, z = w / norm, x / norm, y / norm, z / norm
    moved = (2.0 * (x * z - w * y) * rx + 2.0 * (y * z + w * x) * ry
             + (1.0 - 2.0 * (x * x + y * y)) * rz)
    return -(float(position_ned_m[2]) + moved)


def _attitude(roll_rad: float, pitch_rad: float) -> tuple[float, float, float, float]:
    """The body-to-NED quaternion (w, x, y, z) of a roll and a pitch with yaw 0 (zyx Euler
    angles, the half-angle form; with Eq. 2.58 it gives the last row `(-sin pitch, cos pitch sin
    roll, cos pitch cos roll)` of Eq. 2.77 of `fossen2011`; the yaw does not move the down
    position of a body point)."""
    cr, sr = math.cos(roll_rad / 2.0), math.sin(roll_rad / 2.0)
    cp, sp = math.cos(pitch_rad / 2.0), math.sin(pitch_rad / 2.0)
    return (cr * cp, sr * cp, cr * sp, -sr * sp)


def _trim_heights(facts: dict[str, Any]) -> dict[str, Any]:
    """`facts` with `height_m`: the trim height of the controller point, from the trim height
    of the body origin (`origin_height_m`), the trim roll and pitch and `controller_point_m`
    (`point_height_m`)."""
    return {**facts, "height_m": point_height_m(
        (0.0, 0.0, -facts["origin_height_m"]),
        _attitude(facts["roll_rad"], facts["pitch_rad"]), facts["controller_point_m"])}


def _truth_height(m: Any, facts: dict[str, Any]) -> float:
    """The height of the controller point of a `PlantTruth`."""
    return point_height_m(m.position_ned_m, m.quaternion_wxyz, facts["controller_point_m"])


def _state_height(m: Any, facts: dict[str, Any]) -> float:
    """The height of the controller point of an `MpcState` of the contract loop (`x[0:3]` the
    NED position, `x[3:7]` the quaternion)."""
    return point_height_m(m.x[0:3], m.x[3:7], facts["controller_point_m"])


def parse_set(text: str) -> tuple[str, float, float]:
    """`NAME=VALUE@T` as (name, value, sim time in s). The value and T are finite numbers, T is
    0 or more. A name can have dots (`tuning.weight.height`)."""
    left, at, when = text.rpartition("@")
    name, equal, value = left.partition("=")
    if not at or not equal or not name:
        raise ValueError(f"{text!r} is not NAME=VALUE@T")
    number, time_s = float(value), float(when)
    if not (math.isfinite(number) and math.isfinite(time_s)) or time_s < 0.0:
        raise ValueError(f"{text!r}: VALUE and T must be finite numbers, T 0 or more")
    return name, number, time_s


def _set_argument(text: str) -> tuple[str, float, float]:
    try:
        return parse_set(text)
    except ValueError as error:
        raise argparse.ArgumentTypeError(str(error)) from None


def set_service(vessel: str) -> str:
    """The parameter service of the FS2 full node of `vessel` (the service of `ros2 param
    set`)."""
    return f"/{VESSELS[vessel].direct_name}/set_parameters"


def set_request(name: str, value: float) -> Any:
    """The `rcl_interfaces/srv/SetParameters` request that sets the double parameter `name`."""
    from rcl_interfaces.msg import Parameter, ParameterType, ParameterValue
    from rcl_interfaces.srv import SetParameters

    return SetParameters.Request(parameters=[Parameter(name=name, value=ParameterValue(
        type=ParameterType.PARAMETER_DOUBLE, double_value=float(value)))])


class Sets:
    """The sets of `--set` (module docstring, "The sets"), through `client` (an rclpy client of
    `SetParameters`). `poll` sends each set whose time came; it does not wait for the answer
    (the probe gets it while it spins). `records` gives each set with its answer."""

    def __init__(self, wanted: list[tuple[str, float, float]], client: Any) -> None:
        self.wanted = list(wanted)
        self.client = client
        self._sent: list[tuple[float, float] | None] = [None] * len(self.wanted)
        self._futures: list[Any] = [None] * len(self.wanted)

    def poll(self, sim_s: float, wall_after_reset_s: float) -> None:
        for i, (name, value, at_s) in enumerate(self.wanted):
            if self._sent[i] is None and sim_s >= at_s:
                self._futures[i] = self.client.call_async(set_request(name, value))
                self._sent[i] = (sim_s, wall_after_reset_s)

    def records(self) -> list[dict[str, Any]]:
        out = []
        for (name, value, at_s), sent, future in zip(self.wanted, self._sent, self._futures,
                                                      strict=True):
            row: dict[str, Any] = {"name": name, "value": value, "at_s": at_s,
                                   "sent_sim_s": None if sent is None else sent[0],
                                   "sent_wall_after_reset_s": None if sent is None else sent[1],
                                   "answered": False, "successful": None, "reason": None}
            if future is not None and future.done():
                answer = future.result()
                results = list(answer.results) if answer is not None else []
                row["answered"] = answer is not None
                row["successful"] = bool(results) and all(bool(r.successful) for r in results)
                row["reason"] = "; ".join(str(r.reason) for r in results)
            out.append(row)
        return out


def _sets_up(a: argparse.Namespace, probe: Probe, node: subprocess.Popen[bytes], log: Path
             ) -> Sets | None:
    """The client of the sets of `a.set` and the wait for its service (at most
    `SERVICE_WAIT_S`), or None with no set."""
    if not a.set:
        return None
    from rcl_interfaces.srv import SetParameters

    client = probe.node.create_client(SetParameters, set_service(a.vessel))
    probe.spin_until(_guarded(client.service_is_ready, node, log), SERVICE_WAIT_S,
                     f"the service {set_service(a.vessel)}")
    return Sets(a.set, client)


def sets_done(records: list[dict[str, Any]]) -> tuple[bool, list[str]]:
    """True when each set was sent, answered and successful (true with no set), and one line
    for each set that is not done (module docstring, "The verdict")."""
    lines = []
    for row in records:
        what = f"set {row['name']}={row['value']:g}@{row['at_s']:g}"
        if row["sent_sim_s"] is None:
            lines.append(f"{what}: not sent (T after the end of the run)")
        elif not row["answered"]:
            lines.append(f"{what}: no answer")
        elif not row["successful"]:
            lines.append(f"{what}: refused: {row['reason']}")
    return not lines, lines


def _sets_keys(records: list[dict[str, Any]]) -> dict[str, Any]:
    """The keys `sets` and `sets_done` of a result of the direct loop."""
    return {"sets": records, "sets_done": sets_done(records)[0]}


def verdict(result: dict[str, Any]) -> tuple[list[str], int]:
    """The last lines of a gate and its exit code (module docstring, "The verdict")."""
    parts = [f"{key} {result[key]}" for key in ("holds", "in_flight") if key in result]
    lines: list[str] = []
    code = 0
    if "sets_done" in result:
        parts.append(f"sets_done {result['sets_done']}")
        if not result["sets_done"]:
            lines += sets_done(result.get("sets", []))[1]
            code = 1
    return [*lines, "verdict: " + "; ".join(parts)], code


def _epoch1_sim_s(truths: list[tuple[float, Any]]) -> float | None:
    """The stamp (s) of the last true state at the probe if it is of epoch 1, else None (just
    after the reset the last true state is of epoch 0)."""
    if not truths or int(truths[-1][1].epoch) != 1:
        return None
    return _seconds(truths[-1][1].stamp)

_FACTS = """
import json, sys
import hydrosandbox as hs
from hydrosandbox.plant import load_run
from hydrosandbox.plant.standin import RECOVER_COUNT
run = load_run(sys.argv[1])
trim = run.trim
sys.path.insert(0, sys.argv[2])
import plant_gate
fade = plant_gate.seas()["other450"]
print("FACTS " + json.dumps({
    "dt_s": run.simulator.solve.dt_s, "period_s": run.controller_period_s,
    "stale_periods": run.stale_periods, "n_x": len(run.states),
    "controller_point_m": [float(v) for v in run.controller_point_m],
    "origin_height_m": float(trim[hs.flight.height]), "surge_ms": float(trim[hs.flight.surge]),
    "pitch_rad": float(trim[hs.flight.pitch]),
    "roll_rad": float(trim[hs.flight.roll]) if hs.flight.roll in trim.values else 0.0,
    "speed_ms": float(trim[hs.flight.speed]), "recover_count": RECOVER_COUNT,
    "fade_sea": {key: getattr(fade, key).tolist()
                 for key in ("amplitude_m", "omega_rads", "toward_rad", "phase_rad")}}))
"""
"""The code of `_facts` (a new process of this environment)."""


def _facts(run: Path) -> dict[str, Any]:
    """The step, the controller period, the count of states, the controller point, the trim
    (height of the body origin, surge, pitch, roll, speed U) and `RECOVER_COUNT` of the stand-in,
    for the run file `run`; and the arrays of the sea `other450` of `scripts/plant_gate.py`
    (`fade_sea`, the sea of the fade of the gate `realtime`), so that the gate process imports
    no `hydrosandbox`. `height_m` is the trim height of the controller point (`_trim_heights`)."""
    return _trim_heights(_in_new_process(_FACTS, "FACTS", str(run), str(ROOT / "scripts")))


def _origin_only(facts: dict[str, Any]) -> None:
    """The contract loop takes a controller point at the body origin only (module docstring,
    "The height of the controller")."""
    if any(float(v) != 0.0 for v in facts["controller_point_m"]):
        raise RuntimeError(f"the contract loop takes a controller point at the body origin "
                           f"only, not {facts['controller_point_m']}")


def adapter_environment() -> tuple[dict[str, str], dict[str, list[str]]]:
    """The environment of the node (module docstring, step 4) and the names of the variables:
    `removed` (this process has them, the login shell does not), `changed` (the login shell has
    them with another value: its value is used) and `added`."""
    home, user = os.environ["HOME"], os.environ.get("USER", "")
    done = subprocess.run(["env", "-i", f"HOME={home}", f"USER={user}", "bash", "-l", "-c",
                           "env -0"], check=True, capture_output=True)
    base = dict(item.split("=", 1) for item in done.stdout.decode().split("\0") if "=" in item)
    for key in ("PWD", "OLDPWD", "SHLVL", "_"):  # the state of that shell, not an environment
        base.pop(key, None)
    added = {"RMW_IMPLEMENTATION": "rmw_zenoh_cpp",
             "ZENOH_CONFIG_OVERRIDE": os.environ["ZENOH_CONFIG_OVERRIDE"],  # set by `router`
             "JAX_PLATFORMS": "cpu", "OPENBLAS_NUM_THREADS": "1", "OMP_NUM_THREADS": "1"}
    names = {"removed": sorted(k for k in os.environ if k not in base),
             "changed": sorted(k for k in os.environ if k in base and base[k] != os.environ[k]),
             "added": sorted(added)}
    return {**base, **added}, names


def launch_arguments(loop: str, run: Path, mode: str, *more: str) -> list[str]:
    """The arguments of `loop.launch.py` for the loop `loop` (`CONTROLLER`)."""
    return [f"run:={run}", f"mode:={mode}", *more, CONTROLLER[loop]]


def node_command(a: argparse.Namespace, facts: dict[str, Any]) -> list[str]:
    """The command of the FS2 node in its environment.

    - The contract loop: the contract node of the vessel (`fcs_sifly_contract`; its setpoint
      comes on its topic).
    - The direct loop: the full node of the vessel (`Vessel.direct_script`) with the parameter
      `strategy` (`--strategy`) and the setpoint of the trim of the run file as parameters:
      `height` = the trim height of the controller point, `speed` = the trim surge (as the
      setpoint of the contract loop, section 5.1 of `docs/validation/sifly_loop.md`),
      `turn_rate` = 0. With `--raise-at-step N`: the test entry point `RAISE_ENTRY` of FS2 with
      the same parameters (a vessel with `raise_entry` only).
    - With `--cache-dir`: the parameter `cache_dir` of the node."""
    vessel = VESSELS[a.vessel]
    cache = [] if a.cache_dir is None else ["-p", f"cache_dir:={a.cache_dir}"]
    if a.loop == "contract":
        if vessel.contract_script is None:
            raise ValueError(f"the vessel {a.vessel} has no contract node")
        return ["ros2", "run", "fcs_controller_node", vessel.contract_script,
                *(["--ros-args", *cache] if cache else [])]
    ros_args = ["--ros-args", "-p", f"strategy:={a.strategy}", "-p",
                f"height:={facts['height_m']!r}", "-p", f"speed:={facts['surge_ms']!r}",
                "-p", "turn_rate:=0.0", *cache]
    if a.raise_at_step is not None:
        if not vessel.raise_entry:
            raise ValueError(f"the FS2 test entry point does not fly the vessel {a.vessel}")
        return ["python", str(RAISE_ENTRY), str(a.raise_at_step), *ros_args]
    return ["ros2", "run", "fcs_controller_node", vessel.direct_script, *ros_args]


def _node_environment(a: argparse.Namespace, facts: dict[str, Any], node_log: Path
                      ) -> tuple[dict[str, str], dict[str, list[str]], list[str]]:
    """The environment of the node, the names of its variables and its command, written at the
    top of the log of the node."""
    env, names = adapter_environment()
    command = node_command(a, facts)
    node_log.write_text(
        f"FCS_SANDBOX2 {a.fcs}\nvariables removed: {' '.join(names['removed'])}\n"
        f"variables changed (the value of the login shell): {' '.join(names['changed'])}\n"
        f"variables added: {' '.join(names['added'])}\ncommand: {' '.join(command)}\n\n")
    print(f"FCS_SANDBOX2 {a.fcs}; {len(names['removed'])} variables removed, "
          f"{len(names['changed'])} changed (list in {node_log})", flush=True)
    return env, names, command


@contextmanager
def adapter(log: Path, fcs: Path, env: dict[str, str], command: list[str]
            ) -> Iterator[subprocess.Popen[bytes]]:
    """An FS2 node (`command`, from `node_command`) in the FS2 environment `ros`, in a new
    process group, in the folder `fcs`. At the end: SIGINT to the group, SIGKILL to the group
    after `STOP_S`."""
    pixi = shutil.which("pixi", path=env.get("PATH"))
    if pixi is None:
        raise RuntimeError("no pixi on the PATH of the login shell")
    with log.open("a") as out:
        process = subprocess.Popen(
            [pixi, "run", "--manifest-path", str(fcs / "pixi.toml"), "--locked", "-e", "ros",
             *command],
            cwd=fcs, env=env, stdout=out, stderr=subprocess.STDOUT, start_new_session=True)
    try:
        yield process
    finally:
        for sig, wait_s in ((signal.SIGINT, STOP_S), (signal.SIGKILL, None)):
            try:
                os.killpg(process.pid, sig)
            except ProcessLookupError:
                break
            try:
                process.wait(timeout=wait_s)
                break
            except subprocess.TimeoutExpired:
                pass
        process.wait()


def _guarded(condition: Callable[[], bool], node: subprocess.Popen[bytes], log: Path
             ) -> Callable[[], bool]:
    """`condition`, which raises when the node process stopped (a stopped node makes a lockstep
    plant wait with no end)."""
    def check() -> bool:
        if node.poll() is not None:
            # The path only: the log can hold text of the reduced model.
            raise RuntimeError(f"the FS2 node stopped (exit {node.returncode}); its log: {log}")
        return condition()
    return check


def _taken(log: Path) -> dict[str, float] | None:
    """The setpoint of the last log line `setpoint {...}` of the node, or None."""
    found = SETPOINT_LINE.findall(log.read_text())
    return ast.literal_eval(found[-1]) if found else None


def _level(status: Any) -> int:
    level = status.level
    return level[0] if isinstance(level, bytes) else int(level)


def _processes() -> dict[str, Any]:
    """The GPU memory of each process on the GPU, and the cgroup of each process of the loop
    (to show what the memory cap of the scope holds)."""
    gpu = subprocess.run(
        ["nvidia-smi", "--query-compute-apps=pid,used_memory", "--format=csv,noheader"],
        check=False, capture_output=True, text=True).stdout
    found = subprocess.run(
        ["pgrep", "-f", "hs_plant|hs_m7_standin|fcs_controller_node|raise_once|rmw_zenohd"],
        check=False, capture_output=True, text=True).stdout.split()
    pids = sorted({int(p) for p in found} | {os.getpid()})
    rows = {}
    for pid in pids:
        try:
            command = Path(f"/proc/{pid}/cmdline").read_bytes().replace(b"\0", b" ").decode()
            cgroup = Path(f"/proc/{pid}/cgroup").read_text().strip()
        except OSError:
            continue
        rows[str(pid)] = {"command": command[:200], "cgroup": cgroup}
    return {"gpu": gpu, "processes": rows}


def _exact(value: Any) -> Any:
    """`value` with each float as its exact hex text (`float.hex`), so equal text is equal bits."""
    if isinstance(value, float):
        return value.hex()
    if isinstance(value, list):
        return [_exact(v) for v in value]
    return value


def _digest(row: list[Any]) -> str:
    """The SHA-256 of the fields of one message (a row of `series`), bit for bit. Not the
    serialized message: its CDR padding bytes have no fixed value (measured: two runs gave
    another digest of the serialized `PlantTruth` at each step with each field bit equal)."""
    return hashlib.sha256(json.dumps(_exact(row)).encode()).hexdigest()


def _from_t0(items: list[tuple[float, Any]]) -> list[tuple[float, Any]]:
    """The messages, with the steady time of their arrival, from the first one with `t_ns` 0
    (module docstring: epoch 1)."""
    start = next((i for i, (_, m) in enumerate(items) if m.t_ns == 0), None)
    if start is None:
        raise RuntimeError("no message with t_ns 0 after the reset")
    return items[start:]


def _epoch1_start(items: list[tuple[float, Any]]) -> int:
    """The index of the first message with `t_ns` 0 after a message with `t_ns` > 0: the first
    message of epoch 1 of a realtime run (the gate resets after states of epoch 0 with t_ns >
    0; module docstring, gate `realtime`)."""
    moved = False
    for i, (_, m) in enumerate(items):
        if m.t_ns > 0:
            moved = True
        elif moved:
            return i
    raise RuntimeError("no message with t_ns 0 after a message with t_ns > 0")


def _first_by(messages: list[Any], key: Callable[[Any], int]) -> tuple[dict[int, Any], int]:
    """The first message of each key, and the count of copies."""
    first: dict[int, Any] = {}
    for m in messages:
        first.setdefault(key(m), m)
    return first, len(messages) - len(first)


def _windows(node_messages: list[tuple[int, str, dict[str, str]]]) -> list[dict[str, Any]]:
    """The window of each status of the node (level, message, values; in the order of arrival):
    the states after `last.state_seq` of the message before, up to its own (module docstring).
    When the sequence goes back (the first step of epoch 1), the window starts at -1."""
    windows = []
    previous = -1
    for level, message, values in node_messages:
        seq_text = values.get("last.state_seq", "")
        seq = int(seq_text) if seq_text else previous
        if seq < previous:  # the sequence went back: the first step of epoch 1
            previous = -1
        windows.append({"from_seq": previous, "to_seq": seq, "level": level,
                        "message": message, "values": values})
        previous = seq
    return windows


def _steps(window: dict[str, Any]) -> int:
    """The steps of the strategy in a window: the sum of its counts by source."""
    return sum(int(window["values"].get(f"steps.{s}", "0")) for s in SOURCES)


def _coverage(windows: list[dict[str, Any]], first_seq: int, last_seq: int, answers_span: int
              ) -> dict[str, Any]:
    """Do the windows of the node hold each step of the measured span? Three checks:

    - `bracket`: the window before the first window of the span ends before `first_seq`, and the
      last window of the span reaches `last_seq` or past it;
    - `chain_breaks`: from that window before the span to the last window of the span, the pairs
      of messages where the steps of the second window (the sum of `steps.<source>`) are not the
      change of `steps.total` (steps since the node started). A lost message of the node, or a
      step that `_stepped` of the node counted in `steps.total` but not in a window (its guard
      caught an exception), gives a break. The status has no message counter, so this is the
      only test of a lost message: a lost message in a window with no step is not seen (it
      holds no step, so no step is missing);
    - `overlap_steps`: the steps of the windows of the span minus the answers with status 0 of
      the span (the windows at the two ends also hold steps out of the span); below 0 is a
      fault.
    """
    index = [i for i, w in enumerate(windows) if w["to_seq"] >= first_seq
             and w["from_seq"] < last_seq]
    if not index:
        return {"windows": 0, "bracket": False, "chain_breaks": None, "steps_in_windows": 0,
                "answers_span": answers_span, "overlap_steps": None, "covered": False}
    first, last = index[0], index[-1]
    bracket = first > 0 and windows[first - 1]["to_seq"] < first_seq \
        and windows[last]["to_seq"] >= last_seq
    breaks = 0
    for before, after in zip(windows[max(first - 1, 0):last], windows[max(first, 1):last + 1],
                             strict=True):
        try:
            change = int(after["values"]["steps.total"]) - int(before["values"]["steps.total"])
        except (KeyError, ValueError):
            breaks += 1
            continue
        breaks += change != _steps(after)
    steps = sum(_steps(windows[i]) for i in index)
    overlap = steps - answers_span
    return {"windows": len(index), "bracket": bracket, "chain_breaks": breaks,
            "steps_in_windows": steps, "answers_span": answers_span, "overlap_steps": overlap,
            "covered": bracket and breaks == 0 and overlap >= 0}


def _node_items(windows: list[dict[str, Any]], first_seq: int, last_seq: int, setpoints: int,
                not_zero: int, answers_span: int, log_errors: int
                ) -> tuple[dict[str, Any], dict[str, Any]]:
    """Items 3 and 4 of design 8.3 from the windows of the node after the reset, the count of
    setpoints of epoch 1 (copies included) and of those with `status` not 0, the answers with
    status 0 of the span, and the count of ERROR lines in the log of the node (each run, also
    before the reset: a stricter count)."""
    in_span = [w for w in windows if w["to_seq"] >= first_seq and w["from_seq"] < last_seq]
    sampled = [w for w in windows if first_seq <= w["to_seq"] <= last_seq]
    in_epoch = [w for w in windows if w["from_seq"] < last_seq]
    coverage = _coverage(windows, first_seq, last_seq, answers_span)

    # Item 3: status 0, no refused state, no ERROR (a window at ERROR or an ERROR line of the
    # log: `_stepped` of the node logs an ERROR and does not set the window to ERROR).
    refused = sum(int(w["values"].get("states.refused", "0")) for w in in_epoch)
    errors = sum(w["level"] == ERROR for w in in_epoch)
    item3: dict[str, Any] = {"setpoints": setpoints, "setpoints_status_not_0": not_zero,
                             "states_refused": refused, "node_messages": len(in_epoch),
                             "node_messages_error": errors, "node_log_errors": log_errors}
    item3["verdict"] = ("pass" if setpoints and in_epoch and not_zero == 0 and refused == 0
                        and errors == 0 and log_errors == 0 else "fail")

    # Item 4: the observer ratios (the values to the local record only).
    axes = sorted({key.split(".", 1)[1] for w in windows for key in w["values"]
                   if key.startswith("ratio.")})
    at_limit = sorted({axis for w in sampled for axis in axes
                       if float(w["values"].get(f"ratio.{axis}", "nan")) >= RATIO_LIMIT})
    named = sorted({axis for w in in_span if w["level"] == WARN for axis in axes
                    if w["message"].startswith(f"the {axis} estimate is at")})
    # A window at ERROR, or at WARN for another reason, can hide a WARN of a ratio (the node
    # keeps one reason for each window, and ERROR before WARN).
    other_warn = sum(w["level"] == ERROR
                     or (w["level"] == WARN and not RATIO_WARN.match(w["message"]))
                     for w in in_span)
    not_finite = sum(math.isnan(float(w["values"].get(f"ratio.{axis}", "nan")))
                     for w in sampled for axis in axes)
    item4: dict[str, Any] = {"axes": axes, "samples": len(sampled),
                             "axes_at_limit": sorted(set(at_limit) | set(named)),
                             "windows_with_another_warn": other_warn,
                             "samples_with_no_ratio": not_finite, "coverage": coverage,
                             "node_log_errors": log_errors}
    if item4["axes_at_limit"]:
        item4["verdict"] = "fail"
    elif not axes or not sampled:
        item4["verdict"] = "fail"  # no ratio came: the item cannot be shown
    elif other_warn or not_finite or not coverage["covered"] or log_errors:
        item4["verdict"] = "undecided"
    else:
        item4["verdict"] = "pass"
    return item3, item4


def _ready(got: dict[str, list[tuple[float, Any]]], status_name: str) -> bool:
    """True when a status `status_name` with the message "ready" arrived on `/diagnostics`."""
    return any(st.name == status_name and st.message == "ready"
               for _, array in got["/diagnostics"] for st in array.status)


@contextmanager
def controller_up(a: argparse.Namespace, probe: Probe, node_log: Path, facts: dict[str, Any]
                  ) -> Iterator[tuple[subprocess.Popen[bytes], dict[str, Any]]]:
    """Steps 3 to 5 of the module docstring: the setpoint, the node (`node_command`), "ready",
    the log line of the setpoint. `probe` must keep `/diagnostics`. Gives
    the node process and `info` (`fcs_sandbox2`, `environment`, `setpoint_taken`,
    `ready_after_s`: from the start of the node to "ready" at the probe; `started`: the steady
    time of the start of the node). The node stops at the end (`adapter`)."""
    from hs_interfaces.msg import TrackingSetpoint
    from rclpy.qos import DurabilityPolicy, QoSProfile, ReliabilityPolicy

    status_name = VESSELS[a.vessel].status_name
    if status_name is None:
        raise ValueError(f"the vessel {a.vessel} has no contract node")
    env, names, command = _node_environment(a, facts, node_log)
    publisher = probe.node.create_publisher(  # it stays for the whole run (module docstring)
        TrackingSetpoint, "/fcs/controller/setpoint",
        QoSProfile(depth=1, reliability=ReliabilityPolicy.RELIABLE,
                   durability=DurabilityPolicy.TRANSIENT_LOCAL))
    # The turn rate 0: the trim of the run file is straight flight (`hs.STRAIGHT`), which has no
    # yaw rate key (decision of the owner 2026-12-17: turn rate 0).
    wanted = {"height": facts["height_m"], "speed": facts["surge_ms"], "turn_rate": 0.0}
    publisher.publish(TrackingSetpoint(height_m=wanted["height"],
                                       turn_rate_rads=wanted["turn_rate"],
                                       surge_ms=wanted["speed"]))
    started = time.monotonic()
    try:
        with adapter(node_log, a.fcs, env, command) as node:
            ready_s = probe.spin_until(
                _guarded(lambda: _ready(probe.got, status_name), node, node_log),
                READY_LIMIT_S, f"'{status_name}' ready")
            probe.spin_until(_guarded(lambda: _taken(node_log) is not None, node, node_log),
                             SERVICE_WAIT_S, "the log line of the setpoint of the node")
            taken = _taken(node_log)
            if taken != wanted:
                raise RuntimeError(f"the node took the setpoint {taken}, not {wanted}")
            yield node, {"fcs_sandbox2": str(a.fcs), "environment": names,
                         "setpoint_taken": taken, "ready_after_s": ready_s, "started": started}
    finally:
        probe.node.destroy_publisher(publisher)


def gate_first_loop(a: argparse.Namespace) -> dict[str, Any]:
    from diagnostic_msgs.msg import DiagnosticArray
    from hs_interfaces.msg import ActuatorCommand, PlantTruth
    from product_interfaces.msg import MpcSetpoint, MpcState
    from rclpy.qos import QoSProfile, ReliabilityPolicy

    facts = _facts(a.run)
    _origin_only(facts)
    dt_s, period_s = facts["dt_s"], facts["period_s"]
    period_steps = round(period_s / dt_s)
    total_s = a.settle + a.seconds
    steps = round(total_s / dt_s)
    first_seq, last_seq = round(a.settle / period_s), round(total_s / period_s)
    node_log = a.folder / f"first_loop_{a.label}.node.log"
    launch_log = a.folder / f"first_loop_{a.label}.launch.log"

    deep = QoSProfile(depth=DEEP_DEPTH, reliability=ReliabilityPolicy.RELIABLE)
    probe = Probe({"/fcs/plant/truth": (PlantTruth, deep), "/fcs/mpc/state": (MpcState, deep),
                   "/fcs/mpc/setpoint": (MpcSetpoint, deep),
                   "/fcs/actuators/command": (ActuatorCommand, deep),
                   "/diagnostics": (DiagnosticArray, deep)})
    got = probe.got
    truths = got["/fcs/plant/truth"]

    def at(epoch: int, step: int) -> bool:  # the last truth only: they arrive in order
        return bool(truths) and truths[-1][1].epoch == epoch and truths[-1][1].step >= step

    try:
        with (controller_up(a, probe, node_log, facts) as (node, info),
              launched(launch_log, *launch_arguments("contract", a.run, "lockstep")
                       ) as process):
            first_step_s = probe.spin_until(
                _guarded(lambda: at(0, period_steps + 1), node, node_log), START_LIMIT_S,
                f"a step of epoch 0 after step {period_steps}", process, launch_log)
            epoch0 = {"truth_step": int(truths[-1][1].step),
                      "setpoints": len(got["/fcs/mpc/setpoint"]),
                      "last_state_t_ns": int(got["/fcs/mpc/state"][-1][1].t_ns)}
            probe.reset()
            marks = {topic: len(items) for topic, items in got.items()}
            probe.spin_until(_guarded(lambda: at(1, 1), node, node_log),
                             2 * SERVICE_WAIT_S, "step 1 of epoch 1", process, launch_log)
            # No source: ten times the sim time and one minute (as `loop_gate`).
            wall_s = probe.spin_until(_guarded(lambda: at(1, steps), node, node_log),
                                      total_s * 10 + 60, f"{steps} steps of epoch 1",
                                      process, launch_log)
            end = time.monotonic() + 2.0  # the messages of the last steps (no source)
            while time.monotonic() < end:
                probe.executor.spin_once(timeout_sec=0.01)
            processes = _processes()
        gate_wall_s = time.monotonic() - info["started"]
    finally:
        probe.close()

    log_errors, log_warnings = _log_counts(node_log)
    result = _first_loop_result(a, facts, got, marks, steps, period_steps, first_seq, last_seq,
                                log_errors)
    result.update({
        "fcs_sandbox2": info["fcs_sandbox2"], "environment": info["environment"],
        "setpoint_taken": info["setpoint_taken"], "ready_after_s": info["ready_after_s"],
        "first_step_after_s": first_step_s,
        "wall_s_from_step1": wall_s, "gate_wall_s": gate_wall_s, "epoch0": epoch0,
        **processes,
    })
    result["node_log_errors"], result["node_log_warnings"] = log_errors, log_warnings
    return result


def _log_counts(log: Path) -> tuple[int, int]:
    """The count of ERROR lines and of WARN lines of the ROS log in the log of the node."""
    lines = log.read_text().splitlines()
    return sum("[ERROR]" in line for line in lines), sum("[WARN]" in line for line in lines)


def _truth_row(step: int, m: Any) -> list[Any]:
    """The fields of one `PlantTruth` as a row of `series["truth"]` (the digest is of this
    row)."""
    return [step, [float(v) for v in m.position_ned_m], [float(v) for v in m.quaternion_wxyz],
            [float(v) for v in m.velocity_body_ms], [float(v) for v in m.rate_body_rads],
            [float(v) for v in m.command_values], m.stamp.sec * 10**9 + m.stamp.nanosec,
            int(m.epoch), int(m.command_active), list(m.command_names)]


def _first_loop_result(a: argparse.Namespace, facts: dict[str, Any],
                       got: dict[str, list[tuple[float, Any]]], marks: dict[str, int],
                       steps: int, period_steps: int, first_seq: int, last_seq: int,
                       log_errors: int) -> dict[str, Any]:
    dt_s, period_s = facts["dt_s"], facts["period_s"]
    period_ns = round(period_s * 1e9)
    total_ns = round((a.settle + a.seconds) * 1e9)

    # --- epoch 1: the true states, the states, the setpoints, the commands --------------------
    truth_arrivals: dict[int, float] = {}
    epoch_truths = []
    for arrival, m in got["/fcs/plant/truth"][marks["/fcs/plant/truth"]:]:
        if m.epoch == 1 and m.step <= steps:
            truth_arrivals.setdefault(int(m.step), arrival)
            epoch_truths.append(m)
    truth_by_step, truth_copies = _first_by(epoch_truths, lambda m: int(m.step))
    missing_truth = [s for s in range(steps + 1) if s not in truth_by_step]
    states_all = [m for _, m in _from_t0(got["/fcs/mpc/state"][marks["/fcs/mpc/state"]:])
                  if m.t_ns <= total_ns]
    state_by_seq, state_copies = _first_by(states_all, lambda m: round(m.t_ns / period_ns))
    setpoints_all = [m for _, m in _from_t0(got["/fcs/mpc/setpoint"]
                                            [marks["/fcs/mpc/setpoint"]:])
                     if m.t_ns <= total_ns]
    setpoint_by_seq, setpoint_copies = _first_by(setpoints_all, lambda m: int(m.state_seq))
    commands = [m for _, m in got["/fcs/actuators/command"][marks["/fcs/actuators/command"]:]
                if m.epoch == 1 and round((m.stamp.sec + m.stamp.nanosec / 1e9) / dt_s) <= steps]
    after = [array for _, array in got["/diagnostics"][marks["/diagnostics"]:]]
    modes = [(int(_values(st)["step"]), st.message) for array in after for st in array.status
             if st.name == MODE_NAME and _values(st).get("epoch") == "1"]
    status_name = VESSELS[a.vessel].status_name
    node_messages = [(_level(st), st.message, _values(st)) for array in after
                     for st in array.status if st.name == status_name]

    # --- item 1: height and pitch in the measured span ----------------------------------------
    span = [state_by_seq[s] for s in range(first_seq, last_seq + 1) if s in state_by_seq]
    span_missing = (last_seq - first_seq + 1) - len(span)
    heights = [_state_height(m, facts) for m in span]
    pitches = [math.degrees(_pitch_rad(m.x[3:7])) for m in span]
    pitch_mean = sum(pitches) / len(pitches) if pitches else math.nan
    height_off = max((abs(h - facts["height_m"]) for h in heights), default=math.nan)
    pitch_off = max((abs(p - pitch_mean) for p in pitches), default=math.nan)
    item1: dict[str, Any] = {
        "states": len(span), "states_missing": span_missing,
        "height_min_m": min(heights, default=math.nan),
        "height_max_m": max(heights, default=math.nan),
        "height_largest_offset_m": height_off, "band_m": BAND_M,
        "pitch_mean_deg": pitch_mean, "pitch_min_deg": min(pitches, default=math.nan),
        "pitch_max_deg": max(pitches, default=math.nan),
        "pitch_largest_offset_deg": pitch_off, "pitch_band_deg": PITCH_BAND_DEG,
        "first_out_of_band_s": next((round(m.t_ns / 1e9, 6) for m, h in zip(span, heights,
                                                                             strict=True)
                                     if abs(h - facts["height_m"]) > BAND_M), None),
    }
    item1["verdict"] = ("pass" if span_missing == 0 and span and height_off <= BAND_M
                        and pitch_off <= PITCH_BAND_DEG else "fail")

    # --- item 2: the stand-in leaves the fallback at the 5th answer --------------------------
    fallback_values = list(commands[0].values) if commands else []
    used = next((i for i, m in enumerate(commands) if list(m.values) != fallback_values), None)
    expected_step = (facts["recover_count"] - 1) * period_steps
    first_used_step = int(commands[used].answers_step) if used is not None else None
    back = (sum(list(m.values) == fallback_values for m in commands[used:])
            if used is not None else None)
    first_mode = next((i for i, (_, msg) in enumerate(modes) if msg.startswith("setpoints used")),
                      None)
    modes_back = (sum(not msg.startswith("setpoints used") for _, msg in modes[first_mode:])
                  if first_mode is not None else None)
    item2: dict[str, Any] = {
        "commands": len(commands), "fallback_commands_before": used,
        "first_used_answers_step": first_used_step, "expected_answers_step": expected_step,
        "fallback_commands_after": back, "mode_messages_after_first_used": (
            len(modes) - first_mode if first_mode is not None else None),
        "mode_messages_back_to_fallback": modes_back, "modes": _changes(modes),
    }
    item2["verdict"] = ("pass" if first_used_step == expected_step and back == 0
                        and modes_back == 0 else "fail")

    windows = _windows(node_messages)
    in_span = [w for w in windows if w["to_seq"] >= first_seq and w["from_seq"] < last_seq]
    in_epoch = [w for w in windows if w["from_seq"] < last_seq]

    def sources(group: list[dict[str, Any]]) -> dict[str, int]:
        return {s: sum(int(w["values"].get(f"steps.{s}", "0")) for w in group) for s in SOURCES}

    # --- items 3 and 4: the setpoints and the windows of the node ----------------------------
    answers_span = sum(int(m.status) == 0 for seq, m in setpoint_by_seq.items()
                       if first_seq <= seq <= last_seq)
    item3, item4 = _node_items(windows, first_seq, last_seq, len(setpoints_all),
                               sum(int(m.status) != 0 for m in setpoints_all), answers_span,
                               log_errors)

    # --- item 5: the agreement test --------------------------------------------------------
    item5: dict[str, Any] = {"agreement": a.agreement, "verdict": "pass" if a.agreement else "fail"}

    # --- recorded values -------------------------------------------------------------------
    solve_us = [int(m.solve_time_us) for m in setpoint_by_seq.values() if int(m.status) == 0]
    solve_span = [int(setpoint_by_seq[s].solve_time_us) for s in range(first_seq, last_seq + 1)
                  if s in setpoint_by_seq and int(setpoint_by_seq[s].status) == 0]
    answered = sum(int(m.status) == 0 for m in setpoint_by_seq.values())
    summary = []
    for lo in range(0, round(a.settle + a.seconds), round(SUMMARY_S)):
        rows = [m for seq, m in sorted(state_by_seq.items())
                if lo <= seq * period_s < lo + SUMMARY_S]
        hs_ = [_state_height(m, facts) for m in rows]
        ps_ = [math.degrees(_pitch_rad(m.x[3:7])) for m in rows]
        if rows:
            summary.append({"from_s": lo, "to_s": lo + SUMMARY_S, "states": len(rows),
                            "height_m": [min(hs_), max(hs_), sum(hs_) / len(hs_)],
                            "pitch_deg": [min(ps_), max(ps_), sum(ps_) / len(ps_)]})
    sim_s = (steps - 1) * dt_s
    walls = (truth_arrivals[steps] - truth_arrivals[1]
             if 1 in truth_arrivals and steps in truth_arrivals else math.nan)

    series = {
        "state": [[seq, int(m.t_ns), int(m.n_x), [float(v) for v in m.x]]
                  for seq, m in sorted(state_by_seq.items())],
        "setpoint": [[seq, int(m.status), int(m.solve_time_us), [float(v) for v in m.u],
                      int(m.t_ns), int(m.n_u)]
                     for seq, m in sorted(setpoint_by_seq.items())],
        "truth": [_truth_row(s, m) for s, m in sorted(truth_by_step.items())],
    }
    # `solve_time_us` (index 2) is wall time: out of the digest of a setpoint.
    digests = {"truth": [_digest(row) for row in series["truth"]],
               "setpoint": [_digest([*row[:2], *row[3:]]) for row in series["setpoint"]]}

    return {
        "vessel": a.vessel,
        "run": str(a.run), "label": a.label, "settle_s": a.settle, "seconds": a.seconds,
        "dt_s": dt_s, "period_s": period_s, "steps": steps,
        "measured_seqs": [first_seq, last_seq],
        "controller_point_m": facts["controller_point_m"],
        "origin_height_m": facts["origin_height_m"],
        "setpoint": {"height_m": facts["height_m"], "turn_rate_rads": 0.0,
                     "surge_ms": facts["surge_ms"]},
        "trim": {"pitch_deg": math.degrees(facts["pitch_rad"]), "speed_ms": facts["speed_ms"]},
        "items": {"1": item1, "2": item2, "3": item3, "4": item4, "5": item5},
        "holds": all(item["verdict"] == "pass" for item in (item1, item2, item3, item4, item5)),
        "sources_span": sources(in_span), "sources_epoch1": sources(in_epoch),
        # The steps by source of epoch 1 against the answers with status 0 of epoch 1: the
        # first window after the reset can hold steps of epoch 0, the last window steps after
        # the end (both stated).
        "answers_status0_epoch1": answered,
        "solve_time_us_max_epoch1": max(solve_us, default=None),
        "solve_time_us_max_span": max(solve_span, default=None),
        "solve_time_us_max_windows": max((int(w["values"].get("solve_time_us.max", "0"))
                                          for w in in_epoch), default=None),
        "wall_s_per_sim_s": walls / sim_s if sim_s > 0 else math.nan,
        "summary_5s": summary,
        "copies": {"truth": truth_copies, "state": state_copies, "setpoint": setpoint_copies},
        "missing_truth_steps": missing_truth[:20],
        "levels_in_span": {str(level): sum(w["level"] == level for w in in_span)
                           for level in (0, WARN, ERROR)},
        "model_values": {  # values of the reduced model: local record only (design 7)
            "windows": windows,
        },
        "series": series,
        "digests": digests,
    }


def _machine() -> dict[str, Any]:
    """The load of the machine: the load averages of 1, 5 and 15 min, the count of CPUs, the
    free GPU memory (the machine is shared: the realtime numbers depend on its load)."""
    free = subprocess.run(["nvidia-smi", "--query-gpu=memory.free", "--format=csv,noheader"],
                          check=False, capture_output=True, text=True).stdout.strip()
    return {"load_average": list(os.getloadavg()), "cpus": os.cpu_count(), "gpu_free": free}


def _role(argv: list[bytes], ppid: int, pgrp: int, launch: int, node: int) -> str | None:
    """The role of a process in the loop, or None: the gate, its router, a process of the group
    of `ros2 launch` (the plant, the stand-in) or of the group of the node."""
    if not argv or not argv[0]:
        return None
    if ppid == os.getpid() and argv[0].endswith(b"rmw_zenohd"):
        return "router"
    names = {b"/lib/hs_plant/plant": "plant", b"/lib/hs_plant/standin": "stand-in",
             str(RAISE_ENTRY).encode(): "controller"}
    for vessel in VESSELS.values():
        for script in (vessel.contract_script, vessel.direct_script):
            if script is not None:
                names[f"/lib/fcs_controller_node/{script}".encode()] = "controller"
    for arg in argv[:2]:
        for tail, role in names.items():
            if arg.endswith(tail):
                return role
    tool = Path((argv[1] if len(argv) > 1 and argv[1] else argv[0]).decode()).name
    if pgrp == launch:
        return f"launch group: {tool}"
    if pgrp == node:
        return f"node group: {tool}"
    return None


def _cpu(launch: int, node: int) -> dict[str, dict[str, Any]]:
    """The CPU time (user + system, s; `/proc/<pid>/stat` fields 14 and 15) of each process of
    the loop (`_role`), by pid, and the steady time of the read."""
    tick = os.sysconf("SC_CLK_TCK")
    out: dict[str, dict[str, Any]] = {}
    for entry in Path("/proc").iterdir():
        if not entry.name.isdigit():
            continue
        try:
            stat = (entry / "stat").read_text()
            argv = (entry / "cmdline").read_bytes().split(b"\0")
        except OSError:
            continue
        fields = stat[stat.rindex(")") + 2:].split()  # from field 3, the state
        ppid, pgrp = int(fields[1]), int(fields[2])
        role = "gate" if int(entry.name) == os.getpid() else _role(argv, ppid, pgrp, launch, node)
        if role is not None:
            out[entry.name] = {"role": role, "cpu_s": (int(fields[11]) + int(fields[12])) / tick,
                               "at": time.monotonic()}
    return out


def _cpu_use(before: dict[str, dict[str, Any]], after: dict[str, dict[str, Any]]
             ) -> dict[str, dict[str, Any]]:
    """The CPU use of each process that lives at the two reads: the CPU seconds between them,
    and that time over the wall time (1.0 = one CPU all the time), by role (pid in the key when
    two processes have one role)."""
    rows: dict[str, dict[str, Any]] = {}
    for pid, b in before.items():
        if pid not in after:
            continue
        wall = after[pid]["at"] - b["at"]
        cpu = after[pid]["cpu_s"] - b["cpu_s"]
        key = b["role"] if b["role"] not in rows else f"{b['role']} ({pid})"
        rows[key] = {"pid": int(pid), "cpu_s": cpu, "wall_s": wall,
                     "cpus_used": cpu / wall if wall > 0 else math.nan}
    return rows


def _stats(values: list[float]) -> list[float]:
    """Min, max, mean (NaN with no value)."""
    if not values:
        return [math.nan] * 3
    return [min(values), max(values), sum(values) / len(values)]


def _median(values: list[float]) -> float:
    ordered = sorted(values)
    n = len(ordered)
    if not n:
        return math.nan
    return ordered[n // 2] if n % 2 else (ordered[n // 2 - 1] + ordered[n // 2]) / 2


def _plain(message: Any) -> Any:
    """A message of the probe as JSON data: a dict of its fields (for each ROS message), a list
    for a sequence, the value else."""
    if hasattr(message, "get_fields_and_field_types"):
        return {name: _plain(getattr(message, name))
                for name in message.get_fields_and_field_types()}
    if message is None or isinstance(message, str | int | float | bool):
        return message
    if isinstance(message, bytes):
        return message[0] if len(message) == 1 else list(message)
    if getattr(message, "ndim", None) == 0:  # a numpy scalar
        return message.item()
    return [_plain(v) for v in message]  # a list, a numpy array, an `array.array`


def _object(data: Any) -> Any:
    """The JSON data of `_plain` as objects with the field names as attributes."""
    if isinstance(data, dict):
        return SimpleNamespace(**{k: _object(v) for k, v in data.items()})
    if isinstance(data, list):
        return [_object(v) for v in data]
    return data


def gate_realtime(a: argparse.Namespace) -> dict[str, Any]:
    """Gates a and b of design 9 (module docstring, gate `realtime`)."""
    from diagnostic_msgs.msg import DiagnosticArray
    from hs_interfaces.msg import PlantTruth, SeaTable
    from product_interfaces.msg import MpcSetpoint, MpcState
    from rclpy.qos import DurabilityPolicy, QoSProfile, ReliabilityPolicy

    machine_before = _machine()
    facts = _facts(a.run)
    _origin_only(facts)
    period_steps = round(facts["period_s"] / facts["dt_s"])
    path = run_file(a.folder, f"run_{a.label}", a.run, sea=a.sea)
    node_log = a.folder / f"realtime_{a.label}.node.log"
    launch_log = a.folder / f"realtime_{a.label}.launch.log"
    deep = QoSProfile(depth=DEPTH, reliability=ReliabilityPolicy.RELIABLE)
    probe = Probe({"/diagnostics": (DiagnosticArray, deep), "/fcs/mpc/state": (MpcState, deep),
                   "/fcs/mpc/setpoint": (MpcSetpoint, deep)})
    got = probe.got
    seas_pub = probe.node.create_publisher(
        SeaTable, "/fcs/sea", QoSProfile(depth=1, reliability=ReliabilityPolicy.RELIABLE,
                                         durability=DurabilityPolicy.TRANSIENT_LOCAL))
    fade = sea_message(SimpleNamespace(**{k: np.asarray(v)
                                          for k, v in facts["fade_sea"].items()}))
    run: dict[str, Any] = {"change_wall": None, "reset_at": math.nan, "ended_by": "sim time"}
    try:
        with (controller_up(a, probe, node_log, facts) as (node, info),
              launched(launch_log, *launch_arguments("contract", path, "realtime",
                                                       "realtime_factor:=1.0")) as process):
            # A step of epoch 0 after the second controller instant before the reset (module
            # docstring, gate `realtime`): the first step of the plant process is out of the
            # measured epoch, the state at t_ns 0 of epoch 1 is a new start for the node, and
            # epoch 0 has states with t_ns > 0 (`_epoch1_start`).
            last: list[Any] = [None]

            def on_truth(message: Any) -> None:
                last[0] = message

            truths = probe.node.create_subscription(  # depth 10: one true state is enough
                PlantTruth, "/fcs/plant/truth", on_truth, 10)
            first_step_s = probe.spin_until(
                _guarded(lambda: last[0] is not None and last[0].epoch == 0
                         and last[0].step > 2 * period_steps, node, node_log),
                START_LIMIT_S, f"a step of epoch 0 after step {2 * period_steps}", process,
                launch_log)
            probe.node.destroy_subscription(truths)
            # The counts of messages at the reset, for information only: the executor runs one
            # callback at a time, so messages of epoch 0 can come after them (measured).
            marks = {topic: len(items) for topic, items in got.items()}
            probe.reset()
            reset_index = len(got["/diagnostics"])  # as `loop_gate.gate_realtime`
            run["reset_at"] = time.monotonic()
            cpu_before = _cpu(process.pid, node.pid)
            seen = [reset_index, 0.0, time.monotonic()]  # index, sim time, steady time of it

            def done() -> bool:
                # Only the new messages of `/diagnostics`: the sim time of the timing status of
                # the plant, and a fault of the plant (an ERROR status: the plant stops).
                arrays = got["/diagnostics"]
                for _, array in arrays[seen[0]:]:
                    for st in array.status:
                        if st.name.startswith("hs_plant: ") and _level(st) == ERROR:
                            run["ended_by"] = f"plant fault: {st.name}"
                        if st.name == "hs_plant: timing" and _seconds(array.header.stamp) > seen[1]:
                            seen[1], seen[2] = _seconds(array.header.stamp), time.monotonic()
                seen[0] = len(arrays)
                if (a.change_at is not None and run["change_wall"] is None
                        and seen[1] >= a.change_at):
                    seas_pub.publish(fade)
                    run["change_wall"] = time.monotonic()
                if time.monotonic() - seen[2] > STALL_S:
                    run["ended_by"] = f"no new sim time in {STALL_S} s"
                return seen[1] >= a.seconds or run["ended_by"] != "sim time"

            try:
                # No source: four times the sim time and one minute (as `loop_gate`).
                wall_s = probe.spin_until(_guarded(done, node, node_log), a.seconds * 4 + 60,
                                          f"{a.seconds} s of sim time", process, launch_log)
            except RuntimeError as error:  # the node or the launch stopped, or no end
                run["ended_by"] = f"error: {str(error).splitlines()[0]}"
                wall_s = time.monotonic() - run["reset_at"]
            end_index = len(got["/diagnostics"])  # the plant timing to the end of the wait
            cpu_after = _cpu(process.pid, node.pid)
            end = time.monotonic() + 1.0  # the answers of the last states (no source)
            while time.monotonic() < end:
                probe.executor.spin_once(timeout_sec=0.01)
            processes = _processes()
        gate_wall_s = time.monotonic() - info["started"]
    finally:
        probe.close()
    log_errors, log_warnings = _log_counts(node_log)
    # The raw messages first, so that a fault of the analysis loses no run (`realtime-again`).
    raw = {"args": {"vessel": a.vessel, "label": a.label, "run": str(a.run),
                    "seconds": a.seconds, "settle": a.settle, "sea": a.sea,
                    "change_at": a.change_at},
           "facts": facts, "marks": marks, "reset_index": reset_index, "end_index": end_index,
           "first_step_s": first_step_s, "wall_s": wall_s, "gpu": processes["gpu"],
           "log_errors": log_errors, "ended_by": run["ended_by"],
           "got": {topic: [[t, _plain(m)] for t, m in items] for topic, items in got.items()}}
    (a.folder / f"realtime_{a.label}.raw.json").write_text(json.dumps(raw))
    probe.got = {topic: [(t, _object(m)) for t, m in items]
                 for topic, items in raw["got"].items()}
    result = _contract_realtime_result(a, facts, probe, reset_index, end_index, first_step_s,
                                       wall_s, processes["gpu"], log_errors, run["ended_by"])
    result.update({
        "fcs_sandbox2": info["fcs_sandbox2"], "environment": info["environment"],
        "setpoint_taken": info["setpoint_taken"], "ready_after_s": info["ready_after_s"],
        "gate_wall_s": gate_wall_s, "node_log_errors": log_errors,
        "node_log_warnings": log_warnings, "cpu": _cpu_use(cpu_before, cpu_after),
        "machine_before": machine_before, "machine_after": _machine(),
        "fade_published_after_reset_wall_s": None if run["change_wall"] is None
        else run["change_wall"] - run["reset_at"],
        "processes": processes["processes"],
    })
    return result


def _vessel_of_raw(raw: dict[str, Any], given: str) -> str:
    """The vessel of a raw file: its own, which must be `given` (`--vessel`); `given` for a raw
    file from before the vessels (no key `vessel`: the SiFly files)."""
    vessel = raw["args"].get("vessel", given)
    if vessel != given:
        raise ValueError(f"the raw file is of the vessel {vessel}, not of --vessel {given}")
    return vessel


def gate_realtime_again(a: argparse.Namespace) -> dict[str, Any]:
    """The analysis of `realtime` again from its raw file (`realtime_<label>.raw.json`), with no
    flight; the CPU, the machine and the environment are not in the raw file. A raw file of
    9d743c33 has no `ended_by`: then the end is "sim time" when the plant time of the kept
    timing statuses reached `--seconds`, else "unknown" (each with the words "older raw file").
    A raw file from before the vessels (9fd4399c or older) has no vessel, no controller point
    and no sets: the vessel is `--vessel`, the point is the body origin (the SiFly), the origin
    height is the trim height, and there is no set."""
    raw = json.loads(a.results[0].read_text())
    raw["args"]["vessel"] = _vessel_of_raw(raw, a.vessel)
    raw["facts"].setdefault("controller_point_m", [0.0, 0.0, 0.0])
    raw["facts"].setdefault("origin_height_m", raw["facts"]["height_m"])
    args = argparse.Namespace(**{**raw["args"], "run": Path(raw["args"]["run"])})
    probe = Probe.__new__(Probe)  # no ROS node: the analysis reads `got` only
    probe.got = {topic: [(t, _object(m)) for t, m in items] for topic, items in raw["got"].items()}
    if raw["args"].get("loop") == "direct":
        return _direct_realtime_result(args, raw, probe)
    ended_by = raw.get("ended_by")
    if ended_by is None:
        reached = plant_time(probe.got["/diagnostics"][raw["reset_index"]:raw["end_index"]])
        ended_by = ("sim time (older raw file: the plant time reached --seconds)"
                    if reached >= args.seconds else "unknown (older raw file)")
    return _contract_realtime_result(args, raw["facts"], probe, raw["reset_index"],
                                     raw["end_index"], raw["first_step_s"], raw["wall_s"],
                                     raw["gpu"], raw["log_errors"], ended_by)


def in_flight_of(ended_by: str, touch_s: float | None, missing: list[int], faults: list[str]
                 ) -> bool | str:
    """False on a touch of the water; True only for a whole epoch (the wait ended on sim time,
    no state missing, no fault of the plant); else "unknown" (the truth stopped early)."""
    if touch_s is not None:
        return False
    if ended_by.startswith("sim time") and not missing and not faults:
        return True
    return "unknown"


def _contract_realtime_result(a: argparse.Namespace, facts: dict[str, Any], probe: Probe,
                              reset_index: int, end_index: int, first_step_s: float,
                              wall_s: float, gpu: str, log_errors: int, ended_by: str
                              ) -> dict[str, Any]:
    got = probe.got
    period_s = facts["period_s"]
    period_ns = round(period_s * 1e9)
    stale_s = facts["stale_periods"] * period_s
    state_start = _epoch1_start(got["/fcs/mpc/state"])
    states = [(t, m) for t, m in got["/fcs/mpc/state"][state_start:]
              if m.t_ns <= round(a.seconds * 1e9)]
    first_state: dict[int, tuple[float, Any]] = {}
    for t, m in states:
        first_state.setdefault(round(m.t_ns / period_ns), (t, m))
    # The craft touches the water: the body origin at or below the calm water level (the truth;
    # the state has the down position x[2] of the body origin).
    touch_s = next((m.t_ns / 1e9 for _, (_, m) in sorted(first_state.items())
                    if -float(m.x[2]) <= 0.0), None)
    # The plant timing to the end of the wait (as `loop_gate.gate_realtime`); the node and the
    # stand-in from all messages after the reset.
    timing_probe = Probe.__new__(Probe)  # no ROS node: `_realtime_result` reads `got` only
    timing_probe.got = {**got, "/diagnostics": got["/diagnostics"][:end_index]}
    timing_end = plant_time(got["/diagnostics"][reset_index:end_index])
    base_s = next((_seconds(array.header.stamp) for _, array in
                   got["/diagnostics"][reset_index:end_index]
                   if any(st.name == "hs_plant: timing" for st in array.status)), math.nan)
    windows: dict[str, tuple[float, float]] = {}
    if touch_s is not None:
        windows["in_flight"] = (0.0, touch_s)
        if touch_s < timing_end:
            windows["not_in_flight"] = (touch_s, timing_end)
    if a.change_at is not None and a.change_at + FADE_S < timing_end:
        windows["after_fade_to_end"] = (a.change_at + FADE_S, timing_end)
    base = _realtime_result(
        argparse.Namespace(label=a.label, period=period_s, sea=a.sea, change_at=a.change_at),
        timing_probe, reset_index, state_start, first_step_s, wall_s, gpu,
        trim_down_m=-facts["height_m"], windows=windows)

    # The answers of the controller: the arrival at the probe of the first setpoint of each
    # state minus that of the state (the time of the two topics through the router is in it).
    setpoints = [(t, m) for t, m in got["/fcs/mpc/setpoint"][_epoch1_start(
        got["/fcs/mpc/setpoint"]):] if m.t_ns <= round(a.seconds * 1e9)]
    first_setpoint: dict[int, tuple[float, Any]] = {}
    for t, m in setpoints:
        first_setpoint.setdefault(int(m.state_seq), (t, m))
    answers = {seq: (first_setpoint[seq][0] - first_state[seq][0]) * 1e3
               for seq in first_state if seq in first_setpoint}
    unanswered = sorted(seq for seq in first_state if seq not in first_setpoint)
    # The intervals between two fresh answers at the probe (a setpoint of a newer state than
    # each one before it): the stand-in goes to the fallback after more than the stale limit
    # with no fresh setpoint (by its sim time; at factor 1 about the wall time).
    fresh: list[tuple[float, int]] = []
    newest = -1
    for t, m in setpoints:
        if int(m.state_seq) > newest:
            newest = int(m.state_seq)
            fresh.append((t, newest))
    gaps = [((t2 - t1) * 1e3, s2) for (t1, _), (t2, s2) in itertools.pairwise(fresh)]
    largest_answer = max(answers.items(), key=lambda kv: kv[1], default=(None, math.nan))
    # State 0 apart: its answer is the start of the strategy (the stand-in is in the fallback),
    # and the gate can run its callback late after the reset (a backlog of the gate).
    later = {seq: v for seq, v in answers.items() if seq > 0}
    largest_later = max(later.items(), key=lambda kv: kv[1], default=(None, math.nan))
    largest_gap = max(gaps, default=(math.nan, None))
    # After the stand-in can leave the fallback (the answers after the `RECOVER_COUNT`-th).
    recovered = [g for g in gaps if g[1] is not None and g[1] > facts["recover_count"]]
    largest_recovered = max(recovered, default=(math.nan, None))
    solve = {seq: int(m.solve_time_us) for seq, (_, m) in first_setpoint.items()
             if int(m.status) == 0}
    largest_solve = max(solve.items(), key=lambda kv: kv[1], default=(None, None))
    largest_solve_later = max(((k, v) for k, v in solve.items() if k > 0),
                              key=lambda kv: kv[1], default=(None, None))

    # The stand-in: each return to the fallback after the first "setpoints used".
    modes = base["stand_in_modes"]
    first_used = next((i for i, (_, msg) in enumerate(modes) if msg.startswith("setpoints used")),
                      None)
    fallbacks = ([step for step, msg in modes[first_used:] if msg.startswith("fallback")]
                 if first_used is not None else None)

    # The health of the plant: each status of a health kind (not the notes and not "timing").
    health: dict[str, dict[str, Any]] = {}
    for _, array in got["/diagnostics"][reset_index:end_index]:
        for st in array.status:
            if (st.name.startswith("hs_plant: ")
                    and st.name not in ("hs_plant: notes", "hs_plant: timing")):
                row = health.setdefault(f"{st.name} [{_level(st)}] {st.message}", {
                    "first_s": round(_seconds(array.header.stamp), 3), "messages": 0,
                    "level": _level(st)})
                row["messages"] += 1

    # The node: its windows after the reset, items 3 and 4 of design 8.3 over the span from
    # `--settle` to the end (the verdict only in the record; the ratios are model values).
    status_name = VESSELS[a.vessel].status_name
    node_messages = [(_level(st), st.message, _values(st))
                     for _, array in got["/diagnostics"][reset_index:]
                     for st in array.status if st.name == status_name]
    node_windows = _windows(node_messages)
    first_seq, last_seq = round(a.settle / period_s), round(a.seconds / period_s)
    answers_span = sum(int(m.status) == 0 for seq, (_, m) in first_setpoint.items()
                       if first_seq <= seq <= last_seq)
    item3, item4 = _node_items(node_windows, first_seq, last_seq, len(setpoints),
                               sum(int(m.status) != 0 for _, m in setpoints), answers_span,
                               log_errors)
    in_epoch = [w for w in node_windows if w["from_seq"] < last_seq]

    def heights_pitches(lo: float, hi: float) -> dict[str, Any]:
        rows = [m for seq, (_, m) in sorted(first_state.items()) if lo <= seq * period_s <= hi]
        return {"from_s": lo, "to_s": hi, "states": len(rows),
                "height_m": _stats([_state_height(m, facts) for m in rows]),
                "pitch_deg": _stats([math.degrees(_pitch_rad(m.x[3:7])) for m in rows])}

    held = base.get("in_band_until_s") is None and touch_s is None
    missing = [seq for seq in range(round(a.seconds / period_s) + 1) if seq not in first_state]
    faults = sorted({key for key, row in health.items() if row["level"] == ERROR})
    in_flight = in_flight_of(ended_by, touch_s, missing, faults)
    return {
        **base,
        "vessel": a.vessel, "controller_point_m": facts["controller_point_m"],
        "origin_height_m": facts["origin_height_m"],
        "run": str(a.run), "seconds": a.seconds, "settle_s": a.settle,
        "dt_s": facts["dt_s"], "stale_limit_s": stale_s,
        "ended_by": ended_by,
        "states": len(first_state), "states_missing": missing[:20],
        "touches_water_at_s": touch_s,
        "in_flight": in_flight,
        "in_band_whole_epoch": held,
        "height_pitch_epoch": heights_pitches(0.0, a.seconds),
        "height_pitch_span": heights_pitches(a.settle, a.seconds),
        "summary_5s": [heights_pitches(lo, lo + SUMMARY_S)
                       for lo in range(0, round(a.seconds), round(SUMMARY_S))],
        "answers": {
            "states": len(first_state), "answered": len(answers), "unanswered": unanswered[:20],
            "unanswered_count": len(unanswered),
            "largest_ms": largest_answer[1], "largest_at_state": largest_answer[0],
            "median_ms": _median(list(answers.values())),
            "above_period": sum(v > period_s * 1e3 for v in answers.values()),
            "above_stale_limit": sum(v > stale_s * 1e3 for v in answers.values()),
            "state0_ms": answers.get(0, math.nan),
            "largest_after_state0_ms": largest_later[1],
            "largest_after_state0_at_state": largest_later[0],
            "median_after_state0_ms": _median(list(later.values())),
            "above_period_after_state0": sum(v > period_s * 1e3 for v in later.values()),
            "above_stale_limit_after_state0": sum(v > stale_s * 1e3 for v in later.values()),
            "largest_fresh_gap_ms": largest_gap[0], "largest_fresh_gap_at_state": largest_gap[1],
            "fresh_gaps_above_stale_limit": sum(g > stale_s * 1e3 for g, _ in gaps),
            "largest_fresh_gap_after_recovery_ms": largest_recovered[0],
            "largest_fresh_gap_after_recovery_at_state": largest_recovered[1],
            "fresh_gaps_after_recovery_above_stale_limit": sum(
                g > stale_s * 1e3 for g, _ in recovered),
            "setpoints": len(setpoints),
            "setpoints_status_not_0": sum(int(m.status) != 0 for _, m in setpoints),
        },
        "solve_time_us": {"largest": largest_solve[1], "largest_at_state": largest_solve[0],
                          "median": _median([float(v) for v in solve.values()]),
                          "state0": solve.get(0),
                          "largest_after_state0": largest_solve_later[1],
                          "largest_after_state0_at_state": largest_solve_later[0]},
        "stand_in_fallbacks_after_first_used": fallbacks,
        # Each health status of the plant (text, first sim time, count of messages); a fault
        # (level 2) stops the plant.
        "plant_health": health,
        "plant_faults": faults,
        # The steps from the sim time of the first timing status after the reset (the base of
        # the counts of `whole`) to the end: equal to `whole.steps` when no step is lost.
        "timing_base_s": base_s, "steps_expected": round((timing_end - base_s) / facts["dt_s"]),
        "sources_epoch": {src: sum(int(w["values"].get(f"steps.{src}", "0")) for w in in_epoch)
                          for src in SOURCES},
        "node": {"item3": item3, "item4_verdict": item4["verdict"],
                 "item4_axes_at_limit": item4["axes_at_limit"],
                 "item4_coverage": item4["coverage"],
                 "levels": {str(level): sum(w["level"] == level for w in in_epoch)
                            for level in (0, WARN, ERROR)}},
        "model_values": {"windows": node_windows},  # local record only (design 7)
        "series": {
            "state": [[seq, int(m.t_ns), round(t - states[0][0], 6), [float(v) for v in m.x]]
                      for seq, (t, m) in sorted(first_state.items())],
            "setpoint": [[seq, int(m.status), int(m.solve_time_us), round(t - states[0][0], 6)]
                         for seq, (t, m) in sorted(first_setpoint.items())],
        },
    }


def gate_start(a: argparse.Namespace) -> dict[str, Any]:
    """Gate e of design 9 (module docstring, gate `start`)."""
    from diagnostic_msgs.msg import DiagnosticArray
    from hs_interfaces.msg import PlantTruth
    from rclpy.qos import QoSProfile, ReliabilityPolicy

    machine_before = _machine()
    facts = _facts(a.run)
    _origin_only(facts)
    entries_before = None
    if a.cache_dir is not None:
        a.cache_dir.mkdir(parents=True, exist_ok=True)
        entries_before = len(list(a.cache_dir.iterdir()))
    node_log = a.folder / f"start_{a.label}.node.log"
    launch_log = a.folder / f"start_{a.label}.launch.log"
    deep = QoSProfile(depth=DEEP_DEPTH, reliability=ReliabilityPolicy.RELIABLE)
    probe = Probe({"/diagnostics": (DiagnosticArray, deep), "/fcs/plant/truth": (
        PlantTruth, QoSProfile(depth=START_DEPTH, reliability=ReliabilityPolicy.RELIABLE))})
    got = probe.got

    def used() -> bool:
        return any(st.name == MODE_NAME and st.message.startswith("setpoints used")
                   for _, array in got["/diagnostics"] for st in array.status)

    try:
        with controller_up(a, probe, node_log, facts) as (node, info):
            launch_at = time.monotonic()
            with launched(launch_log, *launch_arguments("contract", a.run, "lockstep")
                          ) as process:
                # As `loop_gate.gate_start`: from `ros2 launch` (lockstep) to the first step.
                probe.spin_until(_guarded(lambda: any(m.step > 0 for _, m in
                                                      got["/fcs/plant/truth"]), node, node_log),
                                 START_LIMIT_S, "first step", process, launch_log)
                first_step_s = time.monotonic() - launch_at
                probe.spin_until(_guarded(used, node, node_log), SERVICE_WAIT_S,
                                 "the stand-in out of the fallback", process, launch_log)
                used_s = time.monotonic() - launch_at
                closed_after_s = time.monotonic() - info["started"]
    finally:
        probe.close()
    log_errors, log_warnings = _log_counts(node_log)
    return {
        "vessel": a.vessel, "label": a.label, "run": str(a.run),
        "cache_dir": str(a.cache_dir) if a.cache_dir
        else "the default of the node (the kept terminal set of FCS_SANDBOX2)",
        "cache_entries_before": entries_before,
        "cache_entries_after": len(list(a.cache_dir.iterdir())) if a.cache_dir else None,
        "ready_after_s": info["ready_after_s"],
        "launch_to_first_step_s": first_step_s,
        "launch_to_setpoints_used_s": used_s,
        "node_start_to_setpoints_used_s": closed_after_s,
        "node_log_errors": log_errors, "node_log_warnings": log_warnings,
        "setpoint_taken": info["setpoint_taken"], "fcs_sandbox2": info["fcs_sandbox2"],
        "environment": info["environment"],
        "machine_before": machine_before, "machine_after": _machine(),
    }


# --- the direct loop (controller desk design 4.2 item 3, 5) -----------------------------------


def _document(got: dict[str, list[tuple[float, Any]]]) -> bool:
    """True when the latched document of the full node arrived (the node sends it after the
    build of its strategy, before it subscribes to the plant: its "ready")."""
    return bool(got[DOCUMENT_TOPIC])


@contextmanager
def direct_up(a: argparse.Namespace, probe: Probe, node_log: Path, facts: dict[str, Any]
              ) -> Iterator[tuple[subprocess.Popen[bytes], dict[str, Any]]]:
    """The full node of the direct loop (`node_command`), and the wait for its document (at most
    `READY_LIMIT_S`). `probe` must keep `DOCUMENT_TOPIC`. Gives the node process and `info`
    (`fcs_sandbox2`, `environment`, `command`, `ready_after_s`: from the start of the node to
    its document at the probe; `started`; `document_bytes`). The node stops at the end."""
    env, names, command = _node_environment(a, facts, node_log)
    started = time.monotonic()
    with adapter(node_log, a.fcs, env, command) as node:
        ready_s = probe.spin_until(_guarded(lambda: _document(probe.got), node, node_log),
                                   READY_LIMIT_S,
                                   f"the document of {VESSELS[a.vessel].direct_name}")
        document = probe.got[DOCUMENT_TOPIC][-1][1].data
        yield node, {"fcs_sandbox2": str(a.fcs), "environment": names, "command": command,
                     "ready_after_s": ready_s, "started": started,
                     "document_bytes": len(document),
                     "document_id": json.loads(document).get("id")}


def _mark_and_reset(probe: Probe) -> dict[str, int]:
    """The marks of `probe.got`, then the reset of the plant to epoch 1 (the order of the
    realtime paths). The plant publishes the true state of step 0 of epoch 1 before the answer
    of the reset service, and `Probe.reset` spins: a mark after the reset loses that row. The
    messages of epoch 0 after the marks are left out by the epoch filters of the result."""
    marks = {topic: len(items) for topic, items in probe.got.items()}
    probe.reset()
    return marks


def _epoch1_messages(got: dict[str, list], marks: dict[str, int], steps: int
                     ) -> tuple[list[tuple[float, Any]], list[Any], list[Any]]:
    """The messages of epoch 1 up to step `steps` that came after the marks: the true states
    with their arrival time, the commands and the ticks of the node. The plant goes on after
    step `steps` until the launch stops, and messages of epoch 0 can come after the marks: the
    filters keep only the instants of the measured epoch."""
    truths = [(t, m) for t, m in got["/fcs/plant/truth"][marks["/fcs/plant/truth"]:]
              if m.epoch == 1 and m.step <= steps]
    commands = [m for _, m in got["/fcs/actuators/command"][marks["/fcs/actuators/command"]:]
                if int(m.epoch) == 1 and int(m.answers_step) <= steps]
    ticks = [m for _, m in got[STEP_TOPIC][marks[STEP_TOPIC]:]
             if int(m.epoch) == 1 and int(m.step) <= steps]
    return truths, commands, ticks


def _direct_probe(depth: int, truth_every: int | None = None) -> Probe:
    """The probe of the direct loop: `/diagnostics`, the commands, the steps of the node and
    its latched document; the true states, all of them or (with `truth_every`) only the steps
    that are a multiple of `truth_every` (the controller instants: a light probe in real
    time)."""
    from diagnostic_msgs.msg import DiagnosticArray
    from fcs_interfaces.msg import ControllerStep
    from hs_interfaces.msg import ActuatorCommand, PlantTruth
    from rclpy.qos import DurabilityPolicy, QoSProfile, ReliabilityPolicy
    from std_msgs.msg import String

    deep = QoSProfile(depth=depth, reliability=ReliabilityPolicy.RELIABLE)
    latched = QoSProfile(depth=1, reliability=ReliabilityPolicy.RELIABLE,
                         durability=DurabilityPolicy.TRANSIENT_LOCAL)
    topics: dict[str, tuple[type, Any]] = {
        "/diagnostics": (DiagnosticArray, deep), "/fcs/actuators/command": (ActuatorCommand, deep),
        STEP_TOPIC: (ControllerStep, deep), DOCUMENT_TOPIC: (String, latched)}
    if truth_every is None:
        topics["/fcs/plant/truth"] = (PlantTruth, deep)
    probe = Probe(topics)
    if truth_every is not None:
        kept: list[tuple[float, Any]] = []
        probe.got["/fcs/plant/truth"] = kept

        def keep(message: Any) -> None:
            if message.step % truth_every == 0:
                kept.append((time.monotonic(), message))

        probe.node.create_subscription(PlantTruth, "/fcs/plant/truth", keep, deep)
    return probe


def _refused_lines(log: Path) -> int:
    """The count of the lines "command refused" of the plant in the log of the launch (each
    reason: an old epoch, wrong names, a value that is not finite, a stamp that is too old)."""
    return sum("command refused" in line for line in log.read_text().splitlines())


def _ticks(steps: list[Any], last_step: int, period_steps: int) -> dict[str, Any]:
    """The `ControllerStep` messages of one epoch (each with the field `step`) up to
    `last_step`: the first of each step, the controller instants with none, the ticks with no
    command of their own (`no_command`) and the counts of `source` and `status`."""
    first, copies = _first_by([m for m in steps if int(m.step) <= last_step],
                              lambda m: int(m.step))
    instants = range(0, last_step + 1, period_steps)
    no_command = [[s, m.no_command] for s, m in sorted(first.items()) if m.no_command]
    solve = [float(m.solve_time) * 1e3 for s, m in sorted(first.items()) if not m.no_command]
    later = [float(m.solve_time) * 1e3 for s, m in sorted(first.items())
             if s > 0 and not m.no_command]
    sources: dict[str, int] = {}
    statuses: dict[str, int] = {}
    for m in first.values():
        sources[m.source] = sources.get(m.source, 0) + 1
        statuses[str(int(m.status))] = statuses.get(str(int(m.status)), 0) + 1
    return {"ticks": len(first), "copies": copies,
            "instants_with_no_tick": [s for s in instants if s not in first][:20],
            "instants_with_no_tick_count": sum(s not in first for s in instants),
            "no_command": no_command[:20], "no_command_count": len(no_command),
            "not_accepted": sum(not bool(m.accepted) for m in first.values()),
            "sources": sources, "statuses": statuses,
            "solve_ms": _stats(solve), "solve_ms_after_step0": _stats(later),
            "solve_ms_median": _median(solve)}


def _commands(commands: list[Any], last_step: int, period_steps: int) -> dict[str, Any]:
    """The `ActuatorCommand` messages of one epoch up to `last_step`: the first of each
    `answers_step`, the copies, the controller instants with no command, and the commands that
    answer a step that is not a controller instant."""
    first, copies = _first_by([m for m in commands if int(m.answers_step) <= last_step],
                              lambda m: int(m.answers_step))
    instants = range(0, last_step + 1, period_steps)
    return {"commands": len(first), "copies": copies,
            "instants_with_no_command": [s for s in instants if s not in first][:20],
            "instants_with_no_command_count": sum(s not in first for s in instants),
            "not_at_an_instant": sorted(s for s in first if s % period_steps)[:20]}


def _flight(truths: dict[int, Any], facts: dict[str, Any], first_step: int, last_step: int,
            period_steps: int) -> dict[str, Any]:
    """Height and pitch of the true states at the controller instants from `first_step` to
    `last_step`: the height of the controller point (`point_height_m`) within `BAND_M` of its
    trim height, and the pitch within `PITCH_BAND_DEG` of its mean (the rule of
    `docs/validation/sifly_loop.md` 5.3, the verdict) and of the trim pitch (the words of the
    brief of the controller desk plan, task 7: recorded beside it). Beside them, no rule: the
    height of the body origin (`-position_ned_m[2]`; the MiniPOC: transom, base line) and its
    largest offset from the trim height of the body origin."""
    instants = range(first_step, last_step + 1, period_steps)
    rows = [truths[s] for s in instants if s in truths]
    heights = [_truth_height(m, facts) for m in rows]
    origins = [-float(m.position_ned_m[2]) for m in rows]
    pitches = [math.degrees(_pitch_rad(m.quaternion_wxyz)) for m in rows]
    mean = sum(pitches) / len(pitches) if pitches else math.nan
    trim_deg = math.degrees(facts["pitch_rad"])
    height_off = max((abs(h - facts["height_m"]) for h in heights), default=math.nan)
    pitch_off = max((abs(p - mean) for p in pitches), default=math.nan)
    pitch_trim_off = max((abs(p - trim_deg) for p in pitches), default=math.nan)
    out: dict[str, Any] = {
        "states": len(rows), "states_missing": len(instants) - len(rows),
        "height_m": _stats(heights), "height_largest_offset_m": height_off, "band_m": BAND_M,
        "pitch_deg": _stats(pitches), "pitch_largest_offset_from_mean_deg": pitch_off,
        "trim_pitch_deg": trim_deg, "pitch_largest_offset_from_trim_deg": pitch_trim_off,
        "pitch_band_deg": PITCH_BAND_DEG,
        "first_out_of_band_s": next((round(_seconds(m.stamp), 6) for m, h in
                                     zip(rows, heights, strict=True)
                                     if abs(h - facts["height_m"]) > BAND_M), None),
        "trim_height_m": facts["height_m"], "controller_point_m": facts["controller_point_m"],
        "origin_height_m": _stats(origins), "trim_origin_height_m": facts["origin_height_m"],
        "origin_height_largest_offset_m": max(
            (abs(h - facts["origin_height_m"]) for h in origins), default=math.nan),
    }
    out["verdict"] = ("pass" if rows and len(rows) == len(instants) and height_off <= BAND_M
                      and pitch_off <= PITCH_BAND_DEG else "fail")
    out["pitch_within_band_of_trim"] = bool(pitch_trim_off <= PITCH_BAND_DEG)
    return out


def gate_direct_first_loop(a: argparse.Namespace) -> dict[str, Any]:
    """The lockstep gate of the direct loop (module docstring, "The direct loop")."""
    facts = _facts(a.run)
    dt_s, period_s = facts["dt_s"], facts["period_s"]
    period_steps = round(period_s / dt_s)
    total_s = a.settle + a.seconds
    steps = round(total_s / dt_s)
    node_log = a.folder / f"first_loop_{a.label}.node.log"
    launch_log = a.folder / f"first_loop_{a.label}.launch.log"
    probe = _direct_probe(DEEP_DEPTH)
    got = probe.got
    truths = got["/fcs/plant/truth"]

    def at(epoch: int, step: int) -> bool:  # the last truth only: they arrive in order
        return bool(truths) and truths[-1][1].epoch == epoch and truths[-1][1].step >= step

    try:
        with direct_up(a, probe, node_log, facts) as (node, info):
            launch_at = time.monotonic()
            with launched(launch_log, *launch_arguments("direct", a.run, "lockstep")) as process:
                first_step_s = probe.spin_until(
                    _guarded(lambda: at(0, 1), node, node_log), START_LIMIT_S,
                    "the first step of epoch 0", process, launch_log)
                started_s = time.monotonic() - launch_at
                probe.spin_until(_guarded(lambda: at(0, period_steps + 1), node, node_log),
                                 SERVICE_WAIT_S, f"a step of epoch 0 after step {period_steps}",
                                 process, launch_log)
                epoch0 = {
                    "truth_step": int(truths[-1][1].step),
                    "commands_answering_step0": sum(
                        int(m.epoch) == 0 and int(m.answers_step) == 0
                        for _, m in got["/fcs/actuators/command"]),
                    "truths_of_step0": sum(int(m.epoch) == 0 and int(m.step) == 0
                                           for _, m in truths)}
                sets = _sets_up(a, probe, node, node_log)
                marks = _mark_and_reset(probe)
                reset_at = time.monotonic()

                def reached(step: int) -> Callable[[], bool]:
                    def check() -> bool:  # each set at its sim time (module docstring)
                        sim_s = _epoch1_sim_s(truths)
                        if sets is not None and sim_s is not None:
                            sets.poll(sim_s, time.monotonic() - reset_at)
                        return at(1, step)
                    return check

                probe.spin_until(_guarded(reached(1), node, node_log),
                                 2 * SERVICE_WAIT_S, "step 1 of epoch 1", process, launch_log)
                # No source: ten times the sim time and one minute (as `loop_gate`).
                wall_s = probe.spin_until(_guarded(reached(steps), node, node_log),
                                          total_s * 10 + 60, f"{steps} steps of epoch 1",
                                          process, launch_log)
                end = time.monotonic() + 2.0  # the messages of the last steps (no source)
                while time.monotonic() < end:
                    probe.executor.spin_once(timeout_sec=0.01)
                processes = _processes()
        gate_wall_s = time.monotonic() - info["started"]
    finally:
        probe.close()

    log_errors, log_warnings = _log_counts(node_log)
    epoch_truths, commands, ticks = _epoch1_messages(got, marks, steps)
    arrivals: dict[int, float] = {}
    for t, m in epoch_truths:
        arrivals.setdefault(int(m.step), t)
    truth_by_step, truth_copies = _first_by([m for _, m in epoch_truths], lambda m: int(m.step))
    command_by_step, _ = _first_by(commands, lambda m: int(m.answers_step))
    flight = _flight(truth_by_step, facts, round(a.settle / dt_s), steps, period_steps)
    command_info = _commands(commands, steps, period_steps)
    tick_info = _ticks(ticks, steps, period_steps)
    missing = [s for s in range(steps + 1) if s not in truth_by_step]
    raised: dict[str, Any] | None = None
    if a.raise_at_step is not None:
        k = a.raise_at_step
        tick = next((m for m in ticks if int(m.step) == k), None)
        here, before = command_by_step.get(k), command_by_step.get(k - period_steps)
        raised = {
            "step": k, "no_command": None if tick is None else tick.no_command,
            "command_is_the_last_command": (here is not None and before is not None
                                            and list(here.values) == list(before.values)),
            "plant_reached_the_end": not missing,
            "other_ticks_with_no_command": [s for s, _ in tick_info["no_command"] if s != k]}
        raised["verdict"] = ("pass" if raised["no_command"] and raised[
            "command_is_the_last_command"] and raised["plant_reached_the_end"]
            and not raised["other_ticks_with_no_command"] else "fail")
    series = {"truth": [_truth_row(s, m) for s, m in sorted(truth_by_step.items())],
              "command": [[s, list(m.names), [float(v) for v in m.values]]
                          for s, m in sorted(command_by_step.items())]}
    digests = {kind: [_digest(row) for row in rows] for kind, rows in series.items()}
    sim_s = (steps - 1) * dt_s
    walls = (arrivals[steps] - arrivals[1] if 1 in arrivals and steps in arrivals else math.nan)
    whole = command_info["instants_with_no_command_count"] == 0 \
        and tick_info["instants_with_no_tick_count"] == 0 and not missing
    holds = flight["verdict"] == "pass" and whole and (
        tick_info["no_command_count"] == 0 if raised is None else raised["verdict"] == "pass")
    return {
        "vessel": a.vessel,
        "loop": "direct", "strategy": a.strategy, "run": str(a.run), "label": a.label,
        "settle_s": a.settle, "seconds": a.seconds, "dt_s": dt_s, "period_s": period_s,
        "steps": steps,
        "setpoint": {"height": facts["height_m"], "speed": facts["surge_ms"], "turn_rate": 0.0},
        "controller_point_m": facts["controller_point_m"],
        "origin_height_m": facts["origin_height_m"],
        **_sets_keys([] if sets is None else sets.records()),
        "start": {"ready_after_s": info["ready_after_s"],
                  "launch_to_first_step_s": started_s, "first_step_wait_s": first_step_s,
                  "epoch0": epoch0, "plant_refused_lines": _refused_lines(launch_log)},
        "flight": flight, "commands": command_info, "ticks": tick_info, "raise": raised,
        "missing_truth_steps": missing[:20], "truth_copies": truth_copies,
        "holds": holds,
        "wall_s_per_sim_s": walls / sim_s if sim_s > 0 else math.nan,
        "wall_s_from_step1": wall_s, "gate_wall_s": gate_wall_s,
        "summary_5s": [_flight(truth_by_step, facts, round(lo / dt_s),
                               round((lo + SUMMARY_S) / dt_s), period_steps)
                       for lo in range(0, round(total_s), round(SUMMARY_S))],
        "node_log_errors": log_errors, "node_log_warnings": log_warnings,
        "fcs_sandbox2": info["fcs_sandbox2"], "environment": info["environment"],
        "command": info["command"], "document_bytes": info["document_bytes"],
        "document_id": info["document_id"],
        **processes,
        "series": series, "digests": digests,
    }


def gate_direct_realtime(a: argparse.Namespace) -> dict[str, Any]:
    """The realtime gate of the direct loop (module docstring, "The direct loop")."""
    from hs_interfaces.msg import SeaTable
    from rclpy.qos import DurabilityPolicy, QoSProfile, ReliabilityPolicy

    machine_before = _machine()
    facts = _facts(a.run)
    period_steps = round(facts["period_s"] / facts["dt_s"])
    path = run_file(a.folder, f"run_{a.label}", a.run, sea=a.sea)
    node_log = a.folder / f"realtime_{a.label}.node.log"
    launch_log = a.folder / f"realtime_{a.label}.launch.log"
    probe = _direct_probe(DEPTH, truth_every=period_steps)
    got = probe.got
    seas_pub = probe.node.create_publisher(
        SeaTable, "/fcs/sea", QoSProfile(depth=1, reliability=ReliabilityPolicy.RELIABLE,
                                         durability=DurabilityPolicy.TRANSIENT_LOCAL))
    fade = sea_message(SimpleNamespace(**{k: np.asarray(v)
                                          for k, v in facts["fade_sea"].items()}))
    run: dict[str, Any] = {"change_wall": None, "reset_at": math.nan, "ended_by": "sim time"}
    truths = got["/fcs/plant/truth"]
    try:
        with direct_up(a, probe, node_log, facts) as (node, info):
            launch_at = time.monotonic()
            with launched(launch_log, *launch_arguments("direct", path, "realtime",
                                                        "realtime_factor:=1.0")) as process:
                first_step_s = probe.spin_until(
                    _guarded(lambda: bool(truths) and truths[-1][1].epoch == 0
                             and truths[-1][1].step > 2 * period_steps, node, node_log),
                    START_LIMIT_S, f"a step of epoch 0 after step {2 * period_steps}", process,
                    launch_log)
                started_s = time.monotonic() - launch_at
                sets = _sets_up(a, probe, node, node_log)
                marks = {topic: len(items) for topic, items in got.items()}
                probe.reset()
                reset_index = len(got["/diagnostics"])
                run["reset_at"] = time.monotonic()
                cpu_before = _cpu(process.pid, node.pid)
                seen = [reset_index, 0.0, time.monotonic()]

                def done() -> bool:  # as `gate_realtime`, and the sets
                    sim_s = _epoch1_sim_s(truths)
                    if sets is not None and sim_s is not None:
                        sets.poll(sim_s, time.monotonic() - run["reset_at"])
                    arrays = got["/diagnostics"]
                    for _, array in arrays[seen[0]:]:
                        for st in array.status:
                            if st.name.startswith("hs_plant: ") and _level(st) == ERROR:
                                run["ended_by"] = f"plant fault: {st.name}"
                            if (st.name == "hs_plant: timing"
                                    and _seconds(array.header.stamp) > seen[1]):
                                seen[1], seen[2] = _seconds(array.header.stamp), time.monotonic()
                    seen[0] = len(arrays)
                    if (a.change_at is not None and run["change_wall"] is None
                            and seen[1] >= a.change_at):
                        seas_pub.publish(fade)
                        run["change_wall"] = time.monotonic()
                    if time.monotonic() - seen[2] > STALL_S:
                        run["ended_by"] = f"no new sim time in {STALL_S} s"
                    return seen[1] >= a.seconds or run["ended_by"] != "sim time"

                try:
                    wall_s = probe.spin_until(_guarded(done, node, node_log), a.seconds * 4 + 60,
                                              f"{a.seconds} s of sim time", process, launch_log)
                except RuntimeError as error:
                    run["ended_by"] = f"error: {str(error).splitlines()[0]}"
                    wall_s = time.monotonic() - run["reset_at"]
                end_index = len(got["/diagnostics"])
                cpu_after = _cpu(process.pid, node.pid)
                end = time.monotonic() + 1.0  # the answers of the last states (no source)
                while time.monotonic() < end:
                    probe.executor.spin_once(timeout_sec=0.01)
                processes = _processes()
        gate_wall_s = time.monotonic() - info["started"]
    finally:
        probe.close()
    log_errors, log_warnings = _log_counts(node_log)
    kept = {topic: items for topic, items in got.items() if topic != DOCUMENT_TOPIC}
    raw = {"args": {"vessel": a.vessel, "loop": "direct", "strategy": a.strategy,
                    "label": a.label, "run": str(a.run), "seconds": a.seconds,
                    "settle": a.settle, "sea": a.sea, "change_at": a.change_at},
           "sets": [] if sets is None else sets.records(),
           "facts": facts, "marks": marks, "reset_index": reset_index, "end_index": end_index,
           "first_step_s": first_step_s, "wall_s": wall_s, "gpu": processes["gpu"],
           "log_errors": log_errors, "ended_by": run["ended_by"],
           "launch_to_step_s": started_s, "refused_lines": _refused_lines(launch_log),
           "got": {topic: [[t, _plain(m)] for t, m in items] for topic, items in kept.items()}}
    (a.folder / f"realtime_{a.label}.raw.json").write_text(json.dumps(raw))
    probe.got = {topic: [(t, _object(m)) for t, m in items]
                 for topic, items in raw["got"].items()}
    result = _direct_realtime_result(a, raw, probe)
    result.update({
        "fcs_sandbox2": info["fcs_sandbox2"], "environment": info["environment"],
        "command": info["command"], "ready_after_s": info["ready_after_s"],
        "document_bytes": info["document_bytes"], "gate_wall_s": gate_wall_s,
        "node_log_errors": log_errors, "node_log_warnings": log_warnings,
        "cpu": _cpu_use(cpu_before, cpu_after),
        "machine_before": machine_before, "machine_after": _machine(),
        "fade_published_after_reset_wall_s": None if run["change_wall"] is None
        else run["change_wall"] - run["reset_at"],
        "processes": processes["processes"],
    })
    return result


def _direct_realtime_result(a: argparse.Namespace, raw: dict[str, Any], probe: Probe
                            ) -> dict[str, Any]:
    """The analysis of a realtime run of the direct loop from its raw messages (`probe.got`).

    - The steps of the plant: `loop_gate._realtime_result` on `/diagnostics` from the reset,
      with the true states at the controller instants of epoch 1 as its states (`x[2]` is the
      down position of the controller point, so the band is on the controller point; the touch
      is on the body origin). The plant waits at step 0 of
      epoch 1 for the first command (lockstep start), so its counts start at the first
      accepted command.
    - The commands of epoch 1 at the probe: the interval between two fresh commands (a newer
      `answers_step` than each one before), from the first command; the answer of each instant
      (the arrival of its command minus the arrival of its true state); the instants with no
      command.
    - The ticks of the node (`ControllerStep`), the health of the plant, height and pitch, and
      "in flight" (`in_flight_of`) as the contract loop."""
    got, facts = probe.got, raw["facts"]
    reset_index, end_index = raw["reset_index"], raw["end_index"]
    period_s, dt_s = facts["period_s"], facts["dt_s"]
    period_steps = round(period_s / dt_s)
    stale_s = facts["stale_periods"] * period_s
    last_step = round(a.seconds / dt_s)
    truths = [(t, m) for t, m in got["/fcs/plant/truth"][raw["marks"]["/fcs/plant/truth"]:]
              if int(m.epoch) == 1 and int(m.step) <= last_step]
    first_truth: dict[int, tuple[float, Any]] = {}
    for t, m in truths:
        first_truth.setdefault(int(m.step), (t, m))
    states = [(t, SimpleNamespace(t_ns=int(m.stamp.sec) * 10**9 + int(m.stamp.nanosec),
                                  x=[0.0, 0.0, -_truth_height(m, facts)]))
              for s, (t, m) in sorted(first_truth.items())]
    # The touch: the body origin at or below the calm water level.
    touch_s = next(((int(m.stamp.sec) * 10**9 + int(m.stamp.nanosec)) / 1e9
                    for s, (t, m) in sorted(first_truth.items())
                    if -float(m.position_ned_m[2]) <= 0.0), None)
    timing_probe = Probe.__new__(Probe)  # no ROS node: `_realtime_result` reads `got` only
    timing_probe.got = {"/diagnostics": got["/diagnostics"][:end_index], "/fcs/mpc/state": states}
    timing_end = plant_time(got["/diagnostics"][reset_index:end_index])
    windows: dict[str, tuple[float, float]] = {}
    if touch_s is not None:
        windows["in_flight"] = (0.0, touch_s)
        if touch_s < timing_end:
            windows["not_in_flight"] = (touch_s, timing_end)
    if a.change_at is not None and a.change_at + FADE_S < timing_end:
        windows["after_fade_to_end"] = (a.change_at + FADE_S, timing_end)
    base = _realtime_result(
        argparse.Namespace(label=a.label, period=period_s, sea=a.sea, change_at=a.change_at),
        timing_probe, reset_index, 0, raw["first_step_s"], raw["wall_s"], raw["gpu"],
        trim_down_m=-facts["height_m"], windows=windows)
    base.pop("stand_in_modes", None)  # no stand-in in the direct loop

    commands = [(t, m) for t, m in got["/fcs/actuators/command"]
                [raw["marks"]["/fcs/actuators/command"]:]
                if int(m.epoch) == 1 and int(m.answers_step) <= last_step]
    fresh: list[tuple[float, int]] = []
    newest = -1
    for t, m in commands:
        if int(m.answers_step) > newest:
            newest = int(m.answers_step)
            fresh.append((t, newest))
    gaps = [((t2 - t1) * 1e3, s2) for (t1, _), (t2, s2) in itertools.pairwise(fresh)]
    largest_gap = max(gaps, default=(math.nan, None))
    first_command: dict[int, float] = {}
    for t, m in commands:
        first_command.setdefault(int(m.answers_step), t)
    answers = {s: (first_command[s] - first_truth[s][0]) * 1e3 for s in first_truth
               if s in first_command}
    later = {s: v for s, v in answers.items() if s > 0}
    largest_later = max(later.items(), key=lambda kv: kv[1], default=(None, math.nan))
    last_instant = max(first_truth, default=0)
    command_info = _commands([m for _, m in commands], last_instant, period_steps)
    ticks = [m for _, m in got[STEP_TOPIC][raw["marks"][STEP_TOPIC]:]
             if int(m.epoch) == 1 and int(m.step) <= last_step]
    tick_info = _ticks(ticks, last_instant, period_steps)

    health: dict[str, dict[str, Any]] = {}
    for _, array in got["/diagnostics"][reset_index:end_index]:
        for st in array.status:
            if (st.name.startswith("hs_plant: ")
                    and st.name not in ("hs_plant: notes", "hs_plant: timing")):
                row = health.setdefault(f"{st.name} [{_level(st)}] {st.message}", {
                    "first_s": round(_seconds(array.header.stamp), 3), "messages": 0,
                    "level": _level(st)})
                row["messages"] += 1
    faults = sorted({key for key, row in health.items() if row["level"] == ERROR})
    missing = [s for s in range(0, last_step + 1, period_steps) if s not in first_truth]
    by_step = {s: m for s, (_, m) in first_truth.items()}
    return {
        **base, "vessel": a.vessel, "loop": "direct", "strategy": a.strategy,
        "controller_point_m": facts["controller_point_m"],
        "origin_height_m": facts["origin_height_m"], **_sets_keys(raw.get("sets", [])),
        "run": str(a.run), "seconds": a.seconds, "settle_s": a.settle, "dt_s": dt_s,
        "stale_limit_s": stale_s, "ended_by": raw["ended_by"],
        "launch_to_step_s": raw.get("launch_to_step_s"),
        "plant_refused_lines": raw.get("refused_lines"),
        "states": len(first_truth), "states_missing": missing[:20],
        "touches_water_at_s": touch_s,
        "in_flight": in_flight_of(raw["ended_by"], touch_s, missing, faults),
        "flight_epoch": _flight(by_step, facts, 0, last_step, period_steps),
        "flight_span": _flight(by_step, facts, round(a.settle / dt_s), last_step, period_steps),
        "commands": {
            **command_info,
            "largest_interval_ms": largest_gap[0], "largest_interval_at_step": largest_gap[1],
            "intervals_above_period": sum(g > period_s * 1e3 for g, _ in gaps),
            "intervals_above_stale_limit": sum(g > stale_s * 1e3 for g, _ in gaps),
            "answer_step0_ms": answers.get(0, math.nan),
            "largest_answer_after_step0_ms": largest_later[1],
            "largest_answer_after_step0_at_step": largest_later[0],
            "median_answer_after_step0_ms": _median(list(later.values())),
            "answers_above_period_after_step0": sum(v > period_s * 1e3 for v in later.values()),
        },
        "ticks": tick_info,
        "plant_health": health, "plant_faults": faults,
        "series": {"command": [[s, round(t - fresh[0][0], 6)] for t, s in fresh]
                   if fresh else []},
    }


COMPARED = {
    "truth": ("position_m", "quaternion", "velocity_ms", "rate_rads", "command", "stamp_ns",
              "epoch", "command_active", "command_names"),
    "setpoint": ("status", "solve_time_us", "u", "t_ns", "n_u"),
    "command": ("names", "values"),
}
"""The fields after the key of each row of `series`, for each kind that `compare` reads: the
setpoints of the contract loop, the commands of the direct loop, the true states of both."""


def gate_compare(a: argparse.Namespace) -> dict[str, Any]:
    """The true states, and the setpoints (contract loop) or the commands (direct loop), of two
    results of `first-loop` (module docstring)."""
    first, second = (json.loads(Path(p).read_text()) for p in a.results)
    out: dict[str, Any] = {"results": [str(p) for p in a.results]}
    for kind in (k for k in COMPARED if k in first["digests"] and k in second["digests"]):
        d1, d2 = first["digests"][kind], second["digests"][kind]
        differ = [i for i, (x, y) in enumerate(zip(d1, d2, strict=False)) if x != y]
        rows1, rows2 = first["series"][kind], second["series"][kind]
        largest: dict[str, float] = {}
        for r1, r2 in zip(rows1, rows2, strict=False):
            for name, v1, v2 in zip(COMPARED[kind], r1[1:], r2[1:], strict=True):
                if kind == "setpoint" and name == "solve_time_us":
                    continue  # wall time
                if name in ("command_names", "names"):
                    largest[name] = max(largest.get(name, 0.0), float(v1 != v2))
                    continue
                values = zip(v1, v2, strict=True) if isinstance(v1, list) else [(v1, v2)]
                diff = max((abs(x - y) for x, y in values), default=0.0)
                largest[name] = max(largest.get(name, 0.0), diff)
        out[kind] = {"messages": [len(d1), len(d2)], "bit_equal": d1 == d2,
                     "differ": len(differ),
                     "first_differ_index": differ[0] if differ else None,
                     "first_differ_key": rows1[differ[0]][0] if differ else None,
                     "largest_difference": largest}
    return out


def gate_reevaluate(a: argparse.Namespace) -> dict[str, Any]:
    """Items 3 and 4 again, by the rules of this script, from a kept result of `first-loop` and
    the log of the node beside it (no flight). The other items are those of the result."""
    path = a.results[0].resolve()
    kept = json.loads(path.read_text())
    log = path.with_name(path.name.removesuffix(".json") + ".node.log")
    log_errors, log_warnings = _log_counts(log)
    first_seq, last_seq = kept["measured_seqs"]
    triples = [(w["level"], w["message"], w["values"]) for w in kept["model_values"]["windows"]]
    answers_span = sum(row[1] == 0 for row in kept["series"]["setpoint"]
                       if first_seq <= row[0] <= last_seq)
    old3 = kept["items"]["3"]
    item3, item4 = _node_items(_windows(triples), first_seq, last_seq, old3["setpoints"],
                               old3["setpoints_status_not_0"], answers_span, log_errors)
    items = {**kept["items"], "3": item3, "4": item4}
    return {"result": str(path), "node_log": str(log), "node_log_errors": log_errors,
            "node_log_warnings": log_warnings, "items": items,
            "holds": all(item["verdict"] == "pass" for item in items.values())}


def _stop(signum: int, frame: Any) -> None:
    """SIGTERM as Ctrl-C, so that each context manager stops its processes (the node is in its
    own session: a signal to the gate does not reach it)."""
    raise KeyboardInterrupt(f"signal {signum}")


def parser() -> argparse.ArgumentParser:
    """The command line of the gates (module docstring)."""
    ap = argparse.ArgumentParser(description=(__doc__ or "").split("\n\n")[0])
    ap.add_argument("gate", choices=("first-loop", "realtime", "start", "compare", "reevaluate",
                                     "realtime-again"))
    ap.add_argument("results", nargs="*", type=Path,
                    help="compare: the two result files; reevaluate: one result file")
    ap.add_argument("--vessel", choices=tuple(VESSELS), required=True,
                    help="the vessel (module docstring, \"The vessel\")")
    ap.add_argument("--folder", type=Path, required=True,
                    help="the folder of the results, outside the repository")
    ap.add_argument("--run", type=Path, default=None,
                    help="the run file (default: the run file of the vessel)")
    ap.add_argument("--label", default="run")
    ap.add_argument("--settle", type=float, default=SETTLE_S)
    ap.add_argument("--seconds", type=float, default=SECONDS)
    ap.add_argument("--agreement", default=None,
                    help="the result of the agreement test with the model file (item 5)")
    ap.add_argument("--sea", default=None,
                    help="realtime: a sea of scripts/plant_gate.py (for example gate450)")
    ap.add_argument("--change-at", type=float, default=None,
                    help="realtime: the sim time of the fade to the sea other450")
    ap.add_argument("--cache-dir", type=Path, default=None,
                    help="the cache_dir of the node (start: an empty folder: no terminal set)")
    ap.add_argument("--loop", choices=tuple(CONTROLLER), default="contract",
                    help="contract: the stand-in and the FS2 contract node; direct: the plant "
                         "only and the FS2 full node (first-loop and realtime)")
    ap.add_argument("--strategy", default=None,
                    help="direct: the strategy of the full node; one that the vessel names "
                         "(default: the first of the vessel); not for --loop contract")
    ap.add_argument("--raise-at-step", type=int, default=None,
                    help="direct, first-loop: the strategy raises at the first tick of this "
                         "step (the FS2 test entry point)")
    ap.add_argument("--set", type=_set_argument, action="append", default=[],
                    metavar="NAME=VALUE@T",
                    help="direct, first-loop and realtime: set the double parameter NAME of the "
                         "node to VALUE at sim time T of epoch 1 (repeatable)")
    return ap


def parse(argv: list[str] | None = None) -> argparse.Namespace:
    """The command line (`parser`) and its checks: each refusal stops with the usage and
    code 2."""
    ap = parser()
    a = ap.parse_args(argv)
    vessel = VESSELS[a.vessel]
    if a.loop == "contract" and (a.strategy is not None or a.raise_at_step is not None):
        ap.error("--strategy and --raise-at-step are for --loop direct")
    if a.loop == "contract":
        a.strategy = "tracking"
    elif a.strategy is None:
        a.strategy = vessel.strategies[0]
    elif a.strategy not in vessel.strategies:
        ap.error(f"the vessel {a.vessel} has the strategies {', '.join(vessel.strategies)}, "
                 f"not {a.strategy}")
    if a.loop == "direct" and a.gate not in ("first-loop", "realtime", "realtime-again",
                                             "compare"):
        ap.error("--loop direct has the gates first-loop, realtime, realtime-again, compare")
    if a.raise_at_step is not None and a.gate != "first-loop":
        ap.error("--raise-at-step is for first-loop")
    if a.gate in FLOWN and a.loop == "contract" and vessel.contract_script is None:
        ap.error(f"the vessel {a.vessel} has no contract node: use --loop direct")
    if a.raise_at_step is not None and not vessel.raise_entry:
        ap.error(f"the FS2 test entry point does not fly the vessel {a.vessel}")
    if a.set and (a.loop != "direct" or a.gate not in ("first-loop", "realtime")):
        ap.error("--set is for --loop direct, first-loop and realtime")
    if a.run is None:
        a.run = vessel.run
    return a


def main() -> int:
    signal.signal(signal.SIGTERM, _stop)
    a = parse()
    ap = parser()  # the usage of the refusals below
    a.folder = a.folder.resolve()
    if a.folder.is_relative_to(ROOT):
        ap.error("the folder of the results must be outside the repository (values of the "
                 "reduced model)")
    a.folder.mkdir(parents=True, exist_ok=True)
    if a.gate == "compare":
        if len(a.results) != 2:
            ap.error("compare takes two result files")
        result = gate_compare(a)
        out = a.folder / f"compare_{a.label}.json"
        out.write_text(json.dumps(result, indent=1))
        print(json.dumps(result, indent=1))
        return 0
    if a.gate == "reevaluate":
        if len(a.results) != 1:
            ap.error("reevaluate takes one result file")
        result = gate_reevaluate(a)
        out = a.folder / f"reevaluate_{a.label}.json"
        out.write_text(json.dumps(result, indent=1))  # item 4 holds axis names, no model value
        print(json.dumps(result, indent=1))
        return 0
    if a.gate == "realtime-again":
        if len(a.results) != 1:
            ap.error("realtime-again takes one raw file")
        try:
            result = gate_realtime_again(a)
        except ValueError as error:
            ap.error(str(error))
        out = a.folder / f"realtime_again_{a.label}.json"
        out.write_text(json.dumps(result))
        print(json.dumps({k: v for k, v in result.items() if k not in HIDDEN}, indent=1))
        lines, code = verdict(result)
        print("\n".join(lines))
        return code
    a.run = a.run.resolve()
    a.fcs = Path(os.environ.get("FCS_SANDBOX2", str(FCS_SANDBOX2))).resolve()
    if a.cache_dir is not None:
        a.cache_dir = a.cache_dir.resolve()
    import rclpy

    gates = ({"first-loop": gate_first_loop, "realtime": gate_realtime, "start": gate_start}
             if a.loop == "contract" else
             {"first-loop": gate_direct_first_loop, "realtime": gate_direct_realtime})
    with router():
        rclpy.init()
        try:
            result = gates[a.gate](a)
        finally:
            rclpy.try_shutdown()
    out = a.folder / f"{a.gate.replace('-', '_')}_{a.label}.json"
    out.write_text(json.dumps(result))
    print(json.dumps({k: v for k, v in result.items() if k not in HIDDEN}, indent=1))
    print(f"wrote {out}")
    lines, code = verdict(result)
    print("\n".join(lines))
    return code


if __name__ == "__main__":
    raise SystemExit(main())
