"""The start of the tap of `hs studio --live` (design 6.4 of the live desk).

`start` makes the four checks of 6.4 (`checks`, in this order: pixi, the manifest, the
environment `ros`, the built ROS packages). Each takes less than 1 s and none installs or
solves. When a check fails, `start` gives its line: the terminal and the note of `live_link`
show it, and the studio works with no live desk. Else it starts the tap in the environment
`ros` (`command`) with the environment of the server less the variables of the environment
`studio` (`child_env`), as the leader of a new session (so of a new process group: a stop
reaches `pixi`, `ros2 run` and the Python of the tap). Its output goes to the file
`tap-<pid of this process>.log` in the given folder (the run folder of the registry). It gives
a `Started`: `ended` tells when the child ended and gives its exit code and the last line of
its log; `stop` ends the group (SIGTERM, then SIGKILL after `STOP_S`). Nothing here starts
the tap a second time.

The root of a project is the folder of its manifest: `.pixi/envs/ros` and `.cache/ros/install`
are in it. The manifest is the variable `PIXI_PROJECT_MANIFEST` (pixi sets it in `pixi run`),
else `pixi.toml` of `ROOT`.

This module imports the standard library only: the server process imports it. It does not
import `hydrosandbox_studio.tap` (the logic of the tap, which imports the core).
"""

from __future__ import annotations

import os
import shutil
import signal
import subprocess
import threading
import time
from collections.abc import Mapping
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
"""The repository of this package (as `app.page_folder` finds `studio/web`)."""
STOP_S = 5.0
"""The time that the tap group has to end after SIGTERM, before SIGKILL (design 6.4: `STOP_S`
of the worker; not imported: this module imports the standard library only)."""
WATCH_S = 0.5
"""The time between two looks of the server at the child (`Started.ended`). No source: 6.4
gives no period."""
PROBE_S = 0.05
"""The time between two looks at the process group during a stop. No source."""
TAIL_BYTES = 4096
"""The bytes at the end of the log that are read for its last line. No source."""

REMOVED = ("CONDA_PREFIX", "PIXI_ENVIRONMENT_NAME", "PIXI_PROMPT", "PIXI_IN_SHELL",
           "PYTHONPATH", "PYTHONHOME", "VIRTUAL_ENV")
"""The variables that pixi sets for the environment `studio`: the child does not get them
(design 6.4)."""
STUDIO_PARTS = (".pixi", "envs", "studio")
"""A `PATH` entry with these parts in a row is under `.pixi/envs/studio`: the child does not
get it (design 6.4)."""
CRAFT_PLACE = "<craft file>"
"""The place of the craft file in the line of the first check."""

NO_PIXI = ("hs studio --live: pixi is not found. Start the tap by hand: pixi run -e ros ros2 run "
           f"hs_studio tap --ros-args -p craft:={CRAFT_PLACE}")
NO_MANIFEST = "hs studio --live: the pixi manifest is not found at {path}"
NO_ROS = ("hs studio --live: the environment ros is not installed. Run: pixi install -e ros, then "
          "pixi run -e ros build-ros, then start the studio again.")
NOT_BUILT = ("hs studio --live: the ROS packages are not built. Run: pixi run -e ros build-ros, "
             "then start the studio again.")
NOT_STARTED = "hs studio --live: the tap cannot start: {error}"
"""The line when the system cannot start the command (no design text)."""
STARTS = "hs studio: the tap starts (log: {log})"
"""The line in the terminal when the tap starts (design 6.4)."""
STARTS_NOTE = "The tap starts (log: {log})"
"""The note of `live_link` from the start to the `open` of the tap (design 6.4)."""
ENDED = "the tap ended ({how}): {line}"
"""The note of `live_link` when the tap ended before the server (design 6.4)."""
NO_LINE = "no line in its log"
"""The place of the last line when the log has no line (no design text)."""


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
    """The line of the first check of design 6.4 that fails, or None when all pass. `root` is
    the repository of the package; `env` is the environment of the server."""
    if pixi_of(env) is None:
        return NO_PIXI
    manifest = manifest_of(root, env)
    if not manifest.is_file():
        return NO_MANIFEST.format(path=manifest)
    project = manifest.parent
    if not (project / ".pixi" / "envs" / "ros").is_dir():
        return NO_ROS
    if not (project / ".cache" / "ros" / "install" / "hs_studio").is_dir():
        return NOT_BUILT
    return None


def command(pixi: str, manifest: Path, craft: Path, port: int) -> list[str]:
    """The command line of the tap (design 6.4): the environment `ros` as it is installed (no
    solve, no install), the absolute craft file, the port of the server and `follow`. ROS reads
    the value of `-p name:=value` as YAML (" #" starts a comment, ": " makes a map): the craft
    file goes as a YAML text in single quotes (`yaml_text`)."""
    return [pixi, "run", "--manifest-path", str(manifest), "--frozen", "--no-install",
            "-e", "ros", "ros2", "run", "hs_studio", "tap", "--ros-args",
            "-p", f"craft:={yaml_text(str(Path(craft).resolve()))}", "-p", f"port:={port}",
            "-p", "follow:=true"]


def yaml_text(text: str) -> str:
    """`text` as a YAML scalar in single quotes: each character is text, and a quote is written
    two times (YAML 1.2, 7.3.2)."""
    return "'" + text.replace("'", "''") + "'"


def child_env(env: Mapping[str, str]) -> dict[str, str]:
    """The environment of the child: `env` less `REMOVED` and less the `PATH` entries under
    `.pixi/envs/studio` (design 6.4)."""
    child = {name: value for name, value in env.items() if name not in REMOVED}
    if "PATH" in child:
        child["PATH"] = os.pathsep.join(
            entry for entry in child["PATH"].split(os.pathsep) if not _in_studio(entry))
    return child


def _in_studio(entry: str) -> bool:
    parts = Path(entry).parts
    size = len(STUDIO_PARTS)
    return any(parts[at:at + size] == STUDIO_PARTS for at in range(len(parts) - size + 1))


def ended_note(code: int, line: str) -> str:
    """The note of a tap that ended: its exit code (or the signal that ended it, for a
    negative `code`) and the last line of its log."""
    if code >= 0:
        how = f"exit code {code}"
    else:
        try:
            how = f"signal {signal.Signals(-code).name}"
        except ValueError:  # a signal with no name (between SIGRTMIN and SIGRTMAX)
            how = f"signal {-code}"
    return ENDED.format(how=how, line=line or NO_LINE)


class Started:
    """A tap that `start` started: `process` (the leader of its group), `log` (its output).
    `stop` and `ended` are safe from two threads."""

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
        that ended it) and the last line of its log ("" when it has none). The child is not
        reaped here: its id (the id of its group) cannot go to another process before
        `stop`."""
        code = self._code()
        return None if code is None else (code, last_line(self.log))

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
        """End the group of the child (design 6.4): SIGTERM to the group, a wait until each
        process of the group ended or `STOP_S` passed, then SIGKILL to the group. A second
        call (also from another thread) waits for the first and does nothing more."""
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


def last_line(log: Path) -> str:
    """The last line of the file `log` that is not empty, with no spaces at its ends; "" when
    the file has none or cannot be read."""
    try:
        with open(log, "rb") as file:
            file.seek(0, os.SEEK_END)
            file.seek(max(0, file.tell() - TAIL_BYTES))
            tail = file.read().decode("utf-8", errors="replace")
    except OSError:
        return ""
    return next((line.strip() for line in reversed(tail.splitlines()) if line.strip()), "")


def start(craft: Path, port: int, log_folder: Path) -> Started | str:
    """Start the tap of the server of `craft` on `port` (module docstring), with its output in
    `log_folder`. Give the `Started` tap, or the line of the check that failed (with the craft
    file in it), or the line of a start that the system refused."""
    env = os.environ
    fault = checks(ROOT, env)
    pixi = pixi_of(env)
    if fault is not None or pixi is None:
        return (fault or NO_PIXI).replace(CRAFT_PLACE, str(Path(craft).resolve()))
    log = log_folder / f"tap-{os.getpid()}.log"
    try:
        log_folder.mkdir(mode=0o700, parents=True, exist_ok=True)
        handle = os.open(log, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    except OSError as error:
        return NOT_STARTED.format(error=error)
    try:
        process = subprocess.Popen(command(pixi, manifest_of(ROOT, env), craft, port),
                                   stdin=subprocess.DEVNULL, stdout=handle,
                                   stderr=subprocess.STDOUT, env=child_env(env),
                                   start_new_session=True)
    except OSError as error:
        return NOT_STARTED.format(error=error)
    finally:
        os.close(handle)
    return Started(process, log)
