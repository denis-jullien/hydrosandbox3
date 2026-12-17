"""The gates of the SiFly with the real controller (ROS controller design 6.3, 8.3 and 9; plan
`2026-12-17-controller-node.md`, Task 9).

    FCS_SANDBOX2=<FS2 checkout> HS_STORE=<SiFly store> \
        systemd-run --user --scope -q -p MemoryMax=16G -p MemorySwapMax=0 \
        pixi run -e ros python ros/scripts/sifly_loop_gate.py first-loop --folder <folder> \
        --agreement "<commit>: <count> passed" [--label L] [--settle 5] [--seconds 60]
    pixi run -e ros python ros/scripts/sifly_loop_gate.py compare <a.json> <b.json> \
        --folder <folder>

The gate runs the plant and the M7 stand-in of hydrosandbox3 (`loop.launch.py controller:=none`)
with the controller node of fcs-sandbox2 (FS2), `fcs_sifly_contract`. It needs the FS2 checkout
with the branch `hs3-contract` and its `ros` environment (`FCS_SANDBOX2`, default
`/home/denis/chGit/fcs-sandbox2`, the path of the design), so it is not in `test-ros`. It runs one
heavy job at a time. The folder of the results must be outside the repository: the result holds
the observer estimates of the controller, which are values of the reduced model (design 7; the
local record `~/claude-scratch/sifly-controller-model/`). The values of the reduced model are
under the key `model_values` of the JSON only; the summary that the gate prints leaves them out.

The gate `first-loop` (design 8.3), in this order:

1. The trim of the run file (default `vessels/sifly/plant.py`, it needs `HS_STORE`), read in a new
   process of this environment (`_facts`; the gate process imports no `hydrosandbox`, so it holds
   no GPU memory).
2. A zenoh router on a free port (`loop_gate.router`).
3. The setpoint on `/fcs/controller/setpoint` (`hs_interfaces/TrackingSetpoint`, RELIABLE, depth
   1, transient local; design 5.4): the values of the trim of the run file, `height_m` = the trim
   height, `turn_rate_rads` = 0 (the trim is straight flight), `surge_ms` = the surge of the trim (U
   cos(trim pitch); decision of the owner 2026-12-17, design 8.3 corrected). The publisher stays
   for the whole run.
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

The gates `realtime` and `start` of design 9 come with plan Task 10.
"""

from __future__ import annotations

import argparse
import ast
import hashlib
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
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))
from loop_gate import (
    BAND_M,
    DEEP_DEPTH,
    SERVICE_WAIT_S,
    START_LIMIT_S,
    STOP_S,
    Probe,
    _changes,
    _in_new_process,
    _pitch_rad,
    _values,
    launched,
    router,
)

ROOT = Path(__file__).resolve().parents[2]
RUN_FILE = ROOT / "vessels" / "sifly" / "plant.py"
FCS_SANDBOX2 = Path("/home/denis/chGit/fcs-sandbox2")
"""The default of the variable `FCS_SANDBOX2`: the FS2 checkout of the design (6.3)."""
STATUS_NAME = "fcs_sifly_contract: mpc"  # the status of the node (design 5.3 item 10)
MODE_NAME = "hs_m7_standin: mode"  # the status of the stand-in (hs_plant/standin_node.py)
SETTLE_S = 5.0  # design 8.3 item 1: 5 observer time constants of 1 s (design 8.2)
SECONDS = 60.0  # design 8.3 item 1: the length of the realtime gates of the ROS design (11.2 a)
PITCH_BAND_DEG = 1.0  # design 8.3 item 1: the pitch within 1 deg of its mean (no source)
RATIO_LIMIT = 0.99  # design 8.3 item 4, 5.3 item 10: an estimate at 0.99 of its limit (no source)
SUMMARY_S = 5.0  # the window of the height and pitch summary of the record (no source)
READY_LIMIT_S = 600.0
"""The longest wait for "ready" of the node (no source: above the build of a terminal set, about
4 min (design 5.6); measured 17 s with a kept terminal set and 96 s with a build, plan Task 6)."""
ERROR = 2  # `diagnostic_msgs/DiagnosticStatus.ERROR`
WARN = 1  # `diagnostic_msgs/DiagnosticStatus.WARN`
SOURCES = ("plan", "last_plan", "terminal")  # the keys `steps.<source>` of the node (FS2 README)
SETPOINT_LINE = re.compile(r"\]: setpoint (\{[^}]*\})")
"""The log line of the node when it takes a setpoint (`fcs_apps.ros.contract._on_tracking`)."""
RATIO_WARN = re.compile(r"the [A-Z] estimate is at ")
"""The start of the WARN text of an estimate at its limit (`fcs_apps.ros.contract.Window`)."""

_FACTS = """
import json, sys
import hydrosandbox as hs
from hydrosandbox.plant import load_run
from hydrosandbox.plant.standin import RECOVER_COUNT
run = load_run(sys.argv[1])
trim = run.trim
print("FACTS " + json.dumps({
    "dt_s": run.simulator.solve.dt_s, "period_s": run.controller_period_s,
    "stale_periods": run.stale_periods, "n_x": len(run.states),
    "height_m": float(trim[hs.flight.height]), "surge_ms": float(trim[hs.flight.surge]),
    "pitch_rad": float(trim[hs.flight.pitch]),
    "speed_ms": float(trim[hs.flight.speed]), "recover_count": RECOVER_COUNT}))
"""
"""The code of `_facts` (a new process of this environment)."""


def _facts(run: Path) -> dict[str, Any]:
    """The step, the controller period, the count of states, the trim (height, surge, pitch,
    speed U) and `RECOVER_COUNT` of the stand-in, for the run file `run`."""
    return _in_new_process(_FACTS, "FACTS", str(run))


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


@contextmanager
def adapter(log: Path, fcs: Path, env: dict[str, str]) -> Iterator[subprocess.Popen[bytes]]:
    """The FS2 node `fcs_sifly_contract` in a new process group, in the folder `fcs`. At the end:
    SIGINT to the group, SIGKILL to the group after `STOP_S`."""
    pixi = shutil.which("pixi", path=env.get("PATH"))
    if pixi is None:
        raise RuntimeError("no pixi on the PATH of the login shell")
    with log.open("a") as out:
        process = subprocess.Popen(
            [pixi, "run", "--manifest-path", str(fcs / "pixi.toml"), "--locked", "-e", "ros",
             "ros2", "run", "fcs_controller_node", "sifly_contract"],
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
        ["pgrep", "-f", "hs_plant|hs_m7_standin|sifly_contract|rmw_zenohd"],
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


def _from_t0(items: list[tuple[float, Any]]) -> list[Any]:
    """The messages from the first one with `t_ns` 0 (module docstring: epoch 1)."""
    start = next((i for i, (_, m) in enumerate(items) if m.t_ns == 0), None)
    if start is None:
        raise RuntimeError("no message with t_ns 0 after the reset")
    return [m for _, m in items[start:]]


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


def gate_first_loop(a: argparse.Namespace) -> dict[str, Any]:
    from diagnostic_msgs.msg import DiagnosticArray
    from hs_interfaces.msg import ActuatorCommand, PlantTruth, TrackingSetpoint
    from product_interfaces.msg import MpcSetpoint, MpcState
    from rclpy.qos import DurabilityPolicy, QoSProfile, ReliabilityPolicy

    facts = _facts(a.run)
    dt_s, period_s = facts["dt_s"], facts["period_s"]
    period_steps = round(period_s / dt_s)
    total_s = a.settle + a.seconds
    steps = round(total_s / dt_s)
    first_seq, last_seq = round(a.settle / period_s), round(total_s / period_s)
    env, names = adapter_environment()
    node_log = a.folder / f"first_loop_{a.label}.node.log"
    launch_log = a.folder / f"first_loop_{a.label}.launch.log"
    node_log.write_text(
        f"FCS_SANDBOX2 {a.fcs}\nvariables removed: {' '.join(names['removed'])}\n"
        f"variables changed (the value of the login shell): {' '.join(names['changed'])}\n"
        f"variables added: {' '.join(names['added'])}\n\n")
    print(f"FCS_SANDBOX2 {a.fcs}; {len(names['removed'])} variables removed, "
          f"{len(names['changed'])} changed (list in {node_log})", flush=True)

    deep = QoSProfile(depth=DEEP_DEPTH, reliability=ReliabilityPolicy.RELIABLE)
    probe = Probe({"/fcs/plant/truth": (PlantTruth, deep), "/fcs/mpc/state": (MpcState, deep),
                   "/fcs/mpc/setpoint": (MpcSetpoint, deep),
                   "/fcs/actuators/command": (ActuatorCommand, deep),
                   "/diagnostics": (DiagnosticArray, deep)})
    got = probe.got
    truths = got["/fcs/plant/truth"]
    setpoint_pub = probe.node.create_publisher(
        TrackingSetpoint, "/fcs/controller/setpoint",
        QoSProfile(depth=1, reliability=ReliabilityPolicy.RELIABLE,
                   durability=DurabilityPolicy.TRANSIENT_LOCAL))
    # The turn rate 0: the trim of the run file is straight flight (`hs.STRAIGHT`), which has no
    # yaw rate key (decision of the owner 2026-12-17: turn rate 0).
    wanted = {"height": facts["height_m"], "speed": facts["surge_ms"], "turn_rate": 0.0}
    setpoint_pub.publish(TrackingSetpoint(height_m=wanted["height"],
                                          turn_rate_rads=wanted["turn_rate"],
                                          surge_ms=wanted["speed"]))

    def ready() -> bool:
        return any(st.name == STATUS_NAME and st.message == "ready"
                   for _, array in got["/diagnostics"] for st in array.status)

    def at(epoch: int, step: int) -> bool:  # the last truth only: they arrive in order
        return bool(truths) and truths[-1][1].epoch == epoch and truths[-1][1].step >= step

    try:
        started = time.monotonic()
        with adapter(node_log, a.fcs, env) as node:
            ready_s = probe.spin_until(_guarded(ready, node, node_log), READY_LIMIT_S,
                                       f"'{STATUS_NAME}' ready")
            probe.spin_until(_guarded(lambda: _taken(node_log) is not None, node, node_log),
                             SERVICE_WAIT_S, "the log line of the setpoint of the node")
            taken = _taken(node_log)
            if taken != wanted:
                raise RuntimeError(f"the node took the setpoint {taken}, not {wanted}")
            with launched(launch_log, f"run:={a.run}", "mode:=lockstep",
                          "controller:=none") as process:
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
        gate_wall_s = time.monotonic() - started
    finally:
        probe.close()

    log_errors, log_warnings = _log_counts(node_log)
    result = _first_loop_result(a, facts, got, marks, steps, period_steps, first_seq, last_seq,
                                log_errors)
    result.update({
        "fcs_sandbox2": str(a.fcs), "environment": names, "setpoint_taken": taken,
        "ready_after_s": ready_s, "first_step_after_s": first_step_s,
        "wall_s_from_step1": wall_s, "gate_wall_s": gate_wall_s, "epoch0": epoch0,
        **processes,
    })
    result["node_log_errors"], result["node_log_warnings"] = log_errors, log_warnings
    return result


def _log_counts(log: Path) -> tuple[int, int]:
    """The count of ERROR lines and of WARN lines of the ROS log in the log of the node."""
    lines = log.read_text().splitlines()
    return sum("[ERROR]" in line for line in lines), sum("[WARN]" in line for line in lines)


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
    states_all = [m for m in _from_t0(got["/fcs/mpc/state"][marks["/fcs/mpc/state"]:])
                  if m.t_ns <= total_ns]
    state_by_seq, state_copies = _first_by(states_all, lambda m: round(m.t_ns / period_ns))
    setpoints_all = [m for m in _from_t0(got["/fcs/mpc/setpoint"][marks["/fcs/mpc/setpoint"]:])
                     if m.t_ns <= total_ns]
    setpoint_by_seq, setpoint_copies = _first_by(setpoints_all, lambda m: int(m.state_seq))
    commands = [m for _, m in got["/fcs/actuators/command"][marks["/fcs/actuators/command"]:]
                if m.epoch == 1 and round((m.stamp.sec + m.stamp.nanosec / 1e9) / dt_s) <= steps]
    after = [array for _, array in got["/diagnostics"][marks["/diagnostics"]:]]
    modes = [(int(_values(st)["step"]), st.message) for array in after for st in array.status
             if st.name == MODE_NAME and _values(st).get("epoch") == "1"]
    node_messages = [(_level(st), st.message, _values(st)) for array in after
                     for st in array.status if st.name == STATUS_NAME]

    # --- item 1: height and pitch in the measured span ----------------------------------------
    span = [state_by_seq[s] for s in range(first_seq, last_seq + 1) if s in state_by_seq]
    span_missing = (last_seq - first_seq + 1) - len(span)
    heights = [-float(m.x[2]) for m in span]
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
        hs_ = [-float(m.x[2]) for m in rows]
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
        "truth": [[s, [float(v) for v in m.position_ned_m], [float(v) for v in m.quaternion_wxyz],
                   [float(v) for v in m.velocity_body_ms], [float(v) for v in m.rate_body_rads],
                   [float(v) for v in m.command_values],
                   m.stamp.sec * 10**9 + m.stamp.nanosec, int(m.epoch), int(m.command_active),
                   list(m.command_names)]
                  for s, m in sorted(truth_by_step.items())],
    }
    # `solve_time_us` (index 2) is wall time: out of the digest of a setpoint.
    digests = {"truth": [_digest(row) for row in series["truth"]],
               "setpoint": [_digest([*row[:2], *row[3:]]) for row in series["setpoint"]]}

    return {
        "run": str(a.run), "label": a.label, "settle_s": a.settle, "seconds": a.seconds,
        "dt_s": dt_s, "period_s": period_s, "steps": steps,
        "measured_seqs": [first_seq, last_seq],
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


def gate_compare(a: argparse.Namespace) -> dict[str, Any]:
    """The true states and the setpoints of two results of `first-loop` (module docstring)."""
    first, second = (json.loads(Path(p).read_text()) for p in a.results)
    out: dict[str, Any] = {"results": [str(p) for p in a.results]}
    for kind in ("truth", "setpoint"):
        d1, d2 = first["digests"][kind], second["digests"][kind]
        differ = [i for i, (x, y) in enumerate(zip(d1, d2, strict=False)) if x != y]
        rows1, rows2 = first["series"][kind], second["series"][kind]
        largest: dict[str, float] = {}
        for r1, r2 in zip(rows1, rows2, strict=False):
            fields = (("position_m", "quaternion", "velocity_ms", "rate_rads", "command",
                       "stamp_ns", "epoch", "command_active", "command_names")
                      if kind == "truth" else ("status", "solve_time_us", "u", "t_ns", "n_u"))
            for name, v1, v2 in zip(fields, r1[1:], r2[1:], strict=True):
                if kind == "setpoint" and name == "solve_time_us":
                    continue  # wall time
                if name == "command_names":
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


def main() -> int:
    signal.signal(signal.SIGTERM, _stop)
    ap = argparse.ArgumentParser(description=(__doc__ or "").split("\n\n")[0])
    ap.add_argument("gate", choices=("first-loop", "compare", "reevaluate"))
    ap.add_argument("results", nargs="*", type=Path,
                    help="compare: the two result files; reevaluate: one result file")
    ap.add_argument("--folder", type=Path, required=True,
                    help="the folder of the results, outside the repository")
    ap.add_argument("--run", type=Path, default=RUN_FILE)
    ap.add_argument("--label", default="run")
    ap.add_argument("--settle", type=float, default=SETTLE_S)
    ap.add_argument("--seconds", type=float, default=SECONDS)
    ap.add_argument("--agreement", default=None,
                    help="the result of the agreement test with the model file (item 5)")
    a = ap.parse_args()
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
    a.run = a.run.resolve()
    a.fcs = Path(os.environ.get("FCS_SANDBOX2", str(FCS_SANDBOX2))).resolve()
    import rclpy

    with router():
        rclpy.init()
        try:
            result = gate_first_loop(a)
        finally:
            rclpy.try_shutdown()
    out = a.folder / f"first_loop_{a.label}.json"
    out.write_text(json.dumps(result))
    hidden = ("model_values", "series", "digests", "processes", "environment")
    print(json.dumps({k: v for k, v in result.items() if k not in hidden}, indent=1))
    print(f"wrote {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
