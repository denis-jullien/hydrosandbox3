"""The link of the language server to the studio server of one craft file: a websocket client
with the role `editor`.

A link finds the studio server of its craft file in the run folder (`registry.find`). When none
runs, it starts one with no window: `python -m hydrosandbox_studio <craft.py> --no-open
--alone-s N` (and `--kept` when it is given), in a session of its own, in a `systemd-run --user
--scope` with a memory cap (`scope_prefix`; no cap when `systemd-run` or `XDG_RUNTIME_DIR` is
missing), with its stderr in the log file of the run folder (`registry.log_path`: one file for
each craft file, made new at each start). That server ends itself when no page and no editor
is open for N seconds. The look and the start are inside the lock of a start (`registry.lock`):
two language servers start one server. The lock is held for the look and the start only.

The first message must be the `session` of this craft file (its `folder` and `file`): a server
of another craft file, or another program on the port, is not this server. A server that closes
before its first message ended in the instant of the attach: the link tries one more time.

The link reads the socket at all times: a thread of `websockets` reads each frame into memory
at once (no limit of the queue), so a send of the studio server never waits for the language
server. A second thread gives each message to `on_message`. When the socket closes and the link
did not close it, `on_lost` is called one time.
"""

from __future__ import annotations

import contextlib
import json
import math
import os
import shutil
import subprocess
import sys
import threading
import time
import traceback
from collections.abc import Callable
from pathlib import Path
from typing import Any

from websockets.exceptions import WebSocketException
from websockets.sync.client import ClientConnection, connect

from hydrosandbox_studio import registry
from hydrosandbox_studio.protocol import PROTOCOL
from hydrosandbox_studio.worker import DEFAULT_LIMIT

ALONE_S = 10.0
"""The default time after which a studio server that a link started ends when it is alone."""
START_WAIT_S = 20.0
"""The longest wait for the entry of a studio server that a link started."""
FIND_EVERY_S = 0.05
"""The time between two looks for the entry of a server that starts."""
OPEN_S = 10.0
"""The time limit of the connect of the websocket."""
FIRST_S = 25.0
"""The time limit of the first message of the studio server. It sends `session` when its worker
process is ready, after at most 20 s. A page that does not read can hold the session longer (up
to `PAGE_SEND_S`, 30 s, for each such page): then this limit can end the link first."""
CLOSE_S = 2.0
"""The time limit of the close of the websocket."""
SERVER_GB = 1
"""The memory of the server process itself, in GB, on top of the worker limit. Measured
(2026-12-07, MemoryPeak of the scope of the server and its worker, open and one edit): the
MiniPOC 0.51 GB, the kitefoil 0.66 GB (its first open cuts the solids). Rounded up: 1 GB. The
worker keeps its own address-space limit."""
NO_CAP_LINE = ("hs lsp: no memory cap: systemd-run or XDG_RUNTIME_DIR is not available\n")


class LinkError(Exception):
    """A link that cannot be made. The words are one line for the person."""


class Early(LinkError):
    """The studio server closed before its first message: it ended in the instant of the
    attach. The link tries one more time."""


class Link:
    """The link to the studio server of `craft_file` (module docstring). The constructor finds
    or starts the server, connects, sends `open` with the role `editor` and reads the first
    message: a start that fails, a connect that fails and a `refused` raise `LinkError`. Then
    each message goes to `on_message` (a dict, from the thread of the link), and a loss of the
    socket calls `on_lost` one time."""

    def __init__(self, craft_file: Path, on_message: Callable[[dict[str, Any]], None],
                 on_lost: Callable[[], None], *, kept: Path | None = None,
                 alone_s: float = ALONE_S) -> None:
        self._file = Path(craft_file)
        self._craft = self._file.expanduser().resolve()
        self._on_message = on_message
        self._on_lost = on_lost
        self._guard = threading.Lock()
        self._closed = False
        self.port = 0
        """The port of the studio server."""
        try:
            self._socket, first = self._attach(kept, alone_s)
        except Early:  # the server ended in the instant of the attach: one more try
            try:
                self._socket, first = self._attach(kept, alone_s)
            except Early as error:
                raise LinkError(str(error)) from error
        threading.Thread(target=self._read, args=(first,), daemon=True,
                         name=f"link {self._file.name}").start()

    def send(self, message: dict[str, Any]) -> None:
        """Send `message` to the studio server. A link that closed raises."""
        self._socket.send(json.dumps(message))

    def close(self) -> None:
        """Close the socket; `on_lost` is not called."""
        with self._guard:
            if self._closed:
                return
            self._closed = True
        self._socket.close()

    def _attach(self, kept: Path | None,
                alone_s: float) -> tuple[ClientConnection, dict[str, Any]]:
        """Find or start the server (inside the lock of a start), connect, send `open` and
        read the first message: give the socket and that message."""
        try:
            with registry.lock():
                entry = registry.find(self._file) or _start(self._file, kept, alone_s)
        except TimeoutError as error:  # the lock of a start: its words say what to do
            raise LinkError(str(error)) from error
        except OSError as error:
            raise LinkError(f"the run folder of the studio servers cannot be used, or the "
                            f"studio server cannot be started: {error}") from error
        self.port = entry.port
        try:
            socket = connect(f"ws://{registry.HOST}:{self.port}/ws", max_size=None,
                             max_queue=None, compression=None, proxy=None, legacy=True,
                             open_timeout=OPEN_S, close_timeout=CLOSE_S)
        except (OSError, WebSocketException) as error:
            raise Early(f"cannot connect to the studio server of {self._file.name} on the "
                        f"port {self.port}: {error}") from error
        try:
            socket.send(json.dumps({"type": "open", "protocol": PROTOCOL, "role": "editor"}))
            return socket, self._first(socket)
        except BaseException:
            with contextlib.suppress(OSError, WebSocketException):
                socket.close()
            raise

    def _first(self, socket: ClientConnection) -> dict[str, Any]:
        """The first message of the studio server: its `session`. A `refused`, no message in
        `FIRST_S`, and a `session` of another craft file raise `LinkError`; a close raises
        `Early`."""
        try:
            while True:
                found = _message(socket.recv(timeout=FIRST_S))
                if found is not None:
                    break
        except TimeoutError as error:
            raise LinkError(f"the studio server of {self._file.name} on the port {self.port} "
                            f"sent nothing in {FIRST_S:g} s") from error
        except (OSError, WebSocketException) as error:
            raise Early(f"the studio server of {self._file.name} on the port {self.port} "
                        f"closed the link before its first message: {error}") from error
        if found.get("type") == "refused":
            raise LinkError(f"the studio server refused the link: {found.get('message')}")
        folder, name = found.get("folder"), found.get("file")
        if (found.get("type") != "session" or not isinstance(folder, str)
                or not isinstance(name, str) or Path(folder) / name != self._craft):
            served = (f"{folder}/{name}" if isinstance(folder, str) and isinstance(name, str)
                      else "no craft file that it names")
            raise LinkError(f"the server on the port {self.port} is not the studio server of "
                            f"{self._craft}: it serves {served}")
        return found

    def _read(self, first: dict[str, Any]) -> None:
        message: dict[str, Any] | None = first
        try:
            while True:
                if message is not None:
                    try:
                        self._on_message(message)
                    except Exception:  # noqa: BLE001 (a fault of the language server: the link goes on)
                        traceback.print_exc(file=sys.stderr)
                message = _message(self._socket.recv())
        except (OSError, WebSocketException):
            pass
        finally:
            with self._guard:
                lost, self._closed = not self._closed, True
            with contextlib.suppress(OSError, WebSocketException):
                self._socket.close()
            if lost:
                self._on_lost()


def _message(data: str | bytes) -> dict[str, Any] | None:
    """The JSON object of a text frame; None for a binary frame or another text."""
    if not isinstance(data, str):
        return None
    try:
        found = json.loads(data)
    except ValueError:
        return None
    return found if isinstance(found, dict) else None


def scope_prefix(memory_gb: float) -> list[str]:
    """The `systemd-run` words that put a server in a scope with a hard memory cap: the worker
    limit `memory_gb` plus `SERVER_GB`, in whole GB rounded up. No swap. `systemd-run --scope`
    runs the command in place, so the process id stays the id of the server. The list is empty
    when `systemd-run` is not on the path or `XDG_RUNTIME_DIR` is not set (no user manager)."""
    if shutil.which("systemd-run") is None or not os.environ.get("XDG_RUNTIME_DIR"):
        return []
    cap_gb = math.ceil(memory_gb + SERVER_GB)
    return ["systemd-run", "--user", "--scope", "-q", "-p", f"MemoryMax={cap_gb}G",
            "-p", "MemorySwapMax=0"]


def _start(craft_file: Path, kept: Path | None, alone_s: float) -> registry.Entry:
    """Start a studio server of `craft_file` with no window; give its entry when it is there.
    A server that ends first, or that has no entry after `START_WAIT_S`, raises `LinkError`
    (the second is ended)."""
    # No `--memory-gb` is given: the server uses its default worker limit.
    prefix = scope_prefix(DEFAULT_LIMIT / 2**30)
    command = [*prefix, sys.executable, "-m", "hydrosandbox_studio", str(craft_file), "--no-open",
               "--alone-s", f"{alone_s:g}", *([] if kept is None else ["--kept", str(kept)])]
    log = registry.log_path(craft_file)
    # One log for each craft file, made new at each start (inside the lock, with no server of
    # the craft file that runs): it does not grow with no end. O_NOFOLLOW: a link that another
    # user put in place of the log is not followed.
    handle = os.open(log, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | os.O_NOFOLLOW, 0o600)
    try:
        if not prefix:
            os.write(handle, NO_CAP_LINE.encode())
        child = subprocess.Popen(command, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                 stderr=handle, start_new_session=True, close_fds=True)
    finally:
        os.close(handle)
    print(f"hs lsp: the studio server of {craft_file} starts (process {child.pid}); its log is "
          f"{log}", file=sys.stderr, flush=True)
    end = time.monotonic() + START_WAIT_S
    while time.monotonic() < end:
        entry = registry.find(craft_file)
        if entry is not None:
            threading.Thread(target=child.wait, daemon=True).start()  # no zombie
            return entry
        if child.poll() is not None:
            raise LinkError(f"the studio server of {craft_file.name} did not start: "
                            f"{_last_line(log)}")
        time.sleep(FIND_EVERY_S)
    child.terminate()
    with contextlib.suppress(subprocess.TimeoutExpired):
        child.wait(timeout=5.0)
    if child.poll() is None:
        child.kill()
        child.wait()
    raise LinkError(f"the studio server of {craft_file.name} did not start in "
                    f"{START_WAIT_S:g} s; its log is {log}")


def _last_line(log: Path) -> str:
    """The last line that is not empty of the log."""
    try:
        with open(log, "rb") as found:
            text = found.read().decode("utf-8", errors="replace")
    except OSError:
        return f"see its log {log}"
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    return lines[-1] if lines else f"no words; its log is {log}"
