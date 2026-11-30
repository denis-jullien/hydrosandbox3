"""The protocol between the server and the page (version 2): JSON text frames on one websocket.

Each message has `type` and `t_s` (the seconds since the start of the session). The page sends
`{type: "open", protocol: 2}` first. A different version, or a first message that is not
`open` (a binary frame too), gets `{type: "refused", message}` and a close.
"""

from __future__ import annotations

import json
from typing import Any

PROTOCOL = 2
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


def stop_of(text: str | None) -> int | None:
    """The job of a message `{type: "stop", job}` of the page; None for another message (the
    other messages of the page come in a later step: until then the server drops them)."""
    if text is None:
        return None
    try:
        document: Any = json.loads(text)
    except json.JSONDecodeError:
        return None
    if not isinstance(document, dict) or document.get("type") != "stop":
        return None
    job = document.get("job")
    return job if isinstance(job, int) and not isinstance(job, bool) else None
