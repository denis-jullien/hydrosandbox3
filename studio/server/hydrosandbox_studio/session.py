"""One session of a top file: the files, the load, the generation, the picture, the jobs, and
what was sent on each connection.

`Session.open(send)` reads the files of the craft and sends `session`, then the picture of the
last load: `craft`, and when the craft has a mesh `scene` and one `part` for each part; then
each `reference` already read and the current state of each job. The first open loads the
craft (in a thread, under a generation number). A later open (a reload of the page, a second
tab) with the same files gets the same picture, and the jobs do not run again. A later open
whose files differ from those of the last load (an edit in an editor) loads again under a new
generation: the jobs of the old picture stop, and each open connection gets the new `session`
message and the new picture. The load reads the texts of the `session` message (`texts`), so
that the text and the picture of one generation always agree. For each connection the
session keeps the hash of each part that it sent there, and sends a `part` only when its hash
changed.

The load uses `costly="kept"`: no costly step runs in the server. The costly steps are jobs of
the worker process (`hydrosandbox_studio.worker`), which `Session.run` drives (the lifespan of
the app; with no `run`, no job runs). After the first picture: one `reference` job for each
reference of the craft (in the order of the file), then one `measure` job for each measure
that waits (one for the two copies of a mirrored piece: they share one key). A `reference` job
that is done gives a `reference` message from the store, with the marks of its row and of
References (`marks`); the tree of the next `craft` message has its state, its count of groups
and its marks. When the last `measure` job is done, the session puts
the measures in (`hs.craft.measure`), makes the mesh report again and sends a new `craft`
message (no part is sent again). A load that needs a kept cut (`NeedsKept`) gives a `craft`
message with `vessel: null` and one check that waits, then one `load` job, then the new
picture and its jobs. Each change of a job sends `job` to every connection. The effects of a
job (`reference`, `craft`, a new picture and the next jobs) come before its final `job`
message. A job of an older generation has no effect.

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
from hydrosandbox_studio.jobs import (
    Job,
    Outcome,
    final_craft,
    kept_message,
    kept_reference,
    measured,
    planned,
)
from hydrosandbox_studio.picture import (
    Picture,
    internal,
    load_picture,
    session_message,
)
from hydrosandbox_studio.scene import reference_error
from hydrosandbox_studio.tree import reference_marks, waits, with_references

LOG = logging.getLogger("hydrosandbox_studio")
"""The log of the server (the logger of `hydrosandbox_studio.picture`)."""

Send = Callable[[dict[str, Any], list[bytes]], Awaitable[None]]
"""Send one message and its frames on one connection."""

STEPS: dict[str, str] = dict(worker.STEPS)
"""The steps of the jobs of a session, by kind (a test can replace one)."""
STOPPED = "the job was stopped"
STALE = "stopped: the files changed and the craft was loaded again"
"""The message of a job of an older picture that the session stopped."""
FINAL = ("done", "failed", "stopped")
"""The states of a job that ended."""
JOB_FAULT = "a fault of the studio after a job"


class Session:
    """The session of the top file `top`. `kept` is the folder of the kept results (None:
    `build/<stem>/kept/` beside the top file, `kept_folder`, made at the first load).
    `memory_limit_bytes` is the memory limit of the worker process (`worker.Worker`). `t_s` of
    a message counts from the creation of the session."""

    def __init__(self, top: Path, kept: Path | None = None,
                 memory_limit_bytes: int = worker.DEFAULT_LIMIT) -> None:
        self.top = Path(top).resolve()
        self.kept = kept
        self.memory_limit_bytes = memory_limit_bytes
        self._files: list[dict[str, str]] | None = None
        """The files of the `session` message of the last load."""
        self._texts: dict[Path, str] = {}
        """The texts of the last load, by path: the load and its jobs read them."""
        self.start = time.monotonic()
        self._generation = 0
        self._picture: Picture | None = None
        self._lock = anyio.Lock()
        self._sending = anyio.Lock()
        self._sent: dict[Send, dict[str, str]] = {}
        self._worker: worker.Worker | None = None
        self._started = 0
        self._planned: list[int] = []
        self._first: dict[int, dict[str, Any]] = {}
        """The first `craft` message of each generation, as it was sent."""
        self._finished: set[int] = set()
        self._jobs: dict[int, Job] = {}
        self._references: dict[str, tuple[dict[str, Any], list[bytes]]] = {}
        self._read: dict[str, tuple[str, int | None]] = {}

    async def open(self, send: Send) -> None:
        """Send `session`, the picture, the references read and the jobs on a new connection.
        When the files differ from those of the last load, load again first (`_load`).
        Raises `NotReadable` when the `session` message cannot be made: a file of the craft
        cannot be read (the connection gets `refused`, the first answer). A send on this
        connection that fails raises; the jobs of a new picture are submitted all the same, so
        that no job of an older picture can end the new one (`_finish`)."""
        async with self._lock:  # one open at a time: its text and its picture agree
            message = await anyio.to_thread.run_sync(session_message, self.top)
            await self._send(send, message, [])
            async with self._sending:
                try:
                    if self._picture is None or message["files"] != self._files:
                        await self._load(message)
                    sent: dict[str, str] = {}
                    assert self._picture is not None
                    await self._send_picture(send, self._picture, sent)
                    for header, frames in self._references.values():
                        await self._send(send, header, frames)
                    for job in self._jobs.values():
                        await self._send(send, job.message, [])
                    self._sent[send] = sent
                finally:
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
        made = worker.Worker(STEPS, self.memory_limit_bytes)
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

    async def _load(self, message: dict[str, Any]) -> None:
        """Load the texts of the `session` message `message` under a new generation (the
        locks `_lock` and `_sending` are held). After an older picture: stop its jobs, forget
        its references, and send `message` and the new picture to each open connection."""
        folder = self.top.parent
        self._files = message["files"]
        self._texts = {folder / each["path"]: each["text"] for each in message["files"]}
        self._generation += 1
        old = self._picture
        picture = self._picture = await anyio.to_thread.run_sync(
            load_picture, self.top, dict(self._texts), self.kept, self._generation)
        self._first[picture.generation] = picture.craft
        if old is None:
            return
        self._references.clear()
        self._read.clear()
        for number, job in self._jobs.items():
            if job.message["state"] not in FINAL and self._worker is not None:
                self._worker.stop(number)

        async def again(send: Send, sent: dict[str, str]) -> None:
            await self._send(send, message, [])
            await self._send_picture(send, picture, sent)
        await self._each(again)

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
        `_sending` is held). A reference that the store has already is sent at once, with no
        job. Then, when no job of the picture runs or waits, its final `craft` message."""
        picture = self._picture
        if self._worker is None or picture is None or self._started >= picture.generation:
            return
        self._started = picture.generation
        self._planned = []
        folder = self._folder()
        base = {"top": str(self.top), "texts": {str(k): v for k, v in self._texts.items()},
                "folder": str(folder)}
        specs = {} if picture.built is None else {s.name: s for s in picture.built.references}
        for each in planned(picture, base):
            if each.kind == "reference":
                found = await anyio.to_thread.run_sync(
                    kept_message, specs[each.what], each.document["budget"], folder,
                    self.top.parent)
                if found is not None:
                    await self._reference_sent(each.what, *found)
                    continue
            job = self._worker.submit(each.kind, each.document)
            self._planned.append(job)
            self._jobs[job] = Job(each.kind, each.what, picture.generation, {
                "type": "job", "id": job, "name": each.name,
                "thing": each.things[0] if each.things else None, "things": list(each.things),
                "state": "waiting", "fraction": None, "message": None})
            await self._broadcast(self._jobs[job].message, [])
        await self._running()
        await self._finish()

    async def _running(self) -> None:
        """Send `running` for the job that the worker runs now, one time."""
        job = None if self._worker is None else self._jobs.get(self._worker.running or 0)
        if job is not None and job.message["state"] == "waiting":
            job.message = {**job.message, "state": "running"}
            await self._broadcast(job.message, [])

    async def _ended(self, number: int, state: str, document: Any) -> None:
        """The end of a job: its effects, the final `craft` message when it was the last job
        of its picture, then its final `job` message. A fault of the studio in the effects
        makes the job `failed` with its message; the other jobs go on. A job of an older
        picture has no effect."""
        job = self._jobs.get(number)
        if job is None:
            return
        message = (str(document.get("message")) if state == "failed"
                   else STOPPED if state == "stopped" else None)
        async with self._sending:
            current = self._picture is not None and job.generation == self._picture.generation
            if not current and state == "stopped":
                message = STALE
            try:
                if current and job.kind == "reference":
                    await self._reference_ended(job.what, state, document)
                elif current and job.kind == "load" and state == "done":
                    await self._load_ended()
            except Exception as error:
                LOG.exception(JOB_FAULT)
                state, message = "failed", internal(error).message
                if job.kind == "reference":
                    await self._reference_fault(job.what, message)
            job.message = {**job.message, "state": state, "message": message}
            try:
                await self._finish()
            except Exception:
                LOG.exception(JOB_FAULT)
            await self._broadcast(job.message, [])
            await self._running()

    async def _reference_ended(self, name: str, state: str, document: Any) -> None:
        picture = self._picture
        assert picture is not None and picture.built is not None
        spec = next(spec for spec in picture.built.references if spec.name == name)
        folder = self.top.parent
        if state == "done":
            header, frames = await anyio.to_thread.run_sync(
                kept_reference, spec, document["key"], self._folder(), folder)
        elif state == "stopped":
            header, frames = reference_error(spec, {"kind": "Stopped", "message":
                                                    "the reading of the reference was stopped"},
                                             folder), []
        else:
            header, frames = reference_error(spec, document, folder), []
        await self._reference_sent(name, header, frames,
                                   "missing" if state == "stopped" else "error")

    async def _reference_fault(self, name: str, message: str) -> None:
        """The `reference` error of a fault of the studio after a reference job."""
        self._read[name] = ("error", None)
        try:
            picture = self._picture
            assert picture is not None and picture.built is not None
            spec = next(spec for spec in picture.built.references if spec.name == name)
            await self._reference_sent(name, reference_error(
                spec, {"kind": "InternalError", "message": message}, self.top.parent), [])
        except Exception:
            LOG.exception(JOB_FAULT)

    async def _reference_sent(self, name: str, header: dict[str, Any], frames: list[bytes],
                              bad: str = "error") -> None:
        """Send a `reference` message, keep it for a later connection, and keep the state of
        its node (`good` with the count of groups, else `bad`) in the kept `craft` message. The
        message has `marks`: the marks of its row and of References in that tree (the page
        does not make marks)."""
        self._read[name] = (bad, None) if "error" in header else ("good", len(header["groups"]))
        picture = self._picture
        assert picture is not None
        nodes = with_references(picture.craft["tree"], self._read)
        self._picture = replace(picture, craft={**picture.craft, "tree": nodes})
        header = {**header, "marks": reference_marks(nodes, name)}
        self._references[name] = (header, frames)
        await self._broadcast(header, frames)

    async def _finish(self) -> None:
        """When no job of the current picture waits or runs and its first `craft` message
        waited: the final `craft` message, one time. All measures done: the measured craft
        (`measured`); else each row and node final (`final_craft`), with no measure in the
        server."""
        picture = self._picture
        jobs = [self._jobs[number] for number in self._planned]
        if (picture is None or picture.generation in self._finished
                or not waits(self._first[picture.generation])
                or any(job.message["state"] not in FINAL for job in jobs)):
            return
        self._finished.add(picture.generation)
        built = picture.built
        waiting = () if built is None else built.waiting
        measures = [job for job in jobs if job.kind == "measure"]
        message, failure = None, None
        if built is not None and waiting and all(job.message["state"] == "done"
                                                 for job in measures):
            try:
                built, message = await anyio.to_thread.run_sync(
                    measured, built, picture.generation, self._folder())
            except hs.HsError as error:
                failure = error.message
            except Exception as error:
                LOG.exception(JOB_FAULT)
                failure = internal(error).message
        if message is None:
            message = final_craft(picture.craft, waiting, [
                Outcome(job.kind, job.what, job.message["state"], job.message["message"])
                for job in jobs], failure)
        message = {**message, "tree": with_references(message["tree"], self._read)}
        self._picture = replace(picture, craft=message, built=built)
        await self._broadcast(message, [])

    async def _load_ended(self) -> None:
        """After the `load` job: the new picture of the same texts on each connection, then
        its jobs. When the cut is still not kept, the new picture waits for a cut again and
        gets no job: `_finish` gives its row an error. (A later open of a page then submits a
        `load` job again: `_submit` runs one time for each generation.)"""
        self._generation += 1
        picture = await anyio.to_thread.run_sync(
            load_picture, self.top, dict(self._texts), self.kept, self._generation)
        self._picture = picture
        self._first[picture.generation] = picture.craft
        self._references.clear()
        self._read.clear()
        await self._each(lambda send, sent: self._send_picture(send, picture, sent))
        if picture.needs is None:
            await self._submit()
