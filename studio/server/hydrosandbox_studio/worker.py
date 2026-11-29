"""The worker process of the costly steps (design 8, "Two processes") and the steps of the
session.

`Worker(steps, memory_limit_bytes)` runs one job at a time in one process; the other jobs wait
in the order of `submit`. A step is a function `"module:function"` from one plain document to
one plain document. The process:

- is made with the `spawn` method. It sets `resource.RLIMIT_AS` to the memory limit before it
  imports a step, so that the limit holds for all of the step (`EARLY` names the modules of the
  core that were there before the limit: none). This module imports no module of the core at
  its top for that reason. The worker does not use the GPU.
- ends at once when the server process ends (`PR_SET_PDEATHSIG`; a server that ended before
  that call is seen by the parent process id, and the worker ends too), and ignores Ctrl-C (the
  server ends it with `close`).
- turns `SIGTERM` into `SystemExit`, so that a step that writes through a temporary file and a
  rename removes the temporary file when it is stopped. A step in native code that does not
  come back to Python in `STOP_S` is killed.

The results come from `results()`, as `(id, state, document)`: `done` with the document of the
step, `failed` with a plain error document (`kind`, `message`, `data`: `HsError.document()` for
an error of the core), `stopped` with None. A `MemoryError` gives `failed` with the message
`the job passed its memory limit of <N> GB` (with the option that sets the limit,
`LIMIT_OPTION`), and its process ends (a new one takes the next
job). A process that ends with no answer (a kill by the
system) gives `failed` for its job with a plain message, and a new process starts for the next
job. `stop(id)` of the running job ends the process (nothing of the job is kept but what it
wrote to the disk through a rename); of a job that waits, removes it from the queue.

The steps of the session are `reference_step`, `measure_step` and `load_step` (`STEPS`).
"""

from __future__ import annotations

import ctypes
import importlib
import logging
import multiprocessing
import os
import resource
import signal
import sys
from collections import deque
from collections.abc import AsyncGenerator, Callable, Mapping
from multiprocessing.connection import Connection
from multiprocessing.process import BaseProcess
from pathlib import Path
from typing import Any

import anyio
import anyio.to_thread

DEFAULT_LIMIT = 8 * 2**30
"""The default memory limit of the worker process: 8 GB of address space (design 8)."""
LIMIT_OPTION = "the option --memory-gb of hs studio sets the limit"
"""The words that name the option of the limit, in the message of a job that passed it."""
STOP_S = 5.0
"""The time that a stopped process has to end after `SIGTERM`, before `SIGKILL`."""
POLL_S = 0.1
"""The wait for an answer before the worker looks for a stop again."""
STEPS: Mapping[str, str] = {"reference": "hydrosandbox_studio.worker:reference_step",
                            "measure": "hydrosandbox_studio.worker:measure_step",
                            "load": "hydrosandbox_studio.worker:load_step"}
"""The steps of the session, by the kind of their job."""
EARLY: tuple[str, ...] = ()
"""In the worker process: the modules of the core that were imported before the memory limit
(none, when the server is correct)."""
_PR_SET_PDEATHSIG = 1
LOG = logging.getLogger("hydrosandbox_studio.worker")
"""The log of the worker process: a fault of a step goes here with its traceback (stderr)."""

Result = tuple[int, str, Any]
"""`(id, state, document)` of a job that ended."""


class Worker:
    """One worker process of the costly steps (module docstring)."""

    def __init__(self, steps: Mapping[str, str],
                 memory_limit_bytes: int = DEFAULT_LIMIT) -> None:
        self._steps = dict(steps)
        self._limit = int(memory_limit_bytes)
        self._context = multiprocessing.get_context("spawn")
        self._process: BaseProcess | None = None
        self._connection: Connection | None = None
        self._waiting: deque[tuple[int, str, dict[str, Any]]] = deque()
        self._running: tuple[int, str, dict[str, Any]] | None = None
        self._ended: deque[Result] = deque()
        self._stop = False
        self._closed = False
        self._last = 0
        self._wake: anyio.Event | None = None

    @property
    def running(self) -> int | None:
        """The id of the job that runs, or None."""
        return None if self._running is None else self._running[0]

    def submit(self, kind: str, document: dict[str, Any]) -> int:
        """Put a job in the queue and give its id (1, 2, ... in the order of the calls)."""
        if kind not in self._steps:
            raise KeyError(f"the worker has no step {kind!r}; it has {', '.join(self._steps)}")
        self._last += 1
        self._waiting.append((self._last, kind, document))
        self._next()
        return self._last

    def stop(self, job: int) -> None:
        """Stop the job `job`: a job that waits leaves the queue; the running job ends with its
        process. Each gives the result `(job, "stopped", None)`. A job that ended: no change."""
        for item in self._waiting:
            if item[0] == job:
                self._waiting.remove(item)
                self._ended.append((job, "stopped", None))
                self._set()
                return
        if self.running == job and self._process is not None:
            self._stop = True
            self._process.terminate()  # `results` waits for its end, then kills it if needed

    def close(self) -> None:
        """End the process and the results. The jobs that wait do not run."""
        self._closed = True
        self._waiting.clear()
        self._end()
        self._set()

    async def results(self) -> AsyncGenerator[Result]:
        """The result of each job, in the order in which they end. Only one caller."""
        while not self._closed:
            if self._ended:
                yield self._ended.popleft()
                continue
            if self._running is None:
                self._wake = anyio.Event()
                await self._wake.wait()
                continue
            result = await self._answer(self._running[0])
            if result is not None:
                self._running = None
                self._next()
                yield result

    async def _answer(self, job: int) -> Result | None:
        """Wait for the answer of the running job or for a stop. None when a job that waits
        was stopped in the meantime (its result is in `_ended`)."""
        connection = self._connection
        assert connection is not None
        result: Result | None = None
        try:
            while result is None:
                if self._closed or self._ended:
                    return None
                if self._stop:
                    result = (job, "stopped", None)
                elif await anyio.to_thread.run_sync(connection.poll, POLL_S):
                    state, number, found = connection.recv()
                    assert number == job
                    result = (job, state, found)
                    if isinstance(found, dict) and found.get("kind") == "MemoryError":
                        self._stop = True  # the process ends after this answer: wait for it
        except (EOFError, OSError):  # the process ended with no answer
            if self._closed:
                return None
            result = (job, "stopped", None) if self._stop else None
        if result is None or self._stop:  # an answer can come just before a stop
            code = await anyio.to_thread.run_sync(self._end)
            result = result or (job, "failed", _ended_document(code, self._limit))
        return result

    def _next(self) -> None:
        """Send the next job to the process (a new process when there is none). A document is
        small (no arrays): the send does not wait for the process."""
        if self._running is not None or not self._waiting or self._closed:
            return
        job, kind, document = self._running = self._waiting.popleft()
        if self._process is not None and not self._process.is_alive():
            self._end()  # it ended between two jobs
        if self._process is None:
            self._start()
        assert self._connection is not None
        try:
            self._connection.send(("job", job, kind, document))
        except OSError:  # the process ended: `_answer` reads the end of the pipe
            pass
        self._set()

    def _set(self) -> None:
        if self._wake is not None:
            self._wake.set()

    def _start(self) -> None:
        """Start a new process. In the thread of the loop: the end of the server process ends
        it (`PR_SET_PDEATHSIG` follows the thread that made it)."""
        mine, theirs = self._context.Pipe()
        process = self._context.Process(target=_serve,
                                        args=(theirs, self._steps, self._limit, os.getpid()),
                                        name="hydrosandbox_studio worker", daemon=True)
        process.start()
        theirs.close()
        self._process, self._connection = process, mine

    def _end(self) -> int | None:
        """End the process (`SIGTERM`, `STOP_S`, then `SIGKILL`) and give its exit code."""
        process, connection = self._process, self._connection
        self._process = self._connection = None
        self._stop = False
        if process is None:
            return None
        if process.is_alive():
            process.terminate()
            process.join(STOP_S)
        if process.is_alive():
            process.kill()
            process.join(STOP_S)
        if connection is not None:
            connection.close()
        return process.exitcode


def _ended_document(code: int | None, limit: int) -> dict[str, Any]:
    how = (f"signal {signal.Signals(-code).name}" if code is not None and code < 0
           else f"exit code {code}")
    return {"kind": "WorkerEnded",
            "message": f"the worker process ended with no answer ({how}): the job may have "
                       f"passed its memory limit of {_gb(limit)} GB ({LIMIT_OPTION}), or the "
                       "system ended the process",
            "data": {"exit_code": code}}


def _gb(limit: int) -> str:
    return f"{limit / 2**30:g}"


# The worker process


def _serve(connection: Connection, steps: Mapping[str, str], limit: int, parent: int) -> None:
    """The loop of the worker process: one job at a time, until the pipe closes. `parent` is
    the process id of the server: when the parent is another process, the server ended before
    the parent-death signal was set, and the worker ends at once."""
    global EARLY
    EARLY = tuple(name for name in ("hydrosandbox", "warp") if name in sys.modules)
    resource.setrlimit(resource.RLIMIT_AS, (limit, limit))
    signal.signal(signal.SIGINT, signal.SIG_IGN)
    signal.signal(signal.SIGTERM, _exit)
    try:
        ctypes.CDLL(None, use_errno=True).prctl(_PR_SET_PDEATHSIG, signal.SIGTERM)
    except (OSError, AttributeError):  # not Linux: the daemon flag ends it at a normal exit
        pass
    if os.getppid() != parent:
        return
    functions: dict[str, Callable[[dict[str, Any]], dict[str, Any]]] = {}
    while True:
        try:
            _, job, kind, document = connection.recv()
        except EOFError:
            return
        try:
            if kind not in functions:
                module, _, name = steps[kind].partition(":")
                functions[kind] = getattr(importlib.import_module(module), name)
            reply: tuple[str, int, Any] = ("done", job, functions[kind](document))
        except MemoryError:
            # A native library can be in a bad state after a failed allocation: this process
            # ends after its answer, and a new one takes the next job.
            connection.send(("failed", job, {"kind": "MemoryError",
                                             "message": f"the job passed its memory limit of "
                                                        f"{_gb(limit)} GB ({LIMIT_OPTION})",
                                             "data": {"limit_bytes": limit}}))
            return
        except Exception as error:
            found = _core_document(error)
            if found is None:
                LOG.exception("a fault of the studio in the job %s", kind)
                found = {"kind": "InternalError",
                         "message": f"a fault of the studio in the job {kind}: "
                                    f"{type(error).__name__}: {error}",
                         "data": {"exception": type(error).__name__}}
            reply = ("failed", job, found)
        connection.send(reply)


def _exit(signal_number: int, frame: object) -> None:
    raise SystemExit(128 + signal_number)


def _core_document(error: Exception) -> dict[str, Any] | None:
    """`HsError.document()` of an error of the core (`kind`, `message`, `data`); None for
    another exception. A step that did not import the core cannot raise its errors."""
    if "hydrosandbox.errors" not in sys.modules:
        return None
    from hydrosandbox.errors import HsError

    return error.document() if isinstance(error, HsError) else None


# The steps of the session (in the worker process)


def _texts(document: Mapping[str, Any]) -> dict[Path, str]:
    return {Path(path): text for path, text in document["texts"].items()}


def reference_step(document: dict[str, Any]) -> dict[str, Any]:
    """Read the reference `name` of the craft `top` (`texts` in place of the files, with
    `costly="kept"`) with the budget `budget` and the store of `folder`
    (`hs.craft.reference`). The result stays on the disk; it gives `{key}`. An error of the
    core is placed in the craft file (`file`, `line`, `column` in its data)."""
    import hydrosandbox as hs

    store = hs.store.Store(Path(document["folder"]))
    craft = hs.craft.load(Path(document["top"]), _texts(document), store, costly="kept")
    found = hs.craft.reference(craft, document["name"], budget=int(document["budget"]),
                               store=store)
    return {"key": found.key}


def measure_step(document: dict[str, Any]) -> dict[str, Any]:
    """Run the costly step `kind` of `job` (`hs.craft.steps.run`) and put its result under
    `key` in the store of `folder`. It gives `{key}`."""
    import hydrosandbox as hs
    from hydrosandbox.craft import steps

    arrays, record = steps.run(document["kind"], document["job"])
    hs.store.Store(Path(document["folder"])).put(document["kind"], document["key"], arrays,
                                                 record)
    return {"key": document["key"]}


def load_step(document: dict[str, Any]) -> dict[str, Any]:
    """Load the craft `top` with `costly="compute"` and the store of `folder`: each costly step
    that the store does not have runs (the cut of a STEP solid) and is kept. It gives `{}`."""
    import hydrosandbox as hs

    hs.craft.load(Path(document["top"]), _texts(document),
                  hs.store.Store(Path(document["folder"])), costly="compute")
    return {}
