"""One session of a craft file: the worker process, the watch of the files, the held messages and
the pages.

`Session.run` (the life of the app) starts the worker process (`worker.Worker`) and asks for
picture 1 (the cause `"open"`) at once. Then it polls the watched files every `watch.POLL_S`
and reads the events of the worker. The watched files are the craft file, the params file (the
path that `ready` gives, also when it does not exist) and the `path` of each outside file of
the last `craft` message. A change of a watched file asks for the next picture (the cause
`"file"`); the shown paths of the outside files that changed go into its `files`.

The session holds the last message of each type and name (the name of a `part`, a `lattice` or
a `reference`, the file of a `source`, the id of a `job`): a new page gets `session`, then the
held messages in their order (`HELD`). A `code`, `part`, `lattice`, `reference` or `source`
whose digest is equal to the digest of the held one is not sent again (a new worker process
sends each part again). A new `scene`
drops each held `part` and `lattice` that it does not name; a new `craft` drops each held
`reference` and `source` that it does not name; a `picture` with the state `loading` drops the
jobs of the older pictures. The `error` stays held until a later picture has the state
`shape`: so a page that opens after an error gets the last good picture and the error.

When the worker process ends (`ended`), the session sends the `error` (`MemoryError`,
`LoadLimit` or `WorkerEnded`; no second `MemoryError` when the worker sent one), `picture` with
the state `failed`, and each open job as `failed`. No picture starts before the next change of
a file: a load that passes a limit does not run in a loop. A stop of a job by the page (`stop`)
skips a job that waits, or ends the process of the job that runs; the next process then loads
the same files again (the cause `"stop"`) and does not run the stopped jobs.

The session imports no module of the core and no numpy: the worker makes each message.
"""

from __future__ import annotations

import contextlib
import logging
import os
import time
from collections.abc import Awaitable, Callable, Sequence
from pathlib import Path
from typing import Any

import anyio
import anyio.to_thread

from hydrosandbox_studio import watch
from hydrosandbox_studio.protocol import PROTOCOL
from hydrosandbox_studio.worker import DEFAULT_LIMIT, LOAD_LIMIT_S, Worker

LOG = logging.getLogger("hydrosandbox_studio.session")
"""The log of the server."""

Send = Callable[[dict[str, Any], list[bytes]], Awaitable[None]]
"""Send one message and its frames to one page."""
Held = tuple[dict[str, Any], list[bytes]]

HELD = ("code", "picture", "error", "craft", "tree", "params", "scene", "part", "solve",
        "lattice", "reference", "source", "results", "job")
"""The order of the held messages for a new page."""
DIGESTED = ("code", "part", "lattice", "reference", "source")
"""The types that are sent again only when their digest changed."""
NAMED = {"part": "name", "lattice": "name", "reference": "name", "source": "file", "job": "id"}
"""The field that names a held message of a type that has more than one."""
FINAL = ("done", "failed", "stopped")
"""The states of a job that ended."""
ERROR_KIND = {"memory": "MemoryError", "load limit": "LoadLimit"}
"""The kind of the `error` after the end of the worker process, by its cause (else
`WorkerEnded`)."""
STOPPED = "the job was stopped"


class Session:
    """The session of the craft file `craft_file` (module docstring). `kept`: the store folder
    (None: a store in memory). `memory_limit_bytes`, `load_limit_s` and `entry` go to the
    worker process (`worker.Worker`). `t_s` of a message counts from the creation of the
    session."""

    def __init__(self, craft_file: Path, *, kept: Path | None = None,
                 memory_limit_bytes: int = DEFAULT_LIMIT, load_limit_s: float = LOAD_LIMIT_S,
                 entry: str = "hydrosandbox_studio.maker:serve") -> None:
        self.craft_file = Path(craft_file).resolve()
        self.kept = None if kept is None else Path(kept).resolve()
        self.memory_limit_bytes = int(memory_limit_bytes)
        self.load_limit_s = float(load_limit_s)
        self.entry = entry
        self.start = time.monotonic()
        self._worker: Worker | None = None
        self._watch: watch.Watch | None = None
        self._params_file: Path | None = None
        self._unready = False
        """The worker process ended before its first `ready`."""
        self._outside: dict[Path, tuple[str, str]] = {}
        """The outside files of the last `craft` message: the shown path and the SHA-256."""
        self._watched: set[Path] = set()
        self._held: dict[tuple[str, str], Held] = {}
        self._pages: list[Send] = []
        self._lock = anyio.Lock()
        self._number = 0
        """The number of the last picture that the session asked for."""
        self._asked: dict[str, Any] = {"cause": "open", "files": []}
        self._stopped: list[str] = []
        """The names of the jobs that the page stopped."""

    @property
    def worker_pid(self) -> int | None:
        """The process id of the worker process that runs now, or None."""
        return None if self._worker is None else self._worker.pid

    async def open(self, send: Send) -> None:
        """Send `session` and the held messages to a new page, then each new message. It waits
        for the first `ready` of the worker process (the `session` message names the params
        file). A send that fails raises."""
        while self._params_file is None and not self._unready:
            await anyio.sleep(0.01)
        async with self._lock:
            await self._send(send, self._session_message(), [])
            for header, frames in self._ordered():
                await self._send(send, header, frames)
            self._pages.append(send)

    def close(self, send: Send) -> None:
        """Forget a page that closed."""
        if send in self._pages:
            self._pages.remove(send)

    def receive(self, message: dict[str, Any]) -> None:
        """A message of the page (`protocol.page_message`): `stop` of a job. A job that waits
        does not run; the process of a job that runs ends (module docstring). A job that ended
        or that the session does not hold: no change."""
        if message["type"] != "stop" or self._worker is None:
            return
        held = self._held.get(("job", str(message["job"])))
        if held is None or held[0]["state"] in FINAL:
            return
        job = held[0]
        self._stopped.append(job["name"])
        if job["state"] == "running":
            self._worker.end("stopped")
        else:
            self._worker.skip(job["id"])

    async def run(self) -> None:
        """Run the worker process, the watch and the events until the task is cancelled; then
        end the process (in a thread: the loop does not wait for it)."""
        made = Worker(self.craft_file, kept=self.kept, memory_limit_bytes=self.memory_limit_bytes,
                      load_limit_s=self.load_limit_s, entry=self.entry)
        self._worker = made
        self._watch = watch.Watch([self.craft_file])
        self._watched = {self.craft_file}
        self._ask("open")
        try:
            async with anyio.create_task_group() as group:
                group.start_soon(self._poll)
                async with contextlib.aclosing(made.events()) as events:
                    async for kind, data in events:
                        if kind == "ready":
                            self._params_file = Path(data["params_file"])
                            self._watch_files()
                        elif kind == "message":
                            await self._take(*data)
                        else:
                            await self._ended(data)
                group.cancel_scope.cancel()
        finally:
            self._worker = None
            with anyio.CancelScope(shield=True):
                await anyio.to_thread.run_sync(made.close)

    def _ask(self, cause: str, files: Sequence[str] = (), skip: Sequence[str] = ()) -> None:
        """Ask the worker process for the next picture."""
        assert self._worker is not None
        self._number += 1
        self._asked = {"cause": cause, "files": list(files)}
        self._worker.picture(self._number, cause=cause, files=list(files), skip=list(skip))

    async def _poll(self) -> None:
        """Poll the watched files; a change asks for a picture."""
        while True:
            await anyio.sleep(watch.POLL_S)
            assert self._watch is not None
            changed = self._watch.poll()
            if changed:
                self._ask("file", [self._outside[path][0] for path in changed
                                   if path in self._outside])

    def _watch_files(self) -> None:
        """Watch the craft file, the params file and the outside files of now. A new outside
        file has the SHA-256 that the worker read: a change since that read is seen."""
        assert self._watch is not None
        paths = [self.craft_file, *([] if self._params_file is None else [self._params_file]),
                 *self._outside]
        self._watch.watch(paths)
        for path in paths:
            if path not in self._watched and path in self._outside:
                self._watch.known(path, self._outside[path][1])
        self._watched = set(paths)

    async def _take(self, header: dict[str, Any], frames: list[bytes]) -> None:
        """Hold a message of the worker and send it to each page (module docstring)."""
        async with self._lock:
            if not self._hold(header, frames):
                return
            for send in list(self._pages):
                try:
                    await self._send(send, header, frames)
                except Exception:  # a page that closed: its handler forgets it too
                    LOG.warning("a message could not be sent to a page", exc_info=True)
                    self.close(send)

    def _hold(self, header: dict[str, Any], frames: list[bytes]) -> bool:
        """Keep `header` and its frames as held; False when the held message of its name has
        the same digest (it is not sent again)."""
        kind = header["type"]
        key = (kind, str(header[NAMED[kind]]) if kind in NAMED else "")
        held = self._held.get(key)
        if (kind in DIGESTED and held is not None and "digest" in header
                and held[0].get("digest") == header["digest"]):
            return False
        if kind == "picture" and header["state"] == "loading":
            self._drop(lambda other, name, message: other == "job"
                       and message["picture"] < header["picture"])
            self._stopped.clear()
        elif kind == "picture" and header["state"] == "shape":
            self._drop(lambda other, name, message: other == "error"
                       and message["picture"] < header["picture"])
        elif kind == "scene":
            parts = {part["name"] for part in header["parts"]}
            self._drop(lambda other, name, message: other in ("part", "lattice")
                       and name not in parts)
        elif kind == "craft":
            references = {thing.removeprefix("references.") for thing in header["things"]
                          if thing.startswith("references.")}
            shown = {each["shown"] for each in header["files"]}
            self._drop(lambda other, name, message: (other == "reference"
                                                     and name not in references)
                       or (other == "source" and name not in shown))
            self._outside = {Path(each["path"]): (each["shown"], each["sha256"])
                             for each in header["files"]}
            self._watch_files()
        self._held[key] = (header, frames)
        return True

    def _drop(self, dropped: Callable[[str, str, dict[str, Any]], bool]) -> None:
        for key in [key for key, (message, _) in self._held.items()
                    if dropped(key[0], key[1], message)]:
            del self._held[key]

    def _ordered(self) -> list[Held]:
        """The held messages in the order of `HELD`; the parts and the lattices in the order
        of the held scene."""
        scene = self._held.get(("scene", ""))
        place = {} if scene is None else {
            part["name"]: k for k, part in enumerate(scene[0]["parts"])}
        entries = list(enumerate(self._held.items()))

        def rank(entry: tuple[int, tuple[tuple[str, str], Held]]) -> tuple[int, int, int]:
            k, ((kind, name), _) = entry
            inside = place.get(name, len(place)) if kind in ("part", "lattice") else 0
            return (HELD.index(kind) if kind in HELD else len(HELD), inside, k)

        return [held for _, (_, held) in sorted(entries, key=rank)]

    async def _ended(self, info: dict[str, Any]) -> None:
        """The end of the worker process (module docstring)."""
        if info["cause"] == "stopped":
            stopped = list(self._stopped)
            for message in self._open_jobs():
                await self._take({**message, "state": "stopped", "message": STOPPED}, [])
            self._ask("stop", skip=stopped)
            return
        if self._params_file is None:
            self._unready = True
        held = self._held.get(("picture", ""))
        number = self._number if held is None else held[0]["picture"]
        picture = self._asked if held is None else held[0]
        kind = ERROR_KIND.get(info["cause"], "WorkerEnded")
        error = self._held.get(("error", ""))
        if not (kind == "MemoryError" and error is not None
                and error[0]["kind"] == "MemoryError" and error[0]["picture"] >= number):
            await self._take({"type": "error", "picture": number, "kind": kind,
                              "message": info["message"],
                              "file": None if kind == "WorkerEnded" else self.craft_file.name,
                              "line": None}, [])
        await self._take({"type": "picture", "picture": number, "state": "failed",
                          "cause": picture["cause"], "files": list(picture["files"])}, [])
        for message in self._open_jobs():
            await self._take({**message, "state": "failed", "message": info["message"]}, [])

    def _open_jobs(self) -> list[dict[str, Any]]:
        return [message for (kind, _), (message, _) in list(self._held.items())
                if kind == "job" and message["state"] not in FINAL]

    def _session_message(self) -> dict[str, Any]:
        folder = self.craft_file.parent
        return {"type": "session", "protocol": PROTOCOL, "file": self.craft_file.name,
                "folder": str(folder),
                "params_file": None if self._params_file is None else Path(
                    os.path.relpath(self._params_file, folder)).as_posix(),
                "kept": None if self.kept is None else str(self.kept),
                "memory_gb": self.memory_limit_bytes / 2**30, "load_limit_s": self.load_limit_s}

    async def _send(self, send: Send, header: dict[str, Any], frames: list[bytes]) -> None:
        await send({**header, "t_s": time.monotonic() - self.start}, frames)
