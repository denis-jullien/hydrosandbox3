"""One session of a top file: the files, the load, the generation, the picture, the jobs, and
what was sent on each connection.

`Session.open(send)` sends `session`, then the picture of the last load: `craft`, and when the
craft has a mesh `scene` and one `part` for each part; then each `reference` already read and
the current state of each job. The first open loads the craft (in a thread, under a generation
number); a later open (a reload of the page, a second tab) gets the same picture and the jobs
do not run again. For each connection the session keeps the hash of each part that it sent
there, and sends a `part` only when its hash changed.

The load uses `costly="kept"`: no costly step runs in the server. The costly steps are jobs of
the worker process (`hydrosandbox_studio.worker`), which `Session.run` drives (the lifespan of
the app; with no `run`, no job runs). After the first picture: one `reference` job for each
reference of the craft (in the order of the file), then one `measure` job for each measure
that waits (one for the two copies of a mirrored piece: they share one key). A `reference` job
that is done gives a `reference` message from the store; the tree of the next `craft` message
has its state and its count of groups. When the last `measure` job is done, the session puts
the measures in (`hs.craft.measure`), makes the mesh report again and sends a new `craft`
message (no part is sent again). A load that needs a kept cut (`NeedsKept`) gives a `craft`
message with `vessel: null` and one check that waits, then one `load` job, then the new
picture and its jobs. Each change of a job sends `job` to every connection. The effects of a
job (`reference`, `craft`, a new picture and the next jobs) come before its final `job`
message.

The load and the messages of the picture are in `hydrosandbox_studio.picture`; the jobs of a
picture and the use of their results in `hydrosandbox_studio.jobs`. This module holds the
state: the picture, the connections, the jobs.
"""

from __future__ import annotations

import contextlib
import logging
import time
from collections.abc import Awaitable, Callable
from dataclasses import replace
from pathlib import Path
from typing import Any

import anyio
import anyio.to_thread

import hydrosandbox as hs
from hydrosandbox.craft.output import kept_folder
from hydrosandbox_studio import worker
from hydrosandbox_studio.jobs import Job, kept_reference, measured, planned
from hydrosandbox_studio.picture import (
    FAULT,
    Picture,
    internal,
    load_picture,
    session_message,
)
from hydrosandbox_studio.scene import reference_error
from hydrosandbox_studio.tree import with_references

LOG = logging.getLogger("hydrosandbox_studio")
"""The log of the server (the logger of `hydrosandbox_studio.picture`)."""

Send = Callable[[dict[str, Any], list[bytes]], Awaitable[None]]
"""Send one message and its frames on one connection."""

STEPS: dict[str, str] = dict(worker.STEPS)
"""The steps of the jobs of a session, by kind (a test can replace one)."""
STOPPED = "the job was stopped"


class Session:
    """The session of the top file `top`. `kept` is the folder of the kept results (None:
    `build/<stem>/kept/` beside the top file, `kept_folder`, made at the first load). `texts`
    maps a file to an unsaved text that the load takes in place of the file (empty for now).
    `t_s` of a message counts from the creation of the session."""

    def __init__(self, top: Path, kept: Path | None = None) -> None:
        self.top = Path(top).resolve()
        self.kept = kept
        self.texts: dict[Path, str] = {}
        self.start = time.monotonic()
        self._generation = 0
        self._picture: Picture | None = None
        self._lock = anyio.Lock()
        self._sending = anyio.Lock()
        self._sent: dict[Send, dict[str, str]] = {}
        self._worker: worker.Worker | None = None
        self._started = 0
        self._jobs: dict[int, Job] = {}
        self._references: dict[str, tuple[dict[str, Any], list[bytes]]] = {}
        self._read: dict[str, tuple[str, int | None]] = {}

    async def open(self, send: Send) -> None:
        """Send `session`, the picture, the references read and the jobs on a new connection.
        Raises `NotReadable` when the `session` message cannot be made: a file of the craft
        cannot be read (the connection gets `refused`, the first answer). A file that goes
        away after `session` is an error of the `craft` message (`load_picture`)."""
        message = await anyio.to_thread.run_sync(session_message, self.top)
        await self._send(send, message, [])
        await self._current()
        async with self._sending:
            sent: dict[str, str] = {}
            assert self._picture is not None
            await self._send_picture(send, self._picture, sent)
            for header, frames in self._references.values():
                await self._send(send, header, frames)
            for job in self._jobs.values():
                await self._send(send, job.message, [])
            self._sent[send] = sent
            await self._submit()

    def close(self, send: Send) -> None:
        """Forget a connection that closed."""
        self._sent.pop(send, None)

    def stop(self, job: int) -> None:
        """Stop the job `job` of this session (a job that ended or that is not known: no
        change)."""
        if self._worker is not None and job in self._jobs:
            self._worker.stop(job)

    async def run(self) -> None:
        """Run the jobs of the session in a worker process until the task is cancelled; then
        end the process."""
        made = worker.Worker(STEPS)
        self._worker = made
        try:
            async with self._sending:
                await self._submit()
            async with contextlib.aclosing(made.results()) as results:
                async for job, state, document in results:
                    await self._ended(job, state, document)
        finally:
            self._worker = None
            made.close()

    async def _current(self) -> None:
        async with self._lock:
            if self._picture is None:
                self._generation += 1
                self._picture = await anyio.to_thread.run_sync(
                    load_picture, self.top, dict(self.texts), self.kept, self._generation)

    async def _send(self, send: Send, message: dict[str, Any], frames: list[bytes]) -> None:
        await send({**message, "t_s": time.monotonic() - self.start}, frames)

    async def _send_picture(self, send: Send, picture: Picture, sent: dict[str, str]) -> None:
        await self._send(send, picture.craft, [])
        if picture.scene is None:
            return
        await self._send(send, picture.scene, [])
        for header, frames in picture.parts:
            if sent.get(header["name"]) != header["hash"]:
                await self._send(send, header, frames)
                sent[header["name"]] = header["hash"]

    async def _each(self, action: Callable[[Send, dict[str, str]], Awaitable[None]]) -> None:
        """Do `action` on each open connection; a connection that fails is forgotten."""
        for send, sent in list(self._sent.items()):
            try:
                await action(send, sent)
            except Exception:  # a closed connection: its handler forgets it too
                LOG.warning("a message could not be sent on a connection", exc_info=True)
                self._sent.pop(send, None)

    async def _broadcast(self, message: dict[str, Any], frames: list[bytes]) -> None:
        await self._each(lambda send, _: self._send(send, message, frames))

    def _folder(self) -> Path:
        return kept_folder(self.top) if self.kept is None else self.kept

    async def _submit(self) -> None:
        """Submit the jobs of the current picture, one time for each generation (the lock
        `_sending` is held)."""
        picture = self._picture
        if self._worker is None or picture is None or self._started >= picture.generation:
            return
        self._started = picture.generation
        base = {"top": str(self.top), "texts": {str(k): v for k, v in self.texts.items()},
                "folder": str(self._folder())}
        for each in planned(picture, base):
            job = self._worker.submit(each.kind, each.document)
            self._jobs[job] = Job(each.kind, each.what, {
                "type": "job", "id": job, "name": each.name, "state": "waiting",
                "fraction": None, "message": None})
            await self._broadcast(self._jobs[job].message, [])
        await self._running()

    async def _running(self) -> None:
        """Send `running` for the job that the worker runs now, one time."""
        job = None if self._worker is None else self._jobs.get(self._worker.running or 0)
        if job is not None and job.message["state"] == "waiting":
            job.message = {**job.message, "state": "running"}
            await self._broadcast(job.message, [])

    async def _ended(self, number: int, state: str, document: Any) -> None:
        job = self._jobs.get(number)
        if job is None:
            return
        message = (str(document.get("message")) if state == "failed"
                   else STOPPED if state == "stopped" else None)
        async with self._sending:
            if job.kind == "reference":
                await self._reference_ended(job.what, state, document)
            elif job.kind == "measure" and state == "done":
                failure = await self._measure_ended(job)
                if failure is not None:
                    state, message = "failed", failure
            elif job.kind == "load" and state == "done":
                await self._load_ended()
            job.message = {**job.message, "state": state, "message": message}
            await self._broadcast(job.message, [])
            await self._running()

    async def _reference_ended(self, name: str, state: str, document: Any) -> None:
        picture = self._picture
        assert picture is not None and picture.built is not None
        spec = next(spec for spec in picture.built.references if spec.name == name)
        if state == "stopped":
            self._read[name] = ("missing", None)
        else:
            header, frames = (await anyio.to_thread.run_sync(
                kept_reference, spec, document["key"], self._folder(), self.top.parent)
                if state == "done" else (reference_error(spec, document, self.top.parent), []))
            self._read[name] = (("error", None) if "error" in header
                                else ("good", len(header["groups"])))
            self._references[name] = (header, frames)
            await self._broadcast(header, frames)
        self._picture = replace(picture, craft={
            **picture.craft, "tree": with_references(picture.craft["tree"], self._read)})

    async def _measure_ended(self, job: Job) -> str | None:
        """After the last `measure` job: the measured craft and its `craft` message. The
        message of a failure, else None."""
        others = [each for each in self._jobs.values() if each.kind == "measure"
                  and each is not job]
        if any(each.message["state"] != "done" for each in others):
            return None
        picture = self._picture
        assert picture is not None and picture.built is not None
        try:
            built, message = await anyio.to_thread.run_sync(
                measured, picture.built, picture.generation, self._folder())
        except hs.HsError as error:
            return error.message
        except Exception as error:
            LOG.exception(FAULT)
            return internal(error).message
        message = {**message, "tree": with_references(message["tree"], self._read)}
        self._picture = replace(picture, craft=message, built=built)
        await self._broadcast(message, [])
        return None

    async def _load_ended(self) -> None:
        """After the `load` job: the new picture on each connection, then its jobs."""
        self._generation += 1
        picture = await anyio.to_thread.run_sync(
            load_picture, self.top, dict(self.texts), self.kept, self._generation)
        self._picture = picture
        self._references.clear()
        self._read.clear()
        await self._each(lambda send, sent: self._send_picture(send, picture, sent))
        if picture.needs is None:  # a cut that is still not kept does not run again
            await self._submit()
