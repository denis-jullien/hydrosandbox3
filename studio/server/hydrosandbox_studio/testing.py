"""Helpers for the tests of the server and for the record of a session (no test framework).

- `received`, `settled` and `until_running` read the messages of a websocket of the test
  client of Starlette, each within a time limit (`deadline`).
- The steps `echo`, `sleep_then`, `sleep_long`, `write_slowly`, `allocate`, `fails` and
  `limits` are jobs for the tests of the worker: a spawned process imports them by name
  (`hydrosandbox_studio.testing:echo`). This module does not import `hydrosandbox` at its top,
  so that the worker can import it before and after its memory limit.
"""

from __future__ import annotations

import contextlib
import os
import resource
import signal
import tempfile
import time
from collections.abc import Iterator, Sequence
from pathlib import Path
from typing import Any, Protocol

Message = tuple[dict[str, Any], list[bytes]]
FINAL = ("done", "failed", "stopped")
"""The states of a job that ended."""


class Socket(Protocol):
    """The receive side of a websocket of the test client of Starlette."""

    def receive_json(self) -> Any: ...

    def receive_bytes(self) -> bytes: ...


LIMIT_S = 120.0
"""The longest time of one read of `received`, `settled` and `until_running`."""


@contextlib.contextmanager
def deadline(seconds: float, what: str) -> Iterator[None]:
    """Raise `TimeoutError` (with `what`) when the block takes more than `seconds`: a test that
    waits for a message fails with words, it does not hang. `SIGALRM` interrupts a blocking
    read of the main thread (the queue of the test client); only in the main thread."""

    def ring(signal_number: int, frame: object) -> None:
        raise TimeoutError(f"no end in {seconds:g} s: {what}")

    before = signal.signal(signal.SIGALRM, ring)
    signal.setitimer(signal.ITIMER_REAL, seconds)
    try:
        yield
    finally:
        signal.setitimer(signal.ITIMER_REAL, 0.0)
        signal.signal(signal.SIGALRM, before)


def _one(ws: Socket, got: list[Message]) -> dict[str, Any]:
    message = ws.receive_json()
    got.append((message, [ws.receive_bytes() for _ in message.get("arrays", ())]))
    return message


def received(ws: Socket, limit_s: float = LIMIT_S) -> list[Message]:
    """The messages of one open, each with its frames, until the picture is whole: `session`,
    `craft`, then, when the craft has a mesh, `scene` and one `part` for each of its parts.
    A first message that is not `session` (`refused`) ends it."""
    from hydrosandbox_studio.tree import find

    got: list[Message] = []
    with deadline(limit_s, "the picture of one open"):
        if _one(ws, got)["type"] != "session":
            return got
        craft = _one(ws, got)
        mesh = find(craft["tree"], "mesh")
        if craft["vessel"] is None or mesh is None or mesh["state"] == "error":
            return got
        for _ in _one(ws, got)["parts"]:
            _one(ws, got)
    return got


def settled(ws: Socket, before: Sequence[Message] = (),
            limit_s: float = LIMIT_S) -> list[Message]:
    """The messages after `before` (the picture of one open, from `received`, or more), until
    the work of the session ended: the last `craft` message has nothing that waits
    (`tree.waits`) and each job that it saw is in a final state.

    The session sends the effects of a job (`reference`, the final `craft`, a new picture with
    the `job` messages of the next jobs) before its final `job` message, so that point is the
    end of the work."""
    from hydrosandbox_studio.tree import waits

    got: list[Message] = list(before) if before else received(ws, limit_s)
    crafts = [message for message, _ in got if message["type"] == "craft"]
    last = crafts[-1] if crafts else None
    states = _states(got)
    with deadline(limit_s, "the end of the jobs of the session"):
        while (last is not None and waits(last)) or any(
                state not in FINAL for state in states.values()):
            message = _one(ws, got)
            if message["type"] == "job":
                states[message["id"]] = message["state"]
            elif message["type"] == "craft":
                last = message
    return got[len(before):]


def until_running(ws: Socket, limit_s: float = LIMIT_S) -> list[Message]:
    """The picture of one open, then its messages up to the first one of a running job."""
    got = received(ws, limit_s)
    with deadline(limit_s, "a running job"):
        while not (got[-1][0]["type"] == "job" and got[-1][0]["state"] == "running"):
            _one(ws, got)
    return got


def _states(got: Sequence[Message]) -> dict[int, str]:
    states: dict[int, str] = {}
    for message, _ in got:
        if message["type"] == "job":
            states[message["id"]] = message["state"]
    return states


# The steps of the tests of the worker


def echo(document: dict[str, Any]) -> dict[str, Any]:
    """The document as it came."""
    return document


def sleep_then(document: dict[str, Any]) -> dict[str, Any]:
    """Sleep `seconds`, then give `then` with the times of the start and of the end."""
    start = time.time()
    time.sleep(float(document["seconds"]))
    return {"then": document["then"], "start": start, "end": time.time()}


def sleep_long(document: dict[str, Any]) -> dict[str, Any]:
    """Sleep ten minutes: a job that runs until a stop."""
    time.sleep(600.0)
    return {}


def write_slowly(document: dict[str, Any]) -> dict[str, Any]:
    """Write the file `file` through a temporary file in its folder, slowly, and rename it at
    the end. An exception (also `SystemExit`) removes the temporary file."""
    path = Path(document["file"])
    handle, name = tempfile.mkstemp(dir=path.parent, prefix=path.name + ".", suffix=".tmp")
    try:
        with os.fdopen(handle, "wb") as out:
            for _ in range(600):
                out.write(b"x" * 1024)
                out.flush()
                time.sleep(0.05)
        os.replace(name, path)
    except BaseException:
        Path(name).unlink(missing_ok=True)
        raise
    return {"file": str(path)}


def allocate(document: dict[str, Any]) -> dict[str, Any]:
    """Allocate `bytes` bytes and give their count."""
    block = bytearray(int(document["bytes"]))
    return {"bytes": len(block)}


def fails(document: dict[str, Any]) -> dict[str, Any]:
    """Raise `InvalidDefinition` (an error of the core) with `message` and `data` (by default
    `a fault of a test` and no data)."""
    from hydrosandbox.errors import InvalidDefinition

    raise InvalidDefinition(document.get("message", "a fault of a test"),
                            data=document.get("data", {}))


def limits(document: dict[str, Any]) -> dict[str, Any]:
    """The address space limit of the process, the modules of the core that it had before the
    limit (`hydrosandbox_studio.worker.EARLY`) and its process id."""
    from hydrosandbox_studio import worker

    return {"rlimit_as": list(resource.getrlimit(resource.RLIMIT_AS)),
            "early": list(worker.EARLY), "pid": os.getpid()}
