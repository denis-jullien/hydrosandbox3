"""The gate of slice 1 of the live desk (studio live design 13, the paragraph "A gate of slice 1";
plan "studio live desk, slice 1", task 14, ruling L6): the loop in real time and the page open in a
real browser on the GPU. No pass mark: the gate gives the numbers.

    HS_STORE=<store> systemd-run --user --scope -q -p MemoryMax=16G -p MemorySwapMax=0 \
        pixi run -e ros python ros/scripts/page_gate.py --folder <folder> --label <label> \
        [--page] [--truth] [--loop minipoc|sifly] [--headless]

Build the page first (`npm --prefix studio/web run build`): the studio server serves
`studio/web/build`.

One run is the realtime gate of a loop with no change, with its own zenoh router on a free port:

- `--loop minipoc` (the default): `tap_gate.gate` with no tap, so the gate `realtime` of
  `loop_gate.py` (the MiniPOC run file, the trim controller, factor 1, `/fcs/plant/reset` after
  the first step, `--seconds` of sim time of epoch 1, the numbers of the status "timing" of the
  plant). Its craft file is `vessels/minipoc/minipoc.py`.
- `--loop sifly`: the gate `realtime` of `sifly_loop_gate.py` (the SiFly run file, the controller
  node of fcs-sandbox2 in `FCS_SANDBOX2`, `HS_STORE` the SiFly store). Its craft file is
  `vessels/sifly/sifly.py`.

With `--page`, before the loop starts (`tap_gate.tapped`, the "with the tap" runs of
`docs/validation/studio_live.md` section 2): a studio server of the craft file, the page client
of `tap_gate` (a second page that reads each message and draws nothing), the tap, and the waits
for the link of the tap and for the first complete picture. Then Chrome on the GPU opens the
page (`studio/web/scripts/live_gate.mjs`, headed on the desktop unless `--headless`) and the gate
waits until the view draws the craft, then `SETTLE_S`.

With `--truth`: a reader of `/fcs/plant/truth` in this process (its own node and executor in a
thread; best effort, depth 100, as the tap) keeps the wall time (`time.time()`) of the arrival of
each record. It is one more subscriber of the plant, so a run with it is not one of the pairs
with and without the page.

In each run a thread reads `nvidia-smi` each `GPU_EVERY_S` (the memory used and free of the
card, the compute processes), and `uptime` is read before the run.

What the result gives (JSON in `--folder`, `page_<label>.json`; the browser records in
`browser_<label>.json`):

- the plant: `whole` of the gate (steps, late steps, mean step and publication), the sim time and
  the wall time of the epoch;
- the page (with `--page`): the renderer; the latency from the arrival of a truth record at the
  reader to the end of the draw of the frame that shows its pose (only the poses that the view
  drew), and its two parts (to the arrival of the `live_pose` at the page; from there to the
  draw); the animation frames, the frames that the view drew and the new poses drawn in a window
  of `FPS_WINDOW_S` that starts `FPS_START_S` after the first drawn pose of epoch 1; the clock of
  the page against the clock of this process, at the start and at the end;
- `nvidia-smi` samples with their times.
"""

from __future__ import annotations

import argparse
import json
import os
import statistics
import subprocess
import threading
import time
from collections.abc import Iterator
from contextlib import contextmanager, nullcontext
from itertools import pairwise
from pathlib import Path
from types import SimpleNamespace
from typing import IO, Any, Self

import loop_gate
import tap_gate

ROOT = loop_gate.ROOT
PAGE_FOLDER = ROOT / "studio" / "web"
BROWSER_SCRIPT = PAGE_FOLDER / "scripts" / "live_gate.mjs"
CRAFTS = {"minipoc": ROOT / "vessels" / "minipoc" / "minipoc.py",
          "sifly": ROOT / "vessels" / "sifly" / "sifly.py"}
SETTLE_S = 5.0  # the wait after the first draw of the page, before the loop (no source)
READY_LIMIT_S = 180.0  # the longest wait for the page to draw the craft (no source)
GPU_EVERY_S = 5.0  # the time between two reads of nvidia-smi (no source)
FPS_START_S = 10.0  # the start of the window of the frame counts after the first pose (no source)
FPS_WINDOW_S = 30.0  # the window of the frame counts (plan task 14: "over 30 s")
WINDOW_S = 10.0  # the windows of the late steps along the epoch (no source)
TRUTH_DEPTH = 100  # the queue of the truth reader: the QoS of the reader of the tap (ros/README.md)


class GpuSampler:
    """A thread that reads `nvidia-smi` each `GPU_EVERY_S`: the wall time, the memory used and
    free of the card (MiB), the compute processes (pid, name, MiB)."""

    def __init__(self) -> None:
        self.samples: list[dict[str, Any]] = []
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._read, daemon=True)

    @staticmethod
    def sample(what: str = "") -> dict[str, Any]:
        card = subprocess.run(
            ["nvidia-smi", "--query-gpu=memory.used,memory.free", "--format=csv,noheader,nounits"],
            check=False, capture_output=True, text=True).stdout.strip()
        apps = subprocess.run(
            ["nvidia-smi", "--query-compute-apps=pid,process_name,used_memory",
             "--format=csv,noheader,nounits"],
            check=False, capture_output=True, text=True).stdout.strip()
        used, free = (int(v) for v in card.split(",")) if card else (-1, -1)
        return {"t": time.time(), "what": what, "used_mib": used, "free_mib": free,
                "apps": [line.split(", ") for line in apps.splitlines() if line]}

    def _read(self) -> None:
        while not self._stop.wait(GPU_EVERY_S):
            self.samples.append(self.sample())

    def __enter__(self) -> Self:
        self.samples.append(self.sample("start"))
        self._thread.start()
        return self

    def __exit__(self, *_: object) -> None:
        self._stop.set()
        self._thread.join(GPU_EVERY_S + 5)
        self.samples.append(self.sample("end"))


class TruthReader:
    """A node of its own in a thread: the wall time of the arrival of each `/fcs/plant/truth`
    record, by (epoch, step)."""

    def __init__(self) -> None:
        from hs_interfaces.msg import PlantTruth
        from rclpy.executors import SingleThreadedExecutor
        from rclpy.node import Node
        from rclpy.qos import QoSProfile, ReliabilityPolicy

        self.arrivals: list[tuple[int, int, float]] = []
        self.node = Node("hs_page_gate_truth")
        self.node.create_subscription(
            PlantTruth, "/fcs/plant/truth",
            lambda m: self.arrivals.append((m.epoch, m.step, time.time())),
            QoSProfile(depth=TRUTH_DEPTH, reliability=ReliabilityPolicy.BEST_EFFORT))
        self.executor = SingleThreadedExecutor()
        self.executor.add_node(self.node)
        self._thread = threading.Thread(target=self.executor.spin, daemon=True)

    def __enter__(self) -> Self:
        self._thread.start()
        return self

    def __exit__(self, *_: object) -> None:
        self.executor.shutdown()
        self._thread.join(5)
        self.node.destroy_node()


class Browser:
    """Chrome on the GPU with one page of the studio server (`live_gate.mjs`)."""

    def __init__(self, port: int, out: Path, log: Path, headed: bool, gpu: str = "hardware",
                 hidden: bool = False) -> None:
        self.out = out
        self._log = log.open("w")
        given = {"url": f"http://127.0.0.1:{port}/", "out": str(out), "headed": headed,
                 "gpu": gpu, "hidden": hidden}
        self.process = subprocess.Popen(
            ["node", str(BROWSER_SCRIPT), json.dumps(given)], cwd=PAGE_FOLDER,
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=self._log, text=True)
        self.ready = self._answer(READY_LIMIT_S)
        if not self.ready.get("ready"):
            raise RuntimeError(f"the browser did not open the page: {self.ready}")

    def _answer(self, limit_s: float) -> dict[str, Any]:
        stdout: IO[str] = self.process.stdout  # type: ignore[assignment]
        found: list[str] = []
        reader = threading.Thread(target=lambda: found.append(stdout.readline()), daemon=True)
        reader.start()
        reader.join(limit_s)
        if not found or not found[0]:
            raise RuntimeError(f"no answer of the browser in {limit_s} s (log {self._log.name})")
        return json.loads(found[0])

    def _ask(self, command: dict[str, Any], limit_s: float = 30.0) -> dict[str, Any]:
        stdin: IO[str] = self.process.stdin  # type: ignore[assignment]
        stdin.write(json.dumps(command) + "\n")
        stdin.flush()
        return self._answer(limit_s)

    def clock(self) -> dict[str, float]:
        """The clock of the page (timeOrigin + now, ms) against `time.time()` of this process:
        the time of the ask, of the answer, and the page clock less the middle of the two."""
        asked = time.time()
        page_ms = self._ask({"do": "clock"})["clock"]
        answered = time.time()
        return {"asked_ms": asked * 1000, "answered_ms": answered * 1000, "page_ms": page_ms,
                "page_less_middle_ms": page_ms - (asked + answered) * 500}

    def stop(self) -> dict[str, Any]:
        answer = self._ask({"do": "stop"}, 60.0)
        stdin: IO[str] = self.process.stdin  # type: ignore[assignment]
        stdin.close()
        self.process.wait(30)
        self._log.close()
        return answer


@contextmanager
def opened(port: int, folder: Path, label: str, headed: bool, out: dict[str, Any],
           gpu: str = "hardware", hidden: bool = False) -> Iterator[Browser]:
    """The browser on the page of the server of `port`; `out` gets its facts and records."""
    browser = Browser(port, folder / f"browser_{label}.json", folder / f"{label}.browser.log",
                      headed, gpu, hidden)
    try:
        out["browser"] = browser.ready
        out["clock_start"] = browser.clock()
        time.sleep(SETTLE_S)
        yield browser
        out["clock_end"] = browser.clock()
        out["browser_stop"] = browser.stop()
    finally:
        if browser.process.poll() is None:
            browser.process.kill()
            browser.process.wait()


def _quantiles(values: list[float]) -> dict[str, Any]:
    if not values:
        return {"count": 0}
    ordered = sorted(values)
    p95 = ordered[min(len(ordered) - 1, round(0.95 * (len(ordered) - 1)))]
    return {"count": len(values), "median": statistics.median(values), "p95": p95,
            "min": ordered[0], "max": ordered[-1]}


def page_facts(records: dict[str, Any], truths: list[tuple[int, int, float]] | None,
               epoch: int) -> dict[str, Any]:
    """The latency, the frame counts and the clock of the page (module docstring), for the poses
    of `epoch`."""
    origin = records["timeOrigin"]
    posed = [(s, origin + t) for e, s, t in records["posed"] if e == epoch]
    arrived = {s: origin + t for e, s, t in records["arrivals"] if e == epoch}
    facts: dict[str, Any] = {"poses_arrived": len(arrived), "poses_drawn": len(posed)}
    if truths is not None:
        truth = {s: t * 1000 for e, s, t in truths if e == epoch}
        facts["truth_records"] = len(truth)
        facts["latency_ms"] = _quantiles([w - truth[s] for s, w in posed if s in truth])
        facts["truth_to_page_ms"] = _quantiles(
            [arrived[s] - truth[s] for s in arrived if s in truth])
        facts["page_to_drawn_ms"] = _quantiles([w - arrived[s] for s, w in posed if s in arrived])
    if posed:
        start = posed[0][1] + FPS_START_S * 1000
        end = start + FPS_WINDOW_S * 1000
        frames = [(origin + t, n) for t, n in records["frames"] if start <= origin + t <= end]
        if frames:
            span_s = (frames[-1][0] - frames[0][0]) / 1000
            gaps = [b[0] - a[0] for a, b in pairwise(frames)]
            new = [w for _, w in posed if start <= w <= end]
            facts["window"] = {
                "span_s": span_s,
                "animation_frames": len(frames),
                "animation_frames_per_s": (len(frames) - 1) / span_s if span_s > 0 else None,
                "frame_gap_ms": _quantiles(gaps),
                "view_frames": frames[-1][1] - frames[0][1],
                "new_poses_drawn": len(new),
                "new_poses_per_s": len(new) / span_s if span_s > 0 else None,
            }
    return facts


def windows(seconds: float) -> dict[str, tuple[float, float]]:
    """The windows of `WINDOW_S` of sim time of the epoch, by name (`w0_10`, `w10_20`, ...)."""
    starts = [WINDOW_S * i for i in range(int(seconds // WINDOW_S) + 1) if WINDOW_S * i < seconds]
    return {f"w{lo:g}_{min(lo + WINDOW_S, seconds):g}": (lo, min(lo + WINDOW_S, seconds))
            for lo in starts}


def _sifly_args(a: argparse.Namespace) -> argparse.Namespace:
    import sifly_loop_gate

    return argparse.Namespace(
        label=a.label, folder=a.folder, run=sifly_loop_gate.RUN_FILE.resolve(),
        settle=sifly_loop_gate.SETTLE_S, seconds=a.seconds, sea=None, change_at=None,
        fcs=Path(os.environ.get("FCS_SANDBOX2", str(sifly_loop_gate.FCS_SANDBOX2))).resolve())


def run(a: argparse.Namespace) -> dict[str, Any]:
    out: dict[str, Any] = {"label": a.label, "loop": a.loop, "page": a.page, "truth": a.truth,
                           "uptime": a.uptime, "headed": not a.headless,
                           "browser_gpu": a.browser_gpu, "hidden": a.hidden}
    truths: TruthReader | None = None
    with GpuSampler() as gpu:
        tap_out: dict[str, Any] = {"label": a.label}
        with (tap_gate.tapped(a.folder, tap_out, CRAFTS[a.loop]) if a.page
              else nullcontext(None)) as reader:
            with ((opened(reader.port, a.folder, a.label, not a.headless, out, a.browser_gpu,
                          a.hidden)
                   if reader is not None else nullcontext()),
                  TruthReader() if a.truth else nullcontext(None) as truths):
                if a.loop == "minipoc":
                    given = SimpleNamespace(label=a.label, tap=False, uptime=a.uptime,
                                            folder=a.folder, seconds=a.seconds,
                                            windows=windows(a.seconds))
                    result = tap_gate.gate(given)  # type: ignore[arg-type]
                else:
                    import sifly_loop_gate

                    result = sifly_loop_gate.gate_realtime(_sifly_args(a))
            if reader is not None:
                counts: dict[str, int] = {}
                for message in reader.got:
                    counts[message["type"]] = counts.get(message["type"], 0) + 1
                out["second_page"] = counts
        out["tap"] = tap_out
    out["gpu"] = gpu.samples
    out["plant"] = result
    if a.page:
        records = json.loads((a.folder / f"browser_{a.label}.json").read_text())
        out["page_facts"] = page_facts(records, truths.arrivals if truths else None, 1)
        out["browser_errors"] = records["errors"]
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description=(__doc__ or "").split("\n\n")[0])
    ap.add_argument("--folder", type=Path, required=True)
    ap.add_argument("--label", required=True)
    ap.add_argument("--seconds", type=float, default=60.0)
    ap.add_argument("--loop", choices=tuple(CRAFTS), default="minipoc")
    ap.add_argument("--page", action="store_true",
                    help="the studio server, the tap, a second page and Chrome on the page")
    ap.add_argument("--truth", action="store_true", help="the reader of /fcs/plant/truth")
    ap.add_argument("--headless", action="store_true", help="Chrome with no window")
    ap.add_argument("--browser-gpu", choices=("hardware", "software"), default="hardware",
                    help="software: Chrome with no GPU (SwiftShader), record section 5.5")
    ap.add_argument("--hidden", action="store_true",
                    help="the page hidden after its first draw (no animation frames)")
    a = ap.parse_args()
    if (a.truth or a.hidden or a.browser_gpu != "hardware") and not a.page:
        ap.error("--truth, --hidden and --browser-gpu need --page")
    a.folder = a.folder.resolve()
    a.folder.mkdir(parents=True, exist_ok=True)
    a.uptime = subprocess.run(["uptime"], check=False, capture_output=True,
                              text=True).stdout.strip()
    import rclpy

    with loop_gate.router():
        rclpy.init()
        try:
            result = run(a)
        finally:
            rclpy.try_shutdown()
    (a.folder / f"page_{a.label}.json").write_text(json.dumps(result, indent=1))
    shown = {k: v for k, v in result.items() if k not in ("gpu", "plant")}
    shown["plant"] = {k: result["plant"].get(k) for k in ("whole", "sim_s", "wall_s_for_the_epoch")}
    print(json.dumps(shown, indent=1, default=str))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
