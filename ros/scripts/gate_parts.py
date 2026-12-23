"""The parts that the gate scripts share (`vessel_loop_gate.py`, `desk_gate.py`,
`burst_probe.py`): the zenoh router, the launch of the plant, the probe node, the step times of
the plant from `/diagnostics`, and the flight of the plant alone. This file is not a gate.

The router is on a free TCP port of 127.0.0.1 (as `ros/tests/conftest.py`). The launch is
`ros2 launch hs_plant loop.launch.py` in a new process group: the plant node. At the end: SIGINT to
`ros2 launch`, SIGKILL to the group after 20 s, then the router stops.

The flight of the plant alone (`fly_trim`): the MiniPOC run file (`RUN_FILE`, it needs `HS_STORE`)
in real time at factor 1, with no controller. A plant with no command waits at step 0, so the
probe sends one command for each epoch: the command of the trim, which the true state of step 0
holds (`PlantTruth.command_values`). The plant holds that command to the end of the epoch
(`command_active` is false and the note is "command stale" after 0.2 s). The command has no
feedback, so the craft leaves the trim after some seconds: the flight measures the times of the
plant, not a controller. The order:

1. The launch, then a step of the plant in epoch 0. This keeps the first steps of the process out
   of the measured epoch.
2. `/fcs/plant/reset`, then `seconds` of sim time of epoch 1.

The step times come from the status "timing" of the plant on `/diagnostics` (counts, sums, the
largest step since the message before; `step_times`).
"""

from __future__ import annotations

import json
import math
import os
import signal
import socket
import subprocess
import sys
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
RUN_FILE = ROOT / "vessels" / "minipoc" / "plant.py"
"""The run file of the plant alone."""
STOP_S = 20.0  # the longest wait for the processes after SIGINT (no source)
START_LIMIT_S = 400.0  # the longest wait for the first step (no source; a cold start was 103 s)
BAND_M = 0.05  # "in flight": the down position within 0.05 m of the trim (no source)
FADE_S = 5.0  # the default `sea_fade_s` of the plant node (hs_plant/plant_node.py)
DEPTH = 10000  # the queue of a probe subscription in real time (no source: holds all messages)
DEEP_DEPTH = 50000  # the queue of a probe subscription in lockstep (no source: as DEPTH)
ROUTER_WAIT_S = 10.0  # the longest wait for the zenoh router (no source)
SERVICE_WAIT_S = 30.0  # the longest wait for a service, its answer, a message (no source)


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
def launched(log: Path, *arguments: str) -> Iterator[subprocess.Popen[bytes]]:
    """`ros2 launch hs_plant loop.launch.py <arguments>` in a new process group."""
    with log.open("w") as out:
        process = subprocess.Popen(
            ["ros2", "launch", "hs_plant", "loop.launch.py", *arguments],
            env=os.environ, stdout=out, stderr=subprocess.STDOUT, start_new_session=True)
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


def run_file(folder: Path, name: str, run: Path, sea: str | None = None) -> Path:
    """A run file in `folder` that loads `run`, with the sea `sea` of `scripts/plant_gate.py` at
    the start (None: the sea of `run`)."""
    change = "" if sea is None else f"sea=plant_gate.seas()[{sea!r}]"
    path = folder / f"{name}.py"
    path.write_text(
        f'"""A run of the gates (ros/scripts/gate_parts.py): {run.name} with '
        f'{change or "no change"}."""\n'
        "import dataclasses\nimport sys\n\n"
        f"sys.path.insert(0, {str(ROOT / 'scripts')!r})\n"
        "import plant_gate  # noqa: E402\n\n"
        "from hydrosandbox.plant import load_run  # noqa: E402\n\n"
        f"run = dataclasses.replace(load_run({str(run)!r}), {change})\n")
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


def step_times(diagnostics: list[tuple[float, Any]], heights: list[tuple[float, float]], *,
               label: str, period_s: float | None, sea: str | None, change_at_s: float | None,
               first_step_after_s: float, wall_s: float, gpu: str, trim_height_m: float,
               windows: dict[str, tuple[float, float]] | None = None) -> dict[str, Any]:
    """The step times of a realtime epoch of the plant, and the time in the band of the trim
    height.

    `diagnostics`: the messages of `/diagnostics` of the epoch, each with its arrival.
    `heights`: (sim time, height above calm water) from the true states of the epoch, in order;
    the first is step 0. `trim_height_m`: the centre of the band of `in_band_until_s`.
    `windows`: more windows of the steps by name (`(from_s, to_s)` of sim time), added to the
    result under their names."""
    timing: list[tuple[float, dict[str, str]]] = []  # (sim time, values), epoch 1
    notes: list[tuple[float, str]] = []
    base: dict[str, str] | None = None
    for _, array in diagnostics:
        for status in array.status:
            if status.name == "hs_plant: notes":
                notes.append((_seconds(array.header.stamp), status.message))
            if status.name == "hs_plant: timing":
                values = _values(status)
                if base is None:
                    base = values  # the first message after the reset: the base of the sums
                else:
                    timing.append((_seconds(array.header.stamp), values))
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

    if not heights or heights[0][0] != 0.0:
        raise RuntimeError("no true state of step 0 of the measured epoch arrived at the probe")
    left_s = next((t for t, height in heights if abs(height - trim_height_m) > BAND_M), None)
    end_s = timing[-1][0]
    result: dict[str, Any] = {
        "label": label, "period_s": period_s, "sea": sea, "change_at_s": change_at_s,
        "nodes_up_after_s": first_step_after_s, "wall_s_for_the_epoch": wall_s,
        "sim_s": end_s, "whole": window(0.0, end_s),
        "in_band_until_s": left_s,
        "largest_steps": sorted(
            ([t, float(v["worst_step_ms"])] for t, v in timing if v["worst_step_ms"] != "nan"),
            key=lambda item: -item[1])[:5],  # (sim time of the message, largest step before it)
        "notes": _changes(notes),
        "gpu": gpu,
    }
    if left_s is not None:
        result["in_band"] = window(0.0, left_s)
        result["out_of_band"] = window(left_s, end_s)
    if change_at_s is not None:
        t = change_at_s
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


def _pitch_rad(quaternion_wxyz: Any) -> float:
    """The pitch of a body-to-NED quaternion (zyx Euler angles, `fossen2011` Eq. 2.40)."""
    w, x, y, z = (float(v) for v in quaternion_wxyz)
    return math.asin(max(-1.0, min(1.0, 2.0 * (w * y - x * z))))


@dataclass(frozen=True)
class TrimFlight:
    """The flight of the plant alone (module docstring).

    - `result`: the result of `step_times`, and `first_step_before_reset_after_s`.
    - `diagnostics`, `truths`: the messages of epoch 1 with their arrivals (`time.monotonic`).
    - `reset_t`, `end_t`: the wall time (`time.time`) of the reset and of the end of the epoch."""

    result: dict[str, Any]
    diagnostics: list[tuple[float, Any]]
    truths: list[tuple[float, Any]]
    reset_t: float
    end_t: float


def trim_answer(truth: Any) -> Any | None:
    """The command of the trim for the true state `truth` of step 0 (an `ActuatorCommand`), else
    None. The plant sends step 0 again while it waits, and each copy gives the same command."""
    from hs_interfaces.msg import ActuatorCommand

    if truth.step != 0:
        return None
    return ActuatorCommand(stamp=truth.stamp, epoch=truth.epoch, answers_step=0,
                           names=truth.command_names, values=truth.command_values)


def fly_trim(folder: Path, label: str, seconds: float,
             windows: dict[str, tuple[float, float]] | None = None,
             sea: str | None = None) -> TrimFlight:
    """The flight of the plant alone (module docstring), in the sea `sea` of
    `scripts/plant_gate.py` (None: calm water). The log of the launch is
    `realtime_<label>.launch.log` in `folder`. It needs `rclpy.init` and a router."""
    from diagnostic_msgs.msg import DiagnosticArray
    from hs_interfaces.msg import ActuatorCommand, PlantTruth
    from rclpy.qos import QoSProfile, ReliabilityPolicy

    deep = QoSProfile(depth=DEPTH, reliability=ReliabilityPolicy.RELIABLE)
    log = folder / f"realtime_{label}.launch.log"
    flown = RUN_FILE if sea is None else run_file(folder, f"{label}_run", RUN_FILE, sea)
    probe = Probe({"/diagnostics": (DiagnosticArray, deep)})
    commands = probe.node.create_publisher(ActuatorCommand, "/fcs/actuators/command", 1)
    arrays = probe.got["/diagnostics"]
    truths: list[tuple[float, Any]] = []

    def on_truth(truth: Any) -> None:
        truths.append((time.monotonic(), truth))
        command = trim_answer(truth)
        if command is not None:
            commands.publish(command)

    probe.node.create_subscription(PlantTruth, "/fcs/plant/truth", on_truth, deep)
    try:
        with launched(log, f"run:={flown}", "mode:=realtime", "realtime_factor:=1.0") as process:
            first_step_s = probe.spin_until(lambda: bool(truths) and truths[-1][1].step > 0,
                                            START_LIMIT_S, "a step of the plant", process, log)
            probe.reset()
            reset_t, reset_index = time.time(), len(arrays)
            # No source: four times the sim time and one minute, far above the 61 s of wall
            # time of a 60 s run.
            wall_s = probe.spin_until(lambda: plant_time(arrays[reset_index:]) >= seconds,
                                      seconds * 4 + 60, f"{seconds} s of sim time", process, log)
            end_t = time.time()
            gpu = subprocess.run(
                ["nvidia-smi", "--query-compute-apps=pid,used_memory", "--format=csv,noheader"],
                check=False, capture_output=True, text=True).stdout
    finally:
        probe.close()
    epoch = [(t, m) for t, m in truths if m.epoch == 1]
    heights = [(_seconds(m.stamp), -float(m.position_ned_m[2])) for _, m in epoch]
    result = step_times(arrays[reset_index:], heights, label=label, period_s=None, sea=sea,
                        change_at_s=None, first_step_after_s=first_step_s, wall_s=wall_s, gpu=gpu,
                        trim_height_m=heights[0][1] if heights else math.nan, windows=windows)
    result["first_step_before_reset_after_s"] = first_step_s
    return TrimFlight(result, arrays[reset_index:], epoch, reset_t, end_t)
