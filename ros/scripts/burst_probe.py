"""The probe of the late-step bursts of the MiniPOC loop (live desk plan, task 1; record
`docs/validation/live_desk.md`, section 1). It measures only: it adds no hook to the plant.

    HS_STORE=<store> systemd-run --user --scope -q -p MemoryMax=16G -p MemorySwapMax=0 \
        pixi run -e ros python ros/scripts/burst_probe.py --folder <folder> --label <label>

One run is the gate `realtime` of `ros/scripts/loop_gate.py` (`gate_realtime`, MiniPOC run file,
`controller:=trim`, the default of `loop.launch.py`; no sea; `--seconds` of sim time of epoch 1,
default 60). The gate adds windows of 10 s of sim time to its result (`_realtime_result`,
argument `windows`). Beside the gate, from before the launch to after the end of the epoch, the
probe records:

- `gpu`: the lines of `nvidia-smi --query-gpu=clocks.sm,clocks.mem,power.draw,temperature.gpu,
  pstate,utilization.gpu --format=csv,noheader,nounits -lms 100`, each with the time of its
  arrival;
- `samples`, at 10 Hz (no source: the rate of the brief): `/proc/pressure/cpu` and
  `/proc/pressure/io` (`some` and `full`, avg10 and the total in us), `/proc/loadavg`, the
  `scaling_cur_freq` (kHz) of each CPU, and of the plant node process (`/proc/<pid>/status`
  and `/proc/<pid>/stat`; the pid is that of the line "[plant-1]: process started with pid"
  of the launch log of this run, so a plant of another session is not read; the switches are
  those of the main thread, which makes the steps): `voluntary_ctxt_switches`,
  `nonvoluntary_ctxt_switches`, the user and system CPU time (clock ticks) and the CPU of its
  last run;
- `top`, at 1 Hz (no source): the five processes of the machine with the most CPU time in the
  last second (`/proc/<pid>/stat`, user + system ticks), so that a load of another program in a
  burst has a name.

The gate gives no wall time for each step: the plant sends its counts on `/diagnostics` (one
time per wall second, and at a change of its notes or health kinds; `hs_plant/plant_node.py`).
The result file therefore holds, with the arrival time of each message at the probe of the
gate (`loop_gate.Probe`, `time.monotonic`):

- `diagnostics`: each `/diagnostics` message of epoch 1: the sim time of its stamp and each
  status (name, level, message, values). The status "timing" of the plant has the counts
  `steps` and `late_steps` from the start of the process and `worst_step_ms` since the message
  before. A late step is the late step of the plant node (`_step_and_publish`: the step and its
  publication end after the end of its timer period), the definition of `loop_gate.py`.
- `states`: each `/fcs/mpc/state` of epoch 1 (the stand-in sends one each controller period,
  20 ms): `t_ns` (sim time) and `x[0:13]` (the true state of the body). The arrival time less the
  sim time shows when the plant falls behind the wall time, to about one controller period.

All times are on one clock: `time.monotonic_ns()` (the probe series), and `time.monotonic()` of
`loop_gate.Probe` written as ns. The result is `burst_<label>.json` in `--folder`, beside the
result of the gate (`realtime_<label>.json`) and the log of the launch. The probe file is
written also when the gate fails (`gate` null, `gate_failure` the error); `errors` holds the
exception that stopped a thread of the sampler (empty when none did), so a short series is not
silent.
"""

from __future__ import annotations

import argparse
import glob
import json
import os
import re
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))
import loop_gate

PERIOD_S = 0.1  # the period of the samples: 10 Hz (the brief of task 1; no source)
TOP_EVERY = 10  # the `top` list each 10 samples: 1 Hz (no source)
TOP_COUNT = 5  # the processes in each `top` list (no source)
WINDOWS = {f"w{lo:02d}_{lo + 10:02d}": (float(lo), float(lo + 10)) for lo in range(0, 60, 10)}
"""The windows of 10 s of sim time of the gate result (as `page_gate.windows` of the studio
live record, section 5.1; `ros/scripts/page_gate.py` of 40db8a1d)."""
GPU_QUERY = ("clocks.sm,clocks.mem,power.draw,temperature.gpu,pstate,utilization.gpu")
TICKS = os.sysconf("SC_CLK_TCK")
SAMPLER_FAULTS = (OSError, ValueError, KeyError, IndexError, TypeError, AttributeError)
"""The faults of a read or a parse of the sampler that stop its thread and go in `errors`."""


def _pressure(path: str) -> dict[str, list[float]]:
    """`some` and `full` of a PSI file: [avg10, total in us]."""
    out = {}
    for line in Path(path).read_text().splitlines():
        kind, *fields = line.split()
        values = dict(field.split("=") for field in fields)
        out[kind] = [float(values["avg10"]), float(values["total"])]
    return out


def _cpu_paths() -> list[tuple[int, str]]:
    paths = glob.glob("/sys/devices/system/cpu/cpu[0-9]*/cpufreq/scaling_cur_freq")
    return sorted((int(re.search(r"cpu(\d+)/", p).group(1)), p) for p in paths)  # type: ignore[union-attr]


def _stat(pid: str) -> tuple[str, int, int, int] | None:
    """The name, the user and system ticks and the CPU of the last run of `pid`, else None."""
    try:
        text = Path(f"/proc/{pid}/stat").read_text()
    except OSError:
        return None
    name = text[text.index("(") + 1:text.rindex(")")]
    fields = text[text.rindex(")") + 2:].split()
    return name, int(fields[11]), int(fields[12]), int(fields[36])


PLANT_STARTED = re.compile(r"\[plant-1\]: process started with pid \[(\d+)\]")
"""The line of `ros2 launch` in the launch log of the gate that gives the pid of the plant node
process of this run (not a plant of another session on the machine)."""


def _plant_pid(log: Path) -> str | None:
    """The pid of the plant node process of this run, from the launch log `log`; else None."""
    try:
        found = PLANT_STARTED.search(log.read_text())
    except OSError:
        return None
    return found.group(1) if found else None


class Sampler:
    """The probe series of the module docstring, in two threads and one `nvidia-smi` process."""

    def __init__(self, log: Path) -> None:
        self._log = log
        self.errors: list[str] = []  # an exception that stopped a thread of the sampler
        self.gpu: list[list[Any]] = []
        self.samples: list[dict[str, Any]] = []
        self.top: list[dict[str, Any]] = []
        self.plant_pid: str | None = None
        self._stop = threading.Event()
        self._cpus = _cpu_paths()
        self._smi = subprocess.Popen(
            ["nvidia-smi", f"--query-gpu={GPU_QUERY}", "--format=csv,noheader,nounits",
             "-lms", "100"], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
        self._threads = [threading.Thread(target=self._read_gpu, daemon=True),
                         threading.Thread(target=self._sample, daemon=True)]
        for thread in self._threads:
            thread.start()

    def _read_gpu(self) -> None:
        try:
            assert self._smi.stdout is not None
            for line in self._smi.stdout:
                self.gpu.append([time.monotonic_ns(), *(v.strip() for v in line.split(","))])
        except SAMPLER_FAULTS as error:  # the JSON records it (`errors`)
            self.errors.append(f"gpu reader: {error!r}")

    def _plant(self) -> dict[str, Any] | None:
        if self.plant_pid is None:
            self.plant_pid = _plant_pid(self._log)
            if self.plant_pid is None:
                return None
        try:
            status = Path(f"/proc/{self.plant_pid}/status").read_text()
        except OSError:
            return None
        switches = dict(re.findall(r"^(\w*ctxt_switches):\s+(\d+)$", status, re.MULTILINE))
        stat = _stat(self.plant_pid)
        return {"voluntary": int(switches["voluntary_ctxt_switches"]),
                "involuntary": int(switches["nonvoluntary_ctxt_switches"]),
                "utime": stat[1] if stat else None, "stime": stat[2] if stat else None,
                "cpu": stat[3] if stat else None}

    def _ticks(self) -> dict[str, tuple[str, int]]:
        out = {}
        for path in glob.glob("/proc/[0-9]*"):
            pid = path[6:]
            stat = _stat(pid)
            if stat is not None:
                out[pid] = (stat[0], stat[1] + stat[2])
        return out

    def _sample(self) -> None:
        try:
            self._sample_loop()
        except SAMPLER_FAULTS as error:  # the JSON records it (`errors`)
            self.errors.append(f"sampler: {error!r}")

    def _sample_loop(self) -> None:
        count = 0
        last = self._ticks()
        last_ns = time.monotonic_ns()
        next_ns = last_ns
        while not self._stop.is_set():
            now = time.monotonic_ns()
            freqs = []
            for _, path in self._cpus:
                try:
                    freqs.append(int(Path(path).read_text()))
                except OSError:
                    freqs.append(None)
            self.samples.append({
                "t_ns": now, "cpu_psi": _pressure("/proc/pressure/cpu"),
                "io_psi": _pressure("/proc/pressure/io"),
                "loadavg": Path("/proc/loadavg").read_text().split()[:3],
                "freq_khz": freqs, "plant": self._plant()})
            count += 1
            if count % TOP_EVERY == 0:
                ticks = self._ticks()
                span_s = (now - last_ns) / 1e9
                deltas = sorted(((t - last.get(pid, (name, t))[1], pid, name)
                                 for pid, (name, t) in ticks.items()), reverse=True)[:TOP_COUNT]
                self.top.append({"t_ns": now, "span_s": span_s,
                                 "cores": [[pid, name, d / TICKS / span_s]
                                           for d, pid, name in deltas]})
                last, last_ns = ticks, now
            next_ns += int(PERIOD_S * 1e9)
            self._stop.wait(max(0.0, (next_ns - time.monotonic_ns()) / 1e9))

    def stop(self) -> None:
        self._stop.set()
        self._smi.terminate()
        self._smi.wait()
        for thread in self._threads:
            thread.join(timeout=2.0)  # no source


def _status(status: Any) -> dict[str, Any]:
    return {"name": status.name, "level": int.from_bytes(status.level, "little")
            if isinstance(status.level, bytes) else int(status.level),
            "message": status.message, "values": {kv.key: kv.value for kv in status.values}}


def main() -> int:
    ap = argparse.ArgumentParser(description=(__doc__ or "").split("\n\n")[0])
    ap.add_argument("--folder", type=Path, required=True)
    ap.add_argument("--label", default="run")
    ap.add_argument("--seconds", type=float, default=60.0)
    a = ap.parse_args()
    a.folder.mkdir(parents=True, exist_ok=True)
    gate = argparse.Namespace(folder=a.folder, label=a.label, seconds=a.seconds, period=None,
                              sea=None, change_at=None, run=loop_gate.RUN_FILE)
    kept: dict[str, Any] = {}
    result_of = loop_gate._realtime_result

    def realtime_result(gate_a: Any, probe: Any, reset_index: int, reset_state_index: int,
                        *rest: Any, **keywords: Any) -> dict[str, Any]:
        """`loop_gate._realtime_result` with the windows of 10 s; it also keeps the messages of
        epoch 1 with their arrival times (module docstring)."""
        kept["diagnostics"] = [
            {"t_ns": round(t * 1e9), "stamp_s": loop_gate._seconds(m.header.stamp),
             "status": [_status(s) for s in m.status]}
            for t, m in probe.got["/diagnostics"][reset_index:]]
        kept["states"] = [
            {"t_ns": round(t * 1e9), "sim_ns": int(m.t_ns), "x": [float(v) for v in m.x[:13]]}
            for t, m in probe.got["/fcs/mpc/state"][reset_state_index:]]
        return result_of(gate_a, probe, reset_index, reset_state_index, *rest,
                         windows=WINDOWS, **keywords)

    loop_gate._realtime_result = realtime_result
    import rclpy

    sampler = Sampler(a.folder / f"realtime_{a.label}.launch.log")
    start_ns = time.monotonic_ns()
    result: dict[str, Any] | None = None
    failure: str | None = None
    try:
        with loop_gate.router():
            rclpy.init()
            try:
                result = loop_gate.gate_realtime(gate)
            finally:
                rclpy.try_shutdown()
    except BaseException as error:  # the probe data of a failed run are written too
        failure = repr(error)
        raise
    finally:
        sampler.stop()
        out = {"label": a.label, "start_ns": start_ns, "end_ns": time.monotonic_ns(),
               "cpus": [n for n, _ in sampler._cpus], "gpu_query": GPU_QUERY,
               "plant_pid": sampler.plant_pid, "gate": result, "gate_failure": failure,
               "errors": sampler.errors, **kept,
               "gpu": sampler.gpu, "samples": sampler.samples, "top": sampler.top}
        (a.folder / f"burst_{a.label}.json").write_text(json.dumps(out))
    assert result is not None  # the gate raised otherwise, and the `try` above left the function
    (a.folder / f"realtime_{a.label}.json").write_text(json.dumps(result, indent=1))
    print(json.dumps({k: result[k] for k in ("whole", *WINDOWS)}, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
