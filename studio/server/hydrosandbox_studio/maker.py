"""In the worker process: the loop of the process (`serve`) and the pictures of the craft file
(`Maker`).

A picture has a number (from 1). Its first part is made at once:

1. `picture` with the state `loading`, then each change of the params file of the command
   (`write`, in its order: `_write`), then `hs.load` of the craft file. The bytes of the
   craft file and of the params file are read before and after the load; when they differ (a
   save came while the load ran), the load is made again: the `craft`, the `error` and the
   `params` of a picture are of one text of each file (`craft.code` and the `code` of each
   `error` are the digest of the text of the craft file, `params.digest` that of the params
   file). When the last load returns or raises, the pipe item `("loaded", number)` goes to
   the server: the time limit of the load ends there, so it covers the code of the craft file
   only.
2. When the load fails: `error`, `params` (the parameters of the last load that passed, with
   the values of the set in use of the params file that the load read over them) and
   `picture` with the state `failed`. When the load passed: the pipe item `("files", number,
   files)` with the outside files of the craft (`hs.outside_files`, as the `files` of the
   `craft` message): the server watches them also when the shape fails or a cut is stopped
   (no `craft` comes then).
3. The job `cut <part>` (`running`) of each solid part that is not cut yet, then the drawn
   surface (`hs.export.shape_scene`, with no lattice) and each document. Only when all are
   made: `craft`, `tree`, `params`, `scene`, a `part` for each part whose digest changed (the
   id of the drawn part), the jobs `done`, then `picture` with the state `shape`. When this
   fails: the jobs `failed`, `error`, `params` (the parameters of this load: the parameters
   card can then change the value or the set that broke the shape) and `picture` `failed`.
   So a failed picture sends no `craft`, `tree` or `scene`, and the page keeps the last good
   picture whole. A cut whose name is in `skip` (the person stopped it) is not made: its job
   ends as `stopped` (each other cut job too), then `error` of the kind `CutStopped`, `params`
   and `picture` `failed`.

The second part of a picture comes after `shape`, as jobs (`SolveState` of `documents`):

4. `solve`: the state of the mesh now. The mesh is `current` when the ids of now (the shape id
   of the craft, the mesh id of the solve, the code id) are those of the last mesh that this
   process made (`Mesh.made_by`): its checks and warnings come again, and no mesh job runs.
   Else it is `waiting`, with the names of the ids that changed (`changed_of`). A `tree` comes
   again when its rows of SOLVE changed.
5. A wait of `SETTLE_S` for a newer picture command: when one comes, the picture ends here,
   with no job (a slider that moves makes no mesh for each value).
6. Each job as `waiting`, then one after the other: `mesh` (when the mesh is not current), then
   `reference <name>` for each reference whose read was not sent with its key now
   (`hs.reference.key`; a read that failed keeps its key too), then `sources` when an outside
   file has a `source` whose digest (`sources.key`, also in the `files` of the `craft`) was
   not sent, did not fail and was not stopped: it sends the `source` of each such file. A
   file whose `source` fails gets a `source` with the error (its kind and its message) in
   place of the curves. A stopped job `sources` sends, for each source that it did not make,
   a `source` with the error kind `Stopped`, and keeps its digest: that source is not made
   until its digest changes. Before each job the maker looks for a newer picture command:
   when one waits, each job that did not start ends as `stopped` and the picture ends (a
   `sources` that the person stopped while it waited stays stopped as above). The last job is
   `results` when the maker has a store folder and the craft file has a `solve(p)` (below). A
   job that the person stopped (`skip`: its name, or its number and its name by the pipe item
   `("skip", job, name)`) ends as `stopped`; a stopped read sends a `reference` with the error kind
   `Stopped`. The session sends the name of a stopped read in
   each `skip` until the file of the reference changes: while the key is the stopped key, the
   read has no job (the session holds its `Stopped` reference). The job `mesh` sends a `lattice`
   for each lifting part, then the `tree` and `solve`; a mesh that cannot be made gives the
   state `failed` with the message of the core (not an `error`: the shape is good). The job of a
   reference sends its `reference` (with the error of the core when the read fails). A fault of
   the studio in a job fails that job (with the words of `FAULT`); the picture goes on.
7. `picture` with the state `complete`, when no newer picture command waits.

The kept results (`documents.ResultsState`). With no store folder the `results` message says
`no store`, and with no `solve(p)` it says `no solve`: there is no job, and the message comes
after the settle. Else the job `results` runs `hs.status` with the store; it sends `results`,
then the `tree` when its rows of RESULTS changed. The worker never imports Warp: for the engine
warp the status needs the platform text that a short child of the server reads
(`device.read`), and that the server gives with `platform` (the pipe item `("platform", info)`
or the `platform` of a picture command). `{"platform": text}` goes to the status; with
`{"no_device": message}` the status gets that message (`no_device=`): it reads no device, and
each line that holds a platform is out of date; `{"failed": message}` fails the results with
that message. The engine reference gives its own platform: its status runs at once. While the
platform of the engine warp is not known, the picture has no job `results`: the `results`
message says `waiting` and the picture can be complete. The results of that picture wait until
a newer picture sends its tree (a picture whose load or shape fails does not). When the platform
comes and no picture runs or waits, the maker lists them (`results`, then `tree`); a picture
command that waits gets the platform in its own `platform` and lists its own results. A stopped
job `results` sends `results` with the state `failed` and the words of `STOPPED_RESULTS`: the
next picture lists them again. With the kept drag tables (`tables="kept"`) the status checks
them, and that needs the mesh: after a mesh that failed or was stopped the job does not make it
(it ends `failed` with the words of `NOT_RUN`: it did not run; `results` says `failed`:
`documents.NO_RESULTS_CHECK`). The lines of the kind `mesh` are not listed: the mesh that the
maker holds in the memory of the store is not a kept result (the command `hs status` lists none
either). Each line has `row`, the key of its row of RESULTS (`documents.row_key`). In the first
part of a picture the rows of RESULTS are the rows of the last list, as `waiting`.

The numbers of the jobs of a picture are `1000 * picture + k`, `k` from 1 in their order: the
cut jobs first.

The maker keeps what is slow to make again: the store (`hs.Store`), the part pictures of the
last picture (by the id of the drawn part: `kept=` of `shape_scene`), the ids and the state of
the last mesh, the key of each reference read that it sent and the digest of each message that
it sent. A solid part whose file it has not cut in this process gets a job `cut <part>` around
the drawn surface. It calls `hydrosandbox.cad.solid_file.forget()` when the set of the solid
files of the craft changes, and at `close`.

The params file is the one file that the worker writes (`hs.write_params`). A change of the
value of a parameter (`{"name", "value", "set"}`) goes into the set in use; with no params
file, the file is made with one set `default` in use; with a file that has no set in use and no
set `default`, the set `default` is made and put in use. A choice of a set (`{"use"}`; None:
the written values) writes `use`. A change is not written, and the `refused` of the `params`
message says why, when: the params file is not valid; the `set` of the change (the set in use
that the page showed; None: the written values, and a change of a value then goes into the set
`default`) does not go to the set in use of the file now (another page or an editor changed
it); no set is in use and the file has a set `default` (the page does not choose a set for the
person); the craft does not ask the parameter (by the parameters of the last load that passed);
the value is outside the range of the parameter; the file has no set of that name. The picture
comes all the same.

A `MemoryError` (also as the cause of an error of `hs.load`) sends an `error` and ends the
process: a native library can be in a bad state after a failed allocation. A craft file that
raises `SystemExit` or `KeyboardInterrupt` gets an `error` with its line, and the process
stays; only the `SIGTERM` of the server ends a picture (`worker.STOPPING`). The current folder
and `sys.path` are put back after each picture: the code of a craft file cannot change them for
the next picture.

This module imports the core only in the worker process, after the memory limit (`serve`) or
in a call of `Maker`.
"""

from __future__ import annotations

import hashlib
import logging
import os
import resource
import sys
import time
import warnings
from collections.abc import Callable, Sequence
from dataclasses import dataclass, replace
from multiprocessing.connection import Connection
from pathlib import Path
from typing import TYPE_CHECKING, Any, NoReturn

from hydrosandbox_studio import worker

if TYPE_CHECKING:
    import hydrosandbox as hs
    from hydrosandbox_studio.documents import ParamsBytes, ResultsState, SolveState

SETTLE_S = 0.15
"""The wait for a newer command after the first part of a picture, before its first job."""
NO_STORE_CUT = ("no store folder: the cuts are made again at each start; --kept FOLDER keeps "
                "them")
STOPPED_NEWER = "stopped: a newer picture came"
STOPPED = "the job was stopped"
"""The message of a job that the person stopped (the words of the session)."""
STOPPED_READ = "the read was stopped: it starts again when its file changes"
STOPPED_MESH = "the mesh was stopped: the next change makes it again"
STOPPED_SOURCE = ("the job sources was stopped: a change of the file or of its parts makes the "
                  "curves again")
STOPPED_RESULTS = "the job results was stopped: the next change lists the kept results again"
NOT_RUN = {"failed": "not run: the mesh failed", "stopped": "not run: the mesh was stopped"}
"""The message of a job `results` that does not run (it ends `failed`: the person did not stop
it): the solve takes the kept drag tables, and their check needs the mesh."""
NO_SET_IN_USE = "choose a set first: no set is in use"
"""The refusal of a change of a value while the file has a set `default` that is not in use."""
SET_CHANGED = ("the set in use changed to {now}: the value of {name!r} was not written; choose "
               "it again")
"""The refusal of a change of a value for a set that is no longer in use."""
CUT_STOPPED = ("the cut of {part} was stopped; change the craft file or its solid file to cut "
               "it again")
FAULT = ("a fault of the studio: {kind}: {error}; the log of the server has the traceback; "
         "report it")
LOG = logging.getLogger("hydrosandbox_studio.maker")

Send = Callable[[dict[str, Any], list[bytes]], None]


class CutStopped(Exception):
    """A cut that the person stopped: the picture fails with the `error` of the kind
    `CutStopped`, and the last good picture stays."""


def serve(connection: Connection, craft_file: str, kept: str | None, limit: int,
          parent: int) -> None:
    """The loop of the worker process: set the memory limit (`worker.begin`), import the core,
    answer `ready` with the path of the params file, then make the picture of each command.
    When several pictures wait, only the last one is made, with the `files` of all of them."""
    if not worker.begin(limit, parent):
        return
    import hydrosandbox as hs
    from hydrosandbox.project.params import params_path

    path = Path(craft_file)
    store = hs.Store(Path(kept)) if kept is not None else hs.Store()
    maker = Maker(path, store,
                  lambda header, frames: connection.send(("message", header, frames)),
                  loaded=lambda number: connection.send(("loaded", number)),
                  files=lambda number, files: connection.send(("files", number, files)))
    connection.send(("ready", {"params_file": str(params_path(path))}))
    try:
        _loop(connection, maker)
    except MemoryError:
        raise  # the process ends at once (`worker._main`)
    except BaseException:
        maker.close()
        raise
    maker.close()


def _loop(connection: Connection, maker: Maker) -> None:
    """Make a picture for each picture command of the pipe. When several wait, only the last
    one is made (`worker.joined`), with the `files` and the `write` of all of them (each change
    of the params file is applied, in its order) and the `skip` of the last one: the session
    sends each stopped name in the `skip` of each command, so an older `skip` can hold a name
    that a change of a file released since."""
    commands = _Commands(connection, maker)
    while (pictures := commands.next()) is not None:
        _, number, options = worker.joined(pictures)
        maker.picture(number, cause=options["cause"], files=options["files"],
                      write=options["write"], skip=options["skip"], platform=options["platform"],
                      newer=commands.newer)


class _Commands:
    """The commands of the pipe of the server. A `("skip", job, name)` goes to the maker when it
    is read; a picture command waits for the next picture. The name of a skip goes into the
    `skip` of each picture command that waits: the session sent that command before the stop.
    A `("platform", info)` is given after the read of the commands that wait in the pipe: into
    the `platform` of each picture command that waits (that picture lists its own results), or
    else to the maker (`Maker.platform`). So the late list of the results of a picture never
    comes before the shape of a picture that waits."""

    def __init__(self, connection: Connection, maker: Maker) -> None:
        self._connection = connection
        self._maker = maker
        self._pictures: list[tuple[Any, ...]] = []
        self._closed = False
        self._platform: dict[str, str] | None = None
        """A platform answer that was read and not given yet."""

    def next(self) -> list[tuple[Any, ...]] | None:
        """The picture commands that wait (it waits for one), or None when the pipe closed."""
        while not self._pictures:
            if self._closed:
                return None
            try:
                self._take(self._connection.recv())
            except EOFError:
                self._closed = True
            self._drain()
        pictures, self._pictures = self._pictures, []
        return pictures

    def newer(self, wait_s: float) -> bool:
        """True when a picture command waits (or the pipe closed); it waits at most `wait_s`
        for one. A skip or a platform text that comes in the time is taken: the wait goes on."""
        end = time.monotonic() + wait_s
        while True:
            self._drain()
            if self._pictures or self._closed:
                return True
            left = end - time.monotonic()
            if left <= 0.0 or not self._connection.poll(left):
                return False

    def _drain(self) -> None:
        while not self._closed and self._connection.poll(0):
            try:
                self._take(self._connection.recv())
            except EOFError:
                self._closed = True
        info, self._platform = self._platform, None
        if info is None:
            return
        if self._pictures:
            for _, _, options in self._pictures:
                options["platform"] = info
        else:
            self._maker.platform(info)

    def _take(self, command: tuple[Any, ...]) -> None:
        if command[0] == "picture":
            self._pictures.append(command)
        elif command[0] == "skip":
            self._maker.skip(command[1])
            for _, _, options in self._pictures:
                if command[2] not in options["skip"]:
                    options["skip"].append(command[2])
        elif command[0] == "platform":
            self._platform = command[1]
        elif command[0] == "kept_absent":
            self._maker.kept_absent()


@dataclass(frozen=True)
class _Part1:
    """What the second part of a picture reads of the first: the count of the cut jobs, the
    outside files, the state of the mesh and the tree that was sent."""

    jobs: int
    outside: tuple[hs.OutsideFile, ...]
    solve: SolveState
    tree: list[dict[str, Any]]


@dataclass(frozen=True)
class _Waiting:
    """A picture whose kept results wait for the platform text: its number, its load, its first
    part, the state of its mesh and the tree that was sent last."""

    number: int
    loaded: hs.Loaded
    first: _Part1
    solve: SolveState
    tree: list[dict[str, Any]]


class Maker:
    """The pictures of the craft file `craft_file` (module docstring), with the store `store`.
    `send(header, frames)` sends one message. `loaded(number)`: the load of the picture `number`
    ended. `files(number, files)`: the outside files of a load that passed."""

    def __init__(self, craft_file: Path, store: hs.Store, send: Send, *,
                 loaded: Callable[[int], None] = lambda number: None,
                 files: Callable[[int, list[dict[str, Any]]], None] = lambda number, files: None
                 ) -> None:
        self._file = Path(craft_file).resolve()
        self._store = store
        self._send = send
        self._code: str | None = None
        """The digest of the text of the craft file of the picture now (None: no file)."""
        self._parts: dict[str, str] = {}
        self._kept: dict[str, hs.export.PartScene] = {}
        self._loaded = loaded
        self._files = files
        self._parameters: list[dict[str, Any]] = []
        """The parameters of the last load that passed."""
        self._solids: frozenset[tuple[str, str]] | None = None
        self._cut: set[tuple[str, str, Any]] = set()
        """The cuts made in this process: the part, the SHA-256 of its file and the sampling
        of the solve."""
        self._platform: dict[str, str] | None = None
        self._skipped: set[int] = set()
        """The numbers of the jobs that the person stopped while they waited."""
        self._mesh: tuple[dict[str, str], SolveState] | None = None
        """The ids of the last mesh that this process made (`Mesh.made_by`) and its state."""
        self._read: dict[str, str] = {}
        """The key of the read of each reference whose `reference` was sent, by name."""
        self._stopped_key: dict[str, str] = {}
        """The key of each reference whose read the person stopped and whose `Stopped`
        reference was sent, by name."""
        self._source_sent: dict[str, str] = {}
        """The digest of the `source` of each outside file that the job `sources` made or
        failed to make, by its shown path."""
        self._source_stopped: dict[str, str] = {}
        """The digest of each `source` that a stopped job `sources` did not make, by the shown
        path of its file."""
        self._results: ResultsState | None = None
        """The state of the kept results of the picture now."""
        self._listed: tuple[str, tuple[dict[str, Any], ...]] = ("", ())
        """The craft name and the lines of the last list of the kept results."""
        self._waiting: _Waiting | None = None
        """The picture whose kept results wait for the platform text."""
        self._busy = False
        """True while a picture is made."""
        self._kept_absent = False
        """The store folder did not exist when the server started (`kept_absent`)."""

    def picture(self, number: int, *, cause: str, files: Sequence[str] = (),
                write: Sequence[dict[str, Any]] = (), skip: Sequence[str] = (),
                platform: dict[str, str] | None = None,
                newer: Callable[[float], bool] = lambda wait_s: False) -> None:
        """Make the picture `number` and send its messages (module docstring). `cause` and
        `files` go into each `picture` message. `write`: the changes of the params file to
        apply before the load, in their order. `skip`: the names of the jobs that do not run.
        `platform`: the platform text of the device. `newer(wait_s)`: True when a newer
        picture command waits (it waits at most `wait_s` for one). The current folder and
        `sys.path` are the same after it."""
        folder, path = os.getcwd(), list(sys.path)
        self._skipped = {job for job in self._skipped if job > 1000 * number}
        self._busy = True
        try:
            self._picture(number, cause=cause, files=files, write=write, skip=skip,
                          platform=platform, newer=newer)
        finally:
            self._busy = False
            os.chdir(folder)
            sys.path[:] = path
        # the platform came while the picture was made
        if self._waiting is not None and self._platform is not None and not newer(0.0):
            self._list_waiting()

    def skip(self, job: int) -> None:
        """The job `job` does not run: the person stopped it while it waited."""
        self._skipped.add(int(job))

    def _picture(self, number: int, *, cause: str, files: Sequence[str],
                 write: Sequence[dict[str, Any]], skip: Sequence[str],
                 platform: dict[str, str] | None, newer: Callable[[float], bool]) -> None:
        import hydrosandbox as hs
        from hydrosandbox_studio import documents

        if platform is not None:
            self._platform = dict(platform)
        head = {"type": "picture", "picture": number, "state": "loading", "cause": cause,
                "files": list(files)}
        self._send(head, [])
        refused = [text for text in map(self._write, write) if text is not None]
        data, read, loaded = self._load(number)
        code = self._code = None if data is None else hashlib.sha256(data).hexdigest()
        if isinstance(loaded, MemoryError):
            self._memory(number, None)
        if isinstance(loaded, BaseException):
            if not isinstance(loaded, Exception):  # SystemExit or KeyboardInterrupt
                self._exit_error(number, loaded)
            elif isinstance(loaded, hs.HsError) and loaded.data.get("error") == "MemoryError":
                self._memory(number, loaded)
            else:
                self._error(number, loaded)
            self._send(documents.params_message(number, self._file, self._parameters, read,
                                                refused, over=True), [])
            self._send({**head, "state": "failed"}, [])
            return
        parameters = self._parameters
        try:
            outside = hs.outside_files(loaded.craft)
            self._files(number, documents.outside_document(outside, self._file.parent,
                                                          loaded.craft))
            parameters = self._parameters = documents.parameters(loaded)
            first = self._part_1(number, loaded, code, outside,
                                 documents.params_message(number, self._file, parameters, read,
                                                          refused), skip)
        except MemoryError:
            self._memory(number, None)
        except Exception as error:  # noqa: BLE001 (the picture fails; the process stays)
            if isinstance(error, CutStopped):
                self._send({"type": "error", "picture": number, "kind": "CutStopped",
                            "message": str(error), "file": None, "line": None,
                            "code": code}, [])
            else:
                self._error(number, error)
            self._send(documents.params_message(number, self._file, parameters, read, refused,
                                                over=True), [])
            self._send({**head, "state": "failed"}, [])
            return
        self._send({**head, "state": "shape"}, [])
        try:
            done = self._part_2(number, loaded, first, skip, newer)
        except MemoryError:
            self._memory(number, None)
        if done:
            self._send({**head, "state": "complete"}, [])

    def _load(self, number: int) -> tuple[bytes | None, ParamsBytes,
                                          hs.Loaded | BaseException]:
        """`hs.load` of the craft file: the bytes of the craft file that it read (None: no
        file), the bytes of the params file that it read (`documents.params_bytes`), and the
        craft or the error that the load raised. `hs.load` reads the two files itself: their
        bytes are read before it and after it, and when they differ (a save came while the
        load ran) the load is made again. Thus the digest and the `params` of these bytes and
        the craft are of one text of each file. `loaded` comes after the last load: the time
        limit covers each load. A `SystemExit` of the `SIGTERM` of the server goes on
        (`worker.STOPPING`)."""
        import hydrosandbox as hs
        from hydrosandbox_studio.documents import params_bytes

        try:
            while True:
                data, read = self._bytes(), params_bytes(self._file)
                try:
                    loaded: hs.Loaded | BaseException = hs.load(self._file)
                except MemoryError as error:
                    return data, read, error
                except Exception as error:  # noqa: BLE001 (the picture fails; the process stays)
                    loaded = error
                except BaseException as error:  # SystemExit or KeyboardInterrupt of the craft file
                    if worker.STOPPING:
                        raise
                    loaded = error
                if (self._bytes(), params_bytes(self._file)) == (data, read):
                    return data, read, loaded
        finally:
            self._loaded(number)  # the end of the time limit of the load

    def _write(self, change: dict[str, Any]) -> str | None:
        """Apply the change `change` of the params file (module docstring): `{"name", "value",
        "set"}` (`set`: the set in use that the page showed; None: the written values) or
        `{"use"}`. None when it is written or changes nothing, else the words that say why it
        is not written (also when the file cannot be read or written: the process stays)."""
        import hydrosandbox as hs
        from hydrosandbox.project.params import params_path
        from hydrosandbox_studio import documents

        path = params_path(self._file)
        try:
            sets = hs.read_params(self._file)
        except hs.HsError as error:
            return documents.params_refusal(error, path)
        named = {name: dict(values) for name, values in ({} if sets is None else sets.sets).items()}
        if "use" in change:
            use = change["use"]
            if use is not None and use not in named:
                listed = ", ".join(repr(name) for name in named) or "none"
                return f"the params file has no set {use!r}; its sets are: {listed}"
            made = None if sets is None and use is None else hs.ParamSets(named, use=use)
        else:
            name, value = change["name"], float(change["value"])
            asked = {each["name"]: each for each in self._parameters}
            if name not in asked:
                listed = ", ".join(repr(each) for each in asked) or "none"
                return (f"the craft file asks no parameter {name!r}; its parameters are: "
                        f"{listed}")
            low, high = asked[name]["low"], asked[name]["high"]
            if not low <= value <= high:
                return (f"{name} = {value:g} is outside its range {low:g} to {high:g}; give a "
                        "value in the range")
            use = None if sets is None else sets.use
            if (change["set"] or "default") != (use or "default"):
                now = "the written values" if use is None else repr(use)
                return SET_CHANGED.format(now=now, name=name)
            if use is None and "default" in named:
                return NO_SET_IN_USE
            use = use or "default"
            named[use] = {**named.get(use, {}), name: value}
            made = hs.ParamSets(named, use=use)
        if made is not None and made != sets:
            try:
                hs.write_params(self._file, made)
            except (OSError, hs.HsError) as error:
                reason = (error.message.replace(f"{path.parent}{os.sep}", "")
                          if isinstance(error, hs.HsError) else documents.reason_of(error))
                return documents.UNWRITABLE_PARAMS.format(file=path.name, reason=reason)
        return None

    def _bytes(self) -> bytes | None:
        """The bytes of the craft file, or None when there is no file."""
        try:
            return self._file.read_bytes()
        except OSError:
            return None

    def platform(self, info: dict[str, str]) -> None:
        """Keep the answer of the child that reads the platform text of the device
        (`device.read`) for the kept results. When the kept results of the last picture wait
        for it and no picture is made now, list them (module docstring)."""
        self._platform = dict(info)
        if self._waiting is not None and not self._busy:
            self._list_waiting()

    def kept_absent(self) -> None:
        """The store folder did not exist when the server started (the pipe item
        `("kept_absent",)`, which each new process gets first). The studio made it at its first
        write, so a look at the folder now cannot tell it: an empty list of the kept results
        says it (`documents.NO_FOLDER`)."""
        self._kept_absent = True

    def close(self) -> None:
        """Forget the solid files of the process (`hydrosandbox.cad.solid_file.forget`)."""
        from hydrosandbox.cad import solid_file

        solid_file.forget()

    def _part_1(self, number: int, loaded: hs.Loaded, code: str | None,
                outside: tuple[hs.OutsideFile, ...], params: dict[str, Any],
                skip: Sequence[str]) -> _Part1:
        """The jobs of the cuts, the drawn surface and the documents (`code`: the digest of
        the text that the craft was made from; `outside`: the outside files of the craft;
        `params`: the `params` message of the load); then
        `craft`, `tree`, `params`, `scene`, each new `part` and the jobs done (module
        docstring). It raises `CutStopped` when the name of a cut is in `skip`."""
        import hydrosandbox as hs
        from hydrosandbox.cad import solid_file
        from hydrosandbox_studio import documents, scene

        craft, folder = loaded.craft, self._file.parent
        solids = frozenset((str(each.path), each.sha256) for each in outside
                           if each.kind == "solid_file")
        if self._solids is not None and solids != self._solids:
            solid_file.forget()
        sampling = (loaded.solve or hs.export.display_solve()).sampling
        cuts = [(name, each.sha256, sampling) for each in outside if each.kind == "solid_file"
                for name in each.parts if (name, each.sha256, sampling) not in self._cut]
        jobs = [self._job(number, k, f"cut {name}", name, [name],
                          NO_STORE_CUT if self._store.folder is None else None)
                for k, (name, _, _) in enumerate(cuts, 1)]
        stopped = [job["name"] for job in jobs if job["name"] in skip]
        if stopped:
            first = stopped[0].removeprefix("cut ")
            for job in jobs:
                message = (STOPPED if job["name"] in stopped
                           else f"not made: the cut of {first} was stopped")
                self._send({**job, "state": "stopped", "message": message}, [])
            raise CutStopped("; ".join(CUT_STOPPED.format(part=name.removeprefix("cut "))
                                       for name in stopped))
        for job in jobs:
            self._send({**job, "state": "running"}, [])
        try:
            drawn = hs.export.shape_scene(craft, loaded.solve, store=self._store,
                                          kept=self._kept)
            state = self._state_now(loaded)
            self._results = self._results_before(loaded)
            nodes = documents.tree(loaded, outside, state, self._results)
            made = [{"type": "craft", "picture": number, "name": craft.name,
                     "set": loaded.set_name, "code": code,
                     "things": documents.things(loaded, outside),
                     "files": documents.outside_document(outside, folder, craft)},
                    {"type": "tree", "picture": number, "nodes": nodes},
                    params,
                    scene.scene_message(number, drawn)]
            parts = [scene.part_message(part, drawn.part_ids[part.name])
                     for part in drawn.parts
                     if self._parts.get(part.name) != drawn.part_ids[part.name]]
        except Exception:
            for job in jobs:
                self._send({**job, "state": "failed"}, [])
            raise
        self._cut.update(cuts)
        self._kept = {drawn.part_ids[part.name]: part for part in drawn.parts}
        self._parts = {part.name: drawn.part_ids[part.name] for part in drawn.parts}
        self._solids = solids
        self._waiting = None  # the tree of this picture replaces the rows that waited
        # the session and the page drop each reference and source that this `craft` does not
        # name: forget what was sent of them now, also when the jobs of this picture do not run
        names = {reference.name for reference in craft.references}
        shown = {documents.shown(each.path, folder) for each in outside}
        self._read = {name: key for name, key in self._read.items() if name in names}
        self._stopped_key = {name: key for name, key in self._stopped_key.items()
                             if name in names}
        self._source_sent = {path: digest for path, digest in self._source_sent.items()
                             if path in shown}
        self._source_stopped = {path: digest for path, digest in self._source_stopped.items()
                                if path in shown}
        for header in made:
            self._send(header, [])
        for header, frames in parts:
            self._send(header, frames)
        for job in jobs:
            self._send({**job, "state": "done"}, [])
        return _Part1(len(jobs), outside, state, nodes)

    def _state_now(self, loaded: hs.Loaded) -> SolveState:
        """The state of the mesh before the jobs: `current` with the checks and the warnings of
        the last mesh when its ids are the ids of now, else `waiting` with the names of the ids
        that changed. The drag tables that a check of the store needs the mesh for wait."""
        import hydrosandbox as hs
        from hydrosandbox.project.status import changed_of
        from hydrosandbox.store import Entry
        from hydrosandbox_studio.documents import SolveState

        solve = loaded.solve or hs.export.display_solve()
        now = {"shape": loaded.craft.ids.shape, "mesh": solve.mesh_id, "code": hs.code_id()}
        tables, missing = self._tables(loaded, ready=False)
        if self._mesh is not None and self._mesh[0] == now:
            return replace(self._mesh[1], tables=tables, missing=missing, tables_message=None)
        changed = () if self._mesh is None else changed_of(
            Entry("mesh", "", loaded.craft.name, "", self._mesh[0], ""), now)
        return SolveState("waiting", changed=tuple(changed), tables=tables, missing=missing)

    def _tables(self, loaded: hs.Loaded,
                ready: bool) -> tuple[str | None, tuple[dict[str, Any], ...]]:
        """The state of the drag tables and the jobs of the missing ones. With the kept tables
        and a store folder, the check needs the mesh: (None, ()) when `ready` is False."""
        import hydrosandbox as hs
        from hydrosandbox_studio import documents

        solve = loaded.solve
        tables = None if solve is None else solve.tables
        if solve is None or tables is None:
            return "none", ()
        if not isinstance(tables, str):
            return "given", ()
        if self._store.folder is None:
            return "no store", ()
        if not ready:
            return None, ()
        with warnings.catch_warnings():  # the mesh job took the warnings of this mesh
            warnings.simplefilter("ignore")
            jobs = hs.tables_needed(loaded.craft, solve, store=self._store)
        if not jobs:
            return "kept", ()
        return "missing", tuple(documents.table_document(job) for job in jobs)

    def _part_2(self, number: int, loaded: hs.Loaded, first: _Part1, skip: Sequence[str],
                newer: Callable[[float], bool]) -> bool:
        """The second part of the picture (module docstring). False when a newer picture
        command came: the picture is not complete."""
        import hydrosandbox as hs
        from hydrosandbox_studio import documents

        craft = loaded.craft
        state = first.solve
        if state.mesh == "current" and state.tables is None:
            state = self._checked_tables(loaded, state)
        tree = self._solve_sent(number, loaded, first, state, first.tree)
        if newer(SETTLE_S):
            return False
        results = self._results
        assert results is not None
        if results.state in ("no store", "no solve"):  # no job
            self._send(documents.results_message(number, results), [])
        keys = {reference.name: hs.reference.key(reference, hs.reference.BUDGET)
                for reference in craft.references}
        wait = (results.state == "waiting" and loaded.solve is not None
                and not self._platform_known(loaded.solve))
        work: list[tuple[str, hs.Reference | None]] = [] if state.mesh == "current" else [
            ("mesh", None)]
        for reference in craft.references:
            name, key = f"reference {reference.name}", keys[reference.name]
            # a stopped read is not read; its stop is said again only for a new key
            if (self._stopped_key.get(reference.name) != key if name in skip
                    else self._read.get(reference.name) != key):
                work.append((name, reference))
        folder = self._file.parent
        due = self._sources_due(craft, first.outside)
        if due:
            work.append(("sources", None))
        if results.state == "waiting" and not wait:
            work.append(("results", None))
        meshed = [part.name for part in craft.parts if isinstance(part, hs.Foil | hs.Strut
                                                                  | hs.Pod)]

        def things(name: str, reference: hs.Reference | None) -> list[str]:
            if reference is not None:
                return [f"references.{reference.name}"]
            if name == "results":
                return []
            return meshed if name == "mesh" else [f"files.{shown}" for shown in due]

        jobs = [self._job(number, first.jobs + k, name,
                          None if reference is None else f"references.{reference.name}",
                          things(name, reference))
                for k, (name, reference) in enumerate(work, 1)]
        for job in jobs:
            self._send(job, [])
        for k, (job, (name, reference)) in enumerate(zip(jobs, work, strict=True)):
            if newer(0.0):
                for left, (left_name, _) in zip(jobs[k:], work[k:], strict=True):
                    # a stop of a waiting `sources` lasts: the newer picture does not make it
                    if left_name == "sources" and (left["id"] in self._skipped
                                                   or left_name in skip):
                        self._send({**left, "state": "stopped", "message": STOPPED}, [])
                        self._sources_stopped(due)
                        continue
                    self._send({**left, "state": "stopped", "message": STOPPED_NEWER}, [])
                return False
            file = None if reference is None else documents.shown(reference.file, folder)
            if job["id"] in self._skipped or name in skip:
                self._send({**job, "state": "stopped", "message": STOPPED}, [])
                if name == "mesh":  # the mesh does not wait for ever
                    state = replace(state, mesh="stopped", changed=(), message=STOPPED_MESH)
                    tree = self._solve_sent(number, loaded, first, state, tree)
                elif name == "sources":  # each source stays stopped until its digest changes
                    self._sources_stopped(due)
                elif name == "results":  # the next picture lists them again
                    self._results = replace(results, state="stopped", lines=(),
                                            message=STOPPED_RESULTS)
                    self._send(documents.results_message(number, self._results), [])
                    tree = self._tree_sent(number, loaded, first, state, tree)
                elif reference is not None:  # the page holds no read: a read of any key is new
                    self._read.pop(reference.name, None)
                    self._stopped_key[reference.name] = keys[reference.name]
                    self._send({"type": "reference", "name": reference.name, "file": file,
                                "error": {"kind": "Stopped", "message": STOPPED_READ}}, [])
                continue
            self._send({**job, "state": "running"}, [])
            ended: str | None = None
            try:
                if name == "mesh":
                    state, message = self._mesh_job(number, loaded, state)
                    tree = self._solve_sent(number, loaded, first, state, tree)
                elif name == "sources":
                    message = self._sources_job(craft, due)
                elif name == "results":
                    tree, ended, message = self._results_job(number, loaded, first, state,
                                                             tree)
                else:
                    assert reference is not None
                    self._stopped_key.pop(reference.name, None)
                    message = self._read_job(reference, file or "", keys[reference.name])
            except MemoryError:  # the memory band, and the process ends
                raise
            except Exception as error:  # the job fails; the picture goes on
                LOG.exception("a fault of the studio in the job %s", name)
                message = FAULT.format(kind=type(error).__name__, error=error)
            self._send({**job, "state": ended or ("done" if message is None else "failed"),
                        "message": message}, [])
        if wait:
            self._results = replace(results, message=documents.WAITING_PLATFORM)
            self._send(documents.results_message(number, self._results), [])
            tree = self._tree_sent(number, loaded, first, state, tree)
            self._waiting = _Waiting(number, loaded, first, state, tree)
        return not newer(0.0)

    def _solve_sent(self, number: int, loaded: hs.Loaded, first: _Part1, state: SolveState,
                    tree: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """Send the `tree` when it is not `tree`, then `solve`; the tree that was sent last."""
        from hydrosandbox_studio import documents

        # before the solve: the page reads the row Mesh with the solve
        nodes = self._tree_sent(number, loaded, first, state, tree)
        self._send(documents.solve_message(number, loaded, state), [])
        return nodes

    def _tree_sent(self, number: int, loaded: hs.Loaded, first: _Part1, state: SolveState,
                   tree: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """Send the `tree` of the mesh state `state` and of the kept results now when it is not
        `tree`; the tree that was sent last."""
        from hydrosandbox_studio import documents

        assert self._results is not None
        nodes = documents.tree(loaded, first.outside, state, self._results)
        if nodes != tree:
            self._send({"type": "tree", "picture": number, "nodes": nodes}, [])
        return nodes

    def _results_before(self, loaded: hs.Loaded) -> ResultsState:
        """The state of the kept results before the job: `no store`, `no solve`, or `waiting`
        with the lines of the last list of this craft."""
        from hydrosandbox_studio.documents import ResultsState

        if self._store.folder is None:
            return ResultsState("no store")
        store = str(self._store.folder)
        if loaded.solve is None:
            return ResultsState("no solve", store=store)
        name, lines = self._listed
        return ResultsState("waiting", lines=lines if name == loaded.craft.name else (),
                            store=store)

    def _platform_known(self, solve: hs.Solve) -> bool:
        """True when the status of `solve` can run: the engine reference gives its own
        platform; the engine warp needs the answer of the child of the server."""
        return solve.engine != "warp" or self._platform is not None

    def _results_job(self, number: int, loaded: hs.Loaded, first: _Part1, state: SolveState,
                     tree: list[dict[str, Any]]
                     ) -> tuple[list[dict[str, Any]], str | None, str | None]:
        """The job `results`: `results`, then the `tree` when it changed; the tree that was
        sent last, the end state of the job when it did not run (else None) and the message of
        a failure. With the kept drag tables and a mesh that failed or was stopped, no status
        runs: it would make the mesh."""
        from hydrosandbox.mesh.solve import KEPT
        from hydrosandbox_studio import documents
        from hydrosandbox_studio.documents import ResultsState

        solve = loaded.solve
        ended: str | None = None
        if solve is not None and solve.tables == KEPT and state.mesh in NOT_RUN:
            self._results = ResultsState("not checked", store=str(self._store.folder),
                                         message=documents.NO_RESULTS_CHECK[state.mesh])
            ended, message = "failed", NOT_RUN[state.mesh]
        else:
            self._results = self._status(loaded)
            message = self._results.message if self._results.state == "failed" else None
        self._send(documents.results_message(number, self._results), [])
        return self._tree_sent(number, loaded, first, state, tree), ended, message

    def _list_waiting(self) -> None:
        """List the kept results of the picture that waits for the platform text. A fault of
        the studio fails the results (with the words of `FAULT`); the process stays."""
        from hydrosandbox_studio import documents
        from hydrosandbox_studio.documents import ResultsState

        waiting, self._waiting = self._waiting, None
        if waiting is None:
            return
        try:
            self._results_job(waiting.number, waiting.loaded, waiting.first, waiting.solve,
                              waiting.tree)
        except MemoryError:  # the memory band, and the process ends
            raise
        except Exception as error:  # the results fail; the process stays
            LOG.exception("a fault of the studio in the list of the kept results")
            self._results = ResultsState("failed", store=str(self._store.folder),
                                         message=FAULT.format(kind=type(error).__name__,
                                                              error=error))
            self._send(documents.results_message(waiting.number, self._results), [])
            try:  # the rows say it: they no longer wait for the platform
                self._tree_sent(waiting.number, waiting.loaded, waiting.first, waiting.solve,
                                waiting.tree)
            except Exception:  # the process stays; the next picture sends its tree
                LOG.exception("a fault of the studio in the tree of the kept results")

    def _status(self, loaded: hs.Loaded) -> ResultsState:
        """The kept results of the craft now (`hs.status` with the store), with the answer of
        the child for the engine warp, with no line of the kind `mesh`, each line with the key
        of its row (module docstring). A store folder that does not exist yet is said. An error
        of the core, or a fault of the studio (with the words of `FAULT`), fails the results."""
        import hydrosandbox as hs
        from hydrosandbox_studio import documents
        from hydrosandbox_studio.documents import ResultsState

        solve = loaded.solve
        assert solve is not None and self._store.folder is not None
        store = str(self._store.folder)
        info = (self._platform or {}) if solve.engine == "warp" else {}
        if "failed" in info:
            return ResultsState("failed", message=info["failed"], store=store)
        try:
            with warnings.catch_warnings():  # the mesh job took the warnings of this mesh
                warnings.simplefilter("ignore")
                found = hs.status(loaded.craft, solve, store=self._store,
                                  platform=info.get("platform"),
                                  no_device=info.get("no_device")).document()
        except MemoryError:  # the memory band, and the process ends
            raise
        except hs.HsError as error:
            return ResultsState("failed", message=error.message, store=store)
        except Exception as error:  # the results fail; the picture goes on
            LOG.exception("a fault of the studio in the job results")
            return ResultsState("failed", message=FAULT.format(kind=type(error).__name__,
                                                               error=error), store=store)
        lines = tuple({**line, "row": documents.row_key(line["kind"], line["label"])}
                      for line in found["lines"] if line["kind"] != "mesh")
        self._listed = (loaded.craft.name, lines)
        absent = not lines and self._kept_absent
        return ResultsState("listed", lines=lines, store=found["store"], code=found["code"],
                            no_device=found["no_device"],
                            message=documents.NO_FOLDER.format(folder=store) if absent else None)

    def _checked_tables(self, loaded: hs.Loaded, state: SolveState) -> SolveState:
        """`state` with the check of the kept drag tables (`_tables`, the mesh is there). An
        error of the core in the check, or a fault of the studio, is the message of the tables:
        they are `not checked`."""
        import hydrosandbox as hs

        try:
            tables, missing = self._tables(loaded, ready=True)
        except hs.HsError as error:
            return replace(state, tables="not checked", missing=(),
                           tables_message=error.message)
        except MemoryError:  # the memory band, and the process ends
            raise
        except Exception as error:  # the picture goes on
            LOG.exception("a fault of the studio in the check of the drag tables")
            return replace(state, tables="not checked", missing=(),
                           tables_message=FAULT.format(kind=type(error).__name__, error=error))
        return replace(state, tables=tables, missing=missing, tables_message=None)

    def _mesh_job(self, number: int, loaded: hs.Loaded,
                  state: SolveState) -> tuple[SolveState, str | None]:
        """The job `mesh`: the mesh of now (`hs.mesh_unchecked`, with the store) and the
        `lattice` of each lifting part; the new state and the message of a failure. A fault of
        the studio fails the mesh with the words of `FAULT`."""
        import hydrosandbox as hs
        from hydrosandbox_studio import documents, scene
        from hydrosandbox_studio.documents import SolveState

        craft = loaded.craft
        try:
            try:
                with warnings.catch_warnings(record=True) as caught:
                    warnings.simplefilter("always")  # each warning, whatever the filters say
                    mesh = hs.mesh_unchecked(craft, loaded.solve or hs.export.display_solve(),
                                             store=self._store)
            except hs.HsError as error:
                self._mesh = None
                return replace(state, mesh="failed", changed=(), message=error.message), \
                    error.message
            for header, frames in scene.lattice_messages(craft, mesh):
                self._send(header, frames)
            made = SolveState("current", checks=documents.checks_of(mesh.report),
                              warnings=documents.warnings_of(
                                  (str(each.message) for each in caught), craft),
                              tables=state.tables, missing=state.missing,
                              tables_message=state.tables_message)
        except MemoryError:  # the memory band, and the process ends
            raise
        except Exception as error:  # the job fails; the picture goes on
            LOG.exception("a fault of the studio in the job mesh")
            self._mesh = None
            message = FAULT.format(kind=type(error).__name__, error=error)
            return replace(state, mesh="failed", changed=(), message=message), message
        if made.tables is None:
            made = self._checked_tables(loaded, made)
        self._mesh = (dict(mesh.made_by), made)
        return made, None

    def _read_job(self, reference: hs.Reference, file: str, key: str) -> str | None:
        """The job of a reference: its read (`hs.reference.read`, with the store) and its
        `reference` message, or the `reference` with the error; the message of a failure. The
        key `key` is kept also for a failure: the same key is not read again."""
        import hydrosandbox as hs
        from hydrosandbox_studio import scene

        self._read[reference.name] = key
        try:
            read = hs.reference.read(reference, store=self._store)
            header, frames = scene.reference_message(read, file)
        except MemoryError:  # the memory band, and the process ends
            raise
        except Exception as error:  # the job fails; the picture goes on
            if isinstance(error, hs.HsError):
                kind, message = error.kind, error.message
            else:
                LOG.exception("a fault of the studio in the read of %s", reference.name)
                kind, message = "InternalError", FAULT.format(kind=type(error).__name__,
                                                              error=error)
            self._send({"type": "reference", "name": reference.name, "file": file,
                        "error": {"kind": kind, "message": message}}, [])
            return message
        self._send(header, frames)
        return None

    def _sources_due(self, craft: hs.Craft, outside: tuple[hs.OutsideFile, ...]
                     ) -> dict[str, tuple[hs.OutsideFile, str]]:
        """The outside files whose `source` the job `sources` makes, by their shown path, each
        with the digest of its `source` (`sources.key`): a digest that was not sent, failed or
        stopped. (`_part_1` forgets the digests of the files that the craft no longer has.)"""
        from hydrosandbox_studio import documents, sources

        folder = self._file.parent
        now = {documents.shown(each.path, folder): (each, sources.key(each, craft))
               for each in outside}
        return {shown: (each, digest) for shown, (each, digest) in now.items()
                if digest not in (self._source_sent.get(shown),
                                  self._source_stopped.get(shown))}

    def _sources_job(self, craft: hs.Craft,
                     due: dict[str, tuple[hs.OutsideFile, str]]) -> str | None:
        """The job `sources`: the `source` of each file of `due` (`sources.source_message`);
        the message of a failure. A file whose `source` fails gets a `source` with the error
        (the kind and the message of an error of the core; `InternalError` and the words of
        `FAULT` for a fault of the studio), and the job fails; the other files are made. The
        digest of a file is kept also when its `source` fails: the same digest is not made
        again."""
        import hydrosandbox as hs
        from hydrosandbox_studio import sources

        failed = []
        for shown, (each, digest) in due.items():
            self._source_sent[shown] = digest
            self._source_stopped.pop(shown, None)
            try:
                header, frames = sources.source_message(each, craft, self._file.parent)
            except MemoryError:  # the memory band, and the process ends
                raise
            except Exception as error:  # the job fails; the other files are made
                if isinstance(error, hs.HsError):
                    kind, message = error.kind, error.message
                else:
                    LOG.exception("a fault of the studio in the source of %s", shown)
                    kind, message = "InternalError", FAULT.format(kind=type(error).__name__,
                                                                  error=error)
                failed.append(f"{shown}: {message}")
                self._send({"type": "source", "file": shown, "digest": digest,
                            "error": {"kind": kind, "message": message}}, [])
                continue
            self._send(header, frames)
        return "; ".join(failed) or None

    def _sources_stopped(self, due: dict[str, tuple[hs.OutsideFile, str]]) -> None:
        """The job `sources` was stopped: for each file of `due`, keep its digest as stopped
        and send its `source` with the error kind `Stopped`. The digest that was sent before
        is forgotten: the page now holds the stopped `source`, so a change back to that digest
        makes the `source` again."""
        for shown, (_, digest) in due.items():
            self._source_stopped[shown] = digest
            self._source_sent.pop(shown, None)
            self._send({"type": "source", "file": shown, "digest": digest,
                        "error": {"kind": "Stopped", "message": STOPPED_SOURCE}}, [])

    def _job(self, number: int, k: int, name: str, thing: str | None, things: list[str],
             message: str | None = None) -> dict[str, Any]:
        """The `job` message of the job `k` of the picture `number`, as `waiting`."""
        return {"type": "job", "id": 1000 * number + k, "picture": number, "name": name,
                "state": "waiting", "fraction": None, "message": message, "thing": thing,
                "things": things}

    def _error(self, number: int, error: Exception) -> None:
        """The `error` message of `error`: its kind, its message, the file and the line of its
        data (the file from the folder of the craft file), and the digest of the text of the
        craft file of the picture. Three errors name the params file, with no line, because the
        values of the params file are refused: the params file is not valid (`where` holds its
        path), the set names a parameter that the craft file does not ask (`UnknownKeys` of the
        field `params`), or a value of the set is outside its range (`written` is there and
        `source` holds the path). Each other error names the craft file and its line, also when
        the values of a set were in use. The band names the file to correct. The message names
        the files as the page shows them: the folder of the craft file is taken out. An error
        that is not an error of the core is a fault of the studio: it goes to the log with its
        traceback."""
        import hydrosandbox as hs
        from hydrosandbox.project.params import params_path
        from hydrosandbox_studio import documents

        if isinstance(error, hs.HsError):
            kind, message, data = error.kind, error.message, error.data
        else:
            LOG.exception("a fault of the studio in the picture %s", number)
            kind, data = "InternalError", {}
            message = FAULT.format(kind=type(error).__name__, error=error)
        file, line = data.get("file"), data.get("line")
        params = str(params_path(self._file))

        def names_params(key: str) -> bool:
            text = data.get(key)
            return isinstance(text, str) and params in text

        if (names_params("where")
                or (kind == "UnknownKeys" and data.get("field") == "params")
                or ("written" in data and names_params("source"))):
            file, line = params, None
        message = message.replace(f"{self._file.parent}{os.sep}", "")
        self._send({"type": "error", "picture": number, "kind": kind, "message": message,
                    "file": documents.shown(file, self._file.parent)
                    if isinstance(file, str) else None,
                    "line": line if isinstance(line, int) else None, "code": self._code}, [])

    def _exit_error(self, number: int, error: BaseException) -> None:
        """The `error` message of a craft file that raised `SystemExit` or `KeyboardInterrupt`:
        the line of the craft file in its traceback."""
        line = None
        trace = error.__traceback__
        while trace is not None:
            if trace.tb_frame.f_code.co_filename == str(self._file):
                line = trace.tb_lineno
            trace = trace.tb_next
        where = f"craft file {self._file.name}" + ("" if line is None else f", line {line}")
        self._send({"type": "error", "picture": number, "kind": "InvalidDefinition",
                    "message": f"{where}: the craft file raised {type(error).__name__}"
                               f"{error.args!r}: a craft file must not end the process; remove "
                               "the call or the raise",
                    "file": self._file.name, "line": line, "code": self._code}, [])

    def _memory(self, number: int, error: hs.HsError | None) -> NoReturn:
        """Send the `error` of a `MemoryError` and raise `MemoryError`: the process ends."""
        from hydrosandbox_studio import documents

        data = {} if error is None else error.data
        file, line = data.get("file"), data.get("line")
        place = "" if not isinstance(line, int) else f"line {line}: "
        limit = resource.getrlimit(resource.RLIMIT_AS)[0]
        self._send({"type": "error", "picture": number, "kind": "MemoryError",
                    "message": f"{place}the craft file asked for more memory than the worker "
                               f"process can have; {worker.memory_message(limit)}",
                    "file": documents.shown(file, self._file.parent)
                    if isinstance(file, str) else None,
                    "line": line if isinstance(line, int) else None, "code": self._code}, [])
        raise MemoryError("the craft file passed the memory limit of the worker process")
