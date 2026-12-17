"""One session of a craft file: the worker process, the watch of the files, the held messages and
the pages.

`Session.run` (the life of the app) starts the worker process (`worker.Worker`) and asks for
picture 1 (the cause `"open"`) at once. Then it polls the watched files every `watch.POLL_S`
and reads the events of the worker. The watched files are the craft file, the params file (the
path that `ready` gives, also when it does not exist) and the `path` of each outside file of
the last load that passed (the event `files` of the worker: it comes also when the shape fails
or a cut is stopped, and no `craft` comes). A change of a watched file asks for the next
picture (the cause `"file"`); the shown paths of the outside files that changed go into its
`files`.

The session holds the last message of each type and name (the name of a `part`, a `lattice` or
a `reference`, the file of a `source`, the id of a `job`): a new page gets `session`, then the
held messages in their order (`HELD`). A `part`, `lattice`, `reference` or `source` whose
digest is equal to the digest of the held one is not sent again (a new worker process sends
each part again). A `source` has two forms: the curves, or an error (a job `sources`
that was stopped or failed). A `source` with the curves takes the place of a held error of the
same digest (a new process made it); an error of the digest of a held `source` with the curves
is not taken (the curves are true for that digest). A new `scene` drops each held `part` and
`lattice` that it does not name; a new `part` drops the held `lattice` of that part (the
lattice of the old loft: the mesh job sends the new one, so a page that opens late does not
draw an old lattice on a new loft); a new `craft` drops each held `reference` and `source`
that it does not name; a `picture` with the state `loading` drops the jobs of the older
pictures (they ended: the worker makes one picture at a time). The `error` stays held until a
later picture has the state `shape`: so a page that opens after an error gets the last good
picture and the error.

The clients have three roles (`protocol.ROLES`). A page gets each message. An editor gets
`session`, then the held messages of the types of `protocol.EDITOR_TYPES`, then each new one of
these and each `reveal`: no other message and no binary frame. A tap (the link to a running
plant) gets `session`, then the held messages of the types of `protocol.TAP_TYPES`, then each
new one of these and each `live_command`: no other message and no binary frame. One tap is
linked at a time: the `open` of a second tap is refused (`open` gives False). The live desk
(`live.Live`, the attribute `live`) gets each checked message of the tap (`live_take`), holds
the live messages and relays them to each page, and relays each `live_command` of a page to the
tap (`live_command`). The live messages to a page and each message to the tap go through the
queue of that client (`live.PageQueue`), whose send task (`serve`) runs in the task group of
the link of the client: a tap or a page that reads slowly does not delay the other clients or
the messages of the craft. A page gets the small held live messages (`live.SMALL_HELD`) at its
open, after the held messages of the craft; the held pose and batches go first into its
queue. `relay` sends a `select` of an editor to each page and a `reveal` of a
page to each editor; it holds nothing. A send to a client that does not end in its time limit
(`EDITOR_SEND_S` for an editor and a tap, `PAGE_SEND_S` for a page; also a send of a queue)
forgets that client: the other clients do not wait for a client that does not read. The
session tells each client that it forgets (the `forget` of `open`), so that its handler closes
the link: the language server, the tap or the page then sees a lost link. A `select` of a page,
a `reveal` of an editor and each other message of an editor are dropped.

When the worker process ends (`ended`), the session sends the `error` (`MemoryError`,
`LoadLimit` or `WorkerEnded`; no second `MemoryError` when the worker sent one), `picture` with
the state `failed`, and each open job as `failed`. No picture starts before the next change of
a file: a load that passes a limit does not run in a loop. A stop of a job by the page (`stop`)
skips a job that waits (the pipe item `("skip", job)`), or ends the process of the job that
runs (also of a skipped job that started all the same); the next process then loads the same
files again (the cause `"stop"`): the stopped jobs end as `stopped` and do not run, the other
open jobs run again.

A change of the parameters by the page (`set_param`: the cause `"param"`; `use_set`: the cause
`"set"`) asks for the next picture with a `write`: the worker writes the params file before the
load, with no wait for the poll. While such a picture waits for its `params` message, a poll
that sees only a change of the params file asks for no picture (it is the write of the worker);
the `params` message of that picture, or of a later one, gives its digest to the watch
(`Watch.known`): the digest of the bytes that its load used. So a save of the file by an
editor after that load gives a picture, also when the poll saw it during the hold. When the
worker process ends before that `params` message (not by a stop of a job: the next process
makes the picture), the digest of the file at that time becomes known: no picture starts by
itself.

A stop lasts: the names of the stopped jobs go into the `skip` of each picture that the session
asks, also in a new process, until a change of a file releases them. A change of the file of a
reference releases its read (`reference <name>`); a change of the craft file, or of the solid
file of a part, releases the cut of that part (`cut <part>`). The map from a file to these
names comes from the outside files of the last load that passed. A load that read other bytes
of an outside file than the watch knew (a change before a poll saw it) also releases the names
of that file, with no new picture. A stopped name also goes when
a load that passed no longer has its thing with the file of the stop (a reference that was
removed, renamed or given another file; a part that is not cut from that solid file): a new
thing with that name does not start stopped. A stopped `mesh`, `sources` or `results` is in the
`skip` of the picture of the stop only: the maker makes the mesh and lists the kept results
again at the next change, and it keeps each source that a stopped job `sources` did not make
until the digest of that source changes.

The platform. With a store folder (`kept`), the session starts the short child of `device.read`
one time in its life, after the first `picture` with the state `shape`: the child reads the
platform text of the engine warp, so that the worker never imports Warp. Its answer goes to the
worker (`Worker.platform`) and into the `platform` of each later picture command (a new worker
process gets it too). With no store folder there is no child: there is no kept result to list.

A page waits for the first `ready` of the worker process, for at most `READY_WAIT_S`: then it
gets `session` with `params_file` null, and the band when the process ended or is not ready
(the band `WorkerNotReady` has the number before the first picture, so the `shape` of that
picture clears it on the page). A page that opens later, before a `ready`, waits the limit
again.
Each `error` that the session makes has `"code": None`: it is not of a text of the craft file.
A message of the worker that cannot be sent as JSON is not held: it becomes an `error` of the
kind `InternalError`. So does an event of a shape that the session does not know; the session
goes on.

A session with `alone_s` calls `on_alone` one time when no client was open for `alone_s`
seconds: from the start of `run`, from the close of the last client, or from the last HTTP
request of the page with no client open (`touch`). A client counts from the start of its
`open` (also while it waits for the worker process). The server then ends itself. With no
`alone_s` (the default) the session never calls it. A tap does not count as a client here: with
no page and no editor nobody sees what it gives, and a tap links again to the next server of
its craft file.

The session imports no module of the core and no numpy: the worker makes each message.
"""

from __future__ import annotations

import contextlib
import json
import logging
import os
import sys
import time
from collections.abc import Awaitable, Callable, Iterable, Sequence
from pathlib import Path
from typing import Any

import anyio
import anyio.abc
import anyio.to_thread

from hydrosandbox_studio import device, watch
from hydrosandbox_studio.live import Live
from hydrosandbox_studio.protocol import EDITOR_TYPES, PROTOCOL, TAP_TYPES
from hydrosandbox_studio.worker import DEFAULT_LIMIT, LOAD_LIMIT_S, Worker

LOG = logging.getLogger("hydrosandbox_studio.session")
"""The log of the server."""

Send = Callable[[dict[str, Any], list[bytes]], Awaitable[None]]
"""Send one message and its frames to one client."""
Held = tuple[dict[str, Any], list[bytes]]

HELD = ("picture", "error", "craft", "tree", "params", "scene", "part", "solve", "lattice",
        "reference", "source", "results", "job")
"""The order of the held messages for a new client."""
DIGESTED = ("part", "lattice", "reference", "source")
"""The types that are sent again only when their digest changed."""
NAMED = {"part": "name", "lattice": "name", "reference": "name", "source": "file", "job": "id"}
"""The field that names a held message of a type that has more than one."""
FINAL = ("done", "failed", "stopped")
"""The states of a job that ended."""
ERROR_KIND = {"memory": "MemoryError", "load limit": "LoadLimit"}
"""The kind of the `error` after the end of the worker process, by its cause (else
`WorkerEnded`)."""
STOPPED = "the job was stopped"
STOPPED_WITH = "stopped with {job}; it starts again"
"""The message of an open job of a process that ended because the person stopped another job."""
CUT_NOT_MADE = "not made: the cut of {part} was stopped"
"""The message of an open cut job of a process that ended because the person stopped another
cut: the next process does not make it (the picture fails with `CutStopped`)."""
ONE_PICTURE = ("mesh", "sources", "results")
"""The jobs whose stop the session sends in the `skip` of the picture of the stop only."""
READY_WAIT_S = 20.0
"""The longest wait of a new page for the first `ready` of the worker process."""
REPORT = "the log of the server (stderr) has the cause; report it"
EDITOR_SEND_S = 5.0
"""The longest time of one send to an editor or to a tap. A client of these roles whose send
does not end in this time does not read its link: the session forgets it, so the pages do not
wait for it. (The tap, a program as the language server is, has the limit of the editor: the
live desk design gives no limit of its own.)"""
PAGE_SEND_S = 30.0
"""The longest time of one send to a page. A page whose send does not end in this time does
not read its link (for example a tab at a break point of the developer tools): the session
forgets it, so the other pages and the editors do not wait for it. The page then sees a lost
link and connects again."""


class Session:
    """The session of the craft file `craft_file` (module docstring). `kept`: the store folder
    (None: a store in memory). `memory_limit_bytes`, `load_limit_s` and `entry` go to the
    worker process (`worker.Worker`). `alone_s` and `on_alone`: the end of a server that is
    alone (module docstring). `t_s` of a message counts from the creation of the session."""

    def __init__(self, craft_file: Path, *, kept: Path | None = None,
                 memory_limit_bytes: int = DEFAULT_LIMIT, load_limit_s: float = LOAD_LIMIT_S,
                 entry: str = "hydrosandbox_studio.maker:serve", alone_s: float | None = None,
                 on_alone: Callable[[], None] | None = None) -> None:
        self.craft_file = Path(craft_file).resolve()
        self.kept = None if kept is None else Path(kept).resolve()
        self.memory_limit_bytes = int(memory_limit_bytes)
        self.load_limit_s = float(load_limit_s)
        self.entry = entry
        self.alone_s = None if alone_s is None else float(alone_s)
        self.on_alone = on_alone
        self.start = time.monotonic()
        self.kept_absent = self.kept is not None and not self.kept.is_dir()
        """The store folder did not exist at the start (read one time, before the first worker
        process writes to it): one line on stderr says it, and each worker process gets it."""
        if self.kept_absent:
            print(f"hs studio: the store folder {self.kept} does not exist: the studio makes it "
                  "at its first write (a read, a cut); check the path", file=sys.stderr)
        self._worker: Worker | None = None
        self._watch: watch.Watch | None = None
        self._params_file: Path | None = None
        self._unready = False
        """The worker process ended before its first `ready`."""
        self._settled: anyio.Event | None = None
        """Set at the first `ready`, or when the worker process ended before it."""
        self._outside: dict[Path, tuple[str, str]] = {}
        """The outside files of the last load that passed: the shown path and the SHA-256."""
        self._held: dict[tuple[str, str], Held] = {}
        self._pages: list[Send] = []
        self._editors: list[Send] = []
        self._opening: list[Send] = []
        """The pages and the editors whose `open` runs."""
        self.live = Live(self._clock)
        """The live desk: the tap and the live messages of each page (module docstring)."""
        self._forgets: dict[Send, Callable[[], None]] = {}
        """The call of each client that tells it that the session forgot it."""
        self._alone_since: float | None = None
        """The time from which no client is open (None: a client is open)."""
        self._lock = anyio.Lock()
        self._number = 0
        """The number of the last picture that the session asked for."""
        self._asked: dict[str, Any] = {"cause": "open", "files": []}
        self._stopped: dict[str, Path | None] = {}
        """The names of the jobs that the page stopped, until a change of a file releases
        them (module docstring), each with the file that releases it at the stop (None: no
        file)."""
        self._released: dict[Path, list[str]] = {}
        """The names of the jobs that a change of each outside file releases."""
        self._skipped: set[int] = set()
        """The numbers of the jobs that the session skipped while they waited."""
        self._ending: str | None = None
        """The name of the running job that the person stopped (the process ends)."""
        self._writing: int | None = None
        """The number of the last picture with a write of the params file, until a `params`
        message of it or of a later picture comes (module docstring)."""
        self._group: anyio.abc.TaskGroup | None = None
        """The task group of `run`."""
        self._reading = False
        """The child that reads the platform text started (module docstring)."""
        self._platform: dict[str, str] | None = None
        """The answer of that child, when it came."""

    @property
    def worker_pid(self) -> int | None:
        """The process id of the worker process that runs now, or None."""
        return None if self._worker is None else self._worker.pid

    async def open(self, send: Send, role: str = "page",
                   forget: Callable[[], None] | None = None) -> bool:
        """Send `session` and the held messages to a new client of the role `role`, then each
        new message (an editor: only those of `EDITOR_TYPES`; a tap: only those of
        `TAP_TYPES`, module docstring). It waits for the first `ready` of the worker process
        (the `session` message names the params file). A send that fails raises, also a send
        that does not end in the time limit of the role (`send_limit_s`). Later, when a send to
        this client fails or does not end, the session forgets the client and calls `forget`
        one time: the handler of the client then closes its link. The messages to a tap go
        through its queue: its `open` sends nothing. False, with nothing sent, for a tap when a
        tap is linked already (also while its `open` runs). After the `open` of a page or a
        tap, `serve` runs the send task of its queue."""
        if forget is not None:
            self._forgets[send] = forget
        if role == "tap":
            # with no wait before it: two taps cannot both pass
            if not self.live.open_tap(send, limit_s=send_limit_s(role),
                                      failed=lambda error: self._forget(send, error)):
                self._forgets.pop(send, None)
                return False
            await self._open(send, role)
            return True
        self._opening.append(send)
        self._alone_since = None
        try:
            await self._open(send, role)
        finally:
            if send in self._opening:  # the open failed
                self.close(send)
        return True

    async def _open(self, send: Send, role: str) -> None:
        with anyio.move_on_after(READY_WAIT_S):
            await self._settled_event().wait()
        # the types that the client gets (None: each type, with its frames)
        wanted = {"editor": EDITOR_TYPES, "tap": TAP_TYPES}.get(role)
        async with self._lock:
            if role == "tap":  # into its queue, with no wait
                self.live.start_tap(send, [self._session_message(), *(
                    header for header, _ in self._ordered() if header["type"] in TAP_TYPES)])
                return
            await self._send(send, self._session_message(), [], role)
            for header, frames in self._ordered():
                if wanted is None or header["type"] in wanted:
                    await self._send(send, header, frames if wanted is None else [], role)
            if (self._params_file is None and not self._unready
                    and (wanted is None or "error" in wanted)):
                await self._send(send, {
                    "type": "error", "picture": self._number - 1, "kind": "WorkerNotReady",
                    "message": f"the worker process is not ready after {READY_WAIT_S:g} s; "
                               "the log of the server (stderr) has the cause",
                    "file": None, "line": None, "code": None}, [], role)
            if role == "page" and send in self._opening:
                # the queue first (with the held pose and batches in it), then the small held
                # live messages with no wait between: they go here, in a fixed place after the
                # held messages of the craft; the queue runs after the open (`serve`)
                self.live.open_page(send, limit_s=send_limit_s(role),
                                    failed=lambda error: self._forget(send, error))
                for header, frames in self.live.held(small=True):
                    await self._send(send, header, frames, role)
            if send in self._opening:  # else the client closed during its open
                self._opening.remove(send)
                if role == "page":
                    self._pages.append(send)
                elif role == "editor":
                    self._editors.append(send)

    def _settled_event(self) -> anyio.Event:
        if self._settled is None:
            self._settled = anyio.Event()
        return self._settled

    def close(self, send: Send) -> None:
        """Forget a client that closed. Only the tap that has the place of the tap frees it: a
        second tap that was refused does not."""
        self._forgets.pop(send, None)
        if self.live.is_tap(send):
            self.live.close_tap()
            return  # a tap does not count for the alone clock
        queue = self.live.queue_of(send)
        if queue is not None:
            self.live.close_page(queue)
        for clients in (self._opening, self._pages, self._editors):
            if send in clients:
                clients.remove(send)
                self._left()

    def _forget(self, send: Send, error: Exception) -> None:
        """Forget a client whose send failed (`error`) or did not end, and tell it (the
        `forget` of its `open`)."""
        if isinstance(error, TimeoutError):
            role = ("editor" if send in self._editors else "tap" if self.live.is_tap(send)
                    else "page")
            LOG.warning("a client (%s) did not read its link for %g s: the session forgets it "
                        "and closes its link", role, send_limit_s(role))
        else:
            LOG.warning("a message could not be sent to a client", exc_info=error)
        told = self._forgets.get(send)
        self.close(send)
        if told is not None:
            told()

    def touch(self) -> None:
        """A request of the page (HTTP) came. When no client is open, the alone clock starts
        again: the page opens its link a moment later."""
        if self._alone_since is not None:
            self._alone_since = time.monotonic()

    def _left(self) -> None:
        """A client went: with no other client, the session is alone from now."""
        if self._no_person():
            self._alone_since = time.monotonic()

    def _no_person(self) -> bool:
        """No page and no editor is open or opens (a tap does not count, module docstring)."""
        return not (self._pages or self._editors or self._opening)

    async def relay(self, message: dict[str, Any], role: str) -> None:
        """A `select` or a `reveal` of a client of the role `role` (`protocol.RELAYED`): a
        `select` of an editor goes to each page, a `reveal` of a page goes to each editor, with
        `t_s`. Nothing is held. A `select` of a page and a `reveal` of an editor are dropped. A
        client whose send fails is forgotten."""
        if (message["type"], role) == ("select", "editor"):
            clients = self._pages
        elif (message["type"], role) == ("reveal", "page"):
            clients = self._editors
        else:
            return
        async with self._lock:
            for send in list(clients):
                try:
                    await self._send(send, message, [],
                                     "editor" if clients is self._editors else "page")
                except Exception as error:  # noqa: BLE001 (logged by _forget)
                    self._forget(send, error)

    def receive(self, message: dict[str, Any], role: str = "page") -> None:
        """A message of a client of the role `role` (`protocol.page_message`); a message of an
        editor is dropped. `set_param` and `use_set` ask for the next picture with the change
        of the params file. `stop` of a job: a job that waits does not run; the process of a
        job that runs ends (module docstring). A job that ended or that the session does not
        hold: no change. (A `live_command` goes to `live_command`.)"""
        if self._worker is None or role != "page":
            return
        if message["type"] in ("set_param", "use_set"):
            write = ({"name": message["name"], "value": message["value"], "set": message["set"]}
                     if message["type"] == "set_param" else {"use": message["set"]})
            self._ask("param" if message["type"] == "set_param" else "set", write=write)
            self._writing = self._number
            return
        if message["type"] != "stop":
            return
        held = self._held.get(("job", str(message["job"])))
        if held is None or held[0]["state"] in FINAL:
            return
        job = held[0]
        if job["name"] not in self._stopped:
            self._stopped[job["name"]] = next(
                (path for path, names in self._released.items() if job["name"] in names), None)
        if job["state"] == "running":
            self._end_for(job["name"])
        else:
            self._skipped.add(job["id"])
            self._worker.skip(job["id"], job["name"])

    def live_take(self, message: dict[str, Any], frames: list[bytes]) -> None:
        """A message of the tap that `protocol.tap_message` passed, with its binary frames
        (`protocol.TapFrames`): it goes to the live desk (`live.Live.take`)."""
        self.live.take(message, frames)

    def live_command(self, send: Send, message: dict[str, Any]) -> None:
        """A `live_command` of the page `send` (`protocol.page_message` passes it of a page
        only): it goes to the tap through the live desk (`live.Live.command`)."""
        queue = self.live.queue_of(send)
        if queue is not None and not self.live.is_tap(send):
            self.live.command(queue, message)

    async def serve(self, send: Send) -> None:
        """Run the send task of the queue of the client `send` (a page or the tap) until the
        queue closes or the task is cancelled (the end of the link). An editor has no queue: it
        ends at once."""
        queue = self.live.queue_of(send)
        if queue is not None:
            await queue.run()

    def _end_for(self, name: str) -> None:
        """End the process of the running job `name` that the person stopped."""
        assert self._worker is not None
        self._ending = name
        self._worker.end("stopped")

    async def run(self) -> None:
        """Run the worker process, the watch and the events until the task is cancelled; then
        end the process (in a thread: the loop does not wait for it)."""
        made = Worker(self.craft_file, kept=self.kept, kept_absent=self.kept_absent,
                      memory_limit_bytes=self.memory_limit_bytes,
                      load_limit_s=self.load_limit_s, entry=self.entry)
        self._worker = made
        self._watch = watch.Watch([self.craft_file])
        self._settled_event()
        if made.pid is not None:
            self._ask("open")
        else:  # the first process could not start: its `ended` comes; no second start
            self._number = 1
        if self._no_person():
            self._alone_since = time.monotonic()
        try:
            async with anyio.create_task_group() as group:
                self._group = group
                group.start_soon(self._poll)
                if self.alone_s is not None:
                    group.start_soon(self._alone, self.alone_s)
                async with contextlib.aclosing(made.events()) as events:
                    async for kind, data in events:
                        await self._handle(kind, data)
                group.cancel_scope.cancel()
        finally:
            self._worker = None
            with anyio.CancelScope(shield=True):
                await anyio.to_thread.run_sync(made.close)

    async def _handle(self, kind: str, data: Any) -> None:
        """One event of the worker. An event of a shape that the session does not know gives
        an `InternalError` band, and the session goes on."""
        try:
            if kind == "ready":
                self._params_file = Path(data["params_file"])
                self._watch_files()
                self._settled_event().set()
            elif kind == "message":
                header, frames = data
                await self._take(header, frames)
            elif kind == "files":
                _, files = data
                self._take_files(files)
            elif kind == "ended":
                await self._ended(data)
            else:
                raise ValueError(f"an event of the kind {kind!r}")
        except Exception as error:
            LOG.exception("a fault of the studio in an event of the worker")
            await self._fault(f"an event of the worker process is not known "
                              f"({type(error).__name__}: {error})")

    async def _fault(self, text: str) -> None:
        """The `InternalError` band of a fault of the studio."""
        await self._take({"type": "error", "picture": self._number, "kind": "InternalError",
                          "message": f"a fault of the studio: {text}; {REPORT}",
                          "file": None, "line": None, "code": None}, [])

    def _ask(self, cause: str, files: Sequence[str] = (),
             write: dict[str, Any] | None = None) -> None:
        """Ask the worker process for the next picture, with the stopped jobs in `skip`, the
        change `write` of the params file and the platform answer of the child. A stopped
        `mesh`, `sources` or `results` is skipped only in the picture of the stop (the maker
        keeps each source that a stopped job did not make until its digest changes)."""
        assert self._worker is not None
        if cause != "stop":
            self._stopped = {name: file for name, file in self._stopped.items()
                             if name not in ONE_PICTURE}
        self._number += 1
        self._asked = {"cause": cause, "files": list(files)}
        self._worker.picture(self._number, cause=cause, files=list(files),
                             skip=list(self._stopped), write=write, platform=self._platform)

    async def _poll(self) -> None:
        """Poll the watched files; a change asks for a picture."""
        while True:
            await anyio.sleep(watch.POLL_S)
            assert self._watch is not None
            changed = self._watch.poll()
            if changed:
                self._changed(changed)

    async def _alone(self, alone_s: float) -> None:
        """Call `on_alone` one time when no client was open for `alone_s` (module
        docstring)."""
        while True:
            await anyio.sleep(watch.POLL_S)
            since = self._alone_since
            if since is not None and time.monotonic() - since >= alone_s:
                if self.on_alone is not None:
                    self.on_alone()
                return

    def _changed(self, paths: Iterable[Path]) -> None:
        """Release the stopped jobs of the files `paths` (module docstring) and ask for the
        picture of the change."""
        paths = list(paths)
        if self._writing is not None and paths == [self._params_file]:
            return  # the write of the worker: its `params` message makes the digest known
        released = {name for path in paths for name in self._released.get(path, ())}
        if self.craft_file in paths:
            released |= {name for name in self._stopped if name.startswith("cut ")}
        self._stopped = {name: file for name, file in self._stopped.items()
                         if name not in released}
        self._ask("file", [self._outside[path][0] for path in paths if path in self._outside])

    def _take_files(self, files: list[dict[str, Any]]) -> None:
        """The outside files of a load that passed (the records of the `files` of `craft`):
        watch them, and keep the names of the stopped jobs that a change of each releases. A
        stopped read or cut whose thing the load no longer has with the file of the stop is
        no longer stopped (module docstring). (The `craft` of that load has the same files.)"""
        self._outside = {Path(each["path"]): (each["shown"], each["sha256"]) for each in files}
        self._released = {Path(each["path"]): [
            *(f"reference {name}" for name in each["references"]),
            *(f"cut {name}" for name in each["parts"] if each["kind"] == "solid_file")]
            for each in files}
        file_of = {name: path for path, names in self._released.items() for name in names}
        self._stopped = {name: file for name, file in self._stopped.items()
                         if name in ONE_PICTURE
                         or (name in file_of and file in (None, file_of[name]))}
        self._watch_files()

    def _watch_files(self) -> None:
        """Watch the craft file, the params file and the outside files of now. Each outside
        file has the SHA-256 that the worker read: a change since that read is seen, also for a
        file that a load read while it was written (for example while it was empty). When the
        load read other bytes than the watch knew, the file changed for the load: the stopped
        names of that file are released (as by `_changed`, but no picture is asked). So a load
        of another cause that read a change before a poll saw it does not keep them stopped."""
        assert self._watch is not None
        paths = [self.craft_file, *([] if self._params_file is None else [self._params_file]),
                 *self._outside]
        self._watch.watch(paths)
        for path, (_, digest) in self._outside.items():
            if self._watch.known_digest(path) != digest:
                released = set(self._released.get(path, ()))
                self._stopped = {name: file for name, file in self._stopped.items()
                                 if name not in released}
                self._watch.known(path, digest)

    async def _take(self, header: dict[str, Any], frames: list[bytes]) -> None:
        """Hold a message of the worker and send it to each page, and to each editor when its
        type is of `EDITOR_TYPES` (module docstring). A message that cannot be sent as JSON
        becomes an `InternalError` band."""
        try:
            json.dumps(header, allow_nan=False)
        except (TypeError, ValueError) as error:
            LOG.error("the message %r cannot be sent as JSON: %s", header.get("type"), error)
            header, frames = {
                "type": "error", "picture": self._number, "kind": "InternalError",
                "message": f"a fault of the studio: the message {header.get('type')!r} "
                           f"cannot be sent as JSON ({error}); {REPORT}",
                "file": None, "line": None, "code": None}, []
        if (header["type"] == "params" and self._writing is not None
                and header["picture"] >= self._writing):
            self._known_params(header["digest"])
        if (header["type"] == "picture" and header["state"] == "shape" and self.kept is not None
                and not self._reading and self._group is not None):
            self._reading = True
            self._group.start_soon(self._read_platform)
        async with self._lock:
            if not self._hold(header, frames):
                return
            if header["type"] in TAP_TYPES:  # into the queue of the tap, with no wait
                self.live.to_tap(header)
            editors = self._editors if header["type"] in EDITOR_TYPES else []
            for send, sent, role in [*((each, frames, "page") for each in self._pages),
                                     *((each, [], "editor") for each in editors)]:
                try:
                    await self._send(send, header, sent, role)
                except Exception as error:  # noqa: BLE001 (logged by _forget)
                    self._forget(send, error)

    def _hold(self, header: dict[str, Any], frames: list[bytes]) -> bool:
        """Keep `header` and its frames as held; False when the held message of its name has
        the same digest (it is not sent again)."""
        kind = header["type"]
        key = (kind, str(header[NAMED[kind]]) if kind in NAMED else "")
        held = self._held.get(key)
        if (kind in DIGESTED and held is not None and "digest" in header
                and held[0].get("digest") == header["digest"]
                and ("error" not in held[0] or "error" in header)):
            return False
        if kind == "job" and header["state"] == "running" and header["id"] in self._skipped:
            self._end_for(header["name"])  # the skip came after the job started
        if kind == "picture" and header["state"] == "loading":
            self._drop(lambda other, name, message: other == "job"
                       and message["picture"] < header["picture"])
            self._skipped = {job for job in self._skipped if job > 1000 * header["picture"]}
        elif kind == "picture" and header["state"] == "shape":
            self._drop(lambda other, name, message: other == "error"
                       and message["picture"] < header["picture"])
        elif kind == "part":  # a new loft: the held lattice is of the old one
            self._drop(lambda other, name, message: other == "lattice"
                       and name == header["name"])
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
        """The end of the worker process (module docstring). The open jobs are marked as
        ended before the first send: a stop of the page in between changes nothing."""
        cause = info["cause"]
        ending, self._ending = self._ending, None
        jobs = [{**message, "state": "stopped", "message": self._stopped_words(
                    message["name"], ending)} if cause == "stopped"
                else {**message, "state": "failed", "message": info["message"]}
                for message in self._open_jobs()]
        for message in jobs:
            self._held[("job", str(message["id"]))] = (message, [])
        if cause == "stopped":
            for message in jobs:
                await self._take(message, [])
            self._ask("stop")
            return
        if self._writing is not None and self._params_file is not None:
            self._known_params(watch.digest_of(self._params_file))
        if self._params_file is None:
            self._unready = True
            self._settled_event().set()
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
                              "line": None, "code": None}, [])
        await self._take({"type": "picture", "picture": number, "state": "failed",
                          "cause": picture["cause"], "files": list(picture["files"])}, [])
        for message in jobs:
            await self._take(message, [])

    async def _read_platform(self) -> None:
        """Run the child that reads the platform text and give its answer to the worker. A
        fault of the studio is an answer `failed`: the kept results say it."""
        try:
            info = await device.read()
        except Exception as error:
            LOG.exception("a fault of the studio in the read of the platform")
            info = {"failed": device.FAILED.format(
                why=f"a fault of the studio ({type(error).__name__}: {error}); {REPORT}")}
        self._platform = info
        if self._worker is not None:
            self._worker.platform(info)

    def _known_params(self, digest: str | None) -> None:
        """The write of the params file ended: its digest `digest` is known to the watch."""
        self._writing = None
        if self._watch is not None and self._params_file is not None:
            self._watch.known(self._params_file, digest)

    def _stopped_words(self, name: str, ending: str | None) -> str:
        """The message of the open job `name` of a process that the stop of the job `ending`
        ended. The other cut jobs are not made: the picture fails with `CutStopped`."""
        if name in self._stopped or ending is None:
            return STOPPED
        if name.startswith("cut ") and ending.startswith("cut "):
            return CUT_NOT_MADE.format(part=ending.removeprefix("cut "))
        return STOPPED_WITH.format(job=ending)

    def _open_jobs(self) -> list[dict[str, Any]]:
        return [message for (kind, _), (message, _) in list(self._held.items())
                if kind == "job" and message["state"] not in FINAL]

    def _clock(self) -> float:
        """The `t_s` of now: the seconds since the start of the session."""
        return time.monotonic() - self.start

    def _session_message(self) -> dict[str, Any]:
        folder = self.craft_file.parent
        return {"type": "session", "protocol": PROTOCOL, "file": self.craft_file.name,
                "folder": str(folder),
                "params_file": None if self._params_file is None else Path(
                    os.path.relpath(self._params_file, folder)).as_posix(),
                "kept": None if self.kept is None else str(self.kept),
                "memory_gb": self.memory_limit_bytes / 2**30, "load_limit_s": self.load_limit_s}

    async def _send(self, send: Send, header: dict[str, Any], frames: list[bytes],
                    role: str = "page") -> None:
        """Send `header` with `t_s` and its frames to a client of the role `role`. A send that
        does not end in the time limit of its role (`send_limit_s`) raises `TimeoutError`."""
        with anyio.fail_after(send_limit_s(role)):
            await send({**header, "t_s": self._clock()}, frames)


def send_limit_s(role: str) -> float:
    """The longest time of one send to a client of the role `role`: `PAGE_SEND_S` for a page,
    `EDITOR_SEND_S` for an editor and a tap."""
    return PAGE_SEND_S if role == "page" else EDITOR_SEND_S
