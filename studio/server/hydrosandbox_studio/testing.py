"""Helpers for the tests of the server and for the record of a session (no test framework).

- `SMALL` is the small craft file of the tests; `copied` copies the folder of a craft file;
  `saved` writes a file in one step (through a temporary file and a rename).
- `until` reads the messages of a websocket of the test client of Starlette until a condition,
  within a time limit (`deadline`). `during` gives the messages that come in a time.
- `serve_script` is an entry of the worker process for the tests of the worker: each picture
  command does what its cause says. `serve_slow` is the maker with a slow read of each
  reference. This module does not import `hydrosandbox` or numpy, so that the worker process
  can import it before its memory limit.
"""

from __future__ import annotations

import contextlib
import json
import os
import pickle
import resource
import shutil
import signal
import struct
import subprocess
import tempfile
import time
from collections.abc import Callable, Iterator
from multiprocessing.connection import Connection
from pathlib import Path
from typing import TYPE_CHECKING, Any, Protocol

if TYPE_CHECKING:
    from starlette.testclient import WebSocketTestSession

Message = tuple[dict[str, Any], list[bytes]]
"""A message of the server and its binary frames."""
SMALL = Path(__file__).resolve().parents[1] / "tests" / "data" / "small" / "small.py"
"""The small craft file of the tests (one of each kind of thing)."""
SLOW_S = 0.5
"""The time of each reference read of `serve_slow`: more than the time that a test takes to see
the job run and to save a file or send a stop."""


class Socket(Protocol):
    """The receive side of a websocket of the test client of Starlette."""

    def receive_json(self) -> Any: ...

    def receive_bytes(self) -> bytes: ...


def copied(craft_file: Path, to: Path) -> Path:
    """Copy the folder of `craft_file` into `to` (no `__pycache__`) and give the craft file of
    the copy."""
    folder = Path(craft_file).resolve().parent
    target = Path(to) / folder.name
    shutil.copytree(folder, target, ignore=shutil.ignore_patterns("__pycache__"))
    return target / Path(craft_file).name


def saved(path: Path, text: str) -> None:
    """Write `text` into `path` in one step: a reader sees the old bytes or the new bytes."""
    handle, name = tempfile.mkstemp(dir=Path(path).parent, prefix=Path(path).name + ".",
                                    suffix=".tmp")
    with os.fdopen(handle, "w") as out:
        out.write(text)
    os.replace(name, path)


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


def until(ws: Socket, done: Callable[[dict[str, Any]], bool],
          limit_s: float = 20.0) -> list[Message]:
    """The messages of `ws`, each with its frames, up to the first message for which `done`
    is true (it is the last of the list)."""
    got: list[Message] = []
    with deadline(limit_s, "the message that the test waits for"):
        while True:
            message = ws.receive_json()
            got.append((message, [ws.receive_bytes() for _ in message.get("arrays", ())]))
            if done(message):
                return got


def during(ws: WebSocketTestSession, seconds: float) -> list[Message]:
    """The messages of `ws`, each with its frames, that come in the next `seconds`. No message
    is lost: the messages that come later stay for the next read."""
    time.sleep(seconds)
    raw: list[Any] = []

    def take() -> None:
        with contextlib.suppress(Exception):  # anyio.WouldBlock: no more messages now
            while True:  # the stream of the test client (a private name of Starlette)
                raw.append(ws._send_rx.receive_nowait())

    ws.portal.call(take)
    got: list[Message] = []
    frames = iter(raw)
    for each in frames:
        message = json.loads(each["text"])
        arrays = message.get("arrays", ())
        found = [item["bytes"] for _, item in zip(arrays, frames, strict=False)]
        found += [ws.receive_bytes() for _ in range(len(arrays) - len(found))]
        got.append((message, found))
    return got


# The entry of the tests of the worker process


def serve_script(connection: Connection, craft_file: str, kept: str | None, limit: int,
                 parent: int) -> None:
    """An entry of the worker process. It answers `ready` with the params file beside
    `craft_file`. For each picture command it sends `picture` (`loading`) first, as the maker
    does, then it does what the cause of the command says:

    - `echo`: one message `echo` with the options of the command, with the frames `b"one"` and
      `b"two"`;
    - `limits`: one message `limits` with the address space limit, the modules of the core
      that were there before the limit (`hydrosandbox_studio.worker.EARLY`) and the process id;
    - `allocate`: allocate the bytes of the first entry of `files`;
    - `loading`: sleep ten minutes;
    - `write`: write the file of the first entry of `files` through a temporary file in its
      folder, slowly, and rename it at the end (an exception removes the temporary file);
    - `deaf`: ignore `SIGTERM` and sleep ten minutes;
    - `kill`: kill the process with `SIGKILL`;
    - `child`: start a child process that sleeps ten minutes, send its id in the message
      `child`, and sleep ten minutes;
    - `slow`: send one message `slow` in two writes 0.5 s apart (a large message that comes
      slowly through the pipe)."""
    from hydrosandbox_studio import worker

    if not worker.begin(limit, parent):
        return
    path = Path(craft_file)
    connection.send(("ready", {"params_file": str(path.with_name(f"{path.stem}.params.json"))}))
    while True:
        try:
            command = connection.recv()
        except EOFError:
            return
        if command[0] == "kept_absent":
            connection.send(("message", {"type": "kept_absent"}, []))
        if command[0] != "picture":
            continue
        _, number, options = command
        cause, files = options["cause"], options["files"]
        connection.send(("message", {"type": "picture", "picture": number, "state": "loading",
                                     "cause": cause, "files": files}, []))
        if cause == "echo":
            connection.send(("message", {"type": "echo", "picture": number, **options},
                             [b"one", b"two"]))
        elif cause == "limits":
            connection.send(("message", {"type": "limits",
                                         "rlimit_as": list(resource.getrlimit(
                                             resource.RLIMIT_AS)),
                                         "early": list(worker.EARLY), "pid": os.getpid()}, []))
        elif cause == "allocate":
            block = bytearray(int(files[0]))
            connection.send(("message", {"type": "allocated", "bytes": len(block)}, []))
        elif cause == "loading":
            time.sleep(600.0)
        elif cause == "write":
            _write_slowly(Path(files[0]))
        elif cause == "deaf":
            signal.signal(signal.SIGTERM, signal.SIG_IGN)
            connection.send(("message", {"type": "deaf"}, []))
            time.sleep(600.0)
        elif cause == "kill":
            os.kill(os.getpid(), signal.SIGKILL)
        elif cause == "child":
            child = subprocess.Popen(["sleep", "600"])
            connection.send(("message", {"type": "child", "pid": child.pid}, []))
            time.sleep(600.0)
        elif cause == "slow":
            data = pickle.dumps(("message", {"type": "slow"}, []))
            os.write(connection.fileno(), struct.pack("!i", len(data)) + data[:8])
            time.sleep(0.5)
            os.write(connection.fileno(), data[8:])


def serve_shape_flags(connection: Connection, craft_file: str, kept: str | None, limit: int,
                      parent: int) -> None:
    """The entry of the worker process (`maker.serve`) with flag files beside the craft file:
    the drawn surface fails while a file `shape.fault` is there, and takes 1 s more while a
    file `shape.slow` is there. While a file `wing.step` is there, the part `wing` is a solid
    part of that file (one more entry of `hs.outside_files`, with the SHA-256 of its bytes): it
    has a cut job, and the drawn surface waits while a file `cut.slow` is there (a long cut
    that a test can stop)."""
    from hydrosandbox_studio import maker, worker

    if not worker.begin(limit, parent):
        return
    import hashlib

    import hydrosandbox as hs

    real, outside = hs.export.shape_scene, hs.outside_files
    fault = Path(craft_file).with_name("shape.fault")
    slow = Path(craft_file).with_name("shape.slow")
    step = Path(craft_file).with_name("wing.step")
    cut = Path(craft_file).with_name("cut.slow")

    def shape_scene(*args: Any, **options: Any) -> Any:
        if fault.exists():
            raise hs.InvalidDefinition("a test fault of the drawn surface")
        if slow.exists():
            time.sleep(1.0)
        while cut.exists():
            time.sleep(0.02)
        return real(*args, **options)

    def outside_files(craft: Any) -> tuple[Any, ...]:
        found = outside(craft)
        if not step.exists():
            return found
        digest = hashlib.sha256(step.read_bytes()).hexdigest()
        return (*found, hs.OutsideFile(step.resolve(), digest, "solid_file", ("wing",), ()))

    hs.export.shape_scene = shape_scene
    hs.outside_files = outside_files
    maker.serve(connection, craft_file, kept, limit, parent)


def serve_slow(connection: Connection, craft_file: str, kept: str | None, limit: int,
               parent: int) -> None:
    """The entry of the worker process (`maker.serve`) with a read of each reference that
    sleeps `SLOW_S` first (a long job that a test can stop or save during)."""
    from hydrosandbox_studio import maker, worker

    if not worker.begin(limit, parent):
        return
    import hydrosandbox as hs

    real = hs.reference.read

    def read(*args: Any, **options: Any) -> Any:
        time.sleep(SLOW_S)
        return real(*args, **options)

    hs.reference.read = read
    maker.serve(connection, craft_file, kept, limit, parent)


def late_script(connection: Connection, craft_file: str, kept: str | None, limit: int,
                parent: int) -> None:
    """The entry of the worker process (`maker.serve`), ready 0.6 s late."""
    from hydrosandbox_studio import maker

    time.sleep(0.6)
    maker.serve(connection, craft_file, kept, limit, parent)


def hang_script(connection: Connection, craft_file: str, kept: str | None, limit: int,
                parent: int) -> None:
    """An entry of the worker process that is never ready."""
    time.sleep(600.0)


def fail_script(connection: Connection, craft_file: str, kept: str | None, limit: int,
                parent: int) -> None:
    """An entry of the worker process that fails before it is ready."""
    raise RuntimeError("a fault of the entry before ready")


def _write_slowly(path: Path) -> None:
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
