"""Make the record of a real tap stream: the run of `docs/validation/studio_live.md` section 4
(studio live design 13; plan "studio live desk, slice 1", task 10). The record is then cut and
made into its two forms by `scripts/record_live_stream.py` (`cut`, then `page`).

    HS_STORE=<MiniPOC store> systemd-run --user --scope -q -p MemoryMax=16G -p MemorySwapMax=0 \
        pixi run -e ros python ros/scripts/record_live_run.py --folder <folder>

It needs the GPU (the plant of the MiniPOC; read `nvidia-smi --query-gpu=memory.free
--format=csv,noheader` first and leave 1 GB), the environment `ros` built (`pixi run -e ros
build-ros`: the plant, the stand-in, the trim controller and the tap), and the studio package in
`ros` (the studio server and the page client run in the Python of this script). The
environment `studio` makes the two forms after the run (`scripts/record_live_stream.py`).

What it starts, in this order (the way of `tap_gate.py`; each wait is on a message of the page,
with a time limit, except the waits of 1 s, 2 s and 2.2 s below):

1. a zenoh router on a free port (`loop_gate.router`; this process and its children connect
   only to it);
2. a studio server of `vessels/minipoc/minipoc.py` (`python -m hydrosandbox_studio --no-open
   --no-kept`, a free port, its run folder in `--folder`) and one page client: a thread keeps
   each message (type, wall time, the main fields). Not `hs studio --live`: that start gives the
   tap no `record` parameter;
3. the tap: `ros2 run hs_studio tap --ros-args -p craft:=<craft file> -p port:=<port> -p
   record:=<folder>/tap`, in a new process group. A wait for `no plant` on the page and the
   complete picture of the worker, then 2 s: the tap is linked before the plant starts;
4. the loop: `loop.launch.py run:=vessels/minipoc/plant.py mode:=realtime realtime_factor:=1.0
   controller:=trim`. A wait for `running`, then for 3 s of sim time (the `time_s` of the poses).

The timeline of the commands of the page (`live_command`, ids 1 to 4):

5. `pause`; a wait for its reply and `paused`; 1 s. `step` 4; its reply; 1 s. `resume`; its
   reply and `running`; 2 s of sim time. `reset`; its reply, epoch 1 and `running`; 2 s of sim
   time of epoch 1;
6. SIGSTOP to the plant process (its publisher stays on the graph and it sends no message, so
   the tap gives `stale`, not `no plant`); a wait for `stale`, then 2.2 s.

What it stops, in this order:

7. SIGTERM to the process group of the tap (a normal end: the tap writes `session.json` of the
   record), SIGCONT to the plant, SIGINT to the launch (`loop_gate.launched`), the page, SIGTERM
   to the server, the router.

Output in `--folder`: `tap/` (the record of the tap), `events.json` (each message of the page),
`facts.json` (the commit, the plant process id, the exit codes), `loop.log`, `tap.log`,
`server.log`.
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
from collections.abc import Callable
from pathlib import Path
from typing import Any

import loop_gate
from loop_gate import RUN_FILE, launched

CRAFT_FILE = loop_gate.ROOT / "vessels" / "minipoc" / "minipoc.py"
"""The craft file of the run file of the MiniPOC: the tap poses its frames (match "same")."""
LIMIT_S = 400.0  # the longest wait for the start of the loop (no source; as START_LIMIT_S)
SERVER_WAIT_S = 60.0  # the longest wait for the studio server (no source)
LINK_WAIT_S = 120.0  # the longest wait for the link of the tap and the picture (no source)
REPLY_WAIT_S = 20.0  # the longest wait for a reply and its state (no source)
SIM_WAIT_S = 60.0  # the longest wait for the sim time of a stretch (no source)
STOP_S = 20.0  # the longest wait for a process group after its signal, then SIGKILL (no source)
RUNNING_SIM_S = 3.0  # the sim time of running before the pause (plan task 10)
AGAIN_SIM_S = 2.0  # the sim time of running after the resume and in epoch 1 (plan task 10)
STEPS = 4  # the steps of the command step: one controller period at 20 ms (design 8.4)
STALE_MORE_S = 2.2  # the wall time after the first stale: two more stale notes (no source)
FIELDS = ("state", "note", "epoch", "step", "time_s", "paused", "id", "action", "success",
          "message", "since_s", "match")
"""The fields of a page message that `events.json` keeps."""

_START = time.monotonic()


def _now() -> float:
    return round(time.monotonic() - _START, 3)


class Page:
    """A page client of the studio server: a thread keeps each message, the newest state of the
    link, the newest pose and the replies; `command` sends a `live_command`."""

    def __init__(self, port: int) -> None:
        from hydrosandbox_studio.protocol import PROTOCOL
        from websockets.sync.client import connect

        self.ws = connect(f"ws://127.0.0.1:{port}/ws", max_size=None)
        self.ws.send(json.dumps({"type": "open", "protocol": PROTOCOL}))
        self.got: list[dict[str, Any]] = []
        self.state: str | None = None
        self.epoch: int | None = None
        self.time_s: float | None = None
        self.step: int | None = None
        self.replies: dict[int, dict[str, Any]] = {}
        self.complete = False
        self._thread = threading.Thread(target=self._read, daemon=True)
        self._thread.start()

    def _read(self) -> None:
        try:
            while True:
                header = json.loads(self.ws.recv())
                for _ in header.get("arrays", ()):
                    self.ws.recv()
                kind = header["type"]
                if kind == "live_link":
                    self.state = header["state"]
                    print(f"{_now():8.2f} link {header['state']} {header['note']!r} "
                          f"pose t={self.time_s} epoch={self.epoch}", flush=True)
                elif kind == "live_pose":
                    self.epoch, self.time_s, self.step = (header["epoch"], header["time_s"],
                                                          header["step"])
                elif kind == "live_reply":
                    self.replies[header["id"]] = header
                    print(f"{_now():8.2f} reply {header}", flush=True)
                elif kind == "picture" and header.get("state") == "complete":
                    self.complete = True
                self.got.append({"t": _now(), "type": kind,
                                 **{key: header[key] for key in FIELDS if key in header}})
        except Exception:  # noqa: BLE001 (the socket closes at the end)
            return

    def command(self, number: int, action: str, steps: int | None = None) -> None:
        print(f"{_now():8.2f} command {number} {action} {steps} at pose t={self.time_s} "
              f"step={self.step}", flush=True)
        self.got.append({"t": _now(), "type": "sent live_command", "id": number,
                         "action": action, "steps": steps})
        self.ws.send(json.dumps({"type": "live_command", "id": number, "action": action,
                                 "steps": steps}))

    def close(self) -> None:
        self.ws.close()
        self._thread.join(5)


def _wait(condition: Callable[[], bool], what: str, limit_s: float,
          *watched: subprocess.Popen[bytes]) -> None:
    """Wait until `condition`; fail after `limit_s` or when a process of `watched` ends."""
    end = time.monotonic() + limit_s
    while not condition():
        if time.monotonic() > end:
            raise RuntimeError(f"no {what} in {limit_s} s")
        for process in watched:
            if process.poll() is not None:
                raise RuntimeError(f"a process ended (exit {process.returncode}) before {what}")
        time.sleep(0.02)
    print(f"{_now():8.2f} {what}", flush=True)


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


def _plant_pid(launch: subprocess.Popen[bytes]) -> int:
    """The process id of the plant node in the process group of the launch."""
    found = subprocess.run(["pgrep", "-g", str(launch.pid), "-f", "lib/hs_plant/plant "],
                           capture_output=True, text=True, check=False).stdout.split()
    if len(found) != 1:
        raise RuntimeError(f"not one plant process: {found}")
    return int(found[0])


def _sim(page: Page, epoch: int | None, at_least_s: float) -> Callable[[], bool]:
    return lambda: (epoch is None or page.epoch == epoch) and (page.time_s or 0.0) >= at_least_s


def _commands(page: Page, launch: subprocess.Popen[bytes], tap: subprocess.Popen[bytes],
              facts: dict[str, Any]) -> None:
    """Steps 5 and 6 of the module docstring with the loop running, and the stop of `tap` (the
    first stop of step 7, while the plant is stopped)."""
    _wait(lambda: page.state == "running", "running", LIMIT_S, launch)
    _wait(_sim(page, None, (page.time_s or 0.0) + RUNNING_SIM_S), "the sim time of running",
          SIM_WAIT_S, launch)
    page.command(1, "pause")
    _wait(lambda: 1 in page.replies and page.state == "paused", "paused and reply 1",
          REPLY_WAIT_S)
    time.sleep(1.0)
    page.command(2, "step", STEPS)
    _wait(lambda: 2 in page.replies, "reply 2", REPLY_WAIT_S)
    time.sleep(1.0)
    page.command(3, "resume")
    _wait(lambda: 3 in page.replies and page.state == "running", "running and reply 3",
          REPLY_WAIT_S)
    _wait(_sim(page, None, (page.time_s or 0.0) + AGAIN_SIM_S), "the sim time after resume",
          SIM_WAIT_S, launch)
    page.command(4, "reset")
    _wait(lambda: 4 in page.replies, "reply 4", REPLY_WAIT_S)
    _wait(lambda: page.epoch == 1 and page.state == "running", "epoch 1 running", SIM_WAIT_S,
          launch)
    _wait(_sim(page, 1, AGAIN_SIM_S), "the sim time of epoch 1", SIM_WAIT_S, launch)
    pid = _plant_pid(launch)
    facts["plant_pid"] = pid
    os.kill(pid, signal.SIGSTOP)
    facts["sigstop_at_s"] = _now()
    print(f"{_now():8.2f} SIGSTOP to the plant {pid}", flush=True)
    try:
        _wait(lambda: page.state == "stale", "stale", REPLY_WAIT_S)
        time.sleep(STALE_MORE_S)
        facts["tap_exit_code"] = _stop(tap, signal.SIGTERM)
        print(f"{_now():8.2f} the tap ended {facts['tap_exit_code']}", flush=True)
    finally:
        os.kill(pid, signal.SIGCONT)


def record(folder: Path) -> dict[str, Any]:
    """The run of the module docstring; the facts of `facts.json`."""
    facts: dict[str, Any] = {"record": str(folder / "tap"), "commit": subprocess.run(
        ["git", "-C", str(loop_gate.ROOT), "rev-parse", "HEAD"], capture_output=True,
        text=True, check=False).stdout.strip()}
    page: Page | None = None
    with loop_gate.router() as endpoint:
        facts["router"] = endpoint
        port = _free_port()
        env = dict(os.environ, HYDROSANDBOX_STUDIO_RUN=str(folder / "run"))
        with (folder / "server.log").open("w") as log:
            server = subprocess.Popen(
                [sys.executable, "-m", "hydrosandbox_studio", str(CRAFT_FILE), "--port",
                 str(port), "--no-open", "--no-kept"], env=env, stdout=log,
                stderr=subprocess.STDOUT, start_new_session=True)
        tap: subprocess.Popen[bytes] | None = None
        try:
            end = time.monotonic() + SERVER_WAIT_S
            while True:
                try:
                    socket.create_connection(("127.0.0.1", port), timeout=0.2).close()
                    break
                except OSError:
                    if time.monotonic() > end or server.poll() is not None:
                        raise RuntimeError("no studio server") from None
                    time.sleep(0.1)
            page = Page(port)
            with (folder / "tap.log").open("w") as log:
                tap = subprocess.Popen(
                    ["ros2", "run", "hs_studio", "tap", "--ros-args", "-p",
                     f"craft:={CRAFT_FILE}", "-p", f"port:={port}", "-p",
                     f"record:={folder / 'tap'}"], env=env, stdout=log,
                    stderr=subprocess.STDOUT, start_new_session=True)
            reader = page
            _wait(lambda: reader.state == "no plant" and reader.complete,
                  "no plant and the complete picture", LINK_WAIT_S, tap, server)
            time.sleep(2.0)
            with launched(folder / "loop.log", f"run:={RUN_FILE}", "mode:=realtime",
                          "realtime_factor:=1.0", "controller:=trim") as launch:
                _commands(page, launch, tap, facts)
                tap = None
        finally:
            if tap is not None:
                facts["tap_exit_code"] = _stop(tap, signal.SIGTERM)
            if page is not None:
                time.sleep(0.5)
                page.close()
            facts["server_exit_code"] = _stop(server, signal.SIGTERM)
    if page is not None:
        (folder / "events.json").write_text(json.dumps(page.got, indent=0))
    return facts


def main() -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").split("\n\n")[0])
    parser.add_argument("--folder", type=Path, required=True,
                        help="the output folder (on the SSD, not /tmp)")
    args = parser.parse_args()
    folder: Path = args.folder.expanduser().resolve()
    folder.mkdir(parents=True, exist_ok=True)
    facts = record(folder)
    (folder / "facts.json").write_text(json.dumps(facts, indent=1))
    print(json.dumps(facts, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
