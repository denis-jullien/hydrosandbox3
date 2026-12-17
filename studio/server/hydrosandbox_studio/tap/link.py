"""The link of the tap to the studio server of one craft file: a websocket client with the role
`tap` (design 6.2 and 6.4 of the live desk).

The link runs one thread. It looks for the server (`registry.find` of the craft file, or the
given port), connects, sends `open` with the role `tap` and the source `plant`, and gives each
text message of the server to `on_message` (from the thread of the link; a server sends a tap
only text). When no server runs, it waits and looks again each `RETRY_S`, with one log line for
each wait. When the link drops, it looks again; a studio server that starts later on the same
craft file is linked in the same way.

`follow` (design 6.4, rule 2): the link ends (`ended` is set, `code` is 0) when it has been
without a server for `FOLLOW_S`. The time counts from the loss of the link, or from `start()`
when no link was made: `hs studio --live` starts the tap after its server is up, so a tap that
never finds its server must not live on. A tap that is started by hand has no `follow`.

A refusal ends the link and no retry follows: a second tap (`protocol.TAP_LINKED`) ends it with
`code` 0 (design 12.6: the second tap ends with exit code 0 and one log line); another refusal
(an old protocol) ends it with `code` 1.

`send` is safe from any thread. A message and its binary frames go on the socket as one unit
under one lock. With no server linked a message is dropped and counted (`dropped`); nothing is
queued. The `Tap` sends its state again at the `session` message that each new link brings
(`Tap.on_server`), so the link needs no callback for a new link.

This module imports the standard library, `websockets` and the registry and protocol of the
studio package only (no ROS).
"""

from __future__ import annotations

import json
import logging
import socket as sockets
import threading
import time
import traceback
from collections.abc import Callable
from pathlib import Path
from typing import Any

from websockets.exceptions import WebSocketException
from websockets.sync.client import ClientConnection, connect

from hydrosandbox_studio import registry
from hydrosandbox_studio.protocol import PROTOCOL, TAP_LINKED

LOG = logging.getLogger("hs.studio.tap")
"""The log of the tap."""

RETRY_S = 1.0
"""The time between two looks for a server (design 6.2: "looks again each 1 s")."""
FOLLOW_S = 5.0
"""The time without a server after which `follow` ends the link (design 6.4, rule 2)."""
OPEN_S = 5.0
"""The time limit of the connect of the websocket. No source."""
CLOSE_S = 2.0
"""The time limit of the close of the websocket. No source (as `lsp/link.py`)."""
JOIN_S = 5.0
"""The longest wait of `close` for the thread of the link. No source."""


class ServerLink:
    """The link of the tap to its studio server (module docstring). `craft`: the craft file;
    `port`: the port of the server, or 0 to look it up in the registry at each try; `follow`:
    end when the server is gone for `follow_s`; `on_message(message)`: each JSON object that the
    server sends, from the thread of the link; `retry_s` and `follow_s` can be shortened for a
    test."""

    def __init__(self, craft: Path, port: int, follow: bool,
                 on_message: Callable[[dict[str, Any]], None], *, retry_s: float = RETRY_S,
                 follow_s: float = FOLLOW_S) -> None:
        self._craft = Path(craft)
        self._port = port
        self._follow = follow
        self._on_message = on_message
        self._retry_s = retry_s
        self._follow_s = follow_s
        self._lock = threading.Lock()  # the state: the socket and the counters, held briefly
        self._send_lock = threading.Lock()  # one unit (text and frames) on the socket
        self._socket: ClientConnection | None = None
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._run, daemon=True, name="tap link")
        self._code = 0
        self._dropped = 0
        self._bad_said = False
        self.ended = threading.Event()
        """Set when the link ended by itself: `follow` or a refusal. `close` does not set it."""

    @property
    def code(self) -> int:
        """The exit code for the process of the tap: 0, or 1 after a refusal that is not the
        second tap. Valid when `ended` is set."""
        return self._code

    @property
    def linked(self) -> bool:
        """True while a socket is open to a server."""
        with self._lock:
            return self._socket is not None

    @property
    def dropped(self) -> int:
        """The messages that `send` dropped (no server linked, or a send that failed)."""
        with self._lock:
            return self._dropped

    def start(self) -> None:
        """Start the thread of the link."""
        self._thread.start()

    def send(self, message: dict[str, Any], frames: list[bytes]) -> bool:
        """Send `message` (JSON text), then its `frames` (binary), as one unit. True when the
        unit went on the socket. With no server linked, when the message is not JSON, or when
        the send fails, the message is dropped and counted, and the result is False. A server
        that does not read can block a send; `close` ends it."""
        try:
            text = json.dumps(message, allow_nan=False)
        except (ValueError, TypeError) as error:
            self._drop()
            if not self._bad_said:
                self._bad_said = True
                LOG.error("the tap drops a message that is not JSON (%s); later ones are "
                          "dropped with no line", error)
            return False
        with self._send_lock:
            with self._lock:
                socket = self._socket
            if socket is None:
                self._drop()
                return False
            try:
                socket.send(text)
                for frame in frames:
                    socket.send(frame)
            except (OSError, WebSocketException):
                self._drop()  # the thread of the link sees the loss and looks again
                return False
        return True

    def _drop(self) -> None:
        with self._lock:
            self._dropped += 1

    def close(self) -> None:
        """End the link and its thread. `ended` is not set. It does not wait for a send: the
        socket is shut down first, so a send that waits for a server that does not read raises
        and is counted."""
        self._stop.set()
        with self._lock:
            socket = self._socket
        if socket is not None:
            _abort(socket)
        if self._thread.is_alive() and threading.current_thread() is not self._thread:
            self._thread.join(JOIN_S)

    def _end(self, code: int) -> None:
        self._code = code
        self.ended.set()
        self._stop.set()

    def _run(self) -> None:
        down_since = time.monotonic()
        said = False  # the wait line was given in this absence
        while not self._stop.is_set():
            port = self._port or self._found()
            linked = False
            if port:
                linked = self._attach(port)
                if linked:
                    said = False
                    down_since = time.monotonic()  # the loss of the link
                if self._stop.is_set():
                    return
            if (self._follow and time.monotonic() - down_since >= self._follow_s):
                LOG.info("the studio server of %s is gone for %g s: the tap ends",
                         self._craft.name, self._follow_s)
                self._end(0)
                return
            if not linked and not said:
                LOG.info("the tap waits for a studio server of %s", self._craft)
                said = True
            self._stop.wait(self._retry_s)

    def _found(self) -> int | None:
        try:
            entry = registry.find(self._craft)
        except OSError:
            return None
        return None if entry is None else entry.port

    def _attach(self, port: int) -> bool:
        """Connect to `port`, open, and read to the end of the link. True when a link was made
        (it ended or the thread must stop: the caller reads `_stop`); False when no connect
        worked."""
        try:
            socket = connect(f"ws://{registry.HOST}:{port}/ws", max_size=None, max_queue=None,
                             compression=None, proxy=None, legacy=True, open_timeout=OPEN_S,
                             close_timeout=CLOSE_S)
        except (OSError, WebSocketException):
            return False
        try:
            socket.send(json.dumps({"type": "open", "protocol": PROTOCOL, "role": "tap",
                                    "source": "plant"}))
        except (OSError, WebSocketException):
            _abort(socket)
            return False
        with self._lock:
            self._socket = socket
        LOG.info("the tap is linked to the studio server of %s on the port %d",
                 self._craft.name, port)
        try:
            self._read(socket)
        finally:
            with self._lock:
                self._socket = None
            _abort(socket)
        if not self._stop.is_set():
            LOG.info("the tap link to the studio server of %s ended", self._craft.name)
        return True

    def _read(self, socket: ClientConnection) -> None:
        try:
            while not self._stop.is_set():
                data = socket.recv()
                if not isinstance(data, str):
                    continue  # a server sends a tap no binary frame
                try:
                    message = json.loads(data)
                except ValueError:
                    continue
                if not isinstance(message, dict):
                    continue
                if message.get("type") == "refused":
                    self._refused(message)
                    return
                try:
                    self._on_message(message)
                except Exception:  # noqa: BLE001 (a fault of the tap: the link goes on)
                    LOG.error("the tap fails on a message of the server:\n%s",
                              traceback.format_exc())
        except (OSError, WebSocketException):
            pass

    def _refused(self, message: dict[str, Any]) -> None:
        words = message.get("message")
        if words == TAP_LINKED:
            LOG.info("the studio server refused this tap: %s; the tap ends", words)
            self._end(0)
        else:
            LOG.error("the studio server refused this tap: %s; the tap ends", words)
            self._end(1)


def _abort(socket: ClientConnection) -> None:
    """Close `socket` at once: shut down the raw socket (this ends a send that waits, with no
    lock), then close the websocket."""
    try:
        socket.socket.shutdown(sockets.SHUT_RDWR)
    except OSError:
        pass
    try:
        socket.close()
    except (OSError, WebSocketException):
        pass
