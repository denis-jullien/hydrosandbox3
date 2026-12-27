"""The work on one rented machine through `ssh`: send the code, install, start the run, copy back.

Files go as `tar` streams through `ssh`, so the machine needs only `sh`, `tar` and `gzip`. The
machine gets the code, the lock file and the cases; it gets no other file and no key of this
computer. What comes back is read as data of a stranger: `tarfile` with the filter "data".
"""

import functools
import io
import json
import shlex
import shutil
import subprocess
import tarfile
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

from hydrosandbox_cfd.cloud import CloudError, HostLost

ROOT = Path(__file__).resolve().parents[2]
SENT = ("src/hydrosandbox", "cfd/hydrosandbox_cfd", "cfd/pyproject.toml", "pyproject.toml",
        "pixi.toml", "pixi.lock")
"""What the machine gets of the repository."""
LOGIN_S = 300.0
"""A new machine must answer in this time."""
TRIES = 5
"""A step of the preparation is tried this many times, 30 s apart."""
INSTALL_S = 1800.0
RUN = "./pixi run --frozen -e cfd python -m hydrosandbox_cfd run work --no-caps"


class SshHost:
    """`Host` of `hydrosandbox_cfd.cloud` with the programs `ssh` and `tar`."""

    def __init__(self, address: str, user: str, key: Path, port: int = 22,
                 sleep: Callable[[float], None] = time.sleep):
        self.sleep = sleep
        self.end = float("inf")
        self.argv = [
            "ssh", "-F", "/dev/null", "-i", str(key), "-p", str(port),
            "-o", "IdentitiesOnly=yes", "-o", "BatchMode=yes", "-o", "ForwardAgent=no",
            "-o", "StrictHostKeyChecking=accept-new", "-o", f"UserKnownHostsFile={key}.hosts",
            "-o", "ConnectTimeout=15", "-o", "ServerAliveInterval=15",
            "-o", "ServerAliveCountMax=4", "-o", "LogLevel=ERROR", f"{user}@{address}"]

    def _once(self, command: str, data: bytes | None, limit_s: float) -> bytes:
        """The output of `command`. `HostLost` when `ssh` gives no connection (its code 255)."""
        try:
            done = subprocess.run([*self.argv, command], input=data or b"", capture_output=True,
                                  timeout=limit_s, check=False)
        except subprocess.TimeoutExpired as exc:
            raise HostLost(f"no end after {limit_s:.0f} s: {command[:80]}") from exc
        error = plain(done.stderr.strip()[-2000:])
        if done.returncode == 255:
            raise HostLost(error or "no connection")
        if done.returncode != 0:
            raise CloudError(f"a command on the machine failed with code {done.returncode}: "
                             f"{command[:80]}\n{error}")
        return done.stdout

    def _again(self, command: str, data: bytes | None = None, limit_s: float = 120.0) -> bytes:
        """`_once` for a step of the preparation, `TRIES` times."""
        for turn in range(TRIES):
            try:
                return self._once(command, data, self._left(limit_s))
            except HostLost:
                if turn == TRIES - 1:
                    raise
                self.sleep(30.0)
        raise AssertionError

    def _left(self, limit_s: float) -> float:
        """`limit_s`, or the time of the preparation that is left."""
        left = self.end - time.monotonic()
        if left <= 0.0:
            raise CloudError("the preparation of the machine takes all the time of its money")
        return min(limit_s, left)

    def prepare(self, manifest: dict[str, Any], seconds: float) -> None:
        self.end = time.monotonic() + seconds
        error = HostLost("no try")
        for turn in range(int(LOGIN_S / 10.0)):
            if turn:
                self.sleep(10.0)
            try:
                self._once("true", None, self._left(30.0))
                break
            except HostLost as exc:
                error = exc
        else:
            raise HostLost(f"no login after {LOGIN_S:.0f} s: {error}")
        self._again("rm -rf hs && mkdir hs && tar xzf - -C hs", _code(), 900.0)
        self._again("mkdir -p hs/work && cat > hs/work/task.json", json.dumps(manifest).encode())
        self._once("cd hs && ./pixi install --frozen -e cfd > install.log 2>&1 "
                  "|| { tail -n 20 install.log >&2; exit 1; }", None, self._left(INSTALL_S))

    def start(self) -> None:
        # `mkdir` makes a second start (after a lost answer) do nothing.
        run = shlex.quote(f"{RUN} > run.log 2>&1; echo $? > run.exit")
        self._again(f"cd hs && if mkdir started 2>/dev/null; then "
                  f"nohup setsid sh -c {run} > /dev/null 2>&1 < /dev/null & fi")

    def poll(self) -> tuple[bool, list[str]]:
        # The end is read before the list: with "ended", the list is whole.
        text = self._once("cd hs && if [ -f run.exit ]; then echo ended; else echo works; fi; "
                         "cd work && find . -mindepth 2 -maxdepth 2 "
                         r"\( -name result.json -o -name error.txt \) | cut -d/ -f2 | sort -u",
                          None, 120.0)
        state, *folders = text.decode().splitlines()
        return state == "works", folders

    def fetch(self, folder: str, into: Path) -> None:
        text = self._once(f"cd hs/work/{shlex.quote(folder)} && find . -maxdepth 2 -type f "
                         r"\( -name result.json -o -name error.txt -o -name 'log.*' "
                         r"-o -path './views/*' \) | tar czf - -T -", None, 600.0)
        into.mkdir(parents=True)
        try:
            with tarfile.open(fileobj=io.BytesIO(text), mode="r:gz") as tar:
                tar.extractall(into, filter="data")
        except (tarfile.TarError, EOFError, OSError) as exc:
            raise CloudError(f"the copy of {folder} does not read: {exc}") from exc

    def trim(self, folder: str) -> None:
        self._once(f"cd hs/work/{shlex.quote(folder)} && find . -mindepth 1 -maxdepth 1 "
                  "! -name result.json ! -name error.txt -exec rm -rf {} +", None, 120.0)

    def log(self) -> str:
        return plain(self._once("cd hs && tail -n 20 run.log", None, 120.0))


def plain(text: bytes) -> str:
    """Text of the machine for the terminal: each control character is a `?`."""
    return "".join(c if c.isprintable() or c in "\n\t" else "?"
                   for c in text.decode(errors="replace"))


@functools.cache
def _code() -> bytes:
    """The tar file for each machine of this program: `SENT` and the program pixi of this computer.
    It is made one time, so a second machine of a task gets the same code."""
    pixi = shutil.which("pixi")
    if pixi is None:
        raise CloudError("the program `pixi` is not on the path: the machine needs a copy of it")
    out = io.BytesIO()

    def keep(info: tarfile.TarInfo) -> tarfile.TarInfo | None:
        info.uid = info.gid = 0
        info.uname = info.gname = ""  # no name of this computer
        return None if "__pycache__" in info.name else info

    with tarfile.open(fileobj=out, mode="w:gz", compresslevel=3) as tar:
        for name in SENT:
            tar.add(ROOT / name, arcname=name, filter=keep)
        tar.add(Path(pixi).resolve(), arcname="pixi", filter=keep)
    return out.getvalue()
