"""The cost of the tap of the studio on the plant (studio live design 15, open point 8; plan
"studio live desk, slice 1", task 8, step 3). No pass mark: the gate gives the numbers.

    HS_STORE=<MiniPOC store> systemd-run --user --scope -q -p MemoryMax=16G -p MemorySwapMax=0 \
        pixi run -e ros python ros/scripts/tap_gate.py --folder <folder> --label <label> [--tap]

One run is the gate `realtime` of `loop_gate.py` with no change: a zenoh router on a free port,
`loop.launch.py` with the MiniPOC run file (`vessels/minipoc/plant.py`, calm water, controller
period of the run file), `mode:=realtime`, factor 1, the trim controller; after the first step of
the plant the gate calls `/fcs/plant/reset`, then it measures `--seconds` of sim time of that
epoch. The numbers of the plant come from its status "timing" on `/diagnostics`
(`loop_gate._realtime_result`, the window `whole`): the steps, the late steps, the mean wall
time of `Plant.step` and of the publication of a step.

With `--tap`, before the loop starts:

1. a studio server of the MiniPOC craft file (`vessels/minipoc/minipoc.py`): a process of this
   environment, `python -m hydrosandbox_studio --no-open --no-kept` on a free port, its run
   folder in `--folder`;
2. one page client in a thread of the gate: it reads each message and keeps the type, the wall
   time of arrival, the epoch and the step;
3. the tap: `ros2 run hs_studio tap --ros-args -p craft:=<craft file> -p port:=<port>` in a new
   process group (as `hs studio --live` starts it), its log in `--folder`;
4. a wait for the link of the tap ("no plant" on the page) and for the first `picture` of the
   worker with the state `complete`, then `SETTLE_S`: the first picture of the craft is not in
   the measured epoch.

At the end the tap gets SIGTERM (to its process group), then the server. The result adds the
messages that the page got in the measured epoch (from the reset to the end), the states of the
link, the match, the exit code of the tap and its last log line (the count of messages that it
sent and that its link dropped). `uptime` is read before the run starts.

The result is JSON in `--folder` (`tap_<label>.json`).
"""

from __future__ import annotations

import argparse
import json
import os
import signal
import socket
import subprocess
import sys
import threading
import time
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

import loop_gate
from loop_gate import (
    DEPTH,
    RUN_FILE,
    SERVICE_WAIT_S,
    START_LIMIT_S,
    STOP_S,
    Probe,
    launched,
    plant_time,
    run_file,
)

CRAFT_FILE = loop_gate.ROOT / "vessels" / "minipoc" / "minipoc.py"
"""The craft file of the run file of the MiniPOC: the tap poses its frames (match "same")."""
SERVER_WAIT_S = 60.0  # the longest wait for the studio server and the link of the tap (no source)
SETTLE_S = 5.0  # the wait after the complete picture of the worker, before the loop (no source)


class PageReader:
    """A page client of the studio server: a thread keeps each message (type, wall time of
    arrival, epoch, step, state, match)."""

    def __init__(self, port: int) -> None:
        from hydrosandbox_studio.protocol import PROTOCOL
        from websockets.sync.client import connect

        self.port = port
        self.ws = connect(f"ws://127.0.0.1:{port}/ws", max_size=None, legacy=True)
        self.ws.send(json.dumps({"type": "open", "protocol": PROTOCOL}))
        self.got: list[dict[str, Any]] = []
        self._thread = threading.Thread(target=self._read, daemon=True)
        self._thread.start()

    def _read(self) -> None:
        try:
            while True:
                header = json.loads(self.ws.recv())
                for _ in header.get("arrays", ()):
                    self.ws.recv()
                self.got.append({"type": header["type"], "t": time.monotonic(),
                                 **{key: header[key] for key in ("epoch", "step", "state",
                                                                 "match", "note")
                                    if key in header}})
        except Exception:  # noqa: BLE001 (the socket closes at the end)
            return

    def close(self) -> None:
        self.ws.close()
        self._thread.join(5)


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


def _stop(process: subprocess.Popen[bytes], sig: int) -> int:
    """Send `sig` to the process group of `process`; SIGKILL after `STOP_S`. The exit code."""
    try:
        os.killpg(process.pid, sig)
        return process.wait(timeout=STOP_S)
    except subprocess.TimeoutExpired:
        os.killpg(process.pid, signal.SIGKILL)
        return process.wait()
    except ProcessLookupError:
        return process.wait()


@contextmanager
def tapped(folder: Path, out: dict[str, Any], craft: Path = CRAFT_FILE) -> Iterator[PageReader]:
    """The studio server of `craft`, a page and the tap (module docstring); `out` gets the exit
    code and the last log line of the tap at the end."""
    port = _free_port()
    env = dict(os.environ, HYDROSANDBOX_STUDIO_RUN=str(folder / "run"))
    server_log = folder / f"{out['label']}.server.log"
    tap_log = folder / f"{out['label']}.tap.log"
    with server_log.open("w") as log:
        server = subprocess.Popen(
            [sys.executable, "-m", "hydrosandbox_studio", str(craft), "--port", str(port),
             "--no-open", "--no-kept"], env=env, stdout=log, stderr=subprocess.STDOUT,
            start_new_session=True)
    tap: subprocess.Popen[bytes] | None = None
    page: PageReader | None = None
    try:
        end = time.monotonic() + SERVER_WAIT_S
        while True:
            try:
                socket.create_connection(("127.0.0.1", port), timeout=0.2).close()
                break
            except OSError:
                if time.monotonic() > end or server.poll() is not None:
                    raise RuntimeError(f"no studio server:\n{server_log.read_text()}") from None
                time.sleep(0.1)
        page = PageReader(port)
        with tap_log.open("w") as log:
            tap = subprocess.Popen(
                ["ros2", "run", "hs_studio", "tap", "--ros-args", "-p", f"craft:={craft}",
                 "-p", f"port:={port}"], env=env, stdout=log, stderr=subprocess.STDOUT,
                start_new_session=True)
        end = time.monotonic() + SERVER_WAIT_S
        while not (any(m["type"] == "live_link" and m.get("state") == "no plant"
                       for m in page.got)
                   and any(m["type"] == "picture" and m.get("state") == "complete"
                           for m in page.got)):
            if time.monotonic() > end or tap.poll() is not None or server.poll() is not None:
                raise RuntimeError(f"the tap did not link, or no complete picture:\n"
                                   f"{tap_log.read_text()}\n{server_log.read_text()}")
            time.sleep(0.1)
        time.sleep(SETTLE_S)  # the worker and the load of the tap end before the loop starts
        yield page
    finally:
        if tap is not None:
            out["tap_exit_code"] = _stop(tap, signal.SIGTERM)
            lines = [line for line in tap_log.read_text().splitlines() if "the tap ends" in line]
            out["tap_end_line"] = lines[-1] if lines else None
        if page is not None:
            page.close()
        out["server_exit_code"] = _stop(server, signal.SIGTERM)


def gate(a: argparse.Namespace) -> dict[str, Any]:
    from diagnostic_msgs.msg import DiagnosticArray
    from hs_interfaces.msg import PlantTruth
    from product_interfaces.msg import MpcState
    from rclpy.qos import QoSProfile, ReliabilityPolicy

    out: dict[str, Any] = {"label": a.label, "tap": a.tap, "uptime": a.uptime}
    deep = QoSProfile(depth=DEPTH, reliability=ReliabilityPolicy.RELIABLE)
    path = run_file(a.folder, f"run_{a.label}", RUN_FILE)
    log = a.folder / f"{a.label}.launch.log"
    probe = Probe({"/diagnostics": (DiagnosticArray, deep), "/fcs/mpc/state": (MpcState, deep)})
    page: PageReader | None = None
    try:
        with (tapped(a.folder, out) if a.tap else _nothing()) as page, \
                launched(log, f"run:={path}", "mode:=realtime", "realtime_factor:=1.0") as process:
            up_s = probe.spin_until(lambda: loop_gate._nodes_up(probe), START_LIMIT_S,
                                    "three nodes", process, log)
            probe.spin_until(lambda: bool(probe.got["/diagnostics"]), SERVICE_WAIT_S,
                             "diagnostics", process, log)
            stepped = [False]

            def on_truth(message: Any) -> None:
                stepped[0] = stepped[0] or message.step > 0

            truths = probe.node.create_subscription(PlantTruth, "/fcs/plant/truth", on_truth, 10)
            probe.spin_until(lambda: stepped[0], START_LIMIT_S, "a step of the plant", process,
                             log)
            probe.node.destroy_subscription(truths)
            probe.reset()
            reset_t = time.monotonic()
            reset_index = len(probe.got["/diagnostics"])
            reset_state_index = len(probe.got["/fcs/mpc/state"])
            wall_s = probe.spin_until(
                lambda: plant_time(probe.got["/diagnostics"][reset_index:]) >= a.seconds,
                a.seconds * 4 + 60, f"{a.seconds} s of sim time", process, log)
            end_t = time.monotonic()
            gpu = subprocess.run(
                ["nvidia-smi", "--query-compute-apps=pid,used_memory", "--format=csv,noheader"],
                check=False, capture_output=True, text=True).stdout
            if page is not None:
                out["page"] = _page_facts(page.got, reset_t, end_t)
    finally:
        probe.close()
    given = argparse.Namespace(label=a.label, period=None, sea=None, change_at=None)
    windows: dict[str, tuple[float, float]] = getattr(a, "windows", None) or {}
    result = loop_gate._realtime_result(given, probe, reset_index, reset_state_index, up_s,
                                        wall_s, gpu, windows=windows)
    return {**out, **{key: result[key] for key in ("whole", "sim_s", "wall_s_for_the_epoch",
                                                     "in_band_until_s", "largest_steps",
                                                     "stand_in_modes", "gpu", *windows)}}


@contextmanager
def _nothing() -> Iterator[None]:
    yield None


def _page_facts(got: list[dict[str, Any]], start_t: float, end_t: float) -> dict[str, Any]:
    """The messages of the page from the reset to the end of the measured epoch."""
    inside = [m for m in got if start_t <= m["t"] <= end_t]
    counts: dict[str, int] = {}
    for m in inside:
        counts[m["type"]] = counts.get(m["type"], 0) + 1
    poses = [m for m in inside if m["type"] == "live_pose"]
    span = end_t - start_t
    return {
        "counts": counts,
        "poses_per_wall_s": len(poses) / span if span > 0 else None,
        "epochs_of_poses": sorted({m["epoch"] for m in poses}),
        "states": [m.get("state") for m in got if m["type"] == "live_link"],
        "match": [m.get("match") for m in got if m["type"] == "live_run"][-1:],
        "last_pose_step": poses[-1]["step"] if poses else None,
    }


def main() -> int:
    ap = argparse.ArgumentParser(description=(__doc__ or "").split("\n\n")[0])
    ap.add_argument("--folder", type=Path, required=True)
    ap.add_argument("--label", required=True)
    ap.add_argument("--seconds", type=float, default=60.0)
    ap.add_argument("--tap", action="store_true", help="with the tap, a server and a page")
    a = ap.parse_args()
    a.folder.mkdir(parents=True, exist_ok=True)
    a.uptime = subprocess.run(["uptime"], check=False, capture_output=True,
                              text=True).stdout.strip()
    import rclpy

    with loop_gate.router():
        rclpy.init()
        try:
            result = gate(a)
        finally:
            rclpy.try_shutdown()
    (a.folder / f"tap_{a.label}.json").write_text(json.dumps(result, indent=1))
    print(json.dumps({k: v for k, v in result.items() if k != "gpu"}, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
