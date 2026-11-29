"""Helpers for the tests of the server and for the record of a session (no test framework).

- `received` and `settled` read the messages of a websocket of the test client of Starlette.
- The steps `echo`, `sleep_then`, `sleep_long`, `write_slowly`, `allocate`, `fails` and
  `limits` are jobs for the tests of the worker: a spawned process imports them by name
  (`hydrosandbox_studio.testing:echo`). This module does not import `hydrosandbox` at its top,
  so that the worker can import it before and after its memory limit.
"""

from __future__ import annotations

import os
import resource
import tempfile
import time
from collections.abc import Sequence
from pathlib import Path
from typing import Any, Protocol

Message = tuple[dict[str, Any], list[bytes]]
FINAL = ("done", "failed", "stopped")
"""The states of a job that ended."""


class Socket(Protocol):
    """The receive side of a websocket of the test client of Starlette."""

    def receive_json(self) -> Any: ...

    def receive_bytes(self) -> bytes: ...


def _one(ws: Socket, got: list[Message]) -> dict[str, Any]:
    message = ws.receive_json()
    got.append((message, [ws.receive_bytes() for _ in message.get("arrays", ())]))
    return message


def received(ws: Socket) -> list[Message]:
    """The messages of one open, each with its frames, until the picture is whole: `session`,
    `craft`, then, when the craft has a mesh, `scene` and one `part` for each of its parts.
    A first message that is not `session` (`refused`) ends it."""
    got: list[Message] = []
    if _one(ws, got)["type"] != "session":
        return got
    craft = _one(ws, got)
    mesh = next(each for each in craft["tree"] if each["label"] == "Mesh")
    if craft["vessel"] is None or mesh["state"] == "error":
        return got
    for _ in _one(ws, got)["parts"]:
        _one(ws, got)
    return got


def waits(craft: dict[str, Any]) -> bool:
    """True when a `craft` message has a reference or a check that waits for a job."""
    references = next(each for each in craft["tree"] if each["label"] == "References")
    return (any(child["state"] == "waiting" for child in references["children"])
            or any(row["state"] == "waiting" for row in craft["checks"]))


def settled(ws: Socket, before: Sequence[Message] = ()) -> list[Message]:
    """The messages after `before` (the picture of one open, from `received`, or more), until
    each job of the session ended.

    When the first `craft` message has nothing that waits, no job comes: it reads no more.
    Else it reads until it saw a job and each job that it saw is in a final state. The
    session sends the effects of a job (`reference`, a new `craft`, a new picture with the
    `job` messages of the next jobs) before its final `job` message, so that point is the end
    of the work."""
    got: list[Message] = list(before) if before else received(ws)
    crafts = [message for message, _ in got if message["type"] == "craft"]
    if crafts and waits(crafts[0]):
        states = _states(got)
        while not states or any(state not in FINAL for state in states.values()):
            message = _one(ws, got)
            if message["type"] == "job":
                states[message["id"]] = message["state"]
    return got[len(before):]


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
    """Raise `InvalidDefinition` (an error of the core) with `message` and `data`."""
    from hydrosandbox.errors import InvalidDefinition

    raise InvalidDefinition(document["message"], data=document["data"])


def limits(document: dict[str, Any]) -> dict[str, Any]:
    """The address space limit of the process, the modules of the core that it had before the
    limit (`hydrosandbox_studio.worker.EARLY`) and its process id."""
    from hydrosandbox_studio import worker

    return {"rlimit_as": list(resource.getrlimit(resource.RLIMIT_AS)),
            "early": list(worker.EARLY), "pid": os.getpid()}
