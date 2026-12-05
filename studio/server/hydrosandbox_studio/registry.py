"""The registry of the studio servers that run on this machine, for the user.

Each studio server writes one entry `studio-<pid>.json` into the run folder after it listens,
and removes it at its end: `{"craft": "<the resolved path of the craft file>", "port": N,
"pid": N}`. A language server of an editor reads the entries to find the server of a craft
file (`find`). An entry is live when its process is alive (a process of this user that is not
a zombie) and its port takes a connect. Each
other entry of the craft file is stale (a server that was killed): `find` ignores it and
removes its file. A file that is not an entry is ignored and stays. Of two live entries of one
craft file, the one whose file is newer wins.

The run folder: the variable `HYDROSANDBOX_STUDIO_RUN`, else `$XDG_RUNTIME_DIR/hydrosandbox`,
else `<the temporary folder>/hydrosandbox-<uid>`. It is made with the mode 0700. A folder in the
temporary folder that is there already must be a folder of this user with no rights for other
users, else it is refused. The file lock `start.lock` of the folder (`lock`) lets one language
server at a time look for a server and start one: so two language servers start one server. The
wait for the lock has a time limit (`LOCK_WAIT_S`).

This module imports the standard library only: the language server imports it.
"""

from __future__ import annotations

import contextlib
import fcntl
import hashlib
import json
import os
import socket
import stat
import tempfile
import time
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import TypeGuard

RUN_VARIABLE = "HYDROSANDBOX_STUDIO_RUN"
"""The environment variable that names the run folder."""
RUNTIME_NAME = "hydrosandbox"
"""The name of the run folder in `$XDG_RUNTIME_DIR`."""
LOCK_NAME = "start.lock"
"""The file of the lock of a start, in the run folder."""
LOCK_WAIT_S = 30.0
"""The longest wait for the lock of a start. A language server holds it for a find and a
start: at most about 26 s (a wait of 20 s for the entry of the server that it started, 5 s for
the end of a server that did not start, and the probes of the entries)."""
LOCK_STEP_S = 0.05
"""The time between two tries of the lock of a start."""
CONNECT_S = 1.0
"""The longest wait for the connect that tells if a port of an entry takes connects."""
HOST = "127.0.0.1"
"""The address of each studio server."""


@dataclass(frozen=True)
class Entry:
    """A studio server that runs: its craft file (resolved), its port, its process id and the
    path of its entry file."""

    craft: Path
    port: int
    pid: int
    path: Path


def folder() -> Path:
    """The run folder (module docstring); it is made when it does not exist."""
    named = os.environ.get(RUN_VARIABLE)
    runtime = os.environ.get("XDG_RUNTIME_DIR")
    if named:
        found = Path(named)
    elif runtime:
        found = Path(runtime) / RUNTIME_NAME
    else:
        found = Path(tempfile.gettempdir()) / f"{RUNTIME_NAME}-{os.getuid()}"
        found.mkdir(mode=0o700, exist_ok=True)
        _check_own(found)
        return found
    found.mkdir(mode=0o700, parents=True, exist_ok=True)
    return found


def _check_own(found: Path) -> None:
    """Refuse the run folder `found` in the temporary folder (shared with other users) when it
    is a link, or not a folder of this user, or other users have rights on it: another user
    could put a false entry there."""
    info = os.lstat(found)
    if not stat.S_ISDIR(info.st_mode):
        wrong = "it is not a folder (a link or a file)"
    elif info.st_uid != os.getuid():
        wrong = f"it is of the user {info.st_uid}, not of this user ({os.getuid()})"
    elif stat.S_IMODE(info.st_mode) & 0o077:
        wrong = (f"its mode is {stat.S_IMODE(info.st_mode):o}: the group or other users have "
                 "rights on it")
    else:
        return
    raise PermissionError(f"the run folder {found} cannot be used: {wrong}; set "
                          f"{RUN_VARIABLE} to a folder of your own")


def write(craft_file: Path, port: int) -> Path:
    """Write the entry of this process: the server of `craft_file` on `port`. Give its path.
    The file comes in one step: a reader never sees a part of it."""
    path = folder() / f"studio-{os.getpid()}.json"
    text = json.dumps({"craft": str(Path(craft_file).expanduser().resolve()), "port": port,
                       "pid": os.getpid()})
    handle, name = tempfile.mkstemp(dir=path.parent, prefix=".studio-", suffix=".tmp")
    try:
        with os.fdopen(handle, "w", encoding="utf-8") as out:
            out.write(text)
        os.replace(name, path)
    except BaseException:
        Path(name).unlink(missing_ok=True)
        raise
    return path


def remove(path: Path) -> None:
    """Remove the entry file `path`; a path that is gone raises nothing."""
    Path(path).unlink(missing_ok=True)


def find(craft_file: Path) -> Entry | None:
    """The live entry of the newest server of `craft_file`, or None. The stale entries of that
    craft file are removed (module docstring)."""
    craft = Path(craft_file).expanduser().resolve()
    entries = []
    for path in folder().glob("studio-*.json"):
        entry = _read(path)
        if entry is not None and entry.craft == craft:
            with contextlib.suppress(FileNotFoundError):
                entries.append((path.stat().st_mtime_ns, entry))
    found = None
    for _, entry in sorted(entries, key=lambda each: each[0], reverse=True):
        if not _live(entry):
            remove(entry.path)
        elif found is None:
            found = entry
    return found


def log_path(craft_file: Path) -> Path:
    """The file of the stderr of a server of `craft_file` that a language server started:
    `studio-<the first 12 hex digits of the SHA-256 of the resolved path>.log`."""
    craft = str(Path(craft_file).expanduser().resolve())
    return folder() / f"studio-{hashlib.sha256(craft.encode('utf-8')).hexdigest()[:12]}.log"


@contextlib.contextmanager
def lock(limit_s: float = LOCK_WAIT_S) -> Iterator[None]:
    """Hold the lock of a start (`start.lock` of the run folder) in the block. A second
    holder waits for the end of the block, at most `limit_s`: then it raises `TimeoutError`
    with words. The end of the process also ends the lock."""
    path = folder() / LOCK_NAME
    handle = os.open(path, os.O_RDWR | os.O_CREAT, 0o600)
    try:
        end = time.monotonic() + limit_s
        while True:
            try:
                fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except BlockingIOError:
                if time.monotonic() >= end:
                    raise TimeoutError(
                        f"the lock of a start {path} is held for more than {limit_s:g} s: a "
                        "language server (hs lsp) that does not end its start holds it; end "
                        "that process") from None
                time.sleep(LOCK_STEP_S)
        yield
    finally:
        os.close(handle)  # the close ends the lock


def _read(path: Path) -> Entry | None:
    """The entry of the file `path`; None for a file that is not an entry (also a file that
    went)."""
    try:
        document = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(document, dict):
        return None
    craft, port, pid = document.get("craft"), document.get("port"), document.get("pid")
    if (not isinstance(craft, str) or not _whole(port) or not _whole(pid)
            or not 0 < port < 65536 or pid <= 0):
        return None
    return Entry(Path(craft), port, pid, path)


def _state(pid: int) -> str | None:
    """The state letter of the process `pid` (`/proc/<pid>/stat`), or None."""
    try:
        text = Path(f"/proc/{pid}/stat").read_text(encoding="ascii", errors="replace")
    except OSError:
        return None
    after = text.rpartition(")")[2].split()
    return after[0] if after else None


def _whole(value: object) -> TypeGuard[int]:
    return isinstance(value, int) and not isinstance(value, bool)


def _live(entry: Entry) -> bool:
    """True when the process of `entry` is alive and its port takes a connect. A process of
    another user is not the server of the entry (the run folder is of one user): its pid was
    used again. A pid that is too large is no process. A zombie (a process that ended and is
    not reaped yet) is not alive: its state in `/proc` is `Z`."""
    try:
        os.kill(entry.pid, 0)
    except (ProcessLookupError, PermissionError, OverflowError):
        return False
    if _state(entry.pid) in ("Z", "X"):
        return False
    try:
        with socket.create_connection((HOST, entry.port), timeout=CONNECT_S):
            return True
    except OSError:
        return False
