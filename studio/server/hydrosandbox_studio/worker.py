"""The worker process that owns the craft: the server side, and the start of the process.

`Worker(craft_file, ...)` keeps one warm process. The process runs `entry`
(`"module:function"`, by default `hydrosandbox_studio.maker:serve`): it loads the craft file
and makes the messages of each picture. The server sends commands through the pipe and reads
the events of the process with `events()`:

- `("ready", {"params_file": str})`: the process is warm and reads its commands;
- `("message", (header, frames))`: one message of a picture, with its binary frames;
- `("files", (number, files))`: the outside files of the craft of a load of the picture
  `number` that passed (the records of the `files` of the `craft` message), before its cuts
  and its shape: the server watches them also when no `craft` comes;
- `("ended", {"cause", "message"})`: the process ended. The cause is `"memory"` (the process
  passed its memory limit), `"load limit"` (a load ran for more than `load_limit_s`),
  `"killed"` (the process ended with no request: the system or the code of the craft file
  ended it), or the cause that `end` got (`"stopped"`). A new warm process starts after it.
  A process that ends before `ready` (or that cannot start) is not started again at once: the
  next command starts one. So a fault at the start cannot start processes in a loop.

The pipe. Server to process: `("picture", number, {"cause", "files", "write", "skip",
"platform"})`, `("skip", job, name)`, `("platform", info)`, and first `("kept_absent",)` when
the store folder did not exist at the start of the server. Process to server: `("ready", info)`,
`("message", header, frames)`, `("files", number, files)`, `("loaded", number)` (the load of
the craft file ended; no event). A command that the server sends while no process runs waits
for the next process. The `write` of a picture command is a list: the changes of the params
file to apply, in their order, before the load (`Worker.picture` gives one change or none). The
entry sends `picture` with the state `loading` first for each picture that it takes. When a
process ends, the last picture command that it did not take goes to the next process, with the
`files` and the `write` of each command that it did not take, in their order, and the `skip` of
the last one (the session sends each stopped name in each command; the name of a skip by number
goes into it too): so a change that came while a load ran is not lost, a name that a change
released is not skipped again, and a picture that ended a process is not asked again.

The time limit of a load starts at the message `picture` with the state `loading` and ends at
`("loaded", number)`, which the maker sends when its last `hs.load` of the picture returns or
raises (or at an earlier message). So the limit covers the code of the craft file only, not
the drawn surface. When the limit passes, the server ends the process.

The process:

- is made with the `spawn` method. Its target (`_main`) imports the entry by name, so the
  server never imports it. The entry calls `begin` first: `begin` sets `resource.RLIMIT_AS` to
  the memory limit before the entry imports the core, so that the limit holds for all of the
  work (`EARLY` names the modules of the core that were there before the limit: none). This
  module imports no module of the core and no numpy. The worker does not use the GPU.
- ends at once when the server process ends (`PR_SET_PDEATHSIG`; a server that ended before
  that call is seen by the parent process id, and the process ends too), and ignores Ctrl-C
  (the server ends it with `close`).
- is the leader of its own process group: the end of the process also kills each process
  that the code of a craft file started. A `SIGKILL` of the server itself does not: the
  process then ends by its parent-death signal, and its children stay.
- turns `SIGTERM` into `SystemExit` (after it sets `STOPPING`), so that code that writes
  through a temporary file and a rename removes the temporary file when it is stopped. Code in
  native code that does not come back to Python in `STOP_S` is killed.
- ends with the exit code `MEMORY_EXIT` when a `MemoryError` comes out of the entry.
"""

from __future__ import annotations

import contextlib
import ctypes
import importlib
import logging
import multiprocessing
import os
import resource
import signal
import sys
import time
from collections import deque
from collections.abc import AsyncGenerator, Sequence
from multiprocessing.connection import Connection
from multiprocessing.process import BaseProcess
from pathlib import Path
from typing import Any

import anyio
import anyio.to_thread

DEFAULT_LIMIT = 8 * 2**30
"""The default memory limit of the worker process: 8 GB of address space."""
LOAD_LIMIT_S = 10.0
"""The default time limit of a load of the craft file."""
STOP_S = 5.0
"""The time that a stopped process has to end after `SIGTERM`, before `SIGKILL`."""
POLL_S = 0.1
"""The longest wait for a message before the worker looks at its limits and requests again."""
MEMORY_EXIT = 75
"""The exit code of a process that ended after a `MemoryError`."""
MEMORY_OPTION = "the option --memory-gb of hs studio sets the limit"
LOAD_OPTION = "the option --load-limit-s of hs studio sets the limit"
STOPPING = False
"""In the worker process: True after the `SIGTERM` of the server."""
LOG_CAUSE = "the log of the server (stderr) has the cause"
TRY_AGAIN = "change the craft file to try again"
EARLY: tuple[str, ...] = ()
"""In the worker process: the modules of the core that were imported before the memory limit
(none, when the server is correct)."""
_PR_SET_PDEATHSIG = 1
LOG = logging.getLogger("hydrosandbox_studio.worker")
"""The log of the worker process (stderr)."""


class Worker:
    """The warm worker process of one craft file (module docstring). It starts its first
    process at once. Make it in the thread of the event loop: the end of that thread ends the
    process (`PR_SET_PDEATHSIG` follows the thread that made it). The paths are resolved: the
    process does not depend on the current folder."""

    def __init__(self, craft_file: Path, *, kept: Path | None = None, kept_absent: bool = False,
                 memory_limit_bytes: int = DEFAULT_LIMIT, load_limit_s: float = LOAD_LIMIT_S,
                 entry: str = "hydrosandbox_studio.maker:serve") -> None:
        self._craft_file = Path(craft_file).resolve()
        self._kept = None if kept is None else Path(kept).resolve()
        self._kept_absent = bool(kept_absent)
        """The store folder did not exist at the start of the server: each process gets the
        pipe item `("kept_absent",)` first."""
        self._limit = int(memory_limit_bytes)
        self._load_limit_s = float(load_limit_s)
        self._entry = entry
        self._context = multiprocessing.get_context("spawn")
        self._process: BaseProcess | None = None
        self._connection: Connection | None = None
        self._waiting: deque[tuple[Any, ...]] = deque()
        self._untaken: list[tuple[Any, ...]] = []
        """The picture commands sent to the process of now that it did not take yet."""
        self._events: deque[tuple[str, Any]] = deque()
        self._deadline: float | None = None
        self._ending: str | None = None
        self._memory = False
        self._ready = False
        """The process of now sent `ready`."""
        self._idle = False
        """No process runs, and none starts before the next command."""
        self._closed = False
        failed = self._start()
        if failed is not None:
            self._events.append(("ended", {"cause": "killed", "message": _not_started(failed)}))

    @property
    def pid(self) -> int | None:
        """The process id of the process that runs now, or None."""
        return None if self._process is None else self._process.pid

    def picture(self, number: int, *, cause: str, files: Sequence[str] = (),
                write: dict[str, Any] | None = None, skip: Sequence[str] = (),
                platform: dict[str, str] | None = None) -> None:
        """Ask for the picture `number`. `cause`: what started it; `files`: the shown paths of
        the outside files whose change started it; `write`: a change of the params file
        (`{"name", "value"}` or `{"use"}`), or None; `skip`: the names of the jobs that do not
        run; `platform`: the platform text."""
        self._send(("picture", int(number),
                    {"cause": cause, "files": list(files),
                     "write": [] if write is None else [dict(write)], "skip": list(skip),
                     "platform": platform}))

    def skip(self, job: int, name: str) -> None:
        """The job `job` (named `name`), which waits, does not run. The picture commands that
        the process did not take skip `name` too (they go to the next process when it ends)."""
        for _, _, options in self._untaken:
            if name not in options["skip"]:
                options["skip"].append(name)
        self._send(("skip", int(job), name))

    def platform(self, info: dict[str, str]) -> None:
        """Give the platform text of the device to the process. The picture commands that the
        process did not take, and those that wait for the next process, get it too: a process
        that ends before it reads the item does not lose it. While no process runs until the
        next command, nothing is sent (a command starts a process): the next picture command
        holds the platform."""
        for command in [*self._untaken, *self._waiting]:
            if command[0] == "picture":
                command[2]["platform"] = dict(info)
        if not self._idle:
            self._send(("platform", dict(info)))

    def end(self, cause: str) -> None:
        """End the process now (`SIGTERM`, then `SIGKILL` after `STOP_S`). `events` gives
        `("ended", {"cause": cause, ...})`, and a new warm process starts."""
        if self._process is not None and self._ending is None:
            self._ending = cause
            self._process.terminate()

    def close(self) -> None:
        """End the process and the events. No new process starts."""
        self._closed = True
        self._waiting.clear()
        _halt(*self._detach())

    async def events(self) -> AsyncGenerator[tuple[str, Any]]:
        """The events of the process (module docstring), in their order. One caller at a time:
        the state is in the worker, so a caller can stop and a new call goes on."""
        while not self._closed:
            if self._events:
                yield self._events.popleft()
                continue
            if self._ending is not None:
                await self._ended(self._ending)
                continue
            connection = self._connection
            if connection is None:  # no process until the next command
                await anyio.sleep(POLL_S)
                continue
            wait = POLL_S
            if self._deadline is not None:
                wait = max(0.0, min(wait, self._deadline - time.monotonic()))
            try:
                # in a thread: a large message does not stop the event loop
                item = await anyio.to_thread.run_sync(_receive, connection, wait)
            except (EOFError, OSError):  # the process ended
                if self._closed:
                    return
                await self._ended(self._ending)
                continue
            if self._ending is not None or connection is not self._connection:
                continue  # an item of a process that ends: dropped
            if item is not None:
                self._take(item)
            elif self._deadline is not None and time.monotonic() >= self._deadline:
                self.end("load limit")

    def _take(self, item: tuple[Any, ...]) -> None:
        """Keep the event of one item of the pipe."""
        if item[0] == "ready":
            self._ready = True
            self._events.append(("ready", item[1]))
            return
        if item[0] == "loaded":  # the load ended: the time limit stops
            self._deadline = None
            return
        if item[0] == "files":
            self._events.append(("files", (item[1], item[2])))
            return
        header, frames = item[1], item[2]
        self._deadline = None
        if header.get("type") == "picture" and header.get("state") == "loading":
            self._deadline = time.monotonic() + self._load_limit_s
            self._untaken = [each for each in self._untaken if each[1] > header["picture"]]
        if header.get("type") == "error" and header.get("kind") == "MemoryError":
            self._memory = True
        self._events.append(("message", (header, frames)))

    async def _ended(self, requested: str | None) -> None:
        """Wait for the end of the process (in a thread), give its event and start the next
        process (in the thread of the loop). A command of the time between waits for the next
        process. A cancel of the caller does not stop this: the event and the next process
        come all the same."""
        code: int | None = None
        with anyio.CancelScope(shield=True):
            # a process that ends by itself gets the time to end before `SIGTERM`
            code = await anyio.to_thread.run_sync(_halt, *self._detach(),
                                                  STOP_S if requested is None else 0.0)
        if self._closed:
            return
        ready, self._ready, self._ending = self._ready, False, None
        if self._untaken:
            self._waiting.appendleft(joined(self._untaken))
            self._untaken = []
        memory = self._memory or code == MEMORY_EXIT
        if memory:
            cause = "memory"
            message = (f"the worker process passed its memory limit of {_gb(self._limit)} GB; "
                       f"{MEMORY_OPTION}")
        elif requested == "load limit":
            cause = requested
            message = (f"the craft file ran for more than {self._load_limit_s:g} s; "
                       f"{LOAD_OPTION}")
        elif requested is not None:
            cause = requested
            message = f"the worker process was ended: {requested}"
        else:
            cause = "killed"
            message = (f"the worker process ended with no request ({_how(code)}): the system "
                       "or the code of the craft file ended it")
        if not ready:
            message = (f"the worker process ended before it was ready ({_how(code)}); "
                       f"{LOG_CAUSE}" + (f"; {MEMORY_OPTION}" if memory else "")
                       + f"; {TRY_AGAIN}")
            self._events.append(("ended", {"cause": cause, "message": message}))
            self._idle = True
            return
        failed = self._start()
        if failed is not None:
            message = f"{message}; the next worker process {failed}; {LOG_CAUSE}; {TRY_AGAIN}"
        elif cause == "killed":
            message = f"{message}; {LOG_CAUSE}; change the craft file to load it again"
        self._events.append(("ended", {"cause": cause, "message": message}))

    def _send(self, command: tuple[Any, ...]) -> None:
        if self._closed:
            return
        if self._idle:  # one start for each command
            self._waiting.append(command)
            failed = self._start()
            if failed is not None:
                self._events.append(("ended", {"cause": "killed",
                                               "message": _not_started(failed)}))
            return
        if self._connection is None or self._ending is not None:
            self._waiting.append(command)
            return
        if command[0] == "picture":
            self._untaken.append(command)
        try:
            self._connection.send(command)
        except OSError:  # the process ended: `events` sees it
            pass

    def _start(self) -> str | None:
        """Start a new process and send it the commands that wait. When it cannot start: no
        process runs until the next command, and the words that say why ("could not start
        (...)")."""
        if self._closed:
            return None
        kept = None if self._kept is None else str(self._kept)
        try:
            mine, theirs = self._context.Pipe()
        except OSError as error:
            return self._not_started(error)
        process = self._context.Process(
            target=_main, args=(self._entry, theirs, str(self._craft_file), kept, self._limit,
                                os.getpid()),
            name="hydrosandbox_studio worker", daemon=True)
        try:
            process.start()
        except OSError as error:
            theirs.close()
            mine.close()
            return self._not_started(error)
        theirs.close()
        self._process, self._connection = process, mine
        self._deadline, self._ending, self._memory = None, None, False
        self._ready = self._idle = False
        self._untaken = []
        if self._kept_absent:
            self._send(("kept_absent",))
        while self._waiting:
            self._send(self._waiting.popleft())
        return None

    def _not_started(self, error: OSError) -> str:
        LOG.exception("the worker process could not start")
        self._idle = True
        return f"could not start ({error.strerror or error})"

    def _detach(self) -> tuple[BaseProcess | None, Connection | None]:
        """The process and its pipe; the worker has none after it."""
        process, connection = self._process, self._connection
        self._process = self._connection = None
        return process, connection


def joined(pictures: Sequence[tuple[Any, ...]]) -> tuple[Any, ...]:
    """One picture command for the picture commands `pictures` that wait, in their order: the
    number and the options of the last one, with the `files` of all of them (each one time) and
    the `write` of all of them, in their order."""
    _, number, options = pictures[-1]
    files = list(dict.fromkeys(name for each in pictures for name in each[2]["files"]))
    write = [change for each in pictures for change in each[2]["write"]]
    return "picture", number, {**options, "files": files, "write": write}


def _receive(connection: Connection, wait: float) -> Any:
    """The next item of the pipe, or None when none comes in `wait` seconds."""
    return connection.recv() if connection.poll(wait) else None


def _halt(process: BaseProcess | None, connection: Connection | None,
          wait_s: float = 0.0) -> int | None:
    """End `process` (a wait of `wait_s`, `SIGTERM`, `STOP_S`, then `SIGKILL`) and each
    process of its group, close its pipe and give its exit code. The group is killed before
    the process is reaped: while the process is not reaped, its process id (the id of the
    group) cannot go to another process."""
    if process is None:
        return None
    pid = process.pid
    if pid is not None and not _exited(pid, wait_s):
        process.terminate()
        if not _exited(pid, STOP_S):
            process.kill()
            _exited(pid, STOP_S)
    if pid is not None:  # the processes that the code of a craft file started
        with contextlib.suppress(ProcessLookupError, PermissionError):
            os.killpg(pid, signal.SIGKILL)
    process.join(STOP_S)  # the reap
    if connection is not None:
        connection.close()
    code = process.exitcode
    if code is not None:
        process.close()
    return code


def _exited(pid: int, wait_s: float) -> bool:
    """True when the child `pid` ended within `wait_s`. It does not reap the child."""
    end = time.monotonic() + wait_s
    while True:
        try:
            if os.waitid(os.P_PID, pid, os.WEXITED | os.WNOWAIT | os.WNOHANG) is not None:
                return True
        except ChildProcessError:  # reaped already
            return True
        if time.monotonic() >= end:
            return False
        time.sleep(0.01)


def _not_started(failed: str) -> str:
    return f"the worker process {failed}; {LOG_CAUSE}; {TRY_AGAIN}"


def _how(code: int | None) -> str:
    return (f"signal {signal.Signals(-code).name}" if code is not None and code < 0
            else f"exit code {code}")


def _gb(limit: int) -> str:
    return f"{limit / 2**30:g}"


# The worker process


def _main(entry: str, connection: Connection, craft_file: str, kept: str | None, limit: int,
          parent: int) -> None:
    """The target of the worker process: import the entry by name and run it. The entry calls
    `begin` before it imports the core. A `MemoryError` that comes out of it ends the process
    with `MEMORY_EXIT`."""
    module, _, name = entry.partition(":")
    try:
        getattr(importlib.import_module(module), name)(connection, craft_file, kept, limit,
                                                       parent)
    except MemoryError:
        connection.close()
        os._exit(MEMORY_EXIT)  # a native library can be in a bad state: no clean-up


def begin(limit: int, parent: int) -> bool:
    """Prepare the worker process (module docstring): the memory limit `limit`, the signals and
    the end with the server. False when the parent process is not the server `parent` (the
    server ended before the parent-death signal was set): the entry then ends at once."""
    global EARLY
    EARLY = tuple(name for name in ("hydrosandbox", "warp", "numpy") if name in sys.modules)
    resource.setrlimit(resource.RLIMIT_AS, (limit, limit))
    with contextlib.suppress(OSError):
        os.setpgid(0, 0)
    signal.signal(signal.SIGINT, signal.SIG_IGN)
    signal.signal(signal.SIGTERM, _exit)
    try:
        ctypes.CDLL(None, use_errno=True).prctl(_PR_SET_PDEATHSIG, signal.SIGTERM)
    except (OSError, AttributeError):  # not Linux: the daemon flag ends it at a normal exit
        pass
    return os.getppid() == parent


def memory_message(limit: int) -> str:
    """The words of a `MemoryError` of the worker process with the memory limit `limit`."""
    return f"the memory limit of the worker process is {_gb(limit)} GB; {MEMORY_OPTION}"


def _exit(signal_number: int, frame: object) -> None:
    global STOPPING
    STOPPING = True
    raise SystemExit(128 + signal_number)
