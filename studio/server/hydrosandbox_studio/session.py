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

The load does not raise: a fault of the studio is an `InternalError` in the `craft` message,
and its traceback is in the log.
"""

from __future__ import annotations

import contextlib
import json
import logging
import os
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, replace
from pathlib import Path
from types import MappingProxyType
from typing import Any

import anyio
import anyio.to_thread

import hydrosandbox as hs
from hydrosandbox.craft.files import Description
from hydrosandbox.craft.output import kept_folder
from hydrosandbox.craft.result import made_by, read_placed
from hydrosandbox.reference import reader
from hydrosandbox_studio import worker
from hydrosandbox_studio.craft import Names, names_of
from hydrosandbox_studio.messages import craft_message
from hydrosandbox_studio.protocol import PROTOCOL
from hydrosandbox_studio.scene import (
    part_message,
    reference_error,
    reference_message,
    scene_message,
)
from hydrosandbox_studio.tree import with_references

LOG = logging.getLogger("hydrosandbox_studio")
"""The log of the server. A fault of the studio goes here with its traceback."""
FAULT = "a fault of the studio in the load of the picture"

Send = Callable[[dict[str, Any], list[bytes]], Awaitable[None]]
"""Send one message and its frames on one connection."""

KINDS = {".yaml": "yaml", ".yml": "yaml", ".csv": "csv"}
"""The kind of a file of the session, by its suffix. The session sends only these files."""

STEPS: dict[str, str] = dict(worker.STEPS)
"""The steps of the jobs of a session, by kind (a test can replace one)."""
STOPPED = "the job was stopped"


class NotReadable(Exception):
    """A file of the session cannot be read. The text of the error names the file."""


@dataclass(frozen=True)
class Picture:
    """The messages of one load: `craft`, and `scene` with the `part` messages (each with its
    frames) when the craft has a mesh. With no `t_s`. `built` is the craft of the load (it is
    not sent); `needs` the `NeedsKept` error of a load that waits for a kept cut."""

    generation: int
    craft: dict[str, Any]
    scene: dict[str, Any] | None
    parts: tuple[tuple[dict[str, Any], list[bytes]], ...]
    built: hs.craft.Craft | None = None
    needs: hs.NeedsKept | None = None


@dataclass
class Job:
    """A job of the session: its kind, what it works on (the name of a reference, the key of a
    measure) and its last `job` message (no `t_s`)."""

    kind: str
    what: str
    message: dict[str, Any]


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
        listed: list[tuple[str, str, str, dict[str, Any]]] = []
        if picture.needs is not None:
            listed.append(("load", "", "build the CAD parts", base))
        built = picture.built
        for spec in () if built is None else built.references:
            listed.append(("reference", spec.name, f"read the reference {spec.name}",
                           {**base, "name": spec.name, "budget": reader.BUDGET}))
        measures: dict[str, list[str]] = {}
        for waiting in () if built is None else built.waiting:
            if waiting.key not in measures:
                listed.append(("measure", waiting.key, "", {
                    "kind": waiting.kind, "key": waiting.key, "folder": base["folder"],
                    "job": json.loads(json.dumps(dict(waiting.job)))}))
            measures.setdefault(waiting.key, []).append(waiting.part)
        for kind, what, name, document in listed:
            if kind == "measure":
                parts = measures[what]
                name = (f"measure {' and '.join(parts)} against "
                        f"{'its' if len(parts) == 1 else 'their'} source")
            job = self._worker.submit(kind, document)
            self._jobs[job] = Job(kind, what, {"type": "job", "id": job, "name": name,
                                               "state": "waiting", "fraction": None,
                                               "message": None})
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


def kept_reference(spec: hs.reference.ReferenceSpec, key: str, kept: Path,
                   folder: Path) -> tuple[dict[str, Any], list[bytes]]:
    """The `reference` message of the reference that a job put in the store of `kept` under
    `key` (a `get`, no read of the file)."""
    found = hs.store.Store(kept).get(reader.KIND, key)
    if found is None:
        return reference_error(spec, {"kind": "InternalError", "message": "the store has no "
                                      "result of the job of this reference"}, folder), []
    made = reader._reference(spec.name, found.arrays, found.record, key)  # pyright: ignore[reportPrivateUsage]
    return reference_message(spec, made, folder)


def measured(craft: hs.craft.Craft, generation: int,
             kept: Path) -> tuple[hs.craft.Craft, dict[str, Any]]:
    """The craft with its measures (`hs.craft.measure`, from the store of `kept`) and its
    `craft` message with the mesh report of the measured craft."""
    done = hs.craft.measure(craft, hs.store.Store(kept))
    plan = hs.export.display_plan(done.vessel) if done.plan is None else done.plan
    report = hs.mesh_unchecked(done.vessel, plan, import_report=done.import_report).report
    return done, craft_message(generation, done.text, done, report, old=False)



class InternalError(hs.HsError):
    """A fault of the studio, not of the craft: an exception that is not an `HsError` in the
    load, the mesh, the scene or the messages. Its message names the type and the text of the
    exception; the traceback goes to the log of the server (stderr), not to the page."""


def internal(error: Exception) -> InternalError:
    """The `InternalError` of `error`. The caller puts the traceback in the log first."""
    return InternalError(f"a fault of the studio, not of the craft: {type(error).__name__}: "
                         f"{error}. The log of the server has the details.")


def load_picture(top: Path, texts: dict[Path, str], kept: Path | None,
                 generation: int) -> Picture:
    """Load the craft of `top` with the store of `kept` (`costly="kept"`), make its mesh (the
    display plan with no `mesh` key; a mesh that fails a gate is shown all the same) and its
    scene, and give the messages. A text with errors gives `craft` alone.

    It does not raise. A top file that cannot be read gives `craft` with that error. An
    exception that is not an `HsError` is an `InternalError`: in the mesh, the scene or the
    parts, `craft` keeps the vessel and the tree and Mesh has the error; before (no craft) or
    in the messages, `craft` has `vessel: null`, Mesh and Checks are `missing`. No `scene`
    then. The picture is kept for the generation: a new open does not load again."""
    try:
        return _picture(top, texts, kept, generation)
    except Exception as error:  # a fault in the messages: a picture with the fault only
        LOG.exception(FAULT)
        text = fault_text(top, [_entry(internal(error))])
        return Picture(generation, craft_message(generation, text, None, None, old=False),
                       None, ())


def _picture(top: Path, texts: dict[Path, str], kept: Path | None,
             generation: int) -> Picture:
    craft = report = made = None
    failure: hs.HsError | None = None
    text: hs.craft.Text | None = None
    try:
        store = hs.store.Store(kept_folder(top) if kept is None else kept)
        craft = hs.craft.load(top, texts, store, costly="kept")
        text = craft.text
    except hs.HsError as error:
        failure = error
        text = error.text if isinstance(error.text, hs.craft.Text) else None
    except Exception as error:
        LOG.exception(FAULT)
        failure = internal(error)
    if text is None:
        text = _read(top, texts)
    if text.errors:
        failure = None
    parts: tuple[tuple[dict[str, Any], list[bytes]], ...] = ()
    if craft is not None:
        vessel = craft.vessel
        display = craft.plan is None
        plan = hs.export.display_plan(vessel) if craft.plan is None else craft.plan
        try:
            mesh = hs.mesh_unchecked(vessel, plan, import_report=craft.import_report)
            report = mesh.report
            made = hs.export.scene(vessel, mesh, plan_is_display=display)
            parts = tuple(part_message(part) for part in made.parts)
        except hs.HsError as error:
            failure, report, made, parts = error, None, None, ()
        except Exception as error:
            LOG.exception(FAULT)
            failure = internal(error)
            report = made = None
            parts = ()
    needs = failure if isinstance(failure, hs.NeedsKept) else None
    if needs is not None:
        failure = None  # not an error: the craft waits for its `load` job
    names = names_of(craft) if craft is not None else text_names(top, texts)
    message = craft_message(generation, text, craft, report, old=False, failure=failure,
                            names=names, needs=needs)
    if made is None:
        return Picture(generation, message, None, (), craft, needs)
    hashes = {header["name"]: header["hash"] for header, _ in parts}
    return Picture(generation, message, scene_message(generation, made, hashes), parts, craft)


def text_names(top: Path, texts: dict[Path, str]) -> Names | None:
    """The final names of the text pass of a craft that does not build (`made_by`), so that
    the page keeps its things; None when the top file or one of its includes is not a correct
    craft file."""
    try:
        placed = read_placed(top, texts)[1]
    except hs.HsError:
        return None
    if placed is None:
        return None
    vessel, frames = made_by(placed)
    return Names(vessel, frames)


def _read(top: Path, texts: dict[Path, str]) -> hs.craft.Text:
    """The text pass; for a top file that cannot be read, a text with that error alone."""
    try:
        return hs.craft.read(top, texts)
    except hs.InvalidCraft as error:
        listed = error.data.get("errors")
        found = [each for each in listed if isinstance(each, dict)] if isinstance(
            listed, list) else []
        return fault_text(top, found or [_entry(error)])


def fault_text(top: Path, errors: list[dict[str, Any]]) -> hs.craft.Text:
    """A text pass with no description and only `errors` (the form of `hs.craft.read` for a
    top file that is not a correct craft file)."""
    empty = Description(top, {}, {}, (), (), {})
    return hs.craft.Text(top, empty, MappingProxyType({}), MappingProxyType({}), tuple(errors),
                         ())


def _entry(error: hs.HsError) -> dict[str, Any]:
    """The error entry of an error with no place in a file."""
    return {"kind": error.kind, "message": error.message, "file": None, "line": None,
            "column": None, "path": []}


def _first(error: hs.InvalidCraft) -> str:
    errors = error.data.get("errors")
    return errors[0]["message"] if isinstance(errors, list) and errors else error.message


def session_message(top: Path) -> dict[str, Any]:
    """The `session` message of the top file `top` (resolved), with no `t_s`: the top file
    and each YAML and CSV file that the craft reads, as paths from the folder of the top file,
    with its text.

    It raises `NotReadable` when `hs.craft.read` cannot read the top file (`InvalidCraft`: the
    file does not exist, cannot be read or is not text), or when a file of the craft cannot be
    read (`OSError`) or is not UTF-8 text (`UnicodeDecodeError`) at the time of this read. A
    text error of the craft (a YAML syntax error, a missing piece) is not raised.
    """
    folder = top.parent
    try:
        listed = hs.craft.read(top).files
    except hs.InvalidCraft as error:
        raise NotReadable(f"the top file {top} cannot be read: {_first(error)}") from error
    files: list[dict[str, str]] = []
    for path in listed:
        if path.suffix.lower() not in KINDS:
            continue
        try:
            text = path.read_text(encoding="utf-8")
        except OSError as error:
            raise NotReadable(f"the file {path} cannot be read ({error.strerror})") from error
        except UnicodeDecodeError as error:
            raise NotReadable(f"the file {path} is not UTF-8 text") from error
        files.append({"path": Path(os.path.relpath(path, folder)).as_posix(), "text": text,
                      "kind": KINDS[path.suffix.lower()]})
    return {"type": "session", "protocol": PROTOCOL, "top": top.name, "folder": str(folder),
            "files": files}
