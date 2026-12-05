"""In the worker process: the loop of the process (`serve`) and the pictures of the craft file
(`Maker`).

A picture has a number (from 1). Its first part is made at once:

1. `picture` with the state `loading`, then `hs.load` of the craft file. When `hs.load`
   returns or raises, the pipe item `("loaded", number)` goes to the server: the time limit
   of the load ends there, so it covers the code of the craft file only.
2. `code` (only when the bytes of the craft file changed). When the load fails: `error`,
   `params` (the parameters of the last load that passed) and `picture` with the state
   `failed`.
3. The job `cut <part>` (`running`) of each solid part that is not cut yet, then the drawn
   surface (`hs.export.shape_scene`, with no lattice) and each document. Only when all are
   made: `craft`, `tree`, `params`, `scene`, a `part` for each part whose digest changed (the
   id of the drawn part), the jobs `done`, then `picture` with the state `shape`. When this
   fails: the jobs `failed`, `error`, `params` (the parameters of this load: the parameters
   card can then change the value or the set that broke the shape) and `picture` `failed`.
   So a failed picture sends no `craft`, `tree` or `scene`, and the page keeps the last good
   picture whole.

The maker keeps what is slow to make again: the store (`hs.Store`), the part pictures of the
last picture (by the id of the drawn part: `kept=` of `shape_scene`) and the digest of each
message that it sent. A solid part whose file it has not cut in this process gets a job
`cut <part>` around the drawn surface. It calls `hydrosandbox.cad.solid_file.forget()` when
the set of the solid files of the craft changes, and at `close`.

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
from collections.abc import Callable, Sequence
from multiprocessing.connection import Connection
from pathlib import Path
from typing import TYPE_CHECKING, Any, NoReturn

from hydrosandbox_studio import worker

if TYPE_CHECKING:
    import hydrosandbox as hs

SETTLE_S = 0.15
"""The wait for a newer command after the first part of a picture, before its first job."""
NO_STORE_CUT = ("no store folder: the cuts are made again at each start; --kept FOLDER keeps "
                "them")
LOG = logging.getLogger("hydrosandbox_studio.maker")

Send = Callable[[dict[str, Any], list[bytes]], None]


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
                  loaded=lambda number: connection.send(("loaded", number)))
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
    while True:
        try:
            commands = [connection.recv()]
            while connection.poll(0):
                commands.append(connection.recv())
        except EOFError:
            return
        pictures = [each for each in commands if each[0] == "picture"]
        for each in commands:
            if each[0] == "platform":
                maker.platform(each[1])
        if not pictures:
            continue  # a `skip`: no job of the first part waits
        _, number, options = pictures[-1]
        files = list(dict.fromkeys(name for each in pictures for name in each[2]["files"]))
        maker.picture(number, cause=options["cause"], files=files, write=options["write"],
                      skip=options["skip"], platform=options["platform"],
                      newer=connection.poll)


class Maker:
    """The pictures of the craft file `craft_file` (module docstring), with the store `store`.
    `send(header, frames)` sends one message."""

    def __init__(self, craft_file: Path, store: hs.Store, send: Send, *,
                 loaded: Callable[[int], None] = lambda number: None) -> None:
        self._file = Path(craft_file).resolve()
        self._store = store
        self._send = send
        self._code: str | None = None
        self._parts: dict[str, str] = {}
        self._kept: dict[str, hs.export.PartScene] = {}
        self._loaded = loaded
        self._parameters: list[dict[str, Any]] = []
        """The parameters of the last load that passed."""
        self._solids: frozenset[tuple[str, str]] | None = None
        self._cut: set[tuple[str, str, Any]] = set()
        """The cuts made in this process: the part, the SHA-256 of its file and the sampling
        of the solve."""
        self._platform: dict[str, str] | None = None

    def picture(self, number: int, *, cause: str, files: Sequence[str] = (),
                write: dict[str, Any] | None = None, skip: Sequence[str] = (),
                platform: dict[str, str] | None = None,
                newer: Callable[[float], bool] = lambda wait_s: False) -> None:
        """Make the first part of the picture `number` and send its messages. `cause` and
        `files` go into each `picture` message. `platform`: the platform text of the device.
        This version does not read `write` (a change of the params file before the load),
        `skip` (jobs that do not run) and `newer` (a newer command waits): the first part has
        no job that can wait. The current folder and `sys.path` are the same after it."""
        folder, path = os.getcwd(), list(sys.path)
        try:
            self._picture(number, cause=cause, files=files, platform=platform)
        finally:
            os.chdir(folder)
            sys.path[:] = path

    def _picture(self, number: int, *, cause: str, files: Sequence[str],
                 platform: dict[str, str] | None) -> None:
        import hydrosandbox as hs
        from hydrosandbox_studio import documents

        if platform is not None:
            self.platform(platform)
        head = {"type": "picture", "picture": number, "state": "loading", "cause": cause,
                "files": list(files)}
        self._send(head, [])
        data = self._file.read_bytes() if self._file.is_file() else None
        try:
            try:
                loaded = hs.load(self._file)
            finally:
                self._loaded(number)  # the end of the time limit of the load
        except MemoryError:
            self._code_message(data)
            self._memory(number, None)
        except Exception as error:  # noqa: BLE001 (the picture fails; the process stays)
            self._code_message(data)
            if isinstance(error, hs.HsError) and error.data.get("error") == "MemoryError":
                self._memory(number, error)
            self._error(number, error)
            self._send(documents.params_message(number, self._file, self._parameters), [])
            self._send({**head, "state": "failed"}, [])
            return
        except BaseException as error:  # SystemExit or KeyboardInterrupt of the craft file
            if worker.STOPPING:
                raise
            self._code_message(data)
            self._exit_error(number, error)
            self._send(documents.params_message(number, self._file, self._parameters), [])
            self._send({**head, "state": "failed"}, [])
            return
        self._code_message(data)
        parameters = self._parameters
        try:
            parameters = self._parameters = documents.parameters(loaded)
            self._part_1(number, loaded, parameters)
        except MemoryError:
            self._memory(number, None)
        except Exception as error:  # noqa: BLE001 (the picture fails; the process stays)
            self._error(number, error)
            self._send(documents.params_message(number, self._file, parameters), [])
            self._send({**head, "state": "failed"}, [])
            return
        self._send({**head, "state": "shape"}, [])

    def platform(self, info: dict[str, str]) -> None:
        """Keep the platform text of the device for the job of the kept results."""
        self._platform = dict(info)

    def close(self) -> None:
        """Forget the solid files of the process (`hydrosandbox.cad.solid_file.forget`)."""
        from hydrosandbox.cad import solid_file

        solid_file.forget()

    def _part_1(self, number: int, loaded: hs.Loaded, parameters: list[dict[str, Any]]) -> None:
        """The jobs of the cuts, the drawn surface and the documents; then `craft`, `tree`,
        `params`, `scene`, each new `part` and the jobs done (module docstring)."""
        import hydrosandbox as hs
        from hydrosandbox.cad import solid_file
        from hydrosandbox_studio import documents, scene

        craft, folder = loaded.craft, self._file.parent
        outside = hs.outside_files(craft)
        solids = frozenset((str(each.path), each.sha256) for each in outside
                           if each.kind == "solid_file")
        if self._solids is not None and solids != self._solids:
            solid_file.forget()
        sampling = (loaded.solve or hs.export.display_solve()).sampling
        cuts = [(name, each.sha256, sampling) for each in outside if each.kind == "solid_file"
                for name in each.parts if (name, each.sha256, sampling) not in self._cut]
        jobs = [self._job(number, k, name) for k, (name, _, _) in enumerate(cuts, 1)]
        for job in jobs:
            self._send({**job, "state": "running"}, [])
        try:
            drawn = hs.export.shape_scene(craft, loaded.solve, store=self._store,
                                          kept=self._kept)
            made = [{"type": "craft", "picture": number, "name": craft.name,
                     "set": loaded.set_name, "things": documents.things(loaded, outside),
                     "files": documents.outside_document(outside, folder)},
                    {"type": "tree", "picture": number,
                     "nodes": documents.tree(loaded, outside, self._store.folder)},
                    documents.params_message(number, self._file, parameters),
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
        for header in made:
            self._send(header, [])
        for header, frames in parts:
            self._send(header, frames)
        for job in jobs:
            self._send({**job, "state": "done"}, [])

    def _job(self, number: int, k: int, part: str) -> dict[str, Any]:
        return {"type": "job", "id": 1000 * number + k, "picture": number,
                "name": f"cut {part}", "state": "waiting", "fraction": None,
                "message": NO_STORE_CUT if self._store.folder is None else None,
                "thing": part, "things": [part]}

    def _code_message(self, data: bytes | None) -> None:
        """`code`, when the bytes of the craft file are not those of the last `code`."""
        if data is None:
            return
        digest = hashlib.sha256(data).hexdigest()
        if digest != self._code:
            self._send({"type": "code", "file": self._file.name, "digest": digest,
                        "text": data.decode("utf-8", errors="replace")}, [])
            self._code = digest

    def _error(self, number: int, error: Exception) -> None:
        """The `error` message of `error`: its kind, its message, and the file and the line of
        its data (the file from the folder of the craft file). An error that is not an error
        of the core is a fault of the studio: it goes to the log with its traceback."""
        import hydrosandbox as hs
        from hydrosandbox_studio import documents

        if isinstance(error, hs.HsError):
            kind, message, data = error.kind, error.message, error.data
        else:
            LOG.exception("a fault of the studio in the picture %s", number)
            kind, data = "InternalError", {}
            message = (f"a fault of the studio: {type(error).__name__}: {error}; the log of "
                       "the server has the traceback; report it")
        file, line = data.get("file"), data.get("line")
        self._send({"type": "error", "picture": number, "kind": kind, "message": message,
                    "file": documents.shown(file, self._file.parent)
                    if isinstance(file, str) else None,
                    "line": line if isinstance(line, int) else None}, [])

    def _exit_error(self, number: int, error: BaseException) -> None:
        """The `error` message of a craft file that raised `SystemExit` or `KeyboardInterrupt`:
        the line of the craft file in its traceback."""
        line = None
        trace = error.__traceback__
        while trace is not None:
            if trace.tb_frame.f_code.co_filename == str(self._file):
                line = trace.tb_lineno
            trace = trace.tb_next
        where = f"craft file {self._file}" + ("" if line is None else f", line {line}")
        self._send({"type": "error", "picture": number, "kind": "InvalidDefinition",
                    "message": f"{where}: the craft file raised {type(error).__name__}"
                               f"{error.args!r}: a craft file must not end the process; remove "
                               "the call or the raise",
                    "file": self._file.name, "line": line}, [])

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
                    "line": line if isinstance(line, int) else None}, [])
        raise MemoryError("the craft file passed the memory limit of the worker process")
