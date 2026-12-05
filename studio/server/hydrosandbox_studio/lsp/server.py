"""The state of the language server: the open craft files, the messages of the editor
(`Server.handle`) and the messages of the studio servers (`Server.studio`, `Server.lost`).

For each open craft file the server keeps the text and the version of the buffer, its link, the
held `picture`, `error`, `craft` and `solve` of the studio server, the last list of findings that
it published, the last cursor line with its version and the line that waits. It reads the saved
file at each use and keeps no copy of it.

- **Findings.** After each message of the studio server and each notification of the editor,
  the findings of the saved file are made (`findings.findings`). They are published when they
  are known and are not the last ones that were published. A close of the file and a lost link
  publish an empty list.
- **The cursor.** Each `textDocument/codeAction` is answered with no action. Its start line is
  the cursor. A repeat of the same version and line is dropped. In step, the things of the line
  go to the studio server as `select` (a line with no thing sends nothing). Out of step the line
  waits: when the `craft` of the saved text comes, the things of the line that waits are sent.
- **The jump.** A `reveal` of the studio server that is in step with the buffer asks the editor
  to show the line (`window/showDocument`, with no focus), or runs the command of `--editor`
  with `FILE:LINE:COLUMN`. The line then is the last cursor line, so the cursor signal that the
  jump makes selects nothing. Out of step: no jump, one log line.
- **The link.** A link is made off the thread of the editor (`background`): the requests of the
  editor are answered while a studio server starts. A link that cannot be made is told one time
  for each open of the file (then in the log); the next save tries again. A lost link (its
  socket closed) clears the findings, and the next save attaches again: no start in a loop.

A Python file that is not a craft file costs nothing: no link, no message, the answers `null`
and `[]`, and its text is not kept.
"""

from __future__ import annotations

import subprocess
import sys
import threading
import traceback
import urllib.parse
import webbrowser
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Protocol

from hydrosandbox_studio.lsp.findings import (
    OPEN_STUDIO,
    findings,
    first_character,
    hover,
    in_step,
    lens,
    saved,
    symbols,
)
from hydrosandbox_studio.lsp.lines import is_craft_file, split_lines, things_at
from hydrosandbox_studio.protocol import MOST_THINGS
from hydrosandbox_studio.registry import HOST

NAME = "hs lsp"
"""The name of the server that the editor shows."""
CAPABILITIES: dict[str, Any] = {
    "textDocumentSync": {"openClose": True, "change": 1, "save": {"includeText": False}},
    "hoverProvider": True,
    "codeActionProvider": True,
    "documentSymbolProvider": True,
    "codeLensProvider": {"resolveProvider": False},
    "executeCommandProvider": {"commands": [OPEN_STUDIO]},
}
"""What the server gives the editor. The text of a change is the whole text (`change: 1`)."""
METHOD_NOT_FOUND = -32601
INVALID_PARAMS = -32602
INTERNAL_ERROR = -32603
SHOW_ERROR, SHOW_WARNING, SHOW_INFO = 1, 2, 3
"""The types of a message of `window/showMessage` and `window/logMessage`."""

Message = dict[str, Any]


class Attached(Protocol):
    """The link of a craft file to its studio server (`link.Link`)."""

    port: int

    def send(self, message: Message) -> None: ...

    def close(self) -> None: ...


class NotKnown(Exception):
    """A request of a method that the server does not know."""


class BadParams(Exception):
    """A request whose parameters the server cannot use."""


@dataclass
class _File:
    """An open craft file (module docstring)."""

    uri: str
    path: Path
    text: str
    version: int | None
    name: str
    link: Attached | None = None
    picture: Message | None = None
    error: Message | None = None
    craft: Message | None = None
    solve: Message | None = None
    published: list[Message] | None = None
    error_shown: bool = False
    cursor: tuple[int | None, int] | None = None
    waiting: tuple[int | None, int] | None = None
    told: bool = False
    """The person got the message of a link that cannot be made."""
    attaching: bool = False
    """A link is being made."""
    lost_early: bool = False
    """The link that is being made was lost before the attach gave it: it is not kept."""
    open_page: bool = False
    """Open the page of the studio when the link that is being made is there."""


class Server:
    """The language server (module docstring). `write` writes one message to the editor;
    `attach(file)` gives the link of a craft file (it can raise); `editor` is the command of
    `--editor` (it gets `FILE:LINE:COLUMN`); `open_page` opens an address in the browser; `run`
    starts a command (as `subprocess.Popen`); `background(job)` runs a job off the thread of the
    editor (default: a new thread). One lock guards the state and the writes; no link is made,
    closed or used inside it."""

    def __init__(self, write: Callable[[Message], None], attach: Callable[[Path], Attached], *,
                 editor: list[str] | None = None,
                 open_page: Callable[[str], object] = webbrowser.open,
                 run: Callable[..., Any] = subprocess.Popen,
                 background: Callable[[Callable[[], None]], object] | None = None) -> None:
        self._write = write
        self._background = background or _in_thread
        self._attach = attach
        self._editor = list(editor) if editor else None
        self._open_page = open_page
        self._run = run
        self._lock = threading.RLock()
        self._files: dict[Path, _File] = {}
        self._show = False
        self._asked = 0
        self._shows: dict[str, str] = {}

    # The editor

    def handle(self, message: Message) -> bool:
        """Do what the message of the editor asks and answer it. False at `exit`: each link is
        closed and the server ends."""
        method, ident = message.get("method"), message.get("id")
        params = message.get("params")
        params = params if isinstance(params, dict) else {}
        if method is None:
            if ident is not None:
                self._answered(message)
            return True
        if method == "exit":
            self._end()
            return False
        if ident is None:
            notification = self._notifications().get(method)
            if notification is not None:
                try:
                    notification(params)
                except Exception:  # noqa: BLE001 (a fault of the server: it goes on)
                    traceback.print_exc(file=sys.stderr)
            return True
        try:
            request = self._requests().get(method)
            if request is None:
                raise NotKnown(f"the method {method} is not known")
            result = request(params)
        except NotKnown as error:
            self._reply_error(ident, METHOD_NOT_FOUND, str(error))
        except BadParams as error:
            self._reply_error(ident, INVALID_PARAMS, str(error))
        except Exception as error:  # noqa: BLE001 (a fault of the server: it goes on)
            traceback.print_exc(file=sys.stderr)
            self._reply_error(ident, INTERNAL_ERROR, f"{type(error).__name__}: {error}")
        else:
            self._send({"jsonrpc": "2.0", "id": ident, "result": result})
        return True

    def _requests(self) -> dict[str, Callable[[Message], Any]]:
        return {"initialize": self._initialize, "shutdown": lambda params: None,
                "textDocument/hover": self._hover, "textDocument/codeAction": self._cursor,
                "textDocument/documentSymbol": self._symbols,
                "textDocument/codeLens": self._lens,
                "workspace/executeCommand": self._command}

    def _notifications(self) -> dict[str, Callable[[Message], None]]:
        return {"textDocument/didOpen": self._opened, "textDocument/didChange": self._changed,
                "textDocument/didSave": self._saved, "textDocument/didClose": self._closed}

    def _initialize(self, params: Message) -> Message:
        window = _field(_field(params, "capabilities"), "window")
        with self._lock:
            self._show = _field(window, "showDocument").get("support") is True
        return {"capabilities": CAPABILITIES, "serverInfo": {"name": NAME}}

    def _opened(self, params: Message) -> None:
        document = _field(params, "textDocument")
        uri, text = document.get("uri"), document.get("text")
        path = _path(uri)
        if path is None or not isinstance(uri, str) or not isinstance(text, str):
            return
        if not is_craft_file(text):
            return
        with self._lock:
            file = self._files.get(path)
            if file is not None:
                file.text, file.version = text, _version(document)
                self._refresh(file)
                return
            file = _File(uri, path, text, _version(document), path.name)
            self._files[path] = file
        self._link(file)

    def _changed(self, params: Message) -> None:
        document = _field(params, "textDocument")
        changes = params.get("contentChanges")
        with self._lock:
            file = self._file(document)
            if file is None or not isinstance(changes, list) or not changes:
                return
            last = changes[-1]
            if not isinstance(last, dict) or not isinstance(last.get("text"), str):
                return
            file.text, file.version = last["text"], _version(document)
            self._refresh(file)

    def _saved(self, params: Message) -> None:
        document = _field(params, "textDocument")
        uri, path = document.get("uri"), _path(document.get("uri"))
        if path is None or not isinstance(uri, str):
            return
        with self._lock:
            file = self._files.get(path)
        if file is None:  # a file that was not a craft file: is it one now?
            try:
                text = path.read_text(encoding="utf-8", errors="replace")
            except OSError:
                return
            if not is_craft_file(text):
                return
            with self._lock:
                if path in self._files:
                    return
                file = _File(uri, path, text, None, path.name)
                self._files[path] = file
            self._link(file)
            return
        old: Attached | None = None
        with self._lock:
            if self._files.get(path) is not file:
                return
            if not is_craft_file(file.text):
                del self._files[path]
                old = file.link
                self._publish(file, [])
            else:
                self._refresh(file)
            again = path in self._files and file.link is None and not file.attaching
        if old is not None:
            _close(old)
        if again:
            self._link(file)

    def _closed(self, params: Message) -> None:
        with self._lock:
            file = self._file(_field(params, "textDocument"))
            if file is None:
                return
            del self._files[file.path]
            self._publish(file, [])
            link = file.link
        if link is not None:
            _close(link)

    def _hover(self, params: Message) -> Message | None:
        line = _field(params, "position").get("line")
        with self._lock:
            file = self._file(_field(params, "textDocument"))
            if file is None or file.craft is None or not isinstance(line, int):
                return None
            if not in_step(file.text, file.craft.get("code"), saved(file.path)):
                return None
            return hover(file.craft, file.text, line + 1)

    def _symbols(self, params: Message) -> list[Message]:
        with self._lock:
            file = self._file(_field(params, "textDocument"))
            if file is None or file.craft is None:
                return []
            if not in_step(file.text, file.craft.get("code"), saved(file.path)):
                return []
            return symbols(file.craft, file.text)

    def _lens(self, params: Message) -> list[Message]:
        with self._lock:
            file = self._file(_field(params, "textDocument"))
            return [] if file is None else lens(file.uri, file.text)

    def _cursor(self, params: Message) -> list[Message]:
        line = _field(_field(params, "range"), "start").get("line")
        later: list[Callable[[], None]] = []
        with self._lock:
            file = self._file(_field(params, "textDocument"))
            if file is None or not isinstance(line, int):
                return []
            key = (file.version, line)
            if key == file.cursor:
                return []
            file.cursor = key
            if file.craft is not None and in_step(file.text, file.craft.get("code"),
                                                   saved(file.path)):
                file.waiting = None
                self._select(file, line + 1, later)
            else:
                file.waiting = key
        for action in later:
            action()
        return []

    def _command(self, params: Message) -> None:
        if params.get("command") != OPEN_STUDIO:
            raise BadParams(f"the command {params.get('command')!r} is not known")
        arguments = params.get("arguments")
        uri = arguments[0] if isinstance(arguments, list) and arguments else None
        path = _path(uri)
        again = False
        with self._lock:
            file = None if path is None else self._files.get(path)
            if file is None:
                self._log(f"hs lsp: {uri} is not an open craft file: there is no studio to open",
                          SHOW_WARNING)
                return
            link = file.link
            if link is None:  # open the page when the link is there
                file.open_page = True
                again = not file.attaching
        if link is not None:
            self._open_page(f"http://{HOST}:{link.port}")
        elif again:  # a lost link, or one that could not be made: try again
            self._link(file)

    def _answered(self, message: Message) -> None:
        """The answer of the editor to a request of this server."""
        with self._lock:
            what = self._shows.pop(str(message.get("id")), None)
            if what is None:
                return
            result = message.get("result")
            if "error" in message:
                self._log(f"hs lsp: the editor did not show {what}: "
                          f"{_field(message, 'error').get('message')}", SHOW_WARNING)
            elif isinstance(result, dict) and result.get("success") is False:
                self._log(f"hs lsp: the editor did not show {what}", SHOW_WARNING)

    def _end(self) -> None:
        with self._lock:
            links = [file.link for file in self._files.values() if file.link is not None]
            self._files.clear()
        for link in links:
            _close(link)

    # The studio servers

    def studio(self, file_path: Path, message: Message) -> None:
        """A message of the studio server of the craft file `file_path` (module docstring)."""
        later: list[Callable[[], None]] = []
        with self._lock:
            file = self._files.get(file_path)
            if file is None:
                return
            kind = message.get("type")
            if kind == "session" and isinstance(message.get("file"), str):
                file.name = message["file"]
            elif kind == "picture":
                file.picture = message
                error = file.error
                if (error is not None and message.get("state") in ("shape", "complete")
                        and _number(message.get("picture")) > _number(error.get("picture"))):
                    file.error = None  # the session dropped it too
            elif kind == "error":
                if message.get("file") != file.name:  # its line is of another file
                    message = {**message, "line": None}
                file.error = message
            elif kind == "craft":
                file.craft = message
                self._waited(file, later)
            elif kind == "solve":
                file.solve = message
            elif kind == "reveal":
                self._reveal(file, message, later)
            self._refresh(file)
        for action in later:
            action()

    def lost(self, file_path: Path) -> None:
        """The link of the craft file `file_path` is lost: its findings are cleared, and the
        next save attaches again."""
        with self._lock:
            file = self._files.get(file_path)
            if file is None:
                return
            file.link = None
            file.lost_early = file.attaching
            self._forget(file)
            self._publish(file, [])
            self._log(f"hs lsp: the link to the studio server of {file.name} is lost: save the "
                      "file to attach again", SHOW_WARNING)

    # Inside the lock

    def _refresh(self, file: _File) -> None:
        """Publish the findings of `file` when they are known and new."""
        craft = file.craft
        if (craft is not None and file.picture is not None
                and craft.get("picture") != file.picture.get("picture")):
            craft = None  # the craft of an older picture
        found = findings(file.error, craft, file.solve, file.text, saved(file.path),
                         file.error_shown)
        if found is not None and found != file.published:
            self._publish(file, found)
            file.error_shown = file.error is not None

    def _publish(self, file: _File, found: list[Message]) -> None:
        file.published = found
        if not found:
            file.error_shown = False
        params: Message = {"uri": file.uri, "diagnostics": found}
        if file.version is not None:
            params["version"] = file.version
        self._send({"jsonrpc": "2.0", "method": "textDocument/publishDiagnostics",
                    "params": params})

    def _waited(self, file: _File, later: list[Callable[[], None]]) -> None:
        """Send the things of the line that waits, when the new craft is of the buffer."""
        waiting, craft = file.waiting, file.craft
        if (waiting is None or craft is None or waiting[0] != file.version
                or not in_step(file.text, craft.get("code"), saved(file.path))):
            return
        file.waiting = None
        self._select(file, waiting[1] + 1, later)

    def _select(self, file: _File, line: int, later: list[Callable[[], None]]) -> None:
        if file.craft is None or file.link is None:
            return
        keys = things_at(file.craft.get("things", {}), file.text, line)
        if keys:
            later.append(_sender(file.link, {"type": "select", "things": keys[:MOST_THINGS]}))

    def _reveal(self, file: _File, message: Message, later: list[Callable[[], None]]) -> None:
        line, found = message.get("line"), split_lines(file.text)
        if message.get("file") != file.name:
            self._log(f"hs lsp: the studio picked a line of {message.get('file')}, not of "
                      f"{file.name}: no jump", SHOW_WARNING)
            return
        if (not isinstance(line, int) or not 0 < line <= len(found)
                or not in_step(file.text, message.get("code"), saved(file.path))):
            self._log(f"hs lsp: the studio picked line {line} of a text of {file.name} that is "
                      "not the text in the editor: no jump. Save the file", SHOW_WARNING)
            return
        text = found[line - 1]
        if self._editor is not None:
            column = len(text) - len(text.lstrip()) + 1
            later.append(self._starter([*self._editor, f"{file.path}:{line}:{column}"]))
        elif self._show:
            self._asked += 1
            ident = f"hs-{self._asked}"
            self._shows[ident] = f"line {line} of {file.name}"
            place = {"line": line - 1, "character": first_character(text)}
            self._send({"jsonrpc": "2.0", "id": ident, "method": "window/showDocument",
                        "params": {"uri": file.uri, "takeFocus": False,
                                   "selection": {"start": place, "end": place}}})
        else:
            self._log("hs lsp: the editor cannot show a line (no window/showDocument): give "
                      "hs lsp --editor COMMAND to jump to the line", SHOW_WARNING)
            return
        file.cursor = (file.version, line - 1)  # the cursor signal of the jump is a repeat
        file.waiting = None

    def _forget(self, file: _File) -> None:
        file.picture = file.error = file.craft = file.solve = None
        file.waiting = None

    def _file(self, document: Message) -> _File | None:
        path = _path(document.get("uri"))
        return None if path is None else self._files.get(path)

    def _send(self, message: Message) -> None:
        with self._lock:
            self._write(message)

    def _reply_error(self, ident: object, code: int, words: str) -> None:
        self._send({"jsonrpc": "2.0", "id": ident, "error": {"code": code, "message": words}})

    def _log(self, words: str, kind: int = SHOW_INFO) -> None:
        self._send({"jsonrpc": "2.0", "method": "window/logMessage",
                    "params": {"type": kind, "message": words}})

    # Outside the lock

    def _link(self, file: _File) -> None:
        """Attach `file` to its studio server off the thread of the editor (module
        docstring)."""
        with self._lock:
            file.attaching = True
        self._background(lambda: self._attached(file))

    def _attached(self, file: _File) -> None:
        try:
            link = self._attach(file.path)
        except Exception as error:  # noqa: BLE001 (each fault of a link is told)
            if type(error).__name__ != "LinkError":
                traceback.print_exc(file=sys.stderr)
            words = (f"hs lsp: no link to the studio server of {file.name}: {error}. Save the "
                     "file to try again")
            with self._lock:
                file.attaching = file.open_page = False
                if self._files.get(file.path) is not file:
                    return
                if file.told:
                    self._log(words, SHOW_ERROR)
                else:
                    file.told = True
                    self._send({"jsonrpc": "2.0", "method": "window/showMessage",
                                "params": {"type": SHOW_ERROR, "message": words}})
            return
        with self._lock:
            file.attaching = False
            opened, file.open_page = file.open_page, False
            kept = (self._files.get(file.path) is file and file.link is None
                    and not file.lost_early)
            file.lost_early = False
            if kept:
                file.link = link
        if not kept:  # the file closed, or the link was lost, during the attach
            _close(link)
        elif opened:
            self._open_page(f"http://{HOST}:{link.port}")

    def _starter(self, command: list[str]) -> Callable[[], None]:
        def start() -> None:
            try:
                process = self._run(command, stdin=subprocess.DEVNULL,
                                    stdout=subprocess.DEVNULL, start_new_session=True)
            except OSError as error:
                self._log(f"hs lsp: the command of --editor did not start: {error}",
                          SHOW_WARNING)
                return
            threading.Thread(target=process.wait, daemon=True).start()  # no zombie

        return start


def _in_thread(job: Callable[[], None]) -> None:
    threading.Thread(target=job, daemon=True, name="attach").start()


def _sender(link: Attached, message: Message) -> Callable[[], None]:
    def send() -> None:
        try:
            link.send(message)
        except Exception as error:  # noqa: BLE001 (a link that closed: its loss comes later)
            print(f"hs lsp: a message to the studio server was not sent: {error}",
                  file=sys.stderr)

    return send


def _close(link: Attached) -> None:
    try:
        link.close()
    except Exception as error:  # noqa: BLE001 (the close of a link is the end of it)
        print(f"hs lsp: the close of a link failed: {error}", file=sys.stderr)


def _path(uri: object) -> Path | None:
    """The path of a `file:` URI; None for another URI."""
    if not isinstance(uri, str):
        return None
    parts = urllib.parse.urlsplit(uri)
    if parts.scheme != "file" or not parts.path:
        return None
    return Path(urllib.parse.unquote(parts.path))


def _version(document: Message) -> int | None:
    version = document.get("version")
    return version if isinstance(version, int) and not isinstance(version, bool) else None


def _field(message: Message, name: str) -> Message:
    found = message.get(name)
    return found if isinstance(found, dict) else {}


def _number(value: object) -> int:
    return value if isinstance(value, int) and not isinstance(value, bool) else -1
