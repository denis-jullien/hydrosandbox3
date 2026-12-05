"""The state of the language server: the open craft files, the messages of the editor
(`Server.handle`) and the messages of the studio servers (`Server.studio`, `Server.lost`).

For each open craft file the server keeps the text and the version of the buffer, its link, the
held `picture`, `error`, `craft` and `solve` of the studio server, the last list of findings that
it published, the last cursor line with its version and the line that waits. It reads the saved
file at each use and keeps no copy of it.

- **The craft.** Hover, outline and the things of a cursor line use the held `craft` only when
  it is of the held picture and in step with the buffer. While a later picture is made (for
  example after a change of a parameter) there is no hover until its `craft` comes.
- **Findings.** After each message of the studio server and each notification of the editor,
  the findings of the saved file are made (`findings.findings`). They are published when they
  are known and the list, or the version of the buffer that the last list was published for,
  changed: so when the buffer comes back to the saved text the editor gets the findings again
  and puts each one on its line. A close of the file and a lost link publish an empty list.
- **The buffer.** Each change must give the whole text. A change of a part of the text (with a
  `range`) makes the buffer not known: it is not in step until the next whole text or the next
  save (the saved text is then the text of the buffer).
- **The cursor.** Each `textDocument/codeAction` is answered with no action. Its start line is
  the cursor; a request that asks for actions of some kinds only (`context.only`) is not a
  cursor move. A repeat of the same version and line is dropped. In step, the things of the line
  go to the studio server as `select` (a line with no thing sends nothing). Out of step, or with
  no link yet, the line waits: when the `craft` of the saved text (or the link) comes, the things
  of the line that waits are sent. A `select` is never sent after a newer one (`Outbox`).
- **The jump.** A `reveal` of the studio server that is in step with the buffer asks the editor
  to show the line (`window/showDocument`, with no focus), or runs the command of `--editor`
  with `FILE:LINE:COLUMN`. The next cursor request of that line is the cursor move of the jump:
  it selects nothing, one time. When the editor refuses the jump, there is no such request.
  Out of step: no jump, one log line.
- **The link.** A link is made off the thread of the editor (`background`): the requests of the
  editor are answered while a studio server starts. The close of a link and the start of the
  browser also run there. A link that cannot be made is told one time for each open of the file
  (then in the log), and at each click of `Open the studio`; the next save tries again. A lost
  link (its socket closed) clears the findings, and the next save attaches again: no start in a
  loop. The loss of an old link (of a file that was closed and opened again) changes nothing.

A Python file that is not a craft file costs nothing: no link, no message, the answers `null`
and `[]`, and its text is not kept.
"""

from __future__ import annotations

import subprocess
import sys
import threading
import traceback
import urllib.parse
import weakref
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
    outbox: Outbox | None = None
    published: list[Message] | None = None
    published_version: int | None = None
    """The version of the buffer that the last list was published for."""
    error_shown: bool = False
    known: bool = True
    """False after a change of a part of the text: the buffer is not known."""
    cursor: tuple[int | None, int] | None = None
    waiting: tuple[int | None, int] | None = None
    jump: tuple[int | None, int] | None = None
    """The cursor line of the last jump: its cursor request selects nothing, one time."""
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
        self._shows: dict[str, tuple[_File, tuple[int | None, int], str]] = {}
        self._dead: weakref.WeakSet[Attached] = weakref.WeakSet()
        """Links that were lost before their attach gave them."""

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
                file.text, file.version, file.known = text, _version(document), True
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
            file.version = _version(document)
            if any(not isinstance(each, dict) or "range" in each for each in changes):
                if file.known:
                    self._log(f"hs lsp: the editor sent a part of the text of {file.name}, not "
                              "the whole text: there is no answer until the next save",
                              SHOW_WARNING)
                file.known = False
                return
            last = changes[-1]
            if not isinstance(last.get("text"), str):
                return
            file.text, file.known = last["text"], True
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
            if not file.known:  # the saved text is the text of the buffer now
                try:
                    file.text = path.read_text(encoding="utf-8", errors="replace")
                    file.known = True
                except OSError:
                    pass
            if not is_craft_file(file.text):
                del self._files[path]
                old = file.link
                self._publish(file, [])
            else:
                self._refresh(file)
            again = path in self._files and file.link is None and not file.attaching
        if old is not None:
            self._background(lambda: _close(old))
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
            self._background(lambda: _close(link))

    def _hover(self, params: Message) -> Message | None:
        line = _field(params, "position").get("line")
        with self._lock:
            file = self._file(_field(params, "textDocument"))
            craft = None if file is None else self._craft(file)
            if file is None or craft is None or not isinstance(line, int):
                return None
            return hover(craft, file.text, line + 1)

    def _symbols(self, params: Message) -> list[Message]:
        with self._lock:
            file = self._file(_field(params, "textDocument"))
            craft = None if file is None else self._craft(file)
            return [] if file is None or craft is None else symbols(craft, file.text)

    def _lens(self, params: Message) -> list[Message]:
        with self._lock:
            file = self._file(_field(params, "textDocument"))
            return [] if file is None or not file.known else lens(file.uri, file.text)

    def _cursor(self, params: Message) -> list[Message]:
        line = _field(_field(params, "range"), "start").get("line")
        if _field(params, "context").get("only"):  # actions of some kinds: not the cursor
            return []
        later: list[Callable[[], None]] = []
        with self._lock:
            file = self._file(_field(params, "textDocument"))
            if file is None or not isinstance(line, int):
                return []
            key = (file.version, line)
            jump, file.jump = file.jump, None
            if key == jump:  # the cursor move of the jump
                file.cursor = key
                return []
            if key == file.cursor:
                return []
            file.cursor = key
            craft = self._craft(file)
            if craft is not None:
                file.waiting = None
                self._select(file, craft, line + 1, later)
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
                self._show_message(f"hs lsp: {uri} is not an open craft file: there is no "
                                   "studio to open")
                return
            link = file.link
            if link is None:  # open the page when the link is there
                file.open_page = True
                again = not file.attaching
        if link is not None:
            url = f"http://{HOST}:{link.port}"

            def start_browser() -> None:
                self._open_page(url)

            self._background(start_browser)
        elif again:  # a lost link, or one that could not be made: try again
            self._link(file)

    def _answered(self, message: Message) -> None:
        """The answer of the editor to a request of this server."""
        with self._lock:
            asked = self._shows.pop(str(message.get("id")), None)
            if asked is None:
                return
            file, key, what = asked
            result = message.get("result")
            refused = "error" in message or (isinstance(result, dict)
                                             and result.get("success") is False)
            if not refused:
                return
            if file.jump == key:  # the cursor did not move: no request of it comes
                file.jump = None
            words = f"hs lsp: the editor did not show {what}"
            if "error" in message:
                words += f": {_field(message, 'error').get('message')}"
            self._log(words, SHOW_WARNING)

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

    def lost(self, file_path: Path, link: Attached | None = None) -> None:
        """The link `link` of the craft file `file_path` is lost: its findings are cleared, and
        the next save attaches again. The loss of another link than the one of the file (an old
        link) changes nothing. A link that is lost before its attach gave it is dropped by the
        attach (also a loss with no `link`: the link was lost before it was known)."""
        with self._lock:
            file = self._files.get(file_path)
            if link is not None and (file is None or file.link is not link):
                self._dead.add(link)  # an old link, or the link that is being made
                return
            if file is None or (link is None and not (file.link is None and file.attaching)):
                return
            file.lost_early = link is None
            self._drop(file)

    def _drop(self, file: _File) -> None:
        """The link of `file` is lost: clear its findings (inside the lock)."""
        file.link = file.outbox = None
        self._forget(file)
        self._publish(file, [])
        self._log(f"hs lsp: the link to the studio server of {file.name} is lost: save the "
                  "file to attach again", SHOW_WARNING)

    # Inside the lock

    def _held_craft(self, file: _File) -> Message | None:
        """The held craft when it is of the held picture, else None."""
        craft = file.craft
        if (craft is not None and file.picture is not None
                and craft.get("picture") != file.picture.get("picture")):
            return None  # the craft of an older picture
        return craft

    def _craft(self, file: _File) -> Message | None:
        """The held craft of the held picture when the buffer is in step with it, else None."""
        craft = self._held_craft(file)
        if craft is None or not file.known:
            return None
        return craft if in_step(file.text, craft.get("code"), saved(file.path)) else None

    def _refresh(self, file: _File) -> None:
        """Publish the findings of `file` when they are known and new (module docstring)."""
        if not file.known:
            return
        found = findings(file.error, self._held_craft(file), file.solve, file.text,
                         saved(file.path), file.error_shown)
        if found is not None and (found != file.published
                                  or file.version != file.published_version):
            self._publish(file, found)
            file.error_shown = file.error is not None

    def _publish(self, file: _File, found: list[Message]) -> None:
        file.published, file.published_version = found, file.version
        if not found:
            file.error_shown = False
        params: Message = {"uri": file.uri, "diagnostics": found}
        if file.version is not None:
            params["version"] = file.version
        self._send({"jsonrpc": "2.0", "method": "textDocument/publishDiagnostics",
                    "params": params})

    def _waited(self, file: _File, later: list[Callable[[], None]]) -> None:
        """Send the things of the line that waits, when the new craft is of the buffer."""
        waiting = file.waiting
        craft = None if waiting is None or waiting[0] != file.version else self._craft(file)
        if waiting is None or craft is None:
            return
        file.waiting = None
        self._select(file, craft, waiting[1] + 1, later)

    def _select(self, file: _File, craft: Message, line: int,
                later: list[Callable[[], None]]) -> None:
        """Send the things of `line` (from 1) of the craft in step; with no link yet, the line
        waits for the link."""
        if file.outbox is None:
            file.waiting = (file.version, line - 1)
            return
        keys = things_at(craft.get("things", {}), file.text, line)
        if keys:
            later.append(file.outbox.put({"type": "select", "things": keys[:MOST_THINGS]}))

    def _reveal(self, file: _File, message: Message, later: list[Callable[[], None]]) -> None:
        line, found = message.get("line"), split_lines(file.text)
        if message.get("file") != file.name:
            self._log(f"hs lsp: the studio picked a line of {message.get('file')}, not of "
                      f"{file.name}: no jump", SHOW_WARNING)
            return
        if (not isinstance(line, int) or not 0 < line <= len(found) or not file.known
                or not in_step(file.text, message.get("code"), saved(file.path))):
            self._log(f"hs lsp: the studio picked line {line} of a text of {file.name} that is "
                      "not the text in the editor: no jump. Save the file", SHOW_WARNING)
            return
        text = found[line - 1]
        key = (file.version, line - 1)
        if self._editor is not None:
            column = len(text) - len(text.lstrip()) + 1
            later.append(self._starter([*self._editor, f"{file.path}:{line}:{column}"]))
        elif self._show:
            self._asked += 1
            ident = f"hs-{self._asked}"
            self._shows[ident] = (file, key, f"line {line} of {file.name}")
            place = {"line": line - 1, "character": first_character(text)}
            self._send({"jsonrpc": "2.0", "id": ident, "method": "window/showDocument",
                        "params": {"uri": file.uri, "takeFocus": False,
                                   "selection": {"start": place, "end": place}}})
        else:
            self._log("hs lsp: the editor cannot show a line (no window/showDocument): give "
                      "hs lsp --editor COMMAND to jump to the line", SHOW_WARNING)
            return
        file.jump = key  # the cursor request of the jump selects nothing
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

    def _show_message(self, words: str) -> None:
        self._send({"jsonrpc": "2.0", "method": "window/showMessage",
                    "params": {"type": SHOW_ERROR, "message": words}})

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
                asked = file.open_page
                file.attaching = file.open_page = file.lost_early = False
                if self._files.get(file.path) is not file:
                    return
                if asked:  # a click of the person: each one is told
                    self._show_message(words)
                elif file.told:
                    self._log(words, SHOW_ERROR)
                else:
                    file.told = True
                    self._show_message(words)
            return
        later: list[Callable[[], None]] = []
        with self._lock:
            file.attaching = False
            opened, file.open_page = file.open_page, False
            mine = self._files.get(file.path) is file and file.link is None
            kept = mine and not file.lost_early and link not in self._dead
            if mine and link in self._dead:  # its messages are held: clear them
                self._drop(file)
            file.lost_early = False
            if kept:
                file.link, file.outbox = link, Outbox(link)
                self._waited(file, later)
        for action in later:
            action()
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


class Outbox:
    """The `select` messages to one link. `put` keeps the newest message (inside the lock of the
    server, so in the order of the cursor) and gives the send (to run outside that lock). A send
    sends the newest message that is not sent yet: so an older message is never sent after a
    newer one, also when two threads send."""

    def __init__(self, link: Attached) -> None:
        self._link = link
        self._lock = threading.Lock()
        self._next: Message | None = None

    def put(self, message: Message) -> Callable[[], None]:
        with self._lock:
            self._next = message
        return self._send

    def _send(self) -> None:
        with self._lock:
            message, self._next = self._next, None
            if message is None:
                return
            try:
                self._link.send(message)
            except Exception as error:  # noqa: BLE001 (a link that closed: its loss comes later)
                print(f"hs lsp: a message to the studio server was not sent: {error}",
                      file=sys.stderr)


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
