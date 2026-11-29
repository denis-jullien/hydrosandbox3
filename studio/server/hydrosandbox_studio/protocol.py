"""The protocol between the server and the page (version 1): JSON text frames on one websocket.

Each message has `type` and `t_s` (the seconds since the start of the session). The page sends
`{type: "open", protocol: 1}` first. A different version, or a first message that is not
`open`, gets `{type: "refused", message}` and a close.
"""

from __future__ import annotations

import json
from typing import Any

PROTOCOL = 1
"""The version of the protocol."""


def refusal(text: str) -> str | None:
    """The reason to refuse the first message `text` of the page, or None when it opens a
    session of this version."""
    try:
        document: Any = json.loads(text)
    except json.JSONDecodeError:
        return "the first message is not JSON text"
    if not isinstance(document, dict) or document.get("type") != "open":
        return "the first message is not 'open'"
    if document.get("protocol") != PROTOCOL:
        return (f"the page uses protocol {document.get('protocol')!r} and the server uses "
                f"protocol {PROTOCOL}: build the page again (pixi run -e studio build-page)")
    return None
