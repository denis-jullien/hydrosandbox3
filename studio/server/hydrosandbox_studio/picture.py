"""The picture of one load: from a top file to the `session` message and to the messages of
the picture (`craft`, `scene`, `part`). Plain functions, no session state.

`load_picture` loads with `costly="kept"`: no costly step runs in the server. A measure that
waits is a check that waits; a load that needs a kept cut (`NeedsKept`) is not an error, the
craft waits for its `load` job (`Picture.needs`). It does not raise: a fault of the studio is
an `InternalError` in the `craft` message, and its traceback is in the log.
"""

from __future__ import annotations

import logging
import os
from dataclasses import dataclass
from pathlib import Path
from types import MappingProxyType
from typing import Any

import hydrosandbox as hs
from hydrosandbox.craft.files import Description
from hydrosandbox.craft.output import kept_folder
from hydrosandbox.craft.result import made_by, read_placed
from hydrosandbox_studio.craft import Names, names_of
from hydrosandbox_studio.messages import craft_message
from hydrosandbox_studio.protocol import PROTOCOL
from hydrosandbox_studio.scene import part_message, scene_message

LOG = logging.getLogger("hydrosandbox_studio")
"""The log of the server. A fault of the studio goes here with its traceback."""
FAULT = "a fault of the studio in the load of the picture"

KINDS = {".yaml": "yaml", ".yml": "yaml", ".csv": "csv"}
"""The kind of a file of the session, by its suffix. The session sends only these files."""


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
    in the messages, `craft` has `vessel: null` and the fault as an error of no group
    (`fault_text`): each group but Mesh has the state `error`, and Mesh is `missing`. No
    `scene` then. The picture is kept for the generation: a new open with the same files does
    not load again."""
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
