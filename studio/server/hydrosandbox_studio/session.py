"""One session of a top file: the files, the load, the generation, the picture, and what was
sent on each connection.

`Session.open(send)` sends `session`, then the picture of the last load: `craft`, and when the
craft has a mesh `scene` and one `part` for each part. The first open loads the craft (in a
thread, under a generation number); a later open (a reload of the page, a second tab) gets the
same picture. For each connection the session keeps the hash of each part that it sent there,
and sends a `part` only when its hash changed.

The load uses `costly="kept"`: no costly step runs. A measure that waits is a check that waits;
a `NeedsKept` error is an error of the craft. The worker of the costly steps comes later.
"""

from __future__ import annotations

import os
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import anyio
import anyio.to_thread

import hydrosandbox as hs
from hydrosandbox.craft.output import kept_folder
from hydrosandbox_studio.messages import craft_message
from hydrosandbox_studio.protocol import PROTOCOL
from hydrosandbox_studio.scene import part_message, scene_message

Send = Callable[[dict[str, Any], list[bytes]], Awaitable[None]]
"""Send one message and its frames on one connection."""

KINDS = {".yaml": "yaml", ".yml": "yaml", ".csv": "csv"}
"""The kind of a file of the session, by its suffix. The session sends only these files."""


class NotReadable(Exception):
    """A file of the session cannot be read. The text of the error names the file."""


@dataclass(frozen=True)
class Picture:
    """The messages of one load: `craft`, and `scene` with the `part` messages (each with its
    frames) when the craft has a mesh. With no `t_s`."""

    generation: int
    craft: dict[str, Any]
    scene: dict[str, Any] | None
    parts: tuple[tuple[dict[str, Any], list[bytes]], ...]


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
        self._sent: dict[Send, dict[str, str]] = {}

    async def open(self, send: Send) -> None:
        """Send `session` and the picture on a new connection. Raises `NotReadable` when the top
        file or a file of the craft cannot be read (the connection gets `refused`)."""
        message = await anyio.to_thread.run_sync(session_message, self.top)
        await self._send(send, message, [])
        self._sent[send] = {}
        picture = await self._current()
        await self._send(send, picture.craft, [])
        if picture.scene is None:
            return
        await self._send(send, picture.scene, [])
        sent = self._sent[send]
        for header, frames in picture.parts:
            if sent.get(header["name"]) != header["hash"]:
                await self._send(send, header, frames)
                sent[header["name"]] = header["hash"]

    def close(self, send: Send) -> None:
        """Forget a connection that closed."""
        self._sent.pop(send, None)

    async def _current(self) -> Picture:
        async with self._lock:
            if self._picture is None:
                self._generation += 1
                self._picture = await anyio.to_thread.run_sync(
                    load_picture, self.top, dict(self.texts), self.kept, self._generation)
            return self._picture

    async def _send(self, send: Send, message: dict[str, Any], frames: list[bytes]) -> None:
        await send({**message, "t_s": time.monotonic() - self.start}, frames)


def load_picture(top: Path, texts: dict[Path, str], kept: Path | None,
                 generation: int) -> Picture:
    """Load the craft of `top` with the store of `kept` (`costly="kept"`), make its mesh (the
    display plan with no `mesh` key; a mesh that fails a gate is shown all the same) and its
    scene, and give the messages. A text with errors gives `craft` alone. Raises `NotReadable`
    when the top file cannot be read."""
    craft = report = made = failure = None
    try:
        store = hs.store.Store(kept_folder(top) if kept is None else kept)
        craft = hs.craft.load(top, texts, store, costly="kept")
        text = craft.text
    except hs.HsError as error:
        text = error.text if isinstance(error.text, hs.craft.Text) else _text(top, texts)
        failure = None if text.errors else error
    if craft is not None:
        vessel = craft.vessel
        display = craft.plan is None
        plan = hs.export.display_plan(vessel) if craft.plan is None else craft.plan
        try:
            mesh = hs.mesh_unchecked(vessel, plan, import_report=craft.import_report)
            report = mesh.report
            made = hs.export.scene(vessel, mesh, plan_is_display=display)
        except hs.HsError as error:
            failure, report = error, None
    message = craft_message(generation, text, craft, report, old=False, failure=failure)
    if made is None:
        return Picture(generation, message, None, ())
    parts = tuple(part_message(part) for part in made.parts)
    hashes = {header["name"]: header["hash"] for header, _ in parts}
    return Picture(generation, message, scene_message(generation, made, hashes), parts)


def _text(top: Path, texts: dict[Path, str]) -> hs.craft.Text:
    try:
        return hs.craft.read(top, texts)
    except hs.InvalidCraft as error:
        raise NotReadable(f"the top file {top} cannot be read: {_first(error)}") from error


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
