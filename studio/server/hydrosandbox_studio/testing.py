"""Helpers for the tests of the server and for the record of a session (no test framework)."""

from __future__ import annotations

from typing import Any, Protocol


class Socket(Protocol):
    """The receive side of a websocket of the test client of Starlette."""

    def receive_json(self) -> Any: ...

    def receive_bytes(self) -> bytes: ...


def received(ws: Socket) -> list[tuple[dict[str, Any], list[bytes]]]:
    """The messages of one open, each with its frames, until the picture is whole: `session`,
    `craft`, then, when the craft has a mesh, `scene` and one `part` for each of its parts.
    A first message that is not `session` (`refused`) ends it."""
    got: list[tuple[dict[str, Any], list[bytes]]] = []

    def one() -> dict[str, Any]:
        message = ws.receive_json()
        got.append((message, [ws.receive_bytes() for _ in message.get("arrays", ())]))
        return message

    if one()["type"] != "session":
        return got
    craft = one()
    mesh = next(each for each in craft["tree"] if each["label"] == "Mesh")
    if craft["vessel"] is None or mesh["state"] == "error":
        return got
    for _ in one()["parts"]:
        one()
    return got
