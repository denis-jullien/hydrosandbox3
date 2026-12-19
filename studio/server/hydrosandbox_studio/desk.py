"""`python -m hydrosandbox_studio.desk <craft.py> [--port N] [--bridge-port N] [--bridge-address A]
[--no-open]`: the live desk of one craft file (live desk design 6.6). `hs desk` replaces its process
with this module after it loaded the craft file.

It starts no router, no plant and no controller. In this order:

1. The bridge port (`--bridge-port`, default `BRIDGE_PORT`) must be free at the bridge address
   (`--bridge-address`, default `HOST`; only `HOST` or `ALL_INTERFACES` after `resolve`): else
   one line that names the port and `--bridge-port`, exit code 1, and no child. So a second
   `hs desk` stops here. The address `ALL_INTERFACES` gives one line of
   warning (`OPEN_BRIDGE`) just before the start of the ROS side. An address that cannot be
   bound gives one line (`BAD_ADDRESS`), exit code 1, and no child.
2. The four checks (`checks`, in this order: pixi, the manifest, the environment `ros`, the
   built package `hs_scene`). Each takes less than 1 s and none installs or solves. A check
   that fails gives its line and exit code 1.
3. The page port (`--port`, 0: a free port) is bound at `HOST`. A port that cannot be bound
   gives one line and exit code 1. This comes before the start of the ROS side, so that no
   child is left.
4. When `desk/web/build/index.html` is missing or older than a file of `WEB_INPUTS`, the page
   is built (`build_command`: `pixi run -e desk build-desk`) in a new process group, which a
   stop of the desk also stops. A failed build gives one line with the last line of its log,
   and exit code 1.
5. `ros2 launch hs_scene desk.launch.py craft:=<craft file> bridge_port:=<port>
   bridge_address:=<address>` starts in the environment `ros` (`command`), with the environment of
   this process less the variables of the environment `studio` (`child_env`), as the leader of a new
   session (so of a new process group: a stop reaches `pixi`, `ros2 launch`, the scene node and the
   bridge). Its output goes to the file `desk-<pid of this process>.log` in the run folder of the
   studio (`registry.folder`).
6. It serves `desk/web/build` and prints `hs desk: http://127.0.0.1:<port>/?port=<bridge
   port>`, then it opens that page in the browser (not with `--no-open`). The page connects to
   the bridge at the host of the page and the port of `?port=` (`desk/web/src/lib/ros/url.ts`).

It looks at the ROS side each `WATCH_S`. When the ROS side ends first, it gives one line with
the exit code and the last line of its log, and exit code 1. Ctrl-C ends it with exit code 0;
SIGTERM or SIGHUP with 128 + the signal number. At each end it stops the group (`Started.stop`:
SIGTERM, then SIGKILL after `STOP_S`).

The root of a project is the folder of its manifest: `.pixi/envs/ros`, `.cache/ros/install` and
`desk/web` are in it. The manifest is the variable `PIXI_PROJECT_MANIFEST` (pixi sets it in
`pixi run`), else `pixi.toml` of `ROOT`.

This module imports the standard library and `registry` only: no core, no ROS package.
"""

from __future__ import annotations

import argparse
import contextlib
import errno
import http.server
import os
import shutil
import signal
import socket
import subprocess
import sys
import threading
import time
import urllib.parse
import webbrowser
from collections.abc import Iterator, Mapping, Sequence
from pathlib import Path
from types import FrameType

from hydrosandbox_studio import registry

ROOT = Path(__file__).resolve().parents[3]
"""The repository of this package (as `app.page_folder` finds `studio/web`)."""
HOST = "127.0.0.1"
"""The address of the page server: this machine only (as the studio server and the default
address of the bridge in `desk.launch.py`). The page connects to the bridge at this host."""
ALL_INTERFACES = "0.0.0.0"
"""The one other address that `--bridge-address` takes: the bridge listens on each interface."""
BRIDGE_PORT = 8865
"""The default port of the bridge: the default of `desk.launch.py` and of the page (fcs-webgui
`url.ts:6`)."""
STOP_S = 5.0
"""The time that the group has to end after SIGTERM, before SIGKILL (studio live design 6.4:
`STOP_S` of the worker; not imported: the worker module is not needed here)."""
WATCH_S = 0.5
"""The time between two looks at the ROS side. No source."""
PROBE_S = 0.05
"""The time between two looks at the process group during a stop. No source."""
TAIL_BYTES = 4096
"""The bytes at the end of the log that are read for its last line. No source."""

REMOVED = ("CONDA_PREFIX", "PIXI_ENVIRONMENT_NAME", "PIXI_PROMPT", "PIXI_IN_SHELL",
           "PYTHONPATH", "PYTHONHOME", "VIRTUAL_ENV")
"""The variables that pixi sets for the environment `studio`: a child does not get them."""
STUDIO_PARTS = (".pixi", "envs", "studio")
"""A `PATH` entry with these parts in a row is under `.pixi/envs/studio`: a child does not get
it."""
WEB = ("desk", "web")
"""The folder of the page in the project."""
WEB_INPUTS = ("src", "static", "package.json", "package-lock.json", "svelte.config.js",
              "tsconfig.json", "vite.config.ts")
"""The files and folders of `desk/web` that the build reads: when one of their files is newer
than `build/index.html`, the page is built again."""
CRAFT_PLACE = "<craft file>"
"""The place of the craft file in the line of the first check."""

PORT_IN_USE = ("hs desk: the bridge port {port} is in use (another hs desk or bridge runs). "
               "Stop it, or give another port with --bridge-port.")
ONLY_TWO = ("hs desk: the bridge address {address} ({ip}) is refused: the page of hs desk is "
            "served on 127.0.0.1 and connects to the bridge there, so the bridge must listen on "
            "127.0.0.1 or 0.0.0.0. Give one of them with --bridge-address.")
BAD_ADDRESS = ("hs desk: the bridge address {address} cannot be used ({error}). Give another "
               "address with --bridge-address.")
OPEN_BRIDGE = ("hs desk: the bridge listens on {address}. It checks no Origin and lets any "
               "client publish (/fcs/actuators/command, /tf, /fcs/scene): each host that "
               "reaches the port has that access with no password. Use a network that you trust.")
NO_PIXI = ("hs desk: pixi is not found. Start the ROS side by hand: pixi run -e ros ros2 launch "
           f"hs_scene desk.launch.py craft:={CRAFT_PLACE}")
NO_MANIFEST = "hs desk: the pixi manifest is not found at {path}"
NO_ROS = ("hs desk: the environment ros is not installed. Run: pixi install -e ros, then "
          "pixi run -e ros build-ros, then start hs desk again.")
NOT_BUILT = ("hs desk: the ROS packages are not built. Run: pixi run -e ros build-ros, then "
             "start hs desk again.")
PAGE_PORT = ("hs desk: the page port {port} cannot be bound ({error}). Give another port with "
             "--port.")
BUILDS = "hs desk: the page is built (pixi run -e desk build-desk; log: {log})"
BUILD_FAILED = ("hs desk: the build of the page failed ({how}): {line}. Run: pixi run -e desk "
                "install-desk, then pixi run -e desk build-desk.")
NOT_STARTED = "hs desk: the ROS side cannot start: {error}"
STARTS = "hs desk: hs_scene and foxglove_bridge start in the environment ros (log: {log})"
SERVES = "hs desk: {url}"
ENDED = "hs desk: the ROS side ended ({how}): {line}"
NO_LINE = "no line in its log"
"""The place of the last line when the log has no line."""

NOT_FOUND = 404
TYPES = {".js": "text/javascript", ".mjs": "text/javascript", ".css": "text/css",
         ".wasm": "application/wasm", ".json": "application/json", ".svg": "image/svg+xml",
         ".html": "text/html"}
"""The media types of the files of the build. A module script needs a JavaScript type, and
`mimetypes` reads the files of the machine, so these do not depend on the machine."""


def manifest_of(root: Path, env: Mapping[str, str]) -> Path:
    """The pixi manifest: `PIXI_PROJECT_MANIFEST` of `env`, else `pixi.toml` of `root`."""
    named = env.get("PIXI_PROJECT_MANIFEST")
    return Path(named) if named else root / "pixi.toml"


def pixi_of(env: Mapping[str, str]) -> str | None:
    """The pixi program: `PIXI_EXE` of `env` when it is a program file, else `pixi` on the
    `PATH` of `env`; None when there is none."""
    named = env.get("PIXI_EXE")
    if named and os.path.isfile(named) and os.access(named, os.X_OK):
        return named
    return shutil.which("pixi", path=env.get("PATH", os.defpath))


def checks(root: Path, env: Mapping[str, str]) -> str | None:
    """The line of the first of the four checks that fails, or None when all pass. `root` is
    the repository of the package; `env` is the environment of this process."""
    if pixi_of(env) is None:
        return NO_PIXI
    manifest = manifest_of(root, env)
    if not manifest.is_file():
        return NO_MANIFEST.format(path=manifest)
    project = manifest.parent
    if not (project / ".pixi" / "envs" / "ros").is_dir():
        return NO_ROS
    if not (project / ".cache" / "ros" / "install" / "hs_scene").is_dir():
        return NOT_BUILT
    return None


def resolve(address: str) -> tuple[socket.AddressFamily, str]:
    """The family and the IP address text that `address` means (the first result of
    `socket.getaddrinfo`: an IP literal, a short form as `127.1`, or a host name). Raise
    `OSError` for an empty text, an invalid text or a name that does not resolve."""
    if not address:
        raise OSError("the address is empty")
    try:
        results = socket.getaddrinfo(address, None, type=socket.SOCK_STREAM)
    except ValueError as error:
        raise OSError(str(error)) from error
    # the first IPv4 result: the page is at 127.0.0.1, and `localhost` may give `::1` first
    family, _, _, _, found = next((r for r in results if r[0] == socket.AF_INET), results[0])
    return family, str(found[0])


def bind_fault(port: int, family: socket.AddressFamily, ip: str) -> OSError | None:
    """None when a listener can bind `port` at `ip`, else the error of the bind. The probe binds
    with SO_REUSEADDR, as the bridge does: a closed link of a run before (TIME_WAIT) passes, a
    listener does not (the rule of `ros/scripts/desk_gate.py`). `EADDRINUSE` and `EACCES` are
    faults of the port; any other error is a fault of the address."""
    try:
        with socket.socket(family, socket.SOCK_STREAM) as probe:
            probe.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            probe.bind((ip, port))
    except OSError as error:
        return error
    return None


def command(pixi: str, manifest: Path, craft: Path, bridge_port: int,
            bridge_address: str) -> list[str]:
    """The command line of the ROS side: the environment `ros` as it is installed (no solve, no
    install), the launch file of `hs_scene`, the absolute craft file, the bridge port and the
    bridge address.
    `ros2 launch` gives the text after `name:=` to the launch file as it is (it reads no YAML),
    and the launch file gives it to the scene node as a text parameter: so the craft file goes
    with no quote."""
    return [pixi, "run", "--manifest-path", str(manifest), "--frozen", "--no-install",
            "-e", "ros", "ros2", "launch", "hs_scene", "desk.launch.py",
            f"craft:={Path(craft).resolve()}", f"bridge_port:={bridge_port}",
            f"bridge_address:={bridge_address}"]


def build_command(pixi: str, manifest: Path) -> list[str]:
    """The command line of the build of the page: the task `build-desk` of the environment
    `desk` as it is installed."""
    return [pixi, "run", "--manifest-path", str(manifest), "--frozen", "--no-install",
            "-e", "desk", "build-desk"]


def child_env(env: Mapping[str, str]) -> dict[str, str]:
    """The environment of a child: `env` less `REMOVED` and less the `PATH` entries under
    `.pixi/envs/studio`."""
    child = {name: value for name, value in env.items() if name not in REMOVED}
    if "PATH" in child:
        child["PATH"] = os.pathsep.join(
            entry for entry in child["PATH"].split(os.pathsep) if not _in_studio(entry))
    return child


def _in_studio(entry: str) -> bool:
    parts = Path(entry).parts
    size = len(STUDIO_PARTS)
    return any(parts[at:at + size] == STUDIO_PARTS for at in range(len(parts) - size + 1))


def stale(web: Path) -> bool:
    """True when `web/build/index.html` is missing or older than a file of `WEB_INPUTS`."""
    try:
        built = (web / "build" / "index.html").stat().st_mtime_ns
    except OSError:
        return True
    return any(changed > built for changed in _times(web))


def _times(web: Path) -> Iterator[int]:
    for name in WEB_INPUTS:
        place = web / name
        for file in place.rglob("*") if place.is_dir() else [place]:
            with contextlib.suppress(OSError):
                if file.is_file():
                    yield file.stat().st_mtime_ns


def how_ended(code: int) -> str:
    """The exit code, or the signal that ended a child for a negative `code`."""
    if code >= 0:
        return f"exit code {code}"
    try:
        return f"signal {signal.Signals(-code).name}"
    except ValueError:  # a signal with no name (between SIGRTMIN and SIGRTMAX)
        return f"signal {-code}"


def ended_note(code: int, line: str) -> str:
    """The line of a ROS side that ended: its exit code (or the signal that ended it, for a
    negative `code`) and the last line of its log."""
    return ENDED.format(how=how_ended(code), line=line or NO_LINE)


class Started:
    """A ROS side that `start` started: `process` (the leader of its group), `log` (its
    output). `stop` and `ended` are safe from two threads."""

    def __init__(self, process: subprocess.Popen[bytes], log: Path) -> None:
        self.process = process
        self.log = log
        self._lock = threading.Lock()
        self._stopped = False

    @property
    def pid(self) -> int:
        """The process id of the child, which is also the id of its process group."""
        return self.process.pid

    def ended(self) -> tuple[int, str] | None:
        """None while the child runs; else its exit code (negative: the number of the signal
        that ended it) and the line of its log that tells why (`end_line`; "" for none). The
        child is not reaped here: its id (the id of its group) cannot go to another process before
        `stop`."""
        code = self._code()
        return None if code is None else (code, end_line(self.log))

    def _code(self) -> int | None:
        if self.process.returncode is not None:
            return self.process.returncode
        try:
            found = os.waitid(os.P_PID, self.pid, os.WEXITED | os.WNOHANG | os.WNOWAIT)
        except ChildProcessError:  # reaped by `stop` in another thread
            return self.process.returncode
        if found is None:
            return None
        return found.si_status if found.si_code == os.CLD_EXITED else -found.si_status

    def stop(self) -> None:
        """End the group of the child: SIGTERM to the group, a wait until each process of the
        group ended or `STOP_S` passed, then SIGKILL to the group. A second call (also from
        another thread) waits for the first and does nothing more."""
        with self._lock:
            if self._stopped:
                return
            self._stopped = True
            end = time.monotonic() + STOP_S
            _signal_group(self.pid, signal.SIGTERM)
            try:  # the leader is reaped only after it ended: before, its group id is ours
                self.process.wait(timeout=STOP_S)
            except subprocess.TimeoutExpired:
                pass
            while time.monotonic() < end and _group_alive(self.pid):
                time.sleep(PROBE_S)  # `pixi` ended: wait for the rest of its group
            if _group_alive(self.pid):
                _signal_group(self.pid, signal.SIGKILL)
            self.process.wait()


def _signal_group(group: int, number: signal.Signals) -> None:
    try:
        os.killpg(group, number)
    except (ProcessLookupError, PermissionError):
        pass


def _group_alive(group: int) -> bool:
    """True when a process of the group `group` exists (a leader that is not reaped counts)."""
    try:
        os.killpg(group, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


REQUIRED = "was required: shutting down launched system"
"""The words of `ros2 launch` when a node with a shutdown on its exit ends (`desk.launch.py`)."""


def end_line(log: Path) -> str:
    """The line of the log that tells why the child ended: the first line of the end of the log
    with `REQUIRED` (the node that ended first; the other node ends after it and writes the same
    words), else the last line (`last_line`)."""
    lines = _tail(log).splitlines()
    first = next((line.strip() for line in lines if REQUIRED in line), None)
    return first if first is not None else last_line(log)


def _tail(log: Path) -> str:
    try:
        with open(log, "rb") as file:
            file.seek(0, os.SEEK_END)
            file.seek(max(0, file.tell() - TAIL_BYTES))
            return file.read().decode("utf-8", errors="replace")
    except OSError:
        return ""


def last_line(log: Path) -> str:
    """The last line of the file `log` that is not empty, with no spaces at its ends; "" when
    the file has none or cannot be read."""
    tail = _tail(log)
    return next((line.strip() for line in reversed(tail.splitlines()) if line.strip()), "")


def _log_handle(log: Path) -> int:
    log.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    return os.open(log, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)


def build(pixi: str, manifest: Path, log: Path) -> str | None:
    """Build the page (`build_command`) with its output in `log`. Give None when the build ends
    with exit code 0, else the line of the failed build. The build runs as the leader of a new
    session (ruling R-T12b): a stop of the desk during the build (Ctrl-C, SIGTERM, SIGHUP) stops
    its whole group (`pixi`, `npm`, `vite`) with the rule of `Started.stop`, then goes on."""
    try:
        handle = _log_handle(log)
    except OSError as error:
        return BUILD_FAILED.format(how="no log", line=error)
    held = _Held()
    try:
        try:
            process = subprocess.Popen(build_command(pixi, manifest), stdin=subprocess.DEVNULL,
                                       stdout=handle, stderr=subprocess.STDOUT,
                                       env=child_env(os.environ), start_new_session=True)
        finally:
            os.close(handle)
        building = Started(process, log)
    except BaseException as error:
        held.release()  # no child: a held stop signal can come out here
        if isinstance(error, OSError):
            return BUILD_FAILED.format(how="no start", line=error)
        raise
    try:
        held.release()
        code = process.wait()
    except BaseException:
        _end(building, None)
        raise
    if code == 0:
        return None
    return BUILD_FAILED.format(how=how_ended(code), line=last_line(log) or NO_LINE)


def start(craft: Path, bridge_port: int, bridge_address: str,
          log_folder: Path) -> Started | str:
    """Start the ROS side of `craft` with the bridge on `bridge_address`:`bridge_port` (module
    docstring), with its output in `log_folder`. Give the `Started` side, or the line of the check
    that failed (with the craft file in it), or the line of a start that the system refused."""
    env = os.environ
    fault = checks(ROOT, env)
    pixi = pixi_of(env)
    if fault is not None or pixi is None:
        return (fault or NO_PIXI).replace(CRAFT_PLACE, str(Path(craft).resolve()))
    log = log_folder / f"desk-{os.getpid()}.log"
    try:
        handle = _log_handle(log)
    except OSError as error:
        return NOT_STARTED.format(error=error)
    try:
        process = subprocess.Popen(command(pixi, manifest_of(ROOT, env), craft, bridge_port,
                                           bridge_address),
                                   stdin=subprocess.DEVNULL, stdout=handle,
                                   stderr=subprocess.STDOUT, env=child_env(env),
                                   start_new_session=True)
    except OSError as error:
        return NOT_STARTED.format(error=error)
    finally:
        os.close(handle)
    return Started(process, log)


class _Page(http.server.SimpleHTTPRequestHandler):
    """The files of the build. A path with no file and no suffix is a route of the page: it
    gets `index.html` (the `fallback` of `desk/web/svelte.config.js`). No folder list."""

    def guess_type(self, path: str | os.PathLike[str]) -> str:
        return TYPES.get(Path(path).suffix.lower()) or super().guess_type(path)

    def send_head(self):  # the type of the base class
        path = Path(self.translate_path(self.path))
        if urllib.parse.urlsplit(self.path).path == "/":
            self.path = "/index.html"
        elif path.is_dir() or (path.suffix and not path.is_file()):
            self.send_error(NOT_FOUND)
            return None
        elif not path.is_file():
            self.path = "/index.html"
        return super().send_head()

    def end_headers(self) -> None:
        self.send_header("Cache-Control", "no-cache")
        super().end_headers()

    def log_message(self, format: str, *args: object) -> None:
        pass


def page_server(build_folder: Path, port: int) -> http.server.ThreadingHTTPServer:
    """A server of the files of `build_folder`, bound at `HOST` and `port` (0: a free port). It
    serves from `serve_forever` on."""

    def handler(*args, **items):
        return _Page(*args, directory=str(build_folder), **items)

    server = http.server.ThreadingHTTPServer((HOST, port), handler)
    server.daemon_threads = True
    return server


def page_url(port: int, bridge_port: int) -> str:
    """The address of the page, with the bridge port that it connects to."""
    return f"http://{HOST}:{port}/?port={bridge_port}"


class _Held:
    """Hold Ctrl-C and the stop signals while a child starts: from the `Popen` of the child to
    the `try` that ends it. A signal in that time is kept, and `release` (the first line of that
    `try`) raises it (`KeyboardInterrupt` or `Stopped`). Without it, a signal in that time left
    the child running (final review Minor 3). Only the main thread can set a handler; in another
    thread this holds nothing. A child does not get the handler: `exec` sets a caught signal
    back to its default."""

    def __init__(self) -> None:
        self.number: int | None = None
        self._before: dict[int, object] = {}
        if threading.current_thread() is threading.main_thread():
            self._before = {number: signal.signal(number, self._keep)
                            for number in (signal.SIGINT, *STOP_SIGNALS)}

    def _keep(self, number: int, frame: FrameType | None) -> None:
        if self.number is None:
            self.number = number

    def release(self) -> None:
        """Set the handlers of before again; raise the first signal that came, if one did."""
        before, self._before = self._before, {}
        for number, handler in before.items():
            signal.signal(number, handler)  # pyright: ignore[reportArgumentType]
        if self.number == signal.SIGINT:
            raise KeyboardInterrupt
        if self.number is not None:
            raise Stopped(self.number)


class Stopped(Exception):
    """This process received a signal of `STOP_SIGNALS`."""

    def __init__(self, number: int) -> None:
        super().__init__(signal.Signals(number).name)
        self.number = number


STOP_SIGNALS = (signal.SIGTERM, signal.SIGHUP)
"""The signals that end the desk (Ctrl-C is SIGINT), as `hs studio`."""


def _stop(number: int, frame: FrameType | None) -> None:
    raise Stopped(number)


def say(line: str) -> None:
    """Print `line` on stdout; a failed print (a closed terminal) is ignored."""
    with contextlib.suppress(OSError, ValueError):
        print(line, flush=True)


def tell(line: str) -> None:
    """Print `line` on stderr; a failed print is ignored."""
    with contextlib.suppress(OSError, ValueError):
        print(line, file=sys.stderr, flush=True)


def arguments(argv: Sequence[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="hs desk")
    parser.add_argument("craft", type=Path)
    parser.add_argument("--port", type=int, default=0)
    parser.add_argument("--bridge-port", type=int, default=BRIDGE_PORT)
    parser.add_argument("--bridge-address", default=HOST)
    parser.add_argument("--no-open", action="store_true")
    return parser.parse_args(argv)


def main(argv: Sequence[str] | None = None) -> int:
    """Run the desk (module docstring); give the exit code."""
    args = arguments(argv)
    before = {number: signal.signal(number, _stop) for number in STOP_SIGNALS}
    try:
        return _run(Path(args.craft).resolve(), args.port, args.bridge_port,
                    args.bridge_address, not args.no_open)
    except KeyboardInterrupt:
        return 0
    except Stopped as signalled:
        return 128 + signalled.number
    finally:
        for number, handler in before.items():
            signal.signal(number, handler)


def _run(craft: Path, port: int, bridge_port: int, bridge_address: str, show: bool) -> int:
    try:
        family, ip = resolve(bridge_address)
    except OSError as error:
        tell(BAD_ADDRESS.format(address=bridge_address, error=error.strerror or error))
        return 1
    if ip not in (HOST, ALL_INTERFACES):
        tell(ONLY_TWO.format(address=bridge_address, ip=ip))
        return 1
    refused = bind_fault(bridge_port, family, ip)
    if refused is not None:
        if refused.errno in (errno.EADDRINUSE, errno.EACCES):
            tell(PORT_IN_USE.format(port=bridge_port))
        else:
            tell(BAD_ADDRESS.format(address=bridge_address, error=refused.strerror or refused))
        return 1
    env = os.environ
    fault = checks(ROOT, env)
    pixi = pixi_of(env)
    if fault is not None or pixi is None:
        tell((fault or NO_PIXI).replace(CRAFT_PLACE, str(craft)))
        return 1
    manifest = manifest_of(ROOT, env)
    web = manifest.parent.joinpath(*WEB)
    try:
        page = page_server(web / "build", port)
    except OSError as error:
        tell(PAGE_PORT.format(port=port, error=error.strerror or error))
        return 1
    with page:
        folder = registry.folder()
        if stale(web):
            log = folder / f"desk-build-{os.getpid()}.log"
            say(BUILDS.format(log=log))
            fault = build(pixi, manifest, log)
            if fault is not None:
                tell(fault)
                return 1
        held = _Held()
        try:
            if ip == ALL_INTERFACES:
                tell(OPEN_BRIDGE.format(address=ip))
            started = start(craft, bridge_port, ip, folder)
        except BaseException:
            held.release()
            raise
        if isinstance(started, str):
            held.release()
            tell(started)
            return 1
        serving = threading.Thread(target=page.serve_forever, name="desk-page", daemon=True)
        try:
            held.release()
            say(STARTS.format(log=started.log))
            serving.start()
            url = page_url(page.server_address[1], bridge_port)
            say(SERVES.format(url=url))
            if show:
                webbrowser.open(url)
            while (found := started.ended()) is None:
                time.sleep(WATCH_S)
            tell(ended_note(*found))
            return 1
        finally:
            _end(started, page if serving.is_alive() else None)


def _end(started: Started, page: http.server.ThreadingHTTPServer | None) -> None:
    """Stop the group, then the page server. Ctrl-C and the stop signals are ignored during
    this time, so that a second Ctrl-C does not leave the group."""
    numbers = (signal.SIGINT, *STOP_SIGNALS)
    before = {number: signal.signal(number, signal.SIG_IGN) for number in numbers}
    try:
        started.stop()
        if page is not None:
            page.shutdown()
    finally:
        for number, handler in before.items():
            signal.signal(number, handler)


if __name__ == "__main__":
    sys.exit(main())
