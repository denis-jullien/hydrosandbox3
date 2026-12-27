"""OpenFOAM on this machine: the version, and the systemd scope of each OpenFOAM process.

Each OpenFOAM process runs in its own transient scope (`systemd-run --user --scope`) with a
memory cap of its own. All the scopes of one `Scope` object are in one systemd user slice, and
the slice has a total cap (spec 5.4 and section 9). A scope cannot be in another scope, so the
parent is a slice, not a scope. Measured on 2026-12-07 (systemd 259): `systemctl --user
set-property --runtime <slice> MemoryMax=...` sets the cap before the slice starts, and the kernel
OOM killer acts on the slice when two scopes in it together go above the slice cap.
"""

import functools
import os
import secrets
import shutil
import subprocess
import threading
from pathlib import Path
from typing import Self

PROCESS_GB = 8.0
"""The memory cap of each OpenFOAM process, in GB (Global Constraints)."""
TOTAL_GB = 24.0
"""The memory cap of all OpenFOAM processes of one task, in GB (Global Constraints)."""


class OpenFoamMissing(RuntimeError):
    """OpenFOAM is not on the path."""


class OpenFoamFailed(RuntimeError):
    """An OpenFOAM command stopped with an error."""


class ScopeClosed(RuntimeError):
    """A process cannot start: its `Scope` is closed (the task stops)."""


class NoSystemdSession(RuntimeError):
    """There is no systemd user session, so no memory cap is possible."""


def openfoam_version() -> str:
    """The OpenFOAM version, for example `OpenFOAM-v2412 (2412), build v2412`.

    Raises `OpenFoamMissing` when `simpleFoam` is not on the path."""
    exe = shutil.which("simpleFoam")
    if exe is None:
        raise OpenFoamMissing(
            "OpenFOAM is not on the path (no `simpleFoam`): use `pixi run -e cfd ...`, the "
            "environment that has OpenFOAM v2412"
        )
    return _version_of(exe)


@functools.cache
def _version_of(exe: str) -> str:
    text = subprocess.run([exe, "-help"], capture_output=True, text=True, check=False).stdout
    using = build = ""
    for line in text.splitlines():
        if line.startswith("Using:"):
            using = line.removeprefix("Using:").split(" - ")[0].strip()
        elif line.startswith("Build:"):
            build = line.removeprefix("Build:").strip()
    if not using:
        raise OpenFoamFailed(f"`{exe} -help` gives no version line")
    return f"{using}, build {build}"


class Scope:
    """The memory caps of the OpenFOAM processes of one task.

    Each command runs in `systemd-run --user --scope -q --slice=<slice> -p MemoryMax=<process>G
    -p MemorySwapMax=0`. The slice has the cap `MemoryMax=<total>G`, `MemorySwapMax=0`. The slice
    starts at the first command. `close` ends the processes of the scope by their pids, stops the
    slice and removes its runtime cap. After `close`, the scope is closed: `start` and `run`
    raise `ScopeClosed` and start no process. Raises `NoSystemdSession` when there is no systemd
    user session (no `XDG_RUNTIME_DIR`, or no `systemd-run`)."""

    def __init__(self, memory_gb: float = TOTAL_GB, process_gb: float = PROCESS_GB):
        self._check_session()
        self.memory_gb = float(memory_gb)
        self.process_gb = float(process_gb)
        # A dash in a slice name makes a child slice: the name has none.
        self.slice = f"hydrosandbox_cfd_{os.getpid()}_{secrets.token_hex(4)}.slice"
        self._started = False
        self._closed = False
        # The lock makes "closed?" and the process start one step, so `close` cannot come
        # between them: each process starts before `close` (and `close` ends it) or not at all.
        self._lock = threading.Lock()
        self._procs: list[subprocess.Popen] = []

    @staticmethod
    def _check_session() -> None:
        if not os.environ.get("XDG_RUNTIME_DIR"):
            raise NoSystemdSession(
                "no systemd user session (XDG_RUNTIME_DIR is not set): the OpenFOAM runs need "
                "a systemd user session for their memory caps"
            )
        for tool in ("systemd-run", "systemctl"):
            if shutil.which(tool) is None:
                raise NoSystemdSession(
                    f"no `{tool}` on the path: the OpenFOAM runs need a systemd user session for "
                    "their memory caps"
                )

    @property
    def closed(self) -> bool:
        """True after `close`."""
        return self._closed

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *exc) -> None:
        self.close()

    def _start(self) -> None:
        if self._started:
            return
        subprocess.run(
            ["systemctl", "--user", "set-property", "--runtime", self.slice,
             f"MemoryMax={_bytes(self.memory_gb)}", "MemorySwapMax=0"],
            check=True, capture_output=True, text=True,
        )
        self._started = True

    def command(self, argv: list[str]) -> list[str]:
        """`argv` in a capped scope of the slice."""
        return ["systemd-run", "--user", "--scope", "-q", f"--slice={self.slice}",
                "-p", f"MemoryMax={_bytes(self.process_gb)}", "-p", "MemorySwapMax=0", *argv]

    def start(self, argv: list[str], cwd: Path, log: str) -> subprocess.Popen:
        """Start `argv` in the case folder `cwd`; the output goes to `cwd/log.<log>`. The pid of
        the process is the pid of the OpenFOAM program (`systemd-run --scope` executes it in
        place). Raises `ScopeClosed` after `close`."""
        cwd = Path(cwd).resolve()
        with self._lock:
            if self._closed:
                raise ScopeClosed(f"the scope {self.slice} is closed: {argv[0]} does not start "
                                  f"in {cwd}")
            self._start()
            with open(cwd / f"log.{log}", "w") as out:
                proc = subprocess.Popen(
                    self.command(argv), cwd=cwd, stdout=out, stderr=subprocess.STDOUT,
                    env=dict(os.environ, PWD=str(cwd)),  # OpenFOAM reads the case path from PWD
                    # Its own session: a Ctrl-C in the terminal goes to Python only. The task
                    # then marks the cut cases before `close` ends the processes by their pids.
                    start_new_session=True,
                )
            self._procs.append(proc)
            return proc

    def run(self, argv: list[str], cwd: Path, log: str) -> None:
        """Run `argv` to its end. Raises `OpenFoamFailed` when it stops with an error."""
        proc = self.start(argv, cwd, log)
        try:
            code = proc.wait()
        except BaseException:
            stop(proc)
            raise
        if code != 0:
            raise OpenFoamFailed(f"{argv[0]} failed with code {code} in {cwd} (see log.{log})")

    def close(self) -> None:
        """Close the scope: no process starts after this. Send SIGTERM to each process of the
        scope that runs (by its pid), then stop the slice (it ends any process that is left)
        and remove its runtime cap. The slice part is skipped if the slice did not start."""
        with self._lock:
            self._closed = True
            procs, self._procs = self._procs, []
        for proc in procs:
            if proc.poll() is None:
                proc.terminate()
        if not self._started:
            return
        for verb in ("stop", "revert"):
            subprocess.run(["systemctl", "--user", verb, self.slice],
                           check=False, capture_output=True)
        self._started = False


class NoCaps(Scope):
    """The `Scope` with no memory caps and no systemd: for a rented machine that has no other
    use. The end of the processes by their pids stays."""

    @staticmethod
    def _check_session() -> None:
        pass

    def _start(self) -> None:
        pass

    def command(self, argv: list[str]) -> list[str]:
        return argv


def stop(proc: subprocess.Popen, grace_s: float = 30.0) -> None:
    """End one process by its pid: SIGTERM, then SIGKILL after `grace_s`."""
    if proc.poll() is not None:
        return
    proc.terminate()
    try:
        proc.wait(timeout=grace_s)
    except subprocess.TimeoutExpired:
        proc.kill()
        proc.wait()


def _bytes(gb: float) -> int:
    return round(gb * 1024**3)
