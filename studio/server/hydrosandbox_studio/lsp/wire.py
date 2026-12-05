"""The frames of the Language Server Protocol on a byte stream: a head with `Content-Length`
(the bytes of the body), an empty line, then the body: one JSON-RPC message in UTF-8."""

from __future__ import annotations

import json
from typing import IO, Any


class BadBody(ValueError):
    """A frame whose body is not a JSON object. The frame was read whole."""


LENGTH = "content-length"
"""The field of the head that gives the bytes of the body (the case of the name is free)."""


def read_message(stream: IO[bytes]) -> dict[str, Any] | None:
    """The next message of `stream`, or None at the end of the stream. A head with no
    `Content-Length` raises `ValueError`: the frames cannot be found. A body that is not a JSON
    object raises `BadBody`: its frame was read whole, so the next read goes on."""
    length = None
    while True:
        line = stream.readline()
        if not line:
            return None
        line = line.strip()
        if not line:
            break
        name, _, value = line.decode("ascii", errors="replace").partition(":")
        if name.strip().lower() == LENGTH:
            length = int(value)
    if length is None or length < 0:
        raise ValueError("a message of the editor has no Content-Length in its head")
    body = stream.read(length)
    if len(body) < length:
        return None  # the stream ended in the body
    try:
        found = json.loads(body.decode("utf-8"))
    except ValueError as error:  # also a body that is not UTF-8
        raise BadBody(f"a message of the editor is not JSON: {error}") from error
    if not isinstance(found, dict):
        raise BadBody("a message of the editor is not a JSON object")
    return found


def write_message(stream: IO[bytes], message: dict[str, Any]) -> None:
    """Write `message` as one frame (head and body in one write) and flush."""
    body = json.dumps(message, ensure_ascii=False, allow_nan=False).encode("utf-8")
    stream.write(b"Content-Length: %d\r\n\r\n" % len(body) + body)
    stream.flush()
