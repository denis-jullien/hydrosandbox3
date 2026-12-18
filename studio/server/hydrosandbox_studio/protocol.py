"""The protocol between the server and the page (version 7): JSON text frames on one websocket.

Each message of the server has `type` and `t_s` (the seconds since the start of the session).
The binary frames of a message come after it, one for each entry of its `arrays`. A client
sends `{type: "open", protocol: 7, role}` first. The role is `"page"` (also with no `role`) or
`"editor"` (the language server of an editor). A different version, a role that is not known,
or a first message that is not `open` (a binary frame too), gets `{type: "refused", message}`
and a close. After `open` the server reads `{type: "stop", job}`, `{type: "set_param", name,
value, set}`, `{type: "use_set", set}`, `{type: "reveal", file, line, code}` and `{type:
"select", things}` (`page_message`) and drops each other message. The `set` of `set_param` is
the set in use that the page showed when the person changed the value (null: the written
values, or no params file): the worker writes nothing when it is not the set in use of the
file now.

`select` and `reveal` (`RELAYED`) go between the clients and are not held. A `select` of an
editor (the things of the line of its cursor) goes to each page. A `reveal` of a page (the
file, the line and the `craft.code` of a thing that the person picked) goes to each editor. An
editor gets only the types of `EDITOR_TYPES` and the `reveal` messages, with no binary frame.
"""

from __future__ import annotations

import json
import math
from typing import Any

PROTOCOL = 7
"""The version of the protocol. Version 7 has the messages of version 5. Version 6 (the studio
live layer, removed by the live desk design D9) had more; the new number refuses a page of
version 6."""
LONGEST = 256
"""The most characters of a text in a message of a client: the name of a parameter or of a set,
a file, a code, the key of a thing."""
MOST_THINGS = 64
"""The most things in a `select` message."""
MOST_LINES = 1_000_000
"""The largest line in a `reveal` message. A craft file has much fewer lines."""
ROLES = ("page", "editor")
"""The roles of a client. No `role` in `open` is a page."""
EDITOR_TYPES = ("picture", "error", "craft", "solve")
"""The types of the messages of the worker that an editor gets."""
RELAYED = ("select", "reveal")
"""The messages that go from one kind of client to the other (`Session.relay`)."""


def refusal(text: str | None) -> str | None:
    """The reason to refuse the first message `text` of a client (None: a binary frame), or
    None when it opens a session of this version. The words for another version are for the
    role of the client."""
    if text is None:
        return "the first message is a binary frame, not JSON text"
    try:
        document: Any = json.loads(text)
    except (ValueError, RecursionError):  # not JSON, a number with too many digits, or too deep
        return "the first message is not JSON text"
    if not isinstance(document, dict) or document.get("type") != "open":
        return "the first message is not 'open'"
    if document.get("protocol") != PROTOCOL and document.get("role") == "editor":
        # the remedies in the order of their cost: an old language server, an old server
        return (f"the editor uses protocol {document.get('protocol')!r} and the server uses "
                f"protocol {PROTOCOL}: start the language server of the editor again (hs lsp); "
                "if that does not help, stop the studio server of this craft file")
    if document.get("protocol") != PROTOCOL:
        # the remedies in the order of their cost: an old tab, an old server, an old page
        return (f"the page uses protocol {document.get('protocol')!r} and the server uses "
                f"protocol {PROTOCOL}: load the page again; if that does not help, start the "
                "server again; if that does not help, build the page again "
                "(pixi run -e studio build-page)")
    if document.get("role", "page") not in ROLES:
        return f"the role {document['role']!r} is not known: a client is a page or an editor"
    return None


def role(text: str) -> str:
    """The role of the client of the first message `text` (a message that `refusal` passed)."""
    return str(json.loads(text).get("role", "page"))


def page_message(text: str | None) -> dict[str, Any] | None:
    """The message `text` of a client after `open`: `{"type": "stop", "job": int}`,
    `{"type": "set_param", "name": str, "value": float, "set": str | None}` (a name, a finite
    number, and the set that the page showed), `{"type": "use_set", "set": str | None}`
    (None: the written values), `{"type": "reveal", "file": str, "line": int, "code": str}` (a
    line from 1 to `MOST_LINES`) or `{"type": "select", "things": [str, ...]}` (1 to
    `MOST_THINGS` keys). A name, a set, a file, a code or a key is a text of 1 to `LONGEST`
    characters. None for a binary frame, a text that is not JSON (also a number with too many
    digits), a type that the server does not read, or a field that is missing or of a wrong
    type."""
    if text is None:
        return None
    try:
        document: Any = json.loads(text)
    except (ValueError, RecursionError):  # not JSON, a number with too many digits, or too deep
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
    if kind == "reveal":
        file, line, code = document.get("file"), document.get("line"), document.get("code")
        if _name(file) and _line(line) and _name(code):
            return {"type": "reveal", "file": file, "line": line, "code": code}
    if kind == "select":
        things = document.get("things")
        if (isinstance(things, list) and 0 < len(things) <= MOST_THINGS
                and all(_name(thing) for thing in things)):
            return {"type": "select", "things": list(things)}
    return None


def _name(value: object) -> bool:
    """True when `value` is a text of 1 to `LONGEST` characters."""
    return isinstance(value, str) and 0 < len(value) <= LONGEST


def _whole(value: object) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _line(value: object) -> bool:
    """True when `value` is the number of a line (from 1 to `MOST_LINES`)."""
    return isinstance(value, int) and not isinstance(value, bool) and 0 < value <= MOST_LINES


def _finite(value: object) -> float | None:
    """`value` as a float when it is a finite real number (not a bool), else None."""
    if not isinstance(value, int | float) or isinstance(value, bool):
        return None
    try:
        number = float(value)
    except OverflowError:  # an int too large for a float
        return None
    return number if math.isfinite(number) else None
