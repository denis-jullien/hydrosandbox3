"""The protocol between the server and the page (version 5): JSON text frames on one websocket.

Each message of the server has `type` and `t_s` (the seconds since the start of the session).
The binary frames of a message come after it, one for each entry of its `arrays`. The page
sends `{type: "open", protocol: 5}` first. A different version, or a first message that is not
`open` (a binary frame too), gets `{type: "refused", message}` and a close. After `open` the
server reads `{type: "stop", job}`, `{type: "set_param", name, value, set}` and `{type:
"use_set", set}` (`page_message`) and drops each other message. The `set` of `set_param` is the
set in use that the page showed when the person changed the value (null: the written values,
or no params file): the worker writes nothing when it is not the set in use of the file now.
"""

from __future__ import annotations

import json
import math
from typing import Any

PROTOCOL = 5
"""The version of the protocol."""
LONGEST = 256
"""The most characters of the name of a parameter or of a set in a message of the page."""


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
    """The message `text` of the page after `open`: `{"type": "stop", "job": int}`,
    `{"type": "set_param", "name": str, "value": float, "set": str | None}` (a name, a finite
    number, and the set that the page showed) or `{"type": "use_set", "set": str | None}`
    (None: the written values). A name or a set is a text of 1 to `LONGEST` characters. None
    for a binary frame, a text that is not JSON, a type that the server does not read, or a
    field that is missing or of a wrong type."""
    if text is None:
        return None
    try:
        document: Any = json.loads(text)
    except json.JSONDecodeError:
        return None
    if not isinstance(document, dict):
        return None
    kind = document.get("type")
    if kind == "stop":
        job = document.get("job")
        return {"type": "stop", "job": job} if _whole(job) else None
    if kind == "set_param" and "set" in document:
        name, value, chosen = document.get("name"), _finite(document.get("value")), document["set"]
        if not _name(name) or value is None or not (chosen is None or _name(chosen)):
            return None
        return {"type": "set_param", "name": name, "value": value, "set": chosen}
    if kind == "use_set" and "set" in document:
        chosen = document["set"]
        if chosen is None or _name(chosen):
            return {"type": "use_set", "set": chosen}
    return None


def _name(value: object) -> bool:
    """True when `value` is a text of 1 to `LONGEST` characters."""
    return isinstance(value, str) and 0 < len(value) <= LONGEST


def _whole(value: object) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _finite(value: object) -> float | None:
    """`value` as a float when it is a finite real number (not a bool), else None."""
    if not isinstance(value, int | float) or isinstance(value, bool):
        return None
    try:
        number = float(value)
    except OverflowError:  # an int too large for a float
        return None
    return number if math.isfinite(number) else None
