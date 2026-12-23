"""Gate 1 of the live desk (design `2026-12-18-live-desk-design.md` section 9, gate 1; plan
"live desk, slice 1", task 3; record `docs/validation/live_desk.md` section 3): the MiniPOC plant
in real time with the foxglove bridge, with and without a page of the desk open in Chrome on the
GPU. A spike: the numbers only. Task 14 runs it again on the copy in `desk/web` with the boat
(`--desk`, record section 4).

    HS_STORE=<store> systemd-run --user --scope -q -p MemoryMax=16G -p MemorySwapMax=0 \
        pixi run -e ros python ros/scripts/desk_gate.py --folder <folder> --label <label> \
        [--desk <craft file> [--loop <vessel>]] [--sea <sea>] \
        (--without | --page-url http://127.0.0.1:<p>/ | (nothing with --desk)) \
        [--quality low|medium|high --fps-cap 30|60]

With `--desk <craft file>` the page is the desk of this repository as `hs desk` serves it: the
gate starts `hs desk <craft file> --no-open` (`hydrosandbox_studio.desk`: the scene node
`hs_scene`, `foxglove_bridge` on `BRIDGE_PORT` and the built page `desk/web/build`; build it
before with `pixi run -e desk build-desk`) in place of its own bridge (step 2), also with
`--without`. It waits until the scene node built its scene, then uses the address that `hs desk`
prints. With `--loop sifly|minipoc|poc` the run flies the loop of the vessel with its controller
node of fcs-sandbox2 (`vessel_loop_gate.gate_realtime`, its first strategy; `FCS_SANDBOX2` and the
`HS_STORE` of the vessel) in place of the MiniPOC plant alone of step 4. `--sea`: a sea of
`scripts/plant_gate.py` from the start of the run. The SiFly records from before 2026-12-22 flew the
firmware contract loop (the plant, the M7 stand-in, the FS2 contract node), so they do not compare
one to one. Else serve the page before the run (for fcs-webgui:
`npm run preview -- --port <p>` in its build folder). Use `127.0.0.1` in the URL, not `localhost`:
the page opens `ws://<host of the page>:<port>`, and `localhost` can go to `::1`.

One run, in this order:

1. A zenoh router on a free port (`gate_parts.router`); this process and its children use only it.
2. `foxglove_bridge` on port 8865 (`BRIDGE_PORT`, the default port of the page), address
   127.0.0.1, in its own process group, also with `--without` (only Chrome is left out).
   With `--topics`, the bridge advertises only those topics (`topic_whitelist`).
3. With `--client-only`: no Chrome; a client of the bridge in this process (`BridgeClient`)
   subscribes to each advertised channel, as the page does, and reads and drops each message (the
   split runs of record section 3.4). Else, unless `--without`: Chrome (`/usr/bin/google-chrome`),
   headed, with a new profile in `<folder>/profiles/<label>`, on `<page-url>?port=8865`. Before the
   page loads, a script of the page sets the saved settings of the viewer in localStorage
   (`fcs-viewer-quality` = `--quality`, `fcs-viewer-fps` = `--fps-cap`; the keys of fcs-webgui
   `src/lib/sim/stores/renderQuality.ts` and `frameCap.ts`). The same script counts, for each second
   of wall time: the animation frames, and the animation frames in which the page called
   `GPUCanvasContext.getCurrentTexture` (a frame that the viewer drew to its canvas; the frame cap
   of the page acts in `setAnimationLoop`, so only this count shows the cap). It also wraps
   `WebSocket` and keeps the URL, the subprotocol, the topics that the page subscribed to and the
   count and bytes of the messages, and the messages of each subscription in each second of wall
   time (the binary frames of op 1 of the foxglove protocol). The run waits until the viewer
   draws (with `--desk` also until the viewer shows none of `NO_SCENE`: the boat is drawn), then
   `SETTLE_S`, takes one screenshot (`<folder>/../shots/`), then starts the loop. With `--desk`
   a second screenshot at the end of the epoch.
4. The flight of the plant alone of `gate_parts.py` (`fly_trim`: the MiniPOC run file, factor 1,
   the command of the trim held, no controller, the reset after the first step, `--seconds` of sim
   time of epoch 1), with windows of 10 s of sim time. The records from before 2026-12-22 flew the
   loop of three processes (the plant, the M7 stand-in, the trim controller).
5. The end: Chrome, the bridge, the loop and the router stop (process groups); only the
   processes that this run started.

Chrome is driven through the DevTools protocol over a websocket (the package `websockets` of the
environment `ros`), so the script needs no Node package. The flags are those of the studio live
gate (`docs/validation/studio_live.md` section 5): the GPU, WebGPU, and three flags that keep the
animation frames of a covered window; viewport 1280 x 800 at device pixel ratio 1; focus
emulation on (as Playwright sets it for each page; without it the page got no animation frames
after the first on this desktop).

The result (`<folder>/desk_<label>.json`):

- `plant`: the result of the flight (`whole`: steps, late steps, mean step, mean publication; the
  windows `w00_10` ... `w50_60`; the largest steps; sim and wall time of the epoch);
- `epoch_wall`: the wall time (`time.time()`) of the reset and of the end of the epoch;
- `gpu`: `nvidia-smi` each `GPU_EVERY_S` (memory used and free of the card, compute processes)
  and its summary before the run and in the epoch;
- `page` (not with `--without`): the renderer (WebGL2 renderer, WebGPU adapter), the settings
  read back from localStorage, the view (a sky failure, the visibility), the window size, the
  frames per s in the epoch (animation frames and drawn frames), the link to the bridge, the
  errors of the page, the screenshot; `rates`: the messages per s of each topic in the epoch and
  the `set` calls per s of the stores of `RATE_GROUPS`;
- `desk` (with `--desk`): the address of the page, the log of the ROS side, the time to the
  scene, the exit code of `hs desk`.

A page run is void (`page.void` gives the reason, the exit code is 2) when the viewer drew no
frame in the epoch, or none in `STOPPED_S` whole seconds one after the other in it; when the
settings read back are not those asked; when no websocket of the page to the bridge opened; when
the page shows "The 3D sky failed to load"; when the renderer is a software rasteriser; or (with
`--desk`) when the viewer shows no boat before the loop or at the end.
"""

from __future__ import annotations

import argparse
import base64
import contextlib
import json
import math
import os
import re
import shutil
import signal
import socket
import subprocess
import sys
import threading
import time
import urllib.parse
import urllib.request
from collections.abc import Iterator
from pathlib import Path
from typing import Any, Self

from websockets.typing import Subprotocol

sys.path.insert(0, str(Path(__file__).resolve().parent))
import gate_parts
import vessel_loop_gate

BRIDGE_PORT = 8865  # the default bridge port of the page (fcs-webgui `src/lib/ros/url.ts`)
CHROME = "/usr/bin/google-chrome"
VIEWPORT = (1280, 800)  # the window of the studio live gate (studio_live.md section 5)
GPU_FLAGS = os.environ.get(
    "HS_CHROME_FLAGS",
    "--enable-gpu --ignore-gpu-blocklist --use-angle=gl --enable-unsafe-webgpu").split()
"""`HS_CHROME_FLAGS` replaces them. A laptop with two GPUs needs it: `live_desk.md` 8.
The GPU and WebGPU flags of the studio live gate (`studio/web/scripts/live_gate.mjs` of
40db8a1d, now removed; studio_live.md 5), with no `--enable-features=Vulkan` (ruling R-T12c):
with that flag this Chrome showed no 2-D canvas and no WebGL canvas (the plots and the attitude
visualizer were empty), only the WebGPU canvas (live_desk.md 3.1)."""
AWAKE_FLAGS = ["--disable-background-timer-throttling",
               "--disable-backgrounding-occluded-windows", "--disable-renderer-backgrounding"]
"""A window that the desktop covers keeps its animation frames and its timers (as above)."""
START_LIMIT_S = 30.0  # the longest wait for Chrome or the bridge to listen (no source)
DRAW_LIMIT_S = 120.0  # the wait for the first drawn frame (no source; live_gate.mjs, 40db8a1d)
STEADY_S = 3  # drawn frames in each of the last 3 whole seconds: the page draws (no source)
SETTLE_S = 5.0  # the wait after the page draws, before the loop (no source; page_gate.py, 40db8a1d)
GPU_EVERY_S = 5.0  # the time between two reads of nvidia-smi (no source; page_gate.py, 40db8a1d)
STOPPED_S = 2
"""Whole seconds of the epoch one after the other with no drawn frame that make a page run void
(no source)."""
EDGE_S = 1  # whole seconds left out at each end of the epoch for the frame rates (no source)
GPU_FREE_MIN_MIB = 4096
"""The least free GPU memory to start a run (no source). A run needs about 1 GB: the plant
(776 MiB, live_desk.md 1.2) and the Chrome of the page (147 to 177 MiB, studio_live.md 5.4); 1 GB
stays free (the rule of the machine)."""
WINDOWS = {f"w{lo:02d}_{lo + 10:02d}": (float(lo), float(lo + 10)) for lo in range(0, 60, 10)}
"""The windows of 10 s of sim time of the gate result (as `burst_probe.WINDOWS`)."""
SOFTWARE = ("swiftshader", "llvmpipe", "softpipe", "software")
"""The words of the name of a software rasteriser (as `studio/web/scripts/renderer.mjs`)."""
SUBPROTOCOL = Subprotocol("foxglove.sdk.v1")  # the only one of bridge 3.6 (live_desk.md 2)
SKY_FAILED = "The 3D sky failed to load"  # fcs-webgui `ViewerPanel.svelte`, view 'sky-failed'
NO_SCENE = ("Waiting for /fcs/scene", "Building vessel")
"""The words of the viewer before the boat is drawn (`desk/web` `ViewerPanel.svelte:199`)."""
DESK_URL = re.compile(r"^hs desk: (http://\S+)$", re.MULTILINE)
"""The line of `hs desk` with the address of the page (`hydrosandbox_studio.desk.SERVES`)."""
DESK_LOG = re.compile(r"^hs desk: hs_scene and foxglove_bridge start .*\(log: (\S+)\)$",
                      re.MULTILINE)
"""The line of `hs desk` with the log of its ROS side (`hydrosandbox_studio.desk.STARTS`)."""
SCENE_UP = "scene of "
"""The words of the log line of the scene node when its scene is built (`hs_scene.scene_node`)."""
DESK_STOP_S = 20.0
"""The wait for `hs desk` to end after SIGTERM: its own stop takes at most 5 s for the build and
5 s for the ROS side (`hydrosandbox_studio.desk.STOP_S`), then 10 s more (no source)."""
RATE_GROUPS = {"vn300": ("schema", "hs_interfaces/msg/Vn300Sample"),
               "radars": ("schema", "hs_interfaces/msg/RadarSample"),
               "actuators": ("topic", "/fcs/actuators/command", "/fcs/actuators/state")}
"""The channels of the page stores of record section 4: the `vn300` store takes each sensor topic
of type `Vn300Sample` (`vessel/vn300.ts:23`), `radarReadings` each of type `RadarSample`
(`vessel/linkOverlays.ts:184`), `actuators` the two actuator topics
(`vessel/actuatorCommands.ts:52`). Each store calls `set` one time for each message of its
channels (`ros/topics.ts` `watchTopics` calls the handler one time for each message)."""

PAGE_SCRIPT = """
(() => {
  try {
    localStorage.setItem('fcs-viewer-quality', %(quality)s);
    localStorage.setItem('fcs-viewer-fps', %(fps)s);
  } catch (e) { /* about:blank has no localStorage */ }
  const g = window.__deskGate = {raf: {}, drawn: {}, sockets: []};
  const bump = (table) => {
    const s = Math.floor((performance.timeOrigin + performance.now()) / 1000);
    table[s] = (table[s] || 0) + 1;
  };
  let frame = 0, counted = -1;
  if (window.GPUCanvasContext) {
    const get = GPUCanvasContext.prototype.getCurrentTexture;
    GPUCanvasContext.prototype.getCurrentTexture = function (...a) {
      if (counted !== frame) { counted = frame; bump(g.drawn); }
      return get.apply(this, a);
    };
  }
  const tick = () => { frame += 1; bump(g.raf); requestAnimationFrame(tick); };
  requestAnimationFrame(tick);
  const Socket = window.WebSocket;
  window.WebSocket = class extends Socket {
    constructor(...given) {
      super(...given);
      const r = {url: String(given[0]), offered: given[1] ?? null, protocol: null,
                 opened: false, closed: null, messages: 0, bytes: 0, channels: {},
                 subscribed: [], subs: {}, perSub: {}, schemas: {}};
      g.sockets.push(r);
      this.addEventListener('open', () => { r.opened = true; r.protocol = this.protocol; });
      this.addEventListener('close', (e) => { r.closed = e.code; });
      this.addEventListener('message', (e) => {
        r.messages += 1;
        if (typeof e.data === 'string') {
          r.bytes += e.data.length;
          try {
            const m = JSON.parse(e.data);
            if (m.op === 'advertise')
              for (const c of m.channels) {
                r.channels[c.id] = c.topic;
                r.schemas[c.id] = c.schemaName;
              }
          } catch (err) { /* not JSON */ }
        } else {
          r.bytes += e.data.byteLength ?? e.data.size ?? 0;
          // A binary frame of the foxglove protocol: op 1 (message data), then the
          // subscription id (uint32, little endian).
          if (e.data instanceof ArrayBuffer && e.data.byteLength >= 5) {
            const v = new DataView(e.data);
            if (v.getUint8(0) === 1) bump(r.perSub[v.getUint32(1, true)] ??= {});
          }
        }
      });
      const send = this.send.bind(this);
      this.send = (data) => {
        if (typeof data === 'string') {
          try {
            const m = JSON.parse(data);
            if (m.op === 'subscribe')
              for (const s of m.subscriptions) {
                r.subscribed.push(s.channelId);
                r.subs[s.id] = s.channelId;
              }
          } catch (err) { /* not JSON */ }
        }
        return send(data);
      };
    }
  };
})();
"""
"""The script of each document of the page (module docstring, step 3)."""

FACTS_SCRIPT = """
(async () => {
  const c = document.createElement('canvas').getContext('webgl2');
  let renderer = null;
  if (c !== null) {
    const i = c.getExtension('WEBGL_debug_renderer_info');
    renderer = c.getParameter(i ? i.UNMASKED_RENDERER_WEBGL : c.RENDERER);
  }
  const adapter = await navigator.gpu?.requestAdapter();
  const info = adapter?.info;
  return {
    renderer,
    adapter: info === undefined ? null : {vendor: info.vendor, architecture: info.architecture,
      device: info.device, description: info.description,
      fallback: info.isFallbackAdapter ?? null},
    settings: {quality: localStorage.getItem('fcs-viewer-quality'),
               fps: localStorage.getItem('fcs-viewer-fps')},
    window: [innerWidth, innerHeight, devicePixelRatio],
    canvases: document.querySelectorAll('canvas').length,
    userAgent: navigator.userAgent,
  };
})()
"""


def _port_free(port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
        # A closed link of the run before stays in TIME_WAIT on this port; the bridge binds
        # with SO_REUSEADDR, so the check does too (a listener still makes the bind fail).
        probe.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            probe.bind(("127.0.0.1", port))
        except OSError:
            return False
    return True


def _wait_port(port: int, process: subprocess.Popen[bytes], what: str, log: Path) -> None:
    end = time.monotonic() + START_LIMIT_S
    while True:
        try:
            socket.create_connection(("127.0.0.1", port), timeout=0.2).close()
            return
        except OSError:
            if process.poll() is not None or time.monotonic() > end:
                raise RuntimeError(f"{what} did not listen on {port}:\n"
                                   f"{log.read_text()[-2000:]}") from None
            time.sleep(0.05)


def _end_group(process: subprocess.Popen[bytes], first: int) -> None:
    """Signal `first` to the process group of `process`, wait, then SIGKILL the group."""
    try:
        os.killpg(process.pid, first)
        process.wait(timeout=gate_parts.STOP_S)
    except (ProcessLookupError, subprocess.TimeoutExpired):
        pass
    with contextlib.suppress(ProcessLookupError):  # a child can outlive the leader
        os.killpg(process.pid, signal.SIGKILL)
    process.wait()


@contextlib.contextmanager
def bridge(log: Path, topics: list[str] | None = None) -> Iterator[subprocess.Popen[bytes]]:
    """`foxglove_bridge` on `BRIDGE_PORT` in its own process group (as `ros/tests/test_bridge.py`).
    It reads the zenoh router of `gate_parts.router` through the environment. `topics`: the bridge
    advertises only these topic names (its parameter `topic_whitelist`, a list of ECMAScript
    regular expressions; the name is in the library of foxglove_bridge 3.6.0)."""
    if not _port_free(BRIDGE_PORT):
        raise RuntimeError(f"port {BRIDGE_PORT} is in use: another bridge or desk runs")
    with log.open("w") as out:
        process = subprocess.Popen(
            ["ros2", "run", "foxglove_bridge", "foxglove_bridge", "--ros-args",
             "-p", f"port:={BRIDGE_PORT}", "-p", "address:=127.0.0.1",
             *(["-p", "topic_whitelist:=[" + ",".join(
                 "'^" + re.escape(t) + "$'" for t in topics) + "]"] if topics else [])],
            env=os.environ.copy(), start_new_session=True, stdout=out, stderr=subprocess.STDOUT)
    try:
        _wait_port(BRIDGE_PORT, process, "the bridge", log)
        yield process
    finally:
        _end_group(process, signal.SIGINT)


@contextlib.contextmanager
def desk_side(craft: Path, log: Path, out: dict[str, Any]) -> Iterator[str]:
    """`hs desk <craft> --no-open` (`hydrosandbox_studio.desk`: the scene node, the bridge on
    `BRIDGE_PORT` and the built page of `desk/web`) in its own session; it reads the zenoh router
    of `gate_parts.router` through the environment. It gives the address of the page when the
    scene node built its scene (the log line `SCENE_UP`). At the end: SIGTERM to `hs desk` (it
    stops its ROS group), then SIGKILL to its group after `DESK_STOP_S`."""
    if not _port_free(BRIDGE_PORT):
        raise RuntimeError(f"port {BRIDGE_PORT} is in use: another bridge or desk runs")
    hs = shutil.which("hs")
    if hs is None:
        raise RuntimeError("no program hs on PATH")
    started = time.monotonic()
    url: str | None = None
    ros_log: Path | None = None
    with log.open("w") as handle:
        process = subprocess.Popen(
            [hs, "desk", str(craft), "--no-open", "--bridge-port", str(BRIDGE_PORT)],
            env=os.environ.copy(), start_new_session=True, stdout=handle,
            stderr=subprocess.STDOUT)
    try:
        end = time.monotonic() + DRAW_LIMIT_S
        while True:
            text = log.read_text()
            url = url or ((m := DESK_URL.search(text)) and m[1])
            ros_log = ros_log or ((m := DESK_LOG.search(text)) and Path(m[1]))
            if url and ros_log and ros_log.exists() and SCENE_UP in ros_log.read_text():
                break
            if process.poll() is not None or time.monotonic() > end:
                raise RuntimeError(f"hs desk gave no scene:\n{text[-2000:]}")
            time.sleep(0.2)
        _wait_port(BRIDGE_PORT, process, "the bridge of hs desk", log)
        out.update({"url": url, "ros_log": str(ros_log),
                    "scene_after_s": time.monotonic() - started})
        yield url
    finally:
        try:
            process.send_signal(signal.SIGTERM)
            out["exit_code"] = process.wait(timeout=DESK_STOP_S)
        except subprocess.TimeoutExpired:
            out["exit_code"] = "killed"
        with contextlib.suppress(ProcessLookupError):
            os.killpg(process.pid, signal.SIGKILL)
        process.wait()
        if ros_log is not None and ros_log.exists():
            shutil.copy(ros_log, log.with_suffix(".ros.log"))


class BridgeClient:
    """A websocket client of the bridge that draws nothing (`--client-only`): it offers
    `foxglove.sdk.v1`, subscribes to each channel that the bridge advertises (as the page does)
    and reads and drops each message. It keeps the count and the bytes of the messages."""

    def __init__(self) -> None:
        from websockets.sync.client import connect

        self._socket = connect(f"ws://127.0.0.1:{BRIDGE_PORT}", subprotocols=[SUBPROTOCOL],
                               max_size=None, ping_interval=None, open_timeout=START_LIMIT_S)
        self.record: dict[str, Any] = {"url": f"ws://127.0.0.1:{BRIDGE_PORT}",
                                       "offered": [SUBPROTOCOL],
                                       "protocol": self._socket.subprotocol, "opened": True,
                                       "closed": None, "messages": 0, "bytes": 0,
                                       "channels": {}, "subscribed": []}
        self._thread = threading.Thread(target=self._read, daemon=True)
        self._thread.start()

    def _read(self) -> None:
        from websockets.exceptions import ConnectionClosed

        r = self.record
        try:
            for message in self._socket:
                r["messages"] += 1
                r["bytes"] += len(message)
                if isinstance(message, str):
                    data = json.loads(message)
                    if data.get("op") == "advertise":
                        new = [c for c in data["channels"] if str(c["id"]) not in r["channels"]]
                        for c in new:
                            r["channels"][str(c["id"])] = c["topic"]
                        if new:
                            first = len(r["subscribed"])
                            r["subscribed"] += [c["id"] for c in new]
                            self._socket.send(json.dumps({"op": "subscribe", "subscriptions": [
                                {"id": first + i, "channelId": c["id"]}
                                for i, c in enumerate(new)]}))
        except ConnectionClosed as closed:
            r["closed"] = closed.rcvd.code if closed.rcvd else None
        except Exception as error:  # noqa: BLE001  (the JSON records it; the count stops here)
            r["error"] = repr(error)

    def close(self) -> dict[str, Any]:
        self._socket.close()
        self._thread.join(5.0)  # no source
        return self.record


@contextlib.contextmanager
def client(out: dict[str, Any]) -> Iterator[BridgeClient]:
    """The client of `--client-only`; `out["records"]` gets its record at the end."""
    reader = BridgeClient()
    try:
        yield reader
    finally:
        out["records"] = {"sockets": [reader.close()]}


class GpuSampler:
    """A thread that reads `nvidia-smi` each `GPU_EVERY_S` (as `page_gate.GpuSampler`, 40db8a1d)."""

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


class Chrome:
    """Chrome, headed, with a new profile, driven through the DevTools protocol."""

    def __init__(self, profile: Path, log: Path) -> None:
        if profile.exists():
            shutil.rmtree(profile)
        profile.mkdir(parents=True)
        self._log = log.open("w")
        self.process = subprocess.Popen(
            [CHROME, f"--user-data-dir={profile}", "--remote-debugging-port=0",
             "--no-first-run", "--no-default-browser-check", "--password-store=basic",
             f"--window-size={VIEWPORT[0]},{VIEWPORT[1]}", "--force-device-scale-factor=1",
             *GPU_FLAGS, *AWAKE_FLAGS, "--new-window", "about:blank"],
            start_new_session=True, stdout=self._log, stderr=subprocess.STDOUT)
        try:
            self._socket = self._connect(profile, log)
        except BaseException:  # a Chrome that started and failed later ends here too
            _end_group(self.process, signal.SIGTERM)
            self._log.close()
            raise
        self._next = 0
        self._answers: dict[int, dict[str, Any]] = {}
        self._ready = threading.Condition()
        self.errors: list[dict[str, Any]] = []
        self.console_messages = 0
        self._reader = threading.Thread(target=self._read, daemon=True)
        self._reader.start()

    def _connect(self, profile: Path, log: Path) -> Any:
        """The DevTools websocket of the first page of this Chrome."""
        from websockets.sync.client import connect

        port_file = profile / "DevToolsActivePort"
        end = time.monotonic() + START_LIMIT_S
        while not (port_file.exists() and port_file.read_text().count("\n") >= 1):
            if self.process.poll() is not None or time.monotonic() > end:
                raise RuntimeError(f"Chrome gave no DevTools port (log {log})")
            time.sleep(0.05)
        port = int(port_file.read_text().split()[0])
        targets: list[dict[str, Any]] = []
        while not targets:
            with urllib.request.urlopen(f"http://127.0.0.1:{port}/json/list") as answer:
                targets = [t for t in json.load(answer) if t["type"] == "page"]
            if not targets:
                if time.monotonic() > end:
                    raise RuntimeError("Chrome has no page target")
                time.sleep(0.1)
        return connect(targets[0]["webSocketDebuggerUrl"], max_size=None, ping_interval=None,
                       open_timeout=START_LIMIT_S)

    def _read(self) -> None:
        from websockets.exceptions import ConnectionClosed

        try:
            for raw in self._socket:
                message = json.loads(raw)
                if "id" in message:
                    with self._ready:
                        self._answers[message["id"]] = message
                        self._ready.notify_all()
                else:
                    self._event(message)
        except ConnectionClosed:
            pass

    def _event(self, message: dict[str, Any]) -> None:
        method, params = message.get("method"), message.get("params", {})
        if method == "Runtime.exceptionThrown":
            details = params["exceptionDetails"]
            self.errors.append({"t": time.time(), "kind": "exception",
                                "text": details.get("exception", {}).get("description")
                                or details.get("text")})
        elif method == "Runtime.consoleAPICalled":
            self.console_messages += 1
            if params.get("type") == "error":
                self.errors.append({"t": time.time(), "kind": "console", "text": " ".join(
                    str(a.get("value", a.get("description", ""))) for a in params["args"])})
        elif method == "Log.entryAdded" and params["entry"]["level"] == "error":
            entry = params["entry"]
            self.errors.append({"t": time.time(), "kind": f"log {entry.get('source')}",
                                "text": entry.get("text"), "url": entry.get("url")})

    def send(self, method: str, limit_s: float = 30.0, **params: Any) -> dict[str, Any]:
        with self._ready:
            self._next += 1
            ask = self._next
        self._socket.send(json.dumps({"id": ask, "method": method, "params": params}))
        with self._ready:
            if not self._ready.wait_for(lambda: ask in self._answers, limit_s):
                raise RuntimeError(f"no answer of Chrome to {method} in {limit_s} s")
            answer = self._answers.pop(ask)
        if "error" in answer:
            raise RuntimeError(f"Chrome: {method}: {answer['error']}")
        return answer["result"]

    def evaluate(self, expression: str, limit_s: float = 30.0) -> Any:
        result = self.send("Runtime.evaluate", limit_s, expression=expression,
                           returnByValue=True, awaitPromise=True)
        if "exceptionDetails" in result:
            raise RuntimeError(f"page script: {result['exceptionDetails']}")
        return result["result"].get("value")

    def close(self) -> None:
        with contextlib.suppress(Exception):
            self.send("Browser.close", 5.0)
        with contextlib.suppress(Exception):
            self._socket.close()
        try:
            self.process.wait(timeout=10.0)  # no source
        except subprocess.TimeoutExpired:
            pass
        _end_group(self.process, signal.SIGTERM)
        self._log.close()


def _page_url(page_url: str) -> str:
    parts = urllib.parse.urlsplit(page_url)
    query = [(k, v) for k, v in urllib.parse.parse_qsl(parts.query) if k != "port"] + [
        ("port", str(BRIDGE_PORT))]
    return urllib.parse.urlunsplit(parts._replace(query=urllib.parse.urlencode(query)))


def _no_scene(chrome: Chrome) -> bool:
    """True when the viewer shows one of `NO_SCENE` (no boat drawn)."""
    return bool(chrome.evaluate(
        "(() => { const t = document.body.innerText; return "
        + " || ".join(f"t.includes({w!r})" for w in NO_SCENE) + "; })()"))


def _drawn_seconds(chrome: Chrome) -> dict[int, int]:
    table = chrome.evaluate("window.__deskGate ? window.__deskGate.drawn : {}") or {}
    return {int(k): v for k, v in table.items()}


@contextlib.contextmanager
def page(a: argparse.Namespace, out: dict[str, Any]) -> Iterator[Chrome]:
    """Chrome on the page, drawn and settled (module docstring, step 3); `out` gets its facts."""
    chrome = Chrome(a.folder / "profiles" / a.label, a.folder / f"{a.label}.chrome.log")
    try:
        chrome.send("Runtime.enable")
        chrome.send("Log.enable")
        chrome.send("Page.enable")
        # Without focus emulation Chrome gave the page one animation frame and then no more
        # (measured 2026-12-18 on this desktop, KDE on Wayland); Playwright sends it for each
        # page, so the studio live gate had it.
        chrome.send("Emulation.setFocusEmulationEnabled", enabled=True)
        chrome.send("Emulation.setDeviceMetricsOverride", width=VIEWPORT[0], height=VIEWPORT[1],
                    deviceScaleFactor=1, mobile=False)
        chrome.send("Page.addScriptToEvaluateOnNewDocument", source=PAGE_SCRIPT % {
            "quality": json.dumps(a.quality), "fps": json.dumps(str(a.fps_cap))})
        url = _page_url(a.page_url)
        opened = time.time()
        chrome.send("Page.navigate", url=url)
        end = time.monotonic() + DRAW_LIMIT_S
        while True:
            now = int(time.time())
            drawn = _drawn_seconds(chrome)
            if all(drawn.get(s, 0) > 0 for s in range(now - STEADY_S, now)):
                break
            if time.monotonic() > end:
                break  # the run goes on: the facts below show the page that did not draw
            time.sleep(1.0)
        out["url"] = url
        out["drawn_after_s"] = time.time() - opened
        if a.desk is not None:  # the boat: the viewer no longer waits for the scene
            while _no_scene(chrome) and time.monotonic() < end:
                time.sleep(0.5)
            out["boat_after_s"] = time.time() - opened
            out["no_scene_before_loop"] = _no_scene(chrome)
        out["facts"] = chrome.evaluate(FACTS_SCRIPT)
        out["sky_failed"] = chrome.evaluate(f"document.body.innerText.includes({SKY_FAILED!r})")
        time.sleep(SETTLE_S)
        shot = a.folder.parent / "shots" / f"desk_gate_{a.label}.png"
        shot.parent.mkdir(parents=True, exist_ok=True)
        shot.write_bytes(base64.b64decode(
            chrome.send("Page.captureScreenshot", format="png")["data"]))
        out["screenshot"] = str(shot)
        yield chrome
        out["records"] = chrome.evaluate("window.__deskGate")
        out["visibility_at_end"] = chrome.evaluate("document.visibilityState")
        out["sky_failed_at_end"] = chrome.evaluate(
            f"document.body.innerText.includes({SKY_FAILED!r})")
        if a.desk is not None:
            out["no_scene_at_end"] = _no_scene(chrome)
            shot = a.folder.parent / "shots" / f"desk_gate_{a.label}_end.png"
            shot.write_bytes(base64.b64decode(
                chrome.send("Page.captureScreenshot", format="png")["data"]))
            out["screenshot_end"] = str(shot)
        out["errors"] = chrome.errors
        out["console_messages"] = chrome.console_messages
    finally:
        chrome.close()


def _rates(table: dict[str, int], start: float, end: float) -> dict[str, Any]:
    """The count per whole second of wall time in [start + EDGE_S, end - EDGE_S)."""
    seconds = range(math.ceil(start) + EDGE_S, math.floor(end) - EDGE_S)
    counts = [table.get(str(s), 0) for s in seconds]
    if not counts:
        return {"seconds": 0}
    longest = run = 0
    for count in counts:
        run = run + 1 if count == 0 else 0
        longest = max(longest, run)
    return {"seconds": len(counts), "mean_per_s": sum(counts) / len(counts),
            "min_per_s": min(counts), "max_per_s": max(counts), "longest_zero_s": longest}


def _topic_rates(sockets: list[dict[str, Any]], start: float, end: float) -> dict[str, Any]:
    """The messages per s of wall time that the page got for each topic in the epoch
    (`_rates`), and the sum of each group of `RATE_GROUPS`: the `set` calls per s of the store
    of that group."""
    topics: dict[str, dict[str, Any]] = {}
    groups = dict.fromkeys(RATE_GROUPS, 0.0)
    for s in sockets:
        for sub, table in s.get("perSub", {}).items():
            channel = str(s["subs"].get(sub))
            topic = s["channels"].get(channel, f"channel {channel}")
            schema = s.get("schemas", {}).get(channel)
            rates = _rates(table, start, end)
            if not rates.get("seconds"):
                continue
            topics[topic] = {**rates, "schema": schema}
            for name, (kind, *values) in RATE_GROUPS.items():
                if (schema if kind == "schema" else topic) in values:
                    groups[name] += rates["mean_per_s"]
    return {"topics": topics, "store_sets_per_s": groups}


def _link(sockets: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The sockets of the page with the topics of their subscriptions."""
    return [{**{k: v for k, v in s.items()
                if k not in ("channels", "subscribed", "subs", "perSub", "schemas")},
             "advertised": len(s["channels"]),
             "subscribed": sorted({s["channels"].get(str(c), f"channel {c}")
                                   for c in s["subscribed"]})} for s in sockets]


def _gpu_summary(samples: list[dict[str, Any]], start: float, end: float,
                 profile: Path) -> dict[str, Any]:
    """The card memory before, in the epoch and after; the GPU processes of the Chrome of this
    run (its profile is in their command line; a Chrome of the person is left out): [pid, MiB]."""
    inside = [s for s in samples if start <= s["t"] <= end]
    chrome = [[[a[0], a[2]] for a in s["apps"] if len(a) > 2 and str(profile) in a[1]]
              for s in inside]
    return {"used_before_mib": samples[0]["used_mib"], "free_before_mib": samples[0]["free_mib"],
            "used_in_epoch_mib": [min((s["used_mib"] for s in inside), default=None),
                                  max((s["used_mib"] for s in inside), default=None)],
            "chrome_apps_in_epoch": chrome[-1] if chrome else [],
            "used_after_mib": samples[-1]["used_mib"]}


def _fly_minipoc(a: argparse.Namespace) -> tuple[dict[str, Any], dict[str, float]]:
    """The flight of the plant alone (module docstring, step 4): its result, and the wall time of
    the reset (`reset_t`) and of the end of the epoch (`end_t`)."""
    flight = gate_parts.fly_trim(a.folder, a.label, a.seconds, WINDOWS, a.sea)
    return flight.result, {"reset_t": flight.reset_t, "end_t": flight.end_t}


def _fly_loop(a: argparse.Namespace) -> tuple[dict[str, Any], dict[str, float]]:
    """The loop of a vessel with its FS2 node (`--loop`): the values of `_fly_minipoc`. The
    gate gives no wall time and no windows, so this function takes the two at its calls: the
    reset of the probe, and the step times, which it makes after the run (the end of the epoch
    is the reset and the wall time of the wait)."""
    epoch: dict[str, float] = {}
    reset, step_times = gate_parts.Probe.reset, vessel_loop_gate.step_times

    def stamped_reset(probe: gate_parts.Probe) -> None:
        reset(probe)
        epoch["reset_t"] = time.time()

    def windowed(*given: Any, windows: dict[str, tuple[float, float]], wall_s: float,
                 **keywords: Any) -> dict[str, Any]:
        epoch["end_t"] = epoch["reset_t"] + wall_s
        return step_times(*given, windows={**WINDOWS, **windows}, wall_s=wall_s, **keywords)

    gate_parts.Probe.reset = stamped_reset  # type: ignore[method-assign]
    vessel_loop_gate.step_times = windowed
    gate = vessel_loop_gate.parse(["realtime", "--vessel", a.loop, "--folder", str(a.folder),
                                   "--label", a.label, "--seconds", str(a.seconds),
                                   *(["--sea", a.sea] if a.sea else [])])
    gate.fcs = Path(os.environ.get("FCS_SANDBOX2", str(vessel_loop_gate.FCS_SANDBOX2))).resolve()
    return vessel_loop_gate.gate_realtime(gate), epoch


def run(a: argparse.Namespace) -> dict[str, Any]:
    out: dict[str, Any] = {"label": a.label, "without": a.without, "page_url": a.page_url,
                           "client_only": a.client_only, "topics": a.topics,
                           "quality": a.quality, "fps_cap": a.fps_cap, "seconds": a.seconds,
                           "uptime": a.uptime}
    page_out: dict[str, Any] = {}
    desk_out: dict[str, Any] = {}
    if a.desk is not None:
        side: Any = desk_side(a.desk, a.folder / f"{a.label}.desk.log", desk_out)
    else:
        side = bridge(a.folder / f"{a.label}.bridge.log", a.topics)
    with GpuSampler() as gpu, side as served:
        if a.desk is not None:
            a.page_url = served
        with (contextlib.nullcontext() if a.without
              else client(page_out) if a.client_only else page(a, page_out)):
            out["plant"], epoch = _fly_loop(a) if a.loop else _fly_minipoc(a)
    if a.desk is not None:
        out["desk"] = desk_out
    out["epoch_wall"] = epoch
    out["gpu"] = _gpu_summary(gpu.samples, epoch["reset_t"], epoch["end_t"],
                              a.folder / "profiles" / a.label)
    out["gpu_samples"] = gpu.samples
    if a.client_only:
        out["client"] = {"link": _link(page_out["records"]["sockets"])}
    elif not a.without:
        records = page_out.pop("records") or {"raf": {}, "drawn": {}, "sockets": []}
        page_out["animation_frames"] = _rates(records["raf"], epoch["reset_t"], epoch["end_t"])
        page_out["drawn_frames"] = _rates(records["drawn"], epoch["reset_t"], epoch["end_t"])
        page_out["link"] = _link(records["sockets"])
        page_out["rates"] = _topic_rates(records["sockets"], epoch["reset_t"], epoch["end_t"])
        renderer = (page_out["facts"].get("renderer") or "").lower()
        void = []
        if page_out["drawn_frames"].get("mean_per_s", 0) == 0:
            void.append("the viewer drew no frame in the epoch")
        elif page_out["drawn_frames"]["longest_zero_s"] >= STOPPED_S:
            void.append(f"the viewer drew no frame in {page_out['drawn_frames']['longest_zero_s']}"
                        " whole seconds one after the other in the epoch")
        asked = {"quality": a.quality, "fps": str(a.fps_cap)}
        if page_out["facts"].get("settings") != asked:
            void.append(f"settings read back {page_out['facts'].get('settings')} "
                        f"are not those asked {asked}")
        if not any(link["opened"] for link in page_out["link"]):
            void.append("no websocket of the page to the bridge opened")
        if page_out["sky_failed"] or page_out["sky_failed_at_end"]:
            void.append("the page shows the sky failure")
        if not renderer or any(word in renderer for word in SOFTWARE):
            void.append(f"software or no renderer: {renderer!r}")
        if page_out.get("no_scene_before_loop") or page_out.get("no_scene_at_end"):
            void.append("the viewer shows no boat (it waits for /fcs/scene)")
        page_out["void"] = void
        out["page"] = page_out
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description=(__doc__ or "").split("\n\n")[0])
    ap.add_argument("--folder", type=Path, required=True)
    ap.add_argument("--label", required=True)
    ap.add_argument("--seconds", type=float, default=60.0)
    ap.add_argument("--without", action="store_true", help="no Chrome (the bridge runs)")
    ap.add_argument("--client-only", action="store_true",
                    help="no Chrome: a client of the bridge that reads and drops each message")
    ap.add_argument("--topics", nargs="+",
                    help="the bridge advertises only these topics (topic_whitelist)")
    ap.add_argument("--page-url", help="the page, e.g. http://127.0.0.1:4173/")
    ap.add_argument("--desk", type=Path,
                    help="a craft file: `hs desk` serves the page and starts the scene node and "
                         "the bridge (no own bridge, no --page-url)")
    ap.add_argument("--loop", choices=("sifly", "minipoc", "poc"),
                    help="the loop of a vessel with its FS2 controller node "
                         "(`vessel_loop_gate.gate_realtime`; needs FCS_SANDBOX2 and the HS_STORE "
                         "of the vessel) in place of the MiniPOC plant alone")
    ap.add_argument("--sea", help="a sea of `scripts/plant_gate.py` (default calm)")
    ap.add_argument("--quality", choices=("low", "medium", "high"), default="medium")
    ap.add_argument("--fps-cap", type=int, choices=(30, 60), default=60)
    a = ap.parse_args()
    if a.without and a.client_only:
        ap.error("--without and --client-only exclude each other")
    if a.desk is not None and (a.page_url or a.topics or a.client_only):
        ap.error("--desk serves its own page and bridge: no --page-url, --topics, --client-only")
    if not (a.without or a.client_only or a.page_url or a.desk):
        ap.error("give --desk, --page-url, --client-only or --without")
    if a.desk is not None:
        a.desk = a.desk.resolve()
    a.folder = a.folder.resolve()
    a.folder.mkdir(parents=True, exist_ok=True)
    free = GpuSampler.sample()["free_mib"]
    if free < GPU_FREE_MIN_MIB:
        ap.error(f"{free} MiB of GPU memory free, less than {GPU_FREE_MIN_MIB} MiB")
    a.uptime = subprocess.run(["uptime"], check=False, capture_output=True,
                              text=True).stdout.strip()
    import rclpy

    with gate_parts.router():
        rclpy.init()
        try:
            result = run(a)
        finally:
            rclpy.try_shutdown()
    (a.folder / f"desk_{a.label}.json").write_text(json.dumps(result, indent=1))
    whole = result["plant"]["whole"]
    shown: dict[str, Any] = {
        "label": a.label, "late_steps": whole["late_steps"], "steps": whole["steps"],
        "mean_step_ms": whole["mean_step_ms"], "mean_publish_ms": whole["mean_publish_ms"],
        "windows": {k: result["plant"][k]["late_steps"] for k in WINDOWS if k in result["plant"]},
        "gpu": result["gpu"]}
    if "page" in result:
        p = result["page"]
        shown |= {"drawn_per_s": p["drawn_frames"].get("mean_per_s"),
                  "animation_per_s": p["animation_frames"].get("mean_per_s"),
                  "settings": p["facts"]["settings"], "renderer": p["facts"]["renderer"],
                  "link": p["link"], "errors": len(p["errors"]), "void": p["void"]}
    if "client" in result:
        shown["link"] = result["client"]["link"]
    print(json.dumps(shown, indent=1))
    return 2 if result.get("page", {}).get("void") else 0


if __name__ == "__main__":
    raise SystemExit(main())
