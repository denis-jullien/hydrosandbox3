"""The protocol between the server and the page (version 5): JSON text frames on one websocket.

Each message of the server has `type` and `t_s` (the seconds since the start of the session).
The binary frames of a message come after it, one for each entry of its `arrays`. The page
sends `{type: "open", protocol: 5}` first. A different version, or a first message that is not
`open` (a binary frame too), gets `{type: "refused", message}` and a close. After `open` the
server reads `{type: "stop", job}` (`page_message`) and drops each other message.
"""

from __future__ import annotations

import json
from typing import Any

PROTOCOL = 5
"""The version of the protocol."""


def refusal(text: str | None) -> str | None:
    """The reason to refuse the first message `text` of the page (None: a binary frame), or
    None when it opens a session of this version."""
    if text is None:
        return "the first message is a binary frame, not JSON text"
    try:
        document: Any = json.loads(text)
    except json.JSONDecodeError:
        return "the first message is not JSON text"
    if not isinstance(document, dict) or document.get("type") != "open":
        return "the first message is not 'open'"
    if document.get("protocol") != PROTOCOL:
        # the remedies in the order of their cost: an old tab, an old server, an old page
        return (f"the page uses protocol {document.get('protocol')!r} and the server uses "
                f"protocol {PROTOCOL}: load the page again; if that does not help, start the "
                "server again; if that does not help, build the page again "
                "(pixi run -e studio build-page)")
    return None


def page_message(text: str | None) -> dict[str, Any] | None:
    """The message `text` of the page after `open`, as `{"type": "stop", "job": int}`; None
    for a binary frame, a text that is not JSON, a type that the server does not read, or a
    field of a wrong type."""
    if text is None:
        return None
    try:
        document: Any = json.loads(text)
    except json.JSONDecodeError:
        return None
    if not isinstance(document, dict) or document.get("type") != "stop":
        return None
    job = document.get("job")
    if not isinstance(job, int) or isinstance(job, bool):
        return None
    return {"type": "stop", "job": job}
