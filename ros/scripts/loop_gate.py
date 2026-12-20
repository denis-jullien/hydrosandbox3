"""The gates of the closed loop in three processes (ROS node design 5.2, 6 and 7; plan task 10).

    HS_STORE=<store> systemd-run --user --scope -q -p MemoryMax=12G -p MemorySwapMax=0 \
        pixi run -e ros python ros/scripts/loop_gate.py <gate> --folder <gate folder> [...]

Each gate starts its own zenoh router on a free TCP port of 127.0.0.1 (as `ros/tests/conftest.py`)
and `ros2 launch hs_plant loop.launch.py` in a new process group: the plant node, the M7 stand-in
node and the trim controller, each in its own process. At the end: SIGINT to `ros2 launch`,
SIGKILL to the group after 20 s, then the router stops. The result is JSON in `--folder`.

The run file: the run file of the MiniPOC (`vessels/minipoc/plant.py`, it needs `HS_STORE`).
The gates `loop`, `start` and `first-step` take another one with `--run FILE`; the gates
`realtime` and `lockstep` refuse it (their constants are those of the MiniPOC). The gates
`realtime` and `first-step` write small run files in `--folder` that load the run file and change
only the controller period or the sea (`dataclasses.replace`). The seas are those of
`scripts/plant_gate.py`. The gates `loop` and `realtime` first load the run one time in a new
process of this environment (`_run_facts`): it gives the step, the trim height, the count of
states and the time constants of the actuators. The gate `realtime` takes the trim height from
it (the centre of the band of `left_s`), so the gate has no copy of the height of the run file.
That load also compiles the Warp kernels and keeps the trim in the store before the three
processes start, so the start times of `loop` and `realtime` are not those of a cold start (the
gate `loop` gives no start time for a comparison).

Gates:

- `realtime --period S [--sea gate450] [--change-at T]`: `mode:=realtime`, factor 1. When the
  three nodes are up and the plant made a step (a `PlantTruth` with `step > 0`), the gate calls
  `/fcs/plant/reset` (so the stand-in starts in fallback with the controller up, and the craft
  starts again from the trim: before the reset the craft flew the fallback while the controller
  came up, and can be far from the trim), then measures `--seconds` of sim time of
  that epoch. The wait for a step keeps the first step of the plant process (about 160 ms, a
  cost of the first step of a process, not of a reset) out of the measured epoch. The gate
  subscribes to `/fcs/plant/truth` only for that wait and deletes the subscription before the
  reset. The numbers come from the status "timing" of the plant on `/diagnostics` (counts,
  sums, the largest step since the message before) and from the status "mode" of the stand-in.
  The height of the body comes from `/fcs/mpc/state` (`x[2]`, the down position, float32): in
  the measured epoch the gate subscribes to no topic of the plant other than `/diagnostics`, so
  the publish time has the subscribers of the loop only. `--change-at T`: at sim time T the gate
  publishes the sea `other450` on `/fcs/sea` (a fade of 5 s from the sea of that instant).
- `lockstep --seconds S`: `mode:=lockstep`; `S` of sim time in epoch 0, `/fcs/plant/reset`, `S`
  in epoch 1. The true state of each step and each sample of each sensor topic up to one step
  before the end: bit equal or not (the serialized messages, epoch set to 0). The sim time per
  wall time of each epoch.
- `start [--cache DIR] [--store DIR]`: the wall time from `ros2 launch` (lockstep) to the first
  step; with `--cache`, `WARP_CACHE_PATH=DIR` for the three processes (an empty folder: the
  start with no kernel in the Warp cache); with `--store`, `HS_STORE=DIR` (a store with the drag
  tables and no kept trim: each process solves the trim).
- `loop --seconds S`: `mode:=lockstep`, one epoch of `S` of sim time (SiFly design R-5). For
  each step: the true state (`/fcs/plant/truth`) and the actuator state (`/fcs/actuators/state`);
  each command (`/fcs/actuators/command`), each state (`/fcs/mpc/state`) and the status "mode"
  of the stand-in. Result: the count of states of the run file and each `n_x` on the wire, the
  largest panel (turned thing) rate and shaft acceleration, each by two rules from the published
  angles and speeds of the steps (`_first_order_rates`; a thing with no actuator moves at once
  and gets the first rule only), the largest shaft power `2 pi n Q` (Q
  from the open-water record of the craft by `sim.propulsion.propeller_loads`, computed after the
  run in a new process, `_powers`), the count of commands with no answer (`answers_step` -1),
  the count of fallback commands (the values of the command of the trim) and the step of the
  last one, and the height and the pitch at the end. The commands and the statuses count only
  to step `S / dt` (by their stamps). A stated limit: no message gives the mode of the stand-in
  for each command, so a fallback command is found by its values; a controller that sends the
  values of the trim exactly (in float32) is counted as a fallback.
- `first-step [--period S]`: `mode:=realtime`, factor 1, no reset: the first real steps of the
  plant process (the warm step of ruling P19 is before them). From the status "timing" of the
  plant on `/diagnostics`: `worst_step_ms` of the first message after step 1 (the change of the
  notes at step 1 sends it; with the rate limit of ruling P20 that message can be held up to
  0.1 s and then holds more steps: the field `first_message_steps` says how many), and the
  largest `worst_step_ms` up to step `FIRST_STEPS`.
"""

from __future__ import annotations

import argparse
import itertools
import json
import math
import os
import re
import signal
import socket
import subprocess
import sys
import time
from collections import Counter
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
RUN_FILE = ROOT / "vessels" / "minipoc" / "plant.py"
"""The default of `--run`, and the run file of the gates `realtime` and `lockstep`."""
DT_S = 0.005  # the step of the solve of the run file (vessels/minipoc/minipoc.py, `dt_s`)
STOP_S = 20.0  # the longest wait for the processes after SIGINT (no source)
START_LIMIT_S = 400.0  # the longest wait for the first step (no source; a cold start was 103 s)
BAND_M = 0.05  # "in flight": the down position within 0.05 m of the trim (no source)
FADE_S = 5.0  # the default `sea_fade_s` of the plant node (hs_plant/plant_node.py)
DEPTH = 10000  # the queue of a probe subscription in real time (no source: holds all messages)
DEEP_DEPTH = 50000  # the queue of a probe subscription in lockstep (no source: as DEPTH)
START_DEPTH = 1000  # the queue of the probe of the start gate (no source: as DEPTH)
ROUTER_WAIT_S = 10.0  # the longest wait for the zenoh router (no source)
SERVICE_WAIT_S = 30.0  # the longest wait for a service, its answer, a message (no source)
FIRST_STEPS = 200  # the steps of the gate `first-step`: 1 s of sim time at 5 ms (no source)


_FACTS = """
import json, sys
import hydrosandbox as hs
from hydrosandbox.plant import load_run
run = load_run(sys.argv[1])
sim = run.simulator
craft = sim.craft
taus = {thing.name: act.time_constant_s for act in craft.actuators for thing in act.drives}
print("FACTS " + json.dumps({
    "dt_s": sim.solve.dt_s, "height_m": float(run.trim[hs.flight.height]),
    "time_constants_s": taus, "n_x": len(run.states)}))
"""
"""The code of `_run_facts` (a new process of this environment)."""

_POWERS = """
import json, sys
import numpy as np
from hydrosandbox.definition.craft import frame_tree_of
from hydrosandbox.plant import load_run
from hydrosandbox.sim.propulsion import propeller_items, propeller_loads
run = load_run(sys.argv[1])
craft = run.simulator.craft
items = propeller_items(craft)
frames = frame_tree_of(craft)
density = run.simulator.solve.density_kgm3
rows = json.load(open(sys.argv[2]))
out = []
for row in rows:
    speeds = {item.prop.speed: row["speeds"][item.prop.name] for item in items}
    loads, _ = propeller_loads(items, frames, np.array(row["nu"]), {}, speeds, density)
    out.append({load.propeller: [load.thrust_n, load.torque_nm, load.power_w,
                                 load.advance_ratio] for load in loads})
print("POWERS " + json.dumps(out))
"""
"""The code of `_powers` (a new process of this environment). The joint angles are empty: the
loads of a propeller on a joint frame are not made here (the SiFly propeller is on the body)."""


def _in_new_process(code: str, mark: str, *arguments: str) -> Any:
    """Run `code` with `arguments` in a new Python process of this environment and give the JSON
    of its output line that starts with `mark`. The process ends before the gate goes on, so it
    holds no GPU memory after it."""
    done = subprocess.run([sys.executable, "-c", code, *arguments], check=False,
                          capture_output=True, text=True)
    for line in done.stdout.splitlines():
        if line.startswith(mark + " "):
            return json.loads(line[len(mark) + 1:])
    raise RuntimeError(f"no {mark} line (exit {done.returncode}):\n{done.stdout}\n{done.stderr}")


def _run_facts(run: Path) -> dict[str, Any]:
    """The step `dt_s`, the trim height `height_m` (m), the time constant of the actuator of
    each moved thing (`time_constants_s`) and the count of states `n_x` of the run file `run`."""
    return _in_new_process(_FACTS, "FACTS", str(run))


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


@contextmanager
def router() -> Iterator[str]:
    """A zenoh router on a free port; this process and its children connect only to it."""
    port = _free_port()
    endpoint = f"tcp/127.0.0.1:{port}"
    binary = Path(sys.prefix) / "lib" / "rmw_zenoh_cpp" / "rmw_zenohd"
    process = subprocess.Popen(
        [str(binary)],
        env=dict(os.environ, ZENOH_CONFIG_OVERRIDE=f'listen/endpoints=["{endpoint}"]'),
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        end = time.monotonic() + ROUTER_WAIT_S
        while True:
            try:
                socket.create_connection(("127.0.0.1", port), timeout=0.2).close()
                break
            except OSError:
                if time.monotonic() > end:
                    raise RuntimeError(f"the zenoh router did not start on {endpoint}") from None
                time.sleep(0.05)
        os.environ["ZENOH_CONFIG_OVERRIDE"] = f'connect/endpoints=["{endpoint}"]'
        yield endpoint
    finally:
        process.terminate()
        try:
            process.wait(timeout=5.0)  # no source
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait()


@contextmanager
def launched(log: Path, *arguments: str, env: dict[str, str] | None = None
             ) -> Iterator[subprocess.Popen[bytes]]:
    """`ros2 launch hs_plant loop.launch.py <arguments>` in a new process group."""
    with log.open("w") as out:
        process = subprocess.Popen(
            ["ros2", "launch", "hs_plant", "loop.launch.py", *arguments],
            env=env if env is not None else os.environ, stdout=out, stderr=subprocess.STDOUT,
            start_new_session=True)
    try:
        yield process
    finally:
        process.send_signal(signal.SIGINT)
        try:
            process.wait(timeout=STOP_S)
        except subprocess.TimeoutExpired:
            pass
        try:
            os.killpg(process.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        process.wait()


def run_file(folder: Path, name: str, run: Path, period_s: float | None = None,
             sea: str | None = None) -> Path:
    """A run file in `folder` that loads `run` (module docstring)."""
    changes = []
    if period_s is not None:
        changes.append(f"controller_period_s={period_s!r}")
    if sea is not None:
        changes.append(f"sea=plant_gate.seas()[{sea!r}]")
    path = folder / f"{name}.py"
    path.write_text(
        f'"""A run of the plant gates (ros/scripts/loop_gate.py): {run.name} with '
        f'{", ".join(changes) or "no change"}."""\n'
        "import dataclasses\nimport sys\n\n"
        f"sys.path.insert(0, {str(ROOT / 'scripts')!r})\n"
        "import plant_gate  # noqa: E402\n\n"
        "from hydrosandbox.plant import load_run  # noqa: E402\n\n"
        f"run = dataclasses.replace(load_run({str(run)!r}), {', '.join(changes)})\n")
    return path


def _keeper(keep: list[tuple[float, Any]]) -> Callable[[Any], None]:
    """A callback that keeps each message with the steady time of its arrival."""
    def keep_message(message: Any) -> None:
        keep.append((time.monotonic(), message))
    return keep_message


class Probe:
    """A node that keeps the messages of some topics, in the order of arrival."""

    def __init__(self, topics: dict[str, tuple[type, Any]]) -> None:
        from rclpy.executors import SingleThreadedExecutor
        from rclpy.node import Node

        self.node = Node("hs_plant_gate")
        self.got: dict[str, list[tuple[float, Any]]] = {}
        for topic, (kind, qos) in topics.items():
            self.got[topic] = []
            self.node.create_subscription(kind, topic, _keeper(self.got[topic]), qos)
        self.executor = SingleThreadedExecutor()
        self.executor.add_node(self.node)

    def spin_until(self, condition: Callable[[], bool], limit_s: float, what: str,
                   process: subprocess.Popen[bytes] | None = None, log: Path | None = None
                   ) -> float:
        start = time.monotonic()
        while not condition():
            if process is not None and process.poll() is not None:
                raise RuntimeError(f"ros2 launch stopped while it waited for {what}:\n"
                                   f"{log.read_text() if log else ''}")
            if time.monotonic() - start > limit_s:
                raise RuntimeError(f"no {what} after {limit_s} s")
            self.executor.spin_once(timeout_sec=0.01)
        return time.monotonic() - start

    def reset(self) -> None:
        from std_srvs.srv import Trigger

        client = self.node.create_client(Trigger, "/fcs/plant/reset")
        if not client.wait_for_service(timeout_sec=SERVICE_WAIT_S):
            raise RuntimeError("no /fcs/plant/reset service")
        future = client.call_async(Trigger.Request())
        self.spin_until(future.done, SERVICE_WAIT_S, "answer of /fcs/plant/reset")

    def close(self) -> None:
        self.executor.shutdown()
        self.node.destroy_node()


def _values(status: Any) -> dict[str, str]:
    return {kv.key: kv.value for kv in status.values}


def _seconds(stamp: Any) -> float:
    return stamp.sec + stamp.nanosec / 1e9


def _nodes_up(probe: Probe) -> bool:
    """True when the three node names exist and the controller subscribes to `/fcs/mpc/state`.
    A node name exists before the `load_run` of its node ends, so the plant can have made no step
    yet (the realtime gate then waits for a step)."""
    names = set(probe.node.get_node_names())
    return ({"hs_plant", "hs_m7_standin", "hs_trim_controller"} <= names
            and probe.node.count_subscribers("/fcs/mpc/state") >= 2)  # controller and probe


def gate_seas() -> Any:
    """The module `scripts/plant_gate.py` (its `seas()`: the seas of the gates by name)."""
    sys.path.insert(0, str(ROOT / "scripts"))
    import plant_gate

    return plant_gate


def sea_message(sea: Any) -> Any:
    """The `SeaTable` message of the sea `sea` (`hs.Sea`; deep water)."""
    from hs_interfaces.msg import SeaTable

    return SeaTable(amplitude_m=sea.amplitude_m.tolist(), omega_rads=sea.omega_rads.tolist(),
                    toward_rad=sea.toward_rad.tolist(), phase_rad=sea.phase_rad.tolist(),
                    depth_m=math.nan)


def plant_time(arrays: list[tuple[float, Any]]) -> float:
    """The largest sim time (the stamp) of the messages of `/diagnostics` in `arrays` that hold
    the status "timing" of the plant (0 with none)."""
    times = [_seconds(m.header.stamp) for _, m in arrays
             if any(s.name == "hs_plant: timing" for s in m.status)]
    return max(times, default=0.0)


def gate_realtime(a: argparse.Namespace) -> dict[str, Any]:
    from diagnostic_msgs.msg import DiagnosticArray
    from hs_interfaces.msg import PlantTruth, SeaTable
    from product_interfaces.msg import MpcState
    from rclpy.qos import DurabilityPolicy, QoSProfile, ReliabilityPolicy

    plant_gate = gate_seas()

    deep = QoSProfile(depth=DEPTH, reliability=ReliabilityPolicy.RELIABLE)
    name = f"realtime_{a.label}"
    path = run_file(a.folder, f"run_{a.label}", RUN_FILE, period_s=a.period, sea=a.sea)
    trim_down_m = -_run_facts(path)["height_m"]  # the down position of the body at the trim
    log = a.folder / f"{name}.launch.log"
    probe = Probe({"/diagnostics": (DiagnosticArray, deep), "/fcs/mpc/state": (MpcState, deep)})
    seas_pub = probe.node.create_publisher(
        SeaTable, "/fcs/sea", QoSProfile(depth=1, reliability=ReliabilityPolicy.RELIABLE,
                                         durability=DurabilityPolicy.TRANSIENT_LOCAL))
    try:
        with launched(log, f"run:={path}", "mode:=realtime", "realtime_factor:=1.0") as process:
            up_s = probe.spin_until(lambda: _nodes_up(probe), START_LIMIT_S, "three nodes",
                                    process, log)
            probe.spin_until(lambda: bool(probe.got["/diagnostics"]), SERVICE_WAIT_S,
                             "diagnostics", process, log)
            # A step of the plant before the reset: the first step of the process is slow.
            stepped = [False]

            def on_truth(message: Any) -> None:
                stepped[0] = stepped[0] or message.step > 0

            truths = probe.node.create_subscription(  # depth 10: one true state is enough
                PlantTruth, "/fcs/plant/truth", on_truth, 10)
            first_step_s = probe.spin_until(lambda: stepped[0], START_LIMIT_S,
                                            "a step of the plant", process, log)
            probe.node.destroy_subscription(truths)
            # The count of states before the reset call: the probe spins while it waits for the
            # answer, so the state at t_ns 0 of the new epoch can arrive before the answer (seen
            # 2 times in 3 runs with the desk page open, 2026-12-18). The states between this
            # count and the reset are usually of epoch 0 after its first step (t_ns > 0), so the
            # first state at t_ns 0 after the count is usually the start of the measured epoch.
            # This waits only for a step > 0, so a late state of epoch 0 at t_ns 0 can still come
            # after the count (the SiFly gate saw such states and uses `_epoch1_start`); that
            # changes only the void check and `left_s`, which gave 7.08 s in each run with the
            # trim of 2026-12-15 (body origin at 0.15 m) and 6.0 s in one run with the trim of
            # the run file of 2026-12-20 (body origin at 0.065 m).
            reset_state_index = len(probe.got["/fcs/mpc/state"])
            probe.reset()
            reset_index = len(probe.got["/diagnostics"])
            changed = False

            def done() -> bool:
                nonlocal changed
                now = plant_time(probe.got["/diagnostics"][reset_index:])
                if a.change_at is not None and not changed and now >= a.change_at:
                    seas_pub.publish(sea_message(plant_gate.seas()["other450"]))
                    changed = True
                return now >= a.seconds

            # No source: four times the sim time and one minute, far above the 61 s of wall
            # time of a 60 s run.
            wall_s = probe.spin_until(done, a.seconds * 4 + 60, f"{a.seconds} s of sim time",
                                      process, log)
            gpu = subprocess.run(
                ["nvidia-smi", "--query-compute-apps=pid,used_memory", "--format=csv,noheader"],
                check=False, capture_output=True, text=True).stdout
    finally:
        probe.close()
    result = _realtime_result(a, probe, reset_index, reset_state_index, up_s, wall_s, gpu,
                              trim_down_m=trim_down_m)
    result["first_step_before_reset_after_s"] = first_step_s
    return result


def _realtime_result(a: argparse.Namespace, probe: Probe, reset_index: int,
                     reset_state_index: int, up_s: float, wall_s: float, gpu: str, *,
                     trim_down_m: float,
                     windows: dict[str, tuple[float, float]] | None = None) -> dict[str, Any]:
    """The result of a realtime run. `trim_down_m`: the down position of the body at the trim of
    the run file (minus its `height_m` of `_run_facts`), the centre of the band of
    `in_band_until_s`. `windows`: more windows of the
    steps by name (`(from_s, to_s)` of sim time), added to the result under their names."""
    timing: list[tuple[float, dict[str, str]]] = []  # (sim time, values), epoch 1
    modes: list[tuple[int, str]] = []  # (step, message) of the stand-in, epoch 1
    notes: list[tuple[float, str]] = []
    base: dict[str, str] | None = None
    for _, array in probe.got["/diagnostics"][reset_index:]:
        for status in array.status:
            if status.name == "hs_plant: notes":
                notes.append((_seconds(array.header.stamp), status.message))
            if status.name == "hs_plant: timing":
                values = _values(status)
                if base is None:
                    base = values  # the first message after the reset: the base of the sums
                else:
                    timing.append((_seconds(array.header.stamp), values))
            if status.name == "hs_m7_standin: mode":
                v = _values(status)
                if v.get("epoch") == "1":
                    modes.append((int(v["step"]), status.message))
    if base is None or not timing:
        raise RuntimeError("no timing status after the reset")

    def window(lo: float, hi: float) -> dict[str, Any]:
        """The steps between the last message at or before `lo` and the last at or before `hi`
        (the base message counts as at time 0). With no timing message in `(0, hi]` the window
        has 0 steps and NaN means (before, such a window raised `IndexError`)."""
        rows = [(t, v) for t, v in [(0.0, base), *timing] if t <= hi]
        before = [v for t, v in [(0.0, base), *timing] if t <= lo]
        first, last = before[-1], rows[-1][1]
        steps = int(last["steps"]) - int(first["steps"])
        inside = [v for t, v in timing if lo < t <= hi]
        worst = [float(v["worst_step_ms"]) for v in inside if v["worst_step_ms"] != "nan"]
        worst_pub = [float(v["worst_publish_ms"]) for v in inside
                     if v["worst_publish_ms"] != "nan"]
        return {
            "from_s": lo, "to_s": hi, "steps": steps,
            "late_steps": int(last["late_steps"]) - int(first["late_steps"]),
            "mean_step_ms": 1e3 * (float(last["step_total_s"]) - float(first["step_total_s"]))
            / steps if steps else math.nan,
            "mean_publish_ms": 1e3 * (float(last["publish_total_s"])
                                      - float(first["publish_total_s"])) / steps
            if steps else math.nan,
            "worst_step_ms": max(worst, default=math.nan),
            "worst_publish_ms": max(worst_pub, default=math.nan),
        }

    states = [m for _, m in probe.got["/fcs/mpc/state"][reset_state_index:]]
    start = next((i for i, m in enumerate(states) if m.t_ns == 0), None)
    if start is None:
        raise RuntimeError("no MpcState of step 0 of the measured epoch arrived at the probe")
    left_s = next((m.t_ns / 1e9 for m in states[start:] if abs(m.x[2] - trim_down_m) > BAND_M),
                  None)
    end_s = timing[-1][0]
    result: dict[str, Any] = {
        "label": a.label, "period_s": a.period, "sea": a.sea, "change_at_s": a.change_at,
        "nodes_up_after_s": up_s, "wall_s_for_the_epoch": wall_s,
        "sim_s": end_s, "whole": window(0.0, end_s),
        "in_band_until_s": left_s,
        "largest_steps": sorted(
            ([t, float(v["worst_step_ms"])] for t, v in timing if v["worst_step_ms"] != "nan"),
            key=lambda item: -item[1])[:5],  # (sim time of the message, largest step before it)
        "stand_in_modes": _changes(modes),
        "notes": _changes(notes),
        "gpu": gpu,
    }
    if left_s is not None:
        result["in_band"] = window(0.0, left_s)
        result["out_of_band"] = window(left_s, end_s)
    if a.change_at is not None:
        t = a.change_at
        result["before_fade"] = window(max(0.0, t - FADE_S), t)
        result["during_fade"] = window(t, t + FADE_S)
        result["after_fade"] = window(t + FADE_S, min(end_s, t + 2 * FADE_S))
    for key, (lo, hi) in (windows or {}).items():
        result[key] = window(lo, hi)
    return result


def _changes(items: list[tuple[Any, str]]) -> list[list[Any]]:
    """The items where the message changes (the first of each run of one message)."""
    out: list[list[Any]] = []
    for key, message in items:
        if not out or out[-1][1] != message:
            out.append([key, message])
    return out


def gate_lockstep(a: argparse.Namespace) -> dict[str, Any]:
    from hs_interfaces.msg import PlantTruth, RadarSample, Vn300Sample
    from rclpy.qos import QoSProfile, ReliabilityPolicy
    from rclpy.serialization import serialize_message

    steps = round(a.seconds / DT_S)
    cut_s = a.seconds - DT_S
    deep = QoSProfile(depth=DEEP_DEPTH, reliability=ReliabilityPolicy.RELIABLE)
    fast = QoSProfile(depth=DEEP_DEPTH, reliability=ReliabilityPolicy.BEST_EFFORT)
    sensors = {"/fcs/sensors/radar_port": (RadarSample, fast),
               "/fcs/sensors/radar_stbd": (RadarSample, fast),
               "/fcs/sensors/imu": (Vn300Sample, fast)}
    probe = Probe({"/fcs/plant/truth": (PlantTruth, deep), **sensors})
    log = a.folder / f"lockstep_{a.label}.launch.log"
    truths = probe.got["/fcs/plant/truth"]

    def at(epoch: int, step: int) -> bool:
        return any(m.epoch == epoch and m.step >= step for _, m in truths)

    try:
        with launched(log, f"run:={RUN_FILE}", "mode:=lockstep") as process:
            probe.spin_until(lambda: at(0, 1), START_LIMIT_S, "first step", process, log)
            # No source: ten times the sim time and one minute (lockstep is 1.3 sim s per wall s).
            walls = [probe.spin_until(lambda: at(0, steps), a.seconds * 10 + 60, "epoch 0",
                                      process, log)]
            end = time.monotonic() + 2.0  # the samples of the last steps (no source)
            while time.monotonic() < end:
                probe.executor.spin_once(timeout_sec=0.01)
            marks = {topic: len(probe.got[topic]) for topic in sensors}
            probe.reset()
            probe.spin_until(lambda: at(1, 1), 2 * SERVICE_WAIT_S, "first step of epoch 1",
                             process, log)
            walls.append(probe.spin_until(lambda: at(1, steps), a.seconds * 10 + 60, "epoch 1",
                                          process, log))
            end = time.monotonic() + 2.0  # as above
            while time.monotonic() < end:
                probe.executor.spin_once(timeout_sec=0.01)
    finally:
        probe.close()

    def epoch_truths(epoch: int) -> list[Any]:
        by_step = {}
        for _, m in truths:
            if m.epoch == epoch and 1 <= m.step <= steps:
                by_step.setdefault(m.step, m)
        return [by_step.get(s) for s in range(1, steps + 1)]

    def bytes_of(truth: Any) -> bytes:
        truth.epoch = 0
        return serialize_message(truth)

    first, second = epoch_truths(0), epoch_truths(1)
    missing = [sum(t is None for t in group) for group in (first, second)]
    equal_truth = (missing == [0, 0]
                   and [bytes_of(t) for t in first] == [bytes_of(t) for t in second])
    result: dict[str, Any] = {
        "seconds": a.seconds, "steps": steps, "truth_missing": missing,
        "truth_bit_equal": equal_truth,
        # From the arrival at the probe of step 1 to that of the last step of each epoch.
        "sim_s_per_wall_s": [(steps - 1) * DT_S / wall for wall in walls],
        "sensors": {},
    }
    for topic in sensors:
        got = [m for _, m in probe.got[topic]]
        groups = [got[:marks[topic]], got[marks[topic]:]]
        a_, b_ = ([serialize_message(m) for m in g if _seconds(m.stamp) <= cut_s] for g in groups)
        result["sensors"][topic] = {"samples": [len(a_), len(b_)], "bit_equal": a_ == b_}
    return result


def _first_order_rates(values: list[float], dt_s: float, tau_s: float | None
                       ) -> tuple[list[float], list[float]]:
    """Two rates of each step from the values at the steps (a published angle or speed, the
    value at step 0 first): the mean over the step, `(v_k - v_(k-1)) / dt`, and the rate at
    the start of the step, `(c - v_(k-1)) / tau`. The second holds for the law of
    `hs.FirstOrder` with a command `c` that is constant over the step,
    `v_k = c + (v_(k-1) - c) exp(-dt / tau)`, so `c - v_(k-1) = (v_k - v_(k-1)) / (1 - exp(-dt
    / tau))`: the largest rate of the step. A command clipped to the limits is the `c` of the
    law; the values hold it. `tau_s` None (a thing with no actuator, it moves at once): the
    second list is empty."""
    mean: list[float] = [(after - before) / dt_s for before, after in itertools.pairwise(values)]
    if tau_s is None:
        return mean, []
    gain = 1.0 - math.exp(-dt_s / tau_s)
    return mean, [(after - before) / (gain * tau_s)
                  for before, after in itertools.pairwise(values)]


def _powers(run: Path, folder: Path, rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The loads `[thrust_n, torque_nm, power_w, advance_ratio]` of each propeller for each row
    (`nu`, the body velocity (6,), and `speeds`, rev/s by propeller name), in a new process
    (`_POWERS`)."""
    path = folder / "powers_in.json"
    path.write_text(json.dumps(rows))
    return _in_new_process(_POWERS, "POWERS", str(run), str(path))


def _pitch_rad(quaternion_wxyz: Any) -> float:
    """The pitch of a body-to-NED quaternion (zyx Euler angles, `fossen2011` Eq. 2.40)."""
    w, x, y, z = (float(v) for v in quaternion_wxyz)
    return math.asin(max(-1.0, min(1.0, 2.0 * (w * y - x * z))))


def gate_loop(a: argparse.Namespace) -> dict[str, Any]:
    from diagnostic_msgs.msg import DiagnosticArray
    from hs_interfaces.msg import ActuatorCommand, ActuatorState, PlantTruth
    from product_interfaces.msg import MpcState
    from rclpy.qos import QoSProfile, ReliabilityPolicy

    facts = _run_facts(a.run)
    dt_s = facts["dt_s"]
    steps = round(a.seconds / dt_s)
    deep = QoSProfile(depth=DEEP_DEPTH, reliability=ReliabilityPolicy.RELIABLE)
    probe = Probe({"/fcs/plant/truth": (PlantTruth, deep),
                   "/fcs/actuators/state": (ActuatorState, deep),
                   "/fcs/actuators/command": (ActuatorCommand, deep),
                   "/fcs/mpc/state": (MpcState, deep),
                   "/diagnostics": (DiagnosticArray, deep)})
    log = a.folder / f"loop_{a.label}.launch.log"
    truths = probe.got["/fcs/plant/truth"]

    def at(step: int) -> bool:
        return any(m.epoch == 0 and m.step >= step for _, m in truths)

    try:
        with launched(log, f"run:={a.run}", "mode:=lockstep") as process:
            up_s = probe.spin_until(lambda: at(1), START_LIMIT_S, "first step", process, log)
            # No source: ten times the sim time and one minute (as the gate `lockstep`).
            wall_s = probe.spin_until(lambda: at(steps), a.seconds * 10 + 60, f"{steps} steps",
                                      process, log)
            end = time.monotonic() + 2.0  # the messages of the last steps (no source)
            while time.monotonic() < end:
                probe.executor.spin_once(timeout_sec=0.01)
            gpu = subprocess.run(
                ["nvidia-smi", "--query-compute-apps=pid,used_memory", "--format=csv,noheader"],
                check=False, capture_output=True, text=True).stdout
    finally:
        probe.close()
    by_step: dict[int, Any] = {}
    for _, m in truths:
        if m.epoch == 0 and m.step <= steps:
            by_step.setdefault(m.step, m)
    states: dict[int, dict[str, float]] = {}
    for _, m in probe.got["/fcs/actuators/state"]:
        step = round(_seconds(m.stamp) / dt_s)
        if m.epoch == 0 and step <= steps:
            states.setdefault(step, dict(zip(m.names, m.values, strict=True)))
    missing = [s for s in range(steps + 1) if s not in by_step or s not in states]
    if missing:
        raise RuntimeError(f"no truth or actuator state for {len(missing)} steps: {missing[:10]}")
    # The lockstep loop goes on in the 2 s after step `steps`: only the messages with a stamp
    # to step `steps` count (a status by the stamp of its array: the time of the record of the
    # plant). The stamp of a command is the time of the record in the fallback, else the time of
    # the state that its setpoint answers (`hydrosandbox.plant.standin`): so the commands after
    # the records of the steps after the last controller instant, up to the next setpoint, have
    # the stamp of that instant and count (`commands_per_step` shows them).
    def kept(stamp: Any) -> bool:
        return round(_seconds(stamp) / dt_s) <= steps

    commands = [m for _, m in probe.got["/fcs/actuators/command"]
                if m.epoch == 0 and kept(m.stamp)]
    fallback = [m for m in commands if list(m.values) == list(commands[0].values)]
    arrays = [array for _, array in probe.got["/diagnostics"] if kept(array.header.stamp)]
    modes = [(int(_values(st)["step"]), st.message) for array in arrays
             for st in array.status if st.name == "hs_m7_standin: mode"
             and _values(st).get("epoch") == "0"]
    things: dict[str, Any] = {}
    for key in states[0]:
        name, kind = key.rsplit(".", 1)
        series = [states[s][key] for s in range(steps + 1)]
        # A thing with no actuator has no time constant (it moves at once).
        mean, start = _first_order_rates(series, dt_s, facts["time_constants_s"].get(name))
        at_mean = max(range(steps), key=lambda k: abs(mean[k]))
        things[name] = {
            "kind": kind, "first": series[0], "last": series[-1],
            "largest_mean_rate": [abs(mean[at_mean]), at_mean + 1],
            "largest_start_rate": None,
        }
        if start:
            at_start = max(range(steps), key=lambda k: abs(start[k]))
            things[name]["largest_start_rate"] = [abs(start[at_start]), at_start + 1]
    rows = [{"nu": [*by_step[s].velocity_body_ms, *by_step[s].rate_body_rads],
             "speeds": {key.rsplit(".", 1)[0]: value for key, value in states[s].items()
                        if key.endswith(".speed")}} for s in range(steps + 1)]
    powers = _powers(a.run, a.folder, rows)
    largest: dict[str, Any] = {}
    for s, loads in enumerate(powers):
        for name, (thrust, torque, power, ratio) in loads.items():
            if name not in largest or power > largest[name]["power_w"]:
                largest[name] = {"power_w": power, "step": s, "thrust_n": thrust,
                                 "torque_nm": torque, "advance_ratio": ratio}
    last = by_step[steps]
    return {
        "run": str(a.run), "seconds": a.seconds, "steps": steps, "dt_s": dt_s,
        "first_step_after_s": up_s, "wall_s": wall_s,
        "trim_height_m": facts["height_m"],
        # The count of states of the run file, and each `n_x` of the states on `/fcs/mpc/state`
        # (all messages, also those after step `steps`).
        "n_x": facts["n_x"],
        "state_n_x": sorted({int(m.n_x) for _, m in probe.got["/fcs/mpc/state"]}),
        "height_end_m": -float(last.position_ned_m[2]),
        "pitch_end_deg": math.degrees(_pitch_rad(last.quaternion_wxyz)),
        "height_step0_m": -float(by_step[0].position_ned_m[2]),
        "pitch_step0_deg": math.degrees(_pitch_rad(by_step[0].quaternion_wxyz)),
        "things": things,
        "power_at_step0": powers[0],
        "largest_power": largest,
        "commands": len(commands),
        # The plant sends the record of step 0 again while it waits for the first command, and
        # the stand-in answers each record: the commands with the stamp of step 0.
        "commands_at_step0": sum(round(_seconds(m.stamp) / dt_s) == 0 for m in commands),
        # The count of commands at each stamp step: {commands at one step: steps}, and the steps
        # with more than two commands (the first 20).
        "commands_per_step": dict(Counter(Counter(round(_seconds(m.stamp) / dt_s)
                                                  for m in commands).values())),
        "steps_with_more": sorted(k for k, n in Counter(round(_seconds(m.stamp) / dt_s)
                                                        for m in commands).items() if n > 2)[:20],
        # `answers_step` -1: no setpoint answered a state of the epoch yet (ruling P1).
        "unanswered_commands": sum(m.answers_step == -1 for m in commands),
        "answered_commands": sum(m.answers_step >= 0 for m in commands),
        # The fallback (the mode of the firmware, `StandIn.in_fallback`) sends the command of the
        # trim; out of it the stand-in sends the float32 values of the setpoint. So a command
        # with the values of the first command (sent with no setpoint) is a fallback command.
        # A stated limit: no message gives the mode of each command, so a controller that sends
        # values equal to those of the trim (exact in float32) makes this count too large.
        "fallback_commands": len(fallback),
        "last_fallback_step": max((round(_seconds(m.stamp) / dt_s) for m in fallback),
                                  default=None),
        "stand_in_modes": _changes(modes),
        # The notes of the plant on `/diagnostics` (at most 10 messages per second, ruling P20,
        # so a short note can be missed), the step numbers written as N: the count of messages.
        "plant_notes": dict(Counter(re.sub(r"\d+", "N", st.message)
                                    for array in arrays
                                    for st in array.status if st.name == "hs_plant: notes")),
        "truth_series": [[s, -float(by_step[s].position_ned_m[2]),
                          math.degrees(_pitch_rad(by_step[s].quaternion_wxyz))]
                         for s in range(0, steps + 1, max(1, steps // 50))],
        "gpu": gpu,
    }


def gate_start(a: argparse.Namespace) -> dict[str, Any]:
    from hs_interfaces.msg import PlantTruth
    from rclpy.qos import QoSProfile, ReliabilityPolicy

    env = dict(os.environ)
    if a.cache is not None:
        a.cache.mkdir(parents=True, exist_ok=True)
        env["WARP_CACHE_PATH"] = str(a.cache)
    if a.store is not None:
        env["HS_STORE"] = str(a.store)
    probe = Probe({"/fcs/plant/truth": (PlantTruth, QoSProfile(
        depth=START_DEPTH, reliability=ReliabilityPolicy.RELIABLE))})
    log = a.folder / f"start_{a.label}.launch.log"
    entries_before = len(list(a.cache.iterdir())) if a.cache is not None else None
    try:
        started = time.monotonic()
        with launched(log, f"run:={a.run}", "mode:=lockstep", env=env) as process:
            probe.spin_until(lambda: any(m.step > 0 for _, m in probe.got["/fcs/plant/truth"]),
                             START_LIMIT_S, "first step", process, log)
            first_step_s = time.monotonic() - started
    finally:
        probe.close()
    return {"label": a.label, "cache": str(a.cache) if a.cache else None,
            "store": env.get("HS_STORE"),
            "cache_entries_before": entries_before,
            "cache_entries_after": len(list(a.cache.iterdir())) if a.cache else None,
            "first_step_after_s": first_step_s}


def gate_first_step(a: argparse.Namespace) -> dict[str, Any]:
    from diagnostic_msgs.msg import DiagnosticArray
    from rclpy.qos import QoSProfile, ReliabilityPolicy

    deep = QoSProfile(depth=DEPTH, reliability=ReliabilityPolicy.RELIABLE)
    path = run_file(a.folder, f"run_{a.label}", a.run, period_s=a.period)
    log = a.folder / f"first_step_{a.label}.launch.log"
    probe = Probe({"/diagnostics": (DiagnosticArray, deep)})

    def timings() -> list[dict[str, str]]:
        return [_values(status) for _, array in probe.got["/diagnostics"]
                for status in array.status if status.name == "hs_plant: timing"]

    try:
        with launched(log, f"run:={path}", "mode:=realtime", "realtime_factor:=1.0") as process:
            probe.spin_until(lambda: any(int(v["steps"]) >= FIRST_STEPS for v in timings()),
                             START_LIMIT_S, f"{FIRST_STEPS} steps", process, log)
    finally:
        probe.close()
    stepped = [v for v in timings() if int(v["steps"]) >= 1]
    first = stepped[0]
    warm = [line for line in log.read_text().splitlines() if "warm step:" in line]
    return {"label": a.label, "period_s": a.period,
            "first_message_steps": int(first["steps"]),
            "first_message_worst_step_ms": float(first["worst_step_ms"]),
            "largest_worst_step_ms": max(float(v["worst_step_ms"]) for v in stepped
                                         if v["worst_step_ms"] != "nan"),
            "messages": len(stepped), "late_steps": int(stepped[-1]["late_steps"]),
            "steps": int(stepped[-1]["steps"]), "warm_log": warm}


def main() -> int:
    ap = argparse.ArgumentParser(description=(__doc__ or "").split("\n\n")[0])
    ap.add_argument("gate", choices=("realtime", "lockstep", "loop", "start", "first-step"))
    ap.add_argument("--folder", type=Path, required=True)
    ap.add_argument("--run", type=Path, default=RUN_FILE,
                    help="the run file (default: the run file of the MiniPOC)")
    ap.add_argument("--label", default="run")
    ap.add_argument("--seconds", type=float, default=60.0)
    ap.add_argument("--period", type=float, default=None)
    ap.add_argument("--sea", default=None)
    ap.add_argument("--change-at", type=float, default=None)
    ap.add_argument("--cache", type=Path, default=None)
    ap.add_argument("--store", type=Path, default=None)
    a = ap.parse_args()
    a.run = a.run.resolve()
    if a.gate in ("realtime", "lockstep") and a.run != RUN_FILE.resolve():
        ap.error(f"the gate {a.gate} runs the run file of the MiniPOC only (its constants)")
    a.folder.mkdir(parents=True, exist_ok=True)
    import rclpy

    gates = {"realtime": gate_realtime, "lockstep": gate_lockstep, "loop": gate_loop,
             "start": gate_start, "first-step": gate_first_step}
    with router():
        rclpy.init()
        try:
            result = gates[a.gate](a)
        finally:
            rclpy.try_shutdown()
    out = a.folder / f"{a.gate}_{a.label}.json"
    out.write_text(json.dumps(result, indent=1))
    print(json.dumps({k: v for k, v in result.items() if k not in ("gpu", "truth_series")},
                     indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
